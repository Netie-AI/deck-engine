"""Product catalog harness: schema, plan, checks, and an end-to-end render of the two examples.
Fictional data only. No network, no key.
"""
import copy
import json
from pathlib import Path

import pytest

from doc_studio import compose
from doc_studio.catalog import (
    EXAMPLES, LOOKS, check, from_sources, html as H, plan, render, validate,
)
from doc_studio.catalog.source import write as catalog_write

# 1x1 PNG so a table can carry a real product photo without a binary fixture.
TINY_PNG = ("data:image/png;base64,"
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")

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


# Names from the four reference catalogs. Layout was learned; these must not appear in the
# repo's own examples or templates (law 2). A customer's catalog that mentions a vendor is fine.
REF_NAMES = (
    "takamaz", "cincom", "citizen machinery", "dalian machine", "dmtg",
    "yamamoto engineering", "t-eco", "t-support", "lfv technology",
    "gsl-15", "xw-60", "xt-6", "sy-8",
)


def test_repo_examples_and_templates_do_not_name_reference_catalogs():
    root = Path(__file__).resolve().parent.parent
    blob = []
    for p in [
        *(root / "doc_studio" / "catalog").rglob("*"),
        root / "docs" / "CATALOG.md",
    ]:
        if p.is_file() and p.suffix in {".py", ".json", ".md"}:
            blob.append(p.read_text(encoding="utf-8", errors="ignore"))
    text = "\n".join(blob).lower()
    for w in REF_NAMES:
        assert w not in text, w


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


def _product_table():
    return {
        "name": "products",
        "label": "Meters",
        "columns": ["id", "name", "series", "category", "channels", "probe_ports"],
        "rows": [
            {"id": "trace-2", "name": "Trace-2", "series": "Trace", "category": "meters",
             "channels": "2", "probe_ports": "2"},
            {"id": "trace-4", "name": "Trace-4", "series": "Trace", "category": "meters",
             "channels": "4", "probe_ports": ""},
        ],
    }


def test_tables_map_to_a_catalog_and_empty_cells_stay_empty():
    notes = [("about.md", "Company: Northline Instruments Ltd\nEmail: hello@northline.example\n"
              "Example data, not real.")]
    data = from_sources("Northline catalog", notes, [_product_table()], lang="en", example=True)
    assert validate(data) == [], validate(data)
    by = {p["id"]: p for p in data["products"]}
    ports = {s["item"]: s["value"] for s in by["trace-4"]["specs"]}
    assert ports["probe ports"] == ""
    ports2 = {s["item"]: s["value"] for s in by["trace-2"]["specs"]}
    assert ports2["probe ports"] == "2"
    html = H.build(data, plan(data))
    assert "missing" in html and "99991" not in html


def test_a_stand_in_model_cannot_invent_a_spec(monkeypatch):
    from deck_engine.studio import model

    floor = from_sources("catalog", [("n.md", "Company: Example Co\nExample data, not real.")],
                         [_product_table()], lang="en", example=True)
    invented = copy.deepcopy(floor)
    for p in invented["products"]:
        if p["id"] == "trace-4":
            for s in p["specs"]:
                if s["item"] == "probe ports":
                    s["value"] = "8"

    def ask(system, user, **kw):
        return json.dumps(invented), {"model": "stand-in"}

    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", ask)
    o = {"prompt": "Product catalog (example, not real)", "format": "catalog", "lang": "en",
         "pack": "memo", "title": "", "answers": "", "sets": [_product_table()], "private": [],
         "files": [("n.md", "Company: Example Co\nExample data, not real.")],
         "tables": json.dumps(_product_table()), "files_text": "Company: Example Co",
         "free": "example", "roles": {"write": {"model": "stand-in", "effort": "low"}}}
    res = catalog_write(o)
    spec = res["spec"]
    t4 = next(p for p in spec["products"] if p["id"] == "trace-4")
    ports = next(s for s in t4["specs"] if s["item"] == "probe ports")
    assert ports["value"] in (None, "")


def test_compose_maps_tables_the_same_way():
    spec = compose.compose("catalog", "en", "Northline catalog (example, not real)",
                           [("about.md", "Company: Example Co\nExample data, not real.")],
                           [_product_table()], [])
    assert spec["kind"] == "catalog"
    assert next(s["value"] for p in spec["products"] if p["id"] == "trace-4"
                for s in p["specs"] if s["item"] == "probe ports") == ""


def test_a_customer_catalog_may_name_a_vendor():
    data = copy.deepcopy(EX_P)
    data["products"][0]["use"] = "Works next to a Cincom cell on the same floor."
    html = H.build(data, plan(data))
    rep = check(data, html=html, planned=plan(data))
    assert not [i for i in rep["issues"] if i["rule"] == "leak"]


def test_a_sparse_content_page_fails_empty():
    rep = check(EX_P, layout=[{"rule": "empty", "n": 2, "type": "profile", "ink": 0.10}])
    assert any(i["rule"] == "empty" and i["severity"] == "fail" for i in rep["issues"])


def test_product_photos_from_the_table_are_used_and_not_repeated():
    ds = {
        "name": "apps", "columns": ["id", "name", "seats", "image"],
        "rows": [{"id": "ledger", "name": "Ledger", "seats": "10", "image": TINY_PNG}],
    }
    notes = [("about.md", "Company: Example Co\nExample data, not real.")]
    data = from_sources("Software catalog", notes, [ds], lang="en", example=True)
    assert data["products"][0]["image"]["src"].startswith("data:image/png")
    html = H.build(data, plan(data))
    assert TINY_PNG in html
    # one product, one photo: no second copy invented as a thumbnail strip of the same src
    assert html.count(TINY_PNG) <= 4   # cover chip + toc + spread hero is enough; not a fake 3-up of the same icon


def test_named_screenshots_attach_as_views_not_as_repeats():
    notes = [
        ("about.md", "Company: Example Co\nExample data, not real."),
        ("ledger.png", TINY_PNG),
        ("ledger-board.png", TINY_PNG.replace("mP8z8BQ", "mNkYGBg")),
    ]
    ds = {"name": "apps", "columns": ["id", "name", "seats"],
          "rows": [{"id": "ledger", "name": "Ledger", "seats": "10"}]}
    data = from_sources("Software catalog", notes, [ds], lang="en", example=True)
    p = data["products"][0]
    assert (p.get("image") or {}).get("src", "").startswith("data:image")
    views = p.get("views") or []
    assert views and views[0]["src"] != p["image"]["src"]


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
