"""Pitch templates: named classic-pitch variants, checks a machine can run, fictional examples."""
import copy
import json
from pathlib import Path

import pytest

from conftest import ROOT, load
from deck_engine import compose, pitch, schema, story
from deck_engine.studio import build, formats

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


def test_prepare_keeps_author_layouts_and_examples_stay_varied():
    for name in EXAMPLES:
        spec = load(name)
        out = pitch.prepare(spec)
        assert schema.validate({k: v for k, v in out.items() if not str(k).startswith("_")}) == [], name
        for a, b in zip(spec["slides"], out["slides"]):
            assert a.get("layout") == b.get("layout"), (name, a.get("beat"), a.get("layout"), b.get("layout"))
        shapes = [pitch.shape_of(s) for s in out["slides"]]
        for x, y in zip(shapes, shapes[1:]):
            assert x != y, (name, shapes)


def test_ask_highlight_is_visible_on_the_hero_close():
    from deck_engine import html as H
    doc, _ = H.build(load("pitch-yc-ten.json"))
    assert ".slide.pitch-tpl .cl em.hl" in doc and "hero-accent" in doc
    assert "1.8m" in doc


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


def _cards(*items):
    return {"type": "cards", "items": list(items)}


def test_to_versus_keeps_cards_when_it_cannot_carry_copy():
    two = _cards(
        {"title": "Old way", "text": "A clerk counts by hand.", "value": "4h", "label": "dwell",
         "points": ["Stale by open"]},
        {"title": "New way", "text": "A camera flags the bay.", "value": "14m", "label": "exceptions",
         "points": ["Photo on the flag"]},
    )
    assert pitch._to_versus(two) is None
    four = _cards(
        {"title": "One", "text": "First card body.", "points": ["Alpha point"]},
        {"title": "Two", "text": "Middle card must survive.", "points": ["Beta point"]},
        {"title": "Three", "text": "Another middle.", "points": ["Gamma point"]},
        {"title": "Four", "text": "Last card body.", "points": ["Delta point"]},
    )
    assert pitch._to_versus(four) is None
    spec = {
        "kind": "deck", "story": "pitch-demo-day",
        "meta": {"title": "Versus loss", "lang": "en", "source": "Fictional example."},
        "style": {"pack": "consult", "density": "airy"},
        "slides": [
            {"beat": "purpose", "layout": "hero_image", "title": "Cover", "image": {"art": "mesh", "kind": "art"},
             "facts": [{"icon": "box", "label": "Who", "text": "A shop"}]},
            {"beat": "problem", "layout": "auto", "title": "A problem with a figure 3",
             "blocks": [_cards({"icon": "alert", "title": "Pain", "text": "The bay is empty at open, so the first shopper leaves."})]},
            {"beat": "solution", "layout": "auto", "title": "Two sided fix",
             "blocks": [two]},
            {"beat": "traction", "layout": "kpi_icons", "title": "Live in 12 shops",
             "blocks": [{"type": "kpis", "items": [{"label": "Shops", "value": "12"}]}]},
            {"beat": "team", "layout": "stack", "title": "A small team",
             "blocks": [_cards({"icon": "user-check", "title": "Ada", "text": "CEO who still walks a shop.",
                                "points": ["Owns the visits"]})]},
            {"beat": "ask", "layout": "closing", "title": "We are raising ==900k== to hire coaches",
             "items": [{"title": "Hire", "text": "Two coaches."}]},
        ],
    }
    assert schema.validate(spec) == []
    out = pitch.prepare(spec)
    assert schema.validate({k: v for k, v in out.items() if not str(k).startswith("_")}) == []
    sol = next(s for s in out["slides"] if s.get("beat") == "solution")
    assert sol["blocks"][0]["type"] == "cards"
    blob = json.dumps(out)
    assert "The job" not in blob and '"01"' not in json.dumps(sol)
    assert "better" not in json.dumps(sol)
    assert "4h" in blob and "dwell" in blob and "Middle card must survive." not in blob
    assert "A clerk counts by hand." in blob and "14m" in blob


def test_to_table_carries_figures_or_keeps_cards_and_highlights_only_author_marks():
    with_icons = _cards(
        {"icon": "clipboard", "title": "Clip", "text": "Slow.", "value": "4h", "label": "count",
         "points": ["No photo"]},
        {"icon": "search", "title": "Us", "text": "Live.", "value": "14m", "label": "flags",
         "points": ["A photo"], "highlight": True},
    )
    assert pitch._to_table(with_icons) is None
    plain_cards = _cards(
        {"title": "Clip", "text": "Slow nights.", "value": "4h", "label": "count", "points": ["No photo"]},
        {"title": "Us", "text": "Live flags.", "value": "14m", "label": "flags", "points": ["A photo"],
         "highlight": True},
    )
    tab = pitch._to_table(plain_cards)
    assert tab and tab.get("highlight_cols") == [1]
    assert tab.get("highlight_cols") != [-1]
    assert "What it is" not in json.dumps(tab)
    assert "4h" in json.dumps(tab) and "count" in json.dumps(tab) and "No photo" in json.dumps(tab)


