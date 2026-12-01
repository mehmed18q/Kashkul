"""The quick picker process: one frameless window, shown once, then gone.

It loads ``picker.html`` while hidden and waits. When the main process says
``present``, it shows the window on the screen under the mouse (this first
window of the process gets keyboard focus, see ``hub.py``). Picking an entry,
Escape or clicking elsewhere closes it, and the process exits; the main process
starts the next one in the background.

The window does not know where its data comes from: it is given a dispatcher.
In a picker process that is ``remote.RemoteDispatcher`` (requests travel over
the socket to the daemon); the screenshot script hands it the router directly.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from kashkul import APP_NAME
from kashkul.resources import ICON
from kashkul.ui.bridge import Bridge
from kashkul.ui.remote import INFO, WithLocal, run_interface
from kashkul.ui.web import create_page, document_url

log = logging.getLogger(__name__)
SIZE = (640, 560)
TOP_FRACTION = 0.18  # where the window sits on the screen, like a launcher
SETTLE_MS = 250  # focus changes right after showing are the window manager settling


class PickerWindow(QWidget):
    ready = Signal()  # the page is loaded: the window can be shown instantly
    ended = Signal(str)  # "dismissed": the user is done (picked, escaped or clicked away)

    def __init__(self, dispatcher):
        super().__init__()
        self._was_active = False
        self._closing = False
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(str(ICON)))
        self.setWindowFlags(
            Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.resize(*SIZE)
        local = WithLocal(dispatcher, {"picker.dismiss": self._dismiss_request})
        self.bridge = Bridge(local, INFO, self)
        self.view, self.page = create_page(self, "picker.html", self.bridge)
        self.page.setBackgroundColor(QColor(0, 0, 0, 0))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view)
        self.page.loadFinished.connect(self._loaded)
        self.view.load(document_url("picker.html"))

    def _loaded(self, ok):
        if ok:
            self.ready.emit()
        else:
            log.error("The quick picker page did not load")
            QApplication.exit(1)

    def handle(self, message: dict):
        """An event from the main process."""
        kind = message.get("event")
        if kind == "present":
            self.present()
            self.bridge.push("present", state=message.get("state"))
        elif kind == "state":
            self.bridge.push("state", state=message.get("state"))
        elif kind == "dismiss":
            self.bridge.push("dismiss")
        elif kind == "quit":
            self.finish()

    def present(self):
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        width, height = min(SIZE[0], area.width() - 32), min(SIZE[1], area.height() - 32)
        self.resize(width, height)
        self.move(
            area.x() + (area.width() - width) // 2,
            area.y() + int((area.height() - height) * TOP_FRACTION),
        )
        self.show()
        self.raise_()
        self.activateWindow()
        QTimer.singleShot(SETTLE_MS, self._settled)

    def _settled(self):
        if not self.isActiveWindow():
            self.activateWindow()  # some window managers need a second request once mapped
        self._was_active = self._was_active or self.isActiveWindow()
        log.info(
            "Quick picker shown on %s (keyboard focus: %s)",
            QGuiApplication.platformName(),
            self.isActiveWindow(),
        )

    def changeEvent(self, event):
        if event.type() == QEvent.Type.ActivationChange:
            if self.isActiveWindow():
                self._was_active = True
            elif self._was_active and self.isVisible():
                self.finish()  # clicked somewhere else
        super().changeEvent(event)

    def _dismiss_request(self, _params):
        QTimer.singleShot(0, self.finish)
        return {"ok": True}

    def finish(self):
        if self._closing:
            return
        self._closing = True
        self.hide()
        self.ended.emit("dismissed")


def run(socket_path, token: str) -> int:
    """The body of a picker process (``kashkul --picker``)."""
    return run_interface(socket_path, token, "picker", PickerWindow)
