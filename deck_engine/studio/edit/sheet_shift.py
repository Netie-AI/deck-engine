"""Rows, columns and tabs that come and go. Everything that names a cell moves with it: formulas on every sheet, names, merged cells, colour rules,
lists, links, filters, panes, print areas, notes, pictures, charts, Excel tables and the source of a pivot table."""
from __future__ import annotations

import posixpath
import re

from lxml import etree

from . import EditError
from .sheet_book import MAX_C, MAX_R, R, XM, Cell, Row, Sheet, addr, area, col, dump, local, place, q, ref_of, xml
from .sheet_calc import Engine, tables
from .sheet_do import A1, Work, _cm, do, make
from .sheet_formula import cut, moved, quote, resheet, shifted

DRAW = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
CHART = "http://schemas.openxmlformats.org/drawingml/2006/chart"
NEW_SHEET = (b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
             b'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><dimension ref="A1"/><sheetViews><sheetView workbookViewId="0"/></sheetViews>'
             b'<sheetFormatPr defaultRowHeight="15"/><sheetData/><pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/></worksheet>')


def slide(a: A1, rows: bool, at: int, n: int) -> A1 | None:
    x, y = (a[0], a[2]) if rows else (a[1], a[3])
    if y >= (MAX_R if rows else MAX_C) and x == 1:
        return a
    g = cut(x, y, at, n, MAX_R if rows else MAX_C)
    return None if g is None else (g[0], a[1], g[1], a[3]) if rows else (a[0], g[0], a[2], g[1])


def _formula_tags(e) -> bool:
    return local(e) in ("formula", "formula1", "formula2", "f") and bool(e.text)


def frame(root, name: str, rows: bool, at: int, n: int, own: bool):
    """The part of a sheet around its rows. own: it is the sheet that changes; else only formulas that name it."""
    for e in list(root.iter()):
        if not isinstance(e.tag, str) or (e.getparent() is None and e is not root):
            continue
        t = local(e)
        if own and t in ("cfRule", "dataValidation") and n < 0:       # the first cell of a rule goes: its formula is read from the next one
            box = e if t == "dataValidation" else e.getparent()
            sq = box.get("sqref") or next((k.text for k in box if local(k) == "sqref"), "") or ""
            spans = [area(x) for x in sq.split()]
            if spans:
                first = min(a[0 if rows else 1] for a in spans)
                left = [g for a in spans for g in range(a[0 if rows else 1], min(a[2 if rows else 3], a[0 if rows else 1] - n + 1) + 1) if not at <= g < at - n]
                if at <= first < at - n and left:
                    k = min(left) - first
                    for f in e.iter():
                        if isinstance(f.tag, str) and _formula_tags(f):
                            f.text = moved(f.text, k if rows else 0, 0 if rows else k)
                        elif local(f) == "f" and f.text:
                            f.text = moved(f.text, k if rows else 0, 0 if rows else k)
        if _formula_tags(e) and t != "f":
            e.text = shifted(e.text, name, name if own else "\0", rows, at, n)
        elif t == "f" and e.text and e.tag.startswith("{" + XM):
            e.text = shifted(e.text, name, name if own else "\0", rows, at, n)
        if not own:
            continue
        if t == "sqref" and e.text:
            got = [g for x in e.text.split() if (g := slide(area(x), rows, at, n))]
            if got:
                e.text = " ".join(ref_of(g) for g in got)
            else:
                p = e.getparent()
                p.getparent().remove(p)
                continue
        for k in ("sqref", "ref"):
            if e.get(k) and t not in ("dimension", "f"):
                got = [g for x in e.get(k).split() if (g := slide(area(x), rows, at, n))]
                if t == "mergeCell" and got and got[0][:2] == got[0][2:]:
                    got = []
                if got:
                    e.set(k, " ".join(ref_of(g) for g in got))
                elif t == "selection":
                    e.set(k, addr(at, 1) if rows else addr(1, at))
                else:
                    e.getparent().remove(e)
        for k in ("topLeftCell", "activeCell"):
            if e.get(k):
                g = slide(area(e.get(k)), rows, at, n)
                e.set(k, ref_of(g or ((at, 1, at, 1) if rows else (1, at, 1, at))))
        if t == "pane" and e.get("state") in ("frozen", "frozenSplit"):
            k = "ySplit" if rows else "xSplit"
            v = int(float(e.get(k) or 0))
            if v and at <= v:
                v = v + n if n > 0 else v - max(0, min(v, at - n - 1) - at + 1)
                if v > 0:
                    e.set(k, str(v))
                else:
                    e.attrib.pop(k)
        if t == "filterColumn" and not rows and e.getparent().tag == q("autoFilter"):
            e.set("dsold", e.get("colId"))
        if t == "brk" and local(e.getparent()) == ("rowBreaks" if rows else "colBreaks"):
            g = cut(int(e.get("id")) + 1, int(e.get("id")) + 1, at, n, MAX_R)
            if g:
                e.set("id", str(g[0] - 1))
            else:
                e.getparent().remove(e)
    if own and not rows:
        box = root.find(q("cols"))
        for e in list(box) if box is not None else []:
            g = cut(int(e.get("min")), int(e.get("max")), at, n, MAX_C)
            if g:
                e.set("min", str(g[0]))
                e.set("max", str(g[1]))
            else:
                box.remove(e)
        if box is not None and not len(box):
            root.remove(box)
    for box in list(root):
        if local(box) in ("mergeCells", "dataValidations", "hyperlinks", "conditionalFormatting", "rowBreaks", "colBreaks", "protectedRanges", "ignoredErrors"):
            if not len(box):
                root.remove(box)
            elif box.get("count"):
                box.set("count", str(len(box)))


