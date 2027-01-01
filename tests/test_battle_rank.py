"""Seed variety, look distance and the deck ranking, with a fake model (no network). All data is fictional."""
import json
import subprocess

import pytest

from deck_engine import engine
from deck_engine.studio import battle_deck, battle_rank, look
from tests.test_battle_deck import fake  # noqa: F401  (fixture)

STORY = {"kind": "deck", "meta": {"title": "Look test", "lang": "en"}, "style": {"pack": "consult", "seed": 1},
         "slides": [{"layout": "cover", "title": "Look test (fictional)"},
                    {"layout": "auto", "title": "East leads revenue at 15.1m", "source": "Fictional example data, not real",
                     "blocks": [{"type": "chart", "chart": "column", "categories": ["N", "S", "E", "W"],
                                 "series": [{"name": "Revenue", "values": [12.4, 9.8, 15.1, 7.2]}]},
                                {"type": "bullets", "items": ["East leads", "West shrinks", "South grows"]}]},
                    {"layout": "closing", "title": "Decision: fund the pilot"}]}


def deck(style):
    s = json.loads(json.dumps(STORY))
    s["style"] = {**s["style"], **style}
    return s


@pytest.fixture(scope="module")
def renders(tmp_path_factory):
    root = tmp_path_factory.mktemp("looks")
    out = {}
    for name, style in {"a": {}, "a2": {}, "seed": {"seed": 9}, "pack": {"pack": "cinematic-blue", "seed": 4},
                        "look": {"pack": "consult", "title_style": "kicker", "card": "filled", "palette": "vivid"}}.items():
        engine.render(deck(style), formats=("png", "pptx"), out_dir=root / name)
        out[name] = root / name
    return out


def test_two_renders_of_one_deck_have_no_distance_and_other_looks_have_some(renders):
    sig = {k: look.deck_signature(v) for k, v in renders.items()}
    assert len(sig["a"]) == 3
    assert look.distance(sig["a"], sig["a2"]) == 0.0
    d_pack = look.distance(sig["a"], sig["pack"])
    assert d_pack >= look.CLEAR and look.verdict(d_pack) == "clearly different"
    assert look.distance(sig["a"], sig["look"]) > 0.0
    assert look.distance(sig["a"], sig["seed"]) < d_pack          # a seed on one pack is nearer than another pack
    m = look.matrix(sig)
    assert m["closest"]["pair"] == "a|a2" and m["closest"]["d"] == 0.0
    assert "| a |" in look.table(m)


def test_distance_matches_decks_of_different_length(renders):
    a = look.deck_signature(renders["a"])
    assert look.distance(a, a[:2]) is not None and look.distance(a, []) is None
    assert look.distance(a[:1], a[:1]) == 0.0


def test_look_distance_can_fail(renders, monkeypatch):
    """Break the signature so every slide reads alike: the pack difference must disappear (the test goes red)."""
    sig = {k: look.deck_signature(v) for k, v in renders.items()}
    monkeypatch.setattr(look, "W_STRUCT", 0.0)
    monkeypatch.setattr(look, "W_BG", 0.0)
    monkeypatch.setattr(look, "W_LAYOUT", 0.0)
    monkeypatch.setattr(look, "W_COLOUR", 0.0)
    monkeypatch.setattr(look, "W_HASH", 0.0)
    monkeypatch.setattr(look, "W_SOFT", 0.0)
    assert look.distance(sig["a"], sig["pack"]) == 0.0


def test_cases_deal_a_different_pack_to_each_neighbour_and_turn_the_look():
    cs = battle_deck.cases(8, 7)
    assert len({c["pack"] for c in cs}) == 8                       # eight cases, eight packs
    assert all(a["pack"] != b["pack"] for a, b in zip(cs, cs[1:]))
    again = battle_deck.cases(8, 7)
    assert [(c["pack"], c["seed"], c["look"]) for c in cs] == [(c["pack"], c["seed"], c["look"]) for c in again]   # the seed decides
    for pack in battle_deck.PACKS:
        a, b = battle_deck.look_for(pack, 0), battle_deck.look_for(pack, 1)
        assert a != b                                              # the next look differs in something
    assert len({c["id"] for c in battle_deck.cases(24, 7)}) == 24


