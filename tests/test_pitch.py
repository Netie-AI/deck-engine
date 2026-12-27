"""Pitch templates: named classic-pitch variants, checks a machine can run, fictional examples."""
import copy
import json
from pathlib import Path

import pytest

from conftest import ROOT, load
from deck_engine import compose, pitch, schema, story
from deck_engine.studio import formats

EXAMPLES = ("pitch-yc-ten.json", "pitch-traction-first.json", "pitch-problem-circle.json", "pitch-demo-day.json")
TEMPLATE_IDS = ("yc-ten", "traction-first", "problem-circle", "demo-day")
FICTIONAL = ("fictional", "example data, not real", "example deck")
BANNED = ("Airbnb", "Uber", "Facebook", "WeWork", "Mattermark", "Huawei", "JPMorgan", "Superside")


def _rules(res, name):
    return [x for x in res["deck"] if x["rule"] == name] + [
        x for xs in res["slides"].values() for x in xs if x["rule"] == name]


def test_templates_are_distinct_classic_pitch_variants():
    listed = pitch.list_templates()
    assert [t["id"] for t in listed] == list(TEMPLATE_IDS)
    signatures = [(tuple(t["beats"]), t["id"]) for t in listed]
    assert len({s[0] for s in signatures}) == 4
    assert len({tuple(t["layouts"].items()) for t in listed}) == 4
    assert pitch.get("demo-day")["open"] == "purpose"
    assert pitch.get("traction-first")["open"] == "traction"
    assert pitch.get("problem-circle")["circle"] is True
    for t in listed:
        assert t["beats"][0] == "purpose" and t["beats"][-1] == "ask"
        assert "traction" in t["beats"]
    cat = {s["name"]: s for s in story.list_stories()}
    assert "templates" in cat["classic-pitch"]
    assert {t["id"] for t in cat["classic-pitch"]["templates"]} == set(TEMPLATE_IDS)


def test_story_aliases_resolve_without_a_new_mode():
    assert story.resolve_story("pitch-yc-ten") == "classic-pitch"
    assert story.resolve_story("yc") == "classic-pitch"
    assert pitch.resolve("classic-pitch") is None
    assert pitch.resolve("yc") is None
    assert pitch.resolve("pitch-traction-first") == "traction-first"
    assert pitch.of_spec({"story": "pitch-demo-day"}) == "demo-day"
    assert pitch.of_spec({"story": "classic-pitch", "pitch": "yc-ten"}) == "yc-ten"
    spec = {"story": "pitch-yc-ten", "slides": [{"layout": "cover", "title": "A"}]}
    assert schema.validate(spec) == []


def test_each_example_validates_is_fictional_and_passes_story_checks():
    for name, tid in zip(EXAMPLES, TEMPLATE_IDS):
        spec = load(name)
        assert schema.validate(spec) == [], name
        raw = json.dumps(spec)
        assert any(w in raw.lower() for w in FICTIONAL), name
        for brand in BANNED:
            assert brand.lower() not in raw.lower(), (name, brand)
        res = story.check(spec)
        assert res["structure"]["mode"] == "classic-pitch"
        assert res["structure"]["pitch"] == tid
        assert [b["beat"] for b in res["structure"]["beats"]][-1] == "ask"
        assert not _rules(res, "pitch_traction"), name
        assert not _rules(res, "pitch_ask_last"), name
        assert not _rules(res, "pitch_beats"), name
        assert not _rules(res, "pitch_open"), name
        assert not _rules(res, "pitch_circle"), name
        assert not _rules(res, "ending"), name


