"""Native python-pptx builders for Section 9 Tier-N primitives in shapes.py."""
from __future__ import annotations

import io
import math
from pathlib import Path

from lxml import etree
from PIL import Image, ImageFilter
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

from .shapes import pt, shade
from .util import EMU_PER_PX


def _E(px: float) -> Emu:
    return Emu(int(round(px * EMU_PER_PX)))


def _rgb(hexc: str) -> RGBColor:
    h = (hexc or "000000").lstrip("#")[:6]
    if len(h) != 6 or any(c not in "0123456789abcdefABCDEF" for c in h):
        h = "000000"
    return RGBColor.from_string(h.upper())


def _set_alpha(el, a: float) -> None:
    if el is not None and a < 0.999:
        clr = el.find(qn("a:srgbClr"))
        if clr is not None:
            for old in list(clr.findall(qn("a:alpha"))):
                clr.remove(old)
            etree.SubElement(clr, qn("a:alpha")).set("val", str(int(max(0.0, min(1.0, a)) * 100000)))


def _solid(sh, color: str | None, alpha: float = 1.0) -> None:
    if not color or alpha <= 0.01:
        sh.fill.background()
        return
    sh.fill.solid()
    sh.fill.fore_color.rgb = _rgb(color)
    _set_alpha(sh.fill._xPr.find(qn("a:solidFill")), alpha)
    sh.shadow.inherit = False


def _grad(sh, c1: str, c2: str, a1: float = 1.0, a2: float = 1.0, angle_deg: float = 90.0) -> None:
    sh.fill.solid()
    sppr = sh.fill._xPr
    old = sppr.find(qn("a:solidFill"))
    gf = etree.Element(qn("a:gradFill"), rotWithShape="1")
    lst = etree.SubElement(gf, qn("a:gsLst"))
    for pos, col, al in ((0, c1, a1), (100000, c2, a2)):
        gs = etree.SubElement(lst, qn("a:gs"), pos=str(pos))
        clr = etree.SubElement(gs, qn("a:srgbClr"), val=col.lstrip("#")[:6].upper())
        if al < 0.999:
            etree.SubElement(clr, qn("a:alpha")).set("val", str(int(max(0.0, min(1.0, al)) * 100000)))
    etree.SubElement(gf, qn("a:lin"), ang=str(int((angle_deg % 360) * 60000)), scaled="0")
    old.addprevious(gf)
    sppr.remove(old)
    sh.shadow.inherit = False


def _line(sh, color: str | None = None, w_px: float = 0.0, alpha: float = 1.0, dash: bool = False) -> None:
    if not color or w_px <= 0 or alpha <= 0.01:
        sh.line.fill.background()
        return
    sh.line.color.rgb = _rgb(color)
    sh.line.width = _E(w_px)
    _set_alpha(sh.line._get_or_add_ln().find(qn("a:solidFill")), alpha)
    if dash:
        sh.line.dash_style = MSO_LINE_DASH_STYLE.DASH


def _outer_shadow(sh, dx: float, dy: float, blur: float, color: str = "#000000", alpha: float = 0.18) -> None:
    sppr = sh._element.spPr
    lst = sppr.find(qn("a:effectLst"))
    if lst is None:
        lst = etree.SubElement(sppr, qn("a:effectLst"))
    os_el = etree.SubElement(
        lst,
        qn("a:outerShdw"),
        blurRad=str(int(_E(max(0.0, blur)))),
        dist=str(int(_E(math.hypot(dx, dy)))),
        dir=str(int((math.degrees(math.atan2(dy, dx)) % 360) * 60000)),
        algn="ctr",
        rotWithShape="0",
    )
    clr = etree.SubElement(os_el, qn("a:srgbClr"), val=color.lstrip("#")[:6].upper())
    etree.SubElement(clr, qn("a:alpha")).set("val", str(int(max(0.0, min(1.0, alpha)) * 100000)))


def _text(slide, x: float, y: float, w: float, h: float, txt: str, font: str, px: float, color: str, bold: bool = True, align=PP_ALIGN.CENTER, rot: float = 0.0):
    if not str(txt):
        return None
    tb = slide.shapes.add_textbox(_E(x), _E(y), _E(max(4.0, w)), _E(max(4.0, h)))
    if rot:
        tb.rotation = rot
    tf = tb.text_frame
    tf.word_wrap = False
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = Emu(0)
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = str(txt)
    r.font.size = Pt(max(5.0, round(px * 0.5, 1)))
    r.font.bold = bold
    r.font.color.rgb = _rgb(color)
    r.font.name = font or "Inter"
    rPr = r._r.get_or_add_rPr()
    lat = rPr.find(qn("a:latin"))
    if lat is not None:
        ea = etree.Element(qn("a:ea"))
        ea.set("typeface", font if "SC" in (font or "") else "Noto Sans SC")
        lat.addnext(ea)
    return tb


def _poly(slide, pts: list[tuple[float, float]], close: bool = True):
    fb = slide.shapes.build_freeform(_E(pts[0][0]), _E(pts[0][1]), scale=1.0)
    fb.add_line_segments([(_E(a), _E(b)) for a, b in pts[1:]], close=close)
    return fb.convert_to_shape()


def _block_arc(slide, x: float, y: float, d: float, a0: float, a1: float, thick: float):
    sh = slide.shapes.add_shape(MSO_SHAPE.BLOCK_ARC, _E(x), _E(y), _E(d), _E(d))
    sh.adjustments[0] = float(a0 % 360)
    sh.adjustments[1] = float(a1 % 360)
    sh.adjustments[2] = max(0.02, min(0.49, thick))
    _line(sh)
    return sh


