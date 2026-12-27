"""Product catalog harness: schema, plan, checks, and an end-to-end render of the two examples.
Fictional data only. No network, no key.
"""
import copy
import json
from pathlib import Path

import pytest

from doc_studio.catalog import EXAMPLES, LOOKS, check, html as H, plan, render, validate

EX_N = json.loads((EXAMPLES / "northline-instruments.json").read_text(encoding="utf-8"))
EX_P = json.loads((EXAMPLES / "pebble-cloud.json").read_text(encoding="utf-8"))


def test_examples_validate_and_say_they_are_fictional():
    for data in (EX_N, EX_P):
        assert validate(data) == [], validate(data)
        blob = json.dumps(data, ensure_ascii=False).lower()
        assert data["example"] is True
        assert "example" in blob and "not real" in blob
        assert data["look"] in LOOKS


def test_the_two_examples_use_different_looks_and_page_sizes():
    n, p = plan(EX_N), plan(EX_P)
    assert n["look"] == "family" and n["size_mm"] == (210, 297)
    assert p["look"] == "spread" and p["size_mm"] == (297, 210)
    assert {e["id"] for e in n["contents"]} == set(n["products"])
    assert {e["id"] for e in p["contents"]} == set(p["products"])


def test_an_image_without_a_licence_is_refused():
    data = copy.deepcopy(EX_N)
    data["products"][0]["image"] = {"art": "mesh"}
    err = validate(data)
    assert any("licence" in e for e in err)


def test_empty_spec_prints_as_missing_and_is_not_filled_in():
    planned = plan(EX_N)
    html = H.build(EX_N, planned)
    assert "missing" in html
    # Trace-4 Probe ports is empty in the input; the HTML must not invent a number for it
    assert "Probe ports" in html
    # the comparison table on the Trace family page holds both models
    fam = next(pg for pg in planned["pages"] if pg["type"] == "family" and pg.get("series") == "Trace")
    row = next(r for r in fam["rows"] if r["item"] == "Probe ports")
    assert row["values"]["trace-2"] == "2" and row["values"]["trace-4"] is None
    rep = check(EX_N, html=html, planned=planned)
    assert not [i for i in rep["issues"] if i["rule"] == "untraced"], rep["issues"]


def test_an_invented_figure_fails_grounding():
    planned = plan(EX_N)
    html = H.build(EX_N, planned).replace(">Trace-2<", ">Trace-2 99991 seats<", 1)
    rep = check(EX_N, html=html, planned=planned)
    assert any(i["rule"] == "untraced" and "99991" in i["msg"] for i in rep["issues"])


def test_contents_lists_every_product_once_with_a_page_number():
    planned = plan(EX_N)
    ids = [e["id"] for e in planned["contents"]]
    assert ids == planned["products"]
    assert all(e["page"] and e["page"] > 1 for e in planned["contents"])
    html = H.build(EX_N, planned)
    for e in planned["contents"]:
        assert f'data-id="{e["id"]}"' in html
        assert f'data-to="{e["page"]}"' in html
    rep = check(EX_N, html=html, planned=planned)
    assert not [i for i in rep["issues"] if i["rule"] == "contents"], rep["issues"]


def test_reference_catalog_names_are_refused():
    data = copy.deepcopy(EX_P)
    data["products"][0]["name"] = "Cincom clone"
    html = H.build(data, plan(data))
    rep = check(data, html=html)
    assert any(i["rule"] == "leak" for i in rep["issues"])


def test_lineup_defaults_to_a3_landscape():
    data = {
        "kind": "catalog", "title": "Grid example", "look": "lineup", "example": True,
        "note": "Example data, not real",
        "brand": {"name": "Example Co", "accent": "#1F4E9E"},
        "products": [
            {"id": "a", "name": "Alpha", "category": "one", "form": "module", "use": "First",
             "bullets": ["One"], "specs": [{"item": "Seats", "unit": "users", "value": "10"}]},
            {"id": "b", "name": "Beta", "category": "one", "form": "app", "use": "Second",
             "bullets": ["Two"], "specs": [{"item": "Seats", "unit": "users", "value": "20"}]},
        ],
    }
    assert validate(data) == []
    planned = plan(data)
    assert planned["look"] == "lineup" and planned["size_mm"] == (420, 297)
    assert [pg["type"] for pg in planned["pages"]][0] == "cover"
    assert "grid" in [pg["type"] for pg in planned["pages"]]


def test_leftover_mustache_fails():
    planned = plan(EX_P)
    html = H.build(EX_P, planned).replace("Pebble Ledger", "{{product.name}}", 1)
    rep = check(EX_P, html=html, planned=planned)
    assert any(i["rule"] == "placeholder" for i in rep["issues"])


def test_html_check_of_both_examples_passes():
    for data in (EX_N, EX_P):
        planned = plan(data)
        html = H.build(data, planned)
        rep = check(data, html=html, planned=planned)
        assert rep["ok"], rep["issues"]


def test_examples_render_and_pass_checks(tmp_path, needs_browser):
    """Chrome PDF of both example catalogs. Fails on CI if Chrome is missing."""
    reports = {}
    for data, name in ((EX_N, "northline"), (EX_P, "pebble")):
        dest = tmp_path / name
        res = render(data, out_dir=dest, strict=False)
        reports[name] = res["report"]
        assert (dest / "catalog.pdf").is_file()
        assert (dest / "contact.png").is_file()
        assert (dest / "pages" / "01.png").is_file()
        assert res["report"]["pages"] == len(res["planned"]["pages"])
        assert res["report"]["ok"], res["report"]["issues"]
    assert reports["northline"]["size_mm"] == [210, 297]
    assert reports["pebble"]["size_mm"] == [297, 210]
