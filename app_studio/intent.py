"""Guess what app the user wants from their tables and one sentence, ask to confirm, then build.

The weak-model path (deepseek-v4.1-flash on the Ascend Model Plaza) must work, so the structure is decided
by rules from the data itself and the model only picks among options the rules listed:

    profile(sets)            every column typed by role: time, dimension, measure, target, forecast, money,
                             ratio, id; joins between tables (shared columns with shared values)
    guess(prompt, sets)      a plan: goal, the main measure, what it is compared against (target, forecast),
                             breakdowns, time grain, views (KPI tiles, trend, ranking, mix, variance table),
                             outputs (dashboard, Excel with native charts, PPT, Word) and the assumptions made
    questions(plan)          2 to 4 questions whose options are the data's own columns, recommended first
    confirm_text(plan)       one short paragraph the user reads before anything is built ("我理解你要...")
    apply(plan, answers)     the confirmed plan; build only runs on a confirmed plan
    refine(plan, prompt, ask) a model (any strength) may re-pick options; every pick is checked against the
                             listed options and dropped if it is not one of them

Nothing here invents a figure: the plan names columns, never values.
"""
from __future__ import annotations

import json
import re

TARGET = re.compile(r"额度|目标|预算|计划|指标|quota|target|budget|plan", re.I)
FORECAST = re.compile(r"预测|预估|forecast|predict|estimate", re.I)
MONEY = re.compile(r"金额|收入|成本|费用|万元|元|￥|\$|revenue|cost|amount|price|sales", re.I)
RATIO = re.compile(r"率|占比|比例|%|ratio|rate|share|pct", re.I)
TIME = re.compile(r"月份|日期|年月|周|季度|年份|会计期|账期|期间|month|date|week|quarter|year|period", re.I)
ATTR = re.compile(r"职级|级别|等级|层级|grade|level|序号|S/N|比例|率", re.I)
ID = re.compile(r"(^|_|\s)(id|code|s/n)$|编号|工号|单号|编码|凭证|Employee ID", re.I)
STOCK = re.compile(r"余额|库存|在岗|人数|headcount|balance|stock|inventory", re.I)

OUTPUTS = ["dashboard", "excel", "ppt", "word"]
OUT_ZH = {"dashboard": "在线仪表盘", "excel": "Excel(带原生图表)", "ppt": "PPT 汇报", "word": "Word 报告"}
WANT_OUT = {"excel": re.compile(r"excel|xlsx|表格|导出", re.I), "ppt": re.compile(r"ppt|幻灯|汇报|slides|deck", re.I),
            "word": re.compile(r"word|docx|报告|文档|report", re.I)}


def _unit(name: str) -> str:
    m = re.search(r"[_（(]\s*([^_（()）]+?)\s*[)）]?$", name)
    return m.group(1) if m and len(m.group(1)) <= 4 else ""


def _label(name: str) -> str:
    return re.sub(r"[_（(].*$", "", name) or name


