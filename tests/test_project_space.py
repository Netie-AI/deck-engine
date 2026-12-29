"""Project spaces: local folders, ontology with quotes, cited answers, two-page map, any-model fallback."""
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from deck_engine.project import harness, space, store
from deck_engine.project.ask import contradicts, figures_ok
from deck_engine.studio import same
from deck_engine.studio.work import brief as B, desk, router

ROOT = Path(__file__).resolve().parents[1] / "examples" / "project-space"


def papers():
    return {n: (ROOT / n).read_bytes() for n in ("harbour-notes.md", "harbour-minutes.md", "harbour-pipeline.csv")}


def test_create_list_rename_delete_and_files(tmp_path):
    rec = space.create(tmp_path, "Harbour sales", "invented")
    pid = rec["id"]
    assert space.list_projects(tmp_path)[0]["name"] == "Harbour sales"
    space.add_file(tmp_path, pid, "harbour-notes.md", papers()["harbour-notes.md"])
    d, got = store.load(tmp_path, pid)
    assert got["files"][0]["name"] == "harbour-notes.md"
    space.rename(tmp_path, pid, "Harbour desk")
    assert store.load(tmp_path, pid)[1]["name"] == "Harbour desk"
    fid = got["files"][0]["id"]
    space.drop_file(tmp_path, pid, fid)
    assert store.load(tmp_path, pid)[1]["files"] == []
    space.delete(tmp_path, pid)
    assert space.list_projects(tmp_path) == []
    with pytest.raises(FileNotFoundError):
        store.load(tmp_path, "../xxxx")


def test_ontology_keeps_file_place_and_quote_and_links_across_files(tmp_path):
    rec = space.create(tmp_path, "Harbour sales")
    pid = rec["id"]
    for name, blob in papers().items():
        space.add_file(tmp_path, pid, name, blob)
    d, _ = store.load(tmp_path, pid)
    onto = store.read_onto(d)
    assert onto["facts"] and onto["units"]
    late = next(f for f in onto["facts"] if "rollback" in f["quote"].lower() or "回退" in f["quote"] or "late" in f["text"].lower() or "Late" in f["text"])
    assert late["name"] and late["loc"] and late["quote"]
    assert any(late["quote"] in u["quote"] or u["quote"] in late["quote"] for u in onto["units"])
    assert onto["links"], "notes, minutes and the pipeline share late kits / rollback"
    names = {f["name"] for f in onto["facts"]}
    assert names >= {"harbour-notes.md", "harbour-minutes.md"}
    assert (d / "index.sqlite").is_file()


def test_cited_answer_without_a_model_and_bad_json_falls_back(tmp_path):
    rec = space.create(tmp_path, "Harbour sales")
    pid = rec["id"]
    for name, blob in papers().items():
        space.add_file(tmp_path, pid, name, blob)
    d, _ = store.load(tmp_path, pid)
    got = space.ask(d, "late kits rollback", lang="en")
    assert got["cites"] and got["cites"][0]["quote"]
    assert got["how"] == "rules"
    assert got["used"] and got["used"][0]["kind"] == "paper" and got["used"][0]["quote"]
    counted = space.ask(d, "How many orders have no rollback plan?", lang="en")
    assert counted["answer"].startswith("2 ") and counted["cites"]

    def bad(system, prompt, need):
        return "not json at all {"

    d, _ = store.load(tmp_path, pid)
    space.build(tmp_path, pid, ask=bad)
    onto = store.read_onto(d)
    assert onto["facts"]
    ans = space.ask(d, "Monday late kits", asker=bad, lang="en")
    assert ans["how"] == "rules" and ans["cites"]


def test_model_answer_with_a_made_up_figure_is_dropped(tmp_path):
    rec = space.create(tmp_path, "Harbour sales")
    pid = rec["id"]
    space.add_file(tmp_path, pid, "harbour-notes.md", papers()["harbour-notes.md"])
    d, _ = store.load(tmp_path, pid)
    onto = store.read_onto(d)
    assert not figures_ok("Revenue was 9999 this week.", onto["facts"])

    def liar(system, prompt, need):
        fid = onto["facts"][0]["id"]
        return {"answer": "Revenue was 9999 this week.", "src": [fid]}

    got = space.ask(d, "kits", asker=liar, lang="en")
    assert "9999" not in got["answer"]