def test_to_process_keeps_text_and_points_or_keeps_cards():
    cards = _cards(
        {"icon": "box", "title": "Clamp", "text": "Fit the meter on a running line.",
         "value": "28", "label": "minutes", "points": ["No cutover"]},
        {"icon": "wifi", "title": "Name", "text": "Map owner and shift.",
         "value": "1", "label": "tablet", "points": ["One tablet"]},
        {"icon": "bell", "title": "Act", "text": "Page the owner on a spike.",
         "value": "60", "unit": "s", "label": "to alert", "points": ["Friday pack"]},
    )
    proc = pitch._to_process(cards)
    assert proc and proc["diagram"] == "process"
    blob = json.dumps(proc)
    for s in ("Fit the meter on a running line.", "No cutover", "28", "minutes",
              "Map owner and shift.", "60", "s", "to alert", "Friday pack"):
        assert s in blob
    from deck_engine import html as H
    spec = {
        "kind": "deck", "story": "pitch-demo-day", "auto_icons": False,
        "meta": {"title": "Process keep", "lang": "en", "source": "Fictional example."},
        "style": {"pack": "consult", "density": "airy"},
        "slides": [
            {"beat": "purpose", "layout": "hero_image", "title": "Cover", "image": {"art": "mesh", "kind": "art"},
             "facts": [{"icon": "box", "label": "Who", "text": "A plant"}]},
            {"beat": "problem", "layout": "columns", "title": "A named line wastes 11 percent",
             "blocks": [_cards({"icon": "alert", "title": "Waste", "text": "The bill names a building, not a line, so nobody owns the spike."})]},
            {"beat": "solution", "layout": "columns", "title": "A clamp per line",
             "blocks": [_cards({"icon": "chip", "title": "Clamp", "text": "Live the same day with a name on every watt."})]},
            {"beat": "product", "layout": "auto", "title": "Three steps to a named watt",
             "blocks": [cards]},
            {"beat": "traction", "layout": "kpi_icons", "title": "11 plants live",
             "blocks": [{"type": "kpis", "items": [{"label": "Plants", "value": "11"}]}]},
            {"beat": "team", "layout": "stack", "title": "Plant people",
             "blocks": [_cards({"icon": "user-check", "title": "Bea", "text": "CEO who ran a plant.",
                                "points": ["Owns the visits"]})]},
            {"beat": "ask", "layout": "closing", "title": "We are raising ==1m== to reach 80 plants",
             "items": [{"title": "Fitters", "text": "Four people."}]},
        ],
    }
    doc, _ = H.build(spec)
    for s in ("Fit the meter on a running line.", "No cutover", "28", "minutes", "Friday pack"):
        assert s in doc
    blob = json.dumps(pitch.prepare(spec))
    assert "screenshot" not in blob and "browser" not in blob


def test_prepare_does_not_overwrite_author_layout_or_invent_tags_zero_or_screenshot():
    spec = copy.deepcopy(load("pitch-problem-circle.json"))
    chart = next(b for s in spec["slides"] for b in (s.get("blocks") or [])
                 if isinstance(b, dict) and b.get("chart") == "dumbbell")
    assert "zero" not in chart
    out = pitch.prepare(spec)
    chart2 = next(b for s in out["slides"] for b in (s.get("blocks") or [])
                  if isinstance(b, dict) and b.get("chart") == "dumbbell")
    assert "zero" not in chart2
    named = {
        "kind": "deck", "story": "pitch-yc-ten", "auto_icons": False,
        "meta": {"title": "Named layouts", "lang": "en", "source": "Fictional example."},
        "style": {"pack": "consult", "density": "airy"},
        "slides": [
            {"beat": "purpose", "layout": "hero_image", "title": "Cover", "image": {"art": "mesh", "kind": "art"},
             "facts": [{"icon": "box", "label": "Who", "text": "A shop"}]},
            {"beat": "problem", "layout": "icon_grid", "title": "Counts miss the bay at 6am",
             "blocks": [_cards({"icon": "clipboard", "title": "Counts", "text": "A closer walks every aisle after close, so the list is stale by open."})]},
            {"beat": "solution", "layout": "columns", "title": "A camera on the bay",
             "blocks": [_cards({"icon": "search", "title": "See it", "text": "A photo of the empty bay lands on the tablet."})]},
            {"beat": "market", "layout": "statement", "title": "==22,000== grocers still count by hand",
             "big": {"value": "22,000", "label": "grocers"},
             "facts": [{"icon": "globe", "value": "1", "label": "region", "text": "First coast"}]},
            {"beat": "model", "layout": "columns", "title": "Kit then software",
             "blocks": [_cards({"icon": "box", "title": "Kit", "text": "Cameras and a tablet, paid up front.",
                                "value": "4.8k", "label": "per store"})]},
            {"beat": "traction", "layout": "kpi_icons", "title": "84 stores live",
             "blocks": [{"type": "kpis", "items": [{"label": "Stores", "value": "84"}]}]},
            {"beat": "competition", "layout": "icon_grid", "title": "Built for the aisle",
             "blocks": [_cards({"icon": "clipboard", "title": "Clip", "text": "Free and stale by open."})]},
            {"beat": "team", "layout": "icon_grid", "title": "Grocers and cameras",
             "blocks": [_cards({"icon": "user-check", "title": "Mira Chen",
                                "text": "CEO. Ran ops for a 40-store group.",
                                "points": ["Owns the visits"]})]},
            {"beat": "financials", "layout": "chart_callout", "title": "1.2m ARR on this plan",
             "blocks": [{"type": "chart", "chart": "line", "categories": ["Now", "M18"], "values": [0.03, 1.2]}]},
            {"beat": "ask", "layout": "closing", "title": "We are raising ==1.8m== to reach 400 stores",
             "items": [{"title": "Kits", "text": "Hardware for stores."}]},
        ],
    }
    assert schema.validate(named) == []
    got = pitch.prepare(named)
    for a, b in zip(named["slides"], got["slides"]):
        assert a["layout"] == b["layout"], (a["beat"], a["layout"], b["layout"])
    team = next(s for s in got["slides"] if s["beat"] == "team")
    item = team["blocks"][0]["items"][0]
    assert "tag" not in item
    blob = json.dumps(got)
    assert "screenshot" not in blob and "browser" not in blob
    assert "ui-dms" not in blob and "topology" not in blob


