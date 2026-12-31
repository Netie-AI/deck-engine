"""Invented plan whose steps are not in source order. No real company, person or customer names."""
from __future__ import annotations

import io

from docx import Document
from pptx import Presentation
from pptx.dml.color import RGBColor as PPT
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn as pqn
from pptx.util import Emu, Pt as Ppt

NAVY = PPT(0x1F, 0x4E, 0x79)
INK = PPT(0x22, 0x22, 0x22)
WHITE = PPT(0xFF, 0xFF, 0xFF)
CARD = PPT(0xE8, 0xF0, 0xF8)

STEPS = ("学", "训", "战")
REQUEST = "按 学/训/战 三步，用季度，不要人名，再给一份 Excel，第1张表 编号/步骤/事项/季度/状态"
SHORT_LABEL = "旧标"
MODEL_LABEL = "训"
PERSON = "林样例"
CUSTOMER = "青禾客户"
ORG = "青禾组织"

# Source order is 战, 学, 训, 学, 战. Equal chunks would put the first rows in 学.
PLAN_ROWS = (
    {"step": "战", "item": "夜间值班", "action": "完成夜间值班", "target": "值班记录",
     "due": "04-18", "quarter": "2026年2季度", "status": "未开始", "status_quote": "未开始",
     "evidence": "值班记录", "evidence_quote": "夜间值班"},
    {"step": "学", "item": "制度阅读", "action": "完成制度阅读", "target": "阅读签字",
     "due": "01-16", "quarter": "2026年1季度", "status": "未开始", "status_quote": "未开始",
     "evidence": "阅读签字", "evidence_quote": "制度阅读"},
    {"step": "训", "item": "跟岗练习", "action": "完成跟岗练习", "target": "练习记录",
     "due": "02-20", "quarter": "2026年1季度", "status": "未开始", "status_quote": "未开始",
     "evidence": "练习记录", "evidence_quote": "跟岗练习"},
    {"step": "学", "item": "安全课", "action": "参加安全课", "target": "签到",
     "due": "01-10", "quarter": "2026年1季度", "status": "已完成", "status_quote": "状态: 已完成",
     "evidence": "签到", "evidence_quote": "安全课"},
    {"step": "战", "item": "独立巡检", "action": "完成独立巡检", "target": "巡检报告",
     "due": "05-08", "quarter": "2026年2季度", "status": "未开始", "status_quote": "未开始",
     "evidence": "巡检报告", "evidence_quote": "独立巡检"},
    {"step": "学", "item": "年前收尾", "action": "完成年前收尾", "target": "收尾清单",
     "due": "12-28", "quarter": "2025年4季度", "status": "未开始", "status_quote": "未开始",
     "evidence": "收尾清单", "evidence_quote": "年前收尾"},
)


def _ea(run, name="Microsoft YaHei"):
    run.font.name = name
    rpr = run._r.get_or_add_rPr()
    ea = rpr.find(pqn("a:ea"))
    if ea is None:
        from lxml import etree
        ea = etree.SubElement(rpr, pqn("a:ea"))
    ea.set("typeface", name)


def _box(slide, x, y, w, h, text, size=14, bold=False, color=INK, fill=None):
    if fill is not None:
        sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(x), Emu(y), Emu(w), Emu(h))
        sh.fill.solid()
        sh.fill.fore_color.rgb = fill
        sh.line.fill.background()
        tf = sh.text_frame
    else:
        sh = slide.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
        tf = sh.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    r = p.add_run()
    r.text = text
    r.font.size = Ppt(size)
    r.font.bold = bold
    r.font.color.rgb = color
    _ea(r)
    return sh


