"""One sentence and some files -> questions worth asking -> a spec whose every figure is SQL -> workbook and dashboard.

Steps, each saved by studio/harness.py so a stopped run goes on where it was:
  read        files (or DMS rows) into SQLite                                        store.py
  ontology    what each column is, how tables join, measured                         onto.py
  understand  what to add up, over which time, split by what; at most 6 questions with a default each
  -- the person answers, or accepts the defaults --
  outline     the pages and the shared definitions (views)      model, else rules     every view must run
  page ...    one page at a time: its SQL, columns, formulas     model, else rules     every formula must equal its SQL; the errors
                                                                                       go back, a page that still fails is left out by name
  build       book.py and dash.py
  verify      LibreOffice recalculates every formula             verify.py
Without a model the rules below lay the book out; that floor is always made first and always holds."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from difflib import SequenceMatcher
from pathlib import Path

from . import book, calc, dash, onto as O, resolve, store
from .store import q
from .verify import verify

VERSION = "2"      # raise it when store.py or onto.py read a file differently, or saved runs answer with the old reading
SPLIT = 14          # a dimension with more values than this is shown top first, the rest stay in the table
SAID = re.compile(r"\d[\d,]*(?:\.\d+)?")


UP = re.compile(r"(收入|销售|营收|利润|毛利|订单|签约|回款|产量|满意度|客户数|revenue|sales|profit|margin|income|orders|bookings|signed|output)", re.I)
DOWN = re.compile(r"(成本|费用|支出|用量|消耗|工时|人月|人天|加班|故障|投诉|延误|缺陷|退货|cost|expense|spend|hours|usage|overtime|incident|complaint|defect|delay|return|churn)", re.I)


def zh(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def lit(s) -> str:
    return "'" + str(s).replace("'", "''") + "'"


# ------------------------------------------------------------------ understand (rules)

def _hit(name: str, prompt: str) -> float:
    """How much of the column's name the person said, 0 to 3; more when it follows "by" / 按."""
    n, p = re.sub(r"\s*[(（].*", "", name).lower().replace("_", " ").strip(), prompt.lower()
    if not n or not p:
        return 0
    m = SequenceMatcher(None, n, p, autojunk=False).find_longest_match(0, len(n), 0, len(p))
    if m.size < (2 if zh(n) else 4) and n != p[m.b:m.b + m.size]:
        return 0
    split = re.search(r"(按照?|各个?|每个?|\bby\s|\bper\s|\band\s)\s*$", p[:m.b])
    return 3 * m.size / len(n) + (1.5 if split else 0)


def understand(prompt: str, onto: dict, lang: str = "") -> dict:
    """The main table, what is added up, the time, the splits. Everything here can be changed by an answer."""
    lang = lang or ("zh" if zh(prompt) or not prompt and any(zh(t["name"]) for t in onto["tables"]) else "en")
    best = None
    for t in onto["tables"]:
        by = {r: [c for c in t["cols"] if c["role"] == r and c["different"] > (1 if r == "dimension" else 0)] for r in O.ROLES}
        nums = by["measure"] + by["stock"]
        wide = any(x["name"] == t["name"] + "_long" for x in onto["tables"])
        s = 3 * bool(nums) + 3 * bool(by["time"]) + bool(by["dimension"]) + min(3, len(str(t["rows"])) * .6) + _hit(t["name"], prompt) + max([_hit(c["name"], prompt) for c in t["cols"]] or [0]) - 4 * wide
        if best is None or s > best[0]:
            best = (s, t, by, nums)
    _s, t, by, nums = best
    pick = lambda cols: sorted(cols, key=lambda c: -_hit(c["name"], prompt))
    plain = pick([c for c in nums if not c.get("plan")]) or pick(nums)
    plan = next(iter(pick([c for c in nums if c.get("plan") and c is not (plain[0] if plain else None)])), None)
    better = "up" if plain and UP.search(plain[0]["name"]) else "down" if plain and DOWN.search(plain[0]["name"]) else ""
    time = next(iter(sorted(by["time"], key=lambda c: (-_hit(c["name"], prompt), {"month": 0, "ym": 0, "date": 1, "year": 3, "month_no": 2}[c["time"]], c["empty"]))), None)
    dims = [c for c in by["dimension"] if c["empty"] < .6 * t["rows"]] or by["dimension"]
    dims = sorted(dims, key=lambda c: (-_hit(c["name"], prompt), c["empty"] > .2 * t["rows"], not 3 <= c["different"] <= 15, c["different"] > 40, c["different"]))
    plan = {"table": t["name"], "col": plan["name"], "time": time["name"] if time else None, "kind": time["time"] if time else None, "dims": {c["name"]: c["name"] for c in dims[:12]}} if plan else _plan_table(t, time, dims[:12], onto)
    return {"better": better, "quarter": bool(re.search(r"季度|quarter", prompt, re.I)), "lang": lang, "goal": prompt.strip(), "table": t["name"], "measure": plain[0]["name"] if plain else None, "stock": bool(plain) and plain[0]["role"] == "stock",
            "measures": [c["name"] for c in plain][:6], "plan": plan, "time": time["name"] if time else None, "time_kind": time["time"] if time else None,
            "dims": [c["name"] for c in dims[:4]], "all_dims": [c["name"] for c in dims[:12]], "red": .2, "drop_running": True, "double_rows": t.get("double_rows") or 0, "once": False, "notes": []}


def _plan_table(t, time, dims, onto) -> dict | None:
    """A quota or target that sits in a table of its own, when it has the same time and at least one same split."""
    norm = lambda x: re.sub(r"[\s_()（）]", "", x).lower()
    for o in onto["tables"]:
        col = next((c for c in o["cols"] if c.get("plan") and c["role"] in ("measure", "stock")), None)
        if o["name"] == t["name"] or not col:
            continue
        when = next((c for c in o["cols"] if c["role"] == "time" and c["time"] in ("date", "month", "ym")), None)
        same = {d["name"]: c["name"] for d in dims for c in o["cols"] if norm(c["name"]) == norm(d["name"]) and set(c.get("values") or []) & set(d.get("values") or [])}
        if same and when and time and time["time"] in ("date", "month", "ym"):
            return {"table": o["name"], "col": col["name"], "time": when["name"], "kind": when["time"], "dims": same}
    return None


