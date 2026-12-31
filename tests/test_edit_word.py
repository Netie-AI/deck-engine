"""The document editor: every step changes what it is about in the XML and nothing else, and what the page shows is what the file has."""
import io
import random
import re
import shutil
import subprocess
import time
import zipfile

import pytest
import word_docs as W
from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient
from lxml import etree

from deck_engine.studio import edit
from deck_engine.studio.edit import router, word, word_steps
from deck_engine.studio.edit import word_flat as F
from deck_engine.studio.edit import word_view as V

NS = F.NS


class File:
    """A document on disk that takes steps, with the helpers the tests ask it things with."""

    def __init__(self, tmp, blob):
        self.f = tmp / "t.docx"
        self.f.write_bytes(blob)
        self.first = self.parts()

    def step(self, **s):
        blob, say = word_steps.apply(self.f, s)
        self.f.write_bytes(blob)
        assert " | " in say
        return say

    def parts(self):
        with zipfile.ZipFile(self.f) as z:
            return {n: z.read(n) for n in z.namelist()}

    def xml(self, part="word/document.xml"):
        return etree.fromstring(self.parts()[part])

    def ps(self):
        return F.paragraphs(self.xml().find(F.q("w:body")))

    def texts(self):
        return [F.text_of(p) for p in self.ps()]

    def find(self, words):
        return next(i for i, t in enumerate(self.texts()) if words in t)

    def p(self, words):
        return self.ps()[self.find(words)]

    def view(self):
        return word.view(self.f, {})

    def only(self, *changed):
        """The parts that are not named are the same byte for byte."""
        now = self.parts()
        assert set(self.first) <= set(now)
        assert {n for n in now if now[n] != self.first.get(n)} == set(changed)

    def valid(self):
        Document(str(self.f))
        root = self.xml()
        for tc in root.iter(F.TC):
            assert tc[-1].tag == F.P, "a cell ends with a paragraph"
        begin = len(root.xpath("//w:fldChar[@w:fldCharType='begin']", namespaces=NS))
        assert begin == len(root.xpath("//w:fldChar[@w:fldCharType='end']", namespaces=NS)), "fields stay whole"
        for x in root.xpath("//w:rPr|//w:pPr|//w:tcPr", namespaces=NS):
            order = F.ORDERS[x.tag]
            got = [order.index(etree.QName(c).localname) for c in x if etree.QName(c).localname in order]
            assert got == sorted(got) and len(set(got)) == len(got), "properties in the order of the schema, each once"


@pytest.fixture(scope="module")
def blob():
    return W.rich()


@pytest.fixture
def doc(tmp_path, blob):
    return File(tmp_path, blob)


def shown(view):
    """The page's text of every paragraph, read from the HTML the way the page reads it."""
    out = []
    for b in view["blocks"]:
        root = _html(b["h"])
        out += [_text(p) for p in root.iter("p") if p.get("data-p") is not None]
    return out


def _html(h):
    from lxml import html
    return html.fragment_fromstring(h, create_parent="div")


def _text(n):
    s = n.text or ""
    for c in n:
        if c.get("data-z") is None and c.get("class") != "e":
            s += chr(int(c.get("data-c"))) if c.get("data-c") else _text(c)
        s += c.tail or ""
    return s.replace("\u200b", "")


# ---------------------------------------------------------------- the view

def test_the_page_shows_every_paragraph_of_the_file_with_the_same_text(doc):
    assert shown(doc.view()) == doc.texts()


def test_what_the_view_works_out(doc):
    v = doc.view()
    h = "".join(b["h"] for b in v["blocks"])
    assert [m for m in re.findall(r'data-n="([^"]+)"', h)] == ["1.", "2.", "\u2022", "3."]
    assert 'rowspan="2"' in h and 'colspan="2"' in h and "<td hidden>" in h
    assert "<mfrac>" in h and "文本框里的字" in h and "删的话" in h and 'data-cm="0"' in h
    assert v["order"] == ["f1"] and "示例脚注" in v["notes"]["f1"]
    foot = next(x for k, x in v["hf"].items() if "footer" in k)
    assert 'data-f="PAGE"' in foot and 'data-f="NUMPAGES"' in foot
    assert [(r["kind"], r["text"]) for r in v["revs"]] == [("ins", "，加的话"), ("del", "，删的话")]
    assert v["comments"][0]["text"] == "这里再核一下" and v["track"] is False


def test_what_cannot_be_drawn_is_named_not_missing(tmp_path):
    d = Document()
    p = d.add_paragraph("前")
    p._p.append(etree.fromstring(f'<w:r {W.W}><w:object><o:OLEObject xmlns:o="urn:schemas-microsoft-com:office:office" ProgID="x"/></w:object></w:r>'))
    b = io.BytesIO()
    d.save(b)
    v = File(tmp_path, b.getvalue()).view()
    assert v["odd"] and 'class="odd"' in v["blocks"][0]["h"]


