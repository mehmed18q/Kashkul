"""Render the real windows offscreen and save screenshots of chosen scenes.

    .venv/bin/python scripts/screens.py OUTPUT_DIR [scene ...]

Each scene is JavaScript run in the page before its screenshot. A temporary
profile is filled with sample entries; nothing touches the desktop, the real
clipboard history or the keyring (passwords use a key file in the profile).
"""

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu"

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from kashkul.app import Application  # noqa: E402
from kashkul.core.capture import Captured  # noqa: E402
from kashkul.core.entries import Kind, text_digest  # noqa: E402
from kashkul.infra import shortcuts  # noqa: E402
from kashkul.infra.database import EntryRepository  # noqa: E402
from kashkul.infra.files import SettingsFile  # noqa: E402
from kashkul.infra.vault import FileKeys, Keychain  # noqa: E402
from kashkul.integration import Autostart, Launcher  # noqa: E402
from kashkul.paths import AppPaths  # noqa: E402
from kashkul.platform.clipboard import ClipboardWriter  # noqa: E402
from kashkul.platform.tasks import TaskRunner  # noqa: E402
from kashkul.ui.routes import window_routes  # noqa: E402
from kashkul.ui.window import MainWindow  # noqa: E402

HOUR = 3600
DAY = 24 * HOUR
COPIES = [  # (seconds ago, text)
    (40, "kubectl -n orders-api rollout restart deployment/orders-api"),
    (9 * 60, "https://github.com/mehmed18q/Kashkul/pull/12"),
    (35 * 60, "#7c5cf0"),
    (2 * HOUR, "سلام! جلسهٔ امروز ساعت ۱۶ برگزار می‌شود. لطفاً گزارش هفتگی را هم همراه داشته باشید."),
    (3 * HOUR, '{\n  "service": "orders",\n  "replicas": 3,\n  "image": "registry.local/orders:1.8.2"\n}'),
    (DAY + 2 * HOUR, "docker compose -f deploy/docker-compose.yml up -d --build"),
    (DAY + 5 * HOUR, "Thanks for the review! I pushed the fixes and rebased onto main."),
    (DAY + 7 * HOUR, "/etc/nginx/sites-available/kashkul.conf"),
    (3 * DAY, "sadeq@example.com"),
    (
        3 * DAY + HOUR,
        "SELECT id, title, copied_at\nFROM entries\nWHERE deleted_at IS NULL\nORDER BY copied_at DESC;",
    ),
    (9 * DAY, "1,250,000"),
]
SCENES = {
    "main": "",
    "dark": "kashkul.actions.settings({theme:'dark'})",
    "fa": "kashkul.actions.settings({theme:'light', language:'fa'})",
    "dark-fa": "kashkul.actions.settings({theme:'dark', language:'fa'})",
    "en": "kashkul.actions.settings({theme:'light', language:'en'})",
    "details": "kashkul.actions.select(kashkul.Store.state.list.entries[0].id, {details:true})",
    "details-json": "kashkul.actions.select(kashkul.Store.state.list.entries.find(e => e.format==='json').id, {details:true})",
    "secrets": "kashkul.actions.view('secrets')",
    "reveal": "kashkul.actions.view('secrets'); setTimeout(() => kashkul.actions.toggleReveal(kashkul.Store.state.list.entries[0].id), 600)",
    "saved": "kashkul.actions.view('saved')",
    "pinned": "kashkul.actions.view('pinned')",
    "all": "kashkul.actions.view('all')",
    "images": "kashkul.actions.view('images')",
    "cards": "kashkul.actions.view('cards')",
    "card-details": "kashkul.actions.view('cards'); setTimeout(() => kashkul.actions.select(kashkul.Store.state.list.entries[0].id, {details:true}), 600)",
    "new-card": "kashkul.actions.create('card')",
    "edit-card": "kashkul.actions.view('cards'); setTimeout(() => kashkul.actions.edit(kashkul.Store.state.list.entries[0].id), 600)",
    "card-text": "kashkul.actions.view('cards'); setTimeout(() => kashkul.actions.edit(kashkul.Store.state.list.entries[0].id), 600); setTimeout(() => document.querySelector('[data-mode=text]').click(), 1200)",
    "new": "kashkul.actions.create('text')",
    "new-secret": "kashkul.actions.create('secret'); setTimeout(() => document.querySelector('#generate').click(), 300)",
    "edit": "kashkul.actions.edit(kashkul.Store.state.list.entries.find(e => e.title).id)",
    "settings": "kashkul.actions.openSettings()",
    "about": "kashkul.actions.openSettings(); setTimeout(() => document.querySelector('.setting.about').scrollIntoView(), 400)",
    "settings-fa": "kashkul.actions.settings({language:'fa', hotkey:'<Control><Shift>v'}); setTimeout(() => kashkul.actions.openSettings(), 500)",
    "menu": "document.querySelector('.entry .entry-actions [data-action=more]').click()",
    "search": "kashkul.actions.search('orders')",
    "empty": "kashkul.actions.view('colors'); kashkul.actions.search('zzz')",
    "theme-panel": "document.querySelector('#theme-settings-button').click()",
    "compact": "kashkul.actions.settings({density:'compact'})",
}
RESET = "document.querySelectorAll('dialog[open]').forEach(d => d.close()); kashkul.Overlays.Menu.close();"
# Quick picker scenes: settings to apply first, then JavaScript run in the picker page.
PICKER_SCENES = {
    "picker": ({}, ""),
    "picker-dark": ({"theme": "dark"}, ""),
    "picker-fa": ({"language": "fa"}, ""),
    "picker-secrets": (
        {},
        "kashkulPicker.COMMANDS.tab({view:'secrets'}); setTimeout(() => kashkulPicker.COMMANDS.reveal(), 400)",
    ),
    "picker-cards": (
        {},
        "kashkulPicker.COMMANDS.tab({view:'cards'}); setTimeout(() => kashkulPicker.COMMANDS.move({step:1}), 400)",
    ),
    "picker-search": (
        {},
        "document.querySelector('#query').value='kubectl'; document.querySelector('#query').dispatchEvent(new Event('input'))",
    ),
}


