/* Deck Studio editor: the slide as a live canvas, edited like PowerPoint.
   Loaded after studio.js and workbench.js; uses their helpers (h, ic, api, toast, S, WB, paintDeck, ribbon, dock).

   One mechanism for change. Every edit (drag, type, align, animate, the Code panel, the AI chat) is a
   JSON patch on the deck spec. The editor applies it to its own copy at once, keeps the inverse for
   undo, and saves the ops to POST /api/decks/{did}/patch, which binds the data, runs the figure guard
   and governance and renders a new version. The chat only proposes ops (POST /chat); they are applied
   here like a hand edit, so Ctrl+Z takes an AI change back too.

   Slides:
   - free layout (layout "canvas"): every box is live here. Text, shapes and pictures are drawn by the
     browser; a chart or table box shows its last render until the next save renders it again.
   - laid-out slides: the render, with the title, key message and each block selectable (animate them,
     edit words, copy a block). "Free layout" turns the slide into boxes at the places they render.
   Motion: entrance, emphasis and exit animations per element and transitions per slide, previewed with
   the Web Animations API, saved in the spec and written into PPTX as native p:timing and p:transition. */
"use strict";

const ED = {
  did: null, spec: null, base: null, geo: [], bt: [], shadow: {}, uids: [], baseUids: [], seq: 1,
  undo: [], redo: [], pending: [], saving: false, savedAt: 0, error: null, loading: null,
  sel: [], zoom: 1, grid: true, autosave: (() => { try { return localStorage.getItem("ds-autosave") !== "0"; } catch (e) { return true; } })(),
  timer: 0, stageEl: null, stageKey: "", playing: null, codeErr: null, lastGroup: null, lastT: 0,
};
const SW = 1920, SH = 1080;
const EFFECT_LABEL = { appear: "Appear", fade: "Fade", fly: "Fly in", wipe: "Wipe", zoom: "Zoom", pulse: "Pulse", grow: "Grow", spin: "Spin" };
const EXIT_LABEL = { appear: "Disappear", fade: "Fade out", fly: "Fly out", wipe: "Wipe out", zoom: "Zoom out" };
const TRANS = [["none", "None"], ["fade", "Fade"], ["push", "Push"], ["wipe", "Wipe"], ["morph", "Morph"]];
const FONTS = [["", "Pack font"], ["sans", "Sans"], ["serif", "Serif"], ["arial", "Arial"], ["yahei", "YaHei"], ["georgia", "Georgia"], ["mono", "Mono"]];
const FONT_CSS = { sans: "Inter, 'Segoe UI', Arial, 'Microsoft YaHei', sans-serif", serif: "Georgia, 'Times New Roman', 'Songti SC', serif",
  mono: "Consolas, 'Courier New', monospace", arial: "Arial, 'Microsoft YaHei', sans-serif", yahei: "'Microsoft YaHei', 'PingFang SC', 'Noto Sans SC', sans-serif", georgia: "Georgia, serif" };
const clone = (x) => (x === undefined ? undefined : JSON.parse(JSON.stringify(x)));
const r4 = (v) => Math.round(v * 10000) / 10000;
const typing = () => { const a = document.activeElement; return !!a && (/INPUT|TEXTAREA|SELECT/.test(a.tagName) || a.isContentEditable); };

Object.assign(ICON, {
  undo: SV('<path d="M4 6.5h6a3.5 3.5 0 010 7H7"/><path d="M6.5 4L4 6.5 6.5 9"/>'),
  redo: SV('<path d="M12 6.5H6a3.5 3.5 0 000 7h3"/><path d="M9.5 4L12 6.5 9.5 9"/>'),
  copy: SV('<rect x="5" y="5" width="8.5" height="8.5" rx="1.5"/><path d="M3 10.5V3.5A1 1 0 014 2.5h6.5"/>'),
  paste: SV('<rect x="3" y="3" width="10" height="11" rx="1.5"/><path d="M6 3V2h4v1M6 7h4M6 10h3"/>'),
  dup: SV('<rect x="2" y="2" width="8" height="8" rx="1.5"/><rect x="6" y="6" width="8" height="8" rx="1.5"/>'),
  trash: SV('<path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 9h5.8l.6-9"/>'),
  rect: SV('<rect x="2.5" y="4" width="11" height="8" rx="1"/>'),
  ellipse: SV('<ellipse cx="8" cy="8" rx="6" ry="4.5"/>'),
  round: SV('<rect x="2.5" y="4" width="11" height="8" rx="3.2"/>'),
  chart: SV('<path d="M2.5 13.5h11"/><rect x="3.5" y="8" width="2" height="5"/><rect x="7" y="5" width="2" height="8"/><rect x="10.5" y="3" width="2" height="10"/>'),
  play: SV('<path d="M5 3.5l7 4.5-7 4.5z"/>'),
  front: SV('<rect x="2" y="2" width="7" height="7" rx="1"/><rect x="6" y="6" width="8" height="8" rx="1" fill="currentColor" fill-opacity=".25"/>'),
  back: SV('<rect x="6" y="6" width="8" height="8" rx="1"/><rect x="2" y="2" width="7" height="7" rx="1" fill="currentColor" fill-opacity=".25"/>'),
  group: SV('<rect x="2" y="2" width="12" height="12" rx="1.5" stroke-dasharray="2 2"/><rect x="4.5" y="4.5" width="4" height="4"/><rect x="8" y="8" width="3.5" height="3.5"/>'),
  aleft: SV('<path d="M2.5 2v12"/><rect x="4" y="4" width="8" height="3"/><rect x="4" y="9" width="5" height="3"/>'),
  acenter: SV('<path d="M8 2v12"/><rect x="3" y="4" width="10" height="3"/><rect x="5" y="9" width="6" height="3"/>'),
  aright: SV('<path d="M13.5 2v12"/><rect x="4" y="4" width="8" height="3"/><rect x="7" y="9" width="5" height="3"/>'),
  atop: SV('<path d="M2 2.5h12"/><rect x="4" y="4" width="3" height="8"/><rect x="9" y="4" width="3" height="5"/>'),
  amiddle: SV('<path d="M2 8h12"/><rect x="4" y="3" width="3" height="10"/><rect x="9" y="5" width="3" height="6"/>'),
  abottom: SV('<path d="M2 13.5h12"/><rect x="4" y="4" width="3" height="8"/><rect x="9" y="7" width="3" height="5"/>'),
  dish: SV('<path d="M2 3v10M14 3v10"/><rect x="5" y="5" width="2" height="6"/><rect x="9" y="5" width="2" height="6"/>'),
  disv: SV('<path d="M3 2h10M3 14h10"/><rect x="5" y="5" width="6" height="2"/><rect x="5" y="9" width="6" height="2"/>'),
  code: SV('<path d="M5.5 4.5L2 8l3.5 3.5M10.5 4.5L14 8l-3.5 3.5"/>'),
  motion: SV('<circle cx="10" cy="8" r="3.5"/><path d="M2 6h3.5M1.5 8h4M2 10h3.5"/>'),
  notes: SV('<rect x="2.5" y="2" width="11" height="12" rx="1.5"/><path d="M5 5.5h6M5 8h6M5 10.5h4"/>'),
  free: SV('<rect x="2" y="2" width="5" height="4" rx=".8"/><rect x="9" y="5" width="5" height="4" rx=".8"/><rect x="4" y="10" width="7" height="4" rx=".8"/>'),
  zoomin: SV('<circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5L14 14M5 7h4M7 5v4"/>'),
  zoomout: SV('<circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5L14 14M5 7h4"/>'),
  screen: SV('<rect x="1.5" y="2.5" width="13" height="8.5" rx="1"/><path d="M8 11v2.5M5 13.5h6"/>'),
});

/* ---------------------------------------------------------------- JSON patch: apply, diff, track slides */

