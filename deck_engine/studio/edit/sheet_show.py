"""How Excel shows a value: number formats (sections, conditions, colours, dates, fractions, Chinese weekday names), General, and the
way back: what a person types ("12%", "2026/3/1", "1,200") to a value and the format Excel gives it by itself."""
from __future__ import annotations

import datetime as dt
import math
import re
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

BUILTIN = {0: "General", 1: "0", 2: "0.00", 3: "#,##0", 4: "#,##0.00", 9: "0%", 10: "0.00%", 11: "0.00E+00", 12: "# ?/?", 13: "# ??/??",
           14: "yyyy/m/d", 15: "d-mmm-yy", 16: "d-mmm", 17: "mmm-yy", 18: "h:mm AM/PM", 19: "h:mm:ss AM/PM", 20: "h:mm", 21: "h:mm:ss",
           22: "yyyy/m/d h:mm", 27: 'yyyy"年"m"月"', 28: 'm"月"d"日"', 29: 'm"月"d"日"', 30: "m-d-yy", 31: 'yyyy"年"m"月"d"日"', 32: 'h"时"mm"分"',
           33: 'h"时"mm"分"ss"秒"', 34: '上午/下午h"时"mm"分"', 35: '上午/下午h"时"mm"分"ss"秒"', 36: 'yyyy"年"m"月"', 37: "#,##0;-#,##0",
           38: "#,##0;[Red]-#,##0", 39: "#,##0.00;-#,##0.00", 40: "#,##0.00;[Red]-#,##0.00", 41: '_ * #,##0_ ;_ * -#,##0_ ;_ * "-"_ ;_ @_ ',
           42: '_ ¥* #,##0_ ;_ ¥* -#,##0_ ;_ ¥* "-"_ ;_ @_ ', 43: '_ * #,##0.00_ ;_ * -#,##0.00_ ;_ * "-"??_ ;_ @_ ',
           44: '_ ¥* #,##0.00_ ;_ ¥* -#,##0.00_ ;_ ¥* "-"??_ ;_ @_ ', 45: "mm:ss", 46: "[h]:mm:ss", 47: "mm:ss.0", 48: "##0.0E+0", 49: "@",
           50: 'yyyy"年"m"月"', 51: 'm"月"d"日"', 52: 'yyyy"年"m"月"', 53: 'm"月"d"日"', 54: 'm"月"d"日"', 55: '上午/下午h"时"mm"分"',
           56: '上午/下午h"时"mm"分"ss"秒"', 57: 'yyyy"年"m"月"', 58: 'm"月"d"日"'}
COLOURS = {"black": "#000000", "white": "#FFFFFF", "red": "#FF0000", "green": "#00FF00", "blue": "#0000FF", "yellow": "#FFFF00", "magenta": "#FF00FF",
           "cyan": "#00FFFF", "黑色": "#000000", "白色": "#FFFFFF", "红色": "#FF0000", "绿色": "#00FF00", "蓝色": "#0000FF", "黄色": "#FFFF00"}
MONTHS = "January February March April May June July August September October November December".split()
DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
ZH_DAYS = "一二三四五六日"
TOKEN = re.compile(r'"([^"]*)"|\\(.)|_(.)|\*(.)|\[([^\]]*)\]|(上午/下午|AM/PM|A/P)|(General|G/通用格式)|(E[+-]0+)|(y+|m+|d+|h+|s+|a{3,4}|e+|b+)|([0#?]+)|(.)', re.I | re.S)


def day(n: float, d1904: bool = False) -> tuple[int, int, int, int]:
    """(year, month, day, weekday 0 = Monday) of a serial number; Excel counts a 29 February 1900 that never was."""
    n = int(n) + (1462 if d1904 else 0)
    if n == 0:
        return 1900, 1, 0, 5
    if n == 60:
        return 1900, 2, 29, 2
    d = dt.date(1899, 12, 31) + dt.timedelta(days=n - (n > 60))
    return d.year, d.month, d.day, (n + 5) % 7


def serial(y: int, m: int, d: int) -> int:
    """DATE(y, m, d): months and days may run over."""
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    n = (dt.date(y, m, 1) - dt.date(1899, 12, 31)).days
    return n + (n >= 60) + d - 1


def half_up(v: float, n: int) -> Decimal:
    """Excel's rounding: 15 digits, a half goes away from zero (the same rule as doc_studio/workbook/book.py)."""
    return Decimal(f"{v:.15g}").quantize(Decimal(1).scaleb(-n), ROUND_HALF_UP) + 0


