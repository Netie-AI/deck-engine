"""Template lane: contribute -> check -> hub -> pull -> house style (studio/hub.py, studio/hub_server.py).
Every deck here is built in the test with fictional content."""
import hashlib
import hmac
import json
import shutil

import pytest
from fastapi.testclient import TestClient

from deck_engine.studio import hub, hub_server, learn, library

from test_classify import RED, YAHEI, TITLE, bad_page, build, good_cards

WORDS = ("Three moves", "fictional plan", "Owner named", "Budget held", "crowded")


@pytest.fixture
def pptx(tmp_path):
    p = tmp_path / "team-review.pptx"
    p.write_bytes(build([[(*TITLE, "Fictional cover", 40, RED, YAHEI, None)], good_cards(), bad_page(),
                         good_cards("1F4E9E", "Arial")]))
    return p


@pytest.fixture
def store(tmp_path, monkeypatch):
    st = tmp_path / "store"
    monkeypatch.setenv("DECK_STUDIO_STORE", str(st))
    monkeypatch.setenv("DECK_STUDIO_PPT_RENDER", "0")       # geometry only: fast, and the same on every computer
    for k in ("DECK_STUDIO_HUB_URL", "DECK_STUDIO_HUB_TOKEN", "DECK_STUDIO_HUB_PUBKEY"):
        monkeypatch.delenv(k, raising=False)
    return st


class FakeSigner:
    """Stands in for ed25519 where `cryptography` is not installed, so the signing plumbing is always tested."""
    name = "fake"

    def new_key(self):
        return b"k" * 32

    def public(self, priv):
        return priv.hex()

    def sign(self, priv, data):
        return hmac.new(priv, data, hashlib.sha256).hexdigest()

    def verify(self, pub, data, sig):
        return hmac.compare_digest(self.sign(bytes.fromhex(pub), data), sig)


SIGNERS = ["fake"] + (["ed25519"] if hub._signer() else [])


def _contrib(pptx, store):
    rep = hub.contribute(pptx, store)
    assert rep["ok"], rep["problems"]
    return rep, store / "contrib" / rep["id"] / "skill"


# ---------------------------------------------------------------- contribute and the gate

def test_contribute_labels_every_slide_and_exports_no_words(pptx, store):
    rep, sk = _contrib(pptx, store)
    assert len(rep["slides"]) == 4 and rep["note"]           # no pictures: said, not silent
    assert [r["labels"]["quality"] for r in rep["slides"]][1:3] == ["high", "low"]
    assert sorted(p.name for p in sk.iterdir()) == sorted(learn.SKILL_FILES)
    text = "".join(p.read_text(encoding="utf-8") for p in sk.iterdir())
    for w in WORDS + ("team-review",):
        assert w not in text, w
    pat = json.loads((sk / "patterns.json").read_text(encoding="utf-8"))
    assert all(set(s["labels"]) == {"quality", "style", "density", "score"} for s in pat["slides"])
    assert learn.check_skill(sk) == []
    local = json.loads((store / "contrib" / rep["id"] / "report.json").read_text(encoding="utf-8"))
    assert local["source"] == "team-review.pptx" and local["slides"][0]["signals"]   # kept on this computer only


@pytest.mark.parametrize("where,break_it,reason", [
    ("patterns.json", lambda o: o["slides"][0]["labels"].update(quality="Revenue up"), "text a skill must not carry"),
    ("patterns.json", lambda o: o["slides"][0].update(title="Regional sales grew"), "keys a skill does not carry"),
    ("patterns.json", lambda o: o["slides"][0].update(words="120"), "text a skill must not carry"),       # number as text
    ("patterns.json", lambda o: o["slides"][0].update(words=4200000), "numbers too large"),               # a figure, not a count
    ("patterns.json", lambda o: o["slides"][0]["elements"][0].update(fill="data:image/png;base64,iVBORw0KGgo="), "picture"),
    ("style.json", lambda o: o.update(pack="Example Co Q3"), "text a skill must not carry"),
    ("style.json", lambda o: o.update(fonts=["2024"]), "text a skill must not carry"),
    ("patterns.json", lambda o: o["slides"][0]["labels"].update(style=True), "text a skill must not carry"),
    # positions: an allowed key in the wrong place, a free slug, an ID in a font, a broken element
    ("style.json", lambda o: o.update(pack="example-co-bintan-dc"), "text a skill must not carry"),
    ("patterns.json", lambda o: o["slides"][0].update(fonts=["Example Co contract signed"] * 50), "keys a skill does not carry"),
    ("patterns.json", lambda o: o["slides"][0]["labels"].update(pack="consult"), "keys a skill does not carry"),
    ("patterns.json", lambda o: o["slides"][0].update(n=[69, 120, 97, 109, 112, 108, 101]), "text a skill must not carry"),
    ("style.json", lambda o: o["fonts"].append("S1234567D"), "text a skill must not carry"),
    ("style.json", lambda o: o["fonts"].append("+65 91234567"), "text a skill must not carry"),
    ("patterns.json", lambda o: o["slides"][0]["elements"][0].pop("box"), "text a skill must not carry"),
])
def test_the_gate_refuses_words_numbers_as_text_and_pictures(pptx, store, tmp_path, where, break_it, reason):
    _, sk = _contrib(pptx, store)
    bad = tmp_path / "bad"
    shutil.copytree(sk, bad)
    o = json.loads((bad / where).read_text(encoding="utf-8"))
    break_it(o)
    (bad / where).write_text(json.dumps(o), encoding="utf-8")
    problems = learn.check_skill(bad)
    assert problems and any(reason in p for p in problems), problems


