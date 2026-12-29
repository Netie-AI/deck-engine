"""Doc Studio: the rules composer, the understand fallback, the figure and identifier checks, a stand-in
model with a repair round, and the HTTP flow down to Word and PDF. Fictional data only, no network, no key."""
import json
import time
from pathlib import Path

import pytest

from deck_engine import schema
from deck_engine.studio import model, privacy

from doc_studio import compose, formats as F, panel, work

ROOT = Path(__file__).resolve().parent.parent
EX = ROOT / "doc_studio" / "examples"
WEEKLY = (EX / "inputs" / "weekly-notes-en.md").read_text(encoding="utf-8")
MINUTES = (EX / "inputs" / "minutes-notes-zh.txt").read_text(encoding="utf-8")


def _heads(spec, level=1):
    return [b["text"] for b in spec["body"] if b.get("type") == "heading" and b.get("level") == level]


def _blob(spec):
    return json.dumps(spec, ensure_ascii=False)


@pytest.mark.parametrize("name", sorted(p.name for p in EX.glob("*.json")))
def test_examples_validate_and_say_they_are_fictional(name):
    spec = json.loads((EX / name).read_text(encoding="utf-8"))
    assert schema.validate(spec) == []
    blob = _blob(spec).lower()
    assert "example" in blob or "示例" in blob


def test_formats_are_complete_in_both_languages():
    for k in F.ORDER:
        f = F.FORMATS[k]
        assert f["label"]["en"] and f["label"]["zh"] and f["pack"] in ("memo", "report-blue", "gov-official")
        assert set(f["order"]) == {s[0] for s in f["sections"]} and f["default"] in f["order"]
        assert F.outline_text(k, "zh") and F.outline_text(k, "en")
    assert F.guess("my weekly report for week 6") == "weekly" and F.guess("会议纪要") == "minutes"
    assert F.guess("训练营学习总结") == "learning" and F.guess("probation self-review") == "probation"
    assert F.guess("product catalog from the SKU table") == "catalog"
    assert F.guess("weekly report on the product lineup") == "weekly"
    assert F.guess("meeting notes for the sales brochure") == "minutes"


def test_weekly_notes_are_sorted_into_the_weekly_sections():
    spec = compose.compose("weekly", "en", "Weekly report, week 6", [("weekly-notes-en.md", WEEKLY)], [], [])
    assert schema.validate(spec) == []
    heads = _heads(spec)
    assert heads[0] == "This week: work and learning" and "Next week's plan" in heads and "Issues and support needed" in heads
    blob = _blob(spec)
    assert "9 of 10" in blob and "Staging cluster access" in blob and "Failover drill on Tuesday" in blob
    assert "Week 6 notes (example data, not real)" == spec["meta"]["subtitle"]     # the file's own title, not a heading
    assert "Week 6 notes" not in heads


def test_minutes_get_the_details_table_and_an_actions_table_without_repeats():
    spec = compose.compose("minutes", "zh", "", [("minutes-notes-zh.txt", MINUTES)], [], [])
    assert schema.validate(spec) == []
    assert _heads(spec) == ["会议基本信息", "讨论要点", "会议决定", "后续行动"]
    tables = [b for b in spec["body"] if b.get("type") == "table"]
    info, actions = tables[0], tables[-1]
    assert any("三楼小会议室" in json.dumps(r, ensure_ascii=False) for r in info["rows"])
    acts = [list(r.values()) if isinstance(r, dict) else r for r in actions["rows"]]
    assert len(acts) == 3
    first = json.dumps(acts[0], ensure_ascii=False)
    assert "陈杰" in first and "12月3日" in first and "负责人" not in first


def test_identifiers_are_removed_not_masked():
    text = MINUTES + "\n联系：wang.fang@example.com，电话 012-345 6789，身份证 000101-01-0003\n"
    private = privacy.scan_text(text)
    spec = compose.compose("minutes", "zh", "", [("m.txt", text)], [], private)
    blob = _blob(spec)
    assert "example.com" not in blob and "000101-01-0003" not in blob and "[email]" not in blob
    assert work.leaks(spec, private) == []


def test_english_titles_drop_chinese_numbering_from_report_blue():
    spec = compose.compose("learning", "en", "", [("notes.md", "## What I learned\n- Edge sites\n## Next steps\n- Lab by week 3")], [], [],
                           pack="report-blue")
    assert all(b.get("number") is False for b in spec["body"] if b.get("type") == "heading")
    zh = compose.compose("learning", "zh", "", [("notes.md", "## 学习内容\n- 边缘站点")], [], [], pack="report-blue")
    assert not any(b.get("number") is False for b in zh["body"] if b.get("type") == "heading")


