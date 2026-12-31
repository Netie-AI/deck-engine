"""Learning harness: catalog pick, ingest, sources, knowledge, variety, dense fit, portability.
Synthetic fixtures only. No company names, no network, no keys.
"""
from __future__ import annotations

import io
import json
import os
import sqlite3
import stat
import zipfile
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from deck_engine import util
from deck_engine.studio import kb_fill as K, pagewise
from deck_engine.studio.learnkit import catalog, feedback, fit, ingest, knowledge, pack, portable, variety
from deck_engine.studio.learnkit import hook as LK
from deck_engine.studio.work import hand, lanes, router
from media_engine import plaza

SRC = "Fictional example data, not real"


def _card(ref, role="chart", topic="capacity", usable=True, layout=None, original="North plant Q3", **k):
    return catalog.normalize({
        "ref": ref, "label": role, "role": role, "topic": topic, "context": "capacity review page",
        "usable": usable, "layout_fp": layout or ref,
        "slots": [{"id": "s0", "role": "title", "original": original, "hint": "the claim for this page"}],
        "quality": {"score": k.pop("score", 80), "issues": k.pop("issues", [])},
        **k,
    })


# --- 1. design catalog

def test_pick_ranks_by_topic_and_role_then_samples_with_seed():
    cards = [
        _card("a", "chart", "capacity north", score=90),
        _card("b", "chart", "capacity south", score=70),
        _card("c", "table", "capacity north", score=99),
        _card("d", "cover", "other", score=40),
    ]
    first = catalog.pick(cards, topic="capacity north", role="chart", seed=1)
    again = catalog.pick(cards, topic="capacity north", role="chart", seed=1)
    assert first and first["ref"] == again["ref"]
    pool = {catalog.pick(cards, topic="capacity north", role="chart", seed=s)["ref"] for s in range(20)}
    assert pool <= {"a", "b"}
    assert "d" not in pool
    assert catalog.score(cards[2], "capacity north", "chart") > 0


def test_unusable_skipped_and_layout_not_repeated():
    cards = [
        _card("bad", "chart", "x", usable=False, issues=["not_a_slide"]),
        _card("p1", "chart", "x", layout="grid-a"),
        _card("p2", "chart", "x", layout="grid-a"),
        _card("p3", "table", "x", layout="grid-b"),
        _card("p4", "flow", "x", layout="grid-c"),
    ]
    got = catalog.pick_pages(cards, [{"topic": "x", "role": "chart"}] * 3, seed=0)
    refs = [c["ref"] if c else None for c in got]
    fps = [c["layout_fp"] for c in got if c]
    assert "bad" not in refs
    assert len(set(fps)) == len(fps)


def test_original_wording_stays_until_pattern_confirmed(tmp_path):
    catalog.save(tmp_path, _card("r1", original="Keep this heading"))
    catalog.save(tmp_path, catalog.normalize({
        "ref": "r1", "role": "chart", "label": "chart",
        "slots": [{"id": "s0", "role": "title", "original": "Would overwrite", "hint": "new hint"}],
    }))
    got = catalog.load(tmp_path)[0]
    assert got["slots"][0]["original"] == "Keep this heading"
    assert got["slots"][0]["hint"] == "new hint"
    catalog.save(tmp_path, catalog.normalize({
        "ref": "r1", "role": "chart", "label": "chart",
        "slots": [{"id": "s0", "role": "title", "original": "Confirmed pattern",
                   "hint": "a one-line finding with one figure", "pattern_confirmed": True}],
    }))
    slot = catalog.load(tmp_path)[0]["slots"][0]
    assert slot["original"] == "Keep this heading"
    assert slot["hint"] == "a one-line finding with one figure"
    assert slot["pattern_confirmed"] is True


def test_from_page_uses_kb_label_geometry():
    page = {"elements": [
        {"kind": "text", "box": [80, 40, 1600, 80], "text": "North leads at 12.4", "size": 28},
        {"kind": "chart", "box": [80, 160, 900, 700], "text": ""},
        {"kind": "text", "box": [1020, 160, 800, 200], "text": "reading note"},
    ], "n": 1, "title": "North leads"}
    card = catalog.from_page(page, ref="upload/demo/p001", source="demo.pptx#1", topic="capacity")
    assert card["schema"] == catalog.SCHEMA and card["usable"] and card["slots"][0]["original"] == "North leads at 12.4"
    assert card["role"] in catalog.ROLES


# --- 2. learn from uploads

def test_ingest_extracts_and_offers_a_skill(tmp_path):
    extracted = {"lang": "en", "slides": [
        {"n": 1, "title": "Cover", "archetype": "cover",
         "elements": [{"kind": "text", "box": [100, 200, 1600, 120], "text": "Fictional review", "size": 40}]},
        {"n": 2, "title": "Capacity", "archetype": "chart",
         "elements": [{"kind": "chart", "box": [80, 160, 1700, 800], "text": ""},
                      {"kind": "text", "box": [80, 80, 1700, 60], "text": "12.4 units", "size": 18}]},
    ]}
    got = ingest.ingest(tmp_path, "sample.pptx", extracted=extracted, mode="same", topic="capacity",
                        project_type="delivery-review")
    assert got["pages"] == 2 and got["cards"] >= 1 and got["skill_offer"]["saved"] is False
    assert "Original wording stays" in got["skill_offer"]["text"]
    saved = ingest.save_skill(tmp_path, got["skill_offer"]["text"])
    assert saved["slug"] and saved["name"]
    assert catalog.load(tmp_path) and (tmp_path / "catalog" / "uploads" / got["id"] / "extract.json").is_file()


# --- 3. sources / memory.jsonl

def test_cjk_bigrams_and_equal_fits_rotate():
    a = _card("a", "chart", "城市交通规划", score=80)
    b = _card("b", "chart", "开源软件发布", score=80)
    assert catalog.score(a, "城市规划交通", "chart") > catalog.score(b, "城市规划交通", "chart")
    got = catalog.pick([a, b], topic="城市规划交通", role="chart", seed=1)
    assert got["ref"] == "a"
    equals = [_card(f"r{i}", "chart", "capacity", score=80) for i in range(30)]
    seen = {catalog.pick(equals, topic="capacity", role="chart", seed=s)["ref"] for s in range(40)}
    assert len(seen) > 8
    covers = [_card(f"k{i}", "cover", "other", score=99) for i in range(12)]
    charts = [_card(f"c{i}", "chart", "capacity", score=70) for i in range(3)]
    pool = {catalog.pick(covers + charts, topic="capacity", role="chart", seed=s)["ref"] for s in range(20)}
    assert pool <= {"c0", "c1", "c2"}


