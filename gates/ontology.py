"""Load and validate gates/ontology.json (the one process ontology). A broken file is refused with
every problem listed, so a typo never silently drops a check."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import HERE

PATH = HERE / "ontology.json"
# Artifact keys from docs/LANES.md (the shared vocabulary). Keep in step with that file.
ARTIFACTS = ("boq", "site_survey", "delivery_plan", "risk_register", "sow", "design", "meeting_minutes",
             "weekly_report", "po_pack", "dtrb_pack", "acceptance", "work_log", "other")
KINDS = ("artifact_present", "artifact_fresh", "field_present", "dates_ordered", "numbers_match", "human_confirmed")
FLOWS = ("sequence", "periodic")


class OntologyError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("ontology: " + "; ".join(errors))
        self.errors = errors


def _artifacts_of(v) -> list:
    return v if isinstance(v, list) else [v]


def _regex(p, where: str, errs: list[str], groups: int | None = None) -> None:
    if not isinstance(p, str) or not p:
        errs.append(f"{where}: needs a regex string")
        return
    try:
        rx = re.compile(p)
    except re.error as e:
        errs.append(f"{where}: bad regex ({e})")
        return
    if groups is not None and rx.groups < groups:
        errs.append(f"{where}: needs a capture group for the number")


def _art(v, where: str, errs: list[str]) -> None:
    for a in _artifacts_of(v):
        if a not in ARTIFACTS:
            errs.append(f"{where}: unknown artifact '{a}' (keys in docs/LANES.md)")


def _params(c: dict, where: str, errs: list[str]) -> None:
    k, p = c.get("kind"), c.get("params")
    if not isinstance(p, dict):
        errs.append(f"{where}.params: must be an object")
        return
    if k in ("artifact_present", "artifact_fresh", "field_present"):
        _art(p.get("artifact"), f"{where}.params.artifact", errs)
    if k == "artifact_fresh" and not (isinstance(p.get("days"), int) and p["days"] > 0):
        errs.append(f"{where}.params.days: a positive whole number")
    if k == "field_present":
        _regex(p.get("pattern"), f"{where}.params.pattern", errs)
    if k == "dates_ordered":
        steps = p.get("steps")
        if not isinstance(steps, list) or len(steps) < 2:
            errs.append(f"{where}.params.steps: at least two steps [{{artifact, label, pattern}}]")
        else:
            for i, s in enumerate(steps):
                _art((s or {}).get("artifact"), f"{where}.params.steps[{i}].artifact", errs)
                _regex((s or {}).get("pattern"), f"{where}.params.steps[{i}].pattern", errs)
    if k == "numbers_match":
        for side in ("a", "b"):
            s = p.get(side)
            if not isinstance(s, dict):
                errs.append(f"{where}.params.{side}: {{artifact, pattern with one capture group}}")
                continue
            _art(s.get("artifact"), f"{where}.params.{side}.artifact", errs)
            _regex(s.get("pattern"), f"{where}.params.{side}.pattern", errs, groups=1)
        t = p.get("tolerance", 0)
        if not isinstance(t, (int, float)) or isinstance(t, bool) or t < 0:
            errs.append(f"{where}.params.tolerance: a number >= 0 (relative, 0.01 = 1%)")
    if k == "human_confirmed" and not (isinstance(p.get("key"), str) and p["key"].strip()):
        errs.append(f"{where}.params.key: what a person confirms, as text")


def validate(onto: dict) -> list[str]:
    errs: list[str] = []
    if not isinstance(onto, dict):
        return ["ontology: must be a JSON object"]
    arts = onto.get("artifacts") or {}
    for a in ARTIFACTS:
        if a not in arts:
            errs.append(f"artifacts.{a}: missing (every LANES.md key needs zh and template)")
    for a in arts:
        if a not in ARTIFACTS:
            errs.append(f"artifacts.{a}: not a LANES.md artifact key")
    gates = onto.get("gates")
    if not isinstance(gates, list) or not gates:
        return errs + ["gates: need at least one gate"]
    gids, cids = set(), set()
    for i, g in enumerate(gates):
        w = f"gates[{i}]"
        gid = (g or {}).get("id")
        if not isinstance(gid, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{1,15}", gid or ""):
            errs.append(f"{w}.id: upper-case word, got {gid!r}")
        elif gid in gids:
            errs.append(f"{w}.id: '{gid}' twice")
        gids.add(gid)
        for f in ("name_zh", "stage"):
            if not isinstance(g.get(f), str) or not g[f].strip():
                errs.append(f"{w}.{f}: needs text")
        if g.get("flow") not in FLOWS:
            errs.append(f"{w}.flow: one of {FLOWS}")
        if not isinstance(g.get("confirmed"), bool):
            errs.append(f"{w}.confirmed: true or false")
        req = g.get("required_artifacts")
        if not isinstance(req, list) or not req:
            errs.append(f"{w}.required_artifacts: a non-empty list")
        else:
            _art(req, f"{w}.required_artifacts", errs)
        checks = g.get("checks")
        if not isinstance(checks, list) or not checks:
            errs.append(f"{w}.checks: a non-empty list")
            continue
        for j, c in enumerate(checks):
            cw = f"{w}.checks[{j}]"
            cid = (c or {}).get("id")
            if not isinstance(cid, str) or not cid:
                errs.append(f"{cw}.id: needs text")
            elif cid in cids:
                errs.append(f"{cw}.id: '{cid}' used twice")
            cids.add(cid)
            if c.get("kind") not in KINDS:
                errs.append(f"{cw}.kind: '{c.get('kind')}' not in {KINDS}")
                continue
            if not isinstance(c.get("source"), str) or not c["source"].strip():
                errs.append(f"{cw}.source: every check cites where it came from")
            if not isinstance(c.get("confirmed"), bool):
                errs.append(f"{cw}.confirmed: true or false")
            _params(c, cw, errs)
    return errs


def load(path: Path | None = None) -> dict:
    p = path or PATH
    try:
        onto = json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise OntologyError([f"{p}: cannot read ({e})"]) from None
    errs = validate(onto)
    if errs:
        raise OntologyError(errs)
    return onto


def gate(onto: dict, gid: str) -> dict:
    for g in onto["gates"]:
        if g["id"].lower() == (gid or "").lower():
            return g
    raise KeyError(f"unknown gate '{gid}'; known: {', '.join(x['id'] for x in onto['gates'])}")


def is_draft(onto: dict, g: dict | None = None) -> bool:
    gs = [g] if g else onto["gates"]
    return any(not x.get("confirmed") or any(not c.get("confirmed") for c in x["checks"]) for x in gs)