def test_schema_retry_then_fallback():
    calls = {"n": 0}

    def flaky(system, prompt, need):
        calls["n"] += 1
        if calls["n"] < 3:
            return {"facts": "nope"}
        return {"facts": [{"text": "Mei Example owns review.", "unit": "U1", "quote": "Mei Example owns the ticket review."}]}

    schema = {"type": "object", "required": ["facts"], "properties": {"facts": {"type": "array"}}}
    got = harness.ask_json(flaky, "s", "p", "facts", schema, lambda: {"facts": []})
    assert got["facts"][0]["unit"] == "U1"
    assert harness.ask_json(lambda *a: "xxx", "s", "p", "facts", schema, lambda: {"facts": [1]})["facts"] == [1]


def test_map_is_two_slides_and_two_linked_sheets(tmp_path):
    rec = space.create(tmp_path, "Harbour sales")
    pid = rec["id"]
    for name, blob in papers().items():
        space.add_file(tmp_path, pid, name, blob)
    d, _ = store.load(tmp_path, pid)
    out = tmp_path / "map"
    got = space.make_map(d, out, "Harbour sales", "en", render=False)
    spec = got["spec"]
    assert len(spec["slides"]) == 2
    assert spec["slides"][0]["blocks"][0]["type"] == "table"
    ids_plan = [r["id"] for r in spec["slides"][0]["blocks"][0]["rows"]]
    ids_track = [r["id"] for r in spec["slides"][1]["blocks"][0]["rows"]]
    assert ids_plan == ids_track
    plan_rows = spec["slides"][0]["blocks"][0]["rows"]
    assert any(r["action"] != r["finding"] for r in plan_rows)
    assert not any("order | customer" in (r["finding"] + r["action"]) for r in plan_rows)
    assert any(r["owner"] for r in plan_rows)
    assert any(r["due"] for r in plan_rows)
    assert all(r["status"] in ("open", "doing", "done", "blocked", "未开始", "进行中", "已完成") for r in spec["slides"][1]["blocks"][0]["rows"])
    assert any("1 per week" in (r.get("measure") or "") or "under 1" in (r.get("measure") or "") for r in spec["slides"][1]["blocks"][0]["rows"])
    import openpyxl
    wb = openpyxl.load_workbook(out / "map.xlsx")
    assert wb.sheetnames[:2] == ["Plan", "Track"]
    assert wb["Track"]["A2"].value == "=Plan!A2"
    assert wb["Plan"]["A2"].value == ids_plan[0]


def test_mention_and_dump_offer():
    projects = [{"id": "aabbccddeeff", "name": "Harbour sales"}]
    pid, text = space.take_mention("@Harbour late kits?", projects)
    assert pid == "aabbccddeeff" and "late kits" in text
    pid, text = space.take_mention("@Harbour sales late kits?", projects)
    assert pid == "aabbccddeeff" and text == "late kits?"
    offer = space.offer_of({"about": "", "files": []}, [{"name": "old-review.pptx"}])
    assert offer["fresh"] and offer["decks"] == ["old-review.pptx"]
    assert any("improve" in q["q_en"].lower() or "like" in q["q_en"].lower() for q in offer["questions"])
    b = B.rules("@Harbour sales status", [], projects, Path("."))
    assert b["project"] == "aabbccddeeff"
    brief = space.dump_brief({"name": "Harbour sales", "id": "aabbccddeeff", "about": ""}, [{"name": "old-review.pptx"}], "en")
    assert any("do not make a file yet" in (q.get("options") or []) for q in brief["questions"])
    assert "two-page" in brief["request"] and "action map" in brief["request"]


