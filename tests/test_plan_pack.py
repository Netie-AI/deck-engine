"""Plan pack through SAME MODE: which papers it takes, what a weak model gets, the files a run leaves. Invented fixture only."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import openpyxl
import pytest
from pptx import Presentation

from deck_engine.studio import plan_pack as P
from deck_engine.studio import same

sys.path.insert(0, str(Path(__file__).parent))
from plan_pack_fixture import plan_docx, template_pptx  # noqa: E402
from plan_writer import Tidy  # noqa: E402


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


def test_sample_page_is_read_as_same_map_cards():
    from deck_engine.studio import deck_like as DL
    sample = DL.Sample(template_pptx())
    m = sample.pages[0].get("map")
    assert m and len(m["cards"]) >= 5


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
def test_weak_model_is_a_failed_run_and_never_the_rules_words(kind):
    """It used to hand over a file the rules wrote. A person took that for the model's work, so now there is no file and the reason is said."""
    with pytest.raises(P.PlanPackError, match="no usable answer"):
        P.run(plan_docx(), template_pptx(), "clean up this plan", ask=_weak(kind))


def _project(store, sample=None):
    pid = same.new_project(store, "林示例试用期", "虚构现场工程师")["id"]
    paper = store / "plan.docx"
    paper.write_bytes(plan_docx())
    same.add_file(store, pid, "plan.docx", paper)
    return pid, same.add_sample(store, "template.pptx", sample or template_pptx())["id"]


@pytest.mark.parametrize("model", [False, True])
def test_same_mode_run_leaves_a_deck_a_book_and_a_record(tmp_path, monkeypatch, model):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setattr(P, "default_ask", lambda: Tidy() if model else None)
    pid, sid = _project(tmp_path)
    run = same.make(tmp_path, pid, same.Make(sample=sid, request="整理这份分散的试用期计划", lang="zh"))
    rd = tmp_path / "same" / "projects" / pid / "runs" / run["id"]
    assert run["report"]["kind"] == "plan-pack" and run["report"]["ok"], run["report"]["fails"]
    assert run["report"]["more"][0]["url"].endswith("/table?download=1")
    assert len(Presentation(io.BytesIO((rd / "out.pptx").read_bytes())).slides) == 2
    assert openpyxl.load_workbook(rd / "out.xlsx").sheetnames == ["总表", "跟踪"]
    assert json.loads((rd / "plan.json").read_text("utf-8"))["where"] and len(list((rd / "model").glob("*.json"))) == len(run["report"]["calls"])


def test_the_memory_and_the_rules_of_the_sample_reach_the_writer(tmp_path, monkeypatch):
    w = Tidy()
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setattr(P, "default_ask", lambda: w)
    pid, sid = _project(tmp_path)
    same.make(tmp_path, pid, same.Make(sample=sid, request="整理", lang="zh"), known="主管姓周，只看结果")
    assert all("主管姓周，只看结果" in q for need, q in w.asked if need in ("sort", "slots", "layout"))


def test_a_failed_model_is_said_and_leaves_no_file(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setattr(P, "default_ask", lambda: _weak("raise"))
    pid, sid = _project(tmp_path)
    with pytest.raises(same.SameError, match="没有做文件"):
        same.make(tmp_path, pid, same.Make(sample=sid, request="整理", lang="zh"))
    assert not list((tmp_path / "same" / "projects" / pid / "runs").glob("*/out.pptx"))


@pytest.mark.parametrize("office", [True, False])
def test_demo_command_writes_files(tmp_path, monkeypatch, capsys, office):
    from deck_engine.studio import refs
    if office and not refs.soffice():
        pytest.skip("LibreOffice is not here")
    if not office:
        monkeypatch.setattr(refs, "soffice", lambda: None)
        monkeypatch.setattr(refs, "render_pptx", lambda *a, **k: 0)
    out = tmp_path / "demo"
    assert P.main(["--demo", "-o", str(out)]) == 0
    assert (out / "out.pptx").is_file() and (out / "out.xlsx").is_file()
    assert len(list(out.glob("p??.png"))) == (2 if office else 0) and ("no page pictures" in capsys.readouterr().out) == (not office)      # no pictures is said, never drawn up
