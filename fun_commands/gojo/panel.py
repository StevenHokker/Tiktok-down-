"""Карточка комнаты как у питомца чата, но с нижней панелью под параметры Годжо."""
import io

from PIL import ImageDraw

from fun_commands.tamagotchi import creatures, gfx, render, style
from fun_commands.tamagotchi.gfx import WHITE, Canvas, light

INK = render.INK
X0, X1 = 284, 690


def _panel(img, food, mood, bond, rank, next_need):
    rows = (
        ("Сытость", 862, food / 100, f"{int(food)}/100", (244, 176, 66)),
        ("Настроение", 913, mood / 100, f"{int(mood)}/100", (240, 112, 164)),
        ("Привязанность", 964, bond / next_need, f"{bond}/{next_need}", (110, 168, 250)),
    )
    c = Canvas(render.W, render.H, 2)
    style.hard_shadow(c, 40, 822, 860, 1038, 36, 10, 10)
    render._rr_fill(c, 40, 822, 860, 1038, 36, (255, 252, 247), ow=2.4, shade=3.0, hl=0)
    for _, y, share, _, color in rows:
        render._rr_fill(c, X0, y - 16, X1, y + 16, 16, (228, 220, 238), ow=1.8, shade=0, hl=0)
        if share > 0.01:
            end = X0 + (X1 - X0) * min(1, share)
            render._rr_fill(c, X0, y - 16, end, y + 16, 16, color, ow=0, shade=3.0, hl=1.2)
            if end - X0 > 30:
                c.pen(light(color, 0.5)).rrect(X0 + 9, y - 11, end - 9, y - 5, 3)
    render._apple(c, 74, 865, 18)
    creatures.heart(c, 74, 913, 18, (240, 112, 164), ow=1.3)
    creatures.star4(c, 74, 964, 18, (255, 206, 70), ow=1.2)
    render._rr_fill(c, 260, 990, 640, 1028, 19, (255, 214, 90), ow=1.8, shade=2.0, hl=0.8)
    img.alpha_composite(c.result(render.W, render.H))
    d = ImageDraw.Draw(img)
    for label, y, _, value, _ in rows:
        d.text((102, y), label, font=gfx.font(22), fill=INK, anchor="lm")
        d.text((832, y), value, font=gfx.font(28), fill=INK, anchor="rm")
    d.text((450, 1009), rank, font=gfx.font(24), fill=INK, anchor="mm")
    for x in (56, 844):
        style.stick_tape(img, x, 828, 38 if x < 450 else -38, 84, 30)


def draw(view, food, mood, bond, rank, next_need, action=None):
    """PNG-байты готовой карточки."""
    layers = render._layers(view, action, with_pet=True)
    img = layers["bg"]
    img.paste(layers["scene"].convert("RGB"), (render.ROOM_X, render.ROOM_Y), layers["mask"])
    img.alpha_composite(layers["overlay"])
    _panel(img, food, mood, bond, rank, next_need)
    out = io.BytesIO()
    render.finish_static(img.convert("RGB")).save(out, "PNG", compress_level=1)
    return out.getvalue()
