"""The media jobs as tools an agent can call (GDE Claw, or any agent on this computer), with the rules it must keep."""
from __future__ import annotations

from . import plan, plaza, prompts

SPEND = {"type": "number", "description": "Most that may be spent on paid keys for this job. Leave it out to use free routes only. Set it only when the user said an amount."}
WAIT = {"type": "number", "description": "Seconds to wait for the result, 0 to 170 (default 100)."}


def _t(name, about, props, need):
    return {"name": name, "description": about, "input_schema": {"type": "object", "properties": {**props, "wait": WAIT}, "required": need}}


LIST = [
    _t("media_poster", "Make a poster, notice, greeting, award, schedule or banner. The words in the brief are set as real type and read back; put every word that must be on it into the brief, one per line, "
       "with labels such as 'Title: ...', 'Time: ...', 'Venue: ...', 'Link: ...' (the link becomes a QR code). Never add a fact the user did not give.",
       {"brief": {"type": "string"}, "size": {"enum": list(plan.SIZES)}, "layout": {"enum": list(plan.LAYOUTS)}, "palette": {"enum": list(plan.PALETTES)}, "lang": {"enum": ["zh", "en"]},
        "picture": {"enum": ["auto", "generate", "photo", "own"], "description": "auto: free routes first"}, "spend_up_to": SPEND}, ["brief"]),
    _t("media_change", "Change a poster in plain words: 'title: ...', 'time: ...', 'make it blue', 'phone size', 'remove subtitle'. One or more, separated by semicolons.",
       {"item": {"type": "string"}, "say": {"type": "string"}, "spend_up_to": SPEND}, ["item", "say"]),
    _t("media_moving_poster", "Turn a finished poster into a short clip. Free, no model.", {"item": {"type": "string"}, "seconds": {"type": "number"}}, ["item"]),
    _t("media_picture", "Pictures of a scene, without any words in them. Words belong on a poster: use media_poster for those.",
       {"scene": {"type": "string"}, "n": {"type": "integer"}, "size": {"enum": list(plan.SIZES)}, "style": {"enum": list(prompts.STYLES)}, "spend_up_to": SPEND}, ["scene"]),
    _t("media_clip", "A generated clip of 1 to 15 seconds. title and captions are set as real type on top. Say the price to the user first (it is billed per second).",
       {"scene": {"type": "string"}, "steps": {"type": "array", "items": {"type": "string"}}, "seconds": {"type": "integer"}, "size": {"enum": list(plaza.VIDEO_SIZES)}, "camera": {"type": "string"},
        "sound": {"type": "string"}, "title": {"type": "string"}, "captions": {"type": "array", "items": {"type": "string"}}, "first": {"type": "string", "description": "item/picture to start from"}, "spend_up_to": SPEND}, ["scene"]),
    _t("media_voice", "Read lines out loud, one file per line, with a time table.", {"text": {"type": "string"}, "voice": {"enum": list(plaza.VOICES)}, "speed": {"type": "number"}, "spend_up_to": SPEND}, ["text"]),
    _t("media_status", "How a job is going, or what it made.", {"item": {"type": "string"}}, ["item"]),
]
NAMES = {t["name"]: t for t in LIST}
PY = {"string": str, "number": (int, float), "integer": int, "array": list}


def wrong(name: str, args: dict) -> list[str]:
    """What is wrong with a tool call, in words the agent can act on."""
    sch = NAMES[name]["input_schema"]
    out = [f"{k} is missing" for k in sch["required"] if args.get(k) in (None, "", [])]
    for k, v in args.items():
        p = sch["properties"].get(k)
        if p is None:
            out.append(f"{k} is not an argument of {name}")
        elif "enum" in p and v not in p["enum"]:
            out.append(f"{k} must be one of {', '.join(map(str, p['enum']))}")
        elif "type" in p and (not isinstance(v, PY[p["type"]]) or isinstance(v, bool)):
            out.append(f"{k} must be a {p['type']}")
    return out