def test_source_questions_ask_then_reuse_memory(tmp_path):
    brief = {"lang": "en", "title": "capacity review",
             "figures": [{"title": "North plant Q3", "source": ""}]}
    q = knowledge.source_questions(brief)
    assert q and "North plant Q3" in q[0]["q"]
    assert not knowledge.source_questions({"lang": "en", "title": "capacity review"})
    knowledge.remember(tmp_path, "delivery-review", "capacity", q[0]["q"],
                       "From the monthly ops workbook (fictional)", "said")
    again = knowledge.source_questions(brief, knowledge.recall(tmp_path, "delivery-review", "capacity north"))
    assert again[0].get("from_memory") and again[0]["default"].startswith("From the monthly")
    other = knowledge.recall(tmp_path, "minutes", "capacity")
    assert other == []


def test_after_answers_stores_for_next_run(tmp_path):
    LK.after_answers(tmp_path, {"kind": "delivery-review", "about": "capacity",
                                "answers": [{"q": "Where do the figures come from?", "a": "ops workbook"},
                                            {"q": "Who is this for?", "a": "the lead"}]})
    got = knowledge.recall(tmp_path, "delivery-review", "capacity")
    assert got and got[0]["answer"] == "ops workbook"
    assert all("lead" not in (g.get("answer") or "") for g in got)


# --- 4. knowledge

def test_glossary_and_criteria_reach_the_prompt(tmp_path):
    knowledge.add_term(tmp_path, "smart compute", "AI training and inference capacity (fictional)",
                       aliases=["AI compute"], context="capacity reviews", source="fixture", confirmed=True)
    knowledge.add_term(tmp_path, "unit-x", "a fictional accelerator name", confirmed=False)
    d = knowledge.root(tmp_path) / "criteria"
    d.mkdir(parents=True)
    (d / "delivery-review.md").write_text(
        "---\nproject_type: delivery-review\napplies_when: accelerator, cluster\n---\n"
        "Figures must name a source document. Compare like with like across product lines.\n", "utf-8")
    (knowledge.root(tmp_path) / "standards").mkdir(parents=True)
    (knowledge.root(tmp_path) / "standards" / "deck.md").write_text(
        "A right deck: one claim per page, native charts, a source line on figures.\n", "utf-8")
    text = knowledge.prompt_text(tmp_path, "delivery-review", "accelerator cluster", "deck",
                                 request="capacity review of smart compute and unit-x on the accelerator cluster")
    assert "smart compute" in text and "AI compute" in text
    assert "unconfirmed" in text  # unit-x
    assert "source document" in text and "one claim per page" in text


def test_unknown_term_is_asked_and_saved_unconfirmed(tmp_path):
    got = knowledge.lookup(tmp_path, "unit-z", web=False)
    assert got["ask"] and not got["confirmed"]
    knowledge.add_term(tmp_path, "unit-z", "a person said: fictional product line", confirmed=False)
    found = knowledge.find_term(tmp_path, "unit-z")
    assert found and found["confirmed"] is False


# --- 5. variety and media opt-in

def test_alike_pages_push_for_variety():
    pages = [{"layout": "cards", "blocks": [{"type": "cards"}]} for _ in range(8)]
    m = variety.measure(pages)
    assert m["alike"] and m["push"] and m["unique_ratio"] < 0.7
    mixed = [{"layout": f"L{i}", "blocks": [{"type": t}]} for i, t in enumerate(
        ["chart", "table", "cards", "flow", "kpis", "matrix", "timeline", "arch"])]
    assert not variety.measure(mixed)["alike"]


def test_expressive_request_is_not_forced_into_the_review_pack():
    st = variety.pack_for("Make a brochure and event notice for the open day", {"pack": "hw-report"})
    assert st["pack"] == "editorial" and st["expressive"] and st["density"] == "airy"
    flower = variety.pack_for("百花齐放、色彩丰富的插画风格", {"pack": "hw-report"})
    assert flower["pack"] == "editorial" and flower["expressive"]
    keep = variety.pack_for("monthly capacity review", {"pack": "hw-report"})
    assert keep["pack"] == "hw-report"


def test_media_opt_in_names_plaza_models_and_keeps_text_editable():
    off = variety.media_plan("monthly review", opted_in=False)
    assert off["use"] is False and off["image"] == ""
    on = variety.media_plan("generate an image for the poster", opted_in=False)
    assert on["use"] and on["image"] == plaza.IMAGE_MODEL and on["video"] == plaza.VIDEO_MODEL
    assert on["text"] == "editable"
    forced = variety.media_plan("review", opted_in=True)
    assert forced["image"] == "qwen-image-2.1" and forced["video"] == "minimax-h3"


# --- 6. dense padding / alignment / overlap / min text

def test_chip_grid_has_exact_padding_no_overlap_aligned():
    boxes = fit.chip_grid(12, (80, 160, 1760, 800), cols=6, pad=8)
    assert len(boxes) == 12
    assert fit.check(boxes, fonts=[16] * 12) == []
    squeezed = [boxes[0], [boxes[1][0] - 6, boxes[1][1], boxes[1][2], boxes[1][3]]]
    rules = {f["rule"] for f in fit.check(squeezed)}
    assert "padding" in rules or "overlap" in rules
    tiny = fit.check(boxes[:2], fonts=[10, 16])
    assert any(f["rule"] == "min_font" for f in tiny)


def test_dense_cards_spec_renders_without_overlapping_boxes():
    from deck_engine import html as H
    items = [{"title": f"C{i + 1}", "text": "one line"} for i in range(12)]
    spec = {"kind": "deck", "meta": {"title": "Dense chips (fictional)", "lang": "en"},
            "style": {"pack": "consult", "seed": 1, "density": "dense"},
            "slides": [{"layout": "auto", "title": "Twelve chips sit on one aligned grid",
                        "source": SRC, "blocks": [{"type": "cards", "cols": 6, "items": items}]}]}
    _doc, info = H.build(spec)
    boxes = [b["box"] for b in (info["slides"][0].get("blocks") or []) if b.get("box")]
    if len(boxes) >= 2:
        assert not any(f["rule"] == "overlap" for f in fit.check(boxes))


