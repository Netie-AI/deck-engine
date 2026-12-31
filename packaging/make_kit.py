"""One zip for every colleague: the exe, the deck types and company pages, a picture book of the designs with their labels, the rules it works by,
invented papers to try, finished examples, and the guide.

    python packaging/make_kit.py --exe DeckStudio.exe [--templates SEED] [--contributions FOLDER] [--finished FOLDER] -o DeckStudio-Kit.zip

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
sys.path[:0] = [str(ROOT), str(ROOT / "packaging")]


def main(argv=None) -> int:
    from deck_engine.studio.cases import share, simulate
    ap = argparse.ArgumentParser(prog="make_kit")
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--templates", type=Path)
    ap.add_argument("--contributions", type=Path)
    ap.add_argument("--finished", type=Path, help="finished examples from invented papers (out.docx, out.xlsx, out.pptx per folder)")
    ap.add_argument("--share", type=Path, help="the folder packaging/share.py made: every example and guide, Chinese and English")
    ap.add_argument("--sample-seed", type=int, default=42)
    ap.add_argument("-o", "--out", type=Path, default=Path("DeckStudio-Kit.zip"))
    a = ap.parse_args(argv)
    if a.share and not (a.share / "index.html").is_file():
        print(f"no index.html in {a.share}: run packaging/share.py first")
        return 1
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
        import kit_extras as X
        rows = X.designs(a.templates) if a.templates else []
        if bad := X.private(rows):                      # a mail, a phone number, a staff number: nothing goes out
            print(f"private words in the page designs, no kit made: {len(bad)}")
            print("\n".join(b.split(':')[0] for b in bad[:20]))
            return 1
        tmp = a.out.with_suffix(".part")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(a.exe, "DeckStudio/DeckStudio.exe", zipfile.ZIP_STORED)
            z.write(t / "pack.zip", f"DeckStudio/cases-pack-{rep['version']}.zip", zipfile.ZIP_STORED)
            z.writestr("DeckStudio/使用说明.txt", "\ufeff" + (ROOT / "packaging/kit/guide-zh.txt").read_text("utf-8").replace("\n", "\r\n"))
            z.writestr("DeckStudio/Read me first.txt", (ROOT / "packaging/kit/guide-en.txt").read_text("utf-8").replace("\n", "\r\n"))
            for f in sorted(x for x in a.share.rglob("*") if x.is_file()) if a.share else []:
                z.write(f, f"DeckStudio/示例和教程 Examples and guide/{f.relative_to(a.share).as_posix()}")
            for n, b in simulate.papers(simulate.make(a.sample_seed), 3).items():
                z.writestr(f"DeckStudio/示例资料（虚构）/1 项目评审/{n}", b)
            for n, b in X.tries().items():
                z.writestr(f"DeckStudio/示例资料（虚构）/{n}", b)
            for n, t in X.rules().items():
                z.writestr(f"DeckStudio/做法和规则/{n}", "\ufeff" + t.replace("\n", "\r\n"))
            if rows:
                z.writestr("DeckStudio/版式图册.pdf", X.book(rows, a.templates), zipfile.ZIP_STORED)
                z.writestr("DeckStudio/版式标签.xlsx", X.labels(rows))
            done = 0
            for d in sorted(a.finished.iterdir()) if a.finished and a.finished.is_dir() else []:
                for f in sorted(x for x in (d.iterdir() if d.is_dir() else []) if x.suffix in (".docx", ".xlsx", ".pptx")):
                    z.write(f, f"DeckStudio/成品示例（虚构）/{d.name}/{f.name}")
                    done += 1
        tmp.replace(a.out)
    h = hashlib.sha256(a.out.read_bytes()).hexdigest()
    print(json.dumps({"kit": str(a.out), "mb": round(a.out.stat().st_size / 1e6, 1), "sha256": h, "pack": rep["version"], "designs": len(rows), "finished": done, "contributions": rep["files"], "types": rep["kinds"], "refused": rep["refused"], "company_pages": got["templates"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
