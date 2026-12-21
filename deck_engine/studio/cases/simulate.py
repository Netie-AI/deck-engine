"""Fictional delivery projects with their papers and the right answers, to measure the reader, the agreement rules and the deck.

    python -m deck_engine.studio.cases.simulate OUT [-n 24] [--seed 1]

Every customer, person, product and figure is invented; each paper says so. The papers of one project differ in language, layout
and file type the way real ones do, and some disagree or have gaps on purpose; `truth.json` holds the right value of each field, the
rows of each table and the problems that were put in.
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import random
from pathlib import Path

NOTE = {"zh": "虚构示例，仅用于测试，不涉及任何真实客户或项目", "en": "Fictional sample for testing. No real customer or project."}
CUSTOMERS = [("云帆银行", "Cloudsail Bank"), ("海岬大学", "Headland University"), ("北辰医疗集团", "Northstar Health Group"), ("青屿电信", "Greenisle Telecom"),
             ("橡湾港务", "Oakbay Port Authority"), ("明澜保险", "Minglan Insurance"), ("赤道航空", "Equator Airways"), ("榕城水务", "Banyan Water"),
             ("星洲研究院", "Lioncity Research Institute"), ("双塔能源", "Twin Tower Energy"), ("珊瑚零售", "Coral Retail"), ("季风物流", "Monsoon Logistics")]
KINDS = [("智算集群扩容", "AI cluster expansion"), ("核心系统服务器更新", "Core server refresh"), ("数据湖存储建设", "Data lake storage"), ("灾备中心建设", "Disaster recovery site"),
         ("推理平台一期", "Inference platform phase 1"), ("科研算力平台", "Research computing platform")]
HW = [("AI 训练服务器", "AI training server", "AS-8800", (4, 32), (92000, 168000)), ("通用计算节点", "Compute node", "CN-2400", (6, 48), (14500, 26500)),
      ("全闪存储节点", "All-flash storage node", "FS-600", (3, 12), (38000, 74000)), ("200G 数据交换机", "200G data switch", "SW-9200", (2, 12), (21000, 39000)),
      ("管理交换机", "Management switch", "SW-1048", (2, 6), (1800, 3600)), ("机柜", "Rack 42U", "RK-42", (2, 14), (1600, 2900)),
      ("光模块", "Optical module 200G", "OM-200", (40, 320), (310, 620)), ("液冷分配单元", "Coolant distribution unit", "CDU-120", (1, 3), (26000, 48000))]
SV = [("安装调试服务", "Installation and commissioning", "PS-INST", (1, 1), (42000, 160000)), ("三年维保服务", "Maintenance support", "MA-24", (1, 1), (60000, 260000)),
      ("项目管理", "Project management", "PS-PM", (1, 1), (12000, 38000)), ("数据迁移服务", "Data migration", "PS-MIG", (1, 1), (15000, 60000))]
PEOPLE = ["林一帆", "陈予安", "Aisha Rahman", "周明远", "Daniel Koh", "何书瑶", "Priya Menon", "吴子恒"]
TASKS = [("设备上架", "Rack mounting", "C", "I", "R"), ("布线与标签", "Cabling and labels", "A", "I", "R"), ("操作系统安装", "OS installation", "R", "A", "-"), ("网络配置", "Network setup", "R", "C", "-"),
         ("供电与制冷就绪", "Power and cooling ready", "C", "R", "-"), ("告警监控接入", "Alarm monitoring", "C", "R", "-"), ("验收测试", "Acceptance test", "R", "A", "-")]
RISKS = [("机房供电改造晚于到货", "Site power work finishes after the goods arrive", "高", "提前两周复勘，备临时配电", "Re-survey two weeks early, prepare temporary power"),
         ("第三方网卡驱动不兼容", "Third-party network card driver not compatible", "中", "到货前在实验室验证驱动", "Verify the driver in the lab before arrival"),
         ("客户网络端口未预留", "Customer network ports not reserved", "中", "开工会上确认端口表", "Confirm the port list at kickoff"),
         ("备件晚于交付窗口到位", "Spares arrive after the delivery window", "中", "先从区域库借调一套", "Borrow one set from the regional stock"),
         ("春节期间现场无人配合", "No site support over the holiday", "低", "关键动作排在节前", "Do the key steps before the holiday")]
CASES = [("上电与指示灯", "Power on and lights", "整柜上电，逐台目视", "Power the rack, check each node", "全部绿灯，无告警", "All green, no alarm"),
         ("管理口登录", "Management port login", "逐台登录管理口", "Log in to each management port", "成功率 100%", "100% success"),
         ("操作系统启动", "OS boot", "冷启动三次", "Three cold starts", "三次均成功", "All three succeed"),
         ("网络连通", "Network reachability", "节点两两互通", "All pairs ping", "丢包率 0", "No packet loss"),
         ("冗余电源切换", "Power supply failover", "拔掉一路电源", "Remove one feed", "业务不中断", "Service keeps running")]
IN = [("硬件安装与上架", "Hardware installation"), ("系统初始化与固件升级", "Initial setup and firmware"), ("网络连通性调试", "Network bring-up"), ("验收测试与文档移交", "Acceptance test and handover"), ("两天现场培训", "Two days of on-site training")]
OUT = [("机房土建与供电改造", "Building and power works"), ("业务应用迁移", "Application migration"), ("现有存储维护", "Care of the existing storage"), ("第三方软件授权", "Third-party licences"), ("办公网改造", "Office network changes")]
NEEDS = [("训练任务排队超过三天，需要更多算力", "Training jobs queue for over three days"), ("现有服务器将在一年内停止维保", "Current servers leave support within a year"), ("数据必须留在本地机房", "Data has to stay on site"), ("上线时间不能影响年终结算", "Go-live must not touch the year-end close")]


def make(seed: int) -> dict:
    """The facts of one invented project."""
    r = random.Random(seed)
    cz, ce = r.choice(CUSTOMERS)
    kz, ke = r.choice(KINDS)
    cur = r.choice(["SGD", "SGD", "USD", "MYR"])
    hw = sorted(r.sample(HW, r.randint(4, 7)), key=HW.index)
    sv = SV[:2] + r.sample(SV[2:], r.randint(0, 2))
    boq = []
    for g, items in ((("硬件", "Hardware"), hw), (("服务", "Services"), sv)):
        for z, e, m, (q1, q2), (p1, p2) in items:
            q, p = r.randint(q1, q2), r.randrange(p1, p2, 10)
            boq.append({"name": (z, e), "model": m, "qty": q, "price": p, "amount": q * p, "group": g, "unit": ("台", "pcs") if g[1] == "Hardware" else ("项", "lot")})
    total = sum(b["amount"] for b in boq)
    d0 = dt.date(2027, 1, 4) + dt.timedelta(days=r.randint(0, 200))
    arr = d0 + dt.timedelta(days=r.randint(42, 90))
    ins = arr + dt.timedelta(days=r.randint(3, 9))
    acc = ins + dt.timedelta(days=r.randint(18, 40))
    fin = acc + dt.timedelta(days=r.randint(80, 100))
    limit = r.choice([10, 12, 15, 20, 30])
    kw = round(limit * r.uniform(.55, .95), 1)
    racks = r.randint(2, 14)
    yrs = r.choice([3, 3, 5])
    own = r.sample(PEOPLE, 5)
    t = {"seed": seed, "cur": cur, "customer": (cz, ce), "project": (f"{cz}{kz}项目", f"{ce} {ke}"), "po_no": f"{r.choice(['PO', 'CPO', '45'])}{r.randint(100000, 999999)}", "po_date": d0,
         "amount": total, "service_amount": sum(b["amount"] for b in boq if b["group"][1] == "Services"), "arrival": arr, "install_start": ins, "accept_date": acc, "final_date": fin,
         "ma_start": r.choice([("初验签字之日", "the date the acceptance is signed"), ("全部硬件到货之日", "the date all hardware is delivered")]), "ma_years": yrs,
         "sla": r.choice([("7x24，4 小时到场", "24x7, 4 hours on site"), ("5x9，下一工作日到场", "9x5, next business day")]),
         "racks": racks, "rack_free": racks + r.randint(0, 6), "rack_kw": kw, "rack_limit": limit, "total_kw": round(kw * racks, 1), "total_limit": round(kw * racks * r.uniform(1.05, 1.5)),
         "cooling": r.choice([("风冷，冷通道封闭", "Air cooled, closed cold aisle"), ("冷板式液冷", "Cold plate liquid cooling")]), "floor": r.choice([1000, 1200, 1500]), "weight": r.randrange(620, 980, 10),
         "os": r.choice(["openEuler 24.03 LTS", "Ubuntu 24.04 LTS", "Rocky Linux 9.4"]), "network": r.choice([("双平面叶脊组网，200G", "Two-plane leaf-spine, 200G"), ("单平面叶脊组网，100G", "One-plane leaf-spine, 100G")]),
         "decision": ("有条件通过", "Passed with conditions"), "boq": boq,
         "payment": [(("签约", "Signing"), 30, ("合同签署后 30 天内", "30 days after signing")), (("到货", "Goods arrival"), 40, ("全部到货签收后", "After all goods are signed for")), (("初验", "Acceptance"), 20, ("初验证书签署后", "After the acceptance certificate")), (("终验", "Final acceptance"), 10, ("终验通过后", "After the final acceptance"))],
         "raci": r.sample(TASKS, 6) if r.random() < .3 else TASKS, "risks": [dict(risk=(z, e), level=lv, action=(a, b), owner=own[i % 5], due=arr + dt.timedelta(days=-14 + 5 * i)) for i, (z, e, lv, a, b) in enumerate(r.sample(RISKS, r.randint(3, 5)))],
         "cases": r.sample(CASES, r.randint(3, 5)), "scope_in": r.sample(IN, r.randint(3, 5)), "scope_out": r.sample(OUT, r.randint(2, 4)), "needs": r.sample(NEEDS, r.randint(2, 4)),
         "conditions": [(("补充机房供电改造计划", "Add the power work schedule"), own[0], d0 + dt.timedelta(days=12)), (("确认第三方网卡维护责任", "Settle who maintains the third-party cards"), own[1], d0 + dt.timedelta(days=18))],
         "team": [(("项目经理", "Project manager"), 1, 30), (("现场工程师", "Field engineer"), r.randint(2, 4), r.randint(20, 60)), (("网络工程师", "Network engineer"), 1, r.randint(8, 20))],
         "third": [(("第三方网卡", "Third-party network card"), ("客户", "Customer"), ("分包商", "Subcontractor"), ("客户", "Customer"))], "owners": own,
         "spares": [(("电源模块", "Power supply"), 2, ("区域备件库", "Regional stock"), arr), (("硬盘", "Disk"), 4, ("客户现场", "Customer site"), arr)],
         "problems": [], "said": {}}
    t["compat"] = [(x, r.choice(["产品线", "实验室"]), r.choice(["兼容", "兼容", "待测试"]), z) for x, z in (("操作系统与固件", "使用发布版本配套"), ("第三方网卡", "先测驱动，再上线"), ("机柜导轨", "深度 1000 mm"), ("管理软件", "走标准接口"))]
    t["eox"] = [(b["name"][0], d0 + dt.timedelta(days=365 * r.randint(2, 4)), d0 + dt.timedelta(days=365 * r.randint(7, 9)), own[4]) for b in boq[:3]]
    t["requests"] = [(f"REQ-{r.randint(10000, 99999)}", x, st, pr, d0 + dt.timedelta(days=r.randint(10, 40)), own[2]) for x, st, pr in (("新版网卡固件适配", "已受理", "实验室测试中"), ("告警对接标准接口", "已关闭", "已随版本发布"))]
    t["assumptions"] = [("IT", "客户在到货前完成供电改造", "每两周核对一次改造进度", arr - dt.timedelta(days=14), own[0], "高"), ("网络", "现有核心交换机有空闲端口", "开工前拿到端口表", ins, own[1], "中")]
    t["soc"] = [("交付周期不超过 90 天", "满足", own[0], "到货晚会压缩安装时间", "分批到货"), ("7x24 技术支持", "满足", own[1], "无", "无"), ("提供现场培训", "部分满足", own[2], "客户期望超过两天", "写明两天")][: r.randint(2, 3)]
    # problems put in on purpose: at most three per project
    pool = ["arrival_clash", "boq_sum", "qty", "rack_power", "no_out", "risk_owner", "no_cases", "po_clash"]
    for p in r.sample(pool, r.choice([0, 1, 1, 2, 3])):
        t["problems"].append(p)
        if p == "arrival_clash":
            t["said"]["minutes.arrival"] = arr + dt.timedelta(days=r.choice([7, 14, 21]))
        elif p == "po_clash":
            t["said"]["minutes.accept_date"] = acc + dt.timedelta(days=r.choice([10, 30]))
        elif p == "boq_sum":
            t["said"]["po.amount"] = total + r.choice([-1, 1]) * r.randrange(5000, 60000, 100)
            t["amount"] = t["said"]["po.amount"]
        elif p == "qty":
            t["said"]["po.qty"] = (0, boq[0]["qty"] + r.choice([-2, 2]))
        elif p == "rack_power":
            t["rack_kw"] = round(limit * r.uniform(1.05, 1.3), 1)
            t["total_kw"] = round(t["rack_kw"] * racks, 1)
            t["total_limit"] = round(t["total_kw"] * 1.2)
        elif p == "risk_owner":
            t["risks"][-1]["owner"] = ""
        elif p == "no_cases":
            t["cases"] = []
        elif p == "no_out":
            t["scope_out"] = []
    return t


# ------------------------------------------------------------------ papers

class W:
    """The words of one paper: language, date style and label choice, fixed per paper."""

    def __init__(self, r: random.Random, lang: str):
        self.r, self.lang = r, lang
        self.i = 0 if lang == "zh" else 1
        self.ds = r.choice(["iso", "zh", "slash"] if lang == "zh" else ["dmy", "iso", "mon", "slash"])

    def t(self, pair):
        return pair[self.i] if isinstance(pair, tuple) else str(pair)

    def d(self, v: dt.date) -> str:
        return {"iso": v.isoformat(), "zh": f"{v.year}年{v.month}月{v.day}日", "slash": v.strftime("%Y/%m/%d") if self.lang == "zh" else v.strftime("%d/%m/%Y"),
                "dmy": v.strftime("%d %b %Y"), "mon": v.strftime("%B %d, %Y").replace(" 0", " ")}[self.ds]

    def pick(self, zh: list[str], en: list[str]) -> str:
        return self.r.choice(zh if self.lang == "zh" else en)


def _kv_po(t, w):
    amt = f"{t['cur']} {t['amount']:,.2f}" if w.r.random() < .5 else f"{t['cur']} {t['amount']:,}"
    return [(w.pick(["订单号", "采购订单号", "合同编号"], ["PO No.", "Purchase Order No", "P.O. Number"]), t["po_no"]),
            (w.pick(["订单日期", "签订日期", "下单日期"], ["PO Date", "Order Date"]), w.d(t["po_date"])),
            (w.pick(["买方", "甲方", "客户名称"], ["Buyer", "Customer", "Purchaser"]), w.t(t["customer"])),
            (w.pick(["项目名称", "工程名称"], ["Project", "Project Name"]), w.t(t["project"])),
            (w.pick(["订单总额", "合同总价", "合同金额"], ["Total Order Value", "Contract Value", "Total Amount"]), amt),
            (w.pick(["维保期", "维保年限", "质保期"], ["Warranty Period", "Maintenance Term"]), f"{t['ma_years']} 年" if w.lang == "zh" else f"{t['ma_years']} years"),
            (w.pick(["维保起算", "维保开始"], ["Maintenance Start", "Warranty Start"]), w.t(t["ma_start"]))]


def _boq_rows(t, w, qty=None):
    out = []
    for i, b in enumerate(t["boq"]):
        q = qty[1] if qty and qty[0] == i else b["qty"]
        out.append((b, q))
    return out


def _docx(title, w):
    from docx import Document
    from docx.shared import Pt
    d = Document()
    d.styles["Normal"].font.size = Pt(10.5)
    d.add_heading(title, 0)
    d.add_paragraph(NOTE[w.lang])
    return d


def _table(d, head, rows):
    t = d.add_table(rows=1, cols=len(head))
    t.style = "Table Grid"
    for c, h in zip(t.rows[0].cells, head):
        c.text = h
    for r in rows:
        for c, v in zip(t.add_row().cells, r):
            c.text = str(v)
    d.add_paragraph("")


def _save(d) -> bytes:
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def _pdf(title, w, parts) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    font = "Helvetica"
    if w.lang == "zh":
        font = "STSong-Light"
        pdfmetrics.registerFont(UnicodeCIDFont(font))
    st = ParagraphStyle("b", fontName=font, fontSize=10, leading=15)
    big = ParagraphStyle("t", fontName=font, fontSize=17, leading=26)
    flow = [Paragraph(title, big), Paragraph(NOTE[w.lang], st), Spacer(1, 10)]
    for p in parts:
        if isinstance(p, str):
            flow.append(Paragraph(p, st))
        else:
            tb = Table(p, hAlign="LEFT")
            tb.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), font, 9), ("GRID", (0, 0), (-1, -1), .4, colors.grey)] if w.r.random() < .6 else [("FONT", (0, 0), (-1, -1), font, 9)]))
            flow += [tb, Spacer(1, 10)]
    b = io.BytesIO()
    SimpleDocTemplate(b, pagesize=A4, leftMargin=42, rightMargin=42).build(flow)
    return b.getvalue()


def po(t, r) -> tuple[str, bytes]:
    w = W(r, r.choice(["en", "en", "zh"]))
    kv = _kv_po(t, w)
    head = [w.pick(["序号"], ["No", "Item No"]), w.pick(["产品名称", "物料描述"], ["Description", "Item"]), w.pick(["型号", "部件编码"], ["Part No", "Model"]), w.pick(["数量"], ["Qty", "Quantity"]), w.pick(["单价"], ["Unit Price"]), w.pick(["金额", "合价"], ["Amount", "Line Total"])]
    rows = [[i + 1, w.t(b["name"]), b["model"], q, f"{b['price']:,}", f"{q * b['price']:,}"] for i, (b, q) in enumerate(_boq_rows(t, w, t["said"].get("po.qty")))]
    pay = [w.pick(["付款节点", "付款阶段"], ["Milestone", "Payment"]), w.pick(["比例"], ["Percent", "%"]), w.pick(["付款条件"], ["Condition"])]
    prows = [[w.t(n), f"{p}%", w.t(c)] for n, p, c in t["payment"]]
    title = w.pick(["采购订单"], ["PURCHASE ORDER"])
    shape = r.choice(["docx", "pdf", "xlsx", "pdf", "docx"])
    name = r.choice([f"{t['po_no']}.{shape}", f"PO_{t['po_no']}.{shape}", f"采购订单.{shape}"])
    if shape == "docx":
        d = _docx(title, w)
        if r.random() < .5:
            _table(d, list(kv[0]), kv[1:])
        else:
            for k_, v in kv:
                d.add_paragraph(f"{k_}{'：' if w.lang == 'zh' else ': '}{v}")
        _table(d, head, rows)
        d.add_heading(w.pick(["付款方式"], ["Payment"]), 2)
        _table(d, pay, prows)
        return name, _save(d)
    if shape == "pdf":
        two = [[*kv[i], *(kv[i + 1] if i + 1 < len(kv) else ("", ""))] for i in range(0, len(kv), 2)] if r.random() < .4 else [list(x) for x in kv]
        return name, _pdf(title, w, [[[str(c) for c in x] for x in two], [head] + rows, [pay] + prows])
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "PO"
    ws["B1"] = title
    ws["B2"] = NOTE[w.lang]
    y = 4
    for k_, v in kv:
        ws.cell(y, 2, k_)
        ws.cell(y, 4 if r.random() < .5 else 3, v)
        y += 1
    y += 1
    for x in [head] + rows:
        for c, v in enumerate(x):
            ws.cell(y, 2 + c, v)
        y += 1
    y += 1
    for x in [pay] + prows:
        for c, v in enumerate(x):
            ws.cell(y, 2 + c, v)
        y += 1
    return name, _save(wb)


def boq(t, r):
    from openpyxl import Workbook
    w = W(r, r.choice(["zh", "zh", "en"]))
    wb = Workbook()
    ws = wb.active
    ws.title = w.pick(["配置清单", "报价"], ["BOQ", "Quote"])
    ws.append([f"{w.t(t['project'])} {w.pick(['配置清单'], ['Bill of Quantities'])}"])
    ws.append([NOTE[w.lang]])
    if r.random() < .5:
        ws.append([])
    grouped = r.random() < .5
    amt = w.pick(["金额", "合价"], ["Amount", "Total"]) + (f" ({t['cur']})" if r.random() < .6 else "")
    head = [w.pick(["序号", "No."], ["No.", "#"]), w.pick(["名称", "产品名称", "描述"], ["Description", "Item"]), w.pick(["型号", "编码"], ["Model", "Part Number"]), w.pick(["数量"], ["Qty"]), w.pick(["单位"], ["Unit"]), w.pick(["单价"], ["Unit Price"]), amt]
    if not grouped:
        head.insert(1, w.pick(["类别", "分类"], ["Category", "Type"]))
    ws.append(head)
    last = None
    for i, (b, q) in enumerate(_boq_rows(t, w), 1):
        if grouped and b["group"] != last:
            ws.append([None, w.t(b["group"])])
            last = b["group"]
        row = [i, w.t(b["name"]), b["model"], q, w.t(b["unit"]), b["price"], q * b["price"]]
        if not grouped:
            row.insert(1, w.t(b["group"]))
        ws.append(row)
    ws.append([None] * (len(head) - 2) + [w.pick(["合计", "总计"], ["Total", "Grand Total"]), sum(b["amount"] for b in t["boq"])])
    if r.random() < .3:
        x = wb.create_sheet("说明" if w.lang == "zh" else "Notes")
        x.append(["版本", "V1.2"])
        x.append(["有效期", "30 天"])
    return r.choice(["BOQ_v1.2.xlsx", "配置清单.xlsx", "报价清单 v2.xlsx"]), _save(wb)


def sow(t, r):
    w = W(r, r.choice(["zh", "zh", "en"]))
    sec = [(w.pick(["服务范围", "交付范围", "工作范围"], ["Scope of Work", "In Scope"]), t["scope_in"]), (w.pick(["不在范围内", "除外责任", "范围外"], ["Out of Scope", "Exclusions"]), t["scope_out"])]
    pre = [(w.pick(["客户需求", "建设目标"], ["Background", "Objectives"]), t["needs"]), (w.pick(["假设与前提", "前置条件"], ["Assumptions", "Prerequisites"]), [("客户在到货前完成供电改造", "The customer finishes the power work before arrival"), ("现场提供两名配合人员", "Two people on site to help")])]
    chead = [w.pick(["用例", "测试项", "验收项"], ["Test Case", "Test Item"]), w.pick(["方法", "测试方法"], ["Method", "Steps"]), w.pick(["通过标准", "合格标准"], ["Pass Criteria", "Expected"])]
    crow = [[w.t((a, b)), w.t((c, d)), w.t((e, f))] for a, b, c, d, e, f in t["cases"]]
    kv = [(w.pick(["服务级别", "响应级别"], ["Service Level", "SLA"]), w.t(t["sla"])), (w.pick(["操作系统"], ["Operating System"]), t["os"])]
    title = w.pick(["工作说明书"], ["Statement of Work"])
    poc = w.pick(["POC 结果不作为验收用例。"], ["The POC result is not an acceptance case."])
    if r.random() < .75:
        d = _docx(f"{title} {w.t(t['project'])}", w)
        style = r.choice(["List Bullet", "List Number", "text"])
        for h, items in [pre[0]] + sec + [pre[1]]:
            if not items:
                continue
            d.add_heading(h, 1)
            for i, x in enumerate(items, 1):
                d.add_paragraph(w.t(x) if style != "text" else f"{i}. {w.t(x)}", style=None if style == "text" else style)
        d.add_heading(w.pick(["服务级别与软件"], ["Service level and software"]), 1)
        for a, b in kv:
            d.add_paragraph(f"{a}{'：' if w.lang == 'zh' else ': '}{b}")
        if crow:
            d.add_heading(w.pick(["验收"], ["Acceptance"]), 1)
            _table(d, chead, crow)
        d.add_paragraph(poc)
        return r.choice(["SOW.docx", "工作说明书 v1.docx", "SOW_draft.docx"]), _save(d)
    parts = []
    for h, items in [pre[0]] + sec + [pre[1]]:
        if items:
            parts += [h] + [f"{i}. {w.t(x)}" for i, x in enumerate(items, 1)]
    parts += [[list(x) for x in kv]] + ([[chead] + crow] if crow else []) + [poc]
    return "SOW.pdf", _pdf(title, w, parts)


def minutes(t, r):
    w = W(r, r.choice(["zh", "zh", "zh", "en"]))
    arr, acc = t["said"].get("minutes.arrival", t["arrival"]), t["said"].get("minutes.accept_date", t["accept_date"])
    lines = [w.pick([f"设备到货日期为{w.d(arr)}，请仓库提前安排。", f"到货：{w.d(arr)}"], [f"Goods arrival: {w.d(arr)}", f"Delivery date is {w.d(arr)}, the warehouse is informed."]),
             w.pick([f"计划{w.d(acc)}完成初验。" if False else f"初验日期定为{w.d(acc)}。", f"初验：{w.d(acc)}"], [f"Acceptance date: {w.d(acc)}", f"Provisional acceptance is {w.d(acc)}."]),
             w.pick(["第三方网卡由客户采购。"], ["The customer buys the third-party cards."])]
    head = [w.pick(["评审条件", "遗留问题", "行动项"], ["Action Item", "Condition"]), w.pick(["责任人", "负责人"], ["Owner"]), w.pick(["完成日期", "截止日期"], ["Due Date", "Deadline"]), w.pick(["状态"], ["Status"])]
    rows = [[w.t(c), o, w.d(d_), w.pick(["进行中"], ["Open"])] for c, o, d_ in t["conditions"]]
    title = w.pick(["方案评审会议纪要"], ["Minutes of the solution review"])
    if r.random() < .3:
        c = "：" if w.lang == "zh" else ": "
        txt = [title, NOTE[w.lang], f"{w.pick(['项目名称'], ['Project'])}{c}{w.t(t['project'])}", f"{w.pick(['评审结论'], ['Decision'])}{c}{w.t(t['decision'])}", ""] + lines + ["", "| " + " | ".join(head) + " |", "|" + "---|" * 4] + ["| " + " | ".join(x) + " |" for x in rows]
        return "会议纪要.md" if r.random() < .5 else "SRB minutes.txt", "\n".join(txt).encode()
    d = _docx(title, w)
    for a, b in [(w.pick(["项目名称"], ["Project"]), w.t(t["project"])), (w.pick(["评审结论", "结论"], ["Decision", "Review Result"]), w.t(t["decision"]))]:
        d.add_paragraph(f"{a}{'：' if w.lang == 'zh' else ': '}{b}")
    for ln in lines:
        d.add_paragraph(ln)
    _table(d, head, rows)
    return r.choice(["SRB会议纪要.docx", "方案评审结论.docx", "Meeting minutes.docx"]), _save(d)


def survey(t, r):
    from openpyxl import Workbook
    w = W(r, r.choice(["zh", "zh", "zh", "en"]))
    head = [w.pick(["检查项", "勘察项"], ["Check Item", "Item"]), w.pick(["要求"], ["Requirement"]), w.pick(["现场情况", "实测", "现状"], ["Actual", "Found"]), w.pick(["结论", "是否满足"], ["Result"])]
    ok, no = w.pick(["满足"], ["OK"]), w.pick(["不满足"], ["Not OK"])
    rows = [[w.pick(["单柜供电上限", "单柜供电能力"], ["Rack Power Limit", "Power limit per rack"]), f">= {t['rack_kw']} kW", f"{t['rack_limit']} kW", ok if t["rack_kw"] <= t["rack_limit"] else no],
            [w.pick(["机房供电余量", "可用供电"], ["Available Power", "Site power available"]), f">= {t['total_kw']} kW", f"{t['total_limit']} kW", ok],
            [w.pick(["可用机位", "空余机位"], ["Free Rack Positions", "Available racks"]), str(t["racks"]), str(t["rack_free"]), ok],
            [w.pick(["制冷方式"], ["Cooling"]), w.t(t["cooling"]), w.t(t["cooling"]), ok],
            [w.pick(["楼面承重", "承重上限"], ["Floor Load Limit"]), f">= {t['weight']} kg/m2", f"{t['floor']} kg/m2", ok]]
    if r.random() < .5:
        wb = Workbook()
        ws = wb.active
        ws.title = w.pick(["工勘表"], ["Site survey"])
        ws.append([w.pick(["现场工勘表"], ["Site survey"]), w.t(t["customer"])])
        ws.append([NOTE[w.lang]])
        ws.append([])
        for x in [head] + rows:
            ws.append(x)
        return r.choice(["工勘表.xlsx", "Site survey.xlsx"]), _save(wb)
    d = _docx(w.pick(["现场工勘报告"], ["Site survey report"]), w)
    _table(d, head, rows)
    return r.choice(["工勘报告.docx", "Site survey.docx"]), _save(d)


def plan(t, r):
    from openpyxl import Workbook
    w = W(r, r.choice(["zh", "zh", "en"]))
    dates = [(("到货", "Goods arrival"), t["arrival"] - dt.timedelta(days=2), t["arrival"]), (("开始安装", "Installation start"), t["install_start"], t["install_start"] + dt.timedelta(days=6)), (("系统调试", "Commissioning"), t["install_start"] + dt.timedelta(days=7), t["accept_date"] - dt.timedelta(days=5)), (("初验", "Provisional acceptance"), t["accept_date"] - dt.timedelta(days=4), t["accept_date"]), (("终验", "Final acceptance"), t["final_date"] - dt.timedelta(days=3), t["final_date"])]
    wb = Workbook()
    ws = wb.active
    ws.title = w.pick(["里程碑", "计划"], ["Milestones", "Schedule"])
    ws.append([w.pick(["交付计划"], ["Delivery plan"]), w.t(t["project"])])
    ws.append([NOTE[w.lang]])
    ws.append([])
    ws.append([w.pick(["里程碑", "任务"], ["Milestone", "Task"]), w.pick(["开始日期", "开始"], ["Start", "Start Date"]), w.pick(["完成日期", "结束日期"], ["End", "Finish"]), w.pick(["负责人", "责任人"], ["Owner"])])
    native = r.random() < .5
    for i, (n, a, b) in enumerate(dates):
        ws.append([w.t(n), a if native else w.d(a), b if native else w.d(b), t["owners"][i % 5]])
    ws = wb.create_sheet(w.pick(["职责分工", "RACI"], ["RACI"]))
    ws.append([w.pick(["工作项", "工作内容"], ["Activity", "Task"]), w.pick(["我方", "厂商"], ["Vendor", "Supplier"]), w.pick(["客户"], ["Customer"]), w.pick(["分包商"], ["Subcontractor"])])
    for z, e, a, b, c in t["raci"]:
        ws.append([w.t((z, e)), a, b, c])
    ws = wb.create_sheet(w.pick(["人力"], ["Team"]))
    ws.append([w.pick(["角色", "岗位"], ["Role"]), w.pick(["人数"], ["Headcount", "People"]), w.pick(["人天"], ["Man-days"])])
    for n, a, b in t["team"]:
        ws.append([w.t(n), a, b])
    ws = wb.create_sheet(w.pick(["备件"], ["Spares"]))
    ws.append([w.pick(["备件", "备件名称"], ["Spare part"]), w.pick(["数量"], ["Qty"]), w.pick(["存放地点"], ["Location"]), w.pick(["到位日期"], ["Available"])])
    for n, a, b, c in t["spares"]:
        ws.append([w.t(n), a, w.t(b), w.d(c)])
    return r.choice(["交付计划.xlsx", "Delivery plan.xlsx", "项目计划 v3.xlsx"]), _save(wb)


def risk(t, r):
    from openpyxl import Workbook
    w = W(r, r.choice(["zh", "zh", "en"]))
    lv = {"高": "High", "中": "Medium", "低": "Low"}
    head = [w.pick(["序号"], ["No."]), w.pick(["风险描述", "风险"], ["Risk Description", "Risk"]), w.pick(["等级", "影响"], ["Level", "Severity"]), w.pick(["应对措施", "缓解措施", "措施"], ["Mitigation", "Action"]), w.pick(["责任人"], ["Owner"]), w.pick(["计划关闭", "截止日期"], ["Due Date", "Due"])]
    rows = [[i, w.t(x["risk"]), x["level"] if w.lang == "zh" else lv[x["level"]], w.t(x["action"]), x["owner"], w.d(x["due"])] for i, x in enumerate(t["risks"], 1)]
    if r.random() < .7:
        wb = Workbook()
        ws = wb.active
        ws.title = w.pick(["风险清单"], ["Risk register"])
        ws.append([w.pick(["风险清单"], ["Risk register"])])
        ws.append([NOTE[w.lang]])
        for x in [head] + rows:
            ws.append(x)
        return r.choice(["风险清单.xlsx", "Risk register.xlsx"]), _save(wb)
    d = _docx(w.pick(["风险清单"], ["Risk register"]), w)
    _table(d, head, rows)
    return "风险清单.docx", _save(d)


def design(t, r):
    w = W(r, r.choice(["zh", "zh", "en"]))
    c = "：" if w.lang == "zh" else ": "
    d = _docx(w.pick(["方案设计"], ["Solution design"]), w)
    kv = [(w.pick(["机柜数量", "机柜数"], ["Racks", "Number of Racks"]), t["racks"]), (w.pick(["单柜功耗", "单柜功率"], ["Power per Rack", "Rack Power"]), f"{t['rack_kw']} kW"), (w.pick(["总功耗", "整体功耗"], ["Total Power", "Total Load"]), f"{t['total_kw']} kW"),
          (w.pick(["单柜重量"], ["Rack Weight"]), f"{t['weight']} kg"), (w.pick(["组网方式", "组网"], ["Network", "Network Design"]), w.t(t["network"])), (w.pick(["操作系统"], ["Operating System"]), t["os"])]
    if r.random() < .5:
        _table(d, [w.pick(["参数"], ["Parameter"]), w.pick(["数值"], ["Value"])], kv)
    else:
        for a, b in kv:
            d.add_paragraph(f"{a}{c}{b}")
    d.add_heading(w.pick(["第三方部件"], ["Third-party parts"]), 1)
    _table(d, [w.pick(["第三方部件"], ["Third-party Part"]), w.pick(["采购方"], ["Bought by"]), w.pick(["安装方"], ["Installed by"]), w.pick(["维护方"], ["Maintained by"])], [[w.t(x) for x in row] for row in t["third"]])
    return r.choice(["方案设计.docx", "Solution design.docx", "HLD.docx"]), _save(d)


def assess(t, r):
    """Product assessment: compatibility, end-of-life dates, open requests, assumptions."""
    from openpyxl import Workbook
    w = W(r, "zh")
    wb = Workbook()
    ws = wb.active
    ws.title = "兼容性"
    ws.append(["序号", "兼容内容", "主体", "评估结果", "备注"])
    for i, x in enumerate(t["compat"], 1):
        ws.append([i, *x])
    ws = wb.create_sheet("生命周期")
    ws.append(["产品", "EOM时间", "EOS时间", "风险描述", "应对措施", "责任人"])
    for x in t["eox"]:
        ws.append([x[0], w.d(x[1]), w.d(x[2]), "无", "无", x[3]])
    ws = wb.create_sheet("需求单")
    ws.append(["序号", "需求单号", "需求描述", "需求状态", "当前进展", "计划关闭日期", "责任人"])
    for i, x in enumerate(t["requests"], 1):
        ws.append([i, x[0], x[1], x[2], x[3], w.d(x[4]), x[5]])
    ws = wb.create_sheet("关键假设")
    ws.append(["领域", "假设描述", "落地策略", "计划关闭日期", "责任人", "假设风险级别"])
    for x in t["assumptions"]:
        ws.append([x[0], x[1], x[2], w.d(x[3]), x[4], x[5]])
    return r.choice(["产品评估表.xlsx", "兼容性与生命周期评估.xlsx"]), _save(wb)


def tender(t, r):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "SOC"
    ws.append(["标书条款答复（虚构示例）"])
    ws.append(["序号", "条款", "SOC答复", "答复人", "风险描述", "应对措施"])
    for i, x in enumerate(t["soc"], 1):
        ws.append([i, *x])
    return "SOC答复.xlsx", _save(wb)


def photo(t, r, i: int):
    """A drawn stand-in for a site photo: racks, cable tray, floor. It says it is a drawing."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (1280, 860), (226, 230, 235))
    d = ImageDraw.Draw(im)
    d.polygon([(0, 640), (1280, 640), (1280, 860), (0, 860)], fill=(176, 182, 190))
    n = r.randint(4, 7)
    wd = 1100 // n
    for k in range(n):
        x = 90 + k * wd
        d.rectangle([x, 190, x + wd - 14, 690], fill=(44, 50, 60), outline=(20, 24, 30), width=4)
        for y in range(210, 670, 26):
            d.rectangle([x + 10, y, x + wd - 26, y + 18], fill=(66, 74, 88) if r.random() < .72 else (120, 36, 44))
            d.ellipse([x + 16, y + 6, x + 22, y + 12], fill=(90, 220, 130))
    d.rectangle([40, 110, 1240, 146], fill=(150, 158, 168))
    for k in range(40, 1240, 40):
        d.line([k, 110, k + 20, 146], fill=(110, 118, 128), width=3)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88)
    return [f"现场照片_机柜列{i}.jpg", f"现场照片_线缆桥架{i}.jpg", f"IMG_20{270000 + i}.jpg"][i % 3], b.getvalue()


