"""Document engine: doc spec -> paged HTML -> PDF (real page numbers, TOC filled from the PDF),
plus a native DOCX with real Word styles. Same spec, same charts and artwork as the decks."""
from __future__ import annotations

import html as html_mod
import io
import json
import re
from pathlib import Path

from . import art, browser as BR, charts
from .budget import check as budget_check
from .style import load_pack, resolve
from .util import esc, image_ref, rich, plain, mix

MM = 96 / 25.4
CN = "零一二三四五六七八九十"
FIG_ROOM_MM = 30      # the text block height a figure leaves for its caption and the heading kept with it


def fig_scale(pack, w_px, h_px) -> float:
    """How much a figure w_px wide and h_px tall shrinks so it fits one page with its caption.
    Taller than that, Chrome slices it across two pages and Word pushes it past the page foot."""
    top, _, bottom, _ = pack["page"]["margin_mm"]
    room = (297 - top - bottom - FIG_ROOM_MM) * MM
    return min(1.0, room / h_px) if h_px > 0 else 1.0


KEEP_TABLE_ROWS = 12   # a table with at most this many body rows (total included) stays on one page
# a longer table keeps its header with the first 3 body rows and its last 2 rows together


def keeps_whole(b) -> bool:
    """One rule for the PDF and the DOCX: a short table stays whole; a longer one flows from where it falls."""
    return len(b.get("rows", [])) + (1 if b.get("total") else 0) <= KEEP_TABLE_ROWS


TYPED_NUM = re.compile(r"^\s*(第[一二三四五六七八九十百零〇\d]+[章节部分篇]|[一二三四五六七八九十]+[、．.]|[(（][一二三四五六七八九十\d]+[)）]"
                       r"|\d{1,2}(?:[.．]\d{1,2})+[.．、]?(?=\s|[^\d%x])|\d{1,2}[.．、](?=\s|[^\d])"
                       r"|(?:chapter|section|part)\s+\d{1,2}\b(?!\s+of\b)[.:]?)", re.I)
# "3.5 million users" and "2.1 亿元投资" open with a figure, not with a number of the outline
FIGURE_LEAD = re.compile(r"^\s*\d{1,2}[.．]\d{1,2}\s*(?:[a-z%％]|[万亿千百倍个天年月日周小台套米吨度元分]|(?:[KMG]?W|[KMGTP]B|[KMG]?Hz|kWh|MWh|GWh|USD|SGD|CNY|RMB)\b)")


def typed_number(text) -> str | None:
    """The number a heading's text starts with (一、, （二）, 第三章, 1., 2.1, Chapter 4), if any.
    A doc pack numbers its headings, so a typed number prints twice (一、一、总体目标)."""
    t = plain(str(text or ""))
    m = TYPED_NUM.match(t)
    return m.group(1) if m and not FIGURE_LEAD.match(t) else None


def dead_breaks(spec, pack) -> set[int]:
    """Body indices of page breaks that can only make an empty page: at the start of a page (after
    the report cover or the contents, or after another break), at the end of the body, or just
    before a heading whose style starts a page itself. The PDF and the DOCX both drop them."""
    body = spec.get("body", [])
    starts = lambda b: (b.get("type") == "heading" and b.get("level", 1) == 1
                        and pack["styles"].get("h1", {}).get("page_break_before"))
    at_start = pack.get("cover") == "report" or bool(pack.get("toc") and spec.get("toc", True))
    dead = set()
    for i, b in enumerate(body):
        if b.get("type") != "pagebreak":
            at_start = False
            continue
        rest = [x for x in body[i + 1:] if x.get("type") != "pagebreak"]
        if at_start or (not rest and not spec.get("meta", {}).get("signer")) or (rest and starts(rest[0])):
            dead.add(i)
        else:
            at_start = True
    return dead


def blank_pages(page_texts, drawn=None) -> list[int]:
    """1-based numbers of pages with nothing on them but running header, footer and page number:
    every line is a page number or also appears on another page, and (when `drawn` gives each
    page's (images, paths) counts) no picture and no more vector paths than the fewest a page with
    text of its own draws (the header rule), so a page holding only a figure is not blank."""
    if len(page_texts) < 2:
        return []
    lines = [{x.strip() for x in t.splitlines() if x.strip()} for t in page_texts]
    seen = {}
    for ls in lines:
        for x in ls:
            seen[x] = seen.get(x, 0) + 1
    folio = re.compile(r"^[\W\d_]*$")
    textless = [all(seen[x] > 1 or folio.match(x) for x in ls) for ls in lines]
    if drawn:
        chrome = min((p for (_, p), t in zip(drawn, textless) if not t), default=0)
        textless = [t and img == 0 and p <= chrome for t, (img, p) in zip(textless, drawn)]
    return [n + 1 for n, t in enumerate(textless) if t]


BANNED = ["赋能", "极致", "重磅", "行业领先", "world-class", "best-in-class", "cutting-edge", "synergy"]


def cn_num(n: int) -> str:
    if n <= 10:
        return CN[n]
    if n < 20:
        return "十" + (CN[n - 10] if n > 10 else "")
    t, u = divmod(n, 10)
    return CN[t] + "十" + (CN[u] if u else "")


def cjk_w(text) -> float:
    """Width in CJK character units (a Latin letter or digit counts as half)."""
    return sum(1 if ord(ch) > 0x2E80 else 0.5 for ch in str(text or ""))


def issuer_pt(pack, text) -> float:
    """GB/T 9704 issuer mark: as big as the pack says, shrunk so it fits on one line of the type area."""
    iss = pack["styles"].get("issuer", pack["styles"]["title"])
    _, right, _, left = pack["page"]["margin_mm"]
    avail = (210 - left - right) / 25.4 * 72 * 0.96
    n = max(1.0, cjk_w(text))
    track = iss.get("tracking_pt", 4)
    return round(min(iss["pt"], (avail - (n - 1) * track) / n), 1)


def signer_indents(meta):
    """Date sits 4 chars from the right edge; the signer is centred over the date."""
    d = cjk_w(meta.get("sign_date", meta.get("date", "")))
    s_ = cjk_w(meta.get("signer", ""))
    return max(0.0, 4 + (d - s_) / 2), 4.0


class Numberer:
    def __init__(self, fmts):
        self.fmts = fmts
        self.c = [0, 0, 0, 0]

    def next(self, level: int) -> str:
        i = level - 1
        self.c[i] += 1
        for j in range(i + 1, 4):
            self.c[j] = 0
        f = self.fmts[i] if i < len(self.fmts) else ""
        if not f:
            return ""
        n = self.c[i]
        if "{m}" in f:
            return f.replace("{n}", str(self.c[i - 1])).replace("{m}", str(n))
        return f.replace("{cn}", cn_num(n)).replace("{nn}", f"{n:02d}").replace("{n}", str(n))


