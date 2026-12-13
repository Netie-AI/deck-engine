"""Procedural day and night grounds for pitch-light. Generated, not a photo asset."""
from __future__ import annotations

import base64
import io

_CACHE: dict[str, str] = {}


def _wash(draw, w, h, night: bool) -> None:
    for y in range(h):
        t = y / (h - 1)
        if night:
            col = (int(8 + 18 * t), int(14 + 24 * t), int(26 + 36 * t), 255)
        else:
            col = (int(0xD8 + 18 * t), int(0xE6 + 10 * t), int(0xF4 + 4 * t), 255)
        draw.line([(0, y), (w, y)], fill=col)


def _ripples(base, night: bool):
    from PIL import Image, ImageDraw
    w, h = base.size
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pen = ImageDraw.Draw(ov)
    stroke = (216, 176, 96, 170) if night else (30, 53, 87, 180)
    rad = 40
    while rad < 2600:
        pen.arc([-80 - rad, 1180 - rad, -80 + rad, 1180 + rad], 250, 350, fill=stroke, width=6)
        rad += 28
    if night:
        pen.ellipse([1280, -260, 2060, 520], fill=(111, 162, 216, 50))
    else:
        pen.ellipse([1280, -260, 2060, 520], fill=(111, 162, 216, 80))
        pen.ellipse([-220, 640, 640, 1500], fill=(215, 185, 119, 55))
    return Image.alpha_composite(base, ov)


def uri(mode: str) -> str:
    if mode in _CACHE:
        return _CACHE[mode]
    from PIL import Image, ImageDraw
    night = mode == "night"
    im = Image.new("RGBA", (1920, 1080))
    _wash(ImageDraw.Draw(im), 1920, 1080, night)
    im = _ripples(im, night)
    buf = io.BytesIO()
    im.convert("RGB").save(buf, format="PNG", optimize=True)
    out = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    _CACHE[mode] = out
    return out