def plain(v: float) -> str:
    """A number as text: what & and the formula bar give, 15 digits."""
    if isinstance(v, int):
        return str(v) if abs(v) < 10 ** 20 else _sci(float(v), 14)
    if v == 0 or not math.isfinite(v):
        return "0"
    d = Decimal(f"{v:.15g}")
    if 1e-9 <= abs(v) < 1e20:
        s = f"{d:f}"
        return s.rstrip("0").rstrip(".") if "." in s else s
    return _sci(v, 14)


def _sci(v: float, n: int) -> str:
    m, e = f"{v:.{n}E}".split("E")
    m = m.rstrip("0").rstrip(".") if "." in m else m
    return f"{m}E{e[0]}{int(e[1:]):02d}"


def general(v: float) -> str:
    """General in a cell that is wide enough: 11 characters at most."""
    a = abs(v)
    if a == 0:
        return "0"
    if a >= 1e11 or (a < 1e-4 and len(plain(a)) > 11) or a < 1e-9:
        return _sci(v, 5)
    whole = len(str(int(a)))
    s = f"{half_up(v, max(0, 10 - whole)):f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


@lru_cache(4096)
def _sections(code: str) -> list[dict]:
    out, cur = [], {"toks": [], "cond": None, "colour": None, "date": False, "pct": 0}
    for m in TOKEN.finditer(code):
        lit, esc, pad, fill, br, ap, gen, exp, dat, dig, ch = m.groups()
        t = cur["toks"]
        if lit is not None:
            t.append(("lit", lit))
        elif esc is not None:
            t.append(("lit", esc))
        elif pad is not None:
            t.append(("lit", " "))
        elif fill is not None:
            t.append(("fill", fill))
        elif br is not None:
            if c := re.fullmatch(r"(<=|>=|<>|<|>|=)\s*(-?[\d.]+)", br):
                cur["cond"] = (c[1], float(c[2]))
            elif br.lower() in COLOURS:
                cur["colour"] = COLOURS[br.lower()]
            elif re.fullmatch(r"h+|m+|s+", br, re.I):
                cur["date"] = True
                t.append(("span", br.lower()))
            elif br.startswith("$"):
                t.append(("lit", br[1:].split("-")[0]))
            elif not re.match(r"(?i)color|颜色|dbnum|natnum", br):
                t.append(("lit", ""))
        elif ap:
            cur["date"] = True
            t.append(("ap", ap))
        elif gen:
            t.append(("general", ""))
        elif exp:
            t.append(("exp", exp))
        elif dat:
            cur["date"] = True
            t.append(("dat", dat.lower()))
        elif dig:
            t.append(("dig", dig))
        elif ch == ";":
            out.append(cur)
            cur = {"toks": [], "cond": None, "colour": None, "date": False, "pct": 0}
        elif ch == "@":
            t.append(("text", ""))
        elif ch in ".,/%":
            cur["pct"] += ch == "%"
            t.append((ch, ch))
        else:
            t.append(("lit", ch))
    out.append(cur)
    for s in out:
        if s["date"]:                                      # m next to h or s is minutes
            real = [i for i, (k, x) in enumerate(s["toks"]) if k in ("dat", "span")]
            for j, i in enumerate(real):
                k, x = s["toks"][i]
                if k == "dat" and x in ("m", "mm") and ((j and s["toks"][real[j - 1]][1][0] == "h") or (j + 1 < len(real) and s["toks"][real[j + 1]][1][0] == "s")):
                    s["toks"][i] = ("min", x)
    return out


def is_date(code: str) -> bool:
    return code not in ("General", "@") and _sections(code)[0]["date"]


def _pick(v: float, secs: list[dict]) -> tuple[dict | None, float]:
    num = secs[:3]
    if any(s["cond"] for s in num):
        ops = {"<": lambda a, b: a < b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "=": lambda a, b: a == b, "<>": lambda a, b: a != b}
        for i, s in enumerate(num):
            if s["cond"] and ops[s["cond"][0]](v, s["cond"][1]):
                return s, abs(v) if s["cond"][0] in ("<", "<=", "=") and v < 0 and s["cond"][1] <= 0 else v
            if not s["cond"] and (i == len(num) - 1 or (i == 1 and v < 0)):
                return s, v
        return num[-1] if not num[-1]["cond"] else None, v
    if len(num) == 1:
        return num[0], v
    if v < 0:
        return num[1], abs(v)
    if v == 0 and len(num) > 2:
        return num[2], v
    return num[0], v


