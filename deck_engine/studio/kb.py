"""Huawei-KB connector: the team hub on the NAS (DropConvert hub) as a source of reference decks.

Read only. The hub serves masked text, profiles (cover, per-slide title, kind and meaning, theme
colours, fonts) and scores. It never serves an original file, so a KB reference has no slide
pictures: the model reads its facts, palette and fonts, never its words verbatim from the original.

A KB reference is stored like any other reference (refs/<id>/meta.json, kind "kb", source
"Huawei-KB") so the understanding and mirror steps need no change. Local uploads stay local; the
two are labelled apart in the studio ("Huawei-KB" chip vs the file chip).

Settings (environment or ~/.deck-studio/.env):
  DECK_STUDIO_KB_URL    e.g. https://netie.tailc6ff2e.ts.net:8766 (Tailscale only)
  DECK_STUDIO_KB_TOKEN  the hub token (sent as X-Hub-Token, never logged or returned)
"""
from __future__ import annotations

import json
import os
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TIMEOUT = float(os.environ.get("DECK_STUDIO_KB_TIMEOUT", "8"))
SLIDE_GROUP = "slides"


class KBError(RuntimeError):
    pass


def _url() -> str:
    return (os.environ.get("DECK_STUDIO_KB_URL") or "").rstrip("/")


def configured() -> bool:
    return bool(_url() and os.environ.get("DECK_STUDIO_KB_TOKEN"))


def _get(path: str, **params) -> object:
    if not configured():
        raise KBError("Huawei-KB is not set up: add DECK_STUDIO_KB_URL and DECK_STUDIO_KB_TOKEN")
    q = urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
    req = urllib.request.Request(f"{_url()}{path}{'?' + q if q else ''}",
                                 headers={"X-Hub-Token": os.environ["DECK_STUDIO_KB_TOKEN"]})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise KBError({401: "Huawei-KB refused the token", 404: "not found on Huawei-KB"}.get(e.code, f"Huawei-KB answered {e.code}"))
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise KBError(f"Huawei-KB not reachable ({getattr(e, 'reason', e)}). Is Tailscale on?")
    except ValueError:
        raise KBError("Huawei-KB sent something that is not JSON")


def status() -> dict:
    host = urllib.parse.urlparse(_url()).netloc if _url() else ""
    if not configured():
        return {"configured": False, "ok": False, "host": host}
    try:
        s = _get("/api/stats")
        return {"configured": True, "ok": True, "host": host, "decks": (s.get("groups") or {}).get(SLIDE_GROUP, 0),
                "files": sum((s.get("groups") or {}).values())}
    except KBError as e:
        return {"configured": True, "ok": False, "host": host, "error": str(e)}


def _palette(theme: dict) -> list[str]:
    cols = (theme or {}).get("colours") or {}
    order = ["accent1", "accent2", "accent3", "accent4", "dk2", "accent5", "accent6"]
    return [cols[k] for k in order if re.fullmatch(r"#[0-9A-F]{6}", str(cols.get(k, "")))]


def slim(it: dict) -> dict:
    pr = it.get("profile") or {}
    fmt = pr.get("format") or {}
    return {"id": it["id"], "title": it.get("title") or Path(it.get("name") or "").stem, "work_type": it.get("work_type"),
            "score": it.get("score"), "day": it.get("day"), "slides": pr.get("count"), "tone": pr.get("tone"),
            "palette": _palette(fmt.get("theme")), "fonts": (fmt.get("fonts_used") or [])[:3]}


def search(q: str = "", work_type: str = "") -> list[dict]:
    rows = _get("/api/library", group=SLIDE_GROUP, q=q.strip()[:80], type=work_type)
    return [slim(r) for r in rows if isinstance(r, dict) and r.get("id")][:60]


def _facts(profile: dict) -> list[dict]:
    out = []
    for s in (profile.get("slides") or [])[:80]:
        charts = s.get("charts") or []
        out.append({"n": s.get("n"), "title": str(s.get("title") or "")[:100], "words": int(s.get("words") or 0),
                    "charts": [str(c) for c in (charts if isinstance(charts, list) else list(charts))][:6],
                    "tables": ["table"] * min(int(s.get("tables") or 0), 4),
                    "pictures": int(s.get("pictures") or 0), "kind": s.get("kind"),
                    "meaning": str(s.get("meaning") or "")[:160]})
    return out


def to_ref(root: Path, item_id: str) -> dict:
    """Fetch one KB deck and store it as a project reference (meta.json only, no pictures)."""
    if not re.fullmatch(r"[0-9a-f]{6,40}", item_id or ""):
        raise KBError("bad Huawei-KB id")
    it = _get("/api/item", id=item_id)
    if (it.get("grp") or (it.get("profile") or {}).get("group")) != SLIDE_GROUP:
        raise KBError("only slide decks from Huawei-KB can be a look to copy")
    pr = it.get("profile") or {}
    fmt = pr.get("format") or {}
    rid = secrets.token_hex(5)
    meta = {"id": rid, "name": slim(it)["title"], "kind": "kb", "source": "Huawei-KB", "kb_id": item_id,
            "pages": 0, "facts": _facts(pr), "palette": _palette(fmt.get("theme")),
            "fonts": (fmt.get("fonts_used") or [])[:5], "aspect": fmt.get("aspect"), "tone": pr.get("tone"),
            "work_type": it.get("work_type"), "score": it.get("score"),
            "strengths": ((it.get("rank") or {}).get("strengths") or [])[:4]}
    d = root / rid
    d.mkdir(parents=True, exist_ok=True)
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta
