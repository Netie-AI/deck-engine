"""Live run 16: near-dup, years, page regions, fragments, names stay. Invented fixture only."""
from __future__ import annotations

import io
import sys
from pathlib import Path

from pptx import Presentation
from pptx.util import Emu, Pt

from deck_engine.studio import kb_pack
from deck_engine.studio import plan_pack as P

sys.path.insert(0, str(Path(__file__).parent))
from plan_live7_fixture import PERSON, PLAN_ROWS, REQUEST, plan_docx, template_pptx  # noqa: E402
from test_plan_live7 import stub_ask  # noqa: E402


def test_near_dup_keeps_distinct_capability_goals_and_reports_merges():
    a = {"item": "行业目标", "action": "达到转正前的行业目标", "target": "行业笔记", "due": ""}
    b = {"item": "作战目标", "action": "达到转正前的作战目标", "target": "作战记录", "due": ""}
    assert not P._near_act(a, b)
    close = {"item": "制度阅读签字", "action": "完成制度阅读并签字", "target": "阅读签字"}
    same = {"item": "制度阅读并签字", "action": "完成制度阅读签字", "target": "阅读签字"}
    assert P._near_act(close, same)
    extracted = P.extract_docx(plan_docx())
    rows = [dict(r) for r in PLAN_ROWS]
    rows.append({"step": "学", "item": "制度阅读完成", "action": "完成制度阅读",
                 "target": "阅读签字", "due": "01-16", "quarter": "2026年1季度",
                 "status": "未开始", "status_quote": "未开始",
                 "evidence": "阅读签字", "evidence_quote": "制度阅读"})
    plan, _ = P.validate_actions({"actions": rows}, extracted)
    assert plan.get("merges")
    items = [r["item"] for r in plan["items"]]
    assert items.count("制度阅读") + items.count("制度阅读完成") == 1


def test_explicit_year_beats_a_month_only_period():
    extracted = P.extract_docx(plan_docx())
    parsed = P.parse_due("12 月", 2026, extracted)
    show = P._due_show_of(
        {"quarter": "2027Q4", "start": "2026-12-04"}, parsed, "", "12 月", 2026)
    assert show == "2026Q4"
    model = P._due_show_of({"quarter": "2027Q1"}, parsed, "", "12 月", 2026)
    assert model == "2027Q1"
    due = P._due_show_of({"quarter": "2027Q4"}, {}, "2026-12-04", "2026-12-04", 2026)
    assert due == "2026Q4"


def test_plan_pack_keeps_names_and_does_not_spend_unname_calls():
    needs = []

    def ask(system, prompt, need, images=None):
        needs.append(need)
        return stub_ask(system, prompt, need, images)

    got = P.run(plan_docx(), template_pptx(), REQUEST, ask=ask)
    assert "unname" not in needs
    assert "people" not in needs
    blob = P._pptx_all_text(got["pptx"]) + "\n" + P._xlsx_all_text(got["xlsx"])
    assert PERSON in blob or PERSON in P.source_text(P.extract_docx(plan_docx()))
    assert not any("still there" in str(f) for f in (got["report"].get("fails") or []))
    deny = {"青禾客户"}
    assert kb_pack.leaks("青禾客户还在", deny, kb_pack._deny_rx(deny))


def test_page1_assigns_wide_cards_and_rejects_short_step_labels():
    named = ["懂行业", "懂作战", "懂战略", "懂交付"]
    plan = {"steps": named, "items": [
        {"id": "P01", "step": "懂行业", "item": "行业阅读", "action": "完成行业阅读"},
        {"id": "P02", "step": "懂作战", "item": "跟岗练习", "action": "完成跟岗练习"},
        {"id": "P03", "step": "懂战略", "item": "战略复盘", "action": "完成战略复盘"},
        {"id": "P04", "step": "懂交付", "item": "交付验收", "action": "完成交付验收"},
    ]}
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    short = [(280000, "作战"), (3280000, "战略"), (6280000, "懂行业"), (9280000, "懂交付")]
    for x, label in short:
        h = slide.shapes.add_textbox(Emu(x), Emu(800000), Emu(800000), Emu(400000))
        h.text_frame.text = label
    slide2 = prs.slides.add_slide(prs.slide_layouts[6])
    slide2.shapes.add_textbox(Emu(0), Emu(0), Emu(4000000), Emu(400000)).text_frame.text = "表"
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
        (6280000, "懂战略", "P03 战略复盘"),
        (9280000, "懂交付", "P04 交付验收"),
    ]
    for x, step, body in places:
        h = slide.shapes.add_textbox(Emu(x), Emu(800000), Emu(900000), Emu(400000))
        h.text_frame.text = step
        b = slide.shapes.add_textbox(Emu(x), Emu(1300000), Emu(2800000), Emu(800000))
        b.text_frame.text = body
    slide2 = prs.slides.add_slide(prs.slide_layouts[6])
    slide2.shapes.add_textbox(Emu(0), Emu(0), Emu(4000000), Emu(400000)).text_frame.text = "学 训 战"
    raw = io.BytesIO()
    prs.save(raw)
    fails = P._page1_step_regions(raw.getvalue(), named, plan)
    assert not any("not in a page 1 region" in f for f in fails)
    assert not any("not under step" in f for f in fails)


