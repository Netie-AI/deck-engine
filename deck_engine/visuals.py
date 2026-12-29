"""The catalogue of visuals: which forms can show the same content, how to turn one into another, and how to keep a deck varied.

A block is read into its matter (numbers with labels, or worded items), and every form that can carry that matter is made from
it. Nothing is rounded, dropped or added, so a swap needs no model and can be undone. `auto` forms say the same thing about the
content (a bar list and a dot list); the others change the claim a little (a chain drawn as a cycle) and are only offered.
"""
from __future__ import annotations

import copy
import re

TIME = re.compile(r"^\s*(?:(?:19|20)?\d\d\s*年|(?:19|20)\d\d(?:[-/.]\d{1,2}){0,2}\b|\d{1,2}\s*月|第\s*[\d一二三四五六七八九十]+\s*[周月季天]|[QWH]\d{1,2}\b|\d\dQ\d|\d{1,2}[-/]\d{1,2}\b|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|mon|tue|wed|thu|fri|week|day|month)\b)", re.I)
RATE = re.compile(r"[%/]|率|均|人均|每|ratio|rate|average|avg|per ", re.I)
AIM = re.compile(r"目标|计划|预算|基线|target|plan|budget|goal", re.I)

FAMILIES = {            # what the content says -> the words the planner uses, in both languages
    "trend": ("趋势", "how a figure moves over time"),
    "compare": ("对比", "which is larger, ranking, two groups side by side"),
    "share": ("占比", "parts of a whole"),
    "change": ("变化", "what moved a total from A to B, before and after"),
    "target": ("达成", "value against its target or plan"),
    "relation": ("关系", "two measures against each other, a 2x2 position"),
    "schedule": ("计划", "tasks with start and end, milestones"),
    "process": ("流程", "steps in order"),
    "roles": ("分工", "who does which step, who is responsible"),
    "decision": ("判断", "conditions that lead to different paths"),
    "structure": ("结构", "parts of a system, layers, an organisation"),
    "cause": ("原因", "causes of one problem"),
    "versus": ("二选一", "two options or two states, aspect by aspect"),
    "points": ("要点", "3 to 6 separate points"),
    "figures": ("数字", "2 to 6 key figures"),
    "detail": ("明细", "records with several attributes"),
}

# form: (families it serves, Chinese name, English name)
FORMS = {
    "column": (("trend", "compare"), "柱状图", "Columns"), "line": (("trend",), "折线图", "Line"), "area": (("trend",), "面积图", "Area"),
    "hbar": (("compare",), "条形图", "Bars"), "lollipop": (("compare",), "棒棒糖图", "Lollipop"), "grouped": (("compare",), "分组柱状图", "Grouped columns"),
    "radar": (("compare",), "雷达图", "Radar"), "tornado": (("compare", "versus"), "蝴蝶图", "Butterfly"),
    "donut": (("share",), "环形图", "Donut"), "treemap": (("share",), "矩形树图", "Treemap"), "waffle": (("share",), "华夫图", "Waffle"),
    "stacked": (("share", "trend"), "堆叠柱状图", "Stacked columns"), "stacked100": (("share",), "百分比堆叠", "100% stacked"), "pareto": (("compare", "share"), "帕累托图", "Pareto"),
    "waterfall": (("change",), "瀑布图", "Waterfall"), "dumbbell": (("change", "compare"), "哑铃图", "Dumbbell"), "slope": (("change",), "斜率图", "Slope"),
    "bullet": (("target",), "子弹图", "Bullet"), "tiles": (("figures",), "数字卡", "Figure tiles"), "rings": (("figures",), "数字圆环", "Figure rings"), "heat": (("detail", "compare"), "热力表", "Heat table"),
    "process": (("process",), "箭头流程", "Arrow chain"), "roadmap": (("process", "schedule"), "路线图", "Roadmap"), "stairs": (("process",), "阶梯图", "Stairs"),
    "timeline": (("process", "schedule"), "时间线", "Timeline"), "steps": (("process",), "步骤卡", "Step cards"), "numbered": (("process", "points"), "编号清单", "Numbered list"),
    "cycle": (("process",), "循环图", "Cycle"), "funnel": (("process",), "漏斗图", "Funnel"), "swimlane": (("roles", "process"), "泳道图", "Swimlane"),
    "cards": (("points",), "要点卡", "Cards"), "band": (("points",), "色带卡", "Band cards"), "icons": (("points",), "图标清单", "Icon list"), "mindmap": (("points", "structure", "cause"), "脑图", "Mind map"),
    "hub": (("structure", "points"), "中心辐射图", "Hub"), "pyramid": (("structure",), "金字塔", "Pyramid"), "onion": (("structure",), "同心圆", "Onion"), "layers": (("structure",), "分层图", "Layers"),
    "fishbone": (("cause",), "鱼骨图", "Fishbone"), "org": (("structure", "roles"), "组织图", "Tree"), "versus": (("versus",), "左右对照", "Face to face"),
    "table": (("detail",), "表格", "Table"),
}
# drawn as they are; they only turn into a table or a list
FIXED = {"gantt": ("schedule", "甘特图", "Gantt"), "decision": ("decision", "判断流程图", "Decision flow"), "scatter": ("relation", "散点图", "Scatter"), "bubble": ("relation", "气泡图", "Bubble"),
         "matrix": ("relation", "四象限", "2x2 matrix"), "venn": ("relation", "维恩图", "Venn"), "sankey": ("change", "桑基图", "Sankey"), "combo": ("trend", "组合图", "Combo"), "house": ("structure", "屋顶图", "House"),
         "arch": ("structure", "架构图", "Architecture"), "delta": ("change", "前后对比圆", "Before and after"), "big": ("figures", "大数字", "Big number"), "image": ("picture", "图片", "Picture")}
