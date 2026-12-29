"""Any file can be the format, and its new content can come from the words typed, a link or the internet. All data is invented."""
import io
import json
import time

import docx
import openpyxl
import pytest
from PIL import Image, ImageDraw
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas

from battletest import odd_samples
from deck_engine.studio import any_sample as A
from deck_engine.studio import connectors, look_up, same, sheet_like, sheet_map
from deck_engine.studio.work import brief as B


def upright() -> bytes:
    o = io.BytesIO()
    c = canvas.Canvas(o, A4)
    for page in (1, 2):
        c.setFont("Helvetica", 8)
        c.drawString(72, 810, "Example Works, weekly note")
        c.drawCentredString(297, 30, f"{page}")
        if page == 1:
            c.setFont("Helvetica-Bold", 22)
            c.setFillColor(colors.HexColor("#1F4E79"))
            c.drawCentredString(297, 760, "Old pump report")
        c.setFillColor(colors.HexColor("#1F4E79"))
        c.setFont("Helvetica-Bold", 14)
        c.drawString(72, 710, f"{page}. Old heading {page}")
        c.setFillColor(colors.black)
        c.setFont("Helvetica", 11)
        c.drawString(72, 685, "The old pump ran for a long time and nobody wrote down when it was last opened for")
        c.drawString(72, 671, "cleaning.")
        c.drawString(72, 650, "\u2022 Old point one")
        c.drawString(72, 634, "\u2022 Old point two")
        xs, ys = [72, 200, 320, 520], [600, 580, 560, 540]
        c.setFillColor(colors.HexColor("#D9E2F3"))
        c.rect(72, 580, 448, 20, fill=1, stroke=0)
        c.setFillColor(colors.black)
        for x in xs:
            c.line(x, 540, x, 600)
        for y in ys:
            c.line(72, y, 520, y)
        for r, row in enumerate((("Part", "Count", "State"), ("Old valve", "3", "worn"), ("Old seal", "12", "fine"))):
            for x, t in zip(xs, row):
                c.setFont("Helvetica-Bold" if not r else "Helvetica", 10)
                c.drawString(x + 5, 586 - 20 * r, t)
        c.showPage()
    c.save()
    return o.getvalue()


def wide() -> bytes:
    o = io.BytesIO()
    c = canvas.Canvas(o, landscape((540, 960)))
    c.setFillColor(colors.HexColor("#003366"))
    c.rect(0, 470, 960, 70, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 30)
    c.drawString(40, 490, "Old plan for the old site")
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 16)
    c.drawString(40, 400, "Old first step is done")
    c.drawString(520, 400, "Old second step waits")
    c.showPage()
    c.save()
    return o.getvalue()


def test_an_upright_pdf_becomes_a_word_file_with_its_structure():
    name, blob, note = A.native("note.pdf", upright(), see=False)
    d = docx.Document(io.BytesIO(blob))
    got = [(p.style.name, p.text) for p in d.paragraphs if p.text]
    assert name == "note.docx" and "PDF" in note
    assert ("Title", "Old pump report") in got and ("Heading 1", "1. Old heading 1") in got and ("Heading 1", "2. Old heading 2") in got
    assert any(t.endswith("opened for cleaning.") for _, t in got)                    # a wrapped line is one paragraph
    assert sum(s == "List Bullet" for s, _ in got) == 4 and not any("weekly note" in t for _, t in got)
    assert "weekly note" in d.sections[0].header.paragraphs[0].text and "PAGE" in d.sections[0].footer._element.xml
    t = d.tables[0]
    assert [c.text for c in t.rows[1].cells] == ["Old valve", "3", "worn"] and "D9E2F3" in t.rows[0].cells[0]._tc.xml


def test_the_table_of_a_pdf_becomes_a_workbook_when_that_is_wanted():
    name, blob, _ = A.native("note.pdf", upright(), "sheet", see=False)
    ws = openpyxl.load_workbook(io.BytesIO(blob)).worksheets[0]
    rows = [[c for c in r if c is not None] for r in ws.iter_rows(values_only=True)]
    assert name == "note.xlsx" and ["Part", "Count", "State"] in rows and ["Old seal", 12, "fine"] in rows


def test_a_wide_pdf_becomes_editable_slides():
    from deck_engine.studio import deck_like
    name, blob, _ = A.native("plan.pdf", wide(), see=False)
    s = deck_like.Sample(blob)
    words = " ".join(t for x in s.slots.values() for t in x.was if isinstance(t, str))
    assert name == "plan.pptx" and "Old plan for the old site" in words and "second step waits" in words
    assert abs(s.W / s.H - 960 / 540) < .02


@pytest.mark.parametrize("name,blob,ext,word", [
    ("list.csv", "Name,Amount\nOld A,1200\nOld B,15%\n".encode(), ".xlsx", "Old A"),
    ("note.md", "# Old title\n\n## Old part\n\nOld text here.\n\n- one\n- two\n\n| a | b |\n|---|---|\n| 1 | 2 |\n".encode(), ".docx", "Old part"),
    ("page.html", b"<html><body><h1>Old title</h1><h2>Old part</h2><p>Old text.</p><script>bad()</script></body></html>", ".docx", "Old part"),
    ("plain.txt", "旧标题\n一、旧的一节\n旧的正文在这里，写得长一点才算正文。\n".encode("gb18030"), ".docx", "旧的一节")])
def test_text_files_become_native_files(name, blob, ext, word):
    n, b, note = A.native(name, blob, see=False)
    assert n.endswith(ext) and note
    kind = same.KIND[ext]
    if kind == "sheet":
        ws = openpyxl.load_workbook(io.BytesIO(b)).worksheets[0]
        assert word in [c.value for r in ws for c in r] and ws["B2"].value == 1200 and ws["B3"].number_format == "0%"
    else:
        d = docx.Document(io.BytesIO(b))
        assert any(word in p.text and p.style.name.startswith("Heading") for p in d.paragraphs) and "bad()" not in " ".join(p.text for p in d.paragraphs)


def picture(size=(900, 1200)) -> bytes:
    im = Image.new("RGB", size, "white")
    ImageDraw.Draw(im).text((60, 60), "OLD FORM", fill="black")
    o = io.BytesIO()
    im.save(o, "PNG")
    return o.getvalue()


def test_a_screenshot_is_read_by_the_vision_model():
    def see(prompt, pics, n=0):
        if "Which kind" in prompt:
            return '{"is": "table"}'
        return json.dumps({"sheets": [{"name": "旧表", "rows": [["旧标题", ""], ["项目", "数量"], ["旧件", "3"]], "head": 1, "merges": [[0, 0, 0, 1], [0, 0, 9, 9]], "fills": [[1, 0, "#1F3864"], [1, 1, "javascript"]], "colors": [], "bold": [], "widths": [20, 10]}]})
    n, b, _ = A.native("shot.png", picture(), see=see)
    ws = openpyxl.load_workbook(io.BytesIO(b)).worksheets[0]
    assert n == "shot.xlsx" and ws["B3"].value == 3 and str(ws.merged_cells) == "A1:B1" and ws["A2"].fill.fgColor.rgb.endswith("1F3864")

    def page(prompt, pics, n=0):
        return '{"is": "page"}' if "Which kind" in prompt else json.dumps({"blocks": [{"b": "title", "text": "旧通知", "rel": 2, "align": "center", "color": "#C00000"}, {"b": "h", "level": 1, "text": "一、旧事"}, {"b": "p", "text": "旧的正文。"}, {"b": "table", "rows": [["姓名", "旧人"], ["部门", "旧部"]], "head": 0}, "junk", {"b": "p", "rel": "x"}]})
    n, b, _ = A.native("shot.png", picture(), see=page)
    d = docx.Document(io.BytesIO(b))
    assert n == "shot.docx" and d.paragraphs[0].style.name == "Title" and d.tables[0].cell(0, 1).text == "旧人"


