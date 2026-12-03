"""Render tests: real Chrome, real PPTX/DOCX readback. Slower (about a minute each)."""
import io
import json
import os
import re
import sys
from pathlib import Path

import pytest
from docx import Document
from PIL import Image, ImageChops, ImageStat
from pptx import Presentation

from conftest import ROOT, load
from deck_engine import docx_out, engine
from deck_engine.style import load_pack

GOLDEN = ROOT / "tests" / "golden"
# Goldens are approved per platform: the packs name Windows faces, and Linux (CI, the Docker image)
# draws them with the image's aliases (docker/fonts.conf), so the same slide differs by typeface.
# Windows keeps tests/golden/<deck>, Linux uses tests/golden/linux/<deck>. Same tolerance on both.
GOLDEN_PLATFORM = GOLDEN / "linux" if sys.platform.startswith("linux") else GOLDEN
DECKS = ["retail-board.json", "hw-business-review.json", "portfolio-matrix.json", "before-after.json"]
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
    assert "海外收入占比升至" in texts or "Three moves lift operating margin" in texts or "Home and Beauty" in texts or "Handling time fell" in texts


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
    from deck_engine import pdfread
    with pdfread.open_pdf(res["files"]["doc.pdf"]) as pdf:
        pages = pdfread.texts(pdf)
    toc_page = pages[1]
    assert "目录" in re.sub(r"\s+", "", toc_page)    # the heading is letter-spaced: 目 录
    # 第二章 starts on the page the TOC says (the number may sit on its own line or end the entry)
    after = toc_page[toc_page.index("第二章"):]
    page_no = int(re.search(r"(\d+)\s*(?:\n|$)", after).group(1))
    assert "第二章" in pages[page_no - 1]


# ---------------------------------------------------------------- goldens: approved renders of our own output

def _diff(a: bytes, b: bytes) -> float:
    ia, ib = Image.open(io.BytesIO(a)).convert("RGB"), Image.open(io.BytesIO(b)).convert("RGB")
    if ia.size != ib.size:
        ib = ib.resize(ia.size)
    return sum(ImageStat.Stat(ImageChops.difference(ia, ib)).mean) / 3 / 255


@pytest.mark.parametrize("name", DECKS)
def test_golden_slides(name):
    gdir = GOLDEN_PLATFORM / Path(name).stem
    if not gdir.exists():
        pytest.skip("no approved goldens yet: run python tests/approve_goldens.py")
    files = rendered(name, ("png", "pptx"))["files"]
    out = os.environ.get("DECK_ENGINE_GOLDEN_OUT")  # CI keeps the renders so a person can look at a diff
    if out:
        odir = Path(out) / Path(name).stem
        odir.mkdir(parents=True, exist_ok=True)
        for k, v in files.items():
            if k.startswith("slides/"):
                (odir / k.split("/")[1]).write_bytes(v)
    worst = []
    for g in sorted(gdir.glob("*.png")):
        new = files.get(f"slides/{g.name}")
        assert new is not None, f"slide {g.name} missing"
        worst.append((round(_diff(g.read_bytes(), new), 4), g.name))
    bad = [w for w in worst if w[0] > 0.012]
    assert not bad, f"slides changed beyond tolerance (mean abs diff): {bad}"


def test_exemplar_deck_renders_clean_and_panels_stack_notes_under_exhibits():
    from deck_engine import skills
    spec = json.loads(skills.EXEMPLARS.read_text(encoding="utf-8"))
    rep = engine.render(spec, formats=("html",))["report"]
    assert rep["fails"] == 0 and rep["warns"] == 0, [(s["i"] + 1, x["rule"], x["msg"]) for s in rep["slides"] for x in s["issues"]]
    doc, info = __import__("deck_engine.html", fromlist=["build"]).build(spec)
    first = info["slides"][0]["blocks"]          # KPI strip, three panels, takeaway band
    kinds = [b["type"] for b in first]
    assert sorted(kinds) == sorted(["kpis", "chart", "bullets", "chart", "bullets", "table", "bullets", "callout"])
    by = lambda t: [b["box"] for b in first if b["type"] == t]
    strip, take = by("kpis")[0], by("callout")[0]
    assert strip[1] == min(b["box"][1] for b in first) and strip[2] > 1700, "the KPI strip spans the top"
    assert take[1] == max(b["box"][1] for b in first), "the takeaway is the last band"
    (cx, cy, cw, ch), (nx, ny, nw, nh) = by("chart")[0], by("bullets")[0]
    assert nx == cx and ny > cy + ch - 1 and ch > nh, "notes sit under their exhibit and the exhibit is taller"
    assert by("chart")[1][0] > cx + cw - 1, "second panel is to the right"
    for s in info["slides"][:5]:                 # packed: no block is left with a starved box
        assert all(b["box"][3] >= 60 for b in s["blocks"]), s["i"]
    lead = info["slides"][3]["blocks"]           # a callout with at: top is the first band
    top = min(b["box"][1] for b in lead)
    assert [b for b in lead if b["type"] == "callout"][0]["box"][1] == top


