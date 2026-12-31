"""Native PPTX from browser-measured positions plus the spec's semantics.

Text -> one editable text box per element (whole paragraphs, not one box per line).
Charts -> native PowerPoint charts with an embedded workbook (combo and waterfall included).
Tables -> native tables. Sparklines -> native freeform lines. Photos -> native pictures with crop.
Only diagram geometry, generated art and gradient scrims become pictures, and each one is listed."""
from __future__ import annotations

import base64
import copy
import io
import math
import re
from copy import deepcopy
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.chart.axis import ValueAxis
from pptx.chart.data import BubbleChartData, CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_AXIS_CROSSES, XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION, XL_MARKER_STYLE, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

from . import browser as BR
from . import motion
from .budget import check as budget_check
from .style import slide_style
from .util import EMU_PER_PX, mix, on_color, places

PORTABLE = {
    "Bodoni FLF": "Georgia", "Didot": "Georgia", "Inter": "Inter", "Helvetica Neue": "Arial",
    "DE Sans": "Inter", "DE Sans CJK": "Noto Sans SC", "DE Serif CJK": "Noto Serif SC",
    "DE Num": "Barlow", "DE Num Cond": "Barlow Condensed",
}
CJK_FONTS = ("Microsoft YaHei", "SimSun", "SimHei", "STZhongsong", "FangSong", "KaiTi", "STSong",
             "Noto Sans CJK SC", "Noto Sans SC", "Noto Serif SC", "Source Han Sans SC")


def E(px) -> Emu:
    return Emu(int(round(px * EMU_PER_PX)))


def css_color(s):
    if not s:
        return None, 0
    m = re.findall(r"[\d.]+", s)
    if s.startswith("#"):
        h = s.lstrip("#")
        return h.upper(), 1.0
    if len(m) < 3:
        return None, 0
    a = float(m[3]) if len(m) > 3 else 1.0
    if s.startswith("color("):  # color(srgb r g b / a) in 0..1
        r, g, b = (int(round(float(x) * 255)) for x in m[:3])
    else:
        r, g, b = (int(round(float(x))) for x in m[:3])
    return "%02X%02X%02X" % (r, g, b), a


def fonts_of(css_family: str, st):
    fams = [f.strip().strip("'\"") for f in css_family.split(",") if f.strip()]
    fams = [f for f in fams if f not in ("serif", "sans-serif", "monospace")]
    latin = PORTABLE.get(fams[0], fams[0]) if fams else st.office_font()[0]
    ea = next((f for f in fams if f in CJK_FONTS), st.office_font()[1])
    return latin, ea


def _alpha(el, a):
    if a < 0.999:
        clr = el.find(qn("a:srgbClr"))
        if clr is not None:
            for old in clr.findall(qn("a:alpha")):
                clr.remove(old)
            al = etree.SubElement(clr, qn("a:alpha"))
            al.set("val", str(int(a * 100000)))


def set_fill(shape, css):
    hexc, a = css_color(css)
    if not hexc or a < 0.02:
        shape.fill.background()
        return
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(hexc)
    _alpha(shape.fill._xPr.find(qn("a:solidFill")), a)


def set_grad(shape, g):
    """A native linear gradient with per-stop alpha (CSS angle: 0 = to top, 90 = to right)."""
    shape.fill.solid()
    sppr = shape.fill._xPr
    old = sppr.find(qn("a:solidFill"))
    gf = etree.Element(qn("a:gradFill"))
    gf.set("rotWithShape", "1")
    lst = etree.SubElement(gf, qn("a:gsLst"))
    for stop in g["stops"]:
        hexc, a = css_color(stop["c"])
        gs = etree.SubElement(lst, qn("a:gs"))
        gs.set("pos", str(int(max(0.0, min(100.0, float(stop["p"]))) * 1000)))
        clr = etree.SubElement(gs, qn("a:srgbClr"))
        clr.set("val", hexc or "FFFFFF")
        if (a if hexc else 0) < 0.999:
            etree.SubElement(clr, qn("a:alpha")).set("val", str(int((a if hexc else 0) * 100000)))
    lin = etree.SubElement(gf, qn("a:lin"))
    lin.set("ang", str(int(((float(g["angle"]) - 90) % 360) * 60000)))
    lin.set("scaled", "0")
    old.addprevious(gf)
    sppr.remove(old)


def set_shadow(shape, sd):
    """A CSS box-shadow as a native outer shadow (blur, distance, direction, colour alpha).
    Spread has no PowerPoint twin; it is added to the blur so a halo keeps its reach."""
    hexc, a = css_color(sd["c"])
    if not hexc or a < 0.02:
        return
    sppr = shape._element.spPr
    lst = sppr.find(qn("a:effectLst"))
    if lst is None:
        lst = etree.SubElement(sppr, qn("a:effectLst"))
    for old in list(lst):
        lst.remove(old)
    dx, dy = float(sd.get("x", 0)), float(sd.get("y", 0))
    sh = etree.SubElement(lst, qn("a:outerShdw"))
    sh.set("blurRad", str(int(E(max(0.0, float(sd.get("blur", 0)) + max(0.0, float(sd.get("spread", 0))))))))
    sh.set("dist", str(int(E(math.hypot(dx, dy)))))
    sh.set("dir", str(int((math.degrees(math.atan2(dy, dx)) % 360) * 60000)))
    sh.set("algn", "ctr")
    sh.set("rotWithShape", "0")
    clr = etree.SubElement(sh, qn("a:srgbClr"))
    clr.set("val", hexc)
    etree.SubElement(clr, qn("a:alpha")).set("val", str(int(a * 100000)))


def set_line(shape, css, w_px, style=None):
    hexc, a = css_color(css)
    if not hexc or w_px <= 0 or a < 0.02:
        shape.line.fill.background()
        return
    shape.line.color.rgb = RGBColor.from_string(hexc)
    shape.line.width = E(w_px)
    if a < 0.99:                                   # see-through borders keep their alpha
        _alpha(shape.line._get_or_add_ln().find(qn("a:solidFill")), a)
    if style in ("dashed", "dotted"):
        shape.line.dash_style = MSO_LINE_DASH_STYLE.DASH if style == "dashed" else MSO_LINE_DASH_STYLE.ROUND_DOT


# ---------------------------------------------------------------- text

def one_line(it) -> bool:
    """Chrome drew every paragraph on one line (or the CSS says nowrap). PowerPoint lays CJK and
    mixed text a little wider than Chrome, so wrapping stays off for these: a line that would
    have wrapped and overlapped the next element runs a few pixels long instead."""
    if it.get("nowrap"):
        return True
    n = it.get("lines") or 0
    return 0 < n <= len(it.get("paras") or [])


def _split_at(text: str, seen: int, cuts: list[int]) -> tuple[list[str], int]:
    """text cut where the running count of non-space characters reaches each of `cuts`."""
    parts, cur = [], ""
    for ch in text:
        if not ch.isspace():
            if cuts and seen == cuts[0] and cur:
                parts.append(cur.rstrip())
                cur = ""
                cuts.pop(0)
            elif cuts and seen == cuts[0]:
                cuts.pop(0)
                parts.append("")
            seen += 1
        cur += ch
    parts.append(cur)
    return parts, seen


def write_text(tf, it, st, shrink_guard=True):
    tf.word_wrap = not one_line(it) and not it.get("breaks")
    cuts = list(it.get("breaks") or [])
    seen = 0
    tf.auto_size = MSO_AUTO_SIZE.NONE
    pl, pt, pr, pb = it.get("pad") or [0, 0, 0, 0]
    tf.margin_left, tf.margin_top, tf.margin_right, tf.margin_bottom = E(pl), E(pt), E(pr), E(pb)
    tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[it.get("anchor", "t")]
    first = True
    p = None
    for para in it["paras"]:
        if para and para[0].get("cont") and p is not None:     # a soft line break: same paragraph, new line
            p.add_line_break()
            for r in para:
                if r["t"]:
                    _run(p, r["t"], r, st)
            continue
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.alignment = {"center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT, "end": PP_ALIGN.RIGHT, "justify": PP_ALIGN.JUSTIFY}.get(it.get("align"), PP_ALIGN.LEFT)
        size0 = para[0]["size"] if para else 16
        line_px = it.get("line_px") or size0 * 1.3
        if line_px < size0 * 1.02:
            line_px = size0 * 1.1
        p.line_spacing = Pt(line_px * 0.5)
        if para and (para[0].get("bu") or "lvl" in para[0]) and "cont" not in para[0]:
            _para_bullet(p, para[0], size0)
            r0 = para[0]                    # a canvas paragraph's own spacing (an original's spcBef, spcAft, lnSpc)
            if r0.get("sb"):
                p.space_before = Pt(round(r0["sb"] * 0.5, 2))
            if r0.get("sa"):
                p.space_after = Pt(round(r0["sa"] * 0.5, 2))
            if r0.get("lh"):
                p.line_spacing = float(r0["lh"])
            elif r0.get("lhpx"):
                p.line_spacing = Pt(round(r0["lhpx"] * 0.5, 2))
        elif it.get("bullet"):
            pPr = p._p.get_or_add_pPr()
            pPr.set("marL", str(int(E(16))))
            pPr.set("indent", str(-int(E(16))))
            bc = etree.SubElement(pPr, qn("a:buClr"))
            etree.SubElement(bc, qn("a:srgbClr")).set("val", st.c["accent"].lstrip("#"))
            etree.SubElement(pPr, qn("a:buChar")).set("char", "▪")
        for r in para:
            if not r["t"]:
                continue
            pieces, seen = _split_at(r["t"], seen, cuts) if cuts else ([r["t"]], seen)
            for k, piece in enumerate(pieces):
                if k:
                    p.add_line_break()
                if piece:
                    _run(p, piece, r, st)
        if cuts:   # a break at a paragraph's start is the paragraph itself
            while cuts and cuts[0] <= seen:
                cuts.pop(0)


def _para_bullet(p, r, size_px):
    """A canvas paragraph's own bullet (a character or PowerPoint's autonumber) and level, written natively."""
    pPr = p._p.get_or_add_pPr()
    lvl = int(r.get("lvl") or 0)
    if lvl:
        pPr.set("lvl", str(min(8, lvl)))
    bu = r.get("bu")
    hang = size_px * 1.25
    pPr.set("marL", str(int(E(hang * (lvl + (1 if bu else 0))))))
    for old in pPr.findall(qn("a:buNone")) + pPr.findall(qn("a:buChar")) + pPr.findall(qn("a:buAutoNum")):
        pPr.remove(old)
    if not bu:
        etree.SubElement(pPr, qn("a:buNone"))
        return
    pPr.set("indent", str(-int(E(hang))))
    if r.get("buc"):                       # the bullet's own colour and size (schema order: buClr, buSzPct, buFont, bu*)
        bc = etree.SubElement(pPr, qn("a:buClr"))
        etree.SubElement(bc, qn("a:srgbClr")).set("val", r["buc"].lstrip("#").upper())
    if r.get("bus"):
        etree.SubElement(pPr, qn("a:buSzPct")).set("val", str(int(round(float(r["bus"]) * 100000))))
    if r.get("num"):
        etree.SubElement(pPr, qn("a:buAutoNum")).set("type", r["num"])
    else:
        etree.SubElement(pPr, qn("a:buChar")).set("char", bu)


def _run(p, text, r, st):
    run = p.add_run()
    run.text = text
    f = run.font
    f.size = Pt(round(r["size"] * 0.5, 1))   # the size Chrome used; rounding up to 0.5pt adds wraps
    f.bold = r["bold"]
    f.italic = r["italic"]
    if r.get("u"):
        f.underline = True
    hexc, a = css_color(r["color"])
    if hexc:
        f.color.rgb = RGBColor.from_string(hexc)
        _alpha(run._r.get_or_add_rPr().find(qn("a:solidFill")), a)
    latin, ea = fonts_of(r["font"], st)
    f.name = latin
    rPr = run._r.get_or_add_rPr()
    lat = rPr.find(qn("a:latin"))
    ea_el = etree.Element(qn("a:ea"))
    ea_el.set("typeface", ea)
    lat.addnext(ea_el)
    if r.get("ls"):
        rPr.set("spc", str(int(r["ls"] * 0.5 * 100)))


def add_text(slide, it, st):
    if not it["paras"]:
        return
    x, y, w, h = it["x"], it["y"], it["w"], it["h"]
    rot = 0
    if it.get("rotate") and it["rotate"].startswith("matrix(") and re.match(r"matrix\(\s*0(\.0+)?,\s*-1", it["rotate"].replace("e-16", "")):
        rot = 270
        cx, cy = x + w / 2, y + h / 2
        w, h = h, w
        x, y = cx - w / 2, cy - h / 2
    # Wrapped text gets 4% more width (PowerPoint sets CJK a little wider than Chrome); one-line
    # text gets room to run on. Centred and right-aligned text shifts back so it stays in place.
    slack = 12 if one_line(it) else max(3.0, w * 0.04)
    if not rot:
        al = it.get("align")
        x -= slack / 2 if al == "center" else (slack if al in ("right", "end") else 0)
    tb = slide.shapes.add_textbox(E(x), E(y), E(w + slack), E(h))
    if rot:
        tb.rotation = rot
    write_text(tb.text_frame, it, st)


# ---------------------------------------------------------------- shapes

def add_box(slide, it, st):
    s = it["style"]
    x, y, w, h = it["x"], it["y"], it["w"], it["h"]
    if w < 0.5 or h < 0.5:
        return
    bs = s["borders"]
    uniform = all(b["w"] == bs[0]["w"] and b["c"] == bs[0]["c"] and b.get("s") == bs[0].get("s") for b in bs)
    hexbg, abg = css_color(s["bg"])
    has_bg = hexbg and abg > 0.02
    grad = s.get("grad")
    text = it.get("text")
    if has_bg or grad or (uniform and bs[0]["w"] > 0) or text:
        r = s.get("radius", 0)
        kind = MSO_SHAPE.ROUNDED_RECTANGLE if r > 0.5 else MSO_SHAPE.RECTANGLE
        if (r >= min(w, h) / 2 - 0.5 and abs(w - h) < 1) or s.get("oval"):
            kind = MSO_SHAPE.OVAL
        if s.get("shape") in ("chevron", "pentagon"):   # a process step: the tip depth is tip / height
            kind = MSO_SHAPE.CHEVRON if s["shape"] == "chevron" else MSO_SHAPE.PENTAGON
        sh = slide.shapes.add_shape(kind, E(x), E(y), E(w), E(h))
        if kind == MSO_SHAPE.ROUNDED_RECTANGLE:
            sh.adjustments[0] = min(0.5, r / max(min(w, h), 1))
        elif kind in (MSO_SHAPE.CHEVRON, MSO_SHAPE.PENTAGON) and s.get("tip"):
            sh.adjustments[0] = min(1.0, s["tip"] / max(h, 1))
        if grad:
            set_grad(sh, grad)
        else:
            set_fill(sh, s["bg"] if has_bg else "rgba(0,0,0,0)")
        if uniform and bs[0]["w"] > 0:
            set_line(sh, bs[0]["c"], bs[0]["w"], bs[0].get("s"))
        else:
            sh.line.fill.background()
        sh.shadow.inherit = False
        if s.get("shadow") and (has_bg or grad):
            set_shadow(sh, s["shadow"])
        if text and text["paras"]:
            write_text(sh.text_frame, text, st)
            if not one_line(text):   # wrapped text in a shape: give it the 4% from the right padding
                pr = (text.get("pad") or [0, 0, 0, 0])[2]
                sh.text_frame.margin_right = E(max(0.0, pr - w * 0.04))
        else:
            sh.text_frame.text = ""
    if not uniform:
        for side, b in zip(("t", "r", "b", "l"), bs):
            if b["w"] <= 0:
                continue
            if side == "t":
                bx = (x, y, w, b["w"])
            elif side == "b":
                bx = (x, y + h - b["w"], w, b["w"])
            elif side == "l":
                bx = (x, y, b["w"], h)
            else:
                bx = (x + w - b["w"], y, b["w"], h)
            ln = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, *(E(v) for v in bx))
            set_fill(ln, b["c"])
            ln.line.fill.background()
            ln.shadow.inherit = False


