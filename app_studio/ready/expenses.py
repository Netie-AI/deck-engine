"""Expenses: people claim, a manager approves, finance pays; the budget shows what is left."""
from ._dsl import App

ABOUT = ("Claims, approval, payment and what is left of each budget", "报销、审批、付款和预算余额")


def build(lang):
    a = App(lang, ("Expenses and budget", "报销与预算"), ABOUT, accent="#b45309", seed=13)
    L, r, c = a.L, a.r, a.c
    ASK, OK, PAID, NO = st = [L("Asked", "待审批"), L("Approved", "已批准"), L("Paid", "已付款"), L("Refused", "已退回")]
    cat = [L("Travel", "差旅"), L("Meals", "餐饮"), L("Tools", "工具"), L("Training", "培训"), L("Software", "软件")]
    team = [L("Delivery", "交付"), L("Sales", "销售"), L("Engineering", "研发")]
    what = {0: ("Train to the site", "去现场的火车票"), 1: ("Team lunch", "团队午餐"), 2: ("Cable tester", "测线仪"), 3: ("Safety course", "安全课程"), 4: ("Drawing licence", "绘图软件许可")}
    cl = []
    for i in range(120):
        d = -330 + int(i * 2.75)
        k = a.pick(range(5), [5, 4, 2, 1, 2])
        s = PAID if d < -25 else a.pick([OK, PAID, NO]) if d < -9 else a.pick([ASK, ASK, OK])
        cl.append({"no": f"EX-{7001 + i}", "what": L(*what[k]), "category": cat[k], "team": team[i % 3], "person": a.people[i % 6], "date": a.day(d), "amount": round(a.pick([28, 46, 85, 140, 320, 610]) * (1 + k / 4), 2), "status": s, "decided": a.day(min(0, d + 3)) if s != ASK else "", "receipt": "1" if i % 9 else "0"})
    bud = [{"id": i * 5 + j + 1, "team": t, "category": x, "yearly": v} for i, t in enumerate(team) for j, (x, v) in enumerate(zip(cat, (6000, 3600, 5000, 2600, 4200)))]
    a.table("claims", ("Claims", "报销单"), ("claim", "报销单"), {"no": c("text", "Claim", "单号", req=1), "what": c("text", "What for", "用途", req=1), "category": c("text", "Category", "类别", o=cat, req=1), "team": c("text", "Team", "部门", o=team, req=1), "person": c("text", "Person", "报销人", d="me", req=1), "date": c("date", "Date", "日期", d="today", req=1), "amount": c("money", "Amount", "金额", req=1, min=0),
            "status": c("text", "Status", "状态", o=st, d=ASK, req=1), "decided": c("date", "Decided", "审批日期", stamp={"when": "status", "in": [OK, PAID, NO]}), "receipt": c("boolean", "Receipt there", "有票据", d=True)}, cl, key="no", title="what", sort="date", sort_dir="desc",
            print={"title": L("Expense claim", "费用报销单"), "fields": ["what", "category", "team", "person", "date", "amount", "status", "decided"], "note": L("Signature of the claimant and of the approver:", "报销人与审批人签字：")})
    a.table("budgets", ("Budgets", "预算"), ("budget", "预算"), {"id": c("integer", "No.", "编号"), "team": c("text", "Team", "部门", o=team, req=1), "category": c("text", "Category", "类别", o=cat, req=1), "yearly": c("money", "For the year", "全年额度", req=1, min=0)}, bud, key="id", sort="team")
    a.filter("team", "Team", "部门", options=team, column="team")
    y, t = f"status IN ('{OK}', '{PAID}') AND substr(date, 1, 4) = strftime('%Y', 'now')", "(:team IS NULL OR team = :team)"
    a.q("year", f"SELECT (SELECT TOTAL(amount) FROM claims WHERE {y} AND {t}) AS spent, (SELECT TOTAL(yearly) FROM budgets WHERE {t}) AS budget", "spent this year against the budget", grain=[])
    a.q("todo", f"SELECT COUNT(*) FILTER (WHERE status = '{ASK}') AS waiting, TOTAL(amount) FILTER (WHERE status = '{OK}') AS to_pay, COUNT(*) FILTER (WHERE receipt = 0 AND status <> '{NO}') AS no_receipt FROM claims WHERE {t}", "what waits", grain=[])
    a.q("ask", f"SELECT no, date, person, what, team, amount, receipt FROM claims WHERE status = '{ASK}' AND {t} ORDER BY date", "claims waiting for a decision")
    a.q("pay", f"SELECT person, SUM(amount) AS to_pay FROM claims WHERE status = '{OK}' AND {t} GROUP BY person ORDER BY to_pay DESC", "to be paid per person", grain=["person"])
    a.q("month", f"SELECT substr(date, 1, 7) AS month, SUM(amount) AS amount FROM claims WHERE status <> '{NO}' AND {t} GROUP BY month ORDER BY month", "claimed per month", grain=["month"])
    a.q("cats", f"SELECT b.category, SUM(b.yearly) AS budget, COALESCE((SELECT SUM(c.amount) FROM claims c WHERE c.category = b.category AND {y.replace('status', 'c.status').replace('date,', 'c.date,')} AND (:team IS NULL OR c.team = :team)), 0) AS spent FROM budgets b WHERE (:team IS NULL OR b.team = :team) GROUP BY b.category ORDER BY budget DESC", "spent and budget per category", grain=["category"], reconcile={"with": "year", "cols": {"spent": "spent", "budget": "budget"}})
    a.q("left_", f"SELECT b.id, b.team, b.category, b.yearly, COALESCE(s.spent, 0) AS spent, b.yearly - COALESCE(s.spent, 0) AS left_over FROM budgets b LEFT JOIN (SELECT team, category, SUM(amount) AS spent FROM claims WHERE {y} GROUP BY team, category) s ON s.team = b.team AND s.category = b.category WHERE (:team IS NULL OR b.team = :team) ORDER BY left_over", "what is left of each budget", grain=["id"])
    M = {"amount": ("Claimed", "报销额"), "spent": ("Spent", "已用"), "to_pay": ("To pay", "应付"), "left_over": ("Left", "剩余"), "yearly": ("Budget", "预算")}
    A, B = ("Claims", "报销"), ("Money", "预算")
    a.screen("home", "Overview", "总览", A, a.kpis(a.k("Spent this year", "今年已用", "year", "spent", "money", target="budget", target_label=("budget", "预算"), delta="of", good="down"), a.k("Waiting for a decision", "待审批", "todo", "waiting", good="down"), a.k("Approved, to be paid", "已批准待付款", "todo", "to_pay", "money", good="none"), a.k("Without a receipt", "缺票据", "todo", "no_receipt", good="down")),
             a.w("table", ("Decide these", "等你审批"), query="ask", width=3, link={"table": "claims", "key": "no"}, columns=["date", "person", "what", "team", "amount"], formats={"amount": "money"}), a.w("form", ("Claim an expense", "提交报销"), table="claims", width=1, fields=["what", "category", "team", "person", "date", "amount", "receipt"], submit=("Send", "提交")), a.w("chart", ("Claimed per month", "每月报销"), query="month", chart="bar", x="month", y="amount", format="money", labels=M), a.w("chart", ("To pay per person", "每人应付"), query="pay", chart="hbar", x="person", y="to_pay", format="money", labels=M))
    a.screen("board", "Approval board", "审批看板", A, a.w("board", ("Drag a claim to approve or refuse it", "拖动即可批准或退回"), table="claims", group="status", value="amount", card=["person", "amount", "date"]))
    a.screen("claims", "All claims", "全部报销单", A, a.w("records", table="claims"))
    a.screen("budget", "Budget", "预算执行", B, a.w("chart", ("Spent against budget", "已用与预算"), query="cats", chart="bullet", x="category", y="spent", target="budget", target_label=("budget", "预算"), format="money", good="down", labels=M, width=4), a.w("table", ("The tightest first", "最紧张的在前"), query="left_", link={"table": "budgets", "key": "id"}, columns=["team", "category", "yearly", "spent", "left_over"], formats=dict.fromkeys(["yearly", "spent", "left_over"], "money"), labels=M))
    a.screen("limits", "Set budgets", "设定预算", B, a.w("records", table="budgets"))
    a.check("each team and category has one budget", "SELECT COUNT(*) = COUNT(DISTINCT team || '|' || category) AS ok FROM budgets")
    return a.done()
