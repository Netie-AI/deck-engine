"""App Studio: the Cursor client against a mocked transport (the documented Cloud Agents API v1), the data
the studio writes for an app, the governance checks, a stand-in Cursor agent with a repair round, and the
HTTP flow down to the zip. Fictional data only, no network, no real key."""
import io
import json
import time
import zipfile
from pathlib import Path

import httpx
import pytest

from deck_engine.studio import data as D
from deck_engine.studio import privacy

from app_studio import check, cursor, formats as F, panel, template, work

ROOT = Path(__file__).resolve().parent.parent
INPUTS = ROOT / "app_studio" / "examples" / "inputs"
CSV = (INPUTS / "site-visits.csv").read_bytes()
NOTES = (INPUTS / "handbook-notes-en.md").read_text(encoding="utf-8")
QUIZ = (INPUTS / "quiz-notes-zh.txt").read_text(encoding="utf-8")
FAKE_KEY = "test-key-not-real"


# ---------------------------------------------------------------- the Cursor client

@pytest.fixture
def api(monkeypatch):
    """A mocked Cursor API: routes are (method, path) -> list of (status, json, headers), served in order."""
    calls, routes = [], {}

    def handler(req: httpx.Request):
        calls.append(req)
        key = (req.method, req.url.path) if req.url.host == "api.cursor.com" else (req.method, req.url.host)
        queue = routes.get(key)
        if not queue:
            return httpx.Response(404, json={"error": {"code": "not_found", "message": "no route"}})
        status, body, headers = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(body, bytes):
            return httpx.Response(status, content=body, headers=headers)
        return httpx.Response(status, json=body, headers=headers)

    class Mocked(httpx.Client):
        def __init__(self, *a, **kw):
            kw["transport"] = httpx.MockTransport(handler)
            super().__init__(*a, **kw)
    monkeypatch.setattr(httpx, "Client", Mocked)
    monkeypatch.setenv("CURSOR_API_KEY", FAKE_KEY)
    monkeypatch.delenv("APP_STUDIO_CURSOR_MODEL", raising=False)
    monkeypatch.setattr(cursor, "POLL", 0)
    monkeypatch.setattr(cursor.time, "sleep", lambda s: None)
    return calls, routes


def test_cursor_runs_follow_the_documented_endpoints(api):
    calls, routes = api
    routes[("POST", "/v1/agents")] = [(201, {"agent": {"id": "bc-1", "latestRunId": "run-1"},
                                             "run": {"id": "run-1", "agentId": "bc-1", "status": "CREATING"}}, {})]
    routes[("GET", "/v1/agents/bc-1/runs/run-1")] = [(200, {"id": "run-1", "status": "RUNNING"}, {}),
                                                     (200, {"id": "run-1", "status": "FINISHED", "result": '{"ok": 1}'}, {})]
    seen = []
    agent, reply = cursor.ask("Read these files (example data)", progress=lambda st, s: seen.append(st))
    assert (agent, reply) == ("bc-1", '{"ok": 1}') and seen == ["RUNNING", "FINISHED"]
    post = calls[0]
    assert post.headers["authorization"] == f"Bearer {FAKE_KEY}" and str(post.url) == "https://api.cursor.com/v1/agents"
    body = json.loads(post.content)
    assert body["prompt"] == {"text": "Read these files (example data)"} and "repos" not in body and "env" not in body
    assert "model" not in body


def test_follow_up_waits_while_the_agent_is_busy_and_relaunches_a_gone_agent(api, monkeypatch):
    calls, routes = api
    monkeypatch.setenv("APP_STUDIO_CURSOR_MODEL", "composer-test")
    routes[("POST", "/v1/agents/bc-1/runs")] = [(409, {"error": {"code": "agent_busy", "message": "busy"}}, {}),
                                                (201, {"run": {"id": "run-2", "agentId": "bc-1", "status": "CREATING"}}, {})]
    routes[("GET", "/v1/agents/bc-1/runs/run-2")] = [(200, {"status": "FINISHED", "result": "two"}, {})]
    assert cursor.ask("next", "bc-1") == ("bc-1", "two")
    routes[("POST", "/v1/agents/bc-9/runs")] = [(404, {"error": {"code": "agent_not_found", "message": "gone"}}, {})]
    routes[("POST", "/v1/agents")] = [(201, {"agent": {"id": "bc-2"}, "run": {"id": "run-3", "status": "CREATING"}}, {})]
    routes[("GET", "/v1/agents/bc-2/runs/run-3")] = [(200, {"status": "FINISHED", "result": "fresh"}, {})]
    assert cursor.ask("short", "bc-9", fresh="with context") == ("bc-2", "fresh")
    launched = json.loads(calls[-2].content)
    assert launched["prompt"]["text"] == "with context" and launched["model"] == {"id": "composer-test"}


