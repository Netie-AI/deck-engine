"""Small local caption server for the NAS: Florence-2 behind an OpenAI-style /v1/chat/completions.

kb_caption sends one picture as a data: URI; the reply's content is one plain English caption
(kb_caption turns plain text into a label). CPU only, a few seconds a picture on the NAS.
Model weights are fetched once into /models (HF_HOME) and the commit is printed at start, then
the server can run with no internet. Binds 0.0.0.0 inside its container; the deploy script puts
it only on the internal kb-ai network. MIT model (microsoft/Florence-2-base).

    python florence_server.py --port 8000 [--model microsoft/Florence-2-base] [--threads 4]
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

TASK = "<DETAILED_CAPTION>"
_lock = threading.Lock()
_model = _proc = None


def _no_flash_attn(imports_fn):
    """Florence-2's remote code lists flash_attn as an import it never needs on CPU."""
    def wrapped(filename):
        return [i for i in imports_fn(filename) if i != "flash_attn"]
    return wrapped


def load(name: str, threads: int):
    global _model, _proc
    import torch
    from transformers import AutoModelForCausalLM, AutoProcessor
    from transformers.dynamic_module_utils import get_imports
    torch.set_num_threads(threads)
    with patch("transformers.dynamic_module_utils.get_imports", _no_flash_attn(get_imports)):
        _model = AutoModelForCausalLM.from_pretrained(name, trust_remote_code=True, torch_dtype=torch.float32).eval()
        _proc = AutoProcessor.from_pretrained(name, trust_remote_code=True)
    print(json.dumps({"model": name, "commit": getattr(_model.config, "_commit_hash", None), "threads": threads}), flush=True)


def caption(png: bytes) -> str:
    import torch
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGB")
    with _lock, torch.inference_mode():
        inputs = _proc(text=TASK, images=im, return_tensors="pt")
        ids = _model.generate(input_ids=inputs["input_ids"], pixel_values=inputs["pixel_values"],
                              max_new_tokens=80, num_beams=1, do_sample=False)
        text = _proc.batch_decode(ids, skip_special_tokens=False)[0]
        out = _proc.post_process_generation(text, task=TASK, image_size=im.size)
    return str(out.get(TASK, "")).strip()


def _image_of(body: dict) -> bytes:
    for m in body.get("messages", []):
        content = m.get("content")
        for part in content if isinstance(content, list) else []:
            url = (part.get("image_url") or {}).get("url", "") if isinstance(part, dict) else ""
            if url.startswith("data:"):
                return base64.b64decode(url.split(",", 1)[1])
    raise ValueError("no data: image in the request")


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, obj: dict):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self._send(200 if _model else 503, {"ok": bool(_model)})

    def do_POST(self):
        if not self.path.rstrip("/").endswith("/chat/completions"):
            return self._send(404, {"error": "not found"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0") or 0)))
            t0 = time.time()
            text = caption(_image_of(body))
            self._send(200, {"choices": [{"message": {"role": "assistant", "content": text}}],
                             "model": body.get("model", "florence-2"), "seconds": round(time.time() - t0, 2)})
        except Exception as e:  # noqa: BLE001 one bad picture answers 400, the server stays up
            self._send(400, {"error": f"{type(e).__name__}: {str(e)[:200]}"})

    def log_message(self, *a):
        pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--model", default=os.environ.get("FLORENCE_MODEL", "microsoft/Florence-2-base"))
    ap.add_argument("--threads", type=int, default=int(os.environ.get("FLORENCE_THREADS", "4")))
    a = ap.parse_args(argv)
    load(a.model, a.threads)
    ThreadingHTTPServer(("0.0.0.0", a.port), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