function ptr(path) { return path === "" ? [] : path.slice(1).split("/").map((t) => t.replace(/~1/g, "/").replace(/~0/g, "~")); }
function walk(doc, toks) { let c = doc; for (const t of toks) { if (c === undefined || c === null) throw new Error(`no ${t}`); c = Array.isArray(c) ? c[+t] : c[t]; } return c; }
function patchApply(doc, ops) {
  let d = clone(doc);
  for (const o of ops) {
    const toks = ptr(o.path);
    if (o.op === "replace" && !toks.length) { d = clone(o.value); continue; }
    const last = toks[toks.length - 1];
    const parent = walk(d, toks.slice(0, -1));
    if (parent === undefined || parent === null) throw new Error(`no parent for ${o.path}`);
    const put = (v) => { if (Array.isArray(parent)) { if (last === "-") parent.push(v); else parent.splice(+last, 0, v); } else parent[last] = v; };
    const take = (tk) => { const p = walk(d, tk.slice(0, -1)); const l = tk[tk.length - 1]; if (Array.isArray(p)) return p.splice(+l, 1)[0]; const v = p[l]; delete p[l]; return v; };
    if (o.op === "add") put(clone(o.value));
    else if (o.op === "replace") { if (Array.isArray(parent)) parent[+last] = clone(o.value); else parent[last] = clone(o.value); }
    else if (o.op === "remove") take(toks);
    else if (o.op === "move") { const v = take(ptr(o.from)); const p2 = walk(d, toks.slice(0, -1)); if (Array.isArray(p2)) p2.splice(last === "-" ? p2.length : +last, 0, v); else p2[last] = v; }
    else if (o.op === "copy") put(clone(walk(d, ptr(o.from))));
    else if (o.op === "test") { if (JSON.stringify(walk(d, toks)) !== JSON.stringify(o.value)) throw new Error(`test failed at ${o.path}`); }
  }
  return d;
}
const esc_ = (k) => String(k).replace(/~/g, "~0").replace(/\//g, "~1");
/** ops that turn a into b: objects key by key, arrays of the same length item by item, else replaced. */
function diff(path, a, b, out = []) {
  if (a === b) return out;
  const ao = a && typeof a === "object", bo = b && typeof b === "object";
  if (ao && bo && Array.isArray(a) === Array.isArray(b)) {
    if (Array.isArray(a)) {
      if (a.length !== b.length) { out.push({ op: "replace", path, value: clone(b) }); return out; }
      a.forEach((v, i) => diff(`${path}/${i}`, v, b[i], out));
      return out;
    }
    for (const k of Object.keys(a)) if (!(k in b)) out.push({ op: "remove", path: `${path}/${esc_(k)}` });
    for (const k of Object.keys(b)) {
      if (!(k in a)) out.push({ op: "add", path: `${path}/${esc_(k)}`, value: clone(b[k]) });
      else diff(`${path}/${esc_(k)}`, a[k], b[k], out);
    }
    return out;
  }
  if (JSON.stringify(a) !== JSON.stringify(b)) out.push({ op: "replace", path, value: clone(b) });
  return out;
}
/** Which slide is which after ops: structural ops on /slides move the client-only ids along. */
function uidsAfter(ops, uids) {
  const doc = { slides: uids.map((u) => ({ u })) };
  for (const o of ops) {
    const m = /^\/slides(?:\/(\d+|-))?$/.exec(o.path || ""), f = /^\/slides\/(\d+)$/.exec(o.from || "");
    if (!m && !(o.op === "replace" && o.path === "")) continue;
    if (o.path === "" || !m[1]) { const n = o.path === "" ? ((o.value || {}).slides || []).length : (o.value || []).length; doc.slides = Array.from({ length: n }, (_, i) => doc.slides[i] && n === doc.slides.length ? doc.slides[i] : { u: ED.seq++ }); continue; }
    const i = m[1] === "-" ? doc.slides.length : +m[1];
    if (o.op === "add") doc.slides.splice(i, 0, { u: ED.seq++ });
    else if (o.op === "copy") doc.slides.splice(i, 0, { u: ED.seq++ });
    else if (o.op === "remove") doc.slides.splice(i, 1);
    else if (o.op === "move" && f) { const [v] = doc.slides.splice(+f[1], 1); doc.slides.splice(i, 0, v); }
  }
  return doc.slides.map((s) => s.u);
}

/* ---------------------------------------------------------------- state: load, change, undo, save */

const edSlide = () => (ED.spec && ED.spec.slides[S.slide]) || null;
const isFree = (s) => !!s && s.layout === "canvas";
const baseIndex = (k) => ED.baseUids.indexOf(ED.uids[k]);
const pngOf = (k) => { const b = baseIndex(k); return b >= 0 && ED.did ? `/api/decks/${ED.did}/slide/${b + 1}.png` : null; };
const geoOf = (k) => { const b = baseIndex(k); return b >= 0 ? (ED.geo[b] || null) : null; };
const edPack = () => (S.info.packs.find((p) => p.name === ((ED.spec && ED.spec.style && ED.spec.style.pack) || (S.deck && S.deck.style.pack))) || S.info.packs[0] || {});
const colors = () => edPack().colors || {};

async function edEnsure(d) {
  if (!d || ED.did === d.id || ED.loading === d.id) return;
  if (ED.saving) return;                                   // our own save is landing; edSaved takes it from here
  if (ED.pending.length && ED.did && !confirm("You have unsaved edits. Open the other version and drop them?")) { const keep = ED.did; S.p.current = keep; S.deck = null; setTimeout(render); return; }
  ED.loading = d.id;
  try {
    const w = await api(`/api/decks/${d.id}/spec`);
    Object.assign(ED, { did: d.id, spec: w.spec, base: clone(w.spec), geo: w.geometry || [], bt: w.bound || [], shadow: {}, undo: [], redo: [], pending: [], sel: [], error: null });
    ED.uids = w.spec.slides.map(() => ED.seq++); ED.baseUids = ED.uids.slice();
  } catch (e) { toast(e.message, true); }
  ED.loading = null;
  ED.stageKey = "";
  if (S.deck && S.deck.id === d.id) paintDeck($(".deck"));
}

/** Apply ops as one undo step. inv undoes them; both are patches on the whole spec. */
function commit(label, ops, inv, opts = {}) {
  if (!ops.length) return;
  const before = ED.uids.slice();
  ED.spec = patchApply(ED.spec, ops);
  ED.uids = uidsAfter(ops, ED.uids);
  const now = Date.now();
  const top = ED.undo[ED.undo.length - 1];
  if (opts.group && top && top.group === opts.group && now - ED.lastT < 1500) {   // typing in one field is one step
    top.ops = top.ops.concat(ops); top.inv = inv.concat(top.inv); top.uidsAfter = ED.uids.slice();
  } else {
    ED.undo.push({ label, ops, inv, group: opts.group || null, uidsBefore: before, uidsAfter: ED.uids.slice(), slide: S.slide });
    if (ED.undo.length > 300) ED.undo.shift();
  }
  ED.lastT = now;
  ED.redo = [];
  ED.pending.push(...ops);
  if (S.slide >= ED.spec.slides.length) S.slide = ED.spec.slides.length - 1;
  scheduleSave();
  if (opts.soft) { paintBoxes(); paintPanes(); refreshFilm(); }
  else if (!opts.quiet) edPaint(ops);
}
/** Change one slide with a function on a copy; the diff is the patch. */
function editSlide(label, fn, opts = {}) {
  const n = opts.slide ?? S.slide;
  const old = ED.spec.slides[n];
  const nw = clone(old);
  if (fn(nw) === false) return;
  commit(label, diff(`/slides/${n}`, old, nw), diff(`/slides/${n}`, nw, old), opts);
}
function editDeck(label, fn, opts = {}) {
  const nw = clone(ED.spec);
  if (fn(nw) === false) return;
  commit(label, diff("", ED.spec, nw), diff("", nw, ED.spec), opts);
}
function applyOps(label, ops) {   // a patch from outside (AI, Code panel): the inverse is a diff of the result
  const nw = patchApply(ED.spec, ops);
  commit(label, ops, diff("", nw, ED.spec));
}
function undo() {
  const e = ED.undo.pop(); if (!e) return;
  ED.spec = patchApply(ED.spec, e.inv); ED.uids = e.uidsBefore.slice(); ED.redo.push(e); ED.pending.push(...e.inv);
  S.slide = Math.min(e.slide, ED.spec.slides.length - 1); ED.sel = []; scheduleSave(); edPaint(); toast(`Undone: ${e.label}`);
}
function redo() {
  const e = ED.redo.pop(); if (!e) return;
  ED.spec = patchApply(ED.spec, e.ops); ED.uids = e.uidsAfter.slice(); ED.undo.push(e); ED.pending.push(...e.ops);
  S.slide = Math.min(e.slide, ED.spec.slides.length - 1); scheduleSave(); edPaint();
}

function scheduleSave(ms) {
  clearTimeout(ED.timer);
  paintStatus();
  if (ED.autosave) ED.timer = setTimeout(flush, ms ?? 1800);
}
async function flush() {
  if (ED.saving || !ED.pending.length || !ED.did) return;
  clearTimeout(ED.timer);
  const ops = ED.pending.splice(0), snap = clone(ED.spec), uids = ED.uids.slice();
  const label = (ED.undo[ED.undo.length - 1] || {}).label || "Edits";
  ED.saving = true; ED.error = null; paintStatus();
  try {
    const r = await api(`/api/decks/${ED.did}/patch`, { body: { ops, label: label.slice(0, 120) } });
    let j;
    for (;;) { await new Promise((ok) => setTimeout(ok, 600)); j = await api(`/api/jobs/${r.job}`); if (j.status !== "running") break; }
    if (j.status !== "done") throw new Error(j.error || "the save stopped");
    await edSaved(j.result.deck, snap, uids);
  } catch (e) {
    ED.pending.unshift(...ops); ED.error = e.message; toast(`Not saved: ${e.message}`, true);
  }
  ED.saving = false; paintStatus();
  if (ED.pending.length && !ED.error) scheduleSave(400);
}
async function edSaved(did, snap, uids) {
  const [w, d, p] = await Promise.all([api(`/api/decks/${did}/spec`), api(`/api/decks/${did}`), api(`/api/projects/${S.pid}`)]);
  Object.assign(ED, { did, base: snap, geo: w.geometry || [], bt: w.bound || [], baseUids: uids, savedAt: Date.now() });
  S.p = p; S.deck = { ...d, panel: d.panel }; S.p.current = did;
  const saved = new Set(snap.slides.flatMap((x) => (isFree(x) ? (x.boxes || []).map((b) => b.id) : [])));
  for (const id of Object.keys(ED.shadow)) if (saved.has(id)) delete ED.shadow[id];   // the render now draws them
  ED.stageKey = "";
  paintDeck($(".deck"));
}

/* ---------------------------------------------------------------- selection and targets */

const boxesOf = (s) => (isFree(s) ? s.boxes || [] : []);
const bi = (t) => { const m = /^boxes\[(\d+)\]$/.exec(t); return m ? +m[1] : -1; };
function rectOf(t, s, g) {   // fractions of the slide
  const i = bi(t);
  if (i >= 0) { const b = (s.boxes || [])[i]; return b ? { x: b.x, y: b.y, w: b.w, h: b.h } : null; }
  if (!g) return null;
  const px = t === "title" ? g.head : t === "message" ? g.msg : (((g.blocks || []).find((b) => `blocks[${b.j}]` === t) || {}).box);
  return px ? { x: px[0] / SW, y: px[1] / SH, w: px[2] / SW, h: px[3] / SH } : null;
}
function targetsOf(s, g) {
  if (isFree(s)) return (s.boxes || []).map((b, i) => ({ t: `boxes[${i}]`, label: `${i + 1} ${b.role || b.shape || (b.image ? "picture" : b.block || b.chart ? (b.block || {}).type || "chart" : "text")}` }));
  const out = [];
  if (g && g.head && s.title) out.push({ t: "title", label: "Title" });
  if (g && g.msg && s.message) out.push({ t: "message", label: "Key message" });
  for (const b of (g && g.blocks) || []) if (b.j !== null && b.j !== undefined) out.push({ t: `blocks[${b.j}]`, label: `${b.type} ${b.j + 1}` });
  return out;
}
function withGroups(sel) {   // a box in a group selects its group
  const s = edSlide(); if (!isFree(s)) return sel;
  const gs = new Set(sel.map((t) => ((s.boxes[bi(t)] || {}).group)).filter(Boolean));
  if (!gs.size) return sel;
  const out = new Set(sel);
  s.boxes.forEach((b, i) => { if (b.group && gs.has(b.group)) out.add(`boxes[${i}]`); });
  return [...out];
}
function select(ts, add) {
  ED.sel = withGroups(add ? [...new Set([...ED.sel, ...ts])] : ts);
  paintSel(); paintPanes();
}

/* ---------------------------------------------------------------- the stage */

function richHTML(t) {
  const e = String(t || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return e.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/==(.+?)==/g, `<span style="color:${colors().accent || "#C15F3C"}">$1</span>`).replace(/\n/g, "<br>");
}
const cq = (px) => `${(px / SW) * 100}cqw`;
function rgba(hex, a) { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; }

/** One canvas box as the browser draws it; `crop` gives a block its last render. */
/** The words a text box shows: what {{name.field}} reads as in the last render, while the words are unchanged. */
function shownText(k, bx, i) {
  const raw = String(bx.text || "");
  if (!raw.includes("{{")) return raw;
  const sh = bx.id && ED.shadow[bx.id];
  if (sh && sh.raw === raw && sh.text) return sh.text;
  const b = baseIndex(k); if (b < 0) return raw;
  const bs = ED.base.slides[b] || {}, bt = ED.bt[b] || {};
  if (isFree(bs)) { const j = bx.id ? (bs.boxes || []).findIndex((x) => x.id === bx.id) : i;
    if (j >= 0 && (bs.boxes[j] || {}).text === raw && bt.boxes && typeof bt.boxes[j] === "string") return bt.boxes[j]; }
  return raw;
}

function boxNode(bx, i, crop, shown) {
  const el = document.createElement("div");
  el.className = "eb";
  el.dataset.t = `boxes[${i}]`;
  place(el, bx);
  const face = [];
  if (bx.fill) face.push(`background:${bx.opacity !== undefined && bx.opacity < 1 ? rgba(bx.fill, bx.opacity) : bx.fill}`);
  if (bx.line_color && (bx.line_w ?? 2) > 0) face.push(`border:${cq(bx.line_w ?? 2)} ${bx.dash ? "dashed" : "solid"} ${bx.line_color}`);
  if (bx.shape === "ellipse") face.push("border-radius:50%");
  else if (bx.radius !== undefined || bx.shape === "round") face.push(`border-radius:${cq(bx.radius ?? 24)}`);
  if (bx.shadow) face.push(`box-shadow:0 ${cq(8)} ${cq(24)} rgba(0,0,0,.18)`);
  el.style.cssText += face.join(";");
  if (bx.image && bx.image.src) {
    const im = h("img", { src: bx.image.src, alt: "", draggable: false });
    el.append(im);
  } else if (bx.block || bx.chart) {
    const c = h("div", { class: "ebc" });
    if (crop) { c.style.backgroundImage = `url("${crop.png}")`; c.style.backgroundSize = `${100 / crop.r.w}% ${100 / crop.r.h}%`;
      c.style.backgroundPosition = `${crop.r.w < 1 ? (crop.r.x / (1 - crop.r.w)) * 100 : 0}% ${crop.r.h < 1 ? (crop.r.y / (1 - crop.r.h)) * 100 : 0}%`; }
    else c.append(h("span", { "data-ui": true }, `${(bx.block || {}).type || "chart"}: drawn at save`));
    el.append(c);
  } else if ("text" in bx) {
    const t = h("div", { class: "ebt" });
    const al = bx.align || "left";
    t.style.cssText = `font-size:${cq(bx.size || 24)};color:${bx.color || colors().ink || "#222"};font-weight:${bx.bold ? 700 : 400};`
      + `font-style:${bx.italic ? "italic" : "normal"};text-decoration:${bx.underline ? "underline" : "none"};text-align:${al};line-height:${bx.line || 1.2};`
      + `white-space:${(bx.wrap ?? bx.role === "body") ? "normal" : "nowrap"};`
      + (bx.font && FONT_CSS[bx.font] ? `font-family:${FONT_CSS[bx.font]};` : packFont());
    el.style.alignItems = { top: "flex-start", bottom: "flex-end" }[bx.valign] || "center";
    el.style.justifyContent = { center: "center", right: "flex-end" }[al] || "flex-start";
    const words = shown ?? bx.text ?? "";
    t.innerHTML = bx.bullets ? String(words).split("\n").filter((x) => x.trim()).map((x) => "&#8226; " + richHTML(x)).join("<br>") : richHTML(words);
    el.append(t);
  }
  return el;
}
function packFont() { const f = (edPack().fonts || {}); const fam = f.body || f.sans; return fam ? `font-family:${fam};` : ""; }
function place(el, r) { el.style.left = `${r.x * 100}%`; el.style.top = `${r.y * 100}%`; el.style.width = `${r.w * 100}%`; el.style.height = `${r.h * 100}%`; }

/** Where a canvas box was when the shown PNG was rendered (its id, else its place in the list). */
function baseRect(bx, i) {
  const sh = bx.id && ED.shadow[bx.id];
  if (sh && sh.rect) return sh.rect;
  const b = baseIndex(S.slide); if (b < 0) return null;
  const old = (ED.base.slides[b] || {}).boxes || [];
  const o = (bx.id && old.find((x) => x.id === bx.id)) || (old[i] && (old[i].block || old[i].chart) ? old[i] : null);
  return o ? { x: o.x, y: o.y, w: o.w, h: o.h } : null;
}

function edStage(d) {
  if (!ED.spec || ED.did !== d.id) {
    edEnsure(d);
    return h("div", { class: "ed-wrap" }, h("div", { class: "ed-stage sk" }, h("div", { class: "sk-bar" })));
  }
  const key = `${ED.did}:${S.slide}:${ED.uids[S.slide]}`;
  if (ED.stageEl && ED.stageKey === key) { paintBoxes(); return ED.stageWrap; }
  ED.stageKey = key;
  const stage = h("div", { class: "ed-stage", "data-raw": true });        // the slide itself: never translated
  const wrap = h("div", { class: "ed-wrap", tabindex: "-1" }, stage);
  ED.stageEl = stage; ED.stageWrap = wrap;
  wrap.addEventListener("wheel", (e) => { if (e.ctrlKey) { e.preventDefault(); setZoom(ED.zoom * (e.deltaY < 0 ? 1.1 : 1 / 1.1)); } }, { passive: false });
  stage.addEventListener("pointerdown", stageDown);
  stage.addEventListener("dblclick", stageDbl);
  stage.addEventListener("contextmenu", (e) => { e.preventDefault(); ctxMenu(e); });
  paintBoxes();
  setZoom(ED.zoom, true);
  return wrap;
}

function paintBoxes() {
  const stage = ED.stageEl; if (!stage) return;
  const s = edSlide(); if (!s) return;
  const g = geoOf(S.slide), png = pngOf(S.slide);
  const kids = [];
  if (isFree(s)) {
    const bg = s.image && s.image.src ? h("img", { class: "ed-bg", src: s.image.src.startsWith("data:") && baseIndex(S.slide) >= 0 ? `/api/decks/${ED.did}/canvas-bg/${baseIndex(S.slide)}` : s.image.src, alt: "", draggable: false }) : null;
    if (bg) bg.onerror = () => { bg.src = s.image.src; };
    stage.style.background = colors().paper || "#fff";
    if (bg) kids.push(bg);
    (s.boxes || []).forEach((bx, i) => { const r = baseRect(bx, i); kids.push(boxNode(bx, i, r && png ? { png, r } : null, shownText(S.slide, bx, i))); });
  } else {
    stage.style.background = colors().paper || "#fff";
    if (png) kids.push(h("img", { class: "ed-bg", src: png, alt: s.title || "", draggable: false }));
    else kids.push(h("div", { class: "ed-new" }, s.title || h("span", { "data-ui": true }, "New slide"), h("small", { "data-ui": true }, "Saved slides show their render here")));
    for (const t of targetsOf(s, g)) {
      const r = rectOf(t.t, s, g); if (!r) continue;
      const el = h("div", { class: "eo", "data-ui": true, "data-t": t.t, title: `${t.label}: click to select, double-click to edit` }); place(el, r); kids.push(el);
    }
  }
  kids.push(h("div", { class: "ed-guides" }), h("div", { class: "ed-sel" }));
  const was = stage.querySelector(":scope > img.ed-bg");   // keep the decoded picture: no flash on an edit
  const k0 = kids.findIndex((x) => x.classList && x.classList.contains("ed-bg") && x.tagName === "IMG");
  if (was && k0 >= 0 && was.getAttribute("src") === kids[k0].getAttribute("src")) kids[k0] = was;
  stage.replaceChildren(...kids);
  paintSel();
}

function paintSel() {
  const stage = ED.stageEl; if (!stage) return;
  stage.querySelectorAll(".eb, .eo").forEach((el) => el.classList.toggle("on", ED.sel.includes(el.dataset.t)));
  const layer = stage.querySelector(".ed-sel"); if (!layer) return;
  const s = edSlide(), g = geoOf(S.slide);
  const rs = ED.sel.map((t) => rectOf(t, s, g)).filter(Boolean);
  if (!rs.length) { layer.replaceChildren(); return; }
  const x0 = Math.min(...rs.map((r) => r.x)), y0 = Math.min(...rs.map((r) => r.y)), x1 = Math.max(...rs.map((r) => r.x + r.w)), y1 = Math.max(...rs.map((r) => r.y + r.h));
  const frame = h("div", { class: "sel-frame" + (isFree(s) ? "" : " ro") });
  place(frame, { x: x0, y: y0, w: x1 - x0, h: y1 - y0 });
  if (isFree(s)) for (const hd of ["nw", "n", "ne", "e", "se", "s", "sw", "w"]) frame.append(h("i", { class: "hd hd-" + hd, "data-h": hd }));
  const anims = (s.animations || []).map((a, k) => [a, k]).filter(([a]) => ED.sel.includes(a.target));
  if (anims.length) frame.append(h("b", { class: "sel-anim" }, anims.map(([, k]) => k + 1).join(" ")));
  layer.replaceChildren(frame);
}

function setZoom(z, quiet) {
  ED.zoom = Math.max(0.25, Math.min(4, z));
  if (ED.stageEl) ED.stageEl.style.setProperty("--z", ED.zoom);
  if (!quiet) { const zl = $(".zoom-l"); if (zl) zl.textContent = `${Math.round(ED.zoom * 100)}%`; }
}

/* ---------------------------------------------------------------- pointer: select, marquee, move, resize, guides */

function stageDown(e) {
  if (e.button !== 0 || ED.playing) return;
  if (e.target.isContentEditable) return;
  const stage = ED.stageEl, s = edSlide();
  const R = stage.getBoundingClientRect();
  const fx = (cx) => (cx - R.left) / R.width, fy = (cy) => (cy - R.top) / R.height;
  const hd = e.target.dataset && e.target.dataset.h;
  const hit = e.target.closest(".eb, .eo");
  if (!hd && !hit) {   // marquee
    const x0 = fx(e.clientX), y0 = fy(e.clientY), add = e.shiftKey || e.ctrlKey || e.metaKey, start = add ? ED.sel.slice() : [];
    if (!add) select([]);
    const box = h("div", { class: "marq" }); stage.append(box);
    stage.setPointerCapture(e.pointerId);
    const mv = (ev) => {
      const x1 = fx(ev.clientX), y1 = fy(ev.clientY);
      const r = { x: Math.min(x0, x1), y: Math.min(y0, y1), w: Math.abs(x1 - x0), h: Math.abs(y1 - y0) };
      place(box, r);
      const g = geoOf(S.slide);
      const inside = targetsOf(s, g).map((t) => t.t).filter((t) => { const q = rectOf(t, s, g); return q && q.x < r.x + r.w && q.x + q.w > r.x && q.y < r.y + r.h && q.y + q.h > r.y; });
      ED.sel = withGroups([...new Set([...start, ...inside])]); paintSel();
    };
    const up = () => { stage.removeEventListener("pointermove", mv); stage.removeEventListener("pointerup", up); box.remove(); paintPanes(); };
    stage.addEventListener("pointermove", mv); stage.addEventListener("pointerup", up);
    return;
  }
  if (hit && !hd) {
    const t = hit.dataset.t;
    if (e.shiftKey || e.ctrlKey || e.metaKey) { ED.sel.includes(t) ? select(ED.sel.filter((x) => x !== t)) : select([t], true); return; }
    if (!ED.sel.includes(t)) select([t]);
  }
  if (!isFree(s)) {   // laid-out slide: select only; dragging offers a free layout
    if (hit && !hd) {
      const sx = e.clientX, sy = e.clientY;
      const mv = (ev) => { if (Math.hypot(ev.clientX - sx, ev.clientY - sy) > 6) { stage.removeEventListener("pointermove", mv); freeHint(); } };
      stage.addEventListener("pointermove", mv); stage.addEventListener("pointerup", () => stage.removeEventListener("pointermove", mv), { once: true });
    }
    return;
  }
  dragBoxes(e, hd, R);
}

function freeHint() {
  if ($(".ed-hint")) return;
  const bar = h("div", { class: "ed-hint" }, "This slide is laid out by the engine. Make it a free layout to move and resize its parts by hand.",
    h("button", { class: "btn xs primary", onclick: () => { bar.remove(); toFree(); } }, "Make free layout"),
    h("button", { class: "btn xs ghost", onclick: () => bar.remove() }, "Not now"));
  ED.stageWrap.prepend(bar);
  setTimeout(() => bar.remove(), 9000);
}

function dragBoxes(e, hd, R) {
  const stage = ED.stageEl, s = edSlide();
  const ids = ED.sel.map(bi).filter((i) => i >= 0);
  if (!ids.length) return;
  const start = ids.map((i) => ({ i, ...s.boxes[i] }));
  const els = ids.map((i) => stage.querySelector(`.eb[data-t="boxes[${i}]"]`));
  const frame = stage.querySelector(".sel-frame");
  const bb = { x: Math.min(...start.map((b) => b.x)), y: Math.min(...start.map((b) => b.y)) };
  bb.w = Math.max(...start.map((b) => b.x + b.w)) - bb.x; bb.h = Math.max(...start.map((b) => b.y + b.h)) - bb.y;
  // snap lines: slide edges and centre, every other box's edges and centre
  const xs = [0, 0.5, 1], ys = [0, 0.5, 1];
  if (ED.grid) s.boxes.forEach((b, i) => { if (!ids.includes(i)) { xs.push(b.x, b.x + b.w / 2, b.x + b.w); ys.push(b.y, b.y + b.h / 2, b.y + b.h); } });
  const tolX = 7 / R.width, tolY = 7 / R.height;
  const snap = (vals, lines, tol) => { let best = null; for (const v of vals) for (const l of lines) { const d = l - v; if (Math.abs(d) <= tol && (!best || Math.abs(d) < Math.abs(best.d))) best = { d, l }; } return best; };
  const guides = stage.querySelector(".ed-guides");
  const sx = e.clientX, sy = e.clientY;
  let raf = 0, last = null, moved = false;
  stage.setPointerCapture(e.pointerId);
  const frame0 = frame ? { l: frame.style.left, t: frame.style.top, w: frame.style.width, h: frame.style.height } : null;
  const apply = () => {
    raf = 0; if (!last) return;
    const ev = last;
    let dx = (ev.clientX - sx) / R.width, dy = (ev.clientY - sy) / R.height;
    const gl = [];
    if (!hd) {
      if (ev.shiftKey) { if (Math.abs(dx) > Math.abs(dy)) dy = 0; else dx = 0; }   // Shift keeps the drag straight
      if (ED.grid && !ev.altKey) {
        const a = snap([bb.x + dx, bb.x + bb.w / 2 + dx, bb.x + bb.w + dx], xs, tolX); if (a) { dx += a.d; gl.push(["v", a.l]); }
        const b = snap([bb.y + dy, bb.y + bb.h / 2 + dy, bb.y + bb.h + dy], ys, tolY); if (b) { dy += b.d; gl.push(["h", b.l]); }
      }
      const tx = dx * R.width, ty = dy * R.height;
      for (const el of els) if (el) el.style.transform = `translate3d(${tx}px,${ty}px,0)`;
      if (frame) frame.style.transform = `translate3d(${tx}px,${ty}px,0)`;
      last.d = { dx, dy };
    } else {   // resize the selection box from a handle; Shift keeps the shape
      let { x, y, w, h: hh } = bb;
      if (hd.includes("e")) w = Math.max(0.01, bb.w + dx);
      if (hd.includes("s")) hh = Math.max(0.01, bb.h + dy);
      if (hd.includes("w")) { w = Math.max(0.01, bb.w - dx); x = bb.x + bb.w - w; }
      if (hd.includes("n")) { hh = Math.max(0.01, bb.h - dy); y = bb.y + bb.h - hh; }
      if (ev.shiftKey && hd.length === 2) { const k = Math.max(w / bb.w, hh / bb.h); w = bb.w * k; hh = bb.h * k; if (hd.includes("w")) x = bb.x + bb.w - w; if (hd.includes("n")) y = bb.y + bb.h - hh; }
      if (ED.grid && !ev.altKey) {
        if (hd.includes("e")) { const a = snap([x + w], xs, tolX); if (a) { w += a.d; gl.push(["v", a.l]); } }
        if (hd.includes("s")) { const b = snap([y + hh], ys, tolY); if (b) { hh += b.d; gl.push(["h", b.l]); } }
      }
      const sxk = w / bb.w, syk = hh / bb.h;
      const now = start.map((b) => ({ i: b.i, x: x + (b.x - bb.x) * sxk, y: y + (b.y - bb.y) * syk, w: b.w * sxk, h: b.h * syk }));
      now.forEach((r, k) => { if (els[k]) place(els[k], r); });
      if (frame) place(frame, { x, y, w, h: hh });
      last.d = { now };
    }
    guides.replaceChildren(...gl.map(([k, v]) => h("i", { class: "gl " + k, style: k === "v" ? `left:${v * 100}%` : `top:${v * 100}%` })));
    moved = true;
  };
  const mv = (ev) => { last = ev; if (!raf) raf = requestAnimationFrame(apply); };
  const up = () => {
    stage.removeEventListener("pointermove", mv); stage.removeEventListener("pointerup", up);
    if (raf) { cancelAnimationFrame(raf); apply(); }
    guides.replaceChildren();
    for (const el of els) if (el) el.style.transform = "";
    if (frame) { frame.style.transform = ""; if (frame0) Object.assign(frame.style, { left: frame0.l, top: frame0.t, width: frame0.w, height: frame0.h }); }
    if (!moved || !last || !last.d) return;
    const hit = document.elementFromPoint(last.clientX, last.clientY);
    const thumb = hit && hit.closest(".film button");
    if (!hd && thumb && thumb.parentElement) {
      const to = [...thumb.parentElement.querySelectorAll("button:not(.fadd)")].indexOf(thumb);
      if (to >= 0 && to !== S.slide && ED.spec.slides[to]) {
        const from = S.slide, moving = ids.map((i) => clone(s.boxes[i]));
        const left = s.boxes.filter((_, i) => !ids.includes(i));
        const dest = [...(ED.spec.slides[to].boxes || []), ...moving];
        commit("Move to slide", [
          { op: "replace", path: `/slides/${to}/boxes`, value: dest },
          { op: "replace", path: `/slides/${from}/boxes`, value: left },
        ], [
          { op: "replace", path: `/slides/${from}/boxes`, value: clone(s.boxes) },
          { op: "replace", path: `/slides/${to}/boxes`, value: clone(ED.spec.slides[to].boxes || []) },
        ]);
        goSlide(to);
        return;
      }
    }
    const d = last.d;
    editSlide(hd ? "Resize" : "Move", (sl) => {
      if (d.now) d.now.forEach((r) => Object.assign(sl.boxes[r.i], { x: r4(r.x), y: r4(r.y), w: r4(r.w), h: r4(r.h) }));
      else start.forEach((b) => Object.assign(sl.boxes[b.i], { x: r4(Math.min(1.05, Math.max(-0.05, b.x + d.dx))), y: r4(Math.min(1.05, Math.max(-0.05, b.y + d.dy))) }));
    });
  };
  stage.addEventListener("pointermove", mv); stage.addEventListener("pointerup", up);
  e.preventDefault();
}

function stageDbl(e) {
  const hit = e.target.closest(".eb, .eo"); if (!hit) return;
  const t = hit.dataset.t, s = edSlide();
  if (isFree(s)) {
    const i = bi(t), bx = s.boxes[i];
    if (!bx || !("text" in bx)) { if (bx && (bx.block || bx.chart)) wbShow("format"); return; }
    const el = hit.querySelector(".ebt"); if (!el) return;
    typeIn(el, bx.text || "", (v) => editSlide("Typing", (sl) => { sl.boxes[i].text = v; }));
  } else if (t === "title" || t === "message") {
    const key = t === "title" ? "title" : "message";
    const g = geoOf(S.slide);
    const el = h("div", { class: "eo-edit", "data-raw": true, style: `font-size:${cq(t === "title" ? (g && g.title_px) || 44 : 26)};color:${colors().ink || "#222"}` });
    hit.append(el);
    typeIn(el, s[key] || "", (v) => { el.remove(); if (v !== (s[key] || "")) editSlide(t === "title" ? "Title" : "Key message", (sl) => { sl[key] = v; }); }, () => el.remove());
  } else { wbShow("format"); }
}

function typeIn(el, text, done, cancel) {
  el.textContent = text; el.contentEditable = "true"; el.classList.add("typing"); el.style.whiteSpace = "pre-wrap"; el.focus();
  const r = document.createRange(); r.selectNodeContents(el); const sel = getSelection(); sel.removeAllRanges(); sel.addRange(r);
  let gone = false;
  const end = (ok) => { if (gone) return; gone = true; el.contentEditable = "false"; el.classList.remove("typing"); const v = el.innerText.replace(/\n$/, "");
    if (ok && v !== text) done(v); else { if (cancel) cancel(); paintBoxes(); } };
  el.addEventListener("blur", () => end(true), { once: true });
  el.addEventListener("keydown", (ev) => { ev.stopPropagation(); if (ev.key === "Escape") { el.textContent = text; end(false); } if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); el.blur(); } });
}

