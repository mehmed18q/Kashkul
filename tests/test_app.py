import tempfile
import unittest
from pathlib import Path

from kashkul.core.capture import Captured
from kashkul.core.entries import Kind, image_digest, text_digest
from kashkul.infra.database import EntryRepository
from tests.helpers import Clock, FakeKeychain, make_app


def copied(text, sensitive=False):
    return Captured(Kind.TEXT, text_digest(text), text=text, sensitive=sensitive)


class Responses:
    def __init__(self):
        self.items = []

    def __call__(self, result):
        self.items.append(result)

    @property
    def last(self):
        return self.items[-1]


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.clock = Clock()
        self.app, self.fakes = make_app(Path(self.folder.name), clock=self.clock)
        self.app.boot(language="fa")

    def tearDown(self):
        self.folder.cleanup()

    def entries(self, view="all"):
        return self.app.query({"view": view})["entries"]

    def test_first_run_saves_settings_in_the_system_language_and_registers_the_shortcut(self):
        self.assertEqual(self.app.settings["language"], "fa")
        self.assertEqual(self.fakes["settings_file"].saved[-1]["language"], "fa")
        self.assertEqual(self.fakes["shortcuts"].applied, [("<Control><Alt>v", "kashkul --popup")])
        self.assertTrue(self.fakes["autostart"].enabled)
        self.assertEqual(self.app.snapshot()["shortcut"]["label"], "Ctrl+Alt+V")

    def test_capture_records_detects_and_dedupes(self):
        self.app.capture(copied("https://example.com"))
        self.clock.advance(10)
        self.app.capture(copied("second"))
        self.clock.advance(10)
        self.app.capture(copied("https://example.com"))
        rows = self.entries()
        self.assertEqual([r["preview"] for r in rows], ["https://example.com", "second"])
        self.assertEqual(rows[0]["format"], "link")
        self.assertEqual(rows[0]["copies"], 2)
        self.assertEqual(self.app.snapshot()["counts"]["links"], 1)

    def test_repeats_and_secrets_are_not_recorded(self):
        revision = self.app.revision
        self.app.capture(copied("same"))
        self.app.capture(copied("same"))
        self.app.capture(copied("p4ssw0rd", sensitive=True))
        self.app.capture(copied("p4ssw0rd"))  # GNOME restoring it without the mark
        self.assertEqual([r["preview"] for r in self.entries()], ["same"])
        self.assertEqual(self.app.revision, revision + 1)

    def test_copying_again_after_a_skipped_copy_counts(self):
        self.app.capture(copied("A"))
        self.app.capture(copied("secret!", sensitive=True))  # skipped, but it was on the clipboard
        self.clock.advance(5)
        self.app.capture(copied("A"))
        self.assertEqual(self.entries()[0]["copies"], 2)

    def test_clear_history_handles_more_entries_than_one_statement_allows(self):
        self.app.update_settings({"historyLimit": 0})
        for i in range(1_200):
            self.app.capture(copied(f"copy {i}"))
        result = self.app.clear_history()
        self.assertEqual(len(result["ids"]), 1_200)
        self.assertEqual(self.app.query({})["total"], 0)
        self.app.restore({"ids": result["ids"]})
        self.assertEqual(self.app.query({})["total"], 1_200)

    def test_history_is_trimmed_but_kept_entries_survive(self):
        self.app.update_settings({"historyLimit": 2})
        self.app.add_text({"text": "my snippet", "title": "Snippet"})
        for i in range(4):
            self.clock.advance(1)
            self.app.capture(copied(f"copy {i}"))
        previews = [r["preview"] for r in self.entries()]
        self.assertEqual(previews, ["copy 3", "copy 2", "my snippet"])

    def test_manual_entry_edit_and_pin(self):
        result = self.app.add_text({"text": "docker ps -a", "title": "  Containers  ", "note": "all of them"})
        entry_id = result["id"]
        detail = self.app.get({"id": entry_id})["entry"]
        self.assertEqual(
            (detail["title"], detail["format"], detail["saved"]), ("Containers", "command", True)
        )
        self.app.update({"id": entry_id, "text": "#ff0000"})
        self.assertEqual(self.app.get({"id": entry_id})["entry"]["format"], "color")
        self.app.update({"id": entry_id, "format": "code"})
        self.app.update({"id": entry_id, "text": "https://x.org"})
        self.assertEqual(self.app.get({"id": entry_id})["entry"]["format"], "code")  # locked by the user
        self.app.pin({"ids": [entry_id], "pinned": True})
        self.assertEqual([r["id"] for r in self.entries("pinned")], [entry_id])
        self.assertEqual(self.app.add_text({"text": "  "})["error"]["code"], "empty")

    def test_copy_puts_text_back_and_bumps_the_entry_without_recording_it_again(self):
        self.app.capture(copied("first"))
        self.clock.advance(5)
        self.app.capture(copied("second"))
        first = next(r for r in self.entries() if r["preview"] == "first")
        responses = Responses()
        self.app.copy({"id": first["id"]}, responses)
        self.assertTrue(responses.last["ok"])
        self.assertEqual(self.fakes["writer"].writes[-1], ("text", "first", False))
        self.app.capture(copied("first"))  # the clipboard change caused by that copy
        rows = self.entries()
        self.assertEqual(rows[0]["preview"], "first")
        self.assertEqual(rows[0]["copies"], 2)

    def test_delete_and_undo(self):
        self.app.capture(copied("gone"))
        entry_id = self.entries()[0]["id"]
        self.assertEqual(self.app.delete({"ids": [entry_id]})["ids"], [entry_id])
        self.assertEqual(self.entries(), [])
        self.app.restore({"ids": [entry_id]})
        self.assertEqual(len(self.entries()), 1)

    def test_clear_history_keeps_saved_entries(self):
        self.app.capture(copied("plain"))
        self.app.add_text({"text": "keep me"})
        self.app.clear_history()
        self.assertEqual([r["preview"] for r in self.entries()], ["keep me"])

    def test_images(self):
        png = b"\x89PNG fake"
        self.app.capture(
            Captured(Kind.IMAGE, image_digest(b"px", 4, 3), image=png, thumbnail=b"thumb", width=4, height=3)
        )
        row = self.entries("images")[0]
        self.assertEqual((row["width"], row["height"]), (4, 3))
        self.assertTrue(row["thumbnail"].startswith("data:image/png;base64,"))
        responses = Responses()
        self.app.copy({"id": row["id"]}, responses)
        self.assertEqual(self.fakes["writer"].writes[-1][0:2], ("image", png))

    def test_settings_side_effects(self):
        self.app.update_settings({"hotkey": "<Super>c", "autostart": False, "bogus": 1})
        self.assertEqual(self.fakes["shortcuts"].applied[-1][0], "<Super>c")
        self.assertFalse(self.fakes["autostart"].enabled)
        self.app.update_settings({"hotkeyEnabled": False})
        self.assertIsNone(self.fakes["shortcuts"].applied[-1])
        result = self.app.record_shortcut({"code": "KeyB", "ctrl": True, "shift": True})
        self.assertEqual(result["settings"]["hotkey"], "<Control><Shift>b")
        self.assertEqual(self.app.record_shortcut({"code": "KeyB"})["error"]["code"], "shortcut_invalid")


class SecretTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.repository = EntryRepository(":memory:")
        self.app, self.fakes = make_app(Path(self.folder.name), repository=self.repository)
        self.app.boot()

    def tearDown(self):
        self.folder.cleanup()

    def save(self, **params):
        responses = Responses()
        self.app.save_secret({"title": "Bank", "username": "sadeq", "value": "hunter2", **params}, responses)
        return responses.last

    def test_secret_is_stored_encrypted_and_only_revealed_on_request(self):
        result = self.save()
        self.assertTrue(result["ok"])
        blob = self.repository.secret(result["id"])
        self.assertNotIn(b"hunter2", blob)
        listing = self.app.query({"view": "secrets"})["entries"]
        self.assertEqual(listing[0]["username"], "sadeq")
        self.assertNotIn("hunter2", repr(listing))
        responses = Responses()
        self.app.reveal({"id": result["id"]}, responses)
        self.assertEqual(responses.last["value"], "hunter2")
        self.assertEqual(self.repository.meta("vault.provider"), "fake")

    def test_copying_a_secret_marks_it_and_clears_it_later(self):
        entry_id = self.save()["id"]
        responses = Responses()
        self.app.copy({"id": entry_id}, responses)
        self.assertEqual(responses.last["clearsIn"], 30)
        self.assertEqual(self.fakes["writer"].writes[-1], ("text", "hunter2", True))
        self.app._clear_secret()  # what the timer does
        self.assertEqual(len(self.fakes["writer"].cleared), 1)
        self.app.copy({"id": entry_id, "part": "username"}, responses)
        self.assertEqual(self.fakes["writer"].writes[-1], ("text", "sadeq", False))
        self.app.capture(copied("sadeq"))  # copying a username does not become history
        self.assertEqual(self.app.query({})["total"], 0)

    def test_own_password_copy_is_never_history_even_when_marks_are_ignored(self):
        entry_id = self.save()["id"]
        self.app.update_settings({"ignoreSensitive": False})
        self.app.copy({"id": entry_id}, Responses())
        self.app.capture(copied("hunter2", sensitive=True))  # the change Kashkul itself caused
        self.app.capture(copied("other"))
        self.app.capture(copied("hunter2"))  # GNOME restoring it without the mark later
        self.assertEqual([r["preview"] for r in self.app.query({})["entries"]], ["other"])

    def test_editing_keeps_the_value_unless_a_new_one_is_given(self):
        entry_id = self.save()["id"]
        responses = Responses()
        self.app.save_secret({"id": entry_id, "title": "Bank (new)", "username": "s"}, responses)
        self.app.reveal({"id": entry_id}, responses)
        self.assertEqual(responses.last["value"], "hunter2")
        self.app.save_secret({"id": entry_id, "title": "Bank", "value": "n3w"}, responses)
        self.app.reveal({"id": entry_id}, responses)
        self.assertEqual(responses.last["value"], "n3w")
        self.assertEqual(self.save(title=" ")["error"]["code"], "title_required")

    def test_a_different_key_is_refused_instead_of_used(self):
        self.save()
        other, _ = make_app(
            Path(self.folder.name), repository=self.repository, keychain=FakeKeychain(b"z" * 32)
        )
        responses = Responses()
        other.reveal({"id": self.app.query({"view": "secrets"})["entries"][0]["id"]}, responses)
        self.assertEqual(responses.last["error"], {"code": "vault", "reason": "key-mismatch"})
        self.assertEqual(other.snapshot()["vault"]["state"], "error")

    def test_a_malformed_key_is_reported_and_does_not_block_later_attempts(self):
        keychain = FakeKeychain(b"short")
        app, _ = make_app(Path(self.folder.name), keychain=keychain)
        responses = Responses()
        app.save_secret({"title": "x", "value": "y"}, responses)
        self.assertEqual(responses.last["error"]["reason"], "key-invalid")
        self.assertEqual(app.snapshot()["vault"]["state"], "error")
        keychain.key = b"k" * 32  # e.g. the keyring item was repaired
        app.save_secret({"title": "x", "value": "y"}, responses)
        self.assertTrue(responses.last["ok"])

    def test_unavailable_keyring_is_reported(self):
        app, _ = make_app(Path(self.folder.name), keychain=FakeKeychain(error="keyring-locked"))
        responses = Responses()
        app.save_secret({"title": "x", "value": "y"}, responses)
        self.assertEqual(responses.last["error"]["reason"], "keyring-locked")


if __name__ == "__main__":
    unittest.main()
