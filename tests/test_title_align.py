"""Centred slide titles (style.title_align, pack default). No browser: the head HTML and frame are read
directly; the PPTX readback of a centred title is in tests/test_render.py. Fictional data."""
from conftest import load
from deck_engine import html, layouts, schema, skills
from deck_engine.style import resolve

SLIDE = {"layout": "auto", "kicker": "02 Margin plan", "title": "Three moves lift margin to 10.5%",
         "subtitle": "Operating margin bridge, percentage points"}


def head(style):
    st = resolve(style)
    fr = layouts.frame(SLIDE, st)
    return st, fr, html.head_html(SLIDE, st, fr, {})


def test_left_stays_the_default_in_every_pack():
    for pack in ("consult", "huawei-red", "hw-report", "dark-ops", "research", "cn-dashboard", "editorial", "cinematic-blue"):
        st, fr, doc = head({"pack": pack, "seed": 1})
        assert st.title_align == "left", pack
        assert 'class="hd"' in doc and "hd-c" not in doc, pack


def test_centre_mirrors_the_reserved_right_side_so_the_title_sits_on_the_slide_centre():
    _, left_fr, _ = head({"pack": "consult", "title_style": "plain"})
    st, fr, doc = head({"pack": "consult", "title_style": "plain", "title_align": "center"})
    reserved = layouts.SLIDE_W - 2 * st.margin - left_fr["title_w"]
    assert reserved > 0                                      # the kicker label on the right
    assert fr["title_w"] == left_fr["title_w"] - reserved
    assert 'class="hd hd-c"' in doc and ".hd-c .hd-title" in html.BASE_CSS


def test_centred_bar_style_drops_its_left_bar_and_padding():
    _, _, doc = head({"pack": "huawei-red", "title_style": "bar"})
    assert "hd-bar" in doc and "padding-left:30px" in doc
    _, _, doc = head({"pack": "huawei-red", "title_style": "bar", "title_align": "center"})
    assert "hd-bar" not in doc and "padding-left:30px" not in doc


def test_pack_can_default_to_centre_and_the_spec_wins():
    pack = dict(resolve({"pack": "consult"}).pack, title_align="center")
    from deck_engine import style as S
    real = S.load_pack
    try:
        S.load_pack = lambda name: dict(pack)
        assert S.resolve({"pack": "consult"}).title_align == "center"
        assert S.resolve({"pack": "consult", "title_align": "left"}).title_align == "left"
    finally:
        S.load_pack = real


def test_wide_section_tabs_keep_the_title_left():
    st = resolve({"pack": "huawei-red", "title_align": "center"})
    st.chrome = dict(st.chrome, tabs=True, tabs_bar=False)
    slide = dict(SLIDE, _tabs=["A", "B", "C", "D", "E", "F"], _tab=0)
    fr = layouts.frame(slide, st)
    left = layouts.frame(slide, resolve({"pack": "huawei-red"}))
    assert fr["centre"] is False and fr["title_w"] > 500
    assert "hd-c" not in html.head_html(slide, st, fr, {}) and left["centre"] is False


def test_schema_and_skills():
    spec = load("retail-board.json")
    spec["style"]["title_align"] = "center"
    assert schema.validate(spec) == []
    spec["style"]["title_align"] = "middle"
    assert any("title_align" in e for e in schema.validate(spec))
    assert 'title_align "left"|"center"' in skills.DECK_FIELDS["spec"]
