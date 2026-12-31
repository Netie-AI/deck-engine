"""One reader of formulas for everything: tokens, moving references (rows and columns in and out, copies, renamed sheets) and the form of
the file (_xlfn.) against the form a person sees."""
from __future__ import annotations

import re
from functools import lru_cache

from .sheet_book import MAX_C, MAX_R, col, colnum

SHEET = r"(?:'(?:[^']|'')+'|(?:\[\d+\])?[^\W\d][\w.]*|\[\d+\][\w.]*)!"
REF = r"\$?[A-Za-z]{1,3}\$?[1-9]\d{0,6}(?![\w.(\[])(?::\$?[A-Za-z]{1,3}\$?[1-9]\d{0,6}(?![\w.(\[!]))?|\$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3}(?![\w.(\[!])|\$?[1-9]\d{0,6}:\$?[1-9]\d{0,6}(?![\w.(\[!])"
TOK = re.compile(rf"""(?P<ws>\s+)|(?P<str>"(?:[^"]|"")*")|(?P<err>\#(?:N/A|DIV/0!|VALUE!|REF!|NAME\?|NUM!|NULL!|SPILL!|CALC!))
    |(?P<ref>(?:{SHEET})?(?:{REF}))|(?P<gone>{SHEET}\#REF!)|(?P<num>(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
    |(?P<tab>(?:[^\W\d][\w.]*)?\[(?:[^\[\]]|\[(?:[^\[\]']|'.)*\])*\])|(?P<fn>[^\W\d][\w.]*)\(|(?P<name>(?:{SHEET})?[^\W\d\\][\w.\\?]*)
    |(?P<op><=|>=|<>|[-+*/^&=<>%(),:{{}};@#!])|(?P<bad>.)""", re.X | re.S)
PART = re.compile(r"(\$?)([A-Za-z]{1,3})?(\$?)(\d{1,7})?")
NEW = set("""CONCAT TEXTJOIN IFS SWITCH MAXIFS MINIFS IFNA XOR DAYS ISOWEEKNUM NUMBERVALUE UNICHAR UNICODE XLOOKUP XMATCH UNIQUE SORTBY SEQUENCE LET LAMBDA
    RANDARRAY TEXTBEFORE TEXTAFTER TEXTSPLIT VSTACK HSTACK TOCOL TOROW TAKE DROP CHOOSECOLS CHOOSEROWS WRAPROWS WRAPCOLS EXPAND CEILING.MATH FLOOR.MATH ISFORMULA
    FORMULATEXT STDEV.S STDEV.P VAR.S VAR.P RANK.EQ RANK.AVG PERCENTILE.INC PERCENTILE.EXC QUARTILE.INC QUARTILE.EXC MODE.SNGL MODE.MULT FORECAST.LINEAR
    PERCENTRANK.INC PERCENTRANK.EXC NORM.DIST NORM.INV NORM.S.DIST NORM.S.INV COVARIANCE.P COVARIANCE.S T.TEST SHEET SHEETS ARABIC BASE DECIMAL SEC CSC COT
    PDURATION RRI BYROW BYCOL MAP REDUCE SCAN MAKEARRAY ISOMITTED GROUPBY PIVOTBY""".split())
WS = {"FILTER", "SORT"}                                    # _xlfn._xlws. in the file
WIDE = str.maketrans("（），：；＝＋－＊／＜＞％＆＂\u201c\u201d！", "(),:;=+-*/<>%&\"\"\"!")


@lru_cache(20000)
def tokens(f: str) -> tuple[tuple[str, str], ...]:
    return tuple((m.lastgroup, m[0]) for m in TOK.finditer(f))


def shown(f: str) -> str:
    """The formula a person sees: without the marks the file needs for newer functions."""
    return re.sub(r"_xlfn\.(?:_xlws\.)?|_xlpm\.", "", f) if "_xl" in f else f


def stored(f: str) -> str:
    """What a person or a model typed, in the form of the file: half width signs, upper case functions, _xlfn. where Excel needs it."""
    f = f.lstrip("=").strip()
    if any(ord(c) > 0x2000 for c in f):
        out, inside, held = [], False, ""
        for ch in f:                                       # full width signs count as signs outside a text only
            t = ch.translate(WIDE)
            if t == '"' and (not inside or ch in '"' or held != '"'):
                inside, held = not inside, ch
                out.append('"')
            else:
                out.append(ch if inside else t)
        f = "".join(out)
    toks = tokens(f)
    let = {t[1].lower() for i, t in enumerate(toks) if t[0] == "name" and i + 1 < len(toks) and toks[i + 1][1] == "," and any(k == "fn" and x.upper() == "LET(" for k, x in toks[:i])}
    out = []
    for k, t in toks:
        if k == "fn":
            n = t[:-1].upper()
            out.append(("_xlfn._xlws." if n in WS else "_xlfn." if n in NEW else "") + n + "(")
        elif k == "ref" and "!" not in t:
            out.append(t.upper())
        elif k == "name" and t.lower() in let:
            out.append("_xlpm." + t)
        else:
            out.append(t)
    return "".join(out)


