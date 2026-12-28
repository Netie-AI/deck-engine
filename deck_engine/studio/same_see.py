"""Local, deterministic reading of a slide image or PDF page: no model.

Gives the LLM harness (and the fidelity check) the same structure a vision model would name:
text with places, regions, palette, lines, tables, chart areas, pictures, icons, alignment and spacing.
Works offline. A vision model, when present, is extra evidence on top of this, never a replacement.
"""
from __future__ import annotations

import collections
import io
import math
import re
import statistics
from typing import Any

import numpy as np
from PIL import Image

# boxes are [x0, y0, x1, y1] in the page's own units (pixels of the PNG, or PDF points when given)


def page(png: bytes, size: tuple[float, float] | None = None, *, lines: list | None = None,
         fills: list | None = None, photos: list | None = None) -> dict:
    """What stands on one picture. `lines`/`fills`/`photos` are extras measured from a PDF, in the same units as `size`."""
    im = Image.open(io.BytesIO(png)).convert("RGB")
    W, H = size or im.size
    arr = np.asarray(im)
    k = im.width / W
    pal = palette(arr)
    regs = regions(arr, W, H)
    segs = strokes(arr, W, H)
    if fills:
        regs = _merge_regs(regs, [{"box": list(b), "fill": c, "kind": "panel"} for b, c in fills])
    if not segs and fills is None:
        segs = []
    tabs = tables(segs, W, H)
    bars = bar_groups(arr, W, H) or bar_groups_from_fills(fills or [], W, H)
    pics = pictures(arr, W, H, tabs, bars)
    if photos:
        pics = _merge_pics(pics, photos, W, H)
    texts = list(lines) if lines else ocr_lines(png, W)
    charts = charts_of(bars, segs, texts, W, H)
    align = alignment(texts, regs, W, H)
    return {
        "size": [round(W, 2), round(H, 2)], "px": list(im.size), "ocr": "local" if texts and not lines else ("pdf" if lines else "none"),
        "texts": [_tbox(t) for t in texts], "regions": regs[:40], "palette": pal, "lines": segs[:80],
        "tables": tabs[:8], "charts": charts[:8], "pictures": pics[:20], "align": align,
        "connectors": connectors(segs, regs, W, H),
    }


def of_pdf_page(page_obj) -> dict:
    """A PDF page: vector words and rules first, the raster for the rest."""
    from .. import pdfread
    from . import any_sample as A
    W, H = pdfread.page_size(page_obj)
    png = pdfread.render_png(page_obj, width=1600)
    texts = A._pdf_lines(page_obj)
    across, down, fills = A._rules(page_obj)
    segs = [{"box": [a[1], a[0], a[2], a[0]], "kind": "h"} for a in across] + [{"box": [d[0], d[1], d[0], d[2]], "kind": "v"} for d in down]
    photos = A._pictures(page_obj, (W, H))
    got = page(png, (W, H), lines=texts, fills=fills, photos=photos)
    got["lines"] = segs[:80] or got["lines"]
    return got


