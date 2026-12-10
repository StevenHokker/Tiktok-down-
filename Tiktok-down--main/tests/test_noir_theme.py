# -*- coding: utf-8 -*-
"""Тема 2 «манга-нуар»: переключается командой /тема 2, не трогает разметку и скрипты древа."""
import re
import unittest
from unittest import mock

from tests import _stubs  # noqa: F401
from internals import theme as theme_mod
from tree_site import noir

PAGE = ('<html><head><meta name="theme-color" content="#11151b"></head><body><div id="wrap"><svg>'
        '<rect class="card" x="10" y="20" width="200" height="90" rx="13"/></svg></div>'
        '<div class="introBox"><div class="introSigil">✥</div><h1>Хроники рода</h1><p id="introSub"></p>'
        '<button id="enter" type="button">Войти</button></div>'
        '<p>Кровные (золотые подписи), не кровные (голубые)</p></body></html>')


class NoirTheme(unittest.TestCase):
    def test_theme_two_is_registered(self):
        self.assertIn(2, theme_mod.THEMES)
        self.assertEqual(theme_mod.THEMES[0], "Основная")
        self.assertIn("🎄", theme_mod.THEMES[1])

    def test_theme_command_accepts_two(self):
        from administration import themes
        with mock.patch.object(themes, "set_theme") as st:
            out = themes.run_command("/тема 2")
        st.assert_called_once_with(2)
        self.assertIn("✅", out)
        self.assertIn("/тема 2", themes.theme_list())
        self.assertIn("Нет такой темы", themes.run_command("/тема 3"))

    def test_apply_keeps_structure_and_adds_style(self):
        out = noir.apply(PAGE)
        self.assertIn('id="enter"', out)                       # скрипты находят элементы по прежним id
        self.assertIn('class="card"', out)
        self.assertIn('class="nf"', out)                       # красный уголок рядом с карточкой
        self.assertEqual(out.count("<style>"), 1)
        self.assertIn("Кровные (красные подписи)", out)
        self.assertNotIn("золотые", out)

    def test_page_is_selfcontained_and_phone_friendly(self):
        css = noir.CSS
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{8}(?![0-9a-fA-F])", css))   # старые WebView не знают 8-значный hex
        self.assertNotIn("http", css.replace("http://www.w3.org/2000/svg", ""))   # никаких внешних шрифтов и картинок
        self.assertNotIn("@import", css)
        self.assertNotIn("backdrop-filter", css)
        self.assertNotIn("blur(", css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("body.still", css)                       # кнопка «✦» выключает движение

    def test_music_is_theme_specific_and_published(self):
        from publishing import github_pages
        import tree_site.page as page
        self.assertIn(noir.MUSIC_FILE, github_pages.ASSET_FILES)
        self.assertIn("/assets/rumble.mp3", noir.music(page.ASSETS, "https://u.github.io/r"))
        self.assertTrue(noir.music(page.ASSETS).startswith("data:audio/mpeg;base64,"))
        for base in (None, "https://u.github.io/r"):
            with mock.patch.object(page, "get_theme", return_value=2):
                out = page.build_page("t", "<svg></svg>", "", None, {}, sound_base=base)
            self.assertIn("rumble.mp3" if base else "data:audio/mpeg", out)
        with mock.patch.object(page, "get_theme", return_value=0):
            self.assertNotIn("rumble.mp3", page.build_page("t", "<svg></svg>", "", None, {}, sound_base="https://u.github.io/r"))

    def test_card_press_animation(self):
        self.assertIn("#wrap .p:active", noir.CSS)
        self.assertIn("translate(-3px,-4px)", noir.CSS)
        self.assertIn("translate(12px,6px)", noir.CSS)

    def test_default_theme_is_untouched(self):
        import tree_site.page as page
        with mock.patch.object(page, "get_theme", return_value=0):
            out = page.build_page("t", "<svg></svg>", "", None, {})
        self.assertNotIn("nstamp", out)


class NoirEffects(unittest.TestCase):
    """Штамп, сбой плёнки, лампа и сердце жертвы: разметка на месте и анимации лёгкие для слабых телефонов."""

    CARD = ('<g class="p" data-id="1" data-v="1"><rect class="card" x="10" y="20" width="243" height="112" rx="13"/>'
            '<text class="nm">A</text><g class="rs"><rect x="18" y="108" width="227" height="18" rx="7"/>'
            '<text x="130" y="121"></text></g></g>'
            '<g class="p" data-id="2"><rect class="card" x="300" y="20" width="200" height="76" rx="13"/></g>')
    PAGE2 = ('<html><head></head><body><div id="wrap"><svg>' + CARD +
             '<text class="gt" x="1" y="2">II · ПОКОЛЕНИЕ</text><text class="gt" x="1" y="2">I · СТАРШЕЕ ПОКОЛЕНИЕ</text>'
             '<g class="m" data-i="1"><path class="hr" transform="translate(5 6)" d="M0 0Z"/><text class="hx" x="5" y="6">!</text></g>'
             '<g class="m"><path class="hr" transform="translate(9 9)" d="M0 0Z"/></g>'
             '</svg></div></body></html>')

    def test_stamps_are_added_only_where_the_card_has_a_rows_group(self):
        out = noir.apply(self.PAGE2)
        self.assertEqual(out.count('class="nst nsp"'), 1)
        self.assertEqual(out.count('class="nst nsv"'), 1)
        self.assertIn("УЧАСТНИК", out)
        self.assertIn("ЖЕРТВА", out)
        # печать лежит после строки «кем приходится» (поверх текста) и внутри группы карточки
        self.assertLess(out.index('<g class="rs">'), out.index('class="nst nsp"'))
        self.assertLess(out.index('class="nst nsv"'), out.index("</g></g><g class=\"p\" data-id=\"2\""))
        self.assertIn('class="nf"', out)                       # красный уголок остался у обеих карточек
        self.assertEqual(out.count('class="nf"'), 2)

    def test_lamp_goes_to_first_older_generation_label_and_heart_is_wrapped(self):
        out = noir.apply(self.PAGE2)
        self.assertEqual(out.count("gt lamp"), 1)
        self.assertIn('class="gt lamp" x="1" y="2">I · СТАРШЕЕ ПОКОЛЕНИЕ', out)
        self.assertEqual(out.count('<g class="hb">'), 1)       # только сердце с «!»; обычное не трогаем
        self.assertIn('<g class="hb"><path class="hr"', out)

    def test_lamp_falls_back_to_first_label_without_older_generation(self):
        page = '<html><head></head><body><svg><text class="gt" x="1" y="2">I · ПОКОЛЕНИЕ</text></svg></body></html>'
        self.assertIn('class="gt lamp"', noir.apply(page))

    def test_effects_animate_only_cheap_properties(self):
        css = noir.CSS
        names = ("nseal", "nglitch", "nghost", "nlamp", "nthrob")
        for name in names:
            m = re.search(r"@keyframes %s\{(.*?)\n" % name, css)
            self.assertIsNotNone(m, name)
            props = set(re.findall(r"([a-z-]+):", re.sub(r"[\d.]+%|\{", " ", m.group(1))))
            self.assertLessEqual(props, {"opacity", "transform", "translate"}, name)
        self.assertNotIn("text-shadow", css.split("четыре «поломки архива»")[1].split("@media(max-width")[0])

    def test_effects_are_stopped_by_still_button_and_reduced_motion(self):
        css = noir.CSS
        self.assertIn("body.still #wrap :is(.lamp,.hb,.nsi)", css)
        self.assertIn("body.still .info.open::after", css)
        rm = css.split("@media(prefers-reduced-motion:reduce)")[1].split("}}")[0]
        self.assertIn("html body .info::after", rm)             # *::after не попадает под «*», нужно отдельное правило

    def test_heart_pulse_is_rare_and_lamp_is_slow(self):
        css = noir.CSS
        self.assertRegex(css, r"nthrob (3\.[6-9]|[4-9](\.\d)?)s ease-out infinite")   # удар не чаще раза в ~3.6 с
        self.assertRegex(css, r"nlamp (\d{2})s")                                       # цикл лампы от 10 секунд

    def test_old_info_slide_is_gone_and_default_theme_has_no_effects(self):
        self.assertNotIn("nslide", noir.CSS)
        import tree_site.page as page
        with mock.patch.object(page, "get_theme", return_value=0):
            out = page.build_page("t", "<svg></svg>", "", None, {})
        for word in ("nseal", "nglitch", "nlamp", "nthrob"):
            self.assertNotIn(word, out)


class NoirBackground(unittest.TestCase):
    """Растр-полутон и частицы (8 пепла и 4 искры): один контейнер за схемой, лёгкие анимации, «✦» всё останавливает."""

    PAGE = '<html><head></head><body><div id="wrap"><svg></svg></div></body></html>'

    def test_container_is_one_layer_before_the_scheme(self):
        out = noir.apply(self.PAGE)
        self.assertEqual(out.count('id="nbg"'), 1)
        self.assertLess(out.index('id="nbg"'), out.index('<div id="wrap">'))      # ниже схемы: карточки читаются
        self.assertIn("z-index:0", noir.CSS.split("#nbg{")[1].split("}")[0])

    def test_particle_budget_is_twelve_and_ash_and_sparks_split(self):
        out = noir.apply(self.PAGE)
        self.assertEqual(len(re.findall(r'<i class="na[ "]', out)), 8)
        self.assertEqual(len(re.findall(r'<i class="ns"', out)), 4)
        self.assertLessEqual(len(re.findall(r"<i class=", out)), 14)

    def test_raster_is_taken_from_the_demo(self):
        css = noir.CSS
        self.assertIn("radial-gradient(circle,rgba(240,238,232,.16) 1.2px,transparent 1.6px) 0 0/9px 9px", css)
        self.assertIn("radial-gradient(circle,rgba(201,0,25,.22) 1.6px,transparent 2.1px) 4px 4px/18px 18px", css)
        self.assertIn("ndrift 80s linear infinite alternate", css)

    def test_background_animates_only_transform_and_opacity(self):
        css = noir.CSS
        for name in ("ndrift", "nashA", "nashB", "nspark"):
            m = re.search(r"@keyframes %s\{(.*?)\n" % name, css)
            self.assertIsNotNone(m, name)
            props = set(re.findall(r"([a-z-]+):", re.sub(r"[\d.]+%|\{", " ", m.group(1))))
            self.assertLessEqual(props, {"opacity", "transform"}, name)
        bg = css.split("===== фон:")[1].split("/* панели:")[0]
        for bad in ("box-shadow", "filter", "blur(", "url("):                       # без теней, размытия и картинок
            self.assertNotIn(bad, bg)

    def test_background_stops_on_still_reduced_motion_and_hidden_tab(self):
        css = noir.CSS
        self.assertIn("body.still #nbg .nbgr{animation:none}", css)
        self.assertIn("body.still #nbg .nfx{display:none}", css)
        self.assertIn("body.nhid #nbg", css)
        rm = css.split("@media(prefers-reduced-motion:reduce)")[1].split("}}")[0]
        self.assertIn("#nbg .nfx{display:none", rm)
        out = noir.apply(self.PAGE)
        self.assertIn("visibilitychange", out)

    def test_old_fixed_backdrop_is_replaced_and_default_theme_untouched(self):
        self.assertNotIn("html body::before", noir.CSS)
        import tree_site.page as page
        with mock.patch.object(page, "get_theme", return_value=0):
            out = page.build_page("t", "<svg></svg>", "", None, {})
        self.assertNotIn('id="nbg"', out)
        with mock.patch.object(page, "get_theme", return_value=2):
            out = page.build_page("t", "<svg></svg>", "", None, {})
        self.assertIn('id="nbg"', out)


if __name__ == "__main__":
    unittest.main()
