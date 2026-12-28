"""Vision judge: skip without a model; a weak score drops the canvas so arrange can run."""
from __future__ import annotations

import copy

from deck_engine.studio import judge, provider


def test_skip_when_no_vision(monkeypatch):
    monkeypatch.setattr(provider, "vision_target", lambda: None)
    assert judge.available() is False
    pg = {"title": "t", "blocks": [{"type": "kpis", "items": [{"label": "a", "value": "1"}]}], "own": {"layout": "canvas", "boxes": []}, "k": 0}
    r = judge.review([pg], {0: b"not-a-jpeg"})
    assert r["ran"] is False and pg.get("own")


def test_weak_page_loses_its_canvas(monkeypatch):
    monkeypatch.setattr(judge, "available", lambda: True)
    monkeypatch.setattr(judge, "score", lambda blob: {"score": 40, "why": "empty third", "weak": ["empty area"], "skip": False})
    pg = {"title": "t", "blocks": [{"type": "kpis", "items": [{"label": "a", "value": "1"}]}], "own": {"layout": "canvas", "boxes": [{"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2, "text": "t"}]}, "k": 3}
    r = judge.review([copy.deepcopy(pg), copy.deepcopy(pg)], {0: b"x", 1: b"y"})
    assert r["ran"] and r["redesign"] == [0, 1]


def test_score_skip_on_bad_json(monkeypatch):
    monkeypatch.setattr(provider, "vision_target", lambda: {"name": "ascend", "base": "http://127.0.0.1:9", "vision": "qwen3.8-27b", "cap": 100, "proxy": False, "key_name": None})

    def boom(*a, **k):
        raise provider.ProviderError("nope")

    monkeypatch.setattr(provider, "see_at", boom)
    got = judge.score(b"x")
    assert got["skip"] is True and got["score"] is None
