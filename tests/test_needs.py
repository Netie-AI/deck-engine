"""Use-case needs (studio/needs.py): classify, check, generate anyway, API, CLI, battle record.
Fake model throughout, no network. Every company, customer and figure here is fictional."""
import base64
import json
import re
import time

import pytest

from deck_engine.studio import battle_deck, build, model, needs, provider

ZH = {
    "dtrb": "帮我做一份DTRB交付技术评审材料",
    "report": "写一份本周周报",
    "performance_review": "准备转正答辩的PPT",
    "solution_proposal": "给客户写一份技术方案建议书",
    "site_survey": "做一份机房工勘报告",
    "training_summary": "写一份培训总结，参加了为期一周的训练营",
    "minutes": "整理今天会议的会议纪要",
    "delivery_acceptance": "做交付验收报告",
}
EN = {
    "dtrb": "Prepare the DTRB deck for the Fabrikam cluster",
    "report": "Write my weekly report",
    "performance_review": "Build my probation review deck",
    "solution_proposal": "Draft a solution proposal for the customer",
    "site_survey": "Write a site survey report for the new data hall",
    "training_summary": "Write a training summary for the course I finished",
    "minutes": "Turn this into meeting minutes",
    "delivery_acceptance": "Prepare the delivery acceptance report",
}

LONG_DTRB = ("The Fabrikam (fictional) DTRB covers a 256-accelerator training cluster in two rooms. Scope: we deliver servers, "
             "network and racks; we do not deliver the operating system, storage or the customer monitoring portal. "
             "Solution: eight racks, a two-tier network and a shared file system, described in the design note.")


class Counting:
    """A fake model that records every call and answers a classification when asked."""
    def __init__(self, answer=None):
        self.calls, self.answer = [], answer or {"id": "minutes", "confidence": 0.9, "reason": "fictional"}

    def __call__(self, system, prompt, **kw):
        self.calls.append(system[:30])
        if system == needs.MODEL_SYSTEM:
            return json.dumps(self.answer), {"model": "fake"}
        return json.dumps({"kind": "deck", "meta": {"title": "Fictional", "lang": "en"}, "style": {"pack": "consult"},
                           "slides": [{"layout": "cover", "title": "Fictional deck"},
                                      {"layout": "auto", "title": "Summary of the fictional brief",
                                       "blocks": [{"type": "bullets", "items": ["One fictional point", "Another fictional point"]}]},
                                      {"layout": "closing", "title": "Decision: approve the fictional plan"}]}), {"model": "fake"}


@pytest.fixture
def fake(monkeypatch):
    f = Counting()
    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", f)
    monkeypatch.setattr(provider, "destination", lambda: "custom")
    return f


# ---------------------------------------------------------------- the library

def test_library_is_complete_and_generic():
    ids = [u["id"] for u in needs.usecases()]
    assert ids == list(ZH) == list(EN)
    raw = (needs.HERE / "usecases.json").read_text("utf-8").lower()
    assert "huawei" not in raw and "jpmorgan" not in raw          # law 2: no company names
    packs = {p.stem for p in (needs.HERE.parent / "packs").glob("*.json")}
    hows = needs.library()["hows"]
    for u in needs.usecases():
        assert len(u["sections"]) >= 3 and u["pictures"] is not None
        assert set(u["packs"]) <= packs, u["id"]
        for s in u["sections"] + u["optional"]:
            assert {"zh", "en"} <= set(s["title"]) and {"zh", "en"} <= set(s["show"]) and {"zh", "en"} <= set(s["ask"])
            assert not s.get("gen") or s["gen"] in hows
            re.compile(s["detect"])
            if s["detect"] != "__never__":
                assert s["ask"]["zh"] and s["ask"]["en"], f"{u['id']}.{s['id']} has no question"
        for p in u["pictures"]:
            assert p["source"] in ("user", "engine") and (p["source"] == "engine" or p["ask"]["en"])


# ---------------------------------------------------------------- classify

@pytest.mark.parametrize("uid", list(ZH))
def test_each_use_case_classifies_from_zh_and_en_without_a_model(uid, monkeypatch):
    monkeypatch.setattr(model, "ask", lambda *a, **k: pytest.fail("rules are sure: the model must not be asked"))
    monkeypatch.setattr(model, "available", lambda: True)
    for brief in (ZH[uid], EN[uid]):
        got = needs.classify(brief)
        assert got["id"] == uid and got["source"] == "rules" and got["sure"], (brief, got)


