"""Deck Studio: learn from an original deck with no model (studio/learn.py). The deck is built here, fictional."""
import base64
import io
import json
import time
from pathlib import Path

import pytest

from deck_engine import sources
from deck_engine.studio import learn, refs


def make_pptx() -> bytes:
    from PIL import Image
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Emu, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    blank = prs.slide_layouts[6]

    def box(slide, x, y, w, h, text, size=18, bold=False, color=None):
        tb = slide.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
        tf = tb.text_frame
        for i, line in enumerate(text.split("\n")):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            r = p.add_run()
            r.text = line
            r.font.size = Pt(size)
            r.font.bold = bold
            if color:
                r.font.color.rgb = RGBColor.from_string(color)
        return tb
    s = prs.slides.add_slide(blank)                                       # 1 cover
    box(s, 900000, 2400000, 8000000, 900000, "Example Co quarterly review", 40, True, "C7000B")
    box(s, 900000, 3400000, 8000000, 500000, "Fictional example data, not real", 18)
    s = prs.slides.add_slide(blank)                                       # 2 a table above its note
    box(s, 500000, 300000, 11000000, 600000, "Regional sales grew in every region", 28, True, "C7000B")
    t = s.shapes.add_table(4, 3, Emu(500000), Emu(1200000), Emu(11000000), Emu(2400000)).table
    for r, row in enumerate([["Region", "Sales", "Growth"], ["North", "120", "4.5"], ["South", "95", "3.1"], ["East", "80", "2.2"]]):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    box(s, 500000, 4000000, 11000000, 900000, "North leads on volume\nEast grows from a small base", 16)
    s = prs.slides.add_slide(blank)                                       # 3 a chart
    box(s, 500000, 300000, 11000000, 600000, "Orders rose four months running", 28, True, "C7000B")
    cd = CategoryChartData()
    cd.categories = ["Jan", "Feb", "Mar", "Apr"]
    cd.add_series("Orders", (10, 12, 15, 19))
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Emu(500000), Emu(1200000), Emu(7000000), Emu(4500000), cd)
    box(s, 8000000, 1200000, 3500000, 2000000, "Demand from new accounts\nRepeat orders steady", 16)
    s = prs.slides.add_slide(blank)                                       # 4 three cards side by side
    box(s, 500000, 300000, 11000000, 600000, "Three moves for next quarter", 28, True, "C7000B")
    for k, (head, text) in enumerate([("Price", "Hold list prices through the quarter"), ("People", "Two hires for the North team"),
                                      ("Product", "Ship the reporting module to all accounts")]):
        box(s, 500000 + k * 3800000, 1400000, 3400000, 2600000, f"{head}\n{text}\nOwner named in the plan", 16, False)
    s = prs.slides.add_slide(blank)                                       # 5 a picture of the person's own, with words
    box(s, 500000, 300000, 11000000, 600000, "The new warehouse floor", 28, True, "C7000B")
    im = Image.new("RGB", (800, 500), (40, 90, 160))
    b = io.BytesIO()
    im.save(b, "PNG")
    s.shapes.add_picture(io.BytesIO(b.getvalue()), Emu(500000), Emu(1200000), Emu(6500000), Emu(4000000))
    box(s, 7300000, 1200000, 4300000, 2000000, "Opened in March\nRacking for two shifts", 16)
    s.shapes.add_picture(io.BytesIO(b.getvalue()), Emu(11300000), Emu(6300000), Emu(500000), Emu(300000))   # a logo-sized picture
    s = prs.slides.add_slide(blank)                                       # 6 closing
    box(s, 3000000, 2800000, 6000000, 900000, "Thank you", 40, True)
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


@pytest.fixture(scope="module")
def deck_file(tmp_path_factory):
    p = tmp_path_factory.mktemp("learn") / "example-review.pptx"
    p.write_bytes(make_pptx())
    return p


def test_read_keeps_words_tables_charts_pictures_and_boxes(deck_file):
    d = learn.read_pptx(deck_file)
    assert [s["title"] for s in d["slides"]][:3] == ["Example Co quarterly review", "Regional sales grew in every region",
                                                     "Orders rose four months running"]
    t = next(e for e in d["slides"][1]["elements"] if e["kind"] == "table")
    assert t["rows"][1] == ["North", "120", "4.5"] and t["box"][0] == pytest.approx(500000 * 1920 / 12192000, abs=1)
    c = next(e for e in d["slides"][2]["elements"] if e["kind"] == "chart")
    assert c["chart"]["kind"] == "column" and c["chart"]["series"][0]["values"] == [10, 12, 15, 19]
    pics = [e for e in d["slides"][4]["elements"] if e["kind"] == "picture"]
    assert len(pics) == 2 and all(p.get("blob") for p in pics)
    assert learn.title_colour(d) == "#C7000B"


