"""Invented new-hire field engineer probation plan. Chinese tables, mixed dates, a 2-slide template.

No real company, person or product names. Safe for a public repo.
"""
from __future__ import annotations

import io

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from pptx import Presentation
from pptx.dml.color import RGBColor as PPT
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn as pqn
from pptx.util import Emu, Pt as Ppt

# Deadlines as they appear in the papers, before ISO normalisation. The gate checks each one once.
SOURCE_DEADLINES = (
    "2026/3/18",
    "2026/3/20",
    "2026年3月21日",
    "2026年3月27日",
    "4月3日",
    "2026-04-08",
    "4月10日",
    "2026.4.17",
    "2026-04-24",
    "5月8日",
    "2026.5.15",
    "2026-05-22",
)

NAVY = PPT(0x1F, 0x4E, 0x79)
INK = PPT(0x22, 0x22, 0x22)
WHITE = PPT(0xFF, 0xFF, 0xFF)
CARD = PPT(0xE8, 0xF0, 0xF8)
GOLD = PPT(0xC4, 0x5C, 0x26)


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
    """Two slides: panorama cards, then a plan table. Placeholders are xx."""
    prs = Presentation()
    prs.slide_width = Emu(12192000)
    prs.slide_height = Emu(6858000)
    blank = prs.slide_layouts[6]
    s1 = prs.slides.add_slide(blank)
    _box(s1, 0, 0, 12192000, 720000, "xx试用期计划", 28, True, WHITE, NAVY, PP_ALIGN.LEFT)
    cards = [
        (360000, 900000, "人员", "xx"),
        (4320000, 900000, "能力", "xx"),
        (8280000, 900000, "场景", "xx"),
        (360000, 3720000, "关键行动", "xx"),
        (6300000, 3720000, "支持", "xx"),
    ]
    widths = [3780000, 3780000, 3540000, 5760000, 5520000]
    heights = [2580000, 2580000, 2580000, 2760000, 2760000]
    # bottom names are wider, so 18 pt keeps same_map name cap at 24 or under
    name_pt = [16, 16, 16, 18, 18]
    for (x, y, title, body), w, h, pt in zip(cards, widths, heights, name_pt):
        # name box holds the lines box, so same_map.kin reads a card
        _box(s1, x, y, w, h, title, pt, True, WHITE, NAVY)
        _box(s1, x + 120000, y + 480000, w - 240000, h - 600000, body, 14, False, INK, CARD)
    s2 = prs.slides.add_slide(blank)
    _box(s2, 0, 0, 12192000, 720000, "xx计划表", 28, True, WHITE, NAVY)
    rows, cols = 16, 6
    table = s2.shapes.add_table(rows, cols, Emu(360000), Emu(900000), Emu(11460000), Emu(5600000)).table
    heads = ["编号", "阶段", "事项", "行动", "可衡量目标", "截止日期"]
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
        for c in range(cols):
            cell = table.cell(r, c)
            cell.text = "xx"
            for p in cell.text_frame.paragraphs:
                for run in p.runs:
                    run.font.size = Ppt(11)
                    run.font.color.rgb = INK
                    _ea(run)
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _set_run_font(run, size=11, bold=False):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor(0x22, 0x22, 0x22)
    run.font.name = "Microsoft YaHei"
    rpr = run._element.get_or_add_rPr()
    ea = rpr.find(qn("w:eastAsia"))
    if ea is None:
        from docx.oxml import OxmlElement
        ea = OxmlElement("w:eastAsia")
        rpr.append(ea)
    ea.set(qn("w:val"), "Microsoft YaHei")


def _add_table(doc, headers, rows):
    t = doc.add_table(rows=1 + len(rows), cols=len(headers))
    t.style = "Table Grid"
    for i, h in enumerate(headers):
        cell = t.rows[0].cells[i]
        cell.text = ""
        run = cell.paragraphs[0].add_run(h)
        _set_run_font(run, 11, True)
    for r, row in enumerate(rows, 1):
        for c, val in enumerate(row):
            cell = t.rows[r].cells[c]
            cell.text = ""
            run = cell.paragraphs[0].add_run(str(val))
            _set_run_font(run, 11, False)
    doc.add_paragraph("")


