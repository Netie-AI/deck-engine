"""Native Word output. Every look comes from real Word styles (Normal, Title, Heading 1-4, Caption,
Header, Footer and a few Deck* styles), so a person editing the file in Word keeps the format.
Charts are native Word charts (docx_charts.py: the PPTX chart part moved into the package);
charts with shape annotations, point charts and photos are pictures, each one listed."""
from __future__ import annotations

import io
import re

from docx import Document
from docx.enum.section import WD_ORIENT  # noqa: F401  (kept for callers that set landscape)
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu, Mm, Pt, RGBColor

from .docs import Numberer, _cell_text, status_tone, cjk_w, dead_breaks, header_text, issuer_pt, keeps_whole, signer_indents
from .util import plain

ALIGN = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER, "right": WD_ALIGN_PARAGRAPH.RIGHT,
         "justify": WD_ALIGN_PARAGRAPH.JUSTIFY}
PPR_ORDER = ["w:pStyle", "w:keepNext", "w:keepLines", "w:pageBreakBefore", "w:framePr", "w:widowControl", "w:numPr",
             "w:suppressLineNumbers", "w:pBdr", "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap",
             "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE", "w:autoSpaceDN", "w:bidi", "w:adjustRightInd",
             "w:snapToGrid", "w:spacing", "w:ind", "w:contextualSpacing", "w:mirrorIndents", "w:suppressOverlap", "w:jc",
             "w:textDirection", "w:textAlignment", "w:textboxTightWrap", "w:outlineLvl", "w:divId", "w:cnfStyle", "w:rPr",
             "w:sectPr", "w:pPrChange"]
RPR_ORDER = ["w:rStyle", "w:rFonts", "w:b", "w:bCs", "w:i", "w:iCs", "w:caps", "w:smallCaps", "w:strike", "w:dstrike",
             "w:outline", "w:shadow", "w:emboss", "w:imprint", "w:noProof", "w:snapToGrid", "w:vanish", "w:webHidden",
             "w:color", "w:spacing", "w:w", "w:kern", "w:position", "w:sz", "w:szCs", "w:highlight", "w:u", "w:effect",
             "w:bdr", "w:shd", "w:fitText", "w:vertAlign", "w:rtl", "w:cs", "w:em", "w:lang", "w:eastAsianLayout"]
TCPR_ORDER = ["w:cnfStyle", "w:tcW", "w:gridSpan", "w:hMerge", "w:vMerge", "w:tcBorders", "w:shd", "w:noWrap", "w:tcMar",
              "w:textDirection", "w:tcFitText", "w:vAlign", "w:hideMark"]
TBLPR_ORDER = ["w:tblStyle", "w:tblpPr", "w:tblOverlap", "w:bidiVisual", "w:tblStyleRowBandSize", "w:tblStyleColBandSize",
               "w:tblW", "w:jc", "w:tblCellSpacing", "w:tblInd", "w:tblBorders", "w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook"]
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _put(parent, tag, order, attrs=None, children=None):
    """Insert (or replace) a child in schema order so Word never reports unreadable content."""
    old = parent.find(qn(tag))
    if old is not None:
        parent.remove(old)
    el = OxmlElement(tag)
    for k, v in (attrs or {}).items():
        el.set(qn(k), str(v))
    for ch in children or []:
        el.append(ch)
    idx = order.index(tag)
    for ch in parent:
        name = "w:" + ch.tag[len(W):] if isinstance(ch.tag, str) and ch.tag.startswith(W) else None
        if name in order and order.index(name) > idx:
            ch.addprevious(el)
            return el
    parent.append(el)
    return el


def _el(tag, **attrs):
    el = OxmlElement(tag)
    for k, v in attrs.items():
        el.set(qn(k.replace("_", ":", 1) if ":" not in k and k.startswith("w_") else k), str(v))
    return el


def hexc(c):
    return (c or "#000000").lstrip("#").upper()[:6]


def set_fonts(rpr, latin, ea):
    rf = rpr.get_or_add_rFonts()
    for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        rf.attrib.pop(qn(a), None)
    rf.set(qn("w:ascii"), latin)
    rf.set(qn("w:hAnsi"), latin)
    rf.set(qn("w:eastAsia"), ea)
    rf.set(qn("w:cs"), latin)


def strip_theme_color(rpr):
    c = rpr.find(qn("w:color"))
    if c is not None:
        for a in ("w:themeColor", "w:themeShade", "w:themeTint"):
            c.attrib.pop(qn(a), None)


def set_par_ind(ppr, first_chars=None, first_pt=0.0, left_pt=0.0, right_pt=0.0, hanging_pt=0.0, right_chars=None):
    a = {"w:left": int(left_pt * 20), "w:right": int(right_pt * 20)}
    if hanging_pt:
        a["w:hanging"] = int(hanging_pt * 20)
    else:
        a["w:firstLine"] = int(first_pt * 20)
        a["w:firstLineChars"] = int((first_chars or 0) * 100)
    if right_chars:
        a["w:rightChars"] = int(right_chars * 100)
    _put(ppr, "w:ind", PPR_ORDER, a)