def prompt_of(s: dict) -> str:
    """Plain text the writer model reads: geometry, not pixels. Safe to send; no keys, no file bytes."""
    W, H = s.get("size") or [1, 1]
    out = [f"Local reading of the sample page ({W:.0f} x {H:.0f}). Rebuild native, editable parts; copy places."]
    pal = ", ".join(f"{p['hex']} ({p['share']:.0%})" for p in (s.get("palette") or [])[:6])
    if pal:
        out.append("Palette: " + pal)
    a = s.get("align") or {}
    if a:
        out.append(f"Margins LTRB {a.get('margins')}; columns {a.get('cols')}; typical gap {a.get('gap')}.")
    for t in (s.get("texts") or [])[:40]:
        b = t["box"]
        out.append(f"TEXT [{_fr(b[0], W):.3f},{_fr(b[1], H):.3f},{_fr(b[2], W):.3f},{_fr(b[3], H):.3f}] size={t.get('size')} {t.get('color')} {'bold ' if t.get('bold') else ''}{t.get('text', '')[:80]!r}")
    for r in (s.get("regions") or [])[:20]:
        b = r["box"]
        out.append(f"REGION [{_fr(b[0], W):.3f},{_fr(b[1], H):.3f},{_fr(b[2], W):.3f},{_fr(b[3], H):.3f}] fill={r.get('fill')} {r.get('kind')}")
    for c in (s.get("charts") or []):
        b = c["box"]
        out.append(f"CHART {c.get('kind')} [{_fr(b[0], W):.3f},{_fr(b[1], H):.3f},{_fr(b[2], W):.3f},{_fr(b[3], H):.3f}] cats={c.get('categories')} series={c.get('series')}")
    for t in (s.get("tables") or []):
        b = t["box"]
        out.append(f"TABLE {t.get('rows')}x{t.get('cols')} [{_fr(b[0], W):.3f},{_fr(b[1], H):.3f},{_fr(b[2], W):.3f},{_fr(b[3], H):.3f}]")
    for p in (s.get("pictures") or [])[:12]:
        b = p["box"]
        out.append(f"PICTURE {p.get('kind')} [{_fr(b[0], W):.3f},{_fr(b[1], H):.3f},{_fr(b[2], W):.3f},{_fr(b[3], H):.3f}]")
    return "\n".join(out)


def to_boxes(s: dict) -> list[dict]:
    """Canvas boxes from the local reading, fractions of the page. Used when no vision model writes the spec."""
    W, H = s.get("size") or [1, 1]
    out = []
    for r in s.get("regions") or []:
        b = r["box"]
        if (b[2] - b[0]) * (b[3] - b[1]) < 0.004 * W * H:
            continue
        out.append({**_xywh(b, W, H), "shape": {"kind": "rect", "fill": r.get("fill") or "#F5F5F5"}})
    for c in s.get("charts") or []:
        ch = native_chart(c)
        if ch:
            out.append({**_xywh(c["box"], W, H), "chart": ch})
    for t in s.get("tables") or []:
        rows = t.get("cells") or []
        if rows:
            out.append({**_xywh(t["box"], W, H), "table": {"rows": [{"cells": [{"t": str(c)} for c in row]} for row in rows]}})
    for p in s.get("pictures") or []:
        if p.get("png"):
            out.append({**_xywh(p["box"], W, H), "image": {"src": p.get("src") or "", "licence": "own"}})
    texts = s.get("texts") or []
    top = max(texts, key=lambda t: float(t.get("size") or 0), default=None)
    for t in texts:
        b = t["box"]
        out.append({**_xywh(b, W, H), "text": t.get("text") or " ", "size": max(8, min(400, round(float(t.get("size") or 16) * 1920 / W, 1))),
                    "bold": bool(t.get("bold")), "color": t.get("color") or "#222222",
                    "align": t.get("align") or "left", "role": "title" if t is top else "body"})
    return out or [{"x": .05, "y": .05, "w": .5, "h": .1, "text": " ", "size": 24}]


def native_chart(c: dict) -> dict | None:
    """Engine chart block from a local finding. Waterfall and combo included."""
    kind = c.get("kind")
    cats = [str(x)[:30] for x in c.get("categories") or []]
    series = []
    for x in c.get("series") or []:
        if not isinstance(x, dict):
            continue
        v = [float(q) if isinstance(q, (int, float)) and not isinstance(q, bool) else 0.0 for q in (x.get("values") or [])]
        if cats and len(v) == len(cats):
            row = {"name": str(x.get("name") or "")[:30], "values": v}
            if x.get("type") == "line":
                row["type"] = "line"
            if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(x.get("color") or "")):
                row["color"] = x["color"]
            series.append(row)
    if not series or kind not in ("column", "stacked", "hbar", "line", "area", "donut", "waterfall", "combo") or len(cats) < 2:
        return None
    if kind == "waterfall":
        return {"chart": "waterfall", "categories": cats, "values": series[0]["values"],
                "totals": c.get("totals") or [0, len(cats) - 1]}
    if kind == "combo":
        if len(series) == 1:
            series.append({**series[0], "name": (series[0]["name"] or "line") + " line", "type": "line"})
        elif not any(x.get("type") == "line" for x in series[1:]):
            series[-1]["type"] = "line"
        return {"chart": "combo", "categories": cats, "series": series, "look": {"legend": "top"}}
    if kind == "donut":
        series = series[:1]
    return {"chart": kind, "categories": cats, "series": series,
            **({"look": {"legend": "none" if len(series) == 1 else "top"}} if kind != "donut" else {})}


