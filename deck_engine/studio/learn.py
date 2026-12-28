"""Learn from an original deck with no model: what each slide is, rebuilt in our pipeline, and how close.

    python -m deck_engine rebuild original.pptx -o out/learn/name [--pack huawei-review] [--skill skills/name]

For every slide of a PPTX the reader takes the shapes with their boxes on our 1920x1080 frame (group
transforms applied), the words with their sizes, tables cell by cell, charts (kind, categories, values),
pictures and fills. Each slide gets an archetype (cover, section, agenda, table, chart, cards, text,
picture, closing) and a spec slide built from its own content: tables and charts stay native, text
becomes bullets or cards, pictures (logos, photos, screenshots) are not copied. The engine renders the
rebuilt deck, and each slide is compared with the picture of the original (PowerPoint or LibreOffice):

    layout     where the ink is, on a 48 x 27 grid, with one cell of slack
    structure  tables, charts, text boxes and pictures, original against rebuilt
    words      how many of the original's words are on the rebuilt slide
    colour     the colour histograms of the two pictures

Everything stays on this computer. What can be shared (`export_skill`) is the structure: archetypes,
element boxes, measured anatomy, palette, fonts and type sizes. Never the words, never the numbers.
"""
from __future__ import annotations

import base64
import colorsys
import html as H
import io
import json
import re
from collections import Counter
from pathlib import Path

from .. import engine

W, HGT = 1920, 1080
GRID = (48, 27)
CJK = re.compile(r"[㐀-鿿]")
WORD = re.compile(r"[㐀-鿿]|[A-Za-z][A-Za-z0-9\-']+|\d[\d,.]*%?")
CLOSING = re.compile(r"^\s*(thank\s*you|thanks|q\s*&\s*a|questions\??|谢谢|感谢|致谢|结束)\s*[.!！。]*\s*$", re.I)
AGENDA = re.compile(r"agenda|contents|outline|目录|议程|提纲", re.I)
CHARTS = {"COLUMN_STACKED": "stacked", "BAR_STACKED": "stacked", "COLUMN": "column", "BAR": "hbar", "LINE": "line",
          "PIE": "donut", "DOUGHNUT": "donut", "AREA": "area", "XY_SCATTER": "scatter", "BUBBLE": "bubble"}
MAX_ROWS, MAX_COLS, MAX_TEXT_BLOCKS = 12, 8, 6
MAX_EXHIBITS, MAX_ITEMS, MAX_ITEM_CHARS, MAX_LAYERS, MAX_CHIPS, MAX_CHIP_CHARS = 3, 8, 160, 6, 5, 28
EMU_PER_IN = 914400
# What a rebuild may cut. The compare run keeps slides legible (LIMITS); the KB's editable pages keep every
# word, cell, series and point (EXACT, studio/kb_editable.py), and table cells stay as written.
LIMITS = {"rows": MAX_ROWS, "cols": MAX_COLS, "points": 15, "series": 4, "exhibits": MAX_EXHIBITS, "items": MAX_ITEMS,
          "item_chars": MAX_ITEM_CHARS, "layers": MAX_LAYERS, "chips": MAX_CHIPS, "chip_chars": MAX_CHIP_CHARS,
          "pictures": 2, "exact": False}
EXACT = {**dict.fromkeys(LIMITS, 10 ** 6), "pictures": 6, "exact": True}


class LearnError(ValueError):
    pass


# ---------------------------------------------------------------- read the PPTX

def read_pptx(src: Path, page: bool = False) -> dict:
    """page=False: boxes on the 1920x1080 frame, a 4:3 or custom-size deck letterboxed in it (never stretched).
    page=True: boxes on the deck's own page, 1920 wide and as tall as its shape gives (deck["page"])."""
    from pptx import Presentation
    prs = Presentation(str(src))
    sw, sh = int(prs.slide_width or 12192000), int(prs.slide_height or 6858000)
    # One scale for both directions, and a point is as many px as the deck's real width gives it.
    k = W / sw if page else min(W / sw, HGT / sh)
    ox, oy = (0.0, 0.0) if page else ((W - sw * k) / 2, (HGT - sh * k) / 2)
    px_per_pt = k * EMU_PER_IN / 72
    try:
        from .. import learn as L
        th = L._theme(prs)
    except Exception:  # noqa: BLE001
        th = {"colors": {}, "fonts": {}}
    ctx = {"theme": th.get("colors") or {}, "fonts": th.get("fonts") or {}, "px_per_pt": px_per_pt, "sx": k, "sy": k,
           "themes": {}, "table_styles": _table_styles(prs)}
    slides = []
    for i, slide in enumerate(prs.slides):
        els = []
        tf = (k, ox, k, oy)
        _slide_ctx(ctx, slide)
        _walk(slide.shapes, tf, els, px_per_pt, ctx=ctx)
        inherited = []      # what the layout and master put on the page: logos, pictures, footer lines (not placeholders)
        for holder in _shown_holders(slide):
            part = []
            _walk([shp for shp in holder.shapes if not getattr(shp, "is_placeholder", False)], tf, part, px_per_pt, ctx=ctx)
            for e in part:
                e["from"] = "master" if holder is slide.slide_layout.slide_master else "layout"
            inherited += part
        title = _title(slide, els) or _layout_title(slide, sh)
        words = sum(len(WORD.findall(e.get("text", ""))) for e in els)
        backdrop = 0.0   # a picture in the slide's layout or master (a photo cover, a banded background)
        for src_shapes in (getattr(slide.slide_layout, "shapes", []), getattr(getattr(slide.slide_layout, "slide_master", None), "shapes", [])):
            for shp in src_shapes or []:
                if shp.shape_type == 13 and None not in (shp.width, shp.height):
                    backdrop = max(backdrop, (shp.width * shp.height) / (sw * sh))
        slides.append({"n": i + 1, "title": title, "elements": els, "inherited": inherited, "words": words, "backdrop": round(backdrop, 3),
                       "layout_name": slide.slide_layout.name[:60] if slide.slide_layout is not None else ""})
    text = " ".join(e.get("text", "") for s in slides for e in s["elements"])
    lang = "zh" if len(CJK.findall(text)) > len(text) * 0.08 else "en"
    return {"slides": slides, "lang": lang, "fonts": _fonts(prs), "size": [sw, sh], "theme": ctx["theme"],
            "theme_fonts": ctx["fonts"], "frame": [round(ox, 2), round(oy, 2), round(sw * k, 2), round(sh * k, 2)],
            "page": [W, round(sh * k) if page else HGT]}


def _ph_chain(sh) -> list:
    """The shape and the layout/master placeholders it inherits from, nearest first."""
    out = [sh]
    try:
        base = sh._base_placeholder if getattr(sh, "is_placeholder", False) else None
        while base is not None and base not in out:
            out.append(base)
            base = getattr(base, "_base_placeholder", None)
    except Exception:  # noqa: BLE001
        pass
    return out


def _shape_frame(shape):
    """left, top, width, height in EMU: the shape's own, else the layout/master placeholder's."""
    for sh in _ph_chain(shape):
        try:
            x, y, w, h = sh.left, sh.top, sh.width, sh.height
        except Exception:  # noqa: BLE001  (an odd shape without a frame)
            continue
        if None not in (x, y, w, h):
            return x, y, w, h
    return None


def _box(shape, tf) -> list[float] | None:
    frame = _shape_frame(shape)
    if frame is None:
        return None
    x, y, w, h = frame
    ax, bx, ay, by = tf
    return [round(ax * x + bx, 1), round(ay * y + by, 1), round(ax * w, 1), round(ay * h, 1)]


def _group_tf(shape, tf):
    """Child coordinates of a group map to the slide through the group's chOff/chExt."""
    from pptx.oxml.ns import qn
    ax, bx, ay, by = tf
    try:
        xfrm = shape._element.grpSpPr.find(qn("a:xfrm"))
        off, ext = xfrm.find(qn("a:off")), xfrm.find(qn("a:ext"))
        choff, chext = xfrm.find(qn("a:chOff")), xfrm.find(qn("a:chExt"))
        ox, oy, ex, ey = int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy"))
        cx, cy, cex, cey = int(choff.get("x")), int(choff.get("y")), int(chext.get("cx")) or 1, int(chext.get("cy")) or 1
    except Exception:  # noqa: BLE001
        return tf
    sx, sy = ex / cex, ey / cey
    return (ax * sx, ax * (ox - cx * sx) + bx, ay * sy, ay * (oy - cy * sy) + by)


def _walk(shapes, tf, out: list, px_per_pt: float, depth: int = 0, gid=None, ctx=None) -> None:
    """gid: the shape id of the top-level group an element sits in (None outside groups). ctx (theme colours and
    fonts, scale) adds the styles a canvas rebuild keeps: fonts, fills, borders, table cells, chart look."""
    ctx = ctx or {}
    for sh in shapes:
        st = sh.shape_type
        if st == 9 or str(getattr(sh._element, "tag", "")).endswith("}cxnSp"):   # a line or a connector
            out.append({"kind": "line", "box": _box(sh, tf) or [0, 0, 0, 0], "text": "", "group": depth > 0, "gid": gid})
            continue
        if st == 6 and hasattr(sh, "shapes"):  # group
            _walk(sh.shapes, _group_tf(sh, tf), out, px_per_pt, depth + 1, gid if gid is not None else sh.shape_id, ctx)
            continue
        box = _box(sh, tf)
        if not box or box[2] <= 1 or box[3] <= 1:
            continue
        el = {"box": box, "group": depth > 0, "gid": gid}
        if getattr(sh, "has_table", False) and sh.has_table:
            rows = []
            for r in sh.table.rows:
                rows.append([("" if c.is_spanned else (c.text or "").replace("\x0b", "\n").strip()) for c in r.cells])
            el.update(kind="table", rows=rows, text=" ".join(x for r in rows for x in r))
            if ctx:
                el["grid"] = _table_style(sh, ctx, tf)
        elif getattr(sh, "has_chart", False) and sh.has_chart:
            el.update(kind="chart", chart=_chart(sh.chart), text="")
            if ctx:
                el["chart"]["look"] = _chart_look(sh.chart, ctx)
        elif st == 13 or (getattr(sh, "is_placeholder", False) and hasattr(sh, "image")):
            el.update(kind="picture", text="")
            try:
                el["blob"], el["ext"] = sh.image.blob, sh.image.ext
            except Exception:  # noqa: BLE001  (a linked or empty picture)
                pass
            if ctx:
                el.update(_pic_rects(sh))
        elif ctx and _blip(sh) and not (getattr(sh, "has_text_frame", False) and sh.has_text_frame and sh.text_frame.text.strip()):
            el.update(kind="picture", text="", **_blip(sh), **_pic_rects(sh))           # a shape filled with a picture
        elif getattr(sh, "has_text_frame", False) and sh.has_text_frame and sh.text_frame.text.strip():
            if _is_page_number(sh):
                continue
            paras = _text_paras(sh, ctx, px_per_pt)
            if not paras:
                continue
            el.update(kind="text", paras=paras, text="\n".join(p["text"] for p in paras),
                      placeholder=_ph(sh), fill=_fill(sh), anchor=_anchor(sh), **_body_look(sh))
            rot = _rotation(sh)
            if rot:
                el["rotate"] = rot
            if ctx:
                el.update(fill=_fill(sh, ctx), **_outline(sh, ctx))
                if _overlay(sh):
                    el["overlay"] = True
        else:
            fill = _fill(sh, ctx) if ctx else _fill(sh)
            wash = bool(ctx) and _overlay(sh)
            if not fill and not wash:
                continue
            el.update(kind="shape", fill=fill, text="", **(_outline(sh, ctx) if ctx else {}))
            if wash:
                el["overlay"] = True
            rot = _rotation(sh)
            if rot:
                el["rotate"] = rot
        out.append(el)


def _align(p) -> str | None:
    """left | center | right when the paragraph says so (None: inherited from the layout)."""
    try:
        a = p.alignment
    except Exception:  # noqa: BLE001
        return None
    if a is None:
        return None
    n = str(a).split(".")[-1].split(" ")[0].upper()
    return "center" if n.startswith("CENTER") else "right" if n == "RIGHT" else "left"


def _anchor(sh) -> str | None:
    """top | middle | bottom: the text frame's own, else the layout/master placeholder's bodyPr."""
    try:
        a = sh.text_frame.vertical_anchor
    except Exception:  # noqa: BLE001
        a = None
    if a is not None:
        n = str(a).split(".")[-1].split(" ")[0].upper()
        return "middle" if n.startswith("MIDDLE") else "bottom" if n == "BOTTOM" else "top"
    for s_ in _ph_chain(sh):
        bp = s_._element.find(f".//{A_}bodyPr")
        if bp is not None and bp.get("anchor"):
            return {"t": "top", "ctr": "middle", "b": "bottom", "just": "top"}.get(bp.get("anchor"))
    return None


def _rotation(sh) -> float:
    """Degrees clockwise: the shape's own xfrm, else the placeholder it inherits."""
    try:
        r = float(sh.rotation or 0)
        if abs(r) >= 1:
            return round(r, 1)
    except Exception:  # noqa: BLE001
        pass
    for s_ in _ph_chain(sh):
        xfrm = s_._element.find(f"{P_}spPr/{A_}xfrm")
        if xfrm is not None and xfrm.get("rot"):
            deg = int(xfrm.get("rot")) / 60000
            if abs(deg) >= 1:
                return round(deg, 1)
    return 0.0


def _body_look(sh) -> dict:
    """wrap and vertical text from bodyPr (own, else inherited)."""
    out = {}
    for s_ in _ph_chain(sh):
        bp = s_._element.find(f".//{A_}bodyPr")
        if bp is None:
            continue
        if "wrap" not in out and bp.get("wrap") == "none":
            out["wrap"] = False
        vert = bp.get("vert")
        if "vert" not in out and vert and vert not in ("horz",):
            out["vert"] = vert
        if "wrap" in out or "vert" in out:
            break
    return out


def _is_page_number(sh) -> bool:
    """True when the shape is only a slide-number field (the master's ‹#›, copied as literal text)."""
    flds = [f for f in sh._element.findall(f".//{A_}fld")
            if "slidenum" in (f.get("type") or "").lower()]
    if not flds:
        t = ""
        try:
            t = (sh.text_frame.text or "").strip()
        except Exception:  # noqa: BLE001
            return False
        return t in ("#", "<#>", "‹#›")
    for r in sh._element.findall(f".//{A_}r"):
        if any((p.tag.split("}")[-1] == "fld") for p in r.iterancestors()):
            continue
        te = r.find(f"{A_}t")
        if te is not None and (te.text or "").strip():
            return False
    return True