def test_what_cannot_be_a_format_says_so():
    with pytest.raises(A.AnyError):
        A.native("x.pdf", b"%PDF-1.4 broken", see=False)
    with pytest.raises(A.AnyError, match="模型"):
        A.native("x.png", picture(), "sheet", see=False)
    assert A.kind_of("a.zip") is None and A.kind_of("a.wps") == "doc" and A.kind_of("a.pdf") == ""


def test_a_sample_from_any_file_is_kept_with_a_note(tmp_path):
    s = same.add_sample(tmp_path, "note.pdf", upright())
    assert s["kind"] == "doc" and s["file"] == "note.pdf" and "PDF" in s["note"]
    with pytest.raises(same.SameError):
        same.add_sample(tmp_path, "x.dwg", b"AC1032 something")


# ------------------------------------------------------------------ odd workbooks

def test_a_quotation_grows_and_its_formulas_follow():
    ws = openpyxl.load_workbook(io.BytesIO(odd_samples.ALL["quotation.xlsx"]())).worksheets[0]
    m = sheet_map.Map(ws)
    assert not m.simple() and len(m.lists) == 1 and m.lists[0]["b"] - m.lists[0]["a"] == 2


def test_a_plain_form_is_a_format_too():
    blob = odd_samples.ALL["form_only.xlsx"]()

    def ask(system, prompt, need):
        return {"cells": {"B2": {"v": "新人", "src": ["H1"]}, "D2": {"v": "新部门", "src": ["H1"]}, "B3": {"v": "投影仪", "src": ["H2"]}}, "lists": {}}
    r = sheet_like.write(blob, [("a.txt", "新人在新部门\n借投影仪")], "写一份申请", ask, "zh", facts=[{"id": "H1", "type": "info", "text": "新人在新部门", "when": "", "src": ["L1"]}, {"id": "H2", "type": "info", "text": "借投影仪", "when": "", "src": ["L2"]}])
    ws = openpyxl.load_workbook(io.BytesIO(r["xlsx"])).worksheets[0]
    words = " ".join(str(c.value) for q in ws for c in q if c.value)
    assert ws["B2"].value == "新人" and ws["A2"].value == "申请人" and "旧" not in words


# ------------------------------------------------------------------ which file is the format

def files(*names, looks=""):
    return [{"id": str(i), "name": n, "head": "x", "looks": looks} for i, n in enumerate(names)]


@pytest.mark.parametrize("text,names,looks,want,make", [
    ("照着这个 PDF 的格式，用周报的内容写一份", ("旧报告.pdf", "周报.docx"), "doc", None, None),
    ("照着这张图的样子做一份胶片", ("shot.png",), "deck", "0", "deck"),
    ("clone this into a new report about pumps", ("old.pdf",), "doc", "0", "doc"),
    ("照着这个做一份表格", ("旧表.csv", "资料.txt"), "", "0", "sheet"),
    ("把这些资料做成胶片", ("a.pdf", "b.png"), "doc", "", "deck")])
def test_the_format_file_is_found(tmp_path, text, names, looks, want, make):
    b = B.rules(text, files(*names, looks=looks), [], tmp_path)
    if want is None:                    # an Office file and a PDF: which one is the format is the model's reading, or the person's click
        assert b["way"] == "same"
    else:
        assert b["sample"] == want and b["make"] == make


# ------------------------------------------------------------------ links and the internet

HTML = "<html><head><title>Pump care &amp; repair</title></head><body><nav>menu</nav><h1>Pump care</h1><p>A pump seal lasts 8000 hours in clean water, says the invented maker of this test page.</p>" + "<p>Clean the pump filter every 30 days and write it down in the book of the pump house.</p>" * 5 + "</body></html>"
RSS = '<?xml version="1.0"?><rss><channel><item><title>Pump care</title><link>https://pumps.example.org/care</link><description>how long a pump seal lasts</description></item><item><title>Plain</title><link>http://plain.example.org/</link><description>pump seal care</description></item><item><title>Fund prices</title><link>https://fund.example.org/</link><description>money</description></item></channel></rss>'


def net(seen):
    def get(url, cap=0):
        seen.append(url)
        if "wikipedia.org" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        if "bing.com" in url:
            return url, "text/xml", RSS.encode()
        if "down" in url:
            raise connectors.ConnectorError("对方返回 404")
        return url, "text/html; charset=utf-8", HTML.encode()
    return get


def test_only_typed_words_are_searched_and_every_page_is_named(tmp_path):
    pid = same.new_project(tmp_path, "泵", "")["id"]
    f = tmp_path / "secret"
    f.write_text("机密客户 Falcon 的合同金额 880 万", "utf-8")
    same.add_file(tmp_path, pid, "合同.txt", f)
    seen: list = []
    r = look_up.gather(tmp_path, pid, "上网查 pump seal care, mail me at a@b.co or 6591234567", True, "en", None, get=net(seen))
    from urllib.parse import unquote
    sent = unquote(" ".join(seen))
    assert "Falcon" not in sent and "880" not in sent and "a@b.co" not in sent and "6591234567" not in sent and "pump seal care" in sent
    assert [p["url"] for p in r["pages"]] == ["https://pumps.example.org/care"] and not any(u.startswith("http://") or "fund" in u for u in seen)
    v = same.view(tmp_path, pid)
    page = next(x for x in v["files"] if x.get("url"))
    assert page["url"] == "https://pumps.example.org/care" and page["at"]
    text = (tmp_path / "same" / "projects" / pid / "files" / f"{page['id']}.txt").read_text("utf-8")
    assert "8000 hours" in text and "menu" not in text and "https://pumps.example.org/care" in text


def test_a_link_is_read_and_a_dead_one_is_reported(tmp_path):
    pid = same.new_project(tmp_path, "泵", "")["id"]
    seen: list = []
    r = look_up.gather(tmp_path, pid, "照着这个写，内容看 https://pumps.example.org/care。还有 https://down.example.org/x", False, "zh", None, get=net(seen))
    assert len(r["pages"]) == 1 and len(r["failed"]) == 1 and "404" in r["failed"][0] and not any("bing" in u for u in seen)


def test_search_falls_back_past_bing_and_wikipedia(monkeypatch):
    ddg = ('<html><body>'
           '<a class="result__a" href="https://pumps.example.org/care">Pump seal care hours</a>'
           '<a class="result__snippet" href="https://pumps.example.org/care">A pump seal lasts 8000 hours in clean water</a>'
           '</body></html>')

    def get(url, cap=0):
        if "bing.com" in url:
            raise connectors.ConnectorError("bing down")
        if "list=search" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        if "duckduckgo" in url:
            return url, "text/html", ddg.encode()
        if "opensearch" in url:
            return url, "application/json", b'["q", [], [], []]'
        if "wikidata" in url:
            return url, "application/json", b'{"search": []}'
        raise connectors.ConnectorError(url[:80])

    monkeypatch.setattr(look_up.connectors, "fetch_public", get)
    got = look_up.search("pump seal care", get=look_up.connectors.fetch_public)
    assert got and got[0]["url"] == "https://pumps.example.org/care"


def test_explicit_search_uses_every_source(monkeypatch):
    seen: list = []

    def get(url, cap=0):
        seen.append(url)
        if "bing.com" in url:
            return url, "text/xml", RSS.encode()
        if "wikipedia" in url or "wikidata" in url or "duckduckgo" in url:
            return url, "application/json", b'{"query": {"search": []}, "search": [], "RelatedTopics": []}'
        raise connectors.ConnectorError(url[:80])

    monkeypatch.setattr(look_up.connectors, "fetch_public", get)
    look_up.search("ISO 9001", get=look_up.connectors.fetch_public)
    joined = " ".join(seen)
    assert "bing.com" in joined and "wikipedia.org" in joined
    assert "duckduckgo" in joined and "wikidata.org" in joined
    assert "openalex.org" in joined and "crossref.org" in joined
    assert "gdeltproject.org" in joined
    assert "news.google.com" not in joined