def _build_kpi_flow(name: str, slide, bx: float, by: float, sx: float, sy: float, p: dict) -> bool:
    sc = min(sx, sy)
    if name == "arc_ring_kpi":
        sz = float(p.get("size", 200))
        st = float(p.get("stroke", 18))
        val = max(0.01, min(0.999, float(p.get("value", 0.85))))
        col = p.get("color", "#A83B33")
        trk = slide.shapes.add_shape(MSO_SHAPE.DONUT if hasattr(MSO_SHAPE, "DONUT") else MSO_SHAPE.OVAL, _E(bx), _E(by), _E(sz * sx), _E(sz * sy))
        if hasattr(MSO_SHAPE, "DONUT"):
            trk.adjustments[0] = max(0.02, min(0.49, st / sz))
            _solid(trk, p.get("track", col), float(p.get("track_alpha", 0.14)))
            _line(trk)
        else:
            _solid(trk, None)
            _line(trk, p.get("track", col), st * sc, float(p.get("track_alpha", 0.14)))
        arc = _block_arc(slide, bx, by, sz * sc, 270.0, 270.0 + 360.0 * val, st / sz)
        _grad(arc, shade(col, 1.35), col, 1.0, 1.0, 45.0)
        fp = float(p.get("font_px") or sz * 0.30) * sc
        _text(slide, bx, by, sz * sx, sz * sy, p.get("text", "85%"), p.get("font", "Barlow"), fp, p.get("ink", "#221E1F"))
        return True
    if name == "half_gauge":
        w = float(p.get("w", 300))
        st = float(p.get("stroke", 26))
        val = max(0.01, min(0.999, float(p.get("value", 0.72))))
        col = p.get("color", "#A83B33")
        t1 = _block_arc(slide, bx, by, w * sx, 180.0, 359.9, st / w)
        _solid(t1, col, 0.14)
        t2 = _block_arc(slide, bx, by, w * sx, 180.0, 180.0 + 180.0 * val, st / w)
        _grad(t2, shade(col, 1.35), col, 1.0, 1.0, 0.0)
        _text(slide, bx, by + (w * 0.22) * sy, w * sx, (w * 0.32) * sy, p.get("text", "72"), p.get("font", "Barlow"), w * 0.24 * sc, p.get("ink", "#221E1F"))
        return True
    if name == "donut_segments":
        sz = float(p.get("size", 300))
        vals = list(p.get("values", (40, 30, 20, 10)))
        cols = list(p.get("colors", ("#A83B33", "#D46A60", "#E7B9B7", "#D8A44A")))
        st = float(p.get("stroke", 44))
        gap = float(p.get("gap_deg", 3))
        tot = max(sum(vals), 1e-9)
        a = 270.0
        for i, v in enumerate(vals):
            span = max(1.0, 360.0 * v / tot - gap)
            seg = _block_arc(slide, bx, by, sz * sc, a + gap / 2, a + gap / 2 + span, st / sz)
            _solid(seg, cols[i % len(cols)])
            a += 360.0 * v / tot
        if p.get("center_text"):
            _text(slide, bx, by, sz * sx, sz * sy, p["center_text"], p.get("font", "Barlow"), sz * 0.22 * sc, p.get("ink", "#221E1F"))
        return True
    if name == "sparkline":
        w, h = float(p.get("w", 220)), float(p.get("h", 70))
        vals = list(p.get("vals", (3, 5, 4, 7, 6, 9, 12)))
        col = p.get("color", "#A83B33")
        mn, mx = min(vals), max(vals)
        pts = [(bx + (i * (w - 8) / max(len(vals) - 1, 1) + 4) * sx, by + (h - 8 - (v - mn) / max(mx - mn, 1e-9) * (h - 20)) * sy) for i, v in enumerate(vals)]
        area = _poly(slide, pts + [(pts[-1][0], by + h * sy), (pts[0][0], by + h * sy)], close=True)
        _grad(area, col, col, float(p.get("fill_alpha", 0.22)), 0.0, 90.0)
        _line(area)
        ln = _poly(slide, pts, close=False)
        _solid(ln, None)
        _line(ln, col, 3.0 * sc)
        dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, _E(pts[-1][0] - 5 * sc), _E(pts[-1][1] - 5 * sc), _E(10 * sc), _E(10 * sc))
        _solid(dot, "#FFFFFF")
        _line(dot, col, 3.0 * sc)
        return True
    if name == "mini_bars":
        w, h = float(p.get("w", 220)), float(p.get("h", 90))
        vals = list(p.get("vals", (0.4, 0.6, 0.5, 0.8, 1.0)))
        gap = float(p.get("gap", 8))
        bw = (w - gap * (len(vals) - 1)) / max(len(vals), 1)
        hi = int(p.get("hi", -1)) % max(len(vals), 1)
        col = p.get("color", "#A83B33")
        for i, v in enumerate(vals):
            sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, _E(bx + i * (bw + gap) * sx), _E(by + (h - v * h) * sy), _E(bw * sx), _E(max(2.0, v * h * sy)))
            sh.adjustments[0] = min(0.5, float(p.get("r", 5)) / max(min(bw, v * h), 1.0))
            _solid(sh, col, 1.0 if i == hi else float(p.get("mute_alpha", 0.28)))
            _line(sh)
        return True
    if name == "progress_pill":
        w, h = float(p.get("w", 260)), float(p.get("h", 18))
        col = p.get("color", "#A83B33")
        for ww, al in ((w, float(p.get("track_alpha", 0.14))), (w * float(p.get("value", 0.7)), 1.0)):
            sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, _E(bx), _E(by), _E(max(2.0, ww * sx)), _E(h * sy))
            sh.adjustments[0] = 0.5
            _solid(sh, col, al)
            _line(sh)
        return True
    return False