def border(side, color, sz_pt, space=0, val="single"):
    return _el(f"w:{side}", **{"w:val": val, "w:sz": int(sz_pt * 8), "w:space": space, "w:color": hexc(color)})


def apply_style(style, sty, C, *, indent=None, keep_next=False):
    """Write one pack role onto a Word style, fully explicit (no inheritance surprises)."""
    style.base_style = None
    f = style.font
    f.size = Pt(sty["pt"])
    f.bold = bool(sty.get("bold"))
    f.italic = bool(sty.get("italic"))
    f.color.rgb = RGBColor.from_string(hexc(sty.get("color", C["ink"])))
    rpr = style.element.get_or_add_rPr()
    set_fonts(rpr, sty.get("latin", "Times New Roman"), sty.get("ea", sty.get("latin", "SimSun")))
    strip_theme_color(rpr)
    sp = rpr.find(qn("w:spacing"))
    if sp is not None:
        rpr.remove(sp)
    if sty.get("tracking_pt"):
        _put(rpr, "w:spacing", RPR_ORDER, {"w:val": int(sty["tracking_pt"] * 20)})
    pf = style.paragraph_format
    if sty.get("line_pt"):
        pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        pf.line_spacing = Pt(sty["line_pt"])
    elif sty.get("line_mult"):
        pf.line_spacing = float(sty["line_mult"])
    else:
        pf.line_spacing_rule = WD_LINE_SPACING.SINGLE
    pf.space_before = Pt(sty.get("before_pt", 0))
    pf.space_after = Pt(sty.get("after_pt", 0))
    pf.alignment = ALIGN.get(sty.get("align", "left"), WD_ALIGN_PARAGRAPH.LEFT)
    pf.page_break_before = bool(sty.get("page_break_before"))
    pf.keep_with_next = keep_next
    pf.widow_control = True
    ppr = style.element.get_or_add_pPr()
    for tag in ("w:pBdr", "w:shd", "w:numPr", "w:contextualSpacing"):
        old = ppr.find(qn(tag))
        if old is not None:
            ppr.remove(old)
    ic = sty.get("indent_chars", 0) if indent is None else indent
    set_par_ind(ppr, first_chars=ic, first_pt=ic * sty["pt"])
    if sty.get("shade"):
        _put(ppr, "w:shd", PPR_ORDER, {"w:val": "clear", "w:color": "auto", "w:fill": hexc(sty["shade"])})
    if sty.get("rule"):
        _put(ppr, "w:pBdr", PPR_ORDER, children=[border("bottom", C["line"], 1, 3)])
    return style


def get_style(doc, name, kind=WD_STYLE_TYPE.PARAGRAPH):
    try:
        return doc.styles[name]
    except KeyError:
        return doc.styles.add_style(name, kind)


def add_rich(par, text, C, base=None, hl_color=None):
    """**bold** and ==highlight== become real runs; \\n becomes a line break."""
    runs = []
    for line_i, line in enumerate(str(text or "").split("\n")):
        if line_i:
            runs[-1].add_break() if runs else par.add_run().add_break()
        for part in re.split(r"(\*\*.+?\*\*|==.+?==)", line):
            if not part:
                continue
            if part.startswith("**") and part.endswith("**") and len(part) > 4:
                r = par.add_run(part[2:-2])
                r.bold = True
            elif part.startswith("==") and part.endswith("==") and len(part) > 4:
                r = par.add_run(part[2:-2])
                r.bold = True
                r.font.color.rgb = RGBColor.from_string(hexc(hl_color or C.get("hl", C["accent"])))
            else:
                r = par.add_run(part)
            if base:
                base(r)
            runs.append(r)
    return runs


def run_fmt(r, sty=None, pt=None, bold=None, color=None, latin=None, ea=None):
    if sty:
        latin = latin or sty.get("latin")
        ea = ea or sty.get("ea")
        pt = pt or sty.get("pt")
    if pt:
        r.font.size = Pt(pt)
    if bold is not None:
        r.bold = bold
    if color:
        r.font.color.rgb = RGBColor.from_string(hexc(color))
    if latin or ea:
        set_fonts(r._r.get_or_add_rPr(), latin or "Times New Roman", ea or latin)


def run_shade(r, fill):
    _put(r._r.get_or_add_rPr(), "w:shd", RPR_ORDER, {"w:val": "clear", "w:color": "auto", "w:fill": hexc(fill)})


def run_border(r, color, sz_pt=1.0):
    _put(r._r.get_or_add_rPr(), "w:bdr", RPR_ORDER, {"w:val": "single", "w:sz": int(sz_pt * 8), "w:space": 1, "w:color": hexc(color)})


