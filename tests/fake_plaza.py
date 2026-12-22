"""A stand-in for the model plaza: the task API over real HTTP, real picture and video files, a price list, keys with
groups. No model and no network. Everything it draws is made here."""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def scene(w=1248, h=832, letters="", tone="dark", seed=1) -> bytes:
    """A drawn landscape: sky, sun, ridges, a little grain. With `letters` it carries writing, as a diffusion model's picture may."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    rng = np.random.default_rng(seed)
    top, low = ((24, 34, 58), (196, 120, 84)) if tone == "dark" else ((226, 236, 246), (250, 244, 232))
    y = np.linspace(0, 1, h)[:, None, None]
    im = Image.fromarray((np.array(top) * (1 - y) + np.array(low) * y).repeat(w, 1).astype("uint8"))
    d = ImageDraw.Draw(im)
    d.ellipse((w * .62, h * .3, w * .62 + h * .16, h * .46), fill=(255, 214, 150))
    for i in range(4):
        base = h * (.56 + i * .11)
        pts = [(x, base - abs(((x / w * (3 + i) + rng.random() * .02 + i * .3) % 1) - .5) * h * .2) for x in range(0, w + 40, 40)]
        c = (60 - i * 12, 66 - i * 12, 92 - i * 16) if tone == "dark" else (190 - i * 26, 200 - i * 26, 214 - i * 24)
        d.polygon([(0, h), *pts, (w, h)], fill=c)
    if letters:
        d.rectangle((w * .1, h * .08, w * .7, h * .3), fill="white")
        d.text((w * .12, h * .1), letters, fill="black", font=ImageFont.load_default(h * .14))
    a = np.asarray(im).astype("int16") + rng.integers(-5, 6, (h, w, 1))
    b = io.BytesIO()
    Image.fromarray(a.clip(0, 255).astype("uint8")).save(b, "PNG")
    return b.getvalue()


def clip(seconds=3, size="640x360") -> bytes:
    """A real mp4 with a tone on it, when ffmpeg is here; b'' when it is not."""
    exe = shutil.which("ffmpeg")
    if not exe:
        return b""
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "c.mp4"
        subprocess.run([exe, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"gradients=size={size}:rate=12:speed=0.05:seed=7", "-f", "lavfi", "-i", "sine=330", "-t", str(seconds), "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", str(f)], check=True)
        return f.read_bytes()


def sound(seconds=1.0) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(8000)
        w.writeframes(b"\0\0" * int(8000 * seconds))
    return b.getvalue()


class Plaza:
    """keys: {key value: set of models it may use}. behave: list of status codes to answer the next orders with (200 = take it)."""

    def __init__(self, keys: dict[str, set[str]], prices: dict[str, float] | None = None):
        self.keys, self.prices = keys, prices or {}
        self.behave: list = []
        self.letters: list[str] = []            # one per order: what the drawn picture carries
        self.fail: list[str] = []               # one per order: a reason the task fails with
        self.polls = 1                          # answers "in_progress" this many times
        self.orders: list[dict] = []
        self.seen: list[tuple[str, str]] = []
        self.tasks: dict[str, dict] = {}
        me = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def out(self, code, body, kind="application/json"):
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code)
                self.send_header("content-type", kind)
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def key(self):
                return (self.headers.get("authorization") or "").removeprefix("Bearer ")

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
                k = self.key()
                me.seen.append(("POST", self.path))
                if k not in me.keys:
                    return self.out(401, {"error": {"message": f"invalid key {k}"}})
                if body.get("model") not in me.keys[k]:
                    return self.out(503, {"error": {"code": "model_not_found", "message": "no available channel for this group"}})
                if me.behave:
                    code = me.behave.pop(0)
                    if code == "drop":
                        self.close_connection = True
                        return self.connection.close()
                    if code != 200:
                        return self.out(code, {"error": {"message": f"status {code} for {k}"}})
                if self.path == "/v1/audio/speech":
                    me.orders.append({**body, "_key": k})
                    return self.out(200, sound(.2 * len(body["input"])), "audio/wav")
                tid = f"task_{len(me.tasks) + 1:04d}"
                n = len(me.orders)
                me.orders.append({**body, "_key": k})
                me.tasks[tid] = {"body": body, "left": me.polls, "letters": me.letters[n] if n < len(me.letters) else "", "fail": me.fail[n] if n < len(me.fail) else "", "n": n}
                self.out(200, {"id": tid, "object": "video", "status": "queued", "progress": 0})

            def do_GET(self):
                me.seen.append(("GET", self.path))
                if self.path == "/api/pricing":
                    return self.out(200, {"data": [{"model_name": m, "quota_type": 1, "model_price": p} for m, p in me.prices.items()]})
                parts = self.path.strip("/").split("/")
                t = me.tasks.get(parts[2]) if len(parts) > 2 else None
                if not t or self.key() not in me.keys:
                    return self.out(404, {"error": {"message": "task_not_exist"}})
                b = t["body"]
                video = "seconds" in b
                if parts[1] == "videos" and len(parts) == 3:
                    if t["left"] > 0:
                        t["left"] -= 1
                        return self.out(200, {"id": parts[2], "status": "in_progress", "progress": 30})
                    if t["fail"]:
                        return self.out(200, {"id": parts[2], "status": "failed", "error": {"message": t["fail"]}})
                    return self.out(200, {"id": parts[2], "status": "completed", "progress": 100})
                if parts[-1] == "artifacts":
                    n = b.get("n") or 1
                    return self.out(200, {"artifacts": [{"key": "video" if video else "image" if n == 1 else f"image_{i}"} for i in range(n)]})
                if video:
                    res, shape = b["size"].split("-")
                    a = int(res[:-1])
                    long = round(a * 16 / 9 / 2) * 2
                    return self.out(200, clip(b["seconds"], f"{long}x{a}" if shape == "16:9" else f"{a}x{long}"), "video/mp4")
                i = int(parts[-2].split("_")[1]) if parts[-2].startswith("image_") else 0
                w, h = (int(x) for x in b["size"].split("x"))
                self.out(200, scene(w, h, t["letters"], seed=t["n"] * 10 + i), "image/png")
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
