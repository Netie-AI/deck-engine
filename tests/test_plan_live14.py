"""Live run 14: name scrub reserve, titles, dates, slots, contrast. Invented fixture only."""
from __future__ import annotations

import io
import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Emu, Pt

from deck_engine.studio import plan_pack as P

sys.path.insert(0, str(Path(__file__).parent))
from plan_live7_fixture import (  # noqa: E402
    CUSTOMER, ORG, PERSON, PLAN_ROWS, REQUEST, STEPS, plan_docx, template_pptx,
)
from test_plan_live7 import stub_ask  # noqa: E402


def _plan():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan["request"] = REQUEST
    plan["source"] = P.source_text(extracted)
    plan["people"] = [
        {"role": "新人", "name": PERSON, "kind": "person"},
        {"role": "客户", "name": CUSTOMER, "kind": "customer"},
        {"role": "组织", "name": ORG, "kind": "org"},
    ]
    return extracted, plan


def test_name_rewrite_is_chunked_and_scrub_keeps_a_reserve():
    extracted, plan = _plan()
    plan["title"] = PERSON + " 试用期培养计划"
    for row in plan["items"]:
        row["item"] = PERSON + " " + row["item"]
    seen = []

    def ask(system, prompt, need, images=None):
        seen.append(prompt or "")
        items = []
        for row in plan["items"]:
            if row["id"] in (prompt or ""):
                items.append({"id": row["id"], "item": row["item"].replace(PERSON, "同事"),
                              "action": row["action"], "target": row["target"],
                              "evidence": row["evidence"], "evidence_quote": row["evidence_quote"]})
        return {"title": "试用期培养计划", "words_title": "试用期培养计划", "items": items}

    P._rewrite_plan_fields(ask, plan, plan["people"])
    assert len(seen) >= 2
    calls = []
    wrapped = P._track_ask(lambda *a, **k: {"text": "同事"}, calls)
    for _ in range(P.ASK_CAP - P.ASK_RESERVE):
        wrapped("s", "p", "slots")
    try:
        wrapped("s", "p", "slots")
        raise AssertionError("ordinary calls must stop before the reserve")
    except P.PlanPackError:
        pass
    wrapped("s", "p", "unname")
    for _ in range(P.ASK_RESERVE - 1):
        wrapped("s", "p", "unname")
    before = len(calls)
    try:
        wrapped("s", "p", "unname")
        raise AssertionError("cap should stop")
    except P.PlanPackError:
        pass
    assert len(calls) == before


def test_leftover_names_fail_the_run():
    def ask(system, prompt, need, images=None):
        got = stub_ask(system, prompt, need, images)
        if need == "unname":
            return {"text": PERSON + " 计划", "title": PERSON + " 计划", "items": []}
        if need == "slots" and isinstance(got, dict) and isinstance(got.get("slots"), dict):
            slots = dict(got["slots"])
            first = next(iter(slots), "")
            if first:
                slots[first] = PERSON + " " + str(slots[first])
            got = dict(got)
            got["slots"] = slots
        return got

    got = P.run(plan_docx(), template_pptx(), REQUEST, ask=ask)
    blob = P._xlsx_all_text(got["xlsx"])
    slides = ""
    prs = Presentation(io.BytesIO(got["pptx"]))
    for sl in prs.slides:
        for sh in sl.shapes:
            if sh.has_text_frame:
                slides += sh.text_frame.text
            if getattr(sh, "has_table", False) and sh.has_table:
                for row in sh.table.rows:
                    for cell in row.cells:
                        slides += cell.text
    assert PERSON in blob or PERSON in slides or CUSTOMER in blob
    assert got["report"]["ok"] is False
    assert any("still" in str(f) for f in got["report"]["fails"])


def test_title_shape_uses_size_tolerance_not_top():
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    title = slide.shapes.add_textbox(Emu(280000), Emu(231232), Emu(8000000), Emu(500000))
    title.name = "标题 1"
    title.text_frame.text = "页标题"
    title.text_frame.paragraphs[0].runs[0].font.size = Pt(19.99)
    body = slide.shapes.add_textbox(Emu(280000), Emu(1200000), Emu(4000000), Emu(600000))
    body.text_frame.text = "正文"
    body.text_frame.paragraphs[0].runs[0].font.size = Pt(14)
    assert P._is_title_shape(title)
    assert not P._is_title_shape(body)


