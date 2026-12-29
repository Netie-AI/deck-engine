"""Full-stack apps: spec + the user's data in, a working app folder out, checked before it ships.

    assemble(spec, sets, ...)  writes app.json, app.db (tables loaded from the datasets, _docs, _qa, _audit),
                               server.py and static/ (the fixed runtime) into a folder
    govern(folder, ...)        spec, data, SQL, API round trip and a browser run; returns issues

The data rule: a figure the app shows comes from a query over app.db, and app.db holds the user's rows as
read (typed, never aggregated in part). A dataset that cannot be loaded in full is refused.
Privacy: identity numbers (IC, passport, tax, staff numbers) never reach app.db; emails and phones stay only
in columns the spec types email or phone (a CRM's contacts), and are masked in everything a model reads.
"""
from __future__ import annotations

import datetime as dt
import json
import random
import re
import shutil
import sqlite3
import tempfile
import threading
import time
from contextlib import nullcontext
from pathlib import Path
from urllib.parse import urlparse

from deck_engine import budget
from deck_engine.studio import privacy, trace

from . import spec as SP
from . import sqlcheck
from .runtime.server import ApiError, App, calc

RUNTIME = Path(__file__).resolve().parent / "runtime"
SQL_TYPES = {"integer": "INTEGER", "number": "REAL", "money": "REAL", "percent": "REAL", "boolean": "INTEGER"}
MONTH = re.compile(r"^(\d{4})[-/.](\d{1,2})$")
DAY = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[ T].*)?$")
LOCK = None     # set by the studio router: one headless browser at a time


def _issue(rule, severity, msg, where=""):
    return {"rule": rule, "severity": severity, "msg": msg, "file": where}


# ---------------------------------------------------------------- values

def norm_date(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)) and 20000 < v < 80000:          # an Excel serial day
        return (dt.date(1899, 12, 30) + dt.timedelta(days=int(v))).isoformat()
    m = DAY.match(str(v).strip())
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return False
    return False


def norm_month(v):
    if v is None or v == "":
        return None
    s = str(v).strip()
    m = MONTH.match(s) or DAY.match(s)
    if m and 1 <= int(m.group(2)) <= 12:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}"
    return False


def norm(v, typ: str):
    """(value for SQLite, ok). Text columns keep text; a value that does not fit its type is (None, False)."""
    if v is None or (isinstance(v, str) and v.strip() == ""):
        return None, True
    if typ in ("integer", "number", "money", "percent"):
        if isinstance(v, bool):
            return None, False
        if isinstance(v, (int, float)):
            n = v
        else:
            s = str(v).replace(",", "").strip()
            pct = s.endswith("%")
            try:
                n = float(s.rstrip("%"))
            except ValueError:
                return None, False
            if pct and typ == "percent":
                n = n / 100
        if typ == "integer":
            return (int(n), True) if float(n).is_integer() else (None, False)
        return (int(n) if float(n).is_integer() else float(n)), True
    if typ == "date":
        d = norm_date(v)
        return (None, False) if d is False else (d, True)
    if typ == "month":
        d = norm_month(v)
        return (None, False) if d is False else (d, True)
    if typ == "boolean":
        s = str(v).strip().lower()
        if s in ("1", "true", "yes", "y", "on", "是"):
            return 1, True
        if s in ("0", "false", "no", "n", "off", "否"):
            return 0, True
        return None, False
    return (v if isinstance(v, str) else str(v)), True


def scrub(v, col_type: str, private: list[dict]):
    """A text value with identity numbers removed, and emails and phones removed unless the column is for them."""
    if not isinstance(v, str) or not private:
        return v
    for p in private:
        kind, val = p.get("kind"), p.get("value") or ""
        if len(val) < 4 or val not in v:
            continue
        if kind in privacy.IDS or (kind == "email" and col_type != "email") or (kind == "phone" and col_type != "phone"):
            v = v.replace(val, "").strip()
    return v or None


# ---------------------------------------------------------------- app.db

def ddl(name: str, t: dict) -> str:
    cols = t.get("columns") or {}
    key = t.get("key") or "id"
    parts = []
    if key not in cols:
        parts.append('"id" INTEGER PRIMARY KEY')
    for cn, c in cols.items():
        typ = SQL_TYPES.get(c.get("type") or "text", "TEXT")
        if cn == key:
            parts.append(f'"{cn}" {"INTEGER PRIMARY KEY" if typ == "INTEGER" else typ + " PRIMARY KEY NOT NULL"}')
        else:
            parts.append(f'"{cn}" {typ}')
    return f'CREATE TABLE "{name}" ({", ".join(parts)})'


