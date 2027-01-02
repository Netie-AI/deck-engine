"""Regression tests for the 8 ranked Deck Studio live-run fixes."""
from __future__ import annotations

import json

from deck_engine import critic


def test_fix1_critic_handles_none_blocks_and_never_aborts():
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

    broken = {k: v for k, v in info.items() if k != "coverage_target"}
    fallback = critic.review(broken, measured, [], spec)
    assert fallback["ok"] is False
    assert fallback["unreviewed"] is True
    assert fallback["score"] == 0.0
    assert fallback["fails"] >= 1
    assert any(x["rule"] == "critic_error" and x["severity"] == "fail" for x in fallback["deck_issues"])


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


def _review_inputs(spec):
    slides = []
    measured = []
    for i, sl in enumerate(spec["slides"]):
        slides.append({"i": i, "layout": sl.get("layout", "cards"), "family": "grid", "title": sl.get("title", ""), "blocks": sl.get("blocks") or []})
        measured.append({"issues": [], "metrics": {"title_lines": 1, "coverage": 0.6, "min_font": 18, "min_prose": 18, "empty_square_px": 0, "text_rects": []}})
    info = {"style": spec.get("style") or {"pack": "consult"}, "coverage_target": 0.45, "slides": slides}
    return info, measured


def test_opacity_text_that_is_not_a_number_does_not_skip_review():
    """A bad opacity string must not crash the critic into an unreviewed pass."""
    spec = {
        "meta": {"lang": "en"},
        "style": {"pack": "consult", "density": "normal"},
        "slides": [{
            "layout": "canvas",
            "title": "Overlap check",
            "boxes": [
                {"id": "a", "role": "body", "x": 0.1, "y": 0.2, "w": 0.3, "h": 0.2, "text": "Quarterly revenue grew", "opacity": "80%"},
                {"id": "b", "role": "body", "x": 0.15, "y": 0.22, "w": 0.3, "h": 0.2, "text": "Margin fell in the quarter"},
            ],
        }],
    }
    info, measured = _review_inputs(spec)
    rep = critic.review(info, measured, [], spec)
    assert rep.get("unreviewed") is not True
    assert not any(i.get("rule") == "critic_error" for i in rep.get("deck_issues") or [])


def test_text_inside_another_text_box_fails_overlap():
    spec = {
        "meta": {"lang": "en"},
        "style": {"pack": "consult", "density": "normal"},
        "slides": [{
            "layout": "canvas",
            "title": "Nested text",
            "boxes": [
                {"id": "outer", "role": "body", "x": 0.10, "y": 0.20, "w": 0.50, "h": 0.40, "text": "Outer paragraph covering the card"},
                {"id": "inner", "role": "body", "x": 0.18, "y": 0.28, "w": 0.20, "h": 0.12, "text": "Inner sentence printed on top"},
            ],
        }],
    }
    info, measured = _review_inputs(spec)
    rep = critic.review(info, measured, [], spec)
    assert any(i.get("rule") == "box_overlap" and i.get("severity") == "fail" for i in rep["slides"][0]["issues"])


def test_truncated_card_title_repeated_in_body_fails_governance():
    import io
    from pptx import Presentation
    from pptx.util import Inches
    from deck_engine.studio import page_flaws

    spec = {
        "meta": {"lang": "zh"},
        "style": {"pack": "minimal-light", "density": "dense"},
        "slides": [{
            "layout": "stack",
            "title": "苏州、宁波已全面投产",
            "blocks": [{
                "type": "cards",
                "items": [{
                    "title": "苏州一号仓面积4.8万㎡，已全面投产，日均单量52,000单，差错率0.",
                    "text": "苏州一号仓面积4.8万㎡，已全面投产，日均单量52,000单，差错率0.09%，单件成本1.72元。",
                }],
            }],
        }],
    }
    info, measured = _review_inputs(spec)
    rep = critic.review(info, measured, [], spec)
    assert any(i.get("rule") == "repeated_card_text" and i.get("severity") == "fail" for i in rep["slides"][0]["issues"])
    assert rep["ok"] is False

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    top = sl.shapes.add_textbox(Inches(0.8), Inches(2.2), Inches(2.8), Inches(1.4))
    top.text_frame.text = "The safety system includes automatic"
    body = sl.shapes.add_textbox(Inches(0.8), Inches(3.8), Inches(2.8), Inches(1.8))
    body.text_frame.text = "The safety system includes automatic obstacle halt within 0.4s and geofenced aisle corridors."
    buf = io.BytesIO()
    prs.save(buf)
    kinds = {f["kind"] for f in page_flaws.flaws(buf.getvalue())}
    assert "repeated_card_text" in kinds


