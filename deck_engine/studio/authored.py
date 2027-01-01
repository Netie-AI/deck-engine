"""华为密排: finished dense pages used as forms. The design is already drawn; a model only fills in words and figures.

Why: the front page writer is asked for 250 to 450 characters and 2 to 4 blocks and is never told about icons, change
badges, highlights, targets or chart notes, so no model can write a page like examples/hw-iron-triangle.json (497 to 711
characters) with it. Here each authored page is a form: same blocks, same fields, a length for every box.

    python -m deck_engine.studio.authored forms                 the pages, what each is for and the facts it needs
    python -m deck_engine.studio.authored blank problems        the empty form a model (or a person) fills in

`write(form, facts, ask, sets)` asks, fills, checks and sends back only what is wrong. Nothing of the sample's words or
figures can stay: a box nobody filled is dropped, never shown with the old text. A figure that is not in the data is
reported and the page is not ok. `ask(system, prompt) -> dict`: any model; none is chosen here.
"""
from __future__ import annotations

import copy
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

from .. import schema
from ..blocks import TONES
from ..icons import NAMES as ICONS
from ..util import is_cjk, plain
from . import trace

SAMPLE = Path(__file__).resolve().parents[2] / "examples" / "hw-iron-triangle.json"
# id: (slide number in the sample, what the page is for, the facts it needs)
FORMS = {
    "summary": (2, "一页讲完：5 个关键数、做对什么、还差什么、请求决策", "3 到 5 个指标的现值和对比值"),
    "causes": (3, "原因排名：哪几类占大头，各自怎么发生", "各类原因的数量或占比"),
    "roles": (4, "三个角色围着一件事，谁对什么负责", "角色、人数、职责、时限"),
    "flow": (5, "端到端流程加四个抓手", "每一步的主责、输出和时限"),
    "rhythm": (6, "例会日历和闭环率走势", "会议清单和按期的闭环率"),
    "scorecard": (7, "指标矩阵加达成率", "每个指标的目标和实际"),
    "trend": (9, "两条走势并排，说清何时变、为何变", "两个指标各 4 期以上"),
    "case": (10, "一个案例：背景、三步、结果", "一个客户或站点的过程和结果"),
    "versus": (11, "两个对象逐项对比", "同一口径下两边的数"),
    "problems": (12, "三个问题，各带一张小图、根因和对策", "三个问题各自的数据"),
    "plan": (13, "下一阶段目标和四件事", "目标值、四项行动、负责人和时间"),
}
DESIGN = {"type", "layout", "chart", "diagram", "style", "format", "col", "col_weight", "cols", "weight", "card", "tone", "good",
          "value_labels", "all_accent", "connect", "at", "ring", "align", "better", "widths", "width", "rank",
          "variant", "numbered", "legend", "labels", "stacked", "dashed", "panel", "tint", "across", "span", "height", "down_color", "up_color", "total_color", "links"}
POINTS = {"highlight", "highlight_rows", "highlight_top", "active", "delta", "notes", "target", "totals", "y_min", "y_max"}     # they point into the data: the writer gives them or they go
OWN_DATA = {"scatter": "points", "bubble": "points", "gantt": "start"}        # charts that carry no values, and what they carry
SYSTEM = """You fill in one finished page of a work presentation. The design is fixed; you give the words and figures.
Language: LANG. Plain words, result first, no slogans, no long dashes.
You get the page as JSON. "<=24" means a text of at most 24 characters (a Chinese character counts 1, a Latin letter or digit half). 0 means a number.
- Return the same JSON with every box filled from the facts. Keep keys and nesting. A list may be shorter than shown, never longer. A table row is a list in the order of the columns.
- Every figure stands in the facts or is a plain sum, share or difference of them. No figure for a box: leave the box out. Never invent one.
- "title" is a full sentence with the result; put ==marks== round the one figure that matters. Keep the page title's subject and both ends of every from-to figure. Never cut a title or a KPI foot in the middle of a phrase.
- "icon": one of the names listed. "highlight": positions in the list, from 0. "delta" {"from","to"}: positions of two columns. "notes": [{"at", "text"}]. "target": {"value", "label"}, only a target the facts state.
- "totals": positions of the bars that are totals, from 0. "total" of a table: a list in the order of the columns.
- a status column has "tones": {the word in the cell: "good" | "warn" | "bad" | "neutral"}.
- "good": false when the arrow going down is the good news.
JSON only."""


