"""KB toolbox: ranking, slot assignment, budget repairs and the editable fill. Fictional data, no network."""
import json
import tempfile
from pathlib import Path

from deck_engine.studio import kb

SPEC = {"id": "demo", "size": [1280, 720], "tone": "fictional", "slots": [
    {"id": "S1", "role": "title", "box": [0.05, 0.05, 0.6, 0.12], "chars": 12, "size_pt": 24, "color": "#222222", "instruction": "t"},
    {"id": "S2", "role": "kpi", "box": [0.1, 0.3, 0.25, 0.4], "chars": 3, "size_pt": 28, "color": "#A83B33", "instruction": "k"},
    {"id": "S3", "role": "kpi", "box": [0.3, 0.3, 0.45, 0.4], "chars": 3, "size_pt": 28, "color": "#A83B33", "instruction": "k"},
    {"id": "S4", "role": "body", "box": [0.1, 0.5, 0.8, 0.56], "chars": 20, "size_pt": 12, "color": "#333333", "instruction": "b"}]}


def test_fit_and_rank():
    need = kb.need_of({"title": "x", "kpis": ["1", "2"], "bodies": ["b"]})
    assert kb.fit_score({"title": 1, "kpi": 2, "body": 1}, need) == 1.0
    assert kb.fit_score({"title": 1, "body": 1}, need) < 0.6          # both kpis missing
    ranked = kb.rank([{"id": "a", "archetype": "vs-comparison", "purpose": "before vs after", "counts": {"title": 1, "kpi": 2, "body": 1}},
                      {"id": "b", "archetype": "calendar-gantt", "purpose": "monthly plan", "counts": {"title": 1}}],
                     "before after comparison", need)
    assert ranked[0]["id"] == "a" and ranked[0]["score"] > ranked[1]["score"]


def test_assign_never_invents_a_figure():
    t = kb.assign(SPEC, {"title": "年度复盘 (示例)", "kpis": ["98%"], "bodies": ["流程打通：三步自动流转"]})
    assert t == {"S1": "年度复盘 (示例)", "S2": "98%", "S3": "", "S4": "流程打通：三步自动流转"}


def test_budget_report():
    bad = kb.budget_report(SPEC, {"S1": "这是一个明显超出字数预算的很长很长的页面标题"})
    assert bad and bad[0]["slot"] == "S1" and "shorten" in bad[0]["repair"]
    assert kb.budget_report(SPEC, {"S1": "年度复盘"}) == []


def test_fill_is_editable_pptx():
    from PIL import Image
    from pptx import Presentation
    with tempfile.TemporaryDirectory() as t:
        bg = Path(t) / "bg.jpg"
        Image.new("RGB", (1280, 720), (250, 240, 238)).save(bg)
        out = kb.fill(bg, SPEC, {"S1": "年度复盘 (示例)", "S2": "98%", "S4": "流程打通"}, Path(t) / "x.pptx")
        p = Presentation(out)
        s = p.slides[0]
        names = [sh.name for sh in s.shapes]
        assert names[0] == "background (art)"
        assert "S3 kpi" not in names                      # empty kpi slot dropped, not filled
        texts = {sh.name: sh.text_frame.text for sh in s.shapes if sh.has_text_frame}
        assert texts == {"S1 title": "年度复盘 (示例)", "S2 kpi": "98%", "S4 body": "流程打通"}
        assert abs(p.slide_height / p.slide_width - 720 / 1280) < 0.001
        assert "S2 kpi: k" in s.notes_slide.notes_text_frame.text
