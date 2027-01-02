"""Deck Studio as one Windows program. Double-click, the studio opens in the browser.

- Binds 127.0.0.1 only (law 3). A second double-click opens the running studio instead of a second copy.
- Uses the Chrome or Edge already on the computer to render; nothing is downloaded.
- Models are set in the studio's Settings page (providers and keys), no env file to edit.
- On Windows it has no window: an icon next to the clock (tray.py) says how far the work is, and Quit in its menu stops it.
  What it prints is in %USERPROFILE%\\.deck-studio\\netiedeck.log. Decks and settings stay in %USERPROFILE%\\.deck-studio.
- Films need ffmpeg: it is fetched once in the background, 31 MB (media_engine/getff.py).

DeckStudio.exe --merge D:\\back   owner: every give-back zip under that folder becomes one cases-pack for everyone
DeckStudio.exe --selftest   start the app in memory, check its pages, render a 2-slide deck to PPTX, exit 0 when all good
                           (what it says is in selftest.txt in the folder it was started from)
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
if os.name == "nt" and FROZEN:
    # No console of its own: without this every small program it starts (node, ffmpeg, powershell) would flash a black window.
    # It stands before asyncio is imported, which makes its own class from this one.
    class _Quiet(subprocess.Popen):
        def __init__(self, *a, **k):
            k["creationflags"] = k.get("creationflags", 0) | 0x08000000
            super().__init__(*a, **k)
    subprocess.Popen = _Quiet
if not FROZEN:   # run from a checkout: python packaging/netiedeck.py
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
PORTS = range(8795, 8815)


def _say_to(path: Path) -> None:
    """Everything that is printed goes to a file: a program without a console has nowhere else to say it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.stat().st_size > 2_000_000:
        path.replace(path.with_suffix(".old.log"))
    sys.stdout = sys.stderr = open(path, "a", encoding="utf-8", buffering=1)


def _word_templates() -> None:
    """python-docx opens docx/parts/../templates; in the one file the folder parts does not exist, and only Windows does not mind."""
    base = Path(getattr(sys, "_MEIPASS", "") or "/nowhere") / "docx"
    if (base / "templates").is_dir():
        (base / "parts").mkdir(exist_ok=True)


