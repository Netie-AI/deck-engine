"""Tests for style presets (百花齐放), Lucide icons, iconpick, visual_min/visual_share,
image licence kinds, screenshot framing, photo_kpi_overlay auto-scrim, story structures,
and examples/netie-pitch-visual.json."""
from __future__ import annotations

import base64
import copy
import io
import json
import xml.etree.ElementTree as ET

import pytest
from PIL import Image
from pptx import Presentation

from conftest import ROOT, load
from deck_engine import compose, engine, html as H, iconpick, icons, layouts, presets, schema, skills, story
from deck_engine.style import resolve
from deck_engine.util import contrast


# ---------------------------------------------------------------- 1. Lucide icon set

def test_lucide_maps_every_house_icon_and_alias_and_falls_back_to_ring():
    assert icons.lucide_names() and len(icons.lucide_names()) >= 150
    for name in icons.NAMES:
        assert icons.has(name, icon_set="lucide"), f"house icon {name!r} missing from Lucide mapping"
        out = icons.svg(name, 28, "#14B8A6", 2.0, icon_set="lucide")
        assert icons.RING not in out or name == "circle", name
        root = ET.fromstring(out)
        assert root.get("data-x") == "pic" and root.get("viewBox") == "0 0 24 24"
    for alias, target in icons.ALIASES.items():
        assert icons.has(alias, icon_set="lucide"), f"alias {alias!r} -> {target!r} missing in Lucide"
    for unknown in ("not-a-real-icon", "", "   ", None):
        out = icons.svg(unknown, icon_set="lucide")
        assert icons.RING in out
        assert not icons.has(unknown, icon_set="lucide")
        ET.fromstring(out)


def test_icon_styles_soft_badge_and_bare():
    slide = {"layout": "icon_grid", "title": "Three steps lift throughput by 18%", "source": "Example data",
             "blocks": [{"type": "cards", "items": [
                 {"icon": "rocket", "title": "Launch", "text": "Pilot live in 4 weeks."},
                 {"icon": "shield-check", "title": "Govern", "text": "Read-only SQL checks."},
                 {"icon": "coin", "title": "Save", "text": "18% lower unit cost."}]}]}
    for istyle, marker in (("soft", "ico-tile"), ("badge", "ico-badge"), ("bare", "ico-bare")):
        doc, _ = H.build({"kind": "deck", "style": {"pack": "consulting-light", "icon_set": "lucide", "icon_style": istyle}, "slides": [slide]})
        assert marker in doc, istyle


# ---------------------------------------------------------------- 2. Deterministic iconpick (EN + ZH)

def test_iconpick_en_and_zh_deduplicates_never_overwrites_and_numbers_unmatched():
    spec = {
        "kind": "deck",
        "auto_icons": True,
        "slides": [
            {
                "layout": "icon_grid",
                "title": "Operations pain and Chinese review metrics",
                "blocks": [
                    {
                        "type": "cards",
                        "items": [
                            {"title": "Repeat manual work", "text": "Hours spent every week."},
                            {"title": "Scattered database files", "text": "Spreadsheets and SQL tables."},
                            {"icon": "star", "title": "Author chosen security", "text": "Must stay star."},
                            {"title": "Zyxwvut alpha", "text": "Obscure placeholder noun."},
                        ],
                    },
                    {
                        "type": "kpis",
                        "items": [
                            {"label": "大项目中标率", "value": "47%"},
                            {"label": "仓库补货缺口", "value": "190kg"},
                            {"label": "未解决告警", "value": "4"},
                        ],
                    },
                ],
            }
        ],
    }
    enriched, log = iconpick.apply(spec)
    cards = enriched["slides"][0]["blocks"][0]["items"]
    assert cards[0].get("icon") in ("cycle", "clock")
    assert cards[1].get("icon") in ("database", "document")
    assert cards[0]["icon"] != cards[1]["icon"]
    assert cards[2]["icon"] == "star", "author icon must never be overwritten"
    assert "icon" not in cards[3] and cards[3].get("num") == "04", "unmatched card gets numbered marker, not random icon"

    kpis = enriched["slides"][0]["blocks"][1]["items"]
    assert kpis[0].get("icon") == "trophy"
    assert kpis[1].get("icon") in ("warehouse", "box")
    assert kpis[2].get("icon") == "bell"
    assert len(log) == 5 and all({"slide", "item", "icon", "matched"} <= set(entry) for entry in log)
    assert "star" not in [e["icon"] for e in log]


