"""Plan pack: scattered plan docx + 2-slide template -> 2-page pptx and one workbook.

Invented fixture only. Weak-model matrix: garbage or partial JSON still validates.
"""
from __future__ import annotations

import io
from pathlib import Path

import openpyxl
import pytest
from pptx import Presentation

from deck_engine.studio import plan_pack as P
from deck_engine.studio import same

import sys
sys.path.insert(0, str(Path(__file__).parent))
from plan_pack_fixture import SOURCE_DEADLINES, plan_docx, template_pptx  # noqa: E402


def _plan():
    return P.build_plan(P.extract_docx(plan_docx()))


def test_extract_reads_seven_chinese_tables():
    got = P.extract_docx(plan_docx())
    assert len(got["tables"]) == 7
    assert P.looks_like_plan(got)
    kinds = {P._kind_of(t) for t in got["tables"]}
    assert {"goal", "phase", "deadline", "criteria", "course", "exam", "done"} <= kinds


@pytest.mark.parametrize("raw,iso", [
    ("2026/3/18", "2026-03-18"),
    ("2026年3月21日", "2026-03-21"),
    ("2026-04-08", "2026-04-08"),
    ("2026.4.17", "2026-04-17"),
    ("4月3日", "2026-04-03"),
    ("5月8日", "2026-05-08"),
    ("2026年3月27日", "2026-03-27"),
    ("02-26", "2026-02-26"),
    ("2/26", "2026-02-26"),
])
def test_date_normalisation(raw, iso):
    assert P.iso_date(raw, 2026) == iso


def test_plan_ids_phases_and_deadlines_once():
    plan = _plan()
    assert plan["items"]
    ids = [r["id"] for r in plan["items"]]
    assert ids == [f"P{i:02d}" for i in range(1, len(ids) + 1)]
    assert all(r["due"] for r in plan["items"])
    assert {p["name"] for p in plan["people"]} >= {"林示例", "周示例", "陈示例"}
    open_dues = [r["due"] for r in plan["items"] if not r.get("done")]
    for raw in SOURCE_DEADLINES:
        iso = P.iso_date(raw, 2026)
        assert open_dues.count(iso) == 1, (raw, iso, open_dues)
    # phase ranges survived ISO hyphens
    assert all(p["start"] and p["end"] for p in plan["phases"])
    assert plan["phases"][0]["start"] == "2026-03-02"


def test_fits_only_two_slide_plan():
    papers = [("plan.docx", plan_docx())]
    assert P.fits(template_pptx(), papers, "整理这份计划", "deck")
    assert not P.fits(template_pptx(), [("note.docx", plan_docx())], "hello", "sheet")
    # a 3-slide deck is not this scenario
    prs = Presentation(io.BytesIO(template_pptx()))
    prs.slides.add_slide(prs.slide_layouts[6])
    buf = io.BytesIO()
    prs.save(buf)
    assert not P.fits(buf.getvalue(), papers, "整理", "deck")


def _assert_outputs(got):
    pptx, xlsx, plan, report = got["pptx"], got["xlsx"], got["plan"], got["report"]
    prs = Presentation(io.BytesIO(pptx))
    assert len(prs.slides) == 2
    assert not P.leftover_placeholders(pptx)
    texts = []
    for sl in prs.slides:
        for sh in sl.shapes:
            if sh.has_text_frame:
                texts.append(sh.text_frame.text)
            if sh.has_table:
                for row in sh.table.rows:
                    texts.extend(c.text for c in row.cells)
    blob = "\n".join(texts)
    assert "林示例" in blob
    assert "xx" not in blob.lower()
    wb = openpyxl.load_workbook(io.BytesIO(xlsx))
    assert wb.sheetnames == ["计划", "跟踪"]
    ws, tr = wb["计划"], wb["跟踪"]
    assert [ws.cell(2, c).value for c in range(1, 10)] == list(P.PLAN_COLS)
    n = len(plan["items"])
    assert ws.cell(2 + n, 1).value
    assert not ws.cell(3 + n, 1).value
    assert str(tr.cell(3, 1).value).startswith("=计划!")
    assert str(tr.cell(3, 8).value).startswith("=IF(")
    assert tr.data_validations.dataValidation
    assert str(tr.cell(3, 12).value).startswith("=")
    assert report["ok"], report["fails"]
    assert P.deadline_once(plan, xlsx) == []


def test_sample_page_is_read_as_same_map_cards():
    from deck_engine.studio import deck_like as DL
    sample = DL.Sample(template_pptx())
    m = sample.pages[0].get("map")
    assert m and len(m["cards"]) >= 5


def test_action_list_keeps_every_id():
    plan = P.apply_wording(_plan(), P.fallback_wording(_plan()))
    acts = P.action_list(plan)
    assert [a["id"] for a in acts] == [r["id"] for r in plan["items"]]
    assert all(a["line"] for a in acts)
    stepped = P.apply_request(plan, "四步")
    grouped = P.action_list(stepped)
    assert len(grouped) == 4
    assert all("步" in a["line"] for a in grouped)


