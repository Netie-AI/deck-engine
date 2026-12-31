"""Live run 11: quality score, names, extract, repair, terms, dates, Excel, table, slots. Invented fixture only."""
from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path

import openpyxl
from pptx import Presentation

from deck_engine.studio import plan_pack as P
from deck_engine.studio.deck_like import Sample

sys.path.insert(0, str(Path(__file__).parent))
from plan_live7_fixture import (  # noqa: E402
    PERSON, PLAN_ROWS, REQUEST, plan_docx, template_pptx,
)
from test_plan_live7 import stub_ask  # noqa: E402
from test_plan_live10 import _merged_template  # noqa: E402

TERM = "文档和胶片生成器"
ASK_REQ = REQUEST + "，工具叫" + TERM


def test_quality_score_caps_hard_faults_below_80():
    clean = P.quality_of(88.0, [])
    assert clean == 88.0
    dirty = P.quality_of(88.0, ["slide 1: leftover template \"旧表事项\"", "required term 文档和胶片生成器 missing from slides"])
    assert dirty is not None and dirty < 80
    assert P.quality_of(None, ["leftover"]) is None
    worse = P.quality_of(70.0, ["leftover template"] * 25 + ["step 训 missing from slides", "required term x missing from slides"])
    better = P.quality_of(65.5, [])
    assert worse < better


def test_eval_records_all_faults_and_missing_score_as_error(tmp_path, monkeypatch):
    folder = tmp_path / "eval-pair"
    folder.mkdir()
    (folder / "plan.docx").write_bytes(plan_docx())
    (folder / "template.pptx").write_bytes(template_pptx())
    (folder / "request.txt").write_text(REQUEST, "utf-8")
    from deck_engine.studio import same
    from deck_engine.studio.work import desk
    monkeypatch.setattr(same.ai, "ready", lambda: (False, "no model"))
    monkeypatch.setattr(desk, "ready", lambda: False)
    monkeypatch.setattr(P, "default_ask", lambda: stub_ask)
    row = P.eval_dir(folder)
    assert "faults" in row
    assert isinstance(row["faults"], list)
    assert row.get("score") is None or float(row["score"]) >= 0
    if row.get("score") is None:
        assert row.get("error")
        assert row["score"] != 0


def test_apply_request_does_not_replace_names():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan["people"] = [{"name": PERSON, "role": "新人", "kind": "person"}]
    plan["items"][0]["item"] = f"{PERSON}制度阅读"
    got = P.apply_request(plan, REQUEST)
    assert PERSON in got["items"][0]["item"]


def test_dated_phase_row_is_kept_and_ids_are_global():
    extracted = P.extract_docx(plan_docx())
    seen = []

    def ask(system, prompt, need, images=None):
        seen.append(prompt)
        rows = [dict(r) for r in PLAN_ROWS if r["item"] in (prompt or "")]
        if "第一阶段" in (prompt or "") or "阶段" in (prompt or ""):
            rows.append({"id": "P01", "step": "学", "item": "第一阶段", "action": "完成制度阅读",
                         "due": "2026-01-06 至 2026-02-14", "quarter": "2026Q1",
                         "status": "未开始", "status_quote": "", "evidence": "阅读签字",
                         "evidence_quote": "制度阅读"})
        return {"actions": rows or [dict(PLAN_ROWS[0])]}

    plan, issues = P.ask_actions(extracted, REQUEST, ask)
    items = [r["item"] for r in plan["items"]]
    assert "第一阶段" in items
    assert any("Start this chunk at P" in p for p in seen)
    ids = [r["id"] for r in plan["items"]]
    assert ids == [f"P{i:02d}" for i in range(1, len(ids) + 1)]


def test_required_term_is_the_named_tool_not_the_instruction():
    terms = P._required_terms(ASK_REQ, {"source": "合计 81 项"})
    assert TERM in terms
    assert "工具叫" + TERM not in terms
    assert "81" in terms
    fails = P._check_slots({"s1": "P01 工具叫" + TERM},
                           [{"id": "s1", "part": "body", "was": "", "chars_9pt": 80}],
                           {"source": TERM, "items": [{"id": "P01", "item": "制度阅读", "action": "完成制度阅读"}]},
                           ASK_REQ)
    assert any("instruction" in f for f in fails)


