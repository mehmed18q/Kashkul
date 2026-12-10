"""The application service: the single entry point for every user intention.

Windows, the tray and the quick picker never touch storage, the clipboard or
the keyring themselves. They ask the Application, which applies the domain
rules, persists the result and announces it (``changed``, ``notice``).

Methods take untrusted ``params`` dicts from the interface and return plain
JSON-able dicts. Methods that may wait for the keyring take a ``respond``
callback instead of returning.
"""

from __future__ import annotations

import base64
import logging
import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from kashkul import APP_NAME, AUTHOR, AUTHOR_URL, REPOSITORY, VERSION
from kashkul.core import accelerators, cards, formats, passwords, retention
from kashkul.core import settings as settings_model
from kashkul.core.capture import CaptureContext, Captured, CapturePolicy, SecretMemory
from kashkul.core.entries import (
    Entry,
    ImageInfo,
    Kind,
    Origin,
    SecretInfo,
    clean_note,
    clean_title,
    details,
    new_id,
    summary,
    text_digest,
)
from kashkul.core.queries import EntryQuery
from kashkul.infra.shortcuts import ShortcutStatus
from kashkul.infra.vault import Cipher, VaultError

log = logging.getLogger(__name__)
MAX_IDS = 1_000_000  # one request may name every entry (clear history, then undo)
UNDO_SECONDS = 60  # deleted entries can be restored this long, then they are purged
PURGE_INTERVAL_MS = 20_000
Respond = Callable[[dict], None]


def _ids(params) -> list[str]:
    ids = params.get("ids") if isinstance(params, dict) else None
    if isinstance(ids, str):
        ids = [ids]
    return [str(i) for i in ids or [] if i][:MAX_IDS]


def _failure(code: str, **details) -> dict:
    return {"ok": False, "error": {"code": code, **details}}


