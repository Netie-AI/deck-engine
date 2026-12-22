"""`vid_engine` on the command line: intake, compose, compile, render, check and Studio server.

    python -m vid_engine catalog
    python -m vid_engine intake --brief "..." [--answer key=val ...] [--settle] [-o intake.json]
    python -m vid_engine compose INTAKE_OR_BRIEF -o film.json
    python -m vid_engine compile film.json -o out/comp
    python -m vid_engine render film.json -o out/film [--aspect 16:9|9:16|4:5] [--pack PACK] [--strict]
    python -m vid_engine check film.mp4 [--spec film.json] [-o out/qc]
    python -m vid_engine serve [--port 8796] [--open]
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
from pathlib import Path

from . import api, compile as compile_mod, floor, footage, nl_edit, planner, presets, qc, render as render_mod, spec as spec_mod
from .motion import assemble as motion_assemble
from .motion import recipes as motion_recipes


def _load_json_or_brief(arg: str) -> dict:
    p = Path(arg)
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"brief": arg}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m vid_engine")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("catalog", help="List packs, tones, 剧情 structures, motion presets, SFX, voices and music")

    s_pl = sub.add_parser("plan", help="Run 5-stage Director Planner (writes plan.json, director.md, clips & film.json)")
    s_pl.add_argument("--brief", required=True, help="Brief description")
    s_pl.add_argument("--url", default=None, help="Optional client URL to research")
    s_pl.add_argument("--tone", default=None, help="warm | apple-drop | funny-pro | heartwarming")
    s_pl.add_argument("--aspect", choices=list(presets.EXPORT_PRESETS), default="16:9")
    s_pl.add_argument("--duration", type=float, default=40.0)
    s_pl.add_argument("--demo", default=None, help="Optional live product screen recording MP4 for auto-cropped cutaway")
    s_pl.add_argument("--offline", action="store_true", help="Use offline procedural plates instead of stock search")
    s_pl.add_argument("-o", "--out", default="out/plan", help="Output folder")

    s_ed = sub.add_parser("edit", help="Apply a natural-language edit to film.json")
    s_ed.add_argument("spec", help="Path to film.json")
    s_ed.add_argument("instruction", help="Natural-language instruction (e.g. 'make shot 4 slower')")

    s_in = sub.add_parser("intake", help="Run conversational intake turn(s)")
    s_in.add_argument("--brief", default="", help="User video description / message")
    s_in.add_argument("--state", help="Existing intake state JSON file")
    s_in.add_argument("--answer", action="append", default=[], help="Slot answer as key=value")
    s_in.add_argument("--settle", action="store_true", help="Fill remaining defaults and generate storyboard")
    s_in.add_argument("-o", "--out", help="Write updated intake state JSON")

    s_co = sub.add_parser("compose", help="Build storyboard + film.json deterministically (no model)")
    s_co.add_argument("input", help="Intake JSON file or brief string")
    s_co.add_argument("--aspect", choices=list(presets.EXPORT_PRESETS), default=None)
    s_co.add_argument("--pack", default=None)
    s_co.add_argument("--structure", default=None)
    s_co.add_argument("-o", "--out", required=True, help="Output film.json path")

    s_cp = sub.add_parser("compile", help="Compile film.json to HyperFrames composition + preview.html")
    s_cp.add_argument("spec", help="Input film.json")
    s_cp.add_argument("-o", "--out", required=True, help="Output folder")

    s_rn = sub.add_parser("render", help="Render film.json via HyperFrames + FFmpeg + Kokoro + Mixkit + QC")
    s_rn.add_argument("spec", help="Input film.json")
    s_rn.add_argument("-o", "--out", default="out/vid", help="Output directory")
    s_rn.add_argument("--aspect", choices=list(presets.EXPORT_PRESETS), default=None)
    s_rn.add_argument("--pack", default=None)
    s_rn.add_argument("--quality", choices=["draft", "looks", "delivery"], default="draft")
    s_rn.add_argument("--strict", action="store_true", help="Exit 1 when QC finds any fail")
    s_rn.add_argument("--fetch-music", action="store_true", help="Allow Mixkit track download into user cache")

    s_ck = sub.add_parser("check", help="Run QC gate on a film.json and/or rendered MP4")
    s_ck.add_argument("target", help="film.mp4 or film.json path")
    s_ck.add_argument("--spec", help="Companion film.json when target is an MP4")
    s_ck.add_argument("--max-mb", type=float, default=15.0)
    s_ck.add_argument("-o", "--out", help="Optional QC output folder")

    s_rc = sub.add_parser("recipe", help="List or render a motion recipe (launch-vo-kinetic, explode-demo, agent-ui-showcase)")
    s_rc.add_argument("action", nargs="?", default="list", help="list | render | render-all")
    s_rc.add_argument("name", nargs="?", help="Recipe id")
    s_rc.add_argument("-o", "--out", default="out/recipe")
    s_rc.add_argument("--aspect", choices=list(presets.EXPORT_PRESETS), default="16:9")
    s_rc.add_argument("--strict", action="store_true")
    s_rc.add_argument("--fetch-music", action="store_true")

    s_mo = sub.add_parser("motion", help="Preview one motion primitive as a silent MP4")
    s_mo.add_argument("action", choices=["preview", "list"])
    s_mo.add_argument("name", nargs="?", help="Primitive id")
    s_mo.add_argument("--dur", type=float, default=2.0)
    s_mo.add_argument("--aspect", choices=list(presets.EXPORT_PRESETS), default="16:9")
    s_mo.add_argument("-o", "--out", default="out/primitive.mp4")

    s_di = sub.add_parser("dissect", help="Download/probe a reference reel: shots, onsets, frames")
    s_di.add_argument("src", help="Public URL or local mp4")
    s_di.add_argument("-o", "--out", default="out/dissect")

    s_sv = sub.add_parser("serve", help="Run Video Studio web UI + API on 127.0.0.1")
    s_sv.add_argument("--host", default="127.0.0.1")
    s_sv.add_argument("--port", type=int, default=8796)
    s_sv.add_argument("--open", action="store_true")
    s_sv.add_argument("--api-only", action="store_true", help="Serve standalone core HTTP API only (no Studio UI)")

    a = ap.parse_args(argv)

    if a.cmd == "catalog":
        cat = api.catalog_payload()
        print("Tones:          " + ", ".join(t["id"] for t in cat["tones"]))
        print("Packs:          " + ", ".join(p["name"] for p in cat["packs"]))
        print("Structures:     " + ", ".join(f"{s['id']} ({s['arc']}: {s['name']['en']} / {s['name']['zh']})" for s in cat["structures"]))
        print("Motion presets: " + ", ".join(m["id"] for m in cat["motion_presets"]))
        print("SFX cues:       " + ", ".join(x["id"] for x in cat["sfx_cues"]))
        print("Export presets: " + ", ".join(f"{e['id']} ({e['width']}x{e['height']})" for e in cat["export_presets"]))
        print("TTS adapters:   " + ", ".join(f"{p['id']} ({'ready' if p['ready'] else 'optional'})" for p in cat["tts_providers"]))
        print("Kokoro voices:  " + ", ".join(v["id"] for v in cat["voices"]))
        print("Mixkit tracks:  " + ", ".join(f"{t['id']} (#{t['mixkit_id']})" for t in cat["music_tracks"]))
        print("Primitives:     " + ", ".join(p["id"] for p in cat.get("motion_primitives") or []))
        print("Recipes:        " + ", ".join(r["id"] for r in cat.get("recipes") or []))
        print("Backends:       " + ", ".join(b["id"] for b in cat.get("motion_backends") or []))
        return 0

    if a.cmd == "plan":
        out_d = Path(a.out)
        out_d.mkdir(parents=True, exist_ok=True)
        demo_rel = ""
        if a.demo and Path(a.demo).is_file():
            demo_rel = footage.register_demo_recording(Path(a.demo), out_d)
        plan = planner.plan_film(
            {"brief": a.brief, "tone": a.tone, "target_s": a.duration, "demo_video": demo_rel},
            url=a.url, history_path=out_d / "_tone_history.json", allow_fetch=not a.offline,
        )
        (out_d / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (out_d / "director.md").write_text(planner.render_director_md(plan), encoding="utf-8")
        fmap = footage.resolve_plan_footage(plan, out_d, aspect=a.aspect, allow_network=not a.offline)
        sp = planner.plan_to_film_spec(plan, aspect=a.aspect, footage_map=fmap)
        (out_d / "film.json").write_text(json.dumps(sp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"planned {len(plan['shots'])} shots ({plan['tone']['picked']}, {plan['structure']['id']}) -> {out_d}")
        return 0

    if a.cmd == "edit":
        sp_p = Path(a.spec).resolve()
        sp = json.loads(sp_p.read_text(encoding="utf-8"))
        patched, summary = nl_edit.apply_instruction(sp, a.instruction, work_dir=sp_p.parent)
        sp_p.write_text(json.dumps(patched, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(summary)
        return 0

    if a.cmd == "intake":
        from . import intake
        st = json.loads(Path(a.state).read_text(encoding="utf-8")) if a.state else None
        ans = {}
        for kv in a.answer:
            if "=" in kv:
                k, v = kv.split("=", 1)
                ans[k.strip()] = v.strip()
        st = intake.start_or_turn(st, message=a.brief, answers=ans or None, settle=a.settle)
        if a.out:
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            Path(a.out).write_text(json.dumps(st, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(st["reply"])
        for q in st.get("questions") or []:
            print(f"  [{q['id']} / {q.get('slot')}] {q['question']}")
            print(f"    options: {' | '.join(q['options'])}")
        if st.get("storyboard"):
            sb = st["storyboard"]
            print(f"Storyboard ready: {sb['structure']} ({sb['structure_name']}), {len(sb['beats'])} beats, {sb['total_s']}s")
        return 0

    if a.cmd == "compose":
        from . import intake
        data = _load_json_or_brief(a.input)
        if "slots" in data:
            slots = intake.normalise_slots({**data["slots"], "lang": data.get("lang", "en")})
        else:
            slots = intake.normalise_slots(data)
        if a.aspect:
            slots["aspect"] = a.aspect
        if a.pack:
            slots["style"] = a.pack
        if a.structure:
            slots["story"] = a.structure
        sp = floor.build_spec(slots)
        out_p = Path(a.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(sp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {out_p} ({len(sp['scenes'])} scenes, {sp['meta']['aspect']})")
        return 0

    if a.cmd == "compile":
        sp = json.loads(Path(a.spec).read_text(encoding="utf-8"))
        out_dir = Path(a.out)
        info = compile_mod.compile_composition(sp, out_dir, base_dir=Path(a.spec).resolve().parent)
        lint = render_mod.lint_composition(info["composition_dir"])
        print(f"compiled HyperFrames composition -> {info['composition_dir']} ({info['width']}x{info['height']}, {info['duration_s']}s)")
        if lint["ran"]:
            print(f"hyperframes lint: {lint['errors']} error(s), {lint['warnings']} warning(s)")
        return 0 if lint["ok"] else 1

    if a.cmd == "render":
        sp_path = Path(a.spec).resolve()
        sp = json.loads(sp_path.read_text(encoding="utf-8"))
        out_dir = Path(a.out)
        try:
            res = render_mod.render(
                sp, out_dir, aspect=a.aspect, pack=a.pack, strict=a.strict,
                quality=a.quality, base_dir=sp_path.parent, allow_music_fetch=a.fetch_music,
            )
        except spec_mod.SpecError as e:
            for err in e.errors:
                print(f"SPEC ERROR: {err}", file=sys.stderr)
            return 2
        except render_mod.QualityError as e:
            rep = e.report
            print(f"ok=False score={rep['score']} fails={rep['fails']} warns={rep['warns']}")
            for ln in rep.get("repair") or []:
                print("  " + ln)
            return 1
        rep = res["report"]
        print(f"ok={rep['ok']} score={rep['score']} fails={rep['fails']} warns={rep['warns']} "
              f"renderer={rep.get('renderer')} vo={rep.get('vo_method')} music={rep.get('music_origin')}")
        for ln in rep.get("repair") or []:
            print("  " + ln)
        print(f"wrote film.mp4, poster.jpg, contact.jpg, preview.html, report.json to {out_dir}")
        return 0 if rep["ok"] else 1

    if a.cmd == "check":
        target = Path(a.target)
        sp = None
        vid_path = None
        base_dir = target.resolve().parent
        if target.suffix.lower() == ".json":
            sp = json.loads(target.read_text(encoding="utf-8"))
        else:
            vid_path = target
            if a.spec:
                sp_p = Path(a.spec)
                sp = json.loads(sp_p.read_text(encoding="utf-8"))
                base_dir = sp_p.resolve().parent
        out_d = Path(a.out) if a.out else None
        if out_d:
            out_d.mkdir(parents=True, exist_ok=True)
        rep = qc.review(spec=sp, video_path=vid_path, out_dir=out_d, max_mb=a.max_mb, base_dir=base_dir)
        if out_d:
            (out_d / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"ok={rep['ok']} score={rep['score']} fails={rep['fails']} warns={rep['warns']}")
        for ln in rep.get("repair") or []:
            print("  " + ln)
        return 0 if rep["ok"] else 1

    if a.cmd == "recipe":
        if a.action == "list" or not a.action:
            for r in motion_recipes.list_recipes():
                print(f"{r['id']:24} {r['shots']} shots  ref={r.get('ref_duration_s')}s  {r['title']}")
            return 0
        if a.action == "render-all":
            names = [r["id"] for r in motion_recipes.list_recipes()]
            rc = 0
            for name in names:
                for aspect in ("16:9", "4:5"):
                    dest = Path(a.out) / f"{name}-{aspect.replace(':', 'x')}"
                    res = motion_assemble.render_recipe(
                        name, dest, aspect=aspect, strict=a.strict, allow_music_fetch=a.fetch_music,
                    )
                    print(f"{name} {aspect} -> {dest} ok={res['report']['ok']} size={res['report'].get('size_mb')}")
                    if not res["report"]["ok"]:
                        rc = 1
            return rc
        if a.action != "render" or not a.name:
            print("usage: python -m vid_engine recipe render NAME -o out [--aspect 16:9|4:5]", file=sys.stderr)
            return 2
        res = motion_assemble.render_recipe(
            a.name, Path(a.out), aspect=a.aspect, strict=a.strict, allow_music_fetch=a.fetch_music,
        )
        rep = res["report"]
        print(f"ok={rep['ok']} score={rep['score']} fails={rep['fails']} warns={rep['warns']}")
        for ln in rep.get("repair") or []:
            print("  " + ln)
        print(f"wrote {res['video']} contact={res.get('contact')}")
        return 0 if rep["ok"] else 1

    if a.cmd == "motion":
        from .motion import primitives as motion_prims
        if a.action == "list":
            for p in motion_prims.catalog():
                print(f"{p['id']:20} {p['about']}")
            return 0
        if not a.name:
            print("usage: python -m vid_engine motion preview NAME --dur 2 -o clip.mp4", file=sys.stderr)
            return 2
        ep = presets.export_preset(a.aspect)
        out_p = Path(a.out)
        motion_assemble.render_primitive_clip(
            a.name, a.dur, ep["width"], ep["height"], int(ep["fps"]), out_p, seed=7,
        )
        print(f"wrote {out_p}")
        return 0

    if a.cmd == "dissect":
        from .motion.dissect import dissect
        rep = dissect(a.src, Path(a.out))
        print(f"duration={rep['duration_s']}s shots~={rep['n_shots_scene']} onsets={rep['onsets'].get('n')} -> {a.out}")
        return 0

    if a.cmd == "serve":
        import uvicorn
        if a.api_only:
            app_inst = api.create_app()
            url = f"http://{a.host}:{a.port}/catalog"
        else:
            if a.host not in ("127.0.0.1", "localhost", "::1"):
                raise SystemExit("Video Studio binds 127.0.0.1 only (Law 3)")
            from deck_engine.studio import app as studio_app
            app_inst = studio_app.create_app()
            url = f"http://{a.host}:{a.port}/video/"
        if a.open:
            import webbrowser
            threading.Timer(1.2, lambda: webbrowser.open(url)).start()
        print(f"Video Studio running at {url}")
        uvicorn.run(app_inst, host=a.host, port=a.port, log_level="warning")
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
