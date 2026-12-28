"""Structure-only KB conversion: geometry, roles, counts, colours, type, relations. No words.

Two steps, so lower-quality and canvas pages can leave the NAS without pictures, and a connected
machine can redraw them with Gemini. Step (b) refuses anything that was not gated by step (a).

    python -m deck_engine.studio.kb_structure export --kb /kb --out structure.json [--min-quality 1] [--retry-weak STATE]
    python -m deck_engine.studio.kb_structure redraw --in structure.json --out /state [--via gemini]
    python -m deck_engine.studio.kb_structure run    --kb /kb --out /state [--via auto]   # both, on one machine

export reads p*.json slots, editable canvas pages, cards at quality >= --min-quality (default 1, so
quality 3 / 2 / 1 pages are included; kb_polish already covered quality >= 4), and optional weak
polished rows to retry. It drops instruction text, file names and words, runs the kb_pack leak gate,
dedupes near-identical layouts, and writes one gated JSON file.

redraw reads that file, checks kind + gated + sha256 + a second leak pass, then writes templates.sqlite
in the polished format kb_fill already reads. --via auto: ascend on the plaza; gemini only when the
provider is gemini, the shim with GEMINI_API_KEY, or a custom endpoint that is up; otherwise text-only.
`--via gemini` with no usable model stops (no silent fallbacks). Every stored template is engine-checked
and a failing page is not stored as done at quality 4. Nothing of this is a bridge: Gemini is never
reached from ascend.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

from . import harness, jsonfix, kb_pack, kb_polish, provider

KEEP_SLOT = ("role", "box", "chars", "size", "size_pt", "color", "align", "kind", "n", "type", "chart", "cols", "rows")
KEEP_CHART = ("kind", "points")
KEEP_LABEL = ("function", "archetype", "quality", "counts")
KIND = "deck-engine/structure-v1"
GATE = "kb_pack.leaks"
FORBIDDEN = ("instruction", "words", "text", "filename", "path", "item", "set", "page", "src", "title", "message")
ROLES = ("title", "subtitle", "message", "takeaway", "kicker", "source",
         "text", "shape", "picture", "pic", "image", "group", "line", "panel",
         "header", "kpi", "kpis", "label", "body", "chart", "table", "cards",
         "figure", "series")


class StructureError(ValueError):
    """Not a gated structure export, or one that still holds words."""


def via(name: str = "auto") -> str:
    """ascend | gemini | custom | off.

    auto never picks a custom / OpenAI-compatible URL (that would silently send
    company pages to whatever endpoint is configured). custom and gemini only
    when the caller names them (`--via custom` / `--via gemini`).
    """
    n = (name or "auto").strip().lower()
    if n in ("off", "text", "none"):
        return "off"
    dest, which = provider.destination(), provider.which()
    if n in ("custom", "openai"):
        return "custom" if which == "custom" and provider.available() else "off"
    if n == "gemini":
        if dest == "ascend" or which == "ascend":
            return "off"            # company path: never Gemini
        if which == "gemini" or (which == "shim" and os.environ.get("GEMINI_API_KEY")):
            return "gemini"
        if which == "custom" and provider.available():
            return "custom"         # the person named gemini and their provider is that URL
        if os.environ.get("GEMINI_API_KEY") and which in ("gemini", "shim"):
            return "gemini"
        return "off"
    if n == "ascend":
        return "ascend" if (which == "ascend" or dest == "ascend") and provider._ascend_key_name() else "off"
    # auto: plaza, or the named gemini provider; never an arbitrary custom URL
    if which == "ascend" or dest == "ascend":
        return "ascend" if provider._ascend_key_name() else "off"
    if which == "gemini" or (which == "shim" and os.environ.get("GEMINI_API_KEY")):
        return "gemini"
    return "off"


def _slots(spec: dict) -> list[dict]:
    out = []
    for sl in spec.get("slots") or []:
        if not isinstance(sl, dict):
            continue
        row = {k: sl[k] for k in KEEP_SLOT if k in sl and sl[k] not in ("", None)}
        if "role" in row:
            row["role"] = _role(row["role"])
        if row.get("size") not in ("", None) and "size_pt" not in row:
            row["size_pt"] = row["size"]
        if sl.get("chart") and isinstance(sl["chart"], dict):
            ch = sl["chart"]
            pts = ch.get("points")
            if pts is None:
                cats = ch.get("categories") or []
                pts = len(cats) if isinstance(cats, list) else None
            row["chart"] = {k: ch.get(k) for k in KEEP_CHART if ch.get(k) is not None}
            if pts is not None:
                row["chart"]["points"] = int(pts)
        for k in FORBIDDEN:
            row.pop(k, None)
        if row:
            out.append(row)
    return out


def _role(raw) -> str:
    r = str(raw or "body")[:24]
    return r if r in ROLES else "body"


def _size_pt(b: dict) -> float | None:
    for k in ("size_pt", "size"):
        if b.get(k) not in ("", None):
            try:
                return float(b[k])
            except (TypeError, ValueError):
                pass
    return None


def _slots_from_boxes(boxes: list) -> list[dict]:
    """Canvas boxes without their words: role, box, nested block kind, size_pt, chart/table counts."""
    out = []
    for b in boxes or []:
        if not isinstance(b, dict):
            continue
        row: dict = {}
        try:
            box = [round(float(b[k]), 4) for k in ("x", "y", "w", "h")]
            if all(0 <= v <= 1.5 for v in box) and box[2] > 0 and box[3] > 0:
                row["box"] = box
        except (TypeError, ValueError, KeyError):
            pass
        nested = b.get("block") if isinstance(b.get("block"), dict) else None
        ch = b.get("chart") if isinstance(b.get("chart"), dict) else (nested.get("chart") if nested and isinstance(nested.get("chart"), dict) else None)
        kind = nested.get("type") if nested else ""
        if nested and nested.get("type") == "chart" or isinstance(ch, dict) or (nested and isinstance(nested.get("chart"), str)):
            row["role"] = "chart"
            if isinstance(nested, dict) and isinstance(nested.get("chart"), str):
                pts = nested.get("categories") or []
                row["chart"] = {"kind": nested.get("chart") or "column",
                                "points": len(pts) if isinstance(pts, list) else 4}
            else:
                ch = ch if isinstance(ch, dict) else {}
                pts = ch.get("points")
                if pts is None:
                    cats = ch.get("categories") or []
                    pts = len(cats) if isinstance(cats, list) else 4
                row["chart"] = {"kind": (ch.get("kind") or ch.get("chart") or "column"), "points": int(pts or 4)}
        elif nested and nested.get("type") == "table" or b.get("table") or b.get("role") == "table":
            t = nested if nested and nested.get("type") == "table" else (b.get("table") if isinstance(b.get("table"), dict) else {})
            cols = t.get("columns") or t.get("cols")
            rows_ = t.get("rows")
            row["role"] = "table"
            row["cols"] = len(cols) if isinstance(cols, list) else int(t.get("cols") or b.get("cols") or 3)
            row["n"] = len(rows_) if isinstance(rows_, list) else int(t.get("n") or b.get("n") or 3)
        elif nested and nested.get("type") in ("kpis", "kpi"):
            items = nested.get("items") or []
            row["role"] = "kpi"
            row["n"] = len(items) if isinstance(items, list) else 3
        elif nested and nested.get("type"):
            row["role"] = _role(nested.get("type"))
            items = nested.get("items") or []
            if isinstance(items, list) and items:
                row["n"] = len(items)
        elif b.get("image"):
            row["role"] = "pic"
        else:
            row["role"] = _role(b.get("role") or "body")
            n = b.get("n")
            if n not in ("", None):
                try:
                    row["n"] = int(n)
                except (TypeError, ValueError):
                    pass
        pt = _size_pt(b)
        if pt is not None:
            row["size_pt"] = pt
        for k in FORBIDDEN:
            row.pop(k, None)
        if row:
            out.append(row)
    return out


def _slots_from_native(slide: dict) -> list[dict]:
    """Block kinds and counts from a weak polished slide, no titles or figures."""
    out = []
    for b in slide.get("blocks") or []:
        if not isinstance(b, dict):
            continue
        t = str(b.get("type") or "body")
        if t == "chart":
            cats = b.get("categories") or []
            out.append({"role": "chart", "chart": {"kind": b.get("chart") or "column",
                                                   "points": len(cats) if isinstance(cats, list) else 4}})
        elif t == "table":
            cols = b.get("columns") or []
            rows_ = b.get("rows") or []
            out.append({"role": "table", "cols": len(cols) if isinstance(cols, list) else 3,
                        "n": len(rows_) if isinstance(rows_, list) else 3})
        elif t in ("kpis", "kpi"):
            items = b.get("items") or []
            out.append({"role": "kpi", "n": len(items) if isinstance(items, list) else 3})
        else:
            items = b.get("items") or b.get("points") or b.get("steps") or []
            out.append({"role": t, "n": len(items) if isinstance(items, list) and items else 3})
    return out


def _labels(spec: dict) -> dict:
    lab = spec.get("labels") or {}
    return {k: lab[k] for k in KEEP_LABEL if k in lab and lab[k] not in ("", None, [])}


def fingerprint(slots: list[dict], labels: dict) -> str:
    body = json.dumps({"slots": slots, "labels": labels, "n": len(slots)}, sort_keys=True, default=str)
    return hashlib.sha256(body.encode()).hexdigest()[:16]


def _qualities(kb: Path) -> dict[str, int]:
    f = kb / "cards.sqlite"
    if not f.is_file():
        return {}
    c = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
    out: dict[str, int] = {}
    try:
        for i, q in c.execute("SELECT id, quality FROM cards WHERE quality IS NOT NULL"):
            try:
                n = int(q)
            except (TypeError, ValueError):
                continue
            i = str(i or "")
            out[i] = n
            if i.startswith("local/"):
                out[i.split("/", 1)[1]] = n
    except sqlite3.Error:
        pass
    c.close()
    return out


def _page_quality(spec: dict, labels: dict, quals: dict[str, int], *keys: str) -> int | None:
    for k in keys:
        if k and k in quals:
            return quals[k]
    q = labels.get("quality")
    if q is None:
        q = (spec.get("score") or {}).get("total")
    if q is None:
        return None
    try:
        return int(q)
    except (TypeError, ValueError):
        return None


def sources(kb: Path, min_quality: int = 1, retry_weak: Path | None = None) -> tuple[list[dict], dict]:
    """Pages from extract slots, editable canvas, and optional weak polished rows. Skips .text.json."""
    dropped = {"leak": 0, "dup": 0, "empty": 0, "quality": 0}
    quals = _qualities(kb)
    raw: list[dict] = []
    for f in sorted(kb.glob("*/*/p*.json")):
        if f.name.endswith(".text.json"):
            continue
        try:
            spec = json.loads(f.read_text("utf-8"))
        except (OSError, ValueError):
            continue
        slots, labels = _slots(spec), _labels(spec)
        if not slots:
            dropped["empty"] += 1
            continue
        key = f"{f.parent.parent.name}/{f.parent.name}/{f.stem}"
        q = _page_quality(spec, labels, quals, key, "local/" + key)
        if q is not None and q < min_quality:
            dropped["quality"] += 1
            continue
        if q is not None:
            labels = {**labels, "quality": q}
        raw.append({"slots": slots, "labels": labels, "layout": spec.get("layout") or "", "origin": "extract"})
    ed = kb / "editable.sqlite"
    if ed.is_file():
        c = sqlite3.connect(f"file:{ed}?mode=ro", uri=True)
        try:
            rows = c.execute("SELECT ref, spec, layout FROM editable WHERE status='done' AND spec IS NOT NULL").fetchall()
        except sqlite3.Error:
            rows = []
        c.close()
        for ref, sp, layout in rows:
            try:
                spec = json.loads(sp)
            except (TypeError, ValueError):
                continue
            slides = spec.get("slides") if isinstance(spec, dict) else None
            slide = slides[0] if isinstance(slides, list) and slides else spec if isinstance(spec, dict) else {}
            if not isinstance(slide, dict):
                continue
            slots = _slots_from_boxes(slide.get("boxes") or [])
            if not slots:
                dropped["empty"] += 1
                continue
            q = _page_quality({}, {}, quals, str(ref or ""), str(ref or "").replace("local/", "", 1))
            if q is not None and q < min_quality:
                dropped["quality"] += 1
                continue
            labels = {"quality": q} if q is not None else {}
            raw.append({"slots": slots, "labels": labels, "layout": layout or slide.get("layout") or "canvas",
                        "origin": "canvas"})
    if retry_weak:
        st = retry_weak / "templates.sqlite" if retry_weak.is_dir() else retry_weak
        if st.is_file():
            c = sqlite3.connect(f"file:{st}?mode=ro", uri=True)
            try:
                weak = c.execute("SELECT slide FROM polished WHERE status='weak' AND slide IS NOT NULL").fetchall()
            except sqlite3.Error:
                weak = []
            c.close()
            for (sl,) in weak:
                try:
                    slide = json.loads(sl)
                except (TypeError, ValueError):
                    continue
                slots = _slots_from_native(slide) if isinstance(slide, dict) else []
                if not slots:
                    dropped["empty"] += 1
                    continue
                raw.append({"slots": slots, "labels": {}, "layout": (slide or {}).get("layout") or "",
                            "origin": "weak"})
    return raw, dropped


def leak_ok(row: dict, deny: set[str], drx) -> list[str]:
    scan = json.dumps({"slots": row["slots"], "labels": row["labels"]}, ensure_ascii=False)
    return kb_pack.leaks(scan, deny, drx)


def _keep(raw: list[dict], deny: set[str], drx, dropped: dict) -> list[dict]:
    seen, kept = {}, []
    for p in raw:
        fp = fingerprint(p["slots"], p["labels"])
        if fp in seen:
            dropped["dup"] += 1
            continue
        hits = leak_ok(p, deny, drx)
        if hits:
            dropped["leak"] += 1
            continue
        seen[fp] = True
        kept.append({**p, "fp": fp})
    return kept


def _slot_block(sl: dict, j: int) -> dict:
    role = str(sl.get("role") or sl.get("kind") or "body")
    n = int(sl.get("n") or sl.get("rows") or 3)
    if sl.get("chart") or role in ("chart", "series"):
        ch = sl.get("chart") or {}
        kind = ch.get("kind") if isinstance(ch, dict) else None
        kind = kind or "column"
        pts = int((ch.get("points") if isinstance(ch, dict) else None) or 4)
        return {"type": "chart", "chart": kind if kind in ("column", "hbar", "line", "donut") else "column",
                "title": f"Series {j + 1}", "categories": [f"C{k + 1}" for k in range(pts)],
                "values": [12 + k * 3 for k in range(pts)], "unit": ""}
    if role in ("table",) or sl.get("cols"):
        cols = int(sl.get("cols") or 3)
        return {"type": "table", "columns": [{"key": f"k{c}", "label": f"Col {c + 1}"} for c in range(min(cols, 6))],
                "rows": [{f"k{c}": f"v{r}{c}" for c in range(min(cols, 6))} for r in range(min(n, 6))]}
    if role in ("kpi", "kpis", "figure"):
        return {"type": "kpis", "items": [{"label": f"KPI {k + 1}", "value": str(20 + k * 5)} for k in range(min(n, 4))]}
    return {"type": "cards", "items": [{"title": f"Part {k + 1}", "text": "Example body for this slot."}
                                       for k in range(min(max(n, 2), 4))]}


def _xywh(box) -> dict | None:
    try:
        x, y, a, b = (float(v) for v in box[:4])
    except (TypeError, ValueError, IndexError):
        return None
    if a > x and b > y and (a - x) >= 0.03 and (b - y) >= 0.03 and x + a > 1.05:
        x, y, a, b = x, y, a - x, b - y
    if not (-0.05 <= x <= 1.05 and -0.05 <= y <= 1.05 and 0.03 <= a <= 1.05 and 0.03 <= b <= 1.05):
        return None
    return {"x": round(x, 4), "y": round(y, 4), "w": round(a, 4), "h": round(b, 4)}


def _native(slots: list[dict], labels: dict, i: int) -> dict:
    """A dense native slide from slots only: no model. Keeps slot geometry when the boxes validate."""
    blocks, boxes = [], []
    for j, sl in enumerate(slots[:8]):
        blk = _slot_block(sl, j)
        blocks.append(blk)
        geom = _xywh(sl["box"]) if isinstance(sl.get("box"), (list, tuple)) else None
        if geom:
            role = _role(sl.get("role"))
            pt = _size_pt(sl)
            if role in ("title", "subtitle", "message", "takeaway", "kicker", "source"):
                boxes.append({**geom, "role": role, "text": f"Example {role}", "size": pt or 18})
            else:
                boxes.append({**geom, "block": blk, **({"size": pt} if pt else {})})
    if not blocks:
        blocks = [{"type": "cards", "items": [{"title": "A", "text": "Example"}, {"title": "B", "text": "Example"}]}]
    if boxes:
        from . import craft
        boxes = craft.mend(boxes, {"blocks": blocks})
    arch = str((labels or {}).get("archetype") or "content")
    canvas = {"layout": "canvas", "title": f"Structure {arch} {i + 1}",
              "subtitle": "neutral example", "message": "Counts and roles kept, words new.",
              "boxes": boxes, "source": "structure-only"}
    if boxes and _slide_ok(canvas):
        return canvas
    return {"layout": "stack" if i % 2 == 0 else "panels", "title": f"Structure {arch} {i + 1}",
            "subtitle": "neutral example", "message": "Counts and roles kept, words new.",
            "blocks": blocks, "source": "structure-only"}


def _schema_told() -> str:
    from .. import blocks, charts, layouts
    lays = tuple(x for x in layouts.CONTENT if x in ("stack", "panels", "columns", "split", "grid")) + ("canvas",)
    return (f"layout: one of {lays}. Keep the slot x,y,w,h as canvas boxes. blocks[].type: one of {blocks.TYPES}. "
            f'A chart block has "chart" as a STRING kind {charts.KINDS[:8]}..., plus categories and values or series. '
            "Never an object, never chart_type, never data. "
            "cards items: {title, text} (not body). table: columns [{key, label}], rows [{key: value}]. "
            "kpis items: {label, value}.")


REDRAW = """Write ONE native deck-engine slide from this structure-only card. No original words.
Engine schema (schema.validate): {schema}
Slots (roles, boxes as fractions, counts, colours, size_pt): {slots}
Labels: {labels}
Keep every slot's x,y,w,h as a canvas box. Put example content in those boxes. Do not restack into panels.
Use the engine's blocks (cards, table, chart, kpis, diagram). Neutral example content, round figures.
No names of people, customers, sites, products. Language: English.
JSON only: {{"slide": {{"layout": "canvas", "title": "", "subtitle": "", "message": "", "boxes": [{{"role": "", "x": 0, "y": 0, "w": 0, "h": 0}}], "blocks": []}}, "moment": "", "when": "", "relation": "", "pattern": "", "keywords": ""}}"""


def _coerce_block(b: dict) -> dict:
    ch = b.get("chart")
    if isinstance(ch, dict):
        b["chart"] = ch.get("kind") or ch.get("chart") or "column"
        if "categories" in ch and "categories" not in b:
            b["categories"] = ch["categories"]
        if "values" in ch and "values" not in b:
            b["values"] = ch["values"]
        if "series" in ch and "series" not in b:
            b["series"] = ch["series"]
    if b.get("chart_type") and not isinstance(b.get("chart"), str):
        b["chart"] = b.pop("chart_type")
    b.pop("data", None)
    if b.get("type") == "cards":
        b["items"] = [dict(it) if isinstance(it, dict) else it for it in (b.get("items") or [])]
        for it in b["items"]:
            if isinstance(it, dict) and "body" in it and "text" not in it:
                it["text"] = it.pop("body")
    return b


def _coerce_slide(sl: dict) -> dict:
    """Common model mistakes: chart as object, cards.body, chart_type/data."""
    sl = dict(sl)
    sl["blocks"] = [dict(b) if isinstance(b, dict) else b for b in (sl.get("blocks") or [])]
    for b in sl["blocks"]:
        if isinstance(b, dict):
            _coerce_block(b)
    boxes = sl.get("boxes")
    if isinstance(boxes, list):
        sl["boxes"] = [dict(bx) if isinstance(bx, dict) else bx for bx in boxes]
        for bx in sl["boxes"]:
            if isinstance(bx, dict) and isinstance(bx.get("block"), dict):
                bx["block"] = _coerce_block(dict(bx["block"]))
    return sl


def _onto_slots(sl: dict, row: dict, i: int = 0) -> dict:
    """Keep source slot geometry as a canvas; overlay the model's words and blocks onto those boxes."""
    native = _native(row.get("slots") or [], row.get("labels") or {}, i)
    if native.get("layout") != "canvas" or not native.get("boxes"):
        return sl
    out = {**native, "boxes": [dict(b) for b in native["boxes"]]}
    for k in ("title", "subtitle", "message", "takeaway"):
        if sl.get(k):
            out[k] = str(sl[k])[:120]
    for b in out["boxes"]:
        role = b.get("role")
        if role in ("title", "subtitle", "message", "takeaway") and out.get(role):
            b["text"] = out[role]
    mblocks = [_coerce_block(dict(b)) for b in (sl.get("blocks") or []) if isinstance(b, dict)]
    mboxes = [b for b in (sl.get("boxes") or []) if isinstance(b, dict)]
    mcontent = []
    for mb in mboxes:
        if isinstance(mb.get("block"), dict):
            mcontent.append(_coerce_block(dict(mb["block"])))
        elif mb.get("type") in ("chart", "table", "cards", "kpis", "kpi"):
            mcontent.append(_coerce_block(dict(mb)))
    if not mcontent:
        mcontent = mblocks
    ci = 0
    for b in out["boxes"]:
        keep = b.get("block") if isinstance(b.get("block"), dict) else None
        if not keep:
            continue
        if ci >= len(mcontent):
            break
        src = mcontent[ci]
        ci += 1
        if src.get("type") and keep.get("type") and src["type"] != keep["type"]:
            continue
        merged = {**keep, **{k: v for k, v in src.items() if k != "type" and v not in ("", None, [], {})}}
        merged["type"] = keep.get("type") or src.get("type")
        trial = {**out, "boxes": [{**b, "block": merged} if bx is b else bx for bx in out["boxes"]]}
        b["block"] = merged if _slide_ok(trial) else keep
    out["layout"] = "canvas"
    from . import craft
    out["boxes"] = craft.mend(out.get("boxes") or [], out)
    return out


