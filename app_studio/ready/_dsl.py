"""How a ready-made app is written: one Python function per app, both languages side by side, rows made by a fixed seed with
dates around today. `App.done()` gives (spec, {file name: CSV bytes}); the CSV files are what a user would drop in."""
from __future__ import annotations

import csv
import datetime as dt
import io
import random

EN = {"people": ["Aisyah Rahman", "Daniel Koh", "Mei Lin", "Priya Nair", "Tomas Vega", "Nora Lindqvist"],
      "firms": ["Harbourline Foods", "Copperleaf Clinics", "Northgate Logistics", "Lumen & Reed", "Tidewater Hotels", "Granite Peak Mining", "Orchid Retail Group",
                "Bluefin Seafood", "Pinewood Schools", "Meridian Glass", "Sunvale Farms", "Ironbridge Steel"],
      "cities": ["Singapore", "Penang", "Johor Bahru", "Batam", "Bangkok", "Surabaya"]}
ZH = {"people": ["林若溪", "周子航", "陈思远", "许嘉宁", "方一鸣", "何沐晴"],
      "firms": ["港线食品", "铜叶诊所", "北门物流", "流明文创", "潮汐酒店", "岩峰矿业", "兰花零售", "蓝鳍水产", "松林学校", "子午玻璃", "日谷农场", "铁桥钢构"],
      "cities": ["新加坡", "槟城", "新山", "巴淡", "曼谷", "泗水"]}
RENAME = {"req": "required", "uniq": "unique", "o": "options", "d": "default"}


class App:
    def __init__(self, lang: str, title, purpose, org=("Example Works (invented)", "示例工坊（虚构）"), currency="SGD", accent="#2563eb", kind="ops", seed=7):
        self.zh = lang == "zh"
        self.words, self.r = ZH if self.zh else EN, random.Random(seed)
        self.people, self.firms, self.cities = self.words["people"], self.words["firms"], self.words["cities"]
        self.spec = {"version": 1, "app": {"title": self.L(*title), "kind": kind, "lang": "zh" if self.zh else "en", "currency": currency, "org": self.L(*org),
                                           "purpose": self.L(*purpose), "accent": accent}, "tables": {}, "queries": {}, "filters": [], "screens": [], "checks": []}
        self.rows: dict[str, list[dict]] = {}

    def L(self, en, zh=None):
        return (zh if zh is not None else en) if self.zh else en

    def day(self, n: int) -> str:
        return (dt.date.today() + dt.timedelta(days=n)).isoformat()

    def pick(self, xs, w=None):
        return self.r.choices(list(xs), w)[0] if w else self.r.choice(list(xs))

    def c(self, typ, en, zh, **k):
        return {"type": typ, "label": self.L(en, zh), **{RENAME.get(a, a): (int(b) == 1 if a in ("req", "uniq") else b) for a, b in k.items()}}

    def table(self, name, many, one, cols, rows, **k):
        """`rows` go into <name>.csv and the table loads from it; a table without rows starts empty."""
        t = {"label": self.L(*many), "label_one": self.L(*one), "edit": True, **k, "columns": cols}
        if rows:
            t["from"] = name
            self.rows[name] = rows
        self.spec["tables"][name] = t

    def q(self, name, sql, about="", **k):
        self.spec["queries"][name] = {"sql": " ".join(sql.split()), "about": about or name.replace("_", " "), **k}

    def filter(self, param, en, zh, **k):
        self.spec["filters"].append({"param": param, "label": self.L(en, zh), "type": "select", **k})

    def screen(self, sid, en, zh, group, *widgets, intro=None):
        self.spec["screens"].append({"id": sid, "title": self.L(en, zh), **({"group": self.L(*group)} if group else {}), **({"intro": self.L(*intro)} if intro else {}), "widgets": list(widgets)})

    def check(self, en, sql):
        self.spec["checks"].append({"about": en, "sql": " ".join(sql.split())})

    # widgets
    def k(self, en, zh, query, value, fmt="int", **k):
        for x in ("compare_label", "target_label"):
            if x in k:
                k[x] = self.L(*k[x])
        return {"label": self.L(en, zh), "query": query, "value": value, "format": fmt, **k}

    def w(self, typ, title=None, **k):
        if isinstance(k.get("note"), tuple):
            k["note"] = self.L(*k["note"])
        for x in ("labels",):
            if x in k:
                k[x] = {a: self.L(*b) if isinstance(b, tuple) else b for a, b in k[x].items()}
        for x in ("target_label", "submit"):
            if isinstance(k.get(x), tuple):
                k[x] = self.L(*k[x])
        return {"type": typ, **({"title": self.L(*title)} if title else {}), **k}

    def kpis(self, *items):
        return {"type": "kpis", "items": list(items)}

    def done(self):
        files = {}
        for name, rows in self.rows.items():
            buf = io.StringIO()
            w = csv.DictWriter(buf, list(dict.fromkeys(k for r in rows for k in r)), restval="", lineterminator="\n")
            w.writeheader()
            w.writerows({k: "" if v is None else v for k, v in r.items()} for r in rows)
            files[f"{name}.csv"] = buf.getvalue().encode("utf-8")
        return self.spec, files
