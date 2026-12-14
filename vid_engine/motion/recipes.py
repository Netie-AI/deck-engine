"""Load recipe templates and compile them into governed `film.json` specs."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .. import planner, presets, spec as spec_mod

RECIPES_DIR = Path(__file__).resolve().parents[1] / "recipes"
DASH_RX = re.compile(r"[\u2013\u2014]")


def list_recipes() -> list[dict]:
    out = []
    for p in sorted(RECIPES_DIR.glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        out.append({
            "id": data.get("id") or p.stem,
            "title": data.get("title") or p.stem,
            "ref_duration_s": (data.get("ref") or {}).get("duration_s"),
            "shots": len(data.get("shots") or []),
            "path": str(p.relative_to(RECIPES_DIR.parent)),
        })
    return out


def load_recipe(name: str) -> dict:
    p = RECIPES_DIR / f"{name}.json"
    if not p.is_file():
        # allow passing a stem that already includes .json, or a path
        cand = Path(name)
        if cand.is_file():
            p = cand
        else:
            raise FileNotFoundError(f"unknown recipe {name!r} (have {[r['id'] for r in list_recipes()]})")
    return json.loads(p.read_text(encoding="utf-8"))


def _clean(text: str) -> str:
    s = DASH_RX.sub(", ", str(text or ""))
    s = re.sub(r"\bup\s+to\b", "", s, flags=re.I)
    s = re.sub(r"[\u2018\u2019]", "'", re.sub(r"[\u201c\u201d]", "", s))
    return re.sub(r"\s+", " ", s).strip(" -|,;")


def recipe_to_spec(recipe: dict, aspect: str = "16:9") -> dict:
    """Turn a recipe template plus Netie copy into a film.json the QC gate can score."""
    ep = presets.export_preset(aspect)
    pack_name = recipe.get("pack") or "apple-reveal"
    shots = recipe.get("shots") or []
    slogan = planner.SLOGAN
    concept = planner.CONCEPT_LABEL
    drama = planner.DRAMATISED_LABEL
    approved: list[str] = []

    def approve(txt: str) -> str:
        c = _clean(txt)
        if c and c not in approved:
            approved.append(c)
        return c

    approve(slogan)
    approve(concept)
    approve(drama)
    for extra in (
        "Netie", "Back office", "Desk clear",
        "EXTRACT", "LEDGER", "REPORT", "WORKER",
        "Invoice fields pulled", "Date, amount, vendor, tax",
        "18 rows matched", "October desk ledger reconciled",
        "Weekly pack queued", "Approved by the desk owner",
        "Inbox worker", "Ledger worker", "Report worker",
        "Reading new files as they land", "Matching amounts to the book",
        "Drafting the weekly pack",
        "Weekly desk pack", "Hours returned to the same desk",
        "cleared this week", "Extracted fields",
        "Date", "Amount", "Tax", "Desk", "12 Oct 2026", "1,240.00", "6%",
        "Job review", "Skill", "Field extract held", "Notes", "Amounts match the book",
        "18 files",
        "State", "Ready to send",
        "Run this ledger from my files", "Extract and file",
        "The same desk", "The desk, the files", "Every desk, every file",
        "Field names from the desk", "Amounts from the page", "A pack the owner can send",
        "Inbox full", "Ledger open", "Report still waiting",
        "You built a back office", "that still runs on people", "and paper",
        "Meet Netie", "Hi, I am Netie", "Job submitted",
        "Hours back on the same desk", "Do more. Hire less.",
        "Mon", "Tue", "Wed", "Thu", "Fri",
    ):
        approve(extra)

    scenes: list[dict] = []
    titles: list[dict] = []
    sfx_events: list[dict] = []
    t_acc = 0.0
    brand = recipe.get("brand") or {"name": "Netie", "accent": "#F4A261", "accent2": "#38BDF8"}

    for idx, sh in enumerate(shots, 1):
        sid = str(sh.get("id") or f"s{idx:02d}")
        dur = float(sh.get("dur") or 2.4)
        prim = str(sh.get("primitive") or "hold_ui")
        role = str(sh.get("role") or "demo")
        vo_line = approve(sh.get("vo_line") or "")
        text = approve(sh.get("text") or "")
        items = [_clean(x) for x in (sh.get("items") or [])]
        for it in items:
            approve(it)
        trn = str(sh.get("transition") or ("cut" if idx == 1 else "flash_cut"))
        ending = str(sh.get("ending_role") or "")
        params = dict(sh.get("params") or {})
        if items:
            params.setdefault("items", items)
        if text:
            params.setdefault("text", text)
        if sh.get("prompt"):
            params.setdefault("prompt", approve(sh["prompt"]))
        if sh.get("button"):
            params.setdefault("button", approve(sh["button"]))
        if sh.get("pill_text"):
            params.setdefault("pill_text", approve(sh["pill_text"]))

        sc: dict = {
            "id": sid,
            "beat": role,
            "pace": sh.get("pace") or ("held" if role in ("payoff", "end") else "medium"),
            "template": "kinetic_card" if prim in ("kinetic_type", "kinetic_list", "text_shatter", "wordmark_slam") else (
                "product_stage" if prim in ("hold_ui", "panel_3d", "carousel_3d", "screen_explode", "implode") else "stage_plate"
            ),
            "dur": dur,
            "ss": 0.0,
            "motion": prim if prim in presets.MOTION_PRESETS else "blur_reveal",
            "transition": trn if trn in presets.TRANSITION_PRESETS else "cut",
            "primitive": prim,
            "visual": {"beats": [text] if text else [], "params": params, "primitive": prim},
            "speech_mode": "vo" if vo_line else "ambient",
            "headline": text if prim in ("kinetic_type", "kinetic_list", "wordmark_slam", "payoff_counter") else "",
            "energy": int(sh.get("energy") or 5),
        }
        if vo_line:
            sc["vo_line"] = vo_line
            sc["vo_voice"] = str(recipe.get("voice") or "bf_emma")
            sc["vo_speed"] = float(recipe.get("vo_speed") or 0.96)
            sc["vo_pause_before"] = float(sh.get("vo_pause_before") or (0.28 if idx == 1 else 0.22))
            sc["vo_pause_after"] = float(sh.get("vo_pause_after") or 0.55)
            sc["vo_breath"] = True
        if sh.get("vo_group"):
            sc["vo_group"] = str(sh["vo_group"])
        if sh.get("pin_dur") or prim in (
            "screen_explode", "implode", "camera_pullback", "stagger_list",
            "button_spark", "hold_ui", "kinetic_type", "orb_morph",
            "photo_collage", "wordmark_slam", "text_shatter", "live_plate",
            "panel_3d", "carousel_3d", "kinetic_list", "waveform_ring",
            "circle_reveal", "card_pill_morph",
        ):
            sc["pin_dur"] = True
        if ending:
            sc["ending_role"] = ending
        if ending == "label_frame":
            sc["subline"] = f"{drama}\n{concept}"
            sc["headline"] = ""
            params["subline"] = sc["subline"]
            sc["visual"]["params"] = params
        if ending == "clean_slogan":
            sc["headline"] = ""
            titles.append({
                "id": f"title_{sid}",
                "scene_id": sid,
                "text": slogan,
                "at": round(t_acc + 0.20, 2),
                "dur": round(max(1.6, dur - 0.40), 2),
                "place": "center",
                "motion": "blur_reveal",
                "size_pct": 0.064,
            })
        if sh.get("brand_tag"):
            sc["brand_tag"] = approve(sh["brand_tag"])
        if prim in ("hold_ui", "panel_3d", "screen_explode", "implode", "carousel_3d"):
            sc["device_insert"] = {
                "device": params.get("device") or "laptop",
                "mode": "cutaway",
                "app_brand": approve("Netie"),
                "workspace": approve("Back office"),
                "status": approve("Desk clear"),
                "rows": [
                    {"tag": approve("EXTRACT"), "title": approve("Invoice fields pulled"),
                     "detail": approve("Date, amount, vendor, tax")},
                    {"tag": approve("LEDGER"), "title": approve("18 rows matched"),
                     "detail": approve("October desk ledger reconciled")},
                    {"tag": approve("REPORT"), "title": approve("Weekly pack queued"),
                     "detail": approve("Approved by the desk owner")},
                ],
            }

        cue = str(sh.get("sfx") or "")
        if not cue:
            from . import primitives as prims_mod
            cue = prims_mod.default_sfx(prim)
        if cue:
            sfx_events.append({
                "id": f"sfx_{sid}",
                "shot": sid,
                "scene_id": sid,
                "cue": cue,
                "at": round(t_acc + float(sh.get("sfx_at") or 0.04), 3),
                "dur": float(sh.get("sfx_dur") or 0.55),
                "volume": float(sh.get("sfx_vol") or 0.24),
                "licence": "mixkit",
            })
            if idx > 1 and cue not in ("whoosh", "impact", "riser"):
                sfx_events.append({
                    "id": f"sfx_{sid}_cut",
                    "shot": sid,
                    "scene_id": sid,
                    "cue": "whoosh",
                    "at": round(t_acc + 0.02, 3),
                    "dur": 0.42,
                    "volume": 0.16,
                    "licence": "mixkit",
                })
            if prim in ("screen_explode", "implode") and cue != "riser":
                sfx_events.append({
                    "id": f"sfx_{sid}_riser",
                    "shot": sid,
                    "scene_id": sid,
                    "cue": "riser",
                    "at": round(t_acc + 0.06, 3),
                    "dur": 0.70,
                    "volume": 0.18,
                    "licence": "mixkit",
                })
            if prim == "screen_explode" and params.get("implode_at") not in (None, "", 0, 0.0):
                sfx_events.append({
                    "id": f"sfx_{sid}_implode",
                    "shot": sid,
                    "scene_id": sid,
                    "cue": "impact",
                    "at": round(t_acc + float(params["implode_at"]), 3),
                    "dur": 0.45,
                    "volume": 0.22,
                    "licence": "mixkit",
                })
                sfx_events.append({
                    "id": f"sfx_{sid}_implode_whoosh",
                    "shot": sid,
                    "scene_id": sid,
                    "cue": "whoosh",
                    "at": round(t_acc + float(params["implode_at"]) + 0.04, 3),
                    "dur": 0.40,
                    "volume": 0.18,
                    "licence": "mixkit",
                })
        scenes.append(sc)
        t_acc = round(t_acc + dur, 3)

    vo_script = " ".join(s["vo_line"] for s in scenes if s.get("vo_line")).strip()
    if vo_script:
        approve(vo_script)

    cap_style = str(recipe.get("caption_style") or "none")
    raw = {
        "kind": "film",
        "meta": {
            "slug": str(recipe.get("id") or "netie-film"),
            "title": str(recipe.get("title") or "Netie workers"),
            "audience": "Operators who run a back office",
            "lang": "en",
            "aspect": aspect,
            "fps": ep["fps"],
            "target_s": t_acc,
            "voice_first": True,
            "spec_work": True,
            "concept_film": True,
            "concept_label": concept,
            "dramatised": True,
            "dramatised_label": drama,
            "social_cut": aspect in ("9:16", "4:5"),
            "slogan": slogan,
            "source": "Dramatised story with sample data, not real",
            "motion_backend": "webgl",
            "recipe": str(recipe.get("id") or ""),
        },
        "style": {
            "pack": pack_name,
            "tone": recipe.get("tone") or "apple-drop",
            "structure": recipe.get("structure") or "S6",
            "brand": {
                "name": brand.get("name") or "Netie",
                "logo_text": "",
                "accent": brand.get("accent") or "#F4A261",
                "accent2": brand.get("accent2") or "#38BDF8",
            },
            "theme": {
                "bg": recipe.get("bg") or "#0B0F17",
                "surface": recipe.get("surface") or "#151D2C",
                "ink": recipe.get("ink") or "#F8FAFC",
                "muted": recipe.get("muted") or "#CBD5E1",
                "accent": brand.get("accent") or "#F4A261",
                "accent2": brand.get("accent2") or "#38BDF8",
                "font_title": "Outfit",
                "font_body": "Inter",
                "font_caption": "Inter",
                "default_motion": "kinetic_type",
                "default_transition": "flash_cut",
                "caption_style": cap_style,
                "bpm": int(recipe.get("bpm") or 108),
            },
        },
        "assets": [],
        "scenes": scenes,
        "titles": titles,
        "moves": [],
        "sfx": sfx_events,
        "vo": {
            "provider": "kokoro",
            "script": vo_script,
            "voice": str(recipe.get("voice") or "bf_emma"),
            "speed": float(recipe.get("vo_speed") or 0.96),
            "delay": 0.26,
            "breaths": True,
            "enabled": bool(vo_script),
        },
        "captions": {"style": cap_style, "enabled": cap_style not in ("none", "kinetic")},
        "music": {
            "track": recipe.get("music") or "clean-pulse",
            "licence": "mixkit",
            "volume": float(recipe.get("music_vol") or 0.20),
            "duck": True,
            "duck_db": -9.0,
        },
        "onscreen_copy": approved,
    }
    return spec_mod.normalise(raw)