def test_wikidata_http_urls_are_https(monkeypatch):
    body = json.dumps({"search": [{
        "label": "ISO 9000", "concepturi": "http://www.wikidata.org/entity/Q10668",
        "description": "quality management family that includes ISO 9001",
    }]})

    def get(url, cap=0):
        if "bing.com" in url:
            raise connectors.ConnectorError("bing down")
        if "list=search" in url or "opensearch" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        if "wikidata" in url:
            return url, "application/json", body.encode()
        if "duckduckgo" in url:
            return url, "text/html", b"Unfortunately, bots use DuckDuckGo too"
        raise connectors.ConnectorError(url[:80])

    monkeypatch.setattr(look_up.connectors, "fetch_public", get)
    hits, warn = look_up.search("ISO 9001", get=look_up.connectors.fetch_public, report=True)
    assert hits and hits[0]["url"].startswith("https://www.wikidata.org/")
    assert warn  # engines blocked; only wiki-family remains


def test_wiki_only_after_junk_and_block_is_reported(monkeypatch):
    wiki = json.dumps({"query": {"search": [
        {"title": "ISO 9000 family", "snippet": "ISO 9001 quality management systems"}]}})

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", RSS.encode()
        if "wikipedia.org" in url:
            return url, "application/json", wiki.encode()
        if "duckduckgo" in url:
            return url, "text/html", b"Unfortunately, bots use DuckDuckGo too"
        if "wikidata" in url:
            return url, "application/json", b'{"search": []}'
        raise connectors.ConnectorError(url[:80])

    monkeypatch.setattr(look_up.connectors, "fetch_public", get)
    hits, warn = look_up.search("ISO 9001", get=look_up.connectors.fetch_public, report=True, lang="zh")
    assert hits and all("wikipedia.org" in x["url"] or "wikidata.org" in x["url"] for x in hits)
    assert warn and "维基百科" in warn
    _, en = look_up.search("ISO 9001", get=look_up.connectors.fetch_public, report=True, lang="en")
    assert en and "Wikipedia" in en and "维基百科" not in en


def test_other_iso_titles_are_not_about_iso_9001():
    assert look_up._off_code("ISO 13485", "ISO 9001")
    assert look_up._off_code("ISO 22000", "ISO 9001")
    assert not look_up._off_code("ISO 9001", "ISO 9001")
    assert not look_up._off_code("ISO 9000 family", "ISO 9001")


def test_queries_are_the_topic_not_the_wrapper():
    assert look_up.queries("Search the web for ISO 9001 and make a short deck") == ["ISO 9001"]
    assert look_up.queries("上网查 ISO 9001，做一份短PPT") == ["ISO 9001"]


def test_queries_use_model_in_english_and_chinese():
    def ask(system, prompt, need):
        assert need == "queries"
        assert "ISO 9001" in prompt
        return {"queries": ["ISO 9001", "ISO 9001 质量管理体系"]}

    assert look_up.queries("Search the web for ISO 9001 and make a short deck", ask) == [
        "ISO 9001", "ISO 9001 质量管理体系"]


def test_ddg_instant_answers_are_not_sources(monkeypatch):
    wiki = json.dumps({"query": {"search": [
        {"title": "ISO 9000 family", "snippet": "ISO 9001 quality management systems"}]}})
    instant = json.dumps({
        "Heading": "ISO 9000", "AbstractURL": "https://en.wikipedia.org/wiki/ISO_9000",
        "AbstractText": "ISO 9001 quality management",
        "RelatedTopics": [
            {"FirstURL": "https://duckduckgo.com/ISO_9001", "Text": "ISO 9001"},
            {"FirstURL": "https://duckduckgo.com/?q=Cython", "Text": "Cython programming"},
        ],
    })

    def get(url, cap=0):
        if "bing.com" in url:
            raise connectors.ConnectorError("bing down")
        if "list=search" in url or "opensearch" in url:
            return url, "application/json", wiki.encode() if "list=search" in url else b'["q", [], [], []]'
        if "api.duckduckgo.com" in url:
            return url, "application/json", instant.encode()
        if "duckduckgo" in url:
            return url, "text/html", b"Unfortunately, bots use DuckDuckGo too"
        if "wikidata" in url:
            return url, "application/json", b'{"search": []}'
        raise connectors.ConnectorError(url[:80])

    monkeypatch.setattr(look_up.connectors, "fetch_public", get)
    hits, warn = look_up.search("ISO 9001", get=look_up.connectors.fetch_public, report=True, lang="en")
    assert hits and all("duckduckgo.com" not in x["url"] for x in hits)
    assert all("wikipedia.org" in x["url"] or "wikidata.org" in x["url"] for x in hits)
    assert warn and "Wikipedia" in warn


def test_off_topic_hits_are_not_saved(tmp_path):
    iso_html = ("<html><title>ISO 9001</title><body>" +
                ("ISO 9001 quality management systems standard. " * 16) + "</body></html>")
    junk_html = ("<html><title>Cochin Shipyard</title><body>" +
                 ("Cochin Shipyard ATR 42 Kollam port. " * 16) + "</body></html>")
    rss = ('<?xml version="1.0"?><rss><channel>'
           '<item><title>ISO 9001 quality</title><link>https://iso.example.org/9001</link>'
           '<description>ISO 9001 quality management systems</description></item>'
           '<item><title>Cochin Shipyard</title><link>https://cochin.example.org/atr</link>'
           '<description>ATR 42 Kollam shipyard</description></item>'
           '</channel></rss>')

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", rss.encode()
        if "iso.example.org" in url:
            return url, "text/html; charset=utf-8", iso_html.encode()
        if "cochin.example.org" in url:
            return url, "text/html; charset=utf-8", junk_html.encode()
        if "wikipedia.org" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        raise connectors.ConnectorError(url[:80])

    pid = same.new_project(tmp_path, "iso", "")["id"]
    r = look_up.gather(tmp_path, pid, "Search the web for ISO 9001 and make a short deck",
                       True, "en", None, get=get)
    assert r["queries"] == ["ISO 9001"]
    assert [p["url"] for p in r["pages"]] == ["https://iso.example.org/9001"]


def test_rank_keeps_model_picks():
    rows = [
        {"title": "Pump seal replacement kit", "url": "https://a.example.org/a", "about": "pump seal care kit"},
        {"title": "Pump seal care hours", "url": "https://pumps.example.org/care", "about": "pump seal lasts 8000 hours"},
    ]

    got = look_up._rank(rows, "pump seal care")
    assert got[0]["url"] == "https://pumps.example.org/care"


def test_injected_get_does_not_call_ddg():
    seen: list = []
    look_up.search("pump seal care", get=net(seen))
    assert any("bing.com" in u for u in seen)
    assert not any("duckduckgo" in u for u in seen)


def test_bing_rss_sets_language_market():
    en = look_up._bing_url("ISO 9001")
    zh = look_up._bing_url("马来西亚电动车补贴")
    assert "mkt=en-US" in en and "setlang=en" in en and "%22ISO" in en
    assert "mkt=zh-CN" in zh and "setlang=zh-Hans" in zh
    assert "bing.com/search" in en and "format=rss" in en


def test_dsh_web_search_plugin_is_detected():
    overlay = "- name: '@deepseek-ai/dsh-web-search-deepseek'\n  config:\n    apiKeyEnv: DEEPSEEK_API_KEY\n"
    assert look_up.dsh_web_registered(overlay)
    assert not look_up.dsh_web_registered("- id: mcp-deck-engine\n")
    assert not look_up.dsh_web_registered("")


