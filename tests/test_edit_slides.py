"""Slides changed by hand: a step writes the parts it is about and no other, words keep their look, a shape in a stretched and turned group
lands where the mouse was, and a file that went through 200 steps still opens."""
import base64
import io
import json
import math
import random
import re
import shutil
import socket
import threading
import time
import zipfile
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.util import Emu, Pt

from deck_engine.studio import edit
from deck_engine.studio.edit import EditError, router, slides as S, slides_draw as D, slides_wish as W
from deck_engine.studio.edit.slides_steps import Deck
from deck_engine.studio.edit.slides_zip import A, P, Pack

PX = 9525
TIMING = ('<p:timing xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst><p:seq concurrent="1" nextAc="seek">'
          '<p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>%s</p:childTnLst></p:cTn></p:seq></p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>')
STEP = ('<p:par><p:cTn id="{n}" fill="hold"><p:stCondLst><p:cond delay="indefinite"/></p:stCondLst><p:childTnLst><p:par><p:cTn id="{n}1" fill="hold"><p:childTnLst><p:set><p:cBhvr><p:cTn id="{n}2" dur="1"/>'
        '<p:tgtEl><p:spTgt spid="{s}"/></p:tgtEl></p:cBhvr></p:set></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par>')


def png(w=60, h=30, c="#3366CC"):
    b = io.BytesIO()
    Image.new("RGB", (w, h), c).save(b, "PNG")
    b.seek(0)
    return b


def deck(path):
    """Invented. Slide 1: title, words in two looks, a turned and stretched group, a connector, an animation. 2: a table with merged cells.
    3: a chart, a picture, notes. 4: a link to slide 2."""
    p = Presentation()
    p.slide_width, p.slide_height = Emu(1280 * PX), Emu(720 * PX)
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "三个阶段完成搬迁"
    b = s.shapes.add_textbox(100 * PX, 150 * PX, 300 * PX, 60 * PX)
    b.name = "words"
    q = b.text_frame.paragraphs[0]
    for t, bold, c in (("第一阶段：", True, "C00000"), ("准备 3 台设备", False, "333333")):
        r = q.add_run()
        r.text, r.font.bold, r.font.size, r.font.color.rgb = t, bold, Pt(16), RGBColor.from_string(c)
        r._r.rPr.set("spc", "30")
    a, z = (s.shapes.add_shape(MSO_SHAPE.RECTANGLE, x * PX, 400 * PX, 100 * PX, 50 * PX) for x in (100, 400))
    a.name, z.name, a.text = "from", "to", "甲"
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 1, 1)
    c.begin_connect(a, 3)
    c.end_connect(z, 1)
    c.name = "tie"
    g = s.shapes.add_group_shape()
    g.name = "group"
    for i in range(2):
        x = g.shapes.add_shape(MSO_SHAPE.OVAL, (600 + 120 * i) * PX, 300 * PX, 100 * PX, 100 * PX)
        x.name = f"in{i}"
    xf = g._element.grpSpPr.find(A + "xfrm")
    xf.find(A + "ext").set("cx", str(440 * PX))             # twice as wide, half as high, a quarter turn
    xf.find(A + "ext").set("cy", str(50 * PX))
    xf.set("rot", str(30 * 60000))
    s._element.append(etree.fromstring(TIMING % (STEP.format(n=3, s=a.shape_id) + STEP.format(n=4, s=z.shape_id))))
    s = p.slides.add_slide(p.slide_layouts[6])
    t = s.shapes.add_table(4, 3, 100 * PX, 100 * PX, 600 * PX, 200 * PX).table
    for i in range(4):
        for j in range(3):
            t.cell(i, j).text = f"r{i}c{j}"
    t.cell(2, 0).text = t.cell(3, 2).text = ""
    t.cell(1, 0).merge(t.cell(2, 0))
    t.cell(3, 1).merge(t.cell(3, 2))
    s = p.slides.add_slide(p.slide_layouts[6])
    k = CategoryChartData()
    k.categories = ["一月", "二月", "三月"]
    k.add_series("计划", (10, 20, 30))
    k.add_series("实际", (12, 18, 33))
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 50 * PX, 50 * PX, 600 * PX, 400 * PX, k)
    s.shapes.add_picture(png(), 700 * PX, 100 * PX, 200 * PX, 100 * PX)
    s.notes_slide.notes_text_frame.text = "先说结论"
    s = p.slides.add_slide(p.slide_layouts[6])
    b = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 100 * PX, 100 * PX, 200 * PX, 60 * PX)
    b.text = "看第 2 页"
    b.click_action.target_slide = p.slides[1]
    p.save(path)
    with zipfile.ZipFile(path, "a") as z:                   # a part nobody knows, with bytes no writer would write
        z.writestr("customXml/item9.xml", b"<x   a='1'/>\n\n")
    return path


@pytest.fixture
def f(tmp_path):
    return deck(tmp_path / "v0000.pptx")


class File:
    def __init__(self, f):
        self.f, self.first = f, f.read_bytes()
        self.ids = [s["id"] for s in S.view(f, {})["slides"]]

    def do(self, **s):
        blob, say = S.apply(self.f, s)
        before = parts(self.f.read_bytes())
        self.f.write_bytes(blob)
        after = parts(blob)
        self.changed = {n for n in before.keys() | after.keys() if before.get(n) != after.get(n)}
        assert " | " in say
        Presentation(io.BytesIO(blob))
        return say

    def prs(self):
        return Presentation(io.BytesIO(self.f.read_bytes()))

    def shape(self, n, name):
        def walk(shapes):
            for x in shapes:
                yield x
                if x.shape_type == 6:
                    yield from walk(x.shapes)
        return next(x for x in walk(self.prs().slides[n].shapes) if x.name == name)

    def key(self, n, name):
        return str(self.shape(n, name).shape_id)

    def html(self, n):
        return next(iter(S.view(self.f, {"s": str(self.ids[n])})["slides"].values()))["html"]


def parts(b):
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        assert z.testzip() is None and len(set(z.namelist())) == len(z.namelist())
        return {n: z.read(n) for n in z.namelist()}


