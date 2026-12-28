"""kb_editable: a KB page whose original is a PPTX comes back as an editable spec with its exact points, cells and
title, renders to a PPTX with a native chart holding those points; picture pages go through from_image.
All data here is fictional."""
import io
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

import pytest

from deck_engine.studio import kb_editable, kb_extract, learn
from deck_engine.studio.from_image import charts_of, table_cells, tables_of

POINTS = [12.5, 14.25, 13.0, 17.75, 21.5, 19.0, 24.125, 26.0, 25.5, 28.75, 31.0, 30.25, 33.5, 35.0, 34.25, 38.5, 41.0]
CATS = [f"W{i + 1}" for i in range(len(POINTS))]          # 17 points: more than the compare run's 15
SECOND = [v - 3 for v in POINTS]
CELLS = [["Region", "Orders", "Share"], ["North", "1,204", "12.5%"], ["South", "987", "9.8%"],
         ["East", "2,310", "23.0%"], ["West", "640", "6.4%"]]
TITLE = "Weekly orders of the fictional shop rose to 41"


def make_pptx(path: Path) -> Path:
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[5])          # title only
    s.shapes.title.text = TITLE
    cd = CategoryChartData()
    cd.categories = CATS
    cd.add_series("Orders", POINTS)
    cd.add_series("Returns", SECOND)
    s.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(0.5), Inches(1.6), Inches(7.5), Inches(5.2), cd)
    t = s.shapes.add_table(len(CELLS), 3, Inches(8.3), Inches(1.6), Inches(4.6), Inches(3)).table
    for i, row in enumerate(CELLS):
        for j, v in enumerate(row):
            t.cell(i, j).text = v
    prs.save(str(path))
    return path


def bundle(tmp: Path) -> tuple[Path, Path, Path]:
    (tmp / "src").mkdir()
    src = make_pptx(tmp / "src" / "fictional-shop.pptx")
    out, work = tmp / "kb", tmp / "kb-work"
    kb_extract.run([src], out, "demo", render=False, work=work)
    page = next(out.glob("demo/*/p001.json"))
    im = Image.new("RGB", (1280, 720), "white")              # a stand-in page picture for the fidelity score
    d = ImageDraw.Draw(im)
    d.rectangle([40, 30, 900, 70], fill=(30, 30, 30))
    d.line([(60, 600), (300, 450), (600, 300), (760, 160)], fill=(40, 90, 200), width=6)
    d.rectangle([930, 160, 1240, 400], outline=(120, 120, 120), width=2)
    im.save(page.with_name("p001.page.jpg"))
    bl = Image.new("RGB", (1280, 720), "white")              # its blank: the title was not lifted (a placeholder whose
    d = ImageDraw.Draw(bl)                                   # place the layout gives), the chart has fake bars
    d.rectangle([40, 30, 900, 70], fill=(30, 30, 30))
    d.rectangle([150, 300, 600, 600], fill=(40, 90, 200))
    d.rectangle([1200, 660, 1260, 710], fill=(220, 30, 30))  # art outside every box: stays
    bl.save(page.with_name("p001.blank.jpg"))
    kb_extract.index(out)
    return out, work, src


CHART_BOX = [0.5 / 13.333, 1.6 / 7.5, 7.5 / 13.333, 5.2 / 7.5]
TABLE_BOX = [8.3 / 13.333, 1.6 / 7.5, 4.6 / 13.333, 3 / 7.5]


@pytest.mark.parametrize("layout", ["canvas", "engine"])
def test_pptx_page_keeps_points_cells_and_title(tmp_path, layout):
    kb, work, _src = bundle(tmp_path)
    res = kb_editable.run(kb, images="off", layout=layout)
    assert res.get("done") == 1, res
    c = kb_editable.db(kb)
    row = c.execute("select source, status, spec, charts, tables, points, fidelity, words, pptx from editable").fetchone()
    source, status, spec, charts, tables, points, fid, words, pptx = row
    assert (source, status, charts, tables) == ("pptx", "done", 1, 1)
    spec = json.loads(spec)
    sl = spec["slides"][0]
    assert sl["title"] == TITLE
    chart, = charts_of(sl)
    assert chart["chart"] == "line" and chart["categories"] == CATS
    assert [s["values"] for s in chart["series"]] == [POINTS, SECOND]     # every point, both series, exact
    assert points == 2 * len(POINTS)
    table, = tables_of(sl)
    assert table_cells(table) == CELLS                                # cells as written: "1,204", "12.5%"
    assert fid is not None and 0 < fid <= 100 and words == 100.0
    # the rendered PPTX has a native chart with the same points and a native table
    from pptx import Presentation
    prs = Presentation(str(kb / pptx))
    shapes = list(prs.slides[0].shapes)
    ch = next(s for s in shapes if getattr(s, "has_chart", False) and s.has_chart).chart
    got = [[v for v in s.values] for p in ch.plots for s in p.series]
    assert got == [POINTS, SECOND] and [str(x) for x in ch.plots[0].categories] == CATS
    tb = next(s for s in shapes if getattr(s, "has_table", False) and s.has_table).table
    assert tb.cell(1, 1).text == "1,204" and tb.cell(3, 2).text == "23.0%"
    # resumable: a second run has nothing to do; get re-renders the stored spec
    assert kb_editable.run(kb, images="off", layout=layout)["todo"] == 0
    other = "engine" if layout == "canvas" else "canvas"
    assert kb_editable.run(kb, images="off", layout=other)["todo"] == 1   # the other layout redoes the page
    ref = c.execute("select ref from editable").fetchone()[0]
    assert kb_editable.get(kb, ref, tmp_path / "again.pptx").stat().st_size > 10000
    s = kb_editable.status_of(c)
    assert s["by_status"] == {"done": 1} and s["charts"] == 1 and s["points"] == 2 * len(POINTS)


def test_canvas_keeps_places_and_a_clean_background(tmp_path):
    kb, _work, _src = bundle(tmp_path)
    kb_editable.run(kb, images="off")
    spec, pptx, pos = kb_editable.db(kb).execute("select spec, pptx, positions from editable").fetchone()
    sl = json.loads(spec)["slides"][0]
    assert sl["layout"] == "canvas" and pos is not None
    chart_box = next(b for b in sl["boxes"] if b.get("chart"))
    table_box = next(b for b in sl["boxes"] if b.get("table"))
    title_box = next(b for b in sl["boxes"] if b.get("role") == "title")
    for got, want in ((chart_box, CHART_BOX), (table_box, TABLE_BOX)):
        assert all(abs(got[k] - v) <= 0.01 for k, v in zip("xywh", want)), (got, want)
    assert title_box["text"] == TITLE and title_box["size"] > 30
    assert chart_box["chart"]["series"][0]["values"] == POINTS and chart_box["chart"]["series"][0]["color"] == "#4F81BD"
    from pptx import Presentation
    prs = Presentation(str(kb / pptx))
    W, H = prs.slide_width, prs.slide_height
    shapes = list(prs.slides[0].shapes)
    ch = next(s for s in shapes if getattr(s, "has_chart", False) and s.has_chart)
    assert all(abs(a - b) <= 0.01 for a, b in zip((ch.left / W, ch.top / H, ch.width / W, ch.height / H), CHART_BOX))
    assert [list(s.values) for s in ch.chart.plots[0].series] == [POINTS, SECOND]        # native, exact points
    tb = next(s for s in shapes if getattr(s, "has_table", False) and s.has_table)
    assert all(abs(a - b) <= 0.01 for a, b in zip((tb.left / W, tb.top / H, tb.width / W), TABLE_BOX[:3]))
    tx = next(s for s in shapes if s.has_text_frame and s.text_frame.text.replace("\n", " ").startswith("Weekly"))
    assert abs((tx.left + tx.width / 2) / W - (title_box["x"] + title_box["w"] / 2)) <= 0.01   # centred title: same centre
    assert abs(tx.top / H - title_box["y"]) <= 0.01
    bg = Image.open(kb / sl["image"]["src"]).convert("RGB")                  # the background has no doubled content
    w, h = bg.size
    px = lambda fx, fy: bg.getpixel((int(fx * w), int(fy * h)))  # noqa: E731
    assert min(px(0.29, 0.62)) > 230                       # the blank's fake chart bars are painted out
    assert min(px(0.30, 0.07)) > 230                       # so are words the blank still held (the title)
    assert px(0.965, 0.95)[0] > 180 and px(0.965, 0.95)[1] < 90   # art outside the boxes stays
    notes = json.loads(kb_editable.db(kb).execute("select notes from editable").fetchone()[0])
    assert "background: the page's text-free art" in notes


