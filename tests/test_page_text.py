"""DE-JUDGE-3: the report says what each page shows, so a caller's number guard judges the page.

DMS Create judged spec keys and skipped the ones it took for structure; kicker, source and a KPI
unit are drawn as text, so a figure put there reached the slide unjudged. Fictional data throughout.
The deck and doc tests need Chrome (CI runs them in their own step); the PDF reader test does not.
"""
import re

from conftest import load

from deck_engine.docs import pdf_page_text


def _pdf(pages):
    import pymupdf as fitz
    d = fitz.open()
    for lines in pages:
        p = d.new_page()
        for k, line in enumerate(lines):
            p.insert_text((72, 72 + 18 * k), line)
    return d.tobytes()


def test_pdf_page_text_keeps_the_footer_number_apart():
    pdf = _pdf([["Orders rose 15 to 30", "1"], ["Margin 12.5%", "Page two body", "2"]])
    pages = pdf_page_text(pdf, "{n}")
    assert pages == [{"page": 1, "text": ["Orders rose 15 to 30"], "page_number": "1", "markers": [], "ticks": []},
                     {"page": 2, "text": ["Margin 12.5%", "Page two body"], "page_number": "2", "markers": [], "ticks": []}]
    padded = pdf_page_text(_pdf([["Body 7", "01"]]), "{nn}")
    assert padded[0]["page_number"] == "01" and padded[0]["text"] == ["Body 7"]
    # a body line that happens to equal another page's number stays text
    assert pdf_page_text(_pdf([["2", "1"]]), "{n}")[0] == {"page": 1, "text": ["2"], "page_number": "1", "markers": [], "ticks": []}


BYPASS = {"kind": "deck", "meta": {"title": "Orders (fictional)", "lang": "en"}, "style": {"pack": "consult"},
          "slides": [
              {"layout": "cover", "kicker": "Up 910004%", "title": "Orders", "subtitle": "Six months"},
              {"layout": "auto", "kicker": "Rev 910005", "title": "Orders rose", "source": "Survey of 910006 firms",
               "blocks": [{"type": "chart", "chart": "column", "categories": ["Jan", "Feb"], "values": [15, 30],
                           "title": "Orders"},
                          {"type": "kpis", "items": [{"label": "Orders", "value": "30", "unit": " x910008"}]}]},
              {"layout": "closing", "title": "Next", "items": [{"title": "Fund it"}, {"title": "Review in March"}]}]}


def _figures(texts):
    return {t for s in texts for t in re.findall(r"\d[\d,.]*", s)}


def test_deck_page_text_shows_figures_in_keys_a_spec_guard_skips():
    from deck_engine import engine
    rep = engine.render(BYPASS, formats=("html",))["report"]
    pages = rep["page_text"]
    assert [p["slide"] for p in pages] == [1, 2, 3]
    shown = _figures(t for p in pages for t in p["text"])
    assert {"910004", "910005", "910006", "910008"} <= shown      # kicker (cover and slide), source, KPI unit
    assert {"15", "30"} <= _figures(pages[1]["text"])             # chart labels are SVG text: read too
    assert pages[1]["page_number"] == "2" and "2" not in pages[1]["text"]   # the footer number is not text
    assert pages[2]["markers"] == ["01", "02"]                    # the engine's own row numbers, kept apart
    assert not {"01", "02"} & set(pages[2]["text"])


def test_preview_and_check_carry_page_text(policy):
    from fastapi.testclient import TestClient
    from deck_engine.api import create_app
    client = TestClient(create_app())
    rep = client.post("/check", json={"spec": BYPASS}).json()
    assert any("Survey of 910006 firms" in t for t in rep["page_text"][1]["text"])
    pre = client.post("/preview", json={"spec": BYPASS, "shots": []}).json()["report"]
    assert pre["page_text"] == rep["page_text"]


def test_doc_page_text_is_read_from_the_final_pdf():
    from deck_engine import docs
    spec = load("doc-memo.json")
    rep = docs.render(spec, formats=("pdf",))["report"]
    pages = rep["page_text"]
    assert len(pages) >= 1 and all(p["text"] for p in pages)
    body = " ".join(t for p in pages for t in p["text"])
    heading = next(b["text"] for b in spec["body"] if b.get("type") == "heading")
    assert re.sub(r"\s+", "", heading) in re.sub(r"\s+", "", body)
    assert all(p["page_number"] in (None, str(p["page"])) for p in pages)


