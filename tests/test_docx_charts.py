"""Native Word charts in the DOCX (docx_charts.py). No browser: build_html and docx_out.build only."""
import copy
import io
import re
import zipfile

from conftest import load, make_logo_png
from deck_engine import docs, docx_charts, docx_out


def _docx(spec):
    html, info = docs.build_html(spec)
    data, notes = docx_out.build(spec, info["pack"], info, {}, None)
    return data, notes, info


def _chart_blocks(spec):
    return [b for b in spec["body"] if b.get("type") == "chart"]


def test_report_charts_are_native_with_the_spec_numbers():
    spec = load("doc-annual-report.json")
    data, notes, info = _docx(spec)
    got = docx_charts.read_back(data)
    want = _chart_blocks(spec)
    assert len(got) == len(want) == 2
    for g, b in zip(got, want):
        assert g["plots"] == ["barChart"] and g["workbook"]
        assert g["categories"] == [str(c) for c in b["categories"]]
        vals = b.get("series") or [{"values": b.get("values")}]
        assert g["series"] == [[float(v) for v in s["values"]] for s in vals]
    assert sum("is a native Word chart" in n for n in notes) == 2
    assert not any("chart" in n and "picture" in n for n in notes)
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    assert "word/charts/chart1.xml" in names and "word/embeddings/Microsoft_Excel_Sheet2.xlsx" in names
    ct = z.read("[Content_Types].xml").decode()
    assert 'PartName="/word/charts/chart2.xml" ContentType="application/vnd.openxmlformats-officedocument.drawingml.chart+xml"' in ct
    # the chart's workbook link points at a relationship the chart part really has
    chart = z.read("word/charts/chart1.xml").decode()
    rels = z.read("word/charts/_rels/chart1.xml.rels").decode()
    rid = chart.split("<c:externalData r:id=\"")[1].split("\"")[0]
    assert f'Id="{rid}"' in rels and "../embeddings/Microsoft_Excel_Sheet1.xlsx" in rels
    # the workbook opens and holds the same numbers
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(z.read("word/embeddings/Microsoft_Excel_Sheet1.xlsx"))).active
    first = _chart_blocks(spec)[0]
    vals = (first.get("series") or [{"values": first.get("values")}])[0]["values"]
    assert [float(c.value) for c in ws["B"][1:]] == [float(v) for v in vals]
    # the doc check reads them back
    checks = docx_out.check(data, info["pack"], notes)
    assert [c for c in checks if "native charts" in c["msg"]][0]["ok"]
    # docPr ids stay unique (Word refuses duplicates)
    doc = z.read("word/document.xml").decode()
    ids = re.findall(r'<wp:docPr id="(\d+)"', doc)
    assert len(ids) == len(set(ids))


def test_waterfall_memo_is_native():
    spec = load("doc-memo.json")
    data, notes, _ = _docx(spec)
    got = docx_charts.read_back(data)
    assert len(got) == 1 and got[0]["plots"] == ["barChart"] and got[0]["workbook"]


def test_scatter_and_marks_stay_pictures_and_say_so():
    spec = copy.deepcopy(load("doc-annual-report.json"))
    i = next(j for j, b in enumerate(spec["body"]) if b.get("type") == "chart")
    spec["body"][i] = {"type": "chart", "chart": "scatter", "caption": "Fictional points",
                       "series": [{"name": "a", "points": [[1, 2], [2, 3], [3, 5]]}], "source": "example"}
    html, info = docs.build_html(spec)
    assert docx_charts.why_not(next(f for f in info["figures"] if f["i"] == i)["native"])
    pngs = {f["i"]: make_logo_png() for f in info["figures"] if f["kind"] == "chart"}
    data, notes = docx_out.build(spec, info["pack"], info, pngs, None)
    assert any(f"body[{i}] chart stays a picture" in n for n in notes)
    assert any(f"body[{i}] chart inserted as a picture" in n for n in notes)
    assert len(docx_charts.read_back(data)) == 1
    assert docx_charts.why_not({"chart": "column", "marks": [{"kind": "note"}]}) == "annotations (marks) are drawn as shapes"


def test_dumbbell_native_without_change_labels_picture_with_them():
    base = {"type": "chart", "chart": "dumbbell", "caption": "Fictional before and after",
            "categories": ["North", "South", "East"], "source": "example data",
            "series": [{"name": "Before", "values": [40, 52, 61]}, {"name": "After", "values": [55, 50, 70]}]}
    for change, native in ((False, True), (True, False)):
        spec = copy.deepcopy(load("doc-memo.json"))
        spec["body"] = [dict(base, change=change)]
        html, info = docs.build_html(spec)
        pngs = {f["i"]: make_logo_png() for f in info["figures"] if f["kind"] == "chart"}
        data, notes = docx_out.build(spec, info["pack"], info, pngs, None)
        got = docx_charts.read_back(data)
        if native:
            assert len(got) == 1 and got[0]["plots"] == ["lineChart"]
            assert got[0]["series"] == [[40.0, 52.0, 61.0], [55.0, 50.0, 70.0]]
        else:
            assert got == [] and any("chart stays a picture: annotations" in n for n in notes)
