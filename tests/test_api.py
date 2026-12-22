"""HTTP API: contract and lock-down. DMS only ever talks to this surface."""
import copy
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from conftest import load


@pytest.fixture
def client(policy):
    from deck_engine.api import create_app
    return TestClient(create_app())


def test_catalog_lists_packs_and_blocks(client):
    cat = client.get("/catalog").json()
    names = {p["name"] for p in cat["packs"]}
    assert {"huawei-red", "consult", "gov-official", "report-blue", "memo"} <= names
    assert "waterfall" in cat["charts"] and "house" in cat["diagrams"]


def test_render_pptx_returns_file_and_score(client):
    r = client.post("/render", json={"spec": load("retail-board.json"), "format": "pptx"})
    assert r.status_code == 200
    assert r.content[:2] == b"PK"
    assert float(r.headers["x-deck-score"]) >= 95
    assert r.headers["x-deck-fails"] == "0"


def test_chinese_title_renders_over_http(client):
    spec = load("hw-business-review.json")
    spec["slides"] = spec["slides"][:2]
    r = client.post("/render", json={"spec": spec, "format": "zip"})
    assert r.status_code == 200, r.text[:300]
    disposition = r.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="')
    assert "filename*=UTF-8''" in disposition and "%E4%BB%A5" in disposition
    import zipfile
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert {"deck.pptx", "deck.pdf", "contact.png", "slides/01.png"} <= set(names)


def test_wrong_format_for_kind(client):
    r = client.post("/render", json={"spec": load("retail-board.json"), "format": "docx"})
    assert r.status_code == 422


@pytest.mark.parametrize("src,why", [
    ("http://127.0.0.1:9/x.png", "remote"),
    ("C:/Windows/win.ini", "not an image"),
])
def test_images_are_locked_down(client, src, why):
    spec = copy.deepcopy(load("retail-board.json"))
    spec["slides"][1]["blocks"].append({"type": "image", "src": src, "licence": "test"})
    r = client.post("/render", json={"spec": spec, "format": "html"})
    assert r.status_code == 422
    assert why in " ".join(r.json()["errors"])


def test_image_outside_asset_folder_is_refused(client, tmp_path):
    png = tmp_path / "outside.png"
    Image.new("RGB", (8, 8), "red").save(png)
    spec = copy.deepcopy(load("retail-board.json"))
    spec["slides"][1]["blocks"].append({"type": "image", "src": str(png), "licence": "test"})
    r = client.post("/render", json={"spec": spec, "format": "html"})
    assert r.status_code == 422
    assert "outside the asset folder" in " ".join(r.json()["errors"])


def test_css_injection_through_colour_is_refused(client):
    spec = copy.deepcopy(load("retail-board.json"))
    spec["style"]["accent"] = "#fff;background:url(http://169.254.169.254/)"
    r = client.post("/render", json={"spec": spec, "format": "html"})
    assert r.status_code == 422


def test_strict_mode_refuses_failing_deck(client):
    spec = copy.deepcopy(load("retail-board.json"))
    spec["slides"][1]["title"] = "TODO"
    r = client.post("/check", json={"spec": spec})
    assert r.status_code == 200 and r.json()["fails"] >= 1
    r = client.post("/render", json={"spec": spec, "format": "pptx", "strict": True})
    assert r.status_code == 422 and r.json()["error"] == "governance"


def test_skills_pack_is_versioned_and_complete(client):
    for kind in ("deck", "doc"):
        body = client.get("/skills", params={"kind": kind}).json()
        assert len(body["version"]) == 12
        assert "Director guide" in body["director"] and body["prompt"].startswith("# Director guide")
        assert {r["rule"] for r in body["rules"]} >= {"overflow", "evidence", "ending", "source"}
        assert all(p["kind"] == kind for p in body["catalog"]["packs"])
    deck = client.get("/skills", params={"kind": "deck"}).json()
    assert len(deck["exemplars"]["pages"]) == 5 and "two-panels-notes" in deck["prompt"]
    assert "panels" in deck["catalog"]["layouts"]["content"] and "thin" in {r["rule"] for r in deck["rules"]}
    assert "exemplars" not in client.get("/skills", params={"kind": "doc"}).json()
    assert client.get("/skills", params={"kind": "poster"}).status_code == 422
    assert client.get("/skills").json()["version"] == client.get("/skills").json()["version"]


