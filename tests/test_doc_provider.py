"""Doc Studio end to end with a direct provider: a fake OpenAI-compatible server stands in for the Ascend Model
Plaza (ASCEND_API_KEY). Every structured call goes out with response_format json_object and the schema in the
system text, and the answers come back the way such models answer: in a fence, after prose, after <think>.
A weekly report (en) and minutes (zh) go from files to Word and PDF, with a repair round. Fictional data only.
"""
import json

import pytest

from deck_engine.studio import provider
from test_doc_studio import EX, MINUTES, WEEKLY, _wait
from test_studio_provider import DIRECT_NAMES, _handler, _reply, _serve

from doc_studio import compose, work

KEY = "test-not-a-real-key"
LABEL = "Ascend Model Plaza model (deepseek-v4.1-flash)"


@pytest.fixture
def plaza(monkeypatch, tmp_path, policy):
    from fastapi.testclient import TestClient

    from deck_engine.studio import app as studio
    for n in DIRECT_NAMES + ("OPENVAULT_KEY", "OPENVAULT_URL", "OPENVAULT_BASE_URL", "DECK_STUDIO_CURSOR", "CURSOR_API_KEY"):
        monkeypatch.delenv(n, raising=False)
    seen, box = [], {}
    srv = _serve(_handler(seen, lambda rec: _reply(box["answer"](rec))))
    monkeypatch.setenv("ASCEND_API_KEY", KEY)
    monkeypatch.setenv("DECK_STUDIO_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1")
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", tmp_path)
    try:
        yield TestClient(studio.create_app()), seen, box
    finally:
        srv.shutdown()


CASES = {
    "weekly": {"file": "week6.md", "text": WEEKLY, "prompt": "My weekly report for week 6", "lang": "en",
               "first": "This week: work and learning", "bad": "Saved 73 hours this week."},
    "minutes": {"file": "minutes.txt", "text": MINUTES, "prompt": "把会议笔记整理成会议纪要", "lang": "zh",
                "first": "会议基本信息", "bad": "本周节省 73 小时。"},
}


def _spec(fmt, case):
    """What a model would write: the doc spec of the files, without the fields the studio sets itself."""
    spec = compose.compose(fmt, case["lang"], case["prompt"], [(case["file"], case["text"])], [], [])
    spec.pop("style", None)
    spec["studio_gaps"] = ["No due date for one plan item (example)"]
    return spec


@pytest.mark.parametrize("fmt", ["weekly", "minutes"])
def test_doc_build_with_a_direct_provider(plaza, fmt):
    c, seen, box = plaza
    case = CASES[fmt]
    good = _spec(fmt, case)
    bad = json.loads(json.dumps(good))
    bad["body"].append({"type": "paragraph", "text": case["bad"]})

    def answer(rec):
        s, u = rec["body"]["messages"][0]["content"], rec["body"]["messages"][-1]["content"]
        if s.startswith("You are the analyst inside a document studio"):
            return "<think>the notes are a {" + fmt + "}</think>\n```json\n" + json.dumps({
                "summary": "ok", "doc": {"title": "", "format": fmt, "lang": case["lang"], "audience": "", "period": ""},
                "files": [], "data": [], "questions": [{"id": "q1", "question": "Who reads it?", "options": ["A", "B"],
                                                        "multi": False, "recommended": 0}], "suggest": []}, ensure_ascii=False) + "\n```"
        if s.startswith("You are the review panel for a document"):
            return "Review below.\n" + json.dumps({"score": 77, "verdict": "pass", "summary": "Clear.", "criteria": [], "questions": [],
                                                   "fixes": [{"slide": 1, "problem": "Thin", "fix": "Add the owner of each action"}]})
        assert "## Doc Studio rules" in s and "JSON Schema" in s
        if "Fix these problems the checker found" in u:
            assert "Untraced figure 73" in u
            return "```json\n" + json.dumps(good, ensure_ascii=False) + "\n```"
        if "## Change requested" in u:
            new = json.loads(json.dumps(good))
            new["meta"]["title"] = "Revised (example)"
            return "Here is the whole revised spec: " + json.dumps(new, ensure_ascii=False) + " Let me know {anything} else."
        return "<think>sections {in order}</think>\n" + json.dumps(bad, ensure_ascii=False)
    box["answer"] = answer

    info = c.get("/api/doc/info").json()
    assert info["model"]["available"] and info["model"]["provider"] == "ascend" and KEY not in json.dumps(info)
    pid = c.post("/api/doc/projects").json()["id"]
    assert c.post(f"/api/doc/projects/{pid}/files?filename={case['file']}", content=case["text"].encode()).status_code == 200
    j = _wait(c, c.post(f"/api/doc/projects/{pid}/start", json={"prompt": case["prompt"]}).json()["job"])
    assert j["status"] == "done", j
    p = c.get(f"/api/doc/projects/{pid}").json()
    assert p["understanding"]["doc"]["format"] == fmt and p["understanding"]["by"] == "deepseek-v4.1-flash"
    j = _wait(c, c.post(f"/api/doc/projects/{pid}/build", json={"answers": {"q1": "A"}}).json()["job"])
    assert j["status"] == "done", j
    v = c.get(f"/api/doc/versions/{j['result']['version']}").json()
    assert v["fails"] == 0 and v["rounds"] == 1 and v["untraced"] == [], v["issues"]
    assert v["format"] == fmt and v["outline"][0] == case["first"] and v["lang"] == case["lang"]
    assert v["gaps"] == ["No due date for one plan item (example)"] and v["label"] == f"Written by the {LABEL}"
    assert c.get(f"/api/doc/versions/{v['id']}/file/doc.docx").content[:2] == b"PK"
    assert c.get(f"/api/doc/versions/{v['id']}/file/doc.pdf").content[:4] == b"%PDF"
    j = _wait(c, c.post(f"/api/doc/versions/{v['id']}/panel").json()["job"])
    assert j["status"] == "done" and j["result"]["panel"]["by"] == "model" and j["result"]["panel"]["score"] == 77
    j = _wait(c, c.post(f"/api/doc/versions/{v['id']}/revise", json={"instruction": "a clearer title"}).json()["job"])
    assert j["status"] == "done", j
    assert c.get(f"/api/doc/versions/{j['result']['version']}").json()["title"] == "Revised (example)"
    for r in seen:
        b = r["body"]
        assert b["model"] == "deepseek-v4.1-flash" and b["response_format"] == {"type": "json_object"}, b.get("response_format")
        assert r["auth"] == f"Bearer {KEY}" and "role" not in b


def test_stage_lines_name_the_provider_not_a_role(plaza):
    c = plaza[0]
    assert provider.which() == "ascend"
    assert work.who() == f"the {LABEL}" and "ASCEND_API_KEY" in work.NEEDS_A_MODEL
    js = c.get("/doc/static/doc.js").text
    assert "ASCEND_API_KEY" in js and "models.ascend.huawei.com" in js
