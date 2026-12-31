/* The document editor (docs/EDITORS.md, "Word"). The page is the file drawn as HTML: <p data-p> number i is paragraph i of the file, and the letters
   in it (data-c = one thing that is not a letter) are the same string as on the server. Typing is drawn at once and sent as [place, gone, come]
   when it pauses; Enter and joining are drawn at once too; everything else goes to the file first and comes back as the file has it. */
"use strict";
edKind("word", (ed, main) => {
  const { h, L, api, toast, svg } = ed, ZW = "\u200b", OBJ = "\ufffc", PT = 96 / 72;
  const phone = () => innerWidth <= 720;
  const root = h("div", { class: "wd", contenteditable: "true", spellcheck: "false", role: "textbox", "aria-multiline": "true", "aria-label": L("文档", "Document") });
  const css = h("style"), bar = h("div", { class: "wd-bar", role: "toolbar", "aria-label": L("格式", "Format") }), out = h("nav", { class: "wd-out", "aria-label": L("大纲", "Outline"), hidden: phone() || innerWidth < 1100 });
  const scroll = h("div", { class: "wd-scroll" }, root), foot = h("div", { class: "wd-foot" });
  main.replaceChildren(css, h("div", { class: "wd-app" }, bar, out, scroll, foot));
  let V = null, known = [], PS = null, Q = null, timer = 0, syncing = 0, comp = null, locked = 0, waiting = "", pend = null, flow = phone(), pageCount = 1, picked = null, dead = false, zoom = 1;
  const bi = (t) => { const x = String(t || "").split(" | "); return x.length === 2 ? L(x[0], x[1]) : t; };
  const who = { get: () => localStorage.getItem("ds-word-who") || "", set: (v) => localStorage.setItem("ds-word-who", v) };

  // ---------------------------------------------------------------- the paragraph as a string
  const ps = () => PS || (PS = [...root.querySelectorAll("p[data-p]")]);
  const idx = (p) => ps().indexOf(p);
  const skip = (n) => n.nodeType === 1 && (n.hasAttribute("data-z") || n.classList.contains("e") || n.classList.contains("pg"));
  const code = (n) => (n.nodeType === 1 && n.hasAttribute("data-c") ? String.fromCharCode(+n.dataset.c) : null);
  function text(p) {
    let s = "";
    (function w(n) { for (const c of n.childNodes) { if (c.nodeType === 3) s += c.data.replaceAll(ZW, ""); else if (!skip(c)) { const k = code(c); if (k) s += k; else w(c); } } })(p);
    return s;
  }
  /** Where a DOM point is in the string of its paragraph. */
  function offsetOf(p, node, off) {
    let n = 0, done = false;
    (function w(x) {
      if (x === node && x.nodeType === 1) { [...x.childNodes].slice(0, off).forEach(add); done = true; return; }
      for (const c of x.childNodes) {
        if (done) return;
        if (c === node && c.nodeType === 3) { n += c.data.slice(0, off).replaceAll(ZW, "").length; done = true; return; }
        if (c.contains(node)) { if (skip(c)) { done = true; return; } if (code(c)) { n += off ? 1 : 0; done = true; return; } w(c); done = true; return; }
        add(c);
      }
    })(p);
    function add(c) { if (c.nodeType === 3) n += c.data.replaceAll(ZW, "").length; else if (!skip(c)) { if (code(c)) n++; else c.childNodes.forEach(add); } }
    return n;
  }
  /** The DOM point of a place: at the end of the letter before it, so new text takes that letter's format. right: before the letter after it. */
  function point(p, off, right) {
    let n = 0, hit = null, pad = null;
    (function w(x) {
      for (const c of x.childNodes) {
        if (hit) return;
        if (c.nodeType === 3) {
          const len = c.data.replaceAll(ZW, "").length;
          if (n + len > off || (n + len === off && !right && len)) { let k = 0, i = 0; while (k < off - n) if (c.data[i++] !== ZW) k++; hit = [c, i]; return; }
          if (n + len === off && c.data) pad = [c, c.data.length];
          n += len;
        } else if (!skip(c)) {
          if (code(c)) { n++; if (n === off) pad = null; if (n > off) { const j = [...x.childNodes].indexOf(c); hit = pad || [x, j]; } } else w(c);
        }
      }
    })(p);
    if (hit) return hit;
    if (pad) return pad;
    const e = p.querySelector("br.e");
    return e ? [e.parentNode, [...e.parentNode.childNodes].indexOf(e)] : [p, p.childNodes.length];
  }
  const pOf = (n) => { const e = n && (n.nodeType === 1 ? n : n.parentElement); return e && root.contains(e) ? e.closest("p[data-p]") : null; };
  function near(node, off, fwd) {                                      // a point outside of text (between two pages, beside a table): the next paragraph
    let p = pOf(node);
    if (p) return { p, o: offsetOf(p, node, off) };
    if (!root.contains(node)) return null;
    const r = document.createRange(); r.setStart(node, off);
    const all = ps(), i = all.findIndex((q) => r.comparePoint(q, 0) >= 0);
    if (fwd || i === 0) { p = all[i < 0 ? all.length - 1 : i]; return p && { p, o: i < 0 ? text(p).length : 0 }; }
    p = all[(i < 0 ? all.length : i) - 1]; return p && { p, o: text(p).length };
  }
  function sel() {
    const s = getSelection(); if (!s.rangeCount || !root.contains(s.anchorNode)) return null;
    const r = s.getRangeAt(0), a = near(r.startContainer, r.startOffset, true), b = r.collapsed ? a : near(r.endContainer, r.endOffset, false);
    if (!a || !b) return null;
    const i = idx(a.p), j = idx(b.p);
    if (j < i || (i === j && b.o < a.o)) return { a, b: a, i, j: i, flat: true };
    if (j > i && b.o === 0 && !r.collapsed && r.endContainer !== b.p.firstChild) return { a, b, i, j, flat: false, open: true };
    return { a, b, i, j, flat: i === j && a.o === b.o };
  }
  function select(p, o, p2, o2) {
    if (!p) return;
    const s = getSelection(), [n, k] = point(p, o, p2 && (p2 !== p || o2 !== o));
    if (!p2) s.collapse(n, k); else { const [m, l] = point(p2, o2); s.setBaseAndExtent(n, k, m, l); }
  }
  const caret = (i, o, j, o2) => { const a = ps(); select(a[Math.min(i, a.length - 1)], o, j == null ? null : a[Math.min(j, a.length - 1)], o2); see(); };
  function see() {
    const s = getSelection(); if (!s.rangeCount) return;
    let r = s.getRangeAt(0).getBoundingClientRect(); if (!r.height) { const p = pOf(s.focusNode); if (!p) return; r = p.getBoundingClientRect(); r = { top: r.top, bottom: Math.min(r.bottom, r.top + 30) }; }
    const v = scroll.getBoundingClientRect(), low = Math.min(v.bottom, visualViewport ? visualViewport.height + visualViewport.offsetTop : 1e9);
    if (r.top < v.top + 8) scroll.scrollTop -= v.top - r.top + 60; else if (r.bottom > low - 24) scroll.scrollTop += r.bottom - low + 80;
  }

  // ---------------------------------------------------------------- drawing
  const block = (n) => { while (n && !(n.parentElement && n.parentElement.hasAttribute("data-box"))) n = n.parentElement; return n; };
  const stale = (n) => { const b = block(n), k = b && known.find((x) => x.el === b); if (k) k.stale = true; return k; };
  let gapKey = "";
  function sections() {
    root.replaceChildren(); known = []; let k = 0; gapKey = "";
    V.secs.forEach((s, i) => {
      const box = h("section", { class: "sec" + (i ? (s.type === "continuous" ? " cont" : " on") : "") + (V.secs[i + 1] && V.secs[i + 1].type === "continuous" ? " more" : ""), style: `width:${s.w}pt;padding:0 ${s.mr}pt 0 ${s.ml}pt` });
      let html = "", n = 0;
      for (; k < V.blocks.length && V.blocks[k].s === i; k++, n++) html += V.blocks[k].h;
      const into = s.cols > 1 ? h("div", { class: "cols", style: `column-count:${s.cols};column-gap:${s.gap}pt` }) : box;
      into.setAttribute("data-box", i); into.innerHTML = html;
      [...into.children].forEach((e, j) => known.push({ h: V.blocks[k - n + j].h, el: e, s: i }));
      if (into !== box) box.append(into);
      root.append(box);
    });
  }
  /** Draw what the file has now. Only blocks that changed are replaced, so the caret, the scroll place and a page of 80 sheets stay as they are. */
  function draw(v, force) {
    const old = V, s = sel(), keep = s && [s.i, s.a.o, s.j, s.b.o], had = document.activeElement === root;
    V = v; if (css.textContent !== v.css) css.textContent = v.css;
    let first = null;
    const map = (x) => JSON.stringify([x.secs, x.blocks.length === known.length ? 0 : 1]);
    if (!old || JSON.stringify(old.secs) !== JSON.stringify(v.secs)) sections();
    else {
      const N = v.blocks, same = (k, b) => k.h === b.h && k.s === b.s && !(k.stale);
      let a = 0, z = 0;
      while (a < known.length && a < N.length && same(known[a], N[a])) a++;
      while (z < known.length - a && z < N.length - a && same(known[known.length - 1 - z], N[N.length - 1 - z])) z++;
      const gone = known.slice(a, known.length - z), come = N.slice(a, N.length - z), next = known[known.length - z];
      if (gone.length || come.length) {
        const free = new Map(); gone.forEach((k) => { if (!k.stale) (free.get(k.h + k.s) || free.set(k.h + k.s, []).get(k.h + k.s)).push(k); });
        const fresh = come.map((b) => { const f = (free.get(b.h + b.s) || []).shift(); if (f) return f; const t = h("div"); t.innerHTML = b.h; return { h: b.h, s: b.s, el: t.firstElementChild, neu: true }; });
        const kept = new Set(fresh); gone.forEach((k) => { if (!kept.has(k)) k.el.remove(); });
        let at = next && next.el;
        for (let i = fresh.length - 1; i >= 0; i--) {
          const k = fresh[i], box = root.querySelector(`[data-box="${k.s}"]`), ref = at && at.parentElement === box ? at : null;
          if (k.neu || k.el.nextSibling !== ref) { let r = ref; while (r && r.previousElementSibling && r.previousElementSibling.classList.contains("pg")) r = r.previousElementSibling; box.insertBefore(k.el, r || (ref ? ref : box.querySelector(":scope > .ft, :scope > .fill"))); }
          if (k.neu) first = k.el; delete k.neu; at = k.el;
        }
        known.splice(a, known.length - z - a, ...fresh); gapKey = "";
      }
    }
    PS = null; dress();
    if (keep && (had || force)) { const all = ps(); const p = all[Math.min(keep[0], all.length - 1)], q = all[Math.min(keep[2], all.length - 1)]; if (p) select(p, Math.min(keep[1], text(p).length), keep[0] === keep[2] && keep[1] === keep[3] ? null : q, Math.min(keep[3], text(q).length)); }
    pages(); outline(); footbar(); state();
    return first;
  }
  function dress() {
    for (const e of root.querySelectorAll(".odd:not([data-say])")) { const [z, n] = e.dataset.t.split(" | "); e.setAttribute("data-say", L(z, n || z)); }
    root.style.setProperty("--brk", JSON.stringify(L("分页符", "Page break")));
    const all = ps();
    all.forEach((p, i) => { if (!p.hasAttribute("data-ctx")) return; const same = (q) => q && q.dataset.s === p.dataset.s && q.parentElement === p.parentElement; p.classList.toggle("nt", !!same(all[i - 1])); p.classList.toggle("nb", !!same(all[i + 1])); });
    root.querySelectorAll("p[data-tab]").forEach(tabs);
  }
  function tabs(p) {
    if (!p.offsetWidth) return;
    const k = p.getBoundingClientRect().width / p.offsetWidth || 1, ml = parseFloat(getComputedStyle(p).marginLeft) || 0;
    const stops = (p.dataset.tabs || "").split(";").filter(Boolean).map((t) => { const [a, b, c] = t.split(","); return { x: a * PT, how: b, lead: c }; });
    if (ml) stops.push({ x: ml, how: "left", lead: "" }); stops.sort((a, b) => a.x - b.x);
    const ts = [...p.querySelectorAll(".tab")]; ts.forEach((t) => { t.style.width = "3px"; });
    ts.forEach((t, i) => {
      const x = (t.getBoundingClientRect().left - p.getBoundingClientRect().left) / k + ml, s = stops.find((q) => q.x > x + 1.5) || { x: (Math.floor((x + 1.5) / 48) + 1) * 48, how: "left", lead: "" };
      let w = (s.how === "right" ? Math.min(s.x, p.offsetWidth + ml) : s.x) - x;
      if (s.how !== "left") { const r = document.createRange(); r.setStartAfter(t); const z = ts[i + 1] || p.querySelector(".brk"); if (z && t.compareDocumentPosition(z) & 4) r.setEndBefore(z); else r.setEnd(p, p.childNodes.length); w -= r.getBoundingClientRect().width / k / (s.how === "center" ? 2 : 1); }
      t.style.width = Math.max(3, Math.min(w, p.offsetWidth)) + "px"; t.classList.toggle("ldot", /dot|hyphen/i.test(s.lead)); t.classList.toggle("lline", s.lead === "underscore");
    });
  }

  // ---------------------------------------------------------------- pages: near, not exact
  const zhnum = (n, f) => { if (/lowerRoman|upperRoman/.test(f || "")) { let s = ""; for (const [v, t] of [[100, "C"], [90, "XC"], [50, "L"], [40, "XL"], [10, "X"], [9, "IX"], [5, "V"], [4, "IV"], [1, "I"]]) while (n >= v) { s += t; n -= v; } return f[0] === "l" ? s.toLowerCase() : s; } return String(n); };
  function hf(sec, kind, no, first, shown) {
    const s = V.secs[sec], r = s.refs, name = (first && s.title ? r[kind + "first"] : s.even && no % 2 === 0 ? r[kind + "even"] : r[kind + "default"]) || (first && s.title ? null : r[kind + "default"]);
    const box = h("div", { class: kind === "h" ? "hd" : "ft", contenteditable: "false", "data-z": "", "data-part": name || "", title: name ? L("双击修改", "Double-click to change") : null,
      style: kind === "h" ? `min-height:${s.mt}pt;padding-top:${s.hd}pt` : `min-height:${s.mb}pt;padding-bottom:${s.fd}pt`, html: (name && V.hf[name]) || "" });
    box.querySelectorAll("[data-f=PAGE]").forEach((e) => { e.textContent = shown; });
    box.querySelectorAll("[data-f=NUMPAGES]").forEach((e) => { e.className += " np"; e.textContent = pageCount; });
    return box;
  }
  const notes = (ids) => (ids.length ? h("div", { class: "fnotes", contenteditable: "false", "data-z": "", title: L("双击修改", "Double-click to change"), html: ids.map((i) => (V.notes[i] || "").replace("data-noteno", "data-noteno data-id=" + i)).join("") }) : null);
  function pages() {
    if (!V || dead) return;
    root.classList.toggle("flow", flow);
    const old = [...root.querySelectorAll(".pg, [data-box] > .hd, [data-box] > .ft, [data-box] > .fill, .sec > .hd, .sec > .ft, .sec > .fill, .gap0")], tops = new Map();
    old.forEach((g) => { (g.closest("tr.pgr") || g).style.display = "none"; });
    let no = 0, shown = 0, y = 0; const plan = [], H = V.secs.map((s) => flow ? 1e9 : Math.max(60, (s.h - s.mt - s.mb) * PT));
    const nh = (e) => [...e.querySelectorAll("[data-fn]")].map((x) => "f" + x.dataset.fn);
    V.secs.forEach((s, si) => {
      const box = root.querySelector(`[data-box="${si}"]`), els = known.filter((k) => k.s === si).map((k) => k.el), cont = si && s.type === "continuous" && V.secs[si - 1].w === s.w;
      if (!cont) { no++; y = 0; shown = s.start != null ? s.start : shown + 1; }
      const m = [box], rows = [], start = { sec: si, cont, no, shown, breaks: rows, ids: [] }; plan.push(start);
      let ids = start.ids, used = 0;
      const turn = (before, tr, at) => { no++; shown++; const b = { before, tr, no, shown, ids: [], rest: Math.max(0, H[si] - used - (at == null ? y : at)) }; b.prev = ids; ids = b.ids; used = 0; rows.push(b); };
      if (s.cols > 1) { ids.push(...els.flatMap(nh)); y = box.offsetHeight; start.y = y; return; }
      const top = els.map((e) => e.offsetTop), hs = els.map((e, i) => (i + 1 < els.length ? top[i + 1] - top[i] : e.offsetHeight));
      /** A new page before block i, with the headings and captions that belong to it. Returns how much of the page they take. */
      const keep = (i) => { let b = i, took = 0; while (b > 0 && i - b < 3 && els[b - 1].matches("[data-kn]") && !rows.some((r) => r.before === els[b])) took += hs[--b]; if (took >= y) { b = i; took = 0; } turn(els[b], false, y - took); return took; };
      els.forEach((e, i) => {
        const hh = hs[i], my = nh(e), add = my.length * 16 + (my.length && !ids.length ? 10 : 0);
        if (e.matches("[data-pb]") && y > 0) { turn(e); y = 0; }
        const room = H[si] - used - add;
        if (y + hh > room + 2 && (y > 0 || hh > room)) {
          const t = e.querySelector(":scope > table"), line = parseFloat(getComputedStyle(e).lineHeight) || 18;
          if (t && (hh > room - y)) {
            let yy = y, busy = 0; const all = [...t.rows].filter((r) => !r.classList.contains("pgr"));
            all.forEach((r, k) => {
              const rh = r.offsetHeight;
              if (yy + rh > room + 2 && yy > 0 && !busy) { if (k === 0) yy = keep(i); else { turn(r, true, yy); yy = 0; } }
              const span = Math.max(1, ...[...r.cells].map((c) => c.rowSpan || 1)); busy = Math.max(busy - 1, span - 1, 0); yy += rh;
            });
            y = yy; ids.push(...my); used += add; return;
          }
          if (!t && hh > line * 3 && !e.querySelector(".ob")) { const rest = y + hh - room, on = rest <= hh / 2 && els[i + 1]; ids.push(...(on ? my : [])); if (rest < hh || y > 0) { turn(on ? els[i + 1] : e, false, on ? y + hh : y); if (!on) ids.push(...my); y = Math.max(0, rest % H[si]); return; } }
          if (y > 0) y = keep(i);
        }
        ids.push(...my); used += add; y += hh;
        if (e.matches("[data-pa]") && els[i + 1]) { turn(els[i + 1]); y = 0; }
      });
      start.y = y;
    });
    const count = no, key = JSON.stringify([count, flow, plan.map((s) => [s.sec, s.no, s.shown, s.ids, s.breaks.map((b) => [known.findIndex((k) => k.el === block(b.before)), b.tr ? b.before.rowIndex : -1, b.ids, Math.round(b.rest)])]), V.hf, V.notes]);
    if (key === gapKey && old.every((g) => g.isConnected)) { old.forEach((g) => { (g.closest("tr.pgr") || g).style.display = ""; }); plan.forEach((s) => fill(s)); place(); return; }
    gapKey = key; pageCount = count; old.forEach((g) => (g.closest("tr.pgr") || g).remove());
    plan.forEach((s, k) => {
      const sec = root.children[s.sec], S = V.secs[s.sec], last = plan[k + 1], ends = !last || !last.cont;
      if (!s.cont) sec.prepend(hf(s.sec, "h", s.no, true, zhnum(s.shown, S.fmt)));
      let no0 = s.no, sh = s.shown, ids = s.ids, first = !s.cont;
      for (const b of s.breaks) {
        const g = h("div", { class: "pg", contenteditable: "false", "data-z": "" }, h("div", { class: "fill", style: `height:${b.rest}px` }), notes(ids), hf(s.sec, "f", no0, first, zhnum(sh, S.fmt)), h("div", { class: "gapb" }), hf(s.sec, "h", b.no, false, zhnum(b.shown, S.fmt)));
        if (b.tr) {
          const t = b.before.closest("table"), n = Math.max(t.querySelectorAll(":scope > colgroup > col").length, [...b.before.cells].reduce((a, c) => a + c.colSpan, 0)), tr = h("tr", { class: "pgr", contenteditable: "false" }, h("td", { colspan: n }, g));
          b.before.before(tr); g.style.width = S.w + "pt"; const kx = sec.getBoundingClientRect().width / sec.offsetWidth || 1; g.style.left = (sec.getBoundingClientRect().left - tr.getBoundingClientRect().left) / kx + "px";
        } else { b.before.before(g); g.style.margin = `0 -${S.mr}pt 0 -${S.ml}pt`; }
        const inner = [...g.querySelectorAll(":scope > .hd, :scope > .ft, :scope > .fnotes")]; inner.forEach((x) => { x.style.paddingLeft = S.ml + "pt"; x.style.paddingRight = S.mr + "pt"; if (x.classList.contains("fnotes")) { x.style.padding = "4px 0 0"; x.style.margin = `8px ${S.mr}pt 0 ${S.ml}pt`; } });
        no0 = b.no; sh = b.shown; ids = b.ids; first = false;
      }
      if (ends) { sec.append(h("div", { class: "fill", contenteditable: "false", "data-z": "" })); const n = notes([...ids, ...(last ? [] : V.order.filter((x) => x[0] === "e"))]); if (n) { n.classList.add("gap0"); sec.append(n); } sec.append(hf(s.sec, "f", no0, first, zhnum(sh, S.fmt))); }
      fill(s, H[s.sec]);
    });
    root.querySelectorAll(".np").forEach((e) => { e.textContent = pageCount; });
    const nos = V.order; root.querySelectorAll("[data-noteno]").forEach((e) => { const i = e.dataset.id; e.textContent = i ? nos.filter((x) => x[0] === i[0]).indexOf(i) + 1 : ""; });
    place(); footbar();
  }
  function fill(s) { const f = root.children[s.sec] && root.children[s.sec].querySelector(":scope > .fill"); if (f) f.style.height = Math.max(0, (V.secs[s.sec].h - V.secs[s.sec].mt - V.secs[s.sec].mb) * PT - s.y) + "px"; }
  /** Floating pictures that stand at a place of the page, not of the text. */
  function place() {
    if (flow) { root.querySelectorAll("[data-an]").forEach((e) => { e.style.position = "static"; }); return; }
    root.querySelectorAll("[data-an]").forEach((e) => {
      const [hr, hv, vr, vv, w, hh] = e.dataset.an.split(","), sec = e.closest(".sec"), S = V.secs[[...root.children].indexOf(sec)], p = e.closest("p"); if (!p || !S) return;
      const inner = S.w - S.ml - S.mr, page = hr === "page", W = page ? S.w : inner, ml = parseFloat(getComputedStyle(p).marginLeft) / PT || 0;
      let x = hv === "center" ? (W - w) / 2 : hv === "right" || hv === "outside" ? W - w : hv === "left" || hv === "inside" ? 0 : +hv || 0;
      if (page || hr === "leftMargin") x -= S.ml; if (hr === "rightMargin") x += inner; e.style.position = "absolute"; e.style.left = x - ml + "pt";
      let yy = +vv || 0;
      if ((vr === "page" || vr === "margin" || vr === "topMargin") && p.parentElement.hasAttribute("data-box")) {
        let q = p, top = 0; while ((q = q.previousElementSibling)) if (q.classList.contains("pg")) { top = q.offsetTop + q.offsetHeight - q.lastElementChild.offsetHeight; break; }
        const P = vr === "margin" ? S.h - S.mt - S.mb : S.h, base = vr === "margin" ? S.mt : 0;
        yy = (vv === "center" ? (P - hh) / 2 : vv === "bottom" ? P - hh : vv === "top" ? 0 : yy) + base + (top - p.offsetTop) / PT;
      }
      e.style.top = yy + "pt";
    });
  }
  let paging = 0; const later = () => { clearTimeout(paging); paging = setTimeout(() => (comp ? later() : pages()), 350); };

  // ---------------------------------------------------------------- the file
  const look = () => ed.view().then((v) => { v.blocks.forEach((b) => { b.h = b.h.replaceAll('src="media/', `src="/api/edit/${ed.id}/media/`); }); return v; });
  /** Read the file again when nobody types and nothing is on its way. */
  function soon(ms) {
    clearTimeout(syncing);
    syncing = setTimeout(async () => {
      if (dead) return;
      if (Q || comp || ed.busy || locked) return soon(300);
      const at = ed.m.now; let v; try { v = await look(); } catch (e) { return; }
      if (dead) return; if (Q || comp || ed.busy || locked || ed.m.now !== at) return soon(300);
      draw(v);
    }, ms);
  }
  const send = (step) => ed.step({ who: who.get(), ...step }, { quiet: true }).catch(() => { });
  /** A step that is not drawn before the file has it. Letters typed meanwhile wait and come after it. */
  async function hard(step, then, o) {
    flush(); locked++;
    try { await ed.step({ who: who.get(), ...step }, o); if (then) then(); return true; } catch (e) { return false; }
    finally { locked--; if (!locked && waiting) { const t = waiting; waiting = ""; type(t); } }
  }
  function flush() {
    clearTimeout(timer); if (!Q || comp) return; const q = Q; Q = null;
    const ops = q.ops.filter((o) => o[1] || o[2]); if (!ops.length) return;
    send({ do: "text", p: idx(q.p), was: q.was, ops }); if (known.length < 900 || q.p.querySelector("a[href], .fld")) soon(1800);
  }
  function note(p, was, off, del, ins, marks) {
    if (!Q) Q = { p, was, ops: [] };
    const l = Q.ops[Q.ops.length - 1];
    if (l && !marks && !del && off === l[0] + l[2].length) l[2] += ins;
    else if (l && !ins && del && off + del === l[0] + l[2].length && l[2].length >= del) l[2] = l[2].slice(0, -del);
    else if (l && !ins && !l[2] && !l[3] && off + del === l[0]) { l[0] = off; l[1] += del; }
    else Q.ops.push([off, del, ins, ...(marks ? [marks] : [])]);
    clearTimeout(timer); timer = setTimeout(flush, 1200);
    stale(p); if (p.offsetHeight !== p._h) { p._h = p.offsetHeight; later(); } counted();
  }

  // ---------------------------------------------------------------- typing
  const empty = (p) => { if (!text(p) && !p.querySelector("br.e")) p.append(h("br", { class: "e" })); };
  const STY = { b: (v) => ["font-weight", v ? "700" : "400"], i: (v) => ["font-style", v ? "italic" : "normal"], color: (v) => ["color", v || "#000"], hi: (v) => ["background", v ? HI[v] : "none"], size: (v) => ["font-size", v + "pt"], font: (v) => ["font-family", `"${v}"`],
    u: (v) => ["text-decoration-line", v ? "underline" : "none"], s: (v) => ["text-decoration-line", v ? "line-through" : "none"], va: (v) => ["vertical-align", v ? (v === "superscript" ? "super" : "sub") : "baseline"] };
  const HI = { yellow: "#ffff00", green: "#00ff00", cyan: "#00ffff", magenta: "#ff00ff", red: "#ff0000", blue: "#0000ff", darkYellow: "#808000", lightGray: "#c0c0c0" };
  function dress1(e, set) { for (const [k, v] of Object.entries(set)) if (STY[k]) { const [a, b] = STY[k](v); e.style.setProperty(a, b); } }
  function insert(p, o, t, marks) {
    const e = p.querySelector("br.e"); let [n, k] = point(p, o);
    if (n.nodeType !== 3) { const s = h("span", { class: p.dataset.rc || null }), x = document.createTextNode(""); s.append(x); n.insertBefore(s, n.childNodes[k] || null); n = x; k = 0; }
    if (marks) { const src = n.parentElement, s = src.cloneNode(false), rest = n.data.slice(k); n.data = n.data.slice(0, k); dress1(s, marks); src.after(s); if (rest) { const r = src.cloneNode(false); r.append(rest); s.after(r); } n = document.createTextNode(""); s.append(n); k = 0; }
    n.insertData(k, t); if (e) e.remove();
    if (p.querySelector(".tab")) { p.setAttribute("data-tab", ""); tabs(p); }
    getSelection().collapse(n, k + t.length);
  }
  function erase(p, a, b) {
    const [n, k] = point(p, a, true), [m, l] = point(p, b), r = document.createRange(); r.setStart(n, k); r.setEnd(m, l);
    if (b - a === 1 || !r.toString().replaceAll(ZW, "")) p.querySelectorAll("[data-c]").forEach((x) => { const o = offsetOf(p, x.parentNode, [...x.parentNode.childNodes].indexOf(x)); if (o >= a && o < b) r.setStartBefore(x), r.collapsed && r.setEndAfter(x); });
    if (text(p).slice(a, b) !== "") {                                  // letter by letter where things are not text: what the browser takes for a range must not take more
      let left = b - a, at = a;
      const nodes = []; (function w(x) { for (const c of x.childNodes) if (c.nodeType === 3) nodes.push(c); else if (!skip(c)) { if (code(c)) nodes.push(c); else w(c); } })(p);
      let pos = 0;
      for (const c of nodes) {
        const s = c.nodeType === 3 ? c.data : "", len = c.nodeType === 3 ? s.replaceAll(ZW, "").length : 1, from = Math.max(at, pos), to = Math.min(b, pos + len);
        if (from < to && left) { if (c.nodeType !== 3) c.remove(); else { let j = 0, keep = ""; for (const ch of s) { if (ch === ZW) { keep += ch; continue; } for (let u = 0; u < ch.length; u++) { if (pos + j < from || pos + j >= to) keep += ch[u]; j++; } } c.data = keep; } }
        pos += len;
      }
    }
    empty(p); if (p.querySelector(".tab")) tabs(p);
    select(p, a);
  }
  function type(t) {
    if (locked) { waiting += t; return; }
    const s = sel(); if (!s) return;
    if (!s.flat && s.i !== s.j) return cutRange(s, t);
    if (Q && Q.p !== s.a.p) flush();
    const p = s.a.p, was = Q ? Q.was : text(p), m = pend; pend = null;
    if (!s.flat) { erase(p, s.a.o, s.b.o); }
    insert(p, s.a.o, t, m); note(p, was, s.a.o, s.flat ? 0 : s.b.o - s.a.o, t, m); see();
  }
  /** Delete over several paragraphs. Drawn at once when they stand side by side, else after the file did it. */
  function cutRange(s, ins) {
    flush();
    const { a, b, i, j } = s, all = ps(), step = { do: "del", a: [i, a.o], b: [j, b.o], ins: ins || "" };
    const near_ = !V.track && a.p.parentElement === b.p.parentElement && all.slice(i, j).every((p) => p.parentElement === a.p.parentElement && !p.hasAttribute("data-sect"));
    if (!near_ || j - i > 40) return hard(step, () => caret(i, a.o + (ins || "").length));
    const own = all.slice(i + 1, j); send(step);
    erase(a.p, a.o, text(a.p).length); erase(b.p, 0, b.o); own.forEach(drop); glue(a.p, b.p, a.o); if (ins) insert(ps()[i], a.o, ins); stale(ps()[i]); later(); soon(60); see();
  }
  const drop = (p) => { const k = known.findIndex((x) => x.el === p); if (k >= 0) known.splice(k, 1); else stale(p); p.remove(); PS = null; };
  function glue(a, b, at) {
    if (!text(a)) { drop(a); stale(b); select(b, 0); return b; }
    b.querySelectorAll("br.e").forEach((e) => e.remove()); a.querySelectorAll("br.e").forEach((e) => e.remove());
    while (b.firstChild) a.append(b.firstChild); drop(b); stale(a); empty(a); select(a, at); return a;
  }
  function enter() {
    if (locked) return;
    let s = sel(); if (!s) return;
    if (!s.flat) { if (s.i !== s.j) return hard({ do: "del", a: [s.i, s.a.o], b: [s.j, s.b.o] }, () => { caret(s.i, s.a.o); enter(); }); const was = Q ? Q.was : text(s.a.p); if (Q && Q.p !== s.a.p) flush(); erase(s.a.p, s.a.o, s.b.o); note(s.a.p, was, s.a.o, s.b.o - s.a.o, ""); s = sel(); }
    flush();
    const p = s.a.p, o = s.a.o, t = text(p), i = s.i;
    if (!t && p.dataset.li) return hard({ do: "para", ps: [i], set: +p.dataset.lv ? { level: -1 } : { list: "none" } }, () => caret(i, 0));
    if (V.track || p.hasAttribute("data-sect")) return hard({ do: "split", p: i, at: o, was: t }, () => caret(i + 1, 0));
    send({ do: "split", p: i, at: o, was: t });
    const q = p.cloneNode(false), [n, k] = point(p, o), r = document.createRange(); r.setStart(n, k); r.setEnd(p, p.childNodes.length);
    q.append(r.extractContents()); q.removeAttribute("data-pb"); p.after(q); [p, q].forEach((x) => { x.querySelectorAll("span:empty:not([data-c])").forEach((e) => e.remove()); if (text(x)) x.querySelectorAll("br.e").forEach((e) => e.remove()); empty(x); });
    const last = p.querySelector("span[class]:last-of-type"); if (o === t.length && last && !last.dataset.c) q.dataset.rc = last.className;
    const kn = known.findIndex((x) => x.el === p); if (kn >= 0) { known[kn].stale = true; known.splice(kn + 1, 0, { h: "", el: q, s: known[kn].s, stale: true }); } else stale(p);
    PS = null; select(q, 0); see(); later(); soon(60);
  }
  function del(e) {
    if (locked) return;
    const s = sel(), back = /Backward/.test(e.inputType); if (!s) return;
    if (!s.flat) { if (s.i !== s.j) return cutRange(s, ""); return cut1(s.a.p, s.a.o, s.b.o); }
    const p = s.a.p, o = s.a.o, t = text(p), all = ps();
    if (back && o === 0) {
      if (p.dataset.li) return hard({ do: "para", ps: [s.i], set: { list: "none" } }, () => caret(s.i, 0));
      if (+p.dataset.in > 0) return hard({ do: "para", ps: [s.i], set: { level: -1 } }, () => caret(s.i, 0));
    }
    if ((back && o === 0) || (!back && o === t.length)) {
      const a = back ? all[s.i - 1] : p, b = back ? p : all[s.i + 1]; if (!a || !b) return;
      const at = text(a).length;
      if (a.parentElement !== b.parentElement) { if (back) select(a, at); return; }
      if (a.hasAttribute("data-pa") && text(a).endsWith("\f")) return cutRange({ a: { p: a, o: at - 1 }, b: { p: b, o: 0 }, i: idx(a), j: idx(b) }, "");
      let n = a.nextElementSibling; while (n && n !== b && n.classList.contains("pg")) n = n.nextElementSibling;
      if (n !== b) return;                                              // a table stands between them
      return cutRange({ a: { p: a, o: at }, b: { p: b, o: 0 }, i: idx(a), j: idx(b) }, "");
    }
    let a = o, b = o;
    if (/Word/.test(e.inputType)) { const m = back ? /(?:[\p{L}\p{N}_]+|[^\p{L}\p{N}_\s]+)?\s*$/u.exec(t.slice(0, o)) : /^\s*(?:[\p{L}\p{N}_]+|[^\p{L}\p{N}_\s]+)?/u.exec(t.slice(o)); const n = Math.max(1, /[\u3400-\u9fff]/.test(m[0]) ? Math.min(2, m[0].length) : m[0].length); if (back) a = o - n; else b = o + n; }
    else if (/Line/.test(e.inputType)) { const r = e.getTargetRanges()[0], x = r && near(back ? r.startContainer : r.endContainer, back ? r.startOffset : r.endOffset); const z = x && x.p === p ? x.o : back ? 0 : t.length; if (back) a = z; else b = z; }
    else { const g = [...new Intl.Segmenter().segment(back ? t.slice(Math.max(0, o - 24), o) : t.slice(o, o + 24))], n = g[back ? g.length - 1 : 0].segment.length; if (back) a = o - n; else b = o + n; }
    cut1(p, a, b);
  }
  function cut1(p, a, b) { if (Q && Q.p !== p) flush(); const was = Q ? Q.was : text(p); erase(p, a, b); note(p, was, a, b - a, ""); see(); }

  root.addEventListener("beforeinput", (e) => {
    const t = e.inputType;
    if (e.isComposing || /Composition/.test(t)) { if (locked) e.preventDefault(); return; }
    e.preventDefault();
    if (t === "insertText") type(e.data || ""); else if (t === "insertReplacementText") { const r = e.getTargetRanges()[0], a = r && near(r.startContainer, r.startOffset), b = r && near(r.endContainer, r.endOffset); if (a && b && a.p === b.p) { select(a.p, a.o, b.p, b.o); type(e.data || (e.dataTransfer && e.dataTransfer.getData("text/plain")) || ""); } }
    else if (t === "insertParagraph") enter(); else if (t === "insertLineBreak") type2("\n"); else if (/^delete/.test(t)) { if (t === "deleteByCut" || t === "deleteByDrag") return; del(e); }
    else if (t === "formatBold") toggle("b"); else if (t === "formatItalic") toggle("i"); else if (t === "formatUnderline") toggle("u"); else if (t === "historyUndo") undo(-1); else if (t === "historyRedo") undo(1);
  });
  /** A tab or a line break: a thing in the string, not a letter. */
  function type2(ch) {
    if (locked) return;
    let s = sel(); if (!s) return; if (s.i !== s.j) return cutRange(s, ch); if (Q && Q.p !== s.a.p) flush();
    const p = s.a.p, was = Q ? Q.was : text(p); if (!s.flat) erase(p, s.a.o, s.b.o);
    const [n, k] = point(p, s.a.o), e = ch === "\t" ? h("span", { "data-c": 9, class: "tab", contenteditable: "false" }) : h("br", { "data-c": 10 }), z = document.createTextNode(ZW), filler = p.querySelector("br.e");
    if (n.nodeType === 3) { const r = n.splitText(k); n.after(e, z); if (!r.data) r.remove(); } else { n.insertBefore(e, n.childNodes[k] || null); e.after(z); }
    if (ch === "\t") { p.setAttribute("data-tab", ""); if (filler) filler.remove(); tabs(p); } else if (s.a.o + 1 === text(p).length && !filler) p.append(h("br", { class: "e" }));
    getSelection().collapse(z, 1); note(p, was, s.a.o, s.flat ? 0 : s.b.o - s.a.o, ch); see();
  }
  // Chinese and other input methods: the browser writes, we look at what it wrote when the word is chosen
  root.addEventListener("compositionstart", () => {
    const s = sel(); if (!s) return; if (s.i !== s.j) { cutRange(s, ""); }
    const p = (sel() || s).a.p; if (Q && Q.p !== p) flush(); comp = { p, was: Q ? Q.was : text(p), t: text(p) }; clearTimeout(timer);
  });
  root.addEventListener("compositionend", () => {
    const c = comp; if (!c) return;
    setTimeout(() => {
      comp = null; if (!c.p.isConnected) return soon(0);
      const s = sel(), o = s && s.a.p === c.p ? s.a.o : null, now = text(c.p), old = c.t;
      for (const n of [...c.p.childNodes]) if (n.nodeType === 3 && n.data.replaceAll(ZW, "")) { const w = h("span", { class: c.p.dataset.rc || null }); n.before(w); w.append(n); }
      if (now) c.p.querySelectorAll("br.e, br:not([data-c])").forEach((b) => { if (!b.dataset.c && !(b === c.p.lastChild && now.endsWith("\n"))) b.remove(); }); else empty(c.p);
      if (now !== old) {
        let a = 0, z = 0; const most = Math.min(old.length, now.length, o == null ? 1e9 : o);
        while (a < most && old[a] === now[a]) a++; while (z < Math.min(old.length, now.length) - a && old[old.length - 1 - z] === now[now.length - 1 - z]) z++;
        const m = pend; pend = null; if (m) soon(1400);
        note(c.p, c.was, a, old.length - z - a, now.slice(a, now.length - z), m);
      }
      if (o != null) select(c.p, o); if (Q) { clearTimeout(timer); timer = setTimeout(flush, 1200); }
    }, 0);
  });
  root.addEventListener("focusout", () => setTimeout(flush, 300));       // not at once: the bar is drawn new while it saves, and the button he presses would be gone

  // ---------------------------------------------------------------- copy and paste
  const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  function clip() {
    const s = sel(); if (!s || s.flat) return null;
    const all = ps(); let html = "", plain = [], cell = null, tr = null, tbl = null, list = "";
    const close = () => { if (cell) html += "</td>"; if (tr) html += "</tr>"; if (tbl) html += "</table>"; cell = tr = tbl = null; };
    for (let i = s.i; i <= s.j; i++) {
      const p = all[i], a = i === s.i ? s.a.o : 0, b = i === s.j ? s.b.o : text(p).length, t = text(p).slice(a, b), td = p.closest("td"), many = s.i !== s.j;
      if (td !== cell) {
        if (list) { html += `</${list}>`; list = ""; }
        const r = td && td.parentElement, q = td && td.closest("table"); if (q !== tbl) { close(); if (q) html += '<table border="1" style="border-collapse:collapse">'; tbl = q; } else if (cell) html += "</td>";
        if (td && td.hidden) { cell = td; html += "<td hidden>"; continue; }
        if (td) { if (r !== tr) { if (tr) html += "</tr>"; html += "<tr>"; tr = r; plain.push(""); } else if (plain.length) plain[plain.length - 1] += "\t"; html += `<td${td.colSpan > 1 ? ` colspan="${td.colSpan}"` : ""}${td.rowSpan > 1 ? ` rowspan="${td.rowSpan}"` : ""}>`; }
        cell = td;
      }
      if (cell && plain.length) plain[plain.length - 1] += t.replace(/[\n\f\ufffc]/g, " "); else plain.push(t.replace(/[\f\ufffc]/g, ""));
      const li = many && p.dataset.li ? (p.dataset.li === "bullet" ? "ul" : "ol") : "", inner = runsOf(p, a, b), l = +p.dataset.l;
      if (li !== list) { if (list) html += `</${list}>`; if (li) html += `<${li}>`; list = li; }
      html += !many ? inner : li ? `<li data-lv="${p.dataset.lv}">${inner}</li>` : l ? `<h${Math.min(l, 6)}>${inner}</h${Math.min(l, 6)}>` : `<p>${inner}</p>`;
    }
    if (list) html += `</${list}>`; close();
    return { html: "<meta charset=utf-8>" + html, text: plain.join("\n") };
  }
  function runsOf(p, a, b) {
    let n = 0, s = "";
    (function w(x) {
      for (const c of x.childNodes) {
        if (c.nodeType === 3) {
          const d = c.data.replaceAll(ZW, ""), t = d.slice(Math.max(0, a - n), Math.max(0, b - n)); n += d.length; if (!t) continue;
          const g = getComputedStyle(c.parentElement), base = getComputedStyle(p); let v = esc(t); const st = [];
          if (g.color !== base.color) st.push("color:" + g.color); if (g.fontSize !== base.fontSize && !/super|sub/.test(g.verticalAlign)) st.push("font-size:" + g.fontSize); if (st.length) v = `<span style="${st.join(";")}">${v}</span>`;
          if (+g.fontWeight >= 600 && !(+base.fontWeight >= 600)) v = `<b>${v}</b>`; if (g.fontStyle === "italic") v = `<i>${v}</i>`; if (/underline/.test(g.textDecorationLine) && !c.parentElement.closest("a, ins")) v = `<u>${v}</u>`; if (/line-through/.test(g.textDecorationLine)) v = `<s>${v}</s>`;
          if (g.verticalAlign === "super") v = `<sup>${v}</sup>`; if (g.verticalAlign === "sub") v = `<sub>${v}</sub>`; const k = c.parentElement.closest("a[href]"); if (k && k.getAttribute("href")) v = `<a href="${esc(k.href)}">${v}</a>`; s += v;
        } else if (!skip(c)) { const k = code(c); if (k) { if (n >= a && n < b) s += k === "\t" ? "&#9;" : k === "\n" ? "<br>" : ""; n++; } else w(c); }
      }
    })(p); return s;
  }
  root.addEventListener("copy", (e) => { const c = clip(); if (!c) return; e.preventDefault(); e.clipboardData.setData("text/html", c.html); e.clipboardData.setData("text/plain", c.text); });
  root.addEventListener("cut", (e) => { const c = clip(), s = sel(); if (!c) return; e.preventDefault(); e.clipboardData.setData("text/html", c.html); e.clipboardData.setData("text/plain", c.text); if (s.i === s.j) cut1(s.a.p, s.a.o, s.b.o); else cutRange(s, ""); });
  /** The clipboard of Word, a browser or a spreadsheet as blocks: words with bold and links, headings, lists, tables. Fonts and colours are left behind. */
  function blocksOf(html) {
    const doc = new DOMParser().parseFromString(html.replace(/<!\[if !supportLists\]>[\s\S]*?<!\[endif\]>/g, '<span class="bul"></span>'), "text/html"), out_ = []; let cur = null, pics = 0;
    const flushB = () => { if (cur && (cur.runs.some((r) => r.t.trim()) || cur.keep)) { while (cur.runs.length && !cur.runs[cur.runs.length - 1].t.trim()) cur.runs.pop(); if (cur.runs.length) cur.runs[cur.runs.length - 1].t = cur.runs[cur.runs.length - 1].t.replace(/\s+$/, ""); delete cur.keep; out_.push(cur); } cur = null; };
    const start = (o) => { flushB(); cur = { runs: [], ...o }; };
    const walk = (n, f, li) => {
      for (const c of n.childNodes) {
        if (c.nodeType === 3) {
          let t = f.pre ? c.data : c.data.replace(/[ \t\r\n]+/g, " "); if (!f.pre && (!cur || !cur.runs.length)) t = t.replace(/^ /, ""); if (!t) continue; if (!cur) { if (!t.trim()) continue; start({}); }
          const { pre, ...k } = f, l = cur.runs[cur.runs.length - 1]; if (l && JSON.stringify({ ...l, t: "" }) === JSON.stringify({ t: "", ...k })) l.t += t; else cur.runs.push({ t, ...k }); continue;
        }
        if (c.nodeType !== 1) continue;
        const tag = c.tagName.toLowerCase(), st = c.style || {}, ms = c.getAttribute("style") || "";
        if (/^(style|script|title|meta|link|head|o:p|xml|template)$/.test(tag) && !c.textContent.trim() || /^(style|script|title|xml|template)$/.test(tag) || /mso-list:\s*Ignore|display:\s*none/i.test(ms) || c.hidden || c.classList.contains("bul")) continue;
        if (tag === "img") { pics++; continue; }
        if (tag === "br") { if (cur) cur.runs.push({ t: "\n" }); continue; }
        if (tag === "table") {
          flushB(); const rows = []; const open = [];
          for (const r of c.rows) { const row = []; let k = 0; const put = () => { while (open[k] > 0) { open[k]--; row[k++] = { t: "" }; } }; for (const d of r.cells) { put(); const t = [...d.childNodes].length ? words(d) : ""; for (let u = 0; u < d.colSpan; u++) { row[k] = u ? { t: "" } : { t, b: d.tagName === "TH" || !!d.querySelector("b,strong") && d.textContent.trim() === [...d.querySelectorAll("b,strong")].map((x) => x.textContent).join("").trim() }; if (d.rowSpan > 1) open[k] = d.rowSpan - 1; k++; } } put(); rows.push(row); }
          if (rows.length) out_.push({ rows }); continue;
        }
        const g = { ...f }; if (/^(b|strong)$/.test(tag) || +st.fontWeight >= 600 || st.fontWeight === "bold") g.b = true; if (st.fontWeight === "normal" || st.fontWeight === "400") delete g.b; if (/^(i|em)$/.test(tag) || st.fontStyle === "italic") g.i = true; if (tag === "u" || (/underline/.test(st.textDecoration) && tag !== "a")) g.u = true; if (/^(s|strike|del)$/.test(tag)) g.s = true;
        if (tag === "sup") g.va = "superscript"; if (tag === "sub") g.va = "subscript"; if (tag === "a" && /^(https?:|mailto:)/.test(c.getAttribute("href") || "")) { g.href = c.getAttribute("href"); delete g.u; } if (tag === "pre" || /pre/.test(st.whiteSpace)) g.pre = true;
        const hd = /^h([1-6])$/.exec(tag), mso = /mso-list:\s*l\d+\s+level(\d)/i.exec(ms);
        if (hd) { start({ h: +hd[1] }); delete g.b; walk(c, g, li); flushB(); } else if (tag === "ul" || tag === "ol") { const lv = li ? li.lv + 1 : 0; walk(c, g, { k: tag === "ul" ? "bullet" : "number", lv }); flushB(); }
        else if (tag === "li") { start({ li: li ? li.k : "bullet", lv: +(c.dataset.lv || (li ? li.lv : 0)) }); walk(c, g, li); flushB(); }
        else if (/^(p|div|section|article|blockquote|pre|dt|dd|address|figure|header|footer|main)$/.test(tag)) { if (/^(p|pre)$/.test(tag) || cur) { if (!(li && cur && !cur.runs.length)) start({ ...(mso ? { li: /[\d一二三四五六七八九十a-zA-Z]/.test(c.dataset.mark || "") ? "number" : "bullet", lv: +mso[1] - 1 } : {}), keep: tag === "p" && !li }); } if (st.textAlign === "center" && cur) cur.align = "center"; walk(c, g, li); flushB(); }
        else walk(c, g, li);
      }
    };
    const words = (d) => { const k = cur, o = out_.length; cur = null; walk(d, {}, null); flushB(); const t = out_.splice(o).map((b) => (b.runs ? b.runs.map((r) => r.t).join("") : b.rows.map((r) => r.map((x) => x.t).join(" ")).join("\n"))).join("\n"); cur = k; return t; };
    // the bullet Word writes says if it is a number; it is gone by now, so it is read before
    let m; const rx = /<p[^>]*mso-list:[^>]*>([\s\S]*?)<\/p>/gi, marks = []; while ((m = rx.exec(html))) marks.push((/<!\[if !supportLists\]>([\s\S]*?)<!\[endif\]>/.exec(m[1]) || ["", ""])[1].replace(/<[^>]+>|&nbsp;|\s/g, ""));
    doc.querySelectorAll('p[style*="mso-list"]').forEach((p, i) => { p.dataset.mark = /^[·•§ØüoØ-]$/.test(marks[i] || "") ? "" : marks[i] || ""; });
    walk(doc.body, {}, null); flushB(); return { blocks: out_, pics };
  }
  function paste(dt) {
    const html = dt.getData("text/html"), plain = dt.getData("text/plain"), file = [...dt.files].find((f) => f.type.startsWith("image/")), s = sel(); if (!s) return;
    if (file && !plain.trim()) return addPic(file);
    let got = html ? blocksOf(html) : { blocks: [], pics: 0 };
    if (!got.blocks.length && plain) got.blocks = plain.replace(/\r\n?/g, "\n").replace(/\n$/, "").split("\n").map((t) => ({ runs: [{ t }] }));
    if (!got.blocks.length) { if (got.pics) toast(L("图片没有跟着过来，请单独复制那张图再粘贴", "The picture did not come along: copy it alone and paste it"), true); return; }
    if (got.pics) toast(L("文字粘贴好了，图片没有跟着过来：请单独复制图片再粘贴", "The text is in. Pictures did not come along: copy each one alone"), true);
    const b = got.blocks[0];
    if (got.blocks.length === 1 && b.runs && !b.h && !b.li && b.runs.length === 1 && Object.keys(b.runs[0]).length === 1 && !/[\n\t]/.test(b.runs[0].t)) return type(b.runs[0].t);
    const n = ps().length, end = text(s.b.p).length - s.b.o, left = n - s.j;
    hard({ do: "paste", at: [s.i, s.a.o], to: s.flat ? null : [s.j, s.b.o], blocks: got.blocks }, () => { const all = ps(), i = Math.max(0, all.length - left); caret(i, Math.max(0, text(all[i]).length - end)); });
  }
  let plainOnly = false;
  root.addEventListener("paste", (e) => { e.preventDefault(); if (plainOnly) { plainOnly = false; const t = e.clipboardData.getData("text/plain"); return paste({ getData: (k) => (k === "text/plain" ? t : ""), files: [] }); } paste(e.clipboardData); });
  root.addEventListener("dragstart", (e) => e.preventDefault());
  root.addEventListener("dragover", (e) => { if ([...e.dataTransfer.items].some((i) => i.type.startsWith("image/"))) e.preventDefault(); });
  root.addEventListener("drop", (e) => { e.preventDefault(); const f = [...e.dataTransfer.files].find((x) => x.type.startsWith("image/")); if (!f) return; const r = document.caretRangeFromPoint && document.caretRangeFromPoint(e.clientX, e.clientY); if (r) getSelection().collapse(r.startContainer, r.startOffset); addPic(f); });

  // ---------------------------------------------------------------- format
  const spots = (s) => { const all = ps(), r = []; for (let i = s.i; i <= s.j; i++) { const a = i === s.i ? s.a.o : 0, b = i === s.j ? s.b.o : text(all[i]).length; if (b > a) r.push([i, a, b]); } return r; };
  function mark(set, s = sel()) {
    if (!s || locked) return;
    if (s.flat) { root.focus({ preventScroll: true }); select(ps()[s.i], s.a.o); keepSel = sel(); pend = { ...(pend || {}), ...set }; state(); return; }
    flush(); const r = spots(s); if (!r.length) return; send({ do: "mark", r, set });
    const all = ps();
    if (!set.clear) for (const [i, a, b] of r) {
      const p = all[i]; let n = 0; const ts = []; (function w(x) { for (const c of x.childNodes) if (c.nodeType === 3) ts.push(c); else if (!skip(c)) { if (code(c)) ts.push(c); else w(c); } })(p);
      for (let c of ts) { if (c.nodeType !== 3) { n++; continue; } const l = c.data.replaceAll(ZW, "").length, x = Math.max(a - n, 0), y = Math.min(b - n, l); n += l; if (x >= y) continue; if (y < l) c.splitText(y); if (x) c = c.splitText(x); const w = h("span", { class: c.parentElement === p ? p.dataset.rc : null }); c.before(w); w.append(c); dress1(w, set); }
      stale(p);
    }
    select(all[s.i], s.a.o, all[s.j], s.b.o); state(); soon(60); later();
  }
  const toggle = (k) => mark({ [k]: !now()[k] });
  const para = (set) => { const s = sel(); if (!s) return; const to = s.open && s.j > s.i ? s.j - 1 : s.j, list = []; for (let i = s.i; i <= to; i++) list.push(i); return hard({ do: "para", ps: list, set }, () => { root.focus({ preventScroll: true }); caret(s.i, s.a.o, s.flat ? null : s.j, s.b.o); }); };
  /** How the letters at the caret look. */
  function now() {
    const s = sel(); if (!s) return {};
    const [n] = point(s.a.p, s.flat ? s.a.o : s.a.o + 1), e = n.nodeType === 3 ? n.parentElement : n, g = getComputedStyle(e), li = s.a.p.dataset.li || "", line = (k) => { for (let x = e; x && x !== s.a.p; x = x.parentElement) if (getComputedStyle(x).textDecorationLine.includes(k) && !/^(INS|DEL)$/.test(x.tagName)) return true; return false; };
    return { b: +g.fontWeight >= 600, i: g.fontStyle === "italic", u: line("underline"), s: line("line-through"), color: g.color, size: Math.round(parseFloat(g.fontSize) / PT * 2) / 2, font: g.fontFamily.split(",")[0].replace(/["']/g, ""),
      style: s.a.p.dataset.s || "", align: { start: "left" }[getComputedStyle(s.a.p).textAlign] || getComputedStyle(s.a.p).textAlign, li, table: !!s.a.p.closest("td"), ...(pend || {}) };
  }

  // ---------------------------------------------------------------- the bar
  const I = { bold: "<b style='font-size:15px'>B</b>", it: "<i style='font:italic 15px Georgia,serif'>I</i>", un: "<u style='font-size:15px'>U</u>", st: "<s style='font-size:14px'>S</s>", left: svg('<path d="M2 3h12M2 6.3h8M2 9.6h12M2 13h8"/>'), center: svg('<path d="M2 3h12M4 6.3h8M2 9.6h12M4 13h8"/>'), right: svg('<path d="M2 3h12M6 6.3h8M2 9.6h12M6 13h8"/>'), justify: svg('<path d="M2 3h12M2 6.3h12M2 9.6h12M2 13h12"/>'),
    bul: svg('<path d="M6 4h8M6 8h8M6 12h8"/><circle cx="2.7" cy="4" r=".9"/><circle cx="2.7" cy="8" r=".9"/><circle cx="2.7" cy="12" r=".9"/>'), num: svg('<path d="M7 4h7M7 8h7M7 12h7M2 3l1-.6V6M2 9.4c.3-.8 1.7-.7 1.6.1C3.500 10.200 2 10.800 2 11.700h1.700"/>'), out: svg('<path d="M2 3h12M7 6.300h7M7 9.600h7M2 13h12M4.500 6L2.500 8l2 2"/>'), in: svg('<path d="M2 3h12M7 6.300h7M7 9.600h7M2 13h12M2.500 6l2 2-2 2"/>'), line: svg('<path d="M7 3.500h7M7 8h7M7 12.500h7M3 3v10M1.500 4.500L3 3l1.500 1.500M1.500 11.500L3 13l1.500-1.500"/>'),
    plus: svg('<path d="M8 3v10M3 8h10"/>'), find: svg('<circle cx="7" cy="7" r="4.200"/><path d="M10.200 10.200L14 14"/>'), toc: svg('<path d="M2 3h12M5 6.300h9M5 9.600h9M2 13h12"/>'), rev: svg('<path d="M3 13l.6-2.600 7-7 2 2-7 7L3 13zM9 13h5"/>'), hi: svg('<path d="M4 10l5.500-6.500 3 2.500L7 12.500H4.500L4 10zM2 14.500h12"/>'), clear: svg('<path d="M4 3h9M8.500 3L7 9M3 13l4-4M3 9l4 4"/>'), ai: svg('<path d="M8 2l1.400 4.100L13.500 7.500 9.400 8.900 8 13 6.600 8.900 2.500 7.500l4.100-1.400L8 2z"/>'), note: svg('<path d="M2.500 3h11v7.500H8L5 13.500v-3H2.500z"/>') };
  const b = (icon, title, onclick, o) => { const n = h("button", { type: "button", class: "wd-b", title, "aria-label": title, html: icon, onclick, ...(o || {}) }); n.onmousedown = (e) => e.preventDefault(); return n; };
  let popped = null;
  function pop(at, ...kids) {
    unpop(); const n = h("div", { class: "wd-pop", role: "menu" }, kids.flat(5).filter(Boolean)); document.body.append(n); popped = n; n._at = at; at.setAttribute("aria-expanded", "true");
    const r = at.getBoundingClientRect(), w = n.offsetWidth; n.style.left = Math.max(8, Math.min(r.left, innerWidth - w - 8)) + "px"; n.style.top = Math.min(r.bottom + 4, innerHeight - n.offsetHeight - 8) + "px";
    n.onmousedown = (e) => { if (!/INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) e.preventDefault(); };
    n.onkeydown = (e) => { const f = [...n.querySelectorAll("button,input")], i = f.indexOf(document.activeElement); if (e.key === "Escape") { unpop(); root.focus(); } else if (/Arrow(Down|Right)/.test(e.key) && e.target.tagName !== "INPUT") { e.preventDefault(); (f[i + 1] || f[0]).focus(); } else if (/Arrow(Up|Left)/.test(e.key) && e.target.tagName !== "INPUT") { e.preventDefault(); (f[i - 1] || f[f.length - 1]).focus(); } };
    return n;
  }
  function unpop() { if (popped) { popped._at.removeAttribute("aria-expanded"); popped.remove(); popped = null; } }
  const item = (t, fn, key) => h("button", { type: "button", class: "it", role: "menuitem", onclick: () => { unpop(); fn(); } }, t, key ? h("small", {}, key) : null);
  addEventListener("pointerdown", out_, true); function out_(e) { if (popped && !popped.contains(e.target) && !popped._at.contains(e.target)) unpop(); }
  const menu = (icon, title, make, o) => { const n = b(icon, title, () => (popped && popped._at === n ? unpop() : pop(n, make())), { "aria-haspopup": "menu", ...(o || {}) }); return n; };
  const COL = ["#000000", "#595959", "#A6A6A6", "#C00000", "#E36C09", "#BF9000", "#2F7D4F", "#1F5FAE", "#7030A0", "#FFFFFF", "#D9D9D9", "#FF0000", "#FFC000", "#92D050", "#00B0F0", "#0070C0"];
  const FONTS = ["宋体", "黑体", "微软雅黑", "等线", "仿宋", "楷体", "Times New Roman", "Arial", "Calibri", "Segoe UI"];
  const T = {};
  function toolbar() {
    T.style = h("select", { class: "style", title: L("样式", "Style"), "aria-label": L("样式", "Style"), onchange: () => para({ style: T.style.value }) });
    T.font = h("select", { class: "font", title: L("字体", "Font"), "aria-label": L("字体", "Font"), onchange: () => mark({ font: T.font.value }, keepSel) });
    T.size = h("input", { class: "size", inputmode: "decimal", list: "wd-sizes", title: L("字号", "Size"), "aria-label": L("字号", "Size"), onchange: () => { const v = parseFloat(T.size.value); if (v > 0) mark({ size: v }, keepSel); }, onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); T.size.blur(); } } });
    T.b = b(I.bold, L("加粗 Ctrl+B", "Bold Ctrl+B"), () => toggle("b")); T.i = b(I.it, L("斜体 Ctrl+I", "Italic Ctrl+I"), () => toggle("i")); T.u = b(I.un, L("下划线 Ctrl+U", "Underline Ctrl+U"), () => toggle("u")); T.s = b(I.st, L("删除线", "Strikethrough"), () => toggle("s"));
    const swatch = (list, fn, none) => [h("div", { class: "sw" }, list.map(([c, v, n]) => h("button", { type: "button", style: "background:" + c, title: n || c, "aria-label": n || c, onclick: () => { unpop(); fn(v); } }))), item(none, () => fn(null))];
    T.color = menu('<span class="col"><b style="font-size:14px">A</b><i class="ink" style="background:#C00000"></i></span>', L("文字颜色", "Text colour"), () => [...swatch(COL.map((c) => [c, c]), (v) => mark({ color: v }, keepSel), L("自动", "Automatic"))]);
    const hin = { yellow: L("黄", "Yellow"), green: L("绿", "Green"), cyan: L("青", "Cyan"), magenta: L("品红", "Magenta"), red: L("红", "Red"), blue: L("蓝", "Blue"), darkYellow: L("暗黄", "Dark yellow"), lightGray: L("灰", "Grey") };
    T.hi = menu(I.hi, L("突出显示", "Highlight"), () => swatch(Object.entries(HI).map(([k, c]) => [c, k, hin[k]]), (v) => mark({ hi: v }, keepSel), L("去掉", "None")));
    const al = (k, z, n, key) => (T[k] = b(I[k], L(z, n) + " " + key, () => para({ align: k })));
    T.bullet = b(I.bul, L("项目符号", "Bullets"), () => para({ list: now().li === "bullet" ? "none" : "bullet" })); T.number = b(I.num, L("编号", "Numbering"), () => para({ list: now().li === "number" ? "none" : "number" }));
    const sep = () => h("span", { class: "sep" });
    T.table = h("div", { class: "wd-tbar", hidden: true }, h("b", {}, L("表格", "Table")), [["above", "上面加行", "Row above"], ["below", "下面加行", "Row below"], ["left", "左边加列", "Column left"], ["right", "右边加列", "Column right"], ["rowdel", "删行", "Delete row"], ["coldel", "删列", "Delete column"], ["merge", "合并格子", "Merge"], ["unmerge", "拆开格子", "Split"]].map(([k, z, n]) => b(L(z, n), L(z, n), () => table(k))), menu(L("底色", "Fill"), L("格子底色", "Cell colour"), () => swatch(["#F2F2F2", "#DDEBF7", "#E2EFDA", "#FFF2CC", "#FCE4D6", "#D9E2F3", "#1F4E79", "#C00000"].map((c) => [c, c]), (v) => table("fill", { color: v }), L("没有", "None"))), b(L("删除表格", "Delete table"), L("删除表格", "Delete table"), () => table("del")));
    const mod = /Mac/.test(navigator.platform) ? "⌘" : "Ctrl+";
    T.track = b(I.rev, L("修改和批注", "Changes and comments"), () => changes());
    bar.replaceChildren(h("div", { class: "wd-line" }, b(I.toc, L("大纲", "Outline"), () => { if (phone()) return tocSide(); out.hidden = !out.hidden; outline(); }), T.style, T.font, T.size, sep(), T.b, T.i, T.u, T.s, T.color, T.hi, b(I.clear, L("清除格式", "Clear format"), () => mark({ clear: true })), sep(),
      al("left", "左对齐", "Left", "Ctrl+L"), al("center", "居中", "Centre", "Ctrl+E"), al("right", "右对齐", "Right", "Ctrl+R"), al("justify", "两端对齐", "Justify", "Ctrl+J"), T.bullet, T.number, b(I.out, L("减少缩进", "Less indent"), () => para({ level: -1 })), b(I.in, L("增加缩进", "More indent"), () => para({ level: 1 })),
      menu(I.line, L("行距和段落", "Line and paragraph spacing"), () => [[1, 1.15, 1.25, 1.5, 2, 3].map((v) => item(L(`${v} 倍行距`, `Line spacing ${v}`), () => para({ line: v }))), item(L("首行缩进两个字", "Indent the first line"), () => para({ first: 2 })), item(L("去掉首行缩进", "No first line indent"), () => para({ first: 0 })), item(L("段前加一点空", "Space before"), () => para({ before: 12 })), item(L("段后加一点空", "Space after"), () => para({ after: 8 })), item(L("段前段后不留空", "No space before and after"), () => para({ before: 0, after: 0 }))]), sep(),
      menu(`${I.plus}<span>${L("插入", "Insert")}</span>`, L("插入", "Insert"), () => [item(L("图片", "Picture"), () => pickPic((f) => addPic(f))), h("button", { type: "button", class: "it", role: "menuitem", onclick: (e) => sizeGrid(e.currentTarget) }, L("表格", "Table")), item(L("链接", "Link"), () => linkBox(), mod + "K"), item(L("分页", "Page break"), () => { const s = sel(); if (s) hard({ do: "break", p: s.i, at: s.a.o }, () => caret(s.i + 1, 0)); }, mod + "Enter"), item(L("批注", "Comment"), () => changes(true))]),
      b(I.find, L("查找和替换 Ctrl+F", "Find and replace Ctrl+F"), () => findBox()), T.track, b(`${I.ai}<span>${L("让 AI 改", "Ask AI")}</span>`, L("让 AI 改：先选中文字，或对全文说", "Ask AI: select words first, or say it for the whole document"), () => wish(), { class: "wd-b ai" })), T.table,
      h("datalist", { id: "wd-sizes" }, [9, 10, 10.5, 11, 12, 14, 15, 16, 18, 22, 24, 26, 36, 42].map((v) => h("option", { value: v }))));
  }
  function sizeGrid(from) {
    const say = h("p", {}, L("选几行几列", "Rows and columns")), cells = [], at = popped._at; const show = (r, c) => { cells.forEach((x) => x.classList.toggle("on", x._r <= r && x._c <= c)); say.textContent = L(`${r} 行 ${c} 列`, `${r} rows, ${c} columns`); };
    for (let r = 1; r <= 8; r++) for (let c = 1; c <= 8; c++) { const x = h("button", { type: "button", "aria-label": L(`${r} 行 ${c} 列`, `${r} rows, ${c} columns`), onmouseenter: () => show(r, c), onfocus: () => show(r, c), onclick: () => { unpop(); const s = sel(); if (s) hard({ do: "newtable", p: s.i, rows: r, cols: c }, () => { const all = ps(); caret(text(s.a.p) || s.a.p.isConnected ? s.i + 1 : s.i, 0); void all; }); } }); x._r = r; x._c = c; cells.push(x); }
    pop(at, h("div", { class: "grid" }, cells), say); cells[0].focus();
  }
  let keepSel = null;
  function state() {
    if (!T.style || !V) return; const s = sel(); if (s) keepSel = s; const n = now(); if (!n.align) return;
    for (const k of ["b", "i", "u", "s"]) T[k].setAttribute("aria-pressed", String(!!n[k])); for (const k of ["left", "center", "right", "justify"]) T[k].setAttribute("aria-pressed", String(n.align === k));
    T.bullet.setAttribute("aria-pressed", String(n.li === "bullet")); T.number.setAttribute("aria-pressed", String(n.li === "number")); T.table.hidden = !n.table;
    if (document.activeElement !== T.style) T.style.value = n.style; if (document.activeElement !== T.size) T.size.value = n.size || "";
    if (n.font && ![...T.font.options].some((o) => o.value === n.font)) T.font.append(h("option", { value: n.font }, n.font)); if (document.activeElement !== T.font) T.font.value = n.font;
  }
  const HN = { "heading 1": ["标题 1", "Heading 1"], "heading 2": ["标题 2", "Heading 2"], "heading 3": ["标题 3", "Heading 3"], normal: ["正文", "Normal"], title: ["文档标题", "Title"], subtitle: ["副标题", "Subtitle"], caption: ["图表标题", "Caption"], "list paragraph": ["列表段落", "List paragraph"] };
  function styles() {
    const have = V.styles, low = (s) => s.name.toLowerCase(), name = (n) => (HN[n.toLowerCase()] ? L(...HN[n.toLowerCase()]) : n), top = ["normal", "heading 1", "heading 2", "heading 3"];
    const first = top.map((t) => { const s = have.find((x) => low(x) === t) || (t === "normal" && have.find((x) => x.default)); return s ? h("option", { value: s.id }, name(t)) : t === "normal" ? null : h("option", { value: t }, name(t)); });
    const seen = new Set(ps().map((p) => p.dataset.s)), rest = have.filter((s) => !top.includes(low(s)) && !s.default), used = rest.filter((s) => seen.has(s.id)), others = rest.filter((s) => !seen.has(s.id)), key = JSON.stringify([have, [...seen]]);
    if (T.style._k === key) return; T.style._k = key;
    T.style.replaceChildren(...first.filter(Boolean), used.length ? h("optgroup", { label: L("这份文件用到的", "Used in this file") }, used.map((s) => h("option", { value: s.id }, name(s.name)))) : "", others.length ? h("optgroup", { label: L("其他", "Others") }, others.map((s) => h("option", { value: s.id }, name(s.name)))) : "");
    T.font.replaceChildren(...FONTS.map((f) => h("option", { value: f }, f)));
  }

  // ---------------------------------------------------------------- outline, foot
  const heads = () => ps().filter((p) => +p.dataset.l <= 3 && text(p).trim() && !p.closest("table"));
  const tocList = () => { const hs = heads(); return h("div", { class: "wd-toc" }, hs.length ? hs.map((p) => { const x = h("button", { type: "button", class: "l" + p.dataset.l, title: text(p), onclick: () => { p.scrollIntoView({ block: "start" }); scroll.scrollTop -= 24; if (!phone()) { root.focus({ preventScroll: true }); select(p, 0); } } }, (p.dataset.n ? p.dataset.n + " " : "") + text(p).replaceAll(OBJ, "")); x._p = p; return x; }) : h("p", {}, L("用“标题 1”到“标题 3”的段落会列在这里", "Paragraphs in Heading 1 to 3 are listed here"))); };
  const tocSide = () => ed.side(L("大纲", "Outline"), tocList());
  let tocKey = "";
  function outline() { styles(); if (out.hidden) return; const k = heads().map((p) => p.dataset.l + text(p) + (p.dataset.n || "")).join("\n"); if (k === tocKey && out.firstChild && [...out.querySelectorAll("button")].every((x) => x._p.isConnected)) return; tocKey = k; out.replaceChildren(tocList()); }
  const words = (s) => (s.match(/[\u3400-\u9fff\uf900-\ufaff\u3040-\u30ff\uac00-\ud7af]/g) || []).length + (s.replace(/[\u3400-\u9fff\uf900-\ufaff\u3040-\u30ff\uac00-\ud7af\ufffc]/g, " ").match(/[^\s\p{P}\p{S}]+(?:[.,'\u2019-][^\s\p{P}\p{S}]+)*/gu) || []).length;
  const F = {}; let count = 0; const counted = () => { clearTimeout(count); count = setTimeout(footbar, 500); };
  function footbar() {
    if (!V) return; const s = sel(), n = ps().reduce((a, p) => a + words(text(p)), 0), m = s && !s.flat ? spots(s).reduce((a, [i, x, y]) => a + words(text(ps()[i]).slice(x, y)), 0) : 0;
    if (!F.n) {
      F.n = h("span"); F.p = h("span"); F.odd = h("button", { type: "button", hidden: true, onclick: () => ed.side(L("这里画不出的东西", "What is not drawn here"), h("div", { class: "wd-side" }, h("p", {}, L("它们都还在文件里，用 Word 打开能看到。改别的地方不会动到它们。", "They are still in the file and show in Word. Changes elsewhere do not touch them.")), V.odd.map((t) => h("div", { class: "wd-card" }, L(...t.split(" | "))))))}); F.z = h("select", { title: L("显示大小", "Zoom"), "aria-label": L("显示大小", "Zoom"), onchange: () => { flow = F.z.value === "flow"; fit(true); } }, h("option", { value: "fit" }, L("适合宽度", "Fit width")), [75, 100, 125, 150].map((v) => h("option", { value: v }, v + "%")), h("option", { value: "flow" }, L("手机排版", "Phone layout")));
      F.z.value = flow ? "flow" : "fit"; foot.replaceChildren(F.p, F.n, h("span", { class: "far" }, L("分页位置是接近的，以 Word 为准", "Page breaks are near, Word has the exact ones")), h("span", { class: "sp" }), F.odd, F.z);
    }
    F.n.textContent = m ? L(`已选 ${m} / 共 ${n} 字`, `${m} of ${n} words`) : L(`${n} 字`, `${n} words`); F.p.hidden = flow; F.p.textContent = L(`共 ${pageCount} 页`, `${pageCount} pages`);
    F.odd.hidden = !V.odd.length; F.odd.textContent = L("有内容这里画不出", "Some things are not drawn"); T.track.setAttribute("aria-pressed", String(V.track));
  }
  function fit(redraw) {
    const w = Math.max(...V.secs.map((s) => s.w)) * PT, v = F.z ? F.z.value : "fit"; zoom = flow ? 1 : v === "fit" ? Math.min(phone() ? 1 : 1.25, Math.max(.4, (scroll.clientWidth - (phone() ? 0 : 40)) / w)) : +v / 100;
    root.style.zoom = zoom === 1 ? "" : zoom; if (redraw) { gapKey = ""; dress(); pages(); } unpick();
  }
  // the side panel or the outline opens, the window changes: the page is fitted again and what he was reading stays in view
  let wide = 0, fitting = 0; const sized = new ResizeObserver(() => { const w = scroll.clientWidth; if (Math.abs(w - wide) < 3) return; wide = w; clearTimeout(fitting); fitting = setTimeout(() => { if (!V || dead) return; const y = scroll.getBoundingClientRect().top + 30, p = ps().find((q) => q.getBoundingClientRect().bottom > y), was = p && p.getBoundingClientRect().top; fit(true); if (p) scroll.scrollTop += p.getBoundingClientRect().top - was; }, 60); }); sized.observe(scroll);

  // ---------------------------------------------------------------- tables
  function table(op, more) { const s = sel(); if (!s) return; const td = s.a.p.closest("td"), at = s.i; return hard({ do: "table", p: s.i, q: s.b.p.closest("td") ? s.j : null, op, ...(more || {}) }, () => { root.focus({ preventScroll: true }); if (/above|below|left|right/.test(op)) return caret(at, 0); caret(Math.min(at, ps().length - 1), 0); void td; }); }
  function tabKey(back) {
    const s = sel(); if (!s || locked) return true; const td = s.a.p.closest("td");
    if (td) {
      const cells = [...td.closest("table").querySelectorAll("td")].filter((c) => !c.hidden && c.closest("table") === td.closest("table") && !c.closest("tr.pgr") && !c.classList.contains("gap")), n = cells[cells.indexOf(td) + (back ? -1 : 1)];
      if (n) { flush(); const q = [...n.querySelectorAll("p[data-p]")]; select(q[0], 0, q[q.length - 1], text(q[q.length - 1]).length); see(); return true; } if (back) return true;
      const last = idx([...td.querySelectorAll("p[data-p]")].pop()); hard({ do: "table", p: s.i, op: "below" }, () => caret(last + 1, 0)); return true;
    }
    if (s.a.p.dataset.li && s.a.o === 0 || s.i !== s.j) { para({ level: back ? -1 : 1 }); return true; } if (back) { para({ level: -1 }); return true; }
    type2("\t"); return true;
  }
  const line = h("div", { class: "wd-colline", hidden: true }); scroll.append(line);
  const border = (e) => { if (e.pointerType === "touch") return null; const td = e.target.closest && e.target.closest(".wd td"); if (!td || td.closest("tr.pgr")) return null; const r = td.getBoundingClientRect(), t = td.closest("table"), cg = [...t.querySelectorAll(":scope > colgroup > col")]; if (!cg.length) return null; let k = null; if (Math.abs(e.clientX - r.right) < 5) k = 0; else if (Math.abs(e.clientX - r.left) < 5) k = -1; if (k === null) return null; let c = 0; for (const x of colsOf(t, td)) c = x; if (k < 0) c -= td.colSpan; return c > 0 && c <= cg.length ? { t, c, cg } : null; };
  /** The grid column after which a cell ends, counting cells that reach down from above. */
  function colsOf(t, td) { const open = []; for (const r of t.rows) { if (r.classList.contains("pgr")) continue; let k = 0; for (const c of r.cells) { if (c.hidden) { k += c.colSpan; continue; } if (c === td) return [k + c.colSpan]; k += c.colSpan; } void open; } return [0]; }
  root.addEventListener("pointermove", (e) => root.classList.toggle("colr", !!(e.buttons === 0 && border(e))));
  root.addEventListener("pointerdown", (e) => {
    const g = e.button === 0 && border(e); if (!g) return; e.preventDefault();
    const w = g.cg.map((c) => parseFloat(c.style.width)), x0 = e.clientX, z = zoom * PT, i = g.c - 1, box = scroll.getBoundingClientRect(), tr = g.t.getBoundingClientRect(); let d = 0;
    const show = () => { line.hidden = false; line.style.left = x0 + d * z - box.left + scroll.scrollLeft + "px"; line.style.top = tr.top - box.top + scroll.scrollTop + "px"; line.style.height = tr.height + "px"; }; show();
    const mv = (ev) => { d = Math.max(10 - w[i], (ev.clientX - x0) / z); if (w[i + 1]) d = Math.min(d, w[i + 1] - 10); show(); }, up = () => { removeEventListener("pointermove", mv); removeEventListener("pointerup", up); line.hidden = true; if (Math.abs(d) < 1) return; w[i] += d; if (w[i + 1]) w[i + 1] -= d; const p = idx(g.t.querySelector("p[data-p]")); hard({ do: "table", p, op: "width", cols: w.map((v) => Math.round(v * 20) / 20) }); };
    addEventListener("pointermove", mv); addEventListener("pointerup", up);
  });

  // ---------------------------------------------------------------- pictures and links
  const file64 = (f) => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = no; r.readAsDataURL(f); });
  function pickPic(fn) { const i = h("input", { type: "file", accept: "image/*" }); i.onchange = () => i.files[0] && fn(i.files[0]); i.click(); }
  async function addPic(f) { const s = sel() || keepSel; if (!s) return; if (f.size > 30e6) return toast(L("图片超过 30 MB", "The picture is larger than 30 MB"), true); const d = await file64(f); hard({ do: "pic", p: s.i, at: s.a.o, data: d, alt: "" }, () => caret(s.i, s.a.o + 1)); }
  function unpick() { if (picked) { picked.box.remove(); picked = null; } if (popped && popped._pic) unpop(); }
  /** Where a picture is in the string; one that text runs round is drawn in front of the paragraph and has a mark at its place. */
  const spot = (p, ob) => { const n = ob.dataset.m ? p.querySelectorAll(".obm")[+ob.dataset.m] : ob; return offsetOf(p, n.parentNode, [...n.parentNode.childNodes].indexOf(n)); };
  function pick(ob) {
    unpick(); const p = pOf(ob); if (!p) return; const i = idx(p), at = spot(p, ob), knob = h("b", { title: L("拖动改大小", "Drag to resize") }), box = h("div", { class: "wd-pick" }, knob); scroll.append(box); picked = { box, ob, i, at };
    const put = () => { const r = ob.getBoundingClientRect(), v = scroll.getBoundingClientRect(); Object.assign(box.style, { left: r.left - v.left + scroll.scrollLeft - 2 + "px", top: r.top - v.top + scroll.scrollTop - 2 + "px", width: r.width + "px", height: r.height + "px" }); }; put();
    const img = ob.querySelector("img"), W = +ob.dataset.w, H = +ob.dataset.h;
    knob.onpointerdown = (e) => { e.preventDefault(); knob.setPointerCapture(e.pointerId); let w = W; knob.onpointermove = (ev) => { w = Math.max(12, W + (ev.clientX - e.clientX) / (zoom * PT)); const hh = w * H / W; ob.style.width = w + "pt"; img.style.width = w + "pt"; img.style.height = hh + "pt"; put(); }; knob.onpointerup = () => { knob.onpointermove = null; unpick(); if (Math.abs(w - W) > 1) hard({ do: "picset", p: i, at, w: Math.round(w * 10) / 10, h: Math.round(w * H / W * 10) / 10 }); }; };
    const alt = h("input", { value: img ? img.alt : "", placeholder: L("图片说明（读屏软件会念）", "Description, read aloud by screen readers"), "aria-label": L("图片说明", "Description") });
    const n = pop(ob, item(L("换一张图片", "Replace the picture"), () => pickPic(async (f) => hard({ do: "picset", p: i, at, data: await file64(f) }))), item(L("居中", "Centre"), () => { select(p, at); para({ align: "center" }); }), item(L("靠左", "Left"), () => { select(p, at); para({ align: "left" }); }), item(L("原来一半大", "Half the size"), () => hard({ do: "picset", p: i, at, w: W / 2, h: H / 2 })), h("form", { onsubmit: (e) => { e.preventDefault(); unpop(); unpick(); hard({ do: "picset", p: i, at, alt: alt.value }); } }, alt, h("button", { class: "btn sm" }, L("存", "Save"))), item(L("删除图片", "Delete the picture"), () => { unpick(); if (ob.dataset.m) ob.remove(); cut1(p, at, at + 1); }, "Delete")); n._pic = true; const r = ob.getBoundingClientRect(); if (r.right + 16 + n.offsetWidth < innerWidth) { n.style.left = r.right + 14 + "px"; n.style.top = Math.max(8, Math.min(r.top, innerHeight - n.offsetHeight - 8)) + "px"; } select(p, at, p, at + 1);
  }
  root.addEventListener("click", (e) => {
    const ob = e.target.closest(".ob[data-w]"); if (ob) return pick(ob); unpick();
    const cm = e.target.closest(".cmr"); if (cm) return changes();
    const a = e.target.closest("a[href]"); if (a && (e.ctrlKey || e.metaKey)) { e.preventDefault(); const u = a.getAttribute("href"); if (u.startsWith("#")) { const t = document.getElementById(u.slice(1)); if (t) t.closest("p").scrollIntoView({ block: "center" }); } else if (u) open(u, "_blank", "noopener"); }
    if (e.target.closest(".wd a[href]")) e.preventDefault();
    const o = e.target.closest(".fn"); if (o) { const id = o.dataset.fn ? "f" + o.dataset.fn : "e" + o.dataset.en, t = root.querySelector(`[data-id="${id}"]`); if (t) t.scrollIntoView({ block: "center" }); }
  });
  const ctrl = (e) => root.classList.toggle("ctrl", e.ctrlKey || e.metaKey); addEventListener("keydown", ctrl); addEventListener("keyup", ctrl);
  function linkBox() {
    const s = sel(); if (!s || s.i !== s.j) return toast(L("链接要在一段之内：先选几个字", "A link stays inside one paragraph: select a few words"), true);
    const [n] = point(s.a.p, s.flat ? s.a.o : s.a.o + 1), a = (n.nodeType === 3 ? n.parentElement : n).closest("a[href]"), url = h("input", { type: "text", value: a ? a.getAttribute("href") : "", placeholder: "https://", "aria-label": L("网址", "Address") });
    let x = s.a.o, y = s.b.o; if (a && s.flat) { x = offsetOf(s.a.p, a, 0); y = offsetOf(s.a.p, a, a.childNodes.length); }
    const go = (u) => { unpop(); hard({ do: "link", p: s.i, a: x, b: y, url: u }, () => { root.focus(); caret(s.i, y); }); };
    pop(T.hi, h("form", { onsubmit: (e) => { e.preventDefault(); if (url.value.trim()) go(url.value.trim()); } }, url, h("button", { class: "btn sm accent" }, L("好", "OK"))), a ? item(L("去掉链接", "Remove the link"), () => go("")) : h("p", {}, L("按住 Ctrl 点链接会打开它", "Ctrl and a click opens a link"))); url.focus(); url.select();
  }
  // header, footer and notes: their text in the side panel
  root.addEventListener("dblclick", async (e) => {
    const b_ = e.target.closest(".hd, .ft, .fnotes"); if (!b_) return; const isNote = b_.classList.contains("fnotes"), names = isNote ? [...new Set(V.order.map((x) => x[0]))] : [b_.dataset.part]; if (!isNote && !names[0]) return toast(L("这份文件没有页眉页脚", "This file has no header or footer here"));
    for (const nm of names) {
      const part = isNote ? await partOf(nm) : nm; let got; try { got = await ed.view({ part }); } catch (x) { return toast(x.message, true); }
      const used = got.ps.filter((p) => (isNote ? +p.note > 0 && p.text.trim() : true)), kids = used.map((p) => h("label", {}, "", h("textarea", { rows: 2, value: p.text.replaceAll(OBJ, "\u25a3"), onchange: async (ev) => { const now_ = ev.target.value.replaceAll("\u25a3", ""); await hard({ do: "retext", part, p: p.i, now: now_ }); p.text = now_; } })));
      ed.side(isNote ? L("脚注", "Notes") : b_.classList.contains("hd") ? L("页眉", "Header") : L("页脚", "Footer"), h("div", { class: "wd-side" }, h("p", {}, L("改完点别处就存好。页码会自己变，不用改数字。", "Click elsewhere to save. Page numbers count by themselves.")), kids)); return;
    }
  });
  const partOf = (k) => Promise.resolve(V.parts[k]);

  // ---------------------------------------------------------------- find
  const hl = (name, rs) => { if (!window.Highlight) return; if (rs && rs.length) CSS.highlights.set(name, new Highlight(...rs)); else CSS.highlights.delete(name); };
  const range = (p, a, z) => { const r = document.createRange(), [n, k] = point(p, a, true), [m, l] = point(p, z); r.setStart(n, k); r.setEnd(m, l); return r; };
  function findBox() {
    flush(); const s = sel(), q = h("input", { type: "text", value: s && !s.flat && s.i === s.j ? text(s.a.p).slice(s.a.o, s.b.o).replaceAll(OBJ, "") : "", "aria-label": L("找什么", "Find") }), to = h("input", { type: "text", "aria-label": L("换成", "Replace with") }), say = h("p", { role: "status" }); let hits = [], at = -1;
    const cs = h("input", { type: "checkbox", onchange: () => run() });
    const run = (stay) => { const f = cs.checked ? q.value : q.value.toLowerCase(); hits = []; if (f) ps().forEach((p, i) => { const t = cs.checked ? text(p) : text(p).toLowerCase(); let k = -1; while ((k = t.indexOf(f, k + 1)) >= 0) { hits.push([i, k]); k += f.length - 1; } }); if (!stay) at = -1; hl("wd-find", hits.slice(0, 3000).map(([i, k]) => range(ps()[i], k, k + f.length))); hl("wd-now"); say.textContent = !f ? "" : hits.length ? L(`找到 ${hits.length} 处`, `${hits.length} found`) : L("没有找到", "Nothing found"); };
    const go = (d) => { if (!hits.length) return; at = (at + d + hits.length) % hits.length; const [i, k] = hits[at], r = range(ps()[i], k, k + q.value.length); hl("wd-now", [r]); (r.startContainer.parentElement || ps()[i]).scrollIntoView({ block: "center" }); say.textContent = L(`第 ${at + 1} 处，共 ${hits.length} 处`, `${at + 1} of ${hits.length}`); };
    const rep = (all) => { if (!q.value || !hits.length) return; if (!all && at < 0) return go(1); const [i, k] = hits[Math.max(at, 0)]; hard({ do: "replace", find: q.value, to: to.value, case: cs.checked, ...(all ? {} : { only: [i, k] }) }, () => { run(true); if (!all) { at--; go(1); } }); };
    q.oninput = () => run(); const key = (e) => { if (e.key === "Enter") { e.preventDefault(); go(e.shiftKey ? -1 : 1); } }; q.onkeydown = key;
    ed.side(L("查找和替换", "Find and replace"), h("div", { class: "wd-side", "data-find": "" }, h("label", {}, L("找什么", "Find"), q), h("label", {}, L("换成", "Replace with"), to), h("label", { class: "check" }, cs, L("区分大小写", "Match case")), say, h("div", { class: "row" }, h("button", { class: "btn sm", onclick: () => go(-1) }, L("上一处", "Previous")), h("button", { class: "btn sm", onclick: () => go(1) }, L("下一处", "Next"))), h("div", { class: "row" }, h("button", { class: "btn sm", onclick: () => rep(false) }, L("替换这一处", "Replace")), h("button", { class: "btn sm", onclick: () => rep(true) }, L("全部替换", "Replace all"))))); q.focus(); q.select(); run();
  }
  const watch = new MutationObserver(() => { if (!document.querySelector("#side [data-find]")) { hl("wd-find"); hl("wd-now"); } if (!document.querySelector("#side [data-ai]")) hl("wd-ai"); }); watch.observe(document.querySelector("#side"), { childList: true, attributes: true });

  // ---------------------------------------------------------------- tracked changes and comments
  function changes(write) {
    flush(); const s = sel() || keepSel, name = h("input", { type: "text", value: who.get(), placeholder: L("我 / Me", "我 / Me"), onchange: (e) => who.set(e.target.value.trim()) }), again = () => { if (document.querySelector("#side [data-rev]")) changes(); };
    const jump = (i) => { const p = ps()[Math.max(0, i)]; if (p) p.scrollIntoView({ block: "center" }); }, when = (t) => t.replace("T", " ");
    const rev = (n, ok) => hard({ do: "rev", n, ok }, again), kind = { ins: L("加了", "Added"), del: L("删了", "Deleted"), fmt: L("改了格式", "Format") };
    const box = h("textarea", { placeholder: L("写批注", "Write a comment"), "aria-label": L("写批注", "Write a comment") }), t = s && !s.flat && s.i <= s.j ? spots(s).map(([i, a, z]) => (ps()[i] ? text(ps()[i]).slice(a, z) : "")).join(" ").replaceAll(OBJ, "") : "";
    ed.side(L("修改和批注", "Changes and comments"), h("div", { class: "wd-side", "data-rev": "" },
      h("label", { class: "check" }, h("input", { type: "checkbox", checked: V.track, onchange: (e) => hard({ do: "track", on: e.target.checked }, again) }), L("记录修改（像 Word 的修订）", "Track changes, as in Word")), V.track ? h("label", {}, L("修改记在谁名下", "Whose name goes on changes"), name) : null,
      V.revs.length ? [h("div", { class: "row" }, h("button", { class: "btn sm", onclick: () => rev("all", true) }, L("全部接受", "Accept all")), h("button", { class: "btn sm", onclick: () => rev("all", false) }, L("全部拒绝", "Reject all")), h("small", { class: "muted" }, L(`${V.revs.length} 处修改`, `${V.revs.length} changes`))), V.revs.slice(0, 200).map((r, n) => h("div", { class: "wd-card" }, h("small", {}, `${r.who} ${when(r.at)}`), h("div", { class: "pickable", onclick: () => jump(r.p) }, h("b", {}, kind[r.kind]), " ", r.mark ? L("一个段落标记", "a paragraph mark") : r.text), h("div", { class: "row" }, h("button", { class: "btn sm", onclick: () => rev(n, true) }, L("接受", "Accept")), h("button", { class: "btn sm", onclick: () => rev(n, false) }, L("拒绝", "Reject"))))), V.revs.length > 200 ? h("p", {}, L("只列出前 200 处", "The first 200 are listed")) : null] : h("p", {}, L("没有修改记录", "No tracked changes")),
      t ? [h("div", { class: "quote" }, t.slice(0, 160)), box, h("div", { class: "row" }, h("button", { class: "btn sm accent", onclick: () => box.value.trim() && hard({ do: "comment", a: [s.i, s.a.o], b: [s.j, s.b.o], text: box.value }, again) }, L("加批注", "Add the comment")))] : h("p", {}, L("先选中几个字，再来这里写批注", "Select a few words, then write a comment here")),
      V.comments.map((c) => h("div", { class: "wd-card" }, h("small", {}, `${c.who} ${when(c.at)}`), h("div", { class: "pickable", onclick: () => { const m = root.querySelector(`[data-cm~="${CSS.escape(c.id)}"]`); if (m) m.scrollIntoView({ block: "center" }); } }, c.text), h("div", { class: "row" }, h("button", { class: "btn sm", onclick: () => hard({ do: "comment", gone: c.id }, again) }, L("删除", "Delete")))))));
    if (write && t) box.focus();
  }

  // ---------------------------------------------------------------- AI
  function wish(first) {
    flush(); const s = sel() || keepSel, has = s && !s.flat && s.i <= s.j, t = has ? spots(s).map(([i, a, z]) => text(ps()[i]).slice(a, z)).join("\n") : ""; let whole = !has, stop = false;
    if (has) hl("wd-ai", spots(s).map(([i, a, z]) => range(ps()[i], a, z)));
    const box = h("textarea", { placeholder: L("想怎么改？例如：更短一点", "What should change? For example: shorter"), "aria-label": L("想怎么改", "What should change") }), res = h("div", { class: "wd-side", "aria-live": "polite" }), go = h("button", { class: "btn sm accent", onclick: () => ask() }, L("改", "Go"));
    box.onkeydown = (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); ask(); } }; if (first) box.value = first;
    const chips = (has ? [["更短", "Shorter"], ["更正式", "More formal"], ["翻成英文", "Into English"], ["改通顺，语气客气", "Fix the tone"], ["整理成表格", "Make a table of this"], ["接着往下写", "Continue"]] : [["全文改通顺，不改意思", "Polish the whole text, same meaning"], ["全文翻成英文", "The whole text into English"], ["全文统一语气，更正式", "One formal tone all through"]]).map(([z, n]) => h("button", { type: "button", onclick: () => { box.value = L(z, n); ask(); } }, L(z, n)));
    const fromHere = [s && s.i, s && s.a.o, s && s.j, s && s.b.o];
    async function ask(more) {
      const w = box.value.trim(); if (!w) return box.focus(); go.disabled = true; stop = false; flush(); await ed.line; const list = []; const cards = h("div", { class: "wd-side" }), halt = h("button", { class: "btn sm", onclick: () => { stop = true; halt.remove(); } }, L("停下", "Stop")), say = h("p", { role: "status" }, L("AI 在看", "AI is reading")); res.replaceChildren(say, halt, cards);
      const at = ed.m.now, post = (x) => api(`/api/edit/${ed.id}/word/say`, "POST", { wish: w + (more ? "\n" + more : ""), ...x });
      try {
        if (!whole) { const r = await post({ a: [fromHere[0], fromHere[1]], b: [fromHere[2], fromHere[3]] }); if (r.ask) return question(r); halt.remove(); if (r.show && !r.steps) cards.append(h("div", { class: "wd-card" }, h("div", { html: preview(r.show) }), h("div", { class: "bad" }, bi(r.bad)))); else if (r.steps) { list.push({ steps: r.steps, on: true }); cards.append(h("div", { class: "wd-card" }, r.show ? h("div", { html: preview(r.show) }) : null, r.bad ? h("div", { class: "warn" }, bi(r.bad)) : null, r.keeps ? h("small", {}, L("表格会加在这段文字下面，原文留着", "The table goes below the text, the text stays")) : null)); } else r.changes.forEach(add); }
        else { let from = 0, n = 0; const all = ps().length; while (from != null && !stop) { say.textContent = L(`AI 在改，看到第 ${from + 1} / ${all} 段`, `AI is working, paragraph ${from + 1} of ${all}`); const r = await post({ from }); if (r.ask && !n) return question(r); (r.changes || []).forEach(add); from = r.next; n++; } halt.remove(); }
        const good = list.filter((x) => x.on !== null).length; say.textContent = list.length && !good ? L("这次的答案改了数字，不能用。再按一次「改」，或换个说法", "This answer changed figures, so it cannot be used. Press Go again or say it in other words") : list.length ? L(`${good} 处可以改，看过再用`, `${good} changes. Look, then use them`) : L("没有要改的地方", "Nothing to change");
        if (good) res.append(h("div", { class: "row" }, h("button", { class: "btn sm accent", onclick: use }, L("用上选中的", "Use the ticked ones")), h("button", { class: "btn sm", onclick: () => res.replaceChildren() }, L("不要", "Discard"))));
      } catch (e) { res.replaceChildren(h("p", { class: "bad" }, e.message)); } finally { go.disabled = false; }
      function question(r) { res.replaceChildren(h("p", {}, r.ask), h("div", { class: "wd-chips" }, (r.choices || []).map((c) => h("button", { type: "button", onclick: () => ask(c) }, c)))); }
      function add(c) { const x = { step: c.step, on: c.bad ? null : !c.note }; list.push(x); cards.append(h("label", { class: "wd-card" }, h("span", { class: "row" }, h("input", { type: "checkbox", checked: x.on, disabled: x.on === null, "aria-label": L("用这一处", "Use this one"), onchange: (e) => { x.on = e.target.checked; } }), h("small", {}, L(`第 ${c.p + 1} 段`, `Paragraph ${c.p + 1}`))), h("div", { class: "was" }, c.was), h("div", {}, c.now), c.bad ? h("div", { class: "bad" }, bi(c.bad)) : null, c.note ? h("div", { class: "warn" }, bi(c.note)) : null)); }
      async function use() {
        if (ed.m.now !== at) return toast(L("文件在这之后改过了，请让 AI 再看一次", "The file changed since. Ask the AI again"), true);
        const steps = list.filter((x) => x.on).flatMap((x) => x.steps || [x.step]); if (!steps.length) return toast(L("先勾上要用的", "Tick what you want first"), true);
        if (await hard({ do: "many", steps, say: `AI：${w.slice(0, 40)} | AI: ${w.slice(0, 40)}` }, () => { const i = steps[0].p != null ? steps[0].p : steps[0].at ? steps[0].at[0] : 0, p = ps()[Math.min(i, ps().length - 1)]; if (p) p.scrollIntoView({ block: "center" }); }, { by: "model" })) { res.replaceChildren(h("p", {}, L("改好了，不满意按撤销就回去", "Done. Undo takes it back"))); hl("wd-ai"); }
      }
    }
    const preview = (x) => (x.rows ? "<table border=1 style='border-collapse:collapse;font-size:12.5px'>" + x.rows.map((r) => "<tr>" + r.map((c) => `<td style="padding:3px 6px">${esc(String(c))}</td>`).join("") + "</tr>").join("") + "</table>" : esc(x.text || "").replace(/\n/g, "<br>"));
    const scope = has ? h("div", { class: "row" }, h("label", { class: "check" }, h("input", { type: "radio", name: "wd-sc", checked: true, onchange: () => { whole = false; } }), L("选中的文字", "The selected words")), h("label", { class: "check" }, h("input", { type: "radio", name: "wd-sc", onchange: () => { whole = true; } }), L("全文", "The whole document"))) : h("p", {}, L("对全文说。只想改一处，先选中那几个字。", "For the whole document. To change one place, select it first."));
    ed.side(L("让 AI 改", "Ask AI"), h("div", { class: "wd-side", "data-ai": "" }, scope, has ? h("div", { class: "quote" }, t.replaceAll(OBJ, "").slice(0, 200)) : null, box, h("div", { class: "wd-chips" }, chips), h("div", { class: "row" }, go), res));
    if (!phone()) box.focus();
  }

  // ---------------------------------------------------------------- keys
  const undo = (d) => ed.by(d).catch((e) => toast(e.message, true));
  function key(e) {
    if (popped && e.key === "Escape") { unpop(); return true; } if (picked && e.key === "Escape") { unpick(); return true; }
    const mine = document.activeElement === root, k = e.key.toLowerCase(), c = e.ctrlKey || e.metaKey;
    if (c && k === "f" && !e.altKey) { findBox(); return true; } if (c && k === "s") { flush(); toast(L("每一步都已经存好了", "Every step is already saved")); return true; }
    if (!mine) { if (e.target.id === "main" || e.target === document.body) { if (c && (k === "z" || k === "y")) { undo(k === "y" || e.shiftKey ? 1 : -1); return true; } } return false; }
    if (e.isComposing || e.keyCode === 229) { const s = sel(); if (s && s.i !== s.j && !comp) cutRange(s, ""); return false; }
    if (locked && (e.key === "Enter" || e.key === "Backspace" || e.key === "Delete" || e.key === "Tab")) return true;
    if (e.key === "Tab" && !c && !e.altKey) return tabKey(e.shiftKey);
    if (e.key === "Escape") { bar.querySelector("button").focus(); return true; }
    if (picked && (e.key === "Delete" || e.key === "Backspace")) { const { ob } = picked, p = pOf(ob); const at = spot(p, ob); unpick(); if (ob.dataset.m) ob.remove(); cut1(p, at, at + 1); return true; }
    if (e.altKey && c && /^Digit[0-3]$/.test(e.code)) { const n = +e.code[5]; para({ style: n ? `heading ${n}` : (V.styles.find((s) => s.default) || {}).id }); return true; }
    if (!c || e.altKey) return false;
    if (k === "z") { undo(e.shiftKey ? 1 : -1); return true; } if (k === "y") { undo(1); return true; }
    if (k === "b" || k === "i" || k === "u") { toggle(k); return true; } if (k === "k") { linkBox(); return true; } if (k === "h") { findBox(); return true; }
    if (e.key === "Enter") { const s = sel(); if (s) hard({ do: "break", p: s.i, at: s.a.o }, () => caret(s.i + 1, 0)); return true; }
    if (k === "l" || k === "e" || k === "r" || k === "j") { if (k === "r" && e.shiftKey) return false; para({ align: { l: "left", e: "center", r: "right", j: "justify" }[k] }); return true; }
    if (k === "v" && e.shiftKey) { plainOnly = true; setTimeout(() => { plainOnly = false; }, 500); }
    if (k === "]" || k === "[") { const n = now().size; mark({ size: Math.max(1, n + (k === "]" ? 1 : -1)) }); return true; }
    return false;
  }
  let raf = 0;
  const moved = () => { if (raf || comp || dead) return; raf = requestAnimationFrame(() => { raf = 0; const s = sel(); if (!s) return; if (Q && Q.p !== s.a.p) flush(); if (pend && keepSel && (keepSel.a.p !== s.a.p || keepSel.a.o !== s.a.o)) pend = null; state(); if (!s.flat || (F.n && /\//.test(F.n.textContent))) counted(); }); };
  document.addEventListener("selectionchange", moved);
  const bye = (e) => { flush(); if (ed.busy) e.preventDefault(); }; addEventListener("beforeunload", bye);
  const hid = () => { if (document.hidden) flush(); }; document.addEventListener("visibilitychange", hid);
  scroll.addEventListener("click", (e) => { if (e.target === scroll) root.focus({ preventScroll: true }); });

  toolbar();
  return {
    tools: [], key, flush,
    async refresh(step) {
      const v = await look(); if (dead) return; const start = !V;
      const first = draw(v, !!step); if (start) { fit(true); if (!phone()) { root.focus({ preventScroll: true }); select(ps()[0], 0); state(); } }
      else if (!step && first) { const r = first.getBoundingClientRect(), z = scroll.getBoundingClientRect(); if (r.bottom < z.top || r.top > z.bottom) first.scrollIntoView({ block: "center" }); }
    },
    leave() { flush(); dead = true; unpop(); watch.disconnect(); hl("wd-find"); hl("wd-now"); hl("wd-ai"); removeEventListener("pointerdown", out_, true); sized.disconnect(); document.removeEventListener("selectionchange", moved); removeEventListener("beforeunload", bye); document.removeEventListener("visibilitychange", hid); removeEventListener("keydown", ctrl); removeEventListener("keyup", ctrl); },
  };
});
