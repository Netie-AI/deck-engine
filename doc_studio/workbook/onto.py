"""The ontology of the tables: what every column is, how the tables join, and what was measured to say so.

role: key | code | time | dimension | measure | stock | rate | person | text
  measure  may be added up;  stock  (a balance, a headcount) may be added across rows but never over time;
  rate     is never added and never averaged without its weight;  person  is a name or contact: its values never leave for a model.
A link says how many rows of the left table find their partner and whether the right side is unique. A claim that a person or a
model edits is measured again by check(): an ontology that the data contradicts is refused."""
from __future__ import annotations

import re

from .store import CODE, q

PERSON = re.compile(r"(姓名|员工(?!类型|数|体系)|联系人|经理|负责人|审批人|电话|手机|邮箱|身份证|护照|\bname\b|person|employee|manager|owner|approver|phone|mobile|e-?mail|passport)", re.I)
FREE = re.compile(r"(备注|说明|原因|描述|评语|\bremarks?\b|\bcomments?\b|\bnotes?\b|description)", re.I)
RATE = re.compile(r"(率|占比|比例|百分比|单价|均价|平均|%|\brate\b|ratio|share|\bpct\b|percent|average|\bavg\b|price)", re.I)
STOCK = re.compile(r"(余额|库存|在岗|人数|存量|headcount|balance|on.hand|inventory|\bstock\b)", re.I)
GRADE = re.compile(r"(职级|等级|级别|星级|\bgrade\b|\blevel\b|\brank\b)", re.I)
WHO = re.compile(r"[A-Za-z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff ,.']+[ (（]*[A-Za-z]?\d{5,}[)）]?")      # a name with a staff number behind it
TIME = re.compile(r"(日期|时间|月|年份|季度|周|\bdate\b|month|\byear\b|quarter|period|\bday\b|week)", re.I)
PLAN = re.compile(r"(计划|预算|目标|额度|预测|配额|plan|budget|target|quota|forecast)", re.I)
ROLES = {"key", "code", "time", "dimension", "measure", "stock", "rate", "person", "text"}


def _time_kind(lo, hi, top) -> str | None:
    if all(isinstance(v, str) and re.match(r"\d{4}-\d{2}-\d{2}", v) for v in top):
        return "date"
    if all(isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}", v) for v in top):
        return "month"
    if all(isinstance(v, str) and re.fullmatch(r"0[1-9]|1[0-2]", v) for v in top):
        return "month_no"
    if isinstance(lo, int) and isinstance(hi, int):
        if 190001 <= lo and hi <= 210012 and all(1 <= v % 100 <= 12 for v in top):
            return "ym"
        if 1990 <= lo and hi <= 2100:
            return "year"
    return None


def draft(con, tables: list[dict]) -> dict:
    out = {"tables": [], "links": []}
    for t in tables:
        T, rows = q(t["table"]), t["rows"]
        cols = []
        for c in t["cols"]:
            C = q(c)
            n, d, nums, lo, hi = con.execute(f"SELECT COUNT({C}), COUNT(DISTINCT {C}), SUM(typeof({C}) IN ('integer','real')), MIN({C}), MAX({C}) FROM {T}").fetchone()
            top = [r[0] for r in con.execute(f"SELECT {C} FROM {T} WHERE {C} IS NOT NULL GROUP BY {C} ORDER BY COUNT(*) DESC, {C} LIMIT 40")]
            col = {"name": c, "empty": rows - n, "different": d, "low": lo, "high": hi}
            number = bool(n) and (nums or 0) >= .9 * n
            tk = _time_kind(lo, hi, top) if n else None
            if not n or FREE.search(c) and not number:
                role = "text"
            elif tk and (tk in ("date", "month") or TIME.search(c)):
                role, col["time"] = "time", tk
            elif not number and (PERSON.search(c) or sum(bool(WHO.fullmatch(str(v))) for v in top) >= .3 * max(1, len(top))):
                role = "person"
            elif CODE.search(c) or (not number and top and all(isinstance(v, str) and re.fullmatch(r"[A-Z0-9][A-Z0-9_./-]{3,}", v) and re.search(r"\d", v) for v in top[:20])):
                role = "key" if d == rows else "code"
            elif number and GRADE.search(c) and d <= 40:
                role = "dimension"
            elif number:
                role = "rate" if RATE.search(c) else "stock" if STOCK.search(c) else "measure"
                col["whole"] = con.execute(f"SELECT NOT EXISTS (SELECT 1 FROM {T} WHERE typeof({C}) = 'real' AND {C} <> CAST({C} AS INT))").fetchone()[0] == 1
                if PLAN.search(c):
                    col["plan"] = True
            else:
                role = "key" if d == rows and rows > 1 and not cols else "dimension" if d <= max(40, rows ** .5) and (d <= .6 * n or n <= 12) else "text"
            col["role"] = role
            if role == "dimension":
                col["values"] = [str(v)[:40] for v in top]
            cols.append(col)
        same = rows - con.execute(f"SELECT COUNT(*) FROM (SELECT DISTINCT * FROM {T})").fetchone()[0]
        out["tables"].append({"name": t["table"], "rows": rows, "file": t.get("file", ""), "note": t.get("note", ""), "grain": _grain(con, t["table"], cols, rows), "double_rows": same, "cols": cols})
    out["links"] = _links(con, out["tables"])
    return out


