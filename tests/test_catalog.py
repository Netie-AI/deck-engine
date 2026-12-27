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
from doc_studio.catalog.plan import (
    family_capacity, grid_capacity, spec_model_capacity, toc_capacity,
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


LAMPS = [
    ("NL-01", "Halo Desk", "LED", "12", "Desk task light"),
    ("NL-02", "Arc Floor", "LED", "18", "Reading lamp"),
    ("NL-03", "Cove Strip", "LED", "24", "Cove lighting"),
    ("NL-04", "Beam Spot", "LED", "30", "Accent lighting"),
    ("NL-05", "Well Path", "LED", "15", "Path lighting"),
]


def _lamp_csv() -> str:
    lines = ["id,name,type,wattage,use"]
    for row in LAMPS:
        lines.append(",".join(row))
    return "\n".join(lines) + "\n"


def _lamp_studio_ds() -> dict:
    return {
        "name": "lamps",
        "columns": [
            {"key": "id", "type": "text", "filled": 5},
            {"key": "name", "type": "text", "filled": 5},
            {"key": "type", "type": "text", "filled": 5},
            {"key": "wattage", "type": "number", "filled": 5},
            {"key": "use", "type": "text", "filled": 5},
        ],
        "rows": [
            {"id": a, "name": b, "type": c, "wattage": int(d), "use": e}
            for a, b, c, d, e in LAMPS
        ],
    }


def test_studio_column_dicts_map_name_not_id_and_type_is_a_spec():
    data = from_sources("Product catalog", [("n.md", "Company: Northline Lamps")], [_lamp_studio_ds()])
    names = [p["name"] for p in data["products"]]
    assert names == [r[1] for r in LAMPS]
    assert [p["id"] for p in data["products"]] == [r[0] for r in LAMPS]
    for p in data["products"]:
        assert p.get("form") not in ("LED", "led", "type")
        items = {s["item"].lower(): s["value"] for s in p.get("specs") or []}
        assert items.get("type") == "LED"
    assert data.get("example") is not True
    assert validate(data) == [], validate(data)


def test_d_parse_csv_is_the_same_shape_as_doc_studio_upload():
    from deck_engine.studio import data as D
    made = D.parse("lamps.csv", _lamp_csv().encode(), set())
    assert made and isinstance(made[0]["columns"][0], dict)
    data = from_sources("Product catalog", [], made)
    assert [p["name"] for p in data["products"]][0] == "Halo Desk"
    assert data["products"][0].get("form") not in ("LED", "led")


def test_a_company_named_example_is_not_marked_fictional():
    ds = {
        "name": "p",
        "columns": [{"key": "id", "type": "text"}, {"key": "name", "type": "text"}],
        "rows": [{"id": "x1", "name": "Example Lamp"}],
    }
    data = from_sources("Product catalog", [("n.md", "Company: Example Lighting")], [ds])
    assert data["products"][0]["name"] == "Example Lamp"
    assert data.get("example") is not True


def test_lineup_cover_margin_matches_page_pad():
    data = from_sources("Product catalog", [("n.md", "Company: Northline Lamps")],
                        [_lamp_studio_ds()], look="lineup")
    html = H.build(data, plan(data))
    assert "padding:8mm 10mm 12mm 10mm" in html
    assert "margin:-8mm -10mm 0 -10mm" in html
    assert "margin:-10mm -12mm 0 -12mm" not in html


def test_brochure_draws_every_product_and_skips_empty_features():
    data = from_sources("Product catalog", [("n.md", "Company: Northline Lamps")],
                        [_lamp_studio_ds()], look="brochure")
    planned = plan(data)
    types = [pg["type"] for pg in planned["pages"]]
    assert types.count("overview") == len(LAMPS)
    assert "feature" not in types
    html = H.build(data, planned)
    for _, name, *_ in LAMPS:
        assert name in html


def test_spread_contents_keeps_product_names_visible():
    data = from_sources("Product catalog", [("n.md", "Company: Northline Lamps")],
                        [_lamp_studio_ds()], look="spread")
    html = H.build(data, plan(data))
    for _, name, *_ in LAMPS:
        assert f'class="toc-name">{name}</span>' in html
    name_rule = html.split(".toc-name{", 1)[1].split("}", 1)[0]
    assert "white-space:normal" in name_rule
    assert "nowrap" not in name_rule
    assert "overflow:visible" in html


def test_a_sparse_content_page_warns_empty_not_fail():
    rep = check(EX_P, layout=[{"rule": "empty", "n": 2, "type": "profile", "ink": 0.10}])
    empties = [i for i in rep["issues"] if i["rule"] == "empty"]
    assert empties and all(i["severity"] == "warn" for i in empties)
    assert not any(i["severity"] == "fail" for i in empties)
    assert rep["ok"]


def test_one_product_overview_is_not_blocked():
    ds = {
        "name": "p",
        "columns": [{"key": "id", "type": "text"}, {"key": "name", "type": "text"}, {"key": "use", "type": "text"}],
        "rows": [{"id": "h1", "name": "Halo Desk", "use": "Desk task light"}],
    }
    data = from_sources("Product catalog", [("n.md", "Company: Northline Lamps")], [ds], look="brochure")
    planned = plan(data)
    assert [pg["type"] for pg in planned["pages"]].count("overview") == 1
    html = H.build(data, planned)
    assert "Halo Desk" in html
    rep = check(data, html=html, planned=planned,
                layout=[{"rule": "empty", "n": 2, "type": "overview", "ink": 0.12}])
    assert not [i for i in rep["issues"] if i["rule"] == "empty" and i["severity"] == "fail"]
    assert rep["ok"]


def test_file_urls_are_not_put_in_the_html():
    data = copy.deepcopy(EX_N)
    data["products"][0]["image"] = {"src": "file:///etc/passwd", "licence": "own"}
    assert any("src" in e for e in validate(data))
    html = H.build(data, plan(data))
    assert "file://" not in html.lower()
    assert "/etc/passwd" not in html


def test_missing_picture_uses_a_neutral_placeholder():
    import base64
    import re as _re

    ds = {
        "name": "p",
        "columns": [{"key": "id", "type": "text"}, {"key": "name", "type": "text"}],
        "rows": [{"id": "h1", "name": "Halo Desk"}],
    }
    data = from_sources("Product catalog", [("n.md", "Company: Northline Lamps")], [ds])
    html = H.build(data, plan(data))
    assert data["products"][0].get("form") in (None, "")
    found = False
    for b64 in _re.findall(r"data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)", html):
        svg = base64.b64decode(b64).decode("utf-8", "replace")
        if "stroke-dasharray" in svg and "HD" in svg:
            found = True
            break
    assert found, "expected a dashed initials card, not a device silhouette"


def test_uploaded_pictures_match_original_filename_not_stored_jpg(tmp_path):
    import base64

    from deck_engine.studio import notes
    from doc_studio import router

    raw = base64.b64decode(TINY_PNG.split(",", 1)[1])
    root = tmp_path / "notes"
    meta = notes.add(root, "halo-desk.png", raw)
    pics = router._pictures(root, [meta])
    assert pics
    assert all(n != "01.jpg" for n, _ in pics)
    assert any("halo-desk" in n.lower() for n, _ in pics)
    ds = {
        "name": "p",
        "columns": [{"key": "id", "type": "text"}, {"key": "name", "type": "text"}],
        "rows": [{"id": "h1", "name": "Halo Desk"}],
    }
    data = from_sources("Product catalog", pics, [ds])
    assert (data["products"][0].get("image") or {}).get("src", "").startswith("data:image")


def test_revising_a_catalog_stays_a_catalog(monkeypatch):
    from deck_engine.studio import model
    from doc_studio import work

    spec = from_sources("Product catalog", [("n.md", "Company: Northline Lamps")],
                        [_lamp_studio_ds()])

    def ask(system, user, **kw):
        raw = copy.deepcopy(spec)
        raw["title"] = "Revised lamp catalog"
        return json.dumps(raw), {"model": "stand-in"}

    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", ask)
    o = {"prompt": "Product catalog", "format": "catalog", "lang": "en", "pack": "memo",
         "title": "", "answers": "", "sets": [_lamp_studio_ds()], "private": [],
         "files": [("n.md", "Company: Northline Lamps")], "tables": "", "files_text": "",
         "free": "", "roles": {"write": {"model": "stand-in", "effort": "low"}}}
    res = work.revise(o, spec, "shorter title")
    assert res["spec"]["kind"] == "catalog"
    assert res["spec"]["title"] == "Revised lamp catalog"
    assert not res["spec"].get("body")


def test_cli_compose_does_not_stamp_real_tables_as_example(tmp_path, monkeypatch):
    from doc_studio.catalog import __main__ as M

    captured = {}

    def fake_render(data, out_dir=None, **kw):
        captured["data"] = data
        return {"report": {"ok": True, "score": 100, "fails": 0, "warns": 0, "pages": 1,
                           "look": "family", "issues": []}}

    monkeypatch.setattr(M, "render", fake_render)
    table = tmp_path / "cups.json"
    table.write_text(json.dumps({"columns": ["id", "name"], "rows": [{"id": "1", "name": "Cup"}]}),
                     encoding="utf-8")
    out = str(tmp_path / "o")
    assert M.main(["compose", "--prompt", "Product catalog", "--data", str(table), "-o", out]) == 0
    assert captured["data"].get("example") is not True
    assert M.main(["compose", "--example", "--prompt", "Product catalog",
                   "--data", str(table), "-o", out]) == 0
    assert captured["data"].get("example") is True


def test_cover_image_src_goes_through_safe_src():
    data = copy.deepcopy(EX_N)
    data["cover"] = {"image": {"src": "file:///tmp/secret.png", "licence": "own"}}
    html = H.build(data, plan(data))
    assert "file://" not in html.lower()
    assert "secret.png" not in html
    data["products"][0]["image"] = {"src": "https://evil.example/x.png", "licence": "own"}
    html = H.build(data, plan(data))
    assert "evil.example" not in html
    assert "https://" not in html


def test_csv_filename_is_not_a_category_and_spec_keeps_source_text():
    from deck_engine.studio import data as D

    raw = "id,name,wattage\nNL-01,Halo Desk,24.50\n"
    made = D.parse("tableware.csv", raw.encode(), set())
    assert made[0]["rows"][0]["wattage"] == 24.5
    assert made[0]["texts"][0]["wattage"] == "24.50"
    notes = [("n.md", "Company: Northline Lamps")]
    for look in ("family", "spread", "lineup"):
        data = from_sources("Product catalog", notes, made, look=look)
        assert data["products"][0]["name"] == "Halo Desk"
        assert not data["products"][0].get("category")
        watt = next(s["value"] for s in data["products"][0]["specs"] if s["item"] == "wattage")
        assert watt == "24.50"
        html = H.build(data, plan(data))
        if look != "lineup":
            assert "24.50" in html
        assert "tableware.csv" not in html
        low = html.lower()
        assert ">tableware<" not in low


def test_a_real_category_column_is_shown():
    from deck_engine.studio import data as D

    raw = "id,name,category,wattage\nNL-01,Halo Desk,Lighting,24.50\n"
    made = D.parse("tableware.csv", raw.encode(), set())
    data = from_sources("Product catalog", [("n.md", "Company: Northline Lamps")], made, look="lineup")
    assert data["products"][0]["category"] == "Lighting"
    html = H.build(data, plan(data))
    assert "Lighting" in html
    assert "tableware.csv" not in html


STONE = "Hand-thrown stoneware serving platter with ash glaze, 42 cm, kiln"
LONG_PROFILE = (
    "Example Co is a fictional studio that records every firing, clay body and glaze lot "
    "for the pieces in this catalog. The notes name the kiln, the clay, the ash glaze and "
    "the ware size so a buyer can match a plate to a firing. Nothing here is a real product, "
    "price or customer. " * 6
)


def _density(n, look, profile=False, long_names=False, long_profile=False, cjk=False):
    products = []
    for i in range(1, n + 1):
        if cjk:
            name = f"手作灰釉盛盘 {i:02d} 号窑"
        elif long_names:
            name = f"{STONE} {i:02d}"
        else:
            name = f"Unit {i:02d}"
        products.append({
            "id": f"u{i:02d}",
            "name": name,
            "category": "range",
            "series": "Range",
            "form": "module",
            "use": f"Site fixture {i}",
            "specs": [
                {"item": "Mass", "unit": "kg", "value": str(10 + i)},
                {"item": "Span", "unit": "mm", "value": str(100 + i)},
            ],
        })
    data = {
        "kind": "catalog", "title": "Density catalog", "look": look, "example": True,
        "note": "Example data, not real",
        "brand": {"name": "Example Co", "accent": "#1F4E9E"},
        "products": products,
    }
    if profile or long_profile:
        data["company"] = {
            "profile": LONG_PROFILE if long_profile else "Example Co makes test fixtures for labs.",
            "benefits": ["Traceable specs", "Ships as a kit"],
            "facts": [{"label": "Founded", "value": "2012"}],
            "stats": [{"label": "Lines", "value": "4"}, {"label": "Sites", "value": "3"}],
        }
    return data


def _listed_ids(planned):
    return [e["id"] for pg in planned["pages"] for e in (pg.get("entries") or [])]


def test_three_product_family_contents_use_columns_that_fit():
    """A 3-product family used to force toc-3; names and PAGE nn ran 79px off the page."""
    data = _density(3, "family", profile=True, long_names=True)
    planned = plan(data)
    w, h = planned["size_mm"]
    cols, _cap = toc_capacity((w, h), "family", host=True)
    assert cols <= 2
    host = next(pg for pg in planned["pages"] if pg.get("entries"))
    assert host.get("toc_cols") == cols
    assert _listed_ids(planned) == [p["id"] for p in data["products"]]
    html = H.build(data, planned)
    name_rule = html.split(".toc-name{", 1)[1].split("}", 1)[0]
    assert "white-space:normal" in name_rule and "nowrap" not in name_rule
    assert 'class="toc toc-3"' not in html
    assert 'class="toc toc-2"' in html
    for p in data["products"]:
        assert f'class="toc-name">{p["name"]}</span>' in html
    rep = check(data, html=html, planned=planned)
    assert not [i for i in rep["issues"] if i["rule"] == "contents"], rep["issues"]


def test_six_product_lineup_with_profile_does_not_stack_full_width():
    """A 6-product lineup used to dump every row onto the profile page as a full-width
    toc; the last product clipped 55px past the page."""
    data = _density(6, "lineup", profile=True, long_names=True)
    planned = plan(data)
    host = next(pg for pg in planned["pages"] if pg.get("entries"))
    assert host.get("toc_cols", 1) >= 2 or host["type"] == "contents"
    assert _listed_ids(planned) == [p["id"] for p in data["products"]]
    html = H.build(data, planned)
    assert 'class="toc toc-1"' not in html or host["type"] == "contents"
    for p in data["products"]:
        assert f'data-id="{p["id"]}"' in html


def test_thirty_products_keep_every_name_and_paginate_contents():
    for look in LOOKS:
        data = _density(30, look, profile=True, long_names=True)
        planned = plan(data)
        ids = [p["id"] for p in data["products"]]
        assert [e["id"] for e in planned["contents"]] == ids
        assert _listed_ids(planned) == ids
        on_pages = []
        for pg in planned["pages"]:
            if pg["type"] in ("family", "spread", "grid", "spec", "overview"):
                on_pages.extend(pg.get("products") or [])
        assert set(ids) <= set(on_pages)
        html = H.build(data, planned)
        for pid in ids:
            assert f'data-id="{pid}"' in html
        rep = check(data, html=html, planned=planned)
        assert not [i for i in rep["issues"] if i["rule"] == "contents"], (look, rep["issues"])


def test_grids_and_family_tables_split_instead_of_overflowing():
    data = _density(12, "lineup")
    planned = plan(data)
    grids = [pg for pg in planned["pages"] if pg["type"] == "grid"]
    gcols, gcap = grid_capacity(planned["size_mm"], "lineup")
    assert grids and all(len(pg["products"]) <= gcap for pg in grids)
    assert sum(len(pg["products"]) for pg in grids) == 12
    assert all(pg.get("grid_cols") == gcols for pg in grids)

    data = _density(12, "family")
    planned = plan(data)
    fam = [pg for pg in planned["pages"] if pg["type"] == "family"]
    fcap = family_capacity(planned["size_mm"])
    scap = spec_model_capacity(planned["size_mm"])
    assert fam and all(len(pg["products"]) <= fcap for pg in fam)
    assert sum(len(pg["products"]) for pg in fam) == 12
    for pg in planned["pages"]:
        if pg["type"] in ("family", "spec") and pg.get("rows"):
            assert len(pg.get("products") or []) <= scap


def test_contents_rows_are_name_and_page_only():
    """Use and tags belong on the product page, not the contents card."""
    data = _density(3, "family", profile=True, long_names=True)
    planned = plan(data)
    html = H.build(data, planned)
    assert 'class="toc-desc"' not in html
    assert 'class="tag"' not in html
    for p in data["products"]:
        assert f'data-id="{p["id"]}"' in html
        assert p["name"] in html
        assert p["use"] in html
    assert "min-height:0" not in html.split(".toc-e{", 1)[1].split("}", 1)[0]


def test_wrapped_names_paginate_contents_by_height():
    from doc_studio.catalog.plan import pack_toc, toc_area_h_mm, toc_cols

    data = _density(13, "family", profile=True, long_names=True, long_profile=True)
    planned = plan(data)
    ids = [p["id"] for p in data["products"]]
    assert _listed_ids(planned) == ids
    host = next(pg for pg in planned["pages"] if pg.get("entries"))
    leftover = toc_area_h_mm(planned["size_mm"], "family", host=True, data=data)
    packed = pack_toc(planned["contents"], planned["size_mm"], "family", leftover, toc_cols(planned["size_mm"], "family"))
    if len(packed) > 1:
        assert host["type"] == "contents"
    html = H.build(data, planned)
    for p in data["products"]:
        assert p["name"] in html


def test_known_contents_overflows_and_a_density_sweep(needs_browser):
    """Chrome measure of the review failures plus a representative density set.
    Full look x 3,6,9,12,13,21,30 with long names is run before push."""
    from deck_engine import browser as BR
    from doc_studio.catalog.check import MEASURE_JS

    cases = [
        ("family", 3, dict(profile=True, long_names=True)),
        ("lineup", 6, dict(profile=True, long_names=True)),
        ("family", 12, dict(profile=True, long_names=True)),
        ("family", 13, dict(profile=True, long_names=True, long_profile=True)),
        ("brochure", 21, dict(long_names=True)),
        ("spread", 6, dict(profile=True, long_names=True, long_profile=True)),
        ("family", 6, dict(profile=True, cjk=True)),
        ("lineup", 12, dict(profile=True, long_names=True)),
        ("spread", 9, dict(profile=True, cjk=True)),
        ("brochure", 12, dict(long_names=True)),
        ("family", 30, dict(profile=True, long_names=True)),
    ]
    hard_rules = ("overflow", "table_clip", "contents", "pages", "toc_clip", "toc_footer",
                  "coverage")
    fails = []
    with BR.session(scale=1) as page:
        for look, n, kw in cases:
            data = _density(n, look, **kw)
            planned = plan(data)
            html = H.build(data, planned)
            w_mm, h_mm = planned["size_mm"]
            page.set_viewport_size({
                "width": min(max(400, round(w_mm * 96 / 25.4)), 2000),
                "height": min(max(400, round(h_mm * 96 / 25.4)), 2800),
            })
            BR.load(page, html)
            layout = page.evaluate(MEASURE_JS)
            pdf = page.pdf(prefer_css_page_size=True, print_background=True)
            rep = check(data, html=html, pdf=pdf, layout=layout, planned=planned)
            hard = [i for i in rep["issues"]
                    if i["rule"] in hard_rules or i["severity"] == "fail"]
            if hard:
                fails.append((look, n, kw, hard[:4]))
            listed = _listed_ids(planned)
            want = [p["id"] for p in data["products"]]
            if listed != want:
                fails.append((look, n, kw, f"listed {listed} want {want}"))
    assert not fails, fails


def _full_product(i=1):
    return {
        "id": f"full-{i}",
        "name": f"Full Field Lamp {i}",
        "series": "Halo",
        "category": "lighting",
        "form": "device",
        "tagline": "A complete desk lamp",
        "use": "Desk work after dusk",
        "features": ["bolt", "lock"],
        "facts": [{"label": "wattage", "value": "12 W"}],
        "bullets": ["Named owner on the stand"],
        "specs": [{"item": "Power", "unit": "W", "value": "12"}],
        "standard": ["Shade"],
        "optional": ["Dimmer"],
    }


def _full_catalog(look):
    return {
        "kind": "catalog", "title": "Full field catalog", "look": look, "example": True,
        "note": "Example data, not real",
        "brand": {"name": "Example Co", "accent": "#1F4E9E"},
        "categories": [{"id": "lighting", "name": "Lighting"}],
        "products": [_full_product(1), _full_product(2)],
        "company": {"profile": "Example Co makes lamps."},
    }


def test_every_product_field_is_on_every_look():
    """A product that fills every copy field is not silently dropped on any look."""
    for look in LOOKS:
        data = _full_catalog(look)
        assert validate(data) == [], validate(data)
        planned = plan(data)
        html = H.build(data, planned)
        rep = check(data, html=html, planned=planned)
        cov = [i for i in rep["issues"] if i["rule"] == "coverage"]
        assert not cov, (look, cov)
        for p in data["products"]:
            assert p["tagline"] in html
            assert p["use"] in html
            assert p["series"] in html
            assert p["facts"][0]["value"] in html
            assert p["standard"][0] in html
            assert p["optional"][0] in html
            assert 'data-feature="bolt"' in html


def test_every_look_full_fields_do_not_overflow(needs_browser):
    from deck_engine import browser as BR
    from doc_studio.catalog.check import MEASURE_JS

    fails = []
    with BR.session(scale=1) as page:
        for look in LOOKS:
            data = _full_catalog(look)
            planned = plan(data)
            html = H.build(data, planned)
            w_mm, h_mm = planned["size_mm"]
            page.set_viewport_size({
                "width": min(max(400, round(w_mm * 96 / 25.4)), 2000),
                "height": min(max(400, round(h_mm * 96 / 25.4)), 2800),
            })
            BR.load(page, html)
            layout = page.evaluate(MEASURE_JS)
            pdf = page.pdf(prefer_css_page_size=True, print_background=True)
            rep = check(data, html=html, pdf=pdf, layout=layout, planned=planned)
            hard = [i for i in rep["issues"] if i["severity"] == "fail"]
            if hard:
                fails.append((look, hard[:6]))
    assert not fails, fails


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