/* ---------------------------------------------------------------- commands */

function needFree(what) { if (isFree(edSlide())) return true; toast(`${what}: make this slide a free layout first (Home > Free layout)`, true); return false; }
const selBoxes = () => ED.sel.map(bi).filter((i) => i >= 0);
const newId = () => "b" + Math.random().toString(36).slice(2, 8);

/** Map animation targets when boxes change places; -1 drops the animation. */
function remap(sl, f) {
  if (!sl.animations) return;
  sl.animations = sl.animations.map((a) => { const i = bi(a.target); if (i < 0) return a; const j = f(i); return j < 0 ? null : { ...a, target: `boxes[${j}]` }; }).filter(Boolean);
  if (!sl.animations.length) delete sl.animations;
}

function toFree() {
  const s = edSlide(), g = geoOf(S.slide);
  if (isFree(s)) return;
  if (!g) { toast("Save first: the slide's places come from its render", true); return; }
  const c = colors();
  const boxes = [], map = {};
  const R = (px) => ({ x: r4(px[0] / SW), y: r4(px[1] / SH), w: r4(px[2] / SW), h: r4(px[3] / SH) });
  const bt = ED.bt[baseIndex(S.slide)] || {};
  const put = (bx, shadow) => { ED.shadow[bx.id] = shadow; boxes.push(bx); };
  if (s.title && g.head) { map.title = boxes.length; put({ id: newId(), ...R(g.head), text: s.title, size: g.title_px || 44, bold: true, color: c.ink || "#1F1C18", role: "title", wrap: true, valign: "top" }, { raw: s.title, text: bt.title }); }
  if (s.message && g.msg) { map.message = boxes.length; put({ id: newId(), ...R(g.msg), text: s.message, size: 26, color: c.ink || "#1F1C18", role: "body", wrap: true }, { raw: s.message, text: bt.message }); }
  for (const b of g.blocks || []) { const blk = (s.blocks || [])[b.j]; if (!blk) continue; map[`blocks[${b.j}]`] = boxes.length; put({ id: newId(), ...R(b.box), block: blk, role: blk.type }, { rect: R(b.box) }); }
  if (s.source) boxes.push({ id: newId(), x: 0.04, y: 0.94, w: 0.7, h: 0.04, text: `Source: ${s.source}`, size: 16, color: c.ink2 || c.muted || "#6B665E", role: "source" });
  editSlide("Free layout", (sl) => {
    const anims = (sl.animations || []).map((a) => (map[a.target] !== undefined ? { ...a, target: `boxes[${map[a.target]}]` } : null)).filter(Boolean);
    for (const k of ["blocks", "message", "subtitle", "kicker", "seed"]) delete sl[k];
    Object.assign(sl, { layout: "canvas", boxes });
    if (anims.length) sl.animations = anims; else delete sl.animations;
  });
  ED.sel = []; toast("Free layout: drag, resize and type anywhere. Undo (Ctrl+Z) brings the engine layout back.");
}

