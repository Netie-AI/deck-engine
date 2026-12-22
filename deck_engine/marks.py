"""Marks on a picture: a box, a circle, an arrow or a bracket, each with its number and its exact name.

    {"type": "image", "src": "...", "licence": "own", "marks": [
        {"shape": "circle", "at": [0.62, 0.10, 0.08, 0.06], "label": "PDU-A breaker 12", "text": "label missing, add it before power-on"},
        {"shape": "arrow",  "at": [0.40, 0.55],             "label": "Cable tray, 300 mm"}]}

`at` is x, y, width, height as shares of the picture (0 to 1); an arrow needs only the point it shows. The picture is never
cropped when it is marked, so the shares hold. The label stands on the quietest spot near its target, tied to it by an
arrow, and never on another mark. `text` (what to see or do there) goes to a numbered list beside or under the picture.
In PowerPoint every mark is a native shape. A mark without a name, or with a name that says nothing ("here", "box 1"), is refused."""
from __future__ import annotations

import base64
import io
import math
import re

from .charts import _Ink
from .util import attr_json, est_lines, rich, text_width

SHAPES = ("box", "circle", "arrow", "bracket")
RED = "#C8102E"
MOST = 9
EMPTY = re.compile(r"\s*(?:(?:the\s+)?(?:box|circle|arrow|bracket|rectangle|frame|mark|area|region|part|item|point|label|step|thing|object|button|field|icon)s?|here|there|this|that|see|look|click(?: here)?|press(?: here)?|note|important|"
                   r"方框|框|圆圈|圈|圆|箭头|括号|标记|标注|区域|位置|部分|项目|步骤|按钮|图标|东西|这里|这边|那里|此处|这个|看这里|点这里|注意|重点)?[\s\d.#:：、()（）A-Za-z]{0,3}\s*", re.I)


def says_nothing(label: str) -> bool:
    """ "here", "box 1", "3", "区域A": words that would fit any mark. """
    s = str(label or "").strip()
    return not s or bool(EMPTY.fullmatch(s)) and not re.fullmatch(r"[A-Z]{2,3}\d?", s)


def check(marks, p: str) -> list[str]:
    if not isinstance(marks, list) or not marks:
        return [f"{p}: a list of marks [{{shape, at, label, text?}}]"]
    errs = [f"{p}: {len(marks)} marks on one picture, {MOST} at most: crop it into two pictures"] if len(marks) > MOST else []
    seen = {}
    for i, m in enumerate(marks):
        q = f"{p}[{i}]"
        if not isinstance(m, dict):
            errs.append(f"{q}: must be an object")
            continue
        if m.get("shape", "box") not in SHAPES:
            errs.append(f"{q}.shape: '{m.get('shape')}' not in {SHAPES}")
        at, want = m.get("at"), (2, 4) if m.get("shape") == "arrow" else (4,)
        ok = isinstance(at, (list, tuple)) and len(at) in want and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in at)
        if not ok:
            errs.append(f"{q}.at: {'[x, y]' if m.get('shape') == 'arrow' else '[x, y, width, height]'} as shares of the picture, 0 to 1")
        elif not (0 <= at[0] <= 1 and 0 <= at[1] <= 1) or len(at) == 4 and (at[2] <= 0 or at[3] <= 0 or at[0] + at[2] > 1.005 or at[1] + at[3] > 1.005):
            errs.append(f"{q}.at: {list(at)} leaves the picture (shares from 0 to 1)")
        lab = m.get("label")
        if not isinstance(lab, str) or not lab.strip():
            errs.append(f"{q}.label: every {m.get('shape', 'box')} carries the exact name of what it shows")
        elif says_nothing(lab):
            errs.append(f"{q}.label: '{lab}' says nothing: write the exact name (what is it called on the page, on the plate, in the drawing?)")
        elif len(lab) > 48:
            errs.append(f"{q}.label: {len(lab)} characters: a name of 48 at most, the rest goes into 'text'")
        elif lab.strip().casefold() in seen:
            errs.append(f"{q}.label: '{lab}' is already the name of mark {seen[lab.strip().casefold()] + 1}: two things need two names")
        else:
            seen[lab.strip().casefold()] = i
        if m.get("text") is not None and not isinstance(m["text"], str):
            errs.append(f"{q}.text: must be text")
    return errs


