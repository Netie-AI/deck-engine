"""North-star gaps: MCP create/add-page, N decks, external model. Invented fixtures only."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from deck_engine.studio import agent as A
from deck_engine.studio.dsh_plugin import mcp
from deck_engine.studio.many import deal

SPEC = {
    "kind": "deck",
    "title": "Fictional bakery load",
    "style": {"pack": "consult", "seed": 1},
    "slides": [
        {"layout": "cover", "title": "Fictional bakery load is 72 percent", "blocks": []},
        {"layout": "stack", "title": "Load is 72 percent",
         "blocks": [{"type": "text", "text": "Example data, not real. Load is 72 percent."}]},
    ],
}


def test_deal_reseed_keeps_pack_and_changes_seed():
    got = deal(SPEC, 3, "reseed", 1)
    assert len(got) == 3
    assert {s["style"]["pack"] for s in got} == {"consult"}
    assert len({s["style"]["seed"] for s in got}) == 3
    assert all(s["title"] == SPEC["title"] for s in got)


def test_deal_styles_changes_pack():
    got = deal(SPEC, 3, "styles", 1)
    assert len({s["style"]["pack"] for s in got}) == 3


def test_cli_variants_deal_only(tmp_path):
    from deck_engine import __main__ as cli
    src = tmp_path / "deck.json"
    src.write_text(json.dumps(SPEC), encoding="utf-8")
    out = tmp_path / "v"
    rc = cli.main(["variants", str(src), "-n", "3", "--mode", "reseed", "--deal-only", "-o", str(out)])
    assert rc == 0
    seeds = [json.loads((out / f"v{i}.json").read_text(encoding="utf-8"))["style"]["seed"] for i in range(3)]
    packs = [json.loads((out / f"v{i}.json").read_text(encoding="utf-8"))["style"]["pack"] for i in range(3)]
    assert len(set(seeds)) == 3 and set(packs) == {"consult"}


def test_mcp_lists_create_and_add_page():
    listed = mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {t["name"] for t in listed["result"]["tools"]}
    assert {"deck_create", "deck_add_page", "deck_many"} <= names


def test_mcp_create_from_request_without_model(tmp_path):
    body = json.loads(mcp.call_tool("deck_create", {
        "request": "Fictional bakery quarterly review. Example data, not real.",
        "title": "Fictional bakery review",
        "pack": "consult",
        "lang": "en",
        "out": str(tmp_path),
    })["content"][0]["text"])
    assert body["ok"] is True, body
    assert Path(body["path"]).is_file()
    spec = json.loads(Path(body["spec"]).read_text(encoding="utf-8"))
    assert spec["slides"]


def test_mcp_create_repairs_bad_json_spec(tmp_path):
    body = json.loads(mcp.call_tool("deck_create", {
        "spec": "not json at all",
        "title": "Fictional bakery review",
        "request": "Fictional bakery quarterly review. Example data, not real.",
        "out": str(tmp_path),
    })["content"][0]["text"])
    assert body["ok"] is True, body
    assert Path(body["path"]).is_file()


def test_mcp_add_page(tmp_path):
    created = json.loads(mcp.call_tool("deck_create", {
        "spec": SPEC, "out": str(tmp_path / "c"),
    })["content"][0]["text"])
    assert created["ok"] is True, created
    spec = json.loads(Path(created["spec"]).read_text(encoding="utf-8"))
    n0 = len(spec["slides"])
    added = json.loads(mcp.call_tool("deck_add_page", {
        "spec": spec, "title": "Next step is to bake 40 loaves",
        "body": "Example data, not real.",
        "out": str(tmp_path / "a"),
    })["content"][0]["text"])
    assert added["ok"] is True, added
    spec2 = json.loads(Path(added["spec"]).read_text(encoding="utf-8"))
    assert len(spec2["slides"]) == n0 + 1
    assert spec2["slides"][-1]["title"] == "Next step is to bake 40 loaves"


def test_mcp_many_deal_only(tmp_path):
    body = json.loads(mcp.call_tool("deck_many", {
        "spec": SPEC, "n": 3, "mode": "reseed", "deal_only": True, "out": str(tmp_path),
    })["content"][0]["text"])
    assert body["ok"] is True, body
    assert body["n"] == 3
    assert len(set(body["seeds"])) == 3
    assert set(body["packs"]) == {"consult"}


def test_harness_mcp_create_and_add_page():
    d = A.blank()
    go = lambda m, p=None: A.answer(d, {"jsonrpc": "2.0", "id": 1, "method": m, "params": p or {}}, lambda _d: "written")
    names = {t["name"] for t in go("tools/list")["result"]["tools"]}
    assert {"create", "add_page"} <= names
    r = go("tools/call", {"name": "create", "arguments": {
        "title": "Fictional bakery review",
        "request": "Fictional bakery quarterly review. Example data, not real.",
        "pack": "consult", "lang": "en",
    }})["result"]
    assert not r.get("isError"), r
    assert d.pages
    n0 = len(d.pages)
    r = go("tools/call", {"name": "add_page", "arguments": {
        "title": "Next step is to bake 40 loaves",
        "body": "Example data, not real.",
    }})["result"]
    assert not r.get("isError"), r
    assert len(d.pages) == n0 + 1
    assert d.pages[-1]["title"] == "Next step is to bake 40 loaves"


def test_harness_create_from_bad_json_falls_back():
    d = A.blank()
    said = A.call(d, "create", {"spec": "{broken", "title": "Fictional bakery review",
                                "request": "Fictional bakery. Example data, not real.", "lang": "en"})
    assert "created" in said and d.pages


KEY = "sk-fake-external-key-123"


class FakeLLM(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body):
        b = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.endswith("/models"):
            return self._send(200, {"data": [{"id": "tiny-free-1"}, {"id": "tiny-free-2"}]})
        self._send(404, {})


@pytest.fixture
def llm():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeLLM)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/v1"
    srv.shutdown()


@pytest.fixture
def client(tmp_path, monkeypatch):
    from deck_engine.studio import connections, model
    for n in connections.SET_BY_PAGE + tuple(k["key"] for k in connections.KINDS.values()) + (
            "ASCEND_API_MAX", "ASCEND_API_DEF", "ASCEND_API_FREE", "OPENVAULT_KEY", "OPENVAULT_URL", "DECK_STUDIO_CURSOR"):
        monkeypatch.setenv(n, "x")
        monkeypatch.delenv(n)
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setenv("DECK_STUDIO_ENV", "off")
    monkeypatch.setattr(model, "ENV_FILE", tmp_path / ".env")
    import importlib
    from deck_engine.studio import app as appmod
    importlib.reload(appmod)
    from fastapi.testclient import TestClient
    return TestClient(appmod.create_app())


def test_external_model_fetches_and_keeps_ascend_default(client, llm, tmp_path):
    r = client.post("/api/providers/external", json={"base": llm, "key": KEY, "use": False})
    assert r.status_code == 200, r.text
    assert KEY not in r.text
    body = r.json()
    assert body["ok"] is True
    assert body["models"] == ["tiny-free-1", "tiny-free-2"]
    assert body["active"] == "ascend"
    saved = (tmp_path / "providers.json").read_text(encoding="utf-8")
    assert KEY not in saved
    env = (tmp_path / ".env").read_text(encoding="utf-8")
    assert f"DECK_STUDIO_LLM_KEY={KEY}" in env
    custom = next(p for p in body["state"]["providers"] if p["kind"] == "custom")
    assert custom["base"] == llm and custom["model"] == "tiny-free-1"


def test_work_js_has_add_external_model():
    js = (Path(__file__).parents[1] / "deck_engine" / "studio" / "static" / "work.js").read_text(encoding="utf-8")
    assert "/api/providers/external" in js
    assert "Add external model" in js
    assert "Ascend is the default" in js


def test_studio_js_has_n_decks_setting():
    root = Path(__file__).parents[1] / "deck_engine" / "studio" / "static"
    js = (root / "studio.js").read_text(encoding="utf-8")
    wb = (root / "workbench.js").read_text(encoding="utf-8")
    assert "Make N decks" in js and "Make N decks" in wb
    assert "/many" in js
    assert "many_n" in js


def test_studio_many_setting_and_reseed(client, tmp_path):
    r = client.put("/api/settings", json={"many_n": 2, "many_mode": "reseed"})
    assert r.status_code == 200, r.text
    assert r.json()["many_n"] == 2 and r.json()["many_mode"] == "reseed"
    pid = client.post("/api/projects").json()["id"]
    did = "aabbccddeeff"
    folder = tmp_path / "projects" / pid / "decks" / did
    folder.mkdir(parents=True)
    (folder / "spec.json").write_text(json.dumps(SPEC), encoding="utf-8")
    (folder / "bound.json").write_text(json.dumps(SPEC), encoding="utf-8")
    (folder / "meta.json").write_text(json.dumps({"kind": "build", "label": "planted"}), encoding="utf-8")
    job = client.post(f"/api/decks/{did}/many", json={}).json()["job"]
    import time
    for _ in range(240):
        j = client.get(f"/api/jobs/{job}").json()
        if j["status"] != "running":
            break
        time.sleep(0.5)
    assert j["status"] == "done", j
    ids = j["result"]["decks"]
    assert len(ids) == 2
    packs, seeds = [], []
    for i in ids:
        sp = json.loads((tmp_path / "projects" / pid / "decks" / i / "spec.json").read_text(encoding="utf-8"))
        packs.append(sp["style"]["pack"])
        seeds.append(sp["style"]["seed"])
        assert (tmp_path / "projects" / pid / "decks" / i / "deck.pptx").is_file()
    assert set(packs) == {"consult"}
    assert len(set(seeds)) == 2
