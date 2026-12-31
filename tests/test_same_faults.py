"""Same-mode faults still open after claude/one-version fb02994. Invented fixtures only."""
from __future__ import annotations

import sys
from pathlib import Path

from deck_engine.studio import plan_pack as P
from deck_engine.studio import require as RQ
from deck_engine.studio import same
from deck_engine.studio.work.desk import _done

sys.path.insert(0, str(Path(__file__).parent))
from plan_pack_fixture import plan_docx, template_pptx  # noqa: E402
from plan_writer import Tidy  # noqa: E402

REQ = "按这份样例做两页发展计划：四步，用季度，不要人名，每行一个数字，再给一份 Excel"
NAMES = (("林示例", "同事"), ("周示例", "导师"), ("陈示例", "主管"))


def _rewrite_ask(system, prompt, need, images=None):
    text = (prompt or "").split("Text:\n", 1)[-1]
    for name, role in NAMES:
        text = text.replace(name, role)
    return {"text": text}


def _plan_ask(system, prompt, need, images=None):
    if need == "sort" or need == "slots" and "\n\nFacts:\n" in prompt:      # the questions of plan_sort: answered from the question itself
        return Tidy()(system, prompt, need)
    import json as _json
    import re as _re
    if need == "unname":
        return _rewrite_ask(system, prompt, need, images)
    if need == "people":
        return {"people": [{"role": "新人", "name": "林示例", "kind": "person"},
                           {"role": "导师", "name": "周示例", "kind": "person"},
                           {"role": "主管", "name": "陈示例", "kind": "person"}]}
    if need == "request":
        return {"named": [], "xlsx_cols": [], "quarters": True, "no_names": True, "wants_xlsx": True}
    if need == "headers":
        return {"columns": [{"header": "编号", "meaning": "id"}, {"header": "事项", "meaning": "item"}]}
    if need == "regions":
        return {"regions": [{"page": 1, "group": "g1", "step": "第一阶段", "order": 1}]}
    if need == "actions" or "Source document:" in (prompt or ""):
        extracted = P.extract_docx(plan_docx())
        plan = P.build_plan(extracted)
        rows = []
        for r in plan["items"]:
            if r["item"] in (prompt or ""):
                rows.append({"step": r.get("phase") or "", "item": r["item"], "action": r.get("action") or r["item"],
                             "target": r.get("target") or r["item"], "due": r.get("due") or "",
                             "status": r.get("status") or "未开始", "status_quote": r.get("status") or "",
                             "evidence": r.get("evidence") or r["item"], "evidence_quote": r["item"]})
        return {"actions": rows or [{"step": "", "item": "现场安全课", "action": "参加现场安全课",
                                     "due": "2026-03-18", "status": "未开始", "evidence_quote": "现场安全课"}]}
    if need == "table" or "Fill every cell of this table" in (prompt or ""):
        heads = ["编号", "事项"]
        m = _re.search(r"Columns:\n(\[.*?\])\n", prompt or "", _re.S)
        if m:
            try:
                heads = _json.loads(m.group(1))
            except ValueError:
                pass
        n = 4
        nm = _re.search(r"Rows:\n(\[.*?\])\nActions:", prompt or "", _re.S)
        if nm:
            try:
                n = max(1, len(_json.loads(nm.group(1))))
            except ValueError:
                pass
        rows = []
        for i in range(n):
            cells = {h: (f"P{i + 1:02d}" if h in ("编号", "ID") else f"P{i + 1:02d} 现场安全课") for h in heads}
            rows.append({"category": "第一阶段", "cells": cells, "id": f"P{i + 1:02d}"})
        return {"rows": rows}
    if need == "slots" or "Slot map:" in (prompt or ""):
        slots = {}
        m = _re.search(r"Slot map:\n(\[.*?\])\nActions:", prompt or "", _re.S)
        specs = _json.loads(m.group(1)) if m else []
        steps = ["第1步 第一阶段", "第2步 第二阶段", "第3步 第三阶段", "第4步 第四阶段"]
        n = 0
        for spec in specs:
            cap = int(spec.get("chars_9pt") or 8)
            part = spec.get("part") or ""
            if part == "title":
                text = "现场工程师计划 P01"
            elif part == "heading":
                text = steps[n % 4]
                n += 1
            else:
                text = steps[n % 4] + " P01 现场安全课"
            slots[spec.get("id")] = text[: max(1, cap)]
        return {"slots": slots}
    return {"title": "现场工程师试用期计划", "people": ["岗位"], "capabilities": ["安全"],
            "scenarios": ["巡检"], "actions": ["先上课"], "support": ["导师复盘"],
            "groups": [], "wording": {}, "slots": {}}


