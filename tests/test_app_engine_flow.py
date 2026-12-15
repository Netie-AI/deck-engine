"""App Engine flow with no model: guess -> questions -> confirm -> app, Excel, deck and doc specs; the harness;
KB extraction and filling on a deck made here. Fictional data (examples/inputs/hc-demo-zh)."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from app_studio import exports, intent, plan_app
from deck_engine.studio import data as D
from deck_engine.studio import harness, kb_deck

ROOT = Path(__file__).resolve().parents[1]
HC = ROOT / "examples" / "inputs" / "hc-demo-zh"
PROMPT = "我想做一个人力资源管控的app，看每个系统部实际人月有没有超额度"


@pytest.fixture(scope="module")
def sets():
    taken, out = set(), []
    for f in ("quota.csv", "settlement.csv"):
        out += D.parse(f, (HC / f).read_bytes(), taken)
    return out


def test_guess_reads_the_columns(sets):
    p = intent.guess(PROMPT, sets)
    assert p["primary"]["key"] == "人月" and p["target"]["key"] == "额度_人月" and p["by"]["key"] == "系统部"
    assert p["time"]["key"] == "月份" and not p["confirmed"]
    qs = {q["id"]: q for q in intent.questions(p)}
    assert qs["against"]["options"][0] == "额度" and "不比较" in qs["against"]["options"]
    assert len(qs["by"]["options"]) == len(set(qs["by"]["options"]))      # no column twice
    assert "确认后再开始生成" in intent.confirm_text(p)


def test_weak_model_can_only_pick_listed_options(sets):
    p = intent.guess(PROMPT, sets)
    bad, notes = intent.refine(p, PROMPT, lambda _m: '{"primary": "利润", "against": "预测"}')
    assert bad["primary"]["key"] == "人月"                # 利润 is not an option: rules kept
    assert bad["target"]["key"] == "预测_人月" and not bad["confirmed"]
    assert any("not an option" in n for n in notes)
    junk, notes = intent.refine(p, PROMPT, lambda _m: "sorry I cannot")
    assert junk["primary"]["key"] == "人月"


def test_compute_matches_the_rows(sets):
    c = exports.compute(intent.apply(intent.guess(PROMPT, sets), {}), sets)
    assert c["total"] == {"actual": 159.2, "target": 139.7, "gap": 19.5, "rate": 1.1396, "forecast": 163.0}
    assert c["by_cat"][0]["cat"] == "系统部A" and c["by_cat"][0]["gap"] == 8.4


def test_excel_has_formulas_and_native_charts(sets, tmp_path):
    p = intent.apply(intent.guess(PROMPT, sets), {"by": ["系统部", "资源类型"]})
    r = exports.to_xlsx(p, sets, tmp_path / "x.xlsx", "测试")
    assert r["charts"] == ["bar", "line", "stacked"]
    with zipfile.ZipFile(tmp_path / "x.xlsx") as z:
        names = z.namelist()
        assert sum(1 for n in names if n.startswith("xl/charts/chart")) == 3
        sheet = next(z.read(n).decode() for n in names if n.startswith("xl/worksheets/sheet") and "SUMIFS" in z.read(n).decode())
        assert "SUMIFS(" in sheet


def test_fill_user_template(sets, tmp_path):
    from openpyxl import Workbook, load_workbook
    wb = Workbook()
    ws = wb.active
    ws["A1"] = "旧标题"
    for j, h in enumerate(["系统部", "实际(人月)", "额度(人月)", "超额"], 1):
        ws.cell(3, j, h)
    wb.save(tmp_path / "t.xlsx")
    p = intent.apply(intent.guess(PROMPT, sets), {})
    r = exports.fill_template(tmp_path / "t.xlsx", p, sets, tmp_path / "o.xlsx", "标题改成人力看板，加一列执行率")
    assert r["tables"] and r["tables"][0]["rows"] == 6
    ws = load_workbook(tmp_path / "o.xlsx").active
    assert ws["A1"].value == "人力看板" and ws["A4"].value == "系统部A" and ws["B4"].value == 50.4
    assert ws.cell(3, 5).value == "执行率" and str(ws.cell(4, 5).value).startswith("=IF(")


def test_plan_app_spec_is_valid(sets):
    from app_studio import spec as SP
    s = plan_app.build(intent.apply(intent.guess(PROMPT, sets), {"by": ["系统部", "资源类型"]}), sets, "人力")
    assert set(s["queries"]) >= {"kpi", "trend", "by_cat", "by_mix", "mix_trend", "detail"}
    assert s["queries"]["by_cat"]["reconcile"]["with"] == "kpi"
    errors, _warnings = SP.validate(s, {ds["name"]: ds for ds in sets})
    assert errors == []


def test_deck_and_doc_specs_use_computed_figures(sets):
    p = intent.apply(intent.guess(PROMPT, sets), {})
    d = exports.deck_spec(p, sets, "人力")
    blob = json.dumps(d, ensure_ascii=False)
    assert "159.2" in blob and "19.5" in blob and '"chart": "bar"' not in blob
    assert exports.doc_spec(p, sets, "人力")["kind"] == "doc"


def test_harness_retries_repairs_and_resumes(tmp_path):
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ConnectionError("connection reset")
        return 40
    run = harness.Run("t", "job", root=tmp_path, log=lambda *_: None)
    out = run.step("a", flaky, check=lambda v: (v, [] if v >= 100 else ["low"]), repair=lambda v, _i: v + 30,
                   target=100, rounds=3, backoff=0)
    assert out == 100 and calls["n"] == 3 and run.verdict()["ok"]
    again = harness.Run("t", "job", root=tmp_path, log=lambda *_: None)
    assert again.step("a", lambda: 1 / 0) == 100            # resumed, not run again
    with pytest.raises(ValueError):
        harness.Run("t", "other", root=tmp_path, log=lambda *_: None).step("b", lambda: int("x"), backoff=0)


def test_kb_extract_and_native_fill(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from deck_engine.studio import kb_extract as X
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    t = sl.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(8), Inches(0.8))
    t.text_frame.text = "示例标题: 收入增长12%"
    t.text_frame.paragraphs[0].runs[0].font.size = Pt(28)
    b = sl.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(5), Inches(2))
    b.text_frame.text = "第一段说明文字，示例数据\n第二段说明文字"
    b.text_frame.paragraphs[0].runs[0].font.size = Pt(14)
    src = tmp_path / "d.pptx"
    prs.save(src)
    out = tmp_path / "kb"
    tot = X.run([src], out, chunk=5, render=False)
    assert tot["new_pages"] == 1 and tot["errors"] == 0
    spec = json.loads(next(out.glob("*/*/p001.json")).read_text("utf-8"))
    assert [s["role"] for s in spec["slots"]][0] == "title" and spec["editable"]["deck"]
    blank = Presentation(out / spec["editable"]["deck"])
    assert all(not sh.text_frame.text.strip() for sh in blank.slides[0].shapes if sh.has_text_frame)
    dest = X.fill_native(out, spec, {"S1": "新标题", "S2": "一行\n两行"}, tmp_path / "f.pptx")
    texts = [sh.text_frame.text for sh in Presentation(dest).slides[0].shapes if sh.has_text_frame]
    assert "新标题" in texts and "一行\n两行" in texts
    assert (out / "kb.sqlite").exists() and (out / "manifest.jsonl").read_text("utf-8").strip()


def test_slot_text_fits():
    size, text = kb_deck.fit_size("额度5个月没有变，业务在涨：实际人月从7月129.4升到11月159.2", 120, 20, 24, False)
    assert size == 14.0 and text and not text[-1].isdigit()
    order = kb_deck.reading_order([{"id": "b", "box": [0.5, 0.1, 0.9, 0.2]}, {"id": "a", "box": [0.1, 0.11, 0.4, 0.2]},
                                   {"id": "c", "box": [0.1, 0.5, 0.4, 0.6]}])
    assert [s["id"] for s in order] == ["a", "b", "c"]


def test_hard_pack_is_made_tidy_by_rules():
    from app_studio.__main__ import load_dir
    sets, _ = load_dir([str(ROOT / "examples" / "inputs" / "hc-hard-zh")])
    by = {ds["label"]: ds for ds in sets}
    latest = by["tracker.各BU汇总最新"]
    assert latest["shaped"]["header_row"] == 16 and {"月份", "人月", "状态", "快照"} <= {c["key"] for c in latest["columns"]}
    assert {r["快照"] for r in latest["rows"]} == {"2026-11"}
    assert {"系统部/NA", "项目名称", "投入比例", "申报比例"} <= {c["key"] for c in by["worklog.2611"]["columns"]}
    assert "支持人工号" in {c["key"] for c in by["visa.Sheet2"]["columns"]}     # no header: named by its values
    p = intent.apply(intent.guess("做一个资源管控看板，按系统部看呼唤人月有没有超额度", sets), {})
    assert p["target_grain"] == "年度" and p["by"]["key"] == "需求系统部"
    c = exports.compute(p, sets)
    assert c["alab"] == "全年需求" and c["split"] and c["total"]["actual"] == 1108.17
