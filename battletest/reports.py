"""Weekly reports, minutes and learning summaries through the front page's own code, many times: same shape, all promises kept, no trap taken. Then
"make it look like this one" for Word and Excel samples. Invented data. Needs a connected model.

    python battletest/reports.py out/reports [runs]
"""
import io, json, shutil, sys, tempfile, time, traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / "tests")]
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
import minutes_samples as S
from deck_engine.studio import same
from deck_engine.studio.work import desk
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); N = int(sys.argv[2]) if len(sys.argv) > 2 else 5
store = Path(tempfile.mkdtemp()) / "store"; t0 = time.time()
log = lambda *a: print(round(time.time() - t0), *a, flush=True)
W1 = [("12-14", "港口调度 2.2 回归测试", "测试", "已完成", "执行 126 个用例，发现 9 个缺陷，关闭 7 个", "等报表修复", "吴示例"), ("12-14", "提交工时", "行政", "已完成", "补了上周工时编码", "", ""),
      ("12-15", "安全考试重考", "行政", "已完成", "第二次通过，88 分", "", ""), ("12-15", "200 并发压测", "测试", "进行中", "平均响应 1.8 秒，合同要求 1.5 秒；定位到报表查询没有索引", "索引加好后复测", "吴示例"),
      ("12-16", "液冷机柜培训", "学习", "已完成", "单柜 92 到 100 kW；供液温度先看露点，低于露点会凝露；漏液检测分三级，二级起要停机", "整理成检查表", "周示例"), ("12-17", "客户网络联调", "项目", "延期", "客户只开了一个端口，接口调不通，已发邮件给客户网络组", "催客户", "郑示例"),
      ("12-18", "自动化用例", "测试", "已完成", "40 个回归用例改成每晚自动跑，时间从 180 分钟降到 25 分钟", "教仓储组用", "陈示例")]
W2 = [("12-21", "压测复测", "测试", "已完成", "加索引后 200 并发 1.2 秒，达到合同 1.5 秒", "", "吴示例"), ("12-22", "液冷检查表", "学习", "已完成", "写成一页，周示例看过，改了 2 处", "", "周示例"), ("12-23", "客户网络联调", "项目", "进行中", "端口开了 3 个，还差短信网关", "12-28 再试", "郑示例")]
def daily(rows, plan):
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "12月日报"; ws.append(["工作日期", "任务", "类别", "状态", "工作进展", "下一步计划", "合作对象"])
    for r in rows: ws.append(list(r))
    p = wb.create_sheet("备注"); [p.append([x]) for x in plan]; b = io.BytesIO(); wb.save(b); return b.getvalue()
HEAD = ["姓名：林示例，工号 T0098，团队：质量部测试组", "主管：陈示例；导师：周示例"]
LEARN = """液冷交付经验分享（虚构） 2026-12-16 15:00 线上 主讲：周示例
周示例：今天讲三件事，机房条件、注液、漏液处理。
周示例：先说机房。单柜 92 到 100 kW，地板承重每平方米至少 1200 公斤，很多老机房卡在这里，所以工勘第一天就量承重和层高。
周示例：供液温度不是越低越好。低于露点 2 度以内就会凝露，所以先测机房露点，再定供液温度，一般高 3 度以上。
周示例：注液前要先冲洗，冲洗到电导率低于 5 才能注。上个项目少冲了一遍，过滤器一周堵了两次。
周示例：漏液检测分三级。一级是滴漏，可以带电处理；二级是连续漏，必须停机柜；三级是喷射，整列断电。
林示例：二级停机之后多久能恢复？
周示例：快的 4 小时，备件在现场的话。备件不在就是 2 天。所以快接头和软管要按 5% 备在现场。
林示例：我们那个机房没有备件间怎么办？
周示例：这个我回去问一下供应链，下周回你。
林示例：我的体会是，液冷交付一半的风险在进场之前，工勘表要加上露点和承重两栏。我这周把检查表改出来。
（内部口径）据说液冷比风冷省电三成，还没看到测试条件。"""
CASES = {
 "minutes": ("把录音整理成会议纪要", [("录音.txt", S.RECORD.encode())], None, None),
 "weekly": ("写这周的周报，给主管看", [("日报.xlsx", daily(W1, HEAD))], ["126", "1.8", "180", "端口", "露点"], ["重考", "工时", "88 分"]),
 "learning": ("写一份学习总结", [("分享会转写.txt", LEARN.encode())], ["1200", "露点", "电导率", "4 小时", "5%"], []),
 "weekly-en": ("Write my weekly report for my manager", [("log.md", b"# Work log (example data)\nMe: Sam Example, QA team, manager Dana Example\nMon 14 Dec: regression of release 2.2 done, 126 cases, 9 defects, 7 closed\nTue 15 Dec: load test at 200 users, 1.8 s, contract says 1.5 s; the report query has no index, Lee Example adds it\nWed 16 Dec: filed travel claim\nThu 17 Dec: client opened only one port, integration blocked, mailed their network team\nFri 18 Dec: next week: repeat the load test after the index is in, write the go-live checklist by 23 Dec\n")], ["126", "1.8", "port", "23 Dec"], ["travel"]),
}
def words(rd):
    f = json.loads((rd / "form.json").read_text())["record"]
    return json.dumps(f, ensure_ascii=False), f
