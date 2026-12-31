"""Live run 12: fit, table theme, dates, quarters, score formula. Invented fixture only."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.util import Emu, Pt

from deck_engine.studio import plan_pack as P
from deck_engine.studio import same
from deck_engine.studio.work import desk

sys.path.insert(0, str(Path(__file__).parent))
from plan_live7_fixture import PLAN_ROWS, REQUEST, plan_docx, template_pptx  # noqa: E402
from test_plan_live7 import stub_ask  # noqa: E402
from test_plan_live10 import _merged_template  # noqa: E402


def _fit_deck() -> bytes:
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    blank = prs.slide_layouts[6]
    s1 = prs.slides.add_slide(blank)
    title = s1.shapes.add_textbox(Emu(0), Emu(0), Emu(8000000), Emu(500000))
    title.text_frame.text = "三步计划标题"
    title.text_frame.paragraphs[0].runs[0].font.size = Pt(26)
    long_box = s1.shapes.add_textbox(Emu(280000), Emu(1200000), Emu(1800000), Emu(400000))
    long_box.text_frame.word_wrap = True
    long_box.text_frame.text = "这是一段会溢出的正文" * 12
    long_box.text_frame.paragraphs[0].runs[0].font.size = Pt(14)
    short_box = s1.shapes.add_textbox(Emu(280000), Emu(2000000), Emu(4000000), Emu(600000))
    short_box.text_frame.text = "短句留下"
    short_box.text_frame.paragraphs[0].runs[0].font.size = Pt(14)
    s2 = prs.slides.add_slide(blank)
    s2.shapes.add_textbox(Emu(0), Emu(0), Emu(8000000), Emu(500000)).text_frame.text = "计划表"
    s2.shapes[-1].text_frame.paragraphs[0].runs[0].font.size = Pt(26)
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def test_fit_shrinks_only_the_overflowing_shape_and_keeps_titles():
    blob = _fit_deck()
    before = Presentation(io.BytesIO(blob))
    title_before = before.slides[0].shapes[0].text_frame.paragraphs[0].runs[0].font.size.pt
    short_before = before.slides[0].shapes[2].text_frame.paragraphs[0].runs[0].font.size.pt
    long_before = before.slides[0].shapes[1].text_frame.paragraphs[0].runs[0].font.size.pt
    assert title_before == 26
    assert short_before == 14
    assert long_before == 14
    fitted = P._fit_after_render(blob)
    after = Presentation(io.BytesIO(fitted))
    title_after = after.slides[0].shapes[0].text_frame.paragraphs[0].runs[0].font.size.pt
    long_after = after.slides[0].shapes[1].text_frame.paragraphs[0].runs[0].font.size.pt
    short_after = after.slides[0].shapes[2].text_frame.paragraphs[0].runs[0].font.size.pt
    assert title_after == 26
    assert short_after == 14
    assert long_after < 14
    assert long_after >= 9


def test_table_keeps_merges_and_theme_fill_is_not_white():
    extracted = P.extract_docx(plan_docx())
    plan, _ = P.validate_actions({"actions": [dict(r) for r in PLAN_ROWS]}, extracted)
    plan["request"] = REQUEST
    blob = P._swap_table(_merged_template(), plan, stub_ask)
    table = next(sh.table for sh in Presentation(io.BytesIO(blob)).slides[1].shapes if sh.has_table)
    assert table.cell(1, 0)._tc.get("rowSpan") or table.cell(2, 0)._tc.get("vMerge")
    assert "P" in table.cell(1, 1).text or "P" in table.cell(2, 1).text

    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    dark = slide.shapes.add_table(2, 2, Emu(280000), Emu(800000), Emu(6000000), Emu(2000000)).table
    cell = dark.cell(1, 1)
    cell.text = "深色格"
    cell.fill.solid()
    cell.fill.fore_color.theme_color = MSO_THEME_COLOR.DARK_1
    scheme = P._theme_scheme(prs)
    luma = P._cell_fill_luma(cell, scheme)
    assert luma < 0.55
    P._table_contrast(dark, prs)
    ink = str(cell.text_frame.paragraphs[0].runs[0].font.color.rgb)
    assert ink == "FFFFFF"
    # a missing scheme must not treat the theme fill as white paper
    assert P._cell_fill_luma(cell, scheme) < P._cell_fill_luma(cell, {})


def test_repair_keeps_a_valid_model_due_and_parse_due_reads_daily_items():
    extracted = P.extract_docx(plan_docx())
    src = P.source_text(extracted) + "\n制度阅读 截止 2026-10-21 与 2026-10-31\n复盘 2027-01-29 与 2027-02-19\n每日巡检 01-08、01-09"
    row, issues = P._repair_action(
        {"item": "制度阅读", "action": "完成制度阅读", "due": "2026-10-31",
         "status": "未开始", "status_quote": "未开始",
         "evidence": "阅读签字", "evidence_quote": "制度阅读"},
        1, src, 2026, extracted)
    assert row["due"] == "2026-10-31"
    assert row["due"] != "2026-10-21"
    later, _ = P._repair_action(
        {"item": "独立巡检", "action": "完成独立巡检", "due": "2027-02-19",
         "status": "未开始", "status_quote": "未开始",
         "evidence": "巡检报告", "evidence_quote": "独立巡检"},
        2, src, 2026, extracted)
    assert later["due"] == "2027-02-19"
    assert later["due"] != "2027-01-29"
    daily = P.parse_due("每天", 2026, extracted, target="01-08、01-09")
    assert daily["due"] == "2026-01-09"
    bare = P.parse_due("每天", 2026, extracted)
    assert bare["due"] == ""
    assert not any("replace" in x and "2026-10-21" in x for x in issues)


def test_quarter_range_stays_one_range():
    assert P._norm_quarter("2026 Q4–2027 Q1") == "2026Q4-2027Q1"
    assert P._norm_quarter("2026Q4-2027Q1") == "2026Q4-2027Q1"
    assert P._norm_quarter("2026年4季度至2027年1季度") == "2026Q4-2027Q1"
    assert "20262027" not in P._norm_quarter("2026 Q4–2027 Q1")
    assert P._norm_quarter("2026年1季度") == "2026Q1"


def test_overlap_and_contrast_are_hard_and_eval_compares_one_formula(tmp_path, monkeypatch):
    hard = P._hard_faults(["overlap slide 1", "page 1 contrast", "page 1 unreadable"])
    assert any("overlap" in f for f in hard)
    assert any("contrast" in f for f in hard)
    capped = P.quality_of(88.0, ["overlap slide 1", "page 1 contrast"])
    assert capped is not None and capped < 80

    folder = tmp_path / "eval-pair"
    folder.mkdir()
    (folder / "plan.docx").write_bytes(plan_docx())
    (folder / "template.pptx").write_bytes(template_pptx())
    (folder / "request.txt").write_text(REQUEST, "utf-8")
    monkeypatch.setattr(same.ai, "ready", lambda: (False, "no model"))
    monkeypatch.setattr(desk, "ready", lambda: False)
    monkeypatch.setattr(P, "default_ask", lambda: stub_ask)
    old = {"sha": "old", "score": 99.0, "ok": True, "faults": [], "hard": []}
    (folder / "scores.jsonl").write_text(json.dumps(old, ensure_ascii=False) + "\n", "utf-8")
    row = P.eval_dir(folder)
    assert row.get("formula") == P.QUALITY_FORMULA
    assert row.get("dropped") is False
    written = [json.loads(x) for x in (folder / "scores.jsonl").read_text("utf-8").splitlines() if x.strip()]
    assert written[-1]["formula"] == P.QUALITY_FORMULA