def template_pptx() -> bytes:
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    blank = prs.slide_layouts[6]
    s1 = prs.slides.add_slide(blank)
    _box(s1, 0, 0, 12192000, 640000, "样例封面标题请替换", 26, True, WHITE, NAVY)
    _box(s1, 280000, 700000, 900000, 360000, SHORT_LABEL, 16, True, WHITE, NAVY)
    cards = [
        (280000, 1140000, 3600000, 2000000, "人员", "模板旧句：请在此填写本周进展"),
        (4080000, 1140000, 3600000, 2000000, "能力", "xx"),
        (7880000, 1140000, 4000000, 2000000, "场景", "xx"),
        (280000, 3300000, 3600000, 2000000, "关键行动", "xx"),
        (4080000, 3300000, 3600000, 2000000, "支持", "xx"),
        (7880000, 3300000, 4000000, 2000000, "本周重点", "模板旧句：此处原是样例说明"),
    ]
    for x, y, w, h, title, body in cards:
        _box(s1, x, y, w, h, title, 16, True, WHITE, NAVY)
        _box(s1, x + 100000, y + 420000, w - 200000, h - 520000, body, 14, False, INK, CARD)
    s2 = prs.slides.add_slide(blank)
    _box(s2, 0, 0, 12192000, 640000, "样例计划表标题请替换", 26, True, WHITE, NAVY)
    table = s2.shapes.add_table(4, 4, Emu(280000), Emu(800000), Emu(11600000), Emu(5200000)).table
    heads = ["类别", "事项", "行动", "季度"]
    cats = ["学", "训", "战"]
    for c, h in enumerate(heads):
        cell = table.cell(0, c)
        cell.text = h
        for p in cell.text_frame.paragraphs:
            for r in p.runs:
                r.font.size = Ppt(12)
                r.font.bold = True
                r.font.color.rgb = WHITE
                _ea(r)
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY
    for r, cat in enumerate(cats, 1):
        vals = [cat, "旧表事项", "旧行动", "旧季度"]
        for c, val in enumerate(vals):
            cell = table.cell(r, c)
            cell.text = val
            for p in cell.text_frame.paragraphs:
                for run in p.runs:
                    run.font.size = Ppt(11)
                    run.font.color.rgb = INK
                    _ea(run)
    table.cell(1, 2).merge(table.cell(1, 3))
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _add_table(doc, headers, rows):
    t = doc.add_table(rows=1 + len(rows), cols=len(headers))
    t.style = "Table Grid"
    for i, h in enumerate(headers):
        t.rows[0].cells[i].text = h
    for r, row in enumerate(rows, 1):
        for c, val in enumerate(row):
            t.rows[r].cells[c].text = str(val)
    doc.add_paragraph("")


def plan_docx() -> bytes:
    doc = Document()
    doc.add_paragraph("林样例 站点学员发展计划（虚构）")
    doc.add_paragraph("新人：林样例    岗位：站点学员    导师：周样例    客户：青禾客户    单位：青禾组织")
    doc.add_paragraph("周期：2026-01-06 至 2026-06-26")
    doc.add_paragraph("说明：全部数据为虚构。段落里的行动：每周五复盘，截止 转正前。工具名 Qwen3-4B 不是日期。")
    _add_table(doc, ["阶段", "步骤", "起止", "重点"], [
        ["第一阶段", "学", "2026-01-06 至 2026-02-14", "制度"],
        ["第二阶段", "训", "2026-02-15 至 2026-03-28", "跟岗"],
        ["第三阶段", "战", "2026-03-29 至 2026-06-26", "独立"],
    ])
    _add_table(doc, ["日期", "事项", "行动", "状态", "步骤"], [
        ["04-18", "夜间值班", "完成夜间值班", "未开始", "战"],
        ["01-16", "制度阅读", "完成制度阅读", "未开始", "学"],
        ["02-20", "跟岗练习", "完成跟岗练习", "未开始", "训"],
        ["01-10", "安全课", "参加安全课", "已完成", "学"],
        ["05-08", "独立巡检", "完成独立巡检", "未开始", "战"],
        ["12-28", "年前收尾", "完成年前收尾", "未开始", "学"],
    ])
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
