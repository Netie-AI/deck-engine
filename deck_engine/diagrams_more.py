"""Nine more ways to draw words, for pages without numbers: who does what (swimlane), what if (decision), who sits where
(org), why (fishbone), what belongs to what (mindmap, venn, onion), one against the other (versus), and when (roadmap).

Every kind sizes itself to the box it is given: one type size for all peers, the largest at which every text fits
(never under 14px), and another arrangement when the box is narrow or low. Boxes and texts are HTML, so PowerPoint gets
native shapes and text boxes; lines, diamonds, circles and curves are listed as marks (charts._Ink) and become native
connectors and freeforms, never a picture.

    {"type": "diagram", "diagram": "swimlane", "lanes": ["Author", "Reviewer"],
     "steps": [{"label": "Submit", "text": "within 2 days", "lane": 0}, {"label": "Complete?", "lane": 1, "check": true,
                "to": [{"step": 2, "label": "yes"}, {"step": 0, "label": "no"}]}], "phases": [{"label": "Prepare", "span": 2}]}
    {"type": "diagram", "diagram": "decision", "nodes": [{"id": "a", "label": "", "text": "", "kind": "start|step|check|end"}],
     "edges": [{"from": "a", "to": "b", "label": "yes"}]}
    {"type": "diagram", "diagram": "org", "root": {"label": "", "sub": "", "items": [], "children": [...]}}
    {"type": "diagram", "diagram": "fishbone", "head": "the problem", "bones": [{"label": "", "items": [""]}]}
    {"type": "diagram", "diagram": "mindmap", "center": "", "branches": [{"label": "", "items": [""]}]}
    {"type": "diagram", "diagram": "venn", "sets": [{"label": "", "items": [""]}], "overlap": {"label": "", "items": [""]}}
    {"type": "diagram", "diagram": "onion", "rings": [{"label": "", "text": ""}]}      from the outside in
    {"type": "diagram", "diagram": "versus", "left": {"title": "", "sub": ""}, "right": {"title": ""},
     "rows": [{"label": "aspect", "left": "", "right": "", "better": "left|right"}]}
    {"type": "diagram", "diagram": "roadmap", "phases": [{"when": "", "label": "", "items": [""], "current": true}]}
"""
from __future__ import annotations

import heapq
import math
import re

from .charts import _Ink
from .util import attr_json, contrast, mix, on_color, plain, rich, text_width

KINDS = ("swimlane", "decision", "org", "fishbone", "mindmap", "venn", "onion", "versus", "roadmap")
MIN = 14                               # px, the governance floor


def render(spec, w, h, st) -> str:
    kind = spec["diagram"]
    body = {"swimlane": _swimlane, "decision": _decision, "org": _org, "fishbone": _fishbone, "mindmap": _mindmap,
            "venn": _venn, "onion": _onion, "versus": _versus, "roadmap": _roadmap}[kind](spec, w, h, st)
    return f'<div class="diagram dg-{kind}" style="position:relative;width:{w:.0f}px;height:{h:.0f}px">{body}</div>'


def need(b, w, st) -> float:
    """The height the diagram reads well at (layouts ask when they stack blocks)."""
    k, sm = b.get("diagram"), st.t["small"]
    n = lambda key: max(len(b.get(key) or []), 1)                                 # noqa: E731
    most = lambda key: max((len(x.get("items") or []) for x in b.get(key) or [] if isinstance(x, dict)), default=0)   # noqa: E731
    if k == "swimlane":
        return n("lanes") * 92 + (36 if b.get("phases") else 0)
    if k == "versus":
        return 60 + n("rows") * (sm * 2.6 + 8)
    if k == "onion":
        return n("rings") * (sm * 2.7 + 14)
    if k == "mindmap":
        return max(280.0, sum(max(1, len(x.get("items") or [])) for x in b.get("branches") or [] if isinstance(x, dict)) * sm * 0.95 + 60)
    if k == "fishbone":
        return 2 * (52 + max(1, most("bones")) * sm * 1.7)
    if k == "roadmap":
        return 2 * (50 + max(2, most("phases")) * sm * 1.6)
    return 340.0


# ---------------------------------------------------------------- words: measured before they are drawn

_TOK = re.compile(r"\d[\d,.]*[%\u4e00-\u9fff]|[A-Za-z0-9_@#&+.%:'\u2019-]+[,;:!?)]*|\s+|.", re.S)
_TAIL = set("\uff0c\u3002\u3001\uff1b\uff1a\uff01\uff1f\uff09\u300d\u201d\u300b,.;:!?)]%")


def _lines(text, px, width, bold=False) -> int:
    """Lines the text takes at this width; 99 when one word is wider than the box."""
    n = 0
    for para in plain(text).split("\n"):
        n, cur = n + 1, 0.0
        for tok in _TOK.findall(para):
            tw = text_width(tok, px, bold) * 1.03
            if tw > width:
                return 99
            if cur + tw > width and not tok.isspace() and tok not in _TAIL:
                n, cur = n + 1, 0.0
            if cur or not tok.isspace():
                cur += tw
    return n


def _words(x) -> dict:
    """A node in any of its shapes: a string, or {label|title, text|sub, items}."""
    if not isinstance(x, dict):
        return {"t": str(x or ""), "b": "", "i": []}
    items = x.get("items") or []
    return {"t": str(x.get("label") or x.get("title") or ""), "b": str(x.get("text") or x.get("sub") or ""),
            "i": [str(i.get("label") or i.get("text") or i.get("title") or "") if isinstance(i, dict) else str(i) for i in items]}


def _small(tp) -> int:
    return max(MIN, tp - 2)


def _pitch(n, tp) -> float:
    """One line height for a node: PowerPoint keeps a single line pitch in a text box."""
    return _small(tp) * 1.32 + 2 if (n["b"] or n["i"]) else tp * 1.28


def _tall(n, tp, width) -> float:
    bp, k = _small(tp), 0
    if n["t"]:
        k += _lines(n["t"], tp, width, True)
    if n["b"]:
        k += _lines(n["b"], bp, width)
    for it in n["i"]:
        k += _lines("\u2022 " + it, bp, width - bp * 0.5)          # Office may set the bullet a full character wide
    return k * _pitch(n, tp)


def _cap(st, w, h, less=0) -> int:
    """The largest type a drawing may use: the card title size, more on a page of its own."""
    return min(st.t["h3"], 24) - less + (4 if w * h > 850_000 and h > 480 else 2 if w * h > 550_000 and h > 420 else 0)


def _pick(boxes, hi) -> int:
    """The largest title size at which every (node, width, height) fits; 0 when even 14px does not. A few px smaller
    when that keeps titles from breaking inside a word."""
    for tp in range(int(hi), MIN - 1, -1):
        if all(_tall(n, tp, bw) <= bh for n, bw, bh in boxes):
            return min(range(tp, max(MIN, tp - 4) - 1, -1), key=lambda q: (round(_messy(boxes, q) * 8), -q))
    return 0


def _messy(boxes, tp) -> float:
    """The share of titles that wrap at this size; a lone last character counts double, in the text a little."""
    bad = 0.0
    for n, bw, _h in boxes:
        for words, px, bold, wrap, lone in ((n["t"], tp, True, 0.5, 1.0), (n["b"], _small(tp), False, 0.0, 0.35)):
            k = _lines(words, px, bw, bold) if words else 1
            if k > 1:
                bad += lone if text_width(words, px, bold) * 1.03 - bw * (k - 1) < px * 1.7 else wrap
    return bad / max(len(boxes), 1)


def _text(x, y, w, h, n, tp, fg, sub, *, align="center", at="center", pad=(6, 8), bg=None, weight=700):
    """One text box: title, text and points in it. The fit pass may still shrink it a little (data-fit)."""
    bp, lh = _small(tp), _pitch(n, tp)
    f = lambda px: f"calc({px}px*var(--fit,1))"                                    # noqa: E731
    out = []
    if n["t"]:
        out.append(f'<span style="display:block;text-wrap:balance;font-weight:{weight};font-size:{f(tp)};color:{fg}">{rich(n["t"])}</span>')
    if n["b"]:
        out.append(f'<span style="display:block;font-size:{f(bp)};color:{sub}">{rich(n["b"])}</span>')
    for it in n["i"]:
        out.append(f'<span style="display:block;font-size:{f(bp)};color:{sub}">\u2022 {rich(it)}</span>')
    b = f' data-bg="{bg}"' if bg else ""
    just = {"center": "center", "top": "flex-start"}[at]
    return (f'<div data-x="text" data-fit{b} style="position:absolute;box-sizing:border-box;left:{x:.1f}px;top:{y:.1f}px;width:{w:.1f}px;height:{h:.1f}px;'
            f'padding:{pad[0]}px {pad[1]}px;display:flex;flex-direction:column;justify-content:{just};text-align:{align};color:{fg};'
            f'line-height:{f(round(lh, 2))}">{"".join(out)}</div>')


def _box(x, y, w, h, fill, line=None, lw=1.0, r=8.0):
    b = f"border:{lw}px solid {line};" if line else ""
    return (f'<div data-x="box" style="position:absolute;box-sizing:border-box;left:{x:.1f}px;top:{y:.1f}px;width:{w:.1f}px;height:{h:.1f}px;'
            f'background:{fill};{b}border-radius:{r:.0f}px"></div>')


def _geo(ink, w, h) -> str:
    if not ink.marks:
        return ""
    return (f'<svg data-x="shape" data-shape="{attr_json({"marks": ink.marks, "size": [round(w, 1), round(h, 1)]})}" width="{w:.0f}" height="{h:.0f}" '
            f'viewBox="0 0 {w:.0f} {h:.0f}" style="position:absolute;left:0;top:0;overflow:visible">{"".join(ink.svg)}</svg>')


