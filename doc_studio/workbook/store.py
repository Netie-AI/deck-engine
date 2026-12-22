"""Files or rows -> one SQLite file on this computer.

What real workbooks do and what happens to it:
  title lines over the header        skipped
  a header in two rows (merged)      joined; the lower name wins, the group name is added when a name repeats
  codes (0012, 工号, project no.)     kept as text, so 0012 stays 0012 and never gets added up
  total rows inside the data         left out and counted, they would double every sum
  months as columns (1月 ... 12月)    also stored as a long table  <name>_long (month, value)
Nothing is dropped silently: load() says what it did per table."""
from __future__ import annotations

import csv
import datetime as dt
import re
import sqlite3
from pathlib import Path

CODE = re.compile(r"(编码|编号|工号|代码|单号|序号|账号|\bcode\b|\bs/n\b|\bid\b|\bno\b\.?|_id$|_no$|_code$|number$)", re.I)
GRADE = re.compile(r"(职级|等级|级别|星级|\bgrade\b|\blevel\b|\brank\b)", re.I)
TOTAL = re.compile(r"^\s*(合计|总计|小计|总数|(grand |sub)?total|sum)\s*[:：]?\s*$", re.I)
MONTH = re.compile(r"^(?:(20\d\d)\s*[-/.年]?\s*)?(1[0-2]|0?[1-9])\s*月(?:份)?$|^(20\d\d)[-/.]?(0[1-9]|1[0-2])$|^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?[ -]?(20\d\d)?$", re.I)
EN = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
EXT = (".xlsx", ".xlsm", ".csv", ".tsv", ".db", ".sqlite", ".sqlite3")


class StoreError(ValueError):
    pass


def q(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _clean(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, float) and v != v:
        return None
    if isinstance(v, (int, float)):
        return int(v) if isinstance(v, float) and v.is_integer() and abs(v) < 1e15 else v
    if isinstance(v, (dt.datetime, dt.date)):
        t = v.isoformat(sep=" ") if isinstance(v, dt.datetime) else v.isoformat()
        return t[:10] if t.endswith("00:00:00") else t
    t = str(v).strip()
    return t or None


def _parse(t, code: bool):
    """Text that is a number or a date, unless the column holds codes."""
    if code:
        return None if t is None else str(t)
    if not isinstance(t, str):
        return t
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?|-?\d{1,15}(\.\d+)?", t) and not re.fullmatch(r"-?0\d+", t):
        x = float(t.replace(",", ""))
        return int(x) if x.is_integer() and "." not in t else x
    if m := re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*%", t):
        return float(m[1]) / 100
    if m := re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})( .*)?", t):
        return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}{m[4] or ''}"
    return t


def _filled(r):
    return [v for v in r if v not in (None, "")]


def _words(r) -> bool:
    f = _filled(r)
    return len(f) >= 2 and sum(isinstance(v, str) and not re.fullmatch(r"-?[\d.,%/ :-]+", v) or bool(MONTH.match(str(v))) for v in f) >= .7 * len(f)