def _run_colour(rPr, ctx) -> str | None:
    """A run's colour through resolve (lumMod, tint, scheme), not the raw RGB."""
    if rPr is None:
        return None
    sf = rPr.find(f"{A_}solidFill")
    if sf is None:
        return None
    if ctx:
        return resolve(_clr_of(sf), ctx)
    srgb = sf.find(f"{A_}srgbClr")
    if srgb is not None and srgb.get("val"):
        return "#" + srgb.get("val").upper()
    return None


def _text_paras(sh, ctx, px_per_pt: float) -> list[dict]:
    """Paragraphs with each run's size, colour and alignment; slide-number fields dropped."""
    from pptx.util import Pt
    paras, scale_ = [], None
    ctx = ctx or {}
    for p in sh.text_frame.paragraphs:
        align = _align(p)
        font = _font_name(p, sh, ctx) if ctx else None
        bullet = _bullet(p, sh, ctx) if ctx else None
        spacing = _spacing(p, sh, ctx) if ctx else {}
        if ctx and scale_ is None:
            na = sh._element.find(f".//{A_}bodyPr/{A_}normAutofit")
            scale_ = int(na.get("fontScale")) / 100000 if na is not None and na.get("fontScale") else 1.0
        if ctx and align is None:
            for lvl in _levels(p, sh, ctx):
                if lvl.get("algn"):
                    align = {"ctr": "center", "r": "right", "just": "left", "l": "left"}.get(lvl.get("algn"), "left")
                    break
        runs = _para_runs(p, sh, ctx, px_per_pt, scale_ or 1.0)
        if not runs:
            continue
        lines, cur = [[]], None
        for run in runs:
            bits = re.split(r"[\v\n\x0b]+", run["t"])
            for i, bit in enumerate(bits):
                if i:
                    lines.append([])
                if bit:
                    lines[-1].append({**run, "t": bit})
        first = True
        for line in lines:
            t = "".join(r["t"] for r in line).strip()
            if not t:
                continue
            size = next((r["px"] for r in line if r.get("px")), None)
            if size is None and ctx:
                for lvl in _levels(p, sh, ctx):
                    d = lvl.find(f"{A_}defRPr")
                    if d is not None and d.get("sz"):
                        size = round(Pt(int(d.get("sz")) / 100).pt * px_per_pt * (scale_ or 1.0), 1)
                        break
            color = next((r["color"] for r in line if r.get("color")), None)
            if color is None and ctx:
                color = _text_colour(p, sh, ctx)
            bold = any(r.get("bold") for r in line) or bool(p.font.bold)
            row = {"text": t, "level": p.level, "bold": bold, "color": color, "align": align, "font": font, "px": size}
            if any(r.get("px") and r["px"] != size for r in line) or any(r.get("color") and r["color"] != color for r in line):
                row["runs"] = [{"t": r["t"], **{k: r[k] for k in ("px", "color", "bold") if r.get(k) is not None}} for r in line]
            if bullet and first:
                row["bullet"] = bullet
            if spacing and first:
                row["spacing"] = spacing
            if not first:
                row["cont"] = True
            paras.append(row)
            first = False
    return paras


def _para_runs(p, sh, ctx, px_per_pt: float, scale: float) -> list[dict]:
    """Visible runs of a paragraph: a:r and a:fld except slide-number fields."""
    out = []
    for child in p._p:
        tag = child.tag.split("}")[-1]
        if tag == "fld" and "slidenum" in (child.get("type") or "").lower():
            continue
        if tag == "br":
            if out:
                out[-1]["t"] += "\n"
            else:
                out.append({"t": "\n", "px": None, "color": None, "bold": None})
            continue
        if tag not in ("r", "fld"):
            continue
        text = "".join(t.text or "" for t in child.findall(f".//{A_}t"))
        if not text:
            continue
        rPr = child.find(f"{A_}rPr")
        size = None
        if rPr is not None and rPr.get("sz"):
            size = round(int(rPr.get("sz")) / 100 * px_per_pt * scale, 1)
        elif getattr(p, "font", None) is not None and p.font.size:
            size = round(p.font.size.pt * px_per_pt * scale, 1)
        color = _run_colour(rPr, ctx)
        bold = (rPr.get("b") == "1") if rPr is not None and rPr.get("b") is not None else None
        out.append({"t": text, "px": size, "color": color, "bold": bold})
    return out


def _rgb(run) -> str | None:
    try:
        if run.font.color is not None and run.font.color.type is not None and run.font.color.rgb is not None:
            return "#" + str(run.font.color.rgb)
    except Exception:  # noqa: BLE001  (a theme colour)
        return None
    return None


def title_colour(deck: dict) -> str | None:
    """The colour the deck's titles are set in, when it is a saturated one (a brand red, a corporate blue)."""
    seen: Counter = Counter()
    for s in deck["slides"]:
        for e in s["elements"]:
            if e["kind"] == "text" and s["title"] and _plain(e["text"]) == _plain(s["title"]):
                for p in e["paras"]:
                    if p.get("color"):
                        seen[p["color"].upper()] += 1
    for c, _ in seen.most_common(3):
        r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
        if colorsys.rgb_to_hsv(r, g, b)[1] > 0.55:
            return c
    return None


def _ph(sh) -> str | None:
    try:
        if sh.is_placeholder:
            return str(sh.placeholder_format.type).split(".")[-1].split(" ")[0].lower()
    except Exception:  # noqa: BLE001
        return None
    return None


def _has_alpha(clr) -> bool:
    if clr is None:
        return False
    for m in clr:
        if m.tag.replace(A_, "") == "alpha" and int(m.get("val", "100000")) < 100000:
            return True
    return False


def _overlay(sh) -> bool:
    """A see-through wash (alpha solid or a gradient) that stays on the picture, not flattened to opaque."""
    try:
        spPr = sh._element.find(f"{P_}spPr")
    except Exception:  # noqa: BLE001
        return False
    if spPr is None:
        return False
    sf = spPr.find(f"{A_}solidFill")
    if sf is not None:
        return _has_alpha(_clr_of(sf))
    gf = spPr.find(f"{A_}gradFill")
    if gf is None:
        return False
    for gs in gf.findall(f"{A_}gsLst/{A_}gs"):
        if _has_alpha(_clr_of(gs)):
            return True
    return True


def _fill(sh, ctx=None) -> str | None:
    if ctx and ctx.get("clrmap"):
        spPr = sh._element.find(f"{P_}spPr")
        if spPr is None:
            return None
        sf = spPr.find(f"{A_}solidFill")
        if sf is not None:
            clr = _clr_of(sf)
            if _has_alpha(clr):
                return None          # see-through: leave it in the background art
            return resolve(clr, ctx)
        if spPr.find(f"{A_}gradFill") is not None:
            return None              # a gradient flattened to one stop would cover the photo
        if any(spPr.find(f"{A_}{k}") is not None for k in ("noFill", "blipFill", "pattFill", "grpFill")):
            return None
        return resolve(_style_ref(sh, "fillRef"), ctx)     # no fill of its own: the shape style's
    try:
        if sh.fill.type == 1:  # solid
            if ctx:
                return _cf_hex(sh.fill.fore_color, ctx)
            return "#" + str(sh.fill.fore_color.rgb)
    except Exception:  # noqa: BLE001  (theme colours have no rgb here)
        return None
    return None


# ---------------------------------------------------------------- styles a canvas rebuild keeps

A_ = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P_ = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R_ = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
CLR_TAGS = ("srgbClr", "schemeClr", "sysClr", "prstClr", "scrgbClr", "hslClr")
CLR_MAP = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
PRESET = {"black": "000000", "white": "FFFFFF", "red": "FF0000", "green": "008000", "blue": "0000FF", "yellow": "FFFF00",
          "gray": "808080", "grey": "808080", "darkGray": "A9A9A9", "lightGray": "D3D3D3", "navy": "000080", "orange": "FFA500"}


def _slide_ctx(ctx: dict, slide) -> None:
    """The colour map and theme the slide uses: its master's clrMap, overridden by the layout's and the slide's."""
    master = slide.slide_layout.slide_master
    key = id(master)
    if key not in ctx["themes"]:
        ctx["themes"][key] = _master_theme(master) or ctx.get("theme") or {}
    ctx["slide_theme"] = ctx["themes"][key]
    cmap = dict(CLR_MAP)
    m = master._element.find(f"{P_}clrMap")
    if m is not None:
        cmap.update({k: v for k, v in m.attrib.items()})
    for holder in (slide.slide_layout, slide):
        ov = holder._element.find(f"{P_}clrMapOvr/{A_}overrideClrMapping")
        if ov is not None:
            cmap.update({k: v for k, v in ov.attrib.items()})
    ctx["clrmap"] = cmap
    ctx["slide"] = slide


def _master_theme(master) -> dict:
    from lxml import etree
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    try:
        root = etree.fromstring(master.part.part_related_by(RT.THEME).blob)
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    scheme = root.find(f".//{A_}clrScheme")
    for slot in scheme if scheme is not None else []:
        v, sysc = slot.find(f"{A_}srgbClr"), slot.find(f"{A_}sysClr")
        if v is not None:
            out[slot.tag.replace(A_, "")] = "#" + v.get("val").upper()
        elif sysc is not None and sysc.get("lastClr"):
            out[slot.tag.replace(A_, "")] = "#" + sysc.get("lastClr").upper()
    return out


def _shown_holders(slide) -> list:
    """The master and the layout, when the slide (and the layout) show their shapes."""
    out = []
    if slide._element.get("showMasterSp", "1") in ("0", "false"):
        return out
    layout = slide.slide_layout
    if layout._element.get("showMasterSp", "1") not in ("0", "false"):
        out.append(layout.slide_master)
    out.append(layout)
    return out


def _clr_of(parent):
    if parent is None:
        return None
    for ch in parent:
        if ch.tag.replace(A_, "") in CLR_TAGS:
            return ch
    return None


