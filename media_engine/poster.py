"""The type layer: a poster spec as one HTML page. The page the person sees live and the page that is printed are the
same page, so what they check on screen is what comes out.

Nothing here is drawn by a model. Words are text nodes, the QR code is computed (segno), the logo is the person's own
file, icons are the engine's own set. Every piece of text carries data-f (where it lives in the spec): the check reads
it back, and a click on it in the studio jumps to its field.
"""
from __future__ import annotations

import re

from deck_engine import art, icons
from deck_engine.browser import WORDS_JS
from deck_engine.util import esc, mix

from . import plan

SANS = '"HarmonyOS Sans SC","Noto Sans SC","Noto Sans CJK SC","Microsoft YaHei","PingFang SC","Segoe UI",Arial,sans-serif'
SERIF = '"Noto Serif SC","Noto Serif CJK SC","Source Han Serif SC","STZhongsong","SimSun",Georgia,serif'

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{background:var(--paper)}
.poster{position:relative;width:var(--w);height:var(--h);overflow:hidden;background:var(--paper);color:var(--ink);font-family:SANS;--k:1;line-height:1.5;-webkit-font-smoothing:antialiased;word-break:keep-all;overflow-wrap:anywhere}
.art,.scrim{position:absolute;inset:0}.art img,.art svg{width:100%;height:100%;object-fit:cover;object-position:var(--focus,50% 50%);display:block}
.zone{position:absolute;display:flex;flex-direction:column;min-width:0;min-height:0}
.head{display:flex;flex-direction:column;gap:calc(var(--u)*1.6*var(--k));min-width:0}
.nb{white-space:nowrap}
.kicker{font-size:max(var(--min),calc(var(--u)*2.3*var(--k)));font-weight:600;color:var(--accent);letter-spacing:.04em}
.title{font-size:calc(var(--u)*var(--title,10)*min(1,var(--k)));line-height:1.14;font-weight:800;letter-spacing:-.01em;text-wrap:balance}
html[lang=en] .title{letter-spacing:-.025em;line-height:1.07}
.subtitle{font-size:max(var(--min),calc(var(--u)*3*var(--k)));line-height:1.45;font-weight:500;text-wrap:pretty}
.lines{list-style:none;display:flex;flex-direction:column;gap:calc(var(--u)*1*var(--k));font-size:max(var(--min),calc(var(--u)*2.55*var(--k)))}
.lines li{display:grid;grid-template-columns:calc(var(--u)*2.2*var(--k)) minmax(0,1fr);text-wrap:pretty}
.lines li::before{content:"";width:calc(var(--u)*.7*var(--k));height:calc(var(--u)*.7*var(--k));margin-top:.52em;background:var(--mark,var(--accent))}
.facts{display:grid;gap:calc(var(--u)*1.7*var(--k)) calc(var(--u)*3*var(--k));grid-template-columns:var(--cols,1fr)}
.fact{display:grid;grid-template-columns:calc(var(--u)*4.2*var(--k)) minmax(0,1fr);align-content:start;grid-template-rows:auto auto}
.fact svg{width:calc(var(--u)*2.9*var(--k));height:calc(var(--u)*2.9*var(--k));grid-row:1/3;color:var(--mark,var(--accent));align-self:start;margin-top:calc(var(--u)*.35*var(--k))}
.fact .fk{font-size:max(var(--min),calc(var(--u)*1.85*var(--k)));line-height:1.3;color:var(--dim,var(--muted))}
.fact .fv{font-size:max(var(--min),calc(var(--u)*2.75*var(--k)));line-height:1.32;font-weight:650;font-variant-numeric:tabular-nums;grid-column:2}
.cta{align-self:flex-start;font-size:max(var(--min),calc(var(--u)*2.6*var(--k)));font-weight:700;background:var(--accent);color:var(--on);padding:.55em 1.1em;border-radius:.3em}
.foot{display:flex;align-items:flex-end;gap:calc(var(--u)*2.4);margin-top:auto;padding-top:calc(var(--u)*2.2*var(--k))}
.foot .ft{flex:1;min-width:0;display:flex;flex-direction:column;gap:.35em;font-size:max(var(--min),calc(var(--u)*1.85));line-height:1.4;color:var(--dim,var(--muted))}
.sign{font-weight:650;color:var(--fg,var(--ink));font-size:max(var(--min),calc(var(--u)*2.2))}
.logo{max-height:calc(var(--u)*5);max-width:calc(var(--u)*24);object-fit:contain;object-position:left bottom;display:block}
.qr{flex:none;background:#fff;padding:calc(var(--u)*.9);width:calc(var(--u)*13.5);height:calc(var(--u)*13.5)}.qr svg{display:block;width:100%;height:100%}
.duo{flex:1;min-height:0;display:flex;align-items:flex-end;gap:calc(var(--u)*3)}.duo .gap{flex:1;min-width:0;align-self:stretch}.duo .foot{padding-top:0}
.L-cover .duo{flex:none}
.pad{padding:calc(var(--u)*7)}
.grow{flex:1;min-height:0}
.gap{display:flex;flex-direction:column;gap:calc(var(--u)*3*var(--k))}

/* cover: the picture is the page */
.L-cover{--fg:#fff;--dim:rgba(255,255,255,.88);--mark:#fff;color:var(--fg)}
.L-cover.light{--fg:#14161A;--dim:#33373F;--mark:var(--accent)}
.L-cover .zone{inset:0;padding:calc(var(--u)*7);gap:calc(var(--u)*3.4*var(--k));justify-content:flex-end}
.L-cover.top .zone{justify-content:flex-start}
.L-cover .kicker{color:var(--fg)}
.L-cover .foot{margin-top:0}.L-cover.top .foot{margin-top:auto}
.L-cover .rule{width:calc(var(--u)*9);height:calc(var(--u)*.8);background:var(--accent)}
.wide.L-cover .head,.wide.L-cover .lines{max-width:62%}
/* split: picture, a solid block with the title, then the facts */
.L-split .art{inset:0 0 auto 0;height:var(--pic,44%)}
.L-split .zone{inset:var(--pic,44%) 0 0 0}
.L-split .block{background:var(--accent);color:var(--on);--fg:var(--on);padding:calc(var(--u)*4.6*var(--k)) calc(var(--u)*7)}
.L-split .block .kicker{color:var(--on)}
.L-split .rest{flex:1;min-height:0;display:flex;flex-direction:column;gap:calc(var(--u)*2.8*var(--k));padding:calc(var(--u)*4.4*var(--k)) calc(var(--u)*7) calc(var(--u)*6)}
.wide.L-split .art{inset:0 0 0 auto;width:42%;height:100%}
.wide.L-split .zone{inset:0 42% 0 0}
/* frame: paper margin, picture in a frame, serif title */
.L-frame{background:var(--soft)}
.L-frame .art{inset:calc(var(--u)*6) calc(var(--u)*6) auto calc(var(--u)*6);height:var(--pic,50%)}
.L-frame .zone{inset:calc(var(--pic,50%) + var(--u)*10) calc(var(--u)*6) calc(var(--u)*6) calc(var(--u)*6);gap:calc(var(--u)*2.6*var(--k))}
.L-frame .title{font-family:SERIF;font-weight:700}
.L-frame .facts{border-top:max(2px,calc(var(--u)*.2)) solid var(--ink);padding-top:calc(var(--u)*2.4*var(--k))}
.wide.L-frame .art{inset:calc(var(--u)*6) auto calc(var(--u)*6) calc(var(--u)*6);width:44%;height:auto}
.wide.L-frame .zone{inset:calc(var(--u)*6) calc(var(--u)*7) calc(var(--u)*6) calc(44% + var(--u)*12)}
/* type: the title is the picture */
.L-type .zone{inset:0}
.L-type .up{padding:calc(var(--u)*7) calc(var(--u)*7) calc(var(--u)*4*var(--k));flex:1.35;min-height:0;display:flex;flex-direction:column;justify-content:space-between;gap:calc(var(--u)*3*var(--k))}
.L-type .down{background:var(--accent);color:var(--on);--mark:var(--on);--dim:var(--on);--fg:var(--on);padding:calc(var(--u)*5*var(--k)) calc(var(--u)*7) calc(var(--u)*6);display:flex;flex-direction:column;gap:calc(var(--u)*3*var(--k));flex:1;min-height:0}
.L-type .down .cta{background:var(--on);color:var(--accent)}
.wide.L-type .zone{flex-direction:row}.wide.L-type .up{flex:1.5}
/* notice: the formal one */
.L-notice{border-top:calc(var(--u)*2.2) solid var(--accent)}
.L-notice .zone{inset:0;padding:calc(var(--u)*7) calc(var(--u)*9);gap:calc(var(--u)*4*var(--k))}
.L-notice .head{border-bottom:max(2px,calc(var(--u)*.24)) solid var(--ink);padding-bottom:calc(var(--u)*3.4*var(--k))}
.L-notice .lines{font-size:calc(var(--u)*2.9*var(--k));line-height:1.75;gap:calc(var(--u)*1.2*var(--k))}
.L-notice .lines li{display:block}.L-notice .lines li::before{display:none}
.L-notice .facts{background:var(--soft);padding:calc(var(--u)*3.2*var(--k))}
.L-notice .sign{margin-top:auto;align-self:flex-end;text-align:right;font-size:calc(var(--u)*2.7*var(--k))}
/* honour: centred, a border, colour */
.L-honour .edge{position:absolute;inset:calc(var(--u)*3.4);border:calc(var(--u)*.45) solid var(--accent);outline:max(1px,calc(var(--u)*.14)) solid var(--accent);outline-offset:calc(var(--u)*-1.5)}
.L-honour .zone{inset:0;padding:calc(var(--u)*10) calc(var(--u)*10) calc(var(--u)*9);align-items:center;text-align:center;gap:calc(var(--u)*3.6*var(--k));justify-content:center}
.L-honour .head{align-items:center}.L-honour .title{color:var(--accent)}.L-honour .kicker{color:var(--ink)}
.L-honour .lines{align-items:center}.L-honour .lines li{display:block}.L-honour .lines li::before{display:none}
.L-honour .rule{width:calc(var(--u)*22);height:max(2px,calc(var(--u)*.24));background:var(--accent)}
.L-honour .cta{align-self:center}.L-honour .facts{text-align:left}
.L-honour .foot{margin-top:0;align-self:stretch;justify-content:center}.L-honour .foot .ft{flex:0 1 auto;text-align:center;align-items:center}
/* agenda: rows a person can find their time in */
.L-agenda .zone{inset:0}
.L-agenda .block{background:var(--accent);color:var(--on);--fg:var(--on);--mark:var(--on);--dim:var(--on);padding:calc(var(--u)*6*var(--k)) calc(var(--u)*7);display:flex;flex-direction:column;gap:calc(var(--u)*3*var(--k))}
.L-agenda .block .kicker{color:var(--on)}
.L-agenda .rows{flex:1;min-height:0;display:flex;flex-direction:column;padding:calc(var(--u)*2.4*var(--k)) calc(var(--u)*7)}
.L-agenda .row{flex:1;max-height:calc(var(--u)*17*var(--k));display:grid;grid-template-columns:calc(var(--u)*19*var(--k)) minmax(0,1fr) auto;gap:calc(var(--u)*2.4);align-items:center;border-bottom:max(1px,calc(var(--u)*.12)) solid MIXLINE;padding:calc(var(--u)*1.1*var(--k)) 0}
.L-agenda .row:last-child{border-bottom:0}
.L-agenda .ra{font-size:max(var(--min),calc(var(--u)*2.6*var(--k)));font-weight:700;color:var(--accent);font-variant-numeric:tabular-nums}
.L-agenda .rw{font-size:max(var(--min),calc(var(--u)*2.9*var(--k)));font-weight:650;line-height:1.35;text-wrap:pretty}
.L-agenda .rp{font-size:max(var(--min),calc(var(--u)*2.3*var(--k)));color:var(--muted);text-align:right}
.L-agenda .tail{padding:0 calc(var(--u)*7) calc(var(--u)*5)}
.wide.L-agenda .zone{flex-direction:row}.wide.L-agenda .block{width:36%}.wide.L-agenda .right{flex:1;min-width:0;display:flex;flex-direction:column}
/* figure: one number carries the page */
.L-figure .art{inset:auto 0 0 0;height:34%;opacity:.5}
.L-figure .zone{inset:0;padding:calc(var(--u)*7);justify-content:space-between;gap:calc(var(--u)*3*var(--k))}
.L-figure .num{margin-left:-.045em;font-size:calc(var(--u)*var(--fig,30)*var(--k));line-height:.95;font-weight:800;letter-spacing:-.04em;color:var(--accent);white-space:nowrap;font-variant-numeric:tabular-nums}
.L-figure .num .un{font-size:.36em;letter-spacing:0;margin-left:.12em}
.L-figure .lab{font-size:calc(var(--u)*4*var(--k));font-weight:650;line-height:1.35;margin-top:calc(var(--u)*1.6*var(--k))}
.wide.L-figure .zone{display:grid;grid-template-columns:1fr 1.1fr;grid-template-rows:auto 1fr;column-gap:calc(var(--u)*6)}.wide.L-figure .fig{grid-column:2;grid-row:1/3;align-self:center}.wide.L-figure .gap{align-self:end}
.mark{position:absolute;right:calc(var(--u)*1.6);bottom:calc(var(--u)*1.1);font-size:var(--min);line-height:1.2;color:var(--fg,var(--muted))}
"""

# The biggest type at which everything still fits its zone. Runs in the live preview and in the printing browser.
FIT_JS = r"""
(doc) => {
  const p = doc.querySelector('.poster'); if (!p) return 1;
  const zone = p.querySelector('.zone');
  const over = () => {
    if (zone.scrollHeight > zone.clientHeight + 1 || zone.scrollWidth > zone.clientWidth + 1) return true;
    const z = zone.getBoundingClientRect(), cs = doc.defaultView.getComputedStyle(zone);
    const bot = z.bottom - parseFloat(cs.paddingBottom), right = z.right - parseFloat(cs.paddingRight);
    for (const el of zone.querySelectorAll('.up,.down,.rest,.block,.rows,.tail,.right,.duo,.duo .gap,.foot,.facts,.lines,.head,.row')) {
      // a tight line-height makes .head and .lines report a few px of glyph box: only boxes with a set height count
      const tall = /\b(up|down|rest|rows|tail|right|duo)\b/.test(el.className) && el.scrollHeight > el.clientHeight + 2;
      if (tall || el.scrollWidth > el.clientWidth + 2) return true;
      const r = el.getBoundingClientRect(); if (r.bottom > bot + 1.5 || r.right > right + 1.5) return true;
    }
    for (const box of zone.querySelectorAll('.up,.down,.rest,.block,.rows,.tail,.duo,.duo .gap')) {
      const b = box.getBoundingClientRect(), s = doc.defaultView.getComputedStyle(box), low = b.bottom - parseFloat(s.paddingBottom);
      for (const c of box.children) if (c.getBoundingClientRect().bottom > low + 1.5) return true;
    }
    const kids = [...zone.children].map(e => e.getBoundingClientRect());
    for (let i = 1; i < kids.length; i++) if (kids[i].top < kids[i-1].bottom - 1 && kids[i].left < kids[i-1].right - 1) return true;
    const max = +p.dataset.titleLines || 3;
    const t = p.querySelector('.title');
    if (t && t.getBoundingClientRect().height > max * parseFloat(doc.defaultView.getComputedStyle(t).lineHeight) + 4) return true;
    const n = p.querySelector('.num'); if (n) { const g = doc.createRange(); g.selectNodeContents(n); if (g.getBoundingClientRect().right > n.parentElement.getBoundingClientRect().right + 1) return true; }
    return false;
  };
  let k = +p.dataset.max || 1.4;
  for (; k > 0.5; k -= 0.025) { p.style.setProperty('--k', k.toFixed(3)); if (!over()) break; }
  p.dataset.k = k.toFixed(3); p.dataset.fits = k > 0.5 ? '1' : '0';
  return k;
}
"""


def fit_script() -> str:
    """Served to the studio page: the same word breaking and fitting as the printing browser."""
    # the browser's version works on `document`; the page works on the document inside a frame
    words = WORDS_JS.strip().replace("(sel) =>", "(sel, document) =>", 1)
    return f"window.mediaFit = (doc) => {{ ({words})('.title,.subtitle,.lines li,.lab', doc); return ({FIT_JS.strip()})(doc); }};\n"


def unit(size: str) -> float:
    z = plan.SIZES[size]
    return min(z["w"], z["h"]) / 100


def colours(spec: dict) -> dict:
    paper, ink, muted, accent, on, soft = plan.PALETTES[spec["palette"]]
    if spec.get("accent"):
        from deck_engine.util import on_color
        accent = spec["accent"]
        on = on_color(accent)
        soft = mix(paper, accent, 0.09)
    return {"paper": paper, "ink": ink, "muted": muted, "accent": accent, "on": on, "soft": soft}


def qr_svg(link: str) -> str:
    import segno
    return segno.make(link, error="m", micro=False).svg_inline(border=1, scale=8, omitsize=True)


BASE = {"cover": (9, 15), "split": (8, 13), "frame": (7.6, 12), "type": (11, 24), "notice": (6.6, 9.5), "honour": (9, 15), "agenda": (6.4, 10), "figure": (6, 9)}


def title_size(title: str, layout: str, width: float) -> float:
    """In units: one line across when the words are few, else the layout's own size over two or three lines."""
    from deck_engine.util import text_width
    em = text_width(title, 100, True) / 100
    low, high = BASE[layout]
    if width / em >= low:
        return round(min(high, width / em * .97), 2)
    return round(max(low * .8, min(low * (1.8 if layout == "type" else 1.25), width / em * 1.9)), 2)


def _ease(rgb: str, a: float, end: float) -> str:
    """A scrim with no visible edge: full strength under the words, then a smooth fall to nothing."""
    hold = end * .5
    stops = [f"rgba({rgb},{a:.3f}) 0", f"rgba({rgb},{a:.3f}) {hold:.0f}%"]
    for i in range(1, 9):
        x = i / 8
        stops.append(f"rgba({rgb},{a * (1 - x * x * (3 - 2 * x)):.3f}) {hold + (end - hold) * x:.0f}%")
    return ",".join(stops)


def _t(cls: str, f: str, text: str, tag: str = "div") -> str:
    return f'<{tag} class="t {cls}" data-f="{f}">{esc(text)}</{tag}>' if text else ""


def _head(t: dict, rule: str = "") -> str:
    return '<div class="head">' + _t("kicker", "kicker", t.get("kicker", "")) + _t("title", "title", t["title"], "h1") + rule + _t("subtitle", "subtitle", t.get("subtitle", "")) + "</div>"


def _lines(t: dict) -> str:
    rows = "".join(f'<li><span class="t" data-f="lines.{i}">{esc(x)}</span></li>' for i, x in enumerate(t.get("lines") or []))
    return f'<ul class="lines">{rows}</ul>' if rows else ""


KEEP = re.compile(r"\d{1,2}[:：]\d{2}(?:\s?[-–~～]\s?\d{1,2}[:：]\d{2})")        # a time range is one word: it never breaks at its hyphen


def _facts(t: dict, cols: int = 1) -> str:
    fs = t.get("facts") or []
    if not fs:
        return ""
    out = ""
    for i, f in enumerate(fs):
        ic = icons.svg(f["icon"] if icons.has(f["icon"], "lucide") else "info", 32, "currentColor", 1.9, "lucide")
        out += f'<div class="fact">{ic}{_t("fk", f"facts.{i}.k", f.get("k", ""), "span")}{KEEP.sub(r'<span class="nb">\g<0></span>', _t("fv", f"facts.{i}.v", f["v"], "span"))}</div>'
    return f'<div class="facts" style="--cols:repeat({min(cols, len(fs))},minmax(0,1fr))">{out}</div>'


def _foot(spec: dict, logo: str | None, sign: bool = True) -> str:
    t = spec["text"]
    left = (f'<img class="logo" src="{esc(logo)}" alt="">' if logo else "") + (_t("sign", "sign", t.get("sign", "")) if sign else "") + _t("", "foot", t.get("foot", ""))
    qr = f'<div class="qr" data-link="{esc(spec["link"])}">{qr_svg(spec["link"])}</div>' if spec.get("link") else ""
    return f'<div class="foot"><div class="ft">{left}</div>{qr}</div>' if left or qr else ""


def _duo(spec: dict, logo: str | None, *parts: str) -> str:
    """The rest of the words, with the QR code beside them when there is one: a row of its own would push the type smaller."""
    foot = _foot({**spec, "link": ""}, logo)
    if not spec.get("link"):
        return "".join(parts) + foot
    qr = f'<div class="qr" data-link="{esc(spec["link"])}">{qr_svg(spec["link"])}</div>'
    return f'<div class="duo"><div class="gap">{"".join(parts)}{foot}</div>{qr}</div>'


def _own_art(spec: dict, c: dict) -> str:
    z = plan.SIZES[spec["size"]]
    kind = spec.get("art") if spec.get("art") in art.KINDS else plan.USES[spec["use"]][5]
    pal = {"paper": c["paper"], "ink": c["ink"], "accent": c["accent"], "accent2": c["muted"], "muted": c["muted"], "line": mix(c["paper"], c["ink"], .15),
           "card": c["soft"], "accent_soft": c["soft"]}
    return art.svg(kind, z["w"], z["h"], pal, str(spec.get("seed") or 1))


def html(spec: dict, art_src: str | None = None, logo: str | None = None, look: dict | None = None) -> str:
    """`look` is what the picture asks for: {"tone": "dark"|"light", "scrim": 0..1, "focus": "50% 40%", "ai": bool}."""
    look = look or {}
    z, t, c, L = plan.SIZES[spec["size"]], plan.shown(spec), colours(spec), spec["layout"]
    wide = z["w"] / z["h"] > 1.3
    u = unit(spec["size"])
    v = {"w": f'{z["w"]}px', "h": f'{z["h"]}px', "u": f"{u:.2f}px", "min": f'{z["min"]}px', "focus": look.get("focus") or "50% 50%", **c}
    cls = [f"L-{L}", "wide" if wide else "tall"]
    pic = ""
    if plan.LAYOUTS[L]["pic"]:
        pic = '<div class="art">' + (f'<img src="{esc(art_src)}" alt="">' if art_src else _own_art(spec, c)) + "</div>"
    f1, f2, foot = _facts(t), _facts(t, 3 if wide else 2), _foot(spec, logo)
    v["title"] = title_size(t["title"], L, {"wide": {"cover": .62, "split": .58, "frame": .42, "type": .6, "agenda": .36, "figure": .46}, "tall": {}}["wide" if wide else "tall"].get(L, 1) * z["w"] / u - (18 if L in ("notice", "honour") else 14))
    lines, cta = _lines(t), _t("cta", "cta", t.get("cta", ""))
    n = sum(bool(x) for x in (lines, t.get("facts"), foot, cta)) + len(t.get("lines") or []) // 3
    if L == "cover":
        tone = look.get("tone") or "dark"
        cls += [tone if tone == "light" else "dark", spec.get("align") or "bottom"]
        a = float(look.get("scrim", .55))
        rgb = "255,255,255" if tone == "light" else "8,10,14"
        side = "to bottom" if spec.get("align") == "top" else "to top"
        end = min(125, 62 + 8 * n)
        pic += f'<div class="scrim" style="background:linear-gradient({side},{_ease(rgb, a, end)})"></div>'
        body = f'<div class="zone">{_head(t, "<div class=rule></div>")}{_duo(spec, logo, lines, f2, cta)}</div>'
    elif L == "split":
        v["pic"] = f"{max(30, 46 - 3 * n)}%"
        body = f'<div class="zone"><div class="block">{_head(t)}</div><div class="rest">{_duo(spec, logo, lines, _facts(t, 2 if (wide and not spec.get("link")) or len(t.get("facts") or []) > 3 else 1), cta)}</div></div>'
    elif L == "frame":
        v["pic"] = f"{max(34, 54 - 4 * n)}%"
        body = f'<div class="zone">{_head(t)}{_duo(spec, logo, lines, f2, cta)}</div>'
    elif L == "type":
        up = _t("kicker", "kicker", t.get("kicker", "")) or "<span></span>"
        has = bool(lines or f1 or cta or foot)
        down = f'<div class="down">{_duo(spec, logo, lines, f1, cta)}</div>' if has else ""
        body = (f'<div class="zone"><div class="up">{up}<div class="head">{_t("title", "title", t["title"], "h1")}{_t("subtitle", "subtitle", t.get("subtitle", ""))}</div></div>{down}</div>')
    elif L == "notice":
        body = f'<div class="zone">{_head(t)}{lines}{f2 if wide else f1}{cta}{_t("sign", "sign", t.get("sign", ""))}{_foot(spec, logo, sign=False)}</div>'
    elif L == "honour":
        pic = f'<div class="art" style="background:repeating-conic-gradient(from 0deg at 50% 38%,{c["soft"]} 0 5deg,{c["paper"]} 5deg 10deg)"></div><div class="edge"></div>'
        body = f'<div class="zone">{_head(t, "<div class=rule></div>")}{lines}{f1}{cta}{foot}</div>'
    elif L == "agenda":
        rows = "".join(f'<div class="row">{_t("ra", f"rows.{i}.at", r.get("at", ""), "span") or "<span></span>"}{_t("rw", f"rows.{i}.what", r["what"], "span")}{_t("rp", f"rows.{i}.who", r.get("who", ""), "span")}</div>'
                       for i, r in enumerate(t.get("rows") or []))
        tail = f'<div class="tail">{lines}{cta}{foot}</div>' if lines or cta or foot else ""
        inner = f'<div class="rows">{rows}</div>{tail}'
        body = f'<div class="zone"><div class="block">{_head(t)}{f2 if not wide else f1}</div>{f"<div class=right>{inner}</div>" if wide else inner}</div>'
    else:       # figure
        import re
        fig = t["figure"]
        m = re.match(r"^([\d.,]+)\s*(.*)$", fig["value"])
        num = f'{esc(m.group(1))}<span class="un">{esc(m.group(2))}</span>' if m and m.group(2) else esc(fig["value"])
        size = len(m.group(1)) + .45 * len(m.group(2)) if m else len(fig["value"])
        v["fig"] = str(round(min(46, (z["w"] / u * (.5 if wide else 1) - 16) / max(1, size) / .62), 1))
        pic = f'<div class="art">{_own_art({**spec, "use": "result"}, c)}</div>'
        body = (f'<div class="zone">{_head(t)}<div class="fig"><div class="t num" data-f="figure.value">{num}</div>{_t("lab", "figure.label", fig.get("label", ""))}</div>'
                f'<div class="gap">{lines}{f2}{cta}{foot}</div></div>')
    label = ""
    if look.get("ai") and spec.get("ai_label", True) and art_src and plan.LAYOUTS[L]["pic"]:
        label = f'<div class="t mark" data-f="ai">{"图片由 AI 生成" if spec["lang"] == "zh" else "Picture made with AI"}</div>'
    css = CSS.replace("SANS", SANS).replace("SERIF", SERIF).replace("MIXLINE", mix(c["paper"], c["ink"], .18))
    style = ";".join(f"--{k}:{x}" for k, x in v.items())
    root = f"--paper:{c['paper']}"
    return (f'<!doctype html><html lang="{"zh-CN" if spec["lang"] == "zh" else "en"}" style="{root}"><head><meta charset="utf-8"><title>{esc(t["title"])}</title><style>{css}</style></head>'
            f'<body><div class="poster {" ".join(cls)}" data-title-lines="{4 if L == "type" else 3}" data-max="{1.6 if L == "notice" else 1.4}" style="{esc(style)}">{pic}{body}{label}</div></body></html>')