def test_deepseek_native_search_blocks_are_hits():
    body = {"content": [{"type": "web_search_tool_result", "content": [
        {"type": "web_search_result", "url": "https://www.iso.org/iso-9001-quality-management.html",
         "title": "ISO 9001 Quality management", "snippet": "ISO 9001 quality management systems"},
        {"type": "web_search_result", "url": "https://duckduckgo.com/ISO_9001", "title": "ddg"},
    ]}]}
    got = look_up.backed_hits("ISO 9001", native=lambda q: body)
    assert [x["url"] for x in got] == ["https://www.iso.org/iso-9001-quality-management.html"]


def test_gemini_grounding_chunks_are_hits():
    body = {"candidates": [{"groundingMetadata": {"groundingChunks": [
        {"web": {"uri": "https://www.iso.org/standard/62085.html", "title": "ISO 9001"}}]}}]}
    got = look_up.backed_hits("ISO 9001", native=lambda q: body)
    assert got and got[0]["url"] == "https://www.iso.org/standard/62085.html"


def test_wiki_official_refs_become_non_wiki_hits(monkeypatch):
    look_up._CACHE.clear()
    wiki = json.dumps({"query": {"search": [
        {"title": "ISO 9001", "snippet": "ISO 9001 quality management systems"}]}})
    parse = json.dumps({"parse": {"title": "ISO 9000 family", "externallinks": [
        "https://www.iso.org/iso-9001-quality-management.html",
        "https://doi.org/10.1108/09544780210439734"]}})
    entity = json.dumps({"entities": {"Q1060682": {"claims": {
        "P856": [{"mainsnak": {"datavalue": {"value": "https://www.iso.org/standard/62085.html"}}}]}}}})
    wd = json.dumps({"search": [{"label": "ISO 9001", "concepturi": "http://www.wikidata.org/entity/Q1060682",
                                 "description": "international standard ISO 9001"}]})

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", b'<?xml version="1.0"?><rss><channel></channel></rss>'
        if "list=search" in url:
            return url, "application/json", wiki.encode()
        if "action=parse" in url:
            return url, "application/json", parse.encode()
        if "wbgetentities" in url:
            return url, "application/json", entity.encode()
        if "wbsearchentities" in url:
            return url, "application/json", wd.encode()
        if "duckduckgo" in url:
            return url, "text/html", b"Unfortunately, bots use DuckDuckGo too"
        if "opensearch" in url:
            return url, "application/json", b'["q", [], [], []]'
        raise connectors.ConnectorError(url[:80])

    monkeypatch.setattr(look_up.connectors, "fetch_public", get)
    hits = look_up.search("ISO 9001", get=look_up.connectors.fetch_public)
    urls = [x["url"] for x in hits]
    assert "https://www.iso.org/iso-9001-quality-management.html" in urls
    assert "https://www.iso.org/standard/62085.html" in urls
    assert not any("doi.org" in u for u in urls)


def test_model_proposed_official_sites_are_kept(monkeypatch):
    look_up._CACHE.clear()

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", b'<?xml version="1.0"?><rss><channel></channel></rss>'
        if "wikipedia" in url or "wikidata" in url or "duckduckgo" in url:
            return url, "application/json", b'{"query": {"search": []}, "search": [], "RelatedTopics": []}'
        raise connectors.ConnectorError(url[:80])

    def ask(system, prompt, need):
        assert need == "urls"
        return {"urls": ["https://www.iso.org/iso-9001-quality-management.html",
                         "https://en.wikipedia.org/wiki/ISO_9001"]}

    monkeypatch.setattr(look_up.connectors, "fetch_public", get)
    hits = look_up.search("ISO 9001", get=look_up.connectors.fetch_public, ask=ask)
    urls = [x["url"] for x in hits]
    assert "https://www.iso.org/iso-9001-quality-management.html" in urls
    assert not any("wikipedia.org" in u and "iso.org" not in u for u in urls if "iso.org" in (u or ""))


def test_429_is_retried_and_does_not_fail_the_search(monkeypatch):
    look_up._CACHE.clear()
    n = {"wiki": 0}
    wiki = json.dumps({"query": {"search": [
        {"title": "ISO 9001", "snippet": "ISO 9001 quality management systems"}]}})
    waits = []

    def get(url, cap=0):
        if "list=search" in url:
            n["wiki"] += 1
            if n["wiki"] < 3:
                raise connectors.ConnectorError("对方返回 429")
            return url, "application/json", wiki.encode()
        if "bing.com" in url:
            raise connectors.ConnectorError("对方返回 429")
        if "duckduckgo" in url:
            return url, "text/html", b"Unfortunately, bots use DuckDuckGo too"
        if "wikidata" in url or "opensearch" in url or "action=parse" in url:
            raise connectors.ConnectorError("对方返回 429")
        raise connectors.ConnectorError(url[:80])

    monkeypatch.setattr(look_up, "_wait", lambda s: waits.append(s))
    monkeypatch.setattr(look_up.connectors, "fetch_public", get)
    hits, warn = look_up.search("ISO 9001", get=look_up.connectors.fetch_public, report=True, lang="en")
    assert waits and n["wiki"] == 3
    assert hits and any("wikipedia.org" in x["url"] for x in hits)
    assert warn  # bing 429 / ddg challenge, wiki-only


def test_hostname_title_official_page_is_saved(tmp_path):
    """A wiki external ref titled only as the host (ico.org) is kept when the page is about the query."""
    ico = ("<html><title>ICO</title><body>" +
           ("Coffee prices in Brazil reported by the International Coffee Organization. " * 16) +
           "</body></html>")
    wiki_html = ("<html><title>Economics of coffee</title><body>" +
                 ("Coffee prices in Brazil. " * 16) + "</body></html>")
    rss = ('<?xml version="1.0"?><rss><channel>'
           '<item><title>Economics of coffee</title><link>https://en.wikipedia.org/wiki/Economics_of_coffee</link>'
           '<description>Coffee prices in Brazil</description></item>'
           '<item><title>www.ico.org</title><link>https://www.ico.org/prices/p.htm</link>'
           '<description>Coffee prices in Brazil official series</description></item>'
           '</channel></rss>')

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", rss.encode()
        if "ico.org" in url:
            return url, "text/html; charset=utf-8", ico.encode()
        if "wikipedia.org/wiki" in url:
            return url, "text/html; charset=utf-8", wiki_html.encode()
        if "wikipedia.org" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        raise connectors.ConnectorError(url[:80])

    pid = same.new_project(tmp_path, "coffee", "")["id"]
    r = look_up.gather(tmp_path, pid, "Search the web for coffee prices in Brazil and make a report",
                       True, "en", None, get=get)
    urls = [p["url"] for p in r["pages"]]
    assert "https://www.ico.org/prices/p.htm" in urls


