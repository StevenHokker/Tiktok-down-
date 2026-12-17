import ast
import unittest
from pathlib import Path

from tests import _stubs  # noqa: F401

from fun_commands.sud.court_data import PUBLIC_COMMANDS
from permissions import rights_view as rv

ROOT = Path(__file__).resolve().parents[1]


def _from_main(name):
    tree = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError(name)


OWNER_ONLY = tuple(_from_main("OWNER_ONLY_COMMANDS"))
RESTRICTED = set(_from_main("RESTRICTED_COMMANDS"))
COURT = {"/" + w for w in PUBLIC_COMMANDS}


def all_known(extra=()):
    known = set(OWNER_ONLY) | set(rv.MANAGE) | set(rv.CREATOR_BY_CODE) | COURT | set(extra)
    for _title, commands in rv.GROUPS:
        known.update(commands)
    return known


def utf16_slice(text, offset, length):
    raw = text.encode("utf-16-le")
    return raw[offset * 2:(offset + length) * 2].decode("utf-16-le")


class RightsViewTests(unittest.TestCase):
    def render(self, denied=(), known=None, court=COURT):
        known = all_known() if known is None else known
        return rv.render_rights(known, set(denied), OWNER_ONLY, court)

    def quotes(self, text, spans):
        return [utf16_slice(text, o, n) for kind, o, n in spans if kind == "quote"]

    def test_every_group_is_a_collapsed_quote_under_a_bold_title(self):
        text, spans = self.render()
        kinds = [k for k, _o, _n in spans]
        self.assertEqual(kinds[0], "bold")
        # после жирного заголовка группы всегда идёт цитата, а не два жирных подряд
        for first, second in zip(kinds[1:], kinds[2:]):
            if first == "bold":
                self.assertEqual(second, "quote")
        self.assertEqual(kinds.count("bold") - 1, kinds.count("quote"))
        titles = [utf16_slice(text, o, n) for k, o, n in spans if k == "bold"]
        self.assertTrue(any(t.startswith("🎭 Развлечения") for t in titles))
        self.assertTrue(any(t.startswith("💍 Семья") for t in titles))

    def test_spans_are_inside_text_and_do_not_overlap(self):
        text, spans = self.render(denied={"/пол", "/погода"})
        total = rv.utf16_len(text)
        end = 0
        for _kind, offset, length in spans:
            self.assertGreater(length, 0)
            self.assertGreaterEqual(offset, end)
            end = offset + length
            self.assertLessEqual(end, total)
        # цитаты не должны склеиваться: между двумя цитатами есть заголовок
        quote_ends = [o + n for k, o, n in spans if k == "quote"]
        quote_starts = [o for k, o, _n in spans if k == "quote"]
        for e, s in zip(quote_ends, quote_starts[1:]):
            self.assertGreater(s - e, 1)

    def test_offsets_count_utf16_units_for_emoji(self):
        text, spans = self.render()
        for kind, offset, length in spans:
            piece = utf16_slice(text, offset, length)
            if kind == "bold":
                self.assertNotIn("\n", piece)
        first = utf16_slice(text, *spans[0][1:])
        self.assertEqual(first, "⚙️ ПРАВА ДОСТУПА")

    def test_marks_follow_denied_set(self):
        text, spans = self.render(denied={"/суд", "/пол"})
        quotes = "\n".join(self.quotes(text, spans))
        self.assertIn("🔒 /суд", quotes)
        self.assertIn("🔒 /пол", quotes)
        self.assertIn("🟢 /брак", quotes)
        self.assertIn("🟢 /pidor", quotes)

    def test_group_title_counts(self):
        text, spans = self.render(denied={"/пол", "/брак"})
        titles = [utf16_slice(text, o, n) for k, o, n in spans if k == "bold"]
        family = next(t for t in titles if t.startswith("💍 Семья"))
        self.assertEqual(family, "💍 Семья · 12 · 🔒 2")
        reputation = next(t for t in titles if t.startswith("⭐ Репутация"))
        self.assertEqual(reputation, "⭐ Репутация · 4")

    def test_repvote_is_shown_as_plus_minus(self):
        text, spans = self.render()
        quotes = "\n".join(self.quotes(text, spans))
        self.assertIn("🟢 + / −", quotes)
        self.assertNotIn("/repvote", text)

    def test_court_words_are_one_line_per_status(self):
        text, spans = self.render()
        court = next(q for q in self.quotes(text, spans) if q.split("\n")[0].endswith(" /суд"))
        lines = court.split("\n")
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[1].startswith("🟢 слова игры: "))
        self.assertIn("адвокат", lines[1])
        self.assertNotIn("/адвокат", text)

    def test_denied_court_word_is_listed_separately(self):
        text, spans = self.render(denied={"/адвокат"})
        court = next(q for q in self.quotes(text, spans) if q.split("\n")[0].endswith(" /суд"))
        lines = court.split("\n")
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[2].startswith("🔒 слова игры: адвокат"))
        self.assertNotIn("адвокат", lines[1])

    def test_unknown_command_goes_to_other(self):
        text, spans = self.render(known=all_known({"/новая"}))
        titles = [utf16_slice(text, o, n) for k, o, n in spans if k == "bold"]
        self.assertIn("📦 Прочее · 1", titles)
        self.assertIn("🟢 /новая", "\n".join(self.quotes(text, spans)))

    def test_empty_groups_are_hidden(self):
        text, spans = self.render(known={"/брак"}, court=())
        titles = [utf16_slice(text, o, n) for k, o, n in spans if k == "bold"]
        self.assertIn("💍 Семья · 1", titles)
        self.assertFalse(any(t.startswith("🎭") for t in titles))
        self.assertFalse(any(t.startswith("⚖️") for t in titles))

    def test_fixed_blocks_are_always_locked_and_not_counted(self):
        text, spans = self.render(denied=set())
        quotes = self.quotes(text, spans)
        manage = next(q for q in quotes if "/addchat" in q)
        self.assertEqual(manage.count("🔒"), 3)
        service = next(q for q in quotes if "/botlog" in q)
        for cmd in OWNER_ONLY + rv.CREATOR_BY_CODE:
            self.assertIn("🔒 " + cmd, service)
        header = text.split("\n", 2)[1]
        configurable = len(all_known() - set(OWNER_ONLY) - set(rv.MANAGE) - set(rv.CREATOR_BY_CODE))
        self.assertIn("всем: %d" % configurable, header)

    def test_help_blocks_are_present(self):
        text, spans = self.render()
        quotes = "\n".join(self.quotes(text, spans))
        for cmd in ("/cmdallow", "/cmddeny", "/cmdreset", "/cmdblock", "/cmdunblock", "/cmdblocked"):
            self.assertIn(cmd, quotes)

    def test_fits_into_one_telegram_message(self):
        text, _spans = self.render(denied=all_known())
        self.assertLess(rv.utf16_len(text), 4096)
        self.assertFalse(text.endswith("\n"))

    def test_to_entities_builds_collapsed_blockquotes(self):
        # telethon в тестах заглушка: подставляем свой модуль типов и смотрим, как вызваны конструкторы
        import sys
        from types import SimpleNamespace
        from unittest import mock

        bold, quote = mock.Mock(), mock.Mock()
        fake = SimpleNamespace(MessageEntityBold=bold, MessageEntityBlockquote=quote)
        with mock.patch.dict(sys.modules, {"telethon.tl": mock.MagicMock(), "telethon.tl.types": fake}):
            result = rv.to_entities([("bold", 0, 3), ("quote", 4, 10)])
        self.assertEqual(len(result), 2)
        bold.assert_called_once_with(offset=0, length=3)
        quote.assert_called_once_with(offset=4, length=10, collapsed=True)


