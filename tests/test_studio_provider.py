"""Studio generation over HTTP: OpenVault by default, Cursor when DECK_STUDIO_CURSOR is exactly 1,
DeepSeek, Qwen or a custom OpenAI-compatible endpoint with a key of your own.

Offline: a fake HTTP server on 127.0.0.1. No network, no SDK, no live key.
"""
from __future__ import annotations

import json
import threading
import time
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
            rec = {"path": self.path, "body": body, "auth": self.headers.get("Authorization") or "",
                   "goog": self.headers.get("X-Goog-Api-Key") or self.headers.get("x-goog-api-key") or ""}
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


DIRECT_NAMES = ("DECK_STUDIO_PROVIDER", "ASCEND_API_KEY", "ASCEND_API_MAX", "ASCEND_API_DEF", "ASCEND_API_FREE",
                "ASCEND_API_TIER", "DECK_STUDIO_LLM_FALLBACK", "DECK_STUDIO_LLM_VISION_MODEL",
                "DECK_STUDIO_LLM_PROXY", "DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "QWEN_API_KEY",
                "DECK_STUDIO_LLM_BASE_URL", "DECK_STUDIO_LLM_KEY", "DECK_STUDIO_LLM_MODEL", "DECK_STUDIO_LLM_MAX_TOKENS",
                "GEMINI_API_KEY", "DECK_STUDIO_SHIM_KEY", "ANTHROPIC_API_KEY")


@pytest.fixture(autouse=True)
def _no_direct_env(monkeypatch):
    for n in DIRECT_NAMES:
        monkeypatch.delenv(n, raising=False)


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


def _no_vault(monkeypatch):
    for n in ("OPENVAULT_KEY", "OPENVAULT_URL", "OPENVAULT_BASE_URL", "DECK_STUDIO_CURSOR"):
        monkeypatch.delenv(n, raising=False)


def test_deepseek_key_alone_picks_deepseek_and_sends_a_model_id(monkeypatch):
    seen = []
    srv = _serve(_handler(seen))
    try:
        _no_vault(monkeypatch)
        monkeypatch.setenv("DEEPSEEK_API_KEY", "test-not-a-real-key")
        monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}")
        assert provider.which() == "deepseek" and model.available()
        text, usage = model.ask("sys", "write", model="reason", max_tokens=64000,
                                schema={"type": "object", "properties": {"title": {"type": "string"}}})
    finally:
        srv.shutdown()
    body = seen[0]["body"]
    assert seen[0]["path"] == "/chat/completions"
    assert body["model"] == "deepseek-flash" and "role" not in body and "service_id" not in body
    assert body["max_tokens"] == provider.DIRECT["deepseek"]["cap"]          # capped, not 64000
    assert body["response_format"] == {"type": "json_object"}               # DeepSeek has no json_schema
    assert "JSON Schema" in body["messages"][0]["content"] and body["messages"][0]["content"].startswith("sys")
    assert seen[0]["auth"] == "Bearer test-not-a-real-key"
    assert usage["provider"] == "deepseek" and usage["model"] == "deepseek-flash" and usage["role"] == "reason"
    assert json.loads(text) == {"title": "ok"}
    info = model.info()
    assert info["provider_label"] == "DeepSeek" and info["llm_model"] == "deepseek-flash"
    assert "test-not-a-real-key" not in json.dumps(info)


def test_vault_wins_over_a_deepseek_key_unless_the_provider_is_named(monkeypatch):
    _no_vault(monkeypatch)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k1")
    monkeypatch.setenv("OPENVAULT_KEY", "k2")
    assert provider.which() == "openvault"
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "DeepSeek")
    assert provider.which() == "deepseek"


def test_qwen_uses_dashscope_key_and_model_override(monkeypatch):
    seen = []
    srv = _serve(_handler(seen))
    try:
        _no_vault(monkeypatch)
        monkeypatch.setenv("DASHSCOPE_API_KEY", "test-not-a-real-key")
        monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}/compatible-mode/v1")
        monkeypatch.setenv("DECK_STUDIO_LLM_MODEL", "qwen3.5-flash")
        assert provider.which() == "qwen"
        model.ask("sys", "hi", max_tokens=100)
    finally:
        srv.shutdown()
    assert seen[0]["path"] == "/compatible-mode/v1/chat/completions"
    assert seen[0]["body"]["model"] == "qwen3.5-flash" and seen[0]["body"]["max_tokens"] == 100


