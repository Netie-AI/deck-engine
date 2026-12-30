"""Offline replay of live-run-6 shaped answers. Invented fixture text only."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from deck_engine.studio import ask_schema
from deck_engine.studio import kb_fill as k
from deck_engine.studio import plan_pack as P
from deck_engine.studio import require as RQ

sys.path.insert(0, str(Path(__file__).parent))
from plan_live_fixture import PLAN_ROWS, REQUEST, STEPS, plan_docx, template_pptx  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "ask_replay"
SHAPED = json.loads((FIX / "live6_actions.json").read_text("utf-8"))["actions"]


def _replay_rows():
    by = {r["item"]: dict(r) for r in PLAN_ROWS}
    for row in SHAPED:
        by[row["item"]] = {**by.get(row["item"], {}), **row}
    return list(by.values())


def test_parse_due_keeps_milestone_range_and_weekly():
    extracted = P.extract_docx(plan_docx())
    year = 2026
    mile = P.parse_due("转正前", year, extracted)
    assert mile["due_raw"] == "转正前"
    assert mile["due"] == ""
    assert mile["due_show"] == ""
    ranged = P.parse_due("12-28 至 01-03", year, extracted)
    assert ranged["due"] == "2027-01-03"
    weekly = P.parse_due("每周五", year, extracted)
    assert weekly["due"] == ""
    weekly = P.parse_due("每周五", year, extracted, target="01-08、01-15、01-22")
    assert weekly["due"] == "2026-01-22"
    assert weekly["due"] == weekly["due_last"]
    raw = P.parse_due("尽快安排", year, extracted)
    assert raw["due"] == ""
    assert raw["due_raw"] == "尽快安排"


def test_unknown_status_without_quote_is_not_started():
    extracted = P.extract_docx(plan_docx())
    plan, issues = P.validate_actions({"actions": _replay_rows()}, extracted)
    assert plan and plan["items"]
    unknown = next(r for r in plan["items"] if r["item"] == "安全制度摸底")
    assert unknown["status"] == "未知"
    assert not unknown["done"]
    assert any("status is not one of" in x for x in issues)
    done = next(r for r in plan["items"] if r["item"] == "安全考试")
    assert done["done"]
    mile = next(r for r in plan["items"] if r["item"] == "岗位职责核对")
    assert mile["due_raw"] == "转正前"
    ranged = next(r for r in plan["items"] if r["item"] == "机房跟岗一周")
    assert ranged["due"] == "2027-01-03"
    weekly = next(r for r in plan["items"] if r["item"] == "导师复盘会")
    assert weekly.get("due_raw") == "每周五"
    assert weekly.get("due") == ""


def test_replay_shaped_extract_does_not_fall_back_to_rules():
    extracted = P.extract_docx(plan_docx())
    rows = _replay_rows()
    seen = []

    def ask(system, prompt, need, images=None):
        seen.append(need)
        if need == "actions" or "Source document:" in (prompt or ""):
            return {"actions": [r for r in rows if r["item"] in (prompt or "")]}
        return {"actions": rows}

    plan, rep = P.make_plan(extracted, REQUEST, ask)
    assert rep["extract"] == "model"
    assert rep.get("ok") is True
    assert "rules-fallback" not in str(rep)
    assert len(plan["items"]) >= 19
    assert all(r["status"] != "已完成" or r.get("done") for r in plan["items"])
    unknown = next(r for r in plan["items"] if r["item"] == "安全制度摸底")
    assert unknown["status"] == "未知" and not unknown["done"]


def test_truncated_is_not_reported_as_missing_keys(monkeypatch):
    cut = json.loads((FIX / "live6_truncated.json").read_text("utf-8"))
    answers = iter([
        (cut["raw"], {"stop_reason": "max_tokens"}),
        (json.dumps({"title": "站点学员两页计划", "wording": {}}), {}),
    ])

    def complete(role, messages, max_tokens=8000, schema=None):
        return next(answers)

    monkeypatch.setattr(k.provider, "complete", complete)
    monkeypatch.setattr(k.time, "sleep", lambda s: None)
    k.take_raw()
    got = k.ask("s", "word the plan", need="wording")
    assert got["title"] == "站点学员两页计划"
    raws = k.take_raw()
    assert raws[0]["ok"] is False
    assert raws[0]["error"] == "truncated"
    assert "missing" not in (raws[0].get("error") or "")


def test_empty_response_retries_once_with_backoff(monkeypatch):
    calls = {"n": 0}

    def complete(role, messages, max_tokens=8000, schema=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("the provider returned no text")
        return json.dumps({"cards": {"c1": {"name": "要点", "lines": ["P01 事项"], "src": []}}}), {}

    slept = []
    monkeypatch.setattr(k.provider, "complete", complete)
    monkeypatch.setattr(k.time, "sleep", lambda s: slept.append(s))
    k.take_raw()
    got = k.ask("s", "fill cards", need="cards")
    assert got["cards"]["c1"]["name"] == "要点"
    assert calls["n"] == 2
    assert slept and slept[0] >= 2
    raws = k.take_raw()
    assert raws[0]["error"] == "empty"


def test_xlsx_cutoff_holds_the_date_and_tracking_points_to_action():
    extracted = P.extract_docx(plan_docx())
    plan, _issues = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan = P.apply_request(P.apply_wording(plan, P.fallback_wording(plan)), REQUEST)
    plan["xlsx_cols"] = ["步骤", "事项", "截止", "季度", "证明"]
    blob = P.build_xlsx(plan)
    import io
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(blob))
    ws = wb[wb.sheetnames[0]]
    heads = [ws.cell(2, c).value for c in range(1, 8) if ws.cell(2, c).value]
    assert "截止" in heads and "季度" in heads
    due_i = heads.index("截止") + 1
    q_i = heads.index("季度") + 1
    assert str(ws.cell(3, due_i).value).startswith("2026-")
    assert "Q" in str(ws.cell(3, q_i).value)
    track = wb[wb.sheetnames[1]]
    formula = str(track.cell(3, 2).value or "")
    assert formula.startswith("=")
    act = next((i for i, h in enumerate([ws.cell(2, c).value for c in range(1, 16)], 1) if h in ("行动", "Action")), 0)
    if act:
        from openpyxl.utils import get_column_letter
        assert get_column_letter(act) in formula


def test_gate_checks_each_step_on_the_pages():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan = P.apply_request(P.apply_wording(plan, P.fallback_wording(plan)), REQUEST)
    plan["source"] = P.source_text(extracted)
    pptx = P.fill_deck(template_pptx(), plan)
    xlsx = P.build_xlsx(plan)
    pages = RQ.pptx_pages(pptx)
    assert len(pages) == 2
    faults = RQ.check_pages(pages, RQ.parse(REQUEST))
    assert faults == [], faults
    for step in STEPS:
        assert any(step in p for p in pages), step
    report = P.gate(pptx, xlsx, plan, template_pptx(), REQUEST)
    leftover = [f for f in report["fails"] if "leftover template" in f]
    assert leftover == [], leftover


def test_narrow_label_boxes_do_not_take_a_list():
    spec = P._cap_9pt(40, 18)
    assert spec["lines_max"] >= 1
    lines = P._fit_lines(["P01 安全制度摸底", "P02 岗位职责核对", "P03 机房路线熟悉"], spec)
    assert len(lines) <= spec["lines_max"]
    assert all("；" not in x or len(x) <= spec["chars_per_line"] + 1 for x in lines)
