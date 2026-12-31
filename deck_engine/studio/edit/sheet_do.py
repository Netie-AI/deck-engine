"""The steps of the workbook editor. Each one changes the parts it is about on a copy of the parsed version (sheet_book), marks what hangs on
it (sheet_calc) and says in one line what it did. DO names them; what a person clicks and what a model answers are the same steps."""
from __future__ import annotations

import datetime as dt
import math
import re
from html import escape

from lxml import etree

from . import EditError
from .sheet_book import MAX_C, MAX_R, R, Book, Cell, Err, addr, area, col, dump, place, q, ref_of, totext
from .sheet_calc import Broken, Engine, Formula, format_for, tables, tree
from .sheet_formula import moved, split, stored
from .sheet_fun import order_key, wild
from .sheet_show import editable, is_date, plain, serial, show, typed

DO: dict = {}
MANY = 200_000                                             # cells one step may write
A1 = tuple[int, int, int, int]
_CM = re.compile(rb' cm="(\d+)"')


def do(name: str):
    def wrap(f):
        DO[name] = f
        return f
    return wrap


def make(b: Book, s: int, v, f: str | None = None, fa: dict | None = None, cm: str | None = None) -> Cell:
    """A cell as it stands in the file."""
    x = None
    at = b'"' + (b' s="%d"' % s if s else b"")
    if f is None and (v is None):
        return Cell(at[1:] + b"/>", s, None)
    if isinstance(v, bool):
        t, body = b' t="b"', b"1" if v else b"0"
    elif isinstance(v, (int, float)):
        t, body = b"", (repr(v) if isinstance(v, int) or not v.is_integer() or abs(v) > 1e15 else str(int(v))).replace("e", "E").encode()
    elif isinstance(v, Err):
        t, body = b' t="e"', v.code.encode()
    elif v is None:
        t, body = b"", None
    elif f is None:
        x = b.strings.put(str(v)[:32767])
        t, body = b' t="s"', str(x).encode()
    else:
        t, body = b' t="str"', totext(str(v)[:32767])
    fx = b""
    if f is not None:
        fx = b"<f" + b"".join(b' %s="%s"' % (k.encode(), escape(str(w)).encode()) for k, w in (fa or {}).items())
        fx += b">" + totext(f) + b"</f>" if f else b"/>"
    rest = at[1:] + t + (b' cm="%s"' % cm.encode() if cm else b"") + b">" + fx + (b"<v>" + body + b"</v>" if body is not None else b"") + b"</c>"
    return Cell(rest, s, v, f, fa, x)


