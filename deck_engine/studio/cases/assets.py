"""Graphs, pictures and drawings out of the papers, each with the words around it. They go on slides as what they are, not as text.

A graph whose numbers are in the file (PowerPoint, Excel, Word) is built again as a native chart in the form that shows its point best.
A graph that is only a picture is shown as the picture: numbers are never read off it. A drawing made of shapes (a topology, a floor
plan) stays a drawing: its slide is carried over shape by shape and can still be edited.

An asset: {"id", "kind": chart|photo|figure|drawing, "paper", "role", "loc", "title", "near": [text], ...}
  chart    "chart": an engine chart block with the numbers           drawing  "slide": number in the paper
  picture  "blob" while reading, "file" once stored; "w", "h"
"""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from ... import pdfread

C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
XDR = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"
CAP = re.compile(r"^\s*(图|圖|表图|图表|figure|fig\.?|chart|photo|照片)\s*[\d一二三四五六七八九十]*([.\-—:：、 ]|\d|$)", re.I)
MOST = 40


def _clean(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _id(*x) -> str:
    return hashlib.sha1("|".join(map(str, x)).encode()).hexdigest()[:12]


# ------------------------------------------------------------------ charts

BAR = {"barChart", "bar3DChart"}
KIND = {"lineChart": "line", "line3DChart": "line", "areaChart": "area", "area3DChart": "area", "pieChart": "donut", "pie3DChart": "donut", "doughnutChart": "donut", "ofPieChart": "donut", "radarChart": "radar", "scatterChart": "scatter", "bubbleChart": "bubble"}


def _pts(el, cells=None) -> list:
    """The values of a c:cat, c:val or c:tx: the cache in the chart, else the cells the chart points at."""
    if el is None:
        return []
    cache = next((x for x in el.iter() if x.tag in (C + "numCache", C + "strCache", C + "numLit", C + "strLit", C + "multiLvlStrCache")), None)
    if cache is not None:
        lvl = cache.find(C + "lvl") if cache.tag.endswith("multiLvlStrCache") else cache
        pts = {int(p.get("idx")): (p.findtext(C + "v") or "") for p in (lvl if lvl is not None else cache).findall(C + "pt")}
        n = cache.find(C + "ptCount")
        if pts:
            return [pts.get(i) for i in range(int(n.get("val")) if n is not None else max(pts) + 1)]
    f = next((x.text for x in el.iter(C + "f")), None)
    return cells(f) if f and cells else []


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def chart_xml(xml: bytes, cells=None) -> dict | None:
    """One chart part (the same XML in Word, Excel and PowerPoint) as an engine chart block with every number."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    area = root.find(f".//{C}plotArea")
    if area is None:
        return None
    plots, fmt = [], ""
    for p in area:
        tag = p.tag.replace(C, "")
        if not tag.endswith("Chart"):
            continue
        if tag in BAR:
            g, d = p.find(C + "grouping"), p.find(C + "barDir")
            g = g.get("val") if g is not None else "clustered"
            kind = "stacked100" if g == "percentStacked" else "stacked" if g == "stacked" else "hbar" if d is not None and d.get("val") == "bar" else "column"
        else:
            kind = KIND.get(tag, "column")
        series, cats = [], []
        for i, s in enumerate(p.findall(C + "ser")):
            if kind in ("scatter", "bubble"):
                xs, ys = _pts(s.find(C + "xVal"), cells), _pts(s.find(C + "yVal"), cells)
                series.append({"name": _clean((_pts(s.find(C + "tx"), cells) or [""])[0]), "x": [_f(v) for v in xs], "values": [_f(v) for v in ys]})
                continue
            vals = [_f(v) for v in _pts(s.find(C + "val"), cells)]
            c = [_clean(x) for x in _pts(s.find(C + "cat"), cells)]
            cats = cats or c
            fmt = fmt or next((x.text or "" for x in s.iter(C + "formatCode")), "")
            series.append({"name": _clean((_pts(s.find(C + "tx"), cells) or [""])[0]) or f"系列 {i + 1}", "values": vals})
        series = [s for s in series if any(v is not None for v in s["values"])]
        if series:
            plots.append({"kind": kind, "categories": cats, "series": series, "fmt": fmt})
    if not plots:
        return None
    t = root.find(f"{C}chart/{C}title")
    title = _clean("".join(x.text or "" for x in t.iter(A + "t"))) if t is not None else ""
    axis = [_clean("".join(x.text or "" for x in a.find(C + "title").iter(A + "t"))) for a in area if a.tag == C + "valAx" and a.find(C + "title") is not None]
    return _block(plots, title, axis[0] if axis else "")


UNIT = r"[（(]\s*(?![\d年月.\-/ ]+[)）])[^（）()]{1,9}[)）]\s*$"


def _excel_date(v: str) -> str:
    import datetime as dt
    return (dt.date(1899, 12, 30) + dt.timedelta(days=int(float(v)))).isoformat()


def _block(plots: list[dict], title: str, axis: str) -> dict | None:
    first = plots[0]
    unit = "%" if "%" in first["fmt"] else ""
    names = [x["name"] for p in plots for x in p["series"]]
    end = lambda t: (re.search(UNIT, t or "") or [""])[0].strip(" （()）")       # noqa: E731
    said = {end(x) for x in names}
    unit = unit or end(axis) or end(title) or (said.pop() if len(said) == 1 else "") or (axis if axis and len(axis) <= 6 else "")
    if unit:                                # the unit stands on the axis and the figures: not again in every name
        off = lambda t: re.sub(rf"\s*[（(]\s*{re.escape(unit)}\s*[)）]\s*$", "", t or "") or t       # noqa: E731
        title = off(title)
        for p in plots:
            for x in p["series"]:
                x["name"] = off(x["name"])
    if first["kind"] in ("scatter", "bubble"):
        s = first["series"][0]
        pts = [{"label": "", "x": x, "y": y} for x, y in zip(s["x"], s["values"]) if x is not None and y is not None]
        return {"type": "chart", "chart": "scatter", "points": pts[:60], "title": title or s["name"]} if len(pts) > 1 else None
    n = max(len(s["values"]) for p in plots for s in p["series"])
    cats = (first["categories"] + [str(i + 1) for i in range(len(first["categories"]), n)])[:n]
    cats = [c if c is not None else "" for c in cats]
    if cats and all(re.fullmatch(r"4\d{4}(\.0)?", c) for c in cats):
        cats = [_excel_date(c) for c in cats]
    series = []
    for p in plots:
        for s in p["series"]:
            k = 100 if "%" in p["fmt"] else 1
            row = {"name": s["name"], "values": [None if v is None else round(v * k, 6) for v in (s["values"] + [None] * n)[:n]]}
            if len(plots) > 1 and p is not first and p["kind"] in ("line", "area"):
                row["type"] = "line"
            series.append(row)
    kind = "combo" if any(s.get("type") for s in series) else first["kind"]
    if kind == "donut" and len(series) > 1:
        kind = "column"
    keep = [i for i in range(n) if any(s["values"][i] is not None for s in series)]
    b = {"type": "chart", "chart": kind, "categories": [cats[i] for i in keep], "series": [dict(s, values=[s["values"][i] for i in keep]) for s in series], "title": title}
    if unit:
        b["unit"] = unit
    return b if len(keep) > 1 or len(series) > 1 else None


TIME = re.compile(r"^(20\d\d|19\d\d)?[\s\-/.年]*(\d{1,2}\s*月|[qQ][1-4]|第?[一二三四1-4]季度?|H[12]|[上下]半年|w(eek)?\s*\d+|第\s*\d+\s*[周天日期]|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|\d{1,2}[\-/.]\d{1,2}|\d{1,2})?[a-z]*[\s\-/.日年度]*(20\d\d|\d\d)?$|^\d{1,2}:\d\d$|^day ?\d+$", re.I)


def timely(cats: list[str]) -> bool:
    c = [str(x).strip() for x in cats]
    return len(c) > 1 and all(x and TIME.match(x) for x in c) and not all(re.fullmatch(r"\d{1,2}", x) for x in c)


def _w(s) -> int:
    return sum(2 if ord(c) > 0x2e80 else 1 for c in str(s))


def better(b: dict) -> dict:
    """The same numbers in the form that shows them best. Never fewer points, never another value."""
    if b.get("points"):
        return b
    b = {**b, "categories": list(b["categories"]), "series": [dict(s, values=list(s["values"])) for s in b["series"]]}
    n, m, kind = len(b["categories"]), len(b["series"]), b["chart"]
    t = timely(b["categories"])
    if m == 1 and kind in ("column", "hbar", "donut", "area", "line", "stacked", "stacked100", "radar"):
        v = b["series"][0]["values"]
        whole = None not in v and min(v) >= 0 and sum(v) > 0
        if t:
            kind = "line" if n > 8 else "column" if kind in ("column", "hbar", "donut", "stacked", "stacked100") else kind
        elif kind == "donut" and whole and n <= 5:
            kind = "donut"
        elif kind == "radar" and n >= 4:
            kind = "radar"
        elif kind == "line":
            kind = "line"               # an ordered scale (batch size, load): the line is the message
        elif n > 6 or max(_w(c) for c in b["categories"]) > 12 or kind == "donut":
            kind = "hbar"
        else:
            kind = "column" if kind != "hbar" else "hbar"
        if kind == "hbar" and None not in v and not _ordered(b["categories"]):
            o = sorted(range(n), key=lambda i: -v[i])
            b["categories"] = [b["categories"][i] for i in o]
            b["series"][0]["values"] = [v[i] for i in o]
        if kind in ("column", "hbar") and None not in b["series"][0]["values"] and n > 2 and not t:
            b["highlight"] = max(range(n), key=lambda i: b["series"][0]["values"][i])
    elif m > 1:
        if kind == "column" and t and n > 8:
            kind = "line"
        elif kind == "hbar":            # the engine's bars hold one series: several stand as columns, none is left out
            kind = "column"
        elif kind == "donut":
            kind = "column"
        b["legend"] = True
    b["chart"] = kind
    if kind == "line" and m > 1:            # two lines that end close together: their last figures would print over each other
        every = [x for s in b["series"] for x in s["values"] if x is not None]
        last = sorted(s["values"][-1] for s in b["series"] if s["values"][-1] is not None)
        if any(q - p < .06 * ((max(every + [0]) - min(every + [0])) or 1) for p, q in zip(last, last[1:])):
            b["end_labels"] = False
    if n <= 14 and m <= 3 and kind not in ("line", "area", "combo", "radar"):          # on lines the labels run into each other: exhibits.numbers prints them
        b["value_labels"] = "all"
    if m == 1 and kind != "combo":
        b["values"] = b["series"][0]["values"]
        b["name"] = b["series"][0]["name"]
        b.pop("series")
    if kind == "radar" and n < 3:
        b["chart"] = "column"
    return b


def _ordered(cats) -> bool:
    """1, 2, 4, 8 or S, M, L: an order that sorting by size would break."""
    n = [_f(re.sub(r"[^\d.\-]", "", str(c)) or None) for c in cats]
    same = len({re.sub(r"[\d.\- ]+", "", str(c)) for c in cats}) == 1           # node 1, node 2 is an order; five names that end in a digit are not
    return (same and None not in n and (n == sorted(n) or n == sorted(n, reverse=True))) or all(re.fullmatch(r"(第?[一二三四五六七八九十]+[期阶段级]*|[SMLX]+|低|中|高|小|大)", str(c)) for c in cats)


def num(v: float, unit: str = "") -> str:
    s = f"{v:,.0f}" if abs(v) >= 100 or v == int(v) else f"{v:,.2f}".rstrip("0").rstrip(".") if abs(v) < 10 else f"{v:,.1f}"
    return s + (unit if unit == "%" else f" {unit}" if unit else "")


def say(b: dict) -> tuple[str, list[dict]]:
    """What the graph shows, worked out from its own numbers: a title and up to four readouts. No reason is made up."""
    u = b.get("unit") or ""
    if b.get("points"):
        ys = [p["y"] for p in b["points"]]
        return f"{b.get('title') or '分布'}：{len(ys)} 个点，{num(min(ys))} 到 {num(max(ys))}", []
    cats = b["categories"]
    ser = b.get("series") or [{"name": b.get("name") or "", "values": b["values"]}]
    head = _clean(b.get("title")) or (ser[0]["name"] if len(ser) == 1 and not ser[0]["name"].startswith("系列") else "")
    pre = f"{head}：" if head else ""
    if len(ser) == 1:
        v = [(x, c) for x, c in zip(ser[0]["values"], cats) if x is not None]
        hi, lo = max(v, key=lambda x: x[0]), min(v, key=lambda x: x[0])
        out = [{"icon": "trend-up", "label": "最高", "value": num(hi[0], u), "foot": str(hi[1])}, {"icon": "gauge", "label": "最低", "value": num(lo[0], u), "foot": str(lo[1])}]
        if timely(cats):
            a, z = v[0], v[-1]
            ch = (z[0] - a[0]) / abs(a[0]) * 100 if a[0] else None
            out.append({"icon": "clock", "label": f"{a[1]} 到 {z[1]}", "value": (f"{ch:+.{1 if abs(ch) < 99 or abs(ch) >= 100 else 2}f}%" if ch is not None and u != "%" else f"{z[0] - a[0]:+g}{' 个百分点' if u == '%' else ''}"), "foot": f"{num(a[0], u)} 到 {num(z[0], u)}"})
            word = "升到" if z[0] > a[0] else "降到" if z[0] < a[0] else "保持"
            return pre + (f"从 {num(a[0], u)} {word}=={num(z[0], u)}==" if z[0] != a[0] else f"保持在=={num(a[0], u)}=="), out
        if b["chart"] == "donut" or (u == "%" and abs(sum(x for x, _ in v) - 100) < 1):
            tot = sum(x for x, _ in v)
            return pre + f"{hi[1]}占=={hi[0] / tot * 100:.0f}%==", out + [{"icon": "layers", "label": "合计", "value": num(tot, u), "foot": f"{len(v)} 项"}]
        tail = f"，是{lo[1]}的 {hi[0] / lo[0]:.1f} 倍" if lo[0] > 0 and 1.2 <= hi[0] / lo[0] <= 50 and hi[1] != lo[1] else ""
        return pre + f"{hi[1]}最高，=={num(hi[0], u)}=={tail}", out + [{"icon": "layers", "label": "项数", "value": str(len(v)), "foot": "全部在图里"}]
    flat = [s for s in ser if len({x for x in s["values"] if x is not None}) == 1]
    live = [s for s in ser if s not in flat]
    if len(live) == 1 and flat:
        t, out = say({**{q: v for q, v in b.items() if q != "series"}, "title": "", "series": live})
        lim = next(x for x in flat[0]["values"] if x is not None)
        vals = [x for x in live[0]["values"] if x is not None]
        over = sum(x > lim for x in vals)
        room = f"，{flat[0]['name']} {num(lim, u)}" + (f"，{over} 次超过" if over else "")
        return pre + (t.split("：", 1)[-1] if head else t) + room, out[:3] + [{"icon": "shield", "label": flat[0]["name"], "value": num(lim, u), "foot": f"{over} 次超过" if over else f"最高时还差 {num(round(lim - max(vals), 4), u)}"}]
    tops = []
    for s in ser[:4]:
        v = [(x, c) for x, c in zip(s["values"], cats) if x is not None]
        if v:
            h = max(v, key=lambda x: x[0])
            tops.append({"icon": "trend-up", "label": f"{s['name']} 最高", "value": num(h[0], u), "foot": str(h[1])})
    if len(ser) == 2 and not any(s.get("type") for s in ser):
        d = [(x - y, c, x, y) for x, y, c in zip(ser[0]["values"], ser[1]["values"], cats) if x is not None and y is not None]
        if d:
            g = max(d, key=lambda q: abs(q[0]))
            a, z = (ser[0]["name"], ser[1]["name"])
            return pre + f"{g[1]}差距最大，{a} =={num(g[2], u)}==，{z} {num(g[3], u)}", tops
    best = max(((x, s["name"], c) for s in ser for x, c in zip(s["values"], cats) if x is not None and not s.get("type")), default=None)
    return pre + (f"{best[2]}的{best[1]}最高，=={num(best[0], u)}==" if best else f"{len(ser)} 组数据"), tops


# ------------------------------------------------------------------ pictures

def _picture(blob: bytes, given: bool = False) -> dict | None:
    """A picture worth showing, as PNG (flat colours, text) or JPEG (photo). None: a logo, a line, an empty patch.
    `given`: the person dropped this very picture, so only one that cannot be opened is left out."""
    from PIL import Image, ImageOps, ImageStat
    try:
        im = Image.open(io.BytesIO(blob))
        if im.format in ("EMF", "WMF"):
            im.load(dpi=200) if hasattr(im, "load") else None
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, "white")
            im = Image.alpha_composite(bg, im)
        im = im.convert("RGB")
    except Exception:
        return None
    w, h = im.size
    if not given and (w < 180 or h < 110 or max(w, h) / min(w, h) > 9):
        return None
    small = im.resize((96, 96))
    if not given and max(ImageStat.Stat(small).stddev) < 6:
        return None
    q = small.quantize(48)
    top = sorted((c for c, _ in q.getcolors()), reverse=True)
    flat = sum(top[:6]) / (96 * 96)
    im.thumbnail((2000, 2000))
    b = io.BytesIO()
    figure = flat > .62
    im.save(b, "PNG") if figure else im.save(b, "JPEG", quality=86)
    g = im.convert("L").resize((9, 8))
    px = list(g.tobytes())
    dh = "".join("1" if px[r * 9 + c] > px[r * 9 + c + 1] else "0" for r in range(8) for c in range(8))
    return {"blob": b.getvalue(), "ext": ".png" if figure else ".jpg", "w": im.width, "h": im.height, "kind": "figure" if figure else "photo", "dh": f"{int(dh, 2):016x}"}


def _near(rows: list[str], at: int) -> tuple[str, list[str]]:
    """(caption, words) around a place in a list of lines: a line that says Figure or 图 wins, below before above."""
    around = [i for i in (at, at - 1, at + 1, at - 2) if 0 <= i < len(rows)]
    cap = next((rows[i] for i in around if CAP.match(rows[i]) and len(rows[i]) < 90), "")
    cap = _clean(re.sub(r"^\s*(图|圖|表图|图表|figure|fig\.?|chart|photo|照片)\s*[\d一二三四五六七八九十]+([.\-]\d+)*\s*[.:：、—\- ]*", "", cap, flags=re.I)) or cap
    words = [rows[i] for i in range(max(0, at - 2), min(len(rows), at + 3)) if _tells(rows[i]) and not CAP.match(rows[i])]
    return cap, words[:4]


def _tells(t: str) -> bool:
    """A line with something to say: not an axis label, a page number or a heading."""
    return len(t) <= 260 and _w(t) >= 16 and (len(re.findall(r"[\u4e00-\u9fff]", t)) >= 7 or len(re.findall(r"[A-Za-z]{3,}", t)) >= 4)


def _docx(blob: bytes) -> list[dict]:
    from docx import Document
    from docx.oxml.ns import qn
    d = Document(io.BytesIO(blob))
    lines, spots, head = [], [], ""
    for el in d.element.body.iterchildren():
        if el.tag == qn("w:tbl"):
            pass
        t = _clean("".join(x.text or "" for x in el.iter(qn("w:t")))) if el.tag == qn("w:p") else ""
        style = el.find(f"{qn('w:pPr')}/{qn('w:pStyle')}") if el.tag == qn("w:p") else None
        if t and (style is not None and re.match(r"(?i)heading|\d$|title", style.get(qn("w:val")) or "") or re.match(r"^\d+(\.\d+)*[、. ]", t) and len(t) < 40):
            head = t
        for x in el.iter():
            rid = x.get(qn("r:embed")) if x.tag == A + "blip" else x.get(qn("r:id")) if x.tag == C + "chart" else None
            if rid:
                spots.append((len(lines), rid, x.tag == C + "chart", head))
        if t:
            lines.append(t)
    out = []
    for at, rid, chart, hd in spots:
        rel = d.part.rels.get(rid)
        if rel is None or rel.is_external:
            continue
        cap, words = _near(lines, at)
        if not cap and at < len(lines) and len(lines[at]) < 40 and not re.search(r"[。；;.]$", lines[at]) and lines[at] != hd:
            cap = lines[at]
        out.append({"raw": rel.target_part.blob, "is_chart": chart, "title": cap, "head": re.sub(r"^\d+(\.\d+)*[、. ]*", "", hd), "near": words, "loc": f"第 {at + 1} 段附近"})
    return out


def _pptx(blob: bytes) -> list[dict]:
    from pptx import Presentation
    prs = Presentation(io.BytesIO(blob))
    out, seen = [], {}
    W, H = prs.slide_width, prs.slide_height
    for n, s in enumerate(prs.slides, 1):
        lines, items, shapes, lines_drawn, table, boxes = [], [], 0, 0, False, 0

        def walk(xs):
            nonlocal shapes, lines_drawn, table, boxes
            for x in xs:
                if x.shape_type == 6:
                    walk(x.shapes)
                    continue
                if getattr(x, "has_chart", False) and x.has_chart:
                    items.append((x, x.chart.part.blob, True))
                elif x.shape_type == 13:
                    try:
                        items.append((x, x.image.blob, False))
                    except Exception:
                        pass
                elif getattr(x, "has_table", False) and x.has_table:
                    table = table or len(x.table.rows) > 1             # one row at the top is a chapter strip
                elif x.shape_type in (9, 5) or x._element.tag.endswith("}cxnSp"):
                    lines_drawn += 1
                elif x.has_text_frame:
                    t = _clean(x.text_frame.text)
                    if not x.is_placeholder and (x.shape_type == 1 or t):
                        shapes += 1
                        boxes += x.shape_type == 1
                    if t:
                        lines.append((x.top or 0, x.left or 0, t))
        walk(s.shapes)
        title = _clean(s.shapes.title.text) if s.shapes.title is not None and s.shapes.title.has_text_frame else ""
        title = title or (min(lines)[2] if lines and len(min(lines)[2]) < 60 else "")
        texts = [t for _, _, t in sorted(lines) if t != title]
        for x, raw, chart in items:
            big = (x.width or 0) * (x.height or 0) / (W * H)
            if not chart:
                h = hashlib.sha1(raw).hexdigest()
                seen[h] = seen.get(h, 0) + 1
                if big < .03:
                    continue
            under = sorted((abs((y - (x.top or 0) - (x.height or 0))), t) for y, lx, t in lines if t != title and len(t) < 60 and -H * .02 < y - (x.top or 0) - (x.height or 0) < H * .09 and lx < (x.left or 0) + (x.width or 0) and lx > (x.left or 0) - W * .05)
            out.append({"raw": raw, "is_chart": chart, "title": under[0][1] if under else "", "head": title, "near": [t for t in texts if _tells(t)][:5], "loc": f"第 {n} 页"})
        short = [t for _, _, t in lines if _w(t) <= 36]
        smart = b"drawingml/2006/diagram" in s.part.blob
        area = [(x.width or 0) * (x.height or 0) / (W * H) for x, _, c in items if not c]
        inside = not any(c for _, _, c in items) and all(a < .06 for a in area)            # small pictures are the devices in the drawing
        if smart or inside and not table and (lines_drawn >= 2 and shapes + lines_drawn >= 8 or boxes >= 8 and len(short) >= .7 * len(lines)):
            out.append({"drawing": n, "title": "", "head": title, "near": [], "loc": f"第 {n} 页", "is_chart": False})
    for a in out:
        a["often"] = seen.get(hashlib.sha1(a["raw"]).hexdigest(), 1) if a.get("raw") and not a["is_chart"] else 1
    return out


def _xlsx(blob: bytes) -> list[dict]:
    z = zipfile.ZipFile(io.BytesIO(blob))
    names = set(z.namelist())
    if not any(n.startswith("xl/drawings/drawing") for n in names):
        return []

    def rels(part: str) -> dict:
        p = str(Path(part).parent / "_rels" / (Path(part).name + ".rels")).replace("\\", "/")
        if p not in names:
            return {}
        out = {}
        for r in ET.fromstring(z.read(p)):
            t = r.get("Target")
            out[r.get("Id")] = t[1:] if t.startswith("/") else re.sub(r"[^/]+/\.\./", "", str(Path(part).parent / t).replace("\\", "/"))
        return out
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    wr = rels("xl/workbook.xml")
    from openpyxl import load_workbook
    from openpyxl.utils import range_boundaries
    data = load_workbook(io.BytesIO(blob), data_only=True)

    def cells(ref: str) -> list:
        m = re.match(r"^\(?'?((?:[^'!]|'')+)'?!(\$?[A-Z]+\$?\d+(?::\$?[A-Z]+\$?\d+)?)", ref or "")
        if not m or m[1].replace("''", "'") not in data.sheetnames:
            return []
        a, b, c, d = range_boundaries(m[2].replace("$", ""))
        ws = data[m[1].replace("''", "'")]
        return [None if v is None else (v.strftime("%Y-%m-%d") if hasattr(v, "strftime") else str(v)) for row in ws.iter_rows(min_col=a, min_row=b, max_col=c, max_row=d, values_only=True) for v in row][:400]
    out = []
    for sh in wb.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheet"):
        part = wr.get(sh.get(R + "id"))
        if not part or sh.get("state") in ("hidden", "veryHidden"):
            continue
        for d in [t for t in rels(part).values() if "/drawings/drawing" in t and t in names]:
            dr = rels(d)
            for an in ET.fromstring(z.read(d)):
                frm = an.find(XDR + "from")
                row = int(frm.findtext(XDR + "row")) if frm is not None else 0
                col = int(frm.findtext(XDR + "col")) if frm is not None else 0
                rid, chart = next(((x.get(R + "id"), True) for x in an.iter(C + "chart")), (None, False))
                if not rid:
                    rid = next((x.get(R + "embed") for x in an.iter(A + "blip")), None)
                if not rid or dr.get(rid) not in names:
                    continue
                ws = data[sh.get("name")]
                above = [_clean(v) for r in range(max(1, row - 2), row + 2) for v in [ws.cell(r, c).value for c in range(max(1, col), col + 4)] if isinstance(v, str) and 2 < len(_clean(v)) < 60]
                out.append({"raw": z.read(dr[rid]), "is_chart": chart, "title": "" if chart else (above[-1] if above else ""), "head": sh.get("name"), "near": [], "loc": f"{sh.get('name')} 第 {row + 1} 行", "cells": cells})
    return out


@pdfread.alone
def _pdf(blob: bytes) -> list[dict]:
    """Pictures in a PDF, and figures drawn with lines: the area over a line that says 图 2 or Figure 2 is cut out as it looks."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    doc = pdfium.PdfDocument(blob)
    out = []
    for n in range(min(len(doc), 120)):
        page = doc[n]
        W, H = page.get_size()
        tp = page.get_textpage()
        lines = []
        for k in range(tp.count_rects()):
            l, b, r, t = tp.get_rect(k)
            x = _clean(tp.get_text_bounded(l, b, r, t))
            if x:
                if lines and abs(lines[-1][0] - t) < 4:
                    lines[-1][3] += " " + x
                    lines[-1][2] = min(lines[-1][2], l)
                else:
                    lines.append([t, b, l, x])
        lines.sort(key=lambda q: -q[0])
        head = next((q[3] for q in lines if len(q[3]) < 50), "")
        boxes, drawn = [], set()
        for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=4):
            l, b, r, t = o.get_pos() if hasattr(o, "get_pos") else o.get_bounds()
            a = (r - l) * (t - b) / (W * H)
            if a < .03 or a > .92 and len(lines) < 3:
                continue
            boxes.append((l, b, r, t))
        for i, q in enumerate(lines):           # a caption with nothing but lines above it: a vector figure
            if not CAP.match(q[3]) or len(q[3]) > 90 or any(abs(b - q[0]) < 40 and r > q[2] for l, b, r, t in boxes):
                continue
            up = lines[i - 1][1] if i else H - 40
            marks = [o.get_bounds() if hasattr(o, "get_bounds") else o.get_pos() for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH], max_depth=4)]
            marks = [m for m in marks if m[1] >= q[0] - 2 and m[3] < H - 10 and (m[2] - m[0]) * (m[3] - m[1]) < W * H * .8]
            # text inside the figure (axis labels) lies among the marks: go up to the first line above them all
            if len(marks) >= 6:
                top = max(m[3] for m in marks if m[3] - q[0] < H * .6) if any(m[3] - q[0] < H * .6 for m in marks) else up
                l, r = min(m[0] for m in marks if m[3] <= top + 1), max(m[2] for m in marks if m[3] <= top + 1)
                if top - q[0] > 60:
                    boxes.append((max(0, l - 26), q[0] + 1, min(W, r + 20), min(H, top + 14)))
                    drawn.add(boxes[-1])
        for l, b, r, t in boxes:
            pic = page.render(scale=min(3.0, 1900 / max(1, r - l)), crop=(max(0, l), max(0, b), max(0, W - r), max(0, H - t))).to_pil()
            bio = io.BytesIO()
            pic.convert("RGB").save(bio, "PNG")
            texts = [q[3] for q in lines]
            at = min(range(len(lines)), key=lambda i: abs(lines[i][0] - b)) if lines else 0
            cap = next((q[3] for q in lines if CAP.match(q[3]) and -6 < b - q[0] < 46), "")
            words = [x for x in texts[max(0, at - 3):at + 4] if _tells(x) and x != head and not CAP.match(x)]
            out.append({"raw": bio.getvalue(), "is_chart": False, "title": _near([cap], 0)[0] if cap else "", "head": head, "near": words[:4], "loc": f"第 {n + 1} 页", "vector": (l, b, r, t) in drawn})
    return out