def test_a_file_name_can_decide_and_a_plain_brief_is_no_use_case(monkeypatch):
    monkeypatch.setattr(model, "ask", lambda *a, **k: pytest.fail("no signal: no model call"))
    monkeypatch.setattr(model, "available", lambda: True)
    assert needs.classify("Please turn this into a deck", ["weekly report w12.docx"])["id"] == "report"
    plain = needs.classify("Q3 revenue by region for the Northwind (fictional) board")
    assert plain["id"] is None and plain["source"] == "none" and not plain["sure"]


def test_the_model_decides_only_when_the_rules_are_unsure(fake):
    # one weak word: rules are unsure, the model answers
    got = needs.classify("There was a meeting about the plan")
    assert got["source"] == "model" and got["id"] == "minutes" and fake.calls == [needs.MODEL_SYSTEM[:30]]
    # no model: the same brief stays unsure, nothing breaks
    fake.calls.clear()
    assert needs.classify("There was a meeting about the plan", use_model=False)["source"] == "rules"
    assert fake.calls == []
    # a model that answers nonsense is ignored
    bad = Counting({"id": "made-up", "confidence": 1})
    model.ask = bad
    assert needs.classify("There was a meeting about the plan")["source"] == "rules"


# ---------------------------------------------------------------- check: a thin DTRB

def sec(res, sid):
    return next(m for m in res["missing"] if m["section"] == sid)


def test_a_dtrb_without_risks_or_schedule_asks_for_them_in_the_users_language():
    en = needs.check("dtrb", EN["dtrb"] + ". " + LONG_DTRB)
    assert not en["ready"] and en["lang"] == "en"
    risks, sched = sec(en, "risks"), sec(en, "schedule")
    assert not risks["can_generate"] and not sched["can_generate"]
    assert "risk list" in risks["ask"].lower() and "owner" in risks["ask"] and risks["ask"].endswith("close date")
    assert "delivery plan" in sched["ask"].lower() and "dates" in sched["ask"]
    assert risks["ask"] in en["questions"] and sched["ask"] in en["questions"]
    zh = needs.check("dtrb", ZH["dtrb"])
    assert zh["lang"] == "zh" and "风险清单" in sec(zh, "risks")["ask"] and "到货" in sec(zh, "schedule")["ask"]
    assert {h["section"] for h in en["have"]} >= {"scope"}        # what the brief did say is credited
    assert en["blocking"] == len([m for m in en["missing"] if not m["can_generate"]]) > 0


def test_tables_and_files_fill_the_gaps_and_a_missing_column_is_named():
    risks_no_owner = {"name": "risks", "columns": [{"key": "risk"}, {"key": "impact"}], "rows": [{"risk": "a"}]}
    r = needs.check("dtrb", LONG_DTRB, sets=[risks_no_owner])
    m = sec(r, "risks")
    assert m["partial"] and "owner" in m["ask"] and "close date" in m["ask"] and not m["can_generate"]
    full = {"name": "risks", "columns": [{"key": "risk"}, {"key": "owner"}, {"key": "close_date"}], "rows": [{"risk": "a"}]}
    plan = {"name": "plan", "columns": [{"key": "milestone"}, {"key": "date"}], "rows": [{"milestone": "x"}]}
    boq = {"name": "boq", "columns": [{"key": "model"}, {"key": "qty"}], "rows": [{"model": "x"}]}
    r2 = needs.check("dtrb", LONG_DTRB, sets=[full, plan, boq])
    assert {h["section"] for h in r2["have"]} >= {"risks", "schedule", "boq", "scope"}
    assert all(m["section"] not in ("risks", "schedule", "boq") for m in r2["missing"])
    # an empty table does not count
    assert any(m["section"] == "risks" for m in needs.check("dtrb", LONG_DTRB, sets=[{**full, "rows": []}])["missing"])


def test_an_answer_counts_as_given():
    r = needs.check("dtrb", LONG_DTRB, answers={"risks": "R1 power margin, owner Ana, close 30 Jan"})
    assert all(m["section"] != "risks" for m in r["missing"])
    assert next(h for h in r["have"] if h["section"] == "risks")["via"] == "answer"


def test_a_bare_list_of_topic_words_is_not_content():
    r = needs.check("dtrb", "DTRB: scope, risks, schedule, solution")
    assert {"scope", "risks", "schedule", "solution"} <= {m["section"] for m in r["missing"]}


