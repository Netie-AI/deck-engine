"""The files behind the manpower examples. Everything is invented: people, projects, departments, figures.

files(folder) writes the same bytes every time (own random stream, fixed date), so a figure in expected.json is a fact about
this script. The problems a real set of files has are planted here on purpose; truth() names them and the tests look for each
one in the finished workbook."""
from __future__ import annotations

import calendar
import csv
import datetime as dt
from pathlib import Path

TODAY = "2026-12-08"
SETTLED, REPORT = "2026-10", "2026-11"          # the need sheet is filled in to October, the timesheets are complete to November
DEPTS = [("青松部", "公共", 60, 90), ("白桦部", "公共", 40, 60), ("云杉部", "公共", 30, 50), ("红杉部", "企业", 90, 120), ("银杏部", "企业", 50, 70), ("海棠部", "企业", 20, 40)]
PRODUCTS = ["网络", "存储", "云平台", "安全"]
WORK = ["机房搬迁", "网络改造", "数据迁移", "平台扩容", "安全加固", "系统割接"]


class Dice:
    """A small generator of its own, so the files do not depend on the Python version."""

    def __init__(self, seed: int):
        self.x = seed

    def __call__(self) -> float:
        self.x = (self.x * 1103515245 + 12345) % 2 ** 31
        return (self.x >> 8) / 2 ** 23

    def of(self, xs):
        return xs[int(self() * len(xs))]

    def whole(self, a, b):
        return a + int(self() * (b - a + 1))


def months(y=2026, a=1, b=12):
    return [f"{y}-{m:02d}" for m in range(a, b + 1)]


def workdays(ym: str) -> list[dt.date]:
    y, m = int(ym[:4]), int(ym[5:])
    days = [dt.date(y, m, d) for d in range(1, calendar.monthrange(y, m)[1] + 1)]
    return [d for d in days if d.weekday() < 5]