def test_skill_md_must_be_the_generated_one(pptx, store, tmp_path):
    _, sk = _contrib(pptx, store)
    bad = tmp_path / "md"
    shutil.copytree(sk, bad)
    md = (bad / "SKILL.md").read_text(encoding="utf-8")
    assert learn.check_skill(bad) == []                                        # passes as generated
    (bad / "SKILL.md").write_text(md.replace("# Contrib", "# Example Co regional sales review"), encoding="utf-8")
    assert any("SKILL.md" in p for p in learn.check_skill(bad))                # one edited line fails
    (bad / "SKILL.md").write_text(md + "\nNorth grew 120 percent.\n", encoding="utf-8")
    assert any("SKILL.md" in p for p in learn.check_skill(bad))                # an added line fails
    (bad / "SKILL.md").write_text(md.replace("name: contrib-", "name: Sales Review "), encoding="utf-8")
    assert any("SKILL.md" in p for p in learn.check_skill(bad))                # a name that is not a slug fails
    (bad / "SKILL.md").write_text(md, encoding="utf-8")
    assert learn.check_skill(bad) == []                                        # restored: passes again


# ---------------------------------------------------------------- the hub

@pytest.fixture
def hubapp(tmp_path, monkeypatch):
    def make(signer="fake", public_read=False):
        monkeypatch.setattr(hub, "SIGNER", None if signer is None else FakeSigner() if signer == "fake" else hub.Ed25519())
        root = tmp_path / f"hub-{signer}"
        return root, TestClient(hub_server.create_app(root, public_read))
    return make


def test_upload_needs_a_token_is_checked_deduped_and_withdrawn_only_by_its_owner(pptx, store, hubapp, tmp_path):
    root, c = hubapp()
    kim, lee = hub_server.token_add(root, "kim"), hub_server.token_add(root, "lee")
    assert kim not in (root / "tokens.json").read_text()                      # only the hash is kept
    rep, sk = _contrib(pptx, store)
    files = hub.skill_files(sk)
    assert c.post("/v1/packs", json={"files": files}).status_code == 401
    assert c.post("/v1/packs", json={"files": files}, headers={"Authorization": "Bearer nope"}).status_code == 401
    assert c.get("/v1/manifest").status_code == 401                            # reads need a token by default
    res = hub.upload(rep["id"], "http://hub", kim, store, client=c)
    pid = res["id"]
    assert res["version"] == 1 and res["labels"]["quality"]["high"] >= 1
    again = c.post("/v1/packs", json={"files": files}, headers={"Authorization": f"Bearer {lee}"})
    assert again.status_code == 409 and again.json()["id"] == pid             # same structure from anyone: one pack
    worded = dict(files, **{"patterns.json": files["patterns.json"].replace('"cover"', '"Example Co cover"', 1)})
    r = c.post("/v1/packs", json={"files": worded}, headers={"Authorization": f"Bearer {kim}"})
    assert r.status_code == 422 and "text a skill must not carry" in r.json()["error"]
    unlabelled = json.loads(files["patterns.json"])
    for s in unlabelled["slides"]:
        s.pop("labels")
    r = c.post("/v1/packs", json={"files": dict(files, **{"patterns.json": json.dumps(unlabelled)})}, headers={"Authorization": f"Bearer {kim}"})
    assert r.status_code == 422 and "labels" in r.json()["error"]
    big = dict(files, **{"SKILL.md": "x" * (hub_server.MAX_BYTES + 10)})
    assert c.post("/v1/packs", json={"files": big}, headers={"Authorization": f"Bearer {kim}"}).status_code == 413
    stored = (root / "packs" / pid / "SKILL.md").read_text(encoding="utf-8")
    assert f"name: hub-{pid}" in stored                                        # the hub writes its own SKILL.md
    assert c.delete(f"/v1/packs/{pid}", headers={"Authorization": f"Bearer {lee}"}).status_code == 403
    assert c.delete(f"/v1/packs/{pid}", headers={"Authorization": f"Bearer {kim}"}).json()["withdrawn"]
    assert c.get(f"/v1/packs/{pid}", headers={"Authorization": f"Bearer {kim}"}).status_code == 404
    assert hub_server.token_revoke(root, "kim") == 1
    assert c.get("/v1/manifest", headers={"Authorization": f"Bearer {kim}"}).status_code == 401


