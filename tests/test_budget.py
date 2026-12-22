"""Capacity budgets, fit-first repairs, 4 repair rounds with the best kept. Fictional text only."""
import json

import pytest

from deck_engine import engine, html
from deck_engine.studio import budget, build, model, provider
from tests.test_battle_deck import OUTLINE, THIN_SPEC, regions  # noqa: F401


def words(n, zh):
    return ("数据中心供电制冷承重" * 80)[:n] if zh else ("capacity planning power cooling rack density " * 40)[:n]


def spec_with(items, zh, pack="hw-report"):
    return {"kind": "deck", "meta": {"title": "t", "lang": "zh" if zh else "en"}, "style": {"pack": pack, "density": "dense"},
            "slides": [{"layout": "auto", "title": "标题" if zh else "Title",
                        "blocks": [{"type": "kpis", "items": [{"label": "a", "value": "1"}, {"label": "b", "value": "2"}]},
                                   {"type": "cards", "items": items}]}]}


def card_items(n, zh, mult, pack="hw-report", with_points=True):
    st = budget.style_for({"pack": pack, "density": "dense"})
    probe = [{"title": "T", "text": "x", "points": ["p"]} for _ in range(n)]
    _doc, info = html.build(spec_with(probe, zh, pack))
    box = next(b for b in info["slides"][0]["blocks"] if b["type"] == "cards")["box"]
    b = budget.cards_block(probe, box[2], box[3], st, zh)["per_card"][0]
    return [{"title": words(int(b["title"] * mult), zh), "text": words(int(b["body"] * mult), zh),
             "points": [words(int(b["point_chars"] * mult), zh)] * max(1, b["points"])} for _ in range(n)]


def fit_issues(spec):
    rep = engine.render(spec, formats=("html",))["report"]
    return [i for s in rep["slides"] for i in s["issues"] if i["rule"] in ("overflow", "shrunk", "min_font")]


@pytest.mark.parametrize("zh,n,pack", [(False, 3, "hw-report"), (False, 4, "consult"), (True, 3, "hw-report"), (True, 4, "cinematic-blue")])
def test_text_at_its_budget_fits_and_text_well_over_it_does_not(zh, n, pack):
    assert fit_issues(spec_with(card_items(n, zh, 1.0, pack), zh, pack)) == []        # at budget: no overflow, no shrink, no min_font
    assert fit_issues(spec_with(card_items(n, zh, 1.7, pack), zh, pack))              # over it: the page reports a fit problem


def test_budget_gets_smaller_with_more_cards_and_chinese_holds_fewer_characters():
    st = budget.style_for({"pack": "hw-report", "density": "dense"})
    w = 1740
    a = budget.card(*budget.grid(3, w, 330, st)[2:], st, False)
    b = budget.card(*budget.grid(4, w, 330, st)[2:], st, False)
    z = budget.card(*budget.grid(3, w, 330, st)[2:], st, True)
    assert b["body"] < a["body"] and b["title"] < a["title"]
    assert z["body"] < a["body"] / 1.5 and z["title"] < a["title"] / 1.5
    assert budget.px(st, "small") >= 14 and budget.px(st, "foot") == 14


def test_the_guide_and_slide_context_carry_numbers_for_both_languages():
    en = budget.guide({"pack": "hw-report", "density": "dense", "lang": "en"})
    zh = budget.guide({"pack": "hw-report", "density": "dense", "lang": "zh"})
    assert "## Text budgets (characters" in en and "Chinese characters" in zh
    assert "cards, 4 in a full-height row" in en and "move the last block to a new slide" in en
    ctx = budget.slide_context(OUTLINE, {"pack": "hw-report", "density": "dense"})
    assert "slide 2 (auto)" in ctx and "slide 1" not in ctx and "slide 3" not in ctx      # cover and closing have no budget


def overflow_result(zh=False):
    items = card_items(4, zh, 1.0)
    items[3] = {"title": words(80, zh), "text": words(1400 if not zh else 700, zh), "points": ["a"] * 4}
    spec = spec_with(items, zh)
    spec["slides"][0]["source"] = "Fictional example data, not real"
    res = build.problems(spec, {"brief": "x (fictional)", "density": "dense", "_writer": "model", "lang": "zh" if zh else "en"}, [])
    return res


