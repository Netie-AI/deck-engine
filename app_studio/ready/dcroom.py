"""Data centre room: racks on the floor in 3D, power and cooling per rack, what is mounted, the site survey and its open points."""
from ._dsl import App

ABOUT = ("Racks in 3D, power per rack, mounted equipment and the site survey", "3D 机柜布局、单柜功率、上架设备和工勘记录")


def build(lang):
    a = App(lang, ("Data centre room", "机房布局与工勘"), ABOUT, accent="#0e7490", seed=21)
    L, r, c = a.L, a.r, a.c
    kinds = COMP, NETW, COOL, POW = [L("Compute", "计算柜"), L("Network", "网络柜"), L("Cooling", "列间空调"), L("Power", "配电柜")]
    PLAN, UP, LIVE = st = [L("Planned", "规划"), L("Installed", "已安装"), L("Live", "已上线")]
    OK, POINT, STOP = vs = [L("Fine", "符合"), L("To solve", "待整改"), L("Blocks the work", "阻塞")]
    areas = [L("Floor", "地面"), L("Power", "供电"), L("Cooling", "制冷"), L("Access", "运输通道"), L("Cabling", "布线")]
    racks, dev = [], []
    for row in range(2):
        for i in range(10):
            k = POW if i == 0 else NETW if i == 9 else COOL if i in (3, 6) else COMP
            w = .3 if k == COOL else .8 if k in (POW, NETW) else .6
            x = sum(q["w"] for q in racks if q["row"] == "AB"[row]) + 1.2
            racks.append({"code": f"{'AB'[row]}{i + 1:02d}", "row": "AB"[row], "kind": k, "x": round(x, 2), "y": 1.2 + row * 2.6, "w": w, "d": 1.2, "h": 2.2, "limit_kw": {COMP: 40, NETW: 8, COOL: 6, POW: 4}[k], "state": LIVE if row == 0 and i < 7 else UP if row == 0 else PLAN})
            if k == COMP:
                for u in range(a.pick([2, 3, 4, 5]) if row == 0 else a.pick([3, 4, 5])):
                    dev.append({"id": len(dev) + 1, "rack": racks[-1]["code"], "name": L("AI server", "AI 服务器"), "from_u": 3 + u * 8, "units": 7, "kw": 9.2 if u % 2 else 8.6, "serial": f"X{racks[-1]['code']}{u + 1}"})
            elif k == NETW:
                for u, n in enumerate([L("Core switch", "核心交换机"), L("Storage switch", "存储交换机"), L("Management switch", "管理交换机")]):
                    dev.append({"id": len(dev) + 1, "rack": racks[-1]["code"], "name": n, "from_u": 20 + u * 6, "units": 2, "kw": [2.1, 1.4, .3][u], "serial": f"N{racks[-1]['code']}{u + 1}"})
    dev.append({"id": len(dev) + 1, "rack": "B05", "name": L("Patch panel", "配线架"), "from_u": 5, "units": 1, "kw": 0, "serial": "PB05"})      # planned into units that are taken: the app finds it
    pts = [(0, ("Floor carries the full racks", "地面承重满足满配机柜"), ("kg per square metre", "公斤/平方米"), 1600, 1520, STOP, ("Spread the weight with steel plates", "加散力架")), (0, ("Raised floor height", "架空地板高度"), ("mm", "毫米"), 400, 450, OK, ("", "")),
           (1, ("Power that reaches the room", "进线总功率"), ("kW", "千瓦"), 640, 700, OK, ("", "")), (1, ("Two separate feeds", "双路独立供电"), ("feeds", "路"), 2, 1, STOP, ("Second feed from the riser", "从竖井引第二路")), (1, ("Earthing resistance", "接地电阻"), ("ohm", "欧姆"), 1, .6, OK, ("", "")),
           (2, ("Cooling water flow", "冷却水流量"), ("litres a minute", "升/分钟"), 900, 760, POINT, ("Second pump is on order", "第二台泵已下单")), (2, ("Room temperature", "室内温度"), ("degrees", "摄氏度"), 27, 24, OK, ("", "")),
           (3, ("Door height", "门高"), ("mm", "毫米"), 2300, 2100, POINT, ("Take the upper panel out", "拆门头板")), (3, ("Lift capacity", "电梯载重"), ("kg", "公斤"), 1500, 2000, OK, ("", "")), (4, ("Tray space overhead", "桥架剩余空间"), ("percent free", "剩余百分比"), 40, 55, OK, ("", ""))]
    sv = [{"id": i + 1, "area": areas[k], "point": L(*t), "unit": L(*u), "needed": n, "found": f, "verdict": v, "todo": L(*d), "owner": a.people[i % 4], "due": a.day(a.pick([-3, 4, 9, 16])) if v != OK else ""} for i, (k, t, u, n, f, v, d) in enumerate(pts)]
    num = lambda en, zh, **k: c("number", en, zh, req=1, **k)      # noqa: E731
    a.table("racks", ("Racks", "机柜"), ("rack", "机柜"), {"code": c("text", "Rack", "机柜", req=1), "row": c("text", "Row", "列", req=1), "kind": c("text", "Kind", "类型", o=kinds, d=COMP, req=1), "state": c("text", "State", "状态", o=st, d=PLAN, req=1), "limit_kw": num("Power limit (kW)", "功率上限（千瓦）", min=0),
            "x": num("Left edge (m)", "左边位置（米）"), "y": num("Front edge (m)", "前边位置（米）"), "w": num("Width (m)", "宽（米）", d=.6), "d": num("Depth (m)", "深（米）", d=1.2), "h": num("Height (m)", "高（米）", d=2.2)}, racks, key="code", title="code", sort="code")
    a.table("devices", ("Mounted equipment", "上架设备"), ("device", "设备"), {"id": c("integer", "No.", "编号"), "rack": c("text", "Rack", "机柜", ref="racks", req=1), "name": c("text", "Device", "设备", req=1), "from_u": c("integer", "Lowest unit", "起始 U 位", req=1, min=1, max=48), "units": c("integer", "Units high", "占用 U 数", req=1, min=1, d=1), "kw": c("number", "Power (kW)", "功率（千瓦）", req=1, min=0), "serial": c("text", "Serial", "序列号", uniq=1)}, dev, key="id", title="name", sort="rack")
    a.table("survey", ("Survey points", "工勘项"), ("survey point", "工勘项"), {"id": c("integer", "No.", "编号"), "area": c("text", "Area", "类别", o=areas, req=1), "point": c("text", "Point", "检查项", req=1), "needed": c("number", "Needed", "要求值"), "found": c("number", "Measured", "实测值"), "unit": c("text", "Unit", "单位"), "verdict": c("text", "Verdict", "结论", o=vs, d=POINT, req=1), "todo": c("text", "What to do", "整改措施", long=True), "owner": c("text", "Owner", "责任人", d="me"), "due": c("date", "Due", "期限")}, sv, key="id", title="point", sort="area")
    load = "SELECT r.code, r.row, r.kind, r.state, r.limit_kw, r.x, r.y, r.w, r.d, r.h, COALESCE(v.kw, 0) AS kw, COALESCE(v.used_u, 0) AS used_u FROM racks r LEFT JOIN (SELECT rack, SUM(kw) AS kw, SUM(units) AS used_u FROM devices GROUP BY rack) v ON v.rack = r.code"
    HOT, WARM, COOLR = L("Over the limit", "超过上限"), L("Nearly full", "接近上限"), L("Room left", "有余量")
    heat = f"CASE WHEN kw > limit_kw THEN '{HOT}' WHEN kw > 0.8 * limit_kw THEN '{WARM}' ELSE '{COOLR}' END"
    a.q("room", f"WITH q AS ({load}) SELECT COUNT(*) FILTER (WHERE kind = '{COMP}') AS racks, TOTAL(kw) AS kw, COUNT(*) FILTER (WHERE kw > limit_kw) AS over FROM q", "the room in one line", grain=[])
    a.q("pts", f"SELECT COUNT(*) FILTER (WHERE verdict = '{STOP}') AS blocking, COUNT(*) FILTER (WHERE verdict = '{POINT}') AS open_points FROM survey", "open survey points", grain=[])
    a.q("view", f"WITH q AS ({load}) SELECT code, x, y, w, d, h, kind, {heat} AS heat, code || '  ' || kind || '  ' || ROUND(kw, 1) || ' kW  ' || used_u || ' U' AS tip FROM q", "racks with their load")
    a.q("load_", f"WITH q AS ({load}) SELECT code, ROUND(kw, 1) AS kw, limit_kw FROM q WHERE kind = '{COMP}' ORDER BY kw DESC", "power per compute rack", grain=["code"])
    a.q("rows_", f"WITH q AS ({load}) SELECT row, COUNT(*) AS racks, ROUND(SUM(kw), 1) AS kw, SUM(used_u) AS used_u FROM q GROUP BY row ORDER BY row", "power per row", grain=["row"])
    a.q("todo", f"SELECT id, area, point, needed, found, unit, verdict, todo, owner, due FROM survey WHERE verdict <> '{OK}' ORDER BY verdict = '{STOP}' DESC, due", "what must be solved")
    a.q("clash", "SELECT p.id, p.rack, p.name || ' / ' || q.name AS devices, p.from_u AS first_unit, q.from_u AS second_unit FROM devices p JOIN devices q ON p.rack = q.rack AND p.id < q.id WHERE p.from_u < q.from_u + q.units AND q.from_u < p.from_u + p.units ORDER BY p.rack", "devices that need the same units")
    a.q("clashes", "SELECT COUNT(*) AS clashes FROM devices p JOIN devices q ON p.rack = q.rack AND p.id < q.id AND p.from_u < q.from_u + q.units AND q.from_u < p.from_u + p.units", "pairs of devices in the same units", grain=[])
    A, B = ("Room", "机房"), ("Site survey", "工勘")
    kc = {COMP: "c0", NETW: "c3", COOL: "c5", POW: "c2"}
    a.screen("room", "Room in 3D", "3D 机房", A, a.kpis(a.k("Compute racks", "计算柜数", "room", "racks"), a.k("Power of all equipment (kW)", "设备总功率（千瓦）", "room", "kw", "number"), a.k("Racks over their limit", "超功率机柜", "room", "over", good="down"), a.k("Devices in the same units", "U 位冲突", "clashes", "clashes", good="down"), a.k("Points that block the work", "阻塞项", "pts", "blocking", good="down")),
             a.w("space", ("The floor plan, by load", "按负荷看机柜"), query="view", label="code", tip="tip", color="heat", colors={HOT: "bad", WARM: "warn", COOLR: "good"}, link={"table": "racks", "key": "code"}, unit="m", height=500))
    a.screen("kinds", "By kind", "按类型看", A, a.w("space", ("What stands where", "哪里放什么"), query="view", label="code", tip="tip", color="kind", colors=kc, link={"table": "racks", "key": "code"}, unit="m", height=500))
    a.screen("load", "Power", "功率", A, a.w("chart", ("Power against the limit of the rack (kW)", "单柜功率与上限（千瓦）"), query="load_", chart="bullet", x="code", y="kw", target="limit_kw", target_label=("limit", "上限"), good="down", labels={"kw": ("Power", "功率")}, width=3), a.w("chart", ("Power per row (kW)", "每列功率（千瓦）"), query="rows_", chart="bar", x="row", y="kw", labels={"kw": ("Power", "功率")}, width=1))
    a.screen("racks", "Racks", "机柜", A, a.w("records", table="racks"))
    a.screen("devices", "Equipment", "上架设备", A, a.w("table", ("Two devices in the same units", "U 位冲突的设备"), query="clash", link={"table": "devices", "key": "id"}, columns=["rack", "devices", "first_unit", "second_unit"], labels={"devices": ("Devices", "设备"), "first_unit": ("First from unit", "先占 U 位"), "second_unit": ("Second from unit", "后占 U 位")}), a.w("records", table="devices"))
    a.screen("survey", "Open points", "待整改项", B, a.w("table", ("Solve these before the work starts", "开工前要解决"), query="todo", link={"table": "survey", "key": "id"}, columns=["area", "point", "needed", "found", "unit", "verdict", "todo", "due"]), a.w("board", ("All points", "全部工勘项"), table="survey", group="verdict", card=["area", "owner", "due"]))
    a.screen("points", "Survey sheet", "工勘表", B, a.w("records", table="survey"))
    a.check("no two racks stand on the same floor", "SELECT COUNT(*) = 0 AS ok FROM racks p JOIN racks q ON p.code < q.code WHERE p.x + 0.001 < q.x + q.w AND q.x + 0.001 < p.x + p.w AND p.y < q.y + q.d AND q.y < p.y + p.d")
    return a.done()
