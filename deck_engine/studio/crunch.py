"""Big tables to findings: rows go into a database file on this computer, a model writes the questions as SQL, SQLite answers.

The model sees the columns, a few values and the ranges, never the whole table. Only SELECT runs, read only, with a time limit.
Every answer is a line of text ("title: a = 1, b = 2") that a deck, a workbook or a document can prove its figures against."""
from __future__ import annotations

import csv
import datetime as dt
import io
import re
import sqlite3
from pathlib import Path

MANY = 60                 # rows; a shorter table is read as it is
ROWS = 14                 # rows of one answer that are kept
SECONDS = 60.0
TABLES = (".csv", ".tsv", ".xlsx", ".xlsm", ".db", ".sqlite", ".sqlite3")

QUERIES = """You are a careful analyst. You get the tables of a SQLite database (columns, types, ranges, some values) and what the person wants to show. Write the SQL queries whose answers make the best points.
RULES
- SQLite dialect, one SELECT each (WITH is fine). Names in double quotes exactly as given. Text dates are ISO (2026-03-05): substr("d", 1, 7) is the month.
- 8 to 14 queries that together tell the story: the totals, the trend over time, the split by the main categories (with share), the largest and the smallest, plan against actual, what stands out and what is missing in the data.
- At most ROWS rows each: ORDER BY and LIMIT. Round to a sensible precision with ROUND. Give each column a short alias in the person's language.
- Never average a rate without its weight, never add up a stock over time, never count the same thing twice after a JOIN. Leave empty values out of an average and say so in the title.
- "title": what the numbers are, with the unit and the filter ("2026 年各部门实际人月（剔除未填部门）").
JSON only: {"queries": [{"title": "", "sql": ""}]}"""


class CrunchError(ValueError):
    pass


def _name(t, seen: set) -> str:
    n = re.sub(r"\s+", " ", re.sub(r'["\[\]`;]', "", str(t if t is not None else ""))).strip()[:60] or "col"
    k, base = 2, n
    while n.lower() in seen:
        n, k = f"{base} {k}", k + 1
    seen.add(n.lower())
    return n


def _value(v):
    if v is None or isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (dt.datetime, dt.date)):
        t = v.isoformat(sep=" ") if isinstance(v, dt.datetime) else v.isoformat()
        return t[:10] if t.endswith("00:00:00") else t
    t = str(v).strip()
    if not t:
        return None
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?|-?\d{1,15}(\.\d+)?", t) and not re.fullmatch(r"0\d+", t):
        x = float(t.replace(",", ""))
        return int(x) if x == int(x) and "." not in t else x
    if m := re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})( .*)?", t):
        return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}{m[4] or ''}"
    return t


def _put(db: sqlite3.Connection, name: str, rows, used: set) -> tuple[str, int] | None:
    """Rows into one table. The header is the first row where most cells are words; lines over it are titles."""
    held, head = [], None
    it = iter(rows)
    for r in it:
        r = list(r)
        if sum(v is not None and str(v).strip() != "" for v in r) == 0:
            continue
        held.append(r)
        words = [v for v in r if isinstance(_value(v), str)]
        if len(words) >= 2 and len(words) >= .6 * max(2, sum(v not in (None, "") for v in r)) and len(set(map(str, words))) == len(words):
            head = r
            break
        if len(held) > 15:
            break
    if head is None:
        return None
    while head and head[-1] in (None, ""):
        head.pop()
    seen: set = set()
    cols, t = [_name(c, seen) for c in head], _name(name, used)
    db.execute(f'CREATE TABLE "{t}" ({", ".join(chr(34) + c + chr(34) for c in cols)})')
    n, batch, q = 0, [], f'INSERT INTO "{t}" VALUES ({", ".join("?" * len(cols))})'
    for r in it:
        v = [_value(x) for x in list(r)[:len(cols)]]
        v += [None] * (len(cols) - len(v))
        if any(x is not None for x in v):
            batch.append(v)
            n += 1
        if len(batch) >= 5000:
            db.executemany(q, batch)
            batch = []
    db.executemany(q, batch)
    return t, n


def _text(path: Path):
    head = path.open("rb").read(200_000)
    enc = next((e for e in ("utf-8-sig", "gb18030") if _reads(head, e)), "latin-1")
    f = path.open("r", encoding=enc, errors="replace", newline="")
    sample = f.read(20000)
    f.seek(0)
    try:
        d = csv.Sniffer().sniff(sample, ",;\t|")
    except csv.Error:
        d = csv.excel_tab if path.suffix == ".tsv" else csv.excel
    return csv.reader(f, d)


