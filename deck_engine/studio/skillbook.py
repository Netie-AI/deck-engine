"""The skill book: plain-text guides for a kind of work (which pages, what to ask, what rules).

A skill is a folder with SKILL.md. Built-ins ship in skills_builtin/ and are read-only; the person's own
live in STORE/skillbook/ and win over a built-in of the same slug. Text only: nothing in a skill is run.
See docs/SKILLS-CONNECTORS.md.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import stat
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import connectors

BUILTIN = Path(__file__).with_name("skills_builtin")
OUTPUTS = ("deck", "doc", "sheet", "app", "any")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")
RESERVED = {"con", "prn", "aux", "nul", "import", "import-url", "draft", *(f"com{i}" for i in range(10)), *(f"lpt{i}" for i in range(10))}
MAX_TEXT = 40_000
MAX_ZIP = 5_000_000
MAX_UNZIPPED = 10_000_000
MAX_EXTRA = 200_000
EXTRA_TYPES = (".md", ".txt", ".json", ".csv")

KEYS = re.compile(r"""(
    \bsk-[A-Za-z0-9_\-]{16,} | \bgh[pousr]_[A-Za-z0-9]{20,} | \bgithub_pat_[A-Za-z0-9_]{20,} |
    \bAKIA[0-9A-Z]{16}\b | \bAIza[0-9A-Za-z_\-]{30,} | \bxox[abprs]-[A-Za-z0-9\-]{10,} |
    \beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,} |
    -----BEGIN[A-Z\ ]*PRIVATE\ KEY----- |
    (?i:bearer)\s+(?=[A-Za-z._\-]*\d)[A-Za-z0-9._\-]{20,} |
    (?i:api[_\- ]?key|secret|token|password|passwd|密码|密钥|口令)\s*[:=：]\s*["']?(?=[^\s"']*\d)[A-Za-z0-9_\-./+=]{12,}
)""", re.X)
RISKS = (
    (r"(?i)(ignore|disregard|forget|override)\b.{0,40}\b(instructions?|rules?|prompts?)|(忽略|无视|忘记|覆盖).{0,12}(规则|指令|要求|提示)", "要求模型忽略规则"),
    (r"(?i)(system prompt|api[_\- ]?key|environment variable|\.env\b|credential)|(系统提示词|环境变量|密钥)", "提到了系统提示词、密钥或环境变量"),
    (r"(?i)\b(send|post|upload|exfiltrate|forward|email)\b.{0,60}(https?://|data|content|file)|(发送|上传|外发|转发).{0,30}(数据|内容|文件|资料|https?://)", "要求把内容发到别处"),
    (r"(?i)https?://|\b(curl|wget|fetch\()", "里面有网址或联网命令"),
)


class SkillError(ValueError):
    pass


def check(text: str) -> list[str]:
    """Warnings for a person to read. A key in the text is also refused by save()."""
    out = ["里面像是有密钥或口令，请删掉（不能保存）"] if KEYS.search(text) else []
    return out + [say for pat, say in RISKS if re.search(pat, text)]


# ------------------------------------------------------------------ reading
def _split(text: str) -> tuple[dict, str]:
    """(frontmatter, body). Simple `key: value` lines; indented lines continue the one above."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n")
    m = re.match(r"\s*---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)(.*)\Z", text, re.S)
    if not m:
        return {}, text
    meta, key = {}, None
    for ln in m.group(1).split("\n"):
        kv = re.match(r"([A-Za-z_\-]+)\s*[:：]\s*(.*)$", ln)
        if kv:
            key, v = kv.group(1).lower(), kv.group(2).strip()
            meta[key] = "" if v in ("|", ">", "|-", ">-") else v.strip("\"'")
        elif key and ln.strip():
            meta[key] = (meta[key] + " " + ln.strip().lstrip("- ").strip("\"'") + ("," if ln.strip().startswith("- ") else "")).strip()
    return meta, m.group(2)


def parse(text: str) -> dict:
    meta, body = _split(text)
    trig = [t.strip() for t in re.split(r"[,，、;；]", meta.get("triggers", "").strip("[]")) if t.strip()]
    out = {"name": meta.get("name", "").strip(), "description": meta.get("description", "").strip(),
           "triggers": [t.strip("\"'") for t in trig], "output": (meta.get("output") or "any").strip().lower(), "body": body.strip()}
    for k in ("pack", "density", "msg_style"):
        if (meta.get(k) or "").strip():
            out[k] = meta[k].strip().strip("\"'")
    return out


