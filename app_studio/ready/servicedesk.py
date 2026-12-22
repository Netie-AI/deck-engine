"""Service desk: requests with a promised date, equipment, answers people can find, and the figures of the desk."""
from ._dsl import App

ABOUT = ("Requests with promised dates, equipment, ready answers and the desk's figures", "工单与时限、设备、常见解答和服务指标")


def build(lang):
    a = App(lang, ("Service desk", "服务台"), ABOUT, accent="#7c3aed", seed=5)
    L, r, c = a.L, a.r, a.c
    NEW, WORK, WAIT, DONE = st = [L("New", "新建"), L("In progress", "处理中"), L("Waiting", "等待中"), L("Solved", "已解决")]
    HI, MID, LO = pr = [L("High", "高"), L("Normal", "中"), L("Low", "低")]
    cat = [L("Network", "网络"), L("Accounts", "账号"), L("Hardware", "硬件"), L("Software", "软件"), L("Rooms", "会议室")]
    what = {0: [("Wi-Fi drops in the hall", "大厅 Wi-Fi 掉线"), ("VPN will not connect", "VPN 连不上")], 1: [("Password reset", "重置密码"), ("Access to the shared folder", "共享文件夹权限")], 2: [("Laptop battery empties fast", "笔记本电池不耐用"), ("Printer jams", "打印机卡纸")],
            3: [("Spreadsheet closes by itself", "表格软件闪退"), ("Update asks for a licence", "更新要求许可证")], 4: [("Screen in room B stays black", "B 会议室屏幕不亮"), ("Microphone is too quiet", "麦克风声音太小")]}
    team = a.people[:4]
    days = {HI: 1, MID: 3, LO: 7}
    ts = []
    for i in range(90):
        op = -120 + int(i * 1.34)
        k, p = a.pick(range(5), [3, 5, 4, 3, 2]), a.pick(pr, [2, 5, 3])
        done = op < -8 or r.random() < .35
        took = max(0, a.pick([0, 1, 1, 2, 3, 5, 8]) if p != HI else a.pick([0, 0, 1, 1, 2]))
        ts.append({"no": f"SR-{3001 + i}", "title": L(*a.pick(what[k])), "category": cat[k], "priority": p, "status": DONE if done else a.pick([NEW, WORK, WORK, WAIT]), "asked_by": a.pick(a.people), "owner": a.pick(team), "opened": a.day(op), "due": a.day(op + days[p]),
                   "solved": a.day(min(0, op + took)) if done else "", "score": a.pick([2, 3, 4, 4, 5, 5]) if done and i % 3 else "", "asset_no": f"A-{101 + a.pick(range(16))}" if k == 2 else ""})
    assets = [{"no": f"A-{101 + i}", "name": L(*n), "kind": L(*k), "user": a.pick(a.people), "bought": a.day(-1300 + i * 70), "warranty": a.day(-1300 + i * 70 + 1095)} for i, (n, k) in enumerate([(("Laptop fourteen inch", "十四寸笔记本"), ("Laptop", "笔记本")), (("Laptop sixteen inch", "十六寸笔记本"), ("Laptop", "笔记本")), (("Hall printer", "大厅打印机"), ("Printer", "打印机")), (("Meeting screen", "会议屏"), ("Screen", "屏幕"))] * 4)]
    ans = [{"id": i + 1, "title": L(*t), "category": cat[k], "answer": L(*b), "used": u} for i, (t, k, b, u) in enumerate([
        (("Reset your password", "怎么重置密码"), 1, ("Open the sign-in page, press Forgot password, and follow the mail. Nothing arrives? Look in junk, then open a request.", "打开登录页，点「忘记密码」，按邮件操作。没收到邮件先看垃圾箱，再提工单。"), 41),
        (("Connect to the VPN", "怎么连接 VPN"), 0, ("Close the client, check that the clock of the laptop is right, open it again and choose the nearest place.", "先退出客户端，确认电脑时间正确，再打开并选择最近的节点。"), 28),
        (("Clear a paper jam", "打印机卡纸"), 2, ("Open the back door first, pull the paper slowly with both hands, close the door and wait for the green light.", "先打开后盖，双手慢慢抽出纸张，合上后盖等绿灯亮。"), 17),
        (("Room screen stays black", "会议室屏幕不亮"), 4, ("Hold the power key of the screen for a few seconds, then choose the input of the cable in your hand.", "长按屏幕电源键几秒，再选择你所用线缆的输入口。"), 9)])]
    a.table("requests", ("Requests", "工单"), ("request", "工单"), {"no": c("text", "Request", "工单号", req=1), "title": c("text", "What is wrong", "问题", req=1), "category": c("text", "Area", "类别", o=cat, req=1), "priority": c("text", "Priority", "优先级", o=pr, d=MID, req=1), "status": c("text", "Status", "状态", o=st, d=NEW, req=1),
            "asked_by": c("text", "Asked by", "提出人", d="me", req=1), "owner": c("text", "Handled by", "处理人"), "opened": c("date", "Opened", "提出日期", d="today", req=1), "due": c("date", "Promised for", "承诺日期", req=1, after="opened"), "solved": c("date", "Solved", "解决日期", stamp={"when": "status", "in": [DONE]}, after="opened"),
            "score": c("integer", "Score given", "满意度", min=1, max=5), "asset_no": c("text", "Equipment", "设备", ref="assets")}, ts, key="no", title="title", sort="opened", sort_dir="desc")
    a.table("assets", ("Equipment", "设备"), ("item", "设备"), {"no": c("text", "Tag", "标签号", req=1), "name": c("text", "Item", "设备", req=1), "kind": c("text", "Kind", "类型"), "user": c("text", "Used by", "使用人"), "bought": c("date", "Bought", "购买日期"), "warranty": c("date", "Warranty until", "保修至", after="bought")}, assets, key="no", title="name", sort="no")
    a.table("answers", ("Ready answers", "常见解答"), ("answer", "解答"), {"id": c("integer", "No.", "编号"), "title": c("text", "Question", "问题", req=1), "category": c("text", "Area", "类别", o=cat), "answer": c("text", "Answer", "解答", req=1, long=True), "used": c("integer", "Times used", "使用次数", d=0, min=0)}, ans, key="id", title="title", sort="used", sort_dir="desc")
    a.filter("owner", "Handled by", "处理人", options_sql="SELECT DISTINCT owner FROM requests WHERE owner <> '' ORDER BY 1", column="owner")
    o = "(:owner IS NULL OR owner = :owner)"
    a.q("now_", f"SELECT COUNT(*) FILTER (WHERE status <> '{DONE}') AS open_now, COUNT(*) FILTER (WHERE status <> '{DONE}' AND due < date('now')) AS late, COUNT(*) FILTER (WHERE solved > date('now', '-30 day')) AS solved, COUNT(*) FILTER (WHERE solved > date('now', '-60 day') AND solved <= date('now', '-30 day')) AS solved_before FROM requests WHERE {o}", "the desk now", grain=[])
    a.q("kept", f"SELECT ROUND(1.0 * COUNT(*) FILTER (WHERE solved <= due) / NULLIF(COUNT(*) FILTER (WHERE solved IS NOT NULL AND solved <> ''), 0), 3) AS on_time_rate, ROUND(AVG(score), 2) AS avg_score FROM requests WHERE {o}", "promises kept and the average score", grain=[], unweighted=["avg_score"])
    a.q("due_now", f"SELECT no, due, title, priority, owner, status FROM requests WHERE status <> '{DONE}' AND {o} ORDER BY due, no", "open requests, the most urgent first")
    a.q("flow", f"WITH w AS (SELECT strftime('%Y-W%W', opened) AS week, 1 AS o, 0 AS s FROM requests WHERE {o} UNION ALL SELECT strftime('%Y-W%W', solved), 0, 1 FROM requests WHERE solved <> '' AND {o}) SELECT week, SUM(o) AS opened, SUM(s) AS solved FROM w GROUP BY week ORDER BY week", "opened and solved per week", grain=["week"])
    a.q("areas", f"SELECT category, COUNT(*) AS requests, COUNT(*) FILTER (WHERE solved > due) AS late FROM requests WHERE {o} GROUP BY category ORDER BY requests DESC", "requests per area", grain=["category"])
    a.q("people", f"SELECT owner, COUNT(*) FILTER (WHERE status <> '{DONE}') AS open_now, COUNT(*) FILTER (WHERE status = '{DONE}') AS solved FROM requests GROUP BY owner ORDER BY open_now DESC", "load per person", grain=["owner"])
    a.q("trouble", "SELECT a.no, a.name, a.user, a.warranty, COUNT(q.no) AS requests FROM assets a JOIN requests q ON q.asset_no = a.no GROUP BY a.no, a.name, a.user, a.warranty ORDER BY requests DESC LIMIT 8", "equipment with the most requests", grain=["no"])
    a.q("cal", f"SELECT no, due, title, priority FROM requests WHERE status <> '{DONE}' AND {o}", "promised dates of open requests")
    M = {"opened": ("Opened", "新增"), "solved": ("Solved", "解决"), "requests": ("Requests", "工单数"), "late": ("Solved late", "超期解决"), "open_now": ("Open now", "未解决")}
    D, W_, K = ("Desk", "服务台"), ("Work", "处理"), ("Know-how", "知识与设备")
    a.screen("desk", "Dashboard", "看板", D, a.kpis(a.k("Open now", "未解决", "now_", "open_now", good="down"), a.k("Past the promised date", "已超期", "now_", "late", good="down"), a.k("Solved in the last thirty days", "近三十天解决", "now_", "solved", compare="solved_before", compare_label=("the thirty before", "再前三十天")), a.k("Promises kept", "按时解决率", "kept", "on_time_rate", "percent"), a.k("Average of scores", "满意度平均", "kept", "avg_score", "number")),
             a.w("chart", ("Opened and solved per week", "每周新增与解决"), query="flow", chart="line", x="week", y=["opened", "solved"], labels=M), a.w("chart", ("Requests per area", "各类工单"), query="areas", chart="hbar", x="category", y="requests", labels=M), a.w("table", ("Do these first", "先处理这些"), query="due_now", width=4, limit=12, link={"table": "requests", "key": "no"}, columns=["due", "title", "priority", "owner", "status"]))
    a.screen("new", "Ask for help", "提交工单", D, a.w("form", ("What do you need?", "你需要什么帮助？"), table="requests", width=2, fields=["title", "category", "priority", "asked_by", "due"], submit=("Send", "提交")), a.w("table", ("Perhaps the answer is here", "先看看有没有现成答案"), query="faq", width=2, columns=["title", "answer"], link={"table": "answers", "key": "id"}))
    a.q("faq", "SELECT id, title, answer FROM answers ORDER BY used DESC", "ready answers, the most used first")
    a.screen("board", "Board", "工单看板", W_, a.w("board", ("Move a card when the state changes", "状态变了就拖动"), table="requests", group="status", card=["priority", "owner", "due"]))
    a.screen("dates", "Promised dates", "时限日历", W_, a.w("calendar", query="cal", date="due", title_col="title", color="priority", colors={HI: "bad", MID: "warn", LO: "good"}, link={"table": "requests", "key": "no"}))
    a.screen("all", "All requests", "全部工单", W_, a.w("records", table="requests"))
    a.screen("load", "Load per person", "人员负荷", W_, a.w("chart", ("Open and solved per person", "每人未解决与已解决"), query="people", chart="bar", x="owner", y=["open_now", "solved"], labels=M, width=4))
    a.screen("answers", "Ready answers", "常见解答", K, a.w("records", table="answers"))
    a.screen("assets", "Equipment", "设备", K, a.w("chart", ("Which equipment asks most", "哪台设备报修最多"), query="trouble", chart="hbar", x="no", y="requests", labels=M, width=4), a.w("records", table="assets"))
    a.check("every request is open or solved", f"SELECT COUNT(*) = COUNT(*) FILTER (WHERE status = '{DONE}') + COUNT(*) FILTER (WHERE status <> '{DONE}') AS ok FROM requests")
    return a.done()
