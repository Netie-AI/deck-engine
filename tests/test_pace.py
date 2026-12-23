"""How far a job is and how long it still takes (studio/pace.py): measured, never backwards, honest when it cannot know."""
import json

import pytest

from deck_engine.studio import pace


def run(w, table, jid, says, secs, t0, engine="x", kind="make"):
    """A job that says one thing after another; returns [(true seconds left, what the watcher said)]."""
    table[jid] = {"id": jid, "state": "running", "does": kind, "say": "", "at": t0}
    t, out, end = t0, [], t0 + sum(secs)
    for say, s in zip(says, secs):
        table[jid]["say"] = say
        for _ in range(int(s * 2)):
            w.sample(t)
            tr = w.tracks[jid]
            out.append((end - t, tr.view(w.hist, t)))
            t += .5
    table[jid]["state"] = "done"
    w.sample(end)
    return out


@pytest.fixture
def w(tmp_path):
    table = {}
    return pace.Watch(tmp_path, {"x": table}), table, tmp_path


def test_a_first_run_without_a_count_says_that_it_does_not_know(w):
    w, t, _ = w
    got = run(w, t, "a", ["reading", "writing"], [5, 10], 1000)
    assert all(v["left"] is None and v["pct"] is None and v["by"] == "none" for _, v in got)
    assert got[-1][1]["steps"][0] == {"say": "reading", "secs": 5.0, "on": False}


def test_the_second_run_knows_the_time_and_never_goes_back(w):
    w, t, store = w
    says, secs = ["reading", "wrote 1 of 3 pages", "checking"], [6, 20, 10]
    run(w, t, "a", says, secs, 1000)
    got = run(w, t, "b", says, secs, 2000)
    assert max(abs(true - v["left"]) for true, v in got) <= 4
    pct = [v["pct"] for _, v in got]
    assert pct == sorted(pct) and pct[-1] <= 98
    assert json.loads((store / "pace.json").read_text("utf-8"))["x:make"][-1]["total"] == 36


def test_a_count_gives_a_time_in_the_very_first_run_also_when_it_starts_late(w):
    w, t, _ = w
    says = ["film: sound and frames", *[f"film: frame {i} of 100" for i in range(10, 101, 10)], "film: frame 100 of 100"]
    got = run(w, t, "a", says, [3, *[2] * 10, 6], 1000)
    known = [(true - 6, v) for true, v in got if v["by"] == "count"]          # the six seconds after the last frame nobody can know yet
    assert len(known) > 20 and all(abs(true - v["left"]) <= 4 for true, v in known[4:])
    assert got[-1][1]["by"] == "end" and got[-1][1]["left"] is None and got[-1][1]["pct"] > 80


def test_a_slow_step_keeps_time_for_what_follows(w):
    w, t, _ = w
    run(w, t, "a", ["read", "write", "check"], [5, 5, 30], 1000)
    got = run(w, t, "b", ["read", "write"], [5, 60], 2000)
    assert got[-1][1]["left"] >= 30             # "check" is still ahead, whatever the clock says


def test_a_failed_run_teaches_nothing_and_a_broken_file_stops_nothing(w):
    w, t, store = w
    t["a"] = {"id": "a", "state": "running", "say": "reading", "at": 1000}
    w.sample(1000)
    t["a"]["state"] = "failed"
    w.sample(1003)
    assert not w.hist.runs
    (store / "pace.json").write_text("{broken", "utf-8")
    assert pace.History(store / "pace.json").runs == {}


def test_a_stage_job_and_the_words_of_a_step():
    j = {"stages": [{"state": "done", "label": "Read"}, {"state": "running", "label": "Write", "detail": "wrote 3 of 8 pages: Sales"}]}
    assert pace._said(j) == "Write: wrote 3 of 8 pages: Sales"
    assert pace.key_of("wrote 3 of 8 pages: Sales") == pace.key_of("wrote 4 of 8 pages: Costs")
    assert pace.count_of("写好 3 / 8 页") == (3, 8) and pace.count_of("in 2026") is None


def test_the_page_gets_the_model_question_it_waits_for(monkeypatch):
    from deck_engine.studio import provider
    seen = {}

    def send(*a):
        seen.update(provider.asking())
        return {"ok": 1}
    monkeypatch.setattr(provider, "_send", send)
    provider.TOOK.clear()
    for _ in range(4):
        provider._post("u", {}, {"model": "m"})
    assert seen["n"] == 1 and seen["usual"] is not None and provider.asking() is None


def test_every_page_loads_the_card_and_no_page_draws_its_own():
    from pathlib import Path
    root = Path(pace.__file__).resolve().parents[2]
    pages = [p for p in root.rglob("*.html") if "/static/shell.js" in p.read_text("utf-8") and "/out/" not in p.as_posix()]
    assert len(pages) >= 9
    for p in pages:
        s = p.read_text("utf-8")
        assert s.index("/static/live.js") < s.index("/static/shell.js"), p