def test_pitch_length_and_ask_last_and_appendix():
    spec = copy.deepcopy(load("pitch-demo-day.json"))
    extra = [{"layout": "auto", "beat": "solution", "title": "More product colour",
              "blocks": [{"type": "cards", "items": [{"icon": "box", "title": "Extra", "text": "A filler card with an icon."}]}]}
             for _ in range(8)]
    spec["slides"] = spec["slides"][:-1] + extra + spec["slides"][-1:]
    res = story.check(spec)
    assert _rules(res, "pitch_length")
    spec = copy.deepcopy(load("pitch-yc-ten.json"))
    spec["slides"] = spec["slides"][:-1]
    res = story.check(spec)
    assert _rules(res, "pitch_ask_last")
    spec = copy.deepcopy(load("pitch-demo-day.json"))
    spec["slides"].insert(2, {"layout": "auto", "beat": "appendix", "kicker": "Appendix",
                              "title": "Backup model", "blocks": [{"type": "text", "text": "Spare detail."}]})
    res = story.check(spec)
    assert _rules(res, "pitch_appendix")


def test_one_idea_plain_open_circle_and_missing_beats():
    spec = copy.deepcopy(load("pitch-demo-day.json"))
    spec["slides"][1]["title"] = "This title goes on and on about several ideas at once and then some more"
    res = story.check(spec)
    assert _rules(res, "pitch_one_idea")
    spec = copy.deepcopy(load("pitch-demo-day.json"))
    spec["slides"][1] = {"beat": "problem", "layout": "auto", "title": "A long complaint",
                         "blocks": [{"type": "text", "text": "Only words, no picture."}]}
    res = story.check(spec)
    assert _rules(res, "pitch_plain")
    spec = copy.deepcopy(load("pitch-traction-first.json"))
    spec["slides"][0]["facts"] = [{"icon": "bolt", "label": "What", "text": "A clamp-on meter"}]
    spec["slides"][1]["title"] = "Meters are catching on"
    spec["slides"][1]["big"] = {"value": "", "label": "no figure"}
    spec["slides"][1]["facts"] = [{"icon": "chip", "label": "Meters", "text": "Across plants"}]
    res = story.check(spec)
    assert _rules(res, "pitch_open")
    spec = copy.deepcopy(load("pitch-problem-circle.json"))
    spec["slides"][-1]["title"] = "We are raising ==1.5m== to hire coaches"
    spec["slides"][-1]["subtitle"] = "Seed. Fictional example, not a real raise."
    spec["slides"][-1]["items"] = [{"title": "Hire coaches", "text": "Four people."}]
    res = story.check(spec)
    assert _rules(res, "pitch_circle")
    spec = copy.deepcopy(load("pitch-yc-ten.json"))
    spec["slides"] = [s for s in spec["slides"] if s.get("beat") != "market"]
    res = story.check(spec)
    assert _rules(res, "pitch_beats") and "market" in _rules(res, "pitch_beats")[0]["msg"]


def test_compose_classic_pitch_skips_agenda_and_applies_layouts():
    sections = [
        {"title": "Headline", "body": "Revenue held.", "rows": [{"revenue": 12}]},
        {"title": "North leads", "body": "North sells.",
         "charts": [{"label": "Sales", "type": "bar", "x": "r", "series": ["s"],
                     "rows": [{"r": "N", "s": 1}, {"r": "S", "s": 2}]}]},
        {"title": "Orders doubled", "body": "Up every month.",
         "charts": [{"label": "Orders", "type": "line", "x": "m", "series": ["o"],
                     "rows": [{"m": "A", "o": 2}, {"m": "B", "o": 4}]}]},
        {"title": "Web mix", "body": "Web leads.",
         "charts": [{"label": "Mix", "type": "pie", "x": "c", "series": ["p"],
                     "rows": [{"c": "W", "p": 55}, {"c": "S", "p": 45}]}]},
        {"title": "All stores", "body": "Thirty stores.", "rows": [{"store": "A", "sales": 4}]},
        {"title": "The problem today", "body": "Planners still count by hand."},
    ]
    ev = {"kind": "deck", "title": "Quarterly review (fictional data)", "source": "Fictional example data",
          "sections": sections, "asks": ["Pilot the north"]}
    sp, notes = compose.compose({**ev, "story": "pitch-yc-ten"})
    assert schema.validate(sp) == []
    assert sp["story"] == "pitch-yc-ten" and sp.get("pitch") == "yc-ten"
    assert sp["style"]["pack"] == "cinematic-blue" and sp["style"]["density"] == "airy"
    assert not any(s.get("layout") == "agenda" for s in sp["slides"])
    assert sp["slides"][0].get("beat") == "purpose"
    assert sp["slides"][-1].get("beat") == "ask"
    assert any("classic-pitch" in n for n in notes)
    pyramid, _ = compose.compose(ev)
    assert any(s.get("layout") == "agenda" for s in pyramid["slides"])