@lru_cache(maxsize=1)
def _sample() -> dict:
    return json.loads(SAMPLE.read_text("utf-8"))


def form(name: str | dict) -> dict:
    """A page of the sample by name, or a page the bank learned (formbank), given as the slide itself."""
    return copy.deepcopy(name if isinstance(name, dict) else _sample()["slides"][FORMS[name][0] - 1])


def fixed(k: str, v) -> bool:
    """Part of the design. A small chart inside a card is not: it sits under a design key and holds the sample's figures."""
    return k in DESIGN and not isinstance(v, dict)


def size(t) -> float:
    return sum(1.0 if is_cjk(ch) else 0.5 for ch in plain(t))


def room(t: str) -> int:
    """The length a box takes: what the authored page put there and a little more."""
    return max(6, round(size(t) * 1.15 + 1))


def peers(t: list) -> list:
    """Boxes in a row are the same size, so each takes the longest text any of them has."""
    if not t or not all(isinstance(x, dict) for x in t):
        return t
    most = {k: max((x[k] for x in t if isinstance(x.get(k), str)), key=size, default=None) for k in {k for x in t for k in x} - {"icon"} - DESIGN}
    out = [{k: most.get(k) if isinstance(v, str) and most.get(k) else v for k, v in x.items()} for x in t]
    for x in out:                                    # a badge one tile has, every tile may have
        x.update({k: most[k] for k in ("delta", "foot") if most.get(k) and k not in x})
    return out


def blank(o, key: str = ""):
    """The form as the writer sees it."""
    if isinstance(o, dict) and o.get("type") == "table":       # a row is a list in the order of the columns: no hidden keys to guess
        return {**{k: blank(v, k) if not fixed(k, v) else v for k, v in o.items() if k not in ("rows", "columns", "total")},
                **({"total": [blank(o["total"].get(c["key"]), "") for c in o["columns"]]} if isinstance(o.get("total"), dict) else {}),
                "columns": [{k: v if k in DESIGN or k == "tones" else blank(v, k) for k, v in c.items() if k != "key"} for c in o["columns"]],
                "rows": [[blank(r.get(c["key"]), "") for c in o["columns"]] for r in o["rows"]]}
    if isinstance(o, dict):
        return {k: v if fixed(k, v) and k != "good" else blank(v, k) for k, v in o.items() if k not in ("tab", "key")}
    if isinstance(o, list):
        return [blank(x, key) for x in (o if key == "blocks" else peers(o))]      # blocks are not peers: fill() measures each by itself
    if isinstance(o, bool) or o is None:
        return o
    if isinstance(o, (int, float)):
        return 0
    return "icon name" if key == "icon" else f"<={room(o)}"


