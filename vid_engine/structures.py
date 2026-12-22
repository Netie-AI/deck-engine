"""剧情 (story-driven) video structures: Warm, Twist and Payoff arcs, plus named S1..S8 structures.

Distilled from the Netie 剧情 case research:
- Warm (`暖心`):   S2 Small Object Carries It (`小物件载意`), S5 Everyday Detail Callback (`日常细节回调`)
- Twist (`反转`):  S1 Misdirection Reveal (`误读反转`), S3 Role Reversal (`角色反转`), S7 Question First (`设疑再揭晓`)
- Payoff (`兑现`): S4 Time-Jump Payoff (`时间跳跃回报`), S6 Product as Stage (`产品即舞台`), S8 Literal Pun (`字面梗`)

Every structure defines:
- `arc`: one of `warm`, `twist`, `payoff`
- `hook_rule`: first 2 seconds show an action, object or question (never a static logo card first)
- `twist_test`: how the ending changes or deepens the opening beat
- `beats`: proportional beat slots `(role, weight, default_template, default_motion, prompt_hint)`
"""
from __future__ import annotations

ARCS: dict[str, dict] = {
    "warm": {
        "id": "warm",
        "label": {"en": "Warm (Human Care)", "zh": "暖心剧情"},
        "default_structure": "S2",
        "structures": ["S2", "S5"],
        "about": {
            "en": "Restrained human detail or everyday object carries quiet care before the brand arrives.",
            "zh": "以克制的日常物件或细节承载心意，品牌在收尾自然落点。",
        },
    },
    "twist": {
        "id": "twist",
        "label": {"en": "Twist (Re-read Reveal)", "zh": "反转剧情"},
        "default_structure": "S1",
        "structures": ["S1", "S3", "S7"],
        "about": {
            "en": "Opens on an apparent problem or odd action; the late reveal recasts what the first shot meant.",
            "zh": "开场制造误读或悬念，后半程揭晓真相，让观众重读第一幕。",
        },
    },
    "payoff": {
        "id": "payoff",
        "label": {"en": "Payoff (Product Stage / Return)", "zh": "兑现剧情"},
        "default_structure": "S6",
        "structures": ["S6", "S4", "S8"],
        "about": {
            "en": "Real product UI or chat exchange drives the story step by step to a concrete human payoff.",
            "zh": "真实界面或对话推进叙事，最终兑现清晰结果。",
        },
    },
}

