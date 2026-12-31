"""Same mode on a dense page: the model gets cards and columns, limits that end at the next box, and no "ok" over covered text.
The sample is invented (a bakery)."""
from __future__ import annotations

import io
import json
import re

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Pt

from deck_engine.studio import deck_like as D
from deck_engine.studio import same_map as M

PAPER = """面包房夏季计划。
备料：每周一盘点面粉，6 月 5 日前列出 12 种原料的清单。
烤炉：6 月 12 日前调好 2 台烤炉，温差不超过 3 度。
试吃：6 月 19 日前请 20 位客人试吃，记录 20 条意见。
上架：6 月 26 日前上架 4 款新品，每款写好 1 张价签。"""


def _sample() -> bytes:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Pt(960), Pt(540)
    sl = prs.slides.add_slide(prs.slide_layouts[6])

    def box(x, y, w, h, t, z, fill=None):
        s = sl.shapes.add_shape(1, Pt(x), Pt(y), Pt(w), Pt(h)) if fill else sl.shapes.add_textbox(Pt(x), Pt(y), Pt(w), Pt(h))
        if fill:
            s.fill.solid()
            s.fill.fore_color.rgb = RGBColor.from_string(fill)
        f = s.text_frame
        f.word_wrap = True
        f.vertical_anchor = MSO_ANCHOR.TOP
        for i, line in enumerate(t.split("\n")):
            p = f.paragraphs[0] if not i else f.add_paragraph()
            p.alignment = PP_ALIGN.CENTER
            r = p.add_run()
            r.text, r.font.size, r.font.color.rgb = line, Pt(z), RGBColor(0x22, 0x22, 0x22)
    box(40, 20, 800, 40, "花店春季总图", 26)
    box(20, 110, 50, 200, "做法", 14, "DDDDDD")
    box(20, 330, 50, 60, "结果", 14, "DDDDDD")
    for i, (head, a, b, low) in enumerate((("进货与养护", "选花\n每天 5 种", "养护\n每天 2 次", "鲜花不缺货"), ("布置与销售", "橱窗\n每周 1 次", "花束\n每天 9 束", "客人愿意来"))):
        x = 90 + i * 420
        box(x, 100, 400, 220, head, 14, "EEEEEE")
        for k, card in enumerate((a, b)):
            name, line = card.split("\n")
            box(x + 15 + k * 190, 140, 180, 160, name, 14, "FFFFFF")
            box(x + 25 + k * 190, 185, 160, 80, line, 12)
        box(x, 330, 400, 60, low, 14, "F5F5F5")
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


@pytest.fixture(scope="module")
def blob():
    return _sample()


def test_the_page_is_read_as_columns_cards_and_rows(blob):
    page = D.Sample(blob).pages[0]
    by = {x.id: x.was[0] for x in page["slots"]}
    m = page["map"]
    assert [(by[a], by[b]) for a, b in m["cards"]] == [("选花", "每天 5 种"), ("养护", "每天 2 次"), ("橱窗", "每周 1 次"), ("花束", "每天 9 束")]
    assert {by[h]: ([by[i] for i in c["cards"]], [by[i] for i in c["under"]]) for h, c in m["columns"].items()} == {
        "进货与养护": (["选花", "养护"], ["鲜花不缺货"]), "布置与销售": (["橱窗", "花束"], ["客人愿意来"])}
    assert [(by[r], i if i == ["the cards"] else [by[k] for k in i]) for r, i in m["rows"]] == [("做法", ["the cards"]), ("结果", ["鲜花不缺货", "客人愿意来"])]


def test_the_room_of_a_card_name_ends_where_its_lines_start(blob):
    s = D.Sample(blob)
    for a, b in s.pages[0]["map"]["cards"]:
        assert s.slots[a].rect[1] + s.slots[a].room <= s.slots[b].rect[1] + 1
        assert s.slots[a].cap < 24
        assert s.slots[a].cap >= 8          # up to the lines there is room for more than the two characters of the sample


