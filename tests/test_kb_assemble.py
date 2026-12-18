"""Assemble a deck from KB templates: filter residue, refuse dirty pages, label pages, gate text on the render."""
import json
from pathlib import Path

import pytest

from deck_engine.studio import kb, kb_deck
from tests import kbfix


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.delenv("DECK_STUDIO_KB_DIR", raising=False)
    return tmp_path


def _root(store):
    return store / "kb"


# ---- a. the filter
def test_float_residue_is_kept_and_filtered(store):
    kbfix.write(_root(store), "clean", "clean", residue=0.03)
    kbfix.write(_root(store), "smeared", "clean", residue=0.6)
    cat = {x["name"]: x for x in kb.local_catalog(store)}
    assert cat["smeared"]["residue"] == 0.6 and cat["clean"]["residue"] == 0.03
    stats = {}
    kept = [x for x in cat.values() if kb_deck.usable(x, stats)]
    assert [x["name"] for x in kept] == ["clean"]
    assert stats == {"residue": 1}                       # the log says which rule dropped how many


def test_dict_residue_still_filters_on_picture_area(store):
    x = {"name": "d", "pic_area": 0.4, "residue": 0.4, "quality": 80, "labels": {}}
    stats = {}
    assert not kb_deck.usable(x, stats) and stats == {"residue": 1}


def test_threshold_is_tunable(store, monkeypatch):
    x = {"name": "d", "residue": 0.3, "quality": 80, "labels": {}}
    assert not kb_deck.usable(x)
    monkeypatch.setattr(kb_deck, "RESIDUE_MAX", 0.5)
    assert kb_deck.usable(x)


def test_page_with_too_little_free_room_for_a_chart_is_dropped():
    x = {"counts": {"title": 1, "header": 3, "body": 3}, "free": [{"box": [0, 0, 0.1, 0.1], "area": 0.01}]}
    need = {"chart": 1}
    assert kb_deck.room_for(x, need) is False
    assert kb_deck.room_for(dict(x, free=[{"box": [0.1, 0.3, 0.6, 0.9], "area": 0.3}]), need) is True
    assert kb_deck.room_for(dict(x, counts={"chart": 1}), need) is True
    assert kb_deck.room_for(x, {"chart": 0}) is True


# ---- c. slots on art and overlapping slots
def test_plan_drops_slots_on_art_and_overlaps(store):
    root = _root(store)
    ref = kbfix.write(root, "glyph", "glyph")
    bg, tpl = kb.local_files(store, ref)
    plan = kb_deck.plan_slots(tpl, bg)
    assert "s0" in plan["dropped"] and plan["dropped"]["s0"].startswith("on_art")      # title sits on the glyph
    assert all(s["id"] not in plan["dropped"] for s in plan["slots"])
    ref = kbfix.write(root, "overlap", "overlap")
    bg, tpl = kb.local_files(store, ref)
    plan = kb_deck.plan_slots(tpl, bg)
    assert len([x for x in plan["slots"] if x["role"] != "table"]) == 4 and sum(1 for v in plan["dropped"].values() if v.startswith("overlap")) == 3
    ref = kbfix.write(root, "clean", "clean")
    bg, tpl = kb.local_files(store, ref)
    plan = kb_deck.plan_slots(tpl, bg)
    assert not plan["dropped"] and len(plan["slots"]) == len(tpl["slots"])


def test_two_overlapping_bodies_are_merged_into_one_slot(store):
    root = _root(store)
    ref = kbfix.write(root, "clean", "clean")
    bg, tpl = kb.local_files(store, ref)
    tpl["slots"] = [s for s in tpl["slots"] if s["role"] not in ("body", "table")] + [
        kbfix.slot(20, "body", [0.06, 0.7, 0.3, 0.8], 20, 14), kbfix.slot(21, "body", [0.07, 0.75, 0.31, 0.85], 20, 14)]
    plan = kb_deck.plan_slots(tpl, bg)
    assert plan["merged"] == {"s21": "s20"}
    box = next(s for s in plan["slots"] if s["id"] == "s20")
    assert box["box"][3] == 0.85 and box["chars"] == 40.0
    assert not any(s["id"] == "s21" for s in plan["slots"])


