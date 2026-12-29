"""A light model makes the same kind of file three times. A correction kept as always on file 1 is already in file 2.

Invented data only. The stub writes a topic title unless memory says Always.
"""
from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deck_engine.studio import same
from deck_engine.studio.work import router
from tests.test_work import done

PAPER = """# Northwind pump review (fictional)
Seal torque on the Northwind pump is 47 Nm.
Blair Example owns the review. The review closes on 15 Jan.
Three seals leaked in December. The spare kit is on order.
"""

RULE = "titles state the result"
TOPIC = "Northwind pump"
RESULT = "Seal torque is 47 Nm"


def light(system, prompt, _n, need):
    follow = "- Always:" in (prompt or "") or RULE in (prompt or "")
    title = RESULT if follow else TOPIC
    if need == "make":
        return {"make": "deck", "title": "Northwind pump review", "about": "pump", "request": "make a pump review deck",
                "kind": "", "way": "new", "sample": "", "project": "", "why": "", "lang": "en", "questions": []}
    if need == "items":
        ln = [x.split(" ", 1) for x in prompt.splitlines() if x.startswith("L") and " " in x]
        return {"items": [{"type": "info", "text": t, "when": "", "src": [i]} for i, t in ln]} if ln else {"items": []}
    if need == "pages":
        return {"title": "Northwind pump review", "subtitle": "fictional", "meta": [], "asks": [],
                "pages": [{"chapter": "Seal", "title": title, "point": "torque", "facts": ["H1", "H2", "H3", "H4"],
                           "shows": ["points"], "pics": []}]}
    if need == "blocks":
        src = ["H1", "H2", "H3", "H4"]
        return {"title": title, "subtitle": "fictional", "message": title, "takeaway": "Blair Example owns the review",
                "notes": "", "blocks": [
                    {"type": "cards", "title": title, "src": src, "items": [
                        {"title": "Torque", "text": "Seal torque on the Northwind pump is 47 Nm"},
                        {"title": "Owner", "text": "Blair Example owns the review, closes on 15 Jan"},
                        {"title": "Leaks", "text": "Three seals leaked in December, spare kit on order"}]}]}
    if need == "do":
        return {"do": "pages", "pages": [2], "say": "change page 2"}
    if need == "calls":
        return {"calls": [], "say": "", "done": True}
    if need == "answer":
        return {"answer": "Seal torque is 47 Nm.", "src": ["H1"]}
    return {need: []}


def _client(tmp_path, monkeypatch):
    class Now:
        def submit(self, fn):
            fn()
    app = FastAPI()
    app.include_router(same.build(lambda: tmp_path, Now(), None, __import__("pathlib").Path(same.__file__).parent / "static"))
    app.include_router(router.build(lambda: tmp_path, Now(), None))
    monkeypatch.setattr(same.ai, "ready", lambda: (True, "ascend"))
    monkeypatch.setattr("deck_engine.studio.kb_fill.ask", light)
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    return TestClient(app)


def _titles(tmp_path, pid, rid):
    g = json.loads((tmp_path / "same" / "projects" / pid / "runs" / rid / "pages.json").read_text("utf-8"))
    return [p.get("title") or "" for p in g.get("pages") or []]


def _make(c, pid, cid, file_id):
    base = f"/api/work/projects/{pid}"
    plan = done(c, c.post(f"{base}/chats/{cid}/say", json={"text": "make a pump review deck", "files": [file_id]}))
    assert plan["kind"] == "plan"
    out = done(c, c.post(f"{base}/chats/{cid}/go", json={"message": plan["id"], "change": {}}))
    return out["run"]


def test_always_correction_from_file_1_is_already_in_file_2(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch)
    ch = c.post("/api/work/chats").json()
    pid, cid = ch["pid"], ch["cid"]
    fid = c.post(f"/api/same/projects/{pid}/files?filename=pump.md", content=PAPER.encode()).json()["added"][0]["id"]

    rid1 = _make(c, pid, cid, fid)
    t1 = _titles(tmp_path, pid, rid1)
    assert t1 and all(RESULT not in t for t in t1), t1

    edited = done(c, c.post(f"/api/work/projects/{pid}/runs/{rid1}/edit",
                            json={"chat": cid, "page": 2, "sets": [{"at": ["title"], "v": RESULT}]}))
    assert edited.get("ask_keep") and edited["ask_keep"]["keep"] == "once"
    assert edited["ask_keep"]["before"] and edited["ask_keep"]["after"] and edited["ask_keep"]["rule"]
    kept = c.post(f"/api/work/memory/{edited['ask_keep']['id']}/keep",
                  json={"keep": "always", "project": pid, "chat": cid, "message": edited["id"]})
    assert kept.status_code == 200 and kept.json()["keep"] == "always"

    ch2 = c.post(f"/api/work/chats?pid={pid}").json()
    rid2 = _make(c, pid, ch2["cid"], fid)
    t2 = _titles(tmp_path, pid, rid2)
    assert any(RESULT in t for t in t2), t2

    ch3 = c.post(f"/api/work/chats?pid={pid}").json()
    rid3 = _make(c, pid, ch3["cid"], fid)
    t3 = _titles(tmp_path, pid, rid3)
    assert any(RESULT in t for t in t3), t3


def test_only_this_time_is_not_applied_to_the_next_file(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch)
    ch = c.post("/api/work/chats").json()
    pid, cid = ch["pid"], ch["cid"]
    fid = c.post(f"/api/same/projects/{pid}/files?filename=pump.md", content=PAPER.encode()).json()["added"][0]["id"]
    rid1 = _make(c, pid, cid, fid)
    edited = done(c, c.post(f"/api/work/projects/{pid}/runs/{rid1}/edit",
                            json={"chat": cid, "page": 2, "sets": [{"at": ["title"], "v": RESULT}]}))
    assert edited["ask_keep"]["keep"] == "once"
    ch2 = c.post(f"/api/work/chats?pid={pid}").json()
    rid2 = _make(c, pid, ch2["cid"], fid)
    t2 = _titles(tmp_path, pid, rid2)
    assert t2 and all(RESULT not in t for t in t2), t2
