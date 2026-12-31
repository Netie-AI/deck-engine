"""Front-page live run 7: model content survives postprocessing. Invented fixture only."""
from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path

import openpyxl
from pptx import Presentation

from deck_engine.studio import plan_pack as P
from deck_engine.studio import same
from deck_engine.studio.work import desk

sys.path.insert(0, str(Path(__file__).parent))
from plan_writer import Tidy  # noqa: E402
from plan_live7_fixture import (  # noqa: E402
    CUSTOMER, MODEL_LABEL, ORG, PERSON, PLAN_ROWS, REQUEST, SHORT_LABEL, STEPS,
    plan_docx, template_pptx,
)

MODEL_SLOTS = {}


def stub_ask(system, prompt, need, images=None):
    if need == "sort" or need == "slots" and "\n\nFacts:\n" in prompt:      # the questions of plan_sort: answered from the question itself
        return Tidy()(system, prompt, need)
    ids = list(dict.fromkeys(re.findall(r"P\d{2}", prompt or ""))) or ["P01"]
    if need == "request" or ("xlsx_cols" in (prompt or "") and "named" in (prompt or "") and "Source document:" not in (prompt or "")):
        return {"named": list(STEPS), "xlsx_cols": ["编号", "步骤", "事项", "季度", "状态"],
                "n_steps": 3, "quarters": True, "no_names": True, "wants_xlsx": True, "tool": "xlsx"}
    if need == "people" or "Tag person names" in (prompt or ""):
        return {"people": [{"role": "新人", "name": PERSON, "kind": "person"},
                           {"role": "客户", "name": CUSTOMER, "kind": "customer"},
                           {"role": "组织", "name": ORG, "kind": "org"},
                           {"role": "导师", "name": "周样例", "kind": "person"}]}
    if need == "headers" or "Map each template table header" in (prompt or ""):
        return {"columns": [{"header": "类别", "meaning": "step"}, {"header": "事项", "meaning": "item"},
                            {"header": "行动", "meaning": "action"}, {"header": "季度", "meaning": "due"}]}
    if need == "regions":
        groups = []
        m = re.search(r"Regions:\n(\[.*?\])", prompt or "", re.S)
        rows = json.loads(m.group(1)) if m else []
        page1 = [r for r in rows if int(r.get("page") or 1) == 1]
        for i, spec in enumerate(rows):
            if spec in page1:
                step = STEPS[page1.index(spec) % len(STEPS)]
            else:
                step = STEPS[i % len(STEPS)]
            groups.append({"page": spec.get("page"), "group": spec.get("group"),
                           "step": step, "order": spec.get("order") or i + 1})
        return {"regions": groups}
    if need == "unname":
        text = (prompt or "").split("Text:\n", 1)[-1]
        for name, role in ((PERSON, "同事"), (CUSTOMER, "客户"), (ORG, "同事"), ("周样例", "导师")):
            text = text.replace(name, role)
        try:
            got = json.loads(text)
            if isinstance(got, dict) and (got.get("items") is not None or got.get("title") is not None):
                return got
        except ValueError:
            pass
        return {"text": text}
    if need == "table" or "Fill every cell of this table" in (prompt or ""):
        heads = ["类别", "事项", "行动", "季度"]
        m = re.search(r"Columns:\n(\[.*?\])\n", prompt or "", re.S)
        if m:
            try:
                heads = json.loads(m.group(1))
            except ValueError:
                pass
        cats = ["学", "训", "战"]
        acts = ["制度阅读 安全课", "跟岗练习", "夜间值班 独立巡检"]
        rows = []
        for i, cat in enumerate(cats):
            cells = {h: "" for h in heads}
            if heads:
                cells[heads[0]] = cat
            if len(heads) > 1:
                cells[heads[1]] = ids[min(i, len(ids) - 1)] + " " + acts[i]
            if len(heads) > 2:
                cells[heads[2]] = acts[i]
            if len(heads) > 3:
                cells[heads[3]] = "2026年1季度" if cat != "战" else "2026年2季度"
            rows.append({"category": cat, "cells": cells, "id": ids[min(i, len(ids) - 1)]})
        return {"rows": rows}
    if need == "slots" or "Slot map:" in (prompt or ""):
        slots = {}
        m = re.search(r"Slot map:\n(\[.*?\])\nActions:", prompt or "", re.S)
        rows = json.loads(m.group(1)) if m else []
        m_act = re.search(r"Actions:\n(\[.*?\])\n", prompt or "", re.S)
        acts = json.loads(m_act.group(1)) if m_act else []
        used = set()
        by_group = {}
        for spec in rows:
            sid, cap = spec.get("id"), int(spec.get("chars_9pt") or 8)
            part, role = spec.get("part") or "", spec.get("role") or ""
            if part == "title" or role == "page title":
                text = "三步计划"
            else:
                group = spec.get("group") or sid
                row = by_group.get(group)
                if row is None:
                    row = next((a for a in acts if a.get("id") not in used), None) or (acts[0] if acts else PLAN_ROWS[0])
                    by_group[group] = row
                    if row.get("id"):
                        used.add(row.get("id"))
                if part == "heading":
                    text = str(row.get("step") or MODEL_LABEL)
                else:
                    text = str(row.get("id") or "P01") + " " + str(row.get("item") or "")
            slots[sid] = text[: max(1, cap)]
        MODEL_SLOTS.clear()
        MODEL_SLOTS.update(slots)
        return {"slots": slots}
    if need == "actions" or "Source document:" in (prompt or "") or "PARAGRAPHS" in (prompt or ""):
        rows = [dict(r) for r in PLAN_ROWS if r["item"] in (prompt or "")]
        if "每周五复盘" in (prompt or "") and not any(r["item"] == "每周五复盘" for r in rows):
            rows.append({"step": "训", "item": "每周五复盘", "action": "每周五复盘", "target": "复盘记录",
                         "due": "每周五", "quarter": "2026年1季度", "status": "未开始", "status_quote": "",
                         "evidence": "复盘记录", "evidence_quote": "每周五复盘"})
        return {"actions": rows}
    wording = {i: {"item": "", "action": "", "target": ""} for i in ids}
    return {"title": "三步计划", "people": ["岗位"], "capabilities": ["安全"], "scenarios": ["巡检"],
            "actions": [f"第{n}步 {name}" for n, name in enumerate(STEPS, 1)],
            "support": ["导师复盘"], "groups": [], "wording": wording, "slots": {}}


