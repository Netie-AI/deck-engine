"""The App Studio probe corpus (tests/probes/): planted errors governance must catch and right specs it must leave
quiet, one case per line of probes.json. Each harness round appends its probes there; this test runs them all, on
fictional data, with no browser and no model. Round 2's 13 probes are the first entries (docs/APP-LEARNING-LOG.md)."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from app_studio.__main__ import _build, load_dir

HERE = Path(__file__).resolve().parent / "probes"
PROBES = json.loads((HERE / "probes.json").read_text(encoding="utf-8"))
SETS = sorted(p.name for p in (HERE / "data").iterdir() if (p / "spec.json").is_file())
QUIET_SEVERITIES = ("fail", "warn")


def _base(name):
    return json.loads((HERE / "data" / name / "spec.json").read_text(encoding="utf-8"))


def _data(name):
    return load_dir([str(p) for p in sorted((HERE / "data" / name).glob("*.csv"))])


def _put(spec, dotted, value):
    keys = [int(k) if k.isdigit() else k for k in dotted.split(".")]
    node = spec
    for k in keys[:-1]:
        node = node[k]
    node[keys[-1]] = value


def build(probe: dict) -> dict:
    """The base spec of the probe's set with the probe planted in it."""
    spec = copy.deepcopy(_base(probe["set"]))
    for dotted, value in (probe.get("set_fields") or {}).items():
        _put(spec, dotted, value)
    if "query" in probe:
        spec["queries"]["probe"] = {"grain": [], **probe["query"]}
        spec["screens"][0]["widgets"].append({"type": "kpis", "items": [{"label": "Probe", "query": "probe", "value": "v"}]})
    if "add_widget" in probe:
        q = dict(probe["add_widget"]["query"])
        spec["queries"][q.pop("name")] = q
        spec["screens"][0]["widgets"].append(probe["add_widget"]["widget"])
    return spec


def _run(spec, name, tmp_path, brief=""):
    sets, files = _data(name)
    return _build(spec, sets, files, tmp_path / "app", False, brief)


def _lines(rep):
    return [f"{i['severity']} {i['rule']}: {i['msg']}" for i in rep["issues"] if i["severity"] in QUIET_SEVERITIES]


def test_corpus_is_well_formed():
    ids = [p["id"] for p in PROBES]
    assert len(ids) == len(set(ids)), "probe ids repeat"
    for p in PROBES:
        assert p["set"] in SETS, p["id"]
        assert {"query", "set_fields", "add_widget"} & set(p), f"{p['id']} plants nothing"
        e = p["expect"]
        assert ("rule" in e and e.get("severity") in ("fail", "warn")) or isinstance(e.get("quiet"), list), p["id"]
    for name in SETS:   # law 2: every probe data folder says it is fictional
        assert "ictional" in (HERE / "data" / name / "README.md").read_text(encoding="utf-8"), name


@pytest.mark.parametrize("name", SETS)
def test_each_base_scores_100(name, tmp_path):
    """A base that already fails or warns would hide whose hit a probe's hit is."""
    rep = _run(_base(name), name, tmp_path)
    assert rep["score"] == 100 and rep["fails"] == 0 and rep["warns"] == 0, _lines(rep)


@pytest.mark.parametrize("probe", PROBES, ids=[p["id"] for p in PROBES])
def test_probe(probe, tmp_path):
    rep = _run(build(probe), probe["set"], tmp_path, probe.get("brief", ""))
    e = probe["expect"]
    if "rule" in e:
        got = [i for i in rep["issues"] if i["rule"] == e["rule"] and i["severity"] == e["severity"]]
        assert got, f"{probe['about']}: expected {e['severity']} {e['rule']}; got {_lines(rep)}"
    else:
        noisy = [i for i in rep["issues"] if i["rule"] in e["quiet"] and i["severity"] in QUIET_SEVERITIES]
        assert not noisy, f"{probe['about']}: expected quiet on {e['quiet']}; got {_lines(rep)}"
        assert rep["fails"] == 0, f"{probe['about']}: a right spec must not fail; got {_lines(rep)}"