QUIET = {"table", "tiles", "callout", "text", "image", "big"}      # may stand on many pages


# ------------------------------------------------------------------ block -> form and matter

def form(b: dict) -> str:
    t = b.get("type")
    if t == "chart":
        k = b.get("chart") or "column"
        return "grouped" if k == "column" and len(b.get("series") or []) > 1 else k
    if t == "diagram":
        return b.get("diagram") or "process"
    if t == "kpis":
        return "rings" if b.get("style") == "ring" else "tiles"
    if t == "cards":
        return "steps" if b.get("connect") else "band" if b.get("style") == "band" else "cards"
    if t == "bullets":
        return "numbered" if b.get("style") == "numbered" else "icons"
    if t == "table":
        return "heat" if any(c.get("format") == "heat" for c in b.get("columns") or []) else "table"
    return {"timeline": "timeline", "events": "timeline", "big_number": "big"}.get(t, t or "")


def family(b: dict) -> str:
    f = form(b)
    return FORMS[f][0][0] if f in FORMS else FIXED[f][0] if f in FIXED else ""


def label(f: str, lang: str = "zh") -> str:
    x = FORMS.get(f) or FIXED.get(f)
    return x[1 if lang == "zh" else 2] if x else f


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    m = re.fullmatch(r"\s*([+-]?\d[\d,]*(?:\.\d+)?)\s*(%?)\s*", str(v or ""))
    if not m:
        return None
    x = float(m[1].replace(",", ""))
    return int(x) if x.is_integer() and "." not in m[1] else x


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _it(x, **k) -> dict:
    """One worded item: heading, text, points, and who / when when they are told apart."""
    if not isinstance(x, dict):
        x = {"label": x}
    pts = x.get("points") or x.get("items") or [c for c in x.get("children") or []]
    pts = [_s(p.get("label") or p.get("title") or p.get("text") if isinstance(p, dict) else p) for p in pts] if isinstance(pts, list) else []
    h, t = _s(x.get("title") or x.get("label") or x.get("h")), _s(x.get("text") or x.get("t") or x.get("sub"))
    return {"h": h or t, "t": t if h else "", "points": [p for p in pts if p], "when": _s(x.get("when")), "who": "", "n": _s(x.get("value")), "icon": x.get("icon"), **k}


