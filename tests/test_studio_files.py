"""Deck Studio 0.6: every file a person has (documents, pictures), cover photos, the learned house style,
the review panel and the private key file. All data here is fictional (example data, not real); no test
touches the network or a real key."""
import io
import json
import time

import pytest

from deck_engine import engine, sources
from deck_engine.studio import formats, library, model, notes, panel, photos, privacy

NAME = "Lim Mei Ling"
STAFF = "01234567"
IC = "000101-01-0002"


def docx_bytes() -> bytes:
    import docx
    d = docx.Document()
    d.add_heading("Weekly report, week 3 (example data)", level=1)
    d.add_paragraph(f"Name: {NAME}. Staff No: {STAFF}.")
    d.add_paragraph("Plans finished: 7 of 9. Lesson: start the test plan before the build.")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Task", "Hours"
    t.cell(1, 0).text, t.cell(1, 1).text = "Site survey", "12"
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def pdf_bytes(scanned: bool) -> bytes:
    from conftest import make_pdf
    if scanned:
        return make_pdf([{"rect": (40, 40, 400, 300, (204, 25, 25))}])
    return make_pdf([{"text": [(72, 720, 11, "Mentor feedback (example data): clear weekly plans, slow on handover.")]}])


def png_bytes(color=(30, 90, 160), size=(1200, 800)) -> bytes:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, "PNG")
    return b.getvalue()


# ---------------------------------------------------------------- reading files

def test_documents_and_pictures_are_read_and_personal_ids_masked(tmp_path):
    w = notes.add(tmp_path, "week3.docx", docx_bytes())
    assert w["kind"] == "word" and "# Weekly report, week 3" in notes.text_of(tmp_path, w)
    assert "Site survey | 12" in notes.text_of(tmp_path, w)
    assert {p["kind"] for p in w["private"]} == {"employee number"}
    pub = notes.public(w)
    assert STAFF not in json.dumps(pub) and "text" not in pub and pub["private"] == ["employee number"]

    p = notes.add(tmp_path, "feedback.pdf", pdf_bytes(False))
    assert p["pages"] == 1 and "slow on handover" in notes.text_of(tmp_path, p) and p["images"] == 0
    s = notes.add(tmp_path, "scan.pdf", pdf_bytes(True))
    assert s["images"] == 1 and "without a text layer" in s["note"]

    h = notes.add(tmp_path, "page.html", b"<html><script>var x=1</script><body><h1>Results</h1><p>82% on time</p></body></html>")
    t = notes.text_of(tmp_path, h)
    assert "82% on time" in t and "var x" not in t

    pic = notes.add(tmp_path, "whiteboard.png", png_bytes())
    assert pic["kind"] == "picture" and pic["images"] == 1 and pic["chars"] == 0 and "Claude reads" in pic["note"]
    notes.set_read(tmp_path, pic["id"], f"Whiteboard: sprint goals, owner {NAME}, contact {IC}")
    pic = notes.load(tmp_path, pic["id"])
    assert pic["read"] and "read from the pictures by the model" in notes.text_of(tmp_path, pic)

    metas = [w, p, s, h, pic]
    prompt = notes.for_prompt(tmp_path, metas)
    assert STAFF not in prompt and IC not in prompt and "Plans finished: 7 of 9" in prompt
    blocks = notes.image_blocks(tmp_path, metas)
    assert blocks and all(b["type"] in ("text", "image") for b in blocks)
    assert sum(b["type"] == "image" for b in blocks) == 2
    with pytest.raises(notes.NoteError):
        notes.add(tmp_path, "virus.exe", b"MZ")
    assert notes.load(tmp_path, "../etc") is None


def test_text_scan_finds_ids_but_not_figures():
    found = privacy.scan_text(f"Staff No: 1234567. Badge {STAFF}. IC {IC}. mei.ling@example.com. "
                              "Revenue 12,345,678 and 0.1234567, year 2024, 82%.")
    kinds = sorted(f["kind"] for f in found)
    assert kinds == ["email", "employee number", "employee number", "identity number"]
    masked = privacy.mask_text(f"Badge {STAFF}, IC {IC}", found)
    assert STAFF not in masked and IC not in masked


# ---------------------------------------------------------------- cover photos

