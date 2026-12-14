"""Motion in a deck: slide transitions and per-element animations, as the spec says them and as
PowerPoint stores them (p:transition, p:timing). Deck Studio previews the same vocabulary in the browser.

Spec:
  style.transition or slide.transition: "fade" | "push" | "wipe" | "morph" | "none",
      or {"kind": ..., "dir": "left"|"right"|"up"|"down", "ms": 300..5000}
      (dir is the way the slides move: push "left" brings the new slide in from the right)
  slide.animations: [{"target": "title" | "blocks[2]" | "boxes[0]",
                      "type": "entrance" | "emphasis" | "exit",
                      "effect": entrance/exit "appear"|"fade"|"fly"|"wipe"|"zoom", emphasis "pulse"|"grow"|"spin",
                      "trigger": "click" | "with" | "after",
                      "delay": ms, "duration": ms, "dir": "left"|"right"|"top"|"bottom" (fly and wipe: where from)}]
The list order is the play order. The first animation that is not on a click starts with the slide.
"""
from __future__ import annotations

import re

TRANSITIONS = ("none", "fade", "push", "wipe", "morph")
TR_DIRS = {"left": "l", "right": "r", "up": "u", "down": "d"}
TYPES = ("entrance", "emphasis", "exit")
EFFECTS = {"entrance": ("appear", "fade", "fly", "wipe", "zoom"),
           "exit": ("appear", "fade", "fly", "wipe", "zoom"),
           "emphasis": ("pulse", "grow", "spin")}
TRIGGERS = ("click", "with", "after")
A_DIRS = ("left", "right", "top", "bottom")
TARGET = re.compile(r"^(title|blocks\[\d{1,3}\]|boxes\[\d{1,3}\])$")
MAX_ANIMS = 60

PRESET = {"appear": 1, "fly": 2, "fade": 10, "wipe": 22, "zoom": 53, "grow": 6, "spin": 8, "pulse": 26}
CLASS = {"entrance": "entr", "exit": "exit", "emphasis": "emph"}
FLY_SUB = {"bottom": 4, "top": 1, "left": 8, "right": 2}
WIPE_FILTER = {"bottom": "wipe(up)", "top": "wipe(down)", "left": "wipe(right)", "right": "wipe(left)"}


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def transition_of(value) -> tuple[str | None, str | None, int | None]:
    """A spec transition (string or object) -> (kind, dir, ms)."""
    if isinstance(value, dict):
        return value.get("kind"), value.get("dir"), value.get("ms")
    return value, None, None


def check_transition(value, path: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, (str, dict)):
        return [f"{path}: a transition is a name or {{kind, dir, ms}}"]
    kind, d, ms = transition_of(value)
    errs = []
    if kind not in TRANSITIONS:
        errs.append(f"{path}: '{kind}' not in {TRANSITIONS}")
    if d is not None and d not in TR_DIRS:
        errs.append(f"{path}.dir: one of {tuple(TR_DIRS)}")
    if ms is not None and (not _num(ms) or not 100 <= ms <= 10000):
        errs.append(f"{path}.ms: 100 to 10000")
    return errs


def check_animations(anims, path: str, n_blocks: int, n_boxes: int) -> list[str]:
    if anims is None:
        return []
    if not isinstance(anims, list):
        return [f"{path}: a list of {{target, type, effect, trigger, delay, duration}}"]
    if len(anims) > MAX_ANIMS:
        return [f"{path}: {len(anims)} animations, the limit is {MAX_ANIMS}"]
    errs = []
    for k, a in enumerate(anims):
        q = f"{path}[{k}]"
        if not isinstance(a, dict):
            errs.append(f"{q}: must be an object")
            continue
        t = a.get("target")
        if not isinstance(t, str) or not TARGET.match(t):
            errs.append(f"{q}.target: 'title', 'blocks[n]' or 'boxes[n]'")
        else:
            m = re.match(r"(blocks|boxes)\[(\d+)\]", t)
            if m and int(m.group(2)) >= (n_blocks if m.group(1) == "blocks" else n_boxes):
                errs.append(f"{q}.target: {t} is not on this slide")
        ty = a.get("type", "entrance")
        if ty not in TYPES:
            errs.append(f"{q}.type: one of {TYPES}")
            continue
        if a.get("effect", "fade") not in EFFECTS[ty]:
            errs.append(f"{q}.effect: for {ty} one of {EFFECTS[ty]}")
        if a.get("trigger", "click") not in TRIGGERS:
            errs.append(f"{q}.trigger: one of {TRIGGERS}")
        for key, lo, hi in (("delay", 0, 60000), ("duration", 50, 20000)):
            v = a.get(key)
            if v is not None and (not _num(v) or not lo <= v <= hi):
                errs.append(f"{q}.{key}: ms, {lo} to {hi}")
        if a.get("dir") is not None and a["dir"] not in A_DIRS:
            errs.append(f"{q}.dir: one of {A_DIRS}")
    return errs


# ---------------------------------------------------------------- PowerPoint XML

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
P14 = "http://schemas.microsoft.com/office/powerpoint/2010/main"
P159 = "http://schemas.microsoft.com/office/powerpoint/2015/09/main"