def add_spark(slide, it):
    pts = [(it["x"] + px * it["w"], it["y"] + py * it["h"]) for px, py in it["points"]]
    fb = slide.shapes.build_freeform(E(pts[0][0]), E(pts[0][1]), scale=1.0)
    fb.add_line_segments([(E(a), E(b)) for a, b in pts[1:]], close=False)
    sh = fb.convert_to_shape()
    sh.fill.background()
    sh.line.color.rgb = RGBColor.from_string(it["color"].lstrip("#"))
    sh.line.width = E(2.5)
    sh.shadow.inherit = False
    ex, ey = pts[-1]
    dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, E(ex - 3.5), E(ey - 3.5), E(7), E(7))
    dot.fill.solid()
    dot.fill.fore_color.rgb = RGBColor.from_string(it["color"].lstrip("#"))
    dot.line.fill.background()
    dot.shadow.inherit = False


def add_picture_bytes(slide, png, it):
    return slide.shapes.add_picture(io.BytesIO(png), E(it["x"]), E(it["y"]), E(it["w"]), E(it["h"]))


def add_image(slide, it, page, si, pid, fallbacks, allowed=None):
    """`allowed`: the picture files the build accepted (resolved paths). A file path read back from the
    page is placed only when it is one of them; anything else is shot from the page like other art."""
    if it["src_kind"] == "logo" and (it.get("path") or "").startswith("data:image/"):
        raw = base64.b64decode(it["path"].split(",", 1)[1])
        add_picture_bytes(slide, raw, it)
        fallbacks.append({"slide": si + 1, "kind": "logo", "why": "brand logo placed as a picture",
                          "box": [round(it["x"]), round(it["y"]), round(it["w"]), round(it["h"])]})
        return
    if (it["src_kind"] == "file" and it.get("path") and not it["path"].startswith(("http", "data:"))
            and (allowed is None or str(Path(it["path"]).resolve()) in allowed)):
        nw, nh = it.get("nw") or 1, it.get("nh") or 1
        W, H = it["w"], it["h"]
        pos = [float(v.strip("%")) / 100 if v.endswith("%") else 0.5 for v in (it.get("pos") or "50% 50%").split()[:2]]
        if it.get("fit") == "fill":      # stretched to its frame, as PowerPoint draws a picture (after its srcRect crop)
            pic = slide.shapes.add_picture(it["path"], E(it["x"]), E(it["y"]), E(W), E(H))
        elif it.get("fit") == "contain":   # the whole picture, no crop, placed where the page shows it
            sc = min(W / nw, H / nh)
            dw, dh = nw * sc, nh * sc
            pic = slide.shapes.add_picture(it["path"], E(it["x"] + (W - dw) * pos[0]), E(it["y"] + (H - dh) * pos[1]), E(dw), E(dh))
        else:
            pic = slide.shapes.add_picture(it["path"], E(it["x"]), E(it["y"]), E(W), E(H))
            sc = max(W / nw, H / nh)
            dw, dh = nw * sc, nh * sc
            ox, oy = (dw - W) * pos[0], (dh - H) * pos[1]
            pic.crop_left, pic.crop_right = ox / dw, (dw - W - ox) / dw
            pic.crop_top, pic.crop_bottom = oy / dh, (dh - H - oy) / dh
        if it.get("gray"):
            blip = pic._element.find(".//" + qn("a:blip"))
            etree.SubElement(blip, qn("a:grayscl"))
        fallbacks.append({"slide": si + 1, "kind": "image", "why": "picture file from the spec placed as a picture",
                          "box": [round(it["x"]), round(it["y"]), round(it["w"]), round(it["h"])]})
        return
    png = BR.element_png(page, si, pid)
    add_picture_bytes(slide, png, it)
    fallbacks.append({"slide": si + 1, "kind": "art" if it["src_kind"] == "art" else "image",
                      "why": "generated artwork (SVG) placed as a picture" if it["src_kind"] == "art" else "picture from the spec placed as a picture",
                      "box": [round(it["x"]), round(it["y"]), round(it["w"]), round(it["h"])]})


# ---------------------------------------------------------------- tables

def _cell_border(tc_pr, side, w_px, css):
    tag = {"l": "a:lnL", "r": "a:lnR", "t": "a:lnT", "b": "a:lnB"}[side]
    for old in tc_pr.findall(qn(tag)):
        tc_pr.remove(old)
    ln = etree.SubElement(tc_pr, qn(tag))
    hexc, a = css_color(css)
    if w_px <= 0 or not hexc or a < 0.05:
        ln.set("w", "0")
        etree.SubElement(ln, qn("a:noFill"))
    else:
        ln.set("w", str(int(E(w_px))))
        sf = etree.SubElement(ln, qn("a:solidFill"))
        etree.SubElement(sf, qn("a:srgbClr")).set("val", hexc)
    return ln


def _cell_pad(c) -> tuple[float, float, float]:
    """Left and right padding, and a font scale, so the cell keeps Chrome's one line. PowerPoint wraps
    table cells whatever bodyPr says, and Office number fonts run wider than Chrome's, so a number after
    a bar ('104.7%') needs room: the right padding goes first, then the font shrinks (to 85%), and only
    then does the text start earlier (over the bar's end)."""
    pl, pr = float(c.get("padl", 8)), float(c.get("padr", 8))
    tw = float(c.get("tw") or 0)
    if not c.get("t") or tw <= 0:
        return pl, pr, 1.0
    need = tw * 1.15 + 4
    short = need - (float(c["w"]) - pl - pr)
    if short <= 0:
        return pl, pr, 1.0
    cut = min(pr, short)
    pr -= cut
    avail = float(c["w"]) - pl - pr
    scale = max(0.85, min(1.0, avail / need))
    rest = need * scale - avail
    if rest > 0:
        pl = max(0.0, pl - rest)
    return pl, pr, scale


def _grid(rows, ncol):
    """(row, col) of every measured cell when cells span rows or columns (rowspan, colspan)."""
    taken, out = set(), []
    for i, r in enumerate(rows):
        j, cells = 0, []
        for c in r["cells"]:
            while (i, j) in taken:
                j += 1
            rs, cs = int(c.get("rs") or 1), int(c.get("cs") or 1)
            for a in range(rs):
                for b in range(cs):
                    taken.add((i + a, j + b))
            cells.append((i, j, rs, cs, c))
            j += cs
        out.append(cells)
    return out


def add_table(slide, it, st):
    rows = it["rows"]
    if not rows:
        return
    spans = any((c.get("rs") or 1) > 1 or (c.get("cs") or 1) > 1 for r in rows for c in r["cells"])
    ncol = len(it["cols"]) if it.get("cols") else max(len(r["cells"]) for r in rows)
    if spans:
        _add_spanned_table(slide, it, st, rows, ncol)
        return
    gf = slide.shapes.add_table(len(rows), ncol, E(it["x"]), E(it["y"]), E(it["w"]), E(it["h"]))
    tbl = gf.table
    tbl.first_row = False
    tbl.horz_banding = False
    tblPr = gf._element.graphic.graphicData.tbl.tblPr
    sid = tblPr.find(qn("a:tableStyleId"))
    if sid is not None:
        sid.text = "{5940675A-B579-460E-94D1-54222C63F5DA}"  # "No Style, Table Grid" -> then every border is overridden below
    for j, c in enumerate(it.get("cols") or [c["w"] for c in rows[0]["cells"]]):
        tbl.columns[j].width = E(c)
    _row_heights(gf, rows)
    row_objs = list(tbl.rows)
    for i, r in enumerate(rows):
        cells = row_objs[i].cells
        for j, c in enumerate(r["cells"]):
            _fill_cell(cells[j], c, st)


def _row_heights(gf, rows):
    """Heights go on each <a:tr> and the frame height is set once: python-pptx's row height setter re-sums
    every row through a linear lookup, which made a 200-row table take 9 s (#94)."""
    trs = gf._element.graphic.graphicData.tbl.tr_lst
    for tr, r in zip(trs, rows):
        tr.h = E(r["h"])
    gf.height = Emu(sum(tr.h for tr in trs))


