"""Where Kashkul keeps things, following the XDG base directories.

``--home DIR`` (or ``$KASHKUL_HOME``) puts everything in one directory, which
keeps tests, screenshots and a second profile apart from the real one.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path


def _xdg(variable: str, fallback: str) -> Path:
    value = os.environ.get(variable)
    return Path(value) if value and Path(value).is_absolute() else Path.home() / fallback


@dataclass(frozen=True, slots=True)
class AppPaths:
    config: Path  # settings, window state, logs
    data: Path  # the database and, without a keyring, the vault key
    custom_home: Path | None = None

    @classmethod
    def resolve(cls, home: Path | None = None) -> AppPaths:
        home = home or (Path(os.environ["KASHKUL_HOME"]) if os.environ.get("KASHKUL_HOME") else None)
        if home:
            home = home.expanduser().resolve()
            return cls(home, home, home)
        return cls(
            _xdg("XDG_CONFIG_HOME", ".config") / "kashkul", _xdg("XDG_DATA_HOME", ".local/share") / "kashkul"
        )

    def prepare(self) -> AppPaths:
        for directory in {self.config, self.data}:
            directory.mkdir(parents=True, exist_ok=True)
            directory.chmod(0o700)
        return self

    @property
    def settings(self) -> Path:
        return self.config / "settings.json"

    @property
    def window_state(self) -> Path:
        return self.config / "window.ini"

    @property
    def logs(self) -> Path:
        return self.config / "logs"

    @property
    def database(self) -> Path:
        return self.data / "kashkul.db"

    @property
    def key_file(self) -> Path:
        return self.data / "vault.key"

    @property
    def socket(self) -> Path:
        """The private socket the running instance listens on, one per data directory."""
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        base = Path(runtime) if runtime and Path(runtime).is_dir() else Path(tempfile.gettempdir())
        digest = hashlib.sha256(str(self.data).encode()).hexdigest()[:12]
        return base / f"kashkul-{os.getuid()}-{digest}.sock"