def questions(u: dict, con) -> list[dict]:
    """Only what changes the figures and what the files cannot tell. Each has a default that is used when nobody answers."""
    L = (lambda e, z: z) if u["lang"] == "zh" else (lambda e, z: e)
    out = []
    if len(u["measures"]) > 1:
        out.append({"id": "measure", "ask": L("Which figure is this book about?", "这份表看的是哪个数？"), "why": L("Every page adds this one up.", "每一页加的都是它。"), "options": u["measures"][:5], "default": u["measure"]})
    if len(u["all_dims"]) > 1:
        out.append({"id": "first", "ask": L("Which split comes first?", "先按哪个维度看？"), "why": L("It gets the first page and the ranking.", "它放第一页，也用它排名。"), "options": u["all_dims"][:5], "default": u["dims"][0]})
    last = running(u, con)
    if last:
        future = last["why"] == "future"
        span = last["month"] if last["month"] == last["to"] else L(f"{last['month']} to {last['to']}", f"{last['month']} 到 {last['to']}")
        out.append({"id": "running", "ask": L(f"{span} is not over yet. Count it?", f"{span} 还没过完，算不算进来？") if future else L(f"{last['month']} only runs to {last['to']}. Count it?", f"{last['month']} 只到 {last['to']}，算不算进来？"),
                    "why": L("Those rows are a plan. Added to what happened they hide both.", "这些是预测，和已经发生的加在一起，两个都看不清。") if future else L("Half a month makes every trend look like a drop.", "半个月的数会让趋势看着像下降。"),
                    "options": [L("Leave it out", "先不算"), L("Count it", "算进来")], "default": L("Leave it out", "先不算")})
    if u.get("double_rows"):
        n = u["double_rows"]
        once, every = L("Count them once", "只算一次"), L("Count every row", "每行都算")
        out.append({"id": "double", "ask": L(f"{n} rows are exact copies of another row. Count them once?", f"有 {n} 行和别的行一模一样，只算一次吗？"), "why": L("Written twice by mistake they inflate the total; two real events that look alike should both count.", "是手误就把总数撑大了；是两件真事只是长得一样，就该都算。"), "options": [once, every], "default": every})
    if not u["plan"]:
        out.append({"id": "plan", "ask": L("Is there an official quota or plan? It is not in these files.", "有没有正式的额度或计划？这些文件里没有。"), "why": L("Without it nobody can say over or under, only up or down.", "没有它只能说涨跌，说不了超没超。"),
                    "options": [L("No, compare with last period", "没有，跟上期比"), L("Yes, I will add the file", "有，我再放文件")], "default": L("No, compare with last period", "没有，跟上期比")})
    more, less, none = L("More is better", "多了好"), L("Less is better", "少了好"), L("Neither, just show it", "不分好坏，照实写")
    out.append({"id": "better", "ask": L(f"Is more {u['measure'] or 'of it'} good or bad?", f"{u['measure'] or '这个数'}多了是好还是坏？"), "why": L("It decides what turns red.", "它决定什么标红。"), "options": [more, less, none], "default": {"up": more, "down": less}.get(u["better"], none)})
    out.append({"id": "red", "ask": L("From how much change the wrong way should a row turn red?", "往坏的方向变多少开始标红？"), "why": L("It can be changed later on the parameter page.", "之后在参数页也能改。"), "options": ["10%", "20%", "30%"], "default": "20%"})
    return out[:8]


def day(u) -> dt.date:
    return dt.date.fromisoformat(u["today"]) if u.get("today") else dt.date.today()


def running(u, con) -> dict | None:
    """Months that are not over: the one the export stops in, and everything from the current month on (a plan, not a fact)."""
    if u["time_kind"] not in ("date", "month", "ym"):
        return None
    ms, today = month_sql(u["time"], u["time_kind"]), day(u)
    hi, last = con.execute(f"SELECT MAX({ms}), MAX({q(u['time'])}) FROM {q(u['table'])}").fetchone()
    if not hi:
        return None
    if str(hi) >= f"{today:%Y-%m}":
        first = con.execute(f"SELECT MIN({ms}) FROM {q(u['table'])} WHERE {ms} >= ?", (f"{today:%Y-%m}",)).fetchone()[0]
        return {"month": first, "to": str(hi), "why": "future", "keep": f"COALESCE({ms}, '') < substr(today(), 1, 7)"}
    if u["time_kind"] == "date":
        try:
            d = dt.date.fromisoformat(str(last)[:10])
        except ValueError:
            return None
        if (d + dt.timedelta(days=4)).month == d.month:
            return {"month": f"{d:%Y-%m}", "to": d.isoformat(), "why": "cut", "keep": f"COALESCE({ms}, '') < substr((SELECT MAX({q(u['time'])}) FROM {q(u['table'])}), 1, 7)"}
    return None


def settle(u: dict, answers: dict | None, qs: list[dict]) -> dict:
    u = json.loads(json.dumps(u))
    a = {x["id"]: (answers or {}).get(x["id"]) or x.get("default") for x in qs}
    if a.get("measure") in u["measures"]:
        u["measure"] = a["measure"]
    if a.get("first") in u["all_dims"]:
        u["dims"] = [a["first"], *[d for d in u["dims"] if d != a["first"]]][:4]
    if m := re.search(r"\d+(?:\.\d+)?", str(a.get("red") or "")):
        u["red"] = float(m[0]) / 100
    if b := str(a.get("better") or ""):
        u["better"] = "up" if re.search(r"^more|多了好|^up$", b, re.I) else "down" if re.search(r"^less|少了好|^down$", b, re.I) else ""
    u["once"] = bool(re.search(r"^(count them once|只算一次|once|yes|是)", str(a.get("double") or ""), re.I))
    u["drop_running"] = not re.search(r"^(count|算进|yes|是)", str(a.get("running") or ""), re.I)
    u["answers"] = [{"ask": x["ask"], "answer": a[x["id"]], "chosen": bool((answers or {}).get(x["id"]))} for x in qs if a.get(x["id"])]
    return u


# ------------------------------------------------------------------ the floor: a whole book by rules

def month_sql(col: str, kind: str) -> str:
    c = q(col)
    return {"date": f"substr({c}, 1, 7)", "month": c, "ym": f"printf('%04d-%02d', {c} / 100, {c} % 100)", "year": f"CAST({c} AS TEXT)", "month_no": c}[kind]