def _grain(con, t, cols, rows) -> list[str]:
    """The fewest columns that name one row, [] when none of the tried ones do."""
    if k := next((c["name"] for c in cols if c["role"] == "key" or c["different"] == rows and c["role"] in ("code", "time", "person", "text")), None):
        return [k]
    pick = [c for c in cols if c["role"] in ("code", "time", "dimension", "person")]
    pick = sorted(pick, key=lambda c: -c["different"])[:6]
    use = []
    for c in pick:
        use.append(c["name"])
        if con.execute(f"SELECT COUNT(*) FROM (SELECT DISTINCT {', '.join(map(q, use))} FROM {q(t)})").fetchone()[0] == rows:
            for x in list(use):
                less = [u for u in use if u != x]
                if less and con.execute(f"SELECT COUNT(*) FROM (SELECT DISTINCT {', '.join(map(q, less))} FROM {q(t)})").fetchone()[0] == rows:
                    use = less
            return use
    return []


def measure_link(con, a: str, ac: str, b: str, bc: str) -> dict:
    A, B, x, y = q(a), q(b), q(ac), q(bc)
    n, hit = con.execute(
        f"WITH k AS (SELECT DISTINCT {y} AS v FROM {B} WHERE {y} IS NOT NULL) SELECT COUNT(*), COUNT(k.v) FROM {A} LEFT JOIN k ON k.v = {A}.{x} WHERE {A}.{x} IS NOT NULL").fetchone()
    m, d = con.execute(f"SELECT COUNT({y}), COUNT(DISTINCT {y}) FROM {B}").fetchone()
    return {"from": [a, ac], "to": [b, bc], "rows": n, "found": hit or 0, "one": bool(m) and m == d}


def _links(con, tables) -> list[dict]:
    norm = lambda s: re.sub(r"[\s_.\-/()（）]", "", s).lower()
    out = []
    for i, a in enumerate(tables):
        for j, b in enumerate(tables):
            if i == j or a["name"].startswith(b["name"] + "_long") or b["name"].startswith(a["name"] + "_long"):
                continue
            for x in a["cols"]:
                if x["role"] not in ("key", "code", "dimension", "person"):
                    continue
                for y in b["cols"]:
                    if y["role"] not in ("key", "code", "dimension", "person") or norm(x["name"]) != norm(y["name"]) and not (y["role"] == "key" and x["role"] == "code"):
                        continue
                    if y["different"] < x["different"] and y["role"] != "key":
                        continue
                    k = measure_link(con, a["name"], x["name"], b["name"], y["name"])
                    twin = any(o["from"] == k["to"] and o["to"] == k["from"] for o in out)
                    if k["rows"] and k["found"] >= (.5 if norm(x["name"]) == norm(y["name"]) else .8) * k["rows"] and not (twin and not k["one"]):
                        out.append(k)
    return sorted(out, key=lambda k: (-k["one"], -k["found"] / k["rows"]))[:24]


def check(con, onto: dict) -> list[str]:
    """What an edited ontology claims and the data does not show."""
    bad = []
    have = {t: [d[1] for d in con.execute(f"PRAGMA table_info({q(t)})")] for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    for t in onto.get("tables") or []:
        if t.get("name") not in have:
            bad.append(f"there is no table {t.get('name')}")
            continue
        T = q(t["name"])
        for c in t.get("cols") or []:
            if c.get("name") not in have[t["name"]]:
                bad.append(f"{t['name']} has no column {c.get('name')}")
                continue
            if c.get("role") not in ROLES:
                bad.append(f"{t['name']}.{c['name']}: unknown role {c.get('role')}")
            n, d, nums = con.execute(f"SELECT COUNT({q(c['name'])}), COUNT(DISTINCT {q(c['name'])}), SUM(typeof({q(c['name'])}) IN ('integer','real')) FROM {T}").fetchone()
            if c.get("role") == "key" and n != d:
                bad.append(f"{t['name']}.{c['name']} is called a key but {n - d} values repeat")
            if c.get("role") in ("measure", "stock", "rate") and n and (nums or 0) < .9 * n:
                bad.append(f"{t['name']}.{c['name']} is called a {c['role']} but {n - (nums or 0)} of {n} values are not numbers")
    for k in onto.get("links") or []:
        try:
            m = measure_link(con, *k["from"], *k["to"])
        except Exception:
            bad.append(f"the link {k.get('from')} to {k.get('to')} cannot be read")
            continue
        if k.get("one") and not m["one"]:
            bad.append(f"{'.'.join(k['to'])} is called unique but it repeats: a join would count rows twice")
        k.update(m)
    return bad


def text(onto: dict) -> str:
    """What a model reads. Names of people, codes and free text go as their shape only."""
    out = []
    for t in onto["tables"]:
        out.append(f"TABLE {q(t['name'])} ({t['rows']:,} rows)" + (f"; one row per {' + '.join(t['grain'])}" if t.get("grain") else "; no combination of columns names a row") + (f"; {t['double_rows']} exact double rows" if t.get("double_rows") else "") + (f"; {t['note']}" if t.get("note") else ""))
        for c in t["cols"]:
            s = f"  {q(c['name'])} {c['role']}" + (f" ({c['time']})" if c.get("time") else "") + (" [a plan or target]" if c.get("plan") else "")
            s += f", {c['different']:,} different" + (f", {c['empty']:,} empty" if c["empty"] else "")
            if c["role"] in ("measure", "stock", "rate", "time"):
                s += f", from {c['low']} to {c['high']}"
            elif c.get("values"):
                s += ", values " + " / ".join(c["values"][:24])
            out.append(s)
    for k in onto["links"]:
        out.append(f"LINK {q(k['from'][0])}.{q(k['from'][1])} = {q(k['to'][0])}.{q(k['to'][1])}: {k['found']:,} of {k['rows']:,} rows find a partner, the right side is {'unique' if k['one'] else 'NOT unique (a join multiplies rows, group it first)'}")
    return "\n".join(out)
