"""App Studio with the shared studio model (no Cursor key): the model writes app.json from the same prompt pack,
the studio governs it and sends repair lines back through model.ask, and the UI is told which writer it was.

A fake OpenAI-compatible server on 127.0.0.1 stands in for the Ascend Model Plaza (ASCEND_API_KEY). It answers
the way direct providers do without json_schema: JSON in a fence, after prose, or after a <think> block.
Fictional data only, no network, no live key.
"""
import json

import pytest

from deck_engine.studio import model, provider
from test_app_studio import CSV, VISITS_SPEC, _wait
from test_studio_provider import DIRECT_NAMES, _handler, _reply, _serve

from app_studio import cursor, fullstack

KEY = "test-not-a-real-key"


@pytest.fixture
def plaza(monkeypatch):
    """Point the Ascend provider at a fake server; `answer(rec)` returns the reply text for each request."""
    for n in DIRECT_NAMES + ("OPENVAULT_KEY", "OPENVAULT_URL", "OPENVAULT_BASE_URL", "DECK_STUDIO_CURSOR", "CURSOR_API_KEY"):
        monkeypatch.delenv(n, raising=False)
    seen, box = [], {}
    srv = _serve(_handler(seen, lambda rec: _reply(box["answer"](rec))))
    monkeypatch.setenv("ASCEND_API_KEY", KEY)
    monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1")
    try:
        yield seen, box
    finally:
        srv.shutdown()


@pytest.fixture
def client(tmp_path, monkeypatch, policy, plaza):
    from fastapi.testclient import TestClient

    from deck_engine.studio import app as studio
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    return TestClient(studio.create_app()), plaza[0], plaza[1]


def _sys(rec):
    return rec["body"]["messages"][0]["content"]


def _user(rec):
    return rec["body"]["messages"][-1]["content"]


def test_writer_order_cursor_then_model_then_rules(plaza, monkeypatch):
    assert provider.which() == "ascend" and model.available() and not cursor.available()
    w = fullstack.writer()
    assert w == {"by": "model", "label": "Ascend Model Plaza model (deepseek-v4.1-flash)", "why": ""}
    w = fullstack.writer({"cursor_off": "x"})
    assert w["by"] == "model" and w["why"] == ""                     # no Cursor key: nothing was passed over
    monkeypatch.setenv("CURSOR_API_KEY", "c")
    assert fullstack.writer()["by"] == "cursor"                      # Cursor stays first when its key is set
    w = fullstack.writer({"cursor_off": "403 no-repo agents"})
    assert w["by"] == "model" and "Cursor did not answer earlier (403 no-repo agents)" == w["why"]
    monkeypatch.delenv("CURSOR_API_KEY")
    monkeypatch.delenv("ASCEND_API_KEY")
    assert fullstack.writer() == {"by": "rules", "label": "rules floor", "why": "no Cursor key and no model key"}