def papers(t: dict, photos: int = 2) -> dict[str, bytes]:
    out = {}
    for i, f in enumerate((po, boq, sow, minutes, survey, plan, risk, design, assess, tender)):
        n, b = f(t, random.Random(t["seed"] * 101 + i))
        out[n] = b
    for i in range(photos):
        n, b = photo(t, random.Random(t["seed"] * 7 + i), i)
        out[n] = b
    return out


def answer_key(t: dict) -> dict:
    d = lambda v: v.isoformat()     # noqa: E731
    m = lambda v: {"n": float(v), "cur": t["cur"]}      # noqa: E731
    f = {"project": t["project"], "customer": t["customer"], "po_no": t["po_no"], "po_date": d(t["po_date"]), "amount": m(t["amount"]), "service_amount": m(t["service_amount"]), "arrival": d(t["arrival"]), "install_start": d(t["install_start"]),
         "accept_date": d(t["accept_date"]), "final_date": d(t["final_date"]), "ma_start": t["ma_start"], "ma_years": t["ma_years"], "sla": t["sla"], "racks": t["racks"], "rack_free": t["rack_free"], "rack_kw": t["rack_kw"], "rack_limit": t["rack_limit"],
         "total_kw": t["total_kw"], "total_limit": t["total_limit"], "cooling": t["cooling"], "floor": t["floor"], "weight": t["weight"], "os": t["os"], "network": t["network"], "decision": t["decision"]}
    rows = {"boq": [(b["name"], b["qty"], b["amount"]) for b in t["boq"]], "payment": [(a, b) for a, b, _ in t["payment"]], "raci": [(x[0], x[1]) for x in t["raci"]], "risks": [x["risk"] for x in t["risks"]], "cases": [(x[0], x[1]) for x in t["cases"]],
            "conditions": [x[0] for x in t["conditions"]], "team": [x[0] for x in t["team"]], "third": [x[0] for x in t["third"]], "spares": [x[0] for x in t["spares"]], "milestones": 5, "site": 5, "compat": 4, "eox": 3, "requests": 2, "assumptions": 2, "soc": len(t["soc"])}
    expect = {"arrival_clash": "arrival", "po_clash": "accept_date", "boq_sum": "boq_sum", "qty": "qty", "rack_power": "rack_power", "risk_owner": "risk_owner", "no_cases": "cases", "no_out": "scope_out"}
    return {"fields": f, "tables": rows, "lists": {"scope_in": t["scope_in"], "scope_out": t["scope_out"], "needs": t["needs"]}, "problems": [expect[p] for p in t["problems"]] + [i for i, z in (("os", "操作系统安装"), ("alarm", "告警监控接入")) if z not in [x[0] for x in t["raci"]]]}


