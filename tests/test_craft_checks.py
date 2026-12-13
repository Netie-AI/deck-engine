"""Tests for aesthetic.py and craft_critic.py checks C1-C26 (docs/DESIGN-CRAFT.md sec 12)."""
from __future__ import annotations

import io
from PIL import Image, ImageDraw

from deck_engine import aesthetic as AE
from deck_engine import browser as BR
from deck_engine import craft_critic as CC


def _render_check(body: str, slide_spec: dict | None = None, kind: str = "dense", declared_faces: tuple[str, ...] = ()) -> list[dict]:
    html_doc = (
        '<!doctype html><html><body style="margin:0">'
        f'<section id="s0" class="slide" style="position:relative;width:1920px;height:1080px;overflow:hidden;background:#F7F2EE">{body}</section>'
        "</body></html>"
    )
    with BR.session(scale=1) as page:
        BR.load(page, html_doc)
        doms = CC.measure_page(page, 1, declared_faces=list(declared_faces))
        png = BR.slide_png(page, 0)
    er = AE.empty_report(png)
    rec = {"i": 0, "layout": "four-column-pillars", "family": "grid"}
    return CC.evaluate_slide(kind, slide_spec or {"title": "Valid claim"}, rec, doms[0], 18, er, png)


def test_craft_registry_c1_to_c26():
    expected_ids = {f"C{k}" for k in range(1, 31)}
    assert set(AE.CRAFT_CHECKS) == expected_ids
    blocks = {cid for cid, (_, sev) in AE.CRAFT_CHECKS.items() if sev == "block"}
    assert {"C27", "C28", "C29", "C30"} <= blocks


def test_empty_area_not_fooled_by_faint_dot_texture():
    # Faint dot-grid (range ~8, std ~3.8) fooled old flat_cells(std<3.5), but ink_free_cells(range<30) catches it
    im = Image.new("RGB", (640, 360), (247, 242, 238))
    dr = ImageDraw.Draw(im)
    for y in range(0, 360, 6):
        for x in range(0, 640, 6):
            dr.rectangle([x, y, x + 2, y + 2], fill=(238, 232, 228))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    er = AE.empty_report(buf.getvalue())
    assert er["ink_free_share"] == 1.0
    assert er["largest_empty_rect"] == 1.0


def test_unloaded_declared_family_fails_review():
    from deck_engine import critic as CR
    spec = {"kind": "deck", "meta": {"title": "Font gate"},
            "slides": [{"layout": "cover", "title": "Hello", "blocks": []}]}
    info = {
        "coverage_target": 0.2, "visual_qc": "warn", "visual_min": 0, "unloaded_faces": ["DE Serif CJK"],
        "slides": [{"i": 0, "layout": "cover", "family": "cover", "title": "Hello", "blocks": []}],
        "style": {"preset": "pitch-light"},
    }
    measured = [{"issues": [], "metrics": {"min_font": 30, "min_prose": 30, "title_lines": 1, "visuals": {"total": 2, "rich": 1}}}]
    rep = CR.review(info, measured, [], spec)
    assert rep["ok"] is False and rep["fails"] >= 1
    assert any(x.get("rule") == "font_fallback" and x["severity"] == "fail" for x in rep["deck_issues"])


def test_fonts_loaded_c1():
    issues = _render_check(
        '<div data-x="text" data-role="title" style="position:absolute;left:64px;top:48px;font:800 52px \'UnloadedNonexistentSerif\', Times, serif;color:#221E1F">Valid claim</div>',
        declared_faces=("UnloadedNonexistentSerif",),
    )
    c1 = [x for x in issues if x["check"] == "C1"]
    assert c1 and c1[0]["severity"] == "fail"


def test_empty_highlight_markup_and_pitch_closing_keeps_words():
    from deck_engine.util import rich
    from pathlib import Path
    import json
    from deck_engine import html as H
    assert "<em" not in rich("scope a == ==, or partner")
    assert "<em" not in rich("scope a {hl}{/hl}, or partner")
    assert '<em class="hl">pilot</em>' in rich("scope a ==pilot==, or partner")
    spec = json.loads((Path(__file__).resolve().parents[1] / "examples" / "netie-pitch-visual.json").read_text())
    spec["style"] = {"preset": "pitch-light", "seed": 2}
    doc, _info = H.build(spec, base_dir=str(Path(__file__).resolve().parents[1] / "examples"))
    assert "scope a <em class=\"hl\">pilot</em>" in doc
    assert "<em class=\"hl\">ASEAN</em>" in doc
    assert "pk-pitch-light" in doc and "em.hl" in doc


