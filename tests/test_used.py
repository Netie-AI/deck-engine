"""Every result names the memories, papers and samples it used. Invented data."""
from tests.test_work import PAPER, done, web  # noqa: F401
from deck_engine.studio.work import memory as M
from deck_engine.studio import same


def test_a_deck_and_a_chat_answer_name_what_they_used(web, tmp_path):
    c = web
    ch = c.post("/api/work/chats").json()
    pid, cid = ch["pid"], ch["cid"]
    f = c.post(f"/api/same/projects/{pid}/files?filename=变更周报.md", content=PAPER.encode()).json()["added"][0]
    M.add(tmp_path, same._dir(tmp_path, "projects", pid), "how", "标题写结论")
    plan = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/say", json={"text": "帮我弄个ppt", "files": [f["id"]]}))
    out = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/go", json={"message": plan["id"], "change": {}}))
    r = next(x for x in c.get(f"/api/work/projects/{pid}/chats/{cid}").json()["runs"] if x["id"] == out["run"])
    kinds = {(x["kind"], x["name"]) for x in r["used"]}
    assert ("file", "变更周报.md") in kinds and any(x["kind"] == "memory" and x["name"] == "标题写结论" for x in r["used"])
    assert all(x.get("open") for x in r["used"])
    assert c.get(f"/api/same/projects/{pid}/files/{f['id']}").status_code == 200
    ans = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/say", json={"text": "有几单没有回退方案？", "files": []}))
    assert ans["used"] and any(x["kind"] == "file" for x in ans["used"]) and any(x["kind"] == "memory" for x in ans["used"])


def test_removing_a_memory_makes_the_file_again_without_it(web, tmp_path):
    c = web
    ch = c.post("/api/work/chats").json()
    pid, cid = ch["pid"], ch["cid"]
    f = c.post(f"/api/same/projects/{pid}/files?filename=变更周报.md", content=PAPER.encode()).json()["added"][0]
    mem = M.add(tmp_path, same._dir(tmp_path, "projects", pid), "how", "标题写结论")
    plan = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/say", json={"text": "帮我弄个ppt", "files": [f["id"]]}))
    out = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/go", json={"message": plan["id"], "change": {}}))
    nxt = done(c, c.post(f"/api/work/projects/{pid}/runs/{out['run']}/without", json={"kind": "memory", "id": mem["id"], "chat": cid}))
    r = next(x for x in c.get(f"/api/work/projects/{pid}").json()["runs"] if x["id"] == nxt["run"])
    assert nxt["run"] != out["run"] and not any(x["id"] == mem["id"] for x in r["used"])
    assert any(x["kind"] == "file" and x["id"] == f["id"] for x in r["used"])
    assert M.read(tmp_path, same._dir(tmp_path, "projects", pid))          # the line stays on the shelf; this file just left it out


def test_removing_a_paper_makes_the_file_again_without_it(web, tmp_path):
    from tests.test_suite import SECOND
    c = web
    ch = c.post("/api/work/chats").json()
    pid, cid = ch["pid"], ch["cid"]
    a = c.post(f"/api/same/projects/{pid}/files?filename=变更周报.md", content=PAPER.encode()).json()["added"][0]
    b = c.post(f"/api/same/projects/{pid}/files?filename=巡检周报.md", content=SECOND.encode()).json()["added"][0]
    plan = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/say", json={"text": "帮我弄个ppt", "files": [a["id"], b["id"]]}))
    out = done(c, c.post(f"/api/work/projects/{pid}/chats/{cid}/go", json={"message": plan["id"], "change": {}}))
    nxt = done(c, c.post(f"/api/work/projects/{pid}/runs/{out['run']}/without", json={"kind": "file", "id": b["id"], "chat": cid}))
    r = next(x for x in c.get(f"/api/work/projects/{pid}").json()["runs"] if x["id"] == nxt["run"])
    assert nxt["run"] != out["run"] and not any(x["id"] == b["id"] for x in r["used"])
    assert any(x["kind"] == "file" and x["id"] == a["id"] for x in r["used"])
    assert c.get(f"/api/same/projects/{pid}").json()["files"]                 # the paper stays in the project
