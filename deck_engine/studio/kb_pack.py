"""KB packs: the knowledge base shared with every user as a de-identified, signed, versioned pack.

The owner's KB (kb_extract output, originals and real names) never leaves the owner's machine. What goes to the
company server, and from there to every colleague's Deck Studio, is a pack built from it:

    build    pick shareable pages, strip everything that can name a person, a customer or a file, run the leak
             gate, write content-addressed objects, a signed manifest, a full zip and a delta zip
    publish  copy a release into the server folder and move latest.json to it (rollback = point it back)
    update   (client) read latest.json, fetch only the objects it does not have (or the delta zip), check every
             sha256 and the manifest signature, unpack into <store>/kb/shared, switch atomically, keep the last one
    import   (client) the same from a zip on disk (USB, download, mail): NetieDeck.exe finds kb-pack-*.zip itself

What a shared page keeps: the blank picture (no words), the editable blank slide (text emptied, slot shapes
named S3 header ...), the slot specs (role, box, char budget, size, colour), counts, archetype and the library's
function label. What it never keeps: page pictures, any text (masked or not), source paths and file names,
item ids that are file hashes, notes, comments, alt text, document properties, hyperlinks, embedded files,
pictures that are photos or screenshots (they can show people, sites and screens), logos.

Leak gate: every string in every shared spec and every text node, name, description and property in every shared
deck is checked against the deny list (terms from the owner's file names and folders, the masking terms file,
emails, phone numbers, staff ids). A page with a hit is dropped and listed in the build report; the build fails
when the gate itself cannot run. Nothing is shared on a warning.

    python -m deck_engine.studio.kb_pack build --kb ~/.deck-studio/kb --out D:\\kb-releases [--deny terms.txt] [--key pack.key]
    python -m deck_engine.studio.kb_pack publish --release D:\\kb-releases\\2026.12.15-1 --site \\\\server\\kb
    python -m deck_engine.studio.kb_pack update  [--url http://192.168.x.x/kb]   (client; also DECK_STUDIO_KB_PACK_URL)
    python -m deck_engine.studio.kb_pack import  kb-pack-2026.12.15-1-full.zip
    python -m deck_engine.studio.kb_pack status | rollback
    python -m deck_engine.studio.kb_pack verify-site --site /srv/netie/kb      (server health; exit 1 when broken)
    python -m deck_engine.studio.kb_pack prune --site /srv/netie/kb --keep 5
    python -m deck_engine.studio.kb_pack publish-app --exe NetieDeck.exe --site /srv/netie/kb --key pack.key --version 2026.12.15.0930
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

FORMAT = 1
SPEC_KEYS = ("size", "kind", "archetype", "style", "counts", "score", "layout_fp")
SLOT_KEYS = ("id", "role", "box", "chars", "lines", "size_pt", "color", "bold", "rows", "cols", "instruction")
LABEL_KEYS = ("function", "chart_types", "diagram")
SHAREABLE_PICS = {"icon", "art"}
PII = [re.compile(p) for p in (r"[\w.+-]+@[\w-]+\.[\w.]+",                          # emails
                                r"\+(?:65|60|86)[ -]?\d{3,4}[ -]?\d{4}(?!\d)",          # phones with a country code
                                r"(?<![\w-])(?:1[3-9]\d[ -]\d{4}[ -]\d{4}|[689]\d{3}[ -]\d{4})(?![\w-])",  # CN mobile, SG
                                r"(?<![A-Za-z0-9])[a-zA-Z]{1,2}\d{8}(?!\d)",             # staff ids: y00648172, w00123456
                                r"(?<![\w])wx\d{6,}",                                   # outsourced ids
                                r"[A-Za-z]:\\Users\\[^\\\s\"]+",                       # Windows user folders in paths
                                r"工号\s*[:：]?\s*\d{6,}")]


def _hub():
    """The signer without importing the engine (hub.py pulls in the renderer; server checks run without it)."""
    from types import SimpleNamespace
    from .signing import signer
    return SimpleNamespace(SIGNER=signer())


# ---------------------------------------------------------------- deny list
SENSITIVE = {"转正", "答辩", "试用期", "绩效", "考核", "考评", "薪酬", "薪资", "工资", "奖金", "职级", "晋升", "述职", "离职",
             "机密", "绝密", "秘密", "内部公开", "严禁外传", "客户名单", "合同金额", "报价", "probation", "salary", "payroll",
             "bonus", "appraisal", "performance review", "confidential", "internal use only", "do not distribute"}


# words that name nothing: file names are full of them ("Annual Planning Guide"), and as deny terms they would drop
# every page that says "network". A term the owner still wants out goes in --deny; one wrongly caught, in --allow.
COMMON_EN = set("""a about above after all also an and any api app apps architecture architechture are as at automate automation
backup basic basics be best board book by can capabilities case chapter chart charts city class cloud cluster code codes cold
compendium content course daily data day deep demand demo deployment design details development device digital docker document
down draft edition emails example examples exam exams final for forecasting form from full future general getting good growing
guide hardware how improved in implementation inference info infrastructure instruction introduction is it its kit knowledge lab
large latest learning lesson library list main management manual material materials meeting method methods migration model models
monthly more network networ neural new next note notes of on online open operations operator or our out overview part people per
performance plan planning platform plus ppt presentation process product products project projects quarter quarterly quick
reading reference report reports review roadmap sample security server service services session share skills slide slides
software solution solutions start strategy study summary system systems team tech technical test the this to tool tools training
trend update updated use user users using v1 v2 v3 version vs week weekly what with work workflow workshop year yearly your
dense sparse level levels source sources blue red green white black grey gray dark light small medium big style styles theme color colour
font layout title content section page cover agenda end thanks question questions""".split()) | {"浅色", "深色", "蓝色", "红色", "主题", "版式", "标题", "内容"}


def deny_terms(kb: Path, extra: Path | None = None, allow: Path | None = None) -> set[str]:
    """Words that must never appear in a pack: every name the owner's files and folders carry (people, customers,
    projects: 转正答辩 余建宏, DBS, 鲲鹏950 ...), plus the masking terms file. Generic words are kept out of the list
    so the gate does not drop everything."""
    common = {"Program", "Files", "claude", "worktrees", "engine", "Engine", "Deck", "deck-engine", "assets", "Library",
              "function", "charts", "tables", "diagrams", "infographics", "text", "picture", "covers", "agendas", "dividers",
              "closings", "reference", "made", "uploaded", "zip", "private", "pptx", "pdf", "docx", "xlsx", "zip", "final", "new", "copy", "v1", "v2", "v3", "template", "模板", "汇报",
              "报告", "总结", "项目", "示例", "test", "deck", "page", "pages", "slides", "assets", "users", "oojia", "desktop",
              "downloads", "documents", "工作", "数据", "分析", "方案", "介绍", "评审", "培训", "资料", "文件", "版本"}
    terms: set[str] = set()
    inv = kb / "inventory.csv"
    if inv.exists():
        with inv.open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                for part in re.split(r"[\\/!]", r.get("path") or ""):
                    stem = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", part)
                    for w in re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z][A-Za-z0-9&]{2,}", stem):
                        if w.lower() not in common and not re.fullmatch(r"[A-Za-z]:?", w):
                            terms.add(w)
    forced = set()
    if extra and extra.exists():          # the owner's own list is taken as it is
        forced = {t.strip() for t in extra.read_text("utf-8").splitlines() if t.strip() and not t.startswith("#")}
    def keep(t: str) -> bool:
        if not t.isascii():
            return len(t) >= 2 and t not in COMMON_EN
        return t.lower() not in COMMON_EN and t not in COMMON_EN and (len(t) >= 4 or (t.isupper() and len(t) >= 3))
    out = {t for t in terms if keep(t)} | SENSITIVE | forced
    if allow and allow.exists():
        out -= {t.strip() for t in allow.read_text("utf-8").splitlines() if t.strip()}
    return out


def leaks(text: str, deny: set[str], deny_rx: re.Pattern | None) -> list[str]:
    if not text:
        return []
    out = [m.group(0) for rx in PII for m in rx.finditer(text)]
    if deny_rx is not None:
        out += [m.group(0) for m in deny_rx.finditer(text)]
    return out


def _deny_rx(deny: set[str]) -> re.Pattern | None:
    if not deny:
        return None
    # Latin terms match whole words only ("DBS" not inside "DBSCAN"); Chinese has no spaces, so substrings
    parts = [rf"(?<![A-Za-z0-9]){re.escape(t)}(?![A-Za-z0-9])" if t.isascii() else re.escape(t)
             for t in sorted(deny, key=len, reverse=True)]
    return re.compile("|".join(parts), re.I)


# ---------------------------------------------------------------- deck scrub
def scrub_deck(src: Path, keep_slides: list[int], dest: Path, assets: dict[str, dict], deny_rx, report: dict) -> list[int]:
    """Copy of an editable blank deck with only keep_slides (1-based), every identifying trace removed. Returns the
    slides kept (a slide whose XML still holds a denied term or PII is dropped too)."""
    from pptx import Presentation
    from .kb_extract import NS, R, sha
    prs = Presentation(str(src))
    cp = prs.core_properties
    for k in ("author", "title", "subject", "keywords", "comments", "category", "last_modified_by", "identifier",
              "content_status", "language", "version"):
        try:
            setattr(cp, k, "")
        except (ValueError, TypeError):
            pass
    for k in ("created", "modified", "last_printed"):      # fixed dates: same input, same bytes, so deltas stay small
        setattr(cp, k, dt.datetime(2000, 1, 1))
    sld = prs.slides._sldIdLst
    for idx, el in reversed(list(enumerate(list(sld), 1))):
        if idx not in keep_slides:
            prs.part.drop_rel(el.get(f"{{{R}}}id"))
            sld.remove(el)
    grey = _grey_png()
    report["master_runs_cleared"] = report.get("master_runs_cleared", 0) + _clear_holders(prs, deny_rx)
    kept, gone = [], []
    for pos, slide in zip(sorted(keep_slides), list(prs.slides)):
        # notes and comments go entirely
        for rel in list(slide.part.rels.values()):
            if rel.reltype.endswith(("/notesSlide", "/comments", "/oleObject", "/package", "/hyperlink")):
                slide.part.drop_rel(rel.rId)
        tree = slide.shapes._spTree
        for el in tree.iter():
            tag = el.tag.split("}")[-1]
            if tag == "cNvPr":
                nm = el.get("name", "")
                if not re.match(r"^S\d+ \w+$", nm):
                    el.set("name", "shape")
                for a in ("descr", "title"):
                    if a in el.attrib:
                        del el.attrib[a]
            if tag in ("hlinkClick", "hlinkHover"):
                el.getparent().remove(el)
        for blip in tree.iterfind(".//a:blip", NS):
            rid = blip.get(f"{{{R}}}embed")
            try:
                part = slide.part.related_part(rid)
            except KeyError:
                continue
            kind = (assets.get(sha(part.blob)[:16]) or {}).get("kind", "photo")
            if kind not in SHAREABLE_PICS:      # a plain placeholder in the same place; the user drops a picture in
                part._blob = grey.get("jpeg" if "jp" in part.content_type else "png")
                report["pictures_replaced"] = report.get("pictures_replaced", 0) + 1
        hits = leaks(" | ".join(_readable(slide.part)), set(), deny_rx)
        if hits:
            report.setdefault("dropped_slides", []).append({"slide": pos, "hits": sorted({h.lower() for h in hits})[:5]})
            gone.append(slide)
            continue
        kept.append(pos)
    for slide in gone:                 # out of the file, not only out of the list: its parts must not ship
        for el in list(sld):
            if prs.part.related_part(el.get(f"{{{R}}}id")) is slide.part:
                prs.part.drop_rel(el.get(f"{{{R}}}id"))
                sld.remove(el)
    if not kept:
        return []
    dest.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(dest))
    _strip_parts(dest)
    left = audit_file(dest, deny_rx)
    if left:
        report["decks_held_by_final_audit"] = report.get("decks_held_by_final_audit", 0) + 1
        report.setdefault("dropped_slides", []).append({"slide": 0, "hits": sorted({h.lower() for h in left})[:5]})
        dest.unlink()
        return []
    return kept


TEXT_TAGS = ("}t", "}v", "}name", "}f")      # DrawingML runs, chart values and names, SmartArt text


def _readable(part, depth: int = 0, seen=None) -> list[str]:
    """Everything a person could read from a slide: its text runs, shape names and descriptions, and the same from
    the parts it pulls in (charts with their cached values and embedded workbooks, SmartArt data, diagrams)."""
    from lxml import etree
    seen = seen if seen is not None else set()
    if id(part) in seen or depth > 2:
        return []
    seen.add(id(part))
    out = []
    ct = getattr(part, "content_type", "")
    blob = part.blob
    if ct.endswith("+xml") or ct.endswith("/xml"):
        try:
            root = etree.fromstring(blob)
        except etree.XMLSyntaxError:
            root = None
        if root is not None:
            for el in root.iter():
                tag = el.tag if isinstance(el.tag, str) else ""
                if tag.endswith(TEXT_TAGS) and el.text and el.text.strip():
                    out.append(el.text.strip())
                if tag.endswith("}cNvPr"):
                    out += [el.get(a, "") for a in ("name", "descr", "title") if el.get(a)]
    elif ct.endswith("spreadsheetml.sheet") or blob[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                for n in z.namelist():
                    if n.endswith(".xml") and ("sharedStrings" in n or "/sheets/" in n or "docProps" in n):
                        out += [t for t in re.findall(r">([^<>]+)<", z.read(n).decode("utf-8", "ignore")) if t.strip()]
        except zipfile.BadZipFile:
            pass
    if depth == 0 or "chart" in ct or "diagram" in ct.lower():
        for rel in part.rels.values():
            if not rel.is_external and not rel.reltype.endswith(("/slideLayout", "/image", "/notesSlide")):
                out += _readable(rel.target_part, depth + 1, seen)
    return out


def _clear_holders(prs, deny_rx) -> int:
    """Masters and layouts sit under every slide (footers like 汇报人 or a project name): their runs that hit the
    gate are emptied, not dropped, so the layout still works."""
    from .kb_extract import NS
    n = 0
    for h in list(prs.slide_masters) + [l for m in prs.slide_masters for l in m.slide_layouts]:
        for t in h.shapes._spTree.iterfind(".//a:t", NS):
            if t.text and leaks(t.text, set(), deny_rx):
                t.text = ""
                n += 1
    return n


def _strip_parts(path: Path):
    """Remove what python-pptx keeps but does not show: custom properties, comment authors, thumbnails."""
    tmp = path.with_suffix(".tmp")
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for it in zin.infolist():
            n = it.filename
            if n in ("docProps/custom.xml", "docProps/thumbnail.jpeg", "ppt/commentAuthors.xml") or n.startswith(("customXml/", "ppt/comments/")):
                continue
            data = zin.read(n)
            if n.endswith(".xml") and n.startswith("ppt/"):
                # every shape in every part (slides, layouts, masters, charts): no alt text, no titles, no names
                # but slot names. Alt text carries file paths with user ids (C:\Users\<id>\...).
                data = re.sub(rb'\s(?:descr|title)="[^"]*"', b"", data)
                data = re.sub(rb'(<p:cNvPr\b[^>]*?\sname=")(?!S\d+ \w+")[^"]*"', rb'\1shape"', data)
            if n.endswith(".xml") and n.startswith("ppt/"):
                data = re.sub(rb'(<a:(?:theme|clrScheme|fontScheme|fmtScheme)\b[^>]*?\sname=")[^"]*"', rb'\1Theme"', data)
                data = re.sub(rb'(<p:cSld\b[^>]*?\sname=")[^"]*"', rb'\1Layout"', data)
            if n.startswith(("ppt/notesMasters/", "ppt/handoutMasters/")) and n.endswith(".xml"):
                data = re.sub(rb"<a:t>[^<]*</a:t>", b"<a:t></a:t>", data)
            if n == "docProps/app.xml":
                data = re.sub(rb"<(Company|Manager|HyperlinkBase)>[^<]*</\1>", rb"<\1></\1>", data)
                data = re.sub(rb"<TitlesOfParts>.*?</TitlesOfParts>", b"", data, flags=re.S)
            zi = zipfile.ZipInfo(n, date_time=(1980, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(zi, data)
    tmp.replace(path)


def audit_file(path: Path, deny_rx) -> list[str]:
    """Last look at the finished file, every part: text runs, chart values and names, attributes, embedded
    workbooks. Anything left is a reason to keep the whole deck back (fail closed)."""
    hits = []
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            data = z.read(n)
            if n.endswith((".xlsx", ".xlsm")):
                try:
                    with zipfile.ZipFile(io.BytesIO(data)) as e:
                        data = b" ".join(e.read(k) for k in e.namelist() if k.endswith(".xml") and "styles" not in k)
                except zipfile.BadZipFile:
                    continue
            elif not n.endswith((".xml", ".rels")):
                continue
            t = data.decode("utf-8", "ignore")
            words = re.findall(r"<(?:a:t|t|c:v|vt:lpstr|dc:\w+|cp:\w+)(?:\s[^>]*)?>([^<]+)<", t)
            words += re.findall(r'\s(?:descr|title|name|Target)="([^"]*)"', t)
            words = [w for w in words if not re.fullmatch(r"[-\d.,%\s]+|S\d+ \w+|shape|[\w./-]+\.(?:xml|png|jpe?g|emf|wmf|xlsx|bin)", w)]
            hits += leaks(" | ".join(words), set(), deny_rx)
    return hits


def _grey_png() -> dict:
    from PIL import Image
    out = {}
    for fmt, key in (("PNG", "png"), ("JPEG", "jpeg")):
        b = io.BytesIO()
        Image.new("RGB", (64, 64), (217, 217, 217)).save(b, fmt)
        out[key] = b.getvalue()
    return out


# ---------------------------------------------------------------- build
def _oid(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _put(objects: Path, data: bytes, ext: str) -> str:
    h = _oid(data)
    p = objects / h[:2] / f"{h}{ext}"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return f"{h}{ext}"


def _version(out: Path) -> str:
    day = dt.date.today().strftime("%Y.%m.%d")
    n = 1 + sum(1 for p in out.glob(f"{day}-*") if p.is_dir())
    return f"{day}-{n}"


def _clean_templates(path: Path, deny: set[str], drx, log=print) -> bytes | None:
    """templates.sqlite with leaking polished rows dropped. None when the file is unusable."""
    if not path.is_file():
        return None
    tmp = Path(tempfile.mkdtemp(prefix="kbpack-tpl-")) / "templates.sqlite"
    tmp.write_bytes(path.read_bytes())
    try:
        import sqlite3
        d = sqlite3.connect(tmp)
        try:
            rows = d.execute("SELECT ref, slide FROM polished").fetchall()
        except sqlite3.OperationalError:
            d.close()
            return tmp.read_bytes()
        for ref, slide in rows:
            if leaks(slide or "", deny, drx):
                d.execute("DELETE FROM polished WHERE ref = ?", (ref,))
                log(f"templates: dropped {ref} (leak gate)")
        d.commit()
        d.close()
        return tmp.read_bytes()
    except Exception as e:          # noqa: BLE001
        log(f"templates not packed: {type(e).__name__}: {e}")
        return None


def build(kb: Path, out: Path, deny_file: Path | None = None, key_file: Path | None = None, allow_photos: bool = False,
          allow_file: Path | None = None,
          sets: tuple[str, ...] = ("library", "uploads", "reference-dense", "reference-light"), log=print,
          budget: float = 0, templates: Path | None = None) -> dict:
    import time
    t0 = time.time()
    out.mkdir(parents=True, exist_ok=True)
    objects = out / "objects"                     # shared by every release: a delta is the objects a release adds
    objects.mkdir(exist_ok=True)
    version = _version(out)
    rel = out / version
    rel.mkdir()
    deny = deny_terms(kb, deny_file, allow_file)
    drx = _deny_rx(deny)
    if drx is None and not deny_file:
        log("deny list is empty: no inventory.csv and no --deny file; the gate still checks emails, phones and ids")
    hub = _hub()
    if key_file and hub.SIGNER and not key_file.exists():     # make the key first: it also salts the page ids
        key_file.parent.mkdir(parents=True, exist_ok=True)
        key_file.write_bytes(hub.SIGNER.new_key())
    # page ids are a keyed hash of the page's place in the owner's KB: stable across releases, and nobody without
    # the key can tell which file a page came from
    salt = hashlib.sha256(b"kb-pack-ids" + (key_file.read_bytes() if key_file and key_file.exists() else b"")).digest()
    assets = {}
    af = kb / "_assets" / "assets.jsonl"
    if af.exists():
        for line in af.read_text("utf-8").splitlines():
            try:
                a = json.loads(line)
                assets[a["id"]] = a
            except ValueError:
                pass
    report: dict = {"version": version, "pages_seen": 0, "pages_shared": 0, "dropped": {}, "deny_terms": len(deny)}

    def drop(why):
        report["dropped"][why] = report["dropped"].get(why, 0) + 1
    pages, by_deck, term_hits = [], {}, {}
    for f in sorted(kb.glob("*/*/p*.json")):
        if f.name.endswith(".text.json") or f.parent.parent.name not in sets:
            continue
        report["pages_seen"] += 1
        try:
            s = json.loads(f.read_text("utf-8"))
        except ValueError:
            drop("unreadable spec")
            continue
        blank = f.with_name(f.stem + ".blank.jpg")
        if not blank.exists():
            drop("no blank picture")
            continue
        pics = [a for a in s.get("assets") or [] if not a.get("logo")]
        kinds = {(assets.get(a["asset"]) or {}).get("kind", "photo") for a in pics}
        if not allow_photos and kinds - SHAREABLE_PICS:
            drop("photo or screenshot on the page")
            continue
        if (s.get("residue") or {}).get("picture_area", 0) > 0.25:
            drop("words inside pictures")
            continue
        pid = hashlib.sha256(salt + f"{f.parent.parent.name}/{f.parent.name}/{f.stem}".encode()).hexdigest()[:12]
        clean = {k: s[k] for k in SPEC_KEYS if k in s}
        clean["slots"] = [{k: v for k, v in sl.items() if k in SLOT_KEYS} | ({"chart": {k: sl["chart"].get(k) for k in ("kind", "series", "points")}}
                                                                               if sl.get("chart") else {}) for sl in s.get("slots") or []]
        clean["labels"] = {k: v for k, v in (s.get("labels") or {}).items() if k in LABEL_KEYS and v}
        clean["id"] = pid
        # the words a source could have put in: archetype and labels (numbers, hashes and the engine's own
        # slot instructions are not text from a file)
        scan = " | ".join([str(clean.get("archetype", ""))] + [str(v) for v in clean["labels"].values()])
        hits = leaks(scan, deny, drx)
        if hits:
            for h in hits:
                term_hits[h.lower()] = term_hits.get(h.lower(), 0) + 1
            drop("denied term in the spec")
            continue
        ed = s.get("editable") or {}
        pages.append({"pid": pid, "spec": clean, "blank": blank, "deck": ed.get("deck"), "slide": ed.get("slide"),
                      "set": f.parent.parent.name})
        if ed.get("deck"):
            by_deck.setdefault(ed["deck"], []).append(pages[-1])
    log(f"{len(pages)} of {report['pages_seen']} pages pass the page rules; scrubbing {len(by_deck)} decks")
    # editable decks: one scrubbed copy per source chunk, only the shared slides
    tmp = Path(tempfile.mkdtemp(prefix="kbpack-"))
    deck_report: dict = {}
    cache = out / ".scrub-cache"            # per deck, keyed by deck, slides, gate and file stamp: runs resume
    cache.mkdir(exist_ok=True)
    gate_id = hashlib.sha256("\n".join(sorted(deny)).encode() + salt).hexdigest()[:16]
    for i, (deck, ps) in enumerate(sorted(by_deck.items()), 1):
        src = kb / deck
        if not src.exists():
            for p in ps:
                p["deck"] = None
            continue
        want = sorted(p["slide"] for p in ps)
        ck = cache / (hashlib.sha256(f"{deck}|{want}|{gate_id}|{src.stat().st_size}|{src.stat().st_mtime_ns}".encode()).hexdigest()[:24] + ".json")
        if ck.exists():                # done in an earlier (time-boxed) run
            c = json.loads(ck.read_text("utf-8"))
            kept, oid = c["kept"], c["oid"]
            for k, v in c.get("report", {}).items():
                deck_report[k] = deck_report.get(k, 0) + v if isinstance(v, int) else deck_report.get(k, []) + v
        else:
            if budget and time.time() - t0 > budget:
                shutil.rmtree(tmp, ignore_errors=True)
                shutil.rmtree(rel, ignore_errors=True)
                done = sum(1 for _ in cache.glob("*.json"))
                log(f"time budget reached: {done} decks scrubbed so far; run build again to go on")
                return {"incomplete": True, "decks_done": i - 1, "decks": len(by_deck)}
            dest = tmp / f"d{i}.pptx"
            one: dict = {}
            try:
                kept = scrub_deck(src, want, dest, assets, drx, one)
            except Exception as e:     # noqa: BLE001  (a deck that cannot be scrubbed is not shared)
                log(f"  deck {i} not shareable: {type(e).__name__}")
                kept = []
            oid = _put(objects, dest.read_bytes(), ".pptx") if kept else None
            ck.write_text(json.dumps({"kept": kept, "oid": oid, "report": one}), "utf-8")
            for k, v in one.items():
                deck_report[k] = deck_report.get(k, 0) + v if isinstance(v, int) else deck_report.get(k, []) + v
        order = {s: n for n, s in enumerate(kept, 1)}
        for p in ps:
            if p["slide"] in order:
                p["deck_obj"], p["deck_slide"] = oid, order[p["slide"]]
            else:
                p["deck_obj"] = None
                p["drop_editable"] = True
        if i % 20 == 0:
            log(f"  {i}/{len(by_deck)} decks")
    shutil.rmtree(tmp, ignore_errors=True)
    entries = []
    for p in pages:
        if p.get("drop_editable") and p["deck"]:
            drop("denied term in the slide")
            continue
        blank_obj = _put(objects, p["blank"].read_bytes(), ".jpg")
        spec = dict(p["spec"], editable={"deck": p.get("deck_obj"), "slide": p.get("deck_slide")} if p.get("deck_obj") else None)
        spec_obj = _put(objects, json.dumps(spec, ensure_ascii=False, sort_keys=True).encode("utf-8"), ".json")
        entries.append({"id": p["pid"], "set": "shared", "spec": spec_obj, "blank": blank_obj, "deck": p.get("deck_obj")})
    report["pages_shared"] = len(entries)
    for d in deck_report.get("dropped_slides", []):
        for h in d["hits"] if isinstance(d["hits"], list) else []:
            term_hits[h] = term_hits.get(h, 0) + 1
    report.update({k: v for k, v in deck_report.items() if k != "dropped_slides"},
                  slides_dropped_by_gate=len(deck_report.get("dropped_slides", [])),
                  # stays on the owner's machine: which terms cost pages, to tune kb-deny.txt / kb-allow.txt
                  gate_hits=dict(sorted(term_hits.items(), key=lambda kv: -kv[1])[:30]))
    tpl_src = templates or (kb / "templates.sqlite")
    tpl_oid = None
    if Path(tpl_src).is_file():
        data = _clean_templates(Path(tpl_src), deny, drx, log)
        if data:
            tpl_oid = _put(objects, data, ".sqlite")
    objs = sorted({o for e in entries for o in (e["spec"], e["blank"], e["deck"]) if o} | ({tpl_oid} if tpl_oid else set()))
    size = {o: (objects / o[:2] / o).stat().st_size for o in objs}
    manifest = {"format": FORMAT, "version": version, "created": dt.datetime.now().isoformat(timespec="seconds"),
                "pages": entries, "objects": size, "bytes": sum(size.values()),
                **({"templates": tpl_oid} if tpl_oid else {})}
    body = json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode("utf-8")
    sig = _sign(body, key_file)
    (rel / "manifest.json").write_bytes(body)
    (rel / "manifest.sig").write_text(json.dumps(sig), "utf-8")
    prev = _previous(out, version)
    full = rel / f"kb-pack-{version}-full.zip"
    _zip(full, rel, objects, objs)
    delta = None
    if prev:
        old = set(json.loads((out / prev / "manifest.json").read_text("utf-8"))["objects"])
        new = [o for o in objs if o not in old]
        delta = rel / f"kb-pack-{prev}-to-{version}.zip"
        _zip(delta, rel, objects, new, base=prev)
    report.update(objects=len(objs), bytes=manifest["bytes"], full_zip=full.name, delta_zip=delta.name if delta else None,
                  previous=prev, signed=bool(sig.get("sig")))
    # the report names the terms that cost pages, so it never sits in the release folder that goes to the server
    rd = out / "reports"
    rd.mkdir(exist_ok=True)
    (rd / f"{version}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8")
    log(json.dumps(report, ensure_ascii=False))
    return report


def _previous(out: Path, version: str) -> str | None:
    vs = sorted((p.name for p in out.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}\.\d{2}\.\d{2}-\d+", p.name) and p.name != version),
                key=lambda v: (v.split("-")[0], int(v.split("-")[1])))
    return vs[-1] if vs else None


def _zip(path: Path, rel: Path, objects: Path, objs: list[str], base: str | None = None):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:     # jpg and pptx are compressed already
        z.write(rel / "manifest.json", "manifest.json")
        z.write(rel / "manifest.sig", "manifest.sig")
        if base:
            z.writestr("delta-base.txt", base)
        for o in objs:
            z.write(objects / o[:2] / o, f"objects/{o[:2]}/{o}")


def _sign(body: bytes, key_file: Path | None) -> dict:
    hub = _hub()
    if not (hub.SIGNER and key_file):
        return {"alg": None, "note": "unsigned: give --key and install cryptography to sign"}
    if not key_file.exists():
        key_file.write_bytes(hub.SIGNER.new_key())
    priv = key_file.read_bytes()
    return {"alg": hub.SIGNER.name, "pub": hub.SIGNER.public(priv), "sig": hub.SIGNER.sign(priv, body)}


def publish(release: Path, site: Path, log=print) -> dict:
    """Copy one release (manifest, signature, zips) and the objects it needs into the server folder, then point
    latest.json at it. The previous release stays, so rollback is publish of the older folder."""
    site.mkdir(parents=True, exist_ok=True)
    man = json.loads((release / "manifest.json").read_text("utf-8"))
    objects = release.parent / "objects"
    n = 0
    for o in man["objects"]:
        d = site / "objects" / o[:2] / o
        if not d.exists():
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(objects / o[:2] / o, d)
            n += 1
    dest = site / "releases" / man["version"]
    dest.mkdir(parents=True, exist_ok=True)
    for f in release.iterdir():        # only what a client reads: manifest, signature, zips
        if f.is_file() and (f.name in ("manifest.json", "manifest.sig") or re.fullmatch(r"kb-pack-[\w.-]+\.zip", f.name)):
            shutil.copy2(f, dest / f.name)
    v = man["version"]
    delta = next(iter(release.glob(f"kb-pack-*-to-{v}.zip")), None)
    latest = {"version": v, "manifest": f"releases/{v}/manifest.json",
              "sig": f"releases/{v}/manifest.sig", "full": f"releases/{v}/kb-pack-{v}-full.zip",
              "delta": ({"from": delta.name[len("kb-pack-"):-len(f"-to-{v}.zip")], "zip": f"releases/{v}/{delta.name}"} if delta else None),
              "pages": len(man["pages"]), "bytes": man["bytes"], "published": dt.datetime.now().isoformat(timespec="seconds")}
    tmp = site / "latest.json.tmp"
    tmp.write_text(json.dumps(latest, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(site / "latest.json")
    log(f"published {man['version']}: {latest['pages']} pages, {n} new objects")
    return latest


# ---------------------------------------------------------------- client
def store() -> Path:
    return Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio")


def _kb(st: Path) -> Path:
    return Path(os.environ.get("DECK_STUDIO_KB_DIR") or (st / "kb"))


def status(st: Path | None = None) -> dict:
    st = st or store()
    f = _kb(st) / "shared" / ".pack.json"
    return json.loads(f.read_text("utf-8")) if f.exists() else {"version": None}


def _fetch(url: str, timeout: float = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "NetieDeck-kb"})
    tok = os.environ.get("DECK_STUDIO_KB_PACK_TOKEN")
    if tok:
        req.add_header("Authorization", f"Bearer {tok}")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _verify(body: bytes, sig: dict, st: Path) -> str:
    """Pinned key: the first signed pack a computer sees fixes the key (or DECK_STUDIO_KB_PACK_PUBKEY does);
    a later pack signed by another key is refused. Unsigned packs are accepted only with DECK_STUDIO_KB_PACK_UNSIGNED=1."""
    hub = _hub()
    if not sig.get("sig"):
        if os.environ.get("DECK_STUDIO_KB_PACK_UNSIGNED") == "1":
            return "unsigned (allowed by DECK_STUDIO_KB_PACK_UNSIGNED=1)"
        raise ValueError("the pack is not signed")
    st.mkdir(parents=True, exist_ok=True)
    pin_f = st / "kb-pack.pub"
    pin = os.environ.get("DECK_STUDIO_KB_PACK_PUBKEY") or (pin_f.read_text().strip() if pin_f.exists() else None)
    if pin and pin != sig["pub"]:
        raise ValueError("the pack is signed by another key than this computer trusts")
    if not hub.SIGNER or not hub.SIGNER.verify(sig["pub"], body, sig["sig"]):
        raise ValueError("the pack signature does not verify")
    if not pin:
        pin_f.write_text(sig["pub"])
    return "signed"


def _install(st: Path, manifest: dict, get_obj, log=print) -> dict:
    """Write the pack as <kb>/shared/<page id>/p001.{json,blank.jpg} and its decks under <kb>/_decks/shared/,
    next to the user's own KB, then switch in one rename; the previous pack is kept as shared.old."""
    kb = _kb(st)
    work = st / "kb-pack-state"          # outside the KB, so the catalog never sees a half-written or old pack
    work.mkdir(parents=True, exist_ok=True)
    new = work / "new"
    shutil.rmtree(new, ignore_errors=True)
    decks = kb / "_decks" / "shared"
    decks.mkdir(parents=True, exist_ok=True)
    for i, e in enumerate(manifest["pages"], 1):
        if not re.fullmatch(r"[0-9a-f]{12}", e["id"]):
            continue
        spec = json.loads(get_obj(e["spec"]))
        d = new / e["id"]
        d.mkdir(parents=True, exist_ok=True)
        if e.get("deck"):
            df = decks / e["deck"]
            if not df.exists():
                df.write_bytes(get_obj(e["deck"]))
            spec["editable"] = {"deck": f"_decks/shared/{e['deck']}", "slide": (spec.get("editable") or {}).get("slide")}
        (d / "p001.blank.jpg").write_bytes(get_obj(e["blank"]))
        (d / "p001.json").write_text(json.dumps(spec, ensure_ascii=False), "utf-8")
        if i % 500 == 0:
            log(f"  {i}/{len(manifest['pages'])} pages")
    if manifest.get("templates"):
        (new / "templates.sqlite").write_bytes(get_obj(manifest["templates"]))
        cases = st / "cases" / "templates"
        cases.mkdir(parents=True, exist_ok=True)
        (cases / "templates.sqlite").write_bytes((new / "templates.sqlite").read_bytes())
    old = work / "previous"
    shutil.rmtree(old, ignore_errors=True)
    if (kb / "shared").exists():
        (kb / "shared").rename(old)
    new.rename(kb / "shared")
    info = {"version": manifest["version"], "pages": len(manifest["pages"]), "installed": dt.datetime.now().isoformat(timespec="seconds")}
    (kb / "shared" / ".pack.json").write_text(json.dumps(info), "utf-8")
    keep = {e["deck"] for e in manifest["pages"] if e.get("deck")}
    if old.exists():                   # the previous pack keeps its decks for rollback
        for f in old.glob("*/p001.json"):
            d = (json.loads(f.read_text("utf-8")).get("editable") or {}).get("deck") or ""
            keep.add(Path(d).name)
    for f in decks.iterdir():          # decks neither pack uses
        if f.name not in keep:
            f.unlink(missing_ok=True)
    return info


