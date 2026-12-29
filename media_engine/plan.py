"""From a person's words to a poster spec: rules first, a model when there is one, and the same guard for both.

    {"kind": "poster", "use": "event", "size": "a4", "lang": "zh", "layout": "cover", "palette": "red",
     "text": {"kicker", "title", "subtitle", "lines": [..], "rows": [{"at", "what", "who"}],
              "facts": [{"icon", "k", "v"}], "figure": {"value", "label"}, "cta", "foot", "sign"},
     "link": "https://..." (drawn as a real QR code), "scene": "...", "style": "photo", "query": "lecture hall"}

The guard: a figure, date, link or e-mail that is on the poster and not in what the person wrote is refused. A model may
choose words; it may not choose facts.
"""
from __future__ import annotations

import copy
import json
import re
import unicodedata

from deck_engine.studio import jsonfix, model

from . import prompts

# px at 96 dpi terms of the page, how much larger the file is, smallest type, names
SIZES = {
    "a4": {"w": 1240, "h": 1754, "scale": 2, "min": 21, "zh": "A4 竖版", "en": "A4 portrait", "use": "print, notice board"},
    "phone": {"w": 1080, "h": 1920, "scale": 1, "min": 27, "zh": "手机长图", "en": "Phone 9:16", "use": "chat, story"},
    "post": {"w": 1080, "h": 1440, "scale": 1, "min": 25, "zh": "图文 3:4", "en": "Post 3:4", "use": "feed"},
    "square": {"w": 1080, "h": 1080, "scale": 2, "min": 22, "zh": "方图", "en": "Square", "use": "group chat"},
    "wide": {"w": 1920, "h": 1080, "scale": 1, "min": 24, "zh": "横屏 16:9", "en": "Wide 16:9", "use": "screen, slide"},
    "banner": {"w": 1800, "h": 766, "scale": 1, "min": 26, "zh": "头图 2.35:1", "en": "Banner 2.35:1", "use": "article cover"},
}
LAYOUTS = {
    "cover": {"zh": "整版图", "en": "Full picture", "pic": True},
    "split": {"zh": "图字分栏", "en": "Picture and block", "pic": True},
    "frame": {"zh": "留白画框", "en": "Framed picture", "pic": True},
    "type": {"zh": "大字报", "en": "Type only", "pic": False},
    "notice": {"zh": "正式通知", "en": "Formal notice", "pic": False},
    "honour": {"zh": "喜报", "en": "Honour roll", "pic": False},
    "agenda": {"zh": "日程表", "en": "Schedule", "pic": False},
    "figure": {"zh": "一个数字", "en": "One figure", "pic": False},
}
PALETTES = {     # paper, ink, muted, accent, on accent, soft
    "red": ("#FFFFFF", "#1A1A1C", "#5A5A62", "#B5333B", "#FFFFFF", "#F8ECEB"),
    "blue": ("#FFFFFF", "#10233B", "#4C5D73", "#1F5FBF", "#FFFFFF", "#E9F0FA"),
    "green": ("#FBFBF7", "#17261E", "#51615A", "#1E6B4A", "#FFFFFF", "#E6F0E9"),
    "sand": ("#F6F1E7", "#2A2119", "#6A5D4E", "#A8501F", "#FFFFFF", "#EBE1CF"),
    "night": ("#0F1420", "#F3F5F9", "#AEB7C6", "#4CC2FF", "#07121D", "#1A2233"),
    "festive": ("#9E1B22", "#FFF3D6", "#F3D9A6", "#F0C15A", "#5B0E12", "#87141B"),
}
# occasion: pattern, layouts best first, palette, scene, words for the free photo search, own art when there is no picture
USES = {
    "honour": (r"喜报|表彰|获奖|荣誉|恭喜|祝贺|冠军|优秀员工|congratulat|award|honou?r|winner", ["honour", "type", "frame"], "festive",
               ("红色绸缎与金色光斑的静物，暗红背景", "deep red silk with small gold highlights, dark red background"), "red silk texture", "rays"),
    "festival": (r"春节|新年|元旦|中秋|端午|国庆|圣诞|冬至|元宵|节日|贺卡|new year|christmas|deepavali|hari raya|festival|greeting", ["cover", "frame", "type"], "festive",
                 ("夜色中的红灯笼与远处城市灯火，暖光", "red lanterns at night with distant city lights, warm glow"), "red lanterns night", "sky-clouds"),
    "notice": (r"通知|公告|公示|停电|停水|放假|搬迁|截止|notice|announcement|closure|closed|maintenance", ["notice", "type", "agenda"], "blue",
               ("明亮的办公楼大堂，晨光从左侧落地窗进来", "bright office lobby, morning light from tall windows on the left"), "office lobby", "facade"),
    "safety": (r"安全|防护|用电|消防|佩戴|隐患|safety|ppe|hazard|fire drill", ["split", "type", "notice"], "sand",
               ("戴安全帽的工程师在机房核对机柜，侧面冷光，中景", "engineer in a hard hat checking a rack in a server hall, cool side light, medium shot"), "engineer hard hat", "aisles"),
    "recruit": (r"招聘|招募|加入我们|内推|志愿者|join us|hiring|recruit|volunteer|vacanc", ["split", "cover", "type"], "blue",
                ("年轻同事在明亮的开放办公区围着一张桌子讨论，自然表情", "young colleagues talking around a table in a bright open office, natural expressions"), "team meeting office", "mesh"),
    "training": (r"培训|课程|课堂|讲座|分享会|沙龙|学习|workshop|training|class|course|seminar|webinar|talk", ["split", "cover", "agenda"], "red",
                 ("会议室里几位同事看着一块空白大屏，讲者站在一侧，左侧窗光", "a few colleagues in a meeting room facing a blank large screen, the speaker to one side, window light from the left"), "lecture audience", "stage-beam"),
    "result": (r"战报|业绩|达成|突破|完成率|签约|中标|milestone|record|result|achieved|signed", ["figure", "type", "split"], "red",
               ("清晨的城市天际线与江面，低角度暖光", "city skyline over water in early morning, low warm light"), "city skyline sunrise", "skyline-line"),
    "launch": (r"上线|发布|新品|新功能|工具介绍|推出|launch|introducing|release|new feature|product", ["split", "type", "frame"], "night",
               ("深色桌面上一台打开的笔记本电脑，屏幕空白发出柔光，侧逆光", "an open laptop on a dark desk, blank softly glowing screen, side back light"), "laptop desk dark", "mesh"),
    "event": (r"活动|聚会|团建|晚会|年会|开放日|比赛|运动|event|party|dinner|meetup|open day|match|run\b", ["cover", "split", "frame"], "green",
              ("傍晚户外草地上的长桌与灯串，朋友们的背影，暖光", "a long table with string lights on grass at dusk, friends seen from behind, warm light"), "outdoor dinner lights", "horizon"),
    "quote": (r"金句|语录|寄语|quote|motto", ["type", "frame", "cover"], "sand",
              ("清晨山谷的薄雾与层叠山脊", "mist in a valley at dawn with layered ridges"), "misty mountains", "mountains"),
}
STAMPS = {"when": ("clock", "时间", "When"), "where": ("map-pin", "地点", "Where"), "who": ("user", "主讲", "Speaker"), "for": ("users", "对象", "For"),
          "join": ("send", "报名", "Sign up"), "host": ("building", "主办", "Host"), "bring": ("check", "请带", "Bring")}
