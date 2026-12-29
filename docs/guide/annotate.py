"""Marks for the guides: a box, a circle, a brace or a highlight round a control of the real page, an arrow from its label.
Every label carries the number, the exact name of the control as it stands on the screen, and what to do there.
The run stops when a mark finds nothing, when it has no name, when a typed name is not what the screen says, when two marks
carry the same name, when it does not say what to do, when labels lie on each other, or (with room=) when a label covers a part of the page. tests/test_playbook.py proves each stop."""
from __future__ import annotations

import json
import time

W = 1200

MARK_JS = r"""
({marks, clip, soft, zh}) => {
  const clean = (t) => (t || '').replace(/\s+/g, ' ').trim();
  const shown = (e) => { if (e.tagName === 'SELECT') return clean(e.selectedOptions[0]?.text); let t = ''; const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT); for (let n = w.nextNode(); n; n = w.nextNode()) if (n.parentElement.getClientRects().length && !n.parentElement.closest('script,style')) t += n.data + ' '; return clean(t); };
  const own = (e) => clean(e.getAttribute('aria-label')) || clean(e.title);
  const kind = (e) => { const t = e.tagName, r = e.getAttribute('role'); return t === 'SELECT' ? ['下拉框', 'list'] : t === 'TEXTAREA' || t === 'INPUT' && !/^(range|checkbox|radio)$/.test(e.type) ? ['输入框', 'box'] : t === 'INPUT' && e.type === 'range' ? ['滑杆', 'slider'] : t === 'INPUT' ? ['勾选框', 'tick box'] : r === 'tab' ? ['页签', 'tab'] : t === 'BUTTON' || t === 'A' && /\bbtn\b/.test(e.className) ? ['按钮', 'button'] : t === 'A' ? ['链接', 'link'] : ['', '']; };
  const seen = {}, names = {}, wrong = [];
  for (const m of marks) {
    const e = [].concat(m.on).map(s => [...document.querySelectorAll(s)].find(x => x.getClientRects().length)).find(Boolean); if (!e) continue;
    const said = [shown(e), own(e), clean(e.placeholder), clean(e.value)].filter(Boolean);
    let name = '';
    if (m.name) { name = m.name; if (!said.some(t => t.includes(name))) wrong.push(`${m.n}: "${name}" is not on the page there (it says: ${said.join(' | ').slice(0, 80) || 'nothing'})`); }      // a name somebody typed must stand on the control
    else if (m.area) name = m.area;                                                                      // a region has no words of its own: it is named, and told apart by "区域 / area"
    else { name = shown(e) || own(e) || clean(e.placeholder); if (!name || name.length > 26) wrong.push(`${m.n}: no short name on the page to read (${name.slice(0, 60) || 'none'}); give name= or area=`); }
    const k = m.area ? ['区域', 'area'] : m.kind || kind(e);
    if (!clean(m.text)) wrong.push(`${m.n}: "${name}" does not say what to do or see there`);
    if (seen[name]) wrong.push(`${m.n}: "${name}" is also mark ${seen[name]}`); seen[name] = m.n;
    names[m.n] = name; m.label = (zh ? `「${name}」${k[0]}` : `"${name}" ${k[1]}`).trim(); m.say = clean(m.text);
  }
  document.querySelector('#gmarks')?.remove();
  const NS = 'http://www.w3.org/2000/svg', RED = '#E5342B', W = innerWidth, H = innerHeight;
  const el = (t, a, p) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); p && p.append(e); return e; };
  const svg = el('svg', {id: 'gmarks', width: W, height: H, viewBox: `0 0 ${W} ${H}`}); svg.style.cssText = 'position:fixed;inset:0;z-index:99999;pointer-events:none;font-family:"Noto Sans SC","Noto Sans CJK SC","Microsoft YaHei",Inter,sans-serif';
  const defs = el('defs', {}, svg), mk = el('marker', {id: 'gah', viewBox: '0 0 10 10', refX: 8, refY: 5, markerWidth: 5.2, markerHeight: 5.2, orient: 'auto-start-reverse'}, defs); el('path', {d: 'M0 0L10 5L0 10z', fill: RED}, mk);
  document.body.append(svg);
  const missing = [...wrong], boxes = [], todo = [];
  for (const m of marks) {
    const els = [].concat(m.on).flatMap(s => { const f = [...document.querySelectorAll(s)].filter(e => e.getClientRects().length); if (!f.length) missing.push(s); return m.all ? f : f.slice(0, 1); });
    if (!els.length) continue;
    const rs = els.map(e => e.getBoundingClientRect()), p = m.pad ?? 5;
    let x0 = Math.min(...rs.map(r => r.left)) - p, y0 = Math.min(...rs.map(r => r.top)) - p, x1 = Math.max(...rs.map(r => r.right)) + p, y1 = Math.max(...rs.map(r => r.bottom)) + p;
    x0 = Math.max(clip.x + 3, x0); y0 = Math.max(clip.y + 3, y0); x1 = Math.min(clip.x + clip.width - 3, x1); y1 = Math.min(clip.y + clip.height - 3, y1);
    if (x1 - x0 < 8 || y1 - y0 < 8) { missing.push([].concat(m.on)[0] + ' is outside the picture'); continue; }
    if (m.how === 'circle') { const r = rs[0], at = document.elementFromPoint((r.left + r.right) / 2, (r.top + r.bottom) / 2);      // a button under something else cannot be pressed
      if (!at || !(els[0].contains(at) || at.contains(els[0]) && at.closest('button,a,label') === els[0].closest('button,a,label') && at !== document.body)) { missing.push([].concat(m.on)[0] + ' is covered by something'); continue; } }
    const g = el('g', {}, svg), st = {fill: 'none', stroke: RED, 'stroke-width': 3};
    if (m.how === 'circle') el('ellipse', {cx: (x0 + x1) / 2, cy: (y0 + y1) / 2, rx: (x1 - x0) / 2 + 8, ry: (y1 - y0) / 2 + 7, ...st, 'stroke-width': 3.5}, g);
    else if (m.how === 'high') { const d = document.createElement('div'); d.className = 'ghigh'; d.style.cssText = `position:fixed;left:${x0}px;top:${y0}px;width:${x1 - x0}px;height:${y1 - y0}px;background:#FFE76B;mix-blend-mode:multiply;border-radius:6px;z-index:99998;pointer-events:none`; document.body.append(d); }
    else if (m.how === 'brace') { const s = m.side || 'left', d = 11;
      if (s === 'left' || s === 'right') { const a = s === 'left' ? x0 : x1, k = s === 'left' ? -1 : 1, my = (y0 + y1) / 2; el('path', {d: `M${a} ${y0}q${k * d} 0 ${k * d} ${d}V${my - d}q0 ${d} ${k * d} ${d}q${-k * d} 0 ${-k * d} ${d}V${y1 - d}q0 ${d} ${-k * d} ${d}`, ...st, 'stroke-linecap': 'round'}, g); }
      else { const a = s === 'top' ? y0 : y1, k = s === 'top' ? -1 : 1, mx = (x0 + x1) / 2; el('path', {d: `M${x0} ${a}q0 ${k * d} ${d} ${k * d}H${mx - d}q${d} 0 ${d} ${k * d}q0 ${-k * d} ${d} ${-k * d}H${x1 - d}q${d} 0 ${d} ${-k * d}`, ...st, 'stroke-linecap': 'round'}, g); } }
    else el('rect', {x: x0, y: y0, width: x1 - x0, height: y1 - y0, rx: 8, ...st}, g);
    todo.push({m, g, x0, y0, x1, y1});
  }
  // labels go where the page is empty: every line of text, field and button is an obstacle, and so is every mark
  const obs = [], cv = document.createElement('canvas').getContext('2d'), add = (r, w) => { if (r.width > 2 && r.height > 2 && r.right > clip.x && r.bottom > clip.y && r.left < clip.x + clip.width && r.top < clip.y + clip.height) obs.push([r.left - 3, r.top - 2, r.right + 3, r.bottom + 2, w]); };
  const tw = document.createTreeWalker(document.querySelector('.app') || document.body, NodeFilter.SHOW_TEXT);
  for (let n = tw.nextNode(); n; n = tw.nextNode()) if (n.data.trim() && n.parentElement.getClientRects().length) { const r = document.createRange(); r.selectNodeContents(n); for (const x of r.getClientRects()) add(x, 3); }
  for (const e of document.querySelectorAll('input,textarea,select')) { const r = e.getBoundingClientRect(); cv.font = getComputedStyle(e).font; const ls = (e.value || e.placeholder || '').split('\n'), lh = parseFloat(getComputedStyle(e).lineHeight) || 20;
    if (e.tagName === 'TEXTAREA') ls.forEach((t, i) => add({left: r.left + 8, top: r.top + 8 + i * lh, right: r.left + 12 + cv.measureText(t).width, bottom: Math.min(r.bottom, r.top + 8 + (i + 1) * lh), width: 9, height: 9}, 3));
    else { add({left: r.left, top: r.top, right: r.left + 14 + cv.measureText(ls[0]).width, bottom: r.bottom, width: 9, height: 9}, 3); add(r, .5); } }
  for (const e of document.querySelectorAll('button,.btn,.lay,.pal,audio,video,.bar')) add(e.getBoundingClientRect(), 2);
  for (const e of document.querySelectorAll('.canvas,.pcard,.li .im')) add(e.getBoundingClientRect(), soft);
  const over = (a, b) => Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
  const worst = [];
  todo.sort((a, b) => (b.m.how === 'circle') - (a.m.how === 'circle'));      // the smallest targets get the nearest room
  for (const {m, g, x0, y0, x1, y1} of todo) {
    const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, t = el('text', {'font-size': 18, 'font-weight': 800, fill: '#fff', 'dominant-baseline': 'central'}), t2 = el('text', {'font-size': 15, 'font-weight': 500, fill: '#fff', 'dominant-baseline': 'central'}); t.textContent = m.label || ''; t2.textContent = m.say || ''; svg.append(t, t2);
    const w = Math.max(t.getBBox().width, t2.getBBox().width), bw = 34 + (w ? w + 16 : 0), bh = 50, s = m.side || 'left', ex = m.how === 'circle' ? 10 : 2;
    const tip = m.how === 'brace' ? (s === 'left' ? [x0 - 24, cy] : s === 'right' ? [x1 + 24, cy] : s === 'top' ? [cx, y0 - 24] : [cx, y1 + 24]) : null;
    const end = (ax, ay) => { if (tip) return tip; const px = Math.min(x1 - 12, Math.max(x0 + 12, ax)), py = Math.min(y1 - 8, Math.max(y0 + 8, ay));   // the nearest point of the frame
      if (ax < x0) return [x0 - ex, py]; if (ax > x1) return [x1 + ex, py]; return ay < cy ? [px, y0 - ex] : [px, y1 + ex]; };
    let best = null;
    for (let bx = clip.x + 8; bx <= clip.x + clip.width - bw - 8; bx += 9) for (let by = clip.y + 8; by <= clip.y + clip.height - bh - 8; by += 8) {
      const ax = bx + bw / 2, ay = by + bh / 2, e = end(ax, ay), sx = Math.min(bx + bw, Math.max(bx, e[0])), sy = Math.min(by + bh, Math.max(by, e[1])), d = Math.hypot(e[0] - sx, e[1] - sy);
      if (d > 460) continue; const me = [bx - 4, by - 4, bx + bw + 4, by + bh + 4], own = over(me, [x0, y0, x1, y1]);
      if (own && m.how !== 'high' && !(m.inside)) continue;
      const inside = m.how === 'high' && own; let c = inside ? 20 : Math.abs(d - 34) * (d > 120 ? 2.6 : 1.1); for (const o of obs) c += over(me, o) * o[4] * .12; for (const o of boxes) if (over(me, [o[1] - 8, o[2] - 8, o[3] + 8, o[4] + 8])) c += 5000;
      for (const o of todo) if (o.m !== m && over(me, [o.x0 - 4, o.y0 - 4, o.x1 + 4, o.y1 + 4])) c += o.m.how === 'circle' ? 9000 : 200;
      if (best && c >= best.c) continue;
      for (let k = 1; k < 9; k++) { const X = sx + (e[0] - sx) * k / 9, Y = sy + (e[1] - sy) * k / 9; for (const o of obs) if (X > o[0] && X < o[2] && Y > o[1] && Y < o[3]) c += o[4] * 9; for (const o of boxes) if (X > o[1] && X < o[3] && Y > o[2] && Y < o[4]) c += 400; for (const o of todo) if (o.m !== m && o.m.how === 'circle' && X > o.x0 && X < o.x1 && Y > o.y0 && Y < o.y1) c += 1500; }
      if (!best || c < best.c) best = {c, bx, by, e, sx, sy, d: inside ? 0 : d};
    }
    if (!best) { missing.push('no room for label ' + m.n); continue; }
    const {bx, by, e, sx, sy, d} = best;
    if (d > 9) { const mx = (sx + e[0]) / 2 - (e[1] - sy) * .12, my = (sy + e[1]) / 2 + (e[0] - sx) * .12;
      el('path', {d: `M${sx} ${sy}Q${mx} ${my} ${e[0]} ${e[1]}`, fill: 'none', stroke: '#fff', 'stroke-width': 7, 'stroke-opacity': .85}, g); el('path', {d: `M${sx} ${sy}Q${mx} ${my} ${e[0]} ${e[1]}`, fill: 'none', stroke: RED, 'stroke-width': 3, 'marker-end': 'url(#gah)'}, g); }
    el('rect', {x: bx, y: by, width: bw, height: bh, rx: 10, fill: RED, stroke: '#fff', 'stroke-width': 2}, g);
    const n = el('text', {x: bx + 17, y: by + 26, 'font-size': 20, 'font-weight': 800, fill: '#fff', 'text-anchor': 'middle', 'dominant-baseline': 'central'}, g); n.textContent = m.n; t.setAttribute('x', bx + 33); t.setAttribute('y', by + 17); t2.setAttribute('x', bx + 33); t2.setAttribute('y', by + 37); g.append(t, t2);
    svg.append(g); boxes.push([m.n, bx, by, bx + bw, by + bh]);
    const cover = obs.reduce((k, o) => k + (o[4] >= 2 ? over([bx, by, bx + bw, by + bh], o) : 0), 0) / (bw * bh); if (cover > .12) worst.push(`${m.n} covers ${(cover * 100).toFixed(0)}%`);
  }
  const hit = []; for (let i = 0; i < boxes.length; i++) for (let j = 0; j < i; j++) { const a = boxes[i], b = boxes[j]; if (a[1] < b[3] && b[1] < a[3] && a[2] < b[4] && b[2] < a[4]) hit.push(a[0] + ' over ' + b[0]); }
  return {missing, hit, worst, names};
}
"""


