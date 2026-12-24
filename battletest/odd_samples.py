"""Finished files of many kinds with invented content: what people hand over as "make it like this"."""
import io

import openpyxl
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

G = Side(style="thin", color="999999")
BOX = Border(G, G, G, G)


def _save(x) -> bytes:
    b = io.BytesIO()
    x.save(b)
    return b.getvalue()


def _cell(ws, at, v, bold=False, bg=None, fmt=None, box=True, size=10, al=None):
    c = ws[at]
    c.value, c.font = v, Font(name="Microsoft YaHei", bold=bold, size=size)
    if bg:
        c.fill = PatternFill("solid", fgColor=bg)
    if fmt:
        c.number_format = fmt
    if box:
        c.border = BOX
    if al:
        c.alignment = Alignment(horizontal=al)


def quotation() -> bytes:
    """A form on top, a priced list with formulas, totals, terms below."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "报价单"
    ws.merge_cells("A1:F1")
    _cell(ws, "A1", "示例贸易公司 报价单", True, size=18, box=False, al="center")
    for r, (a, b, c, d) in enumerate((("客户：", "旧客户甲", "报价日期：", "2025-02-01"), ("联系人：", "旧联系人", "有效期：", "30 天")), 2):
        for k, v in zip("ABDE", (a, b, c, d)):
            _cell(ws, f"{k}{r}", v, k in "AD", box=False)
    for k, v in zip("ABCDEF", ("序号", "产品", "规格", "数量", "单价（元）", "金额（元）")):
        _cell(ws, f"{k}5", v, True, "1F3864")
        ws[f"{k}5"].font = Font(name="Microsoft YaHei", bold=True, color="FFFFFF")
    for i, (p, s, q, u) in enumerate((("旧产品一", "A 型", 10, 1200), ("旧产品二", "B 型", 4, 3500.5), ("旧产品三", "C 型", 2, 800)), 6):
        for k, v in zip("ABCDEF", (i - 5, p, s, q, u, f"=D{i}*E{i}")):
            _cell(ws, f"{k}{i}", v, fmt="#,##0.00" if k in "EF" else None)
    _cell(ws, "A9", "合计", True, "DDEBF7")
    for k in "BCDE":
        _cell(ws, f"{k}9", None, bg="DDEBF7")
    _cell(ws, "F9", "=SUM(F6:F8)", True, "DDEBF7", "#,##0.00")
    for r, t in enumerate(("说明：", "1. 以上价格含税，不含运费。", "2. 付款方式：预付 30%，到货付 70%。"), 11):
        _cell(ws, f"A{r}", t, r == 11, box=False)
    for k, w in zip("ABCDEF", (8, 26, 14, 9, 14, 16)):
        ws.column_dimensions[k].width = w
    return _save(wb)


def two_tables() -> bytes:
    """One sheet, two different tables under their own headings."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "月度概况"
    _cell(ws, "A1", "一、人员情况", True, box=False, size=12)
    for k, v in zip("ABC", ("部门", "人数", "变化")):
        _cell(ws, f"{k}2", v, True, "FCE4D6")
    for r, row in enumerate((("旧部门甲", 12, 1), ("旧部门乙", 8, -1)), 3):
        for k, v in zip("ABC", row):
            _cell(ws, f"{k}{r}", v)
    _cell(ws, "A7", "二、设备情况", True, box=False, size=12)
    for k, v in zip("ABCD", ("设备", "状态", "负责人", "备注")):
        _cell(ws, f"{k}8", v, True, "E2EFDA")
    for r, row in enumerate((("旧设备一", "正常", "旧人一", "已保养"), ("旧设备二", "维修", "旧人二", "等备件")), 9):
        for k, v in zip("ABCD", row):
            _cell(ws, f"{k}{r}", v)
    for k, w in zip("ABCD", (18, 12, 14, 24)):
        ws.column_dimensions[k].width = w
    return _save(wb)


def form_only() -> bytes:
    """A form with no list at all: label, value, label, value."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "申请表"
    ws.merge_cells("A1:D1")
    _cell(ws, "A1", "设备借用申请表", True, size=16, al="center")
    for r, row in enumerate((("申请人", "旧人甲", "部门", "旧部门"), ("设备名称", "旧相机", "数量", 1), ("借用日期", "2025-01-02", "归还日期", "2025-01-09")), 2):
        for k, v in zip("ABCD", row):
            _cell(ws, f"{k}{r}", v, k in "AC", "F2F2F2" if k in "AC" else None)
    ws.merge_cells("B5:D5")
    _cell(ws, "A5", "用途说明", True, "F2F2F2")
    _cell(ws, "B5", "旧活动拍照用，旧地点。")
    for k, w in zip("ABCD", (14, 26, 14, 26)):
        ws.column_dimensions[k].width = w
    return _save(wb)


def schedule() -> bytes:
    """A matrix: people down, days across, marks in the cells."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "排班表"
    for k, v in zip("ABCDEF", ("姓名", "周一", "周二", "周三", "周四", "周五")):
        _cell(ws, f"{k}1", v, True, "BDD7EE", al="center")
    for r, row in enumerate((("旧人一", "早", "早", "晚", "休", "早"), ("旧人二", "晚", "休", "早", "早", "晚"), ("旧人三", "休", "晚", "晚", "早", "早")), 2):
        for k, v in zip("ABCDEF", row):
            _cell(ws, f"{k}{r}", v, bg={"早": "E2EFDA", "晚": "FCE4D6"}.get(v), al="center")
    return _save(wb)


