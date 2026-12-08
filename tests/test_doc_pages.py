"""Doc pages that read as blank (studio scale run, round 1). All text and figures are fictional.

- report-blue starts every chapter on a new page; a short learning summary then printed seven pages,
  most a third full, and scored 100. Now the page before each chapter is measured: when most are
  under half full the chapters follow on (PDF and DOCX), and the report says so;
- a spec that sets style.chapter_break keeps its choice;
- a page under 35% full in the middle of the text (a table or figure that did not fit moved down)
  is a thin_page warning; the cover, the contents, the last page and chapter ends are not.
"""
import io

from docx import Document

from deck_engine import docs, pdfread


def short_summary(**style):
    para = ("This is example text for a test, not a real summary. The team read two books on service "
            "monitoring and tried one idea a week on a practice system.")
    body = []
    for n, head in enumerate(["Overview", "What I read", "What I tried", "What I learned", "Next steps"]):
        body += [{"type": "heading", "level": 1, "text": head},
                 {"type": "paragraph", "text": para},
                 {"type": "paragraph", "text": f"Example figure {n + 1}: {n * 3 + 4} checks a week."}]
    return {"kind": "doc", "meta": {"title": "Learning summary (example data)", "lang": "en", "year": "2026",
                                    "short_title": "Learning summary", "source": "Example data, not real"},
            "style": {"pack": "report-blue", **style}, "body": body}


def test_short_chapters_follow_on_in_pdf_and_docx():
    res = docs.render(short_summary(), formats=("pdf", "docx"))
    rep = res["report"]
    assert rep["chapter_break"].startswith("off:"), rep.get("chapter_break")
    # cover, contents, and the five short chapters on one or two pages
    assert rep["pages"] <= 4, rep["page_fill"]
    assert not [i for i in rep["issues"] if i["rule"] == "thin_page"], rep["issues"]
    d = Document(io.BytesIO(res["files"]["doc.docx"]))
    assert d.styles["Heading 1"].paragraph_format.page_break_before is False


def test_a_spec_that_asks_for_chapter_breaks_keeps_them():
    rep = docs.render(short_summary(chapter_break=True), formats=("pdf",))["report"]
    assert "chapter_break" not in rep
    assert rep["pages"] == 7                                  # cover, contents, five chapters
    # the chapter ends are short, but a break the spec asked for is not a thin page
    assert not [i for i in rep["issues"] if i["rule"] == "thin_page"]


def test_page_fill_reads_the_text_area_only():
    res = docs.render(short_summary(chapter_break=True), formats=("pdf",))
    rep = res["report"]
    fills = rep["page_fill"]
    assert len(fills) == 7 and all(0 <= f <= 1 for f in fills)
    # a chapter page holds a heading and two short paragraphs: a fraction of the page, not all of it
    assert all(f < 0.35 for f in fills[2:]), fills
    with pdfread.open_pdf(res["files"]["doc.pdf"]) as d:
        assert pdfread.page_fill(d[3], 2000, 0) == 0        # a text area with nothing in it


def test_a_page_left_mostly_blank_mid_text_warns(monkeypatch):
    spec = {"kind": "doc", "meta": {"title": "Weekly note (example data)", "lang": "en", "source": "Example data, not real"},
            "style": {"pack": "memo"},
            "body": [{"type": "paragraph", "text": "Example text for a test."}] * 3}
    monkeypatch.setattr(docs, "page_fills", lambda pack, pdf: [0.2, 0.9, 0.3])
    rep = docs.render(spec, formats=("pdf",))["report"]
    thin = [i for i in rep["issues"] if i["rule"] == "thin_page"]
    assert len(thin) == 1 and thin[0]["msg"].startswith("page 1 is 20% full")   # page 3 is the last page


def test_the_last_chapter_counts_when_judging_short_chapters():
    """Scale round 2: a learning summary with chapters short, long, long, short, short kept its breaks,
    because only the pages before a chapter start were measured (two of four short). The last chapter
    ends on the last page and counts too: three of five short, so the chapters follow on."""
    spec = short_summary()
    long_para = {"type": "paragraph", "text": spec["body"][1]["text"] * 3}
    body = []
    for n, head in enumerate(["Overview", "What I read", "What I tried", "What I learned", "Next steps"]):
        body += [{"type": "heading", "level": 1, "text": head}, dict(spec["body"][1])]
        if n in (1, 2):
            body += [dict(long_para) for _ in range(4)]
    spec["body"] = body
    rep = docs.render(spec, formats=("pdf",))["report"]
    assert rep.get("chapter_break", "").startswith("off:"), (rep.get("chapter_break"), rep["page_fill"])
    assert "3 of 5" in rep["chapter_break"], rep["chapter_break"]


def test_a_memo_without_org_or_date_has_no_lone_dot():
    """Scale round 2: a weekly report with no org or date printed a lone middle dot above its title."""
    spec = {"kind": "doc", "meta": {"title": "Weekly report, week 49 (example)", "lang": "en"}, "style": {"pack": "memo"},
            "body": [{"type": "paragraph", "text": "Example text, not real."}]}
    html, _ = docs.build_html(spec, None)
    assert 'class="memo-kick"' not in html
    spec["meta"]["date"] = "2026-12-04"
    html, _ = docs.build_html(spec, None)
    assert '<div class="memo-kick">2026-12-04</div>' in html


def test_chinese_in_a_latin_first_stack_is_not_a_font_fallback():
    """Scale rounds 1-2: every Chinese memo scored 94 on a font_fallback warning. The memo stack is Segoe UI then
    Microsoft YaHei; Chinese drawn in YaHei is the design. A face outside the stack still warns (gov-official)."""
    spec = {"kind": "doc", "meta": {"title": "本周工作周报（示例数据）", "lang": "zh"}, "style": {"pack": "memo"},
            "body": [{"type": "heading", "level": 1, "text": "本周完成"}, {"type": "paragraph", "text": "示例文字，非真实数据。"}]}
    html, info = docs.build_html(spec, None)
    rep = docs.review_doc(spec, info, docs.render(spec, formats=("pdf",))["files"]["doc.pdf"],
                          {"title": ["Microsoft YaHei"], "h1": ["Microsoft YaHei"], "body": ["Microsoft YaHei", "Segoe UI"]})
    assert not [i for i in rep["issues"] if i["rule"] == "font_fallback"], rep["issues"]
    rep = docs.review_doc(spec, info, docs.render(spec, formats=("pdf",))["files"]["doc.pdf"], {"title": ["SimSun"]})
    assert [i for i in rep["issues"] if i["rule"] == "font_fallback"]       # outside the stack: a real fallback