def _reads(b: bytes, enc: str) -> bool:
    try:
        b[:len(b) - 4 if len(b) > 100_000 else None].decode(enc)
        return True
    except UnicodeDecodeError as e:
        return e.start > len(b) - 8


def big(path: Path) -> bool:
    """Is this file data to ask questions of, more than a paper to read?"""
    ext = path.suffix.lower()
    if ext in (".db", ".sqlite", ".sqlite3"):
        return True
    if ext in (".csv", ".tsv"):
        with path.open("rb") as f:
            return sum(b.count(b"\n") for b in iter(lambda: f.read(1 << 20), b"")) > MANY
    if ext in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            for ws in wb:                       # a table has numbers in most of its rows; a report has sentences
                n = nums = 0
                for r in ws.iter_rows(values_only=True, max_row=400):
                    v = [x for x in r if x is not None and str(x).strip()]
                    if len(v) > 1:
                        n += 1
                        nums += any(isinstance(x, (int, float)) for x in v) and sum(len(str(x)) for x in v) / len(v) < 30
                if n > MANY and nums > n * .6:
                    return True
        finally:
            wb.close()
    return False


def data(path: Path) -> bool:
    """Is this small file a table of figures? It is read as a paper too, and asked questions like a big one."""
    ext = path.suffix.lower()
    try:
        if ext in (".csv", ".tsv"):
            grids = [[r for _, r in zip(range(400), _text(path))]]
        elif ext in (".xlsx", ".xlsm"):
            import openpyxl
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            grids = [[list(r) for r in ws.iter_rows(values_only=True, max_row=400)] for ws in wb if ws.sheet_state == "visible"]
            wb.close()
        else:
            return False
    except Exception:                               # what cannot be opened is no table; the paper reader says why
        return False
    return any(sum(sum(isinstance(_value(v), (int, float)) and not isinstance(_value(v), bool) for v in r) >= 2 for r in g[1:]) >= 5 for g in grids)


def load(files: list[tuple[str, Path]], db: Path) -> list[dict]:
    """All tables of the files in one database file. [{"table", "rows", "file"}]"""
    db.parent.mkdir(parents=True, exist_ok=True)
    db.unlink(missing_ok=True)
    c, used, out = sqlite3.connect(db), set(), []
    c.execute("PRAGMA journal_mode = OFF")
    c.execute("PRAGMA synchronous = OFF")
    try:
        for name, p in files:
            ext, stem = p.suffix.lower(), Path(name).stem
            if ext in (".csv", ".tsv"):
                got = [_put(c, stem, _text(p), used)]
            elif ext in (".xlsx", ".xlsm"):
                import openpyxl
                wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
                got = [_put(c, ws.title if len(wb.sheetnames) > 1 else stem, ws.iter_rows(values_only=True), used) for ws in wb if ws.sheet_state == "visible"]
                wb.close()
            elif ext in (".db", ".sqlite", ".sqlite3"):
                src = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True)
                got = []
                for (t,) in src.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchall():
                    cur = src.execute('SELECT * FROM "' + t.replace('"', '""') + '"')
                    got.append(_put(c, t, [[d[0] for d in cur.description], *cur], used) if len(cur.description) > 1 else None)
                src.close()
            else:
                continue
            out += [{"table": g[0], "rows": g[1], "file": name} for g in got if g and g[1]]
        c.commit()
    except (sqlite3.Error, OSError, KeyError) as e:
        raise CrunchError(f"the tables could not be read: {str(e)[:160]}") from None
    finally:
        c.close()
    if not out:
        raise CrunchError("no table with a header row and rows under it was found")
    return out


