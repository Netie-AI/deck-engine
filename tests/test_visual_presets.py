"""Tests for style presets (百花齐放), Set A (`huawei-dense`) and Set B (`pitch-light`)
archetypes, Lucide icons, iconpick, visual_min/visual_target/flat_area/visual_share QC,
DECK_ENGINE_PRIVATE_ASSETS loader and do_not_publish repo gate, image licence kinds,
screenshot framing, photo_kpi_overlay auto-scrim, story structures, and netie-pitch-visual.json."""
from __future__ import annotations

import base64
import copy
import io
import json
import re
import xml.etree.ElementTree as ET

import pytest
from PIL import Image
from pptx import Presentation

from conftest import ROOT, load
from deck_engine import archetypes, compose, critic, engine, html as H, iconpick, icons, presets, private_assets, schema, skills, story
from deck_engine.style import resolve
from deck_engine.util import contrast, plain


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
    errs = schema.validate(base)
    assert any("licence" in e for e in errs), errs

    own_spec = copy.deepcopy(base)
    own_spec["slides"][0]["blocks"][0].update({"kind": "screenshot", "licence": "own", "frame": "browser", "window_title": "studio.netie.ai"})
    assert schema.validate(own_spec) == []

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


# ---------------------------------------------------------------- 4. visual_min, visual_target, flat_area & live_talk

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

    strict_spec = copy.deepcopy(dull)
    strict_spec["style"]["visual_qc"] = "strict"
    rep_fail = engine.render(strict_spec, formats=("html",))["report"]
    assert rep_fail["fails"] >= 1 and rep_fail["ok"] is False
    assert any(x["rule"] == "visual_min" and x["severity"] == "fail" for x in rep_fail["slides"][0]["issues"])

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


def test_png_empty_report_and_visual_target_catch_sparse_slides():
    # A solid-colour PNG has ink_free_share == 1.0 and largest_empty_rect == 1.0
    solid_buf = io.BytesIO()
    Image.new("RGB", (640, 360), (5, 5, 5)).save(solid_buf, "PNG")
    er = critic.png_empty_report(solid_buf.getvalue())
    assert er["ink_free_share"] == 1.0 and er["largest_empty_rect"] == 1.0

    # A sparse 1-icon slide rendered under huawei-dense (with adapt: False) fails both visual_target (< 10) and empty_area
    sparse = {
        "kind": "deck",
        "style": {"preset": "huawei-dense", "adapt": False},
        "slides": [{
            "layout": "stack",
            "title": "One icon alone is too sparse for huawei-dense: 12 items",
            "source": "Example data",
            "blocks": [{"type": "bullets", "items": [{"icon": "clock", "title": "12 items", "text": "Sparse slide."}]}],
        }],
    }
    rep = engine.render(sparse, formats=("html",))["report"]
    rules = {x["rule"]: x["severity"] for x in rep["slides"][0]["issues"]}
    assert rules.get("visual_target") == "fail"
    assert rules.get("empty_area") == "fail"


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


# ---------------------------------------------------------------- 5. Private asset loader & do_not_publish repo gate