def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _srgb(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * 12.92 if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055


def _hsl(rgb):
    import colorsys
    h, l, s_ = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    return h, l, s_


def resolve(clr, ctx, bg=(255, 255, 255)) -> str | None:
    """One DrawingML colour element as #RRGGBB: scheme colours through the slide's colour map and theme, then
    lumMod, lumOff, tint, shade, satMod and alpha (blended over bg)."""
    import colorsys
    if clr is None:
        return None
    tag = clr.tag.replace(A_, "")
    try:
        if tag == "srgbClr":
            h = clr.get("val")
        elif tag == "sysClr":
            h = clr.get("lastClr") or ("000000" if clr.get("val") == "windowText" else "FFFFFF")
        elif tag == "prstClr":
            h = PRESET.get(clr.get("val"), "000000")
        elif tag == "scrgbClr":
            h = "".join(f"{int(round(int(clr.get(k)) / 100000 * 255)):02X}" for k in ("r", "g", "b"))
        elif tag == "schemeClr":
            v = clr.get("val")
            slot = (ctx.get("clrmap") or CLR_MAP).get(v, v)
            th = ctx.get("slide_theme") or ctx.get("theme") or {}
            h = (th.get(slot) or "").lstrip("#")
            if not h:
                return None
        else:
            return None
        rgb = [int(h[i:i + 2], 16) for i in (0, 2, 4)]
    except Exception:  # noqa: BLE001
        return None
    alpha = 1.0
    for m in clr:
        k = m.tag.replace(A_, "")
        val = int(m.get("val", "100000")) / 100000
        if k in ("lumMod", "lumOff", "satMod"):
            hh, ll, ss = _hsl(rgb)
            if k == "lumMod":
                ll *= val
            elif k == "lumOff":
                ll += val
            else:
                ss *= val
            rgb = [c * 255 for c in colorsys.hls_to_rgb(hh, min(1, max(0, ll)), min(1, max(0, ss)))]
        elif k in ("tint", "shade"):          # in linear light, as Office and LibreOffice apply them
            lin = [_lin(c / 255) for c in rgb]
            lin = [x * val + (1 - val) for x in lin] if k == "tint" else [x * val for x in lin]
            rgb = [_srgb(x) * 255 for x in lin]
        elif k == "alpha":
            alpha = val
    if alpha < 1:
        rgb = [c * alpha + b * (1 - alpha) for c, b in zip(rgb, bg)]
    return "#{:02X}{:02X}{:02X}".format(*(int(round(min(255, max(0, c)))) for c in rgb))


def _style_ref(sh, ref: str):
    """The colour a shape's style gives (p:style fillRef, lnRef, fontRef) when its own properties say nothing."""
    st = sh._element.find(f"{P_}style")
    if st is None:
        return None
    r = st.find(f"{A_}{ref}")
    if r is None or (ref != "fontRef" and r.get("idx") == "0"):
        return None
    return _clr_of(r)


def _pic_rects(sh) -> dict:
    """srcRect (the part of the picture PowerPoint shows: l, t, r, b cut off, as shares) and fillRect (where it sits in
    the frame: l, t, r, b insets, as shares) of a picture or a picture fill."""
    out = {}
    bf = sh._element.find(f".//{P_}blipFill")
    if bf is None:
        bf = sh._element.find(f".//{A_}blipFill")
    if bf is None:
        return out
    for tag, key in ((f"{A_}srcRect", "crop"), (f"{A_}stretch/{A_}fillRect", "fill_rect")):
        r = bf.find(tag)
        if r is not None and any(r.get(x) for x in "ltrb"):
            out[key] = [int(r.get(x) or 0) / 100000 for x in "ltrb"]
    return out


def _blip(sh) -> dict:
    """{blob, ext} of a picture that fills a shape (blipFill), else {}."""
    try:
        spPr = sh._element.find(f"{P_}spPr")
        b = spPr.find(f"{A_}blipFill/{A_}blip") if spPr is not None else None
        if b is None:
            return {}
        part = sh.part.related_part(b.get(f"{R_}embed"))
        return {"blob": part.blob, "ext": str(part.partname).rsplit(".", 1)[-1]}
    except Exception:  # noqa: BLE001
        return {}


def _text_colour(p, sh, ctx) -> str | None:
    """A paragraph's text colour: its runs', its own default, the shape style's, else the master text style's."""
    for r in p.runs:
        rPr = r._r.find(f"{A_}rPr")
        c = resolve(_clr_of(rPr.find(f"{A_}solidFill")) if rPr is not None and rPr.find(f"{A_}solidFill") is not None else None, ctx)
        if c:
            return c
    pPr = p._p.find(f"{A_}pPr")
    d = pPr.find(f"{A_}defRPr/{A_}solidFill") if pPr is not None else None
    if d is not None:
        return resolve(_clr_of(d), ctx)
    for lvl in _levels(p, sh, ctx):
        d = lvl.find(f"{A_}defRPr/{A_}solidFill")
        if d is not None:
            return resolve(_clr_of(d), ctx)
    fr = _style_ref(sh, "fontRef")
    if fr is not None:
        return resolve(fr, ctx)
    return None


def _levels(p, sh, ctx) -> list:
    """The lvlNpPr a paragraph inherits, nearest first: the shape's list style, its layout and master placeholders',
    the master's title, body or other text style."""
    n = f"lvl{(p.level or 0) + 1}pPr"
    out = []
    chain = [sh]
    try:
        base = sh._base_placeholder if getattr(sh, "is_placeholder", False) else None
        while base is not None:
            chain.append(base)
            base = getattr(base, "_base_placeholder", None)
    except Exception:  # noqa: BLE001
        pass
    for s_ in chain:
        lst = s_._element.find(f".//{A_}lstStyle")
        x = lst.find(f"{A_}{n}") if lst is not None else None
        if x is not None:
            out.append(x)
    slide = ctx.get("slide")
    if slide is not None:
        ph = _ph(sh) or ""
        style = "titleStyle" if ph in ("title", "center_title") else "bodyStyle" if getattr(sh, "is_placeholder", False) else "otherStyle"
        tx = slide.slide_layout.slide_master._element.find(f"{P_}txStyles/{P_}{style}")
        x = tx.find(f"{A_}{n}") if tx is not None else None
        if x is not None:
            out.append(x)
    return out


# Bullet characters of the symbol fonts and the Unicode glyph each one draws.
SYMBOL_BULLETS = {
    "wingdings": {"l": "\u25cf", "n": "\u25a0", "q": "\u2751", "u": "\u25c6", "v": "\u2756", "\u00d8": "\u27a2",
                  "\u00fc": "\u2714", "\u00a7": "\u25aa", "\u00a8": "\u25fb", "o": "\u25a1", "p": "\u25a1", "w": "\u2b25",
                  "\u00e0": "\u2192", "\u00e8": "\u27a1", "\u00f0": "\u21e8", "\u00fb": "\u2716", "\u00fe": "\u2611",
                  "\u00a1": "\u25cb", "\u0077": "\u2b25", "\u009f": "\u2022", "\u00b2": "\u2727", "\u00ab": "\u2605"},
    "wingdings 2": {"\u0097": "\u25cf", "\u0098": "\u25cf", "\u00a1": "\u25cf", "\u00a2": "\u25cf", "\u00a3": "\u25a0",
                    "\u00ae": "\u25c6", "\u00b2": "\u25c6", "P": "\u2714", "O": "\u2718", "Q": "\u2714", "\u00f0": "\u25a0"},
    "wingdings 3": {"}": "\u25b6", "u": "\u25b8", "\u00c6": "\u2192", "g": "\u25b2", "p": "\u25b2", "q": "\u25bc",
                    "t": "\u25c0", "\u00e2": "\u25b2"},
    "symbol": {"\u00b7": "\u2022", "\u00a8": "\u2666", "\u00a7": "\u2663", "\u00e0": "\u25ca", "\u00de": "\u21d2",
               "\u00ae": "\u2192", "-": "\u2212", "o": "\u03bf"},
}


def bullet_glyph(char: str, font: str | None) -> str:
    """The glyph a symbol-font bullet draws (Wingdings 'l' is a black circle); other characters stay."""
    if not char:
        return "\u2022"
    table = SYMBOL_BULLETS.get((font or "").strip().lower())
    if table is None:
        return char
    if len(char) == 1 and 0xF000 <= ord(char) <= 0xF0FF:     # symbol fonts are often written in the private area
        char = chr(ord(char) - 0xF000)
    return table.get(char, "\u2022")


def _spacing(p, sh, ctx) -> dict:
    """Space before and after a paragraph and its line spacing, its own or inherited (nearest level that says so):
    {before_px | before_pct, after_px | after_pct, line (multiple of single) | line_px}."""
    pPr = p._p.find(f"{A_}pPr")
    srcs = ([pPr] if pPr is not None else []) + _levels(p, sh, ctx)
    out: dict = {}
    for tag, key in (("spcBef", "before"), ("spcAft", "after"), ("lnSpc", "line")):
        for src in srcs:
            el = src.find(f"{A_}{tag}")
            if el is None:
                continue
            pts, pct = el.find(f"{A_}spcPts"), el.find(f"{A_}spcPct")
            if pts is not None:
                out[f"{key}_px"] = round(int(pts.get("val")) / 100 * ctx["px_per_pt"], 2)
            elif pct is not None:
                v = int(pct.get("val")) / 100000
                out["line" if key == "line" else f"{key}_pct"] = round(v, 4)
            break
    return out


def _bullet(p, sh, ctx) -> dict | None:
    """{char, colour, size} or {num: autonumber type, start} of a paragraph's bullet, its own or inherited (the
    nearest level that says so); None for none."""
    pPr = p._p.find(f"{A_}pPr")
    srcs = ([pPr] if pPr is not None else []) + _levels(p, sh, ctx)
    out = None
    for src in srcs:
        if src.find(f"{A_}buNone") is not None:
            return None
        c = src.find(f"{A_}buChar")
        if c is not None:
            out = {"char": c.get("char") or "\u2022", "level": p.level or 0}
            break
        a = src.find(f"{A_}buAutoNum")
        if a is not None:
            out = {"num": a.get("type") or "arabicPeriod", "start": int(a.get("startAt") or 1), "level": p.level or 0}
            break
    if out is None:
        return None
    for src in srcs:                                     # font, colour and size: each from the nearest level with it
        f = src.find(f"{A_}buFont")
        if f is not None and "font" not in out and "char" in out:
            out["font"] = f.get("typeface")
            out["char"] = bullet_glyph(out["char"], out["font"])
        c = src.find(f"{A_}buClr")
        if c is not None and "color" not in out:
            out["color"] = resolve(_clr_of(c), ctx)
        z = src.find(f"{A_}buSzPct")
        if z is not None and "size" not in out:
            out["size"] = int(z.get("val")) / 100000
    return out


def _cf_hex(cf, ctx) -> str | None:
    """A colour format as #RRGGBB: its own RGB, or the theme slot with its brightness."""
    from pptx.enum.dml import MSO_COLOR_TYPE
    xfill = getattr(cf, "_xFill", None)
    if xfill is not None and _clr_of(xfill) is not None and ctx.get("clrmap"):
        return resolve(_clr_of(xfill), ctx)
    try:
        if cf.type == MSO_COLOR_TYPE.RGB:
            h = "#" + str(cf.rgb).upper()
        elif cf.type == MSO_COLOR_TYPE.SCHEME:
            from .. import learn as L
            h = (ctx.get("theme") or {}).get(L.THEME_SLOT.get(str(cf.theme_color).split(" ")[0]) or "")
            if not h:
                return None
        else:
            return None
        b = cf.brightness or 0
    except Exception:  # noqa: BLE001  (an unset colour)
        return None
    if not b:
        return h
    rgb = [int(h[i:i + 2], 16) for i in (1, 3, 5)]
    rgb = [c + (255 - c) * b if b > 0 else c * (1 + b) for c in rgb]
    return "#{:02X}{:02X}{:02X}".format(*(int(round(min(255, max(0, c)))) for c in rgb))


def _font_name(p, sh, ctx) -> str | None:
    """The Office font of a paragraph: its runs', else the theme's (major for titles, minor for the rest)."""
    name = next((r.font.name for r in p.runs if r.font.name), None) or p.font.name
    fonts = ctx.get("fonts") or {}
    if name and name.startswith("+"):
        name = fonts.get("major_latin" if name.startswith("+mj") else "minor_latin")
    if not name:
        ph = _ph(sh) or ""
        name = fonts.get("major_latin" if ph in ("title", "center_title") else "minor_latin")
    return name


def _outline(sh, ctx) -> dict:
    """geom (rect, roundRect ...), radius share, and the line colour and width (px) of an autoshape."""
    out = {}
    try:
        geo = sh._element.spPr.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}prstGeom")
        if geo is not None:
            out["geom"] = geo.get("prst")
            if out["geom"] == "roundRect":
                try:
                    out["radius"] = float(sh.adjustments[0])
                except Exception:  # noqa: BLE001
                    out["radius"] = 0.16667
        lnx = sh._element.find(f"{P_}spPr/{A_}ln")
        if lnx is not None and lnx.find(f"{A_}noFill") is not None:
            return out
        sf = lnx.find(f"{A_}solidFill") if lnx is not None else None
        c = resolve(_clr_of(sf), ctx) if sf is not None else resolve(_style_ref(sh, "lnRef"), ctx)
        if c:
            out["line"] = c
            w = int(lnx.get("w")) / 12700 if lnx is not None and lnx.get("w") else 0.75
            out["line_px"] = round(w * ctx["px_per_pt"], 2)
    except Exception:  # noqa: BLE001  (pictures, graphic frames and odd shapes have no outline here)
        pass
    return out


def _cell_plain(c) -> str:
    """Cell text with a:br kept as a newline (python-pptx .text drops a vertical-tab break)."""
    parts = []
    for el in c._tc.iter():
        tag = el.tag.split("}")[-1]
        if tag == "t":
            parts.append(el.text or "")
        elif tag == "br":
            parts.append("\n")
    return "".join(parts).replace("\x0b", "\n").strip()


def _table_style(sh, ctx, tf) -> dict:
    """Every cell's own look: fill, text colour, size, bold, font, alignment, borders, spans; column widths and row
    heights in px on the 1920 slide. Values the table style gives (not written in the cell) are left out."""
    from pptx.oxml.ns import qn
    tbl = sh.table
    sx, sy = tf[0], tf[2]
    cols = [round(c.width * sx, 1) for c in tbl.columns]
    heights = [round((r.height or 0) * sy, 1) for r in tbl.rows]
    if all(h <= 0 for h in heights):
        box_h = (_box(sh, tf) or [0, 0, 0, 0])[3]
        heights = [round(box_h / max(1, len(heights)), 1)] * len(heights) if heights else []
    else:
        avg = sum(h for h in heights if h > 0) / max(1, sum(1 for h in heights if h > 0))
        heights = [h if h > 0 else round(avg, 1) for h in heights]
    rows = []
    for r in tbl.rows:
        cells = []
        for c in r.cells:
            d = {"t": "" if c.is_spanned else _cell_plain(c)}
            if c.is_merge_origin:
                d["span"] = [c.span_height, c.span_width]
            if c.is_spanned:
                d["spanned"] = True
            tcPr = c._tc.tcPr
            if tcPr is not None:
                sf = tcPr.find(qn("a:solidFill"))
                if sf is not None:
                    d["fill"] = _cf_hex(c.fill.fore_color, ctx)
                for side, tag in (("l", "a:lnL"), ("r", "a:lnR"), ("t", "a:lnT"), ("b", "a:lnB")):
                    ln = tcPr.find(qn(tag))
                    if ln is None:
                        continue
                    if ln.find(qn("a:noFill")) is not None:
                        d.setdefault("borders", {})[side] = [0, None]
                        continue
                    clr = ln.find(f"{qn('a:solidFill')}/{qn('a:srgbClr')}")
                    w = int(ln.get("w") or 12700) / 12700 * ctx["px_per_pt"]
                    d.setdefault("borders", {})[side] = [round(w, 2), "#" + clr.get("val").upper() if clr is not None else None]
            runs = [run for p in c.text_frame.paragraphs for run in p.runs]
            if runs:
                f = runs[0].font
                if f.size:
                    d["size"] = round(f.size.pt * ctx["px_per_pt"], 1)
                if f.bold is not None:
                    d["bold"] = bool(f.bold)
                col = _cf_hex(f.color, ctx)
                if col:
                    d["color"] = col
                if f.name:
                    d["font"] = f.name
                a = _align(c.text_frame.paragraphs[0])
                if a:
                    d["align"] = a
            cells.append(d)
        rows.append(cells)
    sid = (tbl._tbl.tblPr.find(qn("a:tableStyleId")).text if tbl._tbl.tblPr is not None
           and tbl._tbl.tblPr.find(qn("a:tableStyleId")) is not None else None)
    flags = {k: tbl._tbl.tblPr is not None and tbl._tbl.tblPr.get(k) in ("1", "true")
             for k in ("firstRow", "lastRow", "firstCol", "lastCol", "bandRow", "bandCol")}
    style = (ctx.get("table_styles") or {}).get(sid) if sid else None
    if style is None and sid in BUILTIN_TABLE_STYLES:
        from lxml import etree
        style = etree.fromstring(BUILTIN_TABLE_STYLES[sid])
    if style is not None:
        _apply_table_style(rows, style, flags, ctx)
    return {"cols": cols, "heights": heights, "cells": rows, "style_id": sid, "style_known": style is not None,
            "first_row": bool(tbl.first_row), "banded": bool(tbl.horz_banding), "pt_px": ctx["px_per_pt"]}


def _table_styles(prs) -> dict:
    """styleId -> a:tblStyle of the deck's own table style part (PowerPoint writes every style a deck uses there)."""
    from lxml import etree
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    try:
        root = etree.fromstring(prs.part.part_related_by(RT.TABLE_STYLES).blob)
    except Exception:  # noqa: BLE001
        return {}
    return {t.get("styleId"): t for t in root.findall(f"{A_}tblStyle")}


def _ts_border(ln, ctx):
    if ln is None:
        return None
    if ln.find(f"{A_}noFill") is not None:
        return [0, None]
    sf = ln.find(f"{A_}solidFill")
    c = resolve(_clr_of(sf), ctx) if sf is not None else None
    return [round(int(ln.get("w") or 12700) / 12700 * ctx["px_per_pt"], 2), c] if c else None