def build_db(spec: dict, sets: list[dict], path: Path, docs: list[dict] | None = None, qa: list[dict] | None = None,
             private: list[dict] | None = None) -> tuple[list[dict], dict]:
    """Write app.db. Returns (issues, data report)."""
    issues, report = [], {"tables": [], "docs": 0, "qa": 0}
    by_name = {ds["name"]: ds for ds in sets}
    path.unlink(missing_ok=True)
    c = sqlite3.connect(path)
    try:
        c.execute("CREATE TABLE _audit (id INTEGER PRIMARY KEY, at TEXT, user TEXT, tbl TEXT, rid TEXT, action TEXT, before TEXT, after TEXT, batch INTEGER)")
        c.execute("CREATE TABLE _notes (id INTEGER PRIMARY KEY, at TEXT, user TEXT, tbl TEXT, rid TEXT, text TEXT)")
        c.execute("CREATE TABLE _meta (k TEXT PRIMARY KEY, v TEXT)")
        for name, t in (spec.get("tables") or {}).items():
            cols = t.get("columns") or {}
            key = t.get("key") or "id"
            c.execute(ddl(name, t))
            ds = by_name.get(t.get("from")) if t.get("from") else None
            if not ds and t.get("seed"):
                ds = {"name": f"seed:{name}", "rows": [r for r in t["seed"] if isinstance(r, dict)], "columns": []}
                report.setdefault("assumptions", []).append({"table": name, "rows": len(ds["rows"])})
            rep = {"table": name, "from": t.get("from"), "rows": 0, "of": len(ds["rows"]) if ds else 0}
            if ds:
                bad: dict[str, list] = {}
                rows = []
                for r in ds["rows"]:
                    row = {}
                    for cn, cd in cols.items():
                        src = cd.get("from") or cn
                        if src not in r:
                            continue
                        v, ok = norm(r.get(src), cd.get("type") or "text")
                        if not ok:
                            bad.setdefault(cn, []).append(r.get(src))
                        row[cn] = scrub(v, cd.get("type") or "text", private or [])
                    for cn, cd in cols.items():
                        if cd.get("calc") and row.get(cn) is None:
                            row[cn] = calc(cd["calc"], row)
                    rows.append(row)
                for cn, vals in bad.items():
                    ex = ", ".join(repr(x)[:24] for x in list(dict.fromkeys(map(str, vals)))[:3])
                    issues.append(_issue("data-type", "warn", f"tables.{name}.columns.{cn}: {len(vals)} value(s) are not a "
                                                              f"{cols[cn].get('type')} and were left empty (e.g. {ex})", f"tables.{name}"))
                if key in cols:
                    keys = [row.get(key) for row in rows]
                    blank = sum(1 for k in keys if k in (None, ""))
                    dups = sorted({str(k) for k in keys if k not in (None, "") and keys.count(k) > 1})[:5]
                    if (blank and SQL_TYPES.get(cols[key].get("type") or "text") != "INTEGER") or dups:
                        issues.append(_issue("data-key", "fail", f"tables.{name}.key: '{key}' must be unique and filled; "
                                                                 + (f"{blank} blank" if blank else "") + (" " if blank and dups else "")
                                                                 + (f"repeats {', '.join(dups)}" if dups else "")
                                                                 + "; pick another key or let the app number the rows (drop key)", f"tables.{name}"))
                        continue
                ins = [k for k in cols if any(k in row for row in rows)]
                if ins:
                    c.executemany(f'INSERT INTO "{name}" ({", ".join(chr(34) + k + chr(34) for k in ins)}) VALUES ({", ".join("?" * len(ins))})',
                                  [[row.get(k) for k in ins] for row in rows])
                rep["rows"] = c.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                if rep["rows"] != rep["of"]:
                    issues.append(_issue("data-partial", "fail", f"tables.{name}: loaded {rep['rows']} of {rep['of']} rows; a table is "
                                                                 "loaded in full or not at all", f"tables.{name}"))
                for cn, cd in cols.items():
                    if cd.get("options"):
                        stray = c.execute(f'SELECT "{cn}", COUNT(*) FROM "{name}" WHERE "{cn}" IS NOT NULL AND "{cn}" <> \'\' '
                                          f'AND "{cn}" NOT IN ({", ".join("?" * len(cd["options"]))}) GROUP BY 1 ORDER BY 2 DESC LIMIT 5',
                                          [str(o) for o in cd["options"]]).fetchall()
                        if stray:
                            issues.append(_issue("data-options", "fail", f"tables.{name}.columns.{cn}: the data has values outside its options: "
                                                                         + ", ".join(f"{v!r} ({n})" for v, n in stray)
                                                                         + "; those rows match no lane, filter or form choice. Use the data's own values as options (in workflow "
                                                                         "order), or map them", f"tables.{name}"))
            report["tables"].append(rep)
        for name, t in (spec.get("tables") or {}).items():
            for cn, cd in (t.get("columns") or {}).items():
                ref = cd.get("ref")
                if not ref or ref not in (spec.get("tables") or {}):
                    continue
                rk = (spec["tables"][ref].get("key") or "id")
                n, ex = c.execute(f'SELECT COUNT(*), group_concat(DISTINCT "{cn}") FROM "{name}" WHERE "{cn}" IS NOT NULL AND "{cn}" <> \'\' '
                                  f'AND "{cn}" NOT IN (SELECT "{rk}" FROM "{ref}")').fetchone()
                if n:
                    issues.append(_issue("data-ref", "warn", f"tables.{name}.columns.{cn}: {n} row(s) point to {ref} records that do not exist "
                                                             f"({(ex or '')[:60]}); the joins will drop them", f"tables.{name}"))
        try:
            c.execute("CREATE VIRTUAL TABLE _docs USING fts5(doc, title, level UNINDEXED, body, pos UNINDEXED, tokenize='trigram')")
        except sqlite3.OperationalError:
            c.execute("CREATE VIRTUAL TABLE _docs USING fts5(doc, title, level UNINDEXED, body, pos UNINDEXED)")
        pos = 0
        for d in docs or []:
            for s in d.get("sections") or []:
                body = "\n".join([s.get("text") or ""] + [f"- {i}" for i in s.get("items") or []]).strip()
                c.execute("INSERT INTO _docs (doc, title, level, body, pos) VALUES (?, ?, ?, ?, ?)",
                          (d.get("name") or "", s.get("title") or "", int(s.get("level") or 1), body, pos))
                pos += 1
        report["docs"] = pos
        c.execute("CREATE TABLE _qa (id INTEGER PRIMARY KEY, q TEXT, a TEXT, doc TEXT)")
        c.executemany("INSERT INTO _qa (q, a, doc) VALUES (?, ?, ?)", [(x.get("q"), x.get("a"), x.get("doc") or "") for x in qa or []])
        report["qa"] = len(qa or [])
        c.executemany("INSERT INTO _meta (k, v) VALUES (?, ?)", [("built", dt.datetime.now().isoformat(timespec="seconds")),
                                                                 ("report", json.dumps(report, ensure_ascii=False))])
        c.commit()
    finally:
        c.close()
    return issues, report