def _add_spanned_table(slide, it, st, rows, ncol):
    """A table with merged cells (from an original): cells are placed on the grid and merged natively."""
    gf = slide.shapes.add_table(len(rows), ncol, E(it["x"]), E(it["y"]), E(it["w"]), E(it["h"]))
    tbl = gf.table
    tbl.first_row = False
    tbl.horz_banding = False
    sid = gf._element.graphic.graphicData.tbl.tblPr.find(qn("a:tableStyleId"))
    if sid is not None:
        sid.text = "{5940675A-B579-460E-94D1-54222C63F5DA}"
    for j, wpx in enumerate(it.get("cols") or [it["w"] / ncol] * ncol):
        tbl.columns[j].width = E(wpx)
    _row_heights(gf, rows)
    for cells in _grid(rows, ncol):
        for i, j, rs, cs, c in cells:
            if i >= len(rows) or j >= ncol:
                continue
            cell = tbl.cell(i, j)
            if rs > 1 or cs > 1:
                cell.merge(tbl.cell(min(len(rows), i + rs) - 1, min(ncol, j + cs) - 1))
            _fill_cell(cell, c, st)


def _fill_cell(cell, c, st):
    pl, pr, fscale = _cell_pad(c)
    cell.margin_left, cell.margin_right = E(pl), E(pr)
    cell.margin_top = cell.margin_bottom = E(2)
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE if c.get("valign") != "bottom" else MSO_ANCHOR.BOTTOM
    hexc, a = css_color(c["bg"])
    if hexc and a > 0.05:
        cell.fill.solid()
        cell.fill.fore_color.rgb = RGBColor.from_string(hexc)
        _alpha(cell._tc.get_or_add_tcPr().find(qn("a:solidFill")), a)   # glass tables stay see-through
    else:
        cell.fill.background()
    tf = cell.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = {"center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}.get(c["align"], PP_ALIGN.LEFT)
    if c["t"]:
        for k, line in enumerate(c["t"].replace("\x0b", "\n").split("\n")):   # a cell's line breaks stay line breaks
            if k:
                p.add_line_break()
            if not line:
                continue
            run = p.add_run()
            run.text = line
            run.font.size = Pt(round(c["size"] * 0.5 * fscale * 2) / 2)
            run.font.bold = c["bold"]
            hx, _ = css_color(c["color"])
            if hx:
                run.font.color.rgb = RGBColor.from_string(hx)
            latin, ea = fonts_of(c["font"], st)
            run.font.name = latin
            rPr = run._r.get_or_add_rPr()
            ea_el = etree.Element(qn("a:ea"))
            ea_el.set("typeface", ea)
            rPr.find(qn("a:latin")).addnext(ea_el)
    tcPr = cell._tc.get_or_add_tcPr()
    for side, key in (("l", "bl"), ("r", "br"), ("t", "bt"), ("b", "bb")):
        _cell_border(tcPr, side, c[key][0], c[key][1])
    # schema order: borders must precede fill
    fills = [e for e in tcPr if e.tag in (qn("a:solidFill"), qn("a:noFill"))]
    for f in fills:
        tcPr.remove(f)
        tcPr.append(f)


# ---------------------------------------------------------------- charts

def _rgb(h):
    hx = (h or "000000").lstrip("#")[:6]
    if len(hx) != 6:
        hx = "000000"
    return RGBColor.from_string(hx)


def _font(tf_font, st, px, color=None, bold=False):
    tf_font.size = Pt(px * 0.5)
    tf_font.name = st.office_font()[0]
    tf_font.bold = bold
    if color:
        tf_font.color.rgb = _rgb(color)


def add_chart(slide, it, st):
    """A native chart; with report annotations, the chart is laid out on the plot box the SVG used
    and every mark (arrow, bracket, target line, note, pill) is rebuilt as a native shape over it."""
    ch = _chart(slide, it, st)
    spec = it["spec"]
    if ch is not None:
        _keep_negatives_filled(ch)
    if ch is not None and spec.get("frame"):
        _fit_frame(ch, spec)
    if ch is not None and spec.get("marks") and _target_series(ch, spec, st):
        it = dict(it, spec=dict(spec, marks=[m for m in spec["marks"] if not (m.get("t") == "line" and "target" in m)]))
        spec = it["spec"]
    if spec.get("marks"):
        _add_marks(slide, it, st)


def _target_series(ch, spec, st) -> bool:
    """A line or area chart's target line as a series in the chart itself: a dashed constant line with
    no markers, labels or legend entry, on the same axes. It then moves with the axis when someone edits
    the data in PowerPoint; a shape over the chart would stay where it was. The points sit on the plot
    edges (crossBetween midCat), so the line spans the plot as in the SVG. Bar charts keep the shape:
    there a series would stop at the first and last bar centre. Returns True when the series was added
    (the caller then drops the drawn line; the label pill stays a shape)."""
    if spec.get("chart") not in ("line", "area") or not (spec.get("frame") or {}).get("mid"):
        return False
    tm = [m for m in spec["marks"] if m.get("t") == "line" and isinstance(m.get("target"), (int, float))]
    if not tm:
        return False
    m = tm[0]
    pa = ch._chartSpace.find(".//" + qn("c:plotArea"))
    first = pa.find(qn("c:lineChart")) if spec["chart"] == "line" else pa.find(qn("c:areaChart"))
    sers = pa.findall(".//" + qn("c:ser"))
    if first is None or not sers:
        return False
    cat = sers[0].find(qn("c:cat"))
    n = len((spec.get("series") or [{}])[0].get("values") or [])
    if cat is None or not n:
        return False
    idx = max(int(x.find(qn("c:idx")).get("val")) for x in sers) + 1
    ser = etree.Element(qn("c:ser"))
    for tag in ("c:idx", "c:order"):
        etree.SubElement(ser, qn(tag)).set("val", str(idx))
    etree.SubElement(etree.SubElement(ser, qn("c:tx")), qn("c:v")).text = "Target"
    sp = etree.SubElement(ser, qn("c:spPr"))
    ln = etree.SubElement(sp, qn("a:ln"))
    ln.set("w", str(int(E(m.get("w", 1.4)))))
    ln.set("cap", "flat")
    clr = etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:srgbClr"))
    clr.set("val", str(m["color"]).lstrip("#").upper())
    etree.SubElement(ln, qn("a:prstDash")).set("val", "dash")
    etree.SubElement(etree.SubElement(ser, qn("c:marker")), qn("c:symbol")).set("val", "none")
    etree.SubElement(etree.SubElement(ser, qn("c:dLbls")), qn("c:delete")).set("val", "1")
    ser.append(copy.deepcopy(cat))
    val = etree.SubElement(ser, qn("c:val"))
    lit = etree.SubElement(val, qn("c:numLit"))
    etree.SubElement(lit, qn("c:formatCode")).text = "General"
    etree.SubElement(lit, qn("c:ptCount")).set("val", str(n))
    for j in range(n):
        pt = etree.SubElement(lit, qn("c:pt"))
        pt.set("idx", str(j))
        etree.SubElement(pt, qn("c:v")).text = repr(float(m["target"]))
    etree.SubElement(ser, qn("c:smooth")).set("val", "0")
    if spec["chart"] == "line":
        group = first
        group.findall(qn("c:ser"))[-1].addnext(ser)
    else:                       # area: a line group of its own on the same two axes, drawn after the area
        group = etree.Element(qn("c:lineChart"))
        etree.SubElement(group, qn("c:grouping")).set("val", "standard")
        etree.SubElement(group, qn("c:varyColors")).set("val", "0")
        group.append(ser)
        etree.SubElement(group, qn("c:marker")).set("val", "1")
        for ax in first.findall(qn("c:axId")):
            group.append(copy.deepcopy(ax))
        first.addnext(group)
    leg = ch._chartSpace.find(".//" + qn("c:legend"))
    if leg is not None:         # no legend entry for it: the pill names the target
        le = etree.Element(qn("c:legendEntry"))
        etree.SubElement(le, qn("c:idx")).set("val", str(idx))
        etree.SubElement(le, qn("c:delete")).set("val", "1")
        pos = leg.find(qn("c:legendPos"))
        (pos.addnext(le) if pos is not None else leg.insert(0, le))
    return True


def _keep_negatives_filled(ch):
    """A bar point with its own colour (c:dPt) and no invertIfNegative of its own is drawn white when
    its value is negative (PowerPoint's default), and a white label on it vanishes. Say no on every one."""
    for dpt in ch._chartSpace.iter(qn("c:dPt")):
        if dpt.getparent().getparent().tag not in (qn("c:barChart"), qn("c:bar3DChart")):
            continue
        if dpt.find(qn("c:invertIfNegative")) is None:
            inv = etree.Element(qn("c:invertIfNegative"))
            inv.set("val", "0")
            dpt.find(qn("c:idx")).addnext(inv)


def _chart(slide, it, st):
    spec = it["spec"]
    kind = spec["chart"]
    if spec.get("look") and kind in ("column", "stacked", "hbar", "line", "area", "combo"):
        from . import office    # an original's own look: gridlines, axis, markers, labels, legend, gap, font
        return office.native(slide, it, st)
    cats = [str(c) for c in spec.get("categories", [])]
    series = spec.get("series", [])
    dec = _auto_dec(spec)
    fmt = '#,##0' if dec == 0 else ('#,##0.0' if dec in (None, 1) else '#,##0.' + '0' * dec)
    unit = spec.get("unit") or ""
    numfmt = fmt + (f'"{unit}"' if unit and unit != "%" else ("\\%" if unit == "%" else ""))
    x, y, w, h = E(it["x"]), E(it["y"]), E(it["w"]), E(it["h"])
    cd = CategoryChartData()
    cd.categories = cats
    muted = st.c["muted"]
    if kind in ("scatter", "bubble"):
        _add_points(slide, spec, st, it)
        return
    if kind == "waterfall":
        from .util import fmt_num, luminance
        vals = series[0]["values"]
        totals = set(spec.get("totals", [0, len(vals) - 1]))
        pcs = series[0].get("point_colors") or []
        colors = spec.get("waterfall_colors", {})
        col_of = {"total": colors.get("total", st.c["ink"]), "up": colors.get("up", st.c["accent"]),
                  "down": colors.get("down", st.c["neutral"])}
        # Each bar spans [a, b]. PowerPoint stacks positive values up from zero and negative values
        # down from zero, so a bar is an invisible base plus a visible piece on each side of zero it
        # covers; a bridge that runs below zero then draws where the SVG draws it.
        names = ("Base+", "Base-", "total+", "total-", "up+", "up-", "down+", "down-")
        data = {k: [0.0] * len(vals) for k in names}
        kinds, run = [], 0.0
        for j, v in enumerate(vals):
            if j in totals:
                a, b, kd = min(0.0, v), max(0.0, v), "total"
                run = v
            else:
                a, b = sorted((run, run + v))
                kd = "up" if v >= 0 else "down"
                run += v
            kinds.append(kd)
            if b > 0:
                data["Base+"][j] = max(a, 0.0)
                data[kd + "+"][j] = b - max(a, 0.0)
            if a < 0:
                data["Base-"][j] = min(b, 0.0)
                data[kd + "-"][j] = a - min(b, 0.0)
        for k in names:
            cd.add_series(k, data[k])
        gf = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_STACKED, x, y, w, h, cd)
        ch = gf.chart
        plot = ch.plots[0]
        plot.gap_width, plot.overlap = 50, 100
        for s_, k in zip(plot.series, names):
            s_.invert_if_negative = False
            if k.startswith("Base"):
                s_.format.fill.background()
                s_.format.line.fill.background()
                continue
            s_.format.fill.solid()
            s_.format.fill.fore_color.rgb = _rgb(col_of[k[:-1]])
        for j, v in enumerate(vals):
            kd = kinds[j]
            pos, neg = data[kd + "+"][j], data[kd + "-"][j]
            carrier = kd + ("+" if abs(pos) >= abs(neg) else "-")      # one label per bar, on its bigger piece
            for sign in "+-":
                if not data[kd + sign][j]:
                    continue
                pt = plot.series[names.index(kd + sign)].points[j]
                col = col_of[kd]
                if j < len(pcs) and pcs[j]:                  # highlight colours from the SVG
                    col = pcs[j]
                    pt.format.fill.solid()
                    pt.format.fill.fore_color.rgb = _rgb(col)
                if kd + sign != carrier:
                    continue
                sign_txt = "" if kd == "total" else ("+" if v >= 0 else "-")
                text = sign_txt + fmt_num(abs(v) if kd != "total" else v, dec) + (unit if unit else "")
                dl = pt.data_label
                dl.position = XL_LABEL_POSITION.CENTER
                dl.text_frame.text = text
                for r in dl.text_frame.paragraphs[0].runs:
                    _font(r.font, st, 15, "#FFFFFF" if luminance(col) < 0.4 else st.c["ink"], True)
        ch.has_legend = False
        ch.value_axis.visible = False
        ch.value_axis.has_major_gridlines = False
        _style_cat_axis(ch, st)
        return ch
    if kind == "payback":
        return _payback(slide, spec, st, (x, y, w, h), cats, fmt, numfmt)
    if kind == "donut":
        cd.add_series(series[0].get("name") or "Share", series[0]["values"])
        gf = slide.shapes.add_chart(XL_CHART_TYPE.DOUGHNUT, x, y, w, h, cd)
        ch = gf.chart
        # One series: PowerPoint would print the series name ("Share") as a chart title. The
        # slide and the block already carry the title.
        ch.has_title = False
        pcs = series[0].get("point_colors") or []
        for j, p in enumerate(ch.plots[0].series[0].points):
            if j < len(pcs) and pcs[j]:
                p.format.fill.solid(); p.format.fill.fore_color.rgb = _rgb(pcs[j])
        hole = ch._chartSpace.find(".//" + qn("c:holeSize"))
        if hole is not None:
            hole.set("val", "62")
        ch.has_legend = True
        ch.legend.position = XL_LEGEND_POSITION.RIGHT
        ch.legend.include_in_layout = False
        _font(ch.legend.font, st, 16, st.c["ink"])
        return ch
    if kind in ("waffle", "sankey"):        # no PowerPoint type: the marks below are the chart
        return None
    if kind in ("lollipop", "slope", "bullet"):
        return _chart_lean(slide, kind, spec, cats, series, x, y, w, h, st, numfmt)
    if kind in ("radar", "gantt", "tornado"):
        return _chart_more(slide, kind, spec, cats, series, x, y, w, h, st, numfmt)
    for s_ in series:
        cd.add_series(s_.get("name") or " ", [v for v in s_["values"]])
    stk = kind == "stacked" or (kind == "combo" and spec.get("stacked") is True)   # combo: stacked bars + a line
    ctype = {"column": XL_CHART_TYPE.COLUMN_CLUSTERED, "stacked": XL_CHART_TYPE.COLUMN_STACKED,
             "combo": XL_CHART_TYPE.COLUMN_CLUSTERED, "hbar": XL_CHART_TYPE.BAR_CLUSTERED,
             "line": XL_CHART_TYPE.LINE_MARKERS, "area": XL_CHART_TYPE.AREA,
             "dumbbell": XL_CHART_TYPE.LINE_MARKERS}[kind]
    if stk:
        ctype = XL_CHART_TYPE.COLUMN_STACKED
    gf = slide.shapes.add_chart(ctype, x, y, w, h, cd)
    ch = gf.chart
    ch.font.size = Pt(7.5)
    ch.font.name = st.office_font()[0]
    plot = ch.plots[0]
    if kind in ("column", "stacked", "combo", "hbar"):
        plot.gap_width = 60 if kind != "hbar" else 45
        if stk:
            plot.overlap = 100
        # a bar is read by its length: left alone, PowerPoint starts 86, 87 and 100 at 80 and the first looks like a third of the last
        if all(v is None or v >= 0 for sp in series for v in sp["values"]):
            ch.value_axis.minimum_scale = 0
    for s_, sp in zip(plot.series, series):
        col = sp.get("color") or st.series(0)
        if kind in ("line", "dumbbell"):
            s_.format.line.color.rgb = _rgb(col)
            s_.format.line.width = Pt(2.25)
            s_.smooth = False
            s_.marker.format.fill.solid()
            s_.marker.format.fill.fore_color.rgb = _rgb(col)
            s_.marker.format.line.color.rgb = _rgb(col)
        else:
            s_.format.fill.solid()
            s_.format.fill.fore_color.rgb = _rgb(col)
            if kind != "area":
                s_.invert_if_negative = False     # PowerPoint's default paints negative bars hollow
            if kind == "area":
                _alpha(s_.format.fill._xPr.find(qn("a:solidFill")), 0.35)
        pcs = sp.get("point_colors")
        if pcs and kind not in ("line", "area"):
            for j, p in enumerate(s_.points):
                if j < len(pcs) and pcs[j]:
                    p.format.fill.solid()
                    p.format.fill.fore_color.rgb = _rgb(pcs[j])
    lp = spec.get("label_points")          # value_labels: which categories carry a label
    if (spec.get("labels", True) if lp is None else any(lp)) and kind in ("column", "stacked", "combo", "hbar"):
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format_is_linked = False
        # column labels carry the bare number like the browser render (the unit is in the title);
        # a word unit makes PowerPoint labels wider and taller than the space the notes left them
        dl.number_format = numfmt if kind == "hbar" or (unit == "%" and not stk) else fmt
        dl.position = XL_LABEL_POSITION.OUTSIDE_END if not stk else XL_LABEL_POSITION.CENTER
        _font(dl.font, st, 16, st.c["ink"] if not stk else "#FFFFFF", True)
        if spec.get("polish"):
            dl.font.name = st.office_font("num")[0]
        bar_like = [(s_, sp) for s_, sp in zip(plot.series, series) if sp.get("type") != "line"]
        if stk:                 # each segment as the browser draws it: its own label colour, no label where it is too low
            from .charts import seg_ink
            for k, (s_, sp) in enumerate(bar_like):
                on = [(lp is None or bool(lp[j])) and _seg_high(v, spec, it["h"], st) for j, v in enumerate(sp.get("values") or [])]
                _point_labels(s_, on, dl.number_format, dl.position, st, spec, seg_ink(k, sp.get("color") or st.series(0), st, spec.get("polish")))
        elif lp is not None:
            for s_, _ in bar_like:
                _point_labels(s_, lp, dl.number_format, dl.position, st, spec, st.c["ink"])
        ch.value_axis.visible = False
        ch.value_axis.has_major_gridlines = False
    else:
        va = ch.value_axis
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.rgb = _rgb(st.c["line"])
        va.format.line.fill.background()
        va.tick_labels.number_format_is_linked = False
        va.tick_labels.number_format = fmt
        _font(va.tick_labels.font, st, 15, muted)
        va.major_tick_mark = XL_TICK_MARK.NONE
    if kind == "hbar":
        ch.category_axis.reverse_order = True
    _style_cat_axis(ch, st)
    multi = len(series) > 1
    ch.has_legend = multi
    if multi:
        ch.legend.position = XL_LEGEND_POSITION.TOP
        ch.legend.include_in_layout = False
        _font(ch.legend.font, st, 15, muted)
    if kind == "line":
        # as the browser draws it, in every pack: no markers but the end point, which carries its value, and the
        # highlighted points, which carry theirs (scale round 2: PowerPoint showed bare lines outside hw-report)
        ends = {}
        for i, (s_, sp) in enumerate(zip(plot.series, series)):
            col = sp.get("color") or st.series(0)
            s_.marker.style = XL_MARKER_STYLE.NONE
            pts = [j for j, v in enumerate(sp["values"]) if v is not None]
            if not pts:
                continue
            ends[i] = pts[-1]
            last = s_.points[pts[-1]]
            last.marker.style = XL_MARKER_STYLE.CIRCLE
            last.marker.size = 7
            last.marker.format.fill.solid()
            last.marker.format.fill.fore_color.rgb = _rgb(col)
            last.marker.format.line.color.rgb = _rgb(col)
            if spec.get("end_label") and lp is None:
                _value_label(last, XL_LABEL_POSITION.RIGHT, numfmt, st, spec, col, 17)
        if lp is not None and any(lp):
            for s_, sp in zip(plot.series, series):
                _point_labels(s_, lp, numfmt, XL_LABEL_POSITION.ABOVE, st, spec, sp.get("color") or st.series(0))
        first = plot.series[0] if len(plot.series) else None
        raw_hl = spec.get("highlight") or []
        for j in raw_hl if isinstance(raw_hl, (list, tuple)) else [raw_hl]:
            if first is not None and isinstance(j, int) and j < len(cats):
                mk = first.points[j].marker
                mk.style = XL_MARKER_STYLE.CIRCLE
                mk.size = 11
                mk.format.fill.solid()
                mk.format.fill.fore_color.rgb = _rgb(st.c["accent"])
                mk.format.line.color.rgb = _rgb(st.c["paper"] if not st.dark else st.c["card"])
                if lp is None and not (spec.get("end_label") and ends.get(0) == j) and series[0]["values"][j] is not None:
                    _value_label(first.points[j], XL_LABEL_POSITION.ABOVE, numfmt, st, spec, st.c["accent"], 17)
    if spec.get("polish"):
        ca = ch.category_axis
        ca.format.line.width = Pt(0.5)
        if kind != "hbar":
            ca.format.line.color.rgb = _rgb(mix(st.c["muted"], st.c["paper"], 0.45))
        if ch.value_axis.has_major_gridlines:
            ch.value_axis.major_gridlines.format.line.width = Pt(0.5)
        if ch.value_axis.visible:
            ch.value_axis.tick_labels.font.name = st.office_font("num")[0]
    if kind in ("line", "combo") and any(v is None for sp in series for v in sp["values"]):
        ch._chartSpace.find(".//" + qn("c:dispBlanksAs")).set("val", "span")     # the line goes on to the next point, as the browser draws it
    if kind == "combo":
        _make_combo(ch, series, st, spec)
    if kind == "dumbbell":
        _dumbbell(ch, spec, st, numfmt)
    return ch