function addBox(kind, extra = {}) {
  if (!needFree("Insert")) return;
  const c = colors();
  const base = { id: newId(), x: 0.36, y: 0.4, w: 0.28, h: 0.14 };
  const bx = kind === "text" ? { ...base, text: "New text", size: 32, color: c.ink || "#1F1C18", role: "body", wrap: true }
    : kind === "shape" ? { ...base, w: 0.18, h: 0.2, shape: extra.shape || "rect", fill: c.accent || "#2453C9", role: "shape" }
    : kind === "chart" ? { ...base, x: 0.2, y: 0.25, w: 0.6, h: 0.55, role: "chart", block: chartBlock() }
    : kind === "table" ? { ...base, x: 0.15, y: 0.25, w: 0.7, h: 0.5, role: "table", block: tableBlock() }
    : { ...base, ...extra };
  editSlide(`Insert ${kind}`, (sl) => { sl.boxes = sl.boxes || []; sl.boxes.push(bx); });
  select([`boxes[${edSlide().boxes.length - 1}]`]); wbShow("format");
}
function firstSet() { return (S.p.datasets || []).find((d) => d.role !== "raw") || null; }
function chartBlock() {
  const ds = firstSet();
  if (ds) return { type: "chart", chart: "column", data: ds.name, title: ds.label || ds.name };
  return { type: "chart", chart: "column", title: "Chart title", categories: ["A", "B", "C"], series: [{ name: "Series 1", values: [1, 2, 3] }] };
}
function tableBlock() {
  const ds = firstSet();
  if (ds) return { type: "table", data: ds.name, title: ds.label || ds.name };
  return { type: "table", columns: [{ key: "item", label: "Item" }, { key: "note", label: "Note" }], rows: [{ item: "First", note: "Text" }, { item: "Second", note: "Text" }] };
}
function addPicture() {
  if (!needFree("Picture")) return;
  const f = h("input", { type: "file", accept: "image/png,image/jpeg,image/webp" });
  f.onchange = () => { const file = f.files[0]; if (!file) return; if (file.size > 4e6) { toast("Pictures up to 4 MB", true); return; }
    const rd = new FileReader(); rd.onload = () => addBox("image", { x: 0.3, y: 0.25, w: 0.4, h: 0.5, image: { src: rd.result, licence: "own", fit: "cover" }, role: "picture" }); rd.readAsDataURL(file); };
  f.click();
}

