"""One design for a whole deck: colour, ground, cover, title and card style chosen together, so page 2 and page 14 belong
to the same hand. A suite is plain data, so it can be kept by a project, saved in a recipe and given to a colleague.

    offers(...)   several suites for one written deck, drawn, governed and told apart by their pictures; the person picks one
    ask_for(...)  a model may design suites of its own for the request; what it says is held to the same rules
    style_of(x)   the `style` of a deck spec; build_spec draws the cover from style["cover"]

The words and figures of a deck never pass through here. No model is needed to dress a deck in another suite.
"""
from __future__ import annotations

import copy
import io
import random
import re

from .. import brand as BRAND
from .. import stage as ST
from ..style import load_pack
from ..util import contrast, hex_rgb

RED = "#C7000B"
KEEP = ("pack", "stage", "brand", "palette", "title_style", "card", "msg_style", "callout_style", "chart_style", "bg_tone", "interlude", "cover", "suite", "variety", "density")
# name, colour, the moods it suits. Red leads: it is the house colour, and the others are for other occasions.
COLOURS = {"red": ("中国红", "Red", RED, "review report bold"), "sea": ("深海蓝", "Deep sea", "#0B4F9E", "technical customer calm report"), "pine": ("松石绿", "Pine", "#0B6B4F", "calm people energy customer"),
           "slate": ("石墨灰", "Slate", "#37424F", "technical review calm"), "plum": ("绛紫", "Plum", "#5B3FA8", "people training bold"), "copper": ("赤铜", "Copper", "#A2480C", "people customer energy"),
           "teal": ("湖水青", "Teal", "#0B6E7C", "technical training calm")}
GROUNDS = {"mast": ("天幕", "Curtain"), "side": ("侧岸", "Bank"), "shelf": ("长台", "Shelf"), "tray": ("托盘", "Tray"), "arc": ("日出", "Sunrise"), "fold": ("折页", "Fold"), "scene": ("实景", "Scene"), "none": ("留白", "Open")}
SCENES = (("review", r"评审|汇报|答辩|述职|经营|复盘|月报|周报|review|report|defen[cs]e|board"), ("technical", r"技术|架构|方案|集群|交付|网络|算力|机房|部署|technical|architecture|cluster|deploy|design"),
          ("customer", r"客户|投标|售前|建议书|合作|customer|bid|proposal|partner|pitch"), ("training", r"培训|课程|学习|新人|讲解|training|course|learn|onboard"),
          ("people", r"团队|文化|员工|活动|年会|感谢|team|culture|event|people"), ("energy", r"绿色|能源|环保|节能|碳|energy|green|carbon|sustain"))
NEUTRAL_PACKS = ("minimal-light", "consulting-light", "mixed-slate", "pitch-light")
HUAWEI_PACKS = ("huawei-red", "hw-report", "huawei-review", "hw-vivid")
PACKS = (*NEUTRAL_PACKS, *HUAWEI_PACKS)
HUAWEI_WANT = re.compile(r"hw-report|huawei|华为|红头汇报", re.I)
DENSE_WANT = re.compile(r"密排|详细|\bdense\b|\bdetailed\b", re.I)
COVERS = ("page:window", "page:bleed", "page:poster", "split", "wash")
TITLES = ("rule", "bar", "rail", "number", "kicker", "plain", "band")
CARDS = ("strip", "filled", "top", "outline", "lift", "halo", "fade", "glass", "none")
HEX = re.compile(r"#[0-9A-Fa-f]{6}")

DESIGN = """You are the art director of a house that makes dense work presentations. Design N looks for ONE deck; the person picks one and every page of the deck is drawn in it.
The request tells the occasion, the reader and the mood. Each look answers it in its own way; no two share a colour or a ground.
"accent": one #RRGGBB, strong enough that white words read on it. Unless the request asks for Huawei or a red brand, do not use #C7000B and do not pick a Huawei pack.
"ground": what stands behind the content: GROUNDS
"cover": page:window (a picture with a white sheet reaching into it) | page:bleed (a picture from edge to edge) | page:poster (the title as large as the page) | split | wash
"pack": minimal-light | consulting-light | mixed-slate | pitch-light | huawei-red | hw-report | huawei-review | hw-vivid
"zh", "en": a short name that says how it feels, 2 to 6 Chinese characters, 1 to 3 English words. No company names.
"scene": what a picture for the cover shows, 6 to 14 English words, no people's names, no words in the picture.
JSON only: {"looks": [{"zh": "", "en": "", "accent": "#1F4E79", "ground": "mast", "cover": "page:window", "pack": "minimal-light", "scene": ""}]}"""