def _chart_more(slide, kind, spec, cats, series, x, y, w, h, st, numfmt):
    """Native rebuilds of the charts_more kinds: radar (radar with markers), gantt (stacked bars whose
    first series, the start, is unfilled), tornado (clustered bars, left series negative, minus signs
    hidden by the number format)."""
    cd = CategoryChartData()
    cd.categories = cats
    for s_ in series:
        cd.add_series(s_.get("name") or " ", [v for v in s_["values"]])
    ctype = {"radar": XL_CHART_TYPE.RADAR_MARKERS, "gantt": XL_CHART_TYPE.BAR_STACKED,
             "tornado": XL_CHART_TYPE.BAR_CLUSTERED}[kind]
    ch = slide.shapes.add_chart(ctype, x, y, w, h, cd).chart
    ch.font.size = Pt(9)
    ch.font.name = st.office_font()[0]
    ch.has_title = False
    plot = ch.plots[0]
    if kind == "radar":
        for i, (s_, sp) in enumerate(zip(plot.series, series)):
            col = sp.get("color") or st.series(i)
            s_.format.line.color.rgb = _rgb(col)
            s_.format.line.width = Pt(2.25)
            s_.marker.style = XL_MARKER_STYLE.CIRCLE
            s_.marker.format.fill.solid(); s_.marker.format.fill.fore_color.rgb = _rgb(col)
        if spec.get("max"):
            ch.value_axis.maximum_scale = float(spec["max"])
        ch.value_axis.minimum_scale = 0
        ch.has_legend = len(series) > 1
        if ch.has_legend:
            ch.legend.position = XL_LEGEND_POSITION.TOP
            ch.legend.include_in_layout = False
        return ch
    ca = ch.category_axis
    ca.reverse_order = True
    ca.format.line.fill.background()
    _font(ca.tick_labels.font, st, 16, st.c["ink"])
    va = ch.value_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = _rgb(st.c["line"])
    ch.has_legend = kind == "tornado"
    if kind == "gantt":
        plot.gap_width = 45
        plot.overlap = 100
        start, length = plot.series[0], plot.series[1]
        start.format.fill.background()
        start.format.line.fill.background()
        raw_hl = spec.get("highlight") or []
        hl = set(raw_hl if isinstance(raw_hl, (list, tuple, set)) else [raw_hl])
        length.format.fill.solid(); length.format.fill.fore_color.rgb = _rgb(spec.get("accent") or st.c["accent"])
        if hl:
            for j, pt in enumerate(length.points):
                pt.format.fill.solid()
                pt.format.fill.fore_color.rgb = _rgb((spec.get("accent") or st.c["accent"]) if j in hl else (spec.get("neutral") or st.c["neutral"]))
        if spec.get("min") is not None:
            va.minimum_scale = float(spec["min"])
        if spec.get("max") is not None:
            va.maximum_scale = float(spec["max"])
        va.tick_label_position = XL_TICK_LABEL_POSITION.HIGH
        return ch
    # tornado
    plot.gap_width = 40
    plot.overlap = 100
    for i, (s_, sp) in enumerate(zip(plot.series, series)):
        s_.invert_if_negative = False
        s_.format.fill.solid(); s_.format.fill.fore_color.rgb = _rgb(sp.get("color") or st.series(i))
    base = numfmt.split('"')[0].split("\\")[0] or "#,##0"
    va.tick_labels.number_format = f"{base};{base}"
    va.tick_labels.number_format_is_linked = False
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format = f"{base};{base}"
    dl.number_format_is_linked = False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    _font(dl.font, st, 14, st.c["ink"], bold=True)
    ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    ch.legend.position = XL_LEGEND_POSITION.TOP
    ch.legend.include_in_layout = False
    return ch