KEYS = [("title", r"(?:主)?标题|题目|title|headline"), ("subtitle", r"副标题|subtitle|tagline"), ("kicker", r"栏目|系列|kicker|series"),
        ("when", r"时间|日期|时段|time|date|when"), ("where", r"地点|地址|场地|会议室|venue|where|place|location"),
        ("who", r"主讲(?:人)?|讲师|讲者|嘉宾|分享人|speaker|trainer|with"), ("for", r"对象|参加(?:人员|对象)?|面向|适合|audience|who|for"),
        ("join", r"报名(?:方式)?|联系(?:人|方式)?|咨询|contact|register|rsvp|sign ?up"), ("host", r"主办(?:方|单位)?|承办|organis?z?er|host"),
        ("bring", r"携带|请带|bring"), ("cta", r"按钮|行动|cta|call to action"), ("sign", r"落款|署名|signed"), ("foot", r"页脚|备注|note|footer"),
        ("scene", r"画面|图片|场景|配图|picture|scene|image|background"), ("link", r"链接|网址|二维码|link|url|qr(?: code)?")]
KEYED = [(k, re.compile(rf"^\s*(?:{rx})\s*[:：]\s*(.+)$", re.I)) for k, rx in KEYS]
URL = re.compile(r"https?://[^\s，。；、）)]+", re.I)
WHEN = re.compile(r"(?:(?:20\d\d\s*年\s*)?\d{1,2}\s*月\s*\d{1,2}\s*[日号](?:\s*[(（]?(?:周|星期)[一二三四五六日天][)）]?)?|20\d\d[-/.]\d{1,2}[-/.]\d{1,2}|"
                  r"(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+)?\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*(?:\s+20\d\d)?|"
                  r"(?:本|下|这)?(?:周|星期)[一二三四五六日天])"
                  r"(?:[\s,，]*(?:上午|下午|晚上|中午|早上)?\s*\d{1,2}(?:[:：]\d{2}|点半?|\s*[ap]m)(?:\s*(?:[-~至到–]|to)\s*(?:上午|下午|晚上)?\s*\d{1,2}(?:[:：]\d{2}|点半?|\s*[ap]m)?)?(?:\s*[ap]m)?)?", re.I)