def test_canvas_without_art_uses_the_slide_colour(tmp_path):
    kb, _work, _src = bundle(tmp_path)
    for f in kb.glob("demo/*/p001.blank.jpg"):
        f.unlink()
    kb_extract.index(kb)
    kb_editable.run(kb, images="off")
    spec, notes = kb_editable.db(kb).execute("select spec, notes from editable").fetchone()
    sl = json.loads(spec)["slides"][0]
    assert "image" not in sl and "background: the slide colour (no text-free art)" in json.loads(notes)
    assert len(charts_of(sl)) == 1 and len(tables_of(sl)) == 1


def test_original_found_by_inventory_map_or_sha_when_work_folder_is_gone(tmp_path):
    kb, work, src = bundle(tmp_path)
    shutil.rmtree(work)
    mount = tmp_path / "mount"
    src.parent.rename(mount)                                             # the store is mounted somewhere else here
    assert kb_editable.run(kb, images="off")["no_source"] == 1          # blank decks are never used
    st = kb_editable.db(kb).execute("select status, error from editable").fetchone()
    assert st[0] == "no_source" and "--src-root" in st[1]
    assert str(src) in (kb / "inventory.csv").read_text(encoding="utf-8")
    res = kb_editable.run(kb, images="off", maps=[(str(src.parent), str(mount))])
    assert res.get("done") == 1, res                                     # inventory path, remapped
    c = kb_editable.db(kb)
    c.execute("delete from editable")
    c.commit()
    (mount / src.name).rename(mount / "renamed.pptx")
    assert kb_editable.run(kb, images="off", roots=[mount]).get("done") == 1   # matched by sha256 under --src-root


def test_compare_mode_still_cuts_and_exact_mode_does_not(tmp_path):
    deck = learn.read_pptx(make_pptx(tmp_path / "d.pptx"))
    s = deck["slides"][0]
    cut, _ = learn.rebuild_slide(s, "chart")
    exact, _ = learn.rebuild_slide(s, "chart", lim=learn.EXACT)
    ch_cut = next(b for b in cut["blocks"] if b["type"] == "chart")
    ch_exact = next(b for b in exact["blocks"] if b["type"] == "chart")
    assert len(ch_cut["categories"]) == 15 and len(ch_exact["categories"]) == 17
    t_cut = next(b for b in cut["blocks"] if b["type"] == "table")
    assert t_cut["rows"][0]["c1"] == 1204                                 # the compare run reads numbers


STYLED_POINTS = [12.0, 18.5, 27.25, 33.0]


def make_styled_pptx(path: Path) -> Path:
    """A fictional slide with the styles a canvas page keeps: a rounded box, a chart with its own axis and no
    gridlines, a table with fills, borders, a merged header and its own widths, a text box in Georgia."""
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.oxml.ns import qn
    from pptx.util import Inches, Pt
    from lxml import etree
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])            # blank
    tb = s.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(8), Inches(0.9))
    r = tb.text_frame.paragraphs[0].add_run()
    r.text = "Fictional depot volumes by quarter"
    r.font.name, r.font.size, r.font.bold = "Georgia", Pt(28), True
    r.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
    box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(9.0), Inches(0.3), Inches(3.8), Inches(1.2))
    box.fill.solid()
    box.fill.fore_color.rgb = RGBColor(0xFD, 0xE9, 0xD9)
    box.line.color.rgb = RGBColor(0xC0, 0x50, 0x4D)
    box.line.width = Pt(2)
    box.text_frame.text = "Fictional note in a box"
    cd = CategoryChartData()
    cd.categories = ["Q1", "Q2", "Q3", "Q4"]
    cd.add_series("Volume", STYLED_POINTS)
    ch = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.5), Inches(1.8), Inches(6.5), Inches(5.0), cd).chart
    ch.value_axis.has_major_gridlines = False
    ch.value_axis.minimum_scale, ch.value_axis.maximum_scale = 0, 50
    ch.value_axis.tick_labels.number_format = "0.0"
    ch.value_axis.tick_labels.number_format_is_linked = False
    ch.plots[0].has_data_labels = True
    ch.plots[0].gap_width = 80
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    ser = ch.plots[0].series[0]
    ser.format.fill.solid()
    ser.format.fill.fore_color.rgb = RGBColor(0x2E, 0x8B, 0x57)
    t = s.shapes.add_table(4, 3, Inches(7.5), Inches(1.8), Inches(5.3), Inches(2.8)).table
    t.columns[0].width, t.columns[1].width, t.columns[2].width = Inches(2.5), Inches(1.4), Inches(1.4)
    t.cell(0, 0).merge(t.cell(0, 1))
    vals = [["Depot (fictional)", "", "Note"], ["North", "120", "ok"], ["South", "95", "late"], ["East", "143", "ok"]]
    for i, row in enumerate(vals):
        for j, v in enumerate(row):
            c = t.cell(i, j)
            if c.is_spanned:
                continue
            c.text = v
            run = c.text_frame.paragraphs[0].runs[0]
            run.font.size = Pt(14)
            run.font.bold = i == 0
            run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF) if i == 0 else RGBColor(0x22, 0x22, 0x22)
            c.fill.solid()
            c.fill.fore_color.rgb = RGBColor(0x1F, 0x3A, 0x5F) if i == 0 else RGBColor(0xF2, 0xF2, 0xF2)
            tcPr = c._tc.get_or_add_tcPr()
            ln = etree.SubElement(tcPr, qn("a:lnB"))
            ln.set("w", "25400")
            etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:srgbClr")).set("val", "C0504D")
            tcPr.insert(0, ln)                     # borders come before the fill
    prs.save(str(path))
    return path


def styled_bundle(tmp: Path) -> Path:
    (tmp / "src").mkdir()
    src = make_styled_pptx(tmp / "src" / "fictional-depots.pptx")
    out = tmp / "kb"
    kb_extract.run([src], out, "demo", render=False, work=tmp / "kb-work")
    return out


