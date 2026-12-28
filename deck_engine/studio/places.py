"""Known countries and major regions. A term is a place only if it matches this list."""
from __future__ import annotations

# zh|en|alias...  longest alias wins when scanning a query.
TABLE = """
中国|China|PRC
美国|United States|USA|US|America
英国|United Kingdom|UK|Britain|Great Britain
日本|Japan
德国|Germany
法国|France
韩国|South Korea|Korea
朝鲜|North Korea
印度|India
巴西|Brazil
俄罗斯|Russia
加拿大|Canada
澳大利亚|Australia
意大利|Italy
西班牙|Spain
墨西哥|Mexico
土耳其|Turkey
沙特|Saudi Arabia
南非|South Africa
阿根廷|Argentina
马来西亚|Malaysia
新加坡|Singapore
越南|Vietnam
泰国|Thailand
菲律宾|Philippines
印尼|Indonesia
柬埔寨|Cambodia
老挝|Laos
缅甸|Myanmar
文莱|Brunei
欧盟|European Union|EU
欧洲|Europe
东盟|ASEAN
亚洲|Asia
非洲|Africa
中东|Middle East
北美|North America
南美|South America
拉美|Latin America
大洋洲|Oceania
亚太|Asia-Pacific
台湾|Taiwan
香港|Hong Kong
澳门|Macau
葡萄牙|Portugal
挪威|Norway
瑞典|Sweden
瑞士|Switzerland
荷兰|Netherlands|Holland
比利时|Belgium
丹麦|Denmark
芬兰|Finland
希腊|Greece
爱尔兰|Ireland
奥地利|Austria
捷克|Czechia|Czech Republic
匈牙利|Hungary
罗马尼亚|Romania
乌克兰|Ukraine
智利|Chile
新西兰|New Zealand
以色列|Israel
阿联酋|United Arab Emirates|UAE
卡塔尔|Qatar
埃及|Egypt
尼日利亚|Nigeria
肯尼亚|Kenya
巴基斯坦|Pakistan
孟加拉|Bangladesh
蒙古|Mongolia
伊朗|Iran
伊拉克|Iraq
哥伦比亚|Colombia
秘鲁|Peru
波兰|Poland
英格兰|England
苏格兰|Scotland
威尔士|Wales
"""

_BY: dict[str, tuple[str, ...]] = {}
_NEEDLES: list[str] = []


def _build() -> None:
    _BY.clear()
    groups = []
    for line in TABLE.splitlines():
        ali = tuple(a.strip() for a in line.split("|") if a.strip())
        if len(ali) < 2:
            continue
        groups.append(ali)
        for a in ali:
            _BY[a.lower()] = ali
    _NEEDLES[:] = sorted(_BY, key=len, reverse=True)


_build()


def forms(name: str) -> tuple[str, ...]:
    return _BY.get((name or "").lower(), ((name or ""),))


def in_query(q: str) -> list[str]:
    """Known place names that appear in q, longest first, no overlap."""
    raw, found, used = q or "", [], []
    low = raw.lower()
    for n in _NEEDLES:
        i = 0
        while True:
            j = low.find(n, i)
            if j < 0:
                break
            span = (j, j + len(n))
            if any(span[0] < b and a < span[1] for a, b in used):
                i = j + 1
                continue
            used.append(span)
            found.append(raw[j:j + len(n)])
            i = j + len(n)
    out, seen = [], set()
    for x in found:
        k = x.lower()
        if k not in seen:
            seen.add(k)
            out.append(x)
    return out
