"""Live run 10: checks send work back to the model. Invented fixture only."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import openpyxl
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Emu, Inches, Pt

from deck_engine.studio import plan_pack as P
from deck_engine.studio import require as RQ
from deck_engine.studio import same
from deck_engine.studio.work import desk

sys.path.insert(0, str(Path(__file__).parent))
from plan_live7_fixture import (  # noqa: E402
    CUSTOMER, ORG, PERSON, PLAN_ROWS, REQUEST, plan_docx, template_pptx,
)
from test_plan_live7 import stub_ask  # noqa: E402

TERM = "文档和胶片生成器"
ASK_REQ = REQUEST + "，幻灯片写上" + TERM


def _merged_template() -> bytes:
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    blank = prs.slide_layouts[6]
    s1 = prs.slides.add_slide(blank)
    s1.shapes.add_textbox(Emu(280000), Emu(200000), Emu(8000000), Emu(500000)).text_frame.text = "封面"
    s2 = prs.slides.add_slide(blank)
    table = s2.shapes.add_table(5, 3, Emu(280000), Emu(800000), Emu(11000000), Emu(5000000)).table
    for c, h in enumerate(["类别", "事项", "行动"]):
        table.cell(0, c).text = h
    for r, cat in enumerate(["学", "学", "训", "战"], 1):
        table.cell(r, 0).text = cat
        table.cell(r, 1).text = "旧事项"
        table.cell(r, 2).text = "旧行动"
    table.cell(1, 0).merge(table.cell(2, 0))
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def test_logical_rows_follow_vertical_merges():
    prs = Presentation(io.BytesIO(_merged_template()))
    table = next(sh.table for sh in prs.slides[1].shapes if sh.has_table)
    groups = P._logical_rows(table)
    assert len(groups) == 3
    assert groups[0]["rows"] == [1, 2]
    assert groups[0]["top"] == 1


def test_swap_table_writes_only_the_merge_top_and_keeps_the_better_pass():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan["request"] = REQUEST
    seen = {"n": 0}

    def ask(system, prompt, need, images=None):
        if need == "table" or "Fill every cell of this table" in (prompt or ""):
            seen["n"] += 1
            if seen["n"] == 1:
                return {"rows": [
                    {"category": "学", "cells": {"类别": "学", "事项": "制度阅读", "行动": "完成制度阅读"}},
                    {"category": "学", "cells": {"类别": "学", "事项": "安全课", "行动": "参加安全课"}},
                    {"category": "训", "cells": {"类别": "训", "事项": "跟岗练习", "行动": "完成跟岗练习"}},
                    {"category": "战", "cells": {"类别": "战", "事项": "夜间值班", "行动": "完成夜间值班"}},
                ]}
            return {"rows": [
                {"category": "学", "cells": {"类别": "学", "事项": "制度阅读", "行动": "完成制度阅读"}},
            ]}
        return stub_ask(system, prompt, need, images)

    first = P._swap_table(_merged_template(), plan, ask)
    assert len(plan.get("table_rows") or []) == 4
    table = next(sh.table for sh in Presentation(io.BytesIO(first)).slides[1].shapes if sh.has_table)
    assert "制度阅读" in table.cell(1, 1).text
    assert "安全课" in table.cell(2, 1).text
    assert table.cell(2, 1).text.strip() != "旧事项"
    kept = list(plan["table_rows"])
    plan["table_rows"] = kept
    second = P._swap_table(_merged_template(), plan, ask)
    assert sum(1 for row in plan["table_rows"] if not P._row_empty(row)) == 4
    table = next(sh.table for sh in Presentation(io.BytesIO(second)).slides[1].shapes if sh.has_table)
    assert "跟岗练习" in table.cell(3, 1).text


def test_empty_logical_row_is_a_fault_not_template_text():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan["request"] = REQUEST

    def ask(system, prompt, need, images=None):
        if need == "table" or "Fill every cell of this table" in (prompt or ""):
            return {"rows": [
                {"category": "学", "cells": {"类别": "学", "事项": "制度阅读", "行动": "完成制度阅读"}},
                {"category": "学", "cells": {"类别": "学", "事项": "安全课", "行动": "参加安全课"}},
                {"category": "训", "cells": {"类别": "", "事项": "", "行动": ""}},
                {"category": "战", "cells": {"类别": "战", "事项": "夜间值班", "行动": "完成夜间值班"}},
            ]}
        return stub_ask(system, prompt, need, images)

    blob = P._swap_table(_merged_template(), plan, ask)
    assert any("empty" in f for f in plan.get("table_faults") or [])
    table = next(sh.table for sh in Presentation(io.BytesIO(blob)).slides[1].shapes if sh.has_table)
    assert "旧事项" not in table.cell(3, 1).text


def test_done_stays_done_and_section_heading_can_support_it():
    extracted = P.extract_docx(plan_docx())
    extracted["paragraphs"] = list(extracted.get("paragraphs") or []) + ["已完成"]
    extracted["tables"] = list(extracted.get("tables") or []) + [{
        "title": "已完成", "headers": ["事项", "状态"], "rows": [["安全课", "已完成"]],
    }]
    src = P.source_text(extracted) + "\n已完成 安全课"
    row, issues = P._repair_action(
        {"item": "安全课", "action": "参加安全课", "due": "01-10", "quarter": "2026年1季度",
         "status": "done", "status_quote": "已完成 安全课",
         "evidence": "签到", "evidence_quote": "安全课"},
        1, src, 2026, extracted)
    assert row["done"] is True
    assert row["status"] == "done"
    assert not any("downgrade" in x or "未开始" in x for x in issues)
    bare, bad = P._repair_action(
        {"item": "制度阅读", "action": "完成制度阅读", "due": "01-16",
         "status": "done", "status_quote": "",
         "evidence": "阅读签字", "evidence_quote": "制度阅读"},
        2, P.source_text(extracted), 2026, extracted)
    assert bare["done"] is True
    assert bare["status"] == "done"
    assert any("do not downgrade" in x or "done without" in x for x in bad)


def test_section_name_alone_is_not_proof():
    extracted = P.extract_docx(plan_docx())
    title = (extracted.get("tables") or [{}])[0].get("title") or (extracted.get("paragraphs") or ["计划"])[0]
    row, issues = P._repair_action(
        {"item": "制度阅读", "action": "完成制度阅读", "due": "01-16",
         "status": "未开始", "status_quote": "未开始",
         "evidence": "阅读签字", "evidence_quote": title},
        1, P.source_text(extracted), 2026, extracted)
    assert row
    assert any("section name" in x or "row quote" in x for x in issues)


def test_step_regions_ask_the_model_from_group_and_position():
    from deck_engine.studio.deck_like import Sample
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    seen = []

    def ask(system, prompt, need, images=None):
        seen.append(need)
        return stub_ask(system, prompt, need, images)

    got = P._step_regions(Sample(template_pptx()), plan, REQUEST, ask)
    assert "regions" in seen
    assert got and all(r.get("step") for r in got)


def test_weekly_text_uses_the_listed_dates():
    extracted = P.extract_docx(plan_docx())
    got = P.parse_due("每周五（01-08、01-15、01-22）", 2026, extracted)
    assert got["due"] == "2026-01-22"
    assert got["due_last"] == "2026-01-22"
    month = P.parse_due("3月", 2026, extracted)
    assert month["due"] == ""
    assert month["due_raw"] == "3月"
    mile = P.parse_due("转正前", 2026, extracted)
    assert mile["due_raw"] == "转正前"


def test_xlsx_keeps_month_only_and_conversion_raw_in_cutoff():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan["items"][0]["due"] = ""
    plan["items"][0]["due_raw"] = "3月"
    plan["items"][1]["due"] = ""
    plan["items"][1]["due_raw"] = "转正前"
    plan["xlsx_cols"] = ["编号", "事项", "截止"]
    blob = P.build_xlsx(plan)
    wb = openpyxl.load_workbook(io.BytesIO(blob))
    ws = wb[wb.sheetnames[0]]
    heads = [ws.cell(2, c).value for c in range(1, 8) if ws.cell(2, c).value]
    due_i = heads.index("截止") + 1
    assert ws.cell(3, due_i).value == "3月"
    assert ws.cell(4, due_i).value == "转正前"


def test_quarters_check_skips_frequency_words_and_lists_exact_dates():
    assert P._quarters_on_slide("每天复盘 每周五 每月一次", {}) == []
    leftover = P._quarters_on_slide("截止 01-22 完成", {})
    assert leftover


def test_model_rewrites_a_name_and_code_only_checks_it_is_gone():
    people = [
        {"name": PERSON, "role": "新人", "kind": "person"},
        {"name": CUSTOMER, "role": "客户", "kind": "customer"},
        {"name": ORG, "role": "组织", "kind": "org"},
        {"name": "周样例", "role": "导师", "kind": "person"},
    ]
    names = [PERSON, CUSTOMER, ORG, "周样例"]

    def ask(system, prompt, need, images=None):
        text = (prompt or "").split("Text:\n", 1)[-1]
        for name, role in ((PERSON, "同事"), (CUSTOMER, "客户"), (ORG, "同事"), ("周样例", "导师")):
            text = text.replace(name, role)
        return {"text": text}

    got = P._rewrite_names(ask, f"{PERSON}向{CUSTOMER}汇报，导师周样例在研发部", people)
    assert PERSON not in got and CUSTOMER not in got and "周样例" not in got
    assert "客户" in got and "导师" in got
    assert "研发部" in got
    assert got.strip()
    assert not hasattr(P, "_scrub_text")
    assert names
    extracted = {"paragraphs": ["研发部 站点学员发展计划"], "tables": []}
    tagged = P._people(extracted, lambda *a, **k: {"people": [
        {"name": "研发部", "role": "组织", "kind": "org"},
        {"name": CUSTOMER, "role": "客户", "kind": "customer"},
    ]})
    assert "研发部" not in [p["name"] for p in tagged]
    assert CUSTOMER in [p["name"] for p in tagged]


def test_required_terms_and_source_totals_are_gated():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan = P.apply_request(P.apply_wording(plan, P.fallback_wording(plan)), REQUEST)
    plan["source"] = P.source_text(extracted) + "\n合计 81 项"
    plan["request"] = ASK_REQ
    pptx = P.fill_deck(template_pptx(), plan)
    xlsx = P.build_xlsx(plan)
    report = P.gate(pptx, xlsx, plan, template_pptx(), ASK_REQ)
    assert any(TERM in f or "81" in f for f in report["fails"])
    assert TERM in P._required_terms(ASK_REQ, plan)
    assert "工具叫" + TERM not in P._required_terms("工具叫" + TERM, plan)


def test_pptx_pages_reads_grouped_shapes():
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    box.text_frame.text = "分组里的合计 81"
    box.text_frame.paragraphs[0].font.size = Pt(18)
    slide2 = prs.slides.add_slide(prs.slide_layouts[6])
    a = slide2.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1), Inches(1), Inches(3), Inches(1))
    a.text_frame.text = "分组标题"
    b = slide2.shapes.add_textbox(Inches(1), Inches(2.2), Inches(3), Inches(1))
    b.text_frame.text = "分组正文 81"
    grouped = slide2.shapes.add_group_shape([a, b])
    assert grouped.shape_type == 6
    out = io.BytesIO()
    prs.save(out)
    pages = RQ.pptx_pages(out.getvalue())
    assert any("分组正文 81" in p for p in pages)


def test_eval_runner_writes_scores_and_exits_on_a_drop(tmp_path, monkeypatch):
    folder = tmp_path / "eval-pair"
    folder.mkdir()
    (folder / "plan.docx").write_bytes(plan_docx())
    (folder / "template.pptx").write_bytes(template_pptx())
    (folder / "request.txt").write_text(REQUEST, "utf-8")
    monkeypatch.setattr(same.ai, "ready", lambda: (False, "no model"))
    monkeypatch.setattr(desk, "ready", lambda: False)
    monkeypatch.setattr(P, "default_ask", lambda: stub_ask)
    first = P.eval_dir(folder)
    log = folder / "scores.jsonl"
    assert log.is_file()
    row = json.loads(log.read_text("utf-8").splitlines()[-1])
    assert row["sha"]
    assert "score" in row and "faults" in row
    assert float(row["score"] or 0) > 0
    assert first["dropped"] is False
    high = dict(row)
    high["formula"] = P.QUALITY_FORMULA
    high["score"] = float(row["score"] or 0) + 50
    log.write_text(json.dumps(high, ensure_ascii=False) + "\n", "utf-8")
    rc = P.main(["--eval", str(folder)])
    assert rc == 1
    lines = [json.loads(x) for x in log.read_text("utf-8").splitlines() if x.strip()]
    assert len(lines) == 2
    assert lines[-1]["sha"] == row["sha"]
