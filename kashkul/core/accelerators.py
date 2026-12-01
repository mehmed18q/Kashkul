"""Keyboard shortcuts in GTK/GNOME accelerator syntax, e.g. ``<Control><Alt>v``.

The interface records a shortcut as a physical key code (``KeyV``) plus
modifiers, so the result is the same on a Persian or an English layout. This
module turns that into the canonical accelerator string, back into a label
(``Ctrl+Alt+V``) and compares accelerators written in different spellings.
"""

from __future__ import annotations

import re

MODIFIER_ORDER = ("Control", "Shift", "Alt", "Super")
_MODIFIER_ALIASES = {
    "control": "Control",
    "ctrl": "Control",
    "primary": "Control",
    "shift": "Shift",
    "alt": "Alt",
    "mod1": "Alt",
    "super": "Super",
    "mod4": "Super",
    "meta": "Super",
    "hyper": "Super",
}
_LABELS = {"Control": "Ctrl", "Shift": "Shift", "Alt": "Alt", "Super": "Super"}
_TOKEN = re.compile(r"<([^>]+)>")
_KEY = re.compile(r"^[A-Za-z0-9_]+$")

# Physical key codes (KeyboardEvent.code) → X keysym names.
_CODES = {
    "Space": "space",
    "Enter": "Return",
    "Tab": "Tab",
    "Backspace": "BackSpace",
    "Insert": "Insert",
    "Delete": "Delete",
    "Home": "Home",
    "End": "End",
    "PageUp": "Page_Up",
    "PageDown": "Page_Down",
    "ArrowUp": "Up",
    "ArrowDown": "Down",
    "ArrowLeft": "Left",
    "ArrowRight": "Right",
    "Backquote": "grave",
    "Minus": "minus",
    "Equal": "equal",
    "BracketLeft": "bracketleft",
    "BracketRight": "bracketright",
    "Backslash": "backslash",
    "Semicolon": "semicolon",
    "Quote": "apostrophe",
    "Comma": "comma",
    "Period": "period",
    "Slash": "slash",
}
_KEY_LABELS = {
    "space": "Space",
    "Return": "Enter",
    "BackSpace": "Backspace",
    "Page_Up": "PgUp",
    "Page_Down": "PgDn",
    "grave": "`",
    "minus": "-",
    "equal": "=",
    "bracketleft": "[",
    "bracketright": "]",
    "backslash": "\\",
    "semicolon": ";",
    "apostrophe": "'",
    "comma": ",",
    "period": ".",
    "slash": "/",
    "Up": "↑",
    "Down": "↓",
    "Left": "←",
    "Right": "→",
}
# Shortcuts applications rely on. A global shortcut takes the keys away from
# every application, so choosing one of these deserves a warning.
CONVENTIONS = {
    "<Control>c": "Copy",
    "<Control>x": "Cut",
    "<Control>v": "Paste",
    "<Control>z": "Undo",
    "<Control>a": "Select all",
    "<Control>s": "Save",
    "<Control>f": "Find",
    "<Control><Shift>c": "Copy in terminals",
    "<Control><Shift>v": "Paste in terminals",
    "<Control><Shift>t": "Reopen a closed tab",
    "<Shift>Insert": "Paste",
    "<Control>Insert": "Copy",
}
_FUNCTION_KEY = re.compile(r"^F([1-9]|1[0-9]|2[0-4])$")


def parse(accelerator) -> tuple[frozenset[str], str] | None:
    """Modifiers and key of an accelerator, or None if it is not one."""
    if not isinstance(accelerator, str):
        return None
    modifiers = set()
    for name in _TOKEN.findall(accelerator):
        canonical = _MODIFIER_ALIASES.get(name.lower())
        if canonical is None:
            return None
        modifiers.add(canonical)
    key = _TOKEN.sub("", accelerator).strip()
    if not key or not _KEY.match(key):
        return None
    if len(key) == 1:
        key = key.lower()
    return frozenset(modifiers), key


def is_valid(accelerator) -> bool:
    """A usable global shortcut: a key plus Ctrl, Alt or Super (or a function key)."""
    parsed = parse(accelerator)
    if not parsed:
        return False
    modifiers, key = parsed
    return bool(modifiers - {"Shift"}) or bool(_FUNCTION_KEY.match(key))


def build(modifiers, key: str) -> str:
    ordered = [m for m in MODIFIER_ORDER if m in modifiers]
    return "".join(f"<{m}>" for m in ordered) + key


def normalize(accelerator: str) -> str:
    parsed = parse(accelerator)
    return build(*parsed) if parsed else accelerator


def same(first, second) -> bool:
    a, b = parse(first), parse(second)
    return a is not None and a == b


def from_code(code: str, *, ctrl=False, shift=False, alt=False, super_=False) -> str | None:
    """The accelerator for a recorded key press, or None for keys that cannot be bound."""
    if code.startswith("Key") and len(code) == 4:
        key = code[3].lower()
    elif code.startswith("Digit") and len(code) == 6:
        key = code[5]
    elif _FUNCTION_KEY.match(code):
        key = code
    else:
        key = _CODES.get(code)
    if key is None:
        return None
    flags = {"Control": ctrl, "Shift": shift, "Alt": alt, "Super": super_}
    accelerator = build({name for name, on in flags.items() if on}, key)
    return accelerator if is_valid(accelerator) else None


def conventional_uses(accelerator) -> list[str]:
    """What applications usually do with ``accelerator`` (empty when it is free)."""
    return [use for keys, use in CONVENTIONS.items() if same(keys, accelerator)]


def label(accelerator: str) -> str:
    """A readable label such as ``Ctrl+Alt+V``."""
    parsed = parse(accelerator)
    if not parsed:
        return accelerator
    modifiers, key = parsed
    names = [_LABELS[m] for m in MODIFIER_ORDER if m in modifiers]
    return "+".join([*names, _KEY_LABELS.get(key, key.upper() if len(key) == 1 else key)])
