"""Words for the picture and video models: what a scene needs, what never goes in, and a score a person can act on.

What the wording rules rest on (measured by people who use these models daily, and easy to check again):
- the picture model ignores a negative prompt, so a wish is always said as what IS there ("plain blank walls"),
  never as what is not;
- "8K, masterpiece, beautiful" change nothing; the side the light comes from, the lens and the surface do;
- a model asked to write words draws shapes that look like words. Words asked for in the scene are taken out here and
  handed back, so the type layer can set them.
"""
from __future__ import annotations

import re

# element -> (zh name, en name, what to add zh, what to add en, pattern)
PARTS = {
    "subject": ("主体", "Subject", "写清楚谁或什么东西在画面里", "say who or what is in the picture",
                r"人|工程师|同事|老师|学员|团队|手|机柜|机房|服务器|电脑|桌|灯|城|山|海|花|树|车|杯|书|屏|楼|船|鸟|茶|person|people|engineer|team|hand|rack|server|desk|city|mountain|sea|flower|tree|cup|book|building|bridge|boat|bird|lantern"),
    "place": ("地点", "Place", "加上地点，例如：明亮的会议室里", "add where, e.g. in a bright meeting room",
              r"室|房|馆|厅|里|街|办公|窗|户外|海边|山|城|天空|桌面|背景|操场|车间|room|office|hall|street|window|outdoor|sky|desk|studio|indoor|background|lab|site|harbour|garden"),
    "light": ("光", "Light", "写光从哪边来，例如：左侧窗光", "say where the light comes from, e.g. window light from the left",
              r"光|晨|黄昏|夜|日落|逆光|阴天|暖色|冷色|light|dawn|dusk|sunset|night|backlit|overcast|golden|shadow"),
    "lens": ("镜头", "Framing", "写景别或机位，例如：35mm，平视，中景", "add the framing, e.g. 35 mm, eye level, medium shot",
             r"mm|镜头|特写|中景|远景|全景|俯|仰|平视|航拍|景深|构图|close-up|wide|medium shot|aerial|eye level|overhead|depth of field|lens"),
    "surface": ("质感", "Surface", "写一种材质，例如：木桌纹理、金属拉丝", "name one material, e.g. wood grain, brushed metal",
                r"木|金属|布|纸|玻璃|皮肤|石|水|砖|颗粒|纹理|质感|磨砂|wood|metal|fabric|paper|glass|skin|stone|water|brick|grain|texture|matte|concrete"),
}
MOVE = {
    "action": ("动作", "Action", "写从什么状态变到什么状态", "say what changes from start to end",
               r"走|跑|转|举|打开|拿|放|看向|升|落|飘|流|亮起|推|拉|写|walk|run|turn|lift|open|pick|place|look|rise|fall|drift|flow|light up|push|pour|writ"),
    "camera": ("机位运动", "Camera", "写一次镜头运动，例如：缓慢推近", "one camera move, e.g. slow push in",
               r"推近|拉远|跟拍|横移|环绕|固定|升降|手持|push in|pull back|track|pan|orbit|static|handheld|crane|dolly|zoom"),
    "sound": ("声音", "Sound", "写听到什么，例如：轻微键盘声", "say what is heard, e.g. soft keyboard sounds",
              r"声|音|安静|sound|noise|quiet|silence|music|hum|wind|rain|chatter"),
}
EMPTY = re.compile(r"8k|4k|超高清|高清|高质量|最佳质量|杰作|大师级|完美|绝美|美丽的?|震撼|masterpiece|best quality|high quality|ultra[- ]?hd|"
                   r"award[- ]winning|stunning|beautiful|amazing|perfect|breathtaking|hyper[- ]?realistic", re.I)
ASKS_WORDS = re.compile(r"(?:写着|写上|印着|标题(?:是|为)|文字(?:是|为|写)|字样|with (?:the )?(?:text|words?|title|slogan|caption)|(?:text|sign|banner) (?:saying|reading|that says)|"
                        r"(?:says|reading|titled))\s*[:：]?\s*", re.I)
QUOTED = re.compile(r"[「『“\"《【]([^」』”\"》】]{1,60})[」』”\"》】]")
NOT_LIST = re.compile(r"[，,、;；。.]?\s*(?:不要(?:有|出现)?|没有|无(?=文字|水印|人)|避免|without|no (?=text|people|watermark|logo)|avoid)\s*([^，,;；。.]{1,40})", re.I)
STYLES = {
    "photo": ("纪实摄影，35mm 镜头，自然光，真实皮肤和材质纹理，轻微胶片颗粒，色彩克制",
              "documentary photograph, 35 mm lens, natural light, real skin and material texture, slight film grain, restrained colour"),
    "still": ("静物摄影，50mm 镜头，单侧柔光，浅景深，材质清楚",
              "still life photograph, 50 mm lens, soft light from one side, shallow depth of field, clear material texture"),
    "flat": ("扁平插画，大色块，边缘干净，三到四种颜色", "flat illustration, large colour shapes, clean edges, three to four colours"),
    "paper": ("剪纸层叠插画，纸张纤维可见，柔和投影", "layered paper cut illustration, visible paper fibre, soft shadows"),
    "clay": ("哑光黏土质感三维场景，圆润形体，柔和棚拍光", "matte clay 3D scene, rounded shapes, soft studio light"),
}
QUIET = {
    "left": ("画面左侧三分之一是平整干净的浅景", "the left third of the frame is a smooth, plain area"),
    "right": ("画面右侧三分之一是平整干净的浅景", "the right third of the frame is a smooth, plain area"),
    "top": ("画面上方五分之二是平整干净的背景，主体在下半部", "the top two fifths of the frame is a smooth, plain background, the subject sits in the lower half"),
    "bottom": ("画面下方五分之二是平整干净的地面或桌面，主体在上半部", "the bottom two fifths of the frame is a smooth, plain floor or table, the subject sits in the upper half"),
}
PLAIN = ("招牌、屏幕、衣服和包装都是空白的素面", "signs, screens, clothes and packaging are all blank plain surfaces")


