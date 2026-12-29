"""Data sources. A spec names datasets; charts, tables, KPIs and text bind to them.

    "data": {
      "by_site": {"from": "dms", "table": "inventory", "space_id": "sp_warehouse_ops",
                  "group_by": "location_id", "agg": {"stock_kg": "sum:quantity_kg", "skus": "count"},
                  "sort": "-stock_kg", "top": 8},
      "plan":    {"from": "file", "path": "plan.csv"},
      "extra":   {"from": "rows", "rows": [{"region": "North", "sales": 12}]}
    }

    chart  {"type": "chart", "chart": "column", "data": "by_site", "x": "location_id", "y": ["stock_kg"]}
           scatter / bubble: {"data": "skus", "label": "sku", "x": "cost", "y": "margin", "size": "sales"}
    table  {"type": "table", "data": "by_site"}         columns are optional; without them they come from the rows
    kpis   {"type": "kpis", "data": "totals", "items": [{"label": "Stock", "field": "stock_kg", "unit": " kg"}]}
    text   any string: "{{totals.stock_kg}} kg in {{by_site.#}} sites", "{{by_site[0].location_id}}",
           "{{totals.share:.1%}}" (a Python format spec after the colon)

Transform, in this order:
    derive        {out: "op:a:b"} per row; op add | sub | mul | div | pct (a / b * 100); a, b columns or numbers
    filter        {col: value | [values] | {lt|lte|gt|gte|ne: number}}
    group_by      col | [cols]
    agg           {out: "sum:col" | "avg:col" | "min:col" | "max:col" | "count" | "count:col" | "first:col" | "last:col"}
                  (agg with no group_by gives one row)
    derive_after  like derive, on the aggregated rows (e.g. a share of two sums)
    select [cols], sort "col" | "-col" | [..], top N

Adapters:
    rows  inline rows in the spec.
    file  CSV or JSON next to the spec. CLI only; refused in server mode.
    dms   Netie DMS over HTTP: GET /v1/library/warehouse/tables and /v1/library/warehouse/{table}/preview,
          paged, under the named Space (DMS applies the Space grant and refuses tables outside it).
          The DMS URL is the engine's own setting (DECK_ENGINE_DMS_URL, or --dms on the CLI), never a
          spec field, so a spec cannot point the server at another host. The engine sends no key.

Numbers are copied from rows or computed by the declared transform; nothing else makes a figure.
The report lists every dataset with its origin, scope, row counts and transform. A table the engine
cannot read in full (more than MAX_ROWS rows) is refused, never aggregated in part.
"""
from __future__ import annotations

import copy
import csv
import io
import json
import math
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from . import charts, compose

ADAPTERS = {
    "rows": "inline rows: {from: rows, rows: [{...}]}",
    "file": "CSV or JSON beside the spec: {from: file, path} (CLI only)",
    "dms": "Netie DMS warehouse table under a Space: {from: dms, table, space_id}",
    "dropconvert": "local DropConvert when it is running: {from: dropconvert, query} or {from: dropconvert, doc}",
}
POLICY: dict[str, Any] = {"server": False, "dms_url": os.environ.get("DECK_ENGINE_DMS_URL") or None,
                          "transport": None, "timeout": float(os.environ.get("DECK_ENGINE_DMS_TIMEOUT", "20"))}
MAX_ROWS = 10_000
MAX_SETS = 20
PAGE = 500
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,63}$")
TABLE = re.compile(r"^[A-Za-z0-9_.]{1,120}$")
SPACE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
AGGS = ("sum", "avg", "min", "max", "count", "first", "last")
KEYS = {"from", "table", "space_id", "path", "rows", "query", "doc", "folder", "derive", "filter",
        "group_by", "agg", "derive_after", "select", "sort", "top"}
