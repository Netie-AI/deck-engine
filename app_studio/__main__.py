"""App Engine on the command line: the same build and checks the studio runs, for harness rounds and tests.

    python -m app_studio kinds                                       the templates (kinds) and their example data
    python -m app_studio prompt --kind crm --data DIR [--brief TEXT]  the prompt pack a model reads (to a file with -o)
    python -m app_studio check SPEC --data DIR [--no-browser]        repair lines, exit 1 when not shippable
    python -m app_studio build SPEC --data DIR -o OUT                 the app folder, report.json, screenshots in OUT/_check
    python -m app_studio build --kind crm -o OUT                      a template with its example data
    python -m app_studio serve OUT [--port 8800]                      run a built app
    python -m app_studio logbook learn|notes|fill|check ...           add records to the user's own workbook (docs/LOGBOOK.md)
    python -m app_studio refs [--sync]                                the open-source reference list (library/oss-*.json)

DIR holds the user's files: tables (.csv, .xlsx, .json) become datasets, text (.md, .txt) becomes documents.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from . import pack as K
from . import stack


def load_dir(paths: list[str]) -> tuple[list[dict], list[tuple[str, str]]]:
    from deck_engine.studio import data as D
    sets, files, taken = [], [], set()
    items: list[Path] = []
    for p in paths:
        pp = Path(p)
        items += sorted(x for x in pp.rglob("*") if x.is_file()) if pp.is_dir() else [pp]
    for f in items:
        ext = f.suffix.lower()
        if ext in (".xlsx", ".xlsm"):     # hard sheets made tidy by rules first (studio/shape.py)
            from deck_engine.studio import shape
            sets += shape.read(f.name, f.read_bytes(), taken, sets)
        elif ext in (".csv", ".tsv"):
            sets += D.parse(f.name, f.read_bytes(), taken)
        elif ext == ".json":
            try:    # a folder may hold a spec or a config next to the data: only rows are data
                sets += D.parse(f.name, f.read_bytes(), taken)
            except D.DataInputError as e:
                print(f"skipped {f.name}: not rows ({e})", file=sys.stderr)
        elif ext in (".md", ".txt"):
            files.append((f.name, f.read_text(encoding="utf-8-sig", errors="replace")))
    return sets, files


def template_data(kind: str | None) -> tuple[list[dict], list[tuple[str, str]]]:
    """A template's own data with its dates moved to today (pack.data_today, issue #34)."""
    with tempfile.TemporaryDirectory() as tmp:
        return load_dir([str(K.data_today(K.data_dir(kind), Path(tmp)))])


