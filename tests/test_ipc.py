import tempfile
import threading
import time
import unittest
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEventLoop

from kashkul.client import InstanceLock, send_command
from kashkul.platform.ipc import IpcServer, RemoteChannel
from kashkul.ui.hub import Hub
from tests.helpers import make_app


def spin(condition, timeout=3.0):
    """Run the Qt event loop until ``condition()`` holds."""
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)
    return condition()


class IpcTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        root = Path(self.folder.name)
        self.app, _ = make_app(root, settings={"pickerReady": False})
        self.socket = root / "test.sock"
        self.server = IpcServer(self.socket)
        self.assertTrue(self.server.listen())
        self.quits = []
        self.hub = Hub(self.server, self.app, _Launcher(), quit_app=lambda: self.quits.append(True))

    def tearDown(self):
        self.hub.stop()
        self.server.close()
        self.folder.cleanup()

    def command(self, message):
        result = {}
        thread = threading.Thread(target=lambda: result.update(reply=send_command(self.socket, message)))
        thread.start()
        spin(lambda: not thread.is_alive())
        thread.join()
        return result.get("reply")

    def test_command_line_commands(self):
        self.assertEqual(self.command({"command": "show"}), {"ok": True})
        self.assertTrue(spin(lambda: self.hub.window.gave_up))  # its program does not exist here
        reply = self.command({"command": "add", "params": {"text": "echo hi", "title": "Greeting"}})
        self.assertTrue(reply["ok"])
        self.assertEqual(self.app.get({"id": reply["id"]})["entry"]["title"], "Greeting")
        self.assertEqual(self.command({"command": "pause"}), {"ok": True, "recording": False})
        self.assertEqual(self.command({"command": "nope"})["error"]["code"], "unknown_command")
        self.command({"command": "quit"})
        self.assertTrue(spin(lambda: self.quits))

    def test_no_instance_means_no_reply(self):
        self.assertIsNone(
            send_command(Path(self.folder.name) / "absent.sock", {"command": "show"}, timeout=0.5)
        )

    def test_picker_must_authenticate_and_gets_a_narrow_router(self):
        self.app.add_text({"text": "from the picker"})
        stranger = RemoteChannel(self.socket)
        self.assertTrue(stranger.open())
        closed = []
        stranger.closed.connect(lambda: closed.append(True))
        stranger.send({"hello": "picker", "token": "wrong"})
        self.assertTrue(spin(lambda: closed))

        picker = RemoteChannel(self.socket)
        self.assertTrue(picker.open())
        replies = []
        picker.message.connect(replies.append)
        picker.send({"hello": "picker", "token": self.hub._token})
        picker.send({"id": 1, "method": "entries.query", "params": {"view": "all"}})
        picker.send({"id": 2, "method": "entry.delete", "params": {"ids": ["x"]}})  # not for pickers
        picker.send({"id": 3, "method": "window.show", "params": {}})
        self.assertTrue(spin(lambda: len(replies) >= 3))
        by_id = {reply["id"]: reply["result"] for reply in replies}
        self.assertEqual(by_id[1]["entries"][0]["preview"], "from the picker")
        self.assertEqual(by_id[2]["error"]["code"], "unknown_method")
        self.assertEqual(by_id[3], {"ok": True})

    def test_the_window_gets_every_route_and_the_daemon_commands(self):
        self.app.add_text({"text": "x"})
        window = RemoteChannel(self.socket)
        self.assertTrue(window.open())
        replies = []
        window.message.connect(replies.append)
        window.send({"hello": "window", "token": self.hub._token})
        window.send({"id": 1, "method": "history.clear", "params": {}})
        window.send({"id": 2, "method": "app.quit", "params": {}})
        self.assertTrue(spin(lambda: len(replies) >= 2 and self.quits))
        self.assertTrue(replies[0]["result"]["ok"])

    def test_a_picker_that_cannot_start_does_not_loop(self):
        self.hub.present_picker()
        self.assertTrue(spin(lambda: self.hub.picker.gave_up))
        spin(lambda: False, timeout=0.8)
        self.assertFalse(self.hub.picker.running)

    def test_a_picker_that_keeps_dying_is_restarted_with_backoff_then_left_alone(self):
        from kashkul.ui import hub as hub_module

        starts = []
        original = hub_module.REARM_DELAY_MS
        hub_module.REARM_DELAY_MS = 1
        try:
            self.hub.picker._launcher = _Launcher(["/bin/false"])
            self.hub.picker.start = _counting(self.hub.picker.start, starts)
            self.app.update_settings({"pickerReady": True})  # arms the first picker
            self.assertTrue(spin(lambda: self.hub.picker.gave_up, timeout=5))
            spin(lambda: False, timeout=0.3)
            self.assertEqual(len(starts), hub_module.MAX_FAILURES)
            self.assertFalse(self.hub.picker.running)
        finally:
            hub_module.REARM_DELAY_MS = original

    def test_a_picker_closing_normally_is_not_a_failure(self):
        from PySide6.QtCore import QProcess

        process = QProcess()
        picker = self.hub.picker
        picker.process = process
        channel = _FakeChannel()
        picker.attach(channel)
        self.hub._from_client(picker, channel, {"event": "ready"})
        self.hub._closed(channel)  # its socket closes before the process is reaped
        picker._ended(process)
        self.assertEqual(picker.failures, 0)

    def test_instance_lock_is_exclusive(self):
        first, second = InstanceLock(self.socket), InstanceLock(self.socket)
        self.assertTrue(first.acquire())
        self.assertFalse(second.acquire())
        first.release()
        self.assertTrue(second.acquire())
        second.release()


class _Launcher:
    def __init__(self, program=("/nonexistent/kashkul-picker",)):
        self._program = list(program)

    def command(self, *arguments):
        return "kashkul " + " ".join(arguments)

    def internal(self, *arguments):
        return [*self._program, *arguments]


class _FakeChannel:
    role = "picker"

    def send(self, payload):
        pass

    def deleteLater(self):
        pass


def _counting(function, calls):
    def wrapper(*args):
        calls.append(args)
        return function(*args)

    return wrapper


if __name__ == "__main__":
    unittest.main()
