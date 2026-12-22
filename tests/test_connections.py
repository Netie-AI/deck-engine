"""Settings page providers (connections.py): add a provider and its models, save the key, test, make it active.

A stand-in OpenAI-compatible endpoint answers /models and /chat/completions. The key must never come back
from any route or land in providers.json.
"""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

KEY = "sk-fake-test-key-123"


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
            return self._send(200, {"data": [{"id": "deepseek-v4.1-flash"}, {"id": "qwen4-35b-a3b"}, {"id": "bad id!"}]})
        self._send(404, {})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("Authorization") != f"Bearer {KEY}":
            return self._send(401, {"error": {"message": f"invalid key {self.headers.get('Authorization')}"}})
        if body["model"] == "glm-5.3-flash":
            return self._send(503, {"error": {"message": "no available channel for this model"}})
        self._send(200, {"choices": [{"message": {"role": "assistant", "content": "ok"}}]})


@pytest.fixture(scope="module")
def llm():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeLLM)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/v1"
    srv.shutdown()


@pytest.fixture
def client(tmp_path, monkeypatch, policy):
    from deck_engine.studio import connections, model
    # every name the page may set: monkeypatch puts them back as they were after the test
    for n in connections.SET_BY_PAGE + tuple(k["key"] for k in connections.KINDS.values()) + (
            "ASCEND_API_MAX", "ASCEND_API_DEF", "ASCEND_API_FREE", "OPENVAULT_KEY", "OPENVAULT_URL", "DECK_STUDIO_CURSOR"):
        monkeypatch.setenv(n, "x")   # setenv first: delenv alone does not record a name that was never set,
        monkeypatch.delenv(n)        # so a value the page sets later would leak into the next test
    monkeypatch.setenv("DECK_STUDIO_STORE", str(tmp_path))
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(model, "ENV_FILE", tmp_path / ".env")
    import importlib
    from deck_engine.studio import app as appmod
    importlib.reload(appmod)
    from fastapi.testclient import TestClient
    return TestClient(appmod.create_app())


def prov(llm, **kw):
    p = {"kind": "ascend", "base": llm, "proxy": False,
         "models": [{"id": "deepseek-v4.1-flash", "max_tokens": 32768}, {"id": "qwen4-35b-a3b", "max_tokens": 16384},
                    {"id": "glm-5.3-flash", "max_tokens": 8192}],
         "model": "deepseek-v4.1-flash", "vision": "", "fallback": ["qwen4-35b-a3b"]}
    return {**p, **kw}


def test_presets_without_a_file(client):
    r = client.get("/api/providers").json()
    assert r["active"] is None and not r["available"]
    kinds = {p["kind"]: p for p in r["providers"]}
    assert set(kinds) == {"ascend", "deepseek", "qwen", "custom"}
    assert kinds["ascend"]["base"] == "http://models.ascend.huawei.com/v1" and not kinds["ascend"]["key_set"]


def test_full_flow_key_never_returned(client, llm, tmp_path):
    from deck_engine.studio import provider
    r = client.put("/api/providers/ascend/key", json={"key": KEY})
    assert r.status_code == 200 and KEY not in r.text
    assert next(p for p in r.json()["providers"] if p["kind"] == "ascend")["key_set"]
    env = (tmp_path / ".env").read_text()
    assert f"ASCEND_API_KEY={KEY}" in env
    if os.name != "nt":
        assert oct((tmp_path / ".env").stat().st_mode & 0o777) == "0o600"

    t = client.post("/api/providers/test", json={"provider": prov(llm), "model": None}).json()
    assert t["ok"] and t["reply"] == "ok" and t["model"] == "deepseek-v4.1-flash"
    bad = client.post("/api/providers/test", json={"provider": prov(llm), "model": "glm-5.3-flash"}).json()
    assert not bad["ok"] and "not in your key's group" in bad["error"]
    assert client.post("/api/providers/models", json=prov(llm)).json()["models"] == ["deepseek-v4.1-flash", "qwen4-35b-a3b"]

    r = client.put("/api/providers", json={"active": "ascend", "providers": [prov(llm)]})
    assert r.status_code == 200 and KEY not in r.text and r.json()["active"] == "ascend"
    saved = (tmp_path / "providers.json").read_text()
    assert KEY not in saved and json.loads(saved)["active"] == "ascend"
    # provider.py now uses exactly what the page set
    assert provider.which() == "ascend" and provider.available()
    c = provider.direct_config()
    assert (c["base"], c["model"], c["cap"], c["chain"], c["proxy"]) == (
        llm, "deepseek-v4.1-flash", 32768, ["deepseek-v4.1-flash", "qwen4-35b-a3b"], False)
    text, _ = provider.complete("reason", [{"role": "user", "content": "hi"}], max_tokens=100)
    assert text == "ok"
    info = client.get("/api/info").json()["model"]
    assert info["available"] and info["llm_model"] == "deepseek-v4.1-flash" and KEY not in json.dumps(info)

    # removing the key: gone from the file and the process
    r = client.put("/api/providers/ascend/key", json={"key": ""}).json()
    assert not next(p for p in r["providers"] if p["kind"] == "ascend")["key_set"]
    assert KEY not in (tmp_path / ".env").read_text()


