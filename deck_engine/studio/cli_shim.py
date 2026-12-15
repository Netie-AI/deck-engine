"""An OpenAI-compatible endpoint backed by the Claude Code CLI: the test stand-in for the Ascend plaza.

The studio talks to every provider the same way (POST /v1/chat/completions, a bearer key, a model id). This
server answers that call by running `claude -p` with the owner's own Claude login (CLAUDE_CODE_OAUTH_TOKEN in
the environment), so battle tests run the whole app exactly as a colleague's plaza key would, with no API key.
Only fictional or owner-approved content goes through it; company content stays on ascend (law 3).

    python -m deck_engine.studio.cli_shim --port 4310 [--workers 3] [--tools Read,WebSearch,WebFetch]

- Model ids: any id with "haiku" runs Haiku, "opus" runs Opus, everything else Sonnet. `GET /v1/models` lists
  the three. The reply's `model` echoes the id asked for, so the studio's fallback chain reads as usual.
- Web: WebSearch and WebFetch are allowed by default, so a model asked for current facts can look them up.
  `--tools Read` turns web off. Each answer carries `web_searches` in its usage.
- Pictures: image_url parts (data: URIs) are written to a private temp folder and named in the prompt; the
  CLI reads them with its Read tool, which is how kb_cards reads pages.
- Security: binds 127.0.0.1 only (law 3) and requires `Authorization: Bearer <key>` when SHIM_KEY or --key is
  set. It never logs prompts, answers or keys; the log line is model, seconds, tokens and status.
"""
from __future__ import annotations

import argparse
import base64
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

log = logging.getLogger("cli_shim")
MODELS = {"haiku": "haiku", "opus": "opus", "sonnet": "sonnet"}
IDS = ("claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5")
MAX_BODY = 40 * 1024 * 1024
EXT = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}


def cli_model(model_id: str) -> str:
    m = (model_id or "").lower()
    return next((v for k, v in MODELS.items() if k in m), "sonnet")


def _text(content) -> tuple[str, list[tuple[str, bytes]]]:
    """Text of one message and the pictures in it (mime, bytes)."""
    if isinstance(content, str):
        return content, []
    parts, pics = [], []
    for p in content or []:
        if not isinstance(p, dict):
            continue
        if p.get("type") == "text":
            parts.append(str(p.get("text", "")))
        elif p.get("type") == "image_url":
            url = (p.get("image_url") or {}).get("url", "") if isinstance(p.get("image_url"), dict) else str(p.get("image_url"))
            m = re.match(r"data:(image/[a-z]+);base64,(.+)", url or "", re.S)
            if m and m.group(1) in EXT:
                try:
                    pics.append((m.group(1), base64.b64decode(m.group(2), validate=False)))
                except ValueError:
                    continue
    return "\n".join(parts), pics


def build_prompt(messages: list, folder: Path, json_mode: bool) -> tuple[str, str]:
    """(system prompt, user prompt). Earlier turns become a short transcript; pictures become files."""
    system, turns, n = [], [], 0
    for msg in messages or []:
        role = msg.get("role")
        text, pics = _text(msg.get("content"))
        for mime, data in pics:
            n += 1
            f = folder / f"picture-{n}{EXT[mime]}"
            f.write_bytes(data)
            text += f"\n[Picture {n}: {f} - open it with the Read tool and look at it]"
        if role == "system":
            system.append(text)
        else:
            turns.append((role, text))
    if len(turns) == 1:
        prompt = turns[0][1]
    else:
        prompt = "\n\n".join(f"{'USER' if r == 'user' else 'ASSISTANT'}: {t}" for r, t in turns[:-1])
        prompt += f"\n\nUSER (answer this one): {turns[-1][1] if turns else ''}"
    if json_mode:
        prompt += "\n\nReply with the JSON only: no prose before or after, no code fence."
    return "\n\n".join(system), prompt


WEB_TOOLS = ("WebSearch", "WebFetch")


