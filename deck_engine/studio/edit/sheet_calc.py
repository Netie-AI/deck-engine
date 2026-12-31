"""Fresh values. A formula is read once into a small tree of Python functions, and after a change only what hangs on it is worked out
again. What this cannot work out keeps the value Excel gave it and is marked; so is everything that hangs on it. Never a guess."""
from __future__ import annotations

import operator
import re
import time
from functools import lru_cache

from .sheet_book import MAX_C, MAX_R, Err, colnum
from .sheet_formula import parse, shown, split, tokens
from .sheet_fun import VOLATILE, Arr, Bad, F, Unknown, cmp, ints, key, num, one, power, truth, txt
from .sheet_show import is_date

BUDGET = 8.0                                               # seconds one step may spend; the rest is left to Excel and marked


class Rng:
    """A range of a sheet, read when it is needed. h and w are what the formula says, flat() stops at the last used row."""
    __slots__ = ("e", "si", "r", "c", "h", "w")

    def __init__(self, e, si, r1, c1, r2, c2):
        self.e, self.si, self.r, self.c, self.h, self.w = e, si, r1, c1, r2 - r1 + 1, c2 - c1 + 1

    def flat(self):
        e, last = self.e, min(self.r + self.h - 1, self.e.last(self.si))
        if e.unsure:
            e.sure(self.si, self.r, self.c, last, self.c + self.w - 1)
        if self.h * self.w == 1:
            return [e.value(self.si, self.r, self.c)]
        if last < self.r:
            return []
        w = self.w if self.w < 1000 or self.h > 1 else min(self.w, e.wide(self.si) - self.c + 1)
        if w > 1000:
            raise Unknown("whole rows")
        cols = [e.col(self.si, c)[self.r:last + 1] for c in range(self.c, self.c + w)]
        if w == 1:
            return cols[0]
        return [x for row in zip(*cols, strict=True) for x in row]

    def arr(self):
        v = self.flat()
        if self.h * self.w > 2_000_000 and len(v) != self.h * self.w:
            n = len(v) // self.w if self.w < 1000 else 0
            return Arr(max(n, 1), self.w, v or [None] * self.w)
        return Arr(self.h, self.w, v + [None] * (self.h * self.w - len(v)))

    def at(self, i, j):
        return self.e.value(self.si, self.r + i, self.c + j)

    def part(self, i, j, h, w):
        return Rng(self.e, self.si, self.r + i, self.c + j, self.r + i + h - 1, self.c + j + w - 1)

    def like(self, h, w):
        """SUMIF takes the size of its first range for the third, which may lie outside what the formula names."""
        x = Rng(self.e, self.si, self.r, self.c, min(self.r + h - 1, MAX_R), min(self.c + w - 1, MAX_C))
        self.e.ready(x.si, x.r, x.c, x.r + x.h - 1, x.c + x.w - 1)
        return x

    def find(self, k):
        """The places of a value in one column, from an index that stays until the column changes."""
        if self.w != 1 or self.h < 40:
            return None
        if self.e.unsure:
            self.e.sure(self.si, self.r, self.c, self.r + self.h - 1, self.c)
        rows = self.e.index(self.si, self.c).get(k, ())
        a, b = self.r, self.r + self.h - 1
        return [i - a for i in rows if a <= i <= b] if a > 1 or b < self.e.last(self.si) else [i - 1 for i in rows]


SPILLS = {"SEQUENCE", "UNIQUE", "FILTER", "SORT", "SORTBY"}


class Broken(Unknown):
    """Not a formula: a bracket or a sign is missing."""


class X:
    """What a formula knows while it is worked out: the engine, its place, and how far it was copied from where it was read."""
    __slots__ = ("e", "si", "r", "c", "dr", "dc", "lift", "let")

    def __init__(self, e, si, r, c, dr=0, dc=0):
        self.e, self.si, self.r, self.c, self.dr, self.dc, self.lift, self.let = e, si, r, c, dr, dc, False, {}


# ---------- reading a formula

