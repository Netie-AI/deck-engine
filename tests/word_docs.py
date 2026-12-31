"""Invented Word files for the tests of the document editor: made with python-docx, then the parts of Word it cannot write are put in as XML."""
from __future__ import annotations

import io

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
M = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
NOTES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:footnotes %s><w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>\
<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>\
<w:footnote w:id="1"><w:p><w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:footnoteRef/></w:r><w:r><w:t xml:space="preserve"> 示例脚注，数字是虚构的。</w:t></w:r></w:p></w:footnote></w:footnotes>""" % W


def png(color=(193, 95, 60), size=(240, 120)) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, "PNG")
    return b.getvalue()


def run(text, pr="") -> str:
    return f'<w:r><w:rPr>{pr}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>'


def para(inner, pr="") -> object:
    return parse_xml(f"<w:p {W} {M}><w:pPr>{pr}</w:pPr>{inner}</w:p>")


def field(code, shown) -> str:
    return (f'<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> {code} </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
            f'<w:r><w:t>{shown}</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>')


def rich(track=False) -> bytes:
    """One of everything: headings, a contents table, lists, a merged table, a field, a bookmark, a content control, a note, a formula, a picture, a text box, changes, a comment."""
    d = Document()
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Times New Roman", Pt(10.5)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    s = d.sections[0]
    s.page_width, s.page_height, s.left_margin, s.right_margin = Cm(21), Cm(29.7), Cm(2.8), Cm(2.8)
    s.header.paragraphs[0].text = "项目周报 Weekly report"
    f = s.footer.paragraphs[0]._p
    for x in (run("第 "), field("PAGE", "1"), run(" 页，共 "), field("NUMPAGES", "3"), run(" 页")):
        for n in parse_xml(f"<w:p {W}>{x}</w:p>"):
            f.append(n)
    body = d.element.body
    end = body.find(qn("w:sectPr"))
    add = end.addprevious
    d.add_heading("项目周报", 0)
    add(para(f'<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> TOC \\o "1-3" </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
             f'{run("一、进展")}<w:r><w:tab/></w:r>{run("1")}', '<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="8700"/></w:tabs>'))
    add(para(f'{run("二、数据")}<w:r><w:tab/></w:r>{run("2")}<w:r><w:fldChar w:fldCharType="end"/></w:r>', '<w:tabs><w:tab w:val="right" w:leader="dot" w:pos="8700"/></w:tabs>'))
    d.add_heading("一、进展", 1)
    p = d.add_paragraph("本周完成 ")
    p.add_run("12 个").bold = True
    r = p.add_run(" 站点，累计 ")
    r.font.color.rgb = RGBColor(0xC0, 0, 0)
    p.add_run("86 个").italic = True
    p.add_run("，占计划的 71.7%。")
    add(para('<w:bookmarkStart w:id="5" w:name="target"/>' + run("书签里的字") + '<w:bookmarkEnd w:id="5"/>' + run("，日期 ") + field("DATE", "2026-12-31") + run("，见脚注")
             + '<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:footnoteReference w:id="1"/></w:r>' + run("。")))
    add(para(run("负责人：") + '<w:sdt><w:sdtPr><w:alias w:val="owner"/><w:id w:val="77"/></w:sdtPr><w:sdtContent>' + run("示例一") + "</w:sdtContent></w:sdt>" + run("（内容控件）")))
    for i, t in enumerate(("第一件事", "第二件事", "第三件事")):
        d.add_paragraph(t, style="List Number")
        if i == 1:
            d.add_paragraph("下面的一点", style="List Bullet 2")
    d.add_heading("二、数据", 1)
    t = d.add_table(4, 4, style="Light Grid Accent 1")
    for i, row in enumerate((("区域", "计划", "完成", "备注"), ("东区", "40", "31", "按计划"), ("西区", "50", "35", "缺两台设备"), ("合计", "90", "66", ""))):
        for j, v in enumerate(row):
            t.cell(i, j).text = v
    t.cell(1, 3).merge(t.cell(2, 3))
    t.cell(3, 0).merge(t.cell(3, 1))
    t.cell(0, 0).vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    d.add_paragraph()
    d.add_picture(io.BytesIO(png()), width=Cm(5))
    add(para(run("公式 ") + "<m:oMath><m:f><m:num><m:r><m:t>66</m:t></m:r></m:num><m:den><m:r><m:t>90</m:t></m:r></m:den></m:f></m:oMath>" + run(" 是完成率")))
    add(para(run("原来的话") + f'<w:ins w:id="90" w:author="同事甲" w:date="2026-12-01T08:00:00Z">{run("，加的话")}</w:ins><w:del w:id="91" w:author="同事甲" w:date="2026-12-01T08:00:00Z">'
             '<w:r><w:delText xml:space="preserve">，删的话</w:delText></w:r></w:del>' + run("，后面的话")))
    p = d.add_paragraph("有批注的一句话")
    d.add_comment(p.runs, text="这里再核一下", author="同事乙", initials="Y")
    add(parse_xml(f'<w:p {W} xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                  'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><w:r><w:drawing><wp:inline><wp:extent cx="2400000" cy="600000"/><wp:docPr id="40" name="Box 1"/><a:graphic>'
                  '<a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp><wps:cNvSpPr/><wps:spPr><a:prstGeom prst="rect"/><a:solidFill><a:srgbClr val="FFF2CC"/></a:solidFill>'
                  f'</wps:spPr><wps:txbx><w:txbxContent><w:p>{run("文本框里的字")}</w:p></w:txbxContent></wps:txbx><wps:bodyPr/></wps:wsp></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'))
    d.add_page_break()
    d.add_paragraph("最后一页 last page 😀 的字")
    if track:
        d.settings.element.insert(0, parse_xml(f"<w:trackRevisions {W}/>"))
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    d.part.relate_to(Part(PackURI("/word/footnotes.xml"), "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml", NOTES.encode(), d.part.package), RT.FOOTNOTES)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def long(pages=80) -> bytes:
    """A long report: headings, paragraphs, lists and tables, about `pages` pages."""
    d = Document()
    d.styles["Normal"].element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "宋体")
    for i in range(pages):
        d.add_heading(f"{i + 1} 示例章节 Section {i + 1}", 1 + i % 3)
        for k in range(8):
            p = d.add_paragraph(f"第 {i + 1}.{k + 1} 段：这是一段虚构的说明文字，用来看长文件打开和输入的速度，数字 {i * k} 也是虚构的。" * 2)
            p.add_run("重点。").bold = True
        for k in range(3):
            d.add_paragraph(f"要点 {k + 1}", style="List Bullet")
        t = d.add_table(5, 4, style="Table Grid")
        for r in t.rows:
            for c in r.cells:
                c.text = f"{i}"
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()