def test_errors_are_explained_retried_and_never_carry_the_key(api):
    _calls, routes = api
    routes[("GET", "/v1/me")] = [(429, {"error": {"code": "rate_limited", "message": "slow"}}, {"Retry-After": "0"}),
                                 (200, {"apiKeyName": "test"}, {})]
    assert cursor.request("GET", "/me") == {"apiKeyName": "test"}
    routes[("GET", "/v1/models")] = [(401, {"error": {"code": "unauthorized", "message": "bad key"}}, {})]
    with pytest.raises(cursor.CursorError) as e:
        cursor.request("GET", "/models")
    assert "401" in str(e.value) and FAKE_KEY not in str(e.value)
    routes[("POST", "/v1/agents")] = [(403, {"error": {"code": "feature_unavailable", "message": "no"}}, {})]
    with pytest.raises(cursor.CursorError) as e:
        cursor.launch("x")
    assert "without a repository" in str(e.value)
    routes[("GET", "/v1/agents/bc-1/runs/run-1")] = [(200, {"status": "ERROR"}, {})]
    with pytest.raises(cursor.CursorError, match="ended error"):
        cursor.wait("bc-1", "run-1")


def test_artifacts_come_only_from_the_documented_storage_host(api):
    _calls, routes = api
    routes[("GET", "/v1/agents/bc-1/artifacts")] = [(200, {"items": [{"path": "app/index.html", "sizeBytes": 12}]}, {})]
    routes[("GET", "/v1/agents/bc-1/artifacts/download")] = [(200, {"url": "https://bucket.s3.amazonaws.com/a?sig=1", "expiresAt": "x"}, {})]
    routes[("GET", "bucket.s3.amazonaws.com")] = [(200, b"<!doctype html><title>t</title>", {})]
    assert cursor.artifacts("bc-1")[0]["path"] == "app/index.html"
    assert cursor.download("bc-1", "app/index.html").startswith(b"<!doctype")
    routes[("GET", "/v1/agents/bc-1/artifacts/download")] = [(200, {"url": "http://evil.example/a", "expiresAt": "x"}, {})]
    with pytest.raises(cursor.CursorError, match="not on the documented storage host"):
        cursor.download("bc-1", "app/index.html")


def test_no_key_means_no_call(monkeypatch):
    monkeypatch.delenv("CURSOR_API_KEY", raising=False)
    assert not cursor.available() and cursor.credential()["found"] is False
    with pytest.raises(cursor.CursorError, match="no Cursor key"):
        cursor.request("GET", "/me")


# ---------------------------------------------------------------- the data an app gets

def _sets():
    ds = D.parse("site-visits.csv", CSV, set())
    for x in ds:
        x["private"] = privacy.scan(x)
    return ds


def test_app_data_has_tables_sections_and_cards():
    data = template.app_data(title="Site visits tracker", kind="tracker", lang="en", summary="", pid="p1",
                             files=[("handbook-notes-en.md", NOTES)], sets=_sets(), private=[])
    t = data["tables"][0]
    assert len(t["rows"]) == 8 and {c["key"] for c in t["columns"]} >= {"site", "status", "hours"}
    assert next(c for c in t["columns"] if c["key"] == "hours")["type"] == "number"
    titles = [s["title"] for d in data["docs"] for s in d["sections"]]
    assert "Before a site visit" in titles and "Field handbook (example data, not real)" not in titles
    assert data["qa"][0] == {"q": "When is a visit closed?", "a": "The same day, in the tracker, with the issues found."}
    zh = template.app_data(title="复习", kind="quiz", lang="zh", summary="", pid="p2", files=[("q.txt", QUIZ)], sets=[], private=[])
    assert len(zh["qa"]) == 3 and zh["qa"][0]["q"].startswith("边缘计算")