def matter(b: dict) -> dict | None:
    """What a block says, without its form. None: this block has only one form."""
    t, f, base = b.get("type"), form(b), {"title": _s(b.get("title")), "takeaway": _s(b.get("takeaway"))}
    if t == "chart" and f in FORMS:
        ser = b.get("series") or [{"name": b.get("name", ""), "values": b.get("values") or []}]
        ser = [{"name": _s(s.get("name")), "values": [_num(v) for v in s.get("values") or []]} for s in ser if isinstance(s, dict)]
        if b.get("targets"):
            ser.append({"name": "目标", "values": [_num(v) for v in b["targets"]]})
        cats = [_s(c) for c in b.get("categories") or []]
        if len(cats) < 2 or not ser or any(len(s["values"]) != len(cats) for s in ser):
            return None
        return {**base, "kind": "numbers", "cats": cats, "series": ser, "unit": _s(b.get("unit")), "keep": {k: b[k] for k in ("decimals", "highlight", "source", "note", "totals", "target") if k in b}, "bridge": f == "waterfall", "aim": f == "bullet", "share": f in ("donut", "waffle", "stacked100", "pareto")}
    if t == "kpis":
        it = [x for x in b.get("items") or [] if isinstance(x, dict)]
        val, units = [_num(x.get("value")) for x in it], {_s(x.get("unit")) for x in it}
        return {**base, "kind": "numbers", "cats": [_s(x.get("label")) for x in it], "series": [{"name": "", "values": val}], "unit": units.pop() if len(units) == 1 else "", "keep": {}, "mixed": bool(units) or None in val or len({_s(x.get("value"))[-1:] == "%" for x in it}) > 1, "tiles": it}
    if t == "diagram" and f == "treemap":
        it = b.get("items") or []
        return {**base, "kind": "numbers", "cats": [_s(x.get("label")) for x in it], "series": [{"name": "", "values": [_num(x.get("value")) for x in it]}], "unit": _s(b.get("unit")), "keep": {}, "share": True}
    if t == "table":
        cols, rows = b.get("columns") or [], [r for r in b.get("rows") or [] if isinstance(r, dict)]
        if not 2 <= len(rows) <= 12 or len(cols) < 2:
            return None
        rest = cols[1:]
        val = [[_num(r.get(c["key"])) for r in rows] for c in rest]
        if all(v is not None for c in val for v in c) and len({_s(c.get("unit")) + str(c.get("format")) for c in rest}) == 1:
            return {**base, "kind": "numbers", "cats": [_s(r.get(cols[0]["key"])) for r in rows], "series": [{"name": _s(c.get("label")), "values": v} for c, v in zip(rest, val)], "unit": _s(rest[0].get("unit")) or ("%" if rest[0].get("format") == "pct" else ""), "keep": {}, "table": copy.deepcopy(b)}
        if len(rows) <= 8 and len(cols) <= 4 and not any(c.get("format") in ("mark", "status", "bar", "spark") for c in cols):
            return {**base, "kind": "words", "items": [_it({"label": r.get(cols[0]["key"])}, t=_s(r.get(cols[1]["key"])), points=[f"{_s(c.get('label'))}：{_s(r.get(c['key']))}" for c in cols[2:] if _s(r.get(c["key"]))]) for r in rows], "ordered": False, "center": "", "table": copy.deepcopy(b)}
        return None
    raw = {"process": "steps", "swimlane": "steps", "stairs": "stages", "roadmap": "phases", "cycle": "nodes", "pyramid": "levels", "funnel": "levels", "onion": "rings", "layers": "layers", "mindmap": "branches", "fishbone": "bones", "hub": "items"}
    key = raw.get(f, "items")
    if f == "org":
        root = b.get("root") or {}
        items, center = [_it(c) for c in root.get("children") or []], _s(root.get("label"))
    elif f == "versus":
        rows = [r for r in b.get("rows") or [] if isinstance(r, dict)]
        return {**base, "kind": "versus", "left": _s((b.get("left") or {}).get("title")), "right": _s((b.get("right") or {}).get("title")), "rows": [[_s(r.get("label")), _s(r.get("left")), _s(r.get("right"))] for r in rows]}
    elif t in ("cards", "bullets", "timeline", "events") or f in raw:
        if t == "cards" and (b.get("rows") or any(isinstance(x, dict) and x.get("chart") for x in b.get("items") or [])):
            return None
        items = [_it(x) for x in b.get(key) or []]
        c = b.get("center")
        center = _s(b.get("head") or (c.get("label") if isinstance(c, dict) else c))
    else:
        return None
    if f == "swimlane":
        lanes = [_s(x) for x in b.get("lanes") or []]
        for x, s in zip(items, b.get("steps") or []):
            w = s.get("lane")
            x["who"] = lanes[w] if isinstance(w, int) and 0 <= w < len(lanes) else _s(w)
    if len(items) < 2:
        return None
    return {**base, "kind": "words", "items": items, "center": center, "ordered": f in ("process", "swimlane", "stairs", "roadmap", "timeline", "steps", "numbered", "cycle", "funnel")}


# ------------------------------------------------------------------ which forms fit

def _long(m: dict) -> int:
    return max((len(x["t"]) + sum(map(len, x["points"])) for x in m["items"]), default=0)


def close(vals: list) -> bool:
    v = [x for x in vals if x is not None]
    return len(v) >= 3 and min(v) > 0 and min(v) / max(v) > .8 and min(v) != max(v)