def split(t: str) -> tuple[str | None, str]:
    """A reference token as (sheet name or None, the rest)."""
    i = t.rfind("!")
    if i < 0:
        return None, t
    s = t[:i]
    return (s[1:-1].replace("''", "'") if s.startswith("'") else s), t[i + 1:]


def quote(name: str) -> str:
    return name if re.fullmatch(r"[^\W\d][\w.]*", name) and not re.fullmatch(r"(?i)[A-Z]{1,3}\d+|R\d*C\d*|R|C|TRUE|FALSE", name) else "'" + name.replace("'", "''") + "'"


def parse(ref: str):
    """((abs, col or None), (abs, row or None)) for each end."""
    out = []
    for p in ref.split(":"):
        a, c, b, r = PART.fullmatch(p).groups()
        if c is None and a and not b:                      # $4:$4
            a, b = "", a
        out.append(((a == "$", colnum(c) if c else None), (b == "$", int(r) if r else None)))
    return out


def text(ends) -> str:
    return ":".join(("$" if a and c else "") + (col(c) if c else "") + ("$" if b and r else "") + (str(r) if r else "") for (a, c), (b, r) in ends)


def each(f: str, fn) -> str:
    """The formula with every reference token given to fn(sheet name or None, the reference) -> text or None (unchanged)."""
    out, hit = [], False
    for k, t in tokens(f):
        if k == "ref":
            s, r = split(t)
            n = fn(s, r)
            if n is not None and n != t:
                hit = True
                t = n
        out.append(t)
    return "".join(out) if hit else f


def moved(f: str, dr: int, dc: int) -> str:
    """The formula as Excel copies it dr rows down and dc columns to the right."""
    def fn(s, r):
        ends = []
        for (a, c), (b, n) in parse(r):
            c = c if a or c is None else c + dc
            n = n if b or n is None else n + dr
            if (c is not None and not 1 <= c <= MAX_C) or (n is not None and not 1 <= n <= MAX_R):
                return r_pre(s) + "#REF!"
            ends.append(((a, c), (b, n)))
        return r_pre(s) + text(ends)
    return each(f, fn) if dr or dc else f


def cut(a: int, b: int, at: int, n: int, most: int) -> tuple[int, int] | None:
    """The span a..b after n lines went in before `at` (n > 0) or -n lines from `at` were taken out. None: nothing is left of it."""
    if n > 0:
        a2, b2 = (a + n if a >= at else a), (b + n if b >= at else b)
        return None if a2 > most else (a2, min(b2, most))
    end = at - n - 1                                       # last line taken out
    if a >= at and b <= end:
        return None
    a2 = a if a < at else at if a <= end else a + n
    b2 = b if b < at else at - 1 if b <= end else b + n
    return a2, b2


def shifted(f: str, sheet: str, home: str, rows: bool, at: int, n: int) -> str:
    """The formula (it stands on sheet `home`) after rows or columns went in or out of `sheet`."""
    low = sheet.lower()

    def fn(s, r):
        if (s or home).lower() != low:
            return None
        ends = parse(r)
        (a1, c1), (b1, r1) = ends[0]
        (a2, c2), (b2, r2) = ends[-1]
        x, y = (r1, r2) if rows else (c1, c2)
        if x is None:
            return None
        flip = x > y
        if y == (MAX_R if rows else MAX_C) and x == 1:
            return None
        got = cut(min(x, y), max(x, y), at, n, MAX_R if rows else MAX_C)
        pre = r_pre(s)
        if got is None:
            return pre + "#REF!"
        x, y = got[::-1] if flip else got
        new = [((a1, c1), (b1, x)), ((a2, c2), (b2, y))] if rows else [((a1, x), (b1, r1)), ((a2, y), (b2, r2))]
        return pre + text(new[:len(ends)])
    return each(f, fn)


def r_pre(s: str | None) -> str:
    return "" if not s else (quote(s) if not s.startswith("[") else "'" + s + "'" if not re.fullmatch(r"\[\d+\][\w.]*", s) else s) + "!"


def resheet(f: str, old: str, new: str | None) -> str:
    """References to a sheet after it was renamed (new) or deleted (None)."""
    low, out, hit = old.lower(), [], False
    for k, t in tokens(f):
        if k in ("ref", "name", "gone") and "!" in t:
            s, r = split(t) if k != "gone" else (split(t[:-5] + "x")[0], "#REF!")
            if s.lower() == low:
                t, hit = (quote(new) + "!" + r if new else "#REF!"), True
        out.append(t)
    return "".join(out) if hit else f


def functions(f: str) -> list[str]:
    return [t[:-1] for k, t in tokens(shown(f)) if k == "fn"]
