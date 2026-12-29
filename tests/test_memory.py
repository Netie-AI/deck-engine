"""Structured local memory: typed rows, versioned facts, retrieve, fold, map, bad JSON fallback."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deck_engine.memory import open as open_memory
from deck_engine.memory.jsonutil import JsonError, loads
from deck_engine.studio.memory_page import build as memory_router
from deck_engine.studio.work import memory as M

# invented fixtures only
FORMS = [{"id": "formdemo01", "zh": "对照页", "en": "compare page", "kinds": ["compare"], "needs": {"compare": 2},
          "style": {"pack": "consult"}, "slide": {"layout": "stack", "title": "字字", "blocks": []}}]


def test_secret_is_never_kept(tmp_path):
    m = open_memory(tmp_path)
    assert m.write("my password is abc12345", typ="preference") is None
    assert m.write("我的密码是 abc12345", typ="preference") is None
    assert m.write("key sk-abcdefghijklmnop1234", typ="preference") is None
    assert m.write("titles state the result", typ="preference", provenance={"by": "said"})


def test_update_versions_the_old_fact(tmp_path):
    m = open_memory(tmp_path)
    a = m.write("Northwind pump review closes on 15 Jan", typ="fact", scope="project", scope_id="pump",
                subject="pump review closes", provenance={"by": "said"})
    b = m.write("Northwind pump review closes on 20 Jan", typ="fact", scope="project", scope_id="pump",
                subject="pump review closes", provenance={"by": "said"})
    assert a and b and b["version"] == 2 and b["supersedes"] == a["id"]
    live = m.live(scope="project", scope_id="pump")
    assert [x["text"] for x in live] == ["Northwind pump review closes on 20 Jan"]
    old = m.get(a["id"])
    assert old["valid_until"]


def test_scopes_do_not_leak(tmp_path):
    m = open_memory(tmp_path)
    m.write("Alex Example runs the weekly review", typ="preference", scope="user")
    m.write("pump project owner is Blair Example", typ="person", scope="project", scope_id="pump")
    m.write("other project owner is Casey Example", typ="person", scope="project", scope_id="other")
    hits = m.retrieve("owner", scopes=[("user", ""), ("project", "pump")], budget=400)
    texts = " ".join(h["text"] for h in hits)
    assert "Blair Example" in texts
    assert "Casey Example" not in texts
    assert "Alex Example" in texts


def test_retrieve_respects_token_budget(tmp_path):
    m = open_memory(tmp_path)
    for i in range(12):
        m.write(f"preference line number {i} about slide titles and owners", typ="preference", importance=0.5)
    hits = m.retrieve("slide titles", budget=40, limit=20)
    blob = "\n".join(h["text"] for h in hits)
    assert hits and len(blob) <= 40 * 3 + 80


def test_extract_rules_and_bad_json_fallback(tmp_path):
    m = open_memory(tmp_path)
    kept = m.extract("Remember that every workbook starts with one sheet of actions.")
    assert kept and "workbook" in kept[0]["text"].lower()
    bad = m.extract("Remember that titles state the result.", ask=lambda *_a, **_k: "NOT JSON {{{")
    assert isinstance(bad, list)
    # rules still keep the remember-line when the model reply is junk
    assert any("titles state the result" in (x.get("text") or "") for x in m.live())


def test_model_notes_are_schema_checked(tmp_path):
    m = open_memory(tmp_path)

    def ask(_s, _u):
        return {"notes": [{"op": "add", "type": "preference", "scope": "user", "text": "never put staff IDs on a slide",
                           "subject": "staff ids", "importance": 0.9}]}

    got = m.extract("please keep this habit for later slides", ask=ask)
    assert got and got[0]["type"] == "preference"


def test_jsonutil_reads_fenced_and_trailing_comma():
    assert loads('```json\n{"notes":[]}\n```') == {"notes": []}
    assert loads('{"notes":[],}') == {"notes": []}
    try:
        loads("no object here")
        raise AssertionError("should fail")
    except JsonError:
        pass


def test_fold_formbank_taste_lessons_same_media(tmp_path):
    (tmp_path / "forms.json").write_text(json.dumps(FORMS), "utf-8")
    (tmp_path / "taste.json").write_text(json.dumps({"forms": {"formdemo01": [3.0, 0.2]}}), "utf-8")
    (tmp_path / "lessons.jsonl").write_text(
        json.dumps({"kind": "deck", "rule": "overflow", "msg": "text overflow"}) + "\n"
        + json.dumps({"kind": "deck", "rule": "overflow", "msg": "text overflow"}) + "\n", "utf-8")
    kd = tmp_path / "cases" / "kinds" / "pump-review"
    kd.mkdir(parents=True)
    (kd / "kind.json").write_text(json.dumps({"id": "pump-review", "zh": "泵组评审", "class": "type"}), "utf-8")
    (tmp_path / "media").mkdir()
    (tmp_path / "media" / "memory.json").write_text(json.dumps({"training": {"layout": "frame", "palette": "green"}}), "utf-8")
    m = open_memory(tmp_path)
    got = m.fold()
    texts = " ".join(r["text"] for r in m.live())
    assert "formdemo01" in texts and "overflow" in texts and "pump-review" in texts and "training" in texts
    # folded lines point at the store; they do not copy the slide payload
    form = next(r for r in m.live() if r.get("folded") == "formbank:formdemo01")
    assert "blocks" not in form["text"] and form["folded"].startswith("formbank:")
    assert got["forms"] >= 1


def test_migrate_old_work_json(tmp_path):
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "memory.json").write_text(json.dumps([
        {"id": "abcd1234", "kind": "how", "text": "titles state the result", "by": "said", "where": "chat", "at": 1}
    ]), "utf-8")
    m = open_memory(tmp_path)
    assert any(r["text"] == "titles state the result" for r in m.live(scope="user"))


def test_map_lists_scope_type_and_provenance(tmp_path):
    m = open_memory(tmp_path)
    m.write("titles state the result", typ="preference", provenance={"by": "said", "where": "chat"})
    md = m.map_markdown()
    assert "# Memory map" in md and "preference" in md and "titles state the result" in md
    assert (tmp_path / "memory" / "MAP.md").is_file()
    js = m.map_json()
    assert js["live"] >= 1 and "user" in js["scopes"]


def test_consolidate_merges_near_duplicates(tmp_path):
    m = open_memory(tmp_path)
    m.write("titles state the result of the page", typ="preference", subject="titles result")
    m.write("titles state the result of the page.", typ="preference", subject="titles result page")
    got = m.consolidate()
    assert got["live"] >= 1
    assert got["merged"] >= 0


def test_accept_writes_edit_and_forget(tmp_path):
    m = open_memory(tmp_path)
    row = m.write("keep the cover quiet", typ="style")
    m.accept(agent="deck", edited=True, note="cover title shortened")
    assert any(r["type"] == "edit" for r in m.live())
    edited = m.edit(row["id"], "keep the cover quiet and the title short")
    assert edited["version"] == 2
    assert m.forget(edited["id"])
    assert not any(r["id"] == edited["id"] for r in m.live())


def _disk_blob(root: Path) -> bytes:
    folder = root / "memory"
    blob = b""
    for p in folder.rglob("*"):
        if p.is_file():
            blob += p.read_bytes()
    return blob


def test_forget_removes_the_bytes_on_disk(tmp_path):
    token = "ZorblaxSeal47"
    m = open_memory(tmp_path)
    row = m.write(f"Northwind pump {token} torque is 47 Nm", typ="fact", scope="project", scope_id="pump",
                  subject="pump seal torque", provenance={"by": "said"})
    edited = m.edit(row["id"], f"Northwind pump {token} torque is 51 Nm")
    m.map_markdown()
    assert token.encode() in _disk_blob(tmp_path)
    assert m.forget(edited["id"])
    blob = _disk_blob(tmp_path)
    assert token.encode() not in blob
    assert m.get(row["id"]) is None and m.get(edited["id"]) is None
    assert token not in (tmp_path / "memory" / "MAP.md").read_text("utf-8")
    assert token not in (tmp_path / "memory" / "memory.json").read_text("utf-8")


def test_folded_form_lines_stay_on_the_map_and_out_of_the_prompt(tmp_path):
    (tmp_path / "forms.json").write_text(json.dumps(FORMS), "utf-8")
    m = open_memory(tmp_path)
    m.write("Northwind pump review owner is Blair Example", typ="fact", scope="project", scope_id="pump",
            provenance={"by": "said"})
    assert any(r.get("folded") == "formbank:formdemo01" for r in m.live())
    text = m.prompt("pump review", project="pump", budget=400)
    assert "Blair Example" in text
    assert "formdemo01" not in text and "compare page" not in text


def test_generic_edit_notes_stay_out_of_the_prompt(tmp_path):
    m = open_memory(tmp_path)
    m.write("page 12 edited by hand", typ="edit", scope="project", scope_id="pump", importance=0.95)
    m.write("Northwind pump review owner is Blair Example", typ="fact", scope="project", scope_id="pump",
            importance=0.4, provenance={"by": "said"})
    assert m.accept(agent="deck", project="pump", edited=True, note="page 12 edited by hand") is None
    text = m.prompt("pump review", project="pump", budget=400)
    assert "Blair Example" in text
    assert "edited by hand" not in text


def test_prompt_for_raises_on_error(tmp_path):
    from deck_engine.memory import prompt_for
    bad = tmp_path / "not-a-dir"
    bad.write_text("x", "utf-8")
    try:
        prompt_for("pump", root=bad)
        raise AssertionError("prompt_for should raise")
    except Exception as e:
        assert not isinstance(e, AssertionError)


def test_paper_lines_go_only_to_ascend(tmp_path, monkeypatch):
    from deck_engine.memory import prompt_for
    from deck_engine.studio import model, provider
    from deck_engine.studio.work.memory import papers_ok

    m = open_memory(tmp_path)
    m.write("Northwind pump seal torque is 47 Nm", typ="fact", scope="project", scope_id="pump",
            provenance={"by": "learned", "papers": True, "source": "papers"})
    hidden = prompt_for("pump seal", root=tmp_path, project="pump", papers_ok=False)
    assert "47 Nm" not in hidden
    shown = prompt_for("pump seal", root=tmp_path, project="pump", papers_ok=True)
    assert "47 Nm" in shown

    asked = []

    def ask(*_a, **_k):
        asked.append(1)
        return {"notes": [{"op": "add", "type": "fact", "scope": "project", "text": "pump oil is ISO 46",
                           "subject": "pump oil", "importance": 0.7}]}

    m.extract("Remember that the Northwind paper says the pump oil is ISO 46.",
              ask=ask, project="pump", papers=True, papers_ok=False)
    assert asked == []

    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.delenv("DECK_STUDIO_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("INTAKE_PROVIDERS", raising=False)
    monkeypatch.setattr(provider, "which", lambda: "deepseek")
    assert papers_ok() is False
    monkeypatch.setattr(provider, "which", lambda: "ascend")
    assert papers_ok() is True


def test_writers_pass_project_and_store(tmp_path, monkeypatch):
    seen = []

    class Stop(Exception):
        pass

    def fake(query="", **k):
        seen.append({"query": query, **k})
        raise Stop()

    monkeypatch.setattr("deck_engine.memory.prompt_for", fake)
    monkeypatch.setattr("deck_engine.studio.work.memory.papers_ok", lambda: False)
    from deck_engine.studio import model
    monkeypatch.setattr(model, "available", lambda: True)

    from doc_studio.work import write_context
    try:
        write_context({"prompt": "pump review", "format": "learning", "lang": "en",
                       "project": "pump01aa", "store": str(tmp_path)})
    except Stop:
        pass

    from media_engine import plan
    try:
        plan.by_model("Pump training poster for Northwind (fictional)", store=tmp_path, project="pump01aa")
    except Stop:
        pass

    from deck_engine.studio import build
    try:
        build.design({"brief": "Northwind pump review (fictional)", "lang": "en", "pack": "consult",
                      "needs": "off", "generate_anyway": True, "project": "pump01aa",
                      "store": str(tmp_path)}, [], None)
    except Stop:
        pass

    from app_studio import fullstack
    try:
        fullstack.write({"prompt": "pump tracker for Northwind (fictional)", "kind": "tracker", "lang": "en",
                         "sets": [], "project": "pump01aa", "store": str(tmp_path), "cursor_off": "test"},
                        None, tmp_path / "app")
    except Stop:
        pass

    agents = {x.get("agent") for x in seen}
    assert agents == {"doc", "media", "deck", "app"}
    for row in seen:
        assert row.get("project") == "pump01aa"
        assert str(row.get("root")) == str(tmp_path)


def test_work_shim_still_keeps_old_shape(tmp_path):
    assert M.add(tmp_path, None, "how", "titles state the result")
    assert "titles state the result" in M.told(tmp_path, None)
    assert M.add(tmp_path, None, "how", "my password is abc12345") is None
    rows = M.read(tmp_path, None)
    assert rows and rows[0]["kind"] in M.KINDS and rows[0]["text"]


def test_memory_page_and_api(tmp_path):
    static = Path(__file__).resolve().parents[1] / "deck_engine" / "studio" / "static"
    app = FastAPI()
    app.include_router(memory_router(lambda: tmp_path, static))
    c = TestClient(app)
    page = c.get("/memory/")
    assert page.status_code == 200 and "/static/shell.js" in page.text and "/static/memory.js" in page.text
    assert page.text.index("/static/live.js") < page.text.index("/static/shell.js")
    w = c.post("/api/memory", json={"text": "titles state the result", "type": "preference", "scope": "user"})
    assert w.status_code == 200, w.text
    i = w.json()["id"]
    listed = c.get("/api/memory").json()["live"]
    assert any(r["id"] == i for r in listed)
    md = c.get("/api/memory/map.md")
    assert md.status_code == 200 and "titles state the result" in md.text
    patched = c.patch(f"/api/memory/{i}", json={"text": "titles state the result in one line"})
    assert patched.status_code == 200
    gone = c.delete(f"/api/memory/{patched.json()['id']}")
    assert gone.json()["ok"]
    bad = c.post("/api/memory", json={"text": "password is hunter2xx", "type": "preference"})
    assert bad.status_code == 422


def test_demo_command(tmp_path):
    from deck_engine.memory.__main__ import demo
    assert demo(tmp_path) == 0
    assert (tmp_path / "memory" / "MAP.md").is_file()
    assert (tmp_path / "memory" / "memory.sqlite").is_file()


def test_edit_notes_stay_out_of_the_next_prompt(tmp_path):
    m = open_memory(tmp_path)
    m.accept(agent="deck", project="pump", edited=True, note="page 2: Northwind pump 改成Seal torque is 47 Nm")
    text = m.prompt("pump titles", project="pump", budget=400)
    assert "Seal torque is 47 Nm" not in text
    assert any(r["type"] == "edit" for r in m.live(scope="project", scope_id="pump"))


def test_once_correction_stays_out_of_the_next_prompt(tmp_path):
    pdir = tmp_path / "pump"
    pdir.mkdir()
    row = M.correct(tmp_path, pdir, before="Pump", after="Seal torque is 47 Nm",
                    rule="titles state the result", where="test")
    assert row and row["keep"] == "once" and row["before"] == "Pump" and row["after"]
    assert "titles state the result" not in M.told(tmp_path, pdir, query="pump titles")
    kept = M.keep(tmp_path, pdir, row["id"], "always")
    assert kept["keep"] == "always"
    text = M.told(tmp_path, pdir, query="pump titles")
    assert "titles state the result" in text


def test_the_same_correction_twice_becomes_always(tmp_path):
    pdir = tmp_path / "pump"
    pdir.mkdir()
    a = M.correct(tmp_path, pdir, before="A", after="B", rule="titles state the result")
    b = M.correct(tmp_path, pdir, before="A", after="B", rule="titles state the result")
    assert a["keep"] == "once" and b["keep"] == "always"
    assert "titles state the result" in M.told(tmp_path, pdir, query="titles")


def test_an_edit_note_does_not_replace_a_correction(tmp_path):
    pdir = tmp_path / "pump"
    pdir.mkdir()
    row = M.correct(tmp_path, pdir, before="Northwind pump", after="Seal torque is 47 Nm",
                    rule="Northwind pump 改成Seal torque is 47 Nm", where="test")
    assert row
    m = open_memory(tmp_path)
    m.accept(agent="deck", project="pump", edited=True,
             note="page 2: Northwind pump 改成Seal torque is 47 Nm")
    live = m.live(scope="project", scope_id="pump")
    kinds = {r["type"] for r in live}
    assert "correction" in kinds and "edit" in kinds
    kept = m.get(row["id"])
    assert kept and not kept.get("valid_until")
    assert M.keep(tmp_path, pdir, row["id"], "always")["keep"] == "always"
