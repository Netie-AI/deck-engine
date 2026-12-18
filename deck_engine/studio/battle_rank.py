"""Rank decks, best first, by one combined score (no model).

    python -m deck_engine.studio.battle_rank out/battle-deck out/variants [more folders] -o rank.md

Every deck found under the folders is ranked: a folder holding deck.pptx (with report.json, slides/NN.png or
contact.png, spec.json, battle.json beside it when they exist), and a bare .pptx anywhere, which is rendered
through the learn path (PowerPoint or LibreOffice to pictures, learn.measure for the pixel facts).

Parts (each 0..100 before weights; a part a deck has no data for is left out and the rest are re-weighted):
    governance   report.score from the engine or the studio (a bare .pptx has none)
    dense        the dense checklist share (battle.json, or dense.check over spec.json and report.json); for a deck with
                 neither, a pixel proxy (counts 70%): the share of content pages with coverage >= 0.45 and no blank quarter
    look         mean look distance to the other decks in the ranking (look.py), 0.30 and over counts as full marks:
                 a deck that looks like the others adds nothing to a set
    pages        pages per deck, 12 and over counts as full marks (a deck of 3 pages is thin whatever its score)
Weights: governance 0.30, dense 0.35, look 0.15, pages 0.10 (those present are divided by their sum).
Then penalties on the total: 10 points for a deck with no governance report, 8 points per fail (at most 40) and 0.5 per warn (at most 10).
Output: rank.md (table, best first, one-line reason each) and rank.json (every number).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import tempfile
from pathlib import Path

from . import look

WEIGHTS = {"governance": 0.30, "dense": 0.35, "look": 0.15, "pages": 0.10}
LOOK_FULL = 0.30
PAGES_FULL = 12
FAIL_PENALTY, FAIL_CAP, WARN_PENALTY, WARN_CAP = 8.0, 40.0, 0.5, 10.0
PROXY_COVERAGE, PROXY_EMPTY = 0.45, 0.25
PIXEL_TRUST = 0.7        # the pixel proxy cannot see blocks, sources or fonts: it counts for 70% of a checklist result
UNVERIFIED = 10.0        # a deck with no governance report loses this many points (nobody checked it)


def _json(p: Path):
    try:
        return json.loads(p.read_text("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def find(folders) -> list[dict]:
    """Deck entries under the folders: {"name", "dir", "pptx", "bare"}; a folder with deck.pptx is one deck (not descended into)."""
    found, seen = [], set()
    for root in folders:
        root = Path(root)
        if root.is_file() and root.suffix.lower() == ".pptx":
            found.append({"dir": root.parent, "pptx": root, "bare": True, "name": root.stem})
            continue
        stack = [root]
        while stack:
            d = stack.pop()
            if not d.is_dir() or d in seen or d.name.startswith((".", "_")):
                continue
            seen.add(d)
            if (d / "deck.pptx").exists():
                found.append({"dir": d, "pptx": d / "deck.pptx", "bare": False, "name": d.name})
                continue
            for c in sorted(d.iterdir()):
                if c.is_dir():
                    stack.append(c)
                elif c.suffix.lower() == ".pptx" and not c.name.startswith("~$"):
                    found.append({"dir": d, "pptx": c, "bare": True, "name": c.stem})
    names = {}
    for f in found:                      # unique names: the folder name when two decks share one
        names.setdefault(f["name"], []).append(f)
    for n, fs in names.items():
        if len(fs) > 1:
            for f in fs:
                f["name"] = f"{f['dir'].name}/{f['name']}"
    return found


def _battle_record(d: Path):
    """The battle's record of a case folder: its own battle-record.json, else the parent's battle.json row."""
    rec = _json(d / "battle-record.json")
    if rec:
        return rec
    rows = _json(d.parent / "battle.json")
    if isinstance(rows, list):
        return next((r for r in rows if r.get("id") == d.name and not r.get("error")), None)
    return None


def _pixel_pages(png_dir: Path) -> list[dict]:
    from .. import learn
    out = []
    for p in sorted([p for p in png_dir.glob("*.png") if re.fullmatch(r"\d+", p.stem)], key=look._natural):
        out.append(learn.measure(p))
    return out


def _render_bare(pptx: Path, work: Path) -> Path | None:
    """A bare .pptx to slide pictures through the learn path; returns the folder of NN.png (None when nothing renders)."""
    from .. import learn
    info = learn.ingest(pptx, "rank", out_root=work)
    pages = work / "rank" / "pages"
    return pages if info.get("rendered") and any(pages.glob("*.png")) else None


def proxy_dense(measures: list[dict]) -> float | None:
    """Pixel proxy for the dense checklist: of the content pages (not the first, not the last, with real ink), the share with
    coverage >= PROXY_COVERAGE and no blank rectangle of a quarter of the page."""
    body = measures[1:-1] if len(measures) > 2 else measures
    body = [m for m in body if (m.get("ink_share") or 0) > 0.01]
    if not body:
        return None
    ok = sum(1 for m in body if (m.get("coverage") or 0) >= PROXY_COVERAGE and ((m.get("empty") or {}).get("share") or 0) < PROXY_EMPTY)
    return round(ok / len(body), 3)


def read(entry: dict, work: Path) -> dict:
    """Everything the ranking needs about one deck."""
    d, pptx = entry["dir"], entry["pptx"]
    rec = {"name": entry["name"], "path": str(pptx), "bare": entry["bare"], "governance": None, "fails": None, "warns": None,
           "dense": None, "dense_from": None, "pages": None, "notes": []}
    pngs = None
    if not entry["bare"]:
        rep = _json(d / "report.json") or {}
        br = _battle_record(d)
        fin = (br or {}).get("final") or {}
        rec["governance"] = fin.get("score", rep.get("score"))
        rec["fails"] = fin.get("fails", rep.get("fails"))
        rec["warns"] = fin.get("warns", rep.get("warns"))
        rec["pages"] = (br or {}).get("slides") or len(rep.get("slides") or []) or None
        if br and br.get("dense_score") is not None:
            rec["dense"], rec["dense_from"] = br["dense_score"], "battle"
        elif (d / "spec.json").exists() and rep.get("slides"):
            try:
                from . import dense
                rows = dense.check(_json(d / "spec.json"), rep, (br or {}).get("density") or "dense")
                sc = dense.score(rows)
                if sc is not None:
                    rec["dense"], rec["dense_from"] = sc, "checklist"
            except Exception as e:  # noqa: BLE001
                rec["notes"].append(f"dense checklist failed: {str(e)[:80]}")
        if not (d / "slides").is_dir() and not list(d.glob("[0-9]*.png")):
            rec["notes"].append("no slide pictures: contact.png only")
        else:
            pngs = d
    if pngs is None:
        try:
            tmp = Path(tempfile.mkdtemp(prefix="rank-", dir=work))
            pngs = _render_bare(pptx, tmp)
            if pngs is None:
                rec["notes"].append("not rendered (no PowerPoint or LibreOffice)")
        except Exception as e:  # noqa: BLE001
            rec["notes"].append(f"render failed: {str(e)[:100]}")
    sig = look.deck_signature(pngs) if pngs else []
    if pngs and rec["dense"] is None:
        folder = pngs / "slides" if (pngs / "slides").is_dir() else pngs
        try:
            rec["dense"] = proxy_dense(_pixel_pages(folder))
            rec["dense_from"] = "pixels" if rec["dense"] is not None else None
        except Exception as e:  # noqa: BLE001
            rec["notes"].append(f"pixel measure failed: {str(e)[:80]}")
    if rec["pages"] is None and sig:
        rec["pages"] = len(sig)
    rec["_sig"] = sig
    return rec


def combine(r: dict) -> tuple[float, dict]:
    """The combined score and the parts: weighted parts present, then penalties."""
    parts = {}
    if r.get("governance") is not None:
        parts["governance"] = max(0.0, min(100.0, float(r["governance"])))
    if r.get("dense") is not None:
        parts["dense"] = 100.0 * float(r["dense"]) * (PIXEL_TRUST if r.get("dense_from") == "pixels" else 1.0)
    if r.get("look_mean") is not None:
        parts["look"] = 100.0 * min(1.0, float(r["look_mean"]) / LOOK_FULL)
    if r.get("pages"):
        parts["pages"] = 100.0 * min(1.0, r["pages"] / PAGES_FULL)
    wsum = sum(WEIGHTS[k] for k in parts)
    base = sum(WEIGHTS[k] * v for k, v in parts.items()) / wsum if wsum else 0.0
    pen_f = min(FAIL_CAP, FAIL_PENALTY * (r.get("fails") or 0))
    pen_w = min(WARN_CAP, WARN_PENALTY * (r.get("warns") or 0))
    pen_u = UNVERIFIED if "governance" not in parts and parts else 0.0
    return round(max(0.0, base - pen_f - pen_w - pen_u), 1), {"parts": {k: round(v, 1) for k, v in parts.items()},
                                                              "penalty_fails": pen_f, "penalty_warns": pen_w, "penalty_unverified": pen_u}


def reason(r: dict) -> str:
    bits = []
    if r.get("dense") is not None:
        bits.append(f"dense {round(100 * r['dense'])}%" + (" (pixels)" if r.get("dense_from") == "pixels" else ""))
    if r.get("governance") is not None:
        bits.append(f"governance {r['governance']}")
    if r["detail"].get("penalty_unverified"):
        bits.append(f"no governance report, minus {r['detail']['penalty_unverified']:g}")
    if r.get("fails"):
        bits.append(f"{r['fails']} fail(s) cost {r['detail']['penalty_fails']:g}")
    if r.get("look_mean") is not None:
        bits.append("distinct look" if r["look_mean"] >= look.CLEAR else "looks like the others" if r["look_mean"] < look.SAME
                    else "some look overlap")
    if r.get("pages") is not None:
        bits.append("thin, " + f"{r['pages']} pages" if r["pages"] < 6 else f"{r['pages']} pages")
    bits += r.get("notes") or []
    return "; ".join(bits)


def rank(folders, work: Path | None = None) -> dict:
    own = work is None
    work = work or Path(tempfile.mkdtemp(prefix="battle-rank-"))
    try:
        decks = [read(e, work) for e in find(folders)]
        sigs = {d["name"]: d["_sig"] for d in decks if d["_sig"]}
        m = look.matrix(sigs) if len(sigs) > 1 else {"names": list(sigs), "d": {}, "mean": {}, "closest": None}
        for d in decks:
            d["look_mean"] = m["mean"].get(d["name"])
            d.pop("_sig", None)
            d["score"], d["detail"] = combine(d)
            d["reason"] = reason(d)
        decks.sort(key=lambda d: (-d["score"], d["name"]))
        for i, d in enumerate(decks, 1):
            d["rank"] = i
        return {"decks": decks, "look": m, "weights": WEIGHTS,
                "rule": f"penalty {FAIL_PENALTY:g} per fail (max {FAIL_CAP:g}), {WARN_PENALTY:g} per warn (max {WARN_CAP:g}); "
                        f"look {LOOK_FULL} and pages {PAGES_FULL} count as full marks"}
    finally:
        if own:
            shutil.rmtree(work, ignore_errors=True)


def _fmt(v, pct=False):
    if v is None:
        return "n/a"
    return f"{round(100 * v)}%" if pct else f"{v}"


def markdown(res: dict) -> str:
    lines = ["| # | Deck | Score | Governance | Dense | Fails | Warns | Look distance | Pages | Why |", "|---|---|---|---|---|---|---|---|---|---|"]
    for d in res["decks"]:
        lines.append(f"| {d['rank']} | {d['name']} | {d['score']} | {_fmt(d['governance'])} | {_fmt(d['dense'], True)} | {_fmt(d['fails'])} | "
                     f"{_fmt(d['warns'])} | {_fmt(d['look_mean'])} | {_fmt(d['pages'])} | {d['reason']} |")
    w = ", ".join(f"{k} {v}" for k, v in res["weights"].items())
    lines += ["", f"Decks ranked: {len(res['decks'])}. Weights: {w}. {res['rule']}."]
    if res["look"].get("closest"):
        lines.append(f"Closest looks: {res['look']['closest']['pair']} at {res['look']['closest']['d']} "
                     f"(under {look.SAME} reads as the same look).")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m deck_engine.studio.battle_rank")
    ap.add_argument("folders", nargs="+", help="battle output folders, folders of decks, or .pptx files")
    ap.add_argument("-o", "--out", default="rank.md", help="markdown file; the JSON goes beside it (same name, .json)")
    a = ap.parse_args(argv)
    res = rank(a.folders)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(markdown(res), "utf-8")
    out.with_suffix(".json").write_text(json.dumps(res, ensure_ascii=False, indent=1), "utf-8")
    print(markdown(res))
    return 0 if res["decks"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
