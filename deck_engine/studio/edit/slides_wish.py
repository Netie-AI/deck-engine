"""Say what to change on a slide, for what is selected, the page or the deck. The hands of same_hand work on a copy, measure every step and take
back what breaks the page. What comes out is shown before and after; only "keep" makes it a step of the file, and one undo takes it back."""
from __future__ import annotations

import copy
import json
import os
import re
import secrets
import tempfile
import threading
import time
from pathlib import Path

from lxml import etree

from . import EditError, slides_draw as D, slides_more as M
from .slides_steps import Deck, clean
from .slides_zip import A, P, Pack

JOBS: dict[str, dict] = {}
WID = re.compile(r"^[0-9a-f]{12}$")


class Stopped(Exception):
    pass


def can_see() -> bool:
    """Is there an Office that may draw a true picture?"""
    from ...learn import _soffice
    return os.name == "nt" or bool(_soffice())


def picture(blob: bytes, to: Path) -> bool:
    from .. import same
    with tempfile.TemporaryDirectory(prefix="nd-") as t:
        if not same._previews(Path(t), "pptx", blob, 1):
            return False
        to.write_bytes((Path(t) / "p01.jpg").read_bytes())
        return True


def ready() -> tuple[bool, str]:
    from ..cases import ai
    return ai.ready()


def ask(system: str, prompt: str, need: str) -> dict:
    from .. import kb_fill
    return kb_fill.ask(system, prompt, 8000, need)


def words(root) -> str:
    return "\n".join(t for p in root.iter(A + "p") if (t := D.words(p).strip()))


def start(f: Path, m: dict, x: dict) -> dict:
    """x: {text, slide, ks, scope: "slide" | "deck", was: {wish, question}} -> {id}; state() says how far it is."""
    text = clean(x.get("text")).strip()[:2000]
    if not text:
        raise EditError("说一句要改什么 | Say what to change")
    ok, _ = ready()
    if not ok:
        raise EditError("还没有连上模型，先到设置里填一次 Key；其他功能照常能用 | No model is connected yet: add a key in Settings once. Everything else works without it")
    d = Deck(Pack(f))
    d.slide(x.get("slide"))
    wid = secrets.token_hex(6)
    for old in sorted(JOBS, key=lambda j: JOBS[j]["at"])[:-20]:
        JOBS.pop(old)
    JOBS[wid] = {"state": "running", "log": [], "at": time.time(), "stop": False}
    threading.Thread(target=_work, args=(f, m["now"], x, text, JOBS[wid], wid), daemon=True).start()
    return {"id": wid}


def _work(f: Path, now: int, x: dict, text: str, j: dict, wid: str) -> None:
    from .. import same_hand as SH
    from .slides import drawn, one_slide

    def log(t):
        if j["stop"]:
            raise Stopped
        j["log"].append(str(t)[:120])

    def asked(system, prompt, need):
        log("模型在想怎么改 | The model is thinking")
        got = ask(system, prompt, need)
        log("收到，正在改并量一遍 | Got it, changing and measuring")
        return got
    try:
        d, deck = Deck(Pack(f)), x.get("scope") == "deck"
        no = d.no(x["slide"])
        all_ = "\n".join(words(D.tree(d.p, s["part"])) for s in d.slides)
        zh = len(re.findall(r"[\u4e00-\u9fff]", all_ or text)) > len(all_ or text) / 12
        wish = text
        if x.get("ks"):
            mine = [words(e) for _, e, _ in d.get(x["slide"], x["ks"])]
            wish += f"\n(They have selected this on page {no if deck else 1}. It is meant, unless they say otherwise:\n" + "\n".join(f"- {t[:400]}" for t in mine if t) + ")"
        elif deck:
            wish += f"\n(They are looking at page {no}.)"
        if isinstance(x.get("was"), dict):
            wish = f"{clean(x['was'].get('wish'))[:2000]}\nYou asked: {clean(x['was'].get('question'))[:300]}\nThe person answers: {wish}"
        blob = f.read_bytes() if deck else one_slide(f, int(x["slide"]))
        h = SH.Hand(blob, "zh" if zh else "en", all_, wish)
        got = SH.work(h, wish, asked, None, log)
        if got["again"]:
            got["say"] = "这是要重写整份，不是改这一页。回到聊天里说这句话 | That means writing the whole deck again. Say it in the chat instead"
        out = {"say": got["say"], "ask": got["ask"], "wish": wish if got["ask"] else "", "tried": [_plain(t) for t in got["tried"][:3]], "steps": []}
        if got["steps"] and not got["ask"]:
            c = changes(d, Pack(blob), Pack(h.blob), now)
            if c["xml"] or c["add"] or c["drop"]:
                (f.parent / f"wish-{wid}.json").write_text(json.dumps(c, ensure_ascii=False), "utf-8")
                steps = got["steps"] if deck else [re.sub(r"^(第 )1( 页)|^(page )1\b", lambda q: f"第 {no} 页" if q[1] else f"page {no}", t) for t in got["steps"]]
                p = Pack(merge(f, c))
                main, slides = D.order(p)
                shown = [n for n, s in enumerate(slides) if str(s["id"]) in c["xml"] or str(s["id"]) not in {str(q["id"]) for q in d.slides}][:12]
                out |= {"steps": steps, "slides": [{"id": slides[n]["id"], "n": n + 1, "html": drawn(p, slides[n]["part"], main, n + 1, wid + D.stamp(p, slides[n]["part"]))} for n in shown], "drop": len(c["drop"])}
        j.update(state="done", result=out)
    except Stopped:
        j.update(state="stopped")
    except EditError as e:
        j.update(state="failed", error=str(e))
    except Exception as e:                                  # a model that answers rubbish, a line that is down: the file stays and that is said
        j.update(state="failed", error=f"这次没有改成，文件还是原样（{type(e).__name__}） | Not changed, the file is as it was ({type(e).__name__})")


