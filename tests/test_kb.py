"""Huawei-KB connector: search the team hub, add a KB deck as a reference, keep it apart from local files.

A stand-in hub answers like the DropConvert hub (/api/stats, /api/library, /api/item) with fictional data.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

TOKEN = "kb-test-token"
KEY = "kbk_colleague-test-key"   # a colleague's personal key from the kb.netie.ai account page
ITEM = {"id": "a1b2c3d4e5f6", "grp": "slides", "name": "sample-review.pptx", "title": "Sample delivery review (fictional)",
        "work_type": "交付实施", "score": 82, "day": "2026-12-08", "rank": {"strengths": ["clear storyline"]},
        "profile": {"group": "slides", "count": 2, "tone": "formal",
                    "format": {"aspect": "16:9", "fonts_used": ["Microsoft YaHei", "Arial"],
                               "theme": {"colours": {"accent1": "#C7000B", "accent2": "#1F5FA8", "lt1": "#FFFFFF"}}},
                    "slides": [{"n": 1, "title": "Cover", "kind": "title", "words": 8, "charts": [], "tables": 0, "pictures": 1, "meaning": ""},
                               {"n": 2, "title": "Progress by site", "kind": "chart", "words": 40, "charts": ["bar"], "tables": 1,
                                "pictures": 0, "meaning": "Two sites late, one on track"}]}}
SHEET = dict(ITEM, id="ffffff000000", grp="sheets")


class FakeHub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        qs = {k: v[0] for k, v in parse_qs(u.query).items()}
        if self.headers.get("X-KB-Key") == KEY and u.path.startswith("/api/kb/"):   # the team page (public side)
            if u.path == "/api/kb/library":
                pool = [dict(ITEM), dict(SHEET)]
                return self._send(200, [r for r in pool if not qs.get("group") or r["grp"] == qs["group"]])
            if u.path == "/api/kb/item" and qs.get("id") in (ITEM["id"], SHEET["id"]):
                return self._send(200, {ITEM["id"]: ITEM, SHEET["id"]: SHEET}[qs["id"]])
            return self._send(404, {"error": "not found"})
        if self.headers.get("X-Hub-Token") != TOKEN:
            return self._send(401, {"error": "no"})
        if u.path == "/api/stats":
            return self._send(200, {"status": {"done": 2}, "groups": {"slides": 1, "sheets": 1}})
        if u.path == "/api/library":
            rows = [ITEM] if qs.get("group") == "slides" and qs.get("q", "") in ("", "delivery") else []
            return self._send(200, rows)
        if u.path == "/api/item":
            it = {ITEM["id"]: ITEM, SHEET["id"]: SHEET}.get(qs.get("id"))
            return self._send(200, it) if it else self._send(404, {"error": "not found"})
        return self._send(404, {})

    def _send(self, code, body):
        b = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


@pytest.fixture(scope="module")
def hub():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeHub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture
def client(hub, tmp_path, monkeypatch, policy):   # policy: create_app locks image/data policy; restore it after
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setenv("DECK_STUDIO_KB_URL", hub)
    monkeypatch.setenv("DECK_STUDIO_KB_TOKEN", TOKEN)
    import importlib
    from deck_engine.studio import app as appmod
    importlib.reload(appmod)
    from fastapi.testclient import TestClient
    return TestClient(appmod.create_app())


def test_status_and_search(client):
    st = client.get("/api/kb/status").json()
    assert st["configured"] and st["ok"] and st["decks"] == 1
    items = client.get("/api/kb/search", params={"q": "delivery"}).json()["items"]
    assert [i["id"] for i in items] == [ITEM["id"]]
    assert items[0]["palette"][:2] == ["#C7000B", "#1F5FA8"] and items[0]["fonts"][0] == "Microsoft YaHei"
    assert client.get("/api/kb/search", params={"q": "nothing"}).json()["items"] == []


def test_kb_deck_becomes_labelled_reference(client):
    from deck_engine.studio import refs
    pid = client.post("/api/projects").json()["id"]
    meta = client.post(f"/api/projects/{pid}/refs/kb", params={"item": ITEM["id"]}).json()
    assert meta["kind"] == "kb" and meta["source"] == "Huawei-KB" and meta["pages"] == 0
    p = client.get(f"/api/projects/{pid}").json()
    assert [r["id"] for r in p["refs"]] == [meta["id"]]   # listed with the project's references
    text = refs.facts_text(meta)
    assert "from Huawei-KB" in text and "#C7000B" in text and "Microsoft YaHei" in text
    assert "Two sites late" in text   # per-slide meaning reaches the model
    assert refs.model_blocks(__import__("pathlib").Path("/nonexistent"), [meta]) == [{"type": "text", "text": text}]  # no pictures


def test_refuses_non_decks_bad_ids_and_bad_token(client, monkeypatch):
    pid = client.post("/api/projects").json()["id"]
    assert client.post(f"/api/projects/{pid}/refs/kb", params={"item": SHEET["id"]}).status_code == 502
    assert client.post(f"/api/projects/{pid}/refs/kb", params={"item": "../../etc"}).status_code == 502
    monkeypatch.setenv("DECK_STUDIO_KB_TOKEN", "wrong")
    st = client.get("/api/kb/status").json()
    assert st["configured"] and not st["ok"] and "token" in st["error"]
    assert "wrong" not in json.dumps(st)   # the token is never returned


def test_not_configured(client, monkeypatch):
    monkeypatch.delenv("DECK_STUDIO_KB_URL")
    assert client.get("/api/kb/status").json() == {"configured": False, "ok": False, "host": ""}
    assert client.get("/api/kb/search").status_code == 502


def test_colleague_key_reads_the_team_page(client, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_KB_TOKEN", KEY)
    st = client.get("/api/kb/status").json()
    assert st["ok"] and st["mode"] == "team" and st["decks"] == 1 and st["files"] == 2
    assert KEY not in json.dumps(st)
    items = client.get("/api/kb/search").json()["items"]
    assert [i["id"] for i in items] == [ITEM["id"]]
    pid = client.post("/api/projects").json()["id"]
    meta = client.post(f"/api/projects/{pid}/refs/kb", params={"item": ITEM["id"]}).json()
    assert meta["source"] == "Huawei-KB" and meta["kb_id"] == ITEM["id"]
    monkeypatch.setenv("DECK_STUDIO_KB_TOKEN", "kbk_revoked")
    st = client.get("/api/kb/status").json()
    assert not st["ok"] and "key" in st["error"] and "kbk_revoked" not in json.dumps(st)