def _spec(pack="huawei-red"):
    s = formats.preview_spec("review")          # starts with a cover
    s["slides"] = s["slides"][:2]
    s["style"]["pack"] = pack
    return s


def test_pack_photo_only_when_asked_and_renders_clean():
    plain = engine.render(_spec(), formats=("html",))
    html_of = lambda r: next(v for k, v in r["files"].items() if k.endswith(".html")).decode("utf-8")
    assert "parachute" not in html_of(plain) and "data:image/jpeg" not in html_of(plain)
    s = photos.apply(_spec(), {"mode": "pack"}, None, True)
    assert s["meta"]["cover_photo"] is True
    res = engine.render(s, formats=("html",))
    assert res["report"]["fails"] == 0, [i for x in res["report"]["slides"] for i in x.get("issues") or []]
    h = html_of(res)
    assert "data:image/jpeg;base64" in h and "cv-wash" in h and "Michel Paz" in h


def test_photo_choice_is_applied_at_render_and_never_stored(tmp_path):
    from PIL import Image
    f = tmp_path / "wm-abc-full.jpg"
    Image.new("RGB", (1600, 900), (240, 240, 245)).save(f, "JPEG")
    choice = {"mode": "chosen", "id": "wm-abc", "title": "Sky", "credit": "Photo: Example, CC0", "licence": "CC0", "tone": "light"}
    spec = _spec("consult")
    s = photos.apply(spec, choice, f, False)
    cover = s["slides"][0]
    assert cover["image"]["src"].startswith("data:image/jpeg;base64,") and cover["image"]["studio_photo"]
    assert cover["variant"]["cover"] == "wash" and not (spec["slides"][0].get("image") or {}).get("studio_photo")
    again = photos.apply(s, {"mode": "none"}, None, True)
    assert not (again["slides"][0].get("image") or {}).get("studio_photo") and "cover_photo" not in again["meta"]
    assert "cover" not in (again["slides"][0].get("variant") or {})
    res = engine.render(s, formats=("html",))
    assert res["report"]["fails"] == 0 and "Photo: Example, CC0" in next(v for k, v in res["files"].items() if k.endswith(".html")).decode()
    assert "cover_photo" not in photos.apply(spec, {"mode": "pack"}, None, False)["meta"]


def test_photos_come_only_from_free_hosts(monkeypatch):
    assert photos._host_ok("https://upload.wikimedia.org/a.jpg") and photos._host_ok("https://images.pexels.com/p.jpg")
    assert photos._host_ok("https://thumb.wikimedia.org/wikipedia/commons/thumb/a/ab/x.jpg/500px-x.jpg")
    for bad in ("http://upload.wikimedia.org/a.jpg", "https://example.com/a.jpg", "https://upload.wikimedia.org.evil.test/a.jpg"):
        assert not photos._host_ok(bad)
        with pytest.raises(photos.PhotoError):
            photos.save(bad, __import__("pathlib").Path("x.jpg"))
    reply = {"query": {"pages": {
        "1": {"index": 1, "title": "File:Sky.jpg", "imageinfo": [{"url": "https://upload.wikimedia.org/s.jpg", "thumburl": "https://upload.wikimedia.org/480px-s.jpg",
              "width": 4000, "height": 2500, "descriptionurl": "https://commons.wikimedia.org/wiki/File:Sky.jpg",
              "extmetadata": {"LicenseShortName": {"value": "CC0"}, "Artist": {"value": "<a>Example Person</a>"}}}]},
        "2": {"index": 2, "title": "File:BySA.jpg", "imageinfo": [{"url": "https://upload.wikimedia.org/b.jpg", "width": 4000, "height": 2500,
              "extmetadata": {"LicenseShortName": {"value": "CC BY-SA 4.0"}}}]},
        "3": {"index": 3, "title": "File:Tall.jpg", "imageinfo": [{"url": "https://upload.wikimedia.org/t.jpg", "width": 1000, "height": 3000,
              "extmetadata": {"LicenseShortName": {"value": "Public domain"}}}]}}}}
    seen = []
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.setattr(photos, "_get", lambda url, headers=None, limit=0: seen.append(url) or json.dumps(reply).encode())
    items = photos.search("parachute; in <clouds>", 4)
    assert [i["title"] for i in items] == ["Sky"] and items[0]["licence"] == "CC0" and items[0]["credit"] == "Photo: Example Person, CC0"
    assert items[0]["full"] == "https://upload.wikimedia.org/1920px-s.jpg"      # 1920 px fills a 16:9 page, and Wikimedia throttles odd sizes
    assert "parachute" in seen[0] and "%3C" not in seen[0]