def _near(a, b, tol=0.01):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def test_canvas_keeps_the_originals_styles_natively(tmp_path):
    from pptx import Presentation
    from pptx.enum.chart import XL_LEGEND_POSITION
    from pptx.enum.shapes import MSO_SHAPE
    kb = styled_bundle(tmp_path)
    assert kb_editable.run(kb, images="off").get("done") == 1
    spec, pptx = kb_editable.db(kb).execute("select spec, pptx from editable").fetchone()
    sl = json.loads(spec)["slides"][0]
    assert not __import__("deck_engine").schema.validate(json.loads(spec))
    prs = Presentation(str(kb / pptx))
    W, H = prs.slide_width, prs.slide_height
    shapes = list(prs.slides[0].shapes)
    # the rounded box: a native rounded rectangle with its fill and border, at its place
    rr = [s for s in shapes if s.shape_type == 1 and s.auto_shape_type == MSO_SHAPE.ROUNDED_RECTANGLE]
    rr = [s for s in rr if str(s.fill.fore_color.rgb) == "FDE9D9"]
    assert len(rr) == 1 and str(rr[0].line.color.rgb) == "C0504D"
    assert _near((rr[0].left / W, rr[0].top / H, rr[0].width / W, rr[0].height / H), (9 / 13.333, 0.3 / 7.5, 3.8 / 13.333, 1.2 / 7.5))
    # the chart: native, exact points, its own colour, no gridlines, its axis, labels, legend and gap
    ch = next(s for s in shapes if getattr(s, "has_chart", False) and s.has_chart).chart
    va = ch.value_axis
    assert list(ch.plots[0].series[0].values) == STYLED_POINTS
    assert str(ch.plots[0].series[0].format.fill.fore_color.rgb) == "2E8B57"
    assert va.has_major_gridlines is False and (va.minimum_scale, va.maximum_scale) == (0, 50)
    assert va.tick_labels.number_format == "0.0" and ch.plots[0].has_data_labels and ch.plots[0].gap_width == 80
    assert ch.has_legend and ch.legend.position == XL_LEGEND_POSITION.BOTTOM
    # the table: merged header, its fills, border, bold, size, colours and column widths
    tf = next(s for s in shapes if getattr(s, "has_table", False) and s.has_table)
    t = tf.table
    assert t.cell(0, 0).is_merge_origin and t.cell(0, 0).span_width == 2 and t.cell(0, 0).text == "Depot (fictional)"
    assert str(t.cell(0, 0).fill.fore_color.rgb) == "1F3A5F" and str(t.cell(2, 1).fill.fore_color.rgb) == "F2F2F2"
    head = t.cell(0, 0).text_frame.paragraphs[0].runs[0].font
    body = t.cell(2, 1).text_frame.paragraphs[0].runs[0].font
    assert head.bold and str(head.color.rgb) == "FFFFFF" and not body.bold and str(body.color.rgb) == "222222"
    assert abs(body.size.pt - 14) <= 1.5 and t.cell(2, 1).text == "95"
    lnB = t.cell(2, 1)._tc.tcPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}lnB")
    assert lnB is not None and lnB.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}srgbClr").get("val") == "C0504D"
    widths = [c.width / W for c in t.columns]
    assert _near(widths, (2.5 / 13.333, 1.4 / 13.333, 1.4 / 13.333))
    # the text box keeps its font, size, weight and colour, and may shrink 10% at most
    tx = next(s for s in shapes if s.has_text_frame and s.text_frame.text.startswith("Fictional depot"))
    f = tx.text_frame.paragraphs[0].runs[0].font
    assert f.name == "Georgia" and f.bold and str(f.color.rgb) == "1F3A5F" and 28 * 0.9 - 0.5 <= f.size.pt <= 28.5
    tbox = next(b for b in sl["boxes"] if str(b.get("text", "")).startswith("Fictional depot"))
    assert tbox["fit_min"] == 0.9 and tbox["font"] == "Georgia"


def test_canvas_text_shrinks_ten_percent_at_most_then_overflows():
    from deck_engine import engine

    def overflows(w, fit_min):
        bx = {"x": 0.1, "y": 0.1, "w": w, "h": 0.1, "text": "fictional words here", "size": 40, "wrap": False}
        if fit_min:
            bx["fit_min"] = fit_min
        spec = {"kind": "deck", "meta": {"title": "t", "lang": "en"}, "style": {"pack": "consult"},
                "slides": [{"layout": "canvas", "title": "t", "boxes": [bx]}]}
        rep = engine.render(spec, formats=("html",))["report"]
        return any(i["rule"] == "overflow" for s in rep["slides"] for i in s["issues"])
    assert not overflows(0.18, 0.9)        # needs about 7% less: shrinks and fits
    assert overflows(0.16, 0.9)            # needs about 18% less: flagged
    assert not overflows(0.16, None)       # other canvas boxes still shrink to 76%


def test_canvas_style_fields_are_validated():
    from deck_engine import schema
    base = {"kind": "deck", "slides": [{"layout": "canvas", "title": "t", "boxes": []}]}
    bad = [{"x": 0, "y": 0, "w": 0.2, "h": 0.2, "shape": {"kind": "star", "fill": "red"}},
           {"x": 0, "y": 0, "w": 0.2, "h": 0.2, "table": {"rows": [{"cells": [{"t": "a", "fill": "blue", "span": [0, 1]}]}]}},
           {"x": 0, "y": 0, "w": 0.2, "h": 0.2, "chart": {"chart": "column", "categories": ["a", "b"], "values": [1, 2],
                                                         "look": {"grid_color": "grey", "legend": "middle", "y_min": 5, "y_max": 1}}},
           {"x": 0, "y": 0, "w": 0.2, "h": 0.2, "text": "a", "color": "black", "fit_min": 0.2}]
    errs = schema.validate({**base, "slides": [{**base["slides"][0], "boxes": bad}]})
    for want in ("shape.kind", "shape.fill", "cells[0].fill", "cells[0].span", "look.grid_color", "look.legend",
                 "y_min must be below", "boxes[3].color", "fit_min"):
        assert any(want in e for e in errs), (want, errs)


# ------------------------------------------------------------------ a fictional product sheet: the misses found on real pages


def _png(w, h, draw):
    im = Image.new("RGB", (w, h), "white")
    draw(ImageDraw.Draw(im), w, h)
    b = io.BytesIO()
    im.save(b, "PNG")
    b.seek(0)
    return b


