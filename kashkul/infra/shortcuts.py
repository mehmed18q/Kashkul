"""The global shortcut that opens the quick picker.

On Wayland an application cannot listen to keys it has no focus for, so the
desktop owns the shortcut and runs ``kashkul --popup`` when it is pressed. Each
desktop stores shortcuts differently; ``ShortcutBackend`` hides that. GNOME
(and Ubuntu, Pop, Budgie on GNOME settings) gets a custom keybinding through
gsettings; other desktops get instructions to bind the command themselves.
"""

from __future__ import annotations

import ast
import logging
import os
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from kashkul.core import accelerators

log = logging.getLogger(__name__)
MEDIA_KEYS = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM_SCHEMA = f"{MEDIA_KEYS}.custom-keybinding"
CUSTOM_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/kashkul/"
CUSTOM_ROOT = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"
# Schemas whose keys are system shortcuts that a new binding could collide with.
SYSTEM_SCHEMAS = (
    "org.gnome.desktop.wm.keybindings",
    "org.gnome.shell.keybindings",
    "org.gnome.mutter.keybindings",
    "org.gnome.mutter.wayland.keybindings",
    MEDIA_KEYS,
)


@dataclass(frozen=True, slots=True)
class ShortcutStatus:
    backend: str
    state: str  # "active" | "off" | "manual" | "error"
    accelerator: str = ""
    command: str = ""
    conflicts: tuple[str, ...] = field(default_factory=tuple)
    detail: str = ""

    def as_dict(self) -> dict:
        return {
            "backend": self.backend,
            "state": self.state,
            "accelerator": self.accelerator,
            "label": accelerators.label(self.accelerator) if self.accelerator else "",
            "command": self.command,
            "conflicts": list(self.conflicts),
            "detail": self.detail,
        }


class ShortcutBackend(Protocol):
    name: str

    def apply(self, accelerator: str, command: str) -> ShortcutStatus:
        """Bind ``accelerator`` to ``command`` (replacing an earlier binding). May block."""

    def remove(self) -> ShortcutStatus: ...


Runner = Callable[[Sequence[str]], str]


def run_gsettings(arguments: Sequence[str]) -> str:
    completed = subprocess.run(
        ["gsettings", *arguments], capture_output=True, text=True, timeout=5, check=True
    )
    return completed.stdout.strip()


def _strings(value: str) -> list[str]:
    """Parse a GVariant string array as printed by gsettings (``@as []`` or ``['a', 'b']``)."""
    value = value.strip().removeprefix("@as").strip()
    try:
        parsed = ast.literal_eval(value)
    except (ValueError, SyntaxError):
        return []
    return [str(item) for item in parsed] if isinstance(parsed, list) else []


def _quoted(value: str) -> str:
    """A GVariant string literal. gsettings only treats unparsable input as plain text,
    so a command that starts with a quote (a path with spaces) must be quoted here."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _variant(items: Sequence[str]) -> str:
    return "[" + ", ".join(_quoted(item) for item in items) + "]" if items else "@as []"


class GnomeShortcuts:
    name = "gnome"

    def __init__(self, run: Runner = run_gsettings):
        self._run = run

    @staticmethod
    def detect() -> bool:
        desktops = os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":")
        return "gnome" in desktops and shutil.which("gsettings") is not None

    def _custom_list(self) -> list[str]:
        return _strings(self._run(["get", MEDIA_KEYS, "custom-keybindings"]))

    def _custom(self, path: str, key: str) -> str:
        value = self._run(["get", f"{CUSTOM_SCHEMA}:{path}", key])
        try:
            return str(ast.literal_eval(value))
        except (ValueError, SyntaxError):
            return value.strip("'")

    def conflicts(self, accelerator: str) -> list[str]:
        """Names of other shortcuts that already use ``accelerator``."""
        found = []
        for schema in SYSTEM_SCHEMAS:
            try:
                listing = self._run(["list-recursively", schema])
            except (subprocess.SubprocessError, OSError):
                continue
            for line in listing.splitlines():
                parts = line.split(" ", 2)
                if len(parts) != 3:
                    continue
                values = (
                    _strings(parts[2])
                    if parts[2].lstrip().startswith(("[", "@as"))
                    else [parts[2].strip("'")]
                )
                if any(accelerators.same(value, accelerator) for value in values):
                    found.append(parts[1])
        for path in self._custom_list():
            if path == CUSTOM_PATH:
                continue
            if accelerators.same(self._custom(path, "binding"), accelerator):
                found.append(self._custom(path, "name") or path)
        return found

    def apply(self, accelerator: str, command: str) -> ShortcutStatus:
        try:
            conflicts = tuple(self.conflicts(accelerator))
            paths = self._custom_list()
            if CUSTOM_PATH not in paths:
                self._run(["set", MEDIA_KEYS, "custom-keybindings", _variant([*paths, CUSTOM_PATH])])
            schema = f"{CUSTOM_SCHEMA}:{CUSTOM_PATH}"
            self._run(["set", schema, "name", _quoted("Kashkul quick picker")])
            self._run(["set", schema, "command", _quoted(command)])
            self._run(["set", schema, "binding", _quoted(accelerator)])
        except (subprocess.SubprocessError, OSError) as error:
            log.warning("Registering the GNOME shortcut failed: %s", error)
            return ShortcutStatus(self.name, "error", accelerator, command, detail=str(error))
        return ShortcutStatus(self.name, "active", accelerator, command, conflicts)

    def remove(self) -> ShortcutStatus:
        try:
            paths = self._custom_list()
            if CUSTOM_PATH in paths:
                remaining = [path for path in paths if path != CUSTOM_PATH]
                self._run(["set", MEDIA_KEYS, "custom-keybindings", _variant(remaining)])
            for key in ("name", "command", "binding"):
                self._run(["reset", f"{CUSTOM_SCHEMA}:{CUSTOM_PATH}", key])
        except (subprocess.SubprocessError, OSError) as error:
            return ShortcutStatus(self.name, "error", detail=str(error))
        return ShortcutStatus(self.name, "off")


class ManualShortcuts:
    """Desktops Kashkul cannot configure: show the command to bind in their settings."""

    name = "manual"

    def apply(self, accelerator: str, command: str) -> ShortcutStatus:
        return ShortcutStatus(self.name, "manual", accelerator, command)

    def remove(self) -> ShortcutStatus:
        return ShortcutStatus(self.name, "off")


class NoShortcuts:
    """Used by tests and screenshots: never touches the desktop."""

    name = "none"

    def apply(self, accelerator: str, command: str) -> ShortcutStatus:
        return ShortcutStatus(self.name, "active", accelerator, command)

    def remove(self) -> ShortcutStatus:
        return ShortcutStatus(self.name, "off")


def for_desktop() -> ShortcutBackend:
    return GnomeShortcuts() if GnomeShortcuts.detect() else ManualShortcuts()
