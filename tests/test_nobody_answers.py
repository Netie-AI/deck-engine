"""One question costs a stated number of calls, and "nobody answers" is another thing than "the answer was no use"."""
import json

import pytest
from test_spend import DEF, FREE, MAX, plaza, say, used  # noqa: F401

from deck_engine.studio import kb_fill, provider, spend

ALL = {m: [FREE, DEF, MAX] for m in ("deepseek-v4.1-flash", "qwen4-35b-a3b", "qwen3.8-27b", "glm-5.2")}


@pytest.fixture()
def three(plaza, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DECK_STUDIO_KEY_REACH", json.dumps(ALL))
    monkeypatch.setenv("DECK_STUDIO_LLM_FALLBACK", "qwen4-35b-a3b,qwen3.8-27b,glm-5.2")
    return plaza


@pytest.mark.parametrize("status", [429, 503, 500, 401])
def test_a_question_nobody_answers_costs_a_stated_number_of_calls(three, tmp_path, status):
    three.odd.update({g: status for g in ("free", "default", "max")})
    with pytest.raises(provider.NobodyAnswers) as e:
        kb_fill.ask("s", "p", 100, "x")
    n = len(used(tmp_path))
    assert n == e.value.calls <= provider.MOST_CALLS == 8 and n == {401: 3}.get(status, n)
    zh, en = e.value.said(), e.value.said(False)
    assert f"问了 {n} 次" in zh and f"after {n} calls" in en and not any(w in zh + en for w in ("sk-", "JSON", "chain", "429"))


def test_an_answer_that_is_no_use_is_asked_for_again(three, monkeypatch):
    three.canned = [{"has": "Your last answer was missing: x", "say": {"x": 1}}, {"has": "the question", "say": {"y": 1}}]
    assert kb_fill.ask("s", "the question", 100, "x") == {"x": 1} and len(three.calls) == 2


def test_an_empty_answer_is_an_answer(three, monkeypatch):
    said = iter(["", json.dumps({"x": 1})])
    monkeypatch.setattr(provider, "_send", lambda *a: {"choices": [{"message": {"content": next(said)}}]})
    monkeypatch.setattr(kb_fill.time, "sleep", lambda s: None)
    assert kb_fill.ask("s", "p", 100, "x") == {"x": 1}


def test_a_refused_question_is_asked_once(three, tmp_path):
    three.odd["free"] = 400
    with pytest.raises(RuntimeError, match="refused the question"):
        kb_fill.ask("s", "p", 100, "x")
    assert len(used(tmp_path)) == 1


def test_all_busy_waits_once_and_the_cheapest_key_is_asked_again(three, tmp_path, monkeypatch):
    three.odd.update(free=429, default=429, max=429)
    slept = []

    def later(s):
        slept.append(s)
        three.odd.clear()
    monkeypatch.setattr(provider, "WAIT", 3)
    monkeypatch.setattr(provider.time, "sleep", later)
    assert say()[0] == "ok" and slept == [3]
    rows = used(tmp_path)
    assert (rows[-1]["key"], rows[-1]["try"], rows[-1]["ok"]) == ("free", "retry", True) and len(rows) <= provider.MOST_CALLS


def test_a_key_without_the_model_does_not_hide_why_the_others_failed():
    tried = [provider.ProviderError("", status=s) for s in (429, 404, 404, 404)]
    e = provider.NobodyAnswers("m", tried=tried)
    assert e.why == "429" and e.calls == 4 and provider.NobodyAnswers.of(e) is e
    assert provider.NobodyAnswers("m", tried=tried[1:]).why == "404"


def test_the_chat_says_it_and_offers_to_try_again(three, tmp_path, monkeypatch):
    import time

    from fastapi.testclient import TestClient

    from deck_engine.studio import app as appmod
    monkeypatch.setattr(appmod, "STORE", tmp_path)
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    c = TestClient(appmod.create_app())
    monkeypatch.setattr(spend, "STORE", lambda: tmp_path)

    def wait(r):
        assert r.status_code == 200, r.text
        while (j := c.get("/api/work/jobs/" + r.json()["job"]).json())["state"] == "running":
            time.sleep(.05)
        return j
    t = c.post("/api/work/demos/f-minutes").json()
    q = f"/api/work/projects/{t['pid']}/chats/{t['cid']}"
    messages = lambda: c.get(q).json()["chat"]["messages"]                      # noqa: E731
    wait(c.post(q + "/say", json={"text": t["say"], "files": t["files"]}))
    plan = messages()[-1]
    three.odd.update(free=429, default=429, max=429)
    n = len(three.calls)
    assert wait(c.post(q + "/go", json={"message": plan["id"], "change": {"title": "x"}}))["state"] == "failed"
    last = messages()[-1]
    assert "现在没有模型能回答" in last["text"] and last["again"] == {"do": "go", "message": plan["id"], "change": {"title": "x"}}
    assert len(three.calls) - n <= 2 * provider.MOST_CALLS                      # the form and its second reader, one question each
    three.odd.clear()
    r = c.post(f"{q}/messages/{last['id']}/again")
    made = wait(r)
    assert not any(m["id"] == last["id"] for m in messages()) and "没有模型能回答" not in str(made.get("error"))
    assert c.post(f"{q}/messages/{last['id']}/again").status_code == 404


def test_words_that_are_said_again_stand_once_in_the_chat(tmp_path):
    from deck_engine.studio.work import desk
    c = desk.new_chat(tmp_path)
    a = {"do": "say", "text": "写短一点", "files": [], "kind": ""}
    desk._say(tmp_path, c["pid"], c["cid"], role="me", text="写短一点")
    m = desk._say(tmp_path, c["pid"], c["cid"], role="desk", kind="text", text="x", again=a)
    assert desk.take_back(tmp_path, c["pid"], c["cid"], m["id"]) == a and desk.view(tmp_path, c["pid"], c["cid"])["chat"]["messages"] == []


def test_the_harness_of_the_project_index_does_not_ask_a_dead_model_again():
    from deck_engine.project.harness import ask_json
    n = []

    def ask(*a):
        n.append(1)
        raise provider.NobodyAnswers("m")
    assert ask_json(ask, "s", "p", "facts", {}, lambda: "rules") == "rules" and len(n) == 1


def test_a_key_at_its_limit_for_two_models_is_left_out_for_the_third(three, tmp_path):
    three.odd.update(free=429, default=503, max=503)
    with pytest.raises(provider.NobodyAnswers):
        say()
    rows = used(tmp_path)
    assert len({x["model"] for x in rows}) == 3 and [x["key"] for x in rows][:7] == ["free", "default", "max", "free", "default", "max", "default"]


def test_an_answer_nobody_can_use_is_said_in_plain_words(three, monkeypatch):
    monkeypatch.setattr(kb_fill.time, "sleep", lambda s: None)
    three.canned = [{"has": "the question", "say": {"y": 1}}]
    with pytest.raises(provider.NotUsable) as e:
        kb_fill.ask("s", "the question", 100, "x")
    assert len(three.calls) == 3 and provider.words(e.value) == e.value.said() and not any(w in e.value.said() for w in ("JSON", "Error", "RuntimeError"))
    assert provider.words(ValueError("x")) == "x" and isinstance(e.value, RuntimeError)          # the lanes that try the next design still do