def test_identifiers_never_reach_the_app():
    csv = ("site,contact,ic,hours\nHilltop Tower,a.lee@example.com,000101-01-0003,3\n"
           "Harbour Room,b.tan@example.com,000202-01-0004,2\n").encode()
    sets = D.parse("contacts.csv", csv, set())
    for x in sets:
        x["private"] = privacy.scan(x)
    notes = "Call 012-345 6789 or write to c.wong@example.com before the visit.\n"
    data = template.app_data(title="Visits", kind="dashboard", lang="en", summary="", pid="p", files=[("n.txt", notes)],
                             sets=sets, private=privacy.scan_text(notes))
    js = template.data_js(data).decode()
    for v in ("example.com", "000101-01-0003", "012-345 6789"):
        assert v not in js
    assert [c["key"] for c in data["tables"][0]["columns"]] == ["site", "hours"]


def test_data_js_cannot_close_a_script_tag():
    js = template.data_js({"title": "</script><script>alert(1)</script>", "tables": []}).decode()
    assert "</script>" not in js and "<\\/script>" in js


def test_kinds_and_guessing():
    assert [k["key"] for k in F.public()] == F.ORDER
    assert F.guess("a tracker for site visits", True, False) == "tracker"
    assert F.guess("做一个复习用的测验", False, True) == "quiz"
    assert F.guess("search our notes", False, False) == "handbook"
    assert F.guess("weekly figures", True, False) == "insights"
    assert F.guess("a CRM for our pipeline", True, False) == "crm"
    assert F.norm("dashboard") == "insights" and F.label("knowledge", "en") == "Handbook"


# ---------------------------------------------------------------- governance

INDEX = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
         '<title>Visits</title></head><body><main id="m"></main><script src="data.js"></script><script src="main.js"></script></body></html>')
GOOD_JS = 'document.getElementById("m").textContent = (window.APP_DATA.tables[0] || {rows: []}).rows.length + " visits";'


def _static(files, private=(), free=""):
    return check.static({k: v.encode() for k, v in files.items()}, private=list(private), rows={}, free_text=free)


def test_template_site_passes_the_static_checks():
    data = template.app_data(title="T", kind="dashboard", lang="en", summary="", pid="p", files=[], sets=_sets(), private=[])
    assert check.static(template.site(data), private=[], rows={}, free_text="") == []


def test_static_checks_catch_network_urls_typed_figures_and_identifiers():
    rules = {x["rule"] for x in _static({"index.html": INDEX, "main.js": GOOD_JS})}
    assert rules == set()
    bad = _static({"index.html": INDEX.replace('<script src="data.js"></script>', "")
                   .replace("</main>", "</main><p>Total visits: 4,812</p><a href=\"https://example.org\">site</a>")
                   .replace("<title>", '<script src="https://cdn.example.com/x.js"></script><title>'),
                   "main.js": 'fetch("/api/x"); eval("1"); // a.lee@example.com'},
                  private=[{"kind": "email", "value": "a.lee@example.com", "masked": "a***@example.com"}])
    rules = {(x["rule"], x["severity"]) for x in bad}
    assert {("data", "fail"), ("untraced", "fail"), ("external", "fail"), ("network", "fail"), ("sensitive", "fail"),
            ("eval", "warn"), ("link", "warn")} <= rules
    assert check.static({}, private=[], rows={}, free_text="")[0]["rule"] == "entry"
    svg_ns = _static({"index.html": INDEX, "main.js": 'document.createElementNS("http://www.w3.org/2000/svg", "svg");'})
    assert svg_ns == []


def test_reply_paths_are_made_safe():
    reply = "Here you go:\n```json\n" + json.dumps({"files": [
        {"path": "app/index.html", "content": INDEX}, {"path": "../evil.js", "content": "x"}, {"path": "/etc/passwd.txt", "content": "x"},
        {"path": "data.js", "content": "window.APP_DATA = {}"}, {"path": "css/site.css", "content": "body{}"},
        {"path": "run.exe", "content": "MZ"}], "notes": "a tracker", "gaps": ["no owner column"]}) + "\n```"
    files, notes_, gaps = work.parse_files(reply)
    assert sorted(files) == ["css/site.css", "etc/passwd.txt", "index.html"] and notes_ == "a tracker" and gaps == ["no owner column"]
    assert work.parse_files("not json") == ({}, "", [])