def profile(sets: list[dict]) -> dict:
    tables = []
    for ds in sets:
        rows = ds.get("rows") or []
        if not rows:
            continue
        cols = []
        for c in ds.get("columns") or [{"key": k} for k in rows[0]]:
            k = c["key"]
            vals = [r.get(k) for r in rows if r.get(k) not in (None, "")]
            typ = c.get("type") or ("number" if vals and all(isinstance(v, (int, float)) for v in vals) else "text")
            distinct = c.get("distinct") or len({str(v) for v in vals})
            if ID.search(k):
                role = "id"
            elif typ == "number" and ATTR.search(k) and not RATIO.search(k.replace("比例", "")):
                role = "attribute"
            elif typ == "date" or (TIME.search(k) and (typ != "number" or all(
                    isinstance(v, (int, float)) and 190001 <= v <= 210012 for v in vals[:200]))):
                role = "time"
            elif typ == "number":
                role = ("target" if TARGET.search(k) else "forecast" if FORECAST.search(k) else
                        "ratio" if RATIO.search(k) else "money" if MONEY.search(k) else "measure")
            elif ID.search(k) or (distinct > 0.9 * len(rows) and len(rows) > 20):
                role = "id"
            else:
                role = "dimension" if distinct <= max(30, len(rows) // 3) else "text"
            cols.append({"key": k, "label": _label(k), "unit": c.get("unit") or _unit(k), "type": typ, "role": role,
                         "distinct": distinct, "stock": bool(STOCK.search(k)),
                         "values": sorted({str(v) for v in vals})[:12] if role in ("dimension", "time") else []})
        tables.append({"name": ds["name"], "label": ds.get("label", ds["name"]), "rows": len(rows), "columns": cols})
    joins = []
    full = {ds["name"]: ds for ds in sets}
    for i, a in enumerate(tables):
        for b in tables[i + 1:]:
            keys, pairs = [], []
            for c in a["columns"]:
                if c["role"] not in ("time", "dimension"):
                    continue
                va = _vals(full[a["name"]], c["key"])
                for d in b["columns"]:
                    if d["role"] not in ("time", "dimension"):
                        continue
                    vb = _vals(full[b["name"]], d["key"])
                    small = min(len(va), len(vb))
                    if small >= 2 and len(va & vb) >= 0.6 * small:
                        pairs.append([c["key"], d["key"]])
                        if c["key"] == d["key"]:
                            keys.append(c["key"])
            if pairs:          # same values under different names count too (需求系统部 = 系统部)
                joins.append({"left": a["name"], "right": b["name"], "on": keys, "pairs": pairs})
    return {"tables": tables, "joins": joins}


def _vals(ds: dict, key: str) -> set[str]:
    return {str(r.get(key)).strip() for r in ds.get("rows") or [] if r.get(key) not in (None, "")}


KINDS = [("tracker", re.compile(r"跟踪|跟进|提醒|到期|待办|状态|审批|tracker|todo|工单", re.I)),
         ("crm", re.compile(r"客户|供应商|联系人|沟通|拜访|商机|crm|vendor|supplier", re.I)),
         ("handbook", re.compile(r"手册|规范|制度|标准|指南|handbook|guide", re.I)),
         ("quiz", re.compile(r"测验|考试|题|quiz|exam", re.I)),
         ("research", re.compile(r"调研|研究|文献|research", re.I))]
KIND_ZH = {"insights": "数据看板", "tracker": "跟踪工具", "crm": "客户/供应商管理", "handbook": "手册", "quiz": "测验", "research": "调研整理"}
NOT = re.compile(r"(?:不看|不含|不要|除了|排除|去掉)\s*([\w\u4e00-\u9fff]{1,8})")


def _cols(prof: dict, *roles) -> list[dict]:
    return [dict(c, table=t["name"]) for t in prof["tables"] for c in t["columns"] if c["role"] in roles]


def guess(prompt: str, sets: list[dict]) -> dict:
    """The rules' best reading of the request. Every choice says why, so the user can correct it."""
    prof = profile(sets)
    p = prompt or ""
    measures = _cols(prof, "measure", "money")
    targets = _cols(prof, "target")
    forecasts = _cols(prof, "forecast")
    dims, seen = [], set()
    for d in _cols(prof, "dimension"):
        if d["key"] not in seen:
            seen.add(d["key"])
            dims.append(d)
    times = _cols(prof, "time")
    why = []

    def mentioned(c):
        lab = c["label"]
        return lab in p or c["key"] in p or (len(lab) >= 3 and lab[-3:] in p)

    full = {ds["name"]: ds for ds in sets}
    label_of = {t["name"]: t["label"] for t in prof["tables"]}
    rows_of = {t["name"]: t["rows"] for t in prof["tables"]}

    def table_rank(c):
        lab = label_of.get(c["table"], "")
        return (("最新" not in lab) - ("全部" in lab or " new" in lab or "old" in lab.lower()) * -1,)
    measures.sort(key=lambda c: (not mentioned(c), "全部" in label_of.get(c["table"], "") or "new" in label_of.get(c["table"], ""),
                                 "最新" not in label_of.get(c["table"], ""), c["role"] == "money", -rows_of.get(c["table"], 0)))
    primary = measures[0] if measures else None
    # filters: values of the main table's text columns the request names (呼唤), and the ones it rules out (不看自有)
    filters = []
    if primary:
        ds = full[primary["table"]]
        outs = {m.group(1) for m in NOT.finditer(p)}
        for c in ds["columns"]:
            if c.get("type") == "number":
                continue
            vals = _vals(ds, c["key"])
            if len(vals) > 40:
                continue
            def core(v):
                c0 = re.split(r"[-_/（(]", v)[0].replace("资源", "")
                return c0 if len(c0) >= 2 else v
            inc = sorted(v for v in vals if len(v) >= 2 and (v in p or core(v) in p) and not any(core(v) in o for o in outs))
            exc = sorted(v for v in vals if any(v and (v == o or v in o or core(v) in o) for o in outs))
            if inc and len(inc) < len(vals):
                filters.append({"table": primary["table"], "key": c["key"], "op": "in", "values": inc})
            if exc:
                filters.append({"table": primary["table"], "key": c["key"], "op": "not in", "values": exc})
    kind = next((k for k, rx in KINDS if rx.search(p)), "insights")
    if primary:
        why.append(f"主要指标取「{primary['label']}」" + ("(你提到了它)" if mentioned(primary) else "(第一个可相加的数)"))
    # compare against a target/forecast with the same unit word, in a table that joins
    def same_unit(c):
        return primary and (c["unit"] == primary["unit"] or c["label"].endswith(primary["label"]) or primary["label"] in c["key"])
    target = next((c for c in targets if same_unit(c)), targets[0] if targets else None)
    forecast = next((c for c in forecasts if same_unit(c)), forecasts[0] if forecasts else None)
    if target:
        why.append(f"对比「{target['label']}」, 看执行率和超出多少")
    join = next((j for j in prof["joins"] if primary and target and {j["left"], j["right"]} == {primary["table"], target["table"]}), None)
    grain = None
    if target and primary:
        tcols = {c["key"]: c for t in prof["tables"] if t["name"] == target["table"] for c in t["columns"]}
        if not any(c["role"] == "time" for c in tcols.values()) and any(re.search(r"年度|年份|year", k, re.I) for k in tcols):
            grain = next(k for k in tcols if re.search(r"年度|年份|year", k, re.I))
            why.append(f"「{target['label']}」是按年给的: 用全年{primary['label']}(实际加预测)对比")
    for f in filters:
        why.append(f"只看 {f['key']} {'是' if f['op'] == 'in' else '不是'} {'、'.join(f['values'])}")
    dims.sort(key=lambda c: (not mentioned(c), c["table"] != (primary or {}).get("table"), c["distinct"]))
    pair_keys = {a for a, _b in (join or {}).get("pairs", [])} | {b for _a, b in (join or {}).get("pairs", [])}
    all_dims = sorted([d for d in _cols(prof, "dimension") if d["distinct"] >= 2],
                      key=lambda c: (not mentioned(c), not 3 <= c["distinct"] <= 30, c["distinct"]))
    main_dim = next((d for d in all_dims if join and primary and d["table"] == primary["table"] and d["key"] in pair_keys),
                    next((d for d in all_dims if primary and d["table"] == primary["table"]), dims[0] if dims else None))
    time = next((t for t in times if primary and t["table"] == primary["table"]), times[0] if times else None)
    if main_dim:
        why.append(f"按「{main_dim['label']}」拆开排名")
    if time:
        why.append(f"按「{time['label']}」看趋势, 最新一期为 {max(time['values']) if time['values'] else '?'}")
    outputs = ["dashboard"] + [k for k, rx in WANT_OUT.items() if rx.search(p)]
    if len(outputs) == 1:
        outputs += ["excel"]
        why.append("没说要导出什么: 默认仪表盘加 Excel")
    goal = p.strip() or (f"看{primary['label']}" + (f"相对{target['label']}的执行" if target else "") +
                         (f", 按{main_dim['label']}" if main_dim else "") if primary else "整理这些表")
    views = []
    if primary:
        views.append({"view": "kpi", "measures": [x for x in (primary, target, forecast) if x]})
        if time:
            views.append({"view": "trend", "x": time["key"], "series": [x["key"] for x in (primary, target, forecast) if x]})
        if main_dim:
            views.append({"view": "rank", "by": main_dim["key"], "measure": primary["key"], "against": target["key"] if target else None})
        mix = next((d for d in dims if d["table"] == primary["table"] and d["key"] != (main_dim or {}).get("key")
                    and d["distinct"] <= 6), None)
        if mix:
            views.append({"view": "mix", "by": mix["key"], "measure": primary["key"], "over": time["key"] if time else None})
        views.append({"view": "table", "by": [x["key"] for x in (time, main_dim) if x], "measure": primary["key"],
                      "against": target["key"] if target else None})
    entity = None
    if kind != "insights":
        stop = {"一个", "工具", "管理", "跟踪", "提醒", "可以", "能够", "做一", "个跟", "记录", "看板"}
        grams = {p[i:i + 2] for i in range(len(p) - 1) if re.fullmatch(r"[\u4e00-\u9fff]{2}", p[i:i + 2])} - stop
        best = (0, None)
        for t in prof["tables"]:
            for c in t["columns"]:
                key = c["key"]
                hit = sum(1 for g in grams if g in key) * 2 + sum(1 for g in grams if any(g in str(v) for v in c.get("values") or []))
                lab = t["label"]
                hit += 1.0 * ("最新" in lab) - 3.0 * ("全部" in lab or " new" in lab)
                if hit > best[0]:
                    best = (hit, {"table": t["name"], "key": c["key"], "label": t["label"]})
        entity = best[1]
        if entity:
            why.append(f"每行一条「{entity['label']}」, 重点列「{entity['key']}」")
    if not primary and kind == "insights":
        kind = "tracker" if dims else "handbook"
    if kind != "insights":
        why = [w for w in why if w.startswith(("每行", "只看"))]
    why.insert(0, f"做成{KIND_ZH.get(kind, kind)}")
    return {"goal": goal, "kind": kind, "profile": prof, "filters": filters, "target_grain": grain, "entity": entity,
            "primary": _ref(primary), "target": _ref(target), "forecast": _ref(forecast),
            "by": _ref(main_dim), "time": _ref(time), "join": join,
            "dims": [_ref(d) for d in _dims_for(primary, all_dims, join)][:8], "measures": [_ref(m) for m in measures][:6],
            "views": views, "outputs": outputs, "why": why, "confirmed": False}


def _dims_for(primary, all_dims, join) -> list[dict]:
    """Breakdowns the main table can do: its own text columns first (needed for SQL and SUMIFS), then other
    tables' columns that join to it, each name once."""
    pt = (primary or {}).get("table")
    own = [d for d in all_dims if d["table"] == pt]
    rest = [d for d in all_dims if d["table"] != pt]
    out, seen = [], set()
    for d in own + rest:
        if d["key"] not in seen:
            seen.add(d["key"])
            out.append(d)
    return out


def _ref(c: dict | None) -> dict | None:
    return None if not c else {"table": c["table"], "key": c["key"], "label": c["label"], "unit": c.get("unit", ""),
                               "role": c["role"], "stock": c.get("stock", False)}


def questions(plan: dict) -> list[dict]:
    """2 to 4 questions; options are the data's own columns; the rules' pick is first."""
    qs = []
    if plan.get("kind", "insights") != "insights":
        tabs = [t for t in plan["profile"]["tables"]]
        e = plan.get("entity") or {}
        tabs.sort(key=lambda t: t["name"] != e.get("table"))
        qs.append({"id": "table", "question": "每一行是哪张表里的记录?", "options": [t["label"] for t in tabs][:4], "multi": False, "recommended": 0})
        kinds = [plan["kind"]] + [k for k in KIND_ZH if k != plan["kind"]]
        qs.append({"id": "kind", "question": "做成哪种工具?", "options": [KIND_ZH[k] for k in kinds][:4], "multi": False, "recommended": 0})
        qs.append({"id": "outputs", "question": "要一起生成哪些文件?", "options": [OUT_ZH[o] for o in OUTPUTS],
                   "multi": True, "recommended": 0, "default": [OUT_ZH[o] for o in plan["outputs"]]})
        return qs
    ms = plan["measures"]
    if len(ms) > 1:
        qs.append({"id": "primary", "question": "最主要看哪个数?", "options": [_opt(m, plan) for m in ms][:4], "multi": False, "recommended": 0})
    cands = [x for x in (plan.get("target"), plan.get("forecast")) if x]
    if cands:
        qs.append({"id": "against", "question": f"「{(plan['primary'] or {}).get('label', '')}」和什么比?",
                   "options": [c["label"] for c in cands] + ["不比较"], "multi": False, "recommended": 0})
    if len(plan["dims"]) > 1:
        pt = (plan.get("primary") or {}).get("table")
        ds_ = sorted(plan["dims"], key=lambda d: d["table"] != pt)
        qs.append({"id": "by", "question": "按什么拆开看? (可多选)", "options": list(dict.fromkeys(d["label"] for d in ds_))[:4],
                   "multi": True, "recommended": 0})
    qs.append({"id": "outputs", "question": "要一起生成哪些文件?", "options": [OUT_ZH[o] for o in OUTPUTS],
               "multi": True, "recommended": 0, "default": [OUT_ZH[o] for o in plan["outputs"]]})
    return qs[:4]


def _opt(m: dict, plan: dict) -> str:
    """An option label; the table is named when two tables have a column of the same name."""
    same = sum(1 for x in plan["measures"] if x["label"] == m["label"]) > 1
    lab = next((t["label"] for t in plan["profile"]["tables"] if t["name"] == m["table"]), m["table"])
    return f"{m['label']}（{lab}）" if same else m["label"]


def confirm_text(plan: dict) -> str:
    pr, tg, by, tm = plan.get("primary"), plan.get("target"), plan.get("by"), plan.get("time")
    if plan.get("kind", "insights") != "insights":
        e = plan.get("entity") or {}
        s = (f"我理解你要做一个{KIND_ZH.get(plan['kind'], plan['kind'])}" + (f": 每行一条「{e.get('label')}」的记录, 围绕「{e.get('key')}」" if e else "")
             + ", 能筛选、改状态、写备注, 改动有记录可撤销。")
        s += " 依据: " + "; ".join(plan["why"]) + "。确认后再开始生成; 不对的地方直接改选项。"
        return s
    if not pr:
        return "表里没有能相加的数, 我会做一个按类别整理和筛选的表格应用。对吗?"
    s = f"我理解你要做: 看「{pr['label']}」"
    if tg:
        s += f"对比「{tg['label']}」的执行率和超出量"
    if by:
        s += f", 按「{by['label']}」排名"
    if tm:
        s += f", 按「{tm['label']}」看趋势"
    s += "。会生成: " + "、".join(OUT_ZH[o] for o in plan["outputs"]) + "。"
    s += " 依据: " + "; ".join(plan["why"]) + "。确认后再开始生成; 不对的地方直接改选项。"
    return s


def apply(plan: dict, answers: dict | None) -> dict:
    """Answers (question id -> option label or list) into the plan. Unknown labels are ignored."""
    p = json.loads(json.dumps(plan))
    a = answers or {}
    by_label = {_opt(m, plan): m for m in p["measures"]}
    if a.get("primary") in by_label:
        p["primary"] = by_label[a["primary"]]
    if "against" in a:
        if a["against"] == "不比较":
            p["target"] = None
        else:
            for c in (plan.get("target"), plan.get("forecast")):
                if c and c["label"] == a["against"]:
                    p["target"] = c
    dims = {d["label"]: d for d in p["dims"]}
    picked = [dims[x] for x in (a.get("by") if isinstance(a.get("by"), list) else [a.get("by")]) if x in dims]
    if picked:
        p["by"] = picked[0]
        p["also_by"] = picked[1:]
    outs = a.get("outputs")
    if isinstance(outs, list):
        inv = {v: k for k, v in OUT_ZH.items()}
        chosen = [inv[o] for o in outs if o in inv]
        if chosen:
            p["outputs"] = ["dashboard"] + [o for o in chosen if o != "dashboard"]
    # rebuild views on the confirmed picks
    for v in p["views"]:
        if v["view"] in ("rank", "mix", "table") and p.get("primary"):
            v["measure"] = p["primary"]["key"]
        if v["view"] in ("rank", "table"):
            v["against"] = p["target"]["key"] if p.get("target") else None
        if v["view"] == "rank" and p.get("by"):
            v["by"] = p["by"]["key"]
        if v["view"] == "mix" and p.get("also_by"):
            v["by"] = p["also_by"][0]["key"]
    if a.get("kind") in KIND_ZH.values():
        p["kind"] = next(k for k, v in KIND_ZH.items() if v == a["kind"])
    if a.get("table"):
        t = next((t for t in p["profile"]["tables"] if t["label"] == a["table"]), None)
        if t:
            p["entity"] = {**(p.get("entity") or {}), "table": t["name"], "label": t["label"]}
    p["confirmed"] = True
    return p


def refine(plan: dict, prompt: str, ask) -> tuple[dict, list[str]]:
    """Let a model re-pick among the listed options (a weak model can do this). Returns (plan, notes)."""
    qs = questions(plan)
    menu = {q["id"]: q["options"] for q in qs}
    msg = ("用户的话: " + (prompt or "") + "\n"
           "下面每个问题只能从给出的选项里选。只输出一个JSON对象, 键是问题id, 值是选项原文(多选题给数组)。\n"
           + json.dumps({q["id"]: {"问题": q["question"], "选项": q["options"], "多选": q["multi"]} for q in qs}, ensure_ascii=False))
    notes = []
    try:
        raw = ask(msg)
        m = re.search(r"\{.*\}", raw or "", re.S)
        got = json.loads(m.group(0)) if m else {}
    except Exception as e:
        return plan, [f"model did not answer ({type(e).__name__}): rules kept"]
    clean = {}
    for k, v in got.items():
        if k not in menu:
            notes.append(f"ignored unknown question {k}")
            continue
        vals = v if isinstance(v, list) else [v]
        ok = [x for x in vals if x in menu[k]]
        if not ok:
            notes.append(f"{k}: '{v}' is not an option, rules kept")
            continue
        clean[k] = ok if isinstance(v, list) else ok[0]
    p = apply(plan, clean)
    p["confirmed"] = False          # a model's pick is a better guess, never the user's yes
    return p, notes
