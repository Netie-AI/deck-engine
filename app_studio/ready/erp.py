"""ERP: orders, stock, buying, invoices, money, in one app. An order ships (stock goes down) and becomes an invoice in one click."""
from ._dsl import App

ABOUT = ("Orders, stock, buying, invoices and profit in one system", "订单、库存、采购、开票和利润，一个系统管完")


def build(lang):
    a = App(lang, ("ERP: sales, stock and money", "ERP：销售、库存与财务"), ABOUT)
    L, r = a.L, a.r
    QUOTE, CONF, SHIP, CLOSED, CANC = so = [L("Quote", "报价"), L("Confirmed", "已确认"), L("Shipped", "已发货"), L("Closed", "已完成"), L("Cancelled", "已取消")]
    DRAFT, SENT, RECV, PCANC = po = [L("Draft", "草稿"), L("Sent", "已下单"), L("Received", "已收货"), L("Cancelled", "已取消")]
    IN, OUT, COUNT = mk = [L("Receipt", "收货"), L("Shipment", "发货"), L("Count", "盘点")]
    OPEN, VOID = inv = [L("Issued", "已开票"), L("Void", "作废")]
    cats = [L("Racks", "机柜"), L("Power", "配电"), L("Cooling", "制冷"), L("Cabling", "布线")]
    pay = [L("Bank transfer", "银行转账"), L("Card", "刷卡"), L("Cheque", "支票")]
    cost_c = [L("Rent", "房租"), L("Salaries", "工资"), L("Freight", "运费"), L("Software", "软件")]
    names = [("Rack 42U", "机柜 42U", 0, 620), ("Rack 48U", "机柜 48U", 0, 760), ("Blanking panel", "盲板", 0, 9), ("Shelf, vented", "通风托盘", 0, 38), ("PDU, basic", "基础 PDU", 1, 140), ("PDU, metered", "计量 PDU", 1, 310),
             ("UPS module", "UPS 模块", 1, 2150), ("Breaker", "断路器", 1, 46), ("In-row cooler", "列间空调", 2, 5400), ("Fan tray", "风扇盘", 2, 120), ("Cold plate kit", "冷板套件", 2, 880), ("Air filter", "滤网", 2, 22),
             ("Fibre trunk", "主干光缆", 3, 210), ("Patch cord", "跳线", 3, 7), ("Cable tray", "线缆桥架", 3, 64), ("Label kit", "标签套件", 3, 15)]
    suppliers = [{"id": i + 1, "name": L(*n), "city": a.pick(a.cities), "lead_days": 7 + 5 * i} for i, n in enumerate(
        [("Kestrel Metalworks", "红隼金工"), ("Volt and Vale", "伏谷电气"), ("Blue Coil Cooling", "蓝盘制冷"), ("Fibrelane", "纤路通信"), ("Basalt Supplies", "玄武物资")])]
    bins, products = [], []
    for i, (en, zh, c, cost) in enumerate(names):
        aisle, slot, lv = i // 8, i % 4, (i // 4) % 2
        bins.append({"code": f"{'AB'[aisle]}{slot + 1}-{lv + 1}", "x": slot * 1.5, "y": aisle * 3.4, "z": lv * 1.25, "w": 1.35, "d": 1.1, "h": 1.05})
        products.append({"sku": f"P-{1001 + i}", "name": L(en, zh), "category": cats[c], "cost": cost, "price": round(cost * (1.35 + .05 * (i % 4)), 2), "reorder": 40 if cost < 50 else 12 if cost < 900 else 4,
                         "supplier_id": i % 5 + 1, "bin": bins[-1]["code"]})
    customers = [{"id": i + 1, "name": n, "city": a.pick(a.cities), "terms": a.pick([14, 30, 30, 45]), "owner": a.people[i % 4]} for i, n in enumerate(a.firms[:7])]
    orders, ol, invoices, il, pays, moves = [], [], [], [], [], []
    sold = {p["sku"]: 0 for p in products}
    for i in range(64):
        day = -358 + int(i * 5.6)
        st = CANC if i % 17 == 9 else QUOTE if i == 63 else CONF if i in (62, 57, 56) else SHIP if i in (61, 55) else CLOSED
        cu = a.pick(customers)
        no = f"SO-{2001 + i}"
        orders.append({"no": no, "customer_id": cu["id"], "date": a.day(day), "due": a.day(day + a.pick([7, 10, 14])), "status": st, "owner": cu["owner"], "tax": .09})
        for p in r.sample(products, a.pick([1, 2, 3])):
            n = a.pick([10, 20, 40]) if p["cost"] < 50 else a.pick([2, 4, 6]) if p["cost"] < 900 else a.pick([1, 2])
            ol.append({"id": len(ol) + 1, "order_no": no, "sku": p["sku"], "qty": n, "price": p["price"]})
            if st in (SHIP, CLOSED):
                sold[p["sku"]] += n
                moves.append({"date": a.day(day + 5), "sku": p["sku"], "qty": -n, "kind": OUT, "doc": no})
        if st == CLOSED:
            iv, idate = f"INV-{4001 + len(invoices)}", day + 6
            invoices.append({"no": iv, "customer_id": cu["id"], "order_no": no, "date": a.day(idate), "due": a.day(idate + cu["terms"]), "status": OPEN, "tax": .09})
            tot = 0
            for x in [x for x in ol if x["order_no"] == no]:
                il.append({"id": len(il) + 1, "invoice_no": iv, "sku": x["sku"], "qty": x["qty"], "price": x["price"]})
                tot += x["qty"] * x["price"]
            late = a.pick([-4, 0, 6, 15])
            if idate + cu["terms"] + late < -1 and i % 11:
                pays.append({"id": len(pays) + 1, "invoice_no": iv, "date": a.day(idate + cu["terms"] + late), "amount": round(tot * 1.09 + 1e-9, 2), "method": a.pick(pay, [6, 2, 1])})
    purchases, pl = [], []
    for i in range(20):
        day = -350 + i * 18
        no, st = f"PO-{3001 + i}", RECV if day < -20 else a.pick([SENT, SENT, DRAFT])
        s = suppliers[i % 5]
        purchases.append({"no": no, "supplier_id": s["id"], "date": a.day(day), "due": a.day(day + s["lead_days"]), "status": st})
        for p in [p for p in products if p["supplier_id"] == s["id"]][:3]:
            n = max(2, sold[p["sku"]] // 4)
            pl.append({"id": len(pl) + 1, "po_no": no, "sku": p["sku"], "qty": n, "cost": p["cost"]})
            if st == RECV:
                moves.append({"date": a.day(day + s["lead_days"]), "sku": p["sku"], "qty": n, "kind": IN, "doc": no})
    for i, p in enumerate(products):      # the opening count leaves some goods low and one out, as in a real store
        have = sum(m["qty"] for m in moves if m["sku"] == p["sku"])
        left = 0 if i == 9 else p["reorder"] // 2 if i % 5 == 2 else p["reorder"] * a.pick([2, 3])
        moves.append({"date": a.day(-360), "sku": p["sku"], "qty": left - have, "kind": COUNT, "doc": L("Opening", "期初")})
    moves = [{"id": i + 1, **m} for i, m in enumerate(sorted(moves, key=lambda m: m["date"]))]
    costs = [{"id": 3 * m + j + 1, "date": a.day(-345 + 30 * m), "category": c, "amount": v + r.randrange(0, 90)} for m in range(12) for j, (c, v) in enumerate(zip(cost_c[:3], (900, 2600, 240)))]
    c = a.c
    a.table("customers", ("Customers", "客户"), ("customer", "客户"), {"id": c("integer", "No.", "编号"), "name": c("text", "Customer", "客户", req=1, uniq=1), "city": c("text", "City", "城市"),
            "terms": c("integer", "Payment terms (days)", "账期（天）", d=30, min=0), "owner": c("text", "Account owner", "客户经理", d="me", req=1)}, customers, key="id", title="name", sort="name")
    a.table("suppliers", ("Suppliers", "供应商"), ("supplier", "供应商"), {"id": c("integer", "No.", "编号"), "name": c("text", "Supplier", "供应商", req=1, uniq=1), "city": c("text", "City", "城市"),
            "lead_days": c("integer", "Delivery time (days)", "交期（天）", min=0)}, suppliers, key="id", title="name", sort="name")
    a.table("bins", ("Warehouse places", "库位"), ("place", "库位"), {"code": c("text", "Place", "库位", req=1), **{k: c("number", *v, req=1) for k, v in
            {"x": ("Left edge (m)", "左边位置（米）"), "y": ("Front edge (m)", "前边位置（米）"), "z": ("Height above floor (m)", "离地高度（米）"), "w": ("Width (m)", "宽（米）"), "d": ("Depth (m)", "深（米）"), "h": ("Height (m)", "高（米）")}.items()}},
            bins, key="code", title="code", sort="code")
    a.table("products", ("Products", "产品"), ("product", "产品"), {"sku": c("text", "Item no.", "料号", req=1), "name": c("text", "Product", "产品", req=1, uniq=1), "category": c("text", "Category", "类别", o=cats, req=1),
            "cost": c("money", "Buying price", "进价", req=1, min=0), "price": c("money", "Selling price", "售价", req=1, min=0), "reorder": c("integer", "Reorder below", "低于此数补货", min=0, d=0),
            "supplier_id": c("integer", "Supplier", "供应商", ref="suppliers"), "bin": c("text", "Place", "库位", ref="bins")}, products, key="sku", title="name", sort="sku")
    line = {"sku": c("text", "Product", "产品", ref="products", req=1), "qty": c("integer", "Quantity", "数量", req=1, min=1, d=1)}
    a.table("orders", ("Orders", "销售订单"), ("order", "订单"), {"no": c("text", "Order no.", "订单号", req=1), "customer_id": c("integer", "Customer", "客户", ref="customers", req=1), "date": c("date", "Order date", "下单日期", d="today", req=1),
            "due": c("date", "Promised date", "承诺交期", after="date"), "status": c("text", "Status", "状态", o=so, d=QUOTE, req=1), "owner": c("text", "Owner", "负责人", d="me"), "tax": c("percent", "Tax", "税率", d=.09, min=0, max=1)},
            orders, key="no", title="no", sort="date", sort_dir="desc",
            actions=[{"id": "ship", "label": L("Ship: take from stock", "发货并扣库存"), "to": "moves", "when": {"column": "status", "in": [CONF]}, "set": {"status": SHIP},
                      "lines": {"from": "order_lines", "via": "order_no", "to": "moves", "map": {"date": "today", "sku": "$sku", "qty": "-$qty", "kind": OUT, "doc": "$parent"}}},
                     {"id": "invoice", "label": L("Make the invoice", "生成发票"), "to": "invoices", "when": {"column": "status", "in": [SHIP]}, "once": "order_no", "set": {"status": CLOSED},
                      "map": {"customer_id": "$customer_id", "order_no": "$no", "date": "today", "due": "today+30", "tax": "$tax", "status": OPEN},
                      "lines": {"from": "order_lines", "via": "order_no", "to": "invoice_lines", "map": {"invoice_no": "$new", "sku": "$sku", "qty": "$qty", "price": "$price"}}}],
            print={"title": L("Order confirmation", "订单确认书"), "party": "customer_id", "party_fields": ["city"], "fields": ["date", "due", "owner"], "tax": "tax",
                   "lines": {"table": "order_lines", "via": "order_no", "columns": ["sku", "qty", "price", "amount"], "amount": "amount"}})
    a.table("order_lines", ("Order lines", "订单明细"), ("line", "明细"), {"id": c("integer", "No.", "编号"), "order_no": c("text", "Order", "订单", ref="orders", req=1), **line,
            "price": c("money", "Price", "单价", req=1, min=0), "amount": c("money", "Amount", "金额", calc="qty * price")}, ol, key="id")
    a.table("purchases", ("Purchase orders", "采购单"), ("purchase order", "采购单"), {"no": c("text", "PO no.", "采购单号", req=1), "supplier_id": c("integer", "Supplier", "供应商", ref="suppliers", req=1), "date": c("date", "Order date", "下单日期", d="today", req=1),
            "due": c("date", "Expected", "预计到货", after="date"), "status": c("text", "Status", "状态", o=po, d=DRAFT, req=1)}, purchases, key="no", title="no", sort="date", sort_dir="desc",
            actions=[{"id": "receive", "label": L("Receive into stock", "收货入库"), "to": "moves", "when": {"column": "status", "in": [SENT]}, "set": {"status": RECV},
                      "lines": {"from": "purchase_lines", "via": "po_no", "to": "moves", "map": {"date": "today", "sku": "$sku", "qty": "$qty", "kind": IN, "doc": "$parent"}}}],
            print={"title": L("Purchase order", "采购订单"), "party": "supplier_id", "party_fields": ["city"], "fields": ["date", "due"], "lines": {"table": "purchase_lines", "via": "po_no", "columns": ["sku", "qty", "cost", "amount"], "amount": "amount"}})
    a.table("purchase_lines", ("Purchase lines", "采购明细"), ("line", "明细"), {"id": c("integer", "No.", "编号"), "po_no": c("text", "Purchase order", "采购单", ref="purchases", req=1), **line,
            "cost": c("money", "Buying price", "进价", req=1, min=0), "amount": c("money", "Amount", "金额", calc="qty * cost")}, pl, key="id")
    a.table("moves", ("Stock moves", "库存流水"), ("stock move", "库存流水"), {"id": c("integer", "No.", "编号"), "date": c("date", "Date", "日期", d="today", req=1), "sku": c("text", "Product", "产品", ref="products", req=1),
            "qty": c("integer", "In (+) or out (-)", "入 (+) 出 (-)", req=1), "kind": c("text", "Kind", "类型", o=mk, req=1, d=COUNT), "doc": c("text", "Document", "单据")}, moves, key="id", sort="date", sort_dir="desc")
    a.table("invoices", ("Invoices", "发票"), ("invoice", "发票"), {"no": c("text", "Invoice no.", "发票号", req=1), "customer_id": c("integer", "Customer", "客户", ref="customers", req=1), "order_no": c("text", "Order", "订单", ref="orders"),
            "date": c("date", "Invoice date", "开票日期", d="today", req=1), "due": c("date", "Due", "到期日", after="date", req=1), "status": c("text", "Status", "状态", o=inv, d=OPEN, req=1), "tax": c("percent", "Tax", "税率", d=.09, min=0, max=1)},
            invoices, key="no", title="no", sort="date", sort_dir="desc",
            print={"title": L("Invoice", "发票"), "party": "customer_id", "party_fields": ["city"], "fields": ["date", "due", "order_no"], "tax": "tax",
                   "lines": {"table": "invoice_lines", "via": "invoice_no", "columns": ["sku", "qty", "price", "amount"], "amount": "amount"}, "note": L("Please quote the invoice number with your payment.", "付款时请注明发票号。")})
    a.table("invoice_lines", ("Invoice lines", "发票明细"), ("line", "明细"), {"id": c("integer", "No.", "编号"), "invoice_no": c("text", "Invoice", "发票", ref="invoices", req=1), **line,
            "price": c("money", "Price", "单价", req=1, min=0), "amount": c("money", "Amount", "金额", calc="qty * price")}, il, key="id")
    a.table("payments", ("Payments", "收款"), ("payment", "收款"), {"id": c("integer", "No.", "编号"), "invoice_no": c("text", "Invoice", "发票", ref="invoices", req=1), "date": c("date", "Received on", "收款日期", d="today", req=1),
            "amount": c("money", "Amount", "金额", req=1, min=0), "method": c("text", "Method", "方式", o=pay, d=pay[0])}, pays, key="id", sort="date", sort_dir="desc")
    a.table("costs", ("Running costs", "日常费用"), ("cost", "费用"), {"id": c("integer", "No.", "编号"), "date": c("date", "Date", "日期", d="today", req=1), "category": c("text", "Kind", "类别", o=cost_c, req=1), "amount": c("money", "Amount", "金额", req=1, min=0)},
            costs, key="id", sort="date", sort_dir="desc")
    a.filter("owner", "Account owner", "客户经理", options_sql="SELECT DISTINCT owner FROM customers WHERE owner <> '' ORDER BY 1", column="owner")
    il_ = f"SELECT i.no, i.customer_id, i.date, i.due, SUM(l.amount) AS net, ROUND(SUM(l.amount) * (1 + COALESCE(i.tax, 0)), 2) AS gross FROM invoices i JOIN invoice_lines l ON l.invoice_no = i.no WHERE i.status <> '{VOID}' GROUP BY i.no, i.customer_id, i.date, i.due, i.tax"
    owing = f"WITH b AS ({il_}), o AS (SELECT b.no, b.customer_id, b.date, b.due, b.gross, ROUND(b.gross - COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.invoice_no = b.no), 0), 2) AS owed FROM b)"
    own = "(:owner IS NULL OR c.owner = :owner)"
    a.q("sales_kpis", f"""WITH b AS ({il_}) SELECT TOTAL(b.net) FILTER (WHERE b.date > date('now', '-30 day')) AS sales, TOTAL(b.net) FILTER (WHERE b.date > date('now', '-60 day') AND b.date <= date('now', '-30 day')) AS prior_sales
        FROM b JOIN customers c ON c.id = b.customer_id WHERE {own}""", "invoiced without tax, the last thirty days and the thirty before", grain=[])
    a.q("owed_kpis", owing + f" SELECT TOTAL(o.owed) AS owed, TOTAL(o.owed) FILTER (WHERE o.due < date('now')) AS overdue FROM o JOIN customers c ON c.id = o.customer_id WHERE {own}", "what customers owe, and the part past its date", grain=[])
    stock = "SELECT p.sku, p.name, p.category, p.bin, p.reorder, p.supplier_id, COALESCE(m.n, 0) AS units, COALESCE(m.n, 0) * p.cost AS worth FROM products p LEFT JOIN (SELECT sku, SUM(qty) AS n FROM moves GROUP BY sku) m ON m.sku = p.sku"
    LOW, NONE, FINE = L("Low", "偏低"), L("Out", "缺货"), L("Enough", "充足")
    state = f"CASE WHEN units <= 0 THEN '{NONE}' WHEN units < reorder THEN '{LOW}' ELSE '{FINE}' END"
    a.q("store_kpis", f"WITH s AS ({stock}) SELECT TOTAL(worth) AS worth, COUNT(*) FILTER (WHERE units < reorder) AS low FROM s", "worth of the goods in store and products under their reorder point", grain=[])
    a.q("todo_kpis", f"SELECT COUNT(*) FILTER (WHERE status = '{CONF}') AS to_ship, COUNT(*) FILTER (WHERE status = '{CONF}' AND due < date('now')) AS late FROM orders", "orders waiting to ship", grain=[])
    months = "m(month) AS (SELECT strftime('%Y-%m', 'now', 'start of month', '-11 months') UNION ALL SELECT strftime('%Y-%m', date(month || '-01', '+1 month')) FROM m WHERE month < strftime('%Y-%m', 'now'))"
    a.q("by_month", f"""WITH RECURSIVE {months}, s AS (SELECT substr(i.date, 1, 7) AS mo, SUM(l.amount) AS net, SUM(l.qty * p.cost) AS goods FROM invoices i JOIN invoice_lines l ON l.invoice_no = i.no JOIN products p ON p.sku = l.sku
        WHERE i.status <> '{VOID}' GROUP BY mo), e AS (SELECT substr(date, 1, 7) AS mo, SUM(amount) AS spent FROM costs GROUP BY mo)
        SELECT m.month, COALESCE(s.net, 0) AS sales, COALESCE(s.goods, 0) AS goods, COALESCE(e.spent, 0) AS running, COALESCE(s.net, 0) - COALESCE(s.goods, 0) - COALESCE(e.spent, 0) AS profit
        FROM m LEFT JOIN s ON s.mo = m.month LEFT JOIN e ON e.mo = m.month ORDER BY m.month""", "sales, cost of the goods, running costs and profit per month", grain=["month"])
    a.q("by_category", f"SELECT p.category, SUM(l.amount) AS sales, SUM(l.amount - l.qty * p.cost) AS gross_profit FROM invoices i JOIN invoice_lines l ON l.invoice_no = i.no JOIN products p ON p.sku = l.sku WHERE i.status <> '{VOID}' GROUP BY p.category ORDER BY sales DESC", "sales and gross profit per category", grain=["category"])
    a.q("top_customers", f"WITH b AS ({il_}) SELECT c.id, c.name, SUM(b.net) AS sales FROM b JOIN customers c ON c.id = b.customer_id WHERE {own} GROUP BY c.id, c.name ORDER BY sales DESC LIMIT 8", "best customers", grain=["id"])
    a.q("to_ship", f"SELECT o.no, c.name AS customer, o.due, (SELECT SUM(amount) FROM order_lines l WHERE l.order_no = o.no) AS amount FROM orders o JOIN customers c ON c.id = o.customer_id WHERE o.status = '{CONF}' AND {own} ORDER BY o.due", "confirmed orders, the most urgent first")
    a.q("stock_list", f"WITH s AS ({stock}) SELECT s.sku, s.name, s.category, s.bin, s.units, s.reorder, s.worth, {state} AS state FROM s ORDER BY CAST(s.units AS REAL) / NULLIF(s.reorder, 0)", "every product and what is in store", grain=["sku"])
    a.q("worth_by_category", f"WITH s AS ({stock}) SELECT category, SUM(worth) AS worth FROM s GROUP BY category ORDER BY worth DESC", "worth in store per category", grain=["category"], reconcile={"with": "store_kpis", "cols": {"worth": "worth"}})
    a.q("places", f"WITH s AS ({stock}) SELECT b.code, b.x, b.y, b.z, b.w, b.d, b.h, COALESCE(s.name, '') AS product, s.sku, b.code || '  ' || COALESCE(s.name, '') || '  ' || COALESCE(s.units, 0) AS tip, CASE WHEN s.sku IS NULL THEN '{L('Empty', '空位')}' ELSE {state} END AS state FROM bins b LEFT JOIN s ON s.bin = b.code ORDER BY b.code", "warehouse places with what stands on them")
    a.q("ageing", owing + f""", g AS (SELECT CASE WHEN due >= date('now') THEN 1 WHEN due >= date('now', '-30 day') THEN 2 WHEN due >= date('now', '-60 day') THEN 3 ELSE 4 END AS k, o.owed FROM o JOIN customers c ON c.id = o.customer_id WHERE o.owed <> 0 AND {own})
        SELECT CASE k WHEN 1 THEN '{L('Not due yet', '未到期')}' WHEN 2 THEN '{L('Up to a month late', '逾期一个月内')}' WHEN 3 THEN '{L('One to two months late', '逾期一到两个月')}' ELSE '{L('Later than that', '逾期更久')}' END AS bucket, SUM(owed) AS owed FROM g GROUP BY k ORDER BY k""", "what is owed, by how late it is", grain=["bucket"], reconcile={"with": "owed_kpis", "cols": {"owed": "owed"}})
    a.q("owed_list", owing + f" SELECT o.no, c.name AS customer, o.due, o.gross, o.owed, CAST(MAX(0, julianday(date('now')) - julianday(o.due)) AS INTEGER) AS days_late FROM o JOIN customers c ON c.id = o.customer_id WHERE o.owed <> 0 AND {own} ORDER BY o.due", "invoices still to be paid")
    a.q("po_open", f"SELECT p.no, s.name AS supplier, p.due, (SELECT SUM(amount) FROM purchase_lines l WHERE l.po_no = p.no) AS amount FROM purchases p JOIN suppliers s ON s.id = p.supplier_id WHERE p.status = '{SENT}' ORDER BY p.due", "goods on the way")
    a.q("po_by_supplier", f"SELECT s.name AS supplier, SUM(l.amount) AS bought FROM purchases p JOIN purchase_lines l ON l.po_no = p.no JOIN suppliers s ON s.id = p.supplier_id WHERE p.status = '{RECV}' GROUP BY s.name ORDER BY bought DESC", "received goods per supplier", grain=["supplier"])
    HOME, SELL, BUY, STORE, MONEY = ("Home", "首页"), ("Sales", "销售"), ("Buying", "采购"), ("Stock", "库存"), ("Money", "财务")
    tone = {FINE: "good", LOW: "warn", NONE: "bad", L("Empty", "空位"): "c7"}
    M = {"sales": ("Sales", "销售额"), "goods": ("Cost of goods", "货物成本"), "running": ("Running costs", "日常费用"), "profit": ("Profit", "利润"), "gross_profit": ("Gross profit", "毛利")}
    a.screen("home", "Overview", "总览", HOME,
             a.kpis(a.k("Sales in the last thirty days", "近三十天销售额", "sales_kpis", "sales", "money", compare="prior_sales", compare_label=("the thirty before", "再前三十天")), a.k("Customers owe", "客户欠款", "owed_kpis", "owed", "money", good="down"),
                    a.k("Overdue", "已逾期", "owed_kpis", "overdue", "money", good="down"), a.k("Orders to ship", "待发货订单", "todo_kpis", "to_ship"), a.k("Products to reorder", "需补货产品", "store_kpis", "low", good="down")),
             a.w("chart", ("Sales and profit per month", "每月销售额与利润"), query="by_month", chart="bar", x="month", y=["sales", "profit"], format="money", labels=M), a.w("chart", ("Best customers", "客户排名"), query="top_customers", chart="hbar", x="name", y="sales", format="money", labels=M),
             a.w("table", ("Ship next", "下一批要发的货"), query="to_ship", width=2, link={"table": "orders", "key": "no"}, formats={"amount": "money"}, labels={"no": ("Order", "订单"), "customer": ("Customer", "客户"), "due": ("Promised", "承诺交期"), "amount": ("Amount", "金额")}),
             a.w("table", ("Chase these payments", "需要催收的款项"), query="owed_list", width=2, link={"table": "invoices", "key": "no"}, columns=["no", "customer", "owed", "days_late"], formats={"owed": "money"}, limit=12, labels={"no": ("Invoice", "发票"), "customer": ("Customer", "客户"), "owed": ("Owed", "欠款"), "days_late": ("Days late", "逾期天数")}))
    a.screen("board", "Order board", "订单看板", SELL, a.w("board", ("Move an order when its state changes", "订单状态变了就拖一下"), table="orders", group="status", card=["customer_id", "due", "owner"]), intro=("Open an order to ship it or make its invoice.", "点开订单，可以一键发货、生成发票。"))
    a.screen("orders", "Orders", "订单列表", SELL, a.w("records", table="orders"))
    a.screen("customers", "Customers", "客户", SELL, a.w("records", table="customers"))
    a.screen("buying", "Purchase orders", "采购单", BUY, a.w("table", ("On the way", "在途采购"), query="po_open", width=2, link={"table": "purchases", "key": "no"}, formats={"amount": "money"}, labels={"no": ("PO", "采购单"), "supplier": ("Supplier", "供应商"), "due": ("Expected", "预计到货"), "amount": ("Amount", "金额")}),
             a.w("chart", ("Bought per supplier", "各供应商采购额"), query="po_by_supplier", chart="hbar", x="supplier", y="bought", format="money", labels={"bought": ("Bought", "采购额")}), a.w("records", ("All purchase orders", "全部采购单"), table="purchases"))
    a.screen("suppliers", "Suppliers", "供应商", BUY, a.w("records", table="suppliers"))
    a.screen("stock", "Stock levels", "库存水位", STORE, a.kpis(a.k("Worth of goods in store", "库存货值", "store_kpis", "worth", "money", good="none"), a.k("Products to reorder", "需补货产品", "store_kpis", "low", good="down")),
             a.w("table", ("Lowest first", "最缺的排在前面"), query="stock_list", width=3, link={"table": "products", "key": "sku"}, formats={"worth": "money"}, labels={"sku": ("Item no.", "料号"), "units": ("In store", "在库"), "worth": ("Worth", "货值"), "state": ("State", "状态")}),
             a.w("chart", ("Worth per category", "各类货值"), query="worth_by_category", chart="donut", x="category", y="worth", format="money", width=1, labels={"worth": ("Worth", "货值")}))
    a.screen("warehouse", "Warehouse in 3D", "3D 仓库", STORE, a.w("space", ("Every place and what is on it", "每个库位放了什么"), query="places", label="product", tip="tip", color="state", colors=tone, link={"table": "products", "key": "sku"}, unit="m", height=520), a.w("records", ("Places", "库位"), table="bins"))
    a.screen("products", "Products", "产品", STORE, a.w("records", table="products"))
    a.screen("moves", "Stock moves", "库存流水", STORE, a.w("form", ("Book a count or a correction", "登记盘点或更正"), table="moves", fields=["sku", "qty", "kind", "doc"], width=1, submit=("Book it", "登记")), a.w("records", ("All moves", "全部流水"), table="moves", width=3, add=False))
    a.screen("owed", "Receivables", "应收款", MONEY, a.kpis(a.k("Customers owe", "客户欠款", "owed_kpis", "owed", "money", good="down"), a.k("Overdue", "已逾期", "owed_kpis", "overdue", "money", good="down")),
             a.w("chart", ("How late is it", "逾期多久"), query="ageing", chart="bar", x="bucket", y="owed", format="money", width=2, labels={"owed": ("Owed", "欠款")}), a.w("form", ("A payment came in", "登记收款"), table="payments", width=2, submit=("Book it", "登记")),
             a.w("table", ("Open invoices", "未收清的发票"), query="owed_list", link={"table": "invoices", "key": "no"}, formats={"gross": "money", "owed": "money"}, labels={"no": ("Invoice", "发票"), "customer": ("Customer", "客户"), "gross": ("Total", "总额"), "owed": ("Owed", "欠款"), "days_late": ("Days late", "逾期天数")}))
    a.screen("invoices", "Invoices", "发票", MONEY, a.w("records", table="invoices"))
    a.screen("profit", "Profit and loss", "损益", MONEY, a.w("chart", ("Profit per month", "每月利润"), query="by_month", chart="bar", x="month", y="profit", format="money", labels=M), a.w("chart", ("What each category earns", "各类产品赚多少"), query="by_category", chart="bar", x="category", y=["sales", "gross_profit"], format="money", labels=M),
             a.w("table", ("Month by month", "逐月明细"), query="by_month", width=3, formats=dict.fromkeys(["sales", "goods", "running", "profit"], "money"), labels={"month": ("Month", "月份"), **M}), a.w("form", ("Book a running cost", "登记日常费用"), table="costs", width=1, submit=("Book it", "登记")))
    a.check("the goods in store are the sum of all moves", f"WITH s AS ({stock}) SELECT (SELECT TOTAL(units) FROM s) = (SELECT TOTAL(qty) FROM moves) AS ok")
    a.check("no payment is larger than its invoice", owing + " SELECT COUNT(*) = 0 AS ok FROM o WHERE owed < -0.05")
    return a.done()
