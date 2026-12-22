"""Archetype labels for KB templates, from slot geometry alone (no model, no words).

The hub's .tpl pages carry an archetype on only about 50 of 1,390, so a pick cannot follow what a slide says.
This reads each page's own slots, counts, art and free boxes and names the page with the archetype words the
page-variety work uses. The label lands in a sidecar pNNN.label.json beside the page JSON, never in the page
JSON itself (a hub sync rewrites that) and never in the repo.

    python -m deck_engine.studio.kb label --dir ~/kb [--force]     label every page, print the histogram
    python -m deck_engine.studio.kb_label stats --dir ~/kb          residue spread, to tune kb_deck.RESIDUE_MAX

NAMES is the contract with kb_deck.pick_score. A page the rules cannot read is "text" (words on a plain page),
and a row of plain equal cards with no connectors is "cards"; both are kept apart from the named ones.
"""
from __future__ import annotations

import json
import os
import statistics
import sys
from collections import Counter
from pathlib import Path

TEXT = ("title", "header", "kpi", "label", "body")
NAMES = ("chart", "table", "process", "timeline", "arch", "hub", "delta", "stairs", "big-number", "statement", "matrix",
         "kpi-dashboard", "photo-split", "cover", "section", "agenda", "closing", "cards", "text")
FUNCTION = {"cover": "cover", "agenda": "agenda", "contents": "agenda", "closing": "closing", "section divider": "section",
            "divider": "section", "table page": "table", "chart page": "chart", "cards": "cards", "text page": "text"}
# hand-cut labels and kb_extract's own archetype words -> NAMES
ALIAS = {"text-page": "text", "table-page": "table", "chart-page": "chart", "layered": "arch", "architecture": "arch",
         "layer": "arch", "connect": "process", "flow": "process", "before-after": "delta", "kpi": "kpi-dashboard",
         "dashboard": "kpi-dashboard", "photo": "photo-split", "picture": "photo-split", "ending": "closing",
         "divider": "section", "contents": "agenda", "title": "cover"}


def canon(word: str) -> str:
    w = (word or "").strip().lower().replace("_", "-")
    if w in NAMES:
        return w
    if w in ALIAS:
        return ALIAS[w]
    for k, v in ALIAS.items():
        if k in w:
            return v
    for k in NAMES:
        if k in w:
            return k
    return ""


def _c(s):
    b = s["box"]
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _rows(items, tol=0.04):
    rows: list[list[dict]] = []
    for s in sorted(items, key=lambda s: _c(s)[1]):
        if rows and abs(_c(s)[1] - statistics.mean(_c(r)[1] for r in rows[-1])) < tol:
            rows[-1].append(s)
        else:
            rows.append([s])
    return rows


