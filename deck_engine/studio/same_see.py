"""Local, deterministic reading of a slide image or PDF page: no model.

Gives the LLM harness (and the fidelity check) the same structure a vision model would name:
text with places, regions, palette, lines, tables, chart areas, pictures, icons, alignment and spacing.
Works offline. A vision model, when present, is extra evidence on top of this, never a replacement.
"""
from __future__ import annotations

import collections
import copy
import hashlib
import io
import re
import statistics

import numpy as np
from PIL import Image

# boxes are [x0, y0, x1, y1] in the page's own units (pixels of the PNG, or PDF points when given)
NUM = re.compile(r"^-?\d+(?:\.\d+)?%?$")


_PAGE_CACHE: dict[bytes, dict] = {}


def page(png: bytes, size: tuple[float, float] | None = None, *, lines: list | None = None,
         fills: list | None = None, photos: list | None = None) -> dict:
    """What stands on one picture. `lines`/`fills`/`photos` are extras measured from a PDF, in the same units as `size`."""
    if size is None and lines is None and fills is None and photos is None:
        key = hashlib.sha256(png).digest()
        hit = _PAGE_CACHE.get(key)
        if hit is not None:
            return copy.deepcopy(hit)
        got = _page(png)
        if len(_PAGE_CACHE) >= 64:
            _PAGE_CACHE.clear()
        _PAGE_CACHE[key] = got
        return copy.deepcopy(got)
    return _page(png, size, lines=lines, fills=fills, photos=photos)


def _page(png: bytes, size: tuple[float, float] | None = None, *, lines: list | None = None,
          fills: list | None = None, photos: list | None = None) -> dict:
    im = Image.open(io.BytesIO(png)).convert("RGB")
    W, H = size or im.size
    arr = np.asarray(im)
    pal = palette(arr)
    regs = regions(arr, W, H)
    segs = strokes(arr, W, H)
    if fills:
        regs = _merge_regs(regs, [{"box": list(b), "fill": c, "kind": "panel"} for b, c in fills])
    texts = list(lines) if lines else ocr_lines(png, W)
    tabs = tables(segs, W, H, texts)
    bars = bar_groups_from_fills(fills or [], W, H) if fills else bar_groups(arr, W, H)
    charts = charts_of(bars, segs, texts, arr if not fills else None, W, H, tabs)
    regs = [r for r in regs if not any(_over(r["box"], c["box"]) > 0.4 for c in charts)]
    pics = pictures(arr, W, H, tabs, charts, regs)
    if photos:
        pics = _merge_pics(pics, photos, W, H)
    conn = connectors(segs, regs, arr, W, H)
    align = alignment(texts, regs, W, H)
    return {
        "size": [round(W, 2), round(H, 2)], "px": list(im.size),
        "ocr": "pdf" if lines else ("local" if texts else "none"),
        "texts": [_tbox(t) for t in texts], "regions": regs[:40], "palette": pal, "lines": segs[:80],
        "tables": tabs[:8], "charts": charts[:8], "pictures": pics[:20], "align": align,
        "connectors": conn,
    }