def _px(b, st) -> int:
    """Type of the names: read from the back of a room; larger still when the picture ends up on a sheet of paper (docs.drawn)."""
    return int(max(18, min(st.t["body"], 22)) * b.get("mark_scale", 1))


def side(b: dict, w: float, h: float, st) -> tuple[str, float]:
    """Where the list of explanations goes and how much room it takes: ("right"|"below"|"", px)."""
    told = [m for m in b["marks"] if m.get("text")]
    if not told:
        return "", 0.0
    if w >= 900:
        return "right", min(w * .32, 460.0 * b.get("mark_scale", 1))
    px = st.t["small"]
    return "below", min(h * .45, sum(est_lines(f'{m["label"]}: {m["text"]}', px, w - 44) * px * 1.4 + 6 for m in told) + 10)


def legend(b: dict, w: float, h: float, st, beside=True) -> str:
    px = _px(b, st) if beside else st.t["small"]
    rows = "".join(f'<div data-x="text" style="padding-bottom:{px * .7:.0f}px;font-size:{px}px;line-height:1.4"><b style="color:{RED if not st.dark else "inherit"}">{i + 1}. {rich(m["label"])}</b><br>{rich(m["text"])}</div>'
                   if beside else f'<div data-x="text" style="padding-bottom:6px;font-size:{px}px;line-height:1.4"><b>{i + 1}. {rich(m["label"])}</b>: {rich(m["text"])}</div>'
                   for i, m in enumerate(b["marks"]) if m.get("text"))
    return f'<div data-fit style="width:{w:.0f}px;height:{h:.0f}px;display:flex;flex-direction:column;justify-content:center;overflow:hidden">{rows}</div>'


