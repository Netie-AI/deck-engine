"""Full CRM: leads, companies, contacts, deals, quotes, tickets, campaigns and renewals around one customer record."""
from ._dsl import App

ABOUT = ("Leads, deals, quotes, tickets and renewals around one customer record", "线索、商机、报价、工单、续约，都挂在同一个客户下")


def build(lang):
    a = App(lang, ("Full CRM", "完整 CRM"), ABOUT, accent="#0f766e", seed=11)
    L, r, c = a.L, a.r, a.c
    NEW, TALK, GOOD, NO = ls = [L("New", "新线索"), L("Contacted", "已联系"), L("Qualified", "合格"), L("Not a fit", "不合适")]
    S1, S2, S3, S4, WON, LOST = st = [L("Discovery", "了解需求"), L("Solution", "方案"), L("Quoted", "已报价"), L("Negotiation", "谈判"), L("Won", "赢单"), L("Lost", "输单")]
    QD, QS, QA, QR = qs = [L("Draft", "草稿"), L("Sent", "已发出"), L("Accepted", "已接受"), L("Refused", "未接受")]
    TO, TW, TD = ts = [L("Open", "待处理"), L("Waiting for customer", "等客户回复"), L("Solved", "已解决")]
    src = [L("Website", "官网"), L("Event", "活动"), L("Referral", "转介绍"), L("Cold call", "电话拓展")]
    ind = [L("Food", "食品"), L("Health", "医疗"), L("Logistics", "物流"), L("Hospitality", "酒店"), L("Education", "教育")]
    kinds = [L("Call", "电话"), L("Meeting", "会议"), L("Email", "邮件"), L("Visit", "拜访")]
    prio = [L("Low", "低"), L("Normal", "中"), L("High", "高")]
    P = a.people[:4]
    companies = [{"id": i + 1, "name": n, "industry": ind[i % 5], "city": a.pick(a.cities), "owner": P[i % 4], "since": a.day(-900 + i * 61)} for i, n in enumerate(a.firms)]
    roles = [L("Operations head", "运营负责人"), L("IT manager", "IT 经理"), L("Buyer", "采购")]
    first = [("Lena", "Ortiz"), ("Marcus", "Bell"), ("Siti", "Hamid"), ("Yuki", "Mori"), ("Olga", "Petrova"), ("Ben", "Archer")]
    zhn = ["蒋思齐", "罗雅婷", "唐景行", "沈一诺", "曹宇轩", "魏子涵"]
    contacts = [{"id": i + 1, "name": zhn[i % 6][:1] + zhn[(i * 5 + 1) % 6][1:] if a.zh else f"{first[i % 6][0]} {first[(i * 5 + 1) % 6][1]}", "company_id": i % 12 + 1, "role": roles[i % 3],
                 "email": f"contact{i + 1}@example.com", "phone": f"+65 5550 {1000 + i * 37}"} for i in range(22)]
    leads = [{"id": i + 1, "name": n, "source": a.pick(src, [4, 3, 2, 1]), "status": s, "owner": P[i % 4], "created": a.day(-60 + i * 4), "note": L("Asked about ", "询问") + a.pick([L("a pilot", "试点"), L("pricing", "价格"), L("training", "培训")])}
             for i, (n, s) in enumerate(zip([L(x, y) for x, y in [("Quayside Bakery", "码头烘焙"), ("Alder Dental", "桤木牙科"), ("Swift Couriers", "迅达快递"), ("Lagoon Resort", "泻湖度假村"), ("Beacon Academy", "灯塔学院"), ("Marigold Foods", "金盏食品"), ("Stonebridge Clinic", "石桥诊所"),
                                                                  ("Cargo North", "北方货运"), ("Velvet Inn", "丝绒客栈"), ("Juniper College", "杜松学院"), ("Saltbox Kitchens", "盐盒厨房"), ("Fern Hospital", "蕨叶医院")]], [NO, GOOD, NO, TALK, GOOD, TALK, NEW, TALK, NEW, NEW, NEW, NEW]))]
    topics = [L("Yearly support", "年度服务"), L("New site rollout", "新站点上线"), L("Upgrade", "升级"), L("Training pack", "培训包")]
    deals, acts, quotes, ql, contracts = [], [], [], [], []
    for i in range(38):
        co = companies[(i * 5) % 12]
        close = -330 + i * 12
        s = a.pick([WON, WON, LOST]) if close < 0 else a.pick([S1, S2, S3, S4], [3, 3, 2, 2])
        d = {"id": i + 1, "name": f"{co['name']}{'：' if a.zh else ': '}{topics[i % 4]}", "company_id": co["id"], "stage": s, "amount": a.pick([8, 14, 22, 36, 60]) * 1000, "close": a.day(close), "owner": co["owner"],
             "source": a.pick(src), "next_step": "" if s in (WON, LOST) else a.pick([L("Send the plan", "发方案"), L("Call the buyer", "联系采购"), L("Visit the site", "现场拜访")]), "next_on": "" if s in (WON, LOST) else a.day(a.pick([-4, 1, 3, 6, 15]))}
        deals.append(d)
        for k in range(a.pick([1, 2, 3])):
            acts.append({"id": len(acts) + 1, "deal_id": d["id"], "kind": a.pick(kinds), "date": a.day(min(0, close) - a.pick([1, 4, 9, 16, 28]) - 9 * k), "owner": d["owner"], "summary": a.pick([L("Went through the needs", "梳理了需求"), L("Showed the product", "做了产品演示"), L("Agreed the next step", "约定了下一步"), L("Answered open questions", "回答了疑问")])})
        if s in (S3, S4, WON):
            no = f"Q-{501 + len(quotes)}"
            quotes.append({"no": no, "deal_id": d["id"], "company_id": co["id"], "date": a.day(min(0, close) - 12), "valid": a.day(min(0, close) + 18), "status": QA if s == WON else QS, "tax": .09})
            for w, part in ((topics[i % 4], .8), (L("Onboarding", "上线服务"), .2)):
                ql.append({"id": len(ql) + 1, "quote_no": no, "item": w, "qty": 1, "price": d["amount"] * part})
        if s == WON and i % 4 == 0:
            contracts.append({"id": len(contracts) + 1, "company_id": co["id"], "name": topics[0], "start": a.day(close), "ends": a.day(close + 365), "yearly": d["amount"], "owner": d["owner"]})
    tickets = []
    for i in range(46):
        op = -88 + int(i * 1.9)
        s = a.pick([TO, TW, TO]) if op > -9 else TD
        tickets.append({"no": f"T-{901 + i}", "company_id": a.pick(range(1, 13)), "subject": a.pick([L("Login does not work", "无法登录"), L("Question about the invoice", "发票疑问"), L("Report shows an old date", "报表日期不对"), L("New user needed", "需要新增用户"), L("Device offline", "设备离线")]),
                        "priority": a.pick(prio, [2, 4, 2]), "status": s, "opened": a.day(op), "solved": a.day(min(0, op + a.pick([0, 1, 2, 4, 6]))) if s == TD else "", "owner": a.pick(P), "score": a.pick([3, 4, 4, 5, 5]) if s == TD else ""})
    camps = [{"id": i + 1, "name": L(*n), "channel": src[k], "start": a.day(-200 + 55 * i), "cost": v, "leads": m} for i, (n, k, v, m) in enumerate([(("Spring webinar", "春季网络研讨会"), 0, 2400, 31), (("Trade fair stand", "展会展位"), 1, 9800, 74), (("Refer a friend", "老客户推荐"), 2, 1500, 22), (("Clinic mailing", "诊所邮件"), 0, 900, 12)])]
    me = {"owner": c("text", "Owner", "负责人", d="me", req=1)}
    a.table("leads", ("Leads", "线索"), ("lead", "线索"), {"id": c("integer", "No.", "编号"), "name": c("text", "Company", "公司", req=1), "source": c("text", "Source", "来源", o=src), "status": c("text", "Status", "状态", o=ls, d=NEW, req=1), **me, "created": c("date", "Came in", "进入日期", d="today"), "note": c("text", "Note", "说明", long=True)},
            leads, key="id", title="name", sort="created", sort_dir="desc", actions=[{"id": "company", "label": L("Make it a customer", "转为客户"), "to": "companies", "when": {"column": "status", "in": [GOOD]}, "once": "from_lead", "map": {"name": "$name", "owner": "$owner", "since": "today", "from_lead": "$id"}}])
    a.table("companies", ("Companies", "公司"), ("company", "公司"), {"id": c("integer", "No.", "编号"), "name": c("text", "Company", "公司", req=1, uniq=1), "industry": c("text", "Industry", "行业", o=ind), "city": c("text", "City", "城市"), **me, "since": c("date", "Customer since", "成为客户", d="today"), "from_lead": c("integer", "From lead", "来自线索", ref="leads")}, companies, key="id", title="name", sort="name")
    a.table("contacts", ("Contacts", "联系人"), ("contact", "联系人"), {"id": c("integer", "No.", "编号"), "name": c("text", "Name", "姓名", req=1), "company_id": c("integer", "Company", "公司", ref="companies", req=1), "role": c("text", "Role", "职位"), "email": c("email", "Email", "邮箱", uniq=1), "phone": c("phone", "Phone", "电话")}, contacts, key="id", title="name", sort="name")
    a.table("deals", ("Deals", "商机"), ("deal", "商机"), {"id": c("integer", "No.", "编号"), "name": c("text", "Deal", "商机", req=1), "company_id": c("integer", "Company", "公司", ref="companies", req=1), "stage": c("text", "Stage", "阶段", o=st, d=S1, req=1), "amount": c("money", "Amount", "金额", req=1, min=0), "close": c("date", "Expected close", "预计签约", req=1), **me,
            "source": c("text", "Source", "来源", o=src), "next_step": c("text", "Next step", "下一步"), "next_on": c("date", "Next step on", "下一步日期")}, deals, key="id", title="name", sort="close",
            actions=[{"id": "quote", "label": L("Write a quote", "生成报价单"), "to": "quotes", "when": {"column": "stage", "in": [S1, S2, S4]}, "map": {"deal_id": "$id", "company_id": "$company_id", "date": "today", "valid": "today+30", "status": QD}, "set": {"stage": S3}},
                     {"id": "contract", "label": L("Start the contract", "生成合同"), "to": "contracts", "when": {"column": "stage", "in": [WON]}, "map": {"company_id": "$company_id", "name": "$name", "start": "today", "ends": "today+365", "yearly": "$amount", "owner": "$owner"}}])
    a.table("activities", ("Activities", "跟进记录"), ("activity", "跟进"), {"id": c("integer", "No.", "编号"), "deal_id": c("integer", "Deal", "商机", ref="deals", req=1), "kind": c("text", "Kind", "方式", o=kinds, d=kinds[0], req=1), "date": c("date", "Date", "日期", d="today", req=1), **me, "summary": c("text", "What happened", "内容", req=1, long=True)}, acts, key="id", title="summary", sort="date", sort_dir="desc")
    a.table("quotes", ("Quotes", "报价单"), ("quote", "报价单"), {"no": c("text", "Quote no.", "报价单号", req=1), "deal_id": c("integer", "Deal", "商机", ref="deals", req=1), "company_id": c("integer", "Company", "公司", ref="companies", req=1), "date": c("date", "Date", "日期", d="today", req=1), "valid": c("date", "Valid until", "有效期至", after="date"),
            "status": c("text", "Status", "状态", o=qs, d=QD, req=1), "tax": c("percent", "Tax", "税率", d=.09, min=0, max=1)}, quotes, key="no", title="no", sort="date", sort_dir="desc",
            print={"title": L("Quotation", "报价单"), "party": "company_id", "party_fields": ["city"], "fields": ["date", "valid"], "tax": "tax", "lines": {"table": "quote_lines", "via": "quote_no", "columns": ["item", "qty", "price", "amount"], "amount": "amount"}})
    a.table("quote_lines", ("Quote lines", "报价明细"), ("line", "明细"), {"id": c("integer", "No.", "编号"), "quote_no": c("text", "Quote", "报价单", ref="quotes", req=1), "item": c("text", "Item", "项目", req=1), "qty": c("number", "Quantity", "数量", d=1, req=1, min=0), "price": c("money", "Price", "单价", req=1, min=0), "amount": c("money", "Amount", "金额", calc="qty * price")}, ql, key="id", title="item")
    a.table("tickets", ("Tickets", "工单"), ("ticket", "工单"), {"no": c("text", "Ticket", "工单号", req=1), "company_id": c("integer", "Company", "公司", ref="companies", req=1), "subject": c("text", "Subject", "主题", req=1), "priority": c("text", "Priority", "优先级", o=prio, d=prio[1], req=1), "status": c("text", "Status", "状态", o=ts, d=TO, req=1),
            "opened": c("date", "Opened", "提出日期", d="today", req=1), "solved": c("date", "Solved", "解决日期", stamp={"when": "status", "in": [TD]}, after="opened"), **me, "score": c("integer", "Customer score", "客户评分", min=1, max=5)}, tickets, key="no", title="subject", sort="opened", sort_dir="desc")
    a.table("campaigns", ("Campaigns", "市场活动"), ("campaign", "活动"), {"id": c("integer", "No.", "编号"), "name": c("text", "Campaign", "活动", req=1), "channel": c("text", "Channel", "渠道", o=src), "start": c("date", "Start", "开始", req=1), "cost": c("money", "Cost", "费用", min=0), "leads": c("integer", "Leads won", "带来线索", min=0)}, camps, key="id", title="name", sort="start", sort_dir="desc")
    a.table("contracts", ("Contracts", "合同"), ("contract", "合同"), {"id": c("integer", "No.", "编号"), "company_id": c("integer", "Company", "公司", ref="companies", req=1), "name": c("text", "Contract", "合同", req=1), "start": c("date", "Start", "开始", req=1), "ends": c("date", "Ends", "到期", req=1, after="start"), "yearly": c("money", "Value per year", "年金额", min=0), **me}, contracts, key="id", title="name", sort="ends")
    a.filter("owner", "Owner", "负责人", options_sql="SELECT DISTINCT owner FROM companies WHERE owner <> '' ORDER BY 1", column="owner")
    o, done = "(:owner IS NULL OR d.owner = :owner)", f"('{WON}', '{LOST}')"
    chance = f"CASE d.stage WHEN '{S1}' THEN 0.1 WHEN '{S2}' THEN 0.3 WHEN '{S3}' THEN 0.5 WHEN '{S4}' THEN 0.7 ELSE 0 END"
    a.q("pipe", f"SELECT COUNT(*) AS open_deals, TOTAL(d.amount) AS open_value, TOTAL(d.amount * {chance}) AS expected FROM deals d WHERE d.stage NOT IN {done} AND {o}", "open deals", grain=[])
    a.q("wins", f"SELECT TOTAL(d.amount) FILTER (WHERE d.stage = '{WON}' AND d.close > date('now', '-90 day')) AS won, TOTAL(d.amount) FILTER (WHERE d.stage = '{WON}' AND d.close > date('now', '-180 day') AND d.close <= date('now', '-90 day')) AS won_before, ROUND(1.0 * COUNT(*) FILTER (WHERE d.stage = '{WON}') / NULLIF(COUNT(*) FILTER (WHERE d.stage IN {done}), 0), 3) AS win_rate FROM deals d WHERE {o}", "won in the last quarter and the one before", grain=[])
    a.q("steps", f"SELECT d.id, d.next_on, d.name, d.next_step, d.amount FROM deals d WHERE d.stage NOT IN {done} AND d.next_on <= date('now', '+7 day') AND {o} ORDER BY d.next_on", "next steps due within a week or late")
    a.q("latest", f"SELECT a.date, a.kind || ': ' || d.name AS title, a.summary AS body FROM activities a JOIN deals d ON d.id = a.deal_id WHERE a.date <= date('now') AND {o} ORDER BY a.date DESC, a.id DESC LIMIT 10", "latest activities")
    order = "CASE stage " + " ".join(f"WHEN '{s}' THEN {i}" for i, s in enumerate(st)) + " END"
    a.q("by_stage", f"SELECT d.stage, COUNT(*) AS deals, SUM(d.amount) AS amount FROM deals d WHERE d.stage NOT IN {done} AND {o} GROUP BY d.stage ORDER BY {order}", "open deals by stage", grain=["stage"], reconcile={"with": "pipe", "cols": {"deals": "open_deals", "amount": "open_value"}})
    a.q("by_owner", f"SELECT d.owner, TOTAL(d.amount) FILTER (WHERE d.stage NOT IN {done}) AS open_value, TOTAL(d.amount) FILTER (WHERE d.stage = '{WON}') AS won FROM deals d GROUP BY d.owner ORDER BY won DESC", "open and won per person", grain=["owner"])
    a.q("close_month", f"SELECT substr(d.close, 1, 7) AS month, SUM(d.amount) AS amount, SUM(d.amount * {chance}) AS expected FROM deals d WHERE d.stage NOT IN {done} AND {o} GROUP BY month ORDER BY month", "what may close in each month", grain=["month"])
    a.q("health", f"""SELECT c.id, c.name, c.owner, (SELECT COUNT(*) FROM tickets t WHERE t.company_id = c.id AND t.status <> '{TD}') AS open_tickets, (SELECT ROUND(AVG(t.score), 1) FROM tickets t WHERE t.company_id = c.id) AS avg_score,
        (SELECT MAX(a.date) FROM activities a JOIN deals d ON d.id = a.deal_id WHERE d.company_id = c.id AND a.date <= date('now')) AS last_contact, (SELECT TOTAL(d.amount) FROM deals d WHERE d.company_id = c.id AND d.stage = '{WON}') AS won FROM companies c WHERE (:owner IS NULL OR c.owner = :owner) ORDER BY open_tickets DESC, last_contact""", "one line per customer: tickets, score, last contact, value", grain=["id"])
    a.q("desk", f"SELECT COUNT(*) FILTER (WHERE status <> '{TD}') AS open_tickets, COUNT(*) FILTER (WHERE status <> '{TD}' AND priority = '{prio[2]}') AS urgent, ROUND(AVG(julianday(solved) - julianday(opened)), 1) AS avg_days, ROUND(AVG(score), 1) AS avg_score FROM tickets", "the service desk now", grain=[], unweighted=["avg_score", "avg_days"])
    a.q("tickets_week", "SELECT strftime('%Y-W%W', opened) AS week, COUNT(*) AS opened FROM tickets GROUP BY week ORDER BY week", "tickets opened per week", grain=["week"])
    a.q("subjects", "SELECT subject, COUNT(*) AS tickets FROM tickets GROUP BY subject ORDER BY tickets DESC", "what customers write about", grain=["subject"])
    a.q("camp", "SELECT name, cost, leads, ROUND(1.0 * cost / NULLIF(leads, 0), 1) AS cost_per_lead FROM campaigns ORDER BY cost_per_lead", "cost per lead of each campaign", grain=["name"])
    a.q("renew", "SELECT k.id, k.ends, c.name || ': ' || k.name AS title, c.name AS company, k.yearly, k.owner, CASE WHEN k.ends < date('now', '+30 day') THEN '" + L("Within a month", "一个月内") + "' WHEN k.ends < date('now', '+90 day') THEN '" + L("Within a quarter", "三个月内") + "' ELSE '" + L("Later", "以后") + "' END AS soon FROM contracts k JOIN companies c ON c.id = k.company_id WHERE k.ends >= date('now') ORDER BY k.ends", "contracts that run out")
    MINE, SELL, CUST, SERVE, GROW = ("My work", "我的工作"), ("Sales", "销售"), ("Customers", "客户"), ("Service", "服务"), ("Growth", "市场与续约")
    M = {"open_value": ("Open", "进行中"), "won": ("Won", "已赢"), "amount": ("Full amount", "总额"), "expected": ("Likely", "预期"), "deals": ("Deals", "商机数")}
    a.screen("today", "My day", "我的一天", MINE, a.kpis(a.k("Open deals", "进行中商机", "pipe", "open_value", "money"), a.k("Likely to close", "预期签约", "pipe", "expected", "money"), a.k("Won in the last quarter", "近一季赢单", "wins", "won", "money", compare="won_before", compare_label=("the quarter before", "上一季")), a.k("Win rate", "赢单率", "wins", "win_rate", "percent"), a.k("Open tickets", "待处理工单", "desk", "open_tickets", good="down")),
             a.w("table", ("Next steps due", "该做的下一步"), query="steps", width=3, columns=["next_on", "name", "next_step", "amount"], formats={"amount": "money"}, link={"table": "deals", "key": "id"}), a.w("form", ("Log what happened", "记一笔跟进"), table="activities", width=1, fields=["deal_id", "kind", "date", "summary"], submit=("Log it", "记下")), a.w("timeline", ("Latest", "最近动态"), query="latest", body="body", width=4))
    a.screen("leads", "Leads", "线索看板", SELL, a.w("board", ("From first word to customer", "从线索到客户"), table="leads", group="status", card=["source", "owner", "created"]), intro=("Open a qualified lead and make it a customer in one click.", "点开合格的线索，一键转为客户。"))
    a.screen("pipeline", "Pipeline", "商机看板", SELL, a.w("board", ("Deals by stage", "按阶段"), table="deals", group="stage", value="amount", card=["amount", "close", "owner"]))
    a.screen("forecast", "Forecast", "销售预测", SELL, a.w("chart", ("Open deals by stage", "各阶段商机"), query="by_stage", chart="bar", x="stage", y="amount", format="money", labels=M), a.w("chart", ("What may close per month", "各月可能签约"), query="close_month", chart="bar", x="month", y=["amount", "expected"], format="money", labels=M), a.w("chart", ("Per person", "按负责人"), query="by_owner", chart="hbar", x="owner", y="won", format="money", labels=M, sort="desc", width=4))
    a.screen("quotes", "Quotes", "报价单", SELL, a.w("records", table="quotes"))
    a.screen("companies", "Companies", "公司", CUST, a.w("records", table="companies"))
    a.screen("contacts", "Contacts", "联系人", CUST, a.w("records", table="contacts"))
    a.screen("health", "Customer health", "客户健康度", CUST, a.w("table", ("Who needs attention", "谁需要关注"), query="health", columns=["name", "owner", "open_tickets", "avg_score", "last_contact", "won"], formats={"won": "money"}, link={"table": "companies", "key": "id"}, labels={"name": ("Company", "公司"), "open_tickets": ("Open tickets", "待处理工单"), "avg_score": ("Average score", "平均评分"), "last_contact": ("Last contact", "最近联系"), "won": ("Won so far", "累计赢单")}))
    a.screen("service", "Service dashboard", "服务看板", SERVE, a.kpis(a.k("Open tickets", "待处理工单", "desk", "open_tickets", good="down"), a.k("Urgent ones", "其中紧急", "desk", "urgent", good="down"), a.k("Average of days to solve", "平均解决天数", "desk", "avg_days", "number", good="down"), a.k("Average of customer scores", "客户评分平均", "desk", "avg_score", "number")),
             a.w("chart", ("Tickets opened per week", "每周新工单"), query="tickets_week", chart="bar", x="week", y="opened", labels={"opened": ("Opened", "新增")}), a.w("chart", ("What customers write about", "客户在问什么"), query="subjects", chart="hbar", x="subject", y="tickets", labels={"tickets": ("Tickets", "工单数")}))
    a.screen("tickets", "Tickets", "工单", SERVE, a.w("board", ("Tickets", "工单"), table="tickets", group="status", card=["company_id", "priority", "owner"]), a.w("records", ("All tickets", "全部工单"), table="tickets"))
    a.screen("campaigns", "Campaigns", "市场活动", GROW, a.w("chart", ("Cost per lead", "每条线索的成本"), query="camp", chart="hbar", x="name", y="cost_per_lead", format="money", labels={"cost_per_lead": ("Cost per lead", "单条成本")}, sort="asc"), a.w("records", ("Campaigns", "活动"), table="campaigns", width=2))
    a.screen("renewals", "Renewals", "续约", GROW, a.w("calendar", ("Contracts that run out", "到期日历"), query="renew", date="ends", title_col="title", color="soon", colors={L("Within a month", "一个月内"): "bad", L("Within a quarter", "三个月内"): "warn", L("Later", "以后"): "good"}, link={"table": "contracts", "key": "id"}, add="contracts", add_date="ends"),
             a.w("table", ("In order of date", "按到期先后"), query="renew", columns=["ends", "company", "yearly", "owner", "soon"], formats={"yearly": "money"}, link={"table": "contracts", "key": "id"}, labels={"company": ("Company", "公司"), "soon": ("How soon", "多久")}))
    a.check("open, won and lost deals are all deals", f"SELECT COUNT(*) = COUNT(*) FILTER (WHERE stage IN {done}) + COUNT(*) FILTER (WHERE stage NOT IN {done}) AS ok FROM deals")
    return a.done()