def filter_columns(e, old: A1, at: int, n: int):
    """The column numbers of a filter count from its left edge."""
    for f in list(e.findall(q("filterColumn"))):
        f.attrib.pop("dsold", None)
        c = old[1] + int(f.get("colId"))
        g = cut(c, c, at, n, MAX_C)
        new = slide(old, False, at, n)
        if g and new:
            f.set("colId", str(g[0] - new[1]))
        else:
            e.remove(f)


def anchors(root, rows: bool, at: int, n: int):
    """Pictures and charts move with the cells below them; one that spans the place grows or shrinks."""
    t, off, most = ("row", "rowOff", MAX_R) if rows else ("col", "colOff", MAX_C)
    for e in list(root):
        kind = local(e)
        if kind not in ("twoCellAnchor", "oneCellAnchor") or e.get("editAs") == "absolute":
            continue
        ends = [k for k in e if local(k) in ("from", "to")]
        at_ = [int(k.findtext(f"{{{DRAW}}}{t}")) + 1 for k in ends]
        span = (at_[0], at_[-1])
        size = span[1] - span[0]
        if n < 0 and at <= span[0] and span[1] < at - n:               # its cells are gone: Excel takes the picture away; here it stays, at the edge
            new = (at, at + size)
        else:
            g = cut(*span, at, n, most)
            new = g or (at, at + size)
            if e.get("editAs") == "oneCell":
                new = (new[0], new[0] + size)
        for k, v in zip(ends, new if len(ends) > 1 else new[:1], strict=True):
            k.find(f"{{{DRAW}}}{t}").text = str(max(v - 1, 0))
            if n < 0 and at <= (span[0] if local(k) == "from" else span[1]) < at - n and (o := k.find(f"{{{DRAW}}}{off}")) is not None:
                o.text = "0"


def charts(w: Work, fn):
    """fn(formula) for everything a chart reads, in every chart of the workbook. A chart that does not change keeps its bytes."""
    for part in [p for p in w.b.names() if re.fullmatch(r"xl/charts/chart(Ex)?\d+\.xml", p)]:
        blob = w.b.read(part)
        root, hit = xml(blob), False
        for e in root.iter():
            if isinstance(e.tag, str) and local(e) == "f" and e.text:
                f = fn(e.text)
                if f != e.text:
                    e.text, hit = f, True
        if hit:
            w.b.write(part, dump(root))


def formulas(w: Work, fn, frames=True):
    """fn(formula, sheet) -> formula, over cells, rules, lists and names. Cells that change are worked out again."""
    for i, s in enumerate(w.b.sheets):
        if s.kind != "sheet":
            continue
        s.load()
        full = [r for r in s.order() if s.rows[r].body is None or b"<f" in s.rows[r].body]
        if any(b't="shared"' in (s.rows[r].body or b"") for r in full) and any(x.fa and x.fa.get("t") == "shared" and x.f and fn(x.f, s) != x.f for r in full for x in s.cells(r).values()):
            w.unshare(i, s)
        for r in full:
            new = {}
            for c, x in s.cells(r).items():
                if x.f:
                    f = fn(x.f, s)
                    if f != x.f:
                        new[c] = make(w.b, x.s, x.v, f, x.fa, _cm(x))
                        w.wild.append((i, r, c))
            if new:
                s.put_cells(r, new)
        if frames:
            root, hit = s.fresh(), False
            for e in root.iter():
                if isinstance(e.tag, str) and _formula_tags(e):
                    f = fn(e.text, s)
                    if f != e.text:
                        e.text, hit = f, True
            if hit:
                s.edit(root)