def test_month_only_and_weekly_dates_from_the_same_row_target():
    extracted = P.extract_docx(plan_docx())
    month = P.parse_due("2026-10", 2026, extracted)
    assert month["due"] == ""
    assert "2026-10" in month["due_show"]
    assert "2026Q4" in month["due_show"]
    later = P.parse_due("2027-04", 2026, extracted)
    assert later["due"] == ""
    assert "2027-04" in later["due_show"]
    assert "2027Q2" in later["due_show"]
    assert P._month_only("2026-10") and P._month_only("2027-04")
    week = P.parse_due("每周五", 2026, extracted, target="01-08、01-15、01-22")
    assert week["due"] == "2026-01-22"
    row, _ = P._repair_action(
        {"item": "每周五复盘", "action": "每周五复盘", "due": "每周五", "target": "01-08、01-15、01-22",
         "quarter": "2026年1季度", "status": "未开始", "status_quote": "未开始",
         "evidence": "复盘记录", "evidence_quote": "每周五复盘"},
        1, P.source_text(extracted) + "\n每周五复盘 01-08、01-15、01-22", 2026, extracted)
    assert row["due"] == "2026-01-22"
    assert row["due_show"] == "2026Q1"


def test_excel_status_is_chinese_dropdown_and_proof_is_a_row_quote():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan["items"][0]["status"] = "done"
    plan["items"][0]["done"] = True
    plan["items"][1]["status"] = "conditional"
    plan["items"][1]["status_kind"] = "conditional"
    blob = P.build_xlsx(plan)
    wb = openpyxl.load_workbook(io.BytesIO(blob))
    track = wb[wb.sheetnames[1]]
    assert track.cell(3, 4).value in P.STATUSES
    assert "延期" not in P.STATUSES
    assert "有条件" in P.STATUSES
    extracted["paragraphs"] = list(extracted.get("paragraphs") or []) + ["【已完成工作】"]
    assert P._section_only_quote("【已完成工作】", extracted)
    assert P._section_only_quote("本文档描述了整份计划", extracted)
    row, issues = P._repair_action(
        {"item": "制度阅读", "action": "完成制度阅读", "due": "01-16",
         "status": "未开始", "status_quote": "未开始",
         "evidence": "阅读签字", "evidence_quote": "本文档描述了整份计划"},
        1, P.source_text(extracted), 2026, extracted)
    assert any("section name" in x or "row quote" in x for x in issues)


def test_physical_rows_get_distinct_values_and_category_labels_are_kept():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan["request"] = REQUEST

    def ask(system, prompt, need, images=None):
        if need == "table" or "Fill every cell of this table" in (prompt or ""):
            return {"rows": [
                {"category": "学", "cells": {"类别": "学", "事项": "制度阅读", "行动": "完成制度阅读"}},
                {"category": "学", "cells": {"类别": "学", "事项": "安全课", "行动": "参加安全课"}},
                {"category": "训", "cells": {"类别": "训", "事项": "跟岗练习", "行动": "完成跟岗练习"}},
                {"category": "战", "cells": {"类别": "战", "事项": "夜间值班", "行动": "完成夜间值班"}},
            ]}
        return stub_ask(system, prompt, need, images)

    blob = P._swap_table(_merged_template(), plan, ask)
    table = next(sh.table for sh in Presentation(io.BytesIO(blob)).slides[1].shapes if sh.has_table)
    assert table.cell(1, 1).text.strip() != table.cell(2, 1).text.strip()
    leftover = P.leftover_template(blob, _merged_template(), plan)
    assert not any('leftover template "学"' in f or 'leftover template "训"' in f or 'leftover template "战"' in f
                   for f in leftover)


def test_slot_section_rejects_future_work_and_wrong_quarter():
    plan = {
        "source": "制度阅读 夜间值班",
        "items": [
            {"id": "P01", "item": "制度阅读", "action": "完成制度阅读", "done": False, "due_show": "2026Q4", "step": "学"},
            {"id": "P02", "item": "夜间值班", "action": "完成夜间值班", "done": True, "due_show": "2026Q1", "step": "战"},
        ],
        "step_regions": [{"group": "g1", "step": "已完成工作"}, {"group": "g2", "step": "2027Q2"}],
    }
    slot_map = [
        {"id": "h1", "group": "g1", "part": "heading", "was": "", "chars_9pt": 20},
        {"id": "b1", "group": "g1", "part": "body", "was": "", "chars_9pt": 40},
        {"id": "h2", "group": "g2", "part": "heading", "was": "", "chars_9pt": 20},
        {"id": "b2", "group": "g2", "part": "body", "was": "", "chars_9pt": 40},
    ]
    filled = {"h1": "已完成工作", "b1": "P01 制度阅读", "h2": "2027Q2", "b2": "P01 制度阅读"}
    fails = P._check_slots(filled, slot_map, plan, REQUEST)
    assert any("future task" in f or "completed section" in f for f in fails)
    assert any("quarter" in f for f in fails)