def test_classic_pitch_without_a_template_skips_pitch_checks():
    spec = {
        "kind": "deck", "story": "classic-pitch",
        "meta": {"title": "Legacy", "lang": "en", "source": "Fictional example."},
        "style": {"pack": "consult"},
        "slides": [
            {"layout": "icon_grid", "title": "Same page twice",
             "blocks": [_cards({"icon": "box", "title": "A", "text": "Short."},
                               {"icon": "clock", "title": "B", "text": "Also short."})]},
            {"layout": "icon_grid", "title": "Same page twice again",
             "blocks": [_cards({"icon": "box", "title": "C", "text": "Tiny."})]},
            {"layout": "closing", "title": "We should go", "items": [{"title": "Go"}]},
        ],
    }
    res = story.check(spec)
    assert res["structure"]["pitch"] is None
    assert not _rules(res, "pitch_repeat")
    assert not _rules(res, "pitch_empty")
    assert not _rules(res, "pitch_one_idea")


def test_dens_snug_and_closing_hl_are_pitch_template_only():
    from deck_engine import html as H, layouts as L, blocks as B

    other = {
        "kind": "deck", "story": "pyramid",
        "meta": {"title": "Not a pitch", "lang": "en"},
        "style": {"pack": "consult", "density": "airy"},
        "slides": [
            {"layout": "closing", "title": "We are raising ==2m== next", "items": [{"title": "Hire"}]},
        ],
    }
    doc, _ = H.build(other)
    assert 'class="slide pk-consult pitch-tpl' not in doc
    assert "dens-airy" not in doc
    assert ".slide.pitch-tpl .cl em.hl" in doc
    assert ".cl em.hl,.cl-title em.hl" not in doc.replace(".slide.pitch-tpl .cl em.hl,.slide.pitch-tpl .cl-title em.hl", "")
    pitch_doc, _ = H.build(load("pitch-yc-ten.json"))
    assert "pitch-tpl dens-airy" in pitch_doc

    class St:
        density = "airy"
        pitch_tpl = None
        t = {"body": 18, "small": 14, "h3": 22, "kpi": 36}
        gap = 16

    st = St()
    orig = B.min_height
    B.min_height = lambda b, w, style: 180
    try:
        placed = [(0, 0, 800, 800, {"type": "cards", "items": [{"title": "A"}]})]
        assert L._snug(placed, st)[0][3] == 800
        st.pitch_tpl = "yc-ten"
        assert L._snug(placed, st)[0][3] < 800
    finally:
        B.min_height = orig


