"""The examples: build them all, compare them with what they gave before, pack them for a demo.

Same files, same request, same date, no model: the workbook comes out byte for byte the same on any day. expected.json holds the
figures of every example; build() compares and names what moved. approve() writes it anew, after somebody looked."""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

from . import plan, resolve
from .examples import data as manpower

HERE = Path(__file__).resolve().parent / "examples"
ROOT = HERE.parent.parent.parent
EXPECTED = HERE / "expected.json"


def catalog() -> dict:
    return json.loads((HERE / "catalog.json").read_text("utf-8"))


def example(eid: str) -> dict:
    e = next((x for x in catalog()["examples"] if x["id"] == eid), None)
    if not e:
        raise KeyError(f"no example {eid}, there are {', '.join(x['id'] for x in catalog()['examples'])}")
    return e


def spec_of(e: dict) -> dict | None:
    return json.loads((HERE / e["spec"]).read_text("utf-8")) if e["kind"] == "spec" else None


def files_of(e: dict, folder) -> list[Path]:
    """The files of one example, written or copied into folder."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if e["files"] == "manpower":
        made = manpower.files(folder)
        keep = set(e.get("pick") or [p.name for p in made])
        for p in made:
            if p.name not in keep:
                p.unlink()
        return [p for p in made if p.name in keep]
    return [Path(shutil.copyfile(ROOT / f, folder / Path(f).name)) for f in e["files"]]


def figures(spec: dict, db) -> dict:
    """What the book says, small enough to read in a diff: tiles, checks, and one digest per table."""
    k = resolve.Book(json.loads(json.dumps(spec)), db)
    try:
        if k.errors:
            raise resolve.BookError(k.errors)
        near = lambda v: round(v, 4) + 0.0 if isinstance(v, float) else v
        tiles = {f"{s['name']} / {i['label']}": near(i["value"]) for s in k.sheets for b in s["blocks"] if b["type"] == "kpis" for i in b["items"]}
        tables = {t.id: [len(t.rows), hashlib.sha256(json.dumps([[near(t.value(i, c)) for c in t.order] for i in range(len(t.rows))], ensure_ascii=False).encode()).hexdigest()[:12]] for t in k.tables.values()}
        said = [f"{i['level']}: {i['title']}" for s in k.sheets for b in s["blocks"] if b["type"] == "findings" for i in b["items"]]
        return {"pages": [s["name"] for s in k.sheets], "tiles": tiles, "findings": said, "tables": tables, "checks": {c["name"]: [near(c["a"]), near(c["b"])] for c in k.checks}, "proved": k.proved}
    finally:
        k.close()


def differ(want, got, at="") -> list[str]:
    if isinstance(want, dict) and isinstance(got, dict):
        return [x for key in dict.fromkeys([*want, *got]) for x in (differ(want[key], got[key], f"{at}{key} > ") if key in want and key in got else [f"{at}{key}: {'gone' if key in want else 'new'}"])]
    return [] if want == got else [f"{at[:-3]}: was {want}, is {got}"]


def one(e: dict, out, check: bool = True, log=lambda t: None) -> dict:
    out = Path(out)
    shutil.rmtree(out, ignore_errors=True)
    files = files_of(e, out / "data")
    if e["kind"] == "spec":
        r = plan.rerun(spec_of(e), files, out, name=e["id"], check=check)
        db = out / "data.db"
    else:
        with tempfile.TemporaryDirectory() as td:
            seen = plan.look(files, e["prompt"], ask=None, today=catalog()["today"], root=td, log=log)
            r = plan.build(seen, out, e.get("answers") or {}, ask=None, name=e["id"], check=check, log=log)
            db = Path(shutil.copyfile(seen["db"], out / "data.db"))
        r["asked"] = [x["ask"] for x in seen["questions"]]
    r["figures"] = figures(json.loads((out / "spec.json").read_text("utf-8")), db)
    db.unlink(missing_ok=True)
    want = json.loads(EXPECTED.read_text("utf-8")).get(e["id"]) if EXPECTED.is_file() else None
    r["moved"] = ["expected.json has no figures for this example"] if want is None else differ(want, r["figures"])
    r["same"] = not r["moved"]
    return r


def build(out, only: list[str] | None = None, check: bool = True, log=lambda t: None) -> dict:
    return {e["id"]: one(e, Path(out) / e["id"], check, log) for e in catalog()["examples"] if not only or e["id"] in only}


def approve(done: dict) -> None:
    old = json.loads(EXPECTED.read_text("utf-8")) if EXPECTED.is_file() else {}
    EXPECTED.write_text(json.dumps({**old, **{k: r["figures"] for k, r in done.items()}}, ensure_ascii=False, indent=1) + "\n", "utf-8")


README = """表格和看板 演示包（数据全部虚构）