def test_gemini_sends_bearer_not_goog_api_key(monkeypatch):
    seen = []
    srv = _serve(_handler(seen))
    try:
        _no_vault(monkeypatch)
        monkeypatch.setenv("DECK_STUDIO_PROVIDER", "gemini")
        monkeypatch.setenv("GEMINI_API_KEY", "test-not-a-real-key")
        monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1beta/openai")
        cfg = provider.direct_config()
        assert cfg["model"] == "gemini-flash-latest"
        assert cfg["vision"] == "gemini-3.8-flash"
        assert "gemini-3.8-flash" in cfg["chain"] and "gemini-pro-latest" in cfg["chain"]
        model.ask("sys", "hi", max_tokens=80)
    finally:
        srv.shutdown()
    assert seen[0]["path"] == "/v1beta/openai/chat/completions"
    assert seen[0]["auth"] == "Bearer test-not-a-real-key"
    assert seen[0]["goog"] == ""
    assert seen[0]["body"]["model"] == "gemini-flash-latest"


def test_custom_local_endpoint_needs_no_key_and_drops_thinking(monkeypatch):
    seen = []
    srv = _serve(_handler(seen, lambda rec: _reply("<think>plan the deck</think>\n{\"title\": \"ok\"}")))
    try:
        _no_vault(monkeypatch)
        monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1")
        assert provider.which() == "custom" and not model.available()   # no model id yet
        assert "DECK_STUDIO_LLM_MODEL" in provider.missing_message()
        monkeypatch.setenv("DECK_STUDIO_LLM_MODEL", "Qwen/Qwen3.5-35B-A3B")
        text, _ = model.ask("sys", "hi", max_tokens=100)
    finally:
        srv.shutdown()
    assert json.loads(text) == {"title": "ok"}
    assert seen[0]["auth"] == "" and seen[0]["body"]["model"] == "Qwen/Qwen3.5-35B-A3B"


def test_unknown_provider_fails_loud(monkeypatch):
    _no_vault(monkeypatch)
    monkeypatch.setenv("OPENVAULT_KEY", "k")
    for bad in ("not-a-provider", "cursor"):
        monkeypatch.setenv("DECK_STUDIO_PROVIDER", bad)
        assert model.available() is False
        with pytest.raises(model.ModelError) as ei:
            model.ask("sys", "hi")
        assert "unknown DECK_STUDIO_PROVIDER" in str(ei.value)


def test_direct_400_explains_and_never_echoes_the_key(monkeypatch):
    def refuse(rec):
        return 400, json.dumps({"error": {"message": "max_tokens too large for key test-not-a-real-key"}}).encode()
    seen = []
    srv = _serve(_handler(seen, refuse))
    try:
        _no_vault(monkeypatch)
        monkeypatch.setenv("DEEPSEEK_API_KEY", "test-not-a-real-key")
        monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}")
        with pytest.raises(model.ModelError) as ei:
            model.ask("sys", "hi")
    finally:
        srv.shutdown()
    msg = str(ei.value)
    assert "400" in msg and "DECK_STUDIO_LLM_MAX_TOKENS" in msg and "DeepSeek" in msg
    assert "test-not-a-real-key" not in msg