def _apply_table_style(rows: list, style, flags: dict, ctx: dict) -> None:
    """What a table style gives each cell (fill, text colour, bold, borders), under what the cell says itself. Parts
    apply in PowerPoint's order: whole table, banded rows and columns, first and last column, first and last row."""
    n, m = len(rows), max((len(r) for r in rows), default=0)

    def parts(i, j):
        out = ["wholeTbl"]
        di = i - (1 if flags["firstRow"] else 0)
        if flags["bandRow"] and di >= 0 and not (flags["lastRow"] and i == n - 1):
            out.append("band1H" if di % 2 == 0 else "band2H")
        dj = j - (1 if flags["firstCol"] else 0)
        if flags["bandCol"] and dj >= 0:
            out.append("band1V" if dj % 2 == 0 else "band2V")
        if flags["firstCol"] and j == 0:
            out.append("firstCol")
        if flags["lastCol"] and j == m - 1:
            out.append("lastCol")
        if flags["firstRow"] and i == 0:
            out.append("firstRow")
        if flags["lastRow"] and i == n - 1:
            out.append("lastRow")
        return out
    for i, r in enumerate(rows):
        for j, d in enumerate(r):
            got: dict = {}
            for name in parts(i, j):
                part = style.find(f"{A_}{name}")
                if part is None:
                    continue
                tx = part.find(f"{A_}tcTxStyle")
                if tx is not None:
                    if tx.get("b") in ("on", "off"):
                        got["bold"] = tx.get("b") == "on"
                    c = _clr_of(tx)
                    if c is not None:
                        got["color"] = resolve(c, ctx)
                tc = part.find(f"{A_}tcStyle")
                if tc is None:
                    continue
                sf = tc.find(f"{A_}fill/{A_}solidFill")
                if sf is not None:
                    got["fill"] = resolve(_clr_of(sf), ctx)
                elif tc.find(f"{A_}fill/{A_}noFill") is not None:
                    got.pop("fill", None)
                bd = tc.find(f"{A_}tcBdr")
                if bd is None:
                    continue
                sides = {"l": "left" if j == 0 else "insideV", "r": "right" if j == len(r) - 1 else "insideV",
                         "t": "top" if i == 0 else "insideH", "b": "bottom" if i == n - 1 else "insideH"}
                if name not in ("wholeTbl",):        # a part's own edges are its cells' edges
                    sides = {"l": "left", "r": "right", "t": "top", "b": "bottom"} | \
                        {k: v for k, v in sides.items() if bd.find(f"{A_}{v}") is not None and v.startswith("inside")}
                for side, tag in sides.items():
                    b = _ts_border(bd.find(f"{A_}{tag}/{A_}ln"), ctx)
                    if b is not None:
                        got.setdefault("borders", {})[side] = b
            for key, v in got.items():
                if key == "borders":
                    d["borders"] = {**v, **(d.get("borders") or {})}
                elif key not in d and v is not None:
                    d[key] = v


# The table styles python-pptx and older PowerPoint files name without writing them into ppt/tableStyles.xml.
def _ln(w: int, c: str) -> str:
    return f'<a:ln w="{w}"><a:solidFill><a:schemeClr val="{c}"/></a:solidFill></a:ln>'


def _edges(w: int, c: str) -> str:
    return "".join(f"<a:{e}>{_ln(w, c)}</a:{e}>" for e in ("left", "right", "top", "bottom", "insideH", "insideV"))


def _ts_fill(c: str, tint: int | None = None) -> str:
    t = f'<a:tint val="{tint}"/>' if tint else ""
    return f'<a:fill><a:solidFill><a:schemeClr val="{c}">{t}</a:schemeClr></a:solidFill></a:fill>'


NS_A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
BUILTIN_TABLE_STYLES = {
    # Medium Style 2 - Accent 1, python-pptx's default
    "{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}": (
        f'<a:tblStyle {NS_A}><a:wholeTbl><a:tcTxStyle><a:schemeClr val="dk1"/></a:tcTxStyle><a:tcStyle>'
        f'<a:tcBdr>{_edges(12700, "lt1")}</a:tcBdr>{_ts_fill("accent1", 20000)}</a:tcStyle></a:wholeTbl>'
        f'<a:band1H><a:tcStyle>{_ts_fill("accent1", 40000)}</a:tcStyle></a:band1H>'
        f'<a:band1V><a:tcStyle>{_ts_fill("accent1", 40000)}</a:tcStyle></a:band1V>'
        f'<a:lastCol><a:tcTxStyle b="on"><a:schemeClr val="lt1"/></a:tcTxStyle><a:tcStyle>{_ts_fill("accent1")}</a:tcStyle></a:lastCol>'
        f'<a:firstCol><a:tcTxStyle b="on"><a:schemeClr val="lt1"/></a:tcTxStyle><a:tcStyle>{_ts_fill("accent1")}</a:tcStyle></a:firstCol>'
        f'<a:lastRow><a:tcTxStyle b="on"><a:schemeClr val="lt1"/></a:tcTxStyle><a:tcStyle><a:tcBdr><a:top>{_ln(38100, "lt1")}</a:top>'
        f'</a:tcBdr>{_ts_fill("accent1")}</a:tcStyle></a:lastRow>'
        f'<a:firstRow><a:tcTxStyle b="on"><a:schemeClr val="lt1"/></a:tcTxStyle><a:tcStyle><a:tcBdr><a:bottom>{_ln(38100, "lt1")}'
        f'</a:bottom></a:tcBdr>{_ts_fill("accent1")}</a:tcStyle></a:firstRow></a:tblStyle>'),
    # No Style, Table Grid: thin text-coloured lines everywhere, no fill
    "{5940675A-B579-460E-94D1-54222C63F5DA}": (
        f'<a:tblStyle {NS_A}><a:wholeTbl><a:tcTxStyle><a:schemeClr val="tx1"/></a:tcTxStyle><a:tcStyle>'
        f'<a:tcBdr>{_edges(12700, "tx1")}</a:tcBdr><a:fill><a:noFill/></a:fill></a:tcStyle></a:wholeTbl></a:tblStyle>'),
    # No Style, No Grid
    "{2D5ABB26-0587-4C30-8999-92F81FD0307C}": (
        f'<a:tblStyle {NS_A}><a:wholeTbl><a:tcTxStyle><a:schemeClr val="tx1"/></a:tcTxStyle><a:tcStyle>'
        f'<a:fill><a:noFill/></a:fill></a:tcStyle></a:wholeTbl></a:tblStyle>'),
}


def _chart_look(ch, ctx) -> dict:
    """What the chart looks like in the original: gridlines, axis range and number format, markers, data labels,
    legend place, bar gap, text size and colour."""
    from pptx.enum.chart import XL_LEGEND_POSITION
    look: dict = {"font_size": round((ch.font.size.pt if ch.font.size else 10) * ctx["px_per_pt"], 1)}
    try:
        va = ch.value_axis
        look["gridlines"] = bool(va.has_major_gridlines)
        if va.has_major_gridlines:
            c = _cf_hex(va.major_gridlines.format.line.color, ctx)
            if c:
                look["grid_color"] = c
        axes = _val_axes(ch)
        if len(axes) <= 1:
            if va.minimum_scale is not None:
                look["y_min"] = va.minimum_scale
            if va.maximum_scale is not None:
                look["y_max"] = va.maximum_scale
        # a combo's secondary axis: do not cap every series at the primary max
        nf = va.tick_labels.number_format
        if nf and nf != "General" and not va.tick_labels.number_format_is_linked:
            look["number_format"] = nf
        look["axis_labels"] = bool(va.visible)
    except Exception:  # noqa: BLE001  (a pie has no value axis)
        pass
    try:
        plot = ch.plots[0]
        look["labels"] = bool(plot.has_data_labels)
        if hasattr(plot, "gap_width"):
            look["gap"] = int(plot.gap_width)
        tag = plot._element.tag.split("}")[-1]
        if tag == "lineChart":
            mk = plot._element.find("{http://schemas.openxmlformats.org/drawingml/2006/chart}marker")
            styles = [s.marker.style for s in plot.series]
            off = bool(styles) and all(x is not None and str(x).startswith("NONE") for x in styles)
            look["markers"] = (mk is not None and mk.get("val") == "1" and not off) or \
                any(x is not None and not str(x).startswith("NONE") for x in styles)
    except Exception:  # noqa: BLE001
        pass
    try:
        if ch.has_legend:
            pos = ch.legend.position
            look["legend"] = {XL_LEGEND_POSITION.TOP: "top", XL_LEGEND_POSITION.BOTTOM: "bottom", XL_LEGEND_POSITION.LEFT: "left",
                              XL_LEGEND_POSITION.CORNER: "right"}.get(pos, "right")
        else:
            look["legend"] = "none"
    except Exception:  # noqa: BLE001
        pass
    return look


def _chart(ch) -> dict:
    kind = str(ch.chart_type).split(".")[-1].split(" ")[0]
    k = next((v for key, v in CHARTS.items() if kind.startswith(key)), "column")
    try:
        plot = ch.plots[0]
        cats = [str(c) for c in plot.categories]
        series = [{"name": str(s.name or f"Series {i + 1}"), "values": [float(v) if v is not None else 0.0 for v in s.values]}
                  for i, s in enumerate(plot.series)]
    except Exception:  # noqa: BLE001
        cats, series = [], []
    out = {"kind": k, "categories": cats, "series": series, "plots": _plots(ch, len(series))}
    try:
        if ch.has_title and ch.chart_title.has_text_frame:
            out["title"] = re.sub(r"\s+", " ", ch.chart_title.text_frame.text).strip()
    except Exception:  # noqa: BLE001
        pass
    return out


def _series_hidden(s) -> bool:
    """True when the series is noFill (a hidden Gantt offset). A missing fill is the theme colour, not hidden."""
    from pptx.oxml.ns import qn
    spPr = s._element.find(qn("c:spPr"))
    return spPr is not None and spPr.find(qn("a:noFill")) is not None


def _series_colour(s) -> str | None:
    """#RRGGBB, or theme:<slot> (accent1 ...), when the series sets its own colour. None when noFill."""
    from pptx.enum.dml import MSO_COLOR_TYPE, MSO_FILL
    if _series_hidden(s):
        return None
    try:
        fill = s.format.fill
        if fill.type is None or fill.type != MSO_FILL.SOLID:
            return None
        cf = fill.fore_color
        if cf.type == MSO_COLOR_TYPE.RGB:
            return "#" + str(cf.rgb).upper()
        if cf.type == MSO_COLOR_TYPE.SCHEME:
            from .. import learn as L
            slot = L.THEME_SLOT.get(str(cf.theme_color).split(" ")[0])
            return f"theme:{slot}" if slot else None
    except Exception:  # noqa: BLE001  (no colour of its own: the chart style picks one)
        return None
    return None


def _val_axes(ch) -> list[tuple]:
    """(min, max) of every value axis; a combo has a primary and a secondary."""
    ns = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
    out = []
    for ax in ch._element.findall(f".//{ns}valAx"):
        sc = ax.find(f"{ns}scaling")
        if sc is None:
            continue
        mn, mx = sc.find(f"{ns}min"), sc.find(f"{ns}max")
        out.append((float(mn.get("val")) if mn is not None and mn.get("val") else None,
                    float(mx.get("val")) if mx is not None and mx.get("val") else None))
    return out


def _plots(ch, first: int) -> list[dict]:
    """Every plot of the chart (a combo has a bar plot and a line plot), empty points kept as None, scatter x values
    read from the XML. What chart_block reads in exact mode."""
    from pptx.oxml.ns import qn
    out = []
    try:
        for plot in ch.plots:
            tag = plot._element.tag.split("}")[-1]           # barChart, lineChart, pieChart, scatterChart ...
            kind = {"lineChart": "line", "line3DChart": "line", "areaChart": "area", "area3DChart": "area",
                    "pieChart": "donut", "pie3DChart": "donut", "doughnutChart": "donut", "scatterChart": "scatter",
                    "bubbleChart": "bubble", "radarChart": "radar"}.get(tag, "column")
            if tag in ("barChart", "bar3DChart"):
                d = plot._element.find(qn("c:barDir"))
                g = plot._element.find(qn("c:grouping"))
                horiz = d is not None and d.get("val") == "bar"
                grouping = g.get("val") if g is not None else "clustered"
                kind = "stacked100" if grouping == "percentStacked" and not horiz else \
                    "hbar" if horiz else "stacked" if grouping == "stacked" else "column"
            series = []
            for s in plot.series:
                if _series_hidden(s):
                    continue
                row = {"name": str(s.name or f"Series {first + len(series) + 1}"),
                       "values": [None if v is None else float(v) for v in s.values]}
                colour = _series_colour(s)
                if colour:
                    row["color"] = colour
                if kind in ("scatter", "bubble"):
                    xs = [float(v.text) for v in s._element.findall(f"{qn('c:xVal')}//{qn('c:v')}")]
                    row["x"] = xs
                series.append(row)
            out.append({"kind": kind, "categories": [str(c) for c in plot.categories] if kind not in ("scatter", "bubble") else [],
                        "series": series})
    except Exception:  # noqa: BLE001  (an odd chart part: the first plot as read above still stands)
        return out
    return out


def _title(slide, els: list[dict]) -> str:
    try:
        t = slide.shapes.title
        if t is not None and t.has_text_frame and t.text_frame.text.strip():
            return re.sub(r"\s+", " ", t.text_frame.text).strip()
    except Exception:  # noqa: BLE001
        pass
    tops = [e for e in els if e["kind"] == "text" and e["box"][1] < HGT * 0.22 and len(e["text"]) <= 140]
    if not tops:   # a centred cover or divider title: the largest short text, when it is set in title-sized type
        tops = [e for e in els if e["kind"] == "text" and len(e["text"]) <= 140 and max((p["px"] or 0) for p in e["paras"]) >= 40]
    if not tops:
        return ""
    best = max(tops, key=lambda e: (max((p["px"] or 0) for p in e["paras"]), -e["box"][1]))
    return re.sub(r"\s+", " ", best["text"]).strip()


def _layout_title(slide, sh_emu: int) -> str:
    """A title the layout carries as a plain text box ("目录" on a contents layout)."""
    try:
        for shp in slide.slide_layout.shapes:
            if shp.is_placeholder or not getattr(shp, "has_text_frame", False) or not shp.has_text_frame:
                continue
            t = shp.text_frame.text.strip()
            if t and len(t) <= 40 and shp.top is not None and shp.top < sh_emu * 0.25:
                return re.sub(r"\s+", " ", t)
    except Exception:  # noqa: BLE001
        return ""
    return ""


def _fonts(prs) -> list[str]:
    names = Counter()
    for slide in prs.slides:
        for sh in slide.shapes:
            if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font.name:
                            names[r.font.name] += 1
    return [n for n, _ in names.most_common(4)]


# ---------------------------------------------------------------- measure a picture

