"""A drawing made of shapes (topology, floor plan, layers) moved from one PowerPoint into another: the same boxes, connectors and
words, still editable, scaled to the new place and in the new deck's colours. `preview` draws the same shapes as a picture for the
places where a picture is needed; the PPTX gets the shapes (`put`).
"""
from __future__ import annotations

import copy
import io
import re

from lxml import etree

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
PNS = "http://schemas.openxmlformats.org/presentationml/2006/main"
RNS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
DSP = "http://schemas.microsoft.com/office/drawing/2008/diagram"
a, p = (lambda t: f"{{{A}}}{t}"), (lambda t: f"{{{PNS}}}{t}")
# theme colours of any deck in the company's: one to one, so what was the same colour stays the same colour
COLOURS = {"accent1": "C7000B", "accent2": "595757", "accent3": "8C9BAE", "accent4": "E8A33D", "accent5": "3D6E9E", "accent6": "5B8F72",
           "lt1": "FFFFFF", "bg1": "FFFFFF", "dk1": "1F1F1F", "tx1": "1F1F1F", "lt2": "F2F2F2", "bg2": "F2F2F2", "dk2": "404040", "tx2": "404040", "hlink": "C7000B", "folHlink": "595757", "phClr": "C7000B"}


OFFICE = {"4472C4", "4F81BD", "5B9BD5", "156082", "0F6FC6"}


def theme_of(slide) -> dict | None:
    """The slide's own theme colours, by the names shapes use. None for the plain Office theme: nobody chose that blue, the new deck's
    colours are better."""
    m = slide.slide_layout.slide_master
    t = next((r.target_part.blob for r in m.part.rels.values() if r.reltype.endswith("/theme")), None)
    if t is None:
        return None
    sch = next(etree.fromstring(t).iter(a("clrScheme")), None)
    got = {etree.QName(c).localname: (c[0].get("lastClr") or c[0].get("val") or "").upper() for c in sch} if sch is not None else {}
    if not re.fullmatch(r"[0-9A-F]{6}", got.get("accent1", "")) or got["accent1"] in OFFICE:
        return None
    mp = m._element.find(p("clrMap"))
    for k in ("bg1", "tx1", "bg2", "tx2"):
        got[k] = got.get(mp.get(k) if mp is not None else "", COLOURS[k])
    return {k: v for k, v in got.items() if re.fullmatch(r"[0-9A-F]{6}", v)}


