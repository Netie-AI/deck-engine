"""Governance. Browser measurements + spec facts -> issues, a score, and pass/fail.

fail = the deck must not ship (overflow, text off the slide, unreadable text, missing title,
placeholder left in). warn = a designer would fix it (empty areas, no source, weak title,
same layout three times in a row)."""
from __future__ import annotations

import re

from . import story
from .studio.trace import missing_result_ids
from .util import plain

BANNED = ["赋能", "极致", "重磅", "行业领先", "颠覆", "打造", "助力", "抓手", "全方位", "world-class", "best-in-class", "cutting-edge", "synergy",
          "revolutionary", "game-changing", "leverage synergies"]
# Template guidance never ships either (measured on real review decks: "click to add" prompts and
# fill-in instructions left on the page).
PLACEHOLDER = re.compile(r"\b(TODO|TBD|XXX|lorem ipsum)\b|\?\?\?|【待补】|待填写|待补充|\{\{[^{}]*\}\}"
                         r"|\bclick to (add|edit|enter)\b|单击此处|点击此处(添加|输入|编辑)|此处(输入|填写|添加)|请在此(输入|填写)", re.I)
# Patterns that mark generated text in Chinese and English work reports (web study of de-AI guides and
# real 周报/复盘 decks): staged openers, formula endings, contrast frames, list lead-ins, vague sizes.
AI_TELLS = [(re.compile(p), why) for p, why in (
    (r"随着.{1,16}的(快速|不断|持续|深入)发展", "a staged opener"),
    (r"未来可期|任重道远|砥砺前行|再创佳绩|扬帆起航", "a formula ending"),
    (r"不是.{1,14}而是", "a not-X-but-Y frame"),
    (r"以下几点|如下几个方面", "a list lead-in"),
    (r"进行(了)?(优化|分析|部署|推进|处理|调整)", "a padded verb (write the verb itself)"),
    (r"充分体现|有力支撑|显著提升|大幅提升|全面提升|深度融合", "a size word with no number"),
    (r"\bnot (just|only) .{1,30}\bbut\b", "a not-X-but-Y frame"),
    (r"\b(in today's|in the ever-evolving|it's worth noting|delve into)\b", "a staged phrase"),
)]
QUESTION = re.compile(r"[?？]\s*$")
DATA_BLOCKS = {"chart", "kpis", "table"}
# plot height floors (px on the 1920 canvas) for charts whose value axis runs up the page; the shipped
# decks' smallest is a 115px column chart in a dense panel
SQUEEZED_WARN, SQUEEZED_FAIL = 110, 90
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
            hole = met.get("empty_rect")
            if hole and hole["share"] >= 0.10 and hole["w"] >= 240 and hole["h"] >= 160:
                where = _where(hole)
                issues.append({"rule": "empty_area", "severity": "fail" if hole["share"] >= 0.30 and info["style"]["density"] == "packed" else "warn",
                               "msg": f"a blank {hole['w']}x{hole['h']}px area ({hole['share']:.0%} of the body) at the {where}; "
                                      f"put evidence there (a chart, a table column, numbers with one-line reasons) or give the space to a neighbour"})
            elif met["empty_square_px"] >= 400:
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
        # a chart squeezed into a strip (under a table, beside a tall list): its steps are too small to read
        for p in met.get("chart_plots") or []:
            if p["h"] < SQUEEZED_WARN:
                issues.append({"rule": "squeezed_chart", "severity": "fail" if p["h"] < SQUEEZED_FAIL else "warn",
                               "msg": f"the {p['chart']} chart's plot is {p['h']}px tall (floor {SQUEEZED_WARN}px); give it room: "
                                      f"put it beside the table instead of under it, cut table rows or the chart's note, or drop a block"})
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
        for rx, why in AI_TELLS:
            m = rx.search(text)
            if m:
                issues.append({"rule": "ai_tell", "severity": "warn",
                               "msg": f"'{m.group(0)}' is {why}; state the fact, the number and who did it"})
        heads = [s.get("title", "")] + [b.get("title", "") for b in s.get("blocks", []) if isinstance(b, dict)]
        heads += [it.get("title", "") for b in s.get("blocks", []) if isinstance(b, dict)
                  for it in (b.get("items") or []) if isinstance(it, dict)]
        q = next((plain(h) for h in heads if isinstance(h, str) and QUESTION.search(plain(h))), None)
        if q:
            issues.append({"rule": "question_head", "severity": "warn",
                           "msg": f"heading '{q[:30]}' is a question; a report states the answer as the heading"})
        rep = _repeats(s)
        if rep:
            issues.append({"rule": "repeat", "severity": "warn",
                           "msg": f"{rep} appears in {_repeats(s, True)} blocks; show each figure once, in the graphic that proves it"})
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


def _repeats(slide, count=False):
    """A figure (3+ digits, or with % or a decimal point) shown in three or more blocks."""
    seen = {}
    for b in slide.get("blocks", []):
        if not isinstance(b, dict) or b.get("type") == "table":   # a table is the lookup detail, not a repeat
            continue
        toks = set(re.findall(r"\d[\d,]*\.\d+%?|\d[\d,]*%|\d{3,}(?:,\d{3})*", " ".join(plain(x) for x in _strings(b))))
        for t in toks:
            if re.fullmatch(r"(19|20)\d\d", t):      # years label things; they are not claims
                continue
            seen[t] = seen.get(t, 0) + 1
    hit = max(seen.items(), key=lambda kv: kv[1], default=(None, 0))
    if hit[1] >= 3:
        return hit[1] if count else hit[0]
    return 0 if count else None


def _where(r):
    cx, cy = r["x"] + r["w"] / 2, r["y"] + r["h"] / 2
    v = "top" if cy < 420 else "bottom" if cy > 700 else "middle"
    h = "left" if cx < 700 else "right" if cx > 1220 else "centre"
    return f"{v} {h}" if (v, h) != ("middle", "centre") else "centre"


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
