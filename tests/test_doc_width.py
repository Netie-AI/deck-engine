"""Doc governance: anything wider than the text block fails (#49). Chrome would shrink every PDF
page to fit it, or cut it off. The first tests need no browser; the last two lay the doc out in Chrome."""
import copy

import pytest

from conftest import load
from deck_engine import docs, engine

URL = "https://example.invalid/" + "a" * 160          # 184 characters, no break opportunity


def _probe(table_cols=3, url=True):
    spec = copy.deepcopy(load("doc-memo.json"))
    cols = [{"key": "r", "label": "Region"}] + [{"key": f"m{i}", "label": f"Metric column {i + 1}", "format": "num"}
                                                 for i in range(table_cols)]
    rows = [dict({"r": f"Region {r}"}, **{f"m{i}": 1000000 + r * 1234 + i + 0.55 for i in range(table_cols)}) for r in range(4)]
    spec["body"] = [{"type": "heading", "level": 1, "text": "Probe (fictional data)"},
                    {"type": "table", "caption": "Fictional numbers", "columns": cols, "rows": rows, "source": "fictional"}]
    if url:
        spec["body"].append({"type": "paragraph", "text": "A long unbroken token: " + URL})
    return spec


def test_each_block_is_tagged_and_text_wraps_long_tokens():
    spec = load("doc-annual-report.json")
    html, _ = docs.build_html(spec)
    for i, b in enumerate(spec["body"]):
        if b.get("type") != "toc":
            assert f'data-b="{i}"' in html, (i, b.get("type"))
    assert ".doc p,.doc li,.doc blockquote,.doc .callout,.doc .caption" in html and "overflow-wrap:break-word" in html


def test_overflow_issue_names_the_block():
    body = _probe()["body"]
    out = docs.overflow_issues([{"b": 1, "dx": 96, "text": "RegionMetric"}, {"b": None, "dx": 5, "text": "x"}], body)
    assert [o["severity"] for o in out] == ["fail", "fail"] and {o["rule"] for o in out} == {"overflow"}
    assert out[0]["msg"].startswith("body[1] (table) is 96px wider than the text block")
    assert out[1]["msg"].startswith("title or cover is 5px")
    assert docs.overflow_issues(None, body) == []


def test_long_token_wraps_and_passes():
    rep = docs.render(_probe(table_cols=3), formats=("pdf",))["report"]
    assert not [i for i in rep["issues"] if i["rule"] == "overflow"], rep["issues"]
    assert rep["fails"] == 0


def test_too_wide_table_fails_and_strict_refuses():
    spec = _probe(table_cols=11, url=False)
    rep = docs.render(spec, formats=("pdf",))["report"]
    over = [i for i in rep["issues"] if i["rule"] == "overflow"]
    assert len(over) == 1 and over[0]["msg"].startswith("body[1] (table) is ") and not rep["ok"]
    with pytest.raises(engine.QualityError):
        docs.render(spec, formats=("pdf",), strict=True)


def test_a_long_token_in_a_table_cell_wraps_in_its_column():
    assert docs._cell_html("North & South, 1,250.5") == "North &amp; South, 1,250.5"       # ordinary cells are untouched
    assert docs._cell_html(URL).replace("<wbr>", "") == URL and "<wbr>" in docs._cell_html(URL)
    spec = _probe(table_cols=2, url=False)
    spec["body"][1]["rows"][0]["r"] = URL
    rep = docs.render(spec, formats=("pdf",))["report"]
    assert not [i for i in rep["issues"] if i["rule"] == "overflow"], rep["issues"]
