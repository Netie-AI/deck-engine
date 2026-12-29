"""SVG charts sized to an exact box. Each chart also carries its data (data-chart) so the
PPTX exporter can rebuild it as a native, editable PowerPoint chart.

Report annotations are optional and off unless a spec asks for them: highlight, value_labels,
notes, target {value, label}, delta {from, to} and cagr {from, to, label}. They are drawn into the
SVG for the browser and listed in the native JSON as "marks" (lines, arrows, pills and dots in chart
pixels) with the plot "frame", so the PPTX exporter lays the native chart out on the same plot box
and rebuilds every mark as a native shape over it. No annotation becomes a picture.

The old number form of target (target: 90, target_label) reads as target {value, label}; line and area
keep their own look for it and list it as marks too. Waterfalls take highlight, notes, target, delta and
y_min (a number, or "auto": the axis starts above zero so small steps on large totals show; the cut total
bars carry a break mark)."""
from __future__ import annotations

import math
import re

from . import office
from .util import attr_json, contrast, esc, fmt_num, is_cjk, luminance, mix, nice_ticks, on_color, plain, text_width

KINDS = ("column", "stacked", "hbar", "line", "area", "combo", "waterfall", "donut", "scatter", "bubble", "dumbbell",
         "radar", "gantt", "tornado", "stacked100", "pareto", "lollipop", "slope", "bullet", "waffle", "sankey", "payback")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
YM = re.compile(r"^(\d{4})(?:[-/.]|年\s*)(\d{1,2})月?$")                      # 2026-06, 2026/6, 2026年6月
YMD = re.compile(r"^(\d{4})(?:[-/.]|年\s*)(\d{1,2})(?:[-/.]|月\s*)(\d{1,2})日?$")  # 2026-01-04, 2026年1月4日


def _axis(spec: dict, lo: float, hi: float) -> list[float]:
    """The ticks of a value axis. A range somebody set is kept as it was set: 95.5 to 98.5 is not rounded out to 95 to 99."""
    ticks, step = nice_ticks(lo, hi, 4)
    a, b = spec.get("y_min"), spec.get("y_max")
    if not (_isnum(a) and _isnum(b) and b > a) or (ticks[0], ticks[-1]) == (a, b):
        return ticks
    k = next((k for k in (3, 4, 2, 5) if abs(round((b - a) / k, 2) - (b - a) / k) < 1e-9), 4)
    return [round(a + (b - a) * i / k, 6) for i in range(k + 1)]


def _group(spec: dict, band: float, nb: int, n: int, usual: float) -> float:
    """How wide the bars of one label stand together. `gap`: the free space in % of one bar, as PowerPoint counts it, or "auto":
    few bars stand apart and do not become slabs, many stand close so each is still wide enough to read."""
    g = spec.get("gap")
    if g == "auto":
        return band * (usual if nb > 1 else .40 if n <= 3 else .54 if n <= 5 else .62 if n <= 10 else .74)
    if isinstance(g, (int, float)) and not isinstance(g, bool):
        return band * nb / (nb + max(5, min(400, g)) / 100)
    return band * usual


def short_dates(cats, lang: str = "en") -> list:
    """Axis labels for date categories as a reader says them: 2026-06 .. 2026-11 reads Jun .. Nov
    (6月 .. 11月 in Chinese), with a two-digit year when the months span years; days in one year read
    4 Jan (1月4日). Anything else is returned as it is. Only the drawn label changes: highlights and
    notes still name the category as the data does."""
    s = [str(c).strip() for c in cats or []]
    if len(s) < 2:
        return list(cats or [])
    zh = lang == "zh"
    m = [YM.match(c) for c in s]
    if all(m) and all(1 <= int(x.group(2)) <= 12 for x in m):
        one = len({x.group(1) for x in m}) == 1
        return [(f"{int(x.group(2))}月" if one else f"{x.group(1)[2:]}年{int(x.group(2))}月") if zh else
                (MONTHS[int(x.group(2)) - 1] if one else f"{MONTHS[int(x.group(2)) - 1]} {x.group(1)[2:]}") for x in m]
    d = [YMD.match(c) for c in s]
    if all(d) and len({x.group(1) for x in d}) == 1 and all(1 <= int(x.group(2)) <= 12 and 1 <= int(x.group(3)) <= 31 for x in d):
        return [f"{int(x.group(2))}月{int(x.group(3))}日" if zh else f"{int(x.group(3))} {MONTHS[int(x.group(2)) - 1]}" for x in d]
    return list(cats)


def _labels(spec) -> list:
    """The category labels as drawn (see short_dates); the data keeps its own names."""
    cats = spec.get("categories", [])
    lang = spec.get("_lang") or ("zh" if any(is_cjk(c) for k in ("title", "note", "unit") for c in str(spec.get(k) or "")) else "en")
    return short_dates(cats, lang)
# Point charts take "points": [{"label", "x", "y", "size"?}] instead of categories and values.
POINT_KINDS = ("scatter", "bubble")
# Kinds whose every figure (a share, a running total, a closed shape) is worked out from all the values: with one
# missing they would show figures nobody gave, so they are refused. The other kinds leave the place empty.
WHOLE_KINDS = ("waterfall", "donut", "stacked100", "pareto", "payback", "slope", "waffle", "radar")
NUM = "var(--f-num)"
BODY = "var(--f-body)"


def _wrap(label: str, max_w: float, px: float, max_lines=2) -> list[str]:
    label = str(label)
    if text_width(label, px) <= max_w:
        return [label]
    words = label.split(" ") if " " in label else list(label)
    joiner = " " if " " in label else ""
    lines, cur = [], ""
    for w in words:
        trial = (cur + joiner + w) if cur else w
        if text_width(trial, px) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip() + "..."
    return lines


# An axis tick label is the scale the engine chose, not a claim: page_text reports it under "ticks".
TICK = 'data-tick=""'


def _text(x, y, s, px, fill, anchor="middle", weight=400, family="var(--f-body)", extra=""):
    px = max(14, px)  # governance floor: nothing on a 1920 slide below 14px
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{px}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}" style="font-family:{family}" {extra}>{esc(s)}</text>')


def _series_colors(spec, st):
    out = []
    for i, s in enumerate(spec["series"]):
        out.append(s.get("color") or st.series(i))
    return out


def _legend(spec, colors, st, x, y, w, pol=False):
    items = []
    cx = x
    px = st.t["small"] - 1
    for s, col in zip(spec["series"], colors):
        name = s.get("name", "")
        if not name:
            continue
        if spec.get("chart") == "dumbbell":   # dots, as the chart draws them
            rr = px * 0.36
            items.append(f'<circle cx="{cx + rr:.1f}" cy="{y - px * 0.32:.1f}" r="{rr:.1f}" fill="{col}"/>')
            tx = cx + 2 * rr + 8
        elif pol:  # report look: a small square key for every series, top left
            q = px * 0.6
            items.append(f'<rect x="{cx:.1f}" y="{y - px * 0.62:.1f}" width="{q:.1f}" height="{q:.1f}" rx="1" fill="{col}"/>')
            tx = cx + q + 8
        else:
            is_line = s.get("type") == "line" or spec["chart"] in ("line",)
            mark = (f'<rect x="{cx:.1f}" y="{y - px * 0.45:.1f}" width="22" height="4" rx="2" fill="{col}"/>' if is_line
                    else f'<rect x="{cx:.1f}" y="{y - px * 0.7:.1f}" width="{px * 0.75:.1f}" height="{px * 0.75:.1f}" rx="2" fill="{col}"/>')
            items.append(mark)
            tx = cx + (28 if is_line else px * 0.75 + 7)
        items.append(_text(tx, y, name, px, st.c["muted"], "start"))
        cx = tx + text_width(name, px) + 22
        if cx > x + w:
            break
    return "".join(items)


def render(spec: dict, w: float, h: float, st, chart_id="") -> str:
    kind = spec.get("chart", "column")
    if kind not in KINDS:
        raise ValueError(f"chart kind '{kind}' not in {KINDS}")
    spec = dict(spec)
    spec.setdefault("series", [])
    if "values" in spec and not spec["series"]:
        spec["series"] = [{"name": spec.get("name", ""), "values": spec["values"]}]
    from . import charts_more
    if spec.get("look") and kind in office.KINDS:   # an original's own look (canvas pages rebuilt from a PPTX)
        svg, native = office.svg(spec, w, h, st)
        native.update({"unit": spec.get("unit", ""), "decimals": spec.get("decimals"), "labels": bool(spec["look"].get("labels"))})
        return (f'<div class="chart" data-x="chart" data-id="{esc(chart_id)}" data-chart="{attr_json(native)}" '
                f'style="width:{w:.0f}px;height:{h:.0f}px">'
                f'<svg width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.0f} {h:.0f}">{svg}</svg></div>')
    if kind == "area" and any(v is None for s in spec["series"] for v in s["values"]):
        spec["chart"] = kind = "line"          # PowerPoint fills an area down to zero where a value is missing
    if kind == "stacked100":
        spec = charts_more.stacked100(spec)
        kind = "stacked"
    elif kind == "pareto":
        spec = charts_more.pareto(spec)
        kind = "combo"
    if kind in charts_more.DRAW:
        svg, native = charts_more.DRAW[kind](spec, w, h, st)
        native.update({"chart": kind, "unit": spec.get("unit", ""), "decimals": spec.get("decimals"),
                       "labels": spec.get("labels", True), "categories": _labels(spec)})
        return (f'<div class="chart" data-x="chart" data-id="{esc(chart_id)}" data-chart="{attr_json(native)}" '
                f'style="width:{w:.0f}px;height:{h:.0f}px">'
                f'<svg width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.0f} {h:.0f}">{svg}</svg></div>')
    fn = {"column": _bars, "stacked": _bars, "hbar": _hbar, "line": _line, "area": _line,
          "combo": _bars, "waterfall": _waterfall, "donut": _donut, "scatter": _points, "bubble": _points,
          "dumbbell": _dumbbell, "payback": _payback}[kind]
    svg, native = fn(spec, w, h, st)
    native.update({"chart": kind, "unit": spec.get("unit", ""), "decimals": spec.get("decimals"),
                   "labels": spec.get("labels", True), "categories": _labels(spec)})
    return (f'<div class="chart" data-x="chart" data-id="{esc(chart_id)}" data-chart="{attr_json(native)}" '
            f'style="width:{w:.0f}px;height:{h:.0f}px">'
            f'<svg width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.0f} {h:.0f}">{svg}</svg></div>')


# ---------------------------------------------------------------- report options (all optional)

def _polish(st) -> bool:
    """The work-report look (thin axis, mono figures, rounded bar tops, square keys) is hw-report's own."""
    return "hw-report" in (st.pack.get("name"), st.pack.get("look"))


def _grey(st) -> str:
    """Bars that are not highlighted: the pack's neutral, lightened when that neutral is a text grey."""
    n = st.c["neutral"]
    return mix(n, st.c["paper"], 0.62) if not st.dark and luminance(n) < 0.3 else n


def _at(ref, cats, n):
    """A category by index (negative counts from the end) or by name; None when it is not there."""
    if ref is None or isinstance(ref, bool):
        return None
    if isinstance(ref, (int, float)):
        if not float(ref).is_integer():
            return None
        j = int(ref)
        j = j + n if j < 0 else j
        return j if 0 <= j < n else None
    names = [str(c) for c in cats]
    return names.index(str(ref)) if str(ref) in names else None


def _hl_set(spec, n) -> set:
    """highlight: an index, a category name or a list of either."""
    raw = spec.get("highlight")
    if raw is None or raw is False:
        return set()
    items = raw if isinstance(raw, (list, tuple)) else [raw]
    cats = spec.get("categories", [])
    return {j for j in (_at(r, cats, n) for r in items) if j is not None}


def _vl(spec):
    """value_labels: all | last | highlight | false. None when the spec does not say (old defaults)."""
    v = spec.get("value_labels")
    if v is None:
        return None
    if v is True:
        return "all"
    return v if v in ("all", "last", "highlight") else False


def _shows(vl, j, n, hl, default=True) -> bool:
    if vl is None:
        return bool(default)
    return vl == "all" or (vl == "last" and j == n - 1) or (vl == "highlight" and j in hl)


def _target_of(spec):
    """target {value, label}; the old number form (target, target_label) is read the same way on every
    kind but line and area, which keep their own dashed line (_legacy_target)."""
    t = spec.get("target")
    if isinstance(t, dict):
        return t if _isnum(t.get("value")) else None
    if _isnum(t) and spec.get("chart") not in ("line", "area"):
        return {"value": t, "label": spec.get("target_label")}
    return None


def _legacy_target(spec):
    """Line and area: target as a number with target_label, drawn as before (warn colour, label at the
    right end) and listed as native marks so PowerPoint gets the line and the same axis."""
    t = spec.get("target")
    if not _isnum(t) or spec.get("chart") not in ("line", "area"):
        return None
    return {"value": t, "label": spec.get("target_label", "Target")}


def _target_text(t, dec, unit) -> str:
    return str(t.get("label") or f"Target {fmt_num(t['value'], dec, unit)}")


def _ann(spec) -> dict:
    """The annotations a spec asks for; {} leaves the chart exactly as it was."""
    a = {}
    if isinstance(spec.get("cagr"), dict):
        a["cagr"] = spec["cagr"]
    notes = spec.get("notes")
    if isinstance(notes, list):
        ok = [x for x in notes if isinstance(x, dict) and x.get("at") is not None and str(x.get("text", "")).strip()]
        if ok:
            a["notes"] = ok
    if _target_of(spec):
        a["target"] = _target_of(spec)
    if isinstance(spec.get("delta"), dict):
        a["delta"] = spec["delta"]
    return a


def _ann_px(st) -> int:
    return max(14, st.t["small"] - 2)