def _build_flow(name: str, slide, bx: float, by: float, sx: float, sy: float, p: dict) -> bool:
    sc = min(sx, sy)
    if name == "chevron_flow":
        w, h = float(p.get("w", 900)), float(p.get("h", 110))
        steps = list(p.get("steps", ("Map", "Build", "Prove", "Run")))
        if not steps:
            return True
        k = len(steps)
        nt = h * float(p.get("notch", 0.34))
        gap = float(p.get("gap", 8))
        cw = (w + (k - 1) * (nt - gap)) / k
        cols = list(p.get("colors") or ["#86241C", "#A83B33", "#C7000B", "#D46A60"])
        for i, s in enumerate(steps):
            x = i * (cw - nt + gap)
            kind = MSO_SHAPE.PENTAGON if i == 0 else MSO_SHAPE.CHEVRON
            sh = slide.shapes.add_shape(kind, _E(bx + x * sx), _E(by), _E(cw * sx), _E(h * sy))
            sh.adjustments[0] = min(0.5, nt / max(min(cw, h), 1.0))
            _solid(sh, cols[i % len(cols)])
            _line(sh)
            _text(slide, bx + (x + (0 if i == 0 else nt * 0.45)) * sx, by, (cw - nt * 0.5) * sx, h * sy, s, p.get("font", "Inter"), float(p.get("font_px", 26)) * sc, p.get("ink", "#FFFFFF"))
        return True
    if name == "curved_connector":
        x1, y1 = float(p.get("x1", 10)), float(p.get("y1", 130))
        x2, y2 = float(p.get("x2", 350)), float(p.get("y2", 30))
        stf = float(p.get("stiffness", 0.5))
        horiz = bool(p.get("horiz", True))
        dx, dy = (abs(x2 - x1) * stf, 0.0) if horiz else (0.0, abs(y2 - y1) * stf)
        sgx, sgy = (1 if x2 >= x1 else -1), (1 if y2 >= y1 else -1)
        c1, c2 = (x1 + sgx * dx, y1 + sgy * dy), (x2 - sgx * dx, y2 - sgy * dy)
        ang = math.atan2(y2 - c2[1], x2 - c2[0])
        hd = float(p.get("head", 14))
        bx2, by2 = x2 - hd * math.cos(ang), y2 - hd * math.sin(ang)
        pts = []
        for step in range(25):
            t = step / 24
            mt = 1 - t
            px = mt**3 * x1 + 3 * mt**2 * t * c1[0] + 3 * mt * t**2 * c2[0] + t**3 * bx2
            py = mt**3 * y1 + 3 * mt**2 * t * c1[1] + 3 * mt * t**2 * c2[1] + t**3 * by2
            pts.append((bx + px * sx, by + py * sy))
        col = p.get("color", "#A83B33")
        ln = _poly(slide, pts, close=False)
        _solid(ln, None)
        _line(ln, col, float(p.get("width", 4)) * sc, 1.0, bool(p.get("dash")))
        hp = [(bx + a * sx, by + b * sy) for a, b in [(x2, y2), (bx2 - hd * 0.55 * math.sin(ang), by2 + hd * 0.55 * math.cos(ang)), (bx2 + hd * 0.55 * math.sin(ang), by2 - hd * 0.55 * math.cos(ang))]]
        tri = _poly(slide, hp, close=True)
        _solid(tri, col)
        _line(tri)
        return True
    if name == "cycle_arrows":
        sz = float(p.get("size", 360))
        k = int(p.get("k", 3))
        st = float(p.get("stroke", 30))
        gap = float(p.get("gap_deg", 14))
        cols = list(p.get("colors", ("#A83B33", "#D46A60", "#D8A44A")))
        hd = float(p.get("head", 30))
        c = sz / 2
        r = c - st - 8 - hd * 0.2
        outer_d = 2 * (r + st / 2)
        labels = p.get("labels")
        for i in range(k):
            a0 = 270.0 + 360.0 * i / k + gap / 2
            a1 = 270.0 + 360.0 * (i + 1) / k - gap / 2 - math.degrees(hd / max(r, 1.0))
            col = cols[i % len(cols)]
            seg = _block_arc(slide, bx + (c - outer_d / 2) * sx, by + (c - outer_d / 2) * sy, outer_d * sc, a0, a1, st / max(outer_d, 1.0))
            _solid(seg, col)
            e_ = pt(c, c, r, a1)
            ux, uy = math.cos(math.radians(a1)), math.sin(math.radians(a1))
            tx, ty = -uy, ux
            tip = (e_[0] + tx * hd, e_[1] + ty * hd)
            hw = st * 0.85
            tri = _poly(slide, [(bx + a * sx, by + b * sy) for a, b in [(e_[0] + ux * hw, e_[1] + uy * hw), (e_[0] - ux * hw, e_[1] - uy * hw), tip]], close=True)
            _solid(tri, col)
            _line(tri)
            if labels:
                lx, ly = pt(c, c, r, (a0 + a1) / 2)
                _text(slide, bx + (lx - 40) * sx, by + (ly - 16) * sy, 80 * sx, 32 * sy, labels[i % len(labels)], p.get("font", "Inter"), float(p.get("font_px", 16)) * sc, "#FFFFFF")
        return True
    if name == "timeline_nodes":
        w, h = float(p.get("w", 900)), float(p.get("h", 200))
        nd = max(2, int(p.get("nodes", 5)))
        amp, pad, nr = float(p.get("amp", 36)), float(p.get("pad", 40)), float(p.get("node_r", 17))
        col = p.get("color", "#A83B33")
        xs = [pad + (w - 2 * pad) * i / (nd - 1) for i in range(nd)]
        ys = [h / 2 + (-amp if i % 2 == 0 else amp) for i in range(nd)]
        pts = []
        for i in range(nd - 1):
            mx = (xs[i] + xs[i + 1]) / 2
            for s_ in range(13):
                t = s_ / 12
                mt = 1 - t
                px = mt**3 * xs[i] + 3 * mt**2 * t * mx + 3 * mt * t**2 * mx + t**3 * xs[i + 1]
                py = mt**3 * ys[i] + 3 * mt**2 * t * ys[i] + 3 * mt * t**2 * ys[i + 1] + t**3 * ys[i + 1]
                pts.append((bx + px * sx, by + py * sy))
        ln = _poly(slide, pts, close=False)
        _solid(ln, None)
        _line(ln, col, 4.0 * sc, 0.35)
        labels = p.get("labels")
        for i in range(nd):
            ov = slide.shapes.add_shape(MSO_SHAPE.OVAL, _E(bx + (xs[i] - nr) * sx), _E(by + (ys[i] - nr) * sy), _E(2 * nr * sx), _E(2 * nr * sy))
            _solid(ov, "#FFFFFF")
            _line(ov, col, 4.0 * sc)
            if p.get("numbers", True):
                _text(slide, bx + (xs[i] - nr) * sx, by + (ys[i] - nr) * sy, 2 * nr * sx, 2 * nr * sy, str(i + 1), "Barlow", nr * sc, col)
            if labels:
                ly = ys[i] + (nr + 18 if ys[i] > h / 2 else -nr - 22)
                _text(slide, bx + (xs[i] - 70) * sx, by + (ly - 14) * sy, 140 * sx, 28 * sy, labels[i % len(labels)], p.get("font", "Inter"), float(p.get("font_px", 17)) * sc, p.get("ink", "#221E1F"), bold=True)
        return True
    if name == "stairs":
        w, h = float(p.get("w", 520)), float(p.get("h", 300))
        steps = max(1, int(p.get("steps", 5)))
        gap = float(p.get("gap", 6))
        sw = (w - gap * (steps - 1)) / steps
        col = p.get("color", "#A83B33")
        labels = p.get("labels")
        for i in range(steps):
            sh_h = h * (0.28 + 0.72 * (i + 1) / steps)
            x = i * (sw + gap)
            sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, _E(bx + x * sx), _E(by + (h - sh_h) * sy), _E(sw * sx), _E(sh_h * sy))
            sh.adjustments[0] = min(0.5, 8.0 / max(min(sw, sh_h), 1.0))
            _solid(sh, shade(col, 1.45 - 0.45 * (i + 1) / steps))
            _line(sh)
            if labels:
                _text(slide, bx + x * sx, by + (h - sh_h + 8) * sy, sw * sx, 36 * sy, labels[i % len(labels)], p.get("font", "Inter"), float(p.get("font_px", 20)) * sc, p.get("ink", "#FFFFFF"))
        return True
    if name == "rising_arrow":
        w, h = float(p.get("w", 300)), float(p.get("h", 300))
        col = p.get("color", "#4986C8")
        sh = slide.shapes.add_shape(MSO_SHAPE.UP_ARROW, _E(bx), _E(by), _E(w * sx), _E(h * sy))
        sh.adjustments[0] = max(0.1, min(0.9, float(p.get("shaft", 0.34))))
        sh.adjustments[1] = 0.46
        _grad(sh, shade(col, 1.35), col, 0.95, 0.95, 90.0)
        _line(sh)
        return True
    if name == "curly_brace":
        w, h = float(p.get("w", 40)), float(p.get("h", 240))
        sh = slide.shapes.add_shape(MSO_SHAPE.RIGHT_BRACE, _E(bx), _E(by), _E(w * sx), _E(h * sy))
        _solid(sh, None)
        _line(sh, p.get("color", "#A83B33"), float(p.get("width", 4)) * sc)
        return True
    return False


