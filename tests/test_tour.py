# -*- coding: utf-8 -*-
"""Интерактивное обучение на странице древа: смайлик и рука, все разделы, лёгкость для телефона."""
import re
import unittest

from tests import _stubs  # noqa: F401

from fun_commands import family_html as fh
from fun_commands import family_tour as ft

ROOT = _stubs.ROOT


class TourAssets(unittest.TestCase):
    def test_images_are_tiny(self):
        for name in ("tour_emoji.png", "tour_hand.png"):
            path = ft.ASSETS / name
            self.assertTrue(path.exists(), name)
            self.assertLess(path.stat().st_size, 16 * 1024, name)
            self.assertTrue(path.read_bytes().startswith(b"\x89PNG"))

    def test_images_are_embedded_in_script(self):
        js = ft.build_js()
        self.assertEqual(js.count("data:image/png;base64,"), 2)
        self.assertNotIn("__TU_", js)


class TourSays(unittest.TestCase):
    def test_say_files_exist_and_are_small(self):
        for name in ft.SAY_FILES:
            path = ft.ASSETS / name
            self.assertTrue(path.exists(), name)
            self.assertLess(path.stat().st_size, 64 * 1024, name)

    def test_says_are_embedded_and_random(self):
        js = ft.build_js()
        self.assertEqual(js.count("data:audio/mpeg;base64,"), len(ft.SAY_FILES))
        self.assertNotIn("__TU_", js)
        self.assertIn("Math.random()", ft.JS)
        self.assertIn("sayA.volume=1", ft.JS)             # на полной громкости
        self.assertNotIn("Math.random()<", ft.JS)          # реплика на каждом шаге
        self.assertIn("lastSay", ft.JS)                    # одна и та же реплика подряд не играет
        self.assertIn("lsg('ftsnd')==='off'", ft.JS)       # выключенный «♪» глушит смайлик

    def test_missing_files_do_not_break_tour(self):
        old = ft.SAY_FILES
        try:
            ft.SAY_FILES = ("no_such_file.mp3",)
            self.assertEqual(ft._says(), [])
            self.assertIn("SAYS=[]", ft.build_js())
        finally:
            ft.SAY_FILES = old


class TourBugfixes(unittest.TestCase):
    def test_step_without_target_resets_box_styles(self):
        # иначе top от прошлого шага остаётся и подсказка на шаге «Миникарта» тянется на весь экран
        self.assertIn("if(!t){box.className='tuB tu-b';box.style.left=box.style.width=box.style.transform=box.style.top='';", ft.JS)

    def test_no_calls_after_finish(self):
        self.assertIn("function go(i){\n  if(fin||!bub)return;", ft.JS)
        self.assertIn("function waitSheets(cb,n){\n  if(fin||!box)return;", ft.JS)

    def test_counter_counts_shown_steps_only(self):
        self.assertIn("'Шаг '+shownN", ft.JS)
        self.assertNotIn("+' / '+S.length", ft.JS)

    def test_offer_waits_for_who_are_you_window_and_repeats_until_finished(self):
        offer = ft.JS[ft.JS.index("function offer(){"):ft.JS.index("var gb=")]
        self.assertIn("1200", offer)                                   # ждём до 10 минут, а не 60 секунд
        self.assertIn("lsg('fttour')==='done'", offer)                 # предлагается, пока не пройдено до конца
        self.assertNotIn("lss('fttour'", offer)                        # при старте «пройдено» не ставится
        self.assertIn("lss('fttour','done')", ft.JS)                   # ставится только при завершении
        self.assertIn("finish(true)", ft.JS)
        self.assertIn("fttourskip", ft.JS)                             # «Пропустить» откладывает до нового входа


class TourMyFamilyAndGender(unittest.TestCase):
    def test_my_family_step_survives_page_change(self):
        # «Моя семья» может открыть страницу династии: место в туре запоминается и тур продолжается там
        line = next(l for l in ft.JS.splitlines() if l.startswith("{k:'Моя семья"))
        self.assertIn("on:['click']", line)
        self.assertIn("saveGo()", line)
        self.assertIn("after:1", line)                      # окно выбора себя: подсказка ждёт, пока оно закроется
        self.assertIn("sessionStorage.setItem('fttourgo'", ft.JS)
        self.assertIn("sessionStorage.getItem('fttourgo')", ft.JS)
        self.assertIn("age<30000", ft.JS)                   # устаревшее место не оживает

    def test_tour_hides_while_a_window_is_open(self):
        self.assertIn("MutationObserver", ft.JS)
        self.assertIn("mo.disconnect()", ft.JS)             # наблюдатель снимается при выходе

    def test_this_is_me_asks_for_gender(self):
        js = fh.PAGE_JS
        i = js.index("c.onclick=function(){setMe(id);")
        chunk = js[i:i + 260]
        self.assertIn("gateGender()", chunk)
        self.assertIn("ls(gk())!=='m'", chunk)              # пол уже выбран: не спрашиваем второй раз
        self.assertIn("ls(gk()+'q')!=='1'", chunk)          # и уже спрашивали: тоже не спрашиваем


