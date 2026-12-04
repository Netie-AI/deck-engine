"""Studio generation over HTTP: OpenVault by default, Cursor when DECK_STUDIO_CURSOR is exactly 1.

Offline: a fake HTTP server on 127.0.0.1. No network, no SDK, no live key.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from deck_engine.studio import model, provider


def _reply(text="{\"title\": \"ok\"}", status=200, extra=None):
    body = {"choices": [{"message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 5}}
    if extra:
        body.update(extra)
    raw = json.dumps(body).encode()
    return status, raw


def _serve(handler):
    srv = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _handler(seen, on_post=None):
    class Stub(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            raw = self.rfile.read(int(self.headers["content-length"]))
            body = json.loads(raw)
            rec = {"path": self.path, "body": body, "auth": self.headers.get("Authorization") or ""}
            seen.append(rec)
            status, data = (on_post(rec) if on_post else _reply())
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    return Stub


def test_openvault_sends_a_role_and_never_a_model_name(monkeypatch):
    seen = []
    srv = _serve(_handler(seen))
    try:
        monkeypatch.delenv("DECK_STUDIO_CURSOR", raising=False)
        monkeypatch.setenv("OPENVAULT_KEY", "test-not-a-real-key")
        monkeypatch.setenv("OPENVAULT_URL", f"http://127.0.0.1:{srv.server_port}")
        text, usage = model.ask("sys", "write the deck", model="reason", max_tokens=100)
    finally:
        srv.shutdown()
    assert json.loads(text) == {"title": "ok"}
    assert usage["role"] == "reason" and usage["provider"] == "openvault"
    assert seen[0]["path"] == "/v1/chat/completions"
    body = seen[0]["body"]
    assert body["role"] == "reason" and body["service_id"] == "deck-studio"
    assert "model" not in body
    assert body["messages"][0]["role"] == "system" and body["messages"][1]["content"] == "write the deck"
    assert seen[0]["auth"] == "Bearer test-not-a-real-key"


def test_leftover_model_id_is_dropped_and_a_role_is_sent(monkeypatch):
    seen = []
    srv = _serve(_handler(seen))
    try:
        monkeypatch.delenv("DECK_STUDIO_CURSOR", raising=False)
        monkeypatch.setenv("OPENVAULT_KEY", "test-not-a-real-key")
        monkeypatch.setenv("OPENVAULT_URL", f"http://127.0.0.1:{srv.server_port}")
        model.ask("sys", "hi", model="claude-sonnet-5-5", max_tokens=40)
    finally:
        srv.shutdown()
    body = seen[0]["body"]
    assert "model" not in body
    assert body["role"] == model.MODEL
    assert body["role"] in provider.OV_ROLES


def test_cursor_flag_is_on_only_for_exact_digit_1(monkeypatch):
    seen = []
    srv = _serve(_handler(seen))
    try:
        monkeypatch.setenv("CURSOR_API_KEY", "test-not-a-real-key")
        monkeypatch.setenv("CURSOR_API_BASE", f"http://127.0.0.1:{srv.server_port}/v1")
        monkeypatch.setenv("OPENVAULT_KEY", "should-not-be-used")
        monkeypatch.setenv("OPENVAULT_URL", "http://127.0.0.1:9")
        for off in ("true", "yes", "01", "1 ", " 1", ""):
            monkeypatch.setenv("DECK_STUDIO_CURSOR", off)
            assert provider.use_cursor() is False, off
        monkeypatch.setenv("DECK_STUDIO_CURSOR", "1")
        assert provider.use_cursor() is True
        text, usage = model.ask("sys", "hi", model="ontology", max_tokens=40)
    finally:
        srv.shutdown()
    assert "ok" in text and usage["provider"] == "cursor"
    assert seen[0]["path"] == "/v1/chat/completions"
    body = seen[0]["body"]
    assert "model" not in body and "role" not in body
    assert seen[0]["auth"] == "Bearer test-not-a-real-key"


def test_missing_provider_is_an_honest_message_not_a_stack_trace(monkeypatch):
    for n in ("OPENVAULT_KEY", "OPENVAULT_URL", "OPENVAULT_BASE_URL", "CURSOR_API_KEY"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.delenv("DECK_STUDIO_CURSOR", raising=False)
    assert model.available() is False
    with pytest.raises(model.ModelError) as ei:
        model.ask("sys", "hi")
    msg = str(ei.value)
    assert "OPENVAULT_KEY" in msg and "DECK_STUDIO_CURSOR=1" in msg
    assert "Traceback" not in msg
    monkeypatch.setenv("DECK_STUDIO_CURSOR", "1")
    with pytest.raises(model.ModelError) as ei:
        model.ask("sys", "hi")
    assert "CURSOR_API_KEY" in str(ei.value)
    assert "Traceback" not in str(ei.value)


def test_provider_http_error_is_plain_and_never_echoes_the_key(monkeypatch):
    def refuse(rec):
        err = json.dumps({"error": {"message": "bad key test-not-a-real-key", "type": "authentication_error"}}).encode()
        return 401, err
    seen = []
    srv = _serve(_handler(seen, refuse))
    try:
        monkeypatch.delenv("DECK_STUDIO_CURSOR", raising=False)
        monkeypatch.setenv("OPENVAULT_KEY", "test-not-a-real-key")
        monkeypatch.setenv("OPENVAULT_URL", f"http://127.0.0.1:{srv.server_port}")
        with pytest.raises(model.ModelError) as ei:
            model.ask("sys", "hi")
    finally:
        srv.shutdown()
    msg = str(ei.value)
    assert "401" in msg and "test-not-a-real-key" not in msg
    assert "Traceback" not in msg


def test_flag_off_uses_openvault_even_when_a_cursor_key_is_set(monkeypatch):
    seen = []
    srv = _serve(_handler(seen))
    try:
        monkeypatch.setenv("DECK_STUDIO_CURSOR", "true")  # not the digit 1
        monkeypatch.setenv("CURSOR_API_KEY", "test-not-a-real-key")
        monkeypatch.setenv("OPENVAULT_KEY", "test-not-a-real-key")
        monkeypatch.setenv("OPENVAULT_URL", f"http://127.0.0.1:{srv.server_port}")
        model.ask("sys", "hi", model="summarize")
    finally:
        srv.shutdown()
    assert seen[0]["body"]["role"] == "summarize"
    assert seen[0]["path"] == "/v1/chat/completions"


# ---------------------------------------------------------------- the ladder: none, mock, claude-cli, api (rungs 1 to 3)

def _clear(monkeypatch):
    for k in ("DECK_STUDIO_PROVIDER", "DECK_STUDIO_CURSOR", "OPENVAULT_KEY", "OPENVAULT_URL", "OPENVAULT_BASE_URL",
              "CURSOR_API_KEY", "DECK_STUDIO_MOCK_DIR", "DECK_STUDIO_MOCK_RECORD", "DECK_STUDIO_CLI_OFF",
              "DECK_STUDIO_CLAUDE", "DECK_STUDIO_PROVIDER_TIMEOUT"):
        monkeypatch.delenv(k, raising=False)


def _fixture(d, name, content=None, label="SIMULATED", **kw):
    resp = {"id": "chatcmpl-fixture", "object": "chat.completion",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 7}}
    fx = {"label": label, "match": kw.pop("match", {}), "response": kw.pop("response", resp), **kw}
    if label is None:
        fx.pop("label")
    (d / name).write_text(json.dumps(fx), encoding="utf-8")


def test_nothing_configured_is_provider_none_and_says_so(monkeypatch):
    _clear(monkeypatch)
    assert provider.name() == "none" and provider.kind() == "none" and provider.problem() is None
    info = model.info()
    assert info["provider"] == "none" and info["provider_kind"] == "none" and info["available"] is False
    with pytest.raises(model.ModelError):
        model.ask("sys", "hello")


def test_unknown_provider_fails_loud_everywhere(monkeypatch, tmp_path):
    from deck_engine.studio import app as studio
    _clear(monkeypatch)
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "gpt-4")
    with pytest.raises(provider.ProviderError, match="not a provider"):
        provider.name()
    with pytest.raises(provider.ProviderError):
        model.ask("sys", "hello")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    with pytest.raises(SystemExit, match="not a provider"):
        studio.create_app()


@pytest.mark.parametrize("env", [{"DECK_STUDIO_PROVIDER": "openvault"}, {"DECK_STUDIO_PROVIDER": "cursor"},
                                 {"DECK_STUDIO_CURSOR": "1"}, {"DECK_STUDIO_PROVIDER": "mock", "DECK_STUDIO_MOCK_DIR": "/nonexistent-fixtures"}])
def test_a_chosen_provider_that_cannot_run_never_becomes_none(monkeypatch, tmp_path, env):
    """No silent fallback: the studio refuses to start, and a call says why, instead of running rules-only."""
    from deck_engine.studio import app as studio
    _clear(monkeypatch)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert provider.name() != "none" and provider.problem()
    assert model.available() is False
    with pytest.raises(model.ModelError) as e:
        model.ask("sys", "hello")
    assert "provider none" not in str(e.value)
    monkeypatch.setattr(studio, "STORE", tmp_path)
    with pytest.raises(SystemExit, match="will not start"):
        studio.create_app()


def test_mock_replays_the_wire_format_and_labels_it(monkeypatch, tmp_path):
    _clear(monkeypatch)
    _fixture(tmp_path, "10-outline.json", '{"title": "Warehouse load"}', match={"role": "reason", "contains": ["Plan the storyline"]})
    _fixture(tmp_path, "20-panel.json", '{"score": 70}', label="VERIFIED-claude-cli", match={"role": "summarize"})
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "mock")
    monkeypatch.setenv("DECK_STUDIO_MOCK_DIR", str(tmp_path))
    assert provider.validate() == "mock" and model.info()["provider_kind"] == "mock"
    text, usage = model.ask("SYS", "Plan the storyline only", model="reason")
    assert model.json_from(text) == {"title": "Warehouse load"}
    assert usage["provider"] == "mock" and usage["kind"] == "mock" and usage["label"] == "SIMULATED"
    assert usage["fixtures"] == ["10-outline.json [SIMULATED]"] and usage["input_tokens"] == 11
    text, usage = model.ask("SYS", "Review the deck", model="summarize")
    assert usage["label"] == "VERIFIED" and model.json_from(text) == {"score": 70}
    with pytest.raises(model.ModelError, match="no fixture matches"):
        model.ask("SYS", "Something nobody recorded", model="reason")


def test_mock_records_an_unknown_request_and_still_fails(monkeypatch, tmp_path):
    _clear(monkeypatch)
    fx, rec = tmp_path / "fx", tmp_path / "rec"
    fx.mkdir()
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "mock")
    monkeypatch.setenv("DECK_STUDIO_MOCK_DIR", str(fx))
    monkeypatch.setenv("DECK_STUDIO_MOCK_RECORD", str(rec))
    with pytest.raises(model.ModelError, match="saved as pending-001"):
        model.ask("SYS", "A new flow", model="ontology")
    saved = json.loads((rec / "pending-001.request.json").read_text(encoding="utf-8"))
    assert saved["turn"] == 0 and saved["body"]["role"] == "ontology" and "model" not in saved["body"]
    assert saved["body"]["messages"][1]["content"] == "A new flow"


def test_mock_scripted_delay_is_a_timeout_and_errors_are_plain(monkeypatch, tmp_path):
    _clear(monkeypatch)
    _fixture(tmp_path, "10-slow.json", "{}", match={"contains": ["slow"]}, delay_s=5)
    _fixture(tmp_path, "20-busy.json", match={"contains": ["busy"]}, status=429,
             response={"error": {"type": "rate_limit_error", "message": "slow down"}})
    _fixture(tmp_path, "30-unlabelled.json", "{}", label=None, match={"contains": ["nolabel"]})
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "mock")
    monkeypatch.setenv("DECK_STUDIO_MOCK_DIR", str(tmp_path))
    monkeypatch.setenv("DECK_STUDIO_PROVIDER_TIMEOUT", "0.2")
    import time as _t
    t0 = _t.time()
    with pytest.raises(model.ModelError, match="timed out after 0.2 s"):
        model.ask("SYS", "a slow one")
    assert _t.time() - t0 < 2
    with pytest.raises(model.ModelError, match="rate limiting"):
        model.ask("SYS", "a busy one")
    with pytest.raises(model.ModelError, match="no label"):
        model.ask("SYS", "nolabel")


def test_mock_runs_the_tool_loop_like_the_wire(monkeypatch, tmp_path):
    _clear(monkeypatch)
    call = {"id": "call_1", "type": "function", "function": {"name": "query_table", "arguments": json.dumps({"dataset": "w"})}}
    _fixture(tmp_path, "10-turn0.json", match={"turn": 0}, response={
        "choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [call]}, "finish_reason": "tool_calls"}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2}})
    _fixture(tmp_path, "20-turn1.json", '{"done": true}', match={"turn": 1, "contains": ["rows: 5"]})
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "mock")
    monkeypatch.setenv("DECK_STUDIO_MOCK_DIR", str(tmp_path))
    ran = []
    text, usage = model.ask("SYS", "write", tools=[{"name": "query_table", "input_schema": {"type": "object"}}],
                            run_tool=lambda n, i: (ran.append((n, i)) or "rows: 5", False))
    assert ran == [("query_table", {"dataset": "w"})] and model.json_from(text) == {"done": True}
    assert usage["tool_turns"] == 1 and usage["input_tokens"] == 16


def _fake_claude(tmp_path, reply: dict, code: int = 0):
    """A stand-in `claude` executable: records its argv and stdin, prints a reply shaped like
    `claude -p --output-format json`."""
    import sys
    log = tmp_path / "claude-call.json"
    exe = tmp_path / "claude"
    exe.write_text(f"""#!{sys.executable}
