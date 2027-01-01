"""Regression tests for the 8 ranked Deck Studio live-run fixes."""
from __future__ import annotations

from deck_engine import critic


def test_fix1_critic_handles_none_blocks_and_never_aborts(monkeypatch):
    """Fix 1: blocks=None must not raise TypeError, and critic errors must not abort a finished deck."""
    spec = {
        "meta": {"lang": "en"},
        "style": {"pack": "consult", "density": "normal"},
        "slides": [
            {"layout": "cover", "title": "Launch Overview", "blocks": None},
            {"layout": "cards", "title": "Drone reaches 45 km range", "blocks": None, "source": "Test"},
        ],
    }
    info = {
        "style": {"pack": "consult", "density": "normal"},
        "coverage_target": 0.45,
        "slides": [
            {"i": 0, "layout": "cover", "family": "cover", "title": "Launch Overview", "blocks": []},
            {"i": 1, "layout": "cards", "family": "grid", "title": "Drone reaches 45 km range", "blocks": []},
        ],
    }
    measured = [
        {"issues": [], "metrics": {"title_lines": 1, "coverage": 0.5, "min_font": 18, "min_prose": 18, "empty_square_px": 0, "text_rects": []}},
        {"issues": [], "metrics": {"title_lines": 1, "coverage": 0.5, "min_font": 18, "min_prose": 18, "empty_square_px": 0, "text_rects": []}},
    ]
    rep = critic.review(info, measured, [], spec)
    assert isinstance(rep, dict)
    assert len(rep["slides"]) == 2

    def boom(*_a, **_kw):
        raise RuntimeError("simulated critic crash")

    monkeypatch.setattr(critic, "review", boom)
    fallback = critic.safe_review(info, measured, [], spec)
    assert fallback["ok"] is True
    assert any(x["rule"] == "critic_error" for x in fallback["deck_issues"])


def test_fix2_fit_dense_keeps_blocks_never_dumps_notes_and_splits_overflow(monkeypatch):
    """Fix 2: fit_dense must never paste raw notes or drop blocks, and splits overflowing pages."""
    from deck_engine.studio.work import front as FR

    raw_notes = "Region | Q1 | Q2 | Q3 | Notes\nEast | 120 | 140 | 160 | pipe-separated raw dump\nSouth | 80 | 95 | 110 | raw line"
    spec = {
        "style": {"pack": "hw-report", "density": "dense"},
        "slides": [
            {"layout": "cover", "title": "Q2 Review"},
            {
                "layout": "split",
                "title": "East region hit 160 units",
                "blocks": [
                    {"type": "kpis", "items": [{"label": "Units", "value": "160"}]},
                    {"type": "cards", "items": [{"title": "East", "text": "Up 14%"}, {"title": "South", "text": "Up 16%"}]},
                ],
            },
        ],
    }

    # Case A: thin non-overflowing page keeps its structured blocks and never injects raw notes
    monkeypatch.setattr(FR, "_page_overflows", lambda s, st: False)
    monkeypatch.setattr(FR, "settle_spec", lambda sp, originals=None: sp)
    out = FR.fit_dense(spec, raw_notes, "zh")
    assert len(out["slides"]) == 2
    blocks = out["slides"][1]["blocks"]
    assert [b["type"] for b in blocks] == ["kpis", "cards"]
    assert "pipe-separated" not in str(out)
    assert "。" not in str(out)

    # Case B: overflowing page splits into two pages preserving all structured blocks
    monkeypatch.setattr(FR, "_page_overflows", lambda s, st: len(s.get("blocks") or []) > 1)
    out_split = FR.fit_dense(spec, raw_notes, "zh")
    assert len(out_split["slides"]) == 3
    assert [b["type"] for b in out_split["slides"][1]["blocks"]] == ["kpis"]
    assert [b["type"] for b in out_split["slides"][2]["blocks"]] == ["cards"]
    assert "（续）" in out_split["slides"][2]["title"]


