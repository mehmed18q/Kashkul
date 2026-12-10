"""Named commands: how interface requests reach the Application.

The main window's WebChannel bridge and the quick picker's socket both speak the
same request format (``method`` + ``params``) and dispatch through a
``Router``. The picker gets a narrower router: it can list, copy and reveal,
but not edit, delete or change settings.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable

log = logging.getLogger(__name__)
Respond = Callable[[dict], None]


class Router:
    def __init__(self, sync: dict[str, Callable] | None = None, deferred: dict[str, Callable] | None = None):
        self._sync = dict(sync or {})
        self._deferred = dict(deferred or {})  # handlers that call respond() themselves

    def extend(
        self, sync: dict[str, Callable] | None = None, deferred: dict[str, Callable] | None = None
    ) -> Router:
        return Router({**self._sync, **(sync or {})}, {**self._deferred, **(deferred or {})})

    def only(self, methods: Iterable[str]) -> Router:
        allowed = set(methods)
        return Router(
            {k: v for k, v in self._sync.items() if k in allowed},
            {k: v for k, v in self._deferred.items() if k in allowed},
        )

    def dispatch(self, method: str, params, respond: Respond) -> None:
        params = params if isinstance(params, dict) else {}
        try:
            if method in self._sync:
                respond(self._sync[method](params))
            elif method in self._deferred:
                self._deferred[method](params, respond)
            else:
                respond({"ok": False, "error": {"code": "unknown_method", "method": method}})
        except Exception as error:
            log.exception("Request %s failed", method)
            respond({"ok": False, "error": {"code": "internal", "detail": str(error)}})


def application_routes(app) -> Router:
    return Router(
        sync={
            "state": app.snapshot,
            "entries.query": app.query,
            "entry.get": app.get,
            "entry.add": app.add_text,
            "entry.update": app.update,
            "entry.pin": app.pin,
            "entry.delete": app.delete,
            "entry.restore": app.restore,
            "card.save": app.save_card,
            "card.parse": app.parse_card,
            "card.format": app.format_card,
            "history.clear": app.clear_history,
            "password.generate": app.generate_password,
            "password.strength": app.password_strength,
            "settings.update": app.update_settings,
            "shortcut.record": app.record_shortcut,
            "shell.copyText": app.copy_text,
        },
        deferred={
            "entry.copy": app.copy,
            "secret.save": app.save_secret,
            "secret.reveal": app.reveal,
            "vault.open": app.open_vault,
        },
    )


PICKER_METHODS = ("state", "entries.query", "entry.copy", "entry.pin", "secret.reveal")


def picker_routes(app, *, show_window) -> Router:
    """What the quick picker may do: list, copy, pin, reveal, and open the main window."""
    return application_routes(app).only(PICKER_METHODS).extend(sync={"window.show": show_window})


def window_routes(app, *, present_picker, quit_app) -> Router:
    """Everything, plus the daemon's own commands the main window offers."""
    return application_routes(app).extend(
        sync={
            "picker.open": lambda _params: present_picker() or {"ok": True},
            "app.quit": lambda _params: quit_app() or {"ok": True},
        }
    )
