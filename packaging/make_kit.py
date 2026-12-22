"""One zip for every colleague: the exe, the deck types and company pages, an invented project to try, and the guide.

    python packaging/make_kit.py --exe NetieDeck.exe [--templates SEED] [--contributions FOLDER] -o NetieDeck-Kit.zip

--contributions is where the zips that colleagues gave back lie (a folder on D:, the BIWIN drive or the NAS): they are merged into the
pack. The company pages (--templates, from `kb_polish export`) are not in the repo, so a kit that holds them is only for colleagues.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    from deck_engine.studio.cases import share, simulate
    ap = argparse.ArgumentParser(prog="make_kit")
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--templates", type=Path)
    ap.add_argument("--contributions", type=Path)
    ap.add_argument("--sample-seed", type=int, default=42)
    ap.add_argument("-o", "--out", type=Path, default=Path("NetieDeck-Kit.zip"))
    a = ap.parse_args(argv)
    if not a.exe.is_file() or a.exe.stat().st_size < 1_000_000:
        print(f"no exe at {a.exe}")
        return 1
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        empty = t / "in"
        empty.mkdir()
        rep = share.merge(a.contributions if a.contributions and a.contributions.is_dir() else empty, t / "pack.zip", templates=a.templates, log=lambda x: None)
        got = share.install(t / "try", (t / "pack.zip").read_bytes())          # the pack has to install on an empty computer
        if a.templates and not got["templates"]:
            print("the company pages did not arrive in the pack")
            return 1
        tmp = a.out.with_suffix(".part")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(a.exe, "NetieDeck/NetieDeck.exe", zipfile.ZIP_STORED)
            z.write(t / "pack.zip", f"NetieDeck/cases-pack-{rep['version']}.zip", zipfile.ZIP_STORED)
            z.writestr("NetieDeck/使用说明.txt", "\ufeff" + (ROOT / "packaging/kit/guide-zh.txt").read_text("utf-8").replace("\n", "\r\n"))
            for n, b in simulate.papers(simulate.make(a.sample_seed), 3).items():
                z.writestr(f"NetieDeck/示例资料（虚构）/{n}", b)
        tmp.replace(a.out)
    h = hashlib.sha256(a.out.read_bytes()).hexdigest()
    print(json.dumps({"kit": str(a.out), "mb": round(a.out.stat().st_size / 1e6, 1), "sha256": h, "pack": rep["version"], "contributions": rep["files"], "types": rep["kinds"], "refused": rep["refused"], "company_pages": got["templates"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