# ---------------------------------------------------------------- the house style

def test_library_learns_from_references_and_changes(tmp_path):
    assert library.text(tmp_path) == ""
    metas = [{"facts": [{"words": 60, "charts": ["bar"], "tables": [1]}, {"words": 80, "charts": ["line"]}]}]
    ref = {"patterns": ["Conclusion title with a figure", "Red accent bar"], "slide_types": ["dashboard", "exhibits"], "palette": ["#C7000B"]}
    library.add_reference(tmp_path, ref, metas)
    library.add_reference(tmp_path, {"patterns": ["conclusion title with a figure."], "slide_types": ["dashboard"]}, metas)
    library.add_change(tmp_path, "No empty slides, denser", "review", "huawei-red")
    library.add_change(tmp_path, "Fix these problems: ...", "review", "huawei-red")
    s = library.summary(tmp_path)
    assert s["references"] == 2 and s["changes"] == 1 and s["patterns"][0] == "conclusion title with a figure"
    assert s["words"] == 70 and s["slide_types"][0] == "dashboard"
    t = library.text(tmp_path)
    assert "House style" in t and "no empty slides, denser" in t
    library.forget(tmp_path)
    assert library.summary(tmp_path)["references"] == 0


# ---------------------------------------------------------------- the panel

def test_defence_format_renders_clean_and_the_rules_panel_grills_it():
    spec = formats.preview_spec("defense")
    rep = engine.render(spec, formats=("html",))["report"]
    assert rep["fails"] == 0 and spec["style"]["pack"] == "huawei-review"
    r = panel.rules(spec, rep, "defense")
    assert [c["name"] for c in r["criteria"]] == [n for n, _ in panel.CRITERIA["defense"]]
    assert r["by"] == "rules" and 0 <= r["score"] <= 100 and r["questions"]
    thin = {"slides": [{"layout": "cover", "title": "Me"}, {"layout": "bullets", "title": "Work", "bullets": ["Did things"]}]}
    t = panel.rules(thin, {"fails": 1}, "defense")
    assert t["verdict"] == "not yet" and t["score"] < r["score"]
    assert any("time went" in f["problem"] for f in t["fixes"])
    text = panel.fix_instruction(t, [0])
    assert text.startswith("Apply the review panel's fixes") and text.count("\n- ") == 1
    assert panel.fix_instruction(t, []) == ""


def test_panel_with_a_stand_in_model(monkeypatch, tmp_path):
    seen = {}
    reply = {"score": 140, "verdict": "maybe", "summary": "Results are clear; the time split is missing.",
             "criteria": [{"name": "results", "score": 9, "why": "Clear"}, {"name": "Honesty", "score": 0, "why": "No gaps"}],
             "questions": [{"who": "Line manager", "question": "Why did week 3 slip?", "why": "Delivery", "answer": "Week 3 report: the site was closed."},
                           {"who": "HR", "question": "  ", "why": "", "answer": ""}],
             "fixes": [{"slide": 99, "problem": "No time chart", "fix": "Add one"}, {"slide": 2, "problem": "x", "fix": ""}]}

    def ask(system, user, **kw):
        seen.update(system=system, user=user, kw=kw)
        return json.dumps(reply), {"model": "stand-in"}

    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", ask)
    spec = formats.preview_spec("defense")
    res, usage = panel.review(spec, {"score": 98}, "defense", f"weekly report (masked) {privacy.mask('01234567')}", None,
                              {"model": "summarize", "effort": "high"}, brief="Probation defence (example data)")
    assert usage["model"] == "stand-in" and seen["kw"]["schema"] is panel.SCHEMA and seen["kw"]["model"] == "summarize"
    assert "probation" in seen["system"].lower()
    assert res["score"] == 100 and res["verdict"] == "not yet"
    assert res["criteria"][0] == {"name": "Results", "score": 5, "why": "Clear"} and res["criteria"][1]["score"] == 1
    assert len(res["questions"]) == 1 and len(res["fixes"]) == 1 and res["fixes"][0]["slide"] == len(spec["slides"])


