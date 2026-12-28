"""Taste is measured on the page: the pages the founder called slop are faulted, the pages he liked are not, pages with depth
hold for short and long words, and the largest type that fits is used."""
import copy
import json
from pathlib import Path

import pytest

from deck_engine import engine, schema
from deck_engine.studio import authored as A
from deck_engine.studio import bloom as B
from deck_engine.studio import layers as L
from deck_engine.studio import taste as T

ROOT = Path(__file__).resolve().parents[1]
SLOP = json.loads((ROOT / "tests" / "probes" / "taste" / "slop-2026-12-28.json").read_text("utf-8"))
SLOP.pop("about")
LAYERED = ("bleed", "behind", "window", "ledge", "deck3", "poster", "filmstrip", "orbit")
ZH = {"claim": "秋季借阅12,400册，同比增长9%", "kicker": "青禾社区图书馆（虚构）", "source": "来源：馆内统计（虚构）",
      "points": [{"title": "借阅量", "value": "12,400册", "text": "比去年秋季多了9%"}, {"title": "新增会员", "value": "860人", "text": "大多来自周末读书会"}, {"title": "读书会", "value": "24场", "text": "平均每场约36人入会"}]}
EN = {"claim": "Spring sales rose 13%, and waste fell to 5.9%", "kicker": "Hearth & Rye Bakery (fictional)", "source": "Source: bakery notes", "lang": "en",
      "points": [{"title": "Sales", "value": "412,000", "text": "up from 365,000 last spring"}, {"title": "Loaves sold", "value": "58,300", "text": "all three shops grew every month"},
                 {"title": "Waste", "value": "5.9%", "text": "down from 8.5% after daily bake planning"}, {"title": "Rating", "value": "4.7", "text": "out of 5, up from 4.4"}]}
BARE = {"claim": "把会议纪要交给机器，把时间还给客户", "kicker": "交付团队"}


def report(spec):
    return engine.render(spec, formats=("png",))["report"]["slides"]


def page(body=24, top=60, hole=0.0, chart=0.0, chars=600, layout="panels"):
    return {"layout": layout, "issues": [], "metrics": {"type": {str(body): chars, str(top): 10}, "seen": {"chart": chart, "art": 0}, "empty_rect": {"share": hole}}}


def test_each_fault_is_found_and_said_with_its_figure():
    assert T.judge(page())["faults"] == []
    rules = lambda p: {x["rule"] for x in T.judge(p)["faults"]}
    assert rules(page(body=15, chars=1200)) == {"small", "tiny"}
    assert rules(page(chars=100)) == {"quiet"} and rules(page(top=30)) == {"flat"} and rules(page(hole=.4)) == {"hole"}
    assert rules(page(chars=100, chart=.4)) == set()                  # a page that is mostly a chart is not quiet
    assert "40%" in T.judge(page(hole=.4))["faults"][0]["say"]


@pytest.mark.render
def test_the_pages_called_slop_are_faulted_and_get_louder():
    was = report(copy.deepcopy(SLOP))
    assert all(T.judge(s)["faults"] for s in was)
    _, now = T.settle(SLOP)
    louder = [T.facts(b)["voice"] - T.facts(a)["voice"] for a, b in zip(was, now["slides"])]
    assert sum(x > .8 for x in louder) >= 3 and min(louder) >= 0
    assert all(T.broken(b) <= T.broken(a) for a, b in zip(was, now["slides"]))
    assert not any("text_scale" in s for s in SLOP["slides"])         # the page given in is not touched


@pytest.mark.render
def test_one_sentence_cut_in_pieces_and_said_twice_is_faulted():
    spec = json.loads((ROOT / "tests" / "probes" / "taste" / "echo-2026-12-29.json").read_text("utf-8"))
    spec.pop("about")
    for page, s in zip(spec["slides"], report(spec)):
        assert {x["rule"] for x in T.judge(s, page)["faults"]} >= {"quiet", "echo"}
    c = json.loads((ROOT / "examples" / "bloom-iron-triangle.json").read_text("utf-8"))
    for words in (c, ZH, EN, BARE):                     # and no page of the library is, whatever it is given
        deck = B.deck(words, [n for n in B.PAGES if not B.missing(B.PAGES[n], words)], 1)
        assert len(deck["slides"]) >= 4
        for page, s in zip(deck["slides"], report(deck)):
            assert not {x["rule"] for x in T.judge(s, page)["faults"]} & {"quiet", "echo"}, page["title"]