# --- 7. portability

def test_export_import_roundtrip_and_refuses_escape(tmp_path):
    catalog.save(tmp_path, _card("p1", topic="capacity"))
    knowledge.add_term(tmp_path, "smart compute", "fictional AI capacity", confirmed=True)
    knowledge.remember(tmp_path, "delivery-review", "capacity", "Where do figures come from?", "ops workbook")
    (portable.style_dir(tmp_path)).mkdir(parents=True)
    (portable.style_dir(tmp_path) / "house-style.json").write_text('{"pack": "consult"}', "utf-8")
    z = portable.export_zip(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    got = portable.import_zip(other, z)
    assert got["files"] >= 3
    assert any(c["ref"] == "p1" for c in catalog.load(other))
    assert knowledge.find_term(other, "smart compute")
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("../evil.txt", "no")
        zf.writestr("catalog/x.jsonl", "{}\n")
    with pytest.raises(ValueError):
        portable.import_zip(other, bad.getvalue())


# --- hooks and HTTP

def test_after_brief_adds_source_question_and_glossary(tmp_path):
    knowledge.add_term(tmp_path, "smart compute", "fictional", confirmed=True)
    b = {"make": "deck", "lang": "en", "title": "capacity", "kind": "delivery-review",
         "request": "capacity review of Unit-Z cluster using smart compute",
         "figures": [{"title": "North plant Q3", "source": ""}],
         "questions": [{"q": "Who is this for?", "options": ["lead"]}]}
    LK.after_brief(tmp_path, b, None)
    qs = [q["q"] for q in b["questions"]]
    assert any("North plant Q3" in q for q in qs)
    assert any("Unit-Z" in q or "unit-z" in q.lower() for q in qs)
    assert "smart compute" in (b.get("knowledge") or "")


def test_a_chinese_sentence_is_not_a_term_and_there_are_three_questions_at_most(tmp_path):
    ask = lambda t, lang="zh": [q["term"] for q in knowledge.term_questions(tmp_path, {"lang": lang, "request": t})]      # noqa: E731
    assert ask("这个月人力分析，给领导看") == [] and ask("帮我做个KPI的PPT") == [] and ask("DTRb 胶片") == []
    assert ask("OTIF 为什么掉了，LTIFR 呢") == ["OTIF"] and ask("why did OTIF drop", "en") == ["OTIF"]
    q = knowledge.term_questions(tmp_path, {"lang": "zh", "request": "OTIF 为什么掉了"})[0]
    assert not [o for o in q["options"] if o.isascii()]
    b = {"make": "deck", "lang": "zh", "request": "OTIF 为什么掉了", "questions": [{"q": f"问题{i}"} for i in range(3)]}
    assert [x["q"] for x in LK.after_brief(tmp_path, b, None)["questions"]] == ["问题0", "问题1", "问题2"]


def test_after_outline_keeps_original_as_context():
    slots = [{"id": "t1", "kind": "text", "was": ["[title] North plant leads"]}]
    out = LK.after_outline(slots)
    assert "North plant leads" in out[0]["original"]
    assert out[0]["pattern_confirmed"] is False


def test_http_pick_ingest_export(tmp_path, monkeypatch):
    class Now:
        def submit(self, fn):
            fn()
    app = FastAPI()
    app.include_router(router.build(lambda: tmp_path, Now(), None))
    c = TestClient(app)
    home = c.get("/api/work/learnkit")
    assert home.status_code == 200 and home.json()["cards"] == 0
    catalog.save(tmp_path, _card("p1", "chart", "capacity"))
    catalog.save(tmp_path, _card("p2", "table", "capacity", layout="other"))
    picked = c.post("/api/work/learnkit/pick", json={"topic": "capacity", "role": "chart", "seed": 3, "pages": 2})
    assert picked.status_code == 200
    refs = picked.json()["refs"]
    assert refs[0] != refs[1] or refs[1] is None
    extracted = {"lang": "en", "slides": [{"n": 1, "title": "T", "elements": [
        {"kind": "text", "box": [10, 10, 400, 40], "text": "Hello", "size": 20}]}]}
    # ingest via the module; HTTP wants bytes. A tiny extracted path is the unit under test.
    got = ingest.ingest(tmp_path, "n.pptx", extracted=extracted, mode="reference")
    assert got["skill_offer"]["text"]
    z = c.get("/api/work/learnkit/export")
    assert z.status_code == 200 and z.content[:2] == b"PK"
    dest = tmp_path / "b"
    dest.mkdir()
    monkeypatch.setenv("DECK_STUDIO_STORE", str(dest))
    # import into dest via the API bound to tmp_path still; check portable on dest
    portable.import_zip(dest, z.content)
    assert catalog.load(dest)


# --- 8. private KB pack (synthetic only)

ORIGINAL = "North plant leads at 12.4 (fictional)"
ASSETS = Path(util.__file__).resolve().parent.parent / "assets"


def _png(path: Path, size=(40, 40), color="red"):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)


def _slide():
    return {
        "layout": "canvas",
        "title": ORIGINAL,
        "image": {"src": "assets/a.png", "fit": "cover"},
        "boxes": [
            {"x": 0.02, "y": 0.02, "w": 0.08, "h": 0.06,
             "image": {"src": "assets/logo.png"}, "role": "logo"},
            {"x": 0.0, "y": 0.94, "w": 1.0, "h": 0.06,
             "fill": "#222222", "role": "chrome"},
            {"x": 0.18, "y": 0.18, "w": 0.64, "h": 0.52,
             "image": {"src": "assets/photo.png"}, "role": "picture"},
            {"x": 0.1, "y": 0.08, "w": 0.8, "h": 0.08, "text": ORIGINAL, "role": "title"},
        ],
    }


