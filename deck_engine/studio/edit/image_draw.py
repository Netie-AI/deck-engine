"""The list of what was done to a picture, drawn with Pillow (docs/EDITORS.md, "Pictures").

static/edit/image.js draws the same list in the browser. Every rule that decides where something stands or how it looks (letters and lines,
light, the grid of a mosaic, the points of a shape) is written twice, here and there, with the same names: change both, then run
tests/test_edit_image_ui.py, which holds the two pictures against each other."""
from __future__ import annotations

import colorsys
import io
import math
import os
import sys
import threading
import unicodedata
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageCms, ImageDraw, ImageFilter, ImageFont, ImageOps

SHIPPED = Path(__file__).resolve().parents[2] / "assets" / "fonts"
LOCK = threading.RLock()                     # a font whose weight is being set is not for two threads, and one large picture at a time is enough memory
PAD_X, PAD_Y, LINE, BASE = .35, .2, 1.35, .88             # of the letter size: the edge round a text, the line, where the letters stand
NO_START = set("，。、；：？！）》」』】〕…,.;:?!)]}%”’·～")
NO_END = set("（《「『【〔([{“‘")
ADJ = ("light", "contrast", "colour", "warm", "sharp")
LOOKS = {"none": {}, "clear": {"light": 6, "contrast": 18, "sharp": 35}, "bright": {"light": 28, "contrast": 6}, "calm": {"light": 8, "contrast": -18, "colour": -12},
         "vivid": {"contrast": 14, "colour": 30}, "warm": {"warm": 45}, "cold": {"warm": -45}, "grey": {"colour": -100},
         "paper": {"colour": -25, "sharp": 30, "levels": (.12, .74)}}

# ---------------------------------------------------------------- places: 2 x 3 matrices (a, b, c, d, e, f): x' = a x + b y + c


def mul(m, n):
    return (m[0] * n[0] + m[1] * n[3], m[0] * n[1] + m[1] * n[4], m[0] * n[2] + m[1] * n[5] + m[2],
            m[3] * n[0] + m[4] * n[3], m[3] * n[1] + m[4] * n[4], m[3] * n[2] + m[4] * n[5] + m[5])


def inv(m):
    d = m[0] * m[4] - m[1] * m[3]
    a, b, c, e = m[4] / d, -m[1] / d, -m[3] / d, m[0] / d
    return (a, b, -(a * m[2] + b * m[5]), c, e, -(c * m[2] + e * m[5]))


def at(m, x, y):
    return m[0] * x + m[1] * y + m[2], m[3] * x + m[4] * y + m[5]