def test_rebuild_maps_each_slide_to_our_schema(deck_file):
    d = learn.read_pptx(deck_file)
    spec, info = learn.rebuild(d)
    assert [i["archetype"] for i in info] == ["cover", "table", "chart", "cards", "picture", "closing"]
    assert spec["style"] == {"pack": "huawei-review", "density": "dense", "accent": "#C7000B"}
    table = spec["slides"][1]
    assert table["layout"] == "stack" and [b["type"] for b in table["blocks"]] == ["table", "bullets"]   # table above its note
    t = table["blocks"][0]
    assert [c["label"] for c in t["columns"]] == ["Region", "Sales", "Growth"] and t["rows"][0] == {"c0": "North", "c1": 120, "c2": 4.5}
    chart = spec["slides"][2]
    assert chart["layout"] == "split" and chart["blocks"][0]["values"] == [10, 12, 15, 19]
    assert chart["blocks"][0]["weight"] > chart["blocks"][1]["weight"]            # the chart was the wider one
    assert spec["slides"][3]["layout"] == "columns" and len(spec["slides"][3]["blocks"]) == 3
    pic = [b for b in spec["slides"][4]["blocks"] if b["type"] == "image"]
    assert len(pic) == 1 and pic[0]["licence"] == "own" and pic[0]["src"].startswith("data:image/")   # the logo-sized one is not carried
    assert spec["slides"][5]["layout"] == "closing"


def test_scores_reward_the_same_picture_and_punish_a_different_one():
    from PIL import Image, ImageDraw

    def pic(boxes):
        im = Image.new("RGB", (1280, 720), "white")
        d = ImageDraw.Draw(im)
        for b in boxes:
            d.rectangle(b, fill=(200, 0, 11))
        b = io.BytesIO()
        im.save(b, "PNG")
        return b.getvalue()
    a = learn.measure(pic([(80, 60, 600, 300)]))
    b = learn.measure(pic([(760, 440, 1200, 700)]))
    slide = {"elements": [{"kind": "text", "text": "Sales grew", "box": [0, 0, 10, 10], "paras": [{"text": "Sales grew", "px": 20}]}]}
    same = learn.similarity(a, a, slide, {"layout": "auto", "blocks": [{"type": "bullets", "items": [{"text": "Sales grew"}]}]})
    diff = learn.similarity(a, b, slide, {"layout": "auto", "blocks": [{"type": "bullets", "items": [{"text": "Costs fell"}]}]})
    assert same["layout"] == 100 and same["colour"] == 100 and same["words"] == 100 and same["overall"] == 100
    assert diff["layout"] < 40 and diff["words"] == 0 and diff["overall"] < same["overall"] - 30
    assert a["accent"] and a["accent"].upper().startswith("#C")


def test_run_end_to_end_and_the_shared_skill_carries_no_content(deck_file, tmp_path):
    rep = learn.run(deck_file, tmp_path / "learn")
    assert rep["slides"] == 6 and rep["governance"]["fails"] == 0, [r["governance"] for r in rep["rows"]]
    html = (tmp_path / "learn" / "report.html").read_text(encoding="utf-8")
    assert "Original against rebuilt" in html and "data:image/jpeg;base64," in html
    if refs.soffice():   # pictures of the original: layout and colour are scored
        assert rep["pictures"] == 6 and rep["overall"] >= 60 and all(r.get("scores") for r in rep["rows"])
    else:                # no PowerPoint or LibreOffice: rebuilt, not scored, and the report says why
        assert rep["pictures"] == 0 and rep["overall"] is None
    sk = learn.export_skill(tmp_path / "learn", tmp_path / "skill", "Example Review")
    assert sk.name == "skill" and learn.check_skill(sk) == []
    text = "".join(p.read_text(encoding="utf-8") for p in sk.iterdir())
    for word in ("Regional", "North", "warehouse", "Orders rose", "120"):
        assert word not in text, word
    assert "huawei-review" in text and "#C7000B" in text
    pat = json.loads((sk / "patterns.json").read_text(encoding="utf-8"))
    assert [s["archetype"] for s in pat["slides"]][:3] == ["cover", "table", "chart"]
    # the gate fails a skill that carries words or a picture
    bad = tmp_path / "bad"
    bad.mkdir()
    for f in ("SKILL.md", "style.json"):
        (bad / f).write_text((sk / f).read_text(encoding="utf-8"), encoding="utf-8")
    (bad / "patterns.json").write_text(json.dumps({"slides": [{"archetype": "table", "title": "Regional sales grew"}]}), encoding="utf-8")
    assert learn.check_skill(bad) and "title" in learn.check_skill(bad)[0]
    (bad / "patterns.json").write_text(json.dumps({"slides": [{"archetype": "table", "fill": "data:image/png;base64,AAAA"}]}), encoding="utf-8")
    assert any("picture" in p for p in learn.check_skill(bad))