def _shade(cell, fill):
    e = OxmlElement("w:shd")
    e.set(qn("w:val"), "clear")
    e.set(qn("w:fill"), fill)
    cell._tc.get_or_add_tcPr().append(e)


def _p(d, t, size=11, bold=False, color=None, al=None, style=None):
    p = d.add_paragraph(style=style)
    r = p.add_run(t)
    r.font.size, r.bold = Pt(size), bold
    if color:
        r.font.color.rgb = RGBColor.from_string(color)
    if al:
        p.alignment = al
    return p


def contract() -> bytes:
    d = Document()
    _p(d, "设备采购合同", 20, True, al=AL.CENTER)
    _p(d, "甲方：旧甲方公司")
    _p(d, "乙方：旧乙方公司")
    _p(d, "合同编号：OLD-2025-001")
    for h, ps in (("第一条 采购内容", ["乙方向甲方提供旧设备 5 台，型号为 X100，单价人民币 2,000 元。", "设备技术要求见附件。"]), ("第二条 交付", ["乙方应于 2025 年 3 月 1 日前将设备送达旧仓库。"]),
                  ("第三条 付款", ["合同签订后 5 个工作日内，甲方支付合同总额的 30%。", "验收合格后 10 个工作日内支付剩余 70%。"]), ("第四条 违约责任", ["逾期交付的，每日按合同总额的 0.1% 支付违约金。"])):
        _p(d, h, 13, True)
        for t in ps:
            _p(d, t)
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "甲方（盖章）：\n日期：", "乙方（盖章）：\n日期："
    return _save(d)


def resume() -> bytes:
    d = Document()
    _p(d, "旧名字", 26, True, "1F4E79")
    _p(d, "old.name@example.com | 000-0000 | 旧城市", 10, color="7F7F7F")
    for h, items in (("WORK EXPERIENCE", (("Old Role, Old Company", "Jan 2020 - Dec 2022", ["Ran the old warehouse with 12 people", "Cut the old cost by 15%"]), ("Older Role, Older Company", "2017 - 2019", ["Did older things"]))), ("EDUCATION", (("Old Degree, Old University", "2013 - 2017", []),))):
        _p(d, h, 13, True, "1F4E79")
        for role, when, bs in items:
            p = _p(d, role, 11, True)
            r = p.add_run("\t" + when)
            r.italic, r.font.size = True, Pt(10)
            for b in bs:
                d.add_paragraph(b, style="List Bullet")
    _p(d, "SKILLS", 13, True, "1F4E79")
    _p(d, "Old skill A, old skill B, old skill C")
    return _save(d)


def letter() -> bytes:
    d = Document()
    _p(d, "1 February 2025", al=AL.RIGHT)
    _p(d, "Dear Old Customer,")
    _p(d, "Subject: Change of delivery address for order OLD-77", bold=True)
    _p(d, "Thank you for your order of 1 February. We are writing to tell you that the old warehouse will close on 15 February.")
    _p(d, "From that day all goods will be sent from our new site. Prices and delivery times stay the same.")
    _p(d, "Please contact us if you have any questions.")
    _p(d, "Yours sincerely,")
    _p(d, "Old Sender\nOld Company")
    return _save(d)


def sop() -> bytes:
    """Headings with styles, numbered steps, a caution box, a table of parts."""
    d = Document()
    d.add_heading("旧机器清洁作业指导书", 0)
    d.add_heading("1 目的", 1)
    _p(d, "规定旧机器的清洁方法，防止旧零件生锈。")
    d.add_heading("2 所需工具", 1)
    t = d.add_table(rows=3, cols=3, style="Light Grid Accent 1")
    for r, row in enumerate((("名称", "数量", "用途"), ("旧刷子", "1", "刷灰"), ("旧抹布", "2", "擦干"))):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    d.add_heading("3 操作步骤", 1)
    for s in ("关掉旧机器电源，等 5 分钟。", "用旧刷子清理灰尘。", "用旧抹布擦干。"):
        d.add_paragraph(s, style="List Number")
    b = d.add_table(rows=1, cols=1)
    b.cell(0, 0).text = "注意：没有断电之前不要打开旧盖子。"
    _shade(b.cell(0, 0), "FFF2CC")
    d.add_heading("4 记录", 1)
    _p(d, "清洁后在旧记录表签字。")
    return _save(d)


ALL = {"quotation.xlsx": quotation, "two_tables.xlsx": two_tables, "form_only.xlsx": form_only, "schedule.xlsx": schedule, "contract.docx": contract, "resume.docx": resume, "letter.docx": letter, "sop.docx": sop}