def _make_pack(root: Path) -> Path:
    tpl = root / "cases" / "templates"
    tpl.mkdir(parents=True)
    _png(root / "assets" / "a.png", (80, 45), "#cccccc")
    _png(root / "assets" / "logo.png", (32, 32), "#c00000")
    _png(root / "assets" / "photo.png", (400, 300), "#88aa66")
    slide = _slide()
    db = sqlite3.connect(tpl / "templates.sqlite")
    db.execute(
        "CREATE TABLE polished(ref TEXT PRIMARY KEY, status TEXT, slide TEXT, moment TEXT, "
        "doc_types TEXT, when_to_use TEXT, relation TEXT, needs TEXT, pattern TEXT, keywords TEXT)"
    )
    db.execute(
        "INSERT INTO polished VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("demo/p1", "done", json.dumps(slide), "kpi_dashboard", "[]",
         "when showing capacity", "capacity", "[]", "grid", "capacity"),
    )
    db.commit()
    db.close()
    catalog.save(root, catalog.normalize({
        "ref": "kb+/demo/p1", "role": "kpi", "topic": "capacity",
        "slots": [{"id": "s0", "role": "title", "original": ORIGINAL,
                   "hint": "the claim for this page"}],
    }))
    return root


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.delenv("DECK_STUDIO_KB_STATE", raising=False)
    monkeypatch.delenv("DECK_STUDIO_KB_PACK", raising=False)
    monkeypatch.setattr(pack, "data_dir", lambda: tmp_path / "engine-home")
    monkeypatch.setattr(pack, "program_dir", lambda: tmp_path / "prog")
    (tmp_path / "engine-home").mkdir()
    (tmp_path / "prog").mkdir()
    prev_roots = list(util.IMAGE_POLICY.get("pack_roots") or [])
    util.IMAGE_POLICY["pack_roots"] = []
    yield tmp_path
    util.IMAGE_POLICY["pack_roots"] = prev_roots


def test_pack_discovered_without_kb_state(isolated):
    _make_pack(isolated / "kb-pack")
    got = hand.designs(isolated)
    refs = [t["ref"] for t in got]
    assert "kb+/demo/p1" in refs
    hit = next(t for t in got if t["ref"] == "kb+/demo/p1")
    assert Path(hit["pack_root"]) == (isolated / "kb-pack").resolve()
    db = sqlite3.connect(isolated / "kb-pack" / "cases" / "templates" / "templates.sqlite")
    stored = json.loads(db.execute("SELECT slide FROM polished WHERE ref='demo/p1'").fetchone()[0])
    db.close()
    assert stored["image"]["src"] == "assets/a.png"
    assert Path(hit["native"]["image"]["src"]).name == "a.png"


def test_no_pack_matches_today(isolated, monkeypatch):
    without = [t["ref"] for t in hand.designs(isolated)]
    state = isolated / "state"
    state.mkdir()
    monkeypatch.setenv("DECK_STUDIO_KB_STATE", str(state))
    with_state = [t["ref"] for t in hand.designs(isolated)]
    assert without == with_state
    assert all(not t.get("pack_root") for t in hand.designs(isolated))


def test_relative_asset_resolves_when_base_dir_is_engine_assets(isolated):
    root = _make_pack(isolated / "kb-pack")
    src = "assets/a.png"
    with pytest.raises(FileNotFoundError):
        util.image_ref(src, base_dir=ASSETS)
    abs_src = pack.resolve_src(src, root)
    got = util.image_ref(abs_src, base_dir=ASSETS)
    assert Path(got) == (root / "assets" / "a.png").resolve()
    prev = dict(util.IMAGE_POLICY)
    try:
        util.IMAGE_POLICY["confine"] = True
        util.IMAGE_POLICY["pack_roots"] = [str(root.resolve())]
        assert Path(util.image_ref(abs_src, base_dir=ASSETS)) == (root / "assets" / "a.png").resolve()
    finally:
        util.IMAGE_POLICY.clear()
        util.IMAGE_POLICY.update(prev)


def test_pack_path_escape_rejected(isolated):
    root = _make_pack(isolated / "kb-pack")
    with pytest.raises(ValueError, match="outside"):
        pack.resolve_src("../outside.png", root)


def test_reuse_keeps_stored_original(isolated):
    root = _make_pack(isolated / "kb-pack")
    dbp = root / "cases" / "templates" / "templates.sqlite"
    before = sqlite3.connect(dbp).execute("SELECT slide FROM polished WHERE ref='demo/p1'").fetchone()[0]
    card_before = json.dumps(catalog.load(root)[0]["slots"], sort_keys=True)
    design = next(t for t in hand.designs(isolated) if t["ref"] == "kb+/demo/p1")
    snap = json.dumps(design["native"], sort_keys=True)
    out = pack.reuse_slide(design, {"title": "West plant holds at ==8.1=="})
    assert out["title"] == "West plant holds at ==8.1=="
    after = sqlite3.connect(dbp).execute("SELECT slide FROM polished WHERE ref='demo/p1'").fetchone()[0]
    assert after == before
    assert json.dumps(design["native"], sort_keys=True) == snap
    card = catalog.load(root)[0]["slots"][0]
    assert json.dumps(catalog.load(root)[0]["slots"], sort_keys=True) == card_before
    assert card["original"] == ORIGINAL and card["pattern_confirmed"] is False
    got, issues = K.adapt({"native": json.loads(before)}, {
        "slide": {"layout": "canvas", "title": "West plant holds at ==8.1==",
                  "boxes": [{"text": ORIGINAL, "role": "title"}]}})
    assert got["title"].startswith("West plant")
    assert json.loads(sqlite3.connect(dbp).execute(
        "SELECT slide FROM polished WHERE ref='demo/p1'").fetchone()[0])["title"] == ORIGINAL
    assert not any("old words" in x for x in issues)
    assert got.get("image", {}).get("src") == "assets/a.png"


def test_confirmed_pattern_changes_hint_keeps_original(isolated):
    root = _make_pack(isolated / "kb-pack")
    catalog.save(root, catalog.normalize({
        "ref": "kb+/demo/p1", "role": "kpi",
        "slots": [{"id": "s0", "role": "title", "original": "would replace",
                   "hint": "a one-line finding with one figure", "pattern_confirmed": True}],
    }))
    slot = catalog.load(root)[0]["slots"][0]
    assert slot["original"] == ORIGINAL
    assert slot["hint"] == "a one-line finding with one figure"
    assert slot["pattern_confirmed"] is True
    stored = json.loads(sqlite3.connect(root / "cases" / "templates" / "templates.sqlite")
                        .execute("SELECT slide FROM polished WHERE ref='demo/p1'").fetchone()[0])
    assert stored["title"] == ORIGINAL