def _area(b):
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def label(tpl: dict) -> dict:
    """-> {archetype, confidence high|mid|low, why}."""
    def out(a, conf, why):
        return {"archetype": a, "confidence": conf, "why": why}
    slots = [s for s in tpl.get("slots") or [] if s.get("box") and len(s["box"]) == 4]
    cnt = tpl.get("counts") or {}
    fn = str((tpl.get("labels") or {}).get("function", "")).lower()
    for k, v in FUNCTION.items():
        if fn.startswith(k):
            return out(v, "high", f"function label '{fn}'")
    text = [s for s in slots if s.get("role") in TEXT]
    items = [s for s in text if s["role"] != "title"]
    art = [a["box"] for a in tpl.get("art") or [] if a.get("box")]
    art_share = min(1.0, sum(_area(b) for b in art))
    n = int(tpl.get("n") or 0)
    if cnt.get("table", 0) and cnt.get("table", 0) >= cnt.get("chart", 0):
        return out("table", "high", "has a table slot")
    if cnt.get("chart", 0):
        return out("chart", "high", "has a chart slot")
    biggest = max([float(s.get("size_pt") or 0) for s in text] or [0])
    kpis = [s for s in items if s["role"] == "kpi"]
    if kpis and max(float(s.get("size_pt") or 0) for s in kpis) >= 54 and len(items) <= 8:
        return out("big-number", "mid", f"{len(kpis)} kpi slot at {max(float(s.get('size_pt') or 0) for s in kpis):.0f}pt")
    if len(items) <= 3 and len(text) <= 4:
        if n == 1 and biggest >= 30:
            return out("cover", "mid", "first page, few slots, big title")
        if len(items) <= 1 and biggest >= 36:
            return out("section", "mid", "one big title, almost no other words")
        if biggest >= 30:
            return out("statement", "mid", "a few words set large")
    if art_share >= 0.3:
        side = [b for b in art if _area(b) >= 0.08]
        if side and (all((b[0] + b[2]) / 2 < 0.42 for b in side) or all((b[0] + b[2]) / 2 > 0.58 for b in side)):
            return out("photo-split", "mid", f"art covers {art_share:.0%} on one side")
    if len(kpis) >= 3:
        return out("kpi-dashboard", "mid", f"{len(kpis)} kpi slots")
    if len(items) >= 4:
        # hub: one slot in the middle, the rest round it
        mid = min(items, key=lambda s: (_c(s)[0] - 0.5) ** 2 + (_c(s)[1] - 0.5) ** 2)
        mx, my = _c(mid)
        if abs(mx - 0.5) < 0.12 and abs(my - 0.52) < 0.14:
            ring = [s for s in items if s is not mid and 0.15 < ((_c(s)[0] - mx) ** 2 + (_c(s)[1] - my) ** 2) ** 0.5 < 0.5]
            quads = {(_c(s)[0] > mx, _c(s)[1] > my) for s in ring}
            if len(ring) >= 4 and len(quads) >= 3:
                return out("hub", "mid", f"one slot in the middle, {len(ring)} round it")
    heads = [s for s in items if s["role"] in ("header", "kpi", "label")]
    if len(heads) >= 3:
        byx = sorted(heads, key=lambda s: _c(s)[0])
        steps = sum(1 for a, b in zip(byx, byx[1:]) if _c(b)[0] - _c(a)[0] > 0.03 and _c(a)[1] - _c(b)[1] > 0.03)
        if steps >= 2 and steps >= len(byx) - 2:
            return out("stairs", "mid", "slots climb left to right")
    rows = _rows(items)
    wide_line = [b for b in art if (b[2] - b[0]) >= 0.5 and (b[3] - b[1]) <= 0.04]
    if len(items) >= 4 and wide_line:
        return out("timeline", "mid", "slots hang off a long thin line")
    if len(rows) >= 3 and all(len(r) >= 2 for r in rows[:3]):
        firsts = [min(r, key=lambda s: s["box"][0]) for r in rows]
        if all(f["box"][0] < 0.25 and (f["box"][2] - f["box"][0]) <= 0.22 for f in firsts) and \
                all(max(s["box"][2] for s in r) - min(s["box"][0] for s in r) >= 0.55 for r in rows):
            return out("arch", "mid", f"{len(rows)} bands, a name at the left of each")
    cols = sorted({round(_c(s)[0], 1) for s in heads})
    if len(heads) == 4 and len(rows) == 2 and len(cols) == 2:
        return out("matrix", "mid", "2 by 2 cells")
    if len(kpis) == 2 and cnt.get("label", 0) >= 2 and abs(_c(kpis[0])[1] - _c(kpis[1])[1]) < 0.06:
        return out("delta", "low", "two figures side by side with labels")
    if len(heads) >= 3 and max(len(r) for r in rows) >= 3:
        row = max(rows, key=len)
        xs = sorted(_c(s)[0] for s in row)
        gaps = [b - a for a, b in zip(xs, xs[1:])]
        even = gaps and (statistics.pstdev(gaps) < 0.35 * statistics.mean(gaps))
        links = [b for b in art if (b[2] - b[0]) < 0.12 and (b[3] - b[1]) < 0.12]
        if even and len(links) >= len(row) - 1:
            return out("process", "mid", f"{len(row)} steps in a row with {len(links)} connectors")
        if even:
            return out("cards", "mid", f"{len(row)} equal cards in a row")
    if len(rows) >= 4 and all(len(r) <= 2 for r in rows) and max(s["box"][0] for r in rows for s in r[:1]) < 0.4 and (len(kpis) >= 3 or n <= 3):
        return out("agenda", "low", f"{len(rows)} short rows in one column")
    if len(heads) >= 3 and len(rows) >= 2:
        return out("cards", "low", "grouped slots in a grid")
    return out("text", "low", "no pattern read")


def run(root: Path, force: bool = False, log=print) -> dict:
    """Write pNNN.label.json beside every page that has none (force: redo). Never touches the page JSON."""
    hist: Counter = Counter()
    pages = wrote = 0
    for f in sorted(Path(root).glob("*/*/p*.json")):
        if f.name.endswith((".text.json", ".label.json")):
            continue
        try:
            spec = json.loads(f.read_text("utf-8"))
        except Exception:
            continue
        pages += 1
        side = f.with_name(f.stem + ".label.json")
        if side.is_file() and not force:
            try:
                hist[json.loads(side.read_text("utf-8"))["archetype"]] += 1
                continue
            except Exception:
                pass
        spec = dict(spec, n=spec.get("n") or int(f.stem[1:] or 0))
        lab = label(spec)
        lab["hand"] = spec.get("archetype") or ""
        side.write_text(json.dumps(lab, ensure_ascii=False), "utf-8")
        hist[lab["archetype"]] += 1
        wrote += 1
        if wrote % 200 == 0:
            log(f"  {wrote} labelled")
    return {"pages": pages, "wrote": wrote, "histogram": dict(hist.most_common())}


def stats(root: Path) -> dict:
    """Residue spread over the pages, and how many each threshold would drop."""
    vals = []
    for f in Path(root).glob("*/*/p*.json"):
        if f.name.endswith((".text.json", ".label.json")):
            continue
        try:
            r = json.loads(f.read_text("utf-8")).get("residue")
        except Exception:
            continue
        vals.append(float(r.get("picture_area", 0)) if isinstance(r, dict) else float(r or 0))
    vals.sort()
    q = lambda p: round(vals[min(len(vals) - 1, int(p * len(vals)))], 3) if vals else None  # noqa: E731
    return {"pages": len(vals), "p10": q(0.1), "p50": q(0.5), "p75": q(0.75), "p90": q(0.9), "max": q(0.999),
            "dropped_if_over": {str(t): sum(1 for v in vals if v > t) for t in (0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5)}}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="kb label")
    ap.add_argument("cmd", choices=("label", "stats"))
    ap.add_argument("--dir", default=os.environ.get("DECK_STUDIO_KB_DIR") or str(Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio") / "kb"))
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    r = run(Path(a.dir), a.force) if a.cmd == "label" else stats(Path(a.dir))
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