def floor(u: dict, onto: dict, con) -> dict:
    L = (lambda e, z: z) if u["lang"] == "zh" else (lambda e, z: e)
    t = next(x for x in onto["tables"] if x["name"] == u["table"])
    T, none = q(t["name"]), L("(blank)", "（空）")
    ms = month_sql(u["time"], u["time_kind"]) if u["time"] else "''"
    val = f"COALESCE({q(u['measure'])}, 0)" if u["measure"] else "1"
    what = u["measure"] or L("Rows", "行数")
    dims = u["dims"]
    F = f"(SELECT DISTINCT * FROM {T})" if u.get("once") else T
    cut = ""
    if (r := running(u, con)) and u["drop_running"]:
        cut = f" WHERE {r['keep']}"
    txt = lambda c, name: f"COALESCE(CAST({q(c)} AS TEXT), {lit(none)}) AS {q(name)}"
    per = lambda m: f"CASE WHEN {m} GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]' THEN substr({m}, 1, 4) || ' Q' || ((CAST(substr({m}, 6, 2) AS INT) + 2) / 3) END"
    base = ", ".join([f"COALESCE({ms}, {lit(none)}) AS mon", f"{per(ms)} AS per", f"{val} AS v", *[txt(d, d) for d in dims]])
    views = [{"name": "base", "about": L(f"every row that counts: mon, per (quarter), v = {what}", f"算数的每一行：mon 月份，per 季度，v = {what}"), "sql": f"SELECT {base} FROM {F}{cut}"}]
    pl, pd = u["plan"], []
    if pl:
        pd = [d for d in dims if d in pl["dims"]]
        pm = month_sql(pl["time"], pl["kind"]) if pl["time"] else "''"
        views.append({"name": "plan", "about": L(f"the plan: p = {pl['col']} of {pl['table']}, up to the last month that counts", f"计划：p = {pl['table']} 的{pl['col']}，只到算数的最后一个月"), "sql": f"SELECT COALESCE({pm}, {lit(none)}) AS mon, {per(pm)} AS per, COALESCE({q(pl['col'])}, 0) AS p{''.join(', ' + txt(pl['dims'][d], d) for d in pd)} FROM {q(pl['table'])} WHERE COALESCE({pm}, '') <= (SELECT MAX(mon) FROM base)"})
    real = "mon GLOB '[0-9]*'"
    months = [m for (m,) in con.execute(f"SELECT DISTINCT {ms} FROM {T}{cut} ORDER BY 1") if m] if u["time"] else []
    years = sorted({m[:4] for m in months}) if u["time_kind"] in ("date", "month", "ym") else []
    unit = {"month": L("month", "月"), "year": L("year", "年")}["year" if u["time_kind"] == "year" else "month"]
    yoy = len(years) >= 2 and any(m[:4] == years[-2] and m[5:] <= months[-1][5:] for m in months) and u["time_kind"] != "year"
    params = [{"id": "red", "label": L("Red from growth of", "涨幅超过多少标红"), "value": u["red"], "fmt": "pct", "input": True, "note": L("The answer you gave, or the default", "按你的回答，没答就用默认值")}]
    if yoy:
        params += [{"id": "ty", "label": L("This year", "今年"), "sql": f"SELECT MAX(substr(mon, 1, 4)) FROM base WHERE {real}", "fmt": "text"},
                   {"id": "ly", "label": L("Last year", "去年"), "sql": f"SELECT CAST(MAX(substr(mon, 1, 4)) - 1 AS TEXT) FROM base WHERE {real}", "fmt": "text"},
                   {"id": "upto", "label": L("Up to month", "算到几月"), "sql": f"SELECT substr(MAX(mon), 6, 2) FROM base WHERE {real}", "fmt": "text", "note": L("Last year is cut at the same month", "去年也只算到同一个月")}]
        now, was = "substr(mon, 1, 4) = :ty", "substr(mon, 1, 4) = :ly AND substr(mon, 6, 2) <= :upto"
        t_now, t_was = L(f"{years[-1]} to date", f"{years[-1]} 累计"), L(f"{years[-2]} same months", f"{years[-2]} 同期")
    elif u["quarter"] and years and len(done := sorted({f"{m[:4]} Q{(int(m[5:]) + 2) // 3}" for m in months if int(m[5:]) % 3 == 0})) >= 2:
        params += [{"id": "ty", "label": L("Newest full quarter", "最新的完整季度"), "sql": "SELECT MAX(per) FROM base WHERE CAST(substr(mon, 6, 2) AS INT) % 3 = 0", "fmt": "text", "note": L("A quarter counts once its last month is in", "季度最后一个月有数才算")},
                   {"id": "ly", "label": L("The quarter before", "上一季度"), "sql": "SELECT MAX(per) FROM base WHERE per < (SELECT MAX(per) FROM base WHERE CAST(substr(mon, 6, 2) AS INT) % 3 = 0)", "fmt": "text"}]
        now, was, t_now, t_was = "per = :ty", "per = :ly", done[-1], done[-2]
    elif len(months) >= 2:
        params += [{"id": "ty", "label": L("Newest", "最新一期"), "sql": f"SELECT MAX(mon) FROM base WHERE {real}", "fmt": "text"},
                   {"id": "ly", "label": L("The one before", "上一期"), "sql": f"SELECT MAX(mon) FROM base WHERE {real} AND mon < (SELECT MAX(mon) FROM base WHERE {real})", "fmt": "text"}]
        now, was, t_now, t_was = "mon = :ty", "mon = :ly", str(months[-1]), str(months[-2])
    else:
        now, was, t_now, t_was = "1", "0", L("Total", "合计"), ""
    if u["stock"] and yoy:                       # a balance is read on the last month, never added over months
        now, was, t_now, t_was = "mon = :ty || '-' || :upto", "mon = :ly || '-' || :upto", str(months[-1]), f"{years[-2]}-{months[-1][5:]}"
    S = lambda cond, x="v": f"SUM(CASE WHEN {cond} THEN {x} ELSE 0 END)"
    size = con.execute(f"SELECT SUM(ABS(v)) FROM (SELECT SUM({val}) AS v FROM {T}{cut} GROUP BY {ms} ORDER BY {ms} DESC LIMIT 1)").fetchone()[0] or 0
    fmt = "int" if u["measure"] is None or size >= 10_000 or next(c for c in t["cols"] if c["name"] == u["measure"]).get("whole") else "num1"
    dfmt = "dint" if fmt == "int" else "dnum"
    comp, plan = bool(t_was), bool(pl)
    params += [{"id": "low", "label": L("Red from a fall of", "跌幅超过多少标红"), "value": -u["red"], "fmt": "dpct", "input": True}] if u["better"] == "up" and comp else []
    grow = {"down": [{"op": ">", "v": "p:red", "style": "bad"}, {"op": "<", "v": 0, "style": "good"}], "up": [{"op": "<", "v": "p:low", "style": "bad"}, {"op": ">", "v": 0, "style": "good"}]}.get(u["better"], [])
    off = {"down": [{"op": ">", "v": 1.1, "style": "bad"}, {"op": "<", "v": .9, "style": "warn"}], "up": [{"op": "<", "v": .9, "style": "bad"}, {"op": ">=", "v": 1, "style": "good"}]}.get(u["better"], [{"op": ">", "v": 1.1, "style": "warn"}, {"op": "<", "v": .9, "style": "warn"}])
    if u["better"] != "down" or not comp:
        params = [x for x in params if x["id"] != "red"]
    src = lambda d: f"(SELECT mon, per, v, 0 AS p, {q(d)} FROM base UNION ALL SELECT mon, per, 0, p, {q(d)} FROM plan)" if d in pd else f"(SELECT mon, per, v, 0 AS p, {q(d)} FROM base)"

    def by(d, n):
        cols = [{"key": "k", "title": d, "fmt": "text"}, {"key": "now", "title": t_now, "fmt": fmt, "total": "sum", "bar": True}, {"key": "share", "title": L("Share", "占比"), "fmt": "pct", "f": '=IFERROR({now}/SUM({#now}),"")'}]
        sel = [f"{S(now)} AS now", f"{S(now)} * 1.0 / NULLIF((SELECT SUM(v) FROM base WHERE {now}), 0) AS share"]
        if comp:
            cols += [{"key": "was", "title": t_was, "fmt": fmt, "total": "sum"}, {"key": "diff", "title": L("Change", "差"), "fmt": dfmt, "f": "={now}-{was}", "total": "sum"},
                     {"key": "grow", "title": L("Growth", "同比") if yoy else L("Growth", "环比"), "fmt": "dpct", "f": '=IF({was}>0,{now}/{was}-1,"")', "total": '=IFERROR({now}/{was}-1,"")', "flags": grow}]
            sel += [f"{S(was)} AS was", f"{S(now)} - {S(was)} AS diff", f"CASE WHEN {S(was)} > 0 THEN {S(now)} * 1.0 / {S(was)} - 1 END AS grow"]
        if d in pd:
            cols += [{"key": "plan", "title": pl["col"], "fmt": fmt, "total": "sum"}, {"key": "use", "title": L("Actual / plan", "实际 / 计划"), "fmt": "pct", "f": '=IF({plan}>0,{now}/{plan},"")', "total": '=IFERROR({now}/{plan},"")', "flags": off}]
            sel += [f"{S(now, 'p')} AS plan", f"CASE WHEN {S(now, 'p')} > 0 THEN {S(now)} * 1.0 / {S(now, 'p')} END AS use"]
        return {"type": "table", "id": f"by{n}", "title": L(f"{what} by {d}", f"按{d}看{what}"), "sql": f"SELECT {q(d)} AS k, {', '.join(sel)} FROM {src(d)} GROUP BY 1" + (" HAVING now <> 0 OR was <> 0" if comp else "") + " ORDER BY now DESC, k", "cols": cols, "total": True, "filter": True}

    def bars(d, n):
        return {"type": "chart", "of": f"by{n}", "kind": "bar", "x": "k", "y": [{"key": "now", "name": t_now}] + ([{"key": "plan", "name": pl["col"], "color": "#BFBFBF"}] if d in pd else [{"key": "was", "name": t_was, "color": "#BFBFBF"}] if comp else []), "title": L(f"{d}: {t_now}" + (f" against {pl['col']}" if d in pd else f" against {t_was}" if comp else ""), f"{d}：{t_now}" + (f"和{pl['col']}" if d in pd else f"和{t_was}" if comp else "")), "at": "below", "rows": SPLIT}

    sheets, checks = [], []
    show = lambda x: f"printf('%,.{0 if fmt == 'int' else 1}f', {x})"
    kpis = [{"label": f"{what} · {t_now}", "sql": f"SELECT SUM(v) FROM base WHERE {now}", "fmt": fmt}]
    if comp:
        G = f"(SELECT SUM(v) FROM base WHERE {now}) * 1.0 / NULLIF((SELECT SUM(v) FROM base WHERE {was}), 0) - 1"
        kpis[0]["sub"] = f"SELECT {lit(t_was + ' ')} || {show(f'(SELECT SUM(v) FROM base WHERE {was})')}"
        kpis.append({"label": L("Growth", "同比" if yoy else "环比"), "sql": f"SELECT {G}", "fmt": "dpct", **({"state": f"SELECT CASE WHEN {G} " + ("> :red" if u["better"] == "down" else "< :low") + " THEN 'bad' ELSE 'info' END"} if u["better"] else {})})
    if plan:
        kpis.append({"label": L("Actual / plan", "实际 / 计划"), "sql": f"SELECT (SELECT SUM(v) FROM base WHERE {now}) * 1.0 / NULLIF((SELECT SUM(p) FROM plan WHERE {now}), 0)", "sub": f"SELECT {lit(pl['col'] + ' ')} || {show(f'(SELECT SUM(p) FROM plan WHERE {now})')}", "fmt": "pct"})
    if dims:
        d = dims[0]
        kpis.append({"label": L(f"Largest {d}", f"最大的{d}"), "sql": f"SELECT {q(d)} FROM base WHERE {now} GROUP BY 1 ORDER BY SUM(v) DESC LIMIT 1", "fmt": "text",
                     "sub": f"SELECT CAST(ROUND(100.0 * SUM(v) / NULLIF((SELECT SUM(v) FROM base WHERE {now}), 0)) AS INT) || '%' FROM base WHERE {now} GROUP BY {q(d)} ORDER BY SUM(v) DESC LIMIT 1"})
    front = [{"type": "kpis", "items": kpis}]
    if dims:
        front.append({"type": "findings", "title": L("What stands out", "看出了什么"), "sql": _findings(u, L, now, was, comp, dims[0] in pd, show, src(dims[0]), dfmt)})
    if len(months) >= 3:
        if yoy and not u["stock"] or yoy:
            front += [{"type": "table", "id": "trend", "title": L("By month", "每月"), "sql": f"SELECT substr(mon, 6, 2) AS m, {S('substr(mon, 1, 4) = :ty')} AS now, {S('substr(mon, 1, 4) = :ly')} AS was FROM base WHERE {real} GROUP BY 1 ORDER BY 1",
                       "cols": [{"key": "m", "title": L("Month", "月份"), "fmt": "text"}, {"key": "now", "title": years[-1], "fmt": fmt, **({} if u["stock"] else {"total": "sum"})}, {"key": "was", "title": years[-2], "fmt": fmt, **({} if u["stock"] else {"total": "sum"})}], "total": not u["stock"]},
                      {"type": "chart", "of": "trend", "kind": "column", "x": "m", "y": [{"key": "now", "name": years[-1]}, {"key": "was", "name": years[-2], "line": True, "color": "#666666"}], "title": L(f"{what} by month", f"每月{what}"), "at": "side"}]
        else:
            front += [{"type": "table", "id": "trend", "title": L(f"By {unit}", f"每{unit}"), "sql": f"SELECT mon AS m, SUM(v) AS now{', (SELECT SUM(p) FROM plan WHERE plan.mon = base.mon) AS plan' if plan else ''} FROM base WHERE {real} GROUP BY 1 ORDER BY 1",
                       "cols": [{"key": "m", "title": unit, "fmt": "text"}, {"key": "now", "title": what, "fmt": fmt, **({} if u["stock"] else {"total": "sum"})}] + ([{"key": "plan", "title": pl["col"], "fmt": fmt, "total": "sum"}] if plan else []), "total": not u["stock"]},
                      {"type": "chart", "of": "trend", "kind": "column", "x": "m", "y": [{"key": "now", "name": what}] + ([{"key": "plan", "name": pl["col"], "line": True, "color": "#666666"}] if plan else []), "title": L(f"{what} by {unit}", f"每{unit}{what}"), "at": "side"}]
    G1, G2, G3 = L("Read first", "先看这页"), L("Splits", "分开看"), L("Behind the figures", "底账")
    sheets.append({"name": L("Overview", "总览"), "group": G1, "ask": L("How much, going where, and what needs a decision", "有多少，往哪走，要定什么"), "blocks": front})
    for n, d in enumerate(dims):
        sheets.append({"name": _sheet(L(f"By {d}", f"按{d}"), sheets), "group": G2, "ask": L(f"Which {d} is large, growing or over", f"哪个{d}大、在涨、超了"), "blocks": [by(d, n), bars(d, n)]})
        if d in pd:
            checks.append({"name": L(f"The plan by {d} adds up to the plan", f"计划按{d}相加 = 计划总数"), "a": f"SELECT SUM(p) FROM {src(d)} WHERE {now}", "b": f"SELECT SUM(p) FROM plan WHERE {now}", "tol": .01})
        checks.append({"name": L(f"{d} adds up to the total", f"{d}相加 = 总数"), "a": f"SELECT SUM(x) FROM (SELECT SUM(v) AS x FROM base WHERE {now} GROUP BY {q(d)})", "b": f"SELECT SUM(v) FROM base WHERE {now}", "tol": .01})
    if dims and len(months) >= 2 and not u["stock"]:
        d = dims[0]
        blocks = []
        if years and len(months) > 3:
            blocks.append({"type": "matrix", "id": "quarters", "title": L(f"{d} by quarter", f"{d}按季度"), "sql": f"SELECT {q(d)}, substr(mon, 1, 4) || ' Q' || ((CAST(substr(mon, 6, 2) AS INT) + 2) / 3) AS quarter, SUM(v) AS v FROM base WHERE {real} AND substr(mon, 1, 4) >= {lit(years[-2] if len(years) > 1 else years[-1])} GROUP BY 1, 2 ORDER BY 1", "rows": [d], "col": "quarter", "val": "v", "fmt": fmt, "total": True, "scale": True})
        blocks.append({"type": "matrix", "id": "months", "title": L(f"{d} by {unit}", f"{d}按{unit}"), "sql": f"SELECT {q(d)}, mon, SUM(v) AS v FROM base WHERE {real} AND mon >= {lit(months[-24:][0])} GROUP BY 1, 2 ORDER BY 1", "rows": [d], "col": "mon", "val": "v", "fmt": fmt, "total": True, "scale": True})
        sheets.append({"name": L("Rolling", "滚动"), "group": G2, "ask": L("The same figure period by period", "同一个数一期一期看"), "blocks": blocks})
    if len(dims) >= 2:
        a, b = dims[:2]
        sheets.append({"name": L("Crossed", "交叉"), "group": G2, "ask": L(f"Where {a} and {b} meet", f"{a}和{b}交在哪"), "blocks": [{"type": "matrix", "id": "cross", "title": f"{a} × {b}", "sql": f"SELECT {q(a)}, {q(b)}, SUM(v) AS v FROM base WHERE {now} AND {q(b)} IN (SELECT {q(b)} FROM base WHERE {now} GROUP BY 1 ORDER BY SUM(v) DESC LIMIT 16) GROUP BY 1, 2 ORDER BY 1", "rows": [a], "col": b, "val": "v", "fmt": fmt, "total": True, "scale": True, "note": L(f"The 16 largest {b}", f"{b}只列最大的 16 个") if next(c for c in t["cols"] if c["name"] == b)["different"] > 16 else ""}]})
    sheets += _behind(u, onto, L, G3)
    raw = f"SELECT SUM({val}) FROM {T}"
    if u.get("once"):
        part = f"(SELECT SUM(v) FROM base)" + (f" + (SELECT COALESCE(SUM({val}), 0) FROM {F} WHERE NOT ({cut[7:]}))" if cut else "")
        checks.append({"name": L("Counted plus what was left out = the file", "算进来的 + 没算的 = 文件总数"), "a": f"SELECT {part} + (SELECT SUM({val}) FROM {T}) - (SELECT SUM({val}) FROM {F})", "b": raw, "tol": .01, "note": L(f"{u['double_rows']} copied rows count once", f"{u['double_rows']} 行重复的只算一次") + (L(f"; {r['month']} on is left out", f"；{r['month']} 起没算") if cut else "")})
    elif cut:
        checks.append({"name": L("Counted plus the months not over = the file", "算进来的 + 没过完的月份 = 文件总数"), "a": f"SELECT (SELECT SUM(v) FROM base) + (SELECT COALESCE(SUM({val}), 0) FROM {T} WHERE NOT ({cut[7:]}))", "b": raw, "tol": .01, "note": L(f"{r['month']} on is left out", f"{r['month']} 起没算")})
    else:
        checks.append({"name": L("The pages add up to the file", "各页的底数 = 文件总数"), "a": "SELECT SUM(v) FROM base", "b": raw, "tol": .01})
    return {"title": _title(u, L), "subtitle": L(f"From {t['file'] or t['name']}, {t['rows']:,} rows", f"来自 {t['file'] or t['name']}，{t['rows']:,} 行"), "lang": u["lang"], "note": L("Totals and rates are live formulas. Yellow cells can be changed.", "合计和比率是活公式，黄底的格子能改。") + ((" " if u["lang"] != "zh" else "") + L(f"{r['month']} is not finished and is left out.", f"{r['month']} 起还没过完，没算进来。") if cut else ""), "views": views, "params": params, "sheets": sheets, "checks": checks, **({"today": u["today"]} if u.get("today") else {})}


