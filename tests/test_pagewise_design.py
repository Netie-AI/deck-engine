"""Canvas compose: model places blocks; a miss falls back to arrange; same-mode skips compose."""
from __future__ import annotations

import copy

from deck_engine.studio import pagewise as P

PG = {
    "title": "Cost fell 12 percent",
    "subtitle": "H1",
    "message": "Cut travel first",
    "takeaway": "Freeze the plan",
    "notes": "",
    "chapter": "Result",
    "k": 1,
    "facts": ["H1"],
    "blocks": [
        {"type": "kpis", "items": [{"label": "a", "value": "12"}, {"label": "b", "value": "3"}]},
        {"type": "table", "columns": [{"key": "a", "label": "Who"}, {"key": "b", "label": "What"}],
         "rows": [{"a": "A", "b": "B"}, {"a": "C", "b": "D"}]},
        {"type": "cards", "items": [{"title": "One", "text": "Keep this"}, {"title": "Two", "text": "And this"}]},
    ],
}


def test_placed_keeps_every_block_and_a_title_band():
    got = {"boxes": [
        {"i": 0, "x": 0.05, "y": 0.22, "w": 0.9, "h": 0.12},
        {"i": 1, "x": 0.05, "y": 0.36, "w": 0.58, "h": 0.5},
        {"i": 2, "x": 0.66, "y": 0.36, "w": 0.29, "h": 0.5},
    ]}
    boxes = P.placed(got, PG)
    assert boxes and boxes[0]["role"] == "title" and boxes[0]["text"] == PG["title"]
    assert [b["block"]["type"] for b in boxes if b.get("block")] == ["kpis", "table", "cards"]


def test_placed_rejects_overlap_and_missing():
    bad = {"boxes": [
        {"i": 0, "x": 0.1, "y": 0.3, "w": 0.6, "h": 0.5},
        {"i": 1, "x": 0.2, "y": 0.35, "w": 0.6, "h": 0.5},
    ]}
    assert P.placed(bad, PG) is None
    assert P.placed({"boxes": [{"i": 0, "x": 0.05, "y": 0.3, "w": 0.4, "h": 0.4}]}, PG) is None


def test_compose_sets_canvas_own_from_a_small_answer(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    pg = copy.deepcopy(PG)

    def ask(system, prompt, need):
        assert need == "boxes" and "HINT" not in system
        return {"boxes": [
            {"i": 0, "x": 0.05, "y": 0.22, "w": 0.9, "h": 0.12},
            {"i": 1, "x": 0.05, "y": 0.36, "w": 0.58, "h": 0.5},
            {"i": 2, "x": 0.66, "y": 0.36, "w": 0.29, "h": 0.5},
        ]}

    out = P.compose(pg, ask, "English", P.FAMILIES[0], 0)
    assert out["own"]["layout"] == "canvas"
    assert len(out["own"]["boxes"]) >= 4
    sl = P.own_slide(out, "src")
    assert sl["layout"] == "canvas" and sl["boxes"] and "blocks" not in sl


def test_compose_falls_back_when_the_model_returns_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    pg = copy.deepcopy(PG)

    def ask(system, prompt, need):
        return {"boxes": []}

    out = P.compose(pg, ask, "English", P.FAMILIES[1], 1)
    assert "own" not in out
    lay, bs = P.arrange(out["blocks"], out["k"])
    assert lay in ("stack", "panels") and bs


def test_two_pages_get_different_family_hints():
    assert P.FAMILIES[0] != P.FAMILIES[1]
    assert len(set(P.FAMILIES)) == len(P.FAMILIES) >= 8
    assert "Invent" in P.DESIGN and "not a cage" in P.DESIGN