@pytest.mark.render
def test_the_pages_people_liked_pass():
    spec = json.loads((ROOT / "examples" / "hw-iron-triangle.json").read_text("utf-8"))
    marks = [T.judge(s) for s in report(spec) if s["layout"] not in T.FREE]
    assert len(marks) >= 11 and all(m["score"] >= 85 for m in marks)


@pytest.mark.render
@pytest.mark.parametrize("c", [ZH, EN, BARE], ids=["zh", "en", "claim only"])
def test_pages_with_depth_hold(c):
    names = [n for n in LAYERED if not B.missing(B.PAGES[n], c)]
    assert len(names) == (8 if c.get("points") else 3)
    for seed in (1, 2):
        for n, s in zip(names, report(B.deck(c, names, seed))):
            assert [x for x in s["issues"] if x["severity"] == "fail"] == [], n
            assert T.facts(s)["body"] >= 24, n


def test_a_figure_is_never_cut_by_a_line_break():
    for w in (300, 500, 890, 1240):
        for h in (200, 420):
            assert not any(x.endswith("12,") or x.startswith("400") for x in L.block(ZH["claim"], w, h, 108)[0].split("\n"))
    import random
    for seed in range(6):
        said = [b["text"] for b in B.PAGES["poster"]["draw"](ZH, random.Random(seed))["boxes"] if b.get("text")]
        assert any("12,400" in t for t in said)


def test_the_colour_changes_and_the_page_does_not():
    import random
    red, blue = (B.PAGES["ledge"]["draw"]({**ZH, "accent": a}, random.Random(1)) for a in ("red", "blue"))
    assert [(b["x"], b["y"]) for b in red["boxes"]] == [(b["x"], b["y"]) for b in blue["boxes"]]
    assert L.RED in json.dumps(red) and L.RED not in json.dumps(blue)


def test_only_a_shape_without_words_may_run_off_the_sheet():
    spec = lambda b: {"meta": {"title": "t"}, "slides": [{"layout": "canvas", "title": "t", "boxes": [b]}]}
    assert schema.validate(spec({"x": -.3, "y": .5, "w": .8, "h": .8, "shape": "ellipse", "fill": "#C7000B"})) == []
    assert schema.validate(spec({"x": -.3, "y": .5, "w": .8, "h": .8, "text": "words", "size": 40}))


def test_a_difference_is_not_shown_as_a_percentage():
    """"+47,000.0%" stood on the front page: the real change was 13%, and 47,000 passed the figure check as a difference."""
    form = {"type": "table", "columns": [{"key": k, "label": k} for k in "ab"] + [{"key": "c", "label": "c", "format": "delta"}], "rows": [{"a": "x", "b": 1, "c": 1}] * 2}
    bad = []
    t = A._table({**form, "columns": [*form["columns"], {"key": "d", "label": "d", "format": "delta"}]},
                 {"columns": [{"label": x} for x in ("Item", "2026", "2025")] + [{"label": "Change", "unit": "%", "format": "delta"}], "rows": [["Sales", 412000, 365000, 47000]]}, "t", bad)
    assert bad and "difference" in bad[0] and t["columns"][3]["format"] == "num" and "unit" not in t["columns"][3]
    bad = []
    A._table({**form, "columns": [*form["columns"], {"key": "d", "label": "d", "format": "delta"}]},
             {"columns": [{"label": x} for x in ("Item", "2026", "2025")] + [{"label": "Change", "unit": "%"}], "rows": [["Sales", 412000, 365000, 12.9]]}, "t", bad)
    assert bad == []


@pytest.mark.render
def test_more_is_drawn_than_shown():
    pages = [{"id": n, "spec": B.deck(ZH, [n], 1)} for n in ("ledge", "deck3", "poster")] + [{"id": f"slop{i}", "spec": {**SLOP, "slides": [s]}} for i, s in enumerate(SLOP["slides"][1:2])]
    got = T.choose(pages, 3)
    assert {p["id"] for p in got} == {"ledge", "deck3", "poster"}
