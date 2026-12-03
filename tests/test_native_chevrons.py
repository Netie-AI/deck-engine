"""Process chevrons are native shapes (T9): boxes cut to a chevron in the browser, CHEVRON and PENTAGON
auto shapes in PPTX, no picture. No browser here; the Chrome render and readback are in tests/test_render.py."""
import io

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.util import Emu

from deck_engine import diagrams, pptx_out
from deck_engine.style import resolve

ST = resolve({"pack": "hw-report"})
SPEC = {"diagram": "process", "steps": [{"label": "Intake", "items": ["Web form"]}, {"label": "Triage", "items": ["Rules"]},
                                        {"label": "Pay", "items": ["5 days"]}]}


def test_process_draws_no_svg_and_marks_each_head_with_its_shape():
    doc = diagrams.render(SPEC, 1500, 300, ST)
    assert "<svg" not in doc and 'data-x="pic"' not in doc
    assert doc.count('data-shape="pentagon"') == 1 and doc.count('data-shape="chevron"') == 2
    assert doc.count("clip-path:polygon(") == 3


def box(shape, tip=22, w=480, h=64):
    side = {"w": 0, "c": "rgba(0, 0, 0, 0)", "s": "none"}
    return {"kind": "box", "x": 100, "y": 100, "w": w, "h": h,
            "style": {"bg": "rgb(181, 51, 59)", "bgimg": False, "grad": None, "radius": 0, "borders": [side] * 4,
                      "opacity": 1, "shadow": None, "shape": shape, "tip": tip}}


def test_exporter_makes_native_chevrons_with_the_tip_depth():
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(1920 * 6350), Emu(1080 * 6350)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    for shape in ("pentagon", "chevron", None):
        pptx_out.add_box(slide, box(shape), ST)
    buf = io.BytesIO()
    prs.save(buf)
    shapes = list(Presentation(io.BytesIO(buf.getvalue())).slides[0].shapes)
    assert [s.auto_shape_type for s in shapes] == [MSO_SHAPE.PENTAGON, MSO_SHAPE.CHEVRON, MSO_SHAPE.RECTANGLE]
    assert abs(shapes[1].adjustments[0] - 22 / 64) < 0.01
    assert MSO_SHAPE_TYPE.PICTURE not in [s.shape_type for s in shapes]