ROW = re.compile(r"^\s*(\d{1,2}[:：]\d{2}(?:\s*[-~–至到]\s*\d{1,2}[:：]\d{2})?)\s+(.+?)(?:\s*[|｜/]\s*(.+))?$")
STYLE_BIT = re.compile(
    r"百花齐放|色彩丰富(?:的)?(?:插画)?(?:风格)?|插画风格|插画|"
    r"illustrated(?:\s+style)?|illustration(?:\s+style)?|expressive|"
    r"(?:colour|color)ful(?:\s+illustration(?:\s+style)?)?|vibrant",
    re.I,
)
ASK = re.compile(
    r"^(?:一张|一份|一幅|(?:请|麻烦)?(?:帮我|给我|我要|我想要?)?(?:做|写|生成|设计|出|来|弄)(?:一)?(?:张|个|份|幅)?)"
    r"|(?:please\s+)?(?:make|create|design|generate|i (?:need|want))\s+(?:me\s+)?(?:an|a)?\s*",
    re.I,
)
POSTER = re.compile(r"(?:的)?(?:会动的?|动态的?)?(?:宣传|活动|培训|课程)?(?:海报|图片|长图|头图|贺卡|卡片)$|\b(?:(?:moving|animated)\s+)?(?:poster|flyer|banner|card|picture|image)\b\s*(?:for|about|on|:)?\s*", re.I)
SIZE_WORD = re.compile(r"\s*(?:a4|\u624b\u673a\u957f\u56fe|\u957f\u56fe|\u7ad6\u7248|\u6a2a\u7248|\u65b9\u56fe|\u5934\u56fe|9\s*[:\uff1a]\s*16|16\s*[:\uff1a]\s*9)\s*", re.I)
FIGURE = re.compile(r"(\d[\d,.]*\s*(?:%|％|亿元?|万元?|倍|天|小时|分钟|人|家|台|套|个|million|billion|k\b|x\b|days?|hours?)?)", re.I)
LIMITS = {"kicker": 40, "title": 60, "subtitle": 90, "cta": 40, "foot": 120, "sign": 60}


class PlanError(ValueError):
    pass


def lang_of(text: str) -> str:
    return "zh" if len(re.findall(r"[\u4e00-\u9fff]", text)) >= 4 else "en"


def style_only(text: str) -> bool:
    rest = STYLE_BIT.sub("", text or "")
    rest = re.sub(r"[\s,，、。；;的风格style]+", "", rest, flags=re.I)
    return bool(STYLE_BIT.search(text or "")) and len(rest) < 2


def drop_style(text: str) -> str:
    s = STYLE_BIT.sub(" ", text or "")
    return re.sub(r"[\s,，、]{2,}", " ", s).strip(" ，,、的")


def use_of(text: str) -> str:
    for k, row in USES.items():
        if re.search(row[0], text, re.I):
            return k
    return "event"


def size_of(text: str) -> str | None:
    for k, rx in (("a4", r"\ba4\b|打印|print"), ("phone", r"手机|长图|朋友圈|竖屏|9\s*[:：]\s*16|phone|story"), ("square", r"方图|正方形|1\s*[:：]\s*1|square"),
                  ("banner", r"头图|横幅图|公众号|2\.35|banner"), ("wide", r"横版|横屏|大屏|16\s*[:：]\s*9|landscape|wide|screen"), ("post", r"小红书|3\s*[:：]\s*4|feed")):
        if re.search(rx, text, re.I):
            return k
    return None


