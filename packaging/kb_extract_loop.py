"""Run kb_extract over a Huawei-KB hub store, forever, in time-boxed rounds (the NAS container).

The hub keeps each upload as store/<staff>/<date>/<stem>/<stem>.<ext> next to its own outputs
(<stem>.md, <stem>.pages/, <stem>.tpl/, <stem>.tuomin.pptx, ...). Only the original goes in:
a file whose stem is its folder name, with an office or picture extension, never *.tuomin.*.

    python packaging/kb_extract_loop.py --store /src --out /out [--budget 1500] [--sleep 3600] [--once]

Each round: list originals, run kb_extract on them (it skips pages it already did), write
/out/loop-status.json, then sleep. A round that fails is logged and retried next round.
Standard library only; kb_extract itself needs LibreOffice and pdftoppm for page pictures.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

EXT = {".pptx", ".pptm", ".pdf", ".docx", ".xlsx", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
OUTPUT_DIR_SUFFIX = (".pages", ".tpl", ".tuomin")


def originals(store: Path) -> list[Path]:
    """Upload originals only: stem equals the item folder name (or the folder is name-N for a repeat)."""
    out = []
    for f in sorted(store.rglob("*")):
        if not f.is_file() or f.suffix.lower() not in EXT:
            continue
        if any(p.endswith(OUTPUT_DIR_SUFFIX) for p in f.parent.parts) or ".tuomin." in f.name:
            continue
        folder = f.parent.name
        if f.stem == folder or folder.rsplit("-", 1)[0] == f.stem:
            out.append(f)
    return out


def round_once(store: Path, out: Path, budget: float, batch: int, work: str = "") -> dict:
    files = originals(store)
    t0 = time.time()
    status = {"started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "originals": len(files), "batches": 0, "errors": 0}
    for i in range(0, len(files), batch):
        left = budget - (time.time() - t0)
        if left < 60:
            status["stopped"] = "budget"
            break
        cmd = [sys.executable, "-m", "deck_engine.studio.kb_extract", "run", *map(str, files[i:i + batch]),
               "--out", str(out), "--set", "huawei-kb", "--budget", str(int(left))] + (["--work", work] if work else [])
        r = subprocess.run(cmd, capture_output=True, text=True)
        status["batches"] += 1
        if r.returncode != 0:
            status["errors"] += 1
            print(f"batch {i // batch + 1} failed: {r.stderr.strip()[-400:]}", flush=True)
    status["seconds"] = round(time.time() - t0)
    rep = subprocess.run([sys.executable, "-m", "deck_engine.studio.kb_extract", "report", "--out", str(out)],
                         capture_output=True, text=True)
    try:
        status["report"] = json.loads(rep.stdout)
    except ValueError:
        status["report_error"] = (rep.stderr or rep.stdout)[-300:]
    hs = subprocess.run([sys.executable, "-m", "deck_engine.studio.house_style", "--bundle", str(out),
                         "--out", str(out / "house-style")], capture_output=True, text=True)
    status["house_style"] = "ok" if hs.returncode == 0 else (hs.stderr or hs.stdout)[-300:]
    if os.environ.get("KB_VISION_URL"):
        cap = subprocess.run([sys.executable, "-m", "deck_engine.studio.kb_caption", "run", "--bundle", str(out),
                              "--budget", str(int(min(900, budget)))], capture_output=True, text=True)
        try:
            status["captions"] = json.loads(cap.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            status["captions"] = {"error": (cap.stderr or cap.stdout)[-300:]}
    (out / "loop-status.json").write_text(json.dumps(status, ensure_ascii=False, indent=1), "utf-8")
    return status


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--budget", type=float, default=1500)
    ap.add_argument("--sleep", type=float, default=3600)
    ap.add_argument("--batch", type=int, default=25)
    ap.add_argument("--work", default="", help="scratch folder (LibreOffice profile, PDFs); default <out>-work")
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args(argv)
    store, out = Path(a.store), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            s = round_once(store, out, a.budget, a.batch, a.work)
            print(json.dumps({k: v for k, v in s.items() if k != "report"}), flush=True)
            unfinished = s.get("stopped") == "budget"
        except Exception as e:   # one bad round never stops the service
            print(f"round failed: {type(e).__name__}: {e}", flush=True)
            unfinished = False
        if a.once:
            return 0
        time.sleep(60 if unfinished else a.sleep)


if __name__ == "__main__":
    raise SystemExit(main())