def photo(d, w, h):
    for y in range(h):
        d.line([(0, y), (w, y)], fill=(40 + y * 100 // h, 90, 160))
    d.ellipse([w * 0.25, h * 0.2, w * 0.75, h * 0.85], fill=(230, 180, 60))


def icon(colour):
    return lambda d, w, h: d.ellipse([4, 4, w - 4, h - 4], fill=colour)


def logo(d, w, h):
    d.rounded_rectangle([0, 0, h, h - 1], 12, fill=(0, 120, 90))
    d.rectangle([h + 10, h * 0.35, w - 4, h * 0.65], fill=(0, 120, 90))


def make_product_sheet(path: Path) -> Path:
    from lxml import etree
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.oxml.ns import qn
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    layout = prs.slide_layouts[1]                          # title and content
    s = prs.slides.add_slide(layout)
    # the layout's own logo and footer tagline (not placeholders)
    lg = s.shapes.add_picture(_png(360, 100, logo), Inches(11.2), Inches(6.85), Inches(1.8), Inches(0.5))
    rid = lg._element.blipFill.find(qn("a:blip")).get(qn("r:embed"))
    new = layout.part.relate_to(s.part.related_part(rid), RT.IMAGE)
    lg._element.blipFill.find(qn("a:blip")).set(qn("r:embed"), new)
    ft = s.shapes.add_textbox(Inches(0.4), Inches(6.95), Inches(6), Inches(0.4))
    ft.text_frame.text = "Fictional Gadgets: made for testing only"
    for el in (lg._element, ft._element):
        layout.shapes._spTree.append(el)                   # moved from the slide onto the layout
    # the product photo, top left, under the start of the title
    s.shapes.add_picture(_png(600, 450, photo), Inches(0.3), Inches(0.3), Inches(4.4), Inches(3.3))
    s.shapes.title.text = "Fictional gadget X1 sheet"
    s.shapes.title.left, s.shapes.title.top = Inches(4.0), Inches(0.4)
    s.shapes.title.width, s.shapes.title.height = Inches(8.8), Inches(1.0)
    body = s.placeholders[1]                               # bullets inherited from the master's body style
    body.left, body.top, body.width, body.height = Inches(5.0), Inches(1.6), Inches(7.8), Inches(2.4)
    tf = body.text_frame
    tf.text = "Light frame"
    p = tf.add_paragraph()
    p.text = "Second level detail"
    p.level = 1
    p = tf.add_paragraph()
    p.text = "Long battery\vruns all day"                  # a soft line break (vertical tab)
    nb = s.shapes.add_textbox(Inches(5.0), Inches(4.1), Inches(4.0), Inches(1.0))
    for k, t in enumerate(("Unpack", "Charge")):
        q = nb.text_frame.paragraphs[0] if k == 0 else nb.text_frame.add_paragraph()
        q.text = t
        pPr = q._p.get_or_add_pPr()
        pPr.set("marL", "342900")
        pPr.set("indent", "-342900")
        etree.SubElement(pPr, qn("a:buAutoNum")).set("type", "arabicPeriod")
    # pills: rounded boxes filled with a scheme colour (bg2, darker by lumMod), each with a small icon
    for k, (label, col) in enumerate((("Waterproof", (200, 60, 60)), ("Wireless", (60, 120, 200)), ("Recycled", (60, 160, 90)))):
        x = Inches(0.4 + k * 1.55)
        pill = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, Inches(4.0), Inches(1.45), Inches(0.75))
        spPr = pill._element.spPr
        sf = etree.SubElement(spPr, qn("a:solidFill"))
        sc = etree.SubElement(sf, qn("a:schemeClr"))
        sc.set("val", "bg2")
        etree.SubElement(sc, qn("a:lumMod")).set("val", "90000")
        pill.text_frame.text = label
        pill.text_frame.paragraphs[0].alignment = 2         # centred, as PowerPoint writes it
        r = pill.text_frame.paragraphs[0].runs[0]
        r.font.size = Pt(11)
        rPr = r._r.get_or_add_rPr()
        f2 = etree.SubElement(rPr, qn("a:solidFill"))
        etree.SubElement(f2, qn("a:schemeClr")).set("val", "tx1")
        s.shapes.add_picture(_png(64, 64, icon(col)), x + Inches(0.08), Inches(4.17), Inches(0.42), Inches(0.42))
    t = s.shapes.add_table(3, 2, Inches(0.4), Inches(5.0), Inches(4.2), Inches(1.6)).table
    for i, row in enumerate((("Spec", "Value"), ("Weight", "120 g"), ("Ports", "USB-C\vaudio"))):
        for j, v in enumerate(row):
            t.cell(i, j).text = v
    prs.save(str(path))
    return path


A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def sheet_bundle(tmp: Path, art: bool = False) -> Path:
    (tmp / "src").mkdir()
    src = make_product_sheet(tmp / "src" / "fictional-sheet.pptx")
    out = tmp / "kb"
    kb_extract.run([src], out, "demo", render=False, work=tmp / "kb-work")
    if art:                                   # a plain page picture and blank, so the background path runs
        page = next(out.glob("demo/*/p001.json"))
        Image.new("RGB", (1280, 720), "white").save(page.with_name("p001.page.jpg"))
        Image.new("RGB", (1280, 720), "white").save(page.with_name("p001.blank.jpg"))
        kb_extract.index(out)
    return out


def _pics(shapes, W, H):
    return [(round(s.left / W, 3), round(s.top / H, 3), round(s.width / W, 3), round(s.height / H, 3)) for s in shapes if s.shape_type == 13]


def test_product_sheet_keeps_every_picture_colour_bullet_and_break(tmp_path):
    from pptx import Presentation
    kb = sheet_bundle(tmp_path)
    assert kb_editable.run(kb, images="off").get("done") == 1
    pptx = kb_editable.db(kb).execute("select pptx from editable").fetchone()[0]
    prs = Presentation(str(kb / pptx))
    W, H = prs.slide_width, prs.slide_height
    shapes = list(prs.slides[0].shapes)
    pics = _pics(shapes, W, H)
    want = [(0.3 / 13.333, 0.3 / 7.5, 4.4 / 13.333, 3.3 / 7.5), (11.2 / 13.333, 6.85 / 7.5, 1.8 / 13.333, 0.5 / 7.5)] + \
        [((0.4 + k * 1.55 + 0.08) / 13.333, 4.17 / 7.5, 0.42 / 13.333, 0.42 / 7.5) for k in range(3)]
    for w in want:                                          # the photo, the layout's logo and three 1% icons, in place
        assert any(_near(p, w) for p in pics), (w, pics)
    texts = [s.text_frame.text for s in shapes if s.has_text_frame]
    assert any("made for testing only" in t for t in texts)   # the layout's footer line
    pills = [s for s in shapes if s.shape_type == 1 and str(s.fill.fore_color.rgb) == "DDD9C3"]
    assert len(pills) == 3                                     # bg2 (EEECE1) with lumMod 90%: light grey, not navy
    label = next(s for s in shapes if s.has_text_frame and s.text_frame.text == "Waterproof")
    assert str(label.text_frame.paragraphs[0].runs[0].font.color.rgb) == "000000"
    body = next(s for s in shapes if s.has_text_frame and s.text_frame.text.startswith("Light frame"))
    ps = body.text_frame.paragraphs
    bu = [p._p.find(f"{A}pPr/{A}buChar") for p in ps]
    assert bu[0].get("char") == "\u2022" and bu[1].get("char") == "\u2013" and ps[1]._p.find(f"{A}pPr").get("lvl") == "1"
    assert len(ps) == 3 and ps[2]._p.find(f"{A}br") is not None   # "Long battery" + soft break + "runs all day"
    num = next(s for s in shapes if s.has_text_frame and s.text_frame.text.startswith("Unpack"))
    assert all(p._p.find(f"{A}pPr/{A}buAutoNum").get("type") == "arabicPeriod" for p in num.text_frame.paragraphs)
    tbl = next(s for s in shapes if getattr(s, "has_table", False) and s.has_table).table
    assert tbl.cell(2, 1)._tc.find(f".//{A}br") is not None
    from lxml import etree
    assert "\x0b" not in etree.tostring(prs.slides[0]._element, encoding="unicode")


def test_product_sheet_with_art_keeps_small_pictures_as_boxes(tmp_path):
    kb = sheet_bundle(tmp_path, art=True)
    kb_editable.run(kb, images="off")
    sl = json.loads(kb_editable.db(kb).execute("select spec from editable").fetchone()[0])["slides"][0]
    imgs = [b for b in sl["boxes"] if b.get("image")]
    assert len(imgs) == 5 and sl.get("image")                # photo, logo, 3 icons on top of the clean art
    small = [b for b in imgs if b["w"] * b["h"] < 0.005]     # the icons: under 1% of the page each
    assert len(small) == 3


def test_hidden_master_shapes_stay_hidden(tmp_path):
    from pptx import Presentation
    src = make_product_sheet(tmp_path / "s.pptx")
    prs = Presentation(str(src))
    prs.slides[0]._element.set("showMasterSp", "0")
    prs.save(str(src))
    assert learn.read_pptx(src)["slides"][0]["inherited"] == []


def test_colour_transforms_and_colour_map():
    from lxml import etree
    ctx = {"slide_theme": {"lt2": "#EEECE1", "dk2": "#1F497D", "accent1": "#4F81BD"}, "clrmap": {"bg2": "lt2", "tx2": "dk2"}}
    el = lambda x: etree.fromstring(f'<a:root xmlns:a="{A[1:-1]}">{x}</a:root>')[0]  # noqa: E731
    assert learn.resolve(el('<a:schemeClr val="bg2"><a:lumMod val="90000"/></a:schemeClr>'), ctx) == "#DDD9C3"
    assert learn.resolve(el('<a:schemeClr val="bg2"/>'), {**ctx, "clrmap": {"bg2": "dk2"}}) == "#1F497D"   # a dark theme's map
    assert learn.resolve(el('<a:srgbClr val="000000"><a:tint val="25000"/></a:srgbClr>'), ctx) == "#E1E1E1"   # in linear light
    assert learn.resolve(el('<a:srgbClr val="FFFFFF"><a:shade val="50000"/></a:srgbClr>'), ctx) == "#BCBCBC"
    assert learn.resolve(el('<a:srgbClr val="4F81BD"><a:tint val="40000"/></a:srgbClr>'), ctx) == "#D0D8E8"   # as LibreOffice draws it
    assert learn.resolve(el('<a:srgbClr val="000000"><a:alpha val="50000"/></a:srgbClr>'), ctx) == "#808080"
    assert learn.resolve(el('<a:schemeClr val="accent1"><a:lumMod val="20000"/><a:lumOff val="80000"/></a:schemeClr>'), ctx) == "#DCE6F2"


def test_low_contrast_text_falls_back_to_the_page_colours(tmp_path):
    from deck_engine.studio import kb_canvas
    page, blank = tmp_path / "p.jpg", tmp_path / "b.jpg"
    for f, words in ((page, True), (blank, False)):
        im = Image.new("RGB", (1280, 720), "white")
        d = ImageDraw.Draw(im)
        d.rectangle([100, 100, 500, 200], fill=(220, 220, 220))          # the pill as the page shows it: light grey
        if words:
            d.rectangle([180, 135, 420, 165], fill=(20, 20, 20))         # its words: near black
        im.save(f, quality=95)
    sl = {"title": "", "elements": [{"kind": "text", "box": [150, 150, 600, 150], "geom": "roundRect", "fill": "#1F2A44",
                                     "paras": [{"text": "Fictional pill", "color": "#000000", "px": 30, "bold": False}],
                                     "text": "Fictional pill"}]}
    spec, notes = kb_canvas.slide(sl, page, blank, tmp_path / "out", tmp_path)
    shape = next(b for b in spec["boxes"] if b.get("shape"))
    text = next(b for b in spec["boxes"] if b.get("text"))
    assert any(n.startswith("low contrast") for n in notes)
    assert kb_canvas.contrast(text["color"], shape["shape"]["fill"]) >= 3
    assert shape["shape"]["fill"] in ("#DCDCDC", "#DDDDDD", "#DBDBDB")


# ------------------------------------------------------------------ a 4:3 fictional deck: symbol bullets, a cropped picture,
# a table style from the deck's own style part, sizes from the real slide width
STYLE_ID = "{11111111-2222-3333-4444-555555555555}"


def make_four_three(path: Path) -> Path:
    from lxml import etree
    from pptx import Presentation
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.oxml.ns import qn
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(10), Inches(7.5)          # 4:3
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(0.5), Inches(0.4), Inches(9), Inches(0.8))
    r = tb.text_frame.paragraphs[0].add_run()
    r.text, r.font.size = "Fictional four by three page", Pt(28)
    bl = s.shapes.add_textbox(Inches(0.5), Inches(1.4), Inches(4.5), Inches(1.6))
    for k, t in enumerate(("Symbol bullet one", "Symbol bullet two")):
        q = bl.text_frame.paragraphs[0] if k == 0 else bl.text_frame.add_paragraph()
        q.text = t
        q.runs[0].font.size = Pt(18)
        pPr = q._p.get_or_add_pPr()
        c = etree.SubElement(pPr, qn("a:buClr"))
        etree.SubElement(c, qn("a:srgbClr")).set("val", "C00000")
        etree.SubElement(pPr, qn("a:buSzPct")).set("val", "120000")
        etree.SubElement(pPr, qn("a:buFont")).set("typeface", "Wingdings")
        etree.SubElement(pPr, qn("a:buChar")).set("char", "l")
    stripes = _png(300, 100, lambda d, w, h: [d.rectangle([0, 0, 99, h], fill=(220, 0, 0)),
                                             d.rectangle([100, 0, 199, h], fill=(0, 170, 0)),
                                             d.rectangle([200, 0, w, h], fill=(0, 0, 220))])
    pic = s.shapes.add_picture(stripes, Inches(5.5), Inches(1.4), Inches(2.0), Inches(2.0))
    pic.crop_left, pic.crop_right = 1 / 3, 1 / 3                       # PowerPoint shows only the green middle
    t = s.shapes.add_table(3, 2, Inches(0.5), Inches(3.6), Inches(5), Inches(1.5)).table
    for i, row in enumerate((("Item", "Count"), ("Alpha", "3"), ("Beta", "5"))):
        for j, v in enumerate(row):
            t.cell(i, j).text = v
    t._tbl.tblPr.find(qn("a:tableStyleId")).text = STYLE_ID
    part = prs.part.part_related_by(RT.TABLE_STYLES)
    part._blob = (
        '<a:tblStyleLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" def="' + STYLE_ID + '">'
        '<a:tblStyle styleId="' + STYLE_ID + '" styleName="Fictional light rows"><a:wholeTbl><a:tcTxStyle><a:schemeClr val="tx1"/>'
        '</a:tcTxStyle><a:tcStyle><a:tcBdr><a:insideH><a:ln w="12700"><a:solidFill><a:srgbClr val="7F7F7F"/></a:solidFill>'
        '</a:ln></a:insideH></a:tcBdr><a:fill><a:noFill/></a:fill></a:tcStyle></a:wholeTbl><a:band1H><a:tcStyle><a:fill>'
        '<a:solidFill><a:srgbClr val="F2F2F2"/></a:solidFill></a:fill></a:tcStyle></a:band1H></a:tblStyle></a:tblStyleLst>').encode()
    prs.save(str(path))
    return path