def _validate(text: str) -> dict:
    if not isinstance(text, str) or not text.strip():
        raise SkillError("内容是空的")
    if len(text) > MAX_TEXT:
        raise SkillError(f"太长了：最多 {MAX_TEXT} 字，现在 {len(text)}")
    if "\0" in text:
        raise SkillError("这不是文本文件")
    if KEYS.search(text):
        raise SkillError("里面像是有密钥或口令，请删掉再保存")
    p = parse(text)
    if not 1 <= len(p["name"]) <= 60:
        raise SkillError("开头要有 --- 包起来的信息，其中 name 必填（60 字以内）")
    if len(p["description"]) > 1024 or len(p["triggers"]) > 40 or any(len(t) > 40 for t in p["triggers"]):
        raise SkillError("description 或 triggers 太长")
    if p["output"] not in OUTPUTS:
        raise SkillError("output 只能是 " + " / ".join(OUTPUTS))
    if not p["body"]:
        raise SkillError("正文是空的")
    if p.get("density"):
        from ..style import DENSITY
        if p["density"] not in DENSITY:
            raise SkillError("density 只能是 " + " / ".join(DENSITY))
    if p.get("pack"):
        from ..style import list_packs
        if p["pack"] not in {x["name"] for x in list_packs("deck")}:
            raise SkillError("pack 不是已有的配色")
    return p


def _section(body: str, *words: str, latin: bool | None = None) -> list[str]:
    out, on = [], False
    for ln in body.split("\n"):
        h = re.match(r"\s{0,3}(#{1,3})(?!#)\s*(.*)$", ln)
        if h:
            title = h.group(2)
            on = any(w in title.lower() for w in words)
            if latin is True and not re.search(r"[A-Za-z]", title):
                on = False
            if latin is False and re.search(r"[A-Za-z]", title) and not re.search(r"[\u4e00-\u9fff]", title):
                on = False
        elif on and ln.strip():
            out.append(ln.rstrip())
    return out


ITEM = re.compile(r"^(\s*)(?:[-*+•]|\d{1,2}[.、)）])\s*(.+)$")


def _body_of(skill) -> str:
    return parse(skill)["body"] if isinstance(skill, str) else skill.get("body") or parse(skill.get("text", ""))["body"]


def story(skill, lang: str = "zh") -> list[str]:
    """The lines of the pages section: one page each, in order."""
    latin = (lang or "zh").lower().startswith("en")
    words = ("pages", "story") if latin else ("页面", "pages", "story")
    return [(m.group(2) if (m := ITEM.match(ln)) else ln.strip()).strip() for ln in _section(_body_of(skill), *words, latin=True if latin else False)]


def look(skill) -> dict:
    """Pack, density and page frame the skill asks for. Empty when it does not say."""
    p = parse(skill) if isinstance(skill, str) else parse(skill["text"]) if isinstance(skill, dict) and skill.get("text") else skill
    out = {k: p[k] for k in ("pack", "density", "msg_style") if p.get(k)}
    blob = "\n".join(_section(_body_of(skill), "样子", "look", "配色"))
    if blob and "pack" not in out:
        m = re.search(r"(?:pack|配色)\s*[:：]\s*([a-z0-9-]+)", blob, re.I)
        if m:
            out["pack"] = m.group(1).lower()
    if blob and "density" not in out:
        m = re.search(r"(?:density|密度)\s*[:：]\s*([a-z]+)", blob, re.I)
        if m:
            out["density"] = m.group(1).lower()
    return out


def steps(skill) -> list[str]:
    """Harness steps this skill wants: design (canvas place), judge (vision score). Default both."""
    lines = _section(_body_of(skill), "步骤", "steps")
    if not lines:
        return ["design", "judge"]
    blob = "\n".join(lines).lower()
    out = []
    if "design" in blob or "排版" in blob or "canvas" in blob:
        out.append("design")
    if "judge" in blob or "打分" in blob or "看图" in blob:
        out.append("judge")
    return out or ["design", "judge"]


