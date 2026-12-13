"""Studio build, Director Planner orchestration, QC and repair loop for `vid_engine`.

Supports two modes:
- `director=True` (Studio & Penang-bar default): runs `planner.plan_film` -> `footage.resolve_plan_footage`
  -> `planner.plan_to_film_spec` -> beat-snapped `render.render`, writing `plan.json`, `director.md`,
  `clips/`, `thumbs/`, `edit.md`, `film.mp4`, `contact.jpg` and `report.json`.
- `director=False` (lightweight card/smoke mode): uses `floor.build_spec` (or model + `harness.repair_loop`).
"""
from __future__ import annotations

import json
from pathlib import Path

from deck_engine.studio import build, harness, model

from . import floor, footage, intake as intake_mod, planner, qc, render as render_mod, spec as spec_mod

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
        harness.keep_candidate(best["dir"], out_dir, keep_names)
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
        harness.keep_candidate(best["dir"], out_dir, keep_names)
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

    best, rounds = harness.repair_loop(best, build.REPAIRS, ask_repair, make_repair, stage=stage, actor="model")
    if best["report"]["fails"] > 0:
        floor_cand = _make_candidate(floor.build_spec(norm), out_dir / "try-floor", do_render=do_render,
                                     quality=quality, base_dir=base_dir, allow_music_fetch=allow_music_fetch)
        if harness.candidate_rank(floor_cand) < harness.candidate_rank(best):
            best = floor_cand
    harness.keep_candidate(best["dir"], out_dir, keep_names)
    stage("check", "done", f"score {best['report']['score']}, {best['report']['fails']} fail(s)")
    return {"spec": best["spec"], "storyboard": sb, "report": best["report"], "by": w_role["model"],
            "rounds": rounds, "usage": usage_list}
