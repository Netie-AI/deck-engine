"""Governance. Browser measurements + spec facts -> issues, a score, and pass/fail.

fail = the deck must not ship (overflow, text off the slide, unreadable text, missing title,
placeholder left in). warn = a designer would fix it (empty areas, no source, weak title,
same layout three times in a row)."""
from __future__ import annotations

import re

from . import story
from .studio.trace import missing_result_ids
from .util import plain

BANNED = ["赋能", "极致", "重磅", "行业领先", "颠覆", "world-class", "best-in-class", "cutting-edge", "synergy",
          "revolutionary", "game-changing", "leverage synergies"]
# Template guidance never ships either (measured on real review decks: "click to add" prompts and
# fill-in instructions left on the page).
PLACEHOLDER = re.compile(r"\b(TODO|TBD|XXX|lorem ipsum)\b|\?\?\?|【待补】|待填写|待补充|\{\{[^{}]*\}\}"
                         r"|\bclick to (add|edit|enter)\b|单击此处|点击此处(添加|输入|编辑)|此处(输入|填写|添加)|请在此(输入|填写)", re.I)
DATA_BLOCKS = {"chart", "kpis", "table"}
CONTENT_FAMILIES = {"dashboard", "evidence", "table", "image", "diagram", "grid", "split", "panels"}


def _is_claim(title: str) -> bool:
    t = plain(title).strip()
    if not t:
        return False
    if re.search(r"\d", t):
        return True
    cjk = sum(1 for ch in t if "一" <= ch <= "鿿")
    if cjk > len(t) * 0.5:
        return len(t) >= 10 or "：" in t or ":" in t
    return len(t.split()) >= 6


def review(info: dict, measured: list[dict], fits: list[dict], spec: dict) -> dict:
    slides = spec.get("slides", [])
    target = info["coverage_target"]
    out = []
    fams = [s["family"] for s in info["slides"]]
    plot = story.check(spec)
    ungrounded: dict[int, list[dict]] = {}
    if (spec.get("meta") or {}).get("require_result_id"):
        for miss in missing_result_ids(spec):
            ungrounded.setdefault(int(miss["slide"]), []).append(miss)
    for rec, m in zip(info["slides"], measured):
        i = rec["i"]
        s = slides[i]
        issues = list(m["issues"]) + plot["slides"].get(i, [])
        met = m["metrics"]
        content = rec["family"] in CONTENT_FAMILIES
        # fonts
        if met["min_font"] is not None and met["min_font"] < 13.5:
            issues.append({"rule": "min_font", "severity": "fail", "msg": f"text at {met['min_font']}px; floor is 14px on a 1920 canvas"})
        if met["min_prose"] is not None and met["min_prose"] < 15.5:
            issues.append({"rule": "min_prose", "severity": "warn", "msg": f"running text at {met['min_prose']}px; prose reads best at 16px or more"})
        # titles
        if content:
            if not s.get("title"):
                issues.append({"rule": "title", "severity": "fail", "msg": "content slide has no title"})
            elif met["title_lines"] > 2:
                issues.append({"rule": "title", "severity": "fail", "msg": f"title runs {met['title_lines']} lines; cap is 2"})
            elif not _is_claim(s["title"]):
                issues.append({"rule": "action_title", "severity": "warn", "msg": "title reads like a topic label; state the finding (a claim with a number or verb)"})
            # data must cite
            if any(b["type"] in DATA_BLOCKS for b in rec["blocks"]) and not s.get("source"):
                issues.append({"rule": "source", "severity": "warn", "msg": "numbers on this slide have no source line"})
            # emptiness
            if met["coverage"] is not None and met["coverage"] < target:
                issues.append({"rule": "coverage", "severity": "warn", "msg": f"content covers {met['coverage']:.0%} of the body; target for this density is {target:.0%}"})
            if met["empty_square_px"] >= 400:
                issues.append({"rule": "empty_area", "severity": "warn", "msg": f"an empty square of {met['empty_square_px']}px; fill it or tighten the layout"})
            # a dense deck is packed with evidence, not only covered with ink
            floor = story.PACKED.get(info["style"]["density"])
            if floor:
                d = story.density(s)
                met["density"] = d
                if d["zones"] < floor["zones"] or d["units"] < floor["units"]:
                    issues.append({"rule": "thin", "severity": "warn",
                                   "msg": f"{d['zones']} zones, {d['numbers']} numbers, {d['chars']} characters of text "
                                          f"({d['units']} units); a {info['style']['density']} page carries {floor['zones']}+ zones and "
                                          f"{floor['units']}+ units"})
        # fit shrink
        for f in fits:
            if f["slide"] == i and f["fit"] < 0.85:
                issues.append({"rule": "shrunk", "severity": "warn" if f["ok"] else "fail",
                               "msg": f"text in {f.get('where') or f['cls'].split(' ')[0]} shrunk to {f['fit']:.0%}" + ("" if f["ok"] else " and still overflows")})
        # words
        text = " ".join(plain(x) for x in _strings(s))
        if PLACEHOLDER.search(text):
            issues.append({"rule": "placeholder", "severity": "fail", "msg": f"placeholder text left in: '{PLACEHOLDER.search(text).group(0)}'"})
        for miss in ungrounded.get(i, []):
            issues.append({"rule": "ungrounded", "severity": "fail",
                           "msg": miss.get("text") or "data slide has no SQL result id"})
        for w in BANNED:
            if w.lower() in text.lower():
                issues.append({"rule": "banned_word", "severity": "warn", "msg": f"marketing word '{w}'; say what was done instead"})
        # rhythm
        if i >= 2 and fams[i] == fams[i - 1] == fams[i - 2] and fams[i] in CONTENT_FAMILIES and fams[i] != "panels":
            issues.append({"rule": "rhythm", "severity": "warn", "msg": f"third '{fams[i]}' slide in a row; vary the layout"})
        fails = sum(1 for x in issues if x["severity"] == "fail")
        warns = sum(1 for x in issues if x["severity"] == "warn")
        out.append({"i": i, "layout": rec["layout"], "family": rec["family"], "title": plain(rec.get("title", ""))[:90],
                    "score": max(0, 100 - 25 * fails - 6 * warns), "issues": issues, "metrics": met})
    total_fail = sum(1 for s in out for x in s["issues"] if x["severity"] == "fail")
    score = round(max(0, sum(s["score"] for s in out) / max(len(out), 1) - 3 * len(plot["deck"])), 1)
    return {"ok": total_fail == 0, "score": score, "fails": total_fail,
            "warns": sum(1 for s in out for x in s["issues"] if x["severity"] == "warn") + len(plot["deck"]),
            "deck_issues": plot["deck"], "ghost_deck": plot["ghost"], "slides": out}


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("src", "art", "image", "pack", "layout", "type", "chart", "diagram", "key", "format", "style"):
                continue
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)