def names(w: Work, fn):
    """fn(formula, name, sheet number or None) -> formula or None (the name goes)."""
    wb = w.b.workbook()
    box = wb.find(q("definedNames"))
    if box is None:
        return
    hit = False
    for e in list(box):
        f = fn(e.text or "", e.get("name"), int(e.get("localSheetId")) if e.get("localSheetId") else None)
        if f is None:
            box.remove(e)
            hit = True
        elif f != e.text:
            e.text, hit = f, True
    if hit:
        if not len(box):
            wb.remove(box)
        w.b.put_workbook(wb)


def frozen_rows(sh) -> int:
    p = next(sh.root().iter(q("pane")), None)
    return int(float(p.get("ySplit") or 0)) if p is not None and (p.get("state") or "").startswith("frozen") else 0


def heads(b, i: int, sh) -> list[A1]:
    e = sh.root().find(q("autoFilter"))
    return ([area(e.get("ref"))] if e is not None else []) + [(t["r1"], t["c1"], t["r2"], t["c2"]) for t in tables(b) if t["si"] == i and t["head"]]


def lines(w: Work, i: int, sh, rows: bool, at: int, n: int):
    """n > 0: n empty rows (columns) before `at`; n < 0: -n rows (columns) from `at` go."""
    mr, mc = sh.size()
    if n > 0 and (mr if rows else mc) + n > (MAX_R if rows else MAX_C):
        raise EditError("表格满了，放不下了 | The sheet is full")
    end = at - n - 1
    b = w.b
    rel = b.rels(sh.part)
    for t, part, _ in rel.values():
        if t.endswith("/pivotTable"):
            a = area(b.xml(part).find(q("location")).get("ref"))
            x, y = (a[0], a[2]) if rows else (a[1], a[3])
            if (x < at <= y) if n > 0 else (at <= y and end >= x):
                raise EditError("这里是数据透视表，不能在中间插入或删除 | This is a pivot table: rows and columns inside it cannot come or go")
    for t in tables(b):
        if t["si"] != i:
            continue
        x, y = (t["r1"], t["r2"]) if rows else (t["c1"], t["c2"])
        if n < 0 and rows and t["head"] and at <= x <= end and end < y:
            raise EditError("不能只删 Excel 表格的标题行 | The head row of an Excel table cannot go alone")
    for si, r1, c1, r2, c2, k in w.e.spill:
        x, y = (r1, r2) if rows else (c1, c2)
        if si == i and not w.e.forms[k].dyn and ((x < at <= y) if n > 0 else (at <= y and end >= x and not (at <= x and end >= y))):
            raise EditError("这里有一组连在一起的公式（数组），不能从中间插入或删除 | This cuts through an array formula")
    name = sh.name
    w.flush()
    w.unshare(i, sh)

    def fn(f, s):
        return shifted(f, name, s.name, rows, at, n)
    formulas(w, fn, frames=False)
    # formulas that only count rows or ask for their own row have the same text but another answer
    ask = [k for k, f in w.e.forms.items() if k[0] == i and re.search(r"(?i)\b(ROW|COLUMN|CELL|ADDRESS|OFFSET|INDIRECT)\(", f.text)]
    ask += [k for k, f in w.e.forms.items() if any(p[0] == i and (p[3] >= MAX_R if rows else p[4] >= MAX_C) for p in w.e.places(k, f))]
    stay = {k for k in w.wild if isinstance(k, tuple)} | set(ask) | {(si, r, c) for (si, c), rs in w.e.dirty.items() for r in rs}
    w.e.dirty = {}
    kept = {}
    if rows:
        for r in sh.order():
            if n < 0 and at <= r <= end:
                continue
            kept[r + n if r >= at else r] = sh.rows[r]
        if n > 0 and at > 1 and (at - 1) in sh.rows:           # new rows look like the row above
            src = at - 1                                       # below a head row the new row looks like the rows it joins
            if at in sh.rows and (at - 1 == frozen_rows(sh) or any(a[0] == at - 1 for a in heads(b, i, sh))):
                src = at
            up = sh.rows[src]
            look = {c: make(b, x.s, None) for c, x in sh.cells(src).items() if x.s}
            attrs = re.sub(rb' (hidden|spans|collapsed|outlineLevel)="[^"]*"', b"", up.attrs)
            for r in range(at, at + n):
                if look or attrs:
                    kept[r] = Row(r, attrs, None, dict(look))
        sh.set_rows(kept)
    else:
        for r in sh.order():
            row, new = sh.rows[r], {}
            cells = sh.cells(r)
            for c, x in cells.items():
                if n < 0 and at <= c <= end:
                    continue
                new[c + n if c >= at else c] = x
            if n > 0 and at > 1 and (x := cells.get(at - 1)) is not None and x.s:
                for c in range(at, at + n):
                    new[c] = make(b, x.s, None)
            kept[r] = Row(r, re.sub(rb' spans="[^"]*"', b"", row.attrs), None, new)
        sh.set_rows(kept)
    for r in sh.order():                                       # the area of a list formula stands on the formula
        row = sh.rows[r]
        if row.body is not None and b'ref="' not in row.body:
            continue
        new = {}
        for c, x in sh.cells(r).items():
            if x.fa and x.fa.get("ref") and x.f:
                g = slide(area(x.fa["ref"]), rows, at, n)
                new[c] = make(b, x.s, x.v, x.f, {**x.fa, "ref": ref_of(g) if g else addr(r, c)}, _cm(x))
        if new:
            sh.put_cells(r, new)
    old = None
    for j, s in enumerate(b.sheets):
        if s.kind != "sheet":
            continue
        if j != i and name.encode() not in s.tail and quote(name).encode() not in s.tail and b"&apos;" not in s.tail:
            continue
        root = s.fresh()
        e = root.find(q("autoFilter"))
        old = area(e.get("ref")) if j == i and e is not None else None
        frame(root, name, rows, at, n, j == i)
        if old and not rows and (e := root.find(q("autoFilter"))) is not None:
            filter_columns(e, old, at, n)
        s.edit(root)

    def nm(f, who, home):
        g = shifted(f, name, b.sheets[home].name if home is not None else "\0", rows, at, n)
        return None if who.startswith("_xlnm.") and "#REF!" in g and g != f else g
    names(w, nm)
    charts(w, lambda f: shifted(f, name, "\0", rows, at, n))
    for t in tables(b):
        if t["si"] == i:
            table(w, sh, t, rows, at, n)
    for t, part, _ in rel.values():
        if t.endswith("/drawing"):
            root = b.xml(part)
            anchors(root, rows, at, n)
            b.write(part, dump(root))
        elif t.endswith("/comments") or t.endswith("/threadedComment"):
            root = b.xml(part)
            for e in [e for e in root.iter() if isinstance(e.tag, str) and e.get("ref")]:
                g = slide(area(e.get("ref")), rows, at, n)
                if g:
                    e.set("ref", ref_of(g))
                else:
                    e.getparent().remove(e)
            b.write(part, dump(root))
        elif t.endswith("/vmlDrawing"):
            b.write(part, vml(b.read(part), rows, at, n))
        elif t.endswith("/pivotTable"):
            root = b.xml(part)
            e = root.find(q("location"))
            g = slide(area(e.get("ref")), rows, at, n)
            if g:
                e.set("ref", ref_of(g))
                b.write(part, dump(root))
    for part in [p for p in b.names() if re.fullmatch(r"xl/pivotCache/pivotCacheDefinition\d+\.xml", p)]:
        root = b.xml(part)
        e = root.find(f".//{q('worksheetSource')}")
        if e is not None and e.get("ref") and (e.get("sheet") or "").lower() == name.lower() and (g := slide(area(e.get("ref")), rows, at, n)):
            if ref_of(g) != e.get("ref"):
                e.set("ref", ref_of(g))
                b.write(part, dump(root))
    b.memo.pop("tables", None)
    new = set()
    for si, r, c in stay:
        if si == i:
            g = cut(r if rows else c, r if rows else c, at, n, MAX_R)
            if not g:
                continue
            r, c = (g[0], c) if rows else (r, g[0])
        new.add((si, r, c))
    w.e = Engine(b)
    w.wild = []
    live = {k for k in new if k in w.e.forms}
    for k in live:
        w.e.soil(k)
    w.e._spread_dirty(live)
    w.changed += abs(n)


