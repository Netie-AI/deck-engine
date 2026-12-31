"""Live run 15: names, dates, slots, contrast, regions. Invented fixture only."""
from __future__ import annotations

import io
import sys
from pathlib import Path

import openpyxl
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Emu, Pt

from deck_engine.studio import plan_pack as P

sys.path.insert(0, str(Path(__file__).parent))
from plan_live7_fixture import (  # noqa: E402
    CUSTOMER, ORG, PERSON, PLAN_ROWS, REQUEST, plan_docx, template_pptx,
)

ORG_CODE = "QHC"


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


def test_short_org_codes_stay_names_unless_listed_as_courses():
    extracted = P.extract_docx(plan_docx())
    blob = P.source_text(extracted) + "\n课程 NV\n客户：" + ORG_CODE

    def ask(system, prompt, need, images=None):
        return {"people": [
            {"role": "客户", "name": ORG_CODE, "kind": "customer"},
            {"role": "课程", "name": "NV", "kind": "person"},
        ]}

    tagged = P._people({"paragraphs": [blob], "tables": []}, ask)
    names = [p["name"] for p in tagged]
    assert ORG_CODE in names
    assert "NV" not in names
    kept = P._all_plan_names({
        "people": [{"name": ORG_CODE, "role": "客户", "kind": "customer"}, {"name": "NV", "role": "课程"}],
        "tagged_names": [ORG_CODE, "NV"],
        "source": blob,
    })
    assert ORG_CODE in kept
    assert "NV" not in kept


def test_plan_output_keeps_names_in_notes_and_properties():
    extracted, plan = _plan()
    plan["people"] = [{"role": "新人", "name": PERSON, "kind": "person"}]
    plan["tagged_names"] = [PERSON]
    names = P._union_plan_names(plan, [{"role": "客户", "name": ORG_CODE, "kind": "customer"}])
    assert PERSON in names and ORG_CODE in names
    assert PERSON in plan["tagged_names"] and ORG_CODE in plan["tagged_names"]

    prs = Presentation(io.BytesIO(template_pptx()))
    prs.core_properties.author = ORG_CODE
    notes = prs.slides[0].notes_slide.notes_text_frame
    notes.text = CUSTOMER
    raw = io.BytesIO()
    prs.save(raw)
    blob = P._pptx_all_text(raw.getvalue())
    assert ORG_CODE in blob and CUSTOMER in blob

    book = P.build_xlsx(plan)
    wb = openpyxl.load_workbook(io.BytesIO(book))
    wb.properties.creator = ORG_CODE
    hidden = wb.active
    hidden.cell(3, 1).value = CUSTOMER
    out = io.BytesIO()
    wb.save(out)
    assert ORG_CODE in P._xlsx_all_text(out.getvalue())
    assert CUSTOMER in P._xlsx_all_text(out.getvalue())

    report = P.gate(raw.getvalue(), out.getvalue(), {**plan, "people": plan["people"], "tagged_names": names},
                    template_pptx(), REQUEST)
    assert not any("still there" in str(f) for f in report["fails"])
    assert ORG_CODE in P._pptx_all_text(raw.getvalue())
    assert CUSTOMER in P._xlsx_all_text(out.getvalue())


def test_recurring_deadline_uses_the_range_end():
    extracted = P.extract_docx(plan_docx())
    got = P.parse_due("2027-01-08 至 2027-01-22 每周五", 2026, extracted)
    assert got["due"] == "2027-01-22"
    src = P.source_text(extracted) + "\n每周复盘 2027-01-08 至 2027-01-22\n制度阅读 2027-01-22\n跟岗 2026-11-26"
    row, _ = P._repair_action(
        {"item": "每周复盘", "action": "完成每周复盘", "due": "2027-01-08",
         "due_raw": "2027-01-08 至 2027-01-22 每周五", "status": "未开始", "status_quote": "未开始",
         "evidence": "复盘记录", "evidence_quote": "每周复盘 2027-01-08 至 2027-01-22"},
        1, src, 2026, extracted)
    assert row["due"] == "2027-01-22"
    kept, _ = P._repair_action(
        {"item": "制度阅读", "action": "完成制度阅读", "due": "",
         "target": "制度阅读 2027-01-22", "status": "未开始", "status_quote": "未开始",
         "evidence": "阅读签字", "evidence_quote": "制度阅读 2027-01-22"},
        2, src, 2026, extracted)
    assert kept["due"] == "2027-01-22"
    later, _ = P._repair_action(
        {"item": "跟岗练习", "action": "完成跟岗练习", "due": "",
         "evidence_quote": "跟岗 2026-11-26", "status": "未开始", "status_quote": "未开始",
         "evidence": "练习记录"},
        3, src, 2026, extracted)
    assert later["due"] == "2026-11-26"