def _word_shapes(name: str, blob: bytes) -> list[dict]:
    """Figures drawn inside Word with shapes: Word or LibreOffice prints them, and the area over the caption is cut out."""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        x = z.read("word/document.xml")
    n = len(re.findall(rb"<(?:wpg:wgp|wpc:wpc|dgm:relIds)\b", x))
    if not n:
        return []
    from . import formats
    try:
        got = [a for a in _pdf(formats.convert(name, blob, ".pdf")) if a["title"] and a.get("vector")]
    except formats.FormatError:
        got = []
    return got if got else [{"lost": f"{name} 里有 {n} 张用形状画的图没有带过来。请把它截图或复制到 PPT 再放进来"}]


def of(name: str, blob: bytes, role: str = "") -> list[dict]:
    """Every graph, picture and drawing of one paper."""
    ext = Path(name).suffix.lower()
    try:
        found = _docx(blob) + _word_shapes(name, blob) if ext == ".docx" else _pptx(blob) if ext == ".pptx" else _xlsx(blob) if ext == ".xlsx" else _pdf(blob) if ext == ".pdf" else \
            [{"raw": blob, "is_chart": False, "title": "", "head": "", "near": [], "loc": "", "alone": True}] if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif") else []
    except Exception as e:      # the words of the paper are read all the same; the loss is said
        return [{"id": _id(name, "lost"), "kind": "lost", "paper": name, "role": role, "loc": "", "title": f"{name} 里的图没有读出来（{type(e).__name__}）", "near": [], "head": ""}]
    out, hashes = [], []
    for i, a in enumerate(found):
        if a.get("lost"):
            out.append({"id": _id(name, "lost", i), "kind": "lost", "paper": name, "role": role, "loc": "", "title": a["lost"], "near": [], "head": ""})
            continue
        base = {"paper": name, "role": role, "loc": a["loc"], "title": a["title"], "head": a["head"], "near": a["near"]}
        if a.get("drawing") and re.match(r"^\s*(目\s*录|agenda|contents?|table of contents)\s*$", a["head"], re.I):
            continue                    # a list of chapters is not a drawing
        if a.get("drawing"):
            out.append(dict(base, id=_id(name, "d", a["drawing"]), kind="drawing", slide=a["drawing"], title=a["head"]))
        elif a["is_chart"]:
            c = chart_xml(a["raw"], a.get("cells"))
            if c:
                out.append(dict(base, id=_id(name, "c", i, c.get("title")), kind="chart", chart=c, title=c.get("title") or a["title"] or a["head"]))
            else:
                out.append(dict(base, id=_id(name, "lost", i), kind="lost", title=f"{name} {a['loc']} 有一张图表是空的，或只有一个数，没有画"))
        elif a.get("often", 1) < 3:
            p = _picture(a["raw"], bool(a.get("alone")))
            if not p or any(bin(int(p["dh"], 16) ^ int(h, 16)).count("1") <= 3 for h in hashes):
                continue
            hashes.append(p["dh"])
            if a.get("alone"):
                t = re.sub(r"^(现场)?照片?[_\- ]*|^(IMG|DSC|PXL|WX|MVIMG|微信图片|Screenshot|屏幕截图|截图)[_\- ]*[\d_\-]*|\d{6,}|[_]+", " ", Path(name).stem, flags=re.I)
                base["title"] = _clean(t).strip(" -_")
            out.append(dict(base, id=_id(name, "p", p["dh"]), alone=bool(a.get("alone")), **p))
        if len(out) >= MOST:
            break
    return out


