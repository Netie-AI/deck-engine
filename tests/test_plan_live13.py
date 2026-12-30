"""Live run 13: stable IDs, slots, steps, titles, retries, names, dates. Invented fixture only."""
from __future__ import annotations

import io
import sys
from pathlib import Path

import openpyxl
from pptx import Presentation
from pptx.util import Emu, Pt

from deck_engine.studio import plan_pack as P

sys.path.insert(0, str(Path(__file__).parent))
from plan_live7_fixture import (  # noqa: E402
    CUSTOMER, ORG, PERSON, PLAN_ROWS, REQUEST, STEPS, plan_docx, template_pptx,
)
from test_plan_live7 import stub_ask  # noqa: E402
from test_plan_live10 import _merged_template  # noqa: E402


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


def test_blank_proof_repair_keeps_ids_and_gate_checks_excel():
    extracted, plan = _plan()
    plan["items"][0]["evidence_quote"] = ""
    keep = [r["id"] for r in plan["items"]]

    def ask(system, prompt, need, images=None):
        assert "Source document:" in (prompt or "")
        assert PERSON in (prompt or "") or "制度阅读" in (prompt or "")
        rows = []
        for row in plan["items"]:
            if not str(row.get("evidence_quote") or "").strip():
                rows.append({"id": row["id"], "item": row["item"], "evidence_quote": row["item"]})
        return {"actions": rows}

    got = P._repair_blank_proof(dict(plan), extracted, ask, REQUEST)
    assert [r["id"] for r in got["items"]] == keep
    assert got["items"][0]["evidence_quote"]
    again = P._plan_of([dict(r) for r in got["items"]], extracted)
    assert [r["id"] for r in again["items"]] == keep
    pptx = template_pptx()
    xlsx = P.build_xlsx(got)
    prs = Presentation(io.BytesIO(pptx))
    box = prs.slides[0].shapes[1]
    box.text_frame.text = "P99 不在表里"
    out = io.BytesIO()
    prs.save(out)
    bad = P._id_mismatch(out.getvalue(), xlsx)
    assert any("P99" in f and "Excel" in f for f in bad)
    report = P.gate(out.getvalue(), xlsx, got, template_pptx(), REQUEST)
    assert any("P99" in f and "Excel" in f for f in report["fails"])


def test_gate_runs_slot_checks_on_the_final_deck():
    extracted, plan = _plan()
    pptx = P.fill_deck(template_pptx(), plan, stub_ask, request=REQUEST)
    xlsx = P.build_xlsx(plan)
    filled, slot_map = P._filled_from_pptx(pptx, template_pptx())
    direct = P._check_slots(filled, slot_map, plan, REQUEST)
    report = P.gate(pptx, xlsx, plan, template_pptx(), REQUEST)
    for fault in direct:
        assert fault in report["fails"]


def test_page1_needs_each_named_step_in_its_own_region():
    extracted, plan = _plan()
    plan["steps"] = list(STEPS)
    pptx = template_pptx()
    fails = P._page1_step_regions(pptx, list(STEPS), plan)
    assert fails
    prs = Presentation(io.BytesIO(pptx))
    boxes = [sh for sh in prs.slides[0].shapes if sh.has_text_frame]
    for sh, step in zip(boxes[2:5], STEPS):
        sh.text_frame.text = step + " 区域"
    out = io.BytesIO()
    prs.save(out)
    ok = P._page1_step_regions(out.getvalue(), list(STEPS), plan)
    assert not any("missing from its own" in f for f in ok)