def defaults(use: str, lang: str) -> dict:
    _rx, layouts, pal, scene, query, _art = USES[use]
    return {"kind": "poster", "use": use, "size": "a4", "lang": lang, "layout": layouts[0], "palette": pal, "text": {}, "link": "",
            "scene": scene[0 if lang == "zh" else 1], "style": "photo", "query": query, "seed": 1}


def fact(key: str, value: str, lang: str) -> dict:
    icon, zh, en = STAMPS[key]
    return {"icon": icon, "k": zh if lang == "zh" else en, "v": value.strip()}


def by_rules(brief: str, want: dict | None = None) -> dict:
    """The poster read off the words, no model. Labelled lines ("时间: ...", "Venue: ...") are taken as they are."""
    b = (brief or "").strip()
    if not b:
        raise PlanError("write what the poster is for, and the words that must be on it")
    lang = (want or {}).get("lang") if (want or {}).get("lang") in ("zh", "en") else lang_of(b)
    use = use_of(b)
    s = defaults(use, lang)
    s["size"] = size_of(b) or s["size"]
    t, facts, lines, rows, loose = s["text"], [], [], [], []
    for raw in re.split(r"[\n；;]+", b):
        ln = raw.strip(" \t-*•·")
        if not ln:
            continue
        m = ROW.match(ln)
        if m:
            rows.append({"at": m.group(1).replace("：", ":"), "what": m.group(2).strip(" |｜/"), "who": (m.group(3) or "").strip()})
            continue
        if re.fullmatch(r"[^:：]{1,12}[:：]\s*", ln):       # a label nobody filled in is not a line of the poster
            continue
        hit = next(((k, m.group(1).strip()) for k, rx in KEYED if (m := rx.match(ln))), None)
        if hit:
            k, v = hit
            if k in STAMPS:
                facts.append(fact(k, v, lang))
            elif k == "scene":
                s["scene"] = v
            elif k == "link":
                s["link"] = (URL.search(v) or [""])[0]
            else:
                t[k] = v
            continue
        loose.append(ln)
    bare = lambda x: re.sub(r"^(?:手机|竖版|横版|打印|简单|好看|漂亮|正式|phone|simple|nice)+$", "", POSTER.sub("", SIZE_WORD.sub("", ASK.sub("", x.strip(" 。.！!")))).strip(" ，,：:的"), flags=re.I)      # noqa: E731
    while len(loose) > 1 and (ASK.match(loose[0]) or POSTER.search(loose[0])) and not bare(loose[0]):       # "做一张海报" on a line of its own is the order, not a word of the poster
        loose.pop(0)
    have = {f["icon"] for f in facts}
    for n, ln in enumerate(loose):
        u = URL.search(ln)
        if u:
            s["link"] = s["link"] or u.group(0)
            ln = ln.replace(u.group(0), "")
        w = WHEN.search(ln)
        if w and "clock" not in have:
            facts.insert(0, fact("when", w.group(0), lang))
            have.add("clock")
            ln = (ln[:w.start()] + "\uff0c" + ln[w.end():]).strip(" ,\uff0c")
        asked = n == 0 and bool(ASK.match(ln))
        mixed = asked or w or u or any(rx.match(x) for x in re.split(r"[\uff0c,]\s*", ln) for _k, rx in KEYED)
        for piece in re.split(r"[\uff0c,\u3002]\s*|(?<=[a-z])\.\s+", ln) if mixed else re.split(r"[\u3002\uff01!]\s*|(?<=[a-z])\.\s+", ln) if n == 0 else [ln]:     # a sentence of its own stays whole
            p = piece.strip(" \u3002.\uff01!")
            if not p or p.lower() in ("on", "\u5728", "\u4e8e"):
                continue
            hit = next(((k, m.group(1).strip()) for k, rx in KEYED if (m := rx.match(p))), None)
            if hit and hit[0] in STAMPS:
                facts.append(fact(*hit, lang))
                have.add(STAMPS[hit[0]][0])
                continue
            place = re.match(r"^(?:\u5728|\u5730\u70b9\u5728|at\s+(?!\d))(.{2,40})$", p, re.I) or re.match(r"^(.{0,20}(?:\u4f1a\u8bae\u5ba4|\u697c|\u5ba4|\u5385|\u9986|\u5e7f\u573a|\u9910\u5385)(?:\s*[A-Za-z0-9-]+)?)$", p)
            if place and "map-pin" not in have:
                facts.append(fact("where", place.group(1), lang))
                have.add("map-pin")
                continue
            quoted = re.search("[\u300c\u300e\u201c\"\u300a\u3010](.{2,40}?)[\u300d\u300f\u201d\"\u300b\u3011]", p)
            if "title" not in t and (quoted or n == 0):
                if quoted:
                    t["title"] = quoted.group(1)
                    lead = POSTER.sub("", SIZE_WORD.sub("", ASK.sub("", p[:quoted.start()]))).strip(" \uff0c,\uff1a:\u7684")
                    if 1 < len(lead) <= 10 and "kicker" not in t:
                        t["kicker"] = lead
                    continue
                c = POSTER.sub("", SIZE_WORD.sub("", ASK.sub("", p))).strip(" \uff0c,\uff1a:\u7684")
                c = re.sub(r"^n\s+", "", c)  # leftover of (?:a|an)? matching the 'a' of 'an'
                c = re.sub(r"^(?:\u5173\u4e8e|for|about|the)\s*(?![a-z])", "", c, flags=re.I).strip() if lang == "zh" else re.sub(r"^(?:(?:for|about|the)\s+)+", "", c, flags=re.I)
                c = drop_style(c)
                if style_only(p) or STYLE_BIT.search(p) and not c:
                    s["style"] = "flat"
                    continue
                if c and not style_only(c):
                    t["title"] = c[:1].upper() + c[1:] if lang == "en" else c
                    continue
            if size_of(p) and len(p) <= 10:
                continue
            lines.append(p)
    if use == "result" or s["layout"] == "figure":
        m = FIGURE.search(t.get("title", "") + " " + " ".join(lines))
        if m and re.search(r"\d", m.group(1)):
            src = next((x for x in [t.get("title", ""), *lines] if m.group(1).strip() in x), "")
            t["figure"] = {"value": m.group(1).strip(), "label": (re.sub(r"\s+", "", src.replace(m.group(1).strip(), "")) if lang == "zh" else re.sub(r"\s+", " ", src.replace(m.group(1).strip(), " "))).strip(" ，,:：") if src != t.get("title") else ""}
            lines = [x for x in lines if x != src]
        else:
            s["layout"] = "type"
    if t.get("title") and (style_only(t["title"]) or not drop_style(t["title"])):
        t.pop("title", None)
    if not t.get("title"):
        nxt = ""
        while lines:
            cand = drop_style(lines[0])
            if cand and not style_only(cand):
                nxt = lines.pop(0)
                nxt = drop_style(nxt)
                break
            lines.pop(0)
        t["title"] = (nxt or (rows[0]["what"] if rows else ("活动" if lang == "zh" else "Event")))[:LIMITS["title"]]
        if style_only(t["title"]) or not drop_style(t["title"]):
            t["title"] = "活动" if lang == "zh" else "Event"
    if "subtitle" not in t and lines and len(lines[0]) <= (30 if lang == "zh" else 70) and use != "notice":
        t["subtitle"] = lines.pop(0)
    if lines:
        t["lines"] = lines[:8]
    if facts:
        t["facts"] = facts[:5]
    if rows:
        t["rows"] = rows[:14]
        s["layout"] = "agenda"
    return clean({**s, **{k: v for k, v in (want or {}).items() if v}})


