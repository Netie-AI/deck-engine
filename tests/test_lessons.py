"""Lessons: first-answer fails are kept in the store and lead the next prompt once seen twice."""
from deck_engine.studio import lessons


def test_record_top_and_preamble(tmp_path, monkeypatch):
    monkeypatch.delenv("DECK_STUDIO_LESSONS", raising=False)
    fails = [{"rule": "figures", "severity": "fail", "msg": "a typed figure 100 in a text widget"},
             {"rule": "figures", "severity": "fail", "msg": "again"},
             {"rule": "rhythm", "severity": "warn", "msg": "warnings are not lessons"}]
    assert lessons.preamble("app", store=tmp_path) == ""
    assert lessons.record("app", fails, store=tmp_path) == 1          # one line per rule per run
    assert lessons.top("app", store=tmp_path) == []                   # seen once: not shown yet
    lessons.record("app", fails, store=tmp_path)
    rows = lessons.top("app", store=tmp_path)
    assert rows and rows[0][0] == "figures" and rows[0][1] == 2
    pre = lessons.preamble("app", store=tmp_path)
    assert "figures (failed in 2 runs)" in pre and "rhythm" not in pre
    assert lessons.top("deck", store=tmp_path) == []                  # kinds are kept apart


def test_off_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("DECK_STUDIO_LESSONS", "0")
    assert lessons.record("app", [{"rule": "x", "severity": "fail", "msg": "m"}], store=tmp_path) == 0
    assert not lessons.path(tmp_path).exists()
