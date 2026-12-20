"""Графический конвейер карточки погоды: NumPy → CairoSVG → Pillow (см. pipeline.py)."""
from .pipeline import compose_weather_card, apply_pillow_effects, render_svg_layer  # noqa: F401
