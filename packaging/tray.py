"""Deck Studio without a window: an icon next to the clock, so that nobody closes the studio by accident while it works.

The icon says how far the work is (its tooltip, and a ring around it). A double click opens the page. Quit asks first when
something is still being made. A second start opens the page of the one that runs; a newer DeckStudio.exe takes over from an
older one. Only Windows has this; everything that can be tested without Windows is a plain function.
"""
from __future__ import annotations

import json
import os
import secrets
import sys
import threading
import time
import urllib.request
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def zh() -> bool:
    try:
        import ctypes
        return (ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0xFF) == 0x04
    except Exception:
        return True


def T(en: str, cn: str) -> str:
    return cn if zh() else en


def ask(text: str, yes_no: bool = False) -> bool:
    """A message box. Without a console it is the only way to say something."""
    if os.name != "nt":
        print(text)
        return True
    import ctypes
    return ctypes.windll.user32.MessageBoxW(None, text, "Deck Studio", (0x24 if yes_no else 0x40) | 0x10000 | 0x40000) in (1, 6)


# ---------------------------------------------------------------- one studio at a time

def _run_file(store: Path) -> Path:
    return store / "run.json"


def note(store: Path, port: int, version: str) -> str:
    """Who runs now, for the next start. The token lets only a program of this user ask it to stop."""
    token = secrets.token_urlsafe(24)
    store.mkdir(parents=True, exist_ok=True)
    _run_file(store).write_text(json.dumps({"port": port, "version": version, "token": token, "pid": os.getpid()}), "utf-8")
    return token