def turned(deg, x=0.0, y=0.0):
    """Turn by deg (clockwise on the screen), then move to x, y."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return (c, -s, x, s, c, y)


def stage_size(w, h, turn):
    return (h, w) if turn % 2 else (w, h)


def frame_of(w, h, flip, turn, angle):
    """From the picture as it came to the picture as it stands (mirrored first, then turned, both round the middle)."""
    W, H = stage_size(w, h, turn)
    return mul(mul(turned(angle + 90 * turn, W / 2, H / 2), (-1 if flip else 1, 0, 0, 0, 1, 0)), (1, 0, -w / 2, 0, 1, -h / 2))


# ---------------------------------------------------------------- letters

FONTS = {   # id: name zh, en, the family for the browser, files with and without weight (Windows, Mac, Linux; the first one found)
    "hei": ("黑体", "Sans", "DS Hei", None),
    "song": ("宋体", "Serif", "DS Song", None),
    "yahei": ("微软雅黑", "Microsoft YaHei", "Microsoft YaHei", (("msyh.ttc", 0), ("msyhbd.ttc", 0))),
    "kai": ("楷体", "KaiTi", "KaiTi", (("simkai.ttf", 0), None)),
    "fang": ("仿宋", "FangSong", "FangSong", (("simfang.ttf", 0), None)),
    "arial": ("Arial", "Arial", "Arial", (("arial.ttf", 0), ("arialbd.ttf", 0))),
}
SPARE = ((("msyh.ttc", 0), ("msyhbd.ttc", 0)), (("NotoSansCJK-Regular.ttc", 2), ("NotoSansCJK-Bold.ttc", 2)), (("PingFang.ttc", 0), ("PingFang.ttc", 0)),
         (("simsun.ttc", 0), ("simhei.ttf", 0)), (("seguisym.ttf", 0), None), (("DejaVuSans.ttf", 0), ("DejaVuSans-Bold.ttf", 0)))


@lru_cache(1)
def _files() -> dict[str, str]:
    """Font files of this computer by their file name."""
    home = Path.home()
    roots = {"win32": [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts", home / "AppData/Local/Microsoft/Windows/Fonts"],
             "darwin": [Path("/System/Library/Fonts"), Path("/Library/Fonts"), home / "Library/Fonts"]}.get(sys.platform, [Path("/usr/share/fonts"), home / ".fonts", home / ".local/share/fonts"])
    return {f.lower(): os.path.join(d, f) for r in reversed(roots) for d, _, fs in os.walk(r) for f in fs if f.lower().endswith((".ttf", ".ttc", ".otf"))}


def fonts() -> list[dict]:
    """What a person can choose here: the two that come with the app, then what the computer has."""
    return [{"id": k, "zh": zh, "en": en, "css": css, "bold": not files or files[1] is not None}
            for k, (zh, en, css, files) in FONTS.items() if not files or files[0][0].lower() in _files()]


@lru_cache(64)
def _face(font: str, bold: bool, size: float):
    if font in ("hei", "song"):
        f = ImageFont.truetype(str(SHIPPED / ("NotoSansSC-gb2312.woff2" if font == "hei" else "NotoSerifSC-gb2312.woff2")), size)
        f.set_variation_by_axes([700 if bold else 400])
        return f
    pair = SPARE[int(font[1:])] if font.startswith("#") else FONTS[font][3]
    name, index = (pair[1] if bold and pair[1] else pair[0])
    p = _files().get(name.lower())
    return ImageFont.truetype(p, size, index=index) if p else None


@lru_cache(4000)
def face_for(c: str, font: str, bold: bool) -> str | None:
    """The first font that has this letter: the chosen one, the one of the app, then those of the computer. None: nobody has it."""
    if c.isspace():
        return font
    for f in dict.fromkeys((font, "hei", *(f"#{i}" for i in range(len(SPARE))))):
        x = _face(f, bold, 40)
        if x is None:
            continue
        got, none = x.getmask(c[0]), x.getmask("\U000ffffe")
        if got.size != none.size or bytes(got) != bytes(none):
            return f
    return None


@lru_cache(8000)
def advance(c: str, font: str, bold: bool) -> float:
    """How far a letter moves the pen, in letter sizes."""
    f = face_for(c, font, bold)
    if f == "song" and c in "0123456789":                   # FreeType and the browser read the widths of these figures differently: the browser's stand for both
        return .589 if bold else .55
    return _face(f or "hei", bold, 1000).getlength(c) / 1000


def letters(s: str) -> list[str]:
    """What a person takes for one letter: marks and joined signs stay with the letter before them."""
    out: list[str] = []
    for c in s:
        if out and (unicodedata.category(c) in ("Mn", "Me", "Mc") or c in "\u200d\ufe0f" or out[-1].endswith("\u200d")):
            out[-1] += c
        else:
            out.append(c)
    return out


def _wide(c: str) -> bool:
    return ord(c[0]) >= 0x2e80


def lay(t: dict) -> dict:
    """Lines of a text layer: {lines: [([(letter, x)], width)], rows: [the same as strings], w, h, size}, from its left top corner, without its turn."""
    size, font, bold = t["size"], t["font"], t["bold"]
    room = t["w"] - 2 * PAD_X * size if t["w"] else 0
    lines = []
    for par in t["text"].split("\n"):
        line, x, brk = [], 0.0, 0                          # brk: how many letters may stay when the line is full
        for c in letters(par):
            a = advance(c, font, bold) * size
            if line:
                p = line[-1][0]
                if p == " " or p == "-" or ((_wide(p) or _wide(c)) and c not in NO_START and p not in NO_END and c != " "):
                    brk = len(line)
            while room and line and x + a > room + .01 and c != " ":
                n = brk or len(line)
                lines.append(line[:n])
                line, brk = line[n:], 0
                x = sum(w for _, w in line)
            line.append((c, a))
            x += a
        lines.append(line)
    out = []
    for line in lines:
        x, row, end = 0.0, [], 0.0
        for c, a in line:
            row.append((c, x))
            x += a
            if c != " ":
                end = x
        out.append((row, end))
    widest = max((w for _, w in out), default=0)
    W = t["w"] or widest + 2 * PAD_X * size
    inner, shift = W - 2 * PAD_X * size, {"left": 0, "center": .5, "right": 1}[t["align"]]
    placed = [([(c, PAD_X * size + (inner - w) * shift + x) for c, x in row if not c.isspace()], w) for row, w in out]
    return {"lines": placed, "rows": ["".join(c for c, _ in line).rstrip() for line in lines], "w": W, "h": len(out) * LINE * size + 2 * PAD_Y * size, "size": size}


def missing(t: dict) -> list[str]:
    with LOCK:
        return list(dict.fromkeys(c for c in letters(t["text"]) if face_for(c, t["font"], t["bold"]) is None))


# ---------------------------------------------------------------- shapes as points

def box_of(q: dict) -> tuple[float, float, float, float]:
    """x, y, w, h of any layer before its turn."""
    if q["kind"] == "text":
        z = lay(q)
        return q["x"], q["y"], z["w"], z["h"]
    if q["kind"] in ("arrow", "line"):
        return min(q["x1"], q["x2"]), min(q["y1"], q["y2"]), abs(q["x2"] - q["x1"]), abs(q["y2"] - q["y1"])
    if q["kind"] == "num":
        return q["x"] - q["r"], q["y"] - q["r"], 2 * q["r"], 2 * q["r"]
    return q["x"], q["y"], q["w"], q["h"]


def local(q: dict):
    """From a layer's own place (its left top corner is 0, 0) to the picture."""
    x, y, w, h = box_of(q)
    return mul(turned(q.get("rot") or 0, x + w / 2, y + h / 2), (1, 0, -w / 2, 0, 1, -h / 2))


