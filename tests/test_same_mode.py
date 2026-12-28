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
from reportlab.pdfgen import canvas

from deck_engine.studio import any_sample as A
from deck_engine.studio import same, same_fidelity as F
from deck_engine.studio import same_learn as L
from deck_engine.studio import same_see as V
from deck_engine.studio import same_vary as Y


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
    assert any(h[1:3] < "40" for h in hexes)           # a dark title bar
    assert s["regions"] or s["charts"]
    assert s["align"]["cols"] >= 1
    text = V.prompt_of(s)
    assert "Old pump plan" in text and "Palette:" in text
    boxes = V.to_boxes(s)
    assert any(b.get("text") == "Old pump plan" for b in boxes)


def test_native_chart_waterfall_and_combo():
    wf = V.native_chart({"kind": "waterfall", "categories": ["S", "A", "B", "E"],
                         "series": [{"name": "", "values": [10, 3, -2, 11]}], "totals": [0, 3]})
    assert wf and wf["chart"] == "waterfall" and wf["values"] == [10, 3, -2, 11]
    cb = V.native_chart({"kind": "combo", "categories": ["Q1", "Q2", "Q3"],
                         "series": [{"name": "bars", "values": [1, 2, 3]},
                                    {"name": "line", "values": [2, 2, 4], "type": "line"}]})
    assert cb and cb["chart"] == "combo" and any(x.get("type") == "line" for x in cb["series"])


def test_fidelity_identical_is_high_and_missing_vision_is_skipped():
    png = slide_png()
    got = F.score(png, png)
    assert got["score"] >= 85 and got["vision"] == "local"
    q = F.quality(png)
    assert q["ok"] and q["score"] >= 55
    skip = F.judge(png, png, None)
    assert skip["vision"] == "skipped" and skip["why"]
    assert F.skipped()["score"] is None


def test_pdf_and_picture_rebuild_without_a_vision_model():
    name, blob, note = A.native("plan.pdf", wide_pdf(), see=False)
    assert name.endswith(".pptx") and "观感核对已跳过" in note
    assert A.MAX_PAGES == 80
    pic, pptx, pnote = A.native("shot.png", slide_png(), "deck", see=False)
    assert pic.endswith(".pptx") and "观感核对已跳过" in pnote


def test_learn_type_and_style_are_separate_and_selectable(tmp_path):
    struct = [V.page(slide_png(), (960, 540), lines=[
        {"text": "cover", "box": [36, 22, 200, 56], "size": 22, "color": "#FFFFFF", "bold": True}])]
    run = {"at": 1, "sample": "plan", "request": "old pump plan deck"}
    sample = {"name": "plan", "say": "1 page"}
    pages = [{"role": "cover", "charts": struct[0].get("charts"), "tables": []}]
    got = L.remember(tmp_path, "p" * 12, run, sample, pages, struct, topic="pump-plan")
    assert got["type"]["class"] == "type" and got["style"]["class"] == "style"
    assert got["type"]["id"] != got["style"]["id"]
    ids = {k["id"]: k for k in L.kinds(tmp_path)}
    assert got["type"]["id"] in ids and ids[got["type"]["id"]]["class"] == "type"
    assert got["style"]["id"] in ids and ids[got["style"]["id"]]["class"] == "style"
    n = L.needs_of(tmp_path, got["type"]["id"])
    assert n["ideas"] and n["sources"]
    assert "封面" in n["ideas"][0]["zh"] or "p1" in n["ideas"][0]["id"]
    assert n["sources"][0]["where"]


def test_topic_grouping_merges_later_decks(tmp_path):
    sample = {"name": "a", "say": ""}
    a = L.remember(tmp_path, "a" * 12, {"at": 1, "sample": "a", "request": "pump"}, sample,
                   [{"role": "cover"}, {"role": "chart"}], [], topic="pump-plan")
    b = L.remember(tmp_path, "b" * 12, {"at": 2, "sample": "b", "request": "pump again"}, sample,
                   [{"role": "cover"}, {"role": "chart"}, {"role": "table"}], [], topic="pump-plan")
    assert a["type"]["id"] == b["type"]["id"]
    k = next(x for x in L.kinds(tmp_path) if x["id"] == a["type"]["id"])
    assert k["pages"] >= 3
    topics = {t["slug"]: t for t in L.topics(tmp_path)}
    assert "pump-plan" in topics and len(topics["pump-plan"]["runs"]) == 2


def test_export_install_is_structure_only(tmp_path):
    sample = {"name": "plan", "say": ""}
    got = L.remember(tmp_path, "c" * 12, {"at": 1, "sample": "plan", "request": "x"}, sample,
                     [{"role": "cover"}], [{"palette": [{"hex": "#1F4E79", "share": 0.2}]}], topic="share-me")
    out = tmp_path / "pack.zip"
    rec = L.export_kind(tmp_path, got["type"]["id"], out)
    assert out.is_file() and rec["kinds"]
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert any(n.endswith("kind.json") for n in names)
        raw = z.read(next(n for n in names if n.endswith("kind.json"))).decode("utf-8")
        assert "Old pump" not in raw and "E2047" not in raw
    other = tmp_path / "other"
    other.mkdir()
    inst = L.install_kind(other, out.read_bytes())
    assert inst["kinds"]["installed"] or inst["kinds"]["kept_yours"] or inst["kinds"]["refused"] == []


def test_variations_are_distinct_and_quality_gated():
    struct = V.page(slide_png(), (960, 540), lines=[
        {"text": "Old pump plan", "box": [36, 22, 400, 56], "size": 28, "color": "#FFFFFF", "bold": True}])
    slides = Y.specs(struct, n=3, ask=None, seed=1)
    assert len(slides) == 3
    packs = {s.get("pack") for s in slides}
    xs = [round(next(b["x"] for b in s["boxes"] if b.get("role") == "title"), 3) for s in slides if any(b.get("role") == "title" for b in s["boxes"])]
    assert len(packs) > 1 or (xs and len(set(xs)) > 1)
    rows = Y.make(struct, n=3, ask=None, seed=1)
    assert rows and all(r.get("quality") for r in rows)
    assert any(r.get("ok") for r in rows)


def test_add_sample_picture_stores_structure(tmp_path):
    s = same.add_sample(tmp_path, "shot.png", slide_png(), "deck")
    assert s["kind"] == "deck" and s.get("has_struct")
    meta = json.loads((tmp_path / "same" / "samples" / s["id"] / "sample.json").read_text("utf-8"))
    assert meta.get("struct") and (tmp_path / "same" / "samples" / s["id"] / "page.png").is_file()
    v = same.vary_sample(tmp_path, s["id"], n=2, seed=3)
    assert v["items"] and v["faithful"]


def test_leaks_gate_keeps_new_keys():
    from deck_engine.studio.cases import share
    assert "sources" in share.KEYS and "class" in share.KEYS and "topic" in share.KEYS