function delSel() {
  const ids = selBoxes();
  if (!ids.length) { if (ED.sel.length) toast("Parts of a laid-out slide are removed in its words or in the Code panel", true); return; }
  editSlide("Delete", (sl) => {
    const keep = new Set(ids);
    const order = sl.boxes.map((_, i) => i).filter((i) => !keep.has(i));
    sl.boxes = order.map((i) => sl.boxes[i]);
    remap(sl, (i) => order.indexOf(i));
  });
  select([]);
}
function nudge(dx, dy) {
  const ids = selBoxes(); if (!ids.length) return false;
  editSlide("Nudge", (sl) => ids.forEach((i) => { sl.boxes[i].x = r4(sl.boxes[i].x + dx); sl.boxes[i].y = r4(sl.boxes[i].y + dy); }), { group: "nudge", soft: true });
  return true;
}
function copySel(cut) {
  const s = edSlide(), g = geoOf(S.slide);
  let boxes;
  if (isFree(s)) boxes = selBoxes().map((i) => clone(s.boxes[i]));
  else boxes = ED.sel.filter((t) => /^blocks\[/.test(t)).map((t) => ({ ...rectOf(t, s, g), block: clone(s.blocks[+t.slice(7, -1)]), role: "block" }));
  if (!boxes.length) return;
  ED.clip = { boxes, from: ED.uids[S.slide] };
  try { localStorage.setItem("ds-clip", JSON.stringify(ED.clip)); } catch (e) {}
  toast(`${cut ? "Cut" : "Copied"} ${boxes.length} item(s)`);
  if (cut && isFree(s)) delSel();
}
function paste() {
  let clip = ED.clip;
  try { clip = JSON.parse(localStorage.getItem("ds-clip") || "null") || clip; } catch (e) {}
  if (!clip || !clip.boxes.length || !needFree("Paste")) return;
  const off = clip.from === ED.uids[S.slide] ? 0.02 : 0;
  const n0 = edSlide().boxes.length;
  editSlide("Paste", (sl) => { for (const b of clip.boxes) sl.boxes.push({ ...clone(b), id: newId(), x: r4(b.x + off), y: r4(b.y + off) }); });
  if (off) { clip.boxes = clip.boxes.map((b) => ({ ...b, x: b.x + off, y: b.y + off })); ED.clip = clip; try { localStorage.setItem("ds-clip", JSON.stringify(clip)); } catch (e) {} }
  select(clip.boxes.map((_, k) => `boxes[${n0 + k}]`));
}
function duplicate() {
  const ids = selBoxes(); if (!ids.length) return;
  const n0 = edSlide().boxes.length;
  const gmap = {};
  editSlide("Duplicate", (sl) => ids.forEach((i) => { const b = clone(sl.boxes[i]); if (b.group) b.group = gmap[b.group] = gmap[b.group] || "g" + newId(); sl.boxes.push({ ...b, id: newId(), x: r4(b.x + 0.02), y: r4(b.y + 0.02) }); }));
  select(ids.map((_, k) => `boxes[${n0 + k}]`));
}
function zorder(how) {
  const ids = selBoxes(); if (!ids.length) return;
  editSlide("Order", (sl) => {
    const n = sl.boxes.length, sel = new Set(ids);
    let order = sl.boxes.map((_, i) => i);
    if (how === "front") order = [...order.filter((i) => !sel.has(i)), ...ids];
    else if (how === "back") order = [...ids, ...order.filter((i) => !sel.has(i))];
    else if (how === "forward") { for (let k = n - 2; k >= 0; k--) if (sel.has(order[k]) && !sel.has(order[k + 1])) [order[k], order[k + 1]] = [order[k + 1], order[k]]; }
    else { for (let k = 1; k < n; k++) if (sel.has(order[k]) && !sel.has(order[k - 1])) [order[k], order[k - 1]] = [order[k - 1], order[k]]; }
    sl.boxes = order.map((i) => sl.boxes[i]);
    remap(sl, (i) => order.indexOf(i));
    ED.sel = ids.map((i) => `boxes[${order.indexOf(i)}]`);
  });
}
function alignSel(how) {
  const ids = selBoxes(); if (!ids.length) return;
  const s = edSlide();
  const rs = ids.map((i) => s.boxes[i]);
  const one = ids.length === 1;   // one box aligns to the slide
  const L = one ? 0 : Math.min(...rs.map((b) => b.x)), T = one ? 0 : Math.min(...rs.map((b) => b.y));
  const Rr = one ? 1 : Math.max(...rs.map((b) => b.x + b.w)), B = one ? 1 : Math.max(...rs.map((b) => b.y + b.h));
  editSlide("Align", (sl) => ids.forEach((i) => { const b = sl.boxes[i];
    if (how === "left") b.x = r4(L); if (how === "center") b.x = r4((L + Rr) / 2 - b.w / 2); if (how === "right") b.x = r4(Rr - b.w);
    if (how === "top") b.y = r4(T); if (how === "middle") b.y = r4((T + B) / 2 - b.h / 2); if (how === "bottom") b.y = r4(B - b.h); }));
}
function distribute(axis) {
  const ids = selBoxes(); if (ids.length < 3) { toast("Distribute needs three or more boxes"); return; }
  const s = edSlide(), k = axis === "h" ? "x" : "y", d = axis === "h" ? "w" : "h";
  const sorted = ids.slice().sort((a, b) => s.boxes[a][k] - s.boxes[b][k]);
  const first = s.boxes[sorted[0]], last = s.boxes[sorted[sorted.length - 1]];
  const total = sorted.reduce((a, i) => a + s.boxes[i][d], 0);
  const gap = (last[k] + last[d] - first[k] - total) / (sorted.length - 1);
  editSlide("Distribute", (sl) => { let at = first[k]; sorted.forEach((i) => { sl.boxes[i][k] = r4(at); at += sl.boxes[i][d] + gap; }); });
}
function groupSel(on) {
  const ids = selBoxes(); if (on && ids.length < 2) { toast("Select two or more boxes to group"); return; }
  const g = "g" + newId();
  editSlide(on ? "Group" : "Ungroup", (sl) => ids.forEach((i) => { if (on) sl.boxes[i].group = g; else delete sl.boxes[i].group; }));
}
function setProp(label, k, v, opts) {
  const ids = selBoxes(); if (!ids.length) return;
  editSlide(label, (sl) => ids.forEach((i) => { if (v === undefined || v === null || v === "") delete sl.boxes[i][k]; else sl.boxes[i][k] = v; }), opts);
}

/* slides */
function newSlide() {
  const c = colors();
  const s = { layout: "canvas", title: "New slide", boxes: [{ id: newId(), x: 0.06, y: 0.07, w: 0.88, h: 0.12, text: "New slide", size: 52, bold: true, color: c.ink || "#1F1C18", role: "title" },
    { id: newId(), x: 0.06, y: 0.25, w: 0.88, h: 0.6, text: "First point\nSecond point", bullets: true, size: 30, color: c.ink || "#1F1C18", role: "body", wrap: true, valign: "top" }] };
  const at = S.slide + 1;
  commit("New slide", [{ op: "add", path: `/slides/${at}`, value: s }], [{ op: "remove", path: `/slides/${at}` }]);
  goSlide(at);
}
function dupSlide(k = S.slide) { commit("Duplicate slide", [{ op: "copy", from: `/slides/${k}`, path: `/slides/${k + 1}` }], [{ op: "remove", path: `/slides/${k + 1}` }]); goSlide(k + 1); }
function delSlide(k = S.slide) {
  if (ED.spec.slides.length < 2) { toast("A deck keeps at least one slide", true); return; }
  commit("Delete slide", [{ op: "remove", path: `/slides/${k}` }], [{ op: "add", path: `/slides/${k}`, value: clone(ED.spec.slides[k]) }]);
  goSlide(Math.min(k, ED.spec.slides.length - 1));
}
function moveSlide(a, b) { if (a === b) return; commit("Move slide", [{ op: "move", from: `/slides/${a}`, path: `/slides/${b}` }], [{ op: "move", from: `/slides/${b}`, path: `/slides/${a}` }]); goSlide(b); }
function goSlide(k) { S.slide = Math.max(0, Math.min(k, ED.spec.slides.length - 1)); ED.sel = []; paintDeck($(".deck")); }

/* ---------------------------------------------------------------- motion: animations and transitions */

function addAnim(type, effect) {
  const s = edSlide(); const ts = ED.sel.length ? ED.sel : [];
  if (!ts.length) { toast("Select something on the slide first", true); return; }
  editSlide(`Animation: ${EFFECT_LABEL[effect]}`, (sl) => {
    sl.animations = sl.animations || [];
    ts.forEach((t, k) => sl.animations.push({ target: t, type, effect, trigger: k === 0 ? "click" : "with", duration: effect === "appear" ? 1 : 500,
      ...(["fly", "wipe"].includes(effect) ? { dir: "bottom" } : {}) }));
  });
  wbShow("motion");
  previewAnims(edSlide().animations.length - ts.length);
}
function setTransition(kind, extra = {}) {
  editSlide("Transition", (sl) => { if (kind === "none") sl.transition = "none"; else sl.transition = { kind, ...(typeof sl.transition === "object" ? sl.transition : {}), ...extra, kind }; });
  previewTransition();
}
const trOf = (s) => { const t = s && s.transition !== undefined ? s.transition : ((ED.spec && ED.spec.style) || {}).transition; return typeof t === "string" ? { kind: t } : t || { kind: "none" }; };

/** A play layer: the slide drawn so each animation target is its own element. */
function playLayer(k, host, want = []) {
  const s = ED.spec.slides[k], g = geoOf(k), png = pngOf(k);
  const layer = h("div", { class: "play", "data-raw": true });
  layer.style.background = colors().paper || "#fff";
  const parts = {};
  const animated = new Set((s.animations || []).map((a) => a.target));
  if (isFree(s)) {
    if (s.image && s.image.src) layer.append(h("img", { class: "ed-bg", src: baseIndex(k) >= 0 && s.image.src.startsWith("data:") ? `/api/decks/${ED.did}/canvas-bg/${baseIndex(k)}` : s.image.src, alt: "" }));
    (s.boxes || []).forEach((bx, i) => {
      const b = baseIndex(k), old = b >= 0 ? (ED.base.slides[b] || {}).boxes || [] : [];
      const o = (bx.id && ED.shadow[bx.id] && ED.shadow[bx.id].rect) || (bx.id && old.find((x) => x.id === bx.id)) || old[i];
      const el = boxNode(bx, i, png && o && (bx.block || bx.chart) ? { png, r: o } : null, shownText(k, bx, i));
      layer.append(el); parts[`boxes[${i}]`] = el;
    });
  } else if (png) {
    const cv = h("canvas", { class: "ed-bg", width: 1920, height: 1080 });
    layer.append(cv);
    const im = new Image(); im.src = png;
    const rects = [...new Set([...animated, ...want])].map((t) => [t, rectOf(t, s, g)]).filter(([, r]) => r);
    im.onload = () => { const x = cv.getContext("2d"); x.drawImage(im, 0, 0, 1920, 1080);
      for (const [, r] of rects) { const px = x.getImageData(Math.max(0, r.x * SW - 3), Math.max(0, r.y * SH - 3), 1, 1).data; x.fillStyle = `rgb(${px[0]},${px[1]},${px[2]})`; x.fillRect(r.x * SW, r.y * SH, r.w * SW, r.h * SH); } };
    for (const [t, r] of rects) {
      const el = h("div", { class: "crop" }); place(el, r);
      el.style.backgroundImage = `url("${png}")`; el.style.backgroundSize = `${100 / r.w}% ${100 / r.h}%`;
      el.style.backgroundPosition = `${r.w < 1 ? (r.x / (1 - r.w)) * 100 : 0}% ${r.h < 1 ? (r.y / (1 - r.h)) * 100 : 0}%`;
      layer.append(el); parts[t] = el;
    }
  } else layer.append(h("div", { class: "ed-new" }, s.title || ""));
  for (const a of s.animations || []) if (a.type !== "emphasis" && a.type !== "exit" && parts[a.target]) parts[a.target].style.opacity = "0";
  if (host) host.append(layer);
  return { layer, parts, s };
}

function keyframes(a) {
  const ty = a.type || "entrance", eff = a.effect || "fade", from = a.dir || "bottom";
  const off = { bottom: "translateY(110%)", top: "translateY(-110%)", left: "translateX(-110%)", right: "translateX(110%)" }[from];
  const wipe = { bottom: "inset(100% 0 0 0)", top: "inset(0 0 100% 0)", left: "inset(0 100% 0 0)", right: "inset(0 0 0 100%)" }[from];
  if (ty === "emphasis") return eff === "spin" ? [{ transform: "rotate(0)" }, { transform: "rotate(360deg)" }]
    : eff === "grow" ? [{ transform: "scale(1)" }, { transform: "scale(1.5)" }] : [{ transform: "scale(1)" }, { transform: "scale(1.1)" }, { transform: "scale(1)" }];
  const ins = { appear: [{ opacity: 0 }, { opacity: 1 }], fade: [{ opacity: 0 }, { opacity: 1 }], fly: [{ opacity: 1, transform: off }, { opacity: 1, transform: "none" }],
    wipe: [{ opacity: 1, clipPath: wipe }, { opacity: 1, clipPath: "inset(0 0 0 0)" }], zoom: [{ opacity: 0, transform: "scale(0)" }, { opacity: 1, transform: "scale(1)" }] }[eff];
  return ty === "exit" ? ins.slice().reverse() : ins;
}
/** Steps of a slide's animations: each click starts a step; with and after play inside it. */
function steps(anims) {
  const out = [];
  for (const a of anims || []) {
    const trig = a.trigger || "click";
    if (trig === "click" || !out.length) out.push({ auto: trig !== "click", items: [], end: 0, cur: 0 });
    const st = out[out.length - 1];
    const dur = Math.max(1, a.duration ?? (a.effect === "appear" ? 1 : 500)), delay = a.delay || 0;
    const at = trig === "after" ? st.end : st.cur;
    st.items.push({ a, at: at + delay, dur });
    st.cur = at; st.end = Math.max(st.end, at + delay + dur);
  }
  return out;
}
function playStep(st, parts) {
  const anims = [];
  for (const it of st.items) {
    const el = parts[it.a.target]; if (!el) continue;
    const ty = it.a.type || "entrance";
    const an = el.animate(keyframes(it.a), { duration: it.a.effect === "appear" ? 1 : it.dur, delay: it.at, easing: it.a.effect === "fly" ? "cubic-bezier(.2,.8,.2,1)" : "ease-out", fill: "both" });
    anims.push(an);
    if (ty === "entrance") el.style.opacity = "";
  }
  return Promise.all(anims.map((x) => x.finished.catch(() => null)));
}

async function previewAnims(from = 0) {
  if (!ED.stageEl) return;
  stopPreview();
  const { layer, parts, s } = playLayer(S.slide, ED.stageEl);
  ED.playing = layer;
  const all = steps(s.animations);
  for (const st of all) { if (ED.playing !== layer) return; await playStep(st, parts); await new Promise((ok) => setTimeout(ok, 120)); }
  setTimeout(() => { if (ED.playing === layer) stopPreview(); }, 500);
}
function stopPreview() { if (ED.playing) { ED.playing.remove(); ED.playing = null; } }

function transitionAnim(tr, oldEl, newEl, R) {
  const ms = tr.ms || (tr.kind === "morph" ? 1200 : 700), ease = "cubic-bezier(.4,0,.2,1)";
  const d = tr.dir || "left";
  const vec = { left: ["-100%", "0"], right: ["100%", "0"], up: ["0", "-100%"], down: ["0", "100%"] }[d] || ["-100%", "0"];
  const neg = (v) => (v === "0" ? "0" : v.startsWith("-") ? v.slice(1) : "-" + v);
  const o = { duration: ms, easing: ease, fill: "both" };
  if (tr.kind === "fade") return [newEl.animate([{ opacity: 0 }, { opacity: 1 }], o)];
  if (tr.kind === "push") return [oldEl.animate([{ transform: "translate(0,0)" }, { transform: `translate(${vec[0]},${vec[1]})` }], o),
    newEl.animate([{ transform: `translate(${neg(vec[0])},${neg(vec[1])})` }, { transform: "translate(0,0)" }], o)];
  if (tr.kind === "wipe") { const from = { left: "inset(0 0 0 100%)", right: "inset(0 100% 0 0)", up: "inset(100% 0 0 0)", down: "inset(0 0 100% 0)" }[d];
    return [newEl.animate([{ clipPath: from }, { clipPath: "inset(0 0 0 0)" }], o)]; }
  if (tr.kind === "morph") return [oldEl.animate([{ opacity: 1, filter: "blur(0)" }, { opacity: 0, filter: "blur(2px)" }], o), newEl.animate([{ opacity: 0 }, { opacity: 1 }], o)];
  return [];
}
function morphWant(k) { const s = ED.spec.slides[k]; if (!s || isFree(s)) return []; return ["title", ...(s.blocks || []).map((b, j) => (b.morph ? `blocks[${j}]` : null)).filter(Boolean)]; }
/** Morph: parts with the same name on both slides (title, a morph id, a box id) fly from old place to new. */
function morphPairs(a, b, oldL, newL, R) {
  const names = (k, s, parts) => {
    const g = geoOf(k), out = {};
    if (isFree(s)) (s.boxes || []).forEach((bx, i) => { out[bx.id || (bx.role === "title" ? "title" : `#${i}`)] = { r: bx, el: parts[`boxes[${i}]`] }; });
    else { if (g && g.head) out.title = { r: rectOf("title", s, g), el: parts.title };
      (s.blocks || []).forEach((bl, j) => { if (bl.morph) out["m:" + bl.morph] = { r: rectOf(`blocks[${j}]`, s, g), el: parts[`blocks[${j}]`] }; }); }
    return out;
  };
  const A = names(a, ED.spec.slides[a], oldL.parts), B = names(b, ED.spec.slides[b], newL.parts);
  const anims = [];
  for (const k of Object.keys(B)) {
    if (!A[k] || !B[k].el || !A[k].r || !B[k].r) continue;
    const ra = A[k].r, rb = B[k].r;
    const dx = (ra.x - rb.x) * R.width, dy = (ra.y - rb.y) * R.height, sx = ra.w / rb.w, sy = ra.h / rb.h;
    B[k].el.style.opacity = "1"; B[k].el.style.transformOrigin = "0 0";
    anims.push(B[k].el.animate([{ transform: `translate(${dx}px,${dy}px) scale(${sx},${sy})` }, { transform: "none" }], { duration: 1200, easing: "cubic-bezier(.4,0,.2,1)", fill: "both" }));
    if (A[k].el) A[k].el.style.opacity = "0";
  }
  return anims;
}

async function previewTransition() {
  if (!ED.stageEl || S.slide === 0) { if (S.slide === 0) toast("The first slide has no transition"); return; }
  stopPreview();
  const R = ED.stageEl.getBoundingClientRect();
  const box = h("div", { class: "play clip" }); ED.stageEl.append(box); ED.playing = box;
  const tr = trOf(edSlide());
  const oldL = playLayer(S.slide - 1, box, morphWant(S.slide - 1)), newL = playLayer(S.slide, box, morphWant(S.slide));
  for (const el of Object.values(oldL.parts)) el.style.opacity = "";
  for (const a of edSlide().animations || []) if (newL.parts[a.target] && a.type !== "exit" && a.type !== "emphasis") newL.parts[a.target].style.opacity = "0";
  const an = transitionAnim(tr, oldL.layer, newL.layer, R);
  if (tr.kind === "morph") an.push(...morphPairs(S.slide - 1, S.slide, oldL, newL, R));
  await Promise.all(an.map((x) => x.finished.catch(() => null)));
  setTimeout(() => { if (ED.playing === box) stopPreview(); }, 300);
}

/* ---------------------------------------------------------------- slide show and presenter view */

function slideShow(from = 0, presenter = false) {
  flushSoon();
  let k = from, step = 0, busy = false, cur = null;
  const root = h("div", { class: "show", tabindex: "0" });
  const stage = h("div", { class: "show-stage", "data-raw": true });
  root.append(stage, h("div", { class: "show-hint" }, "Click, Space or Right: next. Left: back. P: presenter view. Esc: end."));
  document.body.append(root);
  root.requestFullscreen && root.requestFullscreen().catch(() => {});
  root.focus();
  let pv = null;
  const say = window.dsZh || ((x) => x);        // this window has its own document: zh.js does not see it
  const paintPresenter = () => {
    if (!pv || pv.closed) return;
    const s = ED.spec.slides[k], nx = ED.spec.slides[k + 1];
    const d = pv.document;
    d.title = say("Presenter view");
    d.body.innerHTML = "";
    d.body.style.cssText = "margin:0;font-family:Inter,Segoe UI,sans-serif;background:#1f1c18;color:#f6f4ef;display:grid;grid-template-columns:2fr 1fr;gap:16px;padding:16px;height:100vh;box-sizing:border-box";
    const im = (src) => (src ? `<img src="${location.origin}${encodeURI(src)}" style="width:100%;border-radius:6px;background:#fff">` : `<div style="aspect-ratio:16/9;background:#333;border-radius:6px"></div>`);
    d.body.innerHTML = `<div>${im(pngOf(k))}<div style="margin-top:12px;font-size:20px;line-height:1.5;white-space:pre-wrap">${(s.notes || say("No notes on this slide.")).replace(/</g, "&lt;")}</div></div>`
      + `<div><div style="font-size:13px;opacity:.7">${say("Next")}</div>${nx ? im(pngOf(k + 1)) : `<div>${say("End of the deck")}</div>`}<div id="clk" style="font-size:44px;margin-top:16px;font-variant-numeric:tabular-nums"></div>`
      + `<div style="opacity:.7">${say(`Slide ${k + 1} of ${ED.spec.slides.length}${(steps(s.animations).length - step) > 0 ? `, ${steps(s.animations).length - step} click(s) left` : ""}`)}</div></div>`;
  };
  const t0 = Date.now();
  const clock = setInterval(() => { if (pv && !pv.closed) { const s = Math.floor((Date.now() - t0) / 1000); const c = pv.document.getElementById("clk"); if (c) c.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; } }, 500);
  const show = async (n, withTr) => {
    busy = true;
    const prev = cur;
    cur = playLayer(n, stage, morphWant(n)); step = 0;
    const R = stage.getBoundingClientRect();
    if (prev && withTr) {
      const tr = trOf(ED.spec.slides[n]);
      for (const el of Object.values(prev.parts)) el.style.opacity = "";
      const an = transitionAnim(tr.kind === "none" ? { kind: "none" } : tr, prev.layer, cur.layer, R);
      if (tr.kind === "morph") an.push(...morphPairs(k, n, prev, cur, R));
      await Promise.all(an.map((x) => x.finished.catch(() => null)));
    }
    if (prev) prev.layer.remove();
    k = n; busy = false;
    const st = steps(cur.s.animations);
    if (st[0] && st[0].auto) { step = 1; await playStep(st[0], cur.parts); }
    paintPresenter();
  };
  const next = async () => {
    if (busy) return;
    const st = steps(cur.s.animations);
    if (step < st.length) { busy = true; await playStep(st[step++], cur.parts); busy = false; paintPresenter(); return; }
    if (k + 1 < ED.spec.slides.length) show(k + 1, true); else end();
  };
  const prevSlide = () => { if (!busy && k > 0) show(k - 1, false); };
  const end = () => { clearInterval(clock); document.removeEventListener("keydown", key, true); if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); root.remove(); if (pv && !pv.closed) pv.close(); };
  const key = (e) => {
    e.stopPropagation();
    if (["ArrowRight", "ArrowDown", " ", "PageDown", "Enter"].includes(e.key)) { e.preventDefault(); next(); }
    else if (["ArrowLeft", "ArrowUp", "PageUp", "Backspace"].includes(e.key)) { e.preventDefault(); prevSlide(); }
    else if (e.key === "Escape") end();
    else if (e.key.toLowerCase() === "p") openPv();
  };
  const openPv = () => { pv = window.open("", "ds-presenter", "width=1100,height=700"); paintPresenter(); };
  document.addEventListener("keydown", key, true);
  root.addEventListener("click", next);
  document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement && document.body.contains(root)) {} }, { once: true });
  show(from, false);
  if (presenter) openPv();
}
function flushSoon() { if (ED.pending.length) flush(); }

