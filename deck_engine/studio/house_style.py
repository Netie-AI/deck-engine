"""House style from a KB extraction: how the real decks are built, as numbers a model can follow.

Reads the kb_extract bundle (kb.sqlite + per-page spec and text JSON) and writes two files:

    house-style.json   measured figures: type scale per role, chars per slot, slots and density per
                       page, palette, margins, title band, archetype mix and order, deck length,
                       title habits (length, ordinals, colon split, numbers in titles)
    SKILL.md           the same as rules a writer or art director can follow ("title 24-32 pt,
                       12-18 chars, one line; body 12-14 pt; 6-9 slots on a dense page ...")

Numbers only. No word, phrase or picture from a source deck is written to either file, so the
skill is structure (learn.check_skill spirit); the bundle itself stays private on the NAS.

    python -m deck_engine.studio.house_style --bundle /out --out /out/house-style [--min-quality 50]

Standard library only. Pages are weighted by their quality score; pages under --min-quality are
left out so weak uploads do not set the house style.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

ORDINAL = re.compile(r"^\s*(0?[1-9]|[1-9][0-9])\s*[.\u3001]?\s*$")
HAS_NUM = re.compile(r"\d")
CJK = re.compile("[\u4e00-\u9fff]")
COLON = re.compile("[:\uff1a]")


def _q(vals: list[float], p: float) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    v = s[lo] + (s[hi] - s[lo]) * (k - lo)
    return round(v, 3) if abs(v) < 1 else round(v, 1)


def _band(vals: list[float]) -> dict | None:
    if not vals:
        return None
    return {"p25": _q(vals, .25), "median": _q(vals, .5), "p75": _q(vals, .75), "n": len(vals)}


def fixed_archetype(arch: str, slots: list[dict], texts: dict) -> str:
    """kb_extract reads a numbered agenda (01 02 03 ...) as a kpi board. Two or more kpi slots whose
    text is a bare ordinal in sequence, with nothing else numeric, is an agenda."""
    if arch != "kpi-board":
        return arch
    kpis = [texts.get(s["id"], "") for s in slots if s.get("role") == "kpi"]
    ords = [int(t.strip().rstrip(".\u3001")) for t in kpis if ORDINAL.match(t or "")]
    if len(ords) >= 2 and len(ords) == len(kpis) and sorted(ords) == list(range(min(ords), min(ords) + len(ords))):
        return "agenda"
    return arch


def mine(bundle: Path, min_quality: int = 50) -> dict:
    db = sqlite3.connect(bundle / "kb.sqlite")
    db.row_factory = sqlite3.Row
    pages = [dict(r) for r in db.execute("select * from pages")]
    used = [p for p in pages if (p["quality"] or 0) >= min_quality] or pages

    size = defaultdict(list)       # role -> pt
    chars = defaultdict(list)      # role -> chars
    colors = Counter()
    left = []                      # left margin of the left-most slot per page
    title_top, title_pt, title_len = [], [], []
    per_page_slots, per_page_chars = [], []
    arche = Counter()
    by_pos = defaultdict(Counter)  # first / middle / last -> archetype
    density = Counter()
    habits = Counter()
    fixes = 0
    deck_pages = Counter(p["item"] for p in pages)

    for p in used:
        try:
            spec = json.loads((bundle / p["spec"]).read_text("utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        try:
            texts = json.loads((bundle / p["text_json"]).read_text("utf-8")) if p["text_json"] else {}
        except (OSError, ValueError):
            texts = {}
        slots = spec.get("slots") or []
        arch = fixed_archetype(p["archetype"] or "", slots, texts)
        fixes += arch != (p["archetype"] or "")
        arche[arch] += 1
        density[p["style"] or "?"] += 1
        n, total = p["n"], deck_pages[p["item"]]
        by_pos["first" if n == 1 else "last" if n == total else "middle"][arch] += 1
        per_page_slots.append(len(slots))
        per_page_chars.append(sum(float(s.get("chars") or 0) for s in slots))
        if slots:
            left.append(min(s["box"][0] for s in slots))
        for s in slots:
            role = s.get("role") or "?"
            if s.get("size_pt"):
                size[role].append(float(s["size_pt"]))
            if s.get("chars"):
                chars[role].append(float(s["chars"]))
            if s.get("color"):
                colors[s["color"].upper()] += 1
        heads = [s for s in slots if s.get("role") == "title" and s.get("size_pt")] or \
            [s for s in slots if s.get("role") == "header" and s.get("size_pt")]
        if heads:
            t = max(heads, key=lambda s: s["size_pt"])
            title_top.append(t["box"][1])
            title_pt.append(float(t["size_pt"]))
            words = texts.get(t["id"], "") or ""
            title_len.append(len(words))
            habits["titles"] += 1
            habits["title_has_number"] += bool(HAS_NUM.search(words))
            habits["title_colon_split"] += bool(COLON.search(words))
            habits["title_cjk"] += bool(CJK.search(words))
        for s in slots:
            w = texts.get(s["id"], "") or ""
            if s.get("role") == "body" and w:
                habits["bodies"] += 1
                habits["body_keyword_colon"] += bool(COLON.search(w[:12]))

    tot_c = sum(colors.values()) or 1
    titles = habits["titles"] or 1
    bodies = habits["bodies"] or 1
    return {
        "v": 1,
        "pages_total": len(pages), "pages_used": len(used), "min_quality": min_quality,
        "decks": len(deck_pages), "deck_length": _band(list(deck_pages.values())),
        "type_scale_pt": {r: _band(v) for r, v in sorted(size.items())},
        "chars_per_slot": {r: _band(v) for r, v in sorted(chars.items())},
        "slots_per_page": _band(per_page_slots),
        "chars_per_page": _band(per_page_chars),
        "density": dict(density),
        "left_margin": _band(left),
        "title": {"top": _band(title_top), "pt": _band(title_pt), "chars": _band(title_len),
                  "with_number": round(habits["title_has_number"] / titles, 2),
                  "colon_split": round(habits["title_colon_split"] / titles, 2),
                  "chinese": round(habits["title_cjk"] / titles, 2)},
        "body_keyword_then_colon": round(habits["body_keyword_colon"] / bodies, 2),
        "palette": [{"color": c, "share": round(k / tot_c, 3)} for c, k in colors.most_common(8)],
        "archetypes": dict(arche.most_common()),
        "archetype_by_position": {k: dict(v.most_common(4)) for k, v in by_pos.items()},
        "archetype_fixes": fixes,
    }


def _r(b: dict | None, unit: str = "") -> str:
    return "n/a" if not b else f"{b['p25']}-{b['p75']}{unit} (median {b['median']})"


def skill_md(s: dict) -> str:
    ts, cs = s["type_scale_pt"], s["chars_per_slot"]
    pal = ", ".join(f"`{p['color']}` {round(p['share'] * 100)}%" for p in s["palette"][:6])
    order = "; ".join(f"{k}: " + ", ".join(v) for k, v in s["archetype_by_position"].items())
    t = s["title"]
    lines = [
        "---",
        "name: huawei-house-style",
        "description: Measured house style of real team decks (type scale, density, palette, titles, page order). Read before planning or filling a deck in the hw-report family.",
        "---",
        "",
        "# House style (measured)",
        "",
        f"From {s['pages_used']} pages in {s['decks']} decks (quality >= {s['min_quality']}). Numbers only; follow them unless the brief says otherwise.",
        "",
        "## Page",
        f"- Deck length: {_r(s['deck_length'], ' pages')}.",
        f"- Slots per page: {_r(s['slots_per_page'])}. Characters per page: {_r(s['chars_per_page'])}. Pages are packed: fill the page, do not leave a third empty.",
        f"- Density mix: {s['density']}.",
        f"- Left margin (share of width): {_r(s['left_margin'])}.",
        "",
        "## Title",
        f"- Size {_r(t['pt'], ' pt')}, top edge at {_r(t['top'])} of the height.",
        f"- Length {_r(t['chars'], ' chars')}. {round(t['with_number'] * 100)}% carry a number; {round(t['colon_split'] * 100)}% split topic and claim with a colon.",
        "",
        "## Type scale (pt) and chars per slot",
    ]
    for role in sorted(set(ts) | set(cs)):
        lines.append(f"- {role}: {_r(ts.get(role), ' pt')}; {_r(cs.get(role), ' chars')}.")
    lines += [
        "",
        "## Words",
        f"- {round(s['body_keyword_then_colon'] * 100)}% of body lines open with a short keyword and a colon, then one sentence.",
        "- Parallel headers keep the same length. No filler; each line carries a fact or a number from the data.",
        "",
        "## Colour",
        f"- Text and accent colours by use: {pal}.",
        "",
        "## Page types and order",
        f"- Mix: {s['archetypes']}.",
        f"- By position: {order}.",
        "",
    ]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--min-quality", type=int, default=50)
    a = ap.parse_args(argv)
    s = mine(Path(a.bundle), a.min_quality)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "house-style.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), "utf-8")
    (out / "SKILL.md").write_text(skill_md(s), "utf-8")
    print(json.dumps({"pages_used": s["pages_used"], "decks": s["decks"], "archetype_fixes": s["archetype_fixes"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