def test_range_end_without_a_year_uses_the_earlier_year():
    extracted = P.extract_docx(plan_docx())
    jan = P.parse_due("2027-01-08 至 01-22", 2026, extracted)
    assert jan["due"] == "2027-01-22"
    apr = P.parse_due("2027-04-02 至 04-16", 2026, extracted)
    assert apr["due"] == "2027-04-16"


def test_short_slot_stubs_are_fragments():
    plan = {"source": "初稿 应考 制度阅读", "steps": ["学"], "items": [
        {"id": "P02", "item": "完成初稿", "action": "完成初稿", "step": "学"},
        {"id": "P20", "item": "参加考试", "action": "参加考试", "step": "学"},
        {"id": "P04", "item": "安全课", "action": "参加安全课", "step": "学"},
    ]}
    slot_map = [
        {"id": "b1", "group": "g1", "part": "body", "was": "", "chars_9pt": 40},
        {"id": "b2", "group": "g2", "part": "body", "was": "", "chars_9pt": 40},
        {"id": "b3", "group": "g3", "part": "body", "was": "", "chars_9pt": 40},
        {"id": "h1", "group": "g4", "part": "heading", "was": "", "chars_9pt": 8},
    ]
    fails = P._check_slots(
        {"b1": "P02初稿", "b2": "P20应考", "b3": "P04 安全课", "h1": "学"},
        slot_map, plan, REQUEST)
    assert any("b1" in f and "fragment" in f for f in fails)
    assert any("b2" in f and "fragment" in f for f in fails)
    assert not any("b3" in f and "fragment" in f for f in fails)
    assert not any("h1" in f and "fragment" in f for f in fails)


def test_empty_slot_answer_is_asked_again():
    calls = []

    def ask(system, prompt, need, images=None):
        calls.append(need)
        if need == "slots" and calls.count("slots") == 1:
            return {}
        return stub_ask(system, prompt, need, images)

    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan["source"] = P.source_text(extracted)
    plan["request"] = REQUEST
    from deck_engine.studio import deck_like as DL
    filled = P._ask_slots(ask, DL.Sample(template_pptx()), plan, REQUEST, lambda t: None)
    assert calls.count("slots") >= 2
    assert filled


def test_page2_keeps_steps_and_unique_ids():
    plan = {"steps": ["学", "训", "战"], "items": [
        {"id": "P03", "step": "学", "item": "制度阅读"},
    ]}
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    s1 = prs.slides.add_slide(prs.slide_layouts[6])
    s1.shapes.add_textbox(Emu(0), Emu(0), Emu(4000000), Emu(400000)).text_frame.text = "封面"
    s2 = prs.slides.add_slide(prs.slide_layouts[6])
    s2.shapes.add_textbox(Emu(0), Emu(0), Emu(4000000), Emu(400000)).text_frame.text = "P03 制度阅读"
    s2.shapes.add_textbox(Emu(0), Emu(500000), Emu(4000000), Emu(400000)).text_frame.text = "P03 又一次"
    raw = io.BytesIO()
    prs.save(raw)
    tmpl = Presentation()
    tmpl.slide_width = Emu(12192000)
    tmpl.slide_height = Emu(6858000)
    tmpl.slides.add_slide(tmpl.slide_layouts[6]).shapes.add_textbox(
        Emu(0), Emu(0), Emu(4000000), Emu(400000)).text_frame.text = "封面"
    tmpl.slides.add_slide(tmpl.slide_layouts[6]).shapes.add_textbox(
        Emu(0), Emu(0), Emu(4000000), Emu(400000)).text_frame.text = "学 训 战"
    tmpl_raw = io.BytesIO()
    tmpl.save(tmpl_raw)
    fails = P._page2_structure(raw.getvalue(), plan, ["学", "训", "战"], tmpl_raw.getvalue())
    assert any("学" in f and "page 2" in f for f in fails)
    assert any("P03" in f and "twice" in f for f in fails)


def test_page1_overflow_and_overlap_stay_gate_faults():
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_textbox(Emu(200000), Emu(800000), Emu(800000), Emu(200000))
    box.text_frame.text = "这一段文字明显超出这个很窄的卡片范围而且还继续写下去"
    box.text_frame.paragraphs[0].runs[0].font.size = Pt(18)
    a = slide.shapes.add_textbox(Emu(2000000), Emu(800000), Emu(2000000), Emu(800000))
    a.text_frame.text = "卡片甲"
    b = slide.shapes.add_textbox(Emu(2400000), Emu(900000), Emu(2000000), Emu(800000))
    b.text_frame.text = "卡片乙"
    slide2 = prs.slides.add_slide(prs.slide_layouts[6])
    slide2.shapes.add_textbox(Emu(0), Emu(0), Emu(4000000), Emu(400000)).text_frame.text = "表"
    raw = io.BytesIO()
    prs.save(raw)
    assert P._page1_text_overflow(raw.getvalue())
    assert any("overlap slide 1" in f for f in P._shape_overflow(raw.getvalue()))
