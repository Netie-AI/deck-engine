"""From the source to the zip for colleagues in one command, on the Windows laptop that builds it.

    python packaging/release.py [--templates SEED] [--skip-build]     -> dist/DeckStudio.exe, dist/DeckStudio-Kit.zip, dist/release.json

Order: clean source, build, the built exe tests itself, every example and guide, the kit. The first step that fails stops the rest and
says why. --templates adds the company pages; such a kit is for colleagues only and never leaves the company."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIN = os.name == "nt"


def shell() -> str:
    """The sh that comes with Git: packaging/build.sh is the one list of what goes into the exe."""
    places = [shutil.which("sh"), *(str(Path(os.environ.get(k, "")) / "Git/bin/sh.exe") for k in ("ProgramFiles", "LOCALAPPDATA"))]
    git = shutil.which("git")
    if git:
        places.append(str(Path(git).resolve().parents[1] / "bin" / "sh.exe"))
    got = next((p for p in places if p and Path(p).is_file()), None)
    if not got:
        raise SystemExit("no sh found: install Git for Windows")
    return got


def step(name: str, *cmd, env=None) -> float:
    print(f"== {name}", flush=True)
    t = time.time()
    if (rc := subprocess.run([str(c) for c in cmd], cwd=ROOT, env={**os.environ, **(env or {})}).returncode):
        raise SystemExit(f"STOPPED at {name} (exit {rc}). Nothing was released.")
    return round(time.time() - t)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="release")
    ap.add_argument("--templates", type=Path)
    ap.add_argument("--skip-build", action="store_true", help="use the exe that is in dist")
    a = ap.parse_args(argv)
    dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    if dirty:
        raise SystemExit(f"the source has changes that are not committed, so nobody could make this exe again:\n{dirty[:600]}")
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    exe, share, kit, took = ROOT / "dist" / ("DeckStudio.exe" if WIN else "DeckStudio"), ROOT / "out" / "Deck-Studio-Share", ROOT / "dist" / "DeckStudio-Kit.zip", {}
    if not a.skip_build:
        need = ["pyinstaller==6.11.1", *(["pystray==0.19.5"] if WIN else [])]
        took["packages"] = step("packages", sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt", *need)
        took["build"] = step("build the exe", shell(), "packaging/build.sh", env={"SEP": ";" if WIN else ":", "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]})
    report = ROOT / "selftest.txt"
    report.unlink(missing_ok=True)
    took["selftest"] = step("the exe tests itself", exe, "--selftest")
    said = report.read_text("utf-8", errors="replace") if report.is_file() else ""
    if WIN and "OK Deck Studio" not in said:                    # the windowed exe has no console: what it says is in the file
        raise SystemExit(f"STOPPED: the exe did not say OK\n{said[-800:]}")
    took["examples"] = step("examples and guides", sys.executable, "packaging/share.py", "-o", share)
    took["kit"] = step("the kit", sys.executable, "packaging/make_kit.py", "--exe", exe, "--share", share, *(["--templates", a.templates] if a.templates else []), "-o", kit)
    out = {"commit": commit, "exe": str(exe), "exe_mb": round(exe.stat().st_size / 1e6), "kit": str(kit), "kit_mb": round(kit.stat().st_size / 1e6),
           "kit_sha256": hashlib.sha256(kit.read_bytes()).hexdigest(), "company_pages": bool(a.templates), "seconds": took}
    (ROOT / "dist" / "release.json").write_text(json.dumps(out, indent=1), "utf-8")
    print("RELEASED", json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