def test_direct_tool_turn_sends_reasoning_back(monkeypatch):
    turns = []

    def answer(rec):
        turns.append(rec)
        if len(turns) == 1:
            return 200, json.dumps({"choices": [{"message": {
                "role": "assistant", "content": "", "reasoning_content": "need the table",
                "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "rows", "arguments": "{}"}}]}}]}).encode()
        return _reply()
    srv = _serve(_handler([], answer))
    try:
        _no_vault(monkeypatch)
        monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
        monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}")
        text, usage = model.ask("sys", "hi", tools=[{"name": "rows", "input_schema": {"type": "object"}}],
                                run_tool=lambda n, i: ("1,2,3", False))
    finally:
        srv.shutdown()
    said = turns[1]["body"]["messages"][2]
    assert said["role"] == "assistant" and said["reasoning_content"] == "need the table"
    assert turns[1]["body"]["messages"][3]["role"] == "tool" and usage["tool_turns"] == 1


def test_ascend_key_picks_the_plaza_and_falls_back_visibly(monkeypatch):
    """deepseek-v4.1-flash fails twice with 'no available channel', qwen4-35b-a3b answers; usage says so."""
    def answer(rec):
        if rec["body"]["model"] == "deepseek-v4.1-flash":
            return 503, json.dumps({"error": {"message": "no available channel for this group"}}).encode()
        return _reply()
    seen = []
    srv = _serve(_handler(seen, answer))
    try:
        _no_vault(monkeypatch)
        monkeypatch.setenv("ASCEND_API_KEY", "test-not-a-real-key")
        monkeypatch.setenv("DEEPSEEK_API_KEY", "also-set")
        monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1")
        assert provider.which() == "ascend"                      # the intranet plaza wins over a public key
        cfg = provider.direct_config()
        assert cfg["chain"] == ["deepseek-v4.1-flash", "qwen4-35b-a3b", "qwen3.8-27b"] and cfg["proxy"] is False
        text, usage = model.ask("sys", "hi", max_tokens=64000)
    finally:
        srv.shutdown()
    assert [r["body"]["model"] for r in seen] == ["deepseek-v4.1-flash", "deepseek-v4.1-flash", "qwen4-35b-a3b"]
    assert seen[0]["body"]["max_tokens"] == 32768 and seen[0]["path"] == "/v1/chat/completions"
    assert usage["model"] == "qwen4-35b-a3b" and usage["provider"] == "ascend"
    assert usage["fallback_from"] and "deepseek-v4.1-flash" in usage["fallback_from"][0]
    assert "test-not-a-real-key" not in json.dumps(usage)


@pytest.mark.parametrize("status,msg", [(401, "invalid key"), (401, "no access to this channel"), (403, "server busy"),
                                        (402, "budget for this channel used up")])
def test_a_bad_key_does_not_walk_the_chain(monkeypatch, status, msg):
    seen = []          # a refusal is about the key or the caller: a retry word in its text must not resend the key
    srv = _serve(_handler(seen, lambda rec: (status, json.dumps({"error": {"message": msg}}).encode())))
    try:
        _no_vault(monkeypatch)
        monkeypatch.setenv("ASCEND_API_KEY", "k")
        monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1")
        with pytest.raises(model.ModelError) as ei:
            model.ask("sys", "hi")
    finally:
        srv.shutdown()
    assert len(seen) == 1 and str(status) in str(ei.value)


def test_every_model_failing_names_the_chain(monkeypatch):
    srv = _serve(_handler([], lambda rec: (502, b"{}")))
    try:
        _no_vault(monkeypatch)
        monkeypatch.setenv("ASCEND_API_KEY", "k")
        monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1")
        monkeypatch.setenv("DECK_STUDIO_LLM_FALLBACK", "qwen4-35b-a3b,qwen3.8-27b")
        with pytest.raises(model.ModelError) as ei:
            model.ask("sys", "hi")
    finally:
        srv.shutdown()
    msg = str(ei.value)
    assert "every model in the chain failed" in msg and "qwen3.8-27b" in msg


def test_chain_budget_stops_a_rate_limited_walk(monkeypatch):
    """First model 429 at once; fallbacks share the remaining budget and are not given the full timeout."""
    def answer(rec):
        if rec["body"]["model"] == "deepseek-v4.1-flash":
            return 429, json.dumps({"error": {"message": "rate"}}).encode()
        time.sleep(8)
        return 429, json.dumps({"error": {"message": "rate"}}).encode()

    srv = _serve(_handler([], answer))
    try:
        _no_vault(monkeypatch)
        monkeypatch.setenv("ASCEND_API_KEY", "k")
        monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1")
        monkeypatch.setenv("DECK_STUDIO_CHAIN_BUDGET", "0.5")
        monkeypatch.setenv("DECK_STUDIO_PROVIDER_TIMEOUT", "10")
        t0 = time.time()
        with pytest.raises(model.ModelError) as ei:
            model.ask("sys", "hi")
        assert time.time() - t0 < 2.0
        assert "budget" in str(ei.value).lower()
    finally:
        srv.shutdown()


def test_a_slow_healthy_call_is_not_cut_by_the_chain_budget(monkeypatch):
    def answer(rec):
        time.sleep(1.2)
        return _reply()

    srv = _serve(_handler([], answer))
    try:
        _no_vault(monkeypatch)
        monkeypatch.setenv("ASCEND_API_KEY", "k")
        monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1")
        monkeypatch.setenv("DECK_STUDIO_CHAIN_BUDGET", "0.4")
        monkeypatch.setenv("DECK_STUDIO_PROVIDER_TIMEOUT", "5")
        text, usage = model.ask("sys", "hi")
    finally:
        srv.shutdown()
    assert "ok" in text and usage.get("model")


def test_see_sends_pictures_to_the_vision_model(monkeypatch):
    seen = []
    srv = _serve(_handler(seen, lambda rec: _reply("Table: 3 rows")))
    try:
        _no_vault(monkeypatch)
        monkeypatch.setenv("ASCEND_API_KEY", "k")
        monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1")
        text, usage = model.see("read this page", ["data:image/png;base64,AAAA"])
    finally:
        srv.shutdown()
    body = seen[0]["body"]
    assert body["model"] == "qwen3.8-27b" and usage["model"] == "qwen3.8-27b"
    parts = body["messages"][-1]["content"]
    assert parts[0] == {"type": "text", "text": "read this page"}
    assert parts[1]["type"] == "image_url" and parts[1]["image_url"]["url"].startswith("data:image/png")
    assert text == "Table: 3 rows"


def test_plaza_tier_sends_only_the_named_key(monkeypatch):
    seen = []
    srv = _serve(_handler(seen))
    try:
        _no_vault(monkeypatch)
        monkeypatch.setenv("ASCEND_API_MAX", "max-key")
        monkeypatch.setenv("ASCEND_API_DEF", "def-key")
        monkeypatch.setenv("ASCEND_API_FREE", "free-key")
        monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1")
        assert provider.direct_config()["key_name"] == "ASCEND_API_MAX"
        monkeypatch.setenv("ASCEND_API_TIER", "FREE")
        assert provider.direct_config()["key_name"] == "ASCEND_API_FREE"
        model.ask("sys", "hi", max_tokens=40)
        monkeypatch.setenv("ASCEND_API_TIER", "DEF")
        model.ask("sys", "hi", max_tokens=40)
    finally:
        srv.shutdown()
    assert seen[0]["auth"] == "Bearer free-key"
    assert seen[1]["auth"] == "Bearer def-key"
    assert "max-key" not in json.dumps(seen)


def test_vision_target_keeps_ascend_off_gemini(monkeypatch):
    _no_vault(monkeypatch)
    monkeypatch.setenv("ASCEND_API_KEY", "k")
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    t = provider.vision_target()
    assert t and t["name"] == "ascend" and t["vision"] == "qwen3.8-27b"
    monkeypatch.delenv("ASCEND_API_KEY")
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "shim")
    monkeypatch.setenv("DECK_STUDIO_SHIM_KEY", "s")
    t = provider.vision_target()
    assert t and t["name"] == "gemini" and t["key_name"] == "GEMINI_API_KEY"
    monkeypatch.delenv("GEMINI_API_KEY")
    t = provider.vision_target()
    assert t is None or t["name"] == "shim"


def test_vision_target_keeps_providers_json_ascend_url_and_vision(monkeypatch):
    """connections/providers.json writes DECK_STUDIO_LLM_BASE_URL and _VISION_MODEL; pictures follow them."""
    _clear(monkeypatch)
    monkeypatch.setenv("ASCEND_API_KEY", "k")
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "ascend")
    monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", "http://plaza.intranet.example:8080/v1")
    monkeypatch.setenv("DECK_STUDIO_LLM_VISION_MODEL", "qwen3.8-27b")
    t = provider.vision_target()
    assert t and t["name"] == "ascend"
    assert t["base"] == "http://plaza.intranet.example:8080/v1"
    assert t["vision"] == "qwen3.8-27b"
    assert t["key_name"] in ("ASCEND_API_KEY", "ASCEND_API_MAX", "ASCEND_API_DEF", "ASCEND_API_FREE")


def test_see_without_a_vision_model_fails_loud(monkeypatch):
    _no_vault(monkeypatch)
    monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("DECK_STUDIO_LLM_MODEL", "local")
    with pytest.raises(model.ModelError) as ei:
        model.see("x", ["data:image/png;base64,AAAA"])
    assert "vision" in str(ei.value)


# ---------------------------------------------------------------- none and mock: named, never picked

def _clear(monkeypatch):
    for k in ("DECK_STUDIO_PROVIDER", "DECK_STUDIO_CURSOR", "OPENVAULT_KEY", "OPENVAULT_URL", "OPENVAULT_BASE_URL",
              "CURSOR_API_KEY", "DECK_STUDIO_MOCK_DIR", "DECK_STUDIO_MOCK_RECORD", "DECK_STUDIO_PROVIDER_TIMEOUT",
              "ASCEND_API_KEY", "ASCEND_API_MAX", "ASCEND_API_DEF", "ASCEND_API_FREE", "DEEPSEEK_API_KEY",
              "DASHSCOPE_API_KEY", "QWEN_API_KEY", "DECK_STUDIO_LLM_BASE_URL"):
        monkeypatch.delenv(k, raising=False)


def _fixture(d, name, content=None, label="SIMULATED", **kw):
    resp = {"id": "chatcmpl-fixture", "object": "chat.completion",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 7}}
    fx = {"label": label, "match": kw.pop("match", {}), "response": kw.pop("response", resp), **kw}
    if label is None:
        fx.pop("label")
    (d / name).write_text(json.dumps(fx), encoding="utf-8")


def test_none_is_rules_only_even_with_a_key(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-not-a-real-key")
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "none")
    info = model.info()
    assert info["provider"] == "none" and info["available"] is False and info["provider_label"] == "Rules only"
    with pytest.raises(model.ModelError, match="makes no model call"):
        model.ask("sys", "hello")


def test_mock_is_never_picked_silently(monkeypatch, tmp_path):
    """Fixtures on disk pick nothing: only the exact name in DECK_STUDIO_PROVIDER does, and never in the desktop exe."""
    _clear(monkeypatch)
    _fixture(tmp_path, "10-any.json", "{}")
    monkeypatch.setenv("DECK_STUDIO_MOCK_DIR", str(tmp_path))
    assert provider.which() == "openvault" and not provider.available()
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-not-a-real-key")
    assert provider.which() == "deepseek"
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "mock")
    assert provider.available() and "not a model" in model.info()["provider_label"]
    monkeypatch.setenv("DECK_STUDIO_MOCK_DIR", str(tmp_path / "gone"))
    with pytest.raises(model.ModelError, match="no fixture folder"):
        model.ask("sys", "hello")
    monkeypatch.setenv("DECK_STUDIO_MOCK_DIR", str(tmp_path))
    monkeypatch.setattr(provider.sys, "frozen", True, raising=False)
    with pytest.raises(model.ModelError, match="never runs in the desktop app"):
        model.ask("sys", "hello")


