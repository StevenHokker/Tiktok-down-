# -*- coding: utf-8 -*-
"""Досье прячет миникарту и правую панель, новая верхняя строка, домик вместо ↺, нуарная пульсация обучения."""
import re
import unittest
from unittest import mock

from tests import _stubs  # noqa: F401

from tree_site import noir, page as site_page, scripts, styles, tour, ui, xmas


class TopRow(unittest.TestCase):
    def test_reset_arrow_is_gone_and_home_is_in_top_tools(self):
        self.assertNotIn('id="reset"', ui.PAGE_UI)
        self.assertNotIn("↺", ui.PAGE_UI)
        self.assertNotIn("$('reset')", scripts.PAGE_JS)
        top = ui.PAGE_UI.split('<div class="zoom"')[0]
        tools = top.split('<div class="tools">')[1]                    # правая группа верхней строки
        self.assertEqual(tools.count('id="home"'), 1)
        self.assertLess(tools.index('id="home"'), tools.index('id="png"'))     # домик стоит первым, на месте ↺
        self.assertEqual(ui.PAGE_UI.count('id="home"'), 1)             # из правой панели он убран
        self.assertIn("$('home').onclick=function(){cancelLink();api.reset();}", scripts.PAGE_JS)

    def test_events_and_time_moved_to_right_panel(self):
        top, zoom = ui.PAGE_UI.split('<div class="zoom"')
        zoom = zoom.split('<div class="sheet"')[0]
        for bid in ("feedBtn", "tlBtn"):
            self.assertIn('id="%s"' % bid, zoom)
            self.assertNotIn('id="%s"' % bid, top)
        t2 = top.split('<div class="tools t2">')[1].split("</div>")[0]
        self.assertNotIn("feedBtn", t2)
        self.assertIn("meBtn", t2)
        self.assertIn("findBtn", t2)
        self.assertIn("allBtn", t2)
        self.assertIn("$('zev').style.display='none'", scripts.PAGE_JS)    # без событий группа прячется целиком

    def test_search_is_under_half_row_on_phone_and_buttons_take_rest(self):
        css = styles.PAGE_CSS
        self.assertIn(".search{flex:0 0 calc(44% - 3px)", css)
        self.assertIn(".t2{order:4;flex:1 1 0;", css)

    def test_my_family_button_hidden_on_own_dynasty(self):
        js = scripts.PAGE_JS
        self.assertIn("function syncMeBtn(){$('meBtn').style.display=(DYNPAGE&&ME&&DYN[ME]===DYNPAGE)?'none':'';}", js)   # на чужой династии кнопка остаётся
        self.assertIn("paintMe();syncMeBtn();}", js)                   # и после выбора себя

    def test_wide_steps_are_outlined_whole(self):
        # досье, связь, семья человека и фильтр: кольцо обводит всю строку, а не маленький квадрат у пальца
        for key in ("Досье", "Связь между людьми", "Семья человека", "Фильтр"):
            line = [l for l in tour.JS.split("\n") if l.startswith("{k:'%s'" % key)][0]
            self.assertIn("ring:1", line, key)
        self.assertIn("--rex", tour.CSS)                               # кольцо у широких целей расходится на несколько пикселей
        self.assertIn("--rex", noir.CSS if hasattr(noir, "CSS") else str(noir.apply("</style>")))

    def test_page_links_carry_site_version(self):
        js = scripts.PAGE_JS
        self.assertIn("function pgUrl(n,h)", js)
        self.assertNotIn("location.replace('index.html#", js)           # переходы идут с ?v=<версия>, кэш браузера не мешает

    def test_search_hides_filter_behind_the_list(self):
        self.assertIn("document.body.classList.toggle('srch',!!res.firstChild)", scripts.PAGE_JS)
        self.assertIn("body.srch .flt{opacity:0;visibility:hidden;", styles.PAGE_CSS)
        self.assertIn(".topbar{position:fixed;z-index:8;", styles.PAGE_CSS)     # список поиска выше фильтра (z-index:6)
        self.assertIn("function posFlt()", scripts.PAGE_JS)
        self.assertIn("new ResizeObserver(posFlt)", scripts.PAGE_JS)            # фильтр следует за нижним краем строки


