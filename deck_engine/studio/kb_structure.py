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
provider is gemini or the shim with GEMINI_API_KEY; otherwise text-only. Nothing of this is a bridge:
Gemini is never reached from ascend.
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

KEEP_SLOT = ("role", "box", "chars", "size", "color", "align", "kind", "n", "type", "chart", "cols", "rows")
KEEP_CHART = ("kind", "points")
KEEP_LABEL = ("function", "archetype", "quality", "counts")
KIND = "deck-engine/structure-v1"
GATE = "kb_pack.leaks"
FORBIDDEN = ("instruction", "words", "text", "filename", "path", "item", "set", "page", "src", "title", "message")


class StructureError(ValueError):
    """Not a gated structure export, or one that still holds words."""


def via(name: str = "auto") -> str:
    """ascend | gemini | off. auto never picks gemini on the plaza."""
    n = (name or "auto").strip().lower()
    if n in ("off", "text", "none"):
        return "off"
    dest, which = provider.destination(), provider.which()
    if n == "gemini":
        if dest == "ascend" or which == "ascend":
            return "off"            # company path: never Gemini
        if os.environ.get("GEMINI_API_KEY") and which in ("gemini", "shim"):
            return "gemini"
        return "off"
    if n == "ascend":
        return "ascend" if (which == "ascend" or dest == "ascend") and provider._ascend_key_name() else "off"
    # auto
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


def _slots_from_boxes(boxes: list) -> list[dict]:
    """Canvas boxes without their words: role, box, chart kind/points, table counts."""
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
        ch = b.get("chart")
        if isinstance(ch, dict):
            row["role"] = "chart"
            pts = ch.get("points")
            if pts is None:
                cats = ch.get("categories") or []
                pts = len(cats) if isinstance(cats, list) else 4
            row["chart"] = {"kind": (ch.get("kind") or "column"), "points": int(pts or 4)}
        elif b.get("table") or b.get("role") == "table":
            t = b.get("table") if isinstance(b.get("table"), dict) else {}
            cols = t.get("columns") or t.get("cols")
            rows_ = t.get("rows")
            row["role"] = "table"
            row["cols"] = len(cols) if isinstance(cols, list) else int(t.get("cols") or b.get("cols") or 3)
            row["n"] = len(rows_) if isinstance(rows_, list) else int(t.get("n") or b.get("n") or 3)
        elif b.get("image"):
            row["role"] = "pic"
        else:
            row["role"] = str(b.get("role") or "body")[:24]
            if b.get("size") not in ("", None):
                try:
                    row["size"] = float(b["size"])
                except (TypeError, ValueError):
                    pass
            n = b.get("n")
            if n not in ("", None):
                try:
                    row["n"] = int(n)
                except (TypeError, ValueError):
                    pass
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


def _native(slots: list[dict], labels: dict, i: int) -> dict:
    """A dense native slide from slots only: no model. Neutral example content."""
    blocks = []
    for j, sl in enumerate(slots[:8]):
        role = str(sl.get("role") or sl.get("kind") or "body")
        n = int(sl.get("n") or sl.get("rows") or 3)
        if sl.get("chart") or role in ("chart", "series"):
            ch = sl.get("chart") or {}
            kind = ch.get("kind") or "column"
            pts = int(ch.get("points") or 4)
            blocks.append({"type": "chart", "chart": kind if kind in ("column", "hbar", "line", "donut") else "column",
                           "title": f"Series {j + 1}", "categories": [f"C{k + 1}" for k in range(pts)],
                           "values": [12 + k * 3 for k in range(pts)], "unit": ""})
        elif role in ("table",) or sl.get("cols"):
            cols = int(sl.get("cols") or 3)
            blocks.append({"type": "table", "columns": [{"key": f"k{c}", "label": f"Col {c + 1}"} for c in range(min(cols, 6))],
                           "rows": [{f"k{c}": f"v{r}{c}" for c in range(min(cols, 6))} for r in range(min(n, 6))]})
        elif role in ("kpi", "kpis", "figure"):
            blocks.append({"type": "kpis", "items": [{"label": f"KPI {k + 1}", "value": str(20 + k * 5)} for k in range(min(n, 4))]})
        else:
            blocks.append({"type": "cards", "items": [{"title": f"Part {k + 1}", "text": "Example body for this slot."} for k in range(min(max(n, 2), 4))]})
    if not blocks:
        blocks = [{"type": "cards", "items": [{"title": "A", "text": "Example"}, {"title": "B", "text": "Example"}]}]
    arch = str((labels or {}).get("archetype") or "content")
    return {"layout": "stack" if i % 2 == 0 else "panels", "title": f"Structure {arch} {i + 1}",
            "subtitle": "neutral example", "message": "Counts and roles kept, words new.",
            "blocks": blocks, "source": "structure-only"}


REDRAW = """Write ONE native deck-engine slide from this structure-only card. No original words.
Slots (roles, boxes as fractions, counts, colours): {slots}
Labels: {labels}
Use the engine's blocks (cards, table, chart, kpis, diagram). Neutral example content, round figures.
No names of people, customers, sites, products. No canvas. Language: English.
JSON only: {{"slide": {{"layout": "stack|panels", "title": "", "subtitle": "", "message": "", "blocks": []}}, "moment": "", "when": "", "relation": "", "pattern": "", "keywords": ""}}"""


def redraw_page(row: dict, ask) -> dict | None:
    try:
        got = ask(REDRAW.format(slots=json.dumps(row["slots"], ensure_ascii=False)[:4000],
                                labels=json.dumps(row["labels"], ensure_ascii=False)[:800]), "slide")
        sl = got.get("slide") if isinstance(got, dict) else None
        if not isinstance(sl, dict) or not sl.get("blocks"):
            return None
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
            if not sl:
                sl = _native(p["slots"], p.get("labels") or {}, i)
            hits = kb_pack.leaks(json.dumps(sl, ensure_ascii=False), deny, drx)
            if hits:
                sl = _native(p["slots"], p.get("labels") or {}, i)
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