def _lum(c: str) -> float:
    v = [int(c.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]


def apart(x: str, y: str) -> float:
    p_, q = sorted((_lum(x), _lum(y)), reverse=True)
    return (p_ + .05) / (q + .05)


def _fill(el) -> str | None:
    pr, st = el.find(p("spPr")), el.find(p("style"))
    if pr is None:
        return None
    if pr.find(a("solidFill")) is not None:
        return _rgb(pr.find(a("solidFill")))
    if pr.find(a("gradFill")) is not None:
        return next((_rgb(g) for g in pr.iter(a("gs"))), None)
    if pr.find(a("noFill")) is None and st is not None and st.find(a("fillRef")) is not None and st.find(a("fillRef")).get("idx") != "0":
        return _rgb(st.find(a("fillRef")))
    return None


def readable(el) -> None:
    """Letters that would vanish on their own box in the new colours get dark or white instead."""
    for sp in el.iter(p("sp")):
        tb = sp.find(p("txBody"))
        if tb is None:
            continue
        back = _fill(sp) or "#ffffff"
        ref = sp.find(f"{p('style')}/{a('fontRef')}")
        base = (_rgb(ref) if ref is not None else None) or "#1f1f1f"
        for r in tb.iter(a("r")):
            rp = r.find(a("rPr"))
            own = _rgb(rp.find(a("solidFill"))) if rp is not None and rp.find(a("solidFill")) is not None else None
            if apart(own or base, back) >= 3:
                continue
            if rp is None:
                rp = etree.Element(a("rPr"))
                r.insert(0, rp)
            for old in rp.findall(a("solidFill")):
                rp.remove(old)
            f = etree.Element(a("solidFill"))
            etree.SubElement(f, a("srgbClr"), val="1F1F1F" if apart("#1f1f1f", back) >= apart("#ffffff", back) else "FFFFFF")
            rp.insert(1 if rp.find(a("ln")) is not None else 0, f)


def shapes_of(slide) -> tuple[list, tuple[float, float, float, float]]:
    """(elements ready to move, box around them in EMU). Title, footer and page number stay behind."""
    out = []
    title = slide.shapes.title
    H = slide.part.package.presentation_part.presentation.slide_height
    top = [x for x in slide.shapes if x.has_text_frame and x.text_frame.text.strip() and (x.top or 0) < H * .13 and "\n" not in x.text_frame.text.strip() and (x.width or 0) > (x.height or 1) * 4]
    big = max(top, key=lambda x: max([r.font.size.pt for q in x.text_frame.paragraphs for r in q.runs if r.font.size] or [30 if re.search(r"标题|title", x.name, re.I) else 18]), default=None) if title is None or not title.text_frame.text.strip() else None
    for x in slide.shapes:
        if big is not None and x.shape_id == big.shape_id and _fill_none(x):
            continue                    # the heading of the page, written in a plain text box
        if title is not None and x.shape_id == title.shape_id:
            continue
        if x.is_placeholder and str(x.placeholder_format.type).split(" ")[0] in ("TITLE", "CENTER_TITLE", "FOOTER", "SLIDE_NUMBER", "DATE", "SUBTITLE"):
            continue
        el = x._element
        if el.tag == p("graphicFrame"):
            out += _smartart(slide, el)
            continue
        el = copy.deepcopy(el)
        for ph in el.iter(p("ph")):
            pr = el.find(p("spPr"))
            if pr is not None and pr.find(a("xfrm")) is None and x.width:
                xf = etree.SubElement(pr, a("xfrm"))
                pr.insert(0, xf)
                etree.SubElement(xf, a("off"), x=str(x.left), y=str(x.top))
                etree.SubElement(xf, a("ext"), cx=str(x.width), cy=str(x.height))
            ph.getparent().remove(ph)
            break
        if _box(el):
            out.append(el)
    if not out:
        return [], (0, 0, 0, 0)
    b = [_box(e) for e in out]
    x0, y0 = min(q[0] for q in b), min(q[1] for q in b)
    return out, (x0, y0, max(q[0] + q[2] for q in b) - x0, max(q[1] + q[3] for q in b) - y0)


def _fill_none(x) -> bool:
    return x.shape_type == 17 or x._element.spPr.find(a("solidFill")) is None and x._element.find(p("style")) is None


def _smartart(slide, frame) -> list:
    """SmartArt keeps a drawn copy of itself in the file: those shapes, in place."""
    d = next((e for e in frame.iter() if e.tag.endswith("}relIds")), None)
    xf = frame.find(p("xfrm"))
    if d is None or xf is None:
        return []
    ox, oy = int(xf.find(a("off")).get("x")), int(xf.find(a("off")).get("y"))
    dm = slide.part.rels.get(d.get(f"{{{RNS}}}dm"))
    m = re.search(rb'relId="(rId\d+)"', dm.target_part.blob) if dm is not None else None
    rel = slide.part.rels.get(m[1].decode()) if m else None
    if rel is None:
        return []
    out = []
    for sp in etree.fromstring(rel.target_part.blob).iter(f"{{{DSP}}}sp"):
        t = etree.tostring(sp).decode()
        q = etree.fromstring(re.sub(r"(</?)dsp:", r"\1p:", t).replace(f'xmlns:dsp="{DSP}"', f'xmlns:p="{PNS}"'))
        for x in q.findall(p("txXfrm")):
            q.remove(x)
        off = q.find(f"{p('spPr')}/{a('xfrm')}/{a('off')}")
        if off is not None:
            off.set("x", str(int(off.get("x")) + ox))
            off.set("y", str(int(off.get("y")) + oy))
            out.append(q)
    return out


def _xf(el):
    pr = el.find(p("grpSpPr")) if el.tag == p("grpSp") else el.find(p("spPr"))
    return pr.find(a("xfrm")) if pr is not None else None


def _box(el):
    xf = _xf(el)
    if xf is None or xf.find(a("off")) is None or xf.find(a("ext")) is None:
        return None
    o, e = xf.find(a("off")), xf.find(a("ext"))
    return int(o.get("x")), int(o.get("y")), int(e.get("cx")), int(e.get("cy"))


def recolour(el, colours: dict | None = None) -> None:
    c = {**COLOURS, **(colours or {})}
    for s in list(el.iter(a("schemeClr"))):
        n = etree.Element(a("srgbClr"), val=c.get(s.get("val"), "404040"))
        n.extend(list(s))
        s.getparent().replace(s, n)
    for s in list(el.iter(a("sysClr"))):        # "the colour of a window": black or white, as the file last saw it
        n = etree.Element(a("srgbClr"), val=s.get("lastClr") or ("FFFFFF" if s.get("val") == "window" else "000000"))
        n.extend(list(s))
        s.getparent().replace(s, n)
    for r in el.iter(a("fillRef")):         # flat, like the rest of the page: no theme gradient, no theme shadow
        if r.get("idx") not in ("0", "1"):
            r.set("idx", "1")
    for r in el.iter(a("effectRef")):
        r.set("idx", "0")


def _rgb(holder) -> str | None:
    """#rrggbb of a colour holder with the usual lighter and darker marks."""
    c = holder.find(a("srgbClr")) if holder is not None else None
    if c is None:
        return None
    v = [int(c.get("val")[i:i + 2], 16) for i in (0, 2, 4)]
    for m in c:
        k, x = etree.QName(m).localname, int(m.get("val") or 0) / 100000
        if k in ("lumMod", "shade"):
            v = [q * x for q in v]
        elif k == "lumOff":
            v = [q + 255 * x for q in v]
        elif k == "tint":
            v = [q * x + 255 * (1 - x) for q in v]
    return "#" + "".join(f"{max(0, min(255, round(q))):02x}" for q in v)


def _flat(els, ox=0.0, oy=0.0, kx=1.0, ky=1.0):
    """(element, x, y, w, h) of every shape, groups opened."""
    for el in els:
        b = _box(el)
        if not b:
            continue
        x, y, w, h = ox + b[0] * kx, oy + b[1] * ky, b[2] * kx, b[3] * ky
        if el.tag == p("grpSp"):
            xf = _xf(el)
            co, ce = xf.find(a("chOff")), xf.find(a("chExt"))
            if co is None or ce is None:
                continue
            sx, sy = w / max(1, int(ce.get("cx"))), h / max(1, int(ce.get("cy")))
            yield from _flat([c for c in el if c.tag in (p("sp"), p("cxnSp"), p("grpSp"), p("pic"))], x - int(co.get("x")) * sx, y - int(co.get("y")) * sy, sx, sy)
        else:
            yield el, x, y, w, h


def factor(box, w_pt: float, h_pt: float) -> float:
    """How much smaller or larger the drawing gets in a place of that size. It is never blown up more than 1.6 times."""
    return min(w_pt * 12700 / max(1, box[2]), h_pt * 12700 / max(1, box[3]), 1.6)


def smallest(els) -> float:
    s = [int(r.get("sz")) / 100 for e in els for r in e.iter(a("rPr"), a("defRPr"), a("endParaRPr")) if r.get("sz")]
    return min(s) if s else 18.0


def svg(els, box, slide=None) -> str:
    """The drawing as SVG, made from the very shapes that go into the file: what the preview shows is what PowerPoint opens."""
    from html import escape
    import base64
    k = 1 / 12700                           # one unit is one point
    out = []
    for el, x, y, w, h in _flat(els):
        x, y, w, h = (x - box[0]) * k, (y - box[1]) * k, w * k, h * k
        xf, pr, st = _xf(el), el.find(p("spPr")), el.find(p("style"))
        fill = _rgb(pr.find(a("solidFill"))) if pr.find(a("solidFill")) is not None else None
        if fill is None and pr.find(a("gradFill")) is not None:
            fill = next((_rgb(g) for g in pr.iter(a("gs"))), None)
        if fill is None and pr.find(a("noFill")) is None and st is not None and st.find(a("fillRef")) is not None and st.find(a("fillRef")).get("idx") != "0":
            fill = _rgb(st.find(a("fillRef")))
        ln = pr.find(a("ln"))
        line, lw = None, 1.0
        if ln is not None:
            lw = int(ln.get("w") or 12700) * k
            line = _rgb(ln.find(a("solidFill")))
        if line is None and (ln is None or ln.find(a("noFill")) is None) and st is not None and st.find(a("lnRef")) is not None and st.find(a("lnRef")).get("idx") != "0":
            line = _rgb(st.find(a("lnRef")))
        dash = f' stroke-dasharray="{lw * 4:.1f} {lw * 3:.1f}"' if ln is not None and ln.find(a("prstDash")) is not None and ln.find(a("prstDash")).get("val") != "solid" else ""
        ink = f'fill="{fill or "none"}" stroke="{line or "none"}" stroke-width="{lw:.2f}"{dash}'
        geo = pr.find(a("prstGeom"))
        kind = geo.get("prst") if geo is not None else "rect"
        turn = f' transform="rotate({int(xf.get("rot")) / 60000:.1f} {x + w / 2:.1f} {y + h / 2:.1f})"' if xf.get("rot") else ""
        if el.tag == p("pic"):
            blip = next(el.iter(a("blip")), None)
            rel = slide.part.rels.get(blip.get(f"{{{RNS}}}embed")) if slide is not None and blip is not None else None
            mime = re.search(r"png|jpe?g|gif", rel.target_part.content_type) if rel is not None else None
            if mime:
                out.append(f'<image x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" preserveAspectRatio="none" href="data:image/{mime[0]};base64,{base64.b64encode(rel.target_part.blob).decode()}"/>')
            continue
        if el.tag == p("cxnSp") or "onnector" in kind or kind == "line":
            x1, x2 = (x + w, x) if xf.get("flipH") == "1" else (x, x + w)
            y1, y2 = (y + h, y) if xf.get("flipV") == "1" else (y, y + h)
            pts = [(x1, y1), ((x1 + x2) / 2, y1), ((x1 + x2) / 2, y2), (x2, y2)] if kind.startswith("bent") or kind.startswith("curved") else [(x1, y1), (x2, y2)]
            col = line or "#595757"
            out.append(f'<g{turn}><polyline points="{" ".join(f"{q[0]:.1f},{q[1]:.1f}" for q in pts)}" fill="none" stroke="{col}" stroke-width="{lw:.2f}"{dash}/>')
            for end, q, z in (("tailEnd", pts[-1], pts[-2]), ("headEnd", pts[0], pts[1])):
                e = ln.find(a(end)) if ln is not None else None
                if e is not None and e.get("type") not in (None, "none"):
                    d = max(1e-6, ((q[0] - z[0]) ** 2 + (q[1] - z[1]) ** 2) ** .5)
                    ux, uy, s = (q[0] - z[0]) / d, (q[1] - z[1]) / d, 4 + lw * 2
                    out.append(f'<path d="M{q[0]:.1f} {q[1]:.1f}L{q[0] - ux * s - uy * s / 2:.1f} {q[1] - uy * s + ux * s / 2:.1f}L{q[0] - ux * s + uy * s / 2:.1f} {q[1] - uy * s - ux * s / 2:.1f}Z" fill="{col}"/>')
            out.append("</g>")
            continue
        path = POLY.get(kind)
        if kind in ("ellipse", "flowChartConnector"):
            out.append(f'<ellipse cx="{x + w / 2:.1f}" cy="{y + h / 2:.1f}" rx="{w / 2:.1f}" ry="{h / 2:.1f}" {ink}{turn}/>')
        elif path:
            fx, fy = xf.get("flipH") == "1", xf.get("flipV") == "1"
            q = " ".join(f"{x + (1 - u if fx else u) * w:.1f},{y + (1 - v if fy else v) * h:.1f}" for u, v in path)
            out.append(f'<polygon points="{q}" {ink}{turn}/>')
        elif pr.find(a("custGeom")) is not None:
            out.append(_free(pr.find(a("custGeom")), x, y, w, h, ink, turn))
        elif fill or line:
            r = min(w, h) * .1667 if "round" in kind.lower() else 0
            out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r:.1f}" {ink}{turn}/>')
        out.append(_words(el, x, y, w, h, st, escape))
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-4 -4 {box[2] * k + 8:.1f} {box[3] * k + 8:.1f}">{"".join(out)}</svg>'


