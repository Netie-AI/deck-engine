"""Gates lane: ontology loader, rule pre-check (every kind fails, passes and is unknown where it
should be), and each gate failing once (break, see the failure, restore). Fictional data."""
import copy
import json
import re
from pathlib import Path

import pytest

from gates import catalog as C
from gates import cli
from gates import evaluate as E
from gates import ontology as O
from test_gates_fixture import PROJECT, TEXTS, TODAY, build, drop_artifact, store, write_record  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent


def ev(gate, project=PROJECT):
    return E.evaluate(project, gate, today=TODAY)


def by_id(res, cid):
    return next(c for c in res["checks"] if c["id"] == cid)


# ------------------------------------------------------------------ ontology

def test_shipped_ontology_loads_and_is_all_draft():
    onto = O.load()
    assert {g["id"] for g in onto["gates"]} >= {"ATI", "ATB", "DTRB", "DR1", "DR2", "PMO", "ISDP", "MAINT"}
    assert O.is_draft(onto)
    assert all(g["confirmed"] is False for g in onto["gates"])
    assert all(c["confirmed"] is False and c["source"] for g in onto["gates"] for c in g["checks"])
    kinds = {c["kind"] for g in onto["gates"] for c in g["checks"]}
    assert kinds == set(O.KINDS)


def test_artifact_keys_match_lanes_contract():
    text = (ROOT / "docs" / "LANES.md").read_text(encoding="utf-8")
    table = text.split("## Artifact keys")[1].split("## Catalog record")[0]
    keys = re.findall(r"^\| `([a-z_]+)` \|", table, re.M)
    assert tuple(keys) == O.ARTIFACTS


def test_validator_lists_every_problem(tmp_path):
    onto = copy.deepcopy(O.load())
    g = onto["gates"][0]
    g["checks"].append({"id": "x.bad", "kind": "nope", "params": {}, "source": "s", "confirmed": False})
    g["checks"].append({"id": "x.rx", "kind": "field_present", "params": {"artifact": "boq", "pattern": "("}, "source": "s", "confirmed": False})
    g["checks"].append({"id": "x.art", "kind": "artifact_present", "params": {"artifact": "nonsense"}, "source": "", "confirmed": "no"})
    g["checks"].append({"id": "x.num", "kind": "numbers_match", "params": {"a": {"artifact": "boq", "pattern": "\\d+"},
                        "b": {"artifact": "boq", "pattern": "(\\d+)"}}, "source": "s", "confirmed": False})
    g["checks"].append(dict(g["checks"][0]))   # duplicate id
    g["required_artifacts"].append("pizza")
    errs = O.validate(onto)
    joined = "\n".join(errs)
    for needle in ("'nope' not in", "bad regex", "unknown artifact 'nonsense'", "every check cites", "confirmed: true or false",
                   "capture group", "used twice", "unknown artifact 'pizza'"):
        assert needle in joined, needle
    bad = tmp_path / "bad_onto.json"
    bad.write_text(json.dumps(onto), encoding="utf-8")
    with pytest.raises(O.OntologyError) as e:
        O.load(bad)
    assert len(e.value.errors) == len(errs)


def test_unknown_gate_is_refused(store):
    with pytest.raises(KeyError):
        ev("NOPE")


# ------------------------------------------------------------------ catalog

def test_later_line_with_same_id_replaces_earlier(store):
    write_record(store, PROJECT, "boq", TEXTS["boq"], status="ask", ask="BOQ or PO pack?")
    assert by_id(ev("ATB"), "atb.boq.present")["status"] == "unknown"
    write_record(store, PROJECT, "boq", TEXTS["boq"], status="confirmed")     # same id: the confirmation
    assert len(C.records(PROJECT)) == 1
    assert by_id(ev("ATB"), "atb.boq.present")["status"] == "pass"