def _splash_off() -> None:
    try:
        import pyi_splash
        pyi_splash.close()
    except Exception:           # not in this build
        pass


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
    print("selftest start", flush=True)
    os.environ.setdefault("DECK_STUDIO_PREWARM", "0")
    store = Path(tempfile.mkdtemp(prefix="netiedeck-selftest-"))
    os.environ["DECK_STUDIO_STORE"] = str(store)
    os.environ["DECK_STUDIO_ENV"] = "off"
    from fastapi.testclient import TestClient
    from deck_engine.studio import app as studio
    from deck_engine.studio.dsh_plugin import mcp as dsh_mcp
    from deck_engine.studio.dsh_plugin.install import bundled
    assert bundled()["skill"] and bundled()["cmd"], "dsh plugin data missing from the exe"
    init = dsh_mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                           "params": {"protocolVersion": dsh_mcp.PROTOCOL}})
    assert init["result"]["protocolVersion"] == dsh_mcp.PROTOCOL
    listed = dsh_mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    mcp_names = {t["name"] for t in listed["result"]["tools"]}
    assert "deck_build" in mcp_names and "deck_edit" in mcp_names
    print(f"OK dsh-mcp: {len(mcp_names)} tools, skill bundled")
    c = TestClient(studio.create_app())
    info = c.get("/api/info").json()
    assert info["packs"], "no style packs bundled"
    prov = c.get("/api/providers").json()
    assert {p["kind"] for p in prov["providers"]} == {"ascend", "deepseek", "qwen", "custom"}
    assert c.get("/").status_code == 200 and "Deck Studio" in c.get("/").text
    home = c.get("/api/work").json()                    # the front page with its examples, skills and pages
    assert len(home["demos"]) >= 7, "examples missing"
    d = c.post(f"/api/work/demos/{home['demos'][0]['id']}").json()
    assert d["files"] and c.get("/static/work.js").status_code == 200 and c.get("/static/work.css").status_code == 200
    from deck_engine.studio import skillbook
    assert len(skillbook.all(store)) >= 10, "skills missing"
    print(f"OK front page: {len(home['demos'])} examples, {len(skillbook.all(store))} skills")
    # ready-made apps, the playbook, finished files and marks: everything they are made of is in the exe
    import base64
    import io as _io
    import time as _time
    import zipfile
    from PIL import Image as _Image
    assert len(c.get("/api/app/ready").json()["apps"]) >= 14 and c.get("/app/static/ready/erp-en.jpg").status_code == 200, "ready-made apps missing"
    def _erp():
        got = c.post("/api/app/ready/erp", json={"lang": "en", "rows": True})
        assert got.status_code == 200, got.text[:300]
        return got

    def _erp_issues(got):
        rep = c.get(f"/api/app/versions/{got.json()['version']}/report.json").json()
        bad = [x for x in (rep.get("issues") or []) if x.get("severity") in ("fail", "warn")]
        for x in bad:
            print(f"ERP {x.get('severity')}: {x.get('rule')}: {x.get('msg')}", flush=True)
        return bad

    app = _erp()
    if app.json().get("score") != 100:          # the assertion used to print only the score, so CI never named the fail
        _erp_issues(app)
        print("ERP was not 100, building it once more", flush=True)
        app = _erp()
        if app.json().get("score") != 100:
            _erp_issues(app)
    run = f"/api/app/versions/{app.json()['version']}"
    bad = [] if app.json().get("score") == 100 else _erp_issues(app)
    assert app.json()["score"] == 100 and c.get(f"{run}/run/").status_code == 200, (app.json(), bad)
    tables = [t["name"] if isinstance(t, dict) else t for t in c.get(f"{run}/run/api/spec").json()["tables"]]
    rows = c.get(f"{run}/run/api/t/{tables[0]}").json()
    assert rows.get("rows"), f"the app opens but table {tables[0]} is empty: {str(rows)[:200]}"
    assert any(n.endswith("/server.py") for n in zipfile.ZipFile(_io.BytesIO(c.get(f"{run}/app.zip").content)).namelist()), "the downloaded app cannot start"
    play = c.get("/api/work/playbook").json()
    assert len(play["cases"]) >= 25 and play["guide"] and c.get("/api/work/playbook/pack.zip").content[:2] == b"PK", "playbook missing"
    done = [x["id"] for x in play["cases"] if x["finished"]]
    for case in done:
        r = c.post(f"/api/work/playbook/{case}/finished")
        assert r.status_code == 200, (case, r.text[:300])
        while (j := c.get(f"/api/work/jobs/{r.json()['job']}").json())["state"] == "running":
            _time.sleep(.5)
        assert j["state"] == "done", (case, j)
    for x in home["demos"]:
        r = c.post(f"/api/work/demos/{x['id']}")
        assert r.status_code == 200, (x["id"], r.text[:300])
    books = c.get("/api/workbook/examples").json()
    for x in books:
        r = c.post(f"/api/workbook/examples/{x['id']}")
        assert r.status_code == 200, (x["id"], r.text[:300])
    b = _io.BytesIO()
    _Image.new("RGB", (800, 500), "#DDE3E8").save(b, "PNG")
    r = c.post("/api/annotate/pptx", json={"image": "data:image/png;base64," + base64.b64encode(b.getvalue()).decode(), "marks": [{"shape": "circle", "at": [.4, .4, .1, .1], "label": "PDU-A breaker 12"}], "lang": "en"})
    assert r.content[:2] == b"PK", r.text[:300]
    print(f"OK playbook: {len(play['cases'])} cases, an ERP opened, {len(done)} finished files, {len(books)} workbook examples, a marked picture")
    # the Film part of Media: its page, looks and example plans are in the exe (ffmpeg is not)
    film = c.get("/api/video/info").json()
    assert film["looks"] and c.get("/video/").status_code == 200 and c.get("/video/static/vidstudio.js").status_code == 200
    assert c.post("/api/video/script/check", json={"brief": "Safety week\nHelmets on"}).json()["ok"], "film looks missing from the build"
    from deck_engine import engine
    from deck_engine.studio.app import EXAMPLES
    spec = json.loads((EXAMPLES / "retail-board.json").read_text("utf-8"))   # fictional data, 2 slides, chart
    out = store / "out"
    res = engine.render(spec, formats=("pptx",), out_dir=out)
    pptx = next(out.glob("*.pptx"), None)
    assert pptx and pptx.stat().st_size > 10_000, "no PPTX written"
    rep = res["report"]
    from deck_engine.studio import hub, kb_pack
    assert hub.SIGNER, "cryptography missing: shared KB packs could not be checked"
    assert kb_pack.status(store)["version"] is None
    # project decks: an invented project's papers in, its deck out, with no model
    from deck_engine.studio.cases import desk, simulate
    k = next(x for x in desk.kinds(store) if x["id"] == "dtrb")
    pid = desk.new_project(store, "selftest", k["id"])["id"]
    for name, blob in simulate.papers(simulate.make(1), 1).items():
        desk.add_file(store, pid, name, blob)
    # any file: a scanned page is read, a phone photo and a graph are taken, a zip is opened
    import io
    import zipfile
    from PIL import Image, ImageDraw, ImageFont
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    scan = Image.new("RGB", (1500, 700), "white")
    for i, t in enumerate(("SITE SURVEY (fictional)", "Rack power limit: 15 kW", "Floor load limit: 1500 kg/m2")):
        ImageDraw.Draw(scan).text((90, 90 + i * 170), t, fill="black", font=ImageFont.load_default(64))
    wb = Workbook()
    ws = wb.active
    for row in (("room", "load (kW)"), ("A", 11), ("B", 22), ("C", 33)):
        ws.append(row)
    ch = BarChart()
    ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=4), titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=1, min_row=2, max_row=4))
    ws.add_chart(ch, "E2")
    pdf, book, heic, z = io.BytesIO(), io.BytesIO(), io.BytesIO(), io.BytesIO()
    scan.save(pdf, "PDF", resolution=150)
    wb.save(book)
    import pillow_heif
    pillow_heif.register_heif_opener()
    Image.effect_noise((900, 600), 90).convert("RGB").save(heic, "HEIF")
    with zipfile.ZipFile(z, "w") as f:
        for n, b in (("scan.pdf", pdf), ("load.xlsx", book), ("room.heic", heic)):
            f.writestr(n, b.getvalue())
    r = desk.add_file(store, pid, "extra.zip", z.getvalue())
    assert len(r["files"]) == 3 and not r["skipped"], f"zip: {r}"
    got = {f["name"]: f for f in desk.view(store, pid)["files"]}
    assert got["scan.pdf"]["note"] == "ocr", f"a scan was not read on this computer: {got['scan.pdf']}"
    made = desk.make(store, pid)
    assert made["report"]["pictures"]["used"] >= 3 and not made["report"]["pictures"]["left"], f"pictures: {made['report']['pictures']}"
    print(f"OK any file: scan read, zip opened, {made['report']['pictures']['used']} graphs and pictures on slides")
    assert made["slides"] >= 15 and not made["report"]["fails"], f"project deck: {made['report']['fails'][:3]}"
    assert c.get("/cases/").status_code == 200 and "教它一种新的胶片" in c.get("/cases/").text
    print(f"OK project deck: {made['slides']} slides from invented papers, layout checks passed")
    print(f"OK Deck Studio: {len(info['packs'])} packs, providers page ok, rendered {pptx.name} "
          f"({pptx.stat().st_size // 1024} KB, {len(rep.get('slides', []))} slides, fails {rep.get('fails', '?')})")
    return 0


