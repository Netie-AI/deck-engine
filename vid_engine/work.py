"""Studio build, Director Planner orchestration, QC and repair loop for `vid_engine`.

Supports two modes:
- `director=True` (Studio & Penang-bar default): runs `planner.plan_film` -> `footage.resolve_plan_footage`
  -> `planner.plan_to_film_spec` -> beat-snapped `render.render`, writing `plan.json`, `director.md`,
  `clips/`, `thumbs/`, `edit.md`, `film.mp4`, `contact.jpg` and `report.json`.
- `director=False` (lightweight card/smoke mode): uses `floor.build_spec` (or model + `kit.repair_loop`).
"""
from __future__ import annotations

import json
from pathlib import Path

from deck_engine.studio import build, model

from . import audio, compile as compile_mod, floor, footage, intake as intake_mod, kit, plain, planner, qc, render as render_mod, spec as spec_mod, tools, voices

DIRECTOR_PATH = Path(__file__).resolve().parent / "director.md"

REPAIR_PROMPT = """The video engine checked your `film.json` and found governance issues.
Fix every FAIL (and warnings where clear) and reply with ONE corrected JSON object (`"kind": "film"`) and nothing else:

ISSUES"""


def director_prompt() -> str:
    return DIRECTOR_PATH.read_text(encoding="utf-8")


def _prompt_for_model(norm_intake: dict, storyboard: dict) -> str:
    return (
        f"## Brief\n{norm_intake.get('brief') or '(see storyboard)'}\n\n"
        f"## Settled Intake\n"
        f"- Audience: {norm_intake.get('audience')}\n"
        f"- Story structure: {storyboard.get('structure')} ({storyboard.get('structure_name')}, arc={storyboard.get('arc')})\n"
        f"- Style pack: {norm_intake.get('style')}\n"
        f"- Aspect & target length: {norm_intake.get('aspect')} / {storyboard.get('total_s')}s\n"
        f"- Voiceover: {norm_intake.get('vo_voice')} | Music: {norm_intake.get('music_track')}\n"
        f"- Approved verbatim claims: {json.dumps(storyboard.get('claims') or [], ensure_ascii=False)}\n\n"
        f"## Storyboard Blueprint\n{json.dumps(storyboard, ensure_ascii=False, indent=2)}\n\n"
        "Write the complete `film.json` now. Every on-screen string MUST appear verbatim in `onscreen_copy`."
    )