def _model(tamper=None, asked=None):
    """A light model: it does what the question asks and no more."""
    def ask(system, prompt, need):
        if asked is not None:
            asked.append((need, prompt))
        if need == "items":
            return {"items": [{"type": "plan", "text": ln.split(" ", 1)[1], "src": [ln.split(" ")[0]], "when": ""} for ln in prompt.split("\n") if re.match(r"\S+ .*：", ln)]}
        if need == "pages":
            return {"story": "夏季计划", "pages": [{"like": 1, "title": "面包房夏季计划", "point": "四件事六月做完", "facts": ["H1", "H2", "H3", "H4"]}], "asks": []}
        ids = {x["id"]: x for x in map(json.loads, re.findall(r'^\{"id".*\}$', prompt, re.M))}
        slots = {i: [{"look": "a", "text": {"花店春季总图": "面包房夏季计划", "进货与养护": "准备", "布置与销售": "见客人", "鲜花不缺货": "原料齐全", "客人愿意来": "新品上架"}.get(re.sub(r"^\[a\] ?", "", x["was"][0]), "做法"),
                      "src": ["H1"]}] for i, x in ids.items() if x.get("was")}
        cards = dict(zip([json.loads(c)["card"] for c in re.findall(r'^\{"card".*\}$', prompt, re.M)], (
            {"name": "备料", "lines": ["清单 12 种原料"], "src": ["H1"]}, {"name": "烤炉", "lines": ["调好 2 台"], "src": ["H2"]},
            {"name": "试吃", "lines": ["20 位客人"], "src": ["H3"]}, {"name": "上架", "lines": ["4 款新品"], "src": ["H4"]})))
        got = {"slots": slots, "cards": cards, "add": [], "notes": ""}
        return tamper(got) if tamper else got
    return ask


def _run(blob, tamper=None, asked=None):
    return D.write(blob, [("plan.txt", PAPER)], [], "照这一页做面包房夏季计划", _model(tamper, asked), "zh", pages=1)


def test_the_answer_to_a_card_fills_both_boxes(blob):
    asked = []
    r = _run(blob, asked=asked)
    text = [s.text_frame.text for s in Presentation(io.BytesIO(r["pptx"])).slides[0].shapes]
    assert [text[text.index(n) + 1] for n in ("备料", "烤炉", "试吃", "上架")] == ["清单 12 种原料", "调好 2 台", "20 位客人", "4 款新品"]
    q = next(p for n, p in asked if n == "slots")
    assert "How this page hangs together" in q and q.count('{"card"') == 4
    assert r["report"]["over"] == [] and r["report"]["ok"], r["report"]


def test_a_name_over_somebody_elses_lines_goes_back(blob):
    def swap(got):
        k = list(got["cards"])
        got["cards"][k[0]]["name"] = "价签"
        return got
    asked = []
    r = _run(blob, swap, asked)
    again = [p for n, p in asked if n == "slots"][1]
    assert "its lines are not about its name" in again
    assert not r["report"]["ok"] and any("价签" in t for t in r["report"]["open"])


def test_an_empty_card_goes_back_and_is_said(blob):
    def hole(got):
        got["cards"][list(got["cards"])[2]] = {"name": "", "lines": [], "src": []}
        return got
    asked = []
    r = _run(blob, hole, asked)["report"]
    assert "this card is empty" in [p for n, p in asked if n == "slots"][1]
    assert not r["ok"] and any("this card is empty" in t for t in r["open"])


def test_a_row_left_bare_goes_back_and_is_never_ok(blob):
    def bare(got):
        for x in D.Sample(blob).pages[0]["slots"]:
            if x.was[0] in ("鲜花不缺货", "客人愿意来"):
                got["slots"][x.id] = {"drop": True}
        return got
    asked = []
    r = _run(blob, bare, asked)["report"]
    assert "these boxes are empty" in [p for n, p in asked if n == "slots"][1]
    assert not r["ok"] and any("these boxes are empty" in t for t in r["open"])


def test_facts_noted_in_another_language_still_know_their_own_words():
    page = {"map": {"cards": [("a", "b")], "rows": []}, "slots": []}
    slots = {"a": [{"text": "烤炉", "src": ["H1"]}], "b": [{"text": "06-12 前", "src": ["H1"]}]}
    facts = {"H1": {"id": "H1", "text": "Set up two ovens", "src": ["L3"]}}
    assert M.odd(page, slots, facts, {"L3": "烤炉：6 月 12 日前调好 2 台"}) == []
    assert M.odd(page, slots, facts, {"L3": "面粉：每周一盘点"})