@pytest.fixture
def d(f):
    return File(f)


ONE = {"ppt/slides/slide1.xml"}


def test_only_the_slide_is_written_and_the_rest_keeps_its_packed_bytes(d):
    k = d.key(0, "words")
    d.do(do="place", slide=d.ids[0], items=[{"k": k, "x": 200, "y": 210}])
    assert d.changed == ONE and (d.shape(0, "words").left, d.shape(0, "words").top) == (200 * PX, 210 * PX)
    a, b = zipfile.ZipFile(io.BytesIO(d.first)), zipfile.ZipFile(d.f)
    raw = lambda z, blob, n: blob[z.getinfo(n).header_offset + 30:][len(n.encode()):][:z.getinfo(n).compress_size + 40]      # noqa: E731
    for n in a.namelist():
        if n not in ONE:
            assert a.getinfo(n).compress_size == b.getinfo(n).compress_size and a.getinfo(n).CRC == b.getinfo(n).CRC and a.getinfo(n).date_time == b.getinfo(n).date_time
    assert raw(b, d.f.read_bytes(), "customXml/item9.xml")[:4] == raw(a, d.first, "customXml/item9.xml")[:4]


def matrix(f, name):
    """Where the middle of a shape is drawn on the slide: the numbers of data-b, group by group, as a browser puts them together."""
    pk = Pack(f)
    main, sl = D.order(pk)
    root = etree.HTML(D.slide(pk, sl[0]["part"], main, 1))
    e = next(x for x in root.iter("div") if x.get("data-n") == name)
    x, y, w, h, rot, *_ = map(float, e.get("data-b").split(","))
    px, py = x + w / 2, y + h / 2
    for up in e.iterancestors("div"):
        if up.get("data-b"):
            gx, gy, gw, gh, r, *_ = map(float, up.get("data-b").split(","))
            a = math.radians(r)
            dx, dy = px - gw / 2, py - gh / 2
            px, py = gx + gw / 2 + dx * math.cos(a) - dy * math.sin(a), gy + gh / 2 + dx * math.sin(a) + dy * math.cos(a)
    return px, py


def test_a_shape_in_a_stretched_and_turned_group_lands_where_the_mouse_was(d):
    was, other = matrix(d.f, "in0"), matrix(d.f, "in1")
    e = next(x for x in etree.HTML(d.html(0)).iter("div") if x.get("data-n") == "in0")
    x, y, w, h = map(float, e.get("data-b").split(",")[:4])
    assert (w, h) == (200, 50), "twice as wide, half as high"
    a = math.radians(-30)                                   # the mouse goes 60 right and 40 down on the slide
    dx, dy = 60 * math.cos(a) - 40 * math.sin(a), 60 * math.sin(a) + 40 * math.cos(a)
    d.do(do="place", slide=d.ids[0], items=[{"k": d.key(0, "in0"), "x": x + dx, "y": y + dy}])
    now, still = matrix(d.f, "in0"), matrix(d.f, "in1")
    assert now == pytest.approx((was[0] + 60, was[1] + 40), abs=.1), "the shape is under the mouse"
    assert still == pytest.approx(other, abs=.1), "the other one has not moved, though the group is larger now"
    x, kids_ = d.shape(0, "group")._element.grpSpPr.find(A + "xfrm"), [d.shape(0, n) for n in ("in0", "in1")]
    assert int(x.find(A + "chOff").get("x")) == min(k.left for k in kids_) and int(x.find(A + "chExt").get("cy")) == max(k.top + k.height for k in kids_) - min(k.top for k in kids_), "the group is as large as what is in it"


def test_ungroup_and_group_move_nothing(d):
    was = [matrix(d.f, n) for n in ("in0", "in1")]
    d.do(do="ungroup", slide=d.ids[0], ks=[d.key(0, "group")])
    assert [matrix(d.f, n) for n in ("in0", "in1")] == [pytest.approx(q, abs=.1) for q in was]
    d.do(do="group", slide=d.ids[0], ks=[d.key(0, "in0"), d.key(0, "in1")])
    assert [matrix(d.f, n) for n in ("in0", "in1")] == [pytest.approx(q, abs=.1) for q in was]
    with pytest.raises(EditError):
        S.apply(d.f, {"do": "group", "slide": d.ids[0], "ks": [d.key(0, "in0")]})


def test_a_connector_follows_the_shape_it_is_tied_to(d):
    d.do(do="place", slide=d.ids[0], items=[{"k": d.key(0, "to"), "x": 500, "y": 300}])
    c = d.shape(0, "tie")
    assert (c.begin_x, c.begin_y, c.end_x, c.end_y) == tuple(v * PX for v in (200, 425, 500, 325))


def runs(shape):
    return [(r.text, r.font.bold, r.font.size.pt if r.font.size else None, str(r.font.color.rgb) if r.font.color.type else None, r._r.rPr.get("spc")) for p in shape.text_frame.paragraphs for r in p.runs]


def test_typing_keeps_the_look_of_every_run(d):
    d.do(do="text", slide=d.ids[0], k=d.key(0, "words"), paras=[
        {"p": 0, "runs": [{"r": [0, 0], "t": "第一阶段："}, {"r": [0, 1], "t": "准备 "}, {"r": [0, 1], "t": "5", "set": {"b": True, "color": "#0070C0"}}, {"r": [0, 1], "t": " 台"}]},
        {"p": 0, "runs": [{"r": [0, 1], "t": "第二行"}]}])
    assert d.changed == ONE and runs(d.shape(0, "words")) == [("第一阶段：", True, 16, "C00000", "30"), ("准备 ", False, 16, "333333", "30"), ("5", True, 16, "0070C0", "30"), (" 台", False, 16, "333333", "30"), ("第二行", False, 16, "333333", "30")]
    d.do(do="text", slide=d.ids[0], k=d.key(0, "words"), paras=[{"p": 0, "runs": []}])
    d.do(do="text", slide=d.ids[0], k=d.key(0, "words"), paras=[{"p": 0, "runs": [{"r": None, "t": "空了再写"}]}])
    assert runs(d.shape(0, "words"))[0][:3] == ("空了再写", False, 16), "a box that was emptied keeps its size"


