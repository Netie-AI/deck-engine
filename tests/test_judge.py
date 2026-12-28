"""Vision judge: skip without a model; a weak page is redesigned, not dropped to arrange; a miss continues."""
from __future__ import annotations

import copy

from deck_engine.studio import judge, provider


def test_skip_when_no_vision(monkeypatch):
    monkeypatch.setattr(provider, "vision_target", lambda: None)
    assert judge.available() is False
    pg = {"title": "t", "blocks": [{"type": "kpis", "items": [{"label": "a", "value": "1"}]}], "own": {"layout": "canvas", "boxes": []}, "k": 0}
    r = judge.review([pg], {0: b"not-a-jpeg"})
    assert r["ran"] is False and pg.get("own")


def test_weak_page_is_redesigned_not_dropped(monkeypatch):
    monkeypatch.setattr(judge, "available", lambda: True)
    monkeypatch.setattr(judge, "score", lambda blob: {"score": 40, "why": "empty third", "weak": ["empty area"], "skip": False})
    called = []

    def compose(pg, *a, **k):
        called.append(dict(pg))
        pg = copy.deepcopy(pg)
        pg["own"] = {"layout": "canvas", "boxes": [{"role": "title", "x": 0.05, "y": 0.08, "w": 0.9, "h": 0.12, "text": "t"}]}
        return pg

    monkeypatch.setattr("deck_engine.studio.pagewise.compose", compose)
    pg = {"title": "t", "blocks": [{"type": "kpis", "items": [{"label": "a", "value": "1"}]},
                                  {"type": "cards", "items": [{"title": "One", "text": "Keep"}]}],
          "own": {"layout": "canvas", "boxes": [{"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2, "text": "t"}]}, "k": 3}
    pages = [copy.deepcopy(pg), copy.deepcopy(pg)]
    r = judge.review(pages, {0: b"x", 1: b"y"}, ask=lambda *a, **k: {})
    assert r["ran"] and r["redesign"] == [0, 1]
    assert len(called) == 2
    assert all((p.get("own") or {}).get("layout") == "canvas" for p in pages)
    assert all(p.get("_judge_old") == 40 for p in pages)


def test_one_vision_miss_does_not_abort_the_deck(monkeypatch):
    monkeypatch.setattr(judge, "available", lambda: True)
    scores = iter([
        {"score": None, "why": "boom", "weak": [], "skip": True},
        {"score": 40, "why": "empty third", "weak": ["empty area"], "skip": False},
    ])
    monkeypatch.setattr(judge, "score", lambda blob: next(scores))
    called = []
    monkeypatch.setattr("deck_engine.studio.pagewise.compose", lambda pg, *a, **k: called.append(1) or pg)
    pg = {"title": "t", "blocks": [{"type": "kpis"}, {"type": "cards"}], "own": {"layout": "canvas", "boxes": [{}]}, "k": 0}
    r = judge.review([copy.deepcopy(pg), copy.deepcopy(pg)], {0: b"a", 1: b"b"}, ask=lambda *a, **k: {})
    assert r["ran"] and r["redesign"] == [1]
    assert called == [1]


def test_score_skip_on_bad_json(monkeypatch):
    monkeypatch.setattr(provider, "vision_target", lambda: {"name": "ascend", "base": "http://127.0.0.1:9", "vision": "qwen3.8-27b", "cap": 100, "proxy": False, "key_name": None})

    def boom(*a, **k):
        raise provider.ProviderError("nope")

    monkeypatch.setattr(provider, "see_at", boom)
    got = judge.score(b"x")
    assert got["skip"] is True and got["score"] is None
