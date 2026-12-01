"""The system clipboard: noticing new content and putting content back.

On GNOME Wayland only the focused window may read the clipboard, so Kashkul
runs through XWayland, where every client is told about clipboard changes
(GNOME mirrors the Wayland clipboard there). See ``desktop.choose_platform``.

Everything Kashkul writes carries a private token, so it can later tell
whether the clipboard still holds its own copy (to clear a copied password
only if nothing else was copied since).
"""

from __future__ import annotations

import logging
import os

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMimeData, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QClipboard, QImage

from kashkul.core.capture import Captured
from kashkul.core.entries import Kind, image_digest, text_digest

log = logging.getLogger(__name__)
SECRET_HINT = "x-kde-passwordManagerHint"  # the mark password managers put on copied secrets
TOKEN_MIME = "application/x-kashkul-token"
SETTLE_MS = 120  # owners often announce several changes in a row; read once they settle
THUMBNAIL = (480, 320)


def encode_png(image: QImage) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data.data())


def thumbnail(image: QImage) -> bytes:
    if image.width() > THUMBNAIL[0] or image.height() > THUMBNAIL[1]:
        image = image.scaled(
            *THUMBNAIL,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    return encode_png(image)


def capture_image(image: QImage, sensitive: bool) -> Captured:
    """Encode an image off the interface thread: digest of its pixels, PNG and thumbnail."""
    pixels = image.convertToFormat(QImage.Format.Format_RGBA8888)
    raw = bytes(pixels.constBits())[: pixels.sizeInBytes()]
    return Captured(
        Kind.IMAGE,
        image_digest(raw, image.width(), image.height()),
        image=encode_png(image),
        thumbnail=thumbnail(image),
        width=image.width(),
        height=image.height(),
        sensitive=sensitive,
    )


class ClipboardWatcher(QObject):
    """Emits ``captured`` with the content of every clipboard change."""

    captured = Signal(object)  # Captured

    def __init__(self, clipboard: QClipboard, tasks, parent=None):
        super().__init__(parent)
        self._clipboard = clipboard
        self._tasks = tasks
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(SETTLE_MS)
        self._settle.timeout.connect(self.read)
        clipboard.dataChanged.connect(self._settle.start)

    def read(self):
        """Read the current clipboard now (also used once at start)."""
        mime = self._clipboard.mimeData(QClipboard.Mode.Clipboard)
        if mime is None or not mime.formats():
            return
        sensitive = bytes(mime.data(SECRET_HINT).data()).strip() == b"secret"
        text = mime.text() if mime.hasText() else ""
        if text.strip():
            self.captured.emit(Captured(Kind.TEXT, text_digest(text), text=text, sensitive=sensitive))
        elif mime.hasImage():
            image = QImage(self._clipboard.image())
            if image.isNull():
                return
            self._tasks.run(capture_image, image.copy(), sensitive, callback=self._image_ready)

    def _image_ready(self, result):
        if isinstance(result, Exception):
            log.warning("Reading a copied image failed: %s", result)
            return
        self.captured.emit(result)


class ClipboardWriter:
    def __init__(self, clipboard: QClipboard):
        self._clipboard = clipboard
        self._token = b""

    def _publish(self, mime: QMimeData) -> bytes:
        self._token = os.urandom(12).hex().encode()
        mime.setData(TOKEN_MIME, self._token)
        self._clipboard.setMimeData(mime, QClipboard.Mode.Clipboard)
        return self._token

    def text(self, text: str, *, secret: bool = False) -> bytes:
        mime = QMimeData()
        mime.setText(text)
        if secret:
            mime.setData(SECRET_HINT, b"secret")
        return self._publish(mime)

    def image(self, png: bytes) -> bytes:
        mime = QMimeData()
        mime.setImageData(QImage.fromData(png))
        mime.setData("image/png", png)
        return self._publish(mime)

    def holds(self, token: bytes) -> bool:
        """Whether the clipboard still holds the copy identified by ``token``."""
        mime = self._clipboard.mimeData(QClipboard.Mode.Clipboard)
        return bool(token) and mime is not None and bytes(mime.data(TOKEN_MIME).data()) == token

    def clear(self, token: bytes) -> bool:
        """Empty the clipboard if it still holds ``token``'s copy.

        Kashkul keeps owning an empty clipboard instead of releasing it: on GNOME a
        released clipboard is restored from a saved copy, which would bring the
        password back.
        """
        if not self.holds(token):
            return False
        mime = QMimeData()
        mime.setText("")
        mime.setData(SECRET_HINT, b"secret")
        self._publish(mime)
        return True
