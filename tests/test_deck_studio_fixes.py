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
