"""The daemon's end of the instance socket: launches, and the interface processes.

Kashkul runs as a small daemon (clipboard, storage, tray) plus interface
processes that come and go. Why the windows are processes of their own: GNOME
gives keyboard focus to the first window a program shows, but refuses it to
windows that program shows later unless a key press or click of its own led to
them, and a shortcut pressed in another application, or a click on the tray, is
not one. So:

* the quick picker is started ahead of time and shows exactly one window; the
  next one is started in the background after it closes;
* the main window is started when asked for and ends when it is closed to the
  background, which also frees its web engine while Kashkul only records.

Both connect back to this socket, prove with a random token that the daemon
started them, and then speak the same request/event protocol as the window's
bridge. Each gets a router: the picker a narrow one (list, copy, reveal).
"""

from __future__ import annotations

import hmac
import logging
import os
import secrets
from collections.abc import Callable

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from kashkul.ui.routes import picker_routes, window_routes

log = logging.getLogger(__name__)
TOKEN_VARIABLE = "KASHKUL_UI_TOKEN"
REARM_DELAY_MS = 400
MAX_REARM_DELAY_MS = 60_000
MAX_FAILURES = 5  # processes in a row that died before they were ready: stop retrying
STATE_PUSH_MS = 120


class Client(QObject):
    """One interface process of a role: started, connected, ready, finished.

    Events sent before it is ready wait in an outbox; delivering one starts the
    process when none is running.
    """

    finished = Signal()

    def __init__(self, role: str, launcher, token: str, parent=None):
        super().__init__(parent)
        self.role = role
        self._launcher = launcher
        self._token = token
        self.process: QProcess | None = None
        self.channel = None
        self.ready = False
        self._became_ready = False  # survives the socket closing before the process is reaped
        self.failures = 0  # in a row, before becoming ready
        self._outbox: list[dict] = []

    @property
    def running(self) -> bool:
        return self.process is not None

    @property
    def gave_up(self) -> bool:
        return self.failures >= MAX_FAILURES

    def start(self):
        if self.process is not None:
            return
        process = QProcess(self)
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert(TOKEN_VARIABLE, self._token)
        process.setProcessEnvironment(environment)
        process.setProcessChannelMode(QProcess.ProcessChannelMode.ForwardedErrorChannel)
        process.finished.connect(lambda *_: self._ended(process))
        process.errorOccurred.connect(lambda error: self._failed_to_start(process, error))
        argv = self._launcher.internal(f"--{self.role}")
        self._became_ready = False
        process.start(argv[0], argv[1:])
        self.process = process

    def attach(self, channel):
        self.channel = channel

    def detach(self, channel):
        if channel is self.channel:
            self.channel = None
            self.ready = False

    def mark_ready(self):
        self.ready = self._became_ready = True
        self.failures = 0
        outbox, self._outbox = self._outbox, []
        for message in outbox:
            self.send(message)

    def send(self, message: dict) -> bool:
        if not (self.channel and self.ready):
            return False
        self.channel.send(message)
        return True

    def deliver(self, message: dict):
        """Send now, or as soon as the process is ready (starting it if needed)."""
        if self.send(message):
            return
        self._outbox.append(message)
        if self.process is None:
            self.failures = 0  # an explicit request deserves a fresh attempt
            self.start()

    def clear_outbox(self):
        self._outbox.clear()

    def stop(self):
        self.send({"event": "quit"})
        process = self.process  # _ended clears the attribute while we wait
        if process is not None:
            process.waitForFinished(800)
            if process.state() != QProcess.ProcessState.NotRunning:
                process.kill()

    def _failed_to_start(self, process, error):
        log.warning("The %s process: %s", self.role, error.name)
        if error == QProcess.ProcessError.FailedToStart:
            # No "finished" signal follows a failed start; a missing program will not
            # appear by retrying, so give up at once.
            self.failures = MAX_FAILURES - 1
            self._ended(process, failed=True)

    def _ended(self, process, failed: bool = False):
        if process is not self.process:
            return
        failed = failed or not self._became_ready
        self.process = self.channel = None
        self.ready = False
        process.deleteLater()
        self.failures = self.failures + 1 if failed else 0
        if self.gave_up:
            log.error(
                "The %s failed %d times in a row; waiting for the next request", self.role, self.failures
            )
            self._outbox.clear()
        self.finished.emit()


