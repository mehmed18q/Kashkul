"""Desktop integration: how to start Kashkul, its desktop entry and the login autostart.

``Launcher`` knows the command line that starts this installation (a source
checkout, a frozen build or an installed package), so the global shortcut and
the autostart entry run the same Kashkul with the same profile.
"""

from __future__ import annotations

import os
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path

from kashkul import APP_ID, APP_NAME
from kashkul.infra.files import write_private
from kashkul.resources import ICON, PACKAGE

ENTRY = """[Desktop Entry]
Type=Application
Version=1.0
Name={name}
GenericName=Clipboard manager
GenericName[fa]=مدیریت کلیپ‌بورد
Comment=Clipboard history, snippets and passwords
Comment[fa]=تاریخچهٔ کلیپ‌بورد، یادداشت‌ها و رمزها
Exec={command}
Icon={app_id}
Terminal=false
Categories=Utility;Security;
StartupNotify=false
StartupWMClass={name}
Keywords=clipboard;history;paste;snippet;password;vault;
Actions=picker;

[Desktop Action picker]
Name=Quick picker
Name[fa]=انتخاب سریع
Exec={picker}
"""
AUTOSTART = """[Desktop Entry]
Type=Application
Name={name}
Comment=Clipboard history, snippets and passwords
Exec={command}
Icon={app_id}
Terminal=false
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Delay=2
NoDisplay=true
"""


def _data_home() -> Path:
    value = os.environ.get("XDG_DATA_HOME")
    return Path(value) if value else Path.home() / ".local" / "share"


def _config_home() -> Path:
    value = os.environ.get("XDG_CONFIG_HOME")
    return Path(value) if value else Path.home() / ".config"


@dataclass(frozen=True, slots=True)
class Launcher:
    program: tuple[str, ...]  # the command that starts this installation
    home: Path | None = None  # a custom profile, forwarded to every command

    @classmethod
    def current(cls, home: Path | None = None) -> Launcher:
        if getattr(sys, "frozen", False):
            return cls((sys.executable,), home)
        script = PACKAGE.parent / "kashkul.sh"
        if script.is_file():
            return cls((str(script),), home)
        return cls((sys.executable, "-m", "kashkul"), home)

    def argv(self, *arguments: str) -> list[str]:
        profile = ("--home", str(self.home)) if self.home else ()
        return [*self.program, *profile, *arguments]

    def command(self, *arguments: str) -> str:
        return shlex.join(self.argv(*arguments))

    def internal(self, *arguments: str) -> list[str]:
        """Start another process of this same program directly (no shell wrapper)."""
        profile = ("--home", str(self.home)) if self.home else ()
        program = (
            [sys.executable]
            if getattr(sys, "frozen", False)
            else [sys.executable, str(PACKAGE.parent / "main.py")]
        )
        return [*program, *profile, *arguments]


def _write_if_changed(path: Path, data: bytes) -> bool:
    try:
        if path.is_file() and path.read_bytes() == data:
            return False
        write_private(path, data, 0o644)
        return True
    except OSError:
        return False


def register_source_run(launcher: Launcher, system: Path = Path("/usr/share/applications")) -> bool:
    """Install the per-user desktop entry and icon for a source checkout, so the
    taskbar shows Kashkul instead of "python". Skipped when a package provides them."""
    if getattr(sys, "frozen", False) or (system / f"{APP_ID}.desktop").exists():
        return False
    data = _data_home()
    entry = ENTRY.format(
        name=APP_NAME, app_id=APP_ID, command=launcher.command(), picker=launcher.command("--popup")
    )
    changed = _write_if_changed(data / "applications" / f"{APP_ID}.desktop", entry.encode())
    icon = data / "icons" / "hicolor" / "scalable" / "apps" / f"{APP_ID}.svg"
    return _write_if_changed(icon, ICON.read_bytes()) or changed


class Autostart:
    """The login autostart entry (``~/.config/autostart``), started in the background."""

    def __init__(self, launcher: Launcher, directory: Path | None = None):
        self._launcher = launcher
        self.path = (directory or _config_home() / "autostart") / f"{APP_ID}.desktop"

    @property
    def enabled(self) -> bool:
        return self.path.is_file()

    def apply(self, enabled: bool) -> bool:
        """Create or remove the entry; returns whether it now matches ``enabled``."""
        try:
            if not enabled:
                self.path.unlink(missing_ok=True)
                return True
            text = AUTOSTART.format(name=APP_NAME, app_id=APP_ID, command=self._launcher.command("--hidden"))
            _write_if_changed(self.path, text.encode())
            return self.path.is_file()
        except OSError:
            return False