def vml(blob: bytes, rows: bool, at: int, n: int) -> bytes:
    """The yellow box of a note stands in an old drawing format: only its row or column number and its place."""
    tag = b"Row" if rows else b"Column"

    def one(m):
        s = m[0]
        k = re.search(rb"<x:" + tag + rb">\s*(\d+)\s*</x:" + tag + rb">", s)
        if not k:
            return s
        v = int(k[1]) + 1
        g = cut(v, v, at, n, MAX_R)
        if not g:
            return b""
        d = g[0] - v
        s = s.replace(k[0], b"<x:%s>%d</x:%s>" % (tag, v - 1 + d, tag))

        def move(a):
            p = [int(x) for x in a[1].split(b",")]
            if len(p) == 8:
                j = 2 if rows else 0
                p[j], p[j + 4] = max(p[j] + d, 0), max(p[j + 4] + d, 1)
            return b"<x:Anchor>" + b", ".join(b"%d" % x for x in p) + b"</x:Anchor>"
        return re.sub(rb"<x:Anchor>([\s\d,]+)</x:Anchor>", move, s)
    return re.sub(rb"<v:shape .*?</v:shape>", one, blob, flags=re.S)


def table(w: Work, sh, t: dict, rows: bool, at: int, n: int):
    """An Excel table grows and shrinks; a new column needs a name of its own."""
    b, a = w.b, (t["r1"], t["c1"], t["r2"], t["c2"])
    g = slide(a, rows, at, n)
    if g is None:
        b.unrelate(sh.part, lambda ty, target, o: target == t["part"])
        root = sh.fresh()
        box = root.find(q("tableParts"))
        have = set(b.rels(sh.part))
        for e in list(box) if box is not None else []:
            if e.get(f"{{{R}}}id") not in have:
                box.remove(e)
        if box is not None:
            if len(box):
                box.set("count", str(len(box)))
            else:
                root.remove(box)
        sh.edit(root)
        b.drop(t["part"])
        return
    if g == a:
        return
    root = b.xml(t["part"])
    root.set("ref", ref_of(g))
    f = root.find(q("autoFilter"))
    if f is not None:
        old = area(f.get("ref"))
        if fg := slide(old, rows, at, n):
            f.set("ref", ref_of(fg))
        if not rows:
            filter_columns(f, old, at, n)
    if not rows and (n > 0 and a[1] < at <= a[3] or n < 0 and at <= a[3] and at - n > a[1]):
        box = root.find(q("tableColumns"))
        if n > 0:
            seen, top = {e.get("name").lower() for e in box}, max(int(e.get("id")) for e in box)
            for j in range(n):
                k = 1
                while f"列{k}" in seen:
                    k += 1
                seen.add(f"列{k}")
                box.insert(at - a[1] + j, etree.Element(q("tableColumn"), id=str(top + j + 1), name=f"列{k}"))
                if t["head"]:
                    x = sh.cell(g[0], at + j)
                    sh.put_cells(g[0], {at + j: make(b, x.s if x else 0, f"列{k}")})
        else:
            for e in list(box)[max(at - a[1], 0):at - n - a[1]]:
                box.remove(e)
        box.set("count", str(len(box)))
    for e in root.iter(q("calculatedColumnFormula"), q("totalsRowFormula")):
        if e.text:
            e.text = shifted(e.text, sh.name, sh.name, rows, at, n)
    b.write(t["part"], dump(root))