def scenes(text: str) -> set[str]:
    return {k for k, p in SCENES if re.search(p, text or "", re.I)} or {"report"}


def make(colour: str, ground: str, pack: str, cover: str, zh: str = "", en: str = "", rng: random.Random | None = None, scene: str = "", seed: int | None = None) -> dict:
    """A suite from its parts. colour: a name of COLOURS or #RRGGBB."""
    named = COLOURS.get(colour)
    hx = named[2] if named else colour
    if not HEX.fullmatch(hx or "") or contrast(hx, "#FFFFFF") < 3 or ground not in GROUNDS or pack not in PACKS or cover not in COVERS:
        raise ValueError(f"not a suite: {colour}, {ground}, {pack}, {cover}")
    r = rng or random.Random(f"{hx}{ground}{pack}")
    p = load_pack(pack)                           # a pack says what goes with it: a card style of another pack has labels nobody can read
    may = lambda key, floor: [v for v in p.get(key) or floor if v in floor] or list(floor)
    titles = may("title_styles", ("bar", "rule", "kicker"))
    tones = may("bg_tones", ("white", "warm", "cool"))
    if seed is None:
        title_style, bg_tone = r.choice(titles), r.choice(tones)
    else:
        pairs = [(t, tone) for t in titles for tone in tones]
        alt = [p for p in pairs if p != ("bar", "white")] or pairs
        title_style, bg_tone = alt[int(seed) % len(alt)]
    style = {"pack": pack, "stage": ground, "cover": cover, "title_style": title_style,
             "card": r.choice(may("cards", CARDS)), "msg_style": r.choice(may("msg_styles", ("bar", "rail", "line"))),
             "bg_tone": bg_tone, "callout_style": r.choice(may("callout_styles", ("", "note", "soft"))),
             "chart_style": r.choice(may("chart_styles", ("", "focus", "labels")))}
    if pack == "hw-vivid":
        style["palette"] = "vivid"
    if hx.upper() != RED:
        style["brand"] = {"accent": hx.upper()}
    zh = zh or f"{(named or ('自选色',))[0]} · {GROUNDS[ground][0]}"
    en = en or f"{(named or ('', 'Own colour'))[1]}, {GROUNDS[ground][1].lower()}"
    style["suite"] = {"zh": zh[:24], "en": en[:40]}
    return {"id": f"{hx[1:].lower()}-{ground}-{pack}-{cover.replace('page:', '')}", "zh": zh[:24], "en": en[:40], "accent": hx.upper(), "ground": ground, "scene": scene[:160], "style": style}


