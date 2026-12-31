"""Outlines of drawn shapes as SVG paths, in points of the screen. preset() knows the shapes people use; custom() reads a free form."""
from __future__ import annotations

import math

from .slides_zip import A

# what a shape is worth when the file says nothing (adjust handles, in 1/100000)
ADJ = {"roundRect": [16667], "round1Rect": [16667], "round2SameRect": [16667, 0], "round2DiagRect": [16667, 0], "snip1Rect": [16667], "snip2SameRect": [16667, 0],
       "snip2DiagRect": [0, 16667], "snipRoundRect": [16667, 16667], "triangle": [50000], "parallelogram": [25000], "trapezoid": [25000], "hexagon": [25000, 115470],
       "octagon": [29289], "homePlate": [50000], "chevron": [50000], "rightArrow": [50000, 50000], "leftArrow": [50000, 50000], "upArrow": [50000, 50000],
       "downArrow": [50000, 50000], "leftRightArrow": [50000, 50000], "upDownArrow": [50000, 50000], "notchedRightArrow": [50000, 50000], "stripedRightArrow": [50000, 50000],
       "plus": [25000], "donut": [25000], "noSmoking": [18750], "blockArc": [10800000, 0, 25000], "pie": [0, 16200000], "arc": [16200000, 0], "chord": [2700000, 16200000],
       "can": [25000], "cube": [25000], "foldedCorner": [16667], "frame": [12500], "halfFrame": [33333, 33333], "corner": [50000, 50000], "bevel": [12500], "plaque": [16667],
       "star4": [12500], "star5": [19098], "star6": [28868], "star8": [37500], "star10": [42533], "star12": [37500], "star16": [37500], "star24": [37500], "star32": [37500],
       "wedgeRectCallout": [-20833, 62500], "wedgeRoundRectCallout": [-20833, 62500, 16667], "wedgeEllipseCallout": [-20833, 62500], "leftBrace": [8333, 50000],
       "rightBrace": [8333, 50000], "leftBracket": [8333], "rightBracket": [8333], "bracePair": [8333], "bracketPair": [16667], "bentConnector3": [50000],
       "curvedConnector3": [50000], "bentConnector4": [50000, 50000], "mathPlus": [23520], "mathMinus": [23520], "mathMultiply": [23520], "mathEqual": [23520, 11760],
       "bentUpArrow": [25000, 25000, 25000], "teardrop": [100000], "pentagon": [105146, 110557], "quadArrow": [22500, 22500, 22500], "rightArrowCallout": [25000, 25000, 25000, 64977],
       "downArrowCallout": [25000, 25000, 25000, 64977], "diagStripe": [50000], "wave": [12500, 0], "borderCallout1": [18750, -8333, 112500, -38333]}
LINES = {"line", "straightConnector1", "bentConnector2", "bentConnector3", "bentConnector4", "bentConnector5", "curvedConnector2", "curvedConnector3", "curvedConnector4", "lineInv"}
OPEN = LINES | {"leftBrace", "rightBrace", "leftBracket", "rightBracket", "arc"}


def n(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".") if v % 1 else str(int(v))


def poly(*pts) -> str:
    return "M" + "L".join(f"{n(x)} {n(y)}" for x, y in pts) + "Z"


def _arc(cx, cy, rx, ry, a0, sweep, first="M") -> str:
    """Part of an ellipse; angles in degrees, clockwise from three o'clock."""
    p = lambda a: (cx + rx * math.cos(math.radians(a)), cy + ry * math.sin(math.radians(a)))      # noqa: E731
    x, y = p(a0)
    out = f"{first}{n(x)} {n(y)}"
    k = max(1, math.ceil(abs(sweep) / 170))
    for i in range(1, k + 1):
        x, y = p(a0 + sweep * i / k)
        out += f"A{n(rx)} {n(ry)} 0 0 {int(sweep > 0)} {n(x)} {n(y)}"
    return out


def ellipse(x, y, w, h) -> str:
    return _arc(x + w / 2, y + h / 2, w / 2, h / 2, 180, 359.99) + "Z"