def test_the_app_is_run_with_the_network_blocked(tmp_path, needs_browser):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text(INDEX, encoding="utf-8")
    (site / "data.js").write_text("window.APP_DATA = {tables: [{rows: [1, 2]}]};", encoding="utf-8")
    (site / "main.js").write_text(GOOD_JS, encoding="utf-8")
    shot = tmp_path / "shot.png"
    assert check.run(site, shot) == [] and shot.read_bytes()[:4] == b"\x89PNG"
    (site / "main.js").write_text('var i = new Image(); i.src = "https://tracker.example.com/p.gif"; undefinedCall();', encoding="utf-8")
    rules = {x["rule"] for x in check.run(site)}
    assert {"script", "network"} <= rules


def test_rules_panel_scores_the_kind_against_the_data():
    data = template.app_data(title="Site visits tracker", kind="quiz", lang="en", summary="s", pid="p", files=[], sets=_sets(), private=[])
    res = panel.rules(template.site(data), data, {"fails": 0, "issues": []}, "quiz")
    assert res["by"] == "rules" and next(c for c in res["criteria"] if c["name"] == "Purpose")["score"] < 4
    assert any("Q:" in f["fix"] or "Q:" in f["problem"] for f in res["fixes"])


# ---------------------------------------------------------------- HTTP

def _wait(c, job, limit=900):
    for _ in range(limit):
        j = c.get(f"/api/jobs/{job}").json()
        if j["status"] != "running":
            return j
        time.sleep(0.2)
    raise AssertionError("job did not finish")


@pytest.fixture
def client(tmp_path, monkeypatch, policy):
    from fastapi.testclient import TestClient

    from deck_engine import sources
    from deck_engine.studio import app as studio
    from deck_engine.studio import model
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(model, "available", lambda: False)
    monkeypatch.delenv("CURSOR_API_KEY", raising=False)
    saved = dict(sources.POLICY)
    try:
        yield TestClient(studio.create_app())
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)


def test_http_flow_without_a_key(client, needs_browser):
    """No key: the app is written by rules, built full stack (app.db, server, UI), checked in Chrome, previewed
    through the studio's run route, edited there, zipped with the edits, reviewed and rebuilt as another kind."""
    c = client
    assert c.get("/app/").status_code == 200 and "App Studio" in c.get("/app/").text
    assert '"/app/"' in c.get("/static/shell.js").text
    info = c.get("/api/app/info").json()
    assert info["cursor"]["found"] is False and FAKE_KEY not in json.dumps(info)
    assert [k["key"] for k in info["kinds"]] == F.ORDER
    pid = c.post("/api/app/projects").json()["id"]
    assert c.post(f"/api/app/projects/{pid}/files?filename=site-visits.csv", content=CSV).json()["tables"][0]["rows"] == 8
    assert c.post(f"/api/app/projects/{pid}/files?filename=handbook.md", content=NOTES.encode()).json()["files"]
    assert c.post(f"/api/app/projects/{pid}/start", json={"prompt": "x", "kind": "game"}).status_code == 422
    j = _wait(c, c.post(f"/api/app/projects/{pid}/start", json={"prompt": "A tracker for these site visits"}).json()["job"])
    assert j["status"] == "done", j
    und = c.get(f"/api/app/projects/{pid}").json()["understanding"]
    assert und["app"]["kind"] == "tracker" and und["questions"][0]["question"] == "Which kind of app?"
    j = _wait(c, c.post(f"/api/app/projects/{pid}/build", json={"answers": {}}).json()["job"])
    assert j["status"] == "done", j
    vid = j["result"]["version"]
    v = c.get(f"/api/app/versions/{vid}").json()
    assert v["engine"] == "stack" and v["by"] == "rules" and v["fails"] == 0, v["issues"]
    assert v["title"] == "Site visits tracker" and v["data"]["tables"][0]["rows"] == 8 and v["data"]["tables"][0]["edit"]
    assert {"app.json", "app.db", "server.py", "static/app.js", "run.cmd"} <= {f["path"] for f in v["files"]}
    run = v["preview"]
    page = c.get(run)
    assert page.status_code == 200 and "connect-src 'self'" in page.headers["content-security-policy"]
    assert c.get(run + "app.js").headers["content-type"].startswith("text/javascript")
    assert c.get(run + "..%2Fapp.db").status_code == 404 and c.get(run + "..%2F..%2Freport.json").status_code == 404
    spec = c.get(run + "api/spec").json()
    assert spec["app"]["title"] == "Site visits tracker"
    table = next(iter(spec["tables"]))
    rows = c.get(run + f"api/t/{table}").json()["rows"]
    assert len(rows) == 8 and any(r.get("site") == "Hilltop Tower" for r in rows)
    new = {"site": "Check Point Shed", "status": "Open", "visit_date": "2026-11-02"}
    assert c.post(run + f"api/t/{table}", json=new, headers={"Origin": "http://evil.example"}).status_code == 403
    made = c.post(run + f"api/t/{table}", json=new, headers={"Origin": "http://testserver"})
    assert made.status_code == 201, made.text
    assert len(c.get(run + f"api/t/{table}").json()["rows"]) == 9
    z = zipfile.ZipFile(io.BytesIO(c.get(f"/api/app/versions/{vid}/app.zip").content))
    names = z.namelist()
    assert any(n.endswith("/app.db") for n in names) and any(n.endswith("/static/app.js") for n in names)
    import sqlite3
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "app.db"
        db.write_bytes(z.read(next(n for n in names if n.endswith("/app.db"))))
        con = sqlite3.connect(db)
        assert con.execute(f'SELECT COUNT(*) FROM "{table}" WHERE site = ?', ("Check Point Shed",)).fetchone()[0] == 1
        con.close()
    assert c.get(f"/api/app/versions/{vid}/shot.png").content[:4] == b"\x89PNG"
    assert v["shots"] and c.get(f"/api/app/versions/{vid}/check/{v['shots'][0]}").content[:4] == b"\x89PNG"
    assert c.post(f"/api/app/versions/{vid}/revise", json={"instruction": "add a chart"}).status_code == 422
    j = _wait(c, c.post(f"/api/app/versions/{vid}/panel").json()["job"])
    assert j["status"] == "done" and j["result"]["panel"]["by"] == "rules"
    j = _wait(c, c.post(f"/api/app/versions/{vid}/kind", json={"kind": "dashboard"}).json()["job"])
    assert j["status"] == "done", j
    v2 = c.get(f"/api/app/versions/{j['result']['version']}").json()
    assert v2["app_kind"] == "insights" and v2["parent"] == vid and v2["fails"] == 0, v2["issues"]
    assert v2["title"] == "Site visits insights dashboard"   # a derived title follows the kind
    assert [x["id"] for x in c.get("/api/app/projects").json()] == [pid]