def transition_xml(value) -> str | None:
    """p:transition for a slide (None for no transition). Morph keeps PowerPoint's own form with a
    fade fallback; a set duration goes in p14:dur with a plain fallback, as PowerPoint writes it."""
    kind, d, ms = transition_of(value)
    if kind not in ("fade", "push", "wipe", "morph"):
        return None
    if kind == "morph":
        dur = int(ms or 1600)
        return (f'<mc:AlternateContent xmlns:mc="{MC}" xmlns:p159="{P159}"><mc:Choice Requires="p159">'
                f'<p:transition xmlns:p="{P_NS}" xmlns:p14="{P14}" spd="slow" p14:dur="{dur}">'
                f'<p159:morph option="byObject"/></p:transition></mc:Choice>'
                f'<mc:Fallback><p:transition xmlns:p="{P_NS}" spd="slow"><p:fade/></p:transition>'
                f'</mc:Fallback></mc:AlternateContent>')
    dd = TR_DIRS.get(d or "left", "l")
    inner = {"fade": "<p:fade/>", "push": f'<p:push dir="{dd}"/>', "wipe": f'<p:wipe dir="{dd}"/>'}[kind]
    if ms is None:
        return f'<p:transition xmlns:p="{P_NS}" spd="med">{inner}</p:transition>'
    spd = "fast" if ms <= 500 else "med" if ms <= 750 else "slow"
    return (f'<mc:AlternateContent xmlns:mc="{MC}" xmlns:p14="{P14}"><mc:Choice Requires="p14">'
            f'<p:transition xmlns:p="{P_NS}" spd="{spd}" p14:dur="{int(ms)}">{inner}</p:transition></mc:Choice>'
            f'<mc:Fallback><p:transition xmlns:p="{P_NS}" spd="{spd}">{inner}</p:transition></mc:Fallback>'
            f'</mc:AlternateContent>')


class _Ids:
    def __init__(self):
        self.n = 0

    def __call__(self) -> int:
        self.n += 1
        return self.n


def _tgt(spid: int) -> str:
    return f'<p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl>'


def _set_vis(ids, spid: int, val: str, at: int) -> str:
    return (f'<p:set><p:cBhvr><p:cTn id="{ids()}" dur="1" fill="hold"><p:stCondLst><p:cond delay="{at}"/></p:stCondLst></p:cTn>'
            f'{_tgt(spid)}<p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr>'
            f'<p:to><p:strVal val="{val}"/></p:to></p:set>')


def _anim(ids, spid: int, attr: str, a: str, b: str, dur: int) -> str:
    return (f'<p:anim calcmode="lin" valueType="num"><p:cBhvr additive="base"><p:cTn id="{ids()}" dur="{dur}" fill="hold"/>'
            f'{_tgt(spid)}<p:attrNameLst><p:attrName>{attr}</p:attrName></p:attrNameLst></p:cBhvr>'
            f'<p:tavLst><p:tav tm="0"><p:val><p:strVal val="{a}"/></p:val></p:tav>'
            f'<p:tav tm="100000"><p:val><p:strVal val="{b}"/></p:val></p:tav></p:tavLst></p:anim>')