def test_overflow_asks_for_shorter_text_before_shrink():
    extracted, plan = _plan()
    plan["shorten_slots"] = True
    plan["overflow_slots"] = ["s-body"]
    seen = []

    def ask(system, prompt, need, images=None):
        seen.append(prompt or "")
        return stub_ask(system, prompt, need, images)

    from deck_engine.studio import deck_like as DL
    sample = DL.Sample(template_pptx())
    P._ask_slots(ask, sample, plan, REQUEST, lambda t: None)
    assert any("shorter text" in p and "s-body" in p for p in seen)
    from deck_engine.studio import plan_sort
    from plan_writer import Clumsy
    w = Clumsy()                                            # the whole run: the long box is asked again by its own room, and nothing had to shrink
    got = plan_sort.run(plan_docx(), template_pptx(), REQUEST, w, "zh")
    assert any(w.long in q and "too long" in q for _, q in w.asked) and got["report"]["faults"] == []


def test_bare_weekly_stays_open_and_iso_weekly_keeps_the_named_day():
    extracted = P.extract_docx(plan_docx())
    bare = P.parse_due("每周五", 2026, extracted)
    assert bare["due"] == ""
    named = P.parse_due("2027-02-19（每周五，01-29 起）", 2026, extracted)
    assert named["due"] == "2027-02-19"
    src = P.source_text(extracted) + "\n每周汇总 2027-01-22"
    row, _ = P._repair_action(
        {"item": "每周汇总", "action": "完成每周汇总", "due": "2027-01-22",
         "due_raw": "每周五", "status": "未开始", "status_quote": "未开始",
         "evidence": "汇总", "evidence_quote": "每周汇总"},
        1, src, 2026, extracted)
    assert row["due"] == "2027-01-22"


def test_quarter_comes_from_the_due_year():
    show = P._due_show_of({"quarter": "2027Q4"}, {}, "2026-12-28", "12-28", 2026)
    assert show == "2026Q4"
    assert P._norm_quarter("2026年4季度至2027年1季度") == "2026Q4-2027Q1"
    assert P._norm_quarter("2026Q4-2027Q1") == "2026Q4-2027Q1"


def test_required_terms_read_course_count_and_skip_date_fragments():
    terms = P._required_terms(REQUEST, {"source": "课程安排 01-16\n合计 81 门课"})
    assert "81" in terms
    assert "01" not in terms


def test_near_dupes_compare_normalized_action_and_drop_phase_rows():
    a = {"item": "制度阅读。", "action": "完成制度阅读，并签字"}
    b = {"item": "制度阅读", "action": "完成制度阅读并签字"}
    assert P._near_act(a, b)
    extracted = P.extract_docx(plan_docx())
    rows = [dict(r) for r in PLAN_ROWS]
    rows.append({"step": "学", "item": "第一阶段", "action": "第一阶段", "due": "",
                 "status": "未开始", "status_quote": "未开始",
                 "evidence": "阶段", "evidence_quote": "第一阶段"})
    plan, issues = P.validate_actions({"actions": rows}, extracted)
    assert all(r["item"] != "第一阶段" for r in plan["items"])
    assert any("第一阶段" in x for x in issues)


def test_plan_rows_stay_ordered_by_id():
    extracted = P.extract_docx(plan_docx())
    rows = [dict(r) for r in PLAN_ROWS]
    rows[0]["id"] = "P03"
    rows[1]["id"] = "P01"
    rows[2]["id"] = "P02"
    plan, _ = P.validate_actions({"actions": rows}, extracted)
    ids = [r["id"] for r in plan["items"]]
    assert ids == sorted(ids, key=lambda x: int(x[1:]))
    book = P.build_xlsx({"items": list(reversed(plan["items"])), "xlsx_cols": ["编号", "事项"]})
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(book))
    got = [str(wb.active.cell(i, 1).value) for i in range(3, 3 + len(plan["items"]))]
    assert got == ids


def test_slot_match_accepts_item_action_and_step_wording():
    row = {"id": "P16", "item": "制度阅读签字", "action": "完成制度阅读", "step": "学"}
    assert P._slot_fits_row("P16 完成制度阅读", row)
    assert P._slot_fits_row("P16 学 阅读", row)
    assert P._slot_fits_row("P16 自学签阅", row)
    assert not P._slot_fits_row("P16 夜间值班", {"id": "P16", "item": "制度阅读", "action": "签字", "step": "学"})


