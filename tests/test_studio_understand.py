"""Deck Studio, the understanding step: form-like sheets read by label, personal data kept off slides,
deck formats, the one-glance questions (rules and a stand-in model), reference slides and the HTTP flow.
All data here is fictional (example data, not real)."""
import base64
import io
import json
import time

import openpyxl
import pytest

from deck_engine import engine, sources
from deck_engine.studio import build, extract, formats, model, privacy, refs, understand
from deck_engine.studio import data as D

IC = "000101-01-0001"
NAME = "TAN AH KOW"


def workbook() -> bytes:
    """Three monthly payslips of a made-up employee; September has one extra line, so its rows shift."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for m, ytd, npl in (("SEP", 5616, True), ("OCT", 6240, False), ("NOV", 6864, False)):
        ws = wb.create_sheet(f"{m}_2024")
        rows = [["Example Metalworks Sdn. Bhd.", None, None, None, None, None, None, "DEPT #: FINANCE", None, None, None, None, "EPF #:", 12345678, f"END-{m}2024"],
                [f"NAME: {NAME}", None, None, None, None, None, None, "EMP #: X0001", None, None, None, None, "SOCSO #:", IC],
                [f"I/C No #: {IC}", None, None, None, None, "Tax #:", "SG0000000001"],
                ["DESCRIPTION", None, None, "HOUR", "DAY", "RATE", None, None, None, "EARNINGS", None, None, None, None, None, "DEDUCTIONS"],
                ["BASIC WAGE", None, None, "(WORKING DAY : 22.00)", None, None, None, None, None, 5200, None, "EMPLOYEE EPF", None, None, None, 572]]
        if npl:
            rows.append(["NPL Hour-C", None, None, 0.5, None, 29.5, None, None, None, -14.75])
        rows += [["PCB", None, None, None, None, None, None, None, None, None, None, None, None, None, None, 210.5],
                 ["TOTAL EARNINGS", None, None, None, None, None, None, None, None, 5200 - (14.75 if npl else 0), None, "TOTAL DEDUCTIONS", None, None, None, 782.5],
                 ["<CURRENT>", None, "<Y.T.D>", None, None, None, None, None, None, None, None, "NETT WAGE", None, None, None, round(5200 - (14.75 if npl else 0) - 782.5, 2)],
                 ["Employer EPF", None, 624, None, ytd, None, "(Er Vol)"]]
        for r in rows:
            ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def sheets():
    sets = D.parse("payslips.xlsx", workbook(), set())
    for ds in sets:
        ds["private"] = privacy.scan(ds)
    return sets


# ---------------------------------------------------------------- reading forms

def test_form_sheets_are_kept_as_grids_and_read_by_label():
    sets = sheets()
    assert len(sets) == 3 and all(ds.get("grid") and ds["sheet"] for ds in sets)
    kinds = {p["kind"] for p in sets[0]["private"]}
    assert {"identity number", "tax number", "EPF number", "SOCSO number", "name", "employee number"} <= kinds
    made = extract.auto(sets, {ds["name"] for ds in sets})
    assert len(made) == 1
    t = made[0]
    assert [r["sheet"] for r in t["rows"]] == ["SEP_2024", "OCT_2024", "NOV_2024"]
    assert [r["nett_wage"] for r in t["rows"]] == [4402.75, 4417.5, 4417.5]
    # the same label sits one row lower in September: every value keeps its own cell
    cells = t["extracted"]["cells"]
    assert cells[0]["total_earnings"] == "SEP_2024!J8" and cells[1]["total_earnings"] == "OCT_2024!J7"
    # identifiers are never read as figures
    assert 12345678 not in [v for r in t["rows"] for v in r.values()]
    assert understand.mark_raw(sets + made) and all(ds["role"] == "raw" for ds in sets)


def test_a_mapping_reads_cells_and_reports_what_it_cannot_find():
    sets = sheets()
    m = {"name": "pay", "label": "Monthly pay", "about": "Take-home pay by month", "sheets": [ds["name"] for ds in sets],
         "columns": [{"key": "month", "label": "Month", "source": "sheet"},
                     {"key": "net", "label": "Net pay", "source": "anchor", "anchor": "NETT WAGE", "direction": "right", "nth": 1, "kind": "number", "unit": "RM"},
                     {"key": "er_ytd", "label": "Employer EPF to date", "source": "anchor", "anchor": "Employer EPF", "direction": "right", "nth": 2, "kind": "number", "unit": "RM"},
                     {"key": "bonus", "label": "Bonus", "source": "anchor", "anchor": "BONUS", "direction": "right", "nth": 1, "kind": "number", "unit": ""}]}
    t = extract.build(m, sets, {ds["name"] for ds in sets})
    assert t["rows"] == [{"month": "SEP_2024", "net": 4402.75, "er_ytd": 5616}, {"month": "OCT_2024", "net": 4417.5, "er_ytd": 6240},
                         {"month": "NOV_2024", "net": 4417.5, "er_ytd": 6864}]
    assert t["units"]["net"] == "RM" and len(t["extracted"]["missing"]) == 3 and extract.coverage(t) == 1.0
    # the model's mapping replaces the automatic reading of the same sheets
    auto = extract.auto(sets, {ds["name"] for ds in sets})
    made, drop, notes = understand.apply({"extract": [m]}, sets + auto)
    assert [d["name"] for d in made] == ["pay"] and drop == [auto[0]["name"]] and notes == []
    # a mapping that finds nothing is dropped and the automatic one stays
    bad = {**m, "name": "nothing", "columns": [{"key": "x", "label": "X", "source": "anchor", "anchor": "NO SUCH LABEL"}]}
    made, drop, notes = understand.apply({"extract": [bad]}, sets + auto)
    assert made == [] and drop == [] and notes


# ---------------------------------------------------------------- personal data

def test_personal_data_is_masked_for_the_model_and_fails_on_a_slide():
    sets = sheets()
    grid = json.dumps(privacy.masked_grid(sets[0]["grid"], sets[0]["private"]))
    assert IC not in grid and NAME not in grid and "[identity number]" in grid
    text = understand.context({"prompt": "Pay over three months"}, sets, [])
    assert IC not in text and NAME not in text and "NETT WAGE" in text
    spec = {"kind": "deck", "meta": {"title": "Pay", "lang": "en"}, "style": {"pack": "consult"},
            "slides": [{"layout": "cover", "title": f"Pay of IC {IC}", "subtitle": "Example data"}]}
    res = build.problems(spec, {"brief": ""}, sets)
    rules = [(i["rule"], i["severity"]) for s in res["report"]["slides"] for i in s.get("issues") or []]
    assert ("sensitive", "fail") in rules and res["report"]["fails"] >= 1
    assert any("(sensitive)" in x for x in build.repair_lines(res))
    # speaker notes are not printed on the slide
    spec["slides"][0].update(title="Pay", notes=f"IC {IC} for the record")
    assert privacy.leaks(spec, sets[0]["private"]) == []


def test_tidy_tables_hide_personal_values_from_the_model_and_the_browser():
    ds = D.parse("staff.csv", b"staff,email,hours\nA,a.person@example.com,40\nB,b.person@example.com,38\n", set())[0]
    ds["private"] = privacy.scan(ds)
    assert {p["kind"] for p in ds["private"]} == {"email"}
    assert "a.person@example.com" not in D.for_prompt([ds])
    assert "a.person@example.com" not in json.dumps(D.public(ds))


# ---------------------------------------------------------------- formats

def test_formats_differ_in_structure_and_render_clean():
    layouts = {}
    for k in formats.ORDER:
        spec = formats.preview_spec(k)
        rep = engine.render(spec, formats=("html",))["report"]
        assert rep["fails"] == 0, (k, [i for s in rep["slides"] for i in s.get("issues") or []])
        layouts[k] = tuple(s.get("layout") for s in spec["slides"])
        assert "Example data" in json.dumps(spec)
    assert len(set(layouts.values())) == len(layouts)
    assert {formats.FORMATS[k]["density"] for k in formats.ORDER} >= {"airy", "standard", "dense", "packed"}
    assert "speaker notes" in formats.guide_text("review", notes=True)


# ---------------------------------------------------------------- the questions

def test_understanding_without_a_model_asks_and_settles(monkeypatch):
    monkeypatch.setattr(model, "available", lambda: False)
    sets = sheets()
    sets += extract.auto(sets, {ds["name"] for ds in sets})
    res, usage = understand.run({"prompt": "Pitch to investors for our seed round"}, sets, None, [], {"model": "m", "effort": "low"})
    assert usage == {"model": None} and res["deck"]["format"] == "pitch" and len(res["questions"]) == 4
    assert "form-like" in res["summary"]
    answers = {"q1": "Business proposal", "q3": "Short (5-7 slides)", "q4": "Yes, a short script per slide", "_note": "Lead with net pay."}
    st = understand.settle(res, answers, {"format": "pitch"})
    assert st["format"] == "proposal" and st["slides"] == 6 and st["notes"] is True
    text = understand.answers_text(res, answers)
    assert "Short (5-7 slides)" in text and "Lead with net pay." in text
    assert understand.settle(res, {"q4": "No"}, {})["notes"] is False


def test_a_diagram_is_read_before_the_text_model(monkeypatch):
    blocks = [
        {"type": "text", "text": "File guide, picture 1:"},
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "YQ=="}},
    ]
    seen = {}

    def see(prompt, images, **_k):
        seen["prompt"] = prompt
        seen["images"] = images
        return "Title: Five Steps. Axis: Month -3 to Month 21. One diagram.", {}

    monkeypatch.setattr(understand.model, "see", see)
    text = understand.read_pictures(blocks)
    assert "Month -3" in text
    assert seen["images"][0].startswith("data:image/jpeg;base64,YQ==")
    assert "background" in seen["prompt"]


def test_understanding_with_a_stand_in_model(monkeypatch):
    sets = sheets()
    seen = {}
    reply = {"summary": "Three payslips; the deck shows take-home pay by month.",
             "deck": {"title": "Take-home pay, Sep to Nov", "format": "nonsense", "audience": "Family", "lang": "en", "slides": 99},
             "data": [{"dataset": sets[0]["name"], "about": "September payslip", "use": False}, {"dataset": "invented", "about": "x", "use": True}],
             "extract": [{"name": "pay", "label": "Monthly pay", "about": "Net pay by month", "sheets": [ds["name"] for ds in sets],
                          "columns": [{"key": "month", "label": "Month", "source": "sheet", "anchor": "", "direction": "right", "nth": 1, "kind": "text", "unit": ""},
                                      {"key": "net", "label": "Net pay", "source": "anchor", "anchor": "NETT WAGE", "direction": "right", "nth": 1, "kind": "number", "unit": "RM"}]}],
             "reference": {"summary": "", "palette": ["#C7000B", "red"], "patterns": [], "slide_types": ["cover", "not-a-layout"]},
             "suggest": ["Add December to show the year end."],
             "questions": [{"id": "x", "question": "Who is it for?", "options": ["Family", "Bank"], "multi": False, "recommended": 1},
                           {"id": "y", "question": "Only one option?", "options": ["Yes"], "multi": False, "recommended": 0}]}

    def ask(system, user, **kw):
        seen.update(system=system, user=user, kw=kw)
        return json.dumps(reply), {"model": "stand-in", "input_tokens": 1, "output_tokens": 1}

    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", ask)
    res, _ = understand.run({"prompt": "Explain the pay (example data)", "format": "minimal"}, sets, None, [],
                            {"model": "ontology", "effort": "low"})
    assert seen["kw"]["model"] == "ontology" and seen["kw"]["effort"] == "low" and seen["kw"]["schema"] is understand.SCHEMA
    assert IC not in json.dumps(seen["user"]) and NAME not in json.dumps(seen["user"])
    assert res["deck"]["format"] == "minimal" and res["deck"]["slides"] == 40
    assert [d["dataset"] for d in res["data"]] == [sets[0]["name"]]
    assert [q["id"] for q in res["questions"]] == ["q1"] and res["questions"][0]["recommended"] == 1
    assert res["reference"]["palette"] == ["#C7000B"] and res["reference"]["slide_types"] == ["cover"]
    made, drop, notes = understand.apply(res, sets)
    assert made[0]["rows"][0] == {"month": "SEP_2024", "net": 4402.75} and made[0]["extracted"]["method"] == "model"


# ---------------------------------------------------------------- reference slides

def test_reference_images_and_model_blocks(tmp_path):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (2000, 1125), (200, 30, 30)).save(b, "PNG")
    meta = refs.add(tmp_path, "sample-slide.png", b.getvalue())
    assert meta["kind"] == "image" and meta["pages"] == 1 and refs.page_path(tmp_path, meta["id"], 1)
    assert refs.load(tmp_path, meta["id"])["name"] == "sample-slide.png"
    blocks = refs.model_blocks(tmp_path, [meta])
    assert blocks[0]["type"] == "text" and blocks[-1]["type"] == "image" and blocks[-1]["source"]["media_type"] == "image/jpeg"
    with pytest.raises(refs.RefError):
        refs.add(tmp_path, "notes.txt", b"hello")
    assert refs.load(tmp_path, "../x") is None and refs.page_path(tmp_path, "zz", 1) is None


# ---------------------------------------------------------------- HTTP

def _wait(c, job):
    for _ in range(600):
        j = c.get(f"/api/jobs/{job}").json()
        if j["status"] != "running":
            return j
        time.sleep(0.5)
    raise AssertionError("job did not finish")


def test_http_ask_answer_build(tmp_path, monkeypatch, policy):
    from fastapi.testclient import TestClient

    from deck_engine.studio import app as studio
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(model, "available", lambda: False)
    saved = dict(sources.POLICY)
    try:
        c = TestClient(studio.create_app())
        info = c.get("/api/info").json()
        assert [f["key"] for f in info["formats"]] == formats.ORDER and "packed" in info["densities"]
        assert all(p["colors"]["accent"].startswith("#") for p in info["packs"])
        # models are chosen per role and stored; no key ever is
        s = c.put("/api/settings", json={"understand": {"model": "grain", "effort": "max"}, "write": {"model": "not a model", "effort": "?"}}).json()
        assert s["roles"]["understand"] == {"model": "grain", "effort": "max"} and s["roles"]["write"] == model.DEFAULTS["write"]
        assert "key" not in (tmp_path / "settings.json").read_text().lower()
        pid = c.post("/api/projects").json()["id"]
        r = c.post(f"/api/projects/{pid}/data", json={"filename": "payslips.xlsx", "b64": base64.b64encode(workbook()).decode()})
        added = r.json()["added"]
        assert [d["role"] for d in added] == ["raw", "raw", "raw", "data"] and added[3]["extracted"]["method"] == "auto"
        # a reference picture
        from PIL import Image
        b = io.BytesIO()
        Image.new("RGB", (1600, 900), (20, 60, 160)).save(b, "PNG")
        ref = c.post(f"/api/projects/{pid}/refs?filename=look.png", content=b.getvalue()).json()
        assert c.get(f"/api/projects/{pid}/refs/{ref['id']}/1.png").status_code == 200
        assert c.post(f"/api/projects/{pid}/start", json={"prompt": "Pay", "format": "nope"}).status_code == 422
        j = _wait(c, c.post(f"/api/projects/{pid}/start", json={"prompt": "Explain the pay over three months (example data)"}).json()["job"])
        assert j["status"] == "done", j
        u = j["result"]["understanding"]
        assert len(u["questions"]) == 4
        p = c.get(f"/api/projects/{pid}")
        assert IC not in p.text and NAME not in p.text and p.json()["refs"][0]["name"] == "look.png"
        answers = {"q1": "Minimal", "q3": "Short (5-7 slides)", "_note": "Plain words.", "evil": "x"}
        j = _wait(c, c.post(f"/api/projects/{pid}/build", json={"answers": answers, "format": "minimal", "best_of": 0}).json()["job"])
        assert j["status"] == "done", j
        d = c.get(f"/api/decks/{j['result']['deck']}").json()
        assert d["leaks"] == [] and d["untraced"] == [] and d["style"]["pack"] == "editorial" and d["style"]["density"] == "airy"
        # one table and no model make a three-page deck: the content check says so, and the score cannot read as good
        assert any("slides; this deck has 3" in x["msg"] for x in d["deck_issues"]) and d["fails"] > 0 and d["score"] < 50
        assert IC not in json.dumps(d) and NAME not in json.dumps(d)
        p = c.get(f"/api/projects/{pid}").json()
        assert "evil" not in p["answers"] and p["answers"]["_note"] == "Plain words." and p["decks"][0]["slides"] == len(d["slides"])
        assert c.delete(f"/api/projects/{pid}/refs/{ref['id']}").json() == {"ok": True}
        assert c.get("/api/format-preview/nope/consult/0.png").status_code == 404
    finally:
        sources.POLICY.clear()
        sources.POLICY.update(saved)


def test_the_content_target_follows_the_format():
    """A minimal keynote is one number or one sentence per slide: its own guide. The scale run scored a clean one
    at 50 on content against the 8-a-slide target of a review (fictional data)."""
    from deck_engine.studio import content
    deck = {"slides": [
        {"layout": "cover", "title": "Branch visits, a year on (example data)"},
        {"layout": "statement", "title": "Visits are back above the year before the move.",
         "big": {"value": "412", "unit": "k", "label": "visits across four branches"}},
        {"layout": "auto", "title": "North doubled its events after the reading room opened",
         "blocks": [{"type": "chart", "chart": "column", "categories": ["Q1", "Q2", "Q3", "Q4"], "values": [18, 22, 31, 36]}]},
        {"layout": "statement", "title": "Digital loans grew fastest.", "big": {"value": "38", "unit": "%", "label": "of all loans"}},
        {"layout": "quote", "title": "We stayed open later, and people came after work.", "by": "Branch lead, North (fictional)"},
        {"layout": "closing", "title": "Keep the late hours", "items": [{"title": "Fund two late evenings a week at North and Central"}]}]}
    sets = [{"name": "usage", "rows": [{"branch": "North", "visits_k": 120}]}]
    mini = content.check(deck, {"format": "minimal"}, sets)
    assert mini["score"] >= 90 and not mini["slides"], mini
    assert mini["per"][1] == {"figures": 1, "facts": 1}           # the big number and the sentence that reads it
    review = content.check(deck, {"format": "review"}, sets)
    assert review["score"] < 60                                     # the same deck is thin for a management review


def test_a_pitch_slide_is_full_with_one_number_and_its_facts():
    """A pitch is one idea per slide (scale round 2: a clean pitch scored 75 on content). A big number with three
    side facts, or one six-point chart, fills a pitch slide; the same slides stay thin for a review (fictional)."""
    from deck_engine.studio import content
    statement = {"layout": "statement", "title": "MRR grew while burn fell", "big": {"value": "309", "unit": "k USD", "label": "MRR in November"},
                 "facts": [{"value": "276", "unit": "k USD", "label": "Burn, Nov"}, {"value": "115", "unit": "%", "label": "NRR"},
                           {"value": "630", "label": "Customers"}]}
    chart = {"layout": "auto", "title": "MRR rose from 182k to 309k",
             "blocks": [{"type": "chart", "chart": "column", "categories": list("ABCDEF"), "values": [182, 201, 224, 249, 277, 309]}]}
    deck = {"slides": [{"layout": "cover", "title": "Growing faster while spending less (example data)"}]
            + [dict(statement), dict(chart)] * 3
            + [{"layout": "closing", "title": "We are raising 6m USD", "items": [{"title": "Invest in the 6m USD seed extension for 24 months"}]}]}
    sets = [{"name": "kpis", "rows": [{"month": "Nov", "mrr_k_usd": 309}]}]
    pitch = content.check(deck, {"format": "pitch"}, sets)
    assert pitch["per"][1]["figures"] == 4, pitch["per"]               # the big number and its three side figures
    assert pitch["score"] >= 95 and not pitch["slides"], pitch
    assert content.check(deck, {"format": "review"}, sets)["score"] < pitch["score"]


def test_cards_count_their_figures_and_points():
    """Cards are the work-report building block; scale round 2 counted a slide of four full cards as empty
    (fictional data)."""
    from deck_engine.studio import content
    cards = {"type": "cards", "items": [
        {"icon": "clock", "title": "Recovery follows basics", "value": "84", "unit": "min", "label": "MTTR, week 40",
         "text": "MTTR fell alongside runbook coverage and auto-rollback.", "points": ["Runbooks 12 Oct", "Rollback 4 Nov"]},
        {"icon": "alert", "title": "Scope sets the date", "value": "1 of 4", "label": "milestones late",
         "text": "The one open miss is the paging redesign; smaller scope is how we recover it.",
         "chart": {"chart": "column", "categories": ["W40", "W41", "W42"], "values": [6, 5, 4]}}]}
    figs, facts = content.block_info(cards)
    assert figs == 1 + 2 + 1 + 3 and facts == 2, (figs, facts)     # values, dated points, mini chart; two bodies
    bands = {"type": "cards", "rows": [{"label": "Now", "items": cards["items"]}]}
    assert content.block_info(bands) == (figs, facts)