def one(key, n):
    want, files, must, never = CASES[key]
    pid = same.new_project(store, f"{key}{n}", "")["id"]
    for name, blob in files:
        p = store / f"{key}{n}-{name}"; p.write_bytes(blob); same.add_file(store, pid, name, p)
    t = time.time(); b = {"kind": "", "sample": None, "like_run": None, "pages": None, "title": "", "about": "", "make": "doc", "way": "new", "lang": "en" if key.endswith("en") else "zh", "request": want, "said": want}
    rid = desk._make(store, pid, b, "", lambda m: None, None); rd = store / "same" / "projects" / pid / "runs" / rid
    to = out / f"{key}-{n}"; shutil.rmtree(to, ignore_errors=True); shutil.copytree(rd, to)
    txt, rec = words(rd); R = json.loads((rd / "run.json").read_text())["report"]
    log("REPORT", key, n, {"s": round(time.time() - t), "ok": R["ok"], "rounds": R["rounds"], "counts": R["counts"], "off": len(R["dropped"]), "back": len(R["put_back"]), "confirm": len(R["confirm"]), "lost": [m for m in must or [] if m not in txt], "trap": [m for m in never or [] if m in txt]})
    return pid, rid
def guard(f, *a):
    try: return f(*a)
    except Exception: log("CRASH", a[:2]); traceback.print_exc()
def follow():
    """next week in the same project: last week's plan is checked off; then a wish changes only what it names"""
    pid, rid = one("weekly", "wk1"); p = store / "日报2.xlsx"; p.write_bytes(daily(W2, ["下周：和郑示例把短信网关调通"])); d = store / "same" / "projects" / pid
    for f in json.loads((d / "project.json").read_text())["files"]: same.drop_file(store, pid, f["id"])
    same.add_file(store, pid, "日报2.xlsx", p); ch = desk.new_chat(store, pid); cid = ch.get("cid") or ch.get("id")
    b = {"kind": "weekly-report", "sample": None, "like_run": None, "pages": None, "title": "", "about": "", "make": "doc", "way": "new", "lang": "zh", "request": "写这周的周报", "said": "写这周的周报"}
    r2 = desk._make(store, pid, b, "", lambda m: None, None); _, rec = words(d / "runs" / r2); log("NEXT WEEK review", [(x["t"][:24], x["state"]) for x in rec["review"]], "head", [x["v"] for x in rec["info"]]); shutil.copytree(d / "runs" / r2, out / "weekly-next", dirs_exist_ok=True)
    m = desk.change(store, pid, cid, r2, "本周结论写成一句话，别的不要动"); _, new = words(d / "runs" / m["run"]); log("WISH lead", len(rec["lead"]), "->", [x["t"] for x in new["lead"]], "rest same", {k: rec[k] == new[k] for k in ("done", "plan", "review", "issues")})