def _plain(t: str) -> str:
    """What was tried and not done, without the name of the tool."""
    return re.sub(r"^\w+: ", "", str(t))[:200]


def state(f: Path, wid: str) -> dict:
    j = JOBS.get(wid) if WID.match(wid) else None
    if not j:
        raise FileNotFoundError(wid)
    return {"state": j["state"], "log": j["log"][-1:], "seconds": round(time.time() - j["at"]), **({"result": j["result"]} if j["state"] == "done" else {}), **({"error": j["error"]} if j["state"] == "failed" else {})}


def stop(f: Path, wid: str) -> dict:
    if wid in JOBS:
        JOBS[wid]["stop"] = True
    if WID.match(wid):
        (f.parent / f"wish-{wid}.json").unlink(missing_ok=True)
    return {"ok": True}


def bare(root) -> bytes:
    """A slide as it reads, without the empty run properties python-pptx leaves where it only looked."""
    root = copy.deepcopy(root)
    for e in [e for e in root.iter(A + "rPr") if not len(e) and not e.attrib]:
        e.getparent().remove(e)
    return etree.tostring(root, method="c14n")


def same(a, b) -> bool:
    return bare(a) == bare(b)


def changes(d: Deck, before: Pack, after: Pack, now: int) -> dict:
    """What the hands did, slide by slide: python-pptx has written the whole file again, but only this goes back into it."""
    (_, was), (_, new) = D.order(before), D.order(after)
    old, out, last = {s["id"]: s for s in was}, {"now": now, "xml": {}, "crc": {}, "add": [], "drop": []}, None
    for s in new:
        root = after.xml(s["part"])
        if s["id"] in old:
            if not same(root, before.xml(old[s["id"]]["part"])):
                out["xml"][str(s["id"])] = etree.tostring(root, encoding="unicode")
                out["crc"][str(s["id"])] = d.p.crc(d.slide(s["id"])["part"])
            last = s["id"]
        else:
            out["add"].append({"after": last, "layout": after.to(s["part"], "slideLayout"), "xml": etree.tostring(root, encoding="unicode")})
    left = {s["id"] for s in new}
    out["drop"] = [s["id"] for s in was if s["id"] not in left]
    return out


def merge(f: Path, c: dict) -> bytes:
    pack = Pack(f)
    used, d = pack.reach(), Deck(pack)
    for i, xml in c["xml"].items():
        part = d.slide(i)["part"]
        if pack.crc(part) != c["crc"][i]:
            raise EditError("这一页在这之后又改过了，再说一次 | This slide was changed in the meantime, please say it again")
        root = d.p.xml(part, True)
        new = etree.fromstring(xml)
        root.replace(root.find(P + "cSld"), new.find(P + "cSld"))      # transition, animation and what else hangs on the slide stay
    for q in reversed(c["add"]):
        lay = q["layout"] if q["layout"] and pack.has(q["layout"]) else M.layouts(d)[0]["part"]
        root = etree.fromstring(q["xml"])
        M.add_slide(d, M.dump(root), lay, d.no(q["after"]) if q["after"] else 0)
    if c["drop"]:
        M.slides_(d, {"op": "delete", "ids": c["drop"]})
    pack.sweep(used)
    return pack.save()


def take(f: Path, s: dict) -> tuple[bytes, str]:
    """Keep what a wish has made."""
    at = f.parent / f"wish-{s.get('wish')}.json"
    if not WID.match(str(s.get("wish"))) or not at.is_file():
        raise EditError("这个改动已经不在了，再说一次 | This change is gone, please say it again")
    out = merge(f, json.loads(at.read_text("utf-8")))
    at.unlink(missing_ok=True)
    return out, clean(s.get("say"))[:110] or "AI 改的 | Changed by AI"