def test_titles_keep_template_size_and_siblings_match():
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    blank = prs.slide_layouts[6]
    s1 = prs.slides.add_slide(blank)
    title = s1.shapes.add_textbox(Emu(0), Emu(0), Emu(8000000), Emu(500000))
    title.text_frame.text = "页标题还在"
    title.text_frame.paragraphs[0].runs[0].font.size = Pt(26)
    label = s1.shapes.add_textbox(Emu(40000), Emu(900000), Emu(280000), Emu(2200000))
    label.text_frame.text = "竖标"
    label.text_frame.paragraphs[0].runs[0].font.size = Pt(14)
    left = s1.shapes.add_textbox(Emu(200000), Emu(1200000), Emu(1800000), Emu(500000))
    left.text_frame.text = "左卡正文一段会挤到竖标"
    left.text_frame.paragraphs[0].runs[0].font.size = Pt(14)
    right = s1.shapes.add_textbox(Emu(2400000), Emu(1200000), Emu(1800000), Emu(500000))
    right.text_frame.text = "右卡"
    right.text_frame.paragraphs[0].runs[0].font.size = Pt(11)
    s2 = prs.slides.add_slide(blank)
    s2.shapes.add_textbox(Emu(0), Emu(0), Emu(8000000), Emu(500000)).text_frame.text = "表页"
    s2.shapes[-1].text_frame.paragraphs[0].runs[0].font.size = Pt(26)
    raw = io.BytesIO()
    prs.save(raw)
    blob = raw.getvalue()
    P._paint(Presentation(io.BytesIO(blob)).slides[0].shapes[0], "页标题还在并且更长一些")
    fitted = P._fit_after_render(blob, blob)
    got = Presentation(io.BytesIO(fitted))
    assert got.slides[0].shapes[0].text_frame.paragraphs[0].runs[0].font.size.pt >= 20
    a = got.slides[0].shapes[2].text_frame.paragraphs[0].runs[0].font.size.pt
    b = got.slides[0].shapes[3].text_frame.paragraphs[0].runs[0].font.size.pt
    assert a == b


def test_retry_includes_source_and_only_chunk_issues():
    extracted = P.extract_docx(plan_docx())
    seen = []

    def ask(system, prompt, need, images=None):
        seen.append(prompt or "")
        if "Fix only these failing actions" in (prompt or ""):
            assert "Source document:" in prompt
            return {"actions": [dict(r) for r in PLAN_ROWS if r["item"] in prompt]}
        rows = [dict(r) for r in PLAN_ROWS if r["item"] in (prompt or "")]
        if rows:
            rows[0] = dict(rows[0])
            rows[0]["evidence_quote"] = ""
        return {"actions": rows or [dict(r) for r in PLAN_ROWS]}

    P.ask_actions(extracted, REQUEST, ask)
    retries = [p for p in seen if "Fix only these failing actions" in p]
    assert retries
    assert all("Source document:" in p for p in retries)
    calls = []
    wrapped = P._track_ask(lambda *a, **k: {"ok": 1}, calls)
    for _ in range(P.ASK_CAP - P.ASK_RESERVE):
        wrapped("s", "p", "actions")
    try:
        wrapped("s", "p", "actions")
        raise AssertionError("cap should stop")
    except P.PlanPackError:
        pass
    assert len(calls) == P.ASK_CAP - P.ASK_RESERVE


def test_name_scan_skips_ordinary_ai_phrases_and_dedupes():
    names = P._all_plan_names({
        "people": [{"name": PERSON, "role": "新人"}, {"name": PERSON, "role": "新人"}],
        "tagged_names": [PERSON, CUSTOMER],
        "source": "如何利用AI 大模型与 AI 客户：" + CUSTOMER,
    })
    assert names.count(PERSON) == 1
    assert CUSTOMER in names
    assert not any("如何利用" in n or "大模型" in n for n in names)


def test_weekly_due_uses_range_end_and_iso_dates_stay():
    extracted = P.extract_docx(plan_docx())
    week = P.parse_due("每周五", 2026, extracted)
    assert week["due"] == ""
    src = P.source_text(extracted) + "\n制度阅读 2027-01-22\n跟岗 2026-11-26"
    row, _ = P._repair_action(
        {"item": "制度阅读", "action": "完成制度阅读", "due": "2027-01-22",
         "status": "未开始", "status_quote": "未开始",
         "evidence": "阅读签字", "evidence_quote": "制度阅读"},
        1, src, 2026, extracted)
    assert row["due"] == "2027-01-22"
    later, _ = P._repair_action(
        {"item": "跟岗练习", "action": "完成跟岗练习", "due": "",
         "due_raw": "2026-11-26", "status": "未开始", "status_quote": "未开始",
         "evidence": "练习记录", "evidence_quote": "跟岗练习"},
        2, src, 2026, extracted)
    assert later["due"] == "2026-11-26" or later["due_raw"] == "2026-11-26"
    book = P.build_xlsx({"items": [later], "xlsx_cols": ["编号", "事项", "截止日期", "季度"]})
    wb = openpyxl.load_workbook(io.BytesIO(book))
    vals = [str(c.value) for row in wb.active.iter_rows() for c in row if c.value]
    assert any("2026-11-26" in v for v in vals)