# ---------------------------------------------------------------- a clean spec, and the guard

def _s(v, n: int) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:n]


def clean(spec: dict) -> dict:
    """Known fields only, known values only, lengths capped. A cut is an error, not a silent trim."""
    use = spec.get("use") if spec.get("use") in USES else "event"
    lang = spec.get("lang") if spec.get("lang") in ("zh", "en") else "zh"
    d = defaults(use, lang)
    from deck_engine import art as A
    out = {**d, "size": spec.get("size") if spec.get("size") in SIZES else d["size"],
           "layout": spec.get("layout") if spec.get("layout") in LAYOUTS else d["layout"],
           "palette": spec.get("palette") if spec.get("palette") in PALETTES else d["palette"],
           "style": spec.get("style") if spec.get("style") in prompts.STYLES else "photo",
           "scene": _s(spec.get("scene") or d["scene"], 600), "query": _s(spec.get("query") or d["query"], 60)}
    if spec.get("art") in A.KINDS:
        out["art"] = spec["art"]
    if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(spec.get("accent") or "")):
        out["accent"] = spec["accent"].upper()
    out["align"] = spec.get("align") if spec.get("align") in ("top", "bottom") else "bottom"
    link = _s(spec.get("link"), 500)
    if link and not URL.fullmatch(link):
        raise PlanError("the link must start with http:// or https://")
    out["link"] = link
    src, t = spec.get("text") or {}, {}
    for k, n in LIMITS.items():
        v = re.sub(r"\s+", " ", str(src.get(k) or "")).strip()
        if len(v) > n:
            raise PlanError(f"{k} is {len(v)} characters; {n} is the most that still reads as a {k}")
        if v:
            t[k] = v
    t["lines"] = [_s(x, 200) for x in src.get("lines") or [] if _s(x, 200)][:8]
    t["facts"] = [{"icon": _s(f.get("icon"), 24) or "info", "k": _s(f.get("k"), 16), "v": _s(f.get("v"), 100)} for f in src.get("facts") or []
                  if isinstance(f, dict) and _s(f.get("v"), 100)][:5]
    t["rows"] = [{"at": _s(r.get("at"), 24), "what": _s(r.get("what"), 80), "who": _s(r.get("who"), 40)} for r in src.get("rows") or []
                 if isinstance(r, dict) and _s(r.get("what"), 80)][:14]
    fig = src.get("figure") or {}
    if isinstance(fig, dict) and _s(fig.get("value"), 16):
        t["figure"] = {"value": _s(fig["value"], 16), "label": _s(fig.get("label"), 80)}
    if not t.get("title"):
        raise PlanError("a poster needs a title")
    out["text"] = {k: v for k, v in t.items() if v}
    if out["layout"] == "agenda" and not t["rows"]:
        out["layout"] = next(x for x in USES[use][1] + ["type"] if x != "agenda")
    if out["layout"] == "figure" and "figure" not in t:
        out["layout"] = "type"
    return out


