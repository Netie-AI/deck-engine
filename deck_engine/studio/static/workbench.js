/* Deck Studio workbench: a ribbon over the deck and a dock of panels on the right.
   Loaded after studio.js and uses its helpers (h, ic, api, toast, watch, S, paintDeck, inspector, rerender, revise);
   editor.js (loaded next) adds the live slide, its tabs and panes.
   - Ribbon: Home, Insert, Design, Transitions, Animations, Slide Show, Layout, Review, View, Export.
   - Dock: Format, Motion, Notes, Code (editor.js), Review (the original inspector, untouched), Templates.
     Open several at once, close or swap them from the switcher bar or the View tab. Which are open is
     remembered in this browser.
   - Templates: the same slide on every engine layout (rendered and scored, best first) and the KB templates
     ranked for this slide's content. One click rebuilds the slide: words and figures stay, the arrangement,
     the template's art, sizes and colours change. */
"use strict";

const WB = {
  tab: (() => { try { return localStorage.getItem("ds-ribbon") || "home"; } catch (e) { return "home"; } })(),
  open: (() => { try { return JSON.parse(localStorage.getItem("ds-dock") || '["format"]').filter((x) => x !== "arrange"); } catch (e) { return ["format"]; } })(),
  kb: null, kbFor: null, kbStyle: "", alts: null, altsFor: null,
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
const PANELS = [["format", "Format", "pen"], ["motion", "Motion", "motion"], ["notes", "Notes", "notes"], ["code", "Code", "code"], ["review", "Review", "check"], ["templates", "Templates", "layout"]];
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
    design: [G("Look", h("div", { class: "rstack" }, ic("palette"), packSel)), G("Density", densSel), G("Composition", B("Shuffle", "shuffle", shuffle)),
      G("N decks",
        h("input", { class: "rsel", id: "manyN", type: "number", min: 1, max: 8, value: String((S.info && S.info.many_n) || 3), title: "How many decks", style: "width:52px" }),
        (() => { const s = h("select", { class: "rsel", id: "manyMode", title: "Same style or one pack per deck" },
          h("option", { value: "reseed" }, "Same style, new seed"),
          h("option", { value: "styles" }, "One pack per deck")); s.value = (S.info && S.info.many_mode) || "reseed"; return s; })(),
        B("Make N decks", "slides", () => makeMany(), { title: "Same-style reseed keeps the pack and varies the seed" }))],
    layout: [G("This slide", B("Other layouts", "grid", () => { wbShow("templates"); loadAlts(true); }, { disabled: !(curSlide() || {}).blocks && !(S.deck && curSlide() && curSlide().layout !== "canvas") }),
        B("KB templates", "layout", () => { wbShow("templates"); loadKb(true); })),
      G("By hand", B("Free layout", "move", () => toFree(), { on: isFree(edSlide()), disabled: isFree(edSlide()), title: "Turn this slide into boxes you can drag, resize and type in" }))],
    review: [G("Checks", B("Next problem", "right", () => { const i = nextProblem(d); if (i >= 0) { S.slide = i; paintDeck($(".deck")); } }), B("Review panel", "panel", () => wbToggle("review", false), { on: WB.open.includes("review") })),
      G("Panel", B("Run the panel", "panel", () => api(`/api/decks/${d.id}/panel`, { body: {} }).then((x) => watch(x.job, "panel")).catch((e) => toast(e.message, true))))],
    export: [G("Download", ...[["deck.pptx", "PowerPoint"], ["deck.pdf", "PDF"], ["contact.png", "Contact sheet"], ["spec.json", "Spec JSON"]].map(([f, l]) =>
      h("a", { class: "rb", href: `/api/decks/${d.id}/file/${f}`, download: "" }, ic("down"), h("span", {}, l))))],
    view: [G("Panels", ...PANELS.map(([id, l, i]) => B(l, i, () => wbToggle(id, false), { on: WB.open.includes(id) }))), G("Focus", B("Only format", "pen", () => wbToggle("format", true)), B("Only review", "check", () => wbToggle("review", true))),
      ...edViewGroups(B, G)],
  };
  const ed = edRibbonTabs(d, B, G);   // the editor's tabs; Home keeps the composition and quality groups after its own
  Object.assign(tabs, { home: [...ed.home, ...tabs.home.slice(1)], insert: ed.insert, transitions: ed.transitions, animations: ed.animations, slideshow: ed.slideshow });
  const order = ["home", "insert", "design", "transitions", "animations", "slideshow", "layout", "review", "view", "export"];
  const names = { home: "Home", insert: "Insert", design: "Design", transitions: "Transitions", animations: "Animations", slideshow: "Slide Show", layout: "Layout", review: "Review", export: "Export", view: "View" };
  return h("div", { class: "ribbon" },
    h("div", { class: "rtabs" }, order.map((k) => h("button", { class: k === WB.tab ? "on" : "", onclick: () => { WB.tab = k; wbSave(); paintDeck($(".deck")); } }, names[k])),
      h("span", { style: "flex:1" }), h("span", { class: "ed-status" }), wbBusy(["restyle", "alts", "render", "revise", "edit", "many"]) ? h("span", { class: "rbusy" }, h("span", { class: "thinking" }, h("i"), h("i"), h("i")), (S.job.label || "Working")) : null),
    h("div", { class: "rbody" }, tabs[WB.tab] || tabs.home));
}

/* ---------------------------------------------------------------- dock */

function dock(d, cur) {
  const bar = h("nav", { class: "dockbar", "aria-label": "Panels" }, PANELS.map(([id, l, i]) =>
    h("button", { class: WB.open.includes(id) ? "on" : "", title: (WB.open.includes(id) ? "Close " : "Open ") + l, onclick: () => wbToggle(id, false) }, ic(i), h("span", {}, l))));
  const body = { review: () => inspector(d, cur), templates: () => templatesPanel(d, cur), format: formatPane, motion: motionPane, notes: notesPane, code: codePane };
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
          h("span", { class: "tmeta" }, h("b", {}, `${i + 1}. `, h("span", {}, LAYOUT_NAMES[a.layout] || a.layout)),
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
          h("span", { class: "tmeta" }, h("b", { "data-raw": true }, `${i + 1}. ${t.archetype || t.name}`),
            h("span", { class: "small muted", "data-raw": true }, t.purpose || t.name || ""),
            h("span", { class: "chips" }, h("span", { class: "badge good", title: "How well its slots fit this slide's words and figures" }, `fit ${Math.round((t.fit || 0) * 100)}%`),
              t.quality != null ? h("span", { class: `badge ${t.quality >= 80 ? "good" : t.quality >= 65 ? "" : "warn"}`, title: "Measured page quality: clean background, hierarchy, alignment, contrast, type scale, space, palette" }, `quality ${t.quality}`) : null,
              t.room === 1 ? null : h("span", { class: "badge warn", title: "No free ground big enough for this slide's chart: it goes on a white backing" }, "tight for chart"),
              t.labels && t.labels.kind ? h("span", { class: "badge" }, t.labels.kind) : null,
              t.labels && t.labels.accent ? h("span", { class: "badge", "data-raw": true }, t.labels.accent) : null,
              Object.entries(t.counts || {}).filter(([, n]) => n).map(([r, n]) => h("span", { class: "badge" }, `${r} ${n}`)),
              h("span", { class: "badge", title: t.origin && t.origin.original ? `Original: ${t.origin.original}` : "" }, t.origin && t.origin.owner ? `by ${t.origin.owner}` : t.src)))))));
  return h("div", {}, alts, kb);
}