def test_unseen_pitch_spec_strings_and_figures_survive_in_html():
    from deck_engine import html as H
    spec = {
        "kind": "deck", "story": "pitch-yc-ten", "auto_icons": False,
        "meta": {"title": "ZX-DECK", "org": "ZX Co (fictional)", "lang": "en",
                 "source": "Fictional example. ZX Co is not a real company.", "label": "Example data, not real"},
        "style": {"pack": "consult", "density": "airy", "seed": 1},
        "slides": [
            {"beat": "purpose", "layout": "hero_image", "kicker": "ZX-KICK-COVER",
             "title": "ZX-TITLE-COVER sees ==7.4==", "subtitle": "ZX-SUB-COVER fictional.",
             "image": {"art": "mesh", "kind": "art"},
             "facts": [{"icon": "box", "label": "ZX-FACT-LAB", "text": "ZX-FACT-TXT"}]},
            {"beat": "problem", "layout": "icon_grid", "kicker": "ZX-KICK-PROB",
             "title": "ZX-TITLE-PROB four cards",
             "blocks": [_cards(
                 {"icon": "box", "title": "ZX-C4-A", "text": "ZX-C4-A-TEXT", "value": "11",
                  "label": "ZX-C4-A-LAB", "points": ["ZX-C4-A-PT"]},
                 {"icon": "clock", "title": "ZX-C4-B", "text": "ZX-C4-B-TEXT", "value": "22",
                  "label": "ZX-C4-B-LAB", "points": ["ZX-C4-B-PT"]},
                 {"icon": "alert", "title": "ZX-C4-C", "text": "ZX-C4-C-TEXT", "value": "33",
                  "label": "ZX-C4-C-LAB", "points": ["ZX-C4-C-PT"]},
                 {"icon": "star", "title": "ZX-C4-D", "text": "ZX-C4-D-TEXT", "value": "44",
                  "label": "ZX-C4-D-LAB", "points": ["ZX-C4-D-PT"]},
             )]},
            {"beat": "solution", "layout": "columns", "kicker": "ZX-KICK-SOL",
             "title": "ZX-TITLE-SOL two cards",
             "blocks": [_cards(
                 {"icon": "clipboard", "title": "ZX-C2-L", "text": "ZX-C2-L-TEXT", "value": "55",
                  "label": "ZX-C2-L-LAB", "points": ["ZX-C2-L-PT1", "ZX-C2-L-PT2"]},
                 {"icon": "check-circle", "title": "ZX-C2-R", "text": "ZX-C2-R-TEXT", "value": "66",
                  "label": "ZX-C2-R-LAB", "points": ["ZX-C2-R-PT1", "ZX-C2-R-PT2"], "highlight": True},
             )]},
            {"beat": "market", "layout": "statement", "kicker": "ZX-KICK-MKT",
             "title": "==8800== ZX-TITLE-MKT", "text": "ZX-MKT-TEXT fictional.",
             "source": "ZX-MKT-SRC",
             "big": {"value": "8800", "label": "ZX-MKT-BIG-LAB"},
             "facts": [{"icon": "globe", "value": "9", "label": "ZX-MKT-F-LAB", "text": "ZX-MKT-F-TXT"}]},
            {"beat": "model", "layout": "auto", "kicker": "ZX-KICK-MOD",
             "title": "ZX-TITLE-MOD three steps",
             "blocks": [_cards(
                 {"icon": "box", "title": "ZX-MOD-1", "text": "ZX-MOD-1-TEXT", "value": "4.8k",
                  "label": "ZX-MOD-1-LAB", "points": ["ZX-MOD-1-PT"]},
                 {"icon": "wallet", "title": "ZX-MOD-2", "text": "ZX-MOD-2-TEXT", "value": "190",
                  "label": "ZX-MOD-2-LAB", "points": ["ZX-MOD-2-PT"]},
                 {"icon": "cycle", "title": "ZX-MOD-3", "text": "ZX-MOD-3-TEXT", "value": "40%",
                  "label": "ZX-MOD-3-LAB", "points": ["ZX-MOD-3-PT"]},
             )]},
            {"beat": "traction", "layout": "chart_callout", "kicker": "ZX-KICK-TR",
             "title": "ZX-TITLE-TR grew ==31== percent", "source": "ZX-TR-SRC",
             "blocks": [{"type": "chart", "chart": "column", "title": "ZX-CHART-TITLE",
                         "categories": ["ZX-CAT-A", "ZX-CAT-B"], "values": [17, 31]}]},
            {"beat": "competition", "layout": "columns", "kicker": "ZX-KICK-CMP",
             "title": "ZX-TITLE-CMP why us",
             "blocks": [_cards(
                 {"icon": "clipboard", "title": "ZX-CMP-A", "text": "ZX-CMP-A-TEXT", "value": "0",
                  "label": "ZX-CMP-A-LAB", "points": ["ZX-CMP-A-PT"], "highlight": True},
                 {"icon": "warehouse", "title": "ZX-CMP-B", "text": "ZX-CMP-B-TEXT", "value": "8",
                  "label": "ZX-CMP-B-LAB", "points": ["ZX-CMP-B-PT"]},
                 {"icon": "search", "title": "ZX-CMP-C", "text": "ZX-CMP-C-TEXT", "value": "1",
                  "label": "ZX-CMP-C-LAB", "points": ["ZX-CMP-C-PT"]},
             )]},
            {"beat": "team", "layout": "stack", "kicker": "ZX-KICK-TEAM",
             "title": "ZX-TITLE-TEAM people",
             "blocks": [{"type": "cards", "cols": 1, "items": [
                 {"icon": "user-check", "title": "ZX-TEAM-A", "text": "ZX-TEAM-A-TEXT",
                  "points": ["ZX-TEAM-A-PT"], "tag": "ZX-TEAM-A-TAG"},
                 {"icon": "chip", "title": "ZX-TEAM-B", "text": "ZX-TEAM-B-TEXT",
                  "points": ["ZX-TEAM-B-PT"]},
             ]}]},
            {"beat": "financials", "layout": "dashboard", "kicker": "ZX-KICK-FIN",
             "title": "ZX-TITLE-FIN to ==1.2m==", "source": "ZX-FIN-SRC",
             "blocks": [{"type": "chart", "chart": "line", "title": "ZX-FIN-CHART",
                         "categories": ["ZX-FIN-NOW", "ZX-FIN-M18"], "values": [0.03, 1.2]}]},
            {"beat": "ask", "layout": "closing", "kicker": "ZX-KICK-ASK",
             "title": "We are raising ==1.8m== to ZX-ASK-END",
             "subtitle": "ZX-ASK-SUB",
             "kpis": [{"value": "1.8", "unit": "m", "label": "ZX-ASK-KPI"}],
             "items": [{"icon": "box", "title": "ZX-ASK-ITEM", "text": "ZX-ASK-ITEM-TXT"}]},
        ],
    }
    assert schema.validate(spec) == []
    prepared = pitch.prepare(spec)
    assert schema.validate({k: v for k, v in prepared.items() if not str(k).startswith("_")}) == []
    assert prepared["slides"][1]["layout"] == "icon_grid"
    assert prepared["slides"][2]["layout"] == "columns"
    assert prepared["slides"][2]["blocks"][0]["type"] == "cards"
    assert prepared["slides"][7]["layout"] == "stack"
    team_item = prepared["slides"][7]["blocks"][0]["items"][1]
    assert "tag" not in team_item
    doc, _ = H.build(spec)
    want = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("title", "text", "value", "label", "subtitle", "kicker", "unit") and isinstance(v, str) and v.strip():
                    want.append(v.replace("==", "").strip())
                elif k == "points" and isinstance(v, list):
                    want.extend(str(p).strip() for p in v if str(p).strip())
                elif k in ("categories",) and isinstance(v, list):
                    want.extend(str(x) for x in v)
                else:
                    walk(v)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    walk(spec["slides"])
    missing = []
    for s in want:
        if not s:
            continue
        if s in doc:
            continue
        # ==highlight== titles are split around <em class="hl">; pieces still have to appear.
        if all(p in doc for p in s.split() if p):
            continue
        missing.append(s)
    assert missing == [], missing
    assert "cd-wide" in doc
    assert "screenshot" not in doc or "ZX-" in doc
    assert 'kind="screenshot"' not in doc and "frame:browser" not in doc
    assert "The job" not in doc and "What it is" not in doc