def forms(m: dict | None, wide: float = 1.8) -> list[tuple[str, bool]]:
    """[(form, may be chosen without asking)] for this matter in a box of width/height `wide`; the best first."""
    if not m:
        return []
    out: list[tuple[str, bool]] = []
    add = lambda f, auto=True: out.append((f, auto))                 # noqa: E731
    if m["kind"] == "versus":
        return [("versus", True), ("table", True)]
    if m["kind"] == "numbers":
        n, k, vals = len(m["cats"]), len(m["series"]), [v for s in m["series"] for v in s["values"]]
        if m.get("mixed"):
            return [("tiles", True), *([("rings", True)] if n <= 5 else []), ("table", True)]
        full, pos = None not in vals, all(v is not None and v >= 0 for v in vals)
        when, name = sum(bool(TIME.match(c)) for c in m["cats"]) >= n * .8, m["unit"] + m["title"] + "".join(s["name"] for s in m["series"])
        tot = sum(v or 0 for v in m["series"][0]["values"])
        whole = pos and tot > 0 and (98 <= tot <= 102 if "%" in m["unit"] else not RATE.search(name)) and not when
        if m.get("bridge"):
            return [("waterfall", True), ("hbar", False), ("table", True)]
        if k == 2 and full and (m.get("aim") or AIM.search(m["series"][1]["name"])) and n <= 10:
            add("bullet")
        if when and full:
            if n >= 4 and k <= 6:
                add("line")
            if k == 1:
                add("column", n <= 16)
                if n >= 5:
                    add("area")
            elif pos and not RATE.search(name):
                add("stacked", False)
            if 1 < k <= 3 and n <= 8:
                add("grouped")
        elif k == 1:
            near = close(vals)                  # 96 against 99: bars from zero look the same, dots on a short axis do not
            if n <= 12:
                if near:
                    add("lollipop")
                add("hbar", not near)
                if not near:
                    add("lollipop")
            if n <= 10:
                add("column", not near)
            if whole and full:              # nobody says these are all the parts: a ring is offered, chosen only when it was one or adds up to 100%
                sure = bool(m.get("share")) or "%" in m["unit"]
                if n <= 6:
                    add("donut", sure)
                if 4 <= n <= 12:
                    add("treemap", sure)
                if n >= 5:
                    add("pareto", sure)
                if n <= 3 and "%" in m["unit"]:
                    add("waffle")
        elif full:
            if k <= 3 and n <= 8:
                add("grouped")
            if k == 2 and n <= 10:
                add("dumbbell", pos)
                if n <= 8:
                    add("slope", False)
                if pos:
                    add("tornado", False)
            if pos and not RATE.search(name) and k <= 5 and n <= 10:
                add("stacked", False)
                add("stacked100", False)
            if n <= 12:
                add("heat")
        if full and pos and 4 <= n <= 8 and k <= 3 and not when:
            add("radar", False)
        if k == 1 and n <= 6:
            add("tiles", False)
        if k == 1 and n <= 5 and not when:
            add("rings", False)
        add("table")
        return out
    n, long, pts = len(m["items"]), _long(m), any(x["points"] for x in m["items"])
    who, date = all(x["who"] for x in m["items"]), sum(bool(x["when"]) for x in m["items"]) >= n * .6
    if m["ordered"]:
        if who and 3 <= n <= 12 and wide > 1.4:
            add("swimlane")
        if date and n <= 7 and wide > 1.6:
            add("timeline")
        if 3 <= n <= 6 and long <= 60 and wide > 1.5:
            add("roadmap")
        if 2 <= n <= 5 and wide > 1.7:
            add("steps")
        if 3 <= n <= 5 and long <= 40 and not pts and wide > 1.3:
            add("stairs")
        if 3 <= n <= 7 and wide > (2.4 if n > 5 else 1.7):
            add("process")
        if n <= 8 and long <= 90:
            add("numbered")
        if 3 <= n <= 6 and long <= 40:
            add("cycle", False)
        if 3 <= n <= 6 and long <= 50:
            add("funnel", False)
    else:
        if n <= 6:
            add("cards")
        if 2 <= n <= 5 and wide > 1.5:
            add("band")
        if n <= 6 and long <= 90:
            add("icons")
        if 3 <= n <= 8 and long <= 70:
            add("mindmap", bool(m["center"]))
        if 6 <= n <= 10 and long <= 40 and all(len(x["h"]) <= 8 for x in m["items"]):
            add("hub", bool(m["center"]))
        if 3 <= n <= 8 and long <= 60:
            add("fishbone", False)
        if 3 <= n <= 5 and long <= 50:
            add("pyramid", False)
            add("onion", False)
        if 2 <= n <= 7 and m["center"] and long <= 40 and wide > 1.3:
            add("org", False)
        if n <= 5 and pts:
            add("layers", False)
        if 3 <= n <= 6 and wide > 1.7:
            add("steps", False)
    add("table")
    return out


