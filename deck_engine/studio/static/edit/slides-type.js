/* Typing on the slide itself. The words are edited where they stand; every run keeps the number of the run of the file it came from (data-o),
   so what the page does not know about it is still there after the change. A half finished Chinese word is never saved. */
(() => {
"use strict";
const { SX } = window, { SP } = SX, { h: sh, L: sl } = ed;
SX.typeReady = true;
SX.canType = (e) => e && e.dataset.t === "shape" && !!SP.q(".tx", e) || e && e.dataset.t === "shape" && e.dataset.g !== undefined;
SX.hex = (c) => { const m = /^([a-z]+\d?)([+-]\d+)?$/i.exec(c || ""), base = m && SX.doc.colors[{ dk1: "tx1", lt1: "bg1" }[m[1]] || m[1]]; if (!base) return c; const k = +(m[2] || 0), v = [1, 3, 5].map((i) => parseInt(base.slice(i, i + 2), 16)); return "#" + v.map((x) => Math.round(k > 0 ? x + (255 - x) * k / 100 : x * (100 + k) / 100).toString(16).padStart(2, "0")).join("").toUpperCase(); };

/** Start typing in a shape or a cell; the caret goes where the mouse was, or to the end with everything chosen. */
SX.type = (e, td, ev) => {
  SX.commit(); const at = { k: e.dataset.k, r: td && td.dataset.r, c: td && td.dataset.c };
  if ((ed.busy || SX.loading) && (SX.stale.has("*") || SX.stale.has(`${at.k}/${td ? +at.r : undefined}/${td ? +at.c : undefined}`))) { SX.keysMeanwhile = ""; SX.follow = () => { const n = SX.el(at.k), d = n && at.r != null ? SP.q(`td[data-r="${at.r}"][data-c="${at.c}"]`, n) : null; if (n && (at.r == null || d)) { SX.type(n, d, ev); if (SX.keysMeanwhile) document.execCommand("insertText", false, SX.keysMeanwhile); } SX.keysMeanwhile = ""; }; return; }      // the numbers of the runs are new after a save
  let tx = SP.q(".tx", td || e);
  if (!tx) { const t = sh("div", { class: "t", style: "padding:4.8px 9.6px;justify-content:center" }, tx = sh("div", { class: "tx" })); e.append(t); }
  if (!SP.q(".p", tx)) tx.append(sh("div", { class: "p", "data-p": "0", style: "text-align:center" }, sh("span", { "data-end": "" }, sh("br"))));
  SP.all("[data-fld]", tx).forEach((n) => { n.dataset.was = n.textContent; });
  SP.all(".p", tx).forEach((p) => SP.all("[data-r]", p).forEach((r) => { if (!r.dataset.o) r.dataset.o = `${p.dataset.p}.${r.dataset.r}`; }));
  const k = e.dataset.k; SX.typing = { e, k, tx, td: td || null, r: td ? +td.dataset.r : null, c: td ? +td.dataset.c : null, slide: SX.cur, fs: +(tx.closest(".t") && tx.closest(".t").dataset.fs || 1), size: [tx.offsetWidth, tx.offsetHeight], ime: false };
  SX.sel = [k]; SX.cell = td ? { k, r0: SX.typing.r, c0: SX.typing.c, r1: SX.typing.r, c1: SX.typing.c } : null;
  // When everything is marked and typed over, the browser drops the runs: the bare words then look like the first run, and are saved as it
  const lead = SP.q("[data-o],[data-end]", tx), firsts = {}; SP.all("[data-o]", tx).forEach((n) => { n.style.fontWeight = n.style.fontWeight || "400"; n.style.fontStyle = n.style.fontStyle || "normal"; const q = n.dataset.o.split("."); firsts[q[0]] = firsts[q[0]] || q.map(Number); }); SX.typing.firsts = firsts; SX.typing.base = Object.values(firsts)[0] || null;
  if (lead) [tx, ...SP.all(".p", tx)].forEach((n) => { const own = n !== tx && SP.q("[data-o],[data-end]", n) || lead; ["fontSize", "fontFamily", "color", "fontWeight", "fontStyle"].forEach((k) => { if (own.style[k]) n.style[k] = own.style[k]; }); });
  tx.contentEditable = "true"; tx.spellcheck = false; tx.setAttribute("role", "textbox"); tx.setAttribute("aria-label", sl("正在写", "Typing")); tx.classList.add("typing"); e.classList.add("typing"); tx.focus({ preventScroll: true });
  SX.typing.was = JSON.stringify(readText(tx));
  tx.oncompositionstart = () => { if (SX.typing) SX.typing.ime = true; }; tx.oncompositionend = () => { if (SX.typing) SX.typing.ime = false; };
  tx.onpaste = pasteIn; tx.ondrop = (q) => q.preventDefault(); tx.oninput = () => { SX.typing.touched = true; };
  const s = getSelection(), hit = ev && document.caretRangeFromPoint && document.caretRangeFromPoint(ev.clientX, ev.clientY);
  if (hit && tx.contains(hit.startContainer)) { s.removeAllRanges(); s.addRange(hit); if (!td && s.modify) { s.modify("move", "backward", "word"); s.modify("extend", "forward", "word"); if (!String(s).trim()) { s.removeAllRanges(); s.addRange(hit); } } } else { s.selectAllChildren(tx); if (!tx.textContent) s.collapse(SP.q("[data-end]", tx) || tx, 0); }
  SX.over_(); SX.bar();
};

/** The words as they stand, with where each piece came from. */
function readText(tx) {
  const out = [], loose = [], num = (n) => { const o = n && n.dataset.o; return o ? o.split(".").map(Number) : null; };
  const T = SX.typing || SX.typed || {}, para = (nodes, p) => {
    const runs = []; let last = p && (T.firsts || {})[p.dataset.p] || T.base || null;
    const walk = (n, run, set) => {
      if (n.nodeType === 3) { const t = n.nodeValue; if (t.replace(/\u200b/g, "")) runs.push({ r: num(run) || last, t: t.replace(/\u200b/g, ""), ...(set ? { set } : {}), ...(run && run.dataset.fld !== undefined && t === run.dataset.was ? { fld: true } : {}) }); return; }
      if (n.nodeType !== 1) return;
      if (n.tagName === "BR") { runs.push({ r: num(n) || num(run) || last, br: true, ...(set ? { set } : {}) }); return; }
      const mine = n.dataset.o || n.dataset.end !== undefined ? n : run; if (n.dataset.keep !== undefined) { runs.push({ r: num(n), keep: true }); return; }
      const st = n.dataset.set ? { ...(set || {}), ...JSON.parse(n.dataset.set) } : set; [...n.childNodes].forEach((c) => walk(c, mine, st)); if (num(mine)) last = num(mine);
    };
    nodes.forEach((n) => walk(n, null, null)); if (runs.length && runs[runs.length - 1].br) runs.pop();
    out.push({ p: p ? +p.dataset.p : out.length ? out[out.length - 1].p : 0, runs, ...(p && p.dataset.ps ? { set: JSON.parse(p.dataset.ps) } : {}) });
  };
  [...tx.childNodes].forEach((n) => { if (n.nodeType === 1 && (n.classList.contains("p") || n.tagName === "DIV" || n.tagName === "P")) { if (loose.length) para(loose.splice(0), null); para([...n.childNodes], n.dataset.p !== undefined ? n : null); } else loose.push(n); });
  if (loose.length || !out.length) para(loose, null); return out;
}
SX.readText = readText;

/** Save what was typed. Nothing typed: nothing saved. */
SX.commit = () => {
  const t = SX.typing; if (!t) return null; SX.typed = t; SX.typing = null; const { tx, e } = t; tx.contentEditable = "false"; tx.classList.remove("typing"); e.classList.remove("typing"); tx.onpaste = tx.oninput = null; if (tx.contains(document.activeElement)) SX.main.focus({ preventScroll: true }); getSelection().removeAllRanges();
  const paras = readText(tx), empty = !tx.textContent.replace(/\u200b/g, "").trim(), fresh = SX.freshBox === t.k; SX.freshBox = null; SX.over_(); SX.bar();
  if (fresh && empty) { SX.sel = []; return SX.act({ do: "delete", ks: [t.k], slide: t.slide }, { typed: true }); }
  if (JSON.stringify(paras) === t.was) { if (SX.late) { SX.late = false; SX.refresh(null); } return null; }
  const box = tx.closest(".t"), grown = box && box.dataset.fit === "shape" && (Math.abs(tx.offsetWidth - t.size[0]) > 1 || Math.abs(tx.offsetHeight - t.size[1]) > 1), cs = box && getComputedStyle(box), more = {};
  if (grown) { const v = getComputedStyle(box).writingMode.startsWith("vertical"); if (v) { if (box.classList.contains("nw")) more.h = tx.offsetHeight + parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom); } else { more.h = tx.offsetHeight + parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom); if (box.classList.contains("nw")) more.w = tx.offsetWidth + parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight); } }
  if (t.td) Object.assign(more, { r: t.r, c: t.c, rows: SP.all("tr", e).map((r) => r.offsetHeight) });
  return SX.act({ do: "text", k: t.k, slide: t.slide, paras, ...more }, { typed: true });
};

