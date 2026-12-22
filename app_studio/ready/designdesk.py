"""Design desk: requests with a clear brief, rounds of feedback, a content calendar, brand parts and a check list before release."""
from ._dsl import App

ABOUT = ("Design requests, feedback rounds, content calendar, brand parts and a release check", "设计需求、反馈轮次、内容日历、品牌素材和发布检查")


def build(lang):
    a = App(lang, ("Design desk", "设计工作台"), ABOUT, accent="#c026d3", seed=19)
    L, r, c = a.L, a.r, a.c
    B1, B2, B3, B4, B5 = st = [L("Brief", "需求"), L("Sketch", "草稿"), L("Feedback", "反馈中"), L("Final", "定稿"), L("Released", "已发布")]
    kinds = [L("Poster", "海报"), L("Slides", "胶片"), L("Web page", "网页"), L("Video", "视频"), L("3D view", "3D 效果图")]
    ch = [L("Notice board", "公告栏"), L("Newsletter", "简报"), L("Website", "官网"), L("Social", "社交媒体")]
    pk = [L("Colour", "颜色"), L("Font", "字体"), L("Picture style", "图片风格"), L("Word use", "用词")]
    nm = [("Safety week", "安全周"), ("New canteen", "新食堂"), ("Open day", "开放日"), ("Year review", "年度回顾"), ("Hiring drive", "招聘季"), ("Data room tour", "机房参观"), ("Holiday hours", "假期安排"), ("Course launch", "课程上线"), ("Bike to work", "骑行上班"), ("Partner day", "伙伴日"), ("Service promise", "服务承诺"), ("Energy savings", "节能成果")]
    rq = [{"id": i + 1, "title": L(*n), "kind": kinds[i % 5], "asked_by": a.people[i % 6], "designer": a.people[(i + 2) % 3], "goal": L("People should know what to do after five seconds", "看五秒就知道要做什么"), "reader": a.pick([L("All staff", "全体员工"), L("Customers", "客户"), L("New joiners", "新员工")]), "must_say": L("What, when, where, whom to ask", "什么事、何时、何地、找谁"), "size": a.pick(["A3", "16:9", "9:16", "1:1"]),
           "asked": a.day(-70 + i * 6), "due": a.day(-52 + i * 7), "status": B5 if i < 6 else st[a.pick([3, 2, 1])] if i < 9 else st[a.pick([0, 1])], "released": a.day(-54 + i * 7 + a.pick([-1, 0, 2])) if i < 6 else ""} for i, n in enumerate(nm)]
    fb = []
    for x in rq[:9]:
        for k in range(a.pick([1, 2, 3])):
            fb.append({"id": len(fb) + 1, "request": x["id"], "round": k + 1, "by": a.pick(a.people), "date": a.day(-60 + x["id"] * 6 + k * 2), "remark": a.pick([L("The date must be larger", "日期要更大"), L("Too many words at the top", "上面字太多"), L("Use the calmer blue", "换成柔和一点的蓝"), L("Faces are cut off", "人脸被裁掉了")]), "solved": "1" if x["id"] < 7 or k == 0 else "0"})
    cal = [{"id": i + 1, "title": L(*nm[i % 12]), "channel": ch[i % 4], "day": a.day(-20 + i * 3), "text": "", "request": i % 12 + 1} for i in range(16)]
    parts = [{"id": i + 1, "name": L(*n), "kind": pk[k], "value": L(*v), "rule": L(*u)} for i, (n, k, v, u) in enumerate([(("Deep blue", "深蓝"), 0, ("#12355B", "#12355B"), ("Titles and large areas", "标题和大面积")), (("Warm sand", "暖沙"), 0, ("#F2E8D5", "#F2E8D5"), ("Backgrounds, never for text", "只做背景，不做文字")), (("Signal orange", "信号橙"), 0, ("#E4572E", "#E4572E"), ("One thing per page", "一页只用在一处")),
             (("Headline", "标题字体"), 1, ("Bold sans, two sizes at most", "粗黑体，最多两种字号"), ("Six words or fewer", "十二个字以内")), (("Photos", "照片"), 2, ("Real places, daylight, people at work", "真实场景、自然光、工作中的人"), ("No stock handshakes", "不用摆拍握手")), (("Tone", "语气"), 3, ("Short, direct, friendly", "短、直接、友好"), ("Say what to do first", "先说要做什么"))])]
    steps = [("Every name, date and number was read aloud against the brief", "人名、日期、数字逐个对着需求念过"), ("The first glance shows what it is about", "第一眼能看出是什么事"), ("Text is readable at arm's length", "一臂远能看清文字"), ("Contrast of text and background is strong", "文字和背景对比足够"), ("Nothing overlaps, nothing is cut off", "没有重叠，没有被裁掉"), ("Pictures may be used, the source is noted", "图片可以使用，来源已记下"), ("A person outside the team understood it", "组外的人看懂了")]
    chk = [{"id": i + 1, "request": q, "step": L(*s), "done": "1" if q == 7 and i % 7 < 5 else "1" if q < 7 else "0"} for i, (q, s) in enumerate((q, s) for q in (6, 7, 8) for s in steps)]
    a.table("requests", ("Requests", "设计需求"), ("request", "需求"), {"id": c("integer", "No.", "编号"), "title": c("text", "Title", "标题", req=1), "kind": c("text", "Kind", "类型", o=kinds, req=1), "asked_by": c("text", "Asked by", "提出人", d="me", req=1), "designer": c("text", "Designer", "设计师"), "goal": c("text", "What should it achieve", "要达到什么", req=1, long=True), "reader": c("text", "Who reads it", "给谁看", req=1), "must_say": c("text", "What it must say", "必须写上的", long=True), "size": c("text", "Size", "尺寸"),
            "asked": c("date", "Asked on", "提出日期", d="today"), "due": c("date", "Due", "截止", req=1, after="asked"), "status": c("text", "Status", "阶段", o=st, d=B1, req=1), "released": c("date", "Released", "发布日期", stamp={"when": "status", "in": [B5]})}, rq, key="id", title="title", sort="due", sort_dir="desc")
    rq_ = c("integer", "Request", "需求", ref="requests", req=1)
    a.table("feedback", ("Feedback", "反馈"), ("remark", "反馈"), {"id": c("integer", "No.", "编号"), "request": rq_, "round": c("integer", "Round", "轮次", d=1, min=1, req=1), "by": c("text", "By", "谁提的", d="me"), "date": c("date", "Date", "日期", d="today"), "remark": c("text", "Remark", "意见", req=1, long=True), "solved": c("boolean", "Solved", "已处理", d=False)}, fb, key="id", title="remark", sort="date", sort_dir="desc")
    a.table("posts", ("Content plan", "内容计划"), ("post", "内容"), {"id": c("integer", "No.", "编号"), "title": c("text", "Title", "标题", req=1), "channel": c("text", "Channel", "渠道", o=ch, req=1), "day": c("date", "Day", "日期", req=1), "text": c("text", "Text", "文案", long=True), "request": c("integer", "Design", "设计", ref="requests")}, cal, key="id", title="title", sort="day")
    a.table("brand", ("Brand parts", "品牌素材"), ("brand part", "品牌素材"), {"id": c("integer", "No.", "编号"), "name": c("text", "Name", "名称", req=1), "kind": c("text", "Kind", "类别", o=pk, req=1), "value": c("text", "Value", "取值", req=1), "rule": c("text", "Rule", "用法", long=True)}, parts, key="id", title="name")
    a.table("release_checks", ("Release check", "发布检查"), ("check", "检查项"), {"id": c("integer", "No.", "编号"), "request": rq_, "step": c("text", "Check", "检查项", req=1), "done": c("boolean", "Done", "已检查", d=False)}, chk, key="id", title="step")
    a.q("now_", f"SELECT COUNT(*) FILTER (WHERE status <> '{B5}') AS open_now, COUNT(*) FILTER (WHERE status <> '{B5}' AND due < date('now')) AS late, COUNT(*) FILTER (WHERE status = '{B5}') AS released, ROUND(1.0 * COUNT(*) FILTER (WHERE status = '{B5}' AND released <= due) / NULLIF(COUNT(*) FILTER (WHERE status = '{B5}'), 0), 3) AS on_time_rate FROM requests", "the desk now", grain=[])
    a.q("open_fb", "SELECT f.id, q.title, f.round, f.remark, f.by FROM feedback f JOIN requests q ON q.id = f.request WHERE NOT f.solved ORDER BY f.date", "remarks still to solve")
    a.q("rounds", "SELECT q.title, MAX(f.round) AS rounds FROM feedback f JOIN requests q ON q.id = f.request GROUP BY q.id, q.title ORDER BY rounds DESC", "rounds of feedback per request", grain=["title"])
    a.q("kinds", "SELECT kind, COUNT(*) AS requests FROM requests GROUP BY kind ORDER BY requests DESC", "requests per kind", grain=["kind"])
    a.q("cal", "SELECT id, day, title || '  ' || channel AS title, channel FROM posts", "posts on the calendar")
    a.q("ready", "SELECT q.id, q.title, COUNT(*) AS checks_all, COUNT(*) FILTER (WHERE k.done) AS checks_done FROM release_checks k JOIN requests q ON q.id = k.request GROUP BY q.id, q.title ORDER BY q.id", "checks done per request", grain=["id"])
    A, B, C_ = ("Requests", "需求"), ("Publish", "发布"), ("Brand", "品牌")
    M = {"rounds": ("Rounds", "轮次"), "requests": ("Requests", "需求数"), "checks_all": ("Checks", "检查项"), "checks_done": ("Done", "已完成"), "title": ("Request", "需求")}
    a.screen("home", "Overview", "总览", A, a.kpis(a.k("Open", "进行中", "now_", "open_now"), a.k("Late", "已逾期", "now_", "late", good="down"), a.k("Released", "已发布", "now_", "released"), a.k("Released on time", "按时发布率", "now_", "on_time_rate", "percent")), a.w("table", ("Remarks to solve", "待处理的反馈"), query="open_fb", width=2, link={"table": "feedback", "key": "id"}, columns=["title", "round", "remark", "by"], labels=M), a.w("chart", ("Rounds of feedback", "反馈轮次"), query="rounds", chart="hbar", x="title", y="rounds", labels=M))
    a.screen("ask", "New request", "提需求", A, a.w("form", ("Tell the designer", "告诉设计师"), table="requests", width=4, fields=["title", "kind", "goal", "reader", "must_say", "size", "due", "asked_by"], submit=("Send the brief", "提交需求")), intro=("A good brief saves a round: say who reads it and what they should do next.", "说清给谁看、看完要做什么，能少改一轮。"))
    a.screen("board", "Board", "设计看板", A, a.w("board", ("From brief to release", "从需求到发布"), table="requests", group="status", card=["kind", "designer", "due"]))
    a.screen("feedback", "Feedback", "反馈记录", A, a.w("records", table="feedback"))
    a.screen("calendar", "Content calendar", "内容日历", B, a.w("calendar", query="cal", date="day", title_col="title", color="channel", colors={x: f"c{i}" for i, x in enumerate(ch)}, link={"table": "posts", "key": "id"}, add="posts", add_date="day"))
    a.screen("check", "Release check", "发布检查", B, a.w("table", ("Ready to go?", "可以发布了吗"), query="ready", link={"table": "requests", "key": "id"}, columns=["title", "checks_done", "checks_all"], labels=M), a.w("records", ("Every check", "逐项检查"), table="release_checks"))
    a.screen("brand", "Brand parts", "品牌素材", C_, a.w("records", table="brand"))
    a.check("no more checks are done than there are", "SELECT COUNT(*) FILTER (WHERE done) <= COUNT(*) AS ok FROM release_checks")
    return a.done()