def test_regions_call_is_compact_and_retries_once():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    seen = []

    def ask(system, prompt, need, images=None):
        seen.append(prompt)
        if len(seen) == 1:
            return {"regions": []}
        return stub_ask(system, prompt, need, images)

    got = P._ask_regions(ask, Sample(template_pptx()), plan, REQUEST)
    assert len(seen) == 2
    assert "Slot map:" not in seen[0]
    assert got and all(r.get("step") for r in got)


def test_gate_date_check_runs_before_repair_choice():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan = P.apply_request(P.apply_wording(plan, P.fallback_wording(plan)), REQUEST)
    plan["source"] = P.source_text(extracted)
    plan["request"] = REQUEST
    pptx = P.fill_deck(template_pptx(), plan)
    xlsx = P.build_xlsx(plan)
    report = P.gate(pptx, xlsx, plan, template_pptx(), REQUEST)
    assert "score" in report
    assert "hard" in report
    pages = __import__("deck_engine.studio.require", fromlist=["pptx_pages"]).pptx_pages(pptx)
    if any(P._quarters_on_slide(p or "", plan) for p in pages):
        assert any("quarters not dates" in f for f in report["fails"])


def test_empty_role_is_not_新人_and_title_is_not_code_replaced():
    tagged = P._people({"paragraphs": ["站点学员发展计划"], "tables": []},
                       lambda *a, **k: {"people": [{"name": PERSON, "role": "", "kind": "person"}]})
    assert all(p.get("role") != "新人" or p.get("name") != PERSON for p in tagged)
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan["title"] = f"{PERSON}试用期培养计划"
    plan["people"] = [{"name": PERSON, "role": "新人", "kind": "person"}]
    got = P.apply_request(plan, REQUEST)
    assert got.get("title") != "同事试用期培养计划"
    assert PERSON in (got.get("title") or plan["title"])


def test_hidden_quote_column_is_scrubbed():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan["items"][0]["evidence_quote"] = f"{PERSON}制度阅读"
    plan["people"] = [{"name": PERSON, "role": "新人", "kind": "person"}]
    blob = P.build_xlsx(plan)

    def ask(system, prompt, need, images=None):
        text = (prompt or "").split("Text:\n", 1)[-1]
        return {"text": text.replace(PERSON, "同事")}

    clean = P._scrub_xlsx(blob, [PERSON], plan["people"], ask)
    from deck_engine.studio import require as RQ
    assert PERSON not in RQ.xlsx_text(clean)
    assert PERSON not in P._xlsx_hidden_text(clean)
    book = openpyxl.load_workbook(io.BytesIO(clean))
    hidden_vals = []
    for ws in book.worksheets:
        hidden = {c for c, dim in ws.column_dimensions.items() if dim.hidden}
        for row in ws.iter_rows():
            for cell in row:
                letter = openpyxl.utils.get_column_letter(cell.column)
                if letter in hidden and cell.value:
                    hidden_vals.append(str(cell.value))
    assert hidden_vals
    assert all(PERSON not in v for v in hidden_vals)


def test_plain_weekly_uses_the_range_end():
    extracted = P.extract_docx(plan_docx())
    got = P.parse_due("每周五", 2026, extracted)
    assert got["due"] == ""
    row = P.parse_due("每周五", 2026, extracted, target="完成于 01-22")
    assert row["due"] == "2026-01-22"


def test_completed_item_keeps_its_source_date():
    extracted = P.extract_docx(plan_docx())
    row, _ = P._repair_action(
        {"item": "安全课", "action": "参加安全课", "due": "01-10", "quarter": "2026年1季度",
         "status": "done", "status_quote": "已完成",
         "evidence": "签到", "evidence_quote": "安全课 01-10"},
        1, P.source_text(extracted) + "\n安全课 01-10 已完成", 2026, extracted)
    assert row["due"] == "2026-01-10"
    assert row["due"] != "2027-01-04"
    assert row["due_show"] == "2026Q1"


