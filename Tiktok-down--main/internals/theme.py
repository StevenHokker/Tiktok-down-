"""Выбранное оформление страницы древа: 0 — основное, 1 — новогоднее, 2 — манга-нуар (секретный архив)."""
import json
from pathlib import Path

THEMES = {0: "Основная", 1: "Новогодняя 🎄", 2: "Манга-нуар 🩸"}
THEME_FILE = Path(__file__).resolve().parent.parent / "theme.json"


def get_theme():
    try:
        value = int(json.loads(THEME_FILE.read_text(encoding="utf-8"))["theme"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0
    return value if value in THEMES else 0


def set_theme(value):
    if value not in THEMES:
        raise ValueError(value)
    tmp = THEME_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"theme": value}), encoding="utf-8")
    tmp.replace(THEME_FILE)