VISITS_SPEC = {
    "version": 1,
    "app": {"title": "Site visits", "kind": "tracker", "lang": "en", "purpose": "Track site visits and their issues"},
    "tables": {"visits": {"label": "Visits", "from": "site_visits", "key": "visit_id", "title": "site", "edit": True,
                          "columns": {"visit_id": {"type": "text", "label": "Visit", "required": True, "unique": True},
                                      "site": {"type": "text", "label": "Site", "required": True},
                                      "region": {"type": "text", "label": "Region"},
                                      "visit_date": {"type": "date", "label": "Date", "default": "today"},
                                      "status": {"type": "text", "label": "Status", "options": ["Open", "Blocked", "Done"]},
                                      "issues_found": {"type": "integer", "label": "Issues", "min": 0},
                                      "hours": {"type": "number", "label": "Hours", "min": 0}}}},
    "queries": {"kpi": {"about": "open visits and issues", "grain": [],
                        "sql": "SELECT COUNT(*) AS visits, TOTAL(CASE WHEN status <> 'Done' THEN 1 ELSE 0 END) AS open_visits, "
                               "TOTAL(issues_found) AS issues FROM visits"},
                "by_region": {"about": "issues per region", "grain": ["region"], "reconcile": {"with": "kpi", "cols": {"issues": "issues"}},
                              "sql": "SELECT COALESCE(region, '(blank)') AS region, TOTAL(issues_found) AS issues FROM visits GROUP BY 1 ORDER BY 2 DESC"}},
    "screens": [{"id": "visits", "title": "Visits", "widgets": [
        {"type": "kpis", "items": [{"label": "Visits", "query": "kpi", "value": "visits", "format": "int"},
                                   {"label": "Open", "query": "kpi", "value": "open_visits", "format": "int"},
                                   {"label": "Issues found", "query": "kpi", "value": "issues", "format": "int"}]},
        {"type": "chart", "chart": "hbar", "title": "Issues by region", "query": "by_region", "x": "region", "y": ["issues"], "format": "int"},
        {"type": "board", "table": "visits", "group": "status"},
        {"type": "records", "table": "visits"}]}],
    "checks": [{"about": "issues by region add up", "sql": "SELECT (SELECT TOTAL(issues) FROM (SELECT TOTAL(issues_found) AS issues FROM visits GROUP BY region)) = (SELECT TOTAL(issues_found) FROM visits) AS ok"}],
}