def _build_structure(name: str, slide, bx: float, by: float, sx: float, sy: float, p: dict) -> bool:
    sc = min(sx, sy)
    if name == "hub_spoke":
        sz = float(p.get("size", 420))
        nd = max(1, int(p.get("nodes", 6)))
        hr, nr = float(p.get("hub_r", 62)), float(p.get("node_r", 34))
        c, R = sz / 2, sz * float(p.get("orbit", 0.36))
        line_c = p.get("line", "#A83B33")
        ring = slide.shapes.add_shape(MSO_SHAPE.OVAL, _E(bx + (c - R) * sx), _E(by + (c - R) * sy), _E(2 * R * sx), _E(2 * R * sy))
        _solid(ring, None)
        _line(ring, line_c, 2.0 * sc, 0.22, dash=True)
        labels = p.get("labels")
        for i in range(nd):
            a = float(p.get("start", -90)) + 360.0 * i / nd
            x, y = pt(c, c, R, a)
            sx0, sy0 = pt(c, c, hr, a)
            ex0, ey0 = pt(c, c, R - nr, a)
            nx, ny = -math.sin(math.radians(a)), math.cos(math.radians(a))
            d = R - hr - nr
            qx, qy = (sx0 + ex0) / 2 + nx * d * float(p.get("bend", 0.18)), (sy0 + ey0) / 2 + ny * d * float(p.get("bend", 0.18))
            pts = [((1 - t) ** 2 * sx0 + 2 * (1 - t) * t * qx + t**2 * ex0, (1 - t) ** 2 * sy0 + 2 * (1 - t) * t * qy + t**2 * ey0) for t in (k_ / 12 for k_ in range(13))]
            spk = _poly(slide, [(bx + u * sx, by + v * sy) for u, v in pts], close=False)
            _solid(spk, None)
            _line(spk, line_c, 3.0 * sc, float(p.get("line_alpha", 0.45)))
            ov = slide.shapes.add_shape(MSO_SHAPE.OVAL, _E(bx + (x - nr) * sx), _E(by + (y - nr) * sy), _E(2 * nr * sx), _E(2 * nr * sy))
            _solid(ov, p.get("node", "#FFFFFF"))
            _line(ov, line_c, 3.0 * sc)
            _outer_shadow(ov, 0, 6 * sc, 12 * sc, "#000000", 0.20)
            if labels:
                _text(slide, bx + (x - nr) * sx, by + (y - nr) * sy, 2 * nr * sx, 2 * nr * sy, labels[i % len(labels)], p.get("font", "Inter"), float(p.get("font_px", 17)) * sc, p.get("ink", "#221E1F"), bold=True)
        hub_c = p.get("hub", "#A83B33")
        hub = slide.shapes.add_shape(MSO_SHAPE.OVAL, _E(bx + (c - hr) * sx), _E(by + (c - hr) * sy), _E(2 * hr * sx), _E(2 * hr * sy))
        _grad(hub, shade(hub_c, 1.15), hub_c, 1.0, 0.9, 45.0)
        _line(hub)
        _outer_shadow(hub, 0, 6 * sc, 12 * sc, "#000000", 0.20)
        return True
    if name == "orbit_rings":
        sz = float(p.get("size", 400))
        rings = max(1, int(p.get("rings", 3)))
        cr = float(p.get("core_r", 46))
        col = p.get("color", "#4986C8")
        c = sz / 2
        for i in range(rings):
            R = cr + (c - cr - 14) * (i + 1) / rings
            ov = slide.shapes.add_shape(MSO_SHAPE.OVAL, _E(bx + (c - R) * sx), _E(by + (c - R) * sy), _E(2 * R * sx), _E(2 * R * sy))
            _solid(ov, None)
            _line(ov, col, 2.0 * sc, max(0.05, float(p.get("alpha", 0.35)) - 0.08 * i), dash=bool(i % 2))
        for j, a in enumerate(p.get("sats", (0.2, 1.1, 2.4, 3.9, 5.0))):
            R = cr + (c - cr - 14) * ((j % rings) + 1) / rings
            x, y = pt(c, c, R, math.degrees(float(a)))
            sr = 11 + (j % 3) * 3
            sat = slide.shapes.add_shape(MSO_SHAPE.OVAL, _E(bx + (x - sr) * sx), _E(by + (y - sr) * sy), _E(2 * sr * sx), _E(2 * sr * sy))
            _solid(sat, "#FFFFFF")
            _line(sat, col, 3.0 * sc)
        core = slide.shapes.add_shape(MSO_SHAPE.OVAL, _E(bx + (c - cr) * sx), _E(by + (c - cr) * sy), _E(2 * cr * sx), _E(2 * cr * sy))
        _grad(core, shade(col, 1.15), col, 1.0, 0.85, 45.0)
        _line(core)
        return True
    if name in ("funnel", "pyramid"):
        w = float(p.get("w", 520 if name == "funnel" else 460))
        h = float(p.get("h", 360 if name == "funnel" else 340))
        k = max(1, int(p.get("stages" if name == "funnel" else "levels", 4)))
        gap = float(p.get("gap", 8 if name == "funnel" else 7))
        sh_h = (h - gap * (k - 1)) / k
        col = p.get("color", "#A83B33")
        labels = p.get("labels")
        for i in range(k):
            y0, y1 = i * (sh_h + gap), i * (sh_h + gap) + sh_h
            if name == "funnel":
                top, bot = float(p.get("top", 1.0)), float(p.get("bottom", 0.34))
                w0 = w * (top + (bot - top) * (i / k))
                w1 = w * (top + (bot - top) * ((i + 1) / k))
                fc = shade(col, 1 + 0.13 * (k - 1 - i) * 0.8) if i < k - 1 else shade(col, 0.85)
            else:
                ap = float(p.get("apex", 0.22))
                w0 = w * (ap + (1 - ap) * (y0 / h))
                w1 = w * (ap + (1 - ap) * (y1 / h))
                fc = shade(col, 1 + 0.12 * (k - 1 - i)) if i else shade(col, 1.28)
            pts = [(bx + (w / 2 - w0 / 2) * sx, by + y0 * sy), (bx + (w / 2 + w0 / 2) * sx, by + y0 * sy), (bx + (w / 2 + w1 / 2) * sx, by + y1 * sy), (bx + (w / 2 - w1 / 2) * sx, by + y1 * sy)]
            poly = _poly(slide, pts, close=True)
            _solid(poly, fc)
            _line(poly)
            if labels:
                _text(slide, bx + (w / 2 - min(w0, w1) / 2) * sx, by + y0 * sy, min(w0, w1) * sx, sh_h * sy, labels[i % len(labels)], p.get("font", "Inter"), float(p.get("font_px", 22 if name == "funnel" else 20)) * sc, p.get("ink", "#FFFFFF"))
        return True
    if name == "matrix_2x2":
        w, h = float(p.get("w", 420)), float(p.get("h", 320))
        gap = float(p.get("gap", 10))
        cw, ch = (w - 40 - gap) / 2, (h - 36 - gap) / 2
        cols = list(p.get("colors", ("#F9EEED", "#F3D9D6", "#E7B9B7", "#A83B33")))
        labels = list(p.get("labels", ("", "", "", "")))
        axes = list(p.get("axes", ("Effort", "Impact")))
        for i in range(4):
            r_, c_ = divmod(i, 2)
            x, y = 40 + c_ * (cw + gap), r_ * (ch + gap)
            sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, _E(bx + x * sx), _E(by + y * sy), _E(cw * sx), _E(ch * sy))
            sh.adjustments[0] = min(0.5, 14.0 / max(min(cw, ch), 1.0))
            _solid(sh, cols[i % len(cols)])
            _line(sh)
            if i < len(labels) and labels[i]:
                _text(slide, bx + x * sx, by + y * sy, cw * sx, ch * sy, labels[i], p.get("font", "Inter"), float(p.get("font_px", 18)) * sc, p.get("ink", "#221E1F") if i < 3 else "#FFFFFF")
        if axes:
            _text(slide, bx + 40 * sx, by + (h - 28) * sy, (w - 40) * sx, 24 * sy, f"{axes[0]} ->", p.get("font", "Inter"), 15 * sc, "#595556", bold=False)
        if len(axes) > 1:
            _text(slide, bx - 40 * sx, by + ((h - 36) / 2 - 14) * sy, 110 * sx, 28 * sy, f"{axes[1]} ->", p.get("font", "Inter"), 15 * sc, "#595556", bold=False, rot=270.0)
        return True
    if name == "venn":
        sz = float(p.get("size", 380))
        k = int(p.get("k", 3))
        R = sz * float(p.get("r", 0.30))
        d = R * float(p.get("overlap", 0.62)) * 1.6
        c = sz / 2
        angs = [-90, 30, 150] if k == 3 else [180, 0]
        cols = list(p.get("colors", ("#A83B33", "#D8A44A", "#4986C8")))
        for i in range(k):
            x, y = pt(c, c + (R * 0.12 if k == 3 else 0), d * (0.62 if k == 3 else 0.5), angs[i])
            ov = slide.shapes.add_shape(MSO_SHAPE.OVAL, _E(bx + (x - R) * sx), _E(by + (y - R) * sy), _E(2 * R * sx), _E(2 * R * sy))
            _solid(ov, cols[i % len(cols)], float(p.get("alpha", 0.5)))
            _line(ov)
        labels = p.get("labels")
        if labels:
            for i in range(min(k, len(labels))):
                x, y = pt(c, c + (R * 0.12 if k == 3 else 0), d * (1.05 if k == 3 else 0.95), angs[i])
                _text(slide, bx + (x - 50) * sx, by + (y - 16) * sy, 100 * sx, 32 * sy, labels[i], p.get("font", "Inter"), float(p.get("font_px", 20)) * sc, p.get("ink", "#221E1F"))
        return True
    return False