def _table(t: dict, g: dict, path: str, bad: list) -> dict | None:
    cols = [c for c in g.get("columns") or [] if isinstance(c, dict) and str(c.get("label") or "").strip()][:len(t["columns"])]
    rows = [r for r in g.get("rows") or [] if isinstance(r, (dict, list))][:len(t["rows"])]
    if len(cols) < 2 or not rows:
        bad.append(f"{path}: a table needs columns with labels and rows")
        return None
    out = {k: v for k, v in t.items() if k in DESIGN}
    out["columns"] = []
    for i, c in enumerate(cols):
        was = t["columns"][i]
        out["columns"].append({**{k: v for k, v in was.items() if k in DESIGN}, "key": f"c{i}", "label": str(c["label"]), **({"unit": str(c["unit"])} if c.get("unit") else {})})
        if c.get("format"):
            out["columns"][-1]["format"] = c["format"]
        tones = {str(k): v for k, v in (c.get("tones") if isinstance(c.get("tones"), dict) else {}).items() if v in TONES}
        if tones:
            out["columns"][-1]["tones"] = tones
    out["rows"] = []
    for r in rows:
        cells = r if isinstance(r, list) else [r.get(c.get("key") or t["columns"][i]["key"], r.get(c["label"], r.get(f"c{i}"))) for i, c in enumerate(cols)]
        out["rows"].append({f"c{i}": v for i, v in enumerate(cells[:len(cols)]) if v is not None})
    if sum(1 for r in out["rows"] if len(r) > 1) < len(out["rows"]):
        bad.append(f"{path}: a table row came back empty; give each row as a list in the order of the columns")
        out["rows"] = [r for r in out["rows"] if len(r) > 1]
        if not out["rows"]:
            return None
    for i, c in enumerate(out["columns"]):      # a number format over words would draw nothing
        if c.get("format") in ("num", "pct", "delta", "bar", "heat") and any(not isinstance(r.get(f"c{i}"), (int, float, type(None))) for r in out["rows"]):
            c.pop("format")
    for i, c in enumerate(out["columns"]):      # "+47,000%": a difference put in a percent column passes as a figure and says something false
        if "%" not in str(c.get("unit") or "") and c.get("format") != "pct" and not (c.get("format") == "delta" and not c.get("unit")):      # a delta without a unit is drawn in %
            continue
        for r in out["rows"]:
            v, others = r.get(f"c{i}"), [x for k, x in r.items() if k != f"c{i}" and isinstance(x, (int, float)) and abs(x) > 100]
            if isinstance(v, (int, float)) and abs(v) > 100 and any(abs(abs(x - y) - abs(v)) < 1e-6 * abs(v) for x in others for y in others):
                bad.append(f"{path}.columns[{i}]: {v:g} is a difference, not a percentage; give the percentage or leave the unit out")
                c.pop("unit", None)
                c["format"] = "num"
                break
    for k in ("title", "note", "takeaway"):
        if str(g.get(k) or "").strip():
            out[k] = str(g[k])
    tot = g.get("total")
    if isinstance(t.get("total"), dict) and isinstance(tot, list) and any(v not in (None, "") for v in tot):
        out["total"] = {f"c{i}": v for i, v in enumerate(tot[:len(cols)]) if v is not None and not str(v).startswith("<=")}
    if isinstance(g.get("highlight_rows"), list):
        out["highlight_rows"] = [i for i in g["highlight_rows"] if isinstance(i, int) and 0 <= i < len(rows)]
    return out


