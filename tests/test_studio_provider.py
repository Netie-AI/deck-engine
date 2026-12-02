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