class Application(QObject):
    changed = Signal()  # entries, counts or status changed
    settingsChanged = Signal(dict)
    notice = Signal(dict)  # {"level", "code", ...}; translated by the interface

    def __init__(
        self,
        *,
        paths,
        repository,
        settings_file,
        keychain,
        shortcuts,
        autostart,
        launcher,
        writer,
        tasks,
        clock: Callable[[], float] = time.time,
        parent=None,
    ):
        super().__init__(parent)
        self.paths = paths
        self.repository = repository
        self._settings_file = settings_file
        self._keychain = keychain
        self._shortcuts = shortcuts
        self._autostart = autostart
        self._launcher = launcher
        self._writer = writer
        self._tasks = tasks
        self._clock = clock
        self.settings, self.first_run = self._load_settings()
        self._memory = SecretMemory()
        self._policy = CapturePolicy.default(self._memory)
        latest = repository.latest()
        self._last_digest = latest.digest if latest else ""
        self._cipher: Cipher | None = None
        self._vault = {"state": "closed", "provider": repository.meta("vault.provider") or "", "error": ""}
        self._vault_waiters: list[tuple[Callable[[], None], Respond]] = []
        self._shortcut = ShortcutStatus(getattr(shortcuts, "name", ""), "off").as_dict()
        self._secret_token = b""
        self._secret_timer = QTimer(self)
        self._secret_timer.setSingleShot(True)
        self._secret_timer.timeout.connect(self._clear_secret)
        self._purge_timer = QTimer(self)
        self._purge_timer.setInterval(PURGE_INTERVAL_MS)
        self._purge_timer.timeout.connect(self._purge_deleted)
        self.revision = 0  # bumped whenever entries change, so views know when to reload

    def _entries_changed(self):
        self.revision += 1
        self.changed.emit()

    def _load_settings(self):
        loaded, existed = self._settings_file.load()
        return loaded, not existed

    # ------------------------------------------------------------ lifecycle

    def boot(self, language: str | None = None):
        if self.first_run:
            if language:
                self.settings = settings_model.merge(self.settings, {"language": language})[0]
            self._save_settings()
        self.repository.purge_deleted(older_than=self._clock() + 1)
        self._prune()
        self._apply_shortcut()
        self._autostart.apply(self.settings["autostart"])
        self._purge_timer.start()

    def shutdown(self):
        self._purge_timer.stop()
        self._clear_secret()
        self.repository.purge_deleted(older_than=self._clock() + 1)
        self._tasks.shutdown()
        self.repository.close()

    # ------------------------------------------------------------ state

    def snapshot(self, _params=None) -> dict:
        return {
            "info": {
                "name": APP_NAME,
                "version": VERSION,
                "author": AUTHOR,
                "authorUrl": AUTHOR_URL,
                "repository": REPOSITORY,
            },
            "settings": self.settings,
            "revision": self.revision,
            "counts": self.repository.counts(),
            "vault": dict(self._vault),
            "shortcut": self._shortcut,
            "autostart": self._autostart.enabled,
            "paths": {"data": str(self.paths.data), "config": str(self.paths.config)},
            "pickerCommand": self._launcher.command("--popup"),
        }

    def query(self, params) -> dict:
        query = EntryQuery.from_params(params if isinstance(params, dict) else {})
        entries, total = self.repository.query(query)
        rows = [self._summary(entry) for entry in entries]
        return {"ok": True, "entries": rows, "total": total, "offset": query.offset, "view": query.view}

    def get(self, params) -> dict:
        entry = self.repository.get(str(params.get("id", "")))
        if entry is None:
            return _failure("not_found")
        data = details(entry)
        if entry.kind is Kind.IMAGE:
            png = self.repository.image(entry.id)
            data["image"] = "data:image/png;base64," + base64.b64encode(png or b"").decode()
        return {"ok": True, "entry": data}

    def _summary(self, entry: Entry) -> dict:
        data = summary(entry)
        if entry.kind is Kind.IMAGE:
            preview = self.repository.image(entry.id, thumbnail=True) or b""
            data["thumbnail"] = "data:image/png;base64," + base64.b64encode(preview).decode()
        return data

    # ------------------------------------------------------------ capturing

    def capture(self, content: Captured):
        """A clipboard change: record it, or bump the existing entry with the same content."""
        reason = self._policy.reason(content, CaptureContext(self.settings, self._last_digest))
        if reason != "repeat":
            # What is on the clipboard now, recorded or not: copying something else and
            # then this again must count, while GNOME restoring it must not.
            self._last_digest = content.digest
        if reason:
            log.debug("Copy not recorded: %s", reason)
            return
        now = self._clock()
        existing = self.repository.find_by_digest(content.digest)
        if existing is not None:
            self.repository.update(existing.with_changes(copied_at=now, copies=existing.copies + 1))
        elif content.kind is Kind.IMAGE:
            entry = Entry(
                new_id(),
                Kind.IMAGE,
                Origin.COPIED,
                now,
                now,
                digest=content.digest,
                image=ImageInfo(content.width, content.height, len(content.image)),
            )
            self.repository.add(entry, png=content.image, thumbnail=content.thumbnail)
        else:
            entry = Entry(
                new_id(),
                Kind.TEXT,
                Origin.COPIED,
                now,
                now,
                text=content.text,
                format=formats.detect(content.text),
                digest=content.digest,
            )
            self.repository.add(entry)
        self._prune()
        self._entries_changed()

    def _prune(self):
        doomed = retention.expired(
            self.repository.unkept(),
            limit=self.settings["historyLimit"],
            days=self.settings["historyDays"],
            now=self._clock(),
        )
        if doomed:
            self.repository.delete_now(doomed)
            log.info("Trimmed %d history entries", len(doomed))

    # ------------------------------------------------------------ editing

    def add_text(self, params) -> dict:
        text = str(params.get("text") or "")
        if not text.strip():
            return _failure("empty")
        if len(text.encode()) > self.settings["maxTextKB"] * 1024:
            return _failure("too_large", limit=self.settings["maxTextKB"])
        chosen = params.get("format")
        locked = chosen in formats.NAMES
        now = self._clock()
        entry = Entry(
            new_id(),
            Kind.TEXT,
            Origin.MANUAL,
            now,
            now,
            text=text,
            format=chosen if locked else formats.detect(text),
            format_locked=locked,
            title=clean_title(params.get("title")),
            note=clean_note(params.get("note")),
            pinned=bool(params.get("pinned")),
            copies=0,
            digest=text_digest(text),
        )
        self.repository.add(entry)
        self._entries_changed()
        return {"ok": True, "id": entry.id}

    def update(self, params) -> dict:
        """Edit title, note, pin, and for text entries the content and its format."""
        entry = self.repository.get(str(params.get("id", "")))
        if entry is None:
            return _failure("not_found")
        changes = {}
        if "title" in params:
            changes["title"] = clean_title(params["title"])
        if "note" in params:
            changes["note"] = clean_note(params["note"])
        if "pinned" in params:
            changes["pinned"] = bool(params["pinned"])
        if entry.kind is Kind.TEXT:
            if "text" in params:
                text = str(params["text"] or "")
                if not text.strip():
                    return _failure("empty")
                changes.update(text=text, digest=text_digest(text))
            if "format" in params:
                chosen = params["format"]
                locked = chosen in formats.NAMES
                changes["format_locked"] = locked
                changes["format"] = chosen if locked else formats.detect(changes.get("text", entry.text))
            elif "text" in changes and not entry.format_locked:
                changes["format"] = formats.detect(changes["text"])
        self.repository.update(entry.with_changes(**changes))
        self._entries_changed()
        return {"ok": True, "id": entry.id}

    def pin(self, params) -> dict:
        count = self.repository.set_pinned(_ids(params), bool(params.get("pinned", True)))
        self._entries_changed()
        return {"ok": True, "count": count}

    def delete(self, params) -> dict:
        ids = self.repository.mark_deleted(_ids(params), at=self._clock())
        self._entries_changed()
        return {"ok": True, "ids": ids}

    def restore(self, params) -> dict:
        count = self.repository.restore(_ids(params))
        self._entries_changed()
        return {"ok": True, "count": count}

    def clear_history(self, _params=None) -> dict:
        """Delete every history entry that is not kept (restorable like any deletion)."""
        ids = [candidate.id for candidate in self.repository.unkept()]
        deleted = self.repository.mark_deleted(ids, at=self._clock())
        self._entries_changed()
        return {"ok": True, "ids": deleted}

    def _purge_deleted(self):
        self.repository.purge_deleted(older_than=self._clock() - UNDO_SECONDS)

    # ------------------------------------------------------------ copying

    def copy(self, params, respond: Respond):
        """Put an entry (or one field of a password entry or a card) on the clipboard."""
        entry = self.repository.get(str(params.get("id", "")))
        if entry is None:
            respond(_failure("not_found"))
            return
        part = params.get("part") or "value"
        if entry.kind is Kind.CARD:
            respond(self._copy_card(entry, params, part))
            return
        if entry.kind is Kind.SECRET:
            if part in {"username", "url"}:
                value = entry.secret.username if part == "username" else entry.secret.url
                if not value:
                    respond(_failure("empty"))
                    return
                self._last_digest = text_digest(value)  # a username is not history
                self._writer.text(value)
                respond({"ok": True, "part": part})
                return
            self._with_vault(lambda: self._copy_secret(entry, respond), respond)
            return
        if entry.kind is Kind.IMAGE:
            png = self.repository.image(entry.id)
            if not png:
                respond(_failure("not_found"))
                return
            self._writer.image(png)
        else:
            self._writer.text(entry.text)
        self._last_digest = entry.digest
        self._touch(entry)
        respond({"ok": True, "part": "value"})

    def _copy_card(self, entry: Entry, params, part: str) -> dict:
        groups = cards.load(entry.text)
        if part == "field":
            found = cards.field(groups, params.get("group"), params.get("field"))
            if found is None:
                return _failure("not_found")
            name, value = found
            if not value:
                return _failure("empty")
        else:
            part, name, value = "value", "", cards.format_text(groups, entry.title)
        # The card already keeps it: copying a value from it is not history.
        self._last_digest = text_digest(value)
        self._writer.text(value)
        self._touch(entry)
        return {"ok": True, "part": part, "name": name, "value": value}

    def copy_text(self, params) -> dict:
        """Put arbitrary text on the clipboard (a path or a command shown in the interface)."""
        self._writer.text(str(params.get("text") or ""))
        return {"ok": True}

    def _copy_secret(self, entry: Entry, respond: Respond):
        try:
            value = self._decrypt(entry)
        except VaultError as error:
            respond(_failure("vault", reason=error.code))
            return
        # Kashkul's own password copy is never history, whatever the settings say,
        # also when GNOME restores it unmarked after Kashkul exits.
        self._memory.remember(value)
        self._last_digest = text_digest(value)
        self._secret_token = self._writer.text(value, secret=True)
        seconds = self.settings["clearSecretAfter"]
        if seconds:
            self._secret_timer.start(seconds * 1000)
        self._touch(entry)
        respond({"ok": True, "part": "value", "clearsIn": seconds})

    def _clear_secret(self):
        self._secret_timer.stop()
        if self._secret_token and self._writer.clear(self._secret_token):
            self.notice.emit({"level": "info", "code": "secret_cleared"})
        self._secret_token = b""

    def _touch(self, entry: Entry):
        self.repository.update(entry.with_changes(copied_at=self._clock(), copies=entry.copies + 1))
        self._entries_changed()

    # ------------------------------------------------------------ cards

    def save_card(self, params) -> dict:
        """Create or edit a card from its groups, or from the card written as text."""
        entry_id = str(params.get("id") or "")
        existing = self.repository.get(entry_id) if entry_id else None
        if entry_id and (existing is None or existing.kind is not Kind.CARD):
            return _failure("not_found")
        if "text" in params:
            written_title, groups = cards.parse(params.get("text"))
        else:
            written_title, groups = "", cards.clean(params.get("groups"))
        title = clean_title(params.get("title")) or written_title
        if not title:
            return _failure("title_required")
        if not groups:
            return _failure("fields_required")
        now = self._clock()
        entry = existing or Entry(new_id(), Kind.CARD, Origin.MANUAL, now, now, copies=0)
        entry = entry.with_changes(
            title=title,
            note=clean_note(params.get("note")),
            pinned=bool(params.get("pinned", entry.pinned)),
            text=cards.dump(groups),
        )
        if existing is None:
            self.repository.add(entry)
        else:
            self.repository.update(entry)
        self._entries_changed()
        return {"ok": True, "id": entry.id}

    def parse_card(self, params) -> dict:
        """The groups (and title) of a card written as text, for the editor."""
        title, groups = cards.parse(params.get("text"))
        return {"ok": True, "title": title, "groups": cards.as_dicts(groups)}

    def format_card(self, params) -> dict:
        """A card's groups written as text, for the editor."""
        return {"ok": True, "text": cards.format_text(cards.clean(params.get("groups")))}

    # ------------------------------------------------------------ passwords

    def save_secret(self, params, respond: Respond):
        """Create or edit a password entry; the value is encrypted before it is stored."""
        entry_id = str(params.get("id") or "")
        existing = self.repository.get(entry_id) if entry_id else None
        if entry_id and (existing is None or existing.kind is not Kind.SECRET):
            respond(_failure("not_found"))
            return
        value = params.get("value")
        if existing is None and not value:
            respond(_failure("empty"))
            return
        title = clean_title(params.get("title"))
        if not title:
            respond(_failure("title_required"))
            return
        info = SecretInfo(clean_title(params.get("username")), str(params.get("url") or "").strip()[:2000])

        def store():
            now = self._clock()
            entry = existing or Entry(new_id(), Kind.SECRET, Origin.MANUAL, now, now, copies=0)
            entry = entry.with_changes(
                title=title,
                note=clean_note(params.get("note")),
                pinned=bool(params.get("pinned", entry.pinned)),
                secret=info,
            )
            blob = self._cipher.encrypt(entry.id, str(value)) if value else None
            if existing is None:
                self.repository.add(entry, secret=blob)
            else:
                self.repository.update(entry, secret=blob)
            self._entries_changed()
            respond({"ok": True, "id": entry.id})

        self._with_vault(store, respond)

    def reveal(self, params, respond: Respond):
        entry = self.repository.get(str(params.get("id", "")))
        if entry is None or entry.kind is not Kind.SECRET:
            respond(_failure("not_found"))
            return

        def show():
            try:
                respond(
                    {"ok": True, "value": self._decrypt(entry), "hideAfter": self.settings["hideSecretAfter"]}
                )
            except VaultError as error:
                respond(_failure("vault", reason=error.code))

        self._with_vault(show, respond)

    def open_vault(self, _params, respond: Respond):
        """Open the vault now (for example after the user unlocked the keyring)."""
        if self._vault["state"] == "error":
            self._vault.update(state="closed", error="")
        self._with_vault(lambda: respond({"ok": True}), respond)

    def generate_password(self, params) -> dict:
        password = passwords.generate(
            params.get("length", 20),
            symbols=bool(params.get("symbols", True)),
            digits=bool(params.get("digits", True)),
        )
        return {"ok": True, "password": password, **passwords.strength(password)}

    def password_strength(self, params) -> dict:
        return {"ok": True, **passwords.strength(str(params.get("value") or ""))}

    def _decrypt(self, entry: Entry) -> str:
        blob = self.repository.secret(entry.id)
        if blob is None:
            raise VaultError("missing")
        return self._cipher.decrypt(entry.id, blob)

    def _with_vault(self, action: Callable[[], None], respond: Respond):
        """Run ``action`` once the vault is open; open it (maybe prompting) when needed."""
        if self._cipher is not None:
            action()
            return
        self._vault_waiters.append((action, respond))
        if self._vault["state"] == "opening":
            return
        self._vault.update(state="opening", error="")
        self.changed.emit()
        recorded = self.repository.meta("vault.provider")
        self._tasks.run(self._keychain.fetch, recorded, callback=self._vault_fetched)

    def _vault_fetched(self, result):
        waiters, self._vault_waiters = self._vault_waiters, []
        error = None
        if isinstance(result, VaultError):
            error = result.code
        elif isinstance(result, Exception):
            error = "keyring-error"
        else:
            error = self._adopt_key(result)
        if error:
            log.warning("The password vault could not be opened: %s", error)
            self._vault.update(state="error", error=error)
            self.notice.emit({"level": "err", "code": "vault_error", "reason": error})
        self.changed.emit()
        for action, respond in waiters:
            if error:
                respond(_failure("vault", reason=error))
            else:
                try:
                    action()
                except Exception as failure:
                    log.exception("A vault operation failed")
                    respond(_failure("internal", detail=str(failure)))

    def _adopt_key(self, result) -> str | None:
        """Use the fetched key if it is the one the stored secrets need; else the problem."""
        try:
            cipher = Cipher(result.key)
        except VaultError as invalid:
            return invalid.code
        check = self.repository.meta("vault.check")
        if check and not cipher.matches(check):
            return "key-mismatch"
        if not check:
            self.repository.set_meta("vault.provider", result.provider)
            self.repository.set_meta("vault.check", cipher.check_value())
        self._cipher = cipher
        self._vault.update(state="ready", provider=result.provider, error="")
        return None

    # ------------------------------------------------------------ settings

    def update_settings(self, params) -> dict:
        self.settings, changed = settings_model.merge(self.settings, params)
        if changed:
            self._save_settings()
            if changed & {"hotkey", "hotkeyEnabled"}:
                self._apply_shortcut()
            if "autostart" in changed:
                self._autostart.apply(self.settings["autostart"])
            if changed & {"historyLimit", "historyDays"}:
                self._prune()
                self.revision += 1
            self.settingsChanged.emit(self.settings)
            self.changed.emit()
        return {"ok": True, "settings": self.settings}

    def record_shortcut(self, params) -> dict:
        """Turn a key press recorded by the interface into the picker shortcut."""
        accelerator = accelerators.from_code(
            str(params.get("code") or ""),
            ctrl=bool(params.get("ctrl")),
            shift=bool(params.get("shift")),
            alt=bool(params.get("alt")),
            super_=bool(params.get("super")),
        )
        if accelerator is None:
            return _failure("shortcut_invalid")
        return self.update_settings({"hotkey": accelerator, "hotkeyEnabled": True})

    def _save_settings(self):
        try:
            self._settings_file.save(self.settings)
        except OSError as error:
            log.error("Saving settings failed: %s", error)
            self.notice.emit({"level": "err", "code": "settings_unsaved", "detail": str(error)})

    def _apply_shortcut(self):
        backend = self._shortcuts
        if self.settings["hotkeyEnabled"]:
            work = (backend.apply, self.settings["hotkey"], self._launcher.command("--popup"))
        else:
            work = (backend.remove,)
        self._tasks.run(*work, callback=self._shortcut_applied)

    def _shortcut_applied(self, status):
        if isinstance(status, Exception):
            status = ShortcutStatus(getattr(self._shortcuts, "name", ""), "error", detail=str(status))
        self._shortcut = status.as_dict()
        if status.state != "off":
            # The desktop only knows its own shortcuts; applications' habits are ours to know.
            self._shortcut["habits"] = accelerators.conventional_uses(self.settings["hotkey"])
        self.changed.emit()