def _build_chrome_photo(name: str, slide, bx: float, by: float, sx: float, sy: float, p: dict, page=None, si: int = 0, fallbacks: list | None = None, allowed: set | None = None) -> bool:
    sc = min(sx, sy)
    if name == "isometric_stack":
        w, layers = float(p.get("w", 360)), max(1, int(p.get("layers", 4)))
        depth, gap, ratio = float(p.get("depth", 30)), float(p.get("gap", 16)), float(p.get("ratio", 0.5))
        h = w * ratio
        H = h + depth + (layers - 1) * (depth + gap) + 10
        base = p.get("base", "#A83B33")
        alphas = list(p.get("alphas") or [1.0] * layers)
        for i in range(layers):
            oy = H - h - depth - 5 - i * (depth + gap)
            col = shade(base, 1 + 0.10 * i) if i else base
            al = float(alphas[i % len(alphas)])
            for pts_local, sh_k, brd in (
                ([(0, h / 2), (w / 2, h), (w / 2, h + depth), (0, h / 2 + depth)], 0.78, False),
                ([(w, h / 2), (w / 2, h), (w / 2, h + depth), (w, h / 2 + depth)], 0.62, False),
                ([(0, h / 2), (w / 2, 0), (w, h / 2), (w / 2, h)], 1.08, True),
            ):
                fc = _poly(slide, [(bx + a * sx, by + (b + oy) * sy) for a, b in pts_local], close=True)
                _solid(fc, shade(col, sh_k), al)
                _line(fc, "#FFFFFF", 1.5 * sc, 0.5 * al) if brd else _line(fc)
        return True
    if name == "ellipse_podium":
        w, h = float(p.get("w", 700)), float(p.get("h", 300))
        tiers = max(1, int(p.get("tiers", 3)))
        th, sq, shk, gap = float(p.get("tier_h", 34)), float(p.get("squash", 0.26)), float(p.get("shrink", 0.2)), float(p.get("gap", 6))
        col = p.get("color", "#A83B33")
        for i in range(tiers):
            tw = w * (1 - shk * i)
            rx = tw / 2
            ry = rx * sq
            cy = h - ry - 6 - i * (th + gap)
            c_i = shade(col, 1 + 0.1 * i if i else 1)
            tot_h = th + 2 * ry
            can = slide.shapes.add_shape(MSO_SHAPE.CAN, _E(bx + (w / 2 - rx) * sx), _E(by + (cy - th - ry) * sy), _E(tw * sx), _E(tot_h * sy))
            can.adjustments[0] = min(0.49, 2 * ry / max(tot_h, 1.0))
            _grad(can, shade(c_i, 0.7), shade(c_i, 1.12), 1.0, 1.0, 0.0)
            _line(can)
            rim = slide.shapes.add_shape(MSO_SHAPE.OVAL, _E(bx + (w / 2 - (rx - 6)) * sx), _E(by + (cy - th - (ry - 3)) * sy), _E(2 * (rx - 6) * sx), _E(2 * (ry - 3) * sy))
            _solid(rim, None)
            _line(rim, "#FFFFFF", 2.0 * sc, 0.55)
        return True
    if name == "house_roof":
        w, h = float(p.get("w", 900)), float(p.get("h", 110))
        ins = w * float(p.get("inset", 0.09))
        col = p.get("color", "#A83B33")
        sh = slide.shapes.add_shape(MSO_SHAPE.TRAPEZOID, _E(bx), _E(by), _E(w * sx), _E(h * sy))
        sh.adjustments[0] = min(w / (2 * max(min(w, h), 1.0)), ins / max(min(w, h), 1.0))
        _grad(sh, shade(col, 1.18), shade(col, 0.86), 1.0, 1.0, 90.0)
        _line(sh)
        if p.get("text"):
            _text(slide, bx + ins * sx, by, (w - 2 * ins) * sx, h * sy, p["text"], p.get("font", "Inter"), float(p.get("font_px", 30)) * sc, p.get("ink", "#FFFFFF"))
        return True
    if name == "pillar":
        w, h = float(p.get("w", 200)), float(p.get("h", 300))
        cap, base_h, fl = float(p.get("cap", 22)), float(p.get("base", 26)), int(p.get("fluting", 3))
        col = p.get("color", "#A83B33")
        c_top = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, _E(bx), _E(by), _E(w * sx), _E(cap * sy))
        c_top.adjustments[0] = min(0.5, 4.0 / max(cap, 1.0))
        _solid(c_top, shade(col, 0.8))
        _line(c_top)
        body = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, _E(bx + 10 * sx), _E(by + cap * sy), _E((w - 20) * sx), _E((h - cap - base_h) * sy))
        _grad(body, shade(col, 1.15), shade(col, 0.85), 1.0, 1.0, 0.0)
        _line(body)
        for i in range(1, fl + 1):
            fx = 10 + (w - 20) * i / (fl + 1)
            ln = _poly(slide, [(bx + fx * sx, by + (cap + 6) * sy), (bx + fx * sx, by + (h - base_h - 6) * sy)], close=False)
            _solid(ln, None)
            _line(ln, "#FFFFFF", 2.0 * sc, 0.28)
        c_bot = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, _E(bx), _E(by + (h - base_h) * sy), _E(w * sx), _E(base_h * sy))
        c_bot.adjustments[0] = min(0.5, 4.0 / max(base_h, 1.0))
        _solid(c_bot, shade(col, 0.8))
        _line(c_bot)
        return True
    if name == "tab_header":
        w, h, r = float(p.get("w", 420)), float(p.get("h", 64)), float(p.get("r", 14))
        col = p.get("color", "#A83B33")
        sh = slide.shapes.add_shape(MSO_SHAPE.ROUND_2_SAME_RECTANGLE, _E(bx), _E(by), _E(w * sx), _E(h * sy))
        sh.adjustments[0] = min(0.5, r / max(min(w, h), 1.0))
        sh.adjustments[1] = 0.0
        _grad(sh, shade(col, 1.12), shade(col, 0.80), 1.0, 1.0, 90.0)
        _line(sh)
        tag = str(p.get("tag", "Readiness"))
        tw = len(tag) * 11 + 28
        _text(slide, bx + 22 * sx, by, (w - tw - 44) * sx, h * sy, p.get("text", "STEP 01"), p.get("font", "Barlow"), float(p.get("font_px", 26)) * sc, p.get("ink", "#F8D77B"), align=PP_ALIGN.LEFT)
        if tag:
            pill = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, _E(bx + (w - tw - 16) * sx), _E(by + (h / 2 - 15) * sy), _E(tw * sx), _E(30 * sy))
            pill.adjustments[0] = 0.5
            _solid(pill, p.get("tag_fill", "#FFFFFF"))
            _line(pill)
            _text(slide, bx + (w - tw - 16) * sx, by + (h / 2 - 15) * sy, tw * sx, 30 * sy, tag, "Inter", 16 * sc, p.get("tag_ink", "#A83B33"))
        return True
    if name == "ribbon_banner":
        w, h, f = float(p.get("w", 520)), float(p.get("h", 70)), float(p.get("fold", 26))
        col = p.get("color", "#A83B33")
        for pts_l in (
            [(0, f * 0.5), (f * 1.1, f * 0.5), (f * 1.1, h - f * 0.3), (0, h - f * 0.3), (f * 0.45, h * 0.5 + f * 0.1)],
            [(w, f * 0.5), (w - f * 1.1, f * 0.5), (w - f * 1.1, h - f * 0.3), (w, h - f * 0.3), (w - f * 0.45, h * 0.5 + f * 0.1)],
        ):
            tl = _poly(slide, [(bx + a * sx, by + b * sy) for a, b in pts_l], close=True)
            _solid(tl, shade(col, 0.72))
            _line(tl)
        mid = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, _E(bx + f * 0.9 * sx), _E(by), _E((w - f * 1.8) * sx), _E((h - f * 0.5) * sy))
        _solid(mid, col)
        _line(mid)
        _text(slide, bx + f * 0.9 * sx, by, (w - f * 1.8) * sx, (h - f * 0.5) * sy, p.get("text", "Why now"), p.get("font", "Inter"), float(p.get("font_px", 26)) * sc, p.get("ink", "#FFFFFF"))
        return True
    if name == "callout":
        w, h, r = float(p.get("w", 300)), float(p.get("h", 120)), float(p.get("r", 18))
        sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGULAR_CALLOUT, _E(bx), _E(by), _E(w * sx), _E(h * sy))
        sh.adjustments[0] = -0.32 if "l" in str(p.get("tail", "bl")) else 0.32
        sh.adjustments[1] = 0.70
        sh.adjustments[2] = min(0.5, r / max(min(w, h), 1.0))
        _solid(sh, p.get("color", "#FFFFFF"))
        _line(sh, p.get("stroke", "#A83B33"), 2.5 * sc)
        if p.get("shadow", True):
            _outer_shadow(sh, 0, 6 * sc, 10 * sc, p.get("stroke", "#A83B33"), 0.16)
        if p.get("text"):
            _text(slide, bx + 12 * sx, by, (w - 24) * sx, h * sy, p["text"], p.get("font", "Inter"), float(p.get("font_px", 19)) * sc, p.get("ink", "#221E1F"), bold=True)
        return True
    if name == "glass_card":
        w, h, r = float(p.get("w", 360)), float(p.get("h", 200)), float(p.get("r", 24))
        sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, _E(bx + 10 * sx), _E(by + 8 * sy), _E(w * sx), _E(h * sy))
        sh.adjustments[0] = min(0.5, r / max(min(w, h), 1.0))
        fill = p.get("fill", "#FFFFFF")
        _grad(sh, fill, fill, float(p.get("a_top", 0.42)), float(p.get("a_bot", 0.16)), 45.0)
        _line(sh, "#FFFFFF", 1.5 * sc, float(p.get("stroke_a", 0.65)))
        sd = p.get("shadow", (14, 36, 0.22))
        _outer_shadow(sh, float(sd[0]) * 0.5 * sc, float(sd[0]) * sc, float(sd[1]) * sc, p.get("tint", "#1E3557"), float(sd[2]))
        return True
    if name == "photo_circle":
        sz, ring_w = float(p.get("size", 300)), float(p.get("ring", 10))
        r = sz / 2 - ring_w - 6
        c = sz / 2
        outer = slide.shapes.add_shape(MSO_SHAPE.OVAL, _E(bx + (c - r - ring_w) * sx), _E(by + (c - r - ring_w) * sy), _E(2 * (r + ring_w) * sx), _E(2 * (r + ring_w) * sy))
        _solid(outer, p.get("ring_color", "#FFFFFF"))
        _line(outer)
        if p.get("shadow", True):
            _outer_shadow(outer, 4 * sc, 8 * sc, 16 * sc, "#0F2747", 0.25)
        href = str(p.get("href") or "")
        if href and not href.startswith(("http", "data:")) and Path(href).is_file() and (allowed is None or str(Path(href).resolve()) in allowed):
            pic = slide.shapes.add_picture(href, _E(bx + (c - r) * sx), _E(by + (c - r) * sy), _E(2 * r * sx), _E(2 * r * sy))
            prst = pic._element.find(".//" + qn("a:prstGeom"))
            if prst is not None:
                prst.set("prst", "ellipse")
            if fallbacks is not None:
                fallbacks.append({"slide": si + 1, "kind": "image", "why": "circular photo crop placed as picture", "box": [round(bx), round(by), round(sz * sx), round(sz * sy)]})
        else:
            inner = slide.shapes.add_shape(MSO_SHAPE.OVAL, _E(bx + (c - r) * sx), _E(by + (c - r) * sy), _E(2 * r * sx), _E(2 * r * sy))
            _solid(inner, p.get("fallback", "#6FA2D8"))
            _line(inner)
        return True
    if name == "photo_slices":
        w, h, k = float(p.get("w", 640)), float(p.get("h", 320)), max(1, int(p.get("k", 4)))
        sk, gap = h * float(p.get("skew", 0.10)), float(p.get("gap", 10))
        sw = (w - gap * (k - 1)) / k
        fbs = list(p.get("fallbacks", ("#4986C8", "#375787", "#6FA2D8", "#D7B977")))
        hrefs = list(p.get("hrefs") or ())
        for i in range(k):
            x = i * (sw + gap)
            href = str(hrefs[i]) if i < len(hrefs) else ""
            if href and not href.startswith(("http", "data:")) and Path(href).is_file() and (allowed is None or str(Path(href).resolve()) in allowed):
                pic = slide.shapes.add_picture(href, _E(bx + x * sx), _E(by), _E((sw + sk) * sx), _E(h * sy))
                prst = pic._element.find(".//" + qn("a:prstGeom"))
                if prst is not None:
                    prst.set("prst", "parallelogram")
                if fallbacks is not None:
                    fallbacks.append({"slide": si + 1, "kind": "image", "why": "sliced photo strip placed as picture", "box": [round(bx + x * sx), round(by), round((sw + sk) * sx), round(h * sy)]})
            else:
                sh = slide.shapes.add_shape(MSO_SHAPE.PARALLELOGRAM, _E(bx + x * sx), _E(by), _E((sw + sk) * sx), _E(h * sy))
                sh.adjustments[0] = min(0.5, sk / max(min(sw + sk, h), 1.0))
                _solid(sh, fbs[i % len(fbs)])
                _line(sh)
        return True
    return False


def add_pptx_shape(slide, it: dict, st=None, page=None, si: int = 0, fallbacks: list | None = None, allowed: set | None = None) -> bool:
    """Rebuild a Tier-N primitive from shapes.embed() as native editable PowerPoint shapes."""
    sh_info = it.get("shape") or {}
    name = sh_info.get("name", "")
    vw = max(1.0, float(sh_info.get("vw") or it.get("w") or 100.0))
    vh = max(1.0, float(sh_info.get("vh") or it.get("h") or 100.0))
    bx, by = float(it.get("x", 0.0)), float(it.get("y", 0.0))
    sx = float(it.get("w", vw)) / vw
    sy = float(it.get("h", vh)) / vh
    params = sh_info.get("params") or {}
    return (
        _build_kpi_flow(name, slide, bx, by, sx, sy, params)
        or _build_flow(name, slide, bx, by, sx, sy, params)
        or _build_structure(name, slide, bx, by, sx, sy, params)
        or _build_chrome_photo(name, slide, bx, by, sx, sy, params, page=page, si=si, fallbacks=fallbacks, allowed=allowed)
    )