# ---------------------------------------------------------------- the folder

def assemble(spec: dict, sets: list[dict], out: Path, docs: list[dict] | None = None, qa: list[dict] | None = None,
             private: list[dict] | None = None, sources: list[str] | None = None) -> tuple[list[dict], dict]:
    """Write the app folder. Returns (data issues, data report)."""
    out.mkdir(parents=True, exist_ok=True)
    spec = json.loads(json.dumps(spec))
    spec.setdefault("version", 1)
    spec["app"]["kind"] = SP.kind_of(spec["app"].get("kind"))
    if sources:
        spec["sources"] = list(dict.fromkeys(sources))[:20]
    (out / "app.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    issues, report = build_db(spec, sets, out / "app.db", docs, qa, private)
    shutil.copy2(RUNTIME / "server.py", out / "server.py")
    shutil.copytree(RUNTIME / "static", out / "static", dirs_exist_ok=True)
    (out / "run.cmd").write_text('@echo off\r\ncd /d "%~dp0"\r\npy -3 server.py %* || python server.py %*\r\n', encoding="ascii")
    (out / "run.sh").write_text('#!/bin/sh\ncd "$(dirname "$0")" && exec python3 server.py "$@"\n', encoding="ascii")
    title = spec["app"].get("title") or "App"
    (out / "README.txt").write_text(
        f"{title}\n\nStart: double-click run.cmd (Windows) or run ./run.sh, then open http://127.0.0.1:8800/\n"
        "Needs Python 3.10 or later and nothing else. Data lives in app.db (SQLite); every change is kept in its _audit\n"
        "table and can be undone from the record's history. Made with App Studio.\n", encoding="utf-8")
    return issues, report


def files_of(folder: Path) -> dict[str, bytes]:
    return {f.relative_to(folder).as_posix(): f.read_bytes() for f in sorted(folder.rglob("*")) if f.is_file()}


# ---------------------------------------------------------------- governance

def sample_value(app: App, table: str, col: str, c: dict):
    if c.get("default") not in (None, "me", "today", "now"):
        return c["default"]
    if c.get("options"):
        return c["options"][0]
    if c.get("ref"):
        rk = app.tables[c["ref"]].get("key") or "id"
        rows = app.run_sql(f'SELECT "{rk}" AS k FROM "{c["ref"]}" LIMIT 1', {}, 1)["rows"]
        return rows[0]["k"] if rows else None
    typ = c.get("type") or "text"
    if typ in ("integer", "number", "money"):
        return max(1, c.get("min") or 1)
    if typ == "percent":
        return 0.5 if (c.get("max") is None or c["max"] >= 0.5) else c["max"]
    if typ == "date":
        return dt.date.today().isoformat()
    if typ == "month":
        return dt.date.today().strftime("%Y-%m")
    if typ == "boolean":
        return True
    if typ == "email":
        return f"check{random.randint(1000, 9999)}@example.com"
    if typ == "url":
        return "https://example.com/"
    return f"Check record {random.randint(1000, 9999)}"


def roundtrip(folder: Path) -> list[dict]:
    """Create, read, update, undo, delete and undo again on every editable table, through the same entry the
    HTTP server uses, on a copy of app.db. Proves the front end's calls reach the database and come back."""
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "app.db"
        shutil.copy2(folder / "app.db", db)
        app = App(folder, db)

        def call(method, path, body=None):
            path, _, query = path.partition("?")
            st, _ct, blob = app.handle(method, path, query, json.dumps(body).encode() if body is not None else None, "studio check")
            return st, json.loads(blob.decode("utf-8")) if blob else {}

        st, j = call("GET", "/api/spec")
        if st != 200:
            return [_issue("api", "fail", f"GET /api/spec failed: {j.get('error')}")]
        for qn in app.queries:
            st, j = call("GET", f"/api/q/{qn}")
            if st != 200:
                out.append(_issue("api", "fail", f"queries.{qn}: the API answers {st}: {j.get('error')}", f"queries.{qn}"))
        for f in app.filters:
            st, j = call("GET", f"/api/options/{f}")
            if st != 200:
                out.append(_issue("api", "fail", f"filters '{f}': its options do not load: {j.get('error')}", "filters"))
        for name, t in app.tables.items():
            st, j = call("GET", f"/api/t/{name}?limit=5")
            if st != 200:
                out.append(_issue("api", "fail", f"tables.{name}: the list does not load: {j.get('error')}", f"tables.{name}"))
                continue
            if not t.get("edit"):
                continue
            key = t.get("key") or "id"
            cols = t.get("columns") or {}
            body = {}
            for cn, c in cols.items():
                if c.get("computed") or c.get("calc") or (cn == key and (c.get("type") or "integer") == "integer"):
                    continue
                if c.get("required") or c.get("options") or cn == key or c.get("unique"):
                    v = sample_value(app, name, cn, c)
                    if v is None and c.get("required"):
                        out.append(_issue("api", "warn", f"tables.{name}: no {c['ref']} record exists to point {cn} at, so adding one was not tried", f"tables.{name}"))
                        body = None
                        break
                    if c.get("unique") and isinstance(v, str) and (c.get("type") or "text") == "text" and not c.get("options"):
                        v = f"{v} {random.randint(10000, 99999)}"
                    body[cn] = v
            if body is None:
                continue
            st, j = call("POST", f"/api/t/{name}", body)
            if st != 201:
                out.append(_issue("crud", "fail", f"tables.{name}: adding a record fails ({st}): {j.get('error')}; sent {json.dumps(body, ensure_ascii=False)[:160]}", f"tables.{name}"))
                continue
            rid = j["row"][key]
            st, j2 = call("GET", f"/api/t/{name}/{rid}")
            if st != 200:
                out.append(_issue("crud", "fail", f"tables.{name}: a new record cannot be read back ({j2.get('error')})", f"tables.{name}"))
                continue
            edit_col = next((cn for cn, c in cols.items() if cn != key and not c.get("ref") and not c.get("calc") and not c.get("unique")
                             and (c.get("type") or "text") in ("text", "integer", "number", "money")), None)
            if edit_col:
                nv = "Changed by check" if (cols[edit_col].get("type") or "text") == "text" and not cols[edit_col].get("options") else None
                if cols[edit_col].get("options"):
                    nv = cols[edit_col]["options"][-1]
                elif nv is None:
                    nv = 2
                st, j3 = call("PATCH", f"/api/t/{name}/{rid}", {edit_col: nv})
                if st != 200:
                    out.append(_issue("crud", "fail", f"tables.{name}: editing {edit_col} fails: {j3.get('error')}", f"tables.{name}"))
                elif j3.get("audit"):
                    st, j4 = call("POST", f"/api/undo/{j3['audit']}")
                    back = call("GET", f"/api/t/{name}/{rid}")[1].get("row", {})
                    if st != 200 or back.get(edit_col) != j2["row"].get(edit_col):
                        out.append(_issue("crud", "fail", f"tables.{name}: undoing an edit does not restore it ({j4.get('error') or back.get(edit_col)})", f"tables.{name}"))
            st, j5 = call("DELETE", f"/api/t/{name}/{rid}")
            if st != 200:
                out.append(_issue("crud", "fail", f"tables.{name}: deleting fails: {j5.get('error')}", f"tables.{name}"))
                continue
            st, _ = call("POST", f"/api/undo/{j5['audit']}")
            if st != 200 or call("GET", f"/api/t/{name}/{rid}")[0] != 200:
                out.append(_issue("crud", "fail", f"tables.{name}: undoing a delete does not bring the record back", f"tables.{name}"))
            for cn, c in cols.items():
                if c.get("required") and cn != key and c.get("default") is None:      # one with a default is filled, not refused
                    st, j6 = call("POST", f"/api/t/{name}", {k: v for k, v in body.items() if k != cn})
                    if st == 201:
                        out.append(_issue("crud", "fail", f"tables.{name}: a record without {cn} (required) was accepted", f"tables.{name}"))
                    break
    return out


def own_request(url: str, base: str) -> bool:
    """True when the walk may load this URL: the app itself, or a data/blob/about URL.
    Chrome on Windows sometimes asks for localhost while the server is bound to 127.0.0.1."""
    if url.startswith(("data:", "blob:", "about:")):
        return True
    if url.startswith(base):
        return True
    b, u = urlparse(base), urlparse(url)
    local = {"127.0.0.1", "localhost", "::1"}
    return (u.scheme == b.scheme and (u.hostname or "") in local and (b.hostname or "") in local
            and (u.port or 80) == (b.port or 80))


def browse(folder: Path, shots: Path | None = None, timeout_ms: int = 10000, waiting: set[str] | None = None) -> list[dict]:
    """Serve a copy of the app, open every screen in headless Chrome with the network outside the app blocked,
    add a record through the UI form, and look at a phone-width first screen. Screenshots go to `shots`."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return [_issue("run", "warn", "the app was not opened: Playwright is not installed")]
    from .runtime import server as srv
    out: list[dict] = []
    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp) / "app"
        shutil.copytree(folder, site)
        httpd = srv.serve(site, port=8890 + random.randint(0, 80), open_browser=False, quiet=True)
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}/"
        try:
            with (LOCK or nullcontext()), sync_playwright() as p:
                browser = None
                for ch in ("chrome", "msedge", None):
                    try:
                        browser = p.chromium.launch(channel=ch) if ch else p.chromium.launch()
                        break
                    except Exception:
                        continue
                if browser is None:
                    return [_issue("run", "warn", "the app was not opened: no Chrome, Edge or Playwright Chromium")]
                try:
                    try:
                        out += _walk(browser, base, site, shots, timeout_ms, waiting or set())
                    except Exception as e:      # a busy machine: one more try with more time, then a finding, not a crash
                        if type(e).__name__ not in ("TimeoutError", "Error"):
                            raise
                        try:
                            out += _walk(browser, base, site, shots, timeout_ms * 3, waiting or set())
                        except Exception as e2:
                            if type(e2).__name__ not in ("TimeoutError", "Error"):
                                raise
                            lines = str(e2).splitlines()
                            at = next((x.strip() for x in lines if "locator(" in x or "waiting for" in x), "")
                            out.append(_issue("run", "fail", f"the app did not open in the browser within {timeout_ms * 3 // 1000} s: "
                                                             f"{lines[0][:160] if lines else type(e2).__name__}"
                                                             + (f" (at {at[:160]})" if at and at not in lines[0] else "")
                                                             + ". If the machine is busy, build again; if it repeats, that element is the problem"))
                finally:
                    browser.close()
        finally:
            httpd.shutdown()
            httpd.server_close()
    return out


def _settle(page, timeout_ms: int):
    t0 = time.time()
    while time.time() - t0 < timeout_ms / 1000:
        if page.evaluate("() => !!document.querySelector('#main .w') && document.querySelectorAll('[data-state=loading]').length === 0"):
            return True
        page.wait_for_timeout(100)
    return False


def _open(page, sid: str, timeout_ms: int) -> bool:
    """Click a screen's tab, wait until that screen is the one drawn (the runtime marks its tab and draws
    its widgets in one step), then until its widgets have loaded. Without the first wait a slow browser
    still shows the last screen and `_settle` passes on it. When the click changes the hash (the first
    screen is drawn with an empty hash, and its tab is then clicked) the tab is already selected and the
    redraw comes in a later task: the cards drawn before the click are marked and the wait goes on until
    they are gone, so `_settle` never passes on a screen that is about to be replaced."""
    redraw = page.evaluate("""sid => {
      if (location.hash === '#/s/' + encodeURIComponent(sid)) return false;
      document.querySelectorAll('#main .w').forEach(function (e) { e.setAttribute('data-walk-old', '1'); });
      return true;
    }""", sid)
    page.locator(f"#tab-{sid}").click()
    try:
        page.wait_for_selector(f'#tab-{sid}[aria-selected="true"]', timeout=timeout_ms)
        if redraw:
            page.wait_for_function("() => !document.querySelector('[data-walk-old]')", timeout=timeout_ms)
    except Exception:
        return False
    return _settle(page, timeout_ms)


def _walk(browser, base: str, site: Path, shots: Path | None, timeout_ms: int, waiting: set[str] = frozenset()) -> list[dict]:
    out, errors, blocked = [], [], []
    ctx = browser.new_context(viewport={"width": 1366, "height": 900}, service_workers="block")

    def route(r):
        u = r.request.url
        if own_request(u, base):
            return r.continue_()
        blocked.append(u[:120])
        return r.abort()
    ctx.route("**/*", route)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)[:300]))
    page.on("console", lambda m: errors.append(m.text[:300]) if m.type == "error" else None)
    page.goto(base, wait_until="load", timeout=timeout_ms)
    page.wait_for_selector(".tabs [role=tab], .fatal", timeout=timeout_ms)
    if page.locator(".fatal").count():
        return [_issue("run", "fail", "the app did not start: " + page.locator(".fatal").inner_text()[:200])]
    spec = json.loads((site / "app.json").read_text(encoding="utf-8"))
    for si, s in enumerate(spec.get("screens") or []):
        budget.check(f"screen {si + 1} open", si + 1, len(spec["screens"]))
        if not _open(page, s["id"], timeout_ms):
            out.append(_issue("run", "fail", f"screens[{si}] ({s.get('title')}): widgets still loading after {timeout_ms // 1000}s", f"screens[{si}]"))
        for e in page.evaluate("() => [...document.querySelectorAll('[data-state=error]')].map(w => w.id + ': ' + (w.querySelector('.w-error') || {}).textContent)"):
            out.append(_issue("run", "fail", f"screens[{si}] ({s.get('title')}): a widget failed: {e}", f"screens[{si}]"))
        ids = page.evaluate("() => [...document.querySelectorAll('[data-state=empty]')].map(w => w.id)")
        ws = s.get("widgets") or []
        def _qs(w):
            return {w.get("query")} | {it.get("query") for it in w.get("items") or [] if isinstance(it, dict)} - {None}
        held = [i for i in ids if i.startswith(f"w-{s['id']}-") and i.rsplit("-", 1)[-1].isdigit()
                and int(i.rsplit("-", 1)[-1]) < len(ws) and _qs(ws[int(i.rsplit("-", 1)[-1])]) and _qs(ws[int(i.rsplit("-", 1)[-1])]) <= waiting]
        if len(ids) > len(held):
            out.append(_issue("run", "warn", f"screens[{si}] ({s.get('title')}): {len(ids) - len(held)} widget(s) show nothing", f"screens[{si}]"))
        if held:
            out.append(_issue("run", "info", f"screens[{si}] ({s.get('title')}): {len(held)} widget(s) stay empty until people add records", f"screens[{si}]"))
        if shots:
            shots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shots / f"screen-{si + 1}-{s['id']}.png"), full_page=True)
    # phone width
    page.set_viewport_size({"width": 390, "height": 800})
    page.goto(base, wait_until="load", timeout=timeout_ms)
    _settle(page, timeout_ms)
    wide = page.evaluate("() => document.documentElement.scrollWidth")
    if wide > 400:
        out.append(_issue("mobile", "warn", f"the first screen is {wide}px wide on a 390px phone (sideways scroll)"))
    if shots:
        page.screenshot(path=str(shots / "phone.png"))
    page.set_viewport_size({"width": 1366, "height": 900})
    page.goto(base, wait_until="load", timeout=timeout_ms)
    page.wait_for_selector(".tabs [role=tab]", timeout=timeout_ms)
    # a user who opens an app that asks for a name sets it first (top right), as the app tells them to
    who = page.locator("button.who")
    if who.count():
        who.first.click()
        page.wait_for_selector("#drawer.open form input", timeout=timeout_ms)
        page.locator("#drawer.open form input").first.fill("UI check")
        page.locator("#drawer.open form button[type=submit]").first.click()
        page.wait_for_timeout(400)
    # add a record through the UI
    for si, s in enumerate(spec.get("screens") or []):
        w = next((w for w in s.get("widgets") or [] if w.get("type") == "records" and (spec["tables"].get(w.get("table")) or {}).get("edit")), None)
        if not w:
            continue
        btn = page.locator(".w-records button.primary").first
        stuck = "() => [...document.querySelectorAll('.w-records')].some(w => w.getAttribute('data-state') === 'loading')"
        for attempt in range(2):     # a list still loading is not a list without a button: reload once (issue #38)
            _open(page, s["id"], timeout_ms)
            try:   # the records list draws its Add button after its rows load
                btn.wait_for(state="visible", timeout=timeout_ms)
            except Exception:
                pass
            if btn.count() or not page.evaluate(stuck):
                break
            if attempt == 0:
                page.goto(base, wait_until="load", timeout=timeout_ms)
                page.wait_for_selector(".tabs [role=tab]", timeout=timeout_ms)
        if not btn.count() and page.evaluate(stuck):
            out.append(_issue("run", "fail", f"screens[{si}]: the records list of {w['table']} did not load within "
                                             f"{2 * timeout_ms // 1000} s, also after a reload", f"screens[{si}]"))
            break
        if not btn.count():
            seen = page.evaluate("""() => {
              const ws = [...document.querySelectorAll('.w-records')];
              const tab = document.querySelector('.tabs [aria-selected=true]');
              return 'tab ' + (tab ? tab.id : 'none') + ', hash ' + location.hash + ', lists ' +
                (ws.map(w => w.id + ' ' + w.getAttribute('data-state') + ' ' + (w.textContent || '').trim().slice(0, 60)).join('; ') || 'none');
            }""")
            out.append(_issue("ui", "fail", f"screens[{si}]: the records list of {w['table']} has no Add button (seen: {seen})", f"screens[{si}]"))
            break
        btn.click()
        page.wait_for_selector("#drawer.open form", timeout=timeout_ms)
        page.evaluate("""() => {
          const f = document.querySelector('#drawer form');
          const d = new Date(), today = new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
          for (const el of f.querySelectorAll('[required]')) {
            if (el.value) continue;
            if (el.tagName === 'SELECT') { const o = [...el.options].find(o => o.value); if (o) el.value = o.value; }
            else if (el.type === 'number') el.value = '1';
            else if (el.type === 'date') el.value = today;
            else if (el.type === 'month') el.value = today.slice(0, 7);
            else if (el.type === 'email') el.value = 'ui.check@example.com';
            else el.value = 'UI check ' + Math.floor(Math.random() * 100000);
          }
        }""")
        page.locator("#drawer form button[type=submit]").click()
        page.wait_for_timeout(600)
        msg = page.locator("#drawer .form-msg").first.inner_text() if page.locator("#drawer .form-msg").count() else ""
        if msg.strip():
            out.append(_issue("ui", "fail", f"screens[{si}]: adding a {w['table']} record through the form fails: {msg.strip()[:200]}", f"screens[{si}]"))
        elif "show" not in (page.locator("#toast").get_attribute("class") or ""):
            out.append(_issue("ui", "warn", f"screens[{si}]: adding a {w['table']} record showed no confirmation", f"screens[{si}]"))
        break
    ctx.close()
    for e in list(dict.fromkeys(errors))[:6]:
        if "widget failed" in e:
            continue
        out.append(_issue("script", "fail", f"script error: {e}"))
    for u in list(dict.fromkeys(blocked))[:5]:
        out.append(_issue("network", "fail", f"the app tried to load {u} (blocked)"))
    return out


def figures(spec: dict, sets: list[dict], free_text: str) -> list[dict]:
    """A figure typed into words people read (titles, notes, labels, text) must be a cell of the user's data or a
    number in their own words; every other figure is bound with {{query.column}} so it follows the data. Small
    whole numbers (31 or less: days, top 10) and years pass."""
    out = []
    cells = set()
    for ds in sets:
        for r in ds.get("rows") or []:
            for v in r.values():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    for x in (v, v * 100, v / 100):
                        cells.add(round(abs(float(x)), 6))
    free = {round(abs(x), 6) for x in trace.free_numbers(free_text)}
    items = [(f"screens[{si}]", {k: s.get(k) for k in ("title", "intro") if s.get(k)}) for si, s in enumerate(spec.get("screens") or [])]
    items += [(f"screens[{si}].widgets[{wi}]", w) for si, s in enumerate(spec.get("screens") or []) for wi, w in enumerate(s.get("widgets") or [])
              if isinstance(w, dict)]
    items.append(("app", {k: (spec.get("app") or {}).get(k) for k in ("title", "purpose") if (spec.get("app") or {}).get(k)}))
    for where, obj in items:
        for path, txt in SP.texts(obj):
            bad = []
            for v, dec, scale in trace.tokens(SP.BIND.sub(" ", txt)):
                ax = abs(v)
                if scale == 1 and dec == 0 and (ax <= 31 or 1900 <= ax <= 2100):
                    continue
                if round(ax, 6) in free or round(ax, 6) in cells or round(ax / scale, 6) in free:
                    continue
                bad.append(trace._show(v, dec, scale))
            for b in bad[:3]:
                out.append(_issue("untraced", "fail", f"{where}.{path}: types the figure {b}, which is not a cell of the data or a number "
                                                      "in the request. Bind it with {{query.column}}; a target or threshold goes in a "
                                                      "table or a number filter people can change", where))
    return out


CURRENCY = {"MYR": r"(?<![A-Za-z])(RM|MYR)(?![A-Za-z])|ringgit", "SGD": r"S\$|(?<![A-Za-z])SGD(?![A-Za-z])",
            "USD": r"(?<![SA])\$|(?<![A-Za-z])USD(?![A-Za-z])|dollar", "CNY": r"[¥￥元]|(?<![A-Za-z])(CNY|RMB)(?![A-Za-z])|人民币",
            "EUR": r"€|(?<![A-Za-z])EUR(?![A-Za-z])|euro", "GBP": r"£|(?<![A-Za-z])GBP(?![A-Za-z])|pound sterling",
            "JPY": r"円|(?<![A-Za-z])JPY(?![A-Za-z])", "IDR": r"(?<![A-Za-z])(Rp|IDR)(?![A-Za-z])", "THB": r"฿|(?<![A-Za-z])THB(?![A-Za-z])|baht"}


def currency(spec: dict, sets: list[dict], free_text: str) -> list[dict]:
    """app.currency puts a currency on every money figure; it must be the one the user's files or words name."""
    code = (spec.get("app") or {}).get("currency")
    if not code:
        return []
    said = free_text + " " + " ".join(f"{ds.get('name')} {ds.get('label') or ''} " + " ".join(str(c.get("key")) for c in ds.get("columns") or [])
                                      for ds in sets)
    said += " " + " ".join(str(v) for ds in sets for r in (ds.get("rows") or [])[:200] for v in r.values() if isinstance(v, str))
    named = [k for k, rx in CURRENCY.items() if re.search(rx, said, re.I)]
    if not named:
        return [_issue("currency", "warn", f"app.currency: {code}, but no file and no line of the request names a currency; leave "
                                           "currency out (money then shows plain numbers) unless the user says which", "app")]
    if code not in named:
        return [_issue("currency", "warn", f"app.currency: {code}, but the data names {', '.join(named)}; use that", "app")]
    return []


