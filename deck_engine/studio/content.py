"""Content governance: does each slide say something, and does the deck answer what its format asks for?

critic.py measures boxes (overflow, contrast, font sizes). A deck of three empty slides passes that and scored 92.
This module counts what the slides carry: figures (KPI values, chart points, numeric cells) and facts (table rows,
points with a full sentence). It fails a content slide that carries nothing, a title that is a file name, a deck far
shorter than its format, and a deck that uses none of the uploaded tables; then it recomputes the score so it
reflects content as well as layout. No model: counting and rules only.
"""
from __future__ import annotations

import re

from . import formats

NONCONTENT = {"cover", "agenda", "section", "closing", "statement", "quote", "title", "divider"}
FIG = re.compile(r"\d")
CJK = re.compile(r"[一-鿿]")
FILE_TITLE = re.compile(r"\.(xlsx?|csv|pptx?|docx?|pdf|json|txt|png|jpe?g)\b", re.I)
GENERIC = re.compile(r"^\s*(key (findings|points|takeaways)|overview|summary|introduction|background|details?|data|"
                     r"analysis|results?|findings|conclusion|next steps|appendix|sheet\d*|table\d*|slide \d+|"
                     r"关键发现|概述|概览|总结|介绍|背景|详情|数据|分析|结果|结论|下一步|附录)\s*$", re.I)
SECTIONS = {   # what a panel expects to see, per format; a missing one is named
    "defense": [("results with numbers", r"完成|成果|结果|result|done|delivered|plans?\b|达成"),
                ("where the time went", r"时间|学时|小时|hours|time|training|培训|学习"),
                ("gaps owned", r"不足|改进|短板|gap|weakness|反思|lesson"),
                ("the next plan", r"计划|下一|next|90|plan|规划"),
                ("the ask", r"支持|请求|建议|ask|support|help|需要")],
    "proposal": [("the problem", r"问题|痛点|problem|pain|today|现状|challenge"),
                 ("the solution", r"方案|solution|approach|how|做法"),
                 ("the cost or price", r"成本|价格|报价|投资|cost|price|budget|investment|RM|\$"),
                 ("the timeline", r"计划|时间|里程碑|timeline|plan|phase|milestone|week|month"),
                 ("the ask", r"决策|批准|ask|decision|approve|next step|签")],
    "pitch": [("the problem", r"问题|痛点|problem|pain|today|broken|challenge"),
              ("the solution", r"方案|solution|product|how it works|we built|fix"),
              ("traction or proof", r"traction|growth|grew|grow|mrr|result|proof|stores|users|revenue|成效|增长"),
              ("the ask", r"ask|raising|raise|pilot|partner|决策|请|合作")],
}


def _text(x) -> str:
    if isinstance(x, dict):
        return " ".join(str(x.get(k) or "") for k in ("title", "text", "label", "value", "name", "desc"))
    return str(x or "")


def _long(s: str) -> bool:
    """A point with a full thought: 8+ CJK characters or 24+ other characters."""
    s = re.sub(r"\s+", " ", s).strip()
    return len(CJK.findall(s)) >= 8 or len(s) >= 24


WORDED = {"swimlane": ("steps",), "decision": ("nodes",), "org": ("root",), "fishbone": ("bones",), "mindmap": ("branches",),
          "venn": ("sets", "overlap"), "onion": ("rings",), "versus": ("rows",), "roadmap": ("phases",)}


def _said(x) -> list[str]:
    """The texts of a drawing, one per box or point."""
    if isinstance(x, list):
        return [t for v in x for t in _said(v)]
    if isinstance(x, dict):
        own = " ".join(str(x[k]) for k in ("when", "label", "title", "text", "sub", "left", "right") if x.get(k))
        return ([own] if own else []) + [t for k in ("items", "children") for t in _said(x.get(k))]
    return [str(x)] if x else []