def fill(t, g, path: str = "", bad: list | None = None, key: str = ""):
    """The form with the writer's words in it -> the slide. `bad` collects what has to go back."""
    bad = [] if bad is None else bad
    if isinstance(t, dict):
        g = g if isinstance(g, dict) else {}
        if t.get("type") == "table":
            return _table(t, g, path, bad)
        out = {}
        for k, v in t.items():
            if k == "good":
                if g.get(k) is False:
                    out[k] = False
            elif fixed(k, v):
                out[k] = v
            elif k in ("tab", "key") or (k in POINTS and k not in g):
                continue
            else:
                x = (None if str(g[k]).startswith("<=") else g[k]) if k in POINTS else fill(v, g.get(k), f"{path}.{k}" if path else k, bad, k)
                if x not in (None, "", [], {}):
                    out[k] = x
        if t.get("type") == "chart":
            own = OWN_DATA.get(out.get("chart"))
            if own:
                if len(out.get(own) or []) < 2:
                    bad.append(f"{path}: this chart needs its {own}, at least 2")
                    return None
                return out
            rows = [x.get("values") or [] for x in out["series"]] if out.get("series") else [out.get("values") or []]
            vals = [v for x in rows for v in x]
            out.pop("decimals", None)           # as many as the figures have: 93.6 must not be drawn as 94
            if any(isinstance(v, float) and not v.is_integer() for v in vals):
                out["decimals"] = 1 if all(round(v, 1) == round(v, 4) for v in vals) else 2
            n = len(out.get("categories") or [])
            if n < 2 or any(len(x) != n for x in rows):
                bad.append(f"{path}: a chart needs as many values as categories, at least 2")
                return None
            nums = [v for v in vals if isinstance(v, (int, float))]
            if "y_min" in out and not (isinstance(out["y_min"], (int, float)) and nums and 0 < out["y_min"] <= min(nums)):
                out.pop("y_min")                # a 0 left from the form draws 90 to 94 as a flat line; the engine picks the scale
            if "y_max" in out and not (isinstance(out["y_max"], (int, float)) and nums and out["y_max"] >= max(nums)):
                out.pop("y_max")
            hl = out.get("highlight")
            if hl is not None:
                out["highlight"] = [i for i in hl if isinstance(i, int) and 0 <= i < n] if isinstance(hl, list) else []
            if "delta" in out and not (isinstance(out["delta"], dict) and all(isinstance(out["delta"].get(e), int) and 0 <= out["delta"][e] < n for e in ("from", "to"))):
                out.pop("delta")
            if "totals" in out:
                out["totals"] = [i for i in out["totals"] if isinstance(i, int) and 0 <= i < n] if isinstance(out["totals"], list) else []
            if "notes" in out:
                out["notes"] = [x for x in out["notes"] if isinstance(x, dict) and isinstance(x.get("at"), int) and 0 <= x["at"] < n and x.get("text")]
        if t.get("type") in ("cards", "kpis", "bullets", "events") and not (out.get("items") or out.get("rows")):
            bad.append(f"{path}: nothing was given for this block")
            return None
        return out
    if isinstance(t, list):
        g = g if isinstance(g, list) else []
        if len(g) > len(t) and key not in ("categories", "values"):
            bad.append(f"{path}: {len(g)} items, room for {len(t)}")
        t = peers(t) if key != "blocks" else t
        most = max(12, len(t)) if key in ("categories", "values") else len(t)
        got = [fill(t[min(i, len(t) - 1)], x, f"{path}[{i}]", bad, key) for i, x in enumerate(g[:most])]
        return [x for x in got if x not in (None, "", {})]
    if isinstance(t, bool):
        return g if isinstance(g, bool) else None
    if isinstance(t, (int, float)):
        return g if isinstance(g, (int, float)) and not isinstance(g, bool) else None
    if g is None or isinstance(g, (dict, list)):
        return None
    g = str(g).strip()
    if key == "icon":
        return g if g in ICONS else None
    if g.startswith("<=") or g == "icon name":
        return None
    if size(g) > room(t):
        bad.append(f"{path}: {size(g):g} characters, room for {room(t)}: {g[:30]}")
    if size(t) >= 6 and g == t:
        bad.append(f"{path}: the sample's own words")
        return None
    return g


def check(name: str | dict, got: dict, sets: dict | None = None, brief: str = "") -> tuple[dict, list[str]]:
    """-> (slide, what is wrong). An empty list: every box fits and every figure is in the data."""
    bad: list[str] = []
    t = form(name)
    s = fill(t, got, "", bad)
    s["blocks"] = [b for b in s.get("blocks") or [] if b]
    if len(s["blocks"]) < len(t.get("blocks") or []):
        s.pop("links", None)                     # an arrow must not point at a block that went
    if not s.get("title"):
        bad.append("title: missing")
    if isinstance(name, dict):                   # a learned page may hold a block this file has never seen: the engine has the last word
        bad += [e.replace("slides[0].", "") for e in schema.validate(deck([s], {"title": "t"}))]
    if sets is not None:
        bad += [f"{x['path']}: {x['figure']} is not in the data" for x in trace.check({"slides": [s]}, sets, brief)]
    return s, bad


