"""OpenAI-compatible vision POST. No key -> skip. Never log the key."""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request

from . import rubric as R

DEFAULT_URL = "https://api.openai.com/v1"


def configured() -> bool:
    return bool(os.environ.get("REVIEW_API_KEY"))


def _endpoint() -> tuple[str, str, str]:
    base = (os.environ.get("REVIEW_BASE_URL") or DEFAULT_URL).rstrip("/")
    model = os.environ.get("REVIEW_MODEL") or "gpt-4.1-mini"
    key = os.environ.get("REVIEW_API_KEY") or ""
    return base, model, key


def review_png(png_bytes: bytes, slide_i: int, layout: str, opener=None) -> dict:
    """Send one slide PNG. opener is urllib.request.urlopen or a test mock."""
    if not configured():
        return {"skipped": True, "mean": None, "issues": []}
    base, model, key = _endpoint()
    b64 = base64.b64encode(png_bytes).decode("ascii")
    body = {
        "model": model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": R.SYSTEM},
            {"role": "user", "content": [
                {"type": "text", "text": R.user_prompt(slide_i, layout)},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
            ]},
        ],
    }
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        },
        method="POST",
    )
    call = opener or urllib.request.urlopen
    try:
        with call(req, timeout=60) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as e:
        return {"skipped": True, "error": str(e)[:160], "mean": None, "issues": []}
    txt = ""
    try:
        txt = raw["choices"][0]["message"]["content"]
        parsed = json.loads(txt)
    except (KeyError, IndexError, TypeError, json.JSONDecodeError):
        return {"skipped": True, "error": "bad reviewer payload", "mean": None, "issues": []}
    return R.normalize(parsed)
