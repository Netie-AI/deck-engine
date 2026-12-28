"""Optional DropConvert adapter. DropConvert itself is not changed.

When the local app is up on 127.0.0.1:8765, a spec may bind:

    {"from": "dropconvert", "query": "fictional topic"}
    {"from": "dropconvert", "doc": "folder-name"}

Token from DROPCONVERT_TOKEN, then the local app's api-token.txt (never logged).
Down or missing token is a data error for that dataset, not a crash.
"""
from __future__ import annotations

import os
from typing import Any
from urllib.parse import quote

from .sources import DataError, MAX_ROWS

HELP = "local DropConvert library when it is running: {from: dropconvert, query} or {from: dropconvert, doc}"
DEFAULT_URL = "http://127.0.0.1:8765"
HOSTS = ("127.0.0.1", "localhost")


def base_url() -> str:
    raw = (os.environ.get("DROPCONVERT_URL") or DEFAULT_URL).strip().rstrip("/")
    return raw or DEFAULT_URL


def token_files() -> list:
    """Paths the local DropConvert app writes for clients. Values are never logged."""
    from pathlib import Path
    here = (os.environ.get("DROPCONVERT_TOKEN_FILE") or "").strip()
    if (os.environ.get("DECK_STUDIO_ENV") or "").strip().lower() == "off":
        return [Path(here)] if here else []
    out = []
    local = (os.environ.get("LOCALAPPDATA") or "").strip()
    if local:
        out.append(Path(local) / "DropConvert" / "api-token.txt")
    home = (os.environ.get("DROPCONVERT_HOME") or "").strip()
    if home:
        out.append(Path(home) / "api-token.txt")
    if here:
        out.append(Path(here))
    return out


def _token() -> str:
    t = (os.environ.get("DROPCONVERT_TOKEN") or os.environ.get("DROPCONVERT_KEY") or "").strip()
    if t:
        return t
    for f in token_files():
        try:
            if f.is_file():
                v = f.read_text(encoding="utf-8").strip()
                if v:
                    return v
        except OSError:
            continue
    return ""


def probe(timeout: float = 1.5) -> dict:
    """{up, url, version?} without a token. Never a secret."""
    url = base_url()
    host = url.split("://", 1)[-1].split("/", 1)[0].split(":")[0]
    if host not in HOSTS:
        return {"up": False, "url": url, "reason": "DropConvert is only used on this computer (127.0.0.1)"}
    import httpx
    try:
        r = httpx.get(url + "/api/health", timeout=timeout)
        if r.status_code != 200:
            return {"up": False, "url": url, "reason": f"DropConvert health {r.status_code}"}
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        return {"up": True, "url": url, "version": body.get("version") if isinstance(body, dict) else None}
    except (httpx.HTTPError, ValueError, OSError):
        return {"up": False, "url": url, "reason": "DropConvert is not running"}


def _get(path: str, timeout: float = 8.0) -> Any:
    url = base_url()
    host = url.split("://", 1)[-1].split("/", 1)[0].split(":")[0]
    if host not in HOSTS:
        raise DataError(["dropconvert: only 127.0.0.1"])
    tok = _token()
    if not tok:
        raise DataError(["dropconvert: set DROPCONVERT_TOKEN or start DropConvert so api-token.txt exists (do not put it in the spec)"])
    import httpx
    headers = {"X-DropConvert-Token": tok, "Authorization": f"Bearer {tok}"}
    try:
        r = httpx.get(url + path, headers=headers, timeout=timeout)
    except httpx.HTTPError as e:
        raise DataError([f"dropconvert: {type(e).__name__}"]) from None
    if r.status_code == 401:
        raise DataError(["dropconvert: token refused"])
    if r.status_code == 503:
        raise DataError(["dropconvert: search index not available"])
    if r.status_code != 200:
        raise DataError([f"dropconvert: HTTP {r.status_code}"])
    if r.headers.get("content-type", "").startswith("text/"):
        return r.text
    try:
        return r.json()
    except ValueError:
        raise DataError(["dropconvert: not JSON"]) from None


def fetch(name: str, d: dict) -> dict:
    """One dataset from DropConvert. query -> search rows; doc -> one markdown document."""
    st = probe()
    if not st["up"]:
        raise DataError([f"data.{name}: DropConvert is not running ({st.get('reason') or st['url']})"])
    query = str(d.get("query") or "").strip()
    doc = str(d.get("doc") or d.get("folder") or "").strip()
    if query:
        body = _get("/api/search?q=" + quote(query[:200]) + "&limit=50")
        rows = body.get("results") if isinstance(body, dict) else None
        if not isinstance(rows, list):
            raise DataError([f"data.{name}: DropConvert search did not return rows"])
        clean = [r for r in rows if isinstance(r, dict)][:MAX_ROWS]
        return {"rows": clean, "total": len(clean), "origin": "dropconvert:search"}
    if doc:
        if "/" in doc or "\\" in doc or ".." in doc:
            raise DataError([f"data.{name}.doc: a folder name, not a path"])
        body = _get("/api/doc?folder=" + quote(doc[:120]))
        if not isinstance(body, dict):
            raise DataError([f"data.{name}: DropConvert doc did not return an object"])
        md = str(body.get("markdown") or "")[:100_000]
        row = {"folder": doc, "name": body.get("name") or doc, "pages": body.get("pages"), "markdown": md}
        return {"rows": [row], "total": 1, "origin": f"dropconvert:doc:{doc}"}
    raise DataError([f"data.{name}: dropconvert needs query or doc"])
