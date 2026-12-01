import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from kashkul.core.entries import Entry, ImageInfo, Kind, Origin, SecretInfo, text_digest
from kashkul.core.queries import EntryQuery
from kashkul.infra import shortcuts
from kashkul.infra.database import EntryRepository
from kashkul.infra.files import SettingsFile
from kashkul.infra.vault import Cipher, FileKeys, Keychain, VaultError


def text_entry(entry_id, text, copied_at, **changes):
    entry = Entry(
        entry_id, Kind.TEXT, Origin.COPIED, copied_at, copied_at, text=text, digest=text_digest(text)
    )
    return entry.with_changes(**changes)


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.repo = EntryRepository(":memory:")

    def tearDown(self):
        self.repo.close()

    def test_round_trip_and_digest_lookup(self):
        self.repo.add(text_entry("a", "hello", 10, title="Greeting", format="text"))
        entry = self.repo.get("a")
        self.assertEqual((entry.text, entry.title, entry.kind), ("hello", "Greeting", Kind.TEXT))
        self.assertEqual(self.repo.find_by_digest(text_digest("hello")).id, "a")

    def test_query_orders_by_last_copy_and_pages(self):
        for i in range(5):
            self.repo.add(text_entry(str(i), f"entry {i}", float(i)))
        entries, total = self.repo.query(EntryQuery(limit=2, offset=1))
        self.assertEqual(total, 5)
        self.assertEqual([e.id for e in entries], ["3", "2"])

    def test_views_and_counts(self):
        self.repo.add(text_entry("plain", "abc", 1))
        self.repo.add(text_entry("titled", "def", 2, title="Saved one"))
        self.repo.add(text_entry("pinned", "ghi", 3, pinned=True))
        self.repo.add(text_entry("link", "https://x.org", 4, format="link"))
        self.repo.add(
            Entry("img", Kind.IMAGE, Origin.COPIED, 5, 5, digest="d", image=ImageInfo(2, 2, 3)),
            png=b"png",
            thumbnail=b"thumb",
        )
        self.repo.add(
            Entry("pw", Kind.SECRET, Origin.MANUAL, 6, 6, title="Bank", secret=SecretInfo("me", "")),
            secret=b"cipher",
        )
        counts = self.repo.counts()
        self.assertEqual(counts["all"], 5)  # secrets are not history
        self.assertEqual(counts["saved"], 1)
        self.assertEqual(counts["pinned"], 1)
        self.assertEqual(counts["secrets"], 1)
        self.assertEqual(counts["links"], 1)
        self.assertEqual(counts["images"], 1)
        self.assertEqual(self.repo.image("img", thumbnail=True), b"thumb")
        self.assertEqual(self.repo.secret("pw"), b"cipher")
        self.assertEqual({c.id for c in self.repo.unkept()}, {"plain", "link", "img"})

    def test_search_matches_title_note_text_and_persian_variants(self):
        self.repo.add(text_entry("fa", "این یک متن فارسي است", 1))
        self.repo.add(text_entry("cmd", "kubectl get pods", 2, title="Pods", note="cluster check"))
        self.repo.add(text_entry("pct", "100% sure_thing", 3))
        search = lambda q: {e.id for e in self.repo.query(EntryQuery(search=q))[0]}  # noqa: E731
        self.assertEqual(search("فارسی"), {"fa"})
        self.assertEqual(search("CLUSTER"), {"cmd"})
        self.assertEqual(search("pods kubectl"), {"cmd"})
        self.assertEqual(search("%"), {"pct"})
        self.assertEqual(search("_"), {"pct"})

    def test_soft_delete_restore_and_purge(self):
        self.repo.add(text_entry("a", "x", 1))
        self.assertEqual(self.repo.mark_deleted(["a", "missing"], at=100), ["a"])
        self.assertIsNone(self.repo.get("a"))
        self.repo.restore(["a"])
        self.assertIsNotNone(self.repo.get("a"))
        self.repo.mark_deleted(["a"], at=100)
        self.assertEqual(self.repo.purge_deleted(older_than=50), 0)
        self.assertEqual(self.repo.purge_deleted(older_than=101), 1)

    def test_images_are_removed_with_their_entry(self):
        self.repo.add(Entry("img", Kind.IMAGE, Origin.COPIED, 1, 1, digest="d"), png=b"p", thumbnail=b"t")
        self.repo.delete_now(["img"])
        self.assertIsNone(self.repo.image("img"))

    def test_file_database_is_private_and_reopens(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "k.db"
            repo = EntryRepository(path)
            repo.add(text_entry("a", "persisted", 1))
            repo.set_meta("vault.provider", "keyring")
            repo.close()
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            again = EntryRepository(path)
            self.assertEqual(again.get("a").text, "persisted")
            self.assertEqual(again.meta("vault.provider"), "keyring")
            again.close()


class VaultTests(unittest.TestCase):
    def test_encrypt_round_trip_bound_to_entry(self):
        cipher = Cipher(os.urandom(32))
        blob = cipher.encrypt("entry-1", "s3cret ✓")
        self.assertNotIn(b"s3cret", blob)
        self.assertEqual(cipher.decrypt("entry-1", blob), "s3cret ✓")
        with self.assertRaises(VaultError) as raised:
            cipher.decrypt("entry-2", blob)
        self.assertEqual(raised.exception.code, "tampered")

    def test_check_value_detects_a_different_key(self):
        first, second = Cipher(os.urandom(32)), Cipher(os.urandom(32))
        self.assertTrue(first.matches(first.check_value()))
        self.assertFalse(second.matches(first.check_value()))

    def test_keychain_creates_then_reuses_and_never_replaces_a_recorded_key(self):
        with tempfile.TemporaryDirectory() as folder:
            keys = FileKeys(Path(folder) / "vault.key")
            chain = Keychain([keys])
            created = chain.fetch(None)
            self.assertTrue(created.created)
            self.assertEqual(stat.S_IMODE(keys.path.stat().st_mode), 0o600)
            self.assertEqual(chain.fetch("file").key, created.key)
            keys.path.unlink()
            with self.assertRaises(VaultError) as raised:
                chain.fetch("file")
            self.assertEqual(raised.exception.code, "key-missing")
            with self.assertRaises(VaultError):
                chain.fetch("keyring")  # recorded provider no longer configured


class SettingsFileTests(unittest.TestCase):
    def test_missing_invalid_and_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            store = SettingsFile(path)
            settings, existed = store.load()
            self.assertFalse(existed)
            settings["theme"] = "dark"
            store.save(settings)
            self.assertEqual(store.load()[0]["theme"], "dark")
            path.write_text("{broken")
            settings, existed = store.load()
            self.assertTrue(existed)
            self.assertEqual(settings["theme"], "auto")
            self.assertTrue(path.with_suffix(".invalid.json").exists())


class FakeGsettings:
    """Enough of gsettings for the custom keybinding list and conflict scan."""

    def __init__(self):
        self.values = {(shortcuts.MEDIA_KEYS, "custom-keybindings"): "@as []"}
        self.system = {
            "org.gnome.shell.keybindings": "org.gnome.shell.keybindings toggle-message-tray ['<Super>v', '<Super>m']",
        }

    def __call__(self, args):
        command = args[0]
        if command == "get":
            return self.values.get((args[1], args[2]), "''")
        if command == "set":
            self.values[(args[1], args[2])] = args[3]  # already GVariant text
            return ""
        if command == "reset":
            self.values.pop((args[1], args[2]), None)
            return ""
        if command == "list-recursively":
            return self.system.get(args[1], "")
        raise AssertionError(args)


class GnomeShortcutTests(unittest.TestCase):
    def test_apply_registers_once_and_remove_unregisters(self):
        fake = FakeGsettings()
        backend = shortcuts.GnomeShortcuts(fake)
        status = backend.apply("<Control><Alt>v", "kashkul --popup")
        self.assertEqual(status.state, "active")
        self.assertEqual(status.conflicts, ())
        backend.apply("<Control><Alt>c", "kashkul --popup")
        paths = shortcuts._strings(fake.values[(shortcuts.MEDIA_KEYS, "custom-keybindings")])
        self.assertEqual(paths, [shortcuts.CUSTOM_PATH])
        schema = f"{shortcuts.CUSTOM_SCHEMA}:{shortcuts.CUSTOM_PATH}"
        self.assertEqual(fake.values[(schema, "binding")], "'<Control><Alt>c'")
        backend.remove()
        self.assertEqual(fake.values[(shortcuts.MEDIA_KEYS, "custom-keybindings")], "@as []")

    def test_conflicts_are_reported(self):
        status = shortcuts.GnomeShortcuts(FakeGsettings()).apply("<Super>V", "kashkul --popup")
        self.assertEqual(status.conflicts, ("toggle-message-tray",))
        self.assertEqual(status.as_dict()["label"], "Super+V")

    def test_keeps_other_custom_shortcuts(self):
        fake = FakeGsettings()
        other = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom0/"
        fake.values[(shortcuts.MEDIA_KEYS, "custom-keybindings")] = json.dumps([other]).replace('"', "'")
        fake.values[(f"{shortcuts.CUSTOM_SCHEMA}:{other}", "binding")] = "'<Control><Alt>t'"
        fake.values[(f"{shortcuts.CUSTOM_SCHEMA}:{other}", "name")] = "'Terminal'"
        backend = shortcuts.GnomeShortcuts(fake)
        self.assertEqual(backend.apply("<Control><Alt>t", "x").conflicts, ("Terminal",))
        backend.remove()
        self.assertEqual(
            shortcuts._strings(fake.values[(shortcuts.MEDIA_KEYS, "custom-keybindings")]), [other]
        )


if __name__ == "__main__":
    unittest.main()