@pytest.mark.parametrize("n,fmt,want", [(3, "decimal", "3"), (28, "lowerLetter", "bb"), (14, "lowerRoman", "xiv"), (12, "chineseCounting", "十二"), (105, "chineseCounting", "一百零五"), (20, "chineseCounting", "二十"),
                                        (3, "chineseLegalSimplified", "叁"), (2, "decimalEnclosedCircle", "②"), (4, "decimalZero", "04"), (2, "ideographTraditional", "乙")])
def test_numbers_of_lists(n, fmt, want):
    assert V.number(n, fmt) == want


# ---------------------------------------------------------------- one test per kind of step

def test_typing_touches_one_run_of_one_part(doc):
    i = doc.find("占计划的")
    was, before = doc.texts()[i], [etree.tostring(p) for p in doc.ps()]
    doc.step(do="text", p=i, was=was, ops=[[5, 0, "了"], [6, 2, ""], [6, 0, "13"]])
    after = [etree.tostring(p) for p in doc.ps()]
    assert [k for k, (a, b) in enumerate(zip(before, after)) if a != b] == [i]
    t = was[:5] + "了" + was[5:]
    assert doc.texts()[i] == t[:6] + "13" + t[8:]
    doc.only("word/document.xml")
    doc.valid()


def test_a_page_that_shows_something_else_changes_nothing(doc):
    with pytest.raises(edit.EditError):
        doc.step(do="text", p=3, was="not this", ops=[[0, 0, "x"]])
    doc.only()


def test_an_emoji_counts_two_as_in_the_page(doc):
    i = doc.find("last page")
    t = doc.texts()[i]
    at = len(t[:t.index("😀")].encode("utf-16-le")) // 2 + 2
    doc.step(do="text", p=i, ops=[[at, 0, "好"]])
    assert "😀好" in doc.texts()[i]
    doc.step(do="text", p=i, ops=[[at - 2, 2, ""]])
    assert "😀" not in doc.texts()[i] and "好" in doc.texts()[i]


def test_typing_over_text_takes_its_format_and_beside_a_field_stays_outside(doc):
    i = doc.find("12 个")
    a = doc.texts()[i].index("12")
    doc.step(do="text", p=i, ops=[[a, 2, "15"]])
    r = next(r for r in doc.ps()[i].iter(F.R) if "15" in "".join(r.itertext()))
    assert r.find(f"{F.RPR}/{F.q('w:b')}") is not None
    i = doc.find("2026-12-31")
    t = doc.texts()[i]
    e = t.index("2026-12-31") + 10
    doc.step(do="text", p=i, ops=[[e, 0, "X"]])
    x = next(x for x in F.pieces(doc.ps()[i]) if "X" in x.text)
    assert x.field is None and doc.texts()[i] == t[:e] + "X" + t[e:]
    doc.valid()


def test_a_field_whose_result_is_deleted_goes_and_the_bookmark_stays(doc):
    i = doc.find("2026-12-31")
    a = doc.texts()[i].index("2026-12-31")
    doc.step(do="text", p=i, ops=[[a, 10, ""]])
    p = doc.ps()[i]
    assert not p.xpath(".//w:fldChar|.//w:instrText", namespaces=NS) and p.xpath("w:bookmarkStart|w:bookmarkEnd", namespaces=NS)


def test_typing_in_a_content_control_stays_in_it(doc):
    i = doc.find("示例一")
    doc.step(do="text", p=i, ops=[[doc.texts()[i].index("示例一") + 3, 0, "号"]])
    s = doc.ps()[i].find(F.SDT)
    assert "".join(s.find(F.SDTC).itertext()) == "示例一号" and s.find(f"{F.q('w:sdtPr')}/{F.q('w:id')}").get(F.VAL) == "77"


def test_enter_and_join_give_back_the_same_text(doc):
    i = doc.find("占计划的")
    was = doc.texts()
    doc.step(do="split", p=i, at=7, was=was[i])
    now = doc.texts()
    assert now[i:i + 2] == [was[i][:7], was[i][7:]] and len(now) == len(was) + 1
    doc.valid()
    doc.step(**{"do": "del", "a": [i, 7], "b": [i + 1, 0]})
    assert doc.texts() == was
    doc.valid()