def _deck_text(blob: bytes) -> str:
    lines = []
    for sl in Presentation(io.BytesIO(blob)).slides:
        for sh in sl.shapes:
            if getattr(sh, "has_table", False) and sh.has_table:
                for row in sh.table.rows:
                    lines.extend(c.text.strip() for c in row.cells if c.text.strip())
            elif sh.has_text_frame:
                t = sh.text_frame.text.strip()
                if t:
                    lines.append(t)
    return "\n".join(lines)


def test_model_names_are_not_dates_and_december_uses_the_earlier_year():
    assert P.iso_date("Qwen3-4B", 2026) == ""
    extracted = P.extract_docx(plan_docx())
    got = P.parse_due("12-28", 2026, extracted)
    assert got["due"] == "2025-12-28"
    weekly = P.parse_due("每周五", 2026, extracted, section="训")
    assert weekly["due"] == ""


def test_quote_matches_after_header_value_join():
    src = P.source_text(P.extract_docx(plan_docx()))
    assert P._quote_in("状态: 已完成", src)
    assert P._quote_in("已完成", src)


def test_apply_request_keeps_the_model_step_order():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan = P.apply_request(P.apply_wording(plan, P.fallback_wording(plan)), REQUEST)
    by_item = {r["item"]: r.get("step") for r in plan["items"]}
    assert by_item["夜间值班"] == "战"
    assert by_item["制度阅读"] == "学"
    assert by_item["跟岗练习"] == "训"
    # equal chunks of five rows would have put 夜间值班 in 学
    assert plan["items"][0]["step"] == "战"


def test_front_page_keeps_model_slots_and_steps(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setattr(same.ai, "ready", lambda: (False, "no model"))
    monkeypatch.setattr(desk, "ready", lambda: False)
    monkeypatch.setattr(P, "default_ask", lambda: stub_ask)
    store = tmp_path
    ch = desk.new_chat(store)
    pid, cid = ch["pid"], ch["cid"]
    paper, sample = tmp_path / "plan.docx", tmp_path / "样例.pptx"
    paper.write_bytes(plan_docx())
    sample.write_bytes(template_pptx())
    same.add_file(store, pid, "plan.docx", paper)
    same.add_file(store, pid, "样例.pptx", sample)
    plan = desk.send(store, pid, cid, REQUEST, [])
    assert plan["kind"] == "plan"
    out = desk.go(store, pid, cid, plan["id"], {})
    rd = store / "same" / "projects" / pid / "runs" / out["run"]
    meta = json.loads((rd / "run.json").read_text("utf-8"))
    report = meta["report"]
    assert (report.get("extract") or {}).get("extract") == "model"
    pptx, xlsx = (rd / "out.pptx").read_bytes(), (rd / "out.xlsx").read_bytes()
    text = _deck_text(pptx)
    assert SHORT_LABEL not in text
    assert MODEL_LABEL in text
    assert PERSON not in text                               # "no person names" bans persons; a customer is the person's own business and stays
    assert not re.search(r"P\d{2}", text)
    table = next(sh.table for sh in Presentation(io.BytesIO(pptx)).slides[1].shapes
                 if getattr(sh, "has_table", False) and sh.has_table)
    cats = [table.cell(r, 0).text.strip() for r in range(1, len(table.rows))]
    assert set("、".join(cats).split("、")) == {"学", "训", "战"}
    wb = openpyxl.load_workbook(io.BytesIO(xlsx))
    ws = wb[wb.sheetnames[0]]
    heads = [c.value for c in ws[4]]
    assert heads[:5] == ["编号", "步骤", "事项", "季度", "状态"]      # the columns the request names, first and in its order
    got, step = {}, ""
    for r in range(5, 5 + len(PLAN_ROWS)):
        step = ws.cell(r, 2).value or step                  # one group, one cell
        got[ws.cell(r, 3).value] = step
    assert got.get("夜间值班") == "战"
    assert got.get("制度阅读") == "学"
    track = wb[wb.sheetnames[1]]
    due = track.cell(4, 6).value
    assert due.year == 2026