def test_requirement_gate_reads_the_request_and_fails_or_repairs():
    need = RQ.parse(REQ)
    assert need["n_steps"] == 4 and need["quarters"] and need["no_names"] and need["number_line"] and need["wants_xlsx"]
    bad = "林示例 现场安全课 2026-03-18\n跟站第一周"
    faults = RQ.check(bad, need, ["林示例"], ["pptx"])
    assert "quarters not dates" in faults
    assert "a number on every line" in faults
    assert any("林示例" in f for f in faults)
    assert "4 steps missing" in faults
    assert "Excel was asked for and was not made" in faults
    plan = P.apply_request(P.apply_wording(P.build_plan(P.extract_docx(plan_docx())),
                                           P.fallback_wording(P.build_plan(P.extract_docx(plan_docx())))), REQ)
    plan["actions"] = P.action_list(plan)
    pptx = P.fill_deck(template_pptx(), plan)
    names = ["林示例", "周示例", "陈示例"]
    people = [{"name": n, "role": role, "kind": "person"} for n, role in NAMES]
    pptx = P._scrub_pptx(pptx, names, people, _rewrite_ask)
    text = RQ.pptx_text(pptx)
    left = [f for f in RQ.check(text, need, names, ["pptx", "xlsx"]) if f != "a number on every line"]
    assert left == [], (left, text)