def _stem_bars(ser, colour, w_px):
    """Error bars that run from each value back to zero: the stems of a lollipop, bound to the data."""
    el = ser._element
    eb = etree.Element(qn("c:errBars"))
    for tag, val in (("c:errBarType", "minus"), ("c:errValType", "percentage"), ("c:noEndCap", "1"), ("c:val", "100")):
        etree.SubElement(eb, qn(tag)).set("val", val)
    ln = etree.SubElement(etree.SubElement(eb, qn("c:spPr")), qn("a:ln"))
    ln.set("w", str(int(E(w_px))))
    etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:srgbClr")).set("val", colour.lstrip("#")[:6].upper())
    el.find(qn("c:cat")).addprevious(eb)


def _chart_lean(slide, kind, spec, cats, series, x, y, w, h, st, numfmt):
    """Native rebuilds of lollipop (unfilled bars whose error bars are the stems), slope (one line per item over two times) and
    bullet (the value bar over its target bar); the dots, target ticks, end labels and headings are marks."""
    cd = CategoryChartData()
    cd.categories = cats if kind != "slope" else spec["times"]
    for s_ in series:
        cd.add_series(s_.get("name") or " ", list(s_["values"]))
    side = kind == "bullet" or spec.get("side")
    ctype = XL_CHART_TYPE.LINE_MARKERS if kind == "slope" else XL_CHART_TYPE.BAR_CLUSTERED if side else XL_CHART_TYPE.COLUMN_CLUSTERED
    ch = slide.shapes.add_chart(ctype, x, y, w, h, cd).chart
    ch.font.size = Pt(8)
    ch.font.name = st.office_font()[0]
    ch.has_title = ch.has_legend = False
    plot = ch.plots[0]
    va = ch.value_axis
    va.has_major_gridlines = False
    va.visible = False
    _style_cat_axis(ch, st)
    _font(ch.category_axis.tick_labels.font, st, spec.get("px") or 16, st.c["ink"])
    if side:
        ch.category_axis.reverse_order = True
    if kind == "slope":
        ca = ch.category_axis                    # two upright guides, no labels: the headings are marks
        ca.tick_label_position = XL_TICK_LABEL_POSITION.NONE
        ca.format.line.fill.background()
        ca.has_major_gridlines = True
        ca.major_gridlines.format.line.color.rgb = _rgb(st.c["line"])
        for s_, sp in zip(plot.series, series):
            s_.smooth = False
            s_.format.line.color.rgb = _rgb(sp["color"])
            s_.format.line.width = Pt(2 if sp.get("bold") else 1.25)
            s_.marker.style, s_.marker.size = XL_MARKER_STYLE.CIRCLE, 6
            s_.marker.format.fill.solid()
            s_.marker.format.fill.fore_color.rgb = _rgb(sp["color"])
            s_.marker.format.line.color.rgb = _rgb(sp["color"])
        return ch
    if kind == "bullet":
        plot.overlap = 100
        ch.category_axis.format.line.fill.background()
        for s_, sp in zip(plot.series, series):
            s_.invert_if_negative = False
            s_.format.fill.solid()
            s_.format.fill.fore_color.rgb = _rgb(sp["color"])
            for j, col in enumerate(sp.get("point_colors") or []):
                if col != sp["color"]:
                    s_.points[j].format.fill.solid()
                    s_.points[j].format.fill.fore_color.rgb = _rgb(col)
        return ch
    s_, r = plot.series[0], float(spec.get("r") or 10)
    ch.category_axis.format.line.color.rgb = _rgb(spec.get("stem") or st.c["line"])
    s_.format.fill.background()
    s_.format.line.fill.background()
    if side:                                          # over columns the values are marks: they must clear the dots
        fmt = '"' + " " * max(2, round(r / 3.2)) + '"' + numfmt        # spaces keep the label clear of its dot
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format_is_linked = False
        dl.number_format = fmt
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
        _font(dl.font, st, spec.get("px") or 16, st.c["ink"], True)
        raw_hl = spec.get("highlight") or []
        for j in raw_hl if isinstance(raw_hl, (list, tuple)) else [raw_hl]:
            if isinstance(j, int):
                _value_label(s_.points[j], XL_LABEL_POSITION.OUTSIDE_END, fmt, st, spec, st.c["accent"], spec.get("px") or 16)
    _stem_bars(s_, spec.get("stem") or st.c["line"], 4)
    return ch


def _dumbbell(ch, spec, st, numfmt):
    """Before/after dots joined by a stem, natively: a line chart whose series draw no line, only
    circle markers, with high-low lines as the stems (they run from the lowest to the highest point
    of each category, which for two series is the stem). Value labels sit above the higher dot and
    below the lower one, as in the SVG; the change labels are text marks over the chart."""
    db = spec.get("dumbbell") or {}
    r = db.get("r") or [9, 11]
    paper = db.get("paper") or st.c["paper"]
    pcs = spec.get("point_colors") or []
    lp = db.get("label_points") or []
    series = spec["series"]
    plot = ch.plots[0]
    pairs = list(zip(series[0]["values"], series[1]["values"]))
    for k, (s_, sp) in enumerate(zip(plot.series, series)):
        s_.format.line.fill.background()
        mk = s_.marker
        mk.style = XL_MARKER_STYLE.CIRCLE
        mk.size = max(2, min(72, int(round(r[k]))))
        mk.format.fill.solid()
        mk.format.fill.fore_color.rgb = _rgb(sp.get("color") or st.series(k))
        mk.format.line.color.rgb = _rgb(paper)
        mk.format.line.width = E(2)
        for j, (a, b) in enumerate(pairs):
            v, other = (a, b) if k == 0 else (b, a)
            if v is None:
                continue
            if k == 1 and j < len(pcs) and pcs[j]:
                pm = s_.points[j].marker
                pm.style = XL_MARKER_STYLE.CIRCLE
                pm.size = mk.size
                pm.format.fill.solid()
                pm.format.fill.fore_color.rgb = _rgb(pcs[j])
                pm.format.line.color.rgb = _rgb(paper)
                pm.format.line.width = E(2)
            if not (j < len(lp) and lp[j]):
                continue
            up = other is None or v > other or (v == other and k == 1)
            dl = s_.points[j].data_label
            dl.position = XL_LABEL_POSITION.ABOVE if up else XL_LABEL_POSITION.BELOW
            _font(dl.font, st, 15, st.c["ink"] if k == 1 else st.c["muted"], k == 1)
            if spec.get("polish"):
                dl.font.name = st.office_font("num")[0]
            d = dl._get_or_add_dLbl()
            for old in d.findall(qn("c:numFmt")):
                d.remove(old)
            nf = etree.Element(qn("c:numFmt"))
            nf.set("formatCode", numfmt)
            nf.set("sourceLinked", "0")
            d.find(qn("c:idx")).addnext(nf)
    line_chart = ch._chartSpace.find(".//" + qn("c:lineChart"))
    hll = etree.Element(qn("c:hiLowLines"))
    sp_pr = etree.SubElement(hll, qn("c:spPr"))
    ln = etree.SubElement(sp_pr, qn("a:ln"))
    ln.set("w", str(int(E(db.get("stem_w", 6)))))
    ln.set("cap", "rnd")
    fill = etree.SubElement(ln, qn("a:solidFill"))
    etree.SubElement(fill, qn("a:srgbClr")).set("val", (db.get("stem") or st.c["line"]).lstrip("#")[:6].upper())
    etree.SubElement(ln, qn("a:round"))
    anchor = line_chart.find(qn("c:marker"))
    if anchor is None:
        anchor = line_chart.find(qn("c:axId"))
    anchor.addprevious(hll)
    va = ValueAxis(ch._chartSpace.valAx_lst[0])._element   # dots on band centres, as in the SVG
    if va.find(qn("c:crossBetween")) is None:
        cb = etree.Element(qn("c:crossBetween"))
        cb.set("val", "between")
        at = va.find(qn("c:crosses"))
        if at is None:
            at = va.find(qn("c:crossesAt"))
        (at.addnext(cb) if at is not None else va.append(cb))
    if spec.get("axis") is False:
        ch.value_axis.visible = False


def _value_label(pt, position, numfmt, st, spec, color, size):
    """One point's own value label (an end value or a highlight), in the chart's number format."""
    dl = pt.data_label
    dl.position = position
    _font(dl.font, st, size, color, True)
    if spec.get("polish"):
        dl.font.name = st.office_font("num")[0]
    d = dl._get_or_add_dLbl()       # carries showVal=1 already
    nf = etree.Element(qn("c:numFmt"))
    nf.set("formatCode", numfmt)
    nf.set("sourceLinked", "0")
    d.find(qn("c:idx")).addnext(nf)


