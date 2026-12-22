"""Connectors against a tiny server inside the test process. No internet."""
from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from deck_engine.studio import connectors as C, model

SECRET = "s3cret-value-123456"
TOOLS = [{"name": "search_docs", "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
         {"name": "fetch_page", "annotations": {"readOnlyHint": True}, "inputSchema": {}},
         {"name": "delete_page", "inputSchema": {}},
         {"name": "get_and_wipe", "annotations": {"destructiveHint": True}, "inputSchema": {}}]


class Server:
    def __init__(self):
        self.seen, self.redirect = [], ""
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, body=b"", ctype="application/json", extra=()):
                self.send_response(code)
                for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))), *extra):
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def note(self):
                outer.seen.append((self.command, self.path, self.headers.get("Authorization"), self.headers.get("Mcp-Session-Id")))
                if outer.redirect:
                    self.reply(307, extra=[("Location", outer.redirect)])
                return bool(outer.redirect)

            def do_GET(self):
                if self.note():
                    return
                if self.headers.get("Authorization") != f"Bearer {SECRET}":
                    return self.reply(401)
                self.reply(200, b'[{"a":1}]')

            def do_DELETE(self):
                self.note()
                self.reply(200)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.note():
                    return
                method = body["method"]
                if method == "initialize":
                    return self.send(body, {"protocolVersion": "2025-06-18"}, extra=[("Mcp-Session-Id", "abc")])
                if self.headers.get("Mcp-Session-Id") != "abc":
                    return self.reply(400)
                if method.startswith("notifications/"):
                    return self.reply(202)
                if method == "tools/list":      # answered as an event stream, with a notification first
                    msgs = [{"jsonrpc": "2.0", "method": "notifications/message"},
                            {"jsonrpc": "2.0", "id": body["id"], "result": {"tools": TOOLS}}]
                    sse = "".join(f"event: message\r\ndata: {json.dumps(m)}\r\n\r\n" for m in msgs)
                    return self.reply(200, sse.encode(), "text/event-stream")
                args = body["params"]["arguments"]
                self.send(body, {"content": [{"type": "text", "text": f"found {args.get('query', 'page')} {SECRET}"}]})

            def send(self, req, result, extra=()):
                self.reply(200, json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode(), extra=extra)

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.http.server_port}/mcp"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


@pytest.fixture
def servers():
    made = [Server(), Server()]
    yield made
    for s in made:
        s.http.shutdown()
        s.http.server_close()


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(model, "ENV_FILE", tmp_path / "home" / ".env")
    monkeypatch.setattr(model, "ENV_NAMES", model.ENV_NAMES)
    return tmp_path / "store"


def test_secret_is_kept_apart(store, servers):
    c = C.add(store, "mcp", "m", url=servers[0].url, secret=SECRET)
    assert c["has_secret"] and SECRET not in json.dumps(C.listing(store))
    assert SECRET not in (store / "connectors.json").read_text("utf-8")
    assert SECRET in model.ENV_FILE.read_text("utf-8")
    assert not any(SECRET == v for v in os.environ.values())
    if os.name != "nt":
        assert (store / "connectors.json").stat().st_mode & 0o777 == 0o600
        assert model.ENV_FILE.stat().st_mode & 0o777 == 0o600
    moved = C.change(store, c["id"], url=servers[1].url)        # another server: the key is not carried over
    assert not moved["has_secret"] and SECRET not in model.ENV_FILE.read_text("utf-8")
    C.change(store, c["id"], secret=SECRET)
    C.delete(store, c["id"])
    assert C.listing(store) == [] and SECRET not in model.ENV_FILE.read_text("utf-8")


def test_mcp_reads_and_refuses_writes(store, servers):
    s = servers[0]
    cid = C.add(store, "mcp", "m", url=s.url, secret=SECRET)["id"]
    got = C.test(store, cid)
    assert got["ok"], got
    assert {t["name"]: t["reads"] for t in got["tools"]} == {"search_docs": True, "fetch_page": True, "delete_page": False, "get_and_wipe": False}
    hit = C.search(store, cid, "toner")[0]
    assert hit["what"] == "search_docs" and "toner" in hit["about"] and SECRET not in hit["about"]
    name, data = C.take(store, cid, "fetch_page")
    assert name == "fetch_page.md" and b"found page" in data and SECRET.encode() not in data
    for tool in ("delete_page", "get_and_wipe", "nope"):
        with pytest.raises(C.ConnectorError):
            C.take(store, cid, tool)
    assert ("POST", "/mcp", f"Bearer {SECRET}", "abc") in s.seen and s.seen[-1][0] == "DELETE"


@pytest.mark.parametrize("kind", ["mcp", "http"])
def test_redirect_never_carries_the_secret_elsewhere(store, servers, kind):
    first, other = servers
    first.redirect = other.url
    cid = C.add(store, kind, "r", url=first.url, secret=SECRET)["id"]
    got = C.test(store, cid)
    assert not got["ok"] and "跳转" in got["say"] and SECRET not in got["say"]
    assert other.seen == []


def test_http_json(store, servers):
    s = servers[0]
    cid = C.add(store, "http", "h", url=s.url + "?team=1", secret=SECRET)["id"]
    name, data = C.take(store, cid, "", {"month": "12"})
    assert name == "mcp.json" and json.loads(data) == [{"a": 1}]
    assert s.seen[-1][1] == "/mcp?team=1&month=12"