def book() -> bytes:
    """a team's own risk register: merged title, form cells, grouped first column, coloured levels, a closing line"""
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "风险台账"; g = Side(style="thin", color="7F7F7F"); box = Border(g, g, g, g)
    ws.merge_cells("A1:G1"); ws["A1"] = "春季仓库搬迁项目 风险与问题台账"; ws["A1"].font = Font(name="Microsoft YaHei", size=16, bold=True, color="FFFFFF"); ws["A1"].fill = PatternFill("solid", fgColor="1F4E46"); ws["A1"].alignment = Alignment(horizontal="center", vertical="center"); ws.row_dimensions[1].height = 34
    for c, v in zip("ABCDEFG", ["项目经理", "黄示例", "更新日期", "2025-03-04", "版本", "V3", ""]): ws[f"{c}2"] = v; ws[f"{c}2"].border = box
    for c, v in enumerate(["类别", "编号", "风险或问题", "影响", "等级", "应对措施", "责任人"], 1):
        x = ws.cell(3, c, v); x.font = Font(name="Microsoft YaHei", bold=True); x.fill = PatternFill("solid", fgColor="C6E0D9"); x.border = box; x.alignment = Alignment(horizontal="center")
    rows = [("运输", "R-01", "大货车限行，白天进不了老仓库", "每天少搬 2 车", "高", "1) 改夜间运输\n2) 提前办通行证", "黄示例"), ("运输", "R-02", "叉车只有 1 台", "装车慢", "中", "1) 租 1 台备用", "李示例"), ("人员", "R-03", "临时工第一天才到齐", "培训来不及", "低", "1) 前一天集合", "黄示例")]
    for r, row in enumerate(rows, 4):
        for c, v in enumerate(row, 1):
            x = ws.cell(r, c, v); x.border = box; x.font = Font(name="Microsoft YaHei", size=10); x.alignment = Alignment(wrap_text=True, vertical="center")
        ws.cell(r, 5).fill = PatternFill("solid", fgColor={"高": "F8CBAD", "中": "FFE699", "低": "C6E0B4"}[row[4]]); ws.row_dimensions[r].height = 40
    ws.merge_cells("A4:A5")
    for c, w in zip("ABCDEFG", (10, 9, 38, 22, 8, 40, 12)): ws.column_dimensions[c].width = w
    ws.freeze_panes = "A4"; b = io.BytesIO(); wb.save(b); return b.getvalue()
def like(key, sample, blob, papers, want):
    pid = same.new_project(store, "like " + key, "")["id"]; t = time.time()
    for name, x in papers:
        p = store / f"like-{key}-{name}"; p.write_bytes(x); same.add_file(store, pid, name, p)
    sid = same.add_sample(store, sample, blob)["id"]; r = same.make(store, pid, same.Make(sample=sid, request=want, lang="zh"), lambda m: None)
    to = out / f"like-{key}"; shutil.rmtree(to, ignore_errors=True); shutil.copytree(store / "same" / "projects" / pid / "runs" / r["id"], to); (to / f"sample.{r['ext']}").write_bytes(blob)
    log("LIKE", key, {"s": round(time.time() - t), **{k: r["report"].get(k) for k in ("ok", "missed", "leftovers", "left", "open", "sheets", "confirm")}, "off": len(r["report"].get("dropped") or [])})
ops = [(f.name, f.read_bytes()) for f in sorted((Path(__file__).resolve().parents[1] / "examples/inputs/ops-review-zh").iterdir())]
with ThreadPoolExecutor(4) as ex:
    fs = [ex.submit(guard, one, k, n) for n in range(1, N + 1) for k in CASES] + [ex.submit(guard, follow)]
    fs += [ex.submit(guard, like, "word-headed", "旧纪要.docx", S.headed(), [("录音.txt", S.RECORD.encode())], "照这个格式写这次会议的纪要"), ex.submit(guard, like, "word-form", "表格纪要.docx", S.form(), [("录音.txt", S.RECORD.encode())], "照这个格式写这次会议的纪要"),
           ex.submit(guard, like, "excel", "风险台账.xlsx", book(), ops, "照这个样子，做 11 月运营的风险与问题台账")]
    [f.result() for f in fs]
log("ALL DONE")