def shown(spec: dict) -> dict:
    """The text as this layout shows it: a schedule or a figure in a layout that has no place for one becomes lines, never nothing."""
    t = dict(spec["text"])
    extra = []
    if spec["layout"] != "figure" and t.get("figure"):
        f = t.pop("figure")
        extra.append(" ".join(x for x in (f.get("label"), f["value"]) if x))
    if spec["layout"] != "agenda" and t.get("rows"):
        extra += [" ".join(x for x in (r.get("at"), r["what"], r.get("who")) if x) for r in t.pop("rows")]
    if extra:
        t["lines"] = [*(t.get("lines") or []), *extra]
    return t


def words(spec: dict) -> list[tuple[str, str]]:
    """Every piece of text that must be on the poster, with where it comes from."""
    t, out = shown(spec), []
    for k in ("kicker", "title", "subtitle", "cta", "foot", "sign"):
        if t.get(k):
            out.append((k, t[k]))
    out += [(f"lines.{i}", x) for i, x in enumerate(t.get("lines") or [])]
    for i, f in enumerate(t.get("facts") or []):
        out += [(f"facts.{i}.{k}", f[k]) for k in ("k", "v") if f.get(k)]
    for i, r in enumerate(t.get("rows") or []):
        out += [(f"rows.{i}.{k}", r[k]) for k in ("at", "what", "who") if r.get(k)]
    if t.get("figure"):
        out += [(f"figure.{k}", t["figure"][k]) for k in ("value", "label") if t["figure"].get(k)]
    return out


NUM = re.compile(r"\d+(?:[.,:：]\d+)*")


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKC", s).replace("：", ":").replace(",", "")


CN = "零一二三四五六七八九"
CN_NUM = re.compile(r"([一二两三四五六七八九十百]+)(?=\s*(?:分钟|小时|天|个|人|台|套|次|倍|年|月|日|号|点|楼|层|折|周|期|万|亿|元))")


