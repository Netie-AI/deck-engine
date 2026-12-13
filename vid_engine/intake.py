"""Conversational intake for `vid_engine`: gathers audience, story, style, length, assets and claims.

Built on `deck_engine.studio.harness.ConversationalIntake` so a user can describe a video in a chat
conversation, get targeted follow-up questions for whichever of the 6 slots are missing, answer in prose
or option pills, and immediately receive a storyboard + flow + draft `film.json`.
"""
from __future__ import annotations

import re

from deck_engine.studio import harness

from . import audio, floor, presets, structures, style as style_mod


def _extract_audience(msg: str, _slots: dict) -> str | None:
    m = re.search(
        r"(?:audience|for\s+busy|viewers?|target|面向|受众)\s*[:：]?\s*([^.!?\n;；]{4,80})",
        msg, re.I,
    )
    if m:
        return floor.clean_copy(m.group(1))
    low = msg.lower()
    for kw, label in (
        ("mobile social", "Customers on mobile social"),
        ("seniors", "Busy families and seniors on mobile"),
        ("b2b", "B2B decision makers on web and LinkedIn"),
        ("landing page", "Website visitors on landing page"),
        ("internal", "Internal team and stakeholders"),
    ):
        if kw in low:
            return label
    return None


def _extract_story(msg: str, _slots: dict) -> str | None:
    m = re.search(r"\b(S[1-8])\b", msg)
    if m:
        return m.group(1).upper()
    low = msg.lower()
    if any(w in low for w in ("misdirection", "twist", "re-read", "反转", "误读")):
        return "S1"
    if any(w in low for w in ("small object", "warm", "heartwarming", "暖心", "物件")):
        return "S2"
    if any(w in low for w in ("role reversal", "角色反转")):
        return "S3"
    if any(w in low for w in ("time-jump", "years later", "时间跳跃")):
        return "S4"
    if any(w in low for w in ("callback", "细节回调")):
        return "S5"
    if any(w in low for w in ("product as stage", "payoff", "ui narrates", "产品即舞台", "兑现")):
        return "S6"
    if any(w in low for w in ("question first", "设疑")):
        return "S7"
    if any(w in low for w in ("literal pun", "deadpan", "字面梗")):
        return "S8"
    return None


def _extract_style(msg: str, _slots: dict) -> str | None:
    low = msg.lower()
    for p in style_mod.pack_names():
        if p in low:
            return p
    if "apple" in low or "calm reveal" in low or "克制" in msg:
        return "apple-reveal"
    if "heartwarming" in low or "暖心" in msg:
        return "heartwarming"
    if "deadpan" in low or "comedy" in low or "幽默" in msg:
        return "deadpan-comedy"
    if "rescue" in low or "破局" in msg:
        return "hero-rescue"
    if "behind" in low or "幕后" in msg:
        return "behind-the-scenes"
    if "chat story" in low or "对话叙事" in msg:
        return "chat-story"
    return None


def _extract_length(msg: str, slots: dict) -> str | None:
    aspect_m = re.search(r"\b(16:9|9:16|4:5)\b", msg)
    dur_m = re.search(r"\b(\d{1,3})\s*(?:s|sec|seconds?|秒)\b", msg, re.I)
    if aspect_m:
        slots["aspect"] = aspect_m.group(1)
    if dur_m or aspect_m:
        d = dur_m.group(1) + "s" if dur_m else str(slots.get("length") or "24s").split()[0]
        asp = slots.get("aspect") or "16:9"
        return f"{d} ({asp})"
    return None


def _extract_assets(msg: str, slots: dict) -> str | None:
    low = msg.lower()
    hits = []
    if any(w in low for w in ("phone chat", "chat", "messages", "对话", "手机")):
        hits.append("phone chat")
    if any(w in low for w in ("laptop", "product stage", "screen capture", "dashboard", "实机", "电脑")):
        hits.append("product stage")
    for v in audio.KOKORO_VOICES:
        if v in low:
            slots["vo_voice"] = v
            hits.append(f"VO:{v}")
    for tr in audio.MIXKIT_TRACKS:
        if tr in low:
            slots["music_track"] = tr
            hits.append(f"music:{tr}")
    if "mixkit" in low or "piano" in low or "配乐" in msg:
        hits.append("Mixkit music")
    if "kokoro" in low or "voiceover" in low or "emma" in low or "配音" in msg:
        slots.setdefault("vo_voice", "bf_emma")
        hits.append("VO:bf_emma")
    return ", ".join(hits) if hits else None


