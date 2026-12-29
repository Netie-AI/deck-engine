"""The data decides how many: a form drawn for five that gets six draws the sixth, or takes the shape that carries six.

    fit(form, got, seed)   a form of the bank -> the same page made for this data, chosen by drawing the candidates

First the page grows: one more circle, bar, card or row in the same style, spaced again, the panel beside it given its share.
Where the shape cannot carry the count (seven rings), the block takes the best form for that count (visuals.forms), and a
neighbour may change its form too so the page stays balanced. Every candidate is drawn and measured with masks; the
page with nothing broken and the best judgement wins, near ties are dealt by the seed. Nothing is dropped in silence: what does not
fit is said (`short`).
"""
from __future__ import annotations

import copy
import math
import random

from .. import visuals as V
from . import taste

LISTS = ("items", "steps", "stages", "nodes", "levels", "phases", "rings", "layers", "branches", "bones", "rows")
CAP = {"rings": 5, "tiles": 8, "steps": 5, "roadmap": 6, "timeline": 7, "process": 7, "stairs": 5, "donut": 6, "radar": 8, "waffle": 3, "funnel": 6, "cycle": 6, "pyramid": 5, "onion": 5, "layers": 5, "hub": 10, "mindmap": 8,
       "cards": 8, "band": 5, "icons": 8, "numbered": 8, "hbar": 12, "lollipop": 12, "column": 16, "grouped": 8, "dumbbell": 10, "stacked": 10, "stacked100": 10, "waterfall": 10, "bullet": 10, "line": 24, "area": 24, "combo": 16,
       "pareto": 12, "treemap": 12, "table": 14, "heat": 12, "swimlane": 12, "org": 7, "fishbone": 8, "matrix": 8, "versus": 10, "gantt": 12}


def count(b: dict) -> int:
    from .formbank import size_of
    return size_of(b)


def grown(b: dict, n: int) -> dict:
    """The block with n parts, the new ones in the style of the last."""
    b, last = copy.deepcopy(b), None
    if b.get("type") == "chart":
        for k in ("categories", "values", "targets", "start", "end"):
            if isinstance(b.get(k), list) and b[k]:
                b[k] = [*b[k], *(b[k][i % len(b[k])] for i in range(n - len(b[k])))]
        for s in b.get("series") or []:
            v = s.get("values") or []
            s["values"] = [*v, *(v[i % len(v)] for i in range(n - len(v)))] if v else v
        if isinstance(b.get("points"), list) and b["points"]:
            b["points"] = [*b["points"], *(copy.deepcopy(b["points"][i % len(b["points"])]) for i in range(n - len(b["points"])))]
        return b
    for k in LISTS:
        if isinstance(b.get(k), list) and b[k]:
            last = next((x for x in reversed(b[k]) if not (isinstance(x, dict) and (x.get("active") or x.get("highlight")))), b[k][-1])
            b[k] = [*b[k], *(copy.deepcopy(last) for _ in range(n - len(b[k])))]
            break
    if b.get("type") == "cards" and isinstance(b.get("cols"), int) and last is not None:      # 5 in a row becomes 3 by 2, never 5 and a widow
        b["cols"] = n if n <= 4 else math.ceil(n / 2)
    return b


# ------------------------------------------------------------------ a PowerPoint page: boxes that stand in a row, a column or a ring

def _mid(b):
    return b["x"] + b["w"] / 2, b["y"] + b["h"] / 2


def _look(b: dict) -> tuple:
    kind = "table" if b.get("table") else "chart" if b.get("chart") or b.get("block") else "picture" if b.get("image") else "text" if b.get("text") or b.get("paras") else "shape"
    s = b.get("shape")
    return kind, (s.get("kind", "rect") if isinstance(s, dict) else s) or "", round(float(b.get("size") or 0))


def _even(v: list[float], tol: float) -> float | None:
    steps = [b - a for a, b in zip(v, v[1:])]
    return sum(steps) / len(steps) if steps and min(steps) > .02 and max(steps) - min(steps) <= tol else None