def test_repair_lines_give_the_exact_budget_of_the_box_that_overflowed():
    res = overflow_result()
    lines = build.repair_lines(res, {"density": "dense", "pack": "hw-report", "lang": "en"})
    assert any("(fit_first)" in x and "Do not shrink type, do not add blocks" in x for x in lines)
    hit = next(x for x in lines if "card 4 body:" in x)
    assert "chars max, now 1" in hit and "slide 1 blocks[1] cards" in hit
    assert lines.index(next(x for x in lines if "(fit_first)" in x)) == 0              # fit first, before everything else


def test_a_slide_that_does_not_fit_holds_back_its_fill_lines_and_a_slide_that_fits_gets_a_room_budget():
    res = overflow_result()
    lines = ["fail slide 1 (dense_blocks): 3 distinct block(s); add 3", "warn slide 1 (coverage): thin"]
    out = budget.prioritise(lines, res, {"density": "dense", "pack": "hw-report", "lang": "en"})
    assert not any("dense_blocks" in x or "(coverage)" in x for x in out)               # held back while it overflows
    ok = build.problems(THIN_SPEC, {"brief": "x (fictional)", "density": "dense", "_writer": "model"}, [regions()])
    ok["report"]["slides"][1]["metrics"]["empty_rect"] = {"x": 100, "y": 500, "w": 900, "h": 300, "share": 0.3}
    out = budget.prioritise(["fail slide 2 (dense_empty_quarter): blank"], ok, {"density": "dense", "pack": "consult", "lang": "en"})
    room = next(x for x in out if "(room)" in x)
    assert "900x300px blank area" in room and "title <=" in room and "body <=" in room


def test_dense_decks_get_four_repairs_and_the_best_round_is_kept(monkeypatch):
    monkeypatch.setattr(build, "REPAIRS", 2)
    assert build.repair_cap({"density": "dense"}) == 4 and build.repair_cap({"density": "standard"}) == 2
    monkeypatch.setattr(build, "REPAIRS", 9)
    assert build.repair_cap({"density": "standard"}) == 4                                # never more than 4
    good = {"stage": "checked", "report": {"fails": 1, "score": 80.0, "dense": {"score": 0.5}}}
    worse_fails = {"stage": "checked", "report": {"fails": 2, "score": 99.0, "dense": {"score": 1.0}}}
    better_dense = {"stage": "checked", "report": {"fails": 1, "score": 70.0, "dense": {"score": 0.8}}}
    better_score = {"stage": "checked", "report": {"fails": 1, "score": 85.0, "dense": {"score": 0.5}}}
    assert build.quality(good) < build.quality(worse_fails)                               # fails first
    assert build.quality(better_dense) < build.quality(good)                              # then dense score
    assert build.quality(better_score) < build.quality(good)                              # then score
    assert build.quality({"stage": "spec", "errors": ["x"]}) > build.quality(worse_fails)


def test_design_keeps_the_best_round_when_a_later_repair_is_worse(monkeypatch):
    fits = dict(THIN_SPEC)
    full = json.loads(json.dumps(THIN_SPEC))
    full["slides"][1]["blocks"] = [{"type": "bullets", "items": ["a", "b"]}]
    bad = json.loads(json.dumps(THIN_SPEC))
    bad["slides"][1]["title"] = "East leads Q3 revenue at 987.6m and margin of 55.5 percent"      # figures the data does not hold
    answers = iter([THIN_SPEC, full, bad, bad, bad])
    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", lambda *a, **k: (json.dumps(next(answers)), {"model": "fake"}))
    monkeypatch.setattr(provider, "destination", lambda: "custom")
    monkeypatch.setattr(build, "REPAIRS", 2)
    seen = []
    real = build.quality
    monkeypatch.setattr(build, "quality", lambda r: (seen.append(real(r)) or real(r)))
    res = build.design({"brief": "Q3 (fictional)", "density": "packed", "pack": "consult"}, [regions()], OUTLINE)
    assert res["rounds"] == 4 and len(set(seen)) >= 2
    assert res["report"]["fails"] == min(q[0] for q in seen) < max(q[0] for q in seen)   # the kept deck is the best seen, not the last
