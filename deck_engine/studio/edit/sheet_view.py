"""What the page draws of a workbook: the layout of a sheet once, then only the cells that are on the screen."""
from __future__ import annotations

import math
import posixpath
import re

from .sheet_book import MAX_C, MAX_R, R, X14, XM, Book, Err, area, local, q, ref_of, untext, xml
from .sheet_calc import Engine, Maker, Unknown, X, tables, tree
from .sheet_do import clip, found, merges, wide
from .sheet_formula import moved, parse, shown, split
from .sheet_fun import Arr, Bad, cmp, key, order_key, percentile, truth
from .sheet_show import editable, show

DRAW = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
EMU = 9525
PIC = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "bmp": "image/bmp", "webp": "image/webp", "svg": "image/svg+xml"}
MOST = 24000                                               # cells one answer carries
YES = ("1", "true")


def px(width: float) -> int:
    return int((256 * width + int(128 / 7)) / 256 * 7)


def opening(b: Book) -> dict:
    wb = b.workbook()
    v = next(wb.iter(q("workbookView")), None)
    act = int(v.get("activeTab") or 0) if v is not None else 0
    out = []
    for i, s in enumerate(b.sheets):
        d = {"i": i, "name": s.name, "kind": s.kind, "state": s.state}
        if s.kind == "sheet":
            e = s.load().root().find(f"{q('sheetPr')}/{q('tabColor')}")
            if e is not None and (c := b.styles.colour(e)):
                d["colour"] = c
        out.append(d)
    if not 0 <= act < len(out) or out[act]["state"] != "visible":
        act = next((s["i"] for s in out if s["state"] == "visible"), 0)
    return {"sheets": out, "active": act, "macros": any(n.lower().endswith("vbaproject.bin") for n in b.names()),
            "names": [{"name": n, "ref": f} for n, _, f, hid in b.names_defined() if not hid and not n.startswith("_xlnm.")][:500]}