def add_field(par, instr, cached, fmt):
    def fc(kind):
        r = par.add_run()
        r._r.append(_el("w:fldChar", **{"w:fldCharType": kind}))
        fmt(r)
        return r
    fc("begin")
    r = par.add_run()
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = f" {instr} "
    r._r.append(it)
    fmt(r)
    fc("separate")
    r = par.add_run(cached)
    fmt(r)
    fc("end")


# ---------------------------------------------------------------- build

def build(spec, pack, info, fig_png, toc_pages=None):
    S, C = pack["styles"], pack["colors"]
    meta = spec.get("meta", {})
    lang = meta.get("lang", "zh")
    top, right, bottom, left = pack["page"]["margin_mm"]
    content_mm = 210 - left - right
    notes = []
    doc = Document()

    # page
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.top_margin, sec.right_margin, sec.bottom_margin, sec.left_margin = Mm(top), Mm(right), Mm(bottom), Mm(left)
    ft = pack["footer"]
    if ft.get("offset_mm"):
        sec.footer_distance = Mm(max(5, bottom - ft["offset_mm"] - S["page"]["pt"] * 0.3528 * 1.15))
    else:
        sec.footer_distance = Mm(ft.get("distance_mm", 10))
    sec.header_distance = Mm((pack.get("header") or {}).get("distance_mm", 9 if (pack.get("header") or {}).get("kind") == "band" else 12))
    odd_even = ft["odd"] != ft["even"]
    doc.settings.odd_and_even_pages_header_footer = odd_even
    first_blank = pack.get("cover") == "report"
    sec.different_first_page_header_footer = first_blank

    # doc defaults: body fonts, CJK language, no theme fonts
    dd = doc.styles.element.find(qn("w:docDefaults"))
    rpr = dd.find(qn("w:rPrDefault")).find(qn("w:rPr"))
    set_fonts(rpr, S["body"]["latin"], S["body"]["ea"])
    lang_el = rpr.find(qn("w:lang"))
    if lang_el is None:
        lang_el = _put(rpr, "w:lang", RPR_ORDER)
    lang_el.set(qn("w:val"), "en-US")
    lang_el.set(qn("w:eastAsia"), "zh-CN" if lang == "zh" else "en-US")

    # styles
    apply_style(doc.styles["Normal"], S["body"], C)
    st_title = apply_style(doc.styles["Title"], S["title"], C, indent=0)
    st_sub = apply_style(doc.styles["Subtitle"], S["subtitle"], C, indent=0)
    heads = {}
    for lv in (1, 2, 3, 4):
        heads[lv] = apply_style(doc.styles[f"Heading {lv}"], S[f"h{lv}"], C, keep_next=True)
    st_cap = apply_style(doc.styles["Caption"], S["caption"], C, indent=0)
    tsty = S["table"]
    apply_style(get_style(doc, "Header"), S.get("header", S["page"]), C, indent=0)
    apply_style(get_style(doc, "Footer"), S["page"], C, indent=0)
    st_fig = apply_style(get_style(doc, "Deck Figure"), {**S["body"], "line_pt": None, "line_mult": None, "align": "center", "before_pt": 6, "after_pt": 2}, C, indent=0, keep_next=True)
    st_tab = apply_style(get_style(doc, "Deck Table"), {**tsty, "before_pt": 0, "after_pt": 0}, C, indent=0)
    st_bul = apply_style(get_style(doc, "Deck Bullet"), {**S["body"], "after_pt": 2}, C, indent=0)
    set_par_ind(st_bul.element.get_or_add_pPr(), left_pt=S["body"]["pt"] * 1.6, hanging_pt=S["body"]["pt"] * 0.9)
    st_call = apply_style(get_style(doc, "Deck Callout"), {**S["body"], "line_pt": None, "line_mult": 1.5, "before_pt": 6, "after_pt": 10}, C, indent=0)
    cppr = st_call.element.get_or_add_pPr()
    _put(cppr, "w:pBdr", PPR_ORDER, children=[border("left", C["accent"], 3, 8)])
    _put(cppr, "w:shd", PPR_ORDER, {"w:val": "clear", "w:color": "auto", "w:fill": hexc(C["soft"])})
    st_quote = apply_style(get_style(doc, "Deck Quote"), {**S["h2"], "pt": S["body"]["pt"] + 1, "bold": False, "line_pt": None, "line_mult": 1.5, "before_pt": 8, "after_pt": 8}, C, indent=0)
    set_par_ind(st_quote.element.get_or_add_pPr(), left_pt=14)
    _put(st_quote.element.get_or_add_pPr(), "w:pBdr", PPR_ORDER, children=[border("left", C["accent"], 3, 10)])

    # headers and footers
    def footer_par(footer, side):
        p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
        p.style = doc.styles["Footer"]
        p.alignment = ALIGN[side]
        fmt = ft["format"]
        pre, post = fmt.split("{")[0], fmt.split("}")[-1]
        instr = 'PAGE \\# "00"' if "{nn}" in fmt else "PAGE"
        pill = ft["kind"] == "pill"
        ppt = S["page"]["pt"]
        ind_pt = ppt if not pill else 0
        set_par_ind(p._p.get_or_add_pPr(), left_pt=ind_pt if side == "left" else 0, right_pt=ind_pt if side == "right" else 0)

        def fmt_run(r):
            run_fmt(r, S["page"], color=S["page"].get("color", C["ink"]), bold=bool(S["page"].get("bold")))
            if pill:
                run_shade(r, C["accent"])
        pad = "  " if pill else ""
        r = p.add_run(pad + pre)
        fmt_run(r)
        add_field(p, instr, "01" if "{nn}" in fmt else "1", fmt_run)
        r = p.add_run(post + pad)
        fmt_run(r)

    def header_par(header):
        h = pack.get("header")
        if not h:
            return
        txt = header_text(h["text"], meta)
        p = header.paragraphs[0] if header.paragraphs else header.add_paragraph()
        p.style = doc.styles["Header"]
        hs = S.get("header", S["body"])
        ppr = p._p.get_or_add_pPr()
        if h["kind"] == "band":
            p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            p.paragraph_format.line_spacing = Pt(26)
            _put(ppr, "w:shd", PPR_ORDER, {"w:val": "clear", "w:color": "auto", "w:fill": hexc(C["band"])})
            r = p.add_run("   " + txt)
            run_fmt(r, hs, color="#FFFFFF", bold=True)
        else:
            _put(ppr, "w:pBdr", PPR_ORDER, children=[border("bottom", C["line"], 0.5, 3)])
            r = p.add_run(txt)
            run_fmt(r, hs, color=hs.get("color", C["muted"]))

    sec.footer.is_linked_to_previous = False
    footer_par(sec.footer, ft["odd"])
    header_par(sec.header)
    if odd_even:
        sec.even_page_footer.is_linked_to_previous = False
        footer_par(sec.even_page_footer, ft["even"])
        header_par(sec.even_page_header)
    if first_blank:
        sec.first_page_header.is_linked_to_previous = False
        sec.first_page_footer.is_linked_to_previous = False

    body_pars = doc.paragraphs  # first empty paragraph from template is reused
    first = [body_pars[0]] if body_pars else []

    def para(style=None, text=None):
        if first:
            p = first.pop()
            if style is not None:
                p.style = style
        else:
            p = doc.add_paragraph(style=style)
        if text is not None:
            add_rich(p, text, C)
        return p

    def picture(png, width_mm, style=st_fig):
        p = para(style)
        p.add_run().add_picture(io.BytesIO(png), width=Mm(width_mm))
        return p

    # ---- cover
    cover = pack.get("cover")
    if cover == "report":
        p = para(None)
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        set_par_ind(p._p.get_or_add_pPr())
        r = p.add_run(f" {meta.get('year', '')} ")
        run_fmt(r, pt=16, bold=True, color=C.get("accent2", C["accent"]), latin="Segoe UI", ea="Microsoft YaHei")
        run_border(r, C.get("accent2", C["accent"]), 1.5)
        p = para(st_title)
        p.paragraph_format.space_before = Pt(40)
        add_rich(p, meta.get("title", ""), C)
        p = para(st_sub)
        p.add_run(meta.get("en_title", ""))
        p.paragraph_format.space_after = Pt(14)
        p = para(None)
        set_par_ind(p._p.get_or_add_pPr())
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        p.paragraph_format.line_spacing = Pt(11)
        _put(p._p.get_or_add_pPr(), "w:shd", PPR_ORDER, {"w:val": "clear", "w:color": "auto", "w:fill": hexc(C.get("accent2", C["accent"]))})
        if fig_png.get("cover"):
            pc = picture(fig_png["cover"], content_mm)
            pc.paragraph_format.space_before = Pt(0)
            notes.append("cover artwork inserted as a picture")
        p = para(None)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_par_ind(p._p.get_or_add_pPr())
        p.paragraph_format.space_before = Pt(70)
        r = p.add_run(meta.get("org", ""))
        run_fmt(r, pt=12, latin="Segoe UI", ea="Microsoft YaHei")
        r.add_break()
        r = p.add_run(meta.get("date", ""))
        run_fmt(r, pt=12, latin="Segoe UI", ea="Microsoft YaHei")
        r.add_break(_page_break())
    elif cover == "memo":
        kick = "  ·  ".join(str(x) for x in (meta.get("org"), meta.get("date")) if x)
        if kick:
            p = para(None)
            set_par_ind(p._p.get_or_add_pPr())
            p.paragraph_format.space_after = Pt(6)
            r = p.add_run(kick.upper())
            run_fmt(r, S["subtitle"], pt=8.5, bold=True, color=C["accent"])
        p = para(st_title, meta.get("title", ""))
        if meta.get("subtitle"):
            para(st_sub, meta["subtitle"])
        p = para(None)
        set_par_ind(p._p.get_or_add_pPr())
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        p.paragraph_format.line_spacing = Pt(4)
        p.paragraph_format.space_after = Pt(12)
        _put(p._p.get_or_add_pPr(), "w:pBdr", PPR_ORDER, children=[border("bottom", C["ink"], 2, 1)])
    else:
        if meta.get("issuer"):
            iss = S.get("issuer", S["title"])
            st_iss = apply_style(get_style(doc, "Deck Issuer"), {**iss, "before_pt": 50, "after_pt": 0}, C, indent=0)
            p = para(st_iss)
            r = p.add_run(meta["issuer"])
            r.font.size = Pt(issuer_pt(pack, meta["issuer"]))
            _put(r._r.get_or_add_rPr(), "w:spacing", RPR_ORDER, {"w:val": int(iss.get("tracking_pt", 4) * 20)})
            if meta.get("doc_no"):
                p = para(None)
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                set_par_ind(p._p.get_or_add_pPr())
                p.paragraph_format.space_before = Pt(14)
                p.add_run(meta["doc_no"])
            p = para(None)
            set_par_ind(p._p.get_or_add_pPr())
            p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            p.paragraph_format.line_spacing = Pt(6)
            p.paragraph_format.space_after = Pt(26)
            _put(p._p.get_or_add_pPr(), "w:pBdr", PPR_ORDER, children=[border("bottom", C["accent"], 2, 1)])
        para(st_title, meta.get("title", ""))
        if meta.get("subtitle"):
            para(st_sub, meta["subtitle"])
        if meta.get("to"):
            p = para(None)
            set_par_ind(p._p.get_or_add_pPr())
            p.add_run(meta["to"] + "：")

    body = spec.get("body", [])

    # ---- TOC: a real Word TOC field, pre-filled with the page numbers measured in the PDF
    if pack.get("toc") and spec.get("toc", True):
        st_th = apply_style(get_style(doc, "Deck TOC Head"), {"ea": "微软雅黑", "latin": "Segoe UI", "pt": 22, "bold": True,
                                                              "color": C["accent"], "before_pt": 10, "after_pt": 24}, C, indent=0)
        p = para(st_th)
        r = p.add_run("目录" if lang == "zh" else "Contents")
        _put(r._r.get_or_add_rPr(), "w:spacing", RPR_ORDER, {"w:val": 120})
        tmp = Numberer(pack.get("numbering", []))
        entries, k = [], 0
        for b in body:
            if b.get("type") == "heading":
                lv = b.get("level", 1)
                lab = tmp.next(lv) if b.get("number", True) else ""
                if lv <= 2:
                    entries.append((lv, lab + plain(b["text"]), (toc_pages or {}).get(k, "")))
                    k += 1
        tsty_toc = {"ea": "微软雅黑", "latin": "Segoe UI", "pt": 10.5}
        n = len(entries)
        for j, (lv, text, pg) in enumerate(entries):
            p = para(None)
            pf = p.paragraph_format
            pf.line_spacing = 2.0
            set_par_ind(p._p.get_or_add_pPr(), left_pt=21 if lv == 2 else 0)
            pf.tab_stops.add_tab_stop(Mm(content_mm), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)

            def f(r, lv=lv):
                run_fmt(r, tsty_toc, bold=lv == 1, color=C["accent"] if lv == 1 else C["ink"])
            if j == 0:
                r = p.add_run()
                r._r.append(_el("w:fldChar", **{"w:fldCharType": "begin"}))
                r = p.add_run()
                it = OxmlElement("w:instrText")
                it.set(qn("xml:space"), "preserve")
                it.text = ' TOC \\o "1-2" \\h \\z \\u '
                r._r.append(it)
                r = p.add_run()
                r._r.append(_el("w:fldChar", **{"w:fldCharType": "separate"}))
            f(p.add_run(text))
            f(p.add_run("\t" + str(pg)))
            if j == n - 1:
                r = p.add_run()
                r._r.append(_el("w:fldChar", **{"w:fldCharType": "end"}))
                r.add_break(_page_break())
        notes.append("TOC is a real Word field; page numbers are pre-filled from the PDF layout (right-click > Update Field in Word if text changes)")

    # ---- body
    num = Numberer(pack.get("numbering", []))
    dead = dead_breaks(spec, pack)
    for bi, b in enumerate(body):
        t = b.get("type")
        if t == "heading":
            lv = b.get("level", 1)
            lab = num.next(lv) if b.get("number", True) else ""
            p = para(heads[lv])
            if pack["name"] == "report-blue" and lv == 2 and lab:
                r = p.add_run(f" {lab} ")
                run_fmt(r, color="#FFFFFF", bold=True)
                run_shade(r, C["accent"])
                p.add_run("  ")
                for r in add_rich(p, b["text"], C):
                    run_border(r, C["accent"], 1)
            else:
                if lab:
                    p.add_run(lab)
                add_rich(p, b["text"], C, hl_color=S[f"h{lv}"].get("color", C["ink"]))
        elif t == "paragraph":
            para(doc.styles["Normal"], b.get("text", ""))
        elif t == "bullets":
            for it in b.get("items", []):
                p = para(st_bul)
                p.add_run("•\t")
                add_rich(p, it, C)
        elif t in ("image", "chart"):
            png = fig_png.get(bi)
            fig = next((f for f in info["figures"] if f["i"] == bi), None)
            if t == "chart" and fig and _native_chart(doc, lambda: para(st_fig), fig, info, content_mm, notes, bi):
                png = None
            if png:
                w = content_mm * (b.get("width", 1.0) if t == "image" else 1.0) * (fig or {}).get("scale", 1.0)
                picture(png, w)
                notes.append(f"body[{bi}] {t} inserted as a picture")
            if fig:
                para(st_cap, fig["caption"])
        elif t == "table":
            if not b.get("plain"):
                pc = para(st_cap, _caption_for(b, bi, body, lang))
                pc.paragraph_format.keep_with_next = True
                pc.paragraph_format.space_before = Pt(8)
            _table(doc, b, C, st_tab, content_mm)
        elif t == "callout":
            p = para(st_call)
            if b.get("label"):
                r = p.add_run(b["label"] + "  ")
                r.bold = True
                r.font.color.rgb = RGBColor.from_string(hexc(C["accent"]))
            add_rich(p, b.get("text", ""), C)
        elif t == "kpis":
            _kpis(doc, b, C, st_tab, content_mm, tsty)
        elif t == "quote":
            p = para(st_quote, b.get("text", ""))
            if b.get("by"):
                r = p.add_run()
                r.add_break()
                r = p.add_run(b["by"])
                r.font.size = Pt(9)
                r.font.color.rgb = RGBColor.from_string(hexc(C["muted"]))
        elif t == "pagebreak" and bi not in dead:
            p = para(None)
            p.add_run().add_break(_page_break())
    if meta.get("signer"):
        last = [p for p in doc.paragraphs if p.text.strip()]
        if last:
            last[-1].paragraph_format.keep_with_next = True
            last[-1].paragraph_format.keep_together = True
        for j, (line, ind) in enumerate(zip([meta["signer"], meta.get("sign_date", meta.get("date", ""))], signer_indents(meta))):
            p = para(doc.styles["Normal"])
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            set_par_ind(p._p.get_or_add_pPr(), right_pt=S["body"]["pt"] * ind, right_chars=ind)
            if j == 0:
                p.paragraph_format.space_before = Pt(24)
                p.paragraph_format.keep_with_next = True
            p.add_run(line)

    doc.core_properties.title = plain(meta.get("title", ""))
    doc.core_properties.author = meta.get("org", "") or "deck-engine"
    doc.core_properties.comments = f"deck-engine doc pack {pack['name']}"
    bio = io.BytesIO()
    doc.save(bio)
    return bio.getvalue(), notes