class DossierHidesPanels(unittest.TestCase):
    def test_script_toggles_dos_only_for_fully_open_dossier(self):
        js = scripts.PAGE_JS
        self.assertIn("function dosSync(){document.body.classList.toggle('dos',"
                      "pan.classList.contains('open')&&!pan.classList.contains('mini'));}", js)
        self.assertIn("new MutationObserver(dosSync).observe(pan,{attributes:true,attributeFilter:['class']})", js)

    def test_css_fades_panels_without_removing_them(self):
        css = styles.PAGE_CSS
        rule = re.search(r"body\.dos \.zoom,body\.dos \.mm,body\.dos \.mm\.on\{([^}]*)\}", css).group(1)
        self.assertIn("opacity:0", rule)
        self.assertIn("visibility:hidden", rule)
        self.assertIn("pointer-events:none", rule)
        self.assertNotIn("display:none", rule)                         # не удаляем, только прячем
        self.assertIn("transition:opacity .28s", rule)
        self.assertIn("visibility 0s .28s", rule)                      # visibility меняется после затухания
        self.assertIn(".zoom{position:fixed;right:16px;bottom:18px;", css)
        self.assertIn("transition:opacity .28s ease,bottom .28s ease,visibility 0s}", css)   # и возвращаются плавно
        self.assertIn("prefers-reduced-motion:reduce){.zoom,.mm", css)

    def test_minimap_is_always_in_layout_and_sits_above_legend(self):
        css = styles.PAGE_CSS
        self.assertIn(".mm{display:block;opacity:0;visibility:hidden;", css)
        self.assertIn(".mm.on{opacity:1;visibility:visible;", css)
        self.assertIn("bottom:calc(16px + var(--lgh,0px) + 16px)", css)
        self.assertIn("bottom:calc(8px + var(--lgh,0px) + 14px)", css)           # телефон
        self.assertIn("function measure(){", scripts.PAGE_JS)
        self.assertIn("'--lgh'", scripts.PAGE_JS)
        self.assertIn("'--tlh'", scripts.PAGE_JS)

    def test_zoom_group_and_active_button_style(self):
        self.assertIn(".zg{display:flex;flex-direction:column", styles.PAGE_CSS)
        self.assertIn(".zoom .active{", styles.PAGE_CSS)


class ThemesFollow(unittest.TestCase):
    def test_xmas_and_noir_style_new_controls(self):
        self.assertIn(".zoom .active", xmas.CSS)
        self.assertIn("html body .zg{", xmas.CSS)
        self.assertIn(":is(.tools,.zoom) .active", noir.CSS)
        self.assertIn("html body .zg{", noir.CSS)
        self.assertIn("html body #res{background:#090909}", noir.CSS)

    def test_themes_do_not_override_panel_visibility(self):
        for css in (xmas.CSS, noir.CSS):
            self.assertNotRegex(css, r"\.(zoom|mm)\{[^}]*display:")    # раскладка и скрытие остаются общими для тем

    def test_built_pages_have_the_same_controls_in_every_theme(self):
        from tests.test_family_image_layout import sample_graph
        from tree_site import image as fi
        for theme in (0, 1, 2):
            with mock.patch("tree_site.page.get_theme", return_value=theme):
                html = fi.build_html(sample_graph())
            self.assertNotIn('id="reset"', html, theme)
            self.assertEqual(html.count('id="home"'), 1, theme)
            self.assertIn('id="zev"', html, theme)
            self.assertIn("body.dos .zoom", html, theme)


class NoirTourPulse(unittest.TestCase):
    def test_pulse_is_square_red_and_stepped(self):
        css = noir.CSS
        self.assertIn("html body .tuR{border-radius:0!important}", css)
        self.assertIn("border:3px solid #ff1f3a", css)
        self.assertIn("ntuRip 1.3s steps(5,end) infinite", css)
        self.assertIn("@keyframes ntuRip", css)
        self.assertIn("html body .tuR::before", css)                   # белая пунктирная «монтажная» рамка мигает
        self.assertIn("html body .tuH img{animation:tuPoke .6s steps(2,end)", css)
        self.assertNotIn("#f0d49a", css.split("ntuRip")[1].split("@keyframes ntuBlink")[0])   # золота в нуаре нет

    def test_pulse_stops_with_effects_off(self):
        self.assertIn("body.still .tuR::before,body.still .tuR i{animation:none!important}", noir.CSS)
        self.assertIn("html body *,#wrap *", noir.CSS)                 # prefers-reduced-motion гасит всё

    def test_confetti_uses_theme_variables(self):
        self.assertIn("--tu-conf:#ff1f3a", noir.CSS)
        self.assertIn("--tu-emo:", noir.CSS)
        self.assertIn("tuList('--tu-conf'", tour.JS)
        self.assertIn("tuList('--tu-emo'", tour.JS)
        self.assertNotIn("filter", tour.CSS)                           # обучение по-прежнему без фильтров

    def test_noir_page_gets_pulse_but_main_page_keeps_gold(self):
        from tests.test_family_image_layout import sample_graph
        from tree_site import image as fi
        with mock.patch("tree_site.page.get_theme", return_value=2):
            noir_page = fi.build_html(sample_graph())
        with mock.patch("tree_site.page.get_theme", return_value=0):
            main_page = fi.build_html(sample_graph())
        self.assertIn("ntuRip", noir_page)
        self.assertNotIn("ntuRip", main_page)
        self.assertIn("border:2px solid #f0d49a", main_page)


class TourSteps(unittest.TestCase):
    def test_tour_points_at_new_places(self):
        js = tour.JS
        self.assertIn("sel:'#home'", js)
        self.assertNotIn("#reset", js)
        self.assertNotIn("↺", js)
        self.assertIn("В правой панели «+» и «−»", js)
        self.assertIn("«≡» в правой панели", js)
        self.assertIn("«◷» в правой панели", js)
        self.assertIn("миникарта и правая панель кнопок прячутся", js)
        self.assertIn("skip:function(){return homed;}", js)           # домик не объясняется дважды
        self.assertIn("homed=false;", js)

    def test_hidden_targets_do_not_count_as_shown(self):
        self.assertIn("v!=='hidden'", tour.JS)


if __name__ == "__main__":
    unittest.main()
