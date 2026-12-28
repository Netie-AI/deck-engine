"""Deterministic visual quality: the model explores, craft.py scores the boxes."""
from __future__ import annotations

import copy

from deck_engine.studio import craft, pagewise as P
from tests.test_pagewise_design import BOXES, PG


GOOD = [
    {"x": 0.05, "y": 0.05, "w": 0.9, "h": 0.10, "role": "title", "text": "Cost fell 12 percent", "size": 36, "bold": True},
    {"x": 0.05, "y": 0.18, "w": 0.9, "h": 0.05, "role": "message", "text": "Cut travel first", "size": 18},
    {"x": 0.05, "y": 0.26, "w": 0.9, "h": 0.14, "block": {"type": "kpis"}},
    {"x": 0.05, "y": 0.42, "w": 0.58, "h": 0.40, "block": {"type": "table"}},
    {"x": 0.66, "y": 0.42, "w": 0.29, "h": 0.40, "block": {"type": "cards"}},
    {"x": 0.05, "y": 0.86, "w": 0.9, "h": 0.08, "role": "takeaway", "text": "Freeze the plan", "size": 18, "fill": "#FDF0F1"},
]


def test_a_full_page_scores_high():
    n, bad = craft.score(GOOD)
    assert n >= 80 and not [x for x in bad if x in craft.FAIL], bad


def test_one_fail_class_fault_drops_below_the_compose_target():
    """A single overlap used to score 84 and pass 70. Fail-class faults now cost 35."""
    hit = copy.deepcopy(GOOD)
    hit[3]["x"], hit[3]["w"] = 0.4, 0.5
    n, bad = craft.score(hit)
    assert "overlap" in bad and n <= 65


def test_offslide_and_contrast_and_readability_are_scored():
    off = copy.deepcopy(GOOD)
    off[2]["x"], off[2]["w"] = 0.7, 0.5
    n, bad = craft.score(off)
    assert "offslide" in bad and n <= 65

    pale = copy.deepcopy(GOOD)
    pale[0]["color"], pale[0]["fill"] = "#AAAAAA", "#BBBBBB"
    n, bad = craft.score(pale)
    assert "contrast" in bad and n <= 65

    packed = copy.deepcopy(GOOD)
    packed[0]["text"] = "This title is far too long to fit in a tiny box without wrapping or shrinking under 14 px"
    packed[0]["w"], packed[0]["h"], packed[0]["size"] = 0.12, 0.04, 11
    n, bad = craft.score(packed)
    assert "readability" in bad and n <= 65


def test_empty_and_tiny_fail():
    tiny = [{"x": 0.4, "y": 0.4, "w": 0.2, "h": 0.04, "block": {"type": "cards"}}]
    n, bad = craft.score(tiny)
    assert n < 70 and {"hierarchy", "density", "readability"} & set(bad)


def test_a_001_shift_is_the_same_design():
    a = {"own": {"layout": "canvas", "boxes": GOOD}}
    nudged = copy.deepcopy(GOOD)
    for b in nudged:
        b["x"] = round(b["x"] + 0.01, 4)
        b["y"] = round(b["y"] + 0.01, 4)
    b = {"own": {"layout": "canvas", "boxes": nudged}}
    assert craft.skeleton(a) == craft.skeleton(b)
    assert not craft.distinct([a], [b])


def test_layout_sig_tells_two_skeletons_apart():
    a = {"own": {"layout": "canvas", "boxes": GOOD}}
    other = copy.deepcopy(GOOD)
    other[3]["w"], other[4]["x"], other[4]["w"] = 0.29, 0.05, 0.9
    other[4]["y"] = 0.88
    b = {"own": {"layout": "canvas", "boxes": other}}
    assert craft.layout_sig(a) != craft.layout_sig(b)
    assert craft.distinct([a], [b])
    assert craft.layout_sig({"k": 1}) != craft.layout_sig({"k": 12})


def test_distinct_sees_form_and_style_changes():
    a = {"own": {"layout": "canvas", "boxes": GOOD}}
    other = copy.deepcopy(GOOD)
    other[2]["form"] = "rings"
    other[5]["fill"] = "#0B1F3A"
    b = {"own": {"layout": "canvas", "boxes": other}}
    assert craft.distinct([a], [b])


def test_a_recolour_is_not_a_distinct_layout():
    """Live v0/v2 were counted distinct only because fills differed. Structure decides."""
    a = {"own": {"layout": "canvas", "boxes": GOOD}}
    other = copy.deepcopy(GOOD)
    other[5]["fill"] = "#0B1F3A"
    other[0]["color"] = "#C7000B"
    b = {"own": {"layout": "canvas", "boxes": other}}
    assert craft.skeleton(a) == craft.skeleton(b)
    assert not craft.distinct([a], [b])