def _effect_body(ids, a: dict, spid: int, dur: int) -> tuple[str, int]:
    """The behaviours of one effect on one shape, and the PowerPoint preset subtype."""
    ty, eff = a.get("type", "entrance"), a.get("effect", "fade")
    frm = a.get("dir") or "bottom"
    out, sub = [], 0
    if ty == "emphasis":
        if eff == "spin":
            out.append(f'<p:animRot by="21600000"><p:cBhvr><p:cTn id="{ids()}" dur="{dur}" fill="hold"/>{_tgt(spid)}'
                       f'<p:attrNameLst><p:attrName>r</p:attrName></p:attrNameLst></p:cBhvr></p:animRot>')
        else:
            pulse = eff == "pulse"
            by = 110000 if pulse else 150000
            half = max(50, dur // 2) if pulse else dur
            rev = ' autoRev="1"' if pulse else ""
            out.append(f'<p:animScale><p:cBhvr><p:cTn id="{ids()}" dur="{half}"{rev} fill="hold"/>'
                       f'{_tgt(spid)}</p:cBhvr><p:by x="{by}" y="{by}"/></p:animScale>')
        return "".join(out), sub
    entering = ty == "entrance"
    if entering:
        out.append(_set_vis(ids, spid, "visible", 0))
    tr = "in" if entering else "out"
    if eff == "fade":
        out.append(f'<p:animEffect transition="{tr}" filter="fade"><p:cBhvr><p:cTn id="{ids()}" dur="{dur}"/>{_tgt(spid)}</p:cBhvr></p:animEffect>')
    elif eff == "wipe":
        sub = FLY_SUB[frm]
        out.append(f'<p:animEffect transition="{tr}" filter="{WIPE_FILTER[frm]}"><p:cBhvr><p:cTn id="{ids()}" dur="{dur}"/>{_tgt(spid)}</p:cBhvr></p:animEffect>')
    elif eff == "fly":
        sub = FLY_SUB[frm]
        off = {"bottom": ("#ppt_x", "1+#ppt_h/2"), "top": ("#ppt_x", "0-#ppt_h/2"),
               "left": ("0-#ppt_w/2", "#ppt_y"), "right": ("1+#ppt_w/2", "#ppt_y")}[frm]
        x0, y0 = (off[0], "#ppt_x"), (off[1], "#ppt_y")
        if not entering:
            x0, y0 = (x0[1], x0[0]), (y0[1], y0[0])
        out.append(_anim(ids, spid, "ppt_x", x0[0], x0[1], dur))
        out.append(_anim(ids, spid, "ppt_y", y0[0], y0[1], dur))
    elif eff == "zoom":
        sub = 16
        w0, h0 = ("0", "#ppt_w"), ("0", "#ppt_h")
        if not entering:
            w0, h0 = (w0[1], w0[0]), (h0[1], h0[0])
        out.append(_anim(ids, spid, "ppt_w", w0[0], w0[1], dur))
        out.append(_anim(ids, spid, "ppt_h", h0[0], h0[1], dur))
        out.append(f'<p:animEffect transition="{tr}" filter="fade"><p:cBhvr><p:cTn id="{ids()}" dur="{dur}"/>{_tgt(spid)}</p:cBhvr></p:animEffect>')
    if not entering:
        out.append(_set_vis(ids, spid, "hidden", max(0, dur - 1)))
    return "".join(out), sub


def timing_xml(anims: list[dict], shapes: dict[str, list[int]]) -> tuple[str | None, list[str]]:
    """p:timing for a slide. `shapes` maps a target ('title', 'blocks[2]') to the shape ids it became.
    Returns (xml or None, notes on targets with no shape)."""
    notes, steps = [], []
    for a in anims or []:
        ids_ = shapes.get(a.get("target")) or []
        if not ids_:
            notes.append(f"animation on {a.get('target')}: nothing on the slide to animate")
            continue
        steps.append((a, ids_))
    if not steps:
        return None, notes
    # click groups -> sub-groups that start together ('with') or one after another ('after')
    clicks = []
    for a, sp in steps:
        trig = a.get("trigger", "click")
        dur = int(a.get("duration") or (0 if a.get("effect") == "appear" else 500))
        dur = max(1, dur)
        delay = int(a.get("delay") or 0)
        if trig == "click" or not clicks:
            clicks.append({"auto": trig != "click", "pars": [{"at": 0, "eff": []}]})
        elif trig == "after":
            g = clicks[-1]
            end = max((p["at"] + max((e["delay"] + e["dur"] for e in p["eff"]), default=0)) for p in g["pars"])
            g["pars"].append({"at": end, "eff": []})
        clicks[-1]["pars"][-1]["eff"].append({"a": a, "sp": sp, "dur": dur, "delay": delay, "trig": trig})
    ids = _Ids()
    root, seq = ids(), ids()
    out = []
    for g in clicks:
        cond = '<p:cond delay="indefinite"/>' + (f'<p:cond evt="onBegin" delay="0"><p:tn val="{seq}"/></p:cond>' if g["auto"] else "")
        gid = ids()
        pars = []
        for p in g["pars"]:
            pid = ids()
            effs = []
            for e in p["eff"]:
                a = e["a"]
                node = {"click": "clickEffect", "with": "withEffect", "after": "afterEffect"}[e["trig"]]
                for k, spid in enumerate(e["sp"]):
                    eid = ids()
                    body, sub = _effect_body(ids, a, spid, e["dur"])
                    nt = node if k == 0 else "withEffect"
                    effs.append(f'<p:par><p:cTn id="{eid}" presetID="{PRESET[a.get("effect", "fade")]}" presetClass="{CLASS[a.get("type", "entrance")]}" '
                                f'presetSubtype="{sub}" fill="hold" nodeType="{nt}"><p:stCondLst><p:cond delay="{e["delay"]}"/></p:stCondLst>'
                                f'<p:childTnLst>{body}</p:childTnLst></p:cTn></p:par>')
            pars.append(f'<p:par><p:cTn id="{pid}" fill="hold"><p:stCondLst><p:cond delay="{p["at"]}"/></p:stCondLst>'
                        f'<p:childTnLst>{"".join(effs)}</p:childTnLst></p:cTn></p:par>')
        out.append(f'<p:par><p:cTn id="{gid}" fill="hold"><p:stCondLst>{cond}</p:stCondLst>'
                   f'<p:childTnLst>{"".join(pars)}</p:childTnLst></p:cTn></p:par>')
    xml = (f'<p:timing xmlns:p="{P_NS}"><p:tnLst><p:par><p:cTn id="{root}" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>'
           f'<p:seq concurrent="1" nextAc="seek"><p:cTn id="{seq}" dur="indefinite" nodeType="mainSeq"><p:childTnLst>{"".join(out)}</p:childTnLst></p:cTn>'
           f'<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>'
           f'<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst>'
           f'</p:seq></p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>')
    return xml, notes
