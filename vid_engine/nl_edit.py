"""Natural-language edits & single-shot Storybook operations on `film.json` (no full re-plan needed).

Handles conversational instructions like:
- 'make shot 4 slower' / 'make shot 2 faster' / 'set shot 3 to 6s'
- 'swap the music to warmer' / 'make the music more upbeat' / 'use a stinger between music cues'
- 'add a whoosh on shot 3' / 'change shot 2 sfx to phone_buzz'
- 'swap shot 2 and shot 3' / 'move shot 4 before shot 3'
- 'swap footage on shot 2 to pouring coffee'
- 'change shot 1 vo to ...' / 'switch to 4:5'
"""
from __future__ import annotations

import copy
import re
from pathlib import Path

from . import audio, footage, plain, planner, presets, sfx as sfx_mod, spec as spec_mod


def _scene_starts(scenes: list[dict]) -> list[float]:
    starts = []
    cur = 0.0
    for sc in scenes:
        starts.append(round(cur, 2))
        cur += float(sc.get("dur", 4.0))
    return starts


def _reanchor_timed_tracks(spec: dict, old_starts: list[float], old_durs: list[float]) -> None:
    """Shift `titles`, `sfx` and `music.cues` cleanly after a shot duration or order change."""
    scenes = spec.get("scenes") or []
    new_starts = _scene_starts(scenes)
    new_total = round(sum(float(s.get("dur", 0)) for s in scenes), 2)
    old_total = sum(old_durs) or 1.0

    def map_t(t_val: float) -> float:
        for i in range(len(old_starts) - 1, -1, -1):
            if t_val >= old_starts[i] - 1e-4:
                off = t_val - old_starts[i]
                od = max(0.2, old_durs[i])
                nd = float(scenes[i]["dur"]) if i < len(scenes) else od
                ns = new_starts[min(i, len(new_starts) - 1)]
                return round(ns + min(1.0, max(0.0, off / od)) * nd, 2)
        return round(t_val, 2)

    for tl in spec.get("titles") or []:
        if tl.get("scene_id"):
            s_idx = next((i for i, s in enumerate(scenes) if s.get("id") == tl["scene_id"]), None)
            if s_idx is not None:
                tl["at"] = round(new_starts[s_idx] + 0.24, 2)
                tl["dur"] = round(max(1.5, min(float(tl.get("dur", 2.0)), float(scenes[s_idx]["dur"]) - 0.44)), 2)
                continue
        tl["at"] = map_t(float(tl.get("at", 0.0)))
    # Ensure titles stay sorted & non-overlapping with >= 0.35s gap
    titles_sorted = sorted(spec.get("titles") or [], key=lambda x: float(x.get("at", 0.0)))
    prev_end = -1.0
    for tl in titles_sorted:
        if prev_end >= 0 and float(tl["at"]) < prev_end + 0.35:
            tl["at"] = round(prev_end + 0.35, 2)
        prev_end = float(tl["at"]) + float(tl.get("dur", 1.8))
    spec["titles"] = titles_sorted
    for sx in spec.get("sfx") or []:
        if sx.get("shot"):
            s_idx = next((i for i, s in enumerate(scenes) if s.get("id") == sx["shot"]), None)
            if s_idx is not None:
                sx["at"] = new_starts[s_idx]
                continue
        sx["at"] = map_t(float(sx.get("at", 0.0)))

    cues = (spec.get("music") or {}).get("cues") or []
    if len(cues) >= 2:
        twist_idx = next((i for i, s in enumerate(scenes) if s.get("beat") == "layered_twist"), len(scenes) // 2)
        split_t = new_starts[min(twist_idx, len(new_starts) - 1)]
        cues[0]["start_s"] = 0.0
        cues[0]["end_s"] = split_t
        cues[1]["start_s"] = split_t
        cues[1]["end_s"] = new_total
    elif len(cues) == 1:
        cues[0]["end_s"] = new_total

    spec.setdefault("meta", {})["target_s"] = new_total


def reorder_shot(raw_spec: dict, from_index: int, to_index: int) -> tuple[dict, str]:
    """Move `scenes[from_index]` to `to_index` without re-planning the film."""
    spec = spec_mod.normalise(raw_spec)
    scenes = spec["scenes"]
    if not (0 <= from_index < len(scenes) and 0 <= to_index < len(scenes)) or from_index == to_index:
        return spec, "Shot order unchanged."

    old_starts = _scene_starts(scenes)
    old_durs = [float(s.get("dur", 4.0)) for s in scenes]
    moved = scenes.pop(from_index)
    scenes.insert(to_index, moved)
    _reanchor_timed_tracks(spec, old_starts, old_durs)
    return spec, f"Moved shot {moved.get('id')} from #{from_index + 1} to #{to_index + 1}."


def swap_shot_footage(raw_spec: dict, shot_index: int, work_dir: Path,
                      query: str | None = None, candidate_id: str | None = None,
                      allow_network: bool = True) -> tuple[dict, str]:
    """Swap or cycle stock footage for ONE shot (`scenes[shot_index]`) and refresh its thumbnail."""
    spec = spec_mod.normalise(raw_spec)
    scenes = spec["scenes"]
    if not (0 <= shot_index < len(scenes)):
        return spec, "Invalid shot index."

    sc = scenes[shot_index]
    sid = sc["id"]
    if query and query.strip():
        sc["footage_query"] = planner.clean_line(query)

    assets = spec.setdefault("assets", [])
    cur_asset = next((a for a in assets if a.get("id") == sc.get("asset")), None)
    shot_char = str(sc.get("character") or "").strip()
    cast_actor_id = ""
    if shot_char:
        # Look up locked cast actor_id from character_bible or peer character shots
        for ch in ((spec.get("director_plan") or {}).get("character_bible") or []):
            if ch.get("id") == shot_char and ch.get("cast_actor_id"):
                cast_actor_id = str(ch["cast_actor_id"])
                break
        if not cast_actor_id and cur_asset and cur_asset.get("actor_id"):
            cast_actor_id = str(cur_asset["actor_id"])

    shot_proxy = {
        "id": sid,
        "character": shot_char,
        "speech_mode": sc.get("speech_mode") or ("dialogue" if shot_char else "vo"),
        "dur_s": sc.get("dur", 4.5),
        "framing": sc.get("framing", ""),
        "action": sc.get("action", ""),
        "footage_query": sc.get("footage_query") or query or sc.get("action") or "workshop craft hands",
        "footage_tags": re.findall(r"[a-z0-9]{3,}", (sc.get("footage_query") or "").lower()),
    }
    cast_info = {"actor_id": cast_actor_id} if cast_actor_id else None
    cands = footage.search_for_shot(
        shot_proxy, cast_info=cast_info,
        aspect=(spec.get("meta") or {}).get("aspect", "16:9"),
        allow_network=allow_network, top_k=8,
    )
    picked = None
    if candidate_id:
        picked = next((c for c in cands if c["id"] == candidate_id), None)
    if picked is None:
        cur_credit = (cur_asset or {}).get("credit") or ""
        picked = next((c for c in cands if c["credit"] != cur_credit), cands[0] if cands else None)
    if picked is None:
        return spec, f"No alternate footage found for {sid}."

    src_mp4 = footage.fetch_clip(picked, shot_proxy, shot_index, allow_network=allow_network)
    clips_dir = work_dir / "clips"
    thumbs_dir = work_dir / "thumbs"
    clips_dir.mkdir(parents=True, exist_ok=True)
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    dst_mp4 = clips_dir / f"{sid.lower()}_{picked['id'].replace('-', '')}.mp4"
    if src_mp4.resolve() != dst_mp4.resolve():
        import shutil
        shutil.copy2(src_mp4, dst_mp4)
    thumb = footage.extract_thumbnail(dst_mp4, thumbs_dir / f"{sid}.jpg", at_s=0.5)

    aid = f"clip_{sid.lower()}"
    new_entry = {
        "id": aid,
        "kind": "video",
        "src": f"clips/{dst_mp4.name}",
        "actor_id": picked.get("actor_id") or cast_actor_id,
        "framing_mode": picked.get("framing_mode") or ("actor" if shot_char else "object_device"),
        "mouth_visible": bool(picked.get("mouth_visible", False)),
        "licence": "generated-procedural" if src_mp4.name.startswith("offline_") else picked["licence"],
        "provider": "generated-procedural" if src_mp4.name.startswith("offline_") else picked["provider"],
        "credit": "Procedural cinema plate (CC0)" if src_mp4.name.startswith("offline_") else picked["credit"],
        "source_url": "" if src_mp4.name.startswith("offline_") else picked.get("page_url", ""),
        "query": shot_proxy["footage_query"],
        "score": picked["score"],
        "thumb": f"thumbs/{thumb.name}",
    }
    replaced = False
    for i, a in enumerate(assets):
        if a.get("id") == aid:
            assets[i] = new_entry
            replaced = True
            break
    if not replaced:
        assets.append(new_entry)
    sc["asset"] = aid
    return spec, f"Swapped {sid} footage to '{picked['title']}' ({picked['provider']}, score {picked['score']})."


def regenerate_single_shot(raw_spec: dict, shot_index: int, work_dir: Path,
                           new_vo_line: str | None = None, new_query: str | None = None,
                           allow_network: bool = True) -> tuple[dict, str]:
    """Regenerate ONE shot (VO line, timing fit, and fresh stock clip) without re-planning other shots."""
    spec = spec_mod.normalise(raw_spec)
    scenes = spec["scenes"]
    if not (0 <= shot_index < len(scenes)):
        return spec, "Invalid shot index."

    old_starts = _scene_starts(scenes)
    old_durs = [float(s.get("dur", 4.0)) for s in scenes]
    sc = scenes[shot_index]

    if new_vo_line is not None:
        cleaned = planner.clean_line(new_vo_line)
        sc["vo_line"] = cleaned
        if cleaned and cleaned not in spec["onscreen_copy"]:
            spec["onscreen_copy"].append(cleaned)
        spec["vo"]["script"] = " ".join(s.get("vo_line", "") for s in scenes if s.get("vo_line")).strip()
        if spec["vo"]["script"] and spec["vo"]["script"] not in spec["onscreen_copy"]:
            spec["onscreen_copy"].append(spec["vo"]["script"])
        words = len(cleaned.split())
        if words >= 4:
            sc["dur"] = round(max(float(sc["dur"]), words / 2.4 + 0.8), 2)

    _reanchor_timed_tracks(spec, old_starts, old_durs)
    spec, msg = swap_shot_footage(spec, shot_index, work_dir, query=new_query, allow_network=allow_network)
    return spec, f"Regenerated {sc['id']}: {msg}"


ZH = [(r"第\s*(\d{1,2})\s*(?:个|段)?\s*(?:镜头|镜|段|幕)", r" shot \1 "), (r"(?:慢|长|久|延长)(?:一点|一些|些)?", " slower "), (r"(?:快|短|缩短|紧凑)(?:一点|一些|些)?", " faster "),
      (r"音乐|配乐", " music "), (r"温暖|暖", " warm "), (r"轻快|欢快", " upbeat "), (r"安静|平静|柔和", " calm "), (r"旁白(?:改成|改为|换成)", " vo to: "),
      (r"(?:和|与|跟)(?=\s*shot)", " and "), (r"交换|对调", " swap "), (r"竖版|竖屏", " 9:16 "), (r"横版|横屏", " 16:9 ")]


def _zh(text: str) -> str:
    """The same few edits said in Chinese."""
    if not re.search(r"[\u3400-\u9fff]", text):
        return text
    head, sep, line = re.split(r"(旁白(?:改成|改为|换成))", text, maxsplit=1) if re.search(r"旁白(?:改成|改为|换成)", text) else (text, "", "")
    for rx, en in ZH:
        head = re.sub(rx, en, head)
    m = re.search(r"swap", head)
    ns = re.findall(r"shot (\d+)", head)
    if m and len(ns) == 2:
        head = f"swap shot {ns[0]} and shot {ns[1]}"
    return head + (" vo to: " + line.lstrip(" :：") if sep else "")


def apply_instruction(raw_spec: dict, instruction: str, work_dir: Path | None = None,
                      allow_network: bool = True) -> tuple[dict, str]:
    """Parse a natural-language edit instruction and patch `film.json` deterministically."""
    spec = spec_mod.normalise(raw_spec)
    text = _zh((instruction or "").strip())
    own = bool((spec.get("meta") or {}).get("own_words"))
    low = text.lower()
    scenes = spec["scenes"]
    old_starts = _scene_starts(scenes)
    old_durs = [float(s.get("dur", 4.0)) for s in scenes]
    notes: list[str] = []

    # 1. Shot index extraction (`shot 4` / `scene 4` / `SH04` -> 0-based index 3)
    shot_m = re.search(r"\b(?:shot|scene|clip|sh)[\s#_-]*0*(\d{1,2})\b", low)
    s_idx = (int(shot_m.group(1)) - 1) if shot_m and 1 <= int(shot_m.group(1)) <= len(scenes) else None

    # 2. Reorder / swap two shots ('swap shot 2 and 3', 'move shot 4 before shot 2')
    swap_m = re.search(r"(?:swap|switch)\s+(?:shot|scene)\s*0*(\d+)\s+(?:and|with)\s+(?:shot|scene)?\s*0*(\d+)", low)
    if swap_m:
        a, b = int(swap_m.group(1)) - 1, int(swap_m.group(2)) - 1
        if 0 <= a < len(scenes) and 0 <= b < len(scenes):
            scenes[a], scenes[b] = scenes[b], scenes[a]
            _reanchor_timed_tracks(spec, old_starts, old_durs)
            notes.append(f"Swapped shot #{a + 1} and shot #{b + 1}")

    # 3. Pace / speed / duration edits ('make shot 4 slower', 'make shot 2 faster', 'lengthen shot 3 by 2s')
    if s_idx is not None:
        sc = scenes[s_idx]
        explicit_dur = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:s|sec|seconds?)\b", low)
        if any(w in low for w in ("slower", "longer", "hold", "stretch", "extend")):
            delta = float(explicit_dur.group(1)) if (explicit_dur and "by" in low) else round(max(1.2, float(sc["dur"]) * 0.32), 2)
            sc["dur"] = round(min(18.0, float(sc["dur"]) + delta), 2)
            sc["pace"] = "slow"
            sc["vo_speed"] = round(max(0.86, float(sc.get("vo_speed") or 0.96) - 0.05), 2)
            _reanchor_timed_tracks(spec, old_starts, old_durs)
            notes.append(f"Slowed shot #{s_idx + 1} ({sc['id']}) to {sc['dur']}s (VO speed {sc['vo_speed']})")
        elif any(w in low for w in ("faster", "shorter", "tighter", "quicker", "trim")):
            delta = float(explicit_dur.group(1)) if (explicit_dur and "by" in low) else round(float(sc["dur"]) * 0.25, 2)
            sc["dur"] = round(max(1.6, float(sc["dur"]) - delta), 2)
            sc["pace"] = "fast"
            sc["motion"] = "hard_cuts_beat"
            sc["vo_speed"] = round(min(1.02, float(sc.get("vo_speed") or 0.96) + 0.03), 2)
            _reanchor_timed_tracks(spec, old_starts, old_durs)
            notes.append(f"Tightened shot #{s_idx + 1} ({sc['id']}) to {sc['dur']}s")
        elif explicit_dur and any(w in low for w in ("set", "duration", "length", "to")):
            sc["dur"] = round(max(1.2, min(20.0, float(explicit_dur.group(1)))), 2)
            _reanchor_timed_tracks(spec, old_starts, old_durs)
            notes.append(f"Set shot #{s_idx + 1} ({sc['id']}) duration to {sc['dur']}s")

    # 4. Music edits ('swap the music to warmer', 'upbeat music', 'calm ambient', 'stinger')
    if any(w in low for w in ("music", "track", "song", "bgm", "warmer", "calmer", "upbeat", "stinger", "crossfade")):
        mus = spec.setdefault("music", {})
        cues = mus.get("cues") or []
        if any(w in low for w in ("warm", "warmer", "acoustic", "piano", "heartwarming")):
            mus["track"] = "warm-piano"
            if len(cues) >= 2:
                cues[0]["track"] = "classical-piano"
                cues[1]["track"] = "warm-piano"
            notes.append("Swapped music score to warm piano cues (classical-piano -> warm-piano)")
        elif any(w in low for w in ("upbeat", "energetic", "faster music", "lively", "pulse")):
            mus["track"] = "upbeat-pluck"
            if len(cues) >= 2:
                cues[0]["track"] = "clean-pulse"
                cues[1]["track"] = "upbeat-pluck"
            notes.append("Swapped music score to upbeat cues (clean-pulse -> upbeat-pluck)")
        elif any(w in low for w in ("calm", "calmer", "ambient", "quiet", "softer")):
            mus["track"] = "calm-ambient"
            if cues:
                cues[0]["track"] = "calm-ambient"
            notes.append("Swapped music to calm-ambient")
        if "stinger" in low and len(cues) >= 2:
            cues[1]["transition_in"] = "stinger"
            notes.append("Set music cue change to stinger")
        elif "crossfade" in low and len(cues) >= 2:
            cues[1]["transition_in"] = "crossfade"
            notes.append("Set music cue change to crossfade")

    # 5. SFX edits ('add a whoosh on shot 3', 'add phone buzz on shot 2')
    for cue_name in sfx_mod.SFX_LIBRARY:
        if cue_name.replace("_", " ") in low or cue_name in low:
            target_idx = s_idx if s_idx is not None else 0
            starts = _scene_starts(scenes)
            sc = scenes[target_idx]
            spec.setdefault("sfx", []).append({
                "id": f"sfx_nl_{len(spec['sfx']) + 1}",
                "shot": sc["id"],
                "cue": cue_name,
                "at": starts[target_idx],
                "dur": sfx_mod.SFX_LIBRARY[cue_name]["default_dur"],
                "volume": sfx_mod.SFX_LIBRARY[cue_name]["default_vol"],
                "licence": "mixkit",
            })
            notes.append(f"Added SFX '{cue_name}' on shot #{target_idx + 1} ({sc['id']})")
            break

    # 6. Footage swap via NL ('swap footage on shot 2 to pouring coffee')
    if any(w in low for w in ("footage", "clip", "b-roll", "video")) and s_idx is not None and work_dir is not None:
        q_m = re.search(r"(?:to|with|for)\s+([a-z0-9 ,'\-]{3,50})$", low)
        q_txt = q_m.group(1).strip() if q_m else None
        spec, f_msg = swap_shot_footage(spec, s_idx, work_dir, query=q_txt, allow_network=allow_network)
        notes.append(f_msg)

    # 7. VO / Line rewrite ('change shot 2 vo to: ...')
    vo_m = re.search(r"(?:vo|line|say|narration)\s+(?:to|as)\s*[:：]?\s*[\"']?(.+?)[\"']?$", text, re.I)
    if vo_m and s_idx is not None:
        cleaned = plain.tidy(vo_m.group(1)) if own else planner.clean_line(vo_m.group(1))
        scenes[s_idx]["vo_line"] = cleaned
        if own:
            scenes[s_idx]["no_caption"] = cleaned == scenes[s_idx].get("headline")
            spec["captions"]["enabled"] = any(not s.get("no_caption") for s in scenes)
        if cleaned and cleaned not in spec["onscreen_copy"]:
            spec["onscreen_copy"].append(cleaned)
        spec["vo"]["script"] = " ".join(s.get("vo_line", "") for s in scenes if s.get("vo_line")).strip()
        if spec["vo"]["script"] and spec["vo"]["script"] not in spec["onscreen_copy"]:
            spec["onscreen_copy"].append(spec["vo"]["script"])
        notes.append(f"Updated shot #{s_idx + 1} VO line")

    # 8. Aspect ratio switch ('switch to 4:5' / '9:16' / '16:9')
    asp_m = re.search(r"\b(16:9|9:16|4:5)\b", low)
    if asp_m:
        asp = asp_m.group(1)
        spec["meta"]["aspect"] = asp
        spec["meta"]["social_cut"] = asp in ("9:16", "4:5")
        notes.append(f"Switched aspect ratio to {asp}")

    # 9. Voice change ('voice to adam' / 'voice to bella' / 'voice to emma')
    for vid in audio.KOKORO_VOICES:
        short_v = vid.split("_")[-1]
        if re.search(rf"\bvoice\b.*\b{re.escape(short_v)}\b", low):
            spec["vo"]["voice"] = vid
            for s in scenes:
                if s.get("vo_speaker") in ("", "@Narrator"):
                    s["vo_voice"] = vid
            notes.append(f"Switched narrator voice to {vid}")
            break

    if not notes:
        return spec, "Nothing was changed. Say it like this: make shot 4 slower / swap the music to warmer / add whoosh on shot 3 (第 4 镜慢一点 / 音乐换温暖的)"
    return spec, "; ".join(notes) + "."