def test_fit_dense_still_checks_below_floor():
    from deck_engine.studio.work import front as FR
    from deck_engine.studio import dense_mode

    spec = {
        "style": {"pack": "hw-report", "density": "dense"},
        "slides": [
            {"layout": "cover", "title": "季度汇报"},
            {"layout": "stack", "title": "进展", "blocks": [{"type": "cards", "items": [{"title": "上线", "text": "已完成"}]}]},
        ],
    }
    assert dense_mode.below_floor(spec["slides"][1], "zh")
    notes = "\n".join(f"仓库{i}已经完成上线验收，日均处理订单保持稳定，差错率和单件成本都比上季度下降，现场复核记录已经归档。" for i in range(1, 16))
    out = FR.fit_dense(spec, notes, "zh")
    body = out["slides"][1]
    assert not dense_mode.below_floor(body, "zh")
    assert "|" not in str(body)


def test_bare_reference_word_does_not_bind_same_format(tmp_path):
    from deck_engine.studio.work import brief as B

    files = [{"id": "f1", "name": "notes.txt", "head": "Q3 revenue rose 18%"}]
    got = B.rules("参考资料如下，请做一份工作汇报胶片", files, [], tmp_path)
    assert got["way"] == "new"
    assert not B.SAME.search("仅供参考")
    assert B.SAME.search("参考这个模板")


def test_english_kb_image_under_assets_is_kept_on_english_deck(tmp_path):
    from deck_engine.studio.work import front as FR

    spec = {
        "meta": {"lang": "en", "title": "Drone Launch"},
        "style": {"pack": "minimal-light"},
        "slides": [{
            "layout": "canvas",
            "title": "Flight endurance",
            "ref": "kb+/seed/english",
            "boxes": [
                {"id": "pic", "role": "picture", "x": 0.6, "y": 0.2, "w": 0.3, "h": 0.5, "image": {"src": "assets/drone_photo.jpg", "alt": "warehouse drone"}},
            ],
        }],
    }
    kept = FR._strip_wrong_lang_images(spec)
    pics = [b for b in kept["slides"][0].get("boxes") or [] if b.get("image")]
    assert len(pics) == 1
    assert pics[0]["image"]["src"] == "assets/drone_photo.jpg"
    zh = {
        "meta": {"lang": "en"},
        "slides": [{
            "layout": "canvas",
            "title": "Flight endurance",
            "ref": "kb+/seed/zh",
            "boxes": [{"id": "kbpic", "role": "picture", "image": {"src": "assets/zh_diagram.jpg", "alt": "仓储架构图"}}],
        }],
    }
    stripped = FR._strip_wrong_lang_images(zh)
    assert [b for b in stripped["slides"][0].get("boxes") or [] if b.get("image")] == []


def test_suite_design_prompt_does_not_default_to_huawei_red():
    from deck_engine.studio import suite as SU

    assert "house red" not in SU.DESIGN
    assert '"pack": "huawei-red"' not in SU.DESIGN
    assert "huawei-red" not in SU.DESIGN.split("JSON only:")[-1]


def test_plan_only_stub_is_replaced_with_full_facts():
    from deck_engine.studio.work import desk

    facts = [
        {"id": "F1", "type": "data", "text": "Throughput rose 24% to 1200 units in Q2 after the new pick path opened.", "when": "", "src": ["R1"]},
    ]
    stub = {
        "title": "Throughput rose 24%",
        "message": "",
        "takeaway": "",
        "plan_stub": True,
        "facts": ["F1"],
        "blocks": [{"type": "cards", "items": [{"title": facts[0]["text"][:36], "text": facts[0]["text"][:140]}]}],
    }
    written = {
        "title": "Throughput rose 24%",
        "message": "The pick path opened in April.",
        "plan_stub": True,
        "own": {"boxes": []},
        "ref": "kb+/seed/x",
        "facts": ["F1"],
        "blocks": [{"type": "cards", "items": [{"title": "Pick path", "text": "Opened in April"}]}],
    }
    out, changed = desk.fill_plan_stubs([stub, written], facts)
    assert changed is True
    assert out[0]["plan_stub"] is False
    assert facts[0]["text"] in str(out[0]["blocks"])
    assert out[0]["message"]
    assert out[1]["blocks"][0]["items"][0]["title"] == "Pick path"