def sample_image() -> Captured:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter

    from kashkul.platform.clipboard import capture_image

    image = QImage(960, 540, QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    gradient = QLinearGradient(0, 0, 960, 540)
    gradient.setColorAt(0, QColor("#7c5cf0"))
    gradient.setColorAt(1, QColor("#0ea5a4"))
    painter.fillRect(image.rect(), gradient)
    painter.setPen(QColor("white"))
    painter.setFont(QFont("Sans", 40, QFont.Weight.Bold))
    painter.drawText(QRectF(image.rect()), Qt.AlignmentFlag.AlignCenter, "Screenshot")
    painter.end()
    return capture_image(image, False)


def fill(app: Application, clock):
    now = time.time()
    for ago, text in reversed(COPIES):
        clock[0] = now - ago
        app.capture(Captured(Kind.TEXT, text_digest(text), text=text))
    clock[0] = now - 5 * HOUR
    app.capture(sample_image())
    clock[0] = now - 4 * DAY
    app.add_text(
        {
            "text": "kubectl -n staging get pods -o wide --sort-by=.status.startTime",
            "title": "Staging pods, newest last",
            "note": "Use before a deploy to see what is running.",
            "pinned": True,
        }
    )
    app.add_text(
        {"text": "ssh -J bastion.example.com deploy@10.0.4.12", "title": "Deploy box through the bastion"}
    )
    clock[0] = now - 2 * DAY
    done = []
    for title, user, url, pinned in (
        ("GitLab", "sadeq", "https://gitlab.example.com", True),
        ("Home Wi-Fi", "", "", False),
        ("Production database", "orders_admin", "postgres://db.internal:5432", False),
    ):
        app.save_secret(
            {
                "title": title,
                "username": user,
                "url": url,
                "value": "c0rrect-Horse-battery!",
                "pinned": pinned,
            },
            done.append,
        )
    clock[0] = now - DAY
    app.save_card(
        {
            "title": "Company details",
            "groups": [
                {
                    "title": "",
                    "fields": [
                        {"name": "Company", "value": "Example Trading Co."},
                        {"name": "National ID", "value": "10320654789"},
                        {"name": "Economic code", "value": "411122223333"},
                    ],
                },
                {
                    "title": "Bank",
                    "fields": [
                        {"name": "IBAN", "value": "IR06 0170 0000 0012 3456 7890 01"},
                        {"name": "Account", "value": "0123456789"},
                    ],
                },
            ],
        }
    )
    app.save_card(
        {
            "text": "My accounts\n* GitHub:\n- Username: octocat\n- User ID: 583231\n* Shop:\n- Customer number: 902114"
        }
    )
    clock[0] = now
    entries = app.query({"view": "all"})["entries"]
    first = next(e for e in entries if e["preview"].startswith("kubectl -n orders"))
    for _ in range(3):
        app.copy({"id": first["id"]}, done.append)


def main():
    out = Path(sys.argv[1])
    scenes = sys.argv[2:] or ["main"]
    out.mkdir(parents=True, exist_ok=True)
    paths = AppPaths.resolve(Path(tempfile.mkdtemp())).prepare()
    qt = QApplication.instance() or QApplication([])
    qt.setQuitOnLastWindowClosed(False)  # each picker scene closes its window
    clock = [time.time()]
    launcher = Launcher.current(paths.custom_home)
    app = Application(
        paths=paths,
        repository=EntryRepository(paths.database),
        settings_file=SettingsFile(paths.settings),
        keychain=Keychain([FileKeys(paths.key_file)]),
        shortcuts=shortcuts.NoShortcuts(),
        autostart=Autostart(launcher, paths.config / "autostart"),
        launcher=launcher,
        writer=ClipboardWriter(qt.clipboard()),
        tasks=TaskRunner(),
        clock=lambda: clock[0],
    )
    app.boot(language="en")
    app.update_settings({"theme": "light", "closeAction": "quit"})
    fill(app, clock)
    pickers = [name for name in scenes if name in PICKER_SCENES]
    if pickers:
        shoot_picker(app, qt, out, pickers)
        scenes = [name for name in scenes if name not in PICKER_SCENES]
        if not scenes:
            app.shutdown()
            return
    # The window process talks to the daemon over a socket; here it gets the router
    # directly, and state pushes come straight from the Application.
    router = window_routes(app, present_picker=lambda: None, quit_app=qt.quit)
    window = MainWindow(router, paths)
    app.changed.connect(lambda: window.handle({"event": "state", "state": app.snapshot()}))
    window.resize(1360, 860)
    delay = 3000
    for name in scenes:
        script = SCENES.get(name, name)
        QTimer.singleShot(delay, lambda s=script: window.page.runJavaScript(RESET + s))
        delay += 1600
        QTimer.singleShot(delay, lambda n=name: window.grab().save(str(out / f"{n}.png")))
        delay += 200
    QTimer.singleShot(delay + 200, qt.quit)
    qt.exec()
    app.shutdown()
    print("saved to", out)


def shoot_picker(app, qt, out, names):
    """Show the picker window in this process, answering it with the router directly."""
    from kashkul.ui.picker import PickerWindow
    from kashkul.ui.routes import picker_routes

    router = picker_routes(app, show_window=lambda _params: {"ok": True})
    original = dict(app.settings)
    for name in names:
        settings, script = PICKER_SCENES[name]
        app.update_settings({**original, **settings})
        window = PickerWindow(router)
        window.ready.connect(lambda w=window: w.handle({"event": "present", "state": app.snapshot()}))
        QTimer.singleShot(2500, lambda w=window, s=script: w.page.runJavaScript(s))
        QTimer.singleShot(4000, lambda w=window, n=name: (w.grab().save(str(out / f"{n}.png")), qt.quit()))
        qt.exec()
        window.deleteLater()
    app.update_settings(original)


if __name__ == "__main__":
    main()