# ---------------------------------------------------------------- the key file

def test_key_file_sets_only_allowed_names_and_never_shows_them(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("# private\nOPENVAULT_KEY='test-not-a-real-key'\nexport PEXELS_API_KEY=test-pexels\nPATH=/evil\nOTHER=1\n",
                 encoding="utf-8")
    for n in ("OPENVAULT_KEY", "OPENVAULT_URL", "PEXELS_API_KEY", "CURSOR_API_KEY"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.delenv("DECK_STUDIO_CURSOR", raising=False)
    monkeypatch.setattr(model, "_SOURCE", {})
    monkeypatch.setattr(model, "ENV_FILE", f)
    path_before = __import__("os").environ.get("PATH")
    assert sorted(model.load_env_file(f)) == ["OPENVAULT_KEY", "PEXELS_API_KEY"]
    assert __import__("os").environ.get("PATH") == path_before and model.available()
    c = model.credential()
    assert c == {"found": True, "from": "file", "file": str(f)}
    info = json.dumps(model.info({}))
    assert "test-not-a-real-key" not in info and "test-pexels" not in info
    monkeypatch.setenv("OPENVAULT_KEY", "from-env")
    monkeypatch.delenv("PEXELS_API_KEY")
    assert model.load_env_file(f) == ["PEXELS_API_KEY"]
    assert model.load_env_file(tmp_path / "missing.env") == []
    assert model.ENV_OFF and model.load_env() == []          # the tests never read a real key


@pytest.mark.skipif(__import__("os").name != "nt", reason="the saved user environment is a Windows store")
def test_key_from_the_saved_windows_environment(monkeypatch):
    import sys
    import types
    saved = {"OPENVAULT_KEY": "test-not-a-real-key", "PATH": "C:\\evil"}

    class Key:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def query(key, name):
        if name not in saved:
            raise OSError(name)
        return saved[name], 1

    fake = types.SimpleNamespace(HKEY_CURRENT_USER=1, OpenKey=lambda root, sub: Key(), QueryValueEx=query)
    monkeypatch.setitem(sys.modules, "winreg", fake)
    for n in model.ENV_NAMES:
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setattr(model, "_SOURCE", {})
    path_before = __import__("os").environ.get("PATH")
    assert model.load_user_env() == ["OPENVAULT_KEY"]
    assert __import__("os").environ.get("PATH") == path_before
    c = model.credential()
    assert c["found"] and c["from"] == "windows" and "test-not-a-real-key" not in json.dumps(model.info({}))


# ---------------------------------------------------------------- HTTP

def _wait(c, job):
    for _ in range(600):
        j = c.get(f"/api/jobs/{job}").json()
        if j["status"] != "running":
            return j
        time.sleep(0.5)
    raise AssertionError("job did not finish")


def test_http_all_files_photo_and_panel(tmp_path, monkeypatch, policy):
    from fastapi.testclient import TestClient

    from deck_engine.studio import app as studio
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setenv("DECK_STUDIO_PHOTOS", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(model, "available", lambda: False)
    saved = dict(sources.POLICY)
    try:
        c = TestClient(studio.create_app())
        pid = c.post("/api/projects").json()["id"]
        up = lambda name, blob: c.post(f"/api/projects/{pid}/files?filename={name}", content=blob)
        r = up("plans.csv", b"week,plans_done,plans_set\n1,2,3\n2,3,3\n3,2,3\n")
        assert r.status_code == 200 and r.json()["added"][0]["rows"] == 3
        r = up("week3.docx", docx_bytes()).json()
        assert r["files"][0]["kind"] == "word" and STAFF not in json.dumps(r)
        assert up("board.png", png_bytes()).json()["files"][0]["kind"] == "picture"
        prose = "Mentor notes (example data, not real)\nWeek 3: handover was late.\nLesson: start the test plan earlier.\nNext: train two joiners."
        assert up("notes.txt", prose.encode()).json()["files"][0]["kind"] == "text"
        assert up("hours.txt", b"week\thours\n1\t30\n2\t32\n3\t28\n").json()["added"][0]["rows"] == 3
        assert up("x.exe", b"MZ").status_code == 422
        p = c.get(f"/api/projects/{pid}").json()
        assert [f["name"] for f in p["files"]] == ["week3.docx", "board.png", "notes.txt"] and p["pack_photo"] is True
        assert STAFF not in json.dumps(p)
        j = _wait(c, c.post(f"/api/projects/{pid}/start", json={"prompt": "Probation defence for my six months (example data)"}).json()["job"])
        assert j["status"] == "done", j
        u = j["result"]["understanding"]
        assert u["deck"]["format"] == "defense" and u["photo"] == "parachute in clouds" and len(u["files"]) == 3
        assert c.get(f"/api/projects/{pid}").json()["photo"] == {"mode": "pack"}
        assert c.get("/api/pack-photo/huawei-red.jpg").headers["content-type"] == "image/jpeg"
        assert c.get("/api/pack-photo/consult.jpg").status_code == 404
        assert c.put(f"/api/projects/{pid}/photo", json={"mode": "chosen", "id": "wm-nothere"}).status_code == 404
        assert c.get(f"/api/projects/{pid}/photos/..%2Fmeta.jpg").status_code == 404
        # a probation review is a known use case: the studio asks for what the files do not hold before it builds
        j = _wait(c, c.post(f"/api/projects/{pid}/build", json={"answers": {}, "best_of": 0}).json()["job"])
        assert j["status"] == "done" and j["result"]["deck"] is None and j["result"]["needs"]["usecase"] == "performance_review", j
        given = {m["section"]: "Given by the user in the example, with enough words to count as the section." for m in j["result"]["needs"]["missing"]}
        j = _wait(c, c.post(f"/api/projects/{pid}/build", json={"answers": {}, "best_of": 0, "needs_answers": given}).json()["job"])
        assert j["status"] == "done", j
        did = j["result"]["deck"]
        d = c.get(f"/api/decks/{did}").json()
        assert d["fails"] == 0 and d["style"]["pack"] == "huawei-review" and d["panel"] is None
        stored = (tmp_path / "projects" / pid / "decks" / did / "spec.json").read_text(encoding="utf-8")
        assert "cover_photo" not in stored and "base64" not in stored     # the photo is added at render time only
        assert c.post(f"/api/decks/{did}/panel/fix", json={"picks": [0]}).status_code == 404
        j = _wait(c, c.post(f"/api/decks/{did}/panel", json={}).json()["job"])
        assert j["status"] == "done", j
        res = c.get(f"/api/decks/{did}").json()["panel"]
        assert res["by"] == "rules" and [x["name"] for x in res["criteria"]] == [n for n, _ in panel.CRITERIA["defense"]]
        assert c.post(f"/api/decks/{did}/panel/fix", json={"picks": []}).status_code == 422
        fid = p["files"][0]["id"]
        assert c.delete(f"/api/projects/{pid}/files/{fid}").json() == {"ok": True}
        assert c.delete(f"/api/projects/{pid}/files/{fid}").status_code == 404
        s = c.put("/api/settings", json={"learn": False, "review": {"model": "reason", "effort": "max"}}).json()
        assert s["learn"] is False and s["roles"]["review"] == {"model": "reason", "effort": "max"} and "library" in s
        assert c.delete("/api/library").json()["library"]["references"] == 0
        assert "test-not-a-real-key" not in json.dumps(c.get("/api/info").json())
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)


def test_only_a_defence_starts_with_the_pack_photo(tmp_path, monkeypatch, policy):
    """The scale run put the same parachute on every hw-report deck: a work report now starts with the pack's drawn art."""
    from fastapi.testclient import TestClient

    from deck_engine.studio import app as studio
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setenv("DECK_STUDIO_PHOTOS", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(model, "available", lambda: False)
    c = TestClient(studio.create_app())
    pid = c.post("/api/projects").json()["id"]
    c.post(f"/api/projects/{pid}/files?filename=tickets.csv", content=b"month,tickets\n2026-07,214\n2026-12,81\n")
    j = _wait(c, c.post(f"/api/projects/{pid}/start",
                        json={"prompt": "Half-year review of network tickets (example data)", "format": "review", "pack": "hw-report"}).json()["job"])
    assert j["status"] == "done", j
    p = c.get(f"/api/projects/{pid}").json()
    assert p["pack_photo"] is True and p["photo"] == {"mode": "none"}
