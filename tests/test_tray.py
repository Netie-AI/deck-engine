"""The icon next to the clock and what starts around it (packaging/tray.py), as far as it can be tested without Windows.
packaging/try_exe.py uses the built program on a real Windows in CI."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
import tray  # noqa: E402


def test_the_tooltip_says_how_far_and_fits():
    j = {"engine": "deck", "pace": {"pct": 42.4, "left": 134}}
    assert tray.line([j], False) == "Slides 42% · about 2 min left" and tray.line([j], True) == "胶片 42% · 约 2 分钟"
    assert "(+2)" in tray.line([j, j, j], False) and tray.line([{"engine": "film", "pace": None}], False) == "Film: working"
    assert max(len(tray.line([{"engine": e, "pace": {"pct": 100, "left": 99999}}] * 9, cn)) for e in tray.NAMES for cn in (True, False)) <= 127


def test_the_ring_fills():
    red = [sum(1 for p in tray.picture(x, True).get_flattened_data() if p[:3] == (193, 95, 60)) for x in (0, 50, 100)]
    assert red[0] < red[1] < red[2]


@pytest.mark.parametrize("old,mine,want", [
    ({}, "2026.12.23.0100", "old"),                                                     # a black window from before the icon
    ({"port": 1, "version": "2026.12.23.0100", "token": "t"}, "2026.12.23.0100", "open"),
    ({"port": 1, "version": "2026.12.24.0100", "token": "t"}, "2026.12.23.0100", "open"),
    ({"port": 1, "version": "dev", "token": "t"}, "2026.12.23.0100", "open"),
    ({}, "dev", "open"),
])
def test_who_takes_over(tmp_path, old, mine, want):
    if old:
        (tmp_path / "run.json").write_text(json.dumps(old), "utf-8")
    assert tray.take_over(tmp_path, 1, mine) == want


def test_only_the_next_start_can_stop_it_and_never_in_the_middle_of_a_job(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    jobs, stopped = [1], []
    app = FastAPI()
    token = tray.note(tmp_path, 1, "v")
    tray.add_quit(app, token, lambda: jobs, lambda: stopped.append(1))
    c = TestClient(app)
    assert c.post("/api/quit").status_code == 403 and c.post("/api/quit", headers={"X-Run-Token": "x"}).status_code == 403
    assert c.post("/api/quit", headers={"X-Run-Token": token}).json() == {"ok": False, "running": 1}
    jobs.clear()
    assert c.post("/api/quit", headers={"X-Run-Token": token}).json() == {"ok": True}
    import time
    time.sleep(.6)
    assert stopped == [1]


def test_quit_does_not_wait_forever_for_open_connections():
    boot = (Path(__file__).resolve().parents[1] / "packaging" / "netiedeck.py").read_text("utf-8")
    assert "timeout_graceful_shutdown=8" in boot