def runs(boxes: list[dict]) -> list[dict]:
    """Boxes of one kind at even steps: [{"axis": "x"|"y"|"ring", "step", "at": [index, ...]}]"""
    out, pool = [], [(i, b) for i, b in enumerate(boxes) if b.get("role") != "title" and b["w"] < .45 and b["h"] < .7]
    seen: dict[tuple, list] = {}
    for i, b in pool:
        k = next((k for k in seen if k[0] == _look(b) and abs(k[1] - b["w"]) < .012 and abs(k[2] - b["h"]) < .016), None) or (_look(b), b["w"], b["h"])
        seen.setdefault(k, []).append(i)
    for ids in seen.values():
        for axis, other in (("x", "y"), ("y", "x")):
            lines: list[list[int]] = []
            for i in sorted(ids, key=lambda i: boxes[i][other]):
                hit = next((ln for ln in lines if abs(boxes[ln[0]][other] - boxes[i][other]) < .012), None)
                hit.append(i) if hit else lines.append([i])
            for ln in lines:
                ln = sorted(ln, key=lambda i: boxes[i][axis])
                if len(ln) >= 3 and (step := _even([boxes[i][axis] for i in ln], .012)):
                    out.append({"axis": axis, "step": step, "at": ln})
        if len(ids) >= 3 and not any(set(ids) == set(r["at"]) for r in out):
            pts = [(_mid(boxes[i])[0] * 16, _mid(boxes[i])[1] * 9) for i in ids]
            cx, cy = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
            far = [math.hypot(x - cx, y - cy) for x, y in pts]
            if min(far) > .8 and max(far) - min(far) < .12 * max(far):
                turn = sorted((math.atan2(y - cy, x - cx), i) for (x, y), i in zip(pts, ids))
                if _even([a for a, _ in turn], .25) and abs(2 * math.pi / len(ids) - (turn[1][0] - turn[0][0])) < .3:
                    out.append({"axis": "ring", "step": 2 * math.pi / len(ids), "at": [i for _, i in turn], "c": (cx, cy), "r": sum(far) / len(far)})
    return out


def regroup(slide: dict, was: int, n: int) -> dict | None:
    """A placed page whose row, column or ring of `was` cells becomes n. A cell is every box that repeats with it: circle, number,
    heading, line of text. None when the page has no such group."""
    boxes = slide["boxes"]
    all_ = [r for r in runs(boxes) if len(r["at"]) == was]
    if not all_:
        return None
    lead = max(all_, key=lambda r: sum(abs(q["step"] - r["step"]) < .02 and q["axis"] == r["axis"] for q in all_))
    axis = lead["axis"]
    gang = [r for r in all_ if r["axis"] == axis and abs(r["step"] - lead["step"]) < .02]
    out, new = copy.deepcopy(slide), []
    if axis == "ring":
        (cx, cy), r0 = lead["c"], lead["r"]
        first = min((math.atan2(_mid(boxes[i])[1] * 9 - cy, _mid(boxes[i])[0] * 16 - cx) for i in lead["at"]), key=lambda a: abs(a + math.pi / 2))      # the top one stays on top
        k = min(1.0, was / n * 1.12)
        half = max(boxes[i]["h"] for i in lead["at"]) * 9 / 2
        low = max(_mid(boxes[i])[1] * 9 for i in lead["at"]) + half                      # it stays inside the ring's old room, at the foot too
        r0 = min(r0, (low - half * k - cy) / max(math.sin(first + 2 * math.pi * j / n) for j in range(n)))
        for g in gang:
            for j in range(n):
                b = copy.deepcopy(boxes[g["at"][min(j, was - 1)]])
                a = first + 2 * math.pi * j / n
                w, h = b["w"] * k, b["h"] * k
                new.append((g["at"][0], {**b, "w": w, "h": h, "x": (cx + r0 * math.cos(a)) / 16 - w / 2, "y": (cy + r0 * math.sin(a)) / 9 - h / 2, **_type(b, k)}))
    else:
        side = "w" if axis == "x" else "h"
        lo = min(boxes[g["at"][0]][axis] for g in gang)
        hi = max(boxes[g["at"][-1]][axis] + boxes[g["at"][-1]][side] for g in gang)
        wide = max(boxes[g["at"][0]][axis] + boxes[g["at"][0]][side] for g in gang) - lo       # one cell
        gap = lead["step"] - wide
        step = (hi - lo + max(gap, 0)) / n
        k = step / lead["step"]
        between = [r for r in runs(boxes) if len(r["at"]) == was - 1 and r["axis"] == axis and abs(r["step"] - lead["step"]) < .02]      # the arrows from one to the next
        discs = [boxes[i] for g in gang for i in g["at"] if _round(boxes[i])]
        for g, m in [*((g, n) for g in gang), *((g, n - 1) for g in between)]:
            for j in range(m):
                b = copy.deepcopy(boxes[g["at"][min(j, len(g["at"]) - 1)]])
                off = boxes[g["at"][0]][axis] - lo
                if any(_on(b, o) for o in discs):       # a circle stays a circle, and what stands on it goes with it
                    c = off + b[side] / 2
                    b |= _type(b, k)
                    for s in ("w", "h"):
                        b[{"w": "x", "h": "y"}[s]] += b[s] * (1 - min(1, k)) / 2
                        b[s] *= min(1, k)
                    b[axis] = lo + j * step + c * k - b[side] / 2
                else:
                    b[axis], b[side] = lo + j * step + off * k, b[side] * k
                    b |= _type(b, k if axis == "x" else min(1, k * 1.1))
                new.append((g["at"][0], b))
        gang += between
    gone = {i for g in gang for i in g["at"]}
    order = [(i, b) for i, b in enumerate(boxes) if i not in gone] + new
    out["boxes"] = [copy.deepcopy(b) for _, b in sorted(order, key=lambda x: x[0])]
    return out


