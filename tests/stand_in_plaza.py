"""A plaza on this computer that behaves like the Ascend one, so the whole app can be tried without a key and without the intranet.

    python tests/stand_in_plaza.py --port 4390 [--mail DIR] [--canned tests/fixtures/plaza/f-minutes.json]

Keys: sk-free, sk-default and sk-max each see their own model list; any other key gets 401. GET /v1/models, GET /api/pricing (the ratios
are invented), POST /v1/chat/completions with a real usage block. The two questions of a connection test ("ok", the number on a picture)
are answered here, and with --canned FILE every question that holds the words of one of its lines ([{"has", "say"}]).
Everything else: --mail DIR writes DIR/q0001.txt and waits for DIR/a0001.txt, so a person or an agent can be the model;
without it the answer is 503, never invented text. Invented names and numbers only.

The studio against it, on a clean profile: DECK_STUDIO_PROVIDER=ascend DECK_STUDIO_LLM_BASE_URL=http://127.0.0.1:4390/v1 and
INTAKE_PROVIDERS=ascend,custom (another address than the plaza's counts as custom). start(trouble="login") sends a sign-in page
instead of the list; `spent` holds the keys at their limit (429)."""
from __future__ import annotations

import argparse
import base64
import io
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

GROUPS = {"sk-free": ("free", 0, ["deepseek-v4.1-flash", "qwen4-35b-a3b"]),
          "sk-default": ("default", 1, ["deepseek-v4.1-flash", "qwen4-35b-a3b", "qwen3.8-27b", "glm-5.2", "z-picture-turbo"]),
          "sk-max": ("max", 10, ["deepseek-v4.1-flash", "deepseek-v4.1-pro", "qwen3.8-27b", "glm-5.2", "platform-tts"])}
RATIO = {"deepseek-v4.1-flash": (0.5, 2), "qwen4-35b-a3b": (0.3, 2), "qwen3.8-27b": (0.4, 3), "glm-5.2": (1.5, 3), "deepseek-v4.1-pro": (2, 4)}


class Plaza(BaseHTTPRequestHandler):
    mail: Path | None = None
    wait = 1500
    lock = threading.Lock()
    count = 0
    calls: list[dict] = []
    trouble = ""
    spent: set = set()
    canned: list[dict] = []
    odd: dict[str, object] = {}         # for tests, by group: a status (429) it always answers with, "silent": no usage block

    def log_message(self, *a):
        pass

    def _send(self, code: int, body: dict) -> None:
        b = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _who(self):
        return GROUPS.get((self.headers.get("Authorization") or "").removeprefix("Bearer ").strip())

    def do_GET(self):
        if self.trouble == "login":
            self.send_response(200)
            self.end_headers()
            return self.wfile.write(b"<html>please sign in</html>")
        if self.path == "/api/pricing":
            return self._send(200, {"success": True, "group_ratio": {g[0]: g[1] for g in GROUPS.values()}, "data": [
                *({"model_name": m, "quota_type": 0, "model_ratio": a, "completion_ratio": b, "enable_groups": [g[0] for g in GROUPS.values() if m in g[2]]} for m, (a, b) in RATIO.items()),
                {"model_name": "z-picture-turbo", "quota_type": 1, "model_price": 0.02, "enable_groups": ["default"]}]})
        who = self._who()
        if self.path != "/v1/models":
            return self._send(404, {"error": {"message": "no such path"}})
        if not who:
            return self._send(401, {"error": {"message": "invalid token"}})
        self._send(200, {"object": "list", "data": [{"id": m, "object": "model", "supported_endpoint_types": ["image-generation"] if "picture" in m else ["openai"]} for m in who[2]]})

    def do_POST(self):
        body, who = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}"), self._who()
        if not who:
            return self._send(401, {"error": {"message": "invalid token"}})
        if self.path != "/v1/chat/completions" or body.get("model") not in who[2]:
            return self._send(404, {"error": {"message": "this key has no such model"}})
        if self.headers["Authorization"].removeprefix("Bearer ") in self.spent:
            return self._send(429, {"error": {"message": "limit"}})
        odd = self.odd.get(who[0])
        if isinstance(odd, int):
            self.calls.append({"group": who[0], "model": body["model"], "status": odd})
            return self._send(odd, {"error": {"message": "this key is at its limit"}})
        said = "\n\n".join(f"[{m.get('role')}]\n" + (m["content"] if isinstance(m.get("content"), str) else "\n".join(p.get("text") or "(picture)" for p in m.get("content") or [])) for m in body.get("messages") or [])
        out = self._probe(body, said) or next((json.dumps(c["say"], ensure_ascii=False) for c in self.canned if c["has"] in said), None) or self._mail(said)
        if out is None:
            return self._send(503, {"error": {"message": "the stand-in plaza has nobody to answer (start it with --mail)"}})
        use = {"prompt_tokens": max(1, len(said.encode()) // 3), "completion_tokens": max(1, len(out.encode()) // 3)}
        use["total_tokens"] = sum(use.values())
        self.calls.append({"group": who[0], "model": body["model"], **use})
        self._send(200, {"id": "x", "object": "chat.completion", "model": body["model"], **({} if odd == "silent" else {"usage": use}),
                         "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": out}}]})

    def _probe(self, body: dict, said: str) -> str | None:
        if "Reply with the word ok" in said:
            return "ok"
        if "Which number is written in this picture" not in said:
            return None
        if body["model"] != "qwen3.8-27b":
            return "I cannot see pictures"
        return self._read(next(p["image_url"]["url"] for m in body["messages"] if isinstance(m["content"], list) for p in m["content"] if p.get("image_url")))

    @staticmethod
    def _read(uri: str) -> str:
        """The number of autoconnect's test picture, found by drawing every number once more."""
        from PIL import Image, ImageChops, ImageDraw, ImageFont
        im, font = Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1]))).convert("L"), ImageFont.load_default(100)
        for n in range(200, 1000):
            t = Image.new("L", im.size, 255)
            ImageDraw.Draw(t).text((70, 25), str(n), fill=0, font=font)
            if not ImageChops.difference(im, t).point(lambda v: 255 * (v > 60)).getbbox():
                return str(n)
        return "I cannot read it"

    def _mail(self, said: str) -> str | None:
        if not self.mail:
            return None
        with self.lock:
            type(self).count += 1
            n = self.count
        q, a = self.mail / f"q{n:04d}.txt", self.mail / f"a{n:04d}.txt"
        (tmp := q.with_suffix(".tmp")).write_text(said, "utf-8")
        tmp.rename(q)
        end = time.time() + self.wait
        while time.time() < end:
            if a.exists():
                time.sleep(.3)                      # the writer may still be writing
                return re.sub(r"\A```\w*\n|\n```\s*\Z", "", a.read_text("utf-8").strip())
            time.sleep(.5)
        return None


def start(port: int = 0, mail: Path | None = None, trouble: str = "", canned: Path | None = None) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", port), type("P", (Plaza,), {"mail": mail, "count": 0, "calls": [], "trouble": trouble, "spent": set(), "odd": {},
                                                                         "canned": json.loads(canned.read_text("utf-8")) if canned else []}))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=4390)
    ap.add_argument("--mail", type=Path)
    ap.add_argument("--canned", type=Path)
    x = ap.parse_args()
    if x.mail:
        x.mail.mkdir(parents=True, exist_ok=True)
    s = start(x.port, x.mail, canned=x.canned)
    print(f"stand-in plaza on http://127.0.0.1:{s.server_port}/v1  keys: {', '.join(GROUPS)}", flush=True)
    threading.Event().wait()
