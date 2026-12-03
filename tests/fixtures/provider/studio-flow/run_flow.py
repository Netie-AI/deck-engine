"""Run the recorded studio session end to end: create a project, upload the fictional table, start (understand),
build with the user's answers (write, repairs), and sit the panel (review).

    DECK_STUDIO_PROVIDER=mock        python tests/fixtures/provider/studio-flow/run_flow.py   (replays this folder)
    DECK_STUDIO_PROVIDER=claude-cli  DECK_STUDIO_CLI_RECORD=out/cli-record  python .../run_flow.py   (your machine only)

The first line printed is the provider. With mock and DECK_STUDIO_MOCK_RECORD=<dir>, a request no fixture matches is
saved there and the run stops at that step, so a new step can be acted out and recorded. Prints one JSON summary.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))
os.environ.setdefault("DECK_STUDIO_PREWARM", "0")
os.environ.setdefault("DECK_STUDIO_ENV", "off")
if os.environ.get("DECK_STUDIO_PROVIDER") == "mock":
    os.environ.setdefault("DECK_STUDIO_MOCK_DIR", str(HERE))


def run(store: Path | None = None) -> dict:
    from fastapi.testclient import TestClient

    from deck_engine.studio import app as studio
    from deck_engine.studio import provider
    print(f"PROVIDER: {provider.kind()}", flush=True)
    studio.STORE = store or Path(tempfile.mkdtemp(prefix="studio-flow-"))
    c = TestClient(studio.create_app())
    req = json.loads((HERE / "inputs" / "request.json").read_text(encoding="utf-8"))
    out: dict = {"provider": provider.kind(), "steps": []}

    def wait(job: str) -> dict:
        for _ in range(1200):
            j = c.get(f"/api/jobs/{job}").json()
            if j["status"] != "running":
                return j
            time.sleep(0.25)
        raise SystemExit("a job did not finish")

    def step(name: str, j: dict) -> bool:
        out["steps"].append({"step": name, "status": j["status"], "error": j.get("error")})
        return j["status"] == "done"

    pid = c.post("/api/projects").json()["id"]
    for f in sorted((HERE / "inputs").iterdir()):
        if f.name != "request.json":
            r = c.post(f"/api/projects/{pid}/files?filename={f.name}", content=f.read_bytes())
            assert r.status_code == 200, r.text
    if not step("understand", wait(c.post(f"/api/projects/{pid}/start", json={"prompt": req["prompt"]}).json()["job"])):
        return out
    p = c.get(f"/api/projects/{pid}").json()
    out["questions"] = [q.get("id") for q in (p.get("understanding") or {}).get("questions") or []]
    if not step("build", wait(c.post(f"/api/projects/{pid}/build", json={"answers": req.get("answers") or {}, "best_of": 0}).json()["job"])):
        return out
    did = c.get(f"/api/projects/{pid}").json()["current"]
    d = c.get(f"/api/decks/{did}").json()
    out["deck"] = {k: d.get(k) for k in ("provider", "score", "fails", "warns", "notes", "title", "rounds")}
    out["deck"]["slides"] = [[s["layout"], s["title"]] for s in d["slides"]]
    if not step("panel", wait(c.post(f"/api/decks/{did}/panel").json()["job"])):
        return out
    pr = c.get(f"/api/decks/{did}").json().get("panel") or {}
    out["panel"] = {k: pr.get(k) for k in ("score", "verdict")}
    return out


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=1))