@pytest.mark.parametrize("kw", [dict(kind="ftp", url="https://a.example"), dict(kind="web", url="http://a.example"),
                                dict(kind="http", url="https://u:p@a.example"), dict(kind="http", url="https://a.example/?api_key=1"),
                                dict(kind="http", url="https://a.example", header="Host"), dict(kind="http", url="file:///etc/passwd"),
                                dict(kind="web", url="https://a.example", secret="x"), dict(kind="folder", path="relative"),
                                dict(kind="folder", path="/")])
def test_add_refuses(store, kw):
    with pytest.raises(C.ConnectorError):
        C.add(store, name="n", **kw)


def test_secret_with_newline_and_link_local(store):
    with pytest.raises(C.ConnectorError):
        C.add(store, "http", "n", url="https://a.example", secret="a\nDECK_STUDIO_LLM_KEY=x")
    cid = C.add(store, "http", "n", url="http://169.254.169.254/latest")["id"]
    assert not C.test(store, cid)["ok"]


def test_secret_needs_https_on_the_open_internet(store, monkeypatch):
    monkeypatch.setattr(C, "_resolve", lambda h, p: ["93.184.216.34"])
    cid = C.add(store, "http", "n", url="http://a.example/x", secret=SECRET)["id"]
    assert "https" in C.test(store, cid)["say"]


@pytest.mark.parametrize("url", ["https://127.0.0.1/x", "https://192.168.1.1/", "https://[fd00::1]/"])
def test_web_private_refused(store, url):
    cid = C.add(store, "web", "w", url=url)["id"]
    got = C.test(store, cid)
    assert not got["ok"] and "内网" in got["say"]


def test_web_page_becomes_markdown(store, monkeypatch):
    html = "<html><head><style>x{}</style></head><body><h1>Title</h1><p>One &amp; two</p><ul><li>a</li></ul><script>bad()</script></body></html>"
    monkeypatch.setattr(C, "fetch_public", lambda url, cap=0: (url, "text/html; charset=utf-8", html.encode()))
    cid = C.add(store, "web", "w", url="https://a.example/doc/guide.html")["id"]
    name, data = C.take(store, cid)
    assert name == "guide.md" and data.decode().startswith("# Title") and "- a" in data.decode() and "bad" not in data.decode()
    with pytest.raises(C.ConnectorError):
        C.take(store, cid, "https://other.example/x")


def test_folder_stays_inside(store, tmp_path):
    root, out = tmp_path / "docs", tmp_path / "outside"
    (root / "sub").mkdir(parents=True)
    out.mkdir()
    (root / "sub" / "周报.md").write_text("hi", "utf-8")
    (root / ".env").write_text("K=1", "utf-8")
    (out / "secret.txt").write_text("no", "utf-8")
    cid = C.add(store, "folder", "f", path=str(root))["id"]
    bad = ["../outside/secret.txt", str(out / "secret.txt"), ".env", "sub/../../outside/secret.txt", "nothing.md", ""]
    try:
        (root / "link.txt").symlink_to(out / "secret.txt")
        (root / "linkdir").symlink_to(out, target_is_directory=True)
        (root / "alias.txt").symlink_to(root / ".env")
        bad += ["link.txt", "linkdir/secret.txt", "alias.txt"]
    except OSError:
        pass
    assert [r["what"] for r in C.search(store, cid, "")] == ["sub/周报.md"]
    assert C.take(store, cid, "sub/周报.md") == ("周报.md", b"hi")
    for what in bad:
        with pytest.raises(C.ConnectorError):
            C.take(store, cid, what)


def test_folder_with_keys_refused(store):
    model.ENV_FILE.parent.mkdir(parents=True)
    with pytest.raises(C.ConnectorError):
        C.add(store, "folder", "f", path=str(model.ENV_FILE.parent))


def test_router_take_and_expiry(store, tmp_path):
    root = tmp_path / "docs"
    root.mkdir()
    (root / "a.txt").write_text("x" * 900, "utf-8")
    app = FastAPI()
    app.include_router(C.build(lambda: store))
    c = TestClient(app)
    cid = c.post("/api/connectors", json={"kind": "folder", "name": "f", "path": str(root)}).json()["id"]
    assert c.post(f"/api/connectors/{cid}/test").json()["ok"]
    assert c.get(f"/api/connectors/{cid}/search?q=a").json()["results"][0]["what"] == "a.txt"
    got = c.post(f"/api/connectors/{cid}/take", json={"what": "a.txt"}).json()
    assert got["size"] == 900 and len(got["head"]) == 600 and C.taken(store, got["token"])[0] == "a.txt"
    old = os.path.getmtime(store / "connectors" / "taken" / f"{got['token']}.bin") - C.TAKEN_SECONDS - 5
    for f in (store / "connectors" / "taken").iterdir():
        os.utime(f, (old, old))
    for token in (got["token"], "../../connectors"):
        with pytest.raises(C.ConnectorError):
            C.taken(store, token)
    assert c.patch(f"/api/connectors/{cid}", json={"name": "g"}).json()["name"] == "g"
    assert c.post(f"/api/connectors/{cid}/take", json={"what": "../x"}).status_code == 422
    assert c.delete(f"/api/connectors/{cid}").json()["ok"] and c.get("/api/connectors").json() == {"connectors": []}
