"""Gates boss summary: where each project is stuck, missing items, oldest blocker age; Markdown,
deck spec and doc spec that validate, numbers only from evaluation results, model rewording that
cannot change a number. Fictional data."""
import json
import re

import pytest

from deck_engine import schema
from deck_engine.studio import model
from gates import append_jsonl, boss as B, cli, gates_dir
from gates import evaluate as E
from gates import reviewer as R
from test_gates_fixture import PROJECT, TODAY, build, store  # noqa: F401


def two_projects(store):
    build(store)                                   # complete
    build(store, "DEMO-002", skip=("site_survey", "design"), confirm=False)


def test_summary_rows(store):
    two_projects(store)
    s = B.summary(today=TODAY)
    assert s["projects"] == 2
    rows = {r["project"]: r for r in s["rows"]}
    done, stuck = rows[PROJECT], rows["DEMO-002"]
    assert done["gate"] is None and done["status"] == "pass"            # every sequence gate passes by rule
    assert stuck["gate"] == "DTRB" and stuck["basis"] == "rules"
    assert {m["artifact"] for m in stuck["missing"] if m["kind"] == "artifact"} == {"site_survey", "design"}
    assert stuck["blocker"]["days"] == 0 and stuck["blocker"]["since"] == TODAY.isoformat()
    # the counts are exactly the evaluation's counts
    assert stuck["counts"] == E.evaluate("DEMO-002", "DTRB", today=TODAY)["counts"]
    assert s["totals"]["fail"] == sum(r["counts"]["fail"] for r in s["rows"])
    assert s["missing"] == sum(len(r["missing"]) for r in s["rows"])


def test_human_verdict_moves_the_gate(store):
    two_projects(store)
    for g in ("ATI", "ATB", "DTRB"):
        R.human("DEMO-002", g, "conditional" if g == "DTRB" else "pass", "ok")
    row = {r["project"]: r for r in B.summary(today=TODAY)["rows"]}["DEMO-002"]
    assert row["gate"] == "DR1" and row["basis"] == "human"
    assert any(m["artifact"] == "site_survey" for m in row["missing"])


def test_oldest_blocker_is_aged_from_history(store):
    two_projects(store)
    for d in ("2026-11-20", "2026-11-27"):
        append_jsonl(gates_dir() / "results.jsonl", {"time": d + "T01:00:00+00:00", "today": d, "project": "DEMO-002",
                                                     "gate": "DTRB", "status": "fail",
                                                     "checks": {"dtrb.survey.present": "fail", "dtrb.pack.present": "pass"}})
    row = {r["project"]: r for r in B.summary(today=TODAY)["rows"]}["DEMO-002"]
    assert row["blocker"]["check"] == "dtrb.survey.present" and row["blocker"]["days"] == 17
    # a pass in between resets the age
    append_jsonl(gates_dir() / "results.jsonl", {"time": "2026-11-30T01:00:00+00:00", "today": "2026-11-30", "project": "DEMO-002",
                                                 "gate": "DTRB", "status": "pass", "checks": {"dtrb.survey.present": "pass"}})
    append_jsonl(gates_dir() / "results.jsonl", {"time": "2026-12-03T01:00:00+00:00", "today": "2026-12-03", "project": "DEMO-002",
                                                 "gate": "DTRB", "status": "fail", "checks": {"dtrb.survey.present": "fail"}})
    row = {r["project"]: r for r in B.summary(today=TODAY, record=False)["rows"]}["DEMO-002"]
    assert row["blocker"]["days"] == 4


LAYOUT_KEYS = {"width", "decimals", "level", "color"}     # layout and colour, not figures


def _numbers(o) -> set[str]:
    out = set()
    if isinstance(o, dict):
        for k, v in o.items():
            if k not in LAYOUT_KEYS:
                out |= _numbers(v)
    elif isinstance(o, list):
        for v in o:
            out |= _numbers(v)
    elif isinstance(o, (int, float)) and not isinstance(o, bool):
        out.add(str(o))
    elif isinstance(o, str):
        out |= set(re.findall(r"\d+(?:\.\d+)?", o))
    return out


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_deck_and_doc_specs_validate_and_numbers_trace(store, lang):
    two_projects(store)
    s = B.summary(today=TODAY)
    deck, doc = B.deck_spec(s, lang), B.doc_spec(s, lang)
    assert schema.validate(deck) == [] and schema.validate(doc) == []
    assert B.validate_specs(deck, doc) == []
    dash = next(sl for sl in deck["slides"] if sl["layout"] == "dashboard")
    kp = {i["label"]: i["value"] for i in dash["blocks"][0]["items"]}
    t = B.L[lang]
    assert kp == {t["projects"]: "2", t["pass"]: str(s["totals"]["pass"]), t["fail"]: str(s["totals"]["fail"]),
                  t["unknown"]: str(s["totals"]["unknown"])}
    assert deck["slides"][-1]["layout"] == "closing"
    assert t["draft"] in deck["meta"]["label"] and doc["body"][0]["text"] == t["draft"]
    # every number in the specs is a number of the summary (counts, days, dates, ids, labels, templates)
    allowed = _numbers(s) | _numbers(B.L[lang]) | {"1", "01", "02"}
    assert _numbers(deck) <= allowed, _numbers(deck) - allowed
    assert _numbers(doc) <= allowed, _numbers(doc) - allowed