def make() -> dict:
    r = Dice(20261208)
    projects = [{"id": f"P{1001 + i}", "name": f"{d[0][:2]} {WORK[(i // 3 * 2 + j) % 6]}", "dept": d[0], "product": PRODUCTS[(i + j) % 4]} for i, (d, j) in enumerate((d, j) for d in DEPTS for j in range(3))]
    heavy = [p for p in projects for _ in range({"青松部": 4, "红杉部": 5, "白桦部": 2, "银杏部": 3, "云杉部": 2, "海棠部": 1}[p["dept"]])]
    people = []
    for i in range(44):
        a = r.whole(1, 9) if r() > .45 else 1
        b = min(12, a + r.whole(2, 11))
        people.append({"id": f"0{10200 + i * 3}", "name": f"支援{i + 1:02d}", "kind": "支援", "proj": r.of(heavy), "a": a, "b": b, "load": .55 + .6 * r(), "home": "本地" if r() > .35 else "外派", "grade": r.whole(13, 18)})
    fixed = {5: (1, 12), 9: (3, 11), 12: (2, 12), 17: (1, 11), 21: (6, 12), 26: (1, 11), 30: (8, 11)}
    for i, (a, b) in fixed.items():
        people[i].update(a=a, b=b)
    absent = [{"id": f"0{10500 + i * 7}", "name": f"外协{i + 1:02d}", "kind": "支援", "proj": r.of(projects), "a": r.whole(2, 8), "b": 11, "load": .5 + .5 * r(), "home": "外派", "grade": 15} for i in range(5)]
    own = [{"id": f"0{10800 + i}", "name": f"自有{i + 1:02d}", "kind": "自有", "proj": r.of(projects), "a": 1, "b": 12, "load": .45 + .55 * r(), "home": "本地", "grade": r.whole(14, 18)} for i in range(12)]
    selfs, over, late, typo = {people[9]["id"], people[26]["id"]}, {people[12]["id"]: "2026-11", people[21]["id"]: "2026-11", people[5]["id"]: "2026-09"}, people[17]["id"], people[30]
    lead = {d[0]: f"0{10900 + i}" for i, d in enumerate(DEPTS)}
    sheet_rows, hours = [], {}
    for p in [*people, *absent, *own]:
        for ym in months():
            if not p["a"] <= int(ym[5:]) <= p["b"]:
                continue
            for d in workdays(ym):
                if d.isoformat() > "2026-12-07":
                    break
                if r() > min(.98, p["load"] + .25) and over.get(p["id"]) != ym:
                    continue
                h = 8 if r() > .3 else r.of([4, 6, 7.5, 9, 10])
                if over.get(p["id"]) == ym:
                    h = 11.5
                ok = d + dt.timedelta(days=r.whole(2, 6))
                wait = p["id"] == late and ym == "2026-09" or ok.isoformat() > "2026-12-07"
                sheet_rows.append([d.isoformat(), "" if wait else ok.isoformat(), p["id"], p["name"], p["kind"], p["proj"]["id"], h, "待审批" if wait else "已通过", p["id"] if p["id"] in selfs else lead[p["proj"]["dept"]], "" if r() > .4 else "现场实施"])
                if not wait:
                    hours[p["id"], ym] = hours.get((p["id"], ym), 0) + h
    need, forecast = [], []
    for i, p in enumerate(people):
        row = {}
        for ym in months():
            m = int(ym[5:])
            if ym <= SETTLED:
                if v := hours.get((p["id"], ym)):
                    row[ym] = round(v / (len(workdays(ym)) * 8), 4)
            elif p["a"] <= m <= p["b"] and i % 3 != 1:          # a third of the people nobody planned for
                row[ym] = 1 if i % 2 else .5
            if ym == REPORT:
                if ym in row:
                    forecast.append([ym, p["id"], row[ym]])
            elif ym < REPORT and p["a"] <= m <= p["b"] and i % 3 != 1 or p["a"] < m <= p["b"] and i % 5 == 1 and ym <= SETTLED:
                forecast.append([ym, p["id"], 1 if i % 4 else .5])
            elif ym <= SETTLED and m == p["b"] + 1 and i % 7 == 0:
                forecast.append([ym, p["id"], 1])                # planned, and the person had left
        for ym in months(2027, 1, 6):
            if p["b"] == 12 and int(ym[5:]) <= 3 + i % 4:
                row[ym] = 1
        free = "" if i % 9 == 4 else "2026-08" if i in (5, 26) else f"2027-{3 + i % 4:02d}" if p["b"] == 12 else f"2026-{p['b']:02d}"
        need.append({"p": p, "id": "010920" if p is typo else p["id"], "row": row, "free": free})
    twice = [need[12], need[17]]
    last = []
    for ym in months(2025):
        for d in DEPTS:
            for k in PRODUCTS[:3]:
                last.append([ym, d[0], k, round((.35 + .75 * r()) * d[2] / 30, 2)])
    return {"projects": projects, "need": need, "twice": twice, "sheet": sheet_rows, "forecast": forecast, "last": last, "absent": absent, "people": people, "own": own, "typo": typo, "selfs": selfs, "over": over, "late": late, "hours": hours}


def files(folder) -> list[Path]:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    x = make()

    def table(name, head, rows):
        p = folder / name
        with p.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(head)
            w.writerows(rows)
        return p
    out = [_need(folder / "需求表.xlsx", x),
           table("工时明细.csv", ["日期", "审批日期", "工号", "姓名", "人员类别", "项目编号", "工时", "状态", "审批人工号", "工时备注"], x["sheet"]),
           table("项目表.csv", ["项目编号", "项目", "部门", "产品"], [[p["id"], p["name"], p["dept"], p["product"]] for p in x["projects"]]),
           table("额度表.csv", ["部门", "业务群", "全年额度", "收入"], [list(d) for d in DEPTS]),
           table("去年用量.csv", ["月份", "部门", "产品", "人月"], x["last"]),
           table("上期预测.csv", ["月份", "工号", "预测人月"], sorted(x["forecast"])),
           table("日历.csv", ["月份", "工作日", "已回填"], [[m, len(workdays(m)), "是" if m <= SETTLED else "否"] for m in months() + months(2027, 1, 6)])]
    return out


