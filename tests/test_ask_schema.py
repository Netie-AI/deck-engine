"""Schema, parse, lint and offline replay for model JSON answers. Invented fixture text only."""
from __future__ import annotations

import io
import json
import re
from pathlib import Path

import openpyxl
import pytest

from deck_engine.studio import ask_schema
from deck_engine.studio import kb_fill as k
from deck_engine.studio import plan_pack as P
from deck_engine.studio import require as RQ

import sys
sys.path.insert(0, str(Path(__file__).parent))
from plan_live_fixture import PLAN_ROWS, REQUEST, plan_docx, template_pptx  # noqa: E402
from plan_pack_fixture import plan_docx as pack_docx, template_pptx as pack_pptx  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "ask_replay"


def test_prompt_and_validator_share_the_same_keys():
    for need, schema in ask_schema.SCHEMAS.items():
        line = ask_schema.prompt_of(need)
        for key in schema["required"]:
            assert key in line, (need, key, line)
        example = json.loads(line.split("JSON only: ", 1)[1])
        assert ask_schema.missing(example, need) == []


def test_request_schema_does_not_ask_for_a_request_key():
    line = ask_schema.prompt_of("request")
    assert "named" in line and "xlsx_cols" in line
    assert '"request"' not in line
    raw = json.loads((FIX / "request_named.json").read_text("utf-8"))["raw"]
    got = ask_schema.unwrap(ask_schema.read(raw), "request")
    assert ask_schema.missing(got, "request") == []
    assert got["named"][0] == "摸底"


def test_wrapper_and_bare_list_and_fences():
    wrapped = json.loads((FIX / "request_wrapper.json").read_text("utf-8"))["raw"]
    got = ask_schema.unwrap(ask_schema.read(wrapped), "request")
    assert got["named"] == ["摸底", "跟岗"]
    bare = json.loads((FIX / "actions_list.json").read_text("utf-8"))["raw"]
    got = ask_schema.unwrap(ask_schema.read(bare), "actions")
    assert got["actions"][0]["item"] == "安全制度摸底"
    fenced = "here\n```json\n{\"actions\": []}\n```\n"
    assert ask_schema.unwrap(ask_schema.read(fenced), "actions") == {"actions": []}


def test_corrective_retry_names_the_missing_key(monkeypatch):
    answers = iter([
        json.loads((FIX / "actions_missing.json").read_text("utf-8"))["raw"],
        json.dumps({"actions": [{"item": "安全制度摸底"}]}),
    ])
    seen = []

    def complete(role, messages, max_tokens=8000, schema=None):
        seen.append(messages[1]["content"] if isinstance(messages[1]["content"], str) else messages[1]["content"])
        return next(answers), {}

    monkeypatch.setattr(k.provider, "complete", complete)
    monkeypatch.setattr(k.time, "sleep", lambda s: None)
    k.take_raw()
    got = k.ask("s", "read the table", need="actions")
    assert got["actions"][0]["item"] == "安全制度摸底"
    assert any("missing: actions" in (x if isinstance(x, str) else "") for x in seen)
    raws = k.take_raw()
    assert raws and raws[0]["ok"] is False
    assert "items" in raws[0]["raw"]


def test_rejected_raw_is_kept(monkeypatch):
    monkeypatch.setattr(k.provider, "complete", lambda *a, **kw: ("not json at all", {}))
    monkeypatch.setattr(k.time, "sleep", lambda s: None)
    k.take_raw()
    with pytest.raises(RuntimeError):
        k.ask("s", "p", need="request")
    raws = k.take_raw()
    assert raws and all(r["raw"] == "not json at all" for r in raws)
    assert all(r["ok"] is False for r in raws)


