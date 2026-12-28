"""Deterministic visual quality: the model explores, craft.py scores the boxes."""
from __future__ import annotations

import copy

from deck_engine.studio import craft, pagewise as P
from tests.test_pagewise_design import PG


GOOD = [
    {"x": 0.05, "y": 0.05, "w": 0.9, "h": 0.08, "role": "title", "text": "t"},
    {"x": 0.05, "y": 0.22, "w": 0.9, "h": 0.12, "block": {"type": "kpis"}},
    {"x": 0.05, "y": 0.36, "w": 0.58, "h": 0.5, "block": {"type": "table"}},
    {"x": 0.66, "y": 0.36, "w": 0.29, "h": 0.5, "block": {"type": "cards"}},
]


def test_a_full_page_scores_high():
    n, bad = craft.score(GOOD)
    assert n >= 70 and not bad


def test_empty_and_tiny_fail():
    tiny = [{"x": 0.4, "y": 0.4, "w": 0.2, "h": 0.04, "block": {"type": "cards"}}]
    n, bad = craft.score(tiny)
    assert n < 70 and {"hierarchy", "density", "readability"} & set(bad)


def test_layout_sig_tells_two_skeletons_apart():
    a = {"own": {"layout": "canvas", "boxes": GOOD}}
    other = copy.deepcopy(GOOD)
    other[2]["w"], other[3]["x"], other[3]["w"] = 0.29, 0.05, 0.9
    other[3]["y"] = 0.88
    b = {"own": {"layout": "canvas", "boxes": other}}
    assert craft.layout_sig(a) != craft.layout_sig(b)
    assert craft.distinct([a], [b])
    assert craft.layout_sig({"k": 1}) != craft.layout_sig({"k": 12})


def test_n_designs_default_and_cap(monkeypatch):
    monkeypatch.delenv("DECK_STUDIO_DESIGNS", raising=False)
    assert P.n_designs() == 3
    monkeypatch.setenv("DECK_STUDIO_DESIGNS", "9")
    assert P.n_designs() == 6
    monkeypatch.setenv("DECK_STUDIO_DESIGNS", "1")
    assert P.n_designs() == 1


def test_compose_check_uses_craft(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    pg = copy.deepcopy(PG)

    def ask(system, prompt, need):
        return {"boxes": [
            {"i": 0, "x": 0.05, "y": 0.22, "w": 0.9, "h": 0.12},
            {"i": 1, "x": 0.05, "y": 0.36, "w": 0.58, "h": 0.5},
            {"i": 2, "x": 0.66, "y": 0.36, "w": 0.29, "h": 0.5},
        ]}

    out = P.compose(pg, ask, "English", P.FAMILIES[4], 0)
    assert out["own"]["layout"] == "canvas"
    n, _ = craft.score(out["own"]["boxes"])
    assert n >= 70
