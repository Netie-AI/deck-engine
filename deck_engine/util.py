"""Small shared helpers: escaping, seeded choice, number formatting, colour maths, text estimates."""
from __future__ import annotations

import hashlib
import html
import json
import math
import random
import re
from decimal import Decimal

SLIDE_W, SLIDE_H = 1920, 1080
EMU_PER_PX = 6350          # 12192000 EMU / 1920 px
PT_PER_PX = 0.5            # 960 pt / 1920 px


def esc(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def attr_json(obj) -> str:
    return esc(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


# A number and the unit after it stay on one line: CSS may break Chinese between any two
# characters, which split 190公斤 into "190公" and "斤".
NUM_UNIT = re.compile(r"((?<![A-Za-z0-9_#&.])[-+]?\d[\d,.]*\s?(?:个百分点|百分点|公斤|千克|万元|亿元|万吨|小时|分钟|"
                      r"[%％万亿元天批条个项家件吨年月日倍点人次单台位箱]|pts?\b|kg\b|pp\b))")


EMU_SLIDE_W = 12192000     # the engine's 13.333 in wide slide, 1920 px


def page_size(spec: dict) -> tuple[int, int]:
    """(width, height) in px of the deck's pages: 1920x1080, or 1920 wide at the deck's own shape when
    meta.slide_size {w, h} (EMU) gives one (canvas decks rebuilt from a 4:3 or custom-size original)."""
    sz = ((spec or {}).get("meta") or {}).get("slide_size") if isinstance(spec, dict) else None
    if isinstance(sz, dict) and isinstance(sz.get("w"), int) and isinstance(sz.get("h"), int) and sz["w"] > 0:
        return SLIDE_W, max(200, round(SLIDE_W * sz["h"] / sz["w"]))
    return SLIDE_W, SLIDE_H


def rich(s) -> str:
    """Escape text but keep two inline marks: **strong** and ==highlight== (accent colour)."""
    t = NUM_UNIT.sub(r'<span class="nw">\1</span>', esc(s))
    t = re.sub(r"\*\*(.+?)\*\*", r'<b>\1</b>', t)

    def _hl(m):
        inner = m.group(1)
        if not inner.strip():
            return inner
        return f'<em class="hl">{inner}</em>'

    t = re.sub(r"==(.+?)==", _hl, t)
    t = re.sub(r"\{hl\}(.*?)\{/hl\}", _hl, t)
    t = t.replace("\n", "<br>")
    return t


def plain(s) -> str:
    return re.sub(r"\*\*|==", "", "" if s is None else str(s))


class Rng:
    """Deterministic chooser. Same seed + same key -> same choice, so a deck re-renders identically,
    while a new seed gives a different but still governed composition."""

    def __init__(self, seed):
        self.seed = str(seed)

    def pick(self, key: str, options):
        options = list(options)
        h = int(hashlib.sha256(f"{self.seed}:{key}".encode()).hexdigest(), 16)
        return options[h % len(options)]

    def rand(self, key: str) -> random.Random:
        h = int(hashlib.sha256(f"{self.seed}:{key}".encode()).hexdigest(), 16)
        return random.Random(h)


# ---------- numbers ----------

# A kicker the engine wrote itself (hw-report's "2.1 · Plan", a slide's "auto_kicker": true) opens with a
# section number: an ordinal, not a figure of the data. page_text reports it under "markers" (data-ordinal).
# A kicker the spec wrote is the writer's text and stays text, numbers and all: a guard must see it.
_ORDINAL_KICKER = re.compile(r"^(\d{1,2}(?:\.\d{1,2})?)(?=$|\s*[·.:|/-]\s)")


def kicker_html(text, engine_wrote=False) -> str:
    text = str(text or "")
    m = _ORDINAL_KICKER.match(text) if engine_wrote else None
    if not m:
        return esc(text)
    return f'<span data-ordinal>{esc(m.group(1))}</span>{esc(text[m.end(1):])}'


def places(v: float, cap: int = 2) -> int:
    """Decimal places that show v: its own digits, at most `cap`, but two significant ones when it is under 1, however small
    (up to 15: what is smaller is the rest of a sum, not a figure). Own digits come from 15 significant ones, so float noise is no digit."""
    if v == int(v):
        return 0
    own = max(0, -Decimal(f"{v:.15g}").normalize().as_tuple().exponent)
    need = max(cap, 1 - math.floor(math.log10(abs(v)))) if abs(v) < 1 else cap
    return min(own, need, 15)


def fmt_num(v, decimals=None, unit="", sign=False, usual=None) -> str:
    """decimals: what the spec asks for. usual: the places of this format when it asks for none; a figure that is not 0
    then still never reads as 0."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, float) and not math.isfinite(v):
        return ""          # never print nan or inf; schema and sources keep them out of specs
    av, auto = abs(v), decimals is None
    decimals = usual if auto else decimals
    if decimals is None:
        # 113.4 stays 113.4: a figure given with one decimal keeps it, so rows of 113.4 and 112.7 do not both read 113
        decimals = 0 if float(v).is_integer() or av >= 1000 or (av >= 100 and abs(round(v, 1) - v) > 1e-9) else (1 if av >= 1 else 2)
    if auto and 1e-12 < av < 1 and float(f"{av:.{decimals}f}") == 0:
        decimals = places(v)
    s = f"{v:,.{decimals}f}"
    if sign and v > 0:
        s = "+" + s
    return s + (unit or "")


def nice_ticks(lo: float, hi: float, n: int = 5):
    if hi == lo:
        hi = lo + 1
    span = hi - lo
    raw = span / max(n, 1)
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if span / step <= n:
            break
    start = math.floor(lo / step) * step
    end = math.ceil(hi / step) * step
    ticks, v = [], start
    while v <= end + step * 1e-9:
        ticks.append(round(v, 10))
        v += step
    return ticks, step


# ---------- colour ----------

def hex_rgb(h: str):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_hex(r, g, b) -> str:
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(x)))) for x in (r, g, b))


def mix(a: str, b: str, t: float) -> str:
    ra, rb = hex_rgb(a), hex_rgb(b)
    return rgb_hex(*(ra[i] + (rb[i] - ra[i]) * t for i in range(3)))


def luminance(h: str) -> float:
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = hex_rgb(h)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def on_color(bg: str, light="#FFFFFF", dark="#111418") -> str:
    """Text colour for a filled shape: white unless dark text reads clearly better."""
    return light if contrast(light, bg) >= 4.5 or contrast(light, bg) >= contrast(dark, bg) else dark


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


# ---------- text estimates (used only to plan space; the browser has the final word) ----------

def is_cjk(ch: str) -> bool:
    o = ord(ch)
    return 0x2E80 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFFEF or 0x3000 <= o <= 0x303F


def text_width(text: str, px: float, bold=False) -> float:
    w = 0.0
    for ch in plain(text):
        if is_cjk(ch):
            w += 1.0
        elif ch in "il.,:;'|!":
            w += 0.28
        elif ch in "mwMW@%":
            w += 0.86
        elif ch.isupper() or ch.isdigit():
            w += 0.64
        elif ch == " ":
            w += 0.28
        else:
            w += 0.53
    return w * px * (1.05 if bold else 1.0)


def est_lines(text: str, px: float, width: float, bold=False) -> int:
    if not text:
        return 0
    lines = 0
    for para in plain(text).split("\n"):
        lines += max(1, math.ceil(text_width(para, px, bold) / max(width, 1)))
    return lines


# ---------------------------------------------------------------- image policy
# The CLI trusts the spec author. The HTTP API flips this to confine=True, remote=False so a caller can only
# use data: URIs or files inside the asset folder, and the headless browser never touches the network.
IMAGE_POLICY = {"confine": False, "remote": True, "pack_roots": []}
DATA_IMAGE = re.compile(r"data:image/(?:png|jpe?g|gif|webp|bmp|svg\+xml);base64,([A-Za-z0-9+/]+={0,2})")
WEB_IMAGE = re.compile(r"https?://[^\s\"'<>`\\]+")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".bmp"}


def is_data_image(src) -> bool:
    """A data: URI of a picture type, base64 from the first character to the last, and nothing else."""
    m = DATA_IMAGE.fullmatch(src) if isinstance(src, str) else None
    return m is not None and (m.end(1) - m.start(1)) % 4 == 0


def image_ref(src: str, base_dir=None):
    """Resolve an image reference: returns the src string (data:/http) or a checked local Path."""
    from pathlib import Path
    src = str(src or "")
    if src[:5].lower() == "data:":
        if not is_data_image(src):
            raise ValueError("image src: a data: URI has to be a base64 PNG, JPEG, GIF, WebP, BMP or SVG and nothing else")
        return src
    if src.startswith(("http://", "https://")):
        if not IMAGE_POLICY["remote"]:
            raise ValueError("remote image URLs are disabled on this server; send a data: URI or an asset file name")
        if not WEB_IMAGE.fullmatch(src):
            raise ValueError("image src: not a web address")
        return src
    p = Path(src)
    if not p.is_absolute() and base_dir:
        p = Path(base_dir) / p
    p = p.resolve()
    if p.suffix.lower() not in IMAGE_EXT:
        raise ValueError(f"not an image file type: {p.suffix or src}")
    if IMAGE_POLICY["confine"]:
        allowed = [Path(base_dir or ".").resolve()]
        for extra in IMAGE_POLICY.get("pack_roots") or ():
            try:
                allowed.append(Path(extra).resolve())
            except OSError:
                pass
        if not any(a == p or a in p.parents for a in allowed):
            raise ValueError("image path is outside the asset folder")
    if not p.exists():
        raise FileNotFoundError(f"image not found: {src}")
    return p
