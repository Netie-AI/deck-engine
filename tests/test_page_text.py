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
    assert pages == [{"page": 1, "text": ["Orders rose 15 to 30"], "page_number": "1"},
                     {"page": 2, "text": ["Margin 12.5%", "Page two body"], "page_number": "2"}]
    padded = pdf_page_text(_pdf([["Body 7", "01"]]), "{nn}")
    assert padded[0]["page_number"] == "01" and padded[0]["text"] == ["Body 7"]
    # a body line that happens to equal another page's number stays text
    assert pdf_page_text(_pdf([["2", "1"]]), "{n}")[0] == {"page": 1, "text": ["2"], "page_number": "1"}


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