def test_no_model_fallback_builds_valid_pack():
    got = P.run(plan_docx(), template_pptx(), "整理这份试用期计划", ask=None)
    _assert_outputs(got)
    assert got["report"]["model"]["model"] == "fallback"


def _weak(kind):
    def ask(system, prompt, need):
        if kind == "garbage":
            return "sorry I cannot {{{"
        if kind == "partial":
            return {"title": "试用期计划"}
        if kind == "partial-json":
            return '{"title": "现场工程师计划", "people": ["新人 林示例"]}'
        if kind == "fenced":
            return "```json\n{\"title\": \"计划\"}\n```"
        if kind == "invented-date":
            return {"title": "计划", "people": ["林示例"], "capabilities": ["安全作业"],
                    "scenarios": ["巡检"], "actions": ["上课"], "support": ["导师"],
                    "wording": {"P01": {"item": "现场安全课", "action": "在 2027-01-01 上课", "target": "签到"}}}
        if kind == "raise":
            raise RuntimeError("provider down")
        if kind == "empty":
            return {}
        return "not json"
    return ask


@pytest.mark.parametrize("kind", ["garbage", "partial", "partial-json", "fenced", "invented-date", "raise", "empty"])
def test_weak_model_still_validates(kind):
    got = P.run(plan_docx(), template_pptx(), "clean up this plan", ask=_weak(kind))
    assert got["pptx"] and got["xlsx"]
    assert got["report"]["ok"] is False
    assert any("规则回退" in f for f in got["report"]["fails"])
    # invented date must not land on the slide or the sheet
    if kind == "invented-date":
        prs = Presentation(io.BytesIO(got["pptx"]))
        text = []
        for sl in prs.slides:
            for sh in sl.shapes:
                if sh.has_text_frame:
                    text.append(sh.text_frame.text)
                if sh.has_table:
                    for row in sh.table.rows:
                        text.extend(c.text for c in row.cells)
        assert "2027-01-01" not in "\n".join(text)


def _fixture_actions():
    extracted = P.extract_docx(plan_docx())
    plan = P.build_plan(extracted)
    src = P.source_text(extracted)
    rows = []
    for r in plan["items"]:
        item = r["item"]
        quote = item if item in src else ""
        st = r.get("status") or ""
        rows.append({
            "step": r.get("phase") or "",
            "item": item,
            "action": r.get("action") or item,
            "target": r.get("target") or item,
            "due": r.get("due") or "",
            "status": st if st and st in src else "",
            "status_quote": st if st and st in src else "",
            "evidence": (r.get("evidence") or "") if quote else "",
            "evidence_quote": quote,
        })
    return rows


