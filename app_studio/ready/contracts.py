"""Contracts and suppliers: what runs, what it costs, when notice must be given, what each side still owes."""
from ._dsl import App

ABOUT = ("Running contracts, notice dates, duties and supplier scores", "在执行合同、通知期、履约事项和供应商评分")


def build(lang):
    a = App(lang, ("Contracts and suppliers", "合同与供应商"), ABOUT, accent="#7c2d12", seed=23)
    L, r, c = a.L, a.r, a.c
    D, N, S, E = st = [L("Draft", "起草"), L("In talks", "谈判中"), L("Running", "执行中"), L("Ended", "已结束")]
    kinds = [L("Service", "服务"), L("Lease", "租赁"), L("Licence", "许可"), L("Supply", "供货")]
    TD, OK = ds = [L("To do", "待履行"), L("Done", "已履行")]
    ven = [{"id": i + 1, "name": n, "city": a.pick(a.cities), "contact": f"vendor{i + 1}@example.com"} for i, n in enumerate(a.firms[4:11])]
    what = [("Cleaning", "保洁"), ("Office lease", "办公室租赁"), ("Drawing software", "绘图软件"), ("Rack supply", "机柜供货"), ("Generator care", "发电机维保"), ("Warehouse lease", "仓库租赁"), ("Payroll service", "薪资服务"), ("Fibre line", "光纤专线"), ("Lift care", "电梯维保"), ("Security guards", "安保服务"), ("Mail filter", "邮件过滤"), ("Air filters", "滤网供货")]
    ct = [{"no": f"C-{301 + i}", "name": L(*w), "vendor": i % 7 + 1, "kind": kinds[[0, 1, 2, 3, 0, 1, 0, 0, 0, 0, 2, 3][i]], "status": E if i == 6 else N if i == 9 else D if i == 11 else S, "start": a.day(s), "ends": a.day(e), "notice_days": n, "yearly": v, "owner": a.people[i % 4]} for i, (w, s, e, n, v) in enumerate(zip(what, [-300, -700, -340, -200, -420, -600, -800, -100, -330, 10, -350, 20], [65, 395, 25, 165, 310, 130, -70, 995, 35, 375, 15, 385], [60, 180, 30, 30, 90, 90, 30, 90, 30, 60, 30, 30], [14000, 96000, 7200, 58000, 12500, 41000, 9800, 16800, 6400, 72000, 3100, 5200]))]
    du = [{"id": i + 1, "contract": f"C-{301 + i % 9}", "what": a.pick([L("Send the yearly report", "提交年度报告"), L("Pay the quarter", "支付季度款"), L("Check the insurance paper", "核对保险单"), L("Price review", "价格复审")]), "who": a.pick([L("We", "我方"), L("Supplier", "对方")]), "due": a.day(-60 + i * 7), "status": OK if i < 8 else TD, "done_on": a.day(-61 + i * 7) if i < 8 else ""} for i in range(20)]
    sc = [{"id": i + 1, "vendor": i % 7 + 1, "date": a.day(-280 + i * 13), "quality": a.pick([3, 4, 4, 5]), "in_time": a.pick([2, 3, 4, 5]), "by": a.pick(a.people), "word": ""} for i in range(21)]
    a.table("vendors", ("Suppliers", "供应商"), ("supplier", "供应商"), {"id": c("integer", "No.", "编号"), "name": c("text", "Supplier", "供应商", req=1, uniq=1), "city": c("text", "City", "城市"), "contact": c("email", "Contact", "联系邮箱")}, ven, key="id", title="name", sort="name")
    a.table("contracts", ("Contracts", "合同"), ("contract", "合同"), {"no": c("text", "Contract no.", "合同号", req=1), "name": c("text", "Contract", "合同", req=1), "vendor": c("integer", "Supplier", "供应商", ref="vendors", req=1), "kind": c("text", "Kind", "类型", o=kinds), "status": c("text", "Status", "状态", o=st, d=D, req=1), "start": c("date", "Start", "开始", req=1), "ends": c("date", "Ends", "到期", req=1, after="start"), "notice_days": c("integer", "Notice (days before the end)", "提前通知（天）", d=30, min=0), "yearly": c("money", "Cost per year", "年费用", min=0), "owner": c("text", "Owner", "负责人", d="me", req=1)}, ct, key="no", title="name", sort="ends",
            actions=[{"id": "again", "label": L("Draft the next term", "起草续签合同"), "to": "contracts", "when": {"column": "status", "in": [S]}, "map": {"name": "$name", "vendor": "$vendor", "kind": "$kind", "status": D, "start": "$ends", "ends": "today+730", "notice_days": "$notice_days", "yearly": "$yearly", "owner": "$owner"}}],
            print={"title": L("Contract sheet", "合同摘要"), "party": "vendor", "party_fields": ["city", "contact"], "fields": ["name", "kind", "status", "start", "ends", "notice_days", "yearly", "owner"], "lines": {"table": "duties", "via": "contract", "columns": ["what", "who", "due", "status"]}})
    a.table("duties", ("Duties", "履约事项"), ("duty", "事项"), {"id": c("integer", "No.", "编号"), "contract": c("text", "Contract", "合同", ref="contracts", req=1), "what": c("text", "What", "事项", req=1), "who": c("text", "Who", "哪一方", o=[L("We", "我方"), L("Supplier", "对方")], req=1), "due": c("date", "Due", "期限", req=1), "status": c("text", "Status", "状态", o=ds, d=TD, req=1), "done_on": c("date", "Done on", "完成日期", stamp={"when": "status", "in": [OK]})}, du, key="id", title="what", sort="due")
    a.table("scores", ("Supplier scores", "供应商评分"), ("score", "评分"), {"id": c("integer", "No.", "编号"), "vendor": c("integer", "Supplier", "供应商", ref="vendors", req=1), "date": c("date", "Date", "日期", d="today", req=1), "quality": c("integer", "Quality", "质量", req=1, min=1, max=5), "in_time": c("integer", "In time", "准时", req=1, min=1, max=5), "by": c("text", "By", "评分人", d="me"), "word": c("text", "Why", "理由", long=True)}, sc, key="id", sort="date", sort_dir="desc")
    LATE, SOON, FAR = L("Too late to end it", "已过通知期"), L("Decide now", "现在要决定"), L("Time left", "还有时间")
    lim = "date(k.ends, '-' || COALESCE(k.notice_days, 0) || ' day')"
    ns = f"CASE WHEN {lim} < date('now') THEN '{LATE}' WHEN {lim} < date('now', '+45 day') THEN '{SOON}' ELSE '{FAR}' END"
    a.q("now_", f"SELECT COUNT(*) AS running, TOTAL(k.yearly) AS yearly, COUNT(*) FILTER (WHERE {lim} BETWEEN date('now') AND date('now', '+45 day')) AS decide FROM contracts k WHERE k.status = '{S}'", "running contracts", grain=[])
    a.q("due_", f"SELECT COUNT(*) FILTER (WHERE due < date('now')) AS late FROM duties WHERE status = '{TD}'", "duties past their date", grain=[])
    a.q("notice", f"SELECT k.no, k.name, v.name AS vendor_name, {lim} AS say_by, k.ends, k.yearly, k.owner, {ns} AS state FROM contracts k JOIN vendors v ON v.id = k.vendor WHERE k.status = '{S}' ORDER BY say_by", "last day to give notice")
    a.q("cal", f"SELECT k.no, {lim} AS day, k.name || '  ' || v.name AS title, {ns} AS state FROM contracts k JOIN vendors v ON v.id = k.vendor WHERE k.status = '{S}'", "notice dates on the calendar")
    a.q("kinds", f"SELECT kind, SUM(yearly) AS yearly FROM contracts WHERE status = '{S}' GROUP BY kind ORDER BY yearly DESC", "cost per kind", grain=["kind"], reconcile={"with": "now_", "cols": {"yearly": "yearly"}})
    a.q("todo", f"SELECT d.id, d.due, k.name, d.what, d.who FROM duties d JOIN contracts k ON k.no = d.contract WHERE d.status = '{TD}' ORDER BY d.due LIMIT 15", "duties to do")
    a.q("rank_", "SELECT v.name, ROUND(AVG(s.quality), 2) AS avg_quality, ROUND(AVG(s.in_time), 2) AS avg_in_time FROM scores s JOIN vendors v ON v.id = s.vendor GROUP BY v.name ORDER BY avg_quality DESC", "average scores per supplier", grain=["name"], unweighted=["avg_quality", "avg_in_time"])
    A, B = ("Contracts", "合同"), ("Suppliers", "供应商")
    M = {"yearly": ("Per year", "年费用"), "say_by": ("Give notice by", "最晚通知日"), "vendor_name": ("Supplier", "供应商"), "state": ("State", "状态"), "avg_quality": ("Average quality", "平均质量"), "avg_in_time": ("Average in time", "平均准时"), "name": ("Contract", "合同")}
    a.screen("home", "Overview", "总览", A, a.kpis(a.k("Running contracts", "执行中合同", "now_", "running"), a.k("Cost per year", "年费用合计", "now_", "yearly", "money", good="none"), a.k("Decide in the next weeks", "近期要决定", "now_", "decide", good="down"), a.k("Duties past their date", "逾期事项", "due_", "late", good="down")), a.w("table", ("Last day to give notice", "最晚通知日"), query="notice", width=4, link={"table": "contracts", "key": "no"}, columns=["name", "vendor_name", "say_by", "ends", "yearly", "owner", "state"], formats={"yearly": "money"}, labels=M),
             a.w("chart", ("Cost per kind", "各类费用"), query="kinds", chart="donut", x="kind", y="yearly", format="money", labels=M), a.w("table", ("Duties to do", "待履行事项"), query="todo", width=2, link={"table": "duties", "key": "id"}, columns=["due", "name", "what", "who"], labels=M))
    a.screen("calendar", "Notice calendar", "通知期日历", A, a.w("calendar", query="cal", date="day", title_col="title", color="state", colors={LATE: "bad", SOON: "warn", FAR: "good"}, link={"table": "contracts", "key": "no"}))
    a.screen("board", "By state", "合同看板", A, a.w("board", ("Contracts", "合同"), table="contracts", group="status", value="yearly", card=["vendor", "ends", "yearly"]))
    a.screen("list", "All contracts", "全部合同", A, a.w("records", table="contracts"))
    a.screen("duties", "Duties", "履约事项", A, a.w("records", table="duties"))
    a.screen("vendors", "Suppliers", "供应商", B, a.w("chart", ("Average scores", "平均评分"), query="rank_", chart="bar", x="name", y=["avg_quality", "avg_in_time"], labels=M, width=3), a.w("form", ("Score a supplier", "给供应商评分"), table="scores", width=1, fields=["vendor", "quality", "in_time", "word", "by"], submit=("Score", "评分")), a.w("records", table="vendors"))
    a.check("no contract ends before it starts", "SELECT COUNT(*) = 0 AS ok FROM contracts WHERE ends < start")
    return a.done()