def _busy(src, w: float, h: float):
    """How much is going on in each 8 px cell of the picture, as an integral image; None when it cannot be read."""
    try:
        from PIL import Image, ImageFilter
        raw = base64.b64decode(src.split(",", 1)[1]) if str(src).startswith("data:") else None
        with Image.open(io.BytesIO(raw) if raw else src) as im:
            g = im.convert("L").resize((max(2, int(w // 2)), max(2, int(h // 2)))).filter(ImageFilter.FIND_EDGES).resize((max(1, int(w // 8)), max(1, int(h // 8))))
        W, H, px = g.width, g.height, g.tobytes()
        s = [[0] * (W + 1) for _ in range(H + 1)]
        for y in range(H):
            run = 0
            for x in range(W):
                run += min(px[y * W + x], 60)
                s[y + 1][x + 1] = s[y][x + 1] + run
        return s, W, H
    except Exception:
        return None


def _load(busy, a, b, c, d) -> float:
    if not busy:
        return 0.0
    s, W, H = busy
    x0, y0, x1, y1 = (max(0, min(W, int(a // 8))), max(0, min(H, int(b // 8))), max(0, min(W, math.ceil(c / 8))), max(0, min(H, math.ceil(d / 8))))
    n = (x1 - x0) * (y1 - y0)
    return (s[y1][x1] - s[y0][x1] - s[y1][x0] + s[y0][x0]) / n if n > 0 else 0.0


def _over(a, b) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def _crosses(p, q, r) -> bool:
    """Does the line from p to q run through rectangle r?"""
    return any(r[0] < p[0] + (q[0] - p[0]) * k / 14 < r[2] and r[1] < p[1] + (q[1] - p[1]) * k / 14 < r[3] for k in range(1, 14))


def draw(b: dict, ox: float, oy: float, iw: float, ih: float, w: float, h: float, st, src=None) -> str:
    """The marks as one drawing over a w x h field in which the picture stands at ox, oy with the size iw x ih."""
    px = _px(b, st)
    ph, pad = px + 16, 12
    busy = _busy(src, iw, ih) if src else None
    todo = []
    for i, m in enumerate(b["marks"]):
        shape, at = m.get("shape", "box"), list(m["at"])
        if len(at) == 2:
            at += [0, 0]
        box = [ox + at[0] * iw, oy + at[1] * ih, ox + (at[0] + at[2]) * iw, oy + (at[1] + at[3]) * ih]
        if shape != "arrow":                       # the frame stands around the thing, not on it
            grow = 7 if shape == "circle" else 4
            box = [max(2, box[0] - grow), max(2, box[1] - grow), min(w - 2, box[2] + grow), min(h - 2, box[3] + grow)]
        name = f"{i + 1}  {m['label'].strip()}"
        todo.append({"i": i, "shape": shape, "box": box, "name": name, "pw": min(w - 8, text_width(name, px, True) * 1.06 + 2 * pad)})
    order = sorted(todo, key=lambda t: (t["box"][2] - t["box"][0]) * (t["box"][3] - t["box"][1]))      # the smallest target gets the nearest room
    placed = []
    for t in order:
        x0, y0, x1, y1 = t["box"]
        cx, cy, best = (x0 + x1) / 2, (y0 + y1) / 2, None
        others = [o["box"] for o in todo if o is not t]
        for by in range(4, max(5, int(h - ph - 3)), 9):
            for bx in range(4, max(5, int(w - t["pw"] - 3)), 12):
                me = (bx, by, bx + t["pw"], by + ph)
                if t["shape"] == "bracket" and (_over(me, (x0 - 20, y0 - 3, x0 + 6, y1 + 3)) or _over(me, (x1 - 6, y0 - 3, x1 + 20, y1 + 3))):
                    continue
                if _over(me, (x0 - 3, y0 - 3, x1 + 3, y1 + 3)) and t["shape"] != "bracket" or t["shape"] == "arrow" and x0 - 20 < bx + t["pw"] and bx < x0 + 20 and y0 - 20 < by + ph and by < y0 + 20:
                    continue
                end = _end(t, me[0] + t["pw"] / 2, by + ph / 2)
                sx, sy = min(me[2], max(me[0], end[0])), min(me[3], max(me[1], end[1]))
                d = math.hypot(end[0] - sx, end[1] - sy)
                c = abs(d - 34) * (1.0 if d < 160 else 2.2) + _load(busy, me[0] - ox, me[1] - oy, me[2] - ox, me[3] - oy) * 5
                c += sum(4000 for p in placed if _over(me, (p[0] - 6, p[1] - 6, p[2] + 6, p[3] + 6)))
                c += sum(260 + _over(me, o) * .05 for o in others if _over(me, (o[0] - 4, o[1] - 4, o[2] + 4, o[3] + 4)))
                if best and c >= best[0]:
                    continue
                c += sum(500 for p in placed if _crosses((sx, sy), end, p)) + sum(140 for o in others if _crosses((sx, sy), end, o))
                if best is None or c < best[0]:
                    best = (c, me, (sx, sy), end, d)
        if best is None:                           # a target as large as the field: the name stands in its corner
            me = (x0 + 8, y0 + 8, x0 + 8 + t["pw"], y0 + 8 + ph)
            best = (0, me, (me[0], me[1]), (me[0], me[1]), 0)
        placed.append(best[1])
        t["at"] = best
    ink = _Ink()
    for t in todo:
        for color, more in (("#FFFFFF", 3.5), (RED, 0)):
            _shape(ink, t, color, 3 + more)
    for t in todo:
        _c, _me, s, e, d = t["at"]
        if d > 8 or t["shape"] == "arrow":
            ink.line([s, e], "#FFFFFF", 6.5)
            ink.line([s, e], RED, 3, arrow=True)
    for t in todo:
        ink.pill(t["at"][1], [t["name"]], fill=RED, stroke="#FFFFFF", color="#FFFFFF", px=px, mono=False, r=6)
    return (f'<svg data-x="shape" class="mk" data-shape="{attr_json({"marks": ink.marks, "size": [round(w, 1), round(h, 1)]})}" width="{w:.0f}" height="{h:.0f}" '
            f'viewBox="0 0 {w:.0f} {h:.0f}" style="position:absolute;left:0;top:0;overflow:visible">{"".join(ink.svg)}</svg>')


def _end(t: dict, ax: float, ay: float):
    """The nearest point of the frame, seen from the label."""
    x0, y0, x1, y1 = t["box"]
    if t["shape"] == "arrow":
        return ((x0 + x1) / 2, (y0 + y1) / 2)
    if t["shape"] == "bracket":
        return (x0 - 14, (y0 + y1) / 2) if ax < (x0 + x1) / 2 else (x1 + 14, (y0 + y1) / 2)
    if t["shape"] == "circle":
        cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
        k = 1 / (math.hypot((ax - cx) / max(rx, 1), (ay - cy) / max(ry, 1)) or 1)
        return (cx + (ax - cx) * k, cy + (ay - cy) * k)
    qx, qy = min(x1 - min(12, (x1 - x0) / 2), max(x0 + min(12, (x1 - x0) / 2), ax)), min(y1 - min(8, (y1 - y0) / 2), max(y0 + min(8, (y1 - y0) / 2), ay))
    if ax < x0 or ax > x1:
        return (x0 if ax < x0 else x1, qy)
    return (qx, y0 if ay < (y0 + y1) / 2 else y1)


def _shape(ink: _Ink, t: dict, color: str, sw: float) -> None:
    x0, y0, x1, y1 = t["box"]
    if t["shape"] == "circle":
        ink.ell((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2, stroke=color, sw=sw)
    elif t["shape"] == "box":
        ink.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], stroke=color, sw=sw)
    elif t["shape"] == "bracket":
        left = t["at"][3][0] < (x0 + x1) / 2
        a, k, m, d = (x0, -1, (y0 + y1) / 2, 7) if left else (x1, 1, (y0 + y1) / 2, 7)
        ink.line([(a, y0), (a + k * d, y0 + d * .4), (a + k * d, m - d), (a + k * 2 * d, m), (a + k * d, m + d), (a + k * d, y1 - d * .4), (a, y1)], color, sw)


# ---------------------------------------------------------------- the same law for drawings: a shape has a name, a branch says which way

_STOCK = re.compile(r"(?:box|circle|arrow|step|item|part|area|module|system|component|node|layer|phase|stage|block|option|team|site|步骤|模块|系统|部分|节点|组件|阶段|方框|圆圈|箭头|方案|团队|站点|第)\s*[\s\-_#.]?\s*(?:\d{1,2}|[A-Za-z]|[一二三四五六七八九十])?\s*(?:步|层|阶段|部分)?", re.I)


def _nodes(x):
    if isinstance(x, dict):
        if isinstance(x.get("label", x.get("title")), str) and "from" not in x:
            yield x
        for k, v in x.items():
            if k not in ("data", "series", "columns", "marks", "edges", "to"):
                yield from _nodes(v)
    elif isinstance(x, list):
        for v in x:
            yield from _nodes(v)


def nameless(slide: dict) -> list[tuple[str, str]]:
    """(rule, message) for shapes in drawings that carry a stock word instead of a name, and for branches nobody can choose between."""
    out = []
    for b in slide.get("blocks") or []:
        if not isinstance(b, dict) or b.get("type") != "diagram":
            continue
        kind = b.get("diagram")
        bad = [n.get("label") or n.get("title") for n in _nodes({k: v for k, v in b.items() if k not in ("title", "label", "takeaway", "caption")})
               if _STOCK.fullmatch(str(n.get("label") or n.get("title") or "").strip()) and not any(n.get(k) for k in ("text", "sub", "items", "steps", "value"))]
        if bad:
            out.append(("vague_label", f"{kind}: {', '.join(repr(x) for x in bad[:4])} {'is a placeholder, not a name' if len(bad) == 1 else 'are placeholders, not names'}; write what it is called"))
        names = {str(n.get("id")): n.get("label") for n in b.get("nodes") or [] if isinstance(n, dict)}
        ways = {}
        for e in b.get("edges") or [] if kind == "decision" else []:
            if isinstance(e, dict):
                ways.setdefault(str(e.get("from")), []).append(e.get("label"))
        for i, s in enumerate(b.get("steps") or [] if kind == "swimlane" else []):
            if isinstance(s, dict) and isinstance(s.get("to"), list):
                ways[f"#{i}"] = [t.get("label") if isinstance(t, dict) else None for t in s["to"]]
                names[f"#{i}"] = s.get("label")
        blind = [names.get(k) or k for k, v in ways.items() if len(v) > 1 and sum(1 for x in v if not str(x or "").strip()) > 0]
        if blind:
            out.append(("unlabelled_arrow", f"{kind}: more than one arrow leaves {', '.join(repr(x) for x in blind[:3])} and not every one says when it is taken; label each (yes, no, over 5 days)"))
    return out