def _title(u, L):
    g = re.split(r"[。.!！?？\n;；，,]", u["goal"])[0].strip()
    return g[:40] if 4 <= len(g) <= 40 else L(f"{u['measure'] or 'Rows'} report", f"{u['measure'] or '行数'}分析")


def _sheet(name, sheets):
    n = re.sub(r"[\[\]:*?/\\']", " ", name).strip()[:28] or "Page"
    have, k, x = {s["name"].lower() for s in sheets}, 2, n
    while x.lower() in have:
        x, k = f"{n} {k}", k + 1
    return x


def _findings(u, L, now, was, comp, plan, show, src, dfmt) -> str:
    """At most four, each one row out of SQL. Which way is bad comes from the answer; without one nothing is called bad."""
    D, parts, up = q(u["dims"][0]), [], u["better"] == "up"
    plus = f"printf('%+,.{0 if dfmt == 'dint' else 1}f', g.now - g.was)"
    head = f"WITH g AS (SELECT {D} AS k, SUM(CASE WHEN {now} THEN v ELSE 0 END) AS now, SUM(CASE WHEN {was} THEN v ELSE 0 END) AS was, SUM(CASE WHEN {now} THEN p ELSE 0 END) AS pl FROM {src} GROUP BY 1), s AS (SELECT SUM(now) AS now FROM g) "
    say = lambda level, name, text, act, o, frm: parts.append(f"SELECT {level} AS level, g.k || {lit(name)} AS title, {text} AS text, {lit(act)} AS act, g.k AS who, {o} AS o FROM {frm}")
    span = f"{show('g.was')} || {lit(L(' to ', ' 到 '))} || {show('g.now')} || {lit(L(', ', '，'))} || {plus}"
    lv = lambda worse, test: "'info'" if not u["better"] else f"CASE WHEN g.was > 0 AND g.now * 1.0 / g.was - 1 {test} THEN 'bad' ELSE 'info' END" if worse else "'good'"
    if comp:
        say(lv(not up, "> :red"), L(" grew the most", " 涨得最多"), span, L("Ask what is new and whether it stays.", "问清楚多出来的是什么、会不会一直有。") if not up else L("Find out what worked and where else it fits.", "弄清楚什么起了作用，别处能不能照做。"), 1 if not up else 2, "(SELECT * FROM g WHERE now > was ORDER BY now - was DESC LIMIT 1) g")
        say(lv(up, "< :low"), L(" fell the most", " 降得最多"), span, L("First make sure it is not late data, then ask why.", "先确认不是数据没补齐，再问原因。"), 2 if not up else 1, "(SELECT * FROM g WHERE now < was ORDER BY now - was LIMIT 1) g")
    if plan:
        t = f"{show('g.now')} || {lit(L(' against ', '，计划 '))} || {show('g.pl')} || ', ' || CAST(ROUND(100.0 * g.now / g.pl) AS INT) || '%'"
        if up:
            say("'bad'", L(" is furthest under plan", " 离计划最远"), t, L("Agree what closes the gap, or change the plan.", "说好怎么补上，或者改计划。"), 0, "(SELECT * FROM g WHERE pl > 0 AND now < pl * 0.9 ORDER BY now - pl LIMIT 1) g")
        else:
            say("'bad'" if u["better"] else "'warn'", L(" is furthest over plan", " 超计划最多"), t, L("Decide: raise the plan or bring it down.", "要么加计划，要么降下来，定一个。"), 0, "(SELECT * FROM g WHERE pl > 0 AND now > pl * 1.1 ORDER BY now - pl DESC LIMIT 1) g")
    say("'info'", L(" is the largest", " 占得最多"), f"CAST(ROUND(100.0 * g.now / s.now) AS INT) || '%' || {lit(L(' of the total, ', '，'))} || {show('g.now')}", "", 3, "(SELECT * FROM g ORDER BY now DESC LIMIT 1) g, s WHERE s.now > 0")
    return head + f"SELECT level, title, text, act, who FROM ({' UNION ALL '.join(parts)}) ORDER BY o"


