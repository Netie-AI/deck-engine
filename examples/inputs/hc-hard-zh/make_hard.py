"""A hard, fictional 资源管控 data pack: the same shapes as the real monthly files, no real people or customers.

Shapes copied on purpose (the things that break naive readers):
- 需求表 tracker.xlsx: one sheet per snapshot month (各BU汇总2026MM), a summary block and blank lines above
  the header (row 16), header cells with line breaks, a repeated header (资源类型 twice), one column per
  month (2026MM（人月）) where settled months carry decimals and forecast months integers, text numbers,
  people without BU, an ASP sheet with open seats (no person), last year's sheet with an older header.
- 工作安排 worklog.xlsx: a note line, then a two-row header (安排 spans four columns).
- 工签 visa.xlsx: Sheet1 with a header, Sheet2 with no header and four blank lines first, real dates.
- 结算明细 settlement.xlsx: one row per person per month per project, 会计期 as 202601 numbers.
- 额度 quota.xlsx: revenue and quota by 系统部 and year.

python examples/inputs/hc-hard-zh/make_hard.py   (writes the five files next to this script; seed fixed)
"""
import datetime as dt
import random
from pathlib import Path

import openpyxl

R = random.Random(20261215)
HERE = Path(__file__).parent
DEPTS = [("系统部A", "运营商"), ("系统部B", "运营商"), ("系统部C", "运营商"), ("系统部D", "企业"),
         ("系统部E", "企业"), ("系统部F", "企业"), ("系统部G", "企业"), ("系统部H", "运营商")]
BUS = ["CNBG-NFV", "CNBG-WL", "CNBG-IP", "EBG-IT", "EBG-IP", "EBG-Optical", "EBG-DC", "CloudBU"]
RELEASE = ["计划2026年12月底释放", "长期支撑", "", "26年9月释放", "2027/03", "计划2027年1月底释放", "计划2026年10月底释放", "待定"]
HEAD = ["支付项目类型", "需求系统部", "NA", "项目需求", "计划到位时间", "计划释放时间", "项目编码", "BU", "资源类型", "支持人工号",
        "支持人姓名", "资源来源", "支持人类型", "支持人层级", "支持人职级", "资源类型", "结算类型", "支撑", "签证信息", "RDM", "已投入\n(人月)"]
OLD = ["支付项目类型", "资源类型", "结算类型", "BU", "资源类型", "支持人工号", "支持人姓名", "资源来源", "支持人类型", "支持人层级",
       "支持人职级", "支持系统部", "支持人岗位", "支撑项目编码", "支持业务", "释放计划", "签证信息", "已投入(人月)"]


def people(n=160):
    out = []
    for i in range(n):
        d, bg = DEPTS[min(len(DEPTS) - 1, int(R.random() ** 1.4 * len(DEPTS)))]
        start = R.choice([1, 1, 1, 2, 3, 4, 5, 6, 7, 8, 9])
        stop = R.choice([12, 12, 12, 12, 8, 9, 10, 11])
        level = R.random()
        months = [0.0 if m + 1 < start or m + 1 > stop else round(R.uniform(0.85, 1.12) * (0.5 if level < 0.08 else 1), 2)
                  for m in range(12)]
        out.append({"pid": f"9{i:05d}", "name": f"测试{i:03d}", "dept": d, "bg": bg, "na": f"客户{d[-1]}{R.randint(1, 3)}",
                    "bu": "" if R.random() < 0.04 else R.choice(BUS), "grade": R.choice([13, 14, 15, 15, 16, 16, 17, 18, 19]),
                    "release": R.choice(RELEASE), "proj": f"P{d[-1]}{R.randint(100, 120)}", "months": months,
                    "src": R.choice(["机关", "地区部", "中国GSRC", "马来GSRC"]), "visa": R.choice(["WP", "EP", "SP", ""])})
    return out


def snapshot_values(p, snap_m):
    """Months before the snapshot month are settled (2 decimals); from it on they are forecasts (whole numbers)."""
    v = []
    for m, x in enumerate(p["months"], 1):
        if m < snap_m:
            v.append(x)
        else:
            v.append(float(round(x)) if x else (1.0 if R.random() < 0.03 else 0.0))
    return v