@pytest.mark.parametrize("signer", SIGNERS)
def test_pull_verifies_installs_and_removes_withdrawn_packs(pptx, store, hubapp, signer):
    root, c = hubapp(signer)
    tok = hub_server.token_add(root, "kim")
    rep, _ = _contrib(pptx, store)
    pid = hub.upload(rep["id"], "http://hub", tok, store, client=c)["id"]
    state = hub.pull("http://hub", store, tok, client=c)
    assert state["signed"] and state["verified"] and state["packs"] == 1 and state["added"] == 1
    inst = store / "skills" / f"hub-{pid}"
    assert learn.check_skill(inst) == [] and (store / "hub" / "manifest.json").is_file()
    assert (store / "hub" / "pubkey").is_file()                                # pinned on first pull
    assert hub.pull("http://hub", store, tok, client=c)["added"] == 0          # nothing new: nothing fetched
    c.delete(f"/v1/packs/{pid}", headers={"Authorization": f"Bearer {tok}"})
    state = hub.pull("http://hub", store, tok, client=c)
    assert state["removed"] == 1 and not inst.exists()


@pytest.mark.parametrize("signer", SIGNERS)
def test_a_tampered_manifest_or_a_changed_key_is_refused(pptx, store, hubapp, monkeypatch, signer):
    root, c = hubapp(signer)
    tok = hub_server.token_add(root, "kim")
    rep, _ = _contrib(pptx, store)
    pid = hub.upload(rep["id"], "http://hub", tok, store, client=c)["id"]
    real = hub_server.signed_manifest

    def tampered(r):
        m = real(r)
        m["manifest"]["packs"][0]["contributor"] = "mallory"
        return m
    monkeypatch.setattr(hub_server, "signed_manifest", tampered)
    with pytest.raises(hub.HubError, match="signature does not verify"):
        hub.pull("http://hub", store, tok, client=c)
    assert not (store / "skills" / f"hub-{pid}").exists()                      # nothing installed from it
    monkeypatch.setattr(hub_server, "signed_manifest", real)
    hub.pull("http://hub", store, tok, client=c)
    (store / "hub" / "pubkey").write_text("00" * 32)                           # another key pinned before
    with pytest.raises(hub.HubError, match="signing key changed"):
        hub.pull("http://hub", store, tok, client=c)


def test_a_file_that_does_not_match_its_sha256_is_refused(pptx, store, hubapp):
    root, c = hubapp()
    tok = hub_server.token_add(root, "kim")
    rep, _ = _contrib(pptx, store)
    pid = hub.upload(rep["id"], "http://hub", tok, store, client=c)["id"]
    f = root / "packs" / pid / "style.json"
    f.write_text(f.read_text(encoding="utf-8").replace('"en"', '"zh"'), encoding="utf-8")   # changed on disk after signing
    with pytest.raises(hub.HubError, match="sha256"):
        hub.pull("http://hub", store, tok, client=c)


def test_unsigned_is_said_in_the_manifest_and_by_the_client(pptx, store, hubapp, capsys):
    root, c = hubapp(None, public_read=True)
    tok = hub_server.token_add(root, "kim")
    rep, _ = _contrib(pptx, store)
    hub.upload(rep["id"], "http://hub", tok, store, client=c)
    got = c.get("/v1/manifest").json()                                         # public read: no token
    assert got["signed"] is False and got["manifest"]["signing"] == "unsigned" and "UNSIGNED" in got["note"]
    state = hub.pull("http://hub", store, None, client=c)
    assert not state["signed"] and any("UNSIGNED" in n for n in state["notes"])
    assert "UNSIGNED" in hub.describe_state(state)
    (store / "hub" / "pubkey").write_text("ab" * 32)                           # it was signed before: now refused
    with pytest.raises(hub.HubError, match="signed its manifest before"):
        hub.pull("http://hub", store, None, client=c)


def test_daily_pull_records_a_failure_and_never_raises(store, monkeypatch):
    def down(*a, **k):
        raise hub.HubError("hub said 502: tunnel down")
    monkeypatch.setattr(hub, "pull", down)
    s = hub.pull_if_due("http://hub.invalid", store, "t")
    assert s["ok"] is False and "tunnel down" in s["error"]
    assert hub.pull_if_due("http://hub.invalid", store, "t") is None           # tried today: not again
    assert "LAST PULL FAILED" in hub.describe_state(hub.status(store))
    assert hub.pull_if_due(None, store) is None                                 # no hub set: nothing happens


