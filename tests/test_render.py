"""Render tests: real Chrome, real PPTX/DOCX readback. Slower (about a minute each)."""
import io
import json
from pathlib import Path

import pytest
from docx import Document
from PIL import Image, ImageChops, ImageStat
from pptx import Presentation

from conftest import ROOT, load
from deck_engine import docx_out, engine
from deck_engine.style import load_pack

GOLDEN = ROOT / "tests" / "golden"
DECKS = ["retail-board.json", "hw-business-review.json", "portfolio-matrix.json"]
DOCS = ["doc-gov-notice.json", "doc-annual-report.json", "doc-memo.json"]
_cache = {}


def rendered(name, formats):
    key = (name, formats)
    if key not in _cache:
        _cache[key] = engine.render(load(name), formats=formats, base_dir=str(ROOT / "examples"))
    return _cache[key]


@pytest.mark.parametrize("name", DECKS)
def test_deck_has_no_governance_failures(name):
    rep = rendered(name, ("png", "pptx"))["report"]
    fails = [(s["i"] + 1, x["msg"]) for s in rep["slides"] for x in s["issues"] if x["severity"] == "fail"]
    assert fails == [], fails
    assert rep["score"] >= 95


@pytest.mark.parametrize("name", DECKS)
def test_pptx_is_native(name):
    res = rendered(name, ("png", "pptx"))
    prs = Presentation(io.BytesIO(res["files"]["deck.pptx"]))
    spec = load(name)
    assert len(prs.slides) == len(spec["slides"])
    charts = sum(1 for s in prs.slides for sh in s.shapes if getattr(sh, "has_chart", False) and sh.has_chart)
    pictures = sum(1 for s in prs.slides for sh in s.shapes if sh.shape_type == 13)
    spec_charts = sum(1 for s in spec["slides"] for b in s.get("blocks", []) if b["type"] == "chart")
    assert charts == spec_charts, "every chart must be a native chart"
    # every picture is accounted for in the fallback list
    assert pictures == len(res["report"]["pptx_fallbacks"])
    # titles are live text
    texts = " ".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    assert "海外收入占比升至" in texts or "Three moves lift operating margin" in texts or "Home and Beauty" in texts


def test_pptx_tables_are_native():
    prs = Presentation(io.BytesIO(rendered("hw-business-review.json", ("png", "pptx"))["files"]["deck.pptx"]))
    assert any(sh.has_table for s in prs.slides for sh in s.shapes)


@pytest.mark.parametrize("name", DOCS)
def test_doc_renders_clean_and_word_styles_land(name):
    res = rendered(name, ("pdf", "docx", "png"))
    rep = res["report"]
    assert rep["fails"] == 0, rep["issues"]
    assert all(c["ok"] for c in rep["docx_check"]), [c for c in rep["docx_check"] if not c["ok"]]


def test_gov_doc_follows_gb_t_9704():
    res = rendered("doc-gov-notice.json", ("pdf", "docx", "png"))
    d = Document(io.BytesIO(res["files"]["doc.docx"]))
    s = d.sections[0]
    assert [round(x.mm) for x in (s.top_margin, s.right_margin, s.bottom_margin, s.left_margin)] == [37, 26, 35, 28]
    normal = d.styles["Normal"]
    assert normal.font.size.pt == 16
    assert normal.paragraph_format.line_spacing.pt == 28
    assert d.settings.odd_and_even_pages_header_footer
    texts = [p.text for p in d.paragraphs]
    assert "一、总体目标" in texts and "（一）统一平台入口。" in texts and "1.建立数据目录。" in texts


def test_report_toc_has_real_page_numbers():
    res = rendered("doc-annual-report.json", ("pdf", "docx", "png"))
    html = res["files"]["doc.pdf"]
    import pymupdf
    pdf = pymupdf.open(stream=html, filetype="pdf")
    toc_page = pdf[1].get_text()
    assert "目录" in toc_page
    # 第二章 starts on the page the TOC says
    lines = [ln for ln in toc_page.splitlines() if ln.strip()]
    i = lines.index(next(ln for ln in lines if "第二章" in ln))
    page_no = int(next(ln for ln in lines[i:] if ln.strip().isdigit()))
    assert "第二章" in pdf[page_no - 1].get_text()


# ---------------------------------------------------------------- goldens: approved renders of our own output

def _diff(a: bytes, b: bytes) -> float:
    ia, ib = Image.open(io.BytesIO(a)).convert("RGB"), Image.open(io.BytesIO(b)).convert("RGB")
    if ia.size != ib.size:
        ib = ib.resize(ia.size)
    return sum(ImageStat.Stat(ImageChops.difference(ia, ib)).mean) / 3 / 255


@pytest.mark.parametrize("name", DECKS)
def test_golden_slides(name):
    gdir = GOLDEN / Path(name).stem
    if not gdir.exists():
        pytest.skip("no approved goldens yet: run python tests/approve_goldens.py")
    files = rendered(name, ("png", "pptx"))["files"]
    worst = []
    for g in sorted(gdir.glob("*.png")):
        new = files.get(f"slides/{g.name}")
        assert new is not None, f"slide {g.name} missing"
        worst.append((round(_diff(g.read_bytes(), new), 4), g.name))
    bad = [w for w in worst if w[0] > 0.012]
    assert not bad, f"slides changed beyond tolerance (mean abs diff): {bad}"