@do("insert")
def insert(w: Work, x: dict) -> str:
    """{what: row|col, at: number, n}: before `at`."""
    i, sh = w.sheet(x)
    rows, at, n = x.get("what") != "col", int(x["at"]), int(x.get("n") or 1)
    if not 1 <= at <= (MAX_R if rows else MAX_C) or not 1 <= n <= 5000:
        raise EditError("插入的位置或数量不对 | This place or number is not right")
    w.guard(i, sh)
    lines(w, i, sh, rows, at, n)
    return f"在第 {at} 行上面插入 {n} 行 | Inserted {n} row{'s' * (n > 1)} above row {at}" if rows else f"在 {col(at)} 列左边插入 {n} 列 | Inserted {n} column{'s' * (n > 1)} left of {col(at)}"


@do("delete")
def delete(w: Work, x: dict) -> str:
    """{what: row|col, at, n} or {what: row, rows: [numbers]}"""
    i, sh = w.sheet(x)
    rows = x.get("what") != "col"
    w.guard(i, sh)
    if x.get("rows"):
        left, runs = sorted({int(r) for r in x["rows"]}), []
        for r in left:
            if runs and r == runs[-1][0] + runs[-1][1]:
                runs[-1][1] += 1
            else:
                runs.append([r, 1])
        if len(runs) > 200:
            raise EditError("要删的行太散了，请先排序 | These rows lie too far apart: sort first")
        for r, n in reversed(runs):
            lines(w, i, sh, True, r, -n)
        return f"删除 {len(left)} 行 | Deleted {len(left)} rows"
    at, n = int(x["at"]), int(x.get("n") or 1)
    if not 1 <= at <= (MAX_R if rows else MAX_C) or not 1 <= n <= MAX_R:
        raise EditError("删除的位置或数量不对 | This place or number is not right")
    lines(w, i, sh, rows, at, -n)
    a = f"{at}:{at + n - 1}" if rows else f"{col(at)}:{col(at + n - 1)}"
    return f"删除 {a} {'行' if rows else '列'} | Deleted {'rows' if rows else 'columns'} {a}"


