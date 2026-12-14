"""Re-arrange one slide without touching its words: other layouts, a KB template, boxes dragged by hand.
Fictional data; the template is drawn here (no reference slide in the repo, law 2)."""
import json
import time

import pytest

from deck_engine import sources
from deck_engine.studio import model, restyle

SLIDE = {"layout": "dashboard", "title": "Headcount grew by 48 (example)", "source": "Example data",
         "blocks": [{"type": "kpis", "items": [{"label": "Headcount", "value": 1212}, {"label": "Attrition", "value": "6.1%"}]},
                    {"type": "bullets", "items": ["Hiring: 60 joined in Q4, most in delivery", "Exits: 12 left, half within a year"]},
                    {"type": "chart", "chart": "column", "categories": ["Q3", "Q4"], "values": [1164, 1212]}]}

TPL = {"id": "demo", "size": [1280, 720], "style": "dense", "tone": "fictional", "counts": {"title": 1, "kpi": 2, "label": 2, "body": 1},
       "slots": [{"id": "S1", "role": "title", "box": [0.04, 0.04, 0.6, 0.1], "chars": 14, "size_pt": 24, "color": "#222222", "instruction": "t"},
                 {"id": "S2", "role": "kpi", "box": [0.1, 0.3, 0.2, 0.4], "chars": 4, "size_pt": 28, "color": "#a83b33", "instruction": "k"},
                 {"id": "S3", "role": "kpi", "box": [0.3, 0.3, 0.4, 0.4], "chars": 4, "size_pt": 28, "color": "#A83B33", "instruction": "k"},
                 {"id": "S4", "role": "kpi", "box": [0.5, 0.3, 0.6, 0.4], "chars": 4, "size_pt": 28, "color": "#A83B33", "instruction": "k"},
                 {"id": "S5", "role": "label", "box": [0.1, 0.42, 0.2, 0.46], "chars": 4, "size_pt": 12, "color": "#555555", "instruction": "l"},
                 {"id": "S6", "role": "body", "box": [0.1, 0.6, 0.9, 0.66], "chars": 24, "size_pt": 14, "color": "#333333", "instruction": "b"}]}


def test_content_reads_every_word_and_figure():
    c = restyle.content(SLIDE)
    assert c["title"] == "Headcount grew by 48 (example)"
    assert c["kpis"] == ["1,212", "6.1%"] and c["labels"] == ["Headcount", "Attrition"]
    assert c["bodies"][0].startswith("Hiring") and len(c["charts"]) == 1


def test_layout_keeps_blocks_and_refuses_a_cover():
    s = restyle.layout(SLIDE, "columns")
    assert s["layout"] == "columns" and s["blocks"] == SLIDE["blocks"]
    with pytest.raises(ValueError):
        restyle.layout({"layout": "cover", "title": "x"}, "columns")
    assert len(restyle.alternatives(SLIDE)) == len(restyle.CONTENT_LAYOUTS)


def test_to_canvas_keeps_template_look_and_never_invents_a_figure(tmp_path):
    from PIL import Image
    bg = tmp_path / "bg.jpg"
    Image.new("RGB", (1280, 720), (250, 240, 238)).save(bg)
    s = restyle.to_canvas(SLIDE, TPL, bg)
    texts = {b.get("slot"): b for b in s["boxes"] if "text" in b}
    assert texts["S1"]["text"] == SLIDE["title"] and texts["S1"]["color"] == "#222222"
    assert texts["S2"]["text"] == "1,212" and texts["S2"]["color"] == "#A83B33" and texts["S2"]["bold"]
    assert "S4" not in texts                      # third kpi slot: the slide has two figures, so it is dropped
    assert any(b.get("block", {}).get("type") == "chart" for b in s["boxes"])   # the chart stays native
    assert s["image"]["src"].startswith("data:image/jpeg;base64,")
    assert s["_unplaced"]["bodies"]               # the second bullet had no slot: reported, not lost silently
    from deck_engine import schema
    spec = {"kind": "deck", "slides": [{k: v for k, v in s.items() if k != "_unplaced"}]}
    assert schema.validate(spec) == []
    moved = restyle.move(s, [{"i": 0, "x": 0.1, "y": 0.2}, {"i": 1, "delete": True}])
    assert moved["boxes"][0]["x"] == 0.1 and moved["boxes"][0]["text"] == SLIDE["title"]
    assert len(moved["boxes"]) == len(s["boxes"]) - (len(s["boxes"]) - 1)