def plan_docx() -> bytes:
    """Scattered probation plan: goals, phases, deadlines, criteria, courses, exams, done work."""
    doc = Document()
    p = doc.add_paragraph()
    r = p.add_run("林示例 现场工程师试用期计划（虚构）")
    _set_run_font(r, 16, True)
    for line in (
        "新人：林示例    岗位：现场工程师    导师：周示例    主管：陈示例",
        "试用期：2026-03-02 至 2026-05-29",
        "说明：下列各表来自不同草稿，日期写法不统一。全部数据为虚构，仅供测试。",
        "场景草稿：基站巡检、故障抢修、客户沟通、备件更换。支持草稿：导师周示例每周五复盘，安全员提供防护用品。",
    ):
        para = doc.add_paragraph()
        run = para.add_run(line)
        _set_run_font(run, 11, False)

    doc.add_paragraph().add_run("一、试用期目标（草稿）")
    _add_table(doc, ["能力", "目标", "衡量"], [
        ["安全作业", "独立完成现场安全检查", "检查表 10 份无漏项"],
        ["设备巡检", "按清单完成站点巡检", "巡检记录完整率 100%"],
        ["故障处理", "能独立处理常见告警", "两周内闭环 5 单"],
        ["客户沟通", "能向客户说明处理进展", "客户回访无投诉"],
    ])

    doc.add_paragraph().add_run("二、阶段安排（另一份草稿）")
    _add_table(doc, ["阶段", "起止", "重点"], [
        ["入职与安全", "2026-03-02 至 2026-03-21", "制度、安全课、安全考试"],
        ["跟站学习", "2026-03-22 至 2026-04-10", "跟站巡检、巡检课与考试"],
        ["独立上站", "2026-04-11 至 2026-05-08", "独立巡检、故障闭环"],
        ["转正准备", "2026-05-09 至 2026-05-29", "材料、答辩、收尾"],
    ])

    doc.add_paragraph().add_run("三、截止日期（从聊天记录粘贴，写法不一）")
    _add_table(doc, ["事项", "截止日期", "负责人"], [
        ["现场安全课", "2026/3/18", "林示例"],
        ["安全培训签到", "2026/3/20", "林示例"],
        ["安全考试", "2026年3月21日", "林示例"],
        ["跟站第一周", "2026年3月27日", "林示例"],
        ["设备巡检课", "4月3日", "林示例"],
        ["巡检考试", "2026-04-08", "林示例"],
        ["独立巡检", "4月10日", "林示例"],
        ["备件更换练习", "2026.4.17", "林示例"],
        ["故障复盘", "2026-04-24", "林示例"],
        ["客户沟通演练", "5月8日", "林示例"],
        ["转正答辩材料", "2026.5.15", "林示例"],
        ["转正答辩", "2026-05-22", "林示例"],
    ])

    doc.add_paragraph().add_run("四、完成标准")
    _add_table(doc, ["事项", "完成标准", "证据"], [
        ["现场安全课", "完成 8 学时并签到", "签到表"],
        ["安全培训签到", "三次安全交底均出席", "交底记录"],
        ["安全考试", "成绩不低于 80 分", "成绩单"],
        ["跟站第一周", "跟随导师完成 4 个站点", "跟站日志"],
        ["设备巡检课", "完成 6 学时", "签到表"],
        ["巡检考试", "成绩不低于 80 分", "成绩单"],
        ["独立巡检", "独立完成 6 个站点巡检", "巡检记录"],
        ["备件更换练习", "独立更换 3 类备件", "更换记录"],
        ["故障复盘", "提交 2 份复盘", "复盘文档"],
        ["客户沟通演练", "完成 2 次模拟沟通", "演练记录"],
        ["转正答辩材料", "材料齐全可提交", "答辩胶片"],
        ["转正答辩", "答辩通过", "答辩纪要"],
    ])

    doc.add_paragraph().add_run("五、课程（培训名单）")
    _add_table(doc, ["课程", "学时", "截止日期"], [
        ["现场安全课", "8", "2026/3/18"],
        ["设备巡检课", "6", "4月3日"],
    ])

    doc.add_paragraph().add_run("六、考试")
    _add_table(doc, ["考试", "及格线", "截止日期"], [
        ["安全考试", "80", "2026年3月21日"],
        ["巡检考试", "80", "2026-04-08"],
    ])

    doc.add_paragraph().add_run("七、已完成工作")
    _add_table(doc, ["事项", "完成日", "结果"], [
        ["入职手续", "2026-03-03", "完成"],
        ["工具领取", "2026/3/4", "完成"],
        ["账号开通", "2026年3月5日", "完成"],
    ])

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def write_demo(folder) -> tuple:
    from pathlib import Path
    d = Path(folder)
    d.mkdir(parents=True, exist_ok=True)
    docx, pptx = d / "plan.docx", d / "template.pptx"
    docx.write_bytes(plan_docx())
    pptx.write_bytes(template_pptx())
    return docx, pptx