def test_empty_catalog_still_gives_valid_specs(store):
    s = B.summary(today=TODAY)
    assert s["rows"] == []
    assert B.validate_specs(B.deck_spec(s), B.doc_spec(s)) == []
    assert B.L["zh"]["no_projects"] in B.markdown(s)


def test_markdown_for_welink(store):
    two_projects(store)
    md = B.markdown(B.summary(today=TODAY))
    assert md.startswith("# 交付评审卡点周报") and "草稿" in md
    assert "| DEMO-002 | DTRB" in md and "工勘报告" in md and "模板" in md
    assert "\u2014" not in md and "\u2192" not in md


def test_cli_boss_writes_files(store, tmp_path, capsys):
    two_projects(store)
    deck, doc, md = tmp_path / "o" / "boss.json", tmp_path / "o" / "boss-doc.json", tmp_path / "o" / "boss.md"
    assert cli.main(["boss", "--deck", str(deck), "--doc", str(doc), "--md", str(md), "--today", TODAY.isoformat()]) == 0
    d = json.loads(deck.read_text(encoding="utf-8"))
    assert schema.validate(d) == [] and schema.validate(json.loads(doc.read_text(encoding="utf-8"))) == []
    assert "DEMO-002" in md.read_text(encoding="utf-8")
    assert len(E.history()) == 2 * 8          # each project, each gate, recorded once


def test_reword_keeps_numbers(store, monkeypatch):
    two_projects(store)
    s = B.summary(today=TODAY, record=False)
    deck = B.deck_spec(s, "en")
    monkeypatch.setattr(model, "available", lambda: False)
    same, note = B.reword(deck)
    assert same is deck and note["used"] is False
    slots = [(i, k) for i, sl in enumerate(deck["slides"]) for k in B.WORDING_KEYS if isinstance(sl.get(k), str) and sl[k].strip()]

    def ask(system, user, **kw):
        lines = json.loads(user)["lines"]
        out = []
        for j, ln in enumerate(lines):
            nums = re.findall(r"\d+", ln)
            if j == 0 and nums:
                out.append(ln.replace(nums[0], str(int(nums[0]) + 1)) + " (reworded)")   # a changed number: must be thrown away
            else:
                out.append(ln + " (reworded)")
        return json.dumps({"lines": out}), {}

    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", ask)
    monkeypatch.setattr(R, "provider_name", lambda: "deepseek")
    _, note = B.reword(deck)
    assert note["used"] is False and "not cleared" in note["reason"]
    monkeypatch.setattr(R, "provider_name", lambda: "ascend")
    new, note = B.reword(deck)
    assert note["used"] and note["kept"] == 1 and note["changed"] == len(slots) - 1
    assert new["slides"][0]["title"] == deck["slides"][0]["title"]
    assert new["slides"][0]["subtitle"].endswith("(reworded)")
    assert schema.validate(new) == []


def test_reword_cannot_swap_numbers_spell_new_ones_or_drop_the_draft_note(store, monkeypatch):
    """Adversarial rewording: the same digits in another order flip what they mean, a number written as a
    word is still a number, and the DRAFT / unknown note is part of the meaning. All are thrown away."""
    two_projects(store)
    s = B.summary(today=TODAY, record=False)
    deck = B.deck_spec(s, "en")
    deck["slides"][1]["title"] = "Rule pre-check: 3 checks fail, 7 unknown"

    def ask(system, user, **kw):
        out = []
        for ln in json.loads(user)["lines"]:
            if ln.startswith("Rule pre-check"):
                out.append("Rule pre-check: 7 checks fail, 3 unknown")             # same digits, swapped meaning
            elif ln.startswith("DRAFT"):
                out.append("Gate status is final.")                                  # the draft note dropped
            elif "projects" in ln:
                out.append(ln + ", three of them late")                              # a new number in words
            else:
                out.append(ln)
        return json.dumps({"lines": out}), {}

    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", ask)
    monkeypatch.setattr(R, "provider_name", lambda: "ascend")
    new, note = B.reword(deck)
    assert new["slides"][1]["title"] == "Rule pre-check: 3 checks fail, 7 unknown"
    drafts = [i for i, sl in enumerate(deck["slides"]) if sl.get("subtitle") == B.L["en"]["draft"]]
    assert drafts and all(new["slides"][i]["subtitle"] == B.L["en"]["draft"] for i in drafts)
    assert "three" not in new["slides"][0]["title"]