class EffectiveDeniedTests(unittest.TestCase):
    def test_explicit_rows_beat_defaults(self):
        rows = {"/суд": "allow", "/пол": "deny"}
        denied = rv.effective_denied({"/суд", "/пол", "/fakenews", "/брак"}, rows, RESTRICTED)
        self.assertEqual(denied, {"/пол", "/fakenews"})

    def test_defaults_without_rows(self):
        denied = rv.effective_denied(RESTRICTED | {"/брак"}, {}, RESTRICTED)
        self.assertEqual(denied, RESTRICTED)


class NoDriftTests(unittest.TestCase):
    """Если в боте появится команда, которой нет в группах, это должно быть заметно."""

    def test_restricted_and_owner_commands_have_a_place(self):
        placed = set(rv.MANAGE) | set(rv.CREATOR_BY_CODE)
        for _title, commands in rv.GROUPS:
            placed.update(commands)
        self.assertEqual(RESTRICTED - placed, set())

    def test_groups_do_not_share_commands(self):
        seen = {}
        for title, commands in rv.GROUPS:
            for cmd in commands:
                self.assertNotIn(cmd, seen, "%s и %s" % (title, seen.get(cmd)))
                seen[cmd] = title
        self.assertEqual(set(seen) & set(rv.MANAGE), set())
        self.assertEqual(set(seen) & set(OWNER_ONLY), set())

    def test_main_uses_the_grouped_view(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("rights_view.render_rights(", source)
        self.assertIn("chat_denied_commands(event.chat_id, KNOWN_COMMANDS)", source)


if __name__ == "__main__":
    unittest.main()
