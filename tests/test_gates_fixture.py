"""Hand-written fictional intake catalog for the gates tests. Projects, people and figures are made
up (example data, not real). Other gates test files import build() from here."""
import hashlib
import json
from datetime import date, timedelta

import pytest

TODAY = date(2026, 12, 7)
PROJECT = "DEMO-001"

# masked text per artifact: every draft check of every gate passes on these
TEXTS = {
    "sow": "# Example SOW (fictional)\n范围: 安装 8 台示例服务器\n不在范围: 操作系统安装\n",
    "boq": "| 物料 | 数量 |\n| 示例服务器 | 8 |\n设备总数: 8\n第三方部件: 网卡 (客供)\n",
    "dtrb_pack": ("# 示例评审材料 (虚构)\n设备总数: 8\n不在范围: 操作系统\n验收用例: 上电, 告警, BMC\n"
                  "备件策略: 现场 2 套\n告警: 客户网管监控 (SNMP)\n维保自全部硬件到货后起算\n"),
    "site_survey": "# 工勘 (示例)\n机房供电上限 15 kW, 预计功耗 9.6 kW\n",
    "delivery_plan": "RACI: 华为 | 客户 | 分包商\n到货: 2027-01-10\n安装: 2027-01-20\n验收: 2027-02-15\n",
    "risk_register": "| 风险 | 责任人 | 关闭日期 |\n| 备件到货慢 | 示例甲 | 2027-01-05 |\n",
    "design": "# HLD (示例)\n告警通过 SNMP 上报网管\n",
    "meeting_minutes": "# 评审纪要 (示例)\n结论: 带条件通过\n",
    "acceptance": "# 验收报告 (示例)\n客户代表签字: [name]\n维保自验收签署之日起算\n",
    "weekly_report": "# 周报 (示例)\n本周: 到货\n下周计划: 安装\n",
    "work_log": "# 作业记录 (示例)\n12-05 上架 4 台\n",
}
CONFIRM_KEYS = ("customer agreed acceptance criteria", "customer signed acceptance")


def rid(project: str, artifact: str, salt: str = "") -> str:
    return hashlib.sha256(f"{project}/{artifact}/{salt}".encode()).hexdigest()[:16]


def write_record(store, project, artifact, text=None, *, status="filed", days_old=2, salt="", ask=None, file=None):
    """Append one catalog line (and its masked text when given). Returns the record."""
    i = rid(project, artifact, salt)
    rec = {"id": i, "file": file or f"{project}-{artifact}{salt}.docx",
           "received": f"{(TODAY - timedelta(days=days_old)).isoformat()}T09:00:00+08:00",
           "uploader": None, "region": None, "dept": None, "team": None, "role": None, "doc_type": artifact,
           "artifact": artifact, "confidence": 0.9 if status != "ask" else 0.4, "project": project, "task": None,
           "text": f"intake/text/{i}.md", "ocr": {"tier": 0, "pages": 0, "low_conf_pages": []}, "masked": {},
           "secrecy": "internal", "status": status, "ask": ask}
    d = store / "intake" / "text"
    d.mkdir(parents=True, exist_ok=True)
    if text is not None:
        (d / f"{i}.md").write_text(text, encoding="utf-8")
    with (store / "intake" / "catalog.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def build(store, project=PROJECT, skip=(), confirm=True, texts=None):
    t = dict(TEXTS, **(texts or {}))
    for a, body in t.items():
        if a not in skip:
            write_record(store, project, a, body)
    if confirm:
        from gates import evaluate as E
        for k in CONFIRM_KEYS:
            E.confirm(project, k, by="example reviewer")


def drop_artifact(store, project, artifact):
    """Rewrite the catalog without one artifact (the 'break' step)."""
    p = store / "intake" / "catalog.jsonl"
    lines = [ln for ln in p.read_text(encoding="utf-8").splitlines()
             if not (json.loads(ln).get("project") == project and json.loads(ln).get("artifact") == artifact)]
    p.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


@pytest.fixture
def store(tmp_path, monkeypatch):
    s = tmp_path / "store"
    s.mkdir()
    monkeypatch.setenv("DECK_STUDIO_STORE", str(s))
    monkeypatch.delenv("GATES_MODEL_PROVIDERS", raising=False)
    return s


def test_fixture_writes_catalog(store):
    build(store)
    from gates import catalog as C
    recs = C.records(PROJECT)
    assert {r["artifact"] for r in recs} == set(TEXTS)
    assert all(C.text_lines(r) for r in recs)