def _render_ok(sl: dict) -> bool:
    """Engine check: schema plus a preview. No Chrome -> schema only (True after _slide_ok)."""
    if not _slide_ok(sl):
        return False
    spec = {"kind": "deck", "meta": {"title": "x", "lang": "en"}, "style": {"pack": "hw-report"}, "slides": [sl]}
    try:
        from .. import engine
        out = engine.preview(spec, shots=[0], width=480)
    except RuntimeError as e:
        if "no Chrome" in str(e) or "Playwright" in str(e) or "Chromium" in str(e):
            return True
        return False
    except Exception:
        return False
    rep = out.get("report") if isinstance(out, dict) else None
    if not isinstance(rep, dict):
        return False
    return int(rep.get("fails") or 0) == 0


def _slide_ok(sl: dict) -> bool:
    if not isinstance(sl, dict):
        return False
    if sl.get("layout") == "canvas":
        if not sl.get("boxes"):
            return False
    elif not sl.get("blocks"):
        return False
    from .. import schema
    spec = {"kind": "deck", "meta": {"title": "x", "lang": "en"}, "style": {"pack": "hw-report"}, "slides": [sl]}
    return not schema.validate(spec)


def redraw_page(row: dict, ask) -> dict | None:
    try:
        got = ask(REDRAW.format(schema=_schema_told(),
                                slots=json.dumps(row["slots"], ensure_ascii=False)[:4000],
                                labels=json.dumps(row["labels"], ensure_ascii=False)[:800]), "slide")
        sl = got.get("slide") if isinstance(got, dict) else None
        if not isinstance(sl, dict):
            return None
        sl = _onto_slots(_coerce_slide(sl), row, 0)
        if not _slide_ok(sl):
            return None
        got = {**got, "slide": sl}
        return got
    except Exception:                # noqa: BLE001
        return None