def _round(b: dict) -> bool:
    s = b.get("shape")
    return ((s.get("kind") if isinstance(s, dict) else s) == "ellipse" or bool(b.get("image"))) and abs(b["w"] * 16 - b["h"] * 9) < .35


def _on(b: dict, disc: dict) -> bool:
    (x, y), (u, v) = _mid(b), _mid(disc)
    return abs(x - u) < .006 and abs(y - v) < .01 and b["w"] <= disc["w"] + .004 and b["h"] <= disc["h"] + .006


def _type(b: dict, k: float) -> dict:
    if not b.get("size") or k >= 1:
        return {}
    return {"size": max(16, round(float(b["size"]) * max(.72, k ** .6), 1))}


# ------------------------------------------------------------------ choose

def wants(f: dict, got: dict[str, int]) -> dict[str, int]:
    """{family: how many the data has} where the form was drawn for fewer. A count of loose figures is not a count of parts."""
    return {k: got[k] for k, n in f["needs"].items() if k != "figures" and got.get(k, 0) > n and got[k] <= 2 * n + 2}


def candidates(slide: dict, more: dict[str, int], rng: random.Random, needs: dict[str, int]) -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    if slide.get("layout") == "canvas":
        for k, n in more.items():
            s = regroup(slide, needs[k], n)
            if s:
                out.append((f"{needs[k]} to {n}", s))
        return out
    for i, b in enumerate(slide["blocks"]):
        n = more.get(V.family(b))
        if not n or count(b) >= n or count(b) < 2:
            continue
        big, now = grown(b, n), V.form(b)
        page = slide
        put = lambda x: {**page, "blocks": [copy.deepcopy(x) if j == i else copy.deepcopy(q) for j, q in enumerate(page["blocks"])]}      # noqa: E731
        twins = [j for j, q in enumerate(slide["blocks"]) if j != i and q.get("type") in ("cards", "kpis", "diagram", "bullets") and count(q) == count(b) >= 3 and CAP.get(V.form(q), 8) >= n]
        if twins:                                           # five arrows over five cards are one thing: they grow together, in whatever form
            pair = copy.deepcopy(slide)
            for j in twins:
                pair["blocks"][j] = grown(slide["blocks"][j], n)
                if pair["blocks"][j].get("type") == "cards" and "cols" in slide["blocks"][j]:
                    pair["blocks"][j]["cols"] = n
            page = pair
            if CAP.get(now, 8) >= n:
                out.append((f"{now} and what stands under it, {count(b)} to {n}", put(big)))
        elif CAP.get(now, 8) >= n:
            out.append((f"{now} {count(b)} to {n}", put(big)))
            if isinstance(b.get("col"), int) and len({q.get("col") for q in slide["blocks"]}) > 1:              # the fuller panel takes more of the page
                wide = put(big)
                for q in wide["blocks"]:
                    if q.get("col") == b["col"]:
                        q["col_weight"] = round(float(q.get("col_weight") or 1) * min(1.35, (n / count(b)) ** .6), 2)
                out.append((f"{now} {count(b)} to {n}, wider", wide))
        try:
            ways = [w for w, auto in V.forms(V.matter(big), 1.8) if auto and w != now and CAP.get(w, 8) >= n]
        except (KeyError, TypeError, ValueError):
            ways = []
        for w in ways[:3]:
            try:
                s = put({**V.swap(big, w), **{k: b[k] for k in ("col", "col_weight", "across") if k in b}})
            except (KeyError, TypeError, ValueError):
                continue
            out.append((f"{now} {count(b)} to {w} {n}", s))
            for j, q in enumerate(slide["blocks"]):                                # and the block beside it in another form, so two of a kind never stand together
                if j != i and V.form(q) == w:
                    try:
                        other = next(x for x, auto in V.forms(V.matter(q), 1.8) if auto and x not in (w, "table"))
                        t = copy.deepcopy(s)
                        t["blocks"][j] = {**V.swap(q, other), **{k: q[k] for k in ("col", "col_weight", "across") if k in q}}
                        out.append((f"{now} {count(b)} to {w} {n}, beside it {other}", t))
                    except (StopIteration, KeyError, TypeError, ValueError):
                        pass
    return out


