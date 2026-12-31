/* The workbook editor (docs/EDITORS.md): works the way Excel does. Only what is on the screen is drawn; the file is on the server and every change
   is a step there (edit/sheet_do.py). A typed text is drawn at once and is replaced by what the file says a moment later. */
"use strict";
edKind("sheet", async (ed, main) => {
  const { h, L, svg, toast, ibtn } = ed, HW = 48, HH = 22, MAXR = 1048576, MAXC = 16384, TR = 100, TC = 50;
  const touch = matchMedia("(pointer: coarse)").matches;
  const S = { tabs: [], cur: 0, lay: null, rows: new Map(), have: new Set(), styles: {}, r: 1, c: 1, a: [1, 1, 1, 1], more: [], edit: null, clip: null, z: 1, seen: {}, news: null, ver: 0, tabFrom: null };
  const esc = (t) => String(t).replace(/[&<>"]/g, (x) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[x]));
  const colName = (n) => { let s = ""; while (n) { s = String.fromCharCode(65 + (n - 1) % 26) + s; n = Math.floor((n - 1) / 26); } return s; };
  const colNum = (s) => [...s.toUpperCase()].reduce((n, x) => n * 26 + x.charCodeAt(0) - 64, 0);
  const at = (r, c) => colName(c) + r;
  const refOf = (a) => (a[0] === 1 && a[2] >= MAXR ? `${colName(a[1])}:${colName(a[3])}` : a[1] === 1 && a[3] >= MAXC ? `${a[0]}:${a[2]}` : a[0] === a[2] && a[1] === a[3] ? at(a[0], a[1]) : `${at(a[0], a[1])}:${at(a[2], a[3])}`);
  const parseRef = (t) => { const m = /^\$?([A-Za-z]{1,3})?\$?(\d{1,7})?(?::\$?([A-Za-z]{1,3})?\$?(\d{1,7})?)?$/.exec(t.trim()); if (!m || !(m[1] || m[2])) return null; const two = t.includes(":"), c1 = m[1] ? colNum(m[1]) : 1, r1 = +(m[2] || 1), c2 = two ? (m[3] ? colNum(m[3]) : MAXC) : m[1] ? c1 : MAXC, r2 = two ? +(m[4] || MAXR) : m[2] ? r1 : MAXR; const a = [Math.min(r1, r2), Math.min(c1, c2), Math.max(r1, r2), Math.max(c1, c2)]; return a[0] < 1 || a[2] > MAXR || a[3] > MAXC ? null : a; };
  const inside = (a, r, c) => r >= a[0] && r <= a[2] && c >= a[1] && c <= a[3], meets = (a, b) => a[0] <= b[2] && b[0] <= a[2] && a[1] <= b[3] && b[1] <= a[3];
  const sel = () => refOf(S.a), selAll = () => [S.a, ...S.more].map(refOf).join(",");
  const cell = (r, c) => (S.rows.get(r) || {})[c];
  const mergeAt = (r, c) => S.lay.merges.find((m) => inside(m, r, c));
  const fail = (e) => toast(e.message, true);

  // ---------- the page
  const nameBox = h("input", { "aria-label": L("位置", "Place"), spellcheck: "false", autocomplete: "off", onkeydown: nameKey, onfocus: (e) => e.target.select() });
  const fx = h("textarea", { "aria-label": L("这一格的内容或公式", "Content or formula of this cell"), rows: "1", spellcheck: "false", onfocus: () => { if (!S.edit) begin("edit", null, true); }, oninput: () => { input.value = fx.value; grow(); hint(); } });
  const input = h("textarea", { class: "xs-in off", rows: "1", spellcheck: "false", autocomplete: "off", autocapitalize: "off", oninput: typedIn, oncompositionstart: () => { if (!S.edit) { input.value = ""; begin("enter", "", true); } }, oncopy: (e) => copyOut(e, false), oncut: (e) => copyOut(e, true), onpaste: pasteIn });
  const view = h("div", { class: "xs-view" }), size = h("div", { class: "xs-size" }, view), scroll = h("div", { class: "xs-scroll", tabindex: "-1", onscroll: () => draw() }, size);
  const body = h("div", { class: "xs-body" }, scroll), live = h("div", { class: "xs-live", "aria-live": "polite" }), tabsBox = h("div", { class: "xs-tabs", role: "tablist", "aria-label": L("工作表", "Sheets") }), sums = h("div", { class: "xs-sum", role: "status" });
  const foot = h("div", { class: "xs-foot" }), bar = h("div", { class: "xs-bar", role: "toolbar", "aria-label": L("格式和工具", "Format and tools") });
  const P = {}; for (const k of ["m", "t", "l", "x"]) { P[k] = h("div", { class: "xs-p" }, h("div", {})); view.append(P[k]); }
  const H = { c: h("div", { class: "xs-p" }, h("div", {})), cf: h("div", { class: "xs-p" }, h("div", {})), r: h("div", { class: "xs-p" }, h("div", {})), rf: h("div", { class: "xs-p" }, h("div", {})), all: h("div", { class: "xs-h", title: L("全选", "Select all") }) };
  view.append(H.c, H.cf, H.r, H.rf, H.all, input);
  main.replaceChildren(h("div", { class: "xs" }, bar, h("div", { class: "xs-fx" }, nameBox, h("span", { "aria-hidden": "true" }, "fx"), fx), body, foot, live));
  const box = new ResizeObserver(() => draw()); box.observe(body);

  // ---------- sizes. X[c], Y[r]: where column c and row r start, at zoom 1
  let X, Y;
  function measure() {
    const y = S.lay, nr = Math.min(MAXR, Math.max(y.rows + 200, 400, S.a[2] < MAXR ? S.a[2] + 100 : 0, S.nr || 0)), nc = Math.min(MAXC, Math.max(y.cols + 12, 30, S.a[3] < MAXC ? S.a[3] + 8 : 0, S.nc || 0));
    S.nr = nr; S.nc = nc;
    const w = new Float64Array(nc + 2).fill(y.defw), t = new Float64Array(nr + 2).fill(y.defh);
    for (const [a, b, p] of y.colw) for (let i = a; i <= Math.min(b, nc); i++) w[i] = p;
    for (const [a, b, p] of y.rowh) for (let i = a; i <= Math.min(b, nr); i++) t[i] = p;
    X = new Float64Array(nc + 2); Y = new Float64Array(nr + 2);
    for (let i = 1; i <= nc; i++) X[i + 1] = X[i] + w[i];
    for (let i = 1; i <= nr; i++) Y[i + 1] = Y[i] + t[i];
    size.style.width = X[nc + 1] * S.z + HW + 40 + "px"; size.style.height = Y[nr + 1] * S.z + HH + 40 + "px";
  }
  const find = (A, n, p) => { let a = 1, b = n; while (a < b) { const m = (a + b + 1) >> 1; if (A[m] <= p) a = m; else b = m - 1; } return a; };
  const fz = () => [Math.min(S.lay.freeze[0], S.nr), Math.min(S.lay.freeze[1], S.nc)];
  /** Position on the page -> {r, c, x, y in the sheet, head: col|row|all} */
  function hit(e) {
    const b = view.getBoundingClientRect(), px = e.clientX - b.left, py = e.clientY - b.top, z = S.z, [fr, fc] = fz();
    const x = (px - HW) / z, y = (py - HH) / z, sx = x < X[fc + 1] ? x : x + scroll.scrollLeft / z, sy = y < Y[fr + 1] ? y : y + scroll.scrollTop / z;
    return { px, py, x: sx, y: sy, r: find(Y, S.nr, Math.max(sy, 0)), c: find(X, S.nc, Math.max(sx, 0)), head: py < HH && px < HW ? "all" : py < HH ? "col" : px < HW ? "row" : null };
  }
  const place = (a) => ({ x: X[a[1]], y: Y[a[0]], w: X[Math.min(a[3], S.nc) + 1] - X[a[1]], h: Y[Math.min(a[2], S.nr) + 1] - Y[a[0]] });
  const cssBox = (p) => `left:${p.x * S.z}px;top:${p.y * S.z}px;width:${p.w * S.z}px;height:${p.h * S.z}px`;

  // ---------- drawing
  let frame = 0;
  function draw() { if (!frame) frame = requestAnimationFrame(() => { frame = 0; if (S.lay && S.lay.kind === "sheet" && document.contains(view)) paint(); }); }
  const measureCtx = document.createElement("canvas").getContext("2d"), widths = new Map();
  function wide(t, font) { const k = font + "\n" + t; let w = widths.get(k); if (w === undefined) { if (widths.size > 20000) widths.clear(); measureCtx.font = font; w = measureCtx.measureText(t).width; widths.set(k, w); } return w; }
  const LINE = { thin: "1px solid", medium: "2px solid", thick: "3px solid", double: "3px double", dashed: "1px dashed", dotted: "1px dotted", hair: "1px dotted", mediumDashed: "2px dashed", dashDot: "1px dashed", dashDotDot: "1px dashed", mediumDashDot: "2px dashed", mediumDashDotDot: "2px dashed", slantDashDot: "2px dashed" };
  const FF = (f) => `'${String(f || S.lay.font).replace(/["'\\;<>&]/g, "")}',Calibri,Carlito,'Microsoft YaHei','PingFang SC','Noto Sans CJK SC',Arial,sans-serif`;
  function lookAt(r, c, k) {
    let s = S.styles[k ? k.s : 0] || {};
    for (const t of S.lay.tables) if (t.look.c && inside(t.a, r, c)) {
      if (t.head && r === t.a[0]) s = { ...(t.look.kind === "Light" ? { b: true, bb: ["thin", t.look.c] } : { b: true, bg: t.look.c, c: "#FFFFFF" }), ...s };
      else if (t.look.bands && (r - t.a[0]) % 2 && !s.bg) s = { bg: tint(t.look.c, .86), ...s };
    }
    return k && k.m.c ? { ...s, ...k.m.c } : s;
  }
  const tint = (c, p) => "#" + [1, 3, 5].map((i) => { const v = parseInt(c.slice(i, i + 2), 16); return Math.round(v + (255 - v) * p).toString(16).padStart(2, "0"); }).join("");
  const empty = (r, c) => { const k = cell(r, c); return !k || (k.t === "" && !k.m.k); };
  function pane(p, r1, r2, c1, c2) {
    const z = S.z, bx = [], tx = [], done = new Set();
    if (S.lay.grid) {
      const x1 = X[c1] * z, x2 = X[c2 + 1] * z, y1 = Y[r1] * z, y2 = Y[r2 + 1] * z;
      for (let c = c1; c <= c2; c++) bx.push(`<div class="xs-g" style="left:${X[c + 1] * z - 1}px;top:${y1}px;width:1px;height:${y2 - y1}px"></div>`);
      for (let r = r1; r <= r2; r++) if (Y[r + 1] > Y[r]) bx.push(`<div class="xs-g" style="left:${x1}px;top:${Y[r + 1] * z - 1}px;width:${x2 - x1}px;height:1px"></div>`);
    }
    for (const [a, b, , s] of S.lay.colw) { const k = S.styles[s]; if (k && k.bg) for (let c = Math.max(a, c1); c <= Math.min(b, c2); c++) bx.push(`<div class="xs-c" style="${cssBox(place([r1, c, r2, c]))};background:${k.bg}"></div>`); }
    const one = (r, c, m) => {
      const k = cell(r, c), a = m || [r, c, r, c], q = place(a);
      if (!q.w || !q.h) return;
      const s = lookAt(r, c, k), mark = k && k.m.u;
      let st = "";
      if (s.bg) st += `background:${s.bg};`; else if (m) st += "background:#fff;";
      for (const [e, side] of [["bl", "left"], ["bt", "top"], ["br", "right"], ["bb", "bottom"]]) {
        let v = s[e]; if (!v && m && (e === "br" || e === "bb")) { const o = cell(e === "bb" ? a[2] : r, e === "br" ? a[3] : c); v = o && (S.styles[o.s] || {})[e]; }
        if (v) st += `border-${side}:${LINE[v[0]] || "1px solid"} ${v[1]};`; 
      }
      if (st) bx.push(`<div class="xs-c" style="left:${q.x * z - 1}px;top:${q.y * z - 1}px;width:${q.w * z + 1}px;height:${q.h * z + 1}px;${st}"></div>`);
      const cf = k && k.m.c;
      if (cf && cf.bar) bx.push(`<div class="xs-c" style="left:${(q.x + 2 + (q.w - 5) * cf.bar[0] / 100) * z}px;top:${(q.y + 2) * z}px;width:${(q.w - 5) * cf.bar[1] / 100 * z}px;height:${(q.h - 5) * z}px;background:linear-gradient(90deg,${cf.bar[2]},${tint(cf.bar[2], .45)})"></div>`);
      if (mark) tx.push(`<div class="xs-t" style="${cssBox(q)}"><i class="xs-ask" title="${esc(k.m.u === 2 ? L("公式算到了自己", "This formula refers to itself") : L("这一格要在 Excel 里才算得出来，这里是上次的结果", "Excel will work this out; here is the last result"))}"></i></div>`);
      if (!k || (k.t === "" && !(cf && cf.ic)) || (S.edit && S.edit.r === r && S.edit.c === c && S.edit.i === S.cur)) return;
      const kind = k.m.k, fs = (s.fs || S.lay.size) * 4 / 3 * z, H_ = s.h && s.h !== "general" ? s.h : kind === "n" ? "right" : kind === "b" || kind === "e" ? "center" : "left";
      const font = `${s.i ? "italic " : ""}${s.b ? "700 " : ""}${fs}px ${FF(s.ff)}`;
      let t = cf && cf.mute ? "" : k.t, box = { ...q }, wrap = s.w || H_ === "justify" || t.includes("\n") && s.w;
      if (!wrap) t = t.replace(/\n/g, "");
      if (!wrap && !s.rot && t) {
        const need = wide(t, font) / z + 7 + (s.ind || 0) * 9;
        if (need > q.w) {
          if (kind === "n" && !s.sh) t = "#".repeat(Math.max(1, Math.floor((q.w - 6) / (wide("#", font) / z))));
          else if (!m && (H_ === "left" || H_ === "center" || H_ === "right") && kind === "s") {
            let x2_ = c, x1_ = c, room = q.w;
            if (H_ !== "right") while (room < need * (H_ === "center" ? 2 : 1) && x2_ < S.nc && empty(r, x2_ + 1) && !mergeAt(r, x2_ + 1)) { x2_++; room += X[x2_ + 1] - X[x2_]; }
            if (H_ !== "left") { room = q.w; while (room < need * (H_ === "center" ? 2 : 1) && x1_ > 1 && empty(r, x1_ - 1) && !mergeAt(r, x1_ - 1)) { x1_--; room += X[x1_ + 1] - X[x1_]; } }
            box = place([r, x1_, r, x2_]);
            if (H_ === "center") { const l = q.x - box.x, g = box.x + box.w - q.x - q.w, o = Math.min(l, g); box = { x: q.x - o, y: q.y, w: q.w + 2 * o, h: q.h }; }
          }
        }
      }
      if (H_ === "fill" && t) t = t.repeat(Math.max(1, Math.floor((q.w - 4) / (wide(t, font) / z))));
      const link = S.lay.links.length && S.lay.links.some((x) => inside(x.a, r, c));
      let cs = `font:${font};line-height:1.24;justify-content:${{ right: "flex-end", center: "center", centerContinuous: "center", distributed: "center" }[H_] || "flex-start"};align-items:${{ top: "flex-start", center: "center", justify: "flex-start" }[s.v] || "flex-end"};text-align:${{ right: "right", center: "center", justify: "justify" }[H_] || "left"};`;
      const col = k.m.tc || s.c; if (col) cs += `color:${col};`;
      if (s.u || s.st) cs += `text-decoration:${s.u ? "underline " : ""}${s.st ? "line-through" : ""};`;
      if (s.ind) cs += `padding-${H_ === "right" ? "right" : "left"}:${(3 + s.ind * 9) * z}px;`;
      let inner = k.m.r && t ? k.m.r.map(([x, y]) => `<b style="font-weight:${y.b ? 700 : 400};${y.i ? "font-style:italic;" : ""}${y.c ? `color:${y.c};` : ""}${y.fs ? `font-size:${y.fs * 4 / 3 * z}px;` : ""}${y.va ? `vertical-align:${y.va === "superscript" ? "super" : "sub"};font-size:70%;` : ""}${y.u || y.st ? `text-decoration:${y.u ? "underline " : ""}${y.st ? "line-through" : ""}` : ""}">${esc(x)}</b>`).join("") : esc(t);
      let turn = "";
      if (s.rot === 255) turn = "writing-mode:vertical-rl;text-orientation:upright"; else if (s.rot) turn = `transform:rotate(${s.rot <= 90 ? -s.rot : s.rot - 90}deg);transform-origin:center`;
      const icon = cf && cf.ic ? `<b style="margin-right:auto;align-self:center;flex:none">${ico(cf.ic, 12 * z)}</b>` : "";
      tx.push(`<div class="xs-t${wrap ? " w" : ""}" style="${cssBox(box)};${cs}">${icon}<span${turn ? ` style="${turn}"` : ""}${link && !s.u ? ' style="text-decoration:underline"' : ""}>${inner}</span></div>`);
    };
    for (const m of S.lay.merges) if (meets(m, [r1, c1, r2, c2])) { one(m[0], m[1], m); done.add(m); }
    const covered = done.size ? (r, c) => { for (const m of done) if (inside(m, r, c)) return true; return false; } : () => false;
    // text that starts left of the screen may still be seen
    for (let r = r1; r <= r2; r++) {
      const row = S.rows.get(r); if (Y[r + 1] === Y[r]) continue;
      if (row) for (const c of Object.keys(row)) { const n = +c; if (n >= Math.max(c1 - 12, 1) && n <= c2 && !covered(r, n)) one(r, n); }
      if (S.lay.tables.length) for (const t of S.lay.tables) if (r >= t.a[0] && r <= t.a[2]) for (let c = Math.max(c1, t.a[1]); c <= Math.min(c2, t.a[3]); c++) if (!row || !row[c]) one(r, c);
    }
    const o = [];
    for (const n of S.lay.notes) if (inside([r1, c1, r2, c2], n[0], n[1])) { const q = place([n[0], n[1], n[0], n[1]]); o.push(`<div class="xs-note" style="left:${(q.x + q.w) * z - 9}px;top:${q.y * z}px"></div>`); }
    for (const v of S.lay.pivots) if (meets(v.a, [r1, c1, r2, c2])) o.push(`<div class="xs-ref" style="${cssBox(place(v.a))};border:1px dashed #7A7268" title="${esc(L("数据透视表 ", "Pivot table ") + v.name)}"></div>`);
    S.lay.draws.forEach((d, i) => { const q = drawBox(d); if (q.x < X[c2 + 1] && q.x + q.w > X[c1] && q.y < Y[r2 + 1] && q.y + q.h > Y[r1]) o.push(drawing(d, i, q)); });
    if (S.news && S.news.i === S.cur) for (const a of S.news.areas) if (meets(a, [r1, c1, r2, c2])) o.push(`<div class="xs-new" style="${cssBox(place(a))}"></div>`);
    if (S.news && S.news.i === S.cur) for (const n of S.news.now) if (inside([r1, c1, r2, c2], n.a[0], n.a[1])) o.push(`<div class="xs-new t" style="${cssBox(place(n.a))}">${esc(n.t)}</div>`);
    if (S.clip && S.clip.i === S.cur && S.clip.on) o.push(`<div class="xs-ants" style="${cssBox(place(S.clip.a))}"></div>`);
    for (const f of S.lay.filters) for (let c = Math.max(f.a[1], c1); c <= Math.min(f.a[3], c2); c++) if (f.a[0] >= r1 && f.a[0] <= r2 && X[c + 1] - X[c] > 20) o.push(`<button type="button" class="xs-dd${f.on.includes(c - f.a[1]) ? " on" : ""}" data-f="${f.a[0]},${c}" aria-label="${esc(L("筛选 ", "Filter ") + colName(c))}" title="${esc(L("筛选", "Filter"))}" tabindex="-1" style="left:${X[c + 1] * z - 20}px;top:${Y[f.a[0] + 1] * z - 20}px">${svg('<path d="M4 6l4 4 4-4"/>')}</button>`);
    // selection
    const act = mergeAt(S.r, S.c) || [S.r, S.c, S.r, S.c];
    for (const a of [...S.more, S.a]) if (refOf(a) !== refOf(act) || S.more.length) o.push(`<div class="xs-sel" style="${cssBox(place(a))}"></div>`);
    if (!S.edit) o.push(`<div class="xs-act" style="${cssBox(grown(place(act)))}"></div>`);
    if (S.fillTo) o.push(`<div class="xs-ants" style="${cssBox(place(S.fillTo))}"></div>`);
    for (const f of S.edit && S.edit.i === S.cur ? refsIn(input.value) : []) o.push(`<div class="xs-ref" style="${cssBox(place(f.a))};border-color:${f.c};background:${f.c}18"></div>`);
    if (!S.edit && !S.more.length && S.a[2] < MAXR && S.a[3] < MAXC) {
      const q = place(S.a);
      const here = (r, c) => inside([r1, c1, r2, c2], r, c), end = here(S.a[2], S.a[3]);
      if (!touch) end && o.push(`<div class="xs-fill" data-fill="1" title="${esc(L("拖动来填充", "Drag to fill"))}" style="left:${(q.x + q.w) * z - 6}px;top:${(q.y + q.h) * z - 6}px"></div>`);
      else o.push(!here(S.a[0], S.a[1]) ? "" : `<div class="xs-grab" data-grab="0" style="left:${q.x * z}px;top:${q.y * z}px"></div>`, !end ? "" : `<div class="xs-grab" data-grab="1" style="left:${(q.x + q.w) * z}px;top:${(q.y + q.h) * z}px"></div>`);
      const l = end && S.lay.lists.find((d) => d.list && d.a.some((a) => inside(a, S.r, S.c)));
      if (l) o.push(`<button type="button" class="xs-dd" data-list="1" tabindex="-1" aria-label="${esc(L("从列表里选", "Choose from the list"))}" style="left:${(q.x + q.w) * z + 2}px;top:${(q.y + q.h) * z - 19}px">${svg('<path d="M4 6l4 4 4-4"/>')}</button>`);
    }
    p.firstChild.innerHTML = bx.join("") + tx.join("") + o.join("");
  }
  const grown = (p) => ({ x: p.x - 1 / S.z, y: p.y - 1 / S.z, w: p.w + 1 / S.z, h: p.h + 1 / S.z });
  function ico([set, m, n], px) {
    const p = (m - 1) / Math.max(n - 1, 1), c = p < .34 ? "#D64545" : p < .67 ? "#E8A93A" : "#3C9A5F";
    if (/Arrows/.test(set)) return `<svg width="${px}" height="${px}" viewBox="0 0 12 12"><path d="M6 1l5 5H8v5H4V6H1z" fill="${/Gray/.test(set) ? "#7A7268" : c}" transform="rotate(${180 - 180 * p} 6 6)"/></svg>`;
    return `<svg width="${px}" height="${px}" viewBox="0 0 12 12"><circle cx="6" cy="6" r="5" fill="${c}"/></svg>`;
  }
  function paint() {
    if (frame) { cancelAnimationFrame(frame); frame = 0; }
    const W = scroll.clientWidth, V = scroll.clientHeight, z = S.z, [fr, fc] = fz();
    if (!W || !V) return;
    if (S.news && !document.querySelector(".xs-chg")) S.news = null;          // the panel that asked is closed
    view.style.width = W + "px"; view.style.height = V + "px";
    const sx = scroll.scrollLeft / z, sy = scroll.scrollTop / z, fw = X[fc + 1], fh = Y[fr + 1];
    const c1 = Math.max(find(X, S.nc, fw + sx), fc + 1), c2 = Math.min(find(X, S.nc, sx + (W - HW) / z), S.nc), r1 = Math.max(find(Y, S.nr, fh + sy), fr + 1), r2 = Math.min(find(Y, S.nr, sy + (V - HH) / z), S.nr);
    S.at = [r1, c1, r2, c2];
    if ((r2 >= S.nr - 2 && S.nr < MAXR && sy > 0) || (c2 >= S.nc - 1 && S.nc < MAXC && sx > 0)) { if (r2 >= S.nr - 2) S.nr = Math.min(MAXR, S.nr + 1000); if (c2 >= S.nc - 1) S.nc = Math.min(MAXC, S.nc + 26); measure(); }
    const put = (p, x, y, w, t, dx, dy) => { p.style.cssText = `left:${x}px;top:${y}px;width:${Math.max(w, 0)}px;height:${Math.max(t, 0)}px`; p.firstChild.style.transform = `translate(${-dx}px,${-dy}px)`; };
    const lx = HW + fw * z, ty = HH + fh * z;
    put(P.m, lx, ty, W - lx, V - ty, (fw + sx) * z, (fh + sy) * z); put(P.t, lx, HH, W - lx, fh * z, (fw + sx) * z, 0); put(P.l, HW, ty, fw * z, V - ty, 0, (fh + sy) * z); put(P.x, HW, HH, fw * z, fh * z, 0, 0);
    pane(P.m, r1, r2, c1, c2);
    if (fr) pane(P.t, 1, fr, c1, c2); else P.t.firstChild.innerHTML = "";
    if (fc) pane(P.l, r1, r2, 1, fc); else P.l.firstChild.innerHTML = "";
    if (fr && fc) pane(P.x, 1, fr, 1, fc); else P.x.firstChild.innerHTML = "";
    P.t.style.borderBottom = P.x.style.borderBottom = fr ? "1px solid #A39B90" : ""; P.l.style.borderRight = P.x.style.borderRight = fc ? "1px solid #A39B90" : "";
    const heads = (p, a, b, isCol) => { const A = isCol ? X : Y, on = (i) => [S.a, ...S.more].some((s) => (isCol ? i >= s[1] && i <= s[3] : i >= s[0] && i <= s[2])), full = (i) => [S.a, ...S.more].some((s) => (isCol ? i >= s[1] && i <= s[3] && s[0] === 1 && s[2] >= MAXR : i >= s[0] && i <= s[2] && s[1] === 1 && s[3] >= MAXC)); let t = ""; for (let i = a; i <= b; i++) { const w = A[i + 1] - A[i]; if (w) t += `<div class="xs-h${full(i) ? " all" : on(i) ? " on" : ""}" style="${isCol ? `left:${A[i] * z}px;top:0;width:${w * z}px;height:${HH}px` : `top:${A[i] * z}px;left:0;height:${w * z}px;width:${HW}px`}">${isCol ? colName(i) : i}</div>`; } p.firstChild.innerHTML = t; };
    put(H.c, lx, 0, W - lx, HH, (fw + sx) * z, 0); heads(H.c, c1, c2, true); put(H.cf, HW, 0, fw * z, HH, 0, 0); heads(H.cf, 1, fc, true);
    put(H.r, 0, ty, HW, V - ty, 0, (fh + sy) * z); heads(H.r, r1, r2, false); put(H.rf, 0, HH, HW, fh * z, 0, 0); heads(H.rf, 1, fr, false);
    H.all.style.cssText = `left:0;top:0;width:${HW}px;height:${HH}px`;
    putInput(); tip();
    want([[r1, c1, r2, c2], ...(fr ? [[1, c1, fr, c2]] : []), ...(fc ? [[r1, 1, r2, fc]] : []), ...(fr && fc ? [[1, 1, fr, fc]] : [])]);
  }
  /** The input stands on the active cell all the time, so Chinese input opens where the text goes. */
  function putInput() {
    const m = S.edit ? [S.edit.r, S.edit.c] : [S.r, S.c], a = mergeAt(...m) || [...m, ...m], q = place(a), [fr, fc] = fz(), z = S.z;
    const x = HW + (a[1] <= fc ? q.x * z : q.x * z - scroll.scrollLeft), y = HH + (a[0] <= fr ? q.y * z : q.y * z - scroll.scrollTop);
    if (S.edit && S.edit.i !== S.cur) { input.style.display = "none"; return; }
    const s = lookAt(...m, cell(...m)), w = Math.max(q.w * z + 1, 40), t = Math.max(q.h * z + 1, 20);
    input.style.cssText = `left:${Math.max(x - 1, S.edit ? 0 : -400)}px;top:${Math.max(y - 1, S.edit ? 0 : -100)}px;min-width:${w}px;height:${t}px;width:${w}px;font:${s.i ? "italic " : ""}${s.b ? "700 " : ""}${Math.max((s.fs || S.lay.size) * 4 / 3 * z, touch ? 16 : 11)}px/1.24 ${FF(s.ff)}`;
    if (S.edit) grow();
  }
  function grow() { if (!S.edit) return; const lines = input.value.split("\n"), font = input.style.font || getComputedStyle(input).font, w = Math.max(...lines.map((t) => wide(t, font))) + 16, room = scroll.clientWidth - parseFloat(input.style.left) - 8; input.style.width = Math.min(Math.max(w, parseFloat(input.style.minWidth)), Math.max(room, 60)) + "px"; input.style.height = "auto"; input.style.height = Math.max(input.scrollHeight + 3, 20) + "px"; }
  function tip() {
    const old = view.querySelector(".xs-tip"); if (old) old.remove();
    if (S.edit || S.drag) return;
    const n = S.lay.notes.find((x) => x[0] === S.r && x[1] === S.c), d = S.lay.lists.find((x) => x.say && x.a.some((a) => inside(a, S.r, S.c))), k = cell(S.r, S.c);
    const t = [n ? (n[3] ? n[3] + ":\n" : "") + n[2].replace(new RegExp("^" + n[3].replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ":\\n?"), "") : "", d ? (d.title ? d.title + "\n" : "") + d.say : "", k && k.m.u ? (k.m.u === 2 ? L("公式算到了自己（循环引用）。", "This formula refers to itself.") : L("Excel 会算：这条公式这里还不会，看到的是上次的结果。", "Excel will work it out: this formula is not known here, you see the last result.")) : ""].filter(Boolean).join("\n\n");
    if (!t) return;
    const q = place([S.r, S.c, S.r, S.c]), [fr, fc] = fz(), b = h("div", { class: "xs-tip", role: "note" }, t);
    b.style.left = Math.min(HW + (S.c <= fc ? q.x + q.w : q.x + q.w - scroll.scrollLeft / S.z) * S.z + 10, scroll.clientWidth - 200) + "px"; b.style.top = Math.max(HH + (S.r <= fr ? q.y : q.y - scroll.scrollTop / S.z) * S.z, HH) + "px";
    view.append(b);
  }

  // ---------- pictures and charts
  function drawBox(d) {
    const p = (q) => ({ x: X[Math.min(q[1], S.nc)] + Math.min(q[3], X[Math.min(q[1], S.nc) + 1] - X[Math.min(q[1], S.nc)]), y: Y[Math.min(q[0], S.nr)] + Math.min(q[2], Y[Math.min(q[0], S.nr) + 1] - Y[Math.min(q[0], S.nr)]) }), a = p(d.from);
    if (S.move && S.move.d === d) return { ...S.move.q };
    if (d.to) { const b = p(d.to); return { ...a, w: Math.max(b.x - a.x, 2), h: Math.max(b.y - a.y, 2) }; }
    return { ...a, w: (d.ext || [200, 120])[0], h: (d.ext || [200, 120])[1] };
  }
  function drawing(d, i, q) {
    const on = S.drawn === i ? " on" : "", st = `style="${cssBox(q)}" data-d="${i}"`;
    if (d.k === "pic") return `<div class="xs-d pic${on}" ${st}><img alt="${esc(d.name)}" src="/api/edit/${ed.id}/media?part=${encodeURIComponent(d.part)}" draggable="false"></div>`;
    if (d.k === "chart" && d.chart) return `<div class="xs-d${on}" ${st} role="img" aria-label="${esc(L("图表 ", "Chart ") + (d.chart.title || d.name))}">${chart(d.chart, q.w * S.z, q.h * S.z)}</div>`;
    if (d.k === "shape") return `<div class="xs-d shape${on}" ${st}><div style="background:${d.bg || "transparent"}">${esc(d.text)}</div></div>`;
    return `<div class="xs-d box${on}" ${st}><span>${esc(d.k === "chart" ? L("图表", "Chart") : L("图形或控件", "Shape or control"))}<br><b>${esc(d.name)}</b><br>${esc(L("留在文件里，在 Excel 里看", "Kept in the file, seen in Excel"))}</span></div>`;
  }
  const nice = (v) => { const e = 10 ** Math.floor(Math.log10(v)), n = v / e; return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * e; };
  const short = (v) => (Math.abs(v) >= 1e8 ? (v / 1e8).toFixed(1).replace(/\.0$/, "") + L("亿", "00M") : Math.abs(v) >= 1e4 ? (L(1, 0) ? (v / 1e4).toFixed(1).replace(/\.0$/, "") + "万" : (v / 1e3).toFixed(0) + "k") : String(+v.toPrecision(4)));
  function chart(c, w, t) {
    const out = [], ss = c.series, top = c.title ? 26 : 8, leg = c.legend && (ss.length > 1 || /pie|doughnut/i.test(ss[0].kind)) ? 20 : 0, B = t - 22 - leg, Lf = 44, R = w - 10;
    if (c.title) out.push(`<text class="h" x="${w / 2}" y="18" text-anchor="middle">${esc(c.title.slice(0, 60))}</text>`);
    const names = [];
    if (/pie|doughnut/i.test(ss[0].kind)) {
      const s = ss[0], v = s.v.map((x) => Math.max(x || 0, 0)), sum = v.reduce((a, b) => a + b, 0) || 1, cx = w / 2, cy = (top + t - leg) / 2, r = Math.max(Math.min(w, t - top - leg) / 2 - 8, 5), pal = ["#4472C4", "#ED7D31", "#A5A5A5", "#FFC000", "#5B9BD5", "#70AD47", "#264478", "#9E480E"]; let a = -Math.PI / 2;
      v.forEach((x, i) => { const b = a + x / sum * Math.PI * 2, f = s.pts[i] || pal[i % 8]; if (x) out.push(x === sum ? `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${f}"/>` : `<path d="M${cx} ${cy}L${cx + r * Math.cos(a)} ${cy + r * Math.sin(a)}A${r} ${r} 0 ${b - a > Math.PI ? 1 : 0} 1 ${cx + r * Math.cos(b)} ${cy + r * Math.sin(b)}Z" fill="${f}" stroke="#fff"/>`); a = b; names.push([s.cat[i] ?? i + 1, f]); });
      if (/doughnut/i.test(s.kind)) out.push(`<circle cx="${cx}" cy="${cy}" r="${r * .55}" fill="#fff"/>`);
    } else {
      const stack = ss.some((s) => /stacked/i.test(s.stack || "")), full = ss.some((s) => /percentStacked/i.test(s.stack || "")), n = Math.max(...ss.map((s) => s.v.length), 1), cats = ss.find((s) => s.cat.length)?.cat || [], flat = ss[0].dir === "bar", xy = ss[0].kind === "scatter" || ss[0].kind === "bubble";
      const val = (s, i) => (full ? (s.v[i] || 0) / (ss.reduce((a, x) => a + Math.abs(x.v[i] || 0), 0) || 1) : s.v[i]);
      let lo = 0, hi = 0; for (let i = 0; i < n; i++) { let p = 0, m = 0; for (const s of ss) { const v = val(s, i); if (v == null) continue; if (stack && s.kind !== "line") { if (v > 0) p += v; else m += v; } else { hi = Math.max(hi, v); lo = Math.min(lo, v); } } hi = Math.max(hi, p); lo = Math.min(lo, m); }
      const step = nice((hi - lo || 1) / 5); hi = Math.ceil(hi / step - 1e-9) * step || step; lo = Math.floor(lo / step + 1e-9) * step;
      const l = flat ? 74 : Lf, U = (v) => (flat ? l + (v - lo) / (hi - lo) * (R - l) : B - (v - lo) / (hi - lo) * (B - top));
      for (let v = lo; v <= hi + step / 2; v += step) { const p = U(v), tx = full ? Math.round(v * 100) + "%" : short(v); out.push(flat ? `<path d="M${p} ${top}V${B}" stroke="#E6E1D8"/><text x="${p}" y="${B + 14}" text-anchor="middle">${tx}</text>` : `<path d="M${l} ${p}H${R}" stroke="#E6E1D8"/><text x="${l - 5}" y="${p + 4}" text-anchor="end">${tx}</text>`); }
      const band = (flat ? B - top : R - l) / n, bars = ss.filter((s) => s.kind === "bar"), up = new Float64Array(n), down = new Float64Array(n), xs = xy ? ss.flatMap((s) => s.cat.filter((x) => typeof x === "number")) : [], x0 = Math.min(...xs, Infinity), x1 = Math.max(...xs, -Infinity);
      const every = Math.max(1, Math.ceil(n / Math.max(1, (flat ? B - top : R - l) / (flat ? 15 : 52))));
      if (!xy) for (let i = 0; i < n; i += every) out.push(flat ? `<text x="${l - 5}" y="${B - band * (i + .5) + 4}" text-anchor="end">${esc(String(cats[i] ?? i + 1).slice(0, 9))}</text>` : `<text x="${l + band * (i + .5)}" y="${B + 14}" text-anchor="middle">${esc(String(cats[i] ?? i + 1).slice(0, 8))}</text>`);
      ss.forEach((s) => {
        names.push([s.name, s.c]);
        if (s.kind === "bar") {
          const j = bars.indexOf(s), g = band * .72 / (stack ? 1 : bars.length);
          s.v.forEach((_, i) => { const v = val(s, i); if (!v) return; const from = stack ? (v > 0 ? up[i] : down[i]) : Math.max(lo, 0), to = stack ? from + v : v; if (stack) { if (v > 0) up[i] = to; else down[i] = to; } const p = U(from), q = U(to), o = (flat ? B - band * (i + 1) : l + band * i) + band * .14 + (stack ? 0 : (flat ? bars.length - 1 - j : j) * g), f = s.pts[i] || s.c; out.push(flat ? `<rect x="${Math.min(p, q)}" y="${o}" width="${Math.abs(q - p)}" height="${g * .94}" fill="${f}"/>` : `<rect x="${o}" y="${Math.min(p, q)}" width="${g * .94}" height="${Math.abs(q - p)}" fill="${f}"/>`); });
        } else {
          const pts = s.v.map((v, i) => { v = val(s, i); if (v == null) return null; if (stack && s.kind === "area") { up[i] += v; v = up[i]; } return [xy && typeof s.cat[i] === "number" ? l + 8 + (s.cat[i] - x0) / (x1 - x0 || 1) * (R - l - 16) : l + band * (i + .5), U(v)]; }).filter(Boolean);
          if (xy) pts.forEach((p) => out.push(`<circle cx="${p[0]}" cy="${p[1]}" r="3" fill="${s.c}"/>`));
          else if (pts.length) { const d = "M" + pts.map((p) => p.join(" ")).join("L"); out.push(s.kind === "area" ? `<path d="${d}L${pts[pts.length - 1][0]} ${U(0)}L${pts[0][0]} ${U(0)}Z" fill="${s.c}" opacity=".55"/>` : `<path d="${d}" fill="none" stroke="${s.c}" stroke-width="2"/>`); }
        }
      });
    }
    if (leg) { let x = 10; for (const [nm, f] of names) { const s = String(nm).slice(0, 14), k = 22 + wide(s, "11px Arial"); if (x + k > w) break; out.push(`<rect x="${x}" y="${t - 15}" width="9" height="9" fill="${f}"/><text x="${x + 13}" y="${t - 7}">${esc(s)}</text>`); x += k; } }
    return `<svg width="${w}" height="${t}" aria-hidden="true">${out.join("")}</svg>`;
  }

  // ---------- cells from the server
  const waiting = new Set();
  function want(areas) {
    const v = S.ver, i = S.cur;
    for (const a of areas) for (let r = Math.floor((a[0] - 1) / TR); r <= Math.floor((a[2] - 1) / TR); r++) for (let c = Math.floor(Math.max(a[1] - 13, 0) / TC); c <= Math.floor((a[3] - 1) / TC); c++) {
      const k = `${r},${c}`; if (S.have.has(k) || waiting.has(k) || r * TR >= S.lay.rows || c * TC >= S.lay.cols) continue;
      waiting.add(k); tile(r, c, v, i).then((ok) => { waiting.delete(k); if (ok) draw(); }, (e) => { waiting.delete(k); if (v === S.ver) fail(e); });
    }
  }
  async function tile(r, c, v, i, into) {
    const j = await ed.view({ sheet: i, ref: `${at(r * TR + 1, c * TC + 1)}:${at(Math.min((r + 1) * TR, MAXR), Math.min((c + 1) * TC, MAXC))}` });
    if (v !== S.ver || i !== S.cur) return false;
    take(j, into || S); (into || S).have.add(`${r},${c}`); return true;
  }
  function take(j, into) { Object.assign(S.styles, j.styles); for (const [r, c, t, s, m] of j.cells) { let row = into.rows.get(r); if (!row) into.rows.set(r, row = {}); row[c] = { t, s, m: m || {} }; } }
  async function refresh(step) {
    if (ed.busy) return;
    const v = ++S.ver; waiting.clear();
    const o = await ed.view(); if (v !== S.ver) return;
    S.tabs = o.sheets; S.names = o.names; S.macros = o.macros;
    let i = S.name == null ? o.active : o.sheets.findIndex((s) => s.name === (S.next ?? S.name)); if (i < 0) i = Math.min(S.cur, o.sheets.length - 1); S.next = null;
    const moved = i !== S.cur || S.name == null; S.cur = i; S.name = o.sheets[i].name;
    if (moved) recall();
    const fresh = { rows: new Map(), have: new Set() }, a = moved || !S.at ? null : S.at;
    const lay = await ed.view({ sheet: i }); if (v !== S.ver) return;
    S.first = S.first || lay;
    if (lay.kind === "sheet") {
      const [fr, fc] = lay.freeze, need = new Set(), add = (b) => { for (let r = Math.floor((b[0] - 1) / TR); r <= Math.floor((b[2] - 1) / TR); r++) for (let c = Math.floor(Math.max(b[1] - 13, 0) / TC); c <= Math.floor((b[3] - 1) / TC); c++) if (r * TR < lay.rows && c * TC < lay.cols) need.add(`${r},${c}`); };
      const s = a || [Math.max(S.r - 40, 1), 1, S.r + 40, 26]; add(s); if (fr) add([1, s[1], fr, s[3]]); if (fc) add([s[0], 1, s[2], fc]); add([S.r, S.c, S.r, S.c]);
      Object.assign(S.styles, lay.styles);
      const ok = await Promise.all([...need].map((k) => tile(...k.split(",").map(Number), v, i, fresh))); if (v !== S.ver || ok.includes(false)) return;
    }
    S.lay = lay; S.rows = fresh.rows; S.have = fresh.have;
    if (S.fresh) { S.fresh = false; S.r = lay.at ? lay.at[0] : 1; S.c = lay.at ? lay.at[1] : 1; S.a = [S.r, S.c, S.r, S.c]; }
    footer();
    if (lay.kind !== "sheet") { other(lay); return; }
    scroll.style.display = ""; const x = body.querySelector(".xs-other"); if (x) x.remove();
    S.nr = moved ? 0 : S.nr; S.nc = moved ? 0 : S.nc; measure();
    if (moved) { const p = S.seen[S.name]; scroll.scrollTop = p ? p.t : 0; scroll.scrollLeft = p ? p.l : 0; if (!p) show(S.r, S.c, true); }
    paint(); said(); tools(); stats(); focus();
  }
  function other(lay) { scroll.style.display = "none"; const o = body.querySelector(".xs-other"); if (o) o.remove(); const w = Math.min(body.clientWidth - 40, 900), t = Math.min(body.clientHeight - 60, 520); body.append(h("div", { class: "xs-other", style: "padding:20px;overflow:auto;height:100%;box-sizing:border-box;color:#1F1C18" }, lay.chart ? h("div", { class: "xs-d", style: `position:static;width:${w}px;height:${t}px`, html: chart(lay.chart, w, t) }) : null, h("p", {}, lay.kind === "chart" ? L("这一页是一张图表。这里只能看，要改请用 Excel。", "This tab is a chart. It can only be seen here; change it in Excel.") : L("这一页是 Excel 的特殊页，这里看不到，但会留在文件里。", "This tab is a special sheet of Excel. It cannot be seen here but stays in the file.")))); tools(); sums.replaceChildren(); }
  const keep = () => { if (S.name != null) S.seen[S.name] = { r: S.r, c: S.c, a: S.a, t: scroll.scrollTop, l: scroll.scrollLeft }; };
  function recall() { const p = S.seen[S.name]; S.more = []; S.drawn = null; S.at = null; if (p) { S.r = p.r; S.c = p.c; S.a = p.a; } else { S.r = S.c = 1; S.a = [1, 1, 1, 1]; S.fresh = true; } }
  async function goTab(i) { if (i === S.cur && S.lay) return; keep(); S.next = S.tabs[i].name; S.news = null; await refresh(null).catch(fail); }

  // ---------- steps
  const NOCLIP = new Set(["insert", "delete", "tab", "sort", "filter", "dedupe", "many", "copy"]);
  async function step(s, o) {
    s = { sheet: S.cur, ...s }; S.news = null;
    if (NOCLIP.has(s.do) && S.clip) S.clip = S.clip.cut || s.do !== "copy" ? null : S.clip;
    try { await ed.step(s, o); return true; } catch (e) { return false; }
  }
  const optimistic = (r, c, t) => { let row = S.rows.get(r); if (!row) S.rows.set(r, row = {}); const old = row[c]; if (t === "") { if (old) row[c] = { t: "", s: old.s, m: {} }; } else row[c] = { t: t[0] === "'" ? t.slice(1) : t, s: old ? old.s : 0, m: { k: /^[+-]?[\d,.]+%?$/.test(t) ? "n" : "s", e: t } }; };

  // ---------- selection
  function show(r, c, now) {
    const [fr, fc] = fz(), z = S.z, V = scroll.clientHeight - HH, W = scroll.clientWidth - HW, q = place([r, c, r, c]);
    if (r > S.nr || c > S.nc) { S.nr = Math.max(S.nr, Math.min(r + 100, MAXR)); S.nc = Math.max(S.nc, Math.min(c + 10, MAXC)); measure(); return show(r, c, now); }
    if (r > fr) { const a = (q.y - Y[fr + 1]) * z, b = (q.y + q.h) * z - V; if (scroll.scrollTop > a) scroll.scrollTop = a; else if (scroll.scrollTop < b) scroll.scrollTop = Math.min(b + 4, a); }
    if (c > fc) { const a = (q.x - X[fc + 1]) * z, b = (q.x + q.w) * z - W; if (scroll.scrollLeft > a) scroll.scrollLeft = a; else if (scroll.scrollLeft < b) scroll.scrollLeft = Math.min(b + 4, a); }
  }
  function expand(a) { let x = a.slice(), hit = true; if (x[2] >= MAXR || x[3] >= MAXC) return x; while (hit) { hit = false; for (const m of S.lay.merges) if (meets(m, x) && !(m[0] >= x[0] && m[1] >= x[1] && m[2] <= x[2] && m[3] <= x[3])) { x = [Math.min(x[0], m[0]), Math.min(x[1], m[1]), Math.max(x[2], m[2]), Math.max(x[3], m[3])]; hit = true; } } return x; }
  function select(r, c, a, o) {
    const m = mergeAt(r, c); if (m && !(o && o.raw)) { r = m[0]; c = m[1]; }
    S.r = r; S.c = c; S.a = expand(a || m || [r, c, r, c]); S.drawn = null; if (!(o && o.add)) S.more = [];
    if (!(o && o.stay)) show(o && o.end ? o.end[0] : r, o && o.end ? o.end[1] : c); draw(); said(); tools(); stats(); if (S.onSel) S.onSel();
  }
  function said() { const k = cell(S.r, S.c), t = k ? k.m.e ?? k.t : ""; nameBox.value = S.a[0] === S.a[2] && S.a[1] === S.a[3] || mergeAt(S.r, S.c) ? at(S.r, S.c) : S.drag ? `${S.a[2] - S.a[0] + 1}R x ${S.a[3] - S.a[1] + 1}C` : at(S.r, S.c); if (!S.edit) { fx.value = t; fx.classList.remove("tall"); input.value = ""; } input.setAttribute("aria-label", `${at(S.r, S.c)} ${k ? k.t : L("空", "empty")}`); if (!touch) live.textContent = `${at(S.r, S.c)} ${k ? k.t : ""}`.slice(0, 120); }
  let sumT = 0, sumN = 0;
  function stats() {
    clearTimeout(sumT); const one = S.a[0] === S.a[2] && S.a[1] === S.a[3] && !S.more.length, n = ++sumN; if (one) { sums.replaceChildren(); return; }
    sumT = setTimeout(async () => { try { const j = await ed.view({ sheet: S.cur, sum: selAll() }); if (n !== sumN) return; const it = (a, b) => h("span", {}, a + " ", h("b", {}, b)); sums.replaceChildren(...(j.nums ? [it(L("求和", "Sum"), j.sum), it(L("平均", "Average"), j.avg), it(L("最小", "Min"), j.min), it(L("最大", "Max"), j.max)] : []), ...(j.count ? [it(L("计数", "Count"), j.count)] : [])); } catch (e) { sums.replaceChildren(); } }, 160);
  }
  const focus = () => { if (!document.contains(input) || S.edit && document.activeElement === fx) return; const a = document.activeElement; if (a && a !== input && (a.closest(".e-side") || a.closest(".xs-menu") || a === nameBox)) return; input.focus({ preventScroll: true }); };
  const back = () => { input.focus({ preventScroll: true }); };

  // ---------- editing a cell
  function begin(mode, text, bar_) {
    if (S.lay.kind !== "sheet") return;
    const k = cell(S.r, S.c); S.edit = { r: S.r, c: S.c, i: S.cur, mode, was: k ? k.m.e ?? k.t : "" };
    const t = text ?? S.edit.was; if (text !== "") input.value = t; fx.value = t; fx.classList.toggle("tall", t.length > 90 || t.includes("\n"));
    input.classList.remove("off"); input.inputMode = "text"; show(S.r, S.c); paint();
    if (!bar_) { back(); input.setSelectionRange(input.value.length, input.value.length); }
    hint();
  }
  function typedIn() { if (!S.edit) { const t = input.value; if (!t) return; begin("enter", t); } fx.value = input.value; S.pick = null; grow(); hint(); draw(); }
  function stop() { S.edit = null; S.pick = null; input.classList.add("off"); input.value = ""; if (touch) input.inputMode = "none"; closeMenu(); fx.classList.remove("tall"); }
  function cancel() { const e = S.edit; stop(); if (e && e.i !== S.cur) goTab(e.i); paint(); said(); back(); }
  function commit(dr, dc, all) {
    const e = S.edit; if (!e) return; const t = input.value; stop();
    if (e.i !== S.cur) { S.next = S.tabs[e.i].name; }
    if (all && (S.a[0] !== S.a[2] || S.a[1] !== S.a[3])) step({ do: "set", ref: sel(), text: t });
    else if (t !== e.was) { if (e.i === S.cur) optimistic(e.r, e.c, t); step({ do: "set", sheet: e.i, at: at(e.r, e.c), cells: [[t]] }); }
    else if (e.i !== S.cur) refresh(null).catch(fail);
    if (dr || dc) nudge(dr, dc); else { draw(); said(); }
    back();
  }
  /** Tab and Enter: inside a selected block they go round in it; after Tab Tab Enter the next row starts where the tabs began. */
  function nudge(dr, dc) {
    const a = S.a;
    if ((a[0] !== a[2] || a[1] !== a[3]) && !mergeAt(S.r, S.c) && a[2] < MAXR && a[3] < MAXC) {
      let r = S.r + dr, c = S.c + dc; if (dc) { if (c > a[3]) { c = a[1]; r++; } else if (c < a[1]) { c = a[3]; r--; } } else { if (r > a[2]) { r = a[0]; c++; } else if (r < a[0]) { r = a[2]; c--; } }
      if (r > a[2]) r = a[0]; if (r < a[0]) r = a[2]; if (c > a[3]) c = a[1]; if (c < a[1]) c = a[3];
      S.r = r; S.c = c; show(r, c); draw(); said(); return;
    }
    if (dc > 0 && !dr) { S.tabFrom = S.tabFrom || S.c; const f = S.tabFrom; go(0, 1); S.tabFrom = f; } else if (dr > 0 && S.tabFrom) { const f = S.tabFrom; go(1, 0); select(S.r, f); S.tabFrom = null; } else go(dr, dc);
  }
  function go(dr, dc, ext) {
    S.tabFrom = null; const m = ext ? null : mergeAt(S.r, S.c); let r, c;
    if (ext) { const e = far(); r = e[0]; c = e[1]; } else { r = m && dr > 0 ? m[2] : S.r; c = m && dc > 0 ? m[3] : S.c; }
    const lim = (v, n) => Math.min(Math.max(v, 1), n); r = lim(r + dr, MAXR); c = lim(c + dc, MAXC);
    while (r > 1 && r < S.nr && Y[r + 1] === Y[r] && dr) r += Math.sign(dr); while (c > 1 && c < S.nc && X[c + 1] === X[c] && dc) c += Math.sign(dc);
    if (r > S.nr - 2 || c > S.nc - 2) { S.nr = Math.max(S.nr, Math.min(r + 200, MAXR)); S.nc = Math.max(S.nc, Math.min(c + 10, MAXC)); measure(); }
    if (ext) select(S.r, S.c, [Math.min(S.r, r), Math.min(S.c, c), Math.max(S.r, r), Math.max(S.c, c)], { end: [r, c] }); else select(r, c);
  }
  const far = () => [S.a[0] < S.r ? S.a[0] : S.a[2], S.a[1] < S.c ? S.a[1] : S.a[3]];
  async function jump(way, ext) { const [r, c] = ext ? far() : [S.r, S.c]; try { const [y, x] = (await ed.view({ sheet: S.cur, jump: at(r, c), way })).at; const r2 = y >= MAXR && r < S.lay.rows + 1 ? Math.max(S.lay.rows, r) : y, c2 = x >= MAXC && c < S.lay.cols + 1 ? Math.max(S.lay.cols, c) : x; if (r2 > S.nr || c2 > S.nc) { S.nr = Math.max(S.nr, Math.min(r2 + 50, MAXR)); S.nc = Math.max(S.nc, Math.min(c2 + 5, MAXC)); measure(); } if (ext) select(S.r, S.c, [Math.min(S.r, r2), Math.min(S.c, c2), Math.max(S.r, r2), Math.max(S.c, c2)], { end: [r2, c2] }); else select(r2, c2); } catch (e) { fail(e); } }

  // ---------- references while a formula is written
  const HUES = ["#2A62C9", "#B0362B", "#7B3FB5", "#1E7F4B", "#B8660B", "#0E7C8C"];
  function refsIn(t) { if (t[0] !== "=") return []; const out = [], re = /"[^"]*"|((?:'[^']+'|[^\s'"!(),;:+\-*/^&=<>%{}]+)!)?(\$?[A-Za-z]{1,3}\$?\d{1,7}(?::\$?[A-Za-z]{1,3}\$?\d{1,7})?)(?![\w(])/g; let m; while ((m = re.exec(t)) && out.length < 12) { if (!m[2]) continue; const n = m[1] ? m[1].slice(0, -1).replace(/^'|'$/g, "") : S.tabs[S.edit.i].name, a = parseRef(m[2].replace(/\$/g, "")); if (a && n === S.name) out.push({ a, c: HUES[out.length % 6] }); } return out; }
  const field = () => (document.activeElement === fx ? fx : input);
  function canPick() { const f = field(), t = f.value, p = f.selectionStart; return S.edit && t[0] === "=" && (S.pick || /[=+\-*/^&<>(,:;]\s*$/.test(t.slice(0, p))); }
  function pickRef(a) {
    const f = field(), name = S.tabs[S.cur].name, pre = S.cur === S.edit.i ? "" : (/^[^\W\d][\w.]*$/u.test(name) || /^[\u4e00-\u9fff\w]+$/.test(name) && !/^\d/.test(name) ? name : `'${name.replace(/'/g, "''")}'`) + "!", t = pre + refOf(a), from = S.pick ? S.pick[0] : f.selectionStart, to = S.pick ? S.pick[1] : f.selectionEnd;
    f.value = f.value.slice(0, from) + t + f.value.slice(to); S.pick = [from, from + t.length]; f.setSelectionRange(S.pick[1], S.pick[1]); (f === fx ? input : fx).value = f.value; S.edit.mode = "enter"; grow(); draw();
  }
  function dollars() { const f = field(), t = f.value, p = f.selectionStart, re = /\$?[A-Za-z]{1,3}\$?\d{1,7}/g; let m; while ((m = re.exec(t))) if (m.index <= p && m.index + m[0].length >= p) { const [, a, c, b, r] = /(\$?)([A-Za-z]+)(\$?)(\d+)/.exec(m[0]), n = { "": "$$", "$$": "_$", "_$": "$_", "$_": "" }[(a || (b ? "_" : "")) + (b || (a ? "_" : ""))] ?? "", w = (n[0] === "$" ? "$" : "") + c + (n[1] === "$" ? "$" : "") + r; f.value = t.slice(0, m.index) + w + t.slice(m.index + m[0].length); f.setSelectionRange(m.index + w.length, m.index + w.length); input.value = fx.value = f.value; return; } }
  const FN = `SUM|数字, ...|求和|Adds numbers;SUMIFS|求和列, 条件列, 条件, ...|按条件求和|Adds what meets conditions;SUMIF|条件列, 条件, 求和列|按一个条件求和|Adds what meets a condition;COUNT|数字, ...|数有几个数字|Counts numbers;COUNTA|区域|数不空的格子|Counts filled cells;COUNTIF|区域, 条件|按条件数个数|Counts what meets a condition;COUNTIFS|条件列, 条件, ...|按多个条件数个数|Counts by several conditions;AVERAGE|数字, ...|平均值|Average;AVERAGEIF|条件列, 条件, 平均列|按条件求平均|Average by a condition;AVERAGEIFS|平均列, 条件列, 条件, ...|按多个条件求平均|Average by conditions;MAX|数字, ...|最大|Largest;MIN|数字, ...|最小|Smallest;MAXIFS|列, 条件列, 条件|按条件取最大|Largest by condition;MINIFS|列, 条件列, 条件|按条件取最小|Smallest by condition;IF|条件, 对的时候, 不对的时候|如果|If;IFS|条件1, 结果1, ...|多个如果|Several ifs;IFERROR|公式, 出错时|出错时用别的|Another value for an error;AND|条件, ...|都满足|All are true;OR|条件, ...|有一个满足|One is true;NOT|条件|相反|The opposite;ROUND|数字, 位数|四舍五入|Rounds;ROUNDUP|数字, 位数|向上取|Rounds up;ROUNDDOWN|数字, 位数|向下取|Rounds down;INT|数字|取整|Whole number;MOD|数字, 除数|余数|Remainder;ABS|数字|绝对值|Without sign;XLOOKUP|找什么, 在哪列找, 返回哪列, 找不到时|查找|Looks up;VLOOKUP|找什么, 表, 第几列, FALSE|按列查找|Looks up in a table;INDEX|区域, 行, 列|取第几个|Value at a place;MATCH|找什么, 区域, 0|在第几个|Place of a value;SUMPRODUCT|区域, 区域|相乘再求和|Multiplies and adds;SUBTOTAL|9, 区域|只算看得到的行|Counts only rows in sight;RANK|数字, 区域|排第几|Rank;LARGE|区域, 第几|第几大|n-th largest;SMALL|区域, 第几|第几小|n-th smallest;MEDIAN|数字, ...|中位数|Median;TODAY||今天|Today;NOW||现在|Now;DATE|年, 月, 日|日期|A date;YEAR|日期|年|Year;MONTH|日期|月|Month;DAY|日期|日|Day;WEEKDAY|日期, 2|星期几|Weekday;EDATE|日期, 月数|几个月后|Months later;EOMONTH|日期, 0|月底|End of the month;DATEDIF|开始, 结束, "d"|相差多少|Difference of dates;NETWORKDAYS|开始, 结束|工作日天数|Working days;WORKDAY|开始, 天数|几个工作日后|Working days later;TEXT|数字, "格式"|按格式变成文字|Number as text;VALUE|文字|变成数字|Text as number;LEFT|文字, 几个|左边几个字|First letters;RIGHT|文字, 几个|右边几个字|Last letters;MID|文字, 从第几个, 几个|中间几个字|Letters inside;LEN|文字|几个字|Length;TRIM|文字|去掉多余空格|Removes spaces;SUBSTITUTE|文字, 旧, 新|替换文字|Replaces text;FIND|找什么, 文字|在第几个字|Place in a text;CONCAT|文字, ...|连起来|Joins;TEXTJOIN|"、", TRUE, 区域|用符号连起来|Joins with a sign;UNIQUE|区域|不重复的|Without repeats;FILTER|区域, 条件|符合条件的行|Rows that meet a condition;SORT|区域, 第几列, 1|排好序的|Sorted`.split(";").map((x) => x.split("|"));
  function hint() {
    const f = field(), t = f.value.slice(0, f.selectionStart); if (!S.edit || t[0] !== "=") return closeMenu();
    const w = /(?:^|[=+\-*/^&<>(,;:\s])([A-Za-z][A-Za-z.]*)$/.exec(t); if (!w) return closeMenu();
    const got = FN.filter((x) => x[0].startsWith(w[1].toUpperCase())).slice(0, 8); if (!got.length || /^[A-Za-z]{1,3}$/.test(w[1]) && got.length > 7 && w[1].length < 2) return closeMenu();
    menu(f, got.map(([n, a, zh, en], i) => ({ t: n, k: L(zh, en), title: `${n}(${a})`, on: !i, run: () => { const p = f.selectionStart, s = f.value.slice(0, p - w[1].length) + n + "(" + f.value.slice(p); f.value = s; const q = p - w[1].length + n.length + 1; f.focus(); f.setSelectionRange(q, q); input.value = fx.value = s; closeMenu(); grow(); draw(); } })), { quiet: true });
  }

  // ---------- keys
  function key(e) {
    if (e.isComposing || e.keyCode === 229) return false;
    const t = e.target, mine = t === input || t === fx || t === document.body || main.contains(t) && !t.closest(".xs-bar,.xs-foot") && t !== nameBox, ctrl = e.ctrlKey || e.metaKey, k = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    if (S.menu && menuKey(e)) return true;
    if (!mine || !S.lay || S.lay.kind !== "sheet") return false;
    if (S.edit) {
      if (e.key === "Escape") { cancel(); return true; }
      if (e.key === "Enter" && e.altKey) { const f = field(); f.setRangeText("\n", f.selectionStart, f.selectionEnd, "end"); input.value = fx.value = f.value; grow(); return true; }
      if (e.key === "Enter") { if (ctrl) commit(0, 0, true); else commit(e.shiftKey ? -1 : 1, 0); return true; }
      if (e.key === "Tab") { commit(0, e.shiftKey ? -1 : 1); return true; }
      if (e.key === "F4") { dollars(); return true; }
      if (e.key === "F2") { S.edit.mode = S.edit.mode === "edit" ? "enter" : "edit"; return true; }
      const d = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[e.key];
      if (d && S.edit.mode === "enter" && t !== fx && !ctrl) { if (canPick()) { const p = S.pickAt && S.pick ? S.pickAt : [S.edit.r, S.edit.c]; S.pickAt = [Math.max(p[0] + d[0], 1), Math.max(p[1] + d[1], 1)]; pickRef([...S.pickAt, ...S.pickAt]); } else commit(...d); return true; }
      return false;
    }
    const d = { ArrowUp: [-1, 0, "up"], ArrowDown: [1, 0, "down"], ArrowLeft: [0, -1, "left"], ArrowRight: [0, 1, "right"] }[e.key];
    if (d) { if (e.altKey) { if (e.key === "ArrowDown") { choose(); return true; } return false; } if (ctrl) jump(d[2], e.shiftKey); else go(d[0], d[1], e.shiftKey); return true; }
    const page = Math.max(1, S.at[2] - S.at[0] - 1);
    if (e.key === "Enter") { nudge(e.shiftKey ? -1 : 1, 0); return true; }
    if (e.key === "Tab") { nudge(0, e.shiftKey ? -1 : 1); return true; }
    if (e.key === "Escape") { S.clip = null; S.news = null; S.drawn = null; draw(); return true; }
    if (e.key === "F2") { begin("edit"); return true; }
    if (e.key === "Delete" || e.key === "Backspace") { if (S.drawn != null) dropDrawing(); else if (e.key === "Backspace") { input.value = ""; begin("enter", ""); fx.value = input.value = ""; } else clear("contents"); return true; }
    if (e.key === "Home") { if (ctrl) { const f = S.lay.freeze; select(f[0] + 1, f[1] + 1); } else go(0, 1 - S.c, e.shiftKey); return true; }
    if (e.key === "End" && ctrl) { select(Math.max(S.lay.rows, 1), Math.max(S.lay.cols, 1)); return true; }
    if (e.key === "PageDown" || e.key === "PageUp") { const s = e.key === "PageDown" ? 1 : -1; if (ctrl) { const v = S.tabs.filter((x) => x.state === "visible"), n = v[v.findIndex((x) => x.i === S.cur) + s]; if (n) goTab(n.i); } else if (e.altKey) go(0, s * Math.max(1, S.at[3] - S.at[1]), e.shiftKey); else { scroll.scrollTop += s * scroll.clientHeight * .9; go(s * page, 0, e.shiftKey); } return true; }
    if (e.key === " " && (ctrl || e.shiftKey)) { select(S.r, S.c, ctrl && e.shiftKey ? [1, 1, MAXR, MAXC] : ctrl ? [1, S.a[1], MAXR, S.a[3]] : [S.a[0], 1, S.a[2], MAXC], { stay: true, raw: true }); return true; }
    if (e.altKey && (e.key === "=" || e.code === "Equal")) { total("SUM"); return true; }
    if (e.key === "ContextMenu" || (e.shiftKey && e.key === "F10")) { context(); return true; }
    if (!ctrl) return false;
    if (k === "z" && !e.shiftKey) { if (ed.m.undo) ed.go(ed.m.now - 1).catch(fail); return true; }
    if (k === "y" || (k === "z" && e.shiftKey)) { if (ed.m.redo) ed.go(ed.m.now + 1).catch(fail); return true; }
    if (k === "a") { all(); return true; }
    if (k === "b" || k === "i" || k === "u") { flip(k); return true; }
    if (k === "f" || k === "h") { finder(k === "h"); return true; }
    if (k === "d" || k === "r") { const a = S.a, down = k === "d"; if (down ? a[0] === a[2] : a[1] === a[3]) { if ((down ? a[0] : a[1]) > 1) step({ do: "copy", ref: refOf(down ? [a[0] - 1, a[1], a[0] - 1, a[3]] : [a[0], a[1] - 1, a[2], a[1] - 1]), to: sel() }); } else step({ do: "fill", from: refOf(down ? [a[0], a[1], a[0], a[3]] : [a[0], a[1], a[2], a[1]]), to: sel(), copy: true }); return true; }
    if (k === ";") { const n = new Date(); step({ do: "set", at: at(S.r, S.c), cells: [[e.shiftKey ? `${n.getHours()}:${String(n.getMinutes()).padStart(2, "0")}` : `${n.getFullYear()}/${n.getMonth() + 1}/${n.getDate()}`]] }); return true; }
    if (k === "1") { looks(); return true; }
    if (k === "l" && e.shiftKey) { filterOn(); return true; }
    if (k === "=" || k === "+") { insert(null); return true; }
    if (k === "-") { remove(null); return true; }
    if (k === "g") { nameBox.focus(); return true; }
    return false;
  }
  async function all() { const r = await ed.view({ sheet: S.cur, around: at(S.r, S.c) }).catch(() => null), a = r && r.around; if (a && refOf(a) !== sel() && (a[0] !== a[2] || a[1] !== a[3])) select(S.r, S.c, a, { stay: true }); else select(S.r, S.c, [1, 1, MAXR, MAXC], { stay: true, raw: true }); }
  function nameKey(e) {
    if (e.key === "Escape") { said(); back(); return; } if (e.key !== "Enter") return; e.preventDefault(); e.stopPropagation(); const t = nameBox.value.trim(); if (!t) return;
    if (goRef(t)) return;
    step({ do: "name", name: t, ref: sel() }).then((ok) => { if (ok) toast(L(`${sel()} 现在叫 ${t}`, `${sel()} is now called ${t}`)); back(); });
  }
  /** Go to an address, a name or 'Sheet'!A1. */
  function goRef(t) {
    const n = (S.names || []).find((x) => x.name.toLowerCase() === t.toLowerCase()); if (n) t = n.ref;
    const i = t.lastIndexOf("!"), a = parseRef(t.slice(i + 1).replace(/\$/g, "")); if (!a) return false;
    const go_ = () => { select(a[0], a[1], a, { raw: true }); back(); };
    if (i > 0) { const s = t.slice(0, i).replace(/^'|'$/g, "").replace(/''/g, "'"), x = S.tabs.findIndex((y) => y.name.toLowerCase() === s.toLowerCase()); if (x < 0) { toast(L("没有这一页", "There is no such sheet"), true); return true; } if (x !== S.cur) { goTab(x).then(go_); return true; } }
    go_(); return true;
  }

  // ---------- mouse and touch
  let last = 0, press = 0;
  view.addEventListener("pointerdown", (e) => {
    if (!S.lay || S.lay.kind !== "sheet") return; if (e.target === input || e.target.closest(".xs-tip")) return;
    closeMenu(); const f = e.target.closest("[data-f]"), l = e.target.closest("[data-list]"), g = e.target.closest("[data-grab]"), p = hit(e);
    if (f) { e.preventDefault(); const [r, c] = f.dataset.f.split(",").map(Number); if (S.edit) commit(0, 0); filterBox(r, c); return; }
    if (l) { e.preventDefault(); choose(l); return; }
    if (e.button === 2) { e.preventDefault(); return; }
    if (e.button) return;
    if (g) { e.preventDefault(); const a = S.a, base = g.dataset.grab === "1" ? [a[0], a[1]] : [a[2], a[3]]; drag(e, (q) => { S.r = a[0]; S.c = a[1]; S.a = expand([Math.min(base[0], q.r), Math.min(base[1], q.c), Math.max(base[0], q.r), Math.max(base[1], q.c)]); draw(); }, () => { select(S.a[0], S.a[1], S.a, { stay: true }); }); return; }
    if (e.target.dataset.fill) { e.preventDefault(); fillDrag(e); return; }
    const edge = p.head === "col" ? border(X, S.nc, p.x) : p.head === "row" ? border(Y, S.nr, p.y) : 0;
    if (edge) { e.preventDefault(); resize(e, p.head === "col", edge, p); return; }
    if (e.pointerType === "touch") { clearTimeout(press); press = setTimeout(() => { press = 0; S.long = true; if (!inside(S.a, p.r, p.c)) pickHead(p) || select(p.r, p.c, null, { stay: true }); context(e.clientX, e.clientY); }, 550); S.tap = [e.clientX, e.clientY, p]; return; }
    e.preventDefault();
    const dn = e.target.closest("[data-d]"); if (dn && !canPick()) { if (S.edit) commit(0, 0); S.drawn = +dn.dataset.d; moveDrawing(e); draw(); back(); return; }
    if (S.edit) { if (canPick() && !(p.r === S.edit.r && p.c === S.edit.c && S.cur === S.edit.i)) { const full = (q) => (p.head === "col" ? [1, Math.min(p.c, q.c), MAXR, Math.max(p.c, q.c)] : p.head === "row" ? [Math.min(p.r, q.r), 1, Math.max(p.r, q.r), MAXC] : [Math.min(p.r, q.r), Math.min(p.c, q.c), Math.max(p.r, q.r), Math.max(p.c, q.c)]); S.pickAt = [p.r, p.c]; pickRef(mergeAt(p.r, p.c) || full(p)); drag(e, (q) => { if (q.r !== p.r || q.c !== p.c) pickRef(full(q)); }, () => { field().focus(); }); return; } commit(0, 0); }
    S.tabFrom = null; const n = Date.now(), dbl = n - last < 380 && S.r === p.r && S.c === p.c; last = n;
    if (dbl && !p.head) { last = 0; begin("edit"); return; }
    const add = (e.ctrlKey || e.metaKey) && !e.shiftKey; if (add) S.more.push(S.a);
    if (p.head) { pickHead(p, e.shiftKey, add); const s = S.a; drag(e, (q) => { if (p.head === "col") select(S.r, S.c, [1, Math.min(s[1], q.c), MAXR, Math.max(s[3], q.c)], { stay: true, raw: true, add }); else if (p.head === "row") select(S.r, S.c, [Math.min(s[0], q.r), 1, Math.max(s[2], q.r), MAXC], { stay: true, raw: true, add }); }, () => {}); back(); return; }
    if (e.shiftKey) { select(S.r, S.c, [Math.min(S.r, p.r), Math.min(S.c, p.c), Math.max(S.r, p.r), Math.max(S.c, p.c)], { stay: true }); back(); return; }
    select(p.r, p.c, null, { stay: true, add }); let went = false;
    drag(e, (q) => { if (q.r !== p.r || q.c !== p.c) went = true; if (went) select(S.r, S.c, [Math.min(p.r, q.r), Math.min(p.c, q.c), Math.max(p.r, q.r), Math.max(p.c, q.c)], { stay: true, add }); }, () => { if (!went && !add && !dbl) follow(p.r, p.c); said(); }); back();
  });
  view.addEventListener("pointermove", (e) => { if (S.drag || e.pointerType === "touch") { if (press && S.tap && Math.hypot(e.clientX - S.tap[0], e.clientY - S.tap[1]) > 8) { clearTimeout(press); press = 0; S.tap = null; } return; } if (!S.lay || S.lay.kind !== "sheet") return; const p = hit(e); view.style.cursor = p.head === "col" ? (border(X, S.nc, p.x) ? "col-resize" : "default") : p.head === "row" ? (border(Y, S.nr, p.y) ? "row-resize" : "default") : e.target.closest("[data-d]") ? "move" : S.lay.links.some((x) => inside(x.a, p.r, p.c)) ? "pointer" : ""; const n = S.lay.notes.find((x) => !p.head && x[0] === p.r && x[1] === p.c); view.title = n ? n[2] : ""; });
  view.addEventListener("pointerup", (e) => { if (e.pointerType !== "touch") return; clearTimeout(press); press = 0; const t = S.tap; S.tap = null; if (S.long) { S.long = false; return; } if (!t) return; const p = t[2]; if (S.edit) { if (canPick()) { pickRef([p.r, p.c, p.r, p.c]); field().focus(); return; } commit(0, 0); } if (pickHead(p)) return; const d = e.target.closest("[data-d]"); if (d) { S.drawn = +d.dataset.d; draw(); return; } if (S.r === p.r && S.c === p.c && S.a[0] === S.a[2]) begin("edit"); else { select(p.r, p.c); follow(p.r, p.c); back(); } });
  view.addEventListener("pointercancel", () => { clearTimeout(press); press = 0; S.tap = null; });
  view.addEventListener("dblclick", (e) => { const p = hit(e); if (p.head === "col" && border(X, S.nc, p.x)) step({ do: "size", what: "col", from: border(X, S.nc, p.x), to: border(X, S.nc, p.x), px: null }); else if (p.head === "row" && border(Y, S.nr, p.y)) step({ do: "size", what: "row", from: border(Y, S.nr, p.y), px: null }); else if (e.target.dataset.fill) fillDown(); });
  view.addEventListener("contextmenu", (e) => { e.preventDefault(); if (touch) return; const p = hit(e); if (!p.head && !inside(S.a, p.r, p.c)) select(p.r, p.c, null, { stay: true }); else if (p.head && !(p.head === "col" ? S.a[2] >= MAXR && p.c >= S.a[1] && p.c <= S.a[3] : S.a[3] >= MAXC && p.r >= S.a[0] && p.r <= S.a[2])) pickHead(p); context(e.clientX, e.clientY); });
  scroll.addEventListener("wheel", (e) => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); zoom(S.z * (e.deltaY < 0 ? 1.1 : 1 / 1.1)); } }, { passive: false });
  function pickHead(p, ext, add) { if (!p.head) return false; if (p.head === "all") select(1, 1, [1, 1, MAXR, MAXC], { stay: true, raw: true }); else if (p.head === "col") select(ext ? S.r : S.at[0] > S.lay.freeze[0] + 1 ? S.at[0] : 1, ext ? S.c : p.c, [1, ext ? Math.min(S.c, p.c) : p.c, MAXR, ext ? Math.max(S.c, p.c) : p.c], { stay: true, raw: true, add }); else select(ext ? S.r : p.r, ext ? S.c : 1, [ext ? Math.min(S.r, p.r) : p.r, 1, ext ? Math.max(S.r, p.r) : p.r, MAXC], { stay: true, raw: true, add }); return true; }
  const border = (A, n, p) => { const i = find(A, n, Math.max(p, 0)), w = 4 / S.z; return Math.abs(A[i + 1] - p) < w ? i : i > 1 && Math.abs(A[i] - p) < w ? i - 1 : 0; };
  function drag(e, move, end) {
    S.drag = true; let ev = e, t = 0; try { view.setPointerCapture(e.pointerId); } catch (x) { /* the pointer is gone already */ }
    const run = () => { const p = hit(ev); move(p, ev); }, tick = () => { const b = view.getBoundingClientRect(), x = ev.clientX, y = ev.clientY, dx = x > b.right - 12 ? 24 : x < b.left + HW && scroll.scrollLeft ? -24 : 0, dy = y > b.bottom - 12 ? 24 : y < b.top + HH && scroll.scrollTop ? -24 : 0; if (dx || dy) { scroll.scrollLeft += dx; scroll.scrollTop += dy; run(); } t = setTimeout(tick, 40); };
    const mv = (x) => { ev = x; run(); }, up = () => { clearTimeout(t); view.removeEventListener("pointermove", mv); view.removeEventListener("pointerup", up); view.removeEventListener("pointercancel", up); S.drag = false; end(ev); draw(); };
    view.addEventListener("pointermove", mv); view.addEventListener("pointerup", up); view.addEventListener("pointercancel", up); t = setTimeout(tick, 200);
  }
  function resize(e, isCol, i, p0) {
    const A = isCol ? X : Y, a = isCol ? S.a[1] : S.a[0], b = isCol ? S.a[3] : S.a[2], whole = isCol ? S.a[0] === 1 && S.a[2] >= MAXR : S.a[1] === 1 && S.a[3] >= MAXC, from = whole && i >= a && i <= b ? a : i, to = whole && i >= a && i <= b ? b : i, was = A[i + 1] - A[i]; let w = was; const x0 = isCol ? p0.x : p0.y, line = h("div", { style: `position:absolute;background:#B4502E;z-index:6;${isCol ? "top:0;bottom:0;width:2px" : "left:0;right:0;height:2px"}` }); view.append(line);
    drag(e, (q) => { w = Math.max(0, was + (isCol ? q.x : q.y) - x0); line.style[isCol ? "left" : "top"] = (isCol ? HW + (A[i] + w) * S.z - (i > fz()[1] ? scroll.scrollLeft : 0) : HH + (A[i] + w) * S.z - (i > fz()[0] ? scroll.scrollTop : 0)) + "px"; view.title = Math.round(w) + " px"; }, () => { line.remove(); if (Math.abs(w - was) > 1) step({ do: "size", what: isCol ? "col" : "row", from, to: Math.min(to, from + 5000), ...(w < 3 ? { hide: true } : { px: Math.round(w) }) }); });
  }
  function fillDrag(e) { const a = S.a; drag(e, (q) => { const dr = q.r > a[2] ? q.r - a[2] : q.r < a[0] ? q.r - a[0] : 0, dc = q.c > a[3] ? q.c - a[3] : q.c < a[1] ? q.c - a[1] : 0, y = Math.abs(dr) * S.lay.defh >= Math.abs(dc) * S.lay.defw; S.fillTo = !dr && !dc ? null : y ? [Math.min(a[0], q.r), a[1], Math.max(a[2], q.r), a[3]] : [a[0], Math.min(a[1], q.c), a[2], Math.max(a[3], q.c)]; draw(); }, (ev) => { const t = S.fillTo; S.fillTo = null; if (t) { const from = sel(); select(S.r, S.c, t, { stay: true }); step({ do: "fill", from, to: refOf(t), copy: ev.ctrlKey || undefined }); } }); }
  async function fillDown() { const a = S.a, near = a[1] > 1 ? a[1] - 1 : a[3] + 1; try { let to = (await ed.view({ sheet: S.cur, jump: at(a[2], near), way: "down" })).at[0]; if (empty(a[2], near) || empty(a[2] + 1, near) || to >= MAXR) return; to = Math.min(to, S.lay.rows); if (to > a[2]) { select(S.r, S.c, [a[0], a[1], to, a[3]], { stay: true }); step({ do: "fill", from: refOf(a), to: refOf([a[0], a[1], to, a[3]]) }); } } catch (e) { fail(e); } }
  function follow(r, c) { const x = S.lay.links.find((l) => inside(l.a, r, c)); if (!x) return; if (x.url) window.open(x.url, "_blank", "noopener,noreferrer"); else if (x.to) goRef(x.to.replace(/^#/, "")); else toast(L("这个链接指向别的文件，请在 Excel 里打开", "This link goes to another file: open it in Excel")); }
  function moveDrawing(e) { const d = S.lay.draws[S.drawn], p0 = hit(e), q0 = drawBox(d); drag(e, (p) => { if (Math.hypot(p.x - p0.x, p.y - p0.y) < 3 && !S.move) return; S.move = { d, q: { ...q0, x: Math.max(0, q0.x + p.x - p0.x), y: Math.max(0, q0.y + p.y - p0.y) } }; draw(); }, () => { const m = S.move; if (!m) return; const c = find(X, S.nc, m.q.x), r = find(Y, S.nr, m.q.y); step({ do: "draw", n: d.n, at: at(r, c), dx: Math.round(m.q.x - X[c]), dy: Math.round(m.q.y - Y[r]), px: [Math.round(m.q.w), Math.round(m.q.h)] }).then(() => { S.move = null; draw(); }); }); }
  const dropDrawing = () => { const d = S.lay.draws[S.drawn]; S.drawn = null; if (d) step({ do: "draw", n: d.n, off: true }); };

  // ---------- clipboard
  function block(a) { const out = []; for (let r = a[0]; r <= a[2]; r++) if (Y[r + 1] !== Y[r] || S.nr < r) out.push(r); return out; }
  function copyOut(e, cut) {
    if (S.edit) return; e.preventDefault(); let a = S.a.slice(); a[2] = Math.min(a[2], Math.max(S.lay.rows, a[0])); a[3] = Math.min(a[3], Math.max(S.lay.cols, a[1]));
    if (S.more.length) return toast(L("一次只能复制一块，请只选一块", "Only one block can be copied at a time"), true);
    const need = []; for (let r = Math.floor((a[0] - 1) / TR); r <= Math.floor((a[2] - 1) / TR); r++) for (let c = Math.floor((a[1] - 1) / TC); c <= Math.floor((a[3] - 1) / TC); c++) if (!S.have.has(`${r},${c}`) && r * TR < S.lay.rows && c * TC < S.lay.cols) need.push([r, c]);
    const mark = (t) => { S.clip = { i: S.cur, a, cut, t, on: true }; draw(); };
    if (!need.length) { const [t, x] = forClip(a); e.clipboardData.setData("text/plain", t); e.clipboardData.setData("text/html", x); mark(t); return; }
    if (need.length > 400) return toast(L("选得太多了，请少选一些再复制", "That is too much to copy at once"), true);
    const v = S.ver, i = S.cur, got = (async () => { for (let k = 0; k < need.length; k += 6) await Promise.all(need.slice(k, k + 6).map(([r, c]) => tile(r, c, v, i))); const p = forClip(a); mark(p[0]); return p; })();
    navigator.clipboard.write([new ClipboardItem({ "text/plain": got.then((p) => new Blob([p[0]], { type: "text/plain" })), "text/html": got.then((p) => new Blob([p[1]], { type: "text/html" })) })]).catch((x) => fail(new Error(L("浏览器不让复制：", "The browser did not allow copying: ") + x.message)));
  }
  function forClip(a) {
    const tsv = [], html = [];
    for (const r of block(a)) {
      const t = [], x = [];
      for (let c = a[1]; c <= a[3]; c++) {
        const k = cell(r, c), m = mergeAt(r, c), v = k ? k.t : "", s = lookAt(r, c, k); t.push(/[\t\n"]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v); if (m && (m[0] !== r || m[1] !== c)) continue;
        let st = `${s.bg ? `background:${s.bg};` : ""}${s.c ? `color:${s.c};` : ""}${s.b ? "font-weight:700;" : ""}${s.i ? "font-style:italic;" : ""}${s.u ? "text-decoration:underline;" : ""}${s.h ? `text-align:${s.h};` : ""}${s.w ? "white-space:normal;" : ""}${s.ff ? `font-family:${s.ff.replace(/[^\w\u4e00-\u9fff ]/g, "")};` : ""}font-size:${s.fs || S.lay.size}pt;`;
        for (const [b, n] of [["bl", "left"], ["bt", "top"], ["br", "right"], ["bb", "bottom"]]) if (s[b]) st += `border-${n}:${s[b][0] === "thin" ? ".5pt" : "1pt"} solid ${s[b][1]};`; if (s.nf) st += `mso-number-format:'${s.nf.replace(/[\\"',;#@.%:()\-]/g, "\\$&")}';`; else if (k && k.m.k === "s" && /^[\d.]+$/.test(v)) st += "mso-number-format:'\\@';";
        x.push(`<td${m ? ` rowspan="${m[2] - m[0] + 1}" colspan="${m[3] - m[1] + 1}"` : ""} style="${esc(st)}">${esc(v).replace(/\n/g, "<br>")}</td>`);
      }
      tsv.push(t.join("\t")); html.push(`<tr>${x.join("")}</tr>`);
    }
    return [tsv.join("\r\n"), `<meta charset="utf-8"><table style="border-collapse:collapse">${html.join("")}</table>`];
  }
  const same = (a, b) => a.replace(/\r/g, "").replace(/\n$/, "") === b.replace(/\r/g, "").replace(/\n$/, "");
  function pasteIn(e) {
    if (S.edit) return; e.preventDefault(); const d = e.clipboardData, text = d.getData("text/plain"), html = d.getData("text/html");
    if (S.clip && same(S.clip.t, text)) { inner("all"); return; }
    const grid = (html && fromHtml(html)) || fromText(text); if (!grid.length) return toast(d.files.length ? L("这里还不能粘贴图片", "Pictures cannot be pasted here yet") : L("剪贴板是空的", "The clipboard is empty"), true); putGrid(grid);
  }
  const putGrid = (grid) => { const w = Math.max(...grid.map((g) => g.length)); step({ do: "paste", to: sel(), cells: grid }).then((ok) => { if (ok && S.a[0] === S.a[2] && S.a[1] === S.a[3]) select(S.r, S.c, [S.r, S.c, S.r + grid.length - 1, S.c + w - 1], { stay: true }); }); };
  function inner(what) { const k = S.clip; if (!k) return; const hh = k.a[2] - k.a[0], w = k.a[3] - k.a[1], cut = k.cut && what === "all"; step({ do: "copy", sheet: k.i, ref: refOf(k.a), to_sheet: S.cur, to: sel(), what, cut }).then((ok) => { if (!ok) return; if (cut) S.clip = null; if (S.a[0] === S.a[2] && S.a[1] === S.a[3]) select(S.r, S.c, [S.r, S.c, S.r + hh, S.c + w], { stay: true }); }); }
  async function pasteMenu(what) { if (S.clip) return inner(what); try { const t = await navigator.clipboard.readText(); const g = fromText(t); if (g.length) putGrid(g); } catch (e) { toast(L("请用 Ctrl+V 粘贴", "Please use Ctrl+V to paste"), true); } }
  function fromText(t) {
    t = t.replace(/\r\n?/g, "\n").replace(/\n$/, ""); if (!t) return [];
    const out = [[]], q = /"((?:[^"]|"")*)"(?=[\t\n]|$)/y, w = /[^\t\n]*/y; let i = 0;
    for (;;) { q.lastIndex = w.lastIndex = i; const m = q.exec(t); if (m) { out[out.length - 1].push(m[1].replace(/""/g, '"')); i = q.lastIndex; } else { out[out.length - 1].push(w.exec(t)[0]); i = w.lastIndex; } if (i >= t.length) return out; if (t[i] === "\n") out.push([]); i++; }
  }
  function fromHtml(t) {
    const doc = new DOMParser().parseFromString(t, "text/html"), tab = doc.querySelector("table"); if (!tab) return null; const css = {};
    for (const s of doc.querySelectorAll("style")) for (const m of s.textContent.matchAll(/\.([\w-]+)\s*\{([^}]*)\}/g)) css[m[1]] = m[2].replace(/\s+/g, " ");
    const hex = (c) => { c = (c || "").trim().toLowerCase(); let m = /^#([0-9a-f]{6})$/.exec(c); if (m) return m[1]; m = /^#([0-9a-f]{3})$/.exec(c); if (m) return [...m[1]].map((x) => x + x).join(""); m = /^rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?/.exec(c); return m && m[4] !== "0" ? [m[1], m[2], m[3]].map((x) => (+x).toString(16).padStart(2, "0")).join("") : { white: "ffffff", black: "000000", red: "ff0000", yellow: "ffff00" }[c] || null; };
    const get = (s, n) => { const m = [...s.matchAll(new RegExp(`(?:^|;)\\s*${n}\\s*:\\s*("[^"]*"|'[^']*'|[^;]*)`, "gi"))].pop(); return m ? m[1].trim() : null; }, out = [];
    [...tab.rows].forEach((tr, r) => { out[r] = out[r] || []; let c = 0; for (const td of tr.cells) {
      while (out[r][c] !== undefined) c++; const s = (css[(td.className || "").split(" ")[0]] || "") + ";" + (td.getAttribute("style") || ""), k = {}; td.querySelectorAll("br").forEach((b) => b.replaceWith("\n"));
      const bg = hex((get(s, "background-color") || get(s, "background") || "").split(" ")[0]) || hex(td.getAttribute("bgcolor")), fg = hex(get(s, "color")), w = get(s, "font-weight"), al = get(s, "text-align"), nf = get(s, "mso-number-format"), bo = {};
      if (bg && bg !== "ffffff") k.fill = bg; if (fg && fg !== "000000") k.color = fg; if (/bold|[6-9]00/.test(w || "") || td.querySelector("b,strong")) k.b = true; if (/italic/.test(get(s, "font-style") || "")) k.i = true; if (/underline/.test(get(s, "text-decoration") || "")) k.u = true; if (/^(left|center|right)$/.test(al || "")) k.h = al;
      for (const n of ["left", "right", "top", "bottom"]) { const b = get(s, "border-" + n) || get(s, "border"); if (b && !/none|^0/.test(b) && /solid/.test(b)) bo[n] = "thin"; } if (Object.keys(bo).length) k.border = bo;
      if (nf) { const n = nf.replace(/^["']|["']$/g, "").replace(/\\([^0-9a-f]|$)/gi, "$1").replace(/\\0022/g, '"'); if (n && !/^general$/i.test(n) && !/\\/.test(n)) k.num = { Percent: "0.00%", Fixed: "0.00", Standard: "#,##0.00", "Short Date": "yyyy/m/d" }[n] || n; }
      const rs = Math.min(td.rowSpan || 1, 500), cs = Math.min(td.colSpan || 1, 100), n = td.getAttribute("x:num"), v = (n || td.textContent).replace(/\u00a0/g, " ").replace(/^\s*\n\s*|\s*\n\s*$/g, "").trim(); out[r][c] = { t: k.num === "@" && /^[\d.]+$/.test(v) ? "'" + v : v, ...(Object.keys(k).length ? { s: k } : {}), ...(rs > 1 ? { rs } : {}), ...(cs > 1 ? { cs } : {}) };
      for (let y = 0; y < rs; y++) for (let x = 0; x < cs; x++) if (y || x) { out[r + y] = out[r + y] || []; out[r + y][c + x] = null; } c += cs; } });
    return out.map((g) => Array.from(g, (x) => (x === undefined ? null : x)));
  }

  // ---------- menus
  function closeMenu() { if (S.menu) { S.menu.remove(); S.menu = null; } }
  function menu(where, items, o) {
    closeMenu(); const m = h("div", { class: "xs-menu", role: "menu", tabindex: "-1" }); m.quiet = o && o.quiet;
    for (const it of items.filter(Boolean)) m.append(it === "-" ? h("hr", {}) : it.nodeType ? it : h("button", { type: "button", role: "menuitem", title: it.title, class: it.on ? "on" : "", disabled: it.off, onpointerdown: (e) => e.preventDefault(), onclick: () => { closeMenu(); it.run(); } }, it.dot ? h("span", { style: `flex:none;width:14px;height:14px;border-radius:3px;background:${it.dot}` }) : null, h("span", {}, it.t), it.k ? h("small", {}, it.k) : null));
    document.body.append(m); S.menu = m; const b = where.getBoundingClientRect ? where.getBoundingClientRect() : { left: where.x, bottom: where.y, top: where.y }, w = m.offsetWidth, t = m.offsetHeight;
    m.style.left = Math.max(6, Math.min(b.left, innerWidth - w - 6)) + "px"; m.style.top = (b.bottom + t + 6 > innerHeight ? Math.max(6, b.top - t - 4) : b.bottom + 4) + "px";
    if (!m.quiet && !(o && o.still)) { const f = m.querySelector("button:not(:disabled)"); if (f && !touch) f.focus({ preventScroll: true }); } return m;
  }
  function menuKey(e) {
    const bs = [...S.menu.querySelectorAll("button:not(:disabled)")], q = S.menu.quiet, on = q ? bs.findIndex((b) => b.classList.contains("on")) : bs.indexOf(document.activeElement);
    if (e.key === "Escape") { closeMenu(); if (!q) { back(); return true; } return true; }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { const n = bs[(on + (e.key === "ArrowDown" ? 1 : -1) + bs.length) % bs.length]; if (q) { bs.forEach((b) => b.classList.toggle("on", b === n)); n.scrollIntoView({ block: "nearest" }); } else n.focus(); return true; }
    if (q && e.key === "Tab" && on >= 0) { bs[on].click(); return true; }
    if (!q && e.key === "Enter" && on >= 0) { bs[on].click(); return true; }
    return false;
  }
  const outside = (e) => { if (S.menu && !S.menu.contains(e.target)) closeMenu(); }; document.addEventListener("pointerdown", outside, true);
  const isRows = () => S.a[1] === 1 && S.a[3] >= MAXC, isCols = () => S.a[0] === 1 && S.a[2] >= MAXR;
  function insert(w) { if (!w && !isRows() && !isCols()) return menu(H.all, addMenu()); const col = w ? w === "col" : isCols(), n = col ? S.a[3] - S.a[1] + 1 : S.a[2] - S.a[0] + 1; if (n > 5000) return toast(L("一次最多插入 5000 行", "At most 5000 at a time"), true); step({ do: "insert", what: col ? "col" : "row", at: col ? S.a[1] : S.a[0], n }); }
  function remove(w) { if (!w && !isRows() && !isCols()) return menu(H.all, addMenu()); const col = w ? w === "col" : isCols(); step({ do: "delete", what: col ? "col" : "row", at: col ? S.a[1] : S.a[0], n: col ? S.a[3] - S.a[1] + 1 : S.a[2] - S.a[0] + 1 }); }
  const nR = () => S.a[2] - S.a[0] + 1, nC = () => S.a[3] - S.a[1] + 1;
  const addMenu = () => [!isCols() && { t: L(`在上面插入 ${nR()} 行`, `Insert ${nR()} row${nR() > 1 ? "s" : ""} above`), run: () => insert("row") }, !isRows() && { t: L(`在左边插入 ${nC()} 列`, `Insert ${nC()} column${nC() > 1 ? "s" : ""} left`), run: () => insert("col") }, "-", !isCols() && { t: L(`删除选中的 ${nR()} 行`, `Delete ${nR()} row${nR() > 1 ? "s" : ""}`), run: () => remove("row") }, !isRows() && { t: L(`删除选中的 ${nC()} 列`, `Delete ${nC()} column${nC() > 1 ? "s" : ""}`), run: () => remove("col") }];
  const hide = (col, on) => step({ do: "size", what: col ? "col" : "row", from: col ? S.a[1] : S.a[0], to: Math.min(col ? S.a[3] : S.a[2], col ? S.nc : S.nr), hide: on });
  function context(x, y) {
    const q = place([S.r, S.c, S.r, S.c]), b = view.getBoundingClientRect(), p = x == null ? { x: b.left + HW + q.x * S.z - scroll.scrollLeft + 20, y: b.top + HH + q.y * S.z - scroll.scrollTop + 20 } : { x, y };
    const head = isRows() || isCols(), l = S.lay.links.find((k) => inside(k.a, S.r, S.c));
    menu(p, [{ t: L("让 AI 改这里", "Ask AI to change this"), run: () => ask() }, "-", { t: L("剪切", "Cut"), k: "Ctrl+X", run: () => { back(); document.execCommand("cut"); } }, { t: L("复制", "Copy"), k: "Ctrl+C", run: () => { back(); document.execCommand("copy"); } }, { t: L("粘贴", "Paste"), k: "Ctrl+V", run: () => pasteMenu("all") }, S.clip && !S.clip.cut && { t: L("只粘贴值", "Paste values only"), run: () => pasteMenu("values") }, S.clip && !S.clip.cut && { t: L("只粘贴格式", "Paste formats only"), run: () => pasteMenu("formats") }, "-", ...addMenu(), "-",
      head && { t: isCols() ? L("隐藏列", "Hide columns") : L("隐藏行", "Hide rows"), run: () => hide(isCols(), true) }, head && { t: L("取消隐藏", "Unhide"), run: () => hide(isCols(), false) }, head && { t: isCols() ? L("自动列宽", "Fit width") : L("自动行高", "Fit height"), run: () => step({ do: "size", what: isCols() ? "col" : "row", from: isCols() ? S.a[1] : S.a[0], to: isCols() ? Math.min(S.a[3], S.nc) : Math.min(S.a[2], S.nr), px: null }) },
      { t: L("清除内容", "Clear contents"), k: "Del", run: () => clear("contents") }, { t: L("设置格式", "Format"), k: "Ctrl+1", run: looks }, l && { t: L("打开链接", "Open link"), run: () => follow(S.r, S.c) }]);
  }
  const clear = (what) => { if (what === "contents") for (const a of [S.a, ...S.more]) for (let r = Math.max(a[0], S.at[0]); r <= Math.min(a[2], S.at[2]); r++) for (let c = Math.max(a[1], S.at[1]); c <= Math.min(a[3], S.at[3]); c++) if (cell(r, c)) optimistic(r, c, ""); draw(); const p = [S.a, ...S.more]; if (p.length === 1) step({ do: "clear", ref: sel(), what }); else step({ do: "many", steps: p.map((a) => ({ do: "clear", sheet: S.cur, ref: refOf(a), what })), say: "清除选中的格子 | Cleared the selected cells" }); };
  const format = (set) => step({ do: "format", ref: selAll(), set });
  const active = () => lookAt(S.r, S.c, cell(S.r, S.c));
  const flip = (k) => { const s = active(); format({ [k]: !s[k] }); };
  const total = (kind) => step({ do: "autosum", ref: sel(), kind });
  function filterOn() { const f = S.lay.filters.find((x) => inside(x.a, S.r, S.c)) || S.lay.filters[0]; step(f ? { do: "filter", off: true } : { do: "filter", on: sel() }); }
  const sort = (down) => step({ do: "sort", ref: sel(), keys: [{ col: colName(S.c), down }] });
  async function choose(el) { try { const j = await ed.view({ sheet: S.cur, list: at(S.r, S.c) }); if (!j.list.length) return; const now = (cell(S.r, S.c) || {}).t; menu(el || { x: view.getBoundingClientRect().left + HW + X[S.c] * S.z - (S.c > fz()[1] ? scroll.scrollLeft : 0), y: view.getBoundingClientRect().top + HH + Y[S.r + 1] * S.z - (S.r > fz()[0] ? scroll.scrollTop : 0) }, j.list.map((t) => ({ t, on: t === now, run: () => { optimistic(S.r, S.c, t); draw(); step({ do: "set", at: at(S.r, S.c), cells: [[t]] }); back(); } }))); } catch (e) { fail(e); } }

  // ---------- the bar
  const I = { l: svg('<path d="M2.5 4h11M2.5 8h7M2.5 12h9"/>'), c: svg('<path d="M2.5 4h11M4.5 8h7M3.5 12h9"/>'), r: svg('<path d="M2.5 4h11M6.5 8h7M4.5 12h9"/>'), top: svg('<path d="M3 2.5h10M8 13V5.5M5.5 8L8 5.5 10.5 8"/>'), mid: svg('<path d="M3 8h10M8 1.5v4M8 14.5v-4M6.5 4L8 5.5 9.5 4M6.5 12L8 10.5 9.5 12"/>'), low: svg('<path d="M3 13.5h10M8 3v7.5M5.5 8L8 10.5 10.5 8"/>'), wrap: svg('<path d="M2.5 4h11M2.5 8h8.5a2 2 0 010 4H8M9.5 10.5L8 12l1.5 1.5M2.5 12h3"/>'), merge: svg('<path d="M2.5 3.5h11v9h-11zM5 8h6M6.5 6.5L5 8l1.5 1.5M9.5 6.5L11 8l-1.5 1.5"/>'), bord: svg('<path d="M2.5 2.5h11v11h-11zM8 2.5v11M2.5 8h11"/>'), rows: svg('<path d="M2.5 3h11v3h-11zM2.5 10h11v3h-11zM8 7v2"/>'), sort: svg('<path d="M5 3v10M3 11l2 2 2-2M9 4h5M9 8h4M9 12h2.5"/>'), snow: svg('<path d="M2.5 2.5h11v11h-11zM2.5 6h11M6 2.5v11"/>'), chart: svg('<path d="M2.5 13.5h11M4.5 11V7M8 11V3.5M11.5 11V8.5"/>'), find: svg('<circle cx="7" cy="7" r="4"/><path d="M10 10l3.5 3.5"/>'), rule: svg('<path d="M2.5 3h11v3.3h-11zM2.5 9.7h11V13h-11z"/><path d="M4 4.7h5M4 11.3h2.5" stroke-width="2.4"/>'), rub: svg('<path d="M6 13h7.5M3 10l6-6.5L13 7l-5.5 6H5.2z"/>'), sum: "<b style=\"font-size:16px\">∑</b>", less: "<span style=\"font-size:11px\">.00→.0</span>", more_: "<span style=\"font-size:11px\">.0→.00</span>", tab: svg('<path d="M2.5 13V4.5h3L7 3h6.5v10z"/>'), info: svg('<circle cx="8" cy="8" r="5.5"/><path d="M8 7.3v3.4M8 5.2v.1"/>'), star: svg('<path d="M8 2.5l1.4 4.1 4.1 1.4-4.1 1.4L8 13.5 6.6 9.4 2.5 8l4.1-1.4z"/>') };
  const NUMS = [["general", "常规", "General"], ["int", "整数 1,234", "Whole 1,234"], ["number", "数字 1,234.00", "Number 1,234.00"], ["percent", "百分比 12%", "Percent 12%"], ["percent2", "百分比 12.34%", "Percent 12.34%"], ["money", "人民币 ¥1,234.00", "Money ¥1,234.00"], ["date", "日期 2026/3/1", "Date 2026/3/1"], ["longdate", "日期 2026年3月1日", "Date 2026年3月1日"], ["time", "时间 13:30", "Time 13:30"], ["sci", "科学记数", "Scientific"], ["text", "文本", "Text"]];
  const CODE = { "#,##0": "int", "#,##0.00": "number", "0%": "percent", "0.00%": "percent2", '"¥"#,##0.00': "money", "yyyy/m/d": "date", 'yyyy"年"m"月"d"日"': "longdate", "h:mm": "time", "0.00E+00": "sci", "@": "text" };
  const COLS = "#000000 #7F7F7F #C00000 #FF0000 #ED7D31 #FFC000 #70AD47 #00B050 #00B0F0 #0070C0 #002060 #7030A0 #FFFFFF #D9D9D9 #FFC7CE #FFEB9C #C6EFCE #DDEBF7 #FCE4D6 #E2EFDA #EDEDED #FFF2CC #D9E1F2 #F8CBAD".split(" ");
  const hold = (f) => (e) => { e.preventDefault(); f(e); };
  function pop(title, icon, items, o) { const b = ibtn(icon, title, () => menu(b, items()), { "aria-haspopup": "menu", onpointerdown: (e) => e.preventDefault(), ...(o || {}) }); return b; }
  function swatch(title, k, letter) { const b = ibtn(`<b style="font-size:14px;line-height:1">${letter}</b><i class="sw" style="margin:0"></i>`, title, () => { menu(b, [h("div", { class: "xs-sws" }, COLS.map((c) => h("button", { type: "button", title: c, "aria-label": c, style: `background:${c}`, onclick: () => { closeMenu(); S.last = { ...S.last, [k]: c }; format({ [k]: c }); } }))), { t: k === "fill" ? L("没有填充", "No fill") : L("自动", "Automatic"), run: () => format({ [k]: null }) }, { t: L("别的颜色", "Another colour"), run: () => { const i = h("input", { type: "color", value: "#C15F3C", style: "position:fixed;left:-99px", onchange: () => { format({ [k]: i.value }); i.remove(); } }); document.body.append(i); i.click(); } }], { still: true }); }, { "aria-haspopup": "menu", onpointerdown: (e) => e.preventDefault() }); b.classList.add("has-sw"); b.sw = b.querySelector(".sw"); return b; }
  const T = {};
  function build() {
    const btn = (k, icon, title, run, o) => (T[k] = ibtn(icon, title, run, { onpointerdown: (e) => e.preventDefault(), ...(o || {}) }));
    T.num = h("select", { "aria-label": L("数字格式", "Number format"), title: L("数字格式", "Number format"), onchange: () => { if (T.num.value) format({ num: T.num.value }); back(); } }, NUMS.map(([v, zh, en]) => h("option", { value: v }, L(zh, en))), h("option", { value: "", hidden: true }, L("自定义", "Custom")));
    T.size = h("select", { "aria-label": L("字号", "Font size"), title: L("字号", "Font size"), onchange: () => { format({ size: +T.size.value }); back(); } }, [8, 9, 10, 10.5, 11, 12, 14, 16, 18, 20, 24, 28, 36, 48].map((v) => h("option", { value: v }, String(v))));
    T.color = swatch(L("字的颜色", "Text colour"), "color", "A"); T.fill = swatch(L("底色", "Fill colour"), "fill", "▨");
    const line = () => h("i", {});
    bar.replaceChildren(btn("ai", I.star + `<span>${L("说一句话来改", "Say what to change")}</span>`, L("选中格子，说一句话，AI 来改", "Select cells, say it, AI does it"), () => ask()), line(), T.num, btn("less", I.less, L("少一位小数", "Fewer decimals"), () => step({ do: "format", ref: selAll(), more: -1 })), btn("more", I.more_, L("多一位小数", "More decimals"), () => step({ do: "format", ref: selAll(), more: 1 })), line(), T.size,
      btn("b", "<b>B</b>", L("加粗 Ctrl+B", "Bold Ctrl+B"), () => flip("b")), btn("i", "<i style=\"all:unset;font-style:italic;font-family:Georgia\">I</i>", L("倾斜 Ctrl+I", "Italic Ctrl+I"), () => flip("i")), btn("u", "<u>U</u>", L("下划线 Ctrl+U", "Underline Ctrl+U"), () => flip("u")), T.color, T.fill,
      pop(L("边框", "Borders"), I.bord, () => [["all", "全部边框", "All borders"], ["outer", "外框", "Outside"], ["top", "上边", "Top"], ["bottom", "下边", "Bottom"], ["left", "左边", "Left"], ["right", "右边", "Right"], ["none", "没有边框", "No border"]].map(([v, zh, en]) => ({ t: L(zh, en), run: () => format({ border: v }) }))), line(),
      btn("hl", I.l, L("靠左", "Align left"), () => format({ h: "left" })), btn("hc", I.c, L("居中", "Centre"), () => format({ h: "center" })), btn("hr", I.r, L("靠右", "Align right"), () => format({ h: "right" })), pop(L("上下位置", "Vertical position"), I.mid, () => [["top", "靠上", "Top"], ["center", "居中", "Middle"], ["bottom", "靠下", "Bottom"]].map(([v, zh, en]) => ({ t: L(zh, en), run: () => format({ v }) }))), btn("w", I.wrap, L("自动换行", "Wrap text"), () => format({ wrap: !active().w })),
      btn("mg", I.merge, L("合并格子", "Merge cells"), () => { const on = mergeAt(S.r, S.c); step({ do: "merge", ref: sel(), off: !!on || undefined }); }), line(), pop(L("插入和删除", "Insert and delete"), I.rows, () => [...addMenu(), "-", { t: L("隐藏行", "Hide rows"), run: () => hide(false, true), off: isCols() }, { t: L("隐藏列", "Hide columns"), run: () => hide(true, true), off: isRows() }, { t: L("取消隐藏", "Unhide"), run: () => { if (!isCols()) hide(false, false); if (!isRows()) hide(true, false); } }]),
      pop(L("排序和筛选", "Sort and filter"), I.sort, () => [{ t: L("从小到大", "Smallest first"), run: () => sort(false) }, { t: L("从大到小", "Largest first"), run: () => sort(true) }, "-", { t: S.lay.filters.length ? L("取消筛选", "Take the filter off") : L("加上筛选", "Add a filter"), k: "Ctrl+Shift+L", run: filterOn }, "-", { t: L("去掉重复的行", "Remove repeated rows"), run: () => step({ do: "dedupe", ref: sel() }) }, { t: L("清理空格和文本数字", "Clean spaces and text numbers"), run: () => step({ do: "clean", ref: sel(), how: ["trim", "number", "date", "half"] }) }]),
      pop(L("冻结", "Freeze"), I.snow, () => [{ t: L("冻结到这一格（上面和左边不动）", "Freeze above and left of this cell"), run: () => step({ do: "freeze", at: at(S.r, S.c) }), off: S.r === 1 && S.c === 1 }, { t: L("冻结第一行", "Freeze the first row"), run: () => step({ do: "freeze", at: "A2" }) }, { t: L("冻结第一列", "Freeze the first column"), run: () => step({ do: "freeze", at: "B1" }) }, { t: L("取消冻结", "Unfreeze"), run: () => step({ do: "freeze", at: null }), off: !S.lay.freeze[0] && !S.lay.freeze[1] }]), line(),
      pop(L("合计", "Total"), I.sum, () => [["SUM", "求和", "Sum"], ["AVERAGE", "平均", "Average"], ["COUNT", "计数", "Count"], ["MAX", "最大", "Max"], ["MIN", "最小", "Min"]].map(([v, zh, en]) => ({ t: L(zh, en), k: v === "SUM" ? "Alt+=" : "", run: () => total(v) }))), pop(L("图表", "Chart"), I.chart, () => [["column", "柱形图", "Columns"], ["bar", "条形图", "Bars"], ["line", "折线图", "Line"], ["pie", "饼图", "Pie"], ["area", "面积图", "Area"], ["scatter", "散点图", "Scatter"]].map(([v, zh, en]) => ({ t: L(zh, en), run: () => step({ do: "chart", ref: sel(), type: v }) }))),
      btn("rule", I.rule, L("颜色规则和下拉列表", "Colour rules and lists"), rulesBox), btn("find", I.find, L("查找和替换 Ctrl+F", "Find and replace Ctrl+F"), () => finder()), pop(L("清除", "Clear"), I.rub, () => [{ t: L("清除内容", "Contents"), k: "Del", run: () => clear("contents") }, { t: L("清除格式", "Formats"), run: () => clear("formats") }, { t: L("全部清除", "Everything"), run: () => clear("all") }]));
    T.ai.classList.add("ai");
  }
  function tools() {
    if (!T.num) build(); const on = S.lay && S.lay.kind === "sheet", s = on ? active() : {}; bar.querySelectorAll("button,select").forEach((b) => { b.disabled = !on; }); if (!on) return;
    T.num.value = s.nf ? CODE[s.nf] || "" : "general"; if (T.num.selectedIndex < 0) T.num.value = ""; const fs = String(s.fs || S.lay.size); if (![...T.size.options].some((o) => o.value === fs)) T.size.append(h("option", { value: fs }, fs)); T.size.value = fs;
    for (const [k, v] of [["b", s.b], ["i", s.i], ["u", s.u], ["w", s.w], ["hl", s.h === "left"], ["hc", s.h === "center"], ["hr", s.h === "right"], ["mg", !!mergeAt(S.r, S.c)]]) T[k].setAttribute("aria-pressed", String(!!v)); T.color.sw.style.background = s.c || "#000"; T.fill.sw.style.background = s.bg || "transparent"; T.fill.sw.style.outline = s.bg ? "" : "1px solid var(--line-2)";
  }
  function footer() {
    const seen = S.tabs.filter((s) => s.state === "visible"), gone = S.tabs.filter((s) => s.state !== "visible"); let from = null;
    tabsBox.replaceChildren(...seen.map((s) => { const b = h("button", { type: "button", role: "tab", "aria-selected": String(s.i === S.cur), title: s.name, draggable: touch ? null : "true", style: s.colour ? `border-bottom-color:${s.colour}` : null, onclick: () => { if (s.i === S.cur && touch) tabMenu(b, s); else goTab(s.i); }, ondblclick: () => rename(b, s), oncontextmenu: (e) => { e.preventDefault(); tabMenu(b, s); }, onkeydown: (e) => { if (e.key === "F2") { e.preventDefault(); rename(b, s); } if (e.key === "ArrowRight" && b.nextSibling) b.nextSibling.focus(); if (e.key === "ArrowLeft" && b.previousSibling) b.previousSibling.focus(); }, ondragstart: () => { from = s.i; }, ondragover: (e) => { e.preventDefault(); b.classList.add("drop"); }, ondragleave: () => b.classList.remove("drop"), ondrop: (e) => { e.preventDefault(); b.classList.remove("drop"); if (from != null && from !== s.i) { S.next = S.name; tab({ act: "move", sheet: from, to: s.i > from ? s.i - 1 : s.i }); } } }, s.name); return b; }));
    foot.replaceChildren(...[ibtn(svg('<path d="M8 3v10M3 8h10"/>'), L("加一页", "Add a sheet"), () => { let n = 1; while (S.tabs.some((s) => s.name === L(`工作表${n}`, `Sheet${n}`))) n++; keep(); S.next = L(`工作表${n}`, `Sheet${n}`); tab({ act: "add", name: S.next, to: S.cur + 1 }); }), tabsBox, gone.length ? ibtn(I.tab, L(`${gone.length} 页隐藏着`, `${gone.length} hidden`), (e) => menu(e.currentTarget, gone.map((s) => ({ t: L("显示 ", "Show ") + s.name, run: () => { keep(); S.next = s.name; tab({ act: "show", sheet: s.i }); } })))) : null, sums, ibtn(I.info, L("这个文件里还有什么", "What else is in this file"), about), h("span", { class: "xs-zoom" }, ibtn("−", L("缩小", "Zoom out"), () => zoom(S.z - .1)), ibtn(`<span style="font-size:12.5px">${Math.round(S.z * 100)}%</span>`, L("回到 100%", "Back to 100%"), () => zoom(1)), ibtn("+", L("放大", "Zoom in"), () => zoom(S.z + .1)))].filter(Boolean));
    const on = tabsBox.querySelector("[aria-selected=true]"); if (on) { const l = on.offsetLeft - tabsBox.offsetLeft; if (l < tabsBox.scrollLeft || l + on.offsetWidth > tabsBox.scrollLeft + tabsBox.clientWidth) tabsBox.scrollLeft = l - 40; }
  }
  const tab = (x) => step({ do: "tab", ...x });
  function rename(b, s) { const i = h("input", { value: s.name, maxlength: "31", "aria-label": L("新名字", "New name"), style: `width:${Math.max(b.offsetWidth, 90)}px;height:34px;border:2px solid var(--accent);padding:0 8px`, onblur: () => done(true), onkeydown: (e) => { e.stopPropagation(); if (e.key === "Enter") done(true); if (e.key === "Escape") done(false); } }); let over = false; const done = (ok) => { if (over) return; over = true; const n = i.value.trim(); i.replaceWith(b); if (ok && n && n !== s.name) { if (s.i === S.cur) S.next = n; tab({ act: "rename", sheet: s.i, name: n }).then((k) => { if (!k) S.next = null; }); } back(); }; b.replaceWith(i); i.focus(); i.select(); }
  function tabMenu(b, s) { const seen = S.tabs.filter((x) => x.state === "visible"), p = seen.findIndex((x) => x.i === s.i); menu(b, [{ t: L("改名", "Rename"), run: () => rename(b, s) }, { t: L("复制一页", "Copy"), run: () => tab({ act: "copy", sheet: s.i }) }, { t: L("往左移", "Move left"), off: p < 1, run: () => { S.next = S.name; tab({ act: "move", sheet: s.i, to: seen[p - 1].i }); } }, { t: L("往右移", "Move right"), off: p >= seen.length - 1, run: () => { S.next = S.name; tab({ act: "move", sheet: s.i, to: seen[p + 1].i }); } }, "-", h("div", { class: "xs-sws" }, ["#C00000", "#ED7D31", "#FFC000", "#70AD47", "#0070C0", "#7030A0", "#7F7F7F"].map((c) => h("button", { type: "button", "aria-label": c, title: L("页签颜色", "Tab colour"), style: `background:${c}`, onclick: () => { closeMenu(); tab({ act: "colour", sheet: s.i, colour: c }); } }))), "-", { t: L("隐藏", "Hide"), off: seen.length < 2, run: () => tab({ act: "hide", sheet: s.i }) }, { t: L("删除", "Delete"), off: seen.length < 2, run: () => tab({ act: "delete", sheet: s.i }) }]); }
  function zoom(z) { const k = S.z; S.z = Math.min(Math.max(Math.round(z * 20) / 20, .4), 2.5); const t = scroll.scrollTop / k, l = scroll.scrollLeft / k; measure(); scroll.scrollTop = t * S.z; scroll.scrollLeft = l * S.z; footer(); draw(); }

  // ---------- panels
  const side = (t, ...k) => { ed.side(t, h("div", { class: "xs-form" }, ...k)); }, btnOf = (t, run, main_) => h("button", { type: "button", class: "btn sm" + (main_ ? " accent" : ""), onclick: run }, t);
  function about() {
    const k = [...((S.lay && S.lay.kept) || []).map(([n, zh, en]) => L(`${n} 个${zh}`, `${n} ${en}`)), ...((S.lay && S.lay.pivots) || []).map((p) => L("数据透视表 ", "Pivot table ") + p.name), S.macros ? L("宏", "Macros") : null].filter(Boolean);
    side(L("这个文件里还有", "Also in this file"), k.length ? h("p", {}, L("这一页里还有：", "On this sheet: ") + k.join(L("、", ", ")) + L("。这里不能改，但都原样留在文件里。", ". They cannot be changed here, but they stay in the file as they are.")) : h("p", {}, L("这一页没有这里看不到的东西。", "There is nothing on this sheet that you do not see.")), S.lay && S.lay.locked ? h("p", {}, L("这一页有保护，锁住的格子不能改。", "This sheet is protected: locked cells cannot be changed.")) : null,
      h("p", {}, L("这些事请在 Excel 里做：刷新数据透视表、运行宏、改图表的样式、写批注。", "Please do these in Excel: refresh a pivot table, run macros, change how a chart looks, write notes.")), h("p", {}, L("角上有棕色小三角的格子：这里还不会算那条公式，Excel 打开时会算。", "A cell with a small brown corner: its formula is not known here, Excel works it out when it opens the file.")), h("p", {}, L("常用键：F2 编辑，Alt+Enter 换行，Ctrl+方向键 跳到边上，Ctrl+D 向下填，Alt+= 求和，F4 加 $。", "Keys: F2 edit, Alt+Enter new line, Ctrl+arrow to the edge, Ctrl+D fill down, Alt+= sum, F4 adds $.")));
  }
  function finder(rep) {
    const q = h("input", { value: S.q || "", placeholder: L("找什么（* 和 ? 可以代表别的字）", "Find (* and ? stand for other letters)"), "aria-label": L("找什么", "Find") }), w = h("input", { "aria-label": L("换成", "Replace with"), placeholder: L("换成", "Replace with") }), all_ = h("input", { type: "checkbox" }), cs = h("input", { type: "checkbox" }), wh = h("input", { type: "checkbox" }), out = h("div", { class: "xs-list" }), n = h("p", { role: "status" }); let got = [], k = -1, t = 0;
    const goTo = (i) => { if (!got.length) return; k = (i + got.length) % got.length; const [s, r, c] = got[k]; const go_ = () => select(r, c); if (s !== S.cur) goTab(s).then(go_); else go_(); [...out.children].forEach((b, j) => { b.style.background = j === k ? "var(--accent-soft)" : ""; }); };
    const run = async (jump_) => { S.q = q.value; if (!q.value) { out.replaceChildren(); n.textContent = ""; got = []; return; } try { const j = await ed.view({ sheet: S.cur, find: q.value, ...(all_.checked ? { all: 1 } : {}), ...(cs.checked ? { case: 1 } : {}), ...(wh.checked ? { whole: 1 } : {}) }); got = j.found; k = -1; n.textContent = j.n ? L(`找到 ${j.n} 处`, `${j.n} found`) : L("没有找到", "Nothing found"); out.replaceChildren(...got.slice(0, 200).map(([s, r, c, x], i) => h("button", { type: "button", onclick: () => goTo(i) }, x.slice(0, 40), h("small", {}, (all_.checked ? S.tabs[s].name + " " : "") + at(r, c))))); if (jump_ && got.length) goTo(0); } catch (e) { fail(e); } };
    q.oninput = () => { clearTimeout(t); t = setTimeout(run, 250); }; q.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); if (got.length && k >= 0) goTo(k + (e.shiftKey ? -1 : 1)); else run(true); } if (e.key === "Escape") { ed.side(null); back(); } }; for (const x of [all_, cs, wh]) x.onchange = () => run();
    side(L("查找和替换", "Find and replace"), q, w, h("div", { class: "row" }, btnOf(L("上一个", "Previous"), () => goTo(k - 1)), btnOf(L("下一个", "Next"), () => (got.length ? goTo(k + 1) : run(true)), true), btnOf(L("全部替换", "Replace all"), async () => { if (q.value && await step({ do: "replace", find: q.value, with: w.value, all: all_.checked, case: cs.checked, whole: wh.checked })) run(); })), h("label", { class: "ck" }, all_, L("所有工作表", "All sheets")), h("label", { class: "ck" }, cs, L("区分大小写", "Match case")), h("label", { class: "ck" }, wh, L("整格一样才算", "Whole cell only")), n, out); (rep ? w : q).focus(); q.select(); if (q.value) run();
  }
  async function filterBox(r, c) {
    let j; try { j = await ed.view({ sheet: S.cur, values: at(r, c) }); } catch (e) { return fail(e); }
    const boxes = j.values.map(([t, n, on]) => { const i = h("input", { type: "checkbox", checked: on }); return { t, i, el: h("label", {}, i, t || L("（空的）", "(empty)"), h("small", {}, n)) }; }), q = h("input", { placeholder: L("搜一下", "Search"), "aria-label": L("搜一下", "Search"), oninput: () => { boxes.forEach((b) => { b.el.style.display = b.t.toLowerCase().includes(q.value.toLowerCase()) ? "" : "none"; }); } }), op = h("select", { "aria-label": L("条件", "Condition") }, [[">", "大于", "Greater than"], [">=", "不小于", "At least"], ["<", "小于", "Less than"], ["<=", "不大于", "At most"], ["=", "等于", "Equals"], ["<>", "不等于", "Is not"], ["has", "包含", "Contains"], ["hasnot", "不包含", "Does not contain"]].map(([v, zh, en]) => h("option", { value: v }, L(zh, en)))), v = h("input", { "aria-label": L("值", "Value") }), C = colName(c), done = () => { ed.side(null); back(); };
    side(L(`筛选 ${C} 列`, `Filter column ${C}`), h("div", { class: "row" }, btnOf(L("从小到大", "Smallest first"), () => { step({ do: "sort", ref: j.area, keys: [{ col: C }], header: true }); done(); }), btnOf(L("从大到小", "Largest first"), () => { step({ do: "sort", ref: j.area, keys: [{ col: C, down: true }], header: true }); done(); })), q, h("div", { class: "row" }, btnOf(L("全选", "All"), () => boxes.forEach((b) => { if (b.el.style.display !== "none") b.i.checked = true; })), btnOf(L("全不选", "None"), () => boxes.forEach((b) => { if (b.el.style.display !== "none") b.i.checked = false; }))), h("div", { class: "xs-list" }, boxes.map((b) => b.el)), j.more ? h("p", {}, L(`还有 ${j.more} 种没有列出来，请用下面的条件`, `${j.more} more are not listed: use a condition below`)) : null,
      h("div", { class: "row" }, btnOf(L("只看打勾的", "Show the ticked"), () => { const k = boxes.filter((b) => b.i.checked && b.el.style.display !== "none").map((b) => b.t); if (!k.length) return toast(L("至少留一个", "Keep at least one"), true); step({ do: "filter", col: C, row: r, keep: k.length === boxes.length && !j.more ? null : k }); done(); }, true), btnOf(L("这一列都显示", "Show all"), () => { step({ do: "filter", col: C, row: r, keep: null }); done(); })), h("label", {}, L("或者按条件", "Or by a condition"), op), v, btnOf(L("按条件筛选", "Filter by this"), () => { if (v.value !== "") { step({ do: "filter", col: C, row: r, test: [op.value, v.value] }); done(); } }));
  }
  function looks() {
    const s = active(), num = h("input", { value: s.nf || "General", list: "xs-nf", "aria-label": L("数字格式代码", "Number format code") }), font = h("input", { value: s.ff || S.lay.font, list: "xs-ff", "aria-label": L("字体", "Font") }), sz = h("input", { type: "number", min: "1", max: "400", step: "0.5", value: s.fs || S.lay.size }), ind = h("input", { type: "number", min: "0", max: "15", value: s.ind || 0 }), st = h("input", { type: "checkbox", checked: s.st });
    side(L("格式", "Format"), h("label", {}, L("数字格式（Excel 的写法）", "Number format (as in Excel)"), num), h("datalist", { id: "xs-nf" }, ["General", "0", "0.00", "#,##0", "#,##0.00", "#,##0;[Red]-#,##0", "0%", "0.0%", "yyyy/m/d", "yyyy-mm-dd", 'yyyy"年"m"月"', 'm"月"d"日"', "aaaa", "h:mm", "yyyy/m/d h:mm", '0.0,"千"', "@"].map((v) => h("option", { value: v }))), h("label", {}, L("字体", "Font"), font), h("datalist", { id: "xs-ff" }, ["Microsoft YaHei", "SimSun", "SimHei", "DengXian", "KaiTi", "Calibri", "Arial", "Times New Roman"].map((v) => h("option", { value: v }))), h("label", {}, L("字号", "Size"), sz), h("label", {}, L("缩进", "Indent"), ind), h("label", { class: "ck" }, st, L("删除线", "Strikethrough")),
      h("div", { class: "row" }, btnOf(L("用在选中的格子", "Use for the selection"), () => { const p = {}; if (num.value !== (s.nf || "General")) p.num = num.value; if (font.value !== (s.ff || S.lay.font)) p.font = font.value; if (+sz.value !== (s.fs || S.lay.size)) p.size = +sz.value; if (+ind.value !== (s.ind || 0)) p.indent = +ind.value; if (st.checked !== !!s.st) p.strike = st.checked; if (Object.keys(p).length) format(p); back(); }, true)));
  }
  function rulesBox() {
    const kind = h("select", { "aria-label": L("规则", "Rule") }, [["cell>", "大于", "Greater than"], ["cell<", "小于", "Less than"], ["cell=", "等于", "Equal to"], ["cellbetween", "在两个数之间", "Between"], ["text", "包含文字", "Contains text"], ["late", "日期早于今天", "Date before today"], ["same", "重复的", "Repeated"], ["top", "最大的几个", "Largest few"], ["bar", "数据条", "Data bars"], ["scale", "红黄绿色阶", "Colour scale"], ["formula", "用公式判断", "By a formula"]].map(([v, zh, en]) => h("option", { value: v }, L(zh, en)))), v1 = h("input", { "aria-label": L("值", "Value"), placeholder: L("值", "Value") }), v2 = h("input", { "aria-label": L("第二个值", "Second value"), placeholder: L("第二个值", "Second value") }), look = h("select", { "aria-label": L("颜色", "Colour") }, [["9C0006,FFC7CE", "红", "Red"], ["9C5700,FFEB9C", "黄", "Yellow"], ["006100,C6EFCE", "绿", "Green"], ["1F4E79,DDEBF7", "蓝", "Blue"]].map(([v, zh, en]) => h("option", { value: v }, L(zh, en)))), where = h("p", {}), list = h("textarea", { rows: "3", "aria-label": L("选项", "Choices"), placeholder: L("每行一个选项，或写 =A2:A9", "One choice a line, or =A2:A9") });
    const fit = () => { const k = kind.value; v1.hidden = ["late", "same", "bar", "scale"].includes(k); v2.hidden = k !== "cellbetween"; look.hidden = ["bar", "scale"].includes(k); v1.placeholder = k === "formula" ? `=${at(S.a[0], S.a[1])}>100` : k === "top" ? "10" : L("值", "Value"); where.textContent = L("用在 ", "For ") + sel(); }; kind.onchange = fit; S.onSel = () => { if (document.contains(where)) fit(); else S.onSel = null; };
    side(L("颜色规则和下拉列表", "Colour rules and lists"), where, kind, v1, v2, look, h("div", { class: "row" }, btnOf(L("加上规则", "Add the rule"), () => { const k = kind.value, [color, fill] = look.value.split(","), a = at(S.a[0], S.a[1]), x = { do: "rule", ref: sel(), look: { color, fill } }; if (!v1.hidden && !v1.value && k !== "top") return toast(L("请先写值", "Write a value first"), true); step(k.startsWith("cell") ? { ...x, kind: "cell", op: k.slice(4), value: v1.value, value2: v2.value } : k === "late" ? { ...x, kind: "formula", formula: `=AND(ISNUMBER(${a}),${a}<TODAY())` } : k === "formula" ? { ...x, kind: k, formula: v1.value } : { ...x, kind: k, value: v1.value || 10 }); }, true), btnOf(L("去掉这里的规则", "Take the rules off"), () => step({ do: "rule", ref: sel(), off: true }))), h("hr", { style: "width:100%;border:0;border-top:1px solid var(--line)" }), h("label", {}, L("下拉列表", "List to choose from"), list), h("div", { class: "row" }, btnOf(L("加上列表", "Add the list"), () => { const t = list.value.trim(); if (!t) return; step(t[0] === "=" ? { do: "list", ref: sel(), from: t } : { do: "list", ref: sel(), values: t.split(/[\n,，、]/) }); }), btnOf(L("去掉列表", "Take it off"), () => step({ do: "list", ref: sel(), off: true })))); fit();
  }
  /** Say it in words. The answer comes as steps, is shown on the sheet in green, and counts only after a yes (one cell alone is done at once). */
  let said_ = [];
  function ask(first) {
    const t = h("textarea", { rows: "3", "aria-label": L("要改什么", "What to change"), placeholder: L("比如：这一列改成百分比；加一行合计；逾期的标红；解释这条公式", "For example: make this column percent; add a total row; colour what is late; explain this formula") }), where = h("p", {}), out = h("div", { class: "xs-form", "aria-live": "polite" });
    const fit = () => { where.textContent = L("选中的是 ", "Selected: ") + selAll(); }; S.onSel = () => { if (document.contains(where)) fit(); else S.onSel = null; };
    const send = async () => {
      const wish = t.value.trim(); if (!wish) return; out.replaceChildren(h("p", {}, L("正在想…", "Thinking…"))); go_.disabled = true; S.news = null; draw(); await ed.line; const ver = ed.m.now;
      try {
        const j = await ed.api(`/api/edit/${ed.id}/ask`, "POST", { sheet: S.cur, ref: selAll(), text: wish, said: said_ }); if (!document.contains(out)) return; said_.push(wish);
        if (j.ask) { said_.push("You asked: " + j.ask.q); out.replaceChildren(h("p", { style: "color:var(--ink);font-size:14px" }, j.ask.q), h("div", { class: "xs-chips" }, j.ask.choices.map((c) => h("button", { type: "button", onclick: () => { t.value = c; send(); } }, c)))); return; }
        if (j.explain) { out.replaceChildren(h("p", { style: "color:var(--ink);font-size:14px;line-height:22px;white-space:pre-wrap;user-select:text" }, j.explain)); return; }
        const say = j.say.split(" | "), line = L(say[0], say[say.length - 1]), run = async () => { if (ed.m.now !== ver) return toast(L("表格刚刚改过了，请再说一次", "The sheet has changed since: ask again"), true); S.news = null; if (await step({ do: "many", steps: j.steps, say: j.say }, { by: "model" })) { out.replaceChildren(h("p", { style: "color:var(--good)" }, L("改好了。不对的话按 Ctrl+Z 撤销。", "Done. Ctrl+Z takes it back."))); t.value = ""; } };
        if (!j.big && !j.warn.length && !j.errors.length) return run();
        const mine = j.areas[S.cur]; S.news = mine ? { i: S.cur, areas: mine, now: j.changes.filter((c) => c.tab === S.name).map((c) => ({ a: parseRef(c.at), t: c.now })) } : null;
        const no = L("没有数据变动", "No values change"), many = [j.n ? L(`${j.n} 格的内容会变`, `${j.n} cells get a new content`) : no, j.looks ? L(`${j.looks} 格的样子会变`, `${j.looks} cells get a new look`) : ""].filter(Boolean).join(L("，", ", "));
        out.replaceChildren(...[h("p", { style: "color:var(--ink);font-size:14px;font-weight:600" }, line), h("p", {}, many + L("。还没有改，看一下再定。", ". Nothing has changed yet.")), j.warn.length ? h("p", { style: "color:var(--warn)" }, L("这些数是 AI 自己写的，表里和你的话里都没有，请核对：", "AI wrote these figures itself, they are not in the sheet or in your words, please check: ") + j.warn.join(L("、", ", "))) : null, j.errors.length ? h("p", { style: "color:var(--bad)" }, L("这些格子会变成错误：", "These cells would show an error: ") + j.errors.join(L("、", ", "))) : null, j.excel ? h("p", {}, L(`${j.excel} 格要在 Excel 里才算得出来`, `${j.excel} cells are worked out in Excel only`)) : null,
          h("div", { class: "row" }, btnOf(L("就这样改", "Do it"), run, true), btnOf(L("不要", "No"), () => { S.news = null; out.replaceChildren(); draw(); })), h("div", { class: "xs-chg" }, j.changes.map((c) => h("div", {}, h("b", {}, (c.tab !== S.name ? c.tab + " " : "") + c.at), h("span", {}, c.was ? h("s", {}, c.was) : null, c.now || L("（空）", "(empty)"), c.f ? h("small", { style: "display:block;color:var(--ink-3);overflow-wrap:anywhere" }, c.f) : null)))), j.n > j.changes.length ? h("p", {}, L(`还有 ${j.n - j.changes.length} 格`, `and ${j.n - j.changes.length} more`)) : null].filter(Boolean)); draw();
      } catch (e) { out.replaceChildren(h("p", { style: "color:var(--bad)" }, e.message)); } finally { go_.disabled = false; }
    };
    const go_ = btnOf(L("改", "Go"), send, true), chip = (zh, en) => h("button", { type: "button", onclick: () => { t.value = L(zh, en); send(); } }, L(zh, en)), now = (zh, en, run) => h("button", { type: "button", onclick: run }, L(zh, en));
    t.onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); send(); } if (e.key === "Escape") { ed.side(null); back(); } };
    const k = cell(S.r, S.c);
    side(L("说一句话来改", "Say what to change"), where, t, h("div", { class: "row" }, go_), h("div", { class: "xs-chips" }, k && k.m.f ? chip("解释这条公式", "Explain this formula") : null, chip("写一条公式算这一列", "Write a formula for this column"), chip("把逾期的标红", "Colour what is late")), out, h("p", {}, L("不用 AI，马上做：", "At once, without AI:")), h("div", { class: "xs-chips" }, now("加一行合计", "Add a total row", () => total("SUM")), now("清理空格和文本数字", "Clean spaces and text numbers", () => step({ do: "clean", ref: sel(), how: ["trim", "number", "date", "half"] })), now("画一张图", "Draw a chart", () => step({ do: "chart", ref: sel(), type: "column" })), now("去掉重复的行", "Remove repeated rows", () => step({ do: "dedupe", ref: sel() }))));
    fit(); t.focus(); if (first) { t.value = first; send(); }
  }

  build(); if (touch) input.inputMode = "none";
  return { refresh, key, tools: [], leave() { box.disconnect(); closeMenu(); document.removeEventListener("pointerdown", outside, true); } };
});