def _corners(w, h, r, cut=False) -> str:
    """A box with its own corner radius: top left, top right, bottom right, bottom left."""
    a, b, c, d = (max(0.0, min(q, min(w, h) / 2)) for q in r)
    turn = (lambda q, x, y: f"L{n(x)} {n(y)}") if cut else (lambda q, x, y: f"A{n(q)} {n(q)} 0 0 1 {n(x)} {n(y)}" if q else "")
    return f"M{n(a)} 0L{n(w - b)} 0" + turn(b, w, b) + f"L{n(w)} {n(h - c)}" + turn(c, w - c, h) + f"L{n(d)} {n(h)}" + turn(d, 0, h - d) + f"L0 {n(a)}" + turn(a, a, 0) + "Z"


def _star(w, h, k, inner) -> str:
    pts = []
    for i in range(k * 2):
        r = 1 if i % 2 == 0 else inner * 2
        t = math.pi * i / k - math.pi / 2
        pts.append((w / 2 + w / 2 * r * math.cos(t), h / 2 + h / 2 * r * math.sin(t)))
    return poly(*pts)


def preset(name: str, w: float, h: float, adj: dict | None = None) -> list[tuple[str, bool]]:
    """[(path, filled)]. A shape that is not known is drawn as its box."""
    d = ADJ.get(name, [])
    q = [(adj or {}).get(f"adj{i + 1}", (adj or {}).get("adj") if i == 0 else None) for i in range(max(8, len(d)))]
    raw = [v if v is not None else d[i] if i < len(d) else 0 for i, v in enumerate(q)]
    a = [v / 100000 for v in raw]
    s = min(w, h)
    F = lambda p, f=True: [(p, f)]      # noqa: E731
    if name.startswith("flowChart"):
        k = name[9:]
        if k in ("Decision",):
            name = "diamond"
        elif k in ("Connector",):
            name = "ellipse"
        elif k in ("Terminator",):
            return F(_corners(w, h, [s / 2] * 4))
        elif k in ("AlternateProcess",):
            return F(_corners(w, h, [s / 6] * 4))
        elif k in ("InputOutput",):
            return F(poly((w / 5, 0), (w, 0), (w * .8, h), (0, h)))
        elif k == "Extract":
            return F(poly((w / 2, 0), (w, h), (0, h)))
        elif k == "Merge":
            return F(poly((0, 0), (w, 0), (w / 2, h)))
        elif k == "Preparation":
            return F(poly((w / 5, 0), (w * .8, 0), (w, h / 2), (w * .8, h), (w / 5, h), (0, h / 2)))
        elif k == "ManualOperation":
            return F(poly((0, 0), (w, 0), (w * .8, h), (w * .2, h)))
        elif k == "ManualInput":
            return F(poly((0, h / 5), (w, 0), (w, h), (0, h)))
        elif k == "OffpageConnector":
            return F(poly((0, 0), (w, 0), (w, h * .8), (w / 2, h), (0, h * .8)))
        elif k == "Document":
            return F(f"M0 0L{n(w)} 0L{n(w)} {n(h * .8)}C{n(w / 2)} {n(h * .8)} {n(w / 2)} {n(h * 1.1)} 0 {n(h * .93)}Z")
        elif k == "PredefinedProcess":
            return [(poly((0, 0), (w, 0), (w, h), (0, h)), True), (f"M{n(w / 8)} 0V{n(h)}M{n(w * 7 / 8)} 0V{n(h)}", False)]
        elif k == "MagneticDisk":
            name, a = "can", [min(.33, h / 6 / s if s else 0)]
        elif k == "Delay":
            return F(f"M0 0L{n(w / 2)} 0" + _arc(w / 2, h / 2, w / 2, h / 2, -90, 180, "L") + f"L0 {n(h)}Z")
    if name == "ellipse":
        return F(ellipse(0, 0, w, h))
    if name == "roundRect":
        return F(_corners(w, h, [s * min(.5, a[0])] * 4))
    if name == "round1Rect":
        return F(_corners(w, h, [0, s * min(.5, a[0]), 0, 0]))
    if name in ("round2SameRect", "snip2SameRect"):
        return F(_corners(w, h, [s * a[0], s * a[0], s * a[1], s * a[1]], name[0] == "s"))
    if name in ("round2DiagRect", "snip2DiagRect"):
        return F(_corners(w, h, [s * a[0], s * a[1], s * a[0], s * a[1]], name[0] == "s"))
    if name == "snip1Rect":
        return F(_corners(w, h, [0, s * min(.5, a[0]), 0, 0], True))
    if name == "triangle":
        return F(poly((w * a[0], 0), (w, h), (0, h)))
    if name == "rtTriangle":
        return F(poly((0, 0), (w, h), (0, h)))
    if name == "diamond":
        return F(poly((w / 2, 0), (w, h / 2), (w / 2, h), (0, h / 2)))
    if name == "parallelogram":
        x = min(w, s * a[0])
        return F(poly((x, 0), (w, 0), (w - x, h), (0, h)))
    if name in ("trapezoid", "nonIsoscelesTrapezoid"):
        x = min(w / 2, s * a[0])
        return F(poly((x, 0), (w - x, 0), (w, h), (0, h)))
    if name == "pentagon":
        t = [math.pi * 2 * i / 5 - math.pi / 2 for i in range(5)]
        xs, ys = [math.cos(v) for v in t], [math.sin(v) for v in t]
        return F(poly(*(((x - min(xs)) / (max(xs) - min(xs)) * w, (y - min(ys)) / (max(ys) - min(ys)) * h) for x, y in zip(xs, ys, strict=True))))
    if name == "hexagon":
        x = min(w / 2, s * a[0])
        return F(poly((x, 0), (w - x, 0), (w, h / 2), (w - x, h), (x, h), (0, h / 2)))
    if name == "octagon":
        return F(_corners(w, h, [s * a[0]] * 4, True))
    if name == "homePlate":
        x = min(w, s * a[0])
        return F(poly((0, 0), (w - x, 0), (w, h / 2), (w - x, h), (0, h)))
    if name == "chevron":
        x = min(w, s * a[0])
        return F(poly((0, 0), (w - x, 0), (w, h / 2), (w - x, h), (0, h), (x, h / 2)))
    if name in ("rightArrow", "leftArrow", "upArrow", "downArrow", "notchedRightArrow", "stripedRightArrow"):
        up = name in ("upArrow", "downArrow")
        W, H = (h, w) if up else (w, h)
        t, x = H * min(1, a[0]) / 2, min(W, s * a[1])
        tail = [(t * x / (H / 2) if H else 0, H / 2)] if name[0] == "n" else []
        pts = [(0, H / 2 - t), (W - x, H / 2 - t), (W - x, 0), (W, H / 2), (W - x, H), (W - x, H / 2 + t), (0, H / 2 + t), *tail]
        if name in ("leftArrow", "upArrow"):
            pts = [(W - x_, y) for x_, y in pts]
        return F(poly(*([(y, x_) for x_, y in pts] if up else pts)))
    if name in ("leftRightArrow", "upDownArrow"):
        up = name[0] == "u"
        W, H = (h, w) if up else (w, h)
        t, x = H * min(1, a[0]) / 2, min(W / 2, s * a[1])
        pts = [(0, H / 2), (x, 0), (x, H / 2 - t), (W - x, H / 2 - t), (W - x, 0), (W, H / 2), (W - x, H), (W - x, H / 2 + t), (x, H / 2 + t), (x, H)]
        return F(poly(*([(y, x_) for x_, y in pts] if up else pts)))
    if name == "bentUpArrow":
        t, k, v = s * a[0], s * a[1], s * a[2]
        return F(poly((w - k * 2, v), (w - k, 0), (w, v), (w - k + t / 2, v), (w - k + t / 2, h), (0, h), (0, h - t), (w - k - t / 2, h - t), (w - k - t / 2, v)))
    if name in ("rightArrowCallout", "downArrowCallout"):
        up = name[0] == "d"
        W, H = (h, w) if up else (w, h)
        t, k, v, b = s * a[0] / 2, s * a[1], s * a[2], W * a[3]
        pts = [(0, 0), (b, 0), (b, H / 2 - t), (W - v, H / 2 - t), (W - v, H / 2 - k), (W, H / 2), (W - v, H / 2 + k), (W - v, H / 2 + t), (b, H / 2 + t), (b, H), (0, H)]
        return F(poly(*([(y, x_) for x_, y in pts] if up else pts)))
    if name in ("plus", "mathPlus"):
        if name == "plus":
            x = s * min(.5, a[0])
            return F(poly((x, 0), (w - x, 0), (w - x, x), (w, x), (w, h - x), (w - x, h - x), (w - x, h), (x, h), (x, h - x), (0, h - x), (0, x), (x, x)))
        t, x0, y0 = s * a[0] / 2, w * .1325, h * .1325
        cx, cy = w / 2, h / 2
        return F(poly((x0, cy - t), (cx - t, cy - t), (cx - t, y0), (cx + t, y0), (cx + t, cy - t), (w - x0, cy - t), (w - x0, cy + t), (cx + t, cy + t), (cx + t, h - y0), (cx - t, h - y0), (cx - t, cy + t), (x0, cy + t)))
    if name == "mathMinus":
        t, x0 = h * a[0] / 2, w * .1325
        return F(poly((x0, h / 2 - t), (w - x0, h / 2 - t), (w - x0, h / 2 + t), (x0, h / 2 + t)))
    if name == "mathEqual":
        t, g, x0 = h * a[0], h * a[1] / 2, w * .1325
        return F(poly((x0, h / 2 - g - t), (w - x0, h / 2 - g - t), (w - x0, h / 2 - g), (x0, h / 2 - g)) + poly((x0, h / 2 + g), (w - x0, h / 2 + g), (w - x0, h / 2 + g + t), (x0, h / 2 + g + t)))
    if name == "donut":
        t = s * min(.5, a[0])
        return F(ellipse(0, 0, w, h) + ellipse(t, t, w - 2 * t, h - 2 * t))
    if name in ("pie", "arc", "chord", "blockArc"):
        g = [v / 60000 for v in raw]
        sweep = (g[1] - g[0]) % 360 or 360
        if name == "blockArc":
            t = s * min(.5, a[2])
            inner = _arc(w / 2, h / 2, w / 2 - t, h / 2 - t, g[0] + sweep, -min(sweep, 359.9), "L")
            return F(_arc(w / 2, h / 2, w / 2, h / 2, g[0], min(sweep, 359.9)) + inner + "Z")
        p = _arc(w / 2, h / 2, w / 2, h / 2, g[0], min(sweep, 359.99))
        return [(p, False)] if name == "arc" else F(p + ("Z" if name == "chord" else f"L{n(w / 2)} {n(h / 2)}Z"))
    if name == "can":
        y = min(h / 2, s * a[0] / 2)
        return [(f"M0 {n(y)}A{n(w / 2)} {n(y)} 0 0 1 {n(w)} {n(y)}L{n(w)} {n(h - y)}A{n(w / 2)} {n(y)} 0 0 1 0 {n(h - y)}Z", True), (f"M0 {n(y)}A{n(w / 2)} {n(y)} 0 0 0 {n(w)} {n(y)}", False)]
    if name == "cube":
        y = s * a[0]
        return [(poly((0, y), (y, 0), (w, 0), (w, h - y), (w - y, h), (0, h)), True), (f"M0 {n(y)}L{n(w - y)} {n(y)}L{n(w - y)} {n(h)}M{n(w - y)} {n(y)}L{n(w)} 0", False)]
    if name == "foldedCorner":
        y = s * a[0]
        return [(poly((0, 0), (w, 0), (w, h - y), (w - y, h), (0, h)), True), (f"M{n(w - y)} {n(h)}L{n(w - y * .8)} {n(h - y * .8)}L{n(w)} {n(h - y)}", False)]
    if name in ("frame", "bevel"):
        t = s * a[0]
        box = poly((0, 0), (w, 0), (w, h), (0, h))
        hole = poly((t, t), (t, h - t), (w - t, h - t), (w - t, t))
        return F(box + hole) if name == "frame" else [(box, True), (hole + f"M0 0L{n(t)} {n(t)}M{n(w)} 0L{n(w - t)} {n(t)}M0 {n(h)}L{n(t)} {n(h - t)}M{n(w)} {n(h)}L{n(w - t)} {n(h - t)}", False)]
    if name == "halfFrame":
        x, y = s * a[1], s * a[0]
        return F(poly((0, 0), (w, 0), (w - y * w / h if h else w, y), (x, y), (x, h - x * h / w if w else h), (0, h)))
    if name == "corner":
        x, y = s * a[1], s * a[0]
        return F(poly((0, 0), (x, 0), (x, h - y), (w, h - y), (w, h), (0, h)))
    if name == "diagStripe":
        return F(poly((0, h * a[0]), (w * a[0], 0), (w, 0), (0, h)))
    if name == "plaque":
        r = s * a[0]
        return F(f"M{n(r)} 0L{n(w - r)} 0A{n(r)} {n(r)} 0 0 0 {n(w)} {n(r)}L{n(w)} {n(h - r)}A{n(r)} {n(r)} 0 0 0 {n(w - r)} {n(h)}L{n(r)} {n(h)}A{n(r)} {n(r)} 0 0 0 0 {n(h - r)}L0 {n(r)}A{n(r)} {n(r)} 0 0 0 {n(r)} 0Z")
    if name == "teardrop":
        return F(_arc(w / 2, h / 2, w / 2, h / 2, 0, 270) + f"L{n(w / 2 + w / 2 * a[0])} {n(h / 2 - h / 2 * a[0])}Z")
    if name == "heart":
        return F(f"M{n(w / 2)} {n(h / 4)}C{n(w * .71)} {n(-h * .33)} {n(w * 1.52)} {n(h / 4)} {n(w / 2)} {n(h)}C{n(-w * .52)} {n(h / 4)} {n(w * .29)} {n(-h * .33)} {n(w / 2)} {n(h / 4)}Z")
    if name == "cloud":
        pts = [(.1, .52, .16), (.2, .27, .2), (.42, .17, .2), (.64, .17, .19), (.83, .3, .19), (.88, .56, .17), (.73, .76, .2), (.5, .8, .2), (.27, .77, .19)]
        return F("".join(ellipse((x - r) * w, (y - r) * h, 2 * r * w, 2 * r * h) for x, y, r in pts) + ellipse(w * .15, h * .2, w * .7, h * .6))
    if name.startswith("star") and name[4:].isdigit():
        k = int(name[4:])
        return F(_star(w, h, k, a[0]))
    if name == "lightningBolt":
        return F(poly(*((x * w / 21600, y * h / 21600) for x, y in ((8472, 0), (12860, 6080), (11050, 6797), (16577, 12007), (14767, 12877), (21600, 21600), (10012, 14915), (12222, 13987), (5022, 9705), (7602, 8382), (0, 3890)))))
    if name in ("wedgeRectCallout", "wedgeRoundRectCallout", "wedgeEllipseCallout"):
        x, y = w / 2 + w * a[0], h / 2 + h * a[1]
        if name == "wedgeEllipseCallout":
            t = math.degrees(math.atan2((y - h / 2) * w, (x - w / 2) * h))
            return F(_arc(w / 2, h / 2, w / 2, h / 2, t + 11, 338) + f"L{n(x)} {n(y)}Z")
        r = s * a[2] if name[5] == "R" and name[6] == "o" else 0
        box = _corners(w, h, [r] * 4)
        if abs((y - h / 2) * w) > abs((x - w / 2) * h):
            e, u = (0 if y < 0 else h), (w * 7 / 24 if x < w / 2 else w * 17 / 24)
            tip = poly((u - w / 8, e), (x, y), (u + w / 8, e)) if y < 0 or y > h else ""
        else:
            e, u = (0 if x < 0 else w), (h * 7 / 24 if y < h / 2 else h * 17 / 24)
            tip = poly((e, u - h / 8), (x, y), (e, u + h / 8)) if x < 0 or x > w else ""
        return F(box + tip)
    if name in ("leftBrace", "rightBrace", "bracePair", "leftBracket", "rightBracket", "bracketPair"):
        r = s * a[0]
        half = name.startswith("brace") or name.endswith("Pair")
        W = r * 2 if half else w
        mid = h * (a[1] if not half and "Brace" in name else .5)
        if "race" in name:
            left = f"M{n(W)} 0A{n(W / 2)} {n(r)} 0 0 0 {n(W / 2)} {n(r)}L{n(W / 2)} {n(mid - r)}A{n(W / 2)} {n(r)} 0 0 1 0 {n(mid)}A{n(W / 2)} {n(r)} 0 0 1 {n(W / 2)} {n(mid + r)}L{n(W / 2)} {n(h - r)}A{n(W / 2)} {n(r)} 0 0 0 {n(W)} {n(h)}"
            right = f"M{n(w - W)} 0A{n(W / 2)} {n(r)} 0 0 1 {n(w - W / 2)} {n(r)}L{n(w - W / 2)} {n(mid - r)}A{n(W / 2)} {n(r)} 0 0 0 {n(w)} {n(mid)}A{n(W / 2)} {n(r)} 0 0 0 {n(w - W / 2)} {n(mid + r)}L{n(w - W / 2)} {n(h - r)}A{n(W / 2)} {n(r)} 0 0 1 {n(w - W)} {n(h)}"
        else:
            W = r if half else w
            left = f"M{n(W)} 0A{n(W)} {n(r)} 0 0 0 0 {n(r)}L0 {n(h - r)}A{n(W)} {n(r)} 0 0 0 {n(W)} {n(h)}"
            right = f"M{n(w - W)} 0A{n(W)} {n(r)} 0 0 1 {n(w)} {n(r)}L{n(w)} {n(h - r)}A{n(W)} {n(r)} 0 0 1 {n(w - W)} {n(h)}"
        return [(p, False) for p in ([left, right] if half else [left] if name[0] == "l" else [right])]
    if name in LINES:
        if name == "bentConnector2":
            return F(f"M0 0L{n(w)} 0L{n(w)} {n(h)}", False)
        if name in ("bentConnector3", "bentConnector4", "bentConnector5"):
            return F(f"M0 0L{n(w * a[0])} 0L{n(w * a[0])} {n(h)}L{n(w)} {n(h)}", False)
        if name.startswith("curved"):
            x = w * (a[0] if name[-1] == "3" else 1)
            return F(f"M0 0C{n(x)} 0 {n(x)} {n(h)} {n(w)} {n(h)}", False)
        return F(f"M0 {n(h)}L{n(w)} 0" if name == "lineInv" else f"M0 0L{n(w)} {n(h)}", False)
    if name == "noSmoking":
        t = s * a[0]
        return F(ellipse(0, 0, w, h) + ellipse(t, t, w - 2 * t, h - 2 * t) + poly((w * .2, h * .2 + t / 2), (w * .2 + t / 2, h * .2), (w * .8, h * .8 - t / 2), (w * .8 - t / 2, h * .8)))
    return F(poly((0, 0), (w, 0), (w, h), (0, h)))


