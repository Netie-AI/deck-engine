"""A slide rebuilt where it stood: every element of the original as a canvas box at its own place.

kb_editable (layout canvas, the default) and from_image use it. A PPTX slide read by learn.read_pptx becomes
one canvas slide (layouts.F_canvas): text boxes keep their box, size (px on the 1920 slide), colour, weight
and alignment; charts stay native with every series and point (learn.exact_chart_block); tables stay native
with every cell as written; large pictures come back as picture boxes at their place.

Background, best first:
1. the page's text-free art (kb_extract's pNNN.blank.jpg, or the hub's <stem>.tpl/pNNN.blank.jpg), with the
   areas of charts, tables and the pictures put back as boxes painted over in the colour around them, so
   nothing is doubled. Grouped shapes and connectors stay in this art; their words are text boxes.
2. no art: the slide's own background colour as a plain picture, every picture as a box, and grouped shapes
   and connectors as one picture each, cut from the page picture (their words are in that picture, so they
   are not repeated as text boxes).

Where a size, colour or alignment is not written in the slide (inherited from its layout), it is read from
the page picture: the page minus its blank is exactly the words.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from PIL import Image

from . import learn

W, H = learn.W, learn.HGT
DIFF = 90                 # page minus blank above this (sum of RGB) is a word
INK = 80                  # a pixel this far from the colour around it is ink


def frac(box, ph: float = H) -> list[float]:
    """A box in px (1920 wide, ph tall) as fractions of the page."""
    x, y, w, h = box
    cl = lambda v: round(min(1.05, max(-0.05, v)), 4)  # noqa: E731
    return [cl(x / W), cl(y / ph), round(min(1.05, max(0.002, w / W)), 4), round(min(1.05, max(0.002, h / ph)), 4)]


def _hex(c) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(int(round(v)) for v in c[:3]))


def pad169(im: Image.Image) -> Image.Image:
    """A page of another shape (4:3, A4, a custom size) letterboxed into 16:9 with its own edge colour, the way
    read_pptx places its boxes: one scale, centred, never stretched."""
    return fit_aspect(im, 9 / 16)


def fit_aspect(im: Image.Image, aspect: float) -> Image.Image:
    """im padded (centred, its own edge colour) to height/width = aspect; unchanged when it already has it."""
    im = im.convert("RGB")
    w, h = im.size
    if abs(h / w - aspect) < 0.006:
        return im
    a = np.asarray(im)
    edge = tuple(int(v) for v in np.median(np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]]), 0))
    nw, nh = (round(h / aspect), h) if h / w > aspect else (w, round(w * aspect))
    out = Image.new("RGB", (nw, nh), edge)
    out.paste(im, ((nw - w) // 2, (nh - h) // 2))
    return out


class Pictures:
    """The page picture and its blank at the same size; boxes are fractions of the slide."""

    def __init__(self, page: Path | None, blank: Path | None, aspect: float = 9 / 16):
        pg = fit_aspect(Image.open(page), aspect) if page and Path(page).is_file() else None
        self.page = np.asarray(pg, dtype=np.int16) if pg is not None else None
        self.blank = None
        if blank and Path(blank).is_file():
            im = fit_aspect(Image.open(blank), aspect)
            if self.page is not None and im.size != (self.page.shape[1], self.page.shape[0]):
                im = im.resize((self.page.shape[1], self.page.shape[0]), Image.LANCZOS)
            self.blank = np.asarray(im, dtype=np.int16)
        self.words = (np.abs(self.page - self.blank).sum(-1) > DIFF) if self.page is not None and self.blank is not None else None

    def px(self, f, arr):
        h, w = arr.shape[:2]
        x0, y0 = max(0, int(f[0] * w)), max(0, int(f[1] * h))
        x1, y1 = min(w, int(round((f[0] + f[2]) * w))), min(h, int(round((f[1] + f[3]) * h)))
        return x0, y0, x1, y1

    def ring(self, f, arr, pad: int = 5) -> np.ndarray:
        """The colour just around a box (median of a ring pad px wide)."""
        h, w = arr.shape[:2]
        x0, y0, x1, y1 = self.px(f, arr)
        a0, b0, a1, b1 = max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad)
        m = np.zeros((h, w), bool)
        m[b0:b1, a0:a1] = True
        m[y0:y1, x0:x1] = False
        px = arr[m]
        return np.median(px, 0) if len(px) else np.array([255, 255, 255])

    def bg(self) -> str:
        if self.page is None:
            return "#FFFFFF"
        p = self.page
        edge = np.concatenate([p[0], p[-1], p[:, 0], p[:, -1]])
        return _hex(np.median(edge, 0))

    def text_mask(self, f) -> np.ndarray | None:
        if self.page is None:
            return None
        x0, y0, x1, y1 = self.px(f, self.page)
        if x1 <= x0 or y1 <= y0:
            return None
        if self.words is not None and self.lifted(f):
            return self.words[y0:y1, x0:x1]
        ring = self.ring(f, self.page)
        return np.abs(self.page[y0:y1, x0:x1] - ring).sum(-1) > INK

    def lifted(self, f) -> bool:
        """True when the blank has this box's words lifted off. A placeholder whose place the layout gives
        keeps its words in kb_extract's blank: those words must be painted out of the background."""
        if self.words is None:
            return False
        x0, y0, x1, y1 = self.px(f, self.page)
        if x1 <= x0 or y1 <= y0:
            return True
        ink = (np.abs(self.page[y0:y1, x0:x1] - self.ring(f, self.page)).sum(-1) > INK).sum()
        return ink < 12 or self.words[y0:y1, x0:x1].sum() >= 0.3 * ink

    def text_style(self, f, lines: int) -> dict:
        """Alignment, colour and size of the words in a box, read off the page, line by line."""
        m = self.text_mask(f)
        if m is None or m.sum() < 12:
            return {}
        bh, bw = m.shape
        rows = m.any(1)
        bands, start = [], None
        for y, v in enumerate(list(rows) + [False]):
            if v and start is None:
                start = y
            elif not v and start is not None:
                if y - start >= 2:
                    bands.append((start, y))
                start = None
        if not bands:
            return {}
        gaps = []
        for y0, y1 in bands:
            xs = np.nonzero(m[y0:y1].any(0))[0]
            gaps.append((xs.min(), bw - 1 - xs.max()))
        out = {}
        centred = all(abs(lg - rg) <= 0.06 * bw for lg, rg in gaps)
        ragged = max(lg for lg, _ in gaps) - min(lg for lg, _ in gaps) > 0.04 * bw
        if centred and (ragged or min(min(g) for g in gaps) > 0.04 * bw):
            out["align"] = "center"
        elif all(rg < 0.04 * bw for _, rg in gaps) and min(lg for lg, _ in gaps) > 0.06 * bw:
            out["align"] = "right"
        else:
            out["align"] = "left"
        tg, btm = bands[0][0], bh - bands[-1][1]
        out["valign"] = "middle" if abs(tg - btm) <= 0.15 * bh else ("top" if tg < btm else "bottom")
        x0, y0, x1, y1 = self.px(f, self.page)
        out["color"] = _hex(np.median(self.page[y0:y1, x0:x1][m], 0))
        scale = W / self.page.shape[1]
        if len(bands) >= 2:          # line pitch: about 1.2 times the type size
            pitch = (bands[-1][0] - bands[0][0]) / (len(bands) - 1)
            out["size"] = round(pitch * scale / 1.2, 1)
        else:                         # one line: ascender to descender is about 0.8 of the type size
            out["size"] = round((bands[0][1] - bands[0][0]) * scale / 0.8, 1)
        return out

    def cell_fill(self, f) -> str | None:
        """The fill of a table cell as the page shows it: the blank (no words) at the cell's middle."""
        src = self.blank if self.blank is not None else self.page
        if src is None:
            return None
        x0, y0, x1, y1 = self.px(f, src)
        mx, my = max(1, (x1 - x0) // 6), max(1, (y1 - y0) // 6)
        part = src[y0 + my:y1 - my, x0 + mx:x1 - mx]
        if part.size == 0:
            return None
        return _hex(np.median(part.reshape(-1, 3), 0))

    def cell_text(self, f, fill: str | None) -> str | None:
        """The colour of a cell's words: the page where it differs from the blank, else from the cell's fill."""
        if self.page is None:
            return None
        x0, y0, x1, y1 = self.px(f, self.page)
        part = self.page[y0:y1, x0:x1]
        if part.size == 0:
            return None
        m = self.words[y0:y1, x0:x1] if self.words is not None else None
        if m is None or m.sum() < 5:
            ref = np.array([int(fill[i:i + 2], 16) for i in (1, 3, 5)]) if fill else np.median(part.reshape(-1, 3), 0)
            m = np.abs(part - ref).sum(-1) > INK
        if m.sum() < 5:
            return None
        px = part[m]
        far = np.abs(px - px.mean(0)).sum(-1)       # the solid core of the strokes, not their soft edges
        ref = np.array([int(fill[i:i + 2], 16) for i in (1, 3, 5)]) if fill else None
        if ref is not None:
            d = np.abs(px - ref).sum(-1)
            px = px[d >= np.percentile(d, 60)]
        return _hex(np.median(px, 0)) if len(px) else _hex(np.median(part[m], 0)) if far.size else None

    def clean(self, areas: list[list[float]], dest: Path, glyphs: list[list[float]] | None = None) -> Path | None:
        """The blank with every area painted in the colour around it (charts, tables, pictures put back as boxes).
        glyphs: leftover words only (white text on a coloured bar: keep the bar, paint the strokes)."""
        if self.blank is None:
            return None
        a = self.blank.copy()
        for f in areas:
            x0, y0, x1, y1 = self.px(f, a)
            pad = 6
            a[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad] = self.ring(f, self.blank, pad + 4)
        for f in glyphs or []:
            x0, y0, x1, y1 = self.px(f, a)
            if x1 <= x0 or y1 <= y0:
                continue
            region = a[y0:y1, x0:x1]
            fill = np.median(region.reshape(-1, 3), 0) if region.size else self.ring(f, self.blank)
            ink = np.abs(region - fill).sum(-1) > INK
            region[ink] = fill
        dest.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(a.clip(0, 255).astype(np.uint8)).save(dest, quality=90)
        return dest

    def crop(self, f, dest: Path, pad: int = 3) -> Path | None:
        if self.page is None:
            return None
        x0, y0, x1, y1 = self.px(f, self.page)
        if x1 - x0 < 4 or y1 - y0 < 4:
            return None
        dest.parent.mkdir(parents=True, exist_ok=True)
        h, w = self.page.shape[:2]
        Image.fromarray(self.page[max(0, y0 - pad):min(h, y1 + pad), max(0, x0 - pad):min(w, x1 + pad)].astype(np.uint8)).save(dest)
        return dest


def _union(boxes):
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    return [x0, y0, max(b[0] + b[2] for b in boxes) - x0, max(b[1] + b[3] for b in boxes) - y0]


SHAPES = {"rect": "rect", "roundRect": "round", "ellipse": "ellipse"}
FIT_MIN = 0.9          # a box from an original may shrink 10% before it counts as overflowing


def slide(sl: dict, page: Path | None, blank: Path | None, out: Path, base: Path, picture=None,
          theme: dict | None = None, fonts: dict | None = None, page_h: float = H) -> tuple[dict, list[str]]:
    """One canvas slide from one slide of learn.read_pptx. out: folder for the background and crops (inside base);
    picture(element) gives a picture's src (relative to base) or None; theme: the deck's theme colours (chart
    series keep their colours); fonts: its theme fonts. Returns (slide, notes)."""
    pics = Pictures(page, blank, page_h / W)
    body_font = (fonts or {}).get("minor_latin")
    fr = lambda b: frac(b, page_h)  # noqa: E731
    art = pics.blank is not None
    notes = ["background: the page's text-free art" if art else "background: the slide colour (no text-free art)"]
    els = list(sl.get("inherited") or []) + list(sl["elements"])    # the layout's and master's first: they sit below
    groups: dict = {}
    for e in els:
        if e.get("gid") is not None:
            e["gid"] = (e.get("from") or "slide", e["gid"])
            groups.setdefault(e["gid"], []).append(e)
    cut_groups = set()
    if not art:      # no art behind the words: a group or a connector comes from the page picture as one piece
        cut_groups = {g for g, es in groups.items() if not any(e["kind"] in ("chart", "table") for e in es)}
    boxes, paint, glyphs, k = [], [], [], 0
    title = sl.get("title") or ""
    done_groups = set()
    outside = 0
    overlays = [e for e in els if e.get("overlay")]
    for e in els:
        bx = e["box"]
        if bx[0] >= W or bx[1] >= page_h or bx[0] + bx[2] <= 0 or bx[1] + bx[3] <= 0:
            outside += 1          # wholly off the page (frac would clamp it back onto the edge)
            continue
        f = fr(e["box"])
        kind = e["kind"]
        g = e.get("gid")
        if g in cut_groups:
            if g in done_groups:
                continue
            done_groups.add(g)
            gb = fr(_union([x["box"] for x in groups[g]]))
            k += 1
            c = pics.crop(gb, out / f"group-{k}.png")
            if c:
                boxes.append(_xywh(gb) | {"image": {"src": c.relative_to(base).as_posix(), "licence": "own", "fit": "cover"},
                                          "role": "group"})
            else:
                notes.append("a group of shapes is not kept (no page picture)")
            continue
        if kind == "line":
            if not art:
                k += 1
                c = pics.crop(f, out / f"line-{k}.png")
                if c:
                    boxes.append(_xywh(f) | {"image": {"src": c.relative_to(base).as_posix(), "licence": "own", "fit": "cover"},
                                             "role": "line"})
            continue
        if kind in ("shape", "text") and e.get("fill") and e.get("geom") in SHAPES and g not in cut_groups:
            sp = {"kind": SHAPES[e["geom"]], "fill": e["fill"]}       # a filled box: a native shape, not art
            if e.get("line"):
                sp.update(line=e["line"], line_w=e.get("line_px", 1))
            if sp["kind"] == "round":
                sp["radius"] = round(min(0.5, max(0.0, e.get("radius", 0.16667))), 4)
            boxes.append(_xywh(f) | {"shape": sp, "role": "shape"})
            paint.append(f)
            if kind == "shape":
                continue
        elif kind == "shape":
            continue          # in the art, or (no art) not kept
        if kind == "chart":
            b = learn.exact_chart_block(e["chart"], theme) or learn.chart_block(e["chart"])
            if not b:
                notes.append("an empty chart: not carried over")
                continue
            b = {key: v for key, v in b.items() if key != "type"}
            b["panel"] = "none" if b.get("title") else False
            look = dict(e["chart"].get("look") or {})
            if look:
                if body_font and not look.get("font"):
                    look["font"] = body_font
                b["look"] = look
                b["panel"] = False
            boxes.append(_xywh(f) | {"chart": b})
            paint.append(f)
            continue
        if kind == "table":
            if e.get("grid"):
                boxes.append(_xywh(f) | {"table": _table(e["grid"], f, pics, body_font)})
                paint.append(f)
                continue
            b = learn.table_block(e["rows"], learn.EXACT)
            if not b:
                continue
            b["panel"] = False
            boxes.append(_xywh(f) | {"block": b})
            paint.append(f)
            continue
        if kind == "picture":      # every picture, small icons too, at its place
            if _washed(bx, overlays):
                if art:
                    continue          # photo + wash stay in the background art
                k += 1
                c = pics.crop(f, out / f"picture-{k}.png") if pics.page is not None else None
                if c:
                    boxes.append(_xywh(f) | {"image": {"src": c.relative_to(base).as_posix(),
                                                      "licence": "own", "fit": "fill"}, "role": "picture"})
                continue              # never the raw blob: that drops the wash and the page goes dark
            if e.get("fill_rect"):    # the picture sits inset in its frame
                l_, t_, r_, b_ = e["fill_rect"]
                f = [f[0] + f[2] * l_, f[1] + f[3] * t_, f[2] * (1 - l_ - r_), f[3] * (1 - t_ - b_)]
            src = None
            if e.get("crop") and e.get("blob"):
                src = _save_blob(e, out, base, crop=e["crop"])
            elif picture and e.get("blob"):
                src = picture(e)
            if src is None and e.get("blob"):
                src = _save_blob(e, out, base)
            if src is None and not art:
                k += 1
                c = pics.crop(f, out / f"picture-{k}.png")
                src = c.relative_to(base).as_posix() if c else None
            if src is None:
                continue      # EMF or missing: stays in the art
            boxes.append(_xywh(f) | {"image": {"src": src, "licence": "own", "fit": "fill"}, "role": "picture"})
            paint.append(f)
            continue
        if kind == "text":
            tb = _xywh(f) | _text(e, f, pics, title, body_font)
            if e.get("rotate"):
                tb["rotate"] = e["rotate"]
            if e.get("vert"):
                tb["vert"] = e["vert"]
            under = e.get("fill") if e.get("geom") in SHAPES else None
            seen_fill = pics.cell_fill(f)
            ground = under or seen_fill
            if tb.get("color") and ground and contrast(tb["color"], ground) < 3:
                seen_col = pics.cell_text(f, seen_fill or ground)
                notes.append(f"low contrast: text {tb['color']} on {ground} ({contrast(tb['color'], ground):.1f}:1)"
                             + (f"; page colours used ({seen_col} on {seen_fill})" if seen_col else ""))
                if seen_col and (seen_fill or under):
                    tb["color"] = seen_col
                    if seen_fill:
                        for bx in reversed(boxes):
                            if bx.get("shape") and _xywh(f) == {k: bx[k] for k in "xywh"}:
                                bx["shape"]["fill"] = seen_fill
                                break
            boxes.append(tb)
            if art and not pics.lifted(f):
                glyphs.append(f)
    bgf = None
    if art:
        bgf = pics.clean(paint, out / "background.jpg", glyphs=glyphs)
    elif pics.bg().upper() not in ("#FFFFFF", "#FEFEFE", "#FDFDFD"):
        out.mkdir(parents=True, exist_ok=True)
        bgf = out / "background.png"
        Image.new("RGB", (160, 90), pics.bg()).save(bgf)
    inside = [b for b in boxes if b["x"] < 1 and b["y"] < 1 and b["x"] + b["w"] > 0 and b["y"] + b["h"] > 0]
    outside += len(boxes) - len(inside)
    if outside:
        notes.append(f"{outside} box(es) wholly outside the page left out")
    boxes = inside
    spec = {"layout": "canvas", "title": title or "(untitled)", "boxes": boxes, "original": True}
    if bgf:
        spec["image"] = {"src": bgf.relative_to(base).as_posix(), "licence": "own"}
    lost = sum(1 for e in els if e["kind"] == "shape" and e.get("geom") not in SHAPES)
    if lost and not art:
        notes.append(f"{lost} filled shape(s) not kept (no text-free art to carry them)")
    return spec, notes


def _save_blob(e: dict, out: Path, base: Path, crop=None) -> str | None:
    """A picture that is not in the bundle's _assets (on the layout or master, or a picture fill), or one PowerPoint
    crops (srcRect l, t, r, b: shares cut off, negative ones pad), saved beside the page; formats a browser cannot
    show (EMF, WMF) give None."""
    import hashlib
    import io
    try:
        im = Image.open(io.BytesIO(e["blob"]))
        im.load()
    except Exception:  # noqa: BLE001
        return None
    out.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(e["blob"]).hexdigest()[:16]
    if crop:
        l_, t_, r_, b_ = crop
        w, h = im.size
        box = (round(l_ * w), round(t_ * h), round(w - r_ * w), round(h - b_ * h))
        if box[2] - box[0] < 2 or box[3] - box[1] < 2:
            return None
        im = im.convert("RGBA").crop(box)          # PIL pads outside the picture with transparent pixels
        f = out / f"pic-{name}-{'-'.join(str(round(v * 1000)) for v in crop)}.png"
        if not f.exists():
            im.save(f)
        return f.relative_to(base).as_posix()
    ext = str(e.get("ext") or "").lower().lstrip(".")
    if ext in ("png", "jpg", "jpeg", "gif", "webp"):
        f = out / f"pic-{name}.{ext}"
        if not f.exists():
            f.write_bytes(e["blob"])
    else:
        f = out / f"pic-{name}.png"
        if not f.exists():
            im.convert("RGBA").save(f)
    return f.relative_to(base).as_posix()


def contrast(a: str, b: str) -> float:
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


AUTONUM = {"arabicPeriod": "{n}.", "arabicParenR": "{n})", "arabicParenBoth": "({n})", "arabicPlain": "{n}",
           "alphaLcPeriod": "{a}.", "alphaUcPeriod": "{A}.", "alphaLcParenR": "{a})", "alphaUcParenR": "{A})",
           "romanLcPeriod": "{r}.", "romanUcPeriod": "{R}."}


def _roman(n: int) -> str:
    out = ""
    for v, s in ((10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= v:
            out, n = out + s, n - v
    return out


def _paras(paras: list[dict], size_px: float = 24.0, force: bool = False) -> list[dict] | None:
    """Paragraphs with their bullets, levels and spacing (space before and after in px, line spacing as a multiple of
    single or in px); a soft line break stays inside its paragraph. None when no paragraph has a bullet, spacing,
    or (when force) its own size, colour, alignment or runs."""
    if not force and not any(p.get("bullet") or p.get("spacing") for p in paras):
        return None
    out, count = [], {}
    for p in paras:
        if p.get("cont") and out:
            out[-1]["t"] += "\n" + p["text"]
            continue
        b = p.get("bullet") or {}
        d = {"t": p["text"], "level": int(b.get("level", p.get("level") or 0))}
        sp = p.get("spacing") or {}
        px = p.get("px") or size_px
        for key in ("before", "after"):
            v = sp.get(f"{key}_px", (sp[f"{key}_pct"] * px) if f"{key}_pct" in sp else None)
            if v:
                d[f"space_{key}"] = round(min(400.0, float(v)), 2)
        if sp.get("line"):
            d["line"] = round(min(5.0, max(0.5, float(sp["line"]))), 3)
        elif sp.get("line_px"):
            d["line_px"] = round(min(600.0, max(4.0, float(sp["line_px"]))), 2)
        if b.get("color"):
            d["bullet_color"] = b["color"]
        if b.get("size"):
            d["bullet_size"] = round(float(b["size"]), 3)
        if b.get("char"):
            d["bullet"] = b["char"]
        elif b.get("num"):
            lv = d["level"]
            count = {k: v for k, v in count.items() if k <= lv}
            n = count[lv] = count.get(lv, b.get("start", 1) - 1) + 1
            d["num"] = b["num"]
            d["bullet"] = AUTONUM.get(b["num"], "{n}.").format(n=n, a=chr(96 + min(n, 26)), A=chr(64 + min(n, 26)),
                                                               r=_roman(n), R=_roman(n).upper())
        if p.get("px") and abs(float(p["px"]) - size_px) > 0.5:
            d["size"] = round(float(p["px"]), 1)
        if p.get("color"):
            d["color"] = p["color"]
        if p.get("align"):
            d["align"] = p["align"]
        if p.get("runs"):
            d["runs"] = [{"t": r["t"], **{k: r[k] for k in ("px", "color", "bold") if r.get(k) is not None}} for r in p["runs"]]
        out.append(d)
    return out


def _dividers(rows: list, heights: list, f, pics: "Pictures", page_h: float = H) -> None:
    """Row lines a table style draws when the style is not in the deck (an unknown built-in): read off the blank at
    each row boundary, as a bottom border of the row above and a top border of the row below."""
    src = pics.blank if pics.blank is not None else pics.page
    if src is None:
        return
    hgt, wid = src.shape[:2]
    tot = sum(heights) or 1.0
    x0, x1 = int((f[0] + f[2] * 0.1) * wid), int((f[0] + f[2] * 0.9) * wid)
    acc = 0.0
    for i in range(len(rows) - 1):
        acc += heights[i]
        yb = int((f[1] + f[3] * acc / tot) * hgt)
        strip = [np.median(src[y, x0:x1], 0) for y in range(max(0, yb - 4), min(hgt, yb + 5))]
        above = np.median(src[max(0, yb - 9), x0:x1], 0)
        below = np.median(src[min(hgt - 1, yb + 9), x0:x1], 0)
        line = [c for c in strip if np.abs(c - above).sum() > 40 and np.abs(c - below).sum() > 40]
        if not line:
            continue
        col, w = _hex(np.median(line, 0)), round(len(line) * page_h / hgt, 2)
        for c in rows[i]["cells"]:
            c.setdefault("borders", {})["b"] = [w, col]
        for c in rows[i + 1]["cells"]:
            c.setdefault("borders", {})["t"] = [w, col]


def _xywh(f) -> dict:
    return {"x": f[0], "y": f[1], "w": f[2], "h": f[3]}


def _text(e: dict, f, pics: Pictures, title: str, body_font: str | None = None) -> dict:
    paras = e["paras"]
    seen = pics.text_style(f, len(paras))
    pxs = [p["px"] for p in paras if p.get("px")]
    size = max(pxs) if pxs else seen.get("size") or max(12.0, min(96.0, e["box"][3] / max(1, len(paras)) * 0.6))
    wrap = False if e.get("wrap") is False else True
    box = {"text": "\n".join(p["text"] for p in paras), "size": round(min(400.0, max(8.0, size)), 1), "wrap": wrap,
           "align": paras[0].get("align") or seen.get("align") or "left",
           "valign": e.get("anchor") or seen.get("valign") or "top"}
    if all(p.get("bold") for p in paras):
        box["bold"] = True
    colour = next((p["color"] for p in paras if p.get("color")), None) or seen.get("color")
    if colour:
        box["color"] = colour
    mixed = (len({p.get("px") for p in paras if p.get("px")}) > 1
             or len({p.get("color") for p in paras if p.get("color")}) > 1
             or len({p.get("align") for p in paras if p.get("align")}) > 1
             or any(p.get("runs") for p in paras))
    bp = _paras(paras, box["size"], force=mixed)
    if bp:
        box["paras"] = bp
    if e.get("fill") and e.get("geom") not in SHAPES:
        box["backing"] = e["fill"]
    font = next((p["font"] for p in paras if p.get("font")), None) or body_font
    if font:
        box["font"] = font
    box["fit_min"] = FIT_MIN
    box["role"] = "title" if title and learn._plain(e["text"]) == learn._plain(title) else "text"
    return box


def _table(grid: dict, f, pics: Pictures, body_font: str | None) -> dict:
    """A styled table box: each cell's own fill, text colour, size, weight, font and borders. What the table
    style gives (not written in the cell) is read off the page: the fill from the blank, the text colour from
    the words; the header row is bold when the style has one."""
    cols, heights = grid["cols"], list(grid["heights"])
    if heights and all(h <= 0 for h in heights):
        heights = [1.0] * len(heights)
    elif any(h <= 0 for h in heights):
        avg = sum(h for h in heights if h > 0) / max(1, sum(1 for h in heights if h > 0))
        heights = [h if h > 0 else avg for h in heights]
    cw, ch = sum(cols) or 1.0, sum(heights) or 1.0
    rows, y = [], 0.0
    for i, (cells, rh) in enumerate(zip(grid["cells"], heights)):
        x = 0.0
        out = []
        for j, c in enumerate(cells):
            w = cols[j] if j < len(cols) else 0
            sp = c.get("span") or [1, 1]
            cf = [f[0] + f[2] * x / cw, f[1] + f[3] * y / ch,
                  f[2] * sum(cols[j:j + sp[1]]) / cw, f[3] * sum(heights[i:i + sp[0]]) / ch]
            d = {k: v for k, v in c.items() if k in ("t", "fill", "color", "size", "bold", "font", "align", "span", "borders", "spanned")}
            if "fill" not in d:
                seen = pics.cell_fill(cf)
                if seen:
                    d["fill"] = seen
            if "color" not in d and d.get("t"):
                seen = pics.cell_text(cf, d.get("fill"))
                if seen:
                    d["color"] = seen
            if "bold" not in d and i == 0 and grid.get("first_row") and grid.get("style_id") and not grid.get("style_known"):
                d["bold"] = True
            d.setdefault("size", round(18 * grid.get("pt_px", 2.0), 1))   # PowerPoint's table text: 18 pt
            if body_font:
                d.setdefault("font", body_font)
            out.append(d)
            x += w
        rows.append({"h": round(rh / ch, 4), "cells": out})
        y += rh
    if not grid.get("style_known") and not any(c.get("borders") for r in rows for c in r["cells"]):
        _dividers(rows, heights, f, pics)
    return {"cols": [round(c / cw, 4) for c in cols], "rows": rows}


# ------------------------------------------------------------------ positions: picture against render
def _ink(arr: np.ndarray) -> np.ndarray:
    edge = np.concatenate([arr[0], arr[-1], arr[:, 0], arr[:, -1]])
    return np.abs(arr - np.median(edge, 0)).sum(-1) > INK


def _norm(img, aspect: float = 9 / 16) -> np.ndarray:
    im = img if isinstance(img, Image.Image) else Image.open(img)
    return np.asarray(fit_aspect(im, aspect).resize((480, round(480 * aspect))), dtype=np.int16)


def positions(img, render, boxes: list[dict], tol: float = 0.015) -> dict:
    """Where each box's content is in the picture and in the render: the ink inside a window round the box, both
    at the render's shape (the page's own). Returns {score (mean overlap, 0-100), moves: [sentences for the model]}."""
    rim = render if isinstance(render, Image.Image) else Image.open(render)
    aspect = rim.size[1] / rim.size[0]
    a, b = _ink(_norm(img, aspect)), _ink(_norm(rim, aspect))
    h, w = a.shape
    per, moves = [], []
    for i, bx in enumerate(boxes):
        if not isinstance(bx, dict) or not all(isinstance(bx.get(k), (int, float)) for k in ("x", "y", "w", "h")):
            continue
        mx, my = min(0.3 * bx["w"], 0.05), min(0.3 * bx["h"], 0.05)
        x0, y0 = max(0, int((bx["x"] - mx) * w)), max(0, int((bx["y"] - my) * h))
        x1, y1 = min(w, int((bx["x"] + bx["w"] + mx) * w) + 1), min(h, int((bx["y"] + bx["h"] + my) * h) + 1)
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        ra, rb = _bbox(a[y0:y1, x0:x1], x0, y0, w, h), _bbox(b[y0:y1, x0:x1], x0, y0, w, h)
        what = _label(bx)
        if ra is None and rb is None:
            continue
        if rb is None:
            per.append(0.0)
            moves.append(f"boxes[{i}] {what}: draws nothing where the picture has content at {_fmt(ra)}")
            continue
        if ra is None:
            per.append(0.0)
            moves.append(f"boxes[{i}] {what}: the picture is empty there; it belongs elsewhere")
            continue
        per.append(_iou(ra, rb))
        if max(abs(p - q) for p, q in zip(ra, rb)) > tol:
            moves.append(f"boxes[{i}] {what}: content in the picture spans {_fmt(ra)}, yours spans {_fmt(rb)}: move or resize the box")
    return {"score": round(float(100 * sum(per) / len(per)), 1) if per else None, "moves": moves[:12]}


def _bbox(m, x0, y0, w, h):
    ys, xs = np.nonzero(m)
    if len(xs) < 3:
        return None
    return [(x0 + xs.min()) / w, (y0 + ys.min()) / h, (x0 + xs.max() + 1) / w, (y0 + ys.max() + 1) / h]


def _iou(p, q) -> float:
    iw = max(0.0, min(p[2], q[2]) - max(p[0], q[0]))
    ih = max(0.0, min(p[3], q[3]) - max(p[1], q[1]))
    u = (p[2] - p[0]) * (p[3] - p[1]) + (q[2] - q[0]) * (q[3] - q[1]) - iw * ih
    return float(iw * ih / u) if u > 0 else 0.0


def _fmt(r) -> str:
    return f"x {r[0]:.3f} to {r[2]:.3f}, y {r[1]:.3f} to {r[3]:.3f}"


def _label(bx: dict) -> str:
    if bx.get("chart"):
        return "chart"
    if bx.get("block"):
        return str(bx["block"].get("type", "block"))
    if bx.get("image"):
        return "picture"
    t = str(bx.get("text", "")).replace("\n", " ")
    return f'text "{t[:24]}"'


# ------------------------------------------------------------------ rebuild gate: a failing page is rejected, never done
GATE_RULES = ("overflow", "shrunk", "contrast", "off_slide")
PIXEL_FAIL = 0.55          # share of pixels that differ: a shifted or wrong page, not a sketch vs a chart
OVERFLOW_SKIP = 32         # a few pixels of wrap is not a failed rebuild
CONTRAST_UNKNOWN = 1.15    # critic 1.00: transparent slide treated as black, same as the ink


def pixel_mismatch(page, render) -> float:
    """Share of pixels whose RGB differs by more than INK, both fitted to the render's shape."""
    rim = render if isinstance(render, Image.Image) else Image.open(render)
    aspect = rim.size[1] / rim.size[0]
    a, b = _norm(page, aspect), _norm(rim, aspect)
    return float((np.abs(a - b).sum(-1) > INK).mean())


def _washed(box, overlays: list) -> bool:
    """True when a see-through shape covers this picture (leave both in the art, or crop the page as shown)."""
    area = box[2] * box[3]
    if area <= 0:
        return False
    for o in overlays:
        b = o.get("box") or []
        if len(b) != 4:
            continue
        ix = max(0.0, min(box[0] + box[2], b[0] + b[2]) - max(box[0], b[0]))
        iy = max(0.0, min(box[1] + box[3], b[1] + b[3]) - max(box[1], b[1]))
        if ix * iy / area > 0.25:
            return True
    return False


def _box_iou(a: dict, b: dict) -> float:
    ax, ay, aw, ah = a["x"], a["y"], a["w"], a["h"]
    bx, by, bw, bh = b["x"], b["y"], b["w"], b["h"]
    return _iou([ax, ay, ax + aw, ay + ah], [bx, by, bx + bw, by + bh])


def leftover_text(pics: Pictures, boxes: list[dict], cleaned: Path | None) -> bool:
    """True when the cleaned background still holds glyph ink inside a text box (unlifted placeholder)."""
    if pics.page is None:
        return False
    src = np.asarray(fit_aspect(Image.open(cleaned), pics.page.shape[0] / pics.page.shape[1]), dtype=np.int16) \
        if cleaned and Path(cleaned).is_file() else pics.blank
    if src is None:
        return False
    for bx in boxes:
        if not bx.get("text") or not all(isinstance(bx.get(k), (int, float)) for k in "xywh"):
            continue
        f = [bx["x"], bx["y"], bx["w"], bx["h"]]
        x0, y0, x1, y1 = pics.px(f, src)
        if x1 <= x0 or y1 <= y0:
            continue
        part = src[y0:y1, x0:x1]
        fill = np.median(part.reshape(-1, 3), 0) if part.size else np.array([255, 255, 255])
        if (np.abs(part - fill).sum(-1) > INK).mean() > 0.12:
            return True
    return False


def gate(page, render, boxes: list[dict], report: dict | None = None, blank=None,
         cleaned: Path | None = None) -> list[str]:
    """Why a rebuild must not be marked done. Empty: the page passed."""
    reasons = []
    boxes = [b for b in (boxes or []) if isinstance(b, dict)]
    have_page = page is not None and Path(page).is_file()
    stub = have_page and _stub_picture(page)
    if not stub:
        for s in (report or {}).get("slides") or []:
            for iss in s.get("issues") or []:
                if iss.get("severity") != "fail" or iss.get("rule") not in GATE_RULES:
                    continue
                if iss["rule"] == "overflow" and _issue_px(iss.get("msg")) <= OVERFLOW_SKIP:
                    continue
                if iss["rule"] == "shrunk" and _issue_fit(iss.get("msg")) >= 0.85:
                    continue          # canvas originals stop at 0.9; leftover of a few px is not a failed rebuild
                if iss["rule"] == "contrast" and _issue_ratio(iss.get("msg")) < CONTRAST_UNKNOWN:
                    continue
                reasons.append(f"{iss['rule']}: {str(iss.get('msg') or '')[:160]}")
    texts = [b for b in boxes if b.get("text")]
    for i, a in enumerate(texts):
        if not all(isinstance(a.get(k), (int, float)) for k in "xywh"):
            continue
        for b in texts[i + 1:]:
            if all(isinstance(b.get(k), (int, float)) for k in "xywh") and _box_iou(a, b) > 0.35:
                reasons.append("overlapping text")
                break
        else:
            continue
        break
    for b in boxes:
        t = b.get("table")
        if not isinstance(t, dict):
            continue
        rows = t.get("rows") or []
        if any(isinstance(r, dict) and float(r.get("h") or 0) <= 0 for r in rows):
            reasons.append("table row height 0")
            break
        cells = [c.get("t", "") for r in rows if isinstance(r, dict) for c in (r.get("cells") or [])]
        if cells and not any(str(c).strip() for c in cells):
            reasons.append("table fit: empty cells")
    if have_page and not stub:
        pics = Pictures(page, blank)
        if leftover_text(pics, boxes, cleaned):
            reasons.append("leftover background text")
        try:
            if render is not None:
                diff = pixel_mismatch(page, render)
                if diff > PIXEL_FAIL:
                    reasons.append(f"rebuild differs from source picture ({diff:.0%} of pixels)")
        except Exception:  # noqa: BLE001
            pass
    if render is not None:
        for b in texts:
            col = b.get("color")
            if not col or not all(isinstance(b.get(k), (int, float)) for k in "xywh"):
                continue
            fill = _render_ground(render, b, col)
            cr = contrast(col, fill) if fill else 9
            if fill and cr < 2.5 and cr >= CONTRAST_UNKNOWN:
                reasons.append(f"contrast {col} on {fill}")
                break
    seen, out = set(), []
    for r in reasons:
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


def _issue_px(msg) -> int:
    m = re.search(r"(\d+)\s*px", str(msg or ""))
    return int(m.group(1)) if m else OVERFLOW_SKIP + 1


def _issue_fit(msg) -> float:
    m = re.search(r"shrunk to (\d+)%", str(msg or ""))
    return int(m.group(1)) / 100 if m else 0.0


def _issue_ratio(msg) -> float:
    m = re.search(r"contrast\s+(\d+(?:\.\d+)?)", str(msg or ""), re.I)
    return float(m.group(1)) if m else 9.0


def _stub_picture(page) -> bool:
    """A generated stand-in: tiny, or a handful of flat colours. A real white slide still has type and JPEG noise."""
    im = Image.open(page).convert("RGB")
    if min(im.size) < 64:
        return True
    small = im.resize((48, 48))
    n = len(small.getcolors(48 * 48) or list(range(65)))
    return n <= 3


def _render_ground(render, bx: dict, color: str) -> str | None:
    """The colour behind the glyphs on the rebuild: pixels in the box that are not the text colour."""
    a = _norm(render)
    h, w = a.shape[:2]
    x0, y0 = max(0, int(bx["x"] * w)), max(0, int(bx["y"] * h))
    x1, y1 = min(w, int(round((bx["x"] + bx["w"]) * w))), min(h, int(round((bx["y"] + bx["h"]) * h)))
    part = a[y0:y1, x0:x1]
    if part.size < 30:
        return None
    px = part.reshape(-1, 3)
    ref = np.array([int(color[i:i + 2], 16) for i in (1, 3, 5)])
    d = np.abs(px - ref).sum(-1)
    far = px[d >= np.percentile(d, 40)]
    if len(far) < 8:
        return None
    med = np.median(far, 0)
    if np.abs(med - ref).sum() < INK:
        return None
    return _hex(med)
