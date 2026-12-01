"""Settings: defaults and validation of untrusted values (the file, the interface).

Every field is checked on its own; an invalid value falls back to its default
without affecting the others, so a hand-edited file can never stop Kashkul.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from kashkul.core import accelerators


@dataclass(frozen=True, slots=True)
class Field:
    default: object
    accepts: Callable[[object], bool]


def _choice(*options) -> Callable[[object], bool]:
    return lambda value: value in options


def _boolean(value) -> bool:
    return isinstance(value, bool)


def _integer(low: int, high: int) -> Callable[[object], bool]:
    return lambda value: isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


FIELDS: dict[str, Field] = {
    # appearance
    "language": Field("en", _choice("en", "fa")),
    "theme": Field("auto", _choice("auto", "light", "dark")),
    "palette": Field("ocean", _choice("ocean", "forest", "violet", "rose", "amber", "slate")),
    "density": Field("comfortable", _choice("comfortable", "compact")),
    # history
    "recording": Field(True, _boolean),
    "captureImages": Field(True, _boolean),
    "ignoreSensitive": Field(True, _boolean),
    "historyLimit": Field(500, _integer(0, 100_000)),
    "historyDays": Field(0, _integer(0, 3650)),
    "maxTextKB": Field(512, _integer(1, 16_384)),
    "maxImageMB": Field(16, _integer(1, 256)),
    # passwords
    "clearSecretAfter": Field(30, _integer(0, 3600)),
    "hideSecretAfter": Field(20, _integer(0, 3600)),
    # quick picker and desktop
    "hotkey": Field("<Control><Alt>v", accelerators.is_valid),
    "hotkeyEnabled": Field(True, _boolean),
    "autostart": Field(True, _boolean),
    "pickerReady": Field(True, _boolean),
    "closeAction": Field("ask", _choice("ask", "background", "quit")),
    "confirmDelete": Field(True, _boolean),
    # remembered view choices
    "sort": Field("recent", _choice("recent", "created", "copies", "title")),
    "view": Field("all", lambda value: isinstance(value, str) and len(value) < 40),
}


def defaults() -> dict:
    return {key: field.default for key, field in FIELDS.items()}


def normalize(data) -> dict:
    """A complete, valid settings dict from anything (missing or wrong fields get defaults)."""
    source = data if isinstance(data, dict) else {}
    settings = defaults()
    for key, field in FIELDS.items():
        if key in source and field.accepts(source[key]):
            settings[key] = source[key]
    settings["hotkey"] = accelerators.normalize(settings["hotkey"])
    return settings


def merge(current: dict, patch) -> tuple[dict, set[str]]:
    """Apply the valid fields of ``patch``; returns the new settings and the changed keys."""
    if not isinstance(patch, dict):
        return dict(current), set()
    valid = {k: v for k, v in patch.items() if k in FIELDS and FIELDS[k].accepts(v)}
    merged = normalize({**current, **valid})
    return merged, {key for key in FIELDS if merged[key] != current.get(key)}
