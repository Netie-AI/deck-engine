"""Rebuild one slide on another layout or a KB template, keeping its content.

Three moves, all without a model and without touching a word or a figure:
  layout(slide, name)          same blocks, another engine archetype (dashboard, exhibits, columns, ...)
  to_canvas(slide, tpl, bg)    the slide's words poured into a KB template: the template's art is the
                               background, its slots keep their own place, size, colour and weight
                               (the original's strengths), only the text is ours. kpi slots take the
                               slide's own figures or are dropped; a chart or table the slide had stays
                               native as a box the user can move.
  move(slide, boxes)           a canvas slide's boxes after the user dragged or resized them.

content(slide) reads a bound slide into {title, headers, kpis, labels, bodies, charts}: what kb.assign fills.
"""
from __future__ import annotations

import base64
import copy
import re
from pathlib import Path

from .. import layouts

CONTENT_LAYOUTS = tuple(x for x in layouts.CONTENT if x != "auto")
HEAD_KEYS = {"head", "heading", "name", "title"}
NUM_KEYS = {"value", "figure", "big", "num", "number"}
LABEL_KEYS = {"label", "caption", "tag", "tags", "kicker", "unit_label"}
BODY_KEYS = {"text", "body", "message", "note", "takeaway", "points", "items", "subtitle", "desc", "detail"}
SKIP = {"type", "chart", "data", "rows", "series", "columns", "categories", "values", "highlight", "decimals", "image", "icon", "tone", "style", "src", "licence",
        "morph", "seed", "source", "accent", "color", "layout", "_j", "_i"}
NUMLIKE = re.compile(r"^[<>+\-~约≈]?\s*[\d.,]+\s*(%|‰|pp|[A-Za-z]{0,3}|[一-鿿]{0,2})?[+↑↓]?$")


def _clean(t: str) -> str:
    return re.sub(r"==|\*\*", "", str(t)).replace("\n", " ").strip()


def content(slide: dict) -> dict:
    """Every word and figure on a bound slide, by role, in reading order."""
    out = {"title": _clean(slide.get("title", "")), "headers": [], "kpis": [], "labels": [], "bodies": [], "charts": []}
    for k in ("kicker", "subtitle"):
        if slide.get(k):
            out["labels" if k == "kicker" else "bodies"].append(_clean(slide[k]))
    if slide.get("message"):
        out["bodies"].append(_clean(slide["message"]))

    def num(v, unit=""):
        s = f"{v:,}" if isinstance(v, int) else (f"{v:,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v))
        return _clean(f"{s}{unit or ''}")

    def walk(o, key=""):
        if isinstance(o, dict):
            if o.get("type") in ("chart", "table") and len(out["charts"]) < 2:
                out["charts"].append({k: v for k, v in o.items() if not k.startswith("_")})
                return
            unit = o.get("unit") or o.get("suffix") or ""
            for k, v in o.items():
                if k in SKIP or k.startswith("_"):
                    continue
                if k in NUM_KEYS and isinstance(v, (int, float)):
                    out["kpis"].append(num(v, unit))
                elif isinstance(v, str) and v.strip():
                    t = _clean(v)
                    if k in NUM_KEYS or (NUMLIKE.match(t) and any(c.isdigit() for c in t)):
                        out["kpis"].append(t)
                    elif k in HEAD_KEYS:
                        out["headers"].append(t)
                    elif k in LABEL_KEYS:
                        out["labels"].append(t)
                    elif k in BODY_KEYS or len(t) > 14:
                        out["bodies"].append(t)
                    else:
                        out["labels"].append(t)
                elif isinstance(v, (dict, list)):
                    walk(v, k)
        elif isinstance(o, list):
            for v in o:
                if isinstance(v, str) and v.strip():
                    t = _clean(v)
                    (out["kpis"] if NUMLIKE.match(t) and any(c.isdigit() for c in t) else
                     out["labels"] if key in LABEL_KEYS else out["bodies"]).append(t)
                else:
                    walk(v, key)

    for b in slide.get("blocks") or []:
        walk(b)
    for bx in slide.get("boxes") or []:   # a canvas slide rebuilt again: its words come back by role
        if bx.get("chart") or bx.get("block"):
            out["charts"].append(bx.get("block") or {"type": "chart", **bx["chart"]})
        elif "text" in bx and bx.get("role") in ("title",):
            out["title"] = out["title"] or _clean(bx["text"])
        elif "text" in bx:
            out[{"header": "headers", "kpi": "kpis", "label": "labels"}.get(bx.get("role"), "bodies")].append(_clean(bx["text"]))
    return out


def layout(slide: dict, name: str) -> dict:
    if name not in CONTENT_LAYOUTS:
        raise ValueError(f"layout '{name}' is not one of {CONTENT_LAYOUTS}")
    if not slide.get("blocks"):
        raise ValueError("this slide has no blocks to lay out again (a cover, divider or template page)")
    s = copy.deepcopy(slide)
    s["layout"] = name
    s.pop("seed", None)
    return s


def alternatives(slide: dict) -> list[dict]:
    """The same slide on every content layout, for one render that previews them all."""
    if not slide.get("blocks"):
        return []
    return [dict(layout(slide, n), _alt=n) for n in CONTENT_LAYOUTS]


def data_uri(path: Path) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(Path(path).read_bytes()).decode()


def _px(slot: dict, H: int = 1080) -> float:
    a, b, c, d = slot["box"]
    return round((d - b) * H * 0.8, 1)


def _overlap(a, b) -> float:
    """Area shared by two [x0, y0, x1, y1] boxes, as a share of a."""
    w = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return w * h / max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))