def rollback(st: Path | None = None) -> dict:
    """Back to the pack before the last update (decks it needs are fetched again on the next update)."""
    st = st or store()
    kb, old = _kb(st), st / "kb-pack-state" / "previous"
    if not old.exists():
        return {"ok": False, "why": "no previous pack on this computer"}
    cur = st / "kb-pack-state" / "rolled-back"
    shutil.rmtree(cur, ignore_errors=True)
    if (kb / "shared").exists():
        (kb / "shared").rename(cur)
    old.rename(kb / "shared")
    return {"ok": True, **status(st)}


def update(url: str | None = None, st: Path | None = None, log=print) -> dict:
    st = st or store()
    url = (url or os.environ.get("DECK_STUDIO_KB_PACK_URL") or "").rstrip("/")
    if not url:
        return {"ok": False, "why": "no pack server: set DECK_STUDIO_KB_PACK_URL (for example http://192.168.1.20/kb)"}
    latest = json.loads(_fetch(f"{url}/latest.json", 15))
    have = status(st).get("version")
    if have == latest["version"]:
        return {"ok": True, "version": have, "changed": False}
    body = _fetch(f"{url}/{latest['manifest']}")
    how = _verify(body, json.loads(_fetch(f"{url}/{latest['sig']}")), st)
    man = json.loads(body)
    cache = st / "kb-pack-cache"
    cache.mkdir(parents=True, exist_ok=True)

    def get_obj(o: str) -> bytes:
        p = cache / o
        if p.exists() and _oid(p.read_bytes()) == o.split(".")[0]:
            return p.read_bytes()
        data = _fetch(f"{url}/objects/{o[:2]}/{o}")
        if _oid(data) != o.split(".")[0]:
            raise ValueError(f"object {o} does not match its hash")
        p.write_bytes(data)
        return data
    info = _install(st, man, get_obj, log)
    _trim_cache(cache, man)
    log(f"KB pack {have or 'none'} -> {man['version']} ({how})")
    return {"ok": True, "version": man["version"], "from": have, "changed": True, "check": how, **info}