def zh(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def take_words_out(scene: str) -> tuple[str, list[str]]:
    """The scene without the words it asked the model to draw, and those words."""
    words = [w.strip() for w in QUOTED.findall(scene)]
    s = QUOTED.sub("", ASKS_WORDS.sub("", scene) if words else scene)
    return re.sub(r"\s{2,}", " ", re.sub(r"([，,、;；])\s*(?=[，,、;；。.]|$)", "", s)).strip(" ，,、;；"), words


def tidy(scene: str) -> tuple[str, dict]:
    """Empty words and "no X" taken out; what was done is reported."""
    s, words = take_words_out(scene.strip())
    empty = sorted({m.group(0) for m in EMPTY.finditer(s)})
    nots = [m.group(1).strip() for m in NOT_LIST.finditer(s)]
    s = NOT_LIST.sub("", EMPTY.sub("", s))
    s = re.sub(r"([，,、;；])\s*(?=[，,、;；。.])", "", re.sub(r"\s{2,}", " ", s)).strip(" ，,、;；")
    return s, {"words": words, "empty": empty, "nots": nots}


def picture(scene: str, style: str = "photo", quiet: str | None = None) -> str:
    s, _ = tidy(scene)
    i = 0 if zh(s) else 1
    parts = [s, STYLES.get(style, STYLES["photo"])[i]]
    if quiet in QUIET:
        parts.append(QUIET[quiet][i])
    parts.append(PLAIN[i])
    return ("，" if i == 0 else ", ").join(p.strip(" ，,.。") for p in parts if p)


def beats(seconds: float) -> int:
    """How many things may happen in a clip of this length: one change per 3 to 4 seconds."""
    return 1 if seconds <= 3 else 2 if seconds <= 6 else 3 if seconds <= 10 else 4


def clip(scene: str, steps: list[str], seconds: float, camera: str = "", sound: str = "") -> str:
    """Scene, then what happens in order, one camera move, the sound. No shot numbers: the model draws them."""
    s, _ = tidy(scene)
    i = 0 if zh(s + "".join(steps)) else 1
    st = [x.strip(" ，,.。") for x in steps if x.strip()][:beats(seconds)]
    if i == 0:
        links = ["先", "随后", "接着", "最后"]
        order = "，".join((links[n] if n < len(st) - 1 or n == 0 else "最后") + x for n, x in enumerate(st)) if len(st) > 1 else "".join(st)
        tail = [camera or "固定机位，画面稳定", PLAIN[0], "声音：" + (sound or "安静的环境底噪")]
        return "，".join([x for x in [s, order, *tail] if x])
    links = ["first", "then", "next", "finally"]
    order = ", ".join((links[n] if n < len(st) - 1 or n == 0 else "finally") + " " + x for n, x in enumerate(st)) if len(st) > 1 else "".join(st)
    tail = [camera or "static camera, steady frame", PLAIN[1], "sound: " + (sound or "quiet room tone")]
    return ", ".join([x for x in [s, order, *tail] if x])


def lint(scene: str, kind: str = "image", seconds: float = 5) -> dict:
    """{score 0-100, items: [{key, zh, en, ok, tip_zh, tip_en}], taken_out, suggestion}. No model."""
    s, out = tidy(scene or "")
    parts = {**PARTS, **(MOVE if kind == "video" else {})}
    items = []
    for k, (z, e, tz, te, rx) in parts.items():
        ok = bool(re.search(rx, s, re.I)) or (k == "subject" and len(s) >= 3)     # a list of nouns is never complete
        items.append({"key": k, "zh": z, "en": e, "ok": ok, "tip_zh": "" if ok else tz, "tip_en": "" if ok else te})
    n = len(re.sub(r"\s", "", s)) if zh(s) else len(s.split())
    long_enough = n >= (18 if zh(s) else 12)
    items.append({"key": "detail", "zh": "信息量", "en": "Detail", "ok": long_enough, "tip_zh": "" if long_enough else "太短，画面会很泛", "tip_en": "" if long_enough else "too short: the picture will be generic"})
    got = sum(1 for i in items if i["ok"])
    score = round(100 * got / len(items)) if s else 0
    i = 0 if zh(s) else 1
    add = {"light": ("左侧窗光", "window light from the left"), "lens": ("35mm 平视中景", "35 mm, eye level, medium shot"),
           "surface": ("木质桌面纹理", "wood grain table"), "place": ("在明亮的办公室里", "in a bright office"),
           "action": ("先保持原样，随后缓缓转向窗边", "first still, then slowly turning to the window"),
           "camera": ("镜头缓慢推近", "slow push in"), "sound": ("轻微的室内环境声", "soft room sound")}
    miss = [add[x["key"]][i] for x in items if not x["ok"] and x["key"] in add]
    return {"score": score, "items": items, "taken_out": out, "suggestion": (("，" if i == 0 else ", ").join([s, *miss]) if s and (miss or out["empty"] or out["nots"]) else "")}