def chart_area(empty: list, boxes: list, tpl: dict | None = None) -> dict:
    """Where the slide's chart goes, best first:
    1. the biggest free ground the template measured (no art, no card border across it), wide enough;
    2. the area of the template slots left empty, when it crosses no artwork;
    3. the right 40% below the title on a quiet panel, so it reads on busy art.
    The user moves it after."""
    tpl = tpl or {}
    art = [a["box"] for a in tpl.get("art") or []]
    used = [[b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]] for b in boxes]
    for r in sorted(tpl.get("free") or [], key=lambda r: -r["area"]):
        x0, y0, x1, y1 = r["box"]
        w, h = x1 - x0, y1 - y0
        if w < 0.22 or h < 0.2 or not 0.7 <= (w * 16) / (h * 9) <= 3.2:
            continue
        if any(_overlap(r["box"], u) > 0.15 for u in used):
            continue
        m = 0.01
        return {"x": round(x0 + m, 4), "y": round(y0 + m, 4), "w": round(w - 2 * m, 4), "h": round(h - 2 * m, 4)}
    big = [e for e in empty if (e[2] - e[0]) * (e[3] - e[1]) > 0.0005]
    if len(big) >= 3:
        x0, y0 = min(e[0] for e in big), min(e[1] for e in big)
        x1, y1 = max(e[2] for e in big), max(e[3] for e in big)
        r = [x0, y0, x1, y1]
        if (x1 - x0) > 0.2 and (y1 - y0) > 0.18 and (x1 - x0) * (y1 - y0) < 0.5 and \
                not any(_overlap(a, r) > 0.2 for a in art):
            return {"x": round(x0, 4), "y": round(y0, 4), "w": round(x1 - x0, 4), "h": round(y1 - y0, 4)}
    top = max([b["y"] + b["h"] for b in boxes if b.get("role") == "title"] or [0.12])
    return {"x": 0.56, "y": round(min(0.3, top + 0.04), 4), "w": 0.4, "h": 0.5, "backing": "#FFFFFF"}


def _lum(rgb) -> float:
    def c(v):
        v = v / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * c(rgb[0]) + 0.7152 * c(rgb[1]) + 0.0722 * c(rgb[2])