def _mini_pitch(tid: str, beat: str, blocks: list, title: str = "A slide with figure 3") -> dict:
    return {
        "kind": "deck", "story": f"pitch-{tid}", "auto_icons": False,
        "meta": {"title": "Mini pitch", "lang": "en", "source": "Fictional example."},
        "style": {"pack": "consult", "density": "airy"},
        "slides": [
            {"beat": "purpose", "layout": "hero_image", "title": "Cover",
             "image": {"art": "mesh", "kind": "art"},
             "facts": [{"icon": "box", "label": "Who", "text": "A shop"}]},
            {"beat": beat, "layout": "auto", "title": title, "blocks": blocks},
            {"beat": "ask", "layout": "closing", "title": "We are raising ==1m== to grow",
             "items": [{"title": "Hire"}]},
        ],
    }


COMPOSE_BLOCKS = (
    {"type": "kpis", "items": [{"label": "TAM", "value": "8800"}]},
    {"type": "chart", "chart": "column", "title": "ZX-CHART",
     "categories": ["ZX-CAT-A", "ZX-CAT-B"], "values": [17, 31]},
    {"type": "table", "columns": [{"key": "c", "label": "ZX-COL"}, {"key": "n", "label": "N"}],
     "rows": [{"c": "ZX-ROW", "n": 42}]},
    {"type": "bullets", "items": [{"text": "ZX-BULLET 9"}]},
    {"type": "callout", "label": "So what", "text": "ZX-CALL 5"},
    {"type": "text", "text": ["ZX-TEXT 6"]},
    {"type": "cards", "items": [{"icon": "box", "title": "ZX-CARD", "text": "ZX-CARD-TEXT 8"}]},
    {"type": "diagram", "diagram": "process",
     "steps": [{"label": "ZX-STEP-A", "text": "ZX-STEP-A-TEXT 4"},
               {"label": "ZX-STEP-B", "text": "ZX-STEP-B-TEXT 5"}]},
)


def _block_with_mark(proto: dict, mark: str, value: str = "77") -> dict:
    b = copy.deepcopy(proto)
    t = b.get("type")
    if t == "kpis":
        b["items"] = [{"label": mark, "value": value}]
    elif t == "chart":
        b["title"] = mark
        b["categories"] = [mark + "-A", mark + "-B"]
    elif t == "table":
        b["columns"] = [{"key": "c", "label": mark}, {"key": "n", "label": "N"}]
        b["rows"] = [{"c": mark + "-ROW", "n": int(value)}]
    elif t == "bullets":
        b["items"] = [{"text": mark}]
    elif t == "callout":
        b["label"] = "So what"
        b["text"] = mark
    elif t == "text":
        b["text"] = [mark]
    elif t == "cards":
        b["items"] = [{"icon": "box", "title": mark, "text": mark + "-TEXT"}]
    elif t == "diagram":
        b["steps"] = [{"label": mark + "-A", "text": mark + "-A-TEXT"},
                      {"label": mark + "-B", "text": mark + "-B-TEXT"}]
    return b