def test_fits_needs_topic_words_beyond_the_entity():
    q = "马来西亚电动车补贴"
    assert look_up.fits("马来西亚旅游攻略 十一日全国游 国家概况", q) is False
    assert look_up.fits("马来西亚车辆号牌 电动车牌规格颜色", q) is False
    assert look_up.fits("马来西亚政府 电动车 补贴 申请条件与额度", q) is True
    assert look_up.fits("马来西亚电动车补贴政策 申请条件 与额度", q) is True
    q2 = "offshore wind projects in Vietnam"
    assert look_up.fits("Classroom acronyms and offshore homework", q2) is False
    assert look_up.fits("Vietnam offshore wind projects under construction", q2) is True
    q3 = "urban beekeeping rules in Singapore"
    sg = "Urban beekeeping rules in Singapore require a licence."
    tr = "Urban beekeeping rules and challenges in Turkey."
    assert look_up.fits(sg, q3) is True
    assert look_up.fits(tr, q3) is False
    q4 = "remote work productivity research"
    pew = "Remote work productivity research from Pew."
    lib = "Graduate Remote Research Services at the library."
    assert look_up.fits(pew, q4) is True
    assert look_up.fits(lib, q4) is False
    assert look_up.fits("电动车补贴政策研究 中央财政申请条件", "电动车补贴政策研究")
    vn = "越南 咖啡 出口 价格"
    assert look_up.fits("越南 咖啡的历史 起源与传播 饮用习俗", vn) is False
    hist = ("咖啡的历史。越南是产区。" + ("种植与烘焙说明。" * 80) +
            "出口贸易增加。" + ("其他说明文字。" * 80) + "价格随产量波动。")
    assert look_up.fits(hist, vn) is False
    assert look_up.fits("越南咖啡出口价格 罗布斯塔 与产量", vn) is True
    assert look_up.fits("新加坡 组屋申请条件 收入顶限", "新加坡组屋申请条件")
    cbam = "欧盟 碳边境调节机制 对中国出口的影响"
    assert look_up.fits("碳边境调节机制对中国出口竞争力的影响 欧盟 CBAM", cbam)
    assert look_up.fits("欧盟旅游攻略 二十七日行程", cbam) is False


def test_wiki_official_about_does_not_contain_the_query(monkeypatch):
    look_up._CACHE.clear()
    wiki = json.dumps({"query": {"search": [
        {"title": "马来西亚", "snippet": "东南亚国家"}]}})
    parse = json.dumps({"parse": {"externallinks": [
        "https://www.malaysia.travel/guide", "https://www.iso.org/iso-9001-quality-management.html"]}})

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", b'<?xml version="1.0"?><rss><channel></channel></rss>'
        if "list=search" in url:
            return url, "application/json", wiki.encode()
        if "action=parse" in url:
            return url, "application/json", parse.encode()
        if "wikipedia.org" in url or "wikidata" in url or "duckduckgo" in url:
            return url, "application/json", b'{"query": {"search": []}, "search": [], "RelatedTopics": []}'
        raise connectors.ConnectorError(url[:80])

    monkeypatch.setattr(look_up.connectors, "fetch_public", get)
    hits = look_up.search("马来西亚电动车补贴", get=look_up.connectors.fetch_public)
    for x in hits:
        assert "电动车补贴" not in (x.get("about") or "")
    assert not any("malaysia.travel" in (x.get("url") or "") for x in hits)


def test_cbam_page_is_saved_without_a_model(tmp_path):
    paper = ("<html><title>CBAM</title><body>" +
             ("碳边境调节机制对中国出口竞争力的影响。欧盟 CBAM. " * 16) + "</body></html>")
    tour = ("<html><title>欧盟旅游</title><body>" +
            ("欧盟二十七日旅游攻略与美食. " * 20) + "</body></html>")
    rss = ('<?xml version="1.0"?><rss><channel>'
           '<item><title>欧盟旅游</title><link>https://travel.example.org/eu</link>'
           '<description>欧盟旅游攻略</description></item>'
           '<item><title>CBAM</title><link>https://policy.example.org/cbam</link>'
           '<description>碳边境调节机制对中国出口</description></item>'
           '</channel></rss>')

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", rss.encode()
        if "travel.example.org" in url:
            return url, "text/html; charset=utf-8", tour.encode()
        if "policy.example.org" in url:
            return url, "text/html; charset=utf-8", paper.encode()
        if "wikipedia.org" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        raise connectors.ConnectorError(url[:80])

    pid = same.new_project(tmp_path, "cbam", "")["id"]
    r = look_up.gather(tmp_path, pid, "上网查一下欧盟 碳边境调节机制 对中国出口的影响，做一份短PPT",
                       True, "zh", None, get=get)
    urls = [p["url"] for p in r["pages"]]
    assert "https://policy.example.org/cbam" in urls
    assert "https://travel.example.org/eu" not in urls


def test_country_only_page_is_not_saved(tmp_path):
    tour = ("<html><title>马来西亚旅游</title><body>" +
            ("马来西亚是一个东南亚国家，旅游指南和美食介绍。 " * 20) + "</body></html>")
    ev = ("<html><title>EV subsidy</title><body>" +
          ("马来西亚电动车补贴申请条件和额度。 Malaysia EV subsidy. " * 16) + "</body></html>")
    rss = ('<?xml version="1.0"?><rss><channel>'
           '<item><title>马来西亚旅游</title><link>https://travel.example.org/my</link>'
           '<description>马来西亚国家旅游</description></item>'
           '<item><title>EV subsidy</title><link>https://policy.example.org/ev</link>'
           '<description>马来西亚电动车补贴</description></item>'
           '</channel></rss>')

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", rss.encode()
        if "travel.example.org" in url:
            return url, "text/html; charset=utf-8", tour.encode()
        if "policy.example.org" in url:
            return url, "text/html; charset=utf-8", ev.encode()
        if "wikipedia.org" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        raise connectors.ConnectorError(url[:80])

    pid = same.new_project(tmp_path, "ev", "")["id"]
    r = look_up.gather(tmp_path, pid, "上网查一下马来西亚电动车补贴，做一份短PPT", True, "zh", None, get=get)
    urls = [p["url"] for p in r["pages"]]
    assert "https://policy.example.org/ev" in urls
    assert "https://travel.example.org/my" not in urls


def test_unreadable_page_is_not_saved_as_about(tmp_path):
    rss = ('<?xml version="1.0"?><rss><channel>'
           '<item><title>ISO 9001</title><link>https://www.iso.org/iso-9001-quality-management.html</link>'
           '<description>ISO 9001 quality management systems</description></item>'
           '</channel></rss>')

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", rss.encode()
        if "iso.org" in url:
            raise connectors.ConnectorError("对方返回 403", status_code=403)
        if "wikipedia.org" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        raise connectors.ConnectorError(url[:80])

    pid = same.new_project(tmp_path, "iso", "")["id"]
    r = look_up.gather(tmp_path, pid, "Search the web for ISO 9001 and make a short deck",
                       True, "en", None, get=get)
    assert r["pages"] == []
    assert any("No relevant" in x or "没有找到" in x for x in r["failed"])
    for p in r["pages"]:
        assert "official or external reference" not in p.get("title", "")


def test_warn_follows_saved_pages_not_search_warn(tmp_path):
    iso = ("<html><title>ISO 9001</title><body>" +
           ("ISO 9001 quality management systems standard. " * 16) + "</body></html>")
    rss = ('<?xml version="1.0"?><rss><channel>'
           '<item><title>ISO 9001</title><link>https://iso.example.org/9001</link>'
           '<description>ISO 9001 quality management systems</description></item>'
           '</channel></rss>')
    wiki = json.dumps({"query": {"search": [
        {"title": "ISO 9001", "snippet": "ISO 9001 quality management systems"}]}})

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", rss.encode()
        if "iso.example.org" in url:
            return url, "text/html; charset=utf-8", iso.encode()
        if "wikipedia.org/wiki" in url:
            return url, "text/html; charset=utf-8", iso.encode()
        if "wikipedia.org" in url:
            return url, "application/json", wiki.encode()
        raise connectors.ConnectorError(url[:80])

    pid = same.new_project(tmp_path, "iso2", "")["id"]
    r = look_up.gather(tmp_path, pid, "Search the web for ISO 9001 and make a short deck",
                       True, "en", None, get=get)
    assert any("iso.example.org" in p["url"] for p in r["pages"])
    assert not any("Wikipedia" in x or "维基百科" in x for x in r["failed"])


