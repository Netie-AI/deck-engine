"""Projects: tasks on a board, milestones on a calendar, hours, money and risks."""
from ._dsl import App

ABOUT = ("Tasks, milestones, hours, budget and risks of every project", "所有项目的任务、里程碑、工时、预算和风险")


def build(lang):
    a = App(lang, ("Projects", "项目管理"), ABOUT, accent="#2563eb", seed=9)
    L, r, c = a.L, a.r, a.c
    PLAN, RUN, END = ps = [L("Planned", "筹备"), L("Running", "进行中"), L("Finished", "已结束")]
    T1, T2, T3, DONE = ts = [L("To do", "待办"), L("Doing", "进行中"), L("Review", "待检查"), L("Done", "完成")]
    lev = [L("Low", "低"), L("Medium", "中"), L("High", "高")]
    OP, SH = rs = [L("Open", "未关闭"), L("Closed", "已关闭")]
    P = a.people
    names = [("Harbour data room", "港口机房"), ("Clinic network", "诊所网络"), ("Hotel wireless", "酒店无线"), ("Mine control room", "矿山控制室"), ("School labs", "学校实验室")]
    pj = [{"code": f"PR-{11 + i}", "name": L(*n), "client": a.firms[i], "lead": P[i], "start": a.day(s), "finish": a.day(e), "status": st, "budget": b} for i, (n, s, e, st, b) in enumerate(zip(names, [-150, -95, -60, -20, 20], [30, 45, 80, 120, 150], [RUN, RUN, RUN, RUN, PLAN], [180000, 92000, 64000, 240000, 48000]))]
    steps = [("Survey the site", "现场勘查"), ("Agree the design", "确认方案"), ("Order the parts", "下采购单"), ("Prepare power", "准备配电"), ("Install", "安装"), ("Connect and label", "接线与标签"), ("Test", "测试"), ("Train the users", "培训用户"), ("Hand over", "交付")]
    tasks, ms, hours = [], [], []
    for k, p in enumerate(pj):
        s, e = [-150, -95, -60, -20, 20][k], [30, 45, 80, 120, 150][k]
        for i, t in enumerate(steps):
            due = int(s + (e - s) * (i + 1) / 9)
            st = DONE if due < -6 else a.pick([T2, T3, T1]) if due < 12 else T1
            tasks.append({"id": len(tasks) + 1, "title": L(*t), "project": p["code"], "owner": P[(k + i) % 6], "status": st, "due": a.day(due), "done_on": a.day(due - a.pick([-3, 0, 1, 2])) if st == DONE else "", "hours_planned": a.pick([8, 16, 24, 40])})
            if st in (DONE, T2, T3):
                for _ in range(2):
                    hours.append({"id": len(hours) + 1, "project": p["code"], "person": P[(k + i) % 6], "date": a.day(min(0, due - a.pick([1, 3, 6, 9]))), "hours": a.pick([4, 6, 8, 12]), "note": L(*t)})
        for t, f in ((("Design agreed", "方案确认"), .22), (("Parts on site", "设备到场"), .45), (("Hand-over", "交付"), 1)):
            d = int(s + (e - s) * f)
            ms.append({"id": len(ms) + 1, "project": p["code"], "name": L(*t), "date": a.day(d), "reached": "1" if d < -2 else "0"})
    cost = [{"id": i + 1, "project": pj[i % 4]["code"], "date": a.day(-120 + i * 6), "what": a.pick([L("Parts", "设备"), L("Subcontractor", "分包"), L("Travel", "差旅")]), "amount": a.pick([2400, 5200, 8800, 12500])} for i in range(20)]
    risks = [{"id": i + 1, "project": pj[k]["code"], "risk": L(*t), "chance": lev[x], "harm": lev[y], "plan": L(*m), "owner": P[k], "status": s} for i, (k, t, x, y, m, s) in enumerate([
        (0, ("Power is ready late", "供电晚到位"), 2, 2, ("Rent a generator for two weeks", "租发电机顶两周"), OP), (1, ("Old cabling is not on the plan", "旧线缆不在图上"), 1, 1, ("Trace it before the weekend", "周末前查线"), OP), (2, ("Guests complain of noise", "住客投诉噪音"), 1, 0, ("Drill only at midday", "只在中午打孔"), OP),
        (3, ("Permit takes longer", "许可审批更久"), 2, 1, ("Ask for a partial permit", "先申请部分许可"), OP), (0, ("Floor load unclear", "承重不清楚"), 0, 2, ("Got the engineer's letter", "已拿到结构函"), SH), (3, ("One supplier only", "只有一家供应商"), 1, 2, ("Find a second source", "找第二家"), OP)])]
    pr = c("text", "Project", "项目", ref="projects", req=1)
    a.table("projects", ("Projects", "项目"), ("project", "项目"), {"code": c("text", "Code", "编号", req=1), "name": c("text", "Project", "项目", req=1, uniq=1), "client": c("text", "Client", "客户"), "lead": c("text", "Lead", "项目经理", d="me", req=1), "start": c("date", "Start", "开始", req=1), "finish": c("date", "Finish", "结束", after="start"), "status": c("text", "Status", "状态", o=ps, d=PLAN, req=1), "budget": c("money", "Budget", "预算", min=0)}, pj, key="code", title="name", sort="code")
    a.table("tasks", ("Tasks", "任务"), ("task", "任务"), {"id": c("integer", "No.", "编号"), "title": c("text", "Task", "任务", req=1), "project": pr, "owner": c("text", "Owner", "负责人", d="me", req=1), "status": c("text", "Status", "状态", o=ts, d=T1, req=1), "due": c("date", "Due", "截止", req=1), "done_on": c("date", "Done on", "完成日期", stamp={"when": "status", "in": [DONE]}), "hours_planned": c("number", "Planned hours", "计划工时", min=0)}, tasks, key="id", title="title", sort="due")
    a.table("milestones", ("Milestones", "里程碑"), ("milestone", "里程碑"), {"id": c("integer", "No.", "编号"), "project": pr, "name": c("text", "Milestone", "里程碑", req=1), "date": c("date", "Date", "日期", req=1), "reached": c("boolean", "Reached", "已达成", d=False)}, ms, key="id", title="name", sort="date")
    a.table("hours", ("Hours", "工时"), ("entry", "工时"), {"id": c("integer", "No.", "编号"), "project": pr, "person": c("text", "Person", "人员", d="me", req=1), "date": c("date", "Date", "日期", d="today", req=1), "hours": c("number", "Hours", "小时", req=1, min=0, max=24), "note": c("text", "What for", "做了什么")}, hours, key="id", sort="date", sort_dir="desc")
    a.table("costs", ("Costs", "支出"), ("cost", "支出"), {"id": c("integer", "No.", "编号"), "project": pr, "date": c("date", "Date", "日期", d="today", req=1), "what": c("text", "What", "项目", req=1), "amount": c("money", "Amount", "金额", req=1, min=0)}, cost, key="id", sort="date", sort_dir="desc")
    a.table("risks", ("Risks", "风险"), ("risk", "风险"), {"id": c("integer", "No.", "编号"), "project": pr, "risk": c("text", "Risk", "风险", req=1), "chance": c("text", "Chance", "可能性", o=lev, d=lev[1]), "harm": c("text", "Harm", "影响", o=lev, d=lev[1]), "plan": c("text", "What we do", "应对", long=True), "owner": c("text", "Owner", "负责人", d="me"), "status": c("text", "Status", "状态", o=rs, d=OP, req=1)}, risks, key="id", title="risk")
    a.filter("owner", "Person", "人员", options_sql="SELECT DISTINCT owner FROM tasks WHERE owner <> '' ORDER BY 1", column="owner")
    o = "(:owner IS NULL OR t.owner = :owner)"
    a.q("now_", f"SELECT COUNT(*) FILTER (WHERE t.status <> '{DONE}') AS open_tasks, COUNT(*) FILTER (WHERE t.status <> '{DONE}' AND t.due < date('now')) AS late, COUNT(*) FILTER (WHERE t.done_on > date('now', '-30 day')) AS done FROM tasks t WHERE {o}", "tasks now", grain=[])
    a.q("money", f"SELECT (SELECT TOTAL(budget) FROM projects WHERE status = '{RUN}') AS budget, (SELECT TOTAL(c.amount) FROM costs c JOIN projects p ON p.code = c.project WHERE p.status = '{RUN}') AS spent", "budget and spending of the running projects", grain=[])
    a.q("state", f"""SELECT p.code, p.name, p.lead, p.finish, ROUND(1.0 * (SELECT COUNT(*) FROM tasks t WHERE t.project = p.code AND t.status = '{DONE}') / NULLIF((SELECT COUNT(*) FROM tasks t WHERE t.project = p.code), 0), 3) AS done_share, (SELECT COUNT(*) FROM tasks t WHERE t.project = p.code AND t.status <> '{DONE}' AND t.due < date('now')) AS late,
        p.budget, (SELECT TOTAL(amount) FROM costs c WHERE c.project = p.code) AS spent, (SELECT COUNT(*) FROM risks k WHERE k.project = p.code AND k.status = '{OP}') AS open_risks FROM projects p ORDER BY p.finish""", "one line per project", grain=["code"])
    a.q("mine", f"SELECT t.id, t.due, t.title, p.name AS project_name, t.owner, t.status FROM tasks t JOIN projects p ON p.code = t.project WHERE t.status <> '{DONE}' AND t.due < date('now', '+14 day') AND {o} ORDER BY t.due", "tasks due soon or late")
    a.q("dates", f"SELECT 'm' || m.id AS k, m.project, m.date, p.name || ': ' || m.name AS title, CASE WHEN m.reached THEN '{L('Reached', '已达成')}' WHEN m.date < date('now') THEN '{L('Missed', '已错过')}' ELSE '{L('Coming', '未到')}' END AS state FROM milestones m JOIN projects p ON p.code = m.project", "milestones on the calendar")
    a.q("week", "SELECT strftime('%Y-W%W', date) AS week, SUM(hours) AS hours FROM hours GROUP BY week ORDER BY week", "hours per week", grain=["week"])
    a.q("person", "SELECT person, SUM(hours) AS hours FROM hours WHERE date > date('now', '-60 day') GROUP BY person ORDER BY hours DESC", "hours per person", grain=["person"])
    n = lambda k: f"CASE k.{k} WHEN '{lev[0]}' THEN 1 WHEN '{lev[1]}' THEN 2 ELSE 3 END"     # noqa: E731
    a.q("worst", f"SELECT k.id, p.name AS project_name, k.risk, k.chance, k.harm, k.plan, k.owner FROM risks k JOIN projects p ON p.code = k.project WHERE k.status = '{OP}' ORDER BY {n('chance')} * {n('harm')} DESC, k.id", "open risks, the worst first")
    H, W_, M_ = ("Overview", "总览"), ("Work", "工作"), ("Control", "管控")
    a.screen("home", "All projects", "项目总览", H, a.kpis(a.k("Open tasks", "未完成任务", "now_", "open_tasks"), a.k("Late", "已逾期", "now_", "late", good="down"), a.k("Done in the last thirty days", "近三十天完成", "now_", "done"), a.k("Spent of the budget", "已用预算", "money", "spent", "money", target="budget", target_label=("budget", "预算"), delta="of", good="down")),
             a.w("table", ("Where each project stands", "各项目进展"), query="state", link={"table": "projects", "key": "code"}, columns=["name", "lead", "finish", "done_share", "late", "budget", "spent", "open_risks"], formats={"done_share": "percent", "budget": "money", "spent": "money"}, labels={"done_share": ("Tasks done", "任务完成"), "late": ("Late tasks", "逾期任务"), "spent": ("Spent", "已花"), "open_risks": ("Open risks", "未关风险")}),
             a.w("table", ("Due soon or late", "快到期和已逾期"), query="mine", width=4, limit=15, link={"table": "tasks", "key": "id"}, columns=["due", "title", "project_name", "owner", "status"], labels={"project_name": ("Project", "项目")}))
    a.screen("calendar", "Milestones", "里程碑日历", H, a.w("calendar", query="dates", date="date", title_col="title", color="state", colors={L("Reached", "已达成"): "good", L("Missed", "已错过"): "bad", L("Coming", "未到"): "c0"}, link={"table": "projects", "key": "project"}, add="milestones", add_date="date"))
    a.screen("board", "Task board", "任务看板", W_, a.w("board", ("Tasks", "任务"), table="tasks", group="status", card=["project", "owner", "due"]))
    a.screen("tasks", "All tasks", "全部任务", W_, a.w("records", table="tasks"))
    a.screen("hours", "Hours", "工时", W_, a.w("form", ("Log hours", "登记工时"), table="hours", width=1, submit=("Log", "登记")), a.w("chart", ("Hours per week", "每周工时"), query="week", chart="bar", x="week", y="hours", width=3, labels={"hours": ("Hours", "小时")}), a.w("chart", ("Hours per person, the last two months", "近两个月每人工时"), query="person", chart="hbar", x="person", y="hours", width=4, labels={"hours": ("Hours", "小时")}))
    a.screen("projects", "Projects", "项目", M_, a.w("records", table="projects"))
    a.screen("costs", "Costs", "支出", M_, a.w("records", table="costs"))
    a.screen("risks", "Risks", "风险", M_, a.w("table", ("The worst first", "最严重的在前"), query="worst", link={"table": "risks", "key": "id"}, columns=["project_name", "risk", "chance", "harm", "plan", "owner"], labels={"project_name": ("Project", "项目")}), a.w("records", ("All risks", "全部风险"), table="risks"))
    a.check("every task belongs to a project", "SELECT COUNT(*) = 0 AS ok FROM tasks WHERE project NOT IN (SELECT code FROM projects)")
    return a.done()
