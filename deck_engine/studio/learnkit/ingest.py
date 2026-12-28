"""One pipeline when a person uploads a same-mode sample or a reference.

Extracts structure, wording, figures and context (learn.read_pptx / refs / classify / kb_label),
stores it in the private store, writes catalog cards, and offers a skill (skillbook) so the next
run can reuse it. Originals stay in the store, never the repo.
"""
from __future__ import annotations

import io
import json
import re
from pathlib import Path

from . import catalog, knowledge
from .catalog import pack_dir, store_root

KIND = {".pptx": "deck", ".pdf": "pdf", ".png": "image", ".jpg": "image", ".jpeg": "image",
        ".docx": "doc", ".xlsx": "sheet"}


def _safe_name(name: str) -> str:
    p = Path(name)
    stem = re.sub(r"[^\w.\-\u4e00-\u9fff]+", "-", p.stem).strip("-")[:50] or "upload"
    suf = re.sub(r"[^a-z0-9]+", "", p.suffix.lower())[:8]
    return f"{stem}-{suf}" if suf else stem


def ingest(store: Path, filename: str, blob: bytes | None = None, *,
           extracted: dict | None = None, mode: str = "reference",
           topic: str = "", project_type: str = "") -> dict:
    """mode: reference | same. extracted: a learn.read_pptx dict, so tests need no PPTX bytes."""
    store = Path(store)
    kind = KIND.get(Path(filename).suffix.lower()) or "other"
    if extracted is None and blob and kind == "deck":
        from .. import learn
        extracted = learn.read_pptx(_dump(store, filename, blob))
    elif extracted is None and blob and kind == "pdf":
        extracted = _from_pdf(store, filename, blob)
    elif extracted is None and blob and kind == "image":
        extracted = _from_image(filename, blob)
        _dump(store, filename, blob)
    elif extracted is None and blob and kind == "doc":
        extracted = _from_docx(filename, blob)
        _dump(store, filename, blob)
    elif extracted is None and blob and kind == "sheet":
        extracted = _from_xlsx(filename, blob)
        _dump(store, filename, blob)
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


def _from_pdf(store: Path, filename: str, blob: bytes) -> dict:
    from ... import pdfread
    dest = _dump(store, filename, blob)
    slides = []
    try:
        with pdfread.open_pdf(dest) as doc:
            for i, page in enumerate(doc):
                if i >= 40:
                    break
                blocks = pdfread.text_blocks(page) if hasattr(pdfread, "text_blocks") else []
                title = ""
                elements = []
                for j, b in enumerate(blocks or []):
                    text = str(b.get("text") or "").strip()
                    raw_box = list(b.get("box") or b.get("bbox") or [80, 80 + j * 40, 1680, 116])
                    if len(raw_box) != 4:
                        raw_box = [80, 80 + j * 40, 1680, 116]
                    x0, y0, x1, y1 = (float(v) for v in raw_box)
                    # pdfread boxes are x0,y0,x1,y1; catalog.from_page wants x,y,w,h
                    box = [x0, y0, max(8.0, x1 - x0), max(8.0, y1 - y0)] if x1 > x0 and y1 > y0 else [x0, y0, 1600, 36]
                    if not title and text:
                        title = text[:120]
                    elements.append({"kind": "text", "box": box, "text": text, "size": 16})
                if not elements:
                    raw = pdfread.page_text(page) if hasattr(pdfread, "page_text") else ""
                    first = next((ln.strip() for ln in str(raw).splitlines() if ln.strip()), Path(filename).stem)
                    title = first[:120]
                    elements = [{"kind": "text", "box": [80, 80, 1600, 80], "text": first, "size": 22}]
                slides.append({"n": i + 1, "title": title, "elements": elements, "archetype": "text"})
    except Exception:
        slides = [{"n": 1, "title": Path(filename).stem, "elements": [
            {"kind": "text", "box": [80, 80, 1600, 80], "text": Path(filename).stem, "size": 22}]}]
    return {"slides": slides, "lang": "en", "ref_id": _safe_name(filename)}


