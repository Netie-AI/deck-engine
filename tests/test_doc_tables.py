"""Doc tables break the same way in the PDF and the DOCX (#73): a short table stays whole, a long
one starts where it falls and flows, no row splits across pages. The first tests need no browser;
the last lays the doc out in Chrome. Rows are fictional."""
import copy
import io
import zipfile

from conftest import load
from deck_engine import docs, docx_out

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _memo(n_rows, total=False):
    spec = copy.deepcopy(load("doc-memo.json"))
    t = next(b for b in spec["body"] if b["type"] == "table")
    t["rows"] = [{"m": f"Market {i}", "rev": 100 + i, "a": 5.0, "p": 6.0, "d": 1.0} for i in range(n_rows)]
    if total:
        t["total"] = {"m": "Total", "rev": 999, "a": 5.0, "p": 6.0, "d": 1.0}
    else:
        t.pop("total", None)
    return spec


def _pages_text(pdf: bytes) -> list[str]:
    from deck_engine import pdfread
    with pdfread.open_pdf(pdf) as d:
        return pdfread.texts(d)


def _rows(docx: bytes):
    """Body table rows (not the kpis table) as (cantSplit, tblHeader, keepNext on every paragraph)."""
    from lxml import etree
    xml = etree.fromstring(zipfile.ZipFile(io.BytesIO(docx)).read("word/document.xml"))
    tables = [t for t in xml.iter(W + "tbl") if "Market" in "".join(t.itertext())]
    assert len(tables) == 1
    out = []
    for tr in tables[0].iter(W + "tr"):
        trpr = tr.find(W + "trPr")
        tags = {c.tag for c in trpr} if trpr is not None else set()
        ps = list(tr.iter(W + "p"))
        out.append((W + "cantSplit" in tags, W + "tblHeader" in tags,
                    all(p.find(f"{W}pPr/{W}keepNext") is not None for p in ps)))
    return out


def test_keep_rule_counts_body_rows_and_total():
    assert docs.keeps_whole({"rows": [{}] * docs.KEEP_TABLE_ROWS})
    assert not docs.keeps_whole({"rows": [{}] * docs.KEEP_TABLE_ROWS, "total": {"m": "Total"}})
    assert not docs.keeps_whole({"rows": [{}] * (docs.KEEP_TABLE_ROWS + 1)})


def test_html_short_table_stays_whole_long_table_flows_rows_never_split():
    short, _ = docs.build_html(_memo(4, total=True))
    long, _ = docs.build_html(_memo(70))
    assert '<table class="tbl keep">' in short and '<table class="tbl">' in long
    for html in (short, long):
        assert ".tbl.keep{break-inside:avoid}" in html and ".tbl tr{break-inside:avoid}" in html
        assert ".tbl{width:100%;border-collapse:collapse;margin:2pt 0 10pt 0}" in html   # no blanket avoid


def _docx(spec):
    _, info = docs.build_html(spec)
    data, _ = docx_out.build(spec, info["pack"], info, {}, None)
    return data


def test_docx_short_table_keeps_together_long_table_flows():
    short = _rows(_docx(_memo(4, total=True)))
    assert len(short) == 6 and all(c for c, _, _ in short)               # no row splits
    assert [h for _, h, _ in short] == [True] + [False] * 5               # header repeats
    assert [k for _, _, k in short] == [True] * 5 + [False]               # whole: keepNext but the last
    long = _rows(_docx(_memo(70)))
    assert len(long) == 71 and all(c for c, _, _ in long)
    keep = [i for i, (_, _, k) in enumerate(long) if k]
    assert keep == [0, 1, 2, 69]    # keepNext binds a row to the next: header + 3 body rows, last 2 together


def _table_pages(spec):
    res = docs.render(spec, formats=("pdf",))
    assert res["report"]["fails"] == 0
    pages = _pages_text(res["files"]["doc.pdf"])
    rows = [[i for i in range(70) if f"Market {i}\n" in t + "\n" or f"Market {i} " in t] for t in pages]
    return pages, rows


def test_long_table_starts_on_the_page_it_falls_on():
    """Before #73 the whole 70-row table jumped to the next page and left page 1 half empty."""
    spec = _memo(70)
    spec["body"] = [b for b in spec["body"] if b["type"] != "chart"]       # room on page 1
    pages, rows = _table_pages(spec)
    assert "What has to be true" in pages[0] and 0 in rows[0]
    last = max(i for i, r in enumerate(rows) if r)
    assert last > 0 and all("Revenue (S$m)" in pages[i] for i in range(last + 1) if rows[i])   # header repeats
    assert sorted(x for r in rows for x in r) == list(range(70))                                # every row once


def test_long_table_leaves_no_lone_rows():
    """The memo with its chart leaves room for 2 rows on page 1: the table moves with its heading
    instead of leaving the header and a lone row there; no page ends the table with one row."""
    pages, rows = _table_pages(_memo(70))
    on = [r for r in rows if r]
    assert len(on[0]) >= 3 and len(on[-1]) >= 2, [len(r) for r in on]
    first = next(i for i, r in enumerate(rows) if r)
    assert "By market" in pages[first]


def test_a_two_row_table_is_not_tied_to_the_heading_after_it():
    """The keep-with-next of the first rows must stop inside the table: on the last row it reaches past the
    table, and a short table that fits its page moved to the next one with the heading below it."""
    from pathlib import Path
    import json
    spec = json.loads((Path(docs.__file__).parents[1] / "doc_studio/examples/probation-en.json").read_text("utf-8"))
    pages = _pages_text(docs.render(spec, formats=("pdf",))["files"]["doc.pdf"])
    assert "Goals for the next 90 days" in pages[0] and "Support I need" in pages[1]
