"""Slide `links`: a round arrow between two neighbouring panels (T7, epic #76). No browser here; the Chrome
render and the PPTX readback are in tests/test_render.py. Fictional data."""
from conftest import load
from deck_engine import html, layouts, schema, skills
from deck_engine.style import resolve

ST = resolve({"pack": "consult"})
B0, B1, B2 = ({"type": "bullets", "items": [t]} for t in ("a", "b", "c"))


def three_cols():
    gap = ST.gap
    return [(72, 200, 560, 700, B0), (72 + 560 + gap, 200, 560, 700, B1), (72 + 2 * (560 + gap), 200, 560, 700, B2)]


def test_no_links_change_nothing():
    placed = three_cols()
    assert layouts.joins(placed, {"blocks": [B0, B1, B2]}, ST) == (placed, [], [])


def test_side_by_side_widens_the_gutter_and_centres_the_arrow():
    placed = three_cols()
    out, jn, skipped = layouts.joins(placed, {"blocks": [B0, B1, B2], "links": [{"from": 0, "to": 1}]}, ST)
    assert skipped == [] and len(jn) == 1
    (x0, _, w0, _, _), (x1, _, w1, _, _), third = out
    assert x1 - (x0 + w0) >= layouts.JOIN + 20 - 0.01          # room for the disc and its air
    assert third == placed[2]                                    # the unlinked panel does not move
    cx, cy, d = jn[0]
    assert d == "right" and abs(cx - (x0 + w0 + x1) / 2) < 0.01 and abs(cy - 550) < 0.01
    back = layouts.joins(placed, {"blocks": [B0, B1, B2], "links": [{"from": 1, "to": 0}]}, ST)[1]
    assert back[0][2] == "left"


def test_a_column_moves_together():
    gap = ST.gap
    under = {"type": "bullets", "items": ["d"]}
    placed = [(72, 200, 560, 340, B0), (72, 200 + 340 + gap, 560, 340, under), (72 + 560 + gap, 200, 560, 700, B1)]
    out = layouts.joins(placed, {"blocks": [B0, under, B1], "links": [{"from": 0, "to": 2}]}, ST)[0]
    assert out[0][2] == out[1][2] < 560                          # both blocks of the left column give way alike


def test_one_above_the_other_points_down():
    gap = ST.gap
    placed = [(72, 200, 1776, 200, B0), (72, 200 + 200 + gap, 1776, 500, B1)]
    out, jn, _ = layouts.joins(placed, {"blocks": [B0, B1], "links": [{"from": 0, "to": 1}]}, ST)
    assert jn[0][2] == "down" and out[1][1] - (out[0][1] + out[0][3]) >= layouts.JOIN + 20 - 0.01


def test_blocks_that_are_not_neighbours_are_reported_not_drawn():
    placed = three_cols()
    out, jn, skipped = layouts.joins(placed, {"blocks": [B0, B1, B2], "links": [{"from": 0, "to": 2}]}, ST)
    assert jn == [] and out == placed and "not side by side" in skipped[0][1]


def test_a_copied_block_is_found_by_its_index_and_a_preset_leaves_linked_slides_alone():
    from deck_engine import presets
    blocks = [dict(b, _j=j) for j, b in enumerate((B0, B1, B2))]
    placed = [(*p[:4], dict(b)) for p, b in zip(three_cols(), blocks)]          # copies, as some layouts place them
    assert len(layouts.joins(placed, {"blocks": blocks, "links": [{"from": 0, "to": 1}]}, ST)[1]) == 1
    cards = {"type": "cards", "items": [{"title": t, "text": "x"} for t in "ABC"]}
    slide = {"layout": "icon_grid", "title": "t", "blocks": [cards, B0], "links": [{"from": 0, "to": 1}]}
    spec = {"kind": "deck", "style": {"preset": "huawei-dense"}, "slides": [slide]}
    assert presets.adapt_spec(spec)["slides"][0] == slide


def test_the_arrow_is_a_round_box_with_its_glyph_as_text():
    doc = html.join_html(500, 400, "down", ST)
    assert 'data-x="box"' in doc and "border-radius:50%" in doc and "&#8595;" in doc and "<svg" not in doc


def test_schema_and_skills():
    spec = load("retail-board.json")
    n = len(spec["slides"][1]["blocks"])
    spec["slides"][1]["links"] = [{"from": 0, "to": n - 1}]
    assert schema.validate(spec) == []
    for bad in ([{"from": 0, "to": 0}], [{"from": 0, "to": n}], [{"from": "0", "to": 1}], {"from": 0}):
        spec["slides"][1]["links"] = bad
        assert any("links" in e for e in schema.validate(spec)), bad
    assert "links [{from, to}]" in skills.DECK_FIELDS["slide"]
