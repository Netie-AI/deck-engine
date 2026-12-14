/* Deck Studio workbench: a ribbon over the deck, a dock of panels on the right, and hand arrangement.
   Loaded after studio.js and uses its helpers (h, ic, api, toast, watch, S, paintDeck, inspector, rerender, revise).
   - Ribbon: Home, Design, Layout, Insert, Review, Export, View. Every button calls an existing action.
   - Dock: Review (the original inspector, untouched), Templates, Arrange. Open several at once, close or
     swap them from the switcher bar or the View tab. Which are open is remembered in this browser.
   - Templates: the same slide on every engine layout (rendered and scored, best first) and the KB templates
     ranked for this slide's content. One click rebuilds the slide: words and figures stay, the arrangement,
     the template's art, sizes and colours change.
   - Arrange: on a template (canvas) slide, drag boxes, resize from the corner, double-click to type, set
     size, colour, bold and alignment, add text or a picture, then save as a new version. */
"use strict";

const WB = {
  tab: (() => { try { return localStorage.getItem("ds-ribbon") || "home"; } catch (e) { return "home"; } })(),
  open: (() => { try { return JSON.parse(localStorage.getItem("ds-dock") || '["review","templates"]'); } catch (e) { return ["review", "templates"]; } })(),
  kb: null, kbFor: null, kbStyle: "", alts: null, altsFor: null, arrange: null, sel: null,
};

const SV = (d) => `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
Object.assign(ICON, {
  pen: SV('<path d="M10.5 2.5l3 3L6 13H3v-3z"/><path d="M9 4l3 3"/>'),
  layout: SV('<rect x="2" y="2.5" width="12" height="11" rx="1.5"/><path d="M2 6h12M7 6v7.5"/>'),
  grid: SV('<rect x="2" y="2" width="5" height="5" rx="1"/><rect x="9" y="2" width="5" height="5" rx="1"/><rect x="2" y="9" width="5" height="5" rx="1"/><rect x="9" y="9" width="5" height="5" rx="1"/>'),
  move: SV('<path d="M8 1.5v13M1.5 8h13M8 1.5l-2 2M8 1.5l2 2M8 14.5l-2-2M8 14.5l2-2M1.5 8l2-2M1.5 8l2 2M14.5 8l-2-2M14.5 8l-2 2"/>'),
  down: SV('<path d="M8 2v8M4.5 6.5L8 10l3.5-3.5M2.5 13.5h11"/>'),
  check: SV('<path d="M3 8.5l3 3 7-7"/>'),
  text: SV('<path d="M3 3.5h10M8 3.5v9.5M6 13h4"/>'),
  eye: SV('<path d="M1.5 8s2.5-4.5 6.5-4.5S14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8z"/><circle cx="8" cy="8" r="2"/>'),
  palette: SV('<path d="M8 1.5a6.5 6.5 0 100 13c1 0 1.3-.8.9-1.5-.5-.9 0-2 1.1-2h1.5a3 3 0 003-3c0-3.6-2.9-6.5-6.5-6.5z"/><circle cx="5" cy="7" r=".8"/><circle cx="8" cy="4.8" r=".8"/><circle cx="11" cy="7" r=".8"/>'),
});
const PANELS = [["review", "Review", "check"], ["templates", "Templates", "layout"], ["arrange", "Arrange", "move"]];
const LAYOUT_NAMES = { dashboard: "Dashboard", exhibits: "Exhibits", chart_drivers: "Chart + drivers", table: "Table", spotlight: "Spotlight",
  framework: "Framework", diagram_side: "Diagram + side", columns: "Columns", grid: "Grid", split: "Split", stack: "Stack", panels: "Panels" };

function wbSave() { try { localStorage.setItem("ds-dock", JSON.stringify(WB.open)); localStorage.setItem("ds-ribbon", WB.tab); } catch (e) {} }
function wbToggle(id, only) {
  if (only) WB.open = [id];
  else WB.open = WB.open.includes(id) ? WB.open.filter((x) => x !== id) : [...WB.open, id];
  wbSave(); paintDeck($(".deck"));
}
function wbShow(id) { if (!WB.open.includes(id)) { WB.open = [...WB.open, id]; wbSave(); } paintDeck($(".deck")); }
const wbBusy = (kinds) => S.job && S.job.status === "running" && S.job.project === S.pid && kinds.includes(S.job.kind);
const curSlide = () => (S.deck && S.deck.slides[S.slide]) || null;
const isCanvas = () => (curSlide() || {}).layout === "canvas";

/* ---------------------------------------------------------------- ribbon */

function ribbon(d) {
  const shuffle = () => rerender({ seed: Math.floor(Math.random() * 9000) + 100, best_of: 0 });
  const B = (label, icon, onclick, opts = {}) => h("button", { class: "rb" + (opts.on ? " on" : ""), title: opts.title || label, disabled: !!opts.disabled, onclick },
    icon ? ic(icon) : null, h("span", {}, label));
  const G = (name, ...btns) => h("div", { class: "rg" }, h("div", { class: "rg-b" }, btns), h("div", { class: "rg-n" }, name));
  const m = S.info.model.available;
  const packSel = h("select", { class: "rsel", title: "Look", onchange: (e) => rerender({ pack: e.target.value }) },
    S.info.packs.map((p) => h("option", { value: p.name, selected: p.name === d.style.pack }, p.name)));
  const densSel = h("select", { class: "rsel", title: "Density", onchange: (e) => rerender({ density: e.target.value }) },
    (S.info.densities || []).map((x) => h("option", { value: x, selected: x === d.style.density }, x)));
  const tabs = {
    home: [G("Slide", B("Edit text", "pen", () => openEditor()), B("Ask Claude", "wand", () => { wbShow("review"); setTimeout(() => { const t = $(".insp textarea"); if (t) t.focus(); }, 50); }, { disabled: !m, title: m ? "Change in words" : "Needs a model key" })),
      G("Composition", B("Shuffle", "shuffle", shuffle), B("Best of 4", "shuffle", () => rerender({ seed: d.style.seed, best_of: 4 }))),
      G("Quality", B("Fix problems", "wand", () => revise("", null), { disabled: !m || !d.fails }), B("Next problem", "eye", () => { const i = nextProblem(d); if (i >= 0) { S.slide = i; paintDeck($(".deck")); } }))],
    design: [G("Look", h("div", { class: "rstack" }, ic("palette"), packSel)), G("Density", densSel), G("Composition", B("Shuffle", "shuffle", shuffle))],
    layout: [G("This slide", B("Other layouts", "grid", () => { wbShow("templates"); loadAlts(true); }, { disabled: !(curSlide() || {}).blocks && !(S.deck && curSlide() && curSlide().layout !== "canvas") }),
        B("KB templates", "layout", () => { wbShow("templates"); loadKb(true); })),
      G("By hand", B(WB.arrange ? "Stop arranging" : "Arrange", "move", () => arrangeToggle(), { on: !!WB.arrange, disabled: !isCanvas(), title: isCanvas() ? "Drag, resize and type on the slide" : "Apply a KB template first; template slides have free boxes" }))],
    insert: [G("On a template slide", B("Text box", "text", () => arrangeAdd("text"), { disabled: !isCanvas() }), B("Picture", "image", () => arrangeAdd("image"), { disabled: !isCanvas() })),
      G("Templates", B("From KB", "layout", () => { wbShow("templates"); loadKb(true); }))],
    review: [G("Checks", B("Next problem", "right", () => { const i = nextProblem(d); if (i >= 0) { S.slide = i; paintDeck($(".deck")); } }), B("Review panel", "panel", () => wbToggle("review", false), { on: WB.open.includes("review") })),
      G("Panel", B("Run the panel", "panel", () => api(`/api/decks/${d.id}/panel`, { body: {} }).then((x) => watch(x.job, "panel")).catch((e) => toast(e.message, true))))],
    export: [G("Download", ...[["deck.pptx", "PowerPoint"], ["deck.pdf", "PDF"], ["contact.png", "Contact sheet"], ["spec.json", "Spec JSON"]].map(([f, l]) =>
      h("a", { class: "rb", href: `/api/decks/${d.id}/file/${f}`, download: "" }, ic("down"), h("span", {}, l))))],
    view: [G("Panels", ...PANELS.map(([id, l, i]) => B(l, i, () => wbToggle(id, false), { on: WB.open.includes(id) }))), G("Focus", B("Only review", "check", () => wbToggle("review", true)), B("Only templates", "layout", () => wbToggle("templates", true)))],
  };
  const names = { home: "Home", design: "Design", layout: "Layout", insert: "Insert", review: "Review", export: "Export", view: "View" };
  return h("div", { class: "ribbon" },
    h("div", { class: "rtabs" }, Object.keys(tabs).map((k) => h("button", { class: k === WB.tab ? "on" : "", onclick: () => { WB.tab = k; wbSave(); paintDeck($(".deck")); } }, names[k])),
      h("span", { style: "flex:1" }), wbBusy(["restyle", "alts", "render", "revise", "edit"]) ? h("span", { class: "rbusy" }, h("span", { class: "thinking" }, h("i"), h("i"), h("i")), (S.job.label || "Working")) : null),
    h("div", { class: "rbody" }, tabs[WB.tab] || tabs.home));
}

/* ---------------------------------------------------------------- dock */

function dock(d, cur) {
  const bar = h("nav", { class: "dockbar", "aria-label": "Panels" }, PANELS.map(([id, l, i]) =>
    h("button", { class: WB.open.includes(id) ? "on" : "", title: (WB.open.includes(id) ? "Close " : "Open ") + l, onclick: () => wbToggle(id, false) }, ic(i), h("span", {}, l))));
  const body = { review: () => inspector(d, cur), templates: () => templatesPanel(d, cur), arrange: () => arrangePanel(d, cur) };
  const panes = WB.open.filter((id) => body[id]).map((id) => {
    const [, label] = PANELS.find((p) => p[0] === id);
    return h("section", { class: "pane pane-" + id },
      h("div", { class: "pane-h" }, h("b", {}, label),
        h("button", { class: "btn xs ghost", title: "Show only this panel", onclick: () => wbToggle(id, true) }, "Only"),
        h("button", { class: "btn xs ghost icon", title: "Close", onclick: () => wbToggle(id, false), html: ICON.x })),
      h("div", { class: "pane-b" }, body[id]()));
  });
  return h("div", { class: "dock" }, panes, bar);
}

/* ---------------------------------------------------------------- templates panel */

async function loadKb(force) {
  const key = `${S.deck.id}:${S.slide}:${WB.kbStyle}`;
  if (!force && WB.kbFor === key) return;
  WB.kbFor = key; WB.kb = null;
  try { WB.kb = await api(`/api/kb/templates?did=${S.deck.id}&n=${S.slide}${WB.kbStyle ? "&style=" + WB.kbStyle : ""}`); }
  catch (e) { WB.kb = { items: [], error: e.message }; }
  paintDeck($(".deck"));
}

async function loadAlts(run) {
  const key = `${S.deck.id}:${S.slide}`;
  if (WB.altsFor !== key) { WB.alts = null; WB.altsFor = key; }
  try { const rows = await api(`/api/decks/${S.deck.id}/alts/${S.slide}`); WB.alts = rows.length ? rows : null; } catch (e) { WB.alts = null; }
  if (!WB.alts && run) {
    try { const r = await api(`/api/decks/${S.deck.id}/alts/${S.slide}`, { body: {} }); watch(r.job, "alts"); } catch (e) { toast(e.message, true); }
  }
  paintDeck($(".deck"));
}

async function restyle(body, label) {
  try { const r = await api(`/api/decks/${S.deck.id}/restyle`, { body: { slide: S.slide, ...body } }); watch(r.job, "restyle"); toast(label || "Rebuilding this slide"); }
  catch (e) { toast(e.message, true); }
}

function templatesPanel(d, cur) {
  const key = `${d.id}:${S.slide}`;
  if (WB.kbFor !== `${key}:${WB.kbStyle}`) setTimeout(() => loadKb(false));
  if (WB.altsFor !== key) setTimeout(() => loadAlts(false));
  const hasBlocks = cur && cur.layout !== "canvas" && !["cover", "section", "statement", "agenda", "closing", "quote"].includes(cur.layout);
  const altBusy = wbBusy(["alts"]);
  const alts = h("div", { class: "sec" },
    h("h3", {}, "Same content, other layouts", WB.alts ? h("button", { class: "btn ghost xs", style: "margin-left:auto", onclick: () => { WB.alts = null; loadAlts(true); } }, "Again") : null),
    h("div", { class: "small muted", style: "margin-bottom:8px" }, "Every word, figure and chart stays. Ranked by the same checks as the deck: fewest problems, then score."),
    !hasBlocks ? h("div", { class: "small muted" }, cur && cur.layout === "canvas" ? "This slide is on a KB template. Pick another template below, or arrange it by hand." : "Covers, dividers and endings have one layout. Try a KB template below.")
      : altBusy ? progress()
      : WB.alts ? h("div", { class: "tgrid" }, WB.alts.map((a, i) => h("button", { class: "tcard" + (a.current ? " cur" : ""), title: `Rebuild slide ${S.slide + 1} on ${LAYOUT_NAMES[a.layout] || a.layout}`,
          onclick: () => restyle({ layout: a.layout }, `Slide ${S.slide + 1} on ${LAYOUT_NAMES[a.layout] || a.layout}`) },
          h("img", { src: `/api/decks/${d.id}/alts/${S.slide}/${a.png}`, loading: "lazy", alt: "" }),
          h("span", { class: "tmeta" }, h("b", {}, `${i + 1}. ${LAYOUT_NAMES[a.layout] || a.layout}`),
            h("span", { class: "badge " + (a.fails ? "bad" : "good") }, a.fails ? `${a.fails} fail` : `score ${a.score ?? "-"}`), a.current ? h("span", { class: "badge" }, "now") : null))))
      : h("button", { class: "btn", style: "width:100%", onclick: () => loadAlts(true) }, ic("shuffle"), "Show this slide on every layout"));
  const kbx = WB.kb;
  const styleSeg = h("div", { class: "seg", style: "display:flex;margin-bottom:8px" }, [["", "All"], ["dense", "Dense"], ["light", "Light pitch"]].map(([v, t]) =>
    h("button", { style: "flex:1", class: WB.kbStyle === v ? "on" : "", onclick: () => { WB.kbStyle = v; loadKb(true); } }, t)));
  const keep = h("input", { type: "checkbox", checked: true, id: "wbKeep" });
  const kb = h("div", { class: "sec" },
    h("h3", {}, "From your KB", kbx ? h("span", { class: "badge", style: "margin-left:auto" }, `${kbx.local_count ?? 0} local${kbx.hub ? " + NAS" : ""}`) : null,
      kbx && kbx.hub ? h("button", { class: "btn sm", style: "margin-left:6px", title: "Pull every template you may read from the Netie KB to this laptop (only what changed)",
        onclick: async (e) => { const b = e.currentTarget; b.disabled = true; b.textContent = "Syncing...";
          try { const r = await api("/api/kb/sync", { method: "POST" }); toast(`KB sync: ${r.pages} new or changed page(s), ${r.total_local} on this laptop`); loadKb(true); }
          catch (err) { toast(err.message || "KB sync failed", true); b.disabled = false; b.textContent = "Sync"; } } }, "Sync") : null),
    h("div", { class: "small muted", style: "margin-bottom:8px" }, "The template keeps its own art, places, sizes, colours and tone. Your words and figures go into its slots; a figure slot with no figure is dropped, never filled."),
    styleSeg,
    h("label", { class: "small", style: "display:flex;gap:6px;align-items:center;margin-bottom:8px" }, keep, "Keep this slide's chart or table (move it after)"),
    !kbx ? h("div", { class: "small muted" }, "Ranking templates for this slide...")
      : kbx.error ? h("div", { class: "small bad" }, kbx.error)
      : !kbx.items.length ? h("div", { class: "small muted" }, `No templates yet. Put KB template folders in ${kbx.local || "~/.deck-studio/kb"}, or set DECK_STUDIO_KB_URL to the NAS hub.`)
      : h("div", { class: "tlist" }, kbx.items.map((t, i) => h("button", { class: "trow", title: `Rebuild slide ${S.slide + 1} on this template`,
          onclick: () => restyle({ template: t.ref, keep_chart: keep.checked }, `Slide ${S.slide + 1} on ${t.archetype || t.name}`) },
          h("img", { src: `/api/kb/pic?ref=${encodeURIComponent(t.ref)}`, loading: "lazy", alt: "" }),
          h("span", { class: "tmeta" }, h("b", {}, `${i + 1}. ${t.archetype || t.name}`),
            h("span", { class: "small muted" }, t.purpose || t.name || ""),
            h("span", { class: "chips" }, h("span", { class: "badge good", title: "How well its slots fit this slide's words and figures" }, `fit ${Math.round((t.fit || 0) * 100)}%`),
              t.quality != null ? h("span", { class: `badge ${t.quality >= 80 ? "good" : t.quality >= 65 ? "" : "warn"}`, title: "Measured page quality: clean background, hierarchy, alignment, contrast, type scale, space, palette" }, `quality ${t.quality}`) : null,
              t.room === 1 ? null : h("span", { class: "badge warn", title: "No free ground big enough for this slide's chart: it goes on a white backing" }, "tight for chart"),
              t.labels && t.labels.kind ? h("span", { class: "badge" }, t.labels.kind) : null,
              t.labels && t.labels.accent ? h("span", { class: "badge" }, t.labels.accent) : null,
              Object.entries(t.counts || {}).filter(([, n]) => n).map(([r, n]) => h("span", { class: "badge" }, `${r} ${n}`)),
              h("span", { class: "badge", title: t.origin && t.origin.original ? `Original: ${t.origin.original}` : "" }, t.origin && t.origin.owner ? `by ${t.origin.owner}` : t.src)))))));
  return h("div", {}, alts, kb);
}

/* ---------------------------------------------------------------- arrange by hand */

async function arrangeToggle() {
  if (WB.arrange) { WB.arrange = null; WB.sel = null; paintDeck($(".deck")); return; }
  if (!isCanvas()) { toast("Apply a KB template first: template slides have free boxes", true); return; }
  try {
    const r = await api(`/api/decks/${S.deck.id}/boxes/${S.slide}`);
    WB.arrange = { did: S.deck.id, slide: S.slide, boxes: r.boxes.map((b) => ({ ...b })), dirty: false, undo: [] };
    WB.sel = null; wbShow("arrange");
  } catch (e) { toast(e.message, true); }
}

function arrangeAdd(kind) {
  if (!WB.arrange) { arrangeToggle().then(() => WB.arrange && arrangeAdd(kind)); return; }
  const A = WB.arrange;
  const push = (b) => { A.undo.push(JSON.stringify(A.boxes)); A.boxes.push(b); A.dirty = true; WB.sel = A.boxes.length - 1; paintDeck($(".deck")); };
  if (kind === "text") push({ x: 0.35, y: 0.42, w: 0.3, h: 0.08, text: "New text", role: "body", size: 32, color: "#333333", kind: "text" });
  else {
    const f = h("input", { type: "file", accept: "image/png,image/jpeg,image/webp" });
    f.onchange = () => { const file = f.files[0]; if (!file) return; if (file.size > 4e6) { toast("Pictures up to 4 MB", true); return; }
      const rd = new FileReader(); rd.onload = () => push({ x: 0.35, y: 0.3, w: 0.3, h: 0.4, image: { src: rd.result, licence: "own", fit: "cover" }, kind: "image", role: "picture" }); rd.readAsDataURL(file); };
    f.click();
  }
}

function arrangeStage(d) {
  const A = WB.arrange;
  const bg = h("img", { class: "slide-big arr-bg", src: `/api/decks/${d.id}/canvas-bg/${S.slide}`, alt: "" });
  bg.onerror = () => { bg.src = `/api/decks/${d.id}/slide/${S.slide + 1}.png`; };   // no template art: the render underneath
  const wrap = h("div", { class: "arr" }, bg);
  const layer = h("div", { class: "arr-layer" });
  wrap.append(layer);
  const W = () => wrap.clientWidth || 1, H = () => wrap.clientHeight || 1;
  A.boxes.forEach((b, i) => {
    if (b.delete) return;
    const el = h("div", { class: "abox k-" + (b.kind || "text") + (WB.sel === i ? " sel" : ""), "data-i": i, title: b.kind === "text" ? "Drag to move, corner to resize, double-click to type" : b.kind });
    el.style.cssText = `left:${b.x * 100}%;top:${b.y * 100}%;width:${b.w * 100}%;height:${b.h * 100}%`;
    const body = b.kind === "text" ? h("div", { class: "atext", "data-pt": b.size || 28,
      style: `color:${b.color || "#333"};font-weight:${b.bold ? 700 : 400};text-align:${b.align || "left"};justify-content:${{ left: "flex-start", center: "center", right: "flex-end" }[b.align || "left"]}` }, b.text || "")
      : b.kind === "image" && b.image ? h("img", { src: b.image.src, alt: "", style: "width:100%;height:100%;object-fit:cover;pointer-events:none" })
      : h("div", { class: "aph" }, b.kind === "chart" ? "Chart (native)" : b.kind);
    el.append(body, h("span", { class: "atag" }, `${i + 1} ${b.role || b.kind}`), h("i", { class: "agrip" }));
    el.addEventListener("pointerdown", (e) => {
      if (e.target.isContentEditable) return;
      WB.sel = i; layer.querySelectorAll(".abox").forEach((x) => x.classList.toggle("sel", x === el));
      const rz = e.target.classList.contains("agrip");
      const s = { x: e.clientX, y: e.clientY, b: { ...b } };
      A.undo.push(JSON.stringify(A.boxes));
      el.setPointerCapture(e.pointerId);
      const mv = (ev) => {
        const dx = (ev.clientX - s.x) / W(), dy = (ev.clientY - s.y) / H();
        if (rz) { b.w = Math.max(0.02, s.b.w + dx); b.h = Math.max(0.02, s.b.h + dy); }
        else { b.x = Math.min(1, Math.max(-0.02, s.b.x + dx)); b.y = Math.min(1, Math.max(-0.02, s.b.y + dy)); }
        el.style.left = `${b.x * 100}%`; el.style.top = `${b.y * 100}%`; el.style.width = `${b.w * 100}%`; el.style.height = `${b.h * 100}%`;
        A.dirty = true;
      };
      const up = () => { el.removeEventListener("pointermove", mv); el.removeEventListener("pointerup", up); paintArrangePane(); };
      el.addEventListener("pointermove", mv); el.addEventListener("pointerup", up);
      e.preventDefault();
    });
    if (b.kind === "text") el.addEventListener("dblclick", () => {
      const t = el.querySelector(".atext");
      t.contentEditable = "true"; t.focus();
      const r = document.createRange(); r.selectNodeContents(t); const s2 = getSelection(); s2.removeAllRanges(); s2.addRange(r);
      t.onblur = () => { t.contentEditable = "false"; if (t.textContent !== (b.text || "")) { A.undo.push(JSON.stringify(A.boxes)); b.text = t.textContent; A.dirty = true; paintArrangePane(); } };
      t.onkeydown = (ev) => { if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); t.blur(); } if (ev.key === "Escape") { t.textContent = b.text || ""; t.blur(); } };
    });
    layer.append(el);
  });
  const fit = () => layer.querySelectorAll(".atext").forEach((t) => { t.style.fontSize = `${(+t.dataset.pt) * W() / 1920}px`; });
  new ResizeObserver(fit).observe(wrap);
  bg.addEventListener("load", fit);
  return h("div", {}, wrap, h("div", { class: "small muted", style: "margin-top:6px" },
    "Boxes sit where the slide draws them. Drag to move, pull the corner to resize, double-click a text box to type. Save makes a new version and runs the checks again."));
}

function paintArrangePane() { const p = $(".pane-arrange .pane-b"); if (p && S.deck) p.replaceChildren(arrangePanel(S.deck, curSlide())); }

async function arrangeSave() {
  const A = WB.arrange;
  const boxes = A.boxes.map((b) => {
    const o = { x: +b.x.toFixed(4), y: +b.y.toFixed(4), w: +b.w.toFixed(4), h: +b.h.toFixed(4) };
    if (typeof b.i === "number") o.i = b.i;
    if (b.delete) o.delete = true;
    if (b.kind === "text") Object.assign(o, { text: b.text, size: b.size, color: b.color, bold: !!b.bold, align: b.align || "left", role: b.role || "body" });
    if (b.image) o.image = b.image;
    return o;
  });
  WB.arrange = null; WB.sel = null;
  restyle({ boxes }, `Saving slide ${S.slide + 1}`);
}

function arrangePanel(d, cur) {
  const A = WB.arrange;
  if (!A || A.did !== d.id || A.slide !== S.slide) {
    if (A && (A.did !== d.id || A.slide !== S.slide)) WB.arrange = null;
    return h("div", { class: "sec" }, h("h3", {}, "Arrange by hand"),
      h("div", { class: "small muted", style: "margin-bottom:10px" }, isCanvas()
        ? "Move and resize every box on this template slide, change its words, size, colour, weight and alignment, add text or a picture."
        : "Free boxes come with KB templates. Open Templates, pick one for this slide, then arrange it here."),
      h("button", { class: "btn", style: "width:100%", disabled: !isCanvas(), onclick: arrangeToggle }, ic("pen"), "Start arranging"),
      !isCanvas() ? h("button", { class: "btn ghost", style: "width:100%;margin-top:8px", onclick: () => { wbShow("templates"); loadKb(true); } }, "Open templates") : null);
  }
  const b = WB.sel !== null ? A.boxes[WB.sel] : null;
  const set = (k, v) => { A.undo.push(JSON.stringify(A.boxes)); b[k] = v; A.dirty = true; paintDeck($(".deck")); };
  const props = !b ? h("div", { class: "small muted" }, "Click a box on the slide to change it.") : h("div", { class: "props" },
    h("div", { class: "small" }, h("b", {}, `Box ${WB.sel + 1}`), ` · ${b.role || b.kind}`),
    b.kind === "text" ? [
      (() => { const t = h("textarea", { class: "field", rows: 3, onchange: (e) => set("text", e.target.value) }); t.value = b.text || ""; return t; })(),
      h("div", { class: "prow" }, h("label", {}, "Size", h("input", { class: "field", type: "number", min: 8, max: 400, value: Math.round(b.size || 28), onchange: (e) => set("size", +e.target.value) })),
        h("label", {}, "Colour", h("input", { type: "color", value: /^#[0-9a-f]{6}$/i.test(b.color || "") ? b.color : "#333333", onchange: (e) => set("color", e.target.value.toUpperCase()) }))),
      h("div", { class: "seg", style: "display:flex" }, [["left", "Left"], ["center", "Centre"], ["right", "Right"]].map(([v, t]) => h("button", { style: "flex:1", class: (b.align || "left") === v ? "on" : "", onclick: () => set("align", v) }, t)),
        h("button", { style: "flex:1", class: b.bold ? "on" : "", onclick: () => set("bold", !b.bold) }, "Bold")),
      h("div", { class: "prow" }, h("button", { class: "btn xs", onclick: () => set("size", Math.round((b.size || 28) * 1.1)) }, "A+"), h("button", { class: "btn xs", onclick: () => set("size", Math.round((b.size || 28) / 1.1)) }, "A-"))] : null,
    h("div", { class: "prow" }, h("button", { class: "btn xs", onclick: () => set("delete", true) }, "Remove box"),
      h("button", { class: "btn xs", onclick: () => { A.undo.push(JSON.stringify(A.boxes)); A.boxes.push({ ...b, i: undefined, x: b.x + 0.02, y: b.y + 0.02 }); A.dirty = true; WB.sel = A.boxes.length - 1; paintDeck($(".deck")); } }, "Duplicate")));
  return h("div", {},
    h("div", { class: "sec" }, h("h3", {}, `Arranging slide ${S.slide + 1}`, A.dirty ? h("span", { class: "badge warn", style: "margin-left:auto" }, "unsaved") : null),
      h("div", { class: "prow" }, h("button", { class: "btn primary sm", disabled: !A.dirty, onclick: arrangeSave }, "Save as new version"),
        h("button", { class: "btn sm", disabled: !A.undo.length, onclick: () => { A.boxes = JSON.parse(A.undo.pop()); A.dirty = true; paintDeck($(".deck")); } }, "Undo"),
        h("button", { class: "btn ghost sm", onclick: () => { WB.arrange = null; WB.sel = null; paintDeck($(".deck")); } }, "Cancel")),
      h("div", { class: "prow", style: "margin-top:8px" }, h("button", { class: "btn xs", onclick: () => arrangeAdd("text") }, ic("plus"), "Text"), h("button", { class: "btn xs", onclick: () => arrangeAdd("image") }, ic("plus"), "Picture"))),
    h("div", { class: "sec" }, h("h3", {}, "Selected box"), props),
    h("div", { class: "sec" }, h("h3", {}, `Boxes (${A.boxes.filter((x) => !x.delete).length})`),
      h("div", { class: "blist" }, A.boxes.map((x, i) => x.delete ? null : h("button", { class: WB.sel === i ? "on" : "", onclick: () => { WB.sel = i; paintDeck($(".deck")); } },
        h("span", { class: "badge" }, x.role || x.kind), h("span", {}, (x.text || x.kind || "").slice(0, 40)))))));
}