def layout(b: Book, i: int, e: Engine | None) -> dict:
    s = b.sheets[i]
    if s.kind != "sheet":
        d = next((t for ty, t, _ in b.rels(s.part).values() if ty.endswith("/drawing")), None) if s.kind == "chart" else None
        return {"i": i, "kind": s.kind, "chart": next((g.get("chart") for g in (drawings(b, d, e) if d else []) if g["k"] == "chart"), None)}
    root = s.load().root()
    fmt = root.find(q("sheetFormatPr"))
    fmt = fmt if fmt is not None else {}
    defw = px(float(fmt.get("defaultColWidth"))) if fmt.get("defaultColWidth") else int(fmt.get("baseColWidth") or 8) * 7 + 8
    defh = float(fmt.get("defaultRowHeight") or 15) * 4 / 3
    box = root.find(q("cols"))
    cols = [[int(c.get("min")), int(c.get("max")), 0 if c.get("hidden") in YES else px(float(c.get("width") or 9.140625)), int(c.get("style") or 0)] for c in (box if box is not None else [])]
    rows: list = []
    zero, est = fmt.get("zeroHeight") in YES, heights(b, s, cols, defw)
    for r in s.order():
        at, h = s.rows[r].attrs, None
        if b"hidden=" in at and re.search(rb'hidden="(1|true)"', at):
            h = 0
        elif b'ht="' in at and (m := re.search(rb' ht="([\d.]+)"', at)):
            h = round(float(m[1]) * 4 / 3, 1)
        elif r in est:
            h = est[r]
        elif zero:
            h = round(defh, 1)
        if h is None or h == round(defh, 1):
            continue
        if rows and rows[-1][1] == r - 1 and rows[-1][2] == h:
            rows[-1][1] = r
        else:
            rows.append([r, r, h])
    v = next(root.iter(q("sheetView")), None)
    pane = v.find(q("pane")) if v is not None else None
    sel = next((x for x in v.iter(q("selection")) if x.get("activeCell")), None) if v is not None else None
    v = v if v is not None else {}
    frozen = [0, 0]
    if pane is not None and pane.get("state") in ("frozen", "frozenSplit"):
        top = area(v.get("topLeftCell"))[:2] if v.get("topLeftCell") else (1, 1)
        frozen = [top[0] - 1 + int(float(pane.get("ySplit") or 0)), top[1] - 1 + int(float(pane.get("xSplit") or 0))]
    mr, mc = s.size()
    for m in merges(s):
        mr, mc = max(mr, m[2]), max(mc, m[3])
    rel, draws, notes, pivots, links, lists, kept = b.rels(s.part), [], [], [], [], [], []
    for t, part, _ in rel.values():
        what = t.rsplit("/", 1)[-1]
        if not b.has(part):
            continue
        if what == "drawing":
            draws = drawings(b, part, e)
        elif what == "comments":
            x = b.xml(part)
            who = [a.text or "" for a in x.iter(q("author"))]
            for c in x.iter(q("comment")):
                n = int(c.get("authorId") or 0)
                notes.append([*area(c.get("ref"))[:2], "".join(t.text or "" for t in c.iter(q("t")))[:2000], who[n] if n < len(who) and not who[n].startswith("tc=") else ""])
        elif what == "pivotTable":
            x = b.xml(part)
            pivots.append({"name": x.get("name") or "", "a": list(area(x.find(q("location")).get("ref")))})
    for h in root.iter(q("hyperlink")):
        _, target, out = rel.get(h.get(f"{{{R}}}id"), ("", "", False))
        url = target if out and re.match(r"(?i)(https?|mailto|ftp):", target) else ""
        links.append({"a": list(area(h.get("ref"))), "url": url + ("#" + h.get("location") if url and h.get("location") else ""), "to": "" if url else h.get("location") or "",
                      "tip": h.get("tooltip") or (target if out and not url else "")})
    for d in root.iter(q("dataValidation"), f"{{{X14}}}dataValidation"):
        if sq := d.get("sqref") or d.findtext(f"{{{XM}}}sqref") or "":
            lists.append({"a": [list(area(a)) for a in sq.split()], "list": d.get("type") == "list" and d.get("showDropDown") not in YES, "title": d.get("promptTitle") or "", "say": d.get("prompt") or ""})
    for t, zh, en in (("controls", "控件", "form controls"), ("oleObjects", "嵌入的文件", "embedded files")):
        if (x := root.find(q(t))) is not None:
            kept.append([len(x), zh, en])
    if n := len(list(root.iter(f"{{{X14}}}sparkline"))):
        kept.append([n, "迷你图", "sparklines"])
    p = root.find(q("sheetProtection"))
    return {"i": i, "kind": "sheet", "rows": mr, "cols": mc, "defw": defw, "defh": round(defh, 1), "colw": cols, "rowh": rows, "merges": [list(m) for m in merges(s)], "freeze": frozen,
            "grid": v.get("showGridLines") not in ("0", "false"), "rtl": v.get("rightToLeft") in YES, "at": list(area(sel.get("activeCell"))[:2]) if sel is not None else [1, 1],
            "links": links, "lists": lists, "notes": notes, "draws": draws, "filters": [{"a": list(a), "on": [int(k.get("colId")) for k in f.findall(q("filterColumn"))]} for a, f in filters(b, i)],
            "tables": [{"name": t["name"], "a": [t["r1"], t["c1"], t["r2"], t["c2"]], "head": t["head"], "look": table_look(b, t)} for t in tables(b) if t["si"] == i], "pivots": pivots, "kept": kept,
            "styles": {str(c[3]): b.styles.look(c[3]) for c in cols if c[3]}, "locked": p is not None and p.get("sheet") in YES, "font": b.styles.look(0).get("ff", "Calibri"), "size": b.styles.look(0).get("fs", 11)}


def filters(b: Book, i: int) -> list:
    """[(area, autoFilter element)] of the sheet and of its Excel tables."""
    got = [b.sheets[i].root().find(q("autoFilter")), *(b.xml(t["part"]).find(q("autoFilter")) for t in tables(b) if t["si"] == i)]
    return [(area(f.get("ref")), f) for f in got if f is not None]


def table_look(b: Book, t: dict) -> dict:
    """The colours of a built-in table style, near enough: head and bands in the accent it names."""
    e = b.xml(t["part"]).find(q("tableStyleInfo"))
    m = re.fullmatch(r"TableStyle(Light|Medium|Dark)(\d+)", (e.get("name") or "") if e is not None else "")
    if not m:
        return {}
    k = (int(m[2]) - 1) % 7
    return {"c": "#000000" if k == 0 else "#" + b.styles.theme[3 + k], "kind": m[1], "bands": e.get("showRowStripes") == "1"}