POLY = {"triangle": [(.5, 0), (1, 1), (0, 1)], "diamond": [(.5, 0), (1, .5), (.5, 1), (0, .5)], "flowChartDecision": [(.5, 0), (1, .5), (.5, 1), (0, .5)], "parallelogram": [(.2, 0), (1, 0), (.8, 1), (0, 1)],
        "trapezoid": [(.2, 0), (.8, 0), (1, 1), (0, 1)], "hexagon": [(.15, 0), (.85, 0), (1, .5), (.85, 1), (.15, 1), (0, .5)], "homePlate": [(0, 0), (.85, 0), (1, .5), (.85, 1), (0, 1)], "chevron": [(0, 0), (.85, 0), (1, .5), (.85, 1), (0, 1), (.15, .5)],
        "rightArrow": [(0, .25), (.65, .25), (.65, 0), (1, .5), (.65, 1), (.65, .75), (0, .75)], "leftArrow": [(1, .25), (.35, .25), (.35, 0), (0, .5), (.35, 1), (.35, .75), (1, .75)],
        "downArrow": [(.25, 0), (.75, 0), (.75, .6), (1, .6), (.5, 1), (0, .6), (.25, .6)], "upArrow": [(.25, 1), (.75, 1), (.75, .4), (1, .4), (.5, 0), (0, .4), (.25, .4)],
        "leftRightArrow": [(0, .5), (.2, 0), (.2, .25), (.8, .25), (.8, 0), (1, .5), (.8, 1), (.8, .75), (.2, .75), (.2, 1)]}


