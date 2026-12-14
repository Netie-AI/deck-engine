"""The template hub server: a small FastAPI app on Jian Hong's NAS, reached through a Cloudflare Tunnel.

    python -m deck_engine hub serve --root /data/hub [--port 8797]        binds 127.0.0.1 (cloudflared connects locally)
    python -m deck_engine hub token add --root /data/hub --alias kim      prints the token once
    python -m deck_engine hub token revoke --root /data/hub --alias kim

    GET    /v1/manifest      packs, labels, sha256 per file, contributor alias, created, version; signed with
                             ed25519 when `cryptography` is installed, else marked UNSIGNED in the manifest itself
    GET    /v1/packs/{id}    one pack: {"id", "files": {"SKILL.md", "patterns.json", "style.json"}}
    POST   /v1/packs         upload {"files": {...}} (Bearer); the hub re-runs check_skill, refuses labels missing,
                             caps the size, dedupes by structural fingerprint, stores on disk
    DELETE /v1/packs/{id}    a contributor withdraws their own pack (Bearer)
    GET    /healthz

Tokens live in ROOT/tokens.json as sha256(token) -> alias; the token itself is never stored or logged. Reads
need a token too unless the hub runs with --public-read. Layout: ROOT/packs/<id>/{SKILL.md, patterns.json,
style.json, meta.json}, ROOT/state.json (manifest version), ROOT/signing.key (0600).
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from . import classify, hub, learn

MAX_BYTES = int(os.environ.get("DECK_HUB_MAX_BYTES", str(1_000_000)))
MAX_SLIDES = 80
ALIAS = re.compile(r"^[a-z0-9][a-z0-9_.-]{1,31}$")
LOCK = threading.Lock()


# ---------------------------------------------------------------- tokens

def _tokens(root: Path) -> dict:
    return hub._read(Path(root) / "tokens.json", {}) or {}


def token_add(root: Path, alias: str) -> str:
    """A new token for a contributor alias. Returned once; only its sha256 is kept."""
    if not ALIAS.match(alias or ""):
        raise ValueError("an alias is 2 to 32 lowercase letters, digits, dot, dash or underscore")
    root = Path(root)
    tok = "dsh_" + secrets.token_urlsafe(32)
    with LOCK:
        t = _tokens(root)
        t[hub.sha256(tok.encode())] = {"alias": alias, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        hub._write(root / "tokens.json", t)
        os.chmod(root / "tokens.json", 0o600)
    return tok


def token_revoke(root: Path, alias: str) -> int:
    root = Path(root)
    with LOCK:
        t = _tokens(root)
        keep = {k: v for k, v in t.items() if v.get("alias") != alias}
        hub._write(root / "tokens.json", keep)
        os.chmod(root / "tokens.json", 0o600)
    return len(t) - len(keep)


# ---------------------------------------------------------------- storage

def _state(root: Path) -> dict:
    return hub._read(root / "state.json", {"version": 0}) or {"version": 0}


def _bump(root: Path) -> int:
    s = _state(root)
    s["version"] = int(s.get("version") or 0) + 1
    hub._write(root / "state.json", s)
    return s["version"]


def signing_key(root: Path) -> bytes | None:
    if hub.SIGNER is None:
        return None
    f = Path(root) / "signing.key"
    if not f.is_file():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(hub.SIGNER.new_key().hex())
        os.chmod(f, 0o600)
    return bytes.fromhex(f.read_text().strip())


def manifest(root: Path) -> dict:
    root = Path(root)
    packs = []
    for f in sorted((root / "packs").glob("*/meta.json")):
        m = hub._read(f)
        if m:
            packs.append({k: m[k] for k in ("id", "contributor", "created", "fingerprint", "labels", "files", "bytes")})
    packs.sort(key=lambda p: p["created"])
    signer = hub.SIGNER
    return {"hub": "deck-engine template hub", "version": _state(root).get("version", 0),
            "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "signing": signer.name if signer else "unsigned", "packs": packs}


def signed_manifest(root: Path) -> dict:
    man = manifest(root)
    key = signing_key(root)
    if key is None:
        return {"manifest": man, "signed": False, "signature": None, "public_key": None, "note": hub.UNSIGNED_NOTE}
    return {"manifest": man, "signed": True, "signature": hub.SIGNER.sign(key, hub.canonical(man)),
            "public_key": hub.SIGNER.public(key), "note": f"signed {hub.SIGNER.name}"}


def _labels(slides: list[dict]) -> dict:
    from collections import Counter
    q = Counter(s["labels"]["quality"] for s in slides)
    st = Counter(s["labels"]["style"] for s in slides)
    return {"slides": len(slides), "quality": dict(q), "style": st.most_common(1)[0][0] if st else None,
            "density": dict(Counter(s["labels"]["density"] for s in slides)),
            "archetypes": dict(Counter(s["archetype"] for s in slides))}


def accept(root: Path, files: dict, alias: str) -> tuple[int, dict]:
    """Check one uploaded skill and store it. Returns (HTTP status, body)."""
    root = Path(root)
    if not isinstance(files, dict) or set(files) != learn.SKILL_FILES or not all(isinstance(v, str) for v in files.values()):
        return 422, {"error": f"a pack is exactly {sorted(learn.SKILL_FILES)} as text"}
    tmp = root / "tmp" / secrets.token_hex(6)
    tmp.mkdir(parents=True)
    try:
        for k, v in files.items():
            (tmp / k).write_text(v, encoding="utf-8")
        problems = learn.check_skill(tmp)
        if problems:
            return 422, {"error": "refused: " + "; ".join(problems)}
        pat = json.loads(files["patterns.json"])
        style = json.loads(files["style.json"])
        slides = pat.get("slides") or []
        if not slides or len(slides) > MAX_SLIDES:
            return 422, {"error": f"a pack has 1 to {MAX_SLIDES} slides"}
        if any(not s.get("labels") or set(learn.LABELS) - set(s["labels"]) or "archetype" not in s for s in slides):
            return 422, {"error": "refused: every slide pattern needs its labels (quality, style, density); run contribute"}
        fp = classify.fingerprint(pat, style)
        pid = fp[:16]
        dest = root / "packs" / pid
        with LOCK:
            if dest.is_dir():
                return 409, {"error": "duplicate: the hub already has this structure", "id": pid, "duplicate": True}
            out = {"patterns.json": json.dumps(pat, ensure_ascii=False, indent=1),
                   "style.json": json.dumps(style, ensure_ascii=False, indent=1),
                   "SKILL.md": learn.skill_md(f"hub-{pid}", slides, style)}
            stage = root / "tmp" / f"{pid}-{secrets.token_hex(3)}"
            stage.mkdir(parents=True)
            for k, v in out.items():
                (stage / k).write_text(v, encoding="utf-8")
            if learn.check_skill(stage):     # what is stored passes the same gate
                shutil.rmtree(stage, ignore_errors=True)
                return 422, {"error": "refused after normalising"}
            meta = {"id": pid, "contributor": alias, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "fingerprint": fp, "labels": _labels(slides),
                    "files": {k: hub.sha256((stage / k).read_bytes()) for k in sorted(out)},
                    "bytes": sum((stage / k).stat().st_size for k in out)}
            hub._write(stage / "meta.json", meta)
            dest.parent.mkdir(parents=True, exist_ok=True)
            stage.replace(dest)
            meta["version"] = _bump(root)
        return 201, {"id": pid, "version": meta["version"], "labels": meta["labels"]}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- the app

def create_app(root: Path, public_read: bool = False) -> FastAPI:
    root = Path(root)
    (root / "packs").mkdir(parents=True, exist_ok=True)
    signing_key(root)
    app = FastAPI(title="deck-engine template hub", docs_url=None, redoc_url=None, openapi_url=None)

    def who(request: Request) -> str:
        h = request.headers.get("authorization") or ""
        tok = h[7:].strip() if h[:7].lower() == "bearer " else ""
        hit = _tokens(root).get(hub.sha256(tok.encode())) if tok else None
        if not hit:
            raise HTTPException(401, {"error": "a valid Bearer token is needed"})
        return hit["alias"]

    @app.exception_handler(HTTPException)
    def http_error(_req, exc: HTTPException):
        body = exc.detail if isinstance(exc.detail, dict) else {"error": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content=body)

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "signing": hub.SIGNER.name if hub.SIGNER else "unsigned"}

    @app.get("/v1/manifest")
    def get_manifest(request: Request):
        if not public_read:
            who(request)
        return signed_manifest(root)

    @app.get("/v1/packs/{pid}")
    def get_pack(pid: str, request: Request):
        if not public_read:
            who(request)
        d = root / "packs" / pid
        if not hub.HUB_ID.match(pid) or not (d / "meta.json").is_file():
            raise HTTPException(404, {"error": "no such pack"})
        return {"id": pid, "files": {f: (d / f).read_text(encoding="utf-8") for f in sorted(learn.SKILL_FILES)}}

    @app.post("/v1/packs")
    async def post_pack(request: Request):
        alias = who(request)
        if int(request.headers.get("content-length") or 0) > MAX_BYTES:
            raise HTTPException(413, {"error": f"a pack is at most {MAX_BYTES} bytes"})
        body = b""
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_BYTES:
                raise HTTPException(413, {"error": f"a pack is at most {MAX_BYTES} bytes"})
        try:
            files = json.loads(body).get("files")
        except (ValueError, AttributeError):
            raise HTTPException(422, {"error": "the body is JSON {\"files\": {...}}"})
        code, out = accept(root, files, alias)
        return JSONResponse(status_code=code, content=out)

    @app.delete("/v1/packs/{pid}")
    def delete_pack(pid: str, request: Request):
        alias = who(request)
        d = root / "packs" / pid
        m = hub._read(d / "meta.json") if hub.HUB_ID.match(pid) else None
        if not m:
            raise HTTPException(404, {"error": "no such pack"})
        if m.get("contributor") != alias:
            raise HTTPException(403, {"error": "only its contributor can withdraw a pack"})
        with LOCK:
            shutil.rmtree(d, ignore_errors=True)
            v = _bump(root)
        return {"id": pid, "withdrawn": True, "version": v}

    return app


def serve(root: Path, host: str = "127.0.0.1", port: int = 8797, public_read: bool = False) -> None:
    import uvicorn
    if host not in ("127.0.0.1", "localhost", "::1") and os.environ.get("DECK_HUB_ALLOW_LAN") != "1":
        raise SystemExit("the hub binds 127.0.0.1 (cloudflared connects locally); DECK_HUB_ALLOW_LAN=1 to bind elsewhere, "
                         "e.g. 0.0.0.0 inside a container whose port is published to 127.0.0.1 only")
    app = create_app(root, public_read)
    print(f"template hub on http://{host}:{port}/  root {root}  manifest "
          + (f"signed ({hub.SIGNER.name})" if hub.SIGNER else "UNSIGNED (install `cryptography` to sign)")
          + ("  reads: public" if public_read else "  reads: token"))
    uvicorn.run(app, host=host, port=port, log_level="warning", access_log=False)
