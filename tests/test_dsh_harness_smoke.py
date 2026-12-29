"""Real DeepSeek Harness smoke in an isolated home. Never the live ~/.dsh.

Skipped when dsh.cmd is not on this computer. Uses a dummy key and a local
fake Anthropic-compatible endpoint (what DEEPSEEK_BASE_URL expects). Never
copies a real key into the test home.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from deck_engine.studio.dsh_plugin.install import PLUGIN_ID, install, status

DSH_CMD = Path(r"D:\Program Files\DeepSeek Harness\resources\runtime\cli\bin\dsh.cmd")
DUMMY_KEY = "sk-dummy-not-a-real-key"
SEEN: list[str] = []


def _dsh() -> Path:
    raw = (os.environ.get("DSH_BIN") or "").strip()
    if raw:
        p = Path(raw)
        if p.is_file():
            return p
    if DSH_CMD.is_file():
        return DSH_CMD
    pytest.skip("DeepSeek Harness CLI is not installed on this computer")


class _FakeAnthropic(BaseHTTPRequestHandler):
    def do_GET(self):
        self._json(200, {"object": "list", "data": [{"id": "deepseek-flash", "type": "model"}]})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        SEEN.append(raw.decode("utf-8", errors="replace"))
        body = {
            "id": "msg_dummy", "type": "message", "role": "assistant",
            "content": [{"type": "text", "text": "pong"}],
            "model": "deepseek-flash", "stop_reason": "end_turn",
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
        want_stream = False
        try:
            want_stream = bool(json.loads(raw or b"{}").get("stream"))
        except ValueError:
            want_stream = b'"stream":true' in raw.replace(b" ", b"")
        if want_stream:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            chunks = [
                {"type": "message_start", "message": {**body, "content": []}},
                {"type": "content_block_start", "index": 0,
                 "content_block": {"type": "text", "text": ""}},
                {"type": "content_block_delta", "index": 0,
                 "delta": {"type": "text_delta", "text": "pong"}},
                {"type": "content_block_stop", "index": 0},
                {"type": "message_delta", "delta": {"stop_reason": "end_turn"},
                 "usage": {"output_tokens": 1}},
                {"type": "message_stop"},
            ]
            for c in chunks:
                self.wfile.write(f"event: {c['type']}\ndata: {json.dumps(c)}\n\n".encode("utf-8"))
            return
        self._json(200, body)

    def _json(self, status, body):
        raw = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_fake() -> tuple[ThreadingHTTPServer, str]:
    port = _free_port()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), _FakeAnthropic)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{port}"


def _env(home: Path) -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in ("DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "ASCEND_API_KEY",
                        "OPENVAULT_KEY", "DECK_STUDIO_LLM_KEY", "DEEPSEEK_BASE_URL")}
    env["DSH_HOME"] = str(home)
    env["DEEPSEEK_API_KEY"] = DUMMY_KEY
    env["DECK_STUDIO_ENV"] = "off"
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    return env


def _run_dsh(dsh: Path, home: Path, extra: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(dsh), "--profile", "headless", *extra],
        env=_env(home), cwd=str(home), capture_output=True, text=True, timeout=timeout,
    )


def test_isolated_harness_loads_deck_engine_tools(tmp_path):
    dsh = _dsh()
    home = tmp_path / "dsh-home"
    home.mkdir()
    SEEN.clear()
    fake, base = _start_fake()
    try:
        dumped = _run_dsh(dsh, home, ["--dump-config"], timeout=30)
        assert dumped.returncode == 0, dumped.stderr[-800:]
        rec = install(home, profile="headless")
        overlay = Path(rec["overlay"]).read_text(encoding="utf-8")
        assert PLUGIN_ID in overlay and "serverName: deck-engine" in overlay
        assert status(home, profile="headless")["installed"] is True
        listed = subprocess.run(
            [rec["python"], "-m", "deck_engine.studio.dsh_plugin.mcp"],
            input=(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                               "params": {"protocolVersion": "2025-11-25"}}) + "\n"
                   + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}) + "\n"),
            env=_env(home), cwd=rec["root"], capture_output=True, text=True, timeout=45,
        )
        assert listed.returncode == 0, listed.stderr[-400:]
        assert "deck_build" in listed.stdout and "deck_edit" in listed.stdout
        (home / ".env").write_text(
            f"DEEPSEEK_BASE_URL={base}\nDEEPSEEK_API_KEY={DUMMY_KEY}\n",
            encoding="utf-8", newline="\n",
        )
        shown = _run_dsh(dsh, home, ["--dump-config"], timeout=30)
        text = (shown.stdout or "") + (shown.stderr or "")
        assert shown.returncode == 0, text[-800:]
        assert PLUGIN_ID in text and "serverName: deck-engine" in text
        assert DUMMY_KEY not in overlay
        boot = _run_dsh(
            dsh, home,
            ["--json", "--approval-policy", "never",
             "Reply with the single word pong. Do not call tools."],
            timeout=90,
        )
        out = (boot.stdout or "") + (boot.stderr or "")
        posted = "\n".join(SEEN)
        combined = out + "\n" + posted
        tools = ("mcp__deck-engine__deck_build", "mcp__deck-engine__deck_edit",
                 "mcp__deck-engine__deck_catalog", "mcp__deck-engine__deck_check",
                 "mcp__deck-engine__deck_compose", "mcp__deck-engine__studio_status",
                 "mcp__deck-engine__dropconvert_status")
        missing = [n for n in tools if n not in combined]
        assert not missing, (
            missing,
            "stderr=" + (boot.stderr or "")[-2000:],
            "posted_n=" + str(len(SEEN)),
            "posted_has_deck=" + str("deck-engine" in posted),
        )
        assert DUMMY_KEY not in out
    finally:
        fake.shutdown()