SX.nextCell = (t, r, c, d) => { const all = SP.all("td", t).map((n) => ({ r: +n.dataset.r, c: +n.dataset.c })), i = all.findIndex((q) => q.r === r && q.c === c); return all[i + d] || null; };
SX.typeKey = (e) => {
  const t = SX.typing, k = e.key, low = k.toLowerCase(), mod = e.ctrlKey || e.metaKey; if (e.isComposing || t.ime || e.keyCode === 229) return false;
  if (k === "Escape") { SX.commit(); return true; }
  if (k === "Tab" && t.td) {
    const n = SX.nextCell(t.e, t.r, t.c, e.shiftKey ? -1 : 1);
    if (n) SX.type(t.e, SP.q(`td[data-r="${n.r}"][data-c="${n.c}"]`, t.e), null);
    else if (!e.shiftKey) { const key = t.k, r = SP.all("tr", t.e).length; SX.act({ do: "table", k: key, op: "row+", at: [t.r, t.c] }); SX.follow = () => { const x = SX.el(key), d = x && SP.q(`td[data-r="${r}"]`, x); if (d) SX.type(x, d, null); }; }
    return true;
  }
  if (k === "Tab" && !mod) { const s = getSelection(), p = s.anchorNode && (s.anchorNode.nodeType === 1 ? s.anchorNode : s.anchorNode.parentElement).closest(".p"); if (p && (p.dataset.bu || e.shiftKey)) { SX.format(null, { lvl: e.shiftKey ? -1 : 1 }); return true; } document.execCommand("insertText", false, "\t"); return true; }
  if (mod) {
    const f = { b: "b", i: "i", u: "u" }[low]; if (f && !e.shiftKey) { SX.toggle(f); return true; }
    if (k === ">" || k === "<") { SX.format({ grow: k === ">" ? 2 : -2 }); return true; }
    const al = { l: "l", e: "ctr", r: "r", j: "just" }[low]; if (al) { SX.format(null, { algn: al }); return true; }
    if (low === "s") return true;
  }
  return false;                                             // letters, arrows, undo and Enter are the browser's
};
function pasteIn(e) {
  e.preventDefault(); e.stopPropagation(); const text = e.clipboardData.getData("text/plain").replace(/\r/g, ""), g = SX.typing && SX.typing.td && SX.tableOf(e.clipboardData.getData("text/html"), text);
  if (g && (g.length > 1 || g[0] && g[0].length > 1)) { const t = SX.typing; SX.commit(); SX.act({ do: "table", k: t.k, op: "fill_in", at: [t.r, t.c], grid: g }); return; }
  text.replace(/\n$/, "").split("\n").forEach((l, i) => { if (i) document.execCommand("insertParagraph"); if (l) document.execCommand("insertText", false, l); });
}