def test_understand_without_a_key_guesses_and_asks(monkeypatch):
    monkeypatch.setattr(model, "available", lambda: False)
    und, usage = work.understand({"prompt": "把会议笔记整理成会议纪要"}, [], None, [], {"model": "x", "effort": "low"})
    assert usage == {"model": None} and und["doc"]["format"] == "minutes" and und["doc"]["lang"] == "zh"
    assert und["questions"][0]["question"] == "要写哪种文档？" and len(und["questions"]) == 4
    st = work.settle(und, {"q1": "周报"}, {"prompt": "x"})
    assert st["format"] == "weekly" and st["pack"] == "memo" and st["lang"] == "zh"
    en, _ = work.understand({"prompt": "weekly report", "format": "weekly", "lang": "en"}, [], None, [], {})
    assert en["questions"][0]["question"] == "Who reads it?"


def test_untraced_figures_are_found_and_file_figures_are_free():
    spec = compose.compose("weekly", "en", "", [("w.md", WEEKLY)], [], [])
    assert work.untraced(spec, [], WEEKLY) == []
    spec["body"].append({"type": "paragraph", "text": "Throughput rose 37.5% to 4,812 units."})
    found = {u["figure"] for u in work.untraced(spec, [], WEEKLY)}
    assert {"37.5", "4,812"} <= found


def _opts(fmt="weekly", lang="en", text=WEEKLY):
    return {"prompt": "Weekly report (example)", "format": fmt, "lang": lang, "pack": F.FORMATS[fmt]["pack"], "title": "",
            "answers": "", "sets": [], "private": [], "files": [("w.md", text)], "tables": "", "files_text": text,
            "free": text, "roles": {r: {"model": "stand-in", "effort": "low"} for r in ("understand", "write", "review")}}


def test_stand_in_model_writes_then_repairs_an_untraced_figure(monkeypatch):
    good = compose.compose("weekly", "en", "", [("w.md", WEEKLY)], [], [])
    bad = json.loads(json.dumps(good))
    bad["body"].append({"type": "paragraph", "text": "Saved 73 hours this week."})
    bad["studio_gaps"] = ["No due date for the drill report"]
    replies = [json.dumps(bad), json.dumps(good)]
    seen = []

    def ask(system, user, **kw):
        seen.append(user)
        return replies.pop(0), {"model": "stand-in", "input_tokens": 1, "output_tokens": 1}
    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", ask)
    res = work.write(_opts())
    assert res["rounds"] == 1 and res["untraced"] == [] and res["gaps"] == ["No due date for the drill report"]
    assert "Untraced figure 73" in seen[1]
    assert res["spec"]["kind"] == "doc" and res["spec"]["style"]["pack"] == "memo"


def test_rules_panel_names_missing_sections():
    spec = compose.compose("weekly", "en", "", [("w.md", "## Done this week\n- Survey sent")], [], [])
    res = panel.rules(spec, {"fails": 0}, "weekly")
    assert res["by"] == "rules" and 0 <= res["score"] <= 100
    assert any("Next week's plan" in f["problem"] for f in res["fixes"])
    assert "Whole document" in panel.fix_instruction(res) and panel.fix_instruction(res, []) == ""


def _wait(c, job, limit=600):
    for _ in range(limit):
        j = c.get(f"/api/jobs/{job}").json()
        if j["status"] != "running":
            return j
        time.sleep(0.3)
    raise AssertionError("job did not finish")


def test_http_flow_without_a_key(tmp_path, monkeypatch, policy):
    from fastapi.testclient import TestClient

    from deck_engine import sources
    from deck_engine.studio import app as studio
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(model, "available", lambda: False)
    saved = dict(sources.POLICY)
    try:
        c = TestClient(studio.create_app())
        assert c.get("/doc/").status_code == 200 and "Doc Studio" in c.get("/doc/").text
        assert '"/doc/"' in c.get("/static/shell.js").text                  # one navigation for every page
        info = c.get("/api/doc/info").json()
        assert [f["key"] for f in info["formats"]] == F.ORDER and {"memo", "report-blue", "gov-official"} <= {p["name"] for p in info["packs"]}
        assert "sk-ant" not in json.dumps(info) and "api_key" not in json.dumps(info).lower()
        pid = c.post("/api/doc/projects").json()["id"]
        r = c.post(f"/api/doc/projects/{pid}/files?filename=week6.md", content=WEEKLY.encode())
        assert r.status_code == 200 and r.json()["files"][0]["name"] == "week6.md"
        assert c.post(f"/api/doc/projects/{pid}/start", json={"prompt": "x", "format": "nope"}).status_code == 422
        j = _wait(c, c.post(f"/api/doc/projects/{pid}/start", json={"prompt": "My weekly report for week 6"}).json()["job"])
        assert j["status"] == "done", j
        p = c.get(f"/api/doc/projects/{pid}").json()
        assert p["understanding"]["doc"]["format"] == "weekly" and p["understanding"]["questions"]
        j = _wait(c, c.post(f"/api/doc/projects/{pid}/build", json={"answers": {}}).json()["job"])
        assert j["status"] == "done", j
        vid = j["result"]["version"]
        v = c.get(f"/api/doc/versions/{vid}").json()
        assert v["fails"] == 0 and v["format"] == "weekly" and v["outline"][0] == "This week: work and learning"
        docx = c.get(f"/api/doc/versions/{vid}/file/doc.docx")
        assert docx.status_code == 200 and docx.content[:2] == b"PK"
        assert c.get(f"/api/doc/versions/{vid}/file/doc.pdf").content[:4] == b"%PDF"
        assert c.get(f"/api/doc/versions/{vid}/page/1.png").headers["content-type"] == "image/png"
        assert c.get(f"/api/doc/versions/{vid}/file/..%2Fmeta.json").status_code == 404
        assert c.post(f"/api/doc/versions/{vid}/revise", json={"instruction": "shorter"}).status_code == 422
        j = _wait(c, c.post(f"/api/doc/versions/{vid}/panel").json()["job"])
        assert j["status"] == "done" and j["result"]["panel"]["by"] == "rules"
        j = _wait(c, c.post(f"/api/doc/versions/{vid}/render", json={"pack": "report-blue"}).json()["job"])
        assert j["status"] == "done", j
        v2 = c.get(f"/api/doc/versions/{j['result']['version']}").json()
        assert v2["pack"] == "report-blue" and v2["parent"] == vid
        assert [x["id"] for x in c.get("/api/doc/projects").json()] == [pid]
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)