def test_thin_rule_fires_on_a_dense_deck_only():
    slide = {"layout": "stack", "title": "Online sales doubled in two years to 4.1m", "source": "Example data",
             "blocks": [{"type": "chart", "chart": "column", "categories": ["2024", "2025", "2026"], "values": [2.0, 3.0, 4.1]}]}

    def rules(density):
        spec = {"kind": "deck", "meta": {"lang": "en"}, "style": {"pack": "consult", "density": density}, "slides": [slide]}
        return {x["rule"] for x in engine.render(spec, formats=("html",))["report"]["slides"][0]["issues"]}
    assert "thin" in rules("dense") and "thin" in rules("packed")
    assert "thin" not in rules("standard")


def test_branded_deck_has_native_logo_and_brand_theme():
    import base64
    from lxml import etree
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from conftest import make_logo_png
    from deck_engine import skills
    spec = json.loads(skills.EXEMPLARS.read_text(encoding="utf-8"))
    spec["style"]["brand"] = {"name": "Example Co", "accent": "#0052CC", "accent2": "#F2A900", "font": "Arial",
                              "logo": "data:image/png;base64," + base64.b64encode(make_logo_png()).decode()}
    res = engine.render(spec, formats=("pptx",))
    rep = res["report"]
    assert rep["fails"] == 0, [(s["i"] + 1, x["msg"]) for s in rep["slides"] for x in s["issues"] if x["severity"] == "fail"]
    logos = [f for f in rep["pptx_fallbacks"] if f["kind"] == "logo"]
    assert len(logos) == len(spec["slides"]), "one logo per slide, each listed (law 4)"
    prs = Presentation(io.BytesIO(res["files"]["deck.pptx"]))
    root = etree.fromstring(prs.slide_masters[0].part.part_related_by(RT.THEME).blob)
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    assert root.find(".//a:clrScheme/a:accent1/a:srgbClr", ns).get("val") == "0052CC"
    assert root.find(".//a:minorFont/a:latin", ns).get("typeface") == "Arial"
    pics = sum(1 for s in prs.slides for sh in s.shapes if sh.shape_type == 13)
    assert pics == len(rep["pptx_fallbacks"])


def _pictures(shapes):
    """Every picture on a slide, inside groups too."""
    n = 0
    for sh in shapes:
        if sh.shape_type == 6:  # group
            n += _pictures(sh.shapes)
        elif sh.shape_type == 13:
            n += 1
    return n


def test_photo_file_is_listed_per_slide():
    """Law 4: a cover photo given as a file is a picture, so it is in pptx_fallbacks on its slide."""
    spec = load("portfolio-matrix.json")
    spec["slides"][0]["image"] = {"src": "../assets/photos/parachute-sky.jpg", "licence": "CC0", "hero": True}
    res = engine.render(spec, formats=("pptx",), base_dir=str(ROOT / "examples"))
    prs = Presentation(io.BytesIO(res["files"]["deck.pptx"]))
    listed = {}
    for f in res["report"]["pptx_fallbacks"]:
        listed[f["slide"]] = listed.get(f["slide"], 0) + 1
    placed = {i + 1: _pictures(s.shapes) for i, s in enumerate(prs.slides)}
    assert placed[1] >= 1, "the cover photo is a picture"
    assert {k: v for k, v in placed.items() if v} == listed


@pytest.mark.parametrize("pack", ["huawei-red", "consult", "dark-ops", "cn-dashboard", "research", "cinematic-blue"])
def test_packed_pages_fit_in_every_deck_pack(pack):
    from deck_engine import skills
    spec = json.loads(skills.EXEMPLARS.read_text(encoding="utf-8"))
    spec["style"]["pack"] = pack
    rep = engine.render(spec, formats=("html",))["report"]
    assert rep["fails"] == 0, [(s["i"] + 1, x["msg"]) for s in rep["slides"] for x in s["issues"] if x["severity"] == "fail"]


# ---------------------------------------------------------------- a table cell must not cut its figure

def _site_table(cols, rows, layout="split"):
    return {"meta": {"title": "Cell clip test (fictional data)"}, "style": {"pack": "consult"},
            "slides": [{"layout": layout, "title": "Site A holds the most stock of any site in the network",
                        "source": "Fictional data.",
                        "blocks": [{"type": "chart", "chart": "column", "categories": ["A", "B", "C"],
                                    "series": [{"name": "Stock", "values": [5, 3, 2]}], "title": "Stock"},
                                   {"type": "table", "title": "Site capacity (kg)", "columns": cols, "rows": rows}]}]}