def test_format_colour_and_line(d):
    k = [d.key(0, "from"), d.key(0, "to")]
    d.do(do="fmt", slide=d.ids[0], ks=[k[0]], run={"b": True, "grow": 2, "font": "等线"}, para={"algn": "r", "bullet": "dot", "ls": 1.2}, body={"anchor": "t"})
    p = d.shape(0, "from").text_frame.paragraphs[0]
    assert p.runs[0].font.bold and p.runs[0].font.size.pt == 20 and p.line_spacing == 1.2 and p._p.pPr.find(A + "buChar") is not None and p._p.pPr.get("algn") == "r"
    d.do(do="look", slide=d.ids[0], ks=k, fill="accent2+40", alpha=50, line={"color": "#112233", "w": 3, "dash": "dash"})
    x = d.shape(0, "to")
    assert x.line.width.pt == 3 and x._element.spPr.find(f"{A}solidFill/{A}schemeClr/{A}alpha").get("val") == "50000" and [c.tag[len(A):] for c in x._element.spPr] == ["xfrm", "prstGeom", "solidFill", "ln"]
    for bad in ({"do": "look", "slide": d.ids[0], "ks": k, "fill": "url(x)"}, {"do": "nothing"}, {"do": "place", "slide": 1, "items": []}, {"do": "place", "slide": d.ids[0], "items": [{"k": k[0], "x": "NaN"}]}):
        with pytest.raises(EditError):
            S.apply(d.f, bad)


def test_what_is_deleted_leaves_no_animation_and_no_part_behind(d):
    d.do(do="delete", slide=d.ids[0], ks=[d.key(0, "from")])
    root = d.prs().slides[0]._element
    assert [e.get("spid") for e in root.iter(P + "spTgt")] == [d.key(0, "to")] and len(root.findall(f".//{A}stCxn")) == 0
    d.do(do="delete", slide=d.ids[0], ks=[d.key(0, "to")])
    assert d.prs().slides[0]._element.find(P + "timing") is None
    pic = next(x for x in d.prs().slides[2].shapes if x.shape_type == 13)
    d.do(do="delete", slide=d.ids[2], ks=[str(pic.shape_id)])
    assert any(n.startswith("ppt/media/") for n in d.changed) and not any(n.startswith("ppt/media/") for n in parts(d.f.read_bytes())), "the picture does not travel with the file"


def grid(d):
    t = next(x for x in d.prs().slides[1].shapes if x.has_table).table
    return [[("^" if c._tc.get("vMerge") else "<" if c._tc.get("hMerge") else c.text) for c in r.cells] for r in t.rows], {(i, j): (c.span_height, c.span_width) for i, r in enumerate(t.rows) for j, c in enumerate(r.cells) if c.is_merge_origin}


def test_table_rows_columns_and_merged_cells(d):
    k = str(next(x for x in d.prs().slides[1].shapes if x.has_table).shape_id)
    go = lambda **s: d.do(do="table", slide=d.ids[1], k=k, **s)      # noqa: E731
    go(op="row+", at=[1, 1])
    assert d.changed == {"ppt/slides/slide2.xml"} and grid(d) == ([["r0c0", "r0c1", "r0c2"], ["r1c0", "r1c1", "r1c2"], ["^", "", ""], ["^", "r2c1", "r2c2"], ["r3c0", "r3c1", "<"]], {(1, 0): (3, 1), (4, 1): (1, 2)})
    go(op="row-", at=[1, 1])
    assert grid(d) == ([["r0c0", "r0c1", "r0c2"], ["r1c0", "", ""], ["^", "r2c1", "r2c2"], ["r3c0", "r3c1", "<"]], {(1, 0): (2, 1), (3, 1): (1, 2)}), "the merged area keeps its words"
    go(op="col+", at=[0, 1])
    assert grid(d)[0][3] == ["r3c0", "r3c1", "<", "<"] and grid(d)[1][3, 1] == (1, 3)
    go(op="col-", at=[0, 2])
    assert grid(d)[0][3] == ["r3c0", "r3c1", "<"] and grid(d)[1][3, 1] == (1, 2)
    go(op="split", at=[3, 1])
    go(op="merge", at=[0, 1, 1, 2])
    assert grid(d)[1] == {(1, 0): (2, 1), (0, 1): (2, 2)} and grid(d)[0][0][1] == "r0c1\nr0c2"
    go(op="fill_in", at=[2, 1], grid=[["甲", "1"], ["乙", "2"], ["丙", "3"]])
    assert [r[1:] for r in grid(d)[0][2:]] == [["甲", "1"], ["乙", "2"], ["丙", "3"]] and len(grid(d)[0]) == 5
    go(op="fill", at=[2, 1, 3, 2], fill="#FFEECC")
    with pytest.raises(EditError):
        S.apply(d.f, {"do": "table", "slide": d.ids[1], "k": k, "op": "row-", "at": [0, 0, 9, 0]})


def test_chart_numbers_change_in_the_chart_and_in_its_workbook(d):
    import openpyxl
    k = next(x for x in d.prs().slides[2].shapes if x.has_chart)
    c = S.view(d.f, {"slide": str(d.ids[2]), "chart": str(k.shape_id)})["chart"]
    assert c == {"cats": ["一月", "二月", "三月"], "series": [{"name": "计划", "vals": [10, 20, 30]}, {"name": "实际", "vals": [12, 18, 33]}], "xy": False}
    d.do(do="chart", slide=d.ids[2], k=str(k.shape_id), cats=["一月", "二月", "三月", "四月"], series=[{"name": "计划", "vals": [10, 25, 30, 40]}, {"name": "实际", "vals": [12, 18, "", "1,234.5"]}, {"name": "去年", "vals": [1, 2, 3, 4]}])
    assert {re.sub(r"\d+", "", n) for n in d.changed} == {"ppt/charts/chart.xml", "ppt/embeddings/Microsoft_Excel_Sheet.xlsx"}
    ch = next(x for x in d.prs().slides[2].shapes if x.has_chart).chart
    assert [(s.name, s.values) for s in ch.plots[0].series] == [("计划", (10, 25, 30, 40)), ("实际", (12, 18, None, 1234.5)), ("去年", (1, 2, 3, 4))] and list(ch.plots[0].categories) == ["一月", "二月", "三月", "四月"]
    ws = openpyxl.load_workbook(io.BytesIO(ch.part.chart_workbook.xlsx_part.blob)).active
    assert [[c.value for c in r] for r in ws.iter_rows()] == [[None, "计划", "实际", "去年"], ["一月", 10, 12, 1], ["二月", 25, 18, 2], ["三月", 30, None, 3], ["四月", 40, 1234.5, 4]]
    d.do(do="chart", slide=d.ids[2], k=str(k.shape_id), cats=["一月"], series=[{"name": "计划", "vals": [7]}])
    ch = next(x for x in d.prs().slides[2].shapes if x.has_chart).chart
    assert [(s.name, s.values) for s in ch.plots[0].series] == [("计划", (7,))]