STRUCTURES: dict[str, dict] = {
    "S1": {
        "id": "S1",
        "arc": "twist",
        "name": {"en": "Misdirection Reveal", "zh": "误读反转"},
        "summary": {
            "en": "A situation looks wrong at first; replaying it from the other side shows the quiet care and the tool behind it.",
            "zh": "开场看似冷漠或异常，换个视角重看才发现背后早已备好关怀与工具支撑。",
        },
        "twist_test": "Seeing the final beat changes the viewer's judgement of shot 1.",
        "beats": [
            {"role": "hook", "weight": 0.17, "template": "stage_plate", "motion": "hard_cuts_beat",
             "hint": "Show the apparent wait or misread moment in the first 2 seconds; plant the twist clue."},
            {"role": "warm", "weight": 0.21, "template": "chat_conversation", "motion": "blur_reveal",
             "hint": "Deepen the moment through messages on a phone or laptop screen (captions only)."},
            {"role": "twist", "weight": 0.22, "template": "split_compare", "motion": "logo_swipe",
             "hint": "Flip the perspective: show what was actually happening behind the scenes."},
            {"role": "product", "weight": 0.23, "template": "product_stage", "motion": "scale_slam",
             "hint": "Show the real product workflow that made the fast care possible."},
            {"role": "payoff", "weight": 0.17, "template": "end_card", "motion": "logo_morph",
             "hint": "Close on the human payoff and clean brand lockup."},
        ],
    },
    "S2": {
        "id": "S2",
        "arc": "warm",
        "name": {"en": "Small Object Carries It", "zh": "小物件载意"},
        "summary": {
            "en": "One plain everyday object travels through the day and, opened near the end, carries the meaning.",
            "zh": "一件朴素日常物件贯穿全片，打开时承载真实心意，不直接煽情。",
        },
        "twist_test": "The plain object introduced in shot 1 reveals its quiet purpose in the payoff.",
        "beats": [
            {"role": "hook", "weight": 0.18, "template": "stage_plate", "motion": "ken_burns",
             "hint": "Introduce the plain object with a small visual question."},
            {"role": "warm", "weight": 0.24, "template": "chat_conversation", "motion": "blur_reveal",
             "hint": "Follow the day through quiet family or team messages (captions only)."},
            {"role": "twist", "weight": 0.20, "template": "stage_plate", "motion": "kinetic_rise",
             "hint": "Open or hand over the object to reveal what was kept safe inside."},
            {"role": "product", "weight": 0.21, "template": "product_stage", "motion": "blur_reveal",
             "hint": "Show the product beat that keeps that care reliable every week."},
            {"role": "payoff", "weight": 0.17, "template": "end_card", "motion": "logo_morph",
             "hint": "Restrained closing line and brand emblem."},
        ],
    },
    "S3": {
        "id": "S3",
        "arc": "twist",
        "name": {"en": "Role Reversal", "zh": "角色反转"},
        "summary": {
            "en": "Hold the viewer in an assumption about who helps whom, then flip the roles in the last third.",
            "zh": "前三分之二让观众默认谁是求助者，最后三分之一反转双方角色。",
        },
        "twist_test": "Giver and receiver swap roles at the turn.",
        "beats": [
            {"role": "hook", "weight": 0.18, "template": "stage_plate", "motion": "hard_cuts_beat",
             "hint": "Open on the assumed helper and receiver in mid-action."},
            {"role": "warm", "weight": 0.22, "template": "chat_conversation", "motion": "blur_reveal",
             "hint": "Build the expectation via short chat messages on screen."},
            {"role": "twist", "weight": 0.22, "template": "split_compare", "motion": "scale_slam",
             "hint": "Flip who was actually preparing everything for whom."},
            {"role": "product", "weight": 0.21, "template": "product_stage", "motion": "logo_swipe",
             "hint": "Show the real screen enabling the new role."},
            {"role": "payoff", "weight": 0.17, "template": "end_card", "motion": "logo_morph",
             "hint": "Warm closing claim and brand mark."},
        ],
    },
    "S4": {
        "id": "S4",
        "arc": "payoff",
        "name": {"en": "Time-Jump Payoff", "zh": "时间跳跃回报"},
        "summary": {
            "en": "An early act of care, a clean time jump ('seasons later'), and that care returned through the product.",
            "zh": "早年的善意或坚持，跨越时间后得到回响，产品见证持续守护。",
        },
        "twist_test": "Care planted in beat 1 returns across time in beat 4.",
        "beats": [
            {"role": "hook", "weight": 0.19, "template": "stage_plate", "motion": "ken_burns",
             "hint": "Moment A: a concrete act of care."},
            {"role": "warm", "weight": 0.18, "template": "kinetic_card", "motion": "mask_wipe_type",
             "hint": "Time bridge card without invented numbers."},
            {"role": "twist", "weight": 0.23, "template": "chat_conversation", "motion": "blur_reveal",
             "hint": "Moment B: messages reconnect and return the care."},
            {"role": "product", "weight": 0.23, "template": "product_stage", "motion": "kinetic_rise",
             "hint": "Product stage showing continuity and history."},
            {"role": "payoff", "weight": 0.17, "template": "end_card", "motion": "logo_morph",
             "hint": "Closing payoff card."},
        ],
    },
    "S5": {
        "id": "S5",
        "arc": "warm",
        "name": {"en": "Everyday Detail Callback", "zh": "日常细节回调"},
        "summary": {
            "en": "Plant a small gesture or phrase in the first 4 seconds, repeat it quietly, and pay it off with new weight.",
            "zh": "前4秒埋下一个日常动作或口头禅，安静重复后在收尾赋予新含义。",
        },
        "twist_test": "The repeated everyday detail lands with new emotional meaning at 75%.",
        "beats": [
            {"role": "hook", "weight": 0.18, "template": "stage_plate", "motion": "blur_reveal",
             "hint": "Plant the small gesture or phrase in the opening 4 seconds."},
            {"role": "warm", "weight": 0.22, "template": "chat_conversation", "motion": "blur_reveal",
             "hint": "Echo the detail inside a phone or laptop chat sequence."},
            {"role": "product", "weight": 0.23, "template": "product_stage", "motion": "logo_swipe",
             "hint": "Product beat right before the callback."},
            {"role": "twist", "weight": 0.20, "template": "stage_plate", "motion": "kinetic_rise",
             "hint": "Pay off the planted detail with new meaning."},
            {"role": "payoff", "weight": 0.17, "template": "end_card", "motion": "logo_morph",
             "hint": "Brand lockup and closing claim."},
        ],
    },
    "S6": {
        "id": "S6",
        "arc": "payoff",
        "name": {"en": "Product as Stage", "zh": "产品即舞台"},
        "summary": {
            "en": "The real product UI and device screen narrate the story, cut on beat against the real-world outcome.",
            "zh": "真实界面成为叙事主舞台，与现实动作按节拍互切，干净利落。",
        },
        "twist_test": "Every UI action immediately triggers a visible human result.",
        "beats": [
            {"role": "hook", "weight": 0.17, "template": "kinetic_card", "motion": "hard_cuts_beat",
             "hint": "Sharp Apple-style beat hook naming the real problem."},
            {"role": "warm", "weight": 0.23, "template": "chat_conversation", "motion": "blur_reveal",
             "hint": "Trigger arrives in a clean phone or laptop conversation (captions only)."},
            {"role": "product", "weight": 0.25, "template": "product_stage", "motion": "logo_swipe",
             "hint": "Product stage responds live on laptop/phone."},
            {"role": "twist", "weight": 0.18, "template": "kinetic_card", "motion": "scale_slam",
             "hint": "Scale slam the verbatim proof figure."},
            {"role": "payoff", "weight": 0.17, "template": "end_card", "motion": "logo_morph",
             "hint": "Clean brand morph and closing line."},
        ],
    },
    "S7": {
        "id": "S7",
        "arc": "twist",
        "name": {"en": "Question First", "zh": "设疑再揭晓"},
        "summary": {
            "en": "Open on an odd specific action that begs 'why?'; answer it at 75% to recast everything before it.",
            "zh": "前2秒用一个反常举动抛出“为什么”，在75%处揭晓答案并点亮产品。",
        },
        "twist_test": "Answering the opening 'why' recasts all prior beats.",
        "beats": [
            {"role": "hook", "weight": 0.18, "template": "stage_plate", "motion": "hard_cuts_beat",
             "hint": "Odd action in first 2s that begs 'why?'"},
            {"role": "warm", "weight": 0.22, "template": "chat_conversation", "motion": "blur_reveal",
             "hint": "Curious bystanders or teammates message about it."},
            {"role": "twist", "weight": 0.23, "template": "split_compare", "motion": "scale_slam",
             "hint": "The answer lands at ~75% and recasts the opening."},
            {"role": "product", "weight": 0.20, "template": "product_stage", "motion": "logo_swipe",
             "hint": "How they pull it off every day."},
            {"role": "payoff", "weight": 0.17, "template": "end_card", "motion": "logo_morph",
             "hint": "Closing claim and brand mark."},
        ],
    },
    "S8": {
        "id": "S8",
        "arc": "payoff",
        "name": {"en": "Literal Pun", "zh": "字面梗"},
        "summary": {
            "en": "Deadpan gags act out the product benefit literally with a straight face, landing on the plain truth.",
            "zh": "冷面幽默把产品卖点按字面意思演出来，最后落在真实可靠的产品价值。",
        },
        "twist_test": "Literal visual gag resolves into the straightforward product benefit.",
        "beats": [
            {"role": "hook", "weight": 0.18, "template": "kinetic_card", "motion": "hard_cuts_beat",
             "hint": "Deadpan setup taking the phrase literally."},
            {"role": "warm", "weight": 0.22, "template": "chat_conversation", "motion": "blur_reveal",
             "hint": "Deadpan exchange on screen escalating the literal gag."},
            {"role": "twist", "weight": 0.20, "template": "kinetic_card", "motion": "scale_slam",
             "hint": "Punchline cut on beat."},
            {"role": "product", "weight": 0.23, "template": "product_stage", "motion": "logo_swipe",
             "hint": "Plain, true product benefit on a clean device screen."},
            {"role": "payoff", "weight": 0.17, "template": "end_card", "motion": "logo_morph",
             "hint": "Brand end card."},
        ],
    },
}