# ---------- tabs

def good_name(w: Work, name: str, but: int = -1) -> str:
    name = str(name or "").strip()
    if not name or len(name) > 31 or re.search(r"[\[\]:*?/\\]", name) or name[0] == "'" or name[-1] == "'" or name.lower() == "history":
        raise EditError("页名最多 31 个字，不能有 [ ] : * ? / \\ | A tab name has 31 letters at most and none of [ ] : * ? / \\")
    if any(s.name.lower() == name.lower() for i, s in enumerate(w.b.sheets) if i != but):
        raise EditError(f"已经有一页叫 {name} | There is a tab called {name} already")
    return name


def tabs(w: Work, order: list[int | None]):
    """workbook.xml after the tabs changed: order holds the old numbers, None for a new one. Names that belong to a tab keep their tab."""
    wb = w.b.workbook()
    box = wb.find(q("sheets"))
    old = list(box)
    for e in old:
        box.remove(e)
    for n, s in zip(order, w.b.sheets, strict=True):
        e = old[n] if n is not None else etree.Element(q("sheet"))
        e.set("name", s.name)
        e.set("sheetId", s.sid)
        e.attrib.pop("state", None)
        if s.state != "visible":
            e.set("state", s.state)
        e.set(f"{{{R}}}id", s.rid)
        box.append(e)
    to = {n: k for k, n in enumerate(order) if n is not None}
    names_ = wb.find(q("definedNames"))
    for e in list(names_) if names_ is not None else []:
        if e.get("localSheetId"):
            n = to.get(int(e.get("localSheetId")))
            if n is None:
                names_.remove(e)
            else:
                e.set("localSheetId", str(n))
    if names_ is not None and not len(names_):
        wb.remove(names_)
    for v in wb.iter(q("workbookView")):
        for k in ("activeTab", "firstSheet"):
            if v.get(k):
                v.set(k, str(to.get(int(v.get(k)), 0)))
        shown = [k for k, s in enumerate(w.b.sheets) if s.state == "visible"]
        if int(v.get("activeTab") or 0) not in shown and shown:
            v.set("activeTab", str(shown[0]))
    w.b.put_workbook(wb)
    w.flush()
    w.b.memo.pop("tables", None)
    pend = {(to[si], r, c) for (si, c), rs in w.e.dirty.items() if si in to for r in rs}
    pend |= {(to[k[0]], *k[1:]) for k in w.wild if isinstance(k, tuple) and k[0] in to}
    w.wild = []
    w.e = Engine(w.b)
    live = {k for k in pend if k in w.e.forms}
    for k in live:
        w.e.soil(k)
    w.e._spread_dirty(live)
    app(w)


def app(w: Work):
    """docProps/app.xml lists the tabs; a list that is wrong is worse than none."""
    if not w.b.has("docProps/app.xml"):
        return
    root = w.b.xml("docProps/app.xml")
    hit = [e for e in root if local(e) in ("TitlesOfParts", "HeadingPairs")]
    for e in hit:
        root.remove(e)
    if hit:
        w.b.write("docProps/app.xml", dump(root))


def spare(w: Work) -> str:
    return str(max(int(s.sid) for s in w.b.sheets) + 1)


