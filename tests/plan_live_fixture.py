"""Invented Chinese plan for the live front-page path. No real company, person or product names."""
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

RESIDUE = (
    "模板旧句：请在此填写本周进展",
    "模板旧句：此处原是样例说明",
    "旧表事项甲",
    "旧表事项乙",
)
STEPS = ("摸底", "跟岗", "独立上站", "复盘")
XLSX_COLS = ("编号", "步骤", "事项", "季度", "状态")
REQUEST = (
    "按这份样例做两页计划，四步：摸底、跟岗、独立上站、复盘，用季度，再给一份 Excel，"
    "列：编号、步骤、事项、季度、状态"
)


def _ea(run, name="Microsoft YaHei"):
    run.font.name = name
    rpr = run._r.get_or_add_rPr()
    ea = rpr.find(pqn("a:ea"))
    if ea is None:
        from lxml import etree
        ea = etree.SubElement(rpr, pqn("a:ea"))
    ea.set("typeface", name)


def _box(slide, x, y, w, h, text, size=14, bold=False, color=INK, fill=None, align=PP_ALIGN.LEFT):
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
    tf._txBody.bodyPr.set("anchor", "t")
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = text
    r.font.size = Ppt(size)
    r.font.bold = bold
    r.font.color.rgb = color
    _ea(r)
    return sh


def template_pptx() -> bytes:
    """Two slides: named cards, two unrecognized cards with leftover sentences, then a table."""
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    blank = prs.slide_layouts[6]
    s1 = prs.slides.add_slide(blank)
    _box(s1, 0, 0, 12192000, 640000, "样例封面标题请替换", 26, True, WHITE, NAVY)
    cards = [
        (280000, 780000, 3600000, 2300000, "人员", "模板旧句：请在此填写本周进展"),
        (4080000, 780000, 3600000, 2300000, "能力", "xx"),
        (7880000, 780000, 4000000, 2300000, "场景", "xx"),
        (280000, 3240000, 3600000, 2300000, "关键行动", "xx"),
        (4080000, 3240000, 3600000, 2300000, "支持", "xx"),
        (7880000, 3240000, 4000000, 2300000, "本周重点", "模板旧句：此处原是样例说明"),
        (280000, 5680000, 11600000, 980000, "补充说明", "模板旧句：请在此填写本周进展"),
    ]
    for x, y, w, h, title, body in cards:
        _box(s1, x, y, w, h, title, 16, True, WHITE, NAVY)
        _box(s1, x + 100000, y + 420000, w - 200000, h - 520000, body, 14, False, INK, CARD)
    s2 = prs.slides.add_slide(blank)
    _box(s2, 0, 0, 12192000, 640000, "样例计划表标题请替换", 26, True, WHITE, NAVY)
    rows, cols = 8, 6
    table = s2.shapes.add_table(rows, cols, Emu(280000), Emu(800000), Emu(11600000), Emu(5600000)).table
    heads = ["事项", "截止日期", "编号", "阶段", "行动", "可衡量目标"]
    leftover = [
        ["旧表事项甲", "2020-01-01", "T1", "旧阶段", "旧行动", "旧目标"],
        ["旧表事项乙", "2020-01-02", "T2", "旧阶段", "旧行动", "旧目标"],
    ]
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
    for r in range(1, rows):
        src = leftover[r - 1] if r - 1 < len(leftover) else ["旧表事项甲", "xx", "xx", "xx", "xx", "xx"]
        for c in range(cols):
            cell = table.cell(r, c)
            cell.text = src[c]
            for p in cell.text_frame.paragraphs:
                for run in p.runs:
                    run.font.size = Ppt(11)
                    run.font.color.rgb = INK
                    _ea(run)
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
    """Phase table with steps, a date-first deadline table, passed exams, done courses."""
    doc = Document()
    doc.add_paragraph("陈样例 站点学员发展计划（虚构）")
    doc.add_paragraph("新人：陈样例    岗位：站点学员    导师：刘样例    主管：吴样例")
    doc.add_paragraph("周期：2026-01-06 至 2026-06-26")
    doc.add_paragraph("说明：全部数据为虚构，仅供测试。场景草稿：机房巡检、告警核对。支持草稿：导师每周复盘。")

    doc.add_paragraph("一、阶段与步骤")
    _add_table(doc, ["阶段", "步骤", "起止", "重点"], [
        ["第一阶段", "摸底", "2026-01-06 至 2026-02-14", "制度与安全"],
        ["第二阶段", "跟岗", "2026-02-15 至 2026-03-28", "跟岗巡检"],
        ["第三阶段", "独立上站", "2026-03-29 至 2026-05-16", "独立作业"],
        ["第四阶段", "复盘", "2026-05-17 至 2026-06-26", "复盘收尾"],
    ])

    doc.add_paragraph("二、日期在前的事项表")
    _add_table(doc, ["日期", "事项", "行动", "负责人"], [
        ["2026-01-20", "安全制度摸底", "完成安全制度摸底", "陈样例"],
        ["2026-02-10", "机房跟岗一周", "跟随导师完成跟岗", "陈样例"],
        ["2026-03-18", "独立巡检两站", "独立完成两站巡检", "陈样例"],
        ["2026-04-22", "告警核对练习", "完成告警核对练习", "陈样例"],
        ["2026-06-10", "阶段复盘材料", "提交复盘材料", "陈样例"],
    ])

    doc.add_paragraph("三、课程")
    _add_table(doc, ["课程", "学时", "截止日期", "状态"], [
        ["入职安全课", "4", "2026-01-12", "已完成"],
        ["巡检操作课", "6", "2026-03-05", "未开始"],
    ])

    doc.add_paragraph("四、考试")
    _add_table(doc, ["考试", "及格线", "截止日期", "状态"], [
        ["安全考试", "80", "2026-01-15", "已通过"],
        ["巡检考试", "80", "2026-03-12", "未开始"],
    ])

    doc.add_paragraph("五、已完成工作")
    _add_table(doc, ["事项", "完成日", "结果"], [
        ["账号开通", "2026-01-07", "完成"],
    ])

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