def test_slot_fragments_are_rejected():
    plan = {"source": "笔试 制度阅读", "items": [
        {"id": "P05", "item": "笔试", "action": "参加笔试", "step": "学"},
        {"id": "P29", "item": "制度阅读", "action": "完成制度阅读", "step": "学"},
        {"id": "P48", "item": "笔试", "action": "参加笔试", "step": "学"},
    ]}
    slot_map = [
        {"id": "b1", "group": "g1", "part": "body", "was": "", "chars_9pt": 40},
        {"id": "b2", "group": "g2", "part": "body", "was": "", "chars_9pt": 40},
        {"id": "b3", "group": "g3", "part": "body", "was": "", "chars_9pt": 40},
        {"id": "b4", "group": "g4", "part": "body", "was": "", "chars_9pt": 40},
    ]
    fails = P._check_slots(
        {"b1": "P05试", "b2": "P29", "b3": "P48笔试过后约", "b4": "P05 参加笔试"},
        slot_map, plan, REQUEST)
    assert any("b1" in f and "fragment" in f for f in fails)
    assert any("b2" in f and "fragment" in f for f in fails)
    assert any("b3" in f and "fragment" in f for f in fails)
    assert not any("b4" in f and "fragment" in f for f in fails)


def test_workbook_title_count_must_match_final_rows():
    extracted, plan = _plan()
    plan["title"] = "试用期培养计划 8 项行动"
    plan["words"] = {"title": plan["title"]}
    book = P.build_xlsx(plan)
    fails = P._title_count_fails(plan, book)
    assert any("8" in f and str(len(plan["items"])) in f for f in fails)
    plan["title"] = f"试用期培养计划 {len(plan['items'])} 项行动"
    plan["words"] = {"title": plan["title"]}
    book = P.build_xlsx(plan)
    assert P._title_count_fails(plan, book) == []


def test_white_on_blue_uses_wcag_linear_contrast():
    ratio = P._contrast_ratio((255, 255, 255), (0x00, 0x70, 0xC0))
    assert 5.0 <= ratio <= 5.3
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    s1 = prs.slides.add_slide(prs.slide_layouts[6])
    s1.shapes.add_textbox(Emu(0), Emu(0), Emu(4000000), Emu(400000)).text_frame.text = "封面"
    s2 = prs.slides.add_slide(prs.slide_layouts[6])
    table = s2.shapes.add_table(2, 1, Emu(280000), Emu(800000), Emu(4000000), Emu(1200000)).table
    cell = table.cell(1, 0)
    cell.text = "白字"
    cell.fill.solid()
    cell.fill.fore_color.rgb = RGBColor(0x00, 0x70, 0xC0)
    for p in cell.text_frame.paragraphs:
        for r in p.runs:
            r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            r.font.size = Pt(12)
    raw = io.BytesIO()
    prs.save(raw)
    assert P._cell_contrast_fails(raw.getvalue()) == []


def test_valid_batch_rewrite_is_not_retried_one_by_one():
    calls = []

    def ask(system, prompt, need, images=None):
        calls.append(prompt)
        if "items" in (prompt or "") or "Texts:" in (prompt or ""):
            return {"items": [
                {"i": 0, "text": "同事完成制度阅读"},
                {"i": 1, "text": "客户完成跟岗练习"},
            ]}
        return {"text": "同事完成制度阅读"}

    people = [{"name": PERSON, "role": "新人", "kind": "person"},
              {"name": CUSTOMER, "role": "客户", "kind": "customer"}]
    got = P._rewrite_name_batch(ask, [PERSON + "完成制度阅读", CUSTOMER + "完成跟岗练习"], people)
    assert got == ["同事完成制度阅读", "客户完成跟岗练习"]
    assert len(calls) == 1