def _marks_of(blocks: list) -> list[str]:
    return pitch.slide_bits({"blocks": blocks})


def test_statement_refuses_kpis_blocks_and_keeps_the_figures():
    spec = _mini_pitch("yc-ten", "market", [COMPOSE_BLOCKS[0]], title="The market holds 8800 plants")
    assert pitch.compatible(spec["slides"][1], "statement") is False
    out = pitch.prepare(spec)
    mkt = next(s for s in out["slides"] if s.get("beat") == "market")
    assert mkt.get("layout") != "statement"
    assert mkt.get("layout") == "kpi_icons"
    assert mkt["blocks"][0]["type"] == "kpis"
    from deck_engine import html as H
    doc, _ = H.build(out)
    assert "8800" in doc


def test_every_template_draws_every_compose_block_type():
    """Every beat of every template, each compose block type, callout-only, and duplicates.

    Render here is HTML place (the ValueError site). A named layout must not drop markers.
    """
    from deck_engine import html as H
    callout = {"type": "callout", "label": "So what", "text": "ZX-CALL 5"}
    for tid in TEMPLATE_IDS:
        beats = [b["beat"] for b in pitch.get(tid)["beats"]]
        for beat in beats:
            cases = []
            mark = f"ZX-CO-{tid}-{beat}"
            cases.append([_block_with_mark(callout, mark)])
            for proto in COMPOSE_BLOCKS:
                kind = proto["type"]
                one = f"ZX-{kind[:3]}-{tid}-{beat}-1"
                cases.append([_block_with_mark(proto, one, "71")])
                a, b = f"ZX-{kind[:3]}-{tid}-{beat}-A", f"ZX-{kind[:3]}-{tid}-{beat}-B"
                cases.append([_block_with_mark(proto, a, "72"), _block_with_mark(proto, b, "73")])
            for blocks in cases:
                spec = _mini_pitch(tid, beat, copy.deepcopy(blocks), title=f"{beat} proof 3")
                assert schema.validate(spec) == [], (tid, beat, [b.get("type") for b in blocks])
                out = pitch.prepare(spec)
                target = next(s for s in out["slides"] if s.get("beat") == beat and s.get("layout") not in ("hero_image", "cover"))
                if beat not in ("purpose", "ask"):
                    assert target.get("layout") != "statement" or not target.get("blocks"), (tid, beat, target.get("layout"))
                n_kpis = sum(1 for b in blocks if b.get("type") == "kpis")
                if n_kpis > 1:
                    assert target.get("layout") != "kpi_icons", (tid, beat, target.get("layout"))
                if all(b.get("type") == "callout" for b in blocks) and len(blocks) == 1:
                    assert target.get("layout") != "split", (tid, beat, target.get("layout"))
                doc, _ = H.build(out)
                for s in _marks_of(blocks):
                    assert pitch._in_html(s, doc), (tid, beat, target.get("layout"), s)


PITCH_COMPOSE_EV = {
    "kind": "deck", "title": "Clamp Pitch (fictional)", "org": "Northline (fictional)",
    "source": "Fictional example data", "story": "pitch-yc-ten", "lang": "en",
    "sections": [
        {"title": "The problem of unnamed watts", "body": "The bill names a building, not a line.",
         "rows": [{"pain": "Unnamed watts", "detail": "Nobody owns the spike."},
                  {"pain": "Late pages", "detail": "The owner hears after the shift."}]},
        {"title": "A clamp per line we fix", "body": "Live the same day with a name on every watt."},
        {"title": "How it works as a product", "body": "Three steps to a named watt.",
         "rows": [{"step": "Clamp", "text": "Fit on a running line.", "minutes": 28},
                  {"step": "Name", "text": "Map owner and shift.", "minutes": 1},
                  {"step": "Act", "text": "Page the owner on a spike.", "minutes": 60}]},
        {"title": "The market of 8800 plants", "body": "First 80 plants on one coast.",
         "rows": [{"tam": 8800, "sam": 1400, "som": 80}]},
        {"title": "How we make money", "body": "Kit then software.",
         "rows": [{"step": "Kit", "text": "Meters paid up front.", "price": 190},
                  {"step": "Software", "text": "A monthly fee per line.", "price": 40}]},
        {"title": "Traction grew 31 percent", "body": "84 plants live this half.",
         "charts": [{"label": "Plants live", "type": "bar", "x": "m", "series": ["n"],
                     "rows": [{"m": "Jan", "n": 12}, {"m": "Jun", "n": 84}]}]},
        {"title": "Why us versus clipboards", "body": "Built for the line, not the building.",
         "rows": [{"aspect": "When", "clipboards": "Night", "us": "Live"},
                  {"aspect": "Proof", "clipboards": "None", "us": "Photo"},
                  {"aspect": "Who", "clipboards": "Closer", "us": "Owner"}]},
        {"title": "The team who ships", "body": "Plant people.",
         "rows": [{"name": "Ada Chen", "role": "CEO", "did": "Ran a plant for eight years"},
                  {"name": "Ben Cole", "role": "Metering", "did": "Shipped the clamp"}]},
        {"title": "Financial plan to 1.2m", "body": "The 18-month plan.",
         "charts": [{"label": "ARR", "type": "line", "x": "when", "series": ["arr"],
                     "rows": [{"when": "Now", "arr": 0.03}, {"when": "M18", "arr": 1.2}]}]},
    ],
    "asks": ["Raise 1.8m to reach 400 plants"],
}


