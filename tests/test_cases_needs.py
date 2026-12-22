"""What the papers cannot answer becomes a request with a prompt; what comes back closes it. Invented data only."""
import io

from openpyxl import Workbook

from deck_engine.studio.cases import agree, desk, needs
from deck_engine.studio.cases import papers as P


def boq() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(["配置清单"])
    ws.append(["序号", "名称", "型号", "数量"])
    for r in ([1, "Contoso X9100 训练服务器", "X9100-A", 4], [2, "Contoso S800 存储", "S800", 1], [3, "Fabrikam GPU 服务器", "FB-G8", 2],
              [4, "400G 光模块", "QSFP-400G", 16], [5, "安装实施服务", "SVC-INST", 1]):
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_products_get_their_own_requests_and_services_do_not():
    k = P.kind("dtrb")
    d = P.digest(k, "示例项目 配置清单.xlsx", boq())
    s = agree.settle(k, [d], {})
    assert needs.items(k, s) == ["Contoso X9100 训练服务器", "Contoso S800 存储", "Fabrikam GPU 服务器"]
    r = {x["id"]: x for x in needs.build(k, s, [d])}
    assert "spec:Contoso S800 存储" in r and not any("光模块" in i or "安装" in i for i in r)
    assert "compliance" not in r                     # no third-party brand named in the papers
    w = {x["tool"]: x for x in r["spec:Contoso S800 存储"]["where"]}
    assert "Contoso S800 存储" in w["weknow"]["prompt"] and w["support"]["url"].startswith("https://www.bing.com/search?q=site%3Asupport.huawei.com")


def test_prompts_never_carry_the_customer_or_the_money():
    k = P.kind("dtrb")
    d = P.digest(k, "示例项目 配置清单.xlsx", boq())
    s = agree.settle(k, [d], {})
    s["fields"]["customer"] = {"show": "示例银行", "value": "示例银行"}
    s["fields"]["amount"] = {"show": "6M USD", "value": "6M USD"}
    text = needs.pack("示例", needs.build(k, s, [d]))
    assert "示例银行" not in text and "6M" not in text
    assert "```" in text and "还缺" in text


def test_a_document_brought_back_closes_its_request_and_is_no_project_fact(tmp_path):
    pid = desk.new_project(tmp_path, "示例", "dtrb")["id"]
    desk.add_file(tmp_path, pid, "示例项目 配置清单.xlsx", boq())
    v = desk.view(tmp_path, pid)
    spec = next(r for r in v["help"] if r["id"] == "spec:Contoso S800 存储")
    assert not spec["done"]
    desk.add_file(tmp_path, pid, "Contoso S800 datasheet.txt", "Contoso S800 规格\n典型功耗 1200 W，最大功耗 1800 W\n重量 60 kg\n项目总金额 99M USD".encode())
    v = desk.view(tmp_path, pid)
    spec = next(r for r in v["help"] if r["id"] == "spec:Contoso S800 存储")
    assert spec["done"] and spec["by"] == ["Contoso S800 datasheet.txt"]
    assert not next(r for r in v["help"] if r["id"] == "spec:Contoso X9100 训练服务器")["done"]     # same brand, other product
    assert not next(r for r in v["help"] if r["id"] == "eox:Contoso S800 存储")["done"]           # same product, other topic
    assert not any(f["id"] == "amount" and "99M" in f["show"] for f in v["fields"])     # a datasheet does not set the order's figures


def test_a_pasted_answer_becomes_a_paper(tmp_path):
    pid = desk.new_project(tmp_path, "示例", "dtrb")["id"]
    desk.add_file(tmp_path, pid, "示例项目 配置清单.xlsx", boq())
    got = desk.answer(tmp_path, pid, "risks", "1. 到货晚：提前两周确认物流。来源：示例案例库 v2", "weknow")
    assert got["role"] == "kb"
    v = desk.view(tmp_path, pid)
    done = {r["id"] for r in v["help"] if r["done"]}
    assert done == {"risks"}                         # one answer closes the request it answers, no other
    assert "同类项目的风险" not in desk.help_pack(tmp_path, pid)


def test_the_defence_asks_for_the_standard_and_a_good_example(tmp_path):
    pid = desk.new_project(tmp_path, "示例", "defence")["id"]
    desk.add_file(tmp_path, pid, "周报.txt", "工作周报\n姓名：示例员工\n岗位：示例工程师\n本周：完成 3 门考试".encode())
    ids = {r["id"] for r in desk.view(tmp_path, pid)["help"]}
    assert {"standard", "example", "scores", "form"} <= ids