def draw(n: int = 4, seed: int = 0, request: str = "", avoid: tuple = (), taste: dict | None = None) -> list[dict]:
    """n suites with n grounds and, after the red ones, n colours. The request tilts the colours, the seed deals the rest; what
    this person kept comes a little more often, and nothing is ever shut out."""
    rng, want, taste = random.Random(f"suite:{seed}"), scenes(request), taste or {}
    like = lambda k: 1 + min(2.0, max(-.8, float((taste.get(k) or {}).get("w", 0))))
    def deal(pool: list[str], w) -> list[str]:
        return sorted(pool, key=lambda k: -(rng.random() ** (1 / max(.05, w(k)))))
    grounds = deal([g for g in GROUNDS if g != "none"], like)
    others = deal([c for c in COLOURS if c != "red"], lambda c: like(c) * (3 if want & set(COLOURS[c][3].split()) else 1))
    wants_hw = bool(HUAWEI_WANT.search(request or ""))
    wants_dense_hw = wants_hw and bool(DENSE_WANT.search(request or ""))
    pack_pool = list(HUAWEI_PACKS) if wants_hw else list(NEUTRAL_PACKS)
    covers, packs = deal(list(COVERS[:3]), like), deal(pack_pool, like)
    if wants_dense_hw and "hw-report" in packs:
        packs = ["hw-report", *[p for p in packs if p != "hw-report"]]
    out = []
    for i in range(n * 3):
        if wants_hw:
            colour = "red" if i % 2 == 0 else others[(i // 2) % len(others)]
        else:
            colour = others[i % len(others)]
        x = make(colour, grounds[i % len(grounds)], packs[i % len(packs)], covers[i % len(covers)], rng=rng, seed=seed + i)
        if x["id"] not in avoid:
            out.append(x)
        if len(out) == n:
            break
    return out


def ask_for(ask, request: str, n: int = 3, lang: str = "zh") -> list[dict]:
    """Looks a model designs for this request. A look that breaks a rule is dropped, not bent."""
    got = ask(DESIGN.replace("N looks", f"{n} looks").replace("GROUNDS", " | ".join(f"{k} ({v})" for k, v in ST.KINDS.items())), f"The request:\n{request[:1500]}", "looks")
    out, had = [], set()
    for x in (got.get("looks") or [])[:n + 2] if isinstance(got, dict) else []:
        try:
            s = make(str(x.get("accent") or "").upper(), str(x.get("ground") or ""), str(x.get("pack") or ""), str(x.get("cover") or ""), str(x.get("zh") or ""), str(x.get("en") or ""), scene=str(x.get("scene") or ""))
        except (ValueError, AttributeError):
            continue
        if s["ground"] not in had:
            had.add(s["ground"])
            out.append({**s, "by": "model"})
    return out[:n]


def only(style: dict | None) -> dict:
    """The part of a style that is the design: what a project keeps, a recipe carries and a restyle replaces."""
    return {k: copy.deepcopy(v) for k, v in (style or {}).items() if k in KEEP}


def holds_geometry(style: dict | None) -> bool:
    """Dense pages keep the geometry they were fitted to. A later suite may change colour, cover and depth."""
    st = style or {}
    return st.get("variety") is False or st.get("density") == "dense"


def packed(style: dict, now: dict) -> dict:
    """A design for pages that are packed to the edge (dense_mode.py): the colour, the cover and the depth of it. The rest is geometry the pages were fitted to."""
    return {**only(now), **{k: copy.deepcopy(style[k]) for k in ("brand", "cover", "stage", "suite") if k in style}} if holds_geometry(now) else style


def check(style: dict) -> list[str]:
    """A suite that came from outside (a file, a colleague): nothing but known values gets in."""
    if not isinstance(style, dict):
        return ["style: not an object"]
    bad = [f"style.{k}: not known" for k in style if k not in KEEP]
    one = {"pack": PACKS, "cover": COVERS, "title_style": TITLES, "card": CARDS, "msg_style": ("bar", "rail", "line", "plain"),
           "callout_style": ("", "note", "soft", "outline"), "chart_style": ("", "grid", "focus", "labels"), "bg_tone": ("white", "warm", "cool"), "palette": ("vivid",), "interlude": (True, False), "variety": (True, False),
           "density": ("dense", "standard", "packed", "airy")}
    bad += [f"style.{k}: {str(style[k])[:30]}" for k, v in one.items() if k in style and style[k] not in v]
    if "brand" in style:
        b = style["brand"]
        bad += ["style.brand: only accent"] if not isinstance(b, dict) or set(b) - {"accent", "accent2"} else BRAND.validate(b)
    if "suite" in style and not (isinstance(style["suite"], dict) and set(style["suite"]) <= {"zh", "en"} and all(isinstance(v, str) and len(v) <= 40 and not re.search(r"[<>{}]", v) for v in style["suite"].values())):
        bad.append("style.suite: a name in zh and en")
    st = style.get("stage")
    return bad + (["style.stage: only a kind"] if isinstance(st, dict) and "image" in st else ST.check(st, "style.stage"))


def cover(style: dict, plan: dict, lang: str, seed: int, photo: dict | None = None) -> dict | None:
    """The first slide as one of the pages with depth, in the colour of the suite. None: the pack's own cover."""
    name = str(style.get("cover") or "")
    if not name.startswith("page:"):
        return None
    from . import bloom
    meta = [str(m.get("value")) for m in plan.get("meta") or [] if isinstance(m, dict) and m.get("value")][:4]
    title = re.sub(r"==|\*\*", "", plan["title"])
    c = {"claim": title, "kicker": re.sub(r"==|\*\*", "", plan.get("subtitle") or ""), "source": "   ".join(meta), "lang": lang, "accent": ((style.get("brand") or {}).get("accent") or RED).upper(), **({"photo": photo} if photo else {})}
    s = bloom.deck(c, [name[5:]], f"{seed}{style.get('stage')}{c['accent']}")["slides"][0]
    for b in s["boxes"]:                          # the names and the date are read from the back of the room too
        if b.get("role") == "source":
            b.update(size=28, y=b["y"] - .03, h=.045, role="text")
    return {**s, "title": title}


SHAPE = {"bleed": "scene", "window": "scene", "filmstrip": "scene", "sky": "scene", "behind": "mast", "poster": "mast", "half": "side", "ledge": "shelf", "steps": "shelf", "deck3": "tray", "bento": "tray", "orbit": "arc", "night": "arc", "duel": "fold", "gazette": "fold"}


def of_page(pick: dict, seed: int = 0) -> dict:
    """The suite a single picked page belongs to: its main colour and the ground that is built like it."""
    boxes = pick.get("spec", {}).get("slides", [{}])[0].get("boxes") or []
    area: dict[str, float] = {}
    for b in boxes:
        f = b.get("fill")
        if isinstance(f, str) and HEX.fullmatch(f) and max(hex_rgb(f)) - min(hex_rgb(f)) > 60 and contrast(f, "#FFFFFF") >= 4:
            area[f.upper()] = area.get(f.upper(), 0) + float(b.get("w", 0)) * float(b.get("h", 0))
    colour = max(area, key=area.get) if area else RED
    pack = (pick.get("spec", {}).get("style") or {}).get("pack")
    name = str(pick.get("id") or "")
    ground = SHAPE.get(name) or random.Random(f"of:{name}:{seed}").choice([g for g in GROUNDS if g not in ("none", "scene")])
    return make(colour, ground, pack if pack in PACKS else PACKS[0], f"page:{name}" if f"page:{name}" in COVERS else "page:window", zh=str(pick.get("zh") or "")[:24])


# ------------------------------------------------------------------ dress and govern

def _bad(slide: dict) -> int:
    return sum(x.get("severity") == "fail" for x in slide.get("issues") or [])


def govern(spec: dict, bare: dict | None = None, preview=None) -> tuple[dict, dict, list[int]]:
    """The deck in its suite, with the ground taken off a page only where it broke something the plain page did not break.
    -> (spec, report, pages without their ground, from 1)."""
    from ..engine import preview as P
    look = lambda s: (preview or P)(s, shots=[])["report"]
    rep, off = look(spec), []
    if not any(_bad(s) for s in rep["slides"]):
        return spec, rep, off
    plain = bare or look({**spec, "style": {**spec["style"], "stage": "none"}})
    out = copy.deepcopy(spec)
    for s, p in zip(rep["slides"], plain["slides"]):
        if _bad(s) > _bad(p):
            out["slides"][s["i"]]["stage"] = "none"
            off.append(s["i"] + 1)
    return (out, look(out), off) if off else (spec, rep, off)


def offers(build, suites: list[dict], n: int = 4, log=lambda t: None, preview=None, apart: float = .10) -> list[dict]:
    """build(style) -> the spec of the whole deck. Every suite is drawn on the real pages; one that fails or that looks like one
    already shown is left out: nothing is offered that the checks refuse. -> [{**suite, "shots": [jpeg, ...], "fails", "plain"}] in the order given."""
    from PIL import Image

    from ..engine import preview as P
    from . import look
    out = []
    for x in suites:
        try:
            spec, rep, off = govern(build(x["style"]), preview=preview)
            first = [i for i, s in enumerate(spec["slides"]) if s.get("blocks")]
            pages = [0, *sorted(first, key=lambda i: -len(spec["slides"][i]["blocks"]))[:2]]
            shots = (preview or P)({**spec, "slides": [spec["slides"][i] for i in pages]}, list(range(len(pages))), 960)["images"]
        except Exception as e:                    # one look that cannot be drawn never costs the others
            log(f"这个风格画不出来：{x['zh']}：{type(e).__name__}: {str(e)[:80]}")
            continue
        sig = [look.slide_signature(Image.open(io.BytesIO(shots[i]))) for i in range(len(pages))]
        near = [sum(look.slide_distance(a, b) for a, b in zip(sig, o["sig"])) / len(sig) for o in out]
        if near and min(near) < apart:
            continue
        out.append({**x, "shots": [shots[i] for i in range(len(pages))], "fails": sum(map(_bad, rep["slides"])), "plain": off, "sig": sig})
        if sum(not x["fails"] for x in out) == n:
            break
    good = [x for x in out if not x["fails"]]
    return [{k: v for k, v in x.items() if k != "sig"} for x in good[:n]]


def learned(taste: dict, suite: dict, kept: bool = True) -> dict:
    """What this person picked, as weights per colour, ground and cover. No words of the deck."""
    names = [next((k for k, v in COLOURS.items() if v[2] == suite.get("accent")), None), suite.get("ground"), (suite.get("style") or {}).get("cover"), (suite.get("style") or {}).get("pack")]
    for k, v in list(taste.items()):              # old taste fades, so a year of blue does not decide tomorrow
        v["w"] = round(v.get("w", 0) * .96, 4)
    for k in filter(None, names):
        t = taste.setdefault(k, {"w": 0, "n": 0})
        t["w"], t["n"] = round(max(-.8, min(2.0, t["w"] + (.35 if kept else -.2))), 4), t["n"] + 1
    return taste