/* ---------------------------------------------------------------- ribbon tabs */

function edRibbonTabs(d, B, G) {
  const s = edSlide() || {};
  const free = isFree(s), has = selBoxes().length > 0, any = ED.sel.length > 0;
  const tr = trOf(s);
  const sel1 = selBoxes().length === 1 ? s.boxes[selBoxes()[0]] : null;
  const fontSel = h("select", { class: "rsel", title: "Font", disabled: !has, onchange: (e) => setProp("Font", "font", e.target.value) },
    FONTS.map(([v, l]) => h("option", { value: v, selected: sel1 && (sel1.font || "") === v }, l)));
  const sizeIn = h("input", { class: "rsel rnum", type: "number", min: 8, max: 400, title: "Size (px on a 1920 wide slide)", disabled: !has, value: sel1 && sel1.size ? Math.round(sel1.size) : "",
    onchange: (e) => setProp("Size", "size", Math.max(8, Math.min(400, +e.target.value || 24))) });
  const col = h("input", { type: "color", class: "rcol", title: "Text colour", disabled: !has, value: sel1 && /^#[0-9a-f]{6}$/i.test(sel1.color || "") ? sel1.color : "#222222", onchange: (e) => setProp("Colour", "color", e.target.value.toUpperCase()) });
  const tog = (k, label) => B(label, null, () => setProp(label, k, !(sel1 || {})[k] || undefined), { on: !!(sel1 && sel1[k]), disabled: !has, title: label });
  const durIn = h("input", { class: "rsel rnum", type: "number", min: 100, max: 10000, step: 100, value: tr.ms || 700, title: "Duration (ms)", disabled: tr.kind === "none",
    onchange: (e) => setTransition(tr.kind, { ms: Math.max(100, Math.min(10000, +e.target.value || 700)) }) });
  const dirSel = h("select", { class: "rsel", title: "Direction", disabled: !["push", "wipe"].includes(tr.kind), onchange: (e) => setTransition(tr.kind, { dir: e.target.value }) },
    [["left", "To the left"], ["right", "To the right"], ["up", "Up"], ["down", "Down"]].map(([v, l]) => h("option", { value: v, selected: (tr.dir || "left") === v }, l)));
  return {
    home: [G("Edit", B("Undo", "undo", undo, { disabled: !ED.undo.length, title: `Undo ${(ED.undo[ED.undo.length - 1] || {}).label || ""} (Ctrl+Z)` }), B("Redo", "redo", redo, { disabled: !ED.redo.length, title: "Redo (Ctrl+Y)" })),
      G("Clipboard", B("Copy", "copy", () => copySel(false), { disabled: !any }), B("Paste", "paste", paste), B("Duplicate", "dup", duplicate, { disabled: !has, title: "Duplicate (Ctrl+D)" })),
      G("Slides", B("New slide", "plus", newSlide), B("Free layout", "free", toFree, { disabled: free, on: free, title: free ? "This slide is a free layout" : "Turn this slide into boxes you can move by hand" })),
      G("Font", h("div", { class: "rstack2" }, h("div", { class: "rstack" }, fontSel, sizeIn, col), h("div", { class: "rstack" }, tog("bold", "B"), tog("italic", "I"), tog("underline", "U"), tog("bullets", "List")))),
      G("Paragraph", ...[["left", "aleft"], ["center", "acenter"], ["right", "aright"]].map(([v, i]) => B("", i, () => setProp("Align text", "align", v), { on: sel1 && (sel1.align || "left") === v, disabled: !has, title: `Align text ${v}` }))),
      G("Arrange", B("Front", "front", () => zorder("front"), { disabled: !has }), B("Back", "back", () => zorder("back"), { disabled: !has }), B("Group", "group", () => groupSel(!(sel1 && sel1.group)), { disabled: !has, title: "Group (Ctrl+G), ungroup (Ctrl+Shift+G)" })),
      G("Slide", B("Edit text", "pen", () => openEditor()), B("Ask AI", "wand", () => { wbShow("format"); setTimeout(() => { const t = $(".ai-box textarea"); if (t) t.focus(); }, 60); }, { disabled: !S.info.model.available, title: S.info.model.available ? "Change it in words (one undo step)" : "Needs a model key" }))],
    insert: [G("Text", B("Text box", "text", () => addBox("text"), { disabled: !free })),
      G("Shapes", B("Rectangle", "rect", () => addBox("shape", { shape: "rect" }), { disabled: !free }), B("Rounded", "round", () => addBox("shape", { shape: "round" }), { disabled: !free }), B("Ellipse", "ellipse", () => addBox("shape", { shape: "ellipse" }), { disabled: !free })),
      G("Media", B("Picture", "image", addPicture, { disabled: !free }), B("Table", "table", () => addBox("table"), { disabled: !free }), B("Chart", "chart", () => addBox("chart"), { disabled: !free })),
      G("Slides", B("New slide", "plus", newSlide), B("Free layout", "free", toFree, { disabled: free })), G("Templates", B("From KB", "layout", () => { wbShow("templates"); loadKb(true); }))],
    transitions: [G("Preview", B("Preview", "play", previewTransition, { disabled: S.slide === 0 })),
      G("Transition to this slide", ...TRANS.map(([v, l]) => B(l, null, () => setTransition(v), { on: tr.kind === v, title: v === "morph" ? "Parts with the same name move between slides (titles, boxes, blocks with a morph id)" : l }))),
      G("Options", h("div", { class: "rstack2" }, dirSel, h("label", { class: "rlab" }, durIn, "ms"))),
      G("Timing", B("Apply to all", "check", () => { const t = clone(s.transition); editDeck("Transition on every slide", (sp) => { sp.slides.forEach((x) => { if (t === undefined) delete x.transition; else x.transition = clone(t); }); }); toast("Every slide uses this transition"); }))],
    animations: [G("Preview", B("Preview", "play", () => previewAnims(0), { disabled: !(s.animations || []).length })),
      G("Entrance", ...["appear", "fade", "fly", "wipe", "zoom"].map((e) => B(EFFECT_LABEL[e], null, () => addAnim("entrance", e), { disabled: !any }))),
      G("Emphasis", ...["pulse", "grow", "spin"].map((e) => B(EFFECT_LABEL[e], null, () => addAnim("emphasis", e), { disabled: !any }))),
      G("Exit", ...["fade", "fly", "zoom"].map((e) => B(EXIT_LABEL[e], null, () => addAnim("exit", e), { disabled: !any }))),
      G("Pane", B("Animation pane", "motion", () => wbToggle("motion", false), { on: WB.open.includes("motion") }))],
    slideshow: [G("Start", B("From beginning", "play", () => slideShow(0)), B("From this slide", "screen", () => slideShow(S.slide))),
      G("Presenter", B("Presenter view", "notes", () => slideShow(S.slide, true), { title: "The show plus a window with notes, the next slide and a clock" }))],
  };
}
function edViewGroups(B, G) {
  return [G("Zoom", B("Out", "zoomout", () => setZoom(ED.zoom / 1.25)), h("button", { class: "rb zoom-l", title: "Fit", onclick: () => setZoom(1) }, `${Math.round(ED.zoom * 100)}%`), B("In", "zoomin", () => setZoom(ED.zoom * 1.25))),
    G("Guides", B("Snap", "grid", () => { ED.grid = !ED.grid; paintDeck($(".deck")); }, { on: ED.grid, title: "Snap to the slide and other boxes, with guide lines (hold Alt to move freely)" }),
      B("Rulers", "layout", () => { document.body.classList.toggle("ed-rulers"); }, { on: document.body.classList.contains("ed-rulers") })),
    G("Saving", B(ED.autosave ? "Autosave on" : "Autosave off", "check", () => { ED.autosave = !ED.autosave; try { localStorage.setItem("ds-autosave", ED.autosave ? "1" : "0"); } catch (e) {} if (ED.autosave) scheduleSave(200); paintDeck($(".deck")); }, { on: ED.autosave }),
      B("Save now", "down", flush, { disabled: !ED.pending.length || ED.saving, title: "Save (Ctrl+S): checks and renders a new version" }))];
}

function paintStatus() {
  const el = $(".ed-status"); if (!el) return;
  const txt = ED.saving ? "Saving..." : ED.error ? "Not saved" : ED.pending.length ? `${ED.pending.length} unsaved change(s)` : ED.savedAt ? "Saved" : "";
  el.textContent = txt; el.className = "ed-status" + (ED.error ? " bad" : ED.saving ? " busy" : ED.pending.length ? " dirty" : "");
  el.title = ED.error || "";
}

/* ---------------------------------------------------------------- right panes: Format, Motion, Notes, Code */

function fieldNum(label, v, set, opt = {}) {
  const i = h("input", { class: "field sm", type: "number", step: opt.step || 1, min: opt.min, max: opt.max, value: v ?? "" });
  i.onchange = () => set(i.value === "" ? undefined : +i.value);
  return h("label", { class: "fl" }, h("span", {}, label), i);
}
function fieldCol(label, v, set, none = true) {
  const c = h("input", { type: "color", value: /^#[0-9a-f]{6}$/i.test(v || "") ? v : "#ffffff" });
  c.onchange = () => set(c.value.toUpperCase());
  return h("label", { class: "fl" }, h("span", {}, label), c, none ? h("button", { class: "btn xs ghost", onclick: () => set(undefined) }, v ? "None" : "none") : null);
}

function formatPane() {
  const s = edSlide(); if (!s) return h("div", { class: "sec small muted" }, "Loading");
  const ids = selBoxes();
  const out = [aiBox()];
  if (!ED.sel.length) {
    out.push(h("div", { class: "sec" }, h("h3", {}, `Slide ${S.slide + 1}`, h("span", { class: "badge" }, isFree(s) ? "free layout" : s.layout || "auto")),
      h("div", { class: "small muted" }, isFree(s) ? "Click a box to format it; drag on empty space to select several. Insert adds text, shapes, pictures, tables and charts."
        : "Click the title, key message or a block to select it. Free layout (Home) turns the slide into boxes you can move."),
      !isFree(s) ? h("button", { class: "btn", style: "width:100%;margin-top:10px", onclick: toFree }, ic("free"), "Make free layout") : null));
    return h("div", {}, out);
  }
  if (!ids.length) {   // laid-out slide parts
    const t = ED.sel[0];
    const blk = /^blocks\[(\d+)\]$/.exec(t);
    out.push(h("div", { class: "sec" }, h("h3", {}, t === "title" ? "Title" : t === "message" ? "Key message" : `Block ${blk ? +blk[1] + 1 : ""}`),
      t === "title" || t === "message" ? (() => { const k = t === "title" ? "title" : "message"; const ta = h("textarea", { class: "field", rows: 3 }); ta.value = s[k] || "";
        ta.oninput = () => editSlide(k === "title" ? "Title" : "Key message", (sl) => { sl[k] = ta.value; }, { group: `t:${S.slide}:${k}`, quiet: true });
        return ta; })()
        : h("div", {}, h("div", { class: "small muted", style: "margin-bottom:8px" }, `${(s.blocks[+blk[1]] || {}).type}: its words and data are edited in the Code panel or by AI; copy it (Ctrl+C) onto a free slide to place it by hand.`),
          chartData(s.blocks[+blk[1]], (fn) => editSlide("Chart data", (sl) => fn(sl.blocks[+blk[1]])))),
      h("div", { class: "hint" }, t === "title" || t === "message" ? "{{name.field}} keeps a figure tied to your rows; a figure you type is checked against them. Motion for this part: Animations tab." : "Motion for this part: Animations tab.")));
    return h("div", {}, out);
  }
  const b = s.boxes[ids[0]];
  const one = ids.length === 1;
  const set = (label, k, opts) => (v) => setProp(label, k, v, opts);
  const px = (k, f) => Math.round((b[k] || 0) * f);
  out.push(h("div", { class: "sec" }, h("h3", {}, one ? `Box ${ids[0] + 1}` : `${ids.length} boxes`, b.group ? h("span", { class: "badge" }, "grouped") : null),
    one ? h("div", { class: "fgrid" },
      fieldNum("X", px("x", SW), (v) => setProp("Position", "x", r4((v || 0) / SW))), fieldNum("Y", px("y", SH), (v) => setProp("Position", "y", r4((v || 0) / SH))),
      fieldNum("W", px("w", SW), (v) => setProp("Size", "w", r4(Math.max(4, v || 4) / SW))), fieldNum("H", px("h", SH), (v) => setProp("Size", "h", r4(Math.max(4, v || 4) / SH)))) : null,
    h("div", { class: "prow" }, ...[["left", "aleft"], ["center", "acenter"], ["right", "aright"], ["top", "atop"], ["middle", "amiddle"], ["bottom", "abottom"]].map(([v, i]) =>
      h("button", { class: "btn xs icon", title: `Align ${v}${one ? " on the slide" : ""}`, html: ICON[i], onclick: () => alignSel(v) })),
      h("button", { class: "btn xs icon", title: "Distribute across", html: ICON.dish, onclick: () => distribute("h") }), h("button", { class: "btn xs icon", title: "Distribute down", html: ICON.disv, onclick: () => distribute("v") })),
    h("div", { class: "prow" }, h("button", { class: "btn xs", onclick: () => zorder("front") }, "To front"), h("button", { class: "btn xs", onclick: () => zorder("forward") }, "Forward"),
      h("button", { class: "btn xs", onclick: () => zorder("backward") }, "Backward"), h("button", { class: "btn xs", onclick: () => zorder("back") }, "To back"))));
  if ("text" in b) {
    const ta = h("textarea", { class: "field", rows: 3 }); ta.value = b.text || "";
    ta.oninput = () => editSlide("Typing", (sl) => ids.forEach((i) => { sl.boxes[i].text = ta.value; }), { group: `x:${S.slide}:${ids.join()}`, soft: true });
    out.push(h("div", { class: "sec" }, h("h3", {}, "Text"), one ? ta : null,
      h("div", { class: "fgrid" }, h("label", { class: "fl" }, h("span", {}, "Font"), h("select", { class: "field sm", onchange: (e) => setProp("Font", "font", e.target.value) }, FONTS.map(([v, l]) => h("option", { value: v, selected: (b.font || "") === v }, l)))),
        fieldNum("Size", b.size ? Math.round(b.size) : "", set("Size", "size"), { min: 8, max: 400 }), fieldCol("Colour", b.color, set("Colour", "color"), false),
        fieldNum("Spacing", b.line ?? 1.2, set("Line spacing", "line"), { step: 0.1, min: 0.8, max: 3 })),
      h("div", { class: "seg", style: "display:flex;margin-top:8px" }, [["bold", "Bold"], ["italic", "Italic"], ["underline", "Underline"], ["bullets", "Bullets"]].map(([k, l]) =>
        h("button", { style: "flex:1", class: b[k] ? "on" : "", onclick: () => setProp(l, k, !b[k] || undefined) }, l))),
      h("div", { class: "seg", style: "display:flex;margin-top:6px" }, [["left", "Left"], ["center", "Centre"], ["right", "Right"]].map(([v, l]) => h("button", { style: "flex:1", class: (b.align || "left") === v ? "on" : "", onclick: () => setProp("Align text", "align", v) }, l)),
        [["top", "Top"], ["middle", "Mid"], ["bottom", "Bottom"]].map(([v, l]) => h("button", { style: "flex:1", class: (b.valign || "middle") === v ? "on" : "", onclick: () => setProp("Vertical align", "valign", v === "middle" ? undefined : v) }, l)))));
  }
  if (!b.block && !b.chart && !b.image || b.shape || "text" in b) {
    out.push(h("div", { class: "sec" }, h("h3", {}, "Fill and line"),
      h("div", { class: "fgrid" }, fieldCol("Fill", b.fill, set("Fill", "fill")), fieldNum("See-through", b.opacity !== undefined ? Math.round((1 - b.opacity) * 100) : 0, (v) => setProp("Transparency", "opacity", v ? r4(1 - Math.min(100, v) / 100) : undefined), { min: 0, max: 100 }),
        fieldCol("Line", b.line_color, set("Line", "line_color")), fieldNum("Width", b.line_w ?? (b.line_color ? 2 : ""), set("Line width", "line_w"), { min: 0, max: 40 })),
      h("div", { class: "seg", style: "display:flex;margin-top:8px" }, [["", "Box"], ["rect", "Rectangle"], ["round", "Rounded"], ["ellipse", "Ellipse"]].map(([v, l]) =>
        h("button", { style: "flex:1", class: (b.shape || "") === v ? "on" : "", onclick: () => setProp("Shape", "shape", v || undefined) }, l)))));
  }
  out.push(h("div", { class: "sec" }, h("h3", {}, "Effects"),
    h("div", { class: "fgrid" }, fieldNum("Corner", b.radius ?? "", set("Corner", "radius"), { min: 0, max: 540 }),
      h("label", { class: "fl" }, h("span", {}, "Shadow"), h("input", { type: "checkbox", checked: !!b.shadow, onchange: (e) => setProp("Shadow", "shadow", e.target.checked || undefined) }))),
    h("div", { class: "prow", style: "margin-top:8px" }, h("button", { class: "btn xs", onclick: duplicate }, ic("dup"), "Duplicate"), h("button", { class: "btn xs", onclick: () => copySel(false) }, "Copy"),
      h("button", { class: "btn xs", onclick: delSel }, ic("trash"), "Delete"))));
  if (one && (b.block || b.chart)) out.push(h("div", { class: "sec" }, h("h3", {}, `${(b.block || {}).type || "chart"} data`),
    chartData(b.block || { type: "chart", ...b.chart }, (fn) => editSlide("Chart data", (sl) => fn(sl.boxes[ids[0]].block || sl.boxes[ids[0]].chart)))));
  return h("div", {}, out);
}

/** Chart and table data: bound to an uploaded table (columns picked here) or typed values (checked by the figure guard). */
function chartData(blk, change) {
  if (!blk || !["chart", "table"].includes(blk.type)) return null;
  const sets = (S.p.datasets || []).filter((d) => d.role !== "raw");
  if (blk.data || (!blk.categories && !blk.rows && sets.length)) {
    const ds = sets.find((d) => d.name === blk.data) || sets[0];
    const cols = ds ? (ds.columns || []).map((c) => c.key || c.name || c) : [];
    return h("div", { class: "cdata" },
      h("div", { class: "small muted" }, "Values come from your rows; the engine binds them at render."),
      h("label", { class: "fl" }, h("span", {}, "Table"), h("select", { class: "field sm", onchange: (e) => change((x) => { x.data = e.target.value; delete x.x; delete x.y; }) },
        sets.map((d) => h("option", { value: d.name, selected: d.name === blk.data }, d.label || d.name)))),
      blk.type === "chart" ? [h("label", { class: "fl" }, h("span", {}, "Kind"), h("select", { class: "field sm", onchange: (e) => change((x) => { x.chart = e.target.value; }) },
        ["column", "bar", "line", "area", "pie", "donut", "stacked"].map((k) => h("option", { value: k, selected: blk.chart === k }, k)))),
        h("label", { class: "fl" }, h("span", {}, "Across"), h("select", { class: "field sm", onchange: (e) => change((x) => { x.x = e.target.value || undefined; if (!x.x) delete x.x; }) },
          [h("option", { value: "" }, "auto"), ...cols.map((c) => h("option", { value: c, selected: blk.x === c }, c))])),
        h("label", { class: "fl" }, h("span", {}, "Values"), h("select", { class: "field sm", onchange: (e) => change((x) => { if (e.target.value) x.y = [e.target.value]; else delete x.y; }) },
          [h("option", { value: "" }, "auto"), ...cols.map((c) => h("option", { value: c, selected: (blk.y || [])[0] === c }, c))]))] : null);
  }
  if (blk.type === "table") return h("div", { class: "small muted" }, "Typed table: edit its rows in the Code panel.");
  const cats = blk.categories || [], ser = blk.series || [];
  const grid = h("table", { class: "cgrid" },
    h("tr", {}, h("th", {}, ""), ser.map((sv, si) => h("th", {}, (() => { const i = h("input", { value: sv.name || "" }); i.onchange = () => change((x) => { x.series[si].name = i.value; }); return i; })()))),
    cats.map((c, ci) => h("tr", {}, h("td", {}, (() => { const i = h("input", { value: c }); i.onchange = () => change((x) => { x.categories[ci] = i.value; }); return i; })()),
      ser.map((sv, si) => h("td", {}, (() => { const i = h("input", { type: "number", value: (sv.values || [])[ci] ?? "" }); i.onchange = () => change((x) => { x.series[si].values[ci] = i.value === "" ? null : +i.value; }); return i; })())))));
  return h("div", { class: "cdata" }, grid,
    h("div", { class: "prow" }, h("button", { class: "btn xs", onclick: () => change((x) => { x.categories.push(`Item ${x.categories.length + 1}`); x.series.forEach((sv) => sv.values.push(0)); }) }, "+ Row"),
      h("button", { class: "btn xs", onclick: () => change((x) => { x.series.push({ name: `Series ${x.series.length + 1}`, values: x.categories.map(() => 0) }); }) }, "+ Series"),
      h("button", { class: "btn xs", disabled: cats.length < 2, onclick: () => change((x) => { x.categories.pop(); x.series.forEach((sv) => sv.values.pop()); }) }, "- Row")),
    h("div", { class: "hint" }, "Typed figures are checked against your data: a figure your rows do not hold fails the check and the deck stays a draft."));
}

function aiBox() {
  const m = S.info.model.available;
  const ta = h("textarea", { class: "field", rows: 2, placeholder: m ? "e.g. Make the title shorter. Fade the chart in after the title. Put the three cards in a row." : "Needs a model key (ASCEND_API_KEY or OPENVAULT_KEY)", disabled: !m });
  const go = h("button", { class: "btn accent sm", disabled: !m }, ic("wand"), "Apply");
  const say = h("div", { class: "small muted ai-say" });
  const run = async () => {
    const text = ta.value.trim(); if (!text) return;
    go.disabled = true; say.textContent = "Saving your edits first..."; say.className = "small muted ai-say busy";
    try {
      while (ED.saving) await new Promise((ok) => setTimeout(ok, 300));
      if (ED.pending.length) await flush();
      if (ED.pending.length) throw new Error("save your edits first");
      say.textContent = "AI is writing the change...";
      const r = await api(`/api/decks/${ED.did}/chat`, { body: { instruction: text, slide: S.slide } });
      if (!r.ops.length) { say.textContent = r.errors && r.errors.length ? `No change: ${r.errors[0]}` : (r.say || "No change."); say.className = "small bad ai-say"; return; }
      applyOps(`AI: ${text.slice(0, 50)}`, r.ops);
      ta.value = ""; say.textContent = `${r.say || "Done."} (${r.ops.length} edit${r.ops.length > 1 ? "s" : ""}; Ctrl+Z undoes it)`; say.className = "small ai-say good";
    } catch (e) { say.textContent = e.message; say.className = "small bad ai-say"; }
    finally { go.disabled = !m; }
  };
  go.onclick = run;
  ta.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); } });
  return h("div", { class: "sec ai-box" }, h("h3", {}, ic("wand"), "Ask AI"), ta, h("div", { class: "prow", style: "margin-top:6px" }, say, h("span", { style: "flex:1" }), go));
}

