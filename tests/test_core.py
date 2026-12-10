import unittest

from kashkul.core import accelerators, cards, formats, passwords, retention
from kashkul.core import settings as settings_model
from kashkul.core.capture import CaptureContext, Captured, CapturePolicy, SecretMemory
from kashkul.core.entries import Entry, Kind, Origin, preview, summary, text_digest
from kashkul.core.queries import EntryQuery, fold


class FormatTests(unittest.TestCase):
    def test_detects_specific_formats(self):
        cases = {
            "https://example.com/a?b=1": "link",
            "www.example.com": "link",
            "#1e88e5": "color",
            "rgb(10, 20, 30)": "color",
            "hsl(210 50% 40%)": "color",
            "someone@example.com": "email",
            "1,250,000": "number",
            "42.5%": "number",
            "kubectl get pods -n kube-system": "command",
            "$ ls -la": "command",
            "cat a.txt | grep x": "command",
            "/etc/hosts": "path",
            "~/Projects/kashkul": "path",
            '{"a": [1, 2]}': "json",
            "def f(x):\n    return x\nclass A:\n    pass": "code",
            "Hello, this is plain prose.": "text",
            "سلام دنیا": "text",
            "": "text",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(formats.detect(text), expected)

    def test_prose_with_a_dash_is_not_a_command(self):
        self.assertEqual(formats.detect("Meeting notes - first draft"), "text")


class EntryTests(unittest.TestCase):
    def entry(self, **changes):
        base = Entry("id", Kind.TEXT, Origin.COPIED, 1.0, 2.0, text="x")
        return base.with_changes(**changes)

    def test_kept_entries(self):
        self.assertFalse(self.entry().kept)
        self.assertTrue(self.entry(pinned=True).kept)
        self.assertTrue(self.entry(title="t").kept)
        self.assertTrue(self.entry(note="n").kept)
        self.assertTrue(self.entry(origin=Origin.MANUAL).kept)
        self.assertTrue(self.entry(kind=Kind.SECRET).kept)

    def test_saved_excludes_secrets_cards_and_plain_copies(self):
        self.assertTrue(self.entry(title="t").saved)
        self.assertFalse(self.entry(kind=Kind.SECRET, title="t").saved)
        self.assertFalse(self.entry(kind=Kind.CARD, origin=Origin.MANUAL, title="t").saved)
        self.assertFalse(self.entry(pinned=True).saved)

    def test_card_summary_lists_its_fields(self):
        text = cards.dump([("Bank", (("Account", "0123"), ("IBAN", "IR12")))])
        data = summary(self.entry(kind=Kind.CARD, origin=Origin.MANUAL, title="Me", text=text))
        self.assertEqual(data["fields"], 2)
        self.assertEqual(data["groups"][0]["fields"][1], {"name": "IBAN", "value": "IR12"})
        self.assertNotIn("text", data)

    def test_preview_shortens_long_text(self):
        excerpt, shortened = preview("\n".join(str(i) for i in range(20)))
        self.assertTrue(shortened)
        self.assertEqual(excerpt.count("\n"), 7)
        self.assertEqual(preview("short"), ("short", False))

    def test_summary_never_contains_secret_values(self):
        secret = self.entry(kind=Kind.SECRET, title="Bank", text="")
        self.assertNotIn("text", summary(secret))
        self.assertIn("username", summary(secret))


class CardTests(unittest.TestCase):
    TEXT = (
        "Salam Gold Information\n\n"
        "* Basalam:\n- User Id: 26335642\n- Username: @salamgold\n"
        "* Salam Gold:\n- User Id: 6866681\n"
    )

    def test_reads_a_card_written_as_text(self):
        title, groups = cards.parse(self.TEXT)
        self.assertEqual(title, "Salam Gold Information")
        self.assertEqual(
            groups,
            [
                ("Basalam", (("User Id", "26335642"), ("Username", "@salamgold"))),
                ("Salam Gold", (("User Id", "6866681"),)),
            ],
        )

    def test_text_round_trip(self):
        title, groups = cards.parse(self.TEXT)
        self.assertEqual(cards.parse(cards.format_text(groups, title)), (title, groups))
        self.assertTrue(cards.format_text(groups).startswith("* Basalam:\n- User Id: 26335642"))

    def test_text_variants(self):
        cases = {
            "# Bank\nAccount\t0123": [("Bank", (("Account", "0123"),))],
            "**Work**\n* Email: a@b.c": [("Work", (("Email", "a@b.c"),))],
            "Office:\n- Site: https://x.org\n- https://y.org": [
                ("Office", (("Site", "https://x.org"), ("", "https://y.org")))
            ],
            "  - Time: 10:30\n\n- Code:abc": [("", (("Time", "10:30"), ("Code", "abc")))],
            "* Empty:\n* Kept:\n- a: 1": [("Kept", (("a", "1"),))],
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(cards.parse(text), ("", expected))

    def test_clean_drops_blanks_and_caps_untrusted_input(self):
        groups = cards.clean(
            [
                {"title": "  A  ", "fields": [{"name": " x ", "value": "1\n2"}, {"name": "", "value": " "}]},
                {"title": "empty", "fields": []},
                "junk",
                {"fields": [{"name": "n" * 500, "value": "v"}] * (cards.MAX_FIELDS + 5)},
            ]
        )
        self.assertEqual(groups[0], ("A", (("x", "1 2"),)))
        self.assertEqual(len(groups), 2)
        self.assertEqual(cards.count(groups), cards.MAX_FIELDS)
        self.assertEqual(len(groups[1][1][0][0]), cards.NAME_LIMIT)
        self.assertEqual(cards.clean("nope"), [])

    def test_storage_and_positions(self):
        groups = [("گروه", (("نام", "مقدار"),))]
        stored = cards.dump(groups)
        self.assertIn("مقدار", stored)  # readable, so search finds it
        self.assertNotIn("value", stored)
        self.assertEqual(cards.load(stored), groups)
        self.assertEqual(cards.load("not json"), [])
        self.assertEqual(cards.field(groups, "0", 0), ("نام", "مقدار"))
        self.assertIsNone(cards.field(groups, 0, 1))
        self.assertIsNone(cards.field(groups, -1, 0))
        self.assertIsNone(cards.field(groups, None, 0))


class CapturePolicyTests(unittest.TestCase):
    def setUp(self):
        self.memory = SecretMemory()
        self.policy = CapturePolicy.default(self.memory)
        self.settings = settings_model.defaults()

    def reason(self, content, last=""):
        return self.policy.reason(content, CaptureContext(self.settings, last))

    def text(self, value, sensitive=False):
        return Captured(Kind.TEXT, text_digest(value), text=value, sensitive=sensitive)

    def test_accepts_ordinary_text(self):
        self.assertIsNone(self.reason(self.text("hello")))

    def test_rules(self):
        self.assertEqual(self.reason(self.text("   ")), "empty")
        self.assertEqual(self.reason(self.text("hello"), last=text_digest("hello")), "repeat")
        self.settings["recording"] = False
        self.assertEqual(self.reason(self.text("hello")), "paused")

    def test_marked_secret_is_ignored_and_recognized_when_it_returns_unmarked(self):
        self.assertEqual(self.reason(self.text("hunter2", sensitive=True)), "sensitive")
        self.assertEqual(self.reason(self.text("hunter2")), "sensitive")
        self.assertIsNone(self.reason(self.text("hunter3")))

    def test_secret_memory_expires(self):
        now = [0.0]
        memory = SecretMemory(ttl=10, clock=lambda: now[0])
        memory.remember("pw")
        self.assertTrue(memory.knows("pw"))
        now[0] = 11
        self.assertFalse(memory.knows("pw"))

    def test_size_and_image_rules(self):
        self.settings["maxTextKB"] = 1
        self.assertEqual(self.reason(self.text("x" * 2000)), "too-large")
        image = Captured(Kind.IMAGE, "d", image=b"png", width=1, height=1)
        self.settings["captureImages"] = False
        self.assertEqual(self.reason(image), "images-off")


class RetentionTests(unittest.TestCase):
    def test_limit_and_age(self):
        day = retention.DAY
        candidates = [retention.Candidate(str(i), 100 * day - i * day) for i in range(5)]
        self.assertEqual(retention.expired(candidates, limit=3, days=0, now=100 * day), ["3", "4"])
        self.assertEqual(retention.expired(candidates, limit=0, days=2, now=100 * day), ["3", "4"])
        self.assertEqual(retention.expired(candidates, limit=0, days=0, now=100 * day), [])


class QueryTests(unittest.TestCase):
    def test_parameters_are_clamped(self):
        query = EntryQuery.from_params({"view": "nope", "limit": 99999, "offset": -4, "sort": "x"})
        self.assertEqual((query.view, query.limit, query.offset, query.sort), ("all", 500, 0, "recent"))

    def test_fold_normalizes_persian_and_arabic_variants(self):
        self.assertEqual(fold("كيك"), fold("کیک"))
        self.assertEqual(fold("می‌شود"), fold("میشود"))
        self.assertEqual(fold("۱۲۳"), "123")
        self.assertEqual(fold("ÉCOLE"), "ecole")


class SettingsTests(unittest.TestCase):
    def test_invalid_fields_fall_back_independently(self):
        settings = settings_model.normalize({"theme": "neon", "historyLimit": 50, "recording": "yes"})
        self.assertEqual(settings["theme"], "auto")
        self.assertEqual(settings["historyLimit"], 50)
        self.assertTrue(settings["recording"])

    def test_merge_keeps_current_value_on_invalid_patch(self):
        current = settings_model.normalize({"historyLimit": 1000})
        merged, changed = settings_model.merge(current, {"historyLimit": "lots", "theme": "dark"})
        self.assertEqual(merged["historyLimit"], 1000)
        self.assertEqual(changed, {"theme"})


class AcceleratorTests(unittest.TestCase):
    def test_parse_normalize_and_label(self):
        self.assertEqual(accelerators.normalize("<Alt><Primary>V"), "<Control><Alt>v")
        self.assertEqual(accelerators.label("<Control><Alt>v"), "Ctrl+Alt+V")
        self.assertEqual(accelerators.label("<Super>space"), "Super+Space")
        self.assertTrue(accelerators.same("<Ctrl><Alt>v", "<Alt><Control>V"))
        self.assertFalse(accelerators.same("<Ctrl>v", "<Ctrl><Shift>v"))

    def test_validity(self):
        self.assertTrue(accelerators.is_valid("<Super>v"))
        self.assertTrue(accelerators.is_valid("F9"))
        self.assertFalse(accelerators.is_valid("v"))
        self.assertFalse(accelerators.is_valid("<Shift>v"))
        self.assertFalse(accelerators.is_valid("<Bogus>v"))

    def test_conventional_uses_warn_about_application_shortcuts(self):
        self.assertEqual(accelerators.conventional_uses("<Primary><Shift>V"), ["Paste in terminals"])
        self.assertEqual(accelerators.conventional_uses("<Control><Alt>v"), [])

    def test_from_physical_key_code(self):
        self.assertEqual(accelerators.from_code("KeyV", ctrl=True, alt=True), "<Control><Alt>v")
        self.assertEqual(accelerators.from_code("Digit1", super_=True), "<Super>1")
        self.assertEqual(accelerators.from_code("Space", super_=True, shift=True), "<Shift><Super>space")
        self.assertIsNone(accelerators.from_code("KeyV"))
        self.assertIsNone(accelerators.from_code("ShiftLeft", ctrl=True))


class PasswordTests(unittest.TestCase):
    def test_generate_includes_every_class(self):
        for _ in range(20):
            value = passwords.generate(12)
            self.assertEqual(len(value), 12)
            self.assertTrue(any(c.isupper() for c in value) and any(c.isdigit() for c in value))
            self.assertTrue(any(c in passwords.SYMBOLS for c in value))
        self.assertTrue(passwords.generate(30, symbols=False).isalnum())

    def test_strength_orders_passwords(self):
        self.assertLess(
            passwords.strength("abc")["score"], passwords.strength(passwords.generate(24))["score"]
        )
        self.assertEqual(passwords.strength("")["bits"], 0.0)


if __name__ == "__main__":
    unittest.main()