def test_lift_page_does_not_title_a_card_with_a_cut_copy_of_its_sentence():
    from deck_engine.studio import dense_mode
    from deck_engine.critic import _truncated_repeat

    slide = {
        "layout": "stack",
        "title": "进展",
        "blocks": [{"type": "diagram", "diagram": "mindmap", "center": "计划", "branches": [{"label": "点检", "items": ["每周"]}]}],
    }
    notes = "\n".join(
        f"液压点检改成每周一次，张示例负责，3 月 {i} 日前完成规程并记录泄漏点。"
        for i in range(1, 16)
    )
    lifted = dense_mode.lift_page(slide, notes, "zh")
    bad = []
    for b in lifted.get("blocks") or []:
        for it in b.get("items") or []:
            if isinstance(it, dict) and _truncated_repeat(it.get("title") or "", it.get("text") or ""):
                bad.append(it)
    assert not bad, bad
    assert not dense_mode.below_floor(lifted, "zh")


def test_fit_dense_uses_compact_prose_when_lifted_cards_overflow(monkeypatch):
    from deck_engine.studio import dense_mode
    from deck_engine.studio.work import front as FR

    kpi = {"type": "kpis", "items": [{"label": "订单", "value": "1240"}]}
    canvas = {"layout": "canvas", "title": "画布", "boxes": [{"text": "画布"}], "blocks": [kpi]}
    spec = {"style": {"pack": "minimal-light", "density": "dense"}, "slides": [
        {"layout": "cover", "title": "季度汇报"},
        {"layout": "panels", "title": "进展", "blocks": [kpi]},
        canvas,
    ]}
    notes = chr(10).join(
        f"- {i}. 仓库{i}已经完成上线验收，张示例负责记录现场复核结果，差错率和单件成本都保持稳定。"
        for i in range(1, 25)
    ) + chr(10) + "区域 | 数字 | 不应出现的表格原行"

    def overflows(slide, style=None):
        if slide.get("layout") == "cover":
            return False
        # Both canvas and the original dense lift overflow; only prose fallback on a normal page fits.
        return slide.get("layout") == "canvas" or any(
            b.get("type") == "cards" for b in slide.get("blocks") or []
        )

    monkeypatch.setattr(FR, "_page_overflows", overflows)
    monkeypatch.setattr(FR, "settle_spec", lambda sp, originals=None: sp)
    out = FR.fit_dense(spec, notes, "zh")
    assert len(out["slides"]) == 3
    body = out["slides"][1]
    assert not dense_mode.below_floor(body, "zh")
    assert body["blocks"][0] == kpi
    added = body["blocks"][1]
    assert added["type"] == "text"
    assert "张示例负责" in added["text"]
    assert "|" not in added["text"] and "不应出现" not in str(out)
    assert "- 1." not in added["text"]
    assert out["slides"][2] == canvas

    monkeypatch.setattr(FR, "_page_overflows", lambda slide, style=None: slide.get("layout") != "cover" and len(slide.get("blocks") or []) > 1)
    unchanged = FR.fit_dense({"slides": [spec["slides"][0], spec["slides"][1]]}, notes, "zh")
    assert unchanged["slides"][1] == spec["slides"][1]


def test_lift_page_digit_leading_lines_have_no_repeated_titles():
    from deck_engine.studio import dense_mode

    slide = {"layout": "stack", "title": "进展", "blocks": []}
    notes = chr(10).join(f"{i}月开始执行新的仓储验收规程，现场人员逐项记录结果。" for i in range(1, 5))
    lifted = dense_mode.lift_page(slide, notes, "zh")
    cards = [it for b in lifted["blocks"] if b.get("type") == "cards" for it in b["items"]]
    assert len(cards) == 4
    assert all(set(it) == {"text"} for it in cards)