def _page_body(p: dict) -> dict:
    return {"fp": p["fp"], "slots": p["slots"], "labels": p["labels"],
            "layout": p.get("layout") or "", "origin": p.get("origin") or ""}


def _digest(pages: list[dict]) -> str:
    payload = json.dumps(pages, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def dump_export(kept: list[dict], deny_n: int) -> dict:
    pages = [_page_body(p) for p in kept]
    return {"kind": KIND, "version": 1, "gated": True, "gate": GATE, "deny_terms": deny_n,
            "sha256": _digest(pages), "count": len(pages), "pages": pages}


def load_export(path: Path) -> dict:
    """Refuse a file that was not written and leak-gated by export()."""
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError) as e:
        raise StructureError(f"not a gated structure export: {e}") from e
    if not isinstance(data, dict):
        raise StructureError("not a gated structure export from kb_structure export")
    if data.get("kind") != KIND or data.get("version") != 1 or data.get("gated") is not True:
        raise StructureError("not a gated structure export from kb_structure export")
    if data.get("gate") != GATE:
        raise StructureError("structure file was not leak-gated")
    pages = data.get("pages")
    if not isinstance(pages, list):
        raise StructureError("structure file has no pages list")
    if _digest(pages) != data.get("sha256"):
        raise StructureError("structure file hash mismatch: not the gated export")
    deny = set(kb_pack.SENSITIVE)
    drx = kb_pack._deny_rx(deny)
    for p in pages:
        if not isinstance(p, dict) or not isinstance(p.get("slots"), list):
            raise StructureError("structure page is not gated slots")
        if _holds_words(p):
            raise StructureError("structure page still holds words")
        hits = kb_pack.leaks(json.dumps(p, ensure_ascii=False), deny, drx)
        if hits:
            raise StructureError("structure page fails the leak gate")
    return data