def corners(q: dict, more: float = 0) -> list[tuple[float, float]]:
    _, _, w, h = box_of(q)
    m = local(q)
    return [at(m, x, y) for x, y in ((-more, -more), (w + more, -more), (w + more, h + more), (-more, h + more))]


def bounds(q: dict) -> tuple[float, float, float, float]:
    more = q.get("width", 0) * (3 if q["kind"] == "arrow" else 1) / 2
    p = corners(q, more)
    return min(x for x, _ in p), min(y for _, y in p), max(x for x, _ in p), max(y for _, y in p)


def arrow(q: dict) -> list[tuple[float, float]]:
    """The outline of an arrow: a shaft and a head five widths long (PowerPoint's large head), shorter when the arrow is short."""
    dx, dy = q["x2"] - q["x1"], q["y2"] - q["y1"]
    n, w = math.hypot(dx, dy) or 1, q["width"]
    head = min(5 * w, n)
    ux, uy, half, wing = dx / n, dy / n, w / 2, head / 2
    return [(q["x1"] + ux * a - uy * b, q["y1"] + uy * a + ux * b) for a, b in ((0, -half), (n - head, -half), (n - head, -wing), (n, 0), (n - head, wing), (n - head, half), (0, half))]


def brace(q: dict) -> list[tuple[float, float]]:
    """A curly bracket along one side of its box, the tip outwards, in the layer's own place."""
    w, h, side = q["w"], q["h"], q["side"]
    long, deep = (h, w) if side in ("left", "right") else (w, h)
    r = min(deep / 2, long / 4)
    pts = [(deep - deep / 2 * math.sin(math.radians(i * 9)), r - r * math.cos(math.radians(i * 9))) for i in range(11)]
    pts += [(deep / 2 * math.cos(math.radians(i * 9)), long / 2 - r + r * math.sin(math.radians(i * 9))) for i in range(11)]
    pts += [(x, long - y) for x, y in reversed(pts)]
    return [{"left": (x, y), "right": (w - x, y), "top": (y, x), "bottom": (y, h - x)}[side] for x, y in pts]


def round_box(w, h, r) -> list[tuple[float, float]]:
    return [(cx + r * math.cos(math.radians(a + i * 9)), cy + r * math.sin(math.radians(a + i * 9)))
            for cx, cy, a in ((w - r, r, 270), (w - r, h - r, 0), (r, h - r, 90), (r, r, 180)) for i in range(11)]


def rgb(c: str) -> tuple[int, int, int]:
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def over(c: str) -> str:
    """Black or white, what can be read on this colour."""
    r, g, b = rgb(c)
    return "#1F1C18" if .299 * r + .587 * g + .114 * b > 165 else "#FFFFFF"


# ---------------------------------------------------------------- light

def summed(adj: dict, look: str) -> dict:
    p = LOOKS.get(look) or {}
    return {k: max(-100, min(100, (adj.get(k) or 0) + p.get(k, 0))) for k in ADJ} | {"levels": p.get("levels") or (0, 1)}


def plain(a: dict) -> bool:
    return not any(a[k] for k in ADJ) and tuple(a["levels"]) == (0, 1)


def curve(a: dict) -> list[int]:
    """768 values, red then green then blue: levels, light, contrast, warmth."""
    lo, hi = a["levels"]
    g, k = 2 ** (-a["light"] / 100), a["contrast"] / 100
    k, w, out = 1 + k * (.8 if k > 0 else .6), a["warm"] / 100 * .14, []
    for gain in (1 + w, 1.0, 1 - w):
        for v in range(256):
            x = max(0.0, min(1.0, (v / 255 - lo) / (hi - lo))) ** g
            out.append(int(max(0.0, min(255.0, ((x - .5) * k + .5) * gain * 255)) + .5))
    return out