def test_text_outside_intake_folder_is_never_read(store):
    rec = write_record(store, PROJECT, "sow", None)
    (store / "secret.md").write_text("范围 everything", encoding="utf-8")
    rec["text"] = "secret.md"
    with (store / "intake" / "catalog.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    c = by_id(ev("ATI"), "ati.sow.scope")
    assert c["status"] == "unknown" and "could not be read" in c["reason"]


# ------------------------------------------------------------------ each check kind

def test_artifact_present_pass_fail_unknown(store):
    r = ev("ATB")
    assert by_id(r, "atb.sow.present")["status"] == "fail"
    assert any(m["artifact"] == "sow" and m["template"] for m in r["missing"])
    write_record(store, PROJECT, "sow", TEXTS["sow"], status="ask", ask="Is this an SOW or minutes?")
    c = by_id(ev("ATB"), "atb.sow.present")
    assert c["status"] == "unknown" and "Is this an SOW" in c["reason"]
    write_record(store, PROJECT, "sow", TEXTS["sow"], salt="v2")
    c = by_id(ev("ATB"), "atb.sow.present")
    assert c["status"] == "pass" and c["citations"][0]["catalog_id"] and c["citations"][0]["file"]


def test_artifact_fresh_fails_when_old_and_is_unknown_when_absent(store):
    assert by_id(ev("ATB"), "atb.boq.fresh")["status"] == "unknown"
    write_record(store, PROJECT, "boq", TEXTS["boq"], days_old=45)
    c = by_id(ev("ATB"), "atb.boq.fresh")
    assert c["status"] == "fail" and "45 days old" in c["reason"]
    write_record(store, PROJECT, "boq", TEXTS["boq"], days_old=3, salt="new")
    assert by_id(ev("ATB"), "atb.boq.fresh")["status"] == "pass"


def test_field_present_cites_line_and_fails_when_absent(store):
    write_record(store, PROJECT, "sow", "# SOW\nline two\n范围: 示例\n")
    c = by_id(ev("ATI"), "ati.sow.scope")
    assert c["status"] == "pass" and c["citations"][0]["line"] == 3 and "范围" in c["citations"][0]["text"]
    write_record(store, PROJECT, "sow", "# SOW without the word\n", salt="v2", days_old=1)
    r = ev("ATI")
    c = by_id(r, "ati.sow.scope")
    assert c["status"] == "fail" and any(m["kind"] == "field" for m in r["missing"])


def test_field_present_unknown_when_text_missing(store):
    write_record(store, PROJECT, "sow", None)    # catalog line, no text file
    assert by_id(ev("ATI"), "ati.sow.scope")["status"] == "unknown"


def test_numbers_match(store):
    build(store)
    assert by_id(ev("DTRB"), "dtrb.qty.match")["status"] == "pass"
    write_record(store, PROJECT, "dtrb_pack", TEXTS["dtrb_pack"].replace("设备总数: 8", "设备总数: 9"), salt="v2", days_old=1)
    c = by_id(ev("DTRB"), "dtrb.qty.match")
    assert c["status"] == "fail" and "8 vs" in c["reason"] and len(c["citations"]) == 2
    write_record(store, PROJECT, "dtrb_pack", TEXTS["dtrb_pack"].replace("设备总数: 8\n", ""), salt="v3", days_old=0)
    assert by_id(ev("DTRB"), "dtrb.qty.match")["status"] == "unknown"


def test_dates_ordered(store):
    build(store)
    assert by_id(ev("DR1"), "dr1.dates")["status"] == "pass"
    write_record(store, PROJECT, "delivery_plan", "分包\n到货: 2027年1月10日\n安装: 20/01/2027\n验收: 2027-01-15\n", salt="v2", days_old=1)
    c = by_id(ev("DR1"), "dr1.dates")
    assert c["status"] == "fail" and "acceptance 2027-01-15 is before installation 2027-01-20" in c["reason"]
    write_record(store, PROJECT, "delivery_plan", "到货: 2027-01-10\n安装: 待定\n验收: 2027-02-15\n", salt="v3", days_old=0)
    assert by_id(ev("DR1"), "dr1.dates")["status"] == "unknown"


def test_human_confirmed(store):
    build(store, confirm=False)
    c = by_id(ev("DTRB"), "dtrb.customer.criteria")
    assert c["status"] == "unknown"
    E.confirm(PROJECT, "customer agreed acceptance criteria", ok=False, note="customer wants more cases")
    assert by_id(ev("DTRB"), "dtrb.customer.criteria")["status"] == "fail"
    E.confirm(PROJECT, "Customer agreed acceptance criteria ", ok=True, by="example PM")
    assert by_id(ev("DTRB"), "dtrb.customer.criteria")["status"] == "pass"


def test_unknown_never_counts_as_pass(store):
    build(store, confirm=False)
    r = ev("DTRB")
    assert r["counts"]["unknown"] >= 1 and r["counts"]["fail"] == 0
    assert r["status"] == "unknown"


def test_broken_rule_is_unknown_not_pass(store, monkeypatch):
    build(store)
    monkeypatch.setitem(E.RUN, "field_present", lambda c, ctx: 1 / 0)
    r = ev("ATI")
    assert by_id(r, "ati.sow.scope")["status"] == "unknown" and r["status"] == "unknown"


# ------------------------------------------------------------------ every gate fails once

@pytest.mark.parametrize("gate", [g["id"] for g in O.load()["gates"]])
def test_each_gate_passes_breaks_and_restores(store, gate):
    onto = O.load()
    g = O.gate(onto, gate)
    build(store)
    ok = ev(gate)
    assert ok["status"] == "pass", [(c["id"], c["reason"]) for c in ok["checks"] if c["status"] != "pass"]
    assert ok["missing"] == [] and ok["draft"] and "DRAFT" in ok["note"]
    gone = g["required_artifacts"][0]
    drop_artifact(store, PROJECT, gone)                           # break
    bad = ev(gate)
    assert bad["status"] == "fail"
    assert any(m["kind"] == "artifact" and m["artifact"] == gone for m in bad["missing"])
    write_record(store, PROJECT, gone, TEXTS[gone])               # restore
    assert ev(gate)["status"] == "pass"


# ------------------------------------------------------------------ CLI and history

def test_cli_check_exit_codes_and_history(store, capsys):
    build(store)
    assert cli.main(["check", "--project", PROJECT, "--gate", "dtrb", "--today", TODAY.isoformat()]) == 0
    out = capsys.readouterr().out
    assert "DRAFT" in out and "PASS  dtrb.power" in out and "source:" in out
    drop_artifact(store, PROJECT, "site_survey")
    assert cli.main(["check", "--project", PROJECT, "--gate", "DTRB", "--today", TODAY.isoformat()]) == 1
    out = capsys.readouterr().out
    assert "FAIL  dtrb.survey.present" in out and "Missing:" in out and "工勘报告" in out
    hist = E.history(PROJECT, "DTRB")
    assert [h["status"] for h in hist] == ["pass", "fail"]
    assert cli.main(["check", "--project", PROJECT, "--gate", "NOPE"]) == 2
    assert cli.main(["validate"]) == 0


def test_cli_json_output(store, capsys):
    build(store)
    cli.main(["check", "--project", PROJECT, "--gate", "PMO", "--today", TODAY.isoformat(), "--json", "--no-record"])
    r = json.loads(capsys.readouterr().out)
    assert r["status"] == "pass" and r["counts"]["pass"] == len(r["checks"])
    assert E.history(PROJECT) == []
