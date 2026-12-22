"""Goals and key results: what each team wants, how far it is, weekly check-ins."""
from ._dsl import App

ABOUT = ("Goals, key results and weekly check-ins", "目标、关键结果与每周进展")


def build(lang):
    a = App(lang, ("Goals and key results", "目标与关键结果 OKR"), ABOUT, accent="#15803d", seed=4)
    L, r, c = a.L, a.r, a.c
    teams = [L("Company", "公司"), L("Delivery", "交付"), L("Sales", "销售"), L("Engineering", "研发")]
    G, Y, R = cf = [L("On track", "正常"), L("At risk", "有风险"), L("Off track", "落后")]
    gl = [{"id": i + 1, "goal": L(*g), "team": teams[t], "owner": a.people[i % 6], "why": L(*w)} for i, (g, t, w) in enumerate([(("Customers recommend us", "客户愿意推荐我们"), 0, ("Half of new work comes from them", "一半新业务来自老客户")), (("Hand over without open points", "交付零遗留"), 1, ("Open points cost us a month each", "每个遗留问题拖一个月")), (("Win larger work", "拿下更大的项目"), 2, ("Small jobs keep us busy, not healthy", "小单忙而不赚")), (("Ship every week", "每周发布一次"), 3, ("Small steps break less", "小步快走，少出错"))])]
    K = [(1, ("Score given by customers", "客户评分"), 3.9, 4.6, 4.3, ("points", "分")), (1, ("Customers who bring another", "带来新客户的客户"), 4, 15, 9, ("customers", "家")), (2, ("Hand-overs with no open point", "零遗留交付次数"), 2, 12, 5, ("hand-overs", "次")), (2, ("Days from ready to signed", "从完工到签字的天数"), 21, 7, 16, ("days", "天")),
         (3, ("Average size of a deal", "平均单额"), 18, 40, 37, ("thousand", "千元")), (3, ("Visits to large customers", "大客户拜访"), 0, 30, 24, ("visits", "次")), (4, ("Releases this half-year", "本半年发布次数"), 0, 26, 21, ("releases", "次")), (4, ("Hours a fix takes", "修复用时"), 48, 8, 19, ("hours", "小时"))]
    kr = [{"id": i + 1, "goal_id": g, "name": L(*n), "start_value": s, "target_value": t, "now_value": v, "unit": L(*u), "owner": a.people[(i + 1) % 6], "confidence": R if i == 2 else Y if i in (1, 3) else G} for i, (g, n, s, t, v, u) in enumerate(K)]
    ci = [{"id": i * 8 + k + 1, "kr_id": k + 1, "date": a.day(-7 * (9 - i)), "value": round(x["start_value"] + (x["now_value"] - x["start_value"]) * (i + 1) / 10, 1), "word": a.pick([L("Going as planned", "按计划推进"), L("Waiting for one answer", "等一个答复"), L("Better than hoped", "好于预期"), L("Needs help", "需要支持")]), "by": x["owner"]} for i in range(10) for k, x in enumerate(kr)]
    a.table("goals", ("Goals", "目标"), ("goal", "目标"), {"id": c("integer", "No.", "编号"), "goal": c("text", "Goal", "目标", req=1), "team": c("text", "Team", "团队", o=teams, req=1), "owner": c("text", "Owner", "负责人", d="me", req=1), "why": c("text", "Why it matters", "为什么重要", long=True)}, gl, key="id", title="goal")
    v = lambda en, zh: c("number", en, zh, req=1)      # noqa: E731
    a.table("results", ("Key results", "关键结果"), ("key result", "关键结果"), {"id": c("integer", "No.", "编号"), "goal_id": c("integer", "Goal", "目标", ref="goals", req=1), "name": c("text", "Key result", "关键结果", req=1), "start_value": v("Start", "起点"), "target_value": v("Aim", "目标值"), "now_value": v("Now", "当前值"), "unit": c("text", "Unit", "单位"), "owner": c("text", "Owner", "负责人", d="me", req=1), "confidence": c("text", "Confidence", "信心", o=cf, d=G, req=1)}, kr, key="id", title="name", sort="goal_id")
    a.table("checkins", ("Check-ins", "进展更新"), ("check-in", "进展"), {"id": c("integer", "No.", "编号"), "kr_id": c("integer", "Key result", "关键结果", ref="results", req=1), "date": c("date", "Date", "日期", d="today", req=1), "value": c("number", "Value now", "当前值", req=1), "word": c("text", "In a word", "一句话", long=True), "by": c("text", "By", "谁", d="me")}, ci, key="id", title="word", sort="date", sort_dir="desc")
    a.filter("team", "Team", "团队", options=teams, column="team")
    t = "(:team IS NULL OR g.team = :team)"
    done = "ROUND(MAX(0, MIN(1, 1.0 * (k.now_value - k.start_value) / NULLIF(k.target_value - k.start_value, 0))), 3)"
    a.q("now_", f"SELECT COUNT(*) AS results, COUNT(*) FILTER (WHERE k.confidence = '{G}') AS good, COUNT(*) FILTER (WHERE k.confidence = '{R}') AS off_track, COUNT(*) FILTER (WHERE {done} >= 0.7) AS far FROM results k JOIN goals g ON g.id = k.goal_id WHERE {t}", "key results now", grain=[])
    a.q("list_", f"SELECT k.id, g.goal, k.name, k.start_value, k.now_value, k.target_value, k.unit, {done} AS way_done_pct, k.confidence, k.owner FROM results k JOIN goals g ON g.id = k.goal_id WHERE {t} ORDER BY g.id, k.id", "every key result with how far it is", grain=["id"])
    a.q("bars", f"SELECT k.name, {done} AS way_done FROM results k JOIN goals g ON g.id = k.goal_id WHERE {t} ORDER BY way_done DESC", "how far each result is", grain=["name"])
    a.q("news", f"SELECT x.date, k.name || ': ' || x.value || ' ' || COALESCE(k.unit, '') AS title, x.word || '  ' || COALESCE(x.by, '') AS body FROM checkins x JOIN results k ON k.id = x.kr_id JOIN goals g ON g.id = k.goal_id WHERE {t} ORDER BY x.date DESC, x.id DESC LIMIT 12", "latest check-ins")
    a.q("quiet", f"SELECT k.id, k.name, k.owner, (SELECT MAX(date) FROM checkins x WHERE x.kr_id = k.id) AS last_word FROM results k JOIN goals g ON g.id = k.goal_id WHERE {t} ORDER BY last_word", "the last check-in of each result", grain=["id"])
    a.q("conf", f"SELECT g.team, COUNT(*) FILTER (WHERE k.confidence = '{G}') AS good, COUNT(*) FILTER (WHERE k.confidence = '{Y}') AS risk, COUNT(*) FILTER (WHERE k.confidence = '{R}') AS off_track FROM results k JOIN goals g ON g.id = k.goal_id WHERE {t} GROUP BY g.team ORDER BY g.team", "confidence per team", grain=["team"])
    M = {"way_done_pct": ("Way done", "完成度"), "way_done": ("Way done", "完成度"), "good": (cf[0], cf[0]), "risk": (cf[1], cf[1]), "off_track": (cf[2], cf[2]), "last_word": ("Last check-in", "最近更新")}
    a.screen("home", "How far are we", "进展总览", None, a.kpis(a.k("Key results", "关键结果数", "now_", "results"), a.k("On track", "正常", "now_", "good"), a.k("Most of the way done", "已完成大半", "now_", "far"), a.k("Off track", "落后", "now_", "off_track", good="down")), a.w("chart", ("Way done", "完成度"), query="bars", chart="hbar", x="name", y="way_done", format="percent", labels=M), a.w("timeline", ("Latest check-ins", "最近进展"), query="news", body="body"),
             a.w("table", ("Every key result", "全部关键结果"), query="list_", link={"table": "results", "key": "id"}, columns=["goal", "name", "start_value", "now_value", "target_value", "unit", "way_done_pct", "confidence"], formats={"way_done_pct": "percent"}, labels=M))
    a.screen("checkin", "Weekly check-in", "每周更新", None, a.w("form", ("Say where it stands", "更新进展"), table="checkins", width=2, submit=("Check in", "更新")), a.w("table", ("Who has been quiet", "谁好久没更新"), query="quiet", width=2, link={"table": "results", "key": "id"}, columns=["name", "owner", "last_word"], labels=M))
    a.screen("board", "Confidence", "信心看板", None, a.w("board", ("Move a result when your confidence changes", "信心变了就拖动"), table="results", group="confidence", card=["now_value", "target_value", "owner"]), a.w("chart", ("Confidence per team", "各团队信心"), query="conf", chart="stacked", x="team", y=["good", "risk", "off_track"], labels=M, width=4))
    a.screen("goals", "Goals", "目标", None, a.w("records", table="goals"), a.w("records", ("Key results", "关键结果"), table="results"))
    a.check("every key result belongs to a goal", "SELECT COUNT(*) = 0 AS ok FROM results WHERE goal_id NOT IN (SELECT id FROM goals)")
    return a.done()
