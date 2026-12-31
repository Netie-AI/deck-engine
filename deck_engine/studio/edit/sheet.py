"""The workbook editor: works like Excel on the file itself (docs/EDITORS.md).

    sheet_book.py     the file: parts, rows, cells; what a step does not touch keeps its bytes
    sheet_look.py     styles.xml: looks read, new ones added at the end
    sheet_show.py     number formats, and what a typed text means
    sheet_formula.py  tokens, moving references        sheet_calc.py, sheet_fun.py   fresh values
    sheet_do.py       the steps                        sheet_shift.py   rows, columns, tabs
    sheet_chart.py    a new native chart               sheet_ai.py      a wish in words becomes steps
    sheet_view.py     what the page draws

A parsed version stays in memory with the versions before it, so a step and an undo need not read the file again."""
from __future__ import annotations

import collections
import gc
import hashlib
import threading
from pathlib import Path

from fastapi import Body
from fastapi.responses import Response

from . import EditError, kind, path
from . import sheet_chart as _chart  # noqa: F401  registers its steps
from . import sheet_shift as _shift  # noqa: F401
from . import sheet_view as V
from .sheet_book import Book, area, q
from .sheet_calc import Engine
from .sheet_do import DO, Work, around

LOCK = threading.RLock()                                   # a version is read and worked out by one at a time
HELD: collections.OrderedDict = collections.OrderedDict()  # {hash of the file: Book}
SEEN: dict = {}                                            # {(path, time, size): hash}
KEEP, FILES = 12, 3


def load(f: Path) -> Book:
    st = f.stat()
    at = (str(f), st.st_mtime_ns, st.st_size)
    h = SEEN.get(at)
    if h not in HELD:
        blob = f.read_bytes()
        h = hashlib.blake2b(blob, digest_size=16).hexdigest()
        if h not in HELD:
            hold(h, Book(blob))
        if len(SEEN) > 2000:
            SEEN.clear()
        SEEN[at] = h
    b = HELD[h]
    b.home, b.first = str(f.parent), f.stem == "v0000"
    HELD.move_to_end(h)
    homes = list(dict.fromkeys(getattr(x, "home", "") for x in reversed(HELD.values())))
    for k in [k for k, x in HELD.items() if getattr(x, "home", "") in homes[FILES:]]:
        del HELD[k]
    return b


def hold(h: str, b: Book):
    HELD[h] = b
    while len(HELD) > KEEP:
        HELD.popitem(last=False)


def engine(b: Book) -> Engine:
    """The values of this version. What the file itself says is not fresh (no value, "work it out on opening", the day of today) is worked out when it is looked at."""
    e = b.__dict__.get("engine")
    if e is None:
        on = gc.isenabled()
        gc.disable()                                       # hundreds of thousands of small objects that all stay: looking for garbage costs a third
        try:
            e = b.engine = Engine(b)
        finally:
            if on:
                gc.enable()
        pr = b.workbook().find(q("calcPr"))
        e.stale(bool(getattr(b, "first", True) and pr is not None and pr.get("fullCalcOnLoad") in V.YES))
    return e


def view(f: Path, x: dict) -> dict:
    """{} the tabs | sheet: its layout | sheet with ref: cells, or sum, list, find, values, around"""
    with LOCK:
        b = load(f)
        if "sheet" not in x:
            return V.opening(b)
        i = int(x["sheet"])
        if not 0 <= i < len(b.sheets):
            raise EditError("没有这一页 | There is no such sheet")
        e = engine(b)
        if b.sheets[i].kind != "sheet":
            return V.layout(b, i, e)
        if "ref" in x:
            return V.cells(b, i, e, V.block(x["ref"]))
        if "sum" in x:
            return V.total(b, i, e, x["sum"])
        if "list" in x:
            return {"list": V.choices(b, i, e, *area(x["list"])[:2])}
        if "find" in x:
            return V.look_for(b, i, x)
        if "values" in x:
            return V.filter_values(b, i, e, *area(x["values"])[:2])
        if "jump" in x:
            return {"at": V.jump(b, i, *area(x["jump"])[:2], x.get("way", "down"))}
        if "around" in x:
            return {"around": list(around(b.sheets[i].load(), *area(x["around"])[:2]))}
        return V.layout(b, i, e)


def work(b: Book) -> Work:
    e = engine(b)
    n = b.clone()
    e.book, b.engine = n, None                             # the values go on with the new version; the old one makes its own again when it is asked
    return Work(n, e)


def do(b: Book, s: dict) -> tuple[Work, str]:
    """One step on a copy of a version. The version stays as it is."""
    if s.get("do") not in DO:
        raise EditError(f"不认识这一步：{s.get('do')} | This step is not known: {s.get('do')}")
    w = work(b)
    try:
        return w, DO[s["do"]](w, s)
    except (KeyError, TypeError, ValueError, AttributeError) as e:      # a step without what it needs
        if isinstance(e, EditError):
            raise
        raise EditError(f"这一步没写对（{type(e).__name__}: {str(e)[:80]}） | This step is not right ({type(e).__name__}: {str(e)[:80]})") from e


def apply(f: Path, s: dict) -> tuple[bytes, str]:
    with LOCK:
        b = load(f)
        w, say = do(b, s)
        blob = w.finish()
        w.b.engine, w.b.home, w.b.first = w.e, b.home, False
        hold(hashlib.blake2b(blob, digest_size=16).hexdigest(), w.b)
        return blob, say


def routes(r, store, say) -> None:
    @r.get("/api/edit/{eid}/media")
    def picture(eid: str, part: str):
        def get():
            with LOCK:
                got = V.media(load(path(store(), eid)[0]), part)
            if not got:
                raise FileNotFoundError(part)
            return Response(got[0], media_type=got[1], headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff",
                                                                "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'"})
        return say(get)

    @r.post("/api/edit/{eid}/ask")
    def ask(eid: str, x: dict = Body(...)):
        """A wish in words about what is selected: {sheet, ref, text, said} -> steps and what they would change. Nothing is changed here."""
        from . import sheet_ai

        def get():
            f, m = path(store(), eid)
            if m["kind"] != "sheet":
                raise EditError("这里只能改工作簿 | Only a workbook can be changed here")
            return sheet_ai.ask(f, x)
        return say(get)


kind("sheet", ("xlsx", "xlsm"), view, apply)
