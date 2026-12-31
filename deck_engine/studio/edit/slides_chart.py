"""Native charts of a slide: drawn from the numbers the file keeps, and changed in both places that hold them (the chart and the
workbook inside it). A kind that is not drawn here says so; it stays in the file."""
from __future__ import annotations

import math
import re

from . import slides_geo as G
from .slides_zip import A, C

BARS, LINES, AREAS, PIES, DOTS = ("barChart", "bar3DChart"), ("lineChart", "line3DChart"), ("areaChart", "area3DChart"), ("pieChart", "pie3DChart", "doughnutChart", "ofPieChart"), ("scatterChart", "bubbleChart")
DRAWN = BARS + LINES + AREAS + PIES + DOTS + ("radarChart",)


def _val(el, path: str, d=None):
    e = el.find("/".join(C + p for p in path.split("/"))) if el is not None else None
    return e.get("val", d) if e is not None else d


def _on(el, path: str) -> bool:
    """A switch: there and not off (without a value it is on)."""
    return _val(el, path, "1") not in ("0", "false") if el is not None and el.find("/".join(C + p for p in path.split("/"))) is not None else False


def points(el) -> list:
    """The kept values of a c:cat, c:val, c:xVal ... in order, None where a cell is empty."""
    if el is None:
        return []
    c = next((q for q in el.iter(C + "numCache", C + "strCache", C + "numLit", C + "strLit", C + "lvl") if q.tag != C + "lvl" or q.find(C + "pt") is not None), None)
    if c is None:
        return []
    n, num = int(_val(c, "ptCount", 0) or 0), c.tag in (C + "numCache", C + "numLit")
    if not n and (pc := el.find(".//" + C + "ptCount")) is not None:
        n = int(pc.get("val") or 0)
    out = [None] * min(n, 5000)
    for p in c.iter(C + "pt"):
        v, i = p.find(C + "v"), int(p.get("idx") or 0)
        if v is not None and i < len(out):
            try:
                out[i] = float(v.text) if num else v.text or ""
            except (TypeError, ValueError):
                out[i] = None if num else v.text
    return out


def ref(el) -> str | None:
    f = next((q for q in el.iter(C + "f")), None) if el is not None else None
    return f.text if f is not None else None


def read(root) -> dict:
    """{"plots": [{kind, dir, group, ser: [...]}], title, legend}; ser: {el, name, cats, vals, color}"""
    plot = root.find(f"{C}chart/{C}plotArea")
    out = {"plots": [], "title": "", "legend": _val(root, "chart/legend/legendPos") if root.find(f"{C}chart/{C}legend") is not None else None, "area": plot}
    t = root.find(f"{C}chart/{C}title")
    if t is not None:
        out["title"] = "".join(q.text or "" for q in t.iter(A + "t"))
    for k in plot if plot is not None else []:
        name = k.tag.rsplit("}", 1)[-1] if isinstance(k.tag, str) else ""
        if name.endswith("Chart"):
            ser = []
            for s in k.iterfind(C + "ser"):
                x, y = (s.find(C + "xVal"), s.find(C + "yVal")) if name in DOTS else (s.find(C + "cat"), s.find(C + "val"))
                nm = points(s.find(C + "tx")) if s.find(f"{C}tx/{C}strRef") is not None else [s.findtext(f"{C}tx/{C}v")]
                ser.append({"el": s, "name": (nm or [""])[0] or "", "cats": points(x), "vals": points(y), "x": x, "y": y, "size": points(s.find(C + "bubbleSize"))})
            out["plots"].append({"kind": name, "el": k, "dir": _val(k, "barDir", "col"), "group": _val(k, "grouping", "clustered"), "ser": ser})
    return out


def data(root) -> dict | None:
    """What the grid of the page shows: {cats, series: [{name, vals}], xy}. None: a chart whose numbers cannot be changed here."""
    r = read(root)
    ser = [s for p in r["plots"] for s in p["ser"]]
    if not ser or any(p["kind"] in ("bubbleChart", "stockChart", "surfaceChart") for p in r["plots"]) or ser[0]["el"].find(f".//{C}multiLvlStrRef") is not None:
        return None
    n = max(max(len(s["vals"]) for s in ser), len(ser[0]["cats"]))
    pad = lambda q: [*q, *[None] * (n - len(q))]      # noqa: E731
    xy = any(p["kind"] in DOTS for p in r["plots"])
    if xy and any(s["cats"] != ser[0]["cats"] for s in ser):
        return None
    return {"cats": pad(ser[0]["cats"]) or [None] * n, "series": [{"name": s["name"], "vals": pad(s["vals"])} for s in ser], "xy": xy}


# ------------------------------------------------------------------ drawing

def _ticks(lo: float, hi: float, k: int = 5) -> list[float]:
    if hi <= lo:
        hi = lo + 1
    raw = (hi - lo) / k
    p = 10 ** math.floor(math.log10(raw))
    step = next(m * p for m in (1, 2, 5, 10) if m * p >= raw * .999)
    a, b = math.floor(lo / step + 1e-9) * step, math.ceil(hi / step - 1e-9) * step
    return [round(a + i * step, 10) for i in range(int(round((b - a) / step)) + 1)]


def _show(v, code: str | None = None) -> str:
    if v is None:
        return ""
    parts = (code or "").split(";")
    c = parts[1] if v < 0 and len(parts) > 1 and parts[1] else parts[0]
    v = abs(v) if c is not parts[0] else v
    bare = re.sub(r'"[^"]*"|\\.', "", c)                    # what is quoted is only written, a bare % counts
    pct = "%" in bare
    v = v * 100 if pct else v
    m = re.search(r"[0#]\.([0#]+)", bare)
    d = len(m[1]) if m else 0 if re.search(r"[0#]", bare) else None
    s = f"{v:,.{d}f}" if d is not None and "," in bare else f"{v:.{d}f}" if d is not None else f"{round(v, 6):g}" if abs(v) < 1e6 else f"{v:,.0f}"
    lit = re.sub(r"\[[^\]]*\]|_.|\*.", "", c)
    m = re.match(r"^(.*?)[0#][0#,.]*(.*)$", lit)
    say = lambda t: re.sub(r'"([^"]*)"|\\(.)', lambda q: q[1] or q[2] or "", t)      # noqa: E731
    return say(m[1]) + s + say(m[2]) if m else s


