"""Pictures, scans and image-heavy files become structured facts for the writer.

Reuses intake OCR (local, then vision), any_sample for office files, and from_image's rule that
chart values read off a picture are estimates. Offline: Ascend vision on the plaza; skip when none.
"""
from __future__ import annotations

from pathlib import Path

from . import from_image, jsonfix, provider
from .same import _dir, _read, _write

PROMPT = """Read this picture, screenshot or scan. Return structured facts, no prose.
JSON only: {"facts": [{"text": "one claim or row", "kind": "text|table|chart|layout|picture", "estimated": false}]}
- kind text: printed words, labels, titles.
- kind table: one row per table row, cells joined with " | ".
- kind chart: categories and values. Every chart value is estimated: set estimated true. Never round to look exact. Prefix the text with "estimated: ".
- kind layout: what the page is (two columns, a process left to right, a photo with a caption).
- kind picture: what the photo or drawing shows, in one sentence. No people names you cannot read.
Copy numbers as written. Do not invent. At most 20 facts."""


def available() -> bool:
    return provider.vision_target() is not None


def _uri(blob: bytes) -> str:
    from intake import ocr
    return ocr.data_uri(blob)


def read(blob: bytes, name: str = "") -> list[dict]:
    """Facts from one picture. [] when there is no vision model or the model fails."""
    tgt = provider.vision_target()
    if not tgt:
        return []
    try:
        text, _u = provider.see_at(tgt, PROMPT + (f"\nFile name (not content): {name}" if name else ""),
                                   [_uri(blob)], max_tokens=1200)
        got = jsonfix.json_from(text)
    except Exception:               # noqa: BLE001  (a miss leaves OCR text; never blocks the run)
        return []
    out = []
    for x in got.get("facts") or []:
        if not isinstance(x, dict) or not str(x.get("text") or "").strip():
            continue
        kind = str(x.get("kind") or "text")
        if kind not in ("text", "table", "chart", "layout", "picture"):
            kind = "text"
        est = bool(x.get("estimated")) or kind == "chart"
        t = str(x["text"]).strip()
        if est and not t.lower().startswith("estimated"):
            t = f"{from_image.ESTIMATED}: {t}"
        out.append({"text": t[:500], "kind": kind, "estimated": est})
        if len(out) >= 20:
            break
    return out


def add(store: Path, pid: str, facts: list[dict], log=lambda t: None) -> list[dict]:
    """Append vision facts for project pictures not yet read. Cached on facts.json as seen=[file ids]."""
    d = _dir(store, "projects", pid)
    p = _read(d / "project.json", {})
    had = _read(d / "facts.json", {})
    seen = set(had.get("seen") or [])
    pics = [q for q in p.get("pictures") or [] if q.get("use") and q["id"] not in seen]
    if not pics:
        return facts
    if not available():
        log("没有能看图的模型，图片只当附图")
        return facts
    log("看图读出内容")
    n = len(facts)
    extra = []
    for q in pics[:12]:
        f = d / "pictures" / f"{q['id']}{q['ext']}"
        if not f.is_file():
            continue
        rows = read(f.read_bytes(), q.get("name") or "")
        seen.add(q["id"])
        for i, r in enumerate(rows, 1):
            extra.append({"id": f"H{n + len(extra) + 1}", "type": "see" if not r["estimated"] else "sum",
                          "text": r["text"], "when": "", "src": [], "pic": q["id"],
                          "estimated": r["estimated"], "kind": r["kind"]})
    if extra:
        facts = list(facts) + extra
        _write(d / "facts.json", {**had, "items": facts, "seen": sorted(seen)})
    else:
        _write(d / "facts.json", {**had, "seen": sorted(seen)})
    return facts