def css_str(t) -> str:
    """Text safe inside a CSS "..." string in the page's <style> element: CSS ends a string at any newline
    (\\n, \\r, \\f), and HTML ends the element at a tag whatever the CSS says, so < is written as its CSS code."""
    return re.sub(r"[\n\r\f]", " ", str(t or "")).replace("\\", "\\\\").replace('"', '\\"').replace("<", "\\3c ")


SANS_CJK = {"Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "DengXian"}


def font_css(sty) -> str:
    css = list(sty.get("css", []))
    if SANS_CJK & set(css):             # a sans style stays sans where YaHei is not installed (Linux, the server)
        return ", ".join(f"'{f}'" for f in css + [x for x in ("Noto Sans CJK SC", "Noto Sans SC") if x not in css]) + ", sans-serif"
    return ", ".join(f"'{f}'" for f in css) + ", serif"


def style_css(name, sty, colors) -> str:
    rules = [f"font-family:{font_css(sty)}", f"font-size:{sty['pt']}pt", f"font-weight:{700 if sty.get('bold') else 400}",
             f"color:{sty.get('color', colors['ink'])}"]
    if sty.get("italic"):
        rules.append("font-style:italic")
    if sty.get("line_pt"):
        rules.append(f"line-height:{sty['line_pt']}pt")
    elif sty.get("line_mult"):
        rules.append(f"line-height:{sty['line_mult']}")
    if sty.get("align"):
        rules.append(f"text-align:{sty['align']}")
    if sty.get("indent_chars"):
        rules.append(f"text-indent:{sty['indent_chars']}em")
    rules.append(f"margin:{sty.get('before_pt', 0)}pt 0 {sty.get('after_pt', 0)}pt 0")
    if sty.get("shade"):
        rules.append(f"background:{sty['shade']};padding:3pt 0")
    if sty.get("tracking_pt"):
        rules.append(f"letter-spacing:{sty['tracking_pt']}pt")
    return f".doc {name}{{{';'.join(rules)}}}"


# ---------------------------------------------------------------- HTML

def build_html(spec, base_dir=None, toc_pages=None):
    pack = load_pack((spec.get("style") or {}).get("pack", "memo"))
    if spec.get("toc") is True and not pack.get("toc"):          # a long document in a look made for short ones may still ask for its contents page
        pack = {**pack, "toc": True}
    meta = spec.get("meta", {})
    lang = meta.get("lang", "zh")
    S, C = pack["styles"], pack["colors"]
    brk = (spec.get("style") or {}).get("chapter_break")
    if isinstance(brk, bool):          # the spec (or render, for short chapters) overrides the pack
        S["h1"]["page_break_before"] = brk
    top, right, bottom, left = pack["page"]["margin_mm"]
    col_px = (210 - left - right) * MM
    cst = resolve({"pack": pack.get("chart_pack", "consult"), "density": "standard"})
    num = Numberer(pack.get("numbering", []))
    fig_n = tab_n = 0
    parts, heads, figures = [], [], []
    captions = []       # numbers the engine gave captions ("表 1", "Figure 2:"): page_text markers
    tick_runs = []      # each chart's axis tick labels in drawing order: page_text ticks

    def cap(kind, text):
        nonlocal fig_n, tab_n
        if kind == "fig":
            fig_n += 1
            pre = f"图 {fig_n}" if lang == "zh" else f"Figure {fig_n}:"
        else:
            tab_n += 1
            pre = f"表 {tab_n}" if lang == "zh" else f"Table {tab_n}:"
        if text and re.match(r"^(图|表|Figure|Table)\s*\d", text):
            return text
        captions.append({"label": pre, "text": plain(text or "")})
        return f"{pre}  {text}" if text else pre

    # cover / title block
    cover = pack.get("cover")
    if cover == "report":
        img = spec.get("cover", {}).get("image") or {"art": "mountains"}
        src = _img_src(img, 1600, 900, cst, base_dir)
        parts.append(
            f'<section class="cover-report">'
            f'<div class="cr-year">{esc(meta.get("year", ""))}</div>'
            f'<div class="cr-title">{rich(meta.get("title", ""))}</div>'
            f'<div class="cr-en">{esc(meta.get("en_title", ""))}</div>'
            f'<div class="cr-band"></div><img class="cr-img" data-fig="cover" src="{esc(src)}">'
            f'<div class="cr-org">{esc(meta.get("org", ""))}<br>{esc(meta.get("date", ""))}</div></section>')
    elif cover == "memo":
        kick = " &middot; ".join(esc(str(v)) for v in (meta.get("org"), meta.get("date")) if v)   # no lone dot when either is missing
        parts.append((f'<div class="memo-kick">{kick}</div>' if kick else "")
                     + f'<h1 class="title">{rich(meta.get("title", ""))}</h1>'
                     + (f'<div class="subtitle">{rich(meta.get("subtitle", ""))}</div>' if meta.get("subtitle") else "")
                     + '<div class="memo-rule"></div>')
    else:  # gov
        if meta.get("issuer"):
            parts.append(f'<div class="issuer" style="font-size:{issuer_pt(pack, meta["issuer"])}pt">{esc(meta["issuer"])}</div>'
                         + (f'<div class="docno">{esc(meta.get("doc_no", ""))}</div>' if meta.get("doc_no") else "")
                         + '<div class="redline"></div>')
        parts.append(f'<h1 class="title">{rich(meta.get("title", ""))}</h1>')
        if meta.get("subtitle"):
            parts.append(f'<div class="subtitle">{rich(meta["subtitle"])}</div>')
        if meta.get("to"):
            parts.append(f'<p class="to">{esc(meta["to"])}：</p>')

    body = spec.get("body", [])
    if pack.get("toc") and spec.get("toc", True):
        entries = []
        k = 0
        tmp = Numberer(pack.get("numbering", []))
        for b in body:
            if b.get("type") == "heading" and b.get("level", 1) <= 2:
                lab = tmp.next(b.get("level", 1)) if b.get("number", True) else ""
                pg = (toc_pages or {}).get(k, "")
                entries.append(f'<div class="toc-e toc-l{b.get("level", 1)}"><span>{esc(lab)}{esc(plain(b["text"]))}</span>'
                               f'<i></i><span class="pg">{pg}</span></div>')
                k += 1
            elif b.get("type") == "heading":
                tmp.next(b.get("level", 1))
        parts.append(f'<section class="toc{" toc-long" if len(entries) > 40 else ""}"><div class="toc-h">{"目录" if lang == "zh" else "Contents"}</div>{"".join(entries)}</section>')

    hk = 0
    dead = dead_breaks(spec, pack)
    for bi, b in enumerate(body):
        t = b.get("type")
        n0 = len(parts)
        if t == "heading":
            lv = b.get("level", 1)
            lab = num.next(lv) if b.get("number", True) else ""
            hid = f"h{hk}" if lv <= 2 else ""
            if lv <= 2:
                heads.append({"k": hk, "text": plain(b["text"]), "label": lab, "lv": lv})
                hk += 1
            if pack["name"] == "report-blue" and lv == 2:
                parts.append(f'<h3 class="h2 badge-h" id="{hid}"><span class="badge">{esc(lab)}</span><span class="bt">{rich(b["text"])}</span></h3>')
            else:
                tag = {1: "h2", 2: "h3", 3: "h4", 4: "h5"}[lv]
                parts.append(f'<{tag} class="h{lv}" id="{hid}">{esc(lab)}{rich(b["text"])}</{tag}>')
        elif t == "paragraph":
            parts.append(f'<p class="body">{rich(b.get("text", ""))}</p>')
        elif t == "bullets":
            parts.append('<ul class="bl">' + "".join(f'<li>{rich(i)}</li>' for i in b.get("items", [])) + "</ul>")
        elif t == "image":
            w = col_px * b.get("width", 1.0)
            h = w * b.get("ratio", 0.5625)
            k = fig_scale(pack, w, h)
            w, h = w * k, h * k
            src = _img_src(b, int(w * 2), int(h * 2), cst, base_dir)
            c = cap("fig", b.get("caption", ""))
            figures.append({"i": bi, "kind": "image", "caption": c, "scale": k})
            parts.append(f'<figure class="fig" data-fig="{bi}"><img src="{esc(src)}" style="width:{w:.0f}px;height:{h:.0f}px;object-fit:cover"></figure>'
                         f'<div class="caption">{esc(c)}</div>')
        elif t == "chart":
            w = 1000
            h = w * b.get("ratio", 0.46)
            svg = charts.render(b, w, h, cst, chart_id=f"d{bi}")
            ticks = [html_mod.unescape(t) for t in re.findall(r'data-tick="">([^<]*)</text>', svg)]
            if len(ticks) >= 2:
                tick_runs.append(ticks)
            c = cap("fig", b.get("caption", ""))
            k = fig_scale(pack, col_px, col_px * h / w)
            from .docx_charts import native_spec
            figures.append({"i": bi, "kind": "chart", "caption": c, "spec": b, "scale": k, "native": native_spec(svg), "w": w, "h": h})
            parts.append(f'<figure class="fig chartfig" data-fig="{bi}" style="width:{col_px * k:.0f}px;margin-left:auto;margin-right:auto">{svg}</figure><div class="caption">{esc(c)}</div>')
        elif t == "table":
            if b.get("plain"):                  # a form's table stands under its heading: no "Table 3"
                parts.append(_table_html(b, C))
                continue
            c = cap("tab", b.get("caption", ""))
            parts.append(f'<div class="caption tcap">{esc(c)}</div>' + _table_html(b, C))
        elif t == "callout":
            parts.append(f'<div class="callout">' + (f'<b class="co-l">{esc(b["label"])}</b>' if b.get("label") else "") + f'{rich(b.get("text", ""))}</div>')
        elif t == "kpis":
            cells = "".join(f'<td><div class="k-l">{esc(i.get("label", ""))}</div><div class="k-v">{esc(i.get("value", ""))}<small>{esc(i.get("unit", ""))}</small></div>'
                            + (f'<div class="k-d">{esc(i["delta"])}</div>' if i.get("delta") else "") + "</td>" for i in b.get("items", []))
            parts.append(f'<table class="kpis"><tr>{cells}</tr></table>')
        elif t == "quote":
            parts.append(f'<blockquote>{rich(b.get("text", ""))}' + (f'<cite>{esc(b["by"])}</cite>' if b.get("by") else "") + "</blockquote>")
        elif t == "pagebreak" and bi not in dead:
            parts.append('<div class="pb"></div>')
        if len(parts) > n0:   # mark the block's first element so governance can name it (no layout change)
            parts[n0] = re.sub(r"^<(\w+)", rf'<\1 data-b="{bi}"', parts[n0], count=1)
    if meta.get("signer"):
        si, di = signer_indents(meta)
        parts.append(f'<div class="sign"><div style="margin-right:{si}em">{esc(meta["signer"])}</div>'
                     f'<div style="margin-right:{di}em">{esc(meta.get("sign_date", meta.get("date", "")))}</div></div>')

    css = _doc_css(pack, meta)
    html = (f'<!doctype html><html lang="{esc(lang)}"><head><meta charset="utf-8"><title>{esc(plain(meta.get("title", "")))}</title>'
            f'<style>{css}</style></head><body class="doc pk-{pack["name"]}">{"".join(parts)}</body></html>')
    return html, {"pack": pack, "heads": heads, "captions": captions, "tick_runs": tick_runs, "figures": figures, "col_px": col_px,
                  "chart_style": cst}


def _img_src(img, w, h, cst, base_dir):
    if img.get("art"):
        pal = {"paper": "#FFFFFF", "accent": cst.c["accent"], "deep": cst.c.get("accent2", "#0A3D91"), "glow": cst.c["accent"], "line": cst.c["line"]}
        pal.update(img.get("palette", {}))
        return art.data_uri(img["art"], w, h, pal, img.get("seed", "doc"))
    import base64, mimetypes
    p = image_ref(img.get("src", ""), base_dir)
    if isinstance(p, str):
        return p
    mime = mimetypes.guess_type(str(p))[0] or "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()


SEP = re.compile(r"(\s*[|\u00b7]\s*)")


def header_text(template: str, meta: dict) -> str:
    """The running-header text: "{org} | {title}" with each field filled, and a field left empty
    takes its separator with it (no "| Title" or "2025 |")."""
    fields = {"year": meta.get("year", ""), "org": meta.get("org", ""),
              "title": plain(meta.get("short_title", meta.get("title", "")))}
    bits = SEP.split(template)
    pieces, seps = bits[0::2], bits[1::2]
    out = ""
    for k, piece in enumerate(pieces):
        val = piece.format(**fields).strip()
        if not val:
            continue
        out += (seps[k - 1] if out and k else "") + val
    return out


def _cell_html(txt) -> str:
    """Cell text, with break points (<wbr>, no characters) inside a token over 24 characters (a URL, a file
    path, an ID), so it wraps in its column instead of making the table wider than the page."""
    def soft(m):
        t = m.group(0)
        cut = re.sub(r"(?<=[/_\-.?&=@:])(?=\w)", "\x00", t)
        return "\x00".join("\x00".join(re.findall(r".{1,16}", p)) for p in cut.split("\x00"))
    return esc(re.sub(r"[\x21-\x7e]{25,}", soft, str(txt or "").replace("\x00", ""))).replace("\x00", "<wbr>")


def _table_html(b, C):
    cols = b.get("columns", [])
    band, tot = b.get("look") == "band", sum(c.get("width") or 0 for c in cols)
    wide = "".join(f'<col style="width:{c["width"] / tot:.1%}">' for c in cols) if band and all(c.get("width") for c in cols) else ""
    th = "".join(f'<th style="{"background:" + C.get("band", C["accent"]) + ";color:#fff;" if band else ""}text-align:{c.get("align", "right" if c.get("format") in ("num", "pct", "delta") else "center" if c.get("format") == "mark" else "left")}">{esc(c.get("label", ""))}</th>' for c in cols)
    rows = []
    for r in b.get("rows", []) + ([b["total"]] if b.get("total") else []):
        tds = []
        for c in cols:
            v = r.get(c["key"])
            txt = _cell_text(c, v)
            al = c.get("align", "right" if c.get("format") in ("num", "pct", "delta", "bar", "heat") else "center" if c.get("format") == "mark" else "left")
            col = "font-weight:700" if c.get("format") == "mark" else ""
            if c.get("format") == "delta" and isinstance(v, (int, float)):
                col = f"color:{C.get('accent2', '#2E7D32') if v >= 0 else C['accent']};font-weight:700"
            if c.get("format") == "status" and (tone := status_tone(txt)):
                col = f"background:#{tone[0]};color:#{tone[1]};font-weight:700;text-align:center"
            tds.append(f'<td style="text-align:{al};{col}">{_cell_html(txt)}</td>')
        rows.append("<tr>" + "".join(tds) + "</tr>")
    return f'<table class="tbl{" keep" if keeps_whole(b) else ""}"{' style="table-layout:fixed"' if wide else ""}>{"<colgroup>" + wide + "</colgroup>" if wide else ""}<thead><tr>{th}</tr></thead><tbody>{"".join(rows)}</tbody></table>'


TONES = ((r"进行中|部分|待确认|in progress|to confirm|ongoing", "FFF1CC", "8A5A00"), (r"未通过|未开始|未完成|延期|逾期|not started|delayed|late|blocked", "FBE3E3", "9C1C1C"), (r"通过|已完成|完成|关闭|done|closed", "E2F2E4", "1E6B2E"))


def status_tone(text: str) -> tuple[str, str] | None:
    """(fill, ink) of a status word, the same three tones as in the workbooks."""
    return next(((bg, fg) for rx, bg, fg in TONES if re.search(rx, str(text), re.I)), None)


def _cell_text(c, v):
    from .util import fmt_num
    if v is None:
        return ""
    f = c.get("format", "text")
    if f in ("num", "bar", "heat"):
        return fmt_num(v, c.get("decimals"), c.get("unit", ""))
    if f == "pct":
        return fmt_num(v, c.get("decimals"), "%", usual=1)
    if f == "delta":
        return fmt_num(v, c.get("decimals"), c.get("unit", "%"), sign=True, usual=1)
    if f == "spark":
        return ""
    return plain(v)


def _doc_css(pack, meta):
    S, C = pack["styles"], pack["colors"]
    top, right, bottom, left = pack["page"]["margin_mm"]
    pg = S["page"]
    fmt = pack["footer"]["format"]
    pre, post = fmt.split("{")[0], fmt.split("}")[-1]
    counter = "counter(page, decimal-leading-zero)" if "{nn}" in fmt else "counter(page)"
    pill = pack["footer"]["kind"] == "pill"
    box = (f'content:"{css_str(pre)}" {counter} "{css_str(post)}";font-family:{font_css(pg)};font-size:{pg["pt"]}pt;color:{pg.get("color", C["ink"])};'
           + (f'background:{C["accent"]};border-radius:3.2mm;width:14mm;height:6.4mm;margin-top:7mm;margin-bottom:auto;'
              f'padding:0;text-align:center;vertical-align:middle;font-weight:700;' if pill else "")
           + (f'vertical-align:top;padding-top:{pack["footer"]["offset_mm"]}mm;' if pack["footer"].get("offset_mm") else ""))
    odd_side = "right" if pack["footer"]["odd"] == "right" else "left"
    even_side = "left" if pack["footer"]["even"] == "left" else "right"
    head = ""
    if pack.get("header") and pack["header"]["kind"] == "band":
        txt = header_text(pack["header"]["text"], meta)
        hs = S.get("header", S["body"])
        band = f'background:{C["band"]};color:#fff;font-family:{font_css(hs)};font-size:{hs["pt"]}pt;font-weight:700;'
        head = (f'@top-center{{content:"{css_str(txt)}";{band}width:100%;text-align:left;padding-left:8mm;box-sizing:border-box;'
                f'vertical-align:middle;height:11mm;margin-top:9mm}}')
    elif pack.get("header") and pack["header"]["kind"] == "line":
        txt = header_text(pack["header"]["text"], meta)
        hs = S.get("header", S["body"])
        head = f'@top-left{{content:"{css_str(txt)}";font-family:{font_css(hs)};font-size:{hs["pt"]}pt;color:{hs.get("color", C["muted"])};border-bottom:0.5pt solid {C["line"]};vertical-align:bottom;padding-bottom:3pt{";margin-bottom:9pt" if pack.get("air") else ""}}}'
    first_blank = "@page:first{@top-left{content:none;background:none}@top-center{content:none;background:none}@top-right{content:none;background:none}@bottom-left{content:none;background:none}@bottom-right{content:none;background:none}}" if pack.get("cover") == "report" else ""
    rules = [
        f"@page{{size:A4;margin:{top}mm {right}mm {bottom}mm {left}mm;{head}}}",
        f"@page:right{{@bottom-{odd_side}{{{box}margin-{odd_side}:{'1em' if not pill else '0'}}}}}",
        f"@page:left{{@bottom-{even_side}{{{box}margin-{even_side}:{'1em' if not pill else '0'}}}}}",
        first_blank,
        "html,body{margin:0;background:#fff}",
        # a long token (URL, file path, ID) wraps instead of running past the text block, where
        # Chrome's PDF cuts it off; tables keep their own sizing and are measured instead
        ".doc p,.doc li,.doc blockquote,.doc .callout,.doc .caption,.doc .subtitle,.doc .title{overflow-wrap:break-word}",
        ".doc{color:%s}" % C["ink"],
        style_css("p.body", S["body"], C), style_css("li", {**S["body"], "indent_chars": 0}, C),
        style_css(".title", S["title"], C), style_css(".subtitle", S["subtitle"], C),
        style_css(".h1", S["h1"], C), style_css(".h2", S["h2"], C), style_css(".h3", S["h3"], C), style_css(".h4", S["h4"], C),
        style_css(".caption", S["caption"], C), style_css(".tbl", {**S["table"], "indent_chars": 0}, C),
        ".doc .h1{break-after:avoid}.doc .h2,.doc .h3,.doc .h4{break-after:avoid}",
        ".doc .h1{%s}" % ("break-before:page" if S["h1"].get("page_break_before") else ""),
        ".doc .h1{%s}" % (f"border-bottom:1pt solid {C['line']};padding-bottom:3pt" if S["h1"].get("rule") else ""),
        ".doc ul.bl{margin:0 0 6pt 1.2em;padding:0}.doc ul.bl li{text-indent:0}",
        ".doc em.hl{font-style:normal;font-weight:700;color:%s}" % C.get("hl", C["accent"]),
        ".fig{margin:6pt 0 0 0;break-inside:avoid;text-align:center}.fig img{display:block;margin:0 auto}",
        ".chartfig .chart{width:100% !important;height:auto !important}.chartfig svg{width:100%;height:auto}",
        ".caption{break-before:avoid}.tcap{break-after:avoid;margin-top:8pt}",
        f".tbl{{width:100%;border-collapse:collapse;margin:2pt 0 10pt 0}}.tbl.keep{{break-inside:avoid}}.tbl tr{{break-inside:avoid}}"
        f".tbl tbody tr:nth-child(-n+2):not(:last-child),.tbl tbody tr:nth-last-child(2){{break-after:avoid}}.tbl th{{font-weight:700;border-bottom:1pt solid {C['ink']};border-top:1.5pt solid {C['ink']};padding:3pt 5pt}}"
        f".tbl td{{border-bottom:0.5pt solid {C['line']};padding:3pt 5pt}}.tbl tr:last-child td{{border-bottom:1.5pt solid {C['ink']}}}",
        f".callout{{background:{C['soft']};border-left:3pt solid {C['accent']};padding:6pt 10pt;margin:6pt 0 10pt 0;font-family:{font_css(S['body'])};font-size:{S['body']['pt']}pt;line-height:1.5}}.co-l{{color:{C['accent']};margin-right:8pt}}",
        f".kpis{{width:100%;border-collapse:separate;border-spacing:6pt 0;margin:4pt -6pt 10pt -6pt}}.kpis td{{background:{C['soft']};padding:7pt 9pt;vertical-align:top;font-family:{font_css(S['table'])}}}"
        f".k-l{{font-size:8pt;color:{C['muted']}}}.k-v{{font-size:17pt;font-weight:700;color:{C['ink']}}}.k-v small{{font-size:8pt;margin-left:2pt;color:{C['muted']}}}.k-d{{font-size:8pt;font-weight:700;color:{C.get('accent2', C['accent'])}}}",
        f"blockquote{{margin:8pt 0;padding:6pt 14pt;border-left:3pt solid {C['accent']};font-family:{font_css(S['h2'])};font-size:{S['body']['pt'] + 1}pt}}cite{{display:block;font-size:9pt;color:{C['muted']};margin-top:4pt}}",
        ".doc .tbl{margin:3pt 0 11pt 0}.doc .tcap{margin:10pt 0 0 0}.doc .caption{margin-bottom:4pt}.doc .fig + .caption{margin:4pt 0 10pt 0}" if pack.get("air") else "",
        ".pb{break-after:page}",
        # gov
        f".issuer{{font-family:{font_css(S.get('issuer', S['title']))};font-size:{S.get('issuer', S['title'])['pt']}pt;color:{C['accent']};text-align:center;letter-spacing:{S.get('issuer', S['title']).get('tracking_pt', 4)}pt;margin-top:20mm;line-height:1.2;white-space:nowrap}}",
        f".docno{{font-family:{font_css(S['body'])};font-size:{S['body']['pt']}pt;text-align:center;margin-top:14pt}}",
        f".redline{{border-top:2pt solid {C['accent']};margin:6pt 0 26pt 0}}",
        f".to{{font-family:{font_css(S['body'])};font-size:{S['body']['pt']}pt;line-height:{S['body'].get('line_pt', 28)}pt;margin:0}}",
        f".sign{{font-family:{font_css(S['body'])};font-size:{S['body']['pt']}pt;line-height:{S['body'].get('line_pt', 28)}pt;text-align:right;margin:24pt 0 0 0;break-before:avoid;break-inside:avoid}}",
        # report
        f".cover-report{{height:240mm;position:relative;break-after:page}}.cr-year{{position:absolute;right:0;top:0;border:1.5pt solid {C.get('accent2', C['accent'])};color:{C.get('accent2', C['accent'])};font:700 16pt 'Segoe UI';padding:2pt 8pt}}"
        f".cr-title{{position:absolute;left:0;top:22mm;font:700 26pt 'Microsoft YaHei';color:{C['accent']};line-height:1.35}}.cr-en{{position:absolute;left:0;top:56mm;font:11pt 'Segoe UI';color:{C.get('accent2', C['accent'])}}}"
        f".cr-band{{position:absolute;left:0;right:0;top:70mm;height:4mm;background:{C.get('accent2', C['accent'])}}}.cr-img{{position:absolute;left:0;top:74mm;width:100%;height:110mm;object-fit:cover}}"
        f".cr-org{{position:absolute;left:0;right:0;bottom:0;text-align:center;font:12pt 'Microsoft YaHei';line-height:1.8}}",
        f".toc{{break-after:page}}.toc-h{{font:700 22pt 'Microsoft YaHei';color:{C['accent']};margin:4mm 0 10mm 0;letter-spacing:6pt}}"
        f".toc-e{{display:flex;align-items:baseline;gap:6pt;font-family:'Microsoft YaHei';font-size:10.5pt;line-height:2}}.toc-long .toc-e{{line-height:1.6}}.toc-e i{{flex:1;border-bottom:1pt dotted {C['muted']}}}"
        f".toc-l1{{font-weight:700;color:{C['accent']}}}.toc-l2{{padding-left:2em;color:{C['ink']}}}",
        f".badge-h{{display:flex;align-items:center;gap:8pt;text-indent:0}}.badge{{display:inline-flex;align-items:center;justify-content:center;min-width:20pt;height:20pt;border-radius:50%;"
        f"background:{C['accent']};color:#fff;font:700 9pt 'Segoe UI'}}.bt{{border:1pt solid {C['accent']};border-radius:10pt;padding:1pt 12pt}}",
        f".memo-kick{{font:700 8.5pt 'Segoe UI';letter-spacing:1.5pt;text-transform:uppercase;color:{C['accent']};margin-bottom:6pt}}.memo-rule{{border-top:2pt solid {C['ink']};margin:4pt 0 12pt 0}}",
    ]
    return "".join(rules)


# ---------------------------------------------------------------- orchestration

def pdf_page_text(pdf: bytes, footer_format: str = "{n}", heads: list | None = None,
                  toc: dict | None = None, toc_word: str | None = None, tick_runs: list | None = None) -> list[dict]:
    """What each page of the final PDF shows, line by line, for a caller's number guard.

    Kept apart from `text`: the footer page number (`page_number`, the pack's footer format filled with
    that page's number) and the engine's own numbering (`markers`): a heading's number when the rest of
    the line is that heading's text (`heads`: label and text per numbered heading and numbered caption,
    from build_html; a caption with no text is its label alone), and
    on the contents page the TOC page numbers (`toc`). A chart's axis tick labels (`tick_runs`, in the
    order the SVG draws them) go to `ticks` where they appear as one contiguous run of whole lines, once per
    chart; a lone "10" in a table never matches a run. Lines come from pdfread.page_lines, which reads
    letter-spaced text whole ("30 NOVEMBER", not "3 0 N O V E M B E R")."""
    from . import pdfread
    labels = [(str(h.get("label") or "").strip(), re.sub(r"\s+", "", str(h.get("text") or "")))
              for h in heads or [] if str(h.get("label") or "").strip()]
    labels.sort(key=lambda lt: -len(lt[0]))      # "1.10" before "1.1"
    toc_numbers = {str(v) for v in (toc or {}).values()}
    runs = [list(r) for r in tick_runs or [] if len(r) >= 2]
    flat = lambda t: re.sub(r"\s+", "", t)
    out = []
    with pdfread.open_pdf(pdf) as d:
        pages = [pdfread.page_lines(d[i]) for i in range(len(d))]
    for pno, lines in enumerate(pages):
        mark = footer_format.replace("{nn}", f"{pno + 1:02d}").replace("{n}", str(pno + 1)).strip()
        number = None
        if mark in lines:
            lines.pop(len(lines) - 1 - lines[::-1].index(mark))
            number = mark
        is_toc = bool(toc_word) and any(flat(ln) == toc_word for ln in lines)
        ticks = []
        for run in list(runs):
            n = len(run)
            at = next((k for k in range(len(lines) - n + 1) if lines[k:k + n] == run), None)
            if at is not None:
                ticks.extend(run)
                lines = lines[:at] + lines[at + n:]
                runs.remove(run)
        text, markers = [], []
        for k, ln in enumerate(lines):
            if is_toc and ln in toc_numbers:
                markers.append(ln)
                continue
            nxt = flat(lines[k + 1]) if k + 1 < len(lines) else ""
            for lab, head in labels:
                if ln == lab and (not head or (nxt and (nxt.startswith(head[:12]) or head.startswith(nxt[:12])))):
                    markers.append(lab)          # the number alone on its line, its heading next
                    ln = ""
                    break
                if head and ln.startswith(lab) and len(ln) > len(lab):
                    rest = ln[len(lab):].lstrip(" .、:)")
                    if rest and flat(rest)[:12] and (head.startswith(flat(rest)[:12]) or flat(rest).startswith(head[:12])):
                        markers.append(lab)
                        ln = rest
                        break
            if ln:
                text.append(ln)
        out.append({"page": pno + 1, "text": text, "page_number": number, "markers": markers, "ticks": ticks})
    return out
def picture_of(block: dict, lang: str = "zh", base_dir=None):
    """One marked picture or diagram as an image, without the slide around it."""
    return _pictures([block], lang, base_dir)[0]


def _pictures(blocks: list[dict], lang: str, base_dir=None) -> list:
    import io
    from PIL import Image, ImageChops
    from . import engine
    slides = [{"layout": "stack", "title": "x", "blocks": [{k: v for k, v in b.items() if k not in ("caption", "width", "ratio", "takeaway")} | {"title": ""} | ({"mark_scale": 1.45} if b.get("marks") else {})]} for b in blocks]
    got = engine.preview({"kind": "deck", "meta": {"title": "x", "lang": lang}, "style": {"pack": "huawei-review", "bg_tone": "white", "density": "dense"}, "slides": slides}, width=1920, base_dir=base_dir)
    out = []
    for n, b in enumerate(blocks):
        x, y, w, h = got["report"]["boxes"][n][0]["box"]
        im = Image.open(io.BytesIO(got["images"][n])).convert("RGB").crop((int(x), int(y), int(x + w), int(y + h)))
        edge = ImageChops.difference(im, Image.new("RGB", im.size, im.getpixel((1, 1)) if not b.get("marks") else (255, 255, 255))).convert("L").point(lambda v: 255 if v > 12 else 0).getbbox()
        if edge:                          # a drawing keeps the width of the text; a marked picture loses the empty paper on both sides too
            im = im.crop((max(0, edge[0] - 10) if b.get("marks") else 0, max(0, edge[1] - 10), min(im.width, edge[2] + 10) if b.get("marks") else im.width, min(im.height, edge[3] + 10)))
        out.append(im)
    return out


def drawn(spec: dict, base_dir=None) -> dict:
    """Diagrams and marked pictures of a document as pictures at print size: a page of paper has no canvas, the drawing is the deck engine's own."""
    todo = [(i, b) for i, b in enumerate(spec.get("body") or []) if b.get("type") == "diagram" or b.get("type") == "image" and b.get("marks")]
    if not todo:
        return spec
    import base64
    import io
    body = list(spec["body"])
    for (i, b), im in zip(todo, _pictures([b for _, b in todo], (spec.get("meta") or {}).get("lang", "zh"), base_dir)):
        out = io.BytesIO()
        im.save(out, "PNG")
        body[i] = {"type": "image", "src": "data:image/png;base64," + base64.b64encode(out.getvalue()).decode(), "licence": "own", "caption": b.get("caption") or b.get("title") or "", "width": 1.0, "ratio": round(im.height / im.width, 4)}
    return {**spec, "body": body}


def render(spec, formats=("html", "pdf", "docx", "png"), out_dir=None, base_dir=None, strict=False):
    from . import pdfread
    spec = drawn(spec, base_dir)
    html, info = build_html(spec, base_dir)
    pack = info["pack"]
    files = {}
    fig_png = {}
    with BR.session(scale=2) as page:
        page.set_viewport_size({"width": 1000, "height": 1400})
        BR.load(page, html)
        pdf = page.pdf(prefer_css_page_size=True, print_background=True)
        flow = short_chapters(spec, info, pdf)
        if flow:
            spec = {**spec, "style": {**(spec.get("style") or {}), "chapter_break": False}}
            html, info = build_html(spec, base_dir)
            pack = info["pack"]
            BR.load(page, html)
            pdf = page.pdf(prefer_css_page_size=True, print_background=True)
        toc_pages = {}
        if pack.get("toc") and info["heads"]:
            for h, pno in head_pages(spec, info, pdf):
                toc_pages[h["k"]] = f"{pno + 1:02d}" if "{nn}" in pack["footer"]["format"] else str(pno + 1)
            budget_check("doc second pass")
            html, info = build_html(spec, base_dir, toc_pages)
            BR.load(page, html)
            pdf = page.pdf(prefer_css_page_size=True, print_background=True)
        used_fonts = BR.platform_fonts(page, ROLE_SEL)
        wide = measure_width(page, info["col_px"])
        if "docx" in formats:
            budget_check("doc figures")
            for f in info["figures"]:
                el = page.locator(f'[data-fig="{f["i"]}"]')
                fig_png[f["i"]] = el.screenshot(type="png")
            if pack.get("cover") == "report":
                fig_png["cover"] = page.locator('[data-fig="cover"]').screenshot(type="png")
    report = review_doc(spec, info, pdf, used_fonts, wide)
    if flow:
        report["chapter_break"] = flow
    report["page_text"] = pdf_page_text(pdf, pack["footer"]["format"], info["heads"] + info["captions"],
                                        toc_pages if pack.get("toc") else None,
                                        "目录" if spec.get("meta", {}).get("lang", "zh") == "zh" else "Contents",
                                        info["tick_runs"])
    if "html" in formats:
        files["doc.html"] = html.encode("utf-8")
    if "pdf" in formats:
        files["doc.pdf"] = pdf
    if "png" in formats:
        pngs = []
        with pdfread.open_pdf(pdf) as d:
            for pno in range(min(len(d), 12)):
                b = pdfread.render_png(d[pno], dpi=110)
                pngs.append(b)
                files[f"pages/{pno + 1:02d}.png"] = b
        from .engine import contact_sheet
        files["contact.png"] = contact_sheet(pngs, cols=4, w=360)
    if "docx" in formats:
        from . import docx_out
        budget_check("docx")
        data, notes = docx_out.build(spec, pack, info, fig_png, toc_pages if pack.get("toc") else None)
        files["doc.docx"] = data
        report["docx_notes"] = notes
        report["docx_check"] = docx_out.check(data, pack, notes)
        for c in report["docx_check"]:
            if not c["ok"]:
                report["issues"].append({"rule": "docx_style", "severity": "fail", "msg": c["msg"]})
        report["fails"] = sum(1 for x in report["issues"] if x["severity"] == "fail")
        report["ok"] = report["fails"] == 0
        report["score"] = max(0, 100 - 25 * report["fails"] - 6 * report["warns"])
    files["report.json"] = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    if strict and not report["ok"]:
        from .engine import QualityError
        raise QualityError(report)
    if out_dir:
        for name, data in files.items():
            p = Path(out_dir) / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
    return {"report": report, "files": files}


ROLE_SEL = {"title": ".title", "subtitle": ".subtitle", "h1": ".h1", "h2": ".h2 .bt, h3.h2", "h3": ".h3", "h4": ".h4",
            "body": "p.body", "caption": ".caption", "table": ".tbl td", "issuer": ".issuer"}


# a page under this share of its text area, that is not the last page of the doc, reads as blank;
# when most chapters end on such a page the pack's break before each chapter is dropped
THIN_PAGE = 0.35
CHAPTER_FILL = 0.5


def head_pages(spec, info, pdf) -> list[tuple[dict, int]]:
    """(heading, page index) for each level 1-2 heading found in the PDF, after the contents page."""
    from . import pdfread
    with pdfread.open_pdf(pdf) as d:
        flat = [re.sub(r"\s+", "", t) for t in pdfread.texts(d)]
    toc_word = "目录" if spec.get("meta", {}).get("lang", "zh") == "zh" else "Contents"
    start = next((p + 1 for p, t in enumerate(flat) if toc_word in t), 0) if info["pack"].get("toc") else 0
    out = []
    for h in info["heads"]:
        needle = re.sub(r"\s+", "", h["label"] + h["text"])
        for pno in range(start, len(flat)):
            if needle in flat[pno]:
                out.append((h, pno))
                start = pno
                break
    return out


def _text_area_pt(pack) -> tuple[float, float]:
    top, _, bottom, _ = pack["page"]["margin_mm"]
    return top / 25.4 * 72, bottom / 25.4 * 72


def page_fills(pack, pdf) -> list[float]:
    from . import pdfread
    top, bottom = _text_area_pt(pack)
    with pdfread.open_pdf(pdf) as d:
        return [pdfread.page_fill(d[i], top, bottom) for i in range(len(d))]


def short_chapters(spec, info, pdf) -> str | None:
    """The pack starts each chapter on a new page (an annual report does). When the chapters are short,
    that leaves most pages a third full, so the doc flows instead. Measured: the last page of each
    chapter (the page before the next one starts, and the last page for the last chapter). A spec that
    sets style.chapter_break keeps its choice."""
    pack = info["pack"]
    if not pack["styles"]["h1"].get("page_break_before") or "chapter_break" in (spec.get("style") or {}):
        return None
    starts = sorted({p for h, p in head_pages(spec, info, pdf) if h.get("lv", 1) == 1})
    if len(starts) < 3:
        return None
    fills = page_fills(pack, pdf)
    ends = [p - 1 for p in starts[1:]] + [len(fills) - 1]
    short = [p for p in ends if fills[p] < CHAPTER_FILL]
    if len(short) * 2 <= len(ends):
        return None
    return (f"off: {len(short)} of {len(ends)} chapters ended on a page under {CHAPTER_FILL:.0%} full "
            f"({', '.join(f'{fills[p]:.0%}' for p in ends)}); chapters now follow on")


def thin_pages(spec, info, pdf, fills) -> list[int]:
    """Pages that read as blank: under THIN_PAGE full, not the cover, the contents or the last page,
    and not the end of a chapter the pack breaks after."""
    pack = info["pack"]
    skip = {len(fills) - 1}
    if pack.get("cover") == "report":
        skip.add(0)
    found = head_pages(spec, info, pdf) if info["heads"] else []
    if pack.get("toc") and found:
        skip.add(min(p for _, p in found) - 1)
    if pack["styles"]["h1"].get("page_break_before"):
        skip |= {p - 1 for h, p in found if h.get("lv", 1) == 1}
    return [i for i, f in enumerate(fills) if i not in skip and f < THIN_PAGE]


# Every element laid out at the text block's width: one wider than the block, or whose content is
# wider than its own box, makes Chrome shrink the whole PDF to fit it (a 10pt body came out at
# 6.7pt) and what still does not fit is cut off.
WIDTH_JS = """(W) => {
  const out = [], seen = new Set();
  const blockOf = el => {
    const own = el.closest('[data-b]');
    if (own) return +own.dataset.b;
    let top = el;
    while (top.parentElement && top.parentElement !== document.body) top = top.parentElement;
    for (let s = top; s; s = s.previousElementSibling) if (s.dataset && s.dataset.b !== undefined) return +s.dataset.b;
    return null;
  };
  for (const el of document.body.querySelectorAll('*')) {
    if (el.closest('svg') || el.closest('.cover-report')) continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.position === 'absolute' || cs.position === 'fixed') continue;
    const r = el.getBoundingClientRect();
    if (!r.width) continue;
    const bleedL = Math.max(0, -parseFloat(cs.marginLeft) || 0), bleedR = Math.max(0, -parseFloat(cs.marginRight) || 0);
    let dx = Math.max(r.right - W - bleedR, -r.left - bleedL);
    if (cs.display !== 'inline' && cs.overflowX === 'visible' && el.clientWidth) dx = Math.max(dx, el.scrollWidth - el.clientWidth);
    dx = Math.round(dx);
    if (dx <= 2) continue;
    const b = blockOf(el), key = b === null ? 'page' : b;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({b, dx, text: el.textContent.trim().replace(/\\s+/g, ' ').slice(0, 40)});
  }
  return out;
}"""


def measure_width(page, col_px) -> list[dict]:
    """Lay the doc out at the text block's width and list what is wider (see WIDTH_JS)."""
    vp = page.viewport_size
    page.set_viewport_size({"width": int(round(col_px)), "height": vp["height"]})
    try:
        return page.evaluate(WIDTH_JS, col_px)
    finally:
        page.set_viewport_size(vp)


def overflow_issues(wide, body) -> list[dict]:
    """Governance lines for measure_width's findings: each is a fail (shrunk or cut-off PDF)."""
    out = []
    for w in wide or []:
        b = w.get("b")
        where = f"body[{b}] ({body[b].get('type')})" if b is not None and 0 <= b < len(body) else "title or cover"
        out.append({"rule": "overflow", "severity": "fail",
                    "msg": f"{where} is {w['dx']}px wider than the text block: Chrome shrinks every PDF page to fit it "
                           f"(type below the pack's sizes) or cuts it off: \"{w.get('text', '')}\""})
    return out


def review_doc(spec, info, pdf, used_fonts=None, wide=None) -> dict:
    from . import pdfread
    issues = []
    body = spec.get("body", [])
    last = 0
    num = Numberer(info["pack"].get("numbering", []))
    for j, b in enumerate(body):
        t = b.get("type")
        if t == "heading":
            lv = b.get("level", 1)
            if lv > last + 1:
                issues.append({"rule": "heading_skip", "severity": "warn", "msg": f"body[{j}]: heading level {lv} follows level {last}"})
            last = lv
            lab = num.next(lv) if b.get("number", True) else ""
            typed = typed_number(b.get("text", "")) if lab.strip() else None
            if typed:
                issues.append({"rule": "double_number", "severity": "fail",
                               "msg": f"body[{j}]: heading text starts with its own number '{typed}' and the pack numbers it too, so it prints '{lab.strip()} {plain(str(b.get('text', ''))).strip()}'"})
        fig = next((f for f in info.get("figures", []) if f["i"] == j), None)
        if fig and fig.get("scale", 1.0) < 1.0:
            issues.append({"rule": "figure_height", "severity": "warn",
                           "msg": f"body[{j}]: {t} is taller than a page holds with its caption; drawn at {fig['scale']:.0%} width (lower 'ratio')"})
        if t in ("image", "chart", "table") and not b.get("caption") and not b.get("plain"):
            issues.append({"rule": "caption", "severity": "warn", "msg": f"body[{j}]: {t} has no caption"})
        if t in ("chart", "table", "kpis") and not (b.get("source") or spec.get("meta", {}).get("source")):
            issues.append({"rule": "source", "severity": "warn", "msg": f"body[{j}]: numbers without a source (add 'source' or meta.source)"})
    text = re.sub(r"data:[\w/+.-]+;base64,[\w+/=]*", "", json.dumps(spec, ensure_ascii=False))       # the letters of a picture are not words: "/XXX/" stands in many
    for w in BANNED:
        if w.lower() in text.lower():
            issues.append({"rule": "banned_word", "severity": "warn", "msg": f"marketing word '{w}'"})
    issues += overflow_issues(wide, body)
    if re.search(r"\b(TODO|TBD|XXX)\b|【待补】", text):
        issues.append({"rule": "placeholder", "severity": "fail", "msg": "placeholder text left in"})
    for i in sorted(dead_breaks(spec, info["pack"])):
        issues.append({"rule": "page_break", "severity": "warn", "msg": f"body[{i}]: page break dropped, it could only make an empty page"})
    with pdfread.open_pdf(pdf) as d:
        fonts, n_pages = pdfread.fonts(d), len(d)
        drawn = [(pdfread.count_objects(p, "image"), pdfread.count_objects(p, "path")) for p in d]
        blank = blank_pages(pdfread.texts(d), drawn)
    fills = page_fills(info["pack"], pdf)
    blank = [n for n in blank if fills[n - 1] < 0.02]     # anything drawn in the text area is content
    for n in blank:
        issues.append({"rule": "blank_page", "severity": "fail", "msg": f"page {n} is empty (only running header, footer or page number)"})
    for pno in thin_pages(spec, info, pdf, fills):
        if pno + 1 in blank:
            continue
        issues.append({"rule": "thin_page", "severity": "warn",
                       "msg": f"page {pno + 1} is {fills[pno]:.0%} full and the next page goes on with the text; "
                              f"a table or figure that did not fit moved down: shorten it, split it, or move text up"})
    styles = info["pack"]["styles"]
    seen = set()
    for role, used in (used_fonts or {}).items():
        want = styles.get(role, {}).get("css", [])
        if not want or not used:
            continue
        names = [w.replace(" ", "").lower() for w in want]
        got = [u.replace(" ", "").lower() for u in used]
        latin_first = names[0] == str(styles[role].get("latin", "")).replace(" ", "").lower()
        if latin_first and all(g in names for g in got):
            continue   # a Latin face first, Chinese drawn in the stack's East Asian face: the design, not a fallback
        if names[0] not in got:
            key = (want[0], used[0])
            if key in seen:
                continue
            seen.add(key)
            issues.append({"rule": "font_fallback", "severity": "warn",
                           "msg": f"{role}: first-choice font '{want[0]}' is not installed here, drawn with '{used[0]}' (the DOCX still names '{styles[role].get('ea')}')"})
    fails = sum(1 for x in issues if x["severity"] == "fail")
    warns = sum(1 for x in issues if x["severity"] == "warn")
    return {"ok": fails == 0, "score": max(0, 100 - 25 * fails - 6 * warns), "fails": fails, "warns": warns,
            "pages": n_pages, "page_fill": fills, "pdf_fonts": fonts, "fonts_used": used_fonts or {}, "issues": issues, "style": {"pack": info["pack"]["name"]}}
