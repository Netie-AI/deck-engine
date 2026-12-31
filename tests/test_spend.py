"""What the models used (studio/spend.py) and the comparison of the keys (studio/compare.py), against the plaza on this computer."""
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import stand_in_plaza
from media_engine import plaza as media

from deck_engine.studio import autoconnect, compare, connections, pace, provider, spend, usage_api

ROOT = Path(__file__).resolve().parents[1]
CANNED = ROOT / "tests" / "fixtures" / "plaza" / "f-minutes.json"
FREE, DEF, MAX = "ASCEND_API_FREE", "ASCEND_API_DEF", "ASCEND_API_MAX"
ASK = [{"role": "user", "content": "Reply with the word ok please, secret-of-the-prompt"}]


@pytest.fixture()
def plaza(monkeypatch, tmp_path):
    for n in connections.SET_BY_PAGE + (FREE, DEF, MAX, "ASCEND_API_KEY", "OPENVAULT_KEY", "OPENVAULT_URL", "DECK_STUDIO_CURSOR"):
        monkeypatch.setenv(n, "x")
        monkeypatch.delenv(n)
    srv = stand_in_plaza.start(canned=CANNED)
    for k, v in {"DECK_STUDIO_PROVIDER": "ascend", "DECK_STUDIO_LLM_BASE_URL": f"http://127.0.0.1:{srv.server_port}/v1", "INTAKE_PROVIDERS": "ascend,custom", FREE: "sk-free", DEF: "sk-default", MAX: "sk-max"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(spend, "STORE", lambda: tmp_path)
    spend.ASKED.clear()
    monkeypatch.setattr(provider, "WAIT", 0)
    yield srv.RequestHandlerClass
    srv.shutdown()


def say():
    return provider.complete("reason", ASK, max_tokens=50)


def used(store):
    return [json.loads(x) for f in sorted((store / "usage").glob("*.jsonl")) for x in f.read_text("utf-8").splitlines()]


# ------------------------------------------------------------------ the ledger

def test_a_line_says_what_was_used_and_nothing_else(plaza, tmp_path):
    with spend.work("j1", "chat go", "aa/bb"):
        text, _ = say()
    x, sent = used(tmp_path)[0], plaza.calls[0]
    assert set(x) == {"at", "job", "kind", "where", "provider", "key", "model", "in", "out", "cached", "secs", "ok", "why", "try"}
    assert (x["job"], x["kind"], x["where"], x["key"], x["ok"], x["try"]) == ("j1", "chat go", "aa/bb", "free", True, "first")
    assert (x["in"], x["out"]) == (sent["prompt_tokens"], sent["completion_tokens"]) and x["cached"] is None
    whole = "".join(f.read_text("utf-8") for f in (tmp_path / "usage").glob("*"))
    assert not re.search(r"sk-|secret-of|ok please", whole) and text == "ok"


def test_jobs_side_by_side_keep_their_own_lines(plaza, tmp_path):
    def lane(n):
        j = {"id": f"job{n}", "chat": "c", "project": f"p{n}", "does": "go", "state": "running", "say": ""}

        def work():
            with spend.Pool(3) as pool:             # as the lanes do: questions side by side inside a job
                list(pool.map(lambda _: say(), range(n + 2)))
        return pace.heard(j, work)
    with ThreadPoolExecutor(4) as studio:
        list(studio.map(lambda f: f(), [lane(n) for n in range(4)]))
    say()
    rows = used(tmp_path)
    assert {j: sum(x["job"] == j for x in rows) for j in {x["job"] for x in rows}} == {"job0": 2, "job1": 3, "job2": 4, "job3": 5, "other": 1}
    assert {x["where"] for x in rows if x["job"] == "job2"} == {"p2/c"}


def test_no_lane_asks_a_model_from_a_bare_pool():
    """A bare pool loses the job, the pin of a comparison and the stop. These files hold one for other work, or hand it whole jobs through pace.heard."""
    fine = {"deck_engine/studio/spend.py", "deck_engine/studio/app.py", "media_engine/router.py", "deck_engine/studio/autoconnect.py", "deck_engine/studio/kb.py", "deck_engine/studio/kb_cards.py",
            "deck_engine/studio/look_up.py", "deck_engine/studio/cases/foreign.py"}
    found = {p.relative_to(ROOT).as_posix() for d in ("deck_engine/studio", "doc_studio", "app_studio", "media_engine", "vid_engine", "intake", "gates") for p in (ROOT / d).rglob("*.py")
             if re.search(r"\bThreadPoolExecutor\(", p.read_text("utf-8"))}
    assert not found - fine, "use spend.Pool"


def test_usage_nobody_reported_is_unknown_and_never_nothing(plaza, tmp_path):
    spend.fetch_prices()
    plaza.odd["max"] = "silent"
    with spend.work("j", pin=MAX):
        say()
    with spend.work("j", pin=DEF):
        say()
    a, b = used(tmp_path)
    assert a["in"] is None and a["out"] is None and b["in"] > 0
    t = spend.total(used(tmp_path))
    assert t["unknown"] == 1 and t["in"] == b["in"] and t["quota"] is None and (t["priced"], t["answers"]) == (1, 2)


def test_a_ledger_that_cannot_be_written_costs_the_line_only(plaza, tmp_path, monkeypatch):
    (tmp_path / "file").write_text("x")
    monkeypatch.setattr(spend, "STORE", lambda: tmp_path / "file")
    assert say()[0] == "ok" and spend.lines() == []


def test_a_test_run_never_writes_into_the_persons_own_ledger(monkeypatch):
    monkeypatch.setattr(spend, "STORE", None)
    monkeypatch.delenv("DECK_STUDIO_STORE", raising=False)
    assert spend.home() is None


# ------------------------------------------------------------------ one key for one job

def test_a_pinned_job_uses_its_key_only_and_the_others_go_on_as_before(plaza, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_KEY_REACH", json.dumps({"deepseek-v4.1-flash": [FREE, DEF, MAX]}))
    before = dict(os.environ)
    with spend.work("a", pin=DEF):
        with spend.Pool(2) as p:
            list(p.map(lambda _: say(), range(3)))
        assert media.keys("z-picture-turbo") == [DEF]
        assert dict(os.environ) == before
    assert [c["group"] for c in plaza.calls] == ["default"] * 3
    say()
    assert plaza.calls[-1]["group"] == "free"


def test_a_pinned_key_that_fails_is_a_failure_and_no_other_key_steps_in(plaza, tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_KEY_REACH", json.dumps({"deepseek-v4.1-flash": [FREE, DEF, MAX], "qwen4-35b-a3b": [FREE, DEF]}))
    plaza.odd["free"] = 429
    with spend.work("a", pin=FREE), pytest.raises(provider.ProviderError):
        say()
    assert {c["group"] for c in plaza.calls} == {"free"}
    rows = used(tmp_path)
    assert [(x["try"], x["why"], x["in"]) for x in rows[:3]] == [("first", "429", None), ("model", "429", None), ("retry", "429", None)] and len(rows) == 3 and not any(x["ok"] for x in rows)
    monkeypatch.delenv(FREE)
    n = len(plaza.calls)
    with spend.work("a", pin=FREE), pytest.raises(provider.ProviderError):
        say()
    assert len(plaza.calls) == n


def test_a_pinned_key_asks_only_models_it_lists(plaza, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_LLM_MODEL", "glm-5.2")
    monkeypatch.setenv("DECK_STUDIO_KEY_REACH", json.dumps({"glm-5.2": [DEF, MAX], "deepseek-v4.1-flash": [FREE, DEF, MAX], "qwen4-35b-a3b": [FREE, DEF], "qwen3.8-27b": [DEF, MAX]}))
    monkeypatch.setenv("DECK_STUDIO_LLM_FALLBACK", "deepseek-v4.1-flash,qwen4-35b-a3b")
    with spend.work("a", pin=FREE):
        c = provider.direct_config()
        assert c["chain"] == ["deepseek-v4.1-flash", "qwen4-35b-a3b"] and c["model"] == c["chain"][0] and not c["vision"]
    assert provider.direct_config()["model"] == "glm-5.2"


def test_another_key_and_another_model_are_written_down_as_such(plaza, tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_KEY_REACH", json.dumps({"deepseek-v4.1-flash": [FREE, DEF]}))
    plaza.odd["free"] = 429
    say()
    assert [(x["key"], x["try"]) for x in used(tmp_path)] == [("free", "first"), ("default", "key")]


def test_stopped_work_asks_nothing_more(plaza):
    halt = []
    with spend.work("a", stop=lambda: bool(halt)):
        say()
        halt.append(1)
        with pytest.raises(spend.Stopped):
            say()
    assert len(plaza.calls) == 1 and not issubclass(spend.Stopped, Exception)      # the lanes catch Exception and would ask again


def test_a_picture_order_is_a_line_without_tokens(monkeypatch, tmp_path):
    monkeypatch.setattr(spend, "STORE", lambda: tmp_path)
    spend.call("ascend", DEF, "z-picture-turbo", 1.2, task=True)
    t = spend.total(used(tmp_path))
    assert t["tasks"] == 1 and t["unknown"] == 0 and t["quota"] is None


# ------------------------------------------------------------------ quota

LIST = {"group_ratio": {"free": 0, "default": 1, "max": 10}, "data": [
    {"model_name": "a", "quota_type": 0, "model_ratio": 0.5, "completion_ratio": 2}, {"model_name": "b", "quota_type": 0, "model_ratio": 1.5, "completion_ratio": 3},
    {"model_name": "no-output-ratio", "quota_type": 0, "model_ratio": 1}, {"model_name": "pic", "quota_type": 1, "model_price": 0.02}]}


def line(model="a", key="default", i=1000, o=500, at=100.0):
    return {"at": at, "job": "j", "provider": "ascend", "key": key, "model": model, "in": i, "out": o, "secs": 1, "ok": True, "try": "first"}


def test_quota_by_hand():
    p = [{"at": 0, **spend.read_list(LIST)}]
    assert spend.quota(line(), p) == 1000                       # (1000 + 500 x 2) x 0.5 x 1
    assert spend.quota(line(key="max"), p) == 10000             # ten times that
    assert spend.quota(line("b", "max", 200, 100), p) == 7500   # (200 + 100 x 3) x 1.5 x 10
    assert spend.quota(line(key="free"), p) == 0
    for x in (line(key="key"), line("nobody"), line("no-output-ratio"), line("pic"), line(i=None), {**line(), "provider": "deepseek"}):
        assert spend.quota(x, p) is None, x
    assert spend.quota(line(), []) is None


def test_a_day_is_priced_with_the_list_of_that_day():
    was, now = {"at": 50, **spend.read_list(LIST)}, {"at": 200, **spend.read_list({**LIST, "group_ratio": {"default": 3}})}
    assert spend.quota(line(at=100), [was, now]) == 1000 and spend.quota(line(at=300), [was, now]) == 3000 and spend.quota(line(at=1), [was, now]) == 1000


def test_the_list_is_fetched_once_and_a_wrong_answer_is_no_list(plaza, tmp_path):
    assert spend.fetch_prices() == {"ok": True, "why": ""}
    spend.fetch_prices(force=True)
    got = spend.prices()
    assert len(got) == 1 and got[0]["groups"] == {"free": 0, "default": 1, "max": 10} and got[0]["models"]["glm-5.2"] == [1.5, 3] and "z-picture-turbo" not in got[0]["models"]
    for bad in ([], {"data": "x"}, {}):
        with pytest.raises(ValueError):
            spend.read_list(bad)


def test_time_side_by_side_counts_once():
    assert spend.busy([{"at": 10, "secs": 10}, {"at": 12, "secs": 10}, {"at": 30, "secs": 5}]) == 17


# ------------------------------------------------------------------ the page

def test_a_week_begins_on_monday():
    thu = time.mktime((2026, 12, 31, 15, 0, 0, 0, 0, -1))
    assert [time.strftime("%Y-%m-%d %H", time.localtime(usage_api.since(p, thu))) for p in ("today", "week", "month")] == ["2026-12-31 00", "2026-12-28 00", "2026-12-01 00"]


def test_the_page_names_the_work_and_what_was_read_for_it(plaza, tmp_path):
    from deck_engine.studio.work import desk
    c = desk.new_chat(tmp_path)
    desk._say(tmp_path, c["pid"], c["cid"], role="me", text="写个纪要")
    for job, where in (("papers-1", c["pid"]), ("j1", f"{c['pid']}/{c['cid']}"), ("cc", "")):
        with spend.work(job, "chat go" if where else "", where):
            say()
    say()
    p = usage_api.page(tmp_path, "today")
    top = next(w for w in p["work"] if w["title"] == "写个纪要")
    assert top["calls"] == 2 and top["open"] == f"/#/c/{c['pid']}/{c['cid']}" and {w["id"] for w in p["work"]} >= {"other", "cc"}
    assert p["total"]["calls"] == 4 and [k["id"] for k in p["keys"]] == ["free"] and p["models"][0]["id"] == "deepseek-v4.1-flash"


# ------------------------------------------------------------------ the comparison

def made(slot, n=1, ok=True, faults=0, score=90, secs=60.0, state="done", model="m"):
    u = {"calls": 3, "failed": 0, "unknown": 0, "in": 100, "out": 50, "quota": 1.0, "answers": 3}
    return {"demo": "d", "slot": slot, "n": n, "state": state, "usage": u, "by_model": {model: [100, 50]}, "secs": secs, **({"ok": ok, "faults": faults, "score": score, "pages": 2} if state == "done" else {"error": "x"})}


def verdict(*runs, times=1, state="done"):
    return compare.verdict({"kind": "keys", "state": state, "times": times, "keys": [k for k in compare.ORDER if any(r["slot"] == k for r in runs)], "runs": list(runs)})


def test_the_verdict_speaks_only_when_the_figures_allow_it():
    v = verdict(made("free"), made("default"), made("max"))
    assert v["enough"] == "free" and "不是证明" in v["zh"] and "同一个模型" in v["zh"]
    assert verdict(made("free", faults=4), made("default"), made("max"))["enough"] == "default"
    assert verdict(made("free", score=70), made("max"))["enough"] == "max"
    assert verdict(made("free", secs=300.0), made("max"))["enough"] == "max"
    v = verdict(made("free", state="failed"), made("max", model="other"))
    assert v["enough"] == "max" and "free 有 1 次没做成" in v["zh"] and "同一个模型" not in v["zh"]
    assert verdict(made("free", ok=False, faults=1), made("max", ok=False, faults=1))["enough"] is None        # equally bad is not good enough
    assert verdict(made("free"), made("max", state="stopped"), state="stopped")["enough"] is None
    assert verdict(made("free"))["enough"] is None
    v = compare.verdict({"kind": "all", "state": "done", "times": 1, "keys": ["free"], "runs": [made("free"), made("free", state="failed")]})
    assert "有 1 个示例没做成" in v["zh"]                  # a sum over half the work is not the price of all of it
    three = [made(k, n) for k in ("free", "max") for n in (1, 2, 3)]
    assert "不是证明" not in verdict(*three, times=3)["zh"]


def test_what_cannot_be_fair_is_refused(plaza, tmp_path, monkeypatch):
    monkeypatch.delenv(MAX)
    for ids, keys, more in ((["f-minutes"], ["free", "max"], {}), (["nothing"], ["free"], {}), (["f-minutes"], [], {}), ([], ["free", "default"], {"every_demo": True})):
        with pytest.raises(compare.CompareError):
            compare.begin(tmp_path, ids, keys, **more)
    monkeypatch.setenv("DECK_STUDIO_PROVIDER", "deepseek")
    with pytest.raises(compare.CompareError):
        compare.begin(tmp_path, ["f-minutes"], ["free"])


def test_the_same_example_with_every_key(plaza, tmp_path, monkeypatch, needs_browser):
    """The whole way, with canned answers: free is at its limit, default and max make the file."""
    monkeypatch.setenv("DECK_STUDIO_KEY_REACH", json.dumps({"deepseek-v4.1-flash": [FREE, DEF, MAX], "qwen4-35b-a3b": [FREE, DEF]}))        # as the connect page finds it
    spend.fetch_prices()
    plaza.odd["free"] = 429
    assert compare.estimate(tmp_path, ["f-minutes"], ["free"])["keys"] == {"free": None}
    c = compare.run(tmp_path, compare.begin(tmp_path, ["f-minutes"], ["max", "free", "default"]))
    by = {r["slot"]: r for r in c["runs"]}
    assert c["state"] == "done" and [r["slot"] for r in c["runs"]] == ["free", "default", "max"]
    assert by["free"]["state"] == "failed" and by["free"]["usage"]["failed"] == by["free"]["usage"]["calls"] > 0 and "429" in by["free"]["error"] and by["free"]["why"] == "429"
    sent = {g: [x for x in plaza.calls if x["group"] == g and "status" not in x] for g in ("free", "default", "max")}
    for k in ("default", "max"):
        r, mine = by[k], sent[k]
        assert r["state"] == "done" and r["ok"] and r["pages"] >= 1 and r["usage"]["keys"] == [k] and r["usage"]["answers"] == len(mine)
        assert r["usage"]["in"] == sum(x["prompt_tokens"] for x in mine) and r["usage"]["out"] == sum(x["completion_tokens"] for x in mine)
        assert r["usage"]["quota"] == pytest.approx(sum(x["prompt_tokens"] + 2 * x["completion_tokens"] for x in mine) * .5 * (10 if k == "max" else 1), abs=.1)
        assert all((compare.root(tmp_path) / c["id"] / f"f-minutes.{k}.1" / p).is_file() for p in [*r["pics"], r["file"]])
    assert compare.load(tmp_path, c["id"])["verdict"]["enough"] == "default"
    page = (compare.root(tmp_path) / c["id"] / "report.html").read_text("utf-8")
    assert "sk-" not in page + json.dumps(c) and "没做成" in page and "额度用完了" in page
    e = compare.estimate(tmp_path, ["f-minutes"], ["free", "max"], 3)["keys"]
    assert e["free"]["quota"] == 0 and e["max"]["tokens"] == 3 * (by["max"]["usage"]["in"] + by["max"]["usage"]["out"]) and e["max"]["quota"] == pytest.approx(3 * by["max"]["usage"]["quota"], abs=1)


def test_a_comparison_can_be_stopped_and_read_again(plaza, tmp_path, monkeypatch):
    c = compare.begin(tmp_path, ["f-minutes"], ["free", "default"])
    compare.stop(c["id"])
    assert compare.run(tmp_path, c)["state"] == "stopped" and not plaza.calls
    assert [r["state"] for r in compare.load(tmp_path, c["id"])["runs"]] == ["stopped", "stopped"] and compare.every(tmp_path)[0]["id"] == c["id"]
    d = compare.begin(tmp_path, ["f-minutes"], ["free"])
    assert compare.load(tmp_path, d["id"])["state"] == "broken"         # nobody works on it: the program was closed


def test_a_result_knows_what_it_used(plaza, tmp_path):
    from deck_engine.studio.work import desk
    c = desk.new_chat(tmp_path)
    rd = desk._new_run(tmp_path, c["pid"])
    with spend.work("job-of-it", "chat make doc", f"{c['pid']}/{c['cid']}"):
        say()
        desk._keep(tmp_path, c["pid"], "docx", {"ok": True}, {}, "写个纪要", [], time.time(), 0, rd)
        desk._stamp(tmp_path, c["pid"], rd.name)
    runs = desk.view(tmp_path, c["pid"])["runs"]
    spend.onto(runs)
    assert runs[0]["spend"]["calls"] == 1 and runs[0]["spend"]["keys"] == ["free"]


def test_the_key_slots_are_those_of_the_connect_page():
    assert set(spend.SLOT) == set(autoconnect.SLOTS.values()) and spend.SLOT.keys() == set(provider.DIRECT["ascend"]["keys"])