def _need(path: Path, x: dict) -> Path:
    """The need sheet the way people keep it: a title line, a header in two rows, months as columns, a total row, two rows twice."""
    import xlsxwriter
    ms = months() + months(2027, 1, 6)
    wb = xlsxwriter.Workbook(str(path))
    wb.set_properties({"title": "示例数据，全部虚构", "created": dt.datetime.fromisoformat(TODAY)})
    ws, b = wb.add_worksheet("需求表"), wb.add_format({"bold": True, "bg_color": "#F1F3F6"})
    ws.write(0, 0, "外部支援需求表（示例，全部虚构）")
    head = ["部门", "项目", "项目编号", "产品", "工号", "姓名", "来源", "职级", "计划释放"]
    ws.merge_range(1, 0, 1, len(head) - 1, "谁，做什么", b)
    ws.merge_range(1, len(head), 1, len(head) + len(ms) - 1, "每月人月", b)
    ws.write_row(2, 0, [*head, *[f"{m}（人月）" for m in ms], "累计投入（人月）"], b)
    rows = [*x["need"][:20], x["twice"][0], *x["need"][20:], x["twice"][1]]
    total = dict.fromkeys(ms, 0)
    for i, n in enumerate(rows):
        p = n["p"]
        ws.write_row(3 + i, 0, [p["proj"]["dept"], p["proj"]["name"], p["proj"]["id"], p["proj"]["product"], n["id"], p["name"], p["home"], p["grade"], n["free"]])
        for j, m in enumerate(ms):
            if m in n["row"]:
                ws.write_number(3 + i, len(head) + j, n["row"][m])
                total[m] += n["row"][m]
        ws.write_number(3 + i, len(head) + len(ms), round(sum(v for m, v in n["row"].items() if m <= SETTLED), 4))
    ws.write(3 + len(rows), 0, "合计")
    ws.write_row(3 + len(rows), len(head), [round(total[m], 4) for m in ms])
    ws.set_column(0, len(head), 12)
    ws.freeze_panes(3, 6)
    wb.close()
    return path


def truth() -> dict:
    """What was planted, worked out here without the engine."""
    x = make()
    wd = {m: len(workdays(m)) * 8 for m in months()}
    settled = lambda n: sum(v for m, v in n["row"].items() if m <= SETTLED)
    known = {n["p"]["id"] for n in x["need"]}
    nov = sum(h / wd[REPORT] for (i, m), h in x["hours"].items() if m == REPORT and i in known)
    return {"double": round(sum(settled(n) for n in x["twice"]), 2), "double_names": sorted(n["p"]["name"] for n in x["twice"]),
            "used": round(sum(settled(n) for n in x["need"]) + nov, 2), "november": round(nov, 2),
            "planned": round(sum(n["row"].get(REPORT, 0) for n in x["need"]), 2),
            "absent": sorted(p["name"] for p in x["absent"]), "absent_pm": round(sum(h / wd[m] for (i, m), h in x["hours"].items() if m <= REPORT and i in {p["id"] for p in x["absent"]}), 2),
            "wrong_id": {"sheet": "010920", "real": x["typo"]["id"], "name": x["typo"]["name"]},
            "self": sorted(p["name"] for p in x["people"] if p["id"] in x["selfs"]), "over": sorted([p["name"], x["over"][p["id"]]] for p in x["people"] if p["id"] in x["over"]),
            "waiting": next(p["name"] for p in x["people"] if p["id"] == x["late"]), "last_year": round(sum(v for m, _d, _p, v in x["last"] if m[5:] <= REPORT[5:]), 2)}