class Walk:
    """One browser page, one language: goes to a place, waits until nothing moves, draws the marks, takes the picture."""

    def __init__(self, pg, base, lang, out):
        self.pg, self.base, self.lang, self.out, self.item = pg, base, lang, out, {}

    def z(self, zh, en):
        return zh if self.lang == "zh" else en

    def size(self, h):
        self.pg.set_viewport_size({"width": W, "height": h})

    def top(self, sel, lead=20):
        self.pg.evaluate("([s, k]) => { const e = document.querySelector(s), b = e.closest('.scroll, .outp, .lib'); b.scrollTop += e.getBoundingClientRect().top - b.getBoundingClientRect().top - k; }", [sel, lead])
        time.sleep(.5)

    def still(self, sels):
        """Wait until nothing the marks point at has moved for a second."""
        js, last, same = "(ss) => ss.map((s) => { const e = document.querySelector(s), r = e ? e.getBoundingClientRect() : {left: 0, top: 0}; return [Math.round(r.left), Math.round(r.top)]; })", None, 0
        for _ in range(60):
            now = self.pg.evaluate(js, sels)
            same = same + 1 if now == last else 0
            last = now
            if same >= 4:
                return now
            time.sleep(.25)
        raise SystemExit("the page does not come to rest")

    def shot(self, name, marks, clip=(0, 0, 1200, 840), soft=1.5, room=None):
        """room: {selector: css margin}: a crowded page is moved apart while it is photographed, so that no label covers anything."""
        for sel, gap in (room or {}).items():
            self.pg.evaluate("([s, g]) => { document.querySelector(s).style.margin = g; }", [sel, gap])
        self.pg.evaluate("document.querySelectorAll('.toast').forEach((x) => x.remove())")        # a message about something else that has just finished
        c = dict(zip(("x", "y", "width", "height"), clip))
        self.seen = self.still([x["on"] for x in marks])
        r = self.pg.evaluate(MARK_JS, {"marks": marks, "clip": c, "soft": soft, "zh": self.lang == "zh"})
        if r["missing"] or r["hit"] or (r["worst"] and room is not None):
            self.pg.screenshot(path=str(self.out / f"BAD-{name}-{self.lang}.png"))
            raise SystemExit(f"{name} {self.lang}: {r}")
        where = "(ss) => ss.map((s) => { const r = document.querySelector(s).getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top)]; })"
        sels = [x["on"] for x in marks]
        before = self.pg.evaluate(where, sels)
        self.pg.screenshot(path=str(self.out / f"{name}-{self.lang}.jpg"), type="jpeg", quality=80, clip=c)
        if self.pg.evaluate(where, sels) != before or before != self.seen:
            raise SystemExit(f"{name} {self.lang}: the page moved while it was photographed")
        self.pg.evaluate("document.querySelectorAll('#gmarks, .ghigh').forEach((x) => x.remove())")
        for sel in room or {}:
            self.pg.evaluate("(s) => { document.querySelector(s).style.margin = ''; }", sel)
        f = self.out / "names.json"                       # what each mark says, for the text beside the picture
        got = json.loads(f.read_text("utf-8")) if f.is_file() else {}
        got[f"{name}-{self.lang}"] = r["names"]
        f.write_text(json.dumps(got, ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8")
        print(name, self.lang, r["worst"] or "", flush=True)


def m(n, on, text, how="box", name="", area="", **k):
    """One mark. Its name is read from the control; `name` picks the words when the control has many (they must stand on it),
    `area` names a region that has none. `text`: what to do or see there."""
    return {"n": n, "on": on, "text": text, "how": how, "name": name, "area": area, **k}