def test_axis_ticks_are_the_scale_not_claims():
    """DE-JUDGE-4: tick labels (10, 20, 40) are numbers the engine chose; a guard reading page_text
    would refuse every chart with an axis, the composed fallback included."""
    from deck_engine import engine
    from deck_engine.compose import compose
    cats = ["Jan", "Feb", "Mar", "Apr"]
    spec = {"kind": "deck", "meta": {"title": "Axes (fictional)", "lang": "en"}, "style": {"pack": "consult"}, "slides": [
        {"layout": "cover", "title": "Axes"},
        {"layout": "auto", "title": "Line", "blocks": [
            {"type": "chart", "chart": "line", "categories": cats, "values": [12.5, 17.25, 21.5, 33.5], "title": "Orders"}]},
        {"layout": "auto", "title": "Scatter", "blocks": [
            {"type": "chart", "chart": "scatter", "title": "Spread",
             "points": [{"x": 1.5, "y": 2.25, "label": "P"}, {"x": 3.75, "y": 5.5, "label": "Q"}, {"x": 6.25, "y": 4.125, "label": "R"}]}]}]}
    pages = engine.render(spec, formats=("html",))["report"]["page_text"]
    line, scatter = pages[1], pages[2]
    assert line["ticks"] and scatter["ticks"]
    assert "33.5" in _figures(line["text"])                    # value labels are claims: they stay
    for p in (line, scatter):
        assert not set(p["ticks"]) & set(p["text"]), p
    assert {"2", "4", "6"} <= set(scatter["ticks"])
    ev = {"kind": "deck", "title": "Trend (fictional)", "sections": [
        {"title": "Orders rose", "body": "Up.", "charts": [{"label": "Orders", "type": "line", "x": "m", "series": ["o"],
         "rows": [{"m": "Jan", "o": 12.5}, {"m": "Feb", "o": 17.25}, {"m": "Mar", "o": 21.5}]}]},
        {"title": "Next", "body": "Fund it."}]}
    composed, _ = compose(ev)
    shown = engine.render(composed, formats=("html",))["report"]["page_text"]
    given = {"12.5", "17.25", "21.5", "12.50", "17.25", "21.50"}
    stray = [f for p in shown for f in _figures(p["text"]) if f not in given]
    assert stray == [], stray                                   # the fallback's page: rows' figures only
    assert any(p["ticks"] for p in shown)


def test_only_kickers_the_engine_writes_are_ordinals():
    """A kicker the spec wrote is the writer's text, digits and all: "45 | Revenue up" or "07" in markers
    would hide a figure from the guard. Only the engine's own numbers (hw-report's "1.1 · Delivery", a
    slide's "auto_kicker": true) are markers. Verify of #78 at 80c9070 caught the first version of this."""
    from deck_engine import engine
    from deck_engine.util import kicker_html
    assert kicker_html("2.1 · Delivery", True) == '<span data-ordinal>2.1</span> · Delivery'
    for written in ("2.1 · Delivery", "07", "45 | Revenue up", "3 / 4 sites live", "12.5 - margin", "99"):
        assert "data-ordinal" not in kicker_html(written), written
    for claim in ("Up 910004%", "2024", "12.5%", "3x growth", "Q3"):
        assert "data-ordinal" not in kicker_html(claim, True), claim
    spec = {"kind": "deck", "meta": {"title": "Tabs (fictional)", "lang": "en", "sections": ["Delivery", "Quality"]},
            "style": {"pack": "hw-report"}, "slides": [
                {"layout": "cover", "title": "Review"},
                {"layout": "auto", "tab": 0, "title": "Delivery held", "blocks": [{"type": "text", "text": ["On time."]}]},
                {"layout": "auto", "tab": 1, "kicker": "45 | Revenue up", "title": "Quality rose",
                 "blocks": [{"type": "text", "text": ["Fewer faults."]}]}]}
    pages = engine.render(spec, formats=("html",))["report"]["page_text"]
    assert "1.1" in pages[1]["markers"] and not _figures(pages[1]["text"])   # hw-report's own "1.1 · Delivery"
    assert "45" in _figures(pages[2]["text"]) and not pages[2]["markers"]    # the writer's figure: judged
    plain = {"kind": "deck", "meta": {"title": "Numbers (fictional)", "lang": "en"}, "style": {"pack": "consult"}, "slides": [
        {"layout": "cover", "title": "Review"},
        {"layout": "auto", "auto_kicker": True, "title": "First", "blocks": [{"type": "text", "text": ["One."]}]},
        {"layout": "auto", "kicker": "07", "title": "Own", "blocks": [{"type": "text", "text": ["Two."]}]},
        {"layout": "auto", "auto_kicker": True, "title": "Second", "blocks": [{"type": "text", "text": ["Three."]}]}]}
    pages = engine.render(plain, formats=("html",))["report"]["page_text"]
    assert pages[1]["markers"] == ["01"] and pages[3]["markers"] == ["02"]
    assert "07" in pages[2]["text"] and not pages[2]["markers"]


