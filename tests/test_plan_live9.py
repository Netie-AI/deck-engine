"""Live run 9: names, done enum, table categories, ID match. Invented fixture only."""
from __future__ import annotations

import io
import sys
from pathlib import Path

from pptx import Presentation

from deck_engine.studio import plan_pack as P

sys.path.insert(0, str(Path(__file__).parent))
from plan_live7_fixture import PERSON, PLAN_ROWS, REQUEST, plan_docx, template_pptx  # noqa: E402
from test_plan_live7 import stub_ask  # noqa: E402


def test_partial_done_is_not_done():
    extracted = P.extract_docx(plan_docx())
    row, _ = P._repair_action(
        {"item": "制度阅读", "action": "完成制度阅读", "due": "01-16", "quarter": "2026年1季度",
         "status": "部分完成", "status_quote": "部分完成",
         "evidence": "阅读签字", "evidence_quote": "制度阅读"},
        1, P.source_text(extracted) + "\n部分完成", 2026, extracted)
    assert row["done"] is False
    assert row["status"] != "已完成"
    assert P._is_done_status("部分完成") is False
    assert P._is_done_status("未完成") is False
    assert P._is_done_status("待完成") is False
    assert P._is_done_status("完成后") is False


def test_name_in_the_model_title_is_scrubbed():
    def ask(system, prompt, need, images=None):
        got = stub_ask(system, prompt, need, images)
        if need in ("title", "wording") or (isinstance(got, dict) and got.get("title") == "三步计划"):
            got = dict(got)
            got["title"] = f"{PERSON}三步计划"
        if need == "sort" and "name " + PERSON not in prompt:      # the title is asked again, by the model, not cut by the code
            got["title"] = f"{PERSON}三步计划"
        return got

    got = P.run(plan_docx(), template_pptx(), REQUEST, ask=ask)
    from deck_engine.studio import require as RQ
    blob = RQ.pptx_text(got["pptx"]) + "\n" + RQ.xlsx_text(got["xlsx"])
    assert PERSON not in blob
    assert PERSON not in ((got["plan"].get("words") or {}).get("title") or "")


def test_id_text_mismatch_is_caught():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    slot_map = [{"id": "s1", "part": "body", "was": "", "chars_9pt": 40}]
    fails = P._check_slots({"s1": "P01 制度阅读"}, slot_map, plan, REQUEST)
    assert any("does not match" in f for f in fails)
    ok = P._check_slots({"s1": f"{plan['items'][0]['id']} {plan['items'][0]['item']}"}, slot_map, plan, REQUEST)
    assert not any("does not match" in f or "missing item ID" in f for f in ok)


def test_page_two_maps_to_template_categories():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan = P.apply_request(P.apply_wording(plan, P.fallback_wording(plan)), REQUEST)
    plan["request"] = REQUEST
    pptx = P.fill_deck(template_pptx(), plan, stub_ask, request=REQUEST)
    table = next(sh.table for sh in Presentation(io.BytesIO(pptx)).slides[1].shapes
                 if getattr(sh, "has_table", False) and sh.has_table)
    cats = [table.cell(r, 0).text.strip() for r in range(1, len(table.rows))]
    assert cats[:3] == ["学", "训", "战"]
    assert "用季度" not in " ".join(table.cell(r, c).text for r in range(len(table.rows)) for c in range(len(table.columns)))


def test_conversion_without_a_date_does_not_invent_a_quarter():
    extracted = P.extract_docx(plan_docx())
    row, _ = P._repair_action(
        {"item": "每周五复盘", "action": "每周五复盘", "due": "转正前", "quarter": "2027年4季度",
         "status": "未开始", "status_quote": "未开始",
         "evidence": "复盘记录", "evidence_quote": "每周五复盘"},
        1, P.source_text(extracted) + "\n每周五复盘 转正前", 2026, extracted)
    assert row["due"] == ""
    assert row["due_raw"] == "转正前"
    assert row["due_show"] == ""
    assert "2027" not in (row["due_show"] or "")


def test_month_only_keeps_the_raw_text_and_a_quarter():
    extracted = P.extract_docx(plan_docx())
    got = P.parse_due("3月", 2026, extracted)
    assert got["due"] == ""
    assert got["due_raw"] == "3月"
    assert "3月" in got["due_show"]
    assert "2026Q1" in got["due_show"]