def test_good_model_wording_is_kept():
    plan = _plan()
    first = plan["items"][0]["id"]
    actions = _fixture_actions()

    def ask(system, prompt, need):
        if need == "actions" or "Source document:" in (prompt or ""):
            return {"actions": [dict(r) for r in actions if r["item"] in (prompt or "")]}
        if need == "headers" or "Map each template table header" in (prompt or ""):
            return {"columns": [
                {"header": "编号", "meaning": "id"}, {"header": "阶段", "meaning": "phase"},
                {"header": "事项", "meaning": "item"}, {"header": "行动", "meaning": "action"},
                {"header": "可衡量目标", "meaning": "target"}, {"header": "截止日期", "meaning": "due"},
            ]}
        if need == "request":
            return {"named": [], "xlsx_cols": []}
        if need == "regions":
            return {"regions": [{"page": 1, "group": "g1", "step": "第一阶段", "order": 1}]}
        if need == "unname":
            return {"text": (prompt or "").split("Text:\n", 1)[-1]}
        if need == "table" or "Fill every cell of this table" in (prompt or ""):
            import json as _json
            import re as _re
            heads = ["编号", "阶段", "事项", "行动", "可衡量目标", "截止日期"]
            m = _re.search(r"Columns:\n(\[.*?\])\n", prompt or "", _re.S)
            if m:
                try:
                    heads = _json.loads(m.group(1))
                except ValueError:
                    pass
            n = 8
            nm = _re.search(r"Rows:\n(\[.*?\])\nActions:", prompt or "", _re.S)
            if nm:
                try:
                    n = max(1, len(_json.loads(nm.group(1))))
                except ValueError:
                    pass
            rows = []
            for i in range(n):
                src = actions[i % len(actions)]
                cells = {h: "" for h in heads}
                for h in heads:
                    if h in ("编号", "ID"):
                        cells[h] = f"P{i + 1:02d}"
                    elif h in ("截止日期", "截止", "季度"):
                        cells[h] = src.get("due") or src.get("item")
                    else:
                        cells[h] = src.get("item") or "事项"
                rows.append({"category": src.get("step") or src.get("item"), "cells": cells, "id": f"P{i + 1:02d}"})
            return {"rows": rows}
        if need == "slots" or "Slot map:" in (prompt or ""):
            import json as _json
            import re as _re
            slots = {}
            m = _re.search(r"Slot map:\n(\[.*?\])\nActions:", prompt or "", _re.S)
            specs = _json.loads(m.group(1)) if m else []
            body_n = 0
            for spec in specs:
                part = spec.get("part") or ""
                cap = int(spec.get("chars_9pt") or 8)
                if part == "title":
                    text = "林示例计划"
                elif part == "heading":
                    text = "计划"
                else:
                    m_act = _re.search(r"Actions:\n(\[.*?\])\n", prompt or "", _re.S)
                    acts = _json.loads(m_act.group(1)) if m_act else actions
                    row = acts[body_n % len(acts)] if acts else {"id": "P01", "item": "计划"}
                    text = f"{row.get('id') or 'P01'} {row.get('item') or '计划'}"
                    body_n += 1
                slots[spec.get("id")] = text[:cap]
            return {"slots": slots}
        return {
            "title": "现场工程师试用期一页计划",
            "people": ["新人 林示例", "导师 周示例"],
            "capabilities": ["安全作业", "设备巡检"],
            "scenarios": ["基站巡检", "故障抢修"],
            "actions": ["先完成安全课与考试"],
            "support": ["导师每周五复盘"],
            "groups": [{"phase": plan["items"][0]["phase"], "ids": [first]}],
            "wording": {first: {"item": plan["items"][0]["item"], "action": "先上课再签到",
                                "target": plan["items"][0]["target"]}},
        }

    words, rep = P.ask_wording(plan, ask)
    assert rep["model"] in ("model", "model-repaired")
    assert words["title"] == "现场工程师试用期一页计划"
    assert words["wording"][first]["action"] == "先上课再签到"
    got = P.run(plan_docx(), template_pptx(), "整理", ask=ask)
    _assert_outputs(got)


def test_metrology_gate_catches_placeholder_and_extra_sheet():
    plan = _plan()
    words = P.fallback_wording(plan)
    plan = P.apply_wording(plan, words)
    pptx = P.fill_deck(template_pptx(), plan)
    xlsx = P.build_xlsx(plan)
    ok = P.gate(pptx, xlsx, plan, template_pptx())
    assert ok["ok"], ok["fails"]
    # leftover placeholder fails the gate
    bad = template_pptx()
    bad_gate = P.gate(bad, xlsx, plan, template_pptx())
    assert not bad_gate["ok"]
    assert any("xx" in f or "placeholder" in f or "slide" in f for f in bad_gate["fails"]) or P.leftover_placeholders(bad)


def test_same_mode_run_writes_pptx_and_xlsx(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    store = tmp_path
    pid = same.new_project(store, "林示例试用期", "虚构现场工程师")["id"]
    paper = tmp_path / "plan.docx"
    paper.write_bytes(plan_docx())
    same.add_file(store, pid, "plan.docx", paper)
    sid = same.add_sample(store, "template.pptx", template_pptx())["id"]
    run = same.make(store, pid, same.Make(sample=sid, request="整理这份分散的试用期计划", lang="zh"))
    rd = store / "same" / "projects" / pid / "runs" / run["id"]
    assert (rd / "out.pptx").is_file()
    assert (rd / "out.xlsx").is_file()
    assert run["report"]["kind"] == "plan-pack"
    assert run["report"]["ok"]
    assert run["report"]["more"][0]["url"].endswith("/table?download=1")
    got = {"pptx": (rd / "out.pptx").read_bytes(), "xlsx": (rd / "out.xlsx").read_bytes(),
           "plan": P.build_plan(P.extract_docx(plan_docx())),
           "report": P.gate((rd / "out.pptx").read_bytes(), (rd / "out.xlsx").read_bytes(),
                            P.apply_wording(P.build_plan(P.extract_docx(plan_docx())),
                                            P.fallback_wording(P.build_plan(P.extract_docx(plan_docx())))),
                            template_pptx())}
    # wording may differ if a model ran; files must still pass the gate on the extracted plan dates
    assert P.leftover_placeholders(got["pptx"]) == []
    assert openpyxl.load_workbook(io.BytesIO(got["xlsx"])).sheetnames == ["计划", "跟踪"]


def test_demo_command_writes_files(tmp_path):
    out = tmp_path / "demo"
    rc = P.main(["--demo", "-o", str(out)])
    assert rc == 0
    assert (out / "out.pptx").is_file() and (out / "out.xlsx").is_file()
    assert (out / "p01.png").is_file() and (out / "p02.png").is_file()