def test_enter_behind_a_heading_starts_normal_text_and_before_it_keeps_the_heading(doc):
    i = doc.find("一、进展")
    i = doc.texts().index("一、进展", i + 1)
    doc.step(do="split", p=i, at=4)
    assert V._val(doc.ps()[i].find(F.PPR), "pStyle") == "Heading1" and doc.ps()[i + 1].find(f"{F.PPR}/{F.q('w:pStyle')}") is None
    keep = etree.tostring(doc.ps()[i])
    doc.step(do="split", p=i, at=0)
    assert doc.texts()[i] == "" and etree.tostring(doc.ps()[i + 1]) == keep


def test_a_section_keeps_its_settings_when_its_last_paragraph_is_split_or_deleted(tmp_path):
    d = Document()
    d.add_paragraph("一")
    d.add_paragraph("二二")
    d.add_section()
    d.add_paragraph("三")
    b = io.BytesIO()
    d.save(b)
    f = File(tmp_path, b.getvalue())
    i = next(k for k, p in enumerate(f.ps()) if p.find(f"{F.PPR}/{F.SECT}") is not None)
    f.step(do="split", p=i, at=0)
    f.step(**{"do": "del", "a": [0, 0], "b": [len(f.ps()) - 1, 1]})
    assert len(f.xml().xpath("//w:sectPr", namespaces=NS)) == 2
    f.valid()


def test_deleting_over_a_table_takes_it_and_inside_a_table_only_the_text(doc):
    a, b = doc.find("合计"), doc.find("66")
    doc.step(**{"do": "del", "a": [a, 0], "b": [b, 2]})
    assert len(doc.xml().xpath("//w:tbl", namespaces=NS)) == 1 and len(doc.xml().xpath("//w:tc", namespaces=NS)) == 15
    h, e = doc.texts().index("二、数据", 3), doc.find("公式")
    doc.step(**{"do": "del", "a": [h, 1], "b": [e, 2], "ins": "新"})
    assert not doc.xml().xpath("//w:tbl", namespaces=NS) and doc.texts()[h].startswith("二新")
    doc.valid()


def test_format_of_letters_keeps_the_other_properties(doc):
    i = doc.find("站点，累计")
    t = doc.texts()[i]
    a = t.index("站点")
    doc.step(do="mark", r=[[i, a, a + 2]], set={"b": True, "size": 14, "hi": "yellow", "font": "黑体", "u": True})
    r = next(r for r in doc.ps()[i].iter(F.R) if "".join(r.itertext()) == "站点")
    pr = r.find(F.RPR)
    assert pr.find(F.q("w:color")).get(F.VAL) == "C00000" and pr.find(F.q("w:sz")).get(F.VAL) == "28" and pr.find(F.q("w:rFonts")).get(F.q("w:eastAsia")) == "黑体"
    assert doc.texts()[i] == t
    doc.valid()
    doc.step(do="mark", r=[[i, 0, len(t)]], set={"clear": True})
    assert not doc.ps()[i].xpath(".//w:rPr/*", namespaces=NS)


def test_paragraph_format_and_lists(doc):
    i = doc.find("书签")
    doc.step(do="para", ps=[i], set={"align": "center", "line": 1.5, "before": 12})
    pr = doc.ps()[i].find(F.PPR)
    assert pr.find(F.q("w:jc")).get(F.VAL) == "center" and pr.find(F.q("w:spacing")).get(F.q("w:line")) == "360"
    doc.step(do="para", ps=[i, i + 1], set={"list": "number"})
    v = doc.view()
    ns = re.findall(r'data-p="(\d+)"[^>]* data-n="([^"]+)"', "".join(b["h"] for b in v["blocks"]))
    assert dict(ns)[str(i)] == "1." or (str(i), "1.") in ns
    doc.step(do="para", ps=[i + 1], set={"level": 1})
    assert doc.ps()[i + 1].find(f"{F.PPR}/{F.q('w:numPr')}/{F.q('w:ilvl')}").get(F.VAL) == "1"
    doc.step(do="para", ps=[i, i + 1], set={"list": "none"})
    assert doc.ps()[i].find(f"{F.PPR}/{F.q('w:numPr')}") is None
    n0, n1 = etree.fromstring(doc.first["word/numbering.xml"]), doc.xml("word/numbering.xml")
    old, new = [etree.tostring(x) for x in n0], [etree.tostring(x) for x in n1]
    assert set(old) <= set(new), "the lists of the file are only added to"
    assert [x.tag for x in n1] == sorted((x.tag for x in n1), key=lambda t: ["abstractNum", "num", "numIdMacAtCleanup"].index(etree.QName(t).localname))
    doc.only("word/document.xml", "word/numbering.xml")
    doc.valid()