def _page_break():
    from docx.enum.text import WD_BREAK
    return WD_BREAK.PAGE


def _caption_for(b, bi, body, lang):
    n = sum(1 for x in body[: bi + 1] if x.get("type") == "table" and not x.get("plain"))
    text = b.get("caption", "")
    if text and re.match(r"^(表|Table)\s*\d", text):
        return text
    pre = f"表 {n}" if lang == "zh" else f"Table {n}:"
    return f"{pre}  {text}" if text else pre


def _cell(cell, color_side=None):
    return cell._tc.get_or_add_tcPr()


def _tc_borders(cell, **sides):
    tcpr = cell._tc.get_or_add_tcPr()
    kids = []
    for side in ("top", "left", "bottom", "right"):
        if side in sides and sides[side]:
            col, sz = sides[side]
            kids.append(border(side, col, sz))
        else:
            kids.append(_el(f"w:{side}", **{"w:val": "nil"}))
    _put(tcpr, "w:tcBorders", TCPR_ORDER, children=kids)


def _tc_shade(cell, fill):
    _put(cell._tc.get_or_add_tcPr(), "w:shd", TCPR_ORDER, {"w:val": "clear", "w:color": "auto", "w:fill": hexc(fill)})


def _tbl_setup(table, content_mm, spacing_pt=0):
    tblpr = table._tbl.tblPr
    _put(tblpr, "w:tblW", TBLPR_ORDER, {"w:w": int(content_mm / 25.4 * 1440), "w:type": "dxa"})
    _put(tblpr, "w:tblLayout", TBLPR_ORDER, {"w:type": "fixed"})
    if spacing_pt:
        _put(tblpr, "w:tblCellSpacing", TBLPR_ORDER, {"w:w": int(spacing_pt * 20 / 2), "w:type": "dxa"})
    _put(tblpr, "w:tblCellMar", TBLPR_ORDER, children=[
        _el("w:top", **{"w:w": 60, "w:type": "dxa"}), _el("w:left", **{"w:w": 100, "w:type": "dxa"}),
        _el("w:bottom", **{"w:w": 60, "w:type": "dxa"}), _el("w:right", **{"w:w": 100, "w:type": "dxa"})])
    table.alignment = WD_TABLE_ALIGNMENT.CENTER