def heights(b: Book, s, cols, defw) -> dict[int, float]:
    """Rows without a height of their own that need more: wrapped text and large letters. Excel does the same when it opens the file."""
    out: dict = {}
    free = [r for r in s.order() if b' ht="' not in s.rows[r].attrs and (s.rows[r].body or s.rows[r]._c)]
    if not free or len(free) > 4000:
        return out
    span = {(r, c) for m in merges(s) for r in range(m[0], min(m[2], m[0] + 200) + 1) for c in range(m[1], min(m[3], m[1] + 60) + 1)}
    base = b.styles.look(0).get("fs", 11)
    for r in free:
        most = 0.0
        for c, x in s.cells(r).items():
            if not x.s or x.v is None:
                continue
            k = b.styles.look(x.s)
            fs, n = k.get("fs", 11), 1
            if k.get("w") and (r, c) not in span:
                t = x.v if isinstance(x.v, str) else show(x.v, k.get("nf", "General"))[0]
                room = max((next((w for a, z, w, _ in cols if a <= c <= z), defw) - 6) / (fs * .7), 1)
                n = sum(max(1, math.ceil(wide(p) / room)) for p in t.split("\n"))
            if n > 1 or fs > base:
                most = max(most, n * fs * 1.81 + 1)
        if most > 20:
            out[r] = round(min(most, 545), 1)
    return out


# ---------- pictures and charts