def test_pitch_light_closing_highlight_keeps_words():
    """Highlighted title words must stay visible. The old bug dropped them: 'scope a , or partner'."""
    from deck_engine import engine
    title = "Speak with an engineer to scope a ==pilot==, or partner to scale across ==ASEAN=="
    spec = {
        "kind": "deck", "meta": {"title": "t"},
        "style": {"preset": "pitch-light", "seed": 2},
        "slides": [{"layout": "closing", "kicker": "06 THE ASK", "title": title}],
    }
    res = engine.render(spec, formats=("html",))
    html = res["files"]["deck.html"].decode("utf-8")
    assert '<em class="hl">pilot</em>' in html
    assert '<em class="hl">ASEAN</em>' in html
    assert "scope a ," not in html
    fails = [x for x in res["report"]["slides"][0]["issues"] if x["severity"] == "fail"]
    assert not any(x.get("check") == "C5" for x in fails), fails


def test_empty_highlight_c5():
    bad = _render_check(
        '<div data-x="text" data-role="title" style="position:absolute;left:64px;top:48px;font:800 52px Inter;color:#221E1F">Operations <span class="hl"></span> stall</div>',
        slide_spec={"title": "Operations ==repeat work== stall"},
    )
    assert any(x["check"] == "C5" and x["severity"] == "fail" for x in bad)

    good = _render_check(
        '<div data-x="text" data-role="title" style="position:absolute;left:64px;top:48px;font:800 52px Inter;color:#221E1F">Operations <span class="hl" style="color:#8F2F28">repeat work</span> stall</div>',
        slide_spec={"title": "Operations ==repeat work== stall"},
    )
    assert not any(x["check"] == "C5" for x in good)


def test_bleed_tangent_c12():
    # Circle at x = W - 10 (1910..2110? Wait: x=1710, w=200 -> right edge 1910, d=10 < safe 24 -> tangent!)
    assert AE.bleed_state((1710, 100, 200, 200)) == "tangent"
    # Circle crossing edge cleanly (x=1800, w=400 -> d=-280 <= -0.06*400 -> bleed!)
    assert AE.bleed_state((1800, -80, 400, 400)) == "bleed"
    assert AE.bleed_state((100, 100, 200, 200)) == "inside"


def test_card_fill_c9():
    # 3 short rows in a 664px card leaves bottom half empty -> C9 fails on dense
    sparse_fill, _ = AE.card_fill((0, 0, 400, 664), [(0, 0, 400, 60), (0, 76, 400, 60), (0, 152, 400, 60)])
    assert sparse_fill < 0.80
    # Adding a viz band + footer chips fills >= 0.80 -> C9 passes
    full_fill, hole = AE.card_fill((0, 0, 400, 664), [(0, 0, 400, 72), (0, 88, 400, 180), (0, 284, 400, 220), (0, 520, 400, 130)])
    assert full_fill >= 0.80 and hole <= 48


def test_text_over_photo_c10():
    # Bright sky backdrop: white text without scrim fails C10; with dark scrim passes C10
    no_scrim = _render_check(
        '<div data-photo="1" style="position:absolute;inset:0;background:#EAF3FC"></div>'
        '<div data-over-media="1"><div data-x="text" style="position:absolute;left:80px;top:80px;font:700 32px Inter;color:#FFFFFF">Unreadable white text</div></div>'
    )
    assert any(x["check"] == "C10" and x["severity"] == "fail" for x in no_scrim)

    with_scrim = _render_check(
        '<div data-photo="1" style="position:absolute;inset:0;background:#EAF3FC"></div>'
        '<div data-scrim="1" style="position:absolute;inset:0;background:linear-gradient(180deg,rgba(8,18,36,.78),rgba(8,18,36,.88))"></div>'
        '<div data-over-media="1"><div data-x="text" style="position:absolute;left:80px;top:80px;font:700 32px Inter;color:#FFFFFF">Readable white text</div></div>'
    )
    assert not any(x["check"] == "C10" for x in with_scrim)


