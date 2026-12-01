"""The interface-process side of the socket, shared by the quick picker and the main window.

An interface process connects to the daemon, introduces itself with its role
and token, and gives its window a dispatcher that forwards page requests over
the socket. Events from the daemon go to the window's ``handle``; the window
says when it is ready to be shown and when it is done.
"""

from __future__ import annotations

import itertools
import logging
from collections.abc import Callable

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

from kashkul import APP_NAME, AUTHOR, AUTHOR_URL, REPOSITORY, VERSION
from kashkul.platform.ipc import RemoteChannel

log = logging.getLogger(__name__)
INFO = {
    "name": APP_NAME,
    "version": VERSION,
    "author": AUTHOR,
    "authorUrl": AUTHOR_URL,
    "repository": REPOSITORY,
}


class RemoteDispatcher:
    """Forwards page requests to the daemon and hands its events on."""

    def __init__(self, channel: RemoteChannel):
        self._channel = channel
        self._pending = {}
        self._ids = itertools.count(1)
        self.on_event = lambda message: None
        channel.message.connect(self._received)

    def dispatch(self, method, params, respond):
        request_id = next(self._ids)
        self._pending[request_id] = respond
        self._channel.send({"id": request_id, "method": method, "params": params})

    def _received(self, message):
        if "id" in message and "result" in message:
            respond = self._pending.pop(message["id"], None)
            if respond:
                respond(message["result"])
        elif "event" in message:
            self.on_event(message)


class WithLocal:
    """A dispatcher that answers some methods itself and passes the rest on."""

    def __init__(self, inner, local: dict):
        self._inner = inner
        self._local = local

    def dispatch(self, method, params, respond):
        if method in self._local:
            respond(self._local[method](params if isinstance(params, dict) else {}))
        else:
            self._inner.dispatch(method, params, respond)


def run_interface(socket_path, token: str, role: str, make_window: Callable) -> int:
    """The body of an interface process: connect, build the window, run until it is done.

    ``make_window(dispatcher)`` returns a window with ``ready`` and ``ended(str)``
    signals and a ``handle(message)`` method for daemon events.
    """
    application = QApplication.instance()
    channel = RemoteChannel(socket_path)
    if not token or not channel.open():
        log.error("The %s could not reach Kashkul", role)
        return 1
    channel.send({"hello": role, "token": token})
    dispatcher = RemoteDispatcher(channel)
    window = make_window(dispatcher)
    dispatcher.on_event = window.handle
    window.ready.connect(lambda: channel.send({"event": "ready"}))

    def ended(event: str):
        channel.send({"event": event})
        channel.socket.waitForBytesWritten(300)
        application.quit()

    window.ended.connect(ended)
    channel.closed.connect(application.quit)  # the daemon went away
    code = application.exec()
    # Delete the window (and its web page, before the page's profile) while Qt can
    # still process the deletion, instead of leaving it to interpreter shutdown.
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return code
