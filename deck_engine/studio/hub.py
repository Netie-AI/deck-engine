"""The template hub, client side: contribute a deck as a structure skill, upload it, pull the hub's packs.

    contribute  pptx -> read (learn.read_pptx) -> classify every slide -> structure (learn._structure)
                -> export_skill + labels per pattern -> check_skill -> STORE/contrib/<id>/
                Runs on the contributor's laptop. Only skill/ (structure, label enums) may leave it;
                report.json (signals, the file name) stays.
    upload      POST {hub}/v1/packs with a Bearer token; the hub checks the skill again.
    pull        GET {hub}/v1/manifest, verify the signature when there is one (ed25519, key pinned on
                first pull), fetch each new pack, verify sha256 per file, check_skill again, install into
                STORE/skills/hub-<id>/, remove packs the hub no longer lists. STORE/hub/manifest.json and
                STORE/hub/state.json keep what happened, errors included.

The signature needs the `cryptography` package. Without it the hub serves the manifest unsigned and says so
in it, and this client says so in its output: never silent.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from . import classify, learn

PULL_EVERY = 24 * 3600
MAX_SLIDES = 80
HUB_ID = re.compile(r"^[0-9a-f]{16}$")


class HubError(RuntimeError):
    pass


# ---------------------------------------------------------------- signing (ed25519 through cryptography)

class Ed25519:
    name = "ed25519"

    def __init__(self):
        from cryptography.hazmat.primitives.asymmetric import ed25519  # noqa: F401  (raises when not installed)

    def new_key(self) -> bytes:
        from cryptography.hazmat.primitives import serialization as ser
        from cryptography.hazmat.primitives.asymmetric import ed25519
        return ed25519.Ed25519PrivateKey.generate().private_bytes(ser.Encoding.Raw, ser.PrivateFormat.Raw, ser.NoEncryption())

    def public(self, priv: bytes) -> str:
        from cryptography.hazmat.primitives import serialization as ser
        from cryptography.hazmat.primitives.asymmetric import ed25519
        return ed25519.Ed25519PrivateKey.from_private_bytes(priv).public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw).hex()

    def sign(self, priv: bytes, data: bytes) -> str:
        from cryptography.hazmat.primitives.asymmetric import ed25519
        return ed25519.Ed25519PrivateKey.from_private_bytes(priv).sign(data).hex()

    def verify(self, pub: str, data: bytes, sig: str) -> bool:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric import ed25519
        try:
            ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(pub)).verify(bytes.fromhex(sig), data)
            return True
        except (InvalidSignature, ValueError):
            return False


def _signer():
    try:
        return Ed25519()
    except ImportError:
        return None


SIGNER = _signer()
UNSIGNED_NOTE = "UNSIGNED: the hub has no `cryptography` package, so this manifest carries no signature"


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ---------------------------------------------------------------- store

def store() -> Path:
    return Path(os.environ.get("DECK_STUDIO_STORE") or Path.home() / ".deck-studio")


def _read(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


# ---------------------------------------------------------------- contribute

def contribute(src: Path, st: Path | None = None, pictures: bool = True) -> dict:
    """A deck on this laptop -> STORE/contrib/<id>/skill (shareable) and report.json (local). Returns the report."""
    src, st = Path(src), Path(st or store())
    if src.suffix.lower() != ".pptx":
        raise HubError(f"{src.name}: a template is a .pptx")
    deck = learn.read_pptx(src)
    deck["slides"] = deck["slides"][:MAX_SLIDES]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        n_pics = learn.originals(src, work / "original", len(deck["slides"])) if pictures else 0
        measures = [learn.measure(p) if (p := work / "original" / f"{i + 1:02d}.png").is_file() else None
                    for i in range(len(deck["slides"]))]
        rows = classify.classify(deck, measures)
        info = [{"archetype": r["archetype"]} for r in rows]
        accents = [m["accent"] for m in measures if m and m.get("accent")]
        accent = learn.title_colour(deck) or (max(set(accents), key=accents.count) if accents else None)
        _write(work / "learn" / "deck.json", learn._structure(deck, measures, info))
        _write(work / "learn" / "report.json", {"style": {"pack": learn.pick_pack(deck["lang"], accent), "accent": accent}})
        sk = work / "skill"
        learn.export_skill(work / "learn", sk, "contrib")
        pat = json.loads((sk / "patterns.json").read_text(encoding="utf-8"))
        for s, r in zip(pat["slides"], rows):
            s["labels"] = r["labels"]
        style = json.loads((sk / "style.json").read_text(encoding="utf-8"))
        fp = classify.fingerprint(pat, style)
        cid = fp[:16]
        (sk / "patterns.json").write_text(json.dumps(pat, ensure_ascii=False, indent=1), encoding="utf-8")
        (sk / "SKILL.md").write_text(learn.skill_md(f"contrib-{cid}", pat["slides"], style), encoding="utf-8")
        problems = learn.check_skill(sk)
        dest = st / "contrib" / cid
        shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True)
        shutil.copytree(sk, dest / "skill")
    rep = {"id": cid, "fingerprint": fp, "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "source": src.name[:120],
           "pictures": n_pics, "slides": rows, "problems": problems, "ok": not problems,
           "note": "" if n_pics or not pictures else "no PowerPoint or LibreOffice here: measured from the file's geometry only",
           "uploaded": None}
    if problems:
        shutil.rmtree(dest / "skill", ignore_errors=True)   # an unsafe skill is never left where upload could find it
    _write(dest / "report.json", rep)
    return rep


def contrib_list(st: Path | None = None) -> list[dict]:
    st = Path(st or store())
    out = []
    for f in sorted((st / "contrib").glob("*/report.json")):
        r = _read(f, {})
        if r:
            out.append({k: r.get(k) for k in ("id", "created", "source", "ok", "uploaded")} | {"slides": len(r.get("slides") or [])})
    return out


def skill_files(d: Path) -> dict[str, str]:
    return {f: (d / f).read_text(encoding="utf-8") for f in sorted(learn.SKILL_FILES)}


# ---------------------------------------------------------------- HTTP

def token(token_file: str | Path | None = None, st: Path | None = None) -> str | None:
    """The Bearer token: --token-file, else DECK_STUDIO_HUB_TOKEN, else STORE/hub/token. Never printed."""
    if token_file:
        return Path(token_file).read_text(encoding="utf-8").strip() or None
    if os.environ.get("DECK_STUDIO_HUB_TOKEN"):
        return os.environ["DECK_STUDIO_HUB_TOKEN"].strip()
    f = Path(st or store()) / "hub" / "token"
    return f.read_text(encoding="utf-8").strip() if f.is_file() else None


def _headers(tok: str | None) -> dict:
    h = {"User-Agent": "deck-studio-hub"}
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    if os.environ.get("DECK_STUDIO_HUB_CF_ID") and os.environ.get("DECK_STUDIO_HUB_CF_SECRET"):
        h["CF-Access-Client-Id"] = os.environ["DECK_STUDIO_HUB_CF_ID"]          # a Cloudflare Access service token
        h["CF-Access-Client-Secret"] = os.environ["DECK_STUDIO_HUB_CF_SECRET"]
    return h


def _client(url: str, client=None):
    import httpx
    return client or httpx.Client(base_url=url.rstrip("/"), timeout=30, follow_redirects=False)


def _json(r) -> dict:
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code >= 400:
        msg = body.get("error") if isinstance(body, dict) else None
        raise HubError(f"hub said {r.status_code}: {msg or r.text[:200]}")
    return body


def upload(cid: str, url: str, tok: str | None, st: Path | None = None, client=None) -> dict:
    st = Path(st or store())
    d = st / "contrib" / cid
    rep = _read(d / "report.json")
    if not rep or not (d / "skill").is_dir():
        raise HubError(f"no contribution {cid} ready to upload")
    if not tok:
        raise HubError("no hub token: pass --token-file, set DECK_STUDIO_HUB_TOKEN or put it in STORE/hub/token")
    problems = learn.check_skill(d / "skill")       # checked again right before it leaves
    if problems:
        raise HubError("not safe to share: " + "; ".join(problems))
    c = _client(url, client)
    r = c.post("/v1/packs", json={"files": skill_files(d / "skill")}, headers=_headers(tok))
    res = r.json() if r.status_code == 409 else _json(r)    # 409: the hub already has this structure; nothing to add
    rep["uploaded"] = {"hub": url, "id": res.get("id"), "when": time.time(), "duplicate": bool(res.get("duplicate"))}
    _write(d / "report.json", rep)
    return res


def withdraw(pack_id: str, url: str, tok: str | None, client=None) -> dict:
    if not tok:
        raise HubError("no hub token")
    return _json(_client(url, client).delete(f"/v1/packs/{pack_id}", headers=_headers(tok)))


# ---------------------------------------------------------------- pull

def status(st: Path | None = None) -> dict:
    st = Path(st or store())
    s = _read(st / "hub" / "state.json", {}) or {}
    s["installed"] = len([d for d in (st / "skills").glob("hub-*") if d.is_dir()])
    s["url"] = os.environ.get("DECK_STUDIO_HUB_URL") or s.get("url")
    return s


def pull(url: str, st: Path | None = None, tok: str | None = None, client=None) -> dict:
    """Fetch the manifest and the packs; returns the state written to STORE/hub/state.json. Raises HubError
    on a signature or hash that does not verify (nothing is installed from that manifest)."""
    st = Path(st or store())
    hub_dir, skills = st / "hub", st / "skills"
    c = _client(url, client)
    notes: list[str] = []
    got = _json(c.get("/v1/manifest", headers=_headers(tok)))
    man = got.get("manifest") or {}
    pin_f = hub_dir / "pubkey"
    pin = (os.environ.get("DECK_STUDIO_HUB_PUBKEY") or (pin_f.read_text().strip() if pin_f.is_file() else "")).lower()
    verified = False
    if got.get("signed"):
        pub = (got.get("public_key") or "").lower()
        if pin and pub != pin:
            raise HubError(f"the hub's signing key changed (pinned {pin[:16]}..., got {pub[:16]}...): refused")
        if SIGNER is None:
            notes.append("signature present but NOT verified: install `cryptography` on this computer")
        elif not SIGNER.verify(pub, canonical(man), got.get("signature") or ""):
            raise HubError("manifest signature does not verify: refused")
        else:
            verified = True
            if not pin:
                hub_dir.mkdir(parents=True, exist_ok=True)
                pin_f.write_text(pub)
                notes.append(f"pinned the hub's signing key {pub[:16]}...")
    else:
        if pin:
            raise HubError("the hub signed its manifest before and now does not: refused")
        notes.append(got.get("note") or UNSIGNED_NOTE)
    packs = [p for p in man.get("packs") or [] if HUB_ID.match(str(p.get("id", "")))]
    keep = {f"hub-{p['id']}" for p in packs}
    added = 0
    for p in packs:
        dest = skills / f"hub-{p['id']}"
        want = p.get("files") or {}
        if set(want) != learn.SKILL_FILES:
            notes.append(f"pack {p['id']}: file list is not a skill's, skipped")
            continue
        if dest.is_dir() and all((dest / f).is_file() and sha256((dest / f).read_bytes()) == h for f, h in want.items()):
            continue
        body = _json(c.get(f"/v1/packs/{p['id']}", headers=_headers(tok)))
        files = body.get("files") or {}
        bad = [f for f, h in want.items() if sha256(str(files.get(f, "")).encode("utf-8")) != h]
        if bad:
            raise HubError(f"pack {p['id']}: sha256 of {bad} does not match the manifest: refused")
        tmp = skills / f".in-hub-{p['id']}"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        for f in learn.SKILL_FILES:
            (tmp / f).write_bytes(files[f].encode("utf-8"))
        problems = learn.check_skill(tmp)
        if problems:
            shutil.rmtree(tmp, ignore_errors=True)
            notes.append(f"pack {p['id']}: refused by the local check: {problems[0]}")
            continue
        shutil.rmtree(dest, ignore_errors=True)
        tmp.replace(dest)
        added += 1
    removed = 0
    for d in skills.glob("hub-*") if skills.is_dir() else []:
        if d.is_dir() and d.name not in keep:
            shutil.rmtree(d, ignore_errors=True)
            removed += 1
    _write(hub_dir / "manifest.json", got)
    state = {"url": url, "last_pull": time.time(), "ok": True, "error": None, "packs": len(packs), "added": added,
             "removed": removed, "signed": bool(got.get("signed")), "verified": verified, "version": man.get("version"),
             "notes": notes}
    _write(hub_dir / "state.json", state)
    return state


def pull_if_due(url: str | None = None, st: Path | None = None, tok: str | None = None, every: float = PULL_EVERY) -> dict | None:
    """At most one pull a day. A failure is written to state.json (shown in the studio) and returned, never raised."""
    st = Path(st or store())
    url = url or os.environ.get("DECK_STUDIO_HUB_URL")
    if not url:
        return None
    prev = _read(st / "hub" / "state.json", {}) or {}
    if time.time() - (prev.get("last_try") or 0) < every:
        return None
    prev["last_try"] = time.time()
    _write(st / "hub" / "state.json", prev)
    try:
        state = pull(url, st, tok or token(st=st))
    except Exception as e:  # noqa: BLE001  (a hub that is down never stops the studio)
        state = {**prev, "url": url, "ok": False, "error": str(e)[:300]}
    state["last_try"] = prev["last_try"]
    _write(st / "hub" / "state.json", state)
    return state


def describe_state(s: dict) -> str:
    """One line for a person: when, how many packs, signed or not, and the error if there was one."""
    if not s:
        return "hub: never pulled"
    sig = "signed, verified" if s.get("verified") else ("signed, NOT verified" if s.get("signed") else "UNSIGNED")
    line = f"hub {s.get('url')}: {s.get('packs', 0)} pack(s), {sig}"
    if s.get("last_pull"):
        line += f", last pull {time.strftime('%Y-%m-%d %H:%M', time.localtime(s['last_pull']))}"
    if s.get("error"):
        line += f"; LAST PULL FAILED: {s['error']}"
    return line


# ---------------------------------------------------------------- what the deck call reads

def patterns(st: Path, pack: str | None = None, limit: int = 8) -> list[dict]:
    """Labelled page patterns from every installed skill, best first: high quality, then the style the
    requested pack asks for (huawei for the Huawei-like packs), then score. Low quality is left out, and the
    same structure seen twice counts once."""
    want = ("huawei" if pack in classify.STYLE["packs"] else "other") if pack else None
    seen, out = set(), []
    for f in sorted(Path(st, "skills").glob("*/patterns.json")):
        for s in (_read(f, {}) or {}).get("slides") or []:
            lab = s.get("labels")
            if not lab or lab.get("quality") == "low":
                continue
            fp = classify.slide_fingerprint(s)
            if fp in seen:
                continue
            seen.add(fp)
            out.append(s)
    rank = {"high": 0, "mid": 1}
    out.sort(key=lambda s: (rank.get(s["labels"]["quality"], 2), 0 if want is None or s["labels"].get("style") == want else 1,
                            -(s["labels"].get("score") or 0)))
    best, kinds = [], set()
    for s in out:                     # one pattern per page type first, so the list covers the deck
        if s.get("archetype") not in kinds:
            kinds.add(s.get("archetype"))
            best.append(s)
    return (best + [s for s in out if s not in best])[:limit]