def test_what_the_engine_can_write_does_not_block_and_no_writer_means_the_user_must():
    r = needs.check("dtrb", LONG_DTRB)
    sol = [m for m in r["missing"] if m["section"] == "solution"]
    assert not sol or sol[0]["can_generate"] is True               # described in the brief: a diagram can be drawn from it
    r = needs.check("solution_proposal", EN["solution_proposal"] + ". The customer runs a fictional mill and needs a plan for its line data.")
    gen = {m["section"]: m for m in r["missing"] if m["can_generate"]}
    assert "solution" in gen and gen["solution"]["how"].startswith("draw a diagram")
    assert "benefit" in gen and "web research" in gen["benefit"]["how"]
    nowriter = needs.check("solution_proposal", EN["solution_proposal"], writer=False)
    assert all(not m["can_generate"] for m in nowriter["missing"])
    # nothing to draw from: a diagram cannot be made from an empty brief
    empty = needs.check("solution_proposal", "proposal", writer=True)
    assert not sec(empty, "solution")["can_generate"]


def test_no_use_case_means_nothing_to_check():
    r = needs.check(None, "Q3 revenue by region")
    assert r["ready"] and r["missing"] == [] and r["usecase"] is None


# ---------------------------------------------------------------- check: photos

def test_a_site_survey_without_photos_asks_for_each_and_never_draws_them():
    r = needs.check("site_survey", ZH["site_survey"])
    pics = {m["section"]: m for m in r["missing"] if m["kind"] == "picture"}
    assert set(pics) == {"photo_rack", "photo_power", "photo_cooling", "photo_cable"}
    for m in pics.values():
        assert m["can_generate"] is False and "photos" in m["evidence"] and m["ask"].startswith("请提供")
        assert "不画" in m["how"]
    assert [d["id"] for d in r["drawn"]] == ["route_schematic"]   # a schematic the engine may draw, a photo never
    assert not r["ready"]
    en = needs.check("site_survey", EN["site_survey"])
    assert sec(en, "photo_cooling")["ask"].startswith("Please send photos of the cooling")


def test_photos_in_the_files_satisfy_pictures_by_name_then_by_count():
    named = [f"{n}.jpg" for n in ("rack_room_1", "power_room", "cooling_unit", "cable_tray")]
    r = needs.check("site_survey", EN["site_survey"], files=named)
    assert [m for m in r["missing"] if m["kind"] == "picture"] == []
    one = needs.check("site_survey", EN["site_survey"], files=["IMG_0001.jpg"])
    assert len([m for m in one["missing"] if m["kind"] == "picture"]) == 3
    four = needs.check("site_survey", EN["site_survey"], files=[f"IMG_{i}.heic" for i in range(4)])
    assert [m for m in four["missing"] if m["kind"] == "picture"] == []


def test_a_signed_form_must_come_from_the_user():
    r = needs.check("delivery_acceptance", EN["delivery_acceptance"])
    assert not sec(r, "signed")["can_generate"] and "never makes a signature" in sec(r, "signed")["how"]
    assert all(m["section"] != "signed" for m in needs.check("delivery_acceptance", "x", files=["signed_form.pdf"])["missing"])


# ---------------------------------------------------------------- generate anyway

def test_the_gaps_become_one_checklist_slide_with_a_row_per_gap():
    r = needs.check("dtrb", LONG_DTRB)
    gaps = [m for m in r["missing"] if not m["can_generate"]]
    spec = {"kind": "deck", "meta": {"title": "t"}, "slides": [{"layout": "cover", "title": "A"}, {"layout": "closing", "title": "Ask"}]}
    out, added = needs.ensure_checklist(spec, r)
    assert len(gaps) >= 2 and added == [m["section"] for m in gaps]
    assert out["slides"][-1]["layout"] == "closing"               # the ask stays last
    new = out["slides"][1:-1]
    assert len(new) == 1 and new[0]["title"] == "Information still needed"          # one slide, not one per gap
    tbl = new[0]["blocks"][0]
    assert tbl["type"] == "table" and [c["key"] for c in tbl["columns"]] == ["item", "why", "who", "status"]
    assert len(tbl["rows"]) == len(gaps)
    risks = next(x for x in tbl["rows"] if x["item"].startswith("Risk list"))
    assert risks["who"] == "Project manager" and risks["why"] == sec(r, "risks")["why"] and risks["status"] == "Not provided"
    assert not re.search(r"TBD|待补充|\d", json.dumps(new))        # no marker, no figure from nowhere
    again, more = needs.ensure_checklist(out, r)                    # idempotent
    assert more == [] and again == out
    zh, _ = needs.ensure_checklist(spec, needs.check("dtrb", ZH["dtrb"]))
    z = zh["slides"][1]
    assert z["title"] == "生成前还缺的信息" and any(x["who"] == "项目经理" for x in z["blocks"][0]["rows"])


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_every_gap_of_every_use_case_has_a_why_and_a_who(lang):
    for u in needs.usecases():
        r = needs.check(u["id"], "x", writer=False, lang=lang)
        rows = needs.needs_missing(r)
        assert rows and all(x["item"] and x["why"] and x["who"] for x in rows), (u["id"], rows)


