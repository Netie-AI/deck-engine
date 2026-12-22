"""Equipment: where it is, who has it, when it needs care, what it costs."""
from ._dsl import App

ABOUT = ("Where each machine is, who has it, when it needs service and what it costs", "设备在哪、谁在用、何时保养、花了多少")


def build(lang):
    a = App(lang, ("Equipment and maintenance", "设备与保养"), ABOUT, accent="#0369a1", seed=17)
    L, r, c = a.L, a.r, a.c
    USE, FREE, FIX, GONE = st = [L("In use", "使用中"), L("In store", "在库"), L("In repair", "维修中"), L("Retired", "已报废")]
    kinds = [L("Measuring", "测量"), L("Lifting", "起重"), L("Power tool", "电动工具"), L("Vehicle", "车辆")]
    P1, P2 = js = [L("Planned", "已安排"), L("Done", "已完成")]
    nm = [("Thermal camera", "热像仪", 0, 4200), ("Cable tester", "测线仪", 0, 1900), ("Laser level", "激光水平仪", 0, 640), ("Pallet jack", "托盘车", 1, 780), ("Server lift", "服务器升降车", 1, 6100), ("Hammer drill", "电锤", 2, 410), ("Torque driver", "扭力批", 2, 260), ("Crimp set", "压线钳套装", 2, 180), ("Van", "厢式车", 3, 38000), ("Electric cart", "电动车", 3, 9400)]
    eq = [{"tag": f"EQ-{201 + i}", "name": L(n[0], n[1]), "kind": kinds[n[2]], "place": a.pick(a.cities), "status": s, "bought": a.day(-1400 + i * 55), "price": n[3], "every_days": e} for i, (n, s, e) in enumerate(zip(nm * 2, [USE, FREE, USE, USE, FIX, USE, FREE, USE, USE, USE, USE, GONE, FREE, USE, USE, FIX, USE, FREE, USE, USE], [180, 365, 180, 90, 90, 180, 365, 365, 90, 120] * 2))]
    jobs = []
    for i, e in enumerate(eq):
        for k in range(4):
            d = -300 + 75 * k + i * 6
            jobs.append({"id": len(jobs) + 1, "tag": e["tag"], "what": a.pick([L("Yearly check", "例行检查"), L("Calibration", "校准"), L("Replace wear parts", "更换易损件")]), "due": a.day(d), "status": P2 if d < -3 or (d < 0 and i % 3) else P1, "done_on": a.day(d + a.pick([-2, 0, 1, 6])) if d < -6 else "", "cost": a.pick([60, 120, 240, 480]) if d < -3 else "", "by": a.pick(a.people)})
            if jobs[-1]["status"] == P2 and not jobs[-1]["done_on"]:
                jobs[-1]["done_on"] = a.day(min(0, d))
    loans = [{"id": i + 1, "tag": a.pick(eq)["tag"], "person": a.pick(a.people), "taken": a.day(-90 + i * 5), "back_by": a.day(-90 + i * 5 + a.pick([5, 10, 20])), "returned": a.day(-90 + i * 5 + a.pick([4, 8, 12])) if i < 14 else ""} for i in range(18)]
    tag = c("text", "Equipment", "设备", ref="equipment", req=1)
    a.table("equipment", ("Equipment", "设备"), ("item", "设备"), {"tag": c("text", "Tag", "标签号", req=1), "name": c("text", "Name", "名称", req=1), "kind": c("text", "Kind", "类型", o=kinds), "place": c("text", "Place", "地点"), "status": c("text", "Status", "状态", o=st, d=FREE, req=1), "bought": c("date", "Bought", "购买日期"), "price": c("money", "Price", "价格", min=0), "every_days": c("integer", "Service every (days)", "保养间隔（天）", min=1)}, eq, key="tag", title="name", sort="tag")
    a.table("jobs", ("Service jobs", "保养任务"), ("job", "保养任务"), {"id": c("integer", "No.", "编号"), "tag": tag, "what": c("text", "What", "内容", req=1), "due": c("date", "Due", "到期", req=1), "status": c("text", "Status", "状态", o=js, d=P1, req=1), "done_on": c("date", "Done on", "完成日期", stamp={"when": "status", "in": [P2]}), "cost": c("money", "Cost", "费用", min=0), "by": c("text", "Who", "执行人", d="me")}, jobs, key="id", title="what", sort="due")
    a.table("loans", ("Loans", "借用"), ("loan", "借用"), {"id": c("integer", "No.", "编号"), "tag": tag, "person": c("text", "Person", "借用人", d="me", req=1), "taken": c("date", "Taken", "借出", d="today", req=1), "back_by": c("date", "Back by", "应还", req=1, after="taken"), "returned": c("date", "Returned", "已还", after="taken")}, loans, key="id", sort="taken", sort_dir="desc")
    a.q("now_", f"SELECT COUNT(*) FILTER (WHERE status <> '{GONE}') AS items, COUNT(*) FILTER (WHERE status = '{FIX}') AS in_repair, TOTAL(price) FILTER (WHERE status <> '{GONE}') AS worth FROM equipment", "equipment now", grain=[])
    a.q("care", f"SELECT COUNT(*) FILTER (WHERE status = '{P1}' AND due < date('now')) AS late, COUNT(*) FILTER (WHERE status = '{P1}' AND due BETWEEN date('now') AND date('now', '+30 day')) AS soon FROM jobs", "service due", grain=[])
    a.q("next_", f"SELECT j.id, j.due, e.name, j.tag, j.what, j.by FROM jobs j JOIN equipment e ON e.tag = j.tag WHERE j.status = '{P1}' ORDER BY j.due LIMIT 15", "the next service jobs")
    a.q("out_", "SELECT l.id, e.name, l.person, l.back_by, CASE WHEN l.back_by < date('now') THEN '" + L("Late", "逾期") + "' ELSE '" + L("On loan", "借出中") + "' END AS state FROM loans l JOIN equipment e ON e.tag = l.tag WHERE l.returned IS NULL OR l.returned = '' ORDER BY l.back_by", "what is on loan")
    a.q("cost", "SELECT substr(done_on, 1, 7) AS month, SUM(cost) AS cost FROM jobs WHERE cost IS NOT NULL AND done_on <> '' GROUP BY month ORDER BY month", "service cost per month", grain=["month"])
    a.q("dear", "SELECT e.tag, e.name || ' ' || e.tag AS item, SUM(j.cost) AS cost FROM jobs j JOIN equipment e ON e.tag = j.tag WHERE j.cost IS NOT NULL GROUP BY e.tag, item ORDER BY cost DESC LIMIT 8", "the items that cost most", grain=["tag"])
    a.q("cal", f"SELECT j.id, j.due, e.name || ': ' || j.what AS title, CASE WHEN j.status = '{P2}' THEN '{P2}' WHEN j.due < date('now') THEN '{L('Late', '逾期')}' ELSE '{P1}' END AS state FROM jobs j JOIN equipment e ON e.tag = j.tag", "service jobs on the calendar")
    A, B = ("Equipment", "设备"), ("Care", "保养")
    M = {"cost": ("Cost", "费用")}
    a.screen("home", "Overview", "总览", A, a.kpis(a.k("Items", "设备数", "now_", "items"), a.k("Bought for", "购置总价", "now_", "worth", "money", good="none"), a.k("In repair", "维修中", "now_", "in_repair", good="down"), a.k("Service overdue", "保养逾期", "care", "late", good="down"), a.k("Service in the next thirty days", "三十天内要保养", "care", "soon", good="none")),
             a.w("table", ("Next service", "下一批保养"), query="next_", width=2, link={"table": "jobs", "key": "id"}, columns=["due", "name", "what", "by"], labels={"name": ("Item", "设备")}), a.w("table", ("On loan", "借出的设备"), query="out_", width=2, link={"table": "loans", "key": "id"}, columns=["name", "person", "back_by", "state"], labels={"name": ("Item", "设备"), "state": ("State", "状态")}), a.w("chart", ("Service cost per month", "每月保养费用"), query="cost", chart="bar", x="month", y="cost", format="money", labels=M), a.w("chart", ("What costs most", "哪些设备最花钱"), query="dear", chart="hbar", x="item", y="cost", format="money", labels=M))
    a.screen("board", "By state", "按状态", A, a.w("board", ("Equipment", "设备"), table="equipment", group="status", card=["tag", "kind", "place"]))
    a.screen("list", "All equipment", "全部设备", A, a.w("records", table="equipment"))
    a.screen("calendar", "Service calendar", "保养日历", B, a.w("calendar", query="cal", date="due", title_col="title", color="state", colors={P2: "good", L("Late", "逾期"): "bad", P1: "c0"}, link={"table": "jobs", "key": "id"}, add="jobs", add_date="due"))
    a.screen("jobs", "Service jobs", "保养任务", B, a.w("records", table="jobs"))
    a.screen("loans", "Loans", "借用登记", B, a.w("form", ("Lend something", "登记借用"), table="loans", width=1, fields=["tag", "person", "taken", "back_by"], submit=("Lend", "借出")), a.w("records", ("All loans", "全部借用"), table="loans", width=3))
    a.check("each item is in one state", f"SELECT COUNT(*) = COUNT(*) FILTER (WHERE status IN ({', '.join(repr(s) for s in st)})) AS ok FROM equipment")
    return a.done()
