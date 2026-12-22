"""hw-report: the pack measured from the work-report page library (example data only)."""
from deck_engine import html as H
from deck_engine import layouts as L
from deck_engine.style import resolve

SPEC = {
    "kind": "deck",
    "meta": {"title": "Example review (example data, not real)", "lang": "en", "sections": ["Overview", "Plan"]},
    "style": {"pack": "hw-report", "seed": 3},
    "slides": [
        {"layout": "cover", "title": "Example review", "subtitle": "Example data, not real"},
        {"title": "Revenue grew 12% on two new regions", "tab": 0,
         "blocks": [{"type": "bullets", "items": ["Region A opened in May", "Region B opened in July"]}]},
        {"title": "Two steps close the gap by June", "tab": 1, "kicker": "Own kicker",
         "blocks": [{"type": "bullets", "items": ["Step one", "Step two"]}]},
    ],
}


def test_tokens_follow_the_reference_measurements():
    st = resolve({"pack": "hw-report"})
    assert st.title_style == "kicker" and st.c["accent"] == "#B5333B" and st.radius == 12
    assert st.t["title"] == 44 and st.t["foot"] >= 14 and st.margin == 90


def test_top_margin_is_the_packs_own_and_other_packs_keep_theirs():
    s = {"title": "A title", "blocks": []}
    assert L.frame(s, resolve({"pack": "hw-report"}))["head"][1] == 52
    red = resolve({"pack": "huawei-red", "density": "dense"})
    assert L.frame(s, red)["head"][1] == red.margin * 0.75


def test_section_kickers_are_numbered_and_tabs_do_not_narrow_the_title():
    doc, _ = H.build(SPEC)
    # the section number is an ordinal (page_text markers), the section name stays text (DE-JUDGE-4)
    assert "<span data-ordinal>1.1</span> · Overview" in doc and "Own kicker" in doc and "2.1</span> · Plan" not in doc
    assert 'class="tabs"' in doc
    st = resolve(SPEC["style"])
    s = dict(SPEC["slides"][1], _tabs=SPEC["meta"]["sections"], _tab=0)
    assert L.frame(s, st)["title_w"] == 1920 - 2 * st.margin