def test_pdf_page_text_splits_heading_numbers_and_toc_numbers_but_not_figures():
    """DE-JUDGE-5: heading numbers and TOC page numbers are the engine's numbering, not claims; a body
    line that opens with a figure is a claim and stays whole."""
    heads = [{"k": 0, "label": "2.1", "text": "What has to be true"}, {"k": 1, "label": "3.", "text": "Next steps"}]
    pdf = _pdf([["Contents", "2.1 What has to be true", "03", "3. Next steps", "04", "1"],
                ["2.1 What has to be true", "2.1 million orders shipped", "3.", "Next steps", "03", "2"]])
    p1, p2 = pdf_page_text(pdf, "{n}", heads, {0: "03", 1: "04"}, "Contents")
    assert p1["markers"] == ["2.1", "03", "3.", "04"] and p1["text"] == ["Contents", "What has to be true", "Next steps"]
    assert p2["markers"] == ["2.1", "3."]
    assert p2["text"] == ["What has to be true", "2.1 million orders shipped", "Next steps", "03"]   # not the contents page


def test_doc_page_text_markers_on_real_docs_and_tracked_text_read_whole():
    from deck_engine import docs
    from deck_engine.compose import compose
    memo = docs.render(load("doc-memo.json"), formats=("pdf",))["report"]["page_text"]
    assert "2.1" in memo[0]["markers"]
    assert any("30 NOVEMBER 2026" in t for t in memo[0]["text"])          # tracked kicker, not "3 0 N O V..."
    assert not any(t.startswith("2.1 ") for p in memo for t in p["text"])
    ev = {"kind": "doc", "lang": "zh", "title": "年度报告（示例数据）", "sections": [
        {"title": "收入", "body": "增长。", "rows": [{"region": "华东", "sales": 120.5}, {"region": "华南", "sales": 80.25}]},
        {"title": "成本", "body": "下降。", "rows": [{"item": "人工", "cost": 30.5}, {"item": "物料", "cost": 22.25}]}],
        "asks": ["复盘"]}
    spec, _ = compose(ev)
    pages = docs.render(spec, formats=("pdf",))["report"]["page_text"]
    given = {"120.5", "80.25", "30.5", "22.25", "120.50", "80.25", "30.50"}
    stray = [f for p in pages for f in _figures(p["text"]) if f not in given]
    assert stray == [], stray                                          # the composed fallback: rows' figures only
    assert any(p["markers"] for p in pages)


def test_only_captions_the_engine_numbered_are_markers():
    from deck_engine import docs
    spec = {"kind": "doc", "meta": {"title": "Captions (fictional)", "lang": "zh"}, "style": {"pack": "memo"}, "body": [
        {"type": "heading", "level": 1, "text": "收入"},
        {"type": "table", "caption": "收入", "columns": [{"key": "a", "label": "A"}], "rows": [{"a": 1}]},
        {"type": "table", "caption": "表 9 作者自编的表号", "columns": [{"key": "a", "label": "A"}], "rows": [{"a": 2}]}]}
    _, info = docs.build_html(spec)
    assert info["captions"] == [{"label": "表 1", "text": "收入"}]      # "表 9" is the writer's: it stays text