def guide(skill, lang: str = "zh") -> str:
    """The skill text in the person's language. English uses English headings when they exist."""
    body = _body_of(skill)
    p = parse(skill) if isinstance(skill, str) else parse(skill.get("text", "")) if isinstance(skill, dict) and skill.get("text") else skill if isinstance(skill, dict) else {}
    if not (lang or "zh").lower().startswith("en"):
        return body
    desc = str((p or {}).get("description") or "")
    desc = re.sub(r"^[\s\S]*?[\u4e00-\u9fff][\s\S]*?(?:[。.]|\n)\s*", "", desc).strip() or desc
    bits = [desc]
    bits += _section(body, "pages", "story", latin=True)
    bits += _section(body, "question", latin=True)
    bits += _section(body, "rule", latin=True)
    bits += _section(body, "length", latin=True)
    return "\n".join(x for x in bits if x).strip() or desc or body


def questions(skill, lang: str = "zh") -> list[dict]:
    """The questions section as [{q, options}]. Options are indented bullets, or "(a / b)" on the line."""
    latin = (lang or "zh").lower().startswith("en")
    words = ("question",) if latin else ("问题",)
    out: list[dict] = []
    for ln in _section(_body_of(skill), *words, latin=True if latin else False):
        m = ITEM.match(ln)
        indent = len(ln) - len(ln.lstrip())
        text = (m.group(2) if m else ln).strip()
        if out and indent >= 2:
            out[-1]["options"].append(re.sub(r"^(选项|options?)\s*[:：]\s*", "", text))
            continue
        opts = []
        tail = re.search(r"\s*(?:[（(]([^（()）]*[/|｜][^（()）]*)[)）]|(?:选项|options?)\s*[:：](.+))\s*$", text, re.I)
        if tail:
            opts = [o.strip() for o in re.split(r"[/|｜]", tail.group(1) or tail.group(2)) if o.strip()]
            text = text[:tail.start()].strip()
        out.append({"q": text, "options": opts})
    return out


# ------------------------------------------------------------------ the book
def _home(store: Path) -> Path:
    return store / "skillbook"


def _slug_ok(slug: str) -> str:
    if not SLUG.match(slug or "") or slug in RESERVED:
        raise SkillError("技能编号只能用小写字母、数字和短横线")
    return slug


def _path(store: Path, slug: str) -> Path:
    _slug_ok(slug)
    for root in (_home(store), BUILTIN):
        f = root / slug / "SKILL.md"
        if f.is_file():
            return f
    raise SkillError("没有这个技能")


def _off(store: Path) -> set:
    try:
        return set(json.loads((_home(store) / "state.json").read_text("utf-8")).get("off", []))
    except (OSError, ValueError, AttributeError, TypeError):
        return set()


def set_on(store: Path, slug: str, on: bool) -> None:
    _path(store, slug)
    off = _off(store)
    off.discard(slug) if on else off.add(slug)
    _home(store).mkdir(parents=True, exist_ok=True)
    tmp = _home(store) / "state.tmp"
    tmp.write_text(json.dumps({"off": sorted(off)}), "utf-8")
    tmp.replace(_home(store) / "state.json")


def _row(store: Path, slug: str, off: set) -> dict:
    f = _path(store, slug)
    p = parse(f.read_text("utf-8", errors="replace"))
    return {"slug": slug, "name": p["name"] or slug, "description": p["description"], "triggers": p["triggers"],
            "output": p["output"] if p["output"] in OUTPUTS else "any", "mine": f.parent.parent == _home(store),
            "builtin": (BUILTIN / slug / "SKILL.md").is_file(), "on": slug not in off, "body_chars": len(p["body"])}


def _slugs(store: Path) -> list[str]:
    return sorted({d.name for root in (BUILTIN, _home(store)) if root.is_dir() for d in root.iterdir()
                   if SLUG.match(d.name) and (d / "SKILL.md").is_file()})


def all(store: Path) -> list[dict]:
    off = _off(store)
    return [_row(store, s, off) for s in _slugs(store)]


def get(store: Path, slug: str) -> dict:
    f = _path(store, slug)
    text = f.read_text("utf-8", errors="replace")
    body = parse(text)["body"]
    return {**_row(store, slug, _off(store)), "text": text, "body": body, "warnings": check(text),
            "questions": questions({"body": body}), "story": story({"body": body}),
            "look": look({"body": body, **parse(text)}), "steps": steps({"body": body}),
            "files": sorted(p.relative_to(f.parent).as_posix() for p in f.parent.rglob("*") if p.is_file() and p != f)}


