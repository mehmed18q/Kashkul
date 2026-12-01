"""The main window process: the web interface over the daemon's socket.

The daemon starts this process when the window is asked for (see ``hub.py`` for
why it is a process of its own). Closing the window to the background ends the
process, recording carries on in the daemon. Requests go to the daemon through
the dispatcher; opening folders and links happens here, where the user is.
"""

from __future__ import annotations

import logging
import time

from PySide6.QtCore import QSettings, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import QMainWindow

from kashkul import APP_NAME
from kashkul.resources import ICON
from kashkul.ui.bridge import Bridge
from kashkul.ui.remote import INFO, WithLocal, run_interface
from kashkul.ui.web import create_page, document_url

log = logging.getLogger(__name__)
RELOAD_AFTER_CRASH_MS = 500  # doubled for each further crash within a minute
RELOAD_AFTER_CRASH_MAX_MS = 30_000


class MainWindow(QMainWindow):
    ready = Signal()  # the page is loaded and the window is on screen
    ended = Signal(str)  # "background" (closed, Kashkul keeps recording) or "closed"

    def __init__(self, dispatcher, paths):
        super().__init__()
        self._dispatcher = dispatcher
        self._paths = paths
        self._settings: dict = {}  # the latest settings the daemon pushed
        self._finishing = False
        self._page_ready = False
        self._crashes: list[float] = []
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(str(ICON)))
        self.resize(1180, 780)
        self.setMinimumSize(760, 520)
        self._geometry = QSettings(str(paths.window_state), QSettings.Format.IniFormat)
        if self._geometry.value("geometry"):
            self.restoreGeometry(self._geometry.value("geometry"))
        local = WithLocal(
            dispatcher,
            {
                "shell.openFolder": self._open_folder,
                "shell.openUrl": self._open_url,
                "shell.closeChoice": self._close_choice,
            },
        )
        self.bridge = Bridge(local, INFO, self)
        self.view, self.page = create_page(self, "index.html", self.bridge)
        self.setCentralWidget(self.view)
        self.page.loadFinished.connect(self._loaded)
        self.page.renderProcessTerminated.connect(self._interface_crashed)
        dispatcher.dispatch("state", {}, lambda state: self._settings.update(state.get("settings", {})))
        self.view.load(document_url("index.html"))

    def _loaded(self, ok: bool):
        first = not self._page_ready
        self._page_ready = ok
        if ok and first:
            self.bring_to_front()  # the first window of this process: it gets the focus
            self.ready.emit()

    def _interface_crashed(self, status, code):
        """A dead web process leaves a blank window; load the interface again."""
        if self._finishing:
            return
        now = time.monotonic()
        self._crashes = [at for at in self._crashes if now - at < 60] + [now]
        delay = min(RELOAD_AFTER_CRASH_MS * 2 ** (len(self._crashes) - 1), RELOAD_AFTER_CRASH_MAX_MS)
        log.error(
            "The interface process ended (%s, code %s); reloading in %.1fs", status.name, code, delay / 1000
        )
        QTimer.singleShot(delay, lambda: self.view.load(document_url("index.html")))

    # ------------------------------------------------------------ daemon events

    def handle(self, message: dict):
        event = message.get("event")
        if event == "state":
            self._settings.update(message["state"].get("settings", {}))
            self.bridge.push("state", state=message["state"])
        elif event == "notice":
            self.bridge.push("notice", notice=message["notice"])
        elif event == "raise":
            self.bring_to_front()
        elif event == "open":
            self.bring_to_front()
            self.bridge.push("open", panel=message.get("panel"), kind=message.get("kind"))
        elif event == "background":
            self.finish("background")
        elif event == "quit":
            self.finish("closed")

    def bring_to_front(self):
        self.show()
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
        QTimer.singleShot(
            400, lambda: log.info("Main window shown (keyboard focus: %s)", self.isActiveWindow())
        )

    # ------------------------------------------------------------ shell commands

    def _open_folder(self, params):
        folders = {"data": self._paths.data, "config": self._paths.config, "logs": self._paths.logs}
        folder = folders.get(params.get("which"), self._paths.data)
        return {"ok": QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))}

    def _open_url(self, params):
        url = QUrl(str(params.get("url", "")))
        if url.scheme() not in {"https", "http"}:
            return {"ok": False}
        return {"ok": QDesktopServices.openUrl(url)}

    # ------------------------------------------------------------ closing

    def closeEvent(self, event):
        if self._finishing:
            event.accept()
            return
        event.ignore()
        action = self._settings.get("closeAction", "ask")
        if action == "ask" and self._page_ready:
            self.bridge.push("close-request")
        elif action == "quit":
            self._quit_kashkul()
        else:
            self.finish("background")

    def _close_choice(self, params):
        choice = params.get("choice")
        if choice not in {"background", "quit"}:
            return {"ok": True}
        if params.get("remember"):
            self._dispatcher.dispatch("settings.update", {"closeAction": choice}, lambda _result: None)
        if choice == "quit":
            QTimer.singleShot(0, self._quit_kashkul)
        else:
            QTimer.singleShot(0, lambda: self.finish("background"))
        return {"ok": True}

    def _quit_kashkul(self):
        """Quit everything: the daemon answers by telling this window to close."""
        self._dispatcher.dispatch("app.quit", {}, lambda _result: None)

    def finish(self, how: str):
        if self._finishing:
            return
        self._finishing = True
        self._geometry.setValue("geometry", self.saveGeometry())
        self._geometry.sync()
        self.hide()
        self.ended.emit(how)


def run(socket_path, token: str, paths) -> int:
    """The body of a main-window process (``kashkul --window``)."""
    return run_interface(socket_path, token, "window", lambda dispatcher: MainWindow(dispatcher, paths))
