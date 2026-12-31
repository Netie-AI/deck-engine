"""Front-page plan pack on an invented Chinese fixture. Stub model, no fallback."""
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
from deck_engine.studio import same
from deck_engine.studio.work import desk

sys.path.insert(0, str(Path(__file__).parent))
from plan_writer import Tidy  # noqa: E402
from plan_live_fixture import (  # noqa: E402
    CONDITIONAL_ITEM, CONDITIONAL_QUOTE, PLAN_ROWS, REQUEST, RESIDUE, STEPS, XLSX_COLS,
    plan_docx, template_pptx,
)


def _ids(prompt: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"P\d{2}", prompt)))


def stub_ask(system, prompt, need, images=None):
    if need == "sort" or need == "slots" and "\n\nFacts:\n" in prompt:      # the questions of plan_sort: answered from the question itself
        return Tidy()(system, prompt, need)
    ids = _ids(prompt) or ["P01"]
    if need == "request" or ("xlsx_cols" in (prompt or "") and "named" in (prompt or "") and "Source document:" not in (prompt or "")):
        return {"named": list(STEPS), "xlsx_cols": list(XLSX_COLS), "n_steps": 4,
                "quarters": True, "wants_xlsx": True, "tool": "xlsx"}
    if need == "headers" or "Map each template table header" in (prompt or ""):
        meaning = {"事项": "item", "截止日期": "due", "编号": "id", "阶段": "phase", "行动": "action",
                   "可衡量目标": "target", "步骤": "step", "状态": "status", "证明": "evidence", "证据": "evidence"}
        heads = ["事项", "截止日期", "编号", "阶段", "行动", "可衡量目标"]
        m = re.search(r"Headers:\s*(\[.*?\])", prompt or "")
        if m:
            try:
                heads = json.loads(m.group(1))
            except ValueError:
                pass
        return {"columns": [{"header": h, "meaning": meaning.get(h, "item")} for h in heads]}
    if need == "people" or "Tag person names" in (prompt or ""):
        return {"people": [{"role": "新人", "name": "陈样例", "kind": "person"},
                           {"role": "导师", "name": "刘样例", "kind": "person"},
                           {"role": "主管", "name": "吴样例", "kind": "person"}]}
    if need == "slots" or "Slot map:" in (prompt or ""):
        slots = {}
        m = re.search(r"Slot map:\n(\[.*?\])\nActions:", prompt or "", re.S)
        rows = json.loads(m.group(1)) if m else []
        body_n = 0
        head_n = 0
        used_ids = set()
        pending = {}
        ordered = [s for s in rows if (s.get("part") or "") in ("title", "heading") or (s.get("role") or "") == "page title"]
        ordered += [s for s in rows if s not in ordered]
        for spec in ordered:
            sid, cap = spec.get("id"), int(spec.get("chars_9pt") or 8)
            part, role = spec.get("part") or "", spec.get("role") or ""
            if part == "title" or role == "page title":
                text = "站点学员两页计划"
            elif part == "heading":
                m_act = re.search(r"Actions:\n(\[.*?\])\n", prompt or "", re.S)
                acts = json.loads(m_act.group(1)) if m_act else []
                step = STEPS[head_n % 4]
                row = next((a for a in acts if a.get("step") == step and a.get("id") not in used_ids), None)
                row = row or next((a for a in acts if a.get("id") not in used_ids), None)
                text = step if head_n < 4 else f"{step}{head_n}"
                if row and row.get("id"):
                    used_ids.add(row.get("id"))
                    pending[spec.get("group") or sid] = row
                head_n += 1
            else:
                m_act = re.search(r"Actions:\n(\[.*?\])\n", prompt or "", re.S)
                acts = json.loads(m_act.group(1)) if m_act else []
                group = spec.get("group") or ""
                row = pending.get(group)
                if row is None:
                    mates = [s for s in rows if s.get("group") == group and s.get("part") == "heading"]
                    heading = slots.get(mates[0]["id"]) if mates else ""
                    if not heading:
                        heading = next((slots.get(s["id"]) or "" for s in reversed(rows)
                                        if s.get("part") == "heading" and slots.get(s["id"])), "")
                    step = next((s for s in STEPS if s == heading or s in (heading or "")), "")
                    row = next((a for a in acts if a.get("step") == step and a.get("id") not in used_ids), None)
                    row = row or next((a for a in acts if a.get("id") not in used_ids), None) or (acts[0] if acts else PLAN_ROWS[0])
                    if row.get("id"):
                        used_ids.add(row.get("id"))
                text = str(row.get("id") or ids[body_n % len(ids)]) + " " + str(row.get("item") or "")
                body_n += 1
            slots[sid] = text[: max(1, cap)]
        return {"slots": slots}
    if need == "regions":
        groups = []
        m = re.search(r"Regions:\n(\[.*?\])\nSlot map:", prompt or "", re.S)
        rows = json.loads(m.group(1)) if m else []
        page1 = [r for r in rows if int(r.get("page") or 1) == 1]
        for i, spec in enumerate(rows):
            step = STEPS[page1.index(spec) % len(STEPS)] if spec in page1 else STEPS[i % len(STEPS)]
            groups.append({"page": spec.get("page"), "group": spec.get("group"),
                           "step": step, "order": spec.get("order") or i + 1})
        return {"regions": groups}
    if need == "unname":
        text = (prompt or "").split("Text:\n", 1)[-1]
        for name, role in (("陈样例", "同事"), ("刘样例", "导师"), ("吴样例", "导师")):
            text = text.replace(name, role)
        try:
            got = json.loads(text)
            if isinstance(got, dict) and (got.get("items") is not None or got.get("title") is not None):
                return got
        except ValueError:
            pass
        return {"text": text}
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
            item = PLAN_ROWS[i]["item"] if i < len(PLAN_ROWS) else PLAN_ROWS[0]["item"]
            cells = {h: "" for h in heads}
            for h in heads:
                if h in ("事项", "Item"):
                    cells[h] = item
                elif h in ("编号", "ID"):
                    cells[h] = ids[i % len(ids)]
                elif h in ("阶段", "步骤"):
                    cells[h] = STEPS[i % 4]
                elif h in ("行动", "Action"):
                    cells[h] = item
                elif "截止" in h or h in ("季度", "Quarter"):
                    cells[h] = "2026年1季度"
                else:
                    cells[h] = item
            rows.append({"category": STEPS[i % 4], "cells": cells, "id": ids[i % len(ids)]})
        return {"rows": rows}
    if need == "actions" or "Source document:" in (prompt or "") or "PARAGRAPHS" in (prompt or ""):
        rows = [dict(r) for r in PLAN_ROWS if r["item"] in (prompt or "")]
        if not rows and "PARAGRAPHS" in (prompt or ""):
            rows = []
        return {"actions": rows}
    if need in ("title", "wording") or "Word and group this plan" in (prompt or ""):
        wording = {i: {"item": "", "action": "", "target": ""} for i in ids}
        return {
            "title": "站点学员两页计划",
            "people": ["岗位 站点学员"],
            "capabilities": ["安全作业"],
            "scenarios": ["机房巡检"],
            "actions": [f"第{n}步 {name}" for n, name in enumerate(STEPS, 1)],
            "support": ["导师每周复盘"],
            "groups": [{"phase": "第一阶段", "ids": ids[:1]}],
            "wording": wording,
            "slots": {},
        }
    if need == "cards" or "Fill these template cards" in (prompt or ""):
        cards = {}
        for m in re.finditer(r'"card":\s*"([^"]+)"', prompt):
            cid = m.group(1)
            cards[cid] = {"name": f"要点{len(cards) + 1}", "lines": [f"{ids[len(cards) % len(ids)]} 事项{len(cards) + 1}"], "src": []}
        if not cards:
            cards = {"c1": {"name": "要点1", "lines": [f"{ids[0]} 跟岗事项"], "src": []}}
        return {"cards": cards}
    wording = {i: {"item": "", "action": "", "target": ""} for i in ids}
    return {
        "title": "站点学员两页计划",
        "people": ["岗位 站点学员"],
        "capabilities": ["安全作业"],
        "scenarios": ["机房巡检"],
        "actions": [f"第{n}步 {name}" for n, name in enumerate(STEPS, 1)],
        "support": ["导师每周复盘"],
        "groups": [{"phase": "第一阶段", "ids": ids[:1]}],
        "wording": wording,
        "slots": {},
    }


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


