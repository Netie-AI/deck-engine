"""Many pages from one message: different by measure, chosen by seed, never drawn without the facts they need."""
import json
import os
from pathlib import Path

import pytest

from deck_engine import layouts, schema
from deck_engine.studio import bloom as BL
from deck_engine.style import resolve

ROOT = Path(__file__).resolve().parents[1]
C = json.loads((ROOT / "examples" / "bloom-iron-triangle.json").read_text("utf-8"))


def test_every_page_has_a_full_label_and_a_question_for_each_need():
    for p in BL.PAGES.values():
        lab = BL.label(p)
        assert lab["zh"] and lab["says"] and lab["mood"] and lab["chart"] in ("native", "drawn")
        assert set(lab["occasions"]) <= set(BL.OCCASIONS) and all(n in BL.ASK for n in lab["needs"])


@pytest.mark.parametrize("name", list(BL.PAGES))
def test_every_page_is_a_valid_spec(name):
    assert schema.validate(BL.deck(C, [name])) == []


def test_claim_is_taken_from_the_request_when_the_model_omits_it():
    from deck_engine.studio import redraw
    notes = "一句话多种页面：做一个介绍虚构的青禾社区图书馆\n笔记：一句话多种页面探索，无数据"
    c, _ = redraw.content(notes, lambda p: json.dumps({"source": "笔记：一句话多种页面探索，无数据"}, ensure_ascii=False))
    assert "图书馆" in c["claim"]
    got = BL.pick(c, 4, 2)
    assert len(got["pages"]) == 4
    assert schema.validate(BL.deck(c, got["pages"])) == []


def test_same_seed_same_pages_and_other_seeds_differ():
    runs = [tuple(BL.pick(C, 4, s)["pages"]) for s in range(60)]
    assert runs[3] == tuple(BL.pick(C, 4, 3)["pages"])
    assert len(set(runs)) >= 40
    fit = {p["id"] for p in BL.PAGES.values() if not BL.missing(p, C)}
    assert {p for r in runs for p in r} == fit      # nothing that can play sits unused
    words = {k: v for k, v in C.items() if k not in ("series", "pairs")}
    wr = [tuple(BL.pick(words, 4, s)["pages"]) for s in range(40)]
    wfit = {p["id"] for p in BL.PAGES.values() if not BL.missing(p, words)}
    assert wfit and {p for r in wr for p in r} == wfit


def test_moods_are_dealt_round_and_recent_pages_wait():
    for s in range(20):
        got = BL.pick(C, 4, s)["pages"]
        assert len({BL.PAGES[p]["mood"] for p in got}) == 4
    first = BL.pick(C, 4, 5)["pages"]
    assert not set(first) & set(BL.pick(C, 4, 5, recent=first)["pages"])


def test_a_review_gets_no_boarding_pass():
    for s in range(20):
        assert not {"pass", "ink", "night", "swiss"} & set(BL.pick(C, 9, s, "review")["pages"])


def test_a_missing_fact_is_asked_for_and_never_drawn():
    thin = {k: v for k, v in C.items() if k not in ("pairs", "drivers")}
    got = BL.pick(thin, 20, 1)
    assert not {"duel", "half", "sky"} & set(got["pages"])
    assert {a["need"] for a in got["asks"]} == {"pairs", "drivers", "points"} and all(a["ask"].endswith(("？", "数", "径", "上")) for a in got["asks"])
    with pytest.raises(ValueError):
        BL.deck(thin, ["duel"])


def test_taste_tilts_the_draw_and_never_shuts_a_page_out():
    taste = {}
    for _ in range(12):
        BL.learn(taste, "duel", 0.0)
        BL.learn(taste, "half", 1.0)
    runs = [BL.pick(C, 4, s, taste=taste)["pages"] for s in range(200)]
    plain = [BL.pick(C, 4, s)["pages"] for s in range(200)]
    n = lambda rs, p: sum(p in r for r in rs)                                    # noqa: E731
    assert n(runs, "duel") > n(plain, "duel") and 0 < n(runs, "steps")
    assert n(runs, "half") < n(plain, "half") * 0.6
    late = [BL.pick(C, len(BL.PAGES), s, taste=taste)["pages"] for s in range(5)]
    assert all("half" in r for r in late)                                        # less often, never gone


def test_taste_cannot_bring_in_a_page_the_data_does_not_carry():
    taste = {}
    for _ in range(40):
        BL.learn(taste, "duel", 0.0)
    thin = {k: v for k, v in C.items() if k != "pairs"}
    assert all("duel" not in BL.pick(thin, 12, s, taste=taste)["pages"] for s in range(30))