def test_fitted_pages_keep_a_dense_continuation_slide():
    from deck_engine.studio.work import desk

    pages = [
        {"title": "货损率", "blocks": [{"type": "table", "rows": []}, {"type": "diagram"}], "k": 1},
        {"title": "客户数", "blocks": [{"type": "kpis", "items": []}], "k": 2},
    ]
    spec = {"slides": [
        {"layout": "cover", "title": "封面"},
        {"layout": "agenda", "title": "目录"},
        {"layout": "stack", "title": "货损率", "blocks": [{"type": "table", "rows": []}]},
        {"layout": "columns", "title": "货损率（续）", "blocks": [{"type": "diagram"}]},
        {"layout": "columns", "title": "客户数", "blocks": [{"type": "kpis", "items": []}]},
    ]}
    got = desk._fitted_pages(pages, spec)
    assert [p["title"] for p in got] == ["货损率", "货损率（续）", "客户数"]
    assert got[0]["own"]["layout"] == "stack"
    assert got[1]["own"]["layout"] == "columns"
    assert got[1]["blocks"] == [{"type": "diagram"}]


def test_restyle_refits_a_saved_stack_page_that_already_overflows():
    import json
    from deck_engine.studio.work import desk

    page = json.loads('{"title": "货损率0.42%，2025年0.71%", "subtitle": "虚构示例", "message": "-货损率0.42%，2025年0.71%", "blocks": [{"type": "table", "columns": [{"width": 0.8, "key": "c0", "label": "事项"}, {"width": 2.2, "key": "c1", "label": "数字"}, {"width": 1, "key": "c2", "label": "目标"}, {"width": 1.3, "key": "c3", "label": "说明"}, {"width": 1.8, "key": "c4", "label": "列5"}], "rows": [{"c0": "准时交付率94.2%", "c1": 94.2, "c2": 89.5, "c3": "准时交付率", "c4": ""}, {"c0": "货损率0.42%", "c1": 0.42, "c2": 0.71, "c3": "货损率", "c4": ""}, {"c0": "单票运输成本386元", "c1": 386, "c2": 412, "c3": "单票运输成本", "c4": ""}], "title": "货损率0.42%，2025年0.71%"}, {"type": "diagram", "diagram": "tree", "weight": 1.15, "title": "货损率0.42%，2025年0.71%", "root": {"label": "冷库利用率", "sub": "二、", "children": [{"label": "到货晚点|", "sub": "温控超标|52|28%", "children": [{"label": "装卸破损|", "sub": "智能调度平台"}, {"label": "区域经营例会：每周看时效、每月看毛利、每季看客户", "sub": "冷藏车640辆"}]}, {"label": "营业收入", "sub": "毛利率21.4%", "children": [{"label": "准时交付率", "sub": "货损率0.42%"}, {"label": "单票运输成本", "sub": "客户数1,260家"}]}, {"label": "冷库利用率", "sub": "二、", "accent": true, "children": [{"label": "到货晚点|71|38%", "sub": "温控超标|52|28%"}, {"label": "装卸破损|33|18%", "sub": "从17%降到11%", "accent": true}, {"label": "区域经营例会：每周看时效", "sub": "冷藏车640辆", "accent": true}]}, {"label": "营业收入", "sub": "毛利率21.4%", "children": [{"label": "准时交付率", "sub": "货损率0.42%"}]}, {"label": "单票运输成本", "sub": "客户数1,260家", "children": [{"label": "冷库利用率", "sub": "二、"}, {"label": "到货晚点|", "sub": "温控超标|52|28%"}]}]}}], "takeaway": "-单票运输成本386元，2025年412元", "notes": "", "chapter": "风险", "facts": ["H7", "H8"], "k": 971, "how": "", "text_scale": 1.02, "own": {"kicker": "风险", "layout": "stack"}, "front": {"id": "0e86c31bab", "kind": "form"}}')
    g = {"style": json.loads('{"pack": "minimal-light", "stage": "mast", "cover": "page:bleed", "title_style": "bar", "card": "outline", "msg_style": "line", "bg_tone": "warm", "callout_style": "note", "chart_style": "", "brand": {"accent": "#37424F"}, "suite": {"zh": "石墨灰 · 天幕", "en": "Slate, curtain"}, "density": "dense"}'), "lang": "zh", "source": "资料来源：冷链季报", "seed": 968,
         "plan": {"title": "做一份密排汇报", "subtitle": "虚构示例", "meta": [{"label": "单位", "value": "示例"}]}}
    assert desk._bad_slides(desk._rebuilt([page], g))
    got = desk._refit_pages([page], g)
    assert got
    assert not desk._bad_slides(desk._rebuilt(got, g))


