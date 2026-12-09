"""Label every slide of a contributed deck with no model: archetype, quality, style and density.

    archetype  learn.archetype (cover, section, agenda, table, chart, cards, text, picture, closing, drawing)
    quality    high | mid | low from measurable signals, weighted in QUALITY:
                 font      the smallest type on the page against the engine's 14px floor (critic.py)
                 fit       text boxes whose words cannot fit their box, and boxes off the slide
                 contrast  text colour against the fill under it (WCAG ratio, util.contrast)
                 align     share of boxes that share an edge or a centre with another box (grid fit)
                 space     empty share of the page (too empty or too packed loses points)
    style      huawei | other: palette and font distance to the Huawei-like packs (STYLE)
    density    low | mid | high: words per slide, CJK by character and latin by word (DENSITY, 40 and 120)

Every threshold and weight is in the three dicts below. They are first guesses: calibrate them on about 200
real pages (label by hand, compare, move the numbers) before the hub ranks on them.

Everything here reads the slide dicts of learn.read_pptx and, when there is a picture of the original, the
measure of learn.measure. It never looks at what the words say, and its output carries no words.
"""
from __future__ import annotations

import colorsys
import hashlib
import json
import math

from ..style import load_pack
from ..util import contrast
from . import learn

W, HGT = learn.W, learn.HGT

QUALITY = {
    "weights": {"font": 0.25, "fit": 0.25, "contrast": 0.20, "align": 0.15, "space": 0.15},
    "font_floor": 14.0,        # px on the 1920 frame: the engine's min_font floor
    "font_good": 24.0,         # px at and above which type size costs nothing
    "contrast_floor": 2.0,     # ratio at and below which the signal is 0
    "contrast_good": 4.5,      # WCAG AA for body text
    "align_tol": 8.0,          # px: edges this close count as aligned
    "empty_ok": (0.15, 0.70),  # empty share of a content page that costs nothing
    "empty_max": 0.95,         # empty share at which the space signal reaches 0
    "fit_slack": 1.25,         # a text box may need this much more height than it has before it overflows
    "offslide_tol": 0.01,      # share of the frame a box may poke out
    "high": 0.80,              # score at and above which a page is high
    "mid": 0.55,               # score at and above which a page is mid
    "default_px": 36.0,        # text with no size of its own: 18 pt, PowerPoint's body default
}
STYLE = {
    "packs": ("hw-report", "huawei-red", "huawei-review"),
    "colour_weight": 0.7,       # the rest is the font distance
    "threshold": 0.35,          # distance at or under which a page is huawei
    "saturated": 0.35,          # HSV saturation that makes a colour a brand colour, not a grey
    "generic_fonts": ("arial", "segoe ui", "calibri", "consolas", "cascadia mono", "jetbrains mono", "times new roman"),
    "font_alias": {"微软雅黑": "microsoft yahei"},
}
DENSITY = {"low": 40, "high": 120}     # words per slide: under low is low, over high is high
SPARE = {"cover", "section", "closing", "picture"}   # pages that are meant to be mostly empty


# ---------------------------------------------------------------- signals

def _clamp(v: float) -> float:
    return max(0.0, min(1.0, v))


def _ramp(v: float, lo: float, hi: float) -> float:
    return _clamp((v - lo) / (hi - lo)) if hi != lo else float(v >= hi)


def _content(slide: dict) -> list[dict]:
    return [e for e in slide["elements"] if e["kind"] != "line" and not learn.chrome(e)]


def _text_width(text: str, px: float) -> float:
    return sum(px if learn.CJK.match(ch) else 0.52 * px for ch in text)


def _overflows(e: dict) -> bool:
    x, y, w, h = e["box"]
    if w <= 4 or h <= 4:
        return False
    need = 0.0
    for p in e["paras"]:
        px = p.get("px") or QUALITY["default_px"]
        lines = max(1, math.ceil(_text_width(p["text"], px) / max(w * 0.95, 1)))
        need += lines * px * 1.2
    return need > h * QUALITY["fit_slack"] + 4


def _offslide(e: dict) -> bool:
    if e["kind"] not in ("text", "table", "chart"):
        return False                    # pictures and shapes may bleed off the page on purpose
    x, y, w, h = e["box"]
    t = QUALITY["offslide_tol"]
    return x < -t * W or y < -t * HGT or x + w > (1 + t) * W or y + h > (1 + t) * HGT


def _under(e: dict, els: list[dict], bg: str) -> str:
    """The fill under a text box: its own, else the smallest filled box below it that holds its centre."""
    if e.get("fill"):
        return e["fill"]
    cx, cy = e["box"][0] + e["box"][2] / 2, e["box"][1] + e["box"][3] / 2
    below = []
    for o in els:
        if o is e:
            break                        # elements come in z order: only those before it are under it
        if o.get("fill") and o["box"][0] <= cx <= o["box"][0] + o["box"][2] and o["box"][1] <= cy <= o["box"][1] + o["box"][3]:
            below.append(o)
    return min(below, key=lambda o: o["box"][2] * o["box"][3])["fill"] if below else bg