def fit(f: dict, got: dict[str, int], seed: int = 0, preview=None) -> dict:
    """The form made for this much data. Adds "fitted": what was done, or "short": what still does not fit and by how much."""
    more = wants(f, got or {})
    lost = {k: (n, got[k]) for k, n in f["needs"].items() if k in ("points", "share", "compare", "process") and (got or {}).get(k, 0) > n and k not in more}
    if not more:
        return {**f, "short": lost} if lost else f
    from ..engine import preview as P
    rng = random.Random(f"fit:{f['id']}:{seed}")
    short = {**f, "short": {**{k: (f["needs"][k], n) for k, n in more.items()}, **lost}}
    ways = candidates(f["slide"], more, rng, f["needs"])
    if not ways:
        return short
    spec = {"meta": {"title": "t", "lang": "zh"}, "style": f["style"], "slides": [f["slide"], *(s for _, s in ways)]}
    try:
        rep = (preview or P)(spec, shots=[])["report"]["slides"]
    except Exception:                               # one shape the engine refuses must not cost the others
        rep, good = [], []
        for w in ways:
            try:
                rep.append((preview or P)({**spec, "slides": [w[1]]}, shots=[])["report"]["slides"][0])
                good.append(w)
            except Exception:
                continue
        base, ways = 0, good
    else:
        base, rep = taste.broken(rep[0]), rep[1:]
    held = [(taste.judge(r, s)["score"], how, s) for r, (how, s) in zip(rep, ways) if taste.broken(r) <= base]
    if not held:
        return short
    top = max(x[0] for x in held)
    first = next(x for x in held if x[0] >= top - (14 if "stands under" in x[1] else 6))      # a pair that stays a pair is worth a little
    near = [x for x in held if x[0] >= top - 6]              # equally good: the first keeps the look, one draw in three goes to another
    _, how, s = first if rng.random() < .67 else rng.choice(near)
    return {**f, "slide": s, "needs": {**f["needs"], **more}, "fitted": how, **({"short": lost} if lost else {})}


__all__ = ["fit", "grown", "regroup", "runs", "wants", "candidates", "CAP"]