def test_page1_regions_ignore_the_title_and_keep_cards_under_the_step():
    extracted, plan = _plan()
    named = ["懂行业", "懂作战", "懂战略", "懂交付"]
    plan["steps"] = named
    plan["items"] = [
        {"id": "P01", "step": "懂行业", "item": "行业阅读", "action": "完成行业阅读"},
        {"id": "P02", "step": "懂作战", "item": "跟岗练习", "action": "完成跟岗练习"},
        {"id": "P03", "step": "懂战略", "item": "战略复盘", "action": "完成战略复盘"},
        {"id": "P04", "step": "懂作战", "item": "HCIE考试", "action": "参加HCIE考试"},
    ]
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    title = slide.shapes.add_textbox(Emu(0), Emu(0), Emu(8000000), Emu(500000))
    title.text_frame.text = "懂行业 懂作战 懂战略 懂交付 计划标题"
    title.text_frame.paragraphs[0].runs[0].font.size = Pt(20)
    slide2 = prs.slides.add_slide(prs.slide_layouts[6])
    slide2.shapes.add_textbox(Emu(0), Emu(0), Emu(4000000), Emu(400000)).text_frame.text = "表"
    raw = io.BytesIO()
    prs.save(raw)
    title_only = P._page1_step_regions(raw.getvalue(), named, plan)
    assert any("missing" in f or "region" in f for f in title_only)

    places = [
        (280000, 800000, "懂行业", "P01 行业阅读"),
        (3280000, 800000, "懂作战", "P02 跟岗练习"),
        (6280000, 800000, "懂战略", "P03 战略复盘"),
        (9280000, 800000, "懂交付", "P04 HCIE考试"),
    ]
    for x, y, step, body in places:
        h = slide.shapes.add_textbox(Emu(x), Emu(y), Emu(2600000), Emu(400000))
        h.text_frame.text = step
        b = slide.shapes.add_textbox(Emu(x), Emu(y + 420000), Emu(2600000), Emu(800000))
        b.text_frame.text = body
    raw = io.BytesIO()
    prs.save(raw)
    fails = P._page1_step_regions(raw.getvalue(), named, plan)
    assert any("P04" in f and "懂交付" in f for f in fails)


def test_time_and_category_columns_are_not_duplicate_faults():
    extracted, plan = _plan()
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    s1 = prs.slides.add_slide(prs.slide_layouts[6])
    s1.shapes.add_textbox(Emu(0), Emu(0), Emu(4000000), Emu(400000)).text_frame.text = "封面"
    s2 = prs.slides.add_slide(prs.slide_layouts[6])
    table = s2.shapes.add_table(4, 3, Emu(280000), Emu(800000), Emu(10000000), Emu(4000000)).table
    for c, h in enumerate(["类别", "事项", "计划完成时间"]):
        table.cell(0, c).text = h
    raw = io.BytesIO()
    prs.save(raw)

    def ask(system, prompt, need, images=None):
        if need == "headers" or "Map each template table header" in (prompt or ""):
            return stub_ask(system, prompt, need, images)
        rows = []
        for i, cat in enumerate(["学", "学", "训"]):
            rows.append({"category": cat, "id": plan["items"][i]["id"],
                         "cells": {"类别": cat, "事项": plan["items"][i]["id"] + " " + plan["items"][i]["item"],
                                   "计划完成时间": "2026Q2"}})
        return {"rows": rows}

    P._swap_table(raw.getvalue(), plan, ask)
    faults = plan.get("table_faults") or []
    assert not any("duplicate" in f for f in faults)


def test_cell_contrast_fails_dark_text_on_dark_fill():
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    s1 = prs.slides.add_slide(prs.slide_layouts[6])
    s1.shapes.add_textbox(Emu(0), Emu(0), Emu(4000000), Emu(400000)).text_frame.text = "封面"
    s2 = prs.slides.add_slide(prs.slide_layouts[6])
    table = s2.shapes.add_table(2, 2, Emu(280000), Emu(800000), Emu(6000000), Emu(2000000)).table
    cell = table.cell(1, 0)
    cell.text = "看不清"
    cell.fill.solid()
    cell.fill.fore_color.rgb = RGBColor(0x22, 0x22, 0x22)
    for p in cell.text_frame.paragraphs:
        for r in p.runs:
            r.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
            r.font.size = Pt(12)
    raw = io.BytesIO()
    prs.save(raw)
    assert P._cell_contrast_fails(raw.getvalue())


def test_name_list_drops_course_codes_and_report_lines_dedupe():
    names = P._all_plan_names({
        "people": [{"name": PERSON, "role": "新人"}, {"name": "NV", "role": "课程"}],
        "tagged_names": ["NV", PERSON],
        "source": "课程 NV 客户：" + CUSTOMER,
    })
    assert "NV" not in names
    assert names.count(PERSON) == 1
    extracted, plan = _plan()
    plan["people"] = [{"role": "新人", "name": PERSON, "kind": "person"}]
    plan["tagged_names"] = [PERSON, PERSON]
    report = P.gate(template_pptx(), P.build_xlsx(plan), plan, template_pptx(), REQUEST)
    name_fails = [f for f in report["fails"] if PERSON in str(f) and "still" in str(f)]
    assert len(name_fails) <= 1


def test_model_guidance_covers_course_lists_ellipsis_and_status():
    assert "course list" in P.SYSTEM or "课程" in P.EXTRACT_SYSTEM
    assert "ellipsis" in P.SYSTEM
    assert "Status must follow the source" in P.EXTRACT_SYSTEM