def of_pdf_page(page_obj) -> dict:
    """A PDF page: vector words, fills and rules. Palette still comes from a raster of the page."""
    from .. import pdfread
    from . import any_sample as A
    W, H = pdfread.page_size(page_obj)
    png = pdfread.render_png(page_obj, width=1600)
    im = Image.open(io.BytesIO(png)).convert("RGB")
    arr = np.asarray(im)
    texts = A._pdf_lines(page_obj)
    ocr = "pdf"
    if not texts or sum(len(t.get("text") or "") for t in texts) < 4:
        texts = ocr_lines(png, W)
        ocr = "local" if texts else "none"
    across, down, fills = A._rules(page_obj)
    segs = [{"box": [a[1], a[0], a[2], a[0]], "kind": "h"} for a in across] + [{"box": [d[0], d[1], d[0], d[2]], "kind": "v"} for d in down]
    photos = A._pictures(page_obj, (W, H))
    pal = palette(arr)
    regs = regions(arr, W, H)
    if fills:
        regs = _merge_regs(regs, [{"box": list(b), "fill": c, "kind": "panel"} for b, c in fills])
    tabs = tables(segs, W, H, texts)
    bars = bar_groups_from_fills(fills or [], W, H)
    if not bars and ocr != "pdf":
        bars = bar_groups(arr, W, H)
    charts = charts_of(bars, segs, texts, arr if ocr != "pdf" else None, W, H, tabs)
    regs = [r for r in regs if not any(_over(r["box"], c["box"]) > 0.4 for c in charts)]
    pics = pictures(arr, W, H, tabs, charts, regs)
    if photos:
        pics = _merge_pics(pics, photos, W, H)
    conn = connectors(segs, regs, arr if ocr != "pdf" else None, W, H)
    align = alignment(texts, regs, W, H)
    return {
        "size": [round(W, 2), round(H, 2)], "px": list(im.size),
        "ocr": ocr,
        "texts": [_tbox(t) for t in texts], "regions": regs[:40], "palette": pal, "lines": segs[:80],
        "tables": tabs[:8], "charts": charts[:8], "pictures": pics[:20], "align": align,
        "connectors": conn,
    }


def prompt_of(s: dict) -> str:
    """Plain text the writer model reads: geometry, not pixels. Safe to send; no keys, no file bytes."""
    W, H = s.get("size") or [1, 1]
    out = [f"Local reading of the sample page ({W:.0f} x {H:.0f}). Rebuild native, editable parts; copy places."]
    if s.get("ocr") == "none":
        out.append("No text was read (no local OCR on this computer). Use the picture for words.")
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
        if float(c.get("confidence") or 0) < 0.8:
            continue
        b = c["box"]
        out.append(f"CHART {c.get('kind')} conf={c.get('confidence')} [{_fr(b[0], W):.3f},{_fr(b[1], H):.3f},{_fr(b[2], W):.3f},{_fr(b[3], H):.3f}] cats={c.get('categories')} series={c.get('series')}")
    for t in (s.get("tables") or []):
        b = t["box"]
        cells = t.get("cells") or []
        shown = " | ".join(" / ".join(str(c) for c in row) for row in cells[:6])
        out.append(f"TABLE {t.get('rows')}x{t.get('cols')} conf={t.get('confidence', 1)} [{_fr(b[0], W):.3f},{_fr(b[1], H):.3f},{_fr(b[2], W):.3f},{_fr(b[3], H):.3f}] cells={shown[:200]}")
    for p in (s.get("pictures") or [])[:12]:
        b = p["box"]
        out.append(f"PICTURE {p.get('kind')} [{_fr(b[0], W):.3f},{_fr(b[1], H):.3f},{_fr(b[2], W):.3f},{_fr(b[3], H):.3f}]")
    for c in (s.get("connectors") or [])[:20]:
        if float(c.get("confidence") or 1) < 0.8:
            continue
        b = c["box"]
        out.append(f"CONNECTOR {c.get('kind')} conf={c.get('confidence', 1)} [{_fr(b[0], W):.3f},{_fr(b[1], H):.3f},{_fr(b[2], W):.3f},{_fr(b[3], H):.3f}]")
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
    """Engine chart block from printed labels and values. None when the numbers were guessed."""
    if not c.get("printed") and float(c.get("confidence") or 0) < 0.8:
        return None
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
    look = {"gridlines": False, "labels": True, "legend": "none" if len(series) == 1 else "top", "gap": 60}
    if isinstance(c.get("look"), dict):
        look = {**look, **{k: v for k, v in c["look"].items() if k in look or k in ("grid_color", "y_min", "y_max", "number_format", "markers", "font_size")}}
    unit = str(c.get("unit") or "")[:12]
    if kind == "waterfall":
        return {"chart": "waterfall", "panel": False, "categories": cats, "values": series[0]["values"],
                "totals": c.get("totals") or [0, len(cats) - 1], "unit": unit, "look": look}
    if kind == "combo":
        if len(series) == 1:
            series.append({**series[0], "name": (series[0]["name"] or "line") + " line", "type": "line"})
        elif not any(x.get("type") == "line" for x in series[1:]):
            series[-1]["type"] = "line"
        look["legend"] = "top"
        return {"chart": "combo", "panel": False, "categories": cats, "series": series, "unit": unit, "look": look}
    if kind == "donut":
        series = series[:1]
        return {"chart": "donut", "panel": False, "categories": cats, "series": series, "unit": unit}
    return {"chart": kind, "panel": False, "categories": cats, "series": series, "unit": unit, "look": look}