def _holds_words(obj) -> bool:
    if isinstance(obj, dict):
        if any(k in FORBIDDEN for k in obj):
            return True
        return any(_holds_words(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_holds_words(x) for x in obj)
    return False


def export(kb: Path, out: Path, deny_file: Path | None = None, min_quality: int = 1,
           retry_weak: Path | None = None, log=print) -> dict:
    """(a) De-identified, leak-gated structure file for the NAS. No pictures, no words."""
    out.parent.mkdir(parents=True, exist_ok=True)
    deny = kb_pack.deny_terms(kb, deny_file, None)
    drx = kb_pack._deny_rx(deny)
    raw, dropped = sources(kb, min_quality, retry_weak)
    kept = _keep(raw, deny, drx, dropped)
    data = dump_export(kept, len(deny))
    out.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    log(f"{data['count']} unique layouts of {len(raw)} pages; dropped {dropped}; wrote {out}")
    return {"ok": True, "pages_seen": len(raw), "unique": data["count"], "dropped": dropped,
            "out": str(out), "min_quality": min_quality}


def _ask(how: str):
    if how == "off" or not provider.available():
        return None

    def ask(prompt, need):
        text, _u = provider.complete("studio", [{"role": "user", "content": prompt}], max_tokens=2500)
        return jsonfix.json_from(text)
    ask.route = how
    return ask


def _write_polished(db, ref: str, sl: dict, meta: dict, labels: dict, layout: str):
    db.execute(
        "INSERT OR REPLACE INTO polished(ref,status,slide,moment,doc_types,when_to_use,relation,needs,pattern,keywords,look,rounds,source,level,quality,note,at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (ref, "done", json.dumps(sl, ensure_ascii=False),
         str(meta.get("moment") or (labels or {}).get("function") or "body")[:40],
         json.dumps([]), str(meta.get("when") or "")[:200], str(meta.get("relation") or "")[:80],
         json.dumps([]), str(meta.get("pattern") or layout)[:120],
         str(meta.get("keywords") or "structure layout counts")[:200],
         0, 0, "structure", "struct", 4, "structure-only", time.strftime("%Y-%m-%dT%H:%M:%S")))
    db.commit()