# ------------------------------------------------------------------ a free form

def _guides(geo, w: float, h: float) -> dict[str, float]:
    s = min(w, h)
    v = {"l": 0, "t": 0, "r": w, "b": h, "w": w, "h": h, "hc": w / 2, "vc": h / 2, "ss": s, "ls": max(w, h), "cd2": 10800000, "cd4": 5400000, "cd8": 2700000, "3cd4": 16200000, "3cd8": 8100000, "5cd8": 13500000, "7cd8": 18900000}
    for k in (2, 3, 4, 5, 6, 8, 10, 12, 16, 32):
        v |= {f"wd{k}": w / k, f"hd{k}": h / k, f"ssd{k}": s / k}
    rad = math.pi / 10800000

    def num(t):
        return v[t] if t in v else float(t)
    for g in [*geo.iterfind(f"{A}avLst/{A}gd"), *geo.iterfind(f"{A}gdLst/{A}gd")]:
        op, *q = (g.get("fmla") or "val 0").split()
        try:
            x = [num(t) for t in q] + [0, 0, 0]
            a, b, c = x[:3]
            v[g.get("name")] = {"val": lambda: a, "*/": lambda: a * b / c if c else 0, "+-": lambda: a + b - c, "+/": lambda: (a + b) / c if c else 0, "?:": lambda: b if a > 0 else c, "abs": lambda: abs(a),
                                "at2": lambda: math.atan2(b, a) / rad, "cat2": lambda: a * math.cos(math.atan2(c, b)), "cos": lambda: a * math.cos(b * rad), "max": lambda: max(a, b), "min": lambda: min(a, b),
                                "mod": lambda: math.sqrt(a * a + b * b + c * c), "pin": lambda: max(a, min(b, c)), "sat2": lambda: a * math.sin(math.atan2(c, b)), "sin": lambda: a * math.sin(b * rad),
                                "sqrt": lambda: math.sqrt(max(0, a)), "tan": lambda: a * math.tan(b * rad)}[op]()
        except (KeyError, ValueError, OverflowError):
            v[g.get("name")] = 0
    return v