def _date(v: float, s: dict, d1904: bool) -> str | None:
    if v < 0 or v > 2958466:
        return None
    toks = s["toks"]
    frac = next((len(toks[i + 1][1]) for i, (k, x) in enumerate(toks[:-1]) if k == "." and toks[i + 1][0] == "dig" and set(toks[i + 1][1]) == {"0"}), 0)
    secs = half_up((v - math.floor(v)) * 86400, frac)
    days = math.floor(v)
    if secs >= 86400:
        days, secs = days + 1, secs - 86400
    y, mo, d, wd = day(days, d1904)
    whole = int(secs)
    h, mi, se = whole // 3600, whole // 60 % 60, whole % 60
    ap = any(k == "ap" for k, _ in toks)
    out, skip = [], False
    for i, (k, x) in enumerate(toks):
        n = len(x)
        if skip:
            skip = False
        elif k == "lit":
            out.append(x)
        elif k == "dat":
            c = x[0]
            if c in "ye":
                out.append(f"{y % 100:02d}" if c == "y" and n <= 2 else str(y))
            elif c == "m":
                out.append(str(mo) if n == 1 else f"{mo:02d}" if n == 2 else MONTHS[mo - 1][:3] if n == 3 else MONTHS[mo - 1][:1] if n == 5 else MONTHS[mo - 1])
            elif c == "d":
                out.append(str(d) if n == 1 else f"{d:02d}" if n == 2 else DAYS[wd][:3] if n == 3 else DAYS[wd])
            elif c == "a":
                out.append(("" if n == 3 else "星期") + ZH_DAYS[wd])
            elif c == "h":
                hh = (h % 12 or 12) if ap else h
                out.append(str(hh) if n == 1 else f"{hh:02d}")
            elif c == "s":
                out.append(str(se) if n == 1 else f"{se:02d}")
        elif k == "min":
            out.append(str(mi) if n == 1 else f"{mi:02d}")
        elif k == "span":
            t = {"h": days * 24 + h, "m": (days * 24 + h) * 60 + mi, "s": days * 86400 + whole}[x[0]]
            out.append(str(t).zfill(n))
        elif k == "ap":
            out.append({"上午/下午": ("上午", "下午"), "A/P": ("A", "P")}.get(x.upper() if x.isascii() else x, ("AM", "PM"))[h >= 12])
        elif k == "." and frac and i + 1 < len(toks) and toks[i + 1][0] == "dig":
            out.append("." + f"{secs - whole:.{frac}f}"[2:])
            skip = True
        elif k in ("dig", ".", ",", "/", "%", "general"):
            out.append(x)
    return "".join(out)


def _digits(pat: str, digits: str, comma: bool = False) -> str:
    """Whole-number digits through a pattern of 0 # ?, from the right."""
    digits = digits.lstrip("0")
    n = len(pat)
    out = []
    for i in range(max(n, len(digits))):
        ph = pat[n - 1 - i] if i < n else "#"
        d = digits[len(digits) - 1 - i] if i < len(digits) else ("0" if ph == "0" else " " if ph == "?" else "")
        if comma and i and i % 3 == 0 and d and d != " ":
            d += ","
        out.append(d)
    return "".join(reversed(out))


def _frac(v: float, toks: list, neg: str) -> str:
    i = next(i for i, (k, _) in enumerate(toks) if k == "/")
    den = next((x for k, x in toks[i + 1:] if k in ("dig", "lit") and x.strip()), "?")
    tail = toks[i + 1:]
    a = abs(v)
    has_whole = sum(k == "dig" for k, _ in toks[:i]) > 1
    whole, rest = (math.floor(a), a - math.floor(a)) if has_whole else (0, a)
    fixed = "".join(x for k, x in tail if (k == "lit" and x.isdigit()) or (k == "dig" and x.isdigit()))
    if fixed and int(fixed or 0):
        dn = int(fixed)
        nn = int(half_up(rest * dn, 0))
    else:
        most, best = 10 ** len(den) - 1, (0, 1)
        err = rest
        for q in range(1, most + 1):
            p = round(rest * q)
            if abs(rest - p / q) < err - 1e-12:
                best, err = (p, q), abs(rest - p / q)
        nn, dn = best
    if has_whole and nn == dn:
        whole, nn = whole + 1, 0
    w = f"{whole}" if whole or not nn else ""
    if has_whole and not nn:
        return neg + w + " " * (2 * len(den) + 2)
    return neg + (w + " " if has_whole else "") + f"{nn}/{dn}"


