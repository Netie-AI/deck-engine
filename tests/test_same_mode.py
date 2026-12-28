"""Exact same-mode: local vision fallback, fidelity, variations, learning, sharing, topics, needs.

Invented pictures and names only. No vision model. Store is tmp_path.
"""
import io
import json
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from deck_engine.studio import any_sample as A
from deck_engine.studio import deck_like as DL
from deck_engine.studio import same, same_fidelity as F
from deck_engine.studio import same_learn as L
from deck_engine.studio import same_see as V
from deck_engine.studio import same_vary as Y
from deck_engine.studio.work import brief as B

FIX = Path(__file__).parent / "fixtures" / "same"


def _png(draw, size=(960, 540), bg=(255, 255, 255)):
    im = Image.new("RGB", size, bg)
    draw(ImageDraw.Draw(im), im)
    o = io.BytesIO()
    im.save(o, "PNG")
    return o.getvalue()


def slide_png() -> bytes:
    """A wide slide: title bar, four columns, two cards. Fictional labels."""
    def paint(d, im):
        d.rectangle([0, 0, 960, 72], fill=(31, 78, 121))
        d.text((36, 22), "Old pump plan", fill=(255, 255, 255))
        d.rectangle([40, 120, 450, 280], fill=(217, 226, 243))
        d.rectangle([500, 120, 920, 280], fill=(245, 245, 245))
        for i, h in enumerate((90, 160, 70, 130)):
            x = 80 + i * 90
            d.rectangle([x, 430 - h, x + 50, 430], fill=(192, 0, 0))
            d.text((x + 8, 438), f"Q{i + 1}", fill=(34, 34, 34))
    return _png(paint)


def wide_pdf() -> bytes:
    o = io.BytesIO()
    c = canvas.Canvas(o, landscape((540, 960)))
    c.setFillColor(colors.HexColor("#1F4E79"))
    c.rect(0, 470, 960, 70, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 28)
    c.drawString(40, 490, "Old pump plan")
    c.setFillColor(colors.HexColor("#C00000"))
    for i, h in enumerate((80, 140, 60, 120)):
        c.rect(80 + i * 90, 80, 50, h, fill=1, stroke=0)
        c.setFillColor(colors.black)
        c.setFont("Helvetica", 12)
        c.drawCentredString(105 + i * 90, 60, f"Q{i + 1}")
        c.setFillColor(colors.HexColor("#C00000"))
    c.showPage()
    c.save()
    return o.getvalue()


def as_pdf(png: bytes) -> bytes:
    im = Image.open(io.BytesIO(png))
    w, h = im.size
    o = io.BytesIO()
    c = canvas.Canvas(o, pagesize=(w, h))
    c.drawImage(ImageReader(io.BytesIO(png)), 0, 0, width=w, height=h, preserveAspectRatio=True, mask="auto")
    c.showPage()
    c.save()
    return o.getvalue()


def _charts_in_pptx(blob: bytes) -> list[str]:
    kinds = []
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for n in z.namelist():
            if n.startswith("ppt/charts/") and n.endswith(".xml"):
                xml = z.read(n).decode("utf-8", "replace")
                if "c:ofPieChart" in xml or "c:pieChart" in xml:
                    kinds.append("pie")
                elif "c:barChart" in xml and 'barDir val="bar"' in xml:
                    kinds.append("bar")
                elif "c:barChart" in xml:
                    kinds.append("column")
                elif "c:lineChart" in xml:
                    kinds.append("line")
                elif "c:areaChart" in xml:
                    kinds.append("area")
                else:
                    kinds.append("chart")
                if "waterfall" in xml.lower() or "c:extLst" in xml:
                    pass
    return kinds


def _has_chart(blob: bytes) -> bool:
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        return any(n.startswith("ppt/charts/") and n.endswith(".xml") for n in z.namelist())


def test_local_page_reads_text_palette_regions_and_bars():
    s = V.page(slide_png(), (960, 540), lines=[
        {"text": "Old pump plan", "box": [36, 22, 400, 56], "size": 22, "color": "#FFFFFF", "bold": True},
        {"text": "Q1", "box": [88, 438, 130, 458], "size": 12, "color": "#222222", "bold": False},
        {"text": "Q2", "box": [178, 438, 220, 458], "size": 12, "color": "#222222", "bold": False},
        {"text": "Q3", "box": [268, 438, 310, 458], "size": 12, "color": "#222222", "bold": False},
        {"text": "Q4", "box": [358, 438, 400, 458], "size": 12, "color": "#222222", "bold": False},
    ])
    assert s["size"] == [960, 540]
    hexes = [p["hex"] for p in s["palette"]]
    assert any(h[1:3] < "40" for h in hexes)
    assert s["regions"] or s["charts"]
    assert s["align"]["cols"] >= 1
    text = V.prompt_of(s)
    assert "Old pump plan" in text and "Palette:" in text
    boxes = V.to_boxes(s)
    assert any(b.get("text") == "Old pump plan" for b in boxes)


def test_native_chart_waterfall_and_combo_keep_panel_unit_look():
    wf = V.native_chart({"kind": "waterfall", "categories": ["S", "A", "B", "E"],
                         "series": [{"name": "", "values": [10, 3, -2, 11]}], "totals": [0, 3],
                         "printed": True, "confidence": 1,
                         "unit": "m3", "look": {"gridlines": False, "labels": True}})
    assert wf and wf["chart"] == "waterfall" and wf["values"] == [10, 3, -2, 11]
    assert wf["panel"] is False and wf["unit"] == "m3" and wf["look"]["labels"] is True
    cb = V.native_chart({"kind": "combo", "categories": ["Q1", "Q2", "Q3"],
                         "printed": True, "confidence": 1,
                         "series": [{"name": "bars", "values": [1, 2, 3]},
                                    {"name": "line", "values": [2, 2, 4], "type": "line"}]})
    assert cb and cb["chart"] == "combo" and any(x.get("type") == "line" for x in cb["series"])
    assert cb["panel"] is False and "look" in cb
    assert V.native_chart({"kind": "column", "categories": ["A", "B"],
                           "series": [{"values": [1, 2]}]}) is None


def test_fidelity_identical_is_high_and_missing_vision_is_skipped():
    png = slide_png()
    got = F.score(png, png)
    assert got["score"] >= 85 and got["vision"] == "local"
    q = F.quality(png)
    assert q["ok"]
    skip = F.judge(png, png, None)
    assert skip["vision"] == "skipped" and skip["why"]
    assert F.skipped()["score"] is None and F.skipped()["notes"] == []


