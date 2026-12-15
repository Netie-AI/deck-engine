"""kb_editable: a KB page whose original is a PPTX comes back as an editable spec with its exact points, cells and
title, renders to a PPTX with a native chart holding those points; picture pages go through from_image.
All data here is fictional."""
import io
import json
import os
import shutil
import sqlite3
import stat
from pathlib import Path

from PIL import Image, ImageDraw

from deck_engine.studio import kb_editable, kb_extract, learn

POINTS = [12.5, 14.25, 13.0, 17.75, 21.5, 19.0, 24.125, 26.0, 25.5, 28.75, 31.0, 30.25, 33.5, 35.0, 34.25, 38.5, 41.0]
CATS = [f"W{i + 1}" for i in range(len(POINTS))]          # 17 points: more than the compare run's 15
SECOND = [v - 3 for v in POINTS]
CELLS = [["Region", "Orders", "Share"], ["North", "1,204", "12.5%"], ["South", "987", "9.8%"],
         ["East", "2,310", "23.0%"], ["West", "640", "6.4%"]]
TITLE = "Weekly orders of the fictional shop rose to 41"


def make_pptx(path: Path) -> Path:
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[5])          # title only
    s.shapes.title.text = TITLE
    cd = CategoryChartData()
    cd.categories = CATS
    cd.add_series("Orders", POINTS)
    cd.add_series("Returns", SECOND)
    s.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(0.5), Inches(1.6), Inches(7.5), Inches(5.2), cd)
    t = s.shapes.add_table(len(CELLS), 3, Inches(8.3), Inches(1.6), Inches(4.6), Inches(3)).table
    for i, row in enumerate(CELLS):
        for j, v in enumerate(row):
            t.cell(i, j).text = v
    prs.save(str(path))
    return path


def bundle(tmp: Path) -> tuple[Path, Path, Path]:
    (tmp / "src").mkdir()
    src = make_pptx(tmp / "src" / "fictional-shop.pptx")
    out, work = tmp / "kb", tmp / "kb-work"
    kb_extract.run([src], out, "demo", render=False, work=work)
    page = next(out.glob("demo/*/p001.json"))
    im = Image.new("RGB", (1280, 720), "white")              # a stand-in page picture for the fidelity score
    d = ImageDraw.Draw(im)
    d.rectangle([40, 30, 900, 70], fill=(30, 30, 30))
    d.line([(60, 600), (300, 450), (600, 300), (760, 160)], fill=(40, 90, 200), width=6)
    d.rectangle([820, 130, 1240, 400], outline=(120, 120, 120), width=2)
    im.save(page.with_name("p001.page.jpg"))
    kb_extract.index(out)
    return out, work, src


def test_pptx_page_keeps_points_cells_and_title(tmp_path):
    kb, work, _src = bundle(tmp_path)
    res = kb_editable.run(kb, images="off")
    assert res.get("done") == 1, res
    c = kb_editable.db(kb)
    row = c.execute("select source, status, spec, charts, tables, points, fidelity, words, pptx from editable").fetchone()
    source, status, spec, charts, tables, points, fid, words, pptx = row
    assert (source, status, charts, tables) == ("pptx", "done", 1, 1)
    spec = json.loads(spec)
    sl = spec["slides"][0]
    assert sl["title"] == TITLE
    chart = next(b for b in sl["blocks"] if b["type"] == "chart")
    assert chart["chart"] == "line" and chart["categories"] == CATS
    assert [s["values"] for s in chart["series"]] == [POINTS, SECOND]     # every point, both series, exact
    assert points == 2 * len(POINTS)
    table = next(b for b in sl["blocks"] if b["type"] == "table")
    keys = [col["key"] for col in table["columns"]]
    assert [col["label"] for col in table["columns"]] == CELLS[0]
    assert [[r[k] for k in keys] for r in table["rows"]] == CELLS[1:]  # cells as written: "1,204", "12.5%"
    assert fid is not None and 0 < fid <= 100 and words == 100.0
    # the rendered PPTX has a native chart with the same points and a native table
    from pptx import Presentation
    prs = Presentation(str(kb / pptx))
    shapes = list(prs.slides[0].shapes)
    ch = next(s for s in shapes if getattr(s, "has_chart", False) and s.has_chart).chart
    got = [[v for v in s.values] for p in ch.plots for s in p.series]
    assert got == [POINTS, SECOND] and [str(x) for x in ch.plots[0].categories] == CATS
    tb = next(s for s in shapes if getattr(s, "has_table", False) and s.has_table).table
    assert tb.cell(1, 1).text == "1,204" and tb.cell(3, 2).text == "23.0%"
    # resumable: a second run has nothing to do; get re-renders the stored spec
    assert kb_editable.run(kb, images="off")["todo"] == 0
    ref = c.execute("select ref from editable").fetchone()[0]
    assert kb_editable.get(kb, ref, tmp_path / "again.pptx").stat().st_size > 10000
    s = kb_editable.status_of(c)
    assert s["by_status"] == {"done": 1} and s["charts"] == 1 and s["points"] == 2 * len(POINTS)