def _aligned(els: list[dict]) -> float:
    if len(els) < 2:
        return 1.0
    tol = QUALITY["align_tol"]

    def edges(e):
        x, y, w, h = e["box"]
        return (("x", x), ("x", x + w), ("cx", x + w / 2), ("y", y), ("y", y + h))
    hit = 0
    for e in els:
        mine = edges(e)
        if any(k1 == k2 and abs(v1 - v2) <= tol for o in els if o is not e for k1, v1 in mine for k2, v2 in edges(o)):
            hit += 1
    return hit / len(els)


def _empty(els: list[dict]) -> float:
    """Share of the 48 x 27 grid no box covers. Boxes, not ink: thin text strokes would make every text page
    look empty on the measured picture."""
    gx, gy = learn.GRID
    cw, ch = W / gx, HGT / gy
    on = set()
    for e in els:
        x, y, w, h = e["box"]
        if w * h >= 0.8 * W * HGT:
            continue                     # a full-page backdrop is not content
        for i in range(max(0, int(x // cw)), min(gx, int(math.ceil((x + w) / cw)))):
            for j in range(max(0, int(y // ch)), min(gy, int(math.ceil((y + h) / ch)))):
                on.add((i, j))
    return 1 - len(on) / (gx * gy)


def signals(slide: dict, arche: str, measure: dict | None = None) -> dict:
    """The measured signals of one slide, each with its 0-to-1 score. None where nothing could be measured."""
    els = _content(slide)
    texts = [e for e in els if e["kind"] == "text"]
    sizes = [p["px"] for e in texts for p in e["paras"] if p.get("px")]
    min_px = min(sizes) if sizes else None
    over = sum(1 for e in texts if _overflows(e))
    off = sum(1 for e in els if _offslide(e))
    bg = (measure or {}).get("bg") or "#FFFFFF"
    ratios = [contrast(p["color"], _under(e, slide["elements"], bg)) for e in texts for p in e["paras"]
              if p.get("color") and learn.HEX.match(p["color"])]
    worst = min(ratios) if ratios else None
    empty = _empty(els)
    q = QUALITY
    lo, hi = q["empty_ok"]
    if arche in SPARE:
        space = 1.0
    elif empty > hi:
        space = 1 - _ramp(empty, hi, q["empty_max"])
    elif empty < lo:
        space = _ramp(empty, 0.0, lo)
    else:
        space = 1.0
    boxes = [e for e in els if e["kind"] in ("text", "table", "chart", "picture")]
    return {
        "min_px": min_px, "overflow": over, "offslide": off, "contrast": round(worst, 2) if worst else None,
        "aligned": round(_aligned(boxes), 3), "empty": round(empty, 3),
        "scores": {"font": round(_ramp(min_px, q["font_floor"], q["font_good"]), 3) if min_px else 1.0,
                   "fit": round(_clamp(1 - over / max(len(texts), 1) - 0.5 * off), 3),
                   "contrast": round(_ramp(worst, q["contrast_floor"], q["contrast_good"]), 3) if worst else 1.0,
                   "align": round(_aligned(boxes), 3), "space": round(space, 3)}}


def quality(sig: dict) -> tuple[str, int]:
    w = QUALITY["weights"]
    score = sum(w[k] * sig["scores"][k] for k in w) / sum(w.values())
    label = "high" if score >= QUALITY["high"] else "mid" if score >= QUALITY["mid"] else "low"
    if label == "high" and ((sig["min_px"] and sig["min_px"] < QUALITY["font_floor"]) or sig["offslide"]):
        label = "mid"                   # under the type floor or off the page is never a page to copy
    return label, round(score * 100)


# ---------------------------------------------------------------- style and density

def _rgb(c: str) -> tuple[int, int, int]:
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def _saturated(c: str) -> bool:
    r, g, b = (v / 255 for v in _rgb(c))
    _, s, v = colorsys.rgb_to_hsv(r, g, b)
    return s >= STYLE["saturated"] and v >= 0.2


def _font_key(f: str) -> str:
    k = f.strip().lower()
    return STYLE["font_alias"].get(f.strip(), k)


_REF: dict = {}


def reference() -> dict:
    """The colours and distinctive fonts of the Huawei-like packs (read from packs/*.json once)."""
    if not _REF:
        cols, fonts = set(), set()
        for name in STYLE["packs"]:
            p = load_pack(name)
            c = p["colors"]
            for v in [c.get("accent"), c.get("title_ink")] + list(c.get("series") or []):
                if v and learn.HEX.match(v) and _saturated(v):
                    cols.add(v.upper())
            f = p.get("fonts") or {}
            for k in ("display", "body"):
                fonts.update(_font_key(x) for x in f.get(k) or [])
            fonts.update(_font_key(f[k]) for k in ("office_latin", "office_ea") if f.get(k))
        _REF.update(colours=sorted(cols), fonts=sorted(fonts - set(STYLE["generic_fonts"])))
    return _REF


def colours_of(slide: dict, measure: dict | None = None) -> list[str]:
    out = [e["fill"] for e in slide["elements"] if e.get("fill")]
    out += [p["color"] for e in slide["elements"] if e["kind"] == "text" for p in e["paras"] if p.get("color")]
    if measure:
        out += [measure["accent"]] if measure.get("accent") else []
        out += [c for c, _ in measure.get("palette") or []]
    return [c.upper() for c in out if c and learn.HEX.match(c)]


def style_of(colours: list[str], fonts: list[str], fallback: list[str] = ()) -> tuple[str, float]:
    ref = reference()
    sat = [c for c in colours if _saturated(c)] or [c for c in fallback if c and _saturated(c)]
    if sat:
        cd = min(math.dist(_rgb(a), _rgb(b)) for a in sat for b in ref["colours"]) / math.dist((0, 0, 0), (255, 255, 255))
    else:
        cd = 1.0                         # no brand colour on the page: no evidence for the style
    keys = [_font_key(f) for f in fonts if f]
    fd = 0.0 if any(k in ref["fonts"] for k in keys) else (1.0 if keys else 0.5)
    d = STYLE["colour_weight"] * cd + (1 - STYLE["colour_weight"]) * fd
    return ("huawei" if d <= STYLE["threshold"] else "other"), round(d, 3)


def density(words: int) -> str:
    return "low" if words < DENSITY["low"] else "high" if words > DENSITY["high"] else "mid"


def classify(deck: dict, measures: list[dict | None] | None = None) -> list[dict]:
    """One record per slide: labels (the enums a skill may carry) and the signals behind them (kept locally)."""
    n = len(deck["slides"])
    measures = measures or [None] * n
    accent = learn.title_colour(deck)
    out = []
    for i, (s, m) in enumerate(zip(deck["slides"], measures)):
        arche = learn.archetype(s, i, n)
        sig = signals(s, arche, m)
        q, score = quality(sig)
        st, dist = style_of(colours_of(s, m), deck.get("fonts") or [], [accent] if accent else [])
        out.append({"n": s["n"], "archetype": arche, "words": s["words"],
                    "labels": {"quality": q, "style": st, "density": density(s["words"]), "score": score},
                    "signals": {**sig, "style_distance": dist}})
    return out


# ---------------------------------------------------------------- fingerprint (dedupe)

GRID_Q = 24


def _qhex(c: str | None) -> str | None:
    if not c or not learn.HEX.match(c):
        return None
    return "#" + "".join(f"{(v // 32) * 32:02X}" for v in _rgb(c))


def slide_fingerprint(sl: dict) -> str:
    """Quantized geometry and archetype of one slide pattern (labels and counts left out)."""
    els = sorted([e["kind"]] + [round(v * GRID_Q) for v in e["box"]] for e in sl.get("elements") or [])
    return hashlib.sha256(json.dumps([sl.get("archetype"), els], separators=(",", ":")).encode()).hexdigest()[:16]


def fingerprint(patterns: dict, style: dict) -> str:
    """The whole pack: every slide's fingerprint in order, plus the quantized palette and accent."""
    pal = sorted({q for q in (_qhex(c) for c in (style.get("palette") or [])[:4]) if q})
    body = {"slides": [slide_fingerprint(s) for s in patterns.get("slides") or []], "palette": pal,
            "accent": _qhex(style.get("accent"))}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


# ---------------------------------------------------------------- what the deck call reads

def describe(sl: dict) -> str:
    """One line on a page pattern, from its structure only: what sits where, how dense, how big the type."""
    els = [e for e in sl.get("elements") or [] if e["kind"] in ("text", "table", "chart", "picture")]
    body = [e for e in els if e["box"][1] >= 0.15 or e["kind"] != "text"]
    parts = []
    for k in ("table", "chart", "picture"):
        ks = [e for e in body if e["kind"] == k]
        if ks:
            w = max(e["box"][2] for e in ks)
            parts.append(f"{len(ks)} {k}{'s' if len(ks) > 1 else ''} (widest {round(w * 100)}% of the page)")
    tx = [e for e in body if e["kind"] == "text"]
    if tx:
        rows = {}
        for e in tx:
            rows.setdefault(round(e["box"][1] * 8), []).append(e)
        side = max(len(r) for r in rows.values())
        parts.append(f"{len(tx)} text box(es){f', up to {side} side by side' if side > 1 else ''}")
    sizes = [p for e in tx for p in (e.get("px") or []) if p]
    lab = sl.get("labels") or {}
    tail = f"; about {sl.get('words', 0)} words" + (f", smallest type {round(min(sizes))}px" if sizes else "")
    return f"{sl.get('archetype')}: " + (", ".join(parts) or "title only") + tail + \
        (f" [{lab.get('quality')}, {lab.get('density')} density]" if lab else "")
