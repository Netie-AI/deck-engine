"""Tests for the 39 SVG primitives and PPTX Tier-N / Tier-P export in shapes.py."""
from __future__ import annotations

import hashlib
import io
import xml.etree.ElementTree as ET

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Emu

from deck_engine import browser as BR
from deck_engine import pptx_out, shapes, style

GOLDEN_HASHES = {
    "arc_ring_kpi": "f6031b818853a752",
    "half_gauge": "df8a315caad92bf2",
    "donut_segments": "5209785a3e628c10",
    "sparkline": "e9fec1d9aa4266bc",
    "mini_bars": "a7f891200d6ea155",
    "progress_pill": "32d766db6c343fb5",
    "chevron_flow": "4309e501481e78ee",
    "curved_connector": "4789fb2302e3da8b",
    "cycle_arrows": "8a2121c12aa4321e",
    "timeline_nodes": "99ad397358a147ad",
    "stairs": "595f3a030caf15ee",
    "rising_arrow": "33208650dce4dacd",
    "curly_brace": "92e57c646b3e1d40",
    "hub_spoke": "554e07b545d1bb0b",
    "orbit_rings": "34eb444b2fc6f7d8",
    "funnel": "14a5cf4acff17105",
    "pyramid": "95d6cbd449e9ad71",
    "matrix_2x2": "cc27346fe41f2846",
    "venn": "75de1cefdca48c9a",
    "isometric_stack": "8e2f02881b8af4aa",
    "ellipse_podium": "a826d1a9b57d6c34",
    "house_roof": "3539db19e2da8936",
    "pillar": "4a5b670e2f12ddb4",
    "tab_header": "eb3fc528d176e586",
    "ribbon_banner": "3bdf098a01c8f54b",
    "callout": "1af5cec1672c400e",
    "glass_card": "1f7153bf279a1847",
    "wave_band": "c09c5ff51fff65cc",
    "bleeding_circle": "a29811ddbf972bdb",
    "swoosh_arc": "8372ffc2253ae847",
    "blob": "ff8dc25fe98cae34",
    "gradient_mesh": "dd4710d13db500b5",
    "sunburst": "bfbea2646dac6362",
    "dot_grid": "001bec38b58bb1b6",
    "photo_circle": "2edc503c3f8c9402",
    "photo_wavy": "d6bccb2361d48a8e",
    "photo_slices": "7620428d02526fc7",
    "ridge_layers": "0d8341663eebb096",
    "skyline": "af12247de7701501",
}

EXPECTED_P = {
    "wave_band", "bleeding_circle", "swoosh_arc", "blob", "gradient_mesh",
    "sunburst", "dot_grid", "photo_wavy", "ridge_layers", "skyline",
}


def test_primitives_xml():
    assert len(shapes.PRIMITIVES) == 39
    for name, fn in shapes.PRIMITIVES.items():
        out = fn()
        root = ET.fromstring(out)
        assert root.tag.endswith("svg"), name
        assert "viewBox" in root.attrib, name
    for seeded in ("blob", "ridge_layers", "skyline"):
        fn = shapes.PRIMITIVES[seeded]
        s_a1 = fn(seed=shapes.seed_of("slide-3"))
        s_a2 = fn(seed=shapes.seed_of("slide-3"))
        s_b = fn(seed=shapes.seed_of("slide-4"))
        assert s_a1 == s_a2, seeded
        assert s_a1 != s_b, seeded


def test_gallery_golden():
    assert set(shapes.PRIMITIVES) == set(GOLDEN_HASHES)
    for name, fn in shapes.PRIMITIVES.items():
        digest = hashlib.sha256(fn().encode("utf-8")).hexdigest()[:16]
        assert digest == GOLDEN_HASHES[name], f"{name}: {digest} != {GOLDEN_HASHES[name]}"


def test_pptx_tiers_metadata_and_native_builders():
    assert set(shapes.PPTX_TIERS) == set(shapes.PRIMITIVES)
    p_set = {k for k, v in shapes.PPTX_TIERS.items() if v == "P"}
    n_set = {k for k, v in shapes.PPTX_TIERS.items() if v == "N"}
    assert p_set == EXPECTED_P
    assert len(n_set) == 29

    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    blank = prs.slide_layouts[6]
    for name in sorted(n_set):
        slide = prs.slides.add_slide(blank)
        ok = shapes.add_pptx_shape(slide, {"x": 80, "y": 80, "w": 360, "h": 220, "shape": {"name": name, "vw": 360, "vh": 220, "params": {}}})
        assert ok, f"Tier-N builder missing for {name}"
        assert len(slide.shapes) >= 1, name
        assert MSO_SHAPE_TYPE.PICTURE not in [s.shape_type for s in slide.shapes], name
    bio = io.BytesIO()
    prs.save(bio)
    reopened = Presentation(io.BytesIO(bio.getvalue()))
    assert len(reopened.slides) == 29


def test_browser_pptx_export_tiers():
    body = (
        shapes.embed("arc_ring_kpi", x=100, y=100, w=200, h=200, text="85%")
        + shapes.embed("bleeding_circle", x=1560, y=-60, w=520, h=300, layer="L1", bleed=True)
    )
    html_doc = f'<!doctype html><html><body style="margin:0"><section id="s0" class="slide" style="position:relative;width:1920px;height:1080px;overflow:hidden;background:#F7F2EE">{body}</section></body></html>'
    st = style.resolve({"pack": "huawei-dense"})
    with BR.session(scale=2) as page:
        BR.load(page, html_doc)
        pptx_bytes, fallbacks = pptx_out.export(page, {"slides": [{"layout": "custom"}]}, {}, st)
    assert len(fallbacks) == 1
    assert fallbacks[0]["prim"] == "bleeding_circle"
    prs = Presentation(io.BytesIO(pptx_bytes))
    pics = [s for s in prs.slides[0].shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
    non_pics = [s for s in prs.slides[0].shapes if s.shape_type != MSO_SHAPE_TYPE.PICTURE]
    assert len(pics) == 1
    assert len(non_pics) >= 3