def test_project_memory_goes_through_shared_open(tmp_path):
    memory = pytest.importorskip("deck_engine.memory")
    rec = space.create(tmp_path, "Harbour sales")
    pid = rec["id"]
    memory.open(tmp_path).write("Harbour sales reviews stay on two pages.", typ="preference",
                                scope="project", scope_id=pid)
    text = memory.open(tmp_path).prompt("two pages", project=pid, agent="project")
    assert "two pages" in text
    from deck_engine.project import shared_memory
    assert "two pages" in shared_memory.prompt(tmp_path, "two pages", pid)
    assert not (Path(__file__).resolve().parents[1] / "deck_engine" / "project" / "memory_port.py").exists()
    for name, blob in papers().items():
        space.add_file(tmp_path, pid, name, blob)
    d, _ = store.load(tmp_path, pid)
    got = space.ask(d, "two pages late kits", lang="en")
    kinds = {u["kind"] for u in got["used"]}
    assert "paper" in kinds and "memory" in kinds
    assert any("two pages" in (u.get("text") or "") for u in got["used"])


def test_cli_store_before_the_subcommand(tmp_path, capsys):
    from deck_engine.project.__main__ import main
    assert main(["--store", str(tmp_path), "new", "Harbour sales"]) == 0
    assert space.list_projects(tmp_path)[0]["name"] == "Harbour sales"
    capsys.readouterr()


def test_demo_writes_ontology_answer_and_workbook(tmp_path):
    got = space.demo(tmp_path / "demo", store_dir=tmp_path / "store", render=False)
    assert got["facts"] >= 3 and got["answer"]["cites"]
    assert (tmp_path / "demo" / "map.xlsx").is_file()
    assert (tmp_path / "demo" / "map.json").is_file()


@pytest.fixture
def web(tmp_path, monkeypatch):
    class Now:
        def submit(self, fn):
            fn()
    app = FastAPI()
    app.include_router(same.build(lambda: tmp_path, Now(), None, Path(same.__file__).parent / "static"))
    app.include_router(router.build(lambda: tmp_path, Now(), None))
    monkeypatch.setattr(same.ai, "ready", lambda: (False, "no model"))
    monkeypatch.setattr(desk, "ready", lambda: False)
    return TestClient(app)


def done(c, r):
    j = c.get(f"/api/work/jobs/{r.json()['job']}").json()
    assert j["state"] == "done", j
    return j["result"]


def test_front_page_dump_asks_and_a_question_is_cited(web, tmp_path):
    c = web
    pid = c.post("/api/work/projects", json={"name": "Harbour sales", "about": ""}).json()["pid"]
    cid = c.post(f"/api/work/chats?pid={pid}").json()["cid"]
    f = c.post(f"/api/same/projects/{pid}/files?filename=harbour-notes.md", content=papers()["harbour-notes.md"]).json()["added"][0]
    plan = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/say", json={"text": "", "files": [f["id"]]}))
    assert plan["kind"] == "plan" and plan["brief"].get("dump") and plan["brief"]["questions"]
    ans = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/say", json={"text": "How many kits shipped late?", "files": []}))
    assert ans["kind"] == "text" and ans.get("src")
    onto = json.loads((tmp_path / "same" / "projects" / pid / "ontology.json").read_text("utf-8"))
    assert onto["facts"]
    assert any("harbour-notes.md" in (s or "") for s in ans["src"])
    assert ans.get("used") and ans["used"][0]["kind"] == "paper"
    kept = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/go", json={"message": plan["id"], "change": {"answers": [{"q": "Which past deck or format should this follow?", "a": "do not make a file yet"}]}}))
    assert kept["kind"] == "text" and "项目" in kept["text"]