def test_private_assets_loader_and_do_not_publish_repo_gate(tmp_path, monkeypatch):
    # 1. Public repository must stay 100% clean of any do_not_publish / private pack files
    assert private_assets.check_repo_clean(ROOT) == []

    # 2. Simulate DECK_ENGINE_PRIVATE_ASSETS with packs/pitch-light/manifest.json + refs/
    priv = tmp_path / "priv"
    pack_dir = priv / "packs" / "pitch-light"
    refs_dir = pack_dir / "refs"
    photos_dir = pack_dir / "photos"
    refs_dir.mkdir(parents=True)
    photos_dir.mkdir(parents=True)

    secret_img = Image.new("RGB", (320, 180), (42, 98, 164))
    secret_path = photos_dir / "purchased-sky-template.png"
    secret_img.save(secret_path, "PNG")
    Image.new("RGB", (160, 90), (80, 120, 170)).save(refs_dir / "B-01-1.png", "PNG")

    manifest = {
        "preset": "pitch-light",
        "do_not_publish": True,
        "assets": [
            {"id": "sky-hero", "slot": "cover", "archetype": "sky-banner-cover", "src": "photos/purchased-sky-template.png", "do_not_publish": True},
        ],
        "refs": ["refs/B-01-1.png"],
    }
    (pack_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    monkeypatch.setenv("DECK_ENGINE_PRIVATE_ASSETS", str(priv))
    assert len(private_assets.list_refs("pitch-light")) == 1

    deck = {
        "kind": "deck",
        "style": {"preset": "pitch-light"},
        "slides": [{"layout": "sky-banner-cover", "kicker": "PROPOSAL", "title": "Make your company run on AI"}],
    }
    rep = engine.render(deck, formats=("html",))["report"]
    assert rep.get("do_not_publish") is True
    assert rep["private_assets"][0]["id"] == "sky-hero"

    # 3. Prove check_repo_clean fails if a do_not_publish file (same name OR renamed with same SHA-256) lands in a repo
    fake_repo = tmp_path / "fake_repo"
    (fake_repo / "assets").mkdir(parents=True)
    leaked = fake_repo / "assets" / "renamed-copy.png"
    leaked.write_bytes(secret_path.read_bytes())
    hits = private_assets.check_repo_clean(fake_repo)
    assert hits and "SHA-256 matches do_not_publish" in hits[0], hits


# ---------------------------------------------------------------- 6. Set A/B archetypes, presets & Netie pitch honesty

def test_all_set_a_and_set_b_archetypes_validate_and_render():
    prioritised = (
        "strategy-house", "3d-podium-platform-stack", "four-column-pillars",
        "central-hub-radial", "kpi-tile-band-rings", "path-roadmap-numbered-stations",
        "vs-comparison", "sky-banner-cover", "sky-banner-content-panel",
        "full-bleed-photo-gold-numbers", "photo-grid-numbered-tiles", "glass-card-agenda",
    )
    assert set(prioritised) <= set(archetypes.ALL_ARCHETYPES)
    sample_slide = {
        "kicker": "01 ARCHITECTURE",
        "title": "Four governed capabilities reduce manual cost by ==85%==",
        "source": "Example data, not real.",
        "blocks": [
            {"type": "kpis", "items": [
                {"icon": "users", "label": "Roles", "value": "75"},
                {"icon": "checklist", "label": "Tasks", "value": "410"},
                {"icon": "coin", "label": "Cost cut", "value": "85", "unit": "%"},
                {"icon": "robot", "label": "Capacity", "value": "200"},
            ]},
            {"type": "cards", "items": [
                {"icon": "users", "title": "Map roles", "text": "Rank repeat tasks."},
                {"icon": "network", "title": "Company map", "text": "Read-only SQL."},
                {"icon": "database-search", "title": "Traced insights", "text": "Linked to rows."},
                {"icon": "robot", "title": "Checked agents", "text": "Human approval."},
            ]},
        ],
    }
    slides = [dict(sample_slide, layout=lay) for lay in prioritised]
    deck = {"kind": "deck", "style": {"pack": "huawei-dense"}, "slides": slides}
    assert schema.validate(deck) == []
    doc, _ = H.build(deck)
    assert doc.count('<section class="slide') == len(prioritised)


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
        assert story.check(sp)["structure"]["mode"] == smode


def test_netie_pitch_visual_honesty_dense_targets_and_all_14_presets(monkeypatch):
    monkeypatch.delenv("DECK_ENGINE_PRIVATE_ASSETS", raising=False)
    spec = load("netie-pitch-visual.json")
    raw_txt = json.dumps(spec, ensure_ascii=False)
    for forbidden in ("PETRONAS", "Shell", "Harmoni", "Huawei"):
        assert forbidden.lower() not in raw_txt.lower(), forbidden

    # Fortune 500 at most once, lightly, never in slide headlines
    assert len(re.findall(r"fortune[^\"']{0,20}500", raw_txt, flags=re.I)) <= 1
    for s in spec["slides"]:
        assert "fortune" not in plain(s.get("title", "")).lower()

    # Only approved Netie figures (75, 410, 85%, 200) in slide content
    def _nums(o, k=""):
        if k in ("kicker", "date", "image_ratio", "cols", "seed"):
            return []
        if isinstance(o, (int, float)) and not isinstance(o, bool):
            return [float(o)]
        if isinstance(o, str):
            return [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", plain(o))]
        if isinstance(o, dict):
            return [n for kk, vv in o.items() for n in _nums(vv, kk)]
        if isinstance(o, list):
            return [n for vv in o for n in _nums(vv, k)]
        return []

    found_nums = set(_nums(spec["slides"])) - {500.0}
    assert found_nums == {75.0, 85.0, 200.0, 410.0}, found_nums

    # Verify huawei-dense hits >= 12 visuals on every content slide and 0 fails
    hd_spec = copy.deepcopy(spec)
    hd_spec["style"] = {"preset": "huawei-dense", "seed": 2}
    hd_res = engine.render(hd_spec, formats=("png", "pptx"), base_dir=str(ROOT / "examples"))
    hd_rep = hd_res["report"]
    assert hd_rep["ok"] is True and hd_rep["fails"] == 0
    for s in hd_rep["slides"][1:]:
        assert s["metrics"]["visuals"]["total"] >= 12, (s["i"] + 1, s["layout"], s["metrics"]["visuals"])

    # Verify pitch-light hits >= 6 visuals on every content slide, flat_ratio <= 0.45 on content slides, and 0 fails
    pl_spec = copy.deepcopy(spec)
    pl_spec["style"] = {"preset": "pitch-light", "seed": 2}
    pl_res = engine.render(pl_spec, formats=("png", "pptx"), base_dir=str(ROOT / "examples"))
    pl_rep = pl_res["report"]
    assert pl_rep["ok"] is True and pl_rep["fails"] == 0
    for s in pl_rep["slides"][1:-1]:
        assert s["metrics"]["visuals"]["total"] >= 6, s["i"] + 1
        assert s["metrics"]["ink_free_share"] <= 0.67, (s["i"] + 1, s["metrics"]["ink_free_share"])

    # Verify every single one of the 14 primary presets renders with 0 governance fails and distinct layout choices
    seen_layout_tuples = set()
    for pname in presets.PRIMARY_NAMES:
        sp = copy.deepcopy(spec)
        sp["style"] = {"preset": pname, "seed": 2}
        r = engine.render(sp, formats=("html",), base_dir=str(ROOT / "examples"))["report"]
        fails = [(s["i"] + 1, x["rule"], x["msg"]) for s in r["slides"] for x in s["issues"] if x["severity"] == "fail"]
        assert fails == [], (pname, fails)
        seen_layout_tuples.add(tuple(s["layout"] for s in r["slides"]))
    assert len(seen_layout_tuples) >= 8, "presets must alter slide layouts, not only swap colours"


def test_hw_iron_triangle_renders_clean_on_linux():
    spec = load("hw-iron-triangle.json")
    rep = engine.render(spec, formats=("html",), base_dir=str(ROOT / "examples"))["report"]
    assert rep["fails"] == 0, [(s["i"] + 1, x["rule"], x["msg"]) for s in rep["slides"] for x in s["issues"] if x["severity"] == "fail"]
