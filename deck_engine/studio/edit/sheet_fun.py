"""The functions of the evaluator, as Excel does them. A function that is not here is never guessed: the cell keeps its last value and is
marked (sheet_calc.Unknown)."""
from __future__ import annotations

import datetime as dt
import math
import re
from bisect import bisect_right

from .sheet_book import Err
from .sheet_show import day, half_up, plain, serial, show, typed


class Bad(Exception):
    """An Excel error value on its way up; IFERROR catches it."""

    def __init__(self, code):
        super().__init__(code)
        self.err = code if isinstance(code, Err) else Err(code)


class Unknown(Exception):
    """Excel can work this out, this evaluator cannot."""


class Arr:
    """Values in rows and columns (row by row in one list)."""
    __slots__ = ("h", "w", "v")

    def __init__(self, h, w, v):
        self.h, self.w, self.v = h, w, v

    def flat(self):
        return self.v

    def arr(self):
        return self

    def row(self, i):
        return self.v[i * self.w:(i + 1) * self.w]

    def at(self, i, j):
        return self.v[i * self.w + j] if i < self.h and j < self.w else None

    def part(self, i, j, h, w):
        return Arr(h, w, [self.at(a, b) for a in range(i, i + h) for b in range(j, j + w)])

    def like(self, h, w):
        return self


def num(v):
    if v is None:
        return 0
    if v is True or v is False:
        return int(v)
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, Err):
        raise Bad(v)
    if isinstance(v, str):
        x = typed(v)[0] if v.strip() and not v.startswith("'") else None
        if isinstance(x, (int, float)) and not isinstance(x, bool):
            return x
        raise Bad("#VALUE!")
    return num(one(v))


def one(v):
    """A single value of something that may be a range with one cell."""
    if isinstance(v, Arr) or hasattr(v, "flat"):
        a = v.flat()
        if len(a) == 1:
            return a[0]
        if not a:
            return None
        raise Bad("#VALUE!")
    return v


def txt(v) -> str:
    if v is None:
        return ""
    if v is True or v is False:
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return plain(v)
    if isinstance(v, Err):
        raise Bad(v)
    return v if isinstance(v, str) else txt(one(v))


def truth(v) -> bool:
    if isinstance(v, str):
        if v.upper() in ("TRUE", "FALSE"):
            return v.upper() == "TRUE"
        raise Bad("#VALUE!")
    return bool(num(v))


def nums(args, text_ok=True):
    """The numbers of an aggregate: text and TRUE inside a range do not count, an error does."""
    out = []
    for a in args:
        if hasattr(a, "flat"):
            for x in a.flat():
                if x.__class__ is int or x.__class__ is float:
                    out.append(x)
                elif x.__class__ is Err:
                    raise Bad(x)
        elif a is not None:
            out.append(num(a))
        else:
            out.append(0)
    return out


def every(args):
    for a in args:
        if hasattr(a, "flat"):
            yield from a.flat()
        else:
            yield a


def rank(v) -> int:
    return 0 if isinstance(v, (int, float)) and not isinstance(v, bool) else 1 if isinstance(v, str) else 2


def cmp(a, b) -> int:
    if isinstance(a, Err):
        raise Bad(a)
    if isinstance(b, Err):
        raise Bad(b)
    if a is None:
        a = "" if isinstance(b, str) else False if isinstance(b, bool) else 0
    if b is None:
        b = "" if isinstance(a, str) else False if isinstance(a, bool) else 0
    if (ra := rank(a)) != (rb := rank(b)):
        return -1 if ra < rb else 1
    if ra == 1:
        a, b = a.lower(), b.lower()
    elif a != b and ra == 0 and abs(a - b) <= 1e-13 * max(abs(a), abs(b)) and f"{a:.15g}" == f"{b:.15g}":
        return 0
    return (a > b) - (a < b)


def wild(p: str):
    """A pattern with * ? ~ as a regular expression, or None when it has none."""
    if not any(c in p for c in "*?~"):
        return None
    out, i = "", 0
    while i < len(p):
        c = p[i]
        if c == "~" and i + 1 < len(p):
            i += 1
            out += re.escape(p[i])
        else:
            out += ".*" if c == "*" else "." if c == "?" else re.escape(c)
        i += 1
    return re.compile(out + r"\Z", re.I | re.S)


def key(v):
    """What an equal search compares: 5 and "5" are the same, letters have no case."""
    if v is None or v.__class__ is bool or v.__class__ is Err:
        return v if v is None else ("x", str(v))
    if v.__class__ is str:
        try:
            return float(v) if v and (v[-1].isdigit() or v[-1] in ".% ") and v.strip() else v.lower()
        except ValueError:
            return v.lower()
    return float(v)