def _table(doc, b, C, st_tab, content_mm):
    cols = b.get("columns", [])
    rows = b.get("rows", []) + ([b["total"]] if b.get("total") else [])
    t = doc.add_table(rows=len(rows) + 1, cols=len(cols))
    _tbl_setup(t, content_mm)
    if all("width" in c for c in cols):
        weights = [c["width"] for c in cols]
    else:  # like a browser: share the width by content, long text columns capped
        weights = [min(24, max(3, cjk_w(c.get("label", "")) + 1,
                               *[cjk_w(_cell_text(c, r.get(c["key"]))) + 1 for r in rows])) for c in cols]
    tw = sum(weights)
    for j, c in enumerate(cols):
        t.columns[j].width = Mm(content_mm * weights[j] / tw)       # the grid too: LibreOffice and WPS read the widths there
        for cell in t.columns[j].cells:
            cell.width = Mm(content_mm * weights[j] / tw)
    ink, line = C["ink"], C["line"]
    nrows = len(rows) + 1
    # The grid is built once: Table.cell rebuilds every cell of the table on each call, which made a
    # 500-row table take 26 s (#105). No cell is merged here, so the grid is row-major, len(cols) wide.
    grid = t._cells
    for i in range(nrows):
        for j, c in enumerate(cols):
            cell = grid[i * len(cols) + j]
            p = cell.paragraphs[0]
            p.style = st_tab
            al = c.get("align", "right" if c.get("format") in ("num", "pct", "delta", "bar", "heat") else "left")
            p.alignment = ALIGN[al]
            if i == 0:
                r = p.add_run(c.get("label", ""))
                r.bold = True
                if b.get("look") == "band":
                    r.font.color.rgb = RGBColor(255, 255, 255)
                    _tc_shade(cell, C.get("band", C["accent"]))
                _tc_borders(cell, top=(ink, 1.5), bottom=(ink, 1))
                continue
            v = rows[i - 1].get(c["key"])
            r = p.add_run(_cell_text(c, v))
            if c.get("format") == "delta" and isinstance(v, (int, float)):
                r.bold = True
                r.font.color.rgb = RGBColor.from_string(hexc(C.get("accent2", "#2E7D32") if v >= 0 else C["accent"]))
            if b.get("total") and i == nrows - 1:
                r.bold = True
            if c.get("format") == "status" and (tone := status_tone(_cell_text(c, v))):
                r.bold, p.alignment = True, ALIGN["center"]
                r.font.color.rgb = RGBColor.from_string(tone[1])
                _tc_shade(cell, "#" + tone[0])
            last = i == nrows - 1
            _tc_borders(cell, bottom=(ink, 1.5) if last else (line, 0.5))
    # repeat header row on page breaks; no row splits across pages; a short table stays whole
    # (keepNext on every row but the last); a long one keeps its header with 3 body rows and its
    # last 2 rows together. The same rule the PDF follows (docs.keeps_whole, the .tbl CSS).
    keep = keeps_whole(b)
    for i, row in enumerate(t.rows):
        trpr = row._tr.get_or_add_trPr()
        trpr.append(_el("w:cantSplit"))
        if i == 0:
            trpr.append(_el("w:tblHeader"))
        if i < nrows - 1 and (keep or i <= 2 or i == nrows - 2):
            for cell in row.cells:
                for p in cell.paragraphs:
                    p.paragraph_format.keep_with_next = True
    doc.add_paragraph(style=st_tab).paragraph_format.space_after = Pt(6)


