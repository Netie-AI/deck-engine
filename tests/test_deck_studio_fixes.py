"""Regression tests for the 8 ranked Deck Studio live-run fixes."""
from __future__ import annotations

from deck_engine import critic


def test_fix1_critic_handles_none_blocks_and_never_aborts(monkeypatch):
    """Fix 1: blocks=None must not raise TypeError, and critic errors must not abort a finished deck."""
    spec = {
        "meta": {"lang": "en"},
        "style": {"pack": "consult", "density": "normal"},
        "slides": [
            {"layout": "cover", "title": "Launch Overview", "blocks": None},
            {"layout": "cards", "title": "Drone reaches 45 km range", "blocks": None, "source": "Test"},
        ],
    }
    info = {
        "style": {"pack": "consult", "density": "normal"},
        "coverage_target": 0.45,
        "slides": [
            {"i": 0, "layout": "cover", "family": "cover", "title": "Launch Overview", "blocks": []},
            {"i": 1, "layout": "cards", "family": "grid", "title": "Drone reaches 45 km range", "blocks": []},
        ],
    }
    measured = [
        {"issues": [], "metrics": {"title_lines": 1, "coverage": 0.5, "min_font": 18, "min_prose": 18, "empty_square_px": 0, "text_rects": []}},
        {"issues": [], "metrics": {"title_lines": 1, "coverage": 0.5, "min_font": 18, "min_prose": 18, "empty_square_px": 0, "text_rects": []}},
    ]
    rep = critic.review(info, measured, [], spec)
    assert isinstance(rep, dict)
    assert len(rep["slides"]) == 2

    def boom(*_a, **_kw):
        raise RuntimeError("simulated critic crash")

    monkeypatch.setattr(critic, "review", boom)
    fallback = critic.safe_review(info, measured, [], spec)
    assert fallback["ok"] is True
    assert any(x["rule"] == "critic_error" for x in fallback["deck_issues"])


def test_fix2_fit_dense_keeps_blocks_never_dumps_notes_and_splits_overflow(monkeypatch):
    """Fix 2: fit_dense must never paste raw notes or drop blocks, and splits overflowing pages."""
    from deck_engine.studio.work import front as FR

    raw_notes = "Region | Q1 | Q2 | Q3 | Notes\nEast | 120 | 140 | 160 | pipe-separated raw dump\nSouth | 80 | 95 | 110 | raw line"
    spec = {
        "style": {"pack": "hw-report", "density": "dense"},
        "slides": [
            {"layout": "cover", "title": "Q2 Review"},
            {
                "layout": "split",
                "title": "East region hit 160 units",
                "blocks": [
                    {"type": "kpis", "items": [{"label": "Units", "value": "160"}]},
                    {"type": "cards", "items": [{"title": "East", "text": "Up 14%"}, {"title": "South", "text": "Up 16%"}]},
                ],
            },
        ],
    }

    # Case A: thin non-overflowing page keeps its structured blocks and never injects raw notes
    monkeypatch.setattr(FR, "_page_overflows", lambda s, st: False)
    monkeypatch.setattr(FR, "settle_spec", lambda sp, originals=None: sp)
    out = FR.fit_dense(spec, raw_notes, "zh")
    assert len(out["slides"]) == 2
    blocks = out["slides"][1]["blocks"]
    assert [b["type"] for b in blocks] == ["kpis", "cards"]
    assert "pipe-separated" not in str(out)
    assert "。" not in str(out)

    # Case B: overflowing page splits into two pages preserving all structured blocks
    monkeypatch.setattr(FR, "_page_overflows", lambda s, st: len(s.get("blocks") or []) > 1)
    out_split = FR.fit_dense(spec, raw_notes, "zh")
    assert len(out_split["slides"]) == 3
    assert [b["type"] for b in out_split["slides"][1]["blocks"]] == ["kpis"]
    assert [b["type"] for b in out_split["slides"][2]["blocks"]] == ["cards"]
    assert "（续）" in out_split["slides"][2]["title"]


def test_fix3_critic_and_page_flaws_fail_overlap_narrow_column_and_mixed_units():
    """Fix 3: governance must fail box/title/KPI overlap, narrow columns, and mixed-unit charts."""
    import io
    from pptx import Presentation
    from pptx.util import Inches
    from deck_engine.studio import page_flaws

    spec = {
        "meta": {"lang": "en"},
        "style": {"pack": "consult", "density": "normal"},
        "slides": [
            {
                "layout": "canvas",
                "title": "Q2 KPI summary",
                "source": "Finance",
                "boxes": [
                    {"id": "title", "role": "title", "x": 0.05, "y": 0.05, "w": 0.45, "h": 0.12, "text": "Q2 Revenue Growth"},
                    {"id": "badge", "role": "badge", "x": 0.35, "y": 0.06, "w": 0.20, "h": 0.10, "text": "On Track"},
                    {"id": "squish", "role": "body", "x": 0.85, "y": 0.25, "w": 0.04, "h": 0.30, "text": "Quarterly notes column"},
                ],
                "blocks": [
                    {
                        "type": "chart",
                        "kind": "bar",
                        "categories": ["Q1", "Q2"],
                        "series": [
                            {"name": "Margin (%)", "values": [3.8, 4.2]},
                            {"name": "Revenue ($k)", "values": [890, 940]},
                        ],
                    }
                ],
            }
        ],
    }
    info = {
        "style": {"pack": "consult", "density": "normal"},
        "coverage_target": 0.45,
        "slides": [
            {"i": 0, "layout": "canvas", "family": "dashboard", "title": "Q2 KPI summary", "blocks": []},
        ],
    }
    measured = [
        {"issues": [], "metrics": {"title_lines": 1, "coverage": 0.6, "min_font": 18, "min_prose": 18, "empty_square_px": 0, "text_rects": []}},
    ]
    rep = critic.review(info, measured, [], spec)
    fail_rules = {iss["rule"] for iss in rep["slides"][0]["issues"] if iss["severity"] == "fail"}
    assert rep["ok"] is False
    assert "box_overlap" in fail_rules
    assert "narrow_column" in fail_rules
    assert "mixed_chart_units" in fail_rules

    # PPTX-level page_flaws must also catch overlapping text boxes and narrow columns
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    tb1 = sl.shapes.add_textbox(Inches(1.0), Inches(1.0), Inches(4.0), Inches(1.0))
    tb1.text_frame.text = "88 RMB Ticket"
    tb2 = sl.shapes.add_textbox(Inches(2.0), Inches(1.1), Inches(3.0), Inches(1.0))
    tb2.text_frame.text = "Early bird discount details"
    tb3 = sl.shapes.add_textbox(Inches(11.5), Inches(2.0), Inches(0.5), Inches(2.0))
    tb3.text_frame.text = "Squished narrow column text"
    buf = io.BytesIO()
    prs.save(buf)
    found = page_flaws.flaws(buf.getvalue())
    kinds = {f["kind"] for f in found}
    assert "overlap" in kinds
    assert "narrow_col" in kinds