def test_parse_reads_slash_steps_and_table_columns():
    need = RQ.parse(REQUEST)
    assert need["named"] == list(STEPS)
    assert need["xlsx_cols"] == list(XLSX_COLS)
    free = RQ.parse("按 懂行业/懂作战/懂战略/懂交付 四步，第1张表 步骤/ID/事项/季度/状态")
    assert free["named"] == ["懂行业", "懂作战", "懂战略", "懂交付"]
    assert free["xlsx_cols"] == ["步骤", "ID", "事项", "季度", "状态"]


def test_month_day_dates_use_the_document_year():
    assert P.iso_date("02-26", 2026) == "2026-02-26"
    assert P.iso_date("2/26", 2026) == "2026-02-26"
    assert P.iso_date("01-20", 2026) == "2026-01-20"
    got = P.extract_docx(plan_docx())
    rows = P.deadline_rows(got)
    assert len(rows) == 19
    assert all(r["iso"].startswith("2026-") for r in rows)
    assert any(r["raw"] in ("02-26", "2/26") for r in rows)


def test_conditional_pass_is_not_done():
    assert not P._is_done_status(CONDITIONAL_QUOTE)
    assert not P._is_done_status("笔试通过后开始")
    plan, issues = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, P.extract_docx(plan_docx()))
    assert issues == []
    row = next(r for r in plan["items"] if r["item"] == CONDITIONAL_ITEM)
    assert not row["done"]
    assert row["status"] != "已完成"


