"""A new native chart from the cells that are selected, and pictures and charts that are moved or taken away. The other drawings of the sheet
keep their XML."""
from __future__ import annotations

import re
from xml.sax.saxutils import escape

from lxml import etree

from . import EditError
from .sheet_book import MAX_C, MAX_R, R, addr, area, col, dump, local, place
from .sheet_do import Work, around, clip, do, head_row
from .sheet_formula import quote
from .sheet_show import is_date, show

XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
D = f"{{{XDR}}}"
KINDS = {"column": "柱形图 | column chart", "bar": "条形图 | bar chart", "line": "折线图 | line chart", "pie": "饼图 | pie chart", "area": "面积图 | area chart", "scatter": "散点图 | scatter chart"}
EMU = 9525


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


@do("chart")
def chart(w: Work, x: dict) -> str:
    """{ref, type: column|bar|line|pie|area|scatter, title, stack, at}: one series for each column of numbers, the first column names the points."""
    i, sh = w.sheet(x)
    w.guard(i, sh)
    kind = x.get("type") or "column"
    if kind not in KINDS:
        raise EditError("没有这种图表 | There is no such chart")
    a = clip(sh, area(x["ref"]))
    if a[0] == a[2] and a[1] == a[3]:
        a = around(sh, a[0], a[1])
    w.e.ready(i, *a)

    def val(r, c):
        k = sh.cell(r, c)
        return w.e.new.get((i, r, c), k.v if k else None)

    def text(r, c):
        k = sh.cell(r, c)
        return show(val(r, c), w.b.styles.code(k.s), w.b.d1904)[0] if k else ""

    def ref(r1, c1, r2, c2):
        return f"{quote(sh.name)}!${col(c1)}${r1}" + ("" if (r1, c1) == (r2, c2) else f":${col(c2)}${r2}")
    head = head_row(w, sh, a) or (a[2] > a[0] and not any(_num(val(a[0], c)) for c in range(a[1], a[3] + 1)))
    top = a[0] + head
    cols = [c for c in range(a[1], a[3] + 1) if any(_num(val(r, c)) for r in range(top, a[2] + 1))]
    first = sh.cell(top, a[1])
    named = a[3] > a[1] and (a[1] not in cols or (first is not None and is_date(w.b.styles.code(first.s))) or kind == "scatter")
    cols = [c for c in cols if not (named and c == a[1])]
    if not cols:
        raise EditError("选中的格子里没有数字，画不出图表 | There are no numbers in the selection to draw")
    if len(cols) > 12:
        raise EditError("列太多了，请少选几列 | Too many columns: choose fewer")
    if kind == "pie":
        cols = cols[:1]
    last = a[2]
    while last > top and all(val(last, c) is None for c in cols):
        last -= 1

    def cache(r1, r2, c, numbers):
        pts = [(n, val(r, c)) for n, r in enumerate(range(r1, r2 + 1))]
        body = "".join(f'<c:pt idx="{n}"><c:v>{escape(repr(v) if numbers else text(r1 + n, c))}</c:v></c:pt>' for n, v in pts if (_num(v) if numbers else v is not None))
        return ("<c:formatCode>General</c:formatCode>" if numbers else "") + f'<c:ptCount val="{len(pts)}"/>{body}'
    ser = []
    for n, c in enumerate(cols):
        t = f'<c:ser><c:idx val="{n}"/><c:order val="{n}"/>'
        if head:
            t += f"<c:tx><c:strRef><c:f>{escape(ref(a[0], c, a[0], c))}</c:f><c:strCache><c:ptCount val=\"1\"/><c:pt idx=\"0\"><c:v>{escape(text(a[0], c))}</c:v></c:pt></c:strCache></c:strRef></c:tx>"
        colour = f'<a:solidFill><a:schemeClr val="accent{n % 6 + 1}"/></a:solidFill>'
        if kind == "line":
            t += f'<c:spPr><a:ln w="28575" cap="rnd">{colour}<a:round/></a:ln></c:spPr><c:marker><c:symbol val="none"/></c:marker>'
        elif kind == "scatter":
            t += f'<c:spPr><a:ln w="19050"><a:noFill/></a:ln></c:spPr><c:marker><c:symbol val="circle"/><c:size val="6"/><c:spPr>{colour}</c:spPr></c:marker>'
        elif kind == "pie":
            t += "".join(f'<c:dPt><c:idx val="{k}"/><c:bubble3D val="0"/><c:spPr><a:solidFill><a:schemeClr val="accent{k % 6 + 1}"/></a:solidFill></c:spPr></c:dPt>' for k in range(min(last - top + 1, 24)))
        else:
            t += f"<c:spPr>{colour}</c:spPr>" + ('<c:invertIfNegative val="0"/>' if kind in ("column", "bar") else "")
        x_, y_ = ("xVal", "yVal") if kind == "scatter" else ("cat", "val")
        if named:
            f = escape(ref(top, a[1], last, a[1]))
            if kind == "scatter":
                t += f"<c:{x_}><c:numRef><c:f>{f}</c:f><c:numCache>{cache(top, last, a[1], True)}</c:numCache></c:numRef></c:{x_}>"
            else:
                t += f"<c:{x_}><c:strRef><c:f>{f}</c:f><c:strCache>{cache(top, last, a[1], False)}</c:strCache></c:strRef></c:{x_}>"
        t += f"<c:{y_}><c:numRef><c:f>{escape(ref(top, c, last, c))}</c:f><c:numCache>{cache(top, last, c, True)}</c:numCache></c:numRef></c:{y_}>"
        ser.append(t + ('<c:smooth val="0"/>' if kind in ("line", "scatter") else "") + "</c:ser>")
    ax = '<c:axId val="50010"/><c:axId val="50020"/>'
    body = "".join(ser)
    stack = bool(x.get("stack")) and len(cols) > 1
    group = f'<c:grouping val="{"stacked" if stack else "clustered" if kind in ("column", "bar") else "standard"}"/>'
    plot = {"column": f'<c:barChart><c:barDir val="col"/>{group}<c:varyColors val="0"/>{body}<c:gapWidth val="80"/>{ax}</c:barChart>',
            "bar": f'<c:barChart><c:barDir val="bar"/>{group}<c:varyColors val="0"/>{body}<c:gapWidth val="80"/>{ax}</c:barChart>',
            "line": f'<c:lineChart>{group}<c:varyColors val="0"/>{body}<c:marker val="1"/>{ax}</c:lineChart>', "area": f'<c:areaChart>{group}<c:varyColors val="0"/>{body}{ax}</c:areaChart>',
            "pie": f'<c:pieChart><c:varyColors val="1"/>{body}<c:firstSliceAng val="0"/></c:pieChart>',
            "scatter": f'<c:scatterChart><c:scatterStyle val="lineMarker"/><c:varyColors val="0"/>{body}{ax}</c:scatterChart>'}[kind]
    if stack and kind in ("column", "bar"):
        plot = plot.replace('<c:gapWidth val="80"/>', '<c:gapWidth val="80"/><c:overlap val="100"/>')
    flat = kind == "bar"
    grid = '<c:majorGridlines><c:spPr><a:ln w="9525"><a:solidFill><a:srgbClr val="D9D9D9"/></a:solidFill></a:ln></c:spPr></c:majorGridlines>'

    def axis(tag, i1, i2, pos, more, lines=""):
        turn = "maxMin" if flat and i1 == "50010" else "minMax"
        return (f'<c:{tag}><c:axId val="{i1}"/><c:scaling><c:orientation val="{turn}"/></c:scaling><c:delete val="0"/><c:axPos val="{pos}"/>{lines}<c:numFmt formatCode="General" sourceLinked="1"/>'
                f'<c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="low"/><c:crossAx val="{i2}"/><c:crosses val="{"max" if flat and i1 == "50020" else "autoZero"}"/>{more}</c:{tag}>')
    if kind == "scatter":
        axes = axis("valAx", "50010", "50020", "b", '<c:crossBetween val="midCat"/>') + axis("valAx", "50020", "50010", "l", '<c:crossBetween val="midCat"/>', grid)
    else:
        axes = "" if kind == "pie" else (axis("catAx", "50010", "50020", "l" if flat else "b", '<c:auto val="1"/><c:lblAlgn val="ctr"/><c:lblOffset val="100"/><c:noMultiLvlLbl val="0"/>')
                                         + axis("valAx", "50020", "50010", "b" if flat else "l", f'<c:crossBetween val="{"midCat" if kind == "area" else "between"}"/>', grid))
    title = str(x.get("title") or (text(a[0], cols[0]) if head and len(cols) == 1 else "")).strip()[:120]
    if title:
        named_t = f'<c:title><c:tx><c:rich><a:bodyPr/><a:p><a:pPr><a:defRPr sz="1400" b="1"/></a:pPr><a:r><a:rPr lang="zh-CN" sz="1400" b="1"/><a:t>{escape(title)}</a:t></a:r></a:p></c:rich></c:tx><c:overlay val="0"/></c:title>'
    else:
        named_t = ""
    legend = '<c:legend><c:legendPos val="b"/><c:overlay val="0"/></c:legend>' if len(cols) > 1 or kind == "pie" else ""
    blob = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<c:chartSpace xmlns:c="{C}" xmlns:a="{A}" xmlns:r="{R}"><c:roundedCorners val="0"/><c:chart>{named_t}<c:autoTitleDeleted val="{0 if title else 1}"/>'
            f'<c:plotArea><c:layout/>{plot}{axes}</c:plotArea>{legend}<c:plotVisOnly val="1"/><c:dispBlanksAs val="gap"/></c:chart></c:chartSpace>').encode()
    b = w.b
    part = b.free("xl/charts/chart{}.xml")
    b.write(part, blob, "application/vnd.openxmlformats-officedocument.drawingml.chart+xml")
    draw = next((t for ty, t, _ in b.rels(sh.part).values() if ty.endswith("/drawing")), None)
    if draw is None:
        draw = b.free("xl/drawings/drawing{}.xml")
        b.write(draw, f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<xdr:wsDr xmlns:xdr="{XDR}" xmlns:a="{A}"/>'.encode(), "application/vnd.openxmlformats-officedocument.drawing+xml")
        rid = b.relate(sh.part, "drawing", draw)
        root = sh.fresh()
        old = place(root, "drawing")
        e = etree.Element(old.tag, nsmap={"r": R})
        e.set(f"{{{R}}}id", rid)
        old.getparent().replace(old, e)
        sh.edit(root)
    rid = b.relate(draw, "chart", part)
    root = b.xml(draw)
    top_, left = area(x["at"])[:2] if x.get("at") else (a[0], min(sh.size()[1] + 2, MAX_C - 8))
    ids = [int(e.get("id")) for e in root.iter() if isinstance(e.tag, str) and local(e) == "cNvPr" and (e.get("id") or "").isdigit()]
    name = f"图表 {len(ids) + 1}"
    root.append(etree.fromstring(
        f'<xdr:oneCellAnchor xmlns:xdr="{XDR}" xmlns:a="{A}"><xdr:from><xdr:col>{left - 1}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{top_ - 1}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
        f'<xdr:ext cx="{520 * EMU}" cy="{300 * EMU}"/><xdr:graphicFrame macro=""><xdr:nvGraphicFramePr><xdr:cNvPr id="{max(ids, default=1) + 1}" name="{name}"/><xdr:cNvGraphicFramePr/></xdr:nvGraphicFramePr>'
        f'<xdr:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></xdr:xfrm><a:graphic><a:graphicData uri="{C}"><c:chart xmlns:c="{C}" xmlns:r="{R}" r:id="{rid}"/></a:graphicData></a:graphic></xdr:graphicFrame>'
        "<xdr:clientData/></xdr:oneCellAnchor>"))
    b.write(draw, dump(root))
    w.changed += 1
    zh, en = KINDS[kind].split(" | ")
    return f"加了{zh}，在 {addr(top_, left)} | Added a {en} at {addr(top_, left)}"


@do("draw")
def draw_(w: Work, x: dict) -> str:
    """{n, off: true} takes a picture or chart away; {n, at, dx, dy, px: [w, h]} puts it somewhere else."""
    i, sh = w.sheet(x)
    w.guard(i, sh)
    part = next((t for ty, t, _ in w.b.rels(sh.part).values() if ty.endswith("/drawing")), None)
    root = w.b.xml(part) if part else None
    n = int(x.get("n", -1))
    if root is None or not 0 <= n < len(root):
        raise EditError("没有这个图 | This picture is not there")
    e = root[n]
    name = next((k.get("name") for k in e.iter() if isinstance(k.tag, str) and local(k) == "cNvPr"), None) or "图"
    if x.get("off"):
        root.remove(e)                                     # its chart part stays, unused parts do no harm
        used = {v for k in root.iter() if isinstance(k.tag, str) for a_, v in k.attrib.items() if a_.startswith("{" + R)}
        gone = [t for rid, (_, t, out) in w.b.rels(part).items() if rid not in used and not out and re.search(r"/charts/", t)]
        w.b.write(part, dump(root))
        if gone:
            w.b.unrelate(part, lambda ty, t, out: t in gone)
            from .sheet_shift import away
            for t in gone:
                away(w.b, t)
        return f"删除了 {name} | Took away {name}"
    r, c, *_ = area(x["at"])
    wd, ht = (max(int(v), 8) for v in x["px"])
    keep = [k for k in e if local(k) not in ("from", "to", "ext", "pos")]
    new = etree.Element(D + "oneCellAnchor", nsmap=e.nsmap)
    f = etree.SubElement(new, D + "from")
    for t, v in (("col", min(c, MAX_C) - 1), ("colOff", max(int(x.get("dx") or 0), 0) * EMU), ("row", min(r, MAX_R) - 1), ("rowOff", max(int(x.get("dy") or 0), 0) * EMU)):
        etree.SubElement(f, D + t).text = str(v)
    etree.SubElement(new, D + "ext", cx=str(wd * EMU), cy=str(ht * EMU))
    new.extend(keep)
    root.replace(e, new)
    w.b.write(part, dump(root))
    return f"{name} 移到 {addr(r, c)} | Moved {name} to {addr(r, c)}"
