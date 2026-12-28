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
from deck_engine.studio.learnkit import catalog, fit, ingest, knowledge, pack, portable, variety
from deck_engine.studio.learnkit import hook as LK
from deck_engine.studio.work import hand, router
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
    other = catalog.pick(cards, topic="capacity north", role="chart", seed=2)
    assert first and first["ref"] == again["ref"]
    # a new seed may vary; both stays in the ranked chart pool, never a ban on the table
    pool = {catalog.pick(cards, topic="capacity north", role="chart", seed=s)["ref"] for s in range(20)}
    assert "a" in pool or "b" in pool
    assert catalog.score(cards[2], "capacity north", "chart") > 0  # mismatch is lower, not forbidden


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

def test_source_questions_ask_then_reuse_memory(tmp_path):
    q = knowledge.source_questions({"lang": "en", "title": "capacity review"})
    assert q and "supporting" in q[0]["q"].lower()
    knowledge.remember(tmp_path, "delivery-review", "capacity", q[0]["q"],
                       "From the monthly ops workbook (fictional)", "said")
    again = knowledge.source_questions({"lang": "en", "title": "capacity review"},
                                       knowledge.recall(tmp_path, "delivery-review", "capacity"))
    assert again[0].get("from_memory") and again[0]["default"].startswith("From the monthly")
    other = knowledge.recall(tmp_path, "minutes", "capacity")
    assert other == []


def test_after_answers_stores_for_next_run(tmp_path):
    LK.after_answers(tmp_path, {"kind": "delivery-review", "about": "capacity",
                                "answers": [{"q": "Where do the figures come from?", "a": "ops workbook"}]})
    got = knowledge.recall(tmp_path, "delivery-review", "capacity")
    assert got and got[0]["answer"] == "ops workbook"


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
    text = knowledge.prompt_text(tmp_path, "delivery-review", "accelerator cluster", "deck")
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
         "questions": [{"q": "Who is this for?", "options": ["lead"]}]}
    LK.after_brief(tmp_path, b, None)
    qs = [q["q"] for q in b["questions"]]
    assert any("figures" in q.lower() or "tables" in q.lower() for q in qs)
    assert "smart compute" in (b.get("knowledge") or "")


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
