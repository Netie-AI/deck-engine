"""Smart picture fit: fill the slot without white bars, never crop more than SMART_CROP of the long side."""
from deck_engine import blocks as B


def test_close_ratio_fills_the_slot():
    fit, w, h, focus = B.fit_plan({}, 800, 450, (1600, 1000))   # 1.6 into 1.78: crops about 10%
    assert (fit, w, h) == ("cover", 800, 450)


def test_tall_screenshot_keeps_its_top_and_shrinks_the_box():
    fit, w, h, focus = B.fit_plan({"kind": "screenshot"}, 800, 450, (1000, 3000))
    assert fit == "cover" and h == 450 and w < 800
    assert focus == "50% 0%"
    # what is cropped is exactly SMART_CROP of the height
    shown_h = 1000 * h / w
    assert abs(1 - shown_h / 3000 - B.SMART_CROP) < 1e-6


def test_wide_panorama_crops_sides_and_lowers_the_box():
    fit, w, h, focus = B.fit_plan({}, 600, 600, (3000, 600))
    assert fit == "cover" and w == 600 and h < 600
    shown_w = 600 * w / h
    assert abs(1 - shown_w / 3000 - B.SMART_CROP) < 1e-6


def test_explicit_fit_is_kept():
    assert B.fit_plan({"fit": "contain"}, 800, 450, (1000, 3000))[0] == "contain"
    assert B.fit_plan({"fit": "cover"}, 800, 450, (1000, 3000))[1:3] == (800, 450)


def test_unknown_size_falls_back_to_cover():
    assert B.fit_plan({}, 800, 450, None) == ("cover", 800, 450, None)


def test_natural_size_reads_a_png_data_uri():
    import base64
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buf, "PNG")
    uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    assert B.natural_size(uri) == (40, 20)
    assert B.natural_size("data:image/svg+xml;base64,AAAA") is None
