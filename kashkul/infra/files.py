"""Small file helpers: atomic private writes and the JSON settings file."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from kashkul.core import settings as settings_model

log = logging.getLogger(__name__)


def write_private(path: Path, data: bytes, mode: int = 0o600) -> None:
    """Replace ``path`` atomically with ``data``, readable only by its owner by default."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


class SettingsFile:
    """Settings as readable JSON; a broken file is kept aside and defaults are used."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self) -> tuple[dict, bool]:
        """The normalized settings and whether the file existed."""
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return settings_model.defaults(), False
        except OSError as error:
            log.warning("Cannot read %s: %s", self.path, error)
            return settings_model.defaults(), True
        try:
            data = json.loads(text)
        except ValueError:
            backup = self.path.with_suffix(".invalid.json")
            log.warning("%s is not valid JSON; kept as %s", self.path, backup)
            os.replace(self.path, backup)
            return settings_model.defaults(), True
        return settings_model.normalize(data), True

    def save(self, settings: dict) -> None:
        text = json.dumps(settings, indent=2, ensure_ascii=False) + "\n"
        write_private(self.path, text.encode("utf-8"), 0o644)