ORDER = ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8")


def resolve(choice: str | None) -> dict:
    """Resolve `warm` / `twist` / `payoff` OR `S1`..`S8` (or Chinese/English names) to a structure dict."""
    raw = str(choice or "").strip()
    up = raw.upper()
    if up in STRUCTURES:
        return dict(STRUCTURES[up])
    low = raw.lower()
    if low in ARCS:
        return dict(STRUCTURES[ARCS[low]["default_structure"]])
    for sid, st in STRUCTURES.items():
        if low and (low in st["name"]["en"].lower() or raw in st["name"]["zh"] or sid.lower() in low):
            return dict(st)
    for aid, arc in ARCS.items():
        if low and (aid in low or raw in arc["label"]["zh"] or low in arc["label"]["en"].lower()):
            return dict(STRUCTURES[arc["default_structure"]])
    return dict(STRUCTURES["S1"])


def allocate_durations(structure_id: str | None, total_s: float) -> list[dict]:
    """Scale a structure's beats to sum to `total_s` (each beat >= 1.2s when total >= 8s)."""
    st = resolve(structure_id)
    beats = [dict(b) for b in st["beats"]]
    total_s = max(4.0, float(total_s or 24.0))
    w_sum = sum(b["weight"] for b in beats) or 1.0
    durs = [round(total_s * b["weight"] / w_sum, 2) for b in beats]
    # fix rounding drift on the product or warm beat so sum(durs) == round(total_s, 2)
    diff = round(round(total_s, 2) - sum(durs), 2)
    if beats:
        durs[-2 if len(durs) >= 2 else 0] = round(durs[-2 if len(durs) >= 2 else 0] + diff, 2)
    cur = 0.0
    for b, d in zip(beats, durs, strict=True):
        b["start"] = round(cur, 2)
        b["dur"] = max(0.8, d)
        cur += b["dur"]
    return beats