@do("tab")
def tab(w: Work, x: dict) -> str:
    """{act: add|rename|move|copy|delete|hide|show|colour, sheet, name, to, colour}"""
    act, b = x.get("act"), w.b
    n = len(b.sheets)
    if act == "add":
        k = 1
        while b.index(f"工作表{k}") >= 0:
            k += 1
        name = good_name(w, x.get("name") or f"工作表{k}")
        at = min(int(x["to"]), n) if x.get("to") is not None else n
        part = b.free(posixpath.dirname(b.main) + "/worksheets/sheet{}.xml")
        b.write(part, NEW_SHEET, "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
        s = Sheet(b, name, spare(w), "visible", b.relate(b.main, "worksheet", part), part)
        b.sheets.insert(at, s.load())
        tabs(w, [*range(at), None, *range(at, n)])
        return f"加了一页 {name} | Added the tab {name}"
    i = int(x.get("sheet") or 0) if not isinstance(x.get("sheet"), str) or x["sheet"].isdigit() else b.index(x["sheet"])
    if not 0 <= i < n:
        raise EditError("没有这一页 | There is no such sheet")
    s = b.sheets[i]
    if act == "rename":
        name, old = good_name(w, x.get("name"), i), s.name
        if name == old:
            raise EditError("名字没有变 | The name is the same")
        formulas(w, lambda f, _: resheet(f, old, name))
        names(w, lambda f, who, home: resheet(f, old, name))
        charts(w, lambda f: resheet(f, old, name))
        for part in [p for p in b.names() if re.fullmatch(r"xl/pivotCache/pivotCacheDefinition\d+\.xml", p)]:
            root = b.xml(part)
            e = root.find(f".//{q('worksheetSource')}")
            if e is not None and (e.get("sheet") or "").lower() == old.lower():
                e.set("sheet", name)
                b.write(part, dump(root))
        links(w, old, name)
        s.name = name
        w.wild = []                                        # the values are the same
        tabs(w, list(range(n)))
        return f"{old} 改名为 {name} | Renamed {old} to {name}"
    if act == "move":
        to = min(max(int(x["to"]), 0), n - 1)
        order = [k for k in range(n) if k != i]
        order.insert(to, i)
        b.sheets = [b.sheets[k] for k in order]
        tabs(w, order)
        return f"{s.name} 移到第 {to + 1} 个 | Moved {s.name} to place {to + 1}"
    if act in ("hide", "show", "delete") and act != "show" and sum(k.state == "visible" for k in b.sheets) - (s.state == "visible") < 1:
        raise EditError("至少要留一页看得到的 | One tab has to stay in sight")
    if act == "delete":
        gone = s.name
        b.sheets.pop(i)
        formulas(w, lambda f, _: resheet(f, gone, None))
        w.wild = [((k[0] + (k[0] >= i)), *k[1:]) if isinstance(k, tuple) else k for k in w.wild]
        names(w, lambda f, who, home: resheet(f, gone, None))
        charts(w, lambda f: resheet(f, gone, None))
        away(b, s.part)
        b.unrelate(b.main, lambda ty, t, o: t == s.part)
        tabs(w, [k for k in range(n) if k != i])
        return f"删除了 {gone} 这一页 | Deleted the tab {gone}"
    if act in ("hide", "show"):
        s.state = "hidden" if act == "hide" else "visible"
        tabs(w, list(range(n)))
        return f"隐藏了 {s.name} | Hid {s.name}" if act == "hide" else f"显示 {s.name} | Showed {s.name}"
    if s.kind != "sheet":
        raise EditError("这一页是图表页，在这里不能改 | This tab is a chart sheet and cannot be changed here")
    s.load()
    if act == "colour":
        from .sheet_look import hexcolour
        root = s.fresh()
        pr = place(root, "sheetPr")
        for e in pr.findall(q("tabColor")):
            pr.remove(e)
        if x.get("colour"):
            pr.insert(0, etree.Element(q("tabColor"), rgb="FF" + hexcolour(x["colour"])))
        s.edit(root)
        return f"{s.name} 的页签改了颜色 | Changed the colour of the tab {s.name}"
    if act == "copy":
        base = x.get("name") or s.name
        k, name = 2, str(base)[:31]
        while b.index(name) >= 0:
            name = f"{str(base)[:26]} ({k})"
            k += 1
        name = good_name(w, name)
        w.e.settle()
        w.flush()
        s.touched = s.touched or False
        part = twin(b, s, name)
        t = Sheet(b, name, spare(w), "visible", b.relate(b.main, "worksheet", part), part)
        b.sheets.insert(i + 1, t.load())
        tabs(w, [*range(i + 1), None, *range(i + 1, n)])
        wb = b.workbook()                                  # its own print area and titles go with it
        box = wb.find(q("definedNames"))
        for e in list(box) if box is not None else []:
            if e.get("localSheetId") == str(i):
                c = etree.SubElement(box, q("definedName"), {**e.attrib, "localSheetId": str(i + 1)})
                c.text = resheet(e.text or "", s.name, name)
        b.put_workbook(wb)
        return f"复制了 {s.name} | Copied {s.name}"
    raise EditError("不认识这一步 | This step is not known")


def links(w: Work, old: str, new: str):
    """Links inside the workbook ('Sheet'!A1)."""
    for s in w.b.sheets:
        if s.kind != "sheet" or b"<hyperlink" not in s.tail:
            continue
        root, hit = s.fresh(), False
        for e in root.iter(q("hyperlink")):
            f = resheet(e.get("location") or "", old, new)
            if f != (e.get("location") or ""):
                e.set("location", f)
                hit = True
        if hit:
            s.edit(root)


def away(b, part: str):
    """A part and what only it uses."""
    mine = [t for _, t, o in b.rels(part).values() if not o]
    b.drop(part)
    if b.has(b.rels_name(part)):
        b.drop(b.rels_name(part))
    used = {t for p in b.names() if not p.endswith(".rels") for _, t, o in b.rels(p).values() if not o}
    for t in mine:
        if t not in used and b.has(t) and not t.startswith("xl/worksheets"):
            away(b, t)


def twin(b, s: Sheet, name: str) -> str:
    """A second sheet with its own charts, pictures and notes. A pivot table or an Excel table cannot be there twice: the cells stay, the tool goes."""
    part = b.free(posixpath.dirname(b.main) + "/worksheets/sheet{}.xml")
    root = xml(s.out())
    keep: dict[str, str] = {}
    for rid, (t, target, out) in b.rels(s.part).items():
        kind = t.rsplit("/", 1)[-1]
        if out:
            keep[rid] = b.relate(part, t, target, True)
        elif kind in ("drawing", "vmlDrawing", "comments"):
            keep[rid] = b.relate(part, t, clone(b, target, s.name, name))
        elif kind == "printerSettings":
            keep[rid] = b.relate(part, t, target)
    for e in list(root.iter()):
        rid = e.get(f"{{{R}}}id") if isinstance(e.tag, str) else None
        if rid and rid in keep:
            e.set(f"{{{R}}}id", keep[rid])
        elif rid:
            e.getparent().remove(e)
    for t in ("tableParts", "legacyDrawingHF", "controls", "oleObjects"):
        if (e := root.find(q(t))) is not None and not len(e):
            root.remove(e)
    for v in root.iter(q("sheetView")):
        v.attrib.pop("tabSelected", None)
    b.write(part, dump(root), "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
    return part


def clone(b, part: str, old: str, new: str) -> str:
    """A copy of a drawing with its charts; what the chart read from the sheet it reads from the copy."""
    stem = re.sub(r"\d*(\.\w+)$", r"{}\1", part)
    at = b.free(stem)
    blob = b.read(part)
    if re.search(r"/charts/chart(Ex)?\d", part):
        root = xml(blob)
        for e in root.iter():
            if isinstance(e.tag, str) and local(e) == "f" and e.text:
                e.text = resheet(e.text, old, new)
        blob = dump(root)
    b.write(at, blob, b.types.get(part))
    ids = {}
    for rid, (t, target, out) in b.rels(part).items():
        deep = not out and re.search(r"/(charts|drawings)/", target)
        ids[rid] = b.relate(at, t, clone(b, target, old, new) if deep else target, out)
    if ids and any(k != v for k, v in ids.items()):
        root = xml(b.read(at))
        for e in root.iter():
            for k in ("id", "embed", "link") if isinstance(e.tag, str) else ():
                if e.get(f"{{{R}}}{k}") in ids:
                    e.set(f"{{{R}}}{k}", ids[e.get(f"{{{R}}}{k}")])
        b.write(at, dump(root), b.types.get(part))
    return at


__all__ = ["Cell", "lines"]