def test_a_partly_given_table_says_which_columns_are_lacking():
    sets = [{"name": "risks", "label": "Risk register", "columns": [{"key": "risk", "label": "Risk"}], "rows": [{"risk": "x"}]}]
    r = needs.check("dtrb", LONG_DTRB, sets=sets)
    row = next(x for x in needs.needs_missing(r) if x["section"] == "risks")
    assert row["status"] == "Partly provided" and "owner" in row["item"]


def test_the_deck_stops_with_questions_then_generate_anyway_writes_one_checklist(fake):
    opts = {"brief": EN["dtrb"] + ". " + LONG_DTRB, "lang": "en", "pack": "consult", "density": "standard"}
    res = build.design(dict(opts), [], None)
    assert res["blocked"] and res["spec"] is None and res["needs"]["questions"]
    assert fake.calls == [], "no deck call before the user has answered or said generate anyway"
    done = build.design({**opts, "generate_anyway": True}, [], None)
    assert not done.get("blocked")
    titles = [s.get("title", "") for s in done["spec"]["slides"]]
    assert titles.count("Information still needed") == 1 and not any("TBD" in t for t in titles)
    rep = done["report"]
    rules = [i["rule"] for s in rep["slides"] for i in s.get("issues") or []]
    assert "placeholder" not in rules                                # no placeholder fail per page
    assert rep["needs_missing"] and {m["section"] for m in rep["needs_missing"]} >= {"risks", "schedule"}
    warn = [x for x in rep["deck_issues"] if x["rule"] == "needs_missing"]
    assert len(warn) == 1 and warn[0]["severity"] == "warn" and str(len(rep["needs_missing"])) in warn[0]["msg"]
    text = json.dumps(done["spec"], ensure_ascii=False)
    for invented in ("R1", "Ana", "30 Jan"):
        assert invented not in text
    assert any("checklist" in n for n in done["notes"])


def test_a_leftover_marker_on_a_normal_slide_still_fails_placeholder(fake, monkeypatch):
    bad = {"kind": "deck", "meta": {"title": "Fictional", "lang": "en"}, "style": {"pack": "consult"},
           "slides": [{"layout": "cover", "title": "Fictional deck"},
                      {"layout": "auto", "title": "Summary of the fictional brief",
                       "blocks": [{"type": "bullets", "items": ["TBD: write this", "待补充: 风险"]}]},
                      {"layout": "closing", "title": "Decision: approve the fictional plan"}]}
    res = build.problems(bad, {"brief": "x", "lang": "en", "pack": "consult"}, [])
    assert res["stage"] == "checked"
    marks = [i for s in res["report"]["slides"] for i in s.get("issues") or [] if i["rule"] == "placeholder"]
    assert marks and all(i["severity"] == "fail" for i in marks)


def test_the_prompt_tells_the_model_not_to_fill_gaps_and_lists_the_sections(fake, monkeypatch):
    seen = []
    base = fake

    def spy(system, prompt, **kw):
        seen.append(prompt)
        return base(system, prompt, **kw)
    monkeypatch.setattr(model, "ask", spy)
    build.design({"brief": EN["dtrb"] + ". " + LONG_DTRB, "lang": "en", "generate_anyway": True, "pack": "consult"}, [], None)
    p = next(x for x in seen if "## Use case" in x)
    assert "do NOT write them, do not invent facts" in p and "one checklist slide" in p and "Risk list with owner and close date" in p
    assert "Scope and what is NOT delivered" in p


def test_answers_unblock_and_reach_the_prompt(fake):
    opts = {"brief": EN["dtrb"] + ". " + LONG_DTRB, "lang": "en", "pack": "consult"}
    res = build.design({**opts, "needs_answers": {k: "A fictional answer given by the user with enough words to count."
                                                 for k in ("boq", "site", "power", "schedule", "raci", "risks", "acceptance")}}, [], None)
    assert not res.get("blocked")
    assert all(s.get("title") != "Information still needed" for s in res["spec"]["slides"])


def test_a_plain_deck_is_not_gated(fake):
    res = build.design({"brief": "Q3 revenue by region for Northwind (fictional)", "lang": "en", "pack": "consult"}, [], None)
    assert not res.get("blocked") and res["needs"] is None and fake.calls and all(c != needs.MODEL_SYSTEM[:30] for c in fake.calls)


