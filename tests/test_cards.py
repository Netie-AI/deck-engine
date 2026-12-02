"""cards block, icons on items, row bands, connectors (example data only, no browser)."""
from deck_engine import blocks as B
from deck_engine import html as H
from deck_engine import skills, story
from deck_engine.style import resolve


def _spec(blocks, pack="hw-report"):
    return {"kind": "deck", "meta": {"title": "Example (example data, not real)", "lang": "en"},
            "style": {"pack": pack, "seed": 2},
            "slides": [{"title": "Three moves lift margin 4 points by Q4", "source": "Example data", "blocks": blocks}]}


CARDS = {"type": "cards", "items": [
    {"icon": "target", "title": "Focus", "value": "42", "unit": "accts", "label": "top tier", "text": "Named owners.",
     "points": ["Weekly review", "Shared plan"], "tags": ["Q2"], "foot": "Owner: sales"},
    {"num": "02", "title": "Delivery", "text": "Two handoffs.", "highlight": True},
    {"title": "Training", "text": "Three days.", "dashed": True,
     "chart": {"chart": "column", "categories": ["Q1", "Q2"], "values": [1, 2]}},
]}


def test_cards_render_every_part_of_a_card():
    doc, info = H.build(_spec([CARDS]))
    for part in ("cd-ico", "cd-val", "cd-lab", "cd-text", "cd-pt-t", "cd-tag", "cd-foot", "cd-num", "cd-hl", "cd-dash"):
        assert part in doc, part
    assert doc.count('class="cd cd-s-') == 3
    assert 'data-x="chart"' in doc            # the mini chart stays a native chart
    assert 'data-x="pic" class="ico"' in doc  # icons are listed pictures in PPTX
    assert info["slides"][0]["layout"] == "stack"


def test_band_style_does_not_paint_the_whole_card():
    doc, _ = H.build(_spec([dict(CARDS, style="band")]))
    assert 'class="cd cd-s-band' in doc and 'class="cd-band"' in doc
    assert 'class="cd cd-band' not in doc


def test_rows_make_a_label_column_and_connect_draws_arrows():
    b = {"type": "cards", "connect": "arrow", "rows": [
        {"label": "Platform", "icon": "server", "items": [{"title": "A", "text": "x"}, {"title": "B", "text": "y"}]},
        {"label": "People", "tone": "ink", "items": [{"title": "C", "text": "z"}, {"title": "D", "text": "w"}]}]}
    doc, _ = H.build(_spec([b]))
    assert doc.count('class="rl rl-') == 2 and "rl-ink" in doc
    assert doc.count("cd-arrow") == 2 and '<path d="M5 12h13' in doc


def test_icons_on_bullets_kpis_and_events():
    doc, _ = H.build(_spec([
        {"type": "kpis", "items": [{"label": "Margin", "value": "18%", "icon": "chart-bar"}]},
        {"type": "bullets", "cards": True, "items": [{"icon": "shield", "title": "Supply", "text": "Two vendors", "tag": "Q3"}]},
        {"type": "events", "items": [{"icon": "clock", "title": "May", "text": "Pilot"}]}]))
    assert "kpi-ico" in doc and "bl-ico" in doc and "ev-ico" in doc and "bl-tag" in doc


def test_cards_count_one_zone_per_card_and_need_more_height_with_more_content():
    assert story.density({"blocks": [CARDS]})["zones"] == 3
    st = resolve({"pack": "hw-report"})
    thin = {"type": "cards", "items": [{"title": "A"}, {"title": "B"}]}
    assert B.min_height(CARDS, 1700, st) > B.min_height(thin, 1700, st)


def test_skill_pack_teaches_cards_and_icons():
    p = skills.pack("deck")
    assert "cards" in p["catalog"]["blocks"] and "cards" in p["fields"]
    assert "target" in p["catalog"]["icons"]
    assert "cards" in skills.prompt("deck")


def test_ring_kpis_tints_and_diagram_icons():
    doc, _ = H.build(_spec([
        {"type": "kpis", "style": "ring", "items": [{"label": "Reach", "value": "112%"}, {"label": "Accounts", "value": "42"}]},
        {"type": "bullets", "tint": "lavender", "title": "What worked", "items": ["One", "Two"]},
        {"type": "diagram", "diagram": "process", "steps": [{"label": "Ask", "icon": "search", "items": ["a"]},
                                                             {"label": "Ship", "icon": "truck", "items": ["b"]}]}]))
    assert doc.count('class="kr-ring') == 2
    assert 'panel-tint" data-bg="#EEEAF7"' in doc and doc.count('style="background:#EEEAF7') == 1
    assert doc.count('class="dg-step-ico"') == 2


def test_framework_layout_never_drops_a_block():
    doc, info = H.build(_spec([
        {"type": "diagram", "diagram": "process", "steps": [{"label": "Ask", "items": ["a"]}, {"label": "Ship", "items": ["b"]}]},
        {"type": "diagram", "diagram": "house", "rows": [{"label": "Goal", "items": [{"title": "Ship on time", "icon": "flag"}]}]}]))
    assert info["slides"][0]["layout"] == "framework"
    assert "hs-box" in doc and "dg-node" in doc


def test_split_stacks_a_third_block_instead_of_dropping_it():
    s = _spec([{"type": "text", "text": "Left"}, {"type": "bullets", "items": ["Right top"]},
               {"type": "events", "items": [{"title": "Right bottom", "text": "x"}]}])
    s["slides"][0]["layout"] = "split"
    doc, _ = H.build(s)
    assert "Left" in doc and "Right top" in doc and "Right bottom" in doc


def test_a_callers_own_logo_sits_in_the_footer(tmp_path):
    from PIL import Image
    from deck_engine import schema
    Image.new("RGB", (120, 40), (200, 30, 40)).save(tmp_path / "mylogo.png")
    s = _spec([{"type": "text", "text": "Body"}])
    s["meta"]["logo"] = {"src": "mylogo.png", "licence": "own"}
    assert schema.validate(s) == []
    doc, _ = H.build(s, base_dir=str(tmp_path))
    assert 'class="ft-logo" data-x="image"' in doc and "data:image/png;base64," in doc
    s["meta"]["logo"] = {"src": "mylogo.png"}
    assert any("licence" in e for e in schema.validate(s))