LOOK_ANSWERS = {
    "family": "Family: series pages with a comparison table",
    "spread": "Spread: one product per landscape page",
    "lineup": "Lineup: a grid of cards",
    "brochure": "Brochure: one portrait page per product",
}

LAMP_CSV = (
    "id,name,type,wattage,use\n"
    "NL-01,Halo Desk,LED,12,Desk task light\n"
    "NL-02,Arc Floor,LED,18,Reading lamp\n"
    "NL-03,Cove Strip,LED,24,Cove lighting\n"
    "NL-04,Beam Spot,LED,30,Accent lighting\n"
    "NL-05,Well Path,LED,15,Path lighting\n"
)


def test_http_catalog_from_csv_every_look(tmp_path, monkeypatch, policy, needs_browser):
    """Ordinary CSV through Doc Studio HTTP, every advertised look. No invented specs."""
    from fastapi.testclient import TestClient

    from deck_engine import sources
    from deck_engine.studio import app as studio
    from doc_studio.catalog import LOOKS

    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(model, "available", lambda: False)
    saved = dict(sources.POLICY)
    try:
        c = TestClient(studio.create_app())
        prev = c.get("/api/doc/format-preview/catalog.png")
        assert prev.status_code == 200 and prev.headers["content-type"].startswith("image/png")
        pid = c.post("/api/doc/projects").json()["id"]
        up = c.post(f"/api/doc/projects/{pid}/files?filename=lamps.csv", content=LAMP_CSV.encode())
        assert up.status_code == 200 and up.json()["tables"]
        note = c.post(f"/api/doc/projects/{pid}/files?filename=about.md",
                      content=b"Company: Northline Lamps\nEmail: hello@northline.test\n")
        assert note.status_code == 200
        j = _wait(c, c.post(f"/api/doc/projects/{pid}/start",
                            json={"prompt": "Product catalog from the SKU table",
                                  "format": "catalog", "lang": "en"}).json()["job"])
        assert j["status"] == "done", j
        assert LOOKS == ("family", "spread", "lineup", "brochure")
        for look in LOOKS:
            j = _wait(c, c.post(f"/api/doc/projects/{pid}/build",
                                json={"answers": {"q1": LOOK_ANSWERS[look]}}).json()["job"], limit=900)
            assert j["status"] == "done", (look, j)
            vid = j["result"]["version"]
            v = c.get(f"/api/doc/versions/{vid}").json()
            assert v["fails"] == 0, (look, v.get("issues"))
            assert v["title"]
            assert v["outline"]
            assert v["format"] == "catalog"
            spec = c.get(f"/api/doc/versions/{vid}/file/spec.json").json()
            assert spec["kind"] == "catalog" and spec["look"] == look
            names = [p["name"] for p in spec["products"]]
            assert names == ["Halo Desk", "Arc Floor", "Cove Strip", "Beam Spot", "Well Path"]
            assert all(p.get("form") not in ("LED", "led") for p in spec["products"])
            pdf = c.get(f"/api/doc/versions/{vid}/file/doc.pdf")
            assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
            html = c.get(f"/api/doc/versions/{vid}/file/doc.html")
            assert html.status_code == 200
            body = html.content.decode("utf-8", "replace")
            for name in names:
                assert name in body
            assert "file://" not in body.lower()
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)