class _Pal:
    """The report look: one accent, slate for the rest, pale washes of both; every pack's own colours."""

    def __init__(self, st):
        c = st.c
        self.ground = c["card"] if st.dark else c["paper"]
        self.ink, self.muted, self.acc = c["ink"], c["muted"], c["accent"]
        self.slate = c.get("accent2") or c["neutral"]
        if contrast(self.slate, self.ground) < 2.5:
            self.slate = c["neutral"]
        self.line = mix(self.slate, self.ground, 0.55)          # connectors and box edges
        self.hair = mix(self.slate, self.ground, 0.78)
        self.soft = mix(self.acc, self.ground, 0.9)
        self.cool = mix(self.slate, self.ground, 0.91)
        self.dark = st.dark

    def tone(self, i):
        c = [self.acc, self.slate, mix(self.acc, self.ground, 0.32), mix(self.slate, self.ground, 0.32), mix(self.ink, self.ground, 0.18),
                mix(self.acc, self.ink, 0.35), mix(self.slate, self.ink, 0.3), mix(self.acc, self.ground, 0.5)][i % 8]
        for k in range(1, 6):                                    # a mid tone that carries neither white nor dark text gives way
            if contrast(on_color(c), c) >= 4.6:
                break
            c = mix(c, "#FFFFFF" if on_color(c) != "#FFFFFF" else "#000000", 0.08 * k)
        return c


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _curve(p0, p3, k=0.5, vertical=False, n=18):
    """An S curve from p0 to p3 as points."""
    (x0, y0), (x3, y3) = p0, p3
    if vertical:
        c1, c2 = (x0, y0 + (y3 - y0) * k), (x3, y3 - (y3 - y0) * k)
    else:
        c1, c2 = (x0 + (x3 - x0) * k, y0), (x3 - (x3 - x0) * k, y3)
    out = []
    for i in range(n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
        out.append((a * x0 + b * c1[0] + c * c2[0] + d * x3, a * y0 + b * c1[1] + c * c2[1] + d * y3))
    return out


# ---------------------------------------------------------------- connectors that never run through a box

def _hit(x0, y0, x1, y1, r, m):
    """An upright or level segment enters the box r grown by m."""
    bx, by, bw, bh = r
    return min(x0, x1) < bx + bw + m and max(x0, x1) > bx - m and min(y0, y1) < by + bh + m and max(y0, y1) > by - m


def _route(boxes, edges, w, h, clear):
    """Right-angled paths for edges [(from, to, labelled)] round the boxes: shortest first, few bends, off the other lines."""
    def coords(axis, size):
        out = {2.0, size - 2.0}
        ends = []
        for b in boxes:
            a, n = b[axis], b[axis + 2]
            out |= {a - clear, a + n + clear, a + n / 2}
            ends += [a, a + n]
        ends = sorted({round(v, 1) for v in ends})
        for a, b in zip(ends, ends[1:]):                       # the middle of every gutter, and a lane on each side of it
            if b - a >= 2 * clear:
                out |= {(a + b) / 2, (a + b) / 2 - 8, (a + b) / 2 + 8}
        keep = []
        for v in sorted(v for v in out if 1 <= v <= size - 1):
            if not keep or v - keep[-1] > 0.6:
                keep.append(v)
        return keep
    xs, ys = coords(0, w), coords(1, h)
    near = lambda vs, v: min(range(len(vs)), key=lambda i: abs(vs[i] - v))          # noqa: E731
    m = clear - 1
    free_h = [[not any(_hit(xs[i], y, xs[i + 1], y, b, m) for b in boxes) for i in range(len(xs) - 1)] for y in ys]
    free_v = [[not any(_hit(x, ys[j], x, ys[j + 1], b, m) for b in boxes) for j in range(len(ys) - 1)] for x in xs]
    drawn: list = []                                            # (edge, x0, y0, x1, y1)
    used: dict = {}

    def ports(i, out):
        x, y, bw, bh = boxes[i]
        ps = {"R": ((x + bw, y + bh / 2), (clear, 0), 0), "L": ((x, y + bh / 2), (-clear, 0), 0),
              "B": ((x + bw / 2, y + bh), (0, clear), 1), "T": ((x + bw / 2, y), (0, -clear), 1)}
        for side, (p, d, axis) in ps.items():
            yield p, near(xs, p[0] + d[0]), near(ys, p[1] + d[1]), axis, sum(260 if o != out else 30 for o in used.get((i, side), [])), side
    result: dict = {}
    order = sorted(range(len(edges)), key=lambda e: abs(boxes[edges[e][0]][0] - boxes[edges[e][1]][0]) + abs(boxes[edges[e][0]][1] - boxes[edges[e][1]][1]))
    for e in order:
        a, b, _lab = edges[e]
        fee: dict = {}

        def extra(x0, y0, x1, y1):
            key = (x0, y0, x1, y1)
            if key in fee:
                return fee[key]
            c, level = 0.0, abs(y0 - y1) < 0.1
            for o, p0, q0, p1, q1 in drawn:
                same = 0.2 if edges[o][1] == b else 1.5 if edges[o][0] == a else 7.0
                if level and abs(q0 - q1) < 0.1:
                    if abs(q0 - y0) < 6:
                        c += same * max(0.0, min(max(x0, x1), max(p0, p1)) - max(min(x0, x1), min(p0, p1)))
                elif not level and abs(p0 - p1) < 0.1:
                    if abs(p0 - x0) < 6:
                        c += same * max(0.0, min(max(y0, y1), max(q0, q1)) - max(min(y0, y1), min(q0, q1)))
                elif level and min(x0, x1) < p0 <= max(x0, x1) and min(q0, q1) < y0 < max(q0, q1):
                    c += 45
                elif not level and min(y0, y1) < q0 <= max(y0, y1) and min(p0, p1) < x0 < max(p0, p1):
                    c += 45
            fee[key] = c
            return c
        heap, best, back = [], {}, {}
        for p, i, j, axis, cost, side in ports(a, True):
            s = (i, j, axis)
            if cost < best.get(s, 1e9):
                best[s], back[s] = cost, (None, p, side)
                heapq.heappush(heap, (cost, s))
        goals = {}
        for p, i, j, axis, cost, side in ports(b, False):
            if cost < goals.get((i, j, axis), (1e9,))[0]:
                goals[(i, j, axis)] = (cost, p, side)
        done, end, stop = set(), None, (-1, -1, -1)
        while heap:
            c, s = heapq.heappop(heap)
            if s in done:
                continue
            done.add(s)
            if s == stop:
                break
            i, j, axis = s
            for ax in (0, 1):                                   # arrive on the axis the port looks along; a turn costs a bend
                g = goals.get((i, j, ax))
                if g:
                    nc = c + g[0] + (0 if ax == axis else 55)
                    if nc < best.get(stop, 1e9):
                        best[stop], end = nc, (s, g[1], g[2])
                        heapq.heappush(heap, (nc, stop))
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ni, nj = i + di, j + dj
                if not (0 <= ni < len(xs) and 0 <= nj < len(ys)):
                    continue
                if not (free_h[j][min(i, ni)] if di else free_v[i][min(j, nj)]):
                    continue
                ax = 0 if di else 1
                step = abs(xs[ni] - xs[i]) + abs(ys[nj] - ys[j])
                nc = c + step + (55 if ax != axis else 0) + extra(xs[i], ys[j], xs[ni], ys[nj])
                t = (ni, nj, ax)
                if nc < best.get(t, 1e9):
                    best[t], back[t] = nc, (s, None, None)
                    heapq.heappush(heap, (nc, t))
        if end is None:                                          # boxed in: a plain line is better than none
            (x0, y0, w0, h0), (x1, y1, w1, h1) = boxes[a], boxes[b]
            result[e] = [(x0 + w0 / 2, y0 + h0 / 2), (x1 + w1 / 2, y1 + h1 / 2)]
            continue
        s, pts = end[0], [end[1]]
        while s is not None:
            pts.append((xs[s[0]], ys[s[1]]))
            s, p, side = back[s]
            if s is None:
                pts.append(p)
                used.setdefault((a, side), []).append(True)
        used.setdefault((b, end[2]), []).append(False)
        result[e] = _straight(pts[::-1])
        drawn += [(e, *p, *q) for p, q in zip(result[e], result[e][1:])]
    return [result[e] for e in range(len(edges))]


def _straight(pts):
    """Drop the points a line passes straight through, and the sub-pixel steps of the grid."""
    out = [pts[0]]
    for p in pts[1:]:
        q = out[-1]
        p = (q[0] if abs(p[0] - q[0]) < 1.2 else p[0], q[1] if abs(p[1] - q[1]) < 1.2 else p[1])
        if p == q:
            continue
        if len(out) > 1 and ((out[-2][0] == q[0] == p[0]) or (out[-2][1] == q[1] == p[1])):
            out[-1] = p
        else:
            out.append(p)
    return out


def _tags(paths, labels, boxes, px, pal, w, h, taken=()):
    """The words on the connectors, each where it covers no box, no other word and as little line as it can."""
    placed, out = list(taken), []
    for path, lab in zip(paths, labels):
        if not lab:
            continue
        lw, lh = text_width(lab, px, True) + 10, px * 1.25
        best = None
        run = 0.0
        for (x0, y0), (x1, y1) in zip(path, path[1:]):
            seg = abs(x1 - x0) + abs(y1 - y0)
            level = y0 == y1
            for f in (0.5, 0.35, 0.65, 0.2, 0.8):
                cx, cy = x0 + (x1 - x0) * f, y0 + (y1 - y0) * f
                for ox, oy in ((0, 0), (0, -lh * 0.62), (0, lh * 0.62)) if level else ((0, 0), (lw / 2 + 5, 0), (-lw / 2 - 5, 0)):
                    r = (cx + ox - lw / 2, cy + oy - lh / 2, lw, lh)
                    bad = 40.0 * (r[0] < 0 or r[1] < 0 or r[0] + lw > w or r[1] + lh > h)
                    bad += sum(30.0 for b in boxes if _hit(r[0], r[1], r[0] + lw, r[1] + lh, b, 0))
                    bad += sum(30.0 for b in placed if _hit(r[0], r[1], r[0] + lw, r[1] + lh, b, 2))
                    for o in paths:
                        if o is not path:
                            bad += sum(5.0 for (a0, b0), (a1, b1) in zip(o, o[1:]) if _hit(a0, b0, a1, b1, r, 0))
                    room = seg - (lw if level else lh)
                    bad += (0.0 if ox == oy == 0 else 1.6) + (0.0 if room > 26 else 4.0) + (run + seg * f) / 400 + abs(f - 0.5)
                    if best is None or bad < best[0]:
                        best = (bad, r)
            run += seg
        r = best[1]
        placed.append(r)
        out.append(f'<div data-x="text" style="position:absolute;left:{r[0]:.1f}px;top:{r[1]:.1f}px;width:{lw:.1f}px;height:{lh:.1f}px;line-height:{lh:.1f}px;'
                   f'text-align:center;white-space:nowrap;font-size:{px}px;font-weight:700;color:{pal.acc if contrast(pal.acc, pal.ground) >= 4.5 else pal.ink};background:{pal.ground};border-radius:4px">{rich(lab)}</div>')
    return "".join(out)


def _hexagon(x, y, w, h):
    c = min(h * 0.42, w * 0.13)
    return [(x, y + h / 2), (x + c, y), (x + w - c, y), (x + w, y + h / 2), (x + w - c, y + h), (x + c, y + h)]


def _diamond(x, y, w, h):
    return [(x + w / 2, y), (x + w, y + h / 2), (x + w / 2, y + h), (x, y + h / 2)]


def _in_diamond(n, tp, w, h):
    """(width, height) of the text rectangle inside a w x h diamond that holds the words, or None."""
    for f in (0.62, 0.56, 0.68, 0.5, 0.74):
        if _tall(n, tp, w * f - 4) <= h * (1 - f) + 2:
            return w * f, h * (1 - f) + 4
    return None


# ---------------------------------------------------------------- swimlane

def _lane_of(s, lanes) -> int:
    v = s.get("lane", 0)
    if isinstance(v, str):
        return lanes.index(v) if v in lanes else 0
    return v if isinstance(v, int) and 0 <= v < len(lanes) else 0


def _links(steps):
    """[(from, to, label)]: the next step, unless a step says where it goes."""
    out = []
    for i, s in enumerate(steps):
        to = s.get("to")
        if to is None:
            to = [i + 1] if i + 1 < len(steps) else []
        for t in to if isinstance(to, list) else [to]:
            j, lab = (t.get("step"), str(t.get("label") or "")) if isinstance(t, dict) else (t, "")
            if isinstance(j, int) and 0 <= j < len(steps) and j != i:
                out.append((i, j, lab))
    return out


def _swimlane(spec, w, h, st):
    pal = _Pal(st)
    lanes = [str(x.get("label") if isinstance(x, dict) else x) for x in spec.get("lanes", [])]
    steps = [s if isinstance(s, dict) else {"label": str(s)} for s in spec.get("steps", [])]
    row = [_lane_of(s, lanes) for s in steps]
    links = _links(steps)
    phases = [p if isinstance(p, dict) else {"label": str(p)} for p in spec.get("phases") or []]
    cuts, at = [], 0
    for p in phases:
        cuts.append(at)
        at += int(p.get("span") or 1)
    lab_px = _cap(st, w, h, 3)
    word = max(text_width(t, MIN, True) for x in lanes for t in _TOK.findall(x)) * 1.05 + 14        # a long word is never cut
    lab_w = _clamp(max(text_width(x, lab_px, True) for x in lanes) + 28, 76, max(84.0, w * 0.105, word))
    top = 40.0 if phases else 0.0
    lane_h = (h - top) / len(lanes)
    nodes = [_words(s) for s in steps]
    margin = _clamp(lane_h * 0.13, 11, 24)
    tag_w = max([text_width(x, MIN + 1, True) + 10 for a, b, x in links if x and row[a] == row[b]] + [0])      # words that stand between two boxes

    def plan(pack):
        """Columns: one per step, or a run down (or up) the lanes in one column when the box is narrow."""
        col, c, seen, way = [], -1, [], 0
        for i, r in enumerate(row):
            new = not pack or i in cuts or not seen or r in seen
            if not new:
                turn = 1 if r > seen[-1] else -1
                new = bool(way) and turn != way
                way = way if new else turn
            if new:
                c, seen, way = c + 1, [], 0
            seen.append(r)
            col.append(c)
        n = c + 1
        cw = (w - lab_w - 6) / n
        gap = _clamp(cw * (0.24 if cw > 130 else 0.19), 18 if pack else 26, 60)
        if tag_w and not pack:
            gap = _clamp(max(gap, tag_w + 20), 26, cw * 0.4)
        bw = min(cw - gap, 330.0)
        bh = lane_h - 2 * margin
        rooms = [(nd, bw - (2 * _hex_pad(bw, bh) if s.get("check") else 18 if bw > 110 else 12), bh - 10) for nd, s in zip(nodes, steps)]
        size = _pick(rooms, _cap(st, w, h, 1))
        return size and size - 5 * _messy(rooms, size), col, n, cw, bw, bh
    one, two = plan(False), plan(True)
    size, col, n, cw, bw, bh = one if one[0] and one[0] >= min(15.5, two[0]) else two
    tp = (_pick([(nd, bw - (2 * _hex_pad(bw, bh) if s.get("check") else 18 if bw > 110 else 12), bh - 10) for nd, s in zip(nodes, steps)], _cap(st, w, h, 1)) if size else 0) or MIN
    fit_h = max(_tall(nd, tp, bw - (2 * _hex_pad(bw, bh) if s.get("check") else 18)) for nd, s in zip(nodes, steps))
    bh = min(bh, max(fit_h * 1.2 + 16, 64.0, min(lane_h * 0.34, 120.0)))
    out, boxes = [], []
    for k, name in enumerate(lanes):
        y = top + k * lane_h
        out.append(_box(lab_w + 4, y + 2, w - lab_w - 4, lane_h - 4, pal.cool if k % 2 == 0 else pal.ground, pal.hair, 1, 6))
        out.append(_box(0, y + 2, lab_w, lane_h - 4, pal.slate, None, 0, 6))
        nd = {"t": name, "b": "", "i": []}
        lp = _pick([({"t": x, "b": "", "i": []}, lab_w - 14, lane_h - 14) for x in lanes], lab_px) or MIN
        out.append(_text(0, y + 2, lab_w, lane_h - 4, nd, lp, on_color(pal.slate), on_color(pal.slate), pad=(4, 6), bg=pal.slate))
    left = lambda c: lab_w + 6 + c * cw                                             # noqa: E731
    for p, a in zip(phases, cuts):
        if a >= len(col):
            continue
        b = min(len(col), a + int(p.get("span") or 1)) - 1
        x0, x1 = left(col[a]) + 3, left(col[b] + 1) - 3
        out.append(_box(x0, 0, x1 - x0, top - 6, pal.soft, None, 0, 6))
        nd = {"t": str(p.get("label") or ""), "b": "", "i": []}
        out.append(_text(x0, 0, x1 - x0, top - 6, nd, _pick([(nd, x1 - x0 - 12, top - 8)], st.t["small"]) or MIN,
                         pal.acc if contrast(pal.acc, pal.soft) >= 4.5 else pal.ink, pal.ink, pad=(2, 6), bg=pal.soft))
    for i in range(len(steps)):
        boxes.append((left(col[i]) + (cw - bw) / 2, top + row[i] * lane_h + (lane_h - bh) / 2, bw, bh))
    clear = _clamp(min((lane_h - bh) / 2 - 3, (cw - bw) / 2 - 1), 8, 13)
    out.append(_draw_flow(boxes, nodes, ["check" if s.get("check") else "step" for s in steps], links, tp, pal, w, h, clear,
                          walls=[(0, top, left(0) + (cw - bw) / 2 - 1, h - top)] + ([(0, 0, w, top - 3)] if phases else [])))
    return "".join(out)


def _hex_pad(w, h):
    return min(h * 0.42, w * 0.13) * 0.62 + (5 if w > 110 else 2)


def _draw_flow(boxes, nodes, kinds, links, tp, pal, w, h, clear, walls=()):
    """Boxes, their connectors and the words on them (swimlane and decision). A line back to an earlier box is dashed."""
    rhombs = {}
    for i, k in enumerate(kinds):
        if k == "check":
            rhombs[i] = _in_diamond(nodes[i], tp, boxes[i][2], boxes[i][3]) if boxes[i][3] > boxes[i][2] * 0.36 else None      # a flat one reads as a hexagon
    true_d = bool(rhombs) and all(rhombs.values())
    paths = _route(boxes + list(walls), [(a, b, bool(t)) for a, b, t in links], w, h, clear) if links else []
    ink = _Ink()
    for (a, b, _t), p in zip(links, paths):
        ink.line(p, pal.acc if b < a else mix(pal.slate, pal.ground, 0.2), 2, dash=b < a, arrow=True)
    shapes, out = _Ink(), []
    for (x, y, bw, bh), k in zip(boxes, kinds):
        if k == "check":
            shapes.poly((_diamond if true_d else _hexagon)(x, y, bw, bh), pal.soft, 1.0, pal.acc, 2)
    for i, ((x, y, bw, bh), nd, k) in enumerate(zip(boxes, nodes, kinds)):
        if k == "check":
            if true_d:
                tw, th = rhombs[i]
                out.append(_text(x + (bw - tw) / 2, y + (bh - th) / 2, tw, th, nd, tp, pal.ink, pal.muted, pad=(0, 1), bg=pal.soft))
            else:
                out.append(_text(x, y, bw, bh, nd, tp, pal.ink, pal.muted, pad=(4, _hex_pad(bw, bh)), bg=pal.soft))
        elif k in ("start", "end"):
            c = pal.slate if k == "start" else pal.acc
            out.append(_box(x, y, bw, bh, c, None, 0, bh / 2 if bh < 90 else 30))
            out.append(_text(x, y, bw, bh, nd, tp, on_color(c), on_color(c), pad=(4, 14), bg=c))
        else:
            out.append(_box(x, y, bw, bh, pal.ground, pal.line, 1.5, 8))
            out.append(_text(x, y, bw, bh, nd, tp, pal.ink, pal.muted, pad=(4, 8 if bw > 110 else 5), bg=pal.ground))
    return _geo(ink, w, h) + _geo(shapes, w, h) + "".join(out) + _tags(paths, [t for *_, t in links], boxes + list(walls), MIN + 1, pal, w, h)


# ---------------------------------------------------------------- decision: a small flow chart that lays itself out

def _layers_of(n, edges):
    """(layer per node, edges that run back). The order the nodes are listed in is the reader's order: an edge to an
    earlier node that would close a circle is the one that runs back."""
    keep, back = [], set()

    def reaches(u, goal):
        todo, seen = [u], set()
        while todo:
            x = todo.pop()
            if x == goal:
                return True
            if x not in seen:
                seen.add(x)
                todo += [q for p, q in keep if p == x]
        return False
    for a, b in sorted(edges, key=lambda e: (e[1] < e[0], e)):
        if b < a and reaches(b, a):
            back.add((a, b))
        else:
            keep.append((a, b))
    layer = [0] * n
    for _ in range(n):
        for a, b in keep:
            if layer[b] < layer[a] + 1:
                layer[b] = layer[a] + 1
    return layer, back


def _across(n, edges, layer, back):
    """Each node's place across the flow: the first way on goes straight, the others step aside; no two on one spot."""
    pos = [None] * n
    kids: dict = {}
    for a, b in edges:
        if (a, b) not in back:
            kids.setdefault(a, []).append(b)
    for lv in range(max(layer) + 1):
        here = [i for i in range(n) if layer[i] == lv]
        want = {}
        for i in here:
            asks = [pos[a] + (0, 1, -1, 2, -2)[min(kids[a].index(i), 4)] for a, b in edges if b == i and (a, b) not in back and pos[a] is not None]
            want[i] = (sum(asks) / len(asks) if len(asks) != 2 else min(asks, key=abs)) if asks else 0.0
        order = sorted(here, key=lambda i: (want[i], i))
        for i in order:
            p = round(want[i] * 2) / 2
            taken = sorted(pos[j] for j in here if pos[j] is not None)
            while any(abs(p - q) < 1 for q in taken):
                p += 0.5
            pos[i] = p
    low = min(pos)
    return [p - low for p in pos]


def _decision(spec, w, h, st):
    pal = _Pal(st)
    raw = [x for x in spec.get("nodes", []) if isinstance(x, dict)]
    ids = {str(x.get("id")): i for i, x in enumerate(raw)}
    links = [(ids[str(e["from"])], ids[str(e["to"])], str(e.get("label") or "")) for e in spec.get("edges", [])
             if str(e.get("from")) in ids and str(e.get("to")) in ids and e.get("from") != e.get("to")]
    nodes, n = [_words(x) for x in raw], len(raw)
    kinds = [x.get("kind") if x.get("kind") in ("start", "check", "end") else "step" for x in raw]
    pairs = [(a, b) for a, b, _ in links]
    layer, back = _layers_of(n, pairs)
    pos = _across(n, pairs, layer, back)
    deep = max(layer) + 1
    tag_w = max([text_width(t, MIN + 1, True) + 10 for *_, t in links if t] + [0])
    best = None
    for flat in (True, False):                               # along the page, or down it; folded into rows when it is long
        for fold in (1, 2, 3):
            per = math.ceil(deep / fold)
            if fold > 1 and (per < 2 or deep <= per * (fold - 1)):
                continue
            base, spans, lows = 0.0, [], []
            for r in range(fold):
                ps = [pos[i] for i in range(n) if layer[i] // per == r]
                lows.append(min(ps))
                spans.append(base)
                base += max(ps) - min(ps) + 1
            aw, ah = (w / per, h / base) if flat else (w / base, h / per)
            gx = max(_clamp(aw * 0.22, 26, 70), min(tag_w + 26, aw * 0.45) if flat else 0)
            gy = _clamp(ah * 0.26, 30, 60)
            bw, bh = min(aw - gx, 320.0), min(ah - gy, 170.0)
            if bw < 58 or bh < 26:
                continue
            rooms = [(nd, bw - (2 * _hex_pad(bw, bh) if k == "check" else 30 if k != "step" else 18), bh - 8) for nd, k in zip(nodes, kinds)]
            tp = _pick(rooms, _cap(st, w, h, 1))
            far = sum(1 for a, b in pairs if layer[a] // per != layer[b] // per and abs(layer[a] - layer[b]) > 1)       # long lines between rows
            score = tp - 1.5 * far - 4 * _messy([r for r, k in zip(rooms, kinds) if k != "check"], tp or MIN) - 1.1 * (fold - 1) - 9 * max(0.0, 0.42 - bh / ah) - 9 * max(0.0, 0.42 - bw / aw) + (2.0 if flat == (w > h * 1.2) else 0)
            if best is None or score > best[0]:
                best = (score, flat, fold, per, spans, lows, aw, ah, bw, bh, tp)
    if best is None:                                         # no room for any of them: the plainest one, the fit check reports it
        best = (0, True, 1, deep, [0.0], [0.0], w / deep, h / (max(pos) + 1), max(30.0, w / deep - 26), max(20.0, h / (max(pos) + 1) - 20), MIN)
    _, flat, fold, per, spans, lows, aw, ah, bw, bh, tp = best
    tp = tp or MIN
    fit_h = max(_tall(nd, tp, bw - (2 * _hex_pad(bw, bh) if k == "check" else 30 if k != "step" else 18)) for nd, k in zip(nodes, kinds))
    slim = min(bh, max(fit_h * 1.25 + 14, 52.0, min(ah * 0.3, 92.0)))
    boxes = []
    for i in range(n):
        r, c = divmod(layer[i], per)
        if r % 2:
            c = per - 1 - c                                  # every other row runs back: the turn is one short line
        a = spans[r] + pos[i] - lows[r]
        cx, cy = ((c + 0.5) * aw, (a + 0.5) * ah) if flat else ((a + 0.5) * aw, (c + 0.5) * ah)
        kh = min(bh, slim * 1.5) if kinds[i] == "check" else slim if kinds[i] == "step" else min(slim, max(_tall(nodes[i], tp, bw - 30) + 22, 54.0))
        boxes.append((cx - bw / 2, cy - kh / 2, bw, kh))
    clear = _clamp(min((aw - bw) / 2 - 1, (ah - max(b[3] for b in boxes)) / 2 - 1), 8, 14)
    ranked = [(a, b, t) for a, b, t in links]
    # the drawer dashes a line that runs back by comparing the two numbers: number the boxes along the flow
    order = sorted(range(n), key=lambda i: (layer[i], pos[i]))
    new = {i: k for k, i in enumerate(order)}
    return _draw_flow([boxes[i] for i in order], [nodes[i] for i in order], [kinds[i] for i in order], [(new[a], new[b], t) for a, b, t in ranked],
                      tp, pal, w, h, clear)


# ---------------------------------------------------------------- org: a tree of boxes

def _tree(x, depth=0):
    x = x if isinstance(x, dict) else {"label": str(x)}
    nd = _words(x)
    kids = [_tree(c, depth + 1) for c in x.get("children") or []] if depth < 2 else []
    return {"n": nd, "kids": kids, "d": depth}


def _flat(t):
    return [t] + [y for k in t["kids"] for y in _flat(k)]


def _org(spec, w, h, st):
    pal = _Pal(st)
    root = _tree(spec.get("root") or {})
    every = _flat(root)
    levels = max(t["d"] for t in every) + 1
    leaves = lambda t: sum(leaves(k) for k in t["kids"]) if t["kids"] else 1          # noqa: E731
    hi = _cap(st, w, h, 1)

    def spread():
        """Every end box has its own column; a parent stands over its children."""
        slot = w / leaves(root)
        gx = _clamp(slot * 0.1, 10, 26)
        put, cur = {}, [0.0]

        def lay(t):
            if t["kids"]:
                for k in t["kids"]:
                    lay(k)
                put[id(t)] = (put[id(t["kids"][0])] + put[id(t["kids"][-1])]) / 2
            else:
                put[id(t)] = cur[0] + slot / 2
                cur[0] += slot
        lay(root)
        wide = [min(w * 0.4, 420.0)] + [min(slot * min(leaves(t) for t in every if t["d"] == d) - gx,
                                             540.0 if any(t["n"]["i"] for t in every if t["d"] == d) else 330.0) for d in range(1, levels)]
        for tp in range(hi, MIN - 1, -1):
            tall = [max(_tall(t["n"], tp, wide[d] - 18) for t in every if t["d"] == d) + 16 for d in range(levels)]
            if sum(tall) + 34 * (levels - 1) <= h:
                break
        else:
            return 0, None
        spare = h - sum(tall)
        gap = _clamp(spare / max(levels - 1, 1) * 0.42, 34, 96)
        grow = max(0.0, spare - gap * (levels - 1)) / levels
        tall = [min(t + grow, t * 2.0, t + 120) for t in tall]
        y, ys = max(0.0, (h - sum(tall) - gap * (levels - 1)) / 2), []
        for t in tall:
            ys.append(y)
            y += t + gap
        return tp - 7 * _messy([(t["n"], wide[t["d"]] - 18, 0) for t in every], tp), ({id(t): (put[id(t)] - wide[t["d"]] / 2, ys[t["d"]], wide[t["d"]], tall[t["d"]]) for t in every}, "down", tp)

    def hang():
        """The second level side by side, the third stacked under each: the usual chart when there are many end boxes."""
        kids = root["kids"]
        if levels < 3:
            return 0, None
        slot = w / len(kids)
        bw, dent = min(slot - _clamp(slot * 0.08, 12, 30), 420.0), _clamp(slot * 0.08, 14, 26)
        rw = min(w * 0.4, 460.0)
        for tp in range(hi, MIN - 1, -1):
            a = _tall(root["n"], tp, rw - 18) + 18
            b = max(_tall(k["n"], tp, bw - 18) for k in kids) + 16
            c = max((_tall(g["n"], tp, bw - dent - 18) for k in kids for g in k["kids"]), default=0) + 12
            most = max(len(k["kids"]) for k in kids)
            if a + 36 + b + most * (c + 9) <= h:
                break
        else:
            return 0, None
        spare = h - (a + 36 + b + most * (c + 9))
        up = min(1.9, 1 + spare / max(1.0, a + b + most * c) * 0.8)
        a, b, c = min(a * up, a + 50), min(b * up, b + 60), min(c * up, c + 60)
        free = max(0.0, h - a - b - most * c)
        g1, g2 = _clamp(free * 0.3, 32, 70), _clamp(free * 0.7 / most, 9, 34)
        y0 = max(0.0, (h - a - b - most * c - g1 - most * g2) / 2)
        at = {id(root): ((w - rw) / 2, y0, rw, a)}
        for i, k in enumerate(kids):
            x = slot * i + (slot - bw) / 2
            at[id(k)] = (x, y0 + a + g1, bw, b)
            for j, g in enumerate(k["kids"]):
                at[id(g)] = (x + dent, y0 + a + g1 + b + g2 + j * (c + g2), bw - dent, c)
        return tp - 7 * _messy([(k["n"], bw - 18, 0) for k in kids] + [(g["n"], bw - dent - 18, 0) for k in kids for g in k["kids"]], tp), (at, "hang", tp)

    def side():
        """The root on the left, each level a column: for tall boxes."""
        n = leaves(root)
        slot = h / n
        gx = _clamp(w * 0.05, 30, 70)
        cols = [0.8, 1.0, 1.15][:levels]
        wide = [(w - gx * (levels - 1)) * c / sum(cols) for c in cols]
        put, cur = {}, [0.0]

        def lay(t):
            if t["kids"]:
                for k in t["kids"]:
                    lay(k)
                put[id(t)] = (put[id(t["kids"][0])] + put[id(t["kids"][-1])]) / 2
            else:
                put[id(t)] = cur[0] + slot / 2
                cur[0] += slot
        lay(root)
        room = lambda t: min(slot * leaves(t) - 9, 200.0)                              # noqa: E731
        tp = _pick([(t["n"], wide[t["d"]] - 20, room(t) - 8) for t in every], hi)
        if not tp:
            return 0, None
        same = {d: max(_tall(t["n"], tp, wide[d] - 20) for t in every if t["d"] == d) + 14 for d in range(levels)}
        at = {}
        for t in every:
            bh = min(room(t), max(_tall(t["n"], tp, wide[t["d"]] - 20) + 8, same[t["d"]] * 1.15 if t["d"] else 90))
            at[id(t)] = (sum(wide[:t["d"]]) + gx * t["d"], put[id(t)] - bh / 2, wide[t["d"]], bh)
        return tp - 7 * _messy([(t["n"], wide[t["d"]] - 20, 0) for t in every], tp), (at, "side", tp)
    plans = [spread(), hang(), side()] if w >= h * 1.15 else [side(), hang(), spread()]
    got = max(plans, key=lambda p: p[0] if p[1] else -99)[1]
    if got is None:                                                  # too much for the box: drawn at the floor, the fit check says so
        slot = h / len(every)
        got = ({id(t): (t["d"] * w * 0.05, i * slot, w * 0.88, slot - 4) for i, t in enumerate(every)}, "side", MIN)
    at, way, tp = got
    ink, out = _Ink(), []
    lc = mix(pal.slate, pal.ground, 0.35)
    for t in every:
        x, y, bw, bh = at[id(t)]
        if t["kids"] and way == "side":
            mx = x + bw + (at[id(t["kids"][0])][0] - x - bw) / 2
            ends = [(at[id(k)][0], at[id(k)][1] + at[id(k)][3] / 2) for k in t["kids"]]
            cy = y + bh / 2
            ink.line([(x + bw, cy), (mx, cy)], lc, 2)
            if len(ends) > 1:
                ink.line([(mx, min([e[1] for e in ends] + [cy])), (mx, max([e[1] for e in ends] + [cy]))], lc, 2)
            for ex, ey in ends:
                ink.line([(mx, ey), (ex, ey)], lc, 2)
        elif t["kids"] and way == "hang" and t["d"] == 1:
            tx = x + (at[id(t["kids"][0])][0] - x) / 2
            ends = [at[id(k)][1] + at[id(k)][3] / 2 for k in t["kids"]]
            ink.line([(tx, y + bh), (tx, ends[-1])], lc, 2)
            for k, ey in zip(t["kids"], ends):
                ink.line([(tx, ey), (at[id(k)][0], ey)], lc, 2)
        elif t["kids"]:
            cx, my = x + bw / 2, y + bh + (at[id(t["kids"][0])][1] - y - bh) / 2
            ends = [(at[id(k)][0] + at[id(k)][2] / 2, at[id(k)][1]) for k in t["kids"]]
            ink.line([(cx, y + bh), (cx, my)], lc, 2)
            if len(ends) > 1:
                ink.line([(min([e[0] for e in ends] + [cx]), my), (max([e[0] for e in ends] + [cx]), my)], lc, 2)
            for ex, ey in ends:
                ink.line([(ex, my), (ex, ey)], lc, 2)
        if t["d"] == 0:
            look = (pal.acc, None, on_color(pal.acc), on_color(pal.acc))
        elif t["d"] == 1 and levels > 2:
            look = (pal.slate, None, on_color(pal.slate), on_color(pal.slate))
        else:
            look = (pal.ground, pal.line, pal.ink, pal.muted)
        out.append(_box(x, y, bw, bh, look[0], look[1], 1.5, 8))
        lines = bool(t["n"]["i"])
        out.append(_text(x, y, bw, bh, t["n"], tp, look[2], look[3], align="left" if lines else "center", pad=(6, 12 if lines else 9), bg=look[0]))
    return _geo(ink, w, h) + "".join(out)


# ---------------------------------------------------------------- fishbone: the causes of one problem

def _fishbone(spec, w, h, st):
    pal = _Pal(st)
    head = _words(spec.get("head") or "")
    bones = [_words(b) for b in spec.get("bones", [])]
    hi = _cap(st, w, h, 3)
    up = bones[0::2], bones[1::2]                                    # odd ones over the spine, even ones under it
    cols = len(up[0])
    one = lambda s: {"t": "", "b": s, "i": []}                       # noqa: E731

    def level():
        hw = _clamp(w * 0.13, 104, 230)
        lean = _clamp(w * 0.05, 22, min(100.0, h * 0.15))
        cw = (w - hw - lean - 14) / cols
        lab_h = 0.0
        for tp in range(hi + 2, MIN - 1, -1):
            lab_w = min(cw - 14, 260.0)
            lab_h = max(_tall({"t": b["t"], "b": "", "i": []}, tp, lab_w - 16) for b in bones) + 14
            room = h / 2 - lab_h - 20
            if all(sum(_tall(one(i), tp, cw - 38) + 7 for i in b["i"]) <= room for b in bones) and _tall(head, min(tp + 2, 28), hw - 34) <= h * 0.6:
                return tp, (hw, lean, cw, lab_w, lab_h)
        return 0, None

    def upright():
        half, hh = w / 2, _clamp(h * 0.13, 48, 96)
        lean = _clamp(w * 0.05, 22, 44)
        rh = (h - hh - 14) / cols
        for tp in range(hi + 3, MIN - 1, -1):
            lab_w = half - lean - 14
            lab_h = max(_tall({"t": b["t"], "b": "", "i": []}, tp, lab_w - 16) for b in bones) + 12
            if all(sum(_tall(one("\u2022 " + i), tp, half - 40) + 4 for i in b["i"]) <= rh - lab_h - 18 for b in bones) and _tall(head, min(tp + 2, 28), w * 0.72) <= hh - 8:
                return tp, (hh, lean, rh, lab_w, lab_h)
        return 0, None
    a, b = level(), upright()
    flat = a[0] + (1.5 if w > h * 1.3 else -1.5) >= b[0] if a[1] and b[1] else bool(a[1]) or not b[1]
    tp, got = a if flat else b
    ink, out = _Ink(), []
    lc = mix(pal.slate, pal.ground, 0.15)
    hot = spec.get("highlight")
    tone = lambda i: pal.acc if hot == i else pal.slate               # noqa: E731
    if flat:
        tp = tp or MIN
        hw, lean, cw, lab_w, lab_h = got or (110.0, 24.0, (w - 148) / cols, (w - 148) / cols - 14, 40.0)
        cy, sx = h / 2, w - hw
        ink.line([(4, cy), (sx + 4, cy)], pal.acc, 7)
        ink.poly([(4, cy), (-0.0, cy - 13), (18, cy)], pal.acc)
        ink.poly([(4, cy), (0.0, cy + 13), (18, cy)], pal.acc)
        hh = _clamp(_tall(head, min(tp + 2, 28), hw - 34) * 1.5 + 30, 90, h * 0.7)
        ink.poly([(sx, cy - hh / 2), (w - 24, cy - hh / 2), (w, cy), (w - 24, cy + hh / 2), (sx, cy + hh / 2)], pal.acc)
        for i, bn in enumerate(bones):
            c, below = divmod(i, 2)
            x1 = lean + cw * (c + 1) - 6                              # where the bone meets the spine
            y0, y1 = (h - lab_h, cy) if below else (lab_h, cy)
            ink.line([(x1 - lean, y0), (x1, y1)], lc, 4)
            lx = _clamp(x1 - lean - lab_w / 2, 0, w - lab_w)
            out.append(_box(lx, h - lab_h if below else 0, lab_w, lab_h, tone(i), None, 0, 6))
            out.append(_text(lx, h - lab_h if below else 0, lab_w, lab_h, {"t": bn["t"], "b": "", "i": []}, tp, on_color(tone(i)), on_color(tone(i)), pad=(3, 8), bg=tone(i)))
            top, room = (cy + 12, h / 2 - lab_h - 20) if below else (lab_h + 8, h / 2 - lab_h - 20)
            tall = [_tall(one(t), tp, cw - 38) for t in bn["i"]]
            gap = _clamp((room - sum(tall)) / max(len(tall), 1), 4, 46)
            y = top + max(0.0, (room - sum(tall) - gap * len(tall)) / 2)
            for t, th in zip(bn["i"], tall):
                yy = y + gap * 0.5 + th + 2                           # the twig under the words, up to the bone
                f = (yy - y0) / (y1 - y0)
                bx = x1 - lean + lean * f
                tx = min(bx, x1 - lean + lean * (yy - th - y0) / (y1 - y0)) - 8      # clear of the slant over every line
                out.append(_text(tx - cw + 34, yy - th - 2, cw - 34, th, one(t), tp, pal.ink, pal.ink, align="right", pad=(0, 2)))
                tw = min(cw - 26, max(text_width(t, _small(tp)) + 16, cw * 0.4))
                ink.line([(bx - 10 - tw, yy), (bx, yy)], pal.line, 1.5)
                y += th + gap
        out.append(_text(sx, cy - hh / 2, hw - 12, hh, head, min(tp + 2, 28), on_color(pal.acc), on_color(pal.acc), pad=(6, 10), bg=pal.acc))
        return _geo(ink, w, h) + "".join(out)
    hh, lean, rh, lab_w, lab_h = got
    cx = w / 2
    ink.line([(cx, hh - 2), (cx, h - 4)], pal.acc, 7)
    for i, bn in enumerate(bones):
        r, right = divmod(i, 2)
        y = hh + 14 + r * rh
        lx = w - lab_w if right else 0
        ex = lx if right else lab_w
        ink.line([(ex, y + lab_h / 2), (cx, y + lab_h / 2 + lean)], lc, 4)
        out.append(_box(lx, y, lab_w, lab_h, tone(i), None, 0, 6))
        out.append(_text(lx, y, lab_w, lab_h, {"t": bn["t"], "b": "", "i": []}, tp, on_color(tone(i)), on_color(tone(i)), pad=(3, 8), bg=tone(i)))
        room = rh - lab_h - 18
        body = {"t": "", "b": "", "i": bn["i"]}
        if bn["i"]:
            out.append(_text(cx + 22 if right else 0, y + lab_h + 6, cx - 26, room, body, tp, pal.ink, pal.ink, align="left", at="top", pad=(0, 6)))
    out.append(_box(w * 0.1, 0, w * 0.8, hh, pal.acc, None, 0, 10))
    out.append(_text(w * 0.1, 0, w * 0.8, hh, head, min(tp + 2, 28), on_color(pal.acc), on_color(pal.acc), pad=(4, 14), bg=pal.acc))
    return _geo(ink, w, h) + "".join(out)


# ---------------------------------------------------------------- mindmap: one subject, branches on both sides

def _mindmap(spec, w, h, st):
    pal = _Pal(st)
    c = spec.get("center")
    mid = _words(c if isinstance(c, dict) else str(c or ""))
    br = [_words(b) for b in spec.get("branches", [])]
    half = math.ceil(len(br) / 2)
    sides = [list(range(half)), list(range(half, len(br)))]              # right first, then left
    cw = _clamp(w * 0.15, 104, 250)
    g1, g2 = _clamp(w * 0.045, 26, 84), _clamp(w * 0.022, 18, 40)
    full = (w - cw) / 2 - g1
    bare = not any(b["i"] for b in br)
    lw = min(full, 420.0) if bare else _clamp(w * 0.125, 82, 200)
    iw = full - lw - g2
    one = lambda s: {"t": "", "b": s, "i": []}                           # noqa: E731
    pad = 7

    def rows(i, tp):
        return [_tall(one(t), tp, iw - 8) + pad for t in br[i]["i"]]

    def tall(i, tp):
        return max(_tall({"t": br[i]["t"], "b": br[i]["b"], "i": []}, tp, lw - 16) + 12, sum(rows(i, tp)))
    for tp in range(_cap(st, w, h, 2), MIN - 1, -1):
        if all(sum(tall(i, tp) for i in s) + 14 * (len(s) - 1) <= h for s in sides if s):
            break
    tp = min(range(tp, max(MIN, tp - 4) - 1, -1), key=lambda q: (sum(_lines(t, _small(q), iw - 8) > 1 for b in br for t in b["i"]), -q))
    if not bare:                                                         # short points: the room they leave opens the branches
        want = max((_lines(t, _small(tp), iw - 8) > 1 and iw or text_width(t, _small(tp)) * 1.06 + 16 for b in br for t in b["i"]), default=iw)
        left_over = max(0.0, iw - want) * 0.8
        more = min(left_over * 0.6, 150.0)
        g1, lw, iw = g1 + more, lw + min(left_over - more, 60.0), max(want, iw - left_over)
    ink, out = _Ink(), []
    ch = _clamp(_tall(mid, min(tp + 3, 30), cw - 24) + 34, 70, h * 0.8)
    x0, cy = (w - cw) / 2, h / 2
    for k, s in enumerate(sides):
        if not s:
            continue
        need_ = [tall(i, tp) for i in s]
        air = _clamp((h - sum(need_)) / len(s), 6, 999)
        grow = min(air * 0.62, 90.0)                                     # spare height opens the points first, then the branches
        gap = (h - sum(need_) - grow * len(s)) / len(s)
        y = gap / 2
        right = k == 0
        for i, nh in zip(s, need_):
            col = pal.tone(i)
            nh += grow
            my = y + nh / 2
            lx = x0 + cw + g1 if right else x0 - g1 - lw
            lab = {"t": br[i]["t"], "b": br[i]["b"], "i": []}
            lh = min(nh, _clamp(_tall(lab, tp, lw - 16) + 18, 40, 130))
            a = (x0 + cw - 6, cy) if right else (x0 + 6, cy)
            b = (lx, my) if right else (lx + lw, my)
            ink.line(_curve(a, b), col, 4)
            out.append(_box(lx, my - lh / 2, lw, lh, col, None, 0, 8))
            out.append(_text(lx, my - lh / 2, lw, lh, lab, tp, on_color(col), on_color(col), pad=(3, 8), bg=col))
            rs = rows(i, tp)
            open_ = min(26.0, (nh - sum(rs)) / max(len(rs), 1))
            yy = my - (sum(rs) + open_ * len(rs)) / 2
            for t, rh in zip(br[i]["i"], rs):
                rh += open_
                base = yy + rh - 3
                ix = lx + lw + g2 if right else lx - g2 - iw
                tw = min(iw, text_width(t, _small(tp)) * 1.06 + 14)
                if _lines(t, _small(tp), iw - 8) > 1:
                    tw = iw
                start = (lx + lw, my) if right else (lx, my)
                end = (ix, base) if right else (ix + iw, base)
                far = (ix + tw, base) if right else (ix + iw - tw, base)
                ink.line(_curve(start, end, 0.55) + [far], mix(col, pal.ground, 0.35), 1.8)
                th = _tall(one(t), tp, iw - 8)
                out.append(_text(ix, base - th - 1, iw, th, one(t), tp, pal.ink, pal.ink, align="left" if right else "right", pad=(0, 4)))
                yy += rh
            y += nh + gap
    out.append(_box(x0, cy - ch / 2, cw, ch, pal.acc, None, 0, min(ch / 2, 34)))
    out.append(_text(x0, cy - ch / 2, cw, ch, mid, min(tp + 3, 30), on_color(pal.acc), on_color(pal.acc), pad=(6, 12), bg=pal.acc))
    return _geo(ink, w, h) + "".join(out)


# ---------------------------------------------------------------- venn: what two or three groups share

def _card(x, y, w, h, n, tp, col, pal, fill=None):
    """A note card with a coloured edge on its left."""
    fill = fill or pal.ground
    return (_box(x, y, w, h, fill, pal.hair, 1, 4) + _box(x, y, 6, h, col, None, 0, 0)
            + _text(x + 6, y, w - 6, h, n, tp, pal.ink, pal.muted, align="left", pad=(6, 14), bg=fill))


def _venn(spec, w, h, st):
    pal = _Pal(st)
    sets = [_words(s) for s in spec.get("sets", [])][:3]
    both = _words(spec.get("overlap") or "")
    hi = _cap(st, w, h)
    ink, out = _Ink(), []
    cols = [pal.slate, pal.acc, mix(pal.ink, pal.ground, 0.4)] if len(sets) == 3 else [pal.slate, pal.acc]
    deep = lambda c: mix(c, pal.ink, 0.45)                               # noqa: E731
    if len(sets) == 2:                                                   # all words inside, when the ovals are large enough
        rx = min((h / 2 - 2) * 1.95, w / (4 - 0.72))
        ry = min(h / 2 - 2, rx * 1.02)
        lens = rx * 0.72
        x1, x2 = w / 2 - rx + lens / 2, w / 2 + rx - lens / 2
        inner = 2 * rx - lens
        area = [(x1 - rx + inner * 0.17, inner * 0.77), (x2 + rx - inner * 0.94, inner * 0.77)]
        tp = _pick([(s, area[0][1] - 8, ry * 1.12) for s in sets] + [(both, lens * 0.82, ry * 1.05)], hi)
        room = lambda q: 2 * (rx * math.sqrt(max(0.0, 1 - (_tall(both, q, lens * 0.8) / 2 / ry) ** 2)) - rx + lens / 2)     # noqa: E731
        while tp >= 16 and room(tp) < min(lens * 0.8, max([text_width(both["t"], tp, True)] + [text_width("\u2022 " + i, _small(tp)) for i in both["i"]]) * 1.05 + 8):
            tp -= 1                                                      # the shared words stay inside the lens at its narrow ends too
        if tp >= 16 and ry > h * 0.4:
            for cx, c in ((x1, cols[0]), (x2, cols[1])):
                ink.ell(cx, h / 2, rx, ry, c, 0.13, c, 2.5)
            grounds = [mix(c, pal.ground, 0.87) for c in cols]
            for s, (x, aw), c, g in zip(sets, area, cols, grounds):
                out.append(_text(x, h / 2 - ry * 0.6, aw, ry * 1.2, s, tp, deep(c), pal.ink, align="left" if s["i"] else "center", pad=(0, 4), bg=g))
            g = mix(cols[1], grounds[0], 0.87)
            lw = min(lens * 0.86, max([text_width(both["t"], tp, True)] + [text_width("\u2022 " + i, _small(tp)) for i in both["i"]]) * 1.05 + 8)
            out.append(_text(w / 2 - lw / 2, h / 2 - ry * 0.56, lw, ry * 1.12, both, tp, pal.ink, pal.ink, align="left" if both["i"] else "center", pad=(0, 0), bg=g))
            return _geo(ink, w, h) + "".join(out)
    notes = [(s, c) for s, c in zip(sets, cols)] + ([(both, pal.acc if len(sets) == 2 else pal.ink)] if both["t"] or both["i"] else [])
    tall_box = w < h * 1.2
    if tall_box:                                                         # circles on top, notes in two columns under them
        zone = (0.0, 0.0, w, h * 0.5)
        cw, rows = (w - 14) / 2, math.ceil(len(notes) / 2)
        rh = (h * 0.5 - 16 - 10 * (rows - 1)) / rows
        slots = [((i % 2) * (cw + 14), h * 0.5 + 16 + (i // 2) * (rh + 10), cw, rh) for i in range(len(notes))]
        if len(notes) % 2:                                               # a lone last note takes the whole row
            slots[-1] = (0.0, slots[-1][1], w, rh)
    else:
        side = _clamp(w * 0.29, 170, 520)
        zone = (side + 24, 0.0, w - 2 * side - 48, h)
        left = [i for i in range(len(notes)) if i in ((0, 1) if len(sets) == 3 else (0,))]
        right = [i for i in range(len(notes)) if i not in left]
        slots = [None] * len(notes)
        for x, group in ((0.0, left), (w - side, right)):
            rh = min((h - 14 * (len(group) - 1)) / max(len(group), 1), 330.0)
            y0 = (h - rh * len(group) - 14 * (len(group) - 1)) / 2
            for k, i in enumerate(group):
                slots[i] = (x, y0 + k * (rh + 14), side, rh)
    tp = _pick([(nd, s[2] - 34, s[3] - 14) for (nd, _), s in zip(notes, slots)], hi) or MIN
    for (nd, c), (x, y, cw, rh) in zip(notes, slots):
        out.append(_card(x, y, cw, rh, nd, tp, c, pal))
    zx, zy, zw, zh = zone
    if len(sets) == 3:
        r = min(zw / 3.1, zh / 2.93)
        d = r * 1.08
        cx, cy = zx + zw / 2, zy + zh / 2 + r * 0.03
        pts = [(cx, cy - d * 0.577), (cx - d / 2, cy + d * 0.289), (cx + d / 2, cy + d * 0.289)]
        marks = [(pts[0][0], pts[0][1] - r * 0.42), (pts[1][0] - r * 0.42, pts[1][1] + r * 0.28), (pts[2][0] + r * 0.42, pts[2][1] + r * 0.28)]
        core = (cx, cy, r * 0.62)
    else:
        r = min(zw / 3.3, zh / 2.05)
        cx, cy = zx + zw / 2, zy + zh / 2
        pts = [(cx - r * 0.62, cy), (cx + r * 0.62, cy)]
        marks = [(cx - r * 1.05, cy), (cx + r * 1.05, cy)]
        core = (cx, cy, r * 0.64)
    for (px, py), c in zip(pts, cols):
        ink.ell(px, py, r, r, c, 0.15, c, 2.5)
    names = [({"t": s["t"], "b": "", "i": []}, r * (0.98 if len(sets) == 3 else 0.72), r * 0.6) for s in sets]
    lp = _pick(names, tp + 1) or MIN
    for (nd, lw, lh), (px, py), c in zip(names, marks, cols):
        out.append(_text(px - lw / 2, py - lh / 2, lw, lh, nd, lp, deep(c), pal.ink, pad=(0, 0), bg=mix(c, pal.ground, 0.85)))
    if both["t"]:
        nd = {"t": both["t"], "b": "", "i": []}
        cp = _pick([(nd, core[2], r * 0.55)], lp)
        if cp:
            out.append(_text(core[0] - core[2] / 2, core[1] - r * 0.29, core[2], r * 0.58, nd, cp, pal.ink, pal.ink, pad=(0, 0), bg=mix(pal.acc, pal.ground, 0.72)))
    return _geo(ink, w, h) + "".join(out)


# ---------------------------------------------------------------- onion: rings from the outside in

def _onion(spec, w, h, st):
    pal = _Pal(st)
    rings = [_words(r) for r in spec.get("rings", [])]
    n = len(rings)
    d = min(h, w * (0.46 if w < h * 1.7 else 0.42))
    x = d + _clamp(w * 0.06, 34, 110)
    if w > h * 1.9:                                                      # a wide box: the notes keep a line length that reads
        note_w = min(w - x, 980.0)
        off = (w - x - note_w) / 2
    else:
        note_w, off = w - x, 0.0
    x += off
    cx, top, band = off + d / 2, (h - d) / 2, d / n
    rh = band if d > h * 0.8 else min(h / n, 190.0)                       # each note level with its ring
    y0 = (h - rh * n) / 2
    tp = _pick([(r, note_w - 40, rh - 22) for r in rings], _cap(st, w, h)) or MIN
    ink, lines, out, nums = _Ink(), _Ink(), [], []
    for k, r in enumerate(rings):
        col = mix(pal.acc, pal.ground, 0.86 * (1 - k / max(n - 1, 1)) ** 0.8)
        dk = d * (n - k) / n
        ink.ell(cx, top + d - dk / 2, dk / 2, dk / 2, col, 1.0, pal.ground, 3)
        my, cy = top + band * (k + 0.5), y0 + rh * (k + 0.5)
        q = _clamp(band * 0.34, 15, 30)
        nums.append(_text(cx - 40, my - q, 80, 2 * q, {"t": str(k + 1), "b": "", "i": []}, round(_clamp(q * 1.1, MIN, 28)), on_color(col), on_color(col), pad=(0, 0), bg=col))
        lc = mix(pal.slate, pal.ground, 0.25)
        lines.dot(cx + 34, my, 4.5, lc)
        path = [(cx + 34, my), (max(x - 40, cx + d / 2 + 6), my), (x - 14, cy), (x - 2, cy)]
        lines.line(path if abs(my - cy) > 2 else [path[0], path[-1]], lc, 1.8)
        fill = mix(pal.acc, pal.ground, 0.94) if k == n - 1 else pal.ground
        out.append(_card(x, cy - rh / 2 + 5, note_w, rh - 10, r, tp, mix(pal.acc, pal.ground, min(0.6, 0.6 * (1 - k / max(n - 1, 1)))), pal, fill))
    return _geo(ink, w, h) + _geo(lines, w, h) + "".join(nums) + "".join(out)


# ---------------------------------------------------------------- versus: two sides, aspect by aspect

def _versus(spec, w, h, st):
    pal = _Pal(st)
    rows = [r for r in spec.get("rows", []) if isinstance(r, dict)]
    left, right = _words(spec.get("left") or {}), _words(spec.get("right") or {})
    gap = 8.0
    cell = lambda s: {"t": "", "b": str(s or ""), "i": []}                # noqa: E731
    name = lambda s: {"t": str(s or ""), "b": "", "i": []}                # noqa: E731
    vgap = _clamp(h * 0.014, 5, 12)
    for tp in range(_cap(st, w, h), MIN - 1, -1):
        lw = _clamp(max(text_width(str(r.get("label") or ""), tp, True) for r in rows) * 1.03 + 24, 84, w * 0.18)
        sw = (w - lw - 2 * gap) / 2
        head = max(_tall(left, tp, sw - 50), _tall(right, tp, sw - 50)) + 20
        need_ = [max(_tall(cell(r.get("left")), tp, sw - 44), _tall(cell(r.get("right")), tp, sw - 44), _tall(name(r.get("label")), tp, lw - 16)) + 14 for r in rows]
        if head + sum(need_) + vgap * len(rows) <= h:
            break
    spare = max(0.0, h - head - sum(need_) - vgap * len(rows))
    head += min(spare * 0.12, 34)
    add = min((h - head - sum(need_) - vgap * len(rows)) / len(rows), 70.0) if spare else 0
    y = max(0.0, (h - head - sum(need_) - add * len(rows) - vgap * len(rows)) / 2)
    xr = sw + lw + 2 * gap
    out, ink = [], _Ink()
    for x, nd, c in ((0.0, left, pal.slate), (xr, right, pal.acc)):
        out.append(_box(x, y, sw, head, c, None, 0, 8))
        out.append(_text(x, y, sw, head, nd, tp, on_color(c), on_color(c), pad=(6, 18), bg=c))
    q = min(head, lw) / 2 - 1
    ink.dot(sw + gap + lw / 2, y + head / 2, round(q, 1), pal.ink)
    out.append(_text(sw + gap, y, lw, head, name("VS"), round(_clamp(q * 0.8, MIN, 24)), on_color(pal.ink), on_color(pal.ink), pad=(0, 0), bg=pal.ink))
    short = all(_lines(str(r.get("left") or ""), _small(tp), sw - 44) <= 1 for r in rows)
    y += head + vgap
    for r, nh in zip(rows, need_):
        nh += add
        for k, (x, side, c) in enumerate(((0.0, "left", pal.slate), (xr, "right", pal.acc))):
            win = r.get("better") == side
            fill = mix(c, pal.ground, 0.82) if win else mix(c, pal.ground, 0.95)
            out.append(_box(x, y, sw, nh, fill, None, 0, 4))
            if win:                                                       # the stronger side: a solid edge towards the middle
                out.append(_box(x + (sw - 7 if side == "left" else 0), y, 7, nh, c, None, 0, 0))
            nd = {"t": str(r.get(side) or ""), "b": "", "i": []} if win else cell(r.get(side))
            size = _small(tp) if win else tp
            out.append(_text(x, y, sw, nh, nd, size, pal.ink, pal.ink if win else mix(pal.ink, pal.muted, 0.5), align="right" if k == 0 and short else "left", pad=(4, 20), bg=fill))
        out.append(_box(sw + gap, y, lw, nh, pal.cool, pal.hair, 1, 4))
        out.append(_text(sw + gap, y, lw, nh, name(r.get("label")), tp, pal.ink, pal.ink, pad=(3, 6), bg=pal.cool))
        y += nh + vgap
    return _geo(ink, w, h) + "".join(out)


# ---------------------------------------------------------------- roadmap: phases along a winding road

def _roadmap(spec, w, h, st):
    pal = _Pal(st)
    ph = [p if isinstance(p, dict) else {"label": str(p)} for p in spec.get("phases", [])]
    n = len(ph)
    now = next((i for i, p in enumerate(ph) if p.get("current")), None)
    heads = [{"t": str(p.get("when") or ""), "b": "", "i": []} for p in ph]
    names = [{"t": str(p.get("label") or ""), "b": "", "i": []} for p in ph]
    body = [{"t": "", "b": str(p.get("text") or ""), "i": _words(p)["i"]} for p in ph]
    road, ahead = mix(pal.slate, pal.ground, 0.1), mix(pal.slate, pal.ground, 0.62)
    top_px = _cap(st, w, h, 1)
    amp, thick = _clamp(h * 0.06, 9, 44), _clamp(h * 0.038, 12, 26)
    cw = w / n
    reach = h / 2 - amp - thick - 14                                       # height on each side of the road

    def fits(tp, bw, card_h, head_w, head_h):
        up = min(tp + 6, 34)
        return all(_tall(b, tp, bw - 30) <= card_h - 16 for b in body) and \
            all(_lines(a["t"], up, head_w, True) == 1 and up * 1.3 + _tall(c, tp + 1, head_w) <= head_h for a, c in zip(heads, names))
    flat = next((tp for tp in range(top_px, MIN - 1, -1) if fits(tp, cw - 18, reach, cw - 24, reach)), 0)
    rh = h / n
    lw, amp_v = _clamp(w * 0.26, 110, 260), 12.0
    tall = next((tp for tp in range(top_px, MIN - 1, -1) if fits(tp, w - lw - 2 * amp_v - thick * 2.1 - 36, rh - 10, lw - 8, rh - 6)), 0)
    ink, over, out = _Ink(), _Ink(), []
    solid = lambda i: pal.acc if (now is None or i == now) else road if i < now else pal.ground   # noqa: E731

    def stone(x, y, i):
        r = thick * (1.05 if i == now else 0.86)
        over.dot(x, y, round(r + 4, 1), pal.ground)
        over.dot(x, y, round(r, 1), solid(i), None if solid(i) != pal.ground else road, 3 if solid(i) == pal.ground else 0)
        c = solid(i)
        return _text(x - r, y - r, 2 * r, 2 * r, {"t": str(i + 1), "b": "", "i": []}, round(_clamp(r * 1.05, MIN, 24)), on_color(c) if c != pal.ground else road, pal.ink, pad=(0, 0), bg=c)

    def track(pts, cut):
        """The road, in the accent up to the current phase, with a dashed line along its middle."""
        done, rest = pts[:cut + 1], pts[cut:]
        if len(rest) > 1:
            ink.line(rest, ahead if now is not None else road, thick)
        if now is not None and len(done) > 1:
            ink.line(done, mix(pal.acc, pal.ground, 0.25), thick)
        ink.line(pts, pal.ground, 2, dash=True)

    def note(x, y, bw, bh, i, tp, at):
        c = pal.acc if i == now else pal.hair
        fill = pal.soft if i == now else pal.cool
        return (_box(x, y, bw, bh, fill, c, 1.5 if i == now else 1, 8)
                + _text(x, y, bw, bh, body[i], tp, pal.ink, pal.ink, align="left", at=at, pad=(8, 14), bg=fill))
    if flat and flat + (3 if w > h * 1.6 else 0) - (6 if cw < 175 else 0) >= tall or not tall:
        tp = flat or MIN
        up = min(tp + 6, 34)
        full = max(_tall(b, tp, cw - 48) for b in body) + 16
        card = min(reach, max(min(full * 1.6, full + 80), 90.0, min(reach, up * 1.3 + max(_tall(c, tp + 1, cw - 24) for c in names) + 16)))
        mid = h / 2
        ys = [mid + (amp if i % 2 else -amp) for i in range(n)]
        pts = [(0.0, mid)]
        for i, y in enumerate(ys):
            x = cw * (i + 0.5)
            pts += _curve(pts[-1], (x, y), 0.45, n=16)[1:]
        cut = 16 * ((now if now is not None else -1) + 1)
        pts += _curve(pts[-1], (w - thick * 1.7, mid), 0.45, n=16)[1:]
        track(pts, max(cut, 0))
        ink.poly([(w - thick * 1.8, mid - thick * 1.15), (w, mid), (w - thick * 1.8, mid + thick * 1.15)], ahead if now is not None else road)
        for i, y in enumerate(ys):
            x, below = cw * i, i % 2 == 0                                   # a crest carries its card under the road, a dip over it
            edge = mid + amp + thick + 10 if below else mid - amp - thick - 10
            cx = x + cw / 2
            said = bool(body[i]["b"] or body[i]["i"])
            if said:
                out.append(note(x + 9, edge if below else edge - card, cw - 18, card, i, tp, "center"))
                over.line([(cx, y), (cx, edge)], pal.acc if i == now else road, 2)
            nh = _tall(names[i], tp + 1, cw - 24) + 4
            hh = up * 1.3
            hy = y - thick - 12 - hh - nh if below else y + thick + 12
            out.append(_text(x + 6, hy, cw - 12, hh, heads[i], up, pal.acc if i == now or now is None else pal.slate, pal.ink, pad=(0, 4)))
            out.append(_text(x + 6, hy + hh, cw - 12, nh, names[i], tp + 1, pal.ink, pal.ink, at="top", pad=(0, 4)))
            out.append(stone(cx, y, i))
        return _geo(ink, w, h) + _geo(over, w, h) + "".join(out)
    tp, up = tall, min(tall + 6, 34)                                        # a narrow box: the road runs down, dates left, work right
    amp = 12.0
    cx0 = lw + amp + thick * 1.1 + 12
    pts, xs = [(cx0, thick / 2)], [cx0 + (amp if i % 2 else -amp) for i in range(n)]
    for i, x in enumerate(xs):
        pts += _curve(pts[-1], (x, rh * (i + 0.5)), 0.45, True, 16)[1:]
    pts += _curve(pts[-1], (cx0, h - thick / 2), 0.45, True, 16)[1:]
    track(pts, 16 * ((now if now is not None else -1) + 1))
    for i, x in enumerate(xs):
        cy = rh * (i + 0.5)
        nh = _tall(names[i], tp + 1, lw - 8)
        y0 = cy - (up * 1.3 + nh) / 2
        out.append(_text(0, y0, lw, up * 1.3, heads[i], up, pal.acc if i == now or now is None else pal.slate, pal.ink, align="right", pad=(0, 4)))
        out.append(_text(0, y0 + up * 1.3, lw, nh + 2, names[i], tp + 1, pal.ink, pal.ink, align="right", at="top", pad=(0, 4)))
        bh = min(rh - 10, max(_tall(body[i], tp, w - cx0 - amp - thick - 54) + 26, rh * 0.6))
        bx = cx0 + amp + thick + 24
        if body[i]["b"] or body[i]["i"]:
            over.line([(x, cy), (bx, cy)], pal.acc if i == now else road, 2)
            out.append(note(bx, cy - bh / 2, w - bx, bh, i, tp, "center"))
        out.append(stone(x, cy, i))
    return _geo(ink, w, h) + _geo(over, w, h) + "".join(out)


# ---------------------------------------------------------------- schema

def check(b, p) -> list:
    """Schema errors of these kinds, with paths."""
    k = b.get("diagram")
    lst = lambda key: b.get(key) if isinstance(b.get(key), list) else None          # noqa: E731

    def count(key, lo, hi, what):
        v = lst(key)
        if v is None or not lo <= len(v) <= hi:
            return [f"{p}.{key}: a {k} needs {lo} to {hi} {what}"]
        return []

    def named(key, items=False, name="label"):
        errs = []
        for i, x in enumerate(lst(key) or []):
            if not isinstance(x, dict) or not str(x.get(name) or "").strip():
                errs.append(f"{p}.{key}[{i}]: needs a '{name}'")
            elif items and x.get("items") is not None and not isinstance(x["items"], list):
                errs.append(f"{p}.{key}[{i}].items: must be a list")
        return errs
    if k == "swimlane":
        errs = count("lanes", 2, 6, "lanes") + count("steps", 3, 12, "steps")
        if errs:
            return errs + named("steps")
        names = [str(x.get("label") if isinstance(x, dict) else x) for x in b["lanes"]]
        for i, s in enumerate(b["steps"]):
            if not isinstance(s, dict) or not str(s.get("label") or "").strip():
                errs.append(f"{p}.steps[{i}]: needs a 'label'")
                continue
            v = s.get("lane")
            if not (isinstance(v, int) and not isinstance(v, bool) and 0 <= v < len(names) or isinstance(v, str) and v in names):
                errs.append(f"{p}.steps[{i}].lane: {v!r} is not a lane (index 0 to {len(names) - 1}, or one of {names})")
            to = s.get("to")
            for t in (to if isinstance(to, list) else [] if to is None else [to]):
                j = t.get("step") if isinstance(t, dict) else t
                if not isinstance(j, int) or isinstance(j, bool) or not 0 <= j < len(b["steps"]) or j == i:
                    errs.append(f"{p}.steps[{i}].to: {j!r} is not another step (index 0 to {len(b['steps']) - 1})")
        if b.get("phases") is not None:
            errs += named("phases") if isinstance(b["phases"], list) else [f"{p}.phases: must be a list of {{label, span}}"]
            spans = [x.get("span", 1) for x in lst("phases") or [] if isinstance(x, dict)]
            if any(not isinstance(v, int) or v < 1 for v in spans):
                errs.append(f"{p}.phases: span is the number of steps in the phase, 1 or more")
            elif sum(spans) > len(b["steps"]):
                errs.append(f"{p}.phases: spans add up to {sum(spans)}, there are {len(b['steps'])} steps")
        return errs
    if k == "decision":
        errs = count("nodes", 4, 12, "nodes") + named("nodes")
        ids = [str(x.get("id")) for x in lst("nodes") or [] if isinstance(x, dict)]
        if len(set(ids)) != len(ids) or "None" in ids:
            errs.append(f"{p}.nodes: every node needs its own 'id'")
        for i, x in enumerate(lst("nodes") or []):
            if isinstance(x, dict) and x.get("kind") not in (None, "start", "step", "check", "end"):
                errs.append(f"{p}.nodes[{i}].kind: '{x['kind']}' not in ('start', 'step', 'check', 'end')")
        edges = lst("edges")
        if not edges or len(edges) > 24:
            return errs + [f"{p}.edges: a decision needs 1 to 24 edges [{{from, to, label}}]"]
        for i, e in enumerate(edges):
            bad = [str(e.get(s)) for s in ("from", "to") if str(e.get(s)) not in ids] if isinstance(e, dict) else ["not an object"]
            if bad:
                errs.append(f"{p}.edges[{i}]: no node with id {', '.join(bad)}")
            elif e["from"] == e["to"]:
                errs.append(f"{p}.edges[{i}]: runs from a node to itself")
        return errs
    if k == "org":
        root = b.get("root")
        if not isinstance(root, dict) or not str(root.get("label") or "").strip():
            return [f"{p}.root: an org needs a root {{label, sub, items, children}}"]
        errs, seen = [], [0]

        def walk(x, q, d):
            seen[0] += 1
            if not isinstance(x, (dict, str)) or isinstance(x, dict) and not str(x.get("label") or "").strip():
                errs.append(f"{q}: needs a 'label'")
                return
            for i, c in enumerate((x.get("children") or []) if isinstance(x, dict) else []):
                if d >= 2:
                    errs.append(f"{q}.children: an org shows at most 3 levels")
                    return
                walk(c, f"{q}.children[{i}]", d + 1)
        walk(root, f"{p}.root", 0)
        if not root.get("children"):
            errs.append(f"{p}.root.children: an org needs at least one child")
        return errs + ([f"{p}.root: {seen[0]} boxes, at most 18"] if seen[0] > 18 else [])
    if k == "fishbone":
        return ([] if str(b.get("head") or "").strip() else [f"{p}.head: a fishbone needs the problem at its head"]) + count("bones", 3, 8, "bones") + named("bones", True)
    if k == "mindmap":
        return ([] if b.get("center") else [f"{p}.center: a mindmap needs its subject in the middle"]) + count("branches", 3, 8, "branches") + named("branches", True)
    if k == "venn":
        errs = count("sets", 2, 3, "sets") + named("sets", True)
        ov = b.get("overlap")
        return errs + ([] if isinstance(ov, dict) and (ov.get("label") or ov.get("items")) else [f"{p}.overlap: a venn needs what the sets share {{label, items}}"])
    if k == "onion":
        return count("rings", 3, 5, "rings, from the outside in") + named("rings")
    if k == "versus":
        errs = [f"{p}.{s}: a versus needs a title for each side {{title, sub}}" for s in ("left", "right")
                if not (isinstance(b.get(s), dict) and str(b[s].get("title") or b[s].get("label") or "").strip())]
        errs += count("rows", 3, 8, "rows") + named("rows")
        return errs + [f"{p}.rows[{i}].better: 'left' or 'right'" for i, r in enumerate(lst("rows") or [])
                       if isinstance(r, dict) and r.get("better") not in (None, "", "left", "right")]
    if k == "roadmap":
        return count("phases", 3, 6, "phases") + named("phases", True)
    return []