def test_logos_and_chrome_kept_content_not_dropped(isolated):
    root = _make_pack(isolated / "kb-pack")
    design = next(t for t in hand.designs(isolated) if t["ref"] == "kb+/demo/p1")
    user = str((root / "assets" / "a.png").resolve())
    out = pack.reuse_slide(design, user_images=[user])
    kinds = {b.get("role"): b for b in out["boxes"]}
    assert kinds["logo"]["image"]["src"]
    assert Path(kinds["logo"]["image"]["src"]).name == "logo.png"
    assert kinds["chrome"]["fill"] == "#222222"
    assert kinds["picture"]["image"]["src"] == user
    empty = pack.reuse_slide(design, user_images=[])
    pic = next(b for b in empty["boxes"] if b.get("role") == "picture")
    assert pic.get("image") and pic["image"].get("empty")
    assert next(b for b in empty["boxes"] if b.get("role") == "logo").get("image")
    pg = {"own": {"boxes": _slide()["boxes"], "image": _slide()["image"],
                  "pack_root": str(root)},
          "title": "West plant holds at 8.1", "blocks": []}
    boxes = pack.boxes_for(pg, "")
    assert any(b.get("role") == "logo" and b.get("image") for b in boxes)
    assert any(b.get("role") == "picture" and b.get("image") for b in boxes)
    own = pagewise.own_slide(pg, "src")
    assert any(isinstance(b, dict) and b.get("image") for b in (own.get("boxes") or []))


def test_readonly_pack_loads(isolated):
    root = _make_pack(isolated / "kb-pack")
    sqlite = root / "cases" / "templates" / "templates.sqlite"
    os.chmod(sqlite, stat.S_IREAD)
    try:
        got = hand.designs(isolated)
        assert any(t["ref"] == "kb+/demo/p1" for t in got)
    finally:
        os.chmod(sqlite, stat.S_IREAD | stat.S_IWRITE)


def test_adapt_flags_old_words_when_pattern_confirmed():
    native = {"layout": "auto", "title": ORIGINAL,
              "blocks": [{"type": "bullets", "items": ["one", "two", "three"]}]}
    t = {"native": native, "slots": [{"id": "s0", "role": "title", "original": ORIGINAL,
                                     "pattern_confirmed": True}]}
    got, issues = K.adapt(t, {"slide": {"layout": "auto", "title": "West plant holds at ==8.1==",
                                        "blocks": [{"type": "bullets", "items": [ORIGINAL, "two", "three"]}]}})
    assert any("old words" in x for x in issues)
    clean, issues2 = K.adapt(t, {"slide": {"layout": "auto", "title": "West plant holds at ==8.1==",
                                           "blocks": [{"type": "bullets", "items": ["one", "two", "three"]}]}})
    assert not any("old words" in x for x in issues2)
    prompt = K.ADAPT.format(deck="d", no=1, of=1, moment="kpi", title="t", points="", facts="",
                            missing="", materials="", page="{}", lang="en", icons="", label="",
                            notes="", slots=K.slot_context(t))
    assert ORIGINAL in prompt and "context only" in prompt


def test_dress_picks_fitting_catalog_not_covers(tmp_path, monkeypatch):
    natives = {}
    for ref, role, topic in (("c1", "chart", "capacity north"), ("c2", "chart", "capacity south"),
                             ("k1", "cover", "unrelated cover"), ("k2", "cover", "another cover")):
        natives[ref] = {"layout": "auto", "title": topic, "moment": "kpi_dashboard", "bg": "", "item": ref,
                        "blocks": [{"type": "bullets", "items": ["one", "two", "three"]}]}
        catalog.save(tmp_path, _card(ref, role, topic, score=80, original=topic))

    monkeypatch.setattr(hand, "designs", lambda store: [
        {"ref": r, "moment": "kpi_dashboard", "native": natives[r], "polished": True,
         "bg": "", "item": r} for r in natives])
    monkeypatch.setattr(hand.engine, "preview",
                        lambda spec, shots=[]: {"report": {"ok": True, "fails": 0, "slides": [{"i": 0, "issues": []}]}})

    seen = []

    def ask(_sys, prompt, _need):
        seen.append(prompt)
        return {"slide": {"layout": "auto", "title": "Capacity north held",
                          "blocks": [{"type": "bullets", "items": ["one", "two", "three"]}]}}

    pages = [{"layout": "auto", "title": "Capacity north held", "subtitle": "", "message": "",
              "takeaway": "", "shows": "chart", "k": 0,
              "blocks": [{"type": "bullets", "items": ["one", "two", "three"]}]}]
    hand.dress(pages, [0], 1, "Capacity", "en", {"pack": "consult", "seed": 1}, {},
               tmp_path, ask, None, lambda t: None)
    assert pages[0]["ref"] in ("c1", "c2")
    assert pages[0]["ref"] not in ("k1", "k2")
    assert any("context only" in p or "Slot originals" in p for p in seen)


def test_feedback_weights_edit_and_undo(tmp_path):
    for _ in range(4):
        feedback.record(tmp_path, "c1", "keep", parent="aaaa", child="bbbb")
    feedback.record(tmp_path, "c1", "edit", parent="aaaa", child="bbbb")
    for _ in range(6):
        feedback.record(tmp_path, "k1", "replace", parent="aaaa", child="cccc")
    feedback.record(tmp_path, "k1", "undo", parent="aaaa", child="cccc")
    w = feedback.weights(tmp_path)
    assert w["c1"] > 0 and w["k1"] < 0
    cards = [_card("c1", "chart", "capacity", score=80), _card("c2", "chart", "capacity", score=80)]
    picks = [catalog.pick(cards, topic="capacity", role="chart", seed=s, weights=w)["ref"] for s in range(50)]
    assert picks.count("c1") > picks.count("c2")
    # rate, not a running sum: more keeps do not lock the other equal fit out
    for _ in range(40):
        feedback.record(tmp_path, "c1", "keep")
    w2 = feedback.weights(tmp_path)
    assert w2["c1"] <= 1.0
    seen = {catalog.pick(cards, topic="capacity", role="chart", seed=s, weights=w2)["ref"] for s in range(40)}
    assert seen == {"c1", "c2"}


def test_change_frequency_downranks_without_wrong_picks(tmp_path):
    for _ in range(8):
        feedback.record(tmp_path, "old", "replace")
    for _ in range(8):
        feedback.record(tmp_path, "kept", "keep")
    w = feedback.weights(tmp_path)
    cards = [_card("old", "chart", "capacity", score=80),
             _card("kept", "chart", "capacity", score=80),
             _card("cover", "cover", "capacity", score=99)]
    picks = [catalog.pick(cards, topic="capacity", role="chart", seed=s, weights=w)["ref"] for s in range(40)]
    assert "cover" not in picks
    assert picks.count("kept") > picks.count("old")
    assert "old" in set(picks)