def tracker(path, ps):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    ws = wb.create_sheet("各BU汇总202512 new")
    ws.append([None]); ws.append([None])
    ws.append(OLD + [f"2025{m:02d}（人月）" for m in range(1, 13)])
    for p in ps[:120]:
        ws.append(["交付", "呼唤资源-Onsite", "工时结算", p["bu"], "EBG-RO", p["pid"], p["name"], p["src"], "中方", "L2", p["grade"],
                   p["dept"], "工程师", p["proj"], "测试业务", p["release"], p["visa"], 0]
                  + [round(R.uniform(0.8, 1.1), 3) if R.random() < 0.8 else None for _ in range(12)])
    for snap in (9, 10, 11):
        ws = wb.create_sheet(f"各BU汇总2026{snap:02d}")
        ws.append(["人年/人月", 12, None, "BU/会计期"] + [202600 + m for m in range(1, 13)])
        for bu in BUS[:3]:     # the sheet's own summary: only three BUs, on purpose (reconcile must not trust it)
            ws.append([None, None, None, bu] + [round(sum(snapshot_values(p, snap)[m] for p in ps if p["bu"] == bu) / 12, 3) for m in range(12)])
        for _ in range(11):
            ws.append([None])
        ws.append(HEAD + [f"2026{m:02d}\n（人月）" for m in range(1, 13)])
        for p in ps:
            v = snapshot_values(p, snap)
            if not any(v):
                continue
            cells = [x if x else None for x in v]
            if R.random() < 0.03:                      # numbers typed as text
                k = R.randrange(12)
                if cells[k]:
                    cells[k] = f"{cells[k]}"
            ws.append(["交付", p["dept"], p["na"], "项目" + p["proj"], None, p["release"], p["proj"], p["bu"] or None, "EBG-RO",
                       p["pid"], p["name"], p["src"], "本地" if R.random() < 0.3 else "中方", R.choice(["L1", "L2", "L3"]), p["grade"],
                       "呼唤资源-Onsite", "工时结算", "Y", p["visa"], f"RDM{p['dept'][-1]}", round(sum(x for x in v if x), 2)] + cells)
    ws = wb.create_sheet("ASP需求")
    ws.append([None]); ws.append([None])
    ws.append(["需求系统部", "项目需求", "支撑项目编码", "计划到位时间", "计划释放时间", "BU", "框架类型", "支持人工号", "支持人姓名",
               "支持人类型", "支持人级别", "支持人岗位", "分包公司", "签证信息\n(Optional)", "已投入(人月)", "已投入(人年)",
               "未来3个月计划（3个月）"] + [f"2026{m:02d}（人月）" for m in range(1, 13)])
    for i in range(40):
        d = R.choice(DEPTS)[0]
        seat = R.random() < 0.12
        ws.append([d, "维护" + str(i), None, "已在岗" if not seat else "2027年1月", "长期支撑" if R.random() < 0.4 else "计划2027年6月底释放",
                   R.choice(BUS), R.choice(["ASP", "Lowend", "RE"]), None if seat else f"wx{900000 + i}", None if seat else f"分包{i:02d}",
                   "本地", None, R.choice(["IT工程师", "网络工程师", "现场维护"]), R.choice(["供应商甲", "供应商乙", "供应商丙", "供应商丁"]),
                   R.choice(["EP", "WP", None]), 0, 0, 0] + ([None] * 12 if seat else [1] * 12))
    wb.save(path)


def worklog(path, ps):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "2611"
    ws.append([None, "能力域Owner填写, 每月25日前"])
    ws.append(["领域", "产品域", "工号", "中文名", "部门", "安排", None, None, None, None, "TD整体计划率"])
    ws.append([None] * 5 + ["", "系统部/NA", "项目名称", "投入比例", "PM", "申报比例"])
    ws.merge_cells("F2:J2")
    for p in ps:
        if p["months"][10] and R.random() < 0.9:
            inv = R.choice([1, 1, 1, 0.5])
            ws.append(["工程", R.choice(["IT", "IP", "无线"]), p["pid"], p["name"], f"{p['src']}[ICT BG]", "", f"{p['dept']}/{p['na']}",
                       "项目" + p["proj"], inv, f"PM{p['dept'][-1]}", inv if R.random() < 0.85 else round(inv - 0.3, 1), 0.95])
    for i in range(6):     # working but not in the 需求表
        ws.append(["工程", "IT", f"8{i:05d}", f"外来{i}", "马来GSRC[ICT BG]", "", "系统部C/客户C1", "项目PC101", 1, "PMC", 1, 0.9])
    wb.save(path)