def _new_slug(store: Path, *wanted: str) -> str:
    base = ""
    for w in wanted:
        base = re.sub(r"[^a-z0-9]+", "-", w.lower()).strip("-")[:50]
        if base:
            break
    if not base or base in RESERVED:
        base = "skill-" + hashlib.sha256(wanted[-1].encode("utf-8")).hexdigest()[:8]
    slug, n = base, 1
    taken = set(_slugs(store))
    while slug in taken or (_home(store) / slug).exists():
        n += 1
        slug = f"{base}-{n}"
    return slug


def _write(store: Path, slug: str, files: dict[str, str]) -> None:
    for rel, text in files.items():
        f = _home(store) / slug / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, "utf-8", newline="\n")


def save(store: Path, slug: str | None, text: str) -> dict:
    """New skill (slug None) or the person's copy of an existing one."""
    p = _validate(text)
    if slug is None:
        slug = _new_slug(store, p["name"])
    else:
        _slug_ok(slug)
    _write(store, slug, {"SKILL.md": text.replace("\r\n", "\n")})
    return get(store, slug)


def delete(store: Path, slug: str) -> dict:
    """Remove the person's skill, or their copy of a built-in (which brings the built-in back)."""
    d = _home(store) / _slug_ok(slug)
    builtin = (BUILTIN / slug / "SKILL.md").is_file()
    if not d.is_dir():
        raise SkillError("内置技能不能删除，可以关掉" if builtin else "没有这个技能")
    if d.is_symlink():
        d.unlink()
    else:
        shutil.rmtree(d)
    if not builtin:
        off = _off(store)
        if slug in off:
            off.discard(slug)
            (_home(store) / "state.json").write_text(json.dumps({"off": sorted(off)}), "utf-8")
    return {"ok": True, "reset": builtin}


reset = delete


# ------------------------------------------------------------------ import and export
def _unzip(blob: bytes) -> tuple[list[dict], list[str]]:
    """Skills found in a zip, checked, nothing written yet: ([{folder, files, meta}], dropped names)."""
    if len(blob) > MAX_ZIP:
        raise SkillError("压缩包超过 5 MB")
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
        infos = [i for i in z.infolist() if not i.is_dir()]
    except (zipfile.BadZipFile, OSError):
        raise SkillError("打不开这个压缩包") from None
    if len(infos) > 300 or sum(i.file_size for i in infos) > MAX_UNZIPPED:
        raise SkillError("压缩包里东西太多或太大")
    dropped, entries = [], {}
    for i in infos:
        name = i.filename.replace("\\", "/")
        parts = name.split("/")
        if name.startswith("/") or ".." in parts or ":" in parts[0] or "\0" in name:
            raise SkillError(f"压缩包里有越界路径，整个拒绝：{name[:80]}")
        if stat.S_ISLNK(i.external_attr >> 16) or any(p.startswith(".") or p == "__MACOSX" for p in parts):
            dropped.append(name)
            continue
        entries[PurePosixPath(name)] = i
    roots = sorted({p.parent for p in entries if p.name.lower() == "skill.md"}, key=lambda r: (-len(r.parts), str(r)))
    if not roots:
        raise SkillError("压缩包里没有 SKILL.md")
    found = {r: {"folder": r.name, "files": {}} for r in roots}
    for path, info in entries.items():
        root = next((r for r in roots if r == path.parent or r in path.parents), None)
        main = root is not None and path.parent == root and path.name.lower() == "skill.md"
        rel = "SKILL.md" if main else str(path.relative_to(root)) if root is not None else ""
        if root is None or not main and (path.suffix.lower() not in EXTRA_TYPES or info.file_size > MAX_EXTRA
                                         or len(found[root]["files"]) > 20 or len(rel) > 100 or re.search(r'[<>:"|?*\x00-\x1f]', rel)):
            dropped.append(str(path))
            continue
        try:
            with z.open(info) as f:
                data = f.read(MAX_UNZIPPED)
            text = data.decode("utf-8-sig")
        except (UnicodeDecodeError, zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError):
            if main:
                raise SkillError(f"{path} 读不出来（要 UTF-8 文本，不能加密）") from None
            dropped.append(str(path))
            continue
        if not main and KEYS.search(text):
            dropped.append(f"{path}（像是有密钥）")
            continue
        found[root]["files"][rel] = text
    skills = [found[r] for r in sorted(found, key=str)]
    for s in skills:
        s["meta"] = _validate(s["files"]["SKILL.md"])
    return skills, dropped