def test_a_name_that_stays_too_long_is_not_ok_and_is_not_printed_over_the_lines(blob):
    def long(got):
        got["cards"][list(got["cards"])[0]]["name"] = "每周一盘点面粉并且在六月五日前列出十二种原料的清单贴在厨房门上给大家看"
        return got
    r = _run(blob, long)["report"]
    assert not r["ok"] and any("too long" in t for t in r["open"]) and r["over"] == []


def test_a_finished_file_with_covered_text_is_never_ok(blob, monkeypatch):
    build = D.build

    def covered(*a, **k):
        build(*a, **k)
        return _covered(blob)
    monkeypatch.setattr(D, "build", covered)
    r = _run(blob)["report"]
    assert r["over"] and not r["ok"]


def _covered(blob):
    prs = Presentation(io.BytesIO(blob))
    s = next(s for s in prs.slides[0].shapes if s.text_frame.text == "选花")
    s.text_frame.paragraphs[0].runs[0].text = "每周一盘点面粉，六月五日前列出十二种原料的清单，贴在厨房门上给大家看，并且每天核对一次库存"
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def test_covered_text_is_measured_in_the_file(blob):
    assert not M.clashes(D.Sample(blob), D.height, D.width, D._side)
    hit = M.clashes(D.Sample(_covered(blob)), D.height, D.width, D._side)
    assert hit and hit[0][2].startswith("每天 5 种") and hit[0][3] >= 1


def test_a_blank_to_fill_is_not_a_short_label():
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    for y, t in ((40, "xx"), (240, "目标")):
        s = sl.shapes.add_shape(1, Pt(40), Pt(y), Pt(500), Pt(90))
        s.text_frame.text = t
    out = io.BytesIO()
    prs.save(out)
    a, b = D.Sample(out.getvalue()).pages[0]["slots"]
    assert a.cap > 40 and b.cap < 20


def test_a_proved_table_survives_an_empty_second_answer():
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    t = sl.shapes.add_table(3, 2, Pt(60), Pt(120), Pt(600), Pt(150)).table
    for i, row in enumerate((("花", "数量"), ("玫瑰", "9"), ("百合", "5"))):
        for k, c in enumerate(row):
            t.cell(i, k).text = c
    s = sl.shapes.add_textbox(Pt(60), Pt(30), Pt(600), Pt(40))
    s.text_frame.text = "花店春季总表"
    more = sl.shapes.add_textbox(Pt(60), Pt(80), Pt(600), Pt(30))
    more.text_frame.text = "花店今年卖得最好的是玫瑰"
    out, asked = io.BytesIO(), []
    prs.save(out)

    def ask(system, prompt, need):
        if need != "slots":
            return _model()(system, prompt, need)
        asked.append(prompt)
        gid, (tid, line) = re.search(r'"id": "(g\d+)"', prompt)[1], re.findall(r'"id": "(t\d+)"', prompt)[:2]
        rows = [{"like": 0, "c": ["原料", "数量"], "src": ["H1"]}, {"like": 1, "c": ["原料清单", "12 种"], "src": ["H1"]}, {"like": 2, "c": ["烤炉", "2 台"], "src": ["H2"]}]
        wrong = "四件事六月做完" if len(asked) > 1 else "面包房夏季赚 999 元"      # an unproved figure is what brings the second question
        return {"slots": {tid: [{"look": "a", "text": "面包房夏季计划", "src": ["H1"]}], line: [{"look": "a", "text": wrong, "src": ["H1"]}], gid: rows if len(asked) == 1 else []}, "add": [], "notes": ""}
    r = D.write(out.getvalue(), [("plan.txt", PAPER)], [], "照这一页做面包房夏季计划", ask, "zh", pages=1)
    cells = [c.text for s in Presentation(io.BytesIO(r["pptx"])).slides[0].shapes if s.has_table for row in s.table.rows for c in row.cells]
    assert len(asked) == 2 and "12 种" in cells and "2 台" in cells