def _ratio(a, b) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def readable(color: str, ground) -> str:
    """The template's colour when it reads on its ground (3:1 or better), else dark ink or white, whichever
    reads better. The template keeps its look wherever it can."""
    rgb = tuple(int(color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    if ground is None or _ratio(rgb, ground) >= 3.0:
        return color.upper()
    return "#1F1F1F" if _ratio((31, 31, 31), ground) >= _ratio((255, 255, 255), ground) else "#FFFFFF"


def _grounds(background, boxes: list) -> list:
    """Median colour of the empty page under each box (None when the picture cannot be read)."""
    try:
        import io
        from PIL import Image
        raw = base64.b64decode(str(background).split(",", 1)[1]) if str(background).startswith("data:") \
            else Path(background).read_bytes()
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        W, H = im.size
        out = []
        for a, b, c, d in boxes:
            crop = im.crop((int(a * W), int(b * H), max(int(a * W) + 1, int(c * W)), max(int(b * H) + 1, int(d * H))))
            px = sorted(crop.resize((8, 4)).getdata(), key=lambda p: sum(p))
            out.append(px[len(px) // 2])
        return out
    except Exception:
        return [None] * len(boxes)


def to_canvas(slide: dict, tpl: dict, background: Path | str, keep_chart: bool = True) -> dict:
    """slide + KB template spec + its blank picture -> a canvas slide. Empty slots are dropped."""
    from . import kb
    c = content(slide)
    texts = kb.assign(tpl, c)
    left = {k: list(v) for k, v in c.items() if isinstance(v, list)}
    boxes, empty = [], []
    for s in tpl["slots"]:
        t = texts.get(s["id"], "")
        if not t:
            empty.append(s["box"])
            continue
        a, b, cc, d = s["box"]
        pad = 0.004
        size, wrap = _px(s), s["role"] == "body"
        over = kb.cjk_len(t) / max(1.0, float(s.get("chars") or 1))
        if over > 1.15:   # longer than the slot was written for: smaller type first, then two lines
            k = max(0.62, 1 / over ** 0.5)
            size, wrap = round(size * k, 1), wrap or over > 1.6
        boxes.append({"x": round(max(0, a - pad), 4), "y": round(max(0, b - pad), 4),
                      "w": round(min(1, cc + pad) - max(0, a - pad), 4), "h": round(min(1, d + pad) - max(0, b - pad), 4),
                      "text": t, "role": s["role"], "size": size, "color": s["color"].upper(),
                      "bold": s["role"] in ("title", "header", "kpi"), "wrap": wrap, "slot": s["id"]})
    for bx, g in zip(boxes, _grounds(background, [[b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]] for b in boxes])):
        bx["color"] = readable(bx["color"], g)
    used = {"title": 1 if c["title"] else 0}
    for role, key in (("header", "headers"), ("kpi", "kpis"), ("label", "labels"), ("body", "bodies")):
        used[key] = sum(1 for bx in boxes if bx["role"] == role)
    if keep_chart and c["charts"]:
        boxes.append({**chart_area(empty, boxes, tpl), "block": c["charts"][0], "role": "chart"})
    src = background if str(background).startswith("data:") else data_uri(Path(background))
    out = {"layout": "canvas", "title": c["title"] or slide.get("title", ""), "image": {"src": src, "licence": "client", "fit": "cover"},
           "boxes": boxes, "template": {k: tpl.get(k) for k in ("id", "archetype", "style", "kb", "origin") if tpl.get(k)},
           "notes": slide.get("notes", "")}
    if slide.get("source"):
        out["source"] = slide["source"]
    out["_unplaced"] = {k: left[k][used.get(k, 0):] for k in ("headers", "kpis", "labels", "bodies") if left[k][used.get(k, 0):]}
    return out


def move(slide: dict, boxes: list[dict]) -> dict:
    """New positions, sizes or words for a canvas slide's boxes (by index). Unknown keys are ignored."""
    if slide.get("layout") != "canvas":
        raise ValueError("only a template (canvas) slide has free boxes; apply a template first")
    s = copy.deepcopy(slide)
    old = s.get("boxes") or []
    new = []
    for bx in boxes:
        i = bx.get("i")
        base = dict(old[i]) if isinstance(i, int) and 0 <= i < len(old) else {}
        if bx.get("delete"):
            continue
        for k in ("x", "y", "w", "h"):
            if k in bx:
                base[k] = round(min(1.05, max(-0.05, float(bx[k]))), 4)
        for k in ("text", "size", "color", "bold", "align", "role", "wrap"):
            if k in bx:
                base[k] = bx[k]
        if bx.get("image") and not base:
            base["image"] = bx["image"]
        if base:
            new.append(base)
    s["boxes"] = new
    return s