def chart_from_crop(png: bytes) -> dict | None:
    """A picture of a chart: bars, a waterfall, or bars-plus-line become a native chart. None when it is just a photo."""
    im = Image.open(io.BytesIO(png)).convert("RGB")
    W, H = im.size
    arr = np.asarray(im)
    bars = bar_groups(arr, W, H)
    if not bars:
        return None
    texts = ocr_lines(png, W)
    charts = charts_of(bars, strokes(arr, W, H), texts, arr, W, H, [])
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
    """Large flat colour fields: cards, bands, title bars. Light cards on white are kept."""
    h, w = a.shape[:2]
    q = (a.astype(np.int16) // 16) * 16
    kx, ky = W / w, H / h
    seen = np.zeros((h, w), dtype=bool)
    out = []
    bg = _page_bg(q)
    step = 2
    for y in range(0, h, 4):
        for x in range(0, w, 4):
            if seen[y, x]:
                continue
            tone = tuple(int(v) for v in q[y, x])
            if _close(tone, bg, 10):
                continue
            stack, x0, y0, x1, y1, n = [(x, y)], x, y, x, y, 0
            seen[y, x] = True
            while stack and n < w * h:
                cx, cy = stack.pop()
                n += 1
                x0, y0, x1, y1 = min(x0, cx), min(y0, cy), max(x1, cx), max(y1, cy)
                for dx, dy in ((step, 0), (-step, 0), (0, step), (0, -step)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < w and 0 <= ny < h and not seen[ny, nx] and _close(tuple(int(v) for v in q[ny, nx]), tone, 10):
                        seen[ny, nx] = True
                        stack.append((nx, ny))
            bw, bh = x1 - x0 + 1, y1 - y0 + 1
            sampled = max(1, (bw // step) * (bh // step))
            if bw * bh < w * h * 0.008 or n < sampled * 0.18:
                continue
            if bh > 0.85 * h and bw > 0.85 * w:
                continue
            if bw < 0.14 * w and bh > 1.4 * bw:
                continue
            if bw > 0.7 * w and bh < 0.22 * h:
                kind = "band"
            elif 0.08 * w < bw < 0.55 * w and 0.18 * h < bh < 0.75 * h:
                kind = "card"
            else:
                kind = "panel"
            out.append({"box": [x0 * kx, y0 * ky, (x1 + 1) * kx, (y1 + 1) * ky],
                        "fill": "#%02X%02X%02X" % tone, "kind": kind})
            if len(out) >= 24:
                return out
    return out


def strokes(a: np.ndarray, W: float, H: float) -> list[dict]:
    """Thin long ink runs: table rules, axes. Text rows and thick bars are not lines."""
    gray = a.mean(axis=2)
    h, w = gray.shape
    kx, ky = W / w, H / h
    g = np.abs(gray.astype(np.int16) - np.median(gray))
    ink = g > max(22, float(np.percentile(g, 88)))
    out = []
    for y in range(h):
        xs = np.flatnonzero(ink[y])
        if len(xs) < w * 0.18:
            continue
        runs = np.split(xs, np.where(np.diff(xs) > 3)[0] + 1)
        long = [r for r in runs if len(r) >= w * 0.18]
        if not long:
            continue
        thick = 1
        for yy in range(y + 1, min(h, y + 6)):
            if ink[yy].mean() >= ink[y].mean() * 0.6:
                thick += 1
            else:
                break
        if thick > 5:
            continue
        for r in long:
            out.append({"box": [float(r[0]) * kx, y * ky, float(r[-1]) * kx, y * ky], "kind": "h"})
    for x in range(w):
        ys = np.flatnonzero(ink[:, x])
        if len(ys) < h * 0.12:
            continue
        runs = np.split(ys, np.where(np.diff(ys) > 3)[0] + 1)
        long = [r for r in runs if len(r) >= h * 0.12]
        if not long:
            continue
        thick = 1
        for xx in range(x + 1, min(w, x + 6)):
            if ink[:, xx].mean() >= ink[:, x].mean() * 0.6:
                thick += 1
            else:
                break
        if thick > 5:
            continue
        for r in long:
            out.append({"box": [x * kx, float(r[0]) * ky, x * kx, float(r[-1]) * ky], "kind": "v"})
    return _thin_segs(out, 4)


def tables(segs: list[dict], W: float, H: float, texts: list | None = None) -> list[dict]:
    """A real ruled grid. Text rows are not rules; noise is not a 60x95 table. Cells take OCR words."""
    hs = [s for s in segs if s["kind"] == "h" and (s["box"][2] - s["box"][0]) > W * 0.22]
    vs = [s for s in segs if s["kind"] == "v" and (s["box"][3] - s["box"][1]) > H * 0.12]
    ys = _cluster([s["box"][1] for s in hs], max(4, H * 0.008))
    xs = _cluster([s["box"][0] for s in vs], max(4, W * 0.008))
    if not (3 <= len(ys) <= 16 and 3 <= len(xs) <= 12):
        return []
    ystep = [b - a for a, b in zip(ys, ys[1:])]
    xstep = [b - a for a, b in zip(xs, xs[1:])]
    if min(ystep) <= 0 or max(ystep) / min(ystep) > 2.8:
        return []
    if min(xstep) <= 0 or max(xstep) / min(xstep) > 4.0:
        return []
    if (ys[-1] - ys[0]) * (xs[-1] - xs[0]) < 0.05 * W * H:
        return []
    rows, cols = len(ys) - 1, len(xs) - 1
    cells = [[""] * cols for _ in range(rows)]
    for t in texts or []:
        b = t.get("box") or [0, 0, 0, 0]
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if not (xs[0] - 4 <= cx <= xs[-1] + 4 and ys[0] - 4 <= cy <= ys[-1] + 4):
            continue
        c = max(0, min(cols - 1, sum(1 for x in xs[1:] if cx >= x)))
        r = max(0, min(rows - 1, sum(1 for y in ys[1:] if cy >= y)))
        word = str(t.get("text") or "").strip()
        if word:
            cells[r][c] = (cells[r][c] + " " + word).strip() if cells[r][c] else word
    return [{"box": [xs[0], ys[0], xs[-1], ys[-1]], "rows": rows, "cols": cols, "cells": cells}]


# ------------------------------------------------------------------ charts from bars

def bar_groups(a: np.ndarray, W: float, H: float) -> list[dict]:
    """Solid rectangles that look like columns, a waterfall, or a combo (bars plus a line)."""
    h, w = a.shape[:2]
    kx, ky = W / w, H / h
    q = (a.astype(np.int16) // 20) * 20
    bg = _page_bg(q)
    blobs = _blobs(q, bg, min_px=max(8, w * h // 8000))
    rects = []
    for x0, y0, x1, y1, tone, n in blobs:
        bw, bh = x1 - x0, y1 - y0
        if bw < 3 or bh < 3 or n < bw * bh * 0.35:
            continue
        if bh >= bw * 0.75 or bw > bh * 1.15:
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
    for items in _bucket(rects, lambda r: (round((r["box"][2] - r["box"][0]) / max(2, W * 0.01)),
                                           round(r["box"][3] / max(2, H * 0.03)))).values():
        if len(items) < 3:
            continue
        items = sorted(items, key=lambda r: r["box"][0])
        if not _even_x(items, W):
            continue
        heights = [r["box"][3] - r["box"][1] for r in items]
        if len(set(round(v / 4) for v in heights)) < 2:
            continue
        box = _union(items)
        if max(heights) < 0.08 * H or (box[2] - box[0]) < 0.18 * W:
            continue
        out.append({"kind": "column", "bars": items, "box": box})
    used = {id(r) for g in out for r in g["bars"]}
    rest = [r for r in rects if id(r) not in used]
    for items in _bucket(rest, lambda r: round((r["box"][2] - r["box"][0]) / max(2, W * 0.01))).values():
        if len(items) < 4:
            continue
        items = sorted(items, key=lambda r: r["box"][0])
        bottoms = [r["box"][3] for r in items]
        if not _even_x(items, W):
            continue
        if max(bottoms) - min(bottoms) < 8:
            continue
        box = _union(items)
        heights = [r["box"][3] - r["box"][1] for r in items]
        if (box[2] - box[0]) < 0.18 * W or max(heights) < 0.08 * H:
            continue
        out.append({"kind": "waterfall", "bars": items, "box": box})
    for items in _bucket([r for r in rects if (r["box"][2] - r["box"][0]) > (r["box"][3] - r["box"][1]) * 1.2],
                         lambda r: (round((r["box"][3] - r["box"][1]) / max(2, H * 0.01)), round(r["box"][0] / max(2, W * 0.02)))).values():
        if len(items) < 3:
            continue
        items = sorted(items, key=lambda r: r["box"][1])
        out.append({"kind": "hbar", "bars": items, "box": _union(items)})
    return _best_groups(out)


def charts_of(groups: list[dict], segs: list[dict], texts: list[dict], arr: np.ndarray | None,
              W: float, H: float, tabs: list | None = None) -> list[dict]:
    """Emit a chart only when every bar has a unique printed number and a real label."""
    out = []
    tabs = tabs or []
    for g in groups:
        bars = g["bars"]
        kind = g["kind"]
        box = list(g["box"])
        if any(_over(box, t["box"]) > 0.25 or _over(t["box"], box) > 0.25 for t in tabs):
            continue
        printed = _printed_values(bars, texts, kind)
        cats = _printed_labels(bars, texts, kind)
        if printed is None or cats is None:
            continue
        if _plot_values(box, texts) > len(printed) + 1:
            continue
        if kind == "waterfall" and not _hanging(bars):
            continue
        color = collections.Counter(r.get("fill") or "#1F4E79" for r in bars).most_common(1)[0][0]
        series = [{"name": "", "values": printed, "color": color}]
        row = {"kind": kind, "box": box, "categories": cats, "series": series, "bars": bars,
               "printed": True, "confidence": 1.0}
        if kind == "waterfall":
            series[0]["values"] = _signed_waterfall(bars, printed)
            totals = [i for i, r in enumerate(bars) if _is_total(r, bars)]
            row["totals"] = totals if len(totals) >= 2 else [0, len(bars) - 1]
        out.append(row)
    return out


def _plot_values(box: list, texts: list[dict]) -> int:
    """How many printed numbers sit in the plot, ignoring a y-axis on the left and years."""
    n = 0
    for t in texts or []:
        b = t.get("box") or [0, 0, 0, 0]
        if b[2] < box[0] - 2:
            continue
        if _over(b, box) <= 0 and _over(box, b) <= 0:
            continue
        raw = str(t.get("text") or "").strip().replace(",", "").rstrip("%")
        if not re.fullmatch(r"-?\d+(?:\.\d+)?", raw):
            continue
        found = float(raw)
        if 1900 <= found <= 2100 and found == int(found):
            continue
        n += 1
    return n


def _printed_values(bars: list[dict], texts: list[dict], kind: str) -> list[float] | None:
    """One unused printed number per bar, sitting outside the fill. None if any bar is missing one."""
    used: set[int] = set()
    out: list[float] = []
    for r in bars:
        b = r["box"]
        hits = []
        for i, t in enumerate(texts or []):
            if i in used:
                continue
            found = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", str(t.get("text") or ""))]
            if len(found) != 1:
                continue
            tb = t["box"]
            tmid = (tb[0] + tb[2]) / 2
            if kind == "hbar":
                mid = (b[1] + b[3]) / 2
                if abs((tb[1] + tb[3]) / 2 - mid) < 18 and 0 <= tb[0] - b[2] < 90:
                    hits.append((i, found[0]))
            else:
                mid = (b[0] + b[2]) / 2
                if abs(tmid - mid) <= max(12, (b[2] - b[0]) * 0.55) and tb[3] <= b[1] + 4 and tb[1] >= b[1] - 56:
                    hits.append((i, found[0]))
        if len(hits) != 1:
            return None
        used.add(hits[0][0])
        out.append(hits[0][1])
    return out or None


def _printed_labels(bars: list[dict], texts: list[dict], kind: str) -> list[str] | None:
    """Category words under (or beside) each bar. None if a bar has no real label."""
    out = []
    for i, r in enumerate(bars):
        b = r["box"]
        mid = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        if kind == "hbar":
            near = [t for t in texts or [] if not NUM.match(str(t.get("text") or "").strip().rstrip("%"))
                    and t["box"][1] - 4 <= mid[1] <= t["box"][3] + 4 and 0 <= b[0] - t["box"][2] < 160]
        else:
            near = [t for t in texts or [] if not NUM.match(str(t.get("text") or "").strip().rstrip("%"))
                    and t["box"][0] - 8 <= mid[0] <= t["box"][2] + 8 and 0 <= t["box"][1] - b[3] < 48]
        if not near:
            return None
        lab = str(near[0].get("text") or "")[:30]
        if lab in (str(i + 1), chr(65 + i)):
            return None
        out.append(lab)
    return out


def _hanging(bars: list[dict]) -> bool:
    bottoms = [r["box"][3] for r in bars]
    return max(bottoms) - min(bottoms) >= 8


def _signed_waterfall(bars: list[dict], printed: list[float]) -> list[float]:
    out = [printed[0]]
    for i in range(1, len(printed) - 1):
        mag = abs(printed[i])
        fill = (bars[i].get("fill") or "").upper()
        sign = 1
        if fill.startswith("#") and len(fill) == 7:
            r, g, b = int(fill[1:3], 16), int(fill[3:5], 16), int(fill[5:7], 16)
            if r > g + 20 and r > b + 20:
                sign = -1
        elif abs(bars[i]["box"][1] - bars[i - 1]["box"][1]) < 6:
            sign = -1
        out.append(round(sign * mag, 1))
    if len(printed) > 1:
        out.append(printed[-1])
    return out


def _bar_values(bars: list[dict], texts: list[dict], kind: str) -> list[float] | None:
    """Printed numbers only. None when a bar has no unique printed figure."""
    return _printed_values(bars, texts, kind)


def _waterfall_values(bars: list[dict], texts: list[dict] | None = None) -> list[float]:
    """Signed steps: printed numbers when present; else height, negative when the bar hangs from the running top."""
    bars = sorted(bars, key=lambda r: r["box"][0])
    printed = _bar_values(bars, texts or [], "column")
    h = [r["box"][3] - r["box"][1] for r in bars]
    out = [printed[0] if printed else round(h[0], 1)]
    for i in range(1, len(h) - 1):
        mag = printed[i] if printed else round(h[i], 1)
        sign = 1
        fill = (bars[i].get("fill") or "").upper()
        if fill.startswith("#") and len(fill) == 7:
            r, g, b = int(fill[1:3], 16), int(fill[3:5], 16), int(fill[5:7], 16)
            if r > g + 20 and r > b + 20:
                sign = -1
            elif g > r + 20:
                sign = 1
        elif abs(bars[i]["box"][1] - bars[i - 1]["box"][1]) < 6:
            sign = -1
        elif abs(bars[i]["box"][3] - bars[i - 1]["box"][3]) < 6:
            sign = 1
        out.append(round(sign * abs(mag), 1) if sign < 0 else round(abs(mag), 1) * sign)
    out.append(printed[-1] if printed else round(h[-1], 1))
    return out


def _is_total(r: dict, bars: list[dict]) -> bool:
    base = max(x["box"][3] for x in bars)
    return abs(r["box"][3] - base) < 6 and (r["box"][3] - r["box"][1]) > 0.4 * max(x["box"][3] - x["box"][1] for x in bars)


def _combo_line(a: np.ndarray, bars: list[dict], W: float, H: float) -> list[float] | None:
    """A warm (orange/red) series of points above the columns: the line of a combo chart."""
    h, w = a.shape[:2]
    kx, ky = w / W, h / H
    pts = []
    for r in bars:
        b = r["box"]
        mx = int(((b[0] + b[2]) / 2) * kx)
        y_lo = max(0, int(b[1] * ky) - 4)
        y_hi = max(0, y_lo - int(0.45 * h))
        y0, y1 = min(y_hi, y_lo), max(y_hi, y_lo)
        x0, x1 = max(0, mx - 8), min(w, mx + 9)
        patch = a[y0:y1, x0:x1]
        if patch.size == 0:
            pts.append(None)
            continue
        rr, gg, bb = patch[:, :, 0].astype(int), patch[:, :, 1].astype(int), patch[:, :, 2].astype(int)
        mask = (rr - bb > 40) & (rr > 140) & (gg > 60)
        if not mask.any():
            pts.append(None)
            continue
        ys = np.where(mask)[0]
        py = y0 + int(np.median(ys))
        # value as "height from a baseline under the bars"
        base = max(x["box"][3] for x in bars)
        pts.append(round(max(1.0, base - py / ky), 1))
    if sum(p is not None for p in pts) < max(3, len(bars) - 1):
        return None
    fill = [p for p in pts if p is not None]
    med = statistics.median(fill)
    return [p if p is not None else med for p in pts]


def _labels(bars: list[dict], texts: list[dict], kind: str) -> list[str]:
    out = []
    for i, r in enumerate(bars, 1):
        b = r["box"]
        mid = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        if kind == "hbar":
            near = [t for t in texts if t["box"][1] - 4 <= mid[1] <= t["box"][3] + 4 and 0 <= b[0] - t["box"][2] < 160]
        else:
            near = [t for t in texts if t["box"][0] - 8 <= mid[0] <= t["box"][2] + 8 and 0 <= t["box"][1] - b[3] < 48
                    and not NUM.match(str(t.get("text") or "").strip().rstrip("%"))]
        out.append((near[0]["text"] if near else str(i))[:30])
    return out


# ------------------------------------------------------------------ pictures, alignment, ocr

def pictures(a: np.ndarray, W: float, H: float, tabs: list, charts: list, regs: list | None = None) -> list[dict]:
    """Busy patches that are not a table, a chart or a flat card: photos and icons."""
    h, w = a.shape[:2]
    kx, ky = W / w, H / h
    step = 16
    var = np.zeros((h // step, w // step))
    for iy, y in enumerate(range(0, h - step, step)):
        for ix, x in enumerate(range(0, w - step, step)):
            var[iy, ix] = a[y:y + step, x:x + step].reshape(-1, 3).std()
    taken = [t["box"] for t in tabs] + [c["box"] for c in charts] + [r["box"] for r in (regs or [])]
    out = []
    used = np.zeros_like(var, dtype=bool)
    for iy in range(var.shape[0]):
        for ix in range(var.shape[1]):
            if used[iy, ix] or var[iy, ix] < 28:
                continue
            x0, y0 = ix, iy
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
            if any(_over(box, t) > 0.35 or _over(t, box) > 0.4 for t in taken):
                continue
            if (box[3] - box[1]) < 0.07 * H and (box[2] - box[0]) < 0.3 * W:
                continue
            kind = "icon" if (box[2] - box[0]) * (box[3] - box[1]) < 0.008 * W * H else "photo"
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


def connectors(segs: list[dict], regs: list[dict], arr: np.ndarray | None, W: float, H: float) -> list[dict]:
    """Side-by-side cards with a gap and ink between them. Stacked header/body splits are not links."""
    out = []
    cards = [r for r in regs if r.get("kind") in ("card", "panel") and (r["box"][3] - r["box"][1]) > 0.12 * H]
    cards = sorted(cards, key=lambda r: r["box"][0])
    for left, right in zip(cards, cards[1:]):
        gap = right["box"][0] - left["box"][2]
        if not (6 < gap < 0.22 * W):
            continue
        h1 = left["box"][3] - left["box"][1]
        h2 = right["box"][3] - right["box"][1]
        y0 = max(left["box"][1], right["box"][1])
        y1 = min(left["box"][3], right["box"][3])
        if y1 - y0 < 0.5 * min(h1, h2):
            continue
        my = (y0 + y1) / 2
        box = [left["box"][2], my - 4, right["box"][0], my + 4]
        if arr is not None and not _gap_ink(arr, box, W, H):
            continue
        if any(_over(box, c["box"]) > 0.5 for c in out):
            continue
        out.append({"box": box, "kind": "link", "confidence": 1.0})
    return out[:12]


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


def _page_bg(q: np.ndarray) -> tuple[int, int, int]:
    """Page colour from the margins, not from cards that fill the middle."""
    h, w = q.shape[:2]
    border = np.concatenate([q[:, :5].reshape(-1, 3), q[:, -5:].reshape(-1, 3), q[-5:].reshape(-1, 3)])
    return tuple(int(v) for v in np.median(border, axis=0))


def _best_groups(groups: list[dict]) -> list[dict]:
    groups = sorted(groups, key=lambda g: (len(g["bars"]), (g["box"][2] - g["box"][0]) * (g["box"][3] - g["box"][1])), reverse=True)
    out = []
    for g in groups:
        if any(_over(g["box"], o["box"]) > 0.35 for o in out):
            continue
        out.append(g)
    return out


def _even_x(items: list[dict], W: float) -> bool:
    xs = [r["box"][0] for r in items]
    if len(xs) < 3:
        return False
    step = [b - a for a, b in zip(xs, xs[1:])]
    med = statistics.median(step)
    if med <= 0:
        return False
    bad = sum(1 for s in step if abs(s - med) > 0.4 * med and abs(s - 2 * med) > 0.4 * med)
    return bad <= 1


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
            if _close(tone, bg, 18):
                continue
            stack, x0, y0, x1, y1, n = [(x, y)], x, y, x, y, 0
            seen[y, x] = True
            while stack:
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


def _gap_ink(a: np.ndarray, box: list, W: float, H: float) -> bool:
    h, w = a.shape[:2]
    x0, y0, x1, y1 = [int(box[0] * w / W), int(box[1] * h / H), int(box[2] * w / W), int(box[3] * h / H)]
    x0, x1 = max(0, min(x0, x1)), min(w, max(x0, x1))
    y0, y1 = max(0, min(y0, y1)), min(h, max(y0, y1))
    if x1 - x0 < 2 or y1 - y0 < 1:
        return False
    patch = a[y0:y1, x0:x1]
    if patch.size == 0:
        return False
    g = np.abs(patch.astype(np.int16) - np.median(a.reshape(-1, 3), axis=0)).mean(axis=2)
    return float(g.mean()) > 18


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