def test_split_overflows_keeps_every_block():
    spec = {"slides": [{"layout": "stack", "title": "A full page", "blocks": [{"type": "bullets", "items": [{"text": "x"}]}] * 4},
                       {"layout": "auto", "title": "Fine", "blocks": [{"type": "text", "text": ["y"]}]}]}
    report = {"slides": [{"i": 0, "issues": [{"rule": "overflow", "severity": "fail", "msg": "bl overflows by 90px"}]}, {"i": 1, "issues": []}]}
    out, where = learn.split_overflows(spec, report, [{}, {}])
    assert where == [[0, 1], [2]] and len(out["slides"]) == 3
    assert out["slides"][1]["title"] == "A full page (continued)" and sum(len(s["blocks"]) for s in out["slides"][:2]) == 4


def test_http_rebuild_compare_save_share_and_import(tmp_path, monkeypatch, policy, deck_file):
    from fastapi.testclient import TestClient

    from deck_engine.studio import app as studio
    from deck_engine.studio import model
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(model, "available", lambda *a, **k: False)
    saved = dict(sources.POLICY)
    try:
        c = TestClient(studio.create_app())
        pid = c.post("/api/projects").json()["id"]
        ref = c.post(f"/api/projects/{pid}/refs?filename=example-review.pptx", content=deck_file.read_bytes()).json()
        assert c.get(f"/api/projects/{pid}/refs/{ref['id']}/learn").status_code == 404
        job = c.post(f"/api/projects/{pid}/refs/{ref['id']}/learn").json()["job"]
        for _ in range(240):
            j = c.get(f"/api/jobs/{job}").json()
            if j["status"] != "running":
                break
            time.sleep(0.5)
        assert j["status"] == "done", j
        assert [s["key"] for s in j["stages"]] == ["read", "render", "compare"]
        rep = c.get(f"/api/projects/{pid}/refs/{ref['id']}/learn").json()
        assert rep["slides"] == 6 and "measured" not in rep["rows"][0]
        assert c.get(f"/api/projects/{pid}/refs/{ref['id']}/learn/rebuilt/2.png").headers["content-type"] == "image/png"
        assert c.get(f"/api/projects/{pid}/refs/{ref['id']}/learn/other/2.png").status_code == 404
        assert c.get(f"/api/projects/{pid}/refs/{ref['id']}/learn/report.html").status_code == 200
        assert c.get(f"/api/projects/{pid}").json()  # the project still reads
        lib = c.get("/api/settings").json()["library"]
        assert lib["references"] >= 1                                      # the rebuilt sample joined the house style
        assert c.post(f"/api/projects/{pid}/refs/{ref['id']}/learn/skill", json={"name": "!!"}).status_code == 422
        r = c.post(f"/api/projects/{pid}/refs/{ref['id']}/learn/skill", json={"name": "Example Review"})
        assert r.status_code == 200 and r.json()["name"] == "example-review", r.text
        assert [k["name"] for k in c.get("/api/skills").json()] == ["example-review"]
        z = c.get("/api/skills/example-review.zip")
        assert z.status_code == 200 and z.content[:2] == b"PK"
        assert c.get("/api/skills/..%2Fsecret.zip").status_code == 404
        up = c.post("/api/skills?filename=from-a-colleague.zip", content=z.content)
        assert up.status_code == 200 and up.json()["name"] == "from-a-colleague", up.text
        import zipfile
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as zf:
            zf.writestr("x/SKILL.md", "---\nname: x\n---\n")
            zf.writestr("x/style.json", json.dumps({"pack": "consult"}))
            zf.writestr("x/patterns.json", json.dumps({"slides": [{"archetype": "table", "title": "Customer secret"}]}))
        refused = c.post("/api/skills?filename=bad.zip", content=b.getvalue())
        assert refused.status_code == 422 and "title" in refused.json()["error"]
        assert c.post("/api/skills?filename=no.zip", content=b"not a zip").status_code == 422
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)


def test_libreoffice_renders_a_pptx_when_installed(deck_file, tmp_path):
    n = refs.render_libreoffice(deck_file, tmp_path / "pages", 3)
    if refs.soffice():
        assert n == 3 and (tmp_path / "pages" / "01.png").is_file()
    else:
        assert n == 0


def test_share_font_keeps_common_names_and_hides_the_rest():
    assert learn.share_font("Calibri") == "Calibri"
    assert learn.share_font("Project Codename Display") == "custom"
    assert learn.share_fonts(["Calibri", "Secret Project", "Calibri"]) == ["Calibri", "custom"]


def test_a_pdf_or_image_is_refused_for_rebuilding(tmp_path):
    p = tmp_path / "x.pdf"
    p.write_bytes(base64.b64decode("JVBERi0xLjQK"))
    with pytest.raises(learn.LearnError):
        learn.run(p, tmp_path / "out")
    assert Path(p).is_file()
