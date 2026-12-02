"""House library (deck_engine/house.json): one working hw-report slide per page pattern, fictional data."""
import json
import re

import pytest

from deck_engine import schema, skills, story

HOUSE = json.loads(skills.HOUSE.read_text(encoding="utf-8"))
SLIDES = HOUSE["slides"]
PAGES = [s for s in SLIDES if s.get("exemplar")]
NOT_ASCII = re.compile(r"[^\x00-\x7f]")  # catches em dash, curly quotes and arrow glyphs too


def test_house_loads_through_skills():
    h = skills.house()
    assert h is not None
    assert h["style"]["pack"] == "hw-report"
    assert 18 <= len(h["pages"]) <= 24
    assert 8 <= len(h["measured"]) <= 12 and 8 <= len(h["principles"]) <= 12 and 12 <= len(h["rules"]) <= 18
    assert all("slide" in p and "exemplar" not in p["slide"] for p in h["pages"])


def test_example_data_says_so():
    assert "example data" in HOUSE["meta"]["title"].lower()
    for s in SLIDES:
        if s.get("blocks"):
            assert "示例数据" in s.get("source", ""), s["title"]


@pytest.mark.parametrize("i", range(len(PAGES)), ids=[p["exemplar"]["id"] for p in PAGES])
def test_every_pattern_slide_validates_alone(i):
    slide = {k: v for k, v in PAGES[i].items() if k != "exemplar"}
    spec = {"kind": "deck", "meta": HOUSE["meta"], "style": {"pack": "hw-report"}, "slides": [slide]}
    assert schema.validate(spec) == []


def test_exemplar_ids_are_unique_kebab_case():
    ids = [p["exemplar"]["id"] for p in PAGES]
    assert len(ids) == len(set(ids))
    assert all(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)+", x) for x in ids)


def test_every_exemplar_has_pattern_use_when_moves_and_reference():
    for p in PAGES:
        e = p["exemplar"]
        assert e["pattern"] and e["use_when"], e["id"]
        assert 3 <= len(e["moves"]) <= 5, e["id"]
        assert set(e["reference"]) == {"zones", "numbers", "chars"}, e["id"]


def test_reference_matches_what_the_content_slide_carries():
    for p in PAGES:
        if p.get("blocks"):
            d = story.density(p)
            assert {k: d[k] for k in ("zones", "numbers", "chars")} == p["exemplar"]["reference"], p["exemplar"]["id"]


def test_content_pages_meet_the_dense_floor():
    floor = story.PACKED["dense"]
    for p in PAGES:
        if p.get("blocks"):
            d = story.density(p)
            assert d["zones"] >= floor["zones"] and d["units"] >= floor["units"], p["exemplar"]["id"]


def test_english_fields_are_laptop_ascii():
    texts = [HOUSE["about"], HOUSE["meta"]["title"], *HOUSE["measured"], *HOUSE["measured"].values(),
             *HOUSE["principles"], *HOUSE["rules"]]
    for p in PAGES:
        e = p["exemplar"]
        texts += [e["id"], e["pattern"], e["use_when"], *e["moves"]]
    bad = [t for t in texts if NOT_ASCII.search(t)]
    assert bad == []


def test_titles_pass_the_evidence_check():
    report = story.check(HOUSE)
    assert [f for fs in report["slides"].values() for f in fs if f["rule"] == "evidence"] == []
    assert report["deck"] == []


def test_prompt_carries_the_house_library():
    assert "House library" in skills.prompt("deck")