def _header(rows: list[list]) -> tuple[int, list[str]]:
    """(index of the first data row, names). Looks at the first 20 rows."""
    head = rows[:20]
    wide = max((len(_filled(r)) for r in head), default=0)
    at = next((i for i, r in enumerate(head) if _words(r) and len(_filled(r)) >= max(2, wide * .4) and len(set(map(str, _filled(r)))) >= .6 * len(_filled(r))), None)
    if at is None:
        raise StoreError("no header row")
    top, low = head[at], None
    if at + 1 < len(rows):
        nxt = rows[at + 1]
        below = rows[at + 2:at + 60]
        seen_below = sum(any(j < len(b) and b[j] == v for b in below) for j, v in enumerate(nxt) if v not in (None, ""))
        gaps = sum(j < len(nxt) and nxt[j] not in (None, "") and (j >= len(top) or top[j] in (None, "")) for j in range(len(nxt)))
        if below and gaps and _words(nxt) and len(set(map(str, _filled(nxt)))) >= .8 * len(_filled(nxt)) and seen_below <= .1 * len(_filled(nxt)):
            low = nxt
    up = head[at - 1] if low is None and at else None
    grouped = up is not None and _words(up) and 2 <= len(_filled(up)) < len(_filled(top))     # a thin row of group names right above
    if grouped:
        top, low = up, top
    n = max(len(top), len(low or []))
    names, group = [], ""
    for j in range(n):
        t = str(top[j]).strip() if j < len(top) and top[j] not in (None, "") else ""
        group = t or group
        l = str(low[j]).strip() if low and j < len(low) and low[j] not in (None, "") else ""
        names.append((l or t, group if l and l != group else ""))
    while names and not names[-1][0]:
        names.pop()
    many = {a for a, _g in names if a and [x for x, _ in names].count(a) > 1}
    out, seen = [], set()
    for j, (a, g) in enumerate(names):
        t = re.sub(r"\s+", " ", re.sub(r'["\[\]`;]', "", f"{g} {a}" if a in many and g else a)).strip()[:60] or f"col{j + 1}"
        k, base = 2, t
        while t.lower() in seen:
            t, k = f"{base} {k}", k + 1
        seen.add(t.lower())
        out.append(t)
    return at + (2 if low and not grouped else 1), out


def _month(name: str, year: str = "") -> str | None:
    m = MONTH.match(re.sub(r"\s*[(（][^()（）]*[)）]\s*$", "", name.strip()))      # "202601 (hours)" is a month too
    if not m:
        return None
    y = m[1] or m[3] or m[6] or year
    n = int(m[2] or m[4] or EN.index(m[5][:3].lower()) + 1)
    return f"{y}-{n:02d}" if y else f"{n:02d}"


def put(con: sqlite3.Connection, name: str, rows: list[list], used: set, where: str = "") -> list[dict]:
    """One grid into one table (and its long form when the months are columns)."""
    rows = [[_clean(v) for v in r] for r in rows]
    rows = [r for r in rows if _filled(r)]
    try:
        first, cols = _header(rows)
    except StoreError:
        return []
    body, w = rows[first:], len(cols)
    body = [(r + [None] * w)[:w] for r in body]
    totals = [r for r in body if any(isinstance(v, str) and TOTAL.match(v) for v in r[:4])]
    body = [r for r in body if not any(isinstance(v, str) and TOTAL.match(v) for v in r[:4])]
    if not body:
        return []
    keep = [j for j in range(w) if not cols[j].startswith("col") or any(r[j] is not None for r in body)]
    cols, body = [cols[j] for j in keep], [[r[j] for j in keep] for r in body]
    code = [bool(CODE.search(c)) or any(isinstance(r[j], str) and re.fullmatch(r"0\d+", r[j]) for r in body) for j, c in enumerate(cols)]
    body = [[_parse(v, code[j]) for j, v in enumerate(r)] for r in body]
    t = _unique(name, used)
    out = [_make(con, t, cols, body, where, f"{len(totals)} total rows left out" if totals else "")]
    year = (re.search(r"(?<!\d)20\d\d(?!\d)", f"{name} {where}") or [""])[0]
    months = [(j, m) for j, c in enumerate(cols) if (m := _month(c, year))]
    if len(months) >= 4 and len({m for _j, m in months}) == len(months):
        mj = {j for j, _m in months}
        # a figure of the whole row (invested so far, year total) would stand on every month row and be added up many times
        whole = lambda j: not code[j] and not GRADE.search(cols[j]) and (v := [r[j] for r in body if r[j] is not None]) and sum(isinstance(x, (int, float)) for x in v) >= .5 * len(v)
        ids = [j for j in range(len(cols)) if j not in mj and not whole(j)]
        units = {m[1].strip() for j in mj if (m := re.search(r"[(（]([^()（）]+)[)）]\s*$", cols[j]))}
        long = [[r[j] for j in ids] + [m, r[k]] for r in body for k, m in months if isinstance(r[k], (int, float))]
        if long:
            zh = any("月" in cols[j] for j, _m in months)
            unit = next(iter(units)) if len(units) == 1 and next(iter(units)) not in {cols[j] for j in ids} else ""
            out.append(_make(con, _unique(f"{t}_long", used), [cols[j] for j in ids] + (["月份", unit or "数值"] if zh else ["month", unit or "value"]), long, where, f"the month columns of {t}, one row per month" + (f"; whole-row figures stay in {t}: {', '.join(cols[j] for j in range(len(cols)) if j not in mj and j not in ids)[:160]}" if len(ids) + len(mj) < len(cols) else "")))
    return out