def _kpis(doc, b, C, st_tab, content_mm, tsty):
    items = b.get("items", [])
    t = doc.add_table(rows=1, cols=len(items))
    _tbl_setup(t, content_mm, spacing_pt=6)
    for j, it in enumerate(items):
        cell = t.cell(0, j)
        cell.width = Mm(content_mm / len(items))
        _tc_borders(cell)
        _tc_shade(cell, C["soft"])
        p = cell.paragraphs[0]
        p.style = st_tab
        r = p.add_run(it.get("label", ""))
        r.font.size = Pt(8)
        r.font.color.rgb = RGBColor.from_string(hexc(C["muted"]))
        p = cell.add_paragraph(style=st_tab)
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
        r = p.add_run(str(it.get("value", "")))
        r.font.size = Pt(17)
        r.bold = True
        if it.get("unit"):
            r = p.add_run(" " + it["unit"])
            r.font.size = Pt(8)
            r.font.color.rgb = RGBColor.from_string(hexc(C["muted"]))
        if it.get("delta"):
            p = cell.add_paragraph(style=st_tab)
            r = p.add_run(it["delta"])
            r.font.size = Pt(8)
            r.bold = True
            r.font.color.rgb = RGBColor.from_string(hexc(C.get("accent2", C["accent"])))
    doc.add_paragraph(style=st_tab).paragraph_format.space_after = Pt(6)