def _paper_text(filename: str, blob: bytes) -> tuple[list[str], str]:
    """Reuse cases.papers (OCR on pictures, rows on Word). Short OCR still counts."""
    from ..cases.papers import PICTURES, read as read_paper
    got = read_paper(filename, blob)
    lines = [" ".join(r.get("cells") or []) for r in (got.get("rows") or []) if r.get("cells")]
    lines = [ln.strip() for ln in lines if ln.strip()]
    if lines:
        return lines, got.get("note") or ""
    if Path(filename).suffix.lower() in PICTURES:
        from PIL import Image, ImageOps
        from ..cases import papers as P
        extra: list = []
        try:
            n = P._ocr_rows(ImageOps.exif_transpose(Image.open(io.BytesIO(blob))), "图片", extra, 1)
        except Exception:
            n = 0
        if n and n > 0:
            lines = [" ".join(r.get("cells") or []) for r in extra if r.get("cells")]
            return [ln.strip() for ln in lines if ln.strip()], "ocr"
    return [], got.get("note") or ""


def _from_image(filename: str, blob: bytes | None = None) -> dict:
    text, note = _paper_text(filename, blob) if blob else ([], "")
    title = (text[0] if text else Path(filename).stem)[:120]
    body = " ".join(text)[:8000]
    elements = [{"kind": "image", "box": [0, 0, 1920, 1080], "text": "", "role": "picture"}]
    if body:
        elements.append({"kind": "text", "box": [80, 80, 1760, 120], "text": body, "size": 18})
    return {"slides": [{"n": 1, "title": title, "elements": elements,
                        "archetype": "photo-split" if not body else "text"}],
            "lang": "en", "ref_id": _safe_name(filename), "note": note}


def _from_docx(filename: str, blob: bytes) -> dict:
    slides, title = [], Path(filename).stem
    try:
        from doc_studio import like
        got = like.learn(blob, filename)
        outline = got.get("outline") or []
        heading = ""
        for i, sec in enumerate(outline[:24], 1):
            if not isinstance(sec, dict):
                continue
            heading = str(sec.get("heading") or "")
            bits = [heading]
            for sl in sec.get("slots") or []:
                if isinstance(sl, dict):
                    bits.extend(str(x) for x in (sl.get("old_lines") or [])[:4])
                    if sl.get("old"):
                        bits.append(str(sl["old"]))
            text = " ".join(b for b in bits if b).strip()
            if not text:
                continue
            slides.append({"n": i, "title": (heading or text)[:120], "elements": [
                {"kind": "text", "box": [80, 80, 1600, 80], "text": text[:800], "size": 20}],
                "archetype": "text"})
        title = got.get("name") or heading or title
    except Exception:
        slides = []
    if not slides:
        try:
            lines, _ = _paper_text(filename, blob)
        except Exception:
            lines = []
        for i, ln in enumerate(lines[:24], 1):
            slides.append({"n": i, "title": ln[:120], "elements": [
                {"kind": "text", "box": [80, 80, 1600, 80], "text": ln[:800], "size": 20}],
                "archetype": "text"})
        title = (lines[0] if lines else title)
    if not slides:
        slides = [{"n": 1, "title": title, "elements": [
            {"kind": "text", "box": [80, 80, 1600, 80], "text": title, "size": 22}]}]
    return {"slides": slides, "lang": "en", "ref_id": _safe_name(filename)}


def _from_xlsx(filename: str, blob: bytes) -> dict:
    import io
    slides = []
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
        for i, ws in enumerate(wb.worksheets[:12], 1):
            cols = [str(c.value or f"c{j}") for j, c in enumerate((next(ws.iter_rows(max_row=1), ()) or []), 1)]
            slides.append({"n": i, "title": ws.title, "elements": [
                {"kind": "table", "box": [80, 160, 1760, 800], "text": "", "title": ws.title},
                {"kind": "text", "box": [80, 80, 1760, 60], "text": ws.title + " " + " ".join(cols[:8]),
                 "size": 18}], "archetype": "table"})
        wb.close()
    except Exception:
        slides = [{"n": 1, "title": Path(filename).stem, "elements": [
            {"kind": "table", "box": [80, 160, 1760, 800], "text": "", "title": Path(filename).stem}]}]
    return {"slides": slides, "lang": "en", "ref_id": _safe_name(filename)}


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