def drawings(b: Book, part: str, e: Engine | None) -> list[dict]:
    out, rel = [], b.rels(part)
    for n, an in enumerate(b.xml(part)):
        if local(an) not in ("twoCellAnchor", "oneCellAnchor", "absoluteAnchor"):
            continue

        def point(t, an=an):
            k = an.find(DRAW + t)
            return [int(k.findtext(DRAW + "row")) + 1, int(k.findtext(DRAW + "col")) + 1, int(k.findtext(DRAW + "rowOff") or 0) // EMU, int(k.findtext(DRAW + "colOff") or 0) // EMU] if k is not None else None

        def first(name, ns=None, an=an):
            return next((k for k in an.iter() if isinstance(k.tag, str) and local(k) == name and (ns is None or k.get(ns))), None)
        d = {"n": n, "from": point("from") or [1, 1, 0, 0], "to": point("to")}
        if (x := an.find(DRAW + "ext")) is not None:
            d["ext"] = [int(x.get("cx")) // EMU, int(x.get("cy")) // EMU]
        if (x := an.find(DRAW + "pos")) is not None:
            d["from"] = [1, 1, int(x.get("y")) // EMU, int(x.get("x")) // EMU]
        name = first("cNvPr")
        if name is not None and name.get("hidden") == "1":
            continue
        d["name"] = (name.get("descr") or name.get("name") or "") if name is not None else ""
        chart, blip = first("chart", f"{{{R}}}id"), first("blip")
        if chart is not None:
            target = rel.get(chart.get(f"{{{R}}}id"), ("", "", False))[1]
            d.update(k="chart", chart=None)
            if b.has(target) and "chartEx" not in target:
                try:
                    d["chart"] = chart_of(b, target, e)
                except (Bad, Unknown, ValueError, AttributeError, TypeError, IndexError):
                    pass                                   # the page shows a box with its name
        elif blip is not None and an.find(DRAW + "pic") is not None:
            target = rel.get(blip.get(f"{{{R}}}embed"), ("", "", False))[1]
            ok = target.rsplit(".", 1)[-1].lower() in PIC and b.has(target)
            d.update(k="pic" if ok else "other", part=target if ok else "")
        else:
            t = "\n".join("".join(r.text or "" for r in p.iter(A + "t")) for p in an.iter(A + "p")).strip()
            d.update(k="shape" if t else "other", text=t[:2000])
            sp = next(an.iter(DRAW + "spPr"), None)
            if sp is not None and (c := paint(b, sp.find(A + "solidFill"))):
                d["bg"] = c
        out.append(d)
    return out




def paint(b: Book, e) -> str | None:
    """The colour of a DrawingML fill."""
    if e is None or not len(e):
        return None
    k = e[0]
    if local(k) == "schemeClr":
        at = {"bg1": 0, "lt1": 0, "tx1": 1, "dk1": 1, "bg2": 2, "lt2": 2, "tx2": 3, "dk2": 3, **{f"accent{n}": 3 + n for n in range(1, 7)}}.get(k.get("val"))
        c = b.styles.theme[at] if at is not None else None
    else:
        c = k.get("val") if local(k) == "srgbClr" else k.get("lastClr")
    if not c:
        return None
    mod = next((int(m.get("val")) / 100000 for m in k if local(m) == "lumMod"), 1)
    off = next((int(m.get("val")) / 100000 for m in k if local(m) == "lumOff"), 0)
    return "#" + "".join(f"{min(255, round(int(c[i:i + 2], 16) * mod + 255 * off)):02X}" for i in (0, 2, 4))


def values_of(b: Book, f: str, e: Engine | None, seen: bool = False, most: int = 400) -> list:
    """What a reference of a chart gives now: [(value, shown text)]. seen: without rows and columns that are hidden."""
    out: list = []
    if f.startswith("("):
        return [v for p in f.strip("()").split(",") for v in values_of(b, p, e, seen, most)][:most]
    s, r = split(f)
    i = b.index(s) if s else -1
    if i < 0 or b.sheets[i].kind != "sheet" or not re.fullmatch(r"[$A-Za-z\d:]+", r):
        name = next((g for n, _, g, _ in b.names_defined() if n.lower() == r.lower()), None)
        return values_of(b, name, e, seen, most) if name and "!" in name and name != f else out
    sh = b.sheets[i].load()
    a = clip(sh, area(r))
    off = {y for y, row in sh.rows.items() if b'hidden="1"' in row.attrs} if seen else ()
    gone = [(int(k.get("min")), int(k.get("max"))) for k in sh.root().iter(q("col")) if k.get("hidden") in YES] if seen else ()
    for y in range(a[0], a[2] + 1):
        for x in range(a[1], a[3] + 1):
            if y in off or any(p <= x <= z for p, z in gone):
                continue
            k = sh.cell(y, x)
            v = fresh(e, i, y, x, k.v if k else None)[0]
            out.append((v, show(v, b.styles.code(k.s), b.d1904)[0] if k else ""))
            if len(out) >= most:
                return out
    return out


def chart_of(b: Book, part: str, e: Engine | None) -> dict | None:
    """Enough of a chart to draw it on the page. The chart in the file is not touched."""
    root = b.xml(part)
    plot, t = root.find(f".//{C}plotArea"), root.find(f"{C}chart/{C}title")
    if plot is None:
        return None
    out, title = [], ""

    def said(x, plain):
        return (values_of(b, x.text, e) or [("", "")])[0][1] if x is not None else plain

    def val(k, name):
        x = k.find(C + name)
        return x.get("val") if x is not None else None
    seen = next((k.get("val") for k in root.iter(C + "plotVisOnly")), "0") not in ("0", "false")
    if t is not None:
        title = said(t.find(f".//{C}f"), "".join(x.text or "" for x in t.iter(A + "t")))
    for k in plot:
        kind = local(k)
        if not kind.endswith("Chart"):
            continue
        xy = kind in ("scatterChart", "bubbleChart")
        for s in k.findall(C + "ser"):
            cat, vals = s.find(f"{C}{'xVal' if xy else 'cat'}//{C}f"), s.find(f"{C}{'yVal' if xy else 'val'}//{C}f")
            if vals is None:
                continue
            sp, colour = s.find(C + "spPr"), None
            if sp is not None:
                colour = paint(b, sp.find(A + "solidFill")) or paint(b, sp.find(f"{A}ln/{A}solidFill"))
            pts = {val(p, "idx"): c for p in s.findall(C + "dPt") if (c := paint(b, p.find(f"{C}spPr/{A}solidFill")))}
            out.append({"kind": kind[:-5], "name": said(s.find(f"{C}tx//{C}f"), s.findtext(f"{C}tx/{C}v") or ""), "c": colour or "#" + b.styles.theme[4 + len(out) % 6], "pts": pts,
                        "v": [v if isinstance(v, (int, float)) and not isinstance(v, bool) else None for v, _ in values_of(b, vals.text, e, seen)],
                        "cat": [v if xy else x for v, x in (values_of(b, cat.text, e, seen) if cat is not None else [])], "dir": val(k, "barDir"), "stack": val(k, "grouping")})
    return {"title": title, "series": out[:24], "legend": root.find(f".//{C}legend") is not None} if out else None


# ---------- colour rules

def fresh(e: Engine | None, i: int, r: int, c: int, v):
    """(the value now, the reason when only Excel can give it)"""
    if e is None:
        return v, None
    k = (i, r, c)
    if k in e.unsure:
        return v, e.unsure[k]
    d = e.dirty.get((i, c))
    if (d and r in d) or e.spill:
        try:
            e.ready(i, r, c, r, c)
        except Unknown:
            pass
        if k in e.unsure:
            return v, e.unsure[k]
    return (e.new[k], None) if k in e.new else (v, None)


KNOWN = {"expression", "cellIs", "colorScale", "dataBar", "iconSet", "top10", "aboveAverage", "duplicateValues", "uniqueValues", "containsText", "notContainsText", "beginsWith", "endsWith", "containsBlanks",
         "notContainsBlanks", "containsErrors", "notContainsErrors", "timePeriod"}


def rules(b: Book, i: int) -> list[dict]:
    k = b.memo.get(("rules", i))
    if k is not None and k[0] is b.sheets[i].tail:
        return k[1]
    out: list = []
    for box in b.sheets[i].root().iter(q("conditionalFormatting"), f"{{{X14}}}conditionalFormatting"):
        areas = [area(a) for a in (box.get("sqref") or box.findtext(f"{{{XM}}}sqref") or "").split()]
        new = box.tag.startswith("{" + X14)
        for r in box:
            if local(r) != "cfRule" or not areas or r.get("type") not in KNOWN:
                continue
            d = {"areas": areas, "first": (min(a[0] for a in areas), min(a[1] for a in areas)), "type": r.get("type"), "prio": int(r.get("priority") or 9999), "op": r.get("operator"),
                 "f": [f.text or "" for f in r if local(f) in ("formula", "f")], "stop": r.get("stopIfTrue") in YES, "rank": int(r.get("rank") or 10), "pct": r.get("percent") in YES,
                 "bottom": r.get("bottom") in YES, "above": r.get("aboveAverage") not in ("0", "false"), "equal": r.get("equalAverage") in YES}
            if new and d["type"] == "dataBar" and any(o["type"] == "dataBar" and o["areas"] == areas for o in out):
                continue                                   # the newer half of a bar that is there already
            if r.get("dxfId"):
                d["look"] = b.styles.dxf(int(r.get("dxfId")))
            for x in r:
                if new and local(x) == "dxf":
                    d["look"] = b.styles.dxf_look(x)
                if local(x) in ("colorScale", "dataBar", "iconSet"):
                    d.update(set=x.get("iconSet") or "3TrafficLights1", turn=x.get("reverse") in YES, only=x.get("showValue") in ("0", "false"),
                             points=[(v.get("type"), v.get("val") or next((f.text for f in v if local(f) == "f"), None), v.get("gte") not in ("0", "false")) for v in x if local(v) == "cfvo"],
                             colours=[b.styles.colour(v) or "#638EC6" for v in x if local(v) in ("color", "fillColor")])
            out.append(d)
    out.sort(key=lambda d: d["prio"])
    b.memo[("rules", i)] = (b.sheets[i].tail, out)
    return out


def numbers(b: Book, i: int, e: Engine, d: dict) -> list:
    """All numbers a rule looks at, sorted, and how often each value is there."""
    if "nums" not in d:
        s, seen, nums = b.sheets[i], {}, []
        for a in d["areas"]:
            a = clip(s, a)
            for r in range(a[0], a[2] + 1):
                for c, k in s.cells(r).items():
                    v = fresh(e, i, r, c, k.v)[0] if a[1] <= c <= a[3] else None
                    if v is not None:
                        seen[key(v)] = seen.get(key(v), 0) + 1
                        if isinstance(v, (int, float)) and not isinstance(v, bool):
                            nums.append(v)
        d["seen"], d["nums"] = seen, sorted(nums)
    return d["nums"]


def ends(b: Book, i: int, e: Engine, d: dict) -> list:
    v = numbers(b, i, e, d)
    if "ends" not in d:
        lo, hi, out = v[0], v[-1], []
        for t, x, _ in d["points"]:
            if x and t in ("num", "percent", "percentile", "formula"):
                try:
                    x = float(x)
                except ValueError:
                    x = e.once(i, *d["first"], x)
                    x = x if isinstance(x, (int, float)) else 0
            x = x or 0
            out.append(lo if t == "min" else hi if t == "max" else min(lo, 0) if t == "autoMin" else max(hi, 0) if t == "autoMax" else lo + (hi - lo) * x / 100 if t == "percent"
                       else percentile(Arr(1, 1, v), x / 100) if t == "percentile" else x)
        d["ends"] = out
    return d["ends"]


def between(z: list) -> bool:
    return len(z) > 1 and (z[0] >= 0 >= z[1] or z[0] <= 0 <= z[1])


IS = {"greaterThan": lambda z: z[0] > 0, "greaterThanOrEqual": lambda z: z[0] >= 0, "lessThan": lambda z: z[0] < 0, "lessThanOrEqual": lambda z: z[0] <= 0, "equal": lambda z: z[0] == 0,
      "notEqual": lambda z: z[0] != 0, "between": between, "notBetween": lambda z: not between(z)}


def coloured(b: Book, i: int, e: Engine, r: int, c: int, v) -> dict:
    """What the colour rules make of one cell."""
    out: dict = {}
    n = isinstance(v, (int, float)) and not isinstance(v, bool)
    for d in rules(b, i):
        if not any(a[0] <= r <= a[2] and a[1] <= c <= a[3] for a in d["areas"]):
            continue
        t, on = d["type"], False

        def ask(f, d=d):
            return e.once(i, *d["first"], f, False, r - d["first"][0], c - d["first"][1])
        try:
            if t == "cellIs" and not isinstance(v, Err):
                k = [ask(f) for f in d["f"]]
                on = not any(isinstance(x, Err) for x in k) and IS[d["op"]]([cmp(v, x) for x in k])
            elif t == "top10" and n:
                k = numbers(b, i, e, d)
                m = min(max(1, math.floor(len(k) * d["rank"] / 100)) if d["pct"] else d["rank"], len(k))
                on = v <= k[m - 1] if d["bottom"] else v >= k[-m]
            elif t == "aboveAverage" and n:
                k = numbers(b, i, e, d)
                m = sum(k) / len(k)
                on = (v > m if d["above"] else v < m) or (d["equal"] and v == m)
            elif t in ("duplicateValues", "uniqueValues") and v not in (None, ""):
                numbers(b, i, e, d)
                on = (d["seen"].get(key(v), 0) > 1) == (t == "duplicateValues")
            elif t == "colorScale" and n:
                k, cs = ends(b, i, e, d), d["colours"]
                at = next((j for j in range(1, len(k)) if v <= k[j]), len(k) - 1)
                p = min(max((v - k[at - 1]) / (k[at] - k[at - 1]), 0), 1) if k[at] != k[at - 1] else .5
                out.setdefault("bg", "#" + "".join(f"{round(int(cs[at - 1][j:j + 2], 16) * (1 - p) + int(cs[at][j:j + 2], 16) * p):02X}" for j in (1, 3, 5)))
            elif t == "dataBar" and n:
                lo, hi = ends(b, i, e, d)[:2]
                if hi > lo:
                    zero, p = min(max(-lo / (hi - lo), 0), 1) if lo < 0 else 0, min(max((v - lo) / (hi - lo), 0), 1)
                    out.setdefault("bar", [round(min(zero, p) * 100, 1), round(abs(p - zero) * 100, 1), d["colours"][0] if v >= 0 else "#FF0000"])
                    if d["only"]:
                        out["mute"] = 1
            elif t == "iconSet" and n:
                k = ends(b, i, e, d)
                m = max(sum(1 for x, (_, _, gte) in zip(k, d["points"], strict=True) if (v >= x if gte else v > x)), 1)
                out.setdefault("ic", [d["set"], len(k) + 1 - m if d["turn"] else m, len(k)])
                if d["only"]:
                    out["mute"] = 1
            elif d["f"] and t not in ("cellIs", "top10", "aboveAverage", "colorScale", "dataBar", "iconSet"):
                x = ask(d["f"][0])
                on = x is not None and not isinstance(x, (Err, str)) and truth(x)
        except (Unknown, Bad, ZeroDivisionError, KeyError, IndexError):
            continue
        if on:
            for k, x in (d.get("look") or {}).items():
                out.setdefault(k, x)
            if d["stop"]:
                break
    return out


# ---------- cells

def cells(b: Book, i: int, e: Engine, a) -> dict:
    """The cells of an area: [row, col, text, look, more]. more: k kind, e what the formula bar shows, f it is a formula (2: a list formula), u only Excel knows (2: it refers to itself),
    tc colour of the number format, c colour rules, r pieces with a look of their own."""
    s, st = b.sheets[i].load(), b.styles
    r1, c1, r2, c2 = a
    out, used = [], set()
    rs = rules(b, i)
    if any(ru["type"] in ("colorScale", "dataBar", "iconSet", "top10", "aboveAverage", "duplicateValues", "uniqueValues") for ru in rs):
        for ru in rs:                                      # values may have changed since they were counted
            for k in ("nums", "ends", "seen"):
                ru.pop(k, None)
    for r in range(r1, r2 + 1):
        row = s.cells(r)
        spans = [x for ru in rs for x in ru["areas"] if x[0] <= r <= x[2]]
        cs = {c for c in row if c1 <= c <= c2}
        for x in spans:
            cs.update(range(max(x[1], c1), min(x[3], c2) + 1))
        for c in sorted(cs):
            k = row.get(c)
            v, why = fresh(e, i, r, c, k.v if k else None)
            cf = coloured(b, i, e, r, c, v) if any(x[1] <= c <= x[3] for x in spans) else {}
            if k is None and not cf:
                continue
            look = k.s if k else 0
            code = st.code(look)
            text, colour = show(v, cf.pop("nf", None) or code, b.d1904)
            more: dict = {}
            if v is not None:
                more["k"] = "b" if isinstance(v, bool) else "n" if isinstance(v, (int, float)) else "e" if isinstance(v, Err) else "s"
            if k is not None and k.f is not None:
                g = e.forms.get((i, r, c))
                more["f"] = 2 if g and g.arr else 1
                more["e"] = "=" + shown(moved(g.text, g.dr, g.dc)) if g and g.text else text
            elif v is not None and (t := editable(v, code, b.d1904)) != text:
                more["e"] = t
            if why:
                more["u"] = 2 if why == "circular" else 1
            if colour:
                more["tc"] = colour
            if cf:
                more["c"] = cf
            if k is not None and (rich := b.strings.rich(k.x)):
                more["r"] = runs(b, rich)
            used.add(look)
            out.append([r, c, text[:3000], look, more] if more else [r, c, text, look])
        if len(out) >= MOST:
            return {"cells": out, "styles": {u: st.look(u) for u in used}, "cut": r}
    return {"cells": out, "styles": {u: st.look(u) for u in used}}


def runs(b: Book, blob: bytes) -> list:
    root = xml(b'<x xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' + blob + b"</x>")
    return [[untext((r.findtext(q("t")) or "").encode()), {k: v for k, v in b.styles._font(r.find(q("rPr"))).items() if v}] for r in root.iter(q("r"))]


def total(b: Book, i: int, e: Engine, ref: str) -> dict:
    """Sum, average and count of what is selected, as Excel shows them at the bottom: rows out of sight do not count."""
    s, v, code, seen, count = b.sheets[i].load(), [], None, set(), 0
    off = e.off(i)
    for t in ref.split(","):
        a = clip(s, area(t))
        for r in s.order():
            if not a[0] <= r <= a[2] or r in off:
                continue
            for c, k in s.cells(r).items():
                if not a[1] <= c <= a[3] or (r, c) in seen:
                    continue
                if "," in ref:
                    seen.add((r, c))
                x = fresh(e, i, r, c, k.v)[0]
                count += x is not None
                if isinstance(x, (int, float)) and not isinstance(x, bool):
                    v.append(x)
                    code = code or b.styles.code(k.s)
    if not v:
        return {"count": count}
    code = "General" if code in (None, "@") else code

    def say(x):
        return show(x, code, b.d1904)[0]
    return {"count": count, "nums": len(v), "sum": say(sum(v)), "avg": say(sum(v) / len(v)), "min": say(min(v)), "max": say(max(v))}


def choices(b: Book, i: int, e: Engine, r: int, c: int) -> list[str]:
    """What the list of a cell offers."""
    for d in b.sheets[i].load().root().iter(q("dataValidation"), f"{{{X14}}}dataValidation"):
        areas = [area(a) for a in (d.get("sqref") or d.findtext(f"{{{XM}}}sqref") or "").split()]
        if d.get("type") != "list" or not any(a[0] <= r <= a[2] and a[1] <= c <= a[3] for a in areas):
            continue
        f = next((x for x in d if local(x) == "formula1"), None)
        f = f.text if f is not None and f.text and f.text.strip() else next((k.text for k in f if local(k) == "f"), "") if f is not None else ""
        if f.startswith('"'):
            return [x.strip() for x in f.strip('"').replace('""', '"').split(",")]
        r0, c0 = min(a[0] for a in areas), min(a[1] for a in areas)
        try:
            v = Maker(b, i, r0, c0).range(tree(f), True)(X(e, i, r, c, r - r0, c - c0))
            v = v.flat() if hasattr(v, "flat") else [v]
        except (Unknown, Bad):
            return []
        code = "General"
        name, ref = split(f)
        n = b.index(name) if name else i
        if n >= 0 and re.fullmatch(r"[$A-Za-z\d:]+", ref):
            (_, x), (_, y) = parse(ref)[0]
            k = b.sheets[n].load().cell(y or 1, x or 1)
            code = b.styles.code(k.s) if k else code
        return [x for x in (show(y, code, b.d1904)[0] for y in v[:2000] if y is not None) if x]
    return []


def jump(b: Book, i: int, r: int, c: int, way: str) -> list[int]:
    """Where Ctrl with an arrow goes: the end of the block, or the next filled cell, or the edge."""
    s = b.sheets[i].load()
    off = {y for y, row in s.rows.items() if b'hidden="1"' in row.attrs}

    def full(y, x):
        k = s.cell(y, x)
        return k is not None and (k.v is not None or k.f is not None)
    if way in ("up", "down"):
        on = [y for y in s.order() if y not in off and full(y, c)]
        at, edge = r, 1 if way == "up" else MAX_R
    else:
        on = sorted(x for x, k in s.cells(r).items() if k.v is not None or k.f is not None)
        at, edge = c, 1 if way == "left" else MAX_C
    d = -1 if way in ("up", "left") else 1
    ahead = [x for x in on if (x - at) * d > 0][::d]
    if not ahead:
        to = edge
    elif at in on and ahead[0] == at + d:
        to = next((x for x, y in zip(ahead, ahead[1:], strict=False) if y != x + d), ahead[-1])
    else:
        to = ahead[0]
    return [to, c] if way in ("up", "down") else [r, to]


def look_for(b: Book, i: int, x: dict) -> dict:
    """Every place that holds a text: at most 500 are sent, all are counted."""
    out, n = [], 0
    for j in range(len(b.sheets)) if x.get("all") else [i]:
        s = b.sheets[j]
        if s.kind != "sheet" or (x.get("all") and s.state != "visible") or not x["find"]:
            continue
        for r, c, t in found(b, s.load(), x["find"], bool(x.get("case")), bool(x.get("whole"))):
            n += 1
            if len(out) < 500:
                out.append([j, r, c, t[:80]])
    return {"found": out, "n": n}


def filter_values(b: Book, i: int, e: Engine, r: int, c: int) -> dict:
    """The texts of a filtered column, how often each stands there and whether it is seen now."""
    s = b.sheets[i].load()
    a = next((a for a, _ in filters(b, i) if a[1] <= c <= a[3] and a[0] <= r <= a[2]), None)
    if not a:
        return {"values": []}
    off, got = e.off(i), {}
    for y in range(a[0] + 1, a[2] + 1):
        k = s.cell(y, c)
        v = fresh(e, i, y, c, k.v if k else None)[0]
        t = show(v, b.styles.code(k.s), b.d1904)[0].strip() if k else ""
        g = got.setdefault(t.lower(), [t, 0, False, v])
        g[1] += 1
        g[2] = g[2] or y not in off

    def rank(g):
        o = order_key(g[3])
        return (o[0], o[1].encode("gb18030", "replace")) if o[0] == 1 else o
    vals = sorted(got.values(), key=rank)
    return {"values": [g[:3] for g in vals[:2000]], "more": max(0, len(vals) - 2000), "area": ref_of(a)}


def media(b: Book, part: str) -> tuple[bytes, str] | None:
    ext = posixpath.splitext(part)[1].lstrip(".").lower()
    if not part.startswith("xl/media/") or ".." in part or ext not in PIC or not b.has(part):
        return None
    return b.read(part), PIC[ext]


def block(ref: str) -> tuple[int, int, int, int]:
    r1, c1, r2, c2 = area(ref)
    return r1, c1, min(r2, r1 + 2000, MAX_R), min(c2, c1 + 400, MAX_C)