def measure(seeds: range, kind: str = "dtrb", show: bool = True) -> dict:
    """Read every paper of every project and compare with the answers. Counts, and each miss with what was read instead."""
    from . import agree
    from . import papers as P
    k = P.kind(kind)
    c = {"fields": 0, "right": 0, "wrong": 0, "missing": 0, "rows": 0, "rows_right": 0, "rows_extra": 0, "roles": 0, "roles_right": 0, "problems": 0, "found": 0, "false_alarm": 0, "list_items": 0, "list_right": 0}
    miss: list[str] = []

    def eq(a, b):
        return any(P.same(a, x) for x in b) if isinstance(b, tuple) else P.same(a, b)
    want_role = ["po", "boq", "sow", "minutes", "survey", "plan", "risk", "design", "assess", "tender"]
    for seed in seeds:
        t = make(seed)
        key = answer_key(t)
        digs = [P.digest(k, n, b) for n, b in papers(t, 1).items()]
        for d, role in zip(digs, want_role):
            c["roles"] += 1
            if d["role"] == role:
                c["roles_right"] += 1
            else:
                miss.append(f"{seed} role {d['name']}: {d['role']}, should be {role}")
        s = agree.settle(k, digs)
        for fid, v in key["fields"].items():
            c["fields"] += 1
            g = s["fields"].get(fid)
            if not g:
                c["missing"] += 1
                miss.append(f"{seed} {fid}: missing")
            elif eq(g["value"], v):
                c["right"] += 1
            else:
                c["wrong"] += 1
                miss.append(f"{seed} {fid}: read {g['value']!r} from {g['paper']} {g['loc']} ({g['how']}), should be {v!r}")
        for tid, want in key["tables"].items():
            got = (s["tables"].get(tid) or {}).get("rows") or []
            n = want if isinstance(want, int) else len(want)
            c["rows"] += n
            if isinstance(want, int):
                c["rows_right"] += min(n, len(got))
            else:
                first = {"boq": "name", "payment": "name", "raci": "task", "risks": "risk", "cases": "case", "conditions": "cond", "team": "role", "third": "part", "spares": "part"}[tid]
                for x in want:
                    nm = x[0] if isinstance(x[0], tuple) else x
                    hit = next((g for g in got if any(P.same(g.get(first), y) for y in nm)), None)
                    good = hit is not None and (tid != "boq" or (P.number_of(hit["qty"]) == x[1] and agree._amount(hit.get("amount")) == x[2]))
                    c["rows_right"] += good
                    if not good:
                        miss.append(f"{seed} {tid} row {nm}: {hit}")
            c["rows_extra"] += max(0, len(got) - n)
            if len(got) > n:
                miss.append(f"{seed} {tid}: {len(got)} rows, should be {n}")
        for lid, want in key["lists"].items():
            got = (s["lists"].get(lid) or {}).get("items") or []
            c["list_items"] += len(want)
            good = sum(any(P.same(g, y) for g in got for y in x) for x in want)
            c["list_right"] += good
            if good < len(want) or len(got) > len(want):
                miss.append(f"{seed} list {lid}: read {got}, should be {want}")
        seen = set(s["conflicts"]) | {x["id"] for x in s["checks"] if x["state"] == "fail" and not x["id"].startswith("clash:")}
        for p in key["problems"]:
            c["problems"] += 1
            c["found"] += p in seen
            if p not in seen:
                miss.append(f"{seed} problem not seen: {p}")
        for x in seen - set(key["problems"]):
            c["false_alarm"] += 1
            miss.append(f"{seed} false alarm: {x} {next((q['detail'] for q in s['checks'] if q['id'] == x), '') or [(g['show'], g['paper']) for g in [s['fields'].get(x)] + (s['fields'].get(x) or {}).get('clash', []) if g]}")
    if show:
        print(json.dumps(c, ensure_ascii=False))
    return {"counts": c, "miss": miss}


def write(out: Path, n: int, seed: int, photos: int = 2) -> None:
    for s in range(seed, seed + n):
        t = make(s)
        d = out / f"project-{s:03d}"
        d.mkdir(parents=True, exist_ok=True)
        for name, blob in papers(t, photos).items():
            (d / name).write_bytes(blob)
        (out / f"project-{s:03d}.truth.json").write_text(json.dumps(answer_key(t), ensure_ascii=False, indent=1), "utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="simulate")
    ap.add_argument("out", nargs="?")
    ap.add_argument("-n", type=int, default=24)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--measure", action="store_true", help="read the papers back and compare with the answers")
    a = ap.parse_args(argv)
    if a.out:
        write(Path(a.out), a.n, a.seed)
    if a.measure or not a.out:
        r = measure(range(a.seed, a.seed + a.n))
        print("\n".join(r["miss"][:60]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