def chart_from_crop(png: bytes) -> dict | None:
    """A picture of a chart: bars, a waterfall, or bars-plus-line become a native chart. None when it is just a photo."""
    im = Image.open(io.BytesIO(png)).convert("RGB")
    W, H = im.size
    bars = bar_groups(np.asarray(im), W, H)
    if not bars:
        return None
    texts = ocr_lines(png, W)
    charts = charts_of(bars, strokes(np.asarray(im), W, H), texts, W, H)
    return charts[0] if charts else None


# ------------------------------------------------------------------ palette, regions, lines

def palette(a: np.ndarray, n: int = 8) -> list[dict]:
    small = a[:: max(1, a.shape[0] // 90), :: max(1, a.shape[1] // 160)]
    q = (small.astype(np.int16) // 16) * 16
    keys, counts = np.unique(q.reshape(-1, 3), axis=0, return_counts=True)
    order = np.argsort(-counts)
    out, total = [], int(counts.sum()) or 1
    for i in order:
        hex_ = "#%02X%02X%02X" % tuple(int(v) for v in keys[i])
        share = float(counts[i]) / total
        if share < 0.012:
            break
        out.append({"hex": hex_, "share": round(share, 4)})
        if len(out) >= n:
            break
    return out


def regions(a: np.ndarray, W: float, H: float) -> list[dict]:
    """Large flat colour fields: cards, bands, title bars."""
    h, w = a.shape[:2]
    q = (a.astype(np.int16) // 24) * 24
    kx, ky = W / w, H / h
    seen = np.zeros((h, w), dtype=bool)
    out = []
    bg = tuple(int(v) for v in np.median(q.reshape(-1, 3), axis=0))
    for y in range(0, h, 4):
        for x in range(0, w, 4):
            if seen[y, x]:
                continue
            tone = tuple(int(v) for v in q[y, x])
            if _close(tone, bg, 18) or sum(tone) > 720:
                continue
            stack, x0, y0, x1, y1, n = [(x, y)], x, y, x, y, 0
            seen[y, x] = True
            while stack and n < w * h // 4:
                cx, cy = stack.pop()
                n += 1
                x0, y0, x1, y1 = min(x0, cx), min(y0, cy), max(x1, cx), max(y1, cy)
                for dx, dy in ((2, 0), (-2, 0), (0, 2), (0, -2)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < w and 0 <= ny < h and not seen[ny, nx] and _close(tuple(int(v) for v in q[ny, nx]), tone, 12):
                        seen[ny, nx] = True
                        stack.append((nx, ny))
            area = (x1 - x0) * (y1 - y0)
            if area < w * h * 0.012 or n < area * 0.25:
                continue
            kind = "band" if (x1 - x0) > 0.7 * w and (y1 - y0) < 0.22 * h else "panel"
            out.append({"box": [x0 * kx, y0 * ky, (x1 + 1) * kx, (y1 + 1) * ky],
                        "fill": "#%02X%02X%02X" % tone, "kind": kind})
            if len(out) >= 24:
                return out
    return out


def strokes(a: np.ndarray, W: float, H: float) -> list[dict]:
    """Long horizontal and vertical ink runs: rules, axes, table lines."""
    gray = a.mean(axis=2)
    h, w = gray.shape
    kx, ky = W / w, H / h
    g = np.abs(gray.astype(np.int16) - np.median(gray))
    ink = g > max(18, np.percentile(g, 82))
    out = []
    row = ink.mean(axis=1)
    for y in np.flatnonzero(row > 0.18):
        xs = np.flatnonzero(ink[y])
        if len(xs) < w * 0.12:
            continue
        out.append({"box": [xs[0] * kx, y * ky, xs[-1] * kx, y * ky], "kind": "h"})
    col = ink.mean(axis=0)
    for x in np.flatnonzero(col > 0.18):
        ys = np.flatnonzero(ink[:, x])
        if len(ys) < h * 0.12:
            continue
        out.append({"box": [x * kx, ys[0] * ky, x * kx, ys[-1] * ky], "kind": "v"})
    return _thin_segs(out, 3)


def tables(segs: list[dict], W: float, H: float) -> list[dict]:
    hs = [s for s in segs if s["kind"] == "h"]
    vs = [s for s in segs if s["kind"] == "v"]
    ys = _cluster([s["box"][1] for s in hs], 4)
    xs = _cluster([s["box"][0] for s in vs], 4)
    if len(ys) < 3 or len(xs) < 3:
        return []
    if (ys[-1] - ys[0]) * (xs[-1] - xs[0]) < 0.04 * W * H:
        return []
    return [{"box": [xs[0], ys[0], xs[-1], ys[-1]], "rows": len(ys) - 1, "cols": len(xs) - 1,
             "cells": [[""] * (len(xs) - 1) for _ in range(len(ys) - 1)]}]


# ------------------------------------------------------------------ charts from bars

def bar_groups(a: np.ndarray, W: float, H: float) -> list[dict]:
    """Solid rectangles that look like columns, a waterfall, or a combo (bars plus a line)."""
    h, w = a.shape[:2]
    kx, ky = W / w, H / h
    q = (a.astype(np.int16) // 20) * 20
    bg = tuple(int(v) for v in np.median(q.reshape(-1, 3), axis=0))
    blobs = _blobs(q, bg, min_px=max(8, w * h // 8000))
    rects = []
    for x0, y0, x1, y1, tone, n in blobs:
        bw, bh = x1 - x0, y1 - y0
        if bw < 3 or bh < 3 or n < bw * bh * 0.45:
            continue
        if bh > bw * 1.15 or bw > bh * 1.15:
            rects.append({"box": [x0 * kx, y0 * ky, x1 * kx, y1 * ky], "fill": "#%02X%02X%02X" % tone,
                          "px": (x0, y0, x1, y1)})
    return _group_rects(rects, W, H)


def bar_groups_from_fills(fills: list, W: float, H: float) -> list[dict]:
    rects = []
    for box, col in fills:
        x0, y0, x1, y1 = box
        bw, bh = x1 - x0, y1 - y0
        if bw * bh > 0.2 * W * H or bw < 4 or bh < 4:
            continue
        if bh > bw * 1.1 or bw > bh * 1.1:
            rects.append({"box": [x0, y0, x1, y1], "fill": col})
    return _group_rects(rects, W, H)


def _group_rects(rects: list[dict], W: float, H: float) -> list[dict]:
    if len(rects) < 3:
        return []
    out = []
    # columns: similar width, shared bottom
    for key, items in _bucket(rects, lambda r: (round((r["box"][2] - r["box"][0]) / max(2, W * 0.01)), round(r["box"][3] / max(2, H * 0.02)))).items():
        if len(items) < 3:
            continue
        items = sorted(items, key=lambda r: r["box"][0])
        step = [b["box"][0] - a["box"][0] for a, b in zip(items, items[1:])]
        if not step or max(step) - min(step) > max(8, 0.25 * statistics.median(step)):
            continue
        heights = [r["box"][3] - r["box"][1] for r in items]
        if len(set(round(v / 3) for v in heights)) < 2:
            continue
        out.append({"kind": "column", "bars": items, "box": _union(items)})
    # waterfall: similar width, even x, bottoms not shared
    used = {id(r) for g in out for r in g["bars"]}
    rest = [r for r in rects if id(r) not in used]
    for items in _bucket(rest, lambda r: round((r["box"][2] - r["box"][0]) / max(2, W * 0.01))).values():
        if len(items) < 4:
            continue
        items = sorted(items, key=lambda r: r["box"][0])
        step = [b["box"][0] - a["box"][0] for a, b in zip(items, items[1:])]
        bottoms = [r["box"][3] for r in items]
        if not step or max(step) - min(step) > max(8, 0.25 * statistics.median(step)):
            continue
        if max(bottoms) - min(bottoms) < 8:
            continue
        out.append({"kind": "waterfall", "bars": items, "box": _union(items)})
    # hbars
    for items in _bucket([r for r in rects if (r["box"][2] - r["box"][0]) > (r["box"][3] - r["box"][1]) * 1.2],
                         lambda r: (round((r["box"][3] - r["box"][1]) / max(2, H * 0.01)), round(r["box"][0] / max(2, W * 0.02)))).values():
        if len(items) < 3:
            continue
        items = sorted(items, key=lambda r: r["box"][1])
        out.append({"kind": "hbar", "bars": items, "box": _union(items)})
    return out


def charts_of(groups: list[dict], segs: list[dict], texts: list[dict], W: float, H: float) -> list[dict]:
    out = []
    lines = [s for s in segs if s["kind"] == "h" and (s["box"][2] - s["box"][0]) > W * 0.2]
    for g in groups:
        bars = g["bars"]
        kind = g["kind"]
        values = [round(r["box"][3] - r["box"][1], 1) for r in bars] if kind != "hbar" else [round(r["box"][2] - r["box"][0], 1) for r in bars]
        cats = _labels(bars, texts, kind)
        if sum(c == str(i) for i, c in enumerate(cats, 1)) > len(cats) / 2:
            cats = [chr(65 + i) for i in range(len(bars))]
        color = collections.Counter(r.get("fill") or "#1F4E79" for r in bars).most_common(1)[0][0]
        series = [{"name": "", "values": values, "color": color}]
        box = list(g["box"])
        # a line near the columns -> combo
        if kind == "column" and any(_near_line(s, box) for s in segs if s["kind"] == "h" and (s["box"][2] - s["box"][0]) < W * 0.9):
            poly = [s for s in segs if s["kind"] not in ("h", "v") or True]
            if any((s["box"][3] - s["box"][1]) > 8 and _over(s["box"], box) > 0.2 for s in segs):
                kind, series = "combo", [series[0], {"name": "line", "values": list(values), "type": "line"}]
        if kind == "waterfall":
            series[0]["values"] = _waterfall_values(bars)
        out.append({"kind": kind, "box": box, "categories": cats, "series": series, "bars": bars})
    return out


def _waterfall_values(bars: list[dict]) -> list[float]:
    """Signed steps from floating bars: first and last are totals, the middle ones go up or down."""
    bars = sorted(bars, key=lambda r: r["box"][0])
    h = [r["box"][3] - r["box"][1] for r in bars]
    if len(h) < 3:
        return h
    out = [round(h[0], 1)]
    for i in range(1, len(h) - 1):
        sign = 1 if bars[i]["box"][1] + 2 < bars[i - 1]["box"][3] else -1
        # a bar whose top meets the previous top is a rise sitting on the running total
        if abs(bars[i]["box"][1] - bars[i - 1]["box"][1]) < 6:
            sign = -1
        if abs(bars[i]["box"][3] - bars[i - 1]["box"][3]) < 6:
            sign = 1
        out.append(round(sign * h[i], 1))
    out.append(round(h[-1], 1))
    return out


def _labels(bars: list[dict], texts: list[dict], kind: str) -> list[str]:
    out = []
    for i, r in enumerate(bars, 1):
        b = r["box"]
        mid = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        if kind == "hbar":
            near = [t for t in texts if t["box"][1] - 4 <= mid[1] <= t["box"][3] + 4 and 0 <= b[0] - t["box"][2] < 160]
        else:
            near = [t for t in texts if t["box"][0] - 4 <= mid[0] <= t["box"][2] + 4 and 0 <= t["box"][1] - b[3] < 36]
        out.append((near[0]["text"] if near else str(i))[:30])
    return out


# ------------------------------------------------------------------ pictures, alignment, ocr

def pictures(a: np.ndarray, W: float, H: float, tabs: list, charts: list) -> list[dict]:
    """Busy patches that are not a table or a chart: photos and icons."""
    h, w = a.shape[:2]
    kx, ky = W / w, H / h
    step = 16
    var = np.zeros((h // step, w // step))
    for iy, y in enumerate(range(0, h - step, step)):
        for ix, x in enumerate(range(0, w - step, step)):
            var[iy, ix] = a[y:y + step, x:x + step].reshape(-1, 3).std()
    taken = [t["box"] for t in tabs] + [c["box"] for c in charts]
    out = []
    used = np.zeros_like(var, dtype=bool)
    for iy in range(var.shape[0]):
        for ix in range(var.shape[1]):
            if used[iy, ix] or var[iy, ix] < 28:
                continue
            x0 = ix
            y0 = iy
            x1, y1 = ix, iy
            stack = [(ix, iy)]
            used[iy, ix] = True
            while stack:
                cx, cy = stack.pop()
                x0, y0, x1, y1 = min(x0, cx), min(y0, cy), max(x1, cx), max(y1, cy)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= ny < var.shape[0] and 0 <= nx < var.shape[1] and not used[ny, nx] and var[ny, nx] >= 22:
                        used[ny, nx] = True
                        stack.append((nx, ny))
            box = [x0 * step * kx, y0 * step * ky, min(W, (x1 + 1) * step * kx), min(H, (y1 + 1) * step * ky)]
            if (box[2] - box[0]) * (box[3] - box[1]) < 0.008 * W * H:
                kind = "icon"
            else:
                kind = "photo"
            if any(_over(box, t) > 0.4 for t in taken):
                continue
            out.append({"box": box, "kind": kind})
            if len(out) >= 16:
                return out
    return out


def alignment(texts: list[dict], regs: list[dict], W: float, H: float) -> dict:
    boxes = [t["box"] for t in texts] + [r["box"] for r in regs]
    if not boxes:
        return {"cols": 1, "rows": 1, "margins": [round(W * .06, 1)] * 4, "gap": round(W * .02, 1), "xs": [], "ys": []}
    xs = _cluster([b[0] for b in boxes] + [b[2] for b in boxes], max(6, W * 0.015))
    ys = _cluster([b[1] for b in boxes], max(6, H * 0.02))
    left = min(b[0] for b in boxes)
    top = min(b[1] for b in boxes)
    right = max(b[2] for b in boxes)
    bot = max(b[3] for b in boxes)
    gaps = [b - a for a, b in zip(xs, xs[1:]) if b - a > W * 0.02] or [W * 0.02]
    cols = max(1, sum(1 for x in xs if 0.08 * W < x < 0.92 * W) // 2 or 1)
    return {"cols": min(6, cols), "rows": min(12, max(1, len(ys))), "margins": [round(left, 1), round(top, 1), round(W - right, 1), round(H - bot, 1)],
            "gap": round(statistics.median(gaps), 1), "xs": [round(x, 1) for x in xs[:12]], "ys": [round(y, 1) for y in ys[:16]]}


def connectors(segs: list[dict], regs: list[dict], W: float, H: float) -> list[dict]:
    """Short strokes that join two regions: arrows and process links."""
    out = []
    for s in segs:
        b = s["box"]
        length = math.hypot(b[2] - b[0], b[3] - b[1])
        if length < 12 or length > 0.45 * max(W, H):
            continue
        ends = [(b[0], b[1]), (b[2], b[3])]
        hit = []
        for r in regs:
            rb = r["box"]
            for p in ends:
                if rb[0] - 8 <= p[0] <= rb[2] + 8 and rb[1] - 8 <= p[1] <= rb[3] + 8:
                    hit.append(tuple(rb))
        if len(set(hit)) >= 2:
            out.append({"box": b, "kind": "arrow" if s["kind"] not in ("h", "v") else "link"})
    return out[:30]


def ocr_lines(png: bytes, width: float) -> list[dict]:
    """Words and places from RapidOCR when it is on this computer. Empty list if it is not."""
    try:
        from . import any_sample as A
        return A._ocr_lines(png, width)
    except Exception:
        return []


# ------------------------------------------------------------------ helpers

def _tbox(t: dict) -> dict:
    return {k: t[k] for k in ("text", "box", "size", "color", "bold") if k in t} | {"box": list(t["box"])}


def _xywh(b, W, H) -> dict:
    return {"x": _fr(b[0], W), "y": _fr(b[1], H), "w": _fr(b[2] - b[0], W), "h": _fr(b[3] - b[1], H)}


def _fr(v, span) -> float:
    return round(max(0.0, min(1.0, float(v) / max(span, 1e-6))), 4)


def _close(a, b, n) -> bool:
    return abs(a[0] - b[0]) <= n and abs(a[1] - b[1]) <= n and abs(a[2] - b[2]) <= n


def _cluster(v: list[float], near: float) -> list[float]:
    out: list[list[float]] = []
    for x in sorted(v):
        if out and x - out[-1][-1] <= near:
            out[-1].append(x)
        else:
            out.append([x])
    return [sum(g) / len(g) for g in out]


def _bucket(items, key) -> dict:
    d: dict = {}
    for x in items:
        d.setdefault(key(x), []).append(x)
    return d


def _union(items: list[dict]) -> list[float]:
    return [min(r["box"][0] for r in items), min(r["box"][1] for r in items),
            max(r["box"][2] for r in items), max(r["box"][3] for r in items)]


def _over(a, b) -> float:
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return w * h / max(1e-6, (a[2] - a[0]) * (a[3] - a[1])) if w > 0 and h > 0 else 0.0


def _near_line(s, box) -> bool:
    b = s["box"]
    return box[0] - 8 <= b[0] <= box[2] + 8 and box[1] - 8 <= b[1] <= box[3] + 8


def _thin_segs(segs: list[dict], near: float) -> list[dict]:
    out = []
    for s in sorted(segs, key=lambda x: (x["kind"], x["box"][1] if x["kind"] == "h" else x["box"][0])):
        if out and out[-1]["kind"] == s["kind"]:
            a, b = out[-1]["box"], s["box"]
            if s["kind"] == "h" and abs(a[1] - b[1]) < near and abs(a[0] - b[0]) < 40:
                continue
            if s["kind"] == "v" and abs(a[0] - b[0]) < near and abs(a[1] - b[1]) < 40:
                continue
        out.append(s)
    return out


def _blobs(q: np.ndarray, bg, min_px: int) -> list[tuple]:
    h, w = q.shape[:2]
    seen = np.zeros((h, w), dtype=bool)
    out = []
    for y in range(0, h, 2):
        for x in range(0, w, 2):
            if seen[y, x]:
                continue
            tone = tuple(int(v) for v in q[y, x])
            if _close(tone, bg, 20) or sum(tone) > 730:
                continue
            stack, x0, y0, x1, y1, n = [(x, y)], x, y, x, y, 0
            seen[y, x] = True
            while stack and n < 20000:
                cx, cy = stack.pop()
                n += 1
                x0, y0, x1, y1 = min(x0, cx), min(y0, cy), max(x1, cx), max(y1, cy)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < w and 0 <= ny < h and not seen[ny, nx] and _close(tuple(int(v) for v in q[ny, nx]), tone, 14):
                        seen[ny, nx] = True
                        stack.append((nx, ny))
            if n >= min_px:
                out.append((x0, y0, x1 + 1, y1 + 1, tone, n))
            if len(out) >= 80:
                return out
    return out


def _merge_regs(regs: list[dict], extra: list[dict]) -> list[dict]:
    out = list(extra)
    for r in regs:
        if not any(_over(r["box"], e["box"]) > 0.5 for e in out):
            out.append(r)
    return out[:40]


def _merge_pics(pics: list[dict], photos: list[dict], W: float, H: float) -> list[dict]:
    out = [{"box": list(p["box"]), "kind": "photo", "png": p.get("png")} for p in photos]
    for p in pics:
        if not any(_over(p["box"], q["box"]) > 0.4 for q in out):
            out.append(p)
    return out