def custom(geo, w: float, h: float, emu: float) -> list[tuple[str, bool]]:
    """emu: units of the file in one unit of w and h (guides are counted in units of the file)."""
    v = _guides(geo, w * emu, h * emu)
    out = []
    for path in geo.iterfind(f"{A}pathLst/{A}path"):
        pw, ph = float(path.get("w") or 0), float(path.get("h") or 0)
        kx, ky = w / pw if pw else 1 / emu, h / ph if ph else 1 / emu
        num = lambda t: float(v[t] if t in v else t or 0)      # noqa: B023, E731
        d, x, y = "", 0.0, 0.0
        try:
            for c in path:
                op = c.tag.rsplit("}", 1)[-1]
                pts = [(num(p.get("x")) * kx, num(p.get("y")) * ky) for p in c.iter(A + "pt")]
                if op == "close":
                    d += "Z"
                elif op == "arcTo":
                    rx, ry, st, sw = num(c.get("wR")), num(c.get("hR")), num(c.get("stAng")) / 60000, num(c.get("swAng")) / 60000
                    if rx and ry and sw:
                        turn = lambda q: math.degrees(math.atan2(rx * math.sin(math.radians(q)), ry * math.cos(math.radians(q))))      # noqa: B023, E731
                        t0, t1 = turn(st), turn(st + sw)
                        k = (t1 - t0) % 360 if sw > 0 else -((t0 - t1) % 360)
                        k = math.copysign(359.99, sw) if abs(sw) >= 360 else k
                        rx, ry = rx * kx, ry * ky
                        cx, cy = x - rx * math.cos(math.radians(t0)), y - ry * math.sin(math.radians(t0))
                        d += _arc(cx, cy, rx, ry, t0, k, "L")
                        x, y = cx + rx * math.cos(math.radians(t0 + k)), cy + ry * math.sin(math.radians(t0 + k))
                elif pts:
                    d += {"moveTo": "M", "lnTo": "L", "quadBezTo": "Q", "cubicBezTo": "C"}[op] + " ".join(f"{n(a)} {n(b)}" for a, b in pts)
                    x, y = pts[-1]
        except (KeyError, ValueError):
            continue
        if d:
            out.append((d, path.get("fill") != "none"))
    return out or [(poly((0, 0), (w, 0), (w, h), (0, h)), True)]