def svg(root, w: float, h: float, th) -> str | None:
    """The chart as it stands in the file. None: a kind that is not drawn."""
    from . import slides_draw as D
    r = read(root)
    if not r["plots"] or any(p["kind"] not in DRAWN for p in r["plots"]) or w < 20 or h < 20:
        return None

    def look(el, size=10.0, bold=False):
        """(px, colour, css) of the words of a part of the chart."""
        d = {"sz": size * 100, "latin": "+mn-lt", "ea": "+mn-ea", "c": (89, 89, 89, 1.0), "b": bold}
        for base in (root.find(C + "txPr"), el):
            for q in base.iter(A + "defRPr", A + "rPr") if base is not None else []:
                D._rpr(q, d, th)
                break
        px = d["sz"] / 75
        return px, D.css(d["c"]), f'font-size:{D.f(px)}px;font-family:{D.stack(th.font(d["latin"]), th.font(d["ea"]))}' + (";font-weight:700" if d.get("b") else "")

    def color(el, i, line=False):
        pr = el.find(C + "spPr") if el is not None else None
        if pr is not None:
            box = pr.find(A + "ln") if line else pr
            q = D.fill_el(box)
            if q is not None and q.tag == A + "solidFill":
                return D.css(th.color(q))
            if q is not None and q.tag == A + "gradFill":
                return D.css(th.color(q.find(f"{A}gsLst/{A}gs")) or (0, 0, 0, 1))
            if q is not None and q.tag == A + "noFill":
                return None
        s = th.scheme(f"accent{i % 6 + 1}")
        k = 1 if i < 6 else .6
        return D.css((*(round(int(s[q:q + 2], 16) * k) for q in (0, 2, 4)), 1.0))

    out = []

    def say(x, y, t, lk, anchor="middle", extra=""):
        out.append(f'<text x="{D.f(x)}" y="{D.f(y)}" text-anchor="{anchor}" fill="{lk[1]}" style="{lk[2]}"{extra}>{D.esc(t)}</text>')

    def wide(t, px):
        return sum(px if ord(c) > 0x2E80 else px * .55 for c in str(t))

    bg = color(root, 0) if root.find(C + "spPr") is not None else None
    if bg:
        out.append(f'<rect width="{D.f(w)}" height="{D.f(h)}" fill="{bg}"/>')
    area, series = r["area"], [s for p in r["plots"] for s in p["ser"]]
    k = 0
    for p in r["plots"]:
        for s in p["ser"]:
            s["i"] = int(_val(s["el"], "idx", k) or k)
            k += 1
    x0, y0, x1, y1 = 6.0, 6.0, w - 6.0, h - 6.0
    title = root.find(f"{C}chart/{C}title")
    if title is not None and (r["title"] or len(series) == 1 and not _on(root, "chart/autoTitleDeleted")):
        lk = look(title, 14)
        say(w / 2, y0 + lk[0], r["title"] or series[0]["name"], lk)
        y0 += lk[0] * 1.5
    pie = r["plots"][0]["kind"] in PIES
    vary = pie or (len(series) == 1 and _on(r["plots"][0]["el"], "varyColors"))
    points_ = {int(_val(d, "idx", 0)): d for d in series[0]["el"].iterfind(C + "dPt")} if series else {}
    leg = root.find(f"{C}chart/{C}legend")
    if leg is not None:
        lk = look(leg, 10)
        names = [(str(c if c is not None else j + 1), color(points_.get(j), j) if j in points_ else color(None, j)) for j, c in enumerate(series[0]["cats"] or series[0]["vals"])] if vary else \
            [(s["name"], color(s["el"], s["i"], p["kind"] in LINES) or color(s["el"], s["i"])) for p in r["plots"] for s in p["ser"]]
        gone = {int(_val(e, "idx", 0)) for e in leg.iterfind(C + "legendEntry") if _on(e, "delete")}
        names = [q for j, q in enumerate(names) if j not in gone]
        if r["legend"] in ("t", "b"):
            tot = sum(wide(n_, lk[0]) + lk[0] * 2 for n_, _ in names)
            rows, x = max(1, math.ceil(tot / max(1, x1 - x0))), 0.0
            x, y = max(x0, (w - tot) / 2), (y0 + lk[0]) if r["legend"] == "t" else y1 - (rows - 1) * lk[0] * 1.4 - 2
            top = y
            for n_, c in names:
                e = wide(n_, lk[0]) + lk[0] * 2
                if x + e > x1 + 2 and x > x0:
                    x, y = x0, y + lk[0] * 1.4
                out.append(f'<rect x="{D.f(x)}" y="{D.f(y - lk[0] * .7)}" width="{D.f(lk[0] * .7)}" height="{D.f(lk[0] * .7)}" fill="{c or "none"}"/>')
                say(x + lk[0], y, n_, lk, "start")
                x += e
            if r["legend"] == "t":
                y0 = y + lk[0] * .8
            else:
                y1 = top - lk[0] * 1.3
        else:
            lw = min(w * .4, max((wide(n_, lk[0]) for n_, _ in names), default=0) + lk[0] * 2)
            y = (y0 + y1) / 2 - len(names) * lk[0] * .75 + lk[0]
            lx = x0 if r["legend"] == "l" else x1 - lw
            for n_, c in names:
                out.append(f'<rect x="{D.f(lx)}" y="{D.f(y - lk[0] * .75)}" width="{D.f(lk[0] * .7)}" height="{D.f(lk[0] * .7)}" fill="{c or "none"}"/>')
                say(lx + lk[0], y, n_, lk, "start")
                y += lk[0] * 1.5
            x0, x1 = (x0 + lw + 4, x1) if r["legend"] == "l" else (x0, x1 - lw - 4)
    man = area.find(f"{C}layout/{C}manualLayout")
    fixed = None
    if man is not None and _val(man, "w") and _val(man, "h"):
        fixed = [float(_val(man, q, 0)) for q in "xywh"]
        fixed = (fixed[0] * w, fixed[1] * h, (fixed[0] + fixed[2]) * w, (fixed[1] + fixed[3]) * h)

    def labels(s, p):
        """point -> (what its label says, its look, where, format, words somebody typed) or None."""
        d = s["el"].find(C + "dLbls")
        d = d if d is not None else p["el"].find(C + "dLbls")
        if d is None or _on(d, "delete"):
            return lambda j: None
        fc = s["y"].find(f".//{C}formatCode") if s["y"] is not None else None

        def one(e, up=None):
            on = [q for q in ("showSerName", "showCatName", "showVal", "showPercent") if _on(e, q)]
            code = e.find(C + "numFmt")
            code = code.get("formatCode") if code is not None and not (code.get("sourceLinked") in ("1", "true") and fc is not None) else up[3] if up and code is None else fc.text if fc is not None else None
            rich = "".join(t.text or "" for t in e.find(f"{C}tx/{C}rich").iter(A + "t")) if e.find(f"{C}tx/{C}rich") is not None else ""
            tx = e.find(C + "txPr") if e.find(C + "txPr") is not None else e.find(f"{C}tx/{C}rich")
            return on, look(tx, 10) if tx is not None or not up else up[1], _val(e, "dLblPos", up[2] if up else None), code, rich
        whole = one(d)
        own = {int(_val(e, "idx", 0)): None if _on(e, "delete") else one(e, whole) for e in d.iterfind(C + "dLbl")}
        got = lambda j: own[j] if j in own else whole      # noqa: E731
        return lambda j: q if (q := got(j)) and (q[0] or q[4]) else None

    def label(q, s, j, v, tot=None):
        bits = {"showSerName": s["name"], "showCatName": s["cats"][j] if j < len(s["cats"]) else "", "showVal": _show(v, q[3] if q[3] != "General" else None), "showPercent": f"{v / tot * 100:.0f}%" if tot else ""}
        return q[4] or " ".join(str(bits[o]) for o in q[0] if bits[o] not in ("", None))

    if pie:
        p, s = r["plots"][0], series[0]
        bx = fixed or (x0, y0, x1, y1)
        cx, cy, rad = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2, max(4, min(bx[2] - bx[0], bx[3] - bx[1]) / 2 - (0 if fixed else 4))
        hole = float(_val(p["el"], "holeSize", 50)) / 100 if p["kind"] == "doughnutChart" else 0
        rings = p["ser"] if hole else p["ser"][:1]
        for ri, s in enumerate(rings):
            vals = [max(0, v or 0) for v in s["vals"]]
            tot, a = sum(vals) or 1, float(_val(p["el"], "firstSliceAng", 0) or 0) - 90
            pts = {int(_val(d, "idx", 0)): d for d in s["el"].iterfind(C + "dPt")}
            r1 = rad * (hole + (1 - hole) * (ri + 1) / len(rings))
            r0 = rad * (hole + (1 - hole) * ri / len(rings)) if hole else 0
            qs = labels(s, p)
            for j, v in enumerate(vals):
                sw = min(359.99, v / tot * 360)
                if sw <= 0:
                    continue
                d = G._arc(cx, cy, r1, r1, a, sw) + (G._arc(cx, cy, r0, r0, a + sw, -sw, "L") if r0 else f"L{G.n(cx)} {G.n(cy)}") + "Z"
                c = color(pts.get(j), j) if j in pts else color(None, j)
                out.append(f'<path d="{d}" fill="{c or "none"}" stroke="#fff" stroke-width="{1.2 if len(vals) > 1 else 0}"/>')
                if (q := qs(j)) and (t := label(q, s, j, v, tot)):
                    m, rr = math.radians(a + sw / 2), (r0 + r1) / 2 if r0 else rad * (1.12 if q[2] == "outEnd" else .62)
                    say(cx + rr * math.cos(m), cy + rr * math.sin(m) + q[1][0] * .35, t, q[1])
                a += sw
        return _wrap(w, h, out)

    if r["plots"][0]["kind"] == "radarChart":
        p, lk = r["plots"][0], look(next((e.find(C + "txPr") for e in area.iter(C + "catAx")), None), 10)
        names = [str(c or "") for c in series[0]["cats"]]
        k, vs = max(3, len(names), len(series[0]["vals"])), [v for s in series for v in s["vals"] if v is not None]
        ve = next(area.iter(C + "valAx"), None)
        ticks = _ticks(min([0, *vs]), float(_val(ve, "scaling/max") or max(vs, default=1)))
        cx, cy, rad = (x0 + x1) / 2, (y0 + y1) / 2 + lk[0] * .3, max(4, min(x1 - x0, y1 - y0) / 2 - lk[0] * 1.6)
        at = lambda j, v: (cx + rad * (v - ticks[0]) / (ticks[-1] - ticks[0]) * math.sin(2 * math.pi * j / k), cy - rad * (v - ticks[0]) / (ticks[-1] - ticks[0]) * math.cos(2 * math.pi * j / k))      # noqa: E731
        for t in ticks[1:]:
            out.append(f'<path d="{G.poly(*(at(j, t) for j in range(k)))}" fill="none" stroke="#D9D9D9" stroke-width=".8"/>')
        for j in range(k):
            x, y = at(j, ticks[-1])
            out.append(f'<path d="M{D.f(cx)} {D.f(cy)}L{D.f(x)} {D.f(y)}" stroke="#D9D9D9" stroke-width=".8"/>')
            if j < len(names):
                a = math.sin(2 * math.pi * j / k)
                say(x + 6 * a, y + (-5 if y < cy - 2 else lk[0] * 1.1 if y > cy + rad * .3 else lk[0] * .35), names[j], lk, "middle" if abs(a) < .05 else "start" if a > 0 else "end")
        for s in p["ser"]:
            fl = _val(p["el"], "radarStyle") == "filled"
            c = color(s["el"], s["i"], not fl) or color(s["el"], s["i"])
            pts = [at(j, v if v is not None else ticks[0]) for j, v in enumerate(s["vals"])]
            if pts:
                out.append(f'<path d="{G.poly(*pts)}" fill="{c if fl else "none"}" fill-opacity=".5" stroke="{c or "none"}" stroke-width="2.4"/>')
        return _wrap(w, h, out)

    # ---- charts with axes
    axes = [e for e in area if isinstance(e.tag, str) and e.tag in (C + "catAx", C + "dateAx", C + "valAx", C + "serAx")]
    by = {_val(e, "axId"): e for e in axes}
    flat = r["plots"][0]["dir"] == "bar" and r["plots"][0]["kind"] in BARS
    for p in r["plots"]:
        mine = [by.get(e.get("val")) for e in p["el"].iterfind(C + "axId")]
        vs = [e for e in mine if e is not None and e.tag == C + "valAx"]
        p["v"], p["c"] = vs[-1] if vs else None, next((e for e in mine if e is not None and e.tag != C + "valAx"), vs[0] if len(vs) > 1 else None)
    dots = r["plots"][0]["kind"] in DOTS
    cats = next((s["cats"] for s in series if s["cats"]), []) or list(range(1, max((len(s["vals"]) for s in series), default=0) + 1))
    nc = max(max((len(s["vals"]) for s in series), default=0), 0 if dots else len(cats), 1)
    first, vax = r["plots"][0]["v"], []
    for e in {id(p["v"]): p["v"] for p in r["plots"]}.values():
        mine = [p for p in r["plots"] if p["v"] is e]
        lo, hi, full = 0.0, 0.0, False
        for p in mine:
            stack = "tacked" in p["group"]
            full |= p["group"] == "percentStacked"
            for j in range(nc):
                vs = [s["vals"][j] or 0 for s in p["ser"] if j < len(s["vals"])]
                hi = max(hi, sum(v for v in vs if v > 0) if stack else max(vs, default=0))
                lo = min(lo, sum(v for v in vs if v < 0) if stack else min(vs, default=0))
            if p["kind"] in LINES + DOTS and p["ser"]:
                a = [v for s in p["ser"] for v in s["vals"] if v is not None]
                if a and len(mine) == 1 and min(a) > 0 and (max(a) - min(a)) < max(a) / 6:
                    lo = min(a) - (max(a) - min(a)) / 2
        if full:
            lo, hi = 0, 1
        mn, mx, unit = _val(e, "scaling/min"), _val(e, "scaling/max"), _val(e, "majorUnit")
        t = _ticks(float(mn) if mn else lo, float(mx) if mx else (hi * 1.04 if not full else hi) or 1, max(3, min(8, int((w if flat else h) / 45))))
        a, b = float(mn) if mn else t[0], float(mx) if mx else t[-1]
        if unit and float(unit) > 0 and (b - a) / float(unit) < 60:
            u = float(unit)
            b = b if mx else math.ceil(b / u - 1e-9) * u
            t = [a + u * j for j in range(int((b - a) / u + 1e-6) + 1)]
        t = [q for q in t if a - 1e-9 <= q <= b + 1e-9]
        vax.append({"el": e, "lo": a, "hi": b if b > a else a + 1, "t": t, "full": full, "off": e is None or _on(e, "delete"), "lk": look(e.find(C + "txPr") if e is not None else None, 10),
                    "right": e is not first and e is not None, "none": e is not None and _val(e, "tickLblPos") == "none", "code": (e.find(C + "numFmt").get("formatCode") if e is not None and e.find(C + "numFmt") is not None and e.find(C + "numFmt").get("formatCode") != "General" else "0%" if full else None)})
    ce = r["plots"][0]["c"]
    clk, coff = look(ce.find(C + "txPr") if ce is not None else None, 10), ce is None or _on(ce, "delete") or _val(ce, "tickLblPos") == "none"
    names = [str(c if c is not None else "") for c in cats]
    if dots:
        xs = [v for s in series for v in s["cats"] if isinstance(v, float)]
        xt = _ticks(min([*xs, 0]) if xs and min(xs) < max(xs) * .5 else min(xs, default=0), max(xs, default=1))
        mn, mx = _val(ce, "scaling/min"), _val(ce, "scaling/max")
        xlo, xhi = float(mn) if mn else xt[0], float(mx) if mx else xt[-1]
        xt = [q for q in xt if xlo <= q <= xhi]
    if fixed:
        x0, y0, x1, y1 = fixed
    else:
        if not coff:
            if flat:
                x0 += min(w * .4, max((wide(t, clk[0]) for t in names), default=0) + 8)
            else:
                y1 -= clk[0] * 1.5
        for v in vax:
            if v["off"] or v["none"]:
                continue
            m = max((wide(_show(q, v["code"]), v["lk"][0]) for q in v["t"]), default=0) + 8
            if flat:
                y1 -= v["lk"][0] * 1.5
            elif v["right"]:
                x1 -= m
            else:
                x0 += m
        y0 += 4
        if x1 - x0 < 10 or y1 - y0 < 10:
            return None
    W, H = x1 - x0, y1 - y0
    turn = not flat and ce is not None and _val(ce, "scaling/orientation") == "maxMin"
    upside = flat and ce is not None and _val(ce, "scaling/orientation") == "maxMin"
    for v in vax:
        fa = lambda q, v=v: min(1, max(0, (q - v["lo"]) / (v["hi"] - v["lo"])))      # noqa: E731
        v["at"] = (lambda q, fa=fa: x0 + W * fa(q)) if flat else (lambda q, fa=fa: y1 - H * fa(q))
        gl = v["el"].find(C + "majorGridlines") if v["el"] is not None else None
        gc = color(gl, 0, True) if gl is not None and gl.find(C + "spPr") is not None else "#D9D9D9" if gl is not None else None
        for q in v["t"]:
            z = v["at"](q)
            if gc and not v["right"]:
                out.append(f'<path d="M{D.f(z)} {D.f(y0)}V{D.f(y1)}" stroke="{gc}" stroke-width=".8"/>' if flat else f'<path d="M{D.f(x0)} {D.f(z)}H{D.f(x1)}" stroke="{gc}" stroke-width=".8"/>')
            if not v["off"] and not v["none"]:
                t = _show(q, v["code"])
                if flat:
                    say(z, y1 + v["lk"][0] * 1.2, t, v["lk"])
                else:
                    say(x1 + 5 if v["right"] else x0 - 5, z + v["lk"][0] * .35, t, v["lk"], "start" if v["right"] else "end")
    of = {id(v["el"]): v for v in vax}
    band = (H if flat else W) / nc
    pos = lambda j: (y0 + band * (j + .5) if upside else y1 - band * (j + .5)) if flat else (x1 - band * (j + .5) if turn else x0 + band * (j + .5))      # noqa: E731
    top, edgy = [], False
    bars = [p for p in r["plots"] if p["kind"] in BARS]
    for p in sorted(r["plots"], key=lambda p: (p["kind"] in LINES + DOTS, p["kind"] in BARS)):
        v = of[id(p["v"])]
        at, stack = v["at"], "tacked" in p["group"]
        zero = at(min(max(0, v["lo"]), v["hi"]))
        if p["kind"] in BARS:
            gap, over = float(_val(p["el"], "gapWidth", 150)) / 100, float(_val(p["el"], "overlap", 100 if stack else 0)) / 100
            m = 1 if stack else len(p["ser"])
            bw = band / (m - (m - 1) * over + gap) if len(bars) == 1 or stack else band / (m + gap)
            tot = bw * (m - (m - 1) * over)
            qs = [labels(s, p) for s in p["ser"]]
            for j in range(nc):
                up = down = 0.0
                whole = sum(abs(s["vals"][j] or 0) for s in p["ser"] if j < len(s["vals"])) or 1
                for n_, s in enumerate(p["ser"]):
                    val = s["vals"][j] if j < len(s["vals"]) else None
                    if val is None:
                        continue
                    z = val / whole if v["full"] else val
                    a = (up if z >= 0 else down) if stack else 0.0
                    b = a + z
                    if stack:
                        up, down = (b, down) if z >= 0 else (up, b)
                    q0, q1 = (at(a), at(b)) if stack else (zero, at(b))
                    k_ = n_ if not flat or upside else m - 1 - n_
                    e0 = pos(j) - tot / 2 + (0 if stack else k_ * bw * (1 - over))
                    pts = {int(_val(d, "idx", 0)): d for d in s["el"].iterfind(C + "dPt")}
                    c = color(pts[j], s["i"]) if j in pts and pts[j].find(C + "spPr") is not None else color(None, j) if vary else color(s["el"], s["i"])
                    bx = (min(q0, q1), e0, abs(q1 - q0), bw) if flat else (e0, min(q0, q1), bw, abs(q1 - q0))
                    out.append(f'<rect x="{D.f(bx[0])}" y="{D.f(bx[1])}" width="{D.f(bx[2])}" height="{D.f(bx[3])}" fill="{c or "none"}"/>')
                    if (q := qs[n_](j)) and (t := label(q, s, j, val)):
                        mid = stack or q[2] in ("ctr", "inBase", "inEnd")
                        if flat:
                            top.append(((q0 + q1) / 2 if mid else q1 + (4 if z >= 0 else -4), e0 + bw / 2 + q[1][0] * .35, t, q[1], "middle" if mid else "start" if z >= 0 else "end"))
                        else:
                            top.append((e0 + bw / 2, (q0 + q1) / 2 + q[1][0] * .35 if mid else q1 - 4 if z >= 0 else q1 + q[1][0], t, q[1], "middle"))
        else:
            base, sums = [0.0] * nc, [sum(abs(s["vals"][j] or 0) for s in p["ser"] if j < len(s["vals"])) or 1 for j in range(nc)]
            edge = p["kind"] in AREAS or p["v"] is not None and _val(p["v"], "crossBetween") == "midCat"
            edgy = edgy or edge and not bars
            px_ = (lambda j: x0 + W * j / max(1, nc - 1)) if edge and not dots else pos
            for s in p["ser"]:
                pts, low = [], []
                for j, val in enumerate(s["vals"]):
                    if val is None or dots and not (j < len(s["cats"]) and isinstance(s["cats"][j], float)):
                        pts.append(None)
                        continue
                    z = val / sums[j] if v["full"] else val
                    if stack:
                        low.append((px_(j), at(base[j])))
                        base[j] += z
                        z = base[j]
                    pts.append((x0 + W * (s["cats"][j] - xlo) / ((xhi - xlo) or 1) if dots else px_(j), at(z), val, j))
                runs, cur = [], []
                for q in [*pts, None]:
                    if q is None:
                        runs, cur = [*runs, cur] if cur else runs, []
                    else:
                        cur.append(q)
                if p["kind"] in AREAS:
                    c = color(s["el"], s["i"])
                    for q in runs:
                        back = list(reversed(low)) if stack else [(q[-1][0], zero), (q[0][0], zero)]
                        out.append(f'<path d="{G.poly(*[(a, b) for a, b, *_ in q], *back)}" fill="{c or "none"}" fill-opacity=".85"/>')
                    continue
                c = color(s["el"], s["i"], True)
                ln = s["el"].find(f"{C}spPr/{A}ln")
                lw = int(ln.get("w") or 28575) / 9525 if ln is not None else 3
                plain = p["kind"] in DOTS and (p["kind"] == "bubbleChart" or _val(p["el"], "scatterStyle") in ("lineMarker", "marker") and ln is not None and ln.find(A + "noFill") is not None)
                smooth = _on(s["el"], "smooth")
                if c and not plain:
                    for q in runs:
                        d = f"M{G.n(q[0][0])} {G.n(q[0][1])}"
                        for a, b in zip(q, q[1:], strict=False):
                            m = (a[0] + b[0]) / 2
                            d += f"C{G.n(m)} {G.n(a[1])} {G.n(m)} {G.n(b[1])} {G.n(b[0])} {G.n(b[1])}" if smooth else f"L{G.n(b[0])} {G.n(b[1])}"
                        dash = D.DASH.get(ln.find(A + "prstDash").get("val")) if ln is not None and ln.find(A + "prstDash") is not None else None
                        out.append(f'<path d="{d}" fill="none" stroke="{c}" stroke-width="{D.f(lw)}" stroke-linejoin="round"' + (f' stroke-dasharray="{" ".join(D.f(lw * z) for z in dash)}"' if dash else "") + "/>")
                mk = s["el"].find(C + "marker")
                sym = _val(mk, "symbol") if mk is not None else None
                dp = {int(_val(d, "idx", 0)): d for d in s["el"].iterfind(C + "dPt")}
                if sym != "none" and (sym or p["kind"] in DOTS or _on(p["el"], "marker")) or any(d.find(C + "marker") is not None for d in dp.values()):
                    mc = color(mk, s["i"]) if mk is not None and mk.find(C + "spPr") is not None else (color(s["el"], s["i"]) if p["kind"] == "bubbleChart" else c) or color(None, s["i"])
                    ring = color(mk, s["i"], True) if mk is not None and mk.find(f"{C}spPr/{A}ln") is not None else None
                    big = max((q for q in s["size"] if q), default=1)
                    for q in pts:
                        own = dp.get(q[3]) if q else None
                        om = own.find(C + "marker") if own is not None else None
                        if q and (_val(om, "symbol") if om is not None and _val(om, "symbol") else sym or "auto") != "none":
                            fill, edge = mc, ring
                            if own is not None and p["kind"] == "bubbleChart" and own.find(C + "spPr") is not None:
                                fill = color(own, s["i"])
                            elif om is not None and om.find(C + "spPr") is not None:
                                fill, edge = color(om, s["i"]), color(om, s["i"], True) if om.find(f"{C}spPr/{A}ln") is not None else None
                            rr = max(3, min(W, H) * .125 * math.sqrt(max(0, s["size"][q[3]] or 0) / big)) if p["kind"] == "bubbleChart" and q[3] < len(s["size"]) else float(_val(om, "size") or _val(mk, "size", 5) or 5) * .67
                            out.append(f'<circle cx="{D.f(q[0])}" cy="{D.f(q[1])}" r="{D.f(rr)}" fill="{fill or "none"}"' + (f' stroke="{edge}" stroke-width="2"' if edge else "") + (' fill-opacity=".75"' if p["kind"] == "bubbleChart" else "") + "/>")
                qs = labels(s, p)
                for z in pts:
                    if z and (q := qs(z[3])) and (t := label(q, s, z[3], z[2])):
                        side = q[2] or ("r" if p["kind"] in DOTS + LINES else "t")
                        x, y, an = {"b": (0, q[1][0] * 1.4, "middle"), "t": (0, -8, "middle"), "l": (-8, q[1][0] * .35, "end"), "ctr": (0, q[1][0] * .35, "middle")}.get(side, (8, q[1][0] * .35, "start"))
                        top.append((z[0] + x, z[1] + y, t, q[1], an))
    if ce is None or not coff or not _on(ce, "delete"):
        q = vax[0]["at"](min(max(0, vax[0]["lo"]), vax[0]["hi"]))
        c = color(ce, 0, True) if ce is not None and ce.find(f"{C}spPr/{A}ln") is not None else "#BFBFBF"
        if c:
            out.append(f'<path d="M{D.f(q)} {D.f(y0)}V{D.f(y1)}" stroke="{c}" stroke-width="1"/>' if flat else f'<path d="M{D.f(x0)} {D.f(q)}H{D.f(x1)}" stroke="{c}" stroke-width="1"/>')
    if not coff:
        if dots:
            for q in xt:
                say(x0 + W * (q - xlo) / ((xhi - xlo) or 1), y1 + clk[0] * 1.25, _show(q), clk)
        else:
            at_ = pos if not edgy else (lambda j: x0 + W * j / max(1, nc - 1))
            each = max(1, math.ceil(max((wide(t, clk[0]) for t in names), default=0) * .55 / band)) if not flat else max(1, math.ceil(clk[0] * 1.1 / band))
            each = max(each, int(_val(ce, "tickLblSkip", 1) or 1))
            for j, t in enumerate(names[:nc]):
                if j % each:
                    continue
                if flat:
                    say(x0 - 6, pos(j) + clk[0] * .35, t, clk, "end")
                elif wide(t, clk[0]) > band * each * .98 and len(t) > 3:      # two lines, as PowerPoint breaks them
                    k_ = t.rfind(" ", 0, len(t) // 2 + 3)
                    k_ = k_ if k_ > 0 else -(-len(t) // 2)
                    say(at_(j), y1 + clk[0] * 1.2, t[:k_].strip(), clk)
                    say(at_(j), y1 + clk[0] * 2.3, t[k_:].strip(), clk)
                else:
                    say(at_(j), y1 + clk[0] * 1.25, t, clk)
    for a, b, t, lk, an in top:
        say(a, b, t, lk, an)
    return _wrap(w, h, out)


def _wrap(w, h, out) -> str:
    return f'<svg class="g ch" viewBox="0 0 {G.n(w)} {G.n(h)}">{"".join(out)}</svg>'


# ------------------------------------------------------------------ other numbers

S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _letters(n: int) -> str:
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _span(f: str | None) -> tuple | None:
    """(sheet, column, first row, last row) of 'Sheet1'!$B$2:$B$5; None for anything that is not one column."""
    m = re.fullmatch(r"(?:'((?:[^']|'')+)'|([^'!(),]+))!\$?([A-Z]{1,3})\$?(\d+)(?::\$?([A-Z]{1,3})\$?(\d+))?", (f or "").strip())
    if not m or m[5] and m[5] != m[3]:
        return None
    col = 0
    for c in m[3]:
        col = col * 26 + ord(c) - 64
    return (m[1] or m[2]).replace("''", "'"), col, int(m[4]), int(m[6] or m[4])


def _name(sheet: str) -> str:
    return sheet if re.fullmatch(r"\w+", sheet) and not sheet[0].isdigit() else "'" + sheet.replace("'", "''") + "'"


def _fill_cache(el, vals: list, text: bool, sheet: str | None, col: int, r0: int) -> None:
    """The kept values of a reference, and the cells it points at."""
    from lxml import etree
    from .slides_steps import clean
    old = next((q for q in el if isinstance(q.tag, str)), None)
    code = old.findtext(f".//{C}formatCode") if old is not None else None
    if sheet is not None:
        kind, cache = ("strRef", "strCache") if text else ("numRef", "numCache")
        box = etree.Element(C + kind)
        etree.SubElement(box, C + "f").text = f"{_name(sheet)}!${_letters(col)}${r0}" + (f":${_letters(col)}${r0 + len(vals) - 1}" if len(vals) > 1 else "")
        c = etree.SubElement(box, C + cache)
    else:
        box = c = etree.Element(C + ("strLit" if text else "numLit"))
    if not text:
        etree.SubElement(c, C + "formatCode").text = code or "General"
    etree.SubElement(c, C + "ptCount", val=str(len(vals)))
    for i, v in enumerate(vals):
        if v is not None and v != "":
            etree.SubElement(etree.SubElement(c, C + "pt", idx=str(i)), C + "v").text = clean(v) if text else f"{v:.15g}"
    if old is not None:
        el.replace(old, box)
    else:
        el.insert(0, box)


def _cell(root, row: int, col: int, v) -> None:
    """One cell of a sheet's XML; its style stays."""
    from lxml import etree
    from .slides_steps import clean
    data, ref_ = root.find(S + "sheetData"), f"{_letters(col)}{row}"
    r = next((q for q in data if q.get("r") == str(row)), None)
    if r is None:
        r = etree.Element(S + "row", r=str(row))
        after = [q for q in data if int(q.get("r") or 0) < row]
        data.insert(len(after), r)
    c = next((q for q in r if q.get("r") == ref_), None)
    if c is None:
        c = etree.Element(S + "c", r=ref_)
        key = lambda q: (len(re.sub(r"\d", "", q.get("r") or "")), re.sub(r"\d", "", q.get("r") or ""))      # noqa: E731
        r.insert(sum(key(q) < key(c) for q in r), c)
    for q in list(c):
        c.remove(q)
    c.attrib.pop("t", None)
    r.attrib.pop("spans", None)
    if v is None or v == "":
        return
    if isinstance(v, str):
        c.set("t", "inlineStr")
        etree.SubElement(etree.SubElement(c, S + "is"), S + "t").text = clean(v)
    else:
        etree.SubElement(c, S + "v").text = f"{v:.15g}"


def _book(pack, part: str):
    """(name of the workbook part inside the chart, that workbook as a Pack, {sheet name: its part}) or None."""
    from .slides_zip import R, Pack
    t = next((t for k, t, x in pack.rels(part).values() if k == "package" and not x and pack.has(t) and t.endswith((".xlsx", ".xlsm"))), None)
    if not t:
        return None
    try:
        b = Pack(pack.read(t))
        main = b.to("", "officeDocument")
        rel = b.rels(main)
        return t, b, {e.get("name"): rel[e.get(R + "id")][1] for e in b.xml(main).iter(S + "sheet") if e.get(R + "id") in rel}
    except Exception:                                       # a workbook that cannot be read is left alone, the chart keeps its own numbers
        return None


def write(pack, part: str, cats: list, series: list) -> None:
    """The grid of the page into the chart and its workbook. Series are changed, added (they look like the last one) or taken away at the end."""
    import copy

    from . import EditError
    from .slides_steps import num
    root = pack.xml(part, True)
    if data(root) is None or not series or not cats:
        raise EditError("这个图表的数字在这里改不了 | The numbers of this chart cannot be changed here")
    n, r = min(len(cats), 2000), read(root)
    plots = r["plots"]
    xy = any(p["kind"] in DOTS for p in plots)
    value = lambda v: None if v is None or str(v).strip() == "" else num(str(v).replace(",", "").replace("，", ""), -1e300, 1e300)      # noqa: E731
    cats = [value(c) for c in cats[:n]] if xy else ["" if c is None else f"{c:g}" if isinstance(c, float) else str(c) for c in cats[:n]]
    rows = [{"name": str(q.get("name") or ""), "vals": [value(v) for v in [*(q.get("vals") or []), *[None] * n][:n]]} for q in series[:60]]
    ser = [s["el"] for p in plots for s in p["ser"]]
    numeric = not xy and r["plots"][0]["ser"][0]["x"] is not None and r["plots"][0]["ser"][0]["x"].find(f"{C}numRef") is not None
    if numeric:                                             # years as numbers, or dates: they stay numbers when they are
        try:
            cats = [value(c) for c in cats]
        except EditError:
            numeric = False
    while len(ser) > len(rows):
        ser.pop().getparent().remove(plots[-1]["ser"].pop()["el"])
        if not plots[-1]["ser"]:
            raise EditError("这种图要留住每一组的样子，最后一组删不掉 | This chart keeps at least one series of each kind")
    book, used = _book(pack, part), set()
    spans = [_span(ref(s.find(C + ("yVal" if s.find(C + "yVal") is not None else "val")))) for s in ser]
    while len(ser) < len(rows):
        new = copy.deepcopy(ser[-1])
        for tag in ("idx", "order"):
            new.find(C + tag).set("val", str(max(int(_val(s, tag, 0)) for s in ser) + 1))
        for x in [x for x in new if x.tag in (C + "dPt", C + "extLst")]:
            new.remove(x)
        pr = new.find(C + "spPr")
        for f in [f for f in pr.iter(A + "solidFill")] if pr is not None else []:      # a colour of its own
            f[:] = [f.makeelement(A + "schemeClr", {"val": f"accent{len(ser) % 6 + 1}"})]
        ser[-1].addnext(new)
        ser.append(new)
        spans.append((spans[-1][0], max(q[1] for q in spans if q) + 1, *spans[-1][2:]) if spans[-1] else None)
    cat_span = _span(ref(ser[0].find(C + ("xVal" if xy else "cat"))))
    cat_was = len(points(ser[0].find(C + ("xVal" if xy else "cat")))) if cat_span else 0
    trees, heads = {}, {}

    def sheet(name):
        if not book or name not in book[2]:
            return None
        return trees.setdefault(name, book[1].xml(book[2][name], True))

    def cells_(sp, vals, before: int):
        if sp and (t := sheet(sp[0])) is not None:
            for i, v in enumerate([*vals, *[None] * max(0, before - len(vals))]):
                _cell(t, sp[2] + i, sp[1], v)
            used.add((sp[0], sp[1], sp[2] + len(vals) - 1))
    for i, (s, q) in enumerate(zip(ser, rows, strict=True)):
        y, x, sp = s.find(C + ("yVal" if xy else "val")), s.find(C + ("xVal" if xy else "cat")), spans[i]
        was = len(points(y))
        if x is None and any(cats):
            x = root.makeelement(C + "cat", {})
            y.addprevious(x)
        if x is not None:
            _fill_cache(x, cats, not xy and not numeric, cat_span[0] if cat_span else None, *(cat_span[1:3] if cat_span else (0, 0)))
        _fill_cache(y, q["vals"], False, sp[0] if sp else None, *(sp[1:3] if sp else (0, 0)))
        cells_(sp, q["vals"], was)
        tx = s.find(C + "tx")
        t = _span(ref(tx)) if tx is not None else None
        if i >= len(r["plots"][0]["ser"]) and t and sp and t[1] != sp[1]:
            t = (sp[0], sp[1], sp[2] - 1, sp[2] - 1)
        if tx is None:
            tx = root.makeelement(C + "tx", {})
            s.find(C + "order").addnext(tx)
        if t:
            _fill_cache(tx, [q["name"]], True, *t[:3])
            cells_(t, [q["name"]], 1)
            heads[t[1], t[2]] = q["name"]
        else:
            for c in list(tx):
                tx.remove(c)
            tx.append(tx.makeelement(C + "v", {}))
            tx[0].text = q["name"]
        for z in [z for z in s.iter(C + "dPt") if int(_val(z, "idx", 0)) >= n] + [z for z in s.iter(C + "dLbl") if int(_val(z, "idx", 0)) >= n]:
            z.getparent().remove(z)
    cells_(cat_span, cats, cat_was)
    if book:
        _table_size(book[1], used, heads)
        pack.write(book[0], book[1].save())


def _table_size(b, used: set, heads: dict) -> None:
    """The named table around the numbers grows with them (never shrinks: a cell outside is only a cell). heads: {(column, row): words}; a
    table calls its columns by the words that stand above them, or Excel wants to repair the file."""
    if not used:
        return
    col, row = max(q[1] for q in used), max(q[2] for q in used)
    for name in [q for q in b.names() if re.fullmatch(r"xl/tables/[^/]+\.xml", q)]:
        t = b.xml(name)
        m = re.fullmatch(r"([A-Z]+)(\d+):([A-Z]+)(\d+)", t.get("ref") or "")
        if not m:
            continue
        first, last = (sum((ord(c) - 64) * 26 ** i for i, c in enumerate(reversed(q))) for q in (m[1], m[3]))
        if row > int(m[4]) or col > last:
            t = b.xml(name, True)
            new = f"{m[1]}{m[2]}:{_letters(max(col, last))}{max(row, int(m[4]))}"
            t.set("ref", new)
            if t.find(S + "autoFilter") is not None:
                t.find(S + "autoFilter").set("ref", new)
            cols = t.find(S + "tableColumns")
            for k in range(last + 1, col + 1) if cols is not None else ():
                ids = [int(c.get("id")) for c in cols]
                cols.append(cols.makeelement(S + "tableColumn", {"id": str(max(ids) + 1), "name": f"Column{k}"}))
                cols.set("count", str(len(cols)))
        for k, c in enumerate(t.find(S + "tableColumns") if t.find(S + "tableColumns") is not None else ()):
            if (q := heads.get((first + k, int(m[2])))) and q != c.get("name"):
                b.xml(name, True)
                c.set("name", q)
