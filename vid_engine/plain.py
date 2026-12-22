"""A film from the person's own lines: one line is one shot, the first line is the title.

`floor.py` and `planner.py` tell a ready-made example story. This is the way for everyday use: nothing is on screen or
read out that the person did not write. After `|` a line may carry other words for the voice:

    Safety week starts Monday
    Helmets on before the gate | Please put your helmet on before you reach the gate.
    安全周 9:16

A single paragraph is cut at its sentences. A model may turn a paragraph into shots (`work.write_own`); `unwritten()`
sends back every figure, link or address that is not in the brief.
"""
from __future__ import annotations

import re

from . import presets, spec as spec_mod, style as style_mod

CJK = re.compile(r"[\u3400-\u9fff]")
ASPECT = re.compile(r"(?<!\d)(16\s*[:：]\s*9|9\s*[:：]\s*16|4\s*[:：]\s*5)(?!\d)")
SETTING = re.compile(r"^\s*(?:尺寸|画幅|比例|size|aspect|format)\s*[:：]\s*(.*)$", re.I)
ASK = re.compile(r"^\s*(?:(?:请|麻烦)?(?:帮我|给我|我要|我想要?)?(?:做|拍|制作|生成|来)(?:一)?(?:个|条|段|部|支)?|"
                 r"(?:please\s+)?(?:can you\s+)?(?:make|create|produce|generate|i (?:need|want))\s+(?:me\s+)?(?:an?\s+)?)", re.I)
ABOUT = re.compile(r"^\s*(?:about\s+)?(?:\d+\s*[- ]?\s*(?:秒钟?|分钟|s\b|secs?\b|seconds?\b|mins?\b|minutes?\b)\s*(?:的|long)?\s*)?"
                   r"(?:(?:短片|短视频|视频(?!会议|号|通话)|宣传片)[，,]?\s*(?=[^\s]))?(?:(?:short|vertical|quick)\s+)*(?:(?:film|video|clip|reel|movie)\b\s*)?(?:(?:about|for|on|of|关于)\s*[:：]?\s*)?", re.I)
KIND = re.compile(r"(?:的)?(?:宣传片|短视频|小视频|视频|短片|短片|片子)$")
TALL = re.compile(r"竖版|竖屏|\b(?:vertical|portrait)\b", re.I)
LOOKS = {"light": "light-kinetic", "dark": "apple-reveal", "warm": "heartwarming", "bold": "hero-rescue"}
MUSIC = ("calm-ambient", "warm-piano", "clean-pulse", "upbeat-pluck", "none")
MAX_SHOTS, MAX_SECONDS = 24, 110.0


class PlainError(ValueError):
    pass


def tidy(s: str) -> str:
    """The person's words. Only the spacing and the long dash are put in order; nothing is taken out."""
    s = re.sub(r"\s*[\u2013\u2014]+\s*", "，" if CJK.search(s or "") else ", ", str(s or ""))
    return re.sub(r"\s+", " ", s).strip(" -*•·\t")


def seconds(text: str) -> float:
    """How long a line needs, read out or read by eye."""
    n = len(CJK.findall(text))
    words = len(re.findall(r"[A-Za-z0-9][\w.,:%'-]*", text))
    return round(max(2.4, n / 4.2 + words / 2.4 + 1.0), 2)


def _cut(line: str, room: int) -> list[str]:
    """A line that does not fit one screen becomes two shots, cut at a stop or a comma."""
    if len(line) <= room:
        return [line]
    for rx in (r"(?<=[。！？!?；;])\s*|(?<=\.)\s+", r"(?<=[，、,:：])\s*"):
        parts, out = [p for p in re.split(rx, line) if p.strip()], []
        if len(parts) < 2:
            continue
        for p in parts:
            if out and len(out[-1]) + len(p) < room:
                out[-1] = (out[-1] + ("" if CJK.search(p) else " ") + p).strip()
            else:
                out.append(p.strip())
        if all(len(p) <= room for p in out):
            return out
    raise PlainError(f"this line is too long for one screen, break it in two: {line[:40]}...")


def read(brief: str) -> dict:
    """{title, shots: [{show, say}], aspect, lang} by rules."""
    aspect, rows = None, []
    for raw in (brief or "").replace("\r", "").split("\n"):
        m = SETTING.match(raw)
        a = ASPECT.search(m[1] if m else raw)
        if a and (m or not aspect):
            aspect = re.sub(r"\s", "", a[1]).replace("：", ":")
        if m:
            continue
        if a and re.fullmatch(r"\s*", ASPECT.sub("", raw)):
            continue
        if raw.strip():
            rows.append(raw.strip())
    if not rows:
        raise PlainError("write the film first: one line is one shot, the first line is the title")
    if len(rows) == 1 and "|" not in rows[0]:
        one = ASPECT.sub("", rows[0]) if aspect else rows[0]
        parts = [p for p in re.split(r"(?<=[。！？!?])\s*|(?<=\.)\s+|\n", one) if p.strip()]
        if len(parts) == 1 and CJK.search(one):
            parts = [p for p in re.split(r"[，,；;]\s*", one) if p.strip()]
        rows = parts
    if ASK.match(rows[0]):
        if not aspect and TALL.search(rows[0]):
            aspect, rows[0] = "9:16", re.sub(r"\s+", " ", TALL.sub("", rows[0]))
        first = ABOUT.sub("", ASK.sub("", rows[0], count=1), count=1).strip()
        first = KIND.sub("", first.rstrip("。.!！，,：: ")).strip(" ：:，,")
        rows[0] = (first[:1].upper() + first[1:]) if first else rows[0]
        if not first:
            rows = rows[1:] or rows
    zh = bool(CJK.search(" ".join(rows)))
    room = 48 if zh else 120
    shots = []
    for r in rows:
        show, _, say = r.partition("|")
        show, say = tidy(show), tidy(say)
        if not show and not say:
            continue
        if say and show:
            if len(show) > room:
                raise PlainError(f"the words on screen are too long for one shot, shorten them: {show[:40]}...")
            shots.append({"show": show, "say": say})
            continue
        shots += [{"show": p, "say": p} for p in (re.sub(r"(?<![.。])[.。]$", "", x) for x in _cut(show or say, room)) if p]
    if len(shots) > MAX_SHOTS:
        raise PlainError(f"{len(shots)} shots are too many for one film ({MAX_SHOTS} at most): make two films")
    return {"title": shots[0]["show"], "shots": shots, "aspect": aspect, "lang": "zh" if zh else "en"}