def test_short_quote_strips_leading_punctuation_after_labels():
    assert P._short_quote("TABLE 1: ：制度阅读签字") == "制度阅读签字"
    assert not P._short_quote(": 阅读签字").startswith(":")


def test_check_slots_reads_every_id_and_every_card():
    plan = {"source": "制度阅读 安全课", "items": [
        {"id": "P01", "item": "制度阅读", "action": "完成制度阅读", "step": "学"},
        {"id": "P02", "item": "安全课", "action": "参加安全课", "step": "学"},
    ]}
    slot_map = [
        {"id": "h1", "group": "g1", "part": "heading", "was": "", "chars_9pt": 20},
        {"id": "b1", "group": "g1", "part": "body", "was": "", "chars_9pt": 80},
        {"id": "h2", "group": "g2", "part": "heading", "was": "", "chars_9pt": 20},
        {"id": "b2", "group": "g2", "part": "body", "was": "", "chars_9pt": 80},
    ]
    fails = P._check_slots({"h1": "学", "b1": "P01 制度阅读 P99 安全课", "h2": "训", "b2": "安全课"},
                           slot_map, plan, REQUEST)
    assert any("P99" in f for f in fails)
    assert any("card g2 missing" in f or "missing item ID" in f for f in fails)


def test_two_stub_models_get_the_same_structural_gate():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan = P.apply_request(P.apply_wording(plan, P.fallback_wording(plan)), REQUEST)
    plan["source"] = P.source_text(extracted)
    plan["request"] = REQUEST

    def terse(system, prompt, need, images=None):
        got = stub_ask(system, prompt, need, images)
        if need == "slots" and isinstance(got, dict):
            got = dict(got)
            slots = {}
            for k, v in (got.get("slots") or {}).items():
                text = str(v)
                slots[k] = text if text in ("学", "训", "战") else text[:12]
            got["slots"] = slots
        return got

    def verbose(system, prompt, need, images=None):
        got = stub_ask(system, prompt, need, images)
        if need == "slots" and isinstance(got, dict):
            got = dict(got)
            caps = {}
            m = re.search(r"Slot map:\n(\[.*?\])\nActions:", prompt or "", re.S)
            if m:
                try:
                    caps = {row.get("id"): int(row.get("chars_9pt") or 40) for row in json.loads(m.group(1))}
                except ValueError:
                    caps = {}
            slots = {}
            for k, v in (got.get("slots") or {}).items():
                text = str(v)
                if text in ("学", "训", "战"):
                    slots[k] = text
                else:
                    slots[k] = (text + " 来源核对")[: max(1, caps.get(k) or 40)]
            got["slots"] = slots
        return got

    reports = []
    for ask in (terse, verbose):
        pptx = P.fill_deck(template_pptx(), dict(plan), ask, request=REQUEST)
        xlsx = P.build_xlsx(plan)
        reports.append(P.gate(pptx, xlsx, plan, template_pptx(), REQUEST))
    hard_a = sorted(reports[0].get("hard") or [])
    hard_b = sorted(reports[1].get("hard") or [])
    assert (reports[0]["ok"] and reports[1]["ok"]) or (not reports[0]["ok"] and not reports[1]["ok"])
    assert bool(hard_a) == bool(hard_b)


def test_template_merges_stay_and_contrast_uses_cell_fill():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan["request"] = REQUEST
    blob = P._swap_table(_merged_template(), plan, stub_ask)
    table = next(sh.table for sh in Presentation(io.BytesIO(blob)).slides[1].shapes if sh.has_table)
    assert table.cell(1, 0)._tc.get("rowSpan") or table.cell(2, 0)._tc.get("vMerge")
    prs = Presentation(io.BytesIO(blob))
    table = next(sh.table for sh in prs.slides[1].shapes if sh.has_table)
    luma = P._cell_fill_luma(table.cell(1, 1), P._theme_scheme(prs))
    ink = "222222" if luma >= 0.55 else "FFFFFF"
    runs = table.cell(1, 1).text_frame.paragraphs[0].runs
    assert runs
    assert str(runs[0].font.color.rgb) == ink
