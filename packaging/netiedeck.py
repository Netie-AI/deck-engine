"""NetieDeck: Deck Studio as one Windows program. Double-click, the studio opens in the browser.

- Binds 127.0.0.1 only (law 3). A second double-click opens the running studio instead of a second copy.
- Uses the Chrome or Edge already on the computer to render; nothing is downloaded.
- Models are set in the studio's Settings page (providers and keys), no env file to edit.
- Close this window to stop the studio. Decks and settings stay in %USERPROFILE%\\.deck-studio.

NetieDeck.exe --merge D:\\back   owner: every give-back zip under that folder becomes one cases-pack for everyone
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
    app = c.post("/api/app/ready/erp", json={"lang": "en", "rows": True})
    assert app.status_code == 200, app.text[:300]
    run = f"/api/app/versions/{app.json()['version']}"
    assert app.json()["score"] == 100 and c.get(f"{run}/run/").status_code == 200, app.json()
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
    print(f"OK NetieDeck: {len(info['packs'])} packs, providers page ok, rendered {pptx.name} "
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
    """A newer signed NetieDeck.exe on the company server is swapped in for the next start (never blocks the start)."""
    if not getattr(sys, "frozen", False) or not os.environ.get("DECK_STUDIO_KB_PACK_URL"):
        return
    try:
        from deck_engine.studio import kb_pack
        r = kb_pack.app_update(Path(sys.executable), kb_pack.build_version())
        if r.get("changed"):
            print(f"NetieDeck {r['version']} downloaded. It starts next time you open NetieDeck.")
    except Exception as e:  # offline or a bad download: keep working on this version
        print(f"App update skipped: {type(e).__name__}")


def main() -> int:
    _site_config()
    ap = argparse.ArgumentParser(prog="NetieDeck")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--merge", metavar="FOLDER", help="owner: merge the zips colleagues gave back into a new cases-pack")
    ap.add_argument("--port", type=int)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.merge:
        from deck_engine.studio.cases import share
        return share.main(["merge", a.merge])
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
    _self_update()
    if os.name == "nt":
        os.system("title NetieDeck - Deck Studio (close this window to stop)")
    print(f"NetieDeck: Deck Studio on http://127.0.0.1:{port}/")
    print("Keep this window open while you work. Close it to stop the studio.")
    print("First time: click the model button at the bottom left to add your model provider.")
    if os.environ.get("DECK_STUDIO_KB_PACK_URL"):
        print(f"Shared templates: kept up to date from {os.environ['DECK_STUDIO_KB_PACK_URL']}")
    else:
        print("Shared templates: put kb-pack-*.zip next to this exe or in Downloads; it is imported on start.")
    from deck_engine.studio import app as studio
    try:
        from deck_engine.studio.cases import share
        share.install_once(studio.STORE, Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent)
    except Exception as e:      # a bad pack never stops the studio
        print(f"Deck type pack skipped: {type(e).__name__}: {e}")
    try:
        studio.serve(port=port, open_browser=not a.no_browser)
    except Exception as e:  # never vanish without a word
        print(f"Deck Studio stopped: {type(e).__name__}: {e}")
        input("Press Enter to close.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
