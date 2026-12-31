"""Starts the built DeckStudio.exe the way a person does and uses it: no window, an icon, the film tool fetched by itself, a film
with a measured time left, a second start that opens the first, and a clean stop. Windows CI runs it: python packaging/try_exe.py dist/DeckStudio.exe
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

B = "http://127.0.0.1:8795"


def call(path, body=None, headers=None, method=None):
    rq = urllib.request.Request(B + path, method=method or ("GET" if body is None else "POST"), data=None if body is None else json.dumps(body).encode(),
                                headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(rq, timeout=60) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {}


def windows() -> list[tuple[str, str, bool]]:
    """(class, title, visible) of every window on the desktop."""
    out, u = [], ctypes.windll.user32

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def one(h, _):
        c, t = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(200)
        u.GetClassNameW(ctypes.c_void_p(h), c, 200)
        u.GetWindowTextW(ctypes.c_void_p(h), t, 200)
        out.append((c.value, t.value, bool(u.IsWindowVisible(ctypes.c_void_p(h)))))
        return True
    u.EnumWindows(one, 0)
    return out


def wait(fn, secs, what):
    end = time.time() + secs
    while time.time() < end:
        try:
            if r := fn():
                return r
        except Exception:
            pass
        time.sleep(.5)
    raise SystemExit(f"FAIL {what}: not within {secs} s")


def main(exe: str) -> int:
    store = Path(tempfile.mkdtemp(prefix="netiedeck-try-"))
    env = {**os.environ, "DECK_STUDIO_STORE": str(store), "DECK_STUDIO_ENV": "off", "DECK_STUDIO_PREWARM": "0"}
    before = {w for w in windows() if w[2]}
    t0 = time.time()
    p = subprocess.Popen([exe, "--no-browser"], env=env)
    try:
        wait(lambda: call("/api/info")[0] == 200, 180, "the studio answers")
        print(f"OK open after {time.time() - t0:.0f} s")
        wait(lambda: any("SystemTrayIcon" in w[0] for w in windows()), 30, "the icon next to the clock")
        new = [w for w in {w for w in windows() if w[2]} - before if "Console" in w[0] or "CASCADIA" in w[0]]
        assert not new, f"a window that could be closed by accident: {new}"
        print("OK an icon, no window")

        seen = []

        def tool():
            seen.extend(j["now"] for j in call("/api/activity")[1] if j["engine"] == "setup" and j["now"])
            return call("/api/media/info")[1]["ffmpeg"] and (store / "tools" / "ffmpeg.exe").is_file()
        t0 = time.time()
        wait(tool, 240, "the film tool")
        print(f"OK film tool here after {time.time() - t0:.0f} s; the page said: {sorted(set(seen))[:3]}")

        film = {"brief": "Safety week\nHelmets on at the gate\nReport every near miss", "write": False, "music": "none"}
        for turn in (1, 2):
            pid = call("/api/video/projects", {})[1]["id"]
            jid, t0, said = call(f"/api/video/projects/{pid}/script", film)[1]["job"], time.time(), []
            while (j := call(f"/api/jobs/{jid}")[1])["status"] == "running":
                said.append((round(time.time() - t0, 1), j["pace"]["pct"], j["pace"]["left"], j["pace"]["by"], j["pace"]["count"]))
                time.sleep(1)
            took = time.time() - t0
            assert j["status"] == "done", j
            assert list(store.glob("videos/*/versions/*/film.mp4")) or list(store.rglob("film.mp4")), "no MP4"
            known = [s for s in said if s[2] is not None]
            assert known, f"film {turn} never said how long it takes: {said[::4]}"
            half = min(known, key=lambda s: abs(s[0] - took / 2))
            print(f"OK film {turn}: {took:.0f} s. Halfway it said {half[2]} s left, it was {took - half[0]:.0f} s ({half[3]}, {half[4]})")
            assert turn == 1 or abs(half[2] - (took - half[0])) <= max(4, took * .25), f"the time left is a guess, not a measure (after s, %, left s, by, count): {said}"

        t0 = time.time()
        again = subprocess.run([exe, "--no-browser"], env=env, timeout=120)
        assert again.returncode == 0 and p.poll() is None, "a second start has to open the first and leave"
        print(f"OK a second start leaves after {time.time() - t0:.0f} s, the first goes on")

        try:
            from PIL import ImageGrab
            ImageGrab.grab().save("desktop.png")
        except Exception as e:
            print(f"no picture of the desktop: {type(e).__name__}")

        assert call("/api/quit", {})[0] == 403, "anybody could stop it"
        token = json.loads((store / "run.json").read_text("utf-8"))["token"]
        assert call("/api/quit", {}, {"X-Run-Token": token})[1] == {"ok": True}
        p.wait(40)
        print("OK stopped cleanly")
        return 0
    finally:
        if p.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
        log = store / "netiedeck.log"
        print("---- log\n" + (log.read_text("utf-8")[-3000:] if log.is_file() else "none"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