def test_original_found_by_inventory_map_or_sha_when_work_folder_is_gone(tmp_path):
    kb, work, src = bundle(tmp_path)
    shutil.rmtree(work)
    mount = tmp_path / "mount"
    src.parent.rename(mount)                                             # the store is mounted somewhere else here
    assert kb_editable.run(kb, images="off")["no_source"] == 1          # blank decks are never used
    st = kb_editable.db(kb).execute("select status, error from editable").fetchone()
    assert st[0] == "no_source" and "--src-root" in st[1]
    assert str(src) in (kb / "inventory.csv").read_text(encoding="utf-8")
    res = kb_editable.run(kb, images="off", maps=[(str(src.parent), str(mount))])
    assert res.get("done") == 1, res                                     # inventory path, remapped
    c = kb_editable.db(kb)
    c.execute("delete from editable")
    c.commit()
    (mount / src.name).rename(mount / "renamed.pptx")
    assert kb_editable.run(kb, images="off", roots=[mount]).get("done") == 1   # matched by sha256 under --src-root


def test_compare_mode_still_cuts_and_exact_mode_does_not(tmp_path):
    deck = learn.read_pptx(make_pptx(tmp_path / "d.pptx"))
    s = deck["slides"][0]
    cut, _ = learn.rebuild_slide(s, "chart")
    exact, _ = learn.rebuild_slide(s, "chart", lim=learn.EXACT)
    ch_cut = next(b for b in cut["blocks"] if b["type"] == "chart")
    ch_exact = next(b for b in exact["blocks"] if b["type"] == "chart")
    assert len(ch_cut["categories"]) == 15 and len(ch_exact["categories"]) == 17
    t_cut = next(b for b in cut["blocks"] if b["type"] == "table")
    assert t_cut["rows"][0]["c1"] == 1204                                 # the compare run reads numbers


FAKE = r'''#!/usr/bin/env python3
import json, os, sys
p = sys.argv[sys.argv.index("-p") + 1]
log = os.environ["FAKE_LOG"]
n = len(open(log).read().split("\n=====\n")) if os.path.exists(log) else 1
open(log, "a").write(p + "\n=====\n")
spec = {"kind": "deck", "meta": {"title": "Fictional", "lang": "en"}, "style": {"pack": "consult"},
  "slides": [{"layout": "canvas", "title": "Sales by quarter, fictional", "boxes": [
    {"x": 0.04, "y": 0.04, "w": 0.8, "h": 0.08, "text": "Sales by quarter, fictional", "size": 44, "bold": True, "role": "title"},
    {"x": 0.04, "y": 0.18, "w": 0.55, "h": 0.7, "chart": {"chart": "column", "categories": ["Q1", "Q2", "Q3"],
       "values": [3.1, 4.4, 5.2], "estimated": True}},
    {"x": 0.62, "y": 0.18, "w": 0.34, "h": 0.4, "block": {"type": "table",
       "columns": [{"key": "a", "label": "Item"}, {"key": "b", "label": "Value"}],
       "rows": [{"a": "Alpha", "b": "12"}, {"a": "Beta", "b": "7"}]}},
    {"x": 0.62, "y": 0.62, "w": 0.2, "h": 0.25, "image": {"src": "crop:0.6,0.6,0.85,0.9", "licence": "own"}}]}]}
if os.environ.get("FAKE_BAD_FIRST") == "1" and n == 1:
    spec["slides"][0]["boxes"][1]["chart"]["chart"] = "pie3d"
print(json.dumps({"is_error": False, "result": json.dumps(spec)}))
'''