def measure(png: Path | bytes) -> dict:
    """Background, ink share, where the ink is (grid), palette and accent, margins and bands of one slide picture."""
    from PIL import Image
    im = Image.open(io.BytesIO(png) if isinstance(png, bytes) else png).convert("RGB")
    small = im.resize((192, 108), Image.BILINEAR)
    px = list(small.get_flattened_data() if hasattr(small, 'get_flattened_data') else small.getdata())
    w, h = small.size
    border = [px[i] for i in range(w)] + [px[(h - 1) * w + i] for i in range(w)] + [px[r * w] for r in range(h)] + [px[r * w + w - 1] for r in range(h)]
    bg = Counter(_q(c, 16) for c in border).most_common(1)[0][0]
    ink = [sum(abs(a - b) for a, b in zip(c, bg)) > 60 for c in px]
    gx, gy = GRID
    cw, ch = w / gx, h / gy
    grid = []
    for j in range(gy):
        row = []
        for i in range(gx):
            cells = [ink[y * w + x] for y in range(int(j * ch), int((j + 1) * ch)) for x in range(int(i * cw), int((i + 1) * cw))]
            row.append(sum(cells) / max(len(cells), 1) > 0.06)
        grid.append(row)
    cols = [any(ink[y * w + x] for y in range(h)) for x in range(w)]
    rows = [any(ink[y * w + x] for x in range(w)) for y in range(h)]
    left = next((x for x, v in enumerate(cols) if v), 0) / w
    right = 1 - (max((x for x, v in enumerate(cols) if v), default=w - 1) + 1) / w
    top = next((y for y, v in enumerate(rows) if v), 0) / h
    bottom = 1 - (max((y for y, v in enumerate(rows) if v), default=h - 1) + 1) / h
    bands, inband, gap = 0, False, 0
    for v in rows:
        if v and not inband:
            bands += 1 if gap >= 2 or bands == 0 else 0
            inband = True
            gap = 0
        elif not v:
            inband = False
            gap += 1
    pal: Counter = Counter()
    sums: dict = {}
    for c, k in zip(px, ink):
        if k:
            q = _q(c, 32)
            pal[q] += 1
            a = sums.setdefault(q, [0, 0, 0])
            a[0] += c[0]
            a[1] += c[1]
            a[2] += c[2]
    mean = {q: tuple(round(v / pal[q]) for v in sums[q]) for q in pal}
    total = max(sum(pal.values()), 1)
    palette = [(_hex(mean[c]), round(n / len(px), 4)) for c, n in pal.most_common(8)]
    accent = _accent(im)
    return {"bg": _hex(bg), "ink": round(sum(ink) / len(ink), 4), "grid": grid, "palette": palette, "accent": accent,
            "margins": [round(left, 3), round(right, 3), round(top, 3), round(bottom, 3)], "bands": bands,
            "hist": _hist(small)}


def _accent(im) -> str | None:
    """The brand colour: the commonest strongly saturated colour on a sharp copy (small red text blurs to pink when
    the picture is shrunk, so the shrunk copy is not used here)."""
    from PIL import Image
    big = im.resize((480, round(im.height * 480 / im.width)), Image.NEAREST)
    bins: Counter = Counter()
    sums: dict = {}
    for c in (big.get_flattened_data() if hasattr(big, 'get_flattened_data') else big.getdata()):
        hh, ss, vv = colorsys.rgb_to_hsv(*(x / 255 for x in c))
        if ss > 0.55 and vv > 0.35:
            q = _q(c, 32)
            bins[q] += 1
            a = sums.setdefault(q, [0, 0, 0])
            for k in range(3):
                a[k] += c[k]
    n = sum(bins.values())
    if not bins or n < big.width * big.height * 0.002:
        return None
    q, cnt = bins.most_common(1)[0]
    return _hex(tuple(round(v / cnt) for v in sums[q]))