def running(store: Path) -> dict:
    try:
        return json.loads(_run_file(store).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def take_over(store: Path, port: int, version: str) -> str:
    """What to do with the studio found on `port`: "open" its page; "start" here, the older one has stopped; "busy", the older
    one is still making something; "old", it is from before the icon and has to be closed by hand."""
    old = running(store)
    if version != "dev" and old.get("port") != port:
        return "old"                    # from before the icon: a black window that only its owner can close
    if old.get("port") != port or not old.get("token") or "dev" in (version, old.get("version")) or str(old.get("version")) >= version:
        return "open"
    try:
        rq = urllib.request.Request(f"http://127.0.0.1:{port}/api/quit", method="POST", data=b"{}", headers={"X-Run-Token": old["token"], "Content-Type": "application/json"})
        got = json.loads(urllib.request.urlopen(rq, timeout=5).read())
    except Exception:
        return "open"
    if not got.get("ok"):
        return "busy"
    for _ in range(40):
        time.sleep(.25)
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/info", timeout=1)
        except Exception:
            return "start"
    return "open"


def add_quit(app, token: str, jobs, stop) -> None:
    """POST /api/quit for the next Deck Studio. It needs the token of run.json, so no web page can call it."""
    @app.post("/api/quit", include_in_schema=False)
    def quit_(request: Request):
        if not secrets.compare_digest(request.headers.get("x-run-token") or "", token):
            return JSONResponse(status_code=403, content={"error": "not allowed"})
        if jobs():
            return {"ok": False, "running": len(jobs())}
        threading.Timer(.3, stop).start()
        return {"ok": True}


# ---------------------------------------------------------------- what the icon says

NAMES = {"chat": ("Chat", "对话"), "deck": ("Slides", "胶片"), "doc": ("Document", "文档"), "workbook": ("Workbook", "表格"), "app": ("App", "应用"),
         "media": ("Poster and video", "海报和视频"), "film": ("Film", "短片"), "cases": ("Project deck", "项目胶片"), "same": ("Same format", "同格式"), "setup": ("Film tool", "短片工具")}


def left_text(s: float | None, cn: bool) -> str:
    if s is None:
        return ""
    s = max(1, round(s))
    if s < 60:
        return f"约 {s} 秒" if cn else f"about {s} s left"
    return f"约 {round(s / 60)} 分钟" if cn else f"about {round(s / 60)} min left"


def line(jobs: list[dict], cn: bool) -> str:
    """The tooltip (Windows shows at most 127 characters)."""
    if not jobs:
        return "Deck Studio：开着，没有在做的事" if cn else "Deck Studio is running. Nothing is being made"
    j = jobs[0]
    p = j.get("pace") or {}
    out = NAMES.get(j["engine"], NAMES["deck"])[1 if cn else 0] + (f" {p['pct']:.0f}%" if p.get("pct") is not None else ("：正在做" if cn else ": working"))
    t = left_text(p.get("left"), cn)
    more = (f"（还有 {len(jobs) - 1} 件）" if cn else f" (+{len(jobs) - 1})") if len(jobs) > 1 else ""
    return (out + (f" · {t}" if t else "") + more)[:120]


def picture(pct: float | None, busy: bool, turn: float = 0):
    """The icon: the mark of the studio, and a ring that fills while something is made."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if busy:
        d.ellipse((4, 4, 252, 252), fill=(255, 255, 255, 255))
        a, b = (-90, -90 + 3.6 * max(4, pct)) if pct is not None else (turn, turn + 100)
        d.arc((8, 8, 248, 248), 0, 360, fill=(232, 194, 177, 255), width=36)
        d.arc((8, 8, 248, 248), a, b, fill=(193, 95, 60, 255), width=36)
        box, w = (70, 82, 186, 174), 14
    else:
        d.rounded_rectangle((8, 8, 248, 248), 60, fill=(193, 95, 60, 255))
        box, w = (60, 72, 196, 184), 20
    ink = (31, 28, 24, 255) if busy else (255, 255, 255, 255)
    x0, y0, x1, y1 = box
    for i, frac in enumerate((1, .72, .86)):
        y = y0 + (y1 - y0) * (i + .5) / 3
        d.rounded_rectangle((x0, y - w / 2, x0 + (x1 - x0) * frac, y + w / 2), w / 2, fill=(193, 95, 60, 255) if i == 1 and busy else ink)
    return im.resize((64, 64), Image.LANCZOS)


# ---------------------------------------------------------------- with Windows

def autostart(set_to: bool | None = None) -> bool:
    """Start with Windows, for this user only (HKCU, no admin rights). Off until the person ticks it."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if set_to is True:
            winreg.SetValueEx(k, "NetieDeck", 0, winreg.REG_SZ, f'"{sys.executable}" --no-browser')
        elif set_to is False:
            try:
                winreg.DeleteValue(k, "NetieDeck")
            except FileNotFoundError:
                pass
        try:
            return str(winreg.QueryValueEx(k, "NetieDeck")[0]).startswith(f'"{sys.executable}"')
        except FileNotFoundError:
            return False


def follow() -> None:
    """Starting with Windows was ticked for an earlier file (Downloads has a new one every time): the newest one takes the place."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "NetieDeck")
    except OSError:
        return
    if not autostart():
        autostart(True)


def stay_awake(on: bool) -> None:
    """The computer does not fall asleep in the middle of a job (the screen may)."""
    import ctypes
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)


def run(jobs, stop, log: Path, open_page, looking=lambda: False, alive=lambda: True) -> None:
    """The icon, until the person quits or the server has stopped (a newer Deck Studio took over). Blocks; the server runs in its own thread."""
    import pystray
    M = pystray.MenuItem

    def leave(icon, _=None):
        n = len(jobs())
        if n and not ask(T(f"{n} job(s) are still being made. Quit and lose them?", f"还有 {n} 件事没做完。现在退出就没有了，确定退出吗？"), True):
            return
        stop()
        icon.stop()
    icon = pystray.Icon("Deck Studio", picture(None, False), line([], zh()), menu=pystray.Menu(
        M(T("Open Deck Studio", "打开 Deck Studio"), lambda *_: open_page(), default=True),
        M(lambda _: line(jobs(), zh()), None, enabled=False),
        pystray.Menu.SEPARATOR,
        M(T("Start with Windows", "开机自动启动"), lambda *_: autostart(not autostart()), checked=lambda _: autostart()),
        M(T("Show the log", "查看日志"), lambda *_: os.startfile(log)),
        M(T("Quit", "退出"), leave)))

    def watch():
        was, turn, shown, awake = 0, 0, None, False
        while icon.visible or not shown:
            if not alive():
                icon.stop()
                return
            now = jobs()
            pct = (now[0].get("pace") or {}).get("pct") if now else None
            key = (bool(now), None if pct is None else int(pct / 4), turn if now and pct is None else 0)
            try:
                if key != shown:
                    icon.icon, shown = picture(pct, bool(now), turn), key
                if icon.title != (t := line(now, zh())):
                    icon.title = t
                if was and not now and not looking():
                    icon.notify(T("Ready. Click the icon to open it.", "做好了，点图标打开。"), "Deck Studio")
                if awake != bool(now):
                    awake = bool(now)
                    stay_awake(awake)
            except Exception as e:                  # an icon that cannot be drawn never stops the studio
                print(f"tray: {type(e).__name__}: {e}")
            was, turn = len(now), (turn + 40) % 360
            time.sleep(1)

    def ready(i):
        i.visible = True
        threading.Thread(target=watch, daemon=True, name="tray").start()
        i.notify(T("Deck Studio runs here, next to the clock. Closing the browser does not stop it.", "Deck Studio 在这里运行（时钟旁边）。关掉浏览器它也不会停。"), "Deck Studio")
    icon.run(setup=ready)