# ------------------------------------------------------------------ matter -> block

def _join(parts) -> str:
    """Short lines as one text, with the stop of their language and never two stops in a row."""
    out = ""
    for p in (str(p).strip() for p in parts):
        if p.rstrip("。.；;") in out:                # the text said again as a point
            continue
        if p and out:
            out += " " if out[-1] in ".!?;:" else "" if out[-1] in "。！？；：" else "；" if any("\u3400" < c < "\u9fff" for c in out + p) else "; "
        out += p
    return out


def _show(v, d=None) -> str:
    return "" if v is None else f"{v:,.{d}f}" if isinstance(d, int) else f"{v:,}" if isinstance(v, int) or float(v).is_integer() else f"{v:,.10g}"


def _dec(vals) -> int:
    return max((len(f"{v:.6f}".rstrip("0").split(".")[1]) for v in vals if isinstance(v, float)), default=0)


def make(f: str, m: dict) -> dict:
    head = {k: m[k] for k in ("title", "takeaway") if m.get(k)}
    if m["kind"] == "versus":
        if f == "versus":
            return {"type": "diagram", "diagram": "versus", **head, "left": {"title": m["left"]}, "right": {"title": m["right"]}, "rows": [dict(zip(("label", "left", "right"), r)) for r in m["rows"]]}
        return {"type": "table", **head, "columns": [{"key": "a", "label": ""}, {"key": "b", "label": m["left"]}, {"key": "c", "label": m["right"]}], "rows": [dict(zip("abc", r)) for r in m["rows"]]}
    if m["kind"] == "numbers":
        return _numbers(f, m, head)
    it = m["items"]
    said = lambda x: _join([x["t"], *x["points"]])                                    # noqa: E731
    lines = lambda x: [p for p in (x["t"], *x["points"]) if p]                        # noqa: E731
    d = {"type": "diagram", "diagram": f, **head}
    if f in ("cards", "band", "steps"):
        body = [{k: v for k, v in {"title": x["h"], "text": x["t"], "points": x["points"] or None, "icon": x["icon"], "tag": x["when"] or x["who"] or None}.items() if v} for x in it]
        return {"type": "cards", **head, "style": "band" if f == "band" else "top" if f == "steps" else "outline", "items": body, **({"connect": "arrow", "numbered": True} if f == "steps" else {"numbered": True} if m["ordered"] else {})}
    if f in ("numbered", "icons"):
        return {"type": "bullets", **head, "style": "numbered" if f == "numbered" else "dot", "cards": f == "icons", "items": [{k: v for k, v in {"title": x["h"], "text": said(x), "icon": None if f == "numbered" else x["icon"], "value": x["when"] or None}.items() if v} for x in it]}
    if f == "timeline":
        return {"type": "timeline", **head, "items": [{"when": x["when"] or str(i), "title": x["h"], "text": said(x)} for i, x in enumerate(it, 1)]}
    if f == "process":
        return {**d, "steps": [{"label": x["h"], **({"items": lines(x)} if lines(x) else {}), **({"icon": x["icon"]} if x["icon"] else {})} for x in it]}
    if f == "roadmap":
        return {**d, "phases": [{"when": x["when"] or x["who"] or str(i), "label": x["h"], "items": lines(x)} for i, x in enumerate(it, 1)]}
    if f == "stairs":
        return {**d, "stages": [{"label": x["h"], "text": said(x)} for x in it]}
    if f == "cycle":
        return {**d, "nodes": [{"label": x["h"], "text": said(x)} for x in it], **({"center": m["center"]} if m["center"] else {})}
    if f in ("funnel", "pyramid"):
        return {**d, "levels": [{"label": x["h"], "text": said(x)} for x in it]}
    if f == "onion":
        return {**d, "rings": [{"label": x["h"], "text": said(x)} for x in it]}
    if f == "layers":
        return {**d, "layers": [{"label": x["h"], "items": lines(x) or [x["h"]]} for x in it]}
    if f == "swimlane":
        lanes = list(dict.fromkeys(x["who"] for x in it))
        return {**d, "lanes": lanes, "steps": [{"label": x["h"], "lane": lanes.index(x["who"]), **({"text": said(x)} if said(x) else {})} for x in it]}
    if f == "mindmap":
        return {**d, "center": m["center"] or m["title"], "branches": [{"label": x["h"], "items": lines(x)} for x in it]}
    if f == "fishbone":
        return {**d, "head": m["center"] or m["title"], "bones": [{"label": x["h"], "items": lines(x)} for x in it]}
    if f == "org":
        return {**d, "root": {"label": m["center"] or m["title"], "children": [{"label": x["h"], "children": [{"label": p} for p in lines(x)]} for x in it]}}
    if f == "hub":
        return {**d, "center": {"label": m["center"] or m["title"]}, "sectors": [{"label": x["h"]} for x in it], "items": [{"title": x["h"], "text": said(x)} for x in it]}
    if m.get("table"):
        return copy.deepcopy(m["table"])
    pts, zh = max(len(x["points"]) for x in it), any("\u3400" < c < "\u9fff" for x in it for c in x["h"])
    cols, names = [{"key": "h", "label": "项目" if zh else "Item"}], {"when": ("时间", "When"), "who": ("负责", "Who"), "t": ("内容", "What")}
    cols += [{"key": k, "label": names[k][0 if zh else 1]} for k in ("when", "who", "t") if any(x[k] for x in it)]
    if pts:
        cols.append({"key": "p", "label": "说明" if zh else "Detail"})
    return {"type": "table", **head, "columns": cols, "rows": [{"h": x["h"], "when": x["when"], "who": x["who"], "t": x["t"], "p": _join(x["points"])} for x in it]}