def test_fix3_critic_and_page_flaws_fail_overlap_narrow_column_and_mixed_units():
    """Fix 3: governance must fail box/title/KPI overlap, narrow columns, and mixed-unit charts."""
    import io
    from pptx import Presentation
    from pptx.util import Inches
    from deck_engine.studio import page_flaws

    spec = {
        "meta": {"lang": "en"},
        "style": {"pack": "consult", "density": "normal"},
        "slides": [
            {
                "layout": "canvas",
                "title": "Q2 KPI summary",
                "source": "Finance",
                "boxes": [
                    {"id": "title", "role": "title", "x": 0.05, "y": 0.05, "w": 0.45, "h": 0.12, "text": "Q2 Revenue Growth"},
                    {"id": "badge", "role": "badge", "x": 0.35, "y": 0.06, "w": 0.20, "h": 0.10, "text": "On Track"},
                    {"id": "squish", "role": "body", "x": 0.85, "y": 0.25, "w": 0.04, "h": 0.30, "text": "Quarterly notes column"},
                ],
                "blocks": [
                    {
                        "type": "chart",
                        "kind": "bar",
                        "categories": ["Q1", "Q2"],
                        "series": [
                            {"name": "Margin (%)", "values": [3.8, 4.2]},
                            {"name": "Revenue ($k)", "values": [890, 940]},
                        ],
                    }
                ],
            }
        ],
    }
    info = {
        "style": {"pack": "consult", "density": "normal"},
        "coverage_target": 0.45,
        "slides": [
            {"i": 0, "layout": "canvas", "family": "dashboard", "title": "Q2 KPI summary", "blocks": []},
        ],
    }
    measured = [
        {"issues": [], "metrics": {"title_lines": 1, "coverage": 0.6, "min_font": 18, "min_prose": 18, "empty_square_px": 0, "text_rects": []}},
    ]
    rep = critic.review(info, measured, [], spec)
    fail_rules = {iss["rule"] for iss in rep["slides"][0]["issues"] if iss["severity"] == "fail"}
    assert rep["ok"] is False
    assert "box_overlap" in fail_rules
    assert "narrow_column" in fail_rules
    assert "mixed_chart_units" in fail_rules

    # PPTX-level page_flaws must also catch overlapping text boxes and narrow columns
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    tb1 = sl.shapes.add_textbox(Inches(1.0), Inches(1.0), Inches(4.0), Inches(1.0))
    tb1.text_frame.text = "88 RMB Ticket"
    tb2 = sl.shapes.add_textbox(Inches(2.5), Inches(1.1), Inches(3.5), Inches(1.0))
    tb2.text_frame.text = "Early bird discount details"
    tb3 = sl.shapes.add_textbox(Inches(11.5), Inches(2.0), Inches(0.5), Inches(2.0))
    tb3.text_frame.text = "Squished narrow column text"
    buf = io.BytesIO()
    prs.save(buf)
    found = page_flaws.flaws(buf.getvalue())
    kinds = {f["kind"] for f in found}
    assert "overlap" in kinds
    assert "narrow_col" in kinds


def test_fix4_deck_budget_and_plan_only_single_write():
    """Fix 4: DeckBudget enforces call/time caps and pagewise.write(plan_only=True) plans in 1 call."""
    import time
    import pytest
    from deck_engine.studio import pagewise
    from deck_engine.studio.work import desk

    record = [{"for": "x"}] * 20
    budget = desk.DeckBudget(record, time.time(), max_calls=20, max_seconds=180.0)
    assert budget.exhausted() is True
    with pytest.raises(desk.BudgetExceeded):
        budget.check("slide")

    old_budget = desk.DeckBudget([], time.time() - 200.0, max_calls=20, max_seconds=180.0)
    assert old_budget.exhausted() is True
    with pytest.raises(desk.BudgetExceeded):
        old_budget.check("slide")

    # pagewise.write with plan_only=True must make only 1 model call (PLAN) and skip per-page write calls
    calls = []

    def fake_ask(system, prompt, need, images=None):
        calls.append(need)
        return {
            "title": "Q2 Operations Plan",
            "pages": [
                {"title": "Throughput rose 24%", "chapter": "Ops", "shows": ["chart"], "facts": ["F1"]},
                {"title": "Lead time dropped to 30 days", "chapter": "Delivery", "shows": ["table"], "facts": ["F2"]},
            ],
        }

    facts = [
        {"id": "F1", "type": "data", "text": "Throughput rose 24% to 1200 units in Q2.", "when": "2027 Q2", "src": ["R1"]},
        {"id": "F2", "type": "data", "text": "Average lead time dropped from 45 days to 30 days.", "when": "2027 Q2", "src": ["R2"]},
    ]
    out = pagewise.write(
        [("notes.txt", "Throughput rose 24% to 1200 units in Q2. Average lead time dropped from 45 days to 30 days.")],
        [],
        "Q2 operations plan",
        fake_ask,
        lang="en",
        facts=facts,
        style={"pack": "consult"},
        plan_only=True,
    )
    assert calls == ["pages"]
    assert len(out["pages"]) == 2
    assert all(pg["blocks"] for pg in out["pages"])


def test_fix5_attached_reference_pptx_auto_binds_as_sample(tmp_path):
    """Fix 5: an attached reference .pptx must auto-bind as b['sample'] with way='same'."""
    from deck_engine.studio.work import brief as B

    files = [
        {"id": "f1", "name": "client_notes.txt", "head": "Q3 revenue rose 18%"},
        {"id": "f2", "name": "board_reference.pptx", "head": "Template slide 1"},
    ]
    got = B.rules("Create a deck following the attached reference slides from client_notes.txt", files, [], tmp_path)
    assert got["make"] == "deck"
    assert got["way"] == "same"
    assert got["sample"] == "f2"

    # Even without 'reference' in filename, a single attached .pptx with 'use my slides' binds automatically
    files2 = [
        {"id": "f1", "name": "notes.txt", "head": "Q3 revenue rose 18%"},
        {"id": "f3", "name": "navy_deck.pptx", "head": "Cover"},
    ]
    got2 = B.rules("Make a deck using this pptx style", files2, [], tmp_path)
    assert got2["way"] == "same"
    assert got2["sample"] == "f3"