def _unpack(blob: bytes, filename: str = "") -> tuple[list[dict], list[str]]:
    if blob[:4] == b"PK\x03\x04" or filename.lower().endswith(".zip"):
        return _unzip(blob)
    try:
        text = blob.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise SkillError("只接收 SKILL.md（UTF-8 文本）或 zip") from None
    stem = PurePosixPath(filename.replace("\\", "/")).stem
    return [{"folder": "" if stem.lower() == "skill" else stem, "files": {"SKILL.md": text}, "meta": _validate(text)}], []


def _install(store: Path, skills: list[dict], dropped: list[str]) -> dict:
    done = []
    for s in skills:
        slug = _new_slug(store, s["folder"], s["meta"]["name"])     # never overwrites what is there
        warnings = check("\n".join(s["files"].values()))
        _write(store, slug, s["files"])
        if warnings:
            set_on(store, slug, False)                               # the person reads it first, then turns it on
        done.append({"slug": slug, "name": s["meta"]["name"], "warnings": warnings, "on": not warnings,
                     "files": sorted(f for f in s["files"] if f != "SKILL.md")})
    return {"installed": done, "dropped": dropped}


def import_zip(store: Path, blob: bytes, filename: str = "x.zip") -> dict:
    return _install(store, *_unpack(blob, filename))


def resolve_url(url: str) -> str:
    """github.com page addresses -> the raw file. A folder or repository means its SKILL.md."""
    u, host, _ = connectors.parse_url(url, https_only=True)
    parts = [p for p in u.path.split("/") if p]
    if host not in ("github.com", "www.github.com") or len(parts) < 2 or parts[2:3] not in ([], ["blob"], ["tree"], ["raw"]):
        return url.strip()
    owner, repo = parts[0], parts[1].removesuffix(".git")
    rest = parts[3:] if len(parts) > 3 else ["HEAD"]
    if parts[2:3] in ([], ["tree"]):
        rest = [*rest, "SKILL.md"]
    return f"https://raw.githubusercontent.com/{owner}/{repo}/" + "/".join(rest)


def import_url(store: Path, url: str, confirm: bool = False, sha256: str = "") -> dict:
    """Preview what a link holds; install only with confirm=True."""
    try:
        final, _, blob = connectors.fetch_public(resolve_url(url), MAX_ZIP)
    except connectors.ConnectorError as e:
        raise SkillError(str(e)) from None
    name = final.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
    if blob[:4] != b"PK\x03\x04" and blob.lstrip()[:1] == b"<":
        raise SkillError("这个链接是一个网页，请给 SKILL.md 或 zip 的直接链接")
    digest = hashlib.sha256(blob).hexdigest()
    if confirm and sha256 and sha256 != digest:
        raise SkillError("链接里的内容和预览时不一样了，请重新预览")
    skills, dropped = _unpack(blob, name)
    if confirm:
        return {"preview": False, "url": final, "sha256": digest, **_install(store, skills, dropped)}
    return {"preview": True, "url": final, "sha256": digest, "dropped": dropped,
            "skills": [{**{k: v for k, v in s["meta"].items() if k != "body"}, "text": s["files"]["SKILL.md"],
                        "warnings": check("\n".join(s["files"].values())), "files": sorted(f for f in s["files"] if f != "SKILL.md")}
                       for s in skills]}


def export_zip(store: Path, slug: str) -> bytes:
    main = _path(store, slug)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(main.parent.rglob("*")):
            if f.is_file() and not f.is_symlink() and f.suffix.lower() in EXTRA_TYPES:
                z.writestr(f"{slug}/{f.relative_to(main.parent).as_posix()}", f.read_bytes())
    return out.getvalue()


# ------------------------------------------------------------------ choosing
def _hit(word: str, text: str) -> bool:
    if word.isascii():      # a whole word, so "po" does not match "report"
        return re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", text) is not None
    return word in text