def redraw(src: Path, out: Path, via_name: str = "auto", budget: float = 0, log=print) -> dict:
    """(b) Redraw a gated export into polished templates. Refuses any other input."""
    t0 = time.time()
    data = load_export(src)
    pages = data["pages"]
    out.mkdir(parents=True, exist_ok=True)
    how = via(via_name)
    if (via_name or "").strip().lower() == "gemini" and how == "off":
        raise StructureError(
            "no usable Gemini model (--via gemini). Set DECK_STUDIO_PROVIDER=gemini with GEMINI_API_KEY, "
            "or a custom endpoint with DECK_STUDIO_LLM_BASE_URL and a model; otherwise drop --via gemini")
    log(f"{len(pages)} gated pages; via={how}")
    db = kb_polish.db(out)
    done = {r[0] for r in db.execute("SELECT ref FROM polished WHERE status = 'done'").fetchall()}
    n_new, n_skip, n_model, n_fail = 0, 0, 0, 0
    ask = _ask(how)
    deny = set(kb_pack.SENSITIVE)
    drx = kb_pack._deny_rx(deny)
    run_h = harness.Run("deck", f"kb-structure-{out.resolve()}", root=out, log=log)
    for i, p in enumerate(pages):
        if budget and time.time() - t0 > budget:
            log(f"time budget reached: {n_new} new, {n_skip} already")
            break
        ref = f"struct/{p.get('fp') or fingerprint(p['slots'], p.get('labels') or {})}"
        if ref in done:
            n_skip += 1
            continue

        def one(p=p, i=i, ref=ref):
            got = redraw_page(p, ask) if ask else None
            sl = (got or {}).get("slide") if got else None
            if not sl or not _slide_ok(sl):
                sl = _native(p["slots"], p.get("labels") or {}, i)
                got = None
            hits = kb_pack.leaks(json.dumps(sl, ensure_ascii=False), deny, drx)
            if hits or not _slide_ok(sl):
                sl = _native(p["slots"], p.get("labels") or {}, i)
                got = None
            if not _slide_ok(sl):
                raise StructureError("fallback slide failed schema.validate")
            if not _render_ok(sl):
                raise StructureError("engine preview failed: not stored as done")
            _write_polished(db, ref, sl, got or {}, p.get("labels") or {}, p.get("layout") or "")
            return sl

        try:
            run_h.step(f"p{i:04d}", one, retries=1, rounds=0)
            n_new += 1
            if ask:
                n_model += 1
        except Exception as e:       # noqa: BLE001  (one page must not stop the run)
            log(f"  {ref} skipped: {type(e).__name__}: {str(e)[:80]}")
            n_fail += 1
    db.close()
    return {"ok": True, "pages_seen": len(pages), "unique": len(pages), "new": n_new, "already": n_skip,
            "model": n_model, "failed": n_fail, "via": how, "out": str(out / "templates.sqlite")}


