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
