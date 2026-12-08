"""The JSON object in a model's answer survives fences, prose and thinking (direct providers send json_object,
not json_schema, and some models still wrap). Offline, no key."""
import json

import pytest

from deck_engine.studio import jsonfix, model

SPEC = {"spec": {"app": {"title": "Visits {draft}"}, "screens": [{"id": "a", "widgets": []}]}, "notes": "ok", "gaps": []}
RAW = json.dumps(SPEC, ensure_ascii=False, indent=1)


@pytest.mark.parametrize("text", [
    RAW,
    "```json\n" + RAW + "\n```",
    "```\n" + RAW + "\n```",
    "Here is the app.json you asked for:\n\n```json\n" + RAW + "\n```\n\nIt has one screen. Tell me what to change.",
    "Here is the app.json: " + RAW + " -- one screen, as asked.",
    "<think>The user wants {a tracker}; I'll use {\"kind\": \"tracker\"} and keep it short.</think>\n" + RAW,
    "<think>plan {x}</think>\n```json\n" + RAW + "\n```",
    "the opening tag was eaten, braces {here} too</think>\n\n" + RAW,
    "An example of the shape: {\"spec\": {}}. The real answer:\n" + RAW,
    "\ufeff  " + RAW + "\n",
])
def test_the_object_survives_wrapping(text):
    assert jsonfix.json_from(text) == SPEC


def test_the_old_parser_breaks_where_this_one_does_not():
    """The gate can fail: model.json_from takes first '{' to last '}', so thinking with braces or prose with a
    closing brace after the object breaks it; jsonfix does not."""
    hard = ["<think>use {\"kind\": \"x\"}</think>" + RAW, "Answer: " + RAW + " (fields in {braces} are yours)"]
    for t in hard:
        assert jsonfix.json_from(t) == SPEC
        with pytest.raises(model.ModelError):
            model.json_from(t)


@pytest.mark.parametrize("text, words", [
    ("no json here", "did not return a JSON object"),
    ("<think>only thinking {x}</think>", "no answer"),
    ("", "no answer"),
    ('{"spec": {"app": {"title": "cut', "cut off"),
    ('```json\n{"spec": {"a": 1,, }}\n```', "broken JSON"),
    ("[1, 2, 3]", "did not return a JSON object"),
])
def test_no_object_is_a_plain_model_error(text, words):
    with pytest.raises(model.ModelError) as ei:
        jsonfix.json_from(text)
    assert words in str(ei.value) and "Traceback" not in str(ei.value)


def test_every_studio_call_site_uses_the_shared_parser():
    """No studio module parses a model answer with the old first-to-last-brace parser."""
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    files = [*root.glob("app_studio/*.py"), *root.glob("doc_studio/*.py"), *root.glob("deck_engine/studio/*.py")]
    users = [f.name for f in files if "model.json_from(" in f.read_text(encoding="utf-8") and f.name != "model.py"]
    assert users == []