/* ---------- the look of words */
const styleOf = (n, set, fs) => {
  const s = n.style; if ("b" in set) s.fontWeight = set.b ? "700" : "400"; if ("i" in set) s.fontStyle = set.i ? "italic" : "normal"; if (set.sz) s.fontSize = set.sz * 96 / 72 * fs + "px"; if (set.color) { s.color = SX.hex(set.color); s.webkitTextFillColor = ""; s.backgroundImage = "none"; } if ("hi" in set) s.backgroundColor = set.hi ? SX.hex(set.hi) : "transparent"; if (set.font) s.fontFamily = `'${set.font.replace(/['"\\;]/g, "")}',sans-serif`;
  if ("u" in set || "strike" in set) { const d = new Set((s.textDecoration || s.textDecorationLine || "").split(/\s+/)); [["u", "underline"], ["strike", "line-through"]].forEach(([k, v]) => { if (k in set) { if (set[k]) d.add(v); else d.delete(v); } }); s.textDecoration = [...d].filter((x) => x === "underline" || x === "line-through").join(" ") || "none"; }
};
const parOf = (n) => (n.nodeType === 1 ? n : n.parentElement).closest(".p");
/** run: letters, para: lines, body: the box. While typing it is for what is marked, else for everything that is selected. */
SX.format = (run, para, body) => {
  const t = SX.typing;
  if (!t || body) { if (t) SX.commit(); if (!SX.sel.length) return ed.toast(sl("先点一下要改的对象", "First click what you want to change")); return SX.act({ do: "fmt", ks: SX.sel, ...(SX.cell ? { cells: SX.cellList() } : {}), ...(run ? { run } : {}), ...(para ? { para } : {}), ...(body ? { body } : {}) }); }
  const s = getSelection(); if (!s.rangeCount || !t.tx.contains(s.anchorNode)) { if (SX.range) { t.tx.focus({ preventScroll: true }); s.removeAllRanges(); s.addRange(SX.range); } else s.selectAllChildren(t.tx); }
  const g = s.getRangeAt(0), size = (n) => parseFloat(getComputedStyle(n).fontSize) * .75 / t.fs;
  if (para) {
    const ps = SP.all(".p", t.tx).filter((p) => g.intersectsNode(p));
    ps.forEach((p) => { const now = { ...JSON.parse(p.dataset.ps || "{}") }; if (para.lvl) now.lvl = (now.lvl || 0) + para.lvl; const m = { ...now, ...para, ...(para.lvl ? { lvl: now.lvl } : {}), now: size(p) }; p.dataset.ps = JSON.stringify(m); const em = m.now * 96 / 72 * t.fs; if (para.algn) p.style.textAlign = { l: "left", ctr: "center", r: "right", just: "justify" }[para.algn]; if (para.ls) p.style.lineHeight = String(para.ls).endsWith("pt") ? parseFloat(para.ls) * 96 / 72 + "px" : para.ls * 1.25; if (para.lvl) p.style.paddingLeft = Math.max(0, (parseFloat(p.style.paddingLeft) || 0) + para.lvl * em * 1.5) + "px"; if (para.bullet === "none") { delete p.dataset.bu; p.style.paddingLeft = p.style.textIndent = "0px"; } else if (para.bullet) { const had = p.dataset.bu; p.dataset.bu = para.bullet === "num" ? ps.indexOf(p) + 1 + "." : para.bullet === "dot" ? "•" : para.bullet; delete p.dataset.dry; if (!had) { p.style.setProperty("--bw", em * 1.25 + "px"); p.style.setProperty("--bs", "1em"); p.style.setProperty("--bc", "currentColor"); p.style.paddingLeft = (parseFloat(p.style.paddingLeft) || 0) + em * 1.25 + "px"; p.style.textIndent = -em * 1.25 + "px"; } } });
  }
  if (run) {
    if (g.collapsed) { const at = (g.startContainer.nodeType === 1 ? g.startContainer : g.startContainer.parentElement).closest("[data-o],[data-end],.p") || t.tx, n = sh("span", {}); if (at.dataset.o) n.dataset.o = at.dataset.o; dress(n, run, size(at)); n.append("\u200b"); g.insertNode(n); s.collapse(n.firstChild, 1); } else {
      const w = document.createTreeWalker(t.tx, NodeFilter.SHOW_TEXT), ns = []; for (let n = w.nextNode(); n; n = w.nextNode()) if (g.intersectsNode(n) && n.nodeValue) ns.push(n);
      const a = g.startContainer, ao = g.startOffset, b = g.endContainer, bo = g.endOffset, done = [];
      ns.forEach((n) => { let x = n; const from = n === a ? ao : 0, to = n === b ? bo : n.nodeValue.length; if (to <= from) return; if (to < n.nodeValue.length) n.splitText(to); if (from) x = n.splitText(from); const r = x.parentElement.closest(".tab") || x, box = sh("span", {}), up = r.parentElement; if (up.dataset.o) box.dataset.o = up.dataset.o; dress(box, run, size(up)); r.before(box); box.append(r); done.push(box); });
      if (done.length) { const q = document.createRange(); q.setStartBefore(done[0]); q.setEndAfter(done[done.length - 1]); s.removeAllRanges(); s.addRange(q); }
    }
  }
  t.touched = true; SX.range = s.rangeCount ? s.getRangeAt(0).cloneRange() : null; SX.bar(); return null;
};
function dress(n, run, now) { const set = { ...run }; if (set.grow) { set.sz = Math.max(1, Math.round((now + set.grow) * 2) / 2); delete set.grow; } n.dataset.set = JSON.stringify(set); styleOf(n, set, SX.typing.fs); }
SX.cellList = () => { const c = SX.cell, out = []; for (let r = c.r0; r <= c.r1; r++) for (let k = c.c0; k <= c.c1; k++) out.push([r, k]); return out; };
document.addEventListener("selectionchange", () => { const t = SX.typing, s = getSelection(); if (t && s.rangeCount && t.tx.contains(s.anchorNode)) { SX.range = s.getRangeAt(0).cloneRange(); if (SX.barLook) SX.barLook(); } });