def govern(folder: Path, sets: list[dict], free_text: str = "", data_issues: list[dict] | None = None, shots: Path | None = None,
           run_browser: bool = True) -> tuple[list[dict], dict]:
    """Every check, in order; later steps are skipped when an earlier one makes them meaningless.
    Returns (issues, results of the queries)."""
    spec = json.loads((folder / "app.json").read_text(encoding="utf-8"))
    E, W = SP.validate(spec, {ds["name"]: ds for ds in sets})
    issues = [_issue("spec", "fail", e, e.split(":")[0]) for e in E]
    for w in W:     # "info: ..." is something to know, not to fix (a column people fill in): it costs no points
        info = w.startswith("info: ")
        w = w[6:] if info else w
        issues.append(_issue("spec", "info" if info else "warn", w, w.split(":")[0]))
    issues += data_issues or []
    issues += figures(spec, sets, free_text) + currency(spec, sets, free_text)
    if E:
        return issues, {}
    app = App(folder)
    sql_issues, results = sqlcheck.run(app)
    issues += sql_issues + sqlcheck.widgets(spec, results) + sqlcheck.declared(app) + sqlcheck.grains(app, results)
    if not any(x["severity"] == "fail" and x["rule"] == "sql" for x in sql_issues):
        issues += sqlcheck.reconcile(app)
    if (spec["app"].get("kind") in ("insights", "ops")) and not spec.get("checks"):
        issues.append(_issue("checks", "warn", "checks: none declared; add at least one SELECT that ties a breakdown to its total"))
    if any(x["severity"] == "fail" and x["rule"] in ("sql", "data-key") for x in issues):
        return issues, results
    issues += roundtrip(folder)
    if run_browser:
        waiting = {x["file"].split(".", 1)[1] for x in sql_issues if x["rule"] == "sql-empty" and x["severity"] == "info"}
        issues += browse(folder, shots, waiting=waiting)
    return issues, results


def report(issues: list[dict], data: dict | None = None) -> dict:
    fails = sum(1 for x in issues if x["severity"] == "fail")
    warns = sum(1 for x in issues if x["severity"] == "warn")
    return {"issues": issues, "fails": fails, "warns": warns, "ok": fails == 0, "score": max(0, 100 - 20 * fails - 4 * warns),
            "data": data or {}}


def repair_lines(issues: list[dict], limit: int = 30) -> list[str]:
    """What a model gets back: fails first, then warnings, each a line that says where and what to do."""
    f = [x["msg"] for x in issues if x["severity"] == "fail"]
    w = [x["msg"] for x in issues if x["severity"] == "warn"]
    i = [x["msg"] for x in list({x["msg"]: x for x in issues if x["severity"] == "info"}.values())]
    return (f + [f"(warning) {m}" for m in w] + [f"(info, nothing to change) {m}" for m in i])[:limit]