def test_clean_template_is_picked_and_dirty_ones_refused(store):
    root = _root(store)
    kbfix.write(root, "glyph", "glyph", quality=95)         # the dirty pages score higher, so they are tried first
    kbfix.write(root, "overlap", "overlap", quality=95)
    kbfix.write(root, "smeared", "clean", residue=0.7, quality=99)
    kbfix.write(root, "clean", "clean", quality=70)
    spec = {"kind": "deck", "meta": {"title": "t", "lang": "en"}, "style": {"pack": "hw-report"}, "slides": [dict(kbfix.CONTENT)]}
    r = kb_deck.build(spec, store, store / "out", native=False, log=lambda *_: None)
    p = r["picks"][0]
    assert p["template"] == "local/all/clean/p001"
    names = {x["ref"].split("/")[2]: x["reason"] for x in p["rejected"]}
    assert names["glyph"].startswith("slots lost") and "smeared" not in names
    assert r["filter"]["residue"] == 1                   # the smeared page never reached the pick
    assert r["spec"]["slides"][0]["layout"] == "canvas"


def test_a_page_that_cannot_hold_the_content_falls_back_to_the_native_slide(store):
    root = _root(store)
    kbfix.write(root, "glyph", "glyph")
    kbfix.write(root, "overlap", "overlap")
    sl = dict(kbfix.CONTENT)
    spec = {"kind": "deck", "meta": {"title": "t", "lang": "en"}, "style": {"pack": "hw-report"}, "slides": [sl]}
    r = kb_deck.build(spec, store, store / "out", native=False, log=lambda *_: None)
    assert r["spec"]["slides"][0] == sl and r["picks"][0]["template"] is None
    why = {x["ref"].split("/")[2]: x["reason"] for x in r["picks"][0]["rejected"]}
    assert why["glyph"].startswith("slots lost") and why["overlap"].startswith("slots lost to art or overlap: 3 of 7")
    assert "cannot be held" in r["picks"][0]["why"]


# ---- d. labels
def _t(counts, slots, **kw):
    return dict({"counts": counts, "slots": slots, "art": [], "free": [], "labels": {}, "n": 3}, **kw)


def test_labels_follow_the_geometry():
    from deck_engine.studio import kb_label as L
    row = [kbfix.slot(i, "header", [0.05 + i * 0.22, 0.4, 0.25 + i * 0.22, 0.48]) for i in range(4)]
    assert L.label(_t({"header": 4}, row + [kbfix.slot(9, "title", [0.05, 0.05, 0.9, 0.15], 20, 28)]))["archetype"] in ("process", "cards")
    assert L.label(_t({"chart": 1, "title": 1, "body": 2}, kbfix.slots_clean()[:3]))["archetype"] == "chart"
    assert L.label(_t({"table": 1, "title": 1}, kbfix.slots_clean()[:1]))["archetype"] == "table"
    assert L.label(_t({"kpi": 4, "header": 4, "title": 1}, kbfix.slots_clean()))["archetype"] == "kpi-dashboard"
    big = [kbfix.slot(0, "kpi", [0.2, 0.3, 0.8, 0.6], 6, 80), kbfix.slot(1, "title", [0.05, 0.05, 0.9, 0.15], 20, 28)]
    assert L.label(_t({"kpi": 1, "title": 1}, big))["archetype"] == "big-number"
    cover = [kbfix.slot(0, "title", [0.1, 0.35, 0.8, 0.55], 20, 54), kbfix.slot(1, "body", [0.1, 0.6, 0.6, 0.66], 20, 18)]
    assert L.label(_t({"title": 1, "body": 1}, cover, n=1))["archetype"] == "cover"
    assert L.label(_t({"title": 1, "body": 1}, cover, n=4))["archetype"] in ("section", "statement")
    assert L.label(_t({"title": 1}, [], labels={"function": "table page"}))["archetype"] == "table"


def test_label_command_writes_beside_the_json_and_never_overwrites_a_hand_label(store, capsys):
    from deck_engine.studio import kb_label as L
    root = _root(store)
    kbfix.write(root, "a", "clean", n=1)
    f = root / "all" / "a" / "p002.json"
    spec = json.loads((root / "all" / "a" / "p001.json").read_text("utf-8"))
    spec.update({"archetype": "text-page", "n": 2})
    f.write_text(json.dumps(spec), "utf-8")
    (root / "all" / "a" / "p002.blank.jpg").write_bytes((root / "all" / "a" / "p001.blank.jpg").read_bytes())
    r = L.run(root)
    assert r["pages"] == 2 and (root / "all" / "a" / "p001.label.json").is_file()
    assert json.loads(f.read_text("utf-8"))["archetype"] == "text-page"          # the page JSON is untouched
    cat = {x["n"]: x for x in kb.local_catalog(store)}
    assert cat[1]["arch"] in L.NAMES and cat[2]["archetype"] == "text-page"