def test_ask_wording_sends_the_request_and_keeps_the_error_text():
    plan = P.build_plan(P.extract_docx(plan_docx()))
    seen = []

    def ask(system, prompt, need):
        seen.append(prompt)
        raise RuntimeError("provider said the quota is gone")

    words, rep = P.ask_wording(plan, ask, request=REQUEST)
    assert REQUEST in seen[0]
    assert any("provider said the quota is gone" in x for x in rep["issues"])
    assert words["title"]


def test_default_ask_does_not_require_a_plan_key(monkeypatch):
    from deck_engine.studio.cases import ai
    monkeypatch.setattr(ai, "ready", lambda: (True, "stub"))
    seen = {}

    def fake(system, prompt, max_tokens=8000, need=None, images=None):
        seen["need"] = need
        return {"title": "站点学员两页计划", "wording": {}, "people": ["岗位"]}

    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", fake)
    ask = P.default_ask()
    got = ask("sys", "prompt", "plan")
    assert seen["need"] is None
    assert got["title"] == "站点学员两页计划"


def test_build_plan_keeps_phases_steps_and_passed_exams():
    plan = P.build_plan(P.extract_docx(plan_docx()))
    assert [p["name"] for p in plan["phases"]] == ["第一阶段", "第二阶段", "第三阶段", "第四阶段"]
    assert plan["steps"][:4] == list(STEPS)
    names = [r["item"] for r in plan["items"]]
    assert "2026-01-20" not in names
    assert "安全制度摸底" in names
    exam = next(r for r in plan["items"] if r["item"] == "安全考试")
    assert exam["done"] and exam["status"] == "已完成"
    assert "参加安全考试并达到及格线" not in exam["action"]
    course = next(r for r in plan["items"] if r["item"] == "入职安全课")
    assert course["done"]
    assert "参加入职安全课并签到" not in course["action"]
    hold = next(r for r in plan["items"] if r["item"] == CONDITIONAL_ITEM)
    assert not hold["done"]
    assert hold["due"] == "2026-03-22"