STEPS = ("derive", "filter", "group_by", "agg", "derive_after", "select", "sort", "top")
REF = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_-]*)(?:\[(\d+)\])?\.(#|[^{}:]+?)\s*(?::([^{}]*))?\}\}")
BOUND = ("chart", "table", "kpis")


class DataError(ValueError):
    def __init__(self, errors: list[str], status: int = 422):
        super().__init__("; ".join(errors))
        self.errors = errors
        self.status = status


# ---------------------------------------------------------------- DMS

def _origin(url: str) -> str:
    """scheme://host:port only, so a URL with user:pass@ never reaches a report."""
    u = urlsplit(url)
    host = u.hostname or ""
    return f"{u.scheme}://{host}" + (f":{u.port}" if u.port else "")


class Dms:
    """Read-only DMS client. One instance per resolve; nothing is cached across requests."""

    def __init__(self, url: str | None = None, transport=None, timeout: float | None = None):
        url = url or POLICY["dms_url"]
        if not url:
            raise DataError(["dms: no DMS URL; set DECK_ENGINE_DMS_URL (server) or pass --dms (CLI)"])
        if urlsplit(url).scheme not in ("http", "https"):
            raise DataError([f"dms: URL must be http or https, got '{_origin(url)}'"])
        import httpx
        self.origin = _origin(url)
        self._seen: dict[tuple, dict] = {}
        self._http = httpx.Client(base_url=url.rstrip("/"), timeout=timeout or POLICY["timeout"],
                                  transport=transport or POLICY["transport"], follow_redirects=False,
                                  headers={"User-Agent": "deck-engine"})

    def close(self):
        self._http.close()

    def _get(self, path: str, params: dict) -> Any:
        import httpx
        try:
            r = self._http.get(path, params={k: v for k, v in params.items() if v is not None})
        except httpx.HTTPError as e:
            raise DataError([f"dms: unreachable at {self.origin} ({type(e).__name__})"], status=502) from None
        if r.status_code == 200:
            try:
                return r.json()
            except ValueError:
                raise DataError([f"dms: {path} did not return JSON"], status=502) from None
        try:
            detail = r.json().get("detail")
        except (ValueError, AttributeError):
            detail = None
        if isinstance(detail, dict):
            detail = " ".join(str(detail.get(k)) for k in ("code", "message", "scope") if detail.get(k))
        msg = str(detail or r.reason_phrase or "")[:200]
        raise DataError([f"dms: {path} answered {r.status_code} {msg}".rstrip()], status=422 if r.status_code < 500 else 502)

    def tables(self, space_id: str | None = None) -> list[dict]:
        out = self._get("/v1/library/warehouse/tables", {"space_id": space_id})
        return out if isinstance(out, list) else []

    def preview(self, table: str, space_id: str | None = None, limit: int = 5) -> dict:
        return self._get(f"/v1/library/warehouse/{quote(table, safe='')}/preview",
                         {"limit": limit, "offset": 0, "space_id": space_id})

    def rows(self, table: str, space_id: str | None = None) -> dict:
        """Every row of the table, paged. Refuses a table larger than MAX_ROWS. Read once per client,
        so datasets over the same table in one spec see the same snapshot."""
        key = (table, space_id)
        if key not in self._seen:
            self._seen[key] = self._read(table, space_id)
        return self._seen[key]

    def _read(self, table: str, space_id: str | None) -> dict:
        rows: list[dict] = []
        total = None
        scope = None
        columns: list[str] = []
        while True:
            page = self._get(f"/v1/library/warehouse/{quote(table, safe='')}/preview",
                             {"limit": PAGE, "offset": len(rows), "space_id": space_id})
            count = int(page.get("row_count") or 0)
            if total is not None and count != total:
                # offset paging over a table that changed: rows can be skipped or read twice (law 8)
                raise DataError([f"dms: {table} changed while it was read ({total:,} rows, then {count:,}); "
                                 "refusing a table that is not one snapshot. Render again."], status=502)
            total = count
            scope = page.get("scope") or scope
            if space_id and page.get("scope") != f"space:{space_id}":
                # law 1: the engine reads under the Space it names; rows answered under another scope
                # (company-wide, or a DMS that ignored space_id) are not that Space's rows
                raise DataError([f"dms: asked for {table} under space:{space_id} but DMS answered for "
                                 f"{page.get('scope') or 'no scope'}; refusing rows outside the Space"], status=502)
            columns = page.get("columns") or columns
            if total > MAX_ROWS:
                raise DataError([f"dms: {table} has {total:,} rows; the engine reads at most {MAX_ROWS:,}. "
                                 "Aggregate it in DMS first, or narrow the table."])
            got = [r for r in page.get("rows") or [] if isinstance(r, dict)]
            rows += got
            if not got or len(rows) >= total:
                break
        if len(rows) < total:
            raise DataError([f"dms: read {len(rows):,} of {total:,} rows of {table}; refusing a partial table"], status=502)
        if len(rows) > total:
            raise DataError([f"dms: read {len(rows):,} rows of {table} but DMS reports {total:,}; "
                             "refusing a table whose count does not match its rows"], status=502)
        return {"rows": rows, "columns": columns, "total": total, "scope": scope}


# ---------------------------------------------------------------- adapters

def _cell(v: str) -> Any:
    s = v.strip()
    if re.fullmatch(r"-?\d+", s.replace(",", "")) and len(s) < 16 and not (len(s) > 1 and s.lstrip("-").startswith("0")):
        return int(s.replace(",", ""))
    if re.fullmatch(r"-?\d*\.\d+(e-?\d+)?|-?\d+e-?\d+", s.replace(",", ""), re.I):
        return float(s.replace(",", ""))
    return v


def _file(d: dict, base_dir) -> dict:
    if POLICY["server"]:
        raise DataError(["file sources are CLI only; in server mode send rows or name a DMS table"])
    p = Path(base_dir or ".") / str(d.get("path") or "")
    if not p.is_file():
        raise DataError([f"file: {d.get('path')!r} not found next to the spec"])
    text = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() == ".json":
        obj = json.loads(text)
        rows = obj.get("rows") if isinstance(obj, dict) else obj
    else:
        rows = [{k: _cell(v) for k, v in r.items() if k is not None} for r in csv.DictReader(io.StringIO(text))]
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise DataError([f"file: {p.name} must hold a list of objects (or {{rows: [...]}}) or a CSV with a header"])
    if len(rows) > MAX_ROWS:
        raise DataError([f"file: {p.name} has {len(rows):,} rows; the limit is {MAX_ROWS:,}"])
    return {"rows": rows, "total": len(rows), "origin": f"file:{p.name}"}


def _fetch(name: str, d: dict, base_dir, dms_box: list) -> dict:
    src = d.get("from")
    if src == "rows":
        rows = d.get("rows")
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise DataError([f"data.{name}.rows: a list of objects"])
        if len(rows) > MAX_ROWS:
            raise DataError([f"data.{name}.rows: {len(rows):,} rows; the limit is {MAX_ROWS:,}"])
        return {"rows": rows, "total": len(rows), "origin": "inline"}
    if src == "file":
        return _file(d, base_dir)
    if src == "dms":
        table = str(d.get("table") or "")
        if not TABLE.match(table):
            raise DataError([f"data.{name}.table: a DMS table name (letters, digits, _ and .)"])
        space = d.get("space_id")
        if space is not None and not (isinstance(space, str) and SPACE.match(space)):
            raise DataError([f"data.{name}.space_id: a DMS Space id"])
        if not dms_box:
            dms_box.append(Dms())
        got = dict(dms_box[0].rows(table, space))
        got["origin"] = f"dms:{dms_box[0].origin}"
        got["table"] = table
        return got
    if src == "dropconvert":
        from . import dc_source
        return dc_source.fetch(name, d)
    raise DataError([f"data.{name}.from: '{src}' not in {sorted(ADAPTERS)}"])


# ---------------------------------------------------------------- transform

CMP = {"lt": lambda a, b: a < b, "lte": lambda a, b: a <= b, "gt": lambda a, b: a > b,
       "gte": lambda a, b: a >= b, "ne": lambda a, b: a != b}
OPS = {"add": lambda a, b: a + b, "sub": lambda a, b: a - b, "mul": lambda a, b: a * b,
       "div": lambda a, b: a / b if b else None, "pct": lambda a, b: a / b * 100 if b else None}


def _match(r: dict, flt: dict | None) -> bool:
    for k, want in (flt or {}).items():
        v = r.get(k)
        if isinstance(want, list):
            if v not in want:
                return False
        elif isinstance(want, dict):
            for op, ref in want.items():
                a, b = compose._num(v), compose._num(ref)
                if op == "ne" and (a is None or b is None):
                    if v == ref:
                        return False
                elif a is None or b is None or not CMP[op](a, b):
                    return False
        elif v != want:
            return False
    return True


def _derive(rows: list[dict], spec: dict | None, path: str) -> list[dict]:
    """{out: "op:a:b"}, in order: a and b are columns (or earlier outputs) or numbers;
    op is add, sub, mul, div or pct (a / b * 100). An operand that is neither is refused."""
    if not spec or not rows:
        return rows
    errs: list[str] = []
    out = []
    for r in rows:
        r = dict(r)
        for name, expr in spec.items():
            op, a, b = str(expr).split(":")
            vals = []
            for side in (a, b):
                if side in r:
                    vals.append(compose._num(r.get(side)))
                elif compose._num(side) is not None:
                    vals.append(compose._num(side))
                else:
                    msg = f"{path}.{name}: '{side}' is not a column here (has {_cols([r])[:12]}) or a number"
                    if msg not in errs:
                        errs.append(msg)
                    vals.append(None)
            x, y = vals
            v = OPS[op](x, y) if x is not None and y is not None else None
            r[name] = round(v, 9) if isinstance(v, float) else v
        out.append(r)
    if errs:
        raise DataError(errs)
    return out


def _check_derive(spec: Any, path: str, errs: list) -> None:
    if spec is None:
        return
    if not isinstance(spec, dict):
        errs.append(f"{path}: {{output: 'op:a:b'}} with op in {sorted(OPS)}")
        return
    for name, expr in spec.items():
        parts = str(expr).split(":")
        if len(parts) != 3 or parts[0] not in OPS or not all(parts[1:]):
            errs.append(f"{path}.{name}: '{expr}' must be 'op:a:b' with op in {sorted(OPS)} (a, b: columns or numbers)")


def _agg(op: str, rows: list[dict]) -> Any:
    fn, _, col = op.partition(":")
    if fn == "count":
        return len(rows) if not col else sum(1 for r in rows if r.get(col) not in (None, ""))
    vals = [r.get(col) for r in rows]
    if fn == "first":
        return vals[0] if vals else None
    if fn == "last":
        return vals[-1] if vals else None
    nums = [n for n in (compose._num(v) for v in vals) if n is not None]
    if not nums:
        return None
    out = {"sum": lambda: sum(nums), "avg": lambda: sum(nums) / len(nums), "min": lambda: min(nums),
           "max": lambda: max(nums)}[fn]()
    out = round(out, 9)
    return int(out) if float(out).is_integer() and all(isinstance(v, int) for v in vals if v is not None) else out


def _sort_key(v):
    n = compose._num(v)
    return (0, n, "") if n is not None else (1, 0, str(v or ""))


def transform(rows: list[dict], d: dict, path: str) -> list[dict]:
    errs: list[str] = []
    flt = d.get("filter")
    if flt is not None and not isinstance(flt, dict):
        errs.append(f"{path}.filter: {{column: value | [values] | {{lt|lte|gt|gte|ne: number}}}}")
    for k, want in (flt or {}).items() if isinstance(flt, dict) else ():
        if isinstance(want, dict) and (not want or set(want) - set(CMP)):
            errs.append(f"{path}.filter.{k}: comparisons are {sorted(CMP)}")
    _check_derive(d.get("derive"), f"{path}.derive", errs)
    _check_derive(d.get("derive_after"), f"{path}.derive_after", errs)
    gb = d.get("group_by")
    keys = [gb] if isinstance(gb, str) else list(gb or [])
    if not all(isinstance(k, str) for k in keys):
        errs.append(f"{path}.group_by: a column or a list of columns")
    agg = d.get("agg")
    if agg is not None:
        if not isinstance(agg, dict) or not agg:
            errs.append(f"{path}.agg: {{output: 'sum:column', ...}}")
        else:
            for out, op in agg.items():
                fn, _, col = str(op).partition(":")
                if fn not in AGGS or (fn not in ("count",) and not col):
                    errs.append(f"{path}.agg.{out}: '{op}' must be one of {', '.join(a + ':col' for a in AGGS if a != 'count')}, count, count:col")
    top = d.get("top")
    if top is not None and (isinstance(top, bool) or not isinstance(top, int) or top < 1):
        errs.append(f"{path}.top: a positive integer")
    if errs:
        raise DataError(errs)
    rows = _derive(rows, d.get("derive"), f"{path}.derive")
    rows = [r for r in rows if _match(r, flt)]
    if keys or agg:
        groups: dict[tuple, list[dict]] = {}
        for r in rows:
            groups.setdefault(tuple(r.get(k) for k in keys), []).append(r)
        if not keys:
            groups = {(): rows}
        rows = []
        for gk, rs in groups.items():
            o = dict(zip(keys, gk))
            for out, op in (agg or {"count": "count"}).items():
                o[out] = _agg(str(op), rs)
            rows.append(o)
    rows = _derive(rows, d.get("derive_after"), f"{path}.derive_after")
    sel = d.get("select")
    if sel:
        rows = [{c: r.get(c) for c in sel} for r in rows]
    for s in reversed([d["sort"]] if isinstance(d.get("sort"), str) else list(d.get("sort") or [])):
        col = s.lstrip("-")
        rows.sort(key=lambda r: _sort_key(r.get(col)), reverse=s.startswith("-"))
    if top:
        rows = rows[:top]
    return rows


NUMERAL = re.compile(r"^[+-]?((\d[\d,]*\.?\d*|\.\d+)([eE][+-]?\d+)?|inf|infinity)$", re.I)


def _finite_cells(rows: list[dict], path: str) -> list[str]:
    """A NaN cell (JSON NaN, a NaN float) is a missing value, as an empty cell is: set to None.
    An infinite one (JSON Infinity, the text inf or Infinity, a numeral too large for a float such
    as 1e400) has no figure to show and would drop out of a total unseen, so the dataset is
    refused, naming the cell."""
    errs = []
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            continue
        for k, v in r.items():
            if isinstance(v, float) and math.isnan(v):
                r[k] = None
            elif (isinstance(v, float) and math.isinf(v)) or (
                    isinstance(v, str) and NUMERAL.match(v.strip()) and math.isinf(float(v.strip().replace(",", "")))):
                errs.append(f"{path}: row {i + 1} column '{k}' is {str(v)[:24]!r}, not a finite number")
                if len(errs) == 5:
                    return errs
    return errs


def load(defs: Any, base_dir=None) -> tuple[dict[str, list[dict]], list[dict]]:
    """Fetch and transform every dataset. Returns ({name: rows}, provenance)."""
    if not isinstance(defs, dict):
        raise DataError(["data: an object {name: {from, ...}}"])
    if len(defs) > MAX_SETS:
        raise DataError([f"data: {len(defs)} datasets; the limit is {MAX_SETS}"])
    errs = []
    for name, d in defs.items():
        if not NAME.match(str(name)):
            errs.append(f"data.{name}: names are letters, digits, _ and - (start with a letter)")
        elif not isinstance(d, dict):
            errs.append(f"data.{name}: an object with 'from'")
        else:
            extra = sorted(set(d) - KEYS)
            if extra:
                errs.append(f"data.{name}: unknown field(s) {extra}" + ("; the DMS URL is the engine's setting, not a spec field" if "url" in extra else ""))
    if errs:
        raise DataError(errs)
    sets, prov, box = {}, [], []
    try:
        for name, d in defs.items():
            got = _fetch(name, d, base_dir, box)
            bad = _finite_cells(got["rows"], f"data.{name}")
            if bad:
                raise DataError(bad)
            rows = transform(got["rows"], d, f"data.{name}")
            sets[name] = rows
            rec = {"name": name, "from": d["from"], "origin": got["origin"], "rows_read": len(got["rows"]),
                   "rows_total": got["total"], "rows_out": len(rows),
                   "transform": {k: d[k] for k in STEPS if k in d},
                   "fetched_at": datetime.now(UTC).isoformat(timespec="seconds")}
            if got.get("table"):
                rec["table"] = got["table"]
            if got.get("scope"):
                rec["scope"] = got["scope"]
            prov.append(rec)
    finally:
        for c in box:
            c.close()
    return sets, prov


# ---------------------------------------------------------------- binding

def _cols(rows: list[dict]) -> list[str]:
    keys: list[str] = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    return keys


def _need(rows, col, path, errs, numeric=False):
    if not rows:
        return
    if col not in _cols(rows):
        errs.append(f"{path}: column '{col}' not in the dataset (has {_cols(rows)[:12]})")
    elif numeric and not any(compose._num(r.get(col)) is not None for r in rows):
        errs.append(f"{path}: column '{col}' has no numbers")


MAX_GAPS = 20        # lines per dataset in the report


def _bind_chart(b: dict, rows: list[dict], path: str, errs: list, gone: list) -> dict:
    """gone gets a line per missing cell: it is left out of the chart, never drawn as 0 (law 8)."""
    def lost(r, col, x, i):
        who = compose.gap(r, x, col) if x else f"row {i + 1} has no {col}"
        gone.append(f"{path}: {who}, so the {b.get('chart')} chart leaves it out")

    out = {k: v for k, v in b.items() if k not in ("data", "x", "y", "label", "size", "names")}
    names = b.get("names") or {}
    if not rows:
        errs.append(f"{path}.data: dataset '{b['data']}' has no rows")
        return out
    if b.get("chart") in ("scatter", "bubble"):
        for k, need in (("x", True), ("y", True), ("size", b.get("chart") == "bubble")):
            if need and not b.get(k):
                errs.append(f"{path}.{k}: a {b.get('chart')} bound to data names its {k} column")
            elif b.get(k):
                _need(rows, b[k], f"{path}.{k}", errs, numeric=True)
        if errs:
            return out
        pts = []
        for i, r in enumerate(rows):
            holes = [c for c in dict.fromkeys(b[k] for k in ("x", "y", "size") if b.get(k)) if compose._num(r.get(c)) is None]
            if holes:
                lost(r, holes[0], b.get("label"), i)
                continue
            x, y = compose._num(r[b["x"]]), compose._num(r[b["y"]])
            pt = {"label": str(r.get(b.get("label"), "") if b.get("label") else ""), "x": x, "y": y}
            if b.get("size"):
                pt["size"] = compose._num(r[b["size"]])
            pts.append(pt)
        out["points"] = pts[:40]
        out.setdefault("x_label", names.get(b["x"]) or compose.label(b["x"]))
        out.setdefault("y_label", names.get(b["y"]) or compose.label(b["y"]))
        return out
    keys = _cols(rows)
    x = b.get("x") or next((k for k in keys if all(compose._num(r.get(k)) is None for r in rows)), keys[0])
    ys = b.get("y") or [k for k in keys if k != x and any(compose._num(r.get(k)) is not None for r in rows)][:3]
    ys = [ys] if isinstance(ys, str) else list(ys)
    _need(rows, x, f"{path}.x", errs)
    for y in ys:
        _need(rows, y, f"{path}.y", errs, numeric=True)
    if not ys:
        errs.append(f"{path}.y: no numeric column to plot")
    if errs:
        return out
    out["categories"] = [str(r.get(x, "")) for r in rows]
    vals = [[compose._num(r.get(y)) for r in rows] for y in ys]
    flat = [v for vs in vals for v in vs if v is not None]
    for i, r in enumerate(rows):
        for y in ys:
            if compose._num(r.get(y)) is not None:
                continue
            if b.get("chart") in charts.WHOLE_KINDS:
                errs.append(f"{path}.y: {compose.gap(r, x, y)} and a {b['chart']} is worked out from all its values; filter the row out or use a column chart")
            else:
                lost(r, y, x, i)
    out.pop("values", None)
    if len(ys) == 1 and b.get("chart") != "combo":
        out["values"] = vals[0]
        out.pop("series", None)
    else:
        given = {s.get("name"): s for s in b.get("series") or [] if isinstance(s, dict)}
        out["series"] = [{**given.get(names.get(y) or compose.label(y), {}), "name": names.get(y) or compose.label(y), "values": v}
                         for y, v in zip(ys, vals)]
        if b.get("chart") == "combo" and not any(s.get("type") == "line" for s in out["series"]):
            out["series"][-1]["type"] = "line"
    if "decimals" not in b:
        out["decimals"] = compose._decimals(flat)
    if b.get("chart") == "waterfall" and "totals" not in b:
        out["totals"] = [0, len(rows) - 1]
    return out


def _bind_table(b: dict, rows: list[dict], path: str, errs: list, lang: str, sets: dict) -> dict:
    out = {k: v for k, v in b.items() if k not in ("data", "names")}
    names = b.get("names") or {}
    tot = b.get("total")
    if isinstance(tot, dict) and isinstance(tot.get("data"), str):
        # total {data: "sums", label: "Total"}: the first row of another dataset, label in the first column
        got = sets.get(tot["data"])
        if not got:
            errs.append(f"{path}.total.data: no dataset '{tot['data']}' with rows")
            out.pop("total", None)
        else:
            first = (b.get("columns") or [{}])[0].get("key") or _cols(rows)[0]
            out["total"] = {**got[0], first: tot.get("label", "Total")}
    if b.get("columns"):
        if not isinstance(b["columns"], list) or not all(isinstance(c, dict) for c in b["columns"]):
            errs.append(f"{path}.columns: must be a list of {{key, label}} objects")
            return out
        for c in b["columns"]:
            _need(rows, c.get("key"), f"{path}.columns", errs)
        keys = [c.get("key") for c in b["columns"]]
        out["rows"] = [{k: r.get(k) for k in keys} for r in rows]
        return out
    notes: list[str] = []
    auto = compose.table_block(rows, str(b.get("title") or ""), compose.WORDS[lang], notes, names)
    if not auto:
        errs.append(f"{path}.data: dataset '{b['data']}' has no rows")
        return out
    out.update(columns=auto["columns"], rows=auto["rows"])
    if auto.get("title"):
        out["title"] = auto["title"]
    return out


def _bind_kpis(b: dict, rows: list[dict], path: str, errs: list, sets: dict, gaps: dict) -> dict:
    out = {k: v for k, v in b.items() if k not in ("data", "row", "names")}
    if not rows:
        errs.append(f"{path}.data: dataset '{b['data']}' has no rows")
        return out
    r = rows[min(int(b.get("row") or 0), len(rows) - 1)]
    if not b.get("items"):
        auto = compose.kpi_block([r], b.get("names"))
        if not auto:
            errs.append(f"{path}.items: name the fields to show, e.g. [{{label, field}}]")
            return out
        out["items"] = auto["items"]
        return out
    items = []
    for k, it in enumerate(b["items"]):
        it = dict(it)
        f = it.pop("field", None)
        if f is not None:
            _need(rows, f, f"{path}.items[{k}].field", errs)
            if f in r and r.get(f) in (None, ""):
                errs.append(f"{path}.items[{k}].field: '{f}' is empty in row {rows.index(r)} of '{b['data']}'")
            it["value"] = _show(r.get(f), it.pop("format", None), f"{path}.items[{k}]", errs,
                                decimals=it.get("decimals"))
        if isinstance(it.get("spark"), dict):
            sp = it["spark"]
            src = sp.get("data", b["data"])
            if src not in sets:
                errs.append(f"{path}.items[{k}].spark.data: no dataset '{src}'")
            else:
                _need(sets[src], sp.get("field"), f"{path}.items[{k}].spark.field", errs, numeric=True)
                nums = [compose._num(x.get(sp.get("field"))) for x in sets[src]]
                gaps.setdefault(src, []).extend(f"{path}.items[{k}]: row {i + 1} has no {sp.get('field')}, so the small line leaves it out"
                                                for i, v in enumerate(nums) if v is None)
                it["spark"] = [v for v in nums if v is not None]
        items.append(it)
    out["items"] = items
    return out


def _show(v: Any, spec: str | None, path: str, errs: list, decimals=None) -> str:
    if v is None:
        return ""
    n = None if isinstance(v, str) else compose._num(v)
    if spec:
        try:
            return format(v if n is None else n, spec)
        except (ValueError, TypeError):
            errs.append(f"{path}: format '{spec}' does not fit the value {v!r}")
            return str(v)
    if n is None:
        return str(v)
    if decimals is None:
        decimals = compose._decimals([n])
    return f"{n:,.{decimals}f}"


def _text(s: str, sets: dict, path: str, errs: list) -> str:
    def sub(m: re.Match) -> str:
        name, idx, field, spec = m.group(1), m.group(2), m.group(3).strip(), m.group(4)
        if name not in sets:
            errs.append(f"{path}: '{m.group(0)}' names no dataset (have {sorted(sets)})")
            return m.group(0)
        rows = sets[name]
        if field == "#":
            return str(len(rows))
        i = int(idx or 0)
        if i >= len(rows):
            errs.append(f"{path}: '{m.group(0)}' asks for row {i}; dataset '{name}' has {len(rows)}")
            return m.group(0)
        if field not in rows[i]:
            errs.append(f"{path}: '{m.group(0)}': no column '{field}' in '{name}' (has {_cols(rows)[:12]})")
            return m.group(0)
        if rows[i][field] in (None, ""):
            errs.append(f"{path}: '{m.group(0)}' is empty in row {i} of '{name}'")
            return m.group(0)
        return _show(rows[i][field], spec, path, errs)
    return REF.sub(sub, s)


def _walk(obj: Any, sets: dict, path: str, errs: list, lang: str, gaps: dict) -> Any:
    if isinstance(obj, str):
        return _text(obj, sets, path, errs) if "{{" in obj else obj
    if isinstance(obj, list):
        return [_walk(v, sets, f"{path}[{i}]", errs, lang, gaps) for i, v in enumerate(obj)]
    if not isinstance(obj, dict):
        return obj
    b = obj
    if isinstance(b.get("data"), str) and b.get("type") in BOUND:
        name = b["data"]
        if name not in sets:
            errs.append(f"{path}.data: no dataset '{name}' (have {sorted(sets)})")
            return b
        rows = sets[name]
        if b["type"] == "chart":
            b = _bind_chart(b, rows, path, errs, gaps.setdefault(name, []))
        elif b["type"] == "table":
            b = _bind_table(b, rows, path, errs, lang, sets)
        else:
            b = _bind_kpis(b, rows, path, errs, sets, gaps)
    return {k: (_walk(v, sets, f"{path}.{k}" if path else str(k), errs, lang, gaps) if k not in ("src",) else v)
            for k, v in b.items()}


def wants(spec: Any) -> bool:
    """Does this spec ask the engine to bind data (spec.data or a block that names a dataset)?"""
    if not isinstance(spec, dict):
        return False
    if spec.get("data"):
        return True
    blocks = [b for s in spec.get("slides") or [] if isinstance(s, dict) for b in s.get("blocks") or []] + list(spec.get("body") or [])
    return any(isinstance(b, dict) and isinstance(b.get("data"), str) for b in blocks)


def resolve(spec: dict, base_dir=None) -> tuple[dict, list[dict]]:
    """spec with data -> spec with numbers in place (no 'data' left) and the provenance list."""
    if not wants(spec):
        return spec, []
    sets, prov = load(spec.get("data") or {}, base_dir)
    out = copy.deepcopy(spec)
    out.pop("data", None)
    lang = "zh" if (out.get("meta") or {}).get("lang") == "zh" else "en"
    errs: list[str] = []
    gaps: dict[str, list[str]] = {}          # dataset -> the cells a chart had to leave out
    for key in ("meta", "slides", "body"):
        if key in out:
            out[key] = _walk(out[key], sets, key, errs, lang, gaps)
    if errs:
        raise DataError(errs)
    for rec in prov:
        if lost := gaps.get(rec["name"]):
            rec["missing"] = lost[:MAX_GAPS] + ([f"and {len(lost) - MAX_GAPS} more"] if len(lost) > MAX_GAPS else [])
    return out, prov


def resolve_evidence(ev: dict, base_dir=None) -> tuple[dict, list[dict]]:
    """/compose evidence with data: a section's 'data' becomes its rows, or its chart's rows."""
    if not isinstance(ev, dict) or not ev.get("data"):
        return ev, []
    sets, prov = load(ev["data"], base_dir)
    out = copy.deepcopy(ev)
    out.pop("data", None)
    errs: list[str] = []
    for i, sec in enumerate(out.get("sections") or []):
        if not isinstance(sec, dict):
            continue
        for j, ch in enumerate(sec.get("charts") or []):
            if isinstance(ch, dict) and isinstance(ch.get("data"), str):
                if ch["data"] not in sets:
                    errs.append(f"sections[{i}].charts[{j}].data: no dataset '{ch['data']}'")
                else:
                    ch["rows"] = sets[ch.pop("data")]
        if isinstance(sec.get("data"), str):
            name = sec.pop("data")
            if name not in sets:
                errs.append(f"sections[{i}].data: no dataset '{name}' (have {sorted(sets)})")
            else:
                sec["rows"] = sets[name]
    for k, v in list(out.items()):
        if isinstance(v, str) and "{{" in v:
            out[k] = _text(v, sets, k, errs)
    for i, sec in enumerate(out.get("sections") or []):
        if isinstance(sec, dict):
            for k in ("title", "body", "source"):
                if isinstance(sec.get(k), str) and "{{" in sec[k]:
                    sec[k] = _text(sec[k], sets, f"sections[{i}].{k}", errs)
    if isinstance(out.get("asks"), list):
        out["asks"] = [_text(a, sets, f"asks[{i}]", errs) if isinstance(a, str) else a for i, a in enumerate(out["asks"])]
    if errs:
        raise DataError(errs)
    return out, prov


def catalog(space_id: str | None = None, with_columns: bool = True) -> dict:
    """What a caller can bind to: the adapters, and the DMS tables under a Space when DMS is set."""
    out: dict[str, Any] = {"adapters": ADAPTERS, "max_rows": MAX_ROWS,
                           "dms": {"configured": bool(POLICY["dms_url"])}}
    from . import dc_source
    out["dropconvert"] = dc_source.probe()
    if not POLICY["dms_url"]:
        return out
    c = Dms()
    out["dms"]["origin"] = c.origin
    try:
        tables = c.tables(space_id)
        if with_columns:
            for t in tables:
                try:
                    p = c.preview(str(t.get("table")), space_id, limit=1)
                    t["columns"] = p.get("columns") or []
                    t["scope"] = p.get("scope")
                except DataError as e:
                    t["error"] = e.errors[0]
        out["dms"].update(reachable=True, space_id=space_id, tables=tables)
    except DataError as e:
        out["dms"].update(reachable=False, error=e.errors[0])
    finally:
        c.close()
    return out