def test_dense_forms_visit_every_page_before_retrying(monkeypatch):
    from deck_engine.studio.work import desk, front

    pages = [{"title": f"青禾图书馆第{i + 1}馆", "message": "青禾图书馆每周开放阅览室。",
              "blocks": [{"type": "text", "text": "青禾图书馆每周开放阅览室。"}], "k": i + 1} for i in range(3)]
    forms = [{"id": f"form-{i}", "slide": {"layout": "stack", "blocks": []}} for i in range(6)]
    calls = []

    def fake_write(f, notes, ask, **k):
        title = k["brief"]
        if len(calls) >= 3:
            raise desk.BudgetExceeded("invented budget exhausted")
        calls.append((title, f["id"], k["rounds"]))
        text = "码头吊车正在维修。" if "第3馆" not in title else "青禾图书馆每周开放阅览室，借阅记录保持稳定。"
        return {"layout": "stack", "title": title, "blocks": [{"type": "text", "text": text}]}, []

    monkeypatch.setenv("DECK_STUDIO_PARALLEL", "1")
    monkeypatch.setattr(front.formbank, "write", fake_write)
    monkeypatch.setattr(front.formbank, "pick", lambda *a, **k: forms)
    monkeypatch.setattr(front.formbank, "fits", lambda *a, **k: True)
    monkeypatch.setattr(front, "bank", lambda: forms)
    monkeypatch.setattr(front, "_page_overflows", lambda *a, **k: False)
    out, info = front.dress_written(pages, "青禾图书馆每周开放阅览室。", lambda *a, **k: {}, 7, "zh",
                                    style={"density": "dense"})
    assert [c[0] for c in calls] == [p["title"] for p in pages]
    assert info["fills"] and (out[2].get("front") or {}).get("kind") == "form"
    assert info["fallbacks"] == [0, 1]


def test_dense_form_moves_to_a_fitting_layout_without_another_call(monkeypatch):
    from deck_engine.studio.work import front

    text = "青禾图书馆每周开放阅览室，借阅记录保持稳定。"
    page = {"title": "青禾图书馆", "message": text, "blocks": [{"type": "text", "text": text}], "k": 1}
    blocks = [{"type": "text", "text": text}, {"type": "cards", "items": [{"text": text}]}]
    form = {"id": "library-form", "slide": {"layout": "dashboard", "blocks": []}}
    calls = []

    def fake_write(f, notes, ask, **k):
        calls.append(f["id"])
        return {"layout": "dashboard", "title": page["title"], "blocks": blocks}, []

    monkeypatch.setattr(front.formbank, "write", fake_write)
    monkeypatch.setattr(front.formbank, "pick", lambda *a, **k: [form])
    monkeypatch.setattr(front.formbank, "fits", lambda *a, **k: True)
    monkeypatch.setattr(front, "bank", lambda: [form])
    monkeypatch.setattr(front, "fit_fill", lambda slide, style=None: slide)
    monkeypatch.setattr(front, "_page_overflows", lambda slide, style=None: slide.get("layout") == "dashboard")
    out, info = front.dress_written([page], text, lambda *a, **k: {}, 7, "zh", style={"density": "dense"})
    assert info["fills"] == ["library-form"] and calls == ["library-form"]
    assert out[0]["own"]["layout"] != "dashboard" and out[0]["blocks"] == blocks

    monkeypatch.setattr(front, "_page_overflows", lambda slide, style=None: True)
    out, info = front.dress_written([page], text, lambda *a, **k: {}, 7, "zh", style={"density": "dense"})
    assert not info["fills"] and out[0]["blocks"] == page["blocks"]


def test_form_keeps_first_answer_when_correction_reaches_budget(monkeypatch):
    from deck_engine.studio import authored
    from deck_engine.studio.work import desk

    form = {"layout": "stack", "title": "青禾图书馆", "blocks": [{"type": "text", "text": "每周开放阅览室。"}]}
    calls = []

    def ask(system, prompt):
        calls.append(prompt)
        if len(calls) > 1:
            raise desk.BudgetExceeded("invented budget exhausted")
        return form

    monkeypatch.setattr(authored, "check", lambda *a, **k: (dict(form), ["blocks[0].text: too long"]))
    slide, bad = authored.write(form, "每周开放阅览室。", ask, rounds=1)
    assert slide == form and bad and len(calls) == 2