def _cn(s: str) -> int | None:
    """十二 -> 12, 两百 -> 200. None for what is not a plain count."""
    n, cur = 0, 0
    for c in s.replace("两", "二"):
        if c in CN:
            cur = CN.index(c)
        elif c in "十百":
            n, cur = n + (cur or 1) * (10 if c == "十" else 100), 0
        else:
            return None
    return n + cur


def untraced(spec: dict, brief: str) -> list[str]:
    """Figures, dates, links and addresses on the poster that the person never wrote."""
    b = _norm(brief).lower()
    known = set(NUM.findall(b))
    known |= {str(int(x)) for x in known if x.isdigit()}
    known |= {p for x in known for p in re.split(r"[.:]", x) if p}
    known |= {str(v) for m in CN_NUM.findall(brief) if (v := _cn(m)) is not None}
    bad = []
    for where, text in words(spec):
        for m in CN_NUM.findall(text):
            if str(_cn(m)) not in known and m not in brief:
                bad.append(f"{where}: {m}")
        for m in NUM.findall(_norm(text)):
            if m not in known and not (m.isdigit() and str(int(m)) in known):
                bad.append(f"{where}: {m}")
        for m in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", text):
            if m.lower() not in b:
                bad.append(f"{where}: {m}")
    if spec.get("link") and spec["link"].lower() not in b:
        bad.append("link: " + spec["link"])
    return bad


SCHEMA = {"type": "object", "additionalProperties": False, "required": ["use", "layout", "palette", "text", "scene"], "properties": {
    "use": {"enum": list(USES)}, "layout": {"enum": list(LAYOUTS)}, "palette": {"enum": list(PALETTES)}, "size": {"enum": list(SIZES)},
    "style": {"enum": list(prompts.STYLES)}, "scene": {"type": "string"}, "query": {"type": "string"},
    "text": {"type": "object", "additionalProperties": False, "required": ["title"], "properties": {
        **{k: {"type": "string"} for k in LIMITS}, "lines": {"type": "array", "items": {"type": "string"}},
        "facts": {"type": "array", "items": {"type": "object", "properties": {"icon": {"enum": [v[0] for v in STAMPS.values()]}, "k": {"type": "string"}, "v": {"type": "string"}}}},
        "rows": {"type": "array", "items": {"type": "object", "properties": {k: {"type": "string"} for k in ("at", "what", "who")}}},
        "figure": {"type": "object", "properties": {"value": {"type": "string"}, "label": {"type": "string"}}}}}}}
SYSTEM = """You plan one poster for a colleague's everyday use. Reply with one JSON object, nothing else.
The words are set as real type by the program. The picture is made separately and holds no words.
Rules
- Use only facts the person wrote. Never add a date, time, place, name, number, link or promise. Leave a field out when the brief has nothing for it.
- Keep names, times, places and figures character for character.
- title: what the reader gets or must do, 4 to 14 Chinese characters or 2 to 8 English words. No exclamation marks, no slogans about the future.
- subtitle: one plain sentence, optional. lines: at most 5 short lines, only when the brief has that content. facts: time, place, speaker, audience, sign-up.
- Write in the language of the brief (LANG).
- scene: one concrete photograph that belongs to this occasion: who or what, where, which side the light comes from, framing, one material. People act naturally and
  do not look at the camera. Never ask for words, signs, logos or screens with content. Never name a real person or a brand.
- query: 2 to 4 plain English words for a stock photo of the same thing, with nothing from the brief that is private.
- layout: cover (strong picture, few words), split (picture and block, most uses), frame (quiet, elegant), type (words only), notice (formal, paragraphs),
  honour (awards), agenda (needs rows), figure (needs figure)."""


