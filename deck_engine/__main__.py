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
    python -m deck_engine contribute deck.pptx [--upload --hub URL --token-file F] [--no-pictures]
                                  label every slide and export the structure (no words, numbers or pictures)
                                  to STORE/contrib/<id>/, optionally upload it to the template hub
    python -m deck_engine hub serve --root DIR [--port 8797] [--public-read]   the template hub (studio/hub_server.py)
    python -m deck_engine hub pull [--url URL] [--token-file F]                 install the hub's packs as house style
    python -m deck_engine hub token add|revoke --root DIR --alias NAME          add prints the token once
    python -m deck_engine dsh install|uninstall|status [--home DIR]            DeepSeek Harness MCP (reversible)
    python -m deck_engine dsh mcp                                              stdio MCP server (DSH launches this)
    python -m deck_engine memory demo|map|retrieve                             local structured memory
    python -m deck_engine project demo [-o out/project-demo]                   project space: papers, ontology, cited ask, two-page map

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
    v.add_argument("--mode", default="reseed", choices=("reseed", "styles"),
                   help="reseed: same style, new seeds (default). styles: one pack per deck")
    v.add_argument("--deal-only", action="store_true", help="write N specs, do not render")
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
    co = sub.add_parser("contribute", help="label a deck's slides and export its structure for the template hub")
    co.add_argument("deck")
    co.add_argument("--upload", action="store_true", help="upload to the hub after the local check")
    co.add_argument("--hub", default=None, help="hub URL (default DECK_STUDIO_HUB_URL)")
    co.add_argument("--token-file", default=None)
    co.add_argument("--no-pictures", action="store_true", help="skip pictures of the slides (geometry only)")
    hb = sub.add_parser("hub", help="the template hub: serve, pull, tokens")
    hs = hb.add_subparsers(dest="hub_cmd", required=True)
    hv = hs.add_parser("serve")
    hv.add_argument("--root", required=True)
    hv.add_argument("--host", default="127.0.0.1")
    hv.add_argument("--port", type=int, default=8797)
    hv.add_argument("--public-read", action="store_true", help="manifest and packs without a token")
    hp = hs.add_parser("pull")
    hp.add_argument("--url", default=None)
    hp.add_argument("--token-file", default=None)
    ht = hs.add_parser("token")
    ht.add_argument("action", choices=("add", "revoke"))
    ht.add_argument("--root", required=True)
    ht.add_argument("--alias", required=True)
    mem = sub.add_parser("memory", help="local structured memory: demo, map, retrieve")
    mem.add_argument("action", choices=("demo", "map", "retrieve"))
    mem.add_argument("query", nargs="?", default="")
    mem.add_argument("--store", default="")
    mem.add_argument("--project", default="")
    mem.add_argument("--budget", type=int, default=400)
    pj = sub.add_parser("project", help="project spaces: dump papers, cite answers, two-page action map")
    pj.add_argument("project_args", nargs=argparse.REMAINDER)
    dsh = sub.add_parser("dsh", help="register Deck Engine with DeepSeek Harness (MCP, reversible)")
    dsh.add_argument("action", choices=("install", "uninstall", "status", "mcp"))
    dsh.add_argument("--home", help="DSH home (default DSH_HOME or ~/.dsh); tests pass a temp dir")
    dsh.add_argument("--profile", default="desktop")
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
    if a.cmd == "memory":
        from .memory.__main__ import main as memory_main
        argv2 = [a.action]
        if a.action == "retrieve":
            argv2.append(a.query or "")
        if a.store:
            argv2 += ["--store", a.store]
        if a.action == "retrieve":
            if a.project:
                argv2 += ["--project", a.project]
            argv2 += ["--budget", str(a.budget)]
        return memory_main(argv2)
    if a.cmd == "project":
        from .project.__main__ import main as project_main
        return project_main(a.project_args)
    if a.cmd == "studio":
        from .studio import app as studio
        print(f"Deck Studio on http://127.0.0.1:{a.port}/  (model: {studio.model.info()['model'] or 'none, set OPENVAULT_KEY'})")
        studio.serve(port=a.port, open_browser=a.open)
        return 0
    if a.cmd == "dsh":
        if a.action == "mcp":
            from .studio.dsh_plugin.mcp import main as mcp_main
            return mcp_main()
        from .studio.dsh_plugin.install import install as dsh_install, uninstall as dsh_uninstall, status as dsh_status
        home = Path(a.home) if a.home else None
        if a.action == "install":
            rec = dsh_install(home, a.profile)
            print(json.dumps({k: rec[k] for k in ("home", "overlay", "skill", "id", "server", "root")}, indent=2))
            print("Restart DeepSeek Harness, then the deck-engine MCP tools are available.")
            return 0
        if a.action == "uninstall":
            print(json.dumps(dsh_uninstall(home, a.profile), indent=2))
            return 0
        print(json.dumps(dsh_status(home, a.profile), indent=2))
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
    if a.cmd in ("contribute", "hub"):
        import os
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
        from .studio import hub
        if a.cmd == "contribute":
            try:
                rep = hub.contribute(Path(a.deck), pictures=not a.no_pictures)
            except hub.HubError as e:
                print(e, file=sys.stderr)
                return 2
            print(f"{rep['source']}: {len(rep['slides'])} slides, contribution {rep['id']}"
                  + (f"  ({rep['note']})" if rep["note"] else ""))
            for row in rep["slides"]:
                lb = row["labels"]
                print(f"  {row['n']:>3} {row['archetype']:<8} quality {lb['quality']:<4} ({lb['score']:>3})  style {lb['style']:<6}  density {lb['density']}")
            if rep["problems"]:
                print("NOT SAFE TO SHARE: " + "; ".join(rep["problems"]), file=sys.stderr)
                return 3
            print(f"skill {hub.store() / 'contrib' / rep['id'] / 'skill'}  (structure and labels only)")
            if a.upload:
                url = a.hub or os.environ.get("DECK_STUDIO_HUB_URL")
                if not url:
                    print("no hub: pass --hub URL or set DECK_STUDIO_HUB_URL", file=sys.stderr)
                    return 2
                try:
                    res = hub.upload(rep["id"], url, hub.token(a.token_file))
                except hub.HubError as e:
                    print(f"upload failed: {e}", file=sys.stderr)
                    return 2
                print(f"uploaded as hub pack {res.get('id')} (manifest version {res.get('version')})")
            return 0
        if a.hub_cmd == "serve":
            from .studio import hub_server
            hub_server.serve(Path(a.root), host=a.host, port=a.port, public_read=a.public_read)
            return 0
        if a.hub_cmd == "token":
            from .studio import hub_server
            if a.action == "add":
                try:
                    tok = hub_server.token_add(Path(a.root), a.alias)
                except ValueError as e:
                    print(e, file=sys.stderr)
                    return 2
                print(f"token for {a.alias} (shown once; give it to them privately, it is not stored):\n{tok}")
            else:
                print(f"revoked {hub_server.token_revoke(Path(a.root), a.alias)} token(s) of {a.alias}")
            return 0
        url = a.url or os.environ.get("DECK_STUDIO_HUB_URL")
        if not url:
            print("no hub: pass --url or set DECK_STUDIO_HUB_URL", file=sys.stderr)
            return 2
        try:
            state = hub.pull(url, tok=hub.token(a.token_file))
        except Exception as e:  # noqa: BLE001  (shown, with the reason)
            print(f"pull failed: {e}", file=sys.stderr)
            return 2
        print(hub.describe_state(state) + f"; {state['added']} added, {state['removed']} removed")
        for n in state["notes"]:
            print(f"  {n}")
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
            from .studio.many import deal
            mode = getattr(a, "mode", "reseed") or "reseed"
            specs = deal(spec, a.n, mode, spec.get("style", {}).get("seed", 1))
            if getattr(a, "deal_only", False):
                out.mkdir(parents=True, exist_ok=True)
                for n, sp in enumerate(specs):
                    (out / f"v{n}.json").write_text(json.dumps(sp, ensure_ascii=False, indent=1), encoding="utf-8")
                    print(f"v{n}: pack {sp['style'].get('pack')} seed {sp['style'].get('seed')} -> {out / f'v{n}.json'}")
                return 0
            for n, sp in enumerate(specs):
                fm = ("png",) if sp.get("kind", "deck") == "deck" else ("png",)
                res = engine.render(sp, formats=fm, out_dir=out / f"v{n}", base_dir=base)
                print(f"v{n}: pack {sp['style'].get('pack')} seed {sp['style']['seed']} score {res['report'].get('score')} -> {out / f'v{n}' / 'contact.png'}")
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