def test_lint_need_keys_appear_in_prompts():
    import importlib.util
    spec = importlib.util.spec_from_file_location("ask_schema_lint", Path(__file__).resolve().parents[1] / "scripts" / "ask_schema_lint.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.check() == []


def test_parse_accepts_named_without_a_request_key():
    def ask(system, prompt, need):
        assert "named" in prompt and "xlsx_cols" in prompt
        return json.loads(json.loads((FIX / "request_named.json").read_text("utf-8"))["raw"].split("```json\n", 1)[1].rsplit("\n```", 1)[0])

    got = RQ.parse(REQUEST, ask)
    assert got["named"] == ["摸底", "跟岗", "独立上站", "复盘"]
    assert got["xlsx_cols"] == ["编号", "步骤", "事项", "季度", "状态"]


def test_rules_fallback_fails_the_run_when_a_model_was_asked():
    def ask(system, prompt, need, images=None):
        return {"title": "计划"}

    with pytest.raises(P.PlanPackError, match="no usable answer"):      # no file at all: words of the rules were taken for the model's
        P.run(pack_docx(), pack_pptx(), "整理这份试用期计划", ask=ask)


def test_no_model_rules_path_still_ok():
    got = P.run(pack_docx(), pack_pptx(), "整理这份试用期计划", ask=None)
    assert got["report"]["ok"], got["report"]["fails"]
    assert not re.search(r"(?<![A-Za-z0-9])P\d{2}(?!\d)", P._pptx_all_text(got["pptx"]))      # names on the pages, no codes


def test_xlsx_reads_cutoff_and_proof_headers():
    plan, issues = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, P.extract_docx(plan_docx()))
    assert issues == []
    plan["xlsx_cols"] = ["步骤", "事项", "截止", "证明"]
    plan = P.apply_request(P.apply_wording(plan, P.fallback_wording(plan)), REQUEST)
    plan["xlsx_cols"] = ["步骤", "事项", "截止", "证明"]
    blob = P.build_xlsx(plan)
    wb = openpyxl.load_workbook(io.BytesIO(blob))
    ws = wb[wb.sheetnames[0]]
    heads = [ws.cell(2, c).value for c in range(1, 8) if ws.cell(2, c).value]
    assert heads[:4] == ["步骤", "事项", "截止", "证明"]
    assert ws.cell(3, 1).value  # step, not ID
    assert P._eval_xlsx(blob) == []
    # two open items may share a date
    plan["items"][0]["due"] = plan["items"][1]["due"] = "2026-03-18"
    plan["items"][0]["done"] = plan["items"][1]["done"] = False
    plan["source_deadlines"] = [{"iso": "2026-03-18", "raw": "03-18"}]
    blob = P.build_xlsx(plan)
    assert P.deadline_once(plan, blob) == []
    assert not any("ID link" in f or "plan header" in f for f in P._eval_xlsx(blob))


def test_fit_lines_summarises_to_the_box():
    lines = [f"P{i:02d} 事项{i}" for i in range(1, 12)]
    got = P._fit_lines(lines, {"lines_max": 3, "chars_per_line": 24})
    assert len(got) == 3
    assert got[0] == lines[0]
    assert "…" in got[-1] or "；" in got[-1]


def test_chunked_extract_asks_once_per_table():
    extracted = P.extract_docx(plan_docx())
    seen = []

    def ask(system, prompt, need, images=None):
        seen.append(prompt)
        return {"actions": [dict(r) for r in PLAN_ROWS if r["item"] in prompt]}

    plan, issues = P.ask_actions(extracted, REQUEST, ask)
    assert issues == []
    assert plan and len(plan["items"]) == 19
    assert len(seen) == len(extracted["tables"]) + 1
    assert any("PARAGRAPHS" in p for p in seen)
    assert sum(1 for p in seen if "TABLE " in p) == len(extracted["tables"])


def test_header_map_fills_every_column_when_source_has_data():
    plan, issues = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, P.extract_docx(plan_docx()))
    assert issues == []
    plan = P.apply_request(P.apply_wording(plan, P.fallback_wording(plan)), REQUEST)

    def ask(system, prompt, need, images=None):
        if need == "table" or "Fill every cell of this table" in (prompt or ""):
            heads = ["事项", "截止日期", "编号", "阶段", "行动", "可衡量目标"]
            m = re.search(r"Columns:\n(\[.*?\])\n", prompt or "", re.S)
            if m:
                try:
                    heads = json.loads(m.group(1))
                except ValueError:
                    pass
            n = 4
            nm = re.search(r"Rows:\n(\[.*?\])\nActions:", prompt or "", re.S)
            if nm:
                try:
                    n = max(1, len(json.loads(nm.group(1))))
                except ValueError:
                    pass
            rows = []
            for i in range(n):
                item = PLAN_ROWS[i]["item"]
                cells = {h: item for h in heads}
                rows.append({"category": item, "cells": cells, "id": f"P{i + 1:02d}"})
            return {"rows": rows}
        if need == "regions":
            return {"regions": [{"page": 1, "group": "g1", "step": "摸底", "order": 1}]}
        if need == "slots" or "Slot map:" in (prompt or ""):
            slots = {}
            m = re.search(r"Slot map:\n(\[.*?\])\nActions:", prompt or "", re.S)
            specs = json.loads(m.group(1)) if m else []
            for spec in specs:
                slots[spec.get("id")] = "P01 安全制度摸底"[: int(spec.get("chars_9pt") or 8)]
            return {"slots": slots}
        return {"columns": [{"header": "事项", "meaning": "item"}]}

    blob = P.fill_deck(template_pptx(), plan, ask)
    from pptx import Presentation
    table = next(sh.table for sh in Presentation(io.BytesIO(blob)).slides[1].shapes
                 if getattr(sh, "has_table", False) and sh.has_table)
    seen = set()
    filled = []
    for c in range(len(table.columns)):
        cell = table.cell(1, c)
        if cell._tc in seen or cell._tc.get("hMerge") or cell._tc.get("vMerge"):
            continue
        seen.add(cell._tc)
        filled.append(cell.text.strip())
    assert filled and all(filled), filled