def run(kb: Path, out: Path, deny_file: Path | None = None, via_name: str = "auto",
        budget: float = 0, log=print, min_quality: int = 1, retry_weak: Path | None = None) -> dict:
    """Both steps on one machine (VPN laptop: via=ascend or off). Writes the gated file next to templates."""
    gate = out / "structure-export.json"
    exp = export(kb, gate, deny_file, min_quality, retry_weak, log)
    red = redraw(gate, out, via_name, budget, log)
    return {**exp, **red, "dropped": exp["dropped"], "pages_seen": exp["pages_seen"],
            "unique": exp["unique"], "export": str(gate)}


# Back-compat name used by tests that call redraw() as the model step
redraw_one = redraw_page


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kb_structure", description=__doc__.split("\n", 1)[0])
    ap.add_argument("cmd", choices=["run", "export", "redraw"])
    ap.add_argument("--kb")
    ap.add_argument("--out")
    ap.add_argument("--in", dest="src", help="gated structure JSON from export")
    ap.add_argument("--deny")
    ap.add_argument("--via", default="auto", help="auto|ascend|gemini|off")
    ap.add_argument("--budget", type=float, default=0)
    ap.add_argument("--min-quality", type=int, default=1,
                    help="include cards at this quality and above (default 1: q3/q2/q1, not only q4)")
    ap.add_argument("--retry-weak", help="templates.sqlite or state dir: retry kb_polish weak rows")
    a = ap.parse_args(argv)
    log = lambda *x: print(time.strftime("%H:%M:%S"), *x, flush=True)        # noqa: E731
    deny = Path(a.deny) if a.deny else None
    weak = Path(a.retry_weak) if a.retry_weak else None
    try:
        if a.cmd == "export":
            if not a.kb or not a.out:
                ap.error("export needs --kb and --out")
            print(json.dumps(export(Path(a.kb), Path(a.out), deny, a.min_quality, weak, log), ensure_ascii=False))
        elif a.cmd == "redraw":
            if not a.src or not a.out:
                ap.error("redraw needs --in and --out")
            print(json.dumps(redraw(Path(a.src), Path(a.out), a.via, a.budget, log), ensure_ascii=False))
        else:
            if not a.kb or not a.out:
                ap.error("run needs --kb and --out")
            print(json.dumps(run(Path(a.kb), Path(a.out), deny, a.via, a.budget, log, a.min_quality, weak),
                             ensure_ascii=False))
    except StructureError as e:
        print(str(e), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
