"""A result the person opened with "自己动手改", changed there and put back: it is the newest version in the chat, and the chat goes on from it.

What he did by hand is never lost to a model: a deck is changed in the file itself (desk._same_hands). What cannot be done in the file would be
written anew from the papers, without his changes, so that is asked first and then starts from the version before his."""
from __future__ import annotations

import contextlib
import json
import shutil
import time
from pathlib import Path

from .. import edit, same

ANEW = ("重新写一份，不要我改的", "Write it anew, without my changes")
MYSELF = ("不用了，我在编辑器里改", "No, I will change it in the editor")
GONE = shutil.ignore_patterns("out.*", "p??.jpg", "pages.json", "spec.json", "run.json")      # drawn from the version before


def put_back(store: Path, pid: str, cid: str, eid: str, log=lambda t: None, render=None) -> dict:
    from . import desk
    f, m = edit.path(store, eid)
    o, t0 = m.get("origin") or {}, time.time()
    if (o.get("pid"), o.get("cid")) != (pid, cid):
        raise FileNotFoundError(eid)
    if not m["now"]:
        raise edit.EditError("还没有改动 | Nothing was changed yet")
    k = edit.KINDS[m["kind"]]
    blob = k.out(f, m)[0] if k.out else f.read_bytes()
    rd, r = desk._run(store, pid, o["rid"])
    nd = desk._dir(store, "projects", pid) / "runs" / desk.secrets.token_hex(6)
    shutil.copytree(rd, nd, ignore=GONE)
    try:
        (nd / f"out.{r['ext']}").write_bytes(blob)
        log("画出来")
        with render or contextlib.nullcontext():
            n = _pictures(nd, r["ext"], blob)
        steps = [s["say"] for s in m["steps"][:m["now"]]]
        run = {**{a: b for a, b in r.items() if a not in ("id", "wishes")}, "at": time.time(), "parent": o["rid"], "how": "hand", "what": "自己动手改", "calls": 0,
               "previews": n, "seconds": round(time.time() - t0), "report": {}, "hands": steps[-60:]}
        (nd / "run.json").write_text(json.dumps(run, ensure_ascii=False), "utf-8")
        desk._stamp(store, pid, nd.name, r.get("brief"), o["rid"])
    except Exception:
        shutil.rmtree(nd, ignore_errors=True)
        raise
    edit.note(store, eid, back=m["now"])
    return desk._tell(store, pid, cid, nd.name, f"你改的放回来了，一共 {len(steps)} 处。接着说要改什么，就在这一版上改。")


def _pictures(rd: Path, ext: str, blob: bytes) -> int:
    if ext not in ("png", "jpg", "jpeg", "webp"):
        return same._previews(rd, ext, blob)
    import io

    from PIL import Image
    im = Image.open(io.BytesIO(blob)).convert("RGB")
    im.thumbnail((1500, 1900))
    im.save(rd / "p01.jpg", "JPEG", quality=85)
    return 1


def change(store: Path, pid: str, cid: str, rid: str, r: dict, text: str, log, kept, render, files, tools) -> dict:
    """What he says about a version he changed by hand. tools: changes the file itself, or gives None (decks only)."""
    from . import desk
    c = desk._chat(store, pid, cid)[1] if cid else {"messages": []}
    was = desk._open_ask(c, rid) or {}
    if was.get("anew") and text.strip() in ANEW:
        base = r
        while base.get("how") == "hand":
            rid = base["parent"]
            base = desk._run(store, pid, rid)[1]
        return desk.change(store, pid, cid, rid, was["wish"], log, kept, render, files)
    if was.get("anew") and text.strip() in MYSELF:
        return desk._say(store, pid, cid, role="desk", kind="text", text="好。点上面这一版的「自己动手改」，在里面也可以说一句让 AI 改，你改过的都在。", kept=list(kept))
    if r["kind"] == "deck" and (done := tools()):
        return done
    zh = (r.get("lang") or "zh") == "zh"
    q = ("这一版是你自己改过的。这个要求要重新写一份，你改过的地方就没有了。要重新写吗？" if zh
         else "You changed this version by hand. This wish means writing the file anew, and your changes would be gone. Write it anew?")
    return desk._say(store, pid, cid, role="desk", kind="text", text=q, choices=[ANEW[not zh], MYSELF[not zh]], kept=list(kept), asked={"run": rid, "wish": text, "question": q, "anew": True})