def _tw(s, px, mono=False, bold=False) -> float:
    if not mono:
        return text_width(s, px, bold)
    return sum(px if is_cjk(ch) else px * 0.62 for ch in plain(s)) * (1.03 if bold else 1.0)


def _pill_wh(lines, px, mono, bold=True, pad=10):
    px = max(14, px)
    return max(_tw(ln, px, mono, bold) for ln in lines) + 2 * pad, len(lines) * (px + 5) + 7


def _lab_rect(cx, base, s, px, mono=False, anchor="middle"):
    px = max(14, px)
    tw = _tw(s, px, mono, True)
    x0 = cx - tw / 2 if anchor == "middle" else (cx if anchor == "start" else cx - tw)
    return (x0, base - px * 0.82, x0 + tw, base + px * 0.22)


def _overlaps(a, b, pad=2.0) -> bool:
    return a[0] < b[2] + pad and b[0] < a[2] + pad and a[1] < b[3] + pad and b[1] < a[3] + pad


def _hits(box, ob) -> bool:
    return any(_overlaps(box, o) for o in ob)


def _lift(box, ob):
    """Move a box up until it clears everything it sits on."""
    x0, y0, x1, y1 = box
    for _ in range(16):
        hits = [o for o in ob if _overlaps((x0, y0, x1, y1), o)]
        if not hits:
            break
        dy = y1 - (min(o[1] for o in hits) - 6)
        y0, y1 = y0 - dy, y1 - dy
    return (x0, y0, x1, y1)


def _samples(pts, step=10.0):
    """Small boxes along a polyline, so labels can keep off the line itself."""
    out = []
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        k = max(1, int(math.hypot(x2 - x1, y2 - y1) / step))
        for q in range(k + 1):
            x, y = x1 + (x2 - x1) * q / k, y1 + (y2 - y1) * q / k
            out.append((x - 2, y - 2, x + 2, y + 2))
    return out


def _bar_path(x, y, w, h, fill, end="top", r=3.0):
    """A bar with its outer end rounded (report look); the base stays square."""
    r = max(0.0, min(r, w / 2, h / 2))
    if r < 0.5 or end is None:
        return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{fill}"/>'
    x1, y1 = x + w, y + h
    if end == "top":
        d = f"M{x:.1f},{y1:.1f}V{y + r:.1f}Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f}H{x1 - r:.1f}Q{x1:.1f},{y:.1f} {x1:.1f},{y + r:.1f}V{y1:.1f}Z"
    elif end == "bottom":
        d = f"M{x:.1f},{y:.1f}V{y1 - r:.1f}Q{x:.1f},{y1:.1f} {x + r:.1f},{y1:.1f}H{x1 - r:.1f}Q{x1:.1f},{y1:.1f} {x1:.1f},{y1 - r:.1f}V{y:.1f}Z"
    elif end == "right":
        d = f"M{x:.1f},{y:.1f}H{x1 - r:.1f}Q{x1:.1f},{y:.1f} {x1:.1f},{y + r:.1f}V{y1 - r:.1f}Q{x1:.1f},{y1:.1f} {x1 - r:.1f},{y1:.1f}H{x:.1f}Z"
    else:
        d = f"M{x1:.1f},{y:.1f}H{x + r:.1f}Q{x:.1f},{y:.1f} {x:.1f},{y + r:.1f}V{y1 - r:.1f}Q{x:.1f},{y1:.1f} {x + r:.1f},{y1:.1f}H{x1:.1f}Z"
    return f'<path d="{d}" fill="{fill}"/>'


