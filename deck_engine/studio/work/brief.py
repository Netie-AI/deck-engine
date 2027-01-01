"""What a message wants. Rules read it first, so a card stands at once and without a model; a model, when there is one,
corrects the reading, writes the short title and drops questions the message already answers. A clumsy request is the normal
case: what is missing gets a default the person can see and change, never a refusal."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .. import any_sample, look_up, skillbook
from ..provider import NobodyAnswers

MAKES = {"deck": "胶片", "doc": "文档", "sheet": "表格", "app": "应用", "poster": "海报", "film": "短片"}
EXT = {".pptx": "deck", ".docx": "doc", ".xlsx": "sheet"}


def kind(f: dict) -> str:
    """What a file is when it serves as the format: by its ending, or (PDF, picture) by the shape of its first page."""
    return EXT.get(Path(f["name"]).suffix.lower()) or f.get("looks") or any_sample.kind_of(f["name"]) or ""


LOOKS = re.compile(r"一句话多种页面|多种页面|几种页面|四种?(?:版式|样子|风格)|one[\s-]?line.{0,12}many[\s-]?pages|four (?:looks|styles|pages)|several (?:looks|pages|styles)", re.I)
FILM = r"(?:短片|短视频|小视频|宣传片|视频(?!会议|号|通话|监控))(?!的?(?:海报|脚本|文案))|\b(?:film|video|reel)\b(?! (?:call|conference|meeting|wall))"
WORDS = (("poster", r"海报|喜报|战报|贺卡|易拉宝|邀请函|宣传单|poster|flyer|greeting card"), ("deck", r"胶片|幻灯|答辩|汇报材料|ppt|slides?\b|deck|presentation|keynote"), ("film", FILM), ("deck", "宣传"), ("sheet", r"表格|台账|清单表|工作簿|excel|xlsx|spreadsheet|workbook|培训计划"),
         ("app", r"看板|应用|小工具|仪表盘|系统|dashboard|\bapp\b|网页"), ("doc", r"文档|word|docx|报告|纪要|周报|总结|方案书|脚本|文案|讲稿|发言稿|minutes|report|memo|letter|邮件"))
ENDS = (("sheet", r"(?<!图|代)表"), *WORDS)            # a Chinese request names its product last: "视频会议系统方案报告" is a report
MEDIA = (("picture", r"图片|照片|插图|插画|配图|(?:画|生成|做|来)(?:一)?[张幅]图(?!表)|\b(?:draw|picture|photo|illustration)\b"), ("voice", r"配音|朗读|读出来|语音|voice.?over|read (?:this|it) (?:aloud|out)"))
SAME = re.compile(r"照着|照这|按照?(?:这个|此|这份|附件|上次|之前|模板|样例|参考)|仿照|参考(?:这个|这份|格式|模板)?|用(?:这个|这份|附件)?(?:模板|参考|样例)|一样的?(?:格式|样子|胶片|表)?|同款|克隆|复刻|复制(?:这个|这份|它的)?(?:格式|版式|样子)|借(?:用)?(?:这个|这份)?(?:的)?(?:格式|版式)|套(?:用)?(?:这个)?模板|模板|same (?:as|format|style|layout|look)|(?:look )?like (?:this|the attached)|clone|replicate|copy (?:this|the|its) (?:format|layout|style|look)|in (?:this|the same) (?:format|layout|style)|(?:use|follow|match) (?:this|the attached|my) (?:pptx|deck|slides?|template|reference|format|style)|reference (?:pptx|deck|template|slides?)|template", re.I)
LAST = re.compile(r"上次|上一?(?:版|份|期|个月|周)|之前(?:那|做)|last (?:time|one|month|week)|previous", re.I)
FORMAT_NAME = re.compile(r"样例|模板|示例|范例|参考|格式|template|sample|example|format", re.I)
THIS = re.compile(r"(?:照着?|按照?|仿照|复制|克隆|复刻|套用?|借用?)(?:这|此|附件|上面|它)|(?:这个|这份|这张|附件)(?:的)?(?:格式|版式|样子|模板)|same (?:format|layout|style|look) as|like (?:this|the attached)|(?:clone|replicate|copy) (?:this|the)|in (?:this|the same) (?:format|layout|style)", re.I)
PARTS = re.compile(r"[，,。；;：:\n]|管(?!理|道|控|线)|包括|带有|要有|\b(?:for|with|that|which)\b", re.I)     # after this come the parts of a thing
HEAD = 1800                 # characters of the papers the first reading sees, shared between them
PAGE = re.compile(r"第\s*(\d{1,2}|[一二三四五六七八九十]{1,3})\s*[页張张]|page\s*(\d{1,2})|p(\d{1,2})\b", re.I)
CHANGE = re.compile(r"^(?:把|将|请把)|改成|换成|换一|换个|删掉|去掉|加一页|加上|太(?:多|少|长|短|空|密|挤)|不要|缩短|精简|重做|调整|颜色|标题|change|remove|delete|shorter|replace|make it", re.I)
ASKING = re.compile(r"[?？]\s*$|^(?:什么|怎么|如何|为什么|哪|谁|是不是|有没有|能不能|what|how|why|who|which|when|is|are|do|does)\b", re.I)
CN = {c: i for i, c in enumerate("零一二三四五六七八九十")}

READ = """You read what somebody typed into a work assistant that makes slides (deck), documents (doc), workbooks (sheet), small data apps (app) posters (poster: one page with few words to hang up or send round) and short films (film: one line of words per shot, captions and music). The words are often short, clumsy or mixed Chinese and English. Work out what they need.
You get the message, their files with the first lines, the projects they have, the kinds of work the assistant knows, what is remembered, and a first reading by rules. Correct the first reading only where the message or the files say otherwise.
- "title": 4 to 16 characters that name this piece of work.
- "about": one sentence: whose work or what matter the file is about, who reads it, what it must achieve. Say only what message, files or memory tell; leave the rest out.
- "request": the request written out properly in 1 to 3 sentences, in the language of the message, with audience, length and stress when they are known.
- "kind": the slug of the known kind of work that fits, else "".
- "一句话多种页面" (or four looks from one sentence) is a deck of four thumbnails, never a poster.
- "way": "same" only when they want the format of an existing file, else "new". "sample": the name of that file.
- "project": the id of the project this belongs to when names, customer or matter agree clearly, else "". "why": the word that shows it.
- "questions": at most 3 things that change the result and that nothing here answers, each with 2 to 4 likely answers, the likeliest first. Never ask what a default settles (colours, fonts, number of pages). No question is a good answer.
JSON only: {"make": "deck|doc|sheet|app|poster|film", "title": "", "about": "", "request": "", "kind": "", "way": "new|same", "sample": "", "project": "", "why": "", "lang": "zh|en", "questions": [{"q": "", "options": [""]}]}"""


def page_count(value) -> int | None:
    """brief.pages is a count. An int stays a count. A leftover list of pages or page numbers becomes that count."""
    if value is None or value is False or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        n = int(value.strip())
        return n if n > 0 else None
    if isinstance(value, (list, tuple)):
        if not value:
            return None
        nums = [x for x in value if isinstance(x, int) and not isinstance(x, bool)]
        if nums and len(nums) == len(value):
            return max(nums)
        return len(value)
    return None


def page_of(text: str) -> list[int]:
    out = []
    for m in PAGE.finditer(text):
        t = m[1] or m[2] or m[3]
        if not t.isdigit():
            a, _, b = t.partition("十")
            t = (CN.get(a, 1) if "十" in t else 0) * 10 + CN.get(b, 0) if "十" in t else CN.get(t, 0)
        out.append(int(t))
    return [n for n in dict.fromkeys(out) if n]


def lang_of(text: str) -> str:
    return "zh" if len(re.findall(r"[\u3400-\u9fff]", text)) >= max(1, len(re.findall(r"[A-Za-z]{2,}", text)) / 3) else "en"


def rules(text: str, files: list[dict], projects: list[dict], store: Path, runs: list[dict] = (), here: str = "") -> dict:
    """files: [{id, name, head}]; projects: [{id, name, about}]; runs: finished files of this project, newest first."""
    t = text.strip()
    said = skillbook.match(store, t, None)
    names = " ".join(f["name"] for f in files)              # the name of a paper says what it is; a word inside it ("training") does not say what to make
    skill = next(iter(said or ([] if SAME.search(t) else skillbook.match(store, names, None))), None)
    goal = re.search(r"(?:[做弄变转改]成|生成|\b(?:in)?to an?\b)(.+)", t, re.I)
    first = sorted((m.start(), i, k) for i, (k, p) in enumerate(WORDS) for m in [goal and re.search(p, goal[1], re.I)] if m)      # "做成胶片，封面放那张海报" is a deck
    clause = re.split(r"[，,。；;\n]", t)[0].strip(" ！!？?的吧")
    last_word = next((k for k, p in ENDS if re.search(rf"(?:{p})$", clause, re.I)), None) if re.search(r"[\u3400-\u9fff]", clause) else None
    make = first[0][2] if first else last_word or next((k for k, p in WORDS if re.search(p, t, re.I)), None)
    looks = bool(LOOKS.search(t))
    if looks:
        make = "deck"
    if re.search(r"胶片|幻灯|\bpptx?\b|\bslides?\b|\bdeck\b|presentation|keynote", t, re.I):
        make = "deck"
    elif re.search(r"\bdocx?\b|word文档|(?:^|[^a-z])文档", t, re.I) and make != "deck":
        make = "doc"
    named = bool(make)
    same, last = bool(SAME.search(t)), bool(LAST.search(t))
    if not make and skill and skill.get("output") in MAKES:
        make = skill["output"]
    from app_studio import ready
    # "做一个 ERP": the ready-made app, no papers needed. What is named first is the thing, the rest are its parts ("做一个ERP，管订单、库存、采购和开票"):
    # a kind of work that is only found among the parts does not decide
    thing = PARTS.split(clause, maxsplit=1)[0]
    of_part = not named and skill and not skillbook.match(store, thing, None)
    rid = None if files else ready.match(thing) if of_part else ready.match(t) if make in (None, "app") else None
    if rid:
        make, skill = "app", None
    office = [f for f in files if EXT.get(Path(f["name"]).suffix.lower())]
    sample = next((f for f in office if FORMAT_NAME.search(f["name"])), None)
    if not sample and (make in (None, "deck")) and (same or len(files) > 1):
        pptx_files = [f for f in office if f["name"].lower().endswith(".pptx")]
        if len(pptx_files) == 1:
            sample = pptx_files[0]
    web = look_up.wants(t)
    if same and not sample and not last:
        rest = [f for f in files if f not in office and any_sample.kind_of(f["name"]) is not None]            # any other file can be the format as well
        sample = next((f for f in rest if FORMAT_NAME.search(f["name"])), None) or next((f for f in office if kind(f) == make), None) \
            or next((f for k in ((".pptx", ".xlsx", ".docx") if not make else ()) for f in office if f["name"].lower().endswith(k) and (len(files) > 1 or here or web)), None)
        if not sample and rest and (len(files) > 1 or here or web or len(files) == 1 and THIS.search(t)):
            sample = next((f for f in rest if kind(f) == make), None) or next((f for e in (".pdf", *sorted(any_sample.PICTURE)) for f in rest if f["name"].lower().endswith(e)), None) or rest[0]
        if not sample and len(files) == 1 and office and THIS.search(t):            # one file and "in the format of this": the words are the content
            sample = office[0]
    if sample and not named:
        make = kind(sample) or make
    if last and not sample:
        made = next((r for r in runs if not named or r.get("kind") == make), None)
        make = make or (made or {}).get("kind")
    else:
        made = None
    m = re.search(r"([两二三四五六七八九十]|\d{1,2})\s*(?:到|至|-|~)?\s*(\d{1,2})?\s*(?:页|pages?|slides?)", t, re.I)
    page_cn = {"两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    lang = lang_of(t or "中")
    if lang == "en" and len(t.split()) < 8 and files:           # three English words over Chinese papers
        lang = lang_of(" ".join(f.get("head") or f["name"] for f in files))
    near = None
    from deck_engine.project.space import take_mention
    mentioned, _clean = take_mention(t, projects)
    if mentioned:
        near = next((p for p in projects if p["id"] == mentioned), None)
    if not here and not near:
        words = lambda s: {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", s)} | {r[i:i + 2] for r in re.findall(r"[\u3400-\u9fff]{2,}", s) for i in range(len(r) - 1)}      # noqa: E731
        hay = words(t + " " + " ".join(f["name"] for f in files)) - words("项目 胶片 报告 材料 帮我 一个 做个 周报 评审 分析")
        score = sorted(((len(hay & words(p["name"] + " " + (p.get("about") or ""))), p) for p in projects), key=lambda x: -x[0])
        near = score[0][1] if score and score[0][0] >= 2 else None
    pages = None
    if m:
        a = page_cn.get(m.group(1), int(m.group(1)) if m.group(1).isdigit() else 0)
        b = int(m.group(2)) if m.group(2) else a
        if 2 <= (b or a) <= 24:
            pages = b or a
    if sample and not pages:
        pages = page_count(sample.get("pages"))
    dense = bool(re.search(r"密排|详细|\bdense\b|\bdetailed\b", t, re.I))
    assumed = ""
    if not files and (make or "deck") == "deck" and len(re.sub(r"\s+", "", t)) <= 16:
        assumed = "没有资料时按工作汇报来做：给主管看，用资料里已有的话，不编数字。" if lang == "zh" else "No papers: a work report for a manager, using only the words given, no invented figures."
    return {"make": make or "deck", "sure": bool(make), "looks": looks, "title": (skill or {}).get("name") or "", "about": "", "request": t, "kind": (skill or {}).get("slug") or "", "way": "same" if sample or made else "new",
            "sample": sample["id"] if sample else "", "like_run": made["id"] if made else "", "project": near["id"] if near else "", "why": near["name"] if near else "", "told": len(said) == 1, "lang": lang, "pages": pages,
            "wants_project": bool(here) or bool(near) or (skill or {}).get("slug") in ("dtrb", "probation", "site-survey", "project-review", "solution-proposal", "acceptance", "boq", "delivery-plan", "po-pack", "risk-register", "sow"), "questions": [], "web": web or bool(look_up.links(t)) or bool(sample) and len(files) == 1 and not here and not re.search(r"\d", t),
            "dense": dense, **({"assumed": assumed} if assumed else {}), **({"ready": rid} if rid else {})}


def understand(text: str, files: list[dict], projects: list[dict], store: Path, known: str = "", runs: list[dict] = (), here: str = "", ask=None) -> dict:
    b = rules(text, files, projects, store, runs, here)
    skills = {s["slug"]: s for s in skillbook.all(store) if s["on"]}
    if b.get("ready"):
        from app_studio import ready
        name = ready.APPS[b["ready"]]
        zh = b["lang"] == "zh"
        b.update(title=name[1] if zh else name[0], kind_name="", wants_project=False,
                 questions=[{"q": "先放示例数据，还是空的直接用？" if zh else "With example rows, or empty for your own?", "options": ["带示例数据，先看效果", "空的，直接录入"] if zh else ["With example rows", "Empty, for our own"]}])
        b["pages"] = page_count(b.get("pages"))
        return b
    if ask and not (b["make"] == "poster" and b["sure"]):      # a poster is read off its own words: no model, so it works off the network too
        shown = "\n".join(f"- {f['name']}: {re.sub(chr(10), ' / ', f.get('head') or '')[:max(300, HEAD // len(files))]}" for f in files) or "none"
        try:
            got = ask(READ, f"Message:\n{text}\n\nFiles:\n{shown}\n\nProjects:\n" + ("\n".join(f"- {p['id']} {p['name']}: {(p.get('about') or '')[:120]}" for p in projects[:30]) or "none")
                      + (f"\nThis chat is inside project {here}." if here else "") + "\n\nKinds of work:\n" + "\n".join(f"- {s['slug']}: {s['name']}. {s['description']}"[:200] for s in skills.values())
                      + f"\n\nRemembered:\n{known or 'nothing'}\n\nFirst reading by rules:\n{json.dumps({k: b[k] for k in ('make', 'kind', 'way', 'title', 'project', 'lang')}, ensure_ascii=False)}", "make")
        except Exception as e:                      # no network, a wrong key: the reading by rules stands, and the card says so
            got, b["no_model"] = {}, (e.said() if isinstance(e, NobodyAnswers) else str(e))[:200]
        if got.get("make") in MAKES and (not b["sure"] or got["make"] != "deck") and not LOOKS.search(text):
            b["make"] = got["make"] if not b["sure"] else b["make"]
        for k in ("title", "about"):
            b[k] = str(got.get(k) or b[k])[:600]
        b["request"] = text.strip()[:600]
        if not b["told"] and not b.get("no_model") and b.get("way") != "same":                       # the kind was read off a file name: the model has seen more
            b["kind"] = got["kind"] if got.get("kind") in skills else ""
        if b.get("way") == "same":
            b["kind"] = ""
        if got.get("lang") in ("zh", "en") and not re.search(r"[\u3400-\u9fff]", text):
            b["lang"] = got["lang"]
        if b["way"] == "new" and got.get("way") == "same" and SAME.search(text):
            f = next((f for f in files if f["name"] == got.get("sample") and any_sample.kind_of(f["name"]) is not None), None)
            if f:
                b.update(way="same", sample=f["id"], make=b["make"] if b["sure"] and Path(f["name"]).suffix.lower() not in EXT else kind(f) or b["make"])
        if not here and any(p["id"] == got.get("project") for p in projects):
            b.update(project=got["project"], why=str(got.get("why") or "")[:40], wants_project=True)
        b["questions"] = skillbook.questions(skillbook.get(store, b["kind"]), b.get("lang") or "zh")[:3] if b.get("no_model") and b["kind"] else [{"q": str(q["q"])[:80], "options": [str(o)[:40] for o in q.get("options") or []][:4]} for q in got.get("questions") or [] if isinstance(q, dict) and q.get("q")][:3]
    elif b["kind"]:
        b["questions"] = skillbook.questions(skillbook.get(store, b["kind"]), b.get("lang") or "zh")[:3]
    if b.get("way") == "same":
        b["kind"] = ""
    if LOOKS.search(text) or b.get("looks"):
        b["make"] = "deck"
        b["sure"] = True
        b["looks"] = True
        if not LOOKS.search(b.get("request") or ""):
            b["request"] = text.strip()[:600]
    if b["make"] == "poster":                   # the words on it are all there is: nothing to ask, no project needed
        from media_engine import plan as poster
        from . import lanes
        try:
            b["title"] = poster.by_rules(text)["text"]["title"][:16] if lanes.poster_words(text) else ""
        except poster.PlanError:
            pass
        b.update(kind="", questions=[], wants_project=False)
    if b["make"] == "film":                     # one line is one shot: the card shows the lines, and they can be changed there
        from . import lanes
        b["script"] = lanes.film_lines(text)
        b.update(kind="", questions=[], wants_project=False, title=(b["script"] or [""])[0].split(" | ")[0][:16 if re.search(r"[\u3400-\u9fff]", "".join(b["script"])) else 40])
    if not b["title"]:
        b["title"] = _short(text) or MAKES[b["make"]]
    b["kind_name"] = skills[b["kind"]]["name"] if b["kind"] in skills else ""
    from .. import recipe as RC
    if b["make"] == "deck" and (rc := RC.find(store, text)):
        b.update(recipe=rc["id"], way="same", sample="")
        b["pages"] = page_count(b.get("pages"))
        return b
    from .. import same_learn as SL
    picked = SL.match_text(store, text)
    if picked:
        ap = SL.apply_pick(store, picked["id"])
        if ap.get("class") == "style":
            b["look"] = ap.get("look") or {}
        else:
            b["kind"] = ap["id"]
            b["kind_name"] = ap.get("zh") or picked.get("zh") or b["kind_name"]
    b["pages"] = page_count(b.get("pages"))
    if b.get("way") == "same" and b.get("pages") == 2:
        b["kind"], b["kind_name"] = "", ""
    if re.search(r"密排|详细|\bdense\b|\bdetailed\b", text or "", re.I):
        b["dense"] = True
    return b


def _short(text: str) -> str:
    """The first line without the asking words: 16 Chinese characters, or whole English words up to 40 letters."""
    t = re.sub(r"^(?:请|麻烦)?(?:帮我|给我|我想|我要)?(?:整理(?:一下)?|做|写|弄|搞|生成|出)?(?:一?[个份张条封篇段]|一下)?(?:这[个份张条封篇些]?)?", "", text.strip().split("\n")[0])
    t = re.sub(r"^(?:please\s+)?(?:can you\s+)?(?:make|create|write|build|generate|i (?:need|want))\s+(?:me\s+)?(?:an?\s+)?", "", t, flags=re.I).strip()
    if re.search(r"[\u3400-\u9fff]", t) or len(t) <= 40:
        return t if len(t) <= 40 and not re.search(r"[\u3400-\u9fff]", t) else t[:16]
    return t[:41].rsplit(" ", 1)[0]


def media(text: str) -> str:
    """"picture" or "voice" when that is all that is asked for: they are made on the page of the media tab, not in a talk."""
    return "" if any(re.search(p, text, re.I) for _, p in WORDS) else next((k for k, p in MEDIA if re.search(p, text, re.I)), "")


def media_words(text: str) -> str:
    """The scene or the line itself, without "生成一张图片，" in front of it."""
    return re.sub(r"^\s*(?:请|麻烦)?(?:帮我|给我)?(?:(?:生成|画|做|来)一?[张幅个]?(?:图片|照片|插图|插画|配图|图)|给(?:这[段句]话?|下面)?配音|(?:draw|make|create|generate)(?: me)? an? (?:picture|photo|image|illustration)(?: of)?)\s*[，,：:。]?\s*", "", text, flags=re.I).strip()


def intent(text: str, run: str, has_files: bool) -> str:
    """make | change | ask, for a message in a chat. run: what the last result is (deck, doc, sheet, app, media), "" for none."""
    t, has_run = text.strip(), bool(run)
    goal = re.search(r"(?:[做弄变转写]成|生成|整理成|[做写出弄](?:一?[个份张])|\b(?:in)?to an?\b|\bas an?\b)(.+)", t, re.I)
    other = next((k for k, p in WORDS if goal and re.search(p, goal[1], re.I)), None)
    if has_run and other and other != run and not page_of(t):              # "把风险做成 Excel 台账" after a deck is a new file
        return "make"
    if run in ("poster", "film") and not other and not ASKING.search(t) and not re.search(r"再做|另做|新做|[做写](?:一?[个份张条])", t):      # what is said under a poster or a film is about it
        return "change"
    if has_run and (CHANGE.search(t) or page_of(t)) and not re.search(r"再做|另做|新做|做一?[个份]|写一?[个份]|生成", t):
        return "change"
    if ASKING.search(t) and not re.search(r"(?:能不能|可以|帮我).*(?:做|写|弄|生成|改)", t):
        return "ask"
    if has_run and not has_files and not any(re.search(p, t, re.I) for _, p in WORDS) and len(t) < 40:
        return "change"
    return "make"