def test_slides_are_added_copied_moved_hidden_and_deleted(d):
    lay = S.view(d.f, {})["layouts"]
    d.do(do="slides", op="add", after=d.ids[0], layout=lay[1]["part"])
    assert [x.placeholder_format.type for x in d.prs().slides[1].placeholders] and len(d.prs().slides) == 5
    d.do(do="slides", op="twin", ids=[d.ids[2]])
    n = d.prs().slides
    i = [s.slide_id for s in n].index(d.ids[2])
    a, b = (next(x for x in n[q].shapes if x.has_chart).chart.part.partname for q in (i, i + 1))
    assert a != b and n[i + 1].notes_slide.notes_text_frame.text == "先说结论" and n[i + 1].notes_slide.part is not n[i].notes_slide.part, "the copy has a chart and notes of its own"
    d.do(do="slides", op="hide", ids=[d.ids[2]])
    assert S.view(d.f, {})["slides"][i]["hidden"]
    d.do(do="slides", op="move", ids=[d.ids[2]], to=0)
    assert d.prs().slides[0].slide_id == d.ids[2]
    d.do(do="slides", op="delete", ids=[d.ids[1]])
    assert d.ids[1] not in [s.slide_id for s in d.prs().slides] and "ppt/slides/slide2.xml" not in parts(d.f.read_bytes()), "gone from the file too"
    link = d.prs().slides[-1].shapes[0]
    assert link._element.find(f".//{A}hlinkClick") is None and link.text == "看第 2 页"
    with pytest.raises(EditError):
        S.apply(d.f, {"do": "slides", "op": "delete", "ids": [s["id"] for s in S.view(d.f, {})["slides"]]})


def test_notes_pictures_new_things_and_find_and_replace(d):
    d.do(do="notes", slide=d.ids[0], text="第一句\n第二句")
    assert d.prs().slides[0].notes_slide.notes_text_frame.text == "第一句\n第二句"
    d.do(do="notes", slide=d.ids[2], text="改过")
    assert d.changed == {n for n in d.changed if n.startswith("ppt/notesSlides/")} and d.prs().slides[2].notes_slide.notes_text_frame.text == "改过"
    data = "data:image/png;base64," + base64.b64encode(png(300, 100, "#00AA00").getvalue()).decode()
    pic = next(x for x in d.prs().slides[2].shapes if x.shape_type == 13)
    d.do(do="picture", slide=d.ids[2], k=str(pic.shape_id), data=data)
    pic = next(x for x in d.prs().slides[2].shapes if x.shape_type == 13)
    assert pic.image.size == (300, 100) and (pic.width, pic.height) == (200 * PX, 100 * PX) and pic.crop_left == pytest.approx(1 / 6, abs=.01), "it fills the place and is not pulled out of shape"
    for s in ({"what": "text", "text": "甲 < 乙 & 丙\n第二行"}, {"what": "shape", "geom": "roundRect"}, {"what": "line", "arrow": True}, {"what": "picture", "data": data}, {"what": "table", "grid": [["a", "b<c"], ["1", "2"]]}):
        d.do(do="insert", slide=d.ids[3], **s)
    x = d.prs().slides[3].shapes
    assert len(x) == 6 and len({q.shape_id for q in x}) == 6 and x[1].text_frame.text == "甲 < 乙 & 丙\n第二行" and x[5].table.cell(0, 1).text == "b<c"
    assert [h["k"] for h in S.view(d.f, {"find": "阶段：准备"})["hits"]] == [d.key(0, "words")]
    d.do(do="replace", find="阶段：准备", to="步 ")
    assert [r[:2] for r in runs(d.shape(0, "words"))] == [("第一步 ", True), (" 3 台设备", False)], "words over two runs, the first run's look stays"
    with pytest.raises(EditError):
        S.apply(d.f, {"do": "replace", "find": "没有这个词", "to": "x"})


def test_copy_from_another_file(web, tmp_path):
    a = _open(web, tmp_path / "a.pptx")
    b = _open(web, tmp_path / "b.pptx")
    v = web.get(f"/api/edit/{a}/view").json()["slides"]
    html = web.get(f"/api/edit/{a}/view", params={"s": v[2]["id"]}).json()["slides"][str(v[2]["id"])]["html"]
    ks = re.findall(r'data-k="(\d+)" data-t="(?:chart|pic)"', html)
    assert web.post(f"/api/edit/{a}/slides/clip", json={"token": "abcdef12"}).json() == {"ok": True}
    r = web.post(f"/api/edit/{b}/step", json={"step": {"do": "paste", "slide": v[3]["id"], "from": {"eid": a, "token": "abcdef12", "slide": v[2]["id"], "ks": ks}}, "at": 0})
    assert r.status_code == 200, r.text
    r = web.post(f"/api/edit/{b}/step", json={"step": {"do": "paste", "slide": v[3]["id"], "after": v[3]["id"], "from": {"eid": a, "token": "abcdef12", "slides": [v[0]["id"], v[2]["id"]]}}, "at": 1})
    assert r.status_code == 200, r.text
    p = Presentation(io.BytesIO(web.get(f"/api/edit/{b}/file").content))
    assert len(p.slides) == 6 and [x.has_chart for x in p.slides[3].shapes] == [False, True, False] and next(x for x in p.slides[5].shapes if x.has_chart).chart.plots[0].series[0].values == (10, 20, 30)
    assert web.post(f"/api/edit/{b}/step", json={"step": {"do": "paste", "slide": v[3]["id"], "from": {"eid": a, "token": "../../x", "slide": 1, "ks": ks}}, "at": 2}).status_code == 422


