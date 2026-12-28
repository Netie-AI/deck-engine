"""One pipeline when a person uploads a same-mode sample or a reference.

Extracts structure, wording, figures and context (learn.read_pptx / refs / classify / kb_label),
stores it in the private store, writes catalog cards, and offers a skill (skillbook) so the next
run can reuse it. Originals stay in the store, never the repo.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import catalog, knowledge
from .catalog import pack_dir, store_root

KIND = {".pptx": "deck", ".pdf": "pdf", ".png": "image", ".jpg": "image", ".jpeg": "image",
        ".docx": "doc", ".xlsx": "sheet"}


def _safe_name(name: str) -> str:
    stem = Path(name).stem
    return re.sub(r"[^\w.\-\u4e00-\u9fff]+", "-", stem).strip("-")[:60] or "upload"


def ingest(store: Path, filename: str, blob: bytes | None = None, *,
           extracted: dict | None = None, mode: str = "reference",
           topic: str = "", project_type: str = "") -> dict:
    """mode: reference | same. extracted: a learn.read_pptx dict, so tests need no PPTX bytes."""
    store = Path(store)
    kind = KIND.get(Path(filename).suffix.lower()) or "other"
    if extracted is None and blob and kind == "deck":
        from .. import learn
        extracted = learn.read_pptx(_dump(store, filename, blob))
    elif extracted is None and blob and kind in ("pdf", "image", "deck"):
        from .. import refs
        root = store / "refs"
        root.mkdir(parents=True, exist_ok=True)
        meta = refs.add(root, filename, blob)
        extracted = {"slides": [{"n": f.get("n"), "title": f.get("title") or "", "elements": [],
                                 "archetype": ""} for f in meta.get("facts") or []],
                     "lang": "en", "ref_id": meta.get("id")}
    elif blob:
        _dump(store, filename, blob)
        extracted = extracted or {"slides": [], "lang": "en"}

    slides = (extracted or {}).get("slides") or []
    cards, figures = [], []
    src_id = (extracted or {}).get("ref_id") or _safe_name(filename)
    for i, sl in enumerate(slides, 1):
        ref = f"upload/{src_id}/p{i:03d}"
        card = catalog.from_page(sl, ref=ref, source=f"{filename}#{i}", topic=topic or str(sl.get("title") or ""),
                                 project_type=project_type)
        catalog.save(store, card)
        cards.append(card)
        figures += _figures(sl)
    saved = _save_extract(store, src_id, filename, extracted or {}, cards, figures, mode, topic, project_type)
    offer = skill_offer(filename, cards, topic or Path(filename).stem, project_type)
    return {
        "id": src_id, "filename": Path(filename).name, "mode": mode, "kind": kind,
        "pages": len(slides), "cards": len(cards), "figures": len(figures),
        "usable": sum(1 for c in cards if c.get("usable")),
        "path": str(saved), "skill_offer": offer,
    }


def _dump(store: Path, filename: str, blob: bytes) -> Path:
    d = store / "uploads" / _safe_name(filename)
    d.mkdir(parents=True, exist_ok=True)
    dest = d / Path(filename).name
    dest.write_bytes(blob)
    return dest


def _figures(slide: dict) -> list[dict]:
    out = []
    for e in slide.get("elements") or []:
        if e.get("kind") in ("table", "chart") or e.get("type") in ("table", "chart"):
            out.append({"kind": e.get("kind") or e.get("type"), "title": e.get("title") or slide.get("title") or "",
                        "source": ""})
        text = str(e.get("text") or "")
        if re.search(r"\d", text) and not e.get("source"):
            out.append({"kind": "text", "title": text[:80], "source": ""})
    return out


def _save_extract(store: Path, src_id: str, filename: str, extracted: dict, cards: list, figures: list,
                  mode: str, topic: str, project_type: str) -> Path:
    d = pack_dir(store) / "uploads" / src_id
    d.mkdir(parents=True, exist_ok=True)
    rec = {
        "id": src_id, "filename": Path(filename).name, "mode": mode, "topic": topic,
        "project_type": project_type, "lang": extracted.get("lang") or "",
        "pages": len(extracted.get("slides") or []),
        "cards": [c["ref"] for c in cards],
        "figures": figures[:80],
        "context": {"titles": [s.get("title") or "" for s in extracted.get("slides") or []][:40]},
    }
    (d / "extract.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), "utf-8")
    return d / "extract.json"


def skill_offer(filename: str, cards: list[dict], topic: str, project_type: str = "") -> dict:
    """A SKILL.md draft the person can save. Structure and slot hints; original wording as context only."""
    roles = ", ".join(sorted({c["role"] for c in cards if c.get("role")})) or "other"
    pages = "\n".join(
        f"{i}. {c.get('label') or c['role']}: {c.get('context') or c.get('topic') or 'content page'}"
        for i, c in enumerate(cards[:12], 1)
    ) or "1. Cover\n2. Evidence\n3. Ask"
    hints = []
    for c in cards[:8]:
        for s in c.get("slots") or []:
            if s.get("original") or s.get("hint"):
                hints.append(f"- slot {s.get('id')} ({s.get('role')}): hint={s.get('hint') or 'what belongs here'}; "
                             f"original kept as context")
    name = (topic or Path(filename).stem)[:40]
    text = (
        f"---\nname: {name}\ndescription: Learned from an uploaded sample of this format. "
        f"Use when the request matches this topic.\n"
        f"triggers: {name}, {roles}\noutput: deck\n---\n"
        f"Learned from a private upload. Original wording stays on the catalog card as context.\n"
        f"## 页面\n{pages}\n"
        f"## 问题\n- Where do the figures come from? (supporting file / already in the papers / leave blank)\n"
        f"  - Supporting file\n  - Already in the papers\n"
        f"## 规则\n- Labels and hints are advisory; they never forbid a layout.\n"
        f"- Do not delete original slot wording unless pattern_confirmed.\n"
        f"- Numbers come from rows the person supplied.\n"
        f"## 长度\n{max(3, min(12, len(cards) or 6))} pages typical\n"
    )
    if hints:
        text += "\n## Slot context\n" + "\n".join(hints[:20]) + "\n"
    return {"name": name, "text": text, "saved": False}


def save_skill(store: Path, text: str) -> dict:
    from .. import skillbook
    return skillbook.save(store, None, text)