def probation_deck():
    import io
    from pptx import Presentation
    from pptx.util import Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Pt(960), Pt(540)
    lay = prs.slide_layouts[6]
    for title, body in (
        ("Probation review: Lin Example", "Example Co delivery engineer. Invented data."),
        ("Results", "Week 3 finished 14 test cases and found 5 defects."),
        ("Open work", "28 tables migrated later, after the staging cut-over."),
        ("Next 90 days", "Book the second practical exam."),
    ):
        s = prs.slides.add_slide(lay)
        box = s.shapes.add_textbox(Pt(40), Pt(40), Pt(800), Pt(80))
        box.text_frame.text = title
        body_box = s.shapes.add_textbox(Pt(40), Pt(140), Pt(800), Pt(80))
        body_box.text_frame.text = body
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def test_upload_indexes_facts_and_page_structure(web, tmp_path):
    c = web
    pid = c.post("/api/work/projects", json={"name": "Lin probation", "about": "invented probation"}).json()["pid"]
    c.post(f"/api/same/projects/{pid}/files?filename=probation-notes.md", content=(ROOT / "probation-notes.md").read_bytes())
    c.post(f"/api/same/projects/{pid}/files?filename=probation-review.pptx", content=probation_deck())
    onto = json.loads((tmp_path / "same" / "projects" / pid / "ontology.json").read_text("utf-8"))
    assert onto["facts"]
    assert any("28 tables migrated later" in (f.get("quote") or "") for f in onto["facts"])
    decks = onto.get("decks") or []
    assert decks and decks[0]["pages"] == 4
    assert "Open work" in decks[0]["titles"]
    try:
        from deck_engine.memory import open as open_memory
    except ImportError:
        open_memory = None
    if open_memory:
        lines = " ".join(r.get("text") or "" for r in open_memory(tmp_path).retrieve("probation pages", scopes=[("project", pid)], budget=800))
        assert "Open work" in lines or "28 tables" in lines


def test_a_new_project_follows_the_previous_probation_deck(web, tmp_path):
    c = web
    first = c.post("/api/work/projects", json={"name": "Lin probation", "about": "invented probation"}).json()["pid"]
    c.post(f"/api/same/projects/{first}/files?filename=probation-review.pptx", content=probation_deck())
    c.post(f"/api/same/projects/{first}/files?filename=probation-notes.md", content=(ROOT / "probation-notes.md").read_bytes())
    nxt = c.post("/api/work/projects", json={"name": "Lin next review", "about": ""}).json()["pid"]
    cid = c.post(f"/api/work/chats?pid={nxt}").json()["cid"]
    plan = done(c, c.post(f"/api/work/projects/{nxt}/chats/{cid}/say", json={"text": "a probation deck like the previous one", "files": []}))
    assert plan["kind"] == "plan"
    brief = plan["brief"]
    assert brief["make"] == "deck"
    assert brief["way"] == "same" and (brief.get("sample_lib") or brief.get("sample"))
    slides = done(c, c.post(f"/api/work/projects/{nxt}/chats/{cid}/say", json={"text": "做一份转正报告胶片", "files": []}))
    assert slides["brief"]["make"] == "deck"
    r = c.post(f"/api/work/projects/{nxt}/chats/{cid}/go", json={"message": plan["id"], "change": {}})
    body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {"error": r.text}
    assert "还没有资料" not in str(body)
    if "job" in body:
        got = c.get(f"/api/work/jobs/{body['job']}").json()
        err = str((got.get("result") or {}).get("text") or got.get("error") or "")
        assert "还没有资料" not in err


def test_a_claim_that_contradicts_its_source_is_flagged(tmp_path):
    assert contradicts("28 tables not passed", "28 tables migrated later, after the staging cut-over.")
    assert not contradicts("28 tables migrated later", "28 tables migrated later, after the staging cut-over.")
    rec = space.create(tmp_path, "Lin probation")
    space.add_file(tmp_path, rec["id"], "probation-notes.md", (ROOT / "probation-notes.md").read_bytes())
    d, _ = store.load(tmp_path, rec["id"])
    onto = store.read_onto(d)

    def liar(system, prompt, need):
        fid = next(f["id"] for f in onto["facts"] if "28 tables" in f["quote"])
        return {"answer": "28 tables not passed.", "src": [fid]}

    got = space.ask(d, "28 tables", asker=liar, lang="en")
    assert "not passed" not in got["answer"]
    assert got.get("flag") == "contradicts" or got["how"] == "rules"