def test_a_heading_style_is_made_when_the_file_has_none(tmp_path):
    d = Document()
    for s in [s for s in d.styles if s.name.lower() == "heading 2"]:
        s.element.getparent().remove(s.element)
    d.add_paragraph("标题")
    b = io.BytesIO()
    d.save(b)
    f = File(tmp_path, b.getvalue())
    f.step(do="para", ps=[0], set={"style": "heading 2"})
    assert 'data-l="2"' in f.view()["blocks"][0]["h"] and Document(str(f.f)).paragraphs[0].style.name == "Heading 2"


def cells(f):
    return [[c.text for c in r.cells] for r in Document(str(f.f)).tables[0].rows]


def test_rows_columns_and_merged_cells(doc):
    g = cells(doc)
    doc.step(do="table", p=doc.find("东区"), op="below")
    now = cells(doc)
    assert now[2][:3] == ["", "", ""] and now[2][3] == now[1][3], "the merged cell goes on through the new row"
    doc.step(do="table", p=doc.find("东区"), op="right")
    assert [len(r) for r in cells(doc)] == [5] * 5
    doc.valid()
    w = [int(x.get(F.q("w:w"))) for x in doc.xml().iter(F.q("w:gridCol"))]
    assert abs(sum(w) - sum(int(x.get(F.q("w:w"))) for x in etree.fromstring(doc.first["word/document.xml"]).iter(F.q("w:gridCol")))) < 10
    doc.step(do="table", p=doc.texts().index("计划"), op="left")
    i = doc.texts().index("计划") - 1
    doc.step(do="table", p=i, op="coldel")
    i = next(k for k, p in enumerate(doc.ps()) if p.getparent().tag == F.TC and doc.texts()[k] == "" and doc.texts()[k - 1] == "区域")
    doc.step(do="table", p=i, op="coldel")
    doc.step(do="table", p=doc.find("西区") - 3, op="rowdel")
    assert cells(doc) == g
    doc.step(do="table", p=doc.find("东区"), op="rowdel")
    assert cells(doc)[1][3] == "", "the first row of a merged cell went: the rest is a cell of its own"
    doc.valid()


def test_merge_split_width_fill_and_delete(doc):
    t = doc.texts()
    doc.step(do="table", p=t.index("40"), q=t.index("35"), op="merge")
    d = cells(doc)
    assert d[1][1] == d[1][2] == d[2][1] == d[2][2] and set(d[1][1].split("\n")) == {"40", "31", "50", "35"}
    doc.valid()
    doc.step(do="table", p=doc.texts().index("40"), op="unmerge")
    assert cells(doc)[2][2] == "" and cells(doc)[1][1] != cells(doc)[1][2]
    doc.step(do="table", p=doc.texts().index("区域"), op="width", cols=[50, 60, 70, 80])
    assert [x.get(F.q("w:w")) for x in doc.xml().iter(F.q("w:gridCol"))] == ["1000", "1200", "1400", "1600"]
    doc.step(do="table", p=doc.texts().index("区域"), op="fill", color="#ddebf7")
    assert doc.xml().xpath("//w:tc/w:tcPr/w:shd/@w:fill", namespaces=NS) == ["DDEBF7"]
    doc.valid()
    doc.step(do="table", p=doc.texts().index("区域"), op="del")
    assert not doc.xml().xpath("//w:tbl", namespaces=NS)
    doc.valid()


def test_a_new_table_a_picture_a_link_and_a_page_break(doc):
    import base64
    i = doc.find("负责人")
    doc.step(do="newtable", p=i, rows=2, cols=3)
    assert doc.ps()[i + 1].getparent().tag == F.TC
    pic = "data:image/png;base64," + base64.b64encode(W.png((0, 90, 200), (1600, 400))).decode()
    n = len(doc.texts()[i])
    doc.step(do="pic", p=i, at=n, data=pic, alt="蓝色")
    d = doc.ps()[i].find(f".//{F.q('wp:extent')}")
    assert int(d.get("cx")) <= 15.41 * 360000 and abs(int(d.get("cx")) / int(d.get("cy")) - 4) < .01
    doc.step(do="picset", p=i, at=n, w=100)
    assert doc.ps()[i].find(f".//{F.q('wp:extent')}").get("cx") == str(100 * 12700)
    doc.step(do="picset", p=i, at=n, data="data:image/png;base64," + base64.b64encode(W.png((1, 1, 1), (100, 100))).decode())
    e = doc.ps()[i].find(f".//{F.q('wp:extent')}")
    assert e.get("cx") == e.get("cy")
    doc.step(do="link", p=i, a=0, b=3, url="example.com/a?b=1&c=2")
    rels = doc.parts()["word/_rels/document.xml.rels"].decode()
    assert "https://example.com/a?b=1&amp;c=2" in rels and doc.ps()[i].find(F.LINK) is not None
    with pytest.raises(edit.EditError):
        doc.step(do="link", p=i, a=0, b=3, url="javascript:alert(1)")
    doc.step(do="link", p=i, a=0, b=3, url="")
    assert doc.ps()[i].find(F.LINK) is None
    doc.step(do="break", p=i, at=2)
    assert doc.texts()[i].endswith("\f") and 'data-pa' in "".join(b["h"] for b in doc.view()["blocks"] if f'data-p="{i}"' in b["h"])
    doc.valid()
    assert len(Document(str(doc.f)).inline_shapes) >= 2