def test_pagewise_hook_corrects_chip_cols():
    spec = {"kind": "deck", "meta": {"title": "t", "lang": "en"}, "style": {"pack": "consult"},
            "slides": [{"layout": "auto", "title": "Twelve chips", "source": SRC,
                        "blocks": [{"type": "cards", "items": [{"title": f"C{i}"} for i in range(12)]}]}]}
    spec, rep = LK.after_layout(spec, {}, 1)
    assert spec["slides"][0]["blocks"][0]["cols"] == 6
    assert spec["slides"][0]["blocks"][0]["gap"] == 16
    flow = {"slides": [{"layout": "auto", "title": "Flow", "blocks": [
        {"type": "cards", "connect": "arrow", "items": [{"title": f"S{i}"} for i in range(4)]}]}]}
    flow, _ = LK.after_layout(flow, {}, 2)
    assert flow["slides"][0]["blocks"][0]["items"][0]["pad"] == 8


def test_expressive_poster_title_and_style_art(monkeypatch):
    brief = "百花齐放、色彩丰富的插画风格"
    assert variety.style_only(brief) or variety.wants_illustration(brief)
    title = lanes.poster_title(brief)
    assert title
    assert "插画" not in title and "百花齐放" not in title
    from media_engine import plan
    spec = plan.by_rules(brief)
    assert spec["text"]["title"] in ("活动", "Event") or "插画" not in spec["text"]["title"]
    monkeypatch.setattr(variety, "plaza_ready", lambda paid=False: True)
    want = variety.poster_want(brief, {"lang": "zh"})
    assert want["style"] == "flat" and want["art"] == "forest-canopy"
    assert want["route"] == "generate"
    called = {}

    def fake_submit(body, paid=True):
        called["model"] = body["model"]
        called["prompt"] = body["prompt"]

        class T:
            model, id, key = body["model"], "t1", "ASCEND_API_FREE"
        return T()

    monkeypatch.setattr(plaza, "submit", fake_submit)
    monkeypatch.setattr(plaza, "keys", lambda *a, **k: ["ASCEND_API_FREE"])
    got = variety.try_image(want["scene"], "flat")
    assert got and called["model"] == plaza.IMAGE_MODEL == "qwen-image-2.1"
    from media_engine import poster as P
    art_svg = P._own_art({**spec, "art": "forest-canopy", "use": "event", "size": spec["size"], "seed": 1},
                         {"paper": "#fff", "ink": "#111", "accent": "#c00", "muted": "#888", "soft": "#f4f4f4"})
    assert "<svg" in art_svg
    sky = P._own_art({**spec, "use": "result", "size": spec["size"], "seed": 1},
                     {"paper": "#fff", "ink": "#111", "accent": "#c00", "muted": "#888", "soft": "#f4f4f4"})
    assert art_svg != sky


def test_upload_ingest_image_and_guide_for_docs(tmp_path):
    png = io.BytesIO()
    Image.new("RGB", (32, 32), "blue").save(png, "PNG")
    got = ingest.ingest(tmp_path, "scene.png", blob=png.getvalue(), mode="reference")
    assert got["pages"] == 1 and catalog.load(tmp_path)
    card = catalog.load(tmp_path)[0]
    assert any(s.get("role") == "image" for s in card["slots"])
    knowledge.add_term(tmp_path, "smart compute", "fictional", confirmed=True)
    (knowledge.root(tmp_path) / "standards").mkdir(parents=True)
    (knowledge.root(tmp_path) / "standards" / "doc.md").write_text("A right memo names its source.\n", "utf-8")
    (knowledge.root(tmp_path) / "standards" / "app.md").write_text("A right app traces every figure.\n", "utf-8")
    assert "right memo" in LK.guide(tmp_path, "delivery-review", "doc")
    assert "right app" in LK.guide(tmp_path, "delivery-review", "app")
    LK.after_upload(tmp_path, "same.pptx", None, "same")  # no blob: no crash
    LK.after_upload(tmp_path, "note.docx", b"not a real docx", "same")


def test_pack_drops_dotdot_src_and_sqlite_uri(isolated):
    root = _make_pack(isolated / "kb-pack")
    slide = {"image": {"src": "../secret.png"}}
    pack.resolve_slide(slide, root)
    assert slide["image"]["src"] == "" and slide["image"].get("broken")
    db = pack.open_sqlite(root / "cases" / "templates" / "templates.sqlite")
    n = db.execute("SELECT count(*) FROM polished").fetchone()[0]
    db.close()
    assert n == 1
    LK.note_feedback(isolated, [{"ref": "c1"}], "edit", parent="p", child="c")
    assert feedback.weights(isolated)["c1"] < 0


def test_studio_starts_without_loading_variation(tmp_path, monkeypatch):
    """DeckStudio --selftest builds the app first. learnkit must not import variation then."""
    import sys
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setenv("DECK_STUDIO_ENV", "off")
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setenv("DECK_STUDIO_KB_PACK", "1")
    for k in [m for m in sys.modules if m == "deck_engine.variation" or m.startswith("deck_engine.variation.")]:
        sys.modules.pop(k)
    from deck_engine.studio import app as studio
    c = TestClient(studio.create_app())
    assert c.get("/api/info").status_code == 200
    assert c.get("/api/work").status_code == 200
    assert c.get("/api/work/learnkit").json()["cards"] == 0
    loaded = [m for m in sys.modules if m == "deck_engine.variation" or m.startswith("deck_engine.variation.")]
    assert loaded == []


def _native(ref, title="Capacity north held"):
    return {"layout": "auto", "title": title, "moment": "kpi_dashboard", "bg": "", "item": ref,
            "blocks": [{"type": "bullets", "items": ["one", "two", "three"]}]}


