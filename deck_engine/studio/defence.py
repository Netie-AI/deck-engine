"""The probation defence, written from the files with no model.

The page order follows the usual CN-EN probation review template: personal overview, probation
performance (month by month), project results on the job, strengths and weaknesses, the plan for
the next year, then the ask. Each page is filled from the tables the ontology found (a weekly
ledger, its stats sheet, a training timetable, review minutes with comments, actions, findings and
insights, award pictures). A page whose evidence is missing is left out and named in the notes, so
the panel review marks the gap instead of the deck hiding it.

Every figure is a cell or a declared transform of cells (count, sum, share) bound through the
spec's data section, or a row count or column total of an uploaded table, which the figure guard
traces. Titles quote bound figures with {{dataset.field}}. Text is copied from the cells and
shortened, never reworded.
"""
from __future__ import annotations

import base64
import io
import re
from pathlib import Path

from . import ontology as O

W = {
    "zh": {
        "title": "新员工转正答辩", "cover_sub": "Probation Performance Summary",
        "agenda": "目录 Agenda",
        "agenda_items": [("个人概述", "Personal Overview"), ("试用期工作表现", "Probation Performance"),
                         ("项目成果与贡献", "Project Achievements & Contributions (OJT)"),
                         ("下一步工作目标与计划", "Learning & Growth Plan (1 year)"),
                         ("总结与展望：成长反思", "Strengths & Weaknesses")],
        "agenda_text": "汇报 15 分钟 + 答疑 15 分钟",
        "k1": "01 个人概述 Personal Overview", "k2": "02 试用期工作表现 Probation Performance",
        "k3": "03 项目成果与贡献 OJT", "k4": "04 下一步工作目标与计划 Growth Plan",
        "k5": "05 成长反思 Strengths & Weaknesses",
        "src": "资料来源：", "sep": "；", "info": "基本信息", "field": "项目", "value": "内容",
        "f_name": "姓名", "f_team": "部门", "f_mentor": "主管 / 导师", "f_period": "记录期间",
        "records": "工作记录", "plans": "计划", "done": "已完成", "rate": "完成率", "hours": "培训学时",
        "awards": "荣誉", "u": " 项", "uh": " 学时",
        "ov_title": "{period}：{{{{led_n.n}}}}项工作记录、{{{{plans_tot.plans}}}}项计划",
        "ov_title_bare": "试用期概况", "resp": "核心职责与方向",
        "work_title": "{{{{led_n.n}}}}项工作记录中，{{{{led_stage[0].stage}}}}占{{{{led_stage[0].n}}}}项",
        "work_sub": "周报事项按阶段（项）", "by_stage": "按阶段", "applied": "做成了什么",
        "exec_title": "{{{{plans_tot.plans}}}}项计划完成{{{{plans_tot.done}}}}项（{{{{plans_tot.rate:.0f}}}}%）",
        "exec_best": "，第{{{{best.week}}}}周{{{{best.plans}}}}项全部完成",
        "exec_sub": "每周计划数与完成数（项）",
        "exec_msg": "看效果不看忙：计划完成率是答辩时最先被问到的数字",
        "month_title": "第{m}个月：{{{{led_m{m}_n.n}}}}项学习与工作成果",
        "month_kicker": "02 试用期工作表现 · 第{m}个月",
        "month_cols": ["日期", "事项", "衡量标准", "实际结果"], "results": "成果",
        "month_focus": {1: "1个月内了解：文化与价值观、规章制度、岗位技能、团队协作",
                        2: "2个月内融入：发展规划、沟通、客户关系、网络安全",
                        3: "3个月内价值链：业务目标、能力目标、三方协作与风险"},
        "train_title": "{{{{sched_days.#}}}}天培训共{{{{sched_tot.hours}}}}学时，{{{{sched_type[0].type}}}}最多（{{{{sched_type[0].hours}}}}学时）",
        "train_title_bare": "{{{{sched_days.#}}}}天培训共{{{{sched_tot.hours}}}}学时",
        "train_sub": "学时按课程类型", "train_cols": ["日期", "课程 / 环节", "学时", "我的要点"],
        "days": "培训天数", "sessions": "课程环节", "ud": " 天",
        "ojt_title": "{proj}：记录{{{{rv_n.n}}}}条评审意见，跟踪{{{{ac_n.n}}}}项待办，核出{{{{fd_n.n}}}}处材料问题",
        "ojt_title_bare": "{proj}：记录{{{{rv_n.n}}}}条评审意见",
        "ojt_role": "我的角色：{role}", "role_rec": "会议记录人、材料核对",
        "comments": "评审意见", "actions": "待办", "findings": "材料问题", "uc": " 条", "up": " 处",
        "fd_sub": "材料问题按严重度（处）", "fd_cols": ["页码", "发现", "建议"],
        "ins_title": "从评审中沉淀{{{{ins.#}}}}条可复用经验",
        "ins_cols": ["类别", "洞察", "我接下来怎么用"], "ins_take": "下一步：",
        "aw_title": "获得{n}项认可", "aw_sub": "培训与团队的认可（照片来自本人上传）",
        "sw_title": "{{{{plans_tot.refl}}}}条反思只落实{{{{plans_tot.refl_done}}}}条：执行是最需要补的短板",
        "sw_title_ok": "{{{{plans_tot.refl}}}}条反思落实{{{{plans_tot.refl_done}}}}条",
        "sw_title_bare": "优势与不足",
        "strength": "优势 Strengths", "weakness": "不足 Weaknesses", "refl": "反思", "refl_done": "已落实",
        "plan_title": "{{{{plans_open.#}}}}项计划在推进：目标、衡量标准与截止",
        "plan_cols": ["计划", "衡量标准 / 截止", "状态"],
        "ask_title": "请评审组确认下一阶段的三项目标",
        "ask_sub": "目标与衡量标准来自本人周报中的计划",
        "missing": "缺少证据：{what}",
    },
    "en": {
        "title": "Probation performance review", "cover_sub": "",
        "agenda": "Agenda",
        "agenda_items": [("Personal overview", ""), ("Probation performance", "month by month"),
                         ("Project achievements and contributions", "on-the-job training"),
                         ("Learning and growth plan", "next 12 months"), ("Strengths and weaknesses", "")],
        "agenda_text": "15 minutes presentation, 15 minutes questions",
        "k1": "01 Personal overview", "k2": "02 Probation performance", "k3": "03 Project results (OJT)",
        "k4": "04 Growth plan", "k5": "05 Strengths and weaknesses",
        "src": "Source: ", "sep": "; ", "info": "Basic information", "field": "Item", "value": "Detail",
        "f_name": "Name", "f_team": "Department", "f_mentor": "Supervisor / mentor", "f_period": "Period",
        "records": "Work records", "plans": "Plans", "done": "Done", "rate": "Done rate", "hours": "Training hours",
        "awards": "Awards", "u": "", "uh": " h",
        "ov_title": "{period}: {{{{led_n.n}}}} work records and {{{{plans_tot.plans}}}} plans",
        "ov_title_bare": "Probation at a glance", "resp": "Core responsibilities",
        "work_title": "Of {{{{led_n.n}}}} work records, {{{{led_stage[0].n}}}} were {{{{led_stage[0].stage}}}}",
        "work_sub": "Weekly report items by stage (count)", "by_stage": "By stage", "applied": "What I built or shared",
        "exec_title": "{{{{plans_tot.done}}}} of {{{{plans_tot.plans}}}} plans done ({{{{plans_tot.rate:.0f}}}}%)",
        "exec_best": "; week {{{{best.week}}}} closed all {{{{best.plans}}}}",
        "exec_sub": "Plans set and done per week (count)",
        "exec_msg": "Effect, not effort: the done rate is the first number a panel asks for",
        "month_title": "Month {m}: {{{{led_m{m}_n.n}}}} results logged",
        "month_kicker": "02 Probation performance, month {m}",
        "month_cols": ["Date", "Item", "Measure", "Result"], "results": "Results",
        "month_focus": {1: "Month 1, understand: culture and values, rules, role skills, the team",
                        2: "Month 2, blend in: development plan, communication, customers, security",
                        3: "Month 3, value chain: business goals, capability goals, collaboration and risks"},
        "train_title": "{{{{sched_days.#}}}} training days, {{{{sched_tot.hours}}}} hours; {{{{sched_type[0].type}}}} took the most ({{{{sched_type[0].hours}}}} h)",
        "train_title_bare": "{{{{sched_days.#}}}} training days, {{{{sched_tot.hours}}}} hours",
        "train_sub": "Hours by session type", "train_cols": ["Date", "Session", "Hours", "My key points"],
        "days": "Training days", "sessions": "Sessions", "ud": "",
        "ojt_title": "{proj}: {{{{rv_n.n}}}} review comments logged, {{{{ac_n.n}}}} actions tracked, {{{{fd_n.n}}}} issues found",
        "ojt_title_bare": "{proj}: {{{{rv_n.n}}}} review comments logged",
        "ojt_role": "My role: {role}", "role_rec": "minute taker and material checker",
        "comments": "Comments", "actions": "Actions", "findings": "Issues found", "uc": "", "up": "",
        "fd_sub": "Issues found by severity (count)", "fd_cols": ["Page", "Finding", "Fix"],
        "ins_title": "{{{{ins.#}}}} lessons from the review that I now apply",
        "ins_cols": ["Area", "Insight", "How I use it"], "ins_take": "Next: ",
        "aw_title": "{n} recognitions", "aw_sub": "From training and the team (photos uploaded by the presenter)",
        "sw_title": "Only {{{{plans_tot.refl_done}}}} of {{{{plans_tot.refl}}}} reflections acted on: follow-through is the gap",
        "sw_title_ok": "{{{{plans_tot.refl_done}}}} of {{{{plans_tot.refl}}}} reflections acted on",
        "sw_title_bare": "Strengths and weaknesses",
        "strength": "Strengths", "weakness": "Weaknesses", "refl": "Reflections", "refl_done": "Acted on",
        "plan_title": "{{{{plans_open.#}}}} plans in progress, each with a measure and a date",
        "plan_cols": ["Plan", "Measure / due", "Status"],
        "ask_title": "Three goals for the panel to confirm",
        "ask_sub": "Goals and measures come from the plans in the weekly report",
        "missing": "Missing evidence: {what}",
    },
}
DONE = {"已完成", "完成", "done", "Done", "closed", "已关闭", "completed"}
HIGH = ["高", "High", "high", "严重", "Critical", "critical"]
APPLIED = re.compile(r"应用|分享|对标|apply|applied|share|shared|benchmark", re.I)