def test_http_alternatives_template_and_drag(tmp_path, monkeypatch, policy):
    from fastapi.testclient import TestClient
    from PIL import Image

    from deck_engine.studio import app as studio
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.delenv("DECK_STUDIO_KB_URL", raising=False)
    monkeypatch.setattr(model, "ask", lambda *a, **k: pytest.fail("re-arranging must not call the model"))
    tdir = tmp_path / "kb" / "demo-set" / "demo"
    tdir.mkdir(parents=True)
    (tdir / "p001.json").write_text(json.dumps(TPL), "utf-8")
    Image.new("RGB", (1280, 720), (250, 240, 238)).save(tdir / "p001.blank.jpg")
    saved = dict(sources.POLICY)

    def wait(c, job):
        for _ in range(240):
            j = c.get(f"/api/jobs/{job}").json()
            if j["status"] != "running":
                return j
            time.sleep(0.5)
        raise AssertionError("job did not finish")
    try:
        c = TestClient(studio.create_app())
        j = wait(c, c.post("/api/templates/hr-attrition", json={"generate": True}).json()["job"])
        did = j["result"]["deck"]
        n = next(i for i, s in enumerate(c.get(f"/api/decks/{did}").json()["slides"]) if s.get("layout") not in ("cover", "closing", "agenda", "section", "statement"))
        # templates ranked for this slide (the local KB folder works with no NAS)
        t = c.get(f"/api/kb/templates?did={did}&n={n}").json()
        assert t["local_count"] == 1 and t["items"][0]["ref"] == "local/demo-set/demo/p001"
        assert c.get("/api/kb/pic?ref=local/demo-set/demo/p001").status_code == 200
        assert c.get("/api/kb/pic?ref=local/../../etc/passwd").status_code == 404
        # the slide on every layout, scored
        a = wait(c, c.post(f"/api/decks/{did}/alts/{n}").json()["job"])
        assert a["status"] == "done", a
        rows = c.get(f"/api/decks/{did}/alts/{n}").json()
        assert len(rows) == len(restyle.CONTENT_LAYOUTS) and c.get(f"/api/decks/{did}/alts/{n}/{rows[0]['png']}").status_code == 200
        before = c.get(f"/api/decks/{did}/text/{n}").json()["fields"]
        lay = wait(c, c.post(f"/api/decks/{did}/restyle", json={"slide": n, "layout": rows[0]["layout"]}).json()["job"])
        assert lay["status"] == "done", lay
        d2 = lay["result"]["deck"]
        assert [f["value"] for f in c.get(f"/api/decks/{d2}/text/{n}").json()["fields"]] == [f["value"] for f in before]
        # pour it into the KB template, then drag the title
        tp = wait(c, c.post(f"/api/decks/{d2}/restyle", json={"slide": n, "template": "local/demo-set/demo/p001"}).json()["job"])
        assert tp["status"] == "done", tp
        d3 = tp["result"]["deck"]
        bx = c.get(f"/api/decks/{d3}/boxes/{n}").json()
        assert bx["layout"] == "canvas" and bx["boxes"][0]["role"] == "title"
        mv = wait(c, c.post(f"/api/decks/{d3}/restyle", json={"slide": n, "boxes": [{"i": 0, "x": 0.2, "y": 0.05}] +
                                                                [{"i": b["i"]} for b in bx["boxes"][1:]]}).json()["job"])
        assert mv["status"] == "done", mv
        assert c.get(f"/api/decks/{mv['result']['deck']}/boxes/{n}").json()["boxes"][0]["x"] == 0.2
        assert c.post(f"/api/decks/{did}/restyle", json={"slide": n, "layout": "nope"}).status_code == 422
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)
