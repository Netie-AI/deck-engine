"""Gates reviewer: shadow mode with a stubbed model, provider guard, human verdicts, agreement with
Cohen's kappa, per-check promotion (advisory only at >= 90% precision over >= 30 flags, never
blocking) and draft rule proposals from recurring comments. Fictional data."""
import json

import pytest

from deck_engine.studio import model
from gates import cli, gates_dir, read_jsonl
from gates import evaluate as E
from gates import reviewer as R
from test_gates_fixture import PROJECT, TODAY, build, store  # noqa: F401


@pytest.fixture
def stub(monkeypatch):
    """A model on the intranet provider that answers with a fixed verdict; records what it was sent."""
    sent = {}

    def ask(system, user, **kw):
        sent.update(system=system, user=user, kw=kw)
        return json.dumps(sent.get("reply", {"verdict": "fail", "findings": [
            {"check": "dtrb.power", "severity": "high", "evidence": "site_survey L2: no limit"}]})), {}

    monkeypatch.setattr(model, "available", lambda: True)
    monkeypatch.setattr(model, "ask", ask)
    monkeypatch.setattr(R, "provider_name", lambda: "ascend")
    return sent


def test_shadow_needs_a_model(store, monkeypatch):
    build(store)
    monkeypatch.setattr(model, "available", lambda: False)
    with pytest.raises(R.GateModelError, match="no model key"):
        R.shadow(PROJECT, "DTRB", today=TODAY)
    assert not (gates_dir() / "shadow.jsonl").exists()


def test_shadow_refuses_public_provider_for_company_content(store, stub, monkeypatch):
    build(store)
    monkeypatch.setattr(R, "provider_name", lambda: "deepseek")
    with pytest.raises(R.GateModelError, match="not cleared for company content"):
        R.shadow(PROJECT, "DTRB", today=TODAY)
    assert "user" not in stub          # nothing was sent
    monkeypatch.setenv("GATES_MODEL_PROVIDERS", "ascend,deepseek")
    assert R.shadow(PROJECT, "DTRB", today=TODAY)["verdict"] == "fail"


def test_shadow_stores_verdict_and_hides_it(store, stub, capsys):
    build(store)
    assert cli.main(["shadow", "--project", PROJECT, "--gate", "DTRB", "--today", TODAY.isoformat()]) == 0
    out = capsys.readouterr().out
    assert "stored" in out and "hidden" in out and "fail" not in out
    recs = read_jsonl(gates_dir() / "shadow.jsonl")
    assert len(recs) == 1 and recs[0]["verdict"] == "fail" and recs[0]["findings"][0]["check"] == "dtrb.power"
    assert recs[0]["precheck"]["pass"] > 0 and recs[0]["provider"] == "ascend"
    # the prompt pack names the gate's checks and the user message carries the pre-check and numbered lines
    assert "DTRB" in stub["system"] and "dtrb.power" in stub["system"] and "SHADOW" in stub["system"]
    assert '"check": "dtrb.qty.match"' in stub["user"] and "L2: 机房供电上限" in stub["user"]
    assert stub["kw"]["schema"]["properties"]["verdict"]["enum"] == ["pass", "fail", "needs_info"]


def test_shadow_rejects_a_bad_verdict(store, stub):
    build(store)
    stub["reply"] = {"verdict": "maybe", "findings": []}
    with pytest.raises(R.GateModelError, match="verdict must be"):
        R.shadow(PROJECT, "DTRB", today=TODAY)
    assert not (gates_dir() / "shadow.jsonl").exists()


def test_shadow_does_not_change_the_rule_result(store, stub):
    build(store)
    before = E.evaluate(PROJECT, "DTRB", today=TODAY)["status"]
    R.shadow(PROJECT, "DTRB", today=TODAY)       # the model says fail
    assert E.evaluate(PROJECT, "DTRB", today=TODAY)["status"] == before == "pass"


def test_human_verdicts_and_small_n_refuses_accuracy(store, stub, capsys):
    build(store)
    R.shadow(PROJECT, "DTRB", today=TODAY)
    assert cli.main(["human", "--project", PROJECT, "--gate", "DTRB", "--verdict", "conditional",
                     "--comment", "补充功耗计算", "--checks", "dtrb.power"]) == 0
    a = R.agreement()
    assert a["n"] == 1 and a["enough"] is False and a["agreement"] is None and a["kappa"] is None
    assert "not enough cases" in a["message"]
    cli.main(["agreement"])
    out = capsys.readouterr().out
    assert "not enough cases" in out and "%" not in out.split("not enough cases")[0]
    with pytest.raises(ValueError):
        R.human(PROJECT, "DTRB", "pass", checks=["no.such.check"])
    with pytest.raises(SystemExit):
        cli.main(["human", "--project", PROJECT, "--gate", "DTRB", "--verdict", "maybe"])