def test_model_judges_fetched_page(tmp_path):
    desk = ("<html><title>AnyDesk</title><body>" +
            ("Remote desktop software download. Remote work from home. " * 16) + "</body></html>")
    pew = ("<html><title>Pew remote work</title><body>" +
           ("Remote work productivity research from Pew. " * 16) + "</body></html>")
    rss = ('<?xml version="1.0"?><rss><channel>'
           '<item><title>AnyDesk</title><link>https://anydesk.example.org/</link>'
           '<description>office software download page</description></item>'
           '<item><title>Pew remote work</title><link>https://pew.example.org/remote</link>'
           '<description>remote work productivity research</description></item>'
           '</channel></rss>')

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", rss.encode()
        if "anydesk" in url:
            return url, "text/html; charset=utf-8", desk.encode()
        if "pew.example.org" in url:
            return url, "text/html; charset=utf-8", pew.encode()
        if "wikipedia.org" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        raise connectors.ConnectorError(url[:80])

    seen_keep: list[str] = []

    def ask(system, prompt, need):
        if need == "queries":
            return {"queries": ["remote work productivity research"]}
        if need == "keep":
            seen_keep.append(prompt)
            keep = []
            for line in prompt.splitlines():
                if line[:1].isdigit() and "pew.example.org" in line:
                    keep.append(int(line.split(".", 1)[0]))
            return {"keep": keep}
        return {"urls": []}

    pid = same.new_project(tmp_path, "remote", "")["id"]
    r = look_up.gather(tmp_path, pid,
                       "Search the web for remote work productivity research and make a report",
                       True, "en", ask, get=get)
    urls = [p["url"] for p in r["pages"]]
    assert "https://pew.example.org/remote" in urls
    assert not any("anydesk" in u for u in urls)
    assert any("anydesk.example.org" in p for p in seen_keep)
    assert any("Remote desktop software download" in p for p in seen_keep)


def test_model_reject_saves_nothing(tmp_path):
    pew = ("<html><title>Pew remote work</title><body>" +
           ("Remote work productivity research from Pew. " * 16) + "</body></html>")
    rss = ('<?xml version="1.0"?><rss><channel>'
           '<item><title>Pew remote work</title><link>https://pew.example.org/remote</link>'
           '<description>remote work productivity research</description></item>'
           '</channel></rss>')

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", rss.encode()
        if "pew.example.org" in url:
            return url, "text/html; charset=utf-8", pew.encode()
        if "wikipedia.org" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        raise connectors.ConnectorError(url[:80])

    def ask(system, prompt, need):
        if need == "queries":
            return {"queries": ["remote work productivity research"]}
        if need == "keep":
            return {"keep": []}
        return {"urls": []}

    pid = same.new_project(tmp_path, "drop", "")["id"]
    r = look_up.gather(tmp_path, pid,
                       "Search the web for remote work productivity research and make a report",
                       True, "en", ask, get=get)
    assert r["pages"] == []
    assert any("kept none" in x or "都不合适" in x for x in r["failed"])


def test_model_timeout_falls_back_to_score(tmp_path):
    pew = ("<html><title>Pew remote work</title><body>" +
           ("Remote work productivity research from Pew. " * 16) + "</body></html>")
    rss = ('<?xml version="1.0"?><rss><channel>'
           '<item><title>Pew remote work</title><link>https://pew.example.org/remote</link>'
           '<description>remote work productivity research</description></item>'
           '</channel></rss>')

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", rss.encode()
        if "pew.example.org" in url:
            return url, "text/html; charset=utf-8", pew.encode()
        if "wikipedia.org" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        raise connectors.ConnectorError(url[:80])

    def ask(system, prompt, need):
        if need == "queries":
            return {"queries": ["remote work productivity research"]}
        if need == "keep":
            raise TimeoutError("ask")
        return {"urls": []}

    pid = same.new_project(tmp_path, "fb", "")["id"]
    r = look_up.gather(tmp_path, pid,
                       "Search the web for remote work productivity research and make a report",
                       True, "en", ask, get=get)
    assert any("pew.example.org" in p["url"] for p in r["pages"])


def test_model_stall_falls_back_to_score(tmp_path, monkeypatch):
    pew = ("<html><title>Pew remote work</title><body>" +
           ("Remote work productivity research from Pew. " * 16) + "</body></html>")
    rss = ('<?xml version="1.0"?><rss><channel>'
           '<item><title>Pew remote work</title><link>https://pew.example.org/remote</link>'
           '<description>remote work productivity research</description></item>'
           '</channel></rss>')

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", rss.encode()
        if "pew.example.org" in url:
            return url, "text/html; charset=utf-8", pew.encode()
        if "wikipedia.org" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        raise connectors.ConnectorError(url[:80])

    def ask(system, prompt, need):
        if need == "queries":
            return {"queries": ["remote work productivity research"]}
        if need == "keep":
            time.sleep(2)
            return {"keep": []}
        return {"urls": []}

    monkeypatch.setattr(look_up, "ASK_SEC", 0.4)
    pid = same.new_project(tmp_path, "stall", "")["id"]
    r = look_up.gather(tmp_path, pid,
                       "Search the web for remote work productivity research and make a report",
                       True, "en", ask, get=get)
    assert any("pew.example.org" in p["url"] for p in r["pages"])


def test_news_google_is_not_a_source():
    assert not look_up.is_source("https://news.google.com/rss/articles/abc")
    assert look_up.is_source("https://www.iso.org/iso-9001-quality-management.html")


def test_api_xml_and_repo_records_are_not_sources():
    assert not look_up.is_source("https://api.elsevier.com/content/article/PII:S0301421523001969?httpAccept=text/xml")
    assert not look_up.is_source("https://otemae.repo.nii.ac.jp/records/2000361")
    assert not look_up.is_source("https://nva.sikt.no/registration/0198f21f48db-f54d0237-b159-4c33-a9ff-a206df6e29")
    assert not look_up.is_source("https://journals.example.org/paper.xml")
    assert look_up.is_source("https://www.iso.org/iso-9001-quality-management.html")


def test_rank_keeps_a_weak_title_when_another_snippet_already_fits():
    paper = {"title": "Heat Pump Adoption in Germany",
             "url": "https://doi.org/10.2139/ssrn.6679246",
             "about": "Heat pump adoption in Germany"}
    wiki = {"title": "Heat pump",
            "url": "https://en.wikipedia.org/wiki/Heat_pump",
            "about": "A heat pump moves heat"}
    ranked = look_up._rank([paper, wiki], "heat pump adoption in Germany")
    urls = [x["url"] for x in ranked]
    assert paper["url"] in urls
    assert wiki["url"] in urls


def test_named_place_pages_are_kept_over_foreign_papers(tmp_path):
    sg = ("<html><title>Singapore beekeeping</title><body>" +
          ("Urban beekeeping rules in Singapore require a licence. " * 16) + "</body></html>")
    tr = ("<html><title>Urban beekeeping rules</title><body>" +
          ("Urban beekeeping rules and challenges in Turkey. " * 16) + "</body></html>")
    rss = ('<?xml version="1.0"?><rss><channel>'
           '<item><title>Urban beekeeping rules</title><link>https://doi.org/10.0001/tr-bees</link>'
           '<description>urban beekeeping rules in Turkey</description></item>'
           '<item><title>Singapore beekeeping</title><link>https://killem.example.org/bees</link>'
           '<description>urban beekeeping rules in Singapore</description></item>'
           '</channel></rss>')

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", rss.encode()
        if "killem.example.org" in url:
            return url, "text/html; charset=utf-8", sg.encode()
        if "doi.org" in url:
            return url, "text/html; charset=utf-8", tr.encode()
        if "wikipedia.org" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        raise connectors.ConnectorError(url[:80])

    pid = same.new_project(tmp_path, "bees", "")["id"]
    r = look_up.gather(tmp_path, pid,
                       "Search the web for urban beekeeping rules in Singapore and make a report",
                       True, "en", None, get=get)
    urls = [p["url"] for p in r["pages"]]
    assert "https://killem.example.org/bees" in urls
    assert not any("doi.org" in u for u in urls)