def _payback(slide, spec, st, box, cats, fmt, numfmt):
    """Cash flow columns and the running total as a line on the same axes (a lineChart that shares the
    barChart's axis ids), natively. The payback marker and pill are text and line marks over it."""
    flows, cum = spec["series"][0], spec["series"][1]
    cd = CategoryChartData()
    cd.categories = cats
    cd.add_series(flows.get("name") or "Net cash flow", flows["values"])
    cd.add_series(cum.get("name") or "Cumulative", cum["values"])
    gf = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, *box, cd)
    ch = gf.chart
    ch.font.size = Pt(7.5)
    ch.font.name = st.office_font()[0]
    plot = ch.plots[0]
    plot.gap_width = 78
    s0 = plot.series[0]
    s0.invert_if_negative = False
    s0.format.fill.solid()
    s0.format.fill.fore_color.rgb = _rgb(flows.get("color") or st.series(0))
    for j, col in enumerate(flows.get("point_colors") or []):
        if col and j < len(cats):
            pt = s0.points[j]
            pt.format.fill.solid()
            pt.format.fill.fore_color.rgb = _rgb(col)
    if spec.get("labels", True) is not False:
        dl = s0.data_labels
        dl.show_value = True
        dl.number_format_is_linked = False
        dl.number_format = fmt
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
        _font(dl.font, st, 15, st.c["ink"], True)
        if spec.get("polish"):
            dl.font.name = st.office_font("num")[0]
        inside = {"inEnd": XL_LABEL_POSITION.INSIDE_END, "ctr": XL_LABEL_POSITION.CENTER, "inBase": XL_LABEL_POSITION.INSIDE_BASE}
        for j, pos in enumerate(spec.get("label_pos") or []):      # moved inside its bar, off the running total
            if pos in inside and j < len(cats):
                _value_label(s0.points[j], inside[pos], fmt, st, spec, on_color((flows.get("point_colors") or [st.series(0)] * len(cats))[j]), 15)
    va = ch.value_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = _rgb(st.c["line"])
    va.format.line.fill.background()
    va.tick_labels.number_format_is_linked = False
    va.tick_labels.number_format = fmt
    _font(va.tick_labels.font, st, 15, st.c["muted"])
    va.major_tick_mark = XL_TICK_MARK.NONE
    _style_cat_axis(ch, st)
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.TOP
    ch.legend.include_in_layout = False
    _font(ch.legend.font, st, 15, st.c["muted"])
    # move the running total into a line chart on the same two axes
    cs = ch._chartSpace
    pa = cs.find(".//" + qn("c:plotArea"))
    bar = pa.find(qn("c:barChart"))
    ser = bar.findall(qn("c:ser"))[1]
    bar.remove(ser)
    for tag in ("c:invertIfNegative", "c:dLbls", "c:dPt"):
        for e in ser.findall(qn(tag)):
            ser.remove(e)
    col = (cum.get("color") or st.c["accent"]).lstrip("#")
    for e in ser.findall(qn("c:spPr")):
        ser.remove(e)
    sp = etree.fromstring(
        f'<c:spPr xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        f'<a:ln w="{int(E(3))}"><a:solidFill><a:srgbClr val="{col}"/></a:solidFill><a:round/></a:ln></c:spPr>')
    ser.find(qn("c:tx")).addnext(sp)
    paper = (st.c["paper"] if not st.dark else st.c["card"]).lstrip("#")
    mk = etree.fromstring(
        f'<c:marker xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        f'<c:symbol val="circle"/><c:size val="6"/><c:spPr><a:solidFill><a:srgbClr val="{paper}"/></a:solidFill>'
        f'<a:ln w="{int(E(2.5))}"><a:solidFill><a:srgbClr val="{col}"/></a:solidFill></a:ln></c:spPr></c:marker>')
    sp.addnext(mk)
    last = len(cum["values"]) - 1
    num_font = st.office_font("num")[0] if spec.get("polish") else st.office_font()[0]
    dls = etree.fromstring(
        f'<c:dLbls xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        f'<c:dLbl><c:idx val="{last}"/><c:numFmt formatCode="{esc_attr(numfmt)}" sourceLinked="0"/><c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>'
        f'<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="850" b="1"><a:solidFill><a:srgbClr val="{col}"/></a:solidFill>'
        f'<a:latin typeface="{esc_attr(num_font)}"/></a:defRPr></a:pPr><a:endParaRPr lang="en-US"/></a:p></c:txPr>'
        f'<c:dLblPos val="r"/><c:showLegendKey val="0"/><c:showVal val="1"/><c:showCatName val="0"/><c:showSerName val="0"/>'
        f'<c:showPercent val="0"/><c:showBubbleSize val="0"/></c:dLbl>'
        f'<c:showLegendKey val="0"/><c:showVal val="0"/><c:showCatName val="0"/><c:showSerName val="0"/><c:showPercent val="0"/>'
        f'<c:showBubbleSize val="0"/></c:dLbls>')
    mk.addnext(dls)
    etree.SubElement(ser, qn("c:smooth")).set("val", "0")
    lc = etree.Element(qn("c:lineChart"))
    etree.SubElement(lc, qn("c:grouping")).set("val", "standard")
    etree.SubElement(lc, qn("c:varyColors")).set("val", "0")
    lc.append(ser)
    etree.SubElement(lc, qn("c:marker")).set("val", "1")
    for ax in bar.findall(qn("c:axId")):
        etree.SubElement(lc, qn("c:axId")).set("val", ax.get("val"))
    bar.addnext(lc)
    return ch


def _seg_high(v, spec, h, st) -> bool:
    """Whether a stacked segment is tall enough for its label (the browser's rule in charts._bars_core)."""
    fr = spec.get("frame") or {}
    if not isinstance(v, (int, float)):
        return False
    if fr.get("plot") and fr.get("y") and fr["y"][1] != fr["y"][0]:
        span, plot = fr["y"][1] - fr["y"][0], fr["plot"][3] * h
    else:       # no pinned plot: PowerPoint scales the axis itself, a little above the tallest stack
        bars = [q.get("values") or [] for q in spec.get("series", []) if q.get("type") != "line"]
        span = max((sum(abs(x) for x in col if isinstance(x, (int, float))) for col in zip(*bars)), default=0) * 1.1
        plot = h * 0.8
    return not span or abs(v) / span * plot > st.t["small"] + 6


def _point_labels(s_, lp, number_format, position, st, spec, color):
    """Series data labels on the categories value_labels keeps; the others are deleted one by one
    (a series-level c:dLbls overrides the plot's, so it carries the full label settings)."""
    dls = s_.data_labels
    dls.show_value = True
    dls.number_format_is_linked = False
    dls.number_format = number_format
    dls.position = position
    _font(dls.font, st, 16, color, True)
    if spec.get("polish"):
        dls.font.name = st.office_font("num")[0]
    el = dls._element
    for j, on in enumerate(lp):
        if on:
            continue
        d = el._insert_dLbl_in_sequence(j)
        for child in list(d):
            if child.tag != qn("c:idx"):
                d.remove(child)
        etree.SubElement(d, qn("c:delete")).set("val", "1")


def _manual_layout(ch, box):
    """Pin the inner plot area to a box given as fractions of the chart frame."""
    plot_area = ch._chartSpace.find(".//" + qn("c:plotArea"))
    layout = plot_area.find(qn("c:layout"))
    if layout is None:
        layout = etree.Element(qn("c:layout"))
        plot_area.insert(0, layout)
    for child in list(layout):
        layout.remove(child)
    manual = etree.SubElement(layout, qn("c:manualLayout"))
    etree.SubElement(manual, qn("c:layoutTarget")).set("val", "inner")
    etree.SubElement(manual, qn("c:xMode")).set("val", "edge")
    etree.SubElement(manual, qn("c:yMode")).set("val", "edge")
    for key, val in zip(("c:x", "c:y", "c:w", "c:h"), box):
        etree.SubElement(manual, qn(key)).set("val", f"{val:.4f}")


def _fit_frame(ch, spec):
    """Same plot box, value range and bar gap as the SVG, so the native marks land on the bars."""
    fr = spec["frame"]
    _manual_layout(ch, fr["plot"])
    # chart.value_axis is the second valAx when there are two (a combo's secondary); use the first
    primary = ValueAxis(ch._chartSpace.valAx_lst[0])
    lo, hi = fr["y"]
    if hi > lo:
        primary.minimum_scale, primary.maximum_scale = lo, hi
        if fr.get("step"):
            primary.major_unit = fr["step"]
    if fr.get("gap") is not None and spec["chart"] in ("column", "stacked", "combo", "hbar", "waterfall", "bullet", "payback"):
        ch.plots[0].gap_width = max(0, min(500, int(fr["gap"])))
    if fr.get("mid"):  # line points sit on the plot edges, as in the SVG
        va = primary._element
        for old in va.findall(qn("c:crossBetween")):
            va.remove(old)
        cb = etree.Element(qn("c:crossBetween"))
        cb.set("val", "midCat")
        anchor = va.find(qn("c:crosses"))
        if anchor is None:
            anchor = va.find(qn("c:crossesAt"))
        (anchor.addnext(cb) if anchor is not None else va.append(cb))
    if fr.get("y2"):
        # PowerPoint draws a series on a deleted value axis with the other axis's scale, so with two
        # pinned ranges both axes stay, hidden: no labels, no tick marks, no line.
        for ax in ch._chartSpace.findall(".//" + qn("c:valAx")):
            ax.find(qn("c:delete")).set("val", "0")
            for g in ax.findall(qn("c:majorGridlines")):
                ax.remove(g)
            for tag, val in (("c:majorTickMark", "none"), ("c:tickLblPos", "none")):
                el = ax.find(qn(tag))
                if el is not None:
                    el.set("val", val)
            vax = ValueAxis(ax)
            vax.format.line.fill.background()
        for ax in ch._chartSpace.findall(".//" + qn("c:valAx")):
            if ax.find(qn("c:axId")).get("val") == "50020002":
                sc = ax.find(qn("c:scaling"))
                for tag in ("c:max", "c:min"):
                    for old in sc.findall(qn(tag)):
                        sc.remove(old)
                etree.SubElement(sc, qn("c:max")).set("val", repr(float(fr["y2"][1])))
                etree.SubElement(sc, qn("c:min")).set("val", repr(float(fr["y2"][0])))


def _add_marks(slide, it, st):
    """Chart annotations as native shapes: connectors and freeforms (with arrowheads) for lines,
    rounded rectangles with live text for pills and notes, ovals for dots."""
    spec = it["spec"]
    sw_, sh_ = spec.get("size") or [it["w"], it["h"]]
    kx, ky = it["w"] / (sw_ or 1), it["h"] / (sh_ or 1)

    def P(x, y):
        return it["x"] + x * kx, it["y"] + y * ky
    # shapes of the kinds that draw themselves carry no theme style: every fill and line is said, so no theme shadow
    bare = spec.get("chart") in (None, "lollipop", "slope", "bullet", "waffle", "sankey")
    for m in spec["marks"]:
        t = m.get("t")
        if t == "line":
            pts = [P(x, y) for x, y in m["pts"]]
            if len(pts) == 2:
                sh = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, E(pts[0][0]), E(pts[0][1]), E(pts[1][0]), E(pts[1][1]))
            else:
                fb = slide.shapes.build_freeform(E(pts[0][0]), E(pts[0][1]), scale=1.0)
                fb.add_line_segments([(E(a), E(b)) for a, b in pts[1:]], close=False)
                sh = fb.convert_to_shape()
                sh.fill.background()
            sh.line.color.rgb = _rgb(m["color"])
            sh.line.width = E(m.get("w", 1.2))
            if m.get("dash"):
                sh.line.dash_style = MSO_LINE_DASH_STYLE.DASH
            if m.get("arrow"):
                ln = sh.line._get_or_add_ln()
                tail = etree.SubElement(ln, qn("a:tailEnd"))
                tail.set("type", "triangle")
                tail.set("w", "med")
                tail.set("len", "med")
            sh.shadow.inherit = False
        elif t == "pill":
            bx, by, bw, bh = m["box"]
            x0, y0 = P(bx, by)
            w, h = bw * kx, bh * ky
            sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, E(x0), E(y0), E(w), E(h))
            sh.adjustments[0] = max(0.0, min(0.5, m.get("r", h / 2) / max(min(w, h), 1)))
            set_fill(sh, m["fill"])
            if m.get("stroke"):
                set_line(sh, m["stroke"], m.get("sw", 1.2))
            else:
                sh.line.fill.background()
            sh.shadow.inherit = False
            tf = sh.text_frame
            tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
            tf.word_wrap = False
            tf.auto_size = MSO_AUTO_SIZE.NONE
            tf.vertical_anchor = MSO_ANCHOR.MIDDLE
            latin = st.office_font("num")[0] if m.get("mono") else st.office_font()[0]
            for k, line in enumerate(m.get("lines") or [""]):
                p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
                p.alignment = PP_ALIGN.CENTER
                run = p.add_run()
                run.text = line
                _font(run.font, st, m.get("px", 15), m["color"], bool(m.get("bold")))
                run.font.name = latin
                rPr = run._r.get_or_add_rPr()
                ea = etree.Element(qn("a:ea"))
                ea.set("typeface", st.office_font()[1])
                rPr.find(qn("a:latin")).addnext(ea)
        elif t == "dot":
            (cx, cy), r = P(*m["c"]), m["r"] * kx
            sh = slide.shapes.add_shape(MSO_SHAPE.OVAL, E(cx - r), E(cy - r), E(2 * r), E(2 * r))
            set_fill(sh, m["fill"])
            if m.get("stroke"):
                set_line(sh, m["stroke"], m.get("sw", 1))
            else:
                sh.line.fill.background()
            sh.shadow.inherit = False
        elif t in ("ell", "poly", "cells"):
            if t == "ell":
                (x0, y0), (w, h) = P(*m["box"][:2]), (m["box"][2] * kx, m["box"][3] * ky)
                sh = slide.shapes.add_shape(MSO_SHAPE.OVAL, E(x0), E(y0), E(w), E(h))
            else:
                rings = [m["pts"]] if t == "poly" else [[(a, b), (a + c, b), (a + c, b + d), (a, b + d)] for a, b, c, d in m["rects"]]
                fb = None
                for ring in rings:
                    pts = [(E(a), E(b)) for a, b in (P(*q) for q in ring)]
                    if fb is None:
                        fb = slide.shapes.build_freeform(*pts[0], scale=1.0)
                    else:
                        fb.move_to(*pts[0])
                    fb.add_line_segments(pts[1:], close=True)
                sh = fb.convert_to_shape()
            if m.get("fill"):
                set_fill(sh, m["fill"])
                _alpha(sh.fill._xPr.find(qn("a:solidFill")), float(m.get("alpha", 1)))
            else:
                sh.fill.background()
            if m.get("stroke") and m.get("sw"):
                set_line(sh, m["stroke"], m["sw"], "dashed" if m.get("dash") else None)
            else:
                sh.line.fill.background()
            sh.shadow.inherit = False
        elif t == "text":
            _mark_text(slide, m, P, kx, ky, st)
            continue
        if bare:
            for el in sh._element.findall(qn("p:style")):
                sh._element.remove(el)