def crit(c):
    """A criterion of COUNTIF and its family: ("eq", key) that an index can answer, or a test."""
    c = one(c)
    if isinstance(c, Err):
        return lambda x: x is c
    if c is None:
        return ("eq", 0.0)
    if not isinstance(c, str):
        return ("eq", key(c))
    m = re.match(r"(<=|>=|<>|<|>|=)?(.*)", c, re.S)
    op, t = m[1], m[2]
    v = typed(t)[0] if t and not t.startswith("'") else t
    if v is None:
        v = ""
    if op in (None, "=", "<>"):
        neg = op == "<>"
        if t == "":
            if op is None:
                return lambda x: x is None or x == ""
            return (lambda x: x is not None) if neg else (lambda x: x is None)
        if isinstance(v, str) and (w := wild(v)):
            return (lambda x: not (isinstance(x, str) and w.match(x))) if neg else (lambda x: isinstance(x, str) and w.match(x) is not None)
        k = key(v)
        return (lambda x: key(x) != k) if neg else ("eq", k)
    if isinstance(v, bool) or (isinstance(v, str) and t == ""):
        return lambda x: False
    test = {"<": lambda n: n < 0, "<=": lambda n: n <= 0, ">": lambda n: n > 0, ">=": lambda n: n >= 0}[op]
    if isinstance(v, str):
        return lambda x: isinstance(x, str) and test(cmp(x, v))
    return lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and test(cmp(x, v))


def picks(pairs) -> list[int]:
    """Positions (row by row) at which every range meets its criterion."""
    rngs = pairs[::2]
    if len({(r.h, r.w) for r in rngs}) > 1:
        raise Bad("#VALUE!")
    got, tests = None, []
    for r, c in zip(rngs, pairs[1::2], strict=True):
        t = crit(c)
        if isinstance(t, tuple):
            ix = r.find(t[1]) if hasattr(r, "find") else None
            if ix is not None:
                got = ix if got is None else [i for i in got if i in set(ix)] if len(got) > 50 and len(ix) < 50 else sorted(set(got) & set(ix))
                continue
            k = t[1]
            tests.append((r, lambda x, k=k: key(x) == k))
        else:
            tests.append((r, t))
    if got is None:
        most = max(len(r.flat()) for r in rngs)
        if any(r.h * r.w > most for r in rngs):             # what lies below the last used cell is empty
            if all(t(None) for _, t in tests):
                raise Unknown("counts empty cells of whole columns")
        got = range(most)
    for r, t in tests:
        v = r.flat()
        n = len(v)
        got = [i for i in got if t(v[i] if i < n else None)]
    return list(got)


def aligned(r, like, got):
    v = r.flat() if (r.h, r.w) == (like.h, like.w) else r.like(like.h, like.w).flat()
    return [v[i] for i in got if i < len(v)]


def picked_nums(r, like, got):
    out = []
    for x in aligned(r, like, got):
        if x.__class__ is Err:
            raise Bad(x)
        if x.__class__ is int or x.__class__ is float:
            out.append(x)
    return out


def avg(v):
    if not v:
        raise Bad("#DIV/0!")
    return sum(v) / len(v)


def var(v, k):
    if len(v) <= k:
        raise Bad("#DIV/0!")
    m = sum(v) / len(v)
    return sum((x - m) ** 2 for x in v) / (len(v) - k)


def ints(v) -> int:
    return math.floor(num(v))


def ROUND(x, n=0):
    x, n = num(x), int(num(n))
    if x == 0 or n > 15:
        return x
    v = float(half_up(x, n)) if n >= 0 else float(half_up(x / 10 ** -n, 0)) * 10 ** -n
    return int(v) if v == int(v) and abs(v) < 1e15 else v


def _cutto(x, n, up):
    x, n = num(x), int(num(n))
    s = abs(x) * 10.0 ** n
    s = float(f"{s:.14g}")
    v = (math.ceil(s) if up else math.floor(s)) / 10.0 ** n
    return math.copysign(v, x) if v else 0


def MOD(a, b):
    a, b = num(a), num(b)
    if b == 0:
        raise Bad("#DIV/0!")
    r = a - b * math.floor(a / b)
    return 0 if abs(r) < 1e-15 * abs(a) else r


def _multiple(x, s, f):
    x, s = num(x), num(s)
    if s == 0:
        return 0
    if x > 0 > s:
        raise Bad("#NUM!")
    v = f(float(f"{x / s:.14g}")) * s
    return float(f"{v:.15g}")


def MROUND(x, m):
    x, m = num(x), num(m)
    if m == 0:
        return 0
    if x * m < 0:
        raise Bad("#NUM!")
    return float(f"{math.floor(float(f'{x / m:.14g}') + .5) * m:.15g}")


def power(a, b):
    a, b = num(a), num(b)
    if a == 0 and b == 0:
        raise Bad("#NUM!")
    if a == 0 and b < 0:
        raise Bad("#DIV/0!")
    try:
        v = a ** b
    except OverflowError:
        raise Bad("#NUM!") from None
    if isinstance(v, complex) or abs(v) > 1.7e308:
        raise Bad("#NUM!")
    return v


def _dom(f):
    def g(*a):
        try:
            return f(*[num(x) for x in a])
        except (ValueError, OverflowError):
            raise Bad("#NUM!") from None
        except ZeroDivisionError:
            raise Bad("#DIV/0!") from None
    return g


def kth(v, k, big):
    v, k = sorted(nums([v]), reverse=big), ints(k)
    if not 1 <= k <= len(v):
        raise Bad("#NUM!")
    return v[k - 1]


def percentile(r, p, exc=False):
    v, p = sorted(nums([r])), num(p)
    n = len(v)
    if not n or not 0 <= p <= 1:
        raise Bad("#NUM!")
    x = p * (n + 1) - 1 if exc else p * (n - 1)
    if x < 0 or x > n - 1:
        raise Bad("#NUM!")
    i = math.floor(x)
    return v[i] + (v[min(i + 1, n - 1)] - v[i]) * (x - i)