def _dress(tmp_path, monkeypatch, pages, natives, seed=1):
    monkeypatch.setattr(hand, "designs", lambda store: [
        {"ref": r, "moment": "kpi_dashboard", "native": natives[r], "polished": True,
         "bg": "", "item": r, "what": "", "nature": "redrawn KB page", "intent": "",
         "use_for": "", "keywords": "chart", "when": "", "quality": 5, "fidelity": 100,
         "doc_types": [],
         "slots": {"text": [{}] * 3, "table": [], "chart": ["chart"], "pic": []},
         "titles": natives[r].get("title") or r}
        for r in natives])
    monkeypatch.setattr(hand.engine, "preview",
                        lambda spec, shots=[]: {"report": {"ok": True, "fails": 0, "slides": [{"i": 0, "issues": []}]}})
    seen = []

    def ask(_sys, prompt, _need):
        seen.append(prompt)
        p0 = pages[0]
        return {"slide": {"layout": "auto", "title": p0["title"],
                          "blocks": [{"type": "bullets", "items": ["one", "two", "three"]}]}}

    hand.dress(pages, list(range(len(pages))), 1, "Capacity", "en", {"pack": "consult", "seed": seed}, {},
               tmp_path, ask, None, lambda t: None)
    return seen


def test_dress_reads_shows_list_and_varies_among_fits(tmp_path, monkeypatch):
    natives = {}
    for i in range(12):
        ref = f"c{i}"
        natives[ref] = _native(ref)
        catalog.save(tmp_path, _card(ref, "chart", "capacity", score=80, original=f"orig {ref}"))
    picks = []
    for seed in range(24):
        pages = [{"layout": "auto", "title": "Capacity north held", "subtitle": "", "message": "",
                  "takeaway": "", "shows": ["trend"], "k": 0,
                  "blocks": [{"type": "chart", "chart": "line", "categories": ["Q1", "Q2"],
                              "series": [{"name": "n", "values": [1, 2]}]}]}]
        _dress(tmp_path, monkeypatch, pages, natives, seed=seed)
        picks.append(pages[0]["ref"])
    assert set(picks) <= set(natives)
    assert len(set(picks)) > 3
    assert catalog.role_of_page({"shows": ["trend"]}) == "chart"


def test_pick_n_stays_inside_original_fit_gate(tmp_path, monkeypatch):
    natives = {"t1": _native("t1")}
    catalog.save(tmp_path, _card("t1", "chart", "Capacity north held", score=90))
    for i in range(12):
        natives[f"w{i}"] = _native(f"w{i}", "wedding banquet seating")
        catalog.save(tmp_path, _card(f"w{i}", "chart", "wedding banquet seating", score=80))
    natives["bad"] = _native("bad")
    catalog.save(tmp_path, _card("bad", "chart", "Capacity north held", usable=False, score=99))
    cards = catalog.load(tmp_path)
    got = catalog.pick_n(cards, topic="Capacity north held", role="chart", seed=3, n=3)
    refs = [c["ref"] for c in got]
    assert refs == ["t1"]
    assert "bad" not in refs
    pages = [{"layout": "auto", "title": "Capacity north held", "subtitle": "", "message": "",
              "takeaway": "", "shows": ["trend"], "k": 0,
              "blocks": [{"type": "chart", "chart": "line", "categories": ["Q1", "Q2"],
                          "series": [{"name": "n", "values": [1, 2]}]}]}]
    _dress(tmp_path, monkeypatch, pages, natives, seed=3)
    assert pages[0]["ref"] == "t1"


def test_dress_fallback_does_not_offer_unusable(tmp_path, monkeypatch):
    """When pick_n returns nothing, K.rank must not see catalog rows with usable=false."""
    natives = {
        "cover1": _native("cover1", "unrelated cover"),
        "badchart": _native("badchart"),
        "bad2": _native("bad2"),
    }
    catalog.save(tmp_path, _card("cover1", "cover", "capacity", score=99))
    catalog.save(tmp_path, _card("badchart", "chart", "capacity", usable=False, score=99))
    catalog.save(tmp_path, _card("bad2", "chart", "capacity", usable=False, score=90))
    ranked = []

    def capture(slide, pool, ledger, doc_type, prev):
        ranked.extend(t.get("ref") for t in pool)
        return list(pool)[:3]

    monkeypatch.setattr(K, "rank", capture)
    pages = [{"layout": "auto", "title": "Capacity north held", "subtitle": "", "message": "",
              "takeaway": "", "shows": ["trend"], "k": 0,
              "blocks": [{"type": "chart", "chart": "line", "categories": ["Q1", "Q2"],
                          "series": [{"name": "n", "values": [1, 2]}]}]}]
    _dress(tmp_path, monkeypatch, pages, natives, seed=1)
    assert "badchart" not in ranked and "bad2" not in ranked
    assert pages[0].get("ref") not in ("badchart", "bad2")
    assert catalog.is_usable({"usable": True})
    assert not catalog.is_usable({"usable": False})
    assert not catalog.is_usable({"usable": "false"})
    assert catalog.is_usable({})


def test_replace_lowers_weight_on_list_shows_dress(tmp_path, monkeypatch):
    natives = {"f1": _native("f1"), "f2": _native("f2")}
    catalog.save(tmp_path, _card("f1", "chart", "capacity", score=80))
    catalog.save(tmp_path, _card("f2", "chart", "capacity", score=80))
    for _ in range(10):
        feedback.record(tmp_path, "f1", "replace")
    LK.note_change(tmp_path, [{"ref": "f1"}, {"ref": "f2"}], {"ref": "f1"}, "edit")
    w = feedback.weights(tmp_path)
    assert w["f1"] < 0 and w["f2"] > 0
    picks = []
    for seed in range(40):
        pages = [{"layout": "auto", "title": "Capacity north held", "subtitle": "", "message": "",
                  "takeaway": "", "shows": ["trend"], "k": 0,
                  "blocks": [{"type": "chart", "chart": "line", "categories": ["Q1", "Q2"],
                              "series": [{"name": "n", "values": [1, 2]}]}]}]
        _dress(tmp_path, monkeypatch, pages, natives, seed=seed)
        picks.append(pages[0]["ref"])
    assert picks.count("f2") > picks.count("f1")
    assert set(picks) <= {"f1", "f2"}


def test_adapt_flags_copied_originals_and_reads_catalog_slots():
    native = {"layout": "auto", "title": ORIGINAL,
              "blocks": [{"type": "bullets", "items": ["one", "two", "three"]}]}
    t = {"native": native, "slots": [{"id": "s0", "role": "title", "original": ORIGINAL,
                                     "pattern_confirmed": False}]}
    _, issues = K.adapt(t, {"slide": {"layout": "auto", "title": "West plant holds at ==8.1==",
                                      "blocks": [{"type": "bullets", "items": [ORIGINAL, "two", "three"]}]}})
    assert any("old words" in x for x in issues)
    polished = {"native": native,
                "slots": {"text": [{}] * 3, "table": [], "chart": ["chart"], "pic": []},
                "titles": ORIGINAL,
                "catalog_slots": [{"id": "s0", "role": "title", "original": ORIGINAL, "hint": "rewrite"}]}
    ctx = K.slot_context(polished)
    assert ORIGINAL in ctx and "context only" in ctx