def _site_config():
    """netiedeck.json next to the exe (put there by IT or the download page): the company's KB pack server and any
    other DECK_STUDIO_* defaults, for example {"DECK_STUDIO_KB_PACK_URL": "http://10.1.2.3/kb"}. The user's own
    environment wins. Keys are never read from this file."""
    os.environ.setdefault("DECK_STUDIO_KB_PACK", "1")
    here = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    for f in (here / "netiedeck.json", Path.home() / ".deck-studio" / "netiedeck.json"):
        try:
            cfg = json.loads(f.read_text("utf-8"))
        except (OSError, ValueError):
            continue
        for k, v in cfg.items():
            if k.startswith("DECK_STUDIO_") and not k.endswith(("_KEY", "_TOKEN")) and isinstance(v, str):
                os.environ.setdefault(k, v)
        print(f"Settings from {f}")
        break


def _self_update():
    """A newer signed DeckStudio.exe on the company server is swapped in for the next start (never blocks the start)."""
    if not getattr(sys, "frozen", False) or not os.environ.get("DECK_STUDIO_KB_PACK_URL"):
        return
    try:
        from deck_engine.studio import kb_pack
        r = kb_pack.app_update(Path(sys.executable), kb_pack.build_version())
        if r.get("changed"):
            print(f"Deck Studio {r['version']} downloaded. It starts next time you open Deck Studio.")
    except Exception as e:  # offline or a bad download: keep working on this version
        print(f"App update skipped: {type(e).__name__}")


