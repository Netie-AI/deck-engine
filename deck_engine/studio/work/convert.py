"""DropConvert on the front page: any mix of files becomes text, tables, figures and a skill hint.

No mode picker. Same-format stays a separate path when the person asks for a sample. Reuses
intake/to_text.py and intake/ocr.py (no masking: company content stays on this computer) and
cases.papers.read for Office. Does not edit same.py: fill() upgrades stored papers after add.
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import skillbook
from ..cases import papers as P

PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}


def material(name: str, blob: bytes) -> dict:
    """{"markdown", "sheets", "headings", "kind", "ocr", "picture"} from one file. Never raises on a weak file."""
    out = {"markdown": "", "sheets": [], "headings": [], "kind": Path(name).suffix.lower(),
           "ocr": None, "picture": Path(name).suffix.lower() in PICTURES}
    try:
        from intake import ocr, to_text
        conv = to_text.convert(name, blob)
        out["kind"] = conv.get("kind") or out["kind"]
        out["sheets"] = conv.get("sheets") or []
        out["headings"] = conv.get("headings") or []
        md = conv.get("markdown") or ""
        images = conv.get("images") or []
        if images and (not md.strip() or conv.get("kind") in ("picture", "pdf", "slides")):
            ocr_res = ocr.run(images[: ocr.max_see() + 8])
            out["ocr"] = {k: ocr_res[k] for k in ("tiers", "low_conf_pages", "unread_pages", "notes") if k in ocr_res}
            md = ocr.merge(md, conv.get("kind") or "picture", ocr_res)
        out["markdown"] = md
    except Exception:                    # noqa: BLE001  (intake is extra: papers.read still ran)
        pass
    if not (out["markdown"] or "").strip():
        try:
            got = P.read(name, blob)
            lines = [" | ".join(c for c in r["cells"] if c) for r in got.get("rows") or []]
            out["markdown"] = "\n".join(lines)
            out["picture"] = bool(got.get("picture"))
        except Exception:                # noqa: BLE001
            pass
    return out


def enrich(name: str, blob: bytes, text: str) -> str:
    """Fill thin OCR from a picture or scan. Keep existing text when it is already enough."""
    if len((text or "").strip()) >= 80 and Path(name).suffix.lower() not in PICTURES:
        return text
    got = material(name, blob)
    extra = (got.get("markdown") or "").strip()
    if not extra:
        return text
    if not (text or "").strip():
        return extra
    if extra in text:
        return text
    return text.rstrip() + "\n" + extra


def pick(store: Path, names: list[str], heads: list[str], said: str = "") -> dict | None:
    """The built-in skill that fits these files, or None. Text only: skillbook.match."""
    blob = " ".join([said or "", *names, *(h[:200] for h in heads if h)])
    hits = skillbook.match(store, blob, None)
    return hits[0] if hits else None


def fill(store: Path, pid: str) -> int:
    """Upgrade stored paper text with intake OCR. Called from the front page, not from same.py."""
    d = store / "same" / "projects" / pid
    pj = d / "project.json"
    if not pj.is_file():
        return 0
    p = json.loads(pj.read_text("utf-8"))
    n = 0
    for f in p.get("files") or []:
        fid, name = f.get("id") or "", f.get("name") or ""
        if not fid:
            continue
        files = d / "files"
        blob_f = files / f"{fid}{Path(name).suffix.lower()}"
        if not blob_f.is_file():
            blob_f = files / f"{fid}.orig"
        if not blob_f.is_file():
            continue
        txt = files / f"{fid}.txt"
        old = txt.read_text("utf-8") if txt.is_file() else ""
        extra = enrich(name, blob_f.read_bytes(), old)
        if extra != old:
            txt.write_text(extra, "utf-8")
            f["chars"] = len(extra)
            n += 1
    if n:
        pj.write_text(json.dumps(p, ensure_ascii=False), "utf-8")
    return n