def _f(s: str) -> str:
    """The templates double their braces for str.format; a template that is not formatted is undoubled here."""
    return s.replace("{{{{", "{{").replace("}}}}", "}}")


def _cut(v, n: int) -> str:
    s = O._clean(v)
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def _has(ds: dict | None, *keys: str) -> bool:
    return bool(ds) and all(any(c["key"] == k for c in ds["columns"]) for k in keys)


def _first(tables: dict, role: str, need: tuple = (), prefer=None) -> dict | None:
    cands = [ds for ds in tables.get(role, []) if _has(ds, *need)]
    if prefer:
        cands.sort(key=prefer, reverse=True)
    return cands[0] if cands else None


def _rows(ds: dict | None) -> list[dict]:
    return (ds or {}).get("rows") or []


def _num(v) -> float:
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def _show(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else f"{x:g}"


def _photo(path: str, w: int = 720) -> str | None:
    try:
        from PIL import Image
        im = Image.open(path).convert("RGB")
        im.thumbnail((w, w))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=80)
        return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
    except Exception:
        return None


def build(dz: dict, opts: dict) -> tuple[dict, list[str]]:
    lang = opts.get("lang") if opts.get("lang") in W else dz.get("lang", "en")
    w = W[lang]
    T, P = dz["tables"], dz["person"]
    notes: list[str] = []
    data: dict = {}
    slides: list[dict] = []

    def src(*ds) -> str:
        return w["src"] + w["sep"].join(dict.fromkeys(str(d.get("file") or d["label"]) for d in ds if d))

    led = _first(T, "ledger", prefer=lambda d: len(d["rows"]))
    st = _first(T, "stats", ("plans", "plans_done"))
    sch = _first(T, "schedule", ("hours",), prefer=lambda d: (_has(d, "type"), len(d["rows"])))
    rv = _first(T, "review")
    ac = _first(T, "actions", prefer=lambda d: (d.get("file") == (rv or {}).get("file"), len(d["rows"])))
    fd = _first(T, "findings", ("severity",))
    ins = _first(T, "insights", ("content", "use"), prefer=lambda d: (d.get("file") == (rv or {}).get("file"), len(d["rows"])))
    period = (f"{P['start']} 至 {P['end']}" if lang == "zh" else f"{P['start']} to {P['end']}") if P.get("start") else ""
    name = P.get("name") or ""
    mentors = ("、" if lang == "zh" else ", ").join(P.get("mentors") or [])
    awards = dz.get("awards") or []

    # ---- datasets: declared transforms of the uploads
    if led:
        data["led_n"] = {"from": "upload", "upload": led["name"], "agg": {"n": "count"}}
        if _has(led, "stage"):
            data["led_stage"] = {"from": "upload", "upload": led["name"], "filter": {"stage": {"ne": ""}},
                                 "group_by": "stage", "agg": {"n": "count"}, "sort": "-n"}
    has_refl = _has(st, "reflections", "reflections_done")
    if st:
        agg = {"plans": "sum:plans", "done": "sum:plans_done"}
        if has_refl:
            agg.update(refl="sum:reflections", refl_done="sum:reflections_done")
        data["plans_tot"] = {"from": "upload", "upload": st["name"], "agg": agg, "derive_after": {"rate": "pct:done:plans"}}
        data["plans_wk"] = {"from": "upload", "upload": st["name"], "select": ["week", "plans", "plans_done"], "sort": "week"}
        if any(_num(r.get("plans")) > 0 and r.get("plans_done") == r.get("plans") for r in _rows(st)):
            data["best"] = {"from": "upload", "upload": st["name"], "filter": {"plans": {"gt": 0}},
                            "derive": {"gap": "sub:plans:plans_done"}, "sort": ["gap", "-week"], "top": 1}
    if sch:
        data["sched_tot"] = {"from": "upload", "upload": sch["name"], "agg": {"hours": "sum:hours", "n": "count"}}
        day = "date" if _has(sch, "date") else "day"
        data["sched_days"] = {"from": "upload", "upload": sch["name"], "filter": {day: {"ne": ""}},
                              "group_by": day, "agg": {"hours": "sum:hours"}}
        if _has(sch, "type"):
            data["sched_type"] = {"from": "upload", "upload": sch["name"], "filter": {"type": {"ne": ""}, "hours": {"gt": 0}},
                                  "group_by": "type", "agg": {"hours": "sum:hours"}, "sort": "-hours"}
    if rv:
        data["rv_n"] = {"from": "upload", "upload": rv["name"], "agg": {"n": "count"}}
    if ac:
        data["ac_n"] = {"from": "upload", "upload": ac["name"], "agg": {"n": "count"}}
    if fd:
        data["fd_n"] = {"from": "upload", "upload": fd["name"], "agg": {"n": "count"}}
        data["fd_sev"] = {"from": "upload", "upload": fd["name"], "filter": {"severity": {"ne": ""}},
                          "group_by": "severity", "agg": {"n": "count"}, "sort": "-n"}
    if ins:
        data["ins"] = {"from": "upload", "upload": ins["name"]}
    open_plans = []
    if _has(led, "type"):
        words = sorted({str(r.get("type")) for r in _rows(led) if str(r.get("type")) in ("计划", "plan", "Plan")})
        # open = a status the file gives that is not a done word; the table and the bound count take the same rows
        live = sorted({r.get("status") for r in _rows(led) if str(r.get("type")) in words
                       and isinstance(r.get("status"), str) and r["status"].strip() and r["status"] not in DONE})
        open_plans = [r for r in _rows(led) if str(r.get("type")) in words and r.get("status") in live]
        if open_plans:
            data["plans_open"] = {"from": "upload", "upload": led["name"], "filter": {"type": words, "status": live}}

    # ---- cover and agenda
    meta = [{"value": v, "label": lab} for v, lab in ((name, w["f_name"]), (P.get("team"), w["f_team"]),
                                                     (mentors, w["f_mentor"]), (period, w["f_period"])) if v]
    slides.append({"layout": "cover", "kicker": "Probation Performance Review" if lang == "zh" else "",
                   "title": w["title"], "subtitle": w["cover_sub"], "meta": meta[:3]})
    slides.append({"layout": "agenda", "title": w["agenda"],
                   "items": [{"title": a, "text": b} for a, b in w["agenda_items"]], "subtitle": w["agenda_text"]})

    # ---- 01 personal overview: who, one KPI strip, core responsibilities from the log
    info = [{"k": k, "v": v} for k, v in ((w["f_name"], name), (w["f_team"], P.get("team")), (w["f_mentor"], mentors),
                                           (w["f_period"], period)) if v]
    kp = []
    if led:
        kp.append({"label": w["records"], "value": str(len(_rows(led))), "unit": w["u"]})
    if st:
        kp += [{"label": w["plans"], "value": _show(sum(_num(r.get("plans")) for r in _rows(st))), "unit": w["u"]},
               {"label": w["done"], "value": _show(sum(_num(r.get("plans_done")) for r in _rows(st))), "unit": w["u"]}]
    if sch:
        kp.append({"label": w["hours"], "value": _show(sum(_num(r.get("hours")) for r in _rows(sch))), "unit": w["uh"]})
    if awards:
        kp.append({"label": w["awards"], "value": str(len(awards)), "unit": w["u"]})
    resp = []
    for r in _rows(led):
        text = f"{r.get('item') or ''} {r.get('content') or ''}"
        if r.get("item") and re.search(r"方向|职责|培养|承诺|目标|responsib|focus|role", text, re.I):
            resp.append({"title": _cut(r.get("item"), 22), "text": _cut(r.get("content"), 64)})
    b = []
    if kp:
        b.append({"type": "kpis", "style": "card", "items": kp[:5]})
    if info:
        b.append({"type": "table", "title": w["info"], "col": 0, "col_weight": 0.9,
                  "columns": [{"key": "k", "label": w["field"], "width": 0.3}, {"key": "v", "label": w["value"], "width": 0.7}], "rows": info})
    if resp:
        b.append({"type": "bullets", "title": w["resp"], "col": 1, "items": resp[:3]})
    title = w["ov_title"].format(period=period) if (led and st and period) else w["ov_title_bare"]
    slides.append({"layout": "panels", "kicker": w["k1"], "title": title, "source": src(led, st, sch), "blocks": b})

    # ---- 02 probation performance: what I did, how much of the plan got done, month by month, training
    if led and "led_stage" in data:
        applied = [r for r in _rows(led) if APPLIED.search(str(r.get("stage") or "")) and r.get("item")]
        b = [{"type": "kpis", "data": "led_n", "style": "card", "items": [{"label": w["records"], "field": "n", "unit": w["u"]}]},
             {"type": "chart", "chart": "hbar", "data": "led_stage", "x": "stage", "y": "n", "title": w["by_stage"],
              "decimals": 0, "highlight": [0], "col": 0}]
        if applied:
            b.append({"type": "bullets", "title": w["applied"], "col": 1,
                      "items": [{"title": _cut(r.get("item"), 20), "text": _cut(r.get("result") or r.get("measure"), 40)}
                                for r in applied[:4]]})
        slides.append({"layout": "panels", "kicker": w["k2"], "title": _f(w["work_title"]), "subtitle": w["work_sub"],
                       "source": src(led), "blocks": b})
    if st:
        title = _f(w["exec_title"]) + (_f(w["exec_best"]) if "best" in data else "")
        slides.append({"layout": "panels", "kicker": w["k2"], "title": title, "subtitle": w["exec_sub"], "message": w["exec_msg"],
                       "source": src(st), "blocks": [
                           {"type": "kpis", "data": "plans_tot", "style": "card",
                            "items": [{"label": w["plans"], "field": "plans", "unit": w["u"]},
                                      {"label": w["done"], "field": "done", "unit": w["u"]},
                                      {"label": w["rate"], "field": "rate", "format": ".0f", "unit": "%"}]},
                           {"type": "chart", "chart": "column", "data": "plans_wk", "x": "week", "y": ["plans", "plans_done"],
                            "names": {"plans": w["plans"], "plans_done": w["done"]}, "decimals": 0, "legend": True}]})
    else:
        notes.append(w["missing"].format(what="plan completion by week (a stats sheet: week, plans, plans done)"))

    if _has(led, "week"):
        weeks = {int(r["week"]) for r in _rows(led) if isinstance(r.get("week"), (int, float))}
        word = next((t for t in ("总结", "summary", "Summary") if any(r.get("type") == t for r in _rows(led))), None)
        for m in range(1, 4):
            lo, hi = 4 * m - 3, 4 * m
            got = [r for r in _rows(led) if isinstance(r.get("week"), (int, float)) and lo <= r["week"] <= hi
                   and (word is None or r.get("type") == word)]
            if not got or not any(lo <= x <= hi for x in weeks):
                continue
            flt = {"week": {"gte": lo, "lte": hi}, **({"type": word} if word else {})}
            data[f"led_m{m}_n"] = {"from": "upload", "upload": led["name"], "filter": flt, "agg": {"n": "count"}}
            c = w["month_cols"]
            rows = [{"d": _cut(r.get("date"), 10), "i": _cut(r.get("item"), 18), "m": _cut(r.get("measure"), 18),
                     "r": _cut(r.get("result"), 24)} for r in got[:7]]
            slides.append({"layout": "panels", "kicker": w["month_kicker"].format(m=m),
                           "title": _f(w["month_title"]).replace("{m}", str(m)), "message": w["month_focus"][m],
                           "source": src(led), "blocks": [
                               {"type": "kpis", "data": f"led_m{m}_n", "style": "rule",
                                "items": [{"label": w["results"], "field": "n", "unit": w["u"]}]},
                               {"type": "table", "style": "zebra", "rows": rows,
                                "columns": [{"key": "d", "label": c[0], "width": 0.14}, {"key": "i", "label": c[1], "width": 0.28},
                                            {"key": "m", "label": c[2], "width": 0.24}, {"key": "r", "label": c[3], "width": 0.34}]}]})

    if sch:
        hours = [r for r in _rows(sch) if _num(r.get("hours")) > 0]
        b = [{"type": "kpis", "style": "card", "items": [
            {"label": w["days"], "value": str(len({str(r.get('date') or r.get('day')) for r in _rows(sch) if r.get('date') or r.get('day')})), "unit": w["ud"]},
            {"label": w["hours"], "value": _show(sum(_num(r.get("hours")) for r in _rows(sch))), "unit": w["uh"]},
            {"label": w["sessions"], "value": str(len(_rows(sch))), "unit": w["u"]}]}]
        if "sched_type" in data:
            b.append({"type": "chart", "chart": "hbar", "data": "sched_type", "x": "type", "y": "hours", "title": w["train_sub"],
                      "highlight": [0], "col": 0})
        top = sorted(hours, key=lambda r: -r["hours"])[:5]
        if top:
            c = w["train_cols"]
            b.append({"type": "table", "col": 1, "rows": [{"d": _cut(r.get("date"), 10), "i": _cut(r.get("item"), 18), "h": r["hours"],
                                                           "p": _cut(r.get("points") or r.get("measure") or r.get("use"), 22)} for r in top],
                      "columns": [{"key": "d", "label": c[0], "width": 0.24}, {"key": "i", "label": c[1], "width": 0.3},
                                  {"key": "h", "label": c[2], "format": "num", "width": 0.1}, {"key": "p", "label": c[3], "width": 0.36}]})
        title = _f(w["train_title"] if "sched_type" in data else w["train_title_bare"])
        slides.append({"layout": "panels", "kicker": w["k2"], "title": title, "source": src(sch), "blocks": b})

    # ---- 03 project results on the job
    if rv:
        proj = (dz["kv"].get("meeting") or [""])[0] or str(rv.get("file") or "").rsplit(".", 1)[0]
        proj = re.sub(r"\s*(服务交付\s*)?(DTRb\s*)?(评审|review).*$", "", proj, flags=re.I).strip() or proj
        rec = " ".join(dz["kv"].get("recorder") or [])
        mine = name and any(part and len(part) >= 2 and part in rec for part in name.split())
        kp = [{"label": w["comments"], "value": str(len(_rows(rv))), "unit": w["uc"]}]
        if ac:
            kp.append({"label": w["actions"], "value": str(len(_rows(ac))), "unit": w["u"]})
        if fd:
            kp.append({"label": w["findings"], "value": str(len(_rows(fd))), "unit": w["up"]})
        b = [{"type": "kpis", "style": "card", "items": kp}]
        if fd:
            b.append({"type": "chart", "chart": "column", "data": "fd_sev", "x": "severity", "y": "n", "title": w["fd_sub"],
                      "decimals": 0, "col": 0, "col_weight": 0.8})
            hi = [r for r in _rows(fd) if str(r.get("severity")) in HIGH] or _rows(fd)
            c = w["fd_cols"]
            b.append({"type": "table", "col": 1, "rows": [{"p": _cut(r.get("page"), 8), "f": _cut(r.get("content"), 30),
                                                           "s": _cut(r.get("suggestion"), 24)} for r in hi[:4]],
                      "columns": [{"key": "p", "label": c[0], "width": 0.15}, {"key": "f", "label": c[1], "width": 0.47},
                                  {"key": "s", "label": c[2], "width": 0.38}]})
        title = (_f(w["ojt_title"]) if (ac and fd) else _f(w["ojt_title_bare"])).replace("{proj}", _cut(proj, 20))
        s = {"layout": "panels", "kicker": w["k3"], "title": title, "source": src(rv, ac, fd), "blocks": b}
        if mine:
            s["message"] = w["ojt_role"].format(role=w["role_rec"])
        slides.append(s)
    else:
        notes.append(w["missing"].format(what="a project or on-the-job record (review minutes, actions, findings)"))
    if ins:
        c = w["ins_cols"]
        rows = [{"t": _cut(r.get("type"), 6), "c": _cut(r.get("content"), 34), "u": _cut(r.get("use"), 32)} for r in _rows(ins)[:6]]
        b = [{"type": "table", "rows": rows, "style": "zebra",
              "columns": [{"key": "t", "label": c[0], "width": 0.1}, {"key": "c", "label": c[1], "width": 0.46}, {"key": "u", "label": c[2], "width": 0.44}]}]
        first = next((r for r in _rows(ins) if r.get("use")), None)
        if first:
            b.append({"type": "callout", "label": w["ins_take"].rstrip("：: "), "text": _cut(first.get("use"), 60)})
        slides.append({"layout": "auto", "kicker": w["k3"], "title": _f(w["ins_title"]), "source": src(ins), "blocks": b})
    if awards:
        b = []
        for a in awards[:3]:
            img = next((_photo(p) for p in a.get("images") or [] if Path(p).is_file()), None)
            if img:
                b.append({"type": "image", "src": img, "licence": "uploaded by the presenter", "caption": _cut(a["title"], 24)})
        lines = [x for x, f in dz["lines"].get("wins", []) if O.AWARD.search(x)][:3]
        if lines:
            b.append({"type": "bullets", "items": [_cut(x, 60) for x in lines]})
        if b:
            slides.append({"layout": "auto", "kicker": w["k3"], "title": w["aw_title"].format(n=len(awards)),
                           "subtitle": w["aw_sub"], "blocks": b})

    # ---- 05 strengths and weaknesses: the person's own reflections, honestly counted
    wins = [r for r in _rows(led) if str(r.get("type")) in ("总结", "summary") and str(r.get("status") or "") in DONE
            and APPLIED.search(str(r.get("stage") or ""))] or \
           [r for r in _rows(led) if APPLIED.search(str(r.get("stage") or "")) and r.get("result")]
    refl = [r for r in _rows(led) if str(r.get("type")) in ("反思", "reflection", "Reflection")]
    open_refl = [r for r in refl if str(r.get("status") or "") not in DONE] or refl
    strengths = [{"title": _cut(r.get("item"), 20), "text": _cut(r.get("result") or r.get("measure"), 44)} for r in wins[:3]] or \
                [_cut(x, 56) for x, _ in dz["lines"].get("wins", []) if not O.AWARD.search(x)][:3]
    weaknesses = [{"title": _cut(r.get("item"), 20), "text": _cut(r.get("measure") or r.get("content"), 44)} for r in open_refl[:3]] or \
                 [_cut(x, 56) for x, _ in dz["lines"].get("gaps", [])][:3]
    if strengths or weaknesses:
        b = []
        if has_refl:
            b.append({"type": "kpis", "data": "plans_tot", "style": "card",
                      "items": [{"label": w["refl"], "field": "refl", "unit": w["uc"]},
                                {"label": w["refl_done"], "field": "refl_done", "unit": w["uc"]}]})
            r_all = sum(_num(r.get("reflections")) for r in _rows(st))
            r_done = sum(_num(r.get("reflections_done")) for r in _rows(st))
            title = _f(w["sw_title"] if r_all and r_done / r_all < 0.5 else w["sw_title_ok"])
        else:
            title = w["sw_title_bare"]
        if strengths:
            b.append({"type": "bullets", "title": w["strength"], "col": 0, "items": strengths, "style": "check"})
        if weaknesses:
            b.append({"type": "bullets", "title": w["weakness"], "col": 1, "items": weaknesses})
        slides.append({"layout": "panels", "kicker": w["k5"], "title": title, "source": src(led, st), "blocks": b})
    else:
        notes.append(w["missing"].format(what="reflections, strengths or gaps"))

    # ---- 04 the plan and the ask
    if open_plans:
        c = w["plan_cols"]
        slides.append({"layout": "auto", "kicker": w["k4"], "title": _f(w["plan_title"]), "source": src(led), "blocks": [
            {"type": "table", "style": "zebra", "rows": [{"i": _cut(r.get("item"), 24), "m": _cut(r.get("measure"), 36),
                                                         "s": _cut(r.get("status"), 8)} for r in open_plans[:7]],
             "columns": [{"key": "i", "label": c[0], "width": 0.34}, {"key": "m", "label": c[1], "width": 0.54}, {"key": "s", "label": c[2], "width": 0.12}]}]})
        slides.append({"layout": "closing", "kicker": w["k4"], "title": w["ask_title"], "subtitle": w["ask_sub"],
                       "items": [{"title": _cut(r.get("item"), 26), "text": _cut(r.get("measure") or r.get("content"), 60)}
                                 for r in open_plans[:3]]})
    else:
        notes.append(w["missing"].format(what="next-stage plans with measures"))
    spec = {"kind": "deck", "meta": {"title": w["title"] + (f" {name}" if name else ""), "lang": lang, "cover_photo": True,
                                     "source": src(*[d for d in (led, st, sch, rv) if d])},
            "style": {"pack": opts.get("pack") or "huawei-review", "density": opts.get("density") or "dense"},
            "data": data, "slides": slides}
    return spec, notes


def fits(dz: dict) -> bool:
    """Enough here for a defence written from the files: a work log or stats, and one more kind of record."""
    T = dz["tables"]
    return sum(1 for k in ("ledger", "stats", "schedule", "review", "insights") if T.get(k)) >= 2