def main() -> int:
    _site_config()
    _word_templates()
    if "--dsh-mcp" in sys.argv:
        from deck_engine.studio.dsh_plugin.mcp import main as mcp_main
        return mcp_main()
    if "--dsh-install" in sys.argv:
        from deck_engine.studio.dsh_plugin.install import main as dsh_main
        extra = [x for x in sys.argv[1:] if x != "--dsh-install"]
        return dsh_main(["install", *extra])
    ap = argparse.ArgumentParser(prog="DeckStudio")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--merge", metavar="FOLDER", help="owner: merge the zips colleagues gave back into a new cases-pack")
    ap.add_argument("--port", type=int)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    tray_on = os.name == "nt" and FROZEN
    store = Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio")
    if a.selftest:
        p = Path("selftest.txt")
        p.write_text("selftest start\n", encoding="utf-8")
        if tray_on:
            _say_to(p)
        print("selftest start", flush=True)
        try:
            return selftest()
        except BaseException:
            import traceback
            msg = traceback.format_exc()
            print(msg, flush=True)
            try:
                p = Path("selftest.txt")
                was = p.read_text("utf-8") if p.is_file() else ""
                p.write_text(was + msg, encoding="utf-8")
            except Exception:
                pass
            return 1
        finally:
            _splash_off()
    if a.merge:
        _splash_off()
        from deck_engine.studio.cases import share
        return share.main(["merge", a.merge])
    import tray
    log = store / "netiedeck.log"
    if tray_on:
        _say_to(log)
        print(time.strftime("---- %Y-%m-%d %H:%M:%S start"))
    from deck_engine.studio import kb_pack
    version = kb_pack.build_version()
    page = lambda p: webbrowser.open(f"http://127.0.0.1:{p}/")          # noqa: E731
    for port in ([a.port] if a.port else PORTS):
        if _studio_at(port):
            what = tray.take_over(store, port, version if FROZEN else "dev")
            if what == "old":
                _splash_off()
                tray.ask(tray.T("An older Deck Studio is still open. Close its black window first, then press OK.", "还开着一个旧版 Deck Studio。请先关掉它的黑色窗口，再点确定。"))
                time.sleep(1)
                what = "open" if _studio_at(port) else "start"
            if what != "start":
                print(f"Deck Studio is already running: http://127.0.0.1:{port}/")
                _splash_off()
                if what == "busy":
                    tray.ask(tray.T("The older Deck Studio is still making something. Open this one again when it is done.", "旧版 Deck Studio 还在做东西。等它做完，再打开这个新版。"))
                if not a.no_browser:
                    page(port)
                time.sleep(2)
                return 0
        if _free(port):
            break
    else:
        _splash_off()
        tray.ask(tray.T("No free port between 8795 and 8814. Close another program and try again.", "8795 到 8814 端口都被占用了。关掉别的程序再试。"))
        return 1
    _self_update()
    os.environ.setdefault("DECK_STUDIO_GET_FFMPEG", "1" if FROZEN else "0")
    print(f"Deck Studio {version}: Deck Studio on http://127.0.0.1:{port}/")
    if os.environ.get("DECK_STUDIO_KB_PACK_URL"):
        print(f"Shared templates: kept up to date from {os.environ['DECK_STUDIO_KB_PACK_URL']}")
    else:
        print("Shared templates: put kb-pack-*.zip next to this exe or in Downloads; it is imported on start.")
    from deck_engine.studio import app as studio, pace
    try:
        from deck_engine.studio.cases import share
        share.install_once(studio.STORE, Path(sys.executable if FROZEN else __file__).resolve().parent)
    except Exception as e:      # a bad pack never stops the studio
        print(f"Deck type pack skipped: {type(e).__name__}: {e}")
    try:
        import uvicorn
        app = studio.create_app()
        # Quit must finish. uvicorn waits forever for open connections unless this timeout is set.
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", timeout_graceful_shutdown=8))

        def stop():
            server.should_exit = True
        tray.add_quit(app, tray.note(store, port, version), pace.now, stop)
        th = threading.Thread(target=server.run, daemon=True, name="studio")
        th.start()
        while th.is_alive() and not server.started:
            time.sleep(.1)
        _splash_off()
        if not server.started:
            raise RuntimeError(f"port {port} could not be opened")
        if not a.no_browser:
            page(port)
        if tray_on:
            tray.follow()
            try:
                tray.run(pace.now, stop, log, lambda: page(port), lambda: time.time() - pace.SEEN[0] < 6, th.is_alive)
            except Exception as e:              # no icon is no reason to stop, but the person has to know that it runs
                print(f"The icon could not be shown: {type(e).__name__}: {e}")
                tray.ask(tray.T(f"Deck Studio runs at http://127.0.0.1:{port}/, but its icon next to the clock could not be shown.", f"Deck Studio 已经打开：http://127.0.0.1:{port}/，但时钟旁边的图标没能显示。"))
        else:
            print("Press Ctrl+C to stop.")
        while th.is_alive():
            th.join(1)
    except KeyboardInterrupt:
        return 0
    except Exception as e:  # never vanish without a word
        print(f"Deck Studio stopped: {type(e).__name__}: {e}")
        _splash_off()
        tray.ask(tray.T(f"Deck Studio stopped: {e}\nThe log is {log}", f"Deck Studio 停下了：{e}\n日志在 {log}"))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