def _unique(name, used):
    n = re.sub(r"\s+", "_", re.sub(r'["\[\]`;:.?*/\\\']', " ", str(name)).strip())[:50] or "table"
    k, base = 2, n
    while n.lower() in used:
        n, k = f"{base}_{k}", k + 1
    used.add(n.lower())
    return n


def _make(con, t, cols, body, where, note) -> dict:
    con.execute(f"CREATE TABLE {q(t)} ({', '.join(map(q, cols))})")
    con.executemany(f"INSERT INTO {q(t)} VALUES ({', '.join('?' * len(cols))})", body)
    return {"table": t, "rows": len(body), "cols": cols, "file": where, "note": note}


def _grids(path: Path, stem: str):
    ext = path.suffix.lower()
    if ext in (".csv", ".tsv"):
        raw = path.read_bytes()
        for enc in ("utf-8-sig", "gb18030", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        try:
            d = csv.Sniffer().sniff(text[:20000], ",;\t|")
        except csv.Error:
            d = csv.excel_tab if ext == ".tsv" else csv.excel
        yield stem, list(csv.reader(text.splitlines(), d))
    elif ext in (".xlsx", ".xlsm"):
        try:
            from python_calamine import CalamineWorkbook     # optional: ten times faster on big files
            wb = CalamineWorkbook.from_path(str(path))
            names = [m.name for m in wb.sheets_metadata if str(m.visible).endswith("Visible") and "Hidden" not in str(m.visible)]
            for n in names:
                yield n if len(names) > 1 else stem, wb.get_sheet_by_name(n).to_python(skip_empty_area=False)
        except ImportError:
            import openpyxl
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            shown = [ws for ws in wb if ws.sheet_state == "visible"]
            for ws in shown:
                yield ws.title if len(shown) > 1 else stem, [list(r) for r in ws.iter_rows(values_only=True)]
            wb.close()
    else:
        src = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        for (t,) in src.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchall():
            cur = src.execute(f"SELECT * FROM {q(t)}")
            yield t, [[d[0] for d in cur.description], *map(list, cur)]
        src.close()


def load(files, db, sets: dict[str, list[dict]] | None = None) -> list[dict]:
    """files: paths or (name, path). sets: rows that came from somewhere else, such as a DMS table (deck_engine.sources.load)."""
    db = Path(db)
    db.parent.mkdir(parents=True, exist_ok=True)
    db.unlink(missing_ok=True)
    con, used, out, bad = sqlite3.connect(db), set(), [], []
    con.execute("PRAGMA journal_mode = OFF")
    con.execute("PRAGMA synchronous = OFF")
    try:
        for f in files:
            name, p = (Path(f).name, Path(f)) if not isinstance(f, tuple) else (f[0], Path(f[1]))
            if p.suffix.lower() not in EXT:
                bad.append(name)
                continue
            n = len(out)
            for title, grid in _grids(p, Path(name).stem):
                out += put(con, title, grid, used, name)
            if len(out) == n:
                bad.append(name)
        for name, rows in (sets or {}).items():
            cols = list(dict.fromkeys(k for r in rows for k in r))
            out += put(con, name, [cols, *[[r.get(c) for c in cols] for r in rows]], used, "dms")
        con.commit()
    except StoreError:
        raise
    except Exception as e:  # a broken file has many ways to fail; say which file set it was
        raise StoreError(f"the files could not be read: {type(e).__name__}: {str(e)[:160]}") from None
    finally:
        con.close()
    if not out:
        raise StoreError("no table with a header row and rows under it was found" + (f" in {', '.join(bad)}" if bad else ""))
    if bad:
        out[0]["skipped"] = bad
    return out