def test_heat_pump_germany_keeps_the_germany_page(tmp_path):
    junk = ("<html><title>Pet adoption</title><body>" +
            ("Pet adoption hours in Germany. Dogs and cats. " * 16) + "</body></html>")
    wiki = ("<html><title>Heat pump</title><body>" +
            ("A heat pump moves heat. Adoption of the device varies. " * 16) + "</body></html>")
    de = ("<html><title>Heat pumps in Germany</title><body>" +
          ("Heat pump adoption in Germany up to 2045. " * 16) + "</body></html>")
    rss = ('<?xml version="1.0"?><rss><channel>'
           '<item><title>Pet adoption</title><link>https://pets.example.org/de</link>'
           '<description>adoption in Germany</description></item>'
           '<item><title>Heat pump</title><link>https://en.wikipedia.org/wiki/Heat_pump</link>'
           '<description>A heat pump moves heat</description></item>'
           '<item><title>Heat pumps in Germany</title><link>https://energy.example.org/hp</link>'
           '<description>heat pump adoption in Germany</description></item>'
           '</channel></rss>')

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", rss.encode()
        if "pets.example.org" in url:
            return url, "text/html; charset=utf-8", junk.encode()
        if "wikipedia.org/wiki" in url:
            return url, "text/html; charset=utf-8", wiki.encode()
        if "energy.example.org" in url:
            return url, "text/html; charset=utf-8", de.encode()
        if "wikipedia.org" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        raise connectors.ConnectorError(url[:80])

    pid = same.new_project(tmp_path, "hp", "")["id"]
    r = look_up.gather(tmp_path, pid,
                       "Search the web for heat pump adoption in Germany and make a report",
                       True, "en", None, get=get)
    urls = [p["url"] for p in r["pages"]]
    assert "https://energy.example.org/hp" in urls
    assert "https://pets.example.org/de" not in urls


def test_fetch_keeps_going_past_readable_off_topic_pages(tmp_path):
    junk = ("<html><title>Pet adoption</title><body>" +
            ("Pet adoption hours in Germany. Dogs and cats. " * 16) + "</body></html>")
    wiki = ("<html><title>Heat pump</title><body>" +
            ("A heat pump moves heat. Adoption in Germany is rising. " * 16) + "</body></html>")
    items = "".join(
        f"<item><title>Pet {i}</title><link>https://pets{i}.example.org/de</link>"
        f"<description>adoption in Germany</description></item>"
        for i in range(8))
    items += ("<item><title>Heat pump</title>"
              "<link>https://en.wikipedia.org/wiki/Heat_pump</link>"
              "<description>A heat pump moves heat</description></item>")
    rss = "<?xml version='1.0'?><rss><channel>" + items + "</channel></rss>"

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", rss.encode()
        if "pets" in url:
            return url, "text/html; charset=utf-8", junk.encode()
        if "wikipedia.org/wiki" in url:
            return url, "text/html; charset=utf-8", wiki.encode()
        if "wikipedia.org" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        raise connectors.ConnectorError(url[:80])

    pid = same.new_project(tmp_path, "crowd", "")["id"]
    r = look_up.gather(tmp_path, pid,
                       "Search the web for heat pump adoption in Germany and make a report",
                       True, "en", None, get=get)
    assert any("wikipedia.org/wiki/Heat_pump" in p["url"] for p in r["pages"])
    assert not any("pets" in p["url"] for p in r["pages"])


def test_thin_page_is_not_saved(tmp_path):
    short = "<html><title>ISO 9001</title><body>ISO 9001.</body></html>"
    rss = ('<?xml version="1.0"?><rss><channel>'
           '<item><title>ISO 9001</title><link>https://iso.example.org/9001</link>'
           '<description>ISO 9001 quality management systems</description></item>'
           '</channel></rss>')

    def get(url, cap=0):
        if "bing.com" in url:
            return url, "text/xml", rss.encode()
        if "iso.example.org" in url:
            return url, "text/html; charset=utf-8", short.encode()
        if "wikipedia.org" in url:
            return url, "application/json", b'{"query": {"search": []}}'
        raise connectors.ConnectorError(url[:80])

    pid = same.new_project(tmp_path, "thin", "")["id"]
    r = look_up.gather(tmp_path, pid, "Search the web for ISO 9001 and make a short deck",
                       True, "en", None, get=get)
    assert r["pages"] == []


def test_429_is_http_status_not_a_number_in_text():
    assert look_up._is_429(connectors.ConnectorError("对方返回 429", status_code=429))
    assert look_up._is_429(connectors.ConnectorError("ISO 429 standard")) is False
    e = connectors.ConnectorError("page about 429.html")
    assert look_up._is_429(e) is False


def test_gemini_key_goes_in_header_not_url(monkeypatch):
    seen = {}

    def post(url, headers, body):
        seen["url"] = url
        seen["headers"] = headers
        return {"candidates": [{"groundingMetadata": {"groundingChunks": [
            {"web": {"uri": "https://www.iso.org/iso-9001-quality-management.html", "title": "ISO"}}]}}]}

    monkeypatch.setattr(look_up, "_env_off", lambda: False)
    monkeypatch.setattr(look_up, "_deepseek_ready", lambda: False)
    monkeypatch.setattr(look_up, "_gemini_ready", lambda: True)
    monkeypatch.setenv("DECK_STUDIO_LLM_KEY", "secret-key-value")
    monkeypatch.setenv("DECK_STUDIO_LLM_MODEL", "gemini-2.0-flash")
    monkeypatch.setattr(look_up, "_post_public", post)
    got = look_up.backed_hits("ISO 9001")
    assert got and "iso.org" in got[0]["url"]
    assert "secret-key-value" not in seen["url"]
    assert "key=" not in seen["url"]
    assert seen["headers"].get("x-goog-api-key") == "secret-key-value"


def test_openalex_and_crossref_are_hits():
    oa = json.dumps({"results": [{
        "display_name": "Climate change effects on rice yields",
        "primary_location": {"landing_page_url": "https://example.org/rice-yields"},
    }]})
    cr = json.dumps({"message": {"items": [{
        "title": ["Climate change effects on rice yields"],
        "URL": "https://doi.org/10.1234/rice",
        "link": [{"URL": "https://journals.example.org/rice"}],
    }]}})
    gd = json.dumps({"articles": [{
        "title": "Climate change effects on rice yields in Asia",
        "url": "https://news.example.org/rice"}]})
    assert look_up._parse_hits(oa.encode(), "en")[0]["url"] == "https://example.org/rice-yields"
    assert look_up._parse_hits(cr.encode(), "en")[0]["url"] == "https://journals.example.org/rice"
    assert look_up._parse_hits(gd.encode(), "en")[0]["url"].endswith("/rice")


def test_chinese_query_is_not_split_in_half():
    q = "欧盟 碳边境调节机制 对中国出口的影响"
    parts = look_up._parts(q)
    assert "对中国出" not in parts and "口的影响" not in parts
    assert "碳边境调节机制" in parts
    qs = look_up.queries("上网查一下日本 半导体 出口管制，做一份短PPT")
    assert qs[0] == "日本 半导体 出口管制"


def test_more_queries_expand_long_chinese_tokens():
    extra_eu = look_up._more_queries("欧盟 碳边境调节机制 对中国出口的影响")
    assert "碳边境调节机制" in extra_eu
    assert "马来西亚电动车补贴" not in look_up._more_queries("马来西亚电动车补贴")