# ---------------------------------------------------------------- readback check

def _native_chart(doc, new_para, fig, info, content_mm, notes, bi) -> bool:
    """A native Word chart in a new paragraph, or False with the reason in notes (the caller then
    inserts the picture)."""
    from . import docx_charts
    native = fig.get("native")
    if native and (fig.get("spec") or {}).get("center"):
        native = {**native, "center": fig["spec"]["center"]}
    reason = docx_charts.why_not(native)
    if reason is None:
        p = new_para()
        try:
            made = docx_charts.add(doc, p, native, info["chart_style"], fig["w"], fig["h"], Mm(content_mm * fig.get("scale", 1.0)))
        except (ValueError, TypeError, KeyError, IndexError, AttributeError) as e:     # a shape the builder cannot draw: the picture stands in
            made = False
            for child in list(p._p):
                if child.tag != qn("w:pPr"):
                    p._p.remove(child)
            notes.append(f"body[{bi}] native chart failed: {type(e).__name__}")
        if made:
            notes.append(f"body[{bi}] chart is a native Word chart ({native['chart']})")
            return True
        p._p.getparent().remove(p._p)
        reason = "the native builder made no chart"
    notes.append(f"body[{bi}] chart stays a picture: {reason}")
    return False


def check(data, pack, notes=None):
    """Re-open the .docx and confirm the pack's rules really landed in Word's own settings."""
    d = Document(io.BytesIO(data))
    s = d.sections[0]
    S = pack["styles"]
    top, right, bottom, left = pack["page"]["margin_mm"]
    out = []

    def ok(cond, msg):
        out.append({"ok": bool(cond), "msg": msg})

    ok(abs(s.page_width.mm - 210) < 1 and abs(s.page_height.mm - 297) < 1, f"page size {s.page_width.mm:.0f} x {s.page_height.mm:.0f} mm (A4)")
    for name, val, want in (("top", s.top_margin, top), ("right", s.right_margin, right), ("bottom", s.bottom_margin, bottom), ("left", s.left_margin, left)):
        ok(abs(val.mm - want) < 0.5, f"margin {name} {val.mm:.1f} mm (pack {want})")
    for role, name in (("body", "Normal"), ("title", "Title"), ("h1", "Heading 1"), ("h2", "Heading 2"), ("caption", "Caption")):
        st = d.styles[name]
        rf = st.element.rPr.find(qn("w:rFonts"))
        ea = rf.get(qn("w:eastAsia")) if rf is not None else None
        ok(ea == S[role]["ea"], f"{name}: east-asian font {ea} (pack {S[role]['ea']})")
        ok(st.font.size is not None and abs(st.font.size.pt - S[role]["pt"]) < 0.01, f"{name}: size {st.font.size.pt if st.font.size else None} pt (pack {S[role]['pt']})")
        if S[role].get("line_pt"):
            ls = st.paragraph_format.line_spacing
            ok(ls is not None and abs(ls.pt - S[role]["line_pt"]) < 0.1, f"{name}: exact line spacing {ls.pt if ls else None} pt (pack {S[role]['line_pt']})")
    ind = d.styles["Normal"].element.pPr.find(qn("w:ind"))
    want_chars = int(S["body"].get("indent_chars", 0) * 100)
    ok(ind is not None and int(ind.get(qn("w:firstLineChars"), 0)) == want_chars, f"Normal: first-line indent {want_chars / 100:.0f} chars")
    oe = pack["footer"]["odd"] != pack["footer"]["even"]
    ok(d.settings.odd_and_even_pages_header_footer == oe, f"odd/even page numbers {'on' if oe else 'off'}")
    fx = s.footer._element.xml
    ok("PAGE" in fx, "footer holds a PAGE field")
    if notes is not None:
        from .docx_charts import read_back
        want = sum(1 for n in notes if "is a native Word chart" in n)
        got = read_back(data)
        ok(len(got) == want and all(c["workbook"] and c["series"] for c in got),
           f"native charts: {len(got)} chart parts with data and workbook (built {want})")
    return out
