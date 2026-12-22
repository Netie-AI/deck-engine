"""Two invented minutes in two house formats, and the raw record of another invented meeting."""
import io

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor


def shade(cell, fill):
    s = OxmlElement("w:shd")
    s.set(qn("w:val"), "clear")
    s.set(qn("w:fill"), fill)
    cell._tc.get_or_add_tcPr().append(s)


def say(p, text, bold=False, size=None, color=None):
    r = p.add_run(text)
    r.bold = bold
    if size:
        r.font.size = Pt(size)
    if color:
        r.font.color.rgb = RGBColor.from_string(color)
    return r


def _save(d):
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def headed() -> bytes:
    """Headings, a details table, bold lead-ins, a striped action table."""
    d = Document()
    d.core_properties.author = "旧作者张三丰"
    d.sections[0].header.paragraphs[0].text = "示例公司 内部资料"
    p = d.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    say(p, "春季仓库搬迁项目周会纪要", True, 18, "8B1A1A")
    t = d.add_table(rows=3, cols=4)
    t.style = "Table Grid"
    for r, row in enumerate([["会议时间", "2025年3月4日 10:00", "地点", "三楼会议室"], ["主持人", "陈示例", "记录人", "林示例"], ["参会人", "陈示例、林示例、黄示例", "议题", "仓库搬迁进度"]]):
        for c, v in enumerate(row):
            say(t.cell(r, c).paragraphs[0], v, c % 2 == 0, 10)
            if c % 2 == 0:
                shade(t.cell(r, c), "F2DCDB")
    d.add_heading("一、会议结论", 1)
    for lead, x in (("同意", "旧仓库在3月20日前清空"), ("确定", "搬运由外部车队负责")):
        p = d.add_paragraph()
        say(p, lead + "：", True)
        say(p, x + "。")
    d.add_heading("二、讨论要点", 1)
    for x in ("货架编号还差48个没有贴标", "叉车租期要延长两周"):
        d.add_paragraph(x, style="List Bullet")
    d.add_heading("三、行动项", 1)
    t = d.add_table(rows=4, cols=5)
    t.style = "Table Grid"
    for r, row in enumerate([["序号", "事项", "责任人", "完成时间", "状态"], ["1", "贴完剩余货架标签", "黄示例", "3月8日", "进行中"], ["2", "签叉车续租合同", "林示例", "3月10日", "未开始"], ["3", "确认车队排班", "陈示例", "3月12日", "未开始"]]):
        for c, v in enumerate(row):
            say(t.cell(r, c).paragraphs[0], v, r == 0, 10)
            if r == 0:
                shade(t.cell(r, c), "C0504D")
            elif r == 2:
                shade(t.cell(r, c), "FBEAEA")
    return _save(d)


def form() -> bytes:
    """The whole record in one bordered table, content cells and actions included."""
    d = Document()
    p = d.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    say(p, "会 议 纪 要", True, 22)
    t = d.add_table(rows=9, cols=4)
    t.style = "Table Grid"

    def row(r, vals, bold=()):
        for c, v in enumerate(vals):
            say(t.cell(r, c).paragraphs[0], v, c in bold, 11)

    row(0, ["会议名称", "展台搭建协调会", "会议时间", "2025年5月6日"], (0, 2))
    row(1, ["主持人", "吴示例", "地点", "线上"], (0, 2))
    a = t.cell(2, 0).merge(t.cell(2, 3))
    say(a.paragraphs[0], "会议内容", True, 11)
    b = t.cell(3, 0).merge(t.cell(3, 3))
    say(b.paragraphs[0], "一、展台尺寸", True, 11)
    say(b.add_paragraph(), "1、展台面积定为36平方米，比去年多9平方米。", size=11)
    say(b.add_paragraph(), "2、电箱放在展台左后角，由场馆负责接电。", size=11)
    say(b.add_paragraph(), "二、物料", True, 11)
    say(b.add_paragraph(), "1、宣传册印500份，周五前定稿。", size=11)
    c = t.cell(4, 0).merge(t.cell(4, 3))
    say(c.paragraphs[0], "后续行动", True, 11)
    row(5, ["序号", "事项", "责任人", "截止时间"], (0, 1, 2, 3))
    row(6, ["1", "确认电箱位置图", "吴示例", "5月8日"])
    row(7, ["2", "宣传册定稿", "郑示例", "5月9日"])
    e = t.cell(8, 0).merge(t.cell(8, 3))
    say(e.paragraphs[0], "抄送：市场部、场馆运营部的示例同事", size=11)
    return _save(d)


RECORD = """示例会议录音转写（虚构）  2026年12月18日 14:00  线上会议
参会：周示例（主持）、赵示例、孙示例、客户方李示例
周示例：好，人齐了，嗯，今天主要是把示例大学那个液冷机房的事过一下，先说到货吧。
赵示例：到货的话，第一批 12 个机柜原来说 1 月 10 号到，现在物流那边说要晚，大概 1 月 17 号。
周示例：晚一周是吧。那安装呢？
赵示例：安装就顺延，原来 1 月 20 号开始，那就 1 月 27 号开始。
孙示例：我插一句，1 月 27 号那周快过年了，分包的人不一定在。
周示例：对，这个是问题。孙示例你去问一下分包，春节前能不能出 6 个人，这周五之前给我。
孙示例：行，周五之前给你。
李示例：我们这边冷却水的接口还没定，是 DN50 还是 DN65，你们的图上写的不一样，第 3 页是 DN50，第 9 页是 DN65。
赵示例：啊，应该是 DN65，我回去核对一下图纸，改完发新版。
周示例：什么时候能发？
赵示例：下周二，12 月 22 号。
李示例：另外我们要求进场的人都要有安全培训证书，提前 5 个工作日报名单。
周示例：好，这个没问题，我们同意，按提前 5 个工作日报。名单谁来弄？
周示例：先放着吧，回头再定谁弄。
孙示例：漏液检测那个，我建议每个机柜都装，不是只装在 CDU 旁边。
李示例：每个都装的话费用呢？
孙示例：一个机柜多 180 美元左右吧，12 个就是 2160。
周示例：这个先不定，李示例你们内部看一下预算，下次会再说。
李示例：可以。
周示例：那验收，就按上次说的，压力测试保压 24 小时，不漏才算过，大家没意见吧？
赵示例：没意见。
李示例：同意。
周示例：好，那就这么定。下次会 12 月 29 号下午两点。中午吃的那家面还不错哈哈。
"""