def test_compose_named_pitch_keeps_figures_and_per_beat_shapes(tmp_path):
    """Compose is the no-model stand-in: per-beat exhibits from evidence, every figure kept."""
    from deck_engine import engine, html as H
    spec, notes = compose.compose(PITCH_COMPOSE_EV)
    assert schema.validate(spec) == []
    assert spec.get("story") == "pitch-yc-ten" and pitch.of_spec(spec) == "yc-ten"
    by = {s.get("beat"): s for s in spec["slides"]}
    prod = by["product"]["blocks"][0]
    assert prod.get("diagram") == "process"
    assert {st["label"] for st in prod["steps"]} == {"Clamp", "Name", "Act"}
    model_b = by["model"]["blocks"][0]
    assert model_b.get("diagram") == "process"
    team = by["team"]["blocks"][0]
    assert team.get("type") == "cards" and team.get("cols") == 1
    assert {it["title"] for it in team["items"]} == {"Ada Chen", "Ben Cole"}
    assert all("tag" not in it for it in team["items"])
    comp = by["competition"]["blocks"][0]
    assert comp.get("diagram") == "versus" and "better" not in json.dumps(comp)
    mkt = by["market"]
    assert mkt.get("layout") != "statement"
    assert any(b.get("type") == "kpis" for b in mkt.get("blocks") or [])
    doc, _ = H.build(spec)
    figures = ["28", "60", "190", "40", "8800", "1400", "80", "12", "84", "31", "1.2", "1.8"]
    missing = [f for f in figures if not pitch._in_html(f, doc)]
    assert missing == [], missing
    for s in ("Fit on a running line.", "Ada Chen", "Ran a plant for eight years", "Live", "Photo"):
        assert s in doc, s
    res = engine.render(spec, formats=("png", "html"), out_dir=str(tmp_path / "pitch-compose"))
    fails = [(s["i"] + 1, x["msg"]) for s in res["report"]["slides"]
             for x in s["issues"] if x["severity"] == "fail"]
    assert fails == [], fails
    art = Path("/opt/cursor/artifacts")
    if art.is_dir() and "contact.png" in res["files"]:
        (art / "pitch-compose-contact.png").write_bytes(res["files"]["contact.png"])


def test_compose_spec_carries_a_chosen_pitch_template():
    from deck_engine.studio import data as D
    csv = b"plant,meters\nLine A,12\nLine B,31\n"
    ds = D.parse("plants.csv", csv, set())[0]
    spec, _ = build._compose_spec(
        {"brief": "Pitch the clamp (fictional)", "story": "pitch-yc-ten", "format": "pitch",
         "source": "Fictional example.", "lang": "en", "pack": "consult"},
        [ds], None)
    assert spec.get("story") == "pitch-yc-ten"
    assert pitch.of_spec(spec) == "yc-ten"
    spec2, _ = build._compose_spec(
        {"brief": "A review (fictional)", "format": "review", "lang": "en", "pack": "consult",
         "source": "Fictional example."},
        [ds], None)
    assert pitch.of_spec(spec2) is None


def test_demo_day_process_items_do_not_repeat_step_text():
    spec = load("pitch-demo-day.json")
    prod = next(s for s in spec["slides"] if s.get("beat") == "product")
    steps = prod["blocks"][0]["steps"]
    for st in steps:
        text = st.get("text") or ""
        for it in st.get("items") or []:
            assert it.strip() not in text, (st.get("label"), it, text)


def test_callout_only_solution_gets_stack_and_renders():
    from deck_engine import engine, html as H
    spec = _mini_pitch("yc-ten", "solution",
                       [{"type": "callout", "label": "So what", "text": "ZX-ONLY-CALL 5"}],
                       title="A camera on the bay")
    assert pitch.compatible(spec["slides"][1], "split") is False
    assert pitch.compatible(spec["slides"][1], "stack") is True
    out = pitch.prepare(spec)
    sol = next(s for s in out["slides"] if s.get("beat") == "solution")
    assert sol.get("layout") == "stack"
    named = copy.deepcopy(spec)
    named["slides"][1]["layout"] = "split"
    doc, _ = H.build(named)
    assert "ZX-ONLY-CALL 5" in doc
    res = engine.render(out, formats=("html",), out_dir=None)
    assert res["report"] is not None
    assert "ZX-ONLY-CALL 5" in res["files"]["deck.html"].decode("utf-8")


