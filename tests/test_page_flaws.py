"""What a reader sees at once on a finished page: each flaw is found on an invented page that has it, and not on the same page without it."""
from __future__ import annotations

import io

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Pt

from deck_engine.studio import deck_like, page_flaws, plan_pack, plan_pages, same_hand

A = deck_like.A


def deck(change=lambda box, table: None) -> bytes:
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    box = s.shapes.add_textbox(Pt(40), Pt(40), Pt(300), Pt(60))
    box.text_frame.text = "花园计划\n春天种树"
    t = s.shapes.add_table(4, 3, Pt(40), Pt(140), Pt(600), Pt(160)).table
    for i, row in enumerate([["事情", "时间", "地方"], ["种树", "三月", "河东"], ["浇水", "四月", "河西"], ["修路", "五月", "河东"]]):
        for k, w in enumerate(row):
            t.cell(i, k).text = w
            r = t.cell(i, k).text_frame.paragraphs[0].runs[0]
            r.font.size, r.font.color.rgb = Pt(12), RGBColor(0x1D, 0x1D, 0x1A)
            t.cell(i, k).fill.solid()
            t.cell(i, k).fill.fore_color.rgb = RGBColor(255, 255, 255)
    for p in box.text_frame.paragraphs:
        p.runs[0].font.size = Pt(18)
    change(box, t)
    b = io.BytesIO()
    prs.save(b)
    return b.getvalue()


def dark(box, t) -> None:
    from pptx.enum.dml import MSO_THEME_COLOR
    t.cell(2, 0).fill.fore_color.theme_color = MSO_THEME_COLOR.TEXT_1


def tight(box, t) -> None:
    box.text_frame.paragraphs[0].runs[0]._r.get_or_add_rPr().set("spc", "-900")


def low(box, t) -> None:
    box.text_frame.paragraphs[1].line_spacing = Pt(8)


def half(box, t) -> None:
    for i in (1, 3):
        t.cell(i, 2).text = ""


CASES = [("mark", lambda b, t: setattr(t.cell(1, 0), "text", "**种树**：十棵")), ("mark", lambda b, t: setattr(b.text_frame, "text", "==花园==")), ("faint", dark), ("stacked", tight), ("stacked", low), ("hollow", half)]


@pytest.mark.parametrize(("kind", "change"), CASES)
def test_each_flaw_is_found_where_it_is_and_nowhere_else(kind, change):
    assert page_flaws.flaws(deck()) == []
    assert [f["kind"] for f in page_flaws.flaws(deck(change))] == [kind]


def test_the_look_of_the_sample_is_no_flaw_but_its_empty_column_is():
    assert page_flaws.flaws(deck(dark), page_flaws.own_of(deck(dark))) == []
    assert page_flaws.flaws(deck(half), page_flaws.own_of(deck(half)))


def test_a_tool_that_leaves_a_flaw_is_taken_back_and_a_dropped_row_brings_no_hidden_colour():
    def merged(box, t) -> None:
        t.cell(1, 0).merge(t.cell(2, 0))
        dark(box, t)
    d = same_hand.Hand(deck(merged))
    assert page_flaws.flaws(d.blob) == []                  # the dark cell is covered: nobody sees it
    same_hand.call(d, "row", {"page": 1, "do": "drop", "at": "三月"})
    assert page_flaws.flaws(d.blob) == [] and "种树" in "".join(deck_like._words(d.blob))
    d = same_hand.Hand(deck())
    with pytest.raises(same_hand.HandError, match="printed as words"):
        same_hand.call(d, "words", {"page": 1, "old": "春天种树", "new": "春天 == 种树"})


def test_a_new_group_after_a_covered_cell_has_the_look_of_the_group_above():
    def merged(box, t) -> None:
        t.cell(1, 0).merge(t.cell(2, 0))
        dark(box, t)
    d = same_hand.Hand(deck(merged), wish="加一行")
    same_hand.call(d, "row", {"page": 1, "do": "add", "at": "四月", "cells": {"事情": "施肥", "时间": "六月", "地方": "河东"}})
    assert page_flaws.flaws(d.blob) == [] and "施肥" in "".join(deck_like._words(d.blob))


def test_a_page_alone_is_that_page():
    prs = Presentation(io.BytesIO(deck()))
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.shapes.add_textbox(0, 0, Pt(200), Pt(40)).text_frame.text = "第二页"
    b = io.BytesIO()
    prs.save(b)
    one, two = (deck_like._words(plan_pack._alone(b.getvalue(), i)) for i in (0, 1))
    assert "第二页" not in "".join(one) and "".join(two) == "第二页"