def test_old_taste_fades_and_only_design_changes_count():
    taste = {}
    for _ in range(200):
        BL.learn(taste, "duel", 0.0)
    for _ in range(60):
        BL.learn(taste, "duel", 1.0)
    kept, changed = taste["any"]["duel"]
    assert changed > kept and kept + changed <= BL.MEMORY + 0.1
    made = BL.deck(C, ["duel"])["slides"][0]
    words = json.loads(json.dumps(made))
    for b in words["boxes"]:
        if "text" in b:
            b["text"] = "x"
    assert BL.change_rate(made, words) == 0 and BL.change_rate(made, None) == 1
    words["boxes"][3]["color"] = "#123456"
    assert 0 < BL.change_rate(made, words) < 0.2


def test_the_share_pages_refuse_a_measure_that_is_not_a_share():
    days = dict(C, unit="天")
    assert not {"hundred", "night"} & set(BL.pick(days, 20, 1)["pages"])


def test_the_hundred_dots_count_what_they_say():
    fills = [b.get("fill") for b in BL.deck(C, ["hundred"])["slides"][0]["boxes"] if b.get("shape") == "ellipse" and "text" not in b and b["x"] < 0.42]
    assert len(fills) == 100 and fills.count("#DFE1E5") == 48 and fills.count(BL.RED) == 30


def test_the_windows_count_what_they_say():
    texts = [b["text"] for b in BL.deck(C, ["night"])["slides"][0]["boxes"] if "■" in str(b.get("text"))]
    assert [t.count("■") for t in texts] == [v for _, v in C["series"]]


def test_a_hairline_on_a_canvas_stays_a_hairline():
    s = {"layout": "canvas", "boxes": [BL.rect(100, 100, 400, 2, "#000000")]}
    assert "height:2px" in layouts.F_canvas(s, resolve({"pack": "huawei-red"}), {})


Q = ["7", "8", "9", "10", "11", "12"]
AWKWARD = {      # each broke at least one page before figures were sized to their box
    "falling": dict(metric="单工单成本", unit="元", series=[[k, v] for k, v in zip(Q, (117.7, 116.5, 113.8, 111.1, 110.2, 108.2))]),
    "large": dict(metric="月工单量", unit="单", series=[[k, v] for k, v in zip(Q, (8960, 9120, 9480, 10350, 11200, 12640))],
                  pairs=[{"name": "月工单量", "a": 8960, "b": 12640, "unit": "单"}, {"name": "每人处理", "a": 128, "b": 171, "unit": "单"}]),
    "back where it was": dict(series=[[k, v] for k, v in zip(Q, (92, 93, 93, 94, 70, 92))]),
    "ten periods": dict(series=[[f"2025年{i}月", v] for i, v in enumerate((12, 18, 22, 25, 31, 38, 44, 47, 55, 61), 1)]),
}


@pytest.mark.parametrize("case", list(AWKWARD))
def test_awkward_figures_still_give_clean_pages(case, tmp_path):
    from deck_engine import engine
    if not os.environ.get("CI") and not Path("/opt/pw-browsers").exists() and not Path("/usr/bin/google-chrome").exists():
        pytest.skip("no Chrome here")
    c = {**C, **AWKWARD[case]}
    names = BL.pick(c, 12, 1)["pages"]
    rep = engine.render(BL.deck(c, names), formats=("png",), out_dir=tmp_path)["report"]
    assert [(names[s["i"]], x["msg"]) for s in rep["slides"] for x in s["issues"] if x["severity"] == "fail"] == []


def test_a_series_that_ends_where_it_began_has_no_change_to_show():
    got = BL.pick({**C, **AWKWARD["back where it was"]}, 12, 1)
    assert not {"swiss", "pass", "draft"} & set(got["pages"]) and any(a["need"] == "moved" for a in got["asks"])


def test_rendered_pages_are_clean_and_look_different(tmp_path):
    from deck_engine import engine
    from deck_engine.studio import look
    if not os.environ.get("CI") and not any(Path(p).exists() for p in ("/usr/bin/google-chrome", "/opt/pw-browsers", r"C:\Program Files\Google\Chrome\Application\chrome.exe")):
        pytest.skip("no Chrome here")
    names = list(BL.PAGES)
    res = engine.render(BL.deck(C, names), formats=("png",), out_dir=tmp_path)
    assert res["report"]["fails"] == 0
    assert not [x for s in res["report"]["slides"] for x in s["issues"] if x["severity"] in ("fail", "warn")]
    sig = [look.slide_signature(p) for p in sorted((tmp_path / "slides").glob("*.png"))]
    d = {(names[i], names[j]): look.slide_distance(sig[i], sig[j]) for i in range(len(sig)) for j in range(i + 1, len(sig))}
    # look.py reads the photo page (sky) as close to steps and ledge, a staircase and a row of cards: `look-blind` in BUGS.md
    assert sum(d.values()) / len(d) >= 0.3 and not [k for k, v in d.items() if v < 0.1 and "sky" not in k], sorted(d.items(), key=lambda x: x[1])[:3]