def import_zip(path: Path, st: Path | None = None, log=print) -> dict:
    st = st or store()
    with zipfile.ZipFile(path) as z:
        body = z.read("manifest.json")
        how = _verify(body, json.loads(z.read("manifest.sig")), st)
        man = json.loads(body)
        names = set(z.namelist())
        cache = st / "kb-pack-cache"
        cache.mkdir(parents=True, exist_ok=True)

        def get_obj(o: str) -> bytes:
            n = f"objects/{o[:2]}/{o}"
            if n in names:
                data = z.read(n)
            elif (cache / o).exists():
                data = (cache / o).read_bytes()
            else:
                raise ValueError(f"{path.name} is a delta and this computer lacks {o}: import the full zip")
            if _oid(data) != o.split(".")[0]:
                raise ValueError(f"object {o} does not match its hash")
            (cache / o).write_bytes(data)
            return data
        info = _install(st, man, get_obj, log)
    _trim_cache(cache, man)
    return {"ok": True, "check": how, **info}


def loop(st: Path | None = None, every: float = 86400, log=print):
    """The studio's background thread: auto() at start, then update() once a day. Never raises."""
    import time
    st = st or store()
    state = st / "kb-pack-state" / "last.json"
    while True:
        try:
            r = auto(st, log)
        except Exception as e:         # noqa: BLE001
            r = {"error": f"{type(e).__name__}: {e}"}
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps({"at": dt.datetime.now().isoformat(timespec="seconds"), **r}, ensure_ascii=False), "utf-8")
        if every <= 0:
            return r
        time.sleep(every)