def test_a_cut_figure_in_a_table_cell_fails_governance():
    """Cells clip (fixed layout, overflow hidden): 123,456,789,012 used to show as 123,456,789 with 0 fails."""
    keys = ["c", "f", "u", "r", "a", "b", "d"]
    cols = [{"key": "s", "label": "Site"}] + [{"key": k, "label": k.upper(), "format": "num", "decimals": 0} for k in keys]
    rows = [dict({"s": "WH-NORTH-CENTRAL-01"}, **{k: 987654321098 - i for i, k in enumerate(keys)}),
            dict({"s": "WH-SOUTH-02"}, **{k: 876543210987 - i for i, k in enumerate(keys)})]
    spec = _site_table(cols, rows)
    rep = engine.render(spec, formats=("html",))["report"]
    cuts = [x["msg"] for s in rep["slides"] for x in s["issues"] if x["severity"] == "fail" and " cuts " in x["msg"]]
    assert rep["fails"] > 0 and cuts and "987,654,321,098" in cuts[0], cuts
    with pytest.raises(engine.QualityError):
        engine.render(spec, formats=("html",), strict=True)


def test_a_header_word_that_fits_gets_room_instead_of_a_cut():
    """WAREHOUSE in a narrow first column ran into the next header; the fit pass now widens it from spare room."""
    cols = [{"key": "w", "label": "Warehouse"}, {"key": "l", "label": "Load (kg)", "format": "bar", "decimals": 0, "width": 1.6},
            {"key": "s", "label": "Share (%)", "format": "num", "decimals": 1}, {"key": "c", "label": "Capacity (kg)", "format": "num", "decimals": 0},
            {"key": "p", "label": "Load (%)", "format": "num", "decimals": 1}, {"key": "r", "label": "Region"}]
    rows = [{"w": f"WH-{x}", "l": 88000 - 9000 * i, "s": 29.9 - 3 * i, "c": 90000 + 5000 * i, "p": 97.8 - 9 * i, "r": "North"}
            for i, x in enumerate("EACBD")]
    spec = _site_table(cols, rows, layout="auto")
    spec["slides"][0]["blocks"].insert(0, {"type": "kpis", "items": [{"label": "Total load", "value": "294,000 kg"},
                                                                     {"label": "Warehouses", "value": "5"}]})
    res = engine.render(spec, formats=("html", "pptx"))
    rep = res["report"]
    assert not [x["msg"] for s in rep["slides"] for x in s["issues"] if " cuts " in x["msg"] or x["rule"] == "min_font"], rep["slides"][0]["issues"]
    prs = Presentation(io.BytesIO(res["files"]["deck.pptx"]))
    tbl = next(sh.table for sh in prs.slides[0].shapes if sh.has_table)
    assert tbl.cell(0, 0).text == "WAREHOUSE"

def _offline_decks():
    """Every example deck that renders with no DMS, and the house and exemplar libraries."""
    out = []
    for f in sorted((ROOT / "examples").glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("kind", "deck") == "deck" and d.get("slides") and "data" not in d:
            out.append(f"examples/{f.name}")
    return out + ["deck_engine/house.json", "deck_engine/exemplars.json"]


@pytest.mark.parametrize("rel", _offline_decks())
def test_every_picture_is_listed_and_every_chart_is_native(rel):
    """Law 4 on every deck we ship: per slide, the pictures in the PPTX (groups included) are exactly the
    pptx_fallbacks entries for that slide, and each chart block is a native chart."""
    spec = json.loads((ROOT / rel).read_text(encoding="utf-8"))
    res = engine.render(spec, formats=("pptx",), base_dir=str((ROOT / rel).parent))
    prs = Presentation(io.BytesIO(res["files"]["deck.pptx"]))
    assert len(prs.slides) == len(spec["slides"])
    listed = {}
    for f in res["report"]["pptx_fallbacks"]:
        listed[f["slide"]] = listed.get(f["slide"], 0) + 1
    placed = {i + 1: _pictures(s.shapes) for i, s in enumerate(prs.slides)}
    assert {k: v for k, v in placed.items() if v} == listed, "pictures per slide against fallbacks per slide"
    for i, (s, ss) in enumerate(zip(prs.slides, spec["slides"])):
        native = sum(1 for sh in s.shapes if getattr(sh, "has_chart", False) and sh.has_chart)
        blocks = sum(1 for b in ss.get("blocks", []) if b.get("type") == "chart")
        assert native >= blocks, f"slide {i + 1}: {blocks} chart block(s), {native} native chart(s)"