def block_info(b: dict) -> tuple[int, int]:
    """(figures, facts) a block carries. Charts count up to 12 points, tables up to 8 rows."""
    t = b.get("type")
    if t == "kpis":
        return sum(1 for it in b.get("items") or [] if FIG.search(str(it.get("value", "")))), 0
    if t == "big_number":
        return (1 if FIG.search(str(b.get("value", ""))) else 0), (1 if _long(_text(b)) else 0)
    if t == "chart":
        series = b.get("series") or ([{"values": b.get("values")}] if b.get("values") else [])
        pts = sum(1 for s in series for v in s.get("values") or [] if isinstance(v, (int, float)))
        pts += len(b.get("targets") or []) if b.get("chart") == "bullet" else len(b.get("flows") or []) if b.get("chart") == "sankey" else 0
        return min(pts, 12), 0
    if t == "table":
        rows = b.get("rows") or []
        cells = sum(1 for r in rows[:12] for v in (r.values() if isinstance(r, dict) else r) if isinstance(v, (int, float)))
        return min(cells, 12), min(len(rows), 8)
    if t in ("bullets", "events", "timeline", "image_cards"):
        items = b.get("items") or []
        return (sum(1 for it in items if FIG.search(_text(it))),
                sum(1 for it in items if _long(_text(it))))
    if t in ("text", "callout", "quote"):
        s = _text(b) + " " + str(b.get("text") or "")
        return (1 if FIG.search(s) else 0), (1 if _long(s) else 0)
    if t == "diagram" and b.get("diagram") in WORDED:   # each box, cause or row says one thing; two short ones make a fact
        said = [str(x) for k in WORDED[b["diagram"]] for x in _said(b.get(k))]
        return min(sum(1 for x in said if FIG.search(x)), 6), min(sum(1 for x in said if _long(x)) + sum(1 for x in said if not _long(x)) // 2, 8)
    if t == "diagram":
        return 0, len(b.get("nodes") or b.get("items") or []) // 2
    if t == "cards":   # the work-report card: figure, mini chart, body and sub-points, in items or in row bands
        figs = facts = 0
        cards = list(b.get("items") or []) + [c for r in b.get("rows") or [] if isinstance(r, dict) for c in r.get("items") or []]
        for c in cards:
            if not isinstance(c, dict):
                continue
            figs += 1 if FIG.search(str(c.get("value") or "")) else 0
            ch = c.get("chart")
            if isinstance(ch, dict):
                figs += min(sum(1 for v in ch.get("values") or [] if isinstance(v, (int, float))), 6)
            facts += 1 if _long(str(c.get("text") or "")) else 0
            for pt in c.get("points") or []:
                figs += 1 if FIG.search(_text(pt)) else 0
                facts += 1 if _long(_text(pt)) else 0
        return min(figs, 12), min(facts, 8)
    return 0, 0


def slide_info(sl: dict) -> tuple[int, int]:
    figs = facts = 0
    for b in sl.get("blocks") or []:
        f, x = block_info(b)
        figs, facts = figs + f, facts + x
    for bx in sl.get("boxes") or []:   # a free-layout slide: its blocks and its words count the same
        if not isinstance(bx, dict):
            continue
        if isinstance(bx.get("block") or bx.get("chart"), dict):
            f, x = block_info(bx.get("block") or {"type": "chart", **bx["chart"]})
            figs, facts = figs + f, facts + x
        elif bx.get("role") not in ("title", "source") and isinstance(bx.get("text"), str):
            for line in bx["text"].split("\n"):
                figs += 1 if FIG.search(line) else 0
                facts += 1 if _long(line) else 0
    for it in sl.get("items") or []:   # closing and agenda items
        facts += 1 if _long(_text(it)) else 0
    if FIG.search(str(sl.get("message") or "")):
        figs += 1
    big = sl.get("big")
    if isinstance(big, dict) and FIG.search(str(big.get("value") or "")):   # a statement's big number
        figs += 1
        facts += 1 if _long(re.sub(r"==|\*\*", "", str(sl.get("title") or "")) + " " + str(big.get("label") or "")) else 0
    for it in sl.get("facts") or []:   # a statement's side figures (value, label, text)
        figs += 1 if isinstance(it, dict) and FIG.search(str(it.get("value") or "")) else 0
    return figs, facts


INFO = 8   # pieces of information (figures and facts) that fill a content slide, unless the format says otherwise


def _min_slides(fmt: str | None) -> int:
    m = re.match(r"\s*(\d+)", str((formats.FORMATS.get(fmt or "") or {}).get("slides") or ""))
    return int(m.group(1)) if m else 0


def check(bound: dict, opts: dict, sets: list[dict]) -> dict:
    """Findings on a bound spec: {slides: {i: [issue]}, deck: [issue], per: {i: {figures, facts}}, score}."""
    slides = bound.get("slides") or []
    fmt = opts.get("format")
    spec_fmt = formats.FORMATS.get(fmt or "") or {}
    target = spec_fmt.get("info") or INFO
    also = set(spec_fmt.get("content_layouts") or [])
    labels = {str(ds.get("label") or "").strip().lower() for ds in sets} | {str(ds.get("file") or "").strip().lower() for ds in sets}
    labels.discard("")
    out: dict[int, list[dict]] = {}
    per, scores, total_figs = {}, [], 0
    n_content = 0
    for i, sl in enumerate(slides):
        issues = []
        title = re.sub(r"==|\*\*", "", str(sl.get("title") or "")).strip()
        figs, facts = slide_info(sl)
        total_figs += figs
        per[i] = {"figures": figs, "facts": facts}
        if title and (FILE_TITLE.search(title) or title.lower() in labels):
            issues.append({"rule": "content_title", "severity": "fail",
                           "msg": "the title is a file name; state what the slide shows"})
        content = (sl.get("layout") or "auto") not in NONCONTENT or sl.get("layout") in also
        if content:
            n_content += 1
            info = figs + facts
            if info == 0:
                issues.append({"rule": "information", "severity": "fail",
                               "msg": "says nothing: no figure, no table row, no full point"})
            elif info < min(3, target):
                issues.append({"rule": "information", "severity": "warn",
                               "msg": f"thin: {figs} figure(s), {facts} fact(s); add the rows or figures behind the claim"})
            if title and GENERIC.match(title):
                issues.append({"rule": "content_title", "severity": "warn",
                               "msg": f"'{title}' is a topic label; say the finding (a claim with its number)"})
            scores.append(min(100.0, info / target * 100))
        if sl.get("layout") == "closing" and not (sl.get("items") or sl.get("blocks")):
            issues.append({"rule": "information", "severity": "warn", "msg": "the closing asks for nothing; name the decision or support wanted"})
        if issues:
            out[i] = issues
    deck = []
    need = _min_slides(fmt)
    asked = opts.get("slides")
    if isinstance(asked, int) and asked > 0:   # a length the user asked for wins over the format's
        need = min(need, asked) if need else asked
    label = (formats.FORMATS.get(fmt or "") or {}).get("label") or fmt or "This deck"
    span = (formats.FORMATS.get(fmt or "") or {}).get("slides") if need == _min_slides(fmt) else f"{need} or more"
    if n_content == 0:
        deck.append({"rule": "information", "severity": "fail", "msg": "no content slide: only cover, agenda or closing pages"})
    if need and len(slides) < max(3, round(need * 0.6)):
        deck.append({"rule": "coverage", "severity": "fail",
                     "msg": f"{label} needs {span} slides; this deck has {len(slides)}"})
    elif need and len(slides) < need:
        deck.append({"rule": "coverage", "severity": "warn",
                     "msg": f"{label} usually runs {span} slides; this deck has {len(slides)}"})
    live = [ds for ds in sets if ds.get("role") != "raw"]
    if live and total_figs == 0:   # bound or written in from the rows, a figure must reach a slide
        deck.append({"rule": "information", "severity": "fail", "msg": "not one figure on any slide, though tables were uploaded"})
    if fmt in SECTIONS and slides:
        text = " ".join(" ".join(str(sl.get(k) or "") for k in ("kicker", "title", "message")) for sl in slides)
        missing = [name for name, rx in SECTIONS[fmt] if not re.search(rx, text, re.I)]
        if missing:
            deck.append({"rule": "coverage", "severity": "fail" if len(missing) >= 3 else "warn",
                         "msg": f"{label}: no slide on " + ", ".join(missing)})
    base = sum(scores) / len(scores) if scores else 0.0
    reach = min(1.0, len(slides) / need) if need else 1.0
    score = max(0.0, base * reach - 10 * sum(1 for d in deck if d["severity"] == "fail")
                - 15 * sum(1 for v in out.values() for x in v if x["severity"] == "fail"))
    return {"slides": out, "deck": deck, "per": per, "score": round(score, 1)}


def apply(rep: dict, found: dict | None) -> None:
    """Add the findings to a render report and score it again: layout and content both count, and a content
    fail caps the score below 50 (a deck that says nothing cannot read as good)."""
    if not found:
        return
    slides = rep.get("slides") or []
    def _score(s):   # the critic's per-slide formula over every issue so far (layout, untraced, sensitive)
        iss = s.get("issues") or []
        return max(0, 100 - 25 * sum(x.get("severity") == "fail" for x in iss) - 6 * sum(x.get("severity") == "warn" for x in iss))

    layout = max(0.0, sum(_score(s) for s in slides) / max(len(slides), 1) - 3 * len(rep.get("deck_issues") or []))
    by = {s["i"]: s for s in slides}
    for i, issues in (found.get("slides") or {}).items():
        s = by.get(int(i))
        if s is not None:
            s.setdefault("issues", []).extend(issues)
    rep["content_issues"] = found.get("deck") or []
    for s in rep.get("slides") or []:
        f = sum(1 for x in s.get("issues") or [] if x.get("severity") == "fail")
        w = sum(1 for x in s.get("issues") or [] if x.get("severity") == "warn")
        s["score"] = max(0, 100 - 25 * f - 6 * w)
    fails = sum(1 for s in rep.get("slides") or [] for x in s.get("issues") or [] if x.get("severity") == "fail")
    fails += sum(1 for x in rep["content_issues"] if x["severity"] == "fail")
    warns = sum(1 for s in rep.get("slides") or [] for x in s.get("issues") or [] if x.get("severity") == "warn")
    warns += len(rep.get("deck_issues") or []) + sum(1 for x in rep["content_issues"] if x["severity"] == "warn")
    score = 0.35 * layout + 0.65 * found["score"]
    if any(x["severity"] == "fail" and x["rule"] in ("information", "coverage", "content_title")
           for x in rep["content_issues"] + [y for v in (found.get("slides") or {}).values() for y in v]):
        score = min(score, 49.0)
    rep.update(score=round(score, 1), score_layout=round(layout, 1), score_content=found["score"],
               fails=fails, warns=warns, ok=fails == 0, content=found.get("per"))