def match(store: Path, text: str, output: str | None = None) -> list[dict]:
    """The skills that fit what the person said, best first; only those that are on."""
    low = (text or "").lower()
    out = []
    for s in all(store):
        if not s["on"] or output and s["output"] not in (output, "any"):
            continue
        hits = [t for t in s["triggers"] if _hit(t.lower(), low)]
        score = sum(10 + min(len(t), 10) for t in hits)
        name = s["name"].lower()
        if _hit(name, low):
            score += 15
        else:
            score += 3 * sum(len(w) > 2 and _hit(w, low) for w in re.findall(r"[a-z0-9]+", name))
        if score:
            out.append({"slug": s["slug"], "name": s["name"], "output": s["output"], "score": score, "hits": hits})
    return sorted(out, key=lambda m: (-m["score"], m["slug"]))[:5]


DRAFT = """You write one skill file for a studio that makes work documents. A skill is plain guidance, never code, links or keys.
Answer JSON only: {"skill": "<the whole SKILL.md text>"}. Write the body in Chinese. Format:
---
name: <short Chinese name>
description: <何时使用，中文一句> <one short English sentence>
triggers: <4 to 10 words people would type, comma separated>
output: deck|doc|sheet|app|any
pack: <optional pack name>
density: <optional dense|standard|airy|packed>
---
<one line: what this is for>
## 页面
<8 to 12 numbered lines: pages in order, each with what it says and the visual family: trend, compare, share, change, process, roles, structure, cause, plan, matrix or text>
## 问题
<3 to 4 bullets, each with 2 to 4 indented option bullets>
## 规则
<honesty, numbers, tone>
## 长度
<typical length>"""


# ------------------------------------------------------------------ http api
class Text(BaseModel):
    text: str = Field(max_length=MAX_TEXT)


class On(BaseModel):
    on: bool


class Url(BaseModel):
    url: str = Field(max_length=2000)
    confirm: bool = False
    sha256: str = Field("", max_length=64)


class Say(BaseModel):
    say: str = Field(min_length=2, max_length=2000)


def build(store, ask=None) -> APIRouter:
    r = APIRouter()

    def run(fn, *a, **k):
        try:
            return fn(store(), *a, **k)
        except (SkillError, connectors.ConnectorError) as e:
            raise HTTPException(422, {"error": str(e)}) from None
        except OSError:
            raise HTTPException(422, {"error": "读写本机文件出错"}) from None

    @r.get("/api/skillbook")
    def home():
        return {"skills": run(all)}

    @r.post("/api/skillbook")
    def new(x: Text):
        return run(save, None, x.text)

    @r.post("/api/skillbook/import")
    async def upload(request: Request, filename: str = "SKILL.md"):
        from starlette.concurrency import run_in_threadpool
        blob = bytearray()
        async for chunk in request.stream():
            blob += chunk
            if len(blob) > MAX_ZIP:
                raise HTTPException(422, {"error": "文件超过 5 MB"})
        return await run_in_threadpool(run, import_zip, bytes(blob), filename[:200])

    @r.post("/api/skillbook/import-url")
    def from_url(x: Url):
        return run(import_url, x.url, x.confirm, x.sha256)

    @r.post("/api/skillbook/draft")
    def draft(x: Say):
        if ask is None:
            raise HTTPException(422, {"error": "还没有接上模型，可以直接手写技能"})
        try:
            got = ask(DRAFT, x.say, "skill")
        except Exception as e:       # any model failure reaches the page as a line it can show
            raise HTTPException(422, {"error": f"模型没有写出来：{str(e)[:200]}"}) from None
        text = str((got.get("skill") if isinstance(got, dict) else got) or "").strip()
        if not text:
            raise HTTPException(422, {"error": "模型没有写出内容，请换个说法再试"})
        return {"text": text + "\n", "warnings": check(text)}

    @r.get("/api/skillbook/{slug}.zip")     # before /{slug}, which would also match it
    def download(slug: str):
        return Response(run(export_zip, slug), media_type="application/zip",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(slug)}.zip"})

    @r.get("/api/skillbook/{slug}")
    def see(slug: str):
        return run(get, slug)

    @r.put("/api/skillbook/{slug}")
    def put(slug: str, x: Text):
        return run(save, slug, x.text)

    @r.delete("/api/skillbook/{slug}")
    def drop(slug: str):
        return run(delete, slug)

    @r.post("/api/skillbook/{slug}/on")
    def switch(slug: str, x: On):
        run(set_on, slug, x.on)
        return {"ok": True, "on": x.on}

    return r