一、直接看成品（不用装东西）
  打开「成品」里任何一个文件夹：
  .xlsx 用 Excel 打开，黄底的格子能改，汇总跟着变
  .html 双击用浏览器打开，不用联网

二、现场做一遍（大约 5 分钟）
  1. 打开 DeckStudio.exe，或者在 deck-engine 文件夹里运行：python -m deck_engine studio --open
  2. 浏览器进入 http://127.0.0.1:8795/doc/workbook/
  3. 点「示例」里的任何一个，文件和要求自动放好
  4. 点「读文件，问清楚」，回答几句，点「开始做」
  也可以自己来：把「数据」文件夹里的文件拖进去，要求从「要求.txt」里复制

三、每个例子看什么
{shows}

四、怎么知道是对的
  每个数都是一条 SQL；每个公式和 SQL 逐格对，对不上不出表。
  重新生成并和上次逐项比：python -m doc_studio.workbook demo -o out/demo
  文件、要求、日期都一样，今天做和明年做结果一样。
{proof}
五、数据里故意埋的问题（人力那两个例子）
{truth}
"""


def pack(done: dict, path) -> Path:
    """The demo pack: data, requests, finished books, what to look at."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cat = {e["id"]: e for e in catalog()["examples"]}
    if bad := [k for k, r in done.items() if not (r["ok"] and r["same"])]:
        raise resolve.BookError([f"{k} is not what it was, nothing is packed: {'; '.join(done[k]['moved'][:3])}" for k in bad])
    t = manpower.truth()
    truth = [f"  需求表有两个人写了两遍：{'、'.join(t['double_names'])}，多算 {t['double']} 人月", f"  工号抄错：{t['wrong_id']['name']}，需求表 {t['wrong_id']['sheet']}，实际 {t['wrong_id']['real']}",
             f"  没有需求单却报工时：{'、'.join(t['absent'])}，{t['absent_pm']} 人月", f"  自己批自己：{'、'.join(t['self'])}", f"  一个月超时：{'、'.join(f'{a}（{m}）' for a, m in t['over'])}",
             f"  工时一直没审批：{t['waiting']}", f"  11 月实际 {t['november']} 人月，计划只有 {t['planned']}"]
    proof = "".join(f"  {k}：{r['formulas']} 个活公式，{r['proved']} 个和 SQL 对过" + (f"，LibreOffice 重算 {r['recalc']['same']} 个全部一致" if r["recalc"].get("recalculated") else "") + "\n" for k, r in done.items())
    shows = "\n".join(f"  {cat[k]['title']['zh']}（{k}）\n    {cat[k]['shows']['zh']}" for k in done)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        put = lambda name, b: z.writestr(zipfile.ZipInfo(f"演示包/{name}", (2026, 12, 8, 0, 0, 0)), b, zipfile.ZIP_DEFLATED)
        crlf = lambda s: ("\ufeff" + s.replace("\n", "\r\n")).encode("utf-8")
        put("先看我.txt", crlf(README.format(shows=shows, proof=proof, truth="\n".join(truth))))
        for k, r in done.items():
            title = cat[k]["title"]["zh"]
            for f in sorted((Path(r["xlsx"]).parent / "data").iterdir()):
                put(f"数据/{title}/{f.name}", f.read_bytes())
            put(f"数据/{title}/要求.txt", crlf(cat[k]["prompt"] + "\n"))
            put(f"成品/{title}/{title}.xlsx", Path(r["xlsx"]).read_bytes())
            put(f"成品/{title}/{title}.html", Path(r["html"]).read_bytes())
            put(f"成品/{title}/spec.json", Path(r["spec"]).read_bytes())
    return path