class _Ink:
    """Annotation marks: drawn once in SVG for the browser and listed in chart pixels for the native
    PPTX rebuild (lines and arrows become connectors or freeforms, pills become rounded rectangles
    with live text, dots become ovals)."""

    def __init__(self):
        self.svg, self.marks = [], []

    def line(self, pts, color, w=1.2, dash=False, arrow=False, target=None):
        pts = [(float(x), float(y)) for x, y in pts]
        body, head = pts, ""
        if arrow and len(pts) >= 2:
            (x1, y1), (x2, y2) = pts[-2], pts[-1]
            d = math.hypot(x2 - x1, y2 - y1) or 1.0
            ux, uy = (x2 - x1) / d, (y2 - y1) / d
            al, aw = 9.0, 4.5
            bx, by = x2 - ux * al, y2 - uy * al
            body = pts[:-1] + [(bx + ux * 1.5, by + uy * 1.5)]
            head = (f'<polygon points="{x2:.1f},{y2:.1f} {bx - uy * aw:.1f},{by + ux * aw:.1f} '
                    f'{bx + uy * aw:.1f},{by - ux * aw:.1f}" fill="{color}"/>')
        da = ' stroke-dasharray="5 4"' if dash else ""
        cap = "butt" if dash else "round"
        self.svg.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in body)}" fill="none" stroke="{color}" '
                        f'stroke-width="{w}"{da} stroke-linejoin="round" stroke-linecap="{cap}"/>{head}')
        self.marks.append({"t": "line", "pts": [[round(x, 1), round(y, 1)] for x, y in pts], "color": color,
                           "w": w, "dash": dash, "arrow": arrow, **({"target": target} if target is not None else {})})

    def pill(self, box, lines, *, fill, stroke, color, px, mono=True, bold=True, r=None):
        x0, y0, x1, y1 = box
        w, h = x1 - x0, y1 - y0
        px = max(14, px)
        r = h / 2 if r is None else r
        sw = 1.2 if stroke else 0
        self.svg.append(f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r:.1f}" fill="{fill}"'
                        + (f' stroke="{stroke}" stroke-width="{sw}"' if stroke else "") + "/>")
        lh = px + 5
        y = y0 + h / 2 - lh * (len(lines) - 1) / 2 + px * 0.35
        for k, ln in enumerate(lines):
            self.svg.append(_text(x0 + w / 2, y + k * lh, ln, px, color, "middle", 700 if bold else 400, NUM if mono else BODY))
        self.marks.append({"t": "pill", "box": [round(x0, 1), round(y0, 1), round(w, 1), round(h, 1)], "r": round(r, 1),
                           "fill": fill, "stroke": stroke, "sw": sw, "lines": [str(x) for x in lines], "color": color,
                           "px": px, "mono": mono, "bold": bold})

    def dot(self, cx, cy, r, fill, stroke=None, sw=0.0):
        self.svg.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{fill}"'
                        + (f' stroke="{stroke}" stroke-width="{sw}"' if stroke else "") + "/>")
        self.marks.append({"t": "dot", "c": [round(cx, 1), round(cy, 1)], "r": r, "fill": fill, "stroke": stroke, "sw": sw})

    # shapes of the drawn kinds (sankey, waffle) and of diagrams_more: each is one native shape too
    def ell(self, cx, cy, rx, ry, fill=None, alpha=1.0, stroke=None, sw=0.0, dash=False):
        self.svg.append(f'<path d="M{cx - rx:.1f},{cy:.1f}a{rx:.1f},{ry:.1f} 0 1 0 {2 * rx:.1f},0a{rx:.1f},{ry:.1f} 0 1 0 {-2 * rx:.1f},0z" '
                        f'{_paint(fill, alpha, stroke, sw, dash)}/>')
        self.marks.append({"t": "ell", "box": [round(cx - rx, 1), round(cy - ry, 1), round(2 * rx, 1), round(2 * ry, 1)],
                           "fill": fill, "alpha": alpha, "stroke": stroke, "sw": sw, "dash": dash})

    def poly(self, pts, fill=None, alpha=1.0, stroke=None, sw=0.0, dash=False):
        self.svg.append(f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" {_paint(fill, alpha, stroke, sw, dash)}/>')
        self.marks.append({"t": "poly", "pts": [[round(x, 1), round(y, 1)] for x, y in pts], "fill": fill, "alpha": alpha,
                           "stroke": stroke, "sw": sw, "dash": dash})

    def cells(self, rects, fill):
        """Many equal squares of one colour: one native freeform."""
        for x, y, w, h in rects:
            self.svg.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{fill}"/>')
        if rects:
            self.marks.append({"t": "cells", "rects": [[round(v, 1) for v in r] for r in rects], "fill": fill})

    def text(self, x, y, w, lines, px, color, align="left", bold=False, mono=False):
        """Lines of text whose first line box starts at y; x, w is the box they are aligned in."""
        px = max(14, px)
        lh = px * 1.28
        ax, anchor = {"left": (x, "start"), "right": (x + w, "end")}.get(align, (x + w / 2, "middle"))
        for k, ln in enumerate(lines):
            self.svg.append(_text(ax, y + k * lh + lh * 0.5 + px * 0.35, ln, px, color, anchor, 700 if bold else 400, NUM if mono else BODY))
        self.marks.append({"t": "text", "box": [round(x, 1), round(y, 1), round(w, 1), round(lh * len(lines), 1)], "lines": [str(v) for v in lines],
                           "px": px, "color": color, "align": align, "bold": bold, "mono": mono, "lh": round(lh, 2)})


def _paint(fill, alpha, stroke, sw, dash) -> str:
    return (f'fill="{fill or "none"}"' + (f' fill-opacity="{alpha:.2f}"' if fill and alpha < 1 else "")
            + (f' stroke="{stroke}" stroke-width="{sw}"' if stroke and sw else "") + (' stroke-dasharray="6 5"' if dash else ""))


def _annotated(core, spec, w, h, st):
    """Run a chart core; with annotations, re-run it with more room until the marks fit. A core can
    hand back marks it drew itself (geo["marks"]: a legacy target line, axis-break ticks) or ask for
    its frame to be pinned (geo["pin"]: an axis that does not start where PowerPoint would)."""
    ann = _ann(spec)
    if not ann:
        svg, native, geo = core(spec, w, h, st, None)
        if geo.get("marks") or geo.get("pin"):
            native.update({"marks": list(geo.get("marks") or []), "frame": geo["frame"],
                           "size": [round(w, 1), round(h, 1)]})
        return svg, native
    extra = {"top": 0.0, "right": 0.0, "bottom": 0.0}
    cap = {"top": h * 0.32, "right": w * 0.32, "bottom": h * 0.3}
    for _ in range(4):
        svg, native, geo = core(spec, w, h, st, extra)
        ink = _Ink()
        need = _annotate(ink, spec, ann, geo, st)
        grow = {k: v for k, v in need.items() if v > 0.5 and extra[k] < cap[k]}
        if not grow:
            break
        for k, v in grow.items():
            extra[k] = min(cap[k], extra[k] + v + 4)
    native.update({"marks": list(geo.get("marks") or []) + ink.marks, "frame": geo["frame"],
                   "size": [round(w, 1), round(h, 1)]})
    return svg + "".join(ink.svg), native


def _annotate(ink, spec, ann, geo, st) -> dict:
    need = {"top": 0.0, "right": 0.0, "bottom": 0.0}
    ob = list(geo["ob"])
    if geo["orient"] == "h":
        if "target" in ann:
            _target_h(ink, ann["target"], geo, st, ob)
        for nt in ann.get("notes", []):
            _note_h(ink, nt, spec, geo, st, ob, need)
        return need
    if "target" in ann:
        _target_v(ink, ann["target"], geo, st, ob)
    for nt in ann.get("notes", []):
        _note_v(ink, nt, spec, geo, st, ob, need)
    if "delta" in ann:
        _delta_v(ink, ann["delta"], spec, geo, st, ob, need)
    if "cagr" in ann:
        _cagr_v(ink, ann["cagr"], spec, geo, st, ob, need)
    return need


def _anchor(spec, geo, ref):
    """Where a note points: the named or numbered series, else the chart's main series."""
    a = geo["anchors"]
    if ref is not None and not isinstance(ref, bool):
        names = [s.get("name") for s in spec["series"]]
        k = ref if isinstance(ref, int) else (names.index(ref) if ref in names else None)
        if k in a:
            return a[k]
    return a[geo["main"]]


def _note_v(ink, nt, spec, geo, st, ob, need):
    a = _anchor(spec, geo, nt.get("series"))
    j = _at(nt.get("at"), spec.get("categories", []), geo["n"])
    if j is None or a["val"][j] is None:
        return
    px, w = _ann_px(st), geo["w"]
    lines = _wrap(str(nt["text"]), max(130.0, min(w * 0.42, 300.0)) - 20, px, 2)
    bw, bh = _pill_wh(lines, px, False, bold=False)
    cx, ceil = a["cx"][j], a["ceil"][j]
    lead = 14
    x0 = min(max(cx - bw / 2, 2.0), w - 2 - bw)
    above = (x0, ceil - lead - bh, x0 + bw, ceil - lead)
    box, up = above, True
    if a.get("pt") and (above[1] < geo["floor"] or _hits(above, ob)):
        y = a["top"][j] + 10 + lead
        below = (x0, y, x0 + bw, y + bh)
        if below[3] <= geo["plot"][3] - 4 and not _hits(below, ob):
            box, up = below, False
    if up:
        box = _lift(above, ob)
    lx = min(max(cx, box[0] + 10), box[2] - 10)
    tip = (cx, ceil - 3) if up else (cx, a["top"][j] + 9)
    ink.line([(lx, box[3] if up else box[1]), tip], st.c["muted"], 1.0)
    ink.dot(tip[0], tip[1], 2.5, st.c["muted"])
    ink.pill(box, lines, fill=st.c["paper"], stroke=st.c.get("card_line") or st.c["line"], color=st.c["ink"],
             px=px, mono=False, bold=False, r=6)
    ob += [box, (min(lx, tip[0]) - 1, min(box[3], tip[1]), max(lx, tip[0]) + 1, max(box[3], tip[1]))]
    if up:
        a["ceil"][j] = min(a["ceil"][j], box[1])
        geo["ceil"][j] = min(geo["ceil"][j], box[1])
        need["top"] = max(need["top"], geo["floor"] - box[1])


def _delta_label(vi, vj, dec, unit) -> str:
    diff = vj - vi
    sign = "+" if diff > 0 else ""
    if unit == "%":
        return f"{sign}{fmt_num(diff, dec)}pt"
    s = f"{sign}{fmt_num(diff, dec)}"
    if vi:
        pct = diff / abs(vi) * 100
        s += f" ({'+' if pct > 0 else ''}{pct:.0f}%)"
    return s


def _delta_v(ink, d, spec, geo, st, ob, need):
    a = geo["anchors"][geo["main"]]
    cats, n = spec.get("categories", []), geo["n"]
    i, j = _at(d.get("from", 0), cats, n), _at(d.get("to", -1), cats, n)
    if i is None or j is None or i == j or a["val"][i] is None or a["val"][j] is None:
        return
    text = str(d.get("label") or _delta_label(a["val"][i], a["val"][j], geo["dec"], geo["unit"]))
    side = 1 if j > i else -1
    hb = a["bw"] / 2
    yi, yj = a["top"][i], a["top"][j]
    xr = a["cx"][j] + side * (hb + 12)
    acc = st.c["accent"]
    ink.line([(a["cx"][i] + side * (hb + 3), yi), (xr + side * 5, yi)], st.c["muted"], 1.0, dash=True)
    if abs(yj - yi) > 14:
        ink.line([(xr, yi), (xr, yj)], acc, 1.6, arrow=True)
    px = max(14, st.t["small"] - 1)
    pw, ph = _pill_wh([text], px, True)
    ym = (yi + yj) / 2
    bx = xr + 7 if side > 0 else xr - 7 - pw
    beside = (bx, ym - ph / 2, bx + pw, ym + ph / 2)
    if not _hits(beside, ob) and (side > 0 or beside[0] >= 2):
        box = beside
        if box[2] > geo["w"] - 2:
            need["right"] = max(need["right"], box[2] - (geo["w"] - 2))
    else:             # above the rise, kept inside the chart box
        top = min(yi, yj, geo["ceil"][j])
        x0 = min(max(xr - pw / 2, 2.0), geo["w"] - 2 - pw)
        box = _lift((x0, top - 8 - ph, x0 + pw, top - 8), ob)
        need["top"] = max(need["top"], geo["floor"] - box[1])
    ink.pill(box, [text], fill=acc, stroke=None, color=st.c.get("accent_ink") or on_color(acc), px=px)
    ob += [box, (xr - 4, min(yi, yj), xr + 4, max(yi, yj))]


def _cagr_label(a, b, periods):
    if not (_isnum(a) and _isnum(b)) or a <= 0 or b <= 0 or periods <= 0:
        return None
    pct = ((b / a) ** (1 / periods) - 1) * 100
    return f"CAGR {pct:.0f}%" if abs(pct) >= 10 else f"CAGR {pct:.1f}%"


def _cagr_v(ink, c, spec, geo, st, ob, need):
    a = geo["anchors"][geo["main"]]
    cats, n = spec.get("categories", []), geo["n"]
    i, j = _at(c.get("from", 0), cats, n), _at(c.get("to", -1), cats, n)
    if i is None or j is None or i == j:
        return
    i, j = min(i, j), max(i, j)
    text = c.get("label") or _cagr_label(a["val"][i], a["val"][j], j - i)
    if not text or a["cx"][i] is None or a["cx"][j] is None:
        return
    px = max(14, st.t["small"] - 1)
    pw, ph = _pill_wh([str(text)], px, True)
    xa, xb = a["cx"][i], a["cx"][j]
    mid = (xa + xb) / 2
    x0s, x1s = min(xa, mid - pw / 2) - 2, max(xb, mid + pw / 2) + 2
    ca, cb = geo["ceil"][i], geo["ceil"][j]
    clear = min([o[1] for o in ob if o[0] < x1s and o[2] > x0s and o[1] < geo["plot"][3] - 1] + [ca, cb])
    acc = st.c["accent"]
    if c.get("style") == "arc":
        ya, yb = ca - 6, cb - 6
        apex = clear - 12 - ph / 2
        yc = 2 * apex - (ya + yb) / 2
        for k in range(i + 1, j):
            t = (a["cx"][k] - xa) / ((xb - xa) or 1)
            if 0 < t < 1 and geo["ceil"][k] is not None:
                yc = min(yc, (geo["ceil"][k] - 10 - (1 - t) ** 2 * ya - t * t * yb) / (2 * t * (1 - t)))
        pts = [(xa + (xb - xa) * t, (1 - t) ** 2 * ya + 2 * t * (1 - t) * yc + t * t * yb)
               for t in (q / 24 for q in range(25))]
        ink.line(pts, acc, 1.6, dash=True, arrow=True)
        ym = 0.25 * ya + 0.5 * yc + 0.25 * yb
    else:
        ym = clear - 12 - ph / 2
        ink.line([(xa, ca - 5), (xa, ym), (xb, ym), (xb, cb - 5)], acc, 1.6, arrow=True)
    box = (mid - pw / 2, ym - ph / 2, mid + pw / 2, ym + ph / 2)
    ink.pill(box, [str(text)], fill=st.c["paper"], stroke=acc, color=acc, px=px)
    ob.append(box)
    need["top"] = max(need["top"], geo["floor"] - box[1])


def _cut(a, b, spans, pad=5.0, keep=6.0):
    """What is left of the stretch a..b once the spans (s0, s1), each widened by pad, are taken out."""
    segs, cur = [], a
    for s0, s1 in sorted((s0 - pad, s1 + pad) for s0, s1 in spans):
        if s1 <= cur or s0 >= b:
            continue
        if s0 > cur:
            segs.append((cur, s0))
        cur = max(cur, s1)
    if cur < b:
        segs.append((cur, b))
    return [(s0, s1) for s0, s1 in segs if s1 - s0 >= keep]


def _least(cands, ob):
    """The first candidate box that is clear of the obstacles, else the one that overlaps them least."""
    def area(b):
        return sum(max(0.0, min(b[2], o[2]) - max(b[0], o[0])) * max(0.0, min(b[3], o[3]) - max(b[1], o[1])) for o in ob)
    return next((b for b in cands if not _hits(b, ob)), None) or min(cands, key=area)


def _target_v(ink, t, geo, st, ob):
    y = geo["Y"](t["value"])
    left, _, pr, base = geo["plot"]
    text = _target_text(t, geo["dec"], geo["unit"])
    px = _ann_px(st)
    pw, ph = _pill_wh([text], px, False)
    # the dashed line stops short of any value label it would strike through
    spans = [(o[0], o[2]) for o in geo.get("texts", ()) if o[1] - 2 <= y <= o[3] + 2]
    for x0, x1 in _cut(left, pr, spans):
        ink.line([(x0, y), (x1, y)], st.c["muted"], 1.4, dash=True, target=t["value"])
    if geo.get("line"):   # inside the plot: left end above the line, then below, then the right end, then the middle
        mid = (left + pr - pw) / 2
        cands = [(left + 6, y - 5 - ph, left + 6 + pw, y - 5), (left + 6, y + 5, left + 6 + pw, y + 5 + ph),
                 (pr - 6 - pw, y - 5 - ph, pr - 6, y - 5), (pr - 6 - pw, y + 5, pr - 6, y + 5 + ph),
                 (mid, y - 5 - ph, mid + pw, y - 5), (mid, y + 5, mid + pw, y + 5 + ph)]
        inside = [b for b in cands if b[1] >= geo["floor"] and b[3] <= base]
        box = _least(inside or cands[:1], ob)
    else:                 # bars: the right gutter the core keeps for it, on the line or just off it
        g, d = pr + 6, ph / 2 + 3
        cands = [(g, y - ph / 2 + dy, g + pw, y + ph / 2 + dy) for dy in (0, -d, d, -2 * d, 2 * d, -3 * d, 3 * d)]
        box = _least([b for b in cands if b[1] >= 2 and b[3] <= geo["h"] - 2] or cands[:1], ob)
    ink.pill(box, [text], fill=st.c["paper"], stroke=None, color=st.c["ink"], px=px, mono=False, r=4)
    ob.append(box)


def _note_h(ink, nt, spec, geo, st, ob, need):
    j = _at(nt.get("at"), spec.get("categories", []), geo["n"])
    if j is None:
        return
    px = _ann_px(st)
    two = geo["rowh"] > 2 * (px + 5) + 12
    lines = _wrap(str(nt["text"]), max(140.0, geo["w"] * 0.28), px, 2 if two else 1)
    bw, bh = _pill_wh(lines, px, False, bold=False)
    cy, lab = geo["cy"][j], geo["lab"][j]
    x0 = lab + 22
    box = (x0, cy - bh / 2, x0 + bw, cy + bh / 2)
    ink.line([(lab + 6, cy), (x0, cy)], st.c["muted"], 1.0)
    ink.dot(lab + 6, cy, 2.5, st.c["muted"])
    ink.pill(box, lines, fill=st.c["paper"], stroke=st.c.get("card_line") or st.c["line"], color=st.c["ink"],
             px=px, mono=False, bold=False, r=6)
    ob.append(box)
    need["right"] = max(need["right"], box[2] - (geo["w"] - 2))


def _target_h(ink, t, geo, st, ob):
    x = geo["X"](t["value"])
    rows = geo["plot"][3]
    text = _target_text(t, geo["dec"], geo["unit"])
    px = _ann_px(st)
    pw, ph = _pill_wh([text], px, False)
    spans = [(o[1], o[3]) for o in geo.get("texts", ()) if o[0] - 2 <= x <= o[2] + 2]
    for y0, y1 in _cut(0, rows, spans):
        ink.line([(x, y0), (x, y1)], st.c["muted"], 1.4, dash=True)
    w = geo["w"]
    cands = [(x0, rows + 4, x0 + pw, rows + 4 + ph) for x0 in
             (min(max(x - pw / 2, 2.0), w - 2 - pw), min(max(x + 4, 2.0), w - 2 - pw), min(max(x - 4 - pw, 2.0), w - 2 - pw))]
    box = _least(cands, ob)
    ink.pill(box, [text], fill=st.c["paper"], stroke=None, color=st.c["ink"], px=px, mono=False, r=4)
    ob.append(box)


# ---------------------------------------------------------------- column / stacked / combo

def seg_ink(k, fill, st, pol) -> str:
    """The colour of a stacked segment's own label (k: 0 is the bottom series), the same in the browser and in PowerPoint."""
    ink = "#FFFFFF" if k == 0 else st.c["ink"]
    if pol or st.dark or contrast(ink, fill) < 4:      # white on a pale tint, or ink on a slate one, does not read
        return on_color(fill)
    return ink


def _bars(spec, w, h, st):
    return _annotated(_bars_core, spec, w, h, st)


def _bars_core(spec, w, h, st, extra):
    cats = _labels(spec)
    series = spec["series"]
    kind = spec["chart"]
    colors = _series_colors(spec, st)
    pol = _polish(st)
    fam = NUM if pol else BODY
    px = st.t["small"] - 1
    vpx = st.t["small"]
    unit = spec.get("unit", "")
    dec = spec.get("decimals")
    bar_series = [i for i, s in enumerate(series) if s.get("type", "column") != "line"]
    line_series = [i for i, s in enumerate(series) if s.get("type") == "line"]
    if kind != "combo":
        bar_series, line_series = list(range(len(series))), []
    show_legend = spec.get("legend", len(series) > 1 or kind == "combo")
    n = max(len(cats), 1)
    hl = _hl_set(spec, n)
    vl = _vl(spec)
    labels_on = spec.get("labels", True) if vl is None else bool(vl)
    tgt = _target_of(spec)
    top = 10 + (px + 16 if show_legend else 0) + (vpx + 8 if labels_on else 4)
    if extra:
        top += extra["top"]
    left = 8
    right = 8
    axis = spec.get("axis", False)
    stacked = kind == "stacked" or (kind == "combo" and spec.get("stacked") is True)   # combo: stacked bars + a line
    if stacked:
        tot = [sum((series[i]["values"][j] or 0) for i in bar_series) for j in range(n)]
        vmax = max(tot + [0])
        vmin = min(0, min((series[i]["values"][j] or 0) for i in bar_series for j in range(n)))
    else:
        vals = [v for i in bar_series for v in series[i]["values"] if v is not None]
        vmax, vmin = max(vals + [0]), min(vals + [0])
    if tgt:
        vmax, vmin = max(vmax, tgt["value"]), min(vmin, tgt["value"])
    if spec.get("y_max") is not None:
        vmax = spec["y_max"]
    # report look, and stacked bars in every look: bars below, the line in its own band above (over the bars it would
    # strike through the totals and the segment labels)
    split = (pol or (stacked and kind == "combo")) and bool(line_series) and bool(bar_series)
    top_v = vmax / 0.62 if split and vmax > 0 else vmax
    ticks, _ = nice_ticks(vmin, top_v * 1.0 if top_v else 1, 4)
    if axis:
        left = max(text_width(fmt_num(ticks[-1], dec), px) + 14, 36)
    if line_series:
        right = max(text_width(fmt_num(max(v for i in line_series for v in series[i]["values"]), 1) + (series[line_series[0]].get("unit", "")), px) + 16, 40)
    if tgt:
        right += _pill_wh([_target_text(tgt, dec, unit)], _ann_px(st), False)[0] + 14
    if extra:
        right += extra["right"]
    band = (w - left - right) / n
    label_lines = max(len(_wrap(c, band - 6, px)) for c in cats) if cats else 1
    bottom = 12 + label_lines * (px + 4)
    ph = h - top - bottom
    lo, hi = ticks[0], ticks[-1]
    if hi == lo:
        hi = lo + 1

    def y(v):
        return top + ph * (1 - (v - lo) / (hi - lo))

    out = []
    ob, txt = [], []      # txt: label boxes, a subset of ob
    anchors = {}
    # gridlines
    if axis:
        for tv in ticks:
            yy = y(tv)
            out.append(f'<line x1="{left}" x2="{w - right}" y1="{yy:.1f}" y2="{yy:.1f}" stroke="{st.c["line"]}" stroke-width="1"/>')
            out.append(_text(left - 8, yy + px * 0.35, fmt_num(tv, dec), px, st.c["muted"], "end", family=fam, extra=TICK))
    # bars
    nb = 1 if stacked else max(len(bar_series), 1)
    gw = _group(spec, band, nb, n, 0.62 if nb == 1 else 0.78)
    bw = gw / nb
    native_series = []
    for k, i in enumerate(bar_series):
        s = series[i]
        col = colors[i]
        pcols = []
        an = {"cx": [None] * n, "top": [None] * n, "ceil": [None] * n, "val": [None] * n, "bw": bw, "pt": False}
        for j, v in enumerate(s["values"]):
            if v is None:
                pcols.append(None)
                continue
            if stacked:
                base = sum((series[q]["values"][j] or 0) for q in bar_series[:k])
                y0, y1 = y(base), y(base + v)
                x0 = left + band * j + (band - gw) / 2
                bwid = gw
            else:
                y0, y1 = y(0), y(v)
                x0 = left + band * j + (band - gw) / 2 + bw * k
                bwid = bw - (3 if nb > 1 else 0)
            c = col
            if hl and len(bar_series) == 1:
                c = st.c["accent"] if j in hl else _grey(st)
            pcols.append(c)
            yt, hh = min(y0, y1), abs(y1 - y0)
            if pol:
                end = ("top" if v >= 0 else "bottom") if (not stacked or k == len(bar_series) - 1) else None
                out.append(_bar_path(x0, yt, bwid, max(hh, 1), c, end))
            else:
                out.append(f'<rect x="{x0:.1f}" y="{yt:.1f}" width="{bwid:.1f}" height="{max(hh, 1):.1f}" fill="{c}" rx="1.5"/>')
            ob.append((x0, yt, x0 + bwid, yt + max(hh, 1)))
            if j < n:
                an["cx"][j], an["top"][j], an["ceil"][j], an["val"][j] = x0 + bwid / 2, (yt if v >= 0 else yt + hh), yt, v
                an["bw"] = bwid
            if _shows(vl, j, n, hl, spec.get("labels", True)):
                lab = fmt_num(v, dec)
                if stacked:
                    if hh > vpx + 6:
                        out.append(_text(x0 + bwid / 2, yt + hh / 2 + vpx * 0.35, lab, vpx - 2,
                                         seg_ink(k, c, st, pol), weight=600, family=fam))
                else:
                    ly = (yt - 7) if v >= 0 else (yt + hh + vpx + 2)
                    lpx = vpx if nb == 1 else vpx - 2
                    out.append(_text(x0 + bwid / 2, ly, lab, lpx,
                                     st.c["accent"] if (hl and j in hl) else st.c["ink"], weight=600, family=fam))
                    lr = _lab_rect(x0 + bwid / 2, ly, lab, lpx, pol)
                    ob.append(lr)
                    txt.append(lr)
                    if v >= 0 and j < n:
                        an["ceil"][j] = lr[1]
        native_series.append({"name": s.get("name", ""), "values": s["values"], "color": col,
                              "point_colors": pcols if hl else None, "type": "column"})
        anchors[i] = an
    main = bar_series[0] if bar_series else None
    whole = [j for j in range(n) if all(series[i]["values"][j] is not None for i in bar_series)]     # a stack with a missing part has no total
    if stacked:
        tan = {"cx": [None] * n, "top": [None] * n, "ceil": [None] * n, "val": [None] * n, "bw": gw, "pt": False}
        for j in whole:
            t = sum(series[i]["values"][j] for i in bar_series)
            tan["cx"][j], tan["top"][j], tan["ceil"][j], tan["val"][j] = left + band * j + band / 2, y(t), y(t), t
        anchors["total"] = tan
        main = "total"
    pre = []          # marks this core draws itself, for the native rebuild (stacked combo totals)
    if stacked and labels_on and spec.get("totals", True) and len(bar_series) > 1:      # one series is its own total: no figure twice
        for j in whole:
            t = sum(series[i]["values"][j] for i in bar_series)
            if spec.get("unit") == "%" and abs(t - 100) <= 0.5:
                t = 100     # shares rounded one by one add up to 99.9 or 100.1; the whole is 100
            if _shows(vl, j, n, hl):
                out.append(_text(left + band * j + band / 2, y(t) - 8, fmt_num(t, dec), vpx, st.c["ink"], weight=700, family=fam))
                lr = _lab_rect(left + band * j + band / 2, y(t) - 8, fmt_num(t, dec), vpx, pol)
                ob.append(lr)
                txt.append(lr)
                anchors["total"]["ceil"][j] = min(anchors["total"]["ceil"][j], lr[1])
                if kind == "combo":   # PowerPoint has no stack total label: a frameless text box on the same baseline
                    tpx = max(14, vpx)
                    pre.append({"t": "pill", "box": [round(lr[0] - 4, 1), round(y(t) - 8 - tpx * 1.02, 1), round(lr[2] - lr[0] + 8, 1),
                                                     round(tpx * 1.4, 1)], "r": 0, "fill": None, "stroke": None, "sw": 0,
                                "lines": [fmt_num(t, dec)], "color": st.c["ink"], "px": tpx, "mono": pol, "bold": True})
    # line overlay on secondary axis
    y2 = None
    for i in line_series:
        s = series[i]
        vals = [v for v in s["values"] if v is not None]
        l_lo, l_hi = min(vals + [0]), max(vals)
        l_ticks, _ = nice_ticks(l_lo, l_hi * 1.15, 4)
        a, b = l_ticks[0], l_ticks[-1]
        if split:
            # the lowest point sits clear above the tallest bar label, the highest leaves room for its label
            tallest = min(ob[q][1] for q in range(len(ob))) if ob else y(0)
            f1 = 1 - (tallest - (16 + (px + 8 if stacked else 0)) - top) / ph      # stacked: room for a label under a low point
            f2 = 1 - (11 + px) / ph
            f1 = min(f1, f2 - 0.08)
            mn, mx = min(vals), max(vals)
            rng = (mx - mn) or (abs(mx) * 0.2 or 1)
            if mx == mn:
                mn, mx = mn - rng / 2, mx + rng / 2
            a = mn - f1 * (mx - mn) / (f2 - f1)
            b = a + (mx - mn) / (f2 - f1)
        y2 = y2 or [a, b]

        def y2f(v):
            return top + ph * (1 - (v - a) / ((b - a) or 1))
        idx = [j for j, v in enumerate(s["values"]) if v is not None]
        pts = [(left + band * j + band / 2, y2f(v)) for j, v in enumerate(s["values"]) if v is not None]
        out.append(f'<polyline points="{" ".join(f"{x:.1f},{yy:.1f}" for x, yy in pts)}" fill="none" stroke="{colors[i]}" stroke-width="3" stroke-linejoin="round"/>')
        an = {"cx": [None] * n, "top": [None] * n, "ceil": [None] * n, "val": [None] * n, "bw": 0.0, "pt": True}
        ob += _samples(pts)
        lpos = []
        for (x, yy), v, j in zip(pts, vals, idx):
            out.append(f'<circle cx="{x:.1f}" cy="{yy:.1f}" r="4.5" fill="{st.c["paper"] if not st.dark else st.c["card"]}" stroke="{colors[i]}" stroke-width="2.5"/>')
            if j < n:
                an["cx"][j], an["top"][j], an["ceil"][j], an["val"][j] = x, yy - 5, yy - 7, v
            if spec.get("line_labels", True):
                lab, lx, ly, anc = fmt_num(v, 1) + s.get("unit", ""), x, yy - 11, "middle"
                if stacked:       # above the point, unless the line runs through that spot: then under a low point, or beside it
                    lp_ = max(14, px - 1)
                    k = idx.index(j)
                    low = all(vals[q] > v for q in (k - 1, k + 1) if 0 <= q < len(vals))
                    spots = {"t": (x, yy - 11, "middle"), "b": (x, yy + 9 + lp_ * 0.9, "middle"),
                             "l": (x - 10, yy + lp_ * 0.35, "end"), "r": (x + 10, yy + lp_ * 0.35, "start")}
                    near = [o for o in _samples(pts) if abs((o[0] + o[2]) / 2 - x) > 8]
                    hit = {q: sum(_overlaps(_lab_rect(a_, b_, lab, px - 1, pol, c_), o, 0) for o in near) for q, (a_, b_, c_) in spots.items()}
                    q = "t" if not hit["t"] else min(["t"] + (["b"] if low else []) + ["l", "r"], key=hit.get)
                    lpos.append(q)
                    lx, ly, anc = spots[q]
                out.append(_text(lx, ly, lab, px - 1, colors[i], anc, 600, fam))
                lr = _lab_rect(lx, ly, lab, px - 1, pol, anc)
                ob.append(lr)
                txt.append(lr)
                if j < n:
                    an["ceil"][j] = min(lr[1], yy - 7)
        anchors[i] = an
        native_series.append({"name": s.get("name", ""), "values": s["values"], "color": colors[i], "type": "line", "axis": "y2"})
        if any(q != "t" for q in lpos):
            native_series[-1]["label_pos"] = {str(j): q for j, q in zip(idx, lpos) if q != "t"}
    # baseline + categories
    if pol:
        out.append(f'<line x1="{left}" x2="{w - right}" y1="{y(0):.1f}" y2="{y(0):.1f}" stroke="{mix(st.c["muted"], st.c["paper"], 0.45)}" stroke-width="1"/>')
    else:
        out.append(f'<line x1="{left}" x2="{w - right}" y1="{y(0):.1f}" y2="{y(0):.1f}" stroke="{st.c["muted"] if not st.dark else st.c["line"]}" stroke-width="1.2"/>')
    for j, cat in enumerate(cats):
        for li, ln in enumerate(_wrap(cat, band - 6, px)):
            out.append(_text(left + band * j + band / 2, h - bottom + 8 + px + li * (px + 4), ln, px,
                             st.c["accent"] if (hl and j in hl and spec.get("label_highlight", True)) else st.c["muted"]))
    ob.append((left, h - bottom + 4, w - right, h))
    if show_legend:
        out.append(_legend(spec, colors, st, left, 10 + px, w - left, pol))
    native = {"series": native_series, "stacked": stacked, "highlight": sorted(hl)}
    if vl is not None:
        native["label_points"] = [_shows(vl, j, n, hl) for j in range(n)]
    if pol:
        native["polish"] = True
    ceil = [min([an["ceil"][j] for an in anchors.values() if an["ceil"][j] is not None] or [y(0)]) for j in range(n)]
    frame = {"plot": [round(left / w, 4), round(top / h, 4), round((w - left - right) / w, 4), round(ph / h, 4)],
             "y": [lo, hi], "gap": round((band - gw) / (gw / nb) * 100), "step": ticks[1] - ticks[0] if len(ticks) > 1 else None}
    if y2:
        frame["y2"] = y2
        if split:   # the native chart needs the same two bands, annotated or not
            native["line_band"] = True
            native["frame"] = frame
            native["line_units"] = [series[i].get("unit", "") for i in line_series]
    geo = {"orient": "v", "n": n, "w": w, "h": h, "anchors": anchors, "main": main, "ceil": ceil, "ob": ob,
           "floor": (10 + px + 10) if show_legend else 4, "plot": (left, top, w - right, y(0)), "Y": y,
           "dec": dec, "unit": unit, "line": False, "frame": frame, "texts": txt}
    if pre:
        geo["marks"] = pre
    if not line_series and (spec.get("gap") is not None or spec.get("y_max") is not None):      # spacing and range as drawn here, in PowerPoint too
        geo["pin"] = True
    return "".join(out), native, geo


# ---------------------------------------------------------------- horizontal bars

def _hbar(spec, w, h, st):
    return _annotated(_hbar_core, spec, w, h, st)


def _hbar_core(spec, w, h, st, extra):
    cats = _labels(spec)
    s = spec["series"][0]
    vals = s["values"]
    px = st.t["small"]
    dec = spec.get("decimals")
    unit = spec.get("unit", "")
    pol = _polish(st)
    fam = NUM if pol else BODY
    n = max(len(cats), 1)
    hl = _hl_set(spec, n)
    vl = _vl(spec)
    tgt = _target_of(spec)
    lab_w = min(max(text_width(c, px) for c in cats) + 18, w * 0.34) if cats else 0
    val_w = max(text_width(fmt_num(v, dec, unit, sign=spec.get("sign", False)), px) for v in vals) + 14
    known = [v for v in vals if v is not None]
    vmin, vmax = min(known + [0]), max(known + [0])
    if tgt:
        vmin, vmax = min(vmin, tgt["value"]), max(vmax, tgt["value"])
    span = (vmax - vmin) or 1
    x0 = lab_w
    plot_w = w - lab_w - val_w - (val_w if vmin < 0 else 0)
    if extra:
        plot_w -= extra["right"]
    if vmin < 0:
        x0 = lab_w + val_w
    zx = x0 + plot_w * (-vmin / span)
    hh = h
    if tgt:
        hh = h - _pill_wh([_target_text(tgt, dec, unit)], _ann_px(st), False)[1] - 8
    rowh = hh / n
    bh = _group(spec, rowh, 1, n, 0.58) if spec.get("gap") not in (None, "auto") else min(rowh * 0.58, 44 if n <= 2 else 64)   # bars thicken with the plot height; two bars stay bars, not slabs
    out = []
    ob, txt = [], []      # txt: label boxes, a subset of ob
    pcols = []
    cys, ends, labs = [None] * n, [None] * n, [None] * n
    for j, (cat, v) in enumerate(zip(cats, vals)):
        cy = rowh * j + rowh / 2
        cys[j] = cy
        if v is None:         # the category keeps its row, with no bar and no figure
            pcols.append(None)
            out.append(_text(lab_w - 14, cy + px * 0.35, cat, px, st.c["muted"], "end", 400))
            continue
        col = s.get("color") or st.series(0)
        if hl:            # highlight wins over the sign: negatives read from their direction and label
            col = st.c["accent"] if j in hl else _grey(st)
        elif v < 0:
            col = st.c["bad"]
        pcols.append(col)
        bwid = plot_w * abs(v) / span
        bx = zx if v >= 0 else zx - bwid
        cat_col, cat_wt = st.c["ink"], 400
        if pol:
            cat_col, cat_wt = (st.c["ink"], 600) if j in hl else (st.c["muted"], 400)
        out.append(_text(lab_w - 14, cy + px * 0.35, cat, px, cat_col, "end", cat_wt))
        if pol:
            out.append(_bar_path(bx, cy - bh / 2, max(bwid, 1), bh, col, "right" if v >= 0 else "left"))
        else:
            out.append(f'<rect x="{bx:.1f}" y="{cy - bh / 2:.1f}" width="{max(bwid, 1):.1f}" height="{bh:.1f}" fill="{col}" rx="1.5"/>')
        ob.append((bx, cy - bh / 2, bx + max(bwid, 1), cy + bh / 2))
        lab = fmt_num(v, dec, unit, sign=spec.get("sign", False))
        end = bx + bwid if v >= 0 else bx
        ends[j], labs[j] = end, end
        if _shows(vl, j, n, hl):
            if v >= 0:
                out.append(_text(bx + bwid + 8, cy + px * 0.35, lab, px, st.c["ink"], "start", 600, family=fam))
                lr = _lab_rect(bx + bwid + 8, cy + px * 0.35, lab, px, pol, "start")
                labs[j] = lr[2]
            else:
                out.append(_text(bx - 8, cy + px * 0.35, lab, px, st.c["ink"] if hl else st.c["bad"], "end", 600, family=fam))
                lr = _lab_rect(bx - 8, cy + px * 0.35, lab, px, pol, "end")
            ob.append(lr)
            txt.append(lr)
    zstroke = mix(st.c["muted"], st.c["paper"], 0.45) if pol else st.c["line"]
    out.append(f'<line x1="{zx:.1f}" x2="{zx:.1f}" y1="0" y2="{hh}" stroke="{zstroke}" stroke-width="1"/>')
    native = {"series": [{"name": s.get("name", ""), "values": vals, "color": s.get("color") or st.series(0), "point_colors": pcols}]}
    if hl:
        native["highlight"] = sorted(hl)
    if vl is not None:
        native["label_points"] = [_shows(vl, j, n, hl) for j in range(n)]
    if pol:
        native["polish"] = True
    # PowerPoint puts the category labels flush against the plot's left edge. With negatives that edge
    # would be the room kept for their value labels, so the native plot starts at lab_w and the axis
    # minimum moves by the same pixels: the bars stay where Chrome drew them.
    fx, fmin = x0, vmin
    if vmin < 0:
        fx, fmin = lab_w, vmin - (x0 - lab_w) * span / plot_w
    frame = {"plot": [round(fx / w, 4), 0, round((x0 + plot_w - fx) / w, 4), round(hh / h, 4)], "y": [round(fmin, 6), vmax],
             "gap": round((rowh - bh) / bh * 100)}
    geo = {"orient": "h", "n": n, "w": w, "h": h, "cy": cys, "end": ends, "lab": [v if v is not None else lab_w for v in labs],
           "rowh": rowh, "X": lambda v: zx + plot_w * v / span, "plot": (x0, 0, x0 + plot_w, hh), "ob": ob,
           "dec": dec, "unit": unit, "frame": frame, "texts": txt, "pin": vmin < 0 or spec.get("gap") is not None or spec.get("y_max") is not None}
    return "".join(out), native, geo


# ---------------------------------------------------------------- line / area

def narrow_band(lo: float, hi: float) -> bool:
    """Values in a band far above zero: the band is under 30% of the top value (93 to 96, 812 to 958).
    On a zero axis such a band fills a sliver of the plot and a real change reads as flat."""
    return lo > 0 and hi > 0 and (hi - lo) < 0.3 * hi


def plot_overhead(spec: dict, w: float, st, h: float = 600.0) -> float:
    """The height a chart spends outside its plot at width w: legend, value-label headroom, category
    labels, axis titles. Layouts add it to the plot a chart needs, so a scatter with axis titles or a
    column chart with a legend is not drawn as a strip. 0 for kinds whose plot does not run up the page."""
    kind = spec.get("chart", "column")
    s = dict(spec)
    s.setdefault("series", [])
    if "values" in s and not s["series"]:
        s["series"] = [{"name": s.get("name", ""), "values": s["values"]}]
    try:
        if kind in ("scatter", "bubble"):
            return h - point_frame(s, w, h, st)["box"][3]
        core = {"column": _bars_core, "stacked": _bars_core, "combo": _bars_core, "line": _line_core,
                "area": _line_core, "waterfall": _waterfall_core, "dumbbell": _dumbbell_core,
                "payback": _payback_core}.get(kind)
        if core is None or not s["series"]:
            return 0.0
        return h - core(s, w, h, st, None)[2]["frame"]["plot"][3] * h
    except (KeyError, ValueError, TypeError, IndexError, ZeroDivisionError):
        return 0.0


def _line_floor(spec, vals) -> float:
    """Where a line chart's value axis starts (y_min, when given, wins before this). zero: true keeps
    zero; zero: false starts at the lowest value. Unset, a line whose values sit in a narrow band
    starts just under the band, so the rise the title states shows; other lines, and every area chart
    (its fill stands on the axis), start at zero."""
    base = min(vals + [0]) if vals else 0
    if spec.get("chart") != "line" or not vals or min(vals) <= 0 or spec.get("zero") is True:
        return base
    lo, hi = min(vals), max(vals)
    if spec.get("zero") is False:
        return lo
    if not narrow_band(lo, hi):
        return base
    return lo - ((hi - lo) * 0.3 or hi * 0.05)


def _line(spec, w, h, st):
    return _annotated(_line_core, spec, w, h, st)


def _line_core(spec, w, h, st, extra):
    cats = _labels(spec)
    series = spec["series"]
    colors = _series_colors(spec, st)
    px = st.t["small"] - 1
    dec = spec.get("decimals")
    unit = spec.get("unit", "")
    pol = _polish(st)
    fam = NUM if pol else BODY
    n = max(len(cats), 1)
    hl = _hl_set(spec, n)
    vl = _vl(spec)
    tgt = _target_of(spec)
    show_legend = spec.get("legend", len(series) > 1)
    end_labels = spec.get("end_labels", True)
    if vl is not None:
        end_labels = end_labels and (vl in ("all", "last") or (vl == "highlight" and n - 1 in hl))
    top = 12 + (px + 18 if show_legend else 0)
    if extra:
        top += extra["top"]
    vals = [v for s in series for v in s["values"] if v is not None]
    lo = spec.get("y_min", _line_floor(spec, vals))
    hi = spec.get("y_max", max(vals + ([spec["target"]] if isinstance(spec.get("target"), (int, float)) else []) + ([tgt["value"]] if tgt else [])))
    if tgt and spec.get("y_min") is None:
        lo = min(lo, tgt["value"])
    ticks = _axis(spec, lo, hi)
    left = max(text_width(fmt_num(ticks[-1], dec), px) + 16, 34)
    known = [[j for j, v in enumerate(s["values"]) if v is not None] for s in series]
    ends = [s["values"][k[-1]] for s, k in zip(series, known)]          # the last value there is
    right = 16 + (max(text_width(fmt_num(v, dec) + unit, px + 1) for v in ends) + 14 if end_labels else 0)
    if extra and extra["right"]:
        right += extra["right"]   # a delta pill beside the last point
    slot = max((text_width(str(c), px) for c in cats), default=40) + 16   # a label and its gap
    step = max(1, math.ceil(n / max(1, (w - left - right) / slot)))
    bottom = px + 18
    ph = h - top - bottom
    pw = w - left - right
    a, b = ticks[0], ticks[-1]

    def X(j):
        return left + (pw * j / (n - 1) if n > 1 else pw / 2)

    def Y(v):
        return top + ph * (1 - (v - a) / ((b - a) or 1))
    out = []
    ob, txt = [], []      # txt: label boxes, a subset of ob
    anchors = {}
    for tv in ticks:
        dash = "stroke-dasharray=\"3 5\"" if tv != a and not pol else ""
        out.append(f'<line x1="{left}" x2="{w - right}" y1="{Y(tv):.1f}" y2="{Y(tv):.1f}" stroke="{st.c["line"]}" stroke-width="1" {dash}/>')
        out.append(_text(left - 10, Y(tv) + px * 0.35, fmt_num(tv, dec), px, st.c["muted"], "end", family=fam, extra=TICK))
    pre = []          # marks this core draws itself, for the native rebuild
    lt = None if tgt else _legacy_target(spec)
    if lt:
        ty = Y(lt["value"])
        out.append(f'<line x1="{left}" x2="{w - right}" y1="{ty:.1f}" y2="{ty:.1f}" stroke="{st.c["warn"]}" stroke-width="2" stroke-dasharray="8 6"/>')
        out.append(_text(w - right - 4, ty - 8, lt["label"], px, st.c["warn"], "end", 600))
        lr = _lab_rect(w - right - 4, ty - 8, lt["label"], px, False, "end")
        ob.append(lr)
        txt.append(lr)
        # the same line and a frameless label: PowerPoint centres the text in its box, on the same baseline
        lpx = max(14, px)
        bx0, bx1 = lr[0] - 4, lr[2] + 4
        pre += [{"t": "line", "pts": [[round(left, 1), round(ty, 1)], [round(w - right, 1), round(ty, 1)]],
                 "color": st.c["warn"], "w": 2, "dash": True, "arrow": False, "target": lt["value"]},
                {"t": "pill", "box": [round(bx0, 1), round(ty - 8 - lpx * 1.02, 1), round(bx1 - bx0, 1), round(lpx * 1.4, 1)],
                 "r": 0, "fill": None, "stroke": None, "sw": 0, "lines": [str(lt["label"])], "color": st.c["warn"],
                 "px": lpx, "mono": False, "bold": True}]
    for i, s in enumerate(series):
        pts = [(X(j), Y(v)) for j, v in enumerate(s["values"]) if v is not None]
        d = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        if spec["chart"] == "area" or s.get("fill"):
            poly = f"{pts[0][0]:.1f},{Y(a):.1f} {d} {pts[-1][0]:.1f},{Y(a):.1f}"
            out.append(f'<polygon points="{poly}" fill="{colors[i]}" fill-opacity="{0.28 if st.dark else 0.14}"/>')
        out.append(f'<polyline points="{d}" fill="none" stroke="{colors[i]}" stroke-width="{3.5 if i == 0 else 2.5}" stroke-linejoin="round" stroke-linecap="round"/>')
        lx, ly = pts[-1]
        out.append(f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="5.5" fill="{colors[i]}"/>')
        if end_labels:
            out.append(_text(lx + 12, ly + px * 0.4, fmt_num(ends[i], dec) + unit, px + 1, colors[i], "start", 700, family=fam))
            txt.append(_lab_rect(lx + 12, ly + px * 0.4, fmt_num(ends[i], dec) + unit, px + 1, pol, "start"))
            ob.append(txt[-1])
        ob += _samples(pts)
        an = {"cx": [None] * n, "top": [None] * n, "ceil": [None] * n, "val": [None] * n, "bw": 0.0, "pt": True}
        for j, v in enumerate(s["values"][:n]):
            if v is None:
                continue
            an["cx"][j], an["top"][j], an["ceil"][j], an["val"][j] = X(j), Y(v) - 4, Y(v) - 7, v
            if vl in ("all", "highlight") and _shows(vl, j, n, hl) and not (j == known[i][-1] and end_labels):
                lab = fmt_num(v, dec) + unit
                out.append(_text(X(j), Y(v) - 12, lab, px, colors[i], weight=600, family=fam))
                lr = _lab_rect(X(j), Y(v) - 12, lab, px, pol)
                ob.append(lr)
                txt.append(lr)
                an["ceil"][j] = lr[1]
        anchors[i] = an
    # highlight: a bigger dot (and its value) on the first series; the end point already has both
    first = series[0]["values"] if series else []
    paper = st.c["paper"] if not st.dark else st.c["card"]
    for j in sorted(hl):
        if j >= len(first) or first[j] is None or (j == known[0][-1] and end_labels):
            continue
        hx, hy = X(j), Y(first[j])
        out.append(f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="8" fill="{st.c["accent"]}" stroke="{paper}" stroke-width="2.5"/>')
        ob.append((hx - 9, hy - 9, hx + 9, hy + 9))
        if vl is None:
            lab = fmt_num(first[j], dec) + unit
            out.append(_text(hx, hy - 15, lab, px + 1, st.c["accent"], weight=700, family=fam))
            lr = _lab_rect(hx, hy - 15, lab, px + 1, pol)
            ob.append(lr)
            txt.append(lr)
            anchors[0]["ceil"][j] = min(anchors[0]["ceil"][j], lr[1])
    shown = list(range(0, n, step))
    if shown and shown[-1] != n - 1:   # both ends carry a label; the last never collides with the one before
        if (n - 1) - shown[-1] < step:
            shown[-1] = n - 1
        else:
            shown.append(n - 1)
    for j in shown:
        if j < len(cats):
            out.append(_text(X(j), h - 6, cats[j], px, st.c["muted"]))
    ob.append((0, h - 6 - px, w, h))
    if show_legend:
        out.append(_legend(spec, colors, st, left, 12 + px, w - left, pol))
    native = {"series": [{"name": s.get("name", ""), "values": s["values"], "color": colors[i]} for i, s in enumerate(series)],
              "area": spec["chart"] == "area"}
    if hl:
        native["highlight"] = sorted(hl)
    if vl is not None:
        native["label_points"] = [_shows(vl, j, n, hl) for j in range(n)]
    native["end_label"] = bool(end_labels)   # every pack draws the end value; the PPTX writes the same label
    if pol:
        native["polish"] = True
    ceil = [min([an["ceil"][j] for an in anchors.values() if an["ceil"][j] is not None] or [Y(a)]) for j in range(n)]
    frame = {"plot": [round(left / w, 4), round(top / h, 4), round(pw / w, 4), round(ph / h, 4)], "y": [a, b], "mid": True,
             "step": ticks[1] - ticks[0] if len(ticks) > 1 else None}
    geo = {"orient": "v", "n": n, "w": w, "h": h, "anchors": anchors, "main": 0, "ceil": ceil, "ob": ob,
           "floor": (12 + px + 10) if show_legend else 4, "plot": (left, top, w - right, Y(a)), "Y": Y,
           "dec": dec, "unit": unit, "line": True, "frame": frame, "marks": pre, "texts": txt,
           "pin": a > 0 and spec.get("zero") is None or spec.get("y_min") is not None or spec.get("y_max") is not None}   # a floor above zero, or a range somebody set: PowerPoint takes the same axis
    return "".join(out), native, geo


# ---------------------------------------------------------------- waterfall

def _waterfall(spec, w, h, st):
    return _annotated(_waterfall_core, spec, w, h, st)


def _wf_floor(spec, bars):
    """y_min: where the value axis starts, so small steps on large totals stay visible. A number, or
    "auto" (a break below the lowest level when the steps are small next to the totals). The floor never
    cuts a step; only total bars, which stand on zero, are cut, and they carry a break mark."""
    levels = [v for a, b, kind in bars for v in ((b,) if kind == "total" else (a, b))]
    if not levels:
        return None
    low, high = min(levels), max(levels)
    ym = spec.get("y_min")
    if ym == "auto":
        span = high - low
        if low <= 0 or span <= 0 or span >= 0.6 * high:
            return None
        q = 10 ** math.floor(math.log10(span))
        ym = max(0.0, math.floor((low - span * 0.6) / q) * q)
    if not _isnum(ym):
        return None
    fl = min(ym, low)
    if fl > 0 and high > low:     # the lowest total keeps a stub of at least a sixth of the plot
        fl = max(0.0, min(fl, low - (high - low) * 0.2))
    return fl


def _waterfall_core(spec, w, h, st, extra):
    cats = _labels(spec)
    vals = spec["series"][0]["values"] if spec["series"] else spec.get("values", [])
    totals = set(spec.get("totals", [0, len(vals) - 1]))
    px = st.t["small"]
    dec = spec.get("decimals")
    unit = spec.get("unit", "")
    n = len(vals)
    hl = _hl_set(spec, max(n, 1))
    tgt = _target_of(spec)
    run, bars = 0.0, []
    for j, v in enumerate(vals):
        if j in totals:
            bars.append((0, v, "total"))
            run = v
        else:
            bars.append((run, run + v, "up" if v >= 0 else "down"))
            run += v
    lo = min(min(a, b) for a, b, _ in bars)
    hi = max(max(a, b) for a, b, _ in bars)
    lo = lo0 = min(lo, 0)
    fl = _wf_floor(spec, bars)
    if fl is not None:
        lo = fl
    if tgt:
        lo, hi = min(lo, tgt["value"]), max(hi, tgt["value"])
    cut = lo > 0          # the axis does not start at zero: total bars get a break mark
    top = px + 22
    if extra:
        top += extra["top"]
    right = 0
    if tgt:
        right += _pill_wh([_target_text(tgt, dec, unit)], _ann_px(st), False)[0] + 14
    if extra and extra["right"]:
        right += extra["right"]
    band = (w - right) / n if right else w / n
    label_lines = max(len(_wrap(c, band - 8, px - 1)) for c in cats) if cats else 1
    bottom = 14 + label_lines * (px + 3)
    ph = h - top - bottom

    def Y(v):
        return top + ph * (1 - (v - lo) / ((hi - lo) or 1))
    out = []
    colors = {"total": spec.get("total_color") or st.c["ink"] if not st.dark else st.c["accent2"],
              "up": spec.get("up_color") or st.c["accent"], "down": spec.get("down_color") or st.c["neutral"]}
    bw = band * 0.58
    pcols = []
    ob, txt = [], []      # txt: label boxes, a subset of ob
    pre = _Ink()          # break marks, drawn here and rebuilt natively
    an = {"cx": [None] * n, "top": [None] * n, "ceil": [None] * n, "val": [None] * n, "bw": bw, "pt": False}
    for j, (a, b, kind) in enumerate(bars):
        x = band * j + (band - bw) / 2
        a_ = max(a, lo) if cut else a      # a total stands on the floor, not on zero
        yt, hh = min(Y(a_), Y(b)), abs(Y(a_) - Y(b))
        col = colors[kind]
        if hl:            # the highlighted steps in the accent, the other steps grey, totals keep their colour
            col = st.c["accent"] if j in hl else (col if kind == "total" else _grey(st))
        pcols.append(col)
        out.append(f'<rect x="{x:.1f}" y="{yt:.1f}" width="{bw:.1f}" height="{max(hh, 1.5):.1f}" fill="{col}"/>')
        if cut and kind == "total" and hh > 24:
            yc = yt + hh - 12
            pre.line([(x + 2, yc + 3), (x + bw - 2, yc - 3)], st.c["paper"] if not st.dark else st.c["card"], 4)
        v = vals[j]
        lab = fmt_num(v, dec, unit) if kind == "total" else fmt_num(v, dec, unit, sign=True)
        out.append(_text(x + bw / 2, yt - 9, lab, px + 1, st.c["accent"] if j in hl else st.c["ink"], weight=700))
        lr = _lab_rect(x + bw / 2, yt - 9, lab, px + 1)
        ob += [(x, yt, x + bw, yt + max(hh, 1.5)), lr]
        txt.append(lr)
        an["cx"][j], an["top"][j], an["ceil"][j], an["val"][j] = x + bw / 2, Y(b), lr[1], b
        if j < n - 1:
            nxt = b if kind != "total" else v
            out.append(f'<line x1="{x + bw:.1f}" x2="{x + band:.1f}" y1="{Y(nxt):.1f}" y2="{Y(nxt):.1f}" stroke="{st.c["muted"]}" stroke-width="1" stroke-dasharray="3 3"/>')
    out += pre.svg
    base = Y(lo) if cut else Y(0)
    out.append(f'<line x1="0" x2="{w - right if right else w}" y1="{base:.1f}" y2="{base:.1f}" stroke="{st.c["muted"]}" stroke-width="1.2"/>')
    for j, cat in enumerate(cats):
        for li, ln in enumerate(_wrap(cat, band - 8, px - 1)):
            out.append(_text(band * j + band / 2, h - bottom + 10 + px + li * (px + 3), ln, px - 1,
                             st.c["accent"] if (j in hl and spec.get("label_highlight", True)) else st.c["muted"]))
    ob.append((0, h - bottom + 4, w - right, h))
    native = {"series": [{"name": spec["series"][0].get("name", "") if spec["series"] else "", "values": vals, "color": colors["up"], "point_colors": pcols}],
              "totals": sorted(totals), "waterfall_colors": colors}
    if hl:
        native["highlight"] = sorted(hl)
    frame = {"plot": [0, round(top / h, 4), round((w - right) / w, 4), round(ph / h, 4)], "y": [lo, hi],
             "gap": round((band - bw) / bw * 100)}
    ceil = [an["ceil"][j] if an["ceil"][j] is not None else base for j in range(n)]
    geo = {"orient": "v", "n": n, "w": w, "h": h, "anchors": {0: an}, "main": 0, "ceil": ceil, "ob": ob, "floor": 4,
           "plot": (0, top, w - right, base), "Y": Y, "dec": dec, "unit": unit, "line": False, "frame": frame, "texts": txt,
           "marks": pre.marks, "pin": lo != lo0}
    return "".join(out), native, geo


# ---------------------------------------------------------------- donut

def _donut(spec, w, h, st):
    cats = _labels(spec)
    vals = spec["series"][0]["values"]
    colors = [st.series(i) for i in range(len(vals))]
    tot = sum(vals) or 1
    px = st.t["small"]
    r = min(h / 2 - 6, w * 0.24)
    # Legend sits next to the ring, sized to its labels; ring and legend are centred together
    # so a wide box does not leave the shares a slide-width away from their names.
    name_w = max((sum(px if ord(ch) > 0x2E80 else px * 0.6 for ch in str(c)) for c in cats), default=0)
    leg_w = px * 0.8 + 10 + name_w + 24 + px * 2.6
    off = max(0.0, (w - (2 * r + 6 + 30 + leg_w)) / 2)
    cx, cy = off + r + 6, h / 2
    ir = r * 0.62
    out, ang = [], -math.pi / 2
    for v, col in zip(vals, colors):
        a2 = ang + 2 * math.pi * v / tot
        large = 1 if a2 - ang > math.pi else 0
        p = [(cx + r * math.cos(ang), cy + r * math.sin(ang)), (cx + r * math.cos(a2), cy + r * math.sin(a2)),
             (cx + ir * math.cos(a2), cy + ir * math.sin(a2)), (cx + ir * math.cos(ang), cy + ir * math.sin(ang))]
        out.append(f'<path d="M{p[0][0]:.1f},{p[0][1]:.1f} A{r:.1f},{r:.1f} 0 {large} 1 {p[1][0]:.1f},{p[1][1]:.1f} '
                   f'L{p[2][0]:.1f},{p[2][1]:.1f} A{ir:.1f},{ir:.1f} 0 {large} 0 {p[3][0]:.1f},{p[3][1]:.1f} Z" fill="{col}" stroke="{st.c["paper"]}" stroke-width="2"/>')
        ang = a2
    if spec.get("center"):
        out.append(_text(cx, cy + 4, spec["center"], st.t["h3"] + 6, st.c["ink"], weight=700, family="var(--f-num)"))
        if spec.get("center_label"):
            out.append(_text(cx, cy + 4 + px + 6, spec["center_label"], px - 1, st.c["muted"]))
    lx = cx + r + 30
    rowh = min(px * 2.1, (h - 10) / max(len(vals), 1))
    y0 = cy - rowh * len(vals) / 2 + rowh / 2
    for i, (c, v) in enumerate(zip(cats, vals)):
        yy = y0 + rowh * i
        out.append(f'<rect x="{lx:.1f}" y="{yy - px * 0.55:.1f}" width="{px * 0.8:.1f}" height="{px * 0.8:.1f}" rx="2" fill="{colors[i]}"/>')
        out.append(_text(lx + px * 0.8 + 10, yy + px * 0.3, c, px, st.c["ink"], "start"))
        out.append(_text(min(w - 4, lx + leg_w), yy + px * 0.3, f"{v / tot * 100:.0f}%", px, st.c["ink"], "end", 700))
    native = {"series": [{"name": spec["series"][0].get("name", ""), "values": vals, "point_colors": colors}]}
    return "".join(out), native


# ---------------------------------------------------------------- payback (cash flow, cumulative, break-even)

def payback_point(values):
    """Where the running sum of the values first goes from below zero to zero or above, counted in
    periods from the first category (period 0) and interpolated inside the period that crosses, so it
    is where the drawn cumulative line meets zero. None when it never does."""
    cum = cumulative(values)
    for j in range(1, len(cum)):
        if cum[j - 1] < 0 <= cum[j]:
            v = values[j] or 0
            return (j - 1) + (-cum[j - 1] / v if v else 1.0)
    return None


def _far(a, b) -> bool:
    """Two colours a reader tells apart at a glance (sum of channel gaps)."""
    from .util import hex_rgb
    try:
        return sum(abs(x - y) for x, y in zip(hex_rgb(a), hex_rgb(b))) > 120
    except Exception:
        return a.lower() != b.lower()


def cumulative(values):
    out, run = [], 0.0
    for v in values:
        run += v or 0
        out.append(round(run, 6))
    return out


def payback_text(p, n, spec, lang="en") -> str:
    unit = spec.get("period", "年" if lang == "zh" else "periods")
    if p is None:
        return f"{n - 1}{unit}内未回本" if lang == "zh" else f"No payback in {n - 1} {unit}"
    if lang == "zh":
        return f"回本期 {p:.1f}{unit}"
    return f"Payback {p:.1f} {unit}"


def _payback(spec, w, h, st):
    return _annotated(_payback_core, spec, w, h, st)


def _payback_core(spec, w, h, st, extra):
    """Net cash flow per period as columns (outflows grey, inflows in the series colour), the running
    total as a line on the same axis, and a dashed marker with a pill where the running total first
    reaches zero. The plot box is pinned so the native rebuild (columns plus a line chart on the same
    axes) lines up with the marker shapes."""
    cats = _labels(spec)
    flows = [v if _isnum(v) else 0 for v in spec["series"][0]["values"]]
    n = max(len(cats), 1)
    cum = cumulative(flows)
    lang = spec.get("_lang") or ("zh" if any(is_cjk(ch) for c in [spec.get("period", "")] + list(cats) for ch in str(c)) else "en")
    p = payback_point(flows)
    px = st.t["small"] - 1
    vpx = st.t["small"]
    dec = spec.get("decimals")
    unit = spec.get("unit", "")
    pol = _polish(st)
    fam = NUM if pol else BODY
    paper = st.c["paper"] if not st.dark else st.c["card"]
    c_cum = st.c["accent"]
    c_out = _grey(st)
    c_in = spec["series"][0].get("color")
    if not c_in:   # the inflow columns never take the line's colour (hw-report's first series is its accent)
        near = [st.series(i) for i in range(6)]
        c_in = next((c for c in near if _far(c, c_cum) and _far(c, c_out)), st.c["ink"])
    show_legend = spec.get("legend", True)
    top = 12 + (px + 18 if show_legend else 0) + (st.t["small"] * 1.4 + 18)   # room for the payback pill
    if extra:
        top += extra["top"]
    lo = min(flows + cum + [0])
    hi = max(flows + cum + [0])
    if hi <= lo:
        hi = lo + 1
    ticks = _axis(spec, lo, hi)
    a, b = ticks[0], ticks[-1]
    left = max(text_width(fmt_num(b, dec), px), text_width(fmt_num(a, dec), px)) + 16
    right = 16 + text_width(fmt_num(cum[-1], dec) + unit, px + 1) + 14 + (extra["right"] if extra else 0)
    pw = w - left - right
    band = pw / n
    lines = [_wrap(c, band - 6, px) for c in cats]
    rows = max((len(x) for x in lines), default=1)
    bottom = rows * (px + 4) + 14
    ph = h - top - bottom
    gw = band * 0.56

    def X(j):
        return left + band * (j + 0.5)

    def Y(v):
        return top + ph * (1 - (v - a) / ((b - a) or 1))
    out, ob, txt = [], [], []
    for tv in ticks:
        dash = 'stroke-dasharray="3 5"' if tv != 0 and not pol else ""
        col = st.c["muted"] if tv == 0 else st.c["line"]
        out.append(f'<line x1="{left}" x2="{w - right}" y1="{Y(tv):.1f}" y2="{Y(tv):.1f}" stroke="{col}" stroke-width="{1.2 if tv == 0 else 1}" {dash}/>')
        out.append(_text(left - 10, Y(tv) + px * 0.35, fmt_num(tv, dec), px, st.c["muted"], "end", family=fam))
    pcols = []
    an_bar = {"cx": [None] * n, "top": [None] * n, "ceil": [None] * n, "val": [None] * n, "bw": gw, "pt": False}
    for j, v in enumerate(flows[:n]):
        col = c_in if v >= 0 else c_out
        pcols.append(col)
        y0, y1 = Y(0), Y(v)
        yt, hh = min(y0, y1), max(abs(y1 - y0), 1)
        x0 = X(j) - gw / 2
        out.append(f'<rect x="{x0:.1f}" y="{yt:.1f}" width="{gw:.1f}" height="{hh:.1f}" fill="{col}" rx="1.5"/>')
        ob.append((x0, yt, x0 + gw, yt + hh))
        an_bar["cx"][j], an_bar["top"][j], an_bar["ceil"][j], an_bar["val"][j] = X(j), (yt if v >= 0 else yt + hh), yt, v
    pts = [(X(j), Y(c)) for j, c in enumerate(cum[:n])]
    out.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="none" stroke="{c_cum}" stroke-width="3" stroke-linejoin="round"/>')
    run = _samples(pts)
    ob += run
    # a flow's own number stands outside its bar; where the running total or the payback marker crosses that spot it moves
    # inside the bar (end, middle, foot), so no line runs through a number
    lpos = ["outEnd"] * n
    xp = None if p is None else left + band * (p + 0.5)
    if spec.get("labels", True) is not False:
        lp_ = max(14, vpx - 1)
        for j, v in enumerate(flows[:n]):
            lab = fmt_num(v, dec)
            y0, y1 = Y(0), Y(v)
            yt, hh = min(y0, y1), abs(y1 - y0)
            up = v >= 0
            cands = [("outEnd", yt - 7 if up else yt + hh + vpx + 2 + (9 if abs(cum[j] - v) < 1e-9 else 0), st.c["ink"])]   # clear of the point
            if hh > lp_ * 1.6 and gw >= _tw(lab, lp_, pol, True):
                inn = on_color(pcols[j])
                near0, end = (yt + hh - 7, yt + lp_ + 5) if up else (yt + lp_ + 5, yt + hh - 7)
                cands += [("inEnd", end, inn), ("ctr", yt + hh / 2 + lp_ * 0.35, inn), ("inBase", near0, inn)]

            def hits(b, lab=lab, j=j):
                r = _lab_rect(X(j), b, lab, vpx - 1, pol)
                return sum(_overlaps(r, o, 1) for o in run) + (0.5 if xp is not None and r[0] - 3 < xp < r[2] + 3 else 0)
            pos, ly, ink_ = min(cands, key=lambda c: hits(c[1]))
            lpos[j] = pos
            out.append(_text(X(j), ly, lab, vpx - 1, ink_, weight=600, family=fam))
            lr = _lab_rect(X(j), ly, lab, vpx - 1, pol)
            ob.append(lr)
            txt.append(lr)
            if pos == "outEnd" and up:
                an_bar["ceil"][j] = lr[1]
    an_cum = {"cx": [None] * n, "top": [None] * n, "ceil": [None] * n, "val": [None] * n, "bw": 0.0, "pt": True}
    for j, (x, y) in enumerate(pts):
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{paper}" stroke="{c_cum}" stroke-width="2.5"/>')
        an_cum["cx"][j], an_cum["top"][j], an_cum["ceil"][j], an_cum["val"][j] = x, y - 5, y - 7, cum[j]
    # the running total at its end, beside the last point (PowerPoint: a right-side data label)
    lab = fmt_num(cum[-1], dec) + unit
    lx, ly = pts[-1][0] + 12, pts[-1][1] + px * 0.4
    out.append(_text(lx, ly, lab, px + 1, c_cum, "start", 700, family=fam))
    lr = _lab_rect(lx, ly, lab, px + 1, pol, "start")
    ob.append(lr)
    txt.append(lr)
    ink = _Ink()
    text = spec.get("payback_label") or payback_text(p, n, spec, lang)
    ppx = max(14, st.t["small"])
    pw_, ph_ = _pill_wh([text], ppx, False)
    if p is not None:
        for s0, s1 in _cut(top - 4, Y(a), [(r[1], r[3]) for r in txt if r[0] - 3 < xp < r[2] + 3], pad=3.0):   # never through a number
            ink.line([(xp, s0), (xp, s1)], c_cum, w=1.6, dash=True)
        ink.dot(xp, Y(0), 6, c_cum, paper, 2)
        bx0 = min(max(xp - pw_ / 2, 0), w - pw_)
    else:
        bx0 = w - right - pw_
    box = (bx0, top - 10 - ph_, bx0 + pw_, top - 10)
    ink.pill(box, [text], fill=c_cum if p is not None else paper, stroke=None if p is not None else c_cum,
             color=on_color(c_cum) if p is not None else c_cum, px=ppx, mono=False, bold=True)
    ob.append(box)
    out += ink.svg
    for j, ls in enumerate(lines):
        for q, ln in enumerate(ls):
            out.append(_text(X(j), h - bottom + 16 + px + q * (px + 4) - 4, ln, px, st.c["muted"]))
    ob.append((0, h - bottom + 6, w, h))
    names = spec.get("legend_names") or (["净现金流", "累计"] if lang == "zh" else ["Net cash flow", "Cumulative"])
    if show_legend:
        leg = {"chart": "combo", "series": [{"name": names[0]}, {"name": names[1], "type": "line"}]}
        out.append(_legend(leg, [c_in, c_cum], st, left, 12 + px, w - left, pol))
    native = {"series": [{"name": names[0], "values": flows, "color": c_in, "point_colors": pcols},
                         {"name": names[1], "values": cum, "color": c_cum, "type": "line"}],
              "label_pos": lpos,
              "payback": None if p is None else round(p, 4)}
    if pol:
        native["polish"] = True
    frame = {"plot": [round(left / w, 4), round(top / h, 4), round(pw / w, 4), round(ph / h, 4)], "y": [a, b],
             "gap": round((band - gw) / gw * 100), "step": ticks[1] - ticks[0] if len(ticks) > 1 else None}
    ceil = [min(an_bar["ceil"][j], an_cum["ceil"][j]) for j in range(n)]
    geo = {"orient": "v", "n": n, "w": w, "h": h, "anchors": {0: an_bar, 1: an_cum}, "main": 0, "ceil": ceil, "ob": ob,
           "floor": (12 + px + 10) if show_legend else 4, "plot": (left, top, w - right, Y(0)), "Y": Y,
           "dec": dec, "unit": unit, "line": False, "frame": frame, "marks": ink.marks, "texts": txt, "pin": True}
    return "".join(out), native, geo


# ---------------------------------------------------------------- dumbbell (before / after per item)

def _dumbbell(spec, w, h, st):
    return _annotated(_dumbbell_core, spec, w, h, st)


def _change_label(a, b, dec, unit) -> str:
    """The change from the first value to the second, signed; a percent unit moves in points."""
    d = b - a
    s = fmt_num(d, dec, sign=True)
    if d < 0 and not s.startswith("-"):
        s = "-" + s
    return s + ("pt" if unit == "%" else (unit or ""))


def _dumbbell_core(spec, w, h, st, extra):
    """Two values per category (series 0 then series 1) joined by a stem: a grey dot for the first,
    a coloured dot for the second, both values labelled on their outer side and the change beside
    the stem. The plot box is pinned so the native rebuild (a marker-only line chart with high-low
    lines) puts its dots where these are; the change labels go over it as frameless text marks."""
    cats = _labels(spec)
    series = spec["series"][:2]
    n = max(len(cats), 1)
    px = st.t["small"] - 1
    dec = spec.get("decimals")
    unit = spec.get("unit", "")
    pol = _polish(st)
    fam = NUM if pol else BODY
    hl = _hl_set(spec, n)
    vl = _vl(spec)
    labels_on = spec.get("labels", True) is not False
    change_on = spec.get("change", True) is not False
    paper = st.c["paper"] if not st.dark else st.c["card"]
    c0 = series[0].get("color") or _grey(st)
    c1 = series[1].get("color") or st.series(0)
    if hl and not series[1].get("color"):
        c1 = st.c["accent"]
    faded = mix(c1, paper, 0.55)
    stem = mix(st.c["muted"], paper, 0.55)
    show_legend = spec.get("legend", True)
    top = 12 + (px + 18 if show_legend else 0) + (px + 14 if labels_on else 6)
    if extra:
        top += extra["top"]
    pairs = [(a, b) for a, b in zip(series[0]["values"], series[1]["values"])]
    vals = [v for p in pairs for v in p if v is not None]
    tgt = _target_of(spec)
    lo = spec.get("y_min", 0 if spec.get("zero") else min(vals + ([tgt["value"]] if tgt else [])))
    hi = spec.get("y_max", max(vals + ([tgt["value"]] if tgt else [])))
    if hi <= lo:
        hi = lo + 1
    ticks = _axis(spec, lo, hi)
    left = max(text_width(fmt_num(ticks[-1], dec), px) + 16, 34) if spec.get("axis", True) else 12
    right = 16 + (extra["right"] if extra else 0)
    pw = w - left - right
    band = pw / n
    lines = [_wrap(c, band - 8, px) for c in cats]
    rows = max((len(x) for x in lines), default=1)
    bottom = rows * (px + 4) + 14
    ph = h - top - bottom
    # a label under the lowest dot stays inside the plot, clear of the category names (PowerPoint
    # puts those right under the plot too): lower the axis until it fits
    need = 11.0 + 7 + px * 1.05 if labels_on else 13.0
    floor = min(vals)
    for _ in range(4):
        a, b = ticks[0], ticks[-1]
        if spec.get("y_min") is not None or ph * (floor - a) / ((b - a) or 1) >= need:
            break
        nxt = a - (b - a) * 0.12
        if floor >= 0 and nxt < 0:
            break
        ticks, _ = nice_ticks(nxt, hi, 4)
    a, b = ticks[0], ticks[-1]

    def X(j):
        return left + band * (j + 0.5)

    def Y(v):
        return top + ph * (1 - (v - a) / ((b - a) or 1))
    out, ob, txt = [], [], []
    if spec.get("axis", True):
        for tv in ticks:
            dash = 'stroke-dasharray="3 5"' if tv != a and not pol else ""
            out.append(f'<line x1="{left}" x2="{w - right}" y1="{Y(tv):.1f}" y2="{Y(tv):.1f}" stroke="{st.c["line"]}" stroke-width="1" {dash}/>')
            out.append(_text(left - 10, Y(tv) + px * 0.35, fmt_num(tv, dec), px, st.c["muted"], "end", family=fam, extra=TICK))
    ink = _Ink()
    anchors = {0: {"cx": [None] * n, "top": [None] * n, "ceil": [None] * n, "val": [None] * n, "bw": 0.0, "pt": True},
               1: {"cx": [None] * n, "top": [None] * n, "ceil": [None] * n, "val": [None] * n, "bw": 0.0, "pt": True}}
    r0, r1 = (14.0, 18.0) if n <= 4 else (9.0, 11.0)
    stem_w = 10 if n <= 4 else 6
    for j, (va, vb) in enumerate(pairs[:n]):
        cx = X(j)
        on = not hl or j in hl
        col1 = c1 if on else faded
        if va is not None and vb is not None:
            out.append(f'<line x1="{cx:.1f}" x2="{cx:.1f}" y1="{Y(va):.1f}" y2="{Y(vb):.1f}" stroke="{stem}" stroke-width="{stem_w}" stroke-linecap="round"/>')
            ob.append((cx - stem_w / 2, min(Y(va), Y(vb)), cx + stem_w / 2, max(Y(va), Y(vb))))
        for k, v, col, r in ((0, va, c0, r0), (1, vb, col1, r1)):
            if v is None:
                continue
            out.append(f'<circle cx="{cx:.1f}" cy="{Y(v):.1f}" r="{r}" fill="{col}" stroke="{paper}" stroke-width="2"/>')
            ob.append((cx - r, Y(v) - r, cx + r, Y(v) + r))
            anchors[k]["cx"][j], anchors[k]["top"][j], anchors[k]["ceil"][j], anchors[k]["val"][j] = cx, Y(v) - r, Y(v) - r - 3, v
            if not labels_on or not _shows(vl, j, n, hl):
                continue
            other = vb if k == 0 else va
            up = other is None or v >= other          # the higher dot is labelled above, the lower below
            if k == 0 and other is not None and v == other:
                up = False
            base = Y(v) - r - 7 if up else Y(v) + r + 7 + px * 0.8
            lab = fmt_num(v, dec) + unit
            out.append(_text(cx, base, lab, px, st.c["ink"] if (k == 1 and on) else st.c["muted"], weight=700 if k == 1 else 400, family=fam))
            lr = _lab_rect(cx, base, lab, px, pol)
            ob.append(lr)
            txt.append(lr)
            if up:
                anchors[k]["ceil"][j] = lr[1]
        if change_on and va is not None and vb is not None and va != vb:
            lab = _change_label(va, vb, dec, unit)
            lpx = max(14, px)
            tw = _tw(lab, lpx, pol, True)
            my = (Y(va) + Y(vb)) / 2
            x0 = cx + r1 + 8
            if x0 + tw + 4 > left + band * (j + 1) or abs(Y(va) - Y(vb)) < lpx * 1.4:
                continue          # no room beside the stem: the two value labels already tell it
            box = (x0, my - lpx * 0.7, x0 + tw + 4, my + lpx * 0.7)
            ink.pill(box, [lab], fill=None, stroke=None, color=col1 if on else st.c["muted"], px=lpx, mono=pol, bold=True, r=0)
            ob.append(box)
            txt.append(box)
    # the pill helper draws a rect; a frameless label wants none in the SVG either
    out += [s for s in ink.svg if not s.startswith("<rect")]
    for j, ls in enumerate(lines):
        for q, ln in enumerate(ls):
            out.append(_text(X(j), h - bottom + 16 + px + q * (px + 4), ln, px, st.c["muted"]))
    ob.append((0, h - bottom + 10, w, h))
    if show_legend:
        out.append(_legend(spec, [c0, c1], st, left, 12 + px, w - left, pol))
    native = {"series": [{"name": s.get("name", ""), "values": s["values"], "color": c} for s, c in zip(series, (c0, c1))],
              "point_colors": [c1 if (not hl or j in hl) else faded for j in range(n)],
              "dumbbell": {"r": [r0, r1], "stem": stem, "stem_w": stem_w, "labels": labels_on, "paper": paper,
                           "label_points": [labels_on and _shows(vl, j, n, hl) for j in range(n)]}}
    if hl:
        native["highlight"] = sorted(hl)
    if pol:
        native["polish"] = True
    if spec.get("axis") is False:
        native["axis"] = False
    frame = {"plot": [round(left / w, 4), round(top / h, 4), round(pw / w, 4), round(ph / h, 4)], "y": [a, b],
             "step": ticks[1] - ticks[0] if len(ticks) > 1 else None}
    ceil = [min([an["ceil"][j] for an in anchors.values() if an["ceil"][j] is not None] or [Y(a)]) for j in range(n)]
    geo = {"orient": "v", "n": n, "w": w, "h": h, "anchors": anchors, "main": 1, "ceil": ceil, "ob": ob,
           "floor": (12 + px + 10) if show_legend else 4, "plot": (left, top, w - right, Y(a)), "Y": Y,
           "dec": dec, "unit": unit, "line": True, "frame": frame, "marks": ink.marks, "texts": txt, "pin": True}
    return "".join(out), native, geo


# ---------------------------------------------------------------- scatter / bubble

def _isnum(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def quadrant_split(spec, xs, ys):
    """Where the quadrant lines cross: the spec's numbers, else the mean of the points."""
    q = spec.get("quadrants")
    if not q or not xs:
        return None
    q = q if isinstance(q, dict) else {}
    qx = q["x"] if _isnum(q.get("x")) else sum(xs) / len(xs)
    qy = q["y"] if _isnum(q.get("y")) else sum(ys) / len(ys)
    return qx, qy


def _dot_box(d):
    cx, cy, r = d
    return (cx - r, cy - r, cx + r, cy + r)


def _point_label(cx, cy, r, label, px, placed, dots, bounds):
    """Where a point's label goes: the first of right, left, above and below whose box stays inside the
    chart and touches no other dot and no label already placed; failing that, the side that overlaps least.
    Returns (pos, x, baseline, anchor) with pos r|l|t|b."""
    cands = (("r", cx + r + 8, cy + px * 0.35, "start"), ("l", cx - r - 8, cy + px * 0.35, "end"),
             ("t", cx, cy - r - 7, "middle"), ("b", cx, cy + r + px + 3, "middle"))
    ob = placed + dots

    def cost(c):
        b = _lab_rect(c[1], c[2], label, px, False, c[3])
        out = (max(0.0, bounds[0] - b[0]) + max(0.0, b[2] - bounds[2]) + max(0.0, bounds[1] - b[1])
               + max(0.0, b[3] - bounds[3])) * 50
        over = sum(max(0.0, min(b[2], o[2]) - max(b[0], o[0]) + 2) * max(0.0, min(b[3], o[3]) - max(b[1], o[1]) + 2)
                   for o in ob if _overlaps(b, o))
        return out + over
    for c in cands:
        if cost(c) == 0:
            return c
    return min(cands, key=cost)


def point_frame(spec, w, h, st):
    """Plot box and value ranges shared by the SVG and the native PPTX chart, so both agree."""
    pts = [p for p in spec.get("points", []) if isinstance(p, dict) and _isnum(p.get("x")) and _isnum(p.get("y"))]
    px = st.t["small"] - 1
    xs, ys = [p["x"] for p in pts], [p["y"] for p in pts]
    split = quadrant_split(spec, xs, ys)
    # A bubble's axes usually do not start at zero; a scatter of shares and rates usually does, unless the
    # values sit in a narrow band far above zero (utilisation 72 to 94): then zero would pile every point
    # into one corner, so that axis starts near the band. zero: true or false decides it outright.
    zero = spec.get("zero", spec.get("chart") != "bubble")
    auto = "zero" not in spec

    def span(vals, extra):
        vals = vals + extra or [0, 1]
        lo, hi = min(vals), max(vals)
        if zero and not (auto and narrow_band(lo, hi)):
            return min(lo, 0), max(hi, 0) or 1
        pad = (hi - lo) * 0.1 or abs(hi) * 0.1 or 1
        return lo - pad, hi + pad
    xt, _ = nice_ticks(*span(xs, [split[0]] if split else []), 4)
    yt, _ = nice_ticks(*span(ys, [split[1]] if split else []), 4)
    ydec = spec.get("y_decimals", spec.get("decimals"))
    top = 14 + (px + 14 if spec.get("y_label") else 0)
    bottom = px + 20 + (px + 12 if spec.get("x_label") else 0)
    left = max(text_width(fmt_num(yt[-1], ydec), px) + 18, 40)
    right = 28
    return {"pts": pts, "xt": xt, "yt": yt, "split": split, "px": px,
            "box": (left, top, w - left - right, h - top - bottom)}


def _points(spec, w, h, st):
    f = point_frame(spec, w, h, st)
    pts, xt, yt, px = f["pts"], f["xt"], f["yt"], f["px"]
    left, top, pw, ph = f["box"]
    bubble = spec.get("chart") == "bubble"
    xdec = spec.get("x_decimals", spec.get("decimals"))
    ydec = spec.get("y_decimals", spec.get("decimals"))

    def X(v):
        return left + pw * (v - xt[0]) / ((xt[-1] - xt[0]) or 1)

    def Y(v):
        return top + ph * (1 - (v - yt[0]) / ((yt[-1] - yt[0]) or 1))
    out = []
    for tv in yt:
        out.append(f'<line x1="{left}" x2="{left + pw:.1f}" y1="{Y(tv):.1f}" y2="{Y(tv):.1f}" stroke="{st.c["line"]}" stroke-width="1" {"stroke-dasharray=\"3 5\"" if tv != yt[0] else ""}/>')
        out.append(_text(left - 10, Y(tv) + px * 0.35, fmt_num(tv, ydec), px, st.c["muted"], "end", extra=TICK))
    for tv in xt:
        out.append(_text(X(tv), top + ph + px + 10, fmt_num(tv, xdec), px, st.c["muted"], extra=TICK))
    out.append(f'<line x1="{left}" x2="{left}" y1="{top}" y2="{top + ph:.1f}" stroke="{st.c["line"]}" stroke-width="1"/>')
    if spec.get("y_label"):
        out.append(_text(left - 10, top - 14, spec["y_label"], px, st.c["muted"], "start", 600))
    if spec.get("x_label"):
        out.append(_text(left + pw, top + ph + 2 * px + 22, spec["x_label"], px, st.c["muted"], "end", 600))
    names = []
    if f["split"]:
        qx, qy = f["split"]
        out.append(f'<line x1="{X(qx):.1f}" x2="{X(qx):.1f}" y1="{top}" y2="{top + ph:.1f}" stroke="{st.c["muted"]}" stroke-width="1.5" stroke-dasharray="8 6"/>')
        out.append(f'<line x1="{left}" x2="{left + pw:.1f}" y1="{Y(qy):.1f}" y2="{Y(qy):.1f}" stroke="{st.c["muted"]}" stroke-width="1.5" stroke-dasharray="8 6"/>')
        q = spec.get("quadrants") if isinstance(spec.get("quadrants"), dict) else {}
        names = [str(n) for n in (q.get("names") or [])][:4]
        spots = ((left + 10, top + px + 6, "start"), (left + pw - 10, top + px + 6, "end"),
                 (left + 10, top + ph - 10, "start"), (left + pw - 10, top + ph - 10, "end"))
        for name, (tx, ty, anchor) in zip(names, spots):
            out.append(_text(tx, ty, name, px, st.c["muted"], anchor, 700))
    hl = set(spec.get("highlight", []) or [])
    sizes = [p.get("size") for p in pts if _isnum(p.get("size")) and p.get("size") > 0]
    smax = max(sizes) if sizes else 1
    rmax = max(14.0, min(pw, ph) * 0.085)
    native_pts, dots = [], []
    for j, p in enumerate(pts):
        col = p.get("color") or ((st.c["accent"] if j in hl else st.c["neutral"]) if hl else st.series(0))
        r = 9.0
        if bubble:
            size = p.get("size") if _isnum(p.get("size")) and p.get("size") > 0 else smax * 0.2
            r = max(7.0, rmax * math.sqrt(size / smax))
        cx, cy = X(p["x"]), Y(p["y"])
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{col}" fill-opacity="{0.78 if bubble else 1}" stroke="{st.c["paper"]}" stroke-width="1.5"/>')
        dots.append((cx, cy, r))
        native_pts.append({"label": str(p.get("label") or ""), "x": p["x"], "y": p["y"], "size": p.get("size"), "color": col})
    if spec.get("labels", True):
        # highlighted points choose their label spot first; every label keeps clear of the dots and of the
        # labels already placed (right, left, above, below), and the PPTX label takes the same side
        placed = []
        bounds = (left - 4, top - px - 4, w - 2, top + ph + 2)
        for j in sorted(range(len(pts)), key=lambda k: (k not in hl, k)):
            label = native_pts[j]["label"]
            if not label:
                continue
            cx, cy, r = dots[j]
            pos, tx, ty, anchor = _point_label(cx, cy, r, label, px, placed,
                                               [_dot_box(d) for k, d in enumerate(dots) if k != j], bounds)
            out.append(_text(tx, ty, label, px, st.c["ink"], anchor, 700 if j in hl else 400))
            placed.append(_lab_rect(tx, ty, label, px, False, anchor))
            native_pts[j]["pos"] = pos
    native = {"series": [], "points": native_pts, "bubble": bubble,
              "x_label": spec.get("x_label", ""), "y_label": spec.get("y_label", ""),
              "x_decimals": xdec, "y_decimals": ydec, "x_ticks": [xt[0], xt[-1]], "y_ticks": [yt[0], yt[-1]],
              "x_step": xt[1] - xt[0] if len(xt) > 1 else None, "y_step": yt[1] - yt[0] if len(yt) > 1 else None,
              "split": list(f["split"]) if f["split"] else None, "quadrant_names": names,
              "box": [round(v / d, 4) for v, d in zip(f["box"], (w, h, w, h))]}
    return "".join(out), native


# ---------------------------------------------------------------- sparkline

def sparkline(values, w, h, color, st, fill=False, dot=True) -> str:
    vals = [v for v in values if v is not None]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1
    pad = 4
    pts = [(pad + (w - 2 * pad) * j / (len(vals) - 1), pad + (h - 2 * pad) * (1 - (v - lo) / span)) for j, v in enumerate(vals)]
    norm = [[round(x / w, 4), round(y / h, 4)] for x, y in pts]
    d = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = ""
    if fill:
        area = f'<polygon points="{pts[0][0]:.1f},{h} {d} {pts[-1][0]:.1f},{h}" fill="{color}" fill-opacity="0.12"/>'
    end = f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="3.5" fill="{color}"/>' if dot else ""
    return (f'<svg class="spark" data-x="spark" data-points="{attr_json(norm)}" data-color="{color}" '
            f'width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.0f} {h:.0f}">{area}'
            f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>{end}</svg>')


def choose_kind(series_count: int, n_points: int, *, time_axis: bool, parts_of_whole: bool = False,
                bridge: bool = False, ranking: bool = False, mixed_units: bool = False) -> str:
    """Chart chooser used by the director when a spec says chart: auto."""
    if bridge:
        return "waterfall"
    if parts_of_whole:
        return "donut" if n_points <= 6 and series_count == 1 else "stacked"
    if mixed_units:
        return "combo"
    if ranking:
        return "hbar"
    if time_axis:
        return "line" if n_points > 12 or series_count > 2 else "column"
    return "hbar" if n_points > 7 else "column"