def _extract_claims(msg: str, _slots: dict) -> list[str] | None:
    m = re.search(r"(?:claims?|approved\s+copy|on-?screen\s+copy|文案|主张)\s*[:：]\s*(.+)", msg, re.I | re.S)
    if m:
        parts = [floor.clean_copy(p) for p in re.split(r"[|\n;；]+", m.group(1)) if floor.clean_copy(p)]
        if parts:
            return parts[:8]
    quoted = [floor.clean_copy(q) for q in re.findall(r'"([^"]{4,64})"', msg) if floor.clean_copy(q)]
    if len(quoted) >= 2:
        return quoted[:8]
    return None


VIDEO_SLOTS = [
    harness.IntakeSlot(
        key="audience",
        question_en="Who is the audience and where will they watch?",
        question_zh="目标观众是谁？主要在哪个场景观看？",
        options_en=[
            "Customers on mobile social",
            "Website visitors on a landing page",
            "B2B buyers and decision makers",
            "Internal team or store visitors",
        ],
        options_zh=["移动端社交平台用户", "官网落地页访客", "B2B 客户与决策者", "内部团队或门店访客"],
        extract=_extract_audience,
        default="Customers on mobile social",
        recommended=0,
    ),
    harness.IntakeSlot(
        key="story",
        question_en="Which 剧情 story structure fits best (warm, twist or payoff)?",
        question_zh="选择哪种剧情结构（暖心、反转、兑现）？",
        options_en=[
            "Twist - S1 Misdirection Reveal",
            "Warm - S2 Small Object Carries It",
            "Payoff - S6 Product as Stage",
            "Twist - S7 Question First",
        ],
        options_zh=[
            "反转 - S1 误读反转",
            "暖心 - S2 小物件载意",
            "兑现 - S6 产品即舞台",
            "反转 - S7 设疑再揭晓",
        ],
        extract=_extract_story,
        default="S1",
        recommended=0,
    ),
    harness.IntakeSlot(
        key="style",
        question_en="Which visual and motion style pack should we use?",
        question_zh="采用哪种视觉与动效风格包？",
        options_en=[
            "apple-reveal (Apple calm reveal + beat cuts)",
            "heartwarming (Warm cinema + piano)",
            "deadpan-comedy (Snappy cuts + scale slams)",
            "chat-story (Phone/laptop chat focus)",
        ],
        options_zh=[
            "apple-reveal（Apple 克制揭示 + 节拍硬切）",
            "heartwarming（暖心电影感 + 钢琴）",
            "deadpan-comedy（冷面幽默 + 重拍缩放）",
            "chat-story（屏幕对话主叙事）",
        ],
        extract=_extract_style,
        default="apple-reveal",
        recommended=0,
    ),
    harness.IntakeSlot(
        key="length",
        question_en="Target video length and export aspect ratio?",
        question_zh="目标时长与导出画幅比例？",
        options_en=[
            "24s (16:9)",
            "24s (9:16)",
            "24s (4:5)",
            "15s (9:16)",
        ],
        options_zh=[
            "24s (16:9)",
            "24s (9:16)",
            "24s (4:5)",
            "15s (9:16)",
        ],
        extract=_extract_length,
        default="24s (16:9)",
        recommended=0,
    ),
    harness.IntakeSlot(
        key="assets",
        question_en="Which scenes, voiceover and music should carry the film?",
        question_zh="使用哪些画面模板、配音与配乐？",
        options_en=[
            "Phone chat (captions only) + live product stage + Kokoro Emma VO + Mixkit piano",
            "Laptop product stage + phone chat + Kokoro Adam VO + Mixkit clean pulse",
            "Captions-only chat & kinetic cards + Mixkit ambient (no VO)",
        ],
        options_zh=[
            "手机对话幕（纯字幕）+ 实机舞台 + Kokoro 配音 + Mixkit 钢琴",
            "电脑实机舞台 + 手机对话 + 男声配音 + 轻快律动配乐",
            "纯字幕对话与动态字卡 + 环境配乐（无配音）",
        ],
        extract=_extract_assets,
        default="Phone chat (captions only) + live product stage + Kokoro Emma VO + Mixkit piano",
        recommended=0,
    ),
    harness.IntakeSlot(
        key="claims",
        question_en="Confirm verbatim approved on-screen claims (separated by | in chat or pick below):",
        question_zh="确认允许逐字上屏的核准文案（可在对话框用 | 分隔输入，或选择预设）：",
        options_en=[
            "Ready in 3 minutes | Every order checked before pickup | Real status on one screen",
            "Same-day dispatch | Checked twice before shipping | Live tracking on mobile",
        ],
        options_zh=[
            "三分钟完成核对与备货 | 每一单均经人工复核 | 实时进度一屏可见",
            "当日核验发出 | 出库双重检查 | 手机实时追踪",
        ],
        extract=_extract_claims,
        default=["Ready in 3 minutes", "Every order checked before pickup", "Real status on one screen"],
        recommended=0,
    ),
]

