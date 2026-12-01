"""Command line entry point: parse arguments, talk to a running instance or compose one.

Everything above ``_compose`` uses the standard library only, so ``kashkul
--popup`` (run by the global shortcut on every press) reaches a running
instance in a few milliseconds.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from kashkul import APP_NAME, VERSION
from kashkul.client import InstanceLock, send_command
from kashkul.paths import AppPaths


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="kashkul", description=f"{APP_NAME}: clipboard history, snippets and passwords"
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {VERSION}")
    parser.add_argument("--home", type=Path, help="keep settings and data in this directory")
    parser.add_argument("--hidden", action="store_true", help="start in the tray")
    parser.add_argument("--popup", action="store_true", help="open (or close) the quick picker")
    parser.add_argument("--add", metavar="TEXT", help="save TEXT as a snippet ('-' reads standard input)")
    parser.add_argument("--title", default="", help="title for --add")
    parser.add_argument("--pause", action="store_true", help="pause or resume recording")
    parser.add_argument("--quit", action="store_true", help="quit the running instance")
    parser.add_argument("--picker", action="store_true", help=argparse.SUPPRESS)  # internal
    parser.add_argument("--window", action="store_true", help=argparse.SUPPRESS)  # internal
    parser.add_argument("--no-integration", action="store_true", help=argparse.SUPPRESS)  # tests
    return parser.parse_args(argv)


def _command(args) -> dict:
    if args.add is not None:
        text = sys.stdin.read() if args.add == "-" else args.add
        return {"command": "add", "params": {"text": text, "title": args.title}}
    for name in ("popup", "pause", "quit"):
        if getattr(args, name):
            return {"command": name}
    return {"command": "show"}


def choose_platform():
    """Run through XWayland on Wayland desktops, unless the user chose a platform.

    A Wayland client may read the clipboard only while it has keyboard focus, so a
    clipboard history would miss everything copied elsewhere. X11 clients are told
    about every change, and GNOME mirrors the Wayland clipboard into XWayland.
    """
    if os.environ.get("QT_QPA_PLATFORM") or os.environ.get("XDG_SESSION_TYPE") != "wayland":
        return
    if os.environ.get("DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"


def main(argv=None) -> int:
    args = parse_args(argv)
    paths = AppPaths.resolve(args.home)
    if args.picker or args.window:
        return _run_interface(paths, "picker" if args.picker else "window")
    command = _command(args)
    reply = send_command(paths.socket, command)
    if reply is not None:
        return _report(command, reply)
    if command["command"] in {"quit", "pause"}:
        print(f"{APP_NAME} is not running.", file=sys.stderr)
        return 1
    lock = InstanceLock(paths.prepare().socket)
    if not lock.acquire():
        # Another launch is starting up right now: give it a moment to listen.
        for _ in range(30):
            time.sleep(0.1)
            reply = send_command(paths.socket, command)
            if reply is not None:
                return _report(command, reply)
        print(f"{APP_NAME} is starting in another process.", file=sys.stderr)
        return 1
    try:
        return _compose(args, paths, command)
    finally:
        lock.release()


def _report(command: dict, reply: dict) -> int:
    if not reply.get("ok"):
        print(f"{APP_NAME}: {reply.get('error', {}).get('code', 'failed')}", file=sys.stderr)
        return 1
    if command["command"] == "pause":
        print("Recording" if reply.get("recording") else "Paused")
    return 0


def _qt_application(name: str):
    choose_platform()
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from kashkul import APP_ID
    from kashkul.resources import ICON

    QApplication.setApplicationName(APP_NAME)
    QApplication.setApplicationVersion(VERSION)
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    qt = QApplication([name])  # argv[0] becomes the X11 WM_CLASS instance name
    qt.setApplicationDisplayName(APP_NAME)
    qt.setDesktopFileName(APP_ID)
    qt.setWindowIcon(QIcon(str(ICON)))
    return qt


def _run_interface(paths: AppPaths, role: str) -> int:
    """An interface process started by the daemon: the quick picker or the main window."""
    from kashkul import logs
    from kashkul.ui.hub import interface_token

    token = interface_token()
    logs.configure(paths.logs, role)
    _qt_application("kashkul")
    if role == "picker":
        from kashkul.ui import picker

        return picker.run(paths.socket, token)
    from kashkul.ui import window

    return window.run(paths.socket, token, paths)


def _system_language() -> str:
    from PySide6.QtCore import QLocale

    return "fa" if QLocale.system().name().startswith("fa") else "en"


def _compose(args, paths: AppPaths, command: dict) -> int:
    """Build the daemon: clipboard, storage, keyring, shortcut, tray and the socket."""
    import signal

    from kashkul import logs

    logs.configure(paths.logs)
    qt = _qt_application("kashkul")
    qt.setQuitOnLastWindowClosed(False)  # the daemon has no window of its own

    from PySide6.QtCore import QTimer

    from kashkul.app import Application
    from kashkul.infra import shortcuts
    from kashkul.infra.database import EntryRepository
    from kashkul.infra.files import SettingsFile
    from kashkul.infra.vault import FileKeys, Keychain, SecretServiceKeys
    from kashkul.integration import Autostart, Launcher, register_source_run
    from kashkul.platform.clipboard import ClipboardWatcher, ClipboardWriter
    from kashkul.platform.ipc import IpcServer
    from kashkul.platform.tasks import TaskRunner
    from kashkul.ui.hub import Hub
    from kashkul.ui.tray import Tray

    launcher = Launcher.current(paths.custom_home)
    integrate = not args.no_integration
    if integrate:
        register_source_run(launcher)
    clipboard = qt.clipboard()
    tasks = TaskRunner()
    application = Application(
        paths=paths,
        repository=EntryRepository(paths.database),
        settings_file=SettingsFile(paths.settings),
        keychain=Keychain([SecretServiceKeys(), FileKeys(paths.key_file)]),
        shortcuts=shortcuts.for_desktop() if integrate else shortcuts.NoShortcuts(),
        autostart=Autostart(launcher, None if integrate else paths.config / "autostart"),
        launcher=launcher,
        writer=ClipboardWriter(clipboard),
        tasks=tasks,
    )
    server = IpcServer(paths.socket)
    if not server.listen():
        return 1
    hub = Hub(server, application, launcher, quit_app=qt.quit)
    tray = Tray(hub, application, qt.quit) if Tray.available() else None
    if tray:
        tray.show()
    watcher = ClipboardWatcher(clipboard, tasks)
    watcher.captured.connect(application.capture)
    application.boot(language=_system_language())
    watcher.read()  # whatever was copied before Kashkul started
    if command["command"] != "show" or not args.hidden:
        hub.command(command)
    if application.settings["pickerReady"]:
        hub.arm()

    # Ctrl+C or a service manager's SIGTERM quit cleanly (a copied password is cleared).
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, lambda *_: QTimer.singleShot(0, qt.quit))
    heartbeat = QTimer()
    heartbeat.timeout.connect(lambda: None)  # lets Python run signal handlers
    heartbeat.start(400)
    code = qt.exec()
    if tray:
        tray.hide()
    hub.stop()
    application.shutdown()
    server.close()
    return code