def test_a_small_label_keeps_its_middle_and_its_size():
    """A label the sample sets in the middle of a low box, with wide line spacing, is as tall as the box: that is its look and no reason to move or shrink the new word."""
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    panel = s.shapes.add_shape(1, Pt(30), Pt(30), Pt(240), Pt(66))
    panel.fill.solid()
    for k in range(3):
        x = s.shapes.add_textbox(Pt(40), Pt(36 + 18 * k), Pt(200), Pt(18))
        x.text_frame.word_wrap = True
        x.text_frame.text = f"旧的说法{'甲乙丙'[k]}" * 4
        x.text_frame.paragraphs[0].line_spacing, x.text_frame.paragraphs[0].runs[0].font.size = 1.5, Pt(10.5)
        x.text_frame._txBody.find(A + "bodyPr").set("anchor", "ctr")
    b = io.BytesIO()
    prs.save(b)
    d = deck_like.Sample(b.getvalue())
    val = [{"like": 1, "new": False, "slots": {x.id: [{"look": x.order[0], "text": "新的说法"}] for x in d.pages[0]["slots"]}, "add": [], "notes": ""}]
    out = Presentation(io.BytesIO(deck_like.build(d, val, {}, "zh", {}))).slides[0]
    got = [(x.text_frame.text, x.text_frame._txBody.find(A + "bodyPr").get("anchor"), x.text_frame.paragraphs[0].runs[0].font.size.pt) for x in out.shapes if x.has_text_frame and x.text_frame.text]
    assert got == [("新的说法", "ctr", 10.5)] * 3


def test_a_covered_cell_that_stands_on_its_own_again_shows_no_hidden_colour():
    def merged(box, t) -> None:
        t.cell(1, 0).merge(t.cell(2, 0))
        dark(box, t)
    prs = Presentation(io.BytesIO(deck(merged)))
    t = next(x for x in prs.slides[0].shapes if x.has_table).table
    t.rows[2]._tr.getparent().remove(t.rows[1]._tr)        # the row with the seen half of the cell is not used
    t.cell(1, 0).text = "浇水"
    t.cell(1, 0).text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor(0x1D, 0x1D, 0x1A)
    deck_like._spans(t)
    b = io.BytesIO()
    prs.save(b)
    assert page_flaws.flaws(b.getvalue()) == []


def test_a_new_page_holds_every_line_it_was_given():
    """The words of a table with a bold word in them were the pattern for the new page: a row through all columns lost its second half."""
    def bold(box, t) -> None:
        r = t.cell(1, 1).text_frame.paragraphs[0].add_run()
        r.text, r.font.size = "上旬", Pt(12)
    d = same_hand.Hand(deck(bold), wish="加一页")
    five = [f"花园{q}：继续跟" for q in "甲乙丙丁戊"]
    same_hand.call(d, "page", {"page": 1, "do": "add", "title": "花园计划", "columns": ["春", "夏"], "rows": [{"name": "种", "cells": ["河东：种树", "河西：修路"]}, {"name": "一直", "cells": ["\n".join(five)]}]})
    said = "".join(deck_like._words(d.blob))
    assert all(q in said for q in [*five, "河东：种树", "河西：修路"])
    third = next(x for x in Presentation(io.BytesIO(d.blob)).slides[1].shapes if x.has_table).table
    assert third.cell(1, 1).text_frame.paragraphs[0].runs[0].font.bold and not third.cell(1, 1).text_frame.paragraphs[0].runs[1].font.bold


def test_pages_are_drawn_one_by_one():
    from deck_engine.studio import refs
    if not refs.soffice():
        pytest.skip("LibreOffice is not here")
    prs = Presentation(io.BytesIO(deck()))
    prs.slides.add_slide(prs.slide_layouts[6])
    b = io.BytesIO()
    prs.save(b)
    pics = plan_pack.raster_pptx(b.getvalue())
    assert len(pics) == 2 and all(p.startswith(b"\x89PNG") for p in pics) and len(pics[0]) > len(pics[1])


def test_a_table_gives_back_air_before_it_loses_a_line():
    def tall(box, t) -> None:
        for r in t.rows:
            r.height = Pt(110)
    was = deck(tall)
    assert any(not f["words"] for f in plan_pages.spills(was))
    blob, cut = plan_pages.trim(was)
    assert cut == [] and deck_like._words(blob) == deck_like._words(was) and plan_pages.spills(blob) == []
