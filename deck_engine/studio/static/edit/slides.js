/* Slides: the sheet, what is selected, moving and sizing (docs/EDITORS.md). The server draws a slide from the file's XML (slides_draw.py); a
   change is shown at once and sent as a step, then the slide is drawn again from the file. slides-type.js holds typing, slides-tools.js the
   bar, the panels, the chart numbers and the slide show. Places are in units of the sheet (1/96 inch), inside the group a shape stands in. */
(() => {
"use strict";
const SX = window.SX = { doc: null, html: {}, cur: null, sel: [], into: null, cell: null, typing: null, crop: null, z: 1, zoom: "fit", picked: new Set(), n: 0, base: {} };
const SP = { q: (s, r) => (r || SX.root).querySelector(s), all: (s, r) => [...(r || SX.root).querySelectorAll(s)] };
const { h: sh, L: sl } = ed;
SX.SP = SP;
const near = (a, b, d) => Math.abs(a - b) <= d, r2 = (v) => Math.round(v * 100) / 100;

/* ---------- drawing */
const WHAT = { chart: ["图表", "Chart"], smart: ["SmartArt 图形", "SmartArt"], media: ["视频或声音", "Video or sound"], ink: ["手写", "Ink"], ole: ["嵌入的文件", "Embedded file"], other: ["这个对象这里画不出，文件里还在", "Not drawn here, still in the file"], table: ["表格", "Table"], broken: ["这一页画不出来，文件没有动", "This slide cannot be drawn, the file is untouched"] };
const HINTS = { title: ["单击此处添加标题", "Click to add a title"], sub: ["单击此处添加副标题", "Click to add a subtitle"], body: ["单击此处添加文字", "Click to add text"], pic: ["图片", "Picture"], tbl: ["表格", "Table"], chart: ["图表", "Chart"] };
const FACES = {};
SX.mount = (box, html, live) => {
  const s = sh("div", { class: "sl", style: `width:${SX.doc.w}px;height:${SX.doc.h}px` });
  s.innerHTML = html.replaceAll("\ue0fe", `${++SX.n}_`).replaceAll("\ue0fd", `/api/edit/${ed.id}/slides/media`);
  box.replaceChildren(s);
  SP.all(".lab", s).forEach((n) => { const w = WHAT[n.dataset.what] || WHAT.other; n.dataset.say = sl(...w); });
  if (live) SP.all("[data-hint]", s).forEach((n) => { n.dataset.say = sl(...(HINTS[n.dataset.hint] || HINTS.body)); });
  SX.settle(s);
  return s;
};
/** What only the browser can measure: the height of a line in a face this computer has, and where a tab ends. */
SX.settle = (s) => {
  SP.all(".p[data-f]", s).forEach((p) => {
    const f = p.dataset.f; if (FACES[f]) return; FACES[f] = 1;
    const m = sh("div", { style: `position:absolute;visibility:hidden;font-size:100px;line-height:normal;white-space:pre;font-family:${p.style.fontFamily}` }, f.endsWith("c") ? "国Hg" : "Hg");
    document.body.append(m); document.documentElement.style.setProperty("--n" + f, m.getBoundingClientRect().height / 100); m.remove();
  });
  const tabs = SP.all(".p .tab", s); if (!tabs.length) return;
  const k = s.getBoundingClientRect().width / s.offsetWidth || 1;
  tabs.forEach((t) => {
    t.style.width = ""; const p = t.closest(".p"), x = (t.getBoundingClientRect().left - p.getBoundingClientRect().left) / k, stop = (p.dataset.tabs || "").split(",").map(parseFloat).find((q) => q > x + 2) || Math.ceil((x + 2) / 96) * 96;
    t.style.width = Math.max(4, stop - x) + "px";
  });
};
SX.fitView = () => {
  const m = SX.stage, pad = innerWidth < 720 ? 16 : 40, fit = Math.max(.05, Math.min((m.clientWidth - pad) / SX.doc.w, (m.clientHeight - pad) / SX.doc.h));
  SX.z = SX.zoom === "fit" ? fit : SX.zoom; SX.fit = fit;
  Object.assign(SX.sheet.style, { width: SX.doc.w * SX.z + "px", height: SX.doc.h * SX.z + "px" });
  const s = SP.q(".sl", SX.live); if (s) s.style.transform = `scale(${SX.z})`;
  if (SX.zoomSay) SX.zoomSay.textContent = Math.round(SX.z * 100) + "%";
  SX.over_();
};
SX.setZoom = (v) => { SX.zoom = v === "fit" ? v : Math.min(4, Math.max(.1, v)); SX.fitView(); };
SX.show = () => {
  const d = SX.html[SX.cur]; if (!d) return;
  SX.slide = SX.mount(SX.live, d.html, true); SX.stale = new Set(); SX.fitView();
  SX.sel = SX.sel.filter((k) => SX.el(k)); if (SX.cell && !SX.el(SX.cell.k)) SX.cell = null;
  if (SX.into && !SX.el(SX.into)) SX.into = null;
  if (document.activeElement !== SX.notes) SX.notes.value = d.notes || "";
  SX.over_(); SX.bar(); SX.harm(); SX.fillLabels();
};

/* ---------- places */
SX.el = (k) => SX.slide && SX.slide.querySelector(`[data-k="${CSS.escape(k)}"]`);
SX.box = (e) => { const [x, y, w, hh, rot, fh, fv] = e.dataset.b.split(",").map(Number); return { x, y, w, h: hh, rot, fh, fv }; };
SX.setBox = (e, b) => {
  e.dataset.b = [b.x, b.y, b.w, b.h, b.rot, +!!b.fh, +!!b.fv].map(r2).join(",");
  Object.assign(e.style, { left: b.x + "px", top: b.y + "px", width: b.w + "px", height: b.h + "px", transform: (b.rot ? `rotate(${b.rot}deg)` : "") + (e.dataset.t === "group" ? (b.fh ? " scaleX(-1)" : "") + (b.fv ? " scaleY(-1)" : "") : "") });
};
const local = (b, g) => new DOMMatrix().translate(b.x + b.w / 2, b.y + b.h / 2).rotate(b.rot).scale(g && b.fh ? -1 : 1, g && b.fv ? -1 : 1).translate(-b.w / 2, -b.h / 2);
/** From the frame a shape stands in to the sheet. */
SX.frame = (e) => { let m = new DOMMatrix(); for (let p = e.parentElement.closest(".s"); p; p = p.parentElement.closest(".s")) if (p.dataset.b) m = local(SX.box(p), true).multiply(m); return m; };
SX.world = (e) => SX.frame(e).multiply(local(SX.box(e)));
const at = (m, x, y) => { const p = m.transformPoint({ x, y }); return [p.x, p.y]; };
const turn = (m, dx, dy) => [m.a * dx + m.c * dy, m.b * dx + m.d * dy];
SX.hull = (e) => { const b = SX.box(e), m = SX.world(e), c = [[0, 0], [b.w, 0], [b.w, b.h], [0, b.h]].map((p) => at(m, ...p)), xs = c.map((p) => p[0]), ys = c.map((p) => p[1]); return { x: Math.min(...xs), y: Math.min(...ys), r: Math.max(...xs), b: Math.max(...ys) }; };
SX.hullAll = (es) => { const q = es.map(SX.hull); return { x: Math.min(...q.map((a) => a.x)), y: Math.min(...q.map((a) => a.y)), r: Math.max(...q.map((a) => a.r)), b: Math.max(...q.map((a) => a.b)) }; };
SX.chosen = () => SX.sel.map(SX.el).filter(Boolean);
SX.point = (e) => { const r = SX.sheet.getBoundingClientRect(); return [(e.clientX - r.left) / SX.z, (e.clientY - r.top) / SX.z]; };
const ups = (e) => { const out = []; for (let p = e; p; p = p.parentElement && p.parentElement.closest(".s[data-k]")) out.unshift(p); return out; };

/* ---------- what is under the mouse */
SX.under = (x, y) => {
  let e = null;
  for (const n of document.elementsFromPoint(x, y)) { if (!SX.slide || !SX.slide.contains(n) || n === SX.slide) continue; const s = n.closest(".s[data-k]"); if (s && s !== n && s.dataset.t !== "group") { e = s; break; } }
  if (e) return e;
  const r = SX.sheet.getBoundingClientRect(), p = { x: (x - r.left) / SX.z, y: (y - r.top) / SX.z }, most = SX.doc.w * SX.doc.h * .4;
  return SP.all(".s[data-open]", SX.slide).filter((n) => { const b = SX.box(n), q = SX.world(n).inverse().transformPoint(p); return n.dataset.k && b.w * b.h < most && q.x >= 0 && q.y >= 0 && q.x <= b.w && q.y <= b.h; }).sort((a, b) => a.offsetWidth * a.offsetHeight - b.offsetWidth * b.offsetHeight)[0] || null;
};
/** The shape a click means: the outer group first, what is in it once the group has been entered. */
SX.meant = (leaf) => { const l = ups(leaf); const i = l.findIndex((e) => e.dataset.k === SX.into); return l[i + 1] || l[l.length - 1]; };
SX.select = (ks, o) => {
  if (!(o && o.keep)) SX.commit();
  SX.sel = ks; SX.cell = (o && o.cell) || null; if (SX.crop && ks[0] !== SX.crop.k) SX.crop = null;
  if (SX.into && !ks.some((k) => { const e = SX.el(k); return e && ups(e).some((u) => u.dataset.k === SX.into && u !== e); })) SX.into = null;
  SX.over_(); SX.bar();
};
SX.everything = () => SP.all(".s[data-k]", SX.slide).filter((e) => (SX.into ? e.parentElement.closest(".s") === SX.el(SX.into) : e.parentElement === SX.slide)).map((e) => e.dataset.k);

/* ---------- frames, handles, guides */
const HD = [[-1, -1, "nwse"], [0, -1, "ns"], [1, -1, "nesw"], [1, 0, "ew"], [1, 1, "nwse"], [0, 1, "ns"], [-1, 1, "nesw"], [-1, 0, "ew"]];
SX.over_ = () => {
  const o = SX.over; if (!o || !SX.slide) return;
  const z = SX.z, es = SX.chosen(), out = [];
  const frame = (e, cls) => { const b = SX.box(e), m = SX.world(e); return sh("div", { class: "fr " + (cls || ""), style: `width:${b.w * z}px;height:${b.h * z}px;transform:matrix(${m.a},${m.b},${m.c},${m.d},${m.e * z},${m.f * z})` }); };
  if (SX.into && SX.el(SX.into)) out.push(frame(SX.el(SX.into), "into"));
  const one = es.length === 1 && es[0], typing = SX.typing;
  es.forEach((e) => { const f = frame(e, (typing ? "typing " : "") + (e.dataset.t === "line" ? "line" : "")); f.dataset.for = e.dataset.k; out.push(f); });
  if (one && !typing) {
    const thumb = matchMedia("(pointer: coarse)").matches, least = thumb ? 76 : 26, off = thumb ? 9 : 0;      // for a finger the handles stand a little outside, so the shape can still be touched
    const b = SX.box(one), f = out[out.length - 1], hd = (x, y, cur, name, cls) => sh("i", { class: "hd " + (cls || ""), "data-h": name, style: `left:${x}px;top:${y}px;cursor:${cur}` });
    if (SX.crop) f.classList.add("cropping");
    if (one.dataset.t === "line" && !SX.crop) f.append(hd(b.fh ? b.w * z : 0, b.fv ? b.h * z : 0, "crosshair", "a"), hd(b.fh ? 0 : b.w * z, b.fv ? 0 : b.h * z, "crosshair", "b"));
    else { HD.forEach(([x, y, c]) => { if (x && y || (x ? b.h : b.w) * z > least) f.append(hd((x + 1) / 2 * b.w * z + x * off, (y + 1) / 2 * b.h * z + y * off, c + "-resize", x + "," + y)); }); if (one.dataset.t !== "table" && !SX.crop) f.append(hd(b.w * z / 2, -26 - off, "grab", "rot", "rot")); }
    if (one.dataset.t === "table") SX.grips(one, f);
  } else if (es.length > 1) {
    const q = SX.hullAll(es), f = sh("div", { class: "fr many", style: `width:${(q.r - q.x) * z}px;height:${(q.b - q.y) * z}px;transform:translate(${q.x * z}px,${q.y * z}px)` });
    HD.forEach(([x, y, c]) => f.append(sh("i", { class: "hd", "data-h": x + "," + y, style: `left:${(x + 1) / 2 * (q.r - q.x) * z}px;top:${(y + 1) / 2 * (q.b - q.y) * z}px;cursor:${c}-resize` }))); out.push(f);
  }
  if (SX.cell && !typing) { const t = SX.el(SX.cell.k); const c = t && SX.cellsIn(t, SX.cell); if (c && c.length) { const f = out.find((x) => x.dataset.for === SX.cell.k) || o; const q = c.map((n) => [n.offsetLeft, n.offsetTop, n.offsetLeft + n.offsetWidth, n.offsetTop + n.offsetHeight]), x = Math.min(...q.map((a) => a[0])), y = Math.min(...q.map((a) => a[1])); f.append(sh("div", { class: "cl", style: `left:${x * z}px;top:${y * z}px;width:${(Math.max(...q.map((a) => a[2])) - x) * z}px;height:${(Math.max(...q.map((a) => a[3])) - y) * z}px` })); } }
  (SX.bad || []).filter((b) => b.fresh).forEach((b) => { const e = SX.el(b.k); if (e) { const q = SX.hull(e); out.push(sh("i", { class: "warn", title: b.say, style: `left:${q.r * z}px;top:${q.y * z}px` }, "!")); } });
  o.replaceChildren(...out, SX.guides || (SX.guides = sh("div", { class: "gd" })));
};
SX.cellsIn = (t, c) => SP.all("td", t).filter((d) => { const r = +d.dataset.r, k = +d.dataset.c; return r + d.rowSpan > c.r0 && r <= c.r1 && k + d.colSpan > c.c0 && k <= c.c1; });
SX.grips = (t, f) => {
  const z = SX.z, cols = SP.all("col", t).map((c) => parseFloat(c.style.width)), rows = SP.all("tr", t).map((r) => r.offsetHeight); let x = 0, y = 0;
  cols.forEach((w, i) => { x += w; f.append(sh("i", { class: "gc", "data-h": "col" + i, style: `left:${x * z}px;height:${rows.reduce((a, b) => a + b, 0) * z}px` })); });
  rows.forEach((v, i) => { y += v; f.append(sh("i", { class: "gr", "data-h": "row" + i, style: `top:${y * z}px;width:${x * z}px` })); });
};
const guide = (list) => { const z = SX.z; SX.guides.replaceChildren(...list.map((g) => sh("i", { class: g.gap ? "gap" : "", "data-gap": g.gap || null, style: g.v != null ? `left:${g.v * z}px;top:${g.a * z}px;height:${(g.b - g.a) * z}px;width:${g.gap ? 0 : 1}px` : `top:${g.u * z}px;left:${g.a * z}px;width:${(g.b - g.a) * z}px;height:${g.gap ? 0 : 1}px` }))); };
/** Where a box wants to go: edges and middles of the other shapes and of the sheet, and the same distance as its neighbours have. */
SX.snap = (q, edges, others, free) => {
  const d = 6 / SX.z, W = SX.doc.w, H = SX.doc.h, out = [], res = { dx: 0, dy: 0 }; if (free) return { ...res, g: out };
  for (const [lo, hi, key, A, B, len, wide] of [["x", "r", "dx", "y", "b", W, H], ["y", "b", "dy", "x", "r", H, W]]) {
    const mine = edges[key].map((s) => q[lo] + (q[hi] - q[lo]) * s), lines = [[0, 0, wide], [len / 2, 0, wide], [len, 0, wide]]; let best = null;
    others.forEach((o) => [0, .5, 1].forEach((s) => lines.push([o[lo] + (o[hi] - o[lo]) * s, o[A], o[B]])));
    mine.forEach((m) => lines.forEach((l) => { const e = l[0] - m; if (Math.abs(e) <= d && (!best || Math.abs(e) < Math.abs(best.e) - .01)) best = { e, l, m }; }));
    if (edges[key].length === 3) {
      const row = others.filter((o) => o[B] > q[A] + 1 && o[A] < q[B] - 1).sort((a, b) => a[lo] - b[lo]), left = row.filter((o) => o[hi] <= q[lo] + d).sort((a, b) => b[hi] - a[hi])[0], right = row.filter((o) => o[lo] >= q[hi] - d)[0], gaps = [];
      row.slice(1).forEach((o, i) => { const g = o[lo] - row[i][hi]; if (g > 1) gaps.push(g); });
      const tries = []; if (left && right) tries.push([(left[hi] + right[lo] - q[lo] - q[hi]) / 2, 0]);
      gaps.forEach((g) => { if (left) tries.push([left[hi] + g - q[lo], g]); if (right) tries.push([right[lo] - g - q[hi], g]); });
      const t = tries.filter((a) => Math.abs(a[0]) <= d).sort((a, b) => Math.abs(a[0]) - Math.abs(b[0]))[0];
      if (t && (!best || Math.abs(t[0]) < Math.abs(best.e))) { best = { e: t[0], gap: 1 }; const y = (Math.max(q[A], (left || right)[A]) + Math.min(q[B], (left || right)[B])) / 2, seg = (a, b) => { if (b - a > 1) out.push(lo === "x" ? { u: y, a, b, gap: String(Math.round(b - a)) } : { v: y, a, b, gap: String(Math.round(b - a)) }); }; if (left) seg(left[hi], q[lo] + t[0]); if (right) seg(q[hi] + t[0], right[lo]); }
    }
    if (!best) continue; res[key] = best.e;
    if (best.l) { const o = lo === "x" ? "dy" : "dx", a = Math.min(best.l[1], q[A] + (o === "dy" ? 0 : res.dx)), b = Math.max(best.l[2], q[B]); out.push(lo === "x" ? { v: best.l[0], a, b } : { u: best.l[0], a, b }); }
  }
  return { ...res, g: out };
};
const others = (es) => SP.all(".s[data-k]", SX.slide).filter((e) => (e.parentElement === SX.slide || es[0] && e.parentElement === es[0].parentElement) && !es.some((x) => x === e || x.contains(e) || e.contains(x))).map(SX.hull).filter((q) => (q.r - q.x) * (q.b - q.y) < SX.doc.w * SX.doc.h * .9);

/* ---------- the mouse, the pen, the finger */
let last = { t: 0, x: 0, y: 0 };
/** Twice on a thing: write in it, or open its numbers. (The frame is drawn anew between two clicks, so the browser sees no dblclick.) */
function twice(e) {
  const n = SX.under(e.clientX, e.clientY); if (!n) return; const l = ups(n); if (l.length > 1) SX.into = l[l.length - 2].dataset.k; SX.select([n.dataset.k]);
  if (n.dataset.t === "chart") SX.chartGrid(n); else if (n.dataset.t === "table") { const c = SX.cellAt(n, e); if (c) SX.type(n, c, e); } else if (SX.canType(n)) SX.type(n, null, e);
}
function down(e) {
  if (e.button && e.button !== 0) return;
  const h = e.target.closest && e.target.closest("[data-h]"), touch = e.pointerType === "touch", two = e.timeStamp - last.t < 420 && Math.hypot(e.clientX - last.x, e.clientY - last.y) < 6; last = { t: two ? 0 : e.timeStamp, x: e.clientX, y: e.clientY };
  if (SX.typing && SX.typing.tx.contains(document.elementFromPoint(e.clientX, e.clientY))) return;
  if (SX.put) { e.preventDefault(); return SX.draw_(e); }
  if (h) { e.preventDefault(); SX.commit(); return grab(e, h.dataset.h); }
  const leaf = SX.under(e.clientX, e.clientY);
  if (SX.crop && !(leaf && leaf.dataset.k === SX.crop.k)) SX.cropDone();
  if (!leaf) { if (SX.typing) SX.commit(); if (!e.shiftKey && SX.sel.length) SX.select([]); SX.main.focus({ preventScroll: true }); if (!touch) { e.preventDefault(); marquee(e); } return; }
  const t = SX.meant(leaf), k = t.dataset.k, was = SX.sel.includes(k); if (!touch || was) e.preventDefault(); SX.main.focus({ preventScroll: true });
  if (SX.typing) SX.commit();
  if (t.dataset.t === "table" && was && SX.sel.length === 1) { const c = SX.cellAt(t, e); if (c) return cellDrag(e, t, c); }
  if (e.shiftKey || e.ctrlKey && !was) SX.select(was ? SX.sel.filter((x) => x !== k) : [...SX.sel, k]); else if (!was) SX.select([k]);
  if (touch && !was) return;
  move(e, SX.chosen(), (q) => { if (two && !e.shiftKey && !e.ctrlKey) twice(q); else if (was && !e.shiftKey && !e.ctrlKey) { const l = ups(leaf), i = l.findIndex((x) => x.dataset.k === k); if (l[i + 1]) { SX.into = k; SX.select([l[i + 1].dataset.k]); } else if (SX.sel.length > 1) SX.select([k]); } });
}
/** One drag: go(dx, dy, event) while it lasts, end(moved) after it. The page is not drawn again under the hand. */
function drag(e, go, end) {
  const x0 = e.clientX, y0 = e.clientY; let moved = false; SX.dragging = true; try { SX.sheet.setPointerCapture(e.pointerId); } catch (_) { /* a pointer that has gone already */ }
  const mv = (q) => { if (q.pointerId !== e.pointerId) return; if (!moved && Math.hypot(q.clientX - x0, q.clientY - y0) < 3) return; moved = true; go((q.clientX - x0) / SX.z, (q.clientY - y0) / SX.z, q); };
  const stop = (q) => { if (q.pointerId !== e.pointerId) return; SX.sheet.removeEventListener("pointermove", mv); ["pointerup", "pointercancel"].forEach((n) => SX.sheet.removeEventListener(n, stop)); SX.dragging = false; if (SX.guides) guide([]); end(moved && q.type === "pointerup", q); if (SX.late) { SX.late = false; SX.refresh(null); } };
  SX.sheet.addEventListener("pointermove", mv); ["pointerup", "pointercancel"].forEach((n) => SX.sheet.addEventListener(n, stop));
}
function move(e, es, click) {
  es = es.filter((x) => !es.some((y) => y !== x && y.contains(x)));
  const start = es.map((x) => ({ e: x, b: SX.box(x), inv: SX.frame(x).inverse() })), q = SX.hullAll(es), rest = others(es); let d = [0, 0];
  drag(e, (dx, dy, m) => {
    if (m.shiftKey) { if (Math.abs(dx) > Math.abs(dy)) dy = 0; else dx = 0; }
    const s = SX.snap({ x: q.x + dx, y: q.y + dy, r: q.r + dx, b: q.b + dy }, { dx: [0, .5, 1], dy: [0, .5, 1] }, rest, m.altKey); d = [dx + (m.shiftKey && !dx ? 0 : s.dx), dy + (m.shiftKey && !dy ? 0 : s.dy)];
    SX.sheet.classList.toggle("copying", m.ctrlKey || m.metaKey);
    start.forEach((o) => { const [x, y] = turn(o.inv, ...d); SX.setBox(o.e, { ...o.b, x: o.b.x + x, y: o.b.y + y }); }); SX.over_(); guide(s.g);
  }, (moved, m) => {
    SX.sheet.classList.remove("copying");
    if (!moved) { start.forEach((o) => SX.setBox(o.e, o.b)); SX.over_(); if (m.type === "pointerup") click(m); return; }
    if (m.ctrlKey || m.metaKey) { start.forEach((o) => SX.setBox(o.e, o.b)); SX.expect = "new"; return SX.act({ do: "twin", ks: es.map((x) => x.dataset.k), dx: r2(d[0]), dy: r2(d[1]) }); }
    SX.sendPlaces(es);
  });
}
SX.sendPlaces = (es, more) => SX.act({ do: "place", items: es.map((x) => { const b = SX.box(x); return { k: x.dataset.k, x: b.x, y: b.y, ...(more ? { w: b.w, h: b.h } : {}), ...(more === "turn" ? { rot: b.rot } : {}), ...(more === "line" ? { fh: b.fh, fv: b.fv } : {}) }; }) });
/** New size with the other side held where it is, also when the shape is turned. */
SX.sized = (b, hx, hy, dw, dh, mid) => { const w = Math.max(1, b.w + dw), hh = Math.max(1, b.h + dh), a = b.rot * Math.PI / 180, sx = mid ? 0 : hx * (w - b.w) / 2, sy = mid ? 0 : hy * (hh - b.h) / 2, cx = b.x + b.w / 2 + sx * Math.cos(a) - sy * Math.sin(a), cy = b.y + b.h / 2 + sx * Math.sin(a) + sy * Math.cos(a); return { ...b, x: cx - w / 2, y: cy - hh / 2, w, h: hh }; };
function stretchLook(e, b0, b) {
  if (e.dataset.t === "group") { SX.setBox(e, b); const f = SX.box(e); e.style.width = b0.w + "px"; e.style.height = b0.h + "px"; e.style.transform = `translate(${(f.w - b0.w) / 2}px,${(f.h - b0.h) / 2}px) rotate(${f.rot}deg) scale(${f.w / b0.w * (f.fh ? -1 : 1)},${f.h / b0.h * (f.fv ? -1 : 1)})`; return; }
  SX.setBox(e, b); [...e.children].filter((n) => n.matches("svg.g:not(.ch)")).forEach((n) => { n.setAttribute("viewBox", `0 0 ${Math.max(.01, b0.w)} ${Math.max(.01, b0.h)}`); n.setAttribute("preserveAspectRatio", "none"); });
  if (e.dataset.t === "table") { const t = SP.q("table", e); t.style.transformOrigin = "0 0"; t.style.transform = `scale(${b.w / b0.w},${b.h / b0.h})`; }
}
function grab(e, name) {
  const es = SX.chosen(), one = es[0];
  if (/^(col|row)\d/.test(name)) return edgeDrag(e, one, name);
  if (SX.crop) return SX.cropDrag(e, name, drag);
  if (name === "rot") {
    const b = SX.box(one), m = SX.world(one), c = at(m, b.w / 2, b.h / 2), r = SX.sheet.getBoundingClientRect(), sign = m.a * m.d - m.b * m.c < 0 ? -1 : 1, ang = (q) => Math.atan2((q.clientY - r.top) / SX.z - c[1], (q.clientX - r.left) / SX.z - c[0]) * 180 / Math.PI, a0 = ang(e);
    return drag(e, (dx, dy, q) => { let a = b.rot + sign * (ang(q) - a0); a = q.shiftKey ? Math.round(a / 15) * 15 : near(((a % 90) + 90) % 90 % 90, 0, 3) || near(((a % 90) + 90) % 90, 90, 3) ? Math.round(a / 90) * 90 : a; SX.setBox(one, { ...b, rot: r2(((a % 360) + 360) % 360) }); SX.over_(); }, (moved) => { if (moved) SX.act({ do: "place", items: [{ k: one.dataset.k, rot: SX.box(one).rot }] }); });
  }
  if (name === "a" || name === "b") {                      // the end of a line
    const b = SX.box(one), inv = SX.frame(one).inverse(), P = { a: [b.x + (b.fh ? b.w : 0), b.y + (b.fv ? b.h : 0)], b: [b.x + (b.fh ? 0 : b.w), b.y + (b.fv ? 0 : b.h)] }, fixed = P[name === "a" ? "b" : "a"], from = P[name], rest = others([one]);
    return drag(e, (dx, dy, q) => {
      const w = SX.frame(one), g = at(w, ...from), s = SX.snap({ x: g[0] + dx, y: g[1] + dy, r: g[0] + dx, b: g[1] + dy }, { dx: [0], dy: [0] }, rest, q.altKey), [lx, ly] = turn(inv, dx + s.dx, dy + s.dy); let p = [from[0] + lx, from[1] + ly];
      if (q.shiftKey) { const vx = p[0] - fixed[0], vy = p[1] - fixed[1], a = Math.round(Math.atan2(vy, vx) / (Math.PI / 12)) * Math.PI / 12, l = Math.hypot(vx, vy); p = [fixed[0] + l * Math.cos(a), fixed[1] + l * Math.sin(a)]; }
      const [A, B] = name === "a" ? [p, fixed] : [fixed, p]; stretchLook(one, b, { ...b, x: Math.min(A[0], B[0]), y: Math.min(A[1], B[1]), w: Math.abs(A[0] - B[0]), h: Math.abs(A[1] - B[1]), fh: +(A[0] > B[0]), fv: +(A[1] > B[1]) });
      SP.all("svg.g", one).forEach((n) => { n.style.transform = `scale(${A[0] > B[0] ? -1 : 1},${A[1] > B[1] ? -1 : 1})`; }); SX.over_(); guide(s.g);
    }, (moved) => { if (moved) SX.sendPlaces([one], "line"); });
  }
  const [hx, hy] = name.split(",").map(Number), rest = others(es);
  if (es.length === 1) {
    const b = SX.box(one), W = SX.world(one), inv = W.inverse(), top = SX.hull(one), straight = !b.rot && one.parentElement === SX.slide, keep = one.dataset.t === "pic" || one.dataset.t === "group";
    return drag(e, (dx, dy, q) => {
      let g = []; if (straight) { const s = SX.snap({ x: top.x + (hx < 0 ? dx : 0), y: top.y + (hy < 0 ? dy : 0), r: top.r + (hx > 0 ? dx : 0), b: top.b + (hy > 0 ? dy : 0) }, { dx: hx ? [(hx + 1) / 2] : [], dy: hy ? [(hy + 1) / 2] : [] }, rest, q.altKey); dx += s.dx; dy += s.dy; g = s.g; }
      const [lx, ly] = turn(inv, dx, dy); let dw = hx * lx, dh = hy * ly; const mid = q.ctrlKey || q.metaKey; if (mid) { dw *= 2; dh *= 2; }
      if (hx && hy && (keep !== q.shiftKey) && b.w && b.h) { const k = Math.max((b.w + dw) / b.w, (b.h + dh) / b.h); dw = b.w * (k - 1); dh = b.h * (k - 1); g = []; }
      stretchLook(one, b, SX.sized(b, hx, hy, Math.max(4 - b.w, dw), Math.max(4 - b.h, dh), mid)); SX.over_(); guide(g);
    }, (moved) => { if (moved) SX.sendPlaces([one], true); });
  }
  const q0 = SX.hullAll(es), W = q0.r - q0.x, H = q0.b - q0.y, st = es.map((x) => ({ e: x, b: SX.box(x), f: SX.frame(x) }));
  drag(e, (dx, dy, q) => {
    let kx = hx ? Math.max(.05, (W + hx * dx) / (W || 1)) : 1, ky = hy ? Math.max(.05, (H + hy * dy) / (H || 1)) : 1; if (hx && hy && q.shiftKey) kx = ky = Math.max(kx, ky);
    const ox = hx < 0 ? q0.r : q0.x, oy = hy < 0 ? q0.b : q0.y;
    st.forEach((o) => { const c = at(o.f, o.b.x + o.b.w / 2, o.b.y + o.b.h / 2), n = o.f.inverse().transformPoint({ x: ox + (c[0] - ox) * kx, y: oy + (c[1] - oy) * ky }), side = Math.round(o.b.rot / 90) % 2, w = o.b.w * (side ? ky : kx), hh = o.b.h * (side ? kx : ky); stretchLook(o.e, o.b, { ...o.b, x: n.x - w / 2, y: n.y - hh / 2, w, h: hh }); }); SX.over_();
  }, (moved) => { if (moved) SX.sendPlaces(es, true); });
}
function marquee(e) {
  const [x0, y0] = SX.point(e), z = SX.z, m = sh("div", { class: "mq" }), had = e.shiftKey ? SX.sel : []; let q = null;
  drag(e, (dx, dy) => { q = { x: Math.min(x0, x0 + dx), y: Math.min(y0, y0 + dy), r: Math.max(x0, x0 + dx), b: Math.max(y0, y0 + dy) }; if (!m.parentNode) SX.over.append(m); Object.assign(m.style, { left: q.x * z + "px", top: q.y * z + "px", width: (q.r - q.x) * z + "px", height: (q.b - q.y) * z + "px" }); }, (moved) => {
    m.remove(); if (!moved || !q) return;
    SX.into = null; SX.select([...new Set([...had, ...SX.everything().filter((k) => { const b = SX.hull(SX.el(k)); return b.x >= q.x && b.y >= q.y && b.r <= q.r && b.b <= q.b; })])]);
  });
}
/* cells */
SX.cellAt = (t, e) => { const n = document.elementsFromPoint(e.clientX, e.clientY).find((x) => x.tagName === "TD" && t.contains(x)); return n || null; };
const cellOf = (n) => ({ r: +n.dataset.r, c: +n.dataset.c });
function cellDrag(e, t, n) {
  const a = cellOf(n), k = t.dataset.k, set = (b) => SX.select([k], { cell: { k, r0: Math.min(a.r, b.r), c0: Math.min(a.c, b.c), r1: Math.max(a.r, b.r), c1: Math.max(a.c, b.c) } });
  if (e.shiftKey && SX.cell) { const c = SX.cell; a.r = c.r0; a.c = c.c0; set(cellOf(n)); return; }
  drag(e, (dx, dy, q) => { const m = SX.cellAt(t, q); if (m) set(cellOf(m)); }, (moved, q) => { if (!moved && q.type === "pointerup") { set(a); SX.type(t, n, q); } });
}
function edgeDrag(e, t, name) {
  const i = +name.slice(3), col = name[0] === "c", els = SP.all(col ? "col" : "tr", t), sizes = els.map((c) => (col ? parseFloat(c.style.width) : c.offsetHeight)), inv = SX.world(t).inverse(), tb = SP.q("table", t); let now = sizes;
  drag(e, (dx, dy) => { const d = turn(inv, dx, dy)[col ? 0 : 1]; now = [...sizes]; const last = i === els.length - 1, m = Math.max(12 - sizes[i], last || !col ? d : Math.min(d, sizes[i + 1] - 12)); now[i] = sizes[i] + m; if (col && !last) now[i + 1] = sizes[i + 1] - m; els.forEach((c, j) => { c.style[col ? "width" : "height"] = now[j] + "px"; }); if (col) tb.style.width = now.reduce((a, b) => a + b, 0) + "px"; }, (moved) => { if (moved) SX.act({ do: "table", k: t.dataset.k, op: col ? "widths" : "heights", sizes: now.map(r2) }); });
}

/* ---------- steps */
/** Every change goes through here: what was typed or nudged before is saved first. */
SX.act = (step, o) => {
  if (!(o && o.typed)) { SX.commit(); nudge.flush(); }
  SX.stale.add(step.do === "text" ? `${step.k}/${step.r}/${step.c}` : ["place", "look", "order", "fmt", "notes"].includes(step.do) ? "" : "*");
  return ed.step({ slide: SX.cur, ...step }, o).catch(() => {});
};
const nudge = { t: 0, es: null, slide: null, go(dx, dy) { const es = SX.chosen(); if (!es.length) return; es.forEach((e) => { const b = SX.box(e), [x, y] = turn(SX.frame(e).inverse(), dx, dy); SX.setBox(e, { ...b, x: b.x + x, y: b.y + y }); }); SX.over_(); this.es = es; this.slide = SX.cur; clearTimeout(this.t); this.t = setTimeout(() => this.flush(), 450); }, flush() { clearTimeout(this.t); const es = this.es; if (es) { this.es = null; ed.step({ slide: this.slide, do: "place", items: es.map((x) => { const b = SX.box(x); return { k: x.dataset.k, x: b.x, y: b.y }; }) }).catch(() => {}); } } };
SX.nudge = nudge;
SX.refresh = async (step) => {
  if (ed.busy || nudge.es) return;                          // a later step is on its way and brings the page along
  if (SX.dragging || SX.typing) { SX.late = true; return; }
  const me = SX.loading = (SX.turn = (SX.turn || 0) + 1);
  try { await redraw(me, step); } finally { if (SX.loading === me) SX.loading = 0; }
  if (!SX.loading && !ed.busy) { const f = SX.follow; SX.follow = null; if (f) f(); }
};
async function redraw(me) {
  const old_ = () => SX.loading !== me || ed.busy || !SX.stage.isConnected, held = () => { if (SX.dragging || SX.typing) SX.late = true; return SX.dragging || SX.typing; };
  const v = await ed.view(SX.cur ? { cur: SX.cur } : {}); if (old_() || held()) return;
  const had = SX.doc ? new Set(SP.all(".s[data-k]", SX.slide).map((e) => e.dataset.k)) : new Set(), old = SX.doc; SX.doc = v;
  const ids = v.slides.map((s) => s.id), fresh = old ? ids.filter((i) => !old.slides.some((s) => s.id === i)) : [];
  if (SX.expect === "slide" && fresh.length) { SX.cur = fresh[fresh.length - 1]; SX.picked = new Set(fresh); SX.sel = []; }
  if (!ids.includes(SX.cur)) { const n = old ? old.slides.findIndex((s) => s.id === SX.cur) : 0; SX.cur = ids[Math.min(Math.max(0, n), ids.length - 1)]; SX.sel = []; SX.into = null; }
  SX.picked = new Set([...SX.picked].filter((i) => ids.includes(i))); if (!SX.picked.size) SX.picked.add(SX.cur);
  if (v.cur) { const s = v.slides.find((q) => q.id === v.cur.id); SX.html[v.cur.id] = { h: s.h, html: v.cur.html, notes: v.cur.notes }; }
  await SX.need([SX.cur]); if (old_() || held()) return; SX.noTrue(); SX.show(); SX.thumbs();
  if (SX.expect === "new") { const ks = SX.everything().filter((k) => !had.has(k)); if (ks.length) SX.select(ks); if (SX.after && ks.length) SX.after(SX.el(ks[0])); }
  SX.expect = SX.after = null;
}
/** The drawn slides that are missing or old, a few at a time. */
SX.need = async (ids) => {
  const mark = Object.fromEntries(SX.doc.slides.map((s) => [s.id, s.h])), miss = ids.filter((i) => mark[i] && (!SX.html[i] || SX.html[i].h !== mark[i]));
  for (let i = 0; i < miss.length; i += 6) { const got = (await ed.view({ s: miss.slice(i, i + 6).join(",") })).slides; Object.assign(SX.html, got); }
};
SX.goTo = async (id, o) => {
  if (id === SX.cur && !(o && o.again)) return;
  SX.commit(); nudge.flush(); SX.saveNotes(); SX.cur = id; SX.sel = []; SX.cell = SX.into = SX.crop = null; if (!(o && o.keep)) SX.picked = new Set([id]);
  await SX.need([id]); if (SX.cur !== id) return; SX.noTrue(); SX.show(); SX.markThumbs();
  const i = SX.doc.slides.findIndex((s) => s.id === id); SX.need(SX.doc.slides.slice(i + 1, i + 3).map((s) => s.id)).catch(() => {});
};
SX.step = (n) => { const s = SX.doc.slides, i = s.findIndex((q) => q.id === SX.cur); const q = s[Math.min(s.length - 1, Math.max(0, i + n))]; if (q) return SX.goTo(q.id); };

/* ---------- thumbnails */
const eye = new IntersectionObserver((es) => { const want = es.filter((e) => e.isIntersecting).map((e) => e.target); if (want.length) fillThumbs(want); }, { rootMargin: "300px" });
async function fillThumbs(ns) {
  const ids = ns.map((n) => +n.dataset.id); await SX.need(ids).catch(() => {});
  ns.forEach((n) => { const d = SX.html[n.dataset.id]; if (!d || n.dataset.h === d.h || !n.isConnected) return; n.dataset.h = d.h; const b = SP.q(".bx", n); SX.mount(b, d.html).style.transform = `scale(${b.clientWidth / SX.doc.w})`; });
}
SX.thumbs = () => {
  const box = SX.rail, have = Object.fromEntries([...box.children].map((n) => [n.dataset.id, n]));
  const list = SX.doc.slides.map((s, i) => {
    const n = have[s.id] || sh("div", { class: "th", role: "option", tabindex: "-1", "data-id": s.id }, sh("b", {}), sh("div", { class: "bx", style: `aspect-ratio:${SX.doc.w}/${SX.doc.h}` }));
    n.firstChild.textContent = i + 1; n.classList.toggle("hid", s.hidden); n.setAttribute("aria-label", sl(`第 ${i + 1} 页`, `Slide ${i + 1}`) + (s.hidden ? sl("，已隐藏", ", hidden") : "")); if (!have[s.id]) eye.observe(n); else if (n.dataset.h && n.dataset.h !== s.h) { eye.unobserve(n); eye.observe(n); }
    return n;
  });
  if (list.length !== box.children.length || list.some((n, i) => box.children[i] !== n)) box.replaceChildren(...list);
  SX.markThumbs();
};
SX.markThumbs = () => { [...SX.rail.children].forEach((n) => { const id = +n.dataset.id, on = id === SX.cur; n.setAttribute("aria-selected", String(SX.picked.has(id))); n.classList.toggle("on", on); n.tabIndex = on ? 0 : -1; if (on) n.scrollIntoView({ block: "nearest", inline: "nearest" }); }); const i = SX.doc.slides.findIndex((s) => s.id === SX.cur); SX.count.textContent = `${i + 1} / ${SX.doc.slides.length}`; };
function railDown(e) {
  const n = e.target.closest(".th"); if (!n || e.button) return; const id = +n.dataset.id, ids = SX.doc.slides.map((s) => s.id), touch = e.pointerType === "touch";
  if (e.shiftKey) { const a = ids.indexOf(SX.cur), b = ids.indexOf(id); SX.picked = new Set(ids.slice(Math.min(a, b), Math.max(a, b) + 1)); SX.goTo(id, { keep: true }); SX.markThumbs(); } else if (e.ctrlKey || e.metaKey) { if (SX.picked.has(id) && SX.picked.size > 1) SX.picked.delete(id); else SX.picked.add(id); SX.markThumbs(); } else if (!SX.picked.has(id)) SX.goTo(id);
  n.focus({ preventScroll: true }); if (touch) { SX.goTo(id); return; }
  const y0 = e.clientY, x0 = e.clientX; let to = null, bar = null;
  const mv = (q) => {
    if (!bar && Math.hypot(q.clientY - y0, q.clientX - x0) < 6) return; bar = bar || sh("div", { class: "se-drop" });
    const flat = SX.rail.scrollWidth > SX.rail.clientWidth + 4 && getComputedStyle(SX.rail).flexDirection === "row", all = [...SX.rail.querySelectorAll(".th")], i = all.findIndex((t) => { const r = t.getBoundingClientRect(); return flat ? q.clientX < r.left + r.width / 2 : q.clientY < r.top + r.height / 2; });
    to = i < 0 ? all.length : i; const ref = all[to]; if (ref) ref.before(bar); else SX.rail.append(bar); const r = SX.rail.getBoundingClientRect(); if (q.clientY < r.top + 30) SX.rail.scrollTop -= 12; if (q.clientY > r.bottom - 30) SX.rail.scrollTop += 12;
  };
  const up = () => { removeEventListener("pointermove", mv); removeEventListener("pointerup", up); if (bar) bar.remove(); if (to == null) { if (!e.shiftKey && !e.ctrlKey && !e.metaKey) SX.goTo(id, { again: SX.picked.size > 1 }); return; } const mine = [...SX.picked].sort((a, b) => ids.indexOf(a) - ids.indexOf(b)), k = ids.slice(0, to).filter((i) => !SX.picked.has(i)).length, now = ids.filter((i) => !SX.picked.has(i)); now.splice(k, 0, ...mine); if (now.join() !== ids.join()) { SX.doc.slides.sort((a, b) => now.indexOf(a.id) - now.indexOf(b.id)); SX.thumbs(); SX.act({ do: "slides", op: "move", ids: mine, to: k }); } };
  addEventListener("pointermove", mv); addEventListener("pointerup", up);
}
SX.slides = (op, more) => { if (op === "twin" || op === "add") SX.expect = "slide"; return SX.act({ do: "slides", op, ids: [...SX.picked], after: SX.cur, ...more }); };

/* ---------- copy and paste */
const inField = (t) => t && (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable);
const onRail = () => SX.rail.contains(document.activeElement);
const busyElsewhere = (e) => !ed.on || ed.m.kind !== "slides" || SX.typing || inField(e.target) || document.querySelector("dialog[open]") || !SX.main.isConnected || (String(getSelection()) && !SX.main.contains(document.activeElement));
const plain = (s) => String(s || "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
SX.grid = () => { const c = SX.cell, t = c && SX.el(c.k); if (!t) return null; const g = []; for (let r = c.r0; r <= c.r1; r++) { const l = []; for (let k = c.c0; k <= c.c1; k++) { const n = SP.q(`td[data-r="${r}"][data-c="${k}"]`, t); l.push(n ? SP.all(".p", n).map((p) => p.textContent).join("\n") : ""); } g.push(l); } return g; };
function copy(e, cut) {
  if (busyElsewhere(e)) return; const rail = onRail(), ks = SX.sel; if (!rail && !ks.length) return; e.preventDefault();
  const g = !rail && SX.grid(); if (g) { e.clipboardData.setData("text/plain", g.map((l) => l.map((v) => v.replace(/[\t\n]/g, " ")).join("\t")).join("\n")); e.clipboardData.setData("text/html", `<table>${g.map((l) => `<tr>${l.map((v) => `<td>${plain(v).replace(/\n/g, "<br>")}</td>`).join("")}</tr>`).join("")}</table>`); if (cut) SX.act({ do: "table", k: SX.cell.k, op: "clear", at: SX.at() }); return; }
  const token = [...crypto.getRandomValues(new Uint8Array(8))].map((b) => b.toString(16).padStart(2, "0")).join(""), from = { eid: ed.id, token, ...(rail ? { slides: SX.doc.slides.map((s) => s.id).filter((i) => SX.picked.has(i)) } : { slide: SX.cur, ks: [...ks] }) };
  const t = rail ? "" : SX.chosen().map((n) => SP.all(".p", n).map((p) => p.textContent).join("\n")).join("\n"); e.clipboardData.setData("text/plain", t || sl("幻灯片内容", "Slide content")); e.clipboardData.setData("text/html", `<div data-ds-slides="${plain(JSON.stringify(from))}">${plain(t).replace(/\n/g, "<br>")}</div>`);
  SX.nudge.flush(); SX.clip = { from, n: 0, ready: ed.line.then(() => ed.api(`/api/edit/${ed.id}/slides/clip`, "POST", { token })) }; SX.clip.ready.catch((x) => ed.toast(x.message, true));
  if (cut) SX.clip.ready.then(() => (rail ? SX.slides("delete") : SX.act({ do: "delete", ks: from.ks }))).catch(() => {}); else ed.toast(rail ? sl("复制了幻灯片", "Slides copied") : sl("复制了", "Copied"));
}
SX.pasteOwn = async (from) => { const mine = SX.clip && SX.clip.from.token === from.token; if (mine) { try { await SX.clip.ready; } catch (e) { return; } } if (from.slides) { SX.expect = "slide"; return SX.act({ do: "paste", from, after: SX.cur }); } const n = from.slide === SX.cur && from.eid === ed.id ? (mine ? ++SX.clip.n : 1) : 0; SX.expect = "new"; return SX.act({ do: "paste", from, dx: 16 * n, dy: 16 * n }); };
SX.readFile = (f) => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => no(new Error(sl("读不了这个文件", "This file cannot be read"))); r.readAsDataURL(f); });
SX.addPicture = async (f, p) => { try { const data = await SX.readFile(f); SX.expect = "new"; await SX.act({ do: "insert", what: "picture", data, ...(p ? { x: p[0], y: p[1] } : {}) }); } catch (e) { ed.toast(e.message, true); } };
SX.tableOf = (html, text) => { const t = html && new DOMParser().parseFromString(html, "text/html").querySelector("table"); if (t) return [...t.rows].map((r) => [...r.cells].flatMap((c) => [c.innerText === undefined ? c.textContent.trim() : c.textContent.replace(/\s+/g, " ").trim(), ...Array(Math.max(0, Math.min(40, c.colSpan) - 1)).fill("")])); if (/\t/.test(text)) return text.replace(/\r/g, "").replace(/\n$/, "").split("\n").map((l) => l.split("\t")); return null; };
function paste(e) {
  if (busyElsewhere(e)) return; const c = e.clipboardData, html = c.getData("text/html"), text = c.getData("text/plain"), own = html && new DOMParser().parseFromString(html, "text/html").querySelector("[data-ds-slides]"); e.preventDefault();
  if (own) { try { return SX.pasteOwn(JSON.parse(own.getAttribute("data-ds-slides"))); } catch (_) { /* a page that only looks like ours */ } }
  const f = [...c.files].find((x) => x.type.startsWith("image/")), g = SX.tableOf(html, text); if (f && !g) return SX.addPicture(f);
  if (g) { if (SX.cell) return SX.act({ do: "table", k: SX.cell.k, op: "fill_in", at: SX.at(), grid: g }); SX.expect = "new"; return SX.act({ do: "insert", what: "table", grid: g }); }
  if (!text.trim()) return ed.toast(sl("剪贴板里没有能贴的内容", "Nothing on the clipboard that can be pasted"));
  if (SX.cell) return SX.act({ do: "table", k: SX.cell.k, op: "fill_in", at: SX.at(), grid: [[text.trim()]] });
  const lines = text.replace(/\r/g, "").trim().split("\n"), w = Math.min(SX.doc.w * .7, Math.max(160, Math.max(...lines.map((l) => [...l].reduce((a, ch) => a + (ch > "\u2e80" ? 24 : 13), 0))) + 24)); SX.expect = "new"; SX.act({ do: "insert", what: "text", text: lines.join("\n"), w, h: 30 * lines.length + 10, x: (SX.doc.w - w) / 2, y: SX.doc.h * .3 });
}
SX.at = () => { const c = SX.cell; return [c.r0, c.c0, c.r1, c.c1]; };

/* ---------- keys */
SX.remove = () => { if (SX.cell) return SX.act({ do: "table", k: SX.cell.k, op: "clear", at: SX.at() }); if (SX.sel.length) { const ks = SX.sel; SX.sel = []; SX.act({ do: "delete", ks }); } };
function key(e) {
  if (SX.playing) return SX.playKey(e);
  if (document.querySelector("dialog[open]")) return false;
  const k = e.key, mod = e.ctrlKey || e.metaKey, low = k.toLowerCase();
  if (SX.typing && SX.typing.tx.contains(e.target)) return SX.typeKey(e);
  if (e.isComposing || inField(e.target)) return false;
  if (SX.follow && !mod && [...k].length === 1) { SX.keysMeanwhile += k; return true; }
  if (k === "F5") { SX.play(!e.shiftKey); return true; }
  if (mod && low === "f") { SX.findPanel(); return true; }
  if (onRail()) {
    if (k === "ArrowDown" || k === "ArrowRight" || k === "PageDown") { SX.step(1).then(() => SP.q(".th.on", SX.rail).focus()); return true; }
    if (k === "ArrowUp" || k === "ArrowLeft" || k === "PageUp") { SX.step(-1).then(() => SP.q(".th.on", SX.rail).focus()); return true; }
    if (k === "Delete" || k === "Backspace") { SX.slides("delete"); return true; }
    if (mod && low === "d") { SX.slides("twin"); return true; }
    if (k === "Enter") { SX.slides("add"); return true; }
    if (mod && low === "a") { SX.picked = new Set(SX.doc.slides.map((s) => s.id)); SX.markThumbs(); return true; }
    return false;
  }
  if (!SX.main.contains(document.activeElement) && document.activeElement !== document.body) return false;
  const es = SX.chosen(), arrow = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[k];
  if (SX.crop && (k === "Enter" || k === "Escape")) { if (k === "Enter") SX.cropDone(); else { SX.crop = null; SX.over_(); SX.bar(); } return true; }
  if (k === "Escape") { if (SX.put) SX.put = null, SX.sheet.classList.remove("putting"), SX.bar(); else if (SX.cell) SX.select(SX.sel); else if (SX.into) { const g = SX.into; SX.into = null; SX.select([g]); } else SX.select([]); return true; }
  if (SX.cell && arrow && !mod) { const t = SX.el(SX.cell.k), c = SX.cell, R = SP.all("tr", t).length - 1, C = SP.all("col", t).length - 1, r = Math.min(R, Math.max(0, c.r0 + arrow[1])), q = Math.min(C, Math.max(0, c.c0 + arrow[0])); SX.select(SX.sel, { cell: { k: c.k, r0: r, c0: q, r1: r, c1: q } }); return true; }
  if (arrow && es.length) { const n = e.shiftKey ? 10 : mod ? .2 : 1; nudge.go(arrow[0] * n, arrow[1] * n); return true; }
  if (arrow || k === "PageDown" || k === "PageUp") { SX.step(k === "PageUp" || arrow && arrow[0] + arrow[1] < 0 ? -1 : 1); return true; }
  if (k === "Home" || k === "End") { const s = SX.doc.slides; SX.goTo(s[k === "Home" ? 0 : s.length - 1].id); return true; }
  if (k === "Delete" || k === "Backspace") { SX.remove(); return true; }
  if (k === "Tab" && !mod) { if (SX.cell) { const n = SX.nextCell(SX.el(SX.cell.k), SX.cell.r0, SX.cell.c0, e.shiftKey ? -1 : 1); if (n) SX.select(SX.sel, { cell: { k: SX.cell.k, r0: n.r, c0: n.c, r1: n.r, c1: n.c } }); return true; } const all = SX.everything(); if (!all.length) return false; const i = all.indexOf(SX.sel[0]); SX.select([all[(i + (e.shiftKey ? -1 : 1) + all.length) % all.length]]); return true; }
  if (mod) {
    if (low === "a") { SX.select(SX.everything()); return true; }
    if (low === "d" && es.length) { SX.expect = "new"; SX.act({ do: "twin", ks: SX.sel }); return true; }
    if (low === "g" && es.length) { SX.expect = e.shiftKey ? null : "new"; SX.act({ do: e.shiftKey ? "ungroup" : "group", ks: SX.sel }); return true; }
    if ((k === "]" || k === "[" || k === "}" || k === "{") && es.length) { const up = k === "]" || k === "}"; SX.act({ do: "order", ks: SX.sel, to: e.shiftKey ? (up ? "front" : "back") : up ? "up" : "down" }); return true; }
    if (k === "0") { SX.setZoom("fit"); return true; } if (k === "=" || k === "+") { SX.setZoom(SX.z * 1.2); return true; } if (k === "-") { SX.setZoom(SX.z / 1.2); return true; }
    const f = { b: "b", i: "i", u: "u" }[low]; if (f && es.length) { SX.toggle(f); return true; }
    if ((k === ">" || k === "<") && es.length) { SX.format({ grow: k === ">" ? 2 : -2 }); return true; }
    const al = { l: "l", e: "ctr", r: "r", j: "just" }[low]; if (al && es.length) { SX.format(null, { algn: al }); return true; }
    return false;
  }
  if (es.length === 1 && (k === "F2" || k === "Enter" || [...k].length === 1 && !e.altKey || k === "Process")) { const t = es[0], c = SX.cell, n = c && SP.q(`td[data-r="${c.r0}"][data-c="${c.c0}"]`, t); if (t.dataset.t === "chart") { if (k === "Enter") SX.chartGrid(t); return k === "Enter"; } if (t.dataset.t === "table" && !n || !SX.canType(t)) return false; SX.type(t, n, null); return k === "F2" || k === "Enter"; }
  return false;
}

/* ---------- put together */
edKind("slides", async (ed_, main) => {
  for (const f of ["type", "tools"]) if (!SX[f + "Ready"]) await new Promise((ok, no) => document.head.append(sh("script", { src: `/static/edit/slides-${f}.js`, onload: ok, onerror: () => no(new Error(sl("页面没有装全，刷新一下", "The page did not load whole, reload it"))) })));
  Object.assign(SX, { doc: null, html: {}, cur: null, sel: [], into: null, cell: null, typing: null, crop: null, put: null, zoom: "fit", picked: new Set(), base: {}, bad: [], stale: new Set(), clip: null, late: false, dragging: false });
  SX.root = main; SX.over = sh("div", { class: "se-over" }); SX.guides = sh("div", { class: "gd" }); SX.live = sh("div", { class: "se-live" }); SX.true_ = sh("div", { class: "se-true", hidden: true });
  SX.sheet = sh("div", { class: "se-sheet" }, SX.live, SX.over, SX.true_); SX.stage = sh("div", { class: "se-stage" }, SX.sheet);
  SX.rail = sh("div", { class: "se-rail", role: "listbox", "aria-label": sl("幻灯片", "Slides"), "aria-multiselectable": "true" }); SX.notes = sh("textarea", { class: "se-notes", rows: "2", placeholder: sl("备注：只有讲的人看得到", "Notes: only the speaker sees them"), "aria-label": sl("备注", "Notes") });
  SX.barBox = sh("div", { class: "se-bar", role: "toolbar", "aria-label": sl("工具", "Tools") }); SX.main = sh("div", { class: "se-mid", tabindex: "0", "aria-label": sl("幻灯片画面", "The slide") }, SX.stage);
  main.replaceChildren(sh("div", { class: "se" }, SX.barBox, sh("div", { class: "se-left" }, SX.rail, SX.addBtn()), SX.main, SX.notes, SX.foot()));
  SX.sheet.addEventListener("pointerdown", down); SX.stage.addEventListener("pointerdown", (e) => { if (e.target === SX.stage) { if (SX.crop) SX.cropDone(); SX.select([]); SX.main.focus({ preventScroll: true }); } });
  SX.sheet.addEventListener("contextmenu", (e) => { if (SX.typing) return; e.preventDefault(); const n = SX.under(e.clientX, e.clientY); if (n) { const t = SX.meant(n); if (!SX.sel.includes(t.dataset.k)) SX.select([t.dataset.k]); if (t.dataset.t === "table") { const c = SX.cellAt(t, e); if (c && !(SX.cell && SX.cellsIn(t, SX.cell).includes(c))) { const q = cellOf(c); SX.select([t.dataset.k], { cell: { k: t.dataset.k, r0: q.r, c0: q.c, r1: q.r, c1: q.c } }); } } } SX.menu(e, !!n); });
  SX.rail.addEventListener("pointerdown", railDown); SX.rail.addEventListener("contextmenu", (e) => { const n = e.target.closest(".th"); if (!n) return; e.preventDefault(); if (!SX.picked.has(+n.dataset.id)) SX.goTo(+n.dataset.id); SX.railMenu(e); });
  SX.stage.addEventListener("wheel", (e) => { if (e.ctrlKey) { e.preventDefault(); SX.setZoom(SX.z * (e.deltaY < 0 ? 1.1 : 1 / 1.1)); } }, { passive: false });
  SX.stage.addEventListener("dragover", (e) => { if ([...e.dataTransfer.types].includes("Files")) e.preventDefault(); }); SX.stage.addEventListener("drop", (e) => { const f = [...e.dataTransfer.files].find((x) => x.type.startsWith("image/")); if (f) { e.preventDefault(); SX.addPicture(f, SX.point(e)); } });
  let t = 0; SX.saveNotes = () => { clearTimeout(t); t = 0; const d = SX.html[SX.notesOf]; if (d && SX.notes.value !== (d.notes || "")) { d.notes = SX.notes.value; ed.step({ do: "notes", slide: SX.notesOf, text: SX.notes.value }).catch(() => {}); } }; SX.notes.onfocus = () => { SX.commit(); SX.notesOf = SX.cur; }; SX.notes.oninput = () => { SX.notesOf = SX.cur; clearTimeout(t); t = setTimeout(() => { if (!SX.notesIme) SX.saveNotes(); }, 1500); }; SX.notes.onblur = SX.saveNotes; SX.notes.addEventListener("compositionstart", () => { SX.notesIme = true; }); SX.notes.addEventListener("compositionend", () => { SX.notesIme = false; });
  const on = [[document, "copy", (e) => copy(e)], [document, "cut", (e) => copy(e, true)], [document, "paste", paste], [window, "beforeunload", (e) => { SX.commit(); nudge.flush(); if (ed.busy) e.preventDefault(); }], [document, "visibilitychange", () => { if (document.hidden && SX.typing && !SX.typing.ime) SX.commit(); }]]; on.forEach(([n, k, f]) => n.addEventListener(k, f));
  const size = new ResizeObserver(() => { if (SX.doc) { SX.fitView(); SP.all(".th", SX.rail).forEach((n) => { const s = SP.q(".sl", n); if (s) s.style.transform = `scale(${s.parentElement.clientWidth / SX.doc.w})`; }); } }); size.observe(SX.stage);
  const go = ed.go; ed.go = async (n) => { const by = n - ed.m.now; if (SX.commit() || nudge.es) { nudge.flush(); await ed.line; if (by === -1) n = ed.m.now - 1; } return go(n); };      // undo while typing takes back what was typed, not the step before it
  return { refresh: SX.refresh, key, tools: SX.topTools(), leave() { SX.commit(); nudge.flush(); ed.go = go; size.disconnect(); on.forEach(([n, k, f]) => n.removeEventListener(k, f)); if (SX.playing) SX.playEnd(); SX.doc = null; } };
});
})();