def test_fix6_user_photos_go_on_cover_first_and_wrong_lang_kb_images_blocked(tmp_path):
    """Fix 6: user uploads take priority (cover included), and Chinese KB images are blocked on English decks."""
    from deck_engine.studio.work import front as FR

    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    spec = {
        "meta": {"lang": "en", "title": "Drone Launch"},
        "style": {"pack": "consult"},
        "slides": [
            {"layout": "cover", "title": "AeroX Drone Launch", "image": {"src": "assets/中文架构图.jpg", "alt": "架构图"}},
            {
                "layout": "canvas",
                "title": "Flight endurance",
                "ref": "kb+/zh_slide_01",
                "boxes": [
                    {"id": "t1", "role": "title", "x": 0.05, "y": 0.05, "w": 0.5, "h": 0.1, "text": "Flight endurance"},
                    {"id": "kbpic", "role": "picture", "x": 0.6, "y": 0.2, "w": 0.3, "h": 0.5, "image": {"src": "assets/zh_diagram.jpg", "alt": "华为架构图"}},
                ],
            },
        ],
    }
    after_own = FR.place_own_pictures(spec, [("drone.png", png_bytes, "AeroX carbon fiber drone")])
    assert after_own["slides"][0]["image"]["licence"] == "own"
    assert after_own["slides"][0]["image"]["src"].startswith("data:image/png;base64,")

    after_photos = FR.place_photos(after_own, "Launch deck with photos", tmp_path, has_own=True)
    # User cover photo stays intact
    assert after_photos["slides"][0]["image"]["licence"] == "own"
    # Chinese KB diagram box on English slide 2 is stripped
    s2_pics = [b for b in after_photos["slides"][1]["boxes"] if b.get("image")]
    assert s2_pics == []


def test_fix7_expressive_skips_kb_first_and_poster_routes_cleanly(monkeypatch):
    """Fix 7: expressive decks skip corporate _kb_first and use editorial/poster style; poster-only routes to lanes.poster."""
    from deck_engine.studio.learnkit.variety import is_expressive
    from deck_engine.studio import pagewise

    assert is_expressive("做一张极具设计感的海报风格主题展示胶片：2027 未来城市咖啡烘焙节") is True
    assert is_expressive("Q2 quarterly operations report") is False

    seen_prompts = []

    def fake_ask(system, prompt, need, images=None):
        seen_prompts.append((need, system))
        if need == "pages":
            return {"title": "Coffee Festival", "pages": [{"title": "Specialty roasters gather at West Bund", "shows": ["cards"], "facts": ["F1"]}]}
        return {
            "title": "Specialty roasters gather at West Bund",
            "blocks": [{"type": "cards", "items": [{"title": "Specialty Roasters", "text": "Direct-trade beans at West Bund Art Center"}, {"title": "Weekend Market", "text": "Handcrafted coffee and artisan ceramics"}], "src": ["F1"]}],
        }

    facts = [{"id": "F1", "type": "info", "text": "42 independent coffee roasters from 12 origins at West Bund Art Center.", "when": "2027-05-16", "src": ["R1"]}]
    out = pagewise.write(
        [("festival.txt", "42 independent coffee roasters from 12 origins at West Bund Art Center.")],
        [],
        "Create an expressive poster-style deck for 2027 Coffee Festival",
        fake_ask,
        lang="en",
        facts=facts,
        style={"pack": "editorial", "expressive": True, "density": "airy"},
        rounds=0,
    )
    assert out["spec"]["style"]["pack"] == "editorial"
    block_sys = [sys_txt for need, sys_txt in seen_prompts if need == "blocks"]
    assert block_sys and "Expressive / poster-style presentation" in block_sys[0]


def test_fix8_brand_neutral_default_packs_and_huawei_opt_in():
    """Fix 8: non-Huawei requests draw brand-neutral packs; Huawei dense/detailed plans keep hw-report."""
    from deck_engine.studio import suite as SU

    assert len(SU.NEUTRAL_PACKS) >= 2
    neutral_draw = SU.draw(4, seed=42, request="Q2 customer proposal for logistics SaaS")
    assert len(neutral_draw) == 4
    assert all(x["style"]["pack"] in SU.NEUTRAL_PACKS for x in neutral_draw)
    assert all(x["accent"] != SU.RED for x in neutral_draw)
    from deck_engine import schema
    for p in SU.NEUTRAL_PACKS:
        errs = schema.validate({"kind": "deck", "style": {"pack": p}, "slides": [{"layout": "cover", "title": "Test"}]})
        assert not errs, f"{p} failed deck schema validation: {errs}"

    hw_dense = SU.draw(2, seed=42, request="华为密排详细工作计划汇报")
    assert hw_dense[0]["style"]["pack"] == "hw-report"
    assert hw_dense[0]["accent"] == SU.RED