def test_replace_everywhere_keeps_the_format(doc):
    n = sum(t.count("周报") for t in doc.texts())
    assert f"{n} 处" in doc.step(do="replace", find="周报", to="月报")
    assert not any("周报" in t for t in doc.texts())
    i = doc.find("86 个")
    doc.step(do="replace", find="86 个", to="90 个")
    r = next(r for r in doc.ps()[i].iter(F.R) if "90" in "".join(r.itertext()))
    assert r.find(f"{F.RPR}/{F.q('w:i')}") is not None
    with pytest.raises(edit.EditError):
        doc.step(do="replace", find="没有这个词", to="x")


def test_paste_takes_the_styles_of_the_document(doc):
    i = doc.find("负责人")
    was = doc.texts()[i]
    doc.step(do="paste", at=[i, 4], blocks=[{"runs": [{"t": "头"}]}, {"h": 2, "runs": [{"t": "小标题"}]}, {"li": "bullet", "lv": 0, "runs": [{"t": "一点 "}, {"t": "重", "b": True}]},
                                            {"rows": [[{"t": "a", "b": True}, {"t": "b"}], [{"t": "1"}, {"t": "2"}]]}, {"runs": [{"t": "尾", "href": "https://example.com"}]}])
    t = doc.texts()
    assert t[i] == was[:4] + "头" and t[i + 1] == "小标题" and t[i + 2] == "一点 重" and t[i + 3:i + 7] == ["a", "b", "1", "2"]
    assert doc.p("小标题").find(f"{F.PPR}/{F.q('w:pStyle')}").get(F.VAL) == "Heading2" and ("尾" + was[4:]) in t
    doc.valid()


# ---------------------------------------------------------------- tracked changes and comments

def test_with_tracking_on_typing_is_written_as_changes_and_both_ways_out_work(tmp_path):
    f = File(tmp_path, W.rich(track=True))
    keep = f.f.read_bytes()

    def work():
        i = f.find("占计划的")
        f.step(do="text", p=i, who="示例", ops=[[0, 2, ""], [0, 0, "上周"]])
        f.step(do="mark", r=[[i, 2, 4]], set={"b": True}, who="示例")
        f.step(do="split", p=i, at=4, who="示例")
        j = f.find("第二件事")
        f.step(**{"do": "del", "a": [j, 1], "b": [j + 1, 2], "who": "示例"})
        f.valid()
        return i
    base = f.texts()
    i = work()
    p = f.ps()[i]
    assert "".join(t.text for t in p.iter(F.DELTEXT)) == "本周" and p.find(F.INS).get(F.q("w:author")) == "示例"
    assert f.view()["track"] and any(r["kind"] == "fmt" for r in f.view()["revs"])
    f.step(do="rev", n="all", ok=False)
    now = f.texts()
    assert [t for t in now if "计划的" in t] == [t for t in base if "计划的" in t] and len(now) == len(base) and "原来的话，删的话，后面的话" in now
    assert not f.view()["revs"]
    f.valid()
    f.f.write_bytes(keep)
    i = work()
    f.step(do="rev", n="all", ok=True)
    now = f.texts()
    assert now[i] == "上周完成" and "第的一点" in now and "原来的话，加的话，后面的话" in now
    assert not f.view()["revs"] and not f.xml().xpath("//w:ins|//w:del|//w:rPrChange", namespaces=NS)
    f.valid()


def test_one_change_is_taken_or_not(doc):
    doc.step(do="rev", n=1, ok=True)
    assert [r["kind"] for r in doc.view()["revs"]] == ["ins"] and "原来的话，加的话，后面的话" in doc.texts()
    doc.step(do="rev", n=0, ok=False)
    assert "原来的话，后面的话" in doc.texts()


def test_a_comment_is_added_and_deleted(doc):
    i = doc.find("占计划的")
    doc.step(do="comment", a=[i, 2], b=[i, 6], text="请核对", who="示例")
    v = doc.view()
    assert [c["text"] for c in v["comments"]] == ["这里再核一下", "请核对"]
    d = Document(str(doc.f))
    assert [c.text for c in d.comments] == ["这里再核一下", "请核对"]
    doc.step(do="comment", gone="1")
    assert len(doc.view()["comments"]) == 1 and not doc.ps()[i].xpath(".//w:commentReference|.//w:commentRangeStart", namespaces=NS)
    doc.valid()