def unwritten(shots: list[dict], brief: str) -> list[str]:
    """Figures, links and addresses in the shots that are not in the brief (the poster's own guard)."""
    from media_engine import plan
    lines = [x for s in shots for x in (s["show"], s["say"]) if x]
    bad = [b.split(": ", 1)[-1] for b in plan.untraced({"layout": "type", "text": {"lines": lines}, "facts": []}, brief)]
    low = brief.lower()
    bad += [u for x in lines for u in re.findall(r"(?:https?://|www\.)[^\s，。；]+", x, re.I) if u.lower() not in low]
    return list(dict.fromkeys(bad))


def build(got: dict, aspect: str | None = None, look: str = "light", music: str = "calm-ambient", voice: str = "silent",
          brand: str = "") -> dict:
    """The film spec of the shots. `voice` is an id of `voices.state()` or "silent"."""
    voice = "silent" if voice in ("", "none", None) else voice
    aspect = aspect or got.get("aspect") or "16:9"
    if aspect not in presets.EXPORT_PRESETS:
        raise PlainError("the film can be 16:9, 9:16 or 4:5")
    zh, shots = got["lang"] == "zh", got["shots"]
    pack = style_mod.load_pack(LOOKS.get(look, look if look in style_mod.pack_names() else "light-kinetic"))
    scenes = []
    for i, s in enumerate(shots):
        first, last = i == 0, i == len(shots) - 1
        sc = {"id": f"S{i + 1:02d}", "beat": "hook" if first else "payoff" if last and len(shots) > 2 else "product",
              "template": "kinetic_card" if first or (last and len(shots) > 3) else "stage_plate",
              "dur": max(seconds(s["show"]), seconds(s["say"]) if s["say"] else 0), "ss": 0.0,
              "motion": "kinetic_rise" if first or i % 2 else "blur_reveal",
              "transition": "cut" if first else ("wipe" if i % 3 == 0 else "cut"),
              "headline": s["show"], "no_caption": s["say"] == s["show"] or not s["show"]}
        if s["say"]:
            sc.update(vo_line=s["say"], speech_mode="vo", vo_voice=voice)      # "silent": captions, no sound
        if not first and not last and shots[0]["show"] != s["show"] and len(got["title"]) <= (18 if zh else 44):
            sc["kicker"] = got["title"]
        scenes.append(sc)
    total = sum(s["dur"] for s in scenes)
    if total > MAX_SECONDS:
        raise PlainError(f"this would run {total:.0f} seconds; {MAX_SECONDS:.0f} is the most for one film: cut some lines")
    said = " ".join(s["say"] for s in shots if s["say"])
    copy = list(dict.fromkeys(x for s in shots for x in (s["show"], s["say"]) if x)) + ([said] if said else [])
    theme = {k: pack["colors"][k] for k in ("bg", "surface", "ink", "muted", "accent", "accent2")}
    if style_mod.contrast_ratio(theme["accent"], theme["bg"]) < 4.5:       # small type is set in the accent
        theme["accent"] = _darker(theme["accent"], theme["bg"])
    if zh:
        theme.update({k: "Noto Sans CJK SC" for k in ("font_title", "font_body", "font_caption")})
    return spec_mod.normalise({
        "kind": "film",
        "meta": {"title": got["title"][:80], "slug": re.sub(r"[^a-z0-9]+", "-", got["title"].lower()).strip("-")[:40] or "film",
                 "lang": got["lang"], "aspect": aspect, "fps": presets.EXPORT_PRESETS[aspect]["fps"], "spec_work": False,
                 "concept_film": False, "dramatised": False, "own_words": True, "social_cut": aspect != "16:9"},
        "style": {"pack": pack["name"], "theme": theme, "brand": {"name": tidy(brand)[:40]} if brand else {}},
        "assets": [], "scenes": scenes, "titles": [], "sfx": [], "moves": [],
        "vo": {"script": said, "voice": voice, "speed": 0.97, "enabled": bool(said), "breaths": False},
        "captions": {"style": "clean", "enabled": any(not s["no_caption"] for s in scenes)},
        "music": {"track": music if music in MUSIC else "calm-ambient", "licence": "mixkit", "volume": 0.22, "duck": True},
        "onscreen_copy": copy,
    })


def _darker(hexc: str, bg: str) -> str:
    rgb = [int(hexc[i:i + 2], 16) for i in (1, 3, 5)]
    for _ in range(24):
        out = "#%02X%02X%02X" % tuple(rgb)
        if style_mod.contrast_ratio(out, bg) >= 4.6:
            return out
        rgb = [int(v * .92) for v in rgb]
    return "#111827"