# ---------------------------------------------------------------- the app itself (NetieDeck.exe)
def build_version() -> str:
    f = Path(__file__).resolve().parents[1] / "build_info.json"     # written by packaging/build.sh
    try:
        return json.loads(f.read_text("utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return "dev"


def publish_app(exe: Path, site: Path, key_file: Path, version: str, log=print) -> dict:
    """Put a NetieDeck.exe on the server with a signed app.json (version, file, sha256); users get it on next start."""
    data = exe.read_bytes()
    d = site / "app"
    d.mkdir(parents=True, exist_ok=True)
    name = f"NetieDeck-{version}.exe"
    (d / name).write_bytes(data)
    info = {"version": version, "file": f"app/{name}", "sha256": _oid(data), "bytes": len(data),
            "published": dt.datetime.now().isoformat(timespec="seconds")}
    body = json.dumps(info, sort_keys=True).encode("utf-8")
    (d / "app.sig").write_text(json.dumps(_sign(body, key_file)), "utf-8")
    tmp = d / "app.json.tmp"
    tmp.write_bytes(body)
    tmp.replace(d / "app.json")
    shutil.copy2(d / name, site / "NetieDeck.exe")            # the plain download link for new users
    log(f"published NetieDeck {version} ({len(data) // 1_000_000} MB)")
    return info


def app_update(exe: Path, current: str, url: str | None = None, st: Path | None = None, log=print) -> dict:
    """Swap in a newer NetieDeck.exe from the server. Windows lets a running exe be renamed but not overwritten, so:
    download next to it, check the signature and sha256, rename the running one to .old, put the new one in place.
    The new version runs from the next start; .old is removed then."""
    st = st or store()
    url = (url or os.environ.get("DECK_STUDIO_KB_PACK_URL") or "").rstrip("/")
    old = exe.with_name(exe.stem + ".old.exe")
    if old.exists():
        try:
            old.unlink()
        except OSError:
            pass
    if not url or current == "dev" or os.environ.get("DECK_STUDIO_APP_UPDATE") == "0":
        return {"ok": True, "changed": False, "why": "no server, a dev build, or updates turned off"}
    body = _fetch(f"{url}/app/app.json", 15)
    _verify(body, json.loads(_fetch(f"{url}/app/app.sig", 15)), st)
    info = json.loads(body)
    if info["version"] <= current:
        return {"ok": True, "changed": False, "version": current}
    data = _fetch(f"{url}/{info['file']}", 600)
    if _oid(data) != info["sha256"]:
        raise ValueError("the downloaded NetieDeck does not match its sha256")
    new = exe.with_name(exe.stem + ".new.exe")
    new.write_bytes(data)
    exe.rename(old)
    new.rename(exe)
    log(f"NetieDeck {current} -> {info['version']}: restart to use it")
    return {"ok": True, "changed": True, "from": current, "version": info["version"]}


# ---------------------------------------------------------------- server upkeep
def verify_site(site: Path) -> dict:
    """Health check for the server folder: latest.json points at a signed manifest whose every object is there and
    matches its hash. Run it after publish and from cron; exit code 1 when anything is wrong."""
    hub = _hub()
    problems = []
    latest = json.loads((site / "latest.json").read_text("utf-8"))
    body = (site / latest["manifest"]).read_bytes()
    sig = json.loads((site / latest["sig"]).read_text("utf-8"))
    if not sig.get("sig") or not hub.SIGNER or not hub.SIGNER.verify(sig["pub"], body, sig["sig"]):
        problems.append("manifest signature")
    man = json.loads(body)
    for o in man["objects"]:
        f = site / "objects" / o[:2] / o
        if not f.exists():
            problems.append(f"missing {o}")
        elif _oid(f.read_bytes()) != o.split(".")[0]:
            problems.append(f"corrupt {o}")
        if len(problems) > 20:
            break
    for z in ("full", ):
        if latest.get(z) and not (site / latest[z]).exists():
            problems.append(f"missing {latest[z]}")
    return {"ok": not problems, "version": man["version"], "pages": len(man["pages"]), "objects": len(man["objects"]),
            "problems": problems}


def prune(site: Path, keep: int = 5, log=print) -> dict:
    """Keep the newest `keep` releases (and whatever latest.json points at); remove objects none of them use."""
    rels = sorted((p for p in (site / "releases").iterdir() if p.is_dir()),
                  key=lambda p: (p.name.split("-")[0], int(p.name.split("-")[1])))
    cur = json.loads((site / "latest.json").read_text("utf-8"))["version"]
    kept = [p for p in rels[-keep:]] + [p for p in rels if p.name == cur]
    for p in rels:
        if p not in kept:
            shutil.rmtree(p)
    used = set()
    for p in set(kept):
        used |= set(json.loads((p / "manifest.json").read_text("utf-8"))["objects"])
    n = 0
    for f in (site / "objects").glob("*/*"):
        if f.name not in used:
            f.unlink()
            n += 1
    log(f"kept {len(set(kept))} releases, removed {len(rels) - len(set(kept))} releases and {n} objects")
    return {"releases": sorted(p.name for p in set(kept)), "objects_removed": n}


def _trim_cache(cache: Path, man: dict):
    keep = set(man["objects"])
    for f in cache.iterdir():
        if f.name not in keep:
            f.unlink(missing_ok=True)


def find_zips(roots: list[Path] | None = None) -> list[Path]:
    """kb-pack-*-full.zip and delta zips next to the exe, in Downloads and on the Desktop, newest first."""
    home = Path.home()
    roots = roots or [Path(sys.executable).parent, Path.cwd(), home / "Downloads", home / "Desktop"]
    found = []
    for r in roots:
        if r.exists():
            found += [p for p in r.glob("kb-pack-*.zip") if p.is_file()]
    return sorted(set(found), key=lambda p: p.stat().st_mtime, reverse=True)


def auto(st: Path | None = None, log=print, roots: list[Path] | None = None) -> dict:
    """What NetieDeck.exe does on start: a newer pack zip on disk is imported; then the server is asked."""
    st = st or store()
    have = status(st).get("version") or ""
    out = {"imported": None, "server": None}
    for z in find_zips(roots):
        m = re.search(r"kb-pack-(?:[\d.]+-\d+-to-)?([\d.]+-\d+)", z.name)
        if m and m.group(1) > have:
            try:
                out["imported"] = import_zip(z, st, log)
                have = out["imported"]["version"]
                break
            except Exception as e:     # noqa: BLE001  (a bad zip must not stop the studio)
                log(f"KB pack {z.name} not imported: {e}")
    if os.environ.get("DECK_STUDIO_KB_PACK_URL"):
        try:
            out["server"] = update(st=st, log=log)
        except Exception as e:         # noqa: BLE001  (offline is normal)
            out["server"] = {"ok": False, "why": f"{type(e).__name__}: {e}"}
    return out


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m deck_engine.studio.kb_pack")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--kb", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--deny")
    b.add_argument("--key")
    b.add_argument("--allow", help="terms the gate should not treat as names, one per line")
    b.add_argument("--allow-photos", action="store_true")
    b.add_argument("--budget", type=float, default=0, help="seconds; stop cleanly and resume on the next run")
    b.add_argument("--templates", help="templates.sqlite from kb_structure / kb_polish; also packed if kb/templates.sqlite exists")
    p = sub.add_parser("publish")
    p.add_argument("--release", required=True)
    p.add_argument("--site", required=True)
    u = sub.add_parser("update")
    u.add_argument("--url")
    i = sub.add_parser("import")
    i.add_argument("zip")
    sub.add_parser("status")
    sub.add_parser("auto")
    sub.add_parser("rollback")
    v = sub.add_parser("verify-site")
    v.add_argument("--site", required=True)
    r_ = sub.add_parser("prune")
    r_.add_argument("--site", required=True)
    r_.add_argument("--keep", type=int, default=5)
    pa = sub.add_parser("publish-app")
    pa.add_argument("--exe", required=True)
    pa.add_argument("--site", required=True)
    pa.add_argument("--key", required=True)
    pa.add_argument("--version", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "build":
        r = build(Path(a.kb), Path(a.out), Path(a.deny) if a.deny else None, Path(a.key) if a.key else None, a.allow_photos,
                  Path(a.allow) if a.allow else None, budget=a.budget,
                  templates=Path(a.templates) if a.templates else None)
    elif a.cmd == "publish":
        r = publish(Path(a.release), Path(a.site))
    elif a.cmd == "update":
        r = update(a.url)
    elif a.cmd == "import":
        r = import_zip(Path(a.zip))
    elif a.cmd == "auto":
        r = auto()
    elif a.cmd == "rollback":
        r = rollback()
    elif a.cmd == "verify-site":
        r = verify_site(Path(a.site))
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0 if r["ok"] else 1
    elif a.cmd == "prune":
        r = prune(Path(a.site), a.keep)
    elif a.cmd == "publish-app":
        r = publish_app(Path(a.exe), Path(a.site), Path(a.key), a.version)
    else:
        r = status()
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
