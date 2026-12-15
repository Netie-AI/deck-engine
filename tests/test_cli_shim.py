"""The CLI shim answers the OpenAI chat call the studio makes, through a fake `claude` on PATH (no network)."""
import base64
import json
import os
import stat
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from deck_engine.studio import cli_shim

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
prompt = sys.stdin.read()
model = args[args.index("--model") + 1]
tools = args[args.index("--allowedTools") + 1]
system = args[args.index("--system-prompt") + 1] if "--system-prompt" in args else ""
pics = [p for p in os.listdir(".") if p.startswith("picture-")]
open(os.environ["FAKE_LOG"], "a").write(json.dumps({"model": model, "tools": tools, "system": system,
                                                   "prompt": prompt, "pics": pics}) + "\n")
assert "--output-format" in args and args[args.index("--output-format") + 1] == "stream-json" and "--verbose" in args
tool = lambda n: {"type": "tool_use", "name": n, "input": {}}
print(json.dumps({"type": "assistant", "message": {"content": [tool("ToolSearch"), tool("WebSearch")]}}))
print(json.dumps({"type": "assistant", "message": {"content": [tool("WebSearch"), {"type": "text", "text": "x"}]}}))
print(json.dumps({"type": "result", "result": '{"ok": 1}', "is_error": False,
                  "usage": {"input_tokens": 5, "output_tokens": 3, "server_tool_use": {"web_search_requests": 0}}}))
'''


@pytest.fixture()
def server(tmp_path, monkeypatch):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    f = bin_ / "claude"
    f.write_text(FAKE)
    f.chmod(f.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "log.jsonl"))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), cli_shim.handler(cli_shim.Shim("k1", 2, "Read,WebSearch,WebFetch", 30)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", tmp_path / "log.jsonl"
    srv.shutdown()


def call(url, body, key="k1", path="/v1/chat/completions"):
    req = urllib.request.Request(url + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def test_chat_call_maps_model_system_json_and_web(server):
    url, log = server
    png = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()
    out = call(url, {"model": "claude-haiku-5-5", "response_format": {"type": "json_object"},
                     "messages": [{"role": "system", "content": "You write specs."},
                                  {"role": "user", "content": [{"type": "text", "text": "rebuild this"},
                                                               {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{png}"}}]}]})
    assert out["choices"][0]["message"]["content"] == '{"ok": 1}'
    assert out["model"] == "claude-haiku-5-5"                       # echoes the id asked for
    assert out["usage"]["total_tokens"] == 8 and out["usage"]["web_searches"] == 2
    seen = json.loads(log.read_text().splitlines()[-1])
    assert seen["model"] == "haiku" and seen["system"] == "You write specs."
    assert "WebSearch" in seen["tools"] and "Read" in seen["tools"]
    assert "JSON only" in seen["prompt"] and "Picture 1:" in seen["prompt"] and seen["pics"] == ["picture-1.png"]


def test_turns_become_a_transcript_and_unknown_models_run_sonnet(server):
    url, log = server
    call(url, {"model": "deepseek-v4.1-flash", "messages": [
        {"role": "user", "content": "first"}, {"role": "assistant", "content": "draft"},
        {"role": "user", "content": "fix it"}]})
    seen = json.loads(log.read_text().splitlines()[-1])
    assert seen["model"] == "sonnet"
    assert "ASSISTANT: draft" in seen["prompt"] and "answer this one): fix it" in seen["prompt"]


def test_key_is_required_and_models_listed(server):
    url, _ = server
    with pytest.raises(urllib.error.HTTPError) as e:
        call(url, {"messages": [{"role": "user", "content": "x"}]}, key="wrong")
    assert e.value.code == 401
    req = urllib.request.Request(url + "/v1/models", headers={"Authorization": "Bearer k1"})
    ids = [m["id"] for m in json.loads(urllib.request.urlopen(req, timeout=10).read())["data"]]
    assert "claude-sonnet-5-5" in ids


def test_binds_loopback_only():
    src = open(cli_shim.__file__, encoding="utf-8").read()
    assert 'ThreadingHTTPServer(("127.0.0.1", a.port)' in src