# ---- b. the governance gates, on a crafted canvas slide
def _canvas(boxes, image=None):
    sl = {"layout": "canvas", "title": "Fictional depots shipped 12% more parcels", "boxes": boxes}
    if image:
        sl["image"] = {"src": image, "licence": "client", "fit": "cover"}
    return {"kind": "deck", "meta": {"title": "t", "lang": "en"}, "style": {"pack": "consult"}, "slides": [sl]}


def _rules(spec):
    from deck_engine import engine
    rep = engine.render(spec, formats=("html",))["report"]
    return {i["rule"]: i for s in rep["slides"] for i in s["issues"]}, rep


def _uri(kind, tmp_path):
    from deck_engine.studio.restyle import data_uri
    p = tmp_path / f"{kind}.jpg"
    kbfix.blank(kind).save(p, quality=92)
    return data_uri(p)


def _box(x, y, w, h, text, **kw):
    return dict({"x": x, "y": y, "w": w, "h": h, "text": text, "role": "body", "size": 28, "color": "#222222", "wrap": True}, **kw)


def test_text_overlap_fails(tmp_path):
    bad = _canvas([_box(0.1, 0.3, 0.4, 0.2, "North depot shipped 120 thousand parcels"), _box(0.11, 0.31, 0.4, 0.2, "South depot shipped 98 thousand")],
                  _uri("clean", tmp_path))
    rules, rep = _rules(bad)
    assert rules["text_overlap"]["severity"] == "fail" and rep["fails"] >= 1
    good = _canvas([_box(0.1, 0.3, 0.4, 0.15, "North depot shipped 120 thousand parcels"), _box(0.1, 0.55, 0.4, 0.15, "South depot shipped 98 thousand")],
                   _uri("clean", tmp_path))
    assert "text_overlap" not in _rules(good)[0] and "text_on_art" not in _rules(good)[0]


def test_text_on_art_fails(tmp_path):
    on_glyph = _canvas([_box(0.05, 0.1, 0.3, 0.2, "Depot figures")], _uri("glyph", tmp_path))
    rules, rep = _rules(on_glyph)
    assert rules["text_on_art"]["severity"] == "fail"
    backed = _canvas([_box(0.05, 0.1, 0.3, 0.2, "Depot figures", backing="#FFFFFF")], _uri("glyph", tmp_path))
    assert "text_on_art" not in _rules(backed)[0]      # a quiet card under the text is its own flat ground
    off = _canvas([_box(0.6, 0.1, 0.3, 0.2, "Depot figures")], _uri("glyph", tmp_path))
    assert "text_on_art" not in _rules(off)[0]


# ---- e. the CLI
def test_cli_exit_code_only_for_a_render_that_failed(store, monkeypatch, capsys):
    root = _root(store)
    kbfix.write(root, "clean", "clean")
    spec = {"kind": "deck", "meta": {"title": "t", "lang": "en"}, "style": {"pack": "hw-report"}, "slides": [dict(kbfix.CONTENT)]}
    sp = store / "spec.json"
    sp.write_text(json.dumps(spec), "utf-8")
    out = store / "o"
    rc = kb_deck.main([str(sp), "-o", str(out), "--store", str(store), "--no-model", "--no-native"])
    assert rc == 0 and (out / "deck.pptx").is_file()
    assert "pick" in capsys.readouterr().out
    monkeypatch.setattr(kb_deck, "_render", lambda *a, **k: (2, "spec errors"))
    assert kb_deck.main([str(sp), "-o", str(store / "o2"), "--store", str(store), "--no-model", "--no-native"]) == 3
    monkeypatch.setattr(kb_deck, "_render", lambda *a, **k: (1, "governance: 2 fails"))   # files written, fails reported
    (store / "o3").mkdir()
    (store / "o3" / "deck.pptx").write_bytes(b"x")
    assert kb_deck.main([str(sp), "-o", str(store / "o3"), "--store", str(store), "--no-model", "--no-native"]) == 0
