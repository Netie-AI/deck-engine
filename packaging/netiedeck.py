"""NetieDeck: Deck Studio as one Windows program. Double-click, the studio opens in the browser.

- Binds 127.0.0.1 only (law 3). A second double-click opens the running studio instead of a second copy.
- Uses the Chrome or Edge already on the computer to render; nothing is downloaded.
- Models are set in the studio's Settings page (providers and keys), no env file to edit.
- Close this window to stop the studio. Decks and settings stay in %USERPROFILE%\\.deck-studio.

NetieDeck.exe --selftest   start the app in memory, check its pages, render a 2-slide deck to PPTX, exit 0 when all good
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import tempfile
import time
import urllib.request
import webbrowser
from pathlib import Path

if not getattr(sys, "frozen", False):   # run from a checkout: python packaging/netiedeck.py
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
PORTS = range(8795, 8815)


def _studio_at(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/info", timeout=1.5) as r:
            return "packs" in json.loads(r.read())
    except Exception:
        return False


def _free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def selftest() -> int:
    os.environ.setdefault("DECK_STUDIO_PREWARM", "0")
    store = Path(tempfile.mkdtemp(prefix="netiedeck-selftest-"))
    os.environ["DECK_STUDIO_STORE"] = str(store)
    os.environ["DECK_STUDIO_ENV"] = "off"
    from fastapi.testclient import TestClient
    from deck_engine.studio import app as studio
    c = TestClient(studio.create_app())
    info = c.get("/api/info").json()
    assert info["packs"], "no style packs bundled"
    prov = c.get("/api/providers").json()
    assert {p["kind"] for p in prov["providers"]} == {"ascend", "deepseek", "qwen", "custom"}
    assert c.get("/").status_code == 200 and "Deck Studio" in c.get("/").text
    from deck_engine import engine
    from deck_engine.studio.app import EXAMPLES
    spec = json.loads((EXAMPLES / "retail-board.json").read_text("utf-8"))   # fictional data, 2 slides, chart
    out = store / "out"
    res = engine.render(spec, formats=("pptx",), out_dir=out)
    pptx = next(out.glob("*.pptx"), None)
    assert pptx and pptx.stat().st_size > 10_000, "no PPTX written"
    rep = res["report"]
    print(f"OK NetieDeck: {len(info['packs'])} packs, providers page ok, rendered {pptx.name} "
          f"({pptx.stat().st_size // 1024} KB, {len(rep.get('slides', []))} slides, fails {rep.get('fails', '?')})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="NetieDeck")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--port", type=int)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    for port in ([a.port] if a.port else PORTS):
        if _studio_at(port):
            print(f"Deck Studio is already running: http://127.0.0.1:{port}/")
            if not a.no_browser:
                webbrowser.open(f"http://127.0.0.1:{port}/")
            time.sleep(2)
            return 0
        if _free(port):
            break
    else:
        print("No free port between 8795 and 8814. Close another program and try again.")
        input("Press Enter to close.")
        return 1
    if os.name == "nt":
        os.system("title NetieDeck - Deck Studio (close this window to stop)")
    print(f"NetieDeck: Deck Studio on http://127.0.0.1:{port}/")
    print("Keep this window open while you work. Close it to stop the studio.")
    print("First time: click the model button at the bottom left to add your model provider.")
    from deck_engine.studio import app as studio
    try:
        studio.serve(port=port, open_browser=not a.no_browser)
    except Exception as e:  # never vanish without a word
        print(f"Deck Studio stopped: {type(e).__name__}: {e}")
        input("Press Enter to close.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