ENGINE = harness.ConversationalIntake(slots=VIDEO_SLOTS)


def normalise_slots(raw_slots: dict) -> dict:
    """Normalise human option labels inside `slots` into canonical engine ids."""
    s = dict(raw_slots or {})
    # Story
    st_def = structures.resolve(str(s.get("story") or "S1"))
    s["story"] = st_def["id"]

    # Style pack
    raw_style = str(s.get("style") or "apple-reveal").lower()
    picked_pack = "apple-reveal"
    for p in style_mod.pack_names():
        if p in raw_style:
            picked_pack = p
            break
    s["style"] = picked_pack

    # Length & aspect
    raw_len = str(s.get("length") or "24s (16:9)")
    asp_m = re.search(r"(16:9|9:16|4:5)", raw_len)
    if asp_m and not s.get("aspect"):
        s["aspect"] = asp_m.group(1)
    s.setdefault("aspect", "16:9")

    # Assets -> device, voice, music
    raw_assets = str(s.get("assets") or "").lower()
    if "no vo" in raw_assets or "无配音" in raw_assets:
        s["vo_voice"] = "none"
    elif "adam" in raw_assets or "男声" in raw_assets:
        s["vo_voice"] = "am_adam"
    else:
        s.setdefault("vo_voice", "zf_xiaobei" if s.get("lang") == "zh" else "bf_emma")

    if "clean pulse" in raw_assets or "律动" in raw_assets:
        s.setdefault("music_track", "clean-pulse")
    elif "ambient" in raw_assets or "环境" in raw_assets:
        s.setdefault("music_track", "calm-ambient")
    else:
        s.setdefault("music_track", "warm-piano")

    # Claims
    raw_claims = s.get("claims")
    if isinstance(raw_claims, str):
        s["claims"] = [floor.clean_copy(x) for x in re.split(r"[|\n;；]+", raw_claims) if floor.clean_copy(x)]
    elif isinstance(raw_claims, list):
        s["claims"] = [floor.clean_copy(str(x)) for x in raw_claims if floor.clean_copy(str(x))]

    return s


def start_or_turn(state: dict | None = None, message: str = "",
                  answers: dict | None = None, settle: bool = False,
                  lang: str = "en") -> dict:
    """Run one conversational intake turn; attach `storyboard` when ready."""
    st = state if isinstance(state, dict) and "slots" in state else ENGINE.new_state(lang=lang)
    ENGINE.turn(st, message=message, answers=answers, settle=settle)
    if st["ready"]:
        norm = normalise_slots({**st["slots"], "lang": st["lang"]})
        st["normalised"] = norm
        st["storyboard"] = floor.build_storyboard(norm)
    return st
