"""Bookings: rooms, cars and equipment on one calendar, clashes shown, use per place."""
from ._dsl import App

ABOUT = ("Rooms, cars and equipment on one calendar, with clashes shown", "会议室、车辆、设备统一预约，冲突会标出来")


def build(lang):
    a = App(lang, ("Bookings", "预约"), ABOUT, accent="#0891b2", seed=8)
    L, r, c = a.L, a.r, a.c
    kinds = [L("Room", "会议室"), L("Car", "车辆"), L("Equipment", "设备")]
    AM, PM, DAY = parts = [L("Morning", "上午"), L("Afternoon", "下午"), L("Whole day", "全天")]
    ASK, OK, OFF = st = [L("Asked", "待确认"), L("Confirmed", "已确认"), L("Cancelled", "已取消")]
    th = [{"id": i + 1, "name": L(*n), "kind": kinds[k], "seats": s, "place": L(*p)} for i, (n, k, s, p) in enumerate([(("Harbour room", "海港厅"), 0, 12, ("Second floor", "二楼")), (("Garden room", "花园厅"), 0, 6, ("Second floor", "二楼")), (("Training hall", "培训厅"), 0, 40, ("Ground floor", "一楼")), (("White van", "白色厢车"), 1, 3, ("Car park", "停车场")), (("Projector", "投影仪"), 2, "", ("Reception", "前台"))])]
    why = [L("Weekly meeting", "周例会"), L("Customer visit", "客户来访"), L("Interview", "面试"), L("Workshop", "工作坊"), L("Site trip", "去现场")]
    bk, taken = [], set()
    for i in range(120):
        d, t, p = -75 + int(i * .85), a.pick(th)["id"], a.pick(parts, [4, 4, 2])
        spots = {(d, t, x) for x in ((AM, PM) if p == DAY else (p,))}
        if spots & taken and i != 95:
            continue
        s = a.pick([OK, OK, OK, ASK]) if d > 0 else a.pick([OK] * 9 + [OFF])
        if s != OFF:
            taken |= spots
        bk.append({"id": len(bk) + 1, "thing": t, "day": a.day(d), "part": p, "person": a.pick(a.people), "why": a.pick(why), "status": s})
    x = next(b for b in bk if b["day"] > a.day(1) and b["status"] == OK)          # one clash to show how it looks
    bk.append({**x, "id": len(bk) + 1, "person": a.people[5], "part": DAY, "status": ASK})
    a.table("things", ("Things to book", "可预约资源"), ("thing", "资源"), {"id": c("integer", "No.", "编号"), "name": c("text", "Name", "名称", req=1, uniq=1), "kind": c("text", "Kind", "类型", o=kinds, req=1), "seats": c("integer", "Seats", "座位", min=0), "place": c("text", "Place", "地点")}, th, key="id", title="name")
    a.table("bookings", ("Bookings", "预约"), ("booking", "预约"), {"id": c("integer", "No.", "编号"), "thing": c("integer", "What", "预约什么", ref="things", req=1), "day": c("date", "Day", "日期", d="today", req=1), "part": c("text", "When", "时段", o=parts, d=AM, req=1), "person": c("text", "Who", "预约人", d="me", req=1), "why": c("text", "What for", "用途"), "status": c("text", "Status", "状态", o=st, d=ASK, req=1)}, bk, key="id", title="why", sort="day", sort_dir="desc")
    a.filter("thing", "What", "资源", options_sql="SELECT name FROM things ORDER BY name")
    j, t = "bookings b JOIN things t ON t.id = b.thing", "(:thing IS NULL OR t.name = :thing)"
    clash = f"FROM bookings b JOIN bookings e ON b.thing = e.thing AND b.day = e.day AND b.id < e.id JOIN things t ON t.id = b.thing WHERE b.status <> '{OFF}' AND e.status <> '{OFF}' AND b.day >= date('now') AND (b.part = e.part OR b.part = '{DAY}' OR e.part = '{DAY}')"
    a.q("now_", f"SELECT COUNT(*) FILTER (WHERE b.day = date('now') AND b.status <> '{OFF}') AS today, COUNT(*) FILTER (WHERE b.day > date('now') AND b.status <> '{OFF}') AS coming, COUNT(*) FILTER (WHERE b.status = '{ASK}' AND b.day >= date('now')) AS waiting FROM {j} WHERE {t}", "bookings now", grain=[])
    a.q("clash", f"SELECT b.id, b.day, t.name AS thing_name, b.person || ' (' || b.part || ')' AS first_one, e.person || ' (' || e.part || ')' AS second_one {clash} ORDER BY b.day", "two bookings for the same time")
    a.q("clashes", f"SELECT COUNT(*) AS clashes {clash}", "number of clashes", grain=[])
    a.q("cal", f"SELECT b.id, b.day, t.name || '  ' || b.part AS title, b.status FROM {j} WHERE b.status <> '{OFF}' AND {t}", "bookings on the calendar")
    a.q("use_", f"SELECT t.name, SUM(CASE WHEN b.part = '{DAY}' THEN 1 ELSE 0.5 END) AS days FROM {j} WHERE b.status = '{OK}' AND b.day BETWEEN date('now', '-60 day') AND date('now') GROUP BY t.name ORDER BY days DESC", "days in use", grain=["name"])
    a.q("next_", f"SELECT b.id, b.day, b.part, t.name AS thing_name, b.person, b.why, b.status FROM {j} WHERE b.day >= date('now') AND b.status <> '{OFF}' AND {t} ORDER BY b.day LIMIT 20", "what comes next")
    m = {"thing_name": ("What", "资源"), "first_one": ("First", "先约"), "second_one": ("Second", "后约"), "days": ("Days in use", "使用天数")}
    a.screen("calendar", "Calendar", "预约日历", None, a.w("calendar", query="cal", date="day", title_col="title", color="status", colors={OK: "good", ASK: "warn"}, link={"table": "bookings", "key": "id"}, add="bookings", add_date="day"), a.w("form", ("Book something", "马上预约"), table="bookings", fields=["thing", "day", "part", "person", "why"], width=4, submit=("Book", "预约")))
    a.screen("today", "Today and next", "今天和接下来", None, a.kpis(a.k("Today", "今天", "now_", "today"), a.k("Coming", "之后", "now_", "coming"), a.k("To confirm", "待确认", "now_", "waiting", good="down"), a.k("Clashes", "冲突", "clashes", "clashes", good="down")), a.w("table", ("Booked twice", "重复预约"), query="clash", link={"table": "bookings", "key": "id"}, columns=["day", "thing_name", "first_one", "second_one"], labels=m), a.w("table", ("Next bookings", "接下来的预约"), query="next_", link={"table": "bookings", "key": "id"}, columns=["day", "part", "thing_name", "person", "why", "status"], labels=m))
    a.screen("use", "Use", "使用率", None, a.w("chart", ("Days in use, the last two months", "近两个月使用天数"), query="use_", chart="hbar", x="name", y="days", labels=m, width=4), a.w("records", ("Things to book", "可预约资源"), table="things"))
    a.screen("all", "All bookings", "全部预约", None, a.w("records", table="bookings"))
    a.check("every booking is for something that exists", "SELECT COUNT(*) = 0 AS ok FROM bookings WHERE thing NOT IN (SELECT id FROM things)")
    return a.done()
