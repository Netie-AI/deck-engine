"""Random synthetic slides for held-out same_see tests. Fictional labels only."""
from __future__ import annotations

import io
import random

from PIL import Image, ImageDraw, ImageFont


PALETTES = [
    ((255, 255, 255), (31, 78, 121), (192, 0, 0), (34, 34, 34)),
    ((18, 22, 38), (240, 140, 40), (40, 190, 180), (240, 240, 245)),
    ((250, 246, 236), (120, 70, 170), (70, 30, 110), (50, 50, 60)),
    ((236, 238, 236), (30, 140, 70), (20, 60, 40), (30, 30, 30)),
    ((12, 12, 12), (220, 160, 50), (245, 235, 210), (230, 230, 230)),
]


def _font(sz: int, rng: random.Random):
    names = ["arial.ttf", "calibri.ttf", "segoeui.ttf", "tahoma.ttf"]
    rng.shuffle(names)
    for n in names:
        try:
            return ImageFont.truetype(n, sz)
        except OSError:
            continue
    return ImageFont.load_default()


def slide(seed: int, kind: str | None = None) -> tuple[bytes, dict]:
    """One 1280x720 slide and a truth dict. kind in column, cards, table, mixed, band."""
    rng = random.Random(seed)
    kind = kind or rng.choice(["column", "cards", "table", "mixed", "band"])
    bg, accent, accent2, ink = rng.choice(PALETTES)
    im = Image.new("RGB", (1280, 720), bg)
    d = ImageDraw.Draw(im)
    title = rng.choice(["North pump output", "Store review", "Night shift", "Supplier score"])
    d.text((50, 36), title, font=_font(36, rng), fill=ink)
    truth = {"kind": kind, "title": title, "values": [], "cats": [], "cards": 0}
    if kind == "column":
        vals = [rng.randint(20, 90) for _ in range(5)]
        cats = ["Jan", "Feb", "Mar", "Apr", "May"]
        base = 600
        for i, v in enumerate(vals):
            x = 140 + i * 180
            h = v * 5
            d.rectangle([x, base - h, x + 90, base], fill=accent if i % 2 == 0 else accent2)
            d.text((x + 20, base - h - 28), str(v), font=_font(20, rng), fill=ink)
            d.text((x + 20, base + 10), cats[i], font=_font(20, rng), fill=ink)
        truth["values"], truth["cats"] = vals, cats
    elif kind == "cards":
        n = rng.choice([3, 4])
        labs = ["Plan", "Build", "Check", "Ship"][:n]
        for i, t in enumerate(labs):
            x = 40 + i * (1200 // n)
            w = 1200 // n - 30
            d.rectangle([x, 180, x + w, 560], fill=accent2 if sum(bg) < 200 else (255, 255, 255), outline=accent, width=3)
            d.rectangle([x, 180, x + w, 250], fill=accent)
            d.text((x + 20, 196), t, font=_font(26, rng), fill=(255, 255, 255))
            d.text((x + 20, 300), "Next step ready", font=_font(18, rng), fill=ink)
        truth["cards"] = n
    elif kind == "table":
        xs, ys = [80, 360, 640, 920, 1160], [200, 280, 360, 440]
        for y in ys:
            d.line([xs[0], y, xs[-1], y], fill=ink, width=2)
        for x in xs:
            d.line([x, ys[0], x, ys[-1]], fill=ink, width=2)
        rows = [["Name", "Score", "Days", "Flag"], ["North", "88", "5", "Ok"], ["South", "72", "9", "Watch"]]
        for r, row in enumerate(rows):
            for c, t in enumerate(row):
                d.text((xs[c] + 12, ys[r] + 16), t, font=_font(20, rng), fill=ink)
        truth["table"] = True
    elif kind == "mixed":
        for i, t in enumerate(["On time", "Defects down", "New vendor", "Renewal"]):
            d.text((60, 150 + i * 60), t, font=_font(22, rng), fill=ink)
        hb = [rng.randint(40, 90) for _ in range(4)]
        for i, v in enumerate(hb):
            y = 150 + i * 60
            d.rectangle([700, y, 700 + v * 4, y + 36], fill=accent)
            d.text((710 + v * 4, y + 6), str(v), font=_font(18, rng), fill=ink)
            d.text((640, y + 6), "ABCD"[i], font=_font(18, rng), fill=ink)
        xs, ys = [60, 360, 660, 960, 1220], [500, 560, 620, 680]
        for y in ys:
            d.line([xs[0], y, xs[-1], y], fill=ink, width=2)
        for x in xs:
            d.line([x, ys[0], x, ys[-1]], fill=ink, width=2)
        truth["values"], truth["cats"] = hb, list("ABCD")
        truth["table"] = True
    else:
        d.rectangle([0, 0, 1280, 90], fill=accent)
        truth["band"] = True
    o = io.BytesIO()
    im.save(o, "PNG")
    return o.getvalue(), truth


def many(n: int = 12, seed: int = 1) -> list[tuple[bytes, dict]]:
    rng = random.Random(seed)
    kinds = ["column", "cards", "table", "mixed", "band"]
    return [slide(rng.randint(1, 10_000), kinds[i % len(kinds)]) for i in range(n)]
