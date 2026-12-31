"""Schema, parse, lint and offline replay for model JSON answers. Invented fixture text only."""
from __future__ import annotations

import io
import json
import re
from pathlib import Path

import openpyxl
import pytest

from deck_engine.studio import ask_schema
from deck_engine.studio import kb_fill as k
from deck_engine.studio import plan_pack as P
from deck_engine.studio import require as RQ

import sys
sys.path.insert(0, str(Path(__file__).parent))



def test_prompt_and_validator_share_the_same_keys():
    for need, schema in ask_schema.SCHEMAS.items():
        line = ask_schema.prompt_of(need)
        for key in schema["required"]:
            assert key in line, (need, key, line)
        example = json.loads(line.split("JSON only: ", 1)[1])
        assert ask_schema.missing(example, need) == []


def test_wrapper_and_bare_list_and_fences():
    assert ask_schema.unwrap(ask_schema.read('{"answer": {"things": [{"name": "摸底"}]}}'), "sort")["things"][0]["name"] == "摸底"
    assert ask_schema.unwrap(ask_schema.read('[{"id": "a"}]'), "facts") == {"facts": [{"id": "a"}]}
    assert ask_schema.unwrap(ask_schema.read("here\n```json\n{\"facts\": []}\n```\n"), "facts") == {"facts": []}


def test_corrective_retry_names_the_missing_key(monkeypatch):
    answers = iter([
        json.dumps({"items": []}),
        json.dumps({"facts": [{"item": "安全制度摸底"}]}),
    ])
    seen = []

    def complete(role, messages, max_tokens=8000, schema=None):
        seen.append(messages[1]["content"] if isinstance(messages[1]["content"], str) else messages[1]["content"])
        return next(answers), {}

    monkeypatch.setattr(k.provider, "complete", complete)
    monkeypatch.setattr(k.time, "sleep", lambda s: None)
    k.take_raw()
    got = k.ask("s", "read the table", need="facts")
    assert got["facts"][0]["item"] == "安全制度摸底"
    assert any("missing: facts" in (x if isinstance(x, str) else "") for x in seen)
    raws = k.take_raw()
    assert raws and raws[0]["ok"] is False
    assert "items" in raws[0]["raw"]


def test_rejected_raw_is_kept(monkeypatch):
    monkeypatch.setattr(k.provider, "complete", lambda *a, **kw: ("not json at all", {}))
    monkeypatch.setattr(k.time, "sleep", lambda s: None)
    k.take_raw()
    with pytest.raises(RuntimeError):
        k.ask("s", "p", need="facts")
    raws = k.take_raw()
    assert raws and all(r["raw"] == "not json at all" for r in raws)
    assert all(r["ok"] is False for r in raws)


def test_lint_need_keys_appear_in_prompts():
    import importlib.util
    spec = importlib.util.spec_from_file_location("ask_schema_lint", Path(__file__).resolve().parents[1] / "scripts" / "ask_schema_lint.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.check() == []