def test_quality_rejects_blank_overlap_overflow():
    white = _png(lambda d, im: None, bg=(255, 255, 255))
    black = _png(lambda d, im: None, bg=(0, 0, 0))
    assert F.quality(white)["ok"] is False and "blank" in F.quality(white)["fails"]
    assert F.quality(black)["ok"] is False
    overflow = {"slides": [{"layout": "canvas", "boxes": [{"x": -0.2, "y": 0, "w": 1.4, "h": 0.2, "text": "x"}]}]}
    assert "overflow" in F.quality(slide_png(), spec=overflow)["fails"]
    overlap = {"slides": [{"layout": "canvas", "boxes": [
        {"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.4, "text": "a"},
        {"x": 0.12, "y": 0.12, "w": 0.5, "h": 0.4, "text": "b"}]}]}
    assert "overlap" in F.quality(slide_png(), spec=overlap)["fails"]


def test_fidelity_loop_keeps_the_better_round_and_scores_every_page():
    sample = slide_png()
    worse = _png(lambda d, im: d.rectangle([0, 0, *im.size], fill=(200, 200, 200)))
    calls = []

    def write(notes):
        calls.append(list(notes))
        png = sample if len(calls) > 1 else worse
        return {"pngs": [png, png], "payload": {"round": len(calls)}, "out": b"x", "n": 2}

    got = F.repair_loop([sample, sample], write, see=None, rounds=3, target=85)
    assert got["ok"] and got["payload"]["round"] == 2
    assert got["fidelity"]["n"] == 2 and got["fidelity"]["score"] >= 85
    assert len(calls) >= 2 and any(calls[1])

    pages = F.compare_pages([sample, worse], [sample, sample], None, budget=12)
    assert pages["n"] == 2 and pages["worst"] == 2


def test_pdf_and_picture_rebuild_without_a_vision_model():
    name, blob, note = A.native("plan.pdf", wide_pdf(), see=False)
    assert name.endswith(".pptx")
    assert "观感核对已跳过" in note or "能改数字的图表" in note or "底图里" in note
    assert A.MAX_PAGES == 80 and A.VISION_BUDGET == 12
    pic, pptx, pnote = A.native("shot.png", slide_png(), "deck", see=False)
    assert pic.endswith(".pptx")
    assert "观感核对已跳过" in pnote or "能改数字的图表" in pnote or "底图里" in pnote


def test_background_drawing_note_when_chart_stays_in_ground(monkeypatch):
    """The 底图里 flag still fires when a chart is seen locally but not nativized."""
    seen = []

    def fake_native(c, lines):
        seen.append(c.get("kind"))
        return None

    monkeypatch.setattr(A, "_native", fake_native)
    monkeypatch.setattr(A, "VISION_BUDGET", 0)
    name, blob, note = A.native("bars.png", slide_png(), "deck", see=False)
    assert name.endswith(".pptx")
    if seen:
        assert "底图里" in note


def test_image_uri_labels_jpeg_and_png():
    jpeg = b"\xff\xd8\xff" + b"xxxx"
    png = b"\x89PNG\r\n\x1a\n" + b"xxxx"
    assert A._image_uri(jpeg).startswith("data:image/jpeg;base64,")
    assert A._image_uri(png).startswith("data:image/png;base64,")


def test_vision_budget_caps_see_calls(monkeypatch):
    calls = []

    def see(prompt, pics=None):
        calls.append(1)
        return '{"charts": [], "diagrams": []}'

    def fake_measured(p, base, n, see=None):
        if see:
            see("charts", [p["png"]])
        return {"layout": "canvas", "title": "t", "boxes": [{"x": 0.05, "y": 0.05, "w": 0.5, "h": 0.1, "text": " ", "size": 24}]}, 0, bool(see)

    pages = [{"png": b"x", "size": (960, 540), "digital": True} for _ in range(5)]
    monkeypatch.setattr(A, "VISION_BUDGET", 2)
    monkeypatch.setattr(A, "_measured", fake_measured)
    monkeypatch.setattr("deck_engine.engine.render", lambda spec, **k: {"files": {"deck.pptx": _tiny_pptx()}})
    monkeypatch.setattr(A, "_hint", lambda out, pages: out)
    out, how = A._deck(pages, lambda t: None, see)
    assert len(calls) == 2
    assert out


def _tiny_pptx() -> bytes:
    o = io.BytesIO()
    with zipfile.ZipFile(o, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>')
        z.writestr("ppt/slides/slide1.xml", "<p:sld/>")
    return o.getvalue()


def test_learn_type_and_style_are_separate_and_selectable(tmp_path):
    struct = [V.page(slide_png(), (960, 540), lines=[
        {"text": "Quarterly pump output", "box": [36, 22, 400, 56], "size": 22, "color": "#FFFFFF", "bold": True}])]
    run = {"at": 1, "sample": "plan", "request": "old pump plan deck"}
    sample = {"name": "ACME-Corp DTRB Huawei customer.png", "say": "1 page"}
    pages = [{"title": "Quarterly pump output", "role": "cover", "charts": struct[0].get("charts"), "tables": []}]
    got = L.remember(tmp_path, "p" * 12, run, sample, pages, struct)
    assert got["type"]["class"] == "type" and got["style"]["class"] == "style"
    assert got["type"]["id"] != got["style"]["id"]
    assert "acme" not in got["type"]["zh"].lower()
    assert "huawei" not in (got["topic"] or "")
    ids = {k["id"]: k for k in L.kinds(tmp_path)}
    assert got["type"]["id"] in ids and ids[got["type"]["id"]]["class"] == "type"
    n = L.needs_of(tmp_path, got["type"]["id"])
    assert n["ideas"] and n["sources"]
    assert "封面1" not in (n["ideas"][0].get("zh") or "")
    assert "Quarterly" in (n["ideas"][0].get("zh") or "") or "pump" in (n["ideas"][0].get("zh") or "").lower()
    pick = L.match_text(tmp_path, f"按「{got['type']['zh']}」做一份胶片")
    assert pick and pick["id"] == got["type"]["id"]
    en = L.match_text(tmp_path, f'Using "{got["type"]["zh"]}", make a deck')
    assert en and en["id"] == got["type"]["id"]
    ap = L.apply_pick(tmp_path, got["type"]["id"])
    assert ap["id"] == got["type"]["id"] and ap["class"] == "type" and ap["guide"]
    sty = L.apply_pick(tmp_path, got["style"]["id"])
    assert sty["class"] == "style" and "palette" in (sty.get("look") or {})


def test_topic_from_content_not_filename_and_groups_later_decks(tmp_path):
    sample_a = {"name": "Q3-pump-review.png", "say": ""}
    sample_b = {"name": "pump-plan.png", "say": ""}
    pages = [{"title": "Pump output by quarter", "role": "cover"}, {"title": "Open items", "role": "page"}]
    struct = [{"texts": [{"text": "Pump output by quarter", "size": 28, "box": [10, 10, 400, 50]}], "palette": [{"hex": "#1F4E79", "share": 0.2}]}]
    a = L.remember(tmp_path, "a" * 12, {"at": 1, "sample": "a", "request": "quarterly pump review"}, sample_a, pages, struct)
    b = L.remember(tmp_path, "b" * 12, {"at": 2, "sample": "b", "request": "quarterly pump review with a table"}, sample_b,
                   pages + [{"title": "Cost table", "role": "table"}], struct + [{"texts": [{"text": "Cost table", "size": 24, "box": [10, 10, 200, 40]}]}])
    assert a["topic"] == b["topic"]
    assert "q3" not in a["topic"]
    assert a["type"]["id"] == b["type"]["id"]
    k = next(x for x in L.kinds(tmp_path) if x["id"] == a["type"]["id"])
    assert k["pages"] >= 3
    topics = {t["slug"]: t for t in L.topics(tmp_path)}
    assert a["topic"] in topics and len(topics[a["topic"]]["runs"]) == 2


def test_papers_kind_cache_sees_rewrite_with_same_mtime(tmp_path):
    from deck_engine.studio.cases import papers as P
    from deck_engine.studio.cases import desk
    d = tmp_path / "cases" / "kinds" / "k1"
    d.mkdir(parents=True)
    desk._write(d / "kind.json", {"id": "k1", "zh": "one", "pages": [1, 2], "class": "type", "origin": "same"})
    P._kind.cache_clear()
    assert len(P.kind("k1", tmp_path)["pages"]) == 2
    desk._write(d / "kind.json", {"id": "k1", "zh": "one", "pages": [1, 2, 3], "class": "type", "origin": "same"})
    P._kind.cache_clear()
    assert len(P.kind("k1", tmp_path)["pages"]) == 3


def test_export_install_includes_skill_and_strips_names(tmp_path):
    sample = {"name": "ACME-Corp DTRB Huawei customer.png", "say": ""}
    pages = [{"title": "Quarterly pump output", "role": "cover"}]
    struct = [{"texts": [{"text": "Quarterly pump output", "size": 28, "box": [10, 10, 400, 50]}],
               "palette": [{"hex": "#1F4E79", "share": 0.2}]}]
    got = L.remember(tmp_path, "c" * 12, {"at": 1, "sample": "plan", "request": "pump review"}, sample, pages, struct)
    out = tmp_path / "pack.zip"
    rec = L.export_kind(tmp_path, got["type"]["id"], out)
    assert out.is_file() and rec["kinds"] and rec.get("skill")
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert any(n.endswith("kind.json") for n in names)
        assert any(n.endswith("SKILL.md") and n.startswith("skills/") for n in names)
        raw = "\n".join(z.read(n).decode("utf-8", "replace") for n in names)
        assert "ACME" not in raw and "Huawei" not in raw and "customer.png" not in raw
        assert ".png" not in raw.lower()
    other = tmp_path / "other"
    other.mkdir()
    inst = L.install_kind(other, out.read_bytes())
    assert inst["kinds"]["installed"], inst
    assert inst["skills"]["installed"], inst


def test_selecting_learned_type_in_brief_sets_kind(tmp_path):
    sample = {"name": "plan.png", "say": ""}
    pages = [{"title": "Quarterly pump output", "role": "cover"}]
    struct = [{"texts": [{"text": "Quarterly pump output", "size": 28, "box": [10, 10, 400, 50]}],
               "palette": [{"hex": "#1F4E79", "share": 0.2}]}]
    got = L.remember(tmp_path, "d" * 12, {"at": 1, "sample": "plan", "request": "pump"}, sample, pages, struct)
    b = B.understand(f"按「{got['type']['zh']}」做一份胶片", [], [], tmp_path)
    assert b["kind"] == got["type"]["id"]
    sty = L.remember(tmp_path, "e" * 12, {"at": 2, "sample": "plan", "request": "pump"}, sample, pages, struct)
    b2 = B.understand(f"按「{sty['style']['zh']}」做一份胶片", [], [], tmp_path)
    assert b2.get("look") and b2["look"].get("palette")


def test_variations_are_model_designed_not_flips():
    import pytest
    from deck_engine.studio import same_design as D
    struct = V.page(slide_png(), (960, 540), lines=[
        {"text": "Old pump plan", "box": [36, 22, 400, 56], "size": 28, "color": "#FFFFFF", "bold": True}])
    with pytest.raises(D.DesignError):
        Y.specs(struct, n=3, ask=None)

    def boom(prompt, pics=None):
        raise RuntimeError("429 rate limit")
    with pytest.raises(D.DesignError, match="429"):
        Y.specs(struct, n=3, ask=boom)

    def ask(prompt, pics=None):
        return {"slides": [
            {"layout": "canvas", "title": "A", "style_pack": "consult",
             "boxes": [{"x": 0.05, "y": 0.05, "w": 0.9, "h": 0.14, "text": "North pump", "size": 28}]},
            {"layout": "canvas", "title": "B", "style_pack": "hw-report",
             "boxes": [{"x": 0.20, "y": 0.30, "w": 0.55, "h": 0.40, "text": "East pump", "size": 22}]},
            {"layout": "canvas", "title": "C", "style_pack": "editorial",
             "boxes": [{"x": 0.10, "y": 0.70, "w": 0.80, "h": 0.18, "text": "West pump", "size": 18}]},
        ]}

    seen = []
    def ask_content(prompt, pics=None):
        seen.append(prompt)
        return ask(prompt, pics)
    Y.specs(struct, n=1, ask=ask_content, content={"request": "North pump Q3"})
    assert "North pump Q3" in seen[0]

    slides = Y.specs(struct, n=3, ask=ask)
    assert len(slides) == 3
    assert {s["pack"] for s in slides} == {"consult", "hw-report", "editorial"}
    xs = [s["boxes"][0]["x"] for s in slides]
    assert xs != [round(1 - x - s["boxes"][0]["w"], 3) for s, x in zip(slides, xs)]

    def render(spec):
        png = _png(lambda d, im: (d.rectangle([0, 0, *im.size], fill=(31, 78, 121)),
                                  d.text((40, 40), spec["slides"][0]["boxes"][0]["text"], fill=(255, 255, 255))))
        return {"files": {"slides/01.png": png, "deck.pptx": _tiny_pptx()}}

    rows = Y.make(struct, n=3, ask=ask, render=render)
    assert len(rows) == 3 and all(r["ok"] and r.get("pptx") for r in rows)
    assert Y.pick(rows, 2)["i"] == 2

    def blank_ask(prompt, pics=None):
        return {"slides": [{"layout": "canvas", "boxes": [{"x": 0, "y": 0, "w": 1, "h": 1, "text": " "}]}]}

    def blank_render(spec):
        return {"files": {"slides/01.png": _png(lambda d, im: None, bg=(255, 255, 255)), "deck.pptx": _tiny_pptx()}}

    assert Y.make(struct, n=1, ask=blank_ask, render=blank_render) == []


def test_add_sample_stores_pages_for_picture_and_pdf(tmp_path):
    s = same.add_sample(tmp_path, "shot.png", slide_png(), "deck")
    assert s["kind"] == "deck" and s.get("has_struct")
    meta = json.loads((tmp_path / "same" / "samples" / s["id"] / "sample.json").read_text("utf-8"))
    assert meta.get("struct") and (tmp_path / "same" / "samples" / s["id"] / "page.png").is_file()
    assert (tmp_path / "same" / "samples" / s["id"] / "pages" / "p01.png").is_file()
    p = same.add_sample(tmp_path, "plan.pdf", wide_pdf(), "deck")
    pmeta = json.loads((tmp_path / "same" / "samples" / p["id"] / "sample.json").read_text("utf-8"))
    assert pmeta.get("has_struct") and pmeta.get("struct")
    assert (tmp_path / "same" / "samples" / p["id"] / "pages" / "p01.png").is_file()


def test_leaks_gate_keeps_new_keys():
    from deck_engine.studio.cases import share
    assert "sources" in share.KEYS and "class" in share.KEYS and "topic" in share.KEYS


# ------------------------------------------------------------------ attached synthetic slides

def _fix(name: str) -> bytes:
    return (FIX / name).read_bytes()


def test_see_column_chart_no_false_table():
    s = V.page(_fix("column.png"))
    assert not s["tables"]
    for c in s["charts"]:
        assert c.get("printed") and c.get("confidence", 0) >= 0.8
        cats = c.get("categories") or []
        assert cats and not all(x == str(i) for i, x in enumerate(cats, 1))


def test_see_cards_not_a_table():
    s = V.page(_fix("cards.png"))
    assert not s["tables"]
    cards = [r for r in s["regions"] if r.get("kind") in ("card", "panel", "band")]
    assert len([r for r in cards if r.get("kind") == "card"]) >= 3


def test_see_flow_steps_and_connectors():
    s = V.page(_fix("flow.png"))
    panels = [r for r in s["regions"] if r.get("kind") in ("card", "panel")]
    assert len(panels) >= 3
    assert len(s.get("connectors") or []) >= 2
    text = V.prompt_of(s)
    assert "CONNECTOR" in text


def test_see_table_cells_from_ocr():
    s = V.page(_fix("table.png"))
    assert s["tables"]
    t = s["tables"][0]
    assert t["rows"] >= 3 and t["cols"] >= 3
    flat = " ".join(" ".join(row) for row in (t.get("cells") or []))
    assert any(w in flat for w in ("Risk", "Owner", "Supply", "Ann"))


def test_see_waterfall_signed_values():
    s = V.page(_fix("waterfall.png"))
    wfs = [c for c in s["charts"] if c["kind"] == "waterfall"]
    for c in wfs:
        assert c.get("printed")
        vals = (c.get("series") or [{}])[0].get("values") or []
        assert vals and all(isinstance(v, (int, float)) for v in vals)


def test_see_combo_has_line_series():
    s = V.page(_fix("combo.png"))
    for c in s["charts"]:
        assert c.get("printed")
        if c["kind"] == "combo":
            series = c.get("series") or []
            assert len(series) >= 2 and any(x.get("type") == "line" for x in series)


def test_see_noise_is_not_a_table():
    rng = Image.new("RGB", (640, 360))
    px = rng.load()
    for y in range(360):
        for x in range(640):
            px[x, y] = ((x * 13 + y * 7) % 256, (x * 5) % 256, (y * 11) % 256)
    o = io.BytesIO()
    rng.save(o, "PNG")
    s = V.page(o.getvalue())
    assert not s["tables"]


def test_of_pdf_page_is_live():
    from deck_engine import pdfread
    blob = as_pdf(_fix("cards.png"))
    doc = pdfread.open_pdf(blob)
    with doc:
        s = V.of_pdf_page(doc[0])
    assert s.get("regions") or s.get("texts") or s.get("palette")


def test_native_rebuilds_use_printed_or_skip():
    for name in ("waterfall.png", "combo.png", "column.png", "wf_real.png"):
        png = _fix(name)
        block = V.chart_from_crop(png) or (V.page(png).get("charts") or [None])[0]
        native = V.native_chart(block) if block else None
        if native:
            assert block.get("printed")
            name2, blob, note = A.native(name, png, "deck", see=False)
            assert name2.endswith(".pptx")
            assert _has_chart(blob)
        else:
            name2, blob, note = A.native(name, png, "deck", see=False)
            assert name2.endswith(".pptx")
            assert not _has_chart(blob) or "底图里" in note or "观感核对已跳过" in note


def test_picture_of_chart_crop_becomes_native_only_when_printed():
    png = _fix("column.png")
    got = V.chart_from_crop(png)
    if got:
        assert got.get("printed")
        assert V.native_chart(got)


def test_quality_rejects_no_text_overlap_clipped():
    band = _png(lambda d, im: d.rectangle([0, 0, im.size[0], 90], fill=(180, 30, 40)))
    q = F.quality(band, struct={"texts": [], "ocr": "local", "charts": [], "tables": [],
                                "palette": [{"hex": "#FFFFFF", "share": 0.8}, {"hex": "#B41E28", "share": 0.2}]})
    assert q["ok"] is False and "no_text" in q["fails"]
    png = slide_png()
    overlap = {"texts": [
        {"text": "Hello there", "box": [10, 10, 400, 50], "size": 24},
        {"text": "On top of it", "box": [20, 12, 410, 52], "size": 24}],
        "palette": [{"hex": "#FFFFFF", "share": 1}]}
    assert "overlap" in F.quality(png, struct=overlap)["fails"]
    clipped = {"texts": [{"text": "A title that is cut off", "box": [10, 10, 958, 50], "size": 28}],
               "palette": [{"hex": "#FFFFFF", "share": 1}]}
    assert "clipped" in F.quality(png, struct=clipped)["fails"]


def test_write_best_replaces_last_round(tmp_path, monkeypatch):
    (tmp_path / "out.pptx").write_bytes(b"LAST")
    (tmp_path / "p01.jpg").write_bytes(b"old")
    monkeypatch.setattr(same, "_previews", lambda rd, ext, blob: 1)
    n = same._write_best(tmp_path, b"BEST", 2)
    assert (tmp_path / "out.pptx").read_bytes() == b"BEST"
    assert not (tmp_path / "p01.jpg").exists()
    assert n == 1


def test_learn_uses_request_and_llm(tmp_path):
    d = L.derive([{"texts": [{"text": "Three priorities", "size": 28, "box": [10, 10, 200, 40]}]}],
                 [{"title": "Three priorities"}], "quarterly store operations review")
    assert "quarterly" in d["topic"]
    asks = " ".join(w.get("ask") or "" for s in d["sources"] for w in s.get("where") or [])
    assert "quarterly store" in asks
    def ask(prompt):
        return {"topic": "pump-ops", "zh": "泵运行回顾", "en": "Pump ops",
                "ideas": [{"zh": "产量", "en": "output", "tell": "quarterly output"}],
                "sources": [{"zh": "产量表", "en": "output table", "ask": "the quarterly pump output table"}]}
    got = L.derive([{"texts": [{"text": "Three priorities", "size": 28, "box": [10, 10, 200, 40]}]}],
                   [{"title": "Three priorities"}], "quarterly pump review", ask)
    assert got["ideas"][0]["zh"] == "产量"
    assert any("产量表" in (s.get("zh") or "") or "output table" in (s.get("en") or "") for s in got["sources"])


def test_style_names_distinct_from_bg_and_accent(tmp_path):
    dark = [{"palette": [{"hex": "#121626", "share": 0.6}, {"hex": "#F08C28", "share": 0.2}]}]
    cream = [{"palette": [{"hex": "#FAF6EC", "share": 0.6}, {"hex": "#7846AA", "share": 0.2}]}]
    a = L.save_style(tmp_path, {}, dark, "t")
    b = L.save_style(tmp_path, {}, cream, "t")
    assert a["zh"] != b["zh"]
    assert "深色底" in a["zh"]
    assert "橙色" in a["zh"] or "红色" in a["zh"]
    assert "米色底" in b["zh"] or "浅底" in b["zh"]


def test_pick_vary_applies_to_the_sample(tmp_path, monkeypatch):
    s = same.add_sample(tmp_path, "shot.png", slide_png(), "deck")
    d = tmp_path / "same" / "samples" / s["id"]
    v = d / "vary"
    v.mkdir()
    pptx = _tiny_pptx()
    (v / "01.pptx").write_bytes(pptx)
    same._write(v / "vary.json", {"items": [{"i": 1, "ok": True}], "picked": None})
    had_src = (d / "sample.pptx").is_file()
    if had_src:
        old = (d / "sample.pptx").read_bytes()
    fresh = _png(lambda d, im: d.rectangle([0, 0, 80, 80], fill=(9, 9, 9)))
    monkeypatch.setattr(same, "_shots", lambda name, blob: ([fresh], [{"texts": [{"text": "New look", "box": [0, 0, 40, 20]}]}]))
    rec = same.pick_vary(tmp_path, s["id"], 1)
    assert rec["picked"] == 1 and rec["applied"]
    assert (d / "sample.pptx").read_bytes() == pptx
    if had_src:
        assert (d / "sample.orig.pptx").is_file()
        assert (d / "sample.orig.pptx").read_bytes() == old
    assert (d / "page.png").read_bytes() == fresh
    m = same._read(d / "sample.json", {})
    assert (m.get("struct") or [{}])[0].get("texts")


def _held(name: str) -> bytes:
    return (FIX / "heldout" / name).read_bytes()


def test_heldout_line_chart_is_not_a_guessed_column():
    s = V.page(_held("line_chart.png"))
    assert not any(c.get("kind") in ("column", "waterfall", "hbar") for c in s["charts"])


def test_heldout_mixed_layout_does_not_invent_waterfall():
    s = V.page(_held("mixed_layout.png"))
    assert not any(c.get("kind") == "waterfall" for c in s["charts"])
    for c in s["charts"]:
        assert c.get("printed") and float(c.get("confidence") or 0) >= 0.8
        if c["kind"] == "hbar":
            vals = (c.get("series") or [{}])[0].get("values") or []
            assert set(vals) <= {75.0, 55.0, 95.0, 40.0, 75, 55, 95, 40}


def test_heldout_chinese_cards_connectors_are_few():
    s = V.page(_held("chinese_cards.png"))
    assert len(s.get("connectors") or []) <= 6
    cards = [r for r in s["regions"] if r.get("kind") in ("card", "panel")]
    assert len(cards) >= 4


def test_heldout_dark_columns_no_guessed_values():
    s = V.page(_held("dark_columns.png"))
    for c in s["charts"]:
        assert c.get("printed")
        vals = (c.get("series") or [{}])[0].get("values") or []
        assert 325 not in vals and 355 not in vals
        if len(vals) == 6:
            assert [float(v) for v in vals] == [42.0, 65.0, 38.0, 71.0, 55.0, 80.0]


def test_synth_heldout_never_guesses_chart_numbers():
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from same_synth import many
    for png, truth in many(12, seed=7):
        s = V.page(png)
        for c in s["charts"]:
            assert c.get("printed") and float(c.get("confidence") or 0) >= 0.8
            vals = (c.get("series") or [{}])[0].get("values") or []
            if truth.get("values") and c["kind"] in ("column", "hbar") and len(vals) == len(truth["values"]):
                assert [float(v) for v in vals] == [float(v) for v in truth["values"]]
        if truth["kind"] == "mixed":
            assert not any(c.get("kind") == "waterfall" for c in s["charts"])
        if truth["kind"] == "cards":
            assert len(s.get("connectors") or []) <= 8


def test_structured_slot_becomes_readable_text():
    pr = DL.Proof([{"id": "H1", "text": "Loaf sales rose this spring", "when": "", "src": ["L1"]}],
                  {"L1": "Loaf sales rose this spring"}, "en")
    raw = "[{'look': 'heading', 'text': 'LOAF SALES', 'src': ['H1']}]"
    it = DL._items(raw)
    assert it and it[0].get("text") == "LOAF SALES"
    assert it[0].get("src") == ["H1"]
    assert pr.ok(it[0]["text"], it[0].get("src"), "t3")
    dropped = DL._items("not a list")
    assert dropped[0]["text"] == "not a list"


def test_derived_figure_keeps_plus_47k_and_rejects_invented_gbp():
    facts = [{"id": "H1", "text": "sales 412,000 this spring", "when": "", "src": ["L1"]},
             {"id": "H2", "text": "365,000 last year", "when": "", "src": ["L2"]}]
    lines = {"L1": "sales 412,000 this spring", "L2": "365,000 last year"}
    pr = DL.Proof(facts, lines, "en")
    assert pr.ok("+47k", ["H1", "H2"], "cover")
    pr2 = DL.Proof(facts, lines, "en")
    assert pr2.ok("Total sales (GBP)", ["H1"], "kpi") is False
    assert any("GBP" in (x.get("why") or "") for x in pr2.off)
    pr3 = DL.Proof(facts, lines, "en")
    assert pr3.ok("RM412,000", ["H1"], "kpi") is False
    pr4 = DL.Proof(facts, lines, "en")
    assert pr4.ok("$412,000", ["H1"], "kpi") is False
    small = DL.Proof([{"id": "H1", "text": "30 then 40", "when": "", "src": ["L1"]}],
                     {"L1": "30 then 40"}, "en")
    assert small.ok("70", ["H1"], "kpi") is False


def test_title_fits_inside_its_region():
    from pptx import Presentation
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    shape = sl.shapes.add_textbox(Inches(0.6), Inches(0.45), Inches(8.2), Inches(0.55))
    tf = shape.text_frame
    tf.word_wrap = False
    run = tf.paragraphs[0].add_run()
    run.text = "Was"
    run.font.size = Pt(28)
    r = (43.2, 32.4, 590.4, 39.6, 590.4)
    x = DL.Slot("t1", "text", shape, r,
                looks={"a": {"size": 28, "air": (1.0, 0.0, 0.0), "bullet": False}},
                order=["a"], room=39.6)
    x.wide, x.scale, x.vertical, x.trim = 590.4, 1.0, False, 0
    long = "Loaf sales and revenue grew across all three bakery locations"
    DL._fill_text(shape, x, [{"look": "a", "text": long}])
    bp = shape.text_frame._txBody.find(DL.A + "bodyPr")
    assert bp is not None and bp.get("wrap") == "square"
    sizes = [rn.font.size.pt for p in shape.text_frame.paragraphs for rn in p.runs if rn.font.size]
    assert sizes
    k = min(sizes) / 28.0
    assert DL.fits(x, [{"look": "a", "text": long}], k) <= 1.15


def test_fidelity_flags_empty_title_region_and_overlap():
    sample = slide_png()
    empty = _png(lambda d, im: d.rectangle([0, 0, *im.size], fill=(20, 40, 80)))
    sa = {"texts": [{"text": "Visitors rose every quarter", "box": [40, 30, 700, 80], "size": 28}],
          "size": [960, 540], "regions": [{"box": [40, 30, 700, 80], "kind": "band"}]}
    rb = {"texts": [], "size": [960, 540], "regions": [{"box": [40, 30, 700, 80], "kind": "band"}]}
    faults = F.layout_faults(sa, rb)
    assert "missing_title" in faults and "empty_region" in faults
    fid = F.score(sample, empty, sa, rb)
    assert "missing_title" in fid["differences"]
    pages = F.compare_pages([sample], [empty])
    assert pages.get("ok") is False
    assert pages.get("layout")
    overlap = {"texts": [
        {"text": "Hello there", "box": [10, 10, 400, 50], "size": 24},
        {"text": "On top of it", "box": [20, 12, 410, 52], "size": 24}],
        "size": [960, 540]}
    assert "overlap" in F.layout_faults(sa, overlap)
    words_elsewhere = {"texts": [{"text": "Visitors rose every quarter", "box": [20, 400, 200, 430], "size": 16}],
                       "size": [960, 540]}
    assert "missing_title" not in F.layout_faults(sa, words_elsewhere)
    split = {"texts": [
        {"text": "Visitors", "box": [40, 30, 120, 50], "size": 28},
        {"text": "rose every quarter", "box": [130, 30, 400, 50], "size": 28}],
        "size": [1920, 1080]}
    assert "missing_title" not in F.layout_faults(sa, split)


def test_title_match_ignores_case_and_punctuation():
    sa = {"texts": [{"text": "North Creamery peaked in May", "box": [40, 30, 700, 80], "size": 28}],
          "size": [960, 540]}
    rb = {"texts": [{"text": "north creamery peaked in may.", "box": [40, 400, 700, 430], "size": 16}],
          "size": [960, 540]}
    assert "missing_title" not in F.layout_faults(sa, rb)
    sa2 = {"texts": [{"text": "Three proposals for members", "box": [40, 30, 700, 80], "size": 28}],
           "size": [960, 540]}
    rb2 = {"texts": [{"text": "THREE PROPOSALS FOR MEMBERS!", "box": [20, 20, 400, 50], "size": 18}],
           "size": [960, 540]}
    assert "missing_title" not in F.layout_faults(sa2, rb2)


def test_rebuild_title_need_not_keep_sample_words():
    sa = {"texts": [
        {"text": "Visitors rose every quarter", "box": [40, 30, 700, 80], "size": 28},
        {"text": "North Creamery 81.5%", "box": [40, 90, 400, 130], "size": 20},
        {"text": "South Creamery 74%", "box": [420, 90, 780, 130], "size": 20}],
          "size": [960, 540]}
    rb = {"texts": [{"text": "May peaked at both creameries", "box": [40, 30, 700, 80], "size": 28}],
          "size": [960, 540]}
    assert "missing_title" not in F.layout_faults(sa, rb)
    rb2 = {"texts": [{"text": "North Orchard led all of Q2", "box": [40, 30, 700, 80], "size": 24}],
           "size": [960, 540]}
    assert "missing_title" not in F.layout_faults(sa, rb2)
    empty = {"texts": [{"text": "a footnote", "box": [40, 400, 200, 430], "size": 12}],
             "size": [960, 540]}
    assert "missing_title" in F.layout_faults(sa, empty)


def test_quality_no_text_even_when_ocr_is_none():
    band = _png(lambda d, im: d.rectangle([0, 0, im.size[0], 90], fill=(180, 30, 40)))
    q = F.quality(band, struct={"texts": [], "ocr": "none", "charts": [], "tables": [],
                                "palette": [{"hex": "#FFFFFF", "share": 0.8}, {"hex": "#B41E28", "share": 0.2}]})
    assert q["ok"] is False and "no_text" in q["fails"]
    overlap_png = _png(lambda d, im: (d.text((10, 10), "Title line", fill=(0, 0, 0)),
                                      d.text((12, 12), "On top of it", fill=(20, 20, 20))))
    two = {"texts": [
        {"text": "Title line", "box": [10, 10, 400, 50], "size": 24},
        {"text": "On top of it", "box": [12, 12, 410, 52], "size": 24}],
           "ocr": "local", "charts": [], "tables": [],
           "palette": [{"hex": "#FFFFFF", "share": 1}]}
    assert "overlap" in F.quality(overlap_png, struct=two)["fails"]


def test_picture_pdf_falls_back_to_ocr():
    from deck_engine import pdfread
    blob = as_pdf(_fix("cards.png"))
    doc = pdfread.open_pdf(blob)
    with doc:
        s = V.of_pdf_page(doc[0])
    assert s.get("texts") or s.get("regions")
    if s.get("texts"):
        blob_txt = " ".join(t.get("text") or "" for t in s["texts"])
        assert blob_txt.strip()


def test_partial_series_is_not_nativized():
    box = [100, 80, 700, 400]
    lines = [{"text": str(v), "box": [120 + i * 90, 410, 170 + i * 90, 430]}
             for i, v in enumerate([42, 65, 38, 71, 55, 80])]
    assert A._series_short(box, [65, 71, 80], lines)
    assert not A._series_short(box, [42, 65, 38, 71, 55, 80], lines)
    name, out, _note = A.native("dark.pdf", as_pdf(_held("dark_columns.png")), "deck", see=False)
    assert name.endswith(".pptx")
    if _has_chart(out):
        xmls = []
        with zipfile.ZipFile(io.BytesIO(out)) as z:
            xmls = [z.read(n).decode("utf-8", "replace") for n in z.namelist()
                    if n.startswith("ppt/charts/") and n.endswith(".xml")]
        for xml in xmls:
            pts = xml.count("<c:pt ")
            assert pts != 3


def test_vary_passes_request_content(tmp_path, monkeypatch):
    s = same.add_sample(tmp_path, "shot.png", slide_png(), "deck")
    seen = {}

    def fake_make(struct, n, ask, render, content):
        seen["content"] = content
        return [{"i": 1, "ok": True, "png": slide_png(), "pptx": _tiny_pptx(), "spec": {}}]

    monkeypatch.setattr(Y, "make", fake_make)
    monkeypatch.setattr(same.ai, "ready", lambda: (True, ""))
    rec = same.vary_sample(tmp_path, s["id"], n=1, seed=1, content={"request": "spring loaf review"},
                           render=lambda spec: {})
    assert seen.get("content", {}).get("request") == "spring loaf review"
    assert rec.get("items")


def test_learn_without_model_uses_request_and_cjk_topic():
    d = L.derive([{"texts": []}], [{"title": "page 1"}], "季度门店运营回顾")
    assert d["topic"].startswith("zh-")
    assert d["topic"] != "topic"
    blob = " ".join((x.get("zh") or "") + " " + (x.get("tell") or "") for x in d["ideas"])
    assert "季度" in blob
    asks = " ".join(w.get("ask") or "" for s in d["sources"] for w in s.get("where") or [])
    assert "季度" in asks
    assert L.topic_of("季度门店运营回顾") == L.topic_of("季度门店运营回顾")


def test_style_same_look_is_not_stored_twice(tmp_path):
    pal = [{"palette": [{"hex": "#121626", "share": 0.6}, {"hex": "#F08C28", "share": 0.2}]}]
    a = L.save_style(tmp_path, {}, pal, "t")
    pal2 = [{"palette": [{"hex": "#131728", "share": 0.55}, {"hex": "#F08C28", "share": 0.25}]}]
    b = L.save_style(tmp_path, {}, pal2, "t")
    assert a["zh"] == b["zh"]
    assert a["id"] == b["id"]


def test_same_see_drops_unused_math_and_any():
    src = Path(V.__file__).read_text(encoding="utf-8")
    head = src.split("def page", 1)[0]
    assert "import math" not in head
    assert "typing import Any" not in src


def test_wrong_src_is_reanchored_to_the_fact_that_holds_the_figure():
    """Live A: 412,000 cited H7 (rating) while H3 held the sales total."""
    facts = [
        {"id": "H3", "text": "Spring sales 412,000 vs 365,000 last year", "when": "", "src": ["L3"]},
        {"id": "H7", "text": "Guest rating 4.7 / 5", "when": "", "src": ["L7"]},
    ]
    lines = {"L3": "Spring sales 412,000 vs 365,000 last year", "L7": "Guest rating 4.7 / 5"}
    pr = DL.Proof(facts, lines, "en")
    assert pr.ok("412,000", ["H7"], "cover")
    assert pr.ok("+13%", ["H7"], "cover")


def test_nested_list_string_inside_item_text_is_unpacked():
    """Live B page 4: {'text': \"[{'look': 'heading', 'text': '...'}]\"}."""
    raw = {"text": "[{'look': 'heading', 'text': 'Four ferry actions', 'src': ['H1']}]"}
    it = DL._items(raw)
    assert it and it[0].get("text") == "Four ferry actions"
    assert it[0].get("look") == "heading"
    shaped = DL._shape({"slots": {"t4": raw, "t1": "[{'look': 'a', 'text': 'Bluefin', 'src': ['H1']}]"}})
    assert shaped["slots"]["t4"][0]["text"] == "Four ferry actions"
    assert shaped["slots"]["t1"][0]["text"] == "Bluefin"


def test_sample_title_is_never_kept_and_filler_kpi_is_rejected():
    title = DL.Slot("t1", "text", None, (40, 40, 400, 40),
                    was=["Monthly visits climbed through spring"], order=["a"], cap=80)
    page = {"title": "t1", "n": 3, "slots": [title]}
    assert DL._keep_ok(title, page) is False
    rec = DL.Slot("t2", "text", None, (40, 80, 200, 24), was=["Recommendations"], order=["a"], cap=40)
    assert DL._keep_ok(rec, {"title": "t1", "n": 4})
    facts = [{"id": "H1", "text": "58,300 loaves baked this spring", "when": "", "src": ["L1"]},
             {"id": "H2", "text": "51,000 loaves last spring", "when": "", "src": ["L2"]}]
    lines = {"L1": "58,300 loaves baked this spring", "L2": "51,000 loaves last spring"}
    pr = DL.Proof(facts, lines, "en")
    assert pr.ok("2026", ["H1"], "kpi") is False
    assert pr.ok("Spring", ["H1"], "kpi") is False
    assert pr.ok("Q3 2026", ["H1"], "kpi") is False
    assert pr.ok("58,300", ["H1"], "kpi")
    assert pr.ok("Spring 2026 sales", ["H1"], "kpi") is False


def test_empty_slots_stay_empty_no_hand_written_filler():
    assert not hasattr(DL, "_fill_holes") and not hasattr(DL, "_from_facts") and not hasattr(DL, "_label_clash")
    chart = DL.Slot("g3", "chart", None, (40, 80, 500, 300),
                    looks={"plain": True, "labels": ["Apr", "May", "Jun"], "type": "column"},
                    was=[], order=[])
    title = DL.Slot("t1", "text", None, (40, 20, 600, 40),
                    was=["Old sample title about visits"], order=["a"], cap=80)
    page = {"n": 3, "title": "t1", "slots": [title, chart]}
    facts = [{"id": "H1", "text": "North mill packed 7800 then 8100 then 8900 crates", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    got = {"slots": {"t1": {"drop": True}, "g3": {"drop": True}}, "add": []}
    class S:
        W, H = 960, 540
    val, _fix = DL.prove(S(), page, got, pr, {}, False, {"title": "Crates rose"})
    assert val["slots"]["t1"][0]["text"] == "Crates rose"
    assert val["slots"]["g3"] == {"drop": True}
    blob = json.dumps(val)
    assert "7800" not in blob and "8100" not in blob


def test_quality_ocr_wrap_is_not_overlap_two_boxes_are():
    wrap = {"texts": [{"text": "close to the summer level.Winter openings on Fridays kept Q4",
                       "box": [80, 70, 260, 140], "size": 14}],
            "ocr": "local", "charts": [], "tables": [],
            "palette": [{"hex": "#FFFFFF", "share": 1}]}
    q = F.quality(slide_png(), struct=wrap)
    assert "overlap" not in q["fails"]
    two = {"texts": [
        {"text": "Hello there", "box": [10, 10, 400, 50], "size": 24},
        {"text": "On top of it", "box": [20, 12, 410, 52], "size": 24}],
           "ocr": "local", "charts": [], "tables": [],
           "palette": [{"hex": "#FFFFFF", "share": 1}]}
    assert "overlap" in F.quality(slide_png(), struct=two)["fails"]


def test_learn_ideas_are_more_than_page_titles_and_sources_are_once():
    d = L.derive([{"texts": [{"text": "Three priorities", "size": 28, "box": [10, 10, 200, 40]}]}],
                 [{"title": "Three priorities"}], "quarterly store operations review")
    assert d["ideas"][0]["zh"] != "Three priorities"
    blob = " ".join((x.get("zh") or "") + " " + (x.get("tell") or "") for x in d["ideas"])
    assert "quarterly" in blob.lower()
    assert all(len(s.get("where") or []) == 1 for s in d["sources"])
    asks = [(w.get("ask") or "").strip().lower() for s in d["sources"] for w in s.get("where") or []]
    assert asks and len(asks) == len(set(asks))


def test_series_short_counts_leftmost_value_and_category_labels():
    box = [100, 80, 700, 400]
    six = [{"text": str(v), "box": [110 + i * 90, 90, 160 + i * 90, 110]}
           for i, v in enumerate([42, 65, 38, 71, 55, 80])]
    months = [{"text": m, "box": [110 + i * 90, 410, 170 + i * 90, 430]}
              for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun"])]
    assert A._series_short(box, [65, 71, 80], six)
    assert A._series_short(box, [65, 71, 80], months)
    assert not A._series_short(box, [42, 65, 38, 71, 55, 80], six)
    four = [{"text": str(v), "box": [110 + i * 100, 90, 150 + i * 100, 110]}
            for i, v in enumerate([40, 80, 120, 100])]
    qs = [{"text": f"Q{i+1}", "box": [110 + i * 100, 410, 150 + i * 100, 430]} for i in range(4)]
    assert not A._series_short(box, [40, 80, 120, 100], four + qs)
    legend = [{"text": "Plan", "box": [720, 90, 800, 110]}, {"text": "Actual", "box": [720, 120, 820, 140]}]
    source = [{"text": "Source: mill ledger", "box": [110, 460, 400, 478]}]
    assert not A._series_short(box, [40, 80, 120, 100], four + qs + legend + source)


def test_form_follows_sample_shape_not_the_request():
    from deck_engine.studio.same_form import form_of, lang_of
    assert form_of([(1920, 1080)] * 6, "doc") == "deck"
    assert form_of([(595, 842)] * 4, "deck") == "doc"
    zh = "会议纪要：一、到货验收 二、安装计划 三、行动项 四、纪要正文写长一点"
    assert lang_of(zh, "Write a board pack in English") == "zh"
    assert lang_of("The mill packed 7800 crates in April and 8100 in May.", "请做一份胶片") == "en"


def test_minutes_are_not_scaled_and_small_gaps_are_derived():
    assert "14000000" not in DL._figs("downtime of 14 minutes")
    assert "1860000" in DL._figs("1.86 million tonnes")
    facts = [{"id": "H1", "text": "waste 8.5 then 5.9", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": "waste 8.5 then 5.9"}, "en")
    assert pr.ok("2.6", ["H1"], "kpi")
    heading = DL.Proof([{"id": "H1", "text": "North mill runs three packing lines", "when": "", "src": ["L1"]}],
                       {"L1": "North mill runs three packing lines"}, "en")
    assert heading.ok("North mill board pack", ["H1"], "title")


def test_nested_table_rows_and_fenced_json_unpack():
    rows = DL._table_items({"like": 1, "c": [["Approve the pump", "Lee", "May"], ["Hire two", "Board", "June"]], "src": ["H1"]})
    assert len(rows) == 2 and rows[0]["c"][0] == "Approve the pump" and rows[1]["c"][1] == "Board"
    inner = DL._items("```json\n[{\"look\": \"a\", \"text\": \"Hill Farm\", \"src\": [\"H1\"]}]\n```")
    assert inner[0]["text"] == "Hill Farm"


def test_vision_failure_keeps_the_error_and_style_loads_from_store(tmp_path):
    png = slide_png()

    def boom(_prompt, _pics):
        raise RuntimeError("429 rate limit on the vision model")

    got = F.judge(png, png, boom)
    assert got["vision"] == "failed" and "429" in (got.get("why") or "")
    pal = [{"texts": [{"text": "Cover", "size": 28}], "palette": [{"hex": "#121626", "share": 0.6}, {"hex": "#F08C28", "share": 0.2}]}]
    L.save_style(tmp_path, {}, pal, "mill")
    st = L.load_style(tmp_path)
    assert st and st.get("palette") and st.get("type_scale") and st.get("density")
    assert "Cover" not in json.dumps(st)


def test_pages_setting_is_on_make():
    m = same.Make(sample="a" * 12, request="a mill review", extra=0, pages=6)
    assert m.pages == 6 and m.extra == 0


def test_kind_guide_page_list_is_stripped_and_out_of_range_like_is_reported():
    guide = "How this kind of file is made here:\n1. Cover\n2. Results with a chart\n3. Actions table\n4. Closing\n5. Extra\n6. Extra\nThen a rule that stays."
    stripped = DL._strip_page_inventory(guide)
    assert "1. Cover" not in stripped and "Then a rule that stays." in stripped
    s = type("S", (), {"pages": [{"n": 1, "slots": []}, {"n": 2, "slots": []}]})()
    facts = [{"id": "H1", "type": "result", "text": "10 then 20 then 30 crates", "src": ["L1"]}]
    todo, bad = DL._take_plan({"pages": [
        {"like": 1, "facts": ["H1"]}, {"like": 5, "facts": ["H1"]}, {"like": 6, "facts": ["H1"]},
        {"like": 2, "facts": ["H1"]}, {"like": 2, "facts": ["H1"]},
    ]}, s, facts, extra=0, pages=None)
    assert bad == [5, 6]
    assert [p["like"] for p in todo] == [1, 2]


def test_table_totals_are_flagged_not_rewritten():
    lines = {"L1": "North 24,000 18,000", "L2": "South 17,000 12,000", "L3": "West 18,000 9,000"}
    facts = [{"id": "H1", "type": "result", "text": "July total 73,500 across the three routes", "when": "", "src": ["L1", "L2", "L3"]}]
    got = DL._fix_table_totals(facts, lines)
    assert got[0]["text"] == facts[0]["text"] and "73,500" in got[0]["text"]
    flags = DL._table_total_flags(facts, lines)
    assert flags and "73,500" in flags[0] and "H1" in flags[0]


def test_correct_table_total_is_not_flagged():
    lines = {"L1": "North 24,000 18,000", "L2": "South 17,000 12,000", "L3": "West 18,000 9,000"}
    facts = [{"id": "H1", "type": "result", "text": "July total 59,000 across the three routes", "when": "", "src": ["L1", "L2", "L3"]}]
    assert DL._table_total_flags(facts, lines) == []
    assert "59,000" in DL._fix_table_totals(facts, lines)[0]["text"]


def test_existing_total_row_is_not_rewritten():
    lines = {"L1": "North 24,000", "L2": "South 17,000", "L3": "Total 41,000"}
    facts = [{"id": "H1", "type": "result", "text": "Total 41,000 across the routes", "when": "", "src": ["L1", "L2", "L3"]}]
    got = DL._fix_table_totals(facts, lines)
    assert "41,000" in got[0]["text"]
    assert DL._table_total_flags(facts, lines) == []


def test_kpi_placeholder_and_period_are_dropped_chart_fills_from_src():
    kpi = DL.Slot("t2", "text", None, (40, 80, 120, 40, 120),
                  was=["96,000"], order=["a"], cap=20, room=40,
                  looks={"a": {"size": 28, "air": (1, 0, 0)}})
    title = DL.Slot("t1", "text", None, (40, 20, 400, 40, 400), was=["Old title"], order=["a"], cap=80,
                    room=40, looks={"a": {"size": 18, "air": (1, 0, 0)}})
    chart = DL.Slot("c3", "chart", None, (40, 140, 500, 280),
                    looks={"plain": True, "labels": ["Apr", "May", "Jun"], "type": "column"}, was=[], order=[])
    page = {"n": 2, "title": "t1", "slots": [title, kpi, chart]}
    facts = [{"id": "H1", "text": "April 7800 May 8100 June 8900 crates", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    got = {"slots": {
        "t1": [{"look": "a", "text": "Crates rose at the mill", "src": ["H1"]}],
        "t2": [{"look": "a", "text": "---", "src": ["H1"]}],
        "c3": {"labels": ["Apr", "May", "Jun"], "series": [{"name": "x", "values": [1, 2, 3]}], "src": ["H1"]},
    }}
    class S:
        W, H = 960, 540
    val, _ = DL.prove(S(), page, got, pr, {}, False, {"facts": ["H1"]})
    assert val["slots"]["t2"][0]["text"] != "---"
    assert "7800" in val["slots"]["t2"][0]["text"]
    assert val["slots"]["c3"] == {"drop": True}
    kept = {"slots": {
        "t1": [{"look": "a", "text": "Crates rose at the mill", "src": ["H1"]}],
        "t2": [{"look": "a", "text": "7800", "src": ["H1"]}],
        "c3": {"labels": ["Apr", "May", "Jun"], "series": [{"name": "x", "values": [7800, 8100, 8900]}], "src": ["H1"]},
    }}
    val3, _ = DL.prove(S(), page, kept, pr, {}, False, {"facts": ["H1"]})
    assert val3["slots"]["c3"]["chart"]["series"][0]["values"][:3] == [7800, 8100, 8900]
    q2 = {"slots": {"t1": [{"look": "a", "text": "Crates rose", "src": ["H1"]}],
                    "t2": [{"look": "a", "text": "Q2", "src": ["H1"]}],
                    "c3": {"drop": True}}}
    val2, _ = DL.prove(S(), page, q2, pr, {}, False, {"facts": ["H1"]})
    assert val2["slots"]["t2"][0]["text"] != "Q2"
    assert val2["slots"]["c3"] == {"drop": True}


def test_chart_drops_when_labels_are_not_a_series():
    chart = DL.Slot("c3", "chart", None, (40, 140, 500, 280),
                    looks={"plain": True, "labels": ["Apr", "May", "Jun"], "type": "column"}, was=[], order=[])
    page = {"n": 2, "title": None, "slots": [chart]}
    facts = [{"id": "H1", "text": "on-time 91 then 84 and 3 weeks late", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    got = {"slots": {"c3": {"labels": ["Apr", "May", "Jun"], "series": [{"name": "x", "values": [11, 22, 33]}], "src": ["H1"]}}}
    class S:
        W, H = 960, 540
    val, _ = DL.prove(S(), page, got, pr, {}, False, {"facts": ["H1"]})
    assert val["slots"]["c3"] == {"drop": True}


def test_kpi_label_keeps_words():
    lab = DL.Slot("t3", "text", None, (40, 200, 300, 40, 300),
                  was=["Crate growth this quarter"], order=["a"], cap=80, room=40,
                  looks={"a": {"size": 16, "air": (1, 0, 0)}})
    kpi = DL.Slot("t2", "text", None, (40, 80, 120, 40, 120),
                  was=["96,000"], order=["a"], cap=20, room=40,
                  looks={"a": {"size": 28, "air": (1, 0, 0)}})
    page = {"n": 2, "title": None, "slots": [lab, kpi]}
    facts = [{"id": "H1", "text": "Crate growth this quarter reached 7800", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    class S:
        W, H = 960, 540
    got = {"slots": {
        "t3": [{"look": "a", "text": "Crate growth this quarter", "src": ["H1"]}],
        "t2": [{"look": "a", "text": "---", "src": ["H1"]}],
    }}
    val, _ = DL.prove(S(), page, got, pr, {}, False, {"facts": ["H1"]})
    assert val["slots"]["t3"][0]["text"] == "Crate growth this quarter"
    assert "7800" in val["slots"]["t2"][0]["text"]
    blank = {"slots": {"t3": [{"look": "a", "text": "---", "src": ["H1"]}], "t2": [{"look": "a", "text": "7800", "src": ["H1"]}]}}
    val2, _ = DL.prove(S(), page, blank, pr, {}, False, {"facts": ["H1"]})
    assert val2["slots"]["t3"] == {"drop": True}


def test_rows_from_src_strips_worked_out_notes():
    tbl = DL.Slot("g1", "table", None, (40, 80, 400, 200),
                  was=[{"c": ["Item", "Count"], "open": [True, True]},
                       {"c": ["Hire", "12"], "open": [True, True]}],
                  looks={0: 12, 1: 12}, room=200)
    facts = [{"id": "H1", "text": "Hire two | 12 (worked out: 4*3)", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    rows = DL._rows_from_src(pr, ["H1"], tbl)
    blob = " ".join(str(c) for r in rows for c in r["c"])
    assert "worked out" not in blob and "4*3" not in blob
    assert "Hire two" in blob and "12" in blob
    zh = [{"id": "H2", "text": "验收 | 8（系统按 2*4 算出）", "when": "", "src": ["L2"]}]
    pr2 = DL.Proof(zh, {"L2": zh[0]["text"]}, "zh")
    blob2 = " ".join(str(c) for r in DL._rows_from_src(pr2, ["H2"], tbl) for c in r["c"])
    assert "系统按" not in blob2 and "算出" not in blob2 and "验收" in blob2


def test_derive_note_does_not_reach_a_slide():
    lab = DL.Slot("t3", "text", None, (40, 200, 400, 40, 400),
                  was=["Crate growth this quarter"], order=["a"], cap=80, room=40,
                  looks={"a": {"size": 16, "air": (1, 0, 0)}})
    page = {"n": 2, "title": None, "slots": [lab]}
    facts = [{"id": "H1", "text": "Crate growth this quarter reached 7800", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    got = {"slots": {"t3": [{"look": "a",
                             "text": "Crate growth this quarter reached 7800 (worked out: 24*38600)",
                             "src": ["H1"]}]}}
    val, _ = DL.prove(_S(), page, got, pr, {}, False, {"facts": ["H1"]})
    shown = val["slots"]["t3"][0]["text"]
    assert "worked out" not in shown and "24*38600" not in shown and "7800" in shown
    zh = {"slots": {"t3": [{"look": "a",
                            "text": "本季增长 7800（系统按 24*38600 算出）", "src": ["H1"]}]}}
    val2, _ = DL.prove(_S(), page, zh, pr, {}, False, {"facts": ["H1"]})
    shown2 = val2["slots"]["t3"][0]["text"]
    assert "系统按" not in shown2 and "算出" not in shown2 and "7800" in shown2


def test_header_only_table_sets_ok_false():
    assert DL.rows_of([["Approve the pump", "Lee"], ["Hire two", "Board"]])[0]["c"][0] == "Approve the pump"
    tbl = DL.Slot("g1", "table", None, (40, 80, 400, 200),
                  was=[{"c": ["Item", "Who"], "open": [True, True]},
                       {"c": ["Hire", "Board"], "open": [True, True]}],
                  looks={0: 12, 1: 12}, room=200)
    page = {"n": 2, "title": None, "slots": [tbl]}
    facts = [{"id": "H1", "text": "Hire two | Board", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    class S:
        W, H = 960, 540
    keep = {"slots": {"g1": [{"like": 0, "keep": True}]}}
    val, _ = DL.prove(S(), page, keep, pr, {}, False, {"facts": []})
    assert DL._header_only(tbl, val["slots"]["g1"]) or val["slots"]["g1"] == {"drop": True}
    no_keep = {"slots": {"g1": []}}
    val2, _ = DL.prove(S(), page, no_keep, pr, {}, False, {"facts": []})
    assert val2["slots"]["g1"] == {"drop": True} or DL._header_only(tbl, val2["slots"]["g1"])


def test_add_table_fills_empty_sample_table():
    tbl = DL.Slot("g1", "table", None, (40, 80, 400, 200),
                  was=[{"c": ["Item", "Who"], "open": [True, True]},
                       {"c": ["Hire", "Board"], "open": [True, True]}],
                  looks={0: 12, 1: 12}, room=200)
    page = {"n": 2, "title": None, "slots": [tbl]}
    facts = [{"id": "H1", "text": "Hire two | Board", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    class S:
        W, H = 960, 540
    got = {"slots": {"g1": [{"like": 0, "keep": True}]},
           "add": [{"type": "table", "columns": [{"key": "a"}, {"key": "b"}],
                    "rows": [{"a": "Hire two", "b": "Board"}]}]}
    val, _ = DL.prove(S(), page, got, pr, {}, False, {"facts": []})
    rows = val["slots"]["g1"]
    assert isinstance(rows, list)
    assert any(not r.get("keep") and "Hire two" in " ".join(str(c) for c in r.get("c") or []) for r in rows)
    assert not any(b.get("type") == "table" for b in val.get("add") or [])


def test_short_table_row_clears_leftover_sample_cell():
    from pptx import Presentation
    from pptx.util import Pt
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    t = sl.shapes.add_table(2, 3, Pt(40), Pt(40), Pt(400), Pt(80)).table
    for c, v in enumerate(("A", "B", "C")):
        t.cell(0, c).text = v
    t.cell(1, 0).text, t.cell(1, 1).text, t.cell(1, 2).text = "East", "y", "0"
    shape = sl.shapes[-1]
    x = DL.Slot("g1", "table", shape, (40, 40, 400, 80),
                was=[{"c": ["A", "B", "C"], "open": [True, True, True]},
                     {"c": ["East", "y", "0"], "open": [True, True, True]}],
                looks={0: 12, 1: 12}, room=200)
    DL._fill_table(shape, x, [{"like": 0, "keep": True}, {"like": 1, "c": ["East", "cost-neutral", ""]}])
    assert "cost-neutral" in t.cell(1, 1).text
    assert t.cell(1, 2).text.strip() != "0"


def _pptx_bytes(prs):
    b = io.BytesIO()
    prs.save(b)
    return b.getvalue()


def test_extra_chart_series_get_distinct_theme_colours():
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Pt
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    d = CategoryChartData()
    d.categories = ["A", "B"]
    d.add_series("One", (1, 2))
    sh = sl.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Pt(40), Pt(40), Pt(400), Pt(260), d)
    s0 = sh.chart.plots[0].series[0]
    s0.format.fill.solid()
    s0.format.fill.fore_color.rgb = RGBColor(0x5B, 0x9B, 0xD5)
    DL._fill_chart(sh, {"labels": ["A", "B"], "series": [
        {"name": "One", "values": [1, 2]},
        {"name": "Two", "values": [3, 4]}]}, (40, 40, 400, 260), False)
    cols = [DL._series_hex(s) for s in sh.chart.plots[0].series]
    assert len(cols) == 2 and all(cols) and cols[0] != cols[1]
    assert "shared_series_colour" not in F.style_faults({}, {"charts": [{"colours": cols}]})
    assert "shared_series_colour" in F.layout_faults({}, {"charts": [{"colours": [cols[0], cols[0]]}]})


def test_header_row_keeps_sample_fill_and_size():
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Pt
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    t = sl.shapes.add_table(2, 2, Pt(40), Pt(40), Pt(400), Pt(90)).table
    t.cell(0, 0).text, t.cell(0, 1).text = "Site", "Crates"
    t.cell(1, 0).text, t.cell(1, 1).text = "East", "12"
    for c in range(2):
        t.cell(0, c).fill.solid()
        t.cell(0, c).fill.fore_color.rgb = RGBColor(0x1F, 0x4E, 0x79)
        t.cell(0, c).text_frame.paragraphs[0].runs[0].font.size = Pt(14)
        t.cell(1, c).text_frame.paragraphs[0].runs[0].font.size = Pt(11)
    shape = sl.shapes[-1]
    x = DL.Slot("g1", "table", shape, (40, 40, 400, 90),
                was=[{"c": ["Site", "Crates"], "open": [True, True]},
                     {"c": ["East", "12"], "open": [True, True]}],
                looks={0: 14, 1: 11}, room=400)
    DL._fill_table(shape, x, [{"like": 1, "c": ["Site", "Crates"]}, {"like": 1, "c": ["North", "18"]}])
    assert str(t.cell(0, 0).fill.fore_color.rgb).upper() == "1F4E79"
    assert t.cell(0, 0).text_frame.paragraphs[0].runs[0].font.size.pt == 14
    assert t.cell(1, 0).text_frame.paragraphs[0].runs[0].font.size.pt == 11
    look = F.look_of(_pptx_bytes(prs))
    assert look["tables"] and look["tables"][0]["header_fill"][0]


def test_style_faults_flag_shared_colour_lost_header_fill_and_shrunk_type():
    sa = {"tables": [{"header_fill": ["#1F4E79"], "sizes": [14, 14]}]}
    assert "shared_series_colour" in F.style_faults({}, {"charts": [{"colours": ["#5B9BD5", "#5B9BD5"]}]})
    assert "header_fill" in F.style_faults(sa, {"tables": [{"header_fill": ["", ""], "sizes": [14, 14]}]})
    assert "table_type" in F.style_faults(sa, {"tables": [{"header_fill": ["#1F4E79"], "sizes": [11, 11]}]})
    assert not F.style_faults(sa, {"tables": [{"header_fill": ["#1F4E79"], "sizes": [14, 13]}]})
    assert "shared_series_colour" in F.layout_faults({}, {"charts": [{"series": [{"color": "#A"}, {"color": "#A"}]}]})


def test_header_fill_fails_when_dark_header_becomes_light_body_fill():
    sa = {"tables": [{"header_fill": ["#1F4D3A"], "sizes": [14]}]}
    body = {"tables": [{"header_fill": ["#F1F5EC"], "sizes": [14]}]}
    assert "header_fill" in F.style_faults(sa, body)
    assert "header_fill" in F.layout_faults(sa, body)


def test_product_derive_is_gated_on_the_request():
    facts = [{"id": "H1", "text": "24 crates of 38600 each plus 10 20 30 40 more", "when": "", "src": ["L1"]}]
    def ask(_s, _p, _n):
        return {"items": [{"text": "stock is {x}", "expr": "24*38600", "decimals": 0, "src": ["H1"]}]}
    assert DL.derive(facts, "Q2 review", ask) == []
    got = DL.derive(facts, "derived stock for the board", ask)
    assert got and "worked out" in got[0]["text"]
    def ask_sum(_s, _p, _n):
        return {"items": [{"text": "sum is {x}", "expr": "10+20+30", "decimals": 0, "src": ["H1"]}]}
    plus = DL.derive(facts, "Q2 review", ask_sum)
    assert plus and "60" in plus[0]["text"]


class _S:
    W, H = 960, 540


def _chart_slot(labels, series=None):
    looks = {"plain": True, "labels": labels, "type": "column"}
    if series:
        looks["series"] = series
    return DL.Slot("c3", "chart", None, (40, 140, 500, 280), looks=looks, was=[], order=[])


def test_chart_keeps_model_series_when_values_are_in_the_facts():
    """Bakery notes: model 7800/8100/8900 stays; lookup must not shift to 8100/8900/8900."""
    chart = _chart_slot(["January", "February", "March"])
    page = {"n": 2, "title": None, "slots": [chart]}
    facts = [{"id": "H1", "text": "7,800 in January, 8,100 in February, 8,900 in March", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    got = {"slots": {"c3": {"labels": ["January", "February", "March"],
                            "series": [{"name": "Market Square", "values": [7800, 8100, 8900]}], "src": ["H1"]}}}
    val, _ = DL.prove(_S(), page, got, pr, {}, False, {"facts": ["H1"]})
    assert val["slots"]["c3"]["chart"]["series"][0]["values"][:3] == [7800, 8100, 8900]


def test_multi_series_chart_does_not_collapse_to_one():
    names = ["North", "South", "East"]
    chart = _chart_slot(["Jan", "Feb", "Mar"], [{"name": n} for n in names])
    page = {"n": 2, "title": None, "slots": [chart]}
    facts = [{"id": "H1", "text": "Q1 totals 60, 63, 66 across the three sites", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    got = {"slots": {"c3": {"labels": ["Jan", "Feb", "Mar"],
                            "series": [{"name": "Total", "values": [60, 63, 66]}], "src": ["H1"]}}}
    val, fix = DL.prove(_S(), page, got, pr, {}, False, {"facts": ["H1"]})
    assert any("3 series" in f or "combined series" in f for f in fix)
    assert len(val["slots"]["c3"]["chart"]["series"]) == 1
    sa = {"charts": [{"series": [{"name": n, "values": [1, 2]} for n in names]}]}
    rb = {"charts": [{"series": [{"name": "Total", "values": [60, 63, 66]}]}]}
    assert "series_collapse" in F.style_faults(sa, rb)
    three, one = (10, 1, 3), (80, 1, 1)
    assert F._keep_round({}, 76.3, three, 3, -1, (0, 0, 0), 0)
    assert not F._keep_round({"x": 1}, 73.2, one, 1, 76.3, three, 3)
    assert F._keep_round({"x": 1}, 78.9, (8, 1, 2), 2, 76.1, (10, 1, 2), 2)
    assert not F._keep_round({"x": 1}, 80.0, (0, 0, 0), 0, 76.1, (10, 1, 2), 2)
    assert not F._keep_round({"x": 1}, 75.2, (12, 1, 2), 2, 77.2, (10, 1, 2), 2)


def test_chart_does_not_fill_from_a_label_lookup():
    """Prose '7,800 in January' is not a table. Invented model values are dropped, not shifted."""
    chart = _chart_slot(["January", "February", "March"])
    page = {"n": 2, "title": None, "slots": [chart]}
    facts = [{"id": "H1", "text": "7,800 in January, 8,100 in February, 8,900 in March", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    got = {"slots": {"c3": {"labels": ["January", "February", "March"],
                            "series": [{"name": "x", "values": [1, 2, 3]}], "src": ["H1"]}}}
    val, _ = DL.prove(_S(), page, got, pr, {}, False, {"facts": ["H1"]})
    assert val["slots"]["c3"] == {"drop": True}


def test_chart_fills_all_series_from_a_pipe_table():
    """Bakery shop table: match by row name and keep every series."""
    names = ["Market Square", "Riverside", "Station Road"]
    chart = _chart_slot(["January", "February", "March"], [{"name": n} for n in names])
    page = {"n": 2, "title": None, "slots": [chart]}
    facts = [
        {"id": "H1", "text": "Market Square | 7,800 | 8,100 | 8,900", "when": "", "src": ["L1"]},
        {"id": "H2", "text": "Riverside | 5,600 | 5,900 | 6,400", "when": "", "src": ["L2"]},
        {"id": "H3", "text": "Station Road | 4,900 | 5,200 | 5,500", "when": "", "src": ["L3"]},
    ]
    lines = {f"L{i}": f["text"] for i, f in enumerate(facts, 1)}
    pr = DL.Proof(facts, lines, "en")
    got = {"slots": {"c3": {"labels": ["January", "February", "March"],
                            "series": [{"name": "x", "values": [1, 2, 3]}],
                            "src": ["H1", "H2", "H3"]}}}
    val, _ = DL.prove(_S(), page, got, pr, {}, False, {"facts": ["H1", "H2", "H3"]})
    ser = val["slots"]["c3"]["chart"]["series"]
    by = {s["name"]: s["values"] for s in ser}
    assert by["Market Square"] == [7800.0, 8100.0, 8900.0]
    assert by["Riverside"] == [5600.0, 5900.0, 6400.0]
    assert by["Station Road"] == [4900.0, 5200.0, 5500.0]


def test_ferry_chart_keeps_july_not_august():
    """Ferry notes: 24000/26500/23000 stays. Lookup must not put August on July."""
    chart = _chart_slot(["July", "August", "September"])
    page = {"n": 2, "title": None, "slots": [chart]}
    facts = [{"id": "H1", "text": "North Pier | 24,000 | 26,500 | 23,000", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    got = {"slots": {"c3": {"labels": ["July", "August", "September"],
                            "series": [{"name": "North Pier", "values": [24000, 26500, 23000]}], "src": ["H1"]}}}
    val, _ = DL.prove(_S(), page, got, pr, {}, False, {"facts": ["H1"]})
    assert val["slots"]["c3"]["chart"]["series"][0]["values"][:3] == [24000, 26500, 23000]


def test_date_in_facts_is_not_a_chart_value():
    """Coop notes: '24 July 2026' must not become a bar of 24.0."""
    chart = _chart_slot(["April", "May", "June"])
    page = {"n": 2, "title": None, "slots": [chart]}
    facts = [{"id": "H1", "text": "Members meet on 24 July 2026.", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    got = {"slots": {"c3": {"labels": ["April", "May", "June"],
                            "series": [{"name": "x", "values": [1, 2, 3]}], "src": ["H1"]}}}
    val, _ = DL.prove(_S(), page, got, pr, {}, False, {"facts": ["H1"]})
    assert val["slots"]["c3"] == {"drop": True}


def test_shifted_chart_series_is_not_held():
    """8100/8900/8900 uses real numbers but not Market Square's months. Do not keep it."""
    names = ["Market Square"]
    chart = _chart_slot(["January", "February", "March"], [{"name": n} for n in names])
    page = {"n": 2, "title": None, "slots": [chart]}
    facts = [{"id": "H1", "text": "Market Square | 7800 | 8100 | 8900", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    got = {"slots": {"c3": {"labels": ["January", "February", "March"],
                            "series": [{"name": "Market Square", "values": [8100, 8900, 8900]}], "src": ["H1"]}}}
    val, _ = DL.prove(_S(), page, got, pr, {}, False, {"facts": ["H1"]})
    assert val["slots"]["c3"]["chart"]["series"][0]["values"][:3] == [7800, 8100, 8900]


def test_coop_chart_keeps_model_series():
    chart = _chart_slot(["April", "May", "June"])
    page = {"n": 2, "title": None, "slots": [chart]}
    facts = [{"id": "H1", "text": "North Creamery | 3.4 | 3.7 | 3.6", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    got = {"slots": {"c3": {"labels": ["April", "May", "June"],
                            "series": [{"name": "North Creamery", "values": [3.4, 3.7, 3.6]}], "src": ["H1"]}}}
    val, _ = DL.prove(_S(), page, got, pr, {}, False, {"facts": ["H1"]})
    assert val["slots"]["c3"]["chart"]["series"][0]["values"][:3] == [3.4, 3.7, 3.6]


def test_keyed_table_rows_map_by_column_and_do_not_split_characters():
    """Orchard proposals: {a,b,c,d} maps in letter order even when keys arrive mixed. 'Q3 2026' is one cell."""
    got = DL.rows_of({"like": 1, "d": 72000, "a": "Extend the cold store", "type": "row",
                      "c": "Q3 2026", "b": "Operations", "src": ["H1"]})
    assert got[0]["c"] == ["Extend the cold store", "Operations", "Q3 2026", 72000]
    named = DL.rows_of({"Cost": 72000, "Action": "Extend the cold store", "When": "Q3 2026", "Who": "Operations"},
                       cols=["Action", "Who", "When", "Cost"])
    assert named[0]["c"] == ["Extend the cold store", "Operations", "Q3 2026", 72000]
    assert got[0]["like"] == 1
    tbl = DL.Slot("g1", "table", None, (40, 80, 400, 200),
                  was=[{"c": ["Action", "Who", "When", "Cost"], "open": [True, True, True, True]},
                       {"c": ["Hire", "Board", "Q1", "0"], "open": [True, True, True, True]}],
                  looks={0: 12, 1: 12}, room=200)
    page = {"n": 4, "title": None, "slots": [tbl]}
    facts = [{"id": "H1", "text": "Extend the cold store: Operations, by Q3 2026, cost 72,000",
              "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    slots = {"g1": [{"like": 0, "keep": True},
                    {"like": 1, "a": "Extend the cold store", "b": "Operations",
                     "c": "Q3 2026", "d": 72000, "src": ["H1"]}]}
    val, _ = DL.prove(_S(), page, {"slots": slots}, pr, {}, False, {"facts": ["H1"]})
    body = [r for r in val["slots"]["g1"] if not r.get("keep")]
    assert body and body[0]["c"][0] == "Extend the cold store"
    assert "Q3 2026" in [str(c) for c in body[0]["c"]]
    assert ["Q", "3"] != [str(c) for c in body[0]["c"][:2]]


def test_unmatched_keyed_rows_keep_arrival_order():
    """Sample header names that are not the row keys must not blank the cells."""
    got = DL.rows_of({"站点": "甲", "数量": 417}, cols=["日期", "事项", "结果"])
    assert got[0]["c"] == ["甲", 417]
    letters = DL.rows_of({"like": 1, "b": "Ops", "a": "Extend"}, cols=["日期", "事项", "结果"])
    assert letters[0]["c"] == ["Extend", "Ops"]
    wrapped = DL.rows_of({"table": {"rows": [["甲", 417], ["乙", 523]]}}, cols=["日期", "事项", "结果"])
    assert [r["c"] for r in wrapped] == [["甲", 417], ["乙", 523]]
    assert DL.rows_of({"like": 1, "c": "Q3 2026", "src": ["H1"]})[0]["c"] == ["Q3 2026"]


def test_chart_series_from_a_table_column_and_across_facts():
    """A series can be one column of cited table rows, or one number from each cited fact."""
    chart = _chart_slot(["Market Square", "Riverside", "Station Road"])
    page = {"n": 2, "title": None, "slots": [chart]}
    facts = [
        {"id": "H1", "text": "Market Square | 7800 | 8100 | 8900", "when": "", "src": ["L1"]},
        {"id": "H2", "text": "Riverside | 5600 | 5900 | 6400", "when": "", "src": ["L2"]},
        {"id": "H3", "text": "Station Road | 4900 | 5200 | 5500", "when": "", "src": ["L3"]},
    ]
    lines = {f"L{i}": f["text"] for i, f in enumerate(facts, 1)}
    pr = DL.Proof(facts, lines, "en")
    got = {"slots": {"c3": {"labels": ["Market Square", "Riverside", "Station Road"],
                            "series": [{"name": "January", "values": [7800, 5600, 4900]}],
                            "src": ["H1", "H2", "H3"]}}}
    val, _ = DL.prove(_S(), page, got, pr, {}, False, {"facts": ["H1", "H2", "H3"]})
    assert val["slots"]["c3"]["chart"]["series"][0]["values"][:3] == [7800, 5600, 4900]
    two = [
        {"id": "H1", "text": "完成 14 个用例", "when": "", "src": ["L1"]},
        {"id": "H2", "text": "发现 5 个缺陷", "when": "", "src": ["L2"]},
    ]
    pr2 = DL.Proof(two, {"L1": two[0]["text"], "L2": two[1]["text"]}, "zh")
    page2 = {"n": 2, "title": None, "slots": [_chart_slot(["用例", "缺陷"])]}
    got2 = {"slots": {"c3": {"labels": ["用例", "缺陷"],
                             "series": [{"name": "个数", "values": [14, 5]}], "src": ["H1", "H2"]}}}
    val2, _ = DL.prove(_S(), page2, got2, pr2, {}, False, {"facts": ["H1", "H2"]})
    assert val2["slots"]["c3"]["chart"]["series"][0]["values"][:2] == [14, 5]


def test_period_numbers_are_skipped_so_a_subsequence_holds():
    """'11 月' and '第 3 周' are dates, not chart values."""
    rate = [{"id": "H1", "text": "11 月通过率从 81.5% 升到 96.2%", "when": "", "src": ["L1"]}]
    pr = DL.Proof(rate, {"L1": rate[0]["text"]}, "zh")
    got = {"slots": {"c3": {"labels": ["11 月", "升到"], "series": [{"name": "通过率", "values": [81.5, 96.2]}],
                            "src": ["H1"]}}}
    val, _ = DL.prove(_S(), {"n": 2, "title": None, "slots": [_chart_slot(["11 月", "升到"])]},
                      got, pr, {}, False, {"facts": ["H1"]})
    assert val["slots"]["c3"]["chart"]["series"][0]["values"][:2] == [81.5, 96.2]
    week = [{"id": "H1", "text": "第 3 周完成 14 个用例，发现 5 个缺陷", "when": "", "src": ["L1"]}]
    pr2 = DL.Proof(week, {"L1": week[0]["text"]}, "zh")
    got2 = {"slots": {"c3": {"labels": ["用例", "缺陷"], "series": [{"name": "个数", "values": [14, 5]}],
                             "src": ["H1"]}}}
    val2, _ = DL.prove(_S(), {"n": 2, "title": None, "slots": [_chart_slot(["用例", "缺陷"])]},
                       got2, pr2, {}, False, {"facts": ["H1"]})
    assert val2["slots"]["c3"]["chart"]["series"][0]["values"][:2] == [14, 5]


def test_fragment_table_rows_are_flagged():
    tbl = DL.Slot("g1", "table", None, (40, 80, 400, 200),
                  was=[{"c": ["Action", "Who", "When", "Cost"], "open": [True, True, True, True]},
                       {"c": ["Hire", "Board", "Q1", "0"], "open": [True, True, True, True]}],
                  looks={0: 12, 1: 12}, room=200)
    page = {"n": 4, "title": None, "slots": [tbl]}
    facts = [{"id": "H1", "text": "Extend the cold store Q3 2026 cost 72000", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    got = {"slots": {"g1": [{"like": 0, "keep": True}, {"like": 1, "c": ["Q", "3", "", "2"], "src": ["H1"]}]}}
    val, fix = DL.prove(_S(), page, got, pr, {}, False, {"facts": ["H1"]})
    assert any("fragment" in f for f in fix)
    body = [r for r in (val["slots"]["g1"] if isinstance(val["slots"]["g1"], list) else []) if not r.get("keep")]
    assert not any(_cells_ok(r) for r in body)


def _cells_ok(r):
    return any(str(c or "").strip() for c in (r.get("c") if isinstance(r.get("c"), list) else []))


def test_prefer_proved_keeps_a_filled_table():
    tbl = DL.Slot("g1", "table", None, (40, 80, 400, 200),
                  was=[{"c": ["Item", "Cost"], "open": [True, True]},
                       {"c": ["tanker", "160000"], "open": [True, True]}],
                  looks={0: 12, 1: 12}, room=200)
    page = {"n": 4, "title": None, "slots": [tbl]}
    filled = {"g1": [{"like": 0, "keep": True}, {"like": 1, "c": ["tanker", "160000"]}]}
    empty = {"g1": [{"like": 0, "keep": True}]}
    got = DL._prefer_proved(page, filled, empty)
    assert any("160000" in str(c) for r in got["g1"] for c in (r.get("c") or []))


def test_repair_loop_keeps_proved_table_over_a_prettier_header():
    sample = slide_png()
    worse = _png(lambda d, im: d.rectangle([0, 0, *im.size], fill=(200, 200, 200)))
    n = {"n": 0}
    filled = {"pages": [{"slots": {"g": [{"like": 0, "keep": True}, {"like": 1, "c": ["tanker", "160000"]}]}}]}
    empty = {"pages": [{"slots": {"g": [{"like": 0, "keep": True}]}}]}

    def write(_notes):
        n["n"] += 1
        if n["n"] == 1:
            return {"pngs": [worse], "payload": filled, "out": b"x", "n": 1}
        return {"pngs": [sample], "payload": empty, "out": b"x", "n": 1}

    got = F.repair_loop([sample], write, see=None, rounds=2, target=85)
    rows = got["payload"]["pages"][0]["slots"]["g"]
    assert any("160000" in str(r.get("c")) for r in rows)


def test_repair_loop_does_not_prefer_worse_fidelity_for_sentence_rows():
    """Round 3 with more sentence-only rows at 69 must not beat round 2 at 80 with a filled table."""
    sample = slide_png()
    worse = _png(lambda d, im: d.rectangle([0, 0, *im.size], fill=(200, 200, 200)))
    n = {"n": 0}
    filled = {"pages": [{"slots": {"g": [{"like": 0, "keep": True}, {"like": 1, "c": ["tanker", "160000"]}]}}]}
    wordy = {"pages": [{"slots": {"g": [
        {"like": 0, "keep": True},
        {"like": 1, "c": ["the tanker made the run"]},
        {"like": 2, "c": ["another sentence about cost"]},
        {"like": 3, "c": ["a third sentence on timing"]},
        {"like": 4, "c": ["a fourth sentence of padding"]},
    ]}}]}

    def write(_notes):
        n["n"] += 1
        if n["n"] == 1:
            return {"pngs": [sample], "payload": filled, "out": b"x", "n": 1}
        return {"pngs": [worse], "payload": wordy, "out": b"x", "n": 1}

    got = F.repair_loop([sample], write, see=None, rounds=2, target=85)
    rows = got["payload"]["pages"][0]["slots"]["g"]
    assert any("160000" in str(r.get("c")) for r in rows)


def test_repair_loop_does_not_prefer_lower_score_that_lost_chart_series():
    sample = slide_png()
    worse = _png(lambda d, im: d.rectangle([0, 0, *im.size], fill=(200, 200, 200)))
    n = {"n": 0}
    three = {"pages": [{"slots": {"c": {"chart": {"labels": ["a", "b"], "series": [
        {"name": "N", "values": [1, 2]}, {"name": "S", "values": [3, 4]}, {"name": "E", "values": [5, 6]}]}}}}]}
    one = {"pages": [{"slots": {
        "c": {"chart": {"labels": ["Q1"], "series": [{"name": "T", "values": [9]}]}},
        "g": [{"like": 1, "c": ["a", "1"]}, {"like": 1, "c": ["b", "2"]}, {"like": 1, "c": ["c", "3"]}],
    }}]}

    def write(_notes):
        n["n"] += 1
        if n["n"] == 1:
            return {"pngs": [sample], "payload": three, "out": b"x", "n": 1}
        return {"pngs": [worse], "payload": one, "out": b"x", "n": 1}

    got = F.repair_loop([sample], write, see=None, rounds=2, target=85)
    ser = got["payload"]["pages"][0]["slots"]["c"]["chart"]["series"]
    assert len(ser) == 3


def test_kpi_cards_drop_values_that_are_not_figures():
    facts = [{"id": "H1", "text": "Fruit sold in H1: 212 tonnes. Sales 486,000.", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    b = DL._block({"type": "kpis", "src": ["H1"], "items": [
        {"value": "212", "label": "tonnes"},
        {"value": "Year", "label": "period"},
        {"value": "Half", "label": "half"},
    ]}, ["H1"], pr, "page 2")
    vals = [str(x.get("value")) for x in (b or {}).get("items") or []]
    assert any("212" in v for v in vals)
    assert not any(v in ("Year", "Half") for v in vals)


def test_cover_kpi_is_filled_when_the_sample_had_one():
    kpi = DL.Slot("t2", "text", None, (40, 80, 120, 40, 120),
                  was=["96,000"], order=["a"], cap=20, room=40,
                  looks={"a": {"size": 28, "air": (1, 0, 0)}})
    page = {"n": 1, "title": None, "slots": [kpi]}
    facts = [{"id": "H1", "text": "Fruit sold in H1: 212 tonnes", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    val, _ = DL.prove(_S(), page, {"slots": {"t2": {"drop": True}}}, pr, {}, False, {"facts": ["H1"]})
    assert "212" in val["slots"]["t2"][0]["text"]


def test_empty_page_title_is_filled_from_the_plan():
    title = DL.Slot("t1", "text", None, (40, 20, 400, 40, 400), was=["Old title"], order=["a"], cap=80,
                    room=40, looks={"a": {"size": 18, "air": (1, 0, 0)}})
    page = {"n": 3, "title": "t1", "slots": [title]}
    facts = [{"id": "H1", "text": "Fruit sold in H1: 212 tonnes", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    val, _ = DL.prove(_S(), page, {"slots": {"t1": {"drop": True}}}, pr, {}, False,
                      {"facts": ["H1"], "title": "Q3 fruit sold"})
    assert val["slots"]["t1"][0]["text"] == "Q3 fruit sold"


def test_clip_title_does_not_cut_mid_word():
    t = DL._clip_title("Quarterly revenue grew across every region this financial year", 40)
    assert len(t) <= 40 and not t.endswith("finan") and " " in t
    zh = DL._clip_title("本月交付进度达到计划并且完成全部节点检查工作", 20)
    assert len(zh) <= 20


def test_prove_flags_dropped_table_rows_and_empty_cells():
    tbl = DL.Slot("g1", "table", None, (40, 80, 400, 200),
                  was=[{"c": ["Action", "Cost"], "open": [True, True]}]
                      + [{"c": [f"a{i}", "1"], "open": [True, True]} for i in range(5)],
                  looks={0: 12, 1: 12}, room=400)
    page = {"n": 3, "title": None, "slots": [tbl]}
    facts = [{"id": "H1", "text": "alpha 11 beta 12 gamma 13 delta 14", "when": "", "src": ["L1"]}]
    pr = DL.Proof(facts, {"L1": facts[0]["text"]}, "en")
    names = [("alpha", "11"), ("beta", "12"), ("gamma", "13"), ("delta", "14")]
    got = {"slots": {"g1": [{"like": 0, "keep": True}]
                            + [{"like": i + 1, "c": [n, v], "src": ["H1"]} for i, (n, v) in enumerate(names)]
                            + [{"like": 5, "c": ["160000", "72000"], "src": ["H1"]}]}}
    _, fix = DL.prove(_S(), page, got, pr, {}, False, {"facts": ["H1"]})
    assert any("dropped rows" in f for f in fix)
    facts2 = [{"id": "H1", "text": "tanker went ahead this quarter", "when": "", "src": ["L1"]}]
    pr2 = DL.Proof(facts2, {"L1": facts2[0]["text"]}, "en")
    got2 = {"slots": {"g1": [{"like": 0, "keep": True}, {"like": 1, "c": ["tanker", "160000"], "src": ["H1"]}]}}
    _, fix2 = DL.prove(_S(), page, got2, pr2, {}, False, {"facts": ["H1"]})
    assert any("empty cell" in f for f in fix2)


def test_confidentiality_mark_is_kept_and_its_loss_fails():
    from pptx import Presentation
    from pptx.util import Emu, Inches
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    for i in range(2):
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        sl.shapes.add_textbox(Inches(0.4), Inches(0.4), Inches(8), Inches(0.5)).text_frame.text = f"Title {i}"
        sl.shapes.add_textbox(Inches(0.4), Inches(7.05), Inches(4), Inches(0.3)).text_frame.text = "内部资料"
    blob = _pptx_bytes(prs)
    look = F.look_of(blob)
    assert any("内部资料" in t for t in look["footers"])
    assert "footer" in F.style_faults(look, {"footers": []})
    assert "footer" not in F.style_faults(look, look)
    s = DL.Sample(blob)
    assert any("内部资料" in t for t in s.frame.values())
    assert DL._hold_frame("内部资料") and not DL._hold_frame("page 3")


def test_left_does_not_flag_a_name_inside_the_kept_footer():
    from pptx import Presentation
    from pptx.util import Emu, Inches
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    sl.shapes.add_textbox(Inches(0.4), Inches(0.4), Inches(8), Inches(0.5)).text_frame.text = "Bakers sold 12 loaves"
    sl.shapes.add_textbox(Inches(0.4), Inches(7.05), Inches(8), Inches(0.3)).text_frame.text = "Larkspur Observatory  |  内部资料"
    blob = _pptx_bytes(prs)
    end = DL.check(["Larkspur Observatory", "Old title of the sample"], [], [{"slots": {}}], blob,
                   {"L1": "Bakers sold 12 loaves"}, frame=["Larkspur Observatory  |  内部资料"])
    assert "Larkspur Observatory" not in end["left"]
    assert end["lost"] == []