def test_model_writes_repairs_revises_and_reviews_the_app(client):
    """understand, build (bad spec -> repair -> good spec), panel and a change in words, all through the fake
    plaza with wrapped JSON; the version says who wrote it."""
    c, seen, box = client
    bad = json.loads(json.dumps(VISITS_SPEC))
    bad["queries"]["kpi"]["sql"] = bad["queries"]["kpi"]["sql"].replace("issues_found) AS issues", "issue_count) AS issues")
    changed = json.loads(json.dumps(VISITS_SPEC))
    changed["app"]["title"] = "Site visits and issues"

    def answer(rec):
        s, u = _sys(rec), _user(rec)
        if s.startswith("You are the analyst inside an app studio"):
            return "```json\n" + json.dumps({"summary": "A tracker of 8 site visits.", "app": {"title": "Site visits", "kind": "tracker",
                                             "lang": "en", "purpose": "Track visits"}, "files": [], "data": [],
                                             "questions": [{"id": "x", "question": "Who updates it?", "options": ["Me", "A team"]}]}) + "\n```"
        if "review panel for a small web app" in s:
            return "Here is the review.\n" + json.dumps({"score": 81, "verdict": "pass", "summary": "Clear.", "criteria": [],
                                                         "questions": [], "fixes": [{"slide": 1, "problem": "No filter", "fix": "Add a region filter"}]})
        assert s.startswith(fullstack.SYSTEM) and "JSON Schema" in s
        if "## Change requested" in u:
            assert "You are the app designer inside App Studio" in u and '"title": "Site visits"' in u   # stateless: the pack comes along
            return "<think>rename it {title}</think>\n" + json.dumps({"spec": changed, "notes": "renamed", "gaps": []})
        if "The studio built your app.json" in u:
            assert "issue_count" in u and "## Your last app.json" in u and "You are the app designer inside App Studio" in u
            return "<think>the column is issues_found {not issue_count}</think>```json\n" + json.dumps({"spec": VISITS_SPEC, "notes": "fixed", "gaps": []}) + "\n```"
        assert u.startswith("You are the app designer inside App Studio") and "## The user's datasets" in u and "Who updates it?" in u
        return "Sure! Here is app.json:\n```json\n" + json.dumps({"spec": bad, "notes": "a tracker", "gaps": ["no engineer phone numbers"]}) + "\n```\nDone."
    box["answer"] = answer

    info = c.get("/api/app/info").json()
    assert info["writer"] == {"by": "model", "label": "Ascend Model Plaza model (deepseek-v4.1-flash)"}
    assert info["model"]["provider"] == "ascend" and KEY not in json.dumps(info)
    pid = c.post("/api/app/projects").json()["id"]
    c.post(f"/api/app/projects/{pid}/files?filename=site-visits.csv", content=CSV)
    j = _wait(c, c.post(f"/api/app/projects/{pid}/start", json={"prompt": "A tracker for these site visits"}).json()["job"])
    assert j["status"] == "done", j
    assert j["stages"][1]["detail"] == "1 question(s) from the Ascend Model Plaza model (deepseek-v4.1-flash)"
    und = c.get(f"/api/app/projects/{pid}").json()["understanding"]
    assert und["by"] == "model" and und["writer"].startswith("Ascend") and und["questions"][0]["question"] == "Who updates it?"
    j = _wait(c, c.post(f"/api/app/projects/{pid}/build", json={"answers": {"q1": "Me"}}).json()["job"])
    assert j["status"] == "done", j
    assert "queries from the Ascend Model Plaza model (deepseek-v4.1-flash)" in json.dumps(j["stages"])
    v = c.get(f"/api/app/versions/{j['result']['version']}").json()
    assert v["by"] == "model" and v["writer"] == "Ascend Model Plaza model (deepseek-v4.1-flash)" and v["label"].startswith("Built by the Ascend")
    assert v["rounds"] == 1 and v["fails"] == 0, v["issues"]
    assert v["gaps"] == ["no engineer phone numbers"]
    rows = c.get(v["preview"] + "api/q/by_region").json()["rows"]
    assert sum(r["issues"] for r in rows) == 13
    j = _wait(c, c.post(f"/api/app/versions/{v['id']}/panel").json()["job"])
    assert j["result"]["panel"]["by"] == "model" and j["result"]["panel"]["score"] == 81
    j = _wait(c, c.post(f"/api/app/versions/{v['id']}/panel/fix", json={"picks": [0]}).json()["job"])
    assert j["status"] == "done", j
    v3 = c.get(f"/api/app/versions/{j['result']['version']}").json()
    assert v3["title"] == "Site visits and issues" and v3["by"] == "model"
    bodies = [r["body"] for r in seen]
    assert all(b["model"] == "deepseek-v4.1-flash" and b["response_format"] == {"type": "json_object"} for b in bodies)
    assert all(r["auth"] == f"Bearer {KEY}" and "role" not in r["body"] for r in seen)


def test_a_model_that_returns_no_spec_falls_to_rules_and_says_so(client):
    c, _seen, box = client
    box["answer"] = lambda rec: ("I cannot help with that." if "You are the app designer" in _user(rec) else
                                 json.dumps({"summary": "ok", "app": {"kind": "tracker", "lang": "en"}, "questions": []}))
    pid = c.post("/api/app/projects").json()["id"]
    c.post(f"/api/app/projects/{pid}/files?filename=site-visits.csv", content=CSV)
    _wait(c, c.post(f"/api/app/projects/{pid}/start", json={"prompt": "A tracker for these site visits"}).json()["job"])
    j = _wait(c, c.post(f"/api/app/projects/{pid}/build", json={"answers": {}}).json()["job"])
    assert j["status"] == "done", j
    v = c.get(f"/api/app/versions/{j['result']['version']}").json()
    assert v["by"] == "rules" and v["fails"] == 0
    assert any("returned no app.json" in g and "Ascend Model Plaza model" in g for g in v["gaps"])   # never silent
    assert "by rules (The Ascend Model Plaza model (deepseek-v4.1-flash) returned no app.json)" in json.dumps(j["stages"])


def test_without_any_key_revise_says_any_model_key_works(tmp_path, monkeypatch, policy):
    from fastapi.testclient import TestClient

    from deck_engine.studio import app as studio
    for n in DIRECT_NAMES + ("OPENVAULT_KEY", "OPENVAULT_URL", "OPENVAULT_BASE_URL", "DECK_STUDIO_CURSOR", "CURSOR_API_KEY"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    c = TestClient(studio.create_app())
    assert c.get("/api/app/info").json()["writer"] == {"by": "rules", "label": "rules floor"}
    assert "ASCEND_API_KEY" in fullstack.NEEDS_A_MODEL and "CURSOR_API_KEY" in fullstack.NEEDS_A_MODEL
    js = c.get("/app/static/appstudio.js").text
    assert "ASCEND_API_KEY" in js and "models.ascend.huawei.com" in js and "No Cursor key \u00b7 template app" not in js
