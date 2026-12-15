"""kb_editable: a KB page whose original is a PPTX comes back as an editable spec with its exact points, cells and
title, renders to a PPTX with a native chart holding those points; picture pages go through from_image.
All data here is fictional."""
import io
import json
import os
import shutil
import sqlite3
import stat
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
    assert abs(tx.left / W - title_box["x"]) <= 0.01 and abs(tx.top / H - title_box["y"]) <= 0.01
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