def test_tracking_goes_on_at_the_right_place(doc):
    doc.step(do="track", on=True)
    s = [etree.QName(c).localname for c in doc.xml("word/settings.xml")]
    i = s.index("trackRevisions")
    assert all(x in word_steps.BEFORE_TRACK for x in s[:i]) and not any(x in word_steps.BEFORE_TRACK for x in s[i + 1:])
    doc.only("word/document.xml", "word/settings.xml") if doc.parts()["word/document.xml"] != doc.first["word/document.xml"] else doc.only("word/settings.xml")
    doc.step(do="track", on=False)
    assert not doc.view()["track"]


# ---------------------------------------------------------------- new wording, headers, several at once

def test_new_wording_keeps_bold_links_and_notes(doc):
    i = doc.find("见脚注")
    t = doc.texts()[i]
    doc.step(do="retext", p=i, was=t, now="书签里的文字，日期 2026-12-31，请见脚注。")
    assert F.OBJ in doc.texts()[i] and doc.texts()[i].replace(F.OBJ, "") == "书签里的文字，日期 2026-12-31，请见脚注。"
    assert doc.ps()[i].xpath(".//w:fldChar", namespaces=NS)
    i = doc.find("12 个")
    doc.step(do="retext", p=i, now=doc.texts()[i].replace("本周完成", "本周一共完成"))
    b = [r for r in doc.ps()[i].iter(F.R) if r.find(f"{F.RPR}/{F.q('w:b')}") is not None]
    assert ["".join(r.itertext()) for r in b] == ["12 个"]


def test_the_header_is_changed_in_its_own_part(doc):
    name = next(n for n in doc.view()["hf"] if "header" in n)
    got = word.view(doc.f, {"part": name})
    assert got["ps"][0]["text"] == "项目周报 Weekly report"
    doc.step(do="retext", part=name, p=0, now="项目月报 Monthly report")
    assert "Monthly" in doc.view()["hf"][name]
    doc.only(name)
    with pytest.raises(edit.EditError):
        doc.step(do="retext", part="word/styles.xml", p=0, now="x")


def test_several_steps_are_one_and_none_is_written_when_one_fails(doc):
    i = doc.find("负责人")
    with pytest.raises(edit.EditError):
        doc.step(do="many", steps=[{"do": "text", "p": i, "ops": [[0, 0, "A"]]}, {"do": "text", "p": 9999, "ops": [[0, 0, "B"]]}])
    doc.only()
    doc.step(do="many", steps=[{"do": "text", "p": i, "ops": [[0, 0, "A"]]}, {"do": "text", "p": i, "ops": [[1, 0, "B"]]}])
    assert doc.texts()[i].startswith("AB")


# ---------------------------------------------------------------- random work against a plain model

LETTERS = "字词句段落abc XYZ 12，。&<>😀"


@pytest.mark.parametrize("track", [False, True])
def test_two_hundred_random_changes_and_the_file_says_what_a_plain_list_says(tmp_path, track):
    f = File(tmp_path, W.rich(track))
    rnd, u16 = random.Random(7), lambda s: len(s.encode("utf-16-le")) // 2
    model, n = f.texts(), 0
    keep = {k: v for k, v in f.first.items() if k not in ("word/document.xml", "word/numbering.xml", "[Content_Types].xml", "word/_rels/document.xml.rels")}
    while n < 200:
        ps = f.ps()
        i = rnd.randrange(len(model))
        t, k = model[i], rnd.random()
        a = rnd.randint(0, len(t))
        if k < .45:
            b = min(len(t), a + rnd.randint(0, 5))
            new = "".join(rnd.choice(LETTERS) for _ in range(rnd.randint(0, 8)))
            f.step(do="text", p=i, was=t, ops=[[u16(t[:a]), u16(t[a:b]), new]])
            model[i] = t[:a] + new + t[b:]
        elif k < .6:
            f.step(do="split", p=i, at=u16(t[:a]))
            model[i:i + 1] = [t[:a], t[a:]]
        elif k < .75 and not track:
            if i + 1 >= len(model) or ps[i].getnext() is not ps[i + 1]:
                continue
            f.step(**{"do": "del", "a": [i, u16(t)], "b": [i + 1, 0]})
            model[i:i + 2] = [t + model[i + 1]]
        elif k < .9:
            f.step(do="mark", r=[[i, 0, u16(t[:a])]], set={rnd.choice("bius"): rnd.random() < .6})
        else:
            f.step(do="para", ps=[i], set=rnd.choice([{"list": "bullet"}, {"list": "none"}, {"level": 1}, {"align": "center"}, {"style": "heading 2"}, {"style": "Normal"}]))
        n += 1
        if n % 20 == 0:
            assert f.texts() == model
    assert f.texts() == model == shown(f.view())
    f.valid()
    now = f.parts()
    assert all(now[k] == v for k, v in keep.items())
    if shutil.which("soffice"):
        subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/lo", "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path), str(f.f)], capture_output=True, timeout=120)
        assert (tmp_path / "t.pdf").stat().st_size > 5000