def rank_of(x, r, asc=0, mean=False):
    x, v = num(x), nums([r])
    if not any(cmp(x, y) == 0 for y in v):
        raise Bad("#N/A")
    up = truth(asc)
    n = 1 + sum((y < x) if up else (y > x) for y in v)
    return n + (sum(cmp(x, y) == 0 for y in v) - 1) / 2 if mean else n


def mode(*a):
    v = nums(a)
    best = max(v, key=lambda x: (v.count(x), -v.index(x)), default=None)
    if best is None or v.count(best) < 2:
        raise Bad("#N/A")
    return best


def pairs_xy(a, b):
    x, y = a.flat(), b.flat()
    if a.h * a.w != b.h * b.w:
        raise Bad("#N/A")
    p = [(i, j) for i, j in zip(x, y, strict=False) if rank(i) == 0 and rank(j) == 0 and i is not None and j is not None]
    if not p:
        raise Bad("#DIV/0!")
    return p


def fit(ys, xs):
    p = pairs_xy(xs, ys)
    mx, my = sum(x for x, _ in p) / len(p), sum(y for _, y in p) / len(p)
    sxx = sum((x - mx) ** 2 for x, _ in p)
    if not sxx:
        raise Bad("#DIV/0!")
    k = sum((x - mx) * (y - my) for x, y in p) / sxx
    return k, my - k * mx


def correl(a, b):
    p = pairs_xy(a, b)
    mx, my = sum(x for x, _ in p) / len(p), sum(y for _, y in p) / len(p)
    d = math.sqrt(sum((x - mx) ** 2 for x, _ in p) * sum((y - my) ** 2 for _, y in p))
    if not d:
        raise Bad("#DIV/0!")
    return sum((x - mx) * (y - my) for x, y in p) / d


# ---------- looking up

def exact(vals, v, rng=None, wildcards=True, back=False):
    v = one(v)
    if isinstance(v, Err):
        raise Bad(v)
    if v is None:
        v = 0
    w = wild(v) if wildcards and isinstance(v, str) else None
    if w:
        it = range(len(vals))
        return next((i for i in (reversed(it) if back else it) if isinstance(vals[i], str) and w.match(vals[i])), None)
    ix = rng.find(key(v)) if rng is not None and hasattr(rng, "find") else None
    it = ix if ix is not None else range(len(vals))
    rv = rank(v)
    return next((i for i in (reversed(it) if back else it) if vals[i] is not None and not isinstance(vals[i], Err) and rank(vals[i]) == rv and cmp(vals[i], v) == 0), None)


def nearest(vals, v, up=False):
    """The last place that is not above v (sorted rising), or not below (up: sorted falling). Not sorted: Excel's own search gives odd answers, so none is given."""
    v = one(v)
    if isinstance(v, Err):
        raise Bad(v)
    v = 0 if v is None else v
    rv = rank(v)
    at = [i for i, x in enumerate(vals) if x is not None and not isinstance(x, Err) and rank(x) == rv]
    xs = [vals[i].lower() if rv == 1 else vals[i] for i in at]
    if up:
        if any(a < b for a, b in zip(xs, xs[1:], strict=False)):
            raise Unknown("a search in a list that is not sorted")
        n = sum(cmp(vals[i], v) >= 0 for i in at)
    else:
        if any(a > b for a, b in zip(xs, xs[1:], strict=False)):
            raise Unknown("a search in a list that is not sorted")
        n = bisect_right(xs, v.lower() if rv == 1 else v)
    return at[n - 1] if n else None


def MATCH(v, r, kind=1):
    if r.h != 1 and r.w != 1:
        raise Bad("#N/A")
    k = num(kind)
    i = exact(r.flat(), v, r) if k == 0 else nearest(r.flat(), v, k < 0)
    if i is None:
        raise Bad("#N/A")
    return i + 1


def vlookup(v, t, n, near, across=False):
    n = ints(n)
    if n < 1:
        raise Bad("#VALUE!")
    if n > (t.h if across else t.w):
        raise Bad("#REF!")
    first = t.part(0, 0, 1, t.w) if across else t.part(0, 0, t.h, 1)
    i = nearest(first.flat(), v) if near is None or truth(near) else exact(first.flat(), v, first)
    if i is None:
        raise Bad("#N/A")
    return zero(t.at(n - 1, i) if across else t.at(i, n - 1))


def zero(v):
    """A look at an empty cell gives 0."""
    return 0 if v is None else v


def LOOKUP(v, a, b=None):
    if b is None:
        if a.w > a.h:
            a, b = a.part(0, 0, 1, a.w), a.part(a.h - 1, 0, 1, a.w)
        else:
            a, b = a.part(0, 0, a.h, 1), a.part(0, a.w - 1, a.h, 1)
    vals = a.flat()
    x = one(v)
    # LOOKUP(2, 1/(...), ...): errors do not count and the last number wins
    hits = [i for i, y in enumerate(vals) if rank(y) == 0 and y is not None and not isinstance(y, Err)] if rank(x) == 0 else []
    i = hits[-1] if hits and all(vals[k] < x for k in hits) else nearest(vals, x)
    if i is None:
        raise Bad("#N/A")
    return zero(b.flat()[i])