def test_wrong_key_is_redacted(client, llm):
    client.put("/api/providers/ascend/key", json={"key": "sk-wrong-key-999"})
    t = client.post("/api/providers/test", json={"provider": prov(llm)}).json()
    assert not t["ok"] and t["status"] == 401 and "sk-wrong-key-999" not in json.dumps(t) and "key is wrong" in t["error"]


@pytest.mark.parametrize("bad, words", [
    ({"base": "ftp://x"}, "base URL"),
    ({"model": "not-listed"}, "not a chat model in the list"),
    ({"models": [{"id": "a b c", "max_tokens": 1000}]}, "characters"),
    ({"vision": "nope"}, "picture model"),
])
def test_bad_settings_refused(client, llm, bad, words):
    r = client.put("/api/providers", json={"active": None, "providers": [prov(llm, **bad)]})
    assert r.status_code == 422 and words in r.json()["error"]


def test_active_needs_model_and_other_site_refused(client, llm):
    r = client.put("/api/providers", json={"active": "custom", "providers": []})
    assert r.status_code == 422 and "base URL and a model" in r.json()["error"]
    r = client.put("/api/providers/ascend/key", json={"key": KEY}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_no_file_leaves_environment_alone(client, monkeypatch):  # the client fixture recorded every name
    from deck_engine.studio import connections, provider
    monkeypatch.setenv("DEEPSEEK_API_KEY", "x")
    connections.apply(connections.load(__import__("pathlib").Path(os.environ["DECK_STUDIO_STORE"])))
    assert provider.which() == "deepseek"


CURLS = """curl http://models.ascend.huawei.com/v1/chat/completions \\
  -H "Authorization: Bearer $NEW_API_KEY" -H "Content-Type: application/json" \\
  -d '{"model": "glm-5.3-flash", "messages": [{"role": "user", "content": "hi"}], "temperature": 0.7}'
curl http://models.ascend.huawei.com/v1/chat/completions -H "Authorization: Bearer $NEW_API_KEY" \\
  -d '{ "model": "qwen3-asr-1.7b", "messages": [] }'
curl http://models.ascend.huawei.com/v1/images/generations -H "Authorization: Bearer $NEW_API_KEY" \\
  -d '{"model": "qwen-image-2.1", "prompt": "koi", "size": "1024x1024", "n": 1}'
curl http://models.ascend.huawei.com/v1/chat/completions -d '{"model": "platform-tts", "messages": []}'
curl http://models.ascend.huawei.com/v1/chat/completions -d '{"model": "platform-tts", "messages": []}'
"""


def test_paste_curls_adds_models_with_types(client, tmp_path):
    r = client.post("/api/providers/curl", json={"text": CURLS})
    assert r.status_code == 200, r.text
    got = r.json()
    assert {(a["model"], a["type"]) for a in got["added"]} == {
        ("glm-5.3-flash", "chat"), ("qwen3-asr-1.7b", "asr"), ("qwen-image-2.1", "image"), ("platform-tts", "speech")}
    assert got["providers"] == ["Ascend Model Plaza"] and not got["key_in_paste"] and not got["key_saved"]
    asc = next(p for p in got["state"]["providers"] if p["kind"] == "ascend")
    assert asc["base"] == "http://models.ascend.huawei.com/v1"
    assert [m["id"] for m in asc["models"]].count("platform-tts") == 1          # pasted twice, kept once
    again = client.post("/api/providers/curl", json={"text": CURLS}).json()
    assert again["added"] == [] and "glm-5.3-flash" in again["already"]
    # only chat models can be the default
    bad = dict(asc, model="qwen-image-2.1")
    r = client.put("/api/providers", json={"active": "ascend", "providers": [{k: bad[k] for k in ("kind", "base", "proxy", "models", "model", "vision", "fallback")}]})
    assert r.status_code == 422 and "chat model" in r.json()["error"]


def test_paste_curl_with_a_real_key_saves_it_never_returns_it(client, llm, tmp_path):
    text = f'curl {llm}/chat/completions -H "Authorization: Bearer {KEY}" -d \'{{"model": "my-model"}}\''
    r = client.post("/api/providers/curl", json={"text": text})
    assert r.status_code == 200 and KEY not in r.text
    got = r.json()
    assert got["key_saved"] and got["providers"] == ["OpenAI-compatible"]
    assert f"DECK_STUDIO_LLM_KEY={KEY}" in (tmp_path / ".env").read_text()
    assert KEY not in (tmp_path / "providers.json").read_text()
    assert client.post("/api/providers/curl", json={"text": "hello"}).status_code == 422


def test_kb_link_from_settings(client, tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_KB_URL", "x")
    monkeypatch.setenv("DECK_STUDIO_KB_TOKEN", "x")
    monkeypatch.delenv("DECK_STUDIO_KB_URL")
    monkeypatch.delenv("DECK_STUDIO_KB_TOKEN")
    assert not client.get("/api/kb/status").json()["configured"]
    r = client.put("/api/kb/link", json={"url": "http://127.0.0.1:9/", "token": "kb-secret-token"})
    assert r.status_code == 200 and "kb-secret-token" not in r.text
    got = r.json()
    assert got["configured"] and not got["ok"] and got["url"] == "http://127.0.0.1:9"   # saved, nothing listening
    env = (tmp_path / ".env").read_text()
    assert "DECK_STUDIO_KB_URL=http://127.0.0.1:9" in env and "DECK_STUDIO_KB_TOKEN=kb-secret-token" in env
    assert client.put("/api/kb/link", json={"url": "ftp://x"}).status_code == 422