def test_kappa_textbook_value():
    # 2x2: yes/yes 20, yes/no 5, no/yes 10, no/no 15 -> po 0.70, pe 0.50, kappa 0.40
    a = ["y"] * 25 + ["n"] * 25
    b = ["y"] * 20 + ["n"] * 5 + ["y"] * 10 + ["n"] * 15
    assert R.kappa(a, b) == pytest.approx(0.4)
    assert R.kappa(["p"] * 5, ["p"] * 5) == 1.0


def _case(i, human_verdict, model_verdict, flags=(), human_checks=None, gate="DTRB"):
    t = f"2026-11-{1 + i % 28:02d}T{i % 24:02d}:00:00+00:00"
    s = {"id": f"s{i}", "time": t, "project": f"P{i}", "gate": gate, "verdict": model_verdict,
         "findings": [{"check": c, "severity": "high", "evidence": "x"} for c in flags]}
    h = {"id": f"h{i}", "time": t.replace(":00:00+", ":30:00+"), "project": f"P{i}", "gate": gate, "verdict": human_verdict,
         "comment": ""}
    if human_checks is not None:
        h["checks"] = list(human_checks)
    return s, h


def _write(cases):
    d = gates_dir()
    with (d / "shadow.jsonl").open("a", encoding="utf-8") as fs, (d / "human.jsonl").open("a", encoding="utf-8") as fh:
        for s, h in cases:
            fs.write(json.dumps(s) + "\n")
            fh.write(json.dumps(h) + "\n")


def test_agreement_and_per_check_promotion(store):
    cases = []
    # 30 cases where the model flags dtrb.power; the human names it as failing in 28 (93% precision)
    for i in range(30):
        cases.append(_case(i, "fail", "fail", flags=("dtrb.power", "dtrb.spares") if i < 25 else ("dtrb.power",),
                           human_checks=["dtrb.power"] if i < 28 else []))
    # 10 clean passes
    for i in range(30, 40):
        cases.append(_case(i, "pass", "pass", human_checks=[]))
    _write(cases)
    a = R.agreement()
    assert a["n"] == 40 and a["enough"]
    assert a["agreement"] == 1.0 and a["kappa"] == 1.0
    checks = {c["check"]: c for c in a["checks"]}
    power, spares = checks["dtrb.power"], checks["dtrb.spares"]
    assert power["flagged"] == 30 and power["precision"] == pytest.approx(28 / 30, abs=1e-3)
    assert power["status"] == "advisory" and power["can_block"] is False and power["kappa"] is not None
    assert spares["flagged"] == 25 and spares["precision"] is None and spares["status"] == "shadow"
    assert "not enough cases" in spares["message"]
    assert all(c["can_block"] is False for c in a["checks"])
    assert "never block" in a["rule"]


def test_low_precision_stays_shadow(store):
    cases = [_case(i, "fail" if i < 25 else "pass", "fail", flags=("dtrb.alarm",), human_checks=None) for i in range(32)]
    _write(cases)
    c = {x["check"]: x for x in R.agreement()["checks"]}["dtrb.alarm"]
    # no per-check list: the gate verdict is the truth; 25 of 32 flags were on failed reviews (78%)
    assert c["flagged"] == 32 and c["precision"] == pytest.approx(25 / 32, abs=1e-3) and c["status"] == "shadow"


def test_recurring_comments_become_draft_proposals(store, capsys):
    build(store)
    R.human(PROJECT, "DTRB", "fail", "缺少功耗计算。RACI 没有分包商")
    R.human("DEMO-002", "DTRB", "conditional", "缺少 功耗计算！")
    assert R.proposals() == []
    R.human("DEMO-003", "DR1", "fail", "缺少功耗计算; other note 12")
    ps = R.proposals()
    assert len(ps) == 1
    p = ps[0]
    assert p["gate"] == "DTRB" and p["count"] == 3 and p["confirmed"] is False and p["kind"] == "human_confirmed"
    assert "3 times" in p["source"] and "3 projects" in p["source"]
    saved = json.loads((gates_dir() / "proposals.json").read_text(encoding="utf-8"))
    assert saved["proposals"][0]["id"] == p["id"] and "DRAFT" in saved["note"]
    cli.main(["proposals"])
    assert p["id"] in capsys.readouterr().out


def test_normalize_folds_spacing_digits_and_width():
    assert R.normalize("Power  budget 15kW") == R.normalize("power budget 20 kW") == "powerbudget#kw"
    assert R.normalize("（功耗）") == R.normalize("功耗")