def _numbers(f: str, m: dict, head: dict) -> dict:
    vals, keep = [v for s in m["series"] for v in s["values"] if v is not None], dict(m.get("keep") or {})
    dec = keep.pop("decimals", None)
    dec = _dec(vals) if dec is None else dec
    if f in ("tiles", "rings"):
        items = m.get("tiles") or [{"label": c, "value": _show(v, dec), **({"unit": m["unit"]} if m["unit"] else {})} for c, v in zip(m["cats"], m["series"][0]["values"])]
        return {"type": "kpis", **head, "style": "ring" if f == "rings" else "card", "items": copy.deepcopy(items)}
    if f in ("table", "heat"):
        if m.get("table") and f == form(m["table"]):
            return copy.deepcopy(m["table"])
        if m.get("mixed"):
            return {"type": "table", **head, "columns": [{"key": "c", "label": ""}, {"key": "v", "label": "数值", "align": "right"}, {"key": "n", "label": "说明"}], "rows": [{"c": _s(x.get("label")), "v": _s(x.get("value")) + _s(x.get("unit")), "n": _s(x.get("foot") or x.get("delta"))} for x in m["tiles"]]}
        cols = [{"key": "c", "label": ""}] + [{"key": f"v{i}", "label": (s["name"] or m["title"] or "数值")[:16], "format": "heat" if f == "heat" else "num", "decimals": dec, **({"unit": m["unit"]} if m["unit"] else {})} for i, s in enumerate(m["series"])]
        return {"type": "table", **head, "columns": cols, "rows": [{"c": c, **{f"v{i}": s["values"][j] for i, s in enumerate(m["series"])}} for j, c in enumerate(m["cats"])]}
    unit = {"unit": m["unit"]} if m["unit"] else {}
    if f == "treemap":
        return {"type": "diagram", "diagram": "treemap", **head, **unit, "items": [{"label": c, "value": v} for c, v in zip(m["cats"], m["series"][0]["values"])]}
    out = {"type": "chart", "chart": "column" if f == "grouped" else f, **head, "categories": list(m["cats"]), **unit, "decimals": dec, **{k: v for k, v in keep.items() if k in ("source", "note") or k == "totals" and f == "waterfall" or k == "highlight" and f in ("column", "hbar", "lollipop", "donut", "waterfall") or k == "target" and f in ("column", "line", "hbar")}}
    if f == "bullet" and len(m["series"]) == 2:
        return {**out, "values": list(m["series"][0]["values"]), "targets": list(m["series"][1]["values"])}
    if f in ("hbar", "lollipop") and not m.get("bridge") and "highlight" not in keep:         # a ranking reads from the top
        order = sorted(range(len(m["cats"])), key=lambda i: -(m["series"][0]["values"][i] or 0))
        return {**out, "categories": [m["cats"][i] for i in order], "values": [m["series"][0]["values"][i] for i in order]}
    if len(m["series"]) == 1:
        return {**out, "values": list(m["series"][0]["values"])}
    return {**out, "series": copy.deepcopy(m["series"])}


def swap(b: dict, f: str) -> dict:
    """The same content as form f. ValueError when it cannot carry it."""
    if f == form(b):
        return copy.deepcopy(b)
    m = matter(b)
    if f not in [x for x, _ in forms(m, 9)]:
        raise ValueError(f"this content cannot be shown as {f}")
    new = make(f, m)
    return {**new, **{k: b[k] for k in ("col", "col_weight", "weight", "across", "src", "morph") if k in b}}


