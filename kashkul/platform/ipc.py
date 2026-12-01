"""The private socket of the running instance: JSON lines over a Unix socket.

Two kinds of peers connect: command-line launches (see ``kashkul.client``)
send one command and get one reply; the quick picker process authenticates
with the token it was started with, then sends requests and receives replies
and events, like the main window's bridge does.
"""

from __future__ import annotations

import contextlib
import json
import logging
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

log = logging.getLogger(__name__)
MAX_LINE = 64 * 1024 * 1024


class Channel(QObject):
    """One connected peer: newline-delimited JSON in both directions."""

    message = Signal(dict)
    closed = Signal()

    def __init__(self, connection: QLocalSocket, parent=None):
        super().__init__(parent)
        self.socket = connection
        self.role = None
        self._buffer = b""
        connection.setParent(self)
        connection.readyRead.connect(self._read)
        connection.disconnected.connect(self.closed)

    def send(self, payload: dict) -> None:
        if self.socket.state() != QLocalSocket.LocalSocketState.ConnectedState:
            return
        self.socket.write(json.dumps(payload, default=str).encode() + b"\n")
        self.socket.flush()

    def close(self):
        self.socket.disconnectFromServer()

    def _read(self):
        self._buffer += bytes(self.socket.readAll().data())
        if len(self._buffer) > MAX_LINE:
            log.warning("Dropping an oversized message from a local peer")
            self.socket.abort()
            return
        while b"\n" in self._buffer:
            line, self._buffer = self._buffer.split(b"\n", 1)
            try:
                payload = json.loads(line)
            except ValueError:
                continue
            if isinstance(payload, dict):
                self.message.emit(payload)


class IpcServer(QObject):
    """Accepts peers on the instance socket; each arrives as a ``Channel``."""

    connected = Signal(object)  # Channel

    def __init__(self, path: Path, parent=None):
        super().__init__(parent)
        self.path = path
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._accept)

    def listen(self) -> bool:
        QLocalServer.removeServer(str(self.path))  # a leftover from a crashed owner
        if not self._server.listen(str(self.path)):
            log.error("Cannot listen on %s: %s", self.path, self._server.errorString())
            return False
        with contextlib.suppress(OSError):
            self.path.chmod(0o600)
        return True

    def close(self):
        self._server.close()

    def _accept(self):
        while self._server.hasPendingConnections():
            self.connected.emit(Channel(self._server.nextPendingConnection(), self))


class RemoteChannel(Channel):
    """The picker's side: a channel that connects itself to the instance socket."""

    def __init__(self, path: Path, parent=None):
        super().__init__(QLocalSocket(), parent)
        self._path = path

    def open(self, timeout_ms: int = 3000) -> bool:
        self.socket.connectToServer(str(self._path))
        return self.socket.waitForConnected(timeout_ms)