def test_prepare_gives_each_beat_a_distinct_filled_layout():
    spec = load("pitch-yc-ten.json")
    out = pitch.prepare(spec)
    slides = out["slides"]
    shapes = [pitch.shape_of(s) for s in slides]
    for a, b in zip(shapes, shapes[1:]):
        assert a != b, shapes
    product = next(s for s in slides if s.get("beat") == "model")
    assert any(isinstance(b, dict) and b.get("diagram") == "process" for b in product["blocks"])
    assert any(isinstance(b, dict) and b.get("type") == "image" for b in product["blocks"])
    why = next(s for s in slides if s.get("beat") == "competition")
    tab = next(b for b in why["blocks"] if isinstance(b, dict) and b.get("type") == "table")
    assert tab.get("fill") is True and tab.get("highlight_cols") == [-1]
    team = next(s for s in slides if s.get("beat") == "team")
    cards = next(b for b in team["blocks"] if b.get("type") == "cards")
    assert cards.get("cols") == 1
    problem = next(s for s in slides if s.get("beat") == "problem")
    assert problem.get("layout") == "spotlight" and problem.get("image", {}).get("art")
    demo = pitch.prepare(load("pitch-demo-day.json"))["slides"]
    sol = next(s for s in demo if s.get("beat") == "solution")
    assert any(isinstance(b, dict) and b.get("diagram") == "versus" for b in sol["blocks"])
    shapes = [pitch.shape_of(s) for s in demo]
    for a, b in zip(shapes, shapes[1:]):
        assert a != b, shapes


def test_repeat_and_empty_cards_are_machine_checks():
    spec = copy.deepcopy(load("pitch-demo-day.json"))
    spec["slides"][1]["blocks"][0]["items"] = [
        {"icon": "clock", "title": "A", "text": "Short."},
        {"icon": "map", "title": "B", "text": "Also short."},
        {"icon": "alert", "title": "C", "text": "Tiny."},
    ]
    res = story.check(spec)
    assert _rules(res, "pitch_empty")
    spec = copy.deepcopy(load("pitch-demo-day.json"))
    team = copy.deepcopy(spec["slides"][-2])
    spec["slides"].insert(-1, team)
    res = story.check(spec)
    assert _rules(res, "pitch_repeat")


def test_ask_highlight_is_visible_on_the_hero_close():
    from deck_engine import html as H
    doc, _ = H.build(load("pitch-yc-ten.json"))
    assert ".cl em.hl" in doc and "hero-accent" in doc
    assert "1.8m" in doc


def test_pitch_format_guide_names_the_templates():
    g = formats.guide_text("pitch")
    for tid in ("pitch-yc-ten", "pitch-traction-first", "pitch-problem-circle", "pitch-demo-day"):
        assert tid in g


def test_each_pitch_example_renders_with_no_fails(tmp_path):
    from deck_engine import engine
    for name in EXAMPLES:
        spec = load(name)
        res = engine.render(spec, formats=("png", "html"), base_dir=str(ROOT / "examples"),
                            out_dir=str(tmp_path / Path(name).stem))
        fails = [(s["i"] + 1, x["msg"]) for s in res["report"]["slides"]
                 for x in s["issues"] if x["severity"] == "fail"]
        assert fails == [], (name, fails)
        assert res["report"]["ok"] is True
        assert "contact.png" in res["files"]
        assert len(res["files"]["contact.png"]) > 1000