def options(b: dict, wide: float = 1.8, lang: str = "zh") -> list[dict]:
    """Every form this block can take, the present one first."""
    now, got = form(b), forms(matter(b), wide)
    names = [now] + [f for f, _ in sorted(got, key=lambda x: not x[1]) if f != now]
    return [{"form": f, "label": label(f, lang), "now": f == now} for f in names]


# ------------------------------------------------------------------ variety

def vary(pages: list[list[tuple[dict, float]]], seed: int = 0, most: int = 2) -> list[dict]:
    """pages: the blocks of each page with the width/height of their boxes; changed in place where a form comes back too
    often: twice in a row, or more than `most` times in the deck. Returns what was changed."""
    used: dict[str, int] = {}
    last: set[str] = set()
    out = []
    for n, page in enumerate(pages):
        here: set[str] = set()
        for b, wide in page:
            f = form(b)
            if f not in QUIET and f in FORMS and (f in last or f in here or used.get(f, 0) >= most):
                may = [x for x, auto in forms(matter(b), wide) if auto and x != f and x not in here and x not in last]
                may = [x for x in may if x not in QUIET] or [x for x in may if x == "table" and used.get("table", 0) < len(pages) / 2]
                if may:
                    low = min(used.get(x, 0) for x in may)
                    may = [x for x in may if used.get(x, 0) == low]
                    if low < used.get(f, 0) or f in last:
                        g = may[(seed + n) % len(may)]
                        new = swap(b, g)
                        b.clear()
                        b.update(new)
                        out.append({"page": n + 1, "was": f, "now": g})
                        f = g
            here.add(f)
            used[f] = used.get(f, 0) + 1
        last = {f for f in here if f not in QUIET}
    return out


# ------------------------------------------------------------------ what a writer is told