def lit(im: Image.Image, a: dict, long: float) -> Image.Image:
    """Light, contrast, warmth, colour and sharpness on RGB. long: the longest side of the whole picture, in pixels of im."""
    if plain(a):
        return im
    im = im.point(curve(a))
    if a["colour"]:
        s = 1 + a["colour"] / 100
        r, g, b = .299 * (1 - s), .587 * (1 - s), .114 * (1 - s)
        im = im.convert("RGB", (r + s, g, b, 0, r, g + s, b, 0, r, g, b + s, 0))
    if a["sharp"]:
        y = im.convert("L")
        soft = y.filter(ImageFilter.BoxBlur(max(.5, long / 1400)))
        k, px, py, ps = a["sharp"] / 100 * (1.5 if a["sharp"] > 0 else .8), np.asarray(im), np.asarray(y), np.asarray(soft)
        out = np.empty_like(px)
        for i in range(0, im.height, 512):              # in bands: 24 million pixels as floats at once would be 300 MB
            d = (py[i:i + 512].astype(np.float32) - ps[i:i + 512]) * k
            out[i:i + 512] = np.clip(px[i:i + 512] + d[..., None] + .5, 0, 255)
        im = Image.fromarray(out)
    return im


# ---------------------------------------------------------------- putting things on the picture