class NewFeatures(unittest.TestCase):
    def test_gender_is_asked_once_and_set_in_profile(self):
        js = fh.PAGE_JS
        self.assertIn("function gateGender(){ls(gk()+'q','1');", js)
        self.assertIn("&&ls(gk()+'q')!=='1')gateGender();", js)
        self.assertIn("function ownGenderRow(", js)
        self.assertIn("'Мой пол'", js)
        self.assertIn("'Позже'", js)

    def test_find_me_button_zooms_to_max(self):
        self.assertIn('id="findBtn"', fh.PAGE_UI)
        self.assertIn("api.max(ME)", fh.PAGE_JS)
        from fun_commands import family_image as fi
        self.assertIn("max:function(i){focusOn(i,home[2]/12);}", fi.TREE_JS if hasattr(fi, "TREE_JS") else open(fi.__file__, encoding="utf-8").read())

    def test_other_family_from_profile(self):
        js = fh.PAGE_JS
        self.assertIn("Показать семью этого человека", js)
        self.assertIn("function openFamily(id)", js)
        self.assertIn("FAMID", js)


class FirstEntryWithoutHelp(unittest.TestCase):
    def test_help_does_not_open_by_itself(self):
        self.assertNotIn("ls('ftseen')===null", fh.PAGE_JS)
        self.assertIn("ls('ftseen','1');gateCheck();if(window.__ftTour)window.__ftTour.offer();", fh.PAGE_JS)
        self.assertIn("$('bHelp')", fh.PAGE_JS)             # справка остаётся по кнопке


class TourWiring(unittest.TestCase):
    def test_script_css_and_help_button_are_installed(self):
        self.assertIn("window.__ftTour", fh.PAGE_JS)
        self.assertIn(".tuB{", fh.PAGE_CSS)
        self.assertIn('id="tuGo"', fh.PAGE_UI)
        # запуск из справки и одно предложение при первом входе
        self.assertIn("window.__ftTour.offer()", fh.PAGE_JS)
        self.assertLess(fh.PAGE_JS.index("window.__ftTour={"), fh.PAGE_JS.index("window.__ftReady=true"))

    def test_every_section_has_a_step(self):
        # у каждого раздела страницы есть шаг, а его цель есть в разметке
        for sel in ("#sb", "#info", "#flt", "#reset", "#zin", "#gUp", "#home", "#mm", "#meBtn", "#feedBtn",
                    "#tlBtn", "#tlRange", "#tlClose", "#legend", "#fx", "#snd", "#png", "#bHelp"):
            self.assertIn("'" + sel + "'", ft.JS, sel)
            if sel not in ("#info .go",):
                self.assertIn('id="%s"' % sel[1:], fh.PAGE_UI, sel)
        for title in ("Поиск", "Карточка", "Досье", "Пол для подписей", "Связь между людьми", "Фильтр",
                      "Масштаб", "Поколения", "Миникарта", "Моя семья", "Лента событий", "Время",
                      "Легенда", "Эффекты", "Звук", "Картинка", "Помощь"):
            self.assertIn("k:'%s" % title, ft.JS, title)

    def test_steps_that_may_be_absent_are_skipped(self):
        for title in ("Лента событий", "Время", "Поколения", "Фильтр", "Пол для подписей"):
            line = next(l for l in ft.JS.splitlines() if l.startswith("{k:'%s" % title))
            self.assertIn("skip:", line, title)


class TourIsLight(unittest.TestCase):
    def test_no_heavy_things_in_tour(self):
        text = ft.CSS + ft.JS
        for bad in ("<canvas", "backdrop-filter", "filter:", "mix-blend-mode", "will-change", "perspective",
                    "WebGL", "requestAnimationFrame", "setInterval", "fetch(", "XMLHttpRequest", "box-shadow:0 0 0 9999"):
            self.assertNotIn(bad, text, bad)
        self.assertNotRegex(ft.CSS, r"#[0-9a-fA-F]{8}(?![0-9a-fA-F])")
        self.assertNotIn("</", ft.JS)        # не ломает <script>

    def test_only_compositor_animations(self):
        self.assertEqual(sorted(re.findall(r"@keyframes (\w+)", ft.CSS)),
                         ["tuBob", "tuConf", "tuJump", "tuPoke", "tuPopA", "tuRip"])
        self.assertNotRegex(ft.CSS, r"@keyframes[^{]+\{[^@]*?(left|top|width|height|box-shadow)\s*:")

    def test_animations_stop_for_still_mode(self):
        self.assertIn("body.still .tuM", ft.CSS)
        self.assertIn("prefers-reduced-motion", ft.CSS)

    def test_nothing_is_built_before_start(self):
        # DOM создаётся только в mk(), которую вызывает start(); при загрузке вызываются лишь offer и кнопка
        self.assertIn("function mk(){\n  if(box)return;", ft.JS)
        self.assertNotRegex(ft.JS, r"\n(?:mk|start)\(\)")

    def test_page_overlay_does_not_block_touches(self):
        self.assertIn("pointer-events:none", ft.CSS)       # у руки
        self.assertNotIn("inset:0", ft.CSS)                # нет затемняющего слоя на весь экран