def run_cli(system: str, prompt: str, model: str, tools: str, timeout: int, cwd: Path) -> dict:
    """Run the CLI with a JSON event stream. The final `result` event holds the answer and usage; web searches are
    counted from the WebSearch/WebFetch tool calls in the stream, because the CLI runs them as its own tools and
    its usage counter (server_tool_use.web_search_requests) stays 0."""
    cmd = ["claude", "-p", "--model", model, "--output-format", "stream-json", "--verbose", "--allowedTools", tools]
    if system:
        cmd += ["--system-prompt", system]
    r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=str(cwd))
    out, web = {}, {"searches": 0, "fetches": 0}
    for line in (r.stdout or "").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "assistant":
            for c in (ev.get("message") or {}).get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") in WEB_TOOLS:
                    web["searches" if c["name"] == "WebSearch" else "fetches"] += 1
        elif ev.get("type") == "result":
            out = ev
    if out.get("is_error") or "result" not in out:
        raise RuntimeError((out.get("result") or r.stderr or "no result")[:300])
    out["web"] = web
    return out


class Shim:
    def __init__(self, key: str | None, workers: int, tools: str, timeout: int):
        self.key, self.tools, self.timeout = key, tools, timeout
        self.gate = threading.Semaphore(max(1, workers))

    def complete(self, body: dict) -> dict:
        model_id = str(body.get("model") or IDS[0])
        json_mode = (body.get("response_format") or {}).get("type") in ("json_object", "json_schema")
        t0 = time.time()
        folder = Path(tempfile.mkdtemp(prefix="shim-"))
        try:
            system, prompt = build_prompt(body.get("messages") or [], folder, json_mode)
            with self.gate:
                out = run_cli(system, prompt, cli_model(model_id), self.tools, self.timeout, folder)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        u = out.get("usage") or {}
        tin = int(u.get("input_tokens") or 0) + int(u.get("cache_read_input_tokens") or 0) + int(u.get("cache_creation_input_tokens") or 0)
        tout = int(u.get("output_tokens") or 0)
        web = int(out["web"]["searches"]) + int(out["web"]["fetches"])
        log.info("model=%s seconds=%.1f in=%d out=%d web=%d", model_id, time.time() - t0, tin, tout, web)
        return {"id": f"chatcmpl-{uuid.uuid4().hex[:24]}", "object": "chat.completion", "created": int(time.time()),
                "model": model_id,
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": out.get("result", "")}}],
                "usage": {"prompt_tokens": tin, "completion_tokens": tout, "total_tokens": tin + tout,
                          "web_searches": web}}


def handler(shim: Shim):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):   # no request lines: paths and queries stay out of logs
            pass

        def _send(self, code: int, obj: dict):
            b = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def _ok(self) -> bool:
            if not shim.key:
                return True
            return self.headers.get("Authorization", "") == f"Bearer {shim.key}"

        def do_GET(self):
            if not self._ok():
                return self._send(401, {"error": {"message": "bad key"}})
            if self.path.rstrip("/").endswith("/models"):
                return self._send(200, {"object": "list", "data": [{"id": i, "object": "model"} for i in IDS]})
            if self.path == "/healthz":
                return self._send(200, {"ok": True})
            self._send(404, {"error": {"message": "not found"}})

        def do_POST(self):
            if not self._ok():
                return self._send(401, {"error": {"message": "bad key"}})
            if not self.path.rstrip("/").endswith("/chat/completions"):
                return self._send(404, {"error": {"message": "not found"}})
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > MAX_BODY:
                return self._send(413, {"error": {"message": "body size"}})
            try:
                body = json.loads(self.rfile.read(n))
            except json.JSONDecodeError:
                return self._send(400, {"error": {"message": "not JSON"}})
            try:
                return self._send(200, shim.complete(body))
            except subprocess.TimeoutExpired:
                log.warning("timeout")
                return self._send(504, {"error": {"message": "the model took too long"}})
            except Exception as e:   # a CLI failure is a 502 the studio may retry or fall back on
                log.warning("cli error: %s", str(e)[:120])
                return self._send(502, {"error": {"message": f"claude cli: {str(e)[:200]}"}})
    return H


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=4310)
    ap.add_argument("--workers", type=int, default=int(os.environ.get("SHIM_WORKERS", "3")))
    ap.add_argument("--tools", default=os.environ.get("SHIM_TOOLS", "Read,WebSearch,WebFetch"))
    ap.add_argument("--timeout", type=int, default=int(os.environ.get("SHIM_TIMEOUT", "900")))
    ap.add_argument("--key", default=os.environ.get("SHIM_KEY"))
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), handler(Shim(a.key, a.workers, a.tools, a.timeout)))
    log.info("cli shim on http://127.0.0.1:%d/v1 workers=%d tools=%s key=%s", a.port, a.workers, a.tools,
             "on" if a.key else "off")
    srv.serve_forever()


if __name__ == "__main__":
    main()
