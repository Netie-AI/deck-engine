"""Deterministic rules-made storyboard and `film.json` builder (the floor: no model, no keys).

Turns gathered intake answers (`brief`, `audience`, `story`, `style`, `length`, `aspect`, `assets`, `claims`)
into a governed `film.json` with a 剧情 structure (Warm / Twist / Payoff, S1..S8), a `chat_conversation`
scene (captions only), Apple-style beat cuts, scale slam, logo swipe and logo morph, and verbatim copy.
"""
from __future__ import annotations

import re

from . import presets, spec as spec_mod, structures, style as style_mod

DASH_CLEAN_RX = re.compile(r"[\u2013\u2014]+")
URL_STRIP_RX = re.compile(r"https?://\S+|www\.\S+|\b[\w.+-]+@[\w-]+\.[A-Za-z]{2,}\b", re.I)


def clean_copy(text: str) -> str:
    """Normalise dashes to ASCII '-' and strip URLs/emails so floor copy never violates Rule 0."""
    s = DASH_CLEAN_RX.sub(" - ", str(text or ""))
    s = URL_STRIP_RX.sub("", s)
    s = re.sub(r"\bup\s+to\b", "", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip(" -|,;")


def _parse_claims(raw_claims, brief: str, brand_name: str, lang: str) -> list[str]:
    items: list[str] = []
    if isinstance(raw_claims, list):
        for c in raw_claims:
            cc = clean_copy(str(c))
            if cc:
                items.append(cc)
    elif isinstance(raw_claims, str) and raw_claims.strip():
        for part in re.split(r"[|\n;；]+", raw_claims):
            cc = clean_copy(part)
            if cc:
                items.append(cc)

    if not items and brief:
        for sent in re.split(r"[.!?\n。！？]+", brief):
            cc = clean_copy(sent)
            if 3 <= len(cc) <= 68:
                items.append(cc)

    zh = lang == "zh"
    defaults = (
        [
            f"{brand_name}真实工作流",
            "三分钟完成核对与备货",
            "每一单均经人工复核",
            "告别漫长排队等待",
        ]
        if zh else
        [
            "Ready in 3 minutes",
            "Every order checked before pickup",
            "Real status on one screen",
            "Built for busy daily teams",
        ]
    )
    for d in defaults:
        if len(items) >= 4:
            break
        if d not in items:
            items.append(d)
    return items[:10]


def _brand_from_brief(brief: str, given: str = "", lang: str = "en") -> str:
    if given and clean_copy(given):
        return clean_copy(given)[:36]
    m = re.search(
        r"(?:for|about|brand|client)\s+([A-Z][A-Za-z0-9 &]{2,28}?)(?=\s+(?:showing|about|how|that|who|in|on|with|to)\b|[,.!(]|$)",
        brief or "",
    )
    if m:
        return clean_copy(m.group(1))[:36]
    zh_m = re.search(r"(?:为|给|关于)([\u4e00-\u9fffA-Za-z0-9]{2,14}?)(?:做|制作|拍|生成)", brief or "")
    if zh_m:
        return clean_copy(zh_m.group(1))[:24]
    return "示例品牌" if lang == "zh" else "Northgate Studio"


def _parse_duration(raw_len) -> float:
    if isinstance(raw_len, (int, float)) and 4 <= float(raw_len) <= 120:
        return float(raw_len)
    s = str(raw_len or "")
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", s)]
    if len(nums) >= 2 and 10 <= nums[0] < nums[1] <= 90:
        return round((nums[0] + nums[1]) / 2.0, 1)
    if nums and 4 <= nums[0] <= 120:
        return nums[0]
    return 24.0


def build_storyboard(intake: dict) -> dict:
    """Create a structured 5-beat storyboard & flow from intake slots."""
    lang = "zh" if str(intake.get("lang") or "").lower().startswith("zh") else "en"
    zh = lang == "zh"
    brief = clean_copy(intake.get("brief") or "")
    brand_name = _brand_from_brief(brief, str(intake.get("brand_name") or ""), lang)
    st = structures.resolve(intake.get("story") or intake.get("structure") or "twist")
    total_s = _parse_duration(intake.get("length") or 24.0)
    beats = structures.allocate_durations(st["id"], total_s)
    claims = _parse_claims(intake.get("claims"), brief, brand_name, lang)

    c0 = claims[0]
    c1 = claims[1 % len(claims)]
    c2 = claims[2 % len(claims)]
    c3 = claims[3 % len(claims)]

    device = "laptop" if "laptop" in str(intake.get("assets") or "").lower() or "电脑" in str(intake.get("assets") or "") else "phone"
    chat_msgs = intake.get("chat_messages")
    if not isinstance(chat_msgs, list) or not chat_msgs:
        chat_msgs = (
            [
                {"sender": "them", "text": "今天还要在窗口排很久吗？"},
                {"sender": "me", "text": c1},
                {"sender": "me", "text": c0},
            ]
            if zh else
            [
                {"sender": "them", "text": "Still waiting in the morning queue?"},
                {"sender": "me", "text": c1},
                {"sender": "me", "text": c0},
            ]
        )
    else:
        chat_msgs = [{"sender": "me" if m.get("sender") == "me" else "them", "text": clean_copy(m.get("text", ""))}
                     for m in chat_msgs if clean_copy(m.get("text", ""))]

    story_beats = []
    for idx, b in enumerate(beats):
        role = b["role"]
        tpl = b["template"]
        if role == "hook":
            headline = c3 if st["arc"] == "twist" else c0
            vo_line = ("表面看似安静等待，其实准备早已开始。" if zh
                       else "A quiet counter at opening time can look like a delay.")
        elif tpl == "chat_conversation":
            headline = c1
            vo_line = ""   # captions-only beat
        elif role == "twist":
            headline = c1
            vo_line = ("换个角度看，每一份需求都已提前复核。" if zh
                       else "Behind the scenes, every regular order was checked before arrival.")
        elif role == "product":
            headline = c0
            vo_line = (f"{c0}，{c2}。" if zh else f"{c0}. {c2}.")
        else:
            headline = brand_name
            vo_line = (f"{brand_name}，{c0}。" if zh else f"{brand_name}. {c0}.")

        story_beats.append({
            "index": idx + 1,
            "id": f"s{idx + 1}",
            "role": role,
            "template": tpl,
            "start": b["start"],
            "dur": b["dur"],
            "motion": b["motion"],
            "headline": headline,
            "vo_line": vo_line,
            "device": device if tpl in ("chat_conversation", "product_stage") else "",
            "chat_messages": chat_msgs if tpl == "chat_conversation" else [],
            "why": b["hint"],
        })

    cause_chain = (
        f"因开场呈现日常痛点，观众产生悬念；通过屏幕真实对话与后台视角反转，最终由 {brand_name} 兑现“{c0}”。"
        if zh else
        f"Because beat 1 opens on an everyday wait, the viewer expects friction; because the chat and backstage turn reveal pre-checked care, {brand_name} proves '{c0}'."
    )
    return {
        "arc": st["arc"],
        "structure": st["id"],
        "structure_name": st["name"][lang],
        "brand_name": brand_name,
        "total_s": total_s,
        "cause_chain": cause_chain,
        "twist_seed": ("首幕背景中已备好核对标签，与收尾呼应。" if zh else "A checked tray badge sits visible in shot 1, paying off at the turn."),
        "claims": claims,
        "beats": story_beats,
    }


def build_spec(intake: dict) -> dict:
    """Compile intake + storyboard into a validated `film.json` whose `onscreen_copy` matches verbatim."""
    lang = "zh" if str(intake.get("lang") or "").lower().startswith("zh") else "en"
    zh = lang == "zh"
    pack_name = str(intake.get("style") or intake.get("pack") or "apple-reveal").strip()
    if pack_name not in style_mod.pack_names():
        pack_name = "apple-reveal"
    pack = style_mod.load_pack(pack_name)

    aspect = str(intake.get("aspect") or "16:9").strip()
    if aspect not in presets.EXPORT_PRESETS:
        aspect = "16:9"

    sb = intake.get("storyboard") if isinstance(intake.get("storyboard"), dict) and intake["storyboard"].get("beats") else build_storyboard(intake)
    brand_name = sb["brand_name"]
    claims = sb["claims"]
    c0 = claims[0]
    c1 = claims[1 % len(claims)]
    c2 = claims[2 % len(claims)]
    c3 = claims[3 % len(claims)]

    spec_work = bool(intake.get("spec_work", True))
    concept_label = clean_copy(intake.get("concept_label") or ("Concept by Netie" if spec_work else ""))

    approved: list[str] = []

    def approve(text: str) -> str:
        t = clean_copy(text)
        if t and t not in approved:
            approved.append(t)
        return t

    for c in claims:
        approve(c)

    scenes: list[dict] = []
    transitions = ["cut", "logo_swipe", "cut", "flash_cut", "logo_morph"]
    for i, b in enumerate(sb["beats"]):
        tpl = b["template"]
        trn = transitions[i % len(transitions)]
        sc: dict = {
            "id": b["id"],
            "beat": b["role"],
            "template": tpl,
            "dur": b["dur"],
            "ss": 0.0,
            "motion": b["motion"],
            "transition": "cut" if i == 0 else trn,
        }
        if b.get("vo_line"):
            sc["vo_line"] = clean_copy(b["vo_line"])
            approve(sc["vo_line"])

        if tpl == "stage_plate":
            kicker = approve("08:00" if i == 0 else ("真相揭晓" if zh else "THE TURN"))
            headline = approve(b["headline"])
            subline = approve(c2 if i > 0 else c1)
            beat_chips = [approve(kicker), approve(c0), approve(c1)]
            sc.update({
                "kicker": kicker,
                "headline": headline,
                "subline": subline,
                "visual": {"mood": pack_name, "beats": beat_chips},
            })
        elif tpl == "chat_conversation":
            sc["captions_only"] = True
            hdr = approve(brand_name)
            msgs = [{"sender": m["sender"], "text": approve(m["text"])} for m in b["chat_messages"]]
            cap_line = approve(c1)
            sc["caption"] = cap_line
            sc["chat"] = {
                "device": b.get("device") or "phone",
                "header": hdr,
                "messages": msgs,
            }
        elif tpl == "split_compare":
            left_l = approve("表面印象" if zh else "FIRST GLANCE")
            left_t = approve(c3)
            right_l = approve("背后准备" if zh else "BEHIND THE GLASS")
            right_t = approve(c1)
            sc["headline"] = approve(b["headline"])
            sc["split"] = {
                "left_label": left_l,
                "left_text": left_t,
                "right_label": right_l,
                "right_text": right_t,
            }
        elif tpl == "product_stage":
            win_t = approve(brand_name)
            sc["kicker"] = approve("实机画面" if zh else "LIVE WORKFLOW")
            sc["headline"] = approve(c0)
            sc["product"] = {
                "device": b.get("device") or "laptop",
                "window_title": win_t,
                "cards": [
                    {"label": approve("状态" if zh else "STATUS"), "value": approve(c0), "note": approve(c1)},
                    {"label": approve("保障" if zh else "CHECK"), "value": approve(c2), "note": approve(brand_name)},
                ],
            }
        elif tpl == "kinetic_card":
            sc["kicker"] = approve("关键数字" if zh else "KEY PROOF")
            sc["headline"] = approve(b["headline"])
            sc["subline"] = approve(c2)
            sc["visual"] = {"beats": [approve(c0), approve(c1), approve(c2)]}
        elif tpl == "end_card":
            sc["headline"] = approve(c0)
            sc["subline"] = approve(c2)
            approve(brand_name)
            if spec_work and concept_label:
                approve(concept_label)

        scenes.append(sc)

    # Place one kinetic accent title overlay on the product beat
    prod_beat = next((b for b in sb["beats"] if b["role"] == "product"), sb["beats"][-2])
    titles = [{
        "id": "t1",
        "text": approve(c0),
        "at": round(prod_beat["start"] + 0.35, 2),
        "dur": round(max(1.4, min(2.8, prod_beat["dur"] - 0.5)), 2),
        "place": "top-center" if aspect != "16:9" else "neg-space",
        "motion": "scale_slam",
        "size_pct": 0.052,
    }]

    end_beat = sb["beats"][-1]
    moves = [{
        "id": "m1",
        "move": "logo_morph",
        "at": round(end_beat["start"], 2),
        "dur": round(min(1.2, end_beat["dur"] * 0.5), 2),
        "target": "brand",
        "text": approve(brand_name),
    }]

    vo_script = " ".join(s["vo_line"] for s in scenes if s.get("vo_line")).strip()
    if vo_script:
        approve(vo_script)

    logo_initials = "".join(w[0] for w in re.findall(r"[A-Za-z0-9\u4e00-\u9fff]+", brand_name)[:2]).upper() or "VS"
    voice_id = str(intake.get("vo_voice") or ("zf_xiaobei" if zh else "bf_emma"))
    music_track = str(intake.get("music_track") or pack.get("music") or "warm-piano")

    raw_spec = {
        "kind": "film",
        "meta": {
            "slug": re.sub(r"[^a-z0-9\-]+", "-", brand_name.lower()).strip("-") or "film-demo",
            "title": f"{brand_name} - {c0}"[:80],
            "audience": clean_copy(intake.get("audience") or ("移动端目标受众" if zh else "Customers on mobile and web")),
            "lang": lang,
            "aspect": aspect,
            "fps": presets.EXPORT_PRESETS[aspect]["fps"],
            "target_s": sb["total_s"],
            "spec_work": spec_work,
            "concept_label": concept_label,
            "source": "Fictional example data, not real",
        },
        "style": {
            "pack": pack_name,
            "structure": sb["structure"],
            "arc": sb["arc"],
            "brand": {
                "name": brand_name,
                "logo_text": logo_initials,
                "accent": intake.get("accent") or pack["colors"]["accent"],
                "accent2": pack["colors"]["accent2"],
            },
            "theme": {
                "bg": pack["colors"]["bg"],
                "surface": pack["colors"]["surface"],
                "ink": pack["colors"]["ink"],
                "muted": pack["colors"]["muted"],
                "accent": intake.get("accent") or pack["colors"]["accent"],
                "accent2": pack["colors"]["accent2"],
                "font_title": intake.get("font_title") or pack["fonts"]["title"],
                "font_body": intake.get("font_body") or pack["fonts"]["body"],
                "font_caption": intake.get("font_caption") or pack["fonts"]["caption"],
                "default_motion": pack["motion"]["default_motion"],
                "default_transition": pack["motion"]["default_transition"],
                "caption_style": intake.get("caption_style") or pack["motion"]["caption_style"],
                "bpm": int(intake.get("bpm") or pack["motion"]["bpm"]),
            },
        },
        "storyboard": sb,
        "assets": intake.get("asset_list") or [],
        "scenes": scenes,
        "titles": titles,
        "moves": moves,
        "vo": {
            "script": vo_script,
            "voice": voice_id,
            "speed": 0.97,
            "delay": 0.25,
            "enabled": voice_id != "none" and bool(vo_script),
        },
        "captions": {
            "style": intake.get("caption_style") or pack["motion"]["caption_style"],
            "enabled": (intake.get("caption_style") or pack["motion"]["caption_style"]) != "none",
        },
        "music": {
            "track": music_track,
            "licence": "mixkit",
            "mixkit_id": (
                0 if music_track == "none"
                else int(intake.get("mixkit_id") or 32)
            ),
            "volume": 0.22,
            "duck": True,
        },
        "onscreen_copy": approved,
    }
    return spec_mod.normalise(raw_spec)