def test_compose_copies_numbers_and_never_invents(client):
    ev = load("evidence-sales-zh.json")
    body = client.post("/compose", json={"evidence": ev}).json()
    spec = body["spec"]
    assert spec["kind"] == "deck" and spec["style"]["pack"] == "huawei-red"
    assert spec["slides"][0]["layout"] == "cover" and spec["slides"][-1]["layout"] == "closing"
    shown = set()
    for s in spec["slides"]:
        for b in s.get("blocks", []):
            shown.update(v for v in b.get("values", []))
            for it in b.get("items", []) if b["type"] == "kpis" else []:
                shown.add(float(it["value"].replace(",", "")))
    given = set()
    for sec in ev["sections"]:
        for r in sec.get("rows", []) + [r for c in sec.get("charts", []) for r in c["rows"]]:
            given.update(float(v) for v in r.values() if isinstance(v, (int, float)))
    assert shown and shown <= given
    assert [i["title"] for i in spec["slides"][-1]["items"]] == ev["asks"]


def test_compose_labels_columns_and_closes_on_the_text_only_tail(client):
    rows = [{"region": "East", "revenue_wan": 812.7, "growth_pct": 15.1},
            {"region": "West", "revenue_wan": 398.6, "growth_pct": 19.8},
            {"region": "North", "revenue_wan": 604.3, "growth_pct": 8.4}]
    ev = {"kind": "deck", "title": "Revenue by region", "lang": "en", "source": "Example data",
          "labels": {"region": "Region"},
          "sections": [{"id": "a", "title": "West grew fastest at 19.8%", "body": "West grew 19.8%.", "rows": rows},
                       {"id": "b", "title": "East is largest", "body": "East took 812.7.", "rows": rows},
                       {"id": "next", "title": "Next steps", "body": "Fund the West team; review in March."}]}
    spec = client.post("/compose", json={"evidence": ev}).json()["spec"]
    tables = [b for s in spec["slides"] for b in s.get("blocks", []) if b["type"] == "table"]
    assert [c["label"] for c in tables[0]["columns"]] == ["Region", "Revenue (万)", "Growth (%)"]
    assert spec["slides"][-1]["layout"] == "closing"
    assert [i["title"] for i in spec["slides"][-1]["items"]] == ["Fund the West team", "review in March"]
    assert not any(s.get("title") == "Next steps" for s in spec["slides"])
    with_asks = dict(ev, asks=["Board - approve - 1 Dec"])
    spec = client.post("/compose", json={"evidence": with_asks}).json()["spec"]
    assert [i["title"] for i in spec["slides"][-1]["items"]] == ["Board - approve - 1 Dec"]
    assert any(s.get("title") == "Next steps" for s in spec["slides"])


def test_compose_rejects_empty_evidence(client):
    r = client.post("/compose", json={"evidence": {"kind": "deck", "sections": []}})
    assert r.status_code == 422 and r.json()["error"] == "evidence"


def test_compose_doc_and_check_repair_notes(client):
    ev = dict(load("evidence-sales-zh.json"), kind="doc")
    spec = client.post("/compose", json={"evidence": ev}).json()["spec"]
    assert spec["style"]["pack"] == "report-blue"
    assert [b["type"] for b in spec["body"]][:2] == ["heading", "paragraph"]
    deck = load("retail-board.json")
    deck["slides"][1]["title"] = "Overview"
    rep = client.post("/check", json={"spec": deck}).json()
    assert rep["skill_version"] and any("(action_title)" in line and "Fix:" in line for line in rep["repair"])


def test_preview_shoots_only_the_slides_asked_for_and_governs_the_whole_deck(client):
    spec = load("hw-business-review.json")
    r = client.post("/preview", json={"spec": spec, "shots": [2, 99], "width": 480})
    assert r.status_code == 200
    body = r.json()
    assert list(body["images"]) == ["2"], "out-of-range shots are ignored"
    assert body["images"]["2"].startswith("data:image/jpeg;base64,")
    img = Image.open(io.BytesIO(__import__("base64").b64decode(body["images"]["2"].split(",", 1)[1])))
    assert img.size == (480, 270)
    rep = body["report"]
    assert len(rep["slides"]) == len(spec["slides"]) and rep["fails"] == 0 and "repair" in rep
    assert client.post("/preview", json={"spec": spec, "width": 100}).status_code == 422
    fine = client.post("/preview", json={"spec": spec, "shots": [2], "width": 3840}).json()   # a video crops into it
    picture = Image.open(io.BytesIO(__import__("base64").b64decode(fine["images"]["2"].split(",")[1])))
    assert fine["width"] == 3840 and picture.size == (3840, 2160)
    assert client.post("/preview", json={"spec": spec, "width": 3841}).status_code == 422
    assert client.post("/preview", json={"spec": load("doc-memo.json")}).status_code == 422