def test_a_saved_setup_does_not_replace_a_named_none(monkeypatch, tmp_path, policy):
    from deck_engine.studio import app as studio, connections
    _clear(monkeypatch)
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    applied = []
    monkeypatch.setattr(connections, "apply", lambda cfg: applied.append(1))
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "none")
    studio.create_app()
    assert applied == [] and provider.which() == "none"
    monkeypatch.delenv("DECK_STUDIO_PROVIDER")
    studio.create_app()
    assert applied == [1]


def test_mock_replays_the_wire_format_and_labels_it(monkeypatch, tmp_path):
    _clear(monkeypatch)
    _fixture(tmp_path, "10-outline.json", '{"title": "Warehouse load"}', match={"role": "reason", "contains": ["Plan the storyline"]})
    _fixture(tmp_path, "20-panel.json", '{"score": 70}', label="VERIFIED-claude-cli", match={"role": "summarize"})
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "mock")
    monkeypatch.setenv("DECK_STUDIO_MOCK_DIR", str(tmp_path))
    assert provider.which() == "mock" and provider.available()
    text, usage = model.ask("SYS", "Plan the storyline only", model="reason")
    assert model.json_from(text) == {"title": "Warehouse load"}
    assert usage["provider"] == "mock" and usage["label"] == "SIMULATED"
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
