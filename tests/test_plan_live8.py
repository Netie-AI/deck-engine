"""Live run 8: table cells, residue, capacity, extract, xlsx, dates, gate. Invented fixture only."""
from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path

import openpyxl
from pptx import Presentation

from deck_engine.studio import plan_pack as P
from deck_engine.studio import require as RQ
from deck_engine.studio.deck_like import Sample

sys.path.insert(0, str(Path(__file__).parent))
from plan_live7_fixture import (  # noqa: E402
    ORG, PLAN_ROWS, REQUEST, plan_docx, template_pptx,
)


def test_date_token_catches_month_day_and_skips_model_names():
    assert RQ.DATE.search("截止 04-18")
    assert RQ.DATE.search("2026-01-16")
    assert not RQ.DATE.search("Qwen3-4B")


def test_october_before_a_january_plan_stays_in_the_earlier_year():
    extracted = P.extract_docx(plan_docx())
    got = P.parse_due("10-15", 2026, extracted)
    assert got["due"] == "2025-10-15"
    assert P.parse_due("12-28", 2026, extracted)["due"] == "2025-12-28"


def test_model_quarter_wins_over_code_inference():
    extracted = P.extract_docx(plan_docx())
    row, _ = P._repair_action(
        {"item": "制度阅读", "action": "完成制度阅读", "due": "01-16", "quarter": "2026年2季度",
         "status": "未开始", "status_quote": "未开始", "evidence": "阅读签字", "evidence_quote": "制度阅读"},
        1, P.source_text(extracted), 2026, extracted)
    assert row["due_show"] == "2026Q2"


def test_table_chunk_sends_outline_not_every_paragraph():
    extracted = P.extract_docx(plan_docx())
    chunk = P._table_chunk(extracted, extracted["tables"][1], 2)
    assert "OUTLINE:" in chunk
    assert "每周五复盘" not in chunk
    assert "TABLE 2:" in chunk
    assert "HEADINGS:" not in chunk


def test_section_heading_is_not_an_action_and_steps_stay_named():
    extracted = P.extract_docx(plan_docx())
    rows = [dict(r) for r in PLAN_ROWS]
    rows.append({"step": "", "item": "周期：2026-01-06 至 2026-06-26", "action": "",
                 "due": "", "status": "未开始", "status_quote": "", "evidence": "", "evidence_quote": ""})
    rows.append({"step": "学", "item": "第一阶段", "action": "完成制度阅读",
                 "due": "2026-01-06 至 2026-02-14", "status": "未开始", "status_quote": "",
                 "evidence": "阅读签字", "evidence_quote": "制度阅读"})

    def ask(system, prompt, need, images=None):
        return {"actions": rows}

    plan, issues = P.ask_actions(extracted, REQUEST, ask)
    items = [r["item"] for r in plan["items"]]
    assert "周期：2026-01-06 至 2026-06-26" not in items
    assert "第一阶段" in items
    assert all(r.get("step") in ("学", "训", "战") for r in plan["items"])


def test_slot_map_hides_template_text_and_capacity_uses_the_box():
    sample = Sample(template_pptx())
    slots = P._slot_map(sample)
    assert slots
    public = P._slot_public(slots)
    assert all("was" not in s for s in public)
    assert all(s.get("example_note") == "form only, never copy" for s in public)
    assert any(s.get("part") == "heading" for s in public)
    assert any(s.get("part") == "body" for s in public)
    body = next(x for p in sample.pages for x in p["slots"] if x.kind == "text" and x.rect[3] > 40)
    cap = P._slot_capacity(body)
    naive = int(body.rect[2] / 14) * int(body.rect[3] / (14 * 1.2))
    assert cap["chars"] <= naive


def test_similar_template_text_is_rejected_unless_the_source_holds_it():
    plan = {"source": "制度阅读", "items": [{"id": "P01", "item": "制度阅读", "action": "完成制度阅读"}]}
    slot_map = [{"id": "s1", "was": "模板旧句：请在此填写本周进展", "chars_9pt": 40}]
    fails = P._check_slots({"s1": "模板旧句：请在此填写本周进展"}, slot_map, plan, REQUEST)
    assert any("similar" in f or "leftover" in f for f in fails)
    ok = P._check_slots({"s1": "P01 制度阅读"}, slot_map, plan, REQUEST)
    assert not any("similar" in f for f in ok)


def test_xlsx_keeps_quarter_and_hides_the_full_quote():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan = P.apply_request(P.apply_wording(plan, P.fallback_wording(plan)), REQUEST)
    blob = P.build_xlsx(plan)
    wb = openpyxl.load_workbook(io.BytesIO(blob))
    ws = wb[wb.sheetnames[0]]
    heads = [ws.cell(2, c).value for c in range(1, 16) if ws.cell(2, c).value]
    assert "季度" in heads
    q_i = heads.index("季度") + 1
    assert re.search(r"20\d{2}Q[1-4]", str(ws.cell(3, q_i).value))
    assert "12-28" not in str(ws.cell(3, q_i).value)
    assert "原文" in heads
    hidden = [h for h in heads if h in ("行动", "可衡量目标", "证据")]
    assert hidden == []
    track = wb[wb.sheetnames[1]]
    done_on = track.cell(3, 5).value
    if done_on:
        assert "季度" not in str(done_on)


def test_people_tags_the_invented_org_when_names_are_dropped():
    extracted = P.extract_docx(plan_docx())
    names = [p["name"] for p in P._people(extracted)]
    assert ORG in names


def test_gate_flags_empty_table_cells_and_rewritten_titles():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan = P.apply_request(P.apply_wording(plan, P.fallback_wording(plan)), REQUEST)
    pptx = P.fill_deck(template_pptx(), plan)
    table = next(sh.table for sh in Presentation(io.BytesIO(pptx)).slides[1].shapes
                 if getattr(sh, "has_table", False) and sh.has_table)
    assert table.cell(1, 0).text.strip() in ("学", "训", "战")
    text = "\n".join(sh.text_frame.text for sl in Presentation(io.BytesIO(pptx)).slides
                     for sh in sl.shapes if sh.has_text_frame)
    assert re.search(r"P\d{2}", text)