BIN = {"=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1, "&": 2, "+": 3, "-": 3, "*": 4, "/": 4, "^": 5}


class Parser:
    def __init__(self, f: str):
        self.t = [x for x in tokens(shown(f)) if x[0] != "ws"] + [("end", "")]
        self.i = 0

    def peek(self):
        return self.t[self.i]

    def take(self, want=None):
        k = self.t[self.i]
        if want and k[1] != want:
            raise Broken(f"cannot read at {k[1] or 'the end'}")
        self.i += 1
        return k

    def whole(self):
        n = self.expr(0)
        if self.peek()[0] != "end":
            raise Broken(f"cannot read at {self.peek()[1]}")
        return n

    def expr(self, least):
        a = self.unary()
        while self.peek()[0] == "op" and (p := BIN.get(self.peek()[1], 0)) > least:
            op = self.take()[1]
            a = ("bin", op, a, self.expr(p))
        return a

    def unary(self):
        k, t = self.peek()
        if k == "op" and t in "+-@":
            self.take()
            a = self.unary()
            return a if t == "+" else ("neg", a) if t == "-" else ("cut", a)
        a = self.atom()
        while self.peek() == ("op", "%"):
            self.take()
            a = ("pct", a)
        return a

    def atom(self):
        k, t = self.take()
        if k == "num":
            v = float(t)
            a = ("const", int(v) if v == int(v) and "." not in t and "e" not in t.lower() else v)
        elif k == "str":
            a = ("const", t[1:-1].replace('""', '"'))
        elif k in ("err", "gone"):
            a = ("const", Err("#REF!" if k == "gone" else t))
        elif k == "ref":
            a = ("ref", t)
        elif k == "tab":
            a = ("tab", t)
        elif k == "name":
            a = ("const", t.upper() == "TRUE") if t.upper() in ("TRUE", "FALSE") else ("name", t)
        elif k == "fn":
            args = []
            if self.peek()[1] == ")":
                self.take()
            else:
                while True:
                    args.append(("const", None) if self.peek()[1] in (",", ")") else self.expr(0))
                    if self.take()[1] == ")":
                        break
                    if self.t[self.i - 1][1] != ",":
                        raise Broken("cannot read the arguments")
            a = ("fn", t[:-1].upper(), args)
        elif t == "(":
            a = self.expr(0)
            self.take(")")
        elif t == "{":
            rows = [[]]
            while True:
                sign = -1 if self.peek()[1] == "-" and self.take() else 1
                n = self.atom()
                if n[0] != "const":
                    raise Unknown("a list with more than constants")
                rows[-1].append(n[1] * sign if sign < 0 else n[1])
                s = self.take()[1]
                if s == "}":
                    break
                if s == ";":
                    rows.append([])
                elif s != ",":
                    raise Broken("cannot read a list")
            if len({len(r) for r in rows}) > 1:
                raise Unknown("a crooked list")
            a = ("const", Arr(len(rows), len(rows[0]), [x for r in rows for x in r]))
        else:
            raise Broken(f"cannot read at {t or 'the end'}")
        while self.peek()[1] == ":":
            self.take()
            a = ("span", a, self.atom())
        if self.peek()[1] == "#":
            raise Unknown("a spill reference")
        return a


@lru_cache(20000)
def tree(f: str):
    return Parser(f).whole()


def _cat(a, b):
    return txt(a) + txt(b)


def _near0(r, a, b):
    return 0 if r and abs(r) < 1e-15 * max(abs(a), abs(b)) else r


def _add(a, b):
    a, b = num(a), num(b)
    return _near0(a + b, a, b)


def _sub(a, b):
    a, b = num(a), num(b)
    return _near0(a - b, a, b)


def _mul(a, b):
    return num(a) * num(b)


def _dv(a, b):
    a, b = num(a), num(b)
    if b == 0:
        raise Bad("#DIV/0!")
    v = a / b
    return int(v) if v == int(v) and abs(v) < 1e15 else v


OPS = {"+": _add, "-": _sub, "*": _mul, "/": _dv, "^": power, "&": _cat, **{k: (lambda a, b, f=f: f(cmp(a, b), 0)) for k, f in
       (("=", operator.eq), ("<>", operator.ne), ("<", operator.lt), (">", operator.gt), ("<=", operator.le), (">=", operator.ge))}}


def lifted(x: X, f, args):
    """f over lists, place by place; an error stays at its place."""
    many = [a.arr() for a in args if hasattr(a, "flat")]
    h, w = max(a.h for a in many), max(a.w for a in many)
    if h * w > 3_000_000:
        raise Unknown("a very large list")
    x.lift = True
    cols = []
    for a in args:
        if not hasattr(a, "flat"):
            cols.append([a] * (h * w))
            continue
        a = a.arr()
        if (a.h, a.w) == (h, w):
            cols.append(a.v)
        elif (a.h in (1, h)) and (a.w in (1, w)):
            cols.append([a.v[(i if a.h > 1 else 0) * a.w + (j if a.w > 1 else 0)] for i in range(h) for j in range(w)])
        else:
            cols.append([a.v[i * a.w + j] if i < a.h and j < a.w else Err("#N/A") for i in range(h) for j in range(w)])
    out = []
    for t in zip(*cols, strict=True):
        try:
            for y in t:
                if y.__class__ is Err:
                    raise Bad(y)
            v = f(*t)
            out.append(one(v) if hasattr(v, "flat") else v)
        except Bad as e:
            out.append(e.err)
    return Arr(h, w, out)


class Maker:
    """The tree to functions of X. home: the sheet the formula stands on; refs collects what it reads."""

    def __init__(self, book, si: int, r: int, c: int, arr: bool = False):
        self.b, self.si, self.r, self.c, self.top = book, si, r, c, arr
        self.refs: list = []                               # (sheet, ends): what must be fresh first
        self.depth = 0
        self.let: set = set()

    def value(self, n, arr):
        """One value; a range gives the cell of the same row or column, or a list inside a list formula."""
        k = n[0]
        if k == "const":
            v = n[1]
            if isinstance(v, Err):
                def f(x):
                    raise Bad(v)
                return f
            return lambda x: v
        if k == "ref":
            if ":" not in n[1]:
                si, (((ac, c), (ar, r)),) = self.ref(n[1])
                if ac and ar:
                    return lambda x: _val(x.e.value(si, r, c))
                if ar:
                    return lambda x: _val(x.e.value(si, r, c + x.dc))
                if ac:
                    return lambda x: _val(x.e.value(si, r + x.dr, c))
                return lambda x: _val(x.e.value(si, r + x.dr, c + x.dc))
        if k in ("ref", "tab", "span", "name"):
            g = self.range(n, arr)
            return (lambda x: _single(g(x))) if arr else (lambda x: _cross(x, g(x)))
        if k == "cut":
            g = self.range(n[1], False)
            return lambda x: _cross(x, g(x))
        if k == "neg":
            return self.lift(lambda v: -num(v), [self.value(n[1], arr)], arr)
        if k == "pct":
            return self.lift(lambda v: num(v) / 100, [self.value(n[1], arr)], arr)
        if k == "bin":
            return self.lift(OPS[n[1]], [self.value(n[2], arr), self.value(n[3], arr)], arr)
        if k == "fn":
            g = self.call(n, arr)
            return (lambda x: _single(g(x))) if arr else (lambda x: _cross(x, g(x)))
        raise Unknown(k)

    def lift(self, f, args, arr):
        if len(args) == 1:
            a, = args

            def g(x):
                v = a(x)
                return lifted(x, f, [v]) if v.__class__ is Arr or v.__class__ is Rng else f(v)
            return g
        a, b = args

        def g(x):
            v, w = a(x), b(x)
            return lifted(x, f, [v, w]) if v.__class__ in (Arr, Rng) or w.__class__ in (Arr, Rng) else f(v, w)
        return g

    def range(self, n, arr):
        """The thing itself: a range stays a range."""
        k = n[0]
        if k == "ref":
            si, ends = self.ref(n[1])
            (ac1, c1), (ar1, r1) = ends[0]
            (ac2, c2), (ar2, r2) = ends[-1]
            if c1 is None:
                c1, c2, ac1, ac2 = 1, MAX_C, True, True
            if r1 is None:
                r1, r2, ar1, ar2 = 1, MAX_R, True, True

            def f(x):
                a, b = (r1 if ar1 else r1 + x.dr), (r2 if ar2 else r2 + x.dr)
                c, d = (c1 if ac1 else c1 + x.dc), (c2 if ac2 else c2 + x.dc)
                return Rng(x.e, si, min(a, b), min(c, d), max(a, b), max(c, d))
            return f
        if k == "tab":
            si, a, here = self.table(n[1])
            self.refs.append((si, [((True, a[1]), (not here, a[0])), ((True, a[3]), (not here, a[2]))]))
            return lambda x: Rng(x.e, si, a[0] + x.dr * here, a[1], a[2] + x.dr * here, a[3])
        if k == "name":
            return self.name(n[1], arr)
        if k == "span":
            a, b = self.range(n[1], arr), self.range(n[2], arr)

            def f(x):
                p, r = a(x), b(x)
                if not isinstance(p, Rng) or not isinstance(r, Rng) or p.si != r.si:
                    raise Bad("#REF!")
                g = Rng(x.e, p.si, min(p.r, r.r), min(p.c, r.c), max(p.r + p.h, r.r + r.h) - 1, max(p.c + p.w, r.c + r.w) - 1)
                x.e.ready(g.si, g.r, g.c, g.r + g.h - 1, g.c + g.w - 1)
                return g
            return f
        if k == "fn":
            return self.call(n, arr)
        return self.value(n, arr)

    def ref(self, t):
        s, r = split(t)
        if s is None:
            si = self.si
        else:
            si = self.b.index(s)
            if si < 0:
                raise Unknown("another workbook or a sheet that is not there")
        ends = parse(r)
        self.refs.append((si, ends))
        return si, ends

    def name(self, t, arr):
        low = t.lower()
        if low in self.let or low.removeprefix("_xlpm.") in self.let:
            low = low.removeprefix("_xlpm.")
            return lambda x: x.let[low]
        s, base = split(t)
        home = self.si if s is None else self.b.index(s)
        got = None
        for n, si, f, _ in self.b.names_defined():
            if n.lower() == base.lower() and (si is None or si == home):
                got = (f, home if si is None else si)
                if si is not None:
                    break
        if not got:
            tab = next((x for x in tables(self.b) if x["name"].lower() == low), None)
            if tab:
                return self.range(("tab", t + "[]"), arr)
            raise Bad("#NAME?")
        self.depth += 1
        if self.depth > 20:
            raise Unknown("names that name each other")
        keep, self.si = self.si, got[1]
        try:
            return self.range(tree(got[0]), arr)
        finally:
            self.si = keep
            self.depth -= 1

    def table(self, t):
        i = t.index("[")
        name, inner = t[:i], t[i + 1:-1]
        all_ = tables(self.b)
        if name:
            tab = next((x for x in all_ if x["name"].lower() == name.lower()), None)
        else:
            tab = next((x for x in all_ if x["si"] == self.si and x["r1"] <= self.r <= x["r2"] and x["c1"] <= self.c <= x["c2"]), None)
        if not tab:
            raise Unknown("a table that is not there")
        if inner.startswith("@"):
            inner = "[#This Row]" + ("," + (inner[1:] if inner[1:].startswith("[") else f"[{inner[1:]}]") if inner[1:] else "")
        parts = re.findall(r"\[((?:[^\[\]']|'.)*)\]", inner) if inner.startswith("[") else [inner]
        first, last = tab["r1"] + tab["head"], tab["r2"] - tab["foot"]
        r1, r2, cols, here = first, last, [], False
        for p in parts:
            if p.startswith("#"):
                a, b = {"#all": (tab["r1"], tab["r2"]), "#data": (first, last), "#headers": (tab["r1"], tab["r1"]), "#totals": (tab["r2"], tab["r2"]), "#this row": (self.r, self.r)}.get(p.lower(), (0, 0))
                if not a:
                    raise Unknown(p)
                here = here or p.lower() == "#this row"
                r1, r2 = a, b
            elif p:
                p = re.sub(r"'(.)", r"\1", p).lower()
                j = next((j for j, c in enumerate(tab["cols"]) if c.lower() == p), None)
                if j is None:
                    raise Bad("#REF!")
                cols.append(tab["c1"] + j)
        if len(cols) > 2 or (len(cols) == 2 and "]:[" not in inner):
            raise Unknown("several columns of a table")
        return tab["si"], (r1, min(cols, default=tab["c1"]), r2, max(cols, default=tab["c2"])), here

    def call(self, n, arr):
        _, name, args = n
        if m := getattr(self, "f_" + name, None):
            return m(args, arr)
        if name not in F:
            raise Unknown(name)
        f, spec = F[name]
        inside = spec.endswith("+")
        spec = spec.rstrip("+")
        arr = arr or inside
        if not spec and args:
            raise Unknown(f"{name} with arguments")
        first, _, again = spec.partition("~")
        kinds = [first[i] if i < len(first) else again[(i - len(first)) % 2] if again else first[-1] for i in range(len(args))]
        got = [self.range(a, arr) if k == "r" else self.value(a, arr) for a, k in zip(args, kinds, strict=True)]
        scal = [i for i, k in enumerate(kinds) if k == "v"]

        def g(x):
            was = x.lift
            v = [a(x) for a in got]
            if inside:                                     # a list inside SUMPRODUCT does not make the cell a list
                x.lift = was
            try:
                if any(v[i].__class__ is Arr or v[i].__class__ is Rng for i in scal):
                    def h(*t):
                        w = list(v)
                        for i, y in zip(scal, t, strict=True):
                            w[i] = y
                        return f(*w)
                    return lifted(x, h, [v[i] for i in scal])
                return f(*v)
            except TypeError as e:
                if "argument" in str(e):
                    raise Unknown(f"{name}: arguments") from None
                raise Bad("#VALUE!") from None
            except (OverflowError, MemoryError):
                raise Bad("#NUM!") from None
        return g

    # functions that do not look at all their arguments
    def f_IF(self, a, arr):
        if not 2 <= len(a) <= 3:
            raise Unknown("IF")
        c, p, q = self.value(a[0], arr), self.range(a[1], arr), self.range(a[2], arr) if len(a) > 2 else (lambda x: False)

        def g(x):
            t = c(x)
            if t.__class__ is Arr or t.__class__ is Rng:
                return lifted(x, lambda t, y, z: y if truth(t) else z, [t, _soft(p, x), _soft(q, x)])
            return p(x) if truth(t) else q(x)
        return g

    def f_IFERROR(self, a, arr, only=None):
        if len(a) != 2:
            raise Unknown("IFERROR")
        p, q = self.value(a[0], arr), self.range(a[1], arr)

        def g(x):
            try:
                v = p(x)
            except Bad as e:
                if only and e.err.code != only:
                    raise
                return q(x)
            if v.__class__ is Arr:
                w = q(x)
                w = w.arr() if hasattr(w, "flat") else Arr(1, 1, [w])
                return Arr(v.h, v.w, [(w.at(min(i // v.w, w.h - 1), min(i % v.w, w.w - 1)) if isinstance(y, Err) and (not only or y.code == only) else y) for i, y in enumerate(v.v)])
            return v
        return g

    def f_IFNA(self, a, arr):
        return self.f_IFERROR(a, arr, "#N/A")

    def _iserr(self, a, arr, test):
        p = self.value(a[0], arr)

        def g(x):
            try:
                v = p(x)
            except Bad as e:
                return test(e.err)
            return Arr(v.h, v.w, [test(y) for y in v.v]) if v.__class__ is Arr else test(v)
        return g

    def f_ISERROR(self, a, arr):
        return self._iserr(a, arr, lambda v: isinstance(v, Err))

    def f_ISERR(self, a, arr):
        return self._iserr(a, arr, lambda v: isinstance(v, Err) and v.code != "#N/A")

    def f_ISNA(self, a, arr):
        return self._iserr(a, arr, lambda v: isinstance(v, Err) and v.code == "#N/A")

    def f_NA(self, a, arr):
        return self.value(("const", Err("#N/A")), arr)

    def _tests(self, name, a, arr):
        """IS functions say FALSE for an error, they do not pass it on."""
        f, p = F[name][0], self.value(a[0], arr)

        def g(x):
            try:
                v = p(x)
            except Bad as e:
                return f(e.err)
            return Arr(v.h, v.w, [f(y) for y in v.v]) if v.__class__ is Arr else f(v)
        return g

    def f_ISNUMBER(self, a, arr):
        return self._tests("ISNUMBER", a, arr)

    def f_ISTEXT(self, a, arr):
        return self._tests("ISTEXT", a, arr)

    def f_ISNONTEXT(self, a, arr):
        return self._tests("ISNONTEXT", a, arr)

    def f_ISLOGICAL(self, a, arr):
        return self._tests("ISLOGICAL", a, arr)

    def f_ISBLANK(self, a, arr):
        return self._tests("ISBLANK", a, arr)

    def f_IFS(self, a, arr):
        if len(a) % 2:
            raise Unknown("IFS")
        p = [(self.value(a[i], arr), self.range(a[i + 1], arr)) for i in range(0, len(a), 2)]

        def g(x):
            for c, v in p:
                if truth(_alone(c(x))):
                    return v(x)
            raise Bad("#N/A")
        return g

    def f_SWITCH(self, a, arr):
        if len(a) < 3:
            raise Unknown("SWITCH")
        v, p = self.value(a[0], arr), [(self.value(a[i], arr), self.range(a[i + 1], arr)) for i in range(1, len(a) - 1, 2)]
        other = self.range(a[-1], arr) if len(a) % 2 == 0 else None

        def g(x):
            t = _alone(v(x))
            for k, y in p:
                if cmp(t, _alone(k(x))) == 0:
                    return y(x)
            if other:
                return other(x)
            raise Bad("#N/A")
        return g

    def f_CHOOSE(self, a, arr):
        i, p = self.value(a[0], False), [self.range(y, arr) for y in a[1:]]

        def g(x):
            k = ints(i(x))
            if not 1 <= k <= len(p):
                raise Bad("#VALUE!")
            return p[k - 1](x)
        return g

    def f_LET(self, a, arr):
        if len(a) < 3 or len(a) % 2 == 0:
            raise Unknown("LET")
        keep, p = set(self.let), []
        for i in range(0, len(a) - 1, 2):
            if a[i][0] != "name":
                raise Unknown("LET")
            p.append((a[i][1].lower(), self.range(a[i + 1], arr)))
            self.let.add(p[-1][0])
        body = self.range(a[-1], arr)
        self.let = keep

        def g(x):
            for n, f in p:
                x.let[n] = f(x)
            return body(x)
        return g

    def _place(self, a, arr, one_, many):
        if arr:
            raise Unknown("ROW of a list")
        if not a:
            return lambda x: one_(x)
        p = self.range(a[0], arr)

        def g(x):
            v = p(x)
            if not isinstance(v, Rng):
                raise Bad("#VALUE!")
            return many(v)
        return g

    def f_ROW(self, a, arr):
        if a and arr:
            p = self.range(a[0], arr)

            def g(x):
                v = p(x)
                n = min(v.h, max(x.e.last(v.si) - v.r + 1, 1))
                return Arr(n, 1, [v.r + i for i in range(n)])
            return g
        return self._place(a, False, lambda x: x.r, lambda v: v.r)

    def f_COLUMN(self, a, arr):
        if a and arr:
            p = self.range(a[0], arr)

            def g(x):
                v = p(x)
                return Arr(1, v.w, [v.c + i for i in range(v.w)])
            return g
        return self._place(a, False, lambda x: x.c, lambda v: v.c)

    def f_OFFSET(self, a, arr):
        base, more = self.range(a[0], arr), [self.value(y, False) for y in a[1:]]

        def g(x):
            b, v = base(x), [f(x) for f in more]
            if not isinstance(b, Rng):
                raise Bad("#VALUE!")
            r, c = b.r + int(num(v[0])), b.c + int(num(v[1]))
            h = b.h if len(v) < 3 or v[2] is None else int(num(v[2]))
            w = b.w if len(v) < 4 or v[3] is None else int(num(v[3]))
            if h < 0:
                r, h = r + h + 1, -h
            if w < 0:
                c, w = c + w + 1, -w
            if r < 1 or c < 1 or not h or not w or r + h - 1 > MAX_R or c + w - 1 > MAX_C:
                raise Bad("#REF!")
            x.e.ready(b.si, r, c, r + h - 1, c + w - 1)
            return Rng(x.e, b.si, r, c, r + h - 1, c + w - 1)
        return g

    def f_INDIRECT(self, a, arr):
        p = self.value(a[0], False)
        if len(a) > 1:
            raise Unknown("INDIRECT with R1C1")

        def g(x):
            t = txt(p(x)).strip()
            k = tokens(t)
            if len(k) == 1 and k[0][0] == "ref":
                s, r = split(t)
                si = x.si if s is None else x.e.book.index(s)
                if si < 0:
                    raise Bad("#REF!")
                e = parse(r)
                r1, c1, r2, c2 = e[0][1][1] or 1, e[0][0][1] or 1, e[-1][1][1] or MAX_R, e[-1][0][1] or MAX_C
                r1, c1, r2, c2 = min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)
                x.e.ready(si, r1, c1, r2, c2)
                return Rng(x.e, si, r1, c1, r2, c2)
            raise Unknown("INDIRECT of a name") if t else Bad("#REF!")
        return g

    def f_ADDRESS(self, a, arr):
        if len(a) > 3:
            raise Unknown("ADDRESS")
        p = [self.value(y, False) for y in a]

        def g(x):
            r, c, k = ints(p[0](x)), ints(p[1](x)), ints(p[2](x)) if len(p) > 2 else 1
            from .sheet_book import col
            return f"{'$' if k in (1, 3) else ''}{col(c)}{'$' if k in (1, 2) else ''}{r}"
        return g

    def f_SUBTOTAL(self, a, arr):
        kind, p = self.value(a[0], False), [self.range(y, False) for y in a[1:]]
        names = ["AVERAGE", "COUNT", "COUNTA", "MAX", "MIN", "PRODUCT", "STDEV", "STDEVP", "SUM", "VAR", "VARP"]

        def g(x):
            k = ints(kind(x))
            if not (1 <= k <= 11 or 101 <= k <= 111):
                raise Bad("#VALUE!")
            v = []
            for f in p:
                r = f(x)
                if not isinstance(r, Rng):
                    raise Unknown("SUBTOTAL")
                v += x.e.visible(r, k > 100)
            return F[names[k % 100 - 1]][0](Arr(len(v), 1, v))
        return g


def _val(v):
    if v.__class__ is Err:
        raise Bad(v)
    return v


def _alone(v):
    if v.__class__ is Arr or v.__class__ is Rng:
        raise Unknown("a choice inside a list")
    return v


def _soft(f, x):
    try:
        return f(x)
    except Bad as e:
        return e.err


def _single(v):
    if v.__class__ is Rng and v.h * v.w == 1:
        return _val(v.at(0, 0))
    if v.__class__ is Err:
        raise Bad(v)
    return v


def _cross(x: X, v):
    """Outside a list formula a range stands for the cell of the same row or column."""
    if v.__class__ is Rng:
        if v.h * v.w == 1:
            return _val(v.at(0, 0))
        r, c = x.r - v.r, x.c - v.c
        if v.w == 1 and 0 <= r < v.h:
            return _val(v.at(r, 0))
        if v.h == 1 and 0 <= c < v.w:
            return _val(v.at(0, c))
        raise Bad("#VALUE!")
    if v.__class__ is Arr:
        return _val(v.v[0])
    if v.__class__ is Err:
        raise Bad(v)
    return v


def tables(book) -> list[dict]:
    """The Excel tables of the workbook: where they are and what their columns are called."""
    k = book.memo.get("tables")
    if k is None:
        from .sheet_book import area, q
        k = []
        for i, s in enumerate(book.sheets):
            if s.kind != "sheet":
                continue
            for t, part, _ in book.rels(s.part).values():
                if t.endswith("/table") and book.has(part):
                    e = book.xml(part)
                    r1, c1, r2, c2 = area(e.get("ref"))
                    k.append({"si": i, "part": part, "name": e.get("displayName") or e.get("name"), "r1": r1, "c1": c1, "r2": r2, "c2": c2, "head": int(e.get("headerRowCount") or 1),
                              "foot": int(e.get("totalsRowCount") or 0), "cols": [_unx(c.get("name")) for c in e.find(q("tableColumns"))]})
        book.memo["tables"] = k
    return k


def _unx(s: str) -> str:
    return re.sub(r"_x([0-9A-Fa-f]{4})_", lambda m: chr(int(m[1], 16)), s or "")


VOL = re.compile(r"(?i)\b(?:%s)\(" % "|".join(sorted(VOLATILE)))
SUB = re.compile(r"(?i)\b(?:SUBTOTAL|AGGREGATE)\(")


class Formula:
    """A formula in a cell. dr, dc: how far it stands from the cell its text belongs to (shared formulas)."""
    __slots__ = ("text", "dr", "dc", "fn", "refs", "arr", "area", "dyn", "why")

    def __init__(self, text, dr=0, dc=0, arr=False, area=None, dyn=False):
        self.text, self.dr, self.dc, self.arr, self.area, self.dyn = text, dr, dc, arr, area, dyn
        self.fn = self.refs = self.why = None

    @property
    def sub(self) -> bool:
        return SUB.search(self.text) is not None

    @property
    def volatile(self) -> bool:
        return VOL.search(self.text) is not None


class Engine:
    """The values of one version. Moves on to the next version with it (follow), an older version makes its own again."""

    def __init__(self, book):
        self.book = book
        self.cols: dict = {}
        self.ix: dict = {}
        self.unsure: dict = {}                             # {(sheet, row, col): why}
        self.dirty: dict = {}                              # {(sheet, col): {rows}}
        self.new: dict = {}                                # {(sheet, row, col): value} worked out, not yet in the file
        self.busy: set = set()
        self.made: dict = {}
        self.until = None
        self._last: dict = {}
        self.hidden: dict = {}
        self.late: set = set()
        self.linked = False
        self.scan()

    # ---------- what there is
    def scan(self):
        from .sheet_book import area
        self.forms: dict = {}
        self.at: dict = {}                                 # {(sheet, row, col): [formulas that read this one cell]}
        self.over: dict = {}                               # {(sheet, col): [(r1, r2, formula)]}
        self.wides: dict = {}                              # {sheet: [(r1, c1, r2, c2, formula)]}
        self.spill: list = []
        self.vol: set = set()
        for si, s in enumerate(self.book.sheets):
            if s.kind != "sheet":
                continue
            s.load()
            shared: dict = {}
            for r in s.order():
                row = s.rows[r]
                if row.body is not None and b"<f" not in row.body:
                    continue
                for c, x in row.cells(self.book.strings).items():
                    if x.f is None:
                        continue
                    fa = x.fa or {}
                    t = fa.get("t")
                    if t == "shared" and fa.get("si") is not None:
                        if x.f:
                            shared[fa["si"]] = (x.f, r, c)
                        m = shared.get(fa["si"])
                        f = Formula(m[0], r - m[1], c - m[2]) if m else Formula("")
                    elif t == "array":
                        f = Formula(x.f, arr=True, area=area(fa.get("ref") or "A1"), dyn=b' cm="' in x.rest)
                    elif t == "dataTable":
                        f = Formula("")
                    else:
                        f = Formula(x.f)
                    self.add((si, r, c), f)

    def add(self, k, f: Formula):
        self.forms[k] = f
        if VOL.search(f.text):
            self.vol.add(k)
        if f.area and f.area[0:2] != f.area[2:4]:
            self.spill.append((k[0], *f.area, k))
        if self.linked:
            self.link(k, f)

    def links(self):
        """Who reads what, made when something changes for the first time: looking at a file does not need it."""
        if not self.linked:
            self.linked = True
            for k, f in self.forms.items():
                self.link(k, f)

    def link(self, k, f: Formula):
        for s2, r1, c1, r2, c2 in self.places(k, f):
            if (r1, c1) == (r2, c2):
                self.at.setdefault((s2, r1, c1), set()).add(k)
            elif c2 - c1 > 60:
                self.wides.setdefault(s2, []).append((r1, c1, r2, c2, k))
            else:
                for j in range(c1, c2 + 1):
                    self.over.setdefault((s2, j), []).append((r1, r2, k))

    def places(self, k, f: Formula):
        if f.refs is None:
            self._make(k, f)
        for s2, ends in f.refs or ():
            (ac1, c1), (ar1, r1) = ends[0]
            (ac2, c2), (ar2, r2) = ends[-1]
            c1, c2 = (1, MAX_C) if c1 is None else (c1 if ac1 else c1 + f.dc, c2 if ac2 else c2 + f.dc)
            r1, r2 = (1, MAX_R) if r1 is None else (r1 if ar1 else r1 + f.dr, r2 if ar2 else r2 + f.dr)
            yield s2, min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)

    def remove(self, k):
        f = self.forms.pop(k, None)
        if not f:
            return
        for s2, r1, c1, r2, c2 in self.places(k, f) if self.linked else ():
            if (r1, c1) == (r2, c2):
                self.at.get((s2, r1, c1), set()).discard(k)
            elif c2 - c1 > 60:
                self.wides[s2] = [x for x in self.wides.get(s2, ()) if x[-1] != k]
            else:
                for j in range(c1, c2 + 1):
                    self.over[(s2, j)] = [x for x in self.over.get((s2, j), ()) if x[-1] != k]
        self.spill = [x for x in self.spill if x[-1] != k]
        self.vol.discard(k)
        self.unsure.pop(k, None)

    def _make(self, k, f: Formula):
        """fn and refs; the same text at the same place of a shared group is read once."""
        si, r, c = k
        same = (si, f.text, f.arr, r - f.dr, c - f.dc)
        got = self.made.get(same) if f.dr or f.dc else None
        if got is None:
            m = Maker(self.book, si, r - f.dr, c - f.dc, f.arr)
            try:
                if not f.text:
                    raise Unknown("a formula of another kind")
                n = tree(f.text)
                fn = m.range(n, True) if f.arr else m.value(n, False)
                why = None
            except Unknown as e:
                fn, why = None, str(e)
                m.refs = _refs(self.book, si, f.text)
            except Bad as e:
                fn, why = (lambda x, e=e: _raise(e)), None
            except RecursionError:
                fn, why = None, "a very long formula"
            got = (fn, m.refs, why)
            if len(self.made) < 50000:
                self.made[same] = got
        f.fn, f.refs, f.why = got

    # ---------- values
    def last(self, si) -> int:
        n = self._last.get(si)
        if n is None:
            s = self.book.sheets[si]
            n = self._last[si] = max(s.load().rows, default=0) if s.kind == "sheet" else 0
        return n

    def wide(self, si) -> int:
        return max(self.book.sheets[si].size()[1], 1)

    def col(self, si, c) -> list:
        v = self.cols.get((si, c))
        n = self.last(si)
        if v is None:
            s = self.book.sheets[si]
            v = [None] * (n + 1)
            if s.kind == "sheet":
                st = self.book.strings
                for r, row in s.rows.items():
                    x = row.cells(st).get(c)
                    if x is not None:
                        v[r] = x.v
                for (s2, r, c2), y in self.new.items():
                    if s2 == si and c2 == c and r <= n:
                        v[r] = y
            self.cols[(si, c)] = v
        elif len(v) <= n:
            v.extend([None] * (n + 1 - len(v)))
        return v

    def index(self, si, c) -> dict:
        d = self.ix.get((si, c))
        if d is None:
            d = {}
            for r, v in enumerate(self.col(si, c)):
                if v is not None and r:
                    d.setdefault(key(v), []).append(r)
            self.ix[(si, c)] = d
        return d

    def value(self, si, r, c):
        k = (si, r, c)
        if self.unsure and k in self.unsure:
            raise Unknown(self.unsure[k])
        d = self.dirty.get((si, c))
        if d and r in d:
            self.ready(si, r, c, r, c)
            if k in self.unsure:
                raise Unknown(self.unsure[k])
        v = self.cols.get((si, c))
        if v is None:
            if k in self.new:
                return self.new[k]
            s = self.book.sheets[si]
            if s.kind != "sheet":
                return None
            x = s.load().cell(r, c)
            return x.v if x else None
        return v[r] if r < len(v) else None

    def sure(self, si, r1, c1, r2, c2):
        for (s, r, c), why in self.unsure.items():
            if s == si and r1 <= r <= r2 and c1 <= c <= c2:
                raise Unknown(why)

    def visible(self, rng: Rng, manual: bool) -> list:
        """SUBTOTAL: without rows a filter hides (and hidden by hand, for 101 to 111), without other subtotals."""
        rng.flat()
        off = self.off(rng.si)
        out = []
        for r in range(rng.r, min(rng.r + rng.h - 1, self.last(rng.si)) + 1):
            if r in off and (manual or off[r]):
                continue
            for c in range(rng.c, rng.c + rng.w):
                f = self.forms.get((rng.si, r, c))
                if not (f and f.sub):
                    out.append(self.value(rng.si, r, c))
        return out

    def off(self, si) -> dict:
        """{hidden row: is it hidden by a filter}"""
        d = self.hidden.get(si)
        if d is None:
            from .sheet_book import area, q
            s = self.book.sheets[si]
            spans = []
            if s.kind == "sheet":
                a = s.root().find(q("autoFilter"))
                if a is not None and len(a):
                    spans.append(area(a.get("ref")))
            for t in tables(self.book):
                if t["si"] == si:
                    spans.append((t["r1"], 1, t["r2"], 1))
            d = {r: any(a[0] <= r <= a[2] for a in spans) for r, row in s.rows.items() if b'hidden="1"' in row.attrs} if s.kind == "sheet" else {}
            self.hidden[si] = d
        return d

    def put(self, k, v):
        si, r, c = k
        self.new[k] = v
        if (si, c) in self.cols:
            col_ = self.cols[(si, c)]
            if r >= len(col_):
                self._last[si] = max(self.last(si), r)
                col_.extend([None] * (r + 1 - len(col_)))
            col_[r] = v
        elif r > self.last(si):
            self._last[si] = r
        self.ix.pop((si, c), None)

    # ---------- working out
    def ready(self, si, r1, c1, r2, c2):
        """Everything in this range is fresh afterwards, or marked."""
        if not self.dirty:
            return
        todo = self._stale(si, r1, c1, r2, c2)
        if todo:
            self.run(todo)

    def _stale(self, si, r1, c1, r2, c2) -> list:
        out = []
        for c in range(c1, c2 + 1) if c2 - c1 < 200 else [c for s, c in self.dirty if s == si and c1 <= c <= c2]:
            d = self.dirty.get((si, c))
            if not d:
                continue
            if r1 == r2:
                if r1 in d:
                    out.append((si, r1, c))
            elif len(d) < r2 - r1:
                out += [(si, r, c) for r in d if r1 <= r <= r2]
            elif not d.isdisjoint(span := range(r1, r2 + 1)):
                out += [(si, r, c) for r in span if r in d]
        for s, a, b, x, y, k in self.spill:
            if s == si and a <= r2 and x >= r1 and b <= c2 and y >= c1 and k[1] in self.dirty.get((s, k[2]), ()):
                out.append(k)
        return out

    def run(self, keys):
        stack, opened = sorted(keys, key=lambda k: (-k[1], -k[2])), set()
        while stack:
            k = stack[-1]
            d = self.dirty.get((k[0], k[2]))
            if not d or k[1] not in d:
                stack.pop()
                continue
            if k not in opened and k not in self.busy:
                opened.add(k)
                self.busy.add(k)
                f = self.forms.get(k)
                more = []
                if f and f.refs is None:
                    self._make(k, f)
                if f and f.fn:
                    for p in self.places(k, f):
                        more += [m for m in self._stale(*p) if m != k or p[1:3] == p[3:5]]
                loop = [m for m in more if m in self.busy]
                if loop:
                    self._mark(k, "circular")
                    self.busy.discard(k)
                    stack.pop()
                    continue
                if more:
                    stack.extend(sorted(set(more), key=lambda m: (-m[1], -m[2])))
                    continue
            elif k not in opened:                          # asked for while it is being worked out
                self._mark(k, "circular")
                stack.pop()
                continue
            stack.pop()
            try:
                self._work(k)
            finally:
                self.busy.discard(k)

    def _done(self, k):
        d = self.dirty.get((k[0], k[2]))
        if d:
            d.discard(k[1])
            if not d:
                del self.dirty[(k[0], k[2])]

    def _mark(self, k, why):
        self.unsure[k] = why
        f = self.forms.get(k)
        if f and f.area:
            r1, c1, r2, c2 = f.area
            for r in range(r1, min(r2, r1 + 5000) + 1):
                for c in range(c1, c2 + 1):
                    self.unsure[(k[0], r, c)] = why
        self._done(k)

    def _work(self, k):
        f = self.forms.get(k)
        if f is None:
            self._done(k)
            return
        if f.fn is None or (self.until and time.monotonic() > self.until):
            self._mark(k, f.why or "time")
            return
        si, r, c = k
        x = X(self, si, r, c, f.dr, f.dc)
        try:
            v = f.fn(x)
            if v.__class__ is Rng or v.__class__ is Arr:
                v = v.arr() if f.arr else v.arr().v[0]
            elif v is None:
                v = 0
        except Bad as e:
            v = e.err
        except Unknown as e:
            self._mark(k, str(e))
            return
        except (RecursionError, MemoryError):
            self._mark(k, "a very long chain")
            return
        except (ArithmeticError, ValueError, IndexError, AttributeError, TypeError) as e:
            self._mark(k, type(e).__name__)
            return
        if f.area:
            self._spread(k, f, v)
        else:
            if v.__class__ is Arr:
                v = v.v[0]
            v = 0 if v is None else v
            if self.unsure:
                self.unsure.pop(k, None)
            self.put(k, v)
        self._done(k)

    def _spread(self, k, f: Formula, v):
        """A list formula fills its area; a new kind of list formula takes the room it needs."""
        si, r, c = k
        v = v if v.__class__ is Arr else Arr(1, 1, [v])
        r1, c1, r2, c2 = f.area
        if f.dyn and (r2 - r1 + 1, c2 - c1 + 1) != (v.h, v.w):
            old = {(i, j) for i in range(r1, r2 + 1) for j in range(c1, c2 + 1)}
            want = [(i, j) for i in range(r1, r1 + v.h) for j in range(c1, c1 + v.w) if (i, j) not in old]
            full = any((si, i, j) in self.forms or self._raw(si, i, j) not in (None, "") for i, j in want)
            if full:
                v = Arr(1, 1, [Err("#SPILL!")])
            for i, j in old:
                if i - r1 >= v.h or j - c1 >= v.w:
                    self.put((si, i, j), None)
            f.area = (r1, c1, r1 + v.h - 1, c1 + v.w - 1)
            self.spill = [y for y in self.spill if y[-1] != k]
            if v.h * v.w > 1:
                self.spill.append((si, *f.area, k))
            self.late |= {(si, i, j) for i, j in want}
            r2, c2 = f.area[2:]
        for i in range(r1, r2 + 1):
            for j in range(c1, c2 + 1):
                a, b = (i - r1 if v.h > 1 else 0), (j - c1 if v.w > 1 else 0)
                y = v.v[a * v.w + b] if a < v.h and b < v.w else Err("#N/A")
                self.put((si, i, j), 0 if y is None else y)
                self.unsure.pop((si, i, j), None)

    def _raw(self, si, r, c):
        v = self.cols.get((si, c))
        if v is not None:
            return v[r] if r < len(v) else None
        x = self.book.sheets[si].cell(r, c)
        return x.v if x else None

    # ---------- after a change
    def touch(self, cells) -> None:
        """These cells have a new value or formula: mark all that hangs on them."""
        self._spread_dirty(cells)

    def _spread_dirty(self, cells):
        if not cells:
            return
        self.links()
        seen, wave = set(), set(cells)
        while wave:
            by: dict = {}
            nxt = set()
            for k in wave:
                nxt |= self.at.get(k, set())
                by.setdefault((k[0], k[2]), []).append(k[1])
            for (si, c), rows in by.items():
                lst = self.over.get((si, c))
                if lst:
                    lo, hi = min(rows), max(rows)
                    few = len(rows) < 4
                    rs = rows if few else None
                    for r1, r2, k in lst:
                        if r1 <= hi and r2 >= lo and k not in seen and (not few or any(r1 <= r <= r2 for r in rs)):
                            nxt.add(k)
                for r1, c1, r2, c2, k in self.wides.get(si, ()):
                    if c1 <= c <= c2 and any(r1 <= r <= r2 for r in rows):
                        nxt.add(k)
            nxt -= seen
            seen |= nxt
            wave = set(nxt)
            for k in nxt:
                self.soil(k)
                f = self.forms.get(k)
                if f and f.area:
                    r1, c1, r2, c2 = f.area
                    wave |= {(k[0], r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)}

    def soil(self, k):
        self.dirty.setdefault((k[0], k[2]), set()).add(k[1])
        self.unsure.pop(k, None)

    def settle(self, budget: float | None = BUDGET) -> dict:
        """Work out all that is stale. {cell: value} of what is new."""
        self.until = time.monotonic() + budget if budget else None
        try:
            for _ in range(20):
                while self.dirty:
                    si, c = min(self.dirty)
                    self.run([(si, r, c) for r in sorted(self.dirty[(si, c)])])
                if not self.late:
                    break
                more, self.late = self.late, set()
                self._spread_dirty(more)
        finally:
            self.until = None
        return self.new

    def stale(self, every_one: bool):
        """What the file itself says is not fresh: no value, "work out on opening" (ca), the day of today; or all of it."""
        old = set(self.vol) if not every_one else set(self.forms)
        for k in self.forms if not every_one else ():
            x = self.book.sheets[k[0]].cell(k[1], k[2])
            if x.v is None or (x.fa and x.fa.get("ca") in ("1", "true")):
                old.add(k)
        for k in old:
            self.soil(k)
        if len(old) < len(self.forms):
            self._spread_dirty(old)

    def assign(self, k, v, f: Formula | None = None):
        """A cell has a new content."""
        self.remove(k)
        self.new.pop(k, None)
        self.unsure.pop(k, None)
        d = self.dirty.get((k[0], k[2]))
        if d:
            d.discard(k[1])
            if not d:
                del self.dirty[(k[0], k[2])]
        self.put(k, v)
        del self.new[k]
        if f:
            self.add(k, f)
            self.soil(k)
            if f.area:
                self._spread_dirty({(k[0], r, c) for r in range(f.area[0], f.area[2] + 1) for c in range(f.area[1], f.area[3] + 1)})

    def flushed(self):
        self.new = {}

    def once(self, si, r, c, f: str, arr: bool = False, dr: int = 0, dc: int = 0):
        """The value of a formula that is not in a cell (a rule of a colour, a list of choices). (r, c) is where its text belongs."""
        k = (si, f, arr, r, c, "once")
        g = self.made.get(k)
        if g is None:
            m = Maker(self.book, si, r, c, arr)
            n = tree(f)
            g = self.made[k] = m.range(n, True) if arr else m.value(n, False)
        try:
            return g(X(self, si, r + dr, c + dc, dr, dc))
        except Bad as e:
            return e.err

    def typed(self, si, r, c, f: str):
        """A formula a person types: (does it give a list, is it known). New Excel lets such a formula run over."""
        form = Formula(f, arr=True)
        self._make((si, r, c), form)
        if form.fn is None:
            return False, form.why
        if any(t[:-1] in SPILLS for k, t in tokens(shown(f)) if k == "fn"):
            return True, None
        if not re.search(r"[:\[{]", f):
            return False, None
        x = X(self, si, r, c)
        try:
            v = form.fn(x)
        except Bad:
            return x.lift, None
        except Unknown as e:
            return False, str(e)
        except (RecursionError, MemoryError, ArithmeticError, ValueError, IndexError, AttributeError, TypeError):
            return False, None
        return x.lift or (hasattr(v, "flat") and v.h * v.w > 1), None


def _raise(e):
    raise e


def _refs(book, si, f: str) -> list:
    """What an unknown formula reads, so that it is marked when that changes."""
    out = []
    for k, t in tokens(f):
        if k == "ref":
            s, r = split(t)
            i = si if s is None else book.index(s)
            if i >= 0:
                out.append((i, parse(r)))
        elif k in ("name", "tab"):
            m = Maker(book, si, 1, 1)
            try:
                m.range((k, t), False)
            except (Unknown, Bad):
                continue
            out += m.refs
    return out


GIVES_DATE = {"DATE", "TODAY", "EDATE", "EOMONTH", "WORKDAY", "DATEVALUE"}


def format_for(f: str, look) -> str | None:
    """The number format Excel gives a cell by itself when a formula is typed into it. look(ref) -> the format of a cell."""
    first = re.match(r"([A-Z.]+)\(", shown(f).upper())
    if first and first[1] in GIVES_DATE:
        return "yyyy/m/d"
    if first and first[1] == "NOW":
        return "yyyy/m/d h:mm"
    if first and first[1] not in ("SUM", "AVERAGE", "MIN", "MAX", "SUMIF", "SUMIFS", "AVERAGEIF", "AVERAGEIFS", "MAXIFS", "MINIFS", "ROUND", "MEDIAN", "LARGE", "SMALL", "IF", "IFERROR"):
        return None
    refs = [t for k, t in tokens(f) if k == "ref"]
    if not refs:
        return None
    s, r = split(refs[0])
    a = parse(r)[0]
    code = look(s, a[1][1] or 1, a[0][1] or 1) if a[0][1] else None
    if not code or code in ("General", "@"):
        return None
    if is_date(code) and len(refs) > 1 and "-" in f:
        return None
    return code


__all__ = ["Broken", "Engine", "Formula", "Unknown", "colnum", "format_for", "tables"]
