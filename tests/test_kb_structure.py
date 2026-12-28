"""Structure-only KB: gated NAS export, Gemini redraw refuses ungated input, quality 1+ and canvas."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from deck_engine.studio import kb_editable, kb_polish, kb_structure, provider


def _page(root: Path, name: str, slots, labels=None, quality=None):
    d = root / "library" / name
    d.mkdir(parents=True, exist_ok=True)
    spec = {"slots": slots, "labels": labels or {"function": "compare", "archetype": "content"}, "layout": "stack"}
    if quality is not None:
        spec["score"] = {"total": quality}
        spec["labels"] = {**spec["labels"], "quality": quality}
    (d / "p001.json").write_text(json.dumps(spec), "utf-8")


def _cards(kb: Path, rows: list[tuple[str, int]]):
    c = sqlite3.connect(kb / "cards.sqlite")
    c.execute("CREATE TABLE cards (id TEXT, quality INT, level TEXT, kind TEXT)")
    c.executemany("INSERT INTO cards VALUES (?,?, 'page', 'diagram')", rows)
    c.commit()
    c.close()


def test_fingerprint_ignores_words_and_dedupes(tmp_path):
    slots = [{"role": "chart", "box": [0.1, 0.2, 0.4, 0.5], "chart": {"kind": "column", "points": 4}, "instruction": "secret name"}]
    a = {"slots": kb_structure._slots({"slots": slots, "filename": "Acme.pptx"}), "labels": {"function": "compare"}}
    b = {"slots": kb_structure._slots({"slots": [{k: v for k, v in slots[0].items() if k != "instruction"}]}), "labels": {"function": "compare"}}
    assert "instruction" not in a["slots"][0]
    assert kb_structure.fingerprint(a["slots"], a["labels"]) == kb_structure.fingerprint(b["slots"], b["labels"])


def test_via_auto_never_picks_gemini_on_ascend(monkeypatch):
    monkeypatch.setattr(provider, "which", lambda: "ascend")
    monkeypatch.setattr(provider, "destination", lambda: "ascend")
    monkeypatch.setattr(provider, "_ascend_key_name", lambda: "ASCEND_API_KEY")
    monkeypatch.setenv("GEMINI_API_KEY", "should-not-matter")
    assert kb_structure.via("auto") == "ascend"
    assert kb_structure.via("gemini") == "off"


def test_run_text_only_writes_polished(tmp_path, monkeypatch):
    monkeypatch.setattr(kb_structure, "_render_ok", lambda sl: kb_structure._slide_ok(sl))
    kb = tmp_path / "kb"
    _page(kb, "one", [{"role": "table", "cols": 3, "n": 4}, {"role": "kpi", "n": 3}])
    _page(kb, "two", [{"role": "table", "cols": 3, "n": 4}, {"role": "kpi", "n": 3}])  # dup
    out = tmp_path / "state"
    r = kb_structure.run(kb, out, via_name="off", log=lambda *_: None)
    assert r["unique"] == 1 and r["new"] == 1 and r["dropped"]["dup"] == 1
    assert (out / "templates.sqlite").is_file()
    from deck_engine.studio import kb_fill as K
    rows = K.polished(out)
    assert rows and rows[0]["ref"].startswith("kb+/struct/")
    sl = rows[0]["native"]
    assert sl["blocks"] and not any("Acme" in json.dumps(sl) for _ in [0])
    gate = json.loads((out / "structure-export.json").read_text("utf-8"))
    assert gate["kind"] == kb_structure.KIND and gate["gated"] is True


def test_export_is_gated_and_redraw_refuses_anything_else(tmp_path, monkeypatch):
    monkeypatch.setattr(kb_structure, "_render_ok", lambda sl: kb_structure._slide_ok(sl))
    kb = tmp_path / "kb"
    _page(kb, "one", [{"role": "table", "cols": 3, "n": 4, "instruction": "Acme secret"}])
    gate = tmp_path / "structure.json"
    r = kb_structure.export(kb, gate, log=lambda *_: None)
    data = json.loads(gate.read_text("utf-8"))
    assert r["unique"] == 1 and data["gated"] is True and data["sha256"]
    assert "Acme" not in gate.read_text("utf-8") and "instruction" not in json.dumps(data["pages"])
    out = tmp_path / "polished"
    got = kb_structure.redraw(gate, out, via_name="off", log=lambda *_: None)
    assert got["new"] == 1 and (out / "templates.sqlite").is_file()
    raw = tmp_path / "raw.json"
    raw.write_text(json.dumps([{"slots": data["pages"][0]["slots"]}]), "utf-8")
    with pytest.raises(kb_structure.StructureError, match="gated"):
        kb_structure.redraw(raw, tmp_path / "no", via_name="off", log=lambda *_: None)
    bad = dict(data, gated=False)
    (tmp_path / "ungated.json").write_text(json.dumps(bad), "utf-8")
    with pytest.raises(kb_structure.StructureError, match="gated"):
        kb_structure.redraw(tmp_path / "ungated.json", tmp_path / "no2", via_name="off", log=lambda *_: None)
    tamper = dict(data)
    tamper["pages"] = [{**data["pages"][0], "slots": data["pages"][0]["slots"] + [{"role": "body"}]}]
    (tmp_path / "tamper.json").write_text(json.dumps(tamper), "utf-8")
    with pytest.raises(kb_structure.StructureError, match="hash"):
        kb_structure.redraw(tmp_path / "tamper.json", tmp_path / "no3", via_name="off", log=lambda *_: None)
    forged = dict(data)
    forged["pages"] = [{**data["pages"][0], "slots": [{**data["pages"][0]["slots"][0], "instruction": "Acme"}]}]
    forged["sha256"] = kb_structure._digest(forged["pages"])
    (tmp_path / "forged.json").write_text(json.dumps(forged), "utf-8")
    with pytest.raises(kb_structure.StructureError, match="words"):
        kb_structure.redraw(tmp_path / "forged.json", tmp_path / "no4", via_name="off", log=lambda *_: None)


def test_min_quality_includes_q1_and_skips_below(tmp_path):
    kb = tmp_path / "kb"
    _page(kb, "q1", [{"role": "kpi", "n": 3}], quality=1)
    _page(kb, "q3", [{"role": "table", "cols": 2, "n": 2}], quality=3)
    _cards(kb, [("local/library/q1/p001", 1), ("local/library/q3/p001", 3)])
    low = kb_structure.export(kb, tmp_path / "q3.json", min_quality=3, log=lambda *_: None)
    assert low["unique"] == 1 and low["dropped"]["quality"] == 1
    allq = kb_structure.export(kb, tmp_path / "q1.json", min_quality=1, log=lambda *_: None)
    assert allq["unique"] == 2


def test_canvas_pages_exported_without_their_words(tmp_path):
    kb = tmp_path / "kb"
    kb.mkdir()
    c = kb_editable.db(kb)
    spec = {"meta": {"slide_size": {"w": 33.867, "h": 19.05}}, "slides": [{"layout": "canvas", "boxes": [
        {"x": 0.05, "y": 0.1, "w": 0.9, "h": 0.1, "role": "title", "text": "SECRET CUSTOMER Acme"},
        {"x": 0.05, "y": 0.3, "w": 0.45, "h": 0.5, "chart": {"kind": "column", "categories": ["Acme", "Beta"], "values": [11, 22]}},
        {"x": 0.55, "y": 0.3, "w": 0.4, "h": 0.5, "table": {"columns": ["a", "b"], "rows": [{"a": "x", "b": "y"}]}, "role": "table"},
    ]}]}
    c.execute("INSERT INTO editable(ref, item, status, spec, layout) VALUES (?,?,?,?,?)",
              ("local/lib/item/p001", "item", "done", json.dumps(spec), "canvas"))
    c.commit()
    c.close()
    gate = tmp_path / "c.json"
    r = kb_structure.export(kb, gate, log=lambda *_: None)
    text = gate.read_text("utf-8")
    assert r["unique"] == 1 and "SECRET" not in text and "Acme" not in text
    pages = json.loads(text)["pages"]
    roles = [s["role"] for s in pages[0]["slots"]]
    assert "chart" in roles and "table" in roles and pages[0]["origin"] == "canvas"


def test_retry_weak_adds_structure_from_polished(tmp_path):
    kb = tmp_path / "kb"
    kb.mkdir()
    state = tmp_path / "old"
    db = kb_polish.db(state)
    sl = {"layout": "stack", "title": "Old weak page", "blocks": [
        {"type": "chart", "chart": "line", "categories": ["a", "b", "c"], "values": [1, 2, 3]},
        {"type": "kpis", "items": [{"label": "x", "value": "1"}]},
    ]}
    db.execute(
        "INSERT INTO polished(ref,status,slide,moment,doc_types,when_to_use,relation,needs,pattern,keywords,look,rounds,source,level,quality,note,at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("old/weak", "weak", json.dumps(sl), "body", "[]", "", "", "[]", "", "", 40, 3, "kb", "page", 4, "look", "now"))
    db.commit()
    db.close()
    gate = tmp_path / "w.json"
    r = kb_structure.export(kb, gate, retry_weak=state, log=lambda *_: None)
    assert r["unique"] == 1
    page = json.loads(gate.read_text("utf-8"))["pages"][0]
    assert page["origin"] == "weak"
    assert any(s.get("role") == "chart" for s in page["slots"])
    assert "Old weak page" not in gate.read_text("utf-8")


def test_unknown_role_becomes_body_and_size_pt_is_kept():
    assert kb_structure._role("banana") == "body"
    assert kb_structure._role("title") == "title"
    boxes = [
        {"x": 0.05, "y": 0.1, "w": 0.9, "h": 0.1, "role": "title", "size_pt": 28, "text": "SECRET"},
        {"x": 0.05, "y": 0.3, "w": 0.9, "h": 0.4,
         "block": {"type": "chart", "chart": "column", "categories": ["a", "b"], "values": [1, 2]}},
    ]
    slots = kb_structure._slots_from_boxes(boxes)
    assert any(s.get("size_pt") == 28 for s in slots)
    assert any(s.get("role") == "chart" and (s.get("chart") or {}).get("kind") == "column" for s in slots)
    assert "SECRET" not in json.dumps(slots)


def test_coerce_chart_object_and_cards_body():
    sl = kb_structure._coerce_slide({"layout": "stack", "title": "t", "blocks": [
        {"type": "chart", "chart": {"kind": "line", "categories": ["a", "b"], "values": [1, 2]}},
        {"type": "cards", "items": [{"title": "A", "body": "Hello"}]},
    ]})
    assert sl["blocks"][0]["chart"] == "line" and sl["blocks"][0]["categories"] == ["a", "b"]
    assert sl["blocks"][1]["items"][0]["text"] == "Hello"
    assert kb_structure._slide_ok(sl)


def test_redraw_page_gives_the_schema_and_refuses_a_bad_slide():
    seen = []

    def ask(prompt, need):
        seen.append(prompt)
        return {"slide": {"layout": "stack", "title": "x",
                          "blocks": [{"type": "chart", "chart": {"kind": "column"}}]}}

    assert kb_structure.redraw_page({"slots": [], "labels": {}}, ask) is None
    assert seen and "blocks[].type" in seen[0] and "Never an object" in seen[0]


def test_redraw_page_keeps_slot_geometry():
    slots = [
        {"role": "title", "box": [0.05, 0.08, 0.9, 0.1], "size_pt": 32},
        {"role": "chart", "box": [0.05, 0.25, 0.45, 0.5], "chart": {"kind": "line", "points": 4}},
        {"role": "table", "box": [0.55, 0.25, 0.4, 0.5], "cols": 3, "n": 2},
    ]

    def ask(prompt, need):
        return {"slide": {"layout": "panels", "title": "Example", "blocks": [
            {"type": "chart", "chart": "line", "categories": ["a", "b", "c", "d"], "values": [1, 2, 3, 4]},
            {"type": "table", "columns": [{"key": "a", "label": "A"}], "rows": [{"a": "1"}]},
        ]}}

    got = kb_structure.redraw_page({"slots": slots, "labels": {}}, ask)
    sl = got["slide"]
    assert sl["layout"] == "canvas"
    xs = {(round(float(b["x"]), 2), round(float(b["y"]), 2)) for b in sl["boxes"]}
    assert (0.05, 0.08) in xs and (0.05, 0.25) in xs and (0.55, 0.25) in xs


def test_via_gemini_uses_a_custom_endpoint(monkeypatch):
    monkeypatch.setattr(provider, "which", lambda: "custom")
    monkeypatch.setattr(provider, "destination", lambda: "custom")
    monkeypatch.setattr(provider, "available", lambda: True)
    assert kb_structure.via("gemini") == "custom"


def test_via_auto_does_not_use_a_custom_endpoint(monkeypatch):
    monkeypatch.setattr(provider, "which", lambda: "custom")
    monkeypatch.setattr(provider, "destination", lambda: "custom")
    monkeypatch.setattr(provider, "available", lambda: True)
    assert kb_structure.via("auto") == "off"
    assert kb_structure.via("custom") == "custom"


def test_via_gemini_without_a_model_stops(tmp_path, monkeypatch):
    monkeypatch.setattr(provider, "which", lambda: "openvault")
    monkeypatch.setattr(provider, "destination", lambda: "openvault")
    monkeypatch.setattr(provider, "available", lambda: False)
    kb = tmp_path / "kb"
    _page(kb, "one", [{"role": "table", "cols": 3, "n": 4}])
    gate = tmp_path / "s.json"
    kb_structure.export(kb, gate, log=lambda *_: None)
    with pytest.raises(kb_structure.StructureError, match="usable Gemini"):
        kb_structure.redraw(gate, tmp_path / "out", via_name="gemini", log=lambda *_: None)


def test_engine_fail_is_not_stored_quality_4(tmp_path, monkeypatch):
    monkeypatch.setattr(kb_structure, "_render_ok", lambda sl: False)
    kb = tmp_path / "kb"
    _page(kb, "one", [{"role": "kpi", "n": 3, "box": [0.05, 0.2, 0.9, 0.06]}])
    gate = tmp_path / "s.json"
    kb_structure.export(kb, gate, log=lambda *_: None)
    got = kb_structure.redraw(gate, tmp_path / "out", via_name="off", log=lambda *_: None)
    assert got["new"] == 0 and got["failed"] == 1
    from deck_engine.studio import kb_fill as K
    rows = K.polished(tmp_path / "out")
    assert not rows


def test_render_ok_reads_engine_fails(monkeypatch):
    sl = kb_structure._native(
        [{"role": "title", "box": [0.05, 0.08, 0.9, 0.1], "size_pt": 28},
         {"role": "chart", "box": [0.05, 0.25, 0.9, 0.55], "chart": {"kind": "column", "points": 4}}],
        {"archetype": "content"}, 0)
    assert sl.get("layout") == "canvas"
    monkeypatch.setattr("deck_engine.engine.preview", lambda *a, **k: {"report": {"fails": 1}})
    assert kb_structure._render_ok(sl) is False
    monkeypatch.setattr("deck_engine.engine.preview", lambda *a, **k: {"report": {"fails": 0}})
    assert kb_structure._render_ok(sl) is True

    def boom(*a, **k):
        raise RuntimeError("no Chrome, Edge or Playwright Chromium found")

    monkeypatch.setattr("deck_engine.engine.preview", boom)
    assert kb_structure._render_ok(sl) is True


def test_a_short_kpi_slot_is_grown_so_it_can_become_a_template():
    sl = kb_structure._native(
        [{"role": "kpi", "n": 3, "box": [0.05, 0.2, 0.9, 0.06]}],
        {"archetype": "content"}, 0)
    assert sl.get("layout") == "canvas"
    kpi = next(b for b in sl["boxes"] if (b.get("block") or {}).get("type") == "kpis")
    assert float(kpi["h"]) >= 0.10
    assert kb_structure._slide_ok(sl)


def test_native_fallback_keeps_slot_geometry():
    slots = [
        {"role": "title", "box": [0.05, 0.08, 0.9, 0.1], "size_pt": 32},
        {"role": "chart", "box": [0.05, 0.25, 0.9, 0.55], "chart": {"kind": "column", "points": 4}},
    ]
    sl = kb_structure._native(slots, {"archetype": "content"}, 0)
    assert kb_structure._slide_ok(sl)
    if sl.get("layout") == "canvas":
        xs = {(round(b["x"], 2), round(b["y"], 2)) for b in sl["boxes"]}
        assert (0.05, 0.08) in xs and (0.05, 0.25) in xs
    else:
        assert sl.get("blocks")

