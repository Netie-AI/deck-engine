"""Depth for dense pages: a ground of native shapes behind the content, and every block on a sheet in front of it.

`style.stage` names one ground for the whole deck ({"kind": "mast"}), so a deck of twenty dense pages reads as one design;
`slide.stage` changes or drops it on one page ("none"). Nothing here carries a word: the grounds are boxes and ellipses in
the deck's own accent, drawn first, so in PowerPoint each one can be brought forward or sent back.
"""
from __future__ import annotations

from .util import contrast, mix

KINDS = {
    "mast": "a deep head from edge to edge; the first row of sheets stands half in front of it",
    "side": "a deep slab enters from the right edge behind the sheets",
    "shelf": "the sheets stand on a deep shelf that runs across the page",
    "tray": "a tinted tray with a deep corner behind it carries all sheets",
    "arc": "a very large circle rises behind the sheets",
    "fold": "one half of the page is tinted from edge to edge, a deep edge marks the fold",
    "scene": "a picture under a deep glaze fills the head from edge to edge; the first row of sheets stands half in front of it",
}
BARE_IN = 14                  # words with no panel of their own keep this distance from the edge of their sheet


def check(v, path: str) -> list[str]:
    if v in (None, "none"):
        return []
    kind = v.get("kind") if isinstance(v, dict) else v
    out = [] if isinstance(kind, str) and kind in (*KINDS, "none") else [f"{path}: '{kind}' is not one of {sorted(KINDS)} or none"]
    if isinstance(v, dict) and (extra := sorted(set(v) - {"kind", "flip", "image"})):
        out.append(f"{path}: unknown fields {extra}, known: kind, flip, image")
    return out


def of(slide: dict, st) -> dict | None:
    """The ground of this page: the slide's own, else the deck's. A dark pack has its depth already."""
    v = slide.get("stage", st.stage)
    v = {"kind": v} if isinstance(v, str) else v
    return v if isinstance(v, dict) and v.get("kind") in KINDS and not st.dark else None


def deep_of(accent: str) -> str:
    """The accent dark enough for white words (7:1), whatever the brand colour is."""
    for k in range(0, 21):
        c = mix(accent, "#000000", .12 + k * .04)
        if contrast(c, "#FFFFFF") >= 7:
            return c
    return "#1A1A1C"


def _box(x, y, w, h, fill, oval=False, line="") -> str:
    style = f"left:{x:.0f}px;top:{y:.0f}px;width:{w:.0f}px;height:{h:.0f}px;" + (f"background:{fill};" if fill else "") + (f"border:{line};box-sizing:border-box;" if line else "") + ("border-radius:50%;" if oval else "")
    return f'<div class="abs stg" data-x="box"{" data-oval=" + chr(34) + "1" + chr(34) if oval else ""} style="{style}"></div>'


def ground(kind: str, flip: bool, fr: dict, st, picture=None, W: float = 1920, H: float = 1080) -> tuple[str, str]:
    """(html drawn first, colour behind the head or "" when the head stands on paper)."""
    a, deep, paper = st.c["accent"], deep_of(st.c["accent"]), st.c["paper"]
    soft, mid = mix(a, paper, .91), mix(a, paper, .80)
    m, (_, by, _, bh) = st.margin, fr["body"]
    low = fr["foot"][1] - 14                                  # the source line and the page number stay on paper
    up = 0 if fr.get("msg") else 8                            # a ground starts below the key message, never across it
    if fr.get("msg"):
        by = max(by, fr["msg"][1] + fr["msg"][3] + 4)          # keep a gap under the message even when body_y is tight
    floor = _box(0, low, W, H - low, paper)
    if kind in ("mast", "scene"):
        y = min(by + bh * .16, by + 96)
        if kind == "scene":                                   # a picture under a deep glaze: the person's own, a found one, a made one, else a drawing
            veil = f"rgba({int(deep[1:3], 16)},{int(deep[3:5], 16)},{int(deep[5:7], 16)},.80)"
            return f'<div class="abs stg" style="left:0;top:0;width:{W:.0f}px;height:{y:.0f}px;overflow:hidden">{picture(W, y)}</div>' + _box(0, 0, W, y, veil) + _box(0, y, W, 6, a), deep
        return _box(0, 0, W, y, deep) + _box(W * .66, 0, W * .34, y, mix(deep, "#FFFFFF", .07)) + _box(0, y, W, 6, a), deep
    if kind == "side":
        w = W * .27
        return _box(0 if flip else W - w, by - up, w, low - by + up, deep), ""
    if kind == "shelf":
        y = by + bh * .58
        return _box(0, by - up * .7, W, y - by + up * .7, soft) + _box(0, y, W, low - y, deep) + _box(0, y, W, 8, a), ""
    if kind == "tray":
        return _box(W - m - 360 if flip else m - 46, by - up, 406, bh * .46, deep) + _box(m - 24, by - up * .6, W - 2 * m + 48, low - by + up * .6, mid), ""
    if kind == "arc":
        d = H * 1.12
        x = -d * .30 if flip else W - d * .70
        return _box(x - 60, by - up, d + 120, d + 120, soft, True) + _box(x, by + 20, d, d, mid, True) + _box(x + d * .24, by + 20 + d * .24, d * .52, d * .52, deep, True) + floor, ""
    if kind == "fold":
        w, edge = W * .46, m - 22
        return _box(W - w if flip else 0, by - up, w, low - by + up, mid) + _box(W - edge if flip else 0, by - up, edge, low - by + up, deep), ""
    raise ValueError(kind)


def sheet(x, y, w, h, st) -> str:
    return (f'<div class="abs stg-sheet" data-x="box" style="left:{x:.0f}px;top:{y:.0f}px;width:{w:.0f}px;height:{h:.0f}px;'
            f'background:{st.c["paper"]};border-radius:{max(st.radius, 4)}px;box-shadow:0 8px 22px rgba(20,22,30,.20)"></div>')


CSS = """
.slide .stg-head .hd-title,.slide .stg-head .hd-title *{color:#FFFFFF}
.slide .stg-head .hd-sub,.slide .stg-head .hd-sub *,.slide .stg-head .hd-label,.slide .stg-head .hd-kick,.slide .stg-head .hd-kick *{color:rgba(255,255,255,.88)}
.stg-head .hd-bar,.stg-head .hd-rail,.stg-head .hd-rule i{background:#FFFFFF}
.stg-head .hd-rule{background:rgba(255,255,255,.35)}
.slide .stg-head .msg.msg{background:rgba(255,255,255,.12);border-left:6px solid #FFFFFF;border-bottom:0;padding:0 24px 0 18px;border-radius:0}
.slide .stg-head .msg .msg-text,.slide .stg-head .msg .msg-text *,.slide .stg-head .msg .msg-label{color:#FFFFFF}
"""
