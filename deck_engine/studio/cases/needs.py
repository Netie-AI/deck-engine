"""What the papers of a project cannot answer, and where people get it: product documents, the knowledge base, the internal
model, the site, the customer. Each gap becomes a help request with a prompt ready to paste; what comes back is dropped in
as a paper of its own and closes the request. Nothing here is sent anywhere: the person asks, in the tool their company
allows, and brings the document back.

A request is built from the `sources` of a kind:
  {"id", "zh", "pages": [...], "when": {"miss_fields"|"miss_roles"|"text"|"always"}, "per": "model"?,
   "where": [{"tool": "weknow"|"gts"|"support"|"customer"|"site"|"hr"|"person", "ask": "prompt", "search": "words"}],
   "back": [roles], "why": "..."}
Prompts carry product names, the scene and the place, never the customer's name or the order's figures."""
from __future__ import annotations

import re
from urllib.parse import quote_plus

TOOLS = {
    "weknow": "WeKnow 知识库",
    "gts": "GTS 大模型（GTS LLM）",
    "support": "产品文档网站（技术支持）",
    "customer": "客户",
    "site": "现场工勘",
    "hr": "HRBP",
    "person": "同事",
}
NOT_A_PRODUCT = re.compile(r"服务(?!器)|(?<!server )service|cable|线缆|光纤|光模块|模块|transceiver|license|许可|软件订阅|安装|实施|培训|保修|维保|hi-?care|导轨|rail|电源线|配件|kit|sns|备件|spare", re.I)


def items(k: dict, s: dict, most: int = 8) -> list[str]:
    """The products of the order by name, as the quotation writes them: the things a datasheet exists for."""
    rows = (s["tables"].get("boq") or {}).get("rows") or []
    got: list[str] = []
    for r in rows:
        name = str(r.get("name") or "").strip()
        model = str(r.get("model") or "").strip()
        say = name if re.search(r"[A-Za-z]{2,}", name) else model if re.search(r"[A-Za-z]{2,}", model) else name     # the brand and product, as people search for it
        say = re.sub(r"\s+", " ", say)[:60].strip(" ,;，")
        if not say or NOT_A_PRODUCT.search(name + " " + model) or len(say) < 4:
            continue
        if not any(say.lower() in g.lower() or g.lower() in say.lower() for g in got):
            got.append(say)
    return got[:most]


def _key(item: str) -> list[str]:
    """What names this product and no other: its code ("S800"), else the whole name."""
    codes = [w for w in re.split(r"[\s/，,()（）]+", item) if re.search(r"\d", w) and re.search(r"[A-Za-z]", w)]
    return codes or [item]


def answers(src: dict, item: str, text: str) -> bool:
    """A document answers a request when it is about that product and about that topic, or says it answers it."""
    t = text.lower()
    if f"问题：{src['zh']}".lower() in t:
        return item.lower() in t if item else True
    if item and not any(c.lower() in t for c in _key(item)):
        return False
    return bool(re.search(src.get("match") or re.escape(src["zh"]), text, re.I))


def _when(w: dict, k: dict, s: dict, roles: set, text: str) -> bool:
    if w.get("always"):
        return True
    if any(f not in s["fields"] for f in w.get("miss_fields") or []):
        return True
    if w.get("miss_roles") and not roles & set(w["miss_roles"]):
        return True
    if w.get("text") and re.search(w["text"], text, re.I):
        return True
    if w.get("miss_lists") and not any((s["lists"].get(x) or {}).get("items") for x in w["miss_lists"]):
        return True
    return False


def _fill(t: str, **v) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: str(v.get(m[1]) or ""), t).strip()


def link(words: str) -> str:
    """A public web search limited to the product documentation site. The words hold product names only."""
    return "https://www.bing.com/search?q=" + quote_plus(f"site:support.huawei.com {words}")


def build(k: dict, s: dict, digs: list[dict], asks: list[dict] = ()) -> list[dict]:
    """[{"id", "zh", "why", "pages", "item", "where": [{"tool", "name", "prompt", "search", "url"}], "back", "done", "by"}]"""
    roles = {d["role"] for d in digs}
    text = " ".join(" ".join(r["cells"]) for d in digs for r in d["rows"][:3000])
    back_text = {d["name"]: " ".join(" ".join(r["cells"]) for r in d["rows"]) for d in digs}
    scene = (s["fields"].get("network") or {}).get("show") or k.get("scene") or k["zh"]
    place = (s["fields"].get("place") or {}).get("show") or ""
    goods = items(k, s)
    out = []
    for src in k.get("sources") or []:
        if not _when(src.get("when") or {}, k, s, roles, text):
            continue
        for it in (goods if src.get("per") == "model" else [""]):
            if src.get("per") == "model" and not goods:
                break
            v = {**{f: g["show"] for f, g in s["fields"].items()}, "item": it, "items": "、".join(goods) or "（配置清单里的设备）", "scene": scene, "place": place, "kind": k["zh"]}
            back = [d for d in digs if d["role"] in (src.get("back") or []) and answers(src, it, d["name"] + " " + back_text[d["name"]][:20000])]
            where = []
            for w in src["where"]:
                x = {"tool": w["tool"], "name": TOOLS.get(w["tool"], w["tool"])}
                if w.get("ask"):
                    x["prompt"] = _fill(w["ask"], **v)
                if w.get("search"):
                    x["search"] = _fill(w["search"], **v)
                    x["url"] = link(x["search"])
                where.append(x)
            out.append({"id": src["id"] + (f":{it}" if it else ""), "zh": src["zh"] + (f"：{it}" if it else ""), "why": src.get("why") or "", "pages": src.get("pages") or [],
                        "item": it, "where": where, "back": src.get("back") or [], "done": bool(back), "by": [d["name"] for d in back]})
    for q in asks or []:                    # what the review asked a person stays a request until it is answered
        out.append({"id": "ask:" + q["ask"][:40], "zh": q["ask"], "why": q.get("why") or "", "pages": [], "item": "", "back": [], "done": False, "by": [],
                    "where": [{"tool": "person", "name": q.get("who") or TOOLS["person"], "prompt": q["ask"]}]})
    return out


def pack(project: str, reqs: list[dict]) -> str:
    """The help pack as plain Markdown: one section per open request, every prompt ready to paste."""
    open_ = [r for r in reqs if not r["done"]]
    lines = [f"# 资料求助包：{project}", "", f"还缺 {len(open_)} 项，已经补到 {len(reqs) - len(open_)} 项。",
             "每一项：把提示词贴到对应的工具里，把找到的文档下载下来（或者把回答存成 txt），拖回这个项目。文档里写的才会进胶片。", ""]
    for n, r in enumerate(open_, 1):
        lines += [f"## {n}. {r['zh']}", ""]
        if r["why"]:
            lines += [f"为什么要：{r['why']}", ""]
        for w in r["where"]:
            lines.append(f"**{w['name']}**")
            if w.get("prompt"):
                lines += ["", "```", w["prompt"], "```"]
            if w.get("url"):
                lines += ["", f"搜索：{w['search']}  ", w["url"]]
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"
