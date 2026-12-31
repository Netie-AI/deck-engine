"""Ready-made business apps: complete, checked, in Chinese and English, with invented rows. One click makes one, with or without the
rows, and no model is needed. A request in words that asks for one of them starts from it (`match`), and a model gets it as its
template. docs/READY-APPS.md is the contract; tests/test_ready_apps.py keeps each at a score of 100.

To add one: write app_studio/ready/<name>.py with ABOUT and build(lang) (see _dsl.py), add a line to APPS, look at its screens."""
from __future__ import annotations

import importlib
import json
import re

# id: (name en, name zh, group, words that ask for it)
APPS: dict[str, tuple[str, str, str, str]] = {
    "erp": ("ERP", "ERP 进销存", "run", r"(?<![a-z])erp(?![a-z])|进销存|仓储管理|库存管理|仓库管理|inventory (?:system|app)|warehouse (?:system|app)|sales orders?|采购.{0,6}系统|开票|invoic"),
    "crm360": ("Full CRM", "完整 CRM", "serve", r"(?:full|complete|whole) crm|(?<![a-z])crm(?![a-z])|完整.{0,3}crm|客户(?:关系)?管理|客户系统|sales pipeline|商机管理|线索管理"),
    "servicedesk": ("Service desk", "服务台工单", "serve", r"service ?desk|help ?desk|ticket(?:ing)?(?: system| app)|工单(?:系统|管理)?|服务台|报修"),
    "projects": ("Projects", "项目管理", "people", r"project (?:management|tracker|app)|项目管理|项目跟踪|里程碑|milestones?"),
    "hr": ("People and hiring", "人事与招聘", "people", r"(?<![a-z])hr(?![a-z])|human resources?|leave (?:calendar|request)|recruit|hiring|人事|请假|休假|招聘"),
    "expenses": ("Expenses and budget", "报销与预算", "run", r"expense|reimburs|报销|费用管理|预算管理"),
    "assets": ("Equipment and maintenance", "设备与保养", "things", r"asset (?:register|management|tracker)|equipment|maintenance|设备(?:管理|台账|保养)|资产管理|保养"),
    "inspections": ("Inspections and repairs", "巡检与整改", "things", r"inspection|safety (?:walk|round)|巡检|整改|隐患"),
    "dcroom": ("Data centre room", "机房布局与工勘", "things", r"data ?cent(?:re|er)|server room|rack (?:layout|plan)|site survey|机房|机柜|工勘"),
    "parts3d": ("3D parts and printing", "3D 零件与打印", "make", r"(?<![a-z0-9])3d.{0,12}(?:part|print|model|design)|(?<![a-z])stl(?![a-z])|(?<![a-z])cad(?![a-z])|3d ?(?:打印|零件|建模|设计)|三维(?:设计|建模)"),
    "designdesk": ("Design desk", "设计工作台", "make", r"design (?:requests?|desk|team|system)|content calendar|creative brief|brand (?:kit|assets)|设计(?:需求|工作台|团队)|内容日历|品牌素材"),
    "bookings": ("Bookings", "预约", "people", r"book(?:ing)?s? .{0,12}(?:rooms?|cars?|calendar|system|app)|room booking|meeting rooms?|预约|会议室|订会议室"),
    "goals": ("Goals and key results", "目标 OKR", "people", r"(?<![a-z])okrs?(?![a-z])|key results?|goal tracker|目标管理|关键结果"),
    "contracts": ("Contracts and suppliers", "合同与供应商", "run", r"contracts?\b.{0,20}(?:app|tracker|manage|renew|supplier|vendor)|vendor management|合同(?:管理|台账|到期)|供应商管理"),
}
GROUPS = {"run": ("Run the business", "经营"), "serve": ("Customers and service", "客户与服务"), "people": ("People and plans", "人与计划"), "things": ("Rooms, equipment, 3D", "机房、设备与 3D"), "make": ("Design and content", "设计与内容")}


def catalog() -> list[dict]:
    out = []
    for i, (en, zh, g, _w) in APPS.items():
        about = importlib.import_module(f"{__name__}.{i}").ABOUT
        out.append({"id": i, "name": {"en": en, "zh": zh}, "about": {"en": about[0], "zh": about[1]}, "group": g, "group_name": {"en": GROUPS[g][0], "zh": GROUPS[g][1]}})
    return out


def build(app_id: str, lang: str = "en", rows: bool = True) -> tuple[dict, dict[str, bytes]]:
    """(spec, CSV files). rows=False gives the same app empty: every table there to be filled, nothing invented in it."""
    if app_id not in APPS:
        raise KeyError(app_id)
    spec, files = importlib.import_module(f"{__name__}.{app_id}").build("zh" if lang == "zh" else "en")
    if not rows:
        spec = json.loads(json.dumps(spec))
        for t in spec["tables"].values():
            t.pop("from", None)
        files = {}
    return spec, files


IS_APP = re.compile(r"应用|系统|(?<![a-z])(?:app|system)(?![a-z])", re.I)       # "an app for bookings": then its own name is enough


def match(text: str) -> str | None:
    """The ready app a request asks for in so many words, or None. A longer match wins over a shorter one."""
    hits = [(len(m.group(0)), i) for i, a in APPS.items() if (m := re.search(a[3], text or "", re.I) or IS_APP.search(text or "") and re.search(rf"(?<![a-z])(?:{re.escape(a[0])}|{re.escape(a[1])})(?![a-z])", text, re.I))]      # no \\b next to Latin words: a Chinese character counts as a letter, "做一个ERP"
    return max(hits)[1] if hits else None


def sets(files: dict[str, bytes]) -> list[dict]:
    from deck_engine.studio import data as D
    out, taken = [], set()
    for name, blob in files.items():
        out += D.parse(name, blob, taken)
    return out


def make(app_id: str, lang: str, out, rows: bool = True, browser: bool = True) -> dict:
    """Build and check it into the folder `out`: the report of the checks."""
    from ..__main__ import _build
    spec, files = build(app_id, lang, rows)
    return _build(spec, sets(files), [], out, browser, f"amounts in {spec['app'].get('currency') or ''}")


def thumbs() -> int:
    """The pictures on the App page: the first screen of each app, both languages, from the real app."""
    import tempfile
    from pathlib import Path

    from PIL import Image
    to = Path(__file__).resolve().parents[1] / "static" / "ready"
    to.mkdir(exist_ok=True)
    for i in APPS:
        for lang in ("en", "zh"):
            with tempfile.TemporaryDirectory() as tmp:
                rep = make(i, lang, Path(tmp) / "app")
                if not rep["ok"]:
                    raise SystemExit(f"{i} {lang}: {rep['fails']} fail(s)")
                im = Image.open(next((Path(tmp) / "app" / "_check").glob("screen-1-*.png"))).convert("RGB")
                im.crop((0, 0, im.width, min(im.height, int(im.width * .62)))).resize((520, 322), Image.LANCZOS).save(to / f"{i}-{lang}.jpg", "JPEG", quality=80)
                print(i, lang)
    return 0