def test_four_by_three_deck_keeps_scale_symbol_bullets_crop_and_table_style(tmp_path):
    from pptx import Presentation
    (tmp_path / "src").mkdir()
    src = make_four_three(tmp_path / "src" / "fictional-43.pptx")
    kb = tmp_path / "kb"
    kb_extract.run([src], kb, "demo", render=False, work=tmp_path / "kb-work")
    assert kb_editable.run(kb, images="off").get("done") == 1
    spec, pptx = kb_editable.db(kb).execute("select spec, pptx from editable").fetchone()
    sl = json.loads(spec)["slides"][0]
    title = next(b for b in sl["boxes"] if str(b.get("text", "")).startswith("Fictional four"))
    assert abs(title["size"] - 28 * 1920 / 720) < 0.5      # 28 pt on a 10 in slide drawn 1920 px wide
    assert _near((title["x"], title["y"], title["w"]), (0.5 / 10, 0.4 / 7.5, 9 / 10))   # fractions of the 4:3 page itself
    assert json.loads(spec)["meta"]["slide_size"] == {"w": 9144000, "h": 6858000}
    prs = Presentation(str(kb / pptx))
    W, H = prs.slide_width, prs.slide_height
    assert (W, H) == (9144000, 6858000)                        # the editable copy keeps the deck's own size
    tx = next(s for s in prs.slides[0].shapes if s.has_text_frame and s.text_frame.text.startswith("Fictional four"))
    assert abs(tx.text_frame.paragraphs[0].runs[0].font.size.pt - 28) <= 1  # and its type sizes
    shapes = list(prs.slides[0].shapes)
    body = next(s for s in shapes if s.has_text_frame and s.text_frame.text.startswith("Symbol bullet one"))
    pPr = body.text_frame.paragraphs[0]._p.find(f"{A}pPr")
    assert pPr.find(f"{A}buChar").get("char") == "\u25cf"                 # Wingdings l is a black circle, not the letter l
    assert pPr.find(f"{A}buClr/{A}srgbClr").get("val") == "C00000" and pPr.find(f"{A}buSzPct").get("val") == "120000"
    pic = next(s for s in shapes if s.shape_type == 13)
    assert _near((pic.left / W, pic.top / H, pic.width / W, pic.height / H), (5.5 / 10, 1.4 / 7.5, 2 / 10, 2 / 7.5))
    im = Image.open(io.BytesIO(pic.image.blob)).convert("RGB")
    assert pic.crop_left == 0 and pic.crop_right == 0
    r_, g_, b_ = im.getpixel((im.width // 2, im.height // 2))
    assert g_ > 150 and r_ < 60 and b_ < 60 and im.getpixel((2, 2))[1] > 150   # only the green middle, edge to edge
    t = next(s for s in shapes if getattr(s, "has_table", False) and s.has_table).table
    assert str(t.cell(1, 0).fill.fore_color.rgb) == "F2F2F2"             # banded row from the deck's own style part
    assert not t.cell(0, 0).text_frame.paragraphs[0].runs[0].font.bold     # the style makes no header bold
    lnB = t.cell(0, 0)._tc.tcPr.find(f"{A}lnB")
    assert lnB.find(f".//{A}srgbClr").get("val") == "7F7F7F" and int(lnB.get("w")) > 0   # its row lines


def test_four_by_three_renders_four_by_three_without_bars(tmp_path):
    from deck_engine import engine
    (tmp_path / "src").mkdir()
    src = make_four_three(tmp_path / "src" / "fictional-43.pptx")
    kb = tmp_path / "kb"
    kb_extract.run([src], kb, "demo", render=False, work=tmp_path / "kb-work")
    kb_editable.run(kb, images="off")
    spec = json.loads(kb_editable.db(kb).execute("select spec from editable").fetchone()[0])
    png = engine.render(spec, formats=("png",), base_dir=kb)["files"]["slides/01.png"]
    im = Image.open(io.BytesIO(png)).convert("RGB")
    assert im.size == (1920, 1440)                             # 4:3, not a 16:9 page with bars
    pic = next(b for b in spec["slides"][0]["boxes"] if b.get("image"))
    x, y = int((pic["x"] + pic["w"] / 2) * 1920), int((pic["y"] + pic["h"] / 2) * 1440)
    assert im.getpixel((x, y))[1] > 150                        # the green crop sits where the box says on the 4:3 page


def test_boxes_wholly_outside_the_page_are_left_out(tmp_path):
    from deck_engine.studio import kb_canvas
    sl = {"title": "", "elements": [
        {"kind": "text", "box": [100, 100, 400, 80], "paras": [{"text": "inside", "px": 30}], "text": "inside"},
        {"kind": "shape", "box": [-300, 200, 120, 400], "fill": "#DDE7F5", "geom": "rect"},      # a pale piece left of the page
        {"kind": "text", "box": [2000, 500, 200, 60], "paras": [{"text": "outside", "px": 30}], "text": "outside"}]}
    spec, notes = kb_canvas.slide(sl, None, None, tmp_path / "o", tmp_path)
    assert [b.get("text") for b in spec["boxes"]] == ["inside"] and any("outside the page" in n for n in notes)


def test_slide_size_is_validated_and_only_for_canvas():
    from deck_engine import schema
    canvas = {"layout": "canvas", "title": "t", "boxes": [{"x": 0, "y": 0, "w": 0.5, "h": 0.2, "text": "a"}]}
    ok = {"kind": "deck", "meta": {"slide_size": {"w": 9144000, "h": 6858000}}, "slides": [canvas]}
    assert not schema.validate(ok)
    assert any("slide_size" in e for e in schema.validate({**ok, "meta": {"slide_size": {"w": 10, "h": 6858000}}}))
    assert any("only for decks" in e for e in schema.validate({**ok, "slides": [canvas, {"layout": "auto", "title": "x", "blocks": []}]}))


def test_unknown_table_style_row_lines_are_read_off_the_blank(tmp_path):
    from deck_engine.studio import kb_canvas
    blank = tmp_path / "b.png"
    im = Image.new("RGB", (1280, 720), "white")
    d = ImageDraw.Draw(im)
    for y in (300, 360):                                            # a grey divider under rows 1 and 2
        d.rectangle([100, y - 1, 600, y], fill=(150, 150, 150))
    im.save(blank)
    grid = {"cols": [250, 250], "heights": [60, 60, 60], "style_known": False, "pt_px": 2.0,
            "cells": [[{"t": "a"}, {"t": "b"}], [{"t": "c"}, {"t": "d"}], [{"t": "e"}, {"t": "f"}]]}
    pics = kb_canvas.Pictures(blank, blank)
    f = [100 / 1280, 240 / 720, 500 / 1280, 180 / 720]
    t = kb_canvas._table(grid, f, pics, None)
    b = t["rows"][0]["cells"][0]["borders"]["b"]
    assert b[1] in ("#969696", "#979797", "#959595") and b[0] > 0 and t["rows"][1]["cells"][0]["borders"]["t"] == b


# ------------------------------------------------------------------ dense pages and paragraph spacing
def make_dense_and_spaced(path: Path, n_boxes: int = 150) -> Path:
    """Slide 1: a fictional dense sheet of n_boxes small text boxes. Slide 2: a list with spcBef 6 pt, spcAft 3 pt
    and lnSpc 120%."""
    from lxml import etree
    from pptx import Presentation
    from pptx.oxml.ns import qn
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    cols = 15
    for k in range(n_boxes):
        tb = s.shapes.add_textbox(Inches(0.2 + (k % cols) * 0.86), Inches(0.3 + (k // cols) * 0.7), Inches(0.8), Inches(0.3))
        tb.text_frame.text = f"Part {k + 1}"
        tb.text_frame.paragraphs[0].runs[0].font.size = Pt(9)
    s2 = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s2.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(3))
    for k, t in enumerate(("Fictional first point", "Fictional second point", "Fictional third point")):
        q = tb.text_frame.paragraphs[0] if k == 0 else tb.text_frame.add_paragraph()
        q.text = t
        q.runs[0].font.size = Pt(20)
        pPr = q._p.get_or_add_pPr()
        for tag, kind, val in (("a:lnSpc", "a:spcPct", "120000"), ("a:spcBef", "a:spcPts", "600"), ("a:spcAft", "a:spcPts", "300")):
            etree.SubElement(etree.SubElement(pPr, qn(tag)), qn(kind)).set("val", val)
    prs.save(str(path))
    return path


def test_dense_page_and_paragraph_spacing_are_kept(tmp_path):
    from pptx import Presentation
    from deck_engine import engine, schema
    (tmp_path / "src").mkdir()
    src = make_dense_and_spaced(tmp_path / "src" / "fictional-dense.pptx")
    kb = tmp_path / "kb"
    kb_extract.run([src], kb, "demo", render=False, work=tmp_path / "kb-work")
    res = kb_editable.run(kb, images="off")
    assert res.get("done") == 2 and not res.get("error"), res
    c = kb_editable.db(kb)
    dense = json.loads(c.execute("select spec from editable where n=1").fetchone()[0])
    assert len(dense["slides"][0]["boxes"]) == 150 and not schema.validate(dense)        # every box, none dropped
    texts = {b["text"] for b in dense["slides"][0]["boxes"]}
    assert {f"Part {k}" for k in (1, 75, 150)} <= texts
    model = {"kind": "deck", "slides": [{**dense["slides"][0], "original": False}]}
    assert any("the limit is 120" in e for e in schema.validate(model))                  # a model's page stays capped
    spec, pptx = c.execute("select spec, pptx from editable where n=2").fetchone()
    ps = json.loads(spec)["slides"][0]["boxes"][0]["paras"]
    assert [(p["space_before"], p["space_after"], p["line"]) for p in ps] == [(12.0, 6.0, 1.2)] * 3   # 6 pt, 3 pt at 2 px a point
    html = engine.render(json.loads(spec), formats=("html",), base_dir=kb)["files"]["deck.html"].decode()
    assert "margin-top:calc(12.00px*var(--fit,1))" in html and "line-height:1.440" in html
    prs = Presentation(str(kb / pptx))
    body = next(s for s in prs.slides[0].shapes if s.has_text_frame and s.text_frame.text.startswith("Fictional first"))
    for p in body.text_frame.paragraphs:
        assert abs(p.space_before.pt - 6) < 0.1 and abs(p.space_after.pt - 3) < 0.1 and p.line_spacing == 1.2


def test_inherited_spacing_comes_from_the_master(tmp_path):
    deck = learn.read_pptx(make_product_sheet(tmp_path / "s.pptx"), page=True)
    body = next(e for e in deck["slides"][0]["elements"] if e.get("text", "").startswith("Light frame"))
    assert body["paras"][0]["spacing"].get("before_pct") == 0.2                     # the master's body style: 20% before


FAKE = r'''#!/usr/bin/env python3
import json, os, sys
p = sys.argv[sys.argv.index("-p") + 1]
log = os.environ["FAKE_LOG"]
n = len(open(log).read().split("\n=====\n")) if os.path.exists(log) else 1
open(log, "a").write(p + "\n=====\n")
spec = {"kind": "deck", "meta": {"title": "Fictional", "lang": "en"}, "style": {"pack": "consult"},
  "slides": [{"layout": "canvas", "title": "Sales by quarter, fictional", "boxes": [
    {"x": 0.04, "y": 0.04, "w": 0.8, "h": 0.08, "text": "Sales by quarter, fictional", "size": 44, "bold": True, "role": "title"},
    {"x": 0.04, "y": 0.18, "w": 0.55, "h": 0.7, "chart": {"chart": "column", "categories": ["Q1", "Q2", "Q3"],
       "values": [3.1, 4.4, 5.2], "estimated": True}},
    {"x": 0.62, "y": 0.18, "w": 0.34, "h": 0.4, "block": {"type": "table",
       "columns": [{"key": "a", "label": "Item"}, {"key": "b", "label": "Value"}],
       "rows": [{"a": "Alpha", "b": "12"}, {"a": "Beta", "b": "7"}]}},
    {"x": 0.62, "y": 0.62, "w": 0.2, "h": 0.25, "image": {"src": "crop:0.6,0.6,0.85,0.9", "licence": "own"}}]}]}
if os.environ.get("FAKE_MOVE") == "1" and n == 1:
    spec["slides"][0]["boxes"][1].update(x=0.45, w=0.5)
if os.environ.get("FAKE_BAD_FIRST") == "1" and n == 1:
    spec["slides"][0]["boxes"][1]["chart"]["chart"] = "pie3d"
print(json.dumps({"is_error": False, "result": json.dumps(spec)}))
'''


def fake_cli(tmp: Path, monkeypatch) -> Path:
    b = tmp / "bin"
    b.mkdir()
    f = b / "claude"
    f.write_text(FAKE)
    f.chmod(f.stat().st_mode | stat.S_IEXEC)
    if os.name == "nt":          # PATHEXT does not run a no-extension file; avoid cmd.exe's 8191-char cap
        (b / "claude.cmd").write_text(f'@echo off\r\n"{sys.executable}" "{f}" %*\r\n', encoding="ascii")

        def fake_claude(prompt, model, timeout=900):
            env = {**os.environ, "FAKE_LOG": str(tmp / "prompts.log")}
            r = subprocess.run([sys.executable, str(f), "-p", prompt, "--model", model],
                               capture_output=True, text=True, env=env, timeout=timeout)
            out = json.loads(r.stdout or "{}")
            if out.get("is_error") or "result" not in out:
                raise RuntimeError((out.get("result") or r.stderr or "no result")[:300])
            return out["result"]
        monkeypatch.setattr("deck_engine.studio.kb_cards.claude", fake_claude)
    monkeypatch.setenv("PATH", f"{b}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_LOG", str(tmp / "prompts.log"))
    return tmp / "prompts.log"


def slide_picture(path: Path) -> Path:
    im = Image.new("RGB", (1280, 720), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([50, 30, 1000, 80], fill=(20, 20, 20))
    for i, h in enumerate((200, 280, 330)):
        d.rectangle([100 + i * 200, 620 - h, 220 + i * 200, 620], fill=(40, 90, 200))
    d.ellipse([800, 450, 1050, 640], fill=(200, 120, 40))
    im.save(path)
    return path


def test_from_image_validates_repairs_renders_and_marks_estimates(tmp_path, monkeypatch):
    from deck_engine.studio import from_image
    log = fake_cli(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_BAD_FIRST", "1")
    img = slide_picture(tmp_path / "slide.png")
    rep = from_image.convert(img, tmp_path / "out" / "slide", rounds=2, ask=from_image.runner("claude"))
    r1, r2 = rep["rounds"]
    assert r1.get("schema_errors") and "score" not in r1                  # round 1 refused by the schema
    assert "score" in r2 and rep["best_round"] == 2
    prompts = log.read_text().split("\n=====\n")
    assert "schema:" in prompts[1] and "pie3d" in prompts[1]             # the errors went back to the model
    assert str(img) in prompts[0] and "skill-pack.md" in prompts[0]       # it reads the picture and the /skills pack
    for ext in (".pptx", ".json", ".png", ".report.json"):
        assert (tmp_path / "out" / f"slide{ext}").is_file()
    spec = json.loads((tmp_path / "out" / "slide.json").read_text())
    box = spec["slides"][0]["boxes"][1]["chart"]
    assert box["note"] == from_image.ESTIMATED and "estimated" not in box
    assert "estimated from the picture" in spec["slides"][0]["notes"]
    assert spec["slides"][0]["boxes"][3]["image"]["src"] == "slide.parts/crop-1.png"
    saved = json.loads((tmp_path / "out" / "slide.report.json").read_text())
    assert saved["charts"] == [{"kind": "column", "title": "", "estimated": True, "categories": ["Q1", "Q2", "Q3"],
                                "series": [{"name": "", "values": [3.1, 4.4, 5.2]}]}]
    assert saved["estimated"]["charts"] == from_image.ESTIMATED and saved["tables"] == 1 and saved["pictures"] == 1
    from pptx import Presentation
    prs = Presentation(str(tmp_path / "out" / "slide.pptx"))
    ch = next(s for s in prs.slides[0].shapes if getattr(s, "has_chart", False) and s.has_chart).chart
    assert list(ch.plots[0].series[0].values) == [3.1, 4.4, 5.2]
    assert "estimated" in prs.slides[0].notes_slide.notes_text_frame.text


def test_from_image_sends_box_positions_back(tmp_path, monkeypatch):
    from deck_engine.studio import from_image
    log = fake_cli(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_MOVE", "1")
    img = slide_picture(tmp_path / "slide.png")
    rep = from_image.convert(img, tmp_path / "o" / "s", rounds=2, ask=from_image.runner("claude"))
    r1, r2 = rep["rounds"]
    assert any(m.startswith("boxes[1] chart") for m in r1["moves"])     # the chart box sits right of the bars
    assert r2["positions"] > r1["positions"] and rep["best_round"] == 2
    prompts = log.read_text().split("\n=====\n")
    assert "position: boxes[1] chart" in prompts[1] and "canvas" in prompts[0]


def test_from_image_fails_cleanly_when_no_round_validates(tmp_path):
    from deck_engine.studio import from_image
    img = slide_picture(tmp_path / "s.png")
    try:
        from_image.convert(img, tmp_path / "o", rounds=2, ask=lambda text, im: '{"kind": "deck", "slides": [{"layout": "nope"}]}')
    except from_image.FromImageError:
        pass
    else:
        raise AssertionError("expected FromImageError")
    rep = json.loads((tmp_path / "o.report.json").read_text())
    assert rep["status"] == "failed" and len(rep["rounds"]) == 2


def test_picture_page_goes_through_from_image(tmp_path, monkeypatch):
    fake_cli(tmp_path, monkeypatch)
    kb = tmp_path / "kb"
    (kb / "demo" / "fpdf").mkdir(parents=True)
    slide_picture(kb / "demo" / "fpdf" / "p001.page.jpg")
    k = sqlite3.connect(kb / "kb.sqlite")
    k.execute("create table items(item text primary key, kb_set text, sha256 text, type text, pages int, source text)")
    k.execute("create table pages(ref text primary key, kb_set text, item text, n int, kind text, page_jpg text, blank_jpg text)")
    k.execute("insert into items values('fpdf','demo','abc','pdf',1,'x.pdf')")
    k.execute("insert into pages values('local/demo/fpdf/p001','demo','fpdf',1,'pdf','demo/fpdf/p001.page.jpg',null)")
    k.commit()
    assert kb_editable.run(kb, images="off")["no_model"] == 1            # no model: recorded, not failed
    res = kb_editable.run(kb, images="claude", rounds=1)
    assert res.get("done") == 1, res
    row = kb_editable.db(kb).execute("select source, status, estimated, charts, tables, pictures, pptx from editable").fetchone()
    assert row[:6] == ("image", "done", 1, 1, 1, 1) and (kb / row[6]).is_file()


def test_good_picture_pages_are_rebuilt_best_first_and_logs_are_left_alone(tmp_path, monkeypatch):
    fake_cli(tmp_path, monkeypatch)
    kb = tmp_path / "kb"
    (kb / "demo" / "fpdf").mkdir(parents=True)
    k = sqlite3.connect(kb / "kb.sqlite")
    k.execute("create table items(item text primary key, kb_set text, sha256 text, type text, pages int, source text)")
    k.execute("create table pages(ref text primary key, kb_set text, item text, n int, kind text, page_jpg text, blank_jpg text)")
    k.execute("insert into items values('fpdf','demo','abc','pdf',4,'x.pdf')")
    q = sqlite3.connect(kb / "cards.sqlite")
    q.execute("create table cards(id text primary key, level text, kind text, quality int)")
    for n, (kind, quality) in enumerate((("chart", 4), ("text", 1), ("screenshot", 5), ("kpi", 5)), 1):
        slide_picture(kb / "demo" / "fpdf" / f"p00{n}.page.jpg")
        k.execute("insert into pages values(?,'demo','fpdf',?,'pdf',?,null)", (f"local/demo/fpdf/p00{n}", n, f"demo/fpdf/p00{n}.page.jpg"))
        q.execute("insert into cards values(?,'page',?,?)", (f"local/demo/fpdf/p00{n}", kind, quality))
    k.commit(), q.commit()
    c = kb_editable.db(kb)
    res = kb_editable.picture_pages(kb, c, kb_editable.image_runner("claude", "sonnet"), rounds=1, workers=2)
    assert res["todo"] == 2 and res["done"] == 2, res
    rows = c.execute("select ref, spec from editable order by ref").fetchall()
    assert [r[0][-4:] for r in rows] == ["p001", "p004"]
    for _, spec in rows:      # a crop is named from the bundle, so another module can render the page
        src = next(b["image"]["src"] for b in json.loads(spec)["slides"][0]["boxes"] if b.get("image"))
        assert (kb / src).is_file()


@pytest.mark.parametrize("url,allowed", [("http://127.0.0.1:4311/v1", True), ("http://127.0.0.1.evil.example/v1", False), ("https://api.example.com/v1", False), ("", False)])
def test_company_pages_go_only_to_this_machines_claude(monkeypatch, url, allowed):
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "shim")
    monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", url)
    if allowed:
        assert kb_editable.image_runner("see", "sonnet")
    else:
        with pytest.raises(SystemExit):
            kb_editable.image_runner("see", "sonnet")