def _behind(u, onto, L, group) -> list[dict]:
    """Two pages every book gets: how clean the data is, and what every column was taken for."""
    t = next(x for x in onto["tables"] if x["name"] == u["table"])
    T = q(t["name"])
    rows = [f"SELECT {i} AS o, {lit(c['name'])} AS col, (SELECT COUNT(*) FROM {T}) AS n, (SELECT COUNT(*) FROM {T} WHERE {q(c['name'])} IS NULL) AS empty, (SELECT COUNT(DISTINCT {q(c['name'])}) FROM {T}) AS diff" for i, c in enumerate(t["cols"][:60])]
    health = {"type": "table", "id": "health", "title": L("Blanks per column", "每列空了多少"), "sql": "SELECT col, n, empty, empty * 1.0 / n AS rate, diff FROM (" + " UNION ALL ".join(rows) + ") ORDER BY empty DESC, o",
              "cols": [{"key": "col", "title": L("Column", "列"), "fmt": "text"}, {"key": "n", "title": L("Rows", "行数"), "fmt": "int"}, {"key": "empty", "title": L("Blank", "空的"), "fmt": "int"}, {"key": "rate", "title": L("Blank share", "空的占比"), "fmt": "pct", "f": "={empty}/{n}", "flags": [{"op": ">", "v": .2, "style": "warn"}]}, {"key": "diff", "title": L("Different values", "不同的值"), "fmt": "int"}]}
    dbl = {"type": "kpis", "items": [{"label": L("Rows", "行数"), "sql": f"SELECT COUNT(*) FROM {T}", "fmt": "int"},
                                     {"label": L("Exact double rows", "一模一样的重复行"), "sql": f"SELECT COUNT(*) - (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM {T})) FROM {T}", "fmt": "int", "sub": L("Counted once, as you said", "按你说的只算一次") if u.get("once") else L("Still counted; clean the file if they are mistakes", "现在照算，要是录重了请改源文件"), "state": f"SELECT CASE WHEN COUNT(*) > (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM {T})) THEN 'warn' ELSE 'good' END FROM {T}"}]}
    role = {"key": L("key", "主键"), "code": L("code", "编码"), "time": L("time", "时间"), "dimension": L("split", "维度"), "measure": L("adds up", "可以加"), "stock": L("a level, not added over time", "存量，不能跨月加"), "rate": L("a rate, never added", "比率，不能加"), "person": L("person", "人"), "text": L("text", "文字")}
    on = [(x["name"], c["name"], role[c["role"]] + (L(" (plan)", "（计划）") if c.get("plan") else "")) for x in onto["tables"] for c in x["cols"]][:400]
    know = [{"type": "table", "id": "onto", "title": L("What each column was taken for", "每一列当成什么"), "sql": "WITH x(tab, col, role) AS (VALUES " + ", ".join(f"({lit(a)}, {lit(b)}, {lit(c)})" for a, b, c in on) + ") SELECT tab, col, role FROM x",
             "cols": [{"key": "tab", "title": L("Table", "表"), "fmt": "text"}, {"key": "col", "title": L("Column", "列"), "fmt": "text"}, {"key": "role", "title": L("Taken as", "当成"), "fmt": "text"}], "filter": True}]
    if onto["links"]:
        know.insert(0, {"type": "table", "id": "links", "title": L("How the tables join", "表和表怎么连"), "sql": "WITH x(a, b, one, n, hit) AS (VALUES " + ", ".join(f"({lit('.'.join(k['from']))}, {lit('.'.join(k['to']))}, {lit(L('yes', '是') if k['one'] else L('no', '否'))}, {k['rows']}, {k['found']})" for k in onto["links"]) + ") SELECT a, b, one, n, hit, hit * 1.0 / n AS rate FROM x",
                        "cols": [{"key": "a", "title": L("From", "从"), "fmt": "text"}, {"key": "b", "title": L("To", "到"), "fmt": "text"}, {"key": "one", "title": L("Right side unique", "右边唯一"), "fmt": "text"}, {"key": "n", "title": L("Rows", "行数"), "fmt": "int"}, {"key": "hit", "title": L("Found", "对上的"), "fmt": "int"}, {"key": "rate", "title": L("Found share", "对上率"), "fmt": "pct", "f": "={hit}/{n}", "flags": [{"op": "<", "v": .95, "style": "warn"}]}]})
    if u.get("answers"):
        know.insert(0, {"type": "table", "id": "said", "title": L("What was asked and answered", "问过什么、怎么答的"), "sql": "WITH x(a, b, c) AS (VALUES " + ", ".join(f"({lit(x['ask'])}, {lit(x['answer'])}, {lit(L('you', '你答的') if x['chosen'] else L('default', '默认'))})" for x in u["answers"]) + ") SELECT a, b, c FROM x",
                        "cols": [{"key": "a", "title": L("Question", "问题"), "fmt": "text", "width": 46}, {"key": "b", "title": L("Answer", "回答"), "fmt": "text", "width": 24}, {"key": "c", "title": L("From", "来自"), "fmt": "text"}]})
    return [{"name": L("Data health", "数据体检"), "group": group, "ask": L("What is missing or doubled in the files", "文件里缺什么、重了什么"), "blocks": [dbl, health]},
            {"name": L("Definitions", "口径"), "group": group, "ask": L("How the files were read", "文件是怎么理解的"), "blocks": know}]