def _mask(polys, holes, size):
    """How much of every pixel the shapes cover (holes are taken out again), as a mask: (mask, x, y) or None when nothing of it is on the picture.
    Pillow's own polygons end on whole pixels, one too many on two sides; here the edges are where they are, as in the browser."""
    pts = [p for q in polys for p in q]
    x0, y0 = max(0, math.floor(min(x for x, _ in pts))), max(0, math.floor(min(y for _, y in pts)))
    x1, y1 = min(size[0], math.ceil(max(x for x, _ in pts))), min(size[1], math.ceil(max(y for _, y in pts)))
    if x1 <= x0 or y1 <= y0:
        return None
    w, h = x1 - x0, y1 - y0
    fine = 8 if h < 3000 else 4                                              # lines per row of pixels; along a line the share is exact
    acc = np.zeros((h, w + 2), np.float32)
    for group, sign in ((polys, 1.0), (holes, -1.0)):
        for q in group:
            q = np.asarray(q, np.float64) - (x0, y0)
            n = np.roll(q, -1, 0)
            turn = sign * (1 if (q[:, 0] * n[:, 1] - n[:, 0] * q[:, 1]).sum() > 0 else -1)
            for (ax, ay), (bx, by) in zip(q, n):
                if ay == by:
                    continue
                s, (tx, ty, ux, uy) = (turn, (ax, ay, bx, by)) if by > ay else (-turn, (bx, by, ax, ay))
                a, b = max(0, math.ceil(ty * fine - .5)), min(h * fine, math.ceil(uy * fine - .5))
                if b <= a:
                    continue
                k = np.arange(a, b)
                x = np.clip(tx + ((k + .5) / fine - ty) * (ux - tx) / (uy - ty), 0, w)
                cell = x.astype(np.int64)
                part = (x - cell).astype(np.float32)
                np.add.at(acc, (k // fine, cell), -s / fine * (1 - part))
                np.add.at(acc, (k // fine, cell + 1), -s / fine * part)
    acc = np.cumsum(acc, 1, out=acc)[:, :w]
    return Image.fromarray((np.clip(np.abs(acc), 0, 1) * 255 + .5).astype(np.uint8)), x0, y0


def _stamp(im, got, colour, share=1.0):
    if not got:
        return
    m, x, y = got
    if share < 1:
        m = m.point([int(v * share + .5) for v in range(256)])
    if im.mode == "RGB":
        im.paste(colour, (x, y, x + m.width, y + m.height), m)
    else:
        t = Image.new("RGBA", m.size, (*colour, 0))
        t.putalpha(m)
        im.alpha_composite(t, (x, y))


def _tile(im, tile, m, ss=1):
    """An RGBA tile through a matrix (tile to picture) onto the picture. ss: worked out that much finer and then brought together."""
    ps = [at(m, x, y) for x, y in ((0, 0), (tile.width, 0), (tile.width, tile.height), (0, tile.height))]
    x0, y0 = max(0, math.floor(min(x for x, _ in ps)) - 1), max(0, math.floor(min(y for _, y in ps)) - 1)
    x1, y1 = min(im.width, math.ceil(max(x for x, _ in ps)) + 1), min(im.height, math.ceil(max(y for _, y in ps)) + 1)
    if x1 <= x0 or y1 <= y0:
        return
    to = inv(mul((ss, 0, -x0 * ss, 0, ss, -y0 * ss), m))
    got = tile.convert("RGBa").transform(((x1 - x0) * ss, (y1 - y0) * ss), Image.Transform.AFFINE, to, Image.Resampling.BICUBIC)
    got = (got.reduce(ss) if ss > 1 else got).convert("RGBA")
    if im.mode == "RGB":
        im.paste(got, (x0, y0), got)
    else:
        im.alpha_composite(got, (x0, y0))


def _write(rows, w, h, font, bold, size, halo=0.0, level=True):
    """Letters [(letter, x, y of the line it stands on)] as masks of w x h: (edge or None, letters, how much finer they are than w x h).
    Pillow sets a letter on whole pixels, the browser on parts of one: so they are written large and brought down."""
    ss = 1 if size > 150 or w * h > 8e6 else 2 if size > 70 or w * h > 1.5e6 else 4             # a large letter loses nothing on a whole pixel
    fill, line = Image.new("L", (w * ss, h * ss)), Image.new("L", (w * ss, h * ss)) if halo else None
    df, dl = ImageDraw.Draw(fill), ImageDraw.Draw(line) if halo else None
    for c, x, y in rows:
        f = _face(face_for(c, font, bold) or "hei", bold, size * ss)
        p = (round(x * ss), round((math.floor(y + .5) if level else y) * ss))
        if halo:
            dl.text(p, c, fill=255, font=f, anchor="ls", stroke_width=halo * ss)
        df.text(p, c, fill=255, font=f, anchor="ls")
    return line, fill, ss


def _text(im, q):
    z, size = lay(q), q["size"]
    turn, halo = q.get("rot") or 0, .06 * size if q["edge"] else 0
    if q["back"]:
        m = local(q)
        _stamp(im, _mask([[at(m, x, y) for x, y in round_box(z["w"], z["h"], .18 * size)]], [], im.size), rgb(q["back"]))
    grow = math.ceil(halo) + math.ceil(size * .3)
    w, h = math.ceil(z["w"]) + 2 * grow, math.ceil(z["h"]) + 2 * grow
    if turn:
        px, py, pw, ph, ox, oy = 0, 0, w, h, grow, grow
    else:                                                   # only the part that is on the picture
        px, py = max(0, math.floor(q["x"]) - grow), max(0, math.floor(q["y"]) - grow)
        pw, ph = min(im.width, math.floor(q["x"]) + w) - px, min(im.height, math.floor(q["y"]) + h) - py
        ox, oy = q["x"] - px, q["y"] - py
        if pw <= 0 or ph <= 0:
            return
    base = lambda i: oy + PAD_Y * size + i * LINE * size + (LINE - 1) / 2 * size + BASE * size
    line, fill, ss = _write([(c, ox + x, base(i)) for i, (row, _) in enumerate(z["lines"]) for c, x in row], pw, ph, q["font"], q["bold"], size, halo, not turn)
    for m, c in ((line, q["edge"]), (fill, q["color"])):
        if m is None:
            continue
        if turn:
            t = Image.new("RGBA", m.size, (*rgb(c), 0))
            t.putalpha(m)
            _tile(im, t, mul(local(q), (1 / ss, 0, -grow, 0, 1 / ss, -grow)), ss)
        else:
            _stamp(im, (m.reduce(ss) if ss > 1 else m, px, py), rgb(c))


def _num(im, q):
    n, s, r = 180, str(q["n"]), q["r"]
    ring = lambda k: [(q["x"] + k * math.cos(2 * math.pi * i / n), q["y"] + k * math.sin(2 * math.pi * i / n)) for i in range(n)]
    _stamp(im, _mask([ring(r)], [], im.size), (255, 255, 255))
    _stamp(im, _mask([ring(r * .9)], [], im.size), rgb(q["color"]))
    size = r * (1.15 if len(s) < 2 else .95 if len(s) < 3 else .72)
    w = sum(advance(c, "hei", True) for c in s) * size
    x0, y0, side = math.floor(q["x"] - r), math.floor(q["y"] - r), math.ceil(2 * r) + 2
    x, rows = q["x"] - w / 2 - x0, []
    for c in s:
        rows.append((c, x, q["y"] + .36 * size - y0))
        x += advance(c, "hei", True) * size
    _, m, ss = _write(rows, side, side, "hei", True, size)
    cut = (max(0, -x0), max(0, -y0), min(side, im.width - x0), min(side, im.height - y0))
    if cut[2] > cut[0] and cut[3] > cut[1]:
        _stamp(im, ((m.reduce(ss) if ss > 1 else m).crop(cut), x0 + cut[0], y0 + cut[1]), rgb(over(q["color"])))


def cells(w: float, h: float) -> tuple[int, int]:
    """The grid of what is hidden: three rows over the short side, so letters and faces leave nothing to work out."""
    c = max(min(w, h) / 3, 1)
    return max(1, min(400, math.ceil(w / c - .001))), max(1, min(400, math.ceil(h / c - .001)))


def noise(i: int, j: int, seed: int) -> int:
    """-20 to 20, the same in the browser: a guess can no longer be tested against the exact mean of a cell."""
    v = ((i + 1) * 73856093 ^ (j + 1) * 19349663 ^ (seed + 1) * 83492791) & 0xffffffff
    v = (v ^ v >> 13) * 1274126177 & 0xffffffff
    return (v ^ v >> 16) % 41 - 20


def _hide(im, q):
    """What was there is taken out of the picture: only a few means of large cells stay (or one colour), and they are what is drawn."""
    m, w, h = local(q), q["w"], q["h"]
    area = [at(m, x, y) for x, y in ((-.75, -.75), (w + .75, -.75), (w + .75, h + .75), (-.75, h + .75))]
    if not q.get("rot"):
        a, b = math.floor(q["x"]), math.floor(q["y"])
        c, d = math.ceil(q["x"] + w), math.ceil(q["y"] + h)
        area = [(a, b), (c, b), (c, d), (a, d)]
    got = _mask([area], [], im.size)
    if not got:
        return
    if q["how"] == "cover":
        return _stamp(im, got, rgb(q["color"]))
    nx, ny = cells(w, h)
    ox, oy = got[1], got[2]
    src = im.crop((ox, oy, ox + got[0].width, oy + got[0].height)).convert("RGBA")
    k = 8 if max(w / nx, h / ny) >= 8 else 4
    fine = mul(mul((1, 0, -ox, 0, 1, -oy), m), (w / nx / k, 0, 0, 0, h / ny / k, 0))
    patch = _sample(src, fine, nx * k, ny * k).reduce(k)
    p = np.asarray(patch).astype(np.float32)
    al = np.maximum(p[..., 3:], 1)
    c = np.where(p[..., 3:] > 0, p[..., :3] * 255 / al, 160)
    c = np.clip(c + np.array([[noise(i, j, q["seed"]) for i in range(nx)] for j in range(ny)], np.float32)[..., None], 0, 255)
    grid = Image.fromarray((c + .5).astype(np.uint8))
    x0, y0, M = got[1], got[2], inv(m)
    to = mul((nx / w, 0, 0, 0, ny / h, 0), mul(M, (1, 0, x0, 0, 1, y0)))
    if q["how"] == "mosaic":
        pic = _clamped(grid, to, got[0].size, Image.Resampling.NEAREST)
    else:
        pic = _clamped(grid, to, got[0].size, Image.Resampling.BILINEAR)
    if im.mode == "RGB":
        im.paste(pic, (x0, y0), got[0])
    else:
        pic.putalpha(got[0])
        im.alpha_composite(pic, (x0, y0))


def _sample(src, fine, w, h):
    """Means of an area of the picture, turned or not, weighted by what is there (premultiplied)."""
    k = max(1, int(max(math.hypot(fine[0], fine[3]), math.hypot(fine[1], fine[4]))))      # one point stands for k pixels: take their mean first
    s = src.convert("RGBa")
    if k > 1:
        ps = [at(fine, x, y) for x, y in ((0, 0), (w, 0), (w, h), (0, h))]
        x0, y0 = max(0, math.floor(min(x for x, _ in ps)) - k), max(0, math.floor(min(y for _, y in ps)) - k)
        s = s.crop((x0, y0, min(s.width, math.ceil(max(x for x, _ in ps)) + k), min(s.height, math.ceil(max(y for _, y in ps)) + k))).reduce(k)
        fine = mul((1 / k, 0, -x0 / k, 0, 1 / k, -y0 / k), fine)
    return s.transform((w, h), Image.Transform.AFFINE, fine, Image.Resampling.BILINEAR)


def _clamped(grid, to, size, how):
    """The grid over an area; at its edge the last cell goes on, as in the browser."""
    g = Image.fromarray(np.pad(np.asarray(grid), ((2, 2), (2, 2), (0, 0)), "edge"))
    return g.transform(size, Image.Transform.AFFINE, mul((1, 0, 2, 0, 1, 2), to), how)


def soft_edge(q: dict) -> float:
    return max(1.0, min(q["w"], q["h"]) * .18)


def _tone(im, q, long):
    """Light for one part of the picture (or for all but that part), with a soft edge."""
    k = max(1, int(soft_edge(q) / 6))
    w, h, m = math.ceil(im.width / k), math.ceil(im.height / k), inv(local(q))
    xs, ys = (np.arange(w, dtype=np.float32) + .5) * k, ((np.arange(h, dtype=np.float32) + .5) * k)[:, None]
    f, lx, ly = soft_edge(q), m[0] * xs + m[1] * ys + m[2], m[3] * xs + m[4] * ys + m[5]
    ease = lambda v: (lambda t: t * t * (3 - 2 * t))(np.clip(v / f, 0, 1))
    a = ease(np.minimum(lx, q["w"] - lx)) * ease(np.minimum(ly, q["h"] - ly))
    mask = Image.fromarray((np.clip(1 - a if q["out"] else a, 0, 1) * 255 + .5).astype(np.uint8))
    if k > 1:
        mask = mask.resize((w * k, h * k), Image.Resampling.BILINEAR).crop((0, 0, *im.size))
    new = lit(im.convert("RGB"), summed(q["adj"], "none"), long)
    if im.mode == "RGBA":
        new.putalpha(im.getchannel("A"))
        mask = ImageChops.darker(mask, im.getchannel("A").point(lambda v: 255 if v else 0))
    im.paste(new, (0, 0), mask)


def _shine(im, q):
    """A highlighter: it darkens like ink, so black letters stay black."""
    got = _mask([corners(q)], [], im.size)
    if not got:
        return
    m, x, y = got
    under, ink = im.crop((x, y, x + m.width, y + m.height)), Image.new("RGB", m.size, rgb(q["color"]))
    mixed = ImageChops.multiply(under.convert("RGB"), ink)
    if im.mode == "RGB":
        return im.paste(mixed, (x, y), m)
    al = under.getchannel("A")
    out = Image.composite(Image.composite(mixed, ink, al), under.convert("RGB"), m)
    out.putalpha(ImageChops.lighter(al, m))
    im.paste(out, (x, y))


def scaled(q: dict, k: float, dx: float, dy: float) -> dict:
    """A layer moved by dx, dy and then made k times as large."""
    r = dict(q)
    for a, d in (("x", dx), ("x1", dx), ("x2", dx), ("y", dy), ("y1", dy), ("y2", dy)):
        if a in r:
            r[a] = (r[a] + d) * k
    for a in ("w", "h", "size", "width", "r"):
        if a in r:
            r[a] = r[a] * k
    return r


def put(im: Image.Image, q: dict, pics, long: float) -> None:
    """One layer, already in pixels of im."""
    k = q["kind"]
    if k == "text":
        return _text(im, q)
    if k == "num":
        return _num(im, q)
    if k == "hide":
        return _hide(im, q)
    if k == "tone":
        return _tone(im, q, long)
    if k == "shine":
        return _shine(im, q)
    if k == "pic":
        src = pics(q["src"])
        w, h = max(1, round(q["w"])), max(1, round(q["h"]))
        t = (src if src.size == (w, h) else src.convert("RGBa").resize((w, h), Image.Resampling.LANCZOS)).convert("RGBA")
        if q["share"] < 1:
            t.putalpha(t.getchannel("A").point([int(v * q["share"] + .5) for v in range(256)]))
        return _tile(im, t, mul(local(q), (q["w"] / w, 0, 0, 0, q["h"] / h, 0)))
    colour = rgb(q["color"])
    if k == "arrow":
        return _stamp(im, _mask([arrow(q)], [], im.size), colour)
    if k == "line":
        dx, dy = q["x2"] - q["x1"], q["y2"] - q["y1"]
        n = math.hypot(dx, dy) or 1
        ox, oy = -dy / n * q["width"] / 2, dx / n * q["width"] / 2
        return _stamp(im, _mask([[(q["x1"] + ox, q["y1"] + oy), (q["x2"] + ox, q["y2"] + oy), (q["x2"] - ox, q["y2"] - oy), (q["x1"] - ox, q["y1"] - oy)]], [], im.size), colour)
    m, w, h, e = local(q), q["w"], q["h"], q["width"] / 2
    if k == "bracket":
        pts, polys = [at(m, *p) for p in brace(q)], []
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):                # a short plank per piece and a disc on every joint
            n = math.hypot(bx - ax, by - ay) or 1
            ox, oy = -(by - ay) / n * e, (bx - ax) / n * e
            polys += [[(ax + ox, ay + oy), (bx + ox, by + oy), (bx - ox, by - oy), (ax - ox, ay - oy)]]
        polys += [[(x + e * math.cos(a * math.pi / 8), y + e * math.sin(a * math.pi / 8)) for a in range(16)] for x, y in pts[1:-1]]
        return _stamp(im, _mask(polys, [], im.size), colour)
    if k == "box":
        ring = lambda g: [at(m, x, y) for x, y in ((-g, -g), (w + g, -g), (w + g, h + g), (-g, h + g))]
    else:
        ring = lambda g: [at(m, w / 2 + (w / 2 + g) * math.cos(math.pi * i / 120), h / 2 + (h / 2 + g) * math.sin(math.pi * i / 120)) for i in range(240)]
    if q["fill"]:
        _stamp(im, _mask([ring(0)], [], im.size), colour, .22)
    _stamp(im, _mask([ring(e)], [ring(-e)] if min(w, h) > 2 * e else [], im.size), colour)


# ---------------------------------------------------------------- the whole picture

def srgb(icc: bytes | None) -> bool:
    """Are the colours those of a screen already? Most files say so in a profile that changes nothing."""
    try:
        return not icc or "srgb" in ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(icc))).lower()
    except (ImageCms.PyCMSError, OSError, ValueError):
        return False


def upright(im: Image.Image) -> Image.Image:
    """The first frame as it is meant to be seen: turned as the camera says, in the colours of a screen, RGB or RGBA."""
    icc = im.info.get("icc_profile")
    im = ImageOps.exif_transpose(im)
    if im.mode in ("I;16", "I;16B", "I;16L", "I"):
        im = Image.fromarray((np.asarray(im).astype(np.uint32) >> 8).clip(0, 255).astype(np.uint8))
    seen = "RGBA" if im.mode in ("RGBA", "LA", "PA", "RGBa", "La") or "transparency" in im.info else "RGB"
    if icc and im.mode in ("RGB", "RGBA", "CMYK", "L"):
        try:
            prof = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            if not srgb(icc):
                al = im.getchannel("A") if im.mode == "RGBA" else None
                im = ImageCms.profileToProfile(im.convert("RGB") if im.mode == "RGBA" else im, prof, ImageCms.createProfile("sRGB"), ImageCms.Intent.RELATIVE_COLORIMETRIC, "RGB")
                if al:
                    im.putalpha(al)
        except (ImageCms.PyCMSError, OSError, ValueError):       # a broken profile: the numbers as they are
            pass
    im = im.convert(seen)
    if seen == "RGBA" and im.getextrema()[3][0] == 255:
        im = im.convert("RGB")
    im.info = {}
    return im


def out_size(s: dict, most: int = 0) -> tuple[int, int]:
    _, _, w, h = s["crop"]
    long = s["long"] or max(round(w), round(h))
    if most:
        long = min(long, most)
    k = long / max(w, h)
    return max(1, round(w * k)), max(1, round(h * k))


def ground(s: dict, base: Image.Image, size: tuple[int, int]) -> Image.Image:
    """The picture itself: mirrored, turned, straightened, cut, sized and lit; nothing on it yet."""
    x, y, w, h = s["crop"]
    if s["angle"]:
        n = max(1, round(w)), max(1, round(h))
        m = mul(inv(frame_of(s["w"], s["h"], s["flip"], s["turn"], s["angle"])), (w / n[0], 0, x, 0, h / n[1], y))
        b = base.convert("RGBa") if base.mode == "RGBA" else base
        im = b.transform(n, Image.Transform.AFFINE, m, Image.Resampling.BICUBIC, fillcolor=(255, 255, 255) if base.mode == "RGB" else (0, 0, 0, 0))
        im = im.convert(base.mode)
    else:
        im = base
        if s["flip"]:
            im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if s["turn"]:
            im = im.transpose({1: Image.Transpose.ROTATE_270, 2: Image.Transpose.ROTATE_180, 3: Image.Transpose.ROTATE_90}[s["turn"]])
        im = im.crop((round(x), round(y), round(x) + max(1, round(w)), round(y) + max(1, round(h))))
    if im.size != size:
        im = im.convert("RGBa").resize(size, Image.Resampling.LANCZOS).convert("RGBA") if im.mode == "RGBA" else im.resize(size, Image.Resampling.LANCZOS, reducing_gap=3)
    a = summed(s["adj"], s["look"])
    if plain(a):
        return im.copy() if im is base else im
    al = im.getchannel("A") if im.mode == "RGBA" else None
    im = lit(im.convert("RGB"), a, max(size))
    if al:
        im.putalpha(al)
    return im


def draw(s: dict, base: Image.Image, pics, most: int = 0, only=None) -> Image.Image:
    """The finished picture. most: no side longer than this (a small one to look at). only: a test which layers are put on it."""
    with LOCK:
        size = out_size(s, most)
        im = ground(s, base, size)
        k = max(size) / max(s["crop"][2], s["crop"][3])
        for q in s["layers"]:
            if only is None or only(q):
                put(im, scaled(q, k, -s["crop"][0], -s["crop"][1]), pics, max(size))
        return im


def hue_name(c: str) -> tuple[str, str]:
    """What a person calls a colour, for the history and for a screen reader."""
    h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in rgb(c)))
    if v < .22:
        return "黑色", "black"
    if s < .15:
        return ("白色", "white") if v > .9 else ("灰色", "grey")
    return [("红色", "red"), ("橙色", "orange"), ("黄色", "yellow"), ("绿色", "green"), ("蓝色", "blue"), ("紫色", "purple"), ("红色", "red")][
        0 if h < .04 else 1 if h < .11 else 2 if h < .19 else 3 if h < .47 else 4 if h < .72 else 5 if h < .9 else 6]