def test_page1_needs_exact_step_labels_and_own_sections():
    extracted, plan = _plan()
    named = ["懂行业", "懂作战", "懂战略", "懂交付"]
    plan["steps"] = named
    plan["items"] = [
        {"id": "P01", "step": "懂行业", "item": "行业阅读", "action": "完成行业阅读"},
        {"id": "P02", "step": "懂作战", "item": "跟岗练习", "action": "完成跟岗练习"},
        {"id": "P03", "step": "懂战略", "item": "战略复盘", "action": "完成战略复盘"},
        {"id": "P04", "step": "懂交付", "item": "交付验收", "action": "完成交付验收"},
    ]
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    title = slide.shapes.add_textbox(Emu(0), Emu(0), Emu(8000000), Emu(400000))
    title.text_frame.text = "计划标题"
    title.text_frame.paragraphs[0].runs[0].font.size = Pt(20)
    slide2 = prs.slides.add_slide(prs.slide_layouts[6])
    slide2.shapes.add_textbox(Emu(0), Emu(0), Emu(4000000), Emu(400000)).text_frame.text = "表"
    short = [(280000, "作战"), (3280000, "战略"), (6280000, "懂行业"), (9280000, "懂交付")]
    for x, label in short:
        h = slide.shapes.add_textbox(Emu(x), Emu(800000), Emu(2600000), Emu(400000))
        h.text_frame.text = label
    raw = io.BytesIO()
    prs.save(raw)
    missing = P._page1_step_regions(raw.getvalue(), named, plan)
    assert any("懂作战" in f and "missing" in f for f in missing)
    assert any("懂战略" in f and "missing" in f for f in missing)

    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    places = [
        (280000, "懂行业", "P01 行业阅读"),
        (3280000, "懂作战", "P02 跟岗练习"),
        (6280000, "懂战略", "P04 交付验收"),
        (9280000, "懂交付", "P03 战略复盘"),
    ]
    for x, step, body in places:
        h = slide.shapes.add_textbox(Emu(x), Emu(800000), Emu(2600000), Emu(400000))
        h.text_frame.text = step
        b = slide.shapes.add_textbox(Emu(x), Emu(1300000), Emu(2600000), Emu(800000))
        b.text_frame.text = body
    slide2 = prs.slides.add_slide(prs.slide_layouts[6])
    slide2.shapes.add_textbox(Emu(0), Emu(0), Emu(4000000), Emu(400000)).text_frame.text = "表"
    raw = io.BytesIO()
    prs.save(raw)
    fails = P._page1_step_regions(raw.getvalue(), named, plan)
    assert any("P04" in f and "懂战略" in f for f in fails)
    assert any("P03" in f and "懂交付" in f for f in fails)


def test_tracking_result_is_chinese():
    extracted, plan = _plan()
    plan["items"][0]["done"] = True
    plan["items"][0]["status"] = "done"
    plan["items"][0]["result"] = "done"
    book = P.build_xlsx(plan, "zh")
    wb = openpyxl.load_workbook(io.BytesIO(book))
    track = wb[wb.sheetnames[1]]
    assert track.cell(3, 6).value == "已完成"
    assert track.cell(3, 4).value == "已完成"


def test_overlapping_course_rows_are_near_dupes():
    a = {"item": "完成课程学习", "action": "学完 81 门课", "due": "2026-06-26", "step": "学"}
    b = {"item": "课程清单学习", "action": "完成全部 81 门课程", "due": "2026-06-26", "step": "学"}
    assert P._near_act(a, b)
    c = {"item": "制度阅读", "action": "完成制度阅读并签字", "due": "", "step": "学"}
    d = {"item": "制度阅读签字", "action": "完成制度阅读并签字确认", "due": "", "step": "学"}
    assert P._near_act(c, d)
    e = {"item": "转正答辩", "action": "参加转正答辩", "due": "2026-06-20"}
    f = {"item": "转正答辩材料", "action": "提交转正答辩材料", "due": "2026-06-18"}
    assert not P._near_act(e, f)


def test_month_only_quarter_keeps_the_model_quarter():
    extracted = P.extract_docx(plan_docx())
    parsed = P.parse_due("12 月", 2026, extracted)
    show = P._due_show_of({"quarter": "2027Q1"}, parsed, "", "12 月", 2026)
    assert show == "2027Q1"


def test_page1_text_overflow_is_a_gate_fault():
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_textbox(Emu(200000), Emu(800000), Emu(800000), Emu(200000))
    box.text_frame.text = "这一段文字明显超出这个很窄的卡片范围而且还继续写下去"
    box.text_frame.paragraphs[0].runs[0].font.size = Pt(18)
    slide2 = prs.slides.add_slide(prs.slide_layouts[6])
    slide2.shapes.add_textbox(Emu(0), Emu(0), Emu(4000000), Emu(400000)).text_frame.text = "表"
    raw = io.BytesIO()
    prs.save(raw)
    assert P._page1_text_overflow(raw.getvalue())