class Work:
    """One step on a copy of a version."""

    def __init__(self, b: Book, e: Engine):
        self.b, self.e = b, e
        self.wild: list = []                               # what cannot be said by the engine step by step: read the formulas again
        self.changed = 0

    def sheet(self, s: dict, k: str = "sheet"):
        """(number, sheet) of a step; the name works too, a model likes names."""
        i = s.get(k, 0)
        i = self.b.index(i) if isinstance(i, str) and not i.isdigit() else int(i)
        if not 0 <= i < len(self.b.sheets):
            raise EditError("没有这一页 | There is no such sheet")
        sh = self.b.sheets[i]
        if sh.kind != "sheet":
            raise EditError("这一页是图表页，在这里不能改 | This tab is a chart sheet and cannot be changed here")
        return i, sh.load()

    # ---------- looks
    def base(self, sh, r: int, c: int) -> int:
        """The look an empty cell has: of its row, else of its column."""
        row = sh.rows.get(r)
        if row and b"customFormat" in row.attrs:
            return int(row.at().get("s") or 0)
        return next((s for a, z, s in self.cols(sh) if a <= c <= z), 0)

    @staticmethod
    def cols(sh) -> list[tuple[int, int, int]]:
        k = sh.memo.get("cols")
        if k is None or k[0] is not sh.head:
            e = sh.root().find(q("cols"))
            k = sh.memo["cols"] = (sh.head, [(int(x.get("min")), int(x.get("max")), int(x.get("style") or 0)) for x in (e if e is not None else [])])
        return k[1]

    def style(self, sh, r: int, c: int) -> int:
        x = sh.cell(r, c)
        return x.s if x else self.base(sh, r, c)

    # ---------- content
    def guard(self, i: int, sh, a: A1 | None = None):
        """A sheet with protection keeps its locked cells, as in Excel."""
        e = sh.root().find(q("sheetProtection"))
        if e is None or e.get("sheet") not in ("1", "true"):
            return
        if a and (a[2] - a[0] + 1) * (a[3] - a[1] + 1) <= 20000 and all(self.b.styles.look(self.style(sh, r, c)).get("open") for r in range(a[0], a[2] + 1) for c in range(a[1], a[3] + 1)):
            return
        raise EditError("这一页有保护，锁住的格子不能改。请先在 Excel 里取消保护 | This sheet is protected and its locked cells cannot be changed. Take the protection off in Excel first")

    def put(self, i: int, sh, new: dict[tuple[int, int], tuple]):
        """{(row, col): (value, formula or None, look or None)}. Only here the content of cells changes."""
        if len(new) > MANY:
            raise EditError(f"一次最多改 {MANY:,} 个格子 | One step can change {MANY:,} cells at most")
        for si, r1, c1, r2, c2, k in self.e.spill:
            if si == i:
                hit = [(r, c) for r, c in new if r1 <= r <= r2 and c1 <= c <= c2]
                if hit and (k[1], k[2]) not in new:
                    raise EditError(f"{addr(*hit[0])} 是 {addr(k[1], k[2])} 的公式铺出来的，请改那一格 | {addr(*hit[0])} is filled by the formula in {addr(k[1], k[2])}: change that cell")
        by: dict[int, dict] = {}
        touched, late = [], []
        for (r, c), (v, f, s) in new.items():
            old = sh.cell(r, c)
            if old and old.fa and old.fa.get("t") == "shared" and old.f:
                self.unshare(i, sh, old.fa["si"], (r, c))
            if old and old.fa and old.fa.get("t") == "array" and (k := (i, r, c)) in self.e.forms and (g := self.e.forms[k].area):
                late += [(y, z) for y in range(g[0], g[2] + 1) for z in range(g[1], g[3] + 1) if (y, z) not in new]
            s = (old.s if old else self.base(sh, r, c)) if s is None else s
            fa = cm = None
            form = None
            if f is not None:
                v = None
                lifted, _ = self.e.typed(i, r, c, f)
                if lifted:
                    cm = self.dynamic()
                    fa = {"t": "array", "ref": addr(r, c)}
                    form = Formula(f, arr=True, area=(r, c, r, c), dyn=bool(cm))
                else:
                    form = Formula(f)
            cell = None if v is None and f is None and not s else make(self.b, s, v, f, fa, cm)
            by.setdefault(r, {})[c] = cell
            touched.append(((i, r, c), v, form))
        for r, c in late:
            old = sh.cell(r, c)
            by.setdefault(r, {})[c] = make(self.b, old.s, None) if old and old.s else None
            touched.append(((i, r, c), None, None))
        for r, cells in by.items():
            sh.put_cells(r, cells)
        for k, v, form in touched:
            self.e.assign(k, v, form)
        self.e.touch([k for k, _, _ in touched])
        self.heads(i, sh, new)
        self.changed += len(new)

    def unshare(self, i: int, sh, group: str | None = None, but=None):
        """Shared formulas written out in full (all of a sheet, or one group), because the cell they lean on goes away."""
        master = {}
        for r in sh.order():
            row = sh.rows[r]
            if row.body is not None and b"shared" not in row.body:
                continue
            new = {}
            for c, x in sh.cells(r).items():
                if x.fa and x.fa.get("t") == "shared" and (group is None or x.fa.get("si") == group):
                    if x.f:
                        master[x.fa["si"]] = (x.f, r, c)
                    if (r, c) != but and (m := master.get(x.fa["si"])):
                        new[c] = make(self.b, x.s, x.v, moved(m[0], r - m[1], c - m[2]))
            if new:
                sh.put_cells(r, new)

    def dynamic(self) -> str | None:
        """The mark that tells Excel a formula may fill the cells below it (metadata.xml)."""
        if "cm" in self.b.memo:
            return self.b.memo["cm"]
        rel = next((t for ty, t, _ in self.b.rels(self.b.main).values() if ty.endswith("/sheetMetadata")), None)
        got = None
        if rel is None:
            part = self.b.main.rsplit("/", 1)[0] + "/metadata.xml"
            self.b.write(part, META, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheetMetadata+xml")
            self.b.relate(self.b.main, "sheetMetadata", part)
            got = "1"
        else:
            root = self.b.xml(rel)
            kinds = [e.get("name") for e in root.iter(q("metadataType"))]
            box = root.find(q("cellMetadata"))
            if "XLDAPR" in kinds and box is not None:
                t = str(kinds.index("XLDAPR") + 1)
                got = next((str(n + 1) for n, bk in enumerate(box) if len(bk) and bk[0].get("t") == t), None)
        self.b.memo["cm"] = got
        return got

    def heads(self, i: int, sh, new):
        """The head of an Excel table and the names of its columns have to be the same, or Excel repairs the file."""
        for t in tables(self.b):
            if t["si"] != i or not t["head"] or not any(r == t["r1"] and t["c1"] <= c <= t["c2"] for r, c in new):
                continue
            root, seen, other = self.b.xml(t["part"]), set(), {}
            for j, e in enumerate(root.find(q("tableColumns"))):
                c = t["c1"] + j
                x = sh.cell(t["r1"], c)
                want = plain(x.v) if x and isinstance(x.v, (int, float)) and not isinstance(x.v, bool) else str(x.v) if x and x.v is not None else f"列{j + 1}"
                name, n = want, 2
                while name.lower() in seen:
                    name, n = f"{want}{n}", n + 1
                seen.add(name.lower())
                if x is None or x.v != name:
                    sh.put_cells(t["r1"], {c: make(self.b, self.style(sh, t["r1"], c), name)})
                    self.e.assign((i, t["r1"], c), name)
                if t["cols"][j].lower() != name.lower():
                    other[t["cols"][j].lower()] = name
                e.set("name", name.replace("\n", "_x000a_"))
            self.b.write(t["part"], dump(root))
            self.b.memo.pop("tables", None)
            self.wild.append(i)
            if other:
                self.columns(t["name"], other)

    def columns(self, table: str, other: dict[str, str]):
        """Formulas that name a column of a table follow its new name, as in Excel."""
        from .sheet_formula import tokens
        from .sheet_shift import formulas

        def fn(f, s):
            if table.lower() + "[" not in f.lower():
                return f
            return "".join(re.sub(r"\[([^\[\]#@]+)\]", lambda m: "[" + re.sub(r"([\[\]#'])", r"'\1", other.get(m[1].lower(), m[1])) + "]", t)
                           if k == "tab" and t.lower().startswith(table.lower() + "[") else t for k, t in tokens(f))
        formulas(self, fn)

    def looks(self, sh, a: A1, fn):
        """fn(look, row, col) -> the new look, for every cell of the area. Whole columns and rows get it as their own look."""
        r1, c1, r2, c2 = a
        last = sh.size()
        if r1 == 1 and r2 >= MAX_R:
            root = sh.fresh()
            for c in range(c1, min(c2, max(last[1], c1 + 200)) + 1 if c2 >= MAX_C else c2 + 1):
                k = col_of(root, c)
                k.set("style", str(fn(int(k.get("style") or 0), 0, c)))
            sh.edit(root)
            r2 = last[0]
        elif c1 == 1 and c2 >= MAX_C:
            if r2 - r1 > 20000:
                raise EditError("行太多了，请选列 | Too many rows: choose columns")
            for r in range(r1, r2 + 1):
                at = sh.rows[r].at() if r in sh.rows else {}
                sh.put_row(r, {**at, "s": fn(int(at.get("s") or 0), r, 0), "customFormat": "1"})
            c2 = last[1]
        elif (r2 - r1 + 1) * (c2 - c1 + 1) > MANY:
            raise EditError("选的格子太多了，请选整列或整行 | Too many cells: choose whole columns or rows")
        whole = a[2] >= MAX_R or a[3] >= MAX_C
        n = 0
        for r in range(r1, r2 + 1) if not whole or a[3] >= MAX_C else [r for r in sh.order() if r1 <= r <= r2]:
            have, new = sh.cells(r), {}
            for c in range(c1, c2 + 1):
                x = have.get(c)
                if x is None and whole:
                    continue
                s = fn(x.s if x else self.base(sh, r, c), r, c)
                if x is None:
                    new[c] = make(self.b, s, None)
                elif s != x.s:
                    new[c] = restyle(x, s)
            if new:
                sh.put_cells(r, new)
                n += len(new)
        self.changed += n

    def calc(self, sh_changed=True) -> None:
        """Everything that hangs on the change gets its value, in the file too."""
        if self.wild:
            soil, pend = {k for k in self.wild if isinstance(k, tuple)}, self.e.dirty
            self.flush()
            self.e = Engine(self.b)
            for (si, c), rows in pend.items():
                soil |= {(si, r, c) for r in rows}
            old = {k for k in soil if k in self.e.forms}
            for k in old:
                self.e.soil(k)
            self.e._spread_dirty(old)
            self.wild = []
        self.e.settle()
        self.flush()

    def flush(self):
        by: dict = {}
        for (si, r, c), v in self.e.new.items():
            by.setdefault((si, r), {})[c] = v
        for (si, r, c) in self.e.unsure:
            by.setdefault((si, r), {}).setdefault(c, None)
        for (si, r), vals in by.items():
            sh = self.b.sheets[si].load()
            have, new = sh.cells(r), {}
            for c, v in vals.items():
                x, k = have.get(c), (si, r, c)
                if x is None:
                    if v is not None:
                        new[c] = make(self.b, self.base(sh, r, c), v)
                    continue
                if x.f is None:
                    if k not in self.e.unsure and x.v != v or type(x.v) is not type(v) and k not in self.e.unsure:
                        new[c] = make(self.b, x.s, v) if v is not None or x.s else None
                    continue
                fa = {a: w for a, w in (x.fa or {}).items() if a != "ca"}
                form = self.e.forms.get(k)
                if form and form.area:
                    fa["ref"] = ref_of(form.area)
                if k in self.e.unsure:
                    v = x.v
                    fa["ca"] = "1"
                elif form and form.volatile:
                    fa["ca"] = "1"
                if x.v == v and type(x.v) is type(v) and fa == (x.fa or {}):
                    continue
                cm = _CM.search(x.rest)
                new[c] = make(self.b, x.s, v, x.f, fa or None, cm[1].decode() if cm else None)
            if new:
                sh.put_cells(r, new)
        self.e.flushed()

    def finish(self) -> bytes:
        self.calc()
        chain = next((t for ty, t, _ in self.b.rels(self.b.main).values() if ty.endswith("/calcChain")), None)
        if chain:                                          # Excel makes it again; one that names a cell without a formula is a damaged file
            self.b.unrelate(self.b.main, lambda ty, t, o: ty.endswith("/calcChain"))
            self.b.drop(chain)
        if self.e.forms:
            wb = self.b.workbook()
            e = wb.find(q("calcPr"))
            if e is None or e.get("fullCalcOnLoad") != "1":
                if e is None:
                    e = etree.Element(q("calcPr"))
                    after = [k for k in ("definedNames", "externalReferences", "functionGroups", "sheets") if wb.find(q(k)) is not None][0]
                    wb.find(q(after)).addnext(e)
                e.set("fullCalcOnLoad", "1")
                self.b.put_workbook(wb)
        return self.b.save()


META = (b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<metadata xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        b'xmlns:xda="http://schemas.microsoft.com/office/spreadsheetml/2017/dynamicarray"><metadataTypes count="1"><metadataType name="XLDAPR" minSupportedVersion="120000" '
        b'copy="1" pasteAll="1" pasteValues="1" merge="1" splitFirst="1" rowColShift="1" clearFormats="1" clearComments="1" assign="1" coerce="1" cellMeta="1"/></metadataTypes>'
        b'<futureMetadata name="XLDAPR" count="1"><bk><extLst><ext uri="{bdbb8cdc-fa1e-496e-a857-3c3f30c029c3}"><xda:dynamicArrayProperties fDynamic="1" fCollapsed="0"/></ext></extLst></bk>'
        b'</futureMetadata><cellMetadata count="1"><bk><rc t="1" v="0"/></bk></cellMetadata></metadata>')


def restyle(x: Cell, s: int) -> Cell:
    """The same cell with another look: everything else in it stays as it was written."""
    rest = re.sub(rb'^([^>]*?) s="\d+"', rb"\1", x.rest)
    return Cell((b' s="%d"' % s if s else b"") + rest, s, x.v, x.f, x.fa, x.x)


def col_of(root, c: int):
    """The <col> of one column, cut out of a longer run when it has to be."""
    box = place(root, "cols")
    for e in list(box):
        a, z = int(e.get("min")), int(e.get("max"))
        if a <= c <= z:
            if a == z:
                return e
            for lo, hi in ((c + 1, z), (c, c)):
                if lo <= hi:
                    k = etree.Element(q("col"), dict(e.attrib))
                    k.set("min", str(lo))
                    k.set("max", str(hi))
                    e.addnext(k)
                    if hi == c:
                        got = k
            if a < c:
                e.set("max", str(c - 1))
            else:
                box.remove(e)
            return got
    fmt = root.find(q("sheetFormatPr"))
    k = etree.Element(q("col"), min=str(c), max=str(c), width=(fmt.get("defaultColWidth") if fmt is not None else None) or "9.140625")
    box.insert(next((i for i, e in enumerate(box) if int(e.get("min")) > c), len(box)), k)
    return k


def clip(sh, a: A1) -> A1:
    """Whole columns and rows as far as the sheet is used."""
    mr, mc = sh.size()
    return a[0], a[1], min(a[2], max(mr, a[0])) if a[2] >= MAX_R else a[2], min(a[3], max(mc, a[1])) if a[3] >= MAX_C else a[3]


def merges(sh) -> list[A1]:
    k = sh.memo.get("merges")
    if k is None or k[0] is not sh.tail:
        e = sh.root().find(q("mergeCells"))
        k = sh.memo["merges"] = (sh.tail, [area(x.get("ref")) for x in (e if e is not None else [])])
    return k[1]


def hits(a: A1, b: A1) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def reading(w: Work, i: int, sh, r: int, c: int, t: str):
    """What was typed into this cell: (value, formula, look)."""
    s = w.style(sh, r, c)
    code = w.b.styles.code(s)
    if t is None or t == "":
        return None, None, s
    if code == "@" and not t.startswith("="):
        return t.removeprefix("'"), None, s
    if t.startswith("=") and len(t) > 1:
        f = stored(t)
        f += ")" * max(0, bare(f).count("(") - bare(f).count(")"))
        try:
            tree(f)
        except Broken as e:
            raise EditError(f"这条公式没写完整：{t}（{str(e).replace('cannot read at', '看不懂的地方：')}） | This formula is not complete: {t} ({e})") from None
        except Exception:                                  # a function only Excel knows is no mistake
            pass

        def look(name, y, z):
            k = w.b.index(name) if name else i
            return w.b.styles.code(w.style(w.b.sheets[k].load(), y, z)) if 0 <= k < len(w.b.sheets) and w.b.sheets[k].kind == "sheet" else None
        if code == "General" and (n := format_for(f, look)):
            s = w.b.styles.xf(s, {"num": n})
        return None, f, s
    v, n = typed(t)
    if n and (code == "General" or (is_date(n) and not is_date(code))) and n != code:
        s = w.b.styles.xf(s, {"num": n})
    return v, None, s


def bare(f: str) -> str:
    return re.sub(r'"[^"]*"', "", f)


# ---------- content

@do("set")
def set_(w: Work, x: dict) -> str:
    """{at, cells: [[text]]} or {ref, text}: as if it was typed."""
    i, sh = w.sheet(x)
    if "text" in x:
        a = clip(sh, area(x["ref"]))
        grid = None
    else:
        r1, c1, *_ = area(x["at"])
        grid = x.get("cells") or [[]]
        a = (r1, c1, r1 + len(grid) - 1, c1 + max(len(g) for g in grid) - 1)
    if a[2] > MAX_R or a[3] > MAX_C:
        raise EditError("超出了表格的边 | That runs over the edge of the sheet")
    w.guard(i, sh, a)
    hide = {(r, c) for m in merges(sh) if hits(m, a) for r in range(m[0], m[2] + 1) for c in range(m[1], m[3] + 1)} - {m[:2] for m in merges(sh)}
    new = {}
    for r in range(a[0], a[2] + 1):
        for c in range(a[1], a[3] + 1):
            if (r, c) in hide:
                continue
            if grid is None:
                t = str(x["text"])
                if t.startswith("=") and (r, c) != a[:2]:
                    t = "=" + moved(stored(t), r - a[0], c - a[1])
            else:
                g = grid[r - a[0]]
                t = g[c - a[1]] if c - a[1] < len(g) else None
                if t is None:
                    continue
            new[(r, c)] = reading(w, i, sh, r, c, str(t))
    w.put(i, sh, new)
    for (r, c), (_, f, _) in new.items():
        if f is not None:
            w.e.ready(i, r, c, r, c)
            if w.e.unsure.get((i, r, c)) == "circular":
                raise EditError(f"{addr(r, c)} 的公式算到了自己（循环引用），没有写进去 | The formula in {addr(r, c)} refers to itself, so it was not written")
    loose(sh, a)
    one = next(iter(new.values()), None)
    if len(new) == 1:
        t = str(x["text"] if grid is None else grid[0][0])
        return f"{addr(a[0], a[1])} 改成 {t[:40]} | {addr(a[0], a[1])} is now {t[:40]}" if one[0] is not None or one[1] is not None else f"清空 {addr(a[0], a[1])} | Cleared {addr(a[0], a[1])}"
    return f"写了 {ref_of(a)}，{len(new)} 格 | Wrote {ref_of(a)}, {len(new)} cells"


def loose(sh, a: A1):
    """Rows whose height nobody set by hand grow with their text again."""
    for r in range(a[0], min(a[2], a[0] + 5000) + 1):
        row = sh.rows.get(r)
        if row and b"ht=" in row.attrs and b"customHeight" not in row.attrs:
            sh.put_row(r, {k: v for k, v in row.at().items() if k != "ht"})


@do("clear")
def clear(w: Work, x: dict) -> str:
    i, sh = w.sheet(x)
    a, what = area(x["ref"]), x.get("what") or "contents"
    w.guard(i, sh, clip(sh, a))
    if what in ("contents", "all"):
        b = clip(sh, a)
        w.put(i, sh, {(r, c): (None, None, None) for r in range(b[0], b[2] + 1) for c, k in sh.cells(r).items() if b[1] <= c <= b[3] and (k.v is not None or k.f is not None)})
    if what in ("formats", "all"):
        w.looks(sh, a, lambda s, r, c: 0)
    return f"清除 {x['ref']} 的{ {'contents': '内容', 'formats': '格式'}.get(what, '内容和格式')} | Cleared {what if what != 'all' else 'contents and formats'} of {x['ref']}"


LISTS = [list("一二三四五六日"), ["星期" + c for c in "一二三四五六日"], ["周" + c for c in "一二三四五六日"], [f"{c}月" for c in ("一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二")],
         ["第一季度", "第二季度", "第三季度", "第四季度"], list("甲乙丙丁戊己庚辛壬癸"), "Mon Tue Wed Thu Fri Sat Sun".split(), "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split(),
         "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), "January February March April May June July August September October November December".split(), "Q1 Q2 Q3 Q4".split()]


def series(vals: list, n: int, date: bool, copy: bool = False) -> list:
    """The next n values after vals, the way the fill handle goes on (n values before them: give the list turned round)."""
    k = len(vals)
    if copy or not k:
        return [vals[j % k] if k else None for j in range(n)]
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals):
        if k == 1:
            return [vals[0] + (j + 1 if date else 0) for j in range(n)]
        if date:
            from .sheet_show import day
            d = [day(v) for v in vals]
            m = {(b[0] - a[0]) * 12 + b[1] - a[1] for a, b in zip(d, d[1:], strict=False)}
            if len({e[2] for e in d}) == 1 and len(m) == 1 and 0 not in m:
                step = m.pop()
                y, mo, dd, _ = d[-1]
                return [min(serial(y, mo + step * (j + 1), 1) + dd - 1, serial(y, mo + step * (j + 1) + 1, 1) - 1) for j in range(n)]
        steps = {round(b - a, 10) for a, b in zip(vals, vals[1:], strict=False)}
        if len(steps) == 1:
            s = steps.pop()
            s = int(s) if s == int(s) else s
            return [float(f"{vals[-1] + s * (j + 1):.14g}") if isinstance(s, float) or isinstance(vals[-1], float) else vals[-1] + s * (j + 1) for j in range(n)]
        mx, my = (k - 1) / 2, sum(vals) / k
        g = sum((a - mx) * (v - my) for a, v in enumerate(vals)) / sum((a - mx) ** 2 for a in range(k))
        return [float(f"{my + g * (k + j - mx):.12g}") for j in range(n)]
    if all(isinstance(v, str) for v in vals):
        for lst in LISTS:
            low = [t.lower() for t in lst]
            if all(v.lower() in low for v in vals):
                at = [low.index(v.lower()) for v in vals]
                step = 1 if k == 1 else (at[1] - at[0]) % len(lst)
                if all((b - a) % len(lst) == step for a, b in zip(at, at[1:], strict=False)):
                    return [lst[(at[-1] + step * (j + 1)) % len(lst)] for j in range(n)]
        ends = [re.fullmatch(r"(.*?)(\d+)(\D*)", v, re.S) for v in vals]
        if all(ends) and len({(m[1], m[3]) for m in ends}) == 1 and len(ends[-1][2]) < 12:
            nums = [int(m[2]) for m in ends]
            step = 1 if k == 1 else nums[1] - nums[0]
            if all(b - a == step for a, b in zip(nums, nums[1:], strict=False)):
                m = ends[-1]
                return [f"{m[1]}{str(abs(nums[-1] + step * (j + 1))).zfill(len(m[2]) if m[2].startswith('0') else 0)}{m[3]}" for j in range(n)]
    return [vals[j % k] for j in range(n)]


@do("fill")
def fill(w: Work, x: dict) -> str:
    """{from, to}: the fill handle. to holds from."""
    i, sh = w.sheet(x)
    a, b = clip(sh, area(x["from"])), clip(sh, area(x["to"]))
    down = b[1] == a[1] and b[3] == a[3]
    if not down and not (b[0] == a[0] and b[2] == a[2]):
        raise EditError("只能往一个方向拖 | Drag in one direction only")
    if (b[2] - b[0] + 1) * (b[3] - b[1] + 1) > MANY:
        raise EditError("一次填得太多了 | That is too much to fill at once")
    w.guard(i, sh, b)
    after = b[2] > a[2] if down else b[3] > a[3]
    new = {}
    lo, hi = (a[0], a[2]) if down else (a[1], a[3])
    n = (b[2] - a[2] if after else a[0] - b[0]) if down else (b[3] - a[3] if after else a[1] - b[1])
    if n <= 0:
        raise EditError("没有要填的格子 | There is nothing to fill")
    for line in range(a[1], a[3] + 1) if down else range(a[0], a[2] + 1):
        src = [(p, line) if down else (line, p) for p in (range(lo, hi + 1) if after else range(hi, lo - 1, -1))]
        cells = [sh.cell(*p) for p in src]
        vals = [k.v if k else None for k in cells]
        plainly = [k is None or k.f is None for k in cells]
        date = all(k and isinstance(k.v, (int, float)) and is_date(w.b.styles.code(k.s)) for k in cells)
        nxt = series(vals, n, date, bool(x.get("copy")) or not all(plainly) or any(v is None for v in vals))
        if not after and len(vals) == 1 and date and not x.get("copy"):
            nxt = [vals[0] - j - 1 for j in range(n)]
        elif not after and len(vals) == 1 and not date and isinstance(vals[0], str) and (m := re.fullmatch(r"(.*?)(\d+)(\D*)", vals[0], re.S)):
            nxt = [f"{m[1]}{abs(int(m[2]) - j - 1)}{m[3]}" for j in range(n)]
        for j in range(n):
            k, (sr, sc) = cells[j % len(src)], src[j % len(src)]
            p = hi + 1 + j if after else lo - 1 - j
            r, c = (p, line) if down else (line, p)
            s = k.s if k else w.style(sh, sr, sc)
            if k and k.f is not None:
                f, dr, dc = text_of(w, i, sr, sc)
                new[(r, c)] = (None, moved(f, dr + r - sr, dc + c - sc), s)
            else:
                new[(r, c)] = (nxt[j], None, s)
    w.put(i, sh, new)
    return f"把 {x['from']} 填到 {x['to']} | Filled {x['from']} to {x['to']}"


def text_of(w: Work, i: int, r: int, c: int) -> tuple[str, int, int]:
    """(formula text, rows and columns it was copied) of a cell, shared or not."""
    f = w.e.forms.get((i, r, c))
    if f and f.text:
        return f.text, f.dr, f.dc
    x = w.b.sheets[i].cell(r, c)
    return (x.f if x and x.f else ""), 0, 0


def grid_to(a: A1, h: int, wd: int, to: A1) -> list[tuple[int, int]]:
    """Where a block goes: once, or as often as it fits in what is selected."""
    th, tw = to[2] - to[0] + 1, to[3] - to[1] + 1
    if (th, tw) == (1, 1) or th % h or tw % wd or th * tw > MANY:
        return [(to[0], to[1])]
    return [(to[0] + y, to[1] + z) for y in range(0, th, h) for z in range(0, tw, wd)]


@do("copy")
def copy(w: Work, x: dict) -> str:
    """{ref, to_sheet, to, what: all|values|formats|formulas, cut, turn}: a block inside the workbook, formulas with moved references."""
    i, sh = w.sheet(x)
    j, dst = w.sheet(x, "to_sheet") if "to_sheet" in x else (i, sh)
    a, to, what = clip(sh, area(x["ref"])), area(x["to"]), x.get("what") or "all"
    h, wd = a[2] - a[0] + 1, a[3] - a[1] + 1
    if h * wd > MANY:
        raise EditError("一次复制得太多了 | That is too much to copy at once")
    if to[2] >= MAX_R or to[3] >= MAX_C:
        to = (to[0], to[1], to[0], to[1])
    turn, cut = bool(x.get("turn")), bool(x.get("cut"))
    spots = [(to[0], to[1])] if cut else grid_to(a, wd if turn else h, h if turn else wd, to)
    end = (spots[-1][0] + (wd if turn else h) - 1, spots[-1][1] + (h if turn else wd) - 1)
    if end[0] > MAX_R or end[1] > MAX_C:
        raise EditError("超出了表格的边 | That runs over the edge of the sheet")
    w.guard(j, dst, (to[0], to[1], *end))
    block = {(r, c): (k, text_of(w, i, r, c) if k.f is not None else None) for r in range(a[0], a[2] + 1) for c, k in sh.cells(r).items() if a[1] <= c <= a[3]}
    old = [m for m in merges(sh) if a[0] <= m[0] and m[2] <= a[2] and a[1] <= m[1] and m[3] <= a[3]] if what == "all" and not turn else []
    if cut:
        w.guard(i, sh, a)
        follow(w, i, a, j, to[0] - a[0], to[1] - a[1])
        block = {(r, c): (k, text_of2(w, i, r, c) if k.f is not None else None) for r in range(a[0], a[2] + 1) for c, k in sh.cells(r).items() if a[1] <= c <= a[3]}
        w.put(i, sh, {p: (None, None, 0) for p in block})
        if old:
            set_merges(sh, drop=old)
    new = {}
    for y, z in spots:
        for r in range(a[0], a[2] + 1):
            for c in range(a[1], a[3] + 1):
                p = (y + c - a[1], z + r - a[0]) if turn else (y + r - a[0], z + c - a[1])
                k, f = block.get((r, c), (None, None))
                s = (k.s if k else 0 if cut else w.base(sh, r, c)) if what in ("all", "formats") else None
                if what == "formats":
                    o = dst.cell(*p)
                    new[p] = (o.v if o and o.f is None else None, moved(*text_of(w, j, *p)) if o and o.f is not None else None, s)
                elif k is None:
                    new[p] = (None, None, s)
                elif f and what != "values":
                    new[p] = (None, f[0] if cut else moved(f[0], f[1] + p[0] - r, f[2] + p[1] - c), s)
                else:
                    new[p] = (k.v, None, s)
    if len(new) > MANY:
        raise EditError("一次粘贴得太多了 | That is too much to paste at once")
    if what == "all":
        set_merges(dst, drop=[m for m in merges(dst) if any(hits(m, (y, z, y + h - 1, z + wd - 1)) for y, z in spots)],
                   add=[(m[0] - a[0] + y, m[1] - a[1] + z, m[2] - a[0] + y, m[3] - a[1] + z) for m in old for y, z in spots])
    w.put(j, dst, new)
    zh, en = ("移动", "Moved") if cut else ("复制", "Copied")
    extra = {"values": ("，只要值", ", values only"), "formats": ("，只要格式", ", formats only"), "formulas": ("，只要公式", ", formulas only")}.get(what, ("", ""))
    return f"{zh} {ref_of(a)} 到 {addr(to[0], to[1])}{extra[0]} | {en} {ref_of(a)} to {addr(to[0], to[1])}{extra[1]}"


def text_of2(w: Work, i, r, c):
    """After references were rewritten the text stands in the cell itself."""
    x = w.b.sheets[i].cell(r, c)
    return x.f, 0, 0


def follow(w: Work, i: int, a: A1, j: int, dr: int, dc: int):
    """A block is moved: every formula that points into it points to the new place."""
    from .sheet_formula import each, parse, r_pre, text
    src, dst = w.b.sheets[i].name, w.b.sheets[j].name
    for n, s in enumerate(w.b.sheets):
        if s.kind != "sheet":
            continue
        s.load()
        w.unshare(n, s)

        def fn(name, r, home=s.name, n=n):
            if (name or home).lower() != src.lower():
                return None
            e = parse(r)
            if any(p[0][1] is None or p[1][1] is None for p in e):
                return None
            rs, cs = [p[1][1] for p in e], [p[0][1] for p in e]
            if not (a[0] <= min(rs) and max(rs) <= a[2] and a[1] <= min(cs) and max(cs) <= a[3]):
                inside = n == i and a[0] <= here[0] <= a[2] and a[1] <= here[1] <= a[3]
                return r_pre(src) + r if inside and i != j and name is None else None
            e = [((ac, c + dc), (ar, y + dr)) for (ac, c), (ar, y) in e]
            inside = n == i and a[0] <= here[0] <= a[2] and a[1] <= here[1] <= a[3]
            stands = dst if inside else home
            return (r_pre(dst) if name or stands.lower() != dst.lower() else "") + text(e)
        for r in s.order():
            row = s.rows[r]
            if row.body is not None and b"<f" not in row.body:
                continue
            new = {}
            for c, x in s.cells(r).items():
                if x.f:
                    here = (r, c)
                    f = each(x.f, fn)
                    if f != x.f:
                        new[c] = make(w.b, x.s, x.v, f, x.fa, _cm(x))
                        w.wild.append((n, r, c))
            if new:
                s.put_cells(r, new)
    w.flush()
    pend = w.e.dirty
    w.e = Engine(w.b)
    for (si, c), rows in pend.items():
        for r in rows:
            if (si, r, c) in w.e.forms:
                w.e.soil((si, r, c))


def _cm(x: Cell) -> str | None:
    m = _CM.search(x.rest)
    return m[1].decode() if m else None


@do("paste")
def paste(w: Work, x: dict) -> str:
    """{to, cells: [[{t, s, rs, cs} or text]]}: from another program. s is a look as in format."""
    i, sh = w.sheet(x)
    grid, to = x.get("cells") or [], area(x["to"])
    if not grid or not any(grid):
        raise EditError("剪贴板里没有能粘贴的内容 | There is nothing on the clipboard to paste")
    if to[2] >= MAX_R or to[3] >= MAX_C:
        to = (to[0], to[1], to[0], to[1])
    h, wd = len(grid), max(len(g) for g in grid)
    spots = grid_to(to, h, wd, to)
    end = (spots[-1][0] + h - 1, spots[-1][1] + wd - 1)
    if end[0] > MAX_R or end[1] > MAX_C:
        raise EditError("超出了表格的边 | That runs over the edge of the sheet")
    w.guard(i, sh, (to[0], to[1], *end))
    new, join = {}, []
    looks: dict = {}
    for y, z in spots:
        set_merges(sh, drop=[m for m in merges(sh) if hits(m, (y, z, y + h - 1, z + wd - 1))])
        for r, g in enumerate(grid):
            for c, k in enumerate(g):
                if k is None:
                    continue
                k = k if isinstance(k, dict) else {"t": str(k)}
                p = (y + r, z + c)
                v, f, s = reading(w, i, sh, *p, str(k.get("t") or ""))
                if k.get("s"):
                    key = (s, repr(sorted(k["s"].items())))
                    if key not in looks:
                        try:
                            looks[key] = w.b.styles.xf(s, k["s"])
                        except EditError:                  # a colour or a line another program names its own way
                            looks[key] = s
                    s = looks[key]
                new[p] = (v, f, s)
                if (k.get("rs") or 1) > 1 or (k.get("cs") or 1) > 1:
                    join.append((p[0], p[1], p[0] + min(int(k.get("rs") or 1), h - r) - 1, p[1] + min(int(k.get("cs") or 1), wd - c) - 1))
    w.put(i, sh, new)
    if join:
        set_merges(sh, add=join)
    loose(sh, (to[0], to[1], *end))
    return f"粘贴到 {addr(to[0], to[1])}，{h} 行 {wd} 列 | Pasted at {addr(to[0], to[1])}, {h} rows and {wd} columns"


@do("replace")
def replace(w: Work, x: dict) -> str:
    """{find, with, all: every sheet, case, whole, ref}"""
    find, by, n = str(x.get("find") or ""), str(x.get("with") or ""), 0
    if not find:
        raise EditError("请写要找的内容 | Write what to look for")
    for i in range(len(w.b.sheets)) if x.get("all") else [w.sheet(x)[0]]:
        sh = w.b.sheets[i]
        if sh.kind != "sheet":
            continue
        sh.load()
        new = {}
        for r, c, t in found(w.b, sh, find, x.get("case"), x.get("whole"), area(x["ref"]) if x.get("ref") else None):
            k = sh.cell(r, c)
            f = k.f is not None
            if f and not k.f:
                f, dr, dc = text_of(w, i, r, c)
                t = "=" + moved(f, dr, dc)
            out = by if x.get("whole") else re.sub(pattern(find), lambda m: by, t, flags=0 if x.get("case") else re.I)
            if out == t:
                continue
            new[(r, c)] = reading(w, i, sh, r, c, out)
        if new:
            w.guard(i, sh, (min(r for r, _ in new), min(c for _, c in new), max(r for r, _ in new), max(c for _, c in new)))
            w.put(i, sh, new)
            n += len(new)
    if not n:
        raise EditError(f"没有找到 {find} | {find} was not found")
    return f"把 {find} 换成 {by}，{n} 处 | Replaced {find} by {by} in {n} cells"


def pattern(t: str) -> str:
    p = wild(t)
    return p.pattern[:-2].replace(".*", ".*?") if p else re.escape(t)


def found(b: Book, sh, find: str, case=False, whole=False, a: A1 | None = None):
    """(row, column, what the formula bar shows) of every cell that holds it; * and ? as in Excel."""
    p = re.compile(pattern(find) + (r"\Z" if whole else ""), (0 if case else re.I) | re.S)
    test = p.match if whole else p.search
    for r in sh.order():
        if a and not a[0] <= r <= a[2]:
            continue
        for c, k in sorted(sh.cells(r).items()):
            if (k.v is None and k.f is None) or (a and not a[1] <= c <= a[3]):
                continue
            t = "=" + k.f if k.f else editable(k.v, b.styles.code(k.s), b.d1904)
            if test(t) or (k.f is None and not isinstance(k.v, str) and test(show(k.v, b.styles.code(k.s), b.d1904)[0])):
                yield r, c, t


@do("autosum")
def autosum(w: Work, x: dict) -> str:
    """{ref}: in the first free row below the numbers that are selected, or for one empty cell the numbers above it (else left of it). kind: SUM, AVERAGE, COUNT, MAX, MIN."""
    i, sh = w.sheet(x)
    a, kind = clip(sh, area(x["ref"])), str(x.get("kind") or "SUM").upper()
    if kind not in ("SUM", "AVERAGE", "COUNT", "MAX", "MIN"):
        raise EditError("不认识这种合计 | This kind of total is not known")

    def number(r, c):
        k = sh.cell(r, c)
        return k is not None and isinstance(k.v, (int, float)) and not isinstance(k.v, bool)

    def filled(r, c):
        k = sh.cell(r, c)
        return k is not None and (k.v is not None or k.f is not None)
    new = {}
    if a[0] == a[2] and a[1] == a[3]:
        r, c = a[:2]
        top = r
        while top > 1 and number(top - 1, c):
            top -= 1
        left = c
        while left > 1 and number(r, left - 1):
            left -= 1
        if top < r:
            new[(r, c)] = f"{kind}({ref_of((top, c, r - 1, c))})"
        elif left < c:
            new[(r, c)] = f"{kind}({ref_of((r, left, r, c - 1))})"
        else:
            raise EditError("上面和左边都没有数字 | There are no numbers above or to the left")
    elif a[0] == a[2]:
        if filled(a[0], a[3]):
            a = (a[0], a[1], a[2], a[3] + 1)
            if filled(a[0], a[3]):
                raise EditError("右边那一格不是空的 | The cell to the right is not empty")
        new[(a[0], a[3])] = f"{kind}({ref_of((a[0], a[1], a[0], a[3] - 1))})"
    else:
        if any(filled(a[2], c) for c in range(a[1], a[3] + 1)):
            low = next(r for r in range(a[2] + 1, a[2] + MANY) if not any(filled(r, c) for c in range(a[1], a[3] + 1)))
            end = a[2]
        else:
            low, end = a[2], a[2] - 1
        for c in range(a[1], a[3] + 1):
            if any(number(r, c) for r in range(a[0], end + 1)):
                new[(low, c)] = f"{kind}({ref_of((a[0], c, end, c))})"
        if not new:
            raise EditError("选中的格子里没有数字 | There are no numbers in the selection")
    w.guard(i, sh, (*min(new), *max(new)))
    w.put(i, sh, {p: reading(w, i, sh, *p, "=" + f) for p, f in new.items()})
    return f"在 {addr(*min(new))} 加了合计 | Added a total at {addr(*min(new))}"


@do("clean")
def clean(w: Work, x: dict) -> str:
    """{ref, how: [trim, number, date, half, upper, lower]}: text that should have been something else."""
    i, sh = w.sheet(x)
    a, how = clip(sh, area(x["ref"])), x.get("how") or ["trim", "number"]
    w.guard(i, sh, a)
    new = {}
    for r in range(a[0], a[2] + 1):
        for c, k in sh.cells(r).items():
            if not a[1] <= c <= a[3] or not isinstance(k.v, str) or k.f is not None:
                continue
            t = k.v
            if "half" in how:
                t = "".join(chr(ord(ch) - 0xFEE0) if 0xFF01 <= ord(ch) <= 0xFF5E else " " if ch == "\u3000" else ch for ch in t)
            if "trim" in how:
                t = re.sub(r"[ \u00a0\u3000]+", " ", re.sub(r"[\u200b\ufeff\x00-\x08]", "", t)).strip()
            t = t.upper() if "upper" in how else t.lower() if "lower" in how else t
            v, s = t, k.s
            n, code = typed(t)
            if isinstance(n, (int, float)) and not isinstance(n, bool) and (("date" in how) if code and is_date(code) else "number" in how) and not re.match(r"0\d", t):
                v = n
                s = w.b.styles.xf(k.s, {"num": code or "General"}) if code or w.b.styles.code(k.s) == "@" else k.s
            if v != k.v or type(v) is not type(k.v):
                new[(r, c)] = (v if v != "" else None, None, s)
    if not new:
        raise EditError("这里没有要清理的 | There is nothing to clean here")
    w.put(i, sh, new)
    return f"清理了 {ref_of(a)}，{len(new)} 格 | Cleaned {ref_of(a)}, {len(new)} cells"


@do("dedupe")
def dedupe(w: Work, x: dict) -> str:
    """{ref, header, cols: [column letters]}: rows that say the same thing again go, what is below moves up inside the block."""
    i, sh = w.sheet(x)
    a = clip(sh, area(x["ref"]))
    first = a[0] + (1 if x.get("header", head_row(w, sh, a)) else 0)
    use = [area(c + "1")[1] for c in x.get("cols") or []] or range(a[1], a[3] + 1)
    seen, keep = set(), []
    for r in range(first, a[2] + 1):
        row = sh.cells(r)
        k = tuple(v.lower() if isinstance(v := row[c].v if c in row else None, str) else v for c in use)
        if k not in seen:
            seen.add(k)
            keep.append(r)
    n = a[2] - first + 1 - len(keep)
    if not n:
        raise EditError("没有重复的行 | There are no repeated rows")
    arrange(w, i, sh, (first, a[1], a[2], a[3]), keep)
    return f"去掉了 {n} 行重复的 | Took out {n} repeated rows"


def head_row(w: Work, sh, a: A1) -> bool:
    """Does the block start with a row of names: text above other things."""
    if a[2] <= a[0]:
        return False
    one, two = sh.cells(a[0]), sh.cells(a[0] + 1)
    cs = [c for c in range(a[1], a[3] + 1) if c in one and one[c].v is not None]
    if not cs or not all(isinstance(one[c].v, str) for c in cs):
        return False
    return any(c in two and not isinstance(two[c].v, str) and two[c].v is not None for c in cs) or any(one[c].s != two[c].s for c in cs if c in two)


def arrange(w: Work, i: int, sh, a: A1, order: list[int]):
    """The rows of a block in a new order; rows left out are empty at the end."""
    if any(hits(m, a) for m in merges(sh)):
        raise EditError("这里有合并的格子，不能排序或去重。请先取消合并 | There are merged cells here: unmerge them first")
    new = {}
    for n in range(a[2] - a[0] + 1):
        r, src = a[0] + n, order[n] if n < len(order) else None
        if src == r:
            continue
        have = sh.cells(src) if src else {}
        old = sh.cells(r)
        for c in range(a[1], a[3] + 1):
            k = have.get(c)
            if k is None:
                if c in old:
                    new[(r, c)] = (None, None, old[c].s if src is None else w.base(sh, src, c))
            elif k.f is not None:
                f, dr, dc = text_of(w, i, src, c)
                new[(r, c)] = (None, moved(f, dr + r - src, dc), k.s)
            else:
                new[(r, c)] = (k.v, None, k.s)
    w.put(i, sh, new)


@do("sort")
def sort(w: Work, x: dict) -> str:
    """{ref, keys: [{col, down}], header}"""
    i, sh = w.sheet(x)
    a = clip(sh, area(x["ref"]))
    if a[0] == a[2] and a[1] == a[3]:
        a = around(sh, a[0], a[1])
    w.guard(i, sh, a)
    keys = [(area(str(k["col"]) + "1")[1], bool(k.get("down"))) for k in x.get("keys") or []] or [(a[1], False)]
    if not all(a[1] <= c <= a[3] for c, _ in keys):
        raise EditError("排序的列不在选中的区域里 | The column to sort by is not in the selection")
    head = x.get("header")
    head = head_row(w, sh, a) if head is None else bool(head)
    first = a[0] + head
    w.e.ready(i, first, a[1], a[2], a[3])

    def val(r, c):
        k = sh.cell(r, c)
        v = w.e.new.get((i, r, c), k.v if k else None)
        return None if v == "" else v

    def rank(r, c):
        o = order_key(val(r, c))
        return (o[0], o[1].encode("gb18030", "replace")) if o[0] == 1 else o
    rows = list(range(first, a[2] + 1))
    for c, down in reversed(keys):
        full, empty = [r for r in rows if val(r, c) is not None], [r for r in rows if val(r, c) is None]
        rows = sorted(full, key=lambda r, c=c: rank(r, c), reverse=down) + empty
    arrange(w, i, sh, (first, a[1], a[2], a[3]), rows)
    c, down = keys[0]
    return f"{ref_of(a)} 按 {col(c)} 列{'从大到小' if down else '从小到大'}排序 | Sorted {ref_of(a)} by column {col(c)}, {'largest first' if down else 'smallest first'}"


def around(sh, r: int, c: int) -> A1:
    """The block of filled cells around one cell (Ctrl+A)."""
    def full(y, z):
        k = sh.cell(y, z)
        return k is not None and (k.v is not None or k.f is not None)
    r1, c1, r2, c2 = r, c, r, c
    mr, mc = sh.size()
    for _ in range(200):
        was = (r1, c1, r2, c2)
        while r2 < mr and any(full(r2 + 1, z) for z in range(max(c1 - 1, 1), min(c2 + 1, mc) + 1)):
            r2 += 1
        while r1 > 1 and any(full(r1 - 1, z) for z in range(max(c1 - 1, 1), min(c2 + 1, mc) + 1)):
            r1 -= 1
        rows = range(max(r1 - 1, 1), min(r2 + 1, r1 + 3000) + 1)
        while c2 < mc and any(full(y, c2 + 1) for y in rows):
            c2 += 1
        while c1 > 1 and any(full(y, c1 - 1) for y in rows):
            c1 -= 1
        if was == (r1, c1, r2, c2):
            break
    return r1, c1, r2, c2


# ---------- looks

NUMBERS = {"general": "General", "number": "#,##0.00", "int": "#,##0", "percent": "0%", "percent2": "0.00%", "money": '"¥"#,##0.00', "date": "yyyy/m/d", "longdate": 'yyyy"年"m"月"d"日"',
           "time": "h:mm", "text": "@", "sci": "0.00E+00"}


def decimals(code: str, d: int, v) -> str:
    """One decimal more or less."""
    if code == "General":
        n = len(plain(v).partition(".")[2]) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0
        n = max(0, min(n + d, 12))
        return "0" + ("." + "0" * n if n else "")
    if is_date(code) or code == "@":
        return code
    out = []
    for part in code.split(";"):
        m = re.search(r"[0#?](\.([0#?]+))?(?=[^0#?,.]*$)", re.sub(r'"[^"]*"', lambda k: "\0" * len(k[0]), part))
        if m:
            n = max(0, min(len(m[2] or "") + d, 12))
            part = part[:m.start() + 1] + ("." + "0" * n if n else "") + part[m.end():]
        out.append(part)
    return ";".join(out)


@do("format")
def format_(w: Work, x: dict) -> str:
    """{ref, set: {b i u strike color fill font size num h v wrap indent border border_color}, more: 1 or -1 decimals}. border: all, outer, none,
    top, bottom, left, right or {side: line}. num: a name of NUMBERS or an Excel format."""
    i, sh = w.sheet(x)
    p = dict(x.get("set") or {})
    refs = [area(t) for t in str(x["ref"]).split(",")]
    w.guard(i, sh)
    if p.get("num"):
        p["num"] = NUMBERS.get(str(p["num"]).lower(), p["num"])
    bo = p.pop("border", None)
    line = p.pop("line", None) or "thin"
    for a in refs:
        if x.get("more"):
            st = w.b.styles

            def fn(s, r, c):
                k = sh.cell(r, c) if r and c else None
                n = decimals(st.code(s), int(x["more"]), w.e.new.get((i, r, c), k.v) if k else None)
                return s if n == st.code(s) else st.xf(s, {"num": n})
            w.looks(sh, a, fn)
        if p or bo is not None:
            if isinstance(bo, str) and bo not in ("all", "outer", "none", "top", "bottom", "left", "right"):
                raise EditError(f"没有这种边框：{bo} | There is no such border: {bo}")
            known: dict = {}

            def fn(s, r, c, a=a):
                q_ = dict(p)
                if isinstance(bo, dict):
                    q_["border"] = bo
                elif bo == "none":
                    q_["border"] = dict.fromkeys(("left", "right", "top", "bottom"))
                elif bo == "all":
                    q_["border"] = dict.fromkeys(("left", "right", "top", "bottom"), line)
                elif bo:
                    edge = {"top": r == a[0], "bottom": r == a[2], "left": c == a[1], "right": c == a[3]}
                    q_["border"] = {k: line for k, on in edge.items() if on and bo in ("outer", k)} or None
                    if q_["border"] is None:
                        del q_["border"]
                k = (s, repr(q_))
                if k not in known:
                    known[k] = w.b.styles.xf(s, q_) if q_ else s
                return known[k]
            w.looks(sh, a, fn)
            if ("wrap" in p or "size" in p or "font" in p) and a[2] < MAX_R:
                loose(sh, a)
    return f"{x['ref']} 改了格式 | Changed the look of {x['ref']}"


@do("size")
def size(w: Work, x: dict) -> str:
    """{what: row|col, from, to, px or null (fit)} or hide: true|false"""
    i, sh = w.sheet(x)
    a, z, rows = int(x["from"]), int(x.get("to") or x["from"]), x.get("what") == "row"
    if not 1 <= a <= z <= (MAX_R if rows else MAX_C) or z - a > 20000:
        raise EditError("行列的范围不对 | These rows or columns are not right")
    w.guard(i, sh)
    name = f"{a}:{z}" if rows else f"{col(a)}:{col(z)}"
    if rows:
        for r in range(a, z + 1):
            at = sh.rows[r].at() if r in sh.rows else {}
            if "hide" in x:
                at.pop("hidden", None)
                if x["hide"]:
                    at["hidden"] = "1"
            elif x.get("px") is None:
                at.pop("ht", None)
                at.pop("customHeight", None)
            else:
                at.update(ht=f"{min(max(float(x['px']) * .75, 0), 409):g}", customHeight="1")
            sh.put_row(r, at)
    else:
        root = sh.fresh()
        for c in range(a, z + 1):
            k = col_of(root, c)
            if "hide" in x:
                k.attrib.pop("hidden", None)
                if x["hide"]:
                    k.set("hidden", "1")
            else:
                px = x.get("px") or best_width(w, sh, c)
                k.set("width", f"{min(math.floor(px / 7 * 256) / 256, 255):.10g}")
                k.set("customWidth", "1")
        sh.edit(root)
    if "hide" in x:
        w.e.hidden.pop(i, None)
        subtotals(w, i)
        return f"{'隐藏' if x['hide'] else '显示'} {name} | {'Hid' if x['hide'] else 'Showed'} {name}"
    return f"{name} 的{'行高' if rows else '列宽'}改了 | Changed the {'height' if rows else 'width'} of {name}"


def subtotals(w: Work, i: int):
    """What only counts the rows that are seen has to be worked out again."""
    ks = [k for k, f in w.e.forms.items() if f.sub]
    for k in ks:
        w.e.soil(k)
    w.e.touch(ks)


def wide(t: str) -> float:
    """Width of a text in signs of the normal font; a Chinese sign takes two."""
    return sum(2 if ord(ch) > 0x2E7F else 1 for ch in t)


def best_width(w: Work, sh, c: int) -> int:
    most = 0
    for r in sh.order()[:20000]:
        k = sh.cells(r).get(c)
        if k and k.v is not None and not any(m[0] <= r <= m[2] and m[1] <= c <= m[3] and m[3] > m[1] for m in merges(sh)):
            look = w.b.styles.look(k.s)
            t = show(k.v, look.get("nf", "General"), w.b.d1904)[0]
            most = max(most, max(wide(p) for p in t.split("\n")) * (look.get("fs", 11) / 11) * (1.08 if look.get("b") else 1))
    return int(min(max(most * 7 + 12, 24), 700)) if most else 64


def set_merges(sh, add=(), drop=()):
    if not add and not drop:
        return
    root = sh.fresh()
    box = place(root, "mergeCells")
    gone = set(drop)
    for e in list(box):
        if area(e.get("ref")) in gone:
            box.remove(e)
    for a in add:
        etree.SubElement(box, q("mergeCell"), ref=ref_of(a))
    if len(box):
        box.set("count", str(len(box)))
    else:
        root.remove(box)
    sh.edit(root)


@do("merge")
def merge(w: Work, x: dict) -> str:
    """{ref, off: true to take apart, across: each row by itself}"""
    i, sh = w.sheet(x)
    a = clip(sh, area(x["ref"]))
    w.guard(i, sh, a)
    old = [m for m in merges(sh) if hits(m, a)]
    if x.get("off"):
        if not old:
            raise EditError("这里没有合并的格子 | There are no merged cells here")
        set_merges(sh, drop=old)
        return f"取消合并 {ref_of(a)} | Unmerged {ref_of(a)}"
    if a[0] == a[2] and a[1] == a[3]:
        raise EditError("请选两个以上的格子 | Choose two cells or more")
    if any(t["si"] == i and hits((t["r1"], t["c1"], t["r2"], t["c2"]), a) for t in tables(w.b)):
        raise EditError("Excel 的表格里不能合并格子 | Cells inside an Excel table cannot be merged")
    blocks = [(r, a[1], r, a[3]) for r in range(a[0], a[2] + 1)] if x.get("across") else [a]
    new = {}
    for m in blocks:
        cells = [(r, c, k) for r in range(m[0], m[2] + 1) for c, k in sorted(sh.cells(r).items()) if m[1] <= c <= m[3] and (k.v is not None or k.f is not None)]
        if cells and cells[0][:2] != m[:2]:
            r, c, k = cells[0]
            new[m[:2]] = (k.v if k.f is None else None, moved(*text_of(w, i, r, c)) if k.f is not None else None, k.s)
        new.update({(r, c): (None, None, None) for r, c, _ in cells if (r, c) != m[:2]})
    w.put(i, sh, new)
    set_merges(sh, add=blocks, drop=old)
    if x.get("center", True):
        for m in blocks:
            w.looks(sh, (m[0], m[1], m[0], m[1]), lambda s, r, c: w.b.styles.xf(s, {"h": "center", "v": "center"}))
    return f"合并 {ref_of(a)} | Merged {ref_of(a)}"


@do("freeze")
def freeze(w: Work, x: dict) -> str:
    """{at: "B3"}: rows above and columns left of this cell stay. null: nothing stays."""
    i, sh = w.sheet(x)
    root = sh.fresh()
    view = place(root, "sheetViews")
    v = view.find(q("sheetView"))
    if v is None:
        v = etree.SubElement(view, q("sheetView"), workbookViewId="0")
    for k in [*v.findall(q("pane")), *v.findall(q("selection"))]:
        v.remove(k)
    r, c = area(x["at"])[:2] if x.get("at") else (1, 1)
    if (r, c) != (1, 1):
        p = etree.Element(q("pane"))
        if c > 1:
            p.set("xSplit", str(c - 1))
        if r > 1:
            p.set("ySplit", str(r - 1))
        pane = "bottomRight" if r > 1 and c > 1 else "bottomLeft" if r > 1 else "topRight"
        for k, t in (("topLeftCell", addr(r, c)), ("activePane", pane), ("state", "frozen")):
            p.set(k, t)
        v.insert(0, p)
        p.addnext(etree.Element(q("selection"), pane=pane))
    sh.edit(root)
    return f"冻结到 {x['at']} | Froze up to {x['at']}" if (r, c) != (1, 1) else "取消冻结 | Unfroze"


# ---------- filter

def filter_place(w: Work, i: int, sh, c: int | None = None, r: int | None = None):
    """(the autoFilter element, its area, save) of the sheet, or of the Excel table a cell is in."""
    for t in tables(w.b):
        if t["si"] == i and (c is None or t["c1"] <= c <= t["c2"]) and (r is None or t["r1"] <= r <= t["r2"]):
            root = w.b.xml(t["part"])
            e = root.find(q("autoFilter"))
            if e is not None:
                return e, area(e.get("ref")), lambda root=root, t=t: w.b.write(t["part"], dump(root))
    root = sh.fresh()
    e = root.find(q("autoFilter"))
    if e is None:
        return None, None, None
    return e, area(e.get("ref")), lambda: sh.edit(root)


def filter_name(w: Work, i: int, ref: str | None):
    from .sheet_formula import quote
    wb = w.b.workbook()
    box = wb.find(q("definedNames"))
    for e in list(box) if box is not None else []:
        if e.get("name") == "_xlnm._FilterDatabase" and e.get("localSheetId") == str(i):
            box.remove(e)
    if ref:
        if box is None:
            box = etree.Element(q("definedNames"))
            wb.find(q("externalReferences") if wb.find(q("externalReferences")) is not None else q("sheets")).addnext(box)
        a = area(ref)
        e = etree.SubElement(box, q("definedName"), name="_xlnm._FilterDatabase", localSheetId=str(i), hidden="1")
        e.text = f"{quote(w.b.sheets[i].name)}!${col(a[1])}${a[0]}:${col(a[3])}${a[2]}"
    if box is not None and not len(box):
        wb.remove(box)
    w.b.put_workbook(wb)


def shown_text(w: Work, i: int, sh, r: int, c: int) -> str:
    k = sh.cell(r, c)
    if not k:
        return ""
    v = w.e.new.get((i, r, c), k.v)
    return show(v, w.b.styles.code(k.s), w.b.d1904)[0].strip()


@do("filter")
def filter_(w: Work, x: dict) -> str:
    """{on: ref} puts the arrows, {off: true} takes them away, {col, keep: [texts] or null, test: [op, value]} chooses rows."""
    i, sh = w.sheet(x)
    w.guard(i, sh)
    if x.get("off") or x.get("on"):
        e, a, save = filter_place(w, i, sh)
        root = sh.fresh()
        old = root.find(q("autoFilter"))
        if old is not None:
            a = area(old.get("ref"))
            root.remove(old)
            sh.edit(root)
            unhide(sh, a)
        if x.get("on"):
            a = clip(sh, area(x["on"]))
            if a[0] == a[2]:
                a = around(sh, a[0], a[1])
            if any(t["si"] == i and hits((t["r1"], t["c1"], t["r2"], t["c2"]), a) for t in tables(w.b)):
                raise EditError("这里已经是 Excel 的表格，自己带筛选 | This is an Excel table and has its own filter")
            root = sh.fresh()
            place(root, "autoFilter").set("ref", ref_of(a))
            sh.edit(root)
        elif old is None:
            raise EditError("这一页没有筛选 | This sheet has no filter")
        filter_name(w, i, ref_of(a) if x.get("on") else None)
        w.e.hidden.pop(i, None)
        subtotals(w, i)
        return f"{ref_of(a)} 可以筛选了 | {ref_of(a)} can be filtered" if x.get("on") else "取消筛选 | Took the filter off"
    c = area(str(x["col"]) + "1")[1]
    e, a, save = filter_place(w, i, sh, c, int(x["row"]) if x.get("row") else None)
    if e is None or not a[1] <= c <= a[3]:
        raise EditError("这一列没有筛选 | This column has no filter")
    for f in e.findall(q("filterColumn")):
        if f.get("colId") == str(c - a[1]):
            e.remove(f)
    keep, test = x.get("keep"), x.get("test")
    if keep is not None or test:
        f = etree.Element(q("filterColumn"), colId=str(c - a[1]))
        at = next((n for n, k in enumerate(e) if k.tag == q("filterColumn") and int(k.get("colId")) > c - a[1]), len(e.findall(q("filterColumn"))))
        e.insert(at, f)
        if test:
            k = etree.SubElement(f, q("customFilters"))
            op, v = test[0], str(test[1])
            names = {">": "greaterThan", ">=": "greaterThanOrEqual", "<": "lessThan", "<=": "lessThanOrEqual", "<>": "notEqual", "=": None, "has": None, "hasnot": "notEqual"}
            if op not in names:
                raise EditError("不认识这个条件 | This condition is not known")
            n = typed(v)[0]
            v = f"*{v}*" if op.startswith("has") else plain(n) if isinstance(n, (int, float)) and not isinstance(n, bool) else v
            etree.SubElement(k, q("customFilter"), **({"operator": names[op]} if names[op] else {}), val=v)
        else:
            k = etree.SubElement(f, q("filters"))
            if "" in keep:
                k.set("blank", "1")
            for t in keep:
                if t != "":
                    etree.SubElement(k, q("filter"), val=str(t))
    n = apply_filter(w, i, sh, e, a)
    save()
    w.e.hidden.pop(i, None)
    subtotals(w, i)
    return f"{col(c)} 列筛选，看得到 {n} 行 | Filtered column {col(c)}: {n} rows are seen" if keep is not None or test else f"{col(c)} 列不再筛选 | Column {col(c)} is not filtered any more"


def unhide(sh, a: A1):
    for r in [r for r in sh.order() if a[0] < r <= a[2] and b"hidden=" in sh.rows[r].attrs]:
        sh.put_row(r, {k: v for k, v in sh.rows[r].at().items() if k != "hidden"})


def apply_filter(w: Work, i: int, sh, e, a: A1) -> int:
    from .sheet_fun import crit
    tests = []
    for f in e.findall(q("filterColumn")):
        c = a[1] + int(f.get("colId"))
        fs, cu = f.find(q("filters")), f.find(q("customFilters"))
        if fs is not None and fs.find(q("dateGroupItem")) is None:
            want, blank = {k.get("val").lower() for k in fs if k.get("val")}, fs.get("blank") == "1"
            tests.append(lambda r, c=c, want=want, blank=blank: (t := shown_text(w, i, sh, r, c).lower()) in want or (blank and not t))
        elif cu is not None:
            ops = {"greaterThan": ">", "greaterThanOrEqual": ">=", "lessThan": "<", "lessThanOrEqual": "<=", "notEqual": "<>"}
            cs = [crit(ops.get(k.get("operator"), "=") + (k.get("val") or "")) for k in cu]
            join = all if cu.get("and") in ("1", "true") else any

            def ok(r, c=c, cs=cs, join=join):
                from .sheet_fun import key
                k = sh.cell(r, c)
                v = w.e.new.get((i, r, c), k.v if k else None)
                return join(key(v) == t[1] if isinstance(t, tuple) else t(v) for t in cs)
            tests.append(ok)
        else:                                              # by colour, top ten, by month: Excel knows, here the rows stay as they are
            hid = {r for r in sh.order() if b'hidden="1"' in sh.rows[r].attrs}
            tests.append(lambda r, hid=hid: r not in hid)
    n = 0
    states = {r: all(t(r) for t in tests) for r in range(a[0] + 1, a[2] + 1)}
    for r, on in states.items():
        n += on
        at = sh.rows[r].at() if r in sh.rows else {}
        if on == ("hidden" in at):
            at.pop("hidden", None)
            if not on:
                at["hidden"] = "1"
            sh.put_row(r, at)
    return n


# ---------- rules, lists, names

@do("rule")
def rule(w: Work, x: dict) -> str:
    """{ref, off: true} or {ref, kind: cell|formula|text|bar|scale|top|same, op, value, value2, formula, look: {b color fill}, colour, colours}"""
    i, sh = w.sheet(x)
    w.guard(i, sh)
    ref = x["ref"]
    a = area(ref.split(",")[0])
    root = sh.fresh()
    if x.get("off"):
        n = 0
        for e in root.findall(q("conditionalFormatting")):
            if any(hits(area(t), a) for t in (e.get("sqref") or "").split()):
                root.remove(e)
                n += 1
        if not n:
            raise EditError("这里没有颜色规则 | There are no colour rules here")
        sh.edit(root)
        return f"去掉 {ref} 的颜色规则 | Took the colour rules off {ref}"
    kind, prio = x.get("kind") or "formula", 1
    for e in root.iter(q("cfRule")):                       # the new rule comes first
        e.set("priority", str(int(e.get("priority") or 1) + 1))
    at = {"priority": str(prio)}
    k = etree.Element(q("cfRule"))
    if kind in ("cell", "formula", "text", "top", "same"):
        at["dxfId"] = str(w.b.styles.add_dxf(x.get("look") or {"color": "9C0006", "fill": "FFC7CE"}))
    first = addr(a[0], a[1])

    def say(v) -> str:
        v = str(v)
        if v.startswith("="):
            return stored(v)
        n = typed(v)[0]
        return plain(n) if isinstance(n, (int, float)) and not isinstance(n, bool) else '"' + v.replace('"', '""') + '"'
    if kind == "cell":
        ops = {">": "greaterThan", ">=": "greaterThanOrEqual", "<": "lessThan", "<=": "lessThanOrEqual", "=": "equal", "<>": "notEqual", "between": "between"}
        if x.get("op") not in ops:
            raise EditError("不认识这个条件 | This condition is not known")
        at.update(type="cellIs", operator=ops[x["op"]])
        etree.SubElement(k, q("formula")).text = say(x.get("value", ""))
        if x["op"] == "between":
            etree.SubElement(k, q("formula")).text = say(x.get("value2", ""))
    elif kind == "formula":
        f = stored(str(x.get("formula") or ""))
        try:
            tree(f)
        except Broken:
            raise EditError(f"这条公式没写完整：{x.get('formula')} | This formula is not complete: {x.get('formula')}") from None
        except Exception:
            pass
        at["type"] = "expression"
        etree.SubElement(k, q("formula")).text = f
    elif kind == "text":
        t = str(x.get("value") or "")
        if not t:
            raise EditError("请写要找的字 | Write the text to look for")
        at.update(type="containsText", operator="containsText", text=t)
        etree.SubElement(k, q("formula")).text = f'NOT(ISERROR(SEARCH("{t.replace(chr(34), chr(34) * 2)}",{first})))'
    elif kind == "top":
        at.update(type="top10", rank=str(min(max(int(x.get("value") or 10), 1), 1000)))
        if x.get("op") == "bottom":
            at["bottom"] = "1"
    elif kind == "same":
        at["type"] = "duplicateValues"
    elif kind in ("bar", "scale"):
        from .sheet_look import hexcolour
        at["type"] = "dataBar" if kind == "bar" else "colorScale"
        box = etree.SubElement(k, q(at["type"]))
        cs = [x.get("colour") or "638EC6"] if kind == "bar" else x.get("colours") or ["F8696B", "FFEB84", "63BE7B"]
        ends = [("min", None), ("max", None)] if kind == "bar" or len(cs) == 2 else [("min", None), ("percentile", "50"), ("max", None)]
        for t, v in ends:
            etree.SubElement(box, q("cfvo"), type=t, **({"val": v} if v else {}))
        for c in cs[:3]:
            etree.SubElement(box, q("color"), rgb="FF" + hexcolour(c))
    else:
        raise EditError("不认识这种规则 | This kind of rule is not known")
    for t in ("type", "dxfId", "priority", "operator", "text", "rank", "bottom"):
        if t in at:
            k.set(t, at[t])
    box = etree.Element(q("conditionalFormatting"), sqref=" ".join(ref_of(area(t)) for t in ref.split(",")))
    box.append(k)
    old = root.find(q("conditionalFormatting"))
    if old is not None:
        old.addprevious(box)
    else:
        spot = place(root, "conditionalFormatting")
        spot.getparent().replace(spot, box)
    sh.edit(root)
    return f"{ref} 加了颜色规则 | Added a colour rule to {ref}"


@do("list")
def list_(w: Work, x: dict) -> str:
    """{ref, values: [..] or from: "Sheet!A1:A9"} a list to choose from; {ref, off: true} takes it away."""
    i, sh = w.sheet(x)
    w.guard(i, sh)
    a = area(x["ref"])
    root = sh.fresh()
    box = root.find(q("dataValidations"))
    for e in list(box) if box is not None else []:
        left = [t for t in (e.get("sqref") or "").split() for t in minus(area(t), a)]
        if left:
            e.set("sqref", " ".join(ref_of(t) for t in left))
        else:
            box.remove(e)
    if not x.get("off"):
        vals = [str(v).strip() for v in x.get("values") or [] if str(v).strip()]
        f = stored(str(x["from"])) if x.get("from") else '"' + ",".join(v.replace('"', '""') for v in vals) + '"'
        if not x.get("from") and (not vals or any("," in v for v in vals) or len(f) > 257):
            raise EditError("请写几个选项，每个不能有逗号，加起来不超过 255 个字；更长的请放在一列里再引用 | Write some choices, without commas, 255 letters together; put a longer list into a column")
        box = place(root, "dataValidations")
        e = etree.SubElement(box, q("dataValidation"), type="list", allowBlank="1", showInputMessage="1", showErrorMessage="1", sqref=ref_of(a))
        etree.SubElement(e, q("formula1")).text = f
    if box is not None:
        if len(box):
            box.set("count", str(len(box)))
        else:
            root.remove(box)
    sh.edit(root)
    return f"去掉 {x['ref']} 的下拉列表 | Took the list off {x['ref']}" if x.get("off") else f"{x['ref']} 可以从列表里选 | {x['ref']} has a list to choose from"


def minus(a: A1, b: A1) -> list[A1]:
    """a without b, in up to four pieces."""
    if not hits(a, b):
        return [a]
    out = []
    if a[0] < b[0]:
        out.append((a[0], a[1], b[0] - 1, a[3]))
    if a[2] > b[2]:
        out.append((b[2] + 1, a[1], a[2], a[3]))
    top, low = max(a[0], b[0]), min(a[2], b[2])
    if a[1] < b[1]:
        out.append((top, a[1], low, b[1] - 1))
    if a[3] > b[3]:
        out.append((top, b[3] + 1, low, a[3]))
    return out


@do("name")
def name_(w: Work, x: dict) -> str:
    """{name, ref}: a name for a place, as typed into the name box."""
    from .sheet_formula import quote
    i, sh = w.sheet(x)
    n = str(x.get("name") or "").strip()
    if not re.fullmatch(r"[^\W\d][\w.]{0,200}", n) or re.fullmatch(r"(?i)[a-z]{1,3}\d+|r|c", n):
        raise EditError(f"这个名字不能用：{n} | This name cannot be used: {n}")
    if any(k.lower() == n.lower() for k, *_ in w.b.names_defined()):
        raise EditError(f"已经有这个名字了：{n} | This name is there already: {n}")
    a = area(x["ref"])
    wb = w.b.workbook()
    box = wb.find(q("definedNames"))
    if box is None:
        box = etree.Element(q("definedNames"))
        wb.find(q("externalReferences") if wb.find(q("externalReferences")) is not None else q("sheets")).addnext(box)
    e = etree.SubElement(box, q("definedName"), name=n)
    ends = f"${col(a[1])}${a[0]}" + ("" if a[:2] == a[2:] else f":${col(a[3])}${a[2]}")
    e.text = f"{quote(sh.name)}!{ends}"
    w.b.put_workbook(wb)
    w.wild.append(i)
    return f"{x['ref']} 叫做 {n} | {x['ref']} is called {n}"


@do("many")
def many(w: Work, x: dict) -> str:
    """{steps, say}: several steps that count as one."""
    steps = x.get("steps") or []
    if not steps or len(steps) > 60:
        raise EditError("没有要做的步骤，或者太多了 | There are no steps, or too many")
    said = []
    for s in steps:
        if s.get("do") == "many" or s.get("do") not in DO:
            raise EditError(f"不认识这一步：{s.get('do')} | This step is not known: {s.get('do')}")
        said.append(DO[s["do"]](w, s))
        w.calc()
    say = str(x.get("say") or "").strip()
    return (say if " | " in say else f"{say} | {say}") if say else said[0] if len(said) == 1 else f"{len(said)} 步：{said[0].split(' | ')[0]} 等 | {len(said)} steps: {said[0].split(' | ')[-1]} and more"


def today() -> int:
    d = dt.date.today()
    return serial(d.year, d.month, d.day)


__all__ = ["DO", "R", "Work", "around", "clip", "found", "hits", "merges", "split", "today"]
