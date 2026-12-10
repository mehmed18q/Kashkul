"""The tray icon of the daemon: Kashkul keeps recording while no window is open."""

from __future__ import annotations

from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from kashkul import APP_NAME
from kashkul.core import accelerators
from kashkul.resources import ICON

LABELS = {
    "en": {
        "show": "Open Kashkul",
        "picker": "Quick picker",
        "pause": "Pause recording",
        "text": "New snippet…",
        "secret": "New password…",
        "card": "New card…",
        "settings": "Settings…",
        "quit": "Quit",
        "recording": "Recording your copies",
        "paused": "Recording paused",
        "background": "Kashkul keeps recording in the background. Open it from the tray icon or with {shortcut}.",
    },
    "fa": {
        "show": "باز کردن کشکول",
        "picker": "انتخاب سریع",
        "pause": "توقف ثبت",
        "text": "یادداشت تازه…",
        "secret": "رمز تازه…",
        "card": "کارت تازه…",
        "settings": "تنظیمات…",
        "quit": "خروج",
        "recording": "در حال ثبت کپی‌ها",
        "paused": "ثبت متوقف است",
        "background": "کشکول در پس‌زمینه به ثبت ادامه می‌دهد. از آیکون سینی سیستم یا با {shortcut} بازش کنید.",
    },
}

# The tray menu, top to bottom; None is a separator.
MENU = ("show", "picker", None, "pause", None, "text", "secret", "card", "settings", None, "quit")


class Tray(QSystemTrayIcon):
    def __init__(self, hub, application, quit_app):
        super().__init__(QIcon(str(ICON)))
        self._hub = hub
        self._app = application
        self._told_about_background = False
        self.language = "en"
        self.menu = QMenu()
        self.items = {
            "show": QAction(self.menu, triggered=lambda: hub.show_window()),
            "picker": QAction(self.menu, triggered=hub.present_picker),
            "pause": QAction(self.menu, checkable=True, triggered=self._toggle_recording),
            "text": QAction(self.menu, triggered=lambda: hub.show_window("new", "text")),
            "secret": QAction(self.menu, triggered=lambda: hub.show_window("new", "secret")),
            "card": QAction(self.menu, triggered=lambda: hub.show_window("new", "card")),
            "settings": QAction(self.menu, triggered=lambda: hub.show_window("settings")),
            "quit": QAction(self.menu, triggered=quit_app),
        }
        for key in MENU:
            self.menu.addSeparator() if key is None else self.menu.addAction(self.items[key])
        self.setContextMenu(self.menu)
        self.activated.connect(self._activated)
        hub.background_entered.connect(self._say_background)
        application.settingsChanged.connect(self.update_state)
        self.update_state(application.settings)

    @staticmethod
    def available() -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def text(self, key: str, **params) -> str:
        return LABELS.get(self.language, LABELS["en"])[key].format(**params)

    def update_state(self, settings: dict):
        self.language = settings["language"]
        for key, action in self.items.items():
            action.setText(self.text(key))
        if settings["hotkeyEnabled"]:
            self.items["picker"].setText(f"{self.text('picker')}\t{accelerators.label(settings['hotkey'])}")
        self.items["pause"].setChecked(not settings["recording"])
        self.setToolTip(f"{APP_NAME}\n{self.text('recording' if settings['recording'] else 'paused')}")

    def _say_background(self):
        """Once per run: where Kashkul went when its window closed."""
        if self._told_about_background:
            return
        self._told_about_background = True
        shortcut = accelerators.label(self._app.settings["hotkey"])
        self.showMessage(APP_NAME, self.text("background", shortcut=shortcut), QIcon(str(ICON)), 6000)

    def _toggle_recording(self, paused: bool):
        self._app.update_settings({"recording": not paused})

    def _activated(self, reason):
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._hub.toggle_window()
