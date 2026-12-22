"""A small Excel formula evaluator, so a formula cell carries its value and can be proved without Excel.

Formulas are templates over names, never over cell addresses:
    {key}         the cell of that column in the same row (in a total row: the total)
    {a}:{b}       the cells of the same row from column a to column b
    {#key}        the whole data column of this table          {t:table.key}   of another table
    {p:id}        a parameter
Only the functions below exist. Anything else is refused, so a model-written spec cannot run code."""
from __future__ import annotations

import ast
import math
import operator
import re

REF = re.compile(r"\{(#|p:|t:)?([^{}]+)\}(?::\{([^{}]+)\})?")
STR = re.compile(r'"((?:[^"]|"")*)"')


class CalcError(ValueError):
    pass


class XlError(Exception):
    """An Excel error value (#DIV/0!, #N/A), which IFERROR catches."""


def _num(v):
    if v is None or v == "":
        return 0
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return v
    try:
        return float(v)
    except (TypeError, ValueError):
        raise XlError("#VALUE!") from None


def _flat(args):
    for a in args:
        if isinstance(a, list):
            yield from (x for x in a if isinstance(x, (int, float)) and not isinstance(x, bool))
        elif a is not None and a != "":
            yield _num(a)


def _pow(a, b):
    if abs(b) > 64 or abs(a) > 1e12:
        raise XlError("#NUM!")
    return a ** b


def _same(cell, crit) -> bool:
    if isinstance(crit, str) and (m := re.match(r"(<=|>=|<>|<|>|=)(.*)", crit)):
        op, want = m[1], m[2]
        try:
            w, c = float(want), (float(cell) if cell not in (None, "") else None)
        except (TypeError, ValueError):
            c, w = ("" if cell is None else str(cell)).lower(), want.lower()
            return {"=": c == w, "<>": c != w}.get(op, False)
        if c is None:
            return op == "<>"
        return {"<=": c <= w, ">=": c >= w, "<": c < w, ">": c > w, "=": c == w, "<>": c != w}[op]
    if isinstance(cell, (int, float)) or isinstance(crit, (int, float)):
        try:
            return cell not in (None, "") and crit not in (None, "") and float(cell) == float(crit)
        except (TypeError, ValueError):
            return False
    return ("" if cell is None else str(cell)).lower() == ("" if crit is None else str(crit)).lower()


def _picks(pairs):
    if len(pairs) % 2:
        raise CalcError("a range without its criterion")
    cols = [(pairs[i], pairs[i + 1]) for i in range(0, len(pairs), 2)]
    return [i for i in range(len(cols[0][0])) if all(_same(r[i], c) for r, c in cols)]


def _match(v, rng, kind=1):
    if kind != 0:
        raise CalcError("MATCH needs 0 as its last argument")
    for i, x in enumerate(rng):
        if _same(x, v):
            return i + 1
    raise XlError("#N/A")


def _round(x, n=0):
    x, n = _num(x), int(n)
    return math.copysign(math.floor(abs(x) * 10 ** n + .5 + 1e-9), x) / 10 ** n if x else 0


def _avg(v):
    if not v:
        raise XlError("#DIV/0!")
    return sum(v) / len(v)


FUNCS = {
    "SUM": lambda *a: sum(_flat(a)), "MAX": lambda *a: max(_flat(a), default=0), "MIN": lambda *a: min(_flat(a), default=0),
    "AVERAGE": lambda *a: _avg(list(_flat(a))), "COUNT": lambda *a: len(list(_flat(a))),
    "COUNTA": lambda a: sum(x not in (None, "") for x in a), "ABS": lambda x: abs(_num(x)), "ROUND": _round,
    "SUBTOTAL": lambda k, *a: sum(_flat(a)) if k in (9, 109) else len(list(_flat(a))),
    "SUMIFS": lambda s, *p: sum(_num(s[i]) for i in _picks(p) if isinstance(s[i], (int, float))),
    "SUMIF": lambda r, c, s: sum(_num(s[i]) for i in _picks((r, c)) if isinstance(s[i], (int, float))),
    "COUNTIFS": lambda *p: len(_picks(p)), "COUNTIF": lambda *p: len(_picks(p)),
    "SUMPRODUCT": lambda a, b: sum(_num(x) * _num(y) for x, y in zip(a, b)),
    "INDEX": lambda r, i: r[int(i) - 1] if r[int(i) - 1] is not None else 0, "MATCH": _match,
    "RANK": lambda v, r, asc=0: 1 + sum((x < v) if asc else (x > v) for x in _flat([r])),
    "AND": lambda *a: all(a), "OR": lambda *a: any(a), "NOT": lambda a: not a,
}
LAZY = ("IF", "IFERROR")
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Pow: _pow}
CMP = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge}


def evaluate(formula: str, ref):
    """ref(kind, name, end) gives a value or a list; kind is "", "#", "p" or "t"."""
    held: list = []

    def keep(v):
        held.append(v)
        return f"_v[{len(held) - 1}]"
    s = STR.sub(lambda m: keep(m[1].replace('""', '"')), formula.lstrip("="))
    s = REF.sub(lambda m: keep(ref((m[1] or "").rstrip(":"), m[2], m[3])), s)
    s = s.replace("<>", "!=").replace("^", "**").replace("&", "@").replace("%", "/100")
    s = re.sub(r"(?<![<>=!])=(?!=)", "==", s)
    try:
        tree = ast.parse(s.strip(), mode="eval").body
    except SyntaxError:
        raise CalcError(f"cannot read the formula {formula}") from None

    def go(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == "_v":
            return held[n.slice.value]
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return -_num(go(n.operand)) if isinstance(n.op, ast.USub) else _num(go(n.operand))
        if isinstance(n, ast.BinOp):
            a, b = go(n.left), go(n.right)
            if isinstance(n.op, ast.MatMult):
                return "".join("" if x is None else (f"{x:.10g}" if isinstance(x, float) else str(x)) for x in (a, b))
            if isinstance(n.op, ast.Div):
                if _num(b) == 0:
                    raise XlError("#DIV/0!")
                return _num(a) / _num(b)
            if type(n.op) in OPS:
                return OPS[type(n.op)](_num(a), _num(b))
        if isinstance(n, ast.Compare) and len(n.ops) == 1:
            a, b = go(n.left), go(n.comparators[0])
            if isinstance(a, str) or isinstance(b, str):
                a, b = ("" if a is None else str(a)).lower(), ("" if b is None else str(b)).lower()
            else:
                a, b = _num(a), _num(b)
            return CMP[type(n.ops[0])](a, b)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not n.keywords:
            f, a = n.func.id.upper(), n.args
            if f == "IF":
                return go(a[1]) if go(a[0]) else (go(a[2]) if len(a) > 2 else False)
            if f == "IFERROR":
                try:
                    return go(a[0])
                except XlError:
                    return go(a[1])
            if f in FUNCS:
                try:
                    return FUNCS[f](*[go(x) for x in a])
                except (TypeError, IndexError):
                    raise CalcError(f"{f} got arguments it cannot use in {formula}") from None
        raise CalcError(f"not allowed in a formula: {ast.unparse(n)[:60]}")
    return go(tree)


def names(formula: str) -> list[tuple[str, str, str | None]]:
    return [((m[1] or "").rstrip(":"), m[2], m[3]) for m in REF.finditer(formula)]