def test_quarter_forms_unify_and_due_fills_blank_quarter():
    assert P._norm_quarter("2027Q1") == "2027Q1"
    assert P._norm_quarter("2027-Q1") == "2027Q1"
    assert P._norm_quarter("2026-Q4") == "2026Q4"
    assert P._norm_quarter("Q1", 2027) == "2027Q1"
    extracted, plan = _plan()
    row = plan["items"][0]
    row["due"] = "2026-04-18"
    row["due_show"] = ""
    row["quarter"] = "Q2"
    show = P._due_show_of(row, {}, row["due"], row.get("due_raw") or "", 2026)
    assert show == "2026Q2"


def test_required_terms_keep_course_total_81():
    terms = P._required_terms(REQUEST, {"source": "课程合计 81 门课程"})
    assert "81" in terms
    terms = P._required_terms(REQUEST, {"source": "total of 81 courses"})
    assert "81" in terms


def test_near_duplicates_collapse():
    a = {"item": "制度阅读签字", "action": "完成制度阅读并签字"}
    b = {"item": "制度阅读并签字", "action": "完成制度阅读签字"}
    assert P._near_act(a, b)
    extracted = P.extract_docx(plan_docx())
    rows = [dict(r) for r in PLAN_ROWS]
    rows.append({"step": "学", "item": "制度阅读完成", "action": "完成制度阅读",
                 "target": "阅读签字", "due": "01-16", "quarter": "2026年1季度",
                 "status": "未开始", "status_quote": "未开始",
                 "evidence": "阅读签字", "evidence_quote": "制度阅读"})
    plan, _ = P.validate_actions({"actions": rows}, extracted)
    items = [r["item"] for r in plan["items"]]
    assert items.count("制度阅读") + items.count("制度阅读完成") == 1


def test_name_rewrite_rejects_awkward_titles():
    assert P._awkward_rewrite("客户、客户、客户")
    assert P._awkward_rewrite("同事 试用期培养计划")
    assert not P._awkward_rewrite("试用期培养计划")
    seen = []

    def ask(system, prompt, need, images=None):
        seen.append(prompt)
        if len(seen) == 1:
            return {"text": "同事 试用期培养计划"}
        return {"text": "试用期培养计划"}

    got = P._rewrite_names(ask, PERSON + " 试用期培养计划",
                           [{"name": PERSON, "role": "新人", "kind": "person"}])
    assert got == "试用期培养计划"
    assert len(seen) == 2


def test_shared_quarter_is_not_a_duplicate_cell():
    extracted, plan = _plan()
    seen = []

    def ask(system, prompt, need, images=None):
        seen.append(need)
        if need == "headers" or "Map each template table header" in (prompt or ""):
            return stub_ask(system, prompt, need, images)
        rows = []
        for i, cat in enumerate(["学", "学", "训", "战"]):
            rows.append({"category": cat, "id": plan["items"][i]["id"],
                         "cells": {"类别": cat, "事项": plan["items"][i]["id"] + " " + plan["items"][i]["item"],
                                   "行动": plan["items"][i]["action"]}})
        return {"rows": rows}

    P._swap_table(_merged_template(), plan, ask)
    faults = plan.get("table_faults") or []
    assert not any("duplicate" in f for f in faults)


def test_contrast_is_calibrated_to_the_template():
    tmpl = template_pptx()
    pngs = P.raster_pptx(tmpl)
    assert pngs
    same = P._png_contrast(pngs[0], pngs[0])
    assert same == []