/** What the words are set in now, for the bar. */
SX.lookNow = () => {
  let n = null, fs = 1; const t = SX.typing;
  if (t) { const s = getSelection(), a = s.rangeCount && t.tx.contains(s.anchorNode) ? s.anchorNode : null; n = a ? (a.nodeType === 1 ? a.querySelector("span") || a : a.parentElement) : SP.q(".p span", t.tx); fs = t.fs; } else { const e = SX.chosen()[0], td = e && SX.cell && SX.cellsIn(e, SX.cell)[0]; n = e && (SP.q(".p [data-r]", td || e) || SP.q(".p span", td || e) || SP.q(".p", td || e)); if (n) fs = +((n.closest(".t") || {}).dataset || {}).fs || 1; }
  if (!n) return null; const c = getComputedStyle(n), p = n.closest(".p"), d = c.textDecorationLine;
  return { font: c.fontFamily.split(",")[0].replace(/['"]/g, ""), sz: Math.round(parseFloat(c.fontSize) * .75 / fs * 2) / 2, b: +c.fontWeight >= 600, i: c.fontStyle === "italic", u: d.includes("underline"), strike: d.includes("line-through"), color: c.color, algn: p ? { left: "l", start: "l", center: "ctr", right: "r", justify: "just" }[getComputedStyle(p).textAlign] : "l", bu: p ? p.dataset.bu || "" : "" };
};
SX.toggle = (k) => { const n = SX.lookNow(); return SX.format({ [k]: !(n && n[k]) }); };

/* ---------- does the text still fit */
SX.harm = () => {
  const z = SX.z, bad = [], ink = [];
  SP.all(".s[data-k]", SX.slide).forEach((e) => {
    const t = e.querySelector(":scope > .t"), tx = t && SP.q(".tx", t); if (!tx || !tx.textContent.trim()) return; const b = SX.box(e), c = getComputedStyle(t), vert = c.writingMode.startsWith("vertical"), px = parseFloat(getComputedStyle(SP.q(".p", tx)).fontSize), high = b.h - parseFloat(c.paddingTop) - parseFloat(c.paddingBottom), wide = b.w - parseFloat(c.paddingLeft) - parseFloat(c.paddingRight), over = (vert ? tx.offsetWidth - wide : tx.offsetHeight - high) - px * .3, filled = e.dataset.open === undefined;
    const words = tx.textContent.trim().slice(0, 14), out = SX.hull(e);
    if (over > Math.max(5, px * .45) && (filled || t.dataset.fit === "norm") || t.classList.contains("nw") && !vert && !b.rot && (filled ? tx.offsetWidth - wide > px * .6 : out.x + tx.offsetWidth > SX.doc.w + px) || !vert && out.y + b.h / 2 + tx.offsetHeight / 2 > SX.doc.h + 4 && !b.rot && high > 0) bad.push({ k: e.dataset.k, kind: "tall", say: sl(`「${words}」放不下`, `"${words}" does not fit`) });
    if (!b.rot && !vert) { const r = document.createRange(); r.selectNodeContents(tx); const q = [...r.getClientRects()].filter((x) => x.width > 1); if (q.length) ink.push({ k: e.dataset.k, px: px * z, words, x: Math.min(...q.map((a) => a.left)), r: Math.max(...q.map((a) => a.right)), y: Math.min(...q.map((a) => a.top)), b: Math.max(...q.map((a) => a.bottom)) }); }
  });
  SP.all('.s[data-t="table"]', SX.slide).forEach((e) => { const t = SP.q("table", e), low = SX.hull(e).y + t.offsetHeight; if (low > SX.doc.h + 2) bad.push({ k: e.dataset.k, kind: "tab", say: sl("表格超出了页面底部", "The table runs past the bottom of the slide") }); });
  ink.sort((a, b) => a.y - b.y).forEach((a, i) => { for (let j = i + 1; j < ink.length && ink[j].y < a.b; j++) { const b = ink[j], m = Math.min(a.px, b.px), w = Math.min(a.r, b.r) - Math.max(a.x, b.x), h = Math.min(a.b, b.b) - b.y; if (w > m * .9 && h > m * .75) bad.push({ k: b.k, kind: "over", say: sl(`「${a.words}」和「${b.words}」叠在一起`, `"${a.words}" and "${b.words}" stand on each other`) }); } });
  const base = SX.base[SX.cur] || (SX.base[SX.cur] = new Set(bad.map((b) => b.kind + b.k))); bad.forEach((b) => { b.fresh = !base.has(b.kind + b.k); }); SX.bad = bad.sort((a, b) => b.fresh - a.fresh); SX.over_(); SX.sayHarm();
};
/** The share by which the words of a box have to shrink. */
SX.fitShare = (e) => { const t = e.querySelector(":scope > .t"), tx = SP.q(".tx", t), b = SX.box(e), c = getComputedStyle(t), high = b.h - parseFloat(c.paddingTop) - parseFloat(c.paddingBottom), wide = b.w - parseFloat(c.paddingLeft) - parseFloat(c.paddingRight), vert = c.writingMode.startsWith("vertical"), ok = (f) => { tx.style.zoom = f; const r = tx.getBoundingClientRect(), w = r.width / SX.z, h = r.height / SX.z; return vert ? w <= wide + 1 : h <= Math.max(high, 8) + 1 && (!t.classList.contains("nw") || w <= wide + 1); }; let f = 1; while (f > .4 && !ok(f)) f -= .03; tx.style.zoom = ""; return Math.max(.4, f); };
SX.makeFit = (list) => { const items = list.filter((b) => b.kind === "tall").map((b) => SX.el(b.k)).filter(Boolean).map((e) => ({ k: e.dataset.k, times: Math.round(SX.fitShare(e) * 100) / 100 })).filter((q) => q.times < 1); if (items.length) SX.act({ do: "fit", items }); else ed.toast(sl("这几处要挪位置或删字，缩小字号没有用", "These need another place or fewer words, smaller type does not help")); };
})();
