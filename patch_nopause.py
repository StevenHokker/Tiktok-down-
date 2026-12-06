# -*- coding: utf-8 -*-
"""Убирает паузу анимаций древа во время перетаскивания и масштабирования. Запуск из папки проекта."""
import shutil
from pathlib import Path

p = Path("fun_commands/family_html.py")
s = p.read_text(encoding="utf-8").replace("\r\n", "\n")
orig = s

CSS = "svg.busy .fl{animation-play-state:paused}\n"
JS = (
    "(function(){var t=0;function on(){if(!fxOn)return;svg.classList.add('busy');try{svg.pauseAnimations();}catch(e){}clearTimeout(t);}\n"
    "  function off(){clearTimeout(t);t=setTimeout(function(){svg.classList.remove('busy');try{if(fxOn)svg.unpauseAnimations();}catch(e){}},350);}\n"
    "  svg.addEventListener('pointerdown',on);svg.addEventListener('wheel',function(){on();off();},{passive:true});\n"
    "  window.addEventListener('pointerup',off);window.addEventListener('pointercancel',off);})();\n"
)
for part in (CSS, JS):
    if s.count(part) > 1:
        raise SystemExit("нашёл больше одного места, ничего не менял")
    s = s.replace(part, "")

if s == orig:
    print("нечего убирать (уже сделано или код другой)")
else:
    shutil.copy2(p, str(p) + ".bak_nopause")
    p.write_text(s, encoding="utf-8")
    print("готово")