def cut(slide: dict, faults: list[str]) -> list[str]:
    """Take out every box whose figure was not proved, so none is ever shown. -> what was taken out. A title is never cut:
    a page whose title is not proved stays a page with a fault."""
    gone = []
    for f in faults:
        path, _, why = f.partition(": ")
        if not why.endswith("is not in the data") or path in ("title", ""):
            continue
        steps = [int(x) if x.isdigit() else x for x in re.findall(r"[^.\[\]]+", path)]
        at = slide
        try:
            for k, x in enumerate(steps[:-1]):
                at = at[x]
                if isinstance(at, dict) and at.get("type") == "chart" and steps[k + 1] in ("values", "series"):
                    at["_cut"] = True                # one wrong point and the whole chart is wrong
                    break
            else:
                at[steps[-1]] = None if isinstance(at, list) else ""
        except (KeyError, IndexError, TypeError):
            continue
        gone.append(f"taken out, not in the data: {path} {why.split(' ')[0]}")

    def tidy(o):
        if isinstance(o, list):
            return [y for y in (tidy(x) for x in o) if y not in (None, "", {}, [])]
        if isinstance(o, dict):
            if o.get("_cut"):
                return None
            return {k: y for k, y in ((k, tidy(v)) for k, v in o.items()) if y not in (None, "")}
        return o
    if gone:
        slide["blocks"] = tidy(slide.get("blocks") or [])
        for k in ("subtitle", "message"):
            if slide.get(k) == "":
                slide.pop(k)
    return gone


def write(name: str | dict, facts: str, ask, sets: dict | None = None, brief: str = "", lang: str = "Simplified Chinese", rounds: int = 2, what: str = "") -> tuple[dict, list[str]]:
    """Ask, fill, send back what is wrong; the round with the fewest faults is kept, and what is still wrong is returned."""
    system = SYSTEM.replace("LANG", lang) + "\nIcons: " + ", ".join(sorted(ICONS))
    empty = json.dumps(blank(form(name)), ensure_ascii=False)
    head = f"This page: {what or (FORMS[name][1] if isinstance(name, str) and name in FORMS else 'a filled page')}"
    if brief:
        head += f"\nPage title: {brief}\nKeep this title's subject and figures on the page."
    got = ask(system, f"{head}\n\nForm:\n{empty}\n\nFacts:\n{facts}") or {}
    best = check(name, got, sets, brief)
    for _ in range(rounds):
        if not best[1]:
            break
        try:
            got = ask(system, f"Your page:\n{json.dumps(got, ensure_ascii=False)}\n\nWrong, change only this:\n- " + "\n- ".join(best[1][:12]) + f"\n\nForm:\n{empty}\n\nFacts:\n{facts}") or got
        except RuntimeError as e:
            # Keep the first filled answer when there is no budget left for a correction.
            if type(e).__name__ != "BudgetExceeded":
                raise
            break
        now = check(name, got, sets, brief)
        if len(now[1]) < len(best[1]):
            best = now
    gone = cut(best[0], best[1])
    return best[0], [b for b in best[1] if not (b.endswith("is not in the data") and not b.startswith("title:"))] + gone


def deck(slides: list[dict], meta: dict, seed: int = 0) -> dict:
    return {"meta": meta, "style": {**_sample()["style"], "seed": seed}, "slides": slides}


def main(argv=None) -> int:
    a = argv if argv is not None else sys.argv[1:]
    if a[:1] == ["forms"]:
        print("\n".join(f"{k:10} {v[1]}  需要：{v[2]}" for k, v in FORMS.items()))
        return 0
    if len(a) == 2 and a[0] == "blank" and a[1] in FORMS:
        print(json.dumps(blank(form(a[1])), ensure_ascii=False, indent=1))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
