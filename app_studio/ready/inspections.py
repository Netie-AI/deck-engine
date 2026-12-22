"""Inspections: rounds with a check list, findings with photos described, repairs to the end."""
from ._dsl import App

ABOUT = ("Inspection rounds, findings, repairs and repeat faults", "巡检、问题、整改闭环和重复缺陷")


def build(lang):
    a = App(lang, ("Inspections and repairs", "巡检与整改"), ABOUT, accent="#ca8a04", seed=29)
    L, r, c = a.L, a.r, a.c
    N, W, V, X = st = [L("Found", "已发现"), L("Being repaired", "整改中"), L("To be checked", "待复查"), L("Closed", "已关闭")]
    sv = [L("Minor", "一般"), L("Major", "较重"), L("Danger", "危险")]
    sites = [L("North hall", "北厅"), L("South hall", "南厅"), L("Workshop", "车间"), L("Roof", "屋顶")]
    top = [L("Fire safety", "消防"), L("Electrics", "电气"), L("Order", "整洁"), L("Work at height", "高处作业")]
    f = [[("Extinguisher past its date", "灭火器过期"), ("Exit blocked by boxes", "安全出口被箱子挡住")], [("Cover of the panel is open", "配电箱盖未关"), ("Damaged cable", "电缆破损")], [("Oil on the floor", "地面有油"), ("Tools left on the path", "通道上有工具")], [("Harness without a label", "安全带无标签"), ("Ladder without feet", "梯子缺脚垫")]]
    rd = [{"id": i + 1, "site": sites[i % 4], "date": a.day(-150 + i * 6), "by": a.people[i % 3], "points": 24, "fine": 24 - a.pick([0, 1, 2, 3, 4])} for i in range(26)]
    fi = []
    for x in rd:
        for _ in range(x["points"] - x["fine"]):
            k = a.pick(range(4))
            day = -150 + (x["id"] - 1) * 6
            s = X if day < -20 else a.pick([N, W, V, X])
            v = a.pick(sv, [5, 3, 1])
            fi.append({"no": f"F-{501 + len(fi)}", "round_id": x["id"], "topic": top[k], "what": L(*a.pick(f[k])), "severity": v, "owner": a.people[3 + len(fi) % 3], "found": x["date"], "due": a.day(day + {sv[0]: 14, sv[1]: 7, sv[2]: 1}[v]), "status": s, "closed": a.day(min(0, day + a.pick([1, 4, 8, 15]))) if s == X else "", "fix": ""})
    a.table("rounds", ("Rounds", "巡检"), ("round", "巡检"), {"id": c("integer", "No.", "编号"), "site": c("text", "Site", "区域", o=sites, req=1), "date": c("date", "Date", "日期", d="today", req=1), "by": c("text", "Inspector", "巡检人", d="me", req=1), "points": c("integer", "Points checked", "检查项数", req=1, min=1, d=24), "fine": c("integer", "Points that were fine", "合格项数", req=1, min=0)}, rd, key="id", sort="date", sort_dir="desc")
    a.table("findings", ("Findings", "问题"), ("finding", "问题"), {"no": c("text", "Finding", "问题编号", req=1), "round_id": c("integer", "Round", "巡检", ref="rounds", req=1), "topic": c("text", "Topic", "类别", o=top, req=1), "what": c("text", "What", "问题描述", req=1), "severity": c("text", "How serious", "严重程度", o=sv, d=sv[0], req=1), "owner": c("text", "Who repairs", "整改人", req=1), "found": c("date", "Found", "发现日期", d="today", req=1), "due": c("date", "Repair by", "整改期限", req=1, after="found"), "status": c("text", "Status", "状态", o=st, d=N, req=1), "closed": c("date", "Closed", "关闭日期", stamp={"when": "status", "in": [X]}, after="found"), "fix": c("text", "What was done", "整改情况", long=True)}, fi, key="no", title="what", sort="found", sort_dir="desc",
            print={"title": L("Repair order", "整改通知单"), "fields": ["what", "topic", "severity", "owner", "found", "due", "status", "fix"], "note": L("Sign when the repair is done:", "整改完成后签字：")})
    a.filter("site", "Site", "区域", options=sites, column="site")
    j, s = "findings f JOIN rounds r ON r.id = f.round_id", "(:site IS NULL OR r.site = :site)"
    a.q("now_", f"SELECT COUNT(*) FILTER (WHERE f.status <> '{X}') AS open_now, COUNT(*) FILTER (WHERE f.status <> '{X}' AND f.due < date('now')) AS late, COUNT(*) FILTER (WHERE f.status <> '{X}' AND f.severity = '{sv[2]}') AS danger FROM {j} WHERE {s}", "findings now", grain=[])
    a.q("pass_", f"SELECT ROUND(1.0 * TOTAL(r.fine) / NULLIF(TOTAL(r.points), 0), 3) AS pass_rate, COUNT(*) AS rounds FROM rounds r WHERE {s}", "share of points that were fine", grain=[])
    a.q("month", f"SELECT substr(r.date, 1, 7) AS month, ROUND(1.0 * TOTAL(r.fine) / NULLIF(TOTAL(r.points), 0), 3) AS pass_rate FROM rounds r WHERE {s} GROUP BY month ORDER BY month", "pass rate per month", grain=["month"])
    a.q("again", f"SELECT f.what, COUNT(*) AS times FROM {j} WHERE {s} GROUP BY f.what ORDER BY times DESC", "faults that come back", grain=["what"])
    a.q("map_", "SELECT r.site, f.topic, COUNT(*) AS findings FROM findings f JOIN rounds r ON r.id = f.round_id GROUP BY r.site, f.topic ORDER BY r.site, f.topic", "findings per site and topic", grain=["site", "topic"])
    a.q("todo", f"SELECT f.no, f.due, r.site, f.what, f.severity, f.owner, f.status FROM {j} WHERE f.status <> '{X}' AND {s} ORDER BY f.due", "repairs still to do")
    a.q("cal", f"SELECT f.no, f.due, r.site || ': ' || f.what AS title, f.severity FROM {j} WHERE f.status <> '{X}' AND {s}", "repair dates")
    M = {"pass_rate": ("Fine", "合格率"), "times": ("Times", "次数"), "findings": ("Findings", "问题数")}
    A, B = ("Watch", "总览"), ("Work", "执行")
    a.screen("home", "Overview", "总览", A, a.kpis(a.k("Points that were fine", "检查合格率", "pass_", "pass_rate", "percent"), a.k("Open findings", "未关闭问题", "now_", "open_now", good="down"), a.k("Past the repair date", "整改逾期", "now_", "late", good="down"), a.k("Dangerous and open", "未关闭的危险项", "now_", "danger", good="down")), a.w("chart", ("Pass rate per month", "每月合格率"), query="month", chart="line", x="month", y="pass_rate", format="percent", labels=M), a.w("chart", ("Faults that come back", "反复出现的问题"), query="again", chart="hbar", x="what", y="times", labels=M),
             a.w("table", ("Repair these", "待整改"), query="todo", limit=15, link={"table": "findings", "key": "no"}, columns=["due", "site", "what", "severity", "owner", "status"]))
    a.screen("where", "Where and what", "分布", A, a.w("chart", ("Findings per site and topic", "各区域各类问题"), query="map_", chart="heatmap", x="topic", y2="site", y=["findings"], labels=M, width=4))
    a.screen("round", "Do a round", "开始巡检", B, a.w("form", ("Book the round", "登记巡检"), table="rounds", width=2, submit=("Save", "保存")), a.w("form", ("Write down a finding", "登记问题"), table="findings", width=2, fields=["round_id", "topic", "what", "severity", "owner", "due"], submit=("Save", "保存")))
    a.screen("board", "Repair board", "整改看板", B, a.w("board", ("From found to closed", "从发现到关闭"), table="findings", group="status", card=["severity", "owner", "due"]))
    a.screen("dates", "Repair dates", "整改日历", B, a.w("calendar", query="cal", date="due", title_col="title", color="severity", colors={sv[0]: "c0", sv[1]: "warn", sv[2]: "bad"}, link={"table": "findings", "key": "no"}))
    a.screen("all", "All findings", "全部问题", B, a.w("records", table="findings"))
    a.screen("rounds", "All rounds", "全部巡检", B, a.w("records", table="rounds"))
    a.check("no more points are fine than were checked", "SELECT COUNT(*) = 0 AS ok FROM rounds WHERE fine > points")
    return a.done()