function motionPane() {
  const s = edSlide(); if (!s) return null;
  const anims = s.animations || [];
  const g = geoOf(S.slide);
  const label = (t) => ((targetsOf(s, g).find((x) => x.t === t) || {}).label || t);
  const upd = (k, fn, lbl = "Animation") => editSlide(lbl, (sl) => { fn(sl.animations[k]); });
  const rows = anims.map((a, k) => {
    const ty = a.type || "entrance";
    return h("div", { class: "arow" + (ED.sel.includes(a.target) ? " on" : ""), onclick: (e) => { if (e.target.closest("select,input,button")) return; select([a.target]); } },
      h("div", { class: "arow-h" }, h("b", { class: "anum " + ty }, String(k + 1)), h("span", { class: "atgt" }, label(a.target)),
        h("button", { class: "btn xs ghost icon", title: "Earlier", disabled: k === 0, html: ICON.left, style: "transform:rotate(90deg)", onclick: () => editSlide("Reorder animation", (sl) => { const x = sl.animations.splice(k, 1)[0]; sl.animations.splice(k - 1, 0, x); }) }),
        h("button", { class: "btn xs ghost icon", title: "Later", disabled: k === anims.length - 1, html: ICON.right, style: "transform:rotate(90deg)", onclick: () => editSlide("Reorder animation", (sl) => { const x = sl.animations.splice(k, 1)[0]; sl.animations.splice(k + 1, 0, x); }) }),
        h("button", { class: "btn xs ghost icon", title: "Remove", html: ICON.x, onclick: () => editSlide("Remove animation", (sl) => { sl.animations.splice(k, 1); if (!sl.animations.length) delete sl.animations; }) })),
      h("div", { class: "arow-b" },
        h("select", { class: "field sm", onchange: (e) => { const [t2, e2] = e.target.value.split(":"); upd(k, (x) => { x.type = t2; x.effect = e2; }); } },
          Object.entries({ entrance: ["appear", "fade", "fly", "wipe", "zoom"], emphasis: ["pulse", "grow", "spin"], exit: ["appear", "fade", "fly", "wipe", "zoom"] }).map(([t2, es]) =>
            h("optgroup", { label: t2 }, es.map((e2) => h("option", { value: `${t2}:${e2}`, selected: ty === t2 && a.effect === e2 }, t2 === "exit" ? EXIT_LABEL[e2] : EFFECT_LABEL[e2]))))),
        h("select", { class: "field sm", onchange: (e) => upd(k, (x) => { x.trigger = e.target.value; }) }, [["click", "On click"], ["with", "With previous"], ["after", "After previous"]].map(([v, l]) => h("option", { value: v, selected: (a.trigger || "click") === v }, l))),
        ["fly", "wipe"].includes(a.effect) ? h("select", { class: "field sm", onchange: (e) => upd(k, (x) => { x.dir = e.target.value; }) }, ["bottom", "top", "left", "right"].map((v) => h("option", { value: v, selected: (a.dir || "bottom") === v }, `from ${v}`))) : null,
        h("label", { class: "fl in" }, "dur", (() => { const i = h("input", { class: "field sm", type: "number", min: 50, max: 20000, step: 50, value: a.duration ?? 500 }); i.onchange = () => upd(k, (x) => { x.duration = Math.max(50, Math.min(20000, +i.value || 500)); }); return i; })(), "ms"),
        h("label", { class: "fl in" }, "delay", (() => { const i = h("input", { class: "field sm", type: "number", min: 0, max: 60000, step: 50, value: a.delay || 0 }); i.onchange = () => upd(k, (x) => { if (+i.value) x.delay = Math.min(60000, +i.value); else delete x.delay; }); return i; })(), "ms")));
  });
  const tr = trOf(s);
  return h("div", {},
    h("div", { class: "sec" }, h("h3", {}, "Animations", h("button", { class: "btn sm", style: "margin-left:auto", disabled: !anims.length, onclick: () => previewAnims(0) }, ic("play"), "Play")),
      anims.length ? h("div", { class: "alist" }, rows) : h("div", { class: "small muted" }, "Select something on the slide, then pick an effect on the Animations tab."),
      h("div", { class: "hint" }, "In PowerPoint these are native animations: each click plays the next step; With and After play inside it.")),
    h("div", { class: "sec" }, h("h3", {}, "Transition to this slide", h("button", { class: "btn sm", style: "margin-left:auto", disabled: S.slide === 0, onclick: previewTransition }, ic("play"), "Play")),
      h("div", { class: "seg", style: "display:flex" }, TRANS.map(([v, l]) => h("button", { style: "flex:1", class: tr.kind === v ? "on" : "", onclick: () => setTransition(v) }, l)))));
}