def test_after_brief_asks_sources_from_plan_and_papers(tmp_path):
    knowledge.add_term(tmp_path, "smart compute", "fictional", confirmed=True)
    b = {"make": "deck", "lang": "en", "title": "capacity", "kind": "delivery-review",
         "request": "capacity review of Unit-Z: Table 2 and North plant Q3 are 12.4 units",
         "questions": [{"q": "Who is this for?", "options": ["lead"]}]}
    d = tmp_path / "project"
    (d / "files").mkdir(parents=True)
    (d / "files" / "ops.txt").write_text("Figure 3: West plant Q2 was 8.1 units. No source named.\n", "utf-8")
    LK.after_brief(tmp_path, b, d)
    qs = " ".join(q["q"] for q in b["questions"])
    assert "North plant Q3" in qs or "Table 2" in qs
    assert "Figure 3" not in qs                                 # it stands in a paper: that paper is its source
    (d / "files" / "plan.txt").write_text("Table 2: North plant Q3 are 12.4 units. Go live Jan 2027.", "utf-8")
    b = {"make": "deck", "lang": "en", "title": "roll out", "request": "Table 2 and North plant Q3, go live Jan 2027", "questions": []}
    assert not [q for q in LK.after_brief(tmp_path, b, d)["questions"] if "come from" in q["q"]]


def test_guide_budget_keeps_criteria_when_glossary_is_long(tmp_path):
    for i in range(70):
        knowledge.add_term(tmp_path, f"filler-term-{i:02d}", "noise word " * 20, confirmed=True)
    knowledge.add_term(tmp_path, "smart compute", "AI training (fictional)", confirmed=True)
    d = knowledge.root(tmp_path) / "criteria"
    d.mkdir(parents=True)
    (d / "delivery-review.md").write_text(
        "---\nproject_type: delivery-review\napplies_when: accelerator\n---\n"
        "Figures must name a source document.\n", "utf-8")
    (d / "wedding.md").write_text(
        "---\nproject_type: wedding\n---\nSeating charts ignore sources.\n", "utf-8")
    (d / "monthly-review.md").write_text(
        "---\nproject_type: monthly-review\napplies_when: review, cluster\n---\n"
        "Monthly review neighbour must not leak in.\n", "utf-8")
    (knowledge.root(tmp_path) / "standards").mkdir(parents=True)
    (knowledge.root(tmp_path) / "standards" / "deck.md").write_text(
        "A right deck: one claim per page, native charts, a source line on figures.\n", "utf-8")
    text = LK.guide(tmp_path, "delivery-review", "deck",
                    "capacity review of smart compute")
    assert "source document" in text
    assert "one claim per page" in text
    assert "smart compute" in text
    assert "filler-term-00" not in text
    assert "Seating charts" not in text
    assert "Monthly review neighbour" not in text
    assert len(text) <= 2000


def test_ingest_ocr_image_and_docx_outline_unique_ids(tmp_path):
    from docx import Document
    doc = Document()
    doc.add_heading("West plant holds", 0)
    doc.add_paragraph("Q3 capacity was 8.1 units (fictional).")
    buf = io.BytesIO()
    doc.save(buf)
    docx = ingest.ingest(tmp_path, "ref.docx", blob=buf.getvalue(), mode="reference", topic="capacity")
    blob = json.dumps(catalog.load(tmp_path), ensure_ascii=False)
    assert "West plant" in blob
    png = io.BytesIO()
    Image.new("RGB", (640, 160), "white").save(png, "PNG")
    img = ingest.ingest(tmp_path, "ref.png", blob=png.getvalue(), mode="reference")
    assert docx["id"] != img["id"]
    assert "docx" in docx["id"] and "png" in img["id"]
    try:
        from intake import ocr
        eng, _ = ocr.engine()
    except Exception:
        eng = None
    if eng is not None:
        from PIL import ImageDraw
        im = Image.new("RGB", (900, 200), "white")
        ImageDraw.Draw(im).text((30, 70), "North plant Q3", fill="black")
        ocr_buf = io.BytesIO()
        im.save(ocr_buf, "PNG")
        ocr_got = ingest.ingest(tmp_path, "scan.png", blob=ocr_buf.getvalue(), mode="reference")
        words = json.dumps(catalog.load(tmp_path), ensure_ascii=False)
        if "North" in words or "plant" in words or "Q3" in words:
            assert ocr_got["pages"] == 1


def test_dense_gap_and_pad_change_html_render():
    from deck_engine import html as H

    def spec(gap, pad):
        items = [{"title": f"C{i}", "text": "a card body", "pad": pad} for i in range(12)]
        return {"kind": "deck", "meta": {"title": "t", "lang": "en"}, "style": {"pack": "consult"},
                "slides": [{"layout": "auto", "title": "Twelve chips", "source": SRC,
                            "blocks": [{"type": "cards", "gap": gap, "cols": 6, "items": items}]}]}

    tight, _ = LK.after_layout(spec(16, 8), {}, 1)
    wide, _ = LK.after_layout(spec(40, 30), {}, 1)
    assert tight["slides"][0]["blocks"][0]["gap"] == 16
    assert wide["slides"][0]["blocks"][0]["gap"] == 40
    a, _ = H.build(tight)
    b, _ = H.build(wide)
    assert a != b
    assert "padding:8px" in a and "padding:30px" in b


def test_english_poster_title_is_not_broken_n():
    brief = "make an illustrated poster for the spring flower show"
    title = lanes.poster_title(brief)
    assert not title.lower().startswith("n ")
    assert "n the spring" not in title.lower()
    assert "spring" in title.lower() or "flower" in title.lower()
    from media_engine import plan
    got = plan.by_rules(brief)["text"]["title"]
    assert not got.lower().startswith("n ")
    assert "illustrated" not in got.lower()


def test_exe_workflow_prints_selftest_when_exe_fails():
    yml = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "netiedeck.yml").read_text("utf-8")
    assert "--selftest ||" in yml           # the shell goes on after a failure, so the reason is printed
    assert "cat selftest.txt" in yml