import json, sys
open({str(log)!r}, "w").write(json.dumps({{"argv": sys.argv[1:], "stdin": sys.stdin.read()}}))
print(json.dumps({reply!r}))
sys.exit({code})
""", encoding="utf-8")
    exe.chmod(0o755)
    return exe, log


def test_claude_cli_runs_print_mode_json_with_its_tools_off(monkeypatch, tmp_path):
    _clear(monkeypatch)
    exe, log = _fake_claude(tmp_path, {"type": "result", "subtype": "success", "is_error": False, "result": '{"title": "From the CLI"}',
                                       "usage": {"input_tokens": 40, "output_tokens": 9, "cache_read_input_tokens": 3}})
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "claude-cli")
    monkeypatch.setenv("DECK_STUDIO_CLAUDE", str(exe))
    assert provider.validate() == "claude-cli" and provider.kind() == "claude-cli"
    text, usage = model.ask("THE SKILL PACK", "Plan the storyline", model="reason",
                            schema={"type": "object", "properties": {"title": {"type": "string"}}})
    call = json.loads(log.read_text())
    argv = call["argv"]
    assert argv[:3] == ["-p", "--output-format", "json"] and "--bare" not in argv
    assert argv[argv.index("--tools") + 1] == ""                       # Claude Code's own tools are off
    assert "SYSTEM\nTHE SKILL PACK" in call["stdin"] and "REQUEST\nPlan the storyline" in call["stdin"]
    assert "JSON schema" in call["stdin"]
    assert model.json_from(text) == {"title": "From the CLI"}
    assert usage == {"model": "reason", "role": "reason", "provider": "claude-cli", "kind": "claude-cli",
                     "input_tokens": 40, "output_tokens": 9, "cache_read_tokens": 3}
    text, usage = model.ask("S", "write", tools=[{"name": "query_table"}], run_tool=lambda n, i: ("", False))
    assert "runs no studio tools" in usage["note"]                     # degradation shows in the output


def test_claude_cli_errors_and_the_shipping_guard(monkeypatch, tmp_path):
    from deck_engine.studio import app as studio
    _clear(monkeypatch)
    exe, _ = _fake_claude(tmp_path, {"type": "result", "subtype": "error_max_turns", "is_error": True, "result": "limit"})
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "claude-cli")
    monkeypatch.setenv("DECK_STUDIO_CLAUDE", str(exe))
    with pytest.raises(model.ModelError, match="claude-cli returned an error"):
        model.ask("S", "x")
    monkeypatch.setenv("DECK_STUDIO_CLI_OFF", "1")                    # set in the Docker image: it never ships
    assert "never ships" in provider.problem()
    with pytest.raises(model.ModelError, match="never ships"):
        model.ask("S", "x")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    with pytest.raises(SystemExit, match="never ships"):
        studio.create_app()
    monkeypatch.delenv("DECK_STUDIO_CLI_OFF")
    monkeypatch.setenv("DECK_STUDIO_CLAUDE", str(tmp_path / "no-such-claude"))
    assert "no claude executable" in provider.problem()


def test_the_image_refuses_claude_cli():
    from pathlib import Path
    text = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text(encoding="utf-8")
    assert "DECK_STUDIO_CLI_OFF=1" in text
