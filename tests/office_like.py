"""A fictional PPTX with what real office decks have and our own exports do not: grouped cards, a page that is one table, photos, a dark
background picture under white words, connectors, tiny type, text that runs over its box, a logo on every page."""
import io

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.util import Inches as I
from pptx.util import Pt

RED, INK, WHITE = RGBColor(0xB5, 0x33, 0x3B), RGBColor(0x1A, 0x1A, 0x1C), RGBColor(255, 255, 255)


def picture(w, h, colour):
    b = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(b, "PNG")
    b.seek(0)
    return b


def say(on, x, y, w, h, t, pt=14, bold=False, colour=INK):
    b = on.add_textbox(I(x), I(y), I(w), I(h))
    b.text_frame.word_wrap = True
    for i, line in enumerate(t.split("\n")):
        p = b.text_frame.paragraphs[0] if not i else b.text_frame.add_paragraph()
        r = p.add_run()
        r.text, r.font.size, r.font.bold, r.font.color.rgb = line, Pt(pt), bold, colour
    return b


def panel(on, x, y, w, h, colour, kind=MSO_SHAPE.RECTANGLE):
    s = on.add_shape(kind, I(x), I(y), I(w), I(h))
    s.fill.solid()
    s.fill.fore_color.rgb = colour
    s.line.fill.background()
    return s


def table(on, x, y, w, h, rows, pt=12):
    t = on.add_table(len(rows), len(rows[0]), I(x), I(y), I(w), I(h)).table
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            t.cell(i, j).text = v
            t.cell(i, j).text_frame.paragraphs[0].runs[0].font.size = Pt(pt)
    return t


def make(path):
    p = Presentation()
    p.slide_width, p.slide_height = I(13.333), I(7.5)

    def page(title, colour=INK):
        s = p.slides.add_slide(p.slide_layouts[6])
        s.shapes.add_picture(picture(80, 30, "#CC0000"), I(12.2), I(.2), I(.8), I(.3))
        say(s.shapes, .5, .35, 11.5, .6, title, 26, True, colour)
        return s.shapes
    s = page("甲方机房巡检共发现三十六项问题，三分之二已经整改")                                            # 1 one table
    table(s, .5, 1.3, 12.3, 5.4, [["序号", "机房", "问题描述", "责任人", "完成时间"]] + [[str(i), f"虚构机房{i}", f"第{i}排机柜线缆未按要求绑扎，需要重新整理", f"张{i}", f"12月{i + 9}日"] for i in range(1, 9)])
    s = page("四项能力支撑交付效率提升两成")                                                              # 2 grouped cards
    for i in range(4):
        g = s.add_group_shape()
        panel(g.shapes, .5 + i * 3.1, 1.5, 2.9, 4.8, RGBColor(0xF5, 0xF5, 0xF7), MSO_SHAPE.ROUND_2_SAME_RECTANGLE)
        say(g.shapes, .7 + i * 3.1, 1.7, 2.5, .5, f"能力{i + 1}：标准化", 18, True, RED)
        say(g.shapes, .7 + i * 3.1, 2.4, 2.5, 3.2, "统一交付清单和验收口径\n现场问题当天闭环\n复用已有工具和模板", 14)
    s = page("现场勘察确认承重和供电满足要求")                                                            # 3 a photo and words
    s.add_picture(picture(400, 300, "#7A8B99"), I(.5), I(1.4), I(5.5), I(4.6))
    for i in range(4):
        say(s, 6.4, 1.5 + i * 1.2, 6.2, .4, f"检查项{i + 1}：满足", 16, True)
        say(s, 6.4, 1.95 + i * 1.2, 6.2, .5, "现场实测数据高于设计要求，留有两成余量", 13)
    s = p.slides.add_slide(p.slide_layouts[6]).shapes                                                  # 4 white words on a dark picture
    s.add_picture(picture(1600, 900, "#10243E"), 0, 0, p.slide_width, p.slide_height)
    say(s, .5, .4, 12, .6, "三个阶段完成搬迁，业务中断不超过两小时", 26, True, WHITE)
    for i in range(3):
        say(s, .6 + i * 4.2, 1.8, 3.8, .5, f"阶段{i + 1}：准备", 20, True, WHITE)
        say(s, .6 + i * 4.2, 2.5, 3.8, 2.5, "确认业务窗口和回退方案\n提前完成配置核对\n现场双人复核", 14, False, WHITE)
    s = page("项目组织分三层，每层一个责任人")                                                            # 5 boxes and straight lines
    panel(s, 5.2, 1.4, 3, .9, RED)
    say(s, 5.2, 1.5, 3, .6, "项目总监 王某", 16, True, WHITE)
    for i in range(4):
        c = s.add_connector(MSO_CONNECTOR.STRAIGHT, I(1.9 + i * 3.1), I(2.8), I(1.9 + i * 3.1), I(3.3))
        c.line.width = Pt(1.5)
        panel(s, .6 + i * 3.1, 3.3, 2.7, 2.4, RGBColor(0xF2, 0xE6, 0xE6))
        say(s, .7 + i * 3.1, 3.4, 2.5, .5, f"小组{i + 1}", 16, True)
        say(s, .7 + i * 3.1, 4.0, 2.5, 1.5, "负责现场安装\n负责进度汇报", 13)
    s = page("二十四个检查点全部有人负责")                                                                # 6 tiny type, over its box
    for i in range(12):
        x, y = .5 + (i % 4) * 3.1, 1.4 + (i // 4) * 1.8
        panel(s, x, y, 2.9, 1.6, RGBColor(0xF5, 0xF5, 0xF7))
        say(s, x + .1, y + .1, 2.7, .3, f"检查点{i + 1}", 12, True)
        say(s, x + .1, y + .5, 2.7, .6, "核对设备型号数量和到货状态，核对机柜位置和上架顺序，核对电源线和光纤标签，核对完成后拍照留档并上传系统", 6)
    p.save(str(path))
    return path


if __name__ == "__main__":
    import sys
    make(sys.argv[1])