def test_two_kpis_refuse_kpi_icons_and_both_strips_survive():
    from deck_engine import html as H
    blocks = [
        {"type": "kpis", "items": [{"label": "ZX-KPI-ONE", "value": "71"}]},
        {"type": "kpis", "items": [{"label": "ZX-KPI-TWO", "value": "73"}]},
    ]
    spec = _mini_pitch("traction-first", "market", blocks, title="The market holds 71 plants")
    assert pitch.compatible(spec["slides"][1], "kpi_icons") is False
    out = pitch.prepare(spec)
    mkt = next(s for s in out["slides"] if s.get("beat") == "market")
    assert mkt.get("layout") != "kpi_icons"
    assert sum(1 for b in mkt.get("blocks") or [] if b.get("type") == "kpis") == 2
    doc, _ = H.build(out)
    assert "ZX-KPI-ONE" in doc and "ZX-KPI-TWO" in doc
    assert "71" in doc and "73" in doc


def test_restore_lost_slides_keeps_original_and_does_not_reassign(monkeypatch):
    orig = _mini_pitch("yc-ten", "market",
                       [{"type": "kpis", "items": [{"label": "ZX-KEEP", "value": "88"}]}],
                       title="The market holds 88 plants")
    lost = copy.deepcopy(orig)
    lost["slides"][1]["layout"] = "statement"
    pitch._restore_lost_slides(orig, lost)
    mkt = lost["slides"][1]
    assert mkt.get("layout") == "auto"
    assert mkt["blocks"][0]["type"] == "kpis"
    assert mkt["blocks"][0]["items"][0]["value"] == "88"

    crashed = copy.deepcopy(orig)
    crashed["slides"][1]["layout"] = "split"

    def boom(*_a, **_k):
        raise ValueError("split empty remainder")

    monkeypatch.setattr("deck_engine.html.build", boom)
    pitch._restore_lost_slides(orig, crashed)
    assert crashed["slides"][1] == orig["slides"][1]
    assert crashed["slides"][1].get("layout") == "auto"


def test_compose_pitch_merges_text_only_last_section_into_the_ask():
    ev = {
        "kind": "deck", "title": "Clamp Pitch (fictional)", "org": "Northline (fictional)",
        "source": "Fictional example data", "story": "pitch-demo-day", "lang": "en",
        "sections": [
            {"title": "The problem of unnamed watts", "body": "The bill names a building, not a line.",
             "rows": [{"pain": "Unnamed watts", "detail": "Nobody owns the spike."}]},
            {"title": "A clamp per line we fix", "body": "Live the same day with a name on every watt.",
             "rows": [{"fix": "Clamp", "detail": "Name on every watt."}]},
            {"title": "Traction grew 12 percent", "body": "Twelve plants live.",
             "rows": [{"plants": 12}]},
            {"title": "The team who ships", "body": "Plant people.",
             "rows": [{"name": "Ada Chen", "role": "CEO"}, {"name": "Ben Cole", "role": "Metering"}]},
            {"title": "What remains to say", "body": "Keep the night shift named. Visit every plant."},
        ],
        "asks": ["Raise 1.8m to reach 400 plants"],
    }
    spec, _ = compose.compose(ev)
    assert schema.validate(spec) == []
    closings = [s for s in spec["slides"] if s.get("layout") == "closing"]
    assert len(closings) == 1
    last = spec["slides"][-1]
    assert last.get("beat") == "ask"
    blob = json.dumps(spec)
    assert "Keep the night shift named" in blob
    assert "Visit every plant" in blob
    assert "Raise 1.8m to reach 400 plants" in blob
    assert "What remains to say" in blob


def test_compose_overfull_closings_keep_every_ask_in_page_text():
    asks = [
        "Hire four fitters this half",
        "Stock 80 plants by June",
        "Raise 1.8m to reach 400 plants",
    ]
    ev = {
        "kind": "deck", "title": "Clamp Pitch (fictional)", "org": "Northline (fictional)",
        "source": "Fictional example data", "story": "pitch-demo-day", "lang": "en",
        "sections": [
            {"title": "The problem of unnamed watts", "body": "The bill names a building, not a line.",
             "rows": [{"pain": "Unnamed watts", "detail": "Nobody owns the spike."}]},
            {"title": "A clamp per line we fix", "body": "Live the same day with a name on every watt.",
             "rows": [{"fix": "Clamp", "detail": "Name on every watt."}]},
            {"title": "Traction grew 12 percent", "body": "Twelve plants live.",
             "rows": [{"plants": 12}]},
            {"title": "The team who ships", "body": "Plant people.",
             "rows": [{"name": "Ada Chen", "role": "CEO"}, {"name": "Ben Cole", "role": "Metering"}]},
            {"title": "What remains to say",
             "body": "Keep the night shift named. Visit every plant. Name the bay at open. Page the owner on a spike."},
        ],
        "asks": asks,
    }
    spec, _ = compose.compose(ev)
    assert schema.validate(spec) == []
    closings = [s for s in spec["slides"] if s.get("layout") == "closing"]
    assert len(closings) == 2
    last = spec["slides"][-1]
    assert last.get("layout") == "closing" and last.get("beat") == "ask"
    from deck_engine import engine
    pages = engine.render(spec, formats=("html",))["report"]["page_text"]
    shown = " ".join(t for p in pages for t in (p.get("text") or []))
    for a in asks:
        assert a in shown, a