def _free(g, x, y, w, h, ink, turn) -> str:
    d = []
    for path in g.iter(a("path")):
        W, H = max(1, int(path.get("w") or 1)), max(1, int(path.get("h") or 1))
        for c in path:
            t = etree.QName(c).localname
            pts = " ".join(f"{x + _i(q.get('x')) / W * w:.1f} {y + _i(q.get('y')) / H * h:.1f}" for q in c.iter(a("pt")))
            d.append({"moveTo": "M", "lnTo": "L", "cubicBezTo": "C", "quadBezTo": "Q"}.get(t, "Z" if t == "close" else "") + (pts if t != "close" else ""))
    return f'<path d="{" ".join(d)}" {ink}{turn}/>'


def _i(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _words(el, x, y, w, h, st, escape) -> str:
    tb = el.find(p("txBody"))
    if tb is None:
        return ""
    turn = (tb.find(a("bodyPr")).get("vert") if tb.find(a("bodyPr")) is not None else None) or "horz"
    around = ""
    if turn in ("vert", "eaVert", "vert270") and re.search(r"[A-Za-z]{3}", "".join(t.text or "" for t in tb.iter(a("t")))):       # sideways words
        around = f' transform="rotate({-90 if turn == "vert270" else 90} {x + w / 2:.1f} {y + h / 2:.1f})"'
        x, y, w, h = x + w / 2 - h / 2, y + h / 2 - w / 2, h, w
    base = _rgb(st.find(a("fontRef"))) if st is not None and st.find(a("fontRef")) is not None else None
    bp = tb.find(a("bodyPr"))
    na = bp.find(a("normAutofit")) if bp is not None else None
    fs = int(na.get("fontScale") or 100000) / 100000 if na is not None else 1
    lines = []
    for par in tb.findall(a("p")):
        r = [q for q in par if q.tag in (a("r"), a("br"), a("fld"))]
        said = [q for q in r if q.find(a("rPr")) is not None and (q.findtext(a("t")) or "").strip()]
        rp = max(said, key=lambda q: len(q.findtext(a("t")))).find(a("rPr")) if said else None         # the run that holds most of the words
        size = (int(rp.get("sz")) / 100 if rp is not None and rp.get("sz") else 18) * fs
        col = (_rgb(rp.find(a("solidFill"))) if rp is not None and rp.find(a("solidFill")) is not None else None) or base or "#1f1f1f"
        pp = par.find(a("pPr"))
        al = (pp.get("algn") if pp is not None else None) or "l"
        t = "".join("\n" if q.tag == a("br") else (q.findtext(a("t")) or "") for q in r)
        if not t.strip():
            continue
        room = max(size, w - 14.4)
        for piece in t.split("\n"):
            cur, wd = "", 0.0
            for word in re.findall(r"[\u2e80-\uffff]|[^\s\u2e80-\uffff]+\s*|\s+", piece):
                q = sum(size if ord(c) > 0x2e80 else size * .53 for c in word)
                if cur and wd + q > room * 1.02 and (bp is None or bp.get("wrap") != "none"):
                    lines.append((cur, size, col, al, rp is not None and rp.get("b") == "1"))
                    cur, wd = "", 0.0
                cur, wd = cur + word, wd + q
            if cur.strip():
                lines.append((cur, size, col, al, rp is not None and rp.get("b") == "1"))
    if not lines:
        return ""
    tall = sum(s * 1.2 for _, s, *_ in lines)
    anchor = (bp.get("anchor") if bp is not None else None) or "t"
    top = y + (h - tall) / 2 if anchor == "ctr" else y + h - tall - 3.6 if anchor == "b" else y + 3.6
    out = []
    for t, s, col, al, bold in lines:
        tx, an = (x + w / 2, "middle") if al == "ctr" else (x + w - 7.2, "end") if al == "r" else (x + 7.2, "start")
        out.append(f'<text x="{tx:.1f}" y="{top + s * .95:.1f}" font-size="{s:.1f}" fill="{col}" text-anchor="{an}"{" font-weight=" + chr(34) + "700" + chr(34) if bold else ""} font-family="Arial, Microsoft YaHei, Noto Sans CJK SC, sans-serif">{escape(t.strip())}</text>')
        top += s * 1.2
    return f"<g{around}>{''.join(out)}</g>" if around else "".join(out)


def put(slide, els, box, x: int, y: int, w: int, h: int, source=None) -> None:
    """The shapes on `slide`, as one group fitted into the place x, y, w, h (EMU) and centred. `source`: the slide they came from, for pictures."""
    k = min(w / max(1, box[2]), h / max(1, box[3]), 1.6)
    gw, gh = int(box[2] * k), int(box[3] * k)
    gx, gy = x + (w - gw) // 2, y + (h - gh) // 2
    g = etree.fromstring(f'<p:grpSp xmlns:p="{PNS}" xmlns:a="{A}"><p:nvGrpSpPr><p:cNvPr id="{900 + len(slide.shapes)}" name="Drawing"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="{gx}" y="{gy}"/><a:ext cx="{gw}" cy="{gh}"/><a:chOff x="{box[0]}" y="{box[1]}"/><a:chExt cx="{box[2]}" cy="{box[3]}"/></a:xfrm></p:grpSpPr></p:grpSp>')
    n = 1000
    renum = {}
    for el in els:
        el = copy.deepcopy(el)
        for c in el.iter(p("cNvPr")):
            n += 1
            renum[c.get("id")] = str(n)
            c.set("id", str(n))
            c.set("descr", "")
            for lk in list(c):              # links and extensions point into the old file
                c.remove(lk)
        for lk in [q for q in el.iter() if etree.QName(q).localname in ("hlinkClick", "hlinkHover", "extLst", "custDataLst")]:
            lk.getparent().remove(lk)
        for b in list(el.iter(a("blip"))):
            rel = source.part.rels.get(b.get(f"{{{RNS}}}embed")) if source is not None else None
            if rel is not None:
                _, rid = slide.part.get_or_add_image_part(io.BytesIO(rel.target_part.blob))
                b.set(f"{{{RNS}}}embed", rid)
        for r in el.iter(a("rPr"), a("defRPr"), a("endParaRPr")):       # a group scales its shapes, not its letters
            r.set("sz", str(max(100, round(int(r.get("sz") or 1800) * k))))
        for r in el.iter(a("r")):
            if r.find(a("rPr")) is None:
                q = etree.Element(a("rPr"), sz=str(round(1800 * k)))
                r.insert(0, q)
        for bp in el.iter(a("bodyPr")):
            for s, d in (("lIns", 91440), ("rIns", 91440), ("tIns", 45720), ("bIns", 45720)):
                bp.set(s, str(int(int(bp.get(s) or d) * k)))
        g.append(el)
    for c in g.iter(a("stCxn"), a("endCxn")):           # connectors keep sticking to their boxes
        if c.get("id") in renum:
            c.set("id", renum[c.get("id")])
        else:
            c.getparent().remove(c)
    slide.shapes._spTree.append(g)