class Hub(QObject):
    background_entered = Signal()  # the main window was closed to the background

    def __init__(self, server, application, launcher, *, quit_app: Callable[[], None], parent=None):
        super().__init__(parent)
        self._app = application
        self._quit_app = quit_app
        self._token = secrets.token_hex(24)
        self.picker = Client("picker", launcher, self._token, self)
        self.window = Client("window", launcher, self._token, self)
        self._routers = {
            "picker": picker_routes(application, show_window=self._show_from),
            "window": window_routes(
                application, present_picker=self.present_picker, quit_app=self._quit_later
            ),
        }
        self._picker_shown = False
        self._stopping = False
        self._push_timer = QTimer(self)
        self._push_timer.setSingleShot(True)
        self._push_timer.setInterval(STATE_PUSH_MS)
        self._push_timer.timeout.connect(self._push_state)
        self.picker.finished.connect(self._picker_finished)
        server.connected.connect(self._accept)
        application.changed.connect(self._push_timer.start)
        application.notice.connect(lambda notice: self.window.send({"event": "notice", "notice": notice}))
        application.settingsChanged.connect(self._settings_changed)

    # ------------------------------------------------------------ the quick picker

    def arm(self):
        """Start a picker in the background, ready to show at once."""
        if not self._stopping and not self.picker.gave_up:
            self.picker.start()

    def present_picker(self):
        """Show the picker; a second press while it is open closes it."""
        if self._picker_shown and self.picker.send({"event": "dismiss"}):
            return
        self.picker.clear_outbox()
        self._picker_shown = True
        self.picker.deliver({"event": "present", "state": self._app.snapshot()})

    def _picker_finished(self):
        self._picker_shown = False
        if self._stopping or self.picker.gave_up or not self._app.settings["pickerReady"]:
            return
        delay = min(REARM_DELAY_MS * 2**self.picker.failures, MAX_REARM_DELAY_MS)
        QTimer.singleShot(delay, self.arm)

    def _settings_changed(self, settings):
        if settings["pickerReady"]:
            self.arm()
        elif not self._picker_shown:
            self.picker.send({"event": "quit"})

    # ------------------------------------------------------------ the main window

    def show_window(self, panel: str | None = None, kind: str | None = None):
        """Open the main window (or bring it forward), optionally on a panel."""
        message = {"event": "open", "panel": panel, "kind": kind} if panel else {"event": "raise"}
        self.window.deliver(message)

    def toggle_window(self):
        if not self.window.send({"event": "background"}):
            self.show_window()

    def _show_from(self, params):
        self.show_window(params.get("panel"))
        return {"ok": True}

    def _quit_later(self):
        QTimer.singleShot(0, self._quit_app)

    # ------------------------------------------------------------ lifetime

    def stop(self):
        self._stopping = True
        self.picker.stop()
        self.window.stop()

    def _push_state(self):
        if not (self.window.ready or self._picker_shown):
            return
        message = {"event": "state", "state": self._app.snapshot()}
        self.window.send(message)
        if self._picker_shown:
            self.picker.send(message)

    # ------------------------------------------------------------ connections

    def _accept(self, channel):
        channel.message.connect(lambda message: self._received(channel, message))
        channel.closed.connect(lambda: self._closed(channel))

    def _client(self, channel) -> Client | None:
        return {"picker": self.picker, "window": self.window}.get(channel.role)

    def _closed(self, channel):
        client = self._client(channel)
        if client:
            client.detach(channel)
        channel.deleteLater()

    def _received(self, channel, message):
        client = self._client(channel)
        if client:
            self._from_client(client, channel, message)
        elif "command" in message:
            channel.send(self.command(message))
        elif message.get("hello") in {"picker", "window"} and hmac.compare_digest(
            str(message.get("token", "")), self._token
        ):
            channel.role = message["hello"]
            self._client(channel).attach(channel)
        else:
            log.warning("Rejected a local connection that did not identify itself")
            channel.close()

    def _from_client(self, client: Client, channel, message):
        if "method" in message:
            request_id = message.get("id")
            self._routers[client.role].dispatch(
                str(message["method"]),
                message.get("params"),
                lambda result: channel.send({"id": request_id, "result": result}),
            )
            return
        event = message.get("event")
        if event == "ready":
            client.mark_ready()
        elif event == "dismissed":
            self._picker_shown = False
        elif event == "background":
            self.background_entered.emit()

    # ------------------------------------------------------------ command line

    def command(self, message: dict) -> dict:
        """One command from another launch: ``kashkul``, ``--popup``, ``--add``, ``--pause``, ``--quit``."""
        name = message.get("command")
        if name == "show":
            self.show_window()
        elif name == "popup":
            self.present_picker()
        elif name == "add":
            return self._app.add_text(message.get("params") or {})
        elif name == "pause":
            self._app.update_settings({"recording": not self._app.settings["recording"]})
            return {"ok": True, "recording": self._app.settings["recording"]}
        elif name == "quit":
            self._quit_later()
        else:
            return {"ok": False, "error": {"code": "unknown_command"}}
        return {"ok": True}


def interface_token() -> str:
    """The token this process was started with, when it is an interface process."""
    return os.environ.pop(TOKEN_VARIABLE, "")