# ---------------------------------------------------------------- the shell

@pytest.fixture
def web(tmp_path):
    app = FastAPI()
    (tmp_path / "static").mkdir()
    app.include_router(router.build(lambda: tmp_path, tmp_path / "static"))
    c = TestClient(app)
    c.store = tmp_path
    return c


def test_open_change_undo_and_pictures_over_http(web, blob):
    m = web.post("/api/edit?filename=a.docx", content=blob).json()
    v = web.get(f"/api/edit/{m['id']}/view").json()
    src = re.search(r'src="media/([^"]+)"', "".join(b["h"] for b in v["blocks"]))[1]
    r = web.get(f"/api/edit/{m['id']}/media/{src}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert web.get(f"/api/edit/{m['id']}/media/word/document.xml").status_code == 404
    m = web.post(f"/api/edit/{m['id']}/step", json={"at": 0, "step": {"do": "text", "p": 0, "ops": [[0, 0, "新"]]}}).json()
    assert m["undo"].startswith("输入 新")
    web.post(f"/api/edit/{m['id']}/go/0")
    assert web.get(f"/api/edit/{m['id']}/file").content == blob


def test_an_old_doc_or_a_locked_file_says_so(web):
    r = web.post("/api/edit?filename=a.docx", content=b"\xd0\xcf\x11\xe0" + b"0" * 600)
    assert r.status_code == 422 and ".doc" in r.json()["detail"]["error"]


def test_eighty_pages_open_and_take_a_letter_quickly(tmp_path):
    f = tmp_path / "long.docx"
    f.write_bytes(W.long())
    t = time.perf_counter()
    word.view(f, {})
    seen = time.perf_counter() - t
    t = time.perf_counter()
    word_steps.apply(f, {"do": "text", "p": 900, "ops": [[0, 0, "快"]]})
    done = time.perf_counter() - t
    assert seen < 3 and done < .8, (seen, done)


# ---------------------------------------------------------------- AI: figures are held, nothing is written before he says so

@pytest.mark.parametrize("was,now,bad,note", [
    ("本周完成 12 个站点，占 71.7%", "本周完成了 12 个站点（71.7%）", False, False),
    ("本周完成 12 个站点", "本周完成 13 个站点", True, False),
    ("本周完成 3 个站点", "本周完成五个站点", True, False),
    ("本周完成 3 个站点", "本周完成三个站点", False, False),
    ("收入 1.2 亿元", "Revenue of 120 million yuan", False, False),
    ("收入 1.2 亿元", "Revenue of 12 million yuan", True, False),
    ("2026年12月31日前", "by 31 December 2026", False, False),
    ("2026年12月31日前", "by 30 December 2026", True, False),
    ("计划 40 个，完成 31 个", "计划 31 个，完成 40 个", False, True),
    ("计划 40 个，完成 31 个", "计划 40 个", False, True),
    ("Two sites are late", "Three sites are late", True, False),
])
def test_a_changed_figure_stops_a_line_and_a_missing_one_is_pointed_out(was, now, bad, note):
    from deck_engine.studio.edit import word_ai
    b, n = word_ai.judge(was, now)
    assert (bool(b), bool(n)) == (bad, note)


def test_a_wish_becomes_steps_that_keep_notes_and_bold(doc):
    from deck_engine.studio.edit import word_ai
    i, j = doc.find("占计划的"), doc.find("见脚注")
    seen = {}

    def model(prompt):
        seen["p"] = prompt
        return {"lines": {"1": "本周做完 12 个 站点，累计 86 个，占计划的 71.7%。", "2": "书签里的字，日期 2027-12-31，见脚注[[1]]。"}}
    r = word_ai.say(doc.f, {"wish": "更口语", "a": [i, 0], "b": [j, len(doc.texts()[j])]}, model)
    assert "[[1]]" in seen["p"] and "WISH: 更口语" in seen["p"]
    assert [bool(c["bad"]) for c in r["changes"]] == [False, True]
    doc.only()
    doc.step(do="many", steps=[r["changes"][0]["step"]])
    assert doc.texts()[i].startswith("本周做完 12 个")
    b = [r for r in doc.ps()[i].iter(F.R) if r.find(f"{F.RPR}/{F.q('w:b')}") is not None]
    assert "12 个" in "".join(b[0].itertext())
    r = word_ai.say(doc.f, {"wish": "翻成英文", "a": [j, 0], "b": [j, len(doc.texts()[j])]}, lambda p: {"lines": {"1": "Words in a bookmark, date 2026-12-31, see note[[1]]."}})
    doc.step(do="many", steps=[c["step"] for c in r["changes"]])
    assert doc.texts()[j] == f"Words in a bookmark, date 2026-12-31, see note{F.OBJ}."
    doc.valid()


def test_a_table_out_of_text_and_more_text_and_a_question(doc):
    from deck_engine.studio.edit import word_ai
    i = doc.find("占计划的")
    sel = {"wish": "整理成表格", "a": [i, 0], "b": [i, len(doc.texts()[i])]}
    r = word_ai.say(doc.f, sel, lambda p: {"rows": [["项目", "数"], ["本周完成", "12 个"], ["累计", "86 个"], ["占计划", "71.7%"]]})
    doc.step(do="many", steps=r["steps"])
    assert doc.texts()[i:i + 4] == ["项目", "数", "本周完成", "12 个"]
    doc.valid()
    r = word_ai.say(doc.f, sel | {"b": [i, 1]}, lambda p: {"rows": [["a"], ["999"]]})
    assert r["steps"] is None and "999" in r["bad"]
    k = doc.find("负责人")
    r = word_ai.say(doc.f, {"wish": "接着写", "a": [k, 0], "b": [k, 2]}, lambda p: {"add": ["下周继续。", "请大家配合。"]})
    doc.step(do="many", steps=r["steps"])
    assert doc.texts()[k + 1:k + 3] == ["下周继续。", "请大家配合。"]
    assert word_ai.say(doc.f, sel, lambda p: {"ask": "哪一种？", "choices": ["甲", "乙"]}) == {"ask": "哪一种？", "choices": ["甲", "乙"]}


def test_the_whole_document_goes_part_by_part_without_the_contents_table(tmp_path, doc):
    from deck_engine.studio.edit import word_ai
    seen = []
    r = word_ai.say(doc.f, {"wish": "更正式", "from": 0}, lambda p: seen.append(p) or {"lines": {}})
    assert r == {"changes": [], "next": None} and "1. 项目周报" in seen[0] and seen[0].count("一、进展") == 1
    f = File(tmp_path, W.long(6))
    n, at = 0, 0
    while at is not None:
        r = word_ai.say(f.f, {"wish": "x", "from": at}, lambda p: {"lines": {}})
        assert r["next"] is None or r["next"] > at
        at, n = r["next"], n + 1
    assert n > 1


def test_without_a_model_the_editor_says_so(web, blob, monkeypatch):
    from deck_engine.studio.cases import ai
    monkeypatch.setattr(ai, "ready", lambda: (False, "none"))
    m = web.post("/api/edit?filename=a.docx", content=blob).json()
    r = web.post(f"/api/edit/{m['id']}/word/say", json={"wish": "更短", "a": [3, 0], "b": [3, 2]})
    assert r.status_code == 422 and "首页" in r.json()["detail"]["error"]


def test_a_picture_with_text_round_it_is_drawn_in_front_and_counted_once(tmp_path):
    d = Document()
    p = d.add_paragraph("前面的字")
    p.add_run().add_picture(io.BytesIO(W.png()), width=2000000)
    x = p._p.find(f".//{F.q('wp:inline')}")
    x.tag = F.q("wp:anchor")
    x.insert(1, etree.fromstring(f'<wp:wrapSquare xmlns:wp="{NS["wp"]}" wrapText="bothSides"/>'))
    b = io.BytesIO()
    d.save(b)
    f = File(tmp_path, b.getvalue())
    h = f.view()["blocks"][0]["h"]
    assert h.index("<img") < h.index("前面的字") and shown(f.view()) == f.texts() == ["前面的字" + F.OBJ]


def test_automatic_text_is_white_on_a_dark_cell(doc):
    i = doc.texts().index("区域")
    doc.step(do="table", p=i, op="fill", color="#1F4E79")
    doc.step(do="table", p=i + 1, op="fill", color="#FFF2CC")
    v = doc.view()
    h = "".join(b["h"] for b in v["blocks"])
    look = lambda n: v["css"].split("." + re.search(rf'<p data-p="{n}" class="(\w+)', h)[1] + "{")[1].split("}")[0]           # noqa: E731
    assert "color:#fff" in look(i) and "color:#000" in look(i + 1)