def _mark_text(slide, m, P, kx, ky, st):
    """Lines of a drawn label as one text box, one paragraph a line, aligned in its box."""
    (x0, y0), w, h = P(*m["box"][:2]), m["box"][2] * kx, m["box"][3] * ky
    al = m.get("align", "left")
    slack = 14                                      # Office sets text a little wider: room on the free side
    x0 -= {"left": 0, "right": slack}.get(al, slack / 2)
    tf = slide.shapes.add_textbox(E(x0), E(y0), E(w + slack), E(h)).text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.word_wrap, tf.auto_size, tf.vertical_anchor = False, MSO_AUTO_SIZE.NONE, MSO_ANCHOR.MIDDLE
    for k, line in enumerate(m["lines"]):
        p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
        p.alignment = {"left": PP_ALIGN.LEFT, "right": PP_ALIGN.RIGHT}.get(al, PP_ALIGN.CENTER)
        p.line_spacing = Pt(m["lh"] * 0.5)
        run = p.add_run()
        run.text = line
        _font(run.font, st, m["px"], m["color"], bool(m.get("bold")))
        run.font.name = st.office_font("num" if m.get("mono") else "body")[0]
        ea = etree.Element(qn("a:ea"))
        ea.set("typeface", st.office_font()[1])
        run._r.get_or_add_rPr().find(qn("a:latin")).addnext(ea)


def _auto_dec(spec):
    """Decimals for native labels and axes. With none given, the SVG prints each value on its own
    (util.fmt_num: whole numbers bare); one format has to cover the series, so take the most any
    value needs: 0 when all are whole or 100+, else 1, or 2 for fractions under 1 (more when it would read 0)."""
    dec = spec.get("decimals")
    if dec is not None:
        return dec
    vals = [v for s_ in spec.get("series", []) for v in s_.get("values", []) if isinstance(v, (int, float)) and not isinstance(v, bool)]
    need = [0 if float(v).is_integer() or abs(v) >= 100 else (1 if abs(v) >= 1 else 2 if abs(v) >= .01 else places(v)) for v in vals]
    return max(need or [0])


def _numfmt(decimals):
    return "#,##0" if decimals == 0 else ("#,##0.0" if decimals in (None, 1) else "#,##0." + "0" * decimals)


def _add_points(slide, spec, st, it):
    """Native XY scatter or bubble chart. The plot box, axis ranges and quadrant split are the ones the
    SVG used, so the dashed quadrant lines and their names (drawn as shapes) sit where the browser put them."""
    pts = spec.get("points") or []
    bubble = bool(spec.get("bubble"))
    cd = BubbleChartData() if bubble else XyChartData()
    ser_data = cd.add_series(" ")
    for p in pts:
        if bubble:
            ser_data.add_data_point(p["x"], p["y"], p.get("size") or 1)
        else:
            ser_data.add_data_point(p["x"], p["y"])
    x, y, w, h = E(it["x"]), E(it["y"]), E(it["w"]), E(it["h"])
    gf = slide.shapes.add_chart(XL_CHART_TYPE.BUBBLE if bubble else XL_CHART_TYPE.XY_SCATTER, x, y, w, h, cd)
    ch = gf.chart
    ch.has_legend = False
    ch.font.size = Pt(7.5)
    ch.font.name = st.office_font()[0]
    plot = ch.plots[0]
    if bubble:
        plot.bubble_scale = 70
    ser = plot.series[0]
    if not bubble:
        ser.format.line.fill.background()
        ser.marker.style = XL_MARKER_STYLE.CIRCLE
        ser.marker.size = 12
    for j, (pt, p) in enumerate(zip(ser.points, pts)):
        col = _rgb(p.get("color") or st.series(0))
        if bubble:
            pt.format.fill.solid()
            pt.format.fill.fore_color.rgb = col
            _alpha(pt.format.fill._xPr.find(qn("a:solidFill")), 0.78)
            pt.format.line.color.rgb = _rgb(st.c["paper"])
        else:
            pt.marker.style = XL_MARKER_STYLE.CIRCLE
            pt.marker.size = 12
            pt.marker.format.fill.solid()
            pt.marker.format.fill.fore_color.rgb = col
            pt.marker.format.line.color.rgb = _rgb(st.c["paper"])
        if p.get("label") and spec.get("labels", True):
            dl = pt.data_label
            dl.has_text_frame = True
            dl.text_frame.text = str(p["label"])
            # the side the SVG chose so labels clear each other (charts._point_label)
            dl.position = {"l": XL_LABEL_POSITION.LEFT, "t": XL_LABEL_POSITION.ABOVE,
                           "b": XL_LABEL_POSITION.BELOW}.get(p.get("pos"), XL_LABEL_POSITION.RIGHT)
            _font(dl.font, st, 15, st.c["ink"])
            for run in dl.text_frame.paragraphs[0].runs:
                _font(run.font, st, 15, st.c["ink"], j in (spec.get("highlight") or []))
    xt, yt = spec.get("x_ticks") or [None, None], spec.get("y_ticks") or [None, None]
    steps = (spec.get("x_step"), spec.get("y_step"))
    for axis, (lo, hi), dec, step in ((ch.category_axis, xt, spec.get("x_decimals"), steps[0]),
                                      (ch.value_axis, yt, spec.get("y_decimals"), steps[1])):
        if lo is not None and hi is not None:
            axis.minimum_scale, axis.maximum_scale = lo, hi
        if step:
            axis.major_unit = step
        axis.crosses = XL_AXIS_CROSSES.MINIMUM
        axis.major_tick_mark = XL_TICK_MARK.NONE
        axis.tick_labels.number_format_is_linked = False
        axis.tick_labels.number_format = _numfmt(dec)
        _font(axis.tick_labels.font, st, 15, st.c["muted"])
        axis.format.line.color.rgb = _rgb(st.c["line"])
    ch.category_axis.has_major_gridlines = False
    ch.value_axis.has_major_gridlines = True
    ch.value_axis.major_gridlines.format.line.color.rgb = _rgb(st.c["line"])
    box = spec.get("box") or [0.08, 0.06, 0.88, 0.82]
    _manual_layout(ch, box)
    bx, by, bw, bh = (it["x"] + box[0] * it["w"], it["y"] + box[1] * it["h"], box[2] * it["w"], box[3] * it["h"])

    def note(text, left, top, width, align, bold=False):
        tb = slide.shapes.add_textbox(E(left), E(top), E(width), E(26))
        tf = tb.text_frame
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.word_wrap = False
        para = tf.paragraphs[0]
        para.text = text
        para.alignment = align
        _font(para.runs[0].font, st, 15, st.c["muted"], bold)
    if spec.get("y_label"):
        note(str(spec["y_label"]), bx, by - 34, bw / 2, PP_ALIGN.LEFT, True)
    if spec.get("x_label"):
        note(str(spec["x_label"]), bx + bw / 2, it["y"] + it["h"] - 26, bw / 2, PP_ALIGN.RIGHT, True)
    split = spec.get("split")
    if split and None not in xt and None not in yt:
        qx = bx + bw * (split[0] - xt[0]) / ((xt[1] - xt[0]) or 1)
        qy = by + bh * (1 - (split[1] - yt[0]) / ((yt[1] - yt[0]) or 1))
        for x1, y1, x2, y2 in ((qx, by, qx, by + bh), (bx, qy, bx + bw, qy)):
            ln = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, E(x1), E(y1), E(x2), E(y2))
            ln.line.color.rgb = _rgb(st.c["muted"])
            ln.line.width = Pt(0.75)
            ln.line.dash_style = MSO_LINE_DASH_STYLE.DASH
        spots = ((bx + 10, by + 6, PP_ALIGN.LEFT), (bx + bw / 2 - 10, by + 6, PP_ALIGN.RIGHT),
                 (bx + 10, by + bh - 34, PP_ALIGN.LEFT), (bx + bw / 2 - 10, by + bh - 34, PP_ALIGN.RIGHT))
        for name, (left, top, align) in zip(spec.get("quadrant_names") or [], spots):
            note(str(name), left, top, bw / 2, align, True)


def _style_cat_axis(ch, st):
    ca = ch.category_axis
    ca.format.line.color.rgb = _rgb(st.c["muted"] if not st.dark else st.c["line"])
    ca.major_tick_mark = XL_TICK_MARK.NONE
    ca.has_major_gridlines = False
    ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW   # at the plot edge, as in the SVG, even when bars go below zero
    _font(ca.tick_labels.font, st, 15, st.c["muted"])