def test_http_flow_with_a_stand_in_cursor_agent(client, monkeypatch):
    """Cursor writes app.json from the prompt pack; a failing spec gets the repair lines and the fixed one ships;
    a change in words returns a new spec on the same agent."""
    c = client
    calls = []
    bad = json.loads(json.dumps(VISITS_SPEC))
    bad["queries"]["kpi"]["sql"] = bad["queries"]["kpi"]["sql"].replace("issues_found) AS issues", "issue_count) AS issues")
    changed = json.loads(json.dumps(VISITS_SPEC))
    changed["app"]["title"] = "Site visits and issues"

    def ask(text, agent_id=None, progress=None, fresh=None):
        calls.append((text, agent_id, fresh))
        if text.startswith("You are the analyst inside an app studio"):
            return "bc-7", json.dumps({"summary": "A tracker of 8 site visits.", "app": {"title": "Site visits", "kind": "tracker", "lang": "en", "purpose": "Track visits"},
                                       "files": [], "data": [], "questions": [{"id": "x", "question": "Who updates it?", "options": ["Me", "A team"], "multi": False, "recommended": 0}],
                                       "suggest": []})
        if text.startswith("The studio built your app.json"):
            assert "issue_count" in text
            return agent_id, json.dumps({"spec": VISITS_SPEC, "notes": "fixed", "gaps": []})
        if "review panel for a small web app" in text:
            return "bc-8", json.dumps({"score": 82, "verdict": "pass", "summary": "Clear.", "criteria": [{"name": "Purpose", "score": 4, "why": "ok"}],
                                       "questions": [], "fixes": [{"slide": 1, "problem": "No filter", "fix": "Add a region filter"}]})
        if text.startswith("## Change requested"):
            assert '"title": "Site visits"' in text
            return agent_id, json.dumps({"spec": changed, "notes": "renamed", "gaps": []})
        assert text.startswith("You are the app designer inside App Studio") and "## Template for this kind" in text and '"title": "Team tracker"' in text   # tracker has its own template
        return agent_id, json.dumps({"spec": bad, "notes": "a tracker", "gaps": ["no engineer phone numbers"]})
    monkeypatch.setattr(cursor, "available", lambda: True)
    monkeypatch.setattr(cursor, "ask", ask)
    pid = c.post("/api/app/projects").json()["id"]
    c.post(f"/api/app/projects/{pid}/files?filename=site-visits.csv", content=CSV)
    j = _wait(c, c.post(f"/api/app/projects/{pid}/start", json={"prompt": "A tracker for these site visits"}).json()["job"])
    assert j["status"] == "done", j
    p = c.get(f"/api/app/projects/{pid}").json()
    assert p["understanding"]["by"] == "cursor" and p["has_agent"] and FAKE_KEY not in json.dumps(p)
    j = _wait(c, c.post(f"/api/app/projects/{pid}/build", json={"answers": {"q1": "Me"}}).json()["job"])
    assert j["status"] == "done", j
    v = c.get(f"/api/app/versions/{j['result']['version']}").json()
    assert v["by"] == "cursor" and v["rounds"] == 1 and v["fails"] == 0, v["issues"]
    assert v["gaps"] == ["no engineer phone numbers"]
    assert calls[1][1] == "bc-7" and "## The user's datasets" in calls[1][0] and "Who updates it?" in calls[1][0]
    assert calls[2][1] == "bc-7" and "## Your last app.json" in calls[2][2]          # a relaunch carries the pack and the spec
    rows = c.get(v["preview"] + "api/q/by_region").json()["rows"]
    assert sum(r["issues"] for r in rows) == 13
    j = _wait(c, c.post(f"/api/app/versions/{v['id']}/panel").json()["job"])
    assert j["result"]["panel"]["by"] == "cursor" and j["result"]["panel"]["score"] == 82
    j = _wait(c, c.post(f"/api/app/versions/{v['id']}/panel/fix", json={"picks": [0]}).json()["job"])
    assert j["status"] == "done", j
    v3 = c.get(f"/api/app/versions/{j['result']['version']}").json()
    assert v3["label"] == "Panel fixes applied" and v3["title"] == "Site visits and issues" and v3["parent"] == v["id"]
    assert "Add a region filter" in calls[-1][0]