def test_house_style_prefers_high_quality_pages_in_the_requested_style(store):
    def pack(name, slides):
        d = store / "skills" / name
        d.mkdir(parents=True)
        (d / "patterns.json").write_text(json.dumps({"slides": slides}), encoding="utf-8")
    el = lambda x: [{"kind": "text", "box": [x, 0.3, 0.25, 0.4], "px": [30]}]   # noqa: E731
    lab = lambda q, s, sc: {"quality": q, "style": s, "density": "mid", "score": sc}   # noqa: E731
    pack("hub-aaaaaaaaaaaaaaaa", [{"archetype": "cards", "words": 60, "elements": el(0.1), "labels": lab("mid", "huawei", 70)},
                                  {"archetype": "cards", "words": 60, "elements": el(0.2), "labels": lab("high", "other", 95)},
                                  {"archetype": "cards", "words": 60, "elements": el(0.3), "labels": lab("high", "huawei", 85)},
                                  {"archetype": "table", "words": 60, "elements": el(0.4), "labels": lab("low", "huawei", 30)},
                                  {"archetype": "cards", "words": 60, "elements": el(0.3), "labels": lab("high", "huawei", 85)}])
    red = hub.patterns(store, "huawei-red")
    assert red[0]["labels"] == lab("high", "huawei", 85)                       # high and matching first
    assert [s["labels"]["score"] for s in red] == [85, 95, 70]                 # low left out, the duplicate counted once
    assert hub.patterns(store, "consult")[0]["labels"]["style"] == "other"
    t = library.text(store, "huawei-red")
    assert "Page patterns from shared templates" in t and "cards:" in t and "table" not in t


# ---------------------------------------------------------------- the studio and the command line

def test_studio_contribute_shows_labels_then_uploads(pptx, store, hubapp, tmp_path, monkeypatch, policy):
    from deck_engine.studio import app as studio
    root, hc = hubapp()
    (store / "hub").mkdir(parents=True)
    (store / "hub" / "token").write_text(hub_server.token_add(root, "kim"))
    monkeypatch.setenv("DECK_STUDIO_PREWARM", "0")
    monkeypatch.setattr(studio, "STORE", store)
    monkeypatch.setattr(hub, "_client", lambda url, client=None: hc)
    c = TestClient(studio.create_app())
    s = c.get("/api/hub/status").json()
    assert s["line"].startswith("hub: not set") and s["token"] is True and s["contrib"] == []
    assert c.post("/api/hub/contribute?filename=x.pdf", content=b"%PDF").status_code == 422
    r = c.post("/api/hub/contribute?filename=team-review.pptx", content=pptx.read_bytes()).json()
    assert r["ok"] and [x["quality"] for x in r["slides"]][1:3] == ["high", "low"] and r["slides"][0]["archetype"] == "cover"
    assert c.post(f"/api/hub/contrib/{r['id']}/upload").status_code == 422      # no hub URL yet: said
    monkeypatch.setenv("DECK_STUDIO_HUB_URL", "http://hub")
    up = c.post(f"/api/hub/contrib/{r['id']}/upload").json()
    assert up["id"] and up["version"] == 1
    s = c.post("/api/hub/pull").json()
    assert s["packs"] == 1 and s["installed"] == 1 and s["signed"] and "signed, verified" in s["line"]
    assert s["contrib"][0]["uploaded"]["id"] == up["id"]


def test_cli_token_contribute_and_pull(pptx, store, hubapp, tmp_path, monkeypatch, capsys):
    from deck_engine.__main__ import main
    root, hc = hubapp()
    assert main(["hub", "token", "add", "--root", str(root), "--alias", "kim"]) == 0
    tok = capsys.readouterr().out.strip().splitlines()[-1]
    assert tok.startswith("dsh_")
    tf = tmp_path / "tok"
    tf.write_text(tok)
    monkeypatch.setattr(hub, "_client", lambda url, client=None: hc)
    assert main(["contribute", str(pptx), "--no-pictures", "--upload", "--hub", "http://hub", "--token-file", str(tf)]) == 0
    out = capsys.readouterr().out
    assert "quality high" in out and "quality low" in out and "uploaded as hub pack" in out and tok not in out
    assert main(["hub", "pull", "--url", "http://hub", "--token-file", str(tf)]) == 0
    out = capsys.readouterr().out
    assert "1 pack(s), signed, verified" in out and "1 added" in out and tok not in out
    assert main(["hub", "token", "add", "--root", str(root), "--alias", "Bad Name"]) == 2