# ------------------------------------------------------------------ the model's part

REF = "THE SPEC\n" + resolve.__doc__.split("\n", 2)[2] + f"""
fmt: {', '.join(sorted(resolve.FMTS))}. Formula functions: {', '.join(sorted([*calc.FUNCS, *calc.LAZY]))}.
Formula names: {{key}} same row, {{#key}} the whole column, {{a}}:{{b}} from column a to b in the row, {{t:table.key}} a column of another table, {{p:id}} a parameter. Never cell addresses.
A total is "sum", or a formula over the totals ("={{now}}/{{plan}}"). A flag is {{"op": ">", "v": 0.2 or "p:red", "style": "bad"}} or {{"has": "word", "style": "warn"}}.
"""
RULES = """RULES
- SQLite. One SELECT per sql field, names in double quotes exactly as given. Text dates are ISO, substr("d", 1, 7) is the month.
- Give a formula column its SQL twin under the same key: the engine compares both and refuses the page when they differ.
- Divide with * 1.0 and NULLIF. Never average a rate without its weight. Never add a stock over months. Before a join to a side that is not unique, group it.
- Never type a figure that comes from the data: put it in SQL. A threshold is a param, with input true.
- One page answers one question somebody acts on. Say what is wrong and who does what, in the reader's language, in plain words.
- What the files cannot tell is not guessed: leave it out or make it a yellow input.
JSON only."""


def _json(ask, prompt: str, system: str = "") -> dict:
    from deck_engine.studio.jsonfix import json_from
    return json_from(ask(prompt, system or "You build workbooks that senior managers decide with. You answer with one JSON object."))