class TourHandDoesNotCoverBubble(unittest.TestCase):
    def test_hand_is_checked_against_bubble(self):
        for part in ("function hbox(", "function pose(", "function away(", "lay(best.k)", "order.splice(1,0,'c')"):
            self.assertIn(part, ft.JS)

    def test_hand_size_comes_from_python(self):
        js = ft.build_js()
        self.assertIn("HW=%d,HH=%d" % ft.HAND_SIZE, js)
        self.assertNotIn("__TU_", js)


if __name__ == "__main__":
    unittest.main()


class TourDossierAndOtherFamily(unittest.TestCase):
    def test_dossier_step_points_at_me_chip_and_does_not_promise_scrolling(self):
        step = ft.JS[ft.JS.index("{k:'Досье'"):ft.JS.index("{k:'Пол для подписей'")]
        self.assertIn("sel:meChip", step)
        self.assertNotIn("листать", step)
        self.assertIn("function meChip()", ft.JS)

    def test_dossier_cannot_be_scrolled_during_tour(self):
        self.assertIn("body.tuLk .info{overflow:hidden!important", ft.CSS)
        self.assertIn("document.body.classList.add('tuLk')", ft.JS)
        self.assertIn("document.body.classList.remove('tuLk')", ft.JS)

    def test_show_other_family_uses_my_family_mechanism(self):
        js = fh.PAGE_JS
        self.assertIn("function openOther(id)", js)
        self.assertIn("fb2.onclick=function(){openOther(id);};", js)
        self.assertIn("goDyn(id,'fam')", js)
        self.assertIn("function goDyn(id,h)", js)
        self.assertIn("location.hash==='#fam'", js)
        with open(fh.__file__, encoding="utf-8") as f:
            src = f.read()
        self.assertEqual(src.count("||location.hash==='#fam')&&sessionStorage"), 2)   # вход без заставки


class TourAnimationsAndCoverage(unittest.TestCase):
    def test_scroll_demo_and_smooth_scroll(self):
        self.assertIn("function demo()", ft.JS)
        self.assertIn("enter:function(){pan.scrollTop=0;demo();}", ft.JS)
        self.assertIn("scroll-behavior:smooth", ft.CSS)          # листает браузер, без цикла кадров
        self.assertNotIn("scrollIntoView", ft.JS)                # везде плавная прокрутка досье

    def test_new_steps_cover_other_family_fold_and_all_tree(self):
        for title in ("Семья человека", "Свернуть досье", "Общее древо чата"):
            line = next(l for l in ft.JS.splitlines() if l.startswith("{k:'%s" % title))
            self.assertIn("skip:", line, title)
        self.assertIn("'#allBtn'", ft.JS)
        self.assertLess(ft.JS.index("k:'Моя семья'"), ft.JS.index("k:'Общее древо чата'"))   # продолжение тура после перехода идёт с него

    def test_fold_step_restores_panel(self):
        step = ft.JS[ft.JS.index("{k:'Свернуть досье'"):ft.JS.index("{k:'Фильтр'")]
        self.assertIn("leave:function(){if(pan.classList.contains('mini'))", step)

    def test_fun_effects_are_cheap_and_stop_in_still_mode(self):
        for name in ("tuRip", "tuPopA", "tuJump", "tuConf"):
            self.assertIn("@keyframes " + name, ft.CSS)
        self.assertIn("body.still .tuCf", ft.CSS)
        self.assertIn("function still()", ft.JS)
        self.assertIn("for(i=0;i<36;i++)", ft.JS)                # конфетти: 36 деталей
        self.assertIn("},2700);}", ft.JS)                        # и через 2,7 с убираются
        self.assertNotRegex(ft.CSS, r"(^|[;{])\s*(translate|rotate|scale)\s*:")   # только transform: работает в любом браузере

    def test_family_window_does_not_break_dossier_steps(self):
        # в окне «Моя семья» нет кнопки «Показать связь», а карточку всё равно нужно нажать
        self.assertIn("function isDossier()", ft.JS)
        card = next(l for l in ft.JS.splitlines() if l.startswith("{k:'Карточка"))
        self.assertIn("skip:isDossier", card)
        for title in ("Связь между людьми", "Семья человека"):
            line = next(l for l in ft.JS.splitlines() if l.startswith("{k:'%s" % title))
            self.assertIn("goBtn(", line, title)
            self.assertNotIn("'#info .go'", line, title)