def XLOOKUP(v, a, b, missing=None, mode=0, way=1):
    i = xmatch(v, a, mode, way)
    if i is None:
        if missing is None:
            raise Bad("#N/A")
        return missing
    if a.w == 1:
        return zero(b.at(i, 0)) if b.w == 1 else Arr(1, b.w, [zero(b.at(i, j)) for j in range(b.w)])
    return zero(b.at(0, i)) if b.h == 1 else Arr(b.h, 1, [zero(b.at(j, i)) for j in range(b.h)])


def xmatch(v, a, mode=0, way=1):
    mode, way, vals = int(num(mode)), int(num(way)), a.flat()
    if way not in (1, -1):
        raise Unknown("binary search")
    i = exact(vals, v, a, mode == 2, way < 0)
    if i is None and mode in (1, -1):
        x = one(v)
        ok = [k for k, y in enumerate(vals) if y is not None and not isinstance(y, Err) and rank(y) == rank(x) and (cmp(y, x) > 0) == (mode > 0)]
        i = (min if mode > 0 else max)(ok, key=lambda k: vals[k].lower() if isinstance(vals[k], str) else vals[k], default=None)
    return i


def INDEX(r, i=None, j=None):
    i, j = (0 if i is None else ints(i)), (None if j is None else ints(j))
    if j is None:
        if r.h == 1 and r.w > 1:
            i, j = 1, i
        else:
            j = 0 if r.w > 1 else 1
    if i < 0 or j < 0:
        raise Bad("#VALUE!")
    if i > r.h or j > r.w:
        raise Bad("#REF!")
    if i and j:
        return r.part(i - 1, j - 1, 1, 1)
    return r.part(i - 1 if i else 0, j - 1 if j else 0, 1 if i else r.h, 1 if j else r.w)


# ---------- lists that spill

def _rows(a):
    a = a.arr()
    return [a.row(i) for i in range(a.h)]


def _arr(rows):
    if not rows or not rows[0]:
        raise Bad("#CALC!")
    return Arr(len(rows), len(rows[0]), [x for r in rows for x in r])


def UNIQUE(a, across=False, once=False):
    if truth(across):
        raise Unknown("UNIQUE by columns")
    seen, out = {}, []
    for r in _rows(a):
        k = tuple(x.lower() if isinstance(x, str) else ("b", x) if isinstance(x, bool) else x for x in r)
        if k not in seen:
            out.append(r)
        seen[k] = seen.get(k, 0) + 1
    if truth(once):
        out = [r for r in out if seen[tuple(x.lower() if isinstance(x, str) else ("b", x) if isinstance(x, bool) else x for x in r)] == 1]
    return _arr([[zero(x) for x in r] for r in out])


def order_key(v):
    return (3, 0) if v is None else (2, int(v)) if isinstance(v, bool) else (0, v) if isinstance(v, (int, float)) else (1, v.lower()) if isinstance(v, str) else (4, 0)


def sort_rows(rows, keys):
    """keys: [(function row -> value, falling)]; empty cells always come last."""
    for f, down in reversed(keys):
        full, empty = [r for r in rows if f(r) is not None], [r for r in rows if f(r) is None]
        rows = sorted(full, key=lambda r: order_key(f(r)), reverse=down) + empty
    return rows


def SORT(a, by=1, order=1, across=False):
    if truth(across) or hasattr(by, "flat"):
        raise Unknown("SORT by several columns")
    i = ints(by) - 1
    if not 0 <= i < a.w:
        raise Bad("#VALUE!")
    return _arr([[zero(x) for x in r] for r in sort_rows(_rows(a), [(lambda r: r[i], num(order) < 0)])])