def model_understand(ask, u, onto, qs) -> dict:
    d = _json(ask, f"""REQUEST
{u['goal'] or '(none)'}

{O.text(onto)}

READ BY RULES SO FAR
{json.dumps({k: u[k] for k in ('table', 'measure', 'plan', 'time', 'dims')}, ensure_ascii=False)}
QUESTIONS ALREADY ASKED: {'; '.join(x['ask'] for x in qs)}

Say what the person wants to achieve, who reads it and what they decide with it. Then at most 3 more questions, only where a different answer changes the figures or the pages and the files cannot tell (a definition, a formula of their company, a quota, who owns what). Each has 2 to 4 options and a default that is safe.
{{"goal": "", "readers": "", "decisions": [""], "measure": "column or empty", "dims": ["columns, most useful first"], "questions": [{{"id": "short_id", "ask": "", "why": "", "options": [""], "default": ""}}]}}""")
    return d


def _errs(spec: dict, db) -> list[str]:
    try:
        k = resolve.Book(json.loads(json.dumps(spec)), db)
    except resolve.BookError as e:
        return e.errors
    try:
        return k.errors + [f"check {c['name']}: {c['a']} is not {c['b']}" for c in k.checks if not c["ok"]]
    finally:
        k.close()


def typed(spec: dict, said: str) -> list[str]:
    """Figures somebody typed into the words of a page. They would not follow the data."""
    ok = {x.replace(",", "") for x in SAID.findall(said)}
    bad = []

    def look(where, text):
        text = re.sub(r"%[-+0 ,#]*\d*(?:\.\d+)?[a-z%]", " ", text)
        for x in SAID.findall(re.sub(r"\b(?:19|20)\d\d(?:-\d\d)?(?:-\d\d)?\b", " ", text)):
            n = x.replace(",", "")
            if n not in ok and float(n) > 12:
                bad.append(f"{where}: the figure {x} is typed into the words, take it from SQL")
    for s in spec.get("sheets") or []:
        for b in s.get("blocks") or []:
            at = f"{s.get('name')} {b.get('type')}"
            words = [b.get("text"), b.get("title"), b.get("note")] + ([b.get("sql")] if b.get("type") in ("findings", "text") else [])
            words += [w for i in b.get("items") or [] for w in (i.get("label"), i.get("sub"), i.get("state"))]
            for w in words:
                if isinstance(w, str):
                    look(at, " ".join(m[0] for m in re.finditer(r"'(?:[^']|'')*'", w)) if resolve.SELECT.match(w) else w)
    return bad


def _assumed(spec: dict, said: str, zhs: bool) -> None:
    """A param value nobody gave is marked as an assumption, on the page where it can be changed."""
    ok = {float(x.replace(",", "")) for x in SAID.findall(said)}
    for p in spec.get("params") or []:
        v = p.get("value")
        if isinstance(v, (int, float)) and v not in ok and v * 100 not in ok and not str(p.get("note") or "").startswith(("假设", "Assumed")):
            p["note"] = (("假设，请确认。" if zhs else "Assumed, please confirm. ") + str(p.get("note") or "")).strip()
            p["input"] = True


def compose(ask, u, onto, fl: dict, db, run, log=print) -> tuple[dict, list[str]]:
    """The model writes the outline, then one page at a time; every piece must run before it is kept."""
    said = u["goal"] + " " + " ".join(f"{a['ask']} {a['answer']}" for a in u.get("answers") or []) + " " + str(u["red"] * 100)
    know = f"REQUEST\n{u['goal']}\n" + "".join(f"- {a['ask']} {a['answer']}\n" for a in u.get("answers") or []) + (f"Reader: {u.get('readers')}\nDecides: {'; '.join(u.get('decisions') or [])}\n" if u.get("readers") else "") + f"\nTABLES\n{O.text(onto)}\n"
    have = {"views": fl["views"], "params": fl["params"], "pages": [{"name": s["name"], "ask": s["ask"]} for s in fl["sheets"]]}
    score = lambda e: (max(0, 100 - 20 * len(e)), e)

    def outline_errs(o):
        e = []
        if not isinstance(o.get("pages"), list) or not o["pages"]:
            return ["pages is missing"]
        names = [str(p.get("name") or "") for p in o["pages"]]
        e += [f"page name {n!r}: 1 to 28 characters, none of []:*?/\\'" for n in names if not n or len(n) > 28 or re.search(r"[\[\]:*?/\\']", n)] + ([] if len({n.lower() for n in names}) == len(names) else ["two pages have the same name"])
        probe = {"title": "x", "views": o.get("views") or [], "params": o.get("params") or [], "sheets": [{"name": "x", "blocks": [{"type": "text", "text": "x"}]}], "today": u.get("today")}
        return e + (["the view base is gone"] if not any(v.get("name") == "base" for v in probe["views"]) else []) + _errs(probe, db)

    P1 = know + f"\nWHAT EXISTS ALREADY (it runs)\n{json.dumps(have, ensure_ascii=False)}\n\n{RULES}\n\nWrite the outline: at most 12 pages in the order a busy manager reads them, and the views several pages share (one definition, one place). Keep the view base as it is. Leave out data health and definitions, they are added by themselves.\n" + '{"title": "", "subtitle": "", "note": "", "views": [{"name": "", "about": "", "sql": ""}], "params": [{"id": "", "label": "", "value": 0, "fmt": "", "input": true, "note": ""}], "pages": [{"name": "", "group": "who it is for", "ask": "the question it answers", "shows": "tables, charts and formulas on it"}]}'
    o = run.step("outline", lambda: _json(ask, P1), check=lambda x: score(outline_errs(x)), repair=lambda x, e: _json(ask, P1 + f"\n\nYOUR LAST ANSWER\n{json.dumps(x, ensure_ascii=False)}\nWHAT IS WRONG\n- " + "\n- ".join(e[:12]) + "\nAnswer with the whole outline, corrected."), rounds=3, route_name="strong")
    if outline_errs(o):
        return fl, ["the model's outline did not run, so the book is laid out by the rules: " + "; ".join(outline_errs(o)[:3])]
    spec = {"title": str(o.get("title") or fl["title"])[:80], "subtitle": o.get("subtitle") or fl["subtitle"], "note": o.get("note") or fl["note"], "lang": u["lang"], "views": o["views"], "params": o.get("params") or fl["params"], "sheets": [], "checks": [], **({"today": u["today"]} if u.get("today") else {})}
    _assumed(spec, said, u["lang"] == "zh")
    left = []
    for i, p in enumerate(o["pages"][:12]):
        head = {"name": p["name"], "group": p.get("group") or "", "ask": p.get("ask") or ""}

        def errs(x, head=head):
            if not isinstance(x.get("blocks"), list) or not x["blocks"]:
                return ["blocks is missing"]
            one = {**spec, "sheets": [*spec["sheets"], {**head, "blocks": x["blocks"]}], "checks": x.get("checks") or []}
            return _errs(one, db) + typed({"sheets": [{**head, "blocks": x["blocks"]}]}, said)
        used = [f"{b['id']} ({s['name']})" for s in spec["sheets"] for b in s["blocks"] if b.get("id")]
        P2 = know + f"\nVIEWS\n{json.dumps(spec['views'], ensure_ascii=False)}\nPARAMS {json.dumps(spec['params'], ensure_ascii=False)}\nTABLE IDS IN USE {', '.join(used) or 'none'}\n\n{REF}\n{RULES}\n\nWrite this one page: {json.dumps(p, ensure_ascii=False)}\n" + '{"blocks": [], "checks": [{"name": "", "a": "SELECT", "b": "SELECT"}]}  checks: two ways to the same figure, where the page adds something up.'
        got = run.step(f"page {i + 1} {p['name']}", lambda P2=P2: _json(ask, P2), check=lambda x: score(errs(x)), repair=lambda x, e, P2=P2: _json(ask, P2 + f"\n\nYOUR LAST ANSWER\n{json.dumps(x, ensure_ascii=False)}\nWHAT IS WRONG\n- " + "\n- ".join(e[:12]) + "\nAnswer with the whole page, corrected."), rounds=3, route_name="fast")
        if bad := errs(got):
            left.append(f"{p['name']}: {'; '.join(bad[:3])}")
            continue
        spec["sheets"].append({**head, "blocks": got["blocks"]})
        spec["checks"] += got.get("checks") or []
    if not spec["sheets"]:
        return fl, ["no page of the model held, so the book is laid out by the rules", *left]
    # the pages behind the figures and the checks against the file come from the rules, whatever the model wrote
    ids = {b.get("id") for s in spec["sheets"] for b in s["blocks"]}
    for s in fl["sheets"][-2:]:
        if s["name"].lower() not in {x["name"].lower() for x in spec["sheets"]} and not ids & {b.get("id") for b in s["blocks"] if b.get("id")}:
            spec["sheets"].append(s)
    spec["checks"].append(fl["checks"][-1])
    if e := _errs(spec, db):
        return fl, ["the pages did not hold together, so the book is laid out by the rules: " + "; ".join(e[:3]), *left]
    return spec, left


