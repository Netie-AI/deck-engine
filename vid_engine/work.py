"""Studio build, QC and repair loop for `vid_engine` (reuses `deck_engine.studio.harness`).

With `OPENVAULT_KEY` / `DECK_STUDIO_CURSOR=1`, prompts the model with `director.md` + the storyboard and
runs `harness.repair_loop` against `qc.check_spec` + full rendering, keeping the strictly best candidate.
Without a key, builds deterministically via `floor.build_spec` and renders cleanly.
"""
from __future__ import annotations

import json
from pathlib import Path

from deck_engine import skills  # noqa: F401
from deck_engine.studio import build, harness, model

from . import floor, intake as intake_mod, qc, render as render_mod, spec as spec_mod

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
                    base_dir: Path | None = None, allow_music_fetch: bool = False) -> dict:
    where.mkdir(parents=True, exist_ok=True)
    if do_render:
        res = render_mod.render(
            cand_spec, where, strict=False, quality=quality,
            base_dir=base_dir, allow_music_fetch=allow_music_fetch,
        )
        return {"spec": res["spec"], "report": res["report"], "issues": res["report"]["issues"], "dir": where}
    norm = spec_mod.normalise(cand_spec)
    rep = qc.review(spec=norm, base_dir=base_dir)
    (where / "film.json").write_text(json.dumps(norm, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (where / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"spec": norm, "report": rep, "issues": rep["issues"], "dir": where}


def write(intake_data: dict, out_dir: Path, stage=None, progress=None,
          do_render: bool = True, quality: str = "draft",
          base_dir: Path | None = None, allow_music_fetch: bool = False) -> dict:
    """Build + QC + repair `film.json` and its rendered MP4 into `out_dir` using the shared Studio harness."""
    stage = stage or (lambda *a, **k: None)
    norm = intake_mod.normalise_slots(intake_data)
    sb = norm.get("storyboard") if isinstance(norm.get("storyboard"), dict) else floor.build_storyboard(norm)
    norm["storyboard"] = sb

    keep_names = ("film.mp4", "poster.jpg", "contact.jpg", "preview.html", "composition",
                  "film.json", "onscreen.txt", "report.json", "vo.wav", "vo.words.json", "frames")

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
    # If model candidates still fail governance, fall back to rules floor if floor passes cleaner
    if best["report"]["fails"] > 0:
        floor_cand = _make_candidate(floor.build_spec(norm), out_dir / "try-floor", do_render=do_render,
                                     quality=quality, base_dir=base_dir, allow_music_fetch=allow_music_fetch)
        if harness.candidate_rank(floor_cand) < harness.candidate_rank(best):
            best = floor_cand
    harness.keep_candidate(best["dir"], out_dir, keep_names)
    stage("check", "done", f"score {best['report']['score']}, {best['report']['fails']} fail(s)")
    return {"spec": best["spec"], "storyboard": sb, "report": best["report"], "by": w_role["model"],
            "rounds": rounds, "usage": usage_list}