# ------------------------------------------------------------------ where each one belongs

def like(a: str, b: str) -> float:
    """0 to 1: how much of the shorter text's words the other one uses (letter pairs in Chinese)."""
    def g(t):
        t = re.sub(r"[^\w]+", " ", str(t).lower())
        return {t[i:i + 2] for i in range(len(t) - 1) if ord(t[i]) > 0x2e80 and ord(t[i + 1]) > 0x2e80} - {"方案", "项目", "说明", "情况", "结果"} | {w for w in re.findall(r"[a-z]{4,}", t)}
    x, y = g(a), g(b)
    if not x or not y:
        return 0.0
    q = len(x & y) / min(len(x), len(y))
    return q if q >= .5 else 0.0


def place(k: dict, assets: list[dict], chosen: dict | None = None) -> dict[str, list[dict]]:
    """{page id: [assets]}. The page whose words the caption, the title or the text around it uses; else the page its paper feeds; else
    "more". `chosen` is what the person picked: {asset id: page id or "no"}."""
    chosen = chosen or {}
    out: dict[str, list[dict]] = {}
    feeds = {"design": "solution", "survey": "site", "plan": "plan", "risk": "risks", "boq": "boq", "sow": "scope", "tender": "tender", "assess": "compat", "photo": "photos"}
    ids = {p["id"] for p in k["pages"]}
    for a in assets:
        if a["kind"] == "lost":
            continue
        # a page of a scan is read as text, and a picture out of an old deck may be another project's: only when the person says so
        pick = chosen.get(a["id"]) or ("no" if a["kind"] == "scan" or a["role"] == "deck" or a.get("spare") else None)
        if pick == "no":
            continue
        if pick not in ids | {"more"}:
            best, score = "more", .79
            for p in k["pages"]:
                words = p.get("figures") or "|".join([re.escape(p["zh"])] + [n for n in p.get("names") or []])
                if not words or p["id"] == "cover":
                    continue
                s = sum(w * max(bool(re.search(words, t or "", re.I)), like(p["zh"], t or "")) for w, t in ((3, a["title"]), (2, a.get("head")), (.8, " ".join(a["near"])))) + (.9 if feeds.get(a["role"]) == p["id"] else 0)
                if a["kind"] == "photo" and (a["role"] in ("survey", "photo", "minutes") or re.search(r"现场|机房|site", " ".join([a["title"], a.get("head") or "", *a["near"]]), re.I)) and (p["id"] in ("site", "photos") or re.search(r"现场|照片|工勘|机房|site|photo", p["zh"], re.I)):
                    s += 6              # a photo of the room belongs to the site pages, whatever its caption names
                if s > score:
                    best, score = p["id"], s
            pick = best
        out.setdefault(pick, []).append(a)
    return out