def test_text_over_busy_background_c27():
    """Checkerboard behind text is busy; a solid plate behind the same text is not."""
    busy = Image.new("RGB", (1920, 1080), (12, 20, 36))
    dr = ImageDraw.Draw(busy)
    for y in range(0, 1080, 16):
        for x in range(0, 1920, 16):
            if (x // 16 + y // 16) % 2:
                dr.rectangle([x, y, x + 15, y + 15], fill=(215, 185, 119))
    buf = io.BytesIO()
    busy.save(buf, "PNG")
    std, edge, is_busy = AE.backdrop_busy(buf.getvalue(), (100, 100, 400, 80))
    assert is_busy and std > 28

    plate = Image.new("RGB", (1920, 1080), (12, 20, 36))
    ImageDraw.Draw(plate).rectangle([80, 80, 520, 200], fill=(14, 28, 48))
    buf2 = io.BytesIO()
    plate.save(buf2, "PNG")
    std2, edge2, is_busy2 = AE.backdrop_busy(buf2.getvalue(), (100, 100, 400, 80))
    assert not is_busy2 and std2 < 8


def test_c27_measures_title_and_footer_over_busy():
    """C27 used to skip titles and source/footers; skyline-behind-title must fail."""
    tiles = "".join(
        f'<div style="position:absolute;left:{(i % 16) * 120}px;top:{(i // 16) * 120}px;width:120px;height:120px;'
        f'background:{"#D7B977" if i % 2 else "#0E1C34"}"></div>'
        for i in range(16 * 9)
    )
    issues = _render_check(
        tiles
        + '<h1 data-x="text" data-role="title" style="position:absolute;left:80px;top:80px;width:900px;font:800 56px Inter;color:#FFFFFF">Title on windows</h1>'
        + '<span data-x="text" data-role="source" class="source" style="position:absolute;left:80px;top:1000px;font:700 18px Inter;color:#E2ECF9">Figures as published</span>',
        kind="pitch",
    )
    assert any(x["check"] == "C27" and x["severity"] == "fail" for x in issues)


def test_c28_c29_c30_container_footer_and_truncation():
    empty_card = _render_check(
        '<div data-card data-surface style="position:absolute;left:80px;top:80px;width:400px;height:600px;background:#FFFFFF;padding:16px">'
        '<div data-x="text" data-card-part style="font:700 22px Inter;color:#221E1F">Only a header</div></div>'
    )
    assert any(x["check"] == "C28" and x["severity"] == "fail" for x in empty_card)

    overlap = _render_check(
        '<div data-card data-surface style="position:absolute;left:80px;top:900px;width:600px;height:160px;background:#FFFFFF"></div>'
        '<div data-takeaway style="position:absolute;left:40px;top:1000px;width:1840px;height:44px;background:#8F2F28"></div>'
    )
    assert any(x["check"] == "C29" and x["severity"] == "fail" for x in overlap)

    trunc = _render_check(
        '<div data-x="text" data-role="body" style="position:absolute;left:80px;top:200px;font:600 22px Inter;color:#221E1F">overspend with every.</div>'
    )
    assert any(x["check"] == "C30" and x["severity"] == "fail" for x in trunc)
    assert AE.truncated_sentence("tickets into governed ontology.", False) is False
    assert AE.truncated_sentence("tickets into governed.", False) is False
    assert AE.truncated_sentence("cut by clamp", True) is True


def test_collision_c11():
    collided = _render_check(
        '<div data-x="text" style="position:absolute;left:100px;top:100px;width:200px;height:40px;font:700 28px Inter;color:#221E1F">First box text</div>'
        '<div data-x="text" style="position:absolute;left:150px;top:110px;width:200px;height:40px;font:700 28px Inter;color:#221E1F">Second box text</div>'
    )
    assert any(x["check"] == "C11" and x["severity"] == "fail" for x in collided)