def schema(db: Path, tables: list[dict]) -> str:
    from app_studio.runtime.server import read_conn
    c, out = read_conn(db, SECONDS * 5), []
    for t in tables:
        q = '"' + t["table"] + '"'
        cols = [d[0] for d in c.execute(f"SELECT * FROM {q} LIMIT 1").description]
        out.append(f'TABLE {q} ({t["rows"]:,} rows, from {t["file"]})')
        for col in cols[:60]:
            k = '"' + col + '"'
            n, d, lo, hi, nums = c.execute(f"SELECT COUNT({k}), COUNT(DISTINCT {k}), MIN({k}), MAX({k}), SUM(typeof({k}) IN ('integer','real')) FROM {q}").fetchone()
            some = [str(r[0])[:30] for r in c.execute(f"SELECT {k} FROM {q} WHERE {k} IS NOT NULL GROUP BY {k} ORDER BY COUNT(*) DESC LIMIT 12")]
            kind = "number" if nums and nums >= n * .9 else "text"
            out.append(f"  {k} {kind}, {t['rows'] - n:,} empty, {d:,} different, " + (f"from {lo} to {hi}" if kind == "number" or d > 12 else "values " + " / ".join(some)) + (f", e.g. {' / '.join(some[:5])}" if kind == "text" and d > 12 else ""))
    c.close()
    return "\n".join(out)


def _say(v) -> str:
    if v is None:
        return "空"
    if isinstance(v, float):
        return f"{v:.4f}".rstrip("0").rstrip(".") if abs(v) < 1000 else f"{v:.2f}".rstrip("0").rstrip(".")
    return str(v)[:120]


def run(db: Path, sql: str, seconds: float = SECONDS) -> tuple[list[str], list[list]]:
    from app_studio.runtime.server import read_conn
    s = sql.strip().rstrip(";").strip()
    if not re.match(r"(?is)^(select|with)\b", s) or ";" in re.sub(r"'[^']*'|\"[^\"]*\"", "", s):
        raise CrunchError("only one SELECT is allowed")
    c = read_conn(db, seconds)
    try:
        cur = c.execute(s)
        return [d[0] for d in cur.description], [list(r) for r in cur.fetchmany(ROWS)]
    except sqlite3.Error as e:
        raise CrunchError("took longer than the time limit" if "interrupt" in str(e) else str(e)[:200]) from None
    finally:
        c.close()


def findings(db: Path, tables: list[dict], want: str, ask, log=lambda t: None) -> dict:
    """{"text": the answers as lines, "queries": [{"title", "sql", "cols", "rows"}], "failed": [...]}"""
    log("looking at the columns")
    base = f"What it is for: {want}\n\n{schema(db, tables)}"
    got = ask(QUERIES.replace("ROWS", str(ROWS)), base, "queries").get("queries") or []
    good, bad = [], []

    def go(qs):
        for q in qs[:16]:
            if not isinstance(q, dict) or not q.get("sql"):
                continue
            log(f"asking: {str(q.get('title'))[:40]}")
            try:
                cols, rows = run(db, str(q["sql"]))
                (good if rows else bad).append({"title": str(q.get("title") or "")[:160], "sql": q["sql"], **({"cols": cols, "rows": rows} if rows else {"why": "no rows"})})
            except CrunchError as e:
                bad.append({"title": str(q.get("title") or "")[:160], "sql": q["sql"], "why": str(e)})
    go(got)
    if bad:
        again, bad = bad, []
        fixed = ask(QUERIES.replace("ROWS", str(ROWS)), base + "\n\nThese queries failed. Return only these, corrected:\n" + "\n".join(f"- {b['title']}: {b['sql']}\n  {b['why']}" for b in again), "queries").get("queries") or []
        go(fixed)
    if not good:
        raise CrunchError("no question to the data gave an answer: " + (bad[0]["why"] if bad else "the model wrote none"))
    lines = []
    for q in good:
        c, rows = q["cols"], q["rows"]
        lines.append(f"{q['title']}：" + ("，".join(f"{a} = {_say(v)}" for a, v in zip(c, rows[0])) if len(rows) == 1 else "；".join(f"{_say(r[0])} " + "，".join(f"{a} = {_say(v)}" if len(c) > 2 else _say(v) for a, v in zip(c[1:], r[1:])) for r in rows)))
    out = [f"数据范围：{t['file']} 的表「{t['table']}」，共 {t['rows']} 行" for t in tables]
    for q in good:
        if len(q["cols"]) == 1 or len(q["rows"]) == 1:
            out.append(f"{q['title']}：" + "，".join(f"{c} = {_say(v)}" for c, v in zip(q["cols"], q["rows"][0])))
        else:
            out += [f"{q['title']}：{q['cols'][0]} {_say(r[0])}，" + "，".join(f"{c} = {_say(v)}" for c, v in zip(q["cols"][1:], r[1:])) for r in q["rows"]]
    return {"facts": lines, "text": "\n".join(out), "queries": good, "failed": bad}