def test_topic_terms_are_not_place_aliases():
    campus = "campus energy use in universities"
    assert look_up.fits("Campus energy use in universities fell 12 percent.", campus)
    assert look_up.fits("A plus for teams and the status of hydrogen buses in Tokyo.", campus) is False
    biz = "focus on business models"
    assert look_up.fits("A focus on business models for the next year.", biz)
    assert look_up.fits("Campus energy use in universities is rising.", biz) is False
    idn = "印度尼西亚 镍 出口 政策"
    assert look_up.fits("印度尼西亚镍出口政策收紧 配额与冶炼", idn)
    assert look_up.fits("印度软件出口政策与关税 新德里", idn) is False
    far = ("越南是产区。" + ("种植与烘焙说明。" * 80) +
           "出口贸易增加。" + ("其他说明文字。" * 80) + "价格随产量波动。")
    assert look_up.fits(far, "越南 咖啡 出口 价格") is False


def test_chinese_scores_character_bigrams():
    q = "甲乙丙丁戊己"
    pad = "正文。" * 40
    miss = look_up.score("无关内容而已" + pad, q)
    full = look_up.score("甲乙丙丁戊己说明" + pad, q)
    half = look_up.score("甲乙丙丁其他" + pad, q)
    assert full > miss and full >= look_up.FLOOR
    assert half < look_up.FLOOR
    assert look_up.fits("甲乙丙丁戊己说明" + pad, q)
    assert look_up.fits("无关内容而已" + pad, q) is False


def test_snippet_keeps_a_page_whose_title_lacks_query_words():
    row = {"title": "Rice", "url": "https://en.wikipedia.org/wiki/Rice",
           "about": "Climate change effects on rice yields in monsoon Asia"}
    assert look_up.relevant(row, "climate change effects on rice yields")
    assert look_up._maybe_fetch(row, "climate change effects on rice yields")
    got = look_up._rank([row], "climate change effects on rice yields")
    assert got and got[0]["url"].endswith("/Rice")


def test_private_addresses_are_refused():
    for u in ("https://127.0.0.1/x", "https://192.168.1.4/", "https://localhost/"):
        with pytest.raises(connectors.ConnectorError):
            look_up.page(u)


def test_old_bars_never_stand_behind_new_figures():
    """A chart of a PDF comes back as a native chart with its printed values; a drawing of houses stays a drawing."""
    from pptx import Presentation
    o = io.BytesIO()
    c = canvas.Canvas(o, landscape((540, 960)))
    c.setFont("Helvetica-Bold", 28)
    c.drawString(40, 490, "Old sales by quarter")
    c.setFont("Helvetica", 12)
    for i, v in enumerate((40, 80, 120, 100)):
        c.setFillColor(colors.HexColor("#1F4E79"))
        c.rect(100 + 120 * i, 100, 60, v * 2, fill=1, stroke=0)
        c.setFillColor(colors.black)
        c.drawCentredString(130 + 120 * i, 104 + v * 2, str(v))
        c.drawCentredString(130 + 120 * i, 84, f"Q{i + 1}")
    for x, w, h in ((640, 40, 90), (684, 40, 160), (740, 40, 60), (800, 40, 130)):         # houses: uneven, no names
        c.rect(x, 100, w, h, fill=1, stroke=0)
    c.showPage()
    c.save()
    _, blob, note = A.native("sales.pdf", o.getvalue(), see=False)
    s = Presentation(io.BytesIO(blob)).slides[0]
    charts = [x.chart for x in s.shapes if x.has_chart]
    assert len(charts) == 1 and "图表" in note
    assert list(charts[0].plots[0].categories) == ["Q1", "Q2", "Q3", "Q4"] and list(charts[0].plots[0].series[0].values) == [40, 80, 120, 100]
    back = next(x for x in s.shapes if x.shape_type == 13 and x.width > 11_000_000)
    im = Image.open(io.BytesIO(back.image.blob)).convert("RGB")
    k = im.width / 960
    assert im.getpixel((int(130 * k), int(400 * k))) == (255, 255, 255) and im.getpixel((int(660 * k), int(400 * k))) != (255, 255, 255)


def test_a_screenshot_without_a_model_is_never_called_checked(tmp_path, monkeypatch):
    pytest.importorskip("rapidocr")
    monkeypatch.setattr(A, "_see", lambda: None)
    s = same.add_sample(tmp_path, "shot.png", wide_picture())
    assert "观感核对已跳过" in s["note"]


def wide_picture() -> bytes:
    from deck_engine import pdfread
    with pdfread.open_pdf(wide()) as d:
        return pdfread.render_png(d[0], width=1400)


def test_a_printed_table_calculates_again():
    rows = [["Item", "Qty", "Price", "Sum"], ["Old a", "2", "1,200.50", "2,401.00"], ["Old b", "3", "10", "30"], ["Total", "", "", "2,431.00"]]
    assert A._formulas(rows, 0) == {(1, 3): "=B2*C2", (2, 3): "=B3*C3", (3, 3): "=SUM(D2:D3)"}
    assert not A._formulas([["Item", "Qty", "Price", "Sum"], ["a", "2", "5", "11"], ["b", "3", "10", "30"]], 0)


def test_signature_lines_stay():
    from doc_studio import like
    d = docx.Document()
    d.add_heading("旧合同", 0)
    d.add_heading("一、付款", 1)
    d.add_paragraph("旧的付款条件写在这里。")
    d.add_paragraph("甲方（盖章）：\t乙方（盖章）：")
    d.add_paragraph("日期：\t日期：")
    o = io.BytesIO()
    d.save(o)
    s = like.Sample(o.getvalue())
    assert not any("盖章" in str(v.get("was")) or "日期" in str(v.get("was")) for v in s.slots.values())


def test_a_diagram_gives_its_place_to_a_new_drawing():
    from deck_engine.studio import deck_like
    o = io.BytesIO()
    c = canvas.Canvas(o, landscape((540, 960)))
    c.setFont("Helvetica-Bold", 28)
    c.drawString(40, 490, "Old roles in one ring")
    c.setFont("Helvetica", 12)
    for x, y, t in ((600, 380, "Old role A"), (520, 220, "Old role B"), (680, 220, "Old role C")):
        c.circle(x, y, 45, fill=0)
        c.drawCentredString(x, y, t)
    c.drawString(60, 300, "Old text beside it")
    c.drawRightString(940, 20, "Old remark at the edge")
    c.showPage()
    c.save()

    def see(prompt, pics, n=0):
        return json.dumps({"charts": [], "diagrams": [{"box": [.48, .15, .78, .72]}, {"box": [5, 5, 9, 9]}, "junk"]})
    _, blob, _ = A.native("ring.pdf", o.getvalue(), see=see)
    s = deck_like.Sample(blob)
    kinds = [x.kind for x in s.pages[0]["slots"]]
    words = " ".join(t for x in s.slots.values() if x.kind == "text" for t in x.was)
    assert "photo" in kinds and "Old role" not in words.replace("Old roles", "") and "beside it" in words
    from pptx import Presentation
    last = next(x for x in Presentation(io.BytesIO(blob)).slides[0].shapes if x.has_text_frame and "edge" in x.text_frame.text)
    assert last.text_frame.paragraphs[0].alignment == 3 and last.left + last.width <= 12192000 * 1.01


def test_a_narrow_place_gets_a_form_it_can_carry():
    from deck_engine.studio.deck_like import suited
    steps = {"type": "diagram", "diagram": "process", "title": "T", "steps": [{"label": f"第 {i} 级", "items": ["测一", "测二"]} for i in range(1, 5)]}
    slim = suited(steps, 260, 12)
    assert slim["type"] == "cards" and slim["cols"] == 1 and slim["items"][0] == {"title": "第 1 级", "text": "测一；测二"} and suited(steps, 800, 12) is steps
    k = {"type": "kpis", "items": [{"label": "无伤亡", "value": "93", "unit": "%"}, {"label": "起火", "value": "1月16日", "unit": "", "foot": "2025 年"}, {"label": "人", "value": "0"}]}
    assert suited(k, 330, 12)["items"][1] == {"title": "1月16日", "text": "起火，2025 年"} and suited(k, 900, 12) is k
