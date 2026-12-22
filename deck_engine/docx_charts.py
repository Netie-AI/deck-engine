"""Native Word charts in the DOCX.

python-docx cannot draw a chart, but Word and PowerPoint share one chart format (DrawingML chart
part plus an embedded workbook). So the doc chart is built by the same native code the PPTX uses
(`pptx_out._chart`), in a throwaway presentation, and its chart part and workbook are moved into
the Word package and placed inline. The reader gets a chart they can edit in Word (Edit Data opens
the numbers), styled like the deck's native chart.

Kinds with annotations drawn as separate shapes (marks) and point charts (scatter, bubble) stay
pictures; the caller lists them in docx_notes.
"""
from __future__ import annotations

import html as _html
import json
import re

from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml
from lxml import etree

CT_CHART = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"
CT_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
RT_CHART = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart"
RT_PACKAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/package"
NS_C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
KINDS = ("column", "stacked", "combo", "hbar", "line", "area", "waterfall", "donut", "dumbbell",
         "radar", "gantt", "tornado")      # stacked100 and pareto arrive as stacked and combo


def native_spec(chart_html: str) -> dict | None:
    """The chart's data as `charts.render` wrote it into data-chart (the same JSON the PPTX reads)."""
    m = re.search(r'data-chart="([^"]*)"', chart_html or "")
    return json.loads(_html.unescape(m.group(1))) if m else None


def why_not(native: dict | None) -> str | None:
    """None when the chart can be native in Word, else the reason it stays a picture."""
    if not native:
        return "no chart data"
    if native.get("chart") not in KINDS:
        return f"kind '{native.get('chart')}' is drawn as points"
    if native.get("marks"):
        return "annotations (marks) are drawn as shapes"
    if native.get("center"):
        return "the figure in the middle of the ring is drawn as text"
    return None


def _same_figures(ch, native: dict, st) -> None:
    """What the page shows and the plain native chart leaves out: the shares of a donut. And no title of
    its own: Word prints the name of a lone series as one, and the document already has a caption."""
    from pptx.util import Pt

    from .pptx_out import _rgb
    from .util import luminance
    ch.has_title = False
    if native.get("chart") != "donut":
        return
    plot = ch.plots[0]
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.show_percentage, dl.show_value = True, False
    dl.number_format, dl.number_format_is_linked = "0%", False
    colors = native["series"][0].get("point_colors") or []
    for j, point in enumerate(plot.series[0].points):
        fill = colors[j] if j < len(colors) and colors[j] else "#000000"
        font = point.data_label.font
        font.size, font.bold, font.name = Pt(9), True, st.office_font("num")[0]
        font.color.rgb = _rgb("#FFFFFF" if luminance(fill) < 0.4 else st.c["ink"])
    # a label of one point (and its series) starts as "value" or off; ask for the share
    for el in [*ch._chartSpace.iter(f"{{{NS_C}}}dLbl"), *ch._chartSpace.iter(f"{{{NS_C}}}dLbls")]:
        for tag, val in (("showVal", "0"), ("showPercent", "1")):
            hit = el.find(f"{{{NS_C}}}{tag}")
            if hit is not None:
                hit.set("val", val)


def _chart_parts(native: dict, st, w_px: float, h_px: float):
    """(chart XML element, workbook bytes) built by the PPTX chart code."""
    from pptx import Presentation

    from . import pptx_out
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    ch = pptx_out._chart(slide, {"spec": native, "x": 0, "y": 0, "w": w_px, "h": h_px}, st)
    if ch is None:
        return None
    pptx_out._keep_negatives_filled(ch)
    if native.get("frame"):
        pptx_out._fit_frame(ch, native)
    _same_figures(ch, native, st)
    cp = slide.shapes[-1].chart_part
    xlsx = cp.chart_workbook.xlsx_part.blob
    return etree.fromstring(cp.blob), xlsx


def add(doc, paragraph, native: dict, st, w_px: float, h_px: float, width_emu: int) -> bool:
    """Put a native chart inline in `paragraph`. False (and nothing added) if it cannot be native."""
    if why_not(native):
        return False
    built = _chart_parts(native, st, w_px, h_px)
    if built is None:
        return False
    chart_el, xlsx = built
    pkg = doc.part.package
    n = 1 + sum(1 for p in pkg.iter_parts() if str(p.partname).startswith("/word/charts/chart"))
    book = Part(PackURI(f"/word/embeddings/Microsoft_Excel_Sheet{n}.xlsx"), CT_XLSX, xlsx, pkg)
    part = Part(PackURI(f"/word/charts/chart{n}.xml"), CT_CHART, b"", pkg)
    rid_book = part.relate_to(book, RT_PACKAGE)
    ext = chart_el.find(f"{{{NS_C}}}externalData")
    if ext is not None:
        ext.set(f"{{{NS_R}}}id", rid_book)
    part._blob = etree.tostring(chart_el, xml_declaration=True, encoding="UTF-8", standalone=True)
    rid = doc.part.relate_to(part, RT_CHART)
    cx, cy = int(width_emu), int(width_emu * h_px / w_px)
    did = doc.part.next_id
    drawing = parse_xml(
        '<w:drawing xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        ' xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"'
        ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
        f' xmlns:c="{NS_C}" xmlns:r="{NS_R}">'
        f'<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
        '<wp:effectExtent l="0" t="0" r="0" b="0"/>'
        f'<wp:docPr id="{did}" name="Chart {n}"/><wp:cNvGraphicFramePr/>'
        f'<a:graphic><a:graphicData uri="{NS_C}"><c:chart r:id="{rid}"/></a:graphicData></a:graphic>'
        '</wp:inline></w:drawing>')
    paragraph.add_run()._r.append(drawing)
    return True


def read_back(docx_bytes: bytes) -> list[dict]:
    """Every chart part in a .docx, in document order: kind tags, categories, series values, and
    whether its workbook is there. Used by docx_out.check and the tests."""
    import io

    from docx import Document
    d = Document(io.BytesIO(docx_bytes))
    out = []
    for el in d.element.body.iter(f"{{{NS_C}}}chart"):
        part = d.part.related_parts[el.get(f"{{{NS_R}}}id")]
        cs = etree.fromstring(part.blob)
        plots = [p for p in cs.find(f"{{{NS_C}}}chart/{{{NS_C}}}plotArea") if p.tag.endswith("Chart")]
        sers = cs.iter(f"{{{NS_C}}}ser")
        cats, series = None, []
        for s in sers:
            if cats is None:
                cats = [v.text for v in s.iterfind(f"{{{NS_C}}}cat//{{{NS_C}}}pt/{{{NS_C}}}v")]
            series.append([float(v.text) for v in s.iterfind(f"{{{NS_C}}}val//{{{NS_C}}}pt/{{{NS_C}}}v")])
        out.append({"plots": [etree.QName(p).localname for p in plots], "categories": cats or [],
                    "series": series, "workbook": any(r.reltype == RT_PACKAGE for r in part.rels.values())})
    return out