def _make_combo(ch, series, st, spec=None):
    """Move the line-typed series out of barChart into a lineChart on a secondary axis. In the report
    look (line_band) the line sits in its own band above the bars, labelled, with no right axis."""
    spec = spec or {}
    band = bool(spec.get("line_band"))
    units = list(spec.get("line_units") or [])
    cs = ch._chartSpace
    plot_area = cs.find(".//" + qn("c:plotArea"))
    bar = plot_area.find(qn("c:barChart"))
    sers = bar.findall(qn("c:ser"))
    line_idx = [i for i, s in enumerate(series) if s.get("type") == "line"]
    if not line_idx:
        return
    lc = etree.SubElement(plot_area, qn("c:lineChart"))
    bar.addnext(lc)
    etree.SubElement(lc, qn("c:grouping")).set("val", "standard")
    etree.SubElement(lc, qn("c:varyColors")).set("val", "0")
    for i in line_idx:
        ser = sers[i]
        bar.remove(ser)
        for tag in ("c:invertIfNegative", "c:dLbls"):
            for e in ser.findall(qn(tag)):
                ser.remove(e)
        col = (series[i].get("color") or st.series(i)).lstrip("#")
        sp = ser.find(qn("c:spPr"))
        if sp is not None:
            ser.remove(sp)
        sp = etree.Element(qn("c:spPr"))
        ln = etree.SubElement(sp, qn("a:ln"))
        ln.set("w", "28575")
        sf = etree.SubElement(ln, qn("a:solidFill"))
        etree.SubElement(sf, qn("a:srgbClr")).set("val", col)
        ser.find(qn("c:tx")).addnext(sp)
        mk = etree.Element(qn("c:marker"))
        etree.SubElement(mk, qn("c:symbol")).set("val", "circle")
        etree.SubElement(mk, qn("c:size")).set("val", "7")
        msp = etree.SubElement(mk, qn("c:spPr"))
        msf = etree.SubElement(msp, qn("a:solidFill"))
        etree.SubElement(msf, qn("a:srgbClr")).set("val", "FFFFFF")
        mln = etree.SubElement(msp, qn("a:ln"))
        mln.set("w", "22225")
        mlf = etree.SubElement(mln, qn("a:solidFill"))
        etree.SubElement(mlf, qn("a:srgbClr")).set("val", col)
        sp.addnext(mk)
        if band:
            u = units.pop(0) if units else ""
            code = "0.0" + ("\\%" if u == "%" else (f'"{u}"' if u else ""))
            num_font = st.office_font("num")[0]
            dl = etree.fromstring(
                f'<c:dLbls xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                f'<c:numFmt formatCode="{esc_attr(code)}" sourceLinked="0"/><c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>'
                f'<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="750" b="1"><a:solidFill><a:srgbClr val="{col}"/></a:solidFill>'
                f'<a:latin typeface="{esc_attr(num_font)}"/></a:defRPr></a:pPr><a:endParaRPr lang="en-US"/></a:p></c:txPr>'
                f'<c:dLblPos val="t"/><c:showLegendKey val="0"/><c:showVal val="1"/><c:showCatName val="0"/><c:showSerName val="0"/>'
                f'<c:showPercent val="0"/><c:showBubbleSize val="0"/></c:dLbls>')
            for j, q in sorted(((int(k), q) for k, q in (series[i].get("label_pos") or {}).items()), reverse=True):   # off the line
                d = etree.fromstring(etree.tostring(dl))
                d.tag = qn("c:dLbl")
                ix = etree.Element(qn("c:idx"))
                ix.set("val", str(j))
                d.insert(0, ix)
                d.find(qn("c:dLblPos")).set("val", q)
                dl.insert(0, d)
            mk.addnext(dl)
        etree.SubElement(ser, qn("c:smooth")).set("val", "0")
        lc.append(ser)
    etree.SubElement(lc, qn("c:marker")).set("val", "1")
    etree.SubElement(lc, qn("c:axId")).set("val", "50020001")
    etree.SubElement(lc, qn("c:axId")).set("val", "50020002")
    last_ax = plot_area.findall(qn("c:valAx"))[-1]
    cat2 = etree.fromstring(
        f'<c:catAx xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"><c:axId val="50020001"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
        f'<c:delete val="1"/><c:axPos val="b"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
        f'<c:crossAx val="50020002"/><c:crosses val="autoZero"/><c:auto val="1"/><c:lblAlgn val="ctr"/><c:lblOffset val="100"/><c:noMultiLvlLbl val="0"/></c:catAx>')
    val2 = etree.fromstring(
        f'<c:valAx xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        f'<c:axId val="50020002"/><c:scaling><c:orientation val="minMax"/></c:scaling><c:delete val="0"/><c:axPos val="r"/>'
        f'<c:numFmt formatCode="0.0" sourceLinked="0"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
        f'<c:spPr><a:ln><a:noFill/></a:ln></c:spPr><c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="750"><a:solidFill><a:srgbClr val="{st.c["muted"].lstrip("#")}"/></a:solidFill></a:defRPr></a:pPr><a:endParaRPr lang="en-US"/></a:p></c:txPr>'
        f'<c:crossAx val="50020001"/><c:crosses val="max"/><c:crossBetween val="between"/></c:valAx>')
    last_ax.addnext(cat2)
    cat2.addnext(val2)
    if band:  # hidden but kept: PowerPoint plots a series on the primary scale when its axis is deleted
        val2.find(qn("c:tickLblPos")).set("val", "none")


def esc_attr(s) -> str:
    return str(s).replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


# ---------------------------------------------------------------- theme fonts

def set_theme_fonts(prs, st):
    master = prs.slide_masters[0]
    theme = master.part.part_related_by(RT.THEME)
    root = etree.fromstring(theme.blob)
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    for kind, role in (("a:majorFont", "display"), ("a:minorFont", "body")):
        f = root.find(f".//{kind}", ns)
        if f is None:
            continue
        latin, ea = st.office_font(role)
        f.find("a:latin", ns).set("typeface", latin)
        f.find("a:ea", ns).set("typeface", ea)
    theme._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def set_theme_colors(prs, st):
    """Brand and pack colours into the theme, so PowerPoint's colour picker, Designer and Copilot
    offer the deck's own palette: accent 1 to 6 in priority order, text and background."""
    master = prs.slide_masters[0]
    theme = master.part.part_related_by(RT.THEME)
    root = etree.fromstring(theme.blob)
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    scheme = root.find(".//a:clrScheme", ns)
    if scheme is None:
        return
    c = st.c
    accents = [c["accent"]] + [x for x in c["series"] if x.lower() != c["accent"].lower()]
    accents = (accents + ["#A6ADB4"] * 6)[:6]
    want = {"dk1": c["ink"], "lt1": c["paper"] if not st.dark else "#FFFFFF", "dk2": c.get("accent2") if str(c.get("accent2", "")).startswith("#") else c["ink"],
            "lt2": c["card"] if str(c.get("card", "")).startswith("#") else c["paper"],
            **{f"accent{i + 1}": a for i, a in enumerate(accents)}, "hlink": c["accent"], "folHlink": c["muted"]}
    for k, v in want.items():
        el = scheme.find(f"a:{k}", ns)
        if el is None or not str(v).startswith("#"):
            continue
        for ch in list(el):
            el.remove(ch)
        etree.SubElement(el, "{%s}srgbClr" % ns["a"]).set("val", v.lstrip("#").upper()[:6])
    if st.brand.get("name"):
        scheme.set("name", st.brand["name"][:60])
        root.set("name", st.brand["name"][:60])
    theme._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


# ---------------------------------------------------------------- transitions

def set_transition(slide, kind, si):
    """fade, push, wipe or morph (motion.transition_xml). Morph is PowerPoint's own form with a fade
    fallback; shapes named "!!<id>-<n>" pair up across slides, so a block that keeps its morph id
    moves, grows or changes text smoothly. The first slide gets none."""
    xml = motion.transition_xml(kind) if si else None
    if not xml:
        return
    sld = slide._element
    el = etree.fromstring(xml)
    # schema order: cSld, clrMapOvr, transition, timing, extLst
    anchor = sld.find(qn("p:clrMapOvr"))
    if anchor is None:
        anchor = sld.find(qn("p:cSld"))
    anchor.addnext(el)


def set_timing(slide, anims, shapes: dict) -> list[str]:
    """p:timing for the slide's animations, after the transition (schema order). Returns notes."""
    xml, notes = motion.timing_xml(anims, shapes)
    if not xml:
        return notes
    sld = slide._element
    el = etree.fromstring(xml)
    anchor = None
    for tag in (qn("p:transition"), "{%s}AlternateContent" % motion.MC, qn("p:clrMapOvr"), qn("p:cSld")):
        anchor = sld.find(tag)
        if anchor is not None:
            break
    anchor.addnext(el)
    return notes


# ---------------------------------------------------------------- main


def flat(prs) -> None:
    """A shape without a shadow of its own points at no theme effect either: PowerPoint honours the empty effect list, other office
    programs draw the theme's shadow all the same."""
    for sl in prs.slides:
        for st in sl._element.iter(qn("p:style")):
            sp, ref = st.getparent().find(qn("p:spPr")), st.find(qn("a:effectRef"))
            lst = sp.find(qn("a:effectLst")) if sp is not None else None
            if ref is not None and lst is not None and not len(lst):
                ref.set("idx", "0")


def export(page, spec, info, st) -> tuple[bytes, list]:
    prs = Presentation()
    page_h = info.get("page_h") or 1080
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(int(round(EMU_PER_PX * page_h)))
    set_theme_fonts(prs, st)
    set_theme_colors(prs, st)
    blank = prs.slide_layouts[6]
    fallbacks = []
    allowed = set(info.get("_image_files") or ())
    for si, s in enumerate(spec["slides"]):
        budget_check(f"slide {si + 1} pptx", si + 1, len(spec["slides"]))
        st_s = slide_style(st, si, s.get("layout", "auto"))
        items = BR.extract(page, si)
        slide = prs.slides.add_slide(blank)
        mcount, tshapes = {}, {}
        for idx, it in enumerate(items):
            k = it["kind"]
            before = len(slide.shapes)
            if k == "bg":
                hexc, _ = css_color(it["color"])
                if hexc:
                    slide.background.fill.solid()
                    slide.background.fill.fore_color.rgb = RGBColor.from_string(hexc)
            elif k == "box":
                add_box(slide, it, st_s)
            elif k == "text":
                add_text(slide, it, st_s)
            elif k == "chart":
                add_chart(slide, it, st_s)
            elif k == "table":
                add_table(slide, it, st_s)
            elif k == "spark":
                add_spark(slide, it)
            elif k == "shape" and it["shape"].get("marks") is not None:      # diagram geometry (diagrams_more)
                _add_marks(slide, {**it, "spec": it["shape"]}, st_s)
            elif k == "shape":
                from .shapes import add_pptx_shape
                add_pptx_shape(slide, it, st_s, page=page, si=si, fallbacks=fallbacks, allowed=allowed)
            elif k == "image":
                add_image(slide, it, page, si, idx, fallbacks, allowed)
            elif k == "pic":
                png = BR.element_png(page, si, idx)
                add_picture_bytes(slide, png, it)
                fb_entry = {"slide": si + 1, "kind": "picture", "why": it.get("why", "complex art"),
                            "box": [round(it["x"]), round(it["y"]), round(it["w"]), round(it["h"])]}
                if it.get("prim"):
                    fb_entry["prim"] = it["prim"]
                fallbacks.append(fb_entry)
            if it.get("tgt"):
                tshapes.setdefault(it["tgt"], []).extend(shp.shape_id for shp in list(slide.shapes)[before:])
            if it.get("morph"):
                for shp in list(slide.shapes)[before:]:
                    n = mcount[it["morph"]] = mcount.get(it["morph"], 0) + 1
                    shp.name = f"!!{it['morph']}-{n}"
        set_transition(slide, s.get("transition", (spec.get("style") or {}).get("transition")), si)
        set_timing(slide, s.get("animations"), tshapes)   # a target with no shape is skipped
        if s.get("notes"):
            slide.notes_slide.notes_text_frame.text = s["notes"]
    bio = io.BytesIO()
    flat(prs)
    prs.save(bio)
    sz = (spec.get("meta") or {}).get("slide_size")
    if isinstance(sz, dict) and isinstance(sz.get("w"), int) and sz["w"] != 12192000:
        return scale_pptx(bio.getvalue(), sz["w"] / 12192000, sz["w"], int(sz["h"])), fallbacks
    return bio.getvalue(), fallbacks


# Every length and type size in a deck's slides and charts, scaled as one: a page built 13.333 in wide becomes the
# original's own slide size (a 10 in 4:3 deck, a custom size in cm) with nothing moving relative to anything else.
_SCALE_ATTRS = {"off": ("x", "y"), "ext": ("cx", "cy"), "chOff": ("x", "y"), "chExt": ("cx", "cy"), "ln": ("w",),
                "bodyPr": ("lIns", "tIns", "rIns", "bIns"), "pPr": ("marL", "indent"), "gridCol": ("w",), "tr": ("h",),
                "tcPr": ("marL", "marR", "marT", "marB"), "rPr": ("sz", "spc"), "defRPr": ("sz", "spc"),
                "endParaRPr": ("sz", "spc"), "spcPts": ("val",), "buSzPts": ("val",),
                "outerShdw": ("dist", "blurRad"), "innerShdw": ("dist", "blurRad"), "lnL": ("w",), "lnR": ("w",),
                "lnT": ("w",), "lnB": ("w",)}


def scale_pptx(data: bytes, f: float, w: int, h: int) -> bytes:
    import zipfile
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for item in src.infolist():
            blob = src.read(item.filename)
            name = item.filename
            if name.endswith(".xml") and (name.startswith(("ppt/slides/slide", "ppt/charts/chart")) or name == "ppt/presentation.xml"):
                root = etree.fromstring(blob)
                if name == "ppt/presentation.xml":
                    sz = root.find(qn("p:sldSz"))
                    sz.set("cx", str(w))
                    sz.set("cy", str(h))
                else:
                    for el in root.iter():
                        tag = el.tag.split("}")[-1] if isinstance(el.tag, str) else ""
                        for a in _SCALE_ATTRS.get(tag, ()):
                            v = el.get(a)
                            if v is not None and re.fullmatch(r"-?\d+", v):
                                nv = int(round(int(v) * f))
                                if a == "sz":
                                    nv = max(100, nv)
                                el.set(a, str(nv))
                blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            z.writestr(item, blob)
    return out.getvalue()
