"""What the studio learns from use: a house style that improves with every reference deck and change.

No model is trained. Each time Claude reads reference slides, their profile (slide types, chart kinds,
density, palette, patterns) is added to a local library; each change the user asks for on a deck
("denser", "no empty slides", "titles shorter") is added too. The deck call then gets a short
"house style" section: the patterns that recur across references and the changes the user keeps
asking for, so the next deck starts closer to what they want. The library lives in the studio's
store on this computer, never in the repo; the user can see it and forget it.
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter
from pathlib import Path

MAX_ITEMS = 200


def _path(store: Path, name: str) -> Path:
    return store / "library" / f"{name}.jsonl"


def _append(store: Path, name: str, item: dict) -> None:
    f = _path(store, name)
    f.parent.mkdir(parents=True, exist_ok=True)
    items = _read(store, name)[-(MAX_ITEMS - 1):] + [item]
    f.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in items) + "\n", encoding="utf-8")


def _read(store: Path, name: str) -> list[dict]:
    try:
        lines = _path(store, name).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


def add_reference(store: Path, ref: dict | None, metas: list[dict]) -> None:
    """A reference profile from the understanding (no slide content, no names of people)."""
    if not ref or not (ref.get("patterns") or ref.get("slide_types")):
        return
    facts = [f for m in metas for f in m.get("facts") or []]
    words = [f.get("words", 0) for f in facts if f.get("words")]
    _append(store, "references", {
        "when": time.time(), "files": len(metas), "slides": len(facts),
        "words": round(sum(words) / len(words)) if words else None,
        "charts": sorted({c for f in facts for c in f.get("charts") or []}),
        "tables": sum(len(f.get("tables") or []) for f in facts),
        "patterns": [str(p)[:200] for p in ref.get("patterns") or []][:10],
        "slide_types": list(ref.get("slide_types") or [])[:30], "palette": list(ref.get("palette") or [])[:6]})


def add_change(store: Path, instruction: str, fmt: str | None, pack: str | None) -> None:
    t = re.sub(r"\s+", " ", instruction or "").strip()
    if len(t) < 4 or t.lower().startswith("fix these problems") or re.match(r"offered \d+ designs", t, re.I):
        return
    _append(store, "changes", {"when": time.time(), "text": t[:300], "format": fmt, "pack": pack})


def summary(store: Path) -> dict:
    refs, changes = _read(store, "references"), _read(store, "changes")
    pats = Counter(p.strip().rstrip(".").lower() for r in refs for p in r.get("patterns") or [])
    types = Counter(t for r in refs for t in r.get("slide_types") or [])
    words = [r["words"] for r in refs if r.get("words")]
    charts = Counter(c for r in refs for c in r.get("charts") or [])
    asks = Counter(c["text"].lower() for c in changes)
    return {"references": len(refs), "changes": len(changes),
            "patterns": [p for p, _ in pats.most_common(8)], "slide_types": [t for t, _ in types.most_common(8)],
            "words": round(sum(words) / len(words)) if words else None, "charts": [c for c, _ in charts.most_common(5)],
            "asks": [a for a, _ in asks.most_common(8)]}


def text(store: Path, pack: str | None = None) -> str:
    """The house style section for the deck call, or "" when nothing has been learned yet. Labelled page
    patterns from installed skills (the template hub's among them) follow, best first for the pack asked for."""
    s = summary(store)
    lines = []
    if s["references"] or s["changes"]:
        lines.append(f"## House style learned on this computer ({s['references']} reference deck reading(s), "
                     f"{s['changes']} change request(s)). Follow it unless this request says otherwise.")
    if s["patterns"]:
        lines.append("Patterns that recur in the user's reference decks: " + "; ".join(s["patterns"]) + ".")
    if s["slide_types"]:
        lines.append("Slide types they use most: " + ", ".join(s["slide_types"]) + ".")
    if s["words"]:
        lines.append(f"Their reference slides carry about {s['words']} words each.")
    if s["charts"]:
        lines.append("Chart kinds they use: " + ", ".join(s["charts"]) + ".")
    if s["asks"]:
        lines.append("Changes the user has asked for before (do these from the start): " + "; ".join(s["asks"]) + ".")
    from . import classify, hub
    pats = hub.patterns(store, pack)
    if pats:
        lines.append("## Page patterns from shared templates (structure only, best first: high quality, matching style). "
                     "When a slide has one of these page types, lay it out like this:")
        lines += ["- " + classify.describe(x) for x in pats]
    return "\n".join(lines)


def forget(store: Path) -> None:
    for name in ("references", "changes"):
        _path(store, name).unlink(missing_ok=True)


def add_skill(store: Path, profile: dict, name: str, source: str) -> None:
    """A learned or shared skill (structure only, see learn.house_style) joins the house style."""
    _append(store, "references", {"when": time.time(), "skill": name[:60], "source": source[:20],
                                  "files": profile.get("files", 1), "slides": profile.get("slides"), "words": profile.get("words"),
                                  "charts": list(profile.get("charts") or [])[:6], "tables": profile.get("tables", 0),
                                  "patterns": [str(x)[:200] for x in profile.get("patterns") or []][:10],
                                  "slide_types": list(profile.get("slide_types") or [])[:30], "palette": list(profile.get("palette") or [])[:6]})
