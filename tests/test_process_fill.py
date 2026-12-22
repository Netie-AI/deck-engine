"""A process with short steps fills a tall panel with step cards (T6, #76). No browser here; the Chrome
render and PPTX readback are in tests/test_render.py. Fictional data."""
from deck_engine import diagrams, layouts, skills, story
from deck_engine.style import resolve

ST = resolve({"pack": "consult"})
STEPS = [{"label": "Intake", "items": ["Web form only"], "figure": "2 days", "figure_label": "to register, was 4"},
         {"label": "Triage", "items": ["Rules route 70%"]},
         {"label": "Pay", "text": "Pay in 5 days", "figure": "5 days"}]
SPEC = {"diagram": "process", "steps": STEPS}


def test_tall_panel_draws_a_numbered_card_per_step_down_to_the_bottom():
    h = 700
    doc = diagrams._process(SPEC, 1500, h, ST)
    assert doc.count('class="dg-step-card"') == 3
    assert ">01<" in doc and ">03<" in doc
    # each card runs to the bottom of the diagram box
    import re
    for top, ch in re.findall(r'class="dg-step-card" style="position:absolute;left:\d+px;top:(\d+)px;width:\d+px;height:(\d+)px', doc):
        assert int(top) + int(ch) == h
    # the card holds its text, so the measure reads it as a container (coverage stays honest)
    card = doc.split('class="dg-step-card"', 1)[1].split('class="dg-step-card"', 1)[0]
    assert 'data-x="text"' in card


def test_step_figure_sits_at_the_card_foot():
    doc = diagrams._process(SPEC, 1500, 700, ST)
    assert doc.count('class="dg-step-fig"') == 2
    assert ">2 days<" in doc and ">to register, was 4<" in doc and ">5 days<" in doc


def test_a_short_panel_keeps_the_plain_row():
    doc = diagrams._process(SPEC, 1500, 260, ST)
    assert "dg-step-card" not in doc and "dg-step-fig" not in doc and ">01<" not in doc


def test_a_short_panel_still_shows_the_figure_as_text():
    doc = diagrams._process(SPEC, 1500, 260, ST)
    assert "<b>2 days</b> to register, was 4" in doc and "<b>5 days</b>" in doc


def test_step_cards_are_opt_in_so_a_saved_deck_keeps_its_page():
    plain = {"diagram": "process", "steps": [{"label": "Intake", "items": ["Web form only"]}, {"label": "Pay", "text": "Pay in 5 days"}]}
    new = resolve({"pack": "consult", "variety": True})
    assert "dg-step-card" not in diagrams._process(plain, 1500, 700, ST)            # saved deck, no figure
    assert "dg-step-card" in diagrams._process(dict(plain, cards=True), 1500, 700, ST)
    assert "dg-step-card" in diagrams._process(plain, 1500, 700, new)               # every deck the studio makes new
    assert "dg-step-card" not in diagrams._process(dict(plain, cards=False), 1500, 700, new)
    block = dict(plain, type="diagram")
    assert layouts._snug([(0, 0, 1500, 800, block)], ST)[0][3] < 800                # and its box is sized to the row, as before


def test_snug_leaves_a_process_its_box_and_still_sizes_layers():
    box = (0, 0, 1500, 800)
    proc = {"type": "diagram", "diagram": "process", "steps": STEPS}
    lay = {"type": "diagram", "diagram": "layers", "layers": [{"label": "Data"}, {"label": "Apps"}]}
    assert layouts._snug([(*box, proc)], ST)[0][:4] == box
    assert layouts._snug([(*box, lay)], ST)[0][3] < 800


def test_skills_and_evidence():
    assert "figure_label" in skills.DECK_FIELDS["diagram"]
    slide = {"title": "Claims paid in 5 days", "blocks": [dict({"type": "diagram"}, **SPEC)]}
    assert 5 in story.evidence_pool(slide)


def test_the_cards_of_a_row_share_one_type_scale_and_long_names_fit_their_chevron():
    import re
    from deck_engine.util import text_width
    steps = [{"label": "Site survey and design", "items": ["Power, cooling and floor load measured on site"], "figure": "10 days"},
             {"label": "Order", "items": ["One order"], "figure": "3 days"}, {"label": "Commissioning", "items": ["Burn-in"], "figure": "99.95%"},
             {"label": "Delivery and customs", "text": "Boxes checked"}, {"label": "Installation", "items": ["One visit"]}, {"label": "Acceptance"}]
    doc = diagrams._process({"diagram": "process", "steps": steps}, 960, 780, ST)
    assert "data-grow" not in doc                                # growing card by card gave six sizes in one row
    lab = {int(x) for x in re.findall(r'class="dg-node" style="[^"]*font-size:calc\((\d+)px', doc)}
    fig = {int(x) for x in re.findall(r'class="dg-step-fv" style="font-size:calc\((\d+)px', doc)}
    assert len(lab) == 1 and len(fig) == 1 and min(lab) >= 14
    assert text_width("Commissioning", lab.pop(), True) <= 160 - 50 and text_width("99.95%", fig.pop(), True) <= 160 - 14 - 24