SHAPES = {              # form: the fields a writer gives. Short on purpose; the engine sets every size and colour.
    "column": '{"type":"chart","chart":"column","title":"","unit":"","categories":[""],"values":[0]} or "series":[{"name":"","values":[0]}] for 2 or 3 groups',
    "line": '{"type":"chart","chart":"line","title":"","unit":"","categories":["1月"],"series":[{"name":"","values":[0]}]}',
    "hbar": '{"type":"chart","chart":"hbar","title":"","unit":"","categories":[""],"values":[0]} ranking, 3 to 12 bars',
    "donut": '{"type":"chart","chart":"donut","title":"","unit":"","categories":[""],"values":[0]} parts of one whole, 2 to 6',
    "stacked": '{"type":"chart","chart":"stacked","title":"","unit":"","categories":[""],"series":[{"name":"","values":[0]}]}',
    "waterfall": '{"type":"chart","chart":"waterfall","title":"","unit":"","categories":["start","change","end"],"values":[0],"totals":[0,2]} signed changes between two totals',
    "dumbbell": '{"type":"chart","chart":"dumbbell","title":"","unit":"","categories":[""],"series":[{"name":"before","values":[0]},{"name":"after","values":[0]}]}',
    "bullet": '{"type":"chart","chart":"bullet","title":"","unit":"","categories":[""],"values":[0],"targets":[0]}',
    "radar": '{"type":"chart","chart":"radar","title":"","categories":[""],"series":[{"name":"","values":[0]}]} 4 to 8 scores on one scale',
    "gantt": '{"type":"chart","chart":"gantt","title":"","categories":["task"],"start":[1],"end":[2],"ticks":[{"at":1,"label":"第1周"}]} a milestone has end = start',
    "scatter": '{"type":"chart","chart":"scatter","title":"","x_label":"","y_label":"","points":[{"label":"","x":0,"y":0}],"quadrants":true}',
    "sankey": '{"type":"chart","chart":"sankey","title":"","unit":"","flows":[{"from":"","to":"","value":0}]}',
    "tiles": '{"type":"kpis","items":[{"label":"","value":"","unit":"","foot":"","icon":""}]} 2 to 6 figures',
    "process": '{"type":"diagram","diagram":"process","title":"","steps":[{"label":"","items":["",""],"icon":""}]} 3 to 7 short steps',
    "swimlane": '{"type":"diagram","diagram":"swimlane","title":"","lanes":["role"],"steps":[{"label":"","text":"","lane":0,"check":false}]} who does which step, 4 to 12 steps',
    "roadmap": '{"type":"diagram","diagram":"roadmap","title":"","phases":[{"when":"","label":"","items":[""],"current":false}]} 3 to 6 phases',
    "stairs": '{"type":"diagram","diagram":"stairs","title":"","stages":[{"label":"","text":""}]} 3 to 5 levels that build on each other',
    "timeline": '{"type":"timeline","title":"","items":[{"when":"","title":"","text":""}]} dated events, 3 to 7',
    "cycle": '{"type":"diagram","diagram":"cycle","title":"","center":"","nodes":[{"label":"","text":""}]} only what really repeats, 3 to 6',
    "funnel": '{"type":"diagram","diagram":"funnel","title":"","levels":[{"label":"","text":""}]} each stage keeps fewer than the one before',
    "decision": '{"type":"diagram","diagram":"decision","title":"","nodes":[{"id":"a","label":"","text":"","kind":"start|step|check|end"}],"edges":[{"from":"a","to":"b","label":"是"}]} 4 to 12 nodes',
    "org": '{"type":"diagram","diagram":"org","title":"","root":{"label":"","sub":"","children":[{"label":"","sub":"","children":[]}]}} up to 3 levels',
    "layers": '{"type":"diagram","diagram":"layers","title":"","layers":[{"label":"","items":["",""]}]} 3 to 5 layers of a system',
    "house": '{"type":"diagram","diagram":"house","title":"","rows":[{"label":"目标","items":[{"title":"","text":""}]}]} goal on top, foundation below',
    "pyramid": '{"type":"diagram","diagram":"pyramid","title":"","levels":[{"label":"","text":""}]} 3 to 5, the top one matters most',
    "onion": '{"type":"diagram","diagram":"onion","title":"","rings":[{"label":"","text":""}]} from the outside in, 3 to 5',
    "mindmap": '{"type":"diagram","diagram":"mindmap","title":"","center":"","branches":[{"label":"","items":["",""]}]} 4 to 8 branches',
    "fishbone": '{"type":"diagram","diagram":"fishbone","title":"","head":"the problem","bones":[{"label":"","items":["",""]}]} 3 to 8 causes',
    "matrix": '{"type":"diagram","diagram":"matrix","title":"","x_label":"","y_label":"","items":[{"title":"","text":""}]} exactly 4: top left, top right, bottom left, bottom right',
    "venn": '{"type":"diagram","diagram":"venn","title":"","sets":[{"label":"","items":[""]}],"overlap":{"label":"","items":[""]}} 2 or 3 sets',
    "versus": '{"type":"diagram","diagram":"versus","title":"","left":{"title":""},"right":{"title":""},"rows":[{"label":"aspect","left":"","right":""}]} 3 to 8 rows',
    "marks": '{"type":"table","title":"","columns":[{"key":"a","label":""},{"key":"b","label":"","format":"mark"}],"rows":[{"a":"","b":"R"}]} R A C I, or \u25cf \u25cb \u2713 \u2717, per role or option',
    "cards": '{"type":"cards","title":"","items":[{"title":"","value":"","unit":"","text":"","points":["",""],"icon":""}]} 2 to 6; value only when the point has a figure',
    "icons": '{"type":"bullets","title":"","items":[{"title":"","text":"","icon":""}]} 3 to 6',
    "table": '{"type":"table","title":"","columns":[{"key":"a","label":"","format":"text|num|pct|status|delta","unit":""}],"rows":[{"a":""}]} up to 6 columns, 9 rows; numbers as numbers',
}
PER_FAMILY = {
    "trend": ("line", "column", "stacked"), "compare": ("hbar", "column", "radar", "table"), "share": ("donut", "stacked", "hbar"), "change": ("waterfall", "dumbbell", "sankey"), "target": ("bullet", "table"),
    "relation": ("matrix", "scatter"), "schedule": ("roadmap", "timeline"), "process": ("roadmap", "stairs", "timeline", "process", "cycle", "funnel"), "roles": ("swimlane", "org"),
    "decision": ("decision",), "structure": ("layers", "org", "mindmap", "house", "pyramid", "onion"), "cause": ("fishbone", "mindmap"), "versus": ("versus", "table"), "points": ("cards", "icons", "mindmap"),
    "figures": ("tiles",), "detail": ("table",),
}


def told(fams, avoid=(), full: bool = False) -> str:
    """The forms of these families with their fields, for a prompt. `avoid`: forms the neighbour pages have."""
    names = list(dict.fromkeys(f for k in fams for f in PER_FAMILY.get(k, ())))
    names = [f for f in names if f not in avoid] or names
    names += [f for f in (SHAPES if full else ("cards", "table", "tiles")) if f not in names]
    return "\n".join(f"- {f}: {SHAPES[f]}" for f in names)


def families_told() -> str:
    return "; ".join(f"{k} = {v[1]}" for k, v in FAMILIES.items())