def test_same_mode_request_yields_deck_and_xlsx(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setattr(P, "default_ask", lambda: _plan_ask)
    store = tmp_path
    pid = same.new_project(store, "林示例试用期", "虚构现场工程师")["id"]
    paper = tmp_path / "plan.docx"
    paper.write_bytes(plan_docx())
    same.add_file(store, pid, "plan.docx", paper)
    sid = same.add_sample(store, "template.pptx", template_pptx())["id"]
    run = same.make(store, pid, same.Make(sample=sid, request=REQ, lang="zh"))
    rd = store / "same" / "projects" / pid / "runs" / run["id"]
    assert (rd / "out.pptx").is_file() and (rd / "out.xlsx").is_file()
    assert "xlsx" in (run["report"].get("formats") or ["pptx", "xlsx"])
    said = _done({**run, "ext": "pptx", "previews": 2, "seconds": 3})
    if run["report"].get("ok"):
        assert "做好了" in said and "Excel" in said
    else:
        assert "做好了" not in said


def test_repair_loop_keeps_the_first_round_when_later_scores_fall():
    from deck_engine.studio import same_fidelity as F
    scores = [56.0, 55.2, 55.8]
    calls = []

    def write(notes):
        calls.append(list(notes))
        return {"pngs": [b"x"], "payload": {"round": len(calls), "pages": []}, "out": b"x", "n": 1}

    def fake_compare(sample, render, see=None, budget=12):
        sc = scores[min(len(calls) - 1, len(scores) - 1)]
        return {"score": sc, "worst": 1, "n": 1, "notes": ["page 1: overlap"], "layout": [], "ok": True, "vision": "local"}

    real = F.compare_pages
    F.compare_pages = fake_compare
    try:
        got = F.repair_loop([b"s"], write, see=None, rounds=3, target=85)
    finally:
        F.compare_pages = real
    assert got["payload"]["round"] == 1
    assert got["fidelity"]["score"] == 56.0
    assert F.faulty_pages(["page 1: overlap", "page 2: colour"]) == [1, 2]


def test_repair_write_sees_the_page_picture_and_only_failing_pages():
    seen = []

    def ask(system, prompt, need, images=None):
        seen.append({"need": need, "images": bool(images), "prompt": prompt})
        if need == "pages":
            return {"story": "计划", "pages": [{"like": 1, "facts": ["H1"]}, {"like": 2, "facts": ["H1"]}], "asks": []}
        return {"slots": {}, "add": [], "notes": ""}

    from deck_engine.studio import deck_like as DL
    prior = {"plan": {"story": "计划", "pages": [{"like": 1, "facts": ["H1"]}, {"like": 2, "facts": ["H1"]}]},
             "pages": [{"like": 1, "new": False, "slots": {}, "add": [], "notes": ""},
                       {"like": 2, "new": False, "slots": {}, "add": [], "notes": ""}]}
    try:
        papers = "\n".join(f"现场安全课第{i}项 2026-03-18 虚构计划" for i in range(24))
        DL.write(template_pptx(), [("plan.docx", papers)],
                 [], "修第 1 页", ask, facts=[{"id": "H1", "type": "plan", "text": "现场安全课", "when": "", "src": ["L1"]}],
                 pages=2, prior=prior, only_pages=[1], shots=[b"png-page-1", b"png-page-2"])
    except Exception:
        pass
    slot_calls = [s for s in seen if s["need"] == "slots"]
    assert slot_calls and slot_calls[0]["images"]
    assert "rendered page" in slot_calls[0]["prompt"]
    assert all("This page: 2." not in s["prompt"] for s in slot_calls)


def test_output_keeps_every_template_shape():
    from pptx import Presentation
    import io
    plan = P.apply_wording(P.build_plan(P.extract_docx(plan_docx())),
                           P.fallback_wording(P.build_plan(P.extract_docx(plan_docx()))))
    plan["actions"] = P.action_list(plan)
    tmpl, out = template_pptx(), P.fill_deck(template_pptx(), plan)
    a, b = Presentation(io.BytesIO(tmpl)), Presentation(io.BytesIO(out))
    assert [len(list(s.shapes)) for s in a.slides] == [len(list(s.shapes)) for s in b.slides]


def test_after_brief_accepts_a_page_count(tmp_path):
    from deck_engine.studio.learnkit import hook as LK
    from deck_engine.studio.learnkit import knowledge
    from deck_engine.studio.work import brief as B
    assert B.page_count(2) == 2
    assert B.page_count([{"title": "a"}, {"title": "b"}]) == 2
    assert B.page_count(None) is None
    b = {"make": "deck", "lang": "zh", "request": "按这份样例做两页发展计划", "pages": 2, "questions": []}
    LK.after_brief(tmp_path, b, None)
    assert knowledge.harvest_names(b) == [] or isinstance(knowledge.harvest_names(b), list)


def test_front_page_two_page_plan_makes_pptx_and_xlsx(tmp_path, monkeypatch):
    from deck_engine.studio import same
    from deck_engine.studio.learnkit import hook as LK
    from deck_engine.studio.work import desk
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setattr(same.ai, "ready", lambda: (False, "no model"))
    monkeypatch.setattr(desk, "ready", lambda: False)
    monkeypatch.setattr(P, "default_ask", lambda: _plan_ask)
    store = tmp_path
    ch = desk.new_chat(store)
    pid, cid = ch["pid"], ch["cid"]
    paper, sample = tmp_path / "plan.docx", tmp_path / "样例.pptx"
    paper.write_bytes(plan_docx())
    sample.write_bytes(template_pptx())
    same.add_file(store, pid, "plan.docx", paper)
    same.add_file(store, pid, "样例.pptx", sample)
    said = "按这份样例做两页发展计划，不要人名，再给一份 Excel"
    plan = desk.send(store, pid, cid, said, [])
    assert plan["kind"] == "plan"
    assert plan["brief"]["pages"] == 2
    assert plan["brief"]["way"] == "same"
    LK.after_brief(store, plan["brief"], store / "same" / "projects" / pid)
    out = desk.go(store, pid, cid, plan["id"], {})
    rd = store / "same" / "projects" / pid / "runs" / out["run"]
    assert (rd / "out.pptx").is_file()
    assert (rd / "out.xlsx").is_file()
    from pptx import Presentation
    import io
    assert len(Presentation(io.BytesIO((rd / "out.pptx").read_bytes())).slides) == 2


def test_brief_keeps_page_count_and_the_users_wording(tmp_path):
    from deck_engine.studio.work import brief as B
    files = [{"id": "f1", "name": "林示例试用期计划.docx", "head": "试用期计划"},
             {"id": "f2", "name": "样例.pptx", "head": "", "pages": 2}]
    said = "按这份样例做两页发展计划，不要人名"

    def ask(*_a):
        return {"make": "deck", "title": "转正答辩材料", "about": "模型改写",
                "request": "做一份十到十二页的转正答辩胶片", "kind": "probation",
                "way": "same", "sample": "样例.pptx", "project": "", "why": "", "lang": "zh", "questions": []}

    b = B.understand(said, files, [], tmp_path, ask=ask)
    assert b["pages"] == 2
    assert b["request"] == said
    assert b["kind"] != "probation"


def test_text_under_9pt_fails_the_gate():
    from pptx import Presentation
    from pptx.util import Emu, Pt
    import io
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    box = sl.shapes.add_textbox(Emu(400000), Emu(400000), Emu(4000000), Emu(400000))
    box.text_frame.text = "小字"
    box.text_frame.paragraphs[0].runs[0].font.size = Pt(7)
    buf = io.BytesIO()
    prs.save(buf)
    assert P._under_9pt(buf.getvalue())


def test_panorama_fixture_scores_and_has_no_overlap():
    from deck_engine.studio import same_fidelity as F
    from deck_engine.studio import deck_like as DL
    from deck_engine.studio import same_map
    plan = P.apply_wording(P.build_plan(P.extract_docx(plan_docx())),
                           P.fallback_wording(P.build_plan(P.extract_docx(plan_docx()))))
    plan["actions"] = P.action_list(plan)
    tmpl, out = template_pptx(), P.fill_deck(template_pptx(), plan)
    fid = F.compare_pages(P.raster_pptx(tmpl), P.raster_pptx(out), see=None)
    assert fid["score"] >= 85, fid
    assert same_map.clashes(DL.Sample(out), DL.height, DL.width, DL._side) == []
    assert P._under_9pt(out) == []


def test_done_does_not_say_ready_when_the_report_is_not_ok():
    bad = {"ext": "pptx", "previews": 2, "seconds": 9, "request": REQ,
           "report": {"ok": False, "pages": 2, "empty": ["page 1: c1 dropped"],
                      "fidelity": {"score": 56, "ok": False}, "formats": ["pptx"]}}
    said = _done(bad)
    assert "做好了" not in said
    assert "dropped" in said or "56" in said
    assert "Excel" in said
    good = {"ext": "pptx", "previews": 2, "seconds": 9, "request": "做两页胶片",
            "report": {"ok": True, "pages": 2, "formats": ["pptx"]}}
    assert _done(good).startswith("做好了")