def test_fit_dense_keeps_exact_repeated_rows_and_adds_source_prose(monkeypatch):
    from deck_engine.studio import dense_mode
    from deck_engine.studio.work import front as FR

    rows = [{"c0": f"青禾图书馆第{i}阅览室", "c1": i} for i in range(1, 5)]
    table = {"type": "table", "columns": [{"key": "c0", "label": "阅览室"}, {"key": "c1", "label": "桌数"}], "rows": rows + rows}
    kpi = {"type": "kpis", "items": [{"label": "借阅", "value": "124"}]}
    cover = {"layout": "canvas", "title": "青禾图书馆", "boxes": [{"role": "title", "text": "青禾图书馆"}]}
    spec = {"style": {"pack": "minimal-light", "density": "dense"}, "slides": [
        cover, {"layout": "columns", "title": "阅览室进展", "blocks": [kpi, table]},
    ]}
    notes = "\n".join(
        f"第{i}阅览室每周延长开放时间，李示例负责记录读者反馈并整理新增书籍。"
        for i in range(1, 30)
    )

    def overflows(slide, style=None):
        blocks = slide.get("blocks") or []
        return any(b.get("type") == "cards" for b in blocks) or (
            len(blocks) > 2 and any(b.get("type") == "table" and len(b["rows"]) > 4 for b in blocks)
        )

    monkeypatch.setattr(FR, "_page_overflows", overflows)
    monkeypatch.setattr(FR, "settle_spec", lambda sp, originals=None: sp)
    out = FR.fit_dense(spec, notes, "zh")
    assert out["slides"][0] == cover
    kept = [row for sl in out["slides"] for b in sl.get("blocks") or [] if b.get("type") == "table" for row in b["rows"]]
    assert kept == rows + rows
    prose = " ".join(str(b.get("text") or "") for sl in out["slides"] for b in sl.get("blocks") or [] if b.get("type") == "text")
    assert "李示例" in prose
    for sl in out["slides"][1:]:
        assert not dense_mode.below_floor(sl, "zh")
    assert len(table["rows"]) == 8


def test_source_prices_missing_from_the_deck_are_put_back():
    from deck_engine.studio.work import front as FR
    source = "早鸟票：47元。双人票：93元。三日票：126元。日期：2028年6月3日。"
    spec = {"slides": [
        {"layout": "canvas", "title": "示例节", "boxes": [{"role": "title", "text": "示例节"}]},
        {"layout": "columns", "title": "票务", "blocks": [{"type": "text", "text": "三档票可选，日期见海报。"}]},
    ]}
    assert set(FR.missing_facts(source, spec)) >= {"47", "93", "126"}
    out = FR.keep_source_facts(spec, source, "zh")
    assert FR.missing_facts(source, out) == []
    blob = json.dumps(out, ensure_ascii=False)
    assert "47" in blob and "93" in blob and "126" in blob


def test_repeated_source_passage_is_not_used_to_fill_a_dense_page():
    from deck_engine.studio.work import front as FR
    existing = "仓库日均处理1200单，准确率98.5%，用时36小时。"
    assert FR._repeats_passage("仓库日均处理1200单，准确率98.5%，用时36小时。", existing)
    assert not FR._repeats_passage("新开的分拣线把等待时间降到7秒，夜班增加3人。", existing)


def test_english_title_gets_its_subject_back_and_notes_stay_off_slides():
    from deck_engine.studio.work import front as FR
    spec = {"meta": {"lang": "en"}, "slides": [
        {"layout": "canvas", "title": "Northwind K2"},
        {"layout": "stack", "title": "halts for obstacles within 0.4 s",
         "message": "The Northwind K2 halts automatically for obstacles within 0.4s.",
         "blocks": [{"type": "text", "text": "Guards stay on。 (worked out: 4 / 2)"}]},
        {"layout": "stack", "kicker": "Review", "title": "Two claims need checking before the deck goes out",
         "blocks": [{"type": "text", "text": "internal"}]},
    ]}
    out = FR.restore_title_subjects(spec)
    out = FR.clean_slide_notes(out, "en")
    assert out["slides"][1]["title"].startswith("The Northwind K2 halts")
    blob = json.dumps(out, ensure_ascii=False)
    assert "worked out" not in blob
    assert "。" not in blob
    assert all("need checking" not in str(s.get("title") or "") for s in out["slides"])


