"""Fakes for the Application's collaborators, so tests never touch the desktop."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication  # noqa: E402

from kashkul.core import settings as settings_model  # noqa: E402
from kashkul.infra.shortcuts import ShortcutStatus  # noqa: E402
from kashkul.infra.vault import KeyResult, VaultError  # noqa: E402


def qt_app():
    return QCoreApplication.instance() or QCoreApplication([])


class Clock:
    def __init__(self, now: float = 1_800_000_000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float):
        self.now += seconds


class ImmediateTasks:
    """Runs work synchronously, delivering results (or exceptions) to the callback."""

    def run(self, function, *args, callback=None):
        try:
            result = function(*args)
        except Exception as error:  # noqa: BLE001 - mirror TaskRunner, which passes errors on
            result = error
        if callback:
            callback(result)

    def shutdown(self, wait=False):
        pass


class MemorySettings:
    def __init__(self, data=None):
        self.data = data
        self.saved = []

    def load(self):
        if self.data is None:
            return settings_model.defaults(), False
        return settings_model.normalize(self.data), True

    def save(self, settings):
        self.saved.append(dict(settings))


class FakeWriter:
    def __init__(self):
        self.writes = []  # (kind, value, secret)
        self.cleared = []
        self._token = 0

    def _publish(self, kind, value, secret=False):
        self._token += 1
        self.writes.append((kind, value, secret))
        return str(self._token).encode()

    def text(self, text, *, secret=False):
        return self._publish("text", text, secret)

    def image(self, png):
        return self._publish("image", png)

    def clear(self, token):
        if token == str(self._token).encode():
            self.cleared.append(token)
            return True
        return False


class FakeKeychain:
    def __init__(self, key=b"k" * 32, error=None):
        self.key = key
        self.error = error
        self.calls = []

    def fetch(self, recorded):
        self.calls.append(recorded)
        if self.error:
            raise VaultError(self.error)
        return KeyResult("fake", self.key, created=recorded is None)


class FakeShortcuts:
    name = "fake"

    def __init__(self):
        self.applied = []

    def apply(self, accelerator, command):
        self.applied.append((accelerator, command))
        return ShortcutStatus(self.name, "active", accelerator, command)

    def remove(self):
        self.applied.append(None)
        return ShortcutStatus(self.name, "off")


class FakeAutostart:
    def __init__(self):
        self.enabled = False

    def apply(self, enabled):
        self.enabled = enabled
        return True


class FakeLauncher:
    def command(self, *arguments):
        return " ".join(("kashkul", *arguments))

    def internal(self, *arguments):
        return ["kashkul", *arguments]


class FakePaths:
    def __init__(self, root):
        self.data = self.config = root
        self.custom_home = root
        self.logs = root / "logs"
        self.window_state = root / "window.ini"


def make_app(tmp_path, *, settings=None, keychain=None, clock=None, repository=None):
    """An Application over an in-memory database with every collaborator faked."""
    qt_app()
    from kashkul.app import Application
    from kashkul.infra.database import EntryRepository

    fakes = {
        "writer": FakeWriter(),
        "shortcuts": FakeShortcuts(),
        "autostart": FakeAutostart(),
        "keychain": keychain or FakeKeychain(),
        "settings_file": MemorySettings(settings),
        "clock": clock or Clock(),
    }
    app = Application(
        paths=FakePaths(tmp_path),
        repository=repository or EntryRepository(":memory:"),
        launcher=FakeLauncher(),
        tasks=ImmediateTasks(),
        **fakes,
    )
    return app, fakes