# ------------------------------------------------------------------ the run

def stamp(files, prompt, sets=None) -> str:
    h = hashlib.sha256(f"{VERSION}|{prompt}|".encode())
    for f in files:
        name, p = (Path(f).name, Path(f)) if not isinstance(f, tuple) else (f[0], Path(f[1]))
        h.update(name.encode())
        with p.open("rb") as x:
            for b in iter(lambda: x.read(1 << 20), b""):
                h.update(b)
    h.update(json.dumps(sets or {}, sort_keys=True, ensure_ascii=False, default=str).encode())
    return h.hexdigest()[:20]


def _asker(ask):
    if ask != "auto":
        return ask, None
    from deck_engine.studio import harness
    a = harness.asker("fast", max_tokens=16000)
    if a is None:
        return None, "no model is set up"
    return a, None


def look(files, prompt: str = "", *, ask="auto", lang: str = "", sets=None, root=None, today: str | None = None, log=print) -> dict:
    """Read, understand, ask back. today: a fixed date for a book that must come out the same on any day. -> {run, understanding, questions, ontology, tables, model}"""
    from deck_engine.studio.harness import Run
    ask, _why = _asker(ask)
    run = Run("workbook", {"s": stamp(files, prompt, sets), "lang": lang, "model": bool(ask)}, root=Path(root) if root else None, log=log)
    db = run.dir / "data.db"
    tables = run.step("read", lambda: store.load(files, db, sets), fresh=not db.is_file())
    con = resolve.connect(db, today=today)
    try:
        onto = run.step("ontology", lambda: O.draft(con, tables))
        u = {**understand(prompt, onto, lang), **({"today": today} if today else {})}
        qs = questions(u, con)
        problems = []
        if ask:
            try:
                m = run.step("understand", lambda: model_understand(ask, u, onto, qs))
                t = next(x for x in onto["tables"] if x["name"] == u["table"])
                if m.get("measure") in u["measures"]:
                    u["measure"] = m["measure"]
                good = [d for d in m.get("dims") or [] if d in u["all_dims"]]
                u["dims"] = [*good, *[d for d in u["dims"] if d not in good]][:4]
                u.update({k: m.get(k) for k in ("readers", "decisions") if m.get(k)})
                if isinstance(m.get("goal"), str) and m["goal"]:
                    u["reads_as"] = m["goal"]
                qs = questions(u, con)
                for x in (m.get("questions") or [])[:3]:
                    if x.get("ask") and x.get("id") not in {y["id"] for y in qs}:
                        o = [str(v)[:80] for v in x.get("options") or [] if v][:4]
                        qs.append({"id": re.sub(r"\W", "_", str(x.get("id") or f"q{len(qs)}"))[:30], "ask": str(x["ask"])[:200], "why": str(x.get("why") or "")[:200], "options": o, "default": str(x.get("default") or (o[0] if o else ""))[:80]})
            except Exception as e:  # the rules' reading stands; the reason is shown, not swallowed
                problems.append(f"the model did not answer ({type(e).__name__}: {str(e)[:140]}), the files were read by rules")
    finally:
        con.close()
    return {"run": str(run.dir), "db": str(db), "tables": tables, "ontology": onto, "understanding": u, "questions": qs, "model": bool(ask) and not problems, "problems": problems}


def build(seen: dict, out, answers: dict | None = None, *, ask="auto", name: str = "", check: bool = True, log=print) -> dict:
    """The answers settle the understanding, then outline, pages, files, proof."""
    from deck_engine.studio.harness import Run
    ask, why = _asker(ask)
    if ask and not seen["model"]:
        ask, why = None, "; ".join(seen["problems"]) or "the model did not answer"
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    u, db = settle(seen["understanding"], answers, seen["questions"]), Path(seen["db"])
    run = Run("workbook-build", {"seen": Path(seen["run"]).name, "u": u, "model": bool(ask)}, root=Path(seen["run"]).parent.parent, log=log)
    con = resolve.connect(db, today=u.get("today"))
    try:
        fl = floor(u, seen["ontology"], con)
    finally:
        con.close()
    if e := _errs(fl, db):
        raise resolve.BookError(["the rules' own layout does not hold on this file", *e[:6]])
    by, left = "rules", []
    spec = fl
    if ask:
        spec, left = compose(ask, u, seen["ontology"], fl, db, run, log)
        by = "rules" if spec is fl else "model"
    return finish(spec, db, out, name=name, check=check, extra={"by": by, "why_rules": why if by == "rules" else None, "left_out": left, "understanding": u, "steps": run.verdict()["steps"]})


def finish(spec: dict, db, out, *, name: str = "", check: bool = True, extra: dict | None = None) -> dict:
    """Spec -> files -> proof. spec.json is what a rerun on next month's files needs."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r'[^\w. -]', "", name or spec["title"]).strip(" .")[:60] or "workbook"
    (out / "spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), "utf-8")
    k = resolve.Book(json.loads(json.dumps(spec)), db)
    try:
        x, h = out / f"{stem}.xlsx", out / f"{stem}.html"
        rep = book.write(spec, db, x, k)
        dash.write(k, h)
        v = verify(x, rep) if check else {"recalculated": None, "ok": None, "why": "not asked for"}
        rep.pop("cells", None)
        res = {"xlsx": str(x), "html": str(h), "spec": str(out / "spec.json"), "formulas": rep["formulas"], "proved": rep["proved"], "sheets": rep["sheets"], "charts": rep["charts"], "checks": rep["checks"], "recalc": v, **(extra or {})}
        res["ok"] = all(c["ok"] for c in rep["checks"]) and v.get("ok") is not False
        (out / "report.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), "utf-8")
        return res
    finally:
        k.close()


def rerun(spec: dict, files, out, *, sets=None, name: str = "", check: bool = True) -> dict:
    """The same book on new files. A table that is missing or renamed is an error with its name, not an empty page."""
    out = Path(out)
    db = out / "data.db"
    store.load(files, db, sets)
    if e := _errs(spec, db):
        raise resolve.BookError(["this book does not fit these files", *e[:10]])
    return finish(spec, db, out, name=name, check=check, extra={"by": "rerun"})