def _build(spec: dict, sets, files, out: Path, browser: bool, brief: str = "") -> dict:
    from deck_engine.studio import privacy
    from . import template
    private = [p for ds in sets for p in ds.get("private") or []] + [p for _n, t in files for p in privacy.scan_text(t)]
    docs = template.docs(files, [], private) if files else []
    qa = template.qa(files, docs, spec.get("app", {}).get("kind") or "") if files else []
    data_issues, data_rep = stack.assemble(spec, sets, out, docs, qa, private, sources=[n for n, _ in files] + [ds.get("label") or ds["name"] for ds in sets])
    free = brief + "\n" + "\n".join(t for _n, t in files)
    issues, _res = stack.govern(out, sets, free, data_issues, shots=out / "_check" if browser else None, run_browser=browser)
    rep = stack.report(issues, data_rep)
    (out / "_check").mkdir(exist_ok=True)
    (out / "_check" / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return rep


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["logbook"]:
        from . import logbook
        return logbook.main(argv[1:])
    ap = argparse.ArgumentParser(prog="python -m app_studio")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("kinds")
    s = sub.add_parser("prompt")
    s.add_argument("--kind", default="insights")
    s.add_argument("--data", nargs="*", default=[])
    s.add_argument("--brief", default="")
    s.add_argument("-o", "--out")
    for name in ("check", "build"):
        s = sub.add_parser(name)
        s.add_argument("spec", nargs="?")
        s.add_argument("--data", nargs="*", default=[])
        s.add_argument("--kind")
        s.add_argument("--brief", default="")
        s.add_argument("--no-browser", action="store_true")
        s.add_argument("-o", "--out")
    s = sub.add_parser("serve")
    s.add_argument("folder")
    s.add_argument("--port", type=int, default=8800)
    s.add_argument("--no-open", action="store_true")
    s = sub.add_parser("ready", help="the ready-made apps: list them, or build one")
    s.add_argument("id", nargs="?")
    s.add_argument("--lang", default="en", choices=["en", "zh"])
    s.add_argument("--empty", action="store_true", help="without the example rows")
    s.add_argument("--no-browser", action="store_true")
    s.add_argument("--thumbs", action="store_true", help="take the small pictures of the App page again (all apps, both languages)")
    s.add_argument("-o", "--out")
    sub.add_parser("logbook", help="add records to the user's own workbook in its own look (docs/LOGBOOK.md)", add_help=False)
    s = sub.add_parser("refs")
    s.add_argument("--sync", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "kinds":
        for k in K.all_kinds():
            print(f"{k['key']:10} {k['label']['en']:28} {k['about']['en']}")
        return 0
    if a.cmd == "ready":
        from . import ready
        if a.thumbs:
            return ready.thumbs()
        if not a.id:
            for r in ready.catalog():
                print(f"{r['id']:12} {r['name']['en']:26} {r['name']['zh']}  {r['about']['en']}")
            return 0
        out = Path(a.out or f"out/{a.id}")
        rep = ready.make(a.id, a.lang, out, not a.empty, not a.no_browser)
        print(f"app folder: {out}\nscore {rep['score']}, {rep['fails']} fail(s), {rep['warns']} warning(s)")
        for line in stack.repair_lines(rep["issues"], 60):
            print("- " + line)
        return 0 if rep["ok"] else 1
    if a.cmd == "prompt":
        sets, files = load_dir(a.data) if a.data else template_data(a.kind)
        text = K.prompt(a.kind, sets, files, a.brief)
        if a.out:
            Path(a.out).write_text(text, encoding="utf-8")
            print(f"{len(text):,} characters to {a.out}")
        else:
            sys.stdout.write(text)
        return 0
    if a.cmd in ("check", "build"):
        if a.spec:
            spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
        elif a.kind:
            spec = K.spec(a.kind)
        else:
            ap.error("give a SPEC file or --kind")
        if not a.data and (a.kind or not a.spec):
            sets, files = template_data(a.kind or spec.get("app", {}).get("kind"))
        else:
            sets, files = load_dir(a.data or [])
        if a.cmd == "check" and not a.out:
            with tempfile.TemporaryDirectory() as tmp:
                rep = _build(spec, sets, files, Path(tmp) / "app", not a.no_browser, a.brief)
        else:
            out = Path(a.out or "out/app")
            rep = _build(spec, sets, files, out, not a.no_browser, a.brief)
            print(f"app folder: {out}")
        print(f"score {rep['score']} (100 - 20 per fail - 4 per warning), {rep['fails']} fail(s), {rep['warns']} warning(s); "
              f"data: " + ", ".join(f"{t['table']} {t['rows']}/{t['of']}" for t in rep["data"].get("tables", [])))
        for line in stack.repair_lines(rep["issues"], 60):
            print("- " + line)
        return 0 if rep["ok"] else 1
    if a.cmd == "serve":
        from .runtime import server
        httpd = server.serve(Path(a.folder), a.port, not a.no_open)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    if a.cmd == "refs":
        here = Path(__file__).resolve().parents[1]
        try:   # the main checkout holds refs/ (ignored by git), also when this runs from a worktree
            common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=here,
                                    capture_output=True, text=True, timeout=10).stdout.strip()
            base = Path(common).parent if common else here
        except (OSError, subprocess.SubprocessError):
            base = here
        root = base / "refs" / "oss"
        for f in sorted((Path(__file__).resolve().parent / "library").glob("oss-*.json")):
            for r in json.loads(f.read_text(encoding="utf-8")):
                here = (root / r["url"].rstrip("/").split("/")[-1]).is_dir()
                print(f"{r['name']:28} {r.get('licence', '?'):18} {'here' if here else 'missing'}  {r['url']}")
                if a.sync and not here:
                    subprocess.run(["git", "clone", "--depth", "1", "--filter=blob:none", r["url"], str(root / r["url"].rstrip("/").split("/")[-1])], check=False)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