function notesPane() {
  const s = edSlide(); if (!s) return null;
  const ta = h("textarea", { class: "field notes-ta", rows: 12, placeholder: "What you will say on this slide. Shown in presenter view and written into the PowerPoint notes." });
  ta.value = s.notes || "";
  ta.oninput = () => editSlide("Notes", (sl) => { if (ta.value) sl.notes = ta.value; else delete sl.notes; }, { group: `n:${S.slide}`, quiet: true });
  ta.addEventListener("keydown", (e) => e.stopPropagation());
  return h("div", { class: "sec" }, h("h3", {}, `Speaker notes, slide ${S.slide + 1}`), ta);
}

/** Code: the slide's JSON. Pictures show as a short placeholder and are put back on apply. */
function codePane() {
  const s = edSlide(); if (!s) return null;
  const pics = [];
  const shown = JSON.stringify(s, (k, v) => (typeof v === "string" && v.startsWith("data:") && v.length > 120 ? (pics.push(v), `data:(picture ${pics.length})`) : v), 2);
  const ta = h("textarea", { class: "field code-ta", spellcheck: false, rows: 24 }); ta.value = shown;
  const msg = h("div", { class: "code-msg small" });
  const btn = h("button", { class: "btn primary sm", disabled: true }, "Apply");
  let timer = 0, ops = null;
  const parse = () => {
    let v;
    try { v = JSON.parse(ta.value); } catch (e) {
      const m = /position (\d+)/.exec(e.message); const at = m ? ta.value.slice(0, +m[1]).split("\n").length : null;
      msg.textContent = `JSON: ${e.message}${at ? ` (line ${at})` : ""}`; msg.className = "code-msg small bad"; btn.disabled = true; return null; }
    const back = JSON.parse(JSON.stringify(v), (k, x) => { const m = typeof x === "string" && /^data:\(picture (\d+)\)$/.exec(x); return m ? pics[+m[1] - 1] : x; });
    return back;
  };
  const check = async () => {
    const v = parse(); if (!v) return;
    const d = diff(`/slides/${S.slide}`, s, v);
    if (!d.length) { msg.textContent = "No change."; msg.className = "code-msg small muted"; btn.disabled = true; return; }
    msg.textContent = "Checking..."; msg.className = "code-msg small muted";
    try {
      const r = await api(`/api/decks/${ED.did}/check`, { body: { ops: [...ED.pending, ...d] } });
      if (r.ok) { ops = d; msg.textContent = `Valid: ${d.length} change(s).`; msg.className = "code-msg small good"; btn.disabled = false; }
      else { msg.replaceChildren(...r.errors.slice(0, 8).map((x) => h("div", {}, x))); msg.className = "code-msg small bad"; btn.disabled = true; }
    } catch (e) { msg.textContent = e.message; msg.className = "code-msg small bad"; }
  };
  ta.addEventListener("input", () => { btn.disabled = true; clearTimeout(timer); timer = setTimeout(check, 500); });
  ta.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Tab") { e.preventDefault(); ta.setRangeText("  ", ta.selectionStart, ta.selectionEnd, "end"); }
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); if (!btn.disabled) btn.click(); } });
  btn.onclick = () => { if (!ops) return; const old = ED.spec.slides[S.slide]; const nw = patchApply(ED.spec, ops).slides[S.slide];
    commit("Code", ops, diff(`/slides/${S.slide}`, nw, old)); toast("Applied from code"); };
  return h("div", { class: "sec code" }, h("h3", {}, `slides[${S.slide}]`, h("span", { class: "muted small", style: "margin-left:auto;font-weight:400" }, "checked as you type")),
    ta, h("div", { class: "prow", style: "margin-top:8px" }, msg, h("span", { style: "flex:1" }), btn),
    h("div", { class: "hint" }, "Every edit in the studio is a change to this JSON. Apply checks it with the same schema as the renderer; Ctrl+Z undoes it. The API: POST /api/decks/{id}/patch with JSON patch ops."));
}

function paintPanes() {
  for (const [id, fn] of [["format", formatPane], ["motion", motionPane], ["notes", notesPane]]) {
    const p = $(`.pane-${id} .pane-b`);
    if (p && !p.contains(document.activeElement)) p.replaceChildren(fn() || "");
  }
  const rb = $(".ribbon"); if (rb && S.deck) rb.replaceWith(ribbon(S.deck));
}

/** After a change: the stage, the panes and the film in place; the deck view only when slides came or went. */
function edPaint(ops) {
  if (!S.deck || S.tab !== "deck") return;
  const structural = !ops || ops.some((o) => /^\/slides(\/(\d+|-))?$/.test(o.path) || o.path === "");
  if (structural || !ED.stageEl || !document.contains(ED.stageEl)) { ED.stageKey = ""; paintDeck($(".deck")); return; }
  stopPreview(); paintBoxes(); paintPanes(); refreshFilm();
}
function refreshFilm() { const f = $(".deck .film"); if (f && S.deck) { const nf = edFilm(S.deck); f.replaceWith(nf); const on = nf.querySelector("button.on"); if (on) on.scrollIntoView({ block: "nearest" }); } }

/* ---------------------------------------------------------------- film strip: thumbnails, drag to reorder */

function edFilm(d, host) {
  const sev = (k) => { const b = live ? baseIndex(k) : k; const s = b >= 0 && d.slides[b]; return !s ? "" : s.issues.some((x) => x.severity === "fail") ? "f" : s.issues.some((x) => x.severity === "warn") ? "w" : ""; };
  let drag = null;
  const live = !!ED.spec && ED.did === d.id;
  const film = h("div", { class: "film" }, (live ? ED.spec.slides : d.slides).map((s, i) => {
    const png = live ? pngOf(i) : `/api/decks/${d.id}/slide/${i + 1}.png`;
    const tr = live ? trOf(s).kind : "none";
    const b = h("button", { class: i === S.slide ? "on" : "", draggable: live, title: s.title || "", "data-raw": true, onclick: () => goSlide(i),
      oncontextmenu: (e) => { e.preventDefault(); S.slide = i; slideMenu(e, i); } },
      h("span", { class: "fn", "data-ui": true }, String(i + 1), tr !== "none" ? h("i", { class: "ftr", title: `Transition: ${tr}` }) : null, (s.animations || []).length ? h("i", { class: "fan", title: `${s.animations.length} animation(s)` }) : null),
      h("span", { class: "fi" }, png ? h("img", { src: png, loading: "lazy", alt: "" }) : h("span", { class: "fnew" }, s.title || h("span", { "data-ui": true }, "New")), sev(i) ? h("span", { class: "flag" + (sev(i) === "w" ? " w" : "") }) : null));
    b.addEventListener("dragstart", (e) => { drag = i; e.dataTransfer.effectAllowed = "move"; b.classList.add("dragging"); });
    b.addEventListener("dragend", () => b.classList.remove("dragging"));
    b.addEventListener("dragover", (e) => { if (drag === null) return; e.preventDefault(); film.querySelectorAll(".drop").forEach((x) => x.classList.remove("drop")); b.classList.add("drop"); });
    b.addEventListener("drop", (e) => { e.preventDefault(); if (drag !== null && drag !== i) moveSlide(drag, i); drag = null; });
    return b;
  }), live ? h("button", { class: "fadd", title: "New slide", onclick: newSlide }, ic("plus")) : null);
  return film;
}
function slideMenu(e, i) {
  menu(e, [["New slide", newSlide], ["Duplicate slide", () => dupSlide(i)], ["Delete slide", () => delSlide(i)], null,
    ["Move up", () => moveSlide(i, Math.max(0, i - 1))], ["Move down", () => moveSlide(i, Math.min(ED.spec.slides.length - 1, i + 1))]]);
}
function ctxMenu(e) {
  const free = isFree(edSlide()), has = selBoxes().length > 0;
  menu(e, [["Cut", () => copySel(true), !has], ["Copy", () => copySel(false), !ED.sel.length], ["Paste", paste, !free], ["Duplicate", duplicate, !has], ["Delete", delSel, !has], null,
    ["Bring to front", () => zorder("front"), !has], ["Send to back", () => zorder("back"), !has], ["Group", () => groupSel(true), selBoxes().length < 2], ["Ungroup", () => groupSel(false), !has], null,
    ["Animate: fade in", () => addAnim("entrance", "fade"), !ED.sel.length], ["Free layout", toFree, free], ["Format...", () => wbShow("format")]]);
}
function menu(e, items) {
  document.querySelectorAll(".ctx").forEach((x) => x.remove());
  const m = h("div", { class: "ctx", role: "menu", style: `left:${Math.min(e.clientX, innerWidth - 220)}px;top:${Math.min(e.clientY, innerHeight - items.length * 30 - 10)}px` },
    items.map((it) => (it ? h("button", { role: "menuitem", disabled: !!it[2], onclick: () => { m.remove(); it[1](); } }, it[0]) : h("hr"))));
  document.body.append(m);
  setTimeout(() => document.addEventListener("pointerdown", (ev) => { if (!m.contains(ev.target)) m.remove(); }, { once: true }));
}

/* ---------------------------------------------------------------- keyboard */

function edKeys(e) {
  if (S.tab !== "deck" || !ED.spec || typing() || document.querySelector(".show, .drawer, .scrim, .pop")) return false;
  const mod = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
  const done = () => { e.preventDefault(); return true; };
  if (mod && k === "z") { e.shiftKey ? redo() : undo(); return done(); }
  if (mod && k === "y") { redo(); return done(); }
  if (mod && k === "s") { flush(); return done(); }
  if (mod && k === "c") { copySel(false); return done(); }
  if (mod && k === "x") { copySel(true); return done(); }
  if (mod && k === "v") { paste(); return done(); }
  if (mod && k === "d") { duplicate(); return done(); }
  if (mod && k === "g") { groupSel(!e.shiftKey); return done(); }
  if (mod && k === "a") { select(targetsOf(edSlide(), geoOf(S.slide)).map((t) => t.t)); return done(); }
  if (mod && (k === "=" || k === "+")) { setZoom(ED.zoom * 1.25); return done(); }
  if (mod && k === "-") { setZoom(ED.zoom / 1.25); return done(); }
  if (mod && k === "0") { setZoom(1); return done(); }
  if (e.key === "F5") { slideShow(e.shiftKey ? S.slide : 0); return done(); }
  if (e.key === "Escape") { if (ED.playing) stopPreview(); else select([]); return done(); }
  if ((e.key === "Delete" || e.key === "Backspace") && ED.sel.length) { delSel(); return done(); }
  const arrows = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
  if (arrows && selBoxes().length) { const st = e.shiftKey ? 10 : 1; nudge((arrows[0] * st) / SW, (arrows[1] * st) / SH); return done(); }
  if (e.key === "PageDown" || (arrows && !ED.sel.length && (e.key === "ArrowRight" || e.key === "ArrowDown"))) { if (S.slide < ED.spec.slides.length - 1) goSlide(S.slide + 1); return done(); }
  if (e.key === "PageUp" || (arrows && !ED.sel.length && (e.key === "ArrowLeft" || e.key === "ArrowUp"))) { if (S.slide > 0) goSlide(S.slide - 1); return done(); }
  return false;
}
document.addEventListener("keydown", (e) => { if (edKeys(e)) e.stopImmediatePropagation(); }, true);
window.addEventListener("beforeunload", (e) => { if (ED.pending.length) { flush(); e.preventDefault(); e.returnValue = ""; } });
