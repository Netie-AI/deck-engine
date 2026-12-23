"""Real decks from fictional papers through the front page's own code, then every page on designs of the knowledge base, twice.

    python battletest/designs.py out/designs        (needs a connected model; DECK_STUDIO_KB_STATE points at the redrawn pages)
"""
import json, random, shutil, sys, tempfile, time, traceback
from pathlib import Path
from deck_engine.studio import same
from deck_engine.studio.work import desk, hand
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
ROOT = Path(__file__).resolve().parents[1]; WORK = Path(tempfile.mkdtemp()); IN = WORK / "inputs"; shutil.copytree(ROOT / "examples" / "inputs", IN)
store = WORK / "store"; t0 = time.time()
log = lambda *a: print(round(time.time() - t0), *a, flush=True)
d = hand.designs(store); print("designs", len(d), "kb", sum(bool(t.get("polished")) for t in d), flush=True)
def keep(name, pid, rid):
    rd = store / "same" / "projects" / pid / "runs" / rid; to = out / name; shutil.rmtree(to, ignore_errors=True); to.mkdir()
    for f in [*rd.glob("p*.jpg"), rd / "spec.json", rd / "run.json", rd / "pages.json", *rd.glob("*.pptx")]:
        if f.is_file(): shutil.copyfile(f, to / f.name)
    r = json.loads((rd / "run.json").read_text())["report"]
    log("KEPT", name, {k: r.get(k) for k in ("ok", "pages", "score", "fails", "open")})
for key, folder, lang, want, seed in (("ops", "ops-review-zh", "zh", "用这些资料做一份11月运营月度汇报，给管理层看，要有结论、数据、问题和下一步", 2), ("prop", "proposal-en", "en", "Make a business proposal deck for the client's management from these files: problem, solution, cost, benefits, timeline, ask", 3)):
    try:
        pid = same.new_project(store, key, "")["id"]
        for f in sorted((IN / folder).iterdir()):
            if f.name != "README.md": same.add_file(store, pid, f.name, f)
        random.randrange = lambda *a, **k: seed
        b = {"kind": "", "sample": None, "like_run": None, "pages": None, "title": "", "about": "", "make": "deck", "way": "new", "lang": lang, "request": want}
        a = desk._make(store, pid, b, "", lambda m: log(key, m), None); keep(key + "-1-made", pid, a)
        for step in ("2-kb", "3-kb-again"):
            m = hand.redesign(store, pid, None, a, None, lambda m: log(key, m)); a = m["run"]; log(key, step, m["text"]); keep(f"{key}-{step}", pid, a)
            log("refs", [p.get("ref") for p in json.loads((store / "same/projects" / pid / "runs" / a / "pages.json").read_text())["pages"]])
    except Exception:
        traceback.print_exc()
log("ALL DONE")
