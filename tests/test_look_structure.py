"""Look distance reads the page skeleton, not the paint. Synthetic pages (no browser) and one real recolour."""
import numpy as np
import pytest
from PIL import Image, ImageDraw

from deck_engine.studio import look

W, H = 1920, 1080


def _text(d, box, ink):
    x0, y0, x1, y1 = box
    for y in range(y0, y1 - 20, 40):                       # lines of words, about 28px type
        x = x0
        while x < x1 - 30:
            w = 40 + (x * 7 + y) % 90
            d.rectangle([x, y, min(x + w, x1), y + 20], fill=ink)
            x += w + 16


def page(pal, bar=True, band=True, rail=False, bg=None):
    """The one skeleton: title, tinted takeaway bar, KPI strip, chart and cards, navy band, footer."""
    bg = bg or pal["paper"]
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    if rail:
        d.rectangle([0, 0, 420, H], fill=pal["accent"])
        _text(d, (60, 120, 380, 520), pal["paper"])
        x0 = 480
    else:
        _text(d, (72, 60, 1100, 170), pal["ink"])
        x0 = 72
    if bar:
        d.rectangle([x0, 190, 1848, 260], fill=pal["soft"])
        _text(d, (x0 + 20, 205, 1500, 245), pal["ink"])
    for k in range(4):
        d.rectangle([x0 + k * 440, 290, x0 + k * 440 + 400, 430], fill=pal["soft"])
        _text(d, (x0 + k * 440 + 20, 310, x0 + k * 440 + 380, 410), pal["ink"])
    for k in range(5):
        d.rectangle([x0 + 40 + k * 120, 780 - k * 60, x0 + 100 + k * 120, 800], fill=pal["accent"])
    for k in range(3):
        d.rectangle([1000 + k * 280, 470, 1260 + k * 280, 760], fill=pal["soft"])
        _text(d, (1020 + k * 280, 490, 1240 + k * 280, 740), pal["ink"])
    if band:
        d.rectangle([0, 880, W, 1000], fill=pal["accent"])
        _text(d, (72, 910, 1700, 970), pal["paper"])
    _text(d, (72, 1030, 700, 1050), pal["ink"])
    return im


NAVY = {"paper": "#FFFFFF", "ink": "#16202E", "soft": "#E4ECF7", "accent": "#12306B"}
ORANGE = {"paper": "#FFFDF8", "ink": "#3B2A12", "soft": "#FBE8CF", "accent": "#C2570C"}
GREEN = {"paper": "#F4F9F4", "ink": "#10301C", "soft": "#D7EEDC", "accent": "#1F7A44"}
# Strong recolours (cream and rust, sky and gold): the old colour and grey hash terms read these as other decks.
WARM = {"paper": "#F6E7C8", "ink": "#5A1E1E", "soft": "#E9B949", "accent": "#E8590C"}
SKY = {"paper": "#EAF4FB", "ink": "#0B3D91", "soft": "#7FB3E6", "accent": "#F2B600"}


def sig(im):
    return look.slide_signature(im)


def test_same_skeleton_in_other_colours_is_the_same_look():
    for other in (ORANGE, GREEN, WARM, SKY):
        d = look.slide_distance(sig(page(NAVY)), sig(page(other)))
        assert d < look.SAME, d
        assert look.verdict(d) == "same look"


def test_a_different_skeleton_is_clearly_different():
    base = sig(page(NAVY))
    for name, other in {"no bar, no band": page(NAVY, bar=False, band=False),
                        "left rail": page(NAVY, rail=True),
                        "dark page": page(NAVY, bg="#0B1220")}.items():
        d = look.slide_distance(base, sig(other))
        assert d >= look.CLEAR, (name, d)


def test_deck_of_recoloured_copies_is_one_template():
    a = [sig(page(NAVY)) for _ in range(3)]
    b = [sig(page(WARM)) for _ in range(3)]
    assert look.distance(a, b) < look.SAME


def test_a_photo_wash_is_not_the_same_look_as_a_staircase():
    photo = Image.new("RGB", (W, H), "#DCE8F2")
    px = photo.load()
    for y in range(H):
        for x in range(W):
            t = y / H
            px[x, y] = (int(180 + 50 * t), int(200 + 30 * t), int(220 + 20 * t))
    stairs = Image.new("RGB", (W, H), "#FFFFFF")
    d = ImageDraw.Draw(stairs)
    for i in range(5):
        d.rectangle([180 + i * 300, 820 - i * 110, 430 + i * 300, 900], fill="#C8102E")
    dist = look.slide_distance(sig(photo), sig(stairs))
    assert dist >= 0.10, dist