def test_studio_is_served_and_samples_are_a_fixed_list(client):
    r = client.get("/studio")
    assert r.status_code == 200 and "Deck Studio" in r.text and "/preview" in r.text
    assert client.get("/", follow_redirects=False).headers["location"] == "/studio"
    names = {s["name"]: s for s in client.get("/studio/samples").json()}
    assert names["exemplars"]["kind"] == "deck" and names["evidence-sales-zh"]["kind"] == "evidence"
    assert client.get("/studio/samples/exemplars").json()["style"]["density"] == "packed"
    for bad in ("../CLAUDE", "..%2Fdeck_engine%2Fapi", "nope"):
        assert client.get("/studio/samples/" + bad).status_code == 404


def test_brand_extract_route_and_block_boxes(client):
    import base64
    from conftest import make_template
    r = client.post("/brand/extract", json={"pptx": base64.b64encode(make_template()).decode()})
    assert r.status_code == 200 and r.json()["brand"]["accent"] == "#0A7D4F" and r.json()["logos"]
    bad = client.post("/brand/extract", json={"pptx": base64.b64encode(b"hello").decode()})
    assert bad.status_code == 422 and bad.json()["error"] == "template"
    spec = load("hw-business-review.json")
    boxes = client.post("/preview", json={"spec": spec, "shots": []}).json()["report"]["boxes"]
    i = next(k for k, s in enumerate(spec["slides"]) if s.get("blocks"))
    assert sorted(b["j"] for b in boxes[str(i)]) == list(range(len(spec["slides"][i]["blocks"])))


def test_every_route_binds_data_only_with_bind_data(client):
    """Law 8 (#120): /render, /check, /best-of and /preview refuse a data-bound spec without bind_data,
    and bind it with bind_data."""
    spec = {"kind": "deck", "meta": {"lang": "en"},
            "data": {"sales": {"from": "rows", "rows": [{"region": "North", "rev": 4321}]}},
            "slides": [{"layout": "statement", "title": "Revenue is {{sales.rev}}"}]}
    routes = (("/render", {"format": "html"}), ("/check", {}), ("/best-of", {"k": 2}), ("/preview", {"shots": [0]}))
    for path, extra in routes:
        r = client.post(path, json={"spec": spec, **extra})
        assert r.status_code == 422 and "bind_data" in r.json()["errors"][0], (path, r.text[:200])
        r = client.post(path, json={"spec": spec, "bind_data": True, **extra})
        assert r.status_code == 200, (path, r.text[:200])
        if path != "/best-of":      # best-of returns the chosen spec with the numbers in it
            assert "4,321" in r.text or "4321" in r.text, path


def test_a_long_render_stops_at_its_budget_with_503(client, monkeypatch):
    """The house library (24 slides) takes well over a second; with a 1 s budget the engine stops at a
    check between stages and the slot is free again (#115)."""
    import json as _json
    from deck_engine import skills
    monkeypatch.setenv("DECK_ENGINE_RENDER_TIMEOUT", "1")
    spec = _json.loads(skills.HOUSE.read_text(encoding="utf-8"))
    r = client.post("/render", json={"spec": spec, "format": "pptx"})
    assert r.status_code == 503 and r.json()["error"] == "timeout", r.text[:300]
    assert "1 s budget" in r.json()["errors"][0]
    monkeypatch.setenv("DECK_ENGINE_RENDER_TIMEOUT", "0")
    small = {"kind": "deck", "slides": [{"layout": "cover", "title": "After the timeout"}]}
    assert client.post("/render", json={"spec": small, "format": "pptx"}).status_code == 200


def test_the_caps_and_the_budget_hold_for_http_only(client, monkeypatch):
    """The studio calls the engine in process: the user's own 80-row table and a year of days still render there,
    with no clock on it, while the same spec over HTTP is refused."""
    from deck_engine import engine
    monkeypatch.setenv("DECK_ENGINE_RENDER_TIMEOUT", "0.000001")
    spec = {"kind": "deck", "slides": [
        {"layout": "auto", "title": "Every depot", "blocks": [{"type": "table", "columns": [{"key": "a", "label": "Depot"}],
                                                              "rows": [{"a": f"Depot {i}"} for i in range(80)]}]},
        {"layout": "auto", "title": "Every day", "blocks": [{"type": "chart", "chart": "line", "categories": [str(i) for i in range(500)],
                                                             "series": [{"values": list(range(500))}]}]}]}
    r = client.post("/render", json={"spec": spec, "format": "pptx"})
    assert r.status_code == 422 and len(r.json()["errors"]) == 3, r.text[:300]
    res = engine.render(spec, formats=("pptx",))
    assert res["files"]["deck.pptx"][:2] == b"PK" and len(res["report"]["slides"]) == 2