# ---------------------------------------------------------------- 3. Image licences, kinds, framing & auto-scrim

def _data_png(rgb=(245, 245, 245), size=(64, 48)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", size, rgb).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def test_image_licence_rules_accept_own_and_ai_with_generator_and_refuse_missing():
    uri = _data_png()
    base = {"kind": "deck", "slides": [{"layout": "spotlight", "title": "Product view shows 4 rows", "source": "Example",
            "blocks": [{"type": "image", "src": uri}]}]}
    # Missing licence is refused
    errs = schema.validate(base)
    assert any("licence" in e for e in errs), errs

    # Screenshot with "own" licence passes
    own_spec = copy.deepcopy(base)
    own_spec["slides"][0]["blocks"][0].update({"kind": "screenshot", "licence": "own", "frame": "browser", "window_title": "studio.netie.ai"})
    assert schema.validate(own_spec) == []

    # AI image without generator is refused; with generator + prompt_note passes and records in report
    ai_bad = copy.deepcopy(base)
    ai_bad["slides"][0]["blocks"][0].update({"kind": "ai", "licence": "ai"})
    assert any("generator" in e for e in schema.validate(ai_bad))

    ai_ok = copy.deepcopy(base)
    ai_ok["slides"][0]["blocks"][0].update({"kind": "ai", "licence": "ai", "generator": "Gemini Imagen 3", "prompt_note": "Engineers at plant"})
    assert schema.validate(ai_ok) == []
    rep = engine.render(ai_ok, formats=("html",))["report"]
    assert any(im.get("kind") == "ai" and im.get("generator") == "Gemini Imagen 3" for im in rep.get("images", []))


def test_photo_kpi_overlay_adds_auto_scrim_on_bright_photo_and_passes_contrast():
    bright_photo = _data_png((250, 250, 245), (160, 90))
    spec = {
        "kind": "deck",
        "meta": {"title": "Overlay test", "lang": "en"},
        "style": {"preset": "dark-minimal-photo"},
        "slides": [{
            "layout": "photo_kpi_overlay",
            "kicker": "RESULTS",
            "title": "Four proof figures over a bright image: ==85%== lower cost",
            "source": "Example data, not real.",
            "image": {"src": bright_photo, "licence": "CC0", "kind": "photo"},
            "blocks": [{
                "type": "kpis",
                "items": [
                    {"icon": "users", "label": "Roles mapped", "value": "75"},
                    {"icon": "coin", "label": "Cost cut", "value": "85", "unit": "%"},
                ],
            }],
        }],
    }
    res = engine.render(spec, formats=("html", "pptx"))
    rep = res["report"]
    assert "auto-scrim" in res["files"]["deck.html"].decode("utf-8")
    contrast_issues = [x for s in rep["slides"] for x in s["issues"] if x["rule"] == "contrast"]
    assert contrast_issues == [], contrast_issues
    assert rep["fails"] == 0


# ---------------------------------------------------------------- 4. visual_min, visual_share & live_talk guard

def test_visual_min_flags_text_only_slide_and_passes_with_one_icon():
    dull = {
        "kind": "deck",
        "meta": {"title": "Dull test", "lang": "en"},
        "style": {"pack": "netie-dark"},
        "slides": [
            {"layout": "stack", "title": "Teams spend 12 hours a week on manual reporting", "source": "Example",
             "blocks": [{"type": "text", "text": "Paragraph only with no icon, chart, image or diagram."}]},
        ],
    }
    rep_warn = engine.render(dull, formats=("html",))["report"]
    vmin = [x for x in rep_warn["slides"][0]["issues"] if x["rule"] == "visual_min"]
    assert len(vmin) == 1 and vmin[0]["severity"] == "warn"
    notes = skills.repair_notes(rep_warn, spec=dull)
    assert any("(visual_min)" in line and ("icon" in line or "image" in line) for line in notes)

    # Strict mode promotes visual_min to fail
    strict_spec = copy.deepcopy(dull)
    strict_spec["style"]["visual_qc"] = "strict"
    rep_fail = engine.render(strict_spec, formats=("html",))["report"]
    assert rep_fail["fails"] >= 1 and rep_fail["ok"] is False
    assert any(x["rule"] == "visual_min" and x["severity"] == "fail" for x in rep_fail["slides"][0]["issues"])

    # Adding one icon satisfies visual_min even under strict visual_qc
    with_icon = {
        "kind": "deck",
        "meta": {"title": "With icon", "lang": "en"},
        "style": {"pack": "netie-dark", "visual_qc": "strict"},
        "slides": [
            {"layout": "stack", "title": "Teams save 12 hours a week with checked agents", "source": "Example",
             "blocks": [{"type": "bullets", "items": [{"icon": "clock", "title": "12 hours saved", "text": "Automated pack."}]}]},
        ],
    }
    rep_ok = engine.render(with_icon, formats=("html",))["report"]
    assert [x for x in rep_ok["slides"][0]["issues"] if x["rule"] == "visual_min"] == []


def test_takahashi_preset_requires_explicit_live_talk_flag():
    spec = {
        "kind": "deck",
        "style": {"preset": "takahashi"},
        "slides": [{"layout": "stack", "title": "Agents run checked", "blocks": [{"type": "text", "text": "One claim."}]}],
    }
    errs = schema.validate(spec)
    assert any("live_talk" in e for e in errs), errs
    spec["live_talk"] = True
    assert schema.validate(spec) == []
    rep = engine.render(spec, formats=("html",))["report"]
    assert rep.get("live_talk") is True
    assert [x for x in rep["slides"][0]["issues"] if x["rule"] == "visual_min"] == []


# ---------------------------------------------------------------- 5. Presets, story structures & Netie pitch

def test_all_presets_have_readable_contrast_and_story_structures_compose():
    for p in presets.list_presets(include_variants=True):
        if p.get("requires_live_talk"):
            continue
        st = resolve({"preset": p["name"]})
        assert contrast(st.c["ink"], st.c["paper"]) >= 4.5, p["name"]
        assert contrast(st.c["muted"], st.c["paper"]) >= 4.45, p["name"]
    ev = load("evidence-sales-zh.json")
    for smode in ("pyramid", "strategic-narrative", "classic-pitch"):
        sp, _ = compose.compose({**ev, "story": smode})
        assert schema.validate(sp) == []
        assert sp.get("auto_icons") is True
        assert sp["slides"][0].get("image", {}).get("art")
        st_check = story.check(sp)
        assert st_check["structure"]["mode"] == smode


def test_netie_pitch_visual_has_zero_fails_visuals_on_every_slide_and_renders_across_presets():
    spec = load("netie-pitch-visual.json")
    raw_txt = json.dumps(spec, ensure_ascii=False)
    for forbidden in ("PETRONAS", "Shell", "Harmoni", "Huawei"):
        assert forbidden.lower() not in raw_txt.lower(), forbidden

    res = engine.render(spec, formats=("html", "pptx"), base_dir=str(ROOT / "examples"))
    rep = res["report"]
    assert rep["ok"] is True and rep["fails"] == 0
    assert rep["visual_share"] == 1.0
    for s in rep["slides"]:
        assert s["metrics"]["visuals"]["total"] >= 1, s["i"]

    prs = Presentation(io.BytesIO(res["files"]["deck.pptx"]))
    assert len(prs.slides) == 7
    pics = sum(1 for sl in prs.slides for sh in sl.shapes if sh.shape_type == 13)
    assert pics == len(rep["pptx_fallbacks"])

    for pname in presets.PRIMARY_NAMES:
        sp = copy.deepcopy(spec)
        sp["style"] = {"preset": pname, "seed": 2}
        r = engine.render(sp, formats=("html",), base_dir=str(ROOT / "examples"))["report"]
        fails = [(s["i"] + 1, x["rule"], x["msg"]) for s in r["slides"] for x in s["issues"] if x["severity"] == "fail"]
        assert fails == [], (pname, fails)


def test_hw_iron_triangle_renders_clean_on_linux():
    spec = load("hw-iron-triangle.json")
    rep = engine.render(spec, formats=("html",), base_dir=str(ROOT / "examples"))["report"]
    assert rep["fails"] == 0, [(s["i"] + 1, x["rule"], x["msg"]) for s in rep["slides"] for x in s["issues"] if x["severity"] == "fail"]