def test_variants_give_one_brief_k_different_packs_and_looks():
    base = battle_deck.cases(1, 7, only=["q3-review"])[0]
    vs = battle_deck.variant_cases(base, 4, 7)
    assert len({v["pack"] for v in vs}) == 4 and len({v["seed"] for v in vs}) == 4
    assert all(v["brief"] == base["brief"] for v in vs)
    assert [v["variant"] for v in vs] == [1, 2, 3, 4]


def test_the_battle_look_reaches_the_spec(fake):
    from deck_engine.studio import build
    spec = build.prepare(deck({}), {"look": {"title_style": "band", "card": "outline", "cover": "type", "palette": "vivid"},
                                    "pack": "research"}, [])
    assert spec["style"]["pack"] == "research" and spec["style"]["title_style"] == "band" and spec["style"]["palette"] == "vivid"
    assert spec["slides"][0]["variant"] == {"cover": "type"} and "variant" not in spec["slides"][1]


def test_variants_command_reports_pairwise_look_distance(fake, tmp_path):
    res = battle_deck.variants("q3-review", 3, 7, tmp_path, packs=["consult", "cinematic-blue", "editorial"], log=lambda *a: None)
    assert len(res["variants"]) == 3 and len({r["pack"] for r in res["variants"]}) == 3
    assert all(not r.get("error") for r in res["variants"])
    assert len(res["look"]["d"]) == 3 and all(v > 0 for v in res["look"]["d"].values())
    md = (tmp_path / "variants.md").read_text()
    assert "Pairwise look distance" in md and "Mean look distance" in md
    assert (tmp_path / "variants.json").exists() and len(list(tmp_path.glob("v*-*/deck.pptx"))) == 3
    assert battle_deck.main(["--variants", "2", "--only", "q3-review", "-o", str(tmp_path / "cli"), "--packs", "consult,research"]) == 0


def test_combined_score_rewards_dense_distinct_decks_and_charges_fails():
    good = {"governance": 96, "dense": 0.9, "look_mean": 0.3, "pages": 12, "fails": 0, "warns": 0}
    flat = {"governance": 96, "dense": 0.2, "look_mean": 0.02, "pages": 4, "fails": 0, "warns": 0}
    failing = {**good, "fails": 2, "warns": 4}
    sg, sf, sx = (battle_rank.combine(x)[0] for x in (good, flat, failing))
    assert sg > sf and sg - sx == pytest.approx(16 + 2.0, abs=0.1)
    assert battle_rank.combine({"governance": None, "dense": None, "look_mean": None, "pages": None})[0] == 0.0
    only_pages = battle_rank.combine({"pages": 6})
    assert only_pages[0] == 40.0     # 50 from the pages alone (missing parts are left out, not zeroed) less 10 for no governance report


def test_rank_orders_battle_folders_and_a_bare_pptx(fake, tmp_path):
    battle_deck.variants("q3-review", 3, 7, tmp_path / "v", packs=["consult", "cinematic-blue", "editorial"], log=lambda *a: None)
    bare = tmp_path / "old"
    bare.mkdir()
    import shutil
    shutil.copy(next((tmp_path / "v").glob("v1-*")) / "deck.pptx", bare / "legacy.pptx")
    res = battle_rank.rank([tmp_path / "v", bare])
    names = [d["name"] for d in res["decks"]]
    assert len(names) == 4 and "legacy" in names
    scores = [d["score"] for d in res["decks"]]
    assert scores == sorted(scores, reverse=True) and [d["rank"] for d in res["decks"]] == [1, 2, 3, 4]
    folder = next(d for d in res["decks"] if d["name"].startswith("v1"))
    assert folder["governance"] is not None and folder["dense"] is not None and folder["look_mean"] is not None
    assert all(d["reason"] for d in res["decks"])
    legacy = next(d for d in res["decks"] if d["name"] == "legacy")
    assert legacy["governance"] is None                              # a bare deck has no governance report
    out = tmp_path / "rank.md"
    assert battle_rank.main([str(tmp_path / "v"), "-o", str(out)]) == 0
    assert "| 1 |" in out.read_text() and json.loads(out.with_suffix(".json").read_text())["decks"]