def visa(path, ps):
    wb = openpyxl.Workbook()
    s1 = wb.active
    s1.title = "Sheet1"
    s1.append(["S/N", "Employee ID", "NAME", "国籍", "派驻部门", "预计支撑到什么时候", "项目经理", "需求人", "是否结算（是/否）", "项目信息", "项目支撑时长"])
    for k, p in enumerate([p for p in ps if p["visa"] in ("WP", "EP")][:50], 1):
        s1.append([k, p["pid"], p["name"], "中国", "机关常驻", R.choice(["26年12月", "27年3月", "长期"]), "", f"需求人{p['dept'][-1]}",
                   "否" if R.random() < 0.08 else "是", "项目" + p["proj"], None])
    s2 = wb.create_sheet("Sheet2")
    for _ in range(4):
        s2.append([None])
    for k, p in enumerate([p for p in ps if p["visa"] == "WP"][:40], 1):
        exp = dt.datetime(2026, 12, 15) + dt.timedelta(days=R.randint(-40, 200))
        s2.append([k, "项目" + p["proj"], R.choice(["在岗", "在岗", "已释放"]), "26年12月", "", "", "", p["pid"], p["name"], exp,
                   (exp - dt.datetime(2026, 12, 15)).days, p["src"], f"需求人{p['dept'][-1]}", "26年12月"])
    wb.save(path)


def settlement(path, ps):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "结算明细"
    ws.append(["会计期", "凭证号", "工号", "姓名", "项目编码", "项目名称", "资源类型", "职级", "人月", "工资(元)", "奖金(元)",
               "项目类型", "系统部", "标签", "BU"])
    v = 1
    for p in ps:
        for m, x in enumerate(p["months"][:11], 1):
            if not x:
                continue
            for share in ([x] if R.random() < 0.85 else [round(x * 0.6, 2), round(x * 0.4, 2)]):
                ws.append([202600 + m, f"V{v:06d}", p["pid"], p["name"], p["proj"], "项目" + p["proj"], "呼唤", p["grade"], share,
                           round(share * R.uniform(18000, 32000)), round(share * R.uniform(0, 3000)), "交付", p["dept"], "Onsite", p["bu"]])
                v += 1
    for m in range(1, 12):             # own staff and regional rows that the 呼唤 view must leave out
        for k in range(30):
            ws.append([202600 + m, f"V{v:06d}", f"7{k:05d}", f"自有{k}", "PZZ000", "代表处平台", "自有", 15, 1.0, 21000, 0, "平台",
                       R.choice(DEPTS)[0], "自有", ""])
            v += 1
    wb.save(path)


def quota(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "额度"
    ws.append(["年度", "系统部", "收入(万元)", "资源池(人月)", "额度(人月)"])
    for y in (2026, 2027):
        for d, _bg in DEPTS:
            rev = R.randint(1800, 9000)
            ws.append([y, d, rev, round(rev / 60, 1), round(rev / 60 * R.uniform(0.75, 0.95), 1)])
    wb.save(path)


if __name__ == "__main__":
    ps = people()
    tracker(HERE / "tracker.xlsx", ps)
    worklog(HERE / "worklog.xlsx", ps)
    visa(HERE / "visa.xlsx", ps)
    settlement(HERE / "settlement.xlsx", ps)
    quota(HERE / "quota.xlsx")
    (HERE / "README.md").write_text("Fictional data (no real people or customers), made by make_hard.py with a fixed seed. "
                                    "Same shapes as the real monthly 资源管控 files: tracker (需求表, one sheet per snapshot), "
                                    "worklog (工作安排, two-row header), visa (工签, Sheet2 without header), settlement (结算明细), quota (额度).\n",
                                    "utf-8")
    print("written", sorted(p.name for p in HERE.glob("*.xlsx")))