def test_nineteen_items_fit_the_small_table():
    plan, issues = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, P.extract_docx(plan_docx()))
    assert issues == []
    plan = P.apply_request(P.apply_wording(plan, P.fallback_wording(plan)), REQUEST)
    pptx = P.fill_deck(template_pptx(), plan)
    table = next(sh.table for sh in Presentation(io.BytesIO(pptx)).slides[1].shapes
                 if getattr(sh, "has_table", False) and sh.has_table)
    data = [table.rows[i] for i in range(1, len(table.rows)) if any(c.text.strip() for c in table.rows[i].cells)]
    assert 1 <= len(data) <= 4
    assert table.cell(1, 0).text.strip() != "旧表事项甲"
    assert len(plan["items"]) == 19


def test_front_page_plan_and_go_uses_the_model(tmp_path, monkeypatch):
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
    assert plan["brief"]["pages"] == 2
    assert plan["brief"]["way"] == "same"
    assert plan["brief"].get("kind") != "probation"
    assert "How this kind of file is made here" not in (plan["brief"].get("request") or "")
    assert "Workspace files" not in (plan["brief"].get("request") or "")
    out = desk.go(store, pid, cid, plan["id"], {})
    rd = store / "same" / "projects" / pid / "runs" / out["run"]
    meta = json.loads((rd / "run.json").read_text("utf-8"))
    assert meta["request"] == REQUEST or meta["request"].startswith(REQUEST)
    assert "How this kind of file is made here" not in meta["request"]
    assert "Workspace files" not in meta["request"]
    report = meta["report"]
    model = report.get("model") or {}
    assert model.get("model") != "fallback", model
    assert (report.get("extract") or {}).get("extract") == "model" or model.get("extract") == "model"
    assert (model.get("calls") or 0) >= 1
    pptx, xlsx = (rd / "out.pptx").read_bytes(), (rd / "out.xlsx").read_bytes()
    text = _deck_text(pptx)
    for step in STEPS:
        assert step in text, step
    for bit in RESIDUE:
        assert bit not in text, bit
    labels = {"人员", "能力", "场景", "关键行动", "支持", "本周重点", "补充说明"}
    cards = []
    slide1 = Presentation(io.BytesIO(pptx)).slides[0]
    for sh in slide1.shapes:
        if sh.has_text_frame:
            t = sh.text_frame.text.strip()
            if t and t not in labels:
                cards.append(t)
    assert cards.count("站点学员两页计划") <= 1
    assert len(cards) == len(set(cards)), cards
    assert P._shape_overflow(pptx) == []
    assert P._under_9pt(pptx) == []
    prs = Presentation(io.BytesIO(pptx))
    table = next(sh.table for sh in prs.slides[1].shapes if getattr(sh, "has_table", False) and sh.has_table)
    heads = [c.text.strip() for c in table.rows[0].cells]
    assert heads[0] == "事项"
    assert table.cell(1, 0).text.strip() != "旧表事项甲"
    data = [table.rows[i] for i in range(1, len(table.rows)) if any(c.text.strip() for c in table.rows[i].cells)]
    assert len(data) < 19
    wb = openpyxl.load_workbook(io.BytesIO(xlsx))
    ws = wb[wb.sheetnames[0]]
    assert [ws.cell(4, c).value for c in range(1, 6)] == list(XLSX_COLS)
    items = [ws.cell(r, 3).value for r in range(5, 24)]
    assert all(re.fullmatch(r"20\d\d Q[1-4]", ws.cell(r, 4).value or "2026 Q1") for r in range(5, 24))
    track = wb[wb.sheetnames[1]]
    state = {track.cell(r, 11).value: track.cell(r, 7).value for r in range(4, 23)}
    assert len(items) == 19
    assert "安全考试" in items
    assert state["安全考试"] == "已完成" and state[CONDITIONAL_ITEM] != "已完成"
    assert report.get("fidelity") is not None
    raw_dir = rd / "model"
    assert raw_dir.is_dir() and list(raw_dir.glob("*.json"))
    need = RQ.parse(REQUEST)
    assert need["named"] == list(STEPS)
    assert need["xlsx_cols"] == list(XLSX_COLS)