def test_a_005_text_overlap_is_a_fail():
    """fill_missing used 0.01 slack, so a 0.005 chrome-on-content hit scored 80."""
    hit = copy.deepcopy(GOOD)
    hit.append({"x": 0.05, "y": 0.145, "w": 0.9, "h": 0.04, "role": "kicker", "text": "Results", "size": 16})
    n, bad = craft.score(hit)
    assert "overlap" in bad and n < 80


def test_prose_under_16px_and_a_narrow_table_are_unreadable():
    packed = copy.deepcopy(GOOD)
    packed[1]["size"] = 14
    n, bad = craft.score(packed)
    assert "readability" in bad and n < 80
    thin = copy.deepcopy(GOOD)
    thin[3]["w"] = 0.18
    thin[3]["block"] = {"type": "table", "columns": [{"key": "a"}, {"key": "b"}, {"key": "c"}]}
    n, bad = craft.score(thin)
    assert "readability" in bad and n < 80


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
        return {"boxes": BOXES}

    out = P.compose(pg, ask, "English", "Invent any skeleton", 0, source="H1 figures, invented")
    assert out["own"]["layout"] == "canvas"
    n, bad = craft.score(P.bind_boxes(out, "H1 figures, invented"),
                         need=P.needed(out, "H1 figures, invented"), n_blocks=3)
    assert not [x for x in bad if x in craft.FAIL], bad


def test_cards_that_would_shrink_are_unreadable():
    packed = copy.deepcopy(GOOD)
    packed[4]["h"] = 0.10
    packed[4]["block"] = {"type": "cards", "items": [
        {"title": "Loyalty stamps",
         "text": "The stamp card brought 1200 lapsed customers back in September and they spent more."},
        {"title": "Batch baking",
         "text": "Baking in three smaller batches cut end-of-day waste by a third this quarter."},
    ]}
    n, bad = craft.score(packed)
    assert "readability" in bad and n < 80


def test_mend_widens_a_narrow_table_and_reflows():
    boxes = copy.deepcopy(GOOD)
    boxes[3]["w"] = 0.24
    boxes[3]["block"] = {"type": "table", "columns": [{"key": "a"}, {"key": "b"}, {"key": "c"}]}
    pg = {"blocks": [boxes[2]["block"], boxes[3]["block"], boxes[4]["block"]]}
    fixed = craft.mend(boxes, pg)
    table = next(b for b in fixed if (b.get("block") or {}).get("type") == "table")
    assert float(table["w"]) >= 0.28
    n, bad = craft.score(fixed)
    assert "readability" not in bad, bad
    assert n >= 80 or not any(x in craft.FAIL for x in bad), (n, bad)


def test_compose_keeps_a_mended_canvas(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    pg = copy.deepcopy(PG)
    thin = copy.deepcopy(BOXES)
    for b in thin:
        if b.get("i") == 1:
            b["w"] = 0.24

    def ask(system, prompt, need):
        return {"boxes": thin}

    out = P.compose(pg, ask, "English", "any", 0, source="H1 figures, invented")
    assert out.get("own", {}).get("layout") == "canvas"
    table = next(b for b in out["own"]["boxes"] if b.get("i") == 1)
    assert float(table["w"]) >= 0.28


def test_empty_band_and_stretched_table_are_fail_class():
    sparse = copy.deepcopy(GOOD)
    sparse[3]["h"] = 0.08
    sparse[4]["h"] = 0.08
    n, bad = craft.score(sparse)
    assert "empty" in craft.FAIL
    assert "empty" in bad and n < 80
    tall = copy.deepcopy(GOOD)
    tall[3]["h"] = 0.62
    tall[3]["block"] = {"type": "table", "rows": [{"a": 1}, {"a": 2}]}
    _, bad2 = craft.score(tall)
    assert "empty" in bad2


def test_canvas_alt_rejects_an_arrange_fallback():
    canvas = [{"own": {"layout": "canvas", "boxes": BOXES}, "blocks": PG["blocks"]}]
    arrange = [{"blocks": PG["blocks"], "k": 1}]
    assert P.canvas_alt(canvas)
    assert not P.canvas_alt(arrange)
    assert not P.canvas_alt(canvas + arrange)
    assert P.any_canvas(canvas + arrange)
    assert not P.any_canvas(arrange)
