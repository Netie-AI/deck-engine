"""Two governance gates for text on any slide, measured, not guessed.

    text_overlap  two text elements whose rendered ink boxes intersect by more than OVERLAP_SHARE of the
                  smaller one (browser.py measures every text element; nested text is one element).
    text_on_art   text over a non-flat part of the slide's background picture: the pixels of the picture
                  under the text box have a spread (STD_MAX) or too many hard edges (EDGE_MAX). A box with its own
                  fill or backing is its own flat ground and is skipped.

Both are fails (critic.py). The numbers are first guesses; docs/KB-ORCHESTRATION.md says how to tune them.
The same flatness function is used by studio/kb_deck.py to refuse a template slot that sits on art, so
what the picker refuses and what the gate fails are one rule.
"""
from __future__ import annotations

import base64
import io

OVERLAP_SHARE = 0.02   # intersection over the smaller box
STD_MAX = 30.0         # luminance spread (0-255) under a text box above which the ground is not flat
EDGE_MAX = 0.06        # share of pixels with a hard step (> EDGE_STEP) to a neighbour
EDGE_STEP = 28
SAMPLE_W = 96          # the region is shrunk to about this many pixels wide before measuring
TEXT_INSET = 0.04      # a box is measured inside its own edges: the margin of a text slot is not text


LEADING = 0.2    # a line box is taller than its glyphs: this share of its height is shaved off the top and the bottom


def _lines(item: dict) -> list[list[float]]:
    rs = item.get("r") or [[item["x"], item["y"], item["w"], item["h"]]]
    return [[x, y + h * LEADING, w, h * (1 - 2 * LEADING)] for x, y, w, h in rs]


def overlaps(items: list[dict], share: float = OVERLAP_SHARE) -> list[tuple[dict, dict, float]]:
    """Pairs of text elements whose lines intersect by more than `share` of the smaller line box.
    An item is {"r": [[x, y, w, h], ...] one box per line, "t": text} or one {x, y, w, h}."""
    out = []
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            best = 0.0
            for ax, ay, aw, ah in _lines(a):
                for bx, by, bw, bh in _lines(b):
                    w = min(ax + aw, bx + bw) - max(ax, bx)
                    h = min(ay + ah, by + bh) - max(ay, by)
                    if w > 0 and h > 0:
                        best = max(best, w * h / max(1.0, min(aw * ah, bw * bh)))
            if best > share:
                out.append((a, b, round(best, 3)))
    return out


def _image(src):
    from PIL import Image
    s = str(src or "")
    if s.startswith("data:"):
        return Image.open(io.BytesIO(base64.b64decode(s.split(",", 1)[1]))).convert("L")
    return Image.open(s).convert("L")


def flatness(im, box: list[float]) -> dict:
    """im: a PIL 'L' picture; box: [x0, y0, x1, y1] as fractions of the picture. -> {std, edges, flat}."""
    W, H = im.size
    a, b, c, d = box
    pw, ph = (c - a) * TEXT_INSET, (d - b) * TEXT_INSET
    a, b, c, d = a + pw, b + ph, c - pw, d - ph
    x0, y0 = max(0, int(a * W)), max(0, int(b * H))
    x1, y1 = min(W, max(x0 + 2, int(c * W))), min(H, max(y0 + 2, int(d * H)))
    crop = im.crop((x0, y0, x1, y1))
    k = max(1, (x1 - x0) // SAMPLE_W)
    if k > 1:
        crop = crop.resize((max(2, (x1 - x0) // k), max(2, (y1 - y0) // k)))
    w, h = crop.size
    px = list(crop.getdata()) if not hasattr(crop, "get_flattened_data") else list(crop.get_flattened_data())
    n = len(px)
    mean = sum(px) / n
    std = (sum((p - mean) ** 2 for p in px) / n) ** 0.5
    hard = 0
    for y in range(h):
        row = y * w
        for x in range(w):
            p = px[row + x]
            if (x + 1 < w and abs(p - px[row + x + 1]) > EDGE_STEP) or (y + 1 < h and abs(p - px[row + w + x]) > EDGE_STEP):
                hard += 1
    edges = hard / n
    return {"std": round(std, 1), "edges": round(edges, 3), "flat": std <= STD_MAX and edges <= EDGE_MAX}


def cover_box(box: list[float], size: tuple[int, int], frame: tuple[float, float] = (1920, 1080)) -> list[float]:
    """A box in fractions of the slide -> fractions of a picture drawn 'cover' on that slide."""
    iw, ih = size
    fw, fh = frame
    s = max(fw / iw, fh / ih)
    ox, oy = (iw * s - fw) / 2, (ih * s - fh) / 2
    a, b, c, d = box
    return [min(1, max(0, (a * fw + ox) / (iw * s))), min(1, max(0, (b * fh + oy) / (ih * s))),
            min(1, max(0, (c * fw + ox) / (iw * s))), min(1, max(0, (d * fh + oy) / (ih * s)))]


def on_art(slide: dict, frame: tuple[float, float] = (1920, 1080)) -> list[dict]:
    """The text boxes of a canvas slide (its own boxes, as placed) that sit over a non-flat part of the
    background picture. Only a canvas slide, a template's blank as its background, has one."""
    bg = slide.get("image") if slide.get("layout") == "canvas" else None
    if not bg or not bg.get("src"):
        return []
    try:
        im = _image(bg["src"])
    except Exception:
        return []
    bad = []
    for k, b in enumerate(slide.get("boxes") or []):
        if not isinstance(b, dict) or b.get("backing") or b.get("fill") or b.get("block") or b.get("chart") or b.get("image") or b.get("table"):
            continue          # its own card, or not text
        t = str(b.get("text") or "").strip()
        if not t and b.get("paras"):
            t = " ".join(str(p.get("t", "")) for p in b["paras"] if isinstance(p, dict)).strip()
        if not t:
            continue
        x, y, w, h = (float(b.get(q, 0)) for q in ("x", "y", "w", "h"))
        f = flatness(im, cover_box([x, y, x + w, y + h], im.size, frame))
        if not f["flat"]:
            bad.append(dict(f, t=t[:24], box=k))
    return bad