def _q(c, step):
    return tuple(min(255, (v // step) * step + step // 2) for v in c)


def _hex(c) -> str:
    return "#{:02X}{:02X}{:02X}".format(*c)


def _hist(im) -> list[float]:
    """An 8 x 8 x 8 colour histogram, normalised."""
    counts = Counter((r // 32, g // 32, b // 32) for r, g, b in (im.get_flattened_data() if hasattr(im, 'get_flattened_data') else im.getdata()))
    n = sum(counts.values())
    return [counts.get((r, g, b), 0) / n for r in range(8) for g in range(8) for b in range(8)]


# ---------------------------------------------------------------- what kind of slide

def archetype(slide: dict, i: int, n: int) -> str:
    els = [e for e in slide["elements"] if not chrome(e)]
    kinds = Counter(e["kind"] for e in els)
    body = [e for e in els if e["kind"] == "text" and _plain(e["text"]) != _plain(slide["title"])]
    body_words = sum(len(WORD.findall(e["text"])) for e in body)
    pic_area = sum(e["box"][2] * e["box"][3] for e in els if e["kind"] == "picture") / (W * HGT)
    title = slide["title"]
    if i == n - 1 and (CLOSING.match(title or "") or (body_words <= 6 and any(CLOSING.match(e["text"]) for e in els if e["kind"] == "text"))):
        return "closing"
    if i == 0 and not kinds["table"] and not kinds["chart"] and body_words <= 60:
        return "cover"
    if kinds["line"] >= 6 and not kinds["table"] and not kinds["chart"]:
        return "drawing"    # a topology or flow drawn with lines: its labels mean nothing without the drawing
    if kinds["chart"]:
        return "chart"
    if kinds["table"]:
        return "table"
    if (AGENDA.search(title or "") and len(body) >= 1) or len(_numbered(body)) >= 3:
        return "agenda"
    if pic_area > 0.3 and body_words < 60:
        return "picture"
    if body_words <= 12:
        head = next((e for e in els if e["kind"] == "text" and _plain(e["text"]) == _plain(title)), None)
        if head is not None and head["box"][1] < HGT * 0.2 and max((p["px"] or 0) for p in head["paras"]) < 60:
            return "text"     # a content page that is still mostly empty, not a divider
        return "section"
    cards = _cards(body)
    if len(cards) >= 3:
        return "cards"
    return "text"


def _plain(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


FOOTER = re.compile(r"^\s*(page\s*\d+|security\s*level\s*:?.*|.*(proprietary|confidential|restricted\s*distribution|内部公开|秘密|机密).*)\s*$", re.I)
PAGE_NO = re.compile(r"^\s*\d{1,3}\s*$")


def chrome(e: dict) -> bool:
    """Page numbers, security labels and classification lines: the page's chrome, not its content."""
    if e["kind"] != "text":
        return False
    x, y, w, h = e["box"]
    small = all((p["px"] or 0) <= 30 for p in e["paras"])
    return (y > HGT * 0.88 and small and len(e["text"]) <= 80) or bool(FOOTER.match(e["text"]) and small) \
        or bool(PAGE_NO.match(e["text"]) and y > HGT * 0.85)


def _numbered(body: list[dict]) -> list[tuple[dict, dict]]:
    """(numeral box, the text beside it) for rows like "01 | Project overview"."""
    nums = [e for e in body if NUMERAL.match(e["text"])]
    out = []
    for n in nums:
        cy = n["box"][1] + n["box"][3] / 2
        beside = [e for e in body if e is not n and not NUMERAL.match(e["text"]) and e["box"][0] >= n["box"][0] + n["box"][2] * 0.5
                  and e["box"][1] <= cy <= e["box"][1] + e["box"][3]]
        if beside:
            out.append((n, min(beside, key=lambda e: e["box"][0])))
    return out


NUMERAL = re.compile(r"^\s*([一二三四五六七八九十]+|\d{1,2})\s*[、.)）]?\s*$")


def _cards(body: list[dict]) -> list[dict]:
    """Text boxes of a similar size side by side: a row of cards."""
    if len(body) < 3:
        return []
    rows: dict[int, list[dict]] = {}
    for e in body:
        rows.setdefault(round(e["box"][1] / 60), []).append(e)
    best = max(rows.values(), key=len)
    if len(best) < 3:
        return []
    ws = [e["box"][2] for e in best]
    return best if max(ws) <= 1.8 * min(ws) else []


# ---------------------------------------------------------------- rebuild in our schema

def _num(s: str):
    t = str(s).strip().replace(",", "").rstrip("%")
    try:
        return float(t) if "." in t else int(t)
    except ValueError:
        return None


def table_block(rows: list[list[str]], lim: dict | None = None) -> dict | None:
    """A table block. With lim=EXACT every row and column is kept and each cell stays the text it was
    (numeric columns are right aligned, never re-formatted)."""
    lim = lim or LIMITS
    if not rows or not any(c.strip() for r in rows for c in r):
        return None
    title = ""
    filled = [c for c in rows[0] if c.strip()]
    if len(rows) >= 3 and len(filled) == 1 and len(rows[0]) > 1:    # a merged title row over the table
        title, rows = filled[0].strip(), rows[1:]
    while rows and not any(c.strip() for c in rows[-1]) and any(any(c.strip() for c in r) for r in rows[1:-1]):
        rows = rows[:-1]                                            # trailing blank rows after real ones
    if len(rows) < 2:
        return None
    width = max(len(r) for r in rows)
    keep = [j for j in range(width) if any(j < len(r) and r[j].strip() for r in rows)][:lim["cols"]]
    head, body = rows[0], rows[1:lim["rows"] + 1]
    form = sum(1 for c in head if ":" in c or "：" in c or len(c) > 40) >= max(1, len([c for c in head if c.strip()]) // 2)
    if form:                                                         # label: value cells, no header row
        head, body = [""] * width, rows[:lim["rows"]]
    cols = []
    for k, j in enumerate(keep):
        vals = [r[j] for r in body if j < len(r) and r[j].strip()]
        numeric = bool(vals) and all(_num(v) is not None for v in vals)
        col = {"key": f"c{k}", "label": (head[j] if j < len(head) else "").strip()[:60 if not lim["exact"] else None]}
        if numeric and lim["exact"]:
            col["align"] = "right"
        elif numeric:
            col.update(format="num", decimals=max((len(str(v).split(".")[1]) if "." in str(v) else 0) for v in vals) if vals else 0)
        lens = [len(v) for v in vals] or [1]
        col["width"] = round(min(3.0, max(0.8, (sum(lens) / len(lens)) / 12)), 2)
        cols.append(col)
    out_rows = []
    for r in body:
        row = {}
        for k, j in enumerate(keep):
            v = r[j].strip() if j < len(r) else ""
            if lim["exact"]:
                row[f"c{k}"] = v
            else:
                row[f"c{k}"] = _num(v) if cols[k].get("format") == "num" and v else re.sub(r"\s+", " ", v)[:160]
        out_rows.append(row)
    b = {"type": "table", "columns": cols, "rows": out_rows}
    if title:
        b["title"] = title if lim["exact"] else title[:80]
    return b


def chart_block(c: dict, lim: dict | None = None) -> dict | None:
    lim = lim or LIMITS
    if lim["exact"] and c.get("plots"):
        return exact_chart_block(c)
    cats, series = c.get("categories") or [], c.get("series") or []
    if not cats or not series:
        return None
    kind = c["kind"] if c["kind"] in ("column", "hbar", "line", "area", "donut", "stacked") else "column"
    b = {"type": "chart", "chart": kind, "categories": cats[:15]}
    if len(series) == 1:
        b["values"] = series[0]["values"][:15]
    else:
        b["series"] = [{"name": s["name"], "values": s["values"][:15]} for s in series[:4]]
        b["legend"] = True
    if kind == "donut" and len(series) > 1:
        b["chart"] = "column"
    return b


ENGINE_CHART = {"column", "stacked", "stacked100", "hbar", "line", "area", "donut", "scatter", "bubble", "radar"}


def exact_chart_block(c: dict, theme: dict | None = None) -> dict | None:
    """Every plot, series and point of a PPTX chart as a native engine chart (no caps): a bar plot with a line
    plot becomes a combo, empty points stay empty (None), scatter keeps its x values. Returns None when the chart
    holds no data. With the deck's theme colours, each series keeps its colour (its own, else the theme accent
    the chart style gives it)."""
    plots = [p for p in c.get("plots") or [] if p.get("series")]
    if not plots:
        return None
    first = plots[0]
    if first["kind"] in ("scatter", "bubble"):
        s = first["series"][0]
        xs = s.get("x") or list(range(1, len(s["values"]) + 1))
        pts = [{"label": "", "x": x, "y": y} for x, y in zip(xs, s["values"]) if y is not None]
        if len(pts) < 2:
            return None
        b = {"type": "chart", "chart": "scatter", "points": pts}
    else:
        cats = first["categories"] or [str(i + 1) for i in range(len(first["series"][0]["values"]))]
        series = []
        for p in plots:
            for s in p["series"]:
                vals = (list(s["values"]) + [None] * len(cats))[:len(cats)]
                row = {"name": s["name"], "values": vals, "color": s.get("color")}
                if len(plots) > 1 and p is not first and p["kind"] in ("line", "area"):
                    row["type"] = "line"
                series.append(row)
        for i, row in enumerate(series):
            col = row.pop("color", None)
            if theme:
                col = theme.get(col[6:]) if col and col.startswith("theme:") else col
                col = col or theme.get(f"accent{i % 6 + 1}")
            if col and not col.startswith("theme:"):
                row["color"] = col
        kinds = {p["kind"] for p in plots}
        kind = "combo" if len(plots) > 1 and kinds & {"line", "area"} and kinds - {"line", "area"} else first["kind"]
        kind = kind if kind in ENGINE_CHART | {"combo"} else "column"
        if kind == "donut" and len(series) > 1:
            kind = "column"
        b = {"type": "chart", "chart": kind, "categories": cats}
        if len(series) == 1 and kind != "combo" and not series[0].get("color"):
            b["values"] = series[0]["values"]
            b["name"] = series[0]["name"]
        else:
            b["series"] = series
            b["legend"] = len(series) > 1
    if c.get("title"):
        b["title"] = c["title"]
    return b


def _clip(t: str, n: int) -> str:
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[:n - 3].rstrip() + "..."


def text_block(e: dict, lim: dict | None = None) -> dict:
    lim = lim or LIMITS
    paras = [p for p in e["paras"]]
    head = paras[0] if len(paras) >= 2 and paras[0]["bold"] and len(paras[0]["text"]) <= 40 else None
    items = [_clip(p["text"], lim["item_chars"]) for p in paras if p is not head][:lim["items"]]
    b = {"type": "bullets", "items": [{"text": t} for t in items]}
    if head:
        b["title"] = head["text"]
    return b


MIN_PICTURE = 0.06    # pictures smaller than this share of the page (logos, icons) are not carried over


def _data_uri(blob: bytes, max_w: int = 1600) -> str | None:
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(blob))
        im.load()
    except Exception:  # noqa: BLE001  (EMF, WMF and other formats a browser cannot show)
        return None
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGBA")
    if im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
    b = io.BytesIO()
    if im.mode == "RGBA":
        im.save(b, "PNG", optimize=True)
        return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()
    im.save(b, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def picture_block(src: str, alt: str) -> dict:
    """The person's own picture, shown whole; licence "own": it came from their deck and stays on their computer."""
    return {"type": "image", "src": src, "licence": "own", "alt": alt}


def rebuild_slide(slide: dict, arche: str, crop=None, lim: dict | None = None, picture=None) -> tuple[dict, list[str]]:
    """One spec slide from one original slide, and what was not carried over. `crop(box)` returns a data: URI of
    that part of the original's picture (used for drawings the engine cannot rebuild). `lim` is LIMITS (default)
    or EXACT (keep every word, cell, series and point). `picture(element)` returns the image src of a picture
    element (default: a data: URI of its own bytes), or None to leave it out."""
    lim = lim or LIMITS
    cut = None if lim["exact"] else 1
    notes = []
    els = [e for e in slide["elements"] if not chrome(e)]
    title = slide["title"] or ""
    body = [e for e in els if e["kind"] == "text" and _plain(e["text"]) != _plain(title)]
    body.sort(key=lambda e: (round(e["box"][1] / 80), e["box"][0]))
    pics = [e for e in els if e["kind"] == "picture"]
    big = sorted((e for e in pics if e["box"][2] * e["box"][3] / (W * HGT) >= MIN_PICTURE and e.get("blob")),
                 key=lambda e: -e["box"][2] * e["box"][3])[:lim["pictures"]]
    if len(pics) > len(big):
        notes.append(f"{len(pics) - len(big)} small picture(s) not copied (logos and icons)")
    if arche == "cover":
        sub = " ".join(e["text"].replace("\n", " ") for e in body)[:200 * (cut or 10 ** 6)]
        return {"layout": "cover", "title": title or sub[:80 * (cut or 10 ** 6)] or "Cover", "subtitle": sub if title else ""}, notes
    if arche == "closing":
        return {"layout": "closing", "title": title or "Thank you"}, notes
    if arche == "section":
        sub = " ".join(e["text"].replace("\n", " ") for e in body)[:160 * (cut or 10 ** 6)]
        return {"layout": "section", "title": title or sub or "Section", "subtitle": sub if title else ""}, notes
    if arche == "drawing":
        parts = [e for e in els if e["kind"] in ("text", "shape", "line", "picture") and not (e["kind"] == "text" and _plain(e["text"]) == _plain(title))]
        src = crop(_union([e["box"] for e in parts])) if crop and parts else None
        if src:
            notes.append("a drawing (lines and connectors): carried over as a picture of the original; its labels are not editable")
            return {"layout": "auto", "title": title or "(diagram)", "blocks": [picture_block(src, "drawing from the original")]}, notes
        legend = [e for e in body if len(e["text"]) > 30][:3]
        blocks = [text_block(e, lim) for e in legend] or [{"type": "text", "text": [title or "Diagram"]}]
        notes.append("a drawing (lines and connectors) in the original: not rebuilt; its longer notes are kept")
        return {"layout": "auto", "title": title or "(diagram)", "blocks": blocks}, notes
    if arche == "agenda" and len(_numbered(body)) >= 3:
        rows = sorted(_numbered(body), key=lambda t: t[0]["box"][1])
        items = [{"title": t["text"].replace("\n", " ")} for _, t in rows][:8 * (cut or 10 ** 6)]
        sl = {"layout": "agenda", "title": title or ("目录" if CJK.search(" ".join(i["title"] for i in items)) else "Contents"), "items": items}
        fills = [t.get("fill") for _, t in rows]
        odd = [i for i, f in enumerate(fills) if f and fills.count(f) == 1]
        if len(odd) == 1:
            sl["current"] = odd[0]   # the section this divider opens
        return sl, notes
    if arche == "agenda":
        low = [e for e in body if e["box"][1] > HGT * 0.72]
        lines = [p["text"] for e in body if e not in low for p in e["paras"] if not NUMERAL.match(p["text"])]
        if len(lines) == 1:   # "Contents" over one centred line: the divider of that part
            return {"layout": "section", "kicker": title, "title": lines[0]}, notes
        items: list[dict] = []
        for t in lines:
            latin = not CJK.search(t)
            if items and latin and CJK.search(items[-1]["title"]) and "text" not in items[-1]:
                items[-1]["text"] = t        # the English line under its Chinese heading
            else:
                items.append({"title": t})
        sl = {"layout": "agenda", "title": title, "items": items[:8 * (cut or 10 ** 6)]}
        if low:
            sl["subtitle"] = " ".join(p["text"] for e in low for p in e["paras"])[:160 * (cut or 10 ** 6)]
        return sl, notes
    units: list[tuple[list[float], dict]] = []
    exhibits = sorted((e for e in els if e["kind"] in ("table", "chart")),
                      key=lambda e: -(sum(len(r) for r in e["rows"]) if e["kind"] == "table" else len(e["chart"]["categories"]) + 1))
    if len(exhibits) > lim["exhibits"]:
        notes.append(f"{len(exhibits)} tables and charts on one slide: the {lim['exhibits']} largest kept")
        exhibits = exhibits[:lim["exhibits"]]
    for e in exhibits:
        b = table_block(e["rows"], lim) if e["kind"] == "table" else chart_block(e["chart"], lim)
        if b:
            units.append((e["box"], b))
            if e["kind"] == "table" and len(e["rows"]) - 1 > lim["rows"]:
                notes.append(f"table cut to {lim['rows']} of {len(e['rows']) - 1} rows")
        else:
            notes.append(f"an empty {e['kind']} (no cells or no data points): not carried over")
    diagram, used = layers(body, lim)
    if diagram:
        units.append(diagram)
        body = [e for e in body if id(e) not in used]
    texts = body[:MAX_TEXT_BLOCKS]
    if len(body) > MAX_TEXT_BLOCKS:   # many small boxes: their words go into one list
        rest = body[MAX_TEXT_BLOCKS - 1:]
        texts = body[:MAX_TEXT_BLOCKS - 1] + [{"kind": "text", "paras": [p for e in rest for p in e["paras"]][:10 * (cut or 10 ** 6)],
                                               "box": _union([e["box"] for e in rest])}]
        notes.append(f"{len(body)} text boxes merged into {MAX_TEXT_BLOCKS}")
    for e in texts:
        units.append((e["box"], text_block(e, lim)))
    for e in big:
        src = picture(e) if picture else _data_uri(e["blob"])
        if src:
            units.append((e["box"], picture_block(src, "picture from the original")))
            notes.append("a picture from the original is carried over (yours, kept on this computer)")
    if not units:
        return {"layout": "auto", "title": title or "(picture slide)", "blocks": [{"type": "text", "text": [title or "(picture slide)"]}]}, \
            notes + ["no text, table or chart on this slide: rebuilt as a title only"]
    units.sort(key=lambda u: (round(u[0][1] / 40), u[0][0]))
    units = merge_texts(units, lim)
    lay, blocks = arrange(units)
    if arche == "cards" and lay == "auto" and 3 <= len(blocks) <= 4 and all(b["type"] == "bullets" for b in blocks):
        lay = "columns"
    return {"layout": lay, "title": title or "(untitled)", "blocks": blocks}, notes


MAX_UNITS = 5


def merge_texts(units: list[tuple[list[float], dict]], lim: dict | None = None) -> list[tuple[list[float], dict]]:
    """Short text boxes one under another in the same column become one list; past MAX_UNITS blocks the
    smallest lists join their neighbour. Every block costs a frame and a gap, which a dense original never paid."""
    def items_of(b):
        return ([{"text": b["title"]}] if b.get("title") else []) + list(b.get("items") or [])

    def join(a, b):
        (ba, xa), (bb, xb) = a, b
        out = {"type": "bullets", "items": (items_of(xa) + items_of(xb))[:(lim or LIMITS)["items"] + 2]}
        return (_union([ba, bb]), out)
    merged: list[tuple[list[float], dict]] = []
    for u in units:
        if merged and u[1]["type"] == "bullets" and merged[-1][1]["type"] == "bullets":
            (pb, prev), (b, cur) = merged[-1], u
            same_col = _overlap(pb[0], pb[0] + pb[2], b[0], b[0] + b[2]) >= 0.4
            if same_col and (len(items_of(cur)) <= 2 or len(items_of(prev)) <= 2) and len(items_of(prev)) + len(items_of(cur)) <= 12:
                merged[-1] = join(merged[-1], u)
                continue
        merged.append(u)
    while len(merged) > MAX_UNITS:
        idx = [i for i, u in enumerate(merged) if u[1]["type"] == "bullets"]
        if len(idx) < 2:
            break
        k = min(idx[1:], key=lambda i: len(items_of(merged[i][1])))
        j = max(i for i in idx if i < k)
        merged[j] = join(merged[j], merged[k])
        del merged[k]
    return merged


def _union(boxes: list[list[float]]) -> list[float]:
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[0] + b[2] for b in boxes)
    y1 = max(b[1] + b[3] for b in boxes)
    return [x0, y0, x1 - x0, y1 - y0]


def layers(body: list[dict], lim: dict | None = None) -> tuple[tuple[list[float], dict] | None, set]:
    """Rows of short labelled boxes (an architecture stack, a component map) become a layers diagram:
    each row's leftmost box is its label when it stands apart, the rest are its items."""
    short = [e for e in body if len(e["text"]) <= 40 and "\n" not in e["text"].strip()]
    if len(short) < 5:
        return None, set()
    rows: list[list[dict]] = []
    for e in sorted(short, key=lambda e: e["box"][1] + e["box"][3] / 2):
        cy = e["box"][1] + e["box"][3] / 2
        if rows and abs(cy - (rows[-1][0]["box"][1] + rows[-1][0]["box"][3] / 2)) <= 36:
            rows[-1].append(e)
        else:
            rows.append([e])
    rows = [sorted(r, key=lambda e: e["box"][0]) for r in rows]
    multi = [r for r in rows if len(r) >= 2]
    if len(rows) < 2 or len(multi) < max(2, len(rows) * 0.6):
        return None, set()
    lefts = [r[0]["box"][0] for r in multi]
    label_col = max(lefts) - min(lefts) < 80 and all(r[1]["box"][0] - (r[0]["box"][0] + r[0]["box"][2]) > 10 for r in multi)
    lim = lim or LIMITS
    out = []
    rows = rows[:lim["layers"]]
    for r in rows:
        chips = r[1:] if label_col and len(r) >= 2 else r
        out.append({"label": _clip(r[0]["text"], lim["chip_chars"]) if label_col and len(r) >= 2 else "",
                    "items": [_clip(e["text"], lim["chip_chars"]) for e in chips][:lim["chips"]]})
    used = {id(e) for r in rows for e in r}
    return (_union([e["box"] for r in rows for e in r]), {"type": "diagram", "diagram": "layers", "layers": out}), used


def _overlap(a0, a1, b0, b1) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0)) / max(min(a1 - a0, b1 - b0), 1)


def arrange(units: list[tuple[list[float], dict]]) -> tuple[str, list[dict]]:
    """The layout that keeps the original's arrangement: one above another (stack), side by side (split or
    columns, widths kept), or side-by-side columns of stacks (panels). Blocks keep the page's reading order."""
    blocks = [b for _, b in units]
    if len(units) == 1:
        return "auto", blocks
    xs = [(b[0], b[0] + b[2]) for b, _ in units]
    ys = [(b[1], b[1] + b[3]) for b, _ in units]
    n = len(units)
    vert = all(_overlap(*xs[i], *xs[j]) >= 0.4 for i in range(n) for j in range(i + 1, n))
    horiz = all(_overlap(*ys[i], *ys[j]) >= 0.4 and _overlap(*xs[i], *xs[j]) < 0.2 for i in range(n) for j in range(i + 1, n))
    if vert:   # the order is the original's; heights are the engine's (its type is larger than a 9 pt original)
        return "stack", blocks
    if horiz:
        order = sorted(units, key=lambda u: u[0][0])
        for (b, blk) in order:
            blk["weight"] = round(max(b[2], 120) / W * 10, 2)
        out = [blk for _, blk in order]
        return ("split" if n == 2 else "columns" if n <= 4 else "grid"), out
    parent = list(range(n))   # columns: units that overlap in x share a column

    def find(k):
        while parent[k] != k:
            k = parent[k]
        return k
    for i in range(n):
        for j in range(i + 1, n):
            if _overlap(*xs[i], *xs[j]) >= 0.4:
                parent[find(i)] = find(j)
    cols: dict[int, list[int]] = {}
    for k in range(n):
        cols.setdefault(find(k), []).append(k)
    if len(cols) < 2 or len(cols) > 3:
        return "auto", blocks
    ordered = sorted(cols.values(), key=lambda ks: min(xs[k][0] for k in ks))
    out = []
    for c, ks in enumerate(ordered):
        width = max(xs[k][1] for k in ks) - min(xs[k][0] for k in ks)
        for m, k in enumerate(sorted(ks, key=lambda k: ys[k][0])):
            blk = units[k][1]
            blk["col"] = c
            if m == 0:
                blk["col_weight"] = round(max(width, 120) / W * 10, 2)
            out.append(blk)
    return "panels", out


SPLIT_RULES = {"overflow", "out_of_bounds", "offslide", "min_font"}


def _halves(sl: dict) -> list[dict] | None:
    blocks = [{k: v for k, v in b.items() if k not in ("col", "col_weight", "weight")} for b in sl.get("blocks") or []]
    if len(blocks) >= 2:
        h = (len(blocks) + 1) // 2
        parts = [blocks[:h], blocks[h:]]
    elif blocks and blocks[0]["type"] == "table" and len(blocks[0].get("rows") or []) > 4:
        t, rows = blocks[0], blocks[0]["rows"]
        h = (len(rows) + 1) // 2
        parts = [[{**t, "rows": rows[:h]}], [{**t, "rows": rows[h:]}]]
    elif blocks and blocks[0]["type"] == "bullets" and len(blocks[0].get("items") or []) > 3:
        b, items = blocks[0], blocks[0]["items"]
        h = (len(items) + 1) // 2
        parts = [[{**b, "items": items[:h]}], [{"type": "bullets", "items": items[h:]}]]
    else:
        return None
    t = sl.get("title") or ""
    return [{**sl, "layout": "auto", "blocks": parts[0]},
            {**sl, "layout": "auto", "title": t + (" (续)" if CJK.search(t) else " (continued)"), "blocks": parts[1]}]


def split_overflows(spec: dict, report: dict, info: list[dict]) -> tuple[dict, list[list[int]]]:
    """Slides the checker found too full (overflow, off the slide, under the 14px floor) are split in two.
    Returns the new spec and, per original slide, the rebuilt slide indexes that carry it."""
    bad = {s["i"] for s in report.get("slides") or [] if any(x["severity"] == "fail" and x["rule"] in SPLIT_RULES for x in s.get("issues") or [])}
    slides, where = [], []
    for i, sl in enumerate(spec["slides"]):
        parts = _halves(sl) if i in bad and sl.get("blocks") else None
        start = len(slides)
        slides.extend(parts or [sl])
        where.append(list(range(start, len(slides))))
    return {**spec, "slides": slides}, where


def pick_pack(lang: str, accent: str | None) -> str:
    if accent:
        r, g, b = (int(accent[i:i + 2], 16) for i in (1, 3, 5))
        hh, _, ss = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        if ss > 0.4 and (hh < 0.04 or hh > 0.94):
            return "huawei-review"
    return "consult"


def rebuild(deck: dict, measures: list[dict] | None = None, pack: str | None = None, crops=None) -> tuple[dict, list[dict]]:
    n = len(deck["slides"])
    accents = Counter(m["accent"] for m in measures or [] if m.get("accent"))
    accent = title_colour(deck) or (accents.most_common(1)[0][0] if accents else None)
    slides, info = [], []
    for i, s in enumerate(deck["slides"]):
        a = archetype(s, i, n)
        sl, notes = rebuild_slide(s, a, (lambda box, i=i: crops(i, box)) if crops else None)
        slides.append(sl)
        info.append({"n": s["n"], "archetype": a, "notes": notes})
    content = sorted(s["words"] for s, inf in zip(deck["slides"], info) if inf["archetype"] not in ("cover", "section", "closing", "agenda"))
    wordy = bool(content) and content[len(content) // 2] > 120      # a dense original: tighter gaps, same type floor
    style = {"pack": pack or pick_pack(deck["lang"], accent), "density": "packed" if wordy else "dense"}
    if accent:
        style["accent"] = accent
    first = next((s["title"] for s in deck["slides"] if s["title"]), "")
    meta = {"title": first[:120], "lang": deck["lang"]}
    if info and info[0]["archetype"] == "cover":
        cover = deck["slides"][0]
        pics = sum(e["box"][2] * e["box"][3] for e in cover["elements"] if e["kind"] == "picture") / (W * HGT)
        if max(pics, cover.get("backdrop") or 0) > 0.3:
            meta["cover_photo"] = True    # the pack's own photo stands in for the original's: its picture is not copied
    spec = {"kind": "deck", "meta": meta, "style": style, "slides": slides}
    return spec, info


# ---------------------------------------------------------------- compare

def similarity(orig: dict, gen: dict, slide: dict, spec_slide: dict) -> dict:
    """Scores 0 to 100 for one slide: layout, structure, words, colour, and the weighted overall."""
    a, b = orig["grid"], gen["grid"]
    layout = _soft_iou(a, b)
    structure = _structure_score(slide, spec_slide)
    ow = Counter(w.lower() for e in slide["elements"] for w in WORD.findall(e.get("text", "")))
    gw = Counter(w.lower() for w in WORD.findall(_spec_text(spec_slide)))
    words = sum(min(c, gw[w]) for w, c in ow.items()) / sum(ow.values()) if ow else 1.0
    colour = sum(min(x, y) for x, y in zip(orig["hist"], gen["hist"]))
    overall = 0.35 * layout + 0.25 * structure + 0.25 * words + 0.15 * colour
    return {k: round(v * 100, 1) for k, v in (("layout", layout), ("structure", structure), ("words", words),
                                               ("colour", colour), ("overall", overall))}


def _structure_score(slide: dict, spec_slide: dict) -> float:
    """Same kinds of content: as many tables and charts, the pictures (never copied, so they count against),
    text where the original has text. Text boxes are not counted one by one: grouping twelve small boxes into
    one diagram keeps the slide's structure."""
    els = [e for e in slide["elements"] if not chrome(e)]
    ok = Counter(e["kind"] for e in els)
    blocks = spec_slide.get("blocks") or []
    gk = Counter(b["type"] for b in blocks)
    parts = []
    for k in ("table", "chart"):
        if ok[k] or gk[k]:
            parts.append(min(ok[k], gk[k]) / max(ok[k], gk[k]))
    big = sum(1 for e in els if e["kind"] == "picture" and e["box"][2] * e["box"][3] / (W * HGT) >= MIN_PICTURE)
    if big or gk["image"]:
        parts.append(min(big, gk["image"]) / max(big, gk["image"]) if max(big, gk["image"]) else 1.0)
    has_text = bool(ok["text"])
    gen_text = bool(gk["bullets"] or gk["text"] or gk["diagram"] or gk["callout"]) or spec_slide.get("layout") in ("cover", "section", "closing", "agenda")
    parts.append(1.0 if has_text == gen_text else 0.0)
    return sum(parts) / len(parts)


def _soft_iou(a, b) -> float:
    def dil(g):
        h, w = len(g), len(g[0])
        return [[any(g[y][x] for y in range(max(0, j - 1), min(h, j + 2)) for x in range(max(0, i - 1), min(w, i + 2)))
                 for i in range(w)] for j in range(h)]
    da, db = dil(a), dil(b)
    na = sum(map(sum, a))
    nb = sum(map(sum, b))
    if not na and not nb:
        return 1.0
    hit = sum(a[j][i] and db[j][i] for j in range(len(a)) for i in range(len(a[0]))) + \
        sum(b[j][i] and da[j][i] for j in range(len(b)) for i in range(len(b[0])))
    return hit / (na + nb)


def _spec_text(obj) -> str:
    if isinstance(obj, dict):
        return " ".join(_spec_text(v) for k, v in obj.items() if k not in ("layout", "type", "chart", "format", "key", "width", "decimals"))
    if isinstance(obj, list):
        return " ".join(_spec_text(v) for v in obj)
    return str(obj) if isinstance(obj, (str, int, float)) and not isinstance(obj, bool) else ""


# ---------------------------------------------------------------- the whole run

def originals(src: Path, out: Path, limit: int) -> int:
    from . import refs
    if src.suffix.lower() == ".pdf":
        from .. import pdfread
        return pdfread.save_pages(src, out, width=1280, limit=limit)
    return refs.render_pptx(src, out, limit)


def run(src: Path, out: Path, pack: str | None = None, limit: int = 40, base_dir=None, stage=None, name: str | None = None) -> dict:
    """Read, rebuild, render, compare. Writes out/{original,rebuilt}/NN.png, spec.json, report.json, report.html,
    and deck.json (the structure, no words). `stage(key, state, detail)` reports progress: read, render, compare."""
    stage = stage or (lambda *a, **k: None)
    src, out = Path(src), Path(out)
    if src.suffix.lower() != ".pptx":
        raise LearnError(f"{src.name}: learning reads PPTX structure; export the deck as .pptx")
    stage("read", "running", "shapes, words, tables and charts of every slide")
    deck = read_pptx(src)
    deck["slides"] = deck["slides"][:limit]
    n_orig = originals(src, out / "original", len(deck["slides"]))
    stage("read", "done", f"{len(deck['slides'])} slides, {n_orig} pictures of the original"
          + ("" if n_orig else ": no PowerPoint or LibreOffice here, so layout and colour are not scored"))
    stage("render", "running", "rebuilding with deck-engine, splitting slides that do not fit")
    orig_m = [measure(out / "original" / f"{i + 1:02d}.png") if (out / "original" / f"{i + 1:02d}.png").is_file() else None
              for i in range(len(deck["slides"]))]
    def crop(i, box):
        p = out / "original" / f"{i + 1:02d}.png"
        if not p.is_file():
            return None
        from PIL import Image
        im = Image.open(p).convert("RGB")
        k = im.width / W
        pad = 12
        x0, y0 = max(0, int((box[0] - pad) * k)), max(0, int((box[1] - pad) * k))
        x1, y1 = min(im.width, int((box[0] + box[2] + pad) * k)), min(im.height, int((box[1] + box[3] + pad) * k))
        if x1 - x0 < 40 or y1 - y0 < 40:
            return None
        b = io.BytesIO()
        im.crop((x0, y0, x1, y1)).save(b, "PNG", optimize=True)
        return _data_uri(b.getvalue())
    spec, info = rebuild(deck, [m for m in orig_m if m], pack, crop)
    first = engine.render(spec, formats=("html",), base_dir=base_dir)["report"]
    spec, where = split_overflows(spec, first, info)
    res = engine.render(spec, formats=("png", "pptx"), out_dir=out / "rebuilt", base_dir=base_dir)
    rep = res["report"]
    stage("render", "done", f"{len(spec['slides'])} rebuilt slides, {rep.get('fails', 0)} governance fail(s)")
    stage("compare", "running")
    gov = {s["i"]: s for s in rep.get("slides") or []}
    rows = []
    for i, (s, inf) in enumerate(zip(deck["slides"], info)):
        k = where[i][0]
        sl = spec["slides"][k]
        if len(where[i]) > 1:
            inf["notes"].append(f"too dense for one rebuilt slide at the 14px floor: split into {len(where[i])}")
        g = out / "rebuilt" / "slides" / f"{k + 1:02d}.png"
        issues = [x for k2 in where[i] for x in gov.get(k2, {}).get("issues") or []]
        row = {**inf, "title": s["title"][:120], "words": s["words"], "rebuilt": [k2 + 1 for k2 in where[i]],
               "elements": dict(Counter(e["kind"] for e in s["elements"] if e["kind"] != "line")),
               "governance": {"score": gov.get(k, {}).get("score"), "fails": sum(1 for x in issues if x["severity"] == "fail"),
                              "issues": [f"{x['rule']}: {x['msg']}" for x in issues][:6]}}
        if orig_m[i] and g.is_file():
            gm = measure(g)
            whole = {**sl, "blocks": [b for k2 in where[i] for b in spec["slides"][k2].get("blocks") or []]} if len(where[i]) > 1 else sl
            row["scores"] = similarity(orig_m[i], gm, s, whole)   # picture: the first part; words and structure: all parts
            row["measured"] = {"original": _public_measure(orig_m[i]), "rebuilt": _public_measure(gm)}
        rows.append(row)
    scored = [r["scores"]["overall"] for r in rows if r.get("scores")]
    report = {"source": name or src.name, "slides": len(rows), "pictures": n_orig, "lang": deck["lang"], "fonts": deck["fonts"],
              "style": spec["style"], "overall": round(sum(scored) / len(scored), 1) if scored else None,
              "by": {k: round(sum(r["scores"][k] for r in rows if r.get("scores")) / max(len(scored), 1), 1)
                     for k in ("layout", "structure", "words", "colour")},
              "governance": {"score": rep.get("score"), "fails": rep.get("fails"), "warns": rep.get("warns")},
              "archetypes": dict(Counter(r["archetype"] for r in rows)), "rows": rows}
    (out / "spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "deck.json").write_text(json.dumps(_structure(deck, orig_m, info), ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "report.html").write_text(report_html(report, out), encoding="utf-8")
    stage("compare", "done", f"overall similarity {report['overall']}")
    return report


def _public_measure(m: dict) -> dict:
    return {k: m[k] for k in ("bg", "ink", "accent", "margins", "bands")} | {"palette": [c for c, _ in m["palette"][:5]]}


# ---------------------------------------------------------------- the report a person reads

def _thumb(p: Path, w: int = 560) -> str:
    from PIL import Image
    if not p.is_file():
        return ""
    im = Image.open(p).convert("RGB")
    im = im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=78)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def report_html(rep: dict, out: Path) -> str:
    """One self-contained page: original next to rebuilt, scores and what was not carried over."""
    def bar(v):
        v = v or 0
        tone = "#15803D" if v >= 75 else ("#B45309" if v >= 55 else "#B91C1C")
        return f'<span class="b"><span style="width:{v:.0f}%;background:{tone}"></span></span><b>{v:.0f}</b>'
    rows = []
    for r in rep["rows"]:
        n = r["n"]
        sc = r.get("scores") or {}
        notes = "".join(f"<li>{H.escape(x)}</li>" for x in r["notes"] + r["governance"]["issues"][:3])
        rows.append(f"""<section><h2>{n}. {H.escape(r['title'] or '(no title)')} <small>{r['archetype']}</small></h2>
<div class="pair"><figure><img src="{_thumb(out / 'original' / f'{n:02d}.png')}" alt="original {n}"><figcaption>Original</figcaption></figure>
<figure>{''.join(f'<img src="{_thumb(out / "rebuilt" / "slides" / f"{k:02d}.png")}" alt="rebuilt {k}">' for k in r.get("rebuilt") or [n])}<figcaption>Rebuilt by deck-engine{" (" + str(len(r.get("rebuilt") or [])) + " slides)" if len(r.get("rebuilt") or []) > 1 else ""}</figcaption></figure>
<div class="sc"><div>Overall {bar(sc.get('overall'))}</div><div>Layout {bar(sc.get('layout'))}</div><div>Structure {bar(sc.get('structure'))}</div>
<div>Words {bar(sc.get('words'))}</div><div>Colour {bar(sc.get('colour'))}</div>
<div class="g">Governance: score {r['governance']['score']}, {r['governance']['fails']} fail(s)</div><ul>{notes}</ul></div></div></section>""")
    by = rep["by"]
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Learn and compare: {H.escape(rep['source'])}</title><style>
:root{{--bg:#F6F7F9;--panel:#fff;--ink:#111827;--muted:#6B7280;--line:#E3E6EA}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0B0D10;--panel:#13161B;--ink:#F3F4F6;--muted:#8B93A0;--line:#262B33}}}}
body{{margin:0;background:var(--bg);color:var(--ink);font:14px/22px system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif}}
main{{max-width:1280px;margin:0 auto;padding:24px 16px}}h1{{font-size:20px;margin:0 0 4px}}.lead{{color:var(--muted);margin:0 0 16px}}
.kpi{{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 20px}}.kpi div{{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:8px 12px}}
.kpi b{{display:block;font-size:20px}}section{{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin:0 0 14px}}
h2{{font-size:15px;margin:0 0 10px}}h2 small{{color:var(--muted);font-weight:500;margin-left:6px}}
.pair{{display:grid;grid-template-columns:1fr 1fr 240px;gap:12px;align-items:start}}figure{{margin:0}}img{{width:100%;border:1px solid var(--line);border-radius:4px;display:block}}
figcaption{{color:var(--muted);font-size:12px}}.sc div{{display:grid;grid-template-columns:72px 1fr 32px;gap:6px;align-items:center;font-size:12px}}
.b{{height:6px;background:var(--line);border-radius:3px;overflow:hidden}}.b span{{display:block;height:100%}}.g{{display:block!important;margin-top:6px;color:var(--muted)}}
ul{{margin:6px 0 0;padding-left:16px;font-size:12px;color:var(--muted)}}
@media (max-width:900px){{.pair{{grid-template-columns:1fr}}}}</style></head><body><main>
<h1>Original against rebuilt: {H.escape(rep['source'])}</h1>
<p class="lead">Rebuilt with deck-engine only (no model). Pictures, logos and screenshots are not copied; tables and charts are native. Private: this page shows the original slides; do not publish it.</p>
<div class="kpi"><div><b>{rep['overall']}</b>overall similarity</div><div><b>{by['layout']}</b>layout</div><div><b>{by['structure']}</b>structure</div>
<div><b>{by['words']}</b>words</div><div><b>{by['colour']}</b>colour</div><div><b>{rep['governance']['fails']}</b>governance fails</div>
<div><b>{rep['slides']}</b>slides, pack {H.escape(rep['style']['pack'])}</div></div>
{''.join(rows)}</main></body></html>"""


# ---------------------------------------------------------------- what can be shared: the structure

def _structure(deck: dict, measures: list[dict | None], info: list[dict]) -> dict:
    """The deck with no words and no numbers: per slide, the archetype, element kinds and boxes, type sizes,
    table and chart shapes, measured anatomy. This is what a skill carries."""
    slides = []
    for s, m, inf in zip(deck["slides"], measures, info):
        els = []
        for e in s["elements"]:
            if e["kind"] == "line":
                continue
            x = {"kind": e["kind"], "box": [round(v / d, 3) for v, d in zip(e["box"], (W, HGT, W, HGT))]}
            if e["kind"] == "text":
                x["px"] = [p["px"] for p in e["paras"]][:6]
                x["lines"] = len(e["paras"])
                x["chars"] = len(e["text"])
            if e["kind"] == "table":
                x["shape"] = [len(e["rows"]), max((len(r) for r in e["rows"]), default=0)]
            if e["kind"] == "chart":
                x["chart"] = e["chart"]["kind"]
                x["shape"] = [len(e["chart"]["series"]), len(e["chart"]["categories"])]
            if e.get("fill"):
                x["fill"] = e["fill"]
            els.append(x)
        slides.append({"n": s["n"], "archetype": inf["archetype"], "words": s["words"], "elements": els,
                       "measured": _public_measure(m) if m else None})
    return {"lang": deck["lang"], "fonts": deck["fonts"], "slides": slides}


SKILL_MD = """---
name: {name}
description: Slide patterns learned from {slides} slides of one reference deck ({lang}). Use with deck-engine to build decks that look and flow like it: same slide types, element placement, density, palette and type sizes. Carries no words and no numbers from the original.
---

# {title}

Learned by `deck_engine rebuild` from one reference deck, with no model. This skill holds the structure
only: what kind of slide comes where, where the elements sit (boxes as fractions of the page), how dense
the pages are, the palette and the fonts. It holds none of the original's words or numbers.

## How to use it with deck-engine

1. Style: `{{"pack": "{pack}", "accent": "{accent}", "density": "dense"}}`. Fonts in the original: {fonts}.
2. Flow: the original runs {flow}.
3. Per slide type, build the matching layout (see `patterns.json` for every slide's elements):
{types}
4. Density: about {words} words a slide; ink covers {ink}% of the page; {bands} horizontal bands.
5. Write your own claims and bind your own data; render and check with deck-engine (`/check`) as usual.

## Files

- `patterns.json`: per slide, the archetype, element kinds with boxes, type sizes, table and chart shapes,
  measured anatomy (ink, margins, bands, palette).
- `style.json`: pack, accent, palette, fonts, language.
"""

LAYOUT_OF = {"drawing": "diagram (process, cycle or layers) or your own CC0 picture", "cover": "cover", "section": "section", "agenda": "agenda", "closing": "closing", "table": "table (or auto with a table and notes)",
             "chart": "chart_drivers or exhibits", "cards": "columns (3 to 4 bullets blocks)", "text": "auto with bullets",
             "picture": "spotlight (your own CC0 picture) or statement"}


# Names safe to leave the machine. Anything else (a project name used as a font) becomes "custom".
COMMON_FONTS = {n.lower() for n in (
    "Arial", "Calibri", "Cambria", "Candara", "Consolas", "Constantia", "Corbel", "Courier New",
    "DengXian", "FangSong", "FangSong_GB2312", "Georgia", "Inter", "KaiTi", "KaiTi_GB2312",
    "Malgun Gothic", "Microsoft JhengHei", "Microsoft YaHei", "Noto Sans", "Noto Sans SC",
    "Noto Serif", "Noto Serif SC", "PingFang SC", "Segoe UI", "SimHei", "SimSun", "Source Han Sans",
    "Source Han Sans SC", "Source Han Serif", "STHeiti", "STSong", "Tahoma", "Times New Roman",
    "Trebuchet MS", "Verdana", "Aptos", "Aptos Display",
)}


def share_font(name: str) -> str:
    n = str(name or "").strip()
    return n if n.lower() in COMMON_FONTS else "custom"


def share_fonts(names) -> list[str]:
    out = []
    for n in names or []:
        s = share_font(n)
        if s not in out:
            out.append(s)
    return out or ["custom"]


def skill_md(name: str, slides: list[dict], style: dict) -> str:
    """SKILL.md from the skill's own JSON: export writes it and the gate regenerates it, so a hand-edited one is refused."""
    ms = [s["measured"] for s in slides if s.get("measured")]
    kinds = Counter(s["archetype"] for s in slides)
    flow = ", ".join(s["archetype"] for s in slides[:14]) + (" ..." if len(slides) > 14 else "")
    words = [s["words"] for s in slides if s["archetype"] not in ("cover", "section", "closing")]
    types = "\n".join(f"   - {k} ({v} slide(s)): {LAYOUT_OF.get(k, 'auto')}" for k, v in kinds.most_common())
    return SKILL_MD.format(
        name=name, title=name.replace("-", " ").capitalize(), slides=len(slides), lang=style.get("lang"), pack=style.get("pack"),
        accent=style.get("accent") or "pack default", fonts=", ".join(style.get("fonts") or []) or "not stated", flow=flow, types=types,
        words=round(sum(words) / len(words)) if words else 0,
        ink=round(100 * sum(m["ink"] for m in ms) / len(ms)) if ms else 0,
        bands=round(sum(m["bands"] for m in ms) / len(ms)) if ms else 0)


def export_skill(learn_dir: Path, out: Path, name: str) -> Path:
    """A shareable skill folder from a learn run: SKILL.md, patterns.json, style.json. No words, no numbers."""
    learn_dir, out = Path(learn_dir), Path(out)
    rep = json.loads((learn_dir / "report.json").read_text(encoding="utf-8"))
    deck = json.loads((learn_dir / "deck.json").read_text(encoding="utf-8"))
    name = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")[:48] or "learned-deck"
    out.mkdir(parents=True, exist_ok=True)
    ms = [s["measured"] for s in deck["slides"] if s.get("measured")]
    pal = Counter(c for m in ms for c in m["palette"][:3])
    fonts = share_fonts(deck["fonts"])
    style = {"pack": rep["style"]["pack"], "accent": rep["style"].get("accent"), "density": "dense", "lang": deck["lang"],
             "fonts": fonts, "palette": [c for c, _ in pal.most_common(6)]}
    (out / "patterns.json").write_text(json.dumps({"slides": deck["slides"]}, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "style.json").write_text(json.dumps(style, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "SKILL.md").write_text(skill_md(name, deck["slides"], style), encoding="utf-8")
    return out


SKILL_FILES = {"SKILL.md", "patterns.json", "style.json"}
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
# The gate: every key a skill may carry, and for every text value the only values it may take. A word, a
# number written as text, a name or a picture matches none of them. Label enums come from the classifier
# (studio/classify.py) and are listed here so the gate does not depend on it.
LABELS = {"quality": ("high", "mid", "low"), "style": ("huawei", "other"), "density": ("low", "mid", "high")}
SKILL_KEYS = {"slides", "n", "archetype", "words", "elements", "measured", "kind", "box", "px", "lines", "chars", "shape",
              "chart", "fill", "bg", "ink", "accent", "margins", "bands", "palette", "pack", "density", "lang", "fonts",
              "labels", "quality", "style", "score"}
_ENUM = {"kind": {"text", "table", "chart", "picture", "shape", "line"},
         "archetype": {"cover", "section", "agenda", "table", "chart", "cards", "text", "picture", "closing", "drawing"},
         "chart": set(CHARTS.values()) | {"column"}, "lang": {"zh", "en"},
         "density": {"airy", "standard", "dense", "packed"} | set(LABELS["density"]),
         "quality": set(LABELS["quality"]), "style": set(LABELS["style"])}
_PACK = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_PACKS = {p.stem for p in (Path(__file__).resolve().parent.parent / "packs").glob("*.json")}
# A font name: at most 48 characters and 6 words, no run of 5 digits (an ID or a phone number is not a font).
_FONT = re.compile(r"^(?!\d+$)(?!.*\d{5})(?!(?:\S+\s+){6})[\w .+\-]{1,48}$")
# Where each key may sit. A key in the wrong place (a font list inside a slide, a pack inside labels) is refused,
# and so is a dict or a nested list where a value belongs, so nothing rides along at a depth no one reads.
_AT = {"patterns": {"slides"}, "slide": {"n", "archetype", "words", "elements", "measured", "labels"},
       "element": {"kind", "box", "px", "lines", "chars", "shape", "chart", "fill"},
       "measured": {"bg", "ink", "accent", "margins", "bands", "palette"},
       "labels": {"quality", "style", "density", "score"},
       "style": {"pack", "accent", "density", "lang", "fonts", "palette"}}
_CHILD = {"slides": "slide", "elements": "element", "measured": "measured", "labels": "labels"}
_MAX_LIST = {"slides": 80, "elements": 300, "fonts": 12}   # any other value list: at most 8 items
_LISTS = {"box", "px", "shape", "margins", "palette", "fonts"}   # the only keys whose value is a list
_SKILL_NAME = re.compile(r"^name: ([a-z0-9][a-z0-9-]{0,47})$", re.M)
MAX_NUMBER = 100000   # geometry, counts, sizes and scores; a figure past this is content, not structure


def _value_ok(key: str, v: str) -> bool:
    if key in _ENUM:
        return v in _ENUM[key]
    if key in ("fill", "bg", "accent", "palette"):
        return bool(HEX.match(v))
    if key == "pack":
        return bool(_PACK.match(v)) and v in _PACKS
    if key == "fonts":
        return bool(_FONT.match(v))
    return False


def check_skill(skill: Path, learn_dir: Path | None = None) -> list[str]:
    """Problems that would make a skill unsafe to share. A skill may hold geometry, counts, colours, fonts,
    slide-type names and label enums, and nothing else: an unknown key, any other text in its JSON, a number past
    MAX_NUMBER or a picture is refused, and SKILL.md must be exactly the one its JSON generates."""
    skill = Path(skill)
    problems = []
    names = {p.name for p in skill.iterdir()} if skill.is_dir() else set()
    if names - SKILL_FILES:
        problems.append(f"files a skill does not carry: {sorted(names - SKILL_FILES)}")
    for f in ("SKILL.md", "patterns.json", "style.json"):
        if f not in names:
            problems.append(f"missing {f}")
    objs: dict = {}
    for f in ("patterns.json", "style.json"):
        if f not in names:
            continue
        raw = (skill / f).read_text(encoding="utf-8")
        if "data:image" in raw or "base64" in raw:
            problems.append(f"{f}: a picture is in the skill")
        try:
            obj = json.loads(raw)
        except ValueError:
            problems.append(f"{f}: not JSON")
            continue
        objs[f] = obj
        bad: list[str] = []
        keys: set = set()
        nums: list = []

        def node(o, at):
            if not isinstance(o, dict):
                bad.append(f"{at}={str(o)[:30]!r}")
                return
            for k, v in o.items():
                if k not in SKILL_KEYS or k not in _AT[at]:
                    keys.add(str(k)[:30])
                    continue
                if k in _CHILD:
                    many = k in ("slides", "elements")
                    if v is None and not many:
                        continue
                    items = v if many and isinstance(v, list) else [v] if not many else None
                    if items is None or len(items) > _MAX_LIST.get(k, 1):
                        bad.append(f"{k}: not a list of at most {_MAX_LIST.get(k)}" if many else f"{k}: not an object")
                        continue
                    for it in items:
                        node(it, _CHILD[k])
                elif isinstance(v, list):
                    if k not in _LISTS or len(v) > _MAX_LIST.get(k, 8) or any(isinstance(x, (list, dict)) for x in v):
                        bad.append(f"{k}: a list where none belongs, or longer than {_MAX_LIST.get(k, 8)} plain values")
                        continue
                    for x in v:
                        walk(x, k)
                elif isinstance(v, dict):
                    bad.append(f"{k}: an object where a value belongs")
                else:
                    walk(v, k)
            if at == "slide" and (o.get("archetype") not in _ENUM["archetype"] or not isinstance(o.get("elements"), list)):
                bad.append("a slide without its archetype or elements")
            if at == "element" and (o.get("kind") not in _ENUM["kind"] or not isinstance(o.get("box"), list)
                                    or len(o["box"]) != 4 or not all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                                     for x in o["box"])):
                bad.append("an element without its kind or a box of four numbers")

        def walk(o, key=""):
            if isinstance(o, str):
                if not _value_ok(key, o):
                    bad.append(f"{key}={o[:30]!r}")
            elif isinstance(o, bool):
                bad.append(f"{key}={o!r}")
            elif isinstance(o, (int, float)):
                if not (abs(o) <= MAX_NUMBER):     # also catches NaN and infinity
                    nums.append(f"{key}={o!r}")
        node(obj, "patterns" if f == "patterns.json" else "style")
        if keys:
            problems.append(f"{f}: keys a skill does not carry: {sorted(keys)[:5]}")
        if bad:
            problems.append(f"{f}: text a skill must not carry: {bad[:5]}")
        if nums:
            problems.append(f"{f}: numbers too large for structure: {nums[:5]}")
    if "SKILL.md" in names:
        md = (skill / "SKILL.md").read_text(encoding="utf-8")
        m = _SKILL_NAME.search(md)
        if len(md) > 8000:
            problems.append("SKILL.md is longer than a generated one")
        elif not m:
            problems.append("SKILL.md: no generated name line")
        elif len(objs) == 2 and not problems:
            try:
                same = md == skill_md(m.group(1), objs["patterns.json"].get("slides") or [], objs["style.json"])
            except Exception:  # noqa: BLE001  (a skill whose JSON lacks what SKILL.md is made from)
                same = False
            if not same:
                problems.append("SKILL.md: not the one its patterns and style generate (edited by hand?)")
    return problems


def house_style(skill: Path) -> dict:
    """The library profile of a shared skill: what the deck call reads as house style."""
    skill = Path(skill)
    pat = json.loads((skill / "patterns.json").read_text(encoding="utf-8"))
    style = json.loads((skill / "style.json").read_text(encoding="utf-8"))
    slides = pat.get("slides") or []
    words = [s["words"] for s in slides if s.get("archetype") not in ("cover", "section", "closing")]
    tables = [e["shape"] for s in slides for e in s["elements"] if e["kind"] == "table"]
    patterns = []
    if tables:
        patterns.append(f"tables are the main exhibit ({len(tables)} in {len(slides)} slides, about {round(sum(t[0] for t in tables) / len(tables))} rows)")
    cards = sum(1 for s in slides if s["archetype"] == "cards")
    if cards:
        patterns.append(f"rows of 3 to 4 cards on {cards} slide(s)")
    return {"files": 1, "slides": len(slides), "words": round(sum(words) / len(words)) if words else None,
            "charts": sorted({e.get("chart") for s in slides for e in s["elements"] if e["kind"] == "chart"}),
            "tables": len(tables), "patterns": patterns, "slide_types": [s["archetype"] for s in slides][:30],
            "palette": style.get("palette") or []}