@pytest.fixture
def web(tmp_path):
    (tmp_path / "static").mkdir()
    app = FastAPI()
    app.include_router(router.build(lambda: tmp_path, tmp_path / "static"))
    c = TestClient(app)
    c.store = tmp_path
    return c


def _open(web, at):
    return web.post("/api/edit", params={"filename": at.name}, content=deck(at).read_bytes()).json()["id"]


def test_pictures_are_served_and_nothing_else(web, tmp_path):
    i = _open(web, tmp_path / "a.pptx")
    n = next(q for q in zipfile.ZipFile(tmp_path / "a.pptx").namelist() if "media" in q)
    r = web.get(f"/api/edit/{i}/slides/media", params={"n": n})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and "sandbox" in r.headers["content-security-policy"]
    for bad in ("ppt/slides/slide1.xml", "../meta.json", "docProps/app.xml", "docProps/thumbnail.jpeg", "ppt/media/none.png"):
        assert web.get(f"/api/edit/{i}/slides/media", params={"n": bad}).status_code == 404


def test_no_two_editors_answer_on_one_path(web):
    """The first one would answer for the other: pictures of a slide were asked from the workbook."""
    seen = [(m, r.path) for r in web.app.routes if hasattr(r, "methods") for m in r.methods]
    assert len(seen) == len(set(seen))


def test_words_of_the_file_cannot_become_markup(d):
    d.do(do="text", slide=d.ids[0], k=d.key(0, "words"), paras=[{"p": 0, "runs": [{"r": [0, 0], "t": "<img src=x onerror=alert(1)>\ue0fd"}]}])
    d.do(do="fmt", slide=d.ids[0], ks=[d.key(0, "words")], run={"font": "x';}</style><b>"})
    assert "<img src=x" not in d.html(0) and "<b>" not in d.html(0) and "&lt;img src=x onerror=alert(1)&gt;" in d.html(0)


def test_a_wish_is_shown_first_and_kept_as_one_step(web, tmp_path, monkeypatch):
    i = _open(web, tmp_path / "a.pptx")
    v = web.get(f"/api/edit/{i}/view").json()["slides"]
    said = []

    def model(system, prompt, need):
        said.append(prompt)
        if "answers" not in prompt and "哪" in prompt:
            return {"calls": [], "ask": {"question": "哪一个？", "choices": ["甲", "乙"]}}
        return {"calls": [{"tool": "look", "args": {"page": 1, "in": "r2c1", "part": "row", "bold": True, "fill": "light blue" if "再来" in prompt else "light red"}}, {"tool": "lines", "args": {"page": 1, "lines": [{"old": "r0c1", "new": "负责人"}]}}] if "What happened so far" not in prompt else [], "say": "好了", "done": True}
    monkeypatch.setattr(W, "ready", lambda: (True, "x"))
    monkeypatch.setattr(W, "ask", model)

    def wish(**x):
        w = web.post(f"/api/edit/{i}/slides/wish", json={"slide": v[1]["id"], "scope": "slide", **x}).json()["id"]
        for _ in range(200):
            s = web.get(f"/api/edit/{i}/slides/wish/{w}").json()
            if s["state"] != "running":
                return w, s
            time.sleep(.05)
    w, s = wish(text="改哪一行")
    assert s["result"]["ask"]["choices"] == ["甲", "乙"] and not s["result"]["steps"]
    w, s = wish(text="甲", was={"wish": s["result"]["wish"], "question": "哪一个？"})
    assert s["state"] == "done" and len(s["result"]["steps"]) == 2 and s["result"]["steps"][0].startswith("第 2 页") and "负责人" in s["result"]["slides"][0]["html"], s
    assert web.get(f"/api/edit/{i}").json()["now"] == 0, "nothing is changed before it is kept"
    m = web.post(f"/api/edit/{i}/step", json={"step": {"do": "take", "wish": w, "say": "AI：改了一行"}, "at": 0, "by": "model"}).json()
    assert m["now"] == 1 and m["history"][0]["by"] == "model"
    a, b = parts(web.get(f"/api/edit/{i}/file").content), parts((tmp_path / "a.pptx").read_bytes())
    assert {n for n in b if a[n] != b[n]} == {"ppt/slides/slide2.xml"}, "python-pptx wrote a whole file, one slide of it came back"
    t = next(x for x in Presentation(io.BytesIO(web.get(f"/api/edit/{i}/file").content)).slides[1].shapes if x.has_table).table
    assert t.cell(0, 1).text == "负责人" and t.cell(2, 1).text_frame.paragraphs[0].runs[0].font.bold
    w, _ = wish(text="再来")
    web.post(f"/api/edit/{i}/step", json={"step": {"do": "slides", "op": "hide", "ids": [v[1]["id"]]}, "at": 1})
    r = web.post(f"/api/edit/{i}/step", json={"step": {"do": "take", "wish": w}, "at": 2})
    assert r.status_code == 422, "a wish about a slide that was changed since is not written over it"


