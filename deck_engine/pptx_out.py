"""Native PPTX from browser-measured positions plus the spec's semantics.

Text -> one editable text box per element (whole paragraphs, not one box per line).
Charts -> native PowerPoint charts with an embedded workbook (combo and waterfall included).
Tables -> native tables. Sparklines -> native freeform lines. Photos -> native pictures with crop.
Only diagram geometry, generated art and gradient scrims become pictures, and each one is listed."""
from __future__ import annotations

import io
import re
from copy import deepcopy

from lxml import etree
from pptx import Presentation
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
from .util import EMU_PER_PX

PORTABLE = {"Bodoni FLF": "Georgia", "Didot": "Georgia", "Inter": "Segoe UI", "Helvetica Neue": "Arial"}
CJK_FONTS = ("Microsoft YaHei", "SimSun", "SimHei", "STZhongsong", "FangSong", "KaiTi", "STSong", "Noto Sans CJK SC", "Source Han Sans SC")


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


def set_line(shape, css, w_px):
    hexc, a = css_color(css)
    if not hexc or w_px <= 0 or a < 0.02:
        shape.line.fill.background()
        return
    shape.line.color.rgb = RGBColor.from_string(hexc)
    shape.line.width = E(w_px)


# ---------------------------------------------------------------- text

def write_text(tf, it, st, shrink_guard=True):
    tf.word_wrap = not it.get("nowrap")
    tf.auto_size = MSO_AUTO_SIZE.NONE
    pl, pt, pr, pb = it.get("pad") or [0, 0, 0, 0]
    tf.margin_left, tf.margin_top, tf.margin_right, tf.margin_bottom = E(pl), E(pt), E(pr), E(pb)
    tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[it.get("anchor", "t")]
    first = True
    for para in it["paras"]:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.alignment = {"center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT, "end": PP_ALIGN.RIGHT, "justify": PP_ALIGN.JUSTIFY}.get(it.get("align"), PP_ALIGN.LEFT)
        size0 = para[0]["size"] if para else 16
        line_px = it.get("line_px") or size0 * 1.3
        if line_px < size0 * 1.02:
            line_px = size0 * 1.1
        p.line_spacing = Pt(line_px * 0.5)
        if it.get("bullet"):
            pPr = p._p.get_or_add_pPr()
            pPr.set("marL", str(int(E(16))))
            pPr.set("indent", str(-int(E(16))))
            bc = etree.SubElement(pPr, qn("a:buClr"))
            etree.SubElement(bc, qn("a:srgbClr")).set("val", st.c["accent"].lstrip("#"))
            etree.SubElement(pPr, qn("a:buChar")).set("char", "▪")
        for r in para:
            if not r["t"]:
                continue
            run = p.add_run()
            run.text = r["t"]
            f = run.font
            f.size = Pt(round(r["size"] * 0.5 * 2) / 2)
            f.bold = r["bold"]
            f.italic = r["italic"]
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
    slack = 3 if not it.get("nowrap") else 12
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
    uniform = all(b["w"] == bs[0]["w"] and b["c"] == bs[0]["c"] for b in bs)
    hexbg, abg = css_color(s["bg"])
    has_bg = hexbg and abg > 0.02
    text = it.get("text")
    if has_bg or (uniform and bs[0]["w"] > 0) or text:
        r = s.get("radius", 0)
        kind = MSO_SHAPE.ROUNDED_RECTANGLE if r > 0.5 else MSO_SHAPE.RECTANGLE
        if r >= min(w, h) / 2 - 0.5 and abs(w - h) < 1:
            kind = MSO_SHAPE.OVAL
        sh = slide.shapes.add_shape(kind, E(x), E(y), E(w), E(h))
        if kind == MSO_SHAPE.ROUNDED_RECTANGLE:
            sh.adjustments[0] = min(0.5, r / max(min(w, h), 1))
        set_fill(sh, s["bg"] if has_bg else "rgba(0,0,0,0)")
        if uniform and bs[0]["w"] > 0:
            set_line(sh, bs[0]["c"], bs[0]["w"])
        else:
            sh.line.fill.background()
        sh.shadow.inherit = False
        if text and text["paras"]:
            write_text(sh.text_frame, text, st)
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


def add_image(slide, it, page, si, pid, fallbacks):
    if it["src_kind"] == "file" and it.get("path") and not it["path"].startswith(("http", "data:")):
        pic = slide.shapes.add_picture(it["path"], E(it["x"]), E(it["y"]), E(it["w"]), E(it["h"]))
        nw, nh = it.get("nw") or 1, it.get("nh") or 1
        W, H = it["w"], it["h"]
        sc = max(W / nw, H / nh)
        dw, dh = nw * sc, nh * sc
        pos = [float(v.strip("%")) / 100 if v.endswith("%") else 0.5 for v in (it.get("pos") or "50% 50%").split()[:2]]
        ox, oy = (dw - W) * pos[0], (dh - H) * pos[1]
        pic.crop_left, pic.crop_right = ox / dw, (dw - W - ox) / dw
        pic.crop_top, pic.crop_bottom = oy / dh, (dh - H - oy) / dh
        if it.get("gray"):
            blip = pic._element.find(".//" + qn("a:blip"))
            etree.SubElement(blip, qn("a:grayscl"))
        return
    png = BR.element_png(page, si, pid)
    add_picture_bytes(slide, png, it)
    fallbacks.append({"slide": si + 1, "kind": "art" if it["src_kind"] == "art" else "image", "why": "generated artwork (SVG) placed as a picture",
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


def add_table(slide, it, st):
    rows = it["rows"]
    if not rows:
        return
    ncol = max(len(r["cells"]) for r in rows)
    gf = slide.shapes.add_table(len(rows), ncol, E(it["x"]), E(it["y"]), E(it["w"]), E(it["h"]))
    tbl = gf.table
    tbl.first_row = False
    tbl.horz_banding = False
    tblPr = gf._element.graphic.graphicData.tbl.tblPr
    sid = tblPr.find(qn("a:tableStyleId"))
    if sid is not None:
        sid.text = "{5940675A-B579-460E-94D1-54222C63F5DA}"  # "No Style, Table Grid" -> then every border is overridden below
    for j, c in enumerate(rows[0]["cells"]):
        tbl.columns[j].width = E(c["w"])
    for i, r in enumerate(rows):
        tbl.rows[i].height = E(r["h"])
        for j, c in enumerate(r["cells"]):
            cell = tbl.cell(i, j)
            cell.margin_left, cell.margin_right = E(c.get("padl", 8)), E(c.get("padr", 8))
            cell.margin_top = cell.margin_bottom = E(2)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE if c.get("valign") != "bottom" else MSO_ANCHOR.BOTTOM
            hexc, a = css_color(c["bg"])
            if hexc and a > 0.05:
                cell.fill.solid()
                cell.fill.fore_color.rgb = RGBColor.from_string(hexc)
            else:
                cell.fill.background()
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = {"center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}.get(c["align"], PP_ALIGN.LEFT)
            if c["t"]:
                run = p.add_run()
                run.text = c["t"]
                run.font.size = Pt(round(c["size"] * 0.5 * 2) / 2)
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
    return RGBColor.from_string(h.lstrip("#"))


def _font(tf_font, st, px, color=None, bold=False):
    tf_font.size = Pt(px * 0.5)
    tf_font.name = st.office_font()[0]
    tf_font.bold = bold
    if color:
        tf_font.color.rgb = _rgb(color)


def add_chart(slide, it, st):
    spec = it["spec"]
    kind = spec["chart"]
    cats = [str(c) for c in spec.get("categories", [])]
    series = spec.get("series", [])
    dec = spec.get("decimals")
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
        vals = series[0]["values"]
        totals = set(spec.get("totals", [0, len(vals) - 1]))
        base, tot, up, down = [], [], [], []
        run = 0.0
        for j, v in enumerate(vals):
            if j in totals:
                base.append(0); tot.append(v); up.append(0); down.append(0); run = v
            else:
                lo = min(run, run + v)
                base.append(lo); tot.append(0); up.append(v if v > 0 else 0); down.append(-v if v < 0 else 0); run += v
        for name, vv in (("Base", base), ("Total", tot), ("Increase", up), ("Decrease", down)):
            cd.add_series(name, vv)
        gf = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_STACKED, x, y, w, h, cd)
        ch = gf.chart
        plot = ch.plots[0]
        plot.gap_width, plot.overlap = 50, 100
        colors = spec.get("waterfall_colors", {})
        for s_, col in zip(plot.series, (None, colors.get("total", st.c["ink"]), colors.get("up", st.c["accent"]), colors.get("down", st.c["neutral"]))):
            if col is None:
                s_.format.fill.background()
                s_.format.line.fill.background()
                continue
            s_.format.fill.solid()
            s_.format.fill.fore_color.rgb = _rgb(col)
            s_.data_labels.show_value = True
            s_.data_labels.position = XL_LABEL_POSITION.INSIDE_END if False else XL_LABEL_POSITION.CENTER
            s_.data_labels.number_format_is_linked = False
            pref = '"+"' if s_.name == "Increase" else ('"-"' if s_.name == "Decrease" else "")
            s_.data_labels.number_format = f'{pref}{numfmt};;;'
            from .util import luminance
            _font(s_.data_labels.font, st, 15, "#FFFFFF" if luminance(col) < 0.4 else st.c["ink"], True)
        ch.has_legend = False
        ch.value_axis.visible = False
        ch.value_axis.has_major_gridlines = False
        _style_cat_axis(ch, st)
        return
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
        return
    for s_ in series:
        cd.add_series(s_.get("name") or " ", [v for v in s_["values"]])
    ctype = {"column": XL_CHART_TYPE.COLUMN_CLUSTERED, "stacked": XL_CHART_TYPE.COLUMN_STACKED,
             "combo": XL_CHART_TYPE.COLUMN_CLUSTERED, "hbar": XL_CHART_TYPE.BAR_CLUSTERED,
             "line": XL_CHART_TYPE.LINE_MARKERS, "area": XL_CHART_TYPE.AREA}[kind]
    gf = slide.shapes.add_chart(ctype, x, y, w, h, cd)
    ch = gf.chart
    ch.font.size = Pt(7.5)
    ch.font.name = st.office_font()[0]
    plot = ch.plots[0]
    if kind in ("column", "stacked", "combo", "hbar"):
        plot.gap_width = 60 if kind != "hbar" else 45
        if kind == "stacked":
            plot.overlap = 100
    for s_, sp in zip(plot.series, series):
        col = sp.get("color") or st.series(0)
        if kind in ("line",):
            s_.format.line.color.rgb = _rgb(col)
            s_.format.line.width = Pt(2.25)
            s_.smooth = False
            s_.marker.format.fill.solid()
            s_.marker.format.fill.fore_color.rgb = _rgb(col)
            s_.marker.format.line.color.rgb = _rgb(col)
        else:
            s_.format.fill.solid()
            s_.format.fill.fore_color.rgb = _rgb(col)
            if kind == "area":
                _alpha(s_.format.fill._xPr.find(qn("a:solidFill")), 0.35)
        pcs = sp.get("point_colors")
        if pcs and kind not in ("line", "area"):
            for j, p in enumerate(s_.points):
                if j < len(pcs) and pcs[j]:
                    p.format.fill.solid()
                    p.format.fill.fore_color.rgb = _rgb(pcs[j])
    if spec.get("labels", True) and kind in ("column", "stacked", "combo", "hbar"):
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format_is_linked = False
        dl.number_format = numfmt if kind != "stacked" else fmt
        dl.position = XL_LABEL_POSITION.OUTSIDE_END if kind != "stacked" else XL_LABEL_POSITION.CENTER
        _font(dl.font, st, 16, st.c["ink"] if kind != "stacked" else "#FFFFFF", True)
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
    if kind == "combo":
        _make_combo(ch, series, st)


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
            dl.position = XL_LABEL_POSITION.RIGHT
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
    _font(ca.tick_labels.font, st, 15, st.c["muted"])


def _make_combo(ch, series, st):
    """Move the line-typed series out of barChart into a lineChart on a secondary axis."""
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


# ---------------------------------------------------------------- main

def export(page, spec, info, st) -> tuple[bytes, list]:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    set_theme_fonts(prs, st)
    blank = prs.slide_layouts[6]
    fallbacks = []
    for si, s in enumerate(spec["slides"]):
        items = BR.extract(page, si)
        slide = prs.slides.add_slide(blank)
        for idx, it in enumerate(items):
            k = it["kind"]
            if k == "bg":
                hexc, _ = css_color(it["color"])
                if hexc:
                    slide.background.fill.solid()
                    slide.background.fill.fore_color.rgb = RGBColor.from_string(hexc)
            elif k == "box":
                add_box(slide, it, st)
            elif k == "text":
                add_text(slide, it, st)
            elif k == "chart":
                add_chart(slide, it, st)
            elif k == "table":
                add_table(slide, it, st)
            elif k == "spark":
                add_spark(slide, it)
            elif k == "image":
                add_image(slide, it, page, si, idx, fallbacks)
            elif k == "pic":
                png = BR.element_png(page, si, idx)
                add_picture_bytes(slide, png, it)
                fallbacks.append({"slide": si + 1, "kind": "picture", "why": it.get("why", "complex art"),
                                  "box": [round(it["x"]), round(it["y"]), round(it["w"]), round(it["h"])]})
        if s.get("notes"):
            slide.notes_slide.notes_text_frame.text = s["notes"]
    bio = io.BytesIO()
    prs.save(bio)
    return bio.getvalue(), fallbacks