def SORTBY(a, *by):
    rows = list(zip(_rows(a), *[b.arr().v for b in by[::2]], strict=True))
    keys = [(lambda r, k=k: r[k + 1], num(by[2 * k + 1]) < 0 if 2 * k + 1 < len(by) else False) for k in range((len(by) + 1) // 2)]
    return _arr([[zero(x) for x in r[0]] for r in sort_rows(rows, keys)])


def FILTER(a, keep, empty=None):
    a, k = a.arr(), keep.arr()
    if k.h == a.h and k.w == 1:
        out = [a.row(i) for i in range(a.h) if truth(k.v[i])]
        if out:
            return _arr([[zero(x) for x in r] for r in out])
    elif k.w == a.w and k.h == 1:
        cols = [j for j in range(a.w) if truth(k.v[j])]
        if cols:
            return _arr([[zero(a.v[i * a.w + j]) for j in cols] for i in range(a.h)])
    else:
        raise Bad("#VALUE!")
    if empty is None:
        raise Bad("#CALC!")
    return empty


def SEQUENCE(h, w=1, start=1, step=1):
    h, w = ints(h), ints(1 if w is None else w)
    if h < 1 or w < 1 or h * w > 200000:
        raise Bad("#CALC!")
    s, d = num(start), num(step)
    return Arr(h, w, [s + d * i for i in range(h * w)])


def SUMPRODUCT(*a):
    a = [x if hasattr(x, "flat") else Arr(1, 1, [x]) for x in a]
    if len({(x.h, x.w) for x in a}) > 1:
        raise Bad("#VALUE!")
    total = 0
    for row in zip(*[x.flat() for x in a], strict=False):
        p = 1
        for x in row:
            if x.__class__ is Err:
                raise Bad(x)
            p *= x if x.__class__ is int or x.__class__ is float else 0
        total += p
    return total


# ---------- text

def TEXT(v, f):
    f = txt(f)
    if isinstance(v, str):
        x = typed(v)[0]
        v = x if isinstance(x, (int, float)) and not isinstance(x, bool) else v
    if isinstance(v, bool):
        return txt(v)
    if re.search(r"(?i)\[(dbnum|natnum)", f):
        raise Unknown("Chinese numerals")
    return show(0 if v is None else v, f if f.lower() != "general" else "General")[0] if f else ""


def VALUE(v):
    return num(v)


def SUBSTITUTE(t, a, b, n=None):
    t, a, b = txt(t), txt(a), txt(b)
    if not a:
        return t
    if n is None:
        return t.replace(a, b)
    n, at = ints(n), -1
    for _ in range(n):
        at = t.find(a, at + 1)
        if at < 0:
            return t
    return t[:at] + b + t[at + len(a):]


def _find(a, t, start=1, wildcards=False):
    a, t, s = txt(a), txt(t), ints(1 if start is None else start)
    if s < 1 or s > len(t) + 1:
        raise Bad("#VALUE!")
    if wildcards:
        w = wild(a)
        if w:
            m = re.compile(w.pattern[:-2], re.I | re.S).search(t, s - 1)
            i = m.start() if m else -1
        else:
            i = t.lower().find(a.lower(), s - 1)
    else:
        i = t.find(a, s - 1)
    if i < 0:
        raise Bad("#VALUE!")
    return i + 1


def count_of(n, least=0) -> int:
    n = ints(n)
    if n < least:
        raise Bad("#VALUE!")
    return n


def TEXTJOIN(sep, skip, *a):
    v = [txt(x) for x in every(a)]
    return txt(sep).join([x for x in v if x] if truth(skip) else v)


def _around(t, d, n, after):
    t, d, n = txt(t), txt(d), ints(1 if n is None else n)
    parts = t.split(d) if d else [t]
    if n == 0 or abs(n) >= len(parts):
        raise Bad("#N/A")
    n = n if n > 0 else len(parts) + n
    return d.join(parts[n:] if after else parts[:n])


# ---------- dates

def _d(v):
    n = num(v)
    if n < 0 or n >= 2958466:
        raise Bad("#NUM!")
    return day(n)


def DATE(y, m, d):
    y, m, d = ints(y), ints(m), ints(d)
    y += 1900 if 0 <= y < 1900 else 0
    try:
        n = serial(y, m, d)
    except (ValueError, OverflowError):
        raise Bad("#NUM!") from None
    if n < 0:
        raise Bad("#NUM!")
    return n


def EDATE(v, k, end=False):
    y, m, d, _ = _d(v)
    k = int(num(k))
    first = serial(y, m + k, 1)
    last = serial(y, m + k + 1, 1) - 1
    if first < 0:
        raise Bad("#NUM!")
    return last if end else min(first + d - 1, last)


def _clock(v):
    v = num(v)
    s = int(half_up((v - math.floor(v)) * 86400, 0)) % 86400
    return s // 3600, s // 60 % 60, s % 60


def WEEKDAY(v, kind=1):
    w, k = _d(v)[3], ints(1 if kind is None else kind)          # 0 = Monday
    if k == 1:
        return (w + 1) % 7 + 1
    if k == 2:
        return w + 1
    if k == 3:
        return w
    if 11 <= k <= 17:
        return (w - (k - 11)) % 7 + 1
    raise Bad("#NUM!")


def WEEKNUM(v, kind=1):
    k = ints(1 if kind is None else kind)
    if k == 21:
        return iso(v)
    first = {1: 6, 2: 0, 17: 6}.get(k, k - 11 if 11 <= k <= 16 else None)     # the day a week starts, 0 = Monday
    if first is None:
        raise Bad("#NUM!")
    y, _, _, _ = _d(v)
    jan = serial(y, 1, 1)
    lead = (_d(jan)[3] - first) % 7
    return (math.floor(num(v)) - jan + lead) // 7 + 1


def iso(v):
    y, m, d, _ = _d(v)
    return dt.date(y, m, d).isocalendar()[1]


def DATEDIF(a, b, unit):
    a, b, u = math.floor(num(a)), math.floor(num(b)), txt(unit).upper()
    if a > b:
        raise Bad("#NUM!")
    (y1, m1, d1, _), (y2, m2, d2, _) = _d(a), _d(b)
    months = (y2 - y1) * 12 + m2 - m1 - (d2 < d1)
    if u == "D":
        return b - a
    if u in ("M", "Y", "YM"):
        return months if u == "M" else months // 12 if u == "Y" else months % 12
    if u == "YD":
        x = serial(y2, m1, d1)
        return b - (x if x <= b else serial(y2 - 1, m1, d1))
    raise Unknown("DATEDIF MD") if u == "MD" else Bad("#NUM!")


def _free(hol):
    return {math.floor(x) for x in nums([hol])} if hol is not None else set()


def NETWORKDAYS(a, b, hol=None):
    a, b, off = math.floor(num(a)), math.floor(num(b)), _free(hol)
    lo, hi = min(a, b), max(a, b)
    if hi - lo > 400000:
        raise Unknown("a very long time")
    n = sum(1 for x in range(lo, hi + 1) if day(x)[3] < 5 and x not in off)
    return n if a <= b else -n


def WORKDAY(a, n, hol=None):
    x, n, off = math.floor(num(a)), int(num(n)), _free(hol)
    if abs(n) > 100000:
        raise Unknown("a very long time")
    s = 1 if n > 0 else -1
    while n:
        x += s
        if day(x)[3] < 5 and x not in off:
            n -= s
    return x


def pmt(rate, n, pv, fv=0, kind=0):
    r, n, pv, fv, k = num(rate), num(n), num(pv), num(fv), num(kind)
    if r == 0:
        return -(pv + fv) / n
    q = (1 + r) ** n
    return -(pv * q + fv) * r / ((1 + r * k) * (q - 1))


def fv(rate, n, p, pv=0, kind=0, back=False):
    r, n, p, pv, k = num(rate), num(n), num(p), num(pv), num(kind)
    if r == 0:
        return -(pv + p * n)
    q = (1 + r) ** n
    if back:
        return -(pv + p * (1 + r * k) * (q - 1) / r) / q
    return -(pv * q + p * (1 + r * k) * (q - 1) / r)


def npv(rate, *a):
    r = num(rate)
    return sum(x / (1 + r) ** (i + 1) for i, x in enumerate(nums(a)))


def _now():
    n = dt.datetime.now()
    return serial(n.year, n.month, n.day), n


def _type(v):
    return 64 if hasattr(v, "flat") and v.h * v.w > 1 else 1 if v is None else 4 if isinstance(v, bool) else 1 if isinstance(v, (int, float)) else 2


def count_all(a):
    """Of whole columns only the used part is read: the rest is empty."""
    return sum(1 for x in every(a) if x is not None)


def blanks(a):
    v = a.flat()
    return a.h * a.w - len(v) + sum(1 for x in v if x is None or x == "")


def minmax(f):
    def g(*a):
        v = nums(a)
        return f(v) if v else 0
    return g


def ifs(f):
    def g(r, *p):
        return f(picked_nums(r, p[0], picks(p)))
    return g


def one_if(f):
    def g(r, c, s=None):
        return f(picked_nums(r if s is None else s, r, picks((r, c))))
    return g


def fact(n):
    n = ints(n)
    if not 0 <= n <= 170:
        raise Bad("#NUM!")
    return math.factorial(n)


def comb(n, k):
    n, k = ints(n), ints(k)
    if n < 0 or k < 0 or k > n:
        raise Bad("#NUM!")
    return math.comb(n, k)


def _is(test):
    return lambda v: test(v)


def _char(n):
    n = ints(n)
    if not 1 <= n <= 255:
        raise Bad("#VALUE!")
    return bytes([n]).decode("cp1252", "replace")


def _code(t):
    t = txt(t)
    if not t:
        raise Bad("#VALUE!")
    try:
        return t[0].encode("cp1252")[0]
    except UnicodeEncodeError:
        raise Unknown("CODE of a Chinese sign depends on the computer") from None


def _numbervalue(t, dot=".", group=","):
    s = txt(t).replace(" ", "").replace(txt(group), "").replace(txt(dot), ".")
    n = len(s) - len(s.rstrip("%"))
    try:
        return float(s.rstrip("%") or 0) / 100 ** n
    except ValueError:
        raise Bad("#VALUE!") from None


def _logic(f):
    def g(*a):
        v = []
        for x in a:
            if hasattr(x, "flat"):
                for y in x.flat():
                    if isinstance(y, Err):
                        raise Bad(y)
                    if y is not None and not isinstance(y, str):
                        v.append(bool(y))
            else:
                v.append(truth(x))
        if not v:
            raise Bad("#VALUE!")
        return f(v)
    return g


def _div(a, b):
    a, b = num(a), num(b)
    if b == 0:
        raise Bad("#DIV/0!")
    return int(a / b)


# name: (function, what each argument is: v a value, r a range or a list as it stands; the last letter stands for all that follow, or what is after ~ comes
# again and again; + means arrays inside)
F = {
    "SUM": (lambda *a: sum(nums(a)), "r"), "AVERAGE": (lambda *a: avg(nums(a)), "r"), "MIN": (minmax(min), "r"), "MAX": (minmax(max), "r"),
    "COUNT": (lambda *a: sum(1 for x in a for y in (x.flat() if hasattr(x, "flat") else [x]) if (rank(y) == 0 and y is not None) or (not hasattr(x, "flat") and _countable(y))), "r"),
    "COUNTA": (lambda *a: count_all(a), "r"), "COUNTBLANK": (blanks, "r"), "PRODUCT": (lambda *a: math.prod(v) if (v := nums(a)) else 0, "r"),
    "SUMSQ": (lambda *a: sum(x * x for x in nums(a)), "r"), "SUMPRODUCT": (SUMPRODUCT, "r+"),
    "SUMIF": (one_if(sum), "rvr"), "AVERAGEIF": (one_if(avg), "rvr"), "COUNTIF": (lambda r, c: len(picks((r, c))), "rv"),
    "SUMIFS": (ifs(sum), "r~rv"), "AVERAGEIFS": (ifs(avg), "r~rv"), "MAXIFS": (ifs(lambda v: max(v, default=0)), "r~rv"), "MINIFS": (ifs(lambda v: min(v, default=0)), "r~rv"),
    "COUNTIFS": (lambda *p: len(picks(p)), "~rv"),
    "MEDIAN": (lambda *a: percentile(Arr(1, 1, nums(a)), .5), "r"), "MODE": (mode, "r"), "MODE.SNGL": (mode, "r"),
    "STDEV": (lambda *a: math.sqrt(var(nums(a), 1)), "r"), "STDEV.S": (lambda *a: math.sqrt(var(nums(a), 1)), "r"), "STDEVP": (lambda *a: math.sqrt(var(nums(a), 0)), "r"),
    "STDEV.P": (lambda *a: math.sqrt(var(nums(a), 0)), "r"), "VAR": (lambda *a: var(nums(a), 1), "r"), "VAR.S": (lambda *a: var(nums(a), 1), "r"),
    "VARP": (lambda *a: var(nums(a), 0), "r"), "VAR.P": (lambda *a: var(nums(a), 0), "r"),
    "LARGE": (lambda r, k: kth(r, k, True), "rv"), "SMALL": (lambda r, k: kth(r, k, False), "rv"),
    "RANK": (rank_of, "vrv"), "RANK.EQ": (rank_of, "vrv"), "RANK.AVG": (lambda x, r, a=0: rank_of(x, r, a, True), "vrv"),
    "PERCENTILE": (percentile, "rv"), "PERCENTILE.INC": (percentile, "rv"), "PERCENTILE.EXC": (lambda r, p: percentile(r, p, True), "rv"),
    "QUARTILE": (lambda r, n: percentile(r, ints(n) / 4), "rv"), "QUARTILE.INC": (lambda r, n: percentile(r, ints(n) / 4), "rv"),
    "CORREL": (correl, "r"), "SLOPE": (lambda y, x: fit(y, x)[0], "r"), "INTERCEPT": (lambda y, x: fit(y, x)[1], "r"),
    "FORECAST": (lambda v, y, x: (lambda k: k[1] + k[0] * num(v))(fit(y, x)), "vrr"), "FORECAST.LINEAR": (lambda v, y, x: (lambda k: k[1] + k[0] * num(v))(fit(y, x)), "vrr"),
    "ABS": (lambda x: abs(num(x)), "v"), "SIGN": (lambda x: (num(x) > 0) - (num(x) < 0), "v"), "SQRT": (_dom(math.sqrt), "v"), "EXP": (_dom(math.exp), "v"),
    "LN": (_dom(math.log), "v"), "LOG10": (_dom(math.log10), "v"), "LOG": (_dom(lambda x, b=10: math.log10(x) if b == 10 else math.log(x, b)), "v"), "POWER": (power, "v"),
    "INT": (lambda x: math.floor(num(x)), "v"), "TRUNC": (lambda x, n=0: _cutto(x, n, False), "v"), "ROUND": (ROUND, "v"),
    "ROUNDUP": (lambda x, n=0: _cutto(x, n, True), "v"), "ROUNDDOWN": (lambda x, n=0: _cutto(x, n, False), "v"), "MROUND": (MROUND, "v"),
    "CEILING": (lambda x, s=1: _multiple(x, s, math.ceil), "v"), "FLOOR": (lambda x, s=1: _multiple(x, s, math.floor), "v"),
    "MOD": (MOD, "v"), "QUOTIENT": (_div, "v"), "GCD": (lambda *a: math.gcd(*[ints(x) for x in nums(a)]), "r"), "LCM": (lambda *a: math.lcm(*[ints(x) for x in nums(a)]), "r"),
    "FACT": (fact, "v"), "COMBIN": (comb, "v"), "PI": (lambda: math.pi, ""), "RADIANS": (lambda x: math.radians(num(x)), "v"), "DEGREES": (lambda x: math.degrees(num(x)), "v"),
    "SIN": (_dom(math.sin), "v"), "COS": (_dom(math.cos), "v"), "TAN": (_dom(math.tan), "v"), "ATAN": (_dom(math.atan), "v"),
    "EVEN": (lambda x: int(math.copysign(math.ceil(abs(num(x)) / 2) * 2, num(x))), "v"), "ODD": (lambda x: int(math.copysign(max(1, math.ceil((abs(num(x)) + 1) / 2) * 2 - 1), num(x) or 1)), "v"),
    "AND": (_logic(all), "r"), "OR": (_logic(any), "r"), "XOR": (_logic(lambda v: sum(v) % 2 == 1), "r"), "NOT": (lambda x: not truth(x), "v"),
    "TRUE": (lambda: True, ""), "FALSE": (lambda: False, ""), "N": (lambda v: num(v) if not isinstance(v, str) else 0, "v"), "T": (lambda v: v if isinstance(v, str) else "", "v"),
    "ISBLANK": (_is(lambda v: v is None), "v"), "ISNUMBER": (_is(lambda v: v is not None and rank(v) == 0 and not isinstance(v, Err)), "v"), "ISTEXT": (_is(lambda v: isinstance(v, str)), "v"),
    "ISNONTEXT": (_is(lambda v: not isinstance(v, str)), "v"), "ISLOGICAL": (_is(lambda v: isinstance(v, bool)), "v"),
    "ISEVEN": (lambda v: math.trunc(num(v)) % 2 == 0, "v"), "ISODD": (lambda v: math.trunc(num(v)) % 2 == 1, "v"), "TYPE": (_type, "v"),
    "ROWS": (lambda r: r.h, "r"), "COLUMNS": (lambda r: r.w, "r"),
    "MATCH": (MATCH, "vrv"), "XMATCH": (lambda v, r, m=0, w=1: _na(xmatch(v, r, m, w)), "vrv"), "INDEX": (INDEX, "rv"), "VLOOKUP": (lambda v, t, n, near=True: vlookup(v, t, n, near), "vrv"),
    "HLOOKUP": (lambda v, t, n, near=True: vlookup(v, t, n, near, True), "vrv"), "LOOKUP": (LOOKUP, "vr+"), "XLOOKUP": (XLOOKUP, "vrrv"),
    "UNIQUE": (UNIQUE, "rv+"), "SORT": (SORT, "rv+"), "SORTBY": (SORTBY, "r+"), "FILTER": (FILTER, "rrv+"), "SEQUENCE": (SEQUENCE, "v"),
    "TRANSPOSE": (lambda a: _arr([list(c) for c in zip(*[[zero(x) for x in r] for r in _rows(a)], strict=True)]), "r+"),
    "TEXT": (TEXT, "v"), "VALUE": (VALUE, "v"), "LEN": (lambda t: len(txt(t).encode("utf-16-le")) // 2, "v"), "LEFT": (lambda t, n=1: txt(t)[:count_of(n)], "v"),
    "RIGHT": (lambda t, n=1: txt(t)[-k:] if (k := count_of(n)) else "", "v"), "MID": (lambda t, a, n: txt(t)[count_of(a, 1) - 1:][:count_of(n)], "v"),
    "TRIM": (lambda t: re.sub(" +", " ", txt(t).strip(" ")), "v"), "CLEAN": (lambda t: re.sub(r"[\x00-\x1f]", "", txt(t)), "v"), "UPPER": (lambda t: txt(t).upper(), "v"),
    "LOWER": (lambda t: txt(t).lower(), "v"), "PROPER": (lambda t: re.sub(r"[^\W\d_]+", lambda m: m[0][0].upper() + m[0][1:].lower(), txt(t)), "v"),
    "CONCATENATE": (lambda *a: "".join(txt(x) for x in a), "v"), "CONCAT": (lambda *a: "".join(txt(x) for x in every(a)), "r"), "TEXTJOIN": (TEXTJOIN, "vvr"),
    "SUBSTITUTE": (SUBSTITUTE, "v"), "REPLACE": (lambda t, a, n, b: txt(t)[:count_of(a, 1) - 1] + txt(b) + txt(t)[count_of(a, 1) - 1 + count_of(n):], "v"),
    "FIND": (_find, "v"), "SEARCH": (lambda a, t, s=1: _find(a, t, s, True), "v"), "EXACT": (lambda a, b: txt(a) == txt(b), "v"),
    "REPT": (lambda t, n: txt(t) * count_of(n), "v"), "CHAR": (_char, "v"), "CODE": (_code, "v"), "UNICHAR": (lambda n: chr(ints(n)), "v"),
    "UNICODE": (lambda t: ord(txt(t)[0]) if txt(t) else _raise("#VALUE!"), "v"), "NUMBERVALUE": (_numbervalue, "v"),
    "TEXTBEFORE": (lambda t, d, n=1: _around(t, d, n, False), "v"), "TEXTAFTER": (lambda t, d, n=1: _around(t, d, n, True), "v"),
    "DATE": (DATE, "v"), "TIME": (lambda h, m, s: (ints(h) * 3600 + ints(m) * 60 + ints(s)) / 86400 % 1, "v"), "TODAY": (lambda: _now()[0], ""),
    "NOW": (lambda: _now()[0] + (_now()[1].hour * 3600 + _now()[1].minute * 60 + _now()[1].second) / 86400, ""),
    "DATEVALUE": (lambda t: math.floor(num(txt(t))), "v"), "TIMEVALUE": (lambda t: num(txt(t)) % 1, "v"),
    "YEAR": (lambda v: _d(v)[0], "v"), "MONTH": (lambda v: _d(v)[1], "v"), "DAY": (lambda v: _d(v)[2], "v"),
    "HOUR": (lambda v: _clock(v)[0], "v"), "MINUTE": (lambda v: _clock(v)[1], "v"), "SECOND": (lambda v: _clock(v)[2], "v"),
    "WEEKDAY": (WEEKDAY, "v"), "WEEKNUM": (WEEKNUM, "v"), "ISOWEEKNUM": (iso, "v"), "EDATE": (EDATE, "v"), "EOMONTH": (lambda v, k: EDATE(v, k, True), "v"),
    "DAYS": (lambda b, a: math.floor(num(b)) - math.floor(num(a)), "v"), "DATEDIF": (DATEDIF, "v"), "NETWORKDAYS": (NETWORKDAYS, "vvr"), "WORKDAY": (WORKDAY, "vvr"),
    "PMT": (_dom(pmt), "v"), "FV": (_dom(fv), "v"), "PV": (_dom(lambda r, n, p, f=0, k=0: fv(r, n, p, f, k, True)), "v"), "NPV": (npv, "vr"),
    "HYPERLINK": (lambda a, t=None: a if t is None else t, "v"),
}
VOLATILE = {"TODAY", "NOW", "RAND", "RANDBETWEEN", "RANDARRAY", "OFFSET", "INDIRECT", "CELL", "INFO"}


def _countable(v) -> bool:
    try:
        return v is not None and not isinstance(v, Err) and num(v) is not None
    except Bad:
        return False


def _na(i):
    if i is None:
        raise Bad("#N/A")
    return i + 1


def _raise(code):
    raise Bad(code)