def test_smartart_is_drawn_and_stays(d):
    """PowerPoint keeps a finished drawing beside the data of a SmartArt; that is what is shown. The parts are not touched."""
    pk = Pack(d.f)
    part = D.order(pk)[1][3]["part"]
    ns = 'xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    dsp = "http://schemas.microsoft.com/office/drawing/2008/diagram"
    shape = '<dsp:sp modelId="{1}"><dsp:nvSpPr><dsp:cNvPr id="0" name=""/><dsp:cNvSpPr/></dsp:nvSpPr><dsp:spPr><a:xfrm><a:off x="95250" y="0"/><a:ext cx="952500" cy="476250"/></a:xfrm><a:prstGeom prst="roundRect"><a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="AA3300"/></a:solidFill></dsp:spPr>' \
            '<dsp:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr sz="1200"/><a:t>第一步</a:t></a:r></a:p></dsp:txBody></dsp:sp>'
    draw = pk.add("ppt/diagrams/drawing{n}.xml", f'<dsp:drawing xmlns:dsp="{dsp}" {ns}><dsp:spTree><dsp:nvGrpSpPr/><dsp:grpSpPr/>{shape}</dsp:spTree></dsp:drawing>'.encode(), "application/vnd.ms-office.drawingml.diagramDrawing+xml")
    r2 = pk.relate(part, "http://schemas.microsoft.com/office/2007/relationships/diagramDrawing", draw)
    data = pk.add("ppt/diagrams/data{n}.xml", f'<dgm:dataModel {ns}><dgm:extLst><a:ext uri="x"><dsp:dataModelExt xmlns:dsp="{dsp}" relId="{r2}"/></a:ext></dgm:extLst></dgm:dataModel>'.encode(), "application/vnd.openxmlformats-officedocument.drawingml.diagramData+xml")
    r1 = pk.relate(part, "diagramData", data)
    frame = etree.fromstring(f'<p:graphicFrame xmlns:p="{P[1:-1]}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" {ns}><p:nvGraphicFramePr><p:cNvPr id="77" name="art"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr><p:xfrm><a:off x="0" y="1905000"/><a:ext cx="4762500" cy="952500"/></p:xfrm>'
                             f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/diagram"><dgm:relIds r:dm="{r1}"/></a:graphicData></a:graphic></p:graphicFrame>')
    D.tree(pk, part, True).append(frame)
    d.f.write_bytes(pk.save())
    h = d.html(3)
    assert 'data-t="smart"' in h and "第一步" in h and "#AA3300" in h
    d.do(do="place", slide=d.ids[3], items=[{"k": "77", "x": 50, "y": 60}])
    assert d.changed == {part}
    d.do(do="slides", op="twin", ids=[d.ids[3]])
    d.do(do="delete", slide=d.ids[3], ks=["77"])
    assert draw in parts(d.f.read_bytes()), "the copied slide still needs it"


def test_a_slide_taken_out_alone_has_no_other_slide_in_it(d):
    """A second slide1.xml in the file would come back in the place of the right one."""
    b = S.one_slide(d.f, d.ids[3])
    assert [n for n in parts(b) if n.startswith("ppt/slides/s")] == ["ppt/slides/slide4.xml"] and parts(b)["ppt/slides/slide4.xml"] == parts(d.first)["ppt/slides/slide4.xml"]
    o = io.BytesIO()
    Presentation(io.BytesIO(b)).save(o)
    assert len([n for n in parts(o.getvalue()) if n.startswith("ppt/slides/s")]) == 1


def test_a_wish_for_the_whole_deck_adds_a_page_in_its_look(web, tmp_path, monkeypatch):
    i = _open(web, tmp_path / "a.pptx")
    v = web.get(f"/api/edit/{i}/view").json()["slides"]
    page = {"tool": "page", "args": {"page": 1, "do": "add", "title": "搬迁按时间看", "columns": [{"name": "准备"}, {"name": "搬迁"}], "rows": [{"name": "做什么", "cells": ["准备 3 台设备", "先说结论"]}]}}
    monkeypatch.setattr(W, "ready", lambda: (True, "x"))
    monkeypatch.setattr(W, "ask", lambda system, prompt, need: {"calls": [] if "What happened" in prompt else [page], "say": "加了一页", "done": True})
    w = web.post(f"/api/edit/{i}/slides/wish", json={"slide": v[0]["id"], "scope": "deck", "text": "加一页按时间看"}).json()["id"]
    while (s := web.get(f"/api/edit/{i}/slides/wish/{w}").json())["state"] == "running":
        time.sleep(.05)
    assert s["state"] == "done" and [q["n"] for q in s["result"]["slides"]] == [2] and "搬迁按时间看" in s["result"]["slides"][0]["html"], s
    web.post(f"/api/edit/{i}/step", json={"step": {"do": "take", "wish": w}, "at": 0, "by": "model"})
    got = Presentation(io.BytesIO(web.get(f"/api/edit/{i}/file").content))
    assert [x.slide_id for x in got.slides][::2][:1] == [v[0]["id"]] and len(got.slides) == 5 and any(x.has_table for x in got.slides[1].shapes)
    a, b = parts(web.get(f"/api/edit/{i}/file").content), parts((tmp_path / "a.pptx").read_bytes())
    assert all(a[n] == b[n] for n in b if n.startswith("ppt/slides/")), "no other slide was written"


def random_step(rng, f):
    pk = Pack(f)
    d = Deck(pk)
    s = rng.choice(d.slides)
    ks = [(k, e) for k, e, _ in D.keys(D.tree(pk, s["part"]))]
    base = {"slide": s["id"]}
    pick = [k for k, _ in rng.sample(ks, min(len(ks), rng.randint(1, 3)))]
    n = lambda a, b: round(rng.uniform(a, b), 2)      # noqa: E731
    words = rng.choice(["新的一句", "Q3 目标", "a & b <c>", "", "第二\t段"])
    make = [{"do": "insert", "what": rng.choice(["text", "shape", "line", "table"]), "text": words, "geom": rng.choice(["rect", "chevron", "ellipse"]), "x": n(0, 900), "y": n(0, 500), "w": n(20, 400), "h": n(20, 200)},
            {"do": "slides", "op": rng.choice(["add", "twin", "hide", "show", "move", "delete"]), "ids": [s["id"]], "after": s["id"], "to": rng.randint(0, 5)}, {"do": "notes", "text": words},
            {"do": "replace", "find": rng.choice(["阶段", "r1", "的"]), "to": words}]
    if pick:
        make += [{"do": "place", "items": [{"k": k, "x": n(-50, 1200), "y": n(-50, 700), "w": n(0, 500), "h": n(0, 400), "rot": n(0, 360)} for k in pick]}, {"do": "order", "ks": pick, "to": rng.choice(["front", "back", "up", "down"])},
                 {"do": "delete", "ks": pick}, {"do": "twin", "ks": pick}, {"do": "group", "ks": pick}, {"do": "ungroup", "ks": pick}, {"do": "look", "ks": pick, "fill": rng.choice(["none", "#AABBCC", "accent3", {"grad": ["#FFFFFF", "accent1"], "ang": 45}]), "alpha": n(0, 100), "line": rng.choice(["none", {"color": "tx1", "w": 2, "tail": "triangle"}])},
                 {"do": "fmt", "ks": pick, "run": {"grow": 1, "b": True, "color": "accent2"}, "para": {"bullet": rng.choice(["dot", "num", "none"]), "lvl": rng.choice([1, -1])}, "body": {"fit": "norm", "anchor": "ctr"}},
                 {"do": "text", "k": pick[0], "paras": [{"p": 0, "runs": [{"r": [0, 0], "t": words}, {"r": [0, 1], "br": True}]}, {"p": 9, "runs": []}]}]
    if tabs := [k for k, e in ks if e.find(f"{A}graphic/{A}graphicData/{A}tbl") is not None]:
        make += [{"do": "table", "k": rng.choice(tabs), "op": rng.choice(["row+", "row-", "col+", "col-", "merge", "split", "fill", "border", "clear", "fill_in"]), "at": [rng.randint(0, 5) for _ in range(4)], "side": rng.choice(["before", "after"]), "fill": "#EEEEEE", "line": {"color": "#000000", "w": 1}, "grid": [["x", "y"], ["z"]]}] * 6
    return base | rng.choice(make)


def right(blob):
    """What PowerPoint would want to repair."""
    files = parts(blob)
    p = Presentation(io.BytesIO(blob))
    for s in p.slides:
        root = s._element
        ids = [e.get("id") for e in root.iter(P + "cNvPr")]
        assert len(ids) == len(set(ids)), "two shapes with one id"
        assert all(e.get("spid") in ids for e in root.iter(P + "spTgt"))
        for t in root.iter(A + "tbl"):
            n = len(t.findall(f"{A}tblGrid/{A}gridCol"))
            G = [r.findall(A + "tc") for r in t.findall(A + "tr")]
            assert G and all(len(r) == n for r in G)
            own = {}
            for i, r in enumerate(G):
                for j, c in enumerate(r):
                    if not c.get("vMerge") and not c.get("hMerge"):
                        for y in range(int(c.get("rowSpan") or 1)):
                            for x in range(int(c.get("gridSpan") or 1)):
                                assert (i + y, j + x) not in own and i + y < len(G) and j + x < n
                                own[i + y, j + x] = 1
            assert len(own) == n * len(G), "a merged cell nobody owns"
        assert set(re.findall(r'r:(?:id|embed|link)="(rId\d+)"', etree.tostring(root).decode())) <= set(s.part.rels.keys())
    listed = set(re.findall(r'PartName="/([^"]+)"', files["[Content_Types].xml"].decode()))
    assert listed <= files.keys(), "a part is announced and not there"


def test_two_hundred_steps_keep_a_file_that_opens(d):
    rng, done = random.Random(7), {}
    for n in range(260):
        s = random_step(rng, d.f)
        try:
            blob, _ = S.apply(d.f, json.loads(json.dumps(s)))
        except EditError as e:
            assert "没有做成" not in str(e), f"{s}: {e}, from {e.__cause__!r}"
            continue
        done[s["do"]] = done.get(s["do"], 0) + 1
        d.f.write_bytes(blob)
        if n % 10 == 0:
            right(blob)
            for q in S.view(d.f, {})["slides"]:
                assert "broken" not in S.view(d.f, {"s": str(q["id"])})["slides"][str(q["id"])]["html"], s
    right(d.f.read_bytes())
    assert sum(done.values()) >= 200 and len(done) >= 12, done
    files = parts(d.f.read_bytes())
    assert files["customXml/item9.xml"] == parts(d.first)["customXml/item9.xml"] and all(files[n] == b for n, b in parts(d.first).items() if "slideMaster" in n or "slideLayout" in n)
    if shutil.which("soffice"):
        from deck_engine import pdfread
        from deck_engine.studio.cases import formats
        shown = sum(not s["hidden"] for s in S.view(d.f, {})["slides"])
        assert len(pdfread.open_pdf(formats.convert("x.pptx", d.f.read_bytes(), ".pdf"))) in (shown, len(S.view(d.f, {})["slides"]))


def test_sixty_slides_open_in_time(tmp_path):
    p = Presentation(io.BytesIO(deck(tmp_path / "a.pptx").read_bytes()))
    for n in range(56):
        s = p.slides.add_slide(p.slide_layouts[6])
        for i in range(40):
            s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, (20 + i % 8 * 150) * PX, (20 + i // 8 * 130) * PX, 140 * PX, 110 * PX).text = f"第 {n} 页 {i}"
    p.save(tmp_path / "big.pptx")
    t = time.time()
    v = S.view(tmp_path / "big.pptx", {})
    S.view(tmp_path / "big.pptx", {"s": ",".join(str(s["id"]) for s in v["slides"][:8])})
    assert len(v["slides"]) == 60 and time.time() - t < 3


# ------------------------------------------------------------------ in a real browser

@pytest.fixture
def page(tmp_path, needs_browser):
    import uvicorn
    from fastapi.staticfiles import StaticFiles
    from playwright.sync_api import sync_playwright
    static = Path(D.__file__).parents[1] / "static"
    app = FastAPI()
    app.include_router(router.build(lambda: tmp_path, static))
    app.mount("/static", StaticFiles(directory=static))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(.05)
    eid = edit.open_file(tmp_path, "搬迁.pptx", deck(tmp_path / "v.pptx").read_bytes())["id"]
    try:
        with sync_playwright() as p:
            b = next(x for c in ("chrome", "msedge", None) if (x := _start(p, c)))
            g = b.new_context(viewport={"width": 1366, "height": 768}, locale="zh-CN").new_page()
            g.wrong = []
            g.on("pageerror", lambda e: g.wrong.append(str(e)))
            g.goto(f"http://127.0.0.1:{port}/edit/#/{eid}")
            g.locator(".se-live .sl").wait_for()
            g.idle = lambda: (g.wait_for_timeout(60), g.wait_for_function("!ed.busy && !SX.loading && !SX.nudge.es && !SX.follow"))
            g.prs = lambda: (g.idle(), Presentation(edit.path(tmp_path, eid)[0]))[1]
            yield g
            assert not g.wrong, g.wrong
            b.close()
    finally:
        server.should_exit = True


def _start(p, channel):
    try:
        return p.chromium.launch(channel=channel)
    except Exception:
        return None


def spot_(g, x, y):
    b = g.locator(".se-sheet").bounding_box()
    return b["x"] + x * b["width"] / 1280, b["y"] + y * b["height"] / 720


def drag(g, a, b, drop=True):
    g.mouse.move(*spot_(g, *a))
    g.mouse.down()
    g.mouse.move(*spot_(g, *b), steps=8)
    if drop:
        g.mouse.up()


def by_name(prs, n, name):
    return next(x for x in prs.slides[n].shapes if x.name == name)


def test_in_the_browser_move_type_chinese_table_and_slides(page):
    g = page
    drag(g, (150, 425), (147, 520), drop=False)
    assert g.locator(".gd i").count() >= 1, "a guide is shown where it snaps"
    g.mouse.up()
    s = by_name(g.prs(), 0, "from")
    assert (s.left, s.top) == (100 * PX, 495 * PX), "3 units off the edge of the box above: it takes the edge"
    g.mouse.click(*spot_(g, 250, 165))
    assert g.locator(".tb[aria-label='加粗']").get_attribute("aria-pressed") == "true" and g.locator(".sz").input_value() == "16", "the bar says how the words look"
    g.wait_for_timeout(500)
    # typing, half a word on the way
    g.mouse.dblclick(*spot_(g, 250, 165))
    g.wait_for_function("!!SX.typing")
    g.keyboard.press("End")
    ime = g.context.new_cdp_session(g)
    ime.send("Input.imeSetComposition", {"text": "ni hao", "selectionStart": 6, "selectionEnd": 6})
    g.keyboard.press("Escape")                              # leaves the word, not the box
    n = g.evaluate("ed.m.now")
    ime.send("Input.imeSetComposition", {"text": "ni hao", "selectionStart": 6, "selectionEnd": 6})
    ime.send("Input.insertText", {"text": "你好"})
    assert g.evaluate("ed.m.now") == n, "nothing is saved while a word is half written"
    g.keyboard.press("Escape")
    got = runs(by_name(g.prs(), 0, "words"))
    assert "".join(r[0] for r in got).endswith("台设备你好") and got[0] == ("第一阶段：", True, 16, "C00000", "30") and got[-1][1:] == (False, 16, "333333", "30")
    g.keyboard.press("Control+z")
    assert by_name(g.prs(), 0, "words").text_frame.text == "第一阶段：准备 3 台设备"
    # everything marked and typed over keeps the look
    g.mouse.dblclick(*spot_(g, 250, 165))
    g.wait_for_function("!!SX.typing")
    g.keyboard.press("Control+a")
    g.keyboard.type("new")
    g.keyboard.press("Escape")
    assert runs(by_name(g.prs(), 0, "words")) == [("new", True, 16, "C00000", "30")]
    # undo by the button while typing takes back the typing, not the step before
    g.mouse.dblclick(*spot_(g, 120, 165))
    g.wait_for_function("!!SX.typing")
    g.keyboard.type("half")
    g.locator("#top button[aria-label^='撤销']").click()
    assert by_name(g.prs(), 0, "words").text_frame.text == "new" and g.evaluate("!SX.typing")
    # a cell, Tab, a row
    g.locator(".th").nth(1).click()
    g.idle()
    g.mouse.click(*spot_(g, 400, 120))
    g.wait_for_timeout(500)
    g.mouse.click(*spot_(g, 400, 120))
    g.wait_for_function("!!SX.typing")
    g.keyboard.type("改了")
    g.keyboard.press("Tab")
    g.keyboard.type("下一格")
    g.keyboard.press("Escape")
    g.idle()
    g.locator(".tb", has_text="行列").click()
    g.locator(".mi", has_text="下面加一行").click()
    t = next(x for x in g.prs().slides[1].shapes if x.has_table).table
    assert [c.text for c in t.rows[0].cells] == ["r0c0", "r0c1改了", "r0c2下一格"] or [c.text for c in t.rows[0].cells] == ["r0c0", "改了", "下一格"]
    assert len(t.rows) == 5
    # slides by hand
    ids = [s.slide_id for s in g.prs().slides]
    a, b = (g.locator(".th").nth(i).bounding_box() for i in (0, 2))
    g.mouse.move(a["x"] + 60, a["y"] + 30)
    g.mouse.down()
    g.mouse.move(b["x"] + 60, b["y"] + b["height"] - 6, steps=8)
    g.mouse.up()
    assert [s.slide_id for s in g.prs().slides] == [ids[1], ids[2], ids[0], ids[3]]
    g.keyboard.press("Control+z")
    assert [s.slide_id for s in g.prs().slides] == ids


def test_in_the_browser_a_shape_in_a_turned_group_stays_under_the_mouse(page):
    g = page
    g.mouse.click(*spot_(g, 720, 260))
    g.wait_for_timeout(500)
    g.mouse.click(*spot_(g, 720, 260))
    assert g.evaluate("[SX.into !== null, SX.sel.length]") == [True, 1], "the first click takes the group, the second what is in it"
    hull = lambda: g.evaluate("SX.hull(SX.chosen()[0])")      # noqa: E731
    was = hull()
    drag(g, (720, 260), (800, 300))
    g.idle()
    now = hull()
    assert [round(now[k] - was[k]) for k in "xyrb"] == [80, 40, 80, 40], "drawn again from the file it stands where it was let go"