def fake_cli(tmp: Path, monkeypatch) -> Path:
    b = tmp / "bin"
    b.mkdir()
    f = b / "claude"
    f.write_text(FAKE)
    f.chmod(f.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{b}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_LOG", str(tmp / "prompts.log"))
    return tmp / "prompts.log"


def slide_picture(path: Path) -> Path:
    im = Image.new("RGB", (1280, 720), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([50, 30, 1000, 80], fill=(20, 20, 20))
    for i, h in enumerate((200, 280, 330)):
        d.rectangle([100 + i * 200, 620 - h, 220 + i * 200, 620], fill=(40, 90, 200))
    d.ellipse([800, 450, 1050, 640], fill=(200, 120, 40))
    im.save(path)
    return path


def test_from_image_validates_repairs_renders_and_marks_estimates(tmp_path, monkeypatch):
    from deck_engine.studio import from_image
    log = fake_cli(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_BAD_FIRST", "1")
    img = slide_picture(tmp_path / "slide.png")
    rep = from_image.convert(img, tmp_path / "out" / "slide", rounds=2, ask=from_image.runner("claude"))
    r1, r2 = rep["rounds"]
    assert r1.get("schema_errors") and "score" not in r1                  # round 1 refused by the schema
    assert "score" in r2 and rep["best_round"] == 2
    prompts = log.read_text().split("\n=====\n")
    assert "schema:" in prompts[1] and "pie3d" in prompts[1]             # the errors went back to the model
    assert str(img) in prompts[0] and "skill-pack.md" in prompts[0]       # it reads the picture and the /skills pack
    for ext in (".pptx", ".json", ".png", ".report.json"):
        assert (tmp_path / "out" / f"slide{ext}").is_file()
    spec = json.loads((tmp_path / "out" / "slide.json").read_text())
    box = spec["slides"][0]["boxes"][1]["chart"]
    assert box["note"] == from_image.ESTIMATED and "estimated" not in box
    assert "estimated from the picture" in spec["slides"][0]["notes"]
    assert spec["slides"][0]["boxes"][3]["image"]["src"] == "slide.parts/crop-1.png"
    saved = json.loads((tmp_path / "out" / "slide.report.json").read_text())
    assert saved["charts"] == [{"kind": "column", "title": "", "estimated": True, "categories": ["Q1", "Q2", "Q3"],
                                "series": [{"name": "", "values": [3.1, 4.4, 5.2]}]}]
    assert saved["estimated"]["charts"] == from_image.ESTIMATED and saved["tables"] == 1 and saved["pictures"] == 1
    from pptx import Presentation
    prs = Presentation(str(tmp_path / "out" / "slide.pptx"))
    ch = next(s for s in prs.slides[0].shapes if getattr(s, "has_chart", False) and s.has_chart).chart
    assert list(ch.plots[0].series[0].values) == [3.1, 4.4, 5.2]
    assert "estimated" in prs.slides[0].notes_slide.notes_text_frame.text


def test_from_image_fails_cleanly_when_no_round_validates(tmp_path):
    from deck_engine.studio import from_image
    img = slide_picture(tmp_path / "s.png")
    try:
        from_image.convert(img, tmp_path / "o", rounds=2, ask=lambda text, im: '{"kind": "deck", "slides": [{"layout": "nope"}]}')
    except from_image.FromImageError:
        pass
    else:
        raise AssertionError("expected FromImageError")
    rep = json.loads((tmp_path / "o.report.json").read_text())
    assert rep["status"] == "failed" and len(rep["rounds"]) == 2


def test_picture_page_goes_through_from_image(tmp_path, monkeypatch):
    fake_cli(tmp_path, monkeypatch)
    kb = tmp_path / "kb"
    (kb / "demo" / "fpdf").mkdir(parents=True)
    slide_picture(kb / "demo" / "fpdf" / "p001.page.jpg")
    k = sqlite3.connect(kb / "kb.sqlite")
    k.execute("create table items(item text primary key, kb_set text, sha256 text, type text, pages int, source text)")
    k.execute("create table pages(ref text primary key, kb_set text, item text, n int, kind text, page_jpg text)")
    k.execute("insert into items values('fpdf','demo','abc','pdf',1,'x.pdf')")
    k.execute("insert into pages values('local/demo/fpdf/p001','demo','fpdf',1,'pdf','demo/fpdf/p001.page.jpg')")
    k.commit()
    assert kb_editable.run(kb, images="off")["no_model"] == 1            # no model: recorded, not failed
    res = kb_editable.run(kb, images="claude", rounds=1)
    assert res.get("done") == 1, res
    row = kb_editable.db(kb).execute("select source, status, estimated, charts, tables, pictures, pptx from editable").fetchone()
    assert row[:6] == ("image", "done", 1, 1, 1, 1) and (kb / row[6]).is_file()