def test_cover_title_panel_stops_before_the_uploaded_picture():
    from deck_engine.studio.work import front as FR
    boxes = [
        {"shape": "rect", "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0},
        {"shape": "rect", "x": 0.05729, "y": 0.17, "w": 0.52604, "h": 0.52, "fill": "#FFFFFF"},
        {"role": "picture", "x": 0.58, "y": 0.16, "w": 0.36, "h": 0.68},
        {"role": "title", "x": 0.088, "y": 0.28, "w": 0.45, "h": 0.3, "text": "Northwind K2"},
    ]
    FR._fit_cover_title(boxes, "Northwind K2")
    panel = boxes[1]
    assert float(panel["x"]) + float(panel["w"]) <= 0.56
    assert boxes[0]["w"] == 1.0


def test_each_page_gets_a_kb_attempt_before_retries_when_the_budget_stops(tmp_path, monkeypatch):
    from deck_engine.studio.work import desk, hand
    from deck_engine.studio.learnkit import catalog

    monkeypatch.setenv("DECK_STUDIO_PARALLEL", "1")
    natives = {}
    for ref in ("c1", "c2", "c3", "c4"):
        natives[ref] = {"layout": "auto", "title": "capacity", "moment": "kpi_dashboard", "bg": "", "item": ref,
                        "blocks": [{"type": "bullets", "items": ["one", "two", "three"]}]}
        catalog.save(tmp_path, {"ref": ref, "role": "chart", "topic": "capacity", "score": 80})
    monkeypatch.setattr(hand, "designs", lambda store: [
        {"ref": r, "moment": "kpi_dashboard", "native": natives[r], "polished": True, "bg": "", "item": r} for r in natives])
    monkeypatch.setattr(hand.engine, "preview",
                        lambda spec, shots=[]: {"report": {"ok": True, "fails": 0, "slides": [{"i": 0, "issues": []}]}})

    import time
    budget = desk.DeckBudget([], time.time(), max_calls=6, max_seconds=10_000)
    # Pretend earlier planning already used the calls before the reserved layout calls.
    budget.record.extend({"for": "slide"} for _ in range(3))
    order = []

    def ask(_sys, prompt, need):
        order.append((need, next((f"Capacity {i}" for i in range(3) if f"Capacity {i}" in prompt), "?")))
        budget.check(need)
        budget.record.append({"for": need})
        raise RuntimeError("design did not fit")

    pages = [{"layout": "auto", "title": f"Capacity {i}", "subtitle": "", "message": "", "takeaway": "",
              "shows": "chart", "k": i, "blocks": [{"type": "bullets", "items": ["one", "two", "three"]}]} for i in range(3)]
    hand.dress(pages, [0, 1, 2], 1, "Capacity", "en", {"pack": "consult", "seed": 1}, {},
               tmp_path, ask, None, lambda t: None)
    assert order, "KB layout was never attempted"
    assert all(n == "slide" for n, _ in order)
    first = [page for _, page in order[:3]]
    assert sorted(first) == ["Capacity 0", "Capacity 1", "Capacity 2"], order


def test_served_model_must_be_exactly_the_requested_full_name(monkeypatch):
    from deck_engine.studio import provider

    def answer(served):
        return lambda *a, **k: {"served_model": served, "choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(provider, "_send", answer("claude-sonnet-5-6"))
    got = provider._post("http://example.invalid", {}, {"model": "claude-sonnet-5-6"})
    assert got["served_model"] == "claude-sonnet-5-6"

    monkeypatch.setattr(provider, "_send", answer("claude-sonnet-5-6"))
    try:
        provider._post("http://example.invalid", {}, {"model": "claude-sonnet-5-5"})
    except provider.ProviderError as e:
        assert "claude-sonnet-5-5" in str(e) and "claude-sonnet-5-6" in str(e)
        assert e.retryable is False
    else:
        raise AssertionError("a 5-5 request served by 5-6 must fail")


def test_restored_facts_use_fitting_continuation_pages():
    from deck_engine.studio.work import desk, front

    pages = [
        {"title": "年度结果", "k": 1, "blocks": [{"type": "cards", "items": [{"title": "收入", "text": "收入为 12 万元", "icon": "info"}]}]},
        {"title": "年度结果（续）", "k": 1, "front": {"id": "example-form", "kind": "form"}, "ref": "seed/example", "blocks": [{"type": "cards", "items": [{"title": "客户", "text": "共有 34 家客户", "icon": "info"}]}]},
    ]
    spec = {"slides": [{"layout": "cover", "title": "示例报告"}, {"layout": "agenda", "title": "目录"},
                       *[{"layout": "stack", **p} for p in pages]]}
    rows = [f"| 示例配送区域{ch}本季度发货 | {401 + i} 件 | {501 + i} 件 |" for i, ch in enumerate("甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳")]
    source = chr(10).join(["请保留全部数字", *rows, rows[0]])
    got = front.keep_source_facts(spec, source, "zh")
    assert not front.missing_facts(source, got)
    assert len(got["slides"]) > len(spec["slides"])
    assert got["slides"][3]["blocks"] == spec["slides"][3]["blocks"]
    added = got["slides"][4:]
    blob = json.dumps(added, ensure_ascii=False)
    assert "|" not in blob
    assert blob.count("401") == 1
    assert all(len(b["items"]) <= 4 for s in added for b in s["blocks"])
    assert all(critic._spec_visuals(s)["total"] > 0 for s in added)
    saved = desk._fitted_pages(pages, got)
    assert [p["blocks"] for p in saved] == [s["blocks"] for s in got["slides"][2:]]
    assert [p["k"] for p in saved] == [1] * len(saved)
    assert saved[1]["front"] == pages[1]["front"]
    assert all(not p.get("front") and not p.get("ref") for p in saved[2:])


def test_restyle_refits_text_only_pages_and_continues_after_a_fixed_page(monkeypatch):
    from deck_engine.studio.work import desk, front

    def pg(title, text, **kw):
        return {"title": title, "subtitle": "", "message": "", "k": 1, "text_scale": 1.0,
                "blocks": [{"type": "text", "text": text}], "own": {"layout": "stack"}, **kw}

    held = pg("固定页面", "固定页面由用户保留", front={"id": "example", "kind": "form"})
    thin = pg("示例指标", "甲区完成了 314 件示例订单。")
    long_text = "".join(f"第{i + 1}项示例任务的完成比例为 {20 + i}.5%，由运营团队核对并记录。" for i in range(4))
    row = {"c0": "重复记录", "c1": "314"}
    overflow = pg("较长的示例页面", long_text * 3)
    overflow["blocks"].append({"type": "table", "columns": [{"key": "c0", "label": "记录"}, {"key": "c1", "label": "数量"}], "rows": [dict(row), dict(row)]})
    last = pg("最后一页", "乙区完成了 271 件示例订单。")
    g = {"style": {"pack": "minimal-light", "density": "dense"}, "lang": "zh", "source": "", "seed": 780,
         "plan": {"title": "示例报告", "subtitle": "", "meta": []}}

    monkeypatch.setattr(front, "_held_form", lambda s: bool(s.get("front")))

    def rebuilt(pages, _g):
        return {"slides": [{"layout": "cover", "title": "示例报告"},
                           *[{"layout": "stack", "title": p["title"], "blocks": p["blocks"], "front": p.get("front")} for p in pages]]}

    def bad(spec):
        return {i for i, s in enumerate(spec["slides"]) if i and
                (critic._spec_visuals(s)["total"] == 0 or len(json.dumps(s["blocks"], ensure_ascii=False)) > 500)}

    monkeypatch.setattr(desk, "_rebuilt", rebuilt)
    monkeypatch.setattr(desk, "_bad_slides", bad)
    pages = [held, thin, overflow, last]
    assert bad(rebuilt(pages, g)) == {1, 2, 3, 4}
    got = desk._refit_pages(pages, g)
    assert got[0] == held
    assert bad(rebuilt(got, g)) == {1}
    blob = json.dumps(got, ensure_ascii=False)
    assert "甲区完成了 314 件示例订单。" in blob and "乙区完成了 271 件示例订单。" in blob
    for i in range(4):
        assert f"{20 + i}.5%" in blob
    assert [r for p in got for b in p["blocks"] if b.get("type") == "table" for r in b["rows"]] == [row, row]

def test_source_notes_are_joined_with_line_breaks():
    import ast
    from pathlib import Path

    from deck_engine.studio.work import desk

    tree = ast.parse(Path(desk.__file__).read_text("utf-8"))
    made = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_made")
    literals = [n.value for n in ast.walk(made) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    assert chr(92) + "n" not in literals
    values = {n.targets[0].id: n.value for n in ast.walk(made) if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}
    notes = values["notes"]
    assert isinstance(notes, ast.Call) and isinstance(notes.func, ast.Attribute)
    assert isinstance(notes.func.value, ast.Constant) and notes.func.value.value == chr(10)
    source = values["source"]
    expr = ast.Expression(body=source)
    assert eval(compile(ast.fix_missing_locations(expr), "<source>", "eval"), {"b": {"request": "示例请求"}, "notes": "示例资料"}) == "示例请求" + chr(10) + "示例资料"
