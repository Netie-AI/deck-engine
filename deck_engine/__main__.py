"""Command line.

    python -m deck_engine render  spec.json [-o out/x] [-f pptx,png,html] [--pack P] [--seed N] [--best-of K] [--strict]
    python -m deck_engine check   spec.json [--pack P] [--seed N]
    python -m deck_engine variants spec.json -n 4 [-o out/x]      same story, N art directions, one contact sheet each
    python -m deck_engine catalog
    python -m deck_engine dms     [--space S] [--dms URL]               DMS tables (and columns) a spec can bind
    python -m deck_engine serve   [--host 127.0.0.1] [--port 8790] [--dms URL]
    python -m deck_engine studio  [--port 8795] [--open]                Deck Studio, the local app (studio/app.py)
    python -m deck_engine learn   <pptx|pdf|html|folder|png> [--name N]  measure sample slides into learned/<name>/
    python -m deck_engine compare <ref dir|png> <render dir|png> [--out page.html] [--pairs 47:01,48:02]
    python -m deck_engine rebuild deck.pptx -o out/learn/x [--pack P] [--limit 40] [--skill skills/name]
                                  rebuild an original deck with the engine, compare slide by slide
                                  (report.html), optionally export the structure as a shareable skill

A spec with `data` (see sources.py) is bound before it renders. DMS tables are read from --dms or
DECK_ENGINE_DMS_URL.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import engine, sources


def _load(path, pack=None, seed=None, preset=None, story=None):
    p = Path(path)
    spec = json.loads(p.read_text(encoding="utf-8"))
    st = spec.setdefault("style", {})
    if pack:
        st["pack"] = pack
    if preset:
        st["preset"] = preset
        st.pop("pack", None)
    if story:
        spec["story"] = story
    if seed is not None:
        st["seed"] = seed
    return spec, str(p.parent)


def _summary(rep):
    head = f"ok={rep['ok']} score={rep.get('score')} fails={rep.get('fails')} warns={rep.get('warns')}"
    lines = [head]
    for s in rep.get("slides", []):
        for x in s.get("issues", []):
            lines.append(f"  slide {s['i'] + 1} [{x['severity']}] {x['rule']}: {x['msg']}")
    for x in rep.get("issues", []) + rep.get("deck_issues", []):
        lines.append(f"  deck [{x['severity']}] {x['rule']}: {x['msg']}")
    for f in rep.get("pptx_fallbacks", []) or []:
        lines.append(f"  picture fallback: {f}")
    for n in rep.get("docx_notes", []) or []:
        lines.append(f"  note: {n}")
    for d in rep.get("data", []) or []:
        where = " ".join(x for x in (d.get("table"), d.get("scope")) if x)
        lines.append(f"  data {d['name']}: {d['origin']} {where} read {d['rows_read']} of {d['rows_total']} rows, bound {d['rows_out']}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="deck_engine", description="Governed decks and documents from a JSON spec.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render")
    r.add_argument("spec")
    r.add_argument("-o", "--out")
    r.add_argument("-f", "--formats")
    r.add_argument("--pack")
    r.add_argument("--preset")
    r.add_argument("--story")
    r.add_argument("--seed")
    r.add_argument("--best-of", type=int, default=0)
    r.add_argument("--strict", action="store_true")
    r.add_argument("--review", action="store_true",
                   help="vision-model pass (REVIEW_API_KEY); skip if unset; write report.md")
    c = sub.add_parser("check")
    c.add_argument("spec")
    c.add_argument("--pack")
    c.add_argument("--preset")
    c.add_argument("--story")
    c.add_argument("--seed")
    v = sub.add_parser("variants")
    v.add_argument("spec")
    v.add_argument("-n", type=int, default=3)
    v.add_argument("-o", "--out")
    v.add_argument("--presets", action="store_true", help="render one contact sheet per primary style preset")
    sub.add_parser("catalog")
    d = sub.add_parser("dms")
    d.add_argument("--space", help="DMS Space id; tables outside its grant are not listed")
    s = sub.add_parser("serve")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8790)
    st = sub.add_parser("studio", help="the local Deck Studio app")
    st.add_argument("--port", type=int, default=8795)
    st.add_argument("--open", action="store_true", help="open the browser")
    ln = sub.add_parser("learn", help="split sample slides into pages and measure them (private, learned/)")
    ln.add_argument("src", help=".pptx, .pdf, .html bundle, a folder of images or one image")
    ln.add_argument("--name", help="folder name under learned/ (default: the file name)")
    ln.add_argument("--out-root", default="learned")
    cp = sub.add_parser("compare", help="score rendered pages against the original pages")
    cp.add_argument("ref", help="original: learned/<name>, a folder of images or one image")
    cp.add_argument("gen", help="generated: a render folder (its slides/), a folder of images or one image")
    cp.add_argument("--out", help="HTML page to write (default learned/<name>/compare.html)")
    cp.add_argument("--name", help="folder name under learned/ for compare.json (default: the original's name)")
    cp.add_argument("--pairs", help="original:generated page keys, e.g. 47:01,48:02 (file stems or 1-based indexes)")
    cp.add_argument("--out-root", default="learned")
    rb = sub.add_parser("rebuild", help="rebuild an original deck and compare (studio/learn.py)")
    rb.add_argument("deck")
    rb.add_argument("-o", "--out", default=None)
    rb.add_argument("--pack", default=None)
    rb.add_argument("--limit", type=int, default=40)
    rb.add_argument("--skill", default=None, help="export the structure (no words, no numbers) as a skill folder")
    for x in (r, c, v, d, s):
        x.add_argument("--dms", help="DMS base URL, e.g. http://127.0.0.1:8091 (default DECK_ENGINE_DMS_URL)")
    a = ap.parse_args(argv)
    if getattr(a, "dms", None):
        sources.POLICY["dms_url"] = a.dms

    if a.cmd in ("learn", "compare"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
        from . import learn
        if a.cmd == "learn":
            print(learn.summary(learn.learn(a.src, a.name, a.out_root)))
            return 0
        res = learn.compare_decks(a.ref, a.gen, name=a.name, out_root=a.out_root,
                                  pairs=learn.parse_pairs(a.pairs), html_out=a.out)
        p = res["parts"]
        print(f"{res['ref']} vs {res['gen']}: {res['pairs']} pairs, mean score {res['score']}"
              + (f"  (layout {p['layout']} palette {p['palette']} density {p['density']} bands {p['bands']})" if p else ""))
        for row in res["rows"]:
            q = row["parts"]
            print(f"  {row['ref_page']:>6} vs {row['gen_page']:<6} {row['score']:5.1f}  layout {q['layout']:5.1f}"
                  f"  palette {q['palette']:5.1f}  density {q['density']:5.1f}  bands {q['bands']:5.1f}")
            for t in row["differences"][:3]:
                print(f"         - {t}")
        print(f"wrote {res['json']} and {res['html']}")
        return 0

    if a.cmd == "catalog":
        from . import art, blocks, charts, diagrams, icons, layouts, presets, schema, story
        from .style import list_packs
        print(json.dumps({"packs": list_packs(), "presets": presets.list_presets(),
                          "layouts": {"content": layouts.CONTENT, "full": layouts.FULL, "presets": layouts.LAYOUT_PRESETS},
                          "story_structures": story.list_stories(), "icon_sets": icons.ICON_SETS,
                          "blocks": blocks.TYPES, "doc_blocks": schema.DOC_BLOCKS, "charts": charts.KINDS,
                          "diagrams": diagrams.KINDS, "art": art.KINDS}, ensure_ascii=False, indent=2))
        return 0
    if a.cmd == "dms":
        try:
            cat = sources.catalog(a.space)
        except sources.DataError as e:
            print("\n".join(e.errors), file=sys.stderr)
            return 2
        dms = cat["dms"]
        if not dms["configured"]:
            print("no DMS URL: pass --dms http://host:port or set DECK_ENGINE_DMS_URL", file=sys.stderr)
            return 2
        if not dms.get("reachable"):
            print(dms.get("error"), file=sys.stderr)
            return 2
        print(f"DMS {dms['origin']}  scope {(dms['tables'][0].get('scope') if dms['tables'] else None) or a.space or 'company-default'}")
        for t in dms["tables"]:
            print(f"  {t['table']:<24} {t.get('row_count', '?'):>7} rows  {', '.join(t.get('columns') or []) or t.get('error', '')}")
        return 0
    if a.cmd == "studio":
        from .studio import app as studio
        print(f"Deck Studio on http://127.0.0.1:{a.port}/  (model: {studio.model.info()['model'] or 'none, set OPENVAULT_KEY'})")
        studio.serve(port=a.port, open_browser=a.open)
        return 0
    if a.cmd == "rebuild":
        from .studio import learn
        src = Path(a.deck)
        out = Path(a.out or Path("out") / "learn" / src.stem[:40])
        try:
            rep = learn.run(src, out, pack=a.pack, limit=a.limit)
        except learn.LearnError as e:
            print(e, file=sys.stderr)
            return 2
        print(f"{rep['source']}: {rep['slides']} slides, overall {rep['overall']} (layout {rep['by']['layout']}, structure "
              f"{rep['by']['structure']}, words {rep['by']['words']}, colour {rep['by']['colour']}); governance "
              f"{rep['governance']['fails']} fail(s); report {out / 'report.html'}")
        if a.skill:
            sk = learn.export_skill(out, Path(a.skill), Path(a.skill).name)
            problems = learn.check_skill(sk, out)
            print(f"skill {sk}" + ("" if not problems else "  NOT SAFE TO SHARE: " + "; ".join(problems)))
            return 3 if problems else 0
        return 0
    if a.cmd == "serve":
        import os
        if getattr(a, "dms", None):
            os.environ["DECK_ENGINE_DMS_URL"] = a.dms
        import uvicorn
        uvicorn.run("deck_engine.api:create_app", factory=True, host=a.host, port=a.port)
        return 0

    spec, base = _load(a.spec, getattr(a, "pack", None), getattr(a, "seed", None),
                       getattr(a, "preset", None), getattr(a, "story", None))
    name = Path(a.spec).stem
    try:
        if a.cmd == "check":
            res = engine.render(spec, formats=("html",), base_dir=base)
            rep = res["report"]
            print(_summary(rep))
            # the same repair lines and ghost deck POST /check returns, so a model can fix from the CLI too
            from . import skills
            fixes = skills.repair_notes(rep)
            if fixes:
                print("repair:")
                for x in fixes:
                    print(f"  {x}")
            if rep.get("ghost_deck"):
                print("ghost deck (titles alone must tell the story):")
                for x in rep["ghost_deck"]:
                    print(f"  {x}")
            return 0 if rep["ok"] else 1
        if a.cmd == "variants":
            out = Path(a.out or f"out/{name}-variants")
            if getattr(a, "presets", False):
                from . import presets as PR
                for pname in PR.PRIMARY_NAMES:
                    sp = json.loads(json.dumps(spec))
                    sp.setdefault("style", {})["preset"] = pname
                    res = engine.render(sp, formats=("png",), out_dir=out / pname, base_dir=base)
                    print(f"{pname}: score {res['report'].get('score')} fails={res['report'].get('fails')} -> {out / pname / 'contact.png'}")
                return 0
            base_seed = spec.get("style", {}).get("seed", 1)
            for n in range(a.n):
                sp = json.loads(json.dumps(spec))
                sp["style"]["seed"] = f"{base_seed}-v{n}"
                fm = ("png",) if sp.get("kind", "deck") == "deck" else ("png",)
                res = engine.render(sp, formats=fm, out_dir=out / f"v{n}", base_dir=base)
                print(f"v{n}: seed {sp['style']['seed']} score {res['report'].get('score')} -> {out / f'v{n}' / 'contact.png'}")
            return 0
        if a.best_of and spec.get("kind", "deck") == "deck":
            spec, picks = engine.best_of(spec, k=a.best_of, base_dir=base)
            for i, p in picks.items():
                print(f"slide {i + 1}: seed {p['seed']} score {p['score']} (tried {p['tried']})")
        default = engine.FORMATS_DOC if spec.get("kind") == "doc" else engine.FORMATS_DECK
        fm = tuple(a.formats.split(",")) if a.formats else default
        out_dir = a.out or f"out/{name}"
        if getattr(a, "review", False) and spec.get("kind", "deck") == "deck":
            from .review import loop as RV
            if "png" not in fm:
                fm = fm + ("png",)
            def _go(sp):
                return engine.render(sp, formats=fm, out_dir=out_dir, base_dir=base, strict=a.strict)
            res, md = RV.run(spec, _go)
            Path(out_dir).mkdir(parents=True, exist_ok=True)
            (Path(out_dir) / "report.md").write_text(md, encoding="utf-8")
            res["files"]["report.md"] = md.encode("utf-8")
        else:
            res = engine.render(spec, formats=fm, out_dir=out_dir, base_dir=base, strict=a.strict)
        print(_summary(res["report"]))
        print("wrote", ", ".join(sorted(k for k in res["files"] if "/" not in k)), "to", out_dir)
        return 0 if res["report"]["ok"] else 1
    except engine.SpecError as e:
        print("spec errors:\n  " + "\n  ".join(e.errors), file=sys.stderr)
        return 2
    except engine.QualityError as e:
        print(_summary(e.report), file=sys.stderr)
        return 1
    except sources.DataError as e:
        print("data errors:\n  " + "\n  ".join(e.errors), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