# ---------------------------------------------------------------- API and CLI

@pytest.fixture
def client(tmp_path, monkeypatch, policy):
    from fastapi.testclient import TestClient

    from deck_engine.studio import app as studio
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    monkeypatch.setattr(model, "available", lambda: False)
    return TestClient(studio.create_app())


def test_api_needs_returns_the_questions(client):
    r = client.post("/api/needs", json={"brief": EN["site_survey"], "files": [{"name": "IMG_1.jpg"}]}).json()
    assert r["classified"]["id"] == "site_survey" and not r["needs"]["ready"]
    asks = {m["section"]: m["ask"] for m in r["needs"]["missing"]}
    assert {k for k in asks if k.startswith("photo_")} == {"photo_power", "photo_cooling", "photo_cable"}   # one photo came in
    assert r["placeholders"] and all(p["text"].startswith("TBD: ") for p in r["placeholders"])
    again = client.post("/api/needs", json={"brief": EN["site_survey"], "usecase": "site_survey",
                                            "answers": {"basic": "Fictional hall A, surveyed on 3 March by two engineers."}}).json()
    assert "basic" not in {m["section"] for m in again["needs"]["missing"]}
    assert client.post("/api/needs", json={"usecase": "nope"}).status_code == 422
    plain = client.post("/api/needs", json={"brief": "Quarterly revenue by region"}).json()
    assert plain["needs"]["usecase"] is None and plain["needs"]["ready"]
    assert {u["id"] for u in client.get("/api/needs/usecases").json()} == set(ZH)


def test_api_design_job_returns_needs_then_builds_anyway(client):
    pid = client.post("/api/projects").json()["id"]
    csv = b"milestone,date,weeks\nArrival,2027-02-01,2\nInstall,2027-03-01,4\nAcceptance,2027-04-01,2\n"
    client.post(f"/api/projects/{pid}/data", json={"filename": "plan.csv", "b64": base64.b64encode(csv).decode()})
    client.put(f"/api/projects/{pid}/brief", json={"brief": EN["dtrb"] + ". " + LONG_DTRB, "source": "Fictional"})
    def wait(job):
        for _ in range(240):
            j = client.get(f"/api/jobs/{job}").json()
            if j["status"] != "running":
                return j
            time.sleep(0.5)
        raise AssertionError("job did not finish")
    j = wait(client.post(f"/api/projects/{pid}/design", json={"best_of": 0}).json()["job"])
    assert j["status"] == "done" and j["result"]["deck"] is None and j["result"]["needs"]["usecase"] == "dtrb"
    assert client.get(f"/api/projects/{pid}").json()["decks"] == []
    j = wait(client.post(f"/api/projects/{pid}/design", json={"best_of": 0, "generate_anyway": True}).json()["job"])
    assert j["status"] == "done" and j["result"]["deck"], j


def test_cli_check_prints_gaps_and_exits_2(capsys, tmp_path):
    f = tmp_path / "notes.txt"
    f.write_text("Fictional site notes. " * 5, "utf-8")
    code = needs.main(["check", "--brief", EN["site_survey"], "--files", str(f), "IMG_1.jpg", "--no-model"])
    out = capsys.readouterr().out
    assert code == 2 and "MISSING" in out and "Please send photos of the" in out and "not ready" in out
    code = needs.main(["check", "--brief", ZH["minutes"], "--no-model", "--json", "--anyway"])
    data = json.loads(capsys.readouterr().out)
    assert code == 2 and data["usecase"] == "minutes" and data["placeholders"]
    assert needs.main(["classify", "--brief", EN["report"], "--no-model"]) == 0


# ---------------------------------------------------------------- battle

def test_battle_records_the_needs_per_case(fake, tmp_path):
    res = battle_deck.run(1, 3, tmp_path, only=["dtrb-thin"], log=lambda *a: None)
    n = res[0]["needs"]
    assert n["usecase"] == "dtrb" and n["blocking"] > 0 and n["ready"] is False
    assert any("risk list" in q.lower() for q in n["asked"])
    assert res[0]["needs_missing"] and any(x.startswith("Risk list") for x in res[0]["needs_missing"])
    md = (tmp_path / "battle.md").read_text()
    assert "| Needs |" in md and "dtrb: " in md and "Use-case check" in md
    plain = battle_deck.run(1, 3, tmp_path / "b", only=["q3-review"], log=lambda *a: None)
    assert "needs" not in plain[0]
