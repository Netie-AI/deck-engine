"""One file in, one catalog record out (docs/LANES.md).

add:     read -> OCR tiers -> mask -> classify -> uploader profile, project, task -> text file, record, log.
confirm: a person's correction, recorded as a new line, and learned (classify.learn) so the same kind
         of file is not asked about again.
forget:  delete every record an uploader gave, with its text, cache and log lines.
watch:   poll a drop folder; a file in a sub-folder named after an uploader id is that uploader's.

The original file is never copied into the store: a record keeps its path only (null for an HTTP
upload, which is read in memory and dropped).
"""
from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path

from . import classify, mask, ocr, org, store, to_text

SECRET = re.compile(r"绝密|机密|秘密|confidential|strictly\s+private|secret", re.I)
MAX_BYTES = 60 * 1024 * 1024


class IntakeError(ValueError):
    pass


def _sha(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def read(name: str, blob: bytes, path: Path | None = None) -> dict:
    """The masked conversion of a file: from the cache when this exact file was read before."""
    sha = _sha(blob)
    cached = store.read_json(store.cache_path(sha), None)
    if cached:
        cached["cached"] = True
        return cached
    conv = to_text.convert(name, blob, path)
    res = ocr.run(conv["images"])
    merged = mask.norm(ocr.merge(conv["markdown"], conv["kind"], res) if res["pages"] else conv["markdown"])
    conv["sheets"] = [mask.norm(x) for x in conv["sheets"]]
    found = mask.scan(merged + "\n" + "\n".join(conv["sheets"]))
    masked, counts = mask.apply(merged, found)
    unchecked = ocr.flags(res["pages"], lambda t: mask.apply(mask.norm(t), found)[0])
    tiers = sorted(set(res["tiers"]) | ({3} if unchecked else set()))
    out = {
        "sha256": sha, "kind": conv["kind"], "markdown": masked, "pages": conv["pages"],
        "sheets": [mask.apply(s, found)[0] for s in conv["sheets"]],
        "headings": to_text.headings(masked), "masked": counts,
        "ocr": {"tier": max(tiers), "tiers": tiers, "pages": len(res["pages"]),
                "low_conf_pages": res["low_conf_pages"], "unread_pages": res["unread_pages"],
                "unchecked": unchecked, "notes": res["notes"]},
        "notes": conv["notes"] + res["notes"], "cached": False,
    }
    store.write_json(store.cache_path(sha), out)
    return out


def _record(rid: str, name: str, path: Path | None, conv: dict, uploader: str | None, project: str | None,
            cls: dict, prof: dict) -> dict:
    task, tscore = org.match_task(cls["artifact"], prof, name, conv["markdown"])
    secrecy = "confidential" if SECRET.search(name + "\n" + conv["markdown"][:5000]) else "internal"
    fname = mask.mask(Path(name).name)[0]
    return {
        "id": rid, "file": fname, "received": store.now(), "uploader": uploader,
        "region": prof.get("region"), "dept": prof.get("dept"), "team": prof.get("team"), "role": prof.get("role"),
        "doc_type": cls["doc_type"], "artifact": cls["artifact"], "confidence": cls["confidence"],
        "project": project, "task": task, "text": store.text_rel(rid),
        "ocr": {k: conv["ocr"][k] for k in ("tier", "pages", "low_conf_pages", "tiers", "unread_pages", "unchecked")},
        "masked": conv["masked"], "secrecy": secrecy, "status": cls["status"], "ask": cls["ask"],
        # beyond the LANES.md shape (readers ignore unknown keys)
        "path": str(path.resolve()) if path else None, "sha256": conv["sha256"], "kind": conv["kind"],
        "method": cls["method"], "why": cls.get("why") or [], "task_score": tscore,
        "notes": list(dict.fromkeys((conv.get("notes") or []) + (cls.get("notes") or []))),
    }


def add(path: Path | str | None = None, *, name: str | None = None, blob: bytes | None = None,
        uploader: str | None = None, project: str | None = None) -> dict:
    """File one file. Returns the record plus "duplicate": True when this exact file is already filed."""
    p = Path(path) if path else None
    if blob is None:
        if p is None or not p.is_file():
            raise IntakeError(f"{path}: no such file")
        blob = p.read_bytes()
    name = name or (p.name if p else "upload")
    if len(blob) > MAX_BYTES:
        raise IntakeError(f"{name}: {len(blob) / 1e6:.0f} MB; the limit is {MAX_BYTES // 1_000_000} MB")
    sha = _sha(blob)
    rid = sha[:16]
    old = store.catalog().get(rid)
    if old and (project is None or project == old.get("project")):
        store.log("duplicate", uploader, rid=rid, file=old.get("file"),
                  labels={"artifact": old.get("artifact"), "status": old.get("status")})
        return {**old, "duplicate": True}
    conv = read(name, blob, p)
    o = org.load_org()
    prof = org.profile(uploader, o)
    project = project or (old or {}).get("project") or org.find_project(name, conv["markdown"], o)
    cls = classify.decide(name, conv, project)
    rec = _record(rid, name, p, conv, uploader, project, cls, prof)
    if old and old.get("status") == "confirmed":        # a new project for a confirmed file keeps its type
        rec.update({k: old[k] for k in ("doc_type", "artifact", "confidence", "status", "ask", "method")})
        rec["uploader"] = old.get("uploader")
    tp = store.text_path(rid)
    tp.parent.mkdir(parents=True, exist_ok=True)
    tp.write_text(conv["markdown"], encoding="utf-8")
    store.put(rec)
    store.log("add", uploader, rid=rid, file=rec["file"],
              labels={k: rec[k] for k in ("doc_type", "artifact", "project", "task", "status", "dept", "team", "role")},
              confidence=rec["confidence"], method=rec["method"], ocr_tier=rec["ocr"]["tier"], masked=rec["masked"])
    return rec


def text_of(rid: str) -> str:
    try:
        return store.text_path(rid).read_text(encoding="utf-8")
    except OSError:
        return ""


def confirm(rid: str, *, artifact: str | None = None, doc_type: str | None = None, project: str | None = None,
            who: str | None = None, numbers_ok: bool = False, task: str | None = None) -> dict:
    """Record a person's answer as a new line and learn the cue. Raises KeyError for an unknown id and
    IntakeError for an unknown type or artifact."""
    rec = store.catalog().get(rid)
    if rec is None:
        raise KeyError(rid)
    if doc_type and not classify.by_key(doc_type):
        raise IntakeError(f"unknown doc type '{doc_type}': one of {', '.join(classify.type_keys())}")
    if artifact:
        art = classify.artifact_of(artifact)
        if not art:
            raise IntakeError(f"unknown artifact '{artifact}': one of {', '.join(classify.artifact_keys())}")
        artifact = art
    if doc_type and not artifact:
        artifact = classify.by_key(doc_type)["artifact"]
    if artifact and not doc_type:
        doc_type = rec["doc_type"] if rec.get("artifact") == artifact else classify.type_for_artifact(artifact)
    before = {k: rec.get(k) for k in ("doc_type", "artifact", "project", "task", "status")}
    new = dict(rec)
    new.pop("duplicate", None)
    if artifact:
        new.update(doc_type=doc_type, artifact=artifact, confidence=1.0, method="person")
    if project is not None:
        new["project"] = project or None
    text = text_of(rid)
    prof = org.profile(rec.get("uploader"))
    if task:
        new["task"], new["task_score"] = task, 1.0
    elif artifact:
        new["task"], new["task_score"] = org.match_task(new["artifact"], prof, rec.get("file") or "", text)
    if numbers_ok:
        new["ocr"] = {**(rec.get("ocr") or {}), "unchecked": [], "numbers_checked_by": who}
    new.update(status="confirmed", ask=None, confirmed_by=who, confirmed=store.now(),
               notes=[n for n in rec.get("notes") or [] if not n.startswith(("model ", "model:"))])
    learned = []
    if artifact and (rec.get("status") == "ask" or before["doc_type"] != doc_type):
        learned = classify.learn(rec, new["doc_type"], new["artifact"], new.get("project"), who,
                                 to_text.headings(text))
    store.put(new)
    store.log("confirm", who, rid=rid, file=rec.get("file"),
              labels={k: new.get(k) for k in ("doc_type", "artifact", "project", "task", "status")},
              before=before, learned=[{"cue": r["cue"], "pattern": r["pattern"]} for r in learned],
              numbers_ok=bool(numbers_ok))
    return {**new, "learned": learned}


def mine(uploader: str) -> list[dict]:
    return [r for r in store.catalog().values() if r.get("uploader") == uploader]


def forget(uploader: str) -> int:
    ids = {r["id"] for r in mine(uploader)}
    n = store.drop(ids, uploader)
    store.log("forget", uploader, labels={}, count=n)
    return n


def _files(folder: Path):
    for f in sorted(folder.rglob("*")):
        if f.is_file() and not f.name.startswith((".", "~$")) and not f.name.endswith((".tmp", ".part", ".crdownload")):
            yield f


def watch(folder: Path | str, *, uploader: str | None = None, interval: float = 5.0, once: bool = False,
          settle: float = 2.0, on_record=None) -> list[dict]:
    """Poll a drop folder. A file is taken when it has not changed for `settle` seconds. A file in a
    sub-folder whose name is a known uploader id belongs to that uploader (else to `uploader`)."""
    folder = Path(folder)
    if not folder.is_dir():
        raise IntakeError(f"{folder}: not a folder")
    seen: dict[Path, tuple] = {}
    done: list[dict] = []
    while True:
        ups = org.load_org().get("uploaders") or {}
        for f in _files(folder):
            st = f.stat()
            key = (st.st_size, st.st_mtime)
            if seen.get(f) == key or (not once and time.time() - st.st_mtime < settle):
                continue
            seen[f] = key
            rel = f.relative_to(folder).parts
            who = rel[0] if len(rel) > 1 and rel[0] in ups else uploader
            try:
                rec = add(f, uploader=who)
            except (IntakeError, to_text.IntakeReadError) as e:
                rec = {"file": f.name, "error": str(e)}
            done.append(rec)
            if on_record:
                on_record(rec)
        if once:
            return done
        time.sleep(interval)