def _make_candidate(cand_spec: dict, where: Path, do_render: bool = True, quality: str = "draft",
                    base_dir: Path | None = None, allow_music_fetch: bool = False,
                    snap_beats: bool = False) -> dict:
    where.mkdir(parents=True, exist_ok=True)
    eff_base = base_dir if base_dir is not None else where
    if do_render:
        res = render_mod.render(
            cand_spec, where, strict=False, quality=quality,
            base_dir=eff_base, allow_music_fetch=allow_music_fetch, snap_beats=snap_beats,
        )
        return {"spec": res["spec"], "report": res["report"], "issues": res["report"]["issues"], "dir": where}
    norm = spec_mod.normalise(cand_spec)
    rep = qc.review(spec=norm, base_dir=eff_base)
    (where / "film.json").write_text(json.dumps(norm, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (where / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"spec": norm, "report": rep, "issues": rep["issues"], "dir": where}


def write_director_film(intake_data: dict, out_dir: Path, stage=None, quality: str = "draft",
                        history_path: Path | None = None, allow_network: bool = True,
                        snap_beats: bool = True) -> dict:
    """Full 5-stage Director Planner -> stock footage match -> beat-snapped render -> QC + edit.md."""
    stage = stage or (lambda *a, **k: None)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    norm = intake_mod.normalise_slots(intake_data)
    aspect = str(norm.get("aspect") or "16:9")

    stage("write", "running", "planning research, logline, character bible, beat sheet and shot list")
    plan = planner.plan_film(norm, url=norm.get("url"), history_path=history_path, allow_fetch=allow_network)
    (out_dir / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "director.md").write_text(planner.render_director_md(plan), encoding="utf-8")

    stage("write", "running", f"matching stock footage & extracting Storybook thumbnails for {len(plan['shots'])} shots")
    footage_map = footage.resolve_plan_footage(plan, out_dir, aspect=aspect, allow_network=allow_network)
    spec = planner.plan_to_film_spec(plan, aspect=aspect, footage_map=footage_map)
    stage("write", "done", f"{len(plan['shots'])} shots planned ({plan['tone']['picked']}, {plan['structure']['id']})")

    stage("render", "running", "detecting beats, synthesizing VO + SFX + multi-cue music, rendering via HyperFrames")
    res = render_mod.render(
        spec, out_dir, aspect=aspect, strict=False, quality=quality,
        base_dir=out_dir, allow_music_fetch=allow_network, snap_beats=snap_beats,
    )
    stage("render", "done", f"score {res['report']['score']}, {res['report']['fails']} fail(s)")
    return {
        "plan": plan,
        "spec": res["spec"],
        "storyboard": res["spec"].get("storyboard"),
        "report": res["report"],
        "by": "director-planner",
        "rounds": 0,
        "usage": [],
    }


def write(intake_data: dict, out_dir: Path, stage=None, progress=None,
          do_render: bool = True, quality: str = "draft",
          base_dir: Path | None = None, allow_music_fetch: bool = False,
          director: bool = False, history_path: Path | None = None) -> dict:
    """Build + QC + repair `film.json` (in Director mode when `director=True`, else fast floor/model loop)."""
    if director or intake_data.get("director"):
        return write_director_film(
            intake_data, out_dir, stage=stage, quality=quality,
            history_path=history_path, allow_network=allow_music_fetch,
        )

    stage = stage or (lambda *a, **k: None)
    norm = intake_mod.normalise_slots(intake_data)
    sb = norm.get("storyboard") if isinstance(norm.get("storyboard"), dict) else floor.build_storyboard(norm)
    norm["storyboard"] = sb

    keep_names = ("film.mp4", "poster.jpg", "contact.jpg", "preview.html", "composition",
                  "film.json", "onscreen.txt", "report.json", "edit.md", "vo.wav", "vo.words.json", "frames")

    if not model.available():
        stage("write", "running", "no model key: building storyboard and film.json by rules")
        spec = floor.build_spec(norm)
        stage("write", "done", f"{len(spec['scenes'])} scenes ({sb['structure']})")
        stage("render", "running", "rendering via HyperFrames + FFmpeg and running QC gate")
        best = _make_candidate(spec, out_dir / "try-0", do_render=do_render, quality=quality,
                               base_dir=base_dir, allow_music_fetch=allow_music_fetch)
        kit.keep_candidate(best["dir"], out_dir, keep_names)
        stage("render", "done", f"score {best['report']['score']}, {best['report']['fails']} fail(s)")
        return {"spec": best["spec"], "storyboard": sb, "report": best["report"], "by": "rules", "rounds": 0, "usage": []}

    roles = model.info()["roles"]
    w_role = roles["write"]
    stage("write", "running", f"designing film.json ({w_role['model']})")
    sys_p = director_prompt()
    user_p = _prompt_for_model(norm, sb)
    usage_list = []
    try:
        reply, usage = model.ask(sys_p, user_p, model=w_role["model"], effort=w_role["effort"],
                                 max_tokens=16000, progress=progress)
        usage_list.append(usage)
        cand = model.json_from(reply)
        if not isinstance(cand, dict) or not (cand.get("scenes") or cand.get("segments")):
            raise model.ModelError("model reply contained no scenes")
        cand = spec_mod.normalise(cand)
    except Exception:
        spec = floor.build_spec(norm)
        best = _make_candidate(spec, out_dir / "try-0", do_render=do_render, quality=quality,
                               base_dir=base_dir, allow_music_fetch=allow_music_fetch)
        kit.keep_candidate(best["dir"], out_dir, keep_names)
        return {"spec": best["spec"], "storyboard": sb, "report": best["report"], "by": "rules", "rounds": 0, "usage": usage_list}

    stage("write", "done", f"{len(cand['scenes'])} scenes")
    stage("check", "running", "rendering draft and running QC gate")
    best = _make_candidate(cand, out_dir / "try-0", do_render=do_render, quality=quality,
                           base_dir=base_dir, allow_music_fetch=allow_music_fetch)

    def ask_repair(_round_no: int, cur_best: dict) -> dict | None:
        lines = cur_best["report"].get("repair") or []
        prompt = (
            user_p + "\n\n## Previous film.json\n" + json.dumps(cur_best["spec"], ensure_ascii=False)
            + "\n\n" + REPAIR_PROMPT.replace("ISSUES", "\n".join(f"- {ln}" for ln in lines[:30]))
        )
        try:
            rep_txt, u = model.ask(sys_p, prompt, model=w_role["model"], effort=w_role["effort"],
                                   max_tokens=16000, progress=progress)
            usage_list.append(u)
            parsed = model.json_from(rep_txt)
            return spec_mod.normalise(parsed) if isinstance(parsed, dict) else None
        except Exception:
            return None

    def make_repair(next_spec: dict, round_no: int) -> dict:
        return _make_candidate(next_spec, out_dir / f"try-{round_no}", do_render=do_render, quality=quality,
                               base_dir=base_dir, allow_music_fetch=allow_music_fetch)

    best, rounds = kit.repair_loop(best, build.REPAIRS, ask_repair, make_repair, stage=stage, actor="model")
    if best["report"]["fails"] > 0:
        floor_cand = _make_candidate(floor.build_spec(norm), out_dir / "try-floor", do_render=do_render,
                                     quality=quality, base_dir=base_dir, allow_music_fetch=allow_music_fetch)
        if kit.candidate_rank(floor_cand) < kit.candidate_rank(best):
            best = floor_cand
    kit.keep_candidate(best["dir"], out_dir, keep_names)
    stage("check", "done", f"score {best['report']['score']}, {best['report']['fails']} fail(s)")
    return {"spec": best["spec"], "storyboard": sb, "report": best["report"], "by": w_role["model"],
            "rounds": rounds, "usage": usage_list}


# ---------------------------------------------------------------- the person's own film

SHOTS = """You cut a colleague's brief into the shots of a short film. Reply with one JSON object, nothing else:
{"shots": [{"show": "words on screen", "say": "words read out"}]}
- Use only facts in the brief. Never add a number, date, name, link, promise or quote. Names, times and figures stay character for character.
- The first shot is the title: what the film is about, 2 to 8 words or 4 to 14 Chinese characters.
- 4 to 9 shots, one idea each, in the order a viewer needs it. The last shot says what to do or remember, if the brief says so.
- show: at most 12 words or 24 Chinese characters. say: one plain spoken sentence, at most 22 words or 45 Chinese characters.
- Write in the language of the brief. No slogans, no exclamation marks."""


def _shots_by_model(brief: str, rules: dict) -> tuple[dict, list, str]:
    """(film outline, usage, what to tell the person). What is not in the brief goes back once, then the rules win."""
    from deck_engine.studio import jsonfix
    role, used, said, bad = model.info()["roles"]["write"], [], "", []
    for _ in range(2):
        text, u = model.ask(SHOTS, f"BRIEF:\n{brief.strip()}{said}", model=role["model"], effort=role["effort"], max_tokens=4000)
        used.append(u)
        try:
            shots = [{"show": plain.tidy(s.get("show")), "say": plain.tidy(s.get("say"))} for s in jsonfix.json_from(text)["shots"]]
            shots = [s for s in shots if s["show"]]
            bad = plain.unwritten(shots, brief) or ([] if 2 <= len(shots) <= plain.MAX_SHOTS else ["the number of shots"])
        except Exception:
            bad = ["the reply was not a shot list"]
        if not bad:
            return {**rules, "title": shots[0]["show"], "shots": shots}, used, ""
        said = "\n\nYour last answer was refused, these are not in the brief: " + "; ".join(bad[:8]) + ". Leave them out."
    return rules, used, "the model kept adding what you did not write (" + "; ".join(bad[:4]) + "), so your own lines were used"


def thumbs(spec: dict, vdir: Path) -> None:
    """One small picture per shot from the finished film."""
    mp4, t = vdir / "film.mp4", 0.0
    if not mp4.is_file() or not tools.ffmpeg():
        return
    for sc in spec.get("scenes") or []:
        d = float(sc.get("dur") or 0)
        footage.extract_thumbnail(mp4, vdir / "thumbs" / f"{sc['id']}.jpg", at_s=t + d * .7)
        t += d


def preview_words(spec: dict) -> list[dict]:
    """Estimated word times for the preview, line by line inside its own shot (nothing is read out yet)."""
    out, t = [], 0.0
    for sc in spec.get("scenes") or []:
        d = float(sc.get("dur") or 0)
        if sc.get("vo_line"):
            out += audio.estimate_span_words(str(sc["vo_line"]), t + .3, max(.6, d - .9), speaker=str(sc.get("vo_speaker") or "@Narrator"))
        t += d
    vo = spec.get("vo") or {}
    if not out and vo.get("enabled") and vo.get("script"):
        out = audio.estimate_span_words(str(vo["script"]), float(vo.get("delay") or .22), max(.6, t - .5))
    return out


def draft(spec: dict, vdir: Path, base_dir: Path | None = None) -> dict:
    """The film without an MP4: timeline, storyboard and the moving preview. For a computer with no ffmpeg."""
    norm = spec_mod.normalise(spec)
    comp = compile_mod.compile_composition(norm, vdir, vo_words=preview_words(norm), base_dir=base_dir)
    rep = qc.review(spec=norm, base_dir=base_dir, extra={"duration_s": comp["duration_s"], "width": comp["width"], "height": comp["height"]})
    (vdir / "film.json").write_text(json.dumps(norm, ensure_ascii=False, indent=2), encoding="utf-8")
    (vdir / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"spec": norm, "report": rep}


def write_own(brief: str, vdir: Path, stage=None, aspect: str | None = None, look: str = "light", music: str = "calm-ambient",
              voice: str = "silent", brand: str = "", write_with_model: bool = False, paid: bool = False, online: bool = True) -> dict:
    """A film from the person's lines. Nothing is on screen or read out that is not in the brief."""
    stage = stage or (lambda *a, **k: None)
    vdir = Path(vdir)
    vdir.mkdir(parents=True, exist_ok=True)
    got, used, note, by = plain.read(brief), [], "", "your lines"
    if write_with_model:
        if not model.available():
            note = "no model is connected, so your own lines were used"
        else:
            stage("write", "running", "cutting your brief into shots")
            try:
                got, used, note = _shots_by_model(brief, got)
                by = "your lines" if note else model.info()["roles"]["write"]["model"]
            except model.ModelError as e:
                note = f"the model did not answer ({e}), so your own lines were used"
    spec = plain.build(got, aspect=aspect, look=look, music=music, voice=voice, brand=brand)
    stage("write", "done", f"{len(spec['scenes'])} shots" + (f"; {note}" if note else ""))
    if not tools.ffmpeg():
        res = draft(spec, vdir, base_dir=vdir)
        stage("render", "done", "preview ready; no MP4, because ffmpeg is not on this computer")
    else:
        stage("render", "running", "sound, frames and checks; a 20 second film takes a few minutes")
        with voices.allow_paid(paid), render_mod.telling(stage):
            res = render_mod.render(spec, vdir, strict=False, quality="draft", base_dir=vdir, allow_music_fetch=online)
        thumbs(res["spec"], vdir)
        stage("render", "done", f"score {res['report']['score']}, {res['report']['fails']} fail(s)")
    return {"spec": res["spec"], "report": res["report"], "by": by, "note": note, "usage": used, "title": got["title"]}
