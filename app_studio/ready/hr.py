"""People: who works here, leave, hiring, training."""
from ._dsl import App

ABOUT = ("People, leave calendar, hiring board and training", "员工、休假日历、招聘看板与培训")


def build(lang):
    a = App(lang, ("People and hiring", "人事与招聘"), ABOUT, accent="#be185d", seed=3)
    L, r, c = a.L, a.r, a.c
    dep = [L("Delivery", "交付"), L("Sales", "销售"), L("Finance", "财务"), L("Engineering", "研发")]
    ASK, YES, REF = ls = [L("Asked", "待批准"), L("Approved", "已批准"), L("Refused", "未批准")]
    kinds = [L("Annual leave", "年假"), L("Training", "培训"), L("Family", "家事")]
    C1, C2, C3, HIRED, OUT = cs = [L("Applied", "投递"), L("First talk", "初面"), L("Second talk", "复面"), L("Hired", "已录用"), L("Closed", "未录用")]
    OPENR, FILLED = rs = [L("Open", "招聘中"), L("Filled", "已招到")]
    jobs = [[L("Site engineer", "现场工程师"), L("Project lead", "项目经理")], [L("Account manager", "客户经理"), L("Sales support", "销售支持")], [L("Accountant", "会计"), L("Buyer", "采购")], [L("Developer", "开发工程师"), L("Tester", "测试工程师")]]
    fam, giv = (["林", "周", "陈", "许", "方", "何", "蒋", "罗", "唐", "沈"], ["若溪", "子航", "思远", "嘉宁", "一鸣", "沐晴"]) if a.zh else (["Tan", "Koh", "Rahman", "Nair", "Vega", "Mori", "Bell", "Ortiz", "Chen", "Lund"], ["Aisyah", "Daniel", "Mei", "Priya", "Tomas", "Nora"])
    nm = lambda i: fam[i % 10] + giv[(i * 5 + i // 10) % 6] if a.zh else f"{giv[(i * 5 + i // 10) % 6]} {fam[i % 10]}"      # noqa: E731
    staff = [{"id": i + 1, "name": nm(i), "dept": dep[i % 4], "job": jobs[i % 4][i // 4 % 2], "joined": a.day(-1500 + i * 50), "boss": "" if i < 4 else i % 4 + 1, "left_on": a.day(-40) if i == 17 else ""} for i in range(30)]
    for s in staff:
        s["days_a_year"] = a.pick([14, 16, 18, 21])
    leave = []
    for i in range(44):
        st = -190 + i * 5
        n = a.pick([1, 2, 3, 5])
        leave.append({"id": i + 1, "person": a.pick([s for s in staff if not s["left_on"]])["id"], "kind": a.pick(kinds, [6, 2, 1]), "first": a.day(st), "last": a.day(st + n - 1), "days": n, "status": YES if st < 3 else a.pick([ASK, YES])})
    roles = [{"id": i + 1, "title": jobs[d][k], "dept": dep[d], "opened": a.day(o), "status": s} for i, (d, k, o, s) in enumerate([(0, 0, -44, OPENR), (3, 0, -30, OPENR), (1, 0, -75, FILLED), (2, 1, -12, OPENR)])]
    cands = [{"id": i + 1, "name": nm(i + 41), "role_no": i % 4 + 1, "stage": HIRED if i == 2 else a.pick([C1, C1, C2, C3, OUT]) if i % 4 != 2 else OUT, "applied": a.day(-42 + 2 * i), "source": a.pick([L("Job site", "招聘网站"), L("Referral", "内推"), L("Campus", "校招")]), "note": ""} for i in range(19)]
    courses = [L("Working at height", "高处作业"), L("First aid", "急救"), L("Data protection", "数据保护")]
    train = [{"id": i + 1, "person": i % 30 + 1, "course": courses[i % 3], "passed": a.day(-700 + i * 13), "valid_to": a.day(-700 + i * 13 + 730)} for i in range(48) if i % 30 != 17]
    a.table("staff", ("People", "员工"), ("person", "员工"), {"id": c("integer", "No.", "编号"), "name": c("text", "Name", "姓名", req=1), "dept": c("text", "Team", "部门", o=dep, req=1), "job": c("text", "Job", "岗位"), "joined": c("date", "Joined", "入职", d="today", req=1), "left_on": c("date", "Left", "离职", after="joined"),
            "boss": c("integer", "Reports to", "上级", ref="staff"), "days_a_year": c("integer", "Leave days a year", "年假天数", min=0, d=14)}, staff, key="id", title="name", sort="name")
    a.table("leave", ("Leave", "休假"), ("leave", "休假"), {"id": c("integer", "No.", "编号"), "person": c("integer", "Person", "员工", ref="staff", req=1), "kind": c("text", "Kind", "类型", o=kinds, d=kinds[0], req=1), "first": c("date", "First day", "开始", req=1), "last": c("date", "Last day", "结束", req=1, after="first"), "days": c("integer", "Working days", "工作日数", req=1, min=0), "status": c("text", "Status", "状态", o=ls, d=ASK, req=1)}, leave, key="id", sort="first", sort_dir="desc")
    a.table("roles", ("Open roles", "招聘岗位"), ("role", "岗位"), {"id": c("integer", "No.", "编号"), "title": c("text", "Role", "岗位", req=1), "dept": c("text", "Team", "部门", o=dep, req=1), "opened": c("date", "Opened", "开始招聘", d="today"), "status": c("text", "Status", "状态", o=rs, d=OPENR, req=1)}, roles, key="id", title="title")
    a.table("candidates", ("Candidates", "候选人"), ("candidate", "候选人"), {"id": c("integer", "No.", "编号"), "name": c("text", "Name", "姓名", req=1), "role_no": c("integer", "Role", "岗位", ref="roles", req=1), "stage": c("text", "Stage", "阶段", o=cs, d=C1, req=1), "applied": c("date", "Applied", "投递日期", d="today"), "source": c("text", "Source", "来源"), "note": c("text", "Notes", "备注", long=True)}, cands, key="id", title="name", sort="applied", sort_dir="desc")
    a.table("training", ("Certificates", "培训证书"), ("certificate", "证书"), {"id": c("integer", "No.", "编号"), "person": c("integer", "Person", "员工", ref="staff", req=1), "course": c("text", "Course", "课程", o=courses, req=1), "passed": c("date", "Passed", "通过日期", d="today", req=1), "valid_to": c("date", "Valid until", "有效期至", after="passed")}, train, key="id", sort="valid_to")
    a.filter("dept", "Team", "部门", options=dep, column="dept")
    here, d = "(s.left_on IS NULL OR s.left_on = '' OR s.left_on > date('now'))", "(:dept IS NULL OR s.dept = :dept)"
    a.q("now_", f"SELECT COUNT(*) FILTER (WHERE {here}) AS people, COUNT(*) FILTER (WHERE s.joined > date('now', '-90 day')) AS joined FROM staff s WHERE {d}", "people here today", grain=[])
    a.q("away", f"SELECT COUNT(DISTINCT v.person) AS away FROM leave v JOIN staff s ON s.id = v.person WHERE v.status = '{YES}' AND date('now') BETWEEN v.first AND v.last AND {d}", "away today", grain=[])
    a.q("asks", f"SELECT v.id, s.name, v.kind, v.first, v.last, v.days FROM leave v JOIN staff s ON s.id = v.person WHERE v.status = '{ASK}' AND {d} ORDER BY v.first", "leave waiting for an answer")
    a.q("teams", f"SELECT s.dept, COUNT(*) AS people FROM staff s WHERE {here} AND {d} GROUP BY s.dept ORDER BY people DESC", "people per team", grain=["dept"], reconcile={"with": "now_", "cols": {"people": "people"}})
    a.q("cal", f"SELECT v.id, v.first, v.last, s.name || '  ' || v.kind AS title, v.status FROM leave v JOIN staff s ON s.id = v.person WHERE v.status <> '{REF}' AND {d}", "leave on the calendar")
    a.q("left_days", f"SELECT s.id, s.name, s.dept, s.days_a_year, COALESCE(u.used, 0) AS used, s.days_a_year - COALESCE(u.used, 0) AS days_left FROM staff s LEFT JOIN (SELECT person, SUM(days) AS used FROM leave WHERE status = '{YES}' AND kind = '{kinds[0]}' AND substr(first, 1, 4) = strftime('%Y', 'now') GROUP BY person) u ON u.person = s.id WHERE {here} AND {d} ORDER BY days_left DESC", "leave days left this year", grain=["id"])
    a.q("funnel", f"SELECT c.stage, COUNT(*) AS candidates FROM candidates c GROUP BY c.stage ORDER BY CASE c.stage {' '.join(f'''WHEN '{x}' THEN {i}''' for i, x in enumerate(cs))} END", "candidates by stage", grain=["stage"])
    a.q("roles_open", f"SELECT o.id, o.title, o.dept, CAST(julianday('now') - julianday(o.opened) AS INTEGER) AS open_for, (SELECT COUNT(*) FROM candidates c WHERE c.role_no = o.id AND c.stage NOT IN ('{OUT}', '{HIRED}')) AS talking FROM roles o WHERE o.status = '{OPENR}' ORDER BY open_for DESC", "open roles, the longest first")
    a.q("certs", f"SELECT t.id, s.name, s.dept, t.course, t.valid_to, CASE WHEN t.valid_to < date('now') THEN '{L('Run out', '已过期')}' ELSE '{L('Soon', '即将过期')}' END AS state FROM training t JOIN staff s ON s.id = t.person WHERE t.valid_to < date('now', '+90 day') AND {here} AND {d} ORDER BY t.valid_to", "certificates that ran out or soon will")
    TEAM, LV, HI = ("Team", "团队"), ("Leave", "休假"), ("Hiring", "招聘")
    M = {"people": ("People", "人数"), "candidates": ("Candidates", "候选人")}
    a.screen("home", "Overview", "总览", TEAM, a.kpis(a.k("People", "在职人数", "now_", "people"), a.k("Joined in the last quarter", "近一季入职", "now_", "joined"), a.k("Away today", "今天休假", "away", "away", good="none")), a.w("chart", ("People per team", "各部门人数"), query="teams", chart="hbar", x="dept", y="people", labels=M),
             a.w("table", ("Leave waiting for your answer", "待批准的休假"), query="asks", width=2, link={"table": "leave", "key": "id"}), a.w("table", ("Certificates to renew", "要续的证书"), query="certs", limit=12, link={"table": "training", "key": "id"}, columns=["name", "dept", "course", "valid_to", "state"], labels={"state": ("State", "状态")}))
    a.screen("people", "People", "员工", TEAM, a.w("records", table="staff"))
    a.screen("training", "Certificates", "培训证书", TEAM, a.w("records", table="training"))
    a.screen("calendar", "Leave calendar", "休假日历", LV, a.w("calendar", query="cal", date="first", end="last", title_col="title", color="status", colors={YES: "good", ASK: "warn"}, link={"table": "leave", "key": "id"}, add="leave", add_date="first"))
    a.screen("ask", "Ask for leave", "申请休假", LV, a.w("form", ("Ask for leave", "申请休假"), table="leave", fields=["person", "kind", "first", "last", "days"], width=1, submit=("Ask", "提交")), a.w("table", ("Days left this year", "今年剩余年假"), query="left_days", width=3, link={"table": "staff", "key": "id"}, columns=["name", "dept", "days_a_year", "used", "days_left"], labels={"used": ("Used", "已用"), "days_left": ("Left", "剩余")}))
    a.screen("hiring", "Hiring board", "招聘看板", HI, a.w("board", ("Candidates", "候选人"), table="candidates", group="stage", card=["role_no", "source", "applied"]))
    a.screen("roles", "Open roles", "招聘岗位", HI, a.w("table", ("How long is it open", "招了多久"), query="roles_open", width=2, link={"table": "roles", "key": "id"}, labels={"open_for": ("Days open", "已开放天数"), "talking": ("In talks", "在谈人数")}), a.w("chart", ("Where candidates stand", "候选人进展"), query="funnel", chart="bar", x="stage", y="candidates", labels=M), a.w("records", ("All roles", "全部岗位"), table="roles"))
    a.check("leave never ends before it starts", "SELECT COUNT(*) = 0 AS ok FROM leave WHERE last < first")
    return a.done()
