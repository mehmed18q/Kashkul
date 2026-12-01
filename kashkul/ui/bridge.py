"""The WebChannel adapter between a web page and a request dispatcher.

JavaScript sends ``{"id", "method", "params"}`` to ``request``; the dispatcher
(the Application's router in the main window, the socket to the main process in
the quick picker) answers through ``reply`` with the same id. Pushed updates
travel through ``event``. The bridge holds no business rules.
"""

from __future__ import annotations

import contextlib
import json
import logging
from typing import Protocol

from PySide6.QtCore import Property, QObject, Signal, Slot

log = logging.getLogger(__name__)


class Dispatcher(Protocol):
    def dispatch(self, method: str, params, respond) -> None: ...


class Bridge(QObject):
    reply = Signal(str)
    event = Signal(str)

    def __init__(self, dispatcher: Dispatcher, info: dict, parent=None):
        super().__init__(parent)
        self._dispatcher = dispatcher
        self._info = json.dumps(info)

    @Property(str, constant=True)
    def appInfo(self):
        return self._info

    @Slot(str)
    def request(self, text):
        try:
            message = json.loads(text)
            request_id = message["id"]
            method = str(message["method"])
            params = message.get("params") or {}
        except (ValueError, KeyError, TypeError):
            log.warning("Malformed request from the interface: %.200s", text)
            return
        self._dispatcher.dispatch(method, params, lambda result: self._reply(request_id, result))

    def push(self, kind: str, **payload):
        with contextlib.suppress(RuntimeError):  # the page went away during shutdown
            self.event.emit(json.dumps({"type": kind, **payload}, default=str))

    def _reply(self, request_id, result):
        with contextlib.suppress(RuntimeError):
            self.reply.emit(json.dumps({"id": request_id, "result": result}, default=str))