def _number(v: float, s: dict, minus: bool) -> str:
    toks = s["toks"]
    if any(k == "general" for k, _ in toks):
        return "".join(general(v) if k == "general" else x if k in ("lit", "%") else "" for k, x in toks)
    if not any(k == "dig" for k, _ in toks):
        return ("-" if minus and v < 0 and toks else "") + "".join(x if k in ("lit", "%", ",", ".") else "" for k, x in toks)
    neg = "-" if v < 0 and minus else ""
    if any(k == "/" for k, _ in toks):
        return _frac(v, toks, neg)
    a = abs(v) * 100 ** s["pct"]
    digs = [i for i, (k, _) in enumerate(toks) if k == "dig"]
    dot = next((i for i, (k, _) in enumerate(toks) if k == "." and (i > digs[0] or i + 1 in digs)), None)
    exp = next((i for i, (k, _) in enumerate(toks) if k == "exp"), None)
    wi = [i for i in digs if (dot is None or i < dot) and (exp is None or i < exp)]
    fi = [i for i in digs if dot is not None and i > dot and (exp is None or i < exp)]
    comma = any(k == "," for i, (k, _) in enumerate(toks) if wi and wi[0] < i < wi[-1])
    last = (fi or wi or digs)[-1]
    scale = 0
    for i in range(last + 1, len(toks)):
        if toks[i][0] != ",":
            break
        scale += 1
    if not fi and dot is not None:
        for i in range(wi[-1] + 1 if wi else 0, dot):
            scale += toks[i][0] == ","
    a /= 1000 ** scale
    fp = "".join(toks[i][1] for i in fi)
    wp = "".join(toks[i][1] for i in wi)
    e = 0
    if exp is not None:
        step = max(1, len(wp)) if wp.count("0") + wp.count("#") > 1 and "#" in wp else 1
        if a:
            e = math.floor(math.log10(a))
            e = (e // step) * step if step > 1 else e - max(0, wp.count("0") - 1)
            if half_up(a / 10.0 ** e, len(fp)) >= 10 ** max(step, wp.count("0")):
                e += step
        a = a / 10.0 ** e
    d = half_up(a, len(fp))
    if d == 0 and not e:
        neg = ""
    w, _, f = f"{d:f}".partition(".")
    f = f.ljust(len(fp), "0")
    keep = len(f)
    while keep and fp[keep - 1] != "0" and f[keep - 1] == "0":
        keep -= 1
    f = f[:keep] + "".join(" " for c in fp[keep:] if c == "?")
    out, done, fpos = [], False, 0
    ws = _digits(wp, w, comma)
    many = len(wi) > 1 and not comma                          # 000-0000: the digits are dealt out over the groups
    left = w.lstrip("0").rjust(len(wp), "\0") if many else ""
    for i, (k, x) in enumerate(toks):
        if k == "lit":
            out.append(x)
        elif k == "%":
            out.append("%")
        elif k == "dig" and i in wi:
            if many:
                n = len(x) + (len(left) - len(wp) if i == wi[0] else 0)
                part, left = left[:n], left[n:]
                out.append("".join(("0" if ph == "0" else "") if c == "\0" else c for c, ph in zip(part, x.rjust(n, "#"), strict=False)))
            elif not done:
                out.append(ws)
                done = True
        elif k == "." and i == dot:
            out.append(("" if wi else w if w != "0" else "") + "." if f or fp or True else "")
        elif k == "dig" and i in fi:
            out.append(f[fpos:fpos + len(x)])
            fpos += len(x)
        elif k == "exp":
            sign = "-" if e < 0 else "+" if x[1] == "+" else ""
            out.append(f"E{sign}{abs(e):0{len(x) - 2}d}")
    s = "".join(out)
    return neg + s


def show(v, code: str = "General", d1904: bool = False) -> tuple[str, str | None]:
    """(text, colour of the format or None)."""
    if v is None:
        return "", None
    if isinstance(v, bool):
        return ("TRUE" if v else "FALSE"), None
    if not isinstance(v, (int, float)):
        t = str(v)
        if code in ("General", "@") or not isinstance(v, str):
            return t, None
        secs = _sections(code)
        s = secs[3] if len(secs) > 3 else next((x for x in secs if any(k == "text" for k, _ in x["toks"])), None)
        if not s:
            return t, None
        return "".join(t if k == "text" else x if k == "lit" else "" for k, x in s["toks"]), s["colour"]
    if isinstance(v, float) and not math.isfinite(v):
        return "#NUM!", None
    if code == "General":
        return general(v), None
    if code == "@":
        return plain(v), None
    secs = _sections(code)
    if len(secs) == 1 and any(k == "text" for k, _ in secs[0]["toks"]):
        return "".join(plain(v) if k == "text" else x if k == "lit" else "" for k, x in secs[0]["toks"]), secs[0]["colour"]
    if len(secs) == 4 or (len(secs) > 1 and any(k == "text" for k, _ in secs[-1]["toks"])):
        secs = secs[:3] if len(secs) == 4 else secs[:-1]
    s, x = _pick(v, secs)
    if s is None:
        return "#" * 8, None
    if s["date"]:
        t = _date(x, s, d1904)
        return ("#" * 8 if t is None else t), s["colour"]
    return _number(x, s, x < 0), s["colour"]


# ---------- the way back: what a person types

NUM = re.compile(r"([+-]?)\s*([¥￥$€£]?)\s*(\d{1,3}(?:,\d{3})+|\d+)?(\.\d*)?(?:[eE]([+-]?\d+))?\s*(%?)")
DATE = re.compile(r"(\d{4})\s*[-/.年]\s*(\d{1,2})\s*(?:[-/.月]\s*(\d{1,2})\s*日?|月)?(?:[ T]+(\d{1,2}):(\d{2})(?::(\d{2}))?)?")
SHORT = re.compile(r"(\d{1,2})(?:/|-|月)(\d{1,2})日?")
TIME = re.compile(r"(\d{1,3}):([0-5]\d)(?::([0-5]\d))?")


def typed(text: str, today: dt.date | None = None):
    """(value, number format or None) as Excel reads what was typed. A formula is not for this function."""
    t = text.strip().translate({ord(a): b for a, b in zip("０１２３４５６７８９．％－：／", "0123456789.%-:/", strict=True)})
    if not t:
        return (None if text == "" else text), None
    if text.startswith("'"):
        return text[1:], None
    if t.upper() in ("TRUE", "FALSE"):
        return t.upper() == "TRUE", None
    par = re.fullmatch(r"\(([\d,.]+)\)", t)
    if (m := NUM.fullmatch("-" + par[1] if par else t)) and (m[3] or (m[4] and m[4] != ".")):
        sign, cur, whole, frac, e, pct = m.groups()
        raw = (whole or "0").replace(",", "")
        if len(raw) > 15 and not e and not frac:             # a card or ID number: Excel would eat its last digits, so it stays text
            return text, None
        s = raw + (frac if frac and frac != "." else "") + (f"e{e}" if e else "")
        v = float(s) if ("." in s or "e" in s) else int(s)
        if abs(v) > 9.99e307:
            return text, None
        v = -v if sign == "-" else v
        n = len(frac) - 1 if frac else 0
        if pct:
            v = float(Decimal(str(v)) / 100)
            return (int(v) if v == int(v) else v), "0.00%" if n else "0%"
        if cur:
            return v, f'"{cur}"#,##0' + (".00" if n else "")
        if whole and "," in whole:
            return v, "#,##0.00" if n else "#,##0"
        return v, "0.00E+00" if e else None
    if m := DATE.fullmatch(t):
        y, mo, d = int(m[1]), int(m[2]), int(m[3] or 1)
        try:
            dt.date(y, mo, d)
        except ValueError:
            return text, None
        if y < 1900:
            return text, None
        n = serial(y, mo, d)
        zh = "年" in t
        if m[4]:
            return n + (int(m[4]) * 3600 + int(m[5]) * 60 + int(m[6] or 0)) / 86400, "yyyy/m/d h:mm"
        return n, ('yyyy"年"m"月"d"日"' if m[3] else 'yyyy"年"m"月"') if zh else ("yyyy/m/d" if m[3] else "mmm-yy")
    if m := SHORT.fullmatch(t):
        y = (today or dt.date.today()).year
        try:
            dt.date(y, int(m[1]), int(m[2]))
        except ValueError:
            return text, None
        return serial(y, int(m[1]), int(m[2])), 'm"月"d"日"'
    if (m := TIME.fullmatch(t)) and int(m[1]) < 1000:
        v = (int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3] or 0)) / 86400
        return v, "[h]:mm:ss" if v >= 1 else "h:mm:ss" if m[3] else "h:mm"
    return text, None


def editable(v, code: str = "General", d1904: bool = False) -> str:
    """What the formula bar shows for a value, so that typing it back gives the same cell."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        if is_date(code) and 0 <= v < 2958466:
            f = v - math.floor(v)
            t = show(v, "h:mm:ss" if f else "yyyy/m/d", d1904)[0]
            return t if not f or v < 1 else show(math.floor(v), "yyyy/m/d", d1904)[0] + " " + t
        if "%" in code and abs(v) < 1e10:
            return plain(float(Decimal(f"{v:.15g}") * 100)) + "%"
        return plain(v)
    t = str(v)
    return "'" + t if isinstance(v, str) and (t.startswith(("=", "'")) or (t and typed(t)[0] != t and code != "@")) else t
