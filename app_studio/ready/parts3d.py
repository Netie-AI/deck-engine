"""3D parts: a product built from boxes and cylinders, seen in 3D, saved as STL, with weight, cost and print jobs."""
from ._dsl import App

ABOUT = ("Design a product from simple shapes, see it in 3D, save STL, plan the prints", "用基本形体设计产品，3D 预览，导出 STL，安排打印")


def build(lang):
    a = App(lang, ("3D parts and printing", "3D 零件与打印"), ABOUT, accent="#4f46e5", seed=2)
    L, c = a.L, a.c
    sh = BOX, CYL = [L("Box", "长方体"), L("Cylinder", "圆柱")]
    D1, D2, D3 = ds = [L("Idea", "构思"), L("Ready to print", "可打印"), L("Proved", "已验证")]
    J1, J2, J3, J4 = js = [L("Waiting", "排队"), L("Printing", "打印中"), L("Good", "合格"), L("Failed", "失败")]
    mats = [{"name": "PLA", "density": 1.24, "per_kg": 24, "fill": .25}, {"name": "PETG", "density": 1.27, "per_kg": 29, "fill": .3}, {"name": "ASA", "density": 1.07, "per_kg": 38, "fill": .3}]
    pr = [{"id": 1, "name": L("Desk phone stand", "桌面手机支架"), "state": D3, "for_whom": L("Reception", "前台")}, {"id": 2, "name": L("Cable comb", "理线梳"), "state": D2, "for_whom": L("Rack team", "机柜组")}, {"id": 3, "name": L("Sensor box", "传感器盒"), "state": D1, "for_whom": L("Site survey", "工勘组")}]
    P = []

    def part(p, en, zh, shape, x, y, z, w, d, h, m="PLA"):
        P.append({"id": len(P) + 1, "product": p, "name": L(en, zh), "shape": shape, "x": x, "y": y, "z": z, "w": w, "d": d, "h": h, "material": m})
    part(1, "Foot", "底板", BOX, 0, 0, 0, 80, 90, 6); part(1, "Back", "靠背", BOX, 0, 70, 6, 80, 8, 86); part(1, "Lip", "挡边", BOX, 0, 8, 6, 80, 6, 12); part(1, "Left knob", "左旋钮", CYL, 8, 32, 6, 14, 14, 10); part(1, "Right knob", "右旋钮", CYL, 58, 32, 6, 14, 14, 10)      # noqa: E702
    part(2, "Bar", "横梁", BOX, 0, 0, 0, 120, 12, 8, "PETG")
    for i in range(7):
        part(2, f"Tooth {i + 1}", f"梳齿 {i + 1}", BOX, i * 18.5, 0, 8, 9, 12, 26, "PETG")
    part(3, "Tray", "盒体", BOX, 0, 0, 0, 70, 50, 22, "ASA"); part(3, "Lid", "盒盖", BOX, 2, 2, 22, 66, 46, 3, "ASA"); part(3, "Sensor eye", "传感器孔柱", CYL, 24, 14, 25, 22, 22, 8, "ASA"); part(3, "Post", "支柱", CYL, 4, 4, 25, 6, 6, 14, "ASA")      # noqa: E702
    jobs = [{"id": i + 1, "product": p, "printer": L("Printer ", "打印机 ") + "AB"[i % 2], "copies": n, "day": a.day(d), "hours": h, "state": s, "note": L(*t)} for i, (p, n, d, h, s, t) in enumerate([(1, 1, -24, 5.5, J4, ("Lip broke: turn the part on its back", "挡边断裂：改为背面朝下打印")), (1, 2, -21, 11, J3, ("", "")), (2, 4, -15, 6.4, J3, ("", "")), (2, 6, -6, 9.6, J3, ("", "")), (3, 1, -2, 3.8, J4, ("Lid too tight", "盒盖太紧")), (3, 1, 0, 3.8, J2, ("Lid half a millimetre smaller", "盒盖缩小半毫米")), (1, 4, 2, 22, J1, ("", ""))])]
    a.table("products", ("Products", "产品"), ("product", "产品"), {"id": c("integer", "No.", "编号"), "name": c("text", "Product", "产品", req=1, uniq=1), "state": c("text", "State", "阶段", o=ds, d=D1, req=1), "for_whom": c("text", "For whom", "给谁用")}, pr, key="id", title="name")
    a.table("materials", ("Materials", "材料"), ("material", "材料"), {"name": c("text", "Material", "材料", req=1), "density": c("number", "Grams per cubic centimetre", "密度（克/立方厘米）", req=1, min=0), "per_kg": c("money", "Price per kilogram", "每公斤价格", req=1, min=0), "fill": c("number", "Filled part of the inside", "填充比例", req=1, min=0, max=1)}, mats, key="name", title="name")
    mm = lambda en, zh, **k: c("number", en, zh, req=1, **k)      # noqa: E731
    a.table("parts", ("Shapes", "形体"), ("shape", "形体"), {"id": c("integer", "No.", "编号"), "product": c("integer", "Product", "产品", ref="products", req=1), "name": c("text", "Shape", "名称", req=1), "shape": c("text", "Form", "形状", o=sh, d=BOX, req=1), "material": c("text", "Material", "材料", ref="materials", req=1), "x": mm("Left (mm)", "左（毫米）", d=0), "y": mm("Front (mm)", "前（毫米）", d=0), "z": mm("Up (mm)", "离底（毫米）", d=0),
            "w": mm("Width (mm)", "宽（毫米）", min=.1), "d": mm("Depth (mm)", "深（毫米）", min=.1), "h": mm("Height (mm)", "高（毫米）", min=.1), "volume": c("number", "Volume of the block (cubic mm)", "外形体积（立方毫米）", calc="w * d * h")}, P, key="id", title="name", sort="product")
    a.table("prints", ("Print jobs", "打印任务"), ("print job", "打印任务"), {"id": c("integer", "No.", "编号"), "product": c("integer", "Product", "产品", ref="products", req=1), "printer": c("text", "Printer", "打印机", req=1), "copies": c("integer", "Copies", "份数", req=1, min=1, d=1), "day": c("date", "Day", "日期", d="today", req=1), "hours": c("number", "Hours", "小时", min=0), "state": c("text", "State", "状态", o=js, d=J1, req=1), "note": c("text", "What we learned", "经验", long=True)}, jobs, key="id", sort="day", sort_dir="desc")
    a.filter("product", "Product", "产品", options_sql="SELECT name FROM products ORDER BY id", partition=False, empty=L("The first one", "第一个"))
    who = "p.product = COALESCE((SELECT id FROM products WHERE name = :product), (SELECT MIN(id) FROM products))"
    grams = f"p.volume * CASE WHEN p.shape = '{CYL}' THEN 0.7854 ELSE 1 END / 1000.0 * m.density * m.fill"
    a.q("view", f"SELECT p.id, p.x, p.y, p.z, p.w, p.d, p.h, p.name, p.shape, p.material FROM parts p WHERE {who} ORDER BY p.id", "the shapes of one product")
    a.q("facts", f"SELECT COUNT(*) AS shapes, MAX(p.x + p.w) - MIN(p.x) AS wide, MAX(p.y + p.d) - MIN(p.y) AS deep, MAX(p.z + p.h) AS high, TOTAL({grams}) AS grams, TOTAL({grams} / 1000 * m.per_kg) AS cost FROM parts p JOIN materials m ON m.name = p.material WHERE {who}", "size, weight and material cost", grain=[])
    a.q("list_", f"SELECT p.id, p.name, p.shape, p.material, p.w, p.d, p.h, ROUND({grams}, 1) AS grams FROM parts p JOIN materials m ON m.name = p.material WHERE {who} ORDER BY p.id", "the shapes with their weight")
    a.q("done", f"SELECT q.name, COUNT(*) FILTER (WHERE j.state = '{J3}') AS good, COUNT(*) FILTER (WHERE j.state = '{J4}') AS failed FROM prints j JOIN products q ON q.id = j.product GROUP BY q.name ORDER BY good DESC", "prints that worked and failed", grain=["name"])
    a.q("cal", "SELECT j.id, j.day, q.name || ' x' || j.copies AS title, j.state FROM prints j JOIN products q ON q.id = j.product", "prints on the calendar")
    A, B = ("Design", "设计"), ("Printing", "打印")
    a.screen("view", "Model", "3D 模型", A, a.w("space", ("The product", "产品"), query="view", label="name", shape="shape", color="material", colors={"PLA": "c0", "PETG": "c1", "ASA": "c2"}, link={"table": "parts", "key": "id"}, unit="mm", stl=True, height=470),
             a.kpis(a.k("Width (mm)", "宽（毫米）", "facts", "wide", "number"), a.k("Depth (mm)", "深（毫米）", "facts", "deep", "number"), a.k("Height (mm)", "高（毫米）", "facts", "high", "number"), a.k("Weight (grams, about)", "重量（克，约）", "facts", "grams", "number", decimals=0), a.k("Material cost, about", "材料费，约", "facts", "cost", "money")),
             a.w("table", ("Click a shape to change its size", "点一个形体改尺寸"), query="list_", width=3, link={"table": "parts", "key": "id"}, labels={"grams": ("Grams", "克")}), a.w("form", ("Add a shape", "加一个形体"), table="parts", width=1, fields=["product", "name", "shape", "material", "x", "y", "z", "w", "d", "h"], submit=("Add it", "加上")), intro=("Pick a product above. Change a number and the model follows. Save STL opens in any slicer or CAD.", "上面选产品。改一个尺寸，模型马上跟着变。保存的 STL 可用切片软件或 CAD 打开。"))
    a.screen("shapes", "All shapes", "全部形体", A, a.w("records", table="parts"))
    a.screen("products", "Products", "产品", A, a.w("board", ("From idea to proved", "从构思到验证"), table="products", group="state", card=["for_whom"]))
    a.screen("materials", "Materials", "材料", A, a.w("records", table="materials"))
    a.screen("plan", "Print plan", "打印计划", B, a.w("calendar", query="cal", date="day", title_col="title", color="state", colors={J3: "good", J4: "bad", J2: "warn", J1: "c0"}, link={"table": "prints", "key": "id"}, add="prints", add_date="day"))
    a.screen("prints", "Print jobs", "打印任务", B, a.w("chart", ("What worked and what did not", "成功与失败"), query="done", chart="bar", x="name", y=["good", "failed"], labels={"good": ("Good", "合格"), "failed": ("Failed", "失败")}, width=4), a.w("records", table="prints"))
    a.check("every shape has a size", "SELECT COUNT(*) = 0 AS ok FROM parts WHERE w <= 0 OR d <= 0 OR h <= 0")
    return a.done()