def by_model(brief: str, want: dict | None = None, notes: list[str] | None = None,
             store=None, project: str = "") -> tuple[dict, dict]:
    """A model's plan, checked. What fails the guard goes back once; what still fails is dropped, and said."""
    rules = by_rules(brief, want)
    from deck_engine.studio import lessons
    user = f"LANG: {rules['lang']}\nBRIEF:\n{brief.strip()}\n\nA first reading by rules (correct it):\n{json.dumps({k: rules[k] for k in ('use', 'layout', 'text')}, ensure_ascii=False)}"
    if notes:
        user += "\n\nMEMORY (what this person changed on earlier posters):\n" + "\n".join("- " + n for n in notes[:8])
    from deck_engine.memory import prompt_for
    from deck_engine.studio.work.memory import papers_ok
    remembered = prompt_for(brief, agent="media", budget=400, root=store, project=project,
                            papers_ok=papers_ok())
    if remembered:
        user += "\n\n" + remembered
    pre = lessons.preamble("media")
    usage: dict = {}
    said = ""
    for turn in range(2):
        text, usage = model.ask(SYSTEM + (("\n\n" + pre) if pre else ""), user + said, max_tokens=4000, schema=SCHEMA)
        try:
            got = jsonfix.json_from(text)
            got.pop("link", None)
            spec = clean({**rules, **got, "lang": rules["lang"], "link": rules["link"], **{k: v for k, v in (want or {}).items() if v}})
            bad = untraced(spec, brief)
        except PlanError as e:
            bad, spec = [str(e)], None
        except Exception as e:
            bad, spec = [f"the reply was not a poster ({type(e).__name__})"], None
        if spec and not bad:
            return spec, {**usage, "rounds": turn}
        said = "\n\nYour last answer was refused:\n" + "\n".join("- " + x for x in bad[:8]) + "\nThese are not in the brief. Leave them out."
        lessons.record("media", [{"severity": "fail", "rule": "untraced", "msg": x} for x in bad[:4]])
    return rules, {**usage, "rounds": 2, "fallback": "the model kept adding facts that are not in your words, so the poster was read off your words by rules: " + "; ".join(bad[:4])}


# ---------------------------------------------------------------- a change in words

COLOURS = {"red": r"红|red", "blue": r"蓝|blue", "green": r"绿|green", "sand": r"米|沙|暖|sand|warm|beige", "night": r"黑|深色|暗|dark|night|black", "festive": r"喜庆|金|festive|gold"}


def change(spec: dict, say: str) -> tuple[dict, list[str]]:
    """The plain changes ("标题改成 X", "make it blue", "横版") without a model. Returns (spec, what changed)."""
    s, did, w = copy.deepcopy(spec), [], say.strip()
    for part in re.split(r"[；;\n]+|，(?=(?:标题|副标题|时间|地点|颜色|换|改))", w):
        p = part.strip()
        m = re.match(r"^(?:把)?(.{1,12}?)\s*(?:改成|改为|换成|change to|to|=|:|：)\s*[「“\"]?(.+?)[」”\"]?$", re.sub(r"^(?:please\s+)?(?:change|set|make)\s+(?:the\s+)?", "", p, flags=re.I), re.I)
        if m:
            name, val = m.group(1).strip(), m.group(2).strip()
            key = next((k for k, rx in KEYS if re.fullmatch(rx, name, re.I)), None)
            if key == "scene":
                s["scene"] = val
                did.append("scene")
                continue
            if key == "link":
                s["link"] = val
                did.append("link")
                continue
            if key in STAMPS:
                f = fact(key, val, s["lang"])
                facts = s["text"].setdefault("facts", [])
                old = next((x for x in facts if x["icon"] == f["icon"]), None)
                old.update(v=val) if old else facts.append(f)
                did.append(key)
                continue
            if key:
                s["text"][key] = val
                did.append(key)
                continue
        lay = next((k for k, v in LAYOUTS.items() if v["zh"] in p or v["en"].lower() in p.lower() or re.search(rf"\b{k}\b", p, re.I)), None)
        if lay:
            s["layout"] = lay
            did.append("layout")
        size = size_of(p)
        if size:
            s["size"] = size
            did.append("size")
        col = next((k for k, rx in COLOURS.items() if re.search(rx, p, re.I)), None)
        if col and not lay:
            s["palette"] = col
            s.pop("accent", None)
            did.append("palette")
        m = re.match(r"^(?:去掉|删掉|不要|remove|drop)\s*(?:the\s+)?(.+)$", p, re.I)
        key = m and next((k for k, rx in KEYS if re.fullmatch(rx, m.group(1).strip(), re.I)), None)
        if key and key != "title":
            if key in STAMPS:
                s["text"]["facts"] = [f for f in s["text"].get("facts") or [] if f["icon"] != STAMPS[key][0]]
            elif key == "link":
                s["link"] = ""
            else:
                s["text"].pop(key, None)
            did.append("-" + key)
    return clean(s), did
