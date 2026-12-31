/* Deck Studio front end. No framework: a small element helper, one state object, hash routes.
   Flow: home composer (words, data, reference slides, format) -> AI reads it once and asks a few
   questions -> the user answers them all at once -> the deck is built. Changes are asked for in words. */
"use strict";

const S = { info: null, pid: null, p: null, tab: "chat", deck: null, slide: 0, job: null, jobFor: null, poll: null,
            recent: [], scope: "slide", answers: null, editing: false, photos: null,
            draft: { prompt: "", files: [], refs: [], kb: [], format: null, pack: null } };
const $ = (sel, el = document) => el.querySelector(sel);
const TABS = ["chat", "data", "deck"];
const DATA_EXT = /\.(csv|tsv|json|xlsx|xlsm)$/i;
const NOTE_EXT = /\.(docx|pdf|pptx|html?|txt|md|markdown|png|jpe?g|webp)$/i;
const REF_EXT = /\.(pptx|pdf|png|jpe?g|webp)$/i;
const PIC_EXT = /\.(png|jpe?g|webp)$/i;

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v;          // only for static icon markup
    else if (k === "style" && typeof v === "string") el.setAttribute("style", v);
    else if (k in el && typeof v !== "string") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat(9)) if (c !== null && c !== undefined && c !== false) el.append(c.nodeType ? c : String(c));
  return el;
}
const ICON = {
  search: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5L14 14"/></svg>',
  x: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M4 4l8 8M12 4l-8 8"/></svg>',
  plus: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M8 3v10M3 8h10"/></svg>',
  left: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M10 4L6 8l4 4"/></svg>',
  right: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M6 4l4 4-4 4"/></svg>',
  send: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M8 13V3M3.5 7.5L8 3l4.5 4.5"/></svg>',
  shuffle: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M2 4h2.5c3 0 4 8 7 8H14M2 12h2.5c1.2 0 2-1.2 2.7-2.6M9.3 6.6C10 5.2 10.8 4 12 4h2M12 2l2 2-2 2M12 10l2 2-2 2"/></svg>',
  file: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><path d="M4 1.5h5l3 3v10H4z"/><path d="M9 1.5v3h3"/></svg>',
  table: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2" y="3" width="12" height="10" rx="1.5"/><path d="M2 6.5h12M6 6.5V13"/></svg>',
  slides: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><rect x="1.5" y="3" width="10" height="7" rx="1"/><path d="M4.5 13h10V6"/></svg>',
  spark: '<svg viewBox="0 0 16 16" fill="currentColor"><path d="M8 1.5l1.4 4.1 4.1 1.4-4.1 1.4L8 12.5 6.6 8.4 2.5 7l4.1-1.4z"/></svg>',
  wand: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M3 13l7-7M9 3v2M12 6h2M11.5 3.5l1-1M4 3l.5 1.5L6 5l-1.5.5L4 7l-.5-1.5L2 5l1.5-.5z"/></svg>',
  doc: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"><path d="M4 1.5h5l3 3v10H4z"/><path d="M6 8h4M6 10.5h4M6 5.5h2"/></svg>',
  image: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><rect x="2" y="3" width="12" height="10" rx="1.5"/><circle cx="6" cy="6.5" r="1.2"/><path d="M2.5 12l3.5-3.5 2.5 2.5 2-2 3 3"/></svg>',
  panel: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><circle cx="4" cy="5" r="1.6"/><circle cx="8" cy="4" r="1.6"/><circle cx="12" cy="5" r="1.6"/><path d="M1.5 13c0-2 1.2-3.5 2.5-3.5S6.5 11 6.5 13M5.5 12c0-2.2 1.1-4 2.5-4s2.5 1.8 2.5 4M9.5 13c0-2 1.2-3.5 2.5-3.5s2.5 1.5 2.5 3.5"/></svg>',
};
const fileIcon = (name) => (DATA_EXT.test(name) ? "table" : PIC_EXT.test(name) ? "image" : "doc");
const ic = (name) => h("span", { html: ICON[name], style: "display:inline-flex" });
/** replaceChildren that skips empty slots (it would print "null"). */
const fill = (el, ...kids) => el.replaceChildren(...kids.flat(9).filter((x) => x !== null && x !== undefined && x !== false));

async function api(path, opts = {}) {
  const init = { method: opts.method || (opts.body !== undefined || opts.raw ? "POST" : "GET"), headers: {} };
  if (opts.raw) { init.body = opts.raw; init.headers["Content-Type"] = "application/octet-stream"; }
  else if (opts.body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.body); }
  const r = await fetch(path, init);
  const t = await r.text();
  let j = null;
  try { j = t ? JSON.parse(t) : null; } catch (e) { j = null; }
  if (!r.ok) throw new Error((j && (j.error || (j.detail && JSON.stringify(j.detail)))) || `${r.status} ${r.statusText}`);
  return j;
}

let toastT = 0;
function toast(msg, bad) {
  document.querySelectorAll(".toast").forEach((x) => x.remove());
  const el = h("div", { class: "toast" + (bad ? " bad" : ""), role: bad ? "alert" : "status" }, msg);
  document.body.append(el);
  clearTimeout(toastT);
  toastT = setTimeout(() => el.remove(), bad ? 8000 : 3200);
}
const fmtN = (n) => (n === null || n === undefined || n === "" ? "" : typeof n === "number" ? n.toLocaleString() : String(n));
const kb = (n) => (n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`);
const ago = (t) => {
  if (!t) return "";
  const s = Date.now() / 1000 - t;
  if (s < 60) return "just now"; if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(t * 1000).toLocaleDateString();
};
const fmtOf = (k) => (S.info.formats || []).find((f) => f.key === k);
const packOf = (k) => S.info.packs.find((p) => p.name === k);
const modelLabel = (id) => ((S.info.model.models || []).find((m) => m.id === id) || {}).label || id;

/** An image that shows a shimmer until it has loaded. */
function lazyImg(src, alt = "") {
  const ph = h("div", { class: "ph" });
  const img = h("img", { alt, decoding: "async" });   // not lazy: a detached image with lazy loading never loads
  img.onload = () => ph.replaceWith(img);
  img.onerror = () => ph.classList.remove("ph");
  // Chrome still waits for a detached image, so a cold format preview would hold window load.
  const start = () => { img.src = src; };
  if (document.readyState === "complete") start();
  else window.addEventListener("load", start, { once: true });
  return ph;
}

function swatch(pack) {
  const c = (pack && pack.colors) || {};
  return h("span", { class: "sw" }, [c.paper, c.accent, c.accent2 || c.ink].map((x) => h("i", { style: `background:${x || "#ddd"}` })));
}

/* ---------------------------------------------------------------- shell */

async function boot() {
  [S.info, S.templates] = await Promise.all([api("/api/info"), api("/api/templates").catch(() => [])]);
  $("#ver").textContent = "v" + S.info.version;
  paintModel();
  themeInit();
  $("#modelBtn").onclick = openSettings;
  $("#tabs").onclick = (e) => { const b = e.target.closest("button"); if (b && S.pid) go(b.dataset.tab); };
  window.addEventListener("hashchange", route);
  document.addEventListener("keydown", keys);
  await loadRecent();
  route();
}

function paintModel() {
  const m = S.info.model;
  const r = m.roles || {};
  $("#modelBtn").replaceChildren(h("span", { class: "dot " + (m.available ? "ok" : "off") }),
    h("span", { class: "lbl" }, !m.available ? "Set up a model (rules only now)" : m.provider === "mock" ? m.provider_label : m.llm_model ? `${m.provider_label} · ${m.llm_model}` : `${modelLabel(r.understand.model)} reads · ${modelLabel(r.write.model)} writes`),
    ic("right"));
}

function themeInit() {
  let cur = "auto";
  try { cur = localStorage.getItem("ds-theme") || "auto"; } catch (e) {}
  const seg = $("#theme");
  const paint = () => seg.querySelectorAll("button").forEach((b) => { b.classList.toggle("on", b.dataset.v === cur); b.setAttribute("aria-pressed", b.dataset.v === cur); });
  seg.onclick = (e) => {
    const b = e.target.closest("button"); if (!b) return;
    cur = b.dataset.v;
    if (cur === "auto") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = cur;
    try { cur === "auto" ? localStorage.removeItem("ds-theme") : localStorage.setItem("ds-theme", cur); } catch (e) {}
    paint();
  };
  paint();
}

async function loadRecent() {
  S.recent = await api("/api/projects");
  const nav = $("#recent");
  nav.replaceChildren(...(S.recent.length ? S.recent.map((r) => h("a", { href: `#/p/${r.id}`, class: r.id === S.pid ? "on" : "" },
    h("span", { class: "t", "data-raw": !!r.title }, r.title || "Untitled"),
    h("span", { class: "m" }, ago(r.updated), r.slides ? ` · ${r.slides} slides` : "",
      r.score !== undefined && r.score !== null ? h("span", { class: "badge " + (r.fails ? "bad" : "good") }, String(r.score)) : null)))
    : [h("div", { class: "small muted", style: "padding:8px 10px" }, "Decks you make appear here.")]));
}

function go(tab) { location.hash = `#/p/${S.pid}/${tab}`; }

async function route() {
  if (location.hash === "#settings") { history.replaceState(null, "", location.pathname); openSettings(); }       // "More settings" on the connections page
  const m = location.hash.match(/^#\/p\/([a-z0-9]+)(?:\/(\w+))?/);
  if (!m) { S.pid = null; S.p = null; $("#top").classList.add("hide"); loadRecent(); return home(); }
  const [, pid, tab] = m;
  if (pid !== S.pid || !S.p) {
    S.pid = pid; S.deck = null; S.slide = 0; S.answers = null; S.editing = false;
    if (S.job && S.job.project !== pid && S.job.status !== "running") S.job = null;
    try { S.p = await api(`/api/projects/${pid}`); } catch (e) { toast(e.message, true); location.hash = "#/"; return; }
  }
  S.tab = TABS.includes(tab) ? tab : (S.p.current && !(S.job && S.job.status === "running") ? "deck" : "chat");
  paintTop();
  loadRecent();
  if (S.pending && S.pending.pid === pid) { const p = S.pending; S.pending = null; watch(p.job, p.kind); return; }
  render();
}

function paintTop() {
  $("#top").classList.remove("hide");
  const prompt = (S.p.request && S.p.request.prompt) || (S.p.brief && S.p.brief.brief) || "";
  const named = S.p.title || prompt.split("\n")[0].slice(0, 160);
  $("#ptitle").toggleAttribute("data-raw", !!named);        // the user's words: zh.js leaves them alone
  $("#ptitle").textContent = named || "Untitled deck";
  const pending = S.p.understanding && !S.p.current;
  document.querySelectorAll("#tabs button").forEach((b) => {
    b.classList.toggle("on", b.dataset.tab === S.tab);
    b.querySelector(".pip") && b.querySelector(".pip").remove();
    if (b.dataset.tab === "chat" && pending && S.tab !== "chat") b.append(h("span", { class: "pip" }));
  });
}

function render() {
  const v = $("#view");
  if (!S.pid) return;
  const fn = { chat: vChat, data: vData, deck: vDeck }[S.tab];
  v.replaceChildren(fn());
}

async function refresh() {
  S.p = await api(`/api/projects/${S.pid}`);
  paintTop();
  render();
}

/* ---------------------------------------------------------------- home: the composer */

function home() {
  const d = S.draft;
  const v = $("#view");
  v.scrollTop = 0;
  const ta = h("textarea", { rows: 3, placeholder: "e.g. A management review of warehouse capacity for the operations head: which sites are nearly full, what it costs us, and what to approve this month.", oninput: () => { d.prompt = ta.value; grow(); } });
  ta.value = d.prompt;
  const grow = () => { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 320) + "px"; };
  setTimeout(grow);
  const att = h("div", { class: "att" });
  // A PPTX, PDF or picture can be content (read for facts) or a look to copy; one click swaps it.
  const swap = (from, to, i) => { to.push(from.splice(i, 1)[0]); paintAtt(); };
  const paintAtt = () => att.replaceChildren(
    ...d.files.map((f, i) => h("span", { class: "chip", title: DATA_EXT.test(f.name) ? "A table: charts and figures bind to its rows" : "Read for facts, dates, results and lessons" },
      ic(fileIcon(f.name)), h("span", { "data-raw": true }, f.name), h("i", {}, kb(f.size)),
      REF_EXT.test(f.name) ? h("button", { class: "swap", title: "Use it as a look to copy instead", onclick: () => swap(d.files, d.refs, i) }, "content") : null,
      h("button", { title: "Remove", html: ICON.x, onclick: () => { d.files.splice(i, 1); paintAtt(); } }))),
    ...d.refs.map((f, i) => h("span", { class: "chip ref", title: "Reference slides: the deck mirrors their structure and colours" }, ic("slides"), h("span", { "data-raw": true }, f.name),
      h("button", { class: "swap", title: "Read it for content instead", onclick: () => swap(d.refs, d.files, i) }, "copy look"),
      h("button", { title: "Remove", html: ICON.x, onclick: () => { d.refs.splice(i, 1); paintAtt(); } }))),
    ...(d.kb || []).map((k, i) => h("span", { class: "chip ref kbchip", title: "From the team Huawei-KB: the deck copies its structure, palette and fonts (masked text, no pictures)" }, ic("slides"), h("b", { class: "kbtag" }, "Huawei-KB"), h("span", { "data-raw": true }, k.title),
      h("button", { title: "Remove", html: ICON.x, onclick: () => { d.kb.splice(i, 1); paintAtt(); } }))),
    ...(d.files.length + d.refs.length > 1 ? [h("span", { class: "small muted", style: "align-self:center" }, `${d.files.length + d.refs.length} files`)] : []));
  paintAtt();
  const addFiles = (list, asRef) => {
    const bad = [];
    for (const f of list) {
      if (asRef && REF_EXT.test(f.name)) d.refs.push(f);
      else if (DATA_EXT.test(f.name) || NOTE_EXT.test(f.name)) d.files.push(f);
      else bad.push(f.name);
    }
    if (bad.length) toast(`Skipped ${bad.slice(0, 3).join(", ")}${bad.length > 3 ? ` and ${bad.length - 3} more` : ""}: the studio reads tables (CSV, Excel, JSON), Word, PDF, PowerPoint, web pages, text and pictures`, true);
    paintAtt();
  };
  $("#fileData").onchange = (e) => { addFiles([...e.target.files], false); e.target.value = ""; };
  $("#fileRef").onchange = (e) => { addFiles([...e.target.files], true); e.target.value = ""; };
  const go = h("button", { class: "btn accent", onclick: () => start(go) }, "Start", ic("right"));
  const langSeg = h("div", { class: "seg lang", title: "The deck's language. Auto follows your words and files." });
  const paintLang = () => langSeg.replaceChildren(...[[null, "Auto"], ["zh", "中文"], ["en", "English"]].map(([k, t]) =>
    h("button", { class: (d.lang || null) === k ? "on" : "", onclick: () => { d.lang = k; paintLang(); } }, t)));
  paintLang();
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) start(go); });
  const comp = h("div", { class: "composer" }, ta, att,
    h("div", { class: "bar" },
      h("button", { class: "btn ghost sm", onclick: () => $("#fileData").click(), title: "Select everything at once: tables (CSV, Excel, JSON), Word, PDF, PowerPoint, notes and pictures (photos of whiteboards, screenshots, scans are read by AI)." }, ic("plus"), "Add files"),
      h("button", { class: "btn ghost sm", onclick: () => $("#fileRef").click(), title: "PPTX, PDF or slide pictures. The deck copies their slide types, density and colours, never logos." }, ic("slides"), "Copy a deck's look"),
      h("button", { class: "btn ghost sm", onclick: () => kbPicker(d, paintAtt, comp), title: "Pick a team deck from Huawei-KB on the NAS to copy its look. Your own files stay separate." }, ic("search"), "From Huawei-KB"),
      h("span", { class: "sp" }),
      langSeg,
      h("span", { class: "small muted" }, "Ctrl+Enter"), go));
  ["dragenter", "dragover"].forEach((ev) => comp.addEventListener(ev, (e) => { e.preventDefault(); comp.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => comp.addEventListener(ev, (e) => { e.preventDefault(); comp.classList.remove("over"); }));
  comp.addEventListener("drop", (e) => addFiles([...e.dataTransfer.files], false));

  const grid = h("div", { class: "formats" });
  const paintFormats = () => grid.replaceChildren(...S.info.formats.map((f) => {
    const pack = d.pack || f.pack;
    return h("button", { class: "fmt" + (d.format === f.key ? " on" : ""), onclick: () => { d.format = d.format === f.key ? null : f.key; paintFormats(); } },
      h("div", { class: "shots" }, [0, 1, 2].map((n) => lazyImg(`/api/format-preview/${f.key}/${pack}/${n}.png`))),
      h("div", { class: "meta" }, h("b", {}, f.label, d.format === f.key ? h("span", { class: "badge acc" }, "Chosen") : null),
        h("span", {}, f.about),
        h("div", { class: "tags" }, h("span", { class: "badge" }, `${f.slides} slides`), h("span", { class: "badge" }, f.density))));
  }));
  paintFormats();
  const looks = h("div", { class: "looks" });
  const paintLooks = () => looks.replaceChildren(
    h("button", { class: "look" + (!d.pack ? " on" : ""), onclick: () => { d.pack = null; paintLooks(); paintFormats(); } }, h("span", { class: "sw" }, h("i", { style: "background:linear-gradient(90deg,#eee,#bbb)" })), "The format's own"),
    ...S.info.packs.map((p) => h("button", { class: "look" + (d.pack === p.name ? " on" : ""), title: p.label, onclick: () => { d.pack = p.name; paintLooks(); paintFormats(); } }, swatch(p), p.name)));
  paintLooks();

  const recent = S.recent.slice(0, 8);
  const m = S.info.model;
  v.replaceChildren(h("div", { class: "hero" },
    h("h1", {}, "What should the deck ", h("em", {}, "say"), "?"),
    h("p", { class: "lead" }, "Say it in your own words and drop in every file you have: tables, reports, notes, screenshots. ", m.available ? "AI reads them all once, asks a few questions, then builds the deck. " : "",
      "Every number on a slide is checked against your files."),
    comp,
    !m.available ? h("div", { class: "note warn", style: "margin-top:14px;display:block" }, "No model yet: your data is laid out by rules, without a storyline. ", h("a", { href: "/#/connect" }, "Connect a model")) : null,
    h("div", { class: "sect" }, h("h2", {}, "Format"), h("span", { class: "muted" }, "How the deck reads: words per slide, structure, length. Optional; AI picks one if you don't.")),
    grid,
    h("div", { class: "sect" }, h("h2", {}, "Look"), h("span", { class: "muted" }, "Colours and type. Change it any time after the deck is made.")),
    looks,
    recent.length ? [h("div", { class: "sect" }, h("h2", {}, "Recent")),
      h("div", { class: "recents" }, recent.map((r) => h("a", { class: "rc", href: `#/p/${r.id}` },
        r.current ? h("img", { src: `/api/decks/${r.current}/slide/1.png`, loading: "lazy", alt: "" }) : h("div", { class: "ph0" }),
        h("div", { class: "meta" }, h("b", { "data-raw": !!r.title }, r.title || "Untitled"), h("span", {}, ago(r.updated))))))] : null));
  if (!d.prompt) ta.focus();
}

async function start(btn) {
  const d = S.draft;
  if (!d.prompt.trim() && !d.files.length) { toast("Say what the deck is for, or add data", true); return; }
  const label = (t) => { btn.disabled = true; btn.replaceChildren(t, h("span", { class: "thinking" }, h("i"), h("i"), h("i"))); };
  try {
    label("Starting");
    const { id } = await api("/api/projects", { method: "POST" });
    let k = 0;
    for (const f of d.files) {
      k++;
      label(d.files.length > 2 ? `Reading ${k} of ${d.files.length}` : `Reading ${f.name}`);
      try { await api(`/api/projects/${id}/files?filename=${encodeURIComponent(f.name)}`, { raw: f }); }
      catch (e) { toast(`${f.name}: ${e.message}`, true); }
    }
    for (const f of d.refs) {
      label(`Reading slides of ${f.name}`);
      try { await api(`/api/projects/${id}/refs?filename=${encodeURIComponent(f.name)}`, { raw: f }); }
      catch (e) { toast(`${f.name}: ${e.message}`, true); }
    }
    for (const k of d.kb || []) {
      label(`Fetching ${k.title} from Huawei-KB`);
      try { await api(`/api/projects/${id}/refs/kb?item=${encodeURIComponent(k.id)}`, { method: "POST" }); }
      catch (e) { toast(`Huawei-KB: ${e.message}`, true); }
    }
    label("Handing over");
    const r = await api(`/api/projects/${id}/start`, { body: { prompt: d.prompt, format: d.format, pack: d.pack, lang: d.lang || null } });
    S.draft = { prompt: "", files: [], refs: [], kb: [], format: null, pack: null, lang: d.lang || null };
    S.pid = id; S.p = await api(`/api/projects/${id}`); S.tab = "chat"; S.deck = null; S.answers = null; S.editing = false;
    location.hash = `#/p/${id}/chat`;
    watch(r.job, "understand");
  } catch (e) {
    toast(e.message, true);
    btn.disabled = false; btn.replaceChildren("Start", ic("right"));
  }
}

/* Huawei-KB picker: search the team library on the NAS, add decks as looks to copy */
async function kbPicker(d, paintAtt, anchor) {
  const old = $("#kbPick"); if (old) { old.remove(); return; }
  const list = h("div", { class: "kblist" }, h("div", { class: "small muted" }, "Checking Huawei-KB…"));
  const q = h("input", { type: "search", placeholder: "Search team decks: title, e.g. 交付, 汇报, DTRb", class: "kbq" });
  const box = h("div", { id: "kbPick", class: "kbpick" }, h("div", { class: "kbhead" }, h("b", {}, "Huawei-KB"), h("span", { class: "small muted", id: "kbHost" }, ""),
    h("button", { class: "btn ghost sm", onclick: () => box.remove() }, "Close")), q, list);
  anchor.after(box);
  const st = await api("/api/kb/status").catch((e) => ({ ok: false, error: e.message }));
  $("#kbHost").textContent = st.host ? `${st.host}${st.ok ? ` · ${st.decks} decks` : ""}` : "";
  if (!st.configured) { list.replaceChildren(h("div", { class: "small" }, "Not set up. Add DECK_STUDIO_KB_URL and DECK_STUDIO_KB_TOKEN to ~/.deck-studio/.env, then restart the studio.")); return; }
  if (!st.ok) { list.replaceChildren(h("div", { class: "small" }, st.error || "Huawei-KB is not reachable. Turn Tailscale on.")); return; }
  let t;
  const load = async () => {
    try {
      const { items } = await api(`/api/kb/search?q=${encodeURIComponent(q.value)}`);
      list.replaceChildren(...(items.length ? items.map((it) => {
        const on = (d.kb || []).some((k) => k.id === it.id);
        return h("button", { class: "kbitem" + (on ? " on" : ""), onclick: () => {
          d.kb = d.kb || []; const i = d.kb.findIndex((k) => k.id === it.id);
          if (i >= 0) d.kb.splice(i, 1); else d.kb.push({ id: it.id, title: it.title }); paintAtt(); load(); } },
          h("span", { class: "sw" }, ...(it.palette || []).slice(0, 4).map((c) => h("i", { style: `background:${c}` }))),
          h("span", { class: "kbt" }, h("b", { "data-raw": true }, it.title), h("span", { class: "small muted" }, [it.work_type, it.slides ? `${it.slides} slides` : "", (it.fonts || [])[0], it.day].filter(Boolean).join(" · "))),
          it.score != null ? h("span", { class: "badge" }, String(it.score)) : null, on ? h("span", { class: "badge acc" }, "Added") : null);
      }) : [h("div", { class: "small muted" }, "No decks match.")]));
    } catch (e) { list.replaceChildren(h("div", { class: "small" }, e.message)); }
  };
  q.oninput = () => { clearTimeout(t); t = setTimeout(load, 250); };
  load(); q.focus();
}

/* ---------------------------------------------------------------- the conversation */

function who(name) {
  return h("div", { class: "who" }, h("span", { class: "av", html: ICON.spark }), name);
}

function vChat() {
  const p = S.p;
  const c = h("div", { class: "convo" });
  const req = p.request;
  if (!req) {
    c.append(h("div", { class: "msg" }, who("Deck Studio"), h("div", { class: "say" }, "This deck was made with the older step-by-step flow. Say what it is for and I will read the data again."),
      startBox((p.brief && p.brief.brief) || "")));
    return c;
  }
  const files = [...new Set(p.datasets.filter((d) => d.file).map((d) => d.file))];
  const loose = p.datasets.filter((d) => !d.file && !d.extracted);
  c.append(h("div", { class: "msg me" },
    h("div", { class: "bubble", "data-raw": !!req.prompt }, req.prompt || "(no words: read the data and tell its story)"),
    h("div", { class: "att" }, files.map((f) => h("span", { class: "chip" }, ic("table"), h("span", { "data-raw": true }, f))),
      loose.map((d) => h("span", { class: "chip" }, ic("table"), h("span", { "data-raw": true }, d.label))),
      (p.files || []).map((n) => h("span", { class: "chip", title: n.note || "" }, ic(n.kind === "picture" ? "image" : "doc"), h("span", { "data-raw": true }, n.name),
        h("i", {}, n.pages ? `${n.pages} p` : n.chars ? `${Math.max(1, Math.round(n.chars / 1000))}k chars` : n.images ? "picture" : ""))),
      (p.refs || []).map((r) => r.kind === "kb" ? h("span", { class: "chip ref kbchip", title: "From Huawei-KB (team library on the NAS)" }, ic("slides"), h("b", { class: "kbtag" }, "Huawei-KB"), h("span", { "data-raw": true }, r.name), h("i", {}, `${(r.facts || []).length} slides`)) :
        h("span", { class: "chip ref" }, ic("slides"), h("span", { "data-raw": true }, r.name), h("i", {}, `${r.pages || 0} pages`),
        /\.pptx$/i.test(r.name) ? h("button", { class: "swap", title: "Rebuild this deck with deck-engine and compare it slide by slide (no model)", onclick: () => learnRef(r) },
          "compare") : null)),
      req.format ? h("span", { class: "chip" }, h("span", {}, fmtOf(req.format) ? fmtOf(req.format).label : req.format)) : null,
      req.pack ? h("span", { class: "chip" }, swatch(packOf(req.pack)), h("span", {}, req.pack)) : null)));
  const j = S.job && S.job.project === S.pid ? S.job : null;
  if (j && j.kind === "understand" && (j.status === "running" || j.status === "error")) {
    c.append(h("div", { class: "msg" }, who(S.info.model.available ? "AI" : "Deck Studio"), progress()));
  }
  const u = p.understanding;
  if (u) c.append(understanding(u));
  if (j && j.kind === "build" && (j.status === "running" || j.status === "error")) {
    c.append(h("div", { class: "msg" }, who("Building"), progress()));
  }
  if (p.current) {
    c.append(resultCard());
    for (const v of p.decks.slice(1)) c.append(h("div", { class: "sysline" }, `v${v.rev || "?"} · ${v.label || ""} · score ${v.score ?? "-"}`));
  }
  if (j && ["render", "revise"].includes(j.kind) && (j.status === "running" || j.status === "error")) c.append(h("div", { class: "msg" }, who("Changing the deck"), progress()));
  if (p.current) c.append(h("div", { class: "dock" }, changeBox()));
  return c;
}

function startBox(text) {
  const ta = h("textarea", { rows: 3, placeholder: "What should the deck say, and to whom?" });
  ta.value = text;
  return h("div", { class: "composer" }, ta, h("div", { class: "bar" }, h("span", { class: "sp" }),
    h("button", { class: "btn accent", onclick: async () => {
      try { const r = await api(`/api/projects/${S.pid}/start`, { body: { prompt: ta.value } }); S.p = await api(`/api/projects/${S.pid}`); watch(r.job, "understand"); }
      catch (e) { toast(e.message, true); }
    } }, "Read again", ic("right"))));
}

function understanding(u) {
  const p = S.p;
  const m = h("div", { class: "msg" }, who(u.by ? "AI" : "Deck Studio"));
  m.append(h("div", { class: "say", "data-raw": !!u.by }, u.summary.split(/\n+/).map((t) => h("p", {}, t))));
  const facts = h("div", { class: "facts" });
  const made = p.datasets.filter((d) => d.extracted);
  for (const d of made) {
    const cols = d.columns.filter((c) => c.key !== "sheet").map((c) => c.label || c.key);
    facts.append(h("div", { class: "fact form" }, h("span", { class: "k" }, "A1"),
      h("div", {}, h("b", { "data-raw": true }, d.label), ` read cell by cell from ${d.extracted.from.length} sheet(s): ${cols.slice(0, 6).join(", ")}${cols.length > 6 ? ", ..." : ""}.`,
        d.extracted.missing && d.extracted.missing.length ? h("span", { class: "muted" }, ` ${d.extracted.missing.length} cell(s) not found.`) : "")));
  }
  for (const d of p.datasets.filter((x) => !x.extracted && x.role !== "raw")) {
    facts.append(h("div", { class: "fact data" }, h("span", { class: "k" }, "#"), h("div", {}, h("b", { "data-raw": true }, d.label), `: ${fmtN(d.rows)} rows, ${d.columns.length} columns.`, d.about ? h("span", { "data-raw": true }, ` ${d.about}`) : "")));
  }
  const byId = Object.fromEntries((p.files || []).map((n) => [n.id, n]));
  for (const f of u.files || []) {
    const n = byId[f.file];
    if (!n) continue;
    facts.append(h("div", { class: "fact" + (f.use ? " data" : "") }, h("span", { class: "k", html: n.kind === "picture" ? ICON.image : ICON.doc }),
      h("div", {}, h("b", { "data-raw": true }, n.name), f.about ? h("span", { "data-raw": !!u.by }, `: ${f.about}`) : "", n.read ? h("span", { class: "badge acc", style: "margin-left:6px" }, "pictures read by AI") : null,
        !f.use ? h("span", { class: "muted" }, " Not used on the slides.") : null)));
  }
  const priv = [...new Set([...p.datasets.flatMap((d) => (d.private || []).map((x) => x.kind)), ...(p.files || []).flatMap((n) => n.private || [])])];
  if (priv.length) facts.append(h("div", { class: "fact priv" }, h("span", { class: "k" }, "!"), h("div", {}, h("b", {}, "Personal data found and kept off the slides: "), priv.join(", "),
    S.info.model.available ? ". AI only sees it masked." : ". It is masked wherever the studio shows it.")));
  if (u.reference && u.reference.summary) facts.append(h("div", { class: "fact form" }, h("span", { class: "k", html: ICON.slides }), h("div", {}, h("b", {}, "Copying the reference: "), h("span", { "data-raw": true }, u.reference.summary),
    u.reference.palette && u.reference.palette.length ? h("span", { style: "display:inline-flex;gap:3px;margin-left:6px;vertical-align:middle" }, u.reference.palette.map((x) => h("i", { style: `width:12px;height:12px;border-radius:3px;background:${x};display:inline-block` }))) : null)));
  for (const s of u.suggest || []) facts.append(h("div", { class: "fact sugg" }, h("span", { class: "k" }, "+"), h("div", {}, h("b", {}, "Could add: "), h("span", { "data-raw": !!u.by }, s))));
  for (const n of u.notes || []) facts.append(h("div", { class: "fact" }, h("span", { class: "k" }, "i"), h("div", { "data-raw": !!u.by }, n)));
  if (facts.childElementCount) m.append(facts);
  m.append(photoCard(u));

  const built = !!p.current && !S.editing;
  if (built) {
    const rows = (u.questions || []).map((q) => {
      const a = (p.answers || {})[q.id];
      return a ? h("div", {}, h("span", { class: "muted", "data-raw": !!u.by }, q.question), h("b", { "data-raw": !!u.by || ![].concat(a).every((x) => q.options.includes(x)) }, Array.isArray(a) ? a.join(", ") : a)) : null;
    }).filter(Boolean);
    if ((p.answers || {})._note) rows.push(h("div", {}, h("span", { class: "muted" }, "Also"), h("b", { "data-raw": true }, p.answers._note)));
    m.append(h("div", { class: "answered" }, rows.length ? rows : h("div", { class: "muted" }, "Built with the suggested answers."),
      h("div", { style: "margin-top:6px" }, h("button", { class: "btn ghost sm", onclick: () => { S.editing = true; render(); } }, "Change the answers and rebuild"))));
    return m;
  }
  if (!S.answers) {
    S.answers = {};
    for (const q of u.questions || []) {
      const prev = (p.answers || {})[q.id];
      S.answers[q.id] = prev !== undefined ? prev : q.multi ? [q.options[q.recommended]] : q.options[q.recommended];
    }
    S.answers._note = (p.answers || {})._note || "";
  }
  const qs = h("div", { class: "qs" });
  (u.questions || []).forEach((q, i) => qs.append(questionCard(q, i, u.by)));
  const note = h("textarea", { class: "field", rows: 2, placeholder: "Anything else? A slide you need, a figure to lead with, what to leave out." });
  note.value = S.answers._note || "";
  note.oninput = () => { S.answers._note = note.value; };
  qs.append(h("div", { class: "q", style: `animation-delay:${(u.questions || []).length * 90}ms` },
    h("h3", {}, h("span", { class: "n" }, String((u.questions || []).length + 1)), "Anything else?"), note));
  m.append(qs, answersBar(u));
  return m;
}

/** The cover photo: the look's own photo, a free photo found online for this deck, or none. */
function photoCard(u) {
  const p = S.p;
  const cur = p.photo || { mode: p.pack_photo ? "pack" : "none" };
  const pack = (p.request || {}).pack || ((fmtOf((u.deck || {}).format) || {}).pack) || "";
  if (!S.photos || S.photos.pid !== S.pid) S.photos = { pid: S.pid, items: u.photos || [], note: u.photo_note || "", q: u.photo || "" };
  const box = h("div", { class: "photos-card" });
  const choose = async (mode, id, tile) => {
    if (tile) tile.classList.add("busy");
    try {
      const r = await api(`/api/projects/${S.pid}/photo`, { method: "PUT", body: { mode, id } });
      S.p.photo = r.photo;
      paint();
      if (S.p.current) toast("Cover photo set. Re-render the deck to see it.");
    } catch (e) { toast(e.message, true); if (tile) tile.classList.remove("busy"); }
  };
  const tile = (img, label, on, onclick, title) => {
    const t = h("button", { class: "ptile" + (on ? " on" : ""), title: title || label, "data-raw": !!title, onclick: () => onclick(t) }, img, h("span", {}, label));
    return t;
  };
  const q = h("input", { class: "field", placeholder: "Search free photos (Wikimedia Commons, CC0)" });
  const find = async (btn) => {
    if (!q.value.trim()) return;
    btn.disabled = true;
    try { const r = await api(`/api/projects/${S.pid}/photos/search?q=${encodeURIComponent(q.value.trim())}`); S.photos.items = r.items; S.photos.q = q.value.trim(); S.photos.note = r.items.length ? "" : "Nothing free to use came back. Try plainer words."; paint(); }
    catch (e) { toast(e.message, true); btn.disabled = false; }
  };
  const paint = () => {
    const c = S.p.photo || cur;
    q.value = S.photos.q || "";
    const sbtn = h("button", { class: "btn sm", onclick: () => find(sbtn) }, "Search");
    q.onkeydown = (e) => { if (e.key === "Enter") find(sbtn); };
    const picked = c.mode === "chosen" ? c : null;
    fill(box,
      h("div", { class: "ph-h" }, h("b", {}, "Cover photo"),
        h("span", { class: "small muted", "data-raw": !!picked }, picked ? `${picked.credit || ""}${picked.licence ? ` · ${picked.licence}` : ""}` : c.mode === "pack" ? "The look's own photo (CC0)" : "No photo: a clean cover"),
        picked && picked.page ? h("a", { class: "small", href: picked.page, target: "_blank", rel: "noopener noreferrer" }, "source") : null,
        S.p.current ? h("button", { class: "btn ghost sm", style: "margin-left:auto", onclick: () => { api(`/api/decks/${S.p.current}/render`, { body: {} }).then((r) => watch(r.job, "render")).catch((e) => toast(e.message, true)); } }, ic("shuffle"), "Re-render with it") : null),
      h("div", { class: "ptiles" },
        S.p.pack_photo && pack ? tile(lazyImg(`/api/pack-photo/${pack}.jpg`), "Look's own", c.mode === "pack", (t) => choose("pack", null, t)) : null,
        tile(h("div", { class: "none" }, "Aa"), "No photo", c.mode === "none", (t) => choose("none", null, t)),
        S.photos.items.map((it) => tile(lazyImg(it.thumb_url, it.title), it.title || it.provider, picked && picked.id === it.id, (t) => choose("chosen", it.id, t),
          `${it.title} · ${it.credit} · ${it.licence}`))),
      h("div", { class: "ph-search" }, q, sbtn),
      S.photos.note ? h("div", { class: "hint" }, S.photos.note) : null);
  };
  paint();
  return box;
}

function questionCard(q, i, by) {      // by: a model wrote it, so its words stay as they are
  const card = h("div", { class: "q", style: `animation-delay:${i * 90}ms` });
  const opts = h("div", { class: "opts" });
  const other = h("input", { class: "field other", placeholder: "Your answer" });
  const isOther = () => { const a = S.answers[q.id]; return a !== undefined && a !== "" && !q.options.includes(Array.isArray(a) ? a[0] : a) && !q.multi; };
  if (isOther()) { other.value = S.answers[q.id]; card.classList.add("has-other"); }
  other.oninput = () => { S.answers[q.id] = other.value; };
  const paint = () => {
    const a = S.answers[q.id];
    fill(opts, ...q.options.map((o, k) => h("button", { class: "opt" + ((q.multi ? (a || []).includes(o) : a === o) ? " on" : ""), onclick: () => {
      if (q.multi) {
        const cur = new Set(S.answers[q.id] || []);
        cur.has(o) ? cur.delete(o) : cur.add(o);
        S.answers[q.id] = [...cur];
      } else { S.answers[q.id] = o; card.classList.remove("has-other"); }
      paint();
    } }, h("span", { "data-raw": !!by }, o), k === q.recommended ? h("span", { class: "rec" }, "suggested") : null)),
    q.multi ? null : h("button", { class: "opt" + (card.classList.contains("has-other") ? " on" : ""), onclick: () => {
      card.classList.add("has-other"); S.answers[q.id] = other.value; paint(); setTimeout(() => other.focus(), 30);
    } }, "Other..."));
  };
  paint();
  card.append(h("h3", {}, h("span", { class: "n" }, String(i + 1)), h("span", { "data-raw": !!by }, q.question), q.multi ? h("span", { class: "small muted" }, "pick any") : null), opts, other);
  return card;
}

function answersBar(u) {
  const req = S.p.request || {};
  const fmtLabels = new Set((S.info.formats || []).map((f) => f.label));
  const asksFormat = (u.questions || []).some((q) => q.options.filter((o) => fmtLabels.has(o)).length >= 2);
  const fmt = h("select", { title: "Format" }, S.info.formats.map((f) => h("option", { value: f.key }, f.label)));
  fmt.value = req.format || (u.deck && u.deck.format) || "review";
  const look = h("select", { title: "Look" }, h("option", { value: "" }, "Format's own look"), S.info.packs.map((p) => h("option", { value: p.name }, p.name)));
  look.value = req.pack || "";
  const btn = h("button", { class: "btn accent lg", onclick: () => buildDeck(btn, asksFormat ? null : fmt.value, look.value) }, ic("wand"), S.p.current ? "Rebuild the deck" : "Build the deck");
  const running = S.job && S.job.status === "running" && S.job.project === S.pid;
  btn.disabled = running;
  return h("div", { class: "answers-bar" },
    asksFormat ? null : [h("span", { class: "small muted" }, "Format"), fmt],
    h("span", { class: "small muted" }, "Look"), look, h("span", { class: "sp" }),
    S.editing ? h("button", { class: "btn ghost", onclick: () => { S.editing = false; S.answers = null; render(); } }, "Cancel") : null, btn);
}

async function buildDeck(btn, format, pack) {
  try {
    btn.disabled = true;
    const r = await api(`/api/projects/${S.pid}/build`, { body: { answers: S.answers || {}, format, pack: pack || "", best_of: 2 } });
    S.editing = false;
    S.p = await api(`/api/projects/${S.pid}`);
    watch(r.job, "build");
  } catch (e) { toast(e.message, true); btn.disabled = false; }
}

function resultCard() {
  const cur = S.p.decks.find((d) => d.id === S.p.current) || {};
  const did = S.p.current;
  const n = Math.min(4, cur.slides || 4);
  return h("div", { class: "result" },
    h("div", { class: "strip", onclick: () => go("deck") }, Array.from({ length: n }, (_, i) => h("img", { src: `/api/decks/${did}/slide/${i + 1}.png`, loading: "lazy", alt: "" }))),
    h("div", { class: "rb" }, h("b", { "data-raw": !!S.p.title }, S.p.title || "Your deck"),
      cur.score !== undefined ? h("span", { class: "badge " + (cur.fails ? "bad" : "good") }, cur.fails ? `${cur.fails} to fix` : `score ${cur.score}`) : null,
      h("span", { style: "flex:1" }),
      h("a", { class: "btn sm", href: `/api/decks/${did}/file/deck.pptx`, download: "" }, ic("file"), "PowerPoint"),
      h("button", { class: "btn primary sm", onclick: () => go("deck") }, "Open the deck", ic("right"))));
}

function changeBox() {
  const ta = h("textarea", { rows: 1, placeholder: "Ask for a change to the whole deck: shorter, more charts, a slide on costs, plainer words..." });
  const send = async () => {
    if (!ta.value.trim()) return;
    try { const r = await api(`/api/decks/${S.p.current}/revise`, { body: { instruction: ta.value, slide: null } }); ta.value = ""; watch(r.job, "revise"); }
    catch (e) { toast(e.message, true); }
  };
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });
  ta.addEventListener("input", () => { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 200) + "px"; });
  const m = S.info.model.available;
  return h("div", { class: "composer" }, ta, h("div", { class: "bar" },
    h("span", { class: "small muted" }, m ? "Enter to send. The model rewrites, the studio checks every figure again." : "Changes in words need a model key (ASCEND_API_KEY or OPENVAULT_KEY)."),
    h("span", { class: "sp" }), h("button", { class: "btn accent sm icon", title: "Send", disabled: !m, onclick: send, html: ICON.send })));
}

/* ---------------------------------------------------------------- data */

function vData() {
  const p = S.p;
  const page = h("div", { class: "page" });
  page.append(h("div", { class: "page-h" }, h("div", {}, h("h1", {}, "Your files"),
      h("p", {}, "What the deck may use. Charts, tables and figures bind to table rows; form-like sheets are read cell by cell and every value keeps its address. Documents and pictures are read for facts, dates and results.")),
    h("div", { class: "actions" },
      h("button", { class: "btn", onclick: () => $("#fileData").click() }, ic("plus"), "Add files"),
      p.request ? h("button", { class: "btn primary", onclick: reread, title: "AI reads the request and the data again and asks again" }, ic("spark"), "Read again") : null)));
  $("#fileData").onchange = async (e) => { await upload([...e.target.files]); e.target.value = ""; };
  const u = p.understanding;
  if (u && (u.suggest || []).length) page.append(h("div", { class: "note acc", style: "margin-bottom:16px;display:block" }, h("b", {}, "AI suggests adding: "),
    h("ul", { style: "margin:6px 0 0;padding-left:18px" }, u.suggest.map((s) => h("li", { "data-raw": !!u.by }, s)))));
  const priv = [...new Set(p.datasets.flatMap((d) => (d.private || []).map((x) => x.kind)))];
  if (priv.length) page.append(h("div", { class: "note warn", style: "margin-bottom:16px" }, `Personal data found: ${priv.join(", ")}. It is masked for the model, and a slide that prints it fails the check.`));
  const list = h("div", { class: "stack" });
  const tidy = p.datasets.filter((d) => d.role !== "raw");
  const raw = p.datasets.filter((d) => d.role === "raw");
  if (!p.datasets.length && !(p.files || []).length) list.append(h("div", { class: "drop" }, h("h3", {}, "No files yet"),
    h("div", { class: "muted" }, "Tables (CSV, Excel, JSON), Word, PDF, PowerPoint, notes and pictures. A deck without files may use only figures you give in words.")));
  if ((p.files || []).length) list.append(filesCard(p.files));
  for (const ds of tidy) list.append(dsCard(ds));
  if (raw.length) {
    list.append(h("h2", { style: "margin-top:12px" }, "Form-like sheets"),
      h("div", { class: "muted small", style: "margin-top:-8px" }, "Kept as they are. The tables above were read from them; personal values are masked here."));
    for (const ds of raw) list.append(rawCard(ds));
  }
  page.append(list);
  return page;
}

const READS = { time: "a trend over time", rank: "a ranking", group: "totals by group", pivot: "a trend by category", pair: "actual against plan" };

function dsCard(ds) {
  const cols = ds.columns.map((c) => h("span", { class: "chip" + (c.type === "number" ? " n" : ""), title: c.type === "number" ? `min ${fmtN(c.min)} · max ${fmtN(c.max)} · sum ${fmtN(c.sum)}` : `${c.distinct} distinct` },
    h("i", {}, c.type === "number" ? "#" : c.type === "date" ? "d" : "Aa"), h("span", { "data-raw": true }, c.label && c.label !== c.key ? c.label : c.key), c.unit ? h("i", { "data-raw": true }, c.unit) : null));
  const keys = ds.columns.map((c) => c.key);
  const num = new Set(ds.columns.filter((c) => c.type === "number").map((c) => c.key));
  let showCells = false;
  const tableBox = h("div", { class: "tbl-wrap", "data-raw": true });
  const paint = () => {
    const rows = ds.preview;
    const cells = (ds.extracted && ds.extracted.cells) || [];
    tableBox.replaceChildren(h("table", { class: "tbl" }, h("thead", {}, h("tr", {}, keys.map((k) => h("th", { class: num.has(k) ? "n" : "" }, k)))),
      h("tbody", {}, rows.map((r, i) => h("tr", {}, keys.map((k) => showCells && cells[i] && cells[i][k]
        ? h("td", { class: "addr" }, cells[i][k]) : h("td", { class: num.has(k) ? "n" : "" }, fmtN(r[k]))))))));
  };
  paint();
  const x = ds.extracted;
  return h("div", { class: "card" },
    h("div", { class: "card-h" }, h("h3", { "data-raw": true }, ds.label), h("span", { class: "badge" }, `${fmtN(ds.rows)} rows · ${ds.columns.length} columns`),
      x ? h("span", { class: "badge acc" }, x.method === "model" ? "mapped by AI" : "read by rules") : null,
      h("span", { style: "flex:1" }),
      x ? h("button", { class: "btn ghost sm", onclick: (e) => { showCells = !showCells; e.target.textContent = showCells ? "Show values" : "Show cell addresses"; paint(); } }, "Show cell addresses") : null,
      h("button", { class: "btn ghost sm icon", title: "Remove", html: ICON.x, onclick: async () => {
        await api(`/api/projects/${S.pid}/data/${ds.name}`, { method: "DELETE" }); await refresh();
      } })),
    h("div", { class: "card-b stack" },
      ds.about ? h("div", { class: "muted", "data-raw": true }, ds.about) : null,
      x ? h("div", { class: "small muted" }, `Read from ${x.from.join(", ")}.`, x.missing && x.missing.length ? ` Not found: ${x.missing.slice(0, 4).join("; ")}.` : "") : null,
      h("div", { class: "ds-cols" }, cols), tableBox,
      ds.rows > ds.preview.length ? h("div", { class: "hint" }, `First ${ds.preview.length} of ${fmtN(ds.rows)} rows shown. The deck uses all of them.`) : null));
}

function filesCard(files) {
  const u = S.p.understanding || {};
  const about = Object.fromEntries((u.files || []).map((f) => [f.file, f]));
  return h("div", { class: "card" },
    h("div", { class: "card-h" }, h("h3", {}, "Documents and pictures"), h("span", { class: "badge" }, `${files.length} file(s)`),
      h("span", { class: "small muted", style: "margin-left:auto" }, "Figures written in them may be quoted exactly; the slide names the file.")),
    h("div", { class: "card-b files" }, files.map((n) => h("div", { class: "frow" },
      h("span", { class: "fi", html: n.kind === "picture" ? ICON.image : ICON.doc }),
      h("div", { class: "fm" }, h("b", { "data-raw": true }, n.name),
        h("span", { class: "small muted" }, [n.kind, n.pages ? `${n.pages} page(s)` : "", n.chars ? `${fmtN(n.chars)} characters` : "", n.images ? `${n.images} picture(s)` : ""].filter(Boolean).join(" · "),
          (about[n.id] || {}).about ? h("span", { "data-raw": !!u.by }, ` · ${about[n.id].about}`) : "", n.note ? ` · ${n.note}` : "")),
      n.read ? h("span", { class: "badge acc" }, "read by AI") : n.images && !n.chars ? h("span", { class: "badge" }, "read when AI reads") : null,
      (n.private || []).length ? h("span", { class: "badge warn", title: "Masked for the model; a slide that prints it fails the check" }, `${n.private.join(", ")} masked`) : null,
      h("button", { class: "btn ghost sm icon", title: "Remove", html: ICON.x, onclick: async () => {
        try { await api(`/api/projects/${S.pid}/files/${n.id}`, { method: "DELETE" }); await refresh(); } catch (e) { toast(e.message, true); }
      } })))));
}

function colName(c) { let s = ""; c += 1; while (c) { const r = (c - 1) % 26; s = String.fromCharCode(65 + r) + s; c = Math.floor((c - 1) / 26); } return s; }

function rawCard(ds) {
  const g = ds.grid || [];
  const w = Math.max(0, ...g.map((r) => r.length));
  const body = h("div", { class: "body", "data-raw": true }, h("table", { class: "grid" },
    h("thead", {}, h("tr", {}, h("th", {}), Array.from({ length: w }, (_, c) => h("th", {}, colName(c))))),
    h("tbody", {}, g.map((r, i) => h("tr", {}, h("th", {}, String(i + 1)), Array.from({ length: w }, (_, c) => {
      const v = r[c];
      return h("td", { class: typeof v === "number" ? "n" : "l" }, v === null || v === undefined ? "" : fmtN(v));
    }))))));
  const into = S.p.datasets.filter((d) => d.extracted && d.extracted.from.includes(ds.name)).map((d) => d.label);
  return h("details", { class: "raw" }, h("summary", {}, ic("table"), h("b", { "data-raw": true }, ds.sheet || ds.label), h("span", { class: "muted small", "data-raw": true }, ds.file || ""),
    into.length ? h("span", { class: "badge acc" }, `read into ${into.join(", ")}`) : null,
    (ds.private || []).length ? h("span", { class: "badge warn" }, `${ds.private.length} personal value(s) masked`) : null), body);
}

async function upload(files) {
  for (const f of files) {
    if (!DATA_EXT.test(f.name) && !NOTE_EXT.test(f.name)) { toast(`${f.name}: not a file the studio reads`, true); continue; }
    try {
      const res = await api(`/api/projects/${S.pid}/files?filename=${encodeURIComponent(f.name)}`, { raw: f });
      const rows = (res.added || []).filter((d) => d.role !== "raw").map((d) => `${d.rows} rows`).join(", ");
      const doc = (res.files || []).map((n) => n.pages ? `${n.pages} page(s)` : n.chars ? `${fmtN(n.chars)} characters` : "picture").join(", ");
      toast(`${f.name}: ${rows || doc || "read"}`);
    } catch (e) { toast(`${f.name}: ${e.message}`, true); }
  }
  if (S.p.understanding && files.length) toast("Added. Use Read again so AI reads the new files too.");
  await refresh();
}

async function reread() {
  try {
    const req = S.p.request || {};
    const r = await api(`/api/projects/${S.pid}/start`, { body: { prompt: req.prompt || "", format: req.format, pack: req.pack, lang: req.lang || null } });
    S.p = await api(`/api/projects/${S.pid}`); S.answers = null; S.editing = true;
    watch(r.job, "understand"); go("chat");
  } catch (e) { toast(e.message, true); }
}

/* ---------------------------------------------------------------- jobs */

/* The studio knows what this kind of document needs. It lists what is missing and one question each; the user adds
   it (and builds again) or accepts marked placeholders. Nothing is invented to fill a gap. */
async function needsAsk(pid, kind, n) {
  const gaps = (n.missing || []).filter((m) => !m.can_generate);
  const lines = gaps.slice(0, 8).map((m, i) => `${i + 1}. ${m.ask}`).join("\n");
  const ok = window.confirm(`${n.label}: ${gaps.length} thing(s) still needed\n\n${lines}\n\nOK = generate anyway, with marked placeholders (TBD) for these.\nCancel = go back and add them first.`);
  render();
  if (!ok) return;
  try {
    const r = await api(`/api/projects/${pid}/${kind}`, { body: { generate_anyway: true, answers: S.answers || {}, best_of: 2 } });
    watch(r.job, kind);
  } catch (e) { toast(e.message, true); }
}

function watch(jid, kind) {
  S.job = { id: jid, kind, project: S.pid, status: "running", stages: [], created: Date.now() / 1000 };
  S.jobFor = kind;
  clearInterval(S.poll);
  const pid = S.pid;
  const tick = async () => {
    let j;
    try { j = await api(`/api/jobs/${jid}`); } catch (e) { return; }
    S.job = j;
    const box = $("#prog");
    if (box && S.pid === pid) { const n = progress(); if (n !== box) box.replaceWith(n); }
    if (j.status === "running") return;
    clearInterval(S.poll);
    if (S.pid !== pid) { loadRecent(); return; }
    if (j.status === "error") { toast(j.error, true); render(); return; }
    if ((kind === "build" || kind === "design") && j.result && j.result.needs && !j.result.deck) { needsAsk(pid, kind, j.result.needs); return; }
    if (kind === "learn") {
      render();
      if (j.result && j.result.ref) openCompare(j.result.ref);
      return;
    }
    if (kind === "alts") {
      if (j.result && j.result.alts) { WB.alts = j.result.alts; WB.altsFor = `${S.deck && S.deck.id}:${S.slide}`; }
      render();
      return;
    }
    if (kind === "panel") {
      if (S.deck && j.result && j.result.panel) S.deck.panel = j.result.panel;
      render();
      if (j.result && j.result.panel) openReview();
      return;
    }
    S.p = await api(`/api/projects/${pid}`);
    if (kind === "understand") { S.answers = null; S.photos = null; S.editing = !!S.p.current; if (S.tab !== "chat") go("chat"); else render(); }
    else if (j.result && j.result.deck) { S.deck = null; S.editing = false; if (kind === "build" || S.tab === "deck") { if (S.tab !== "deck") go("deck"); else render(); } else render(); }
    else render();
    paintTop(); loadRecent();
  };
  S.poll = setInterval(tick, 700);
  tick();
  render();
  setTimeout(() => { const v = $("#view"); if (S.tab === "chat") v.scrollTop = v.scrollHeight; }, 60);
}

const ETA = { outline: [8, 90], design: [15, 180], render: [10, 40], revise: [20, 150], edit: [8, 30], alts: [10, 40], restyle: [8, 30] };

function progress() {
  const j = S.job || { stages: [] };
  const m = S.info.model.available;
  const titles = { understand: "Reading your request and files", build: "Building your deck", render: "Re-rendering", revise: "Making the change", panel: "The panel is reviewing",
                   learn: "Rebuilding the reference deck", alts: "Laying this slide out on every layout", restyle: "Rebuilding this slide" };
  const subs = { understand: m ? "One look at everything, then only the questions that change the deck." : "Reading the data with rules.",
                 build: m ? "AI writes, the studio binds every figure to your data, lays out, measures and repairs." : "Laying out the data, measuring and rendering.",
                 render: "Same slides, new composition or look.", revise: "AI rewrites; every figure is checked again.",
                 panel: m ? "AI sits as a hard panel: reads every slide and your files, scores, and asks what they would ask." : "Scoring with rules.",
                 learn: "No model: every slide is read, rebuilt by deck-engine and compared with the original.",
                 alts: "Same words and figures on each layout, each one checked and scored.", restyle: "Words and figures stay; only the arrangement changes. Checks run again." };
  return window.dsLive.card(j, { title: j.status === "error" ? "Stopped" : titles[j.kind] || "Working",
    sub: j.status === "error" ? "Something stopped it. The message below says what; fix it and try again." : subs[j.kind] || "" });
}

/* ---------------------------------------------------------------- deck */

function vDeck() {
  const running = S.job && S.job.status === "running" && S.job.project === S.pid && ["build", "render", "revise"].includes(S.job.kind);
  if (running) return h("div", { class: "page" }, progress());
  if (!S.p.current) return h("div", { class: "page" }, h("div", { class: "empty" }, h("h2", {}, "No deck yet"),
    h("p", {}, "Answer the questions in the conversation and build it."), h("button", { class: "btn primary", onclick: () => go("chat") }, "Go to the conversation")));
  const host = h("div", { class: "deck" }, h("div", { class: "empty", style: "grid-column:1/-1" }, "Loading"));
  const did = S.p.current;
  if (S.deck && S.deck.id === did) { paintDeck(host); return host; }
  api(`/api/decks/${did}`).then((d) => { S.deck = d; S.slide = Math.min(S.slide, d.slides.length - 1); paintDeck(host); }).catch((e) => toast(e.message, true));
  return host;
}

const sevOf = (s) => (s.issues.some((x) => x.severity === "fail") ? "f" : s.issues.some((x) => x.severity === "warn") ? "w" : "");

function setSlide(i, host) {
  if (i === S.slide) return;
  S.slide = i; S.edit = null;
  paintDeck(host || $(".deck"));
}

function paintDeck(host) {
  const d = S.deck;
  if (!host || !d) return;
  const n = ED.spec && ED.did === d.id ? ED.spec.slides.length : d.slides.length;   // the editor's copy may have slides not saved yet
  const cur = d.slides[S.slide] || d.slides[0];
  const film = edFilm(d, host);   // editor.js: thumbnails, drag to reorder, right-click for slide commands
  const vers = h("select", { title: "Version" }, [...S.p.decks].reverse().map((v) => h("option", { value: v.id },
    `v${v.rev || "?"} · ${v.label || ""}${v.fails ? ` · ${v.fails} fail` : ""}`)));
  vers.value = d.id;
  vers.onchange = () => { S.p.current = vers.value; S.deck = null; render(); };
  const center = h("div", { class: "stage-v" },
    h("div", { class: "stage-bar" },
      h("button", { class: "btn sm icon", title: "Previous (Page Up)", disabled: S.slide === 0, onclick: () => goSlide(S.slide - 1), html: ICON.left }),
      h("span", { class: "num small" }, `${S.slide + 1} / ${n}`),
      h("button", { class: "btn sm icon", title: "Next (Page Down)", disabled: S.slide >= n - 1, onclick: () => goSlide(S.slide + 1), html: ICON.right }),
      h("span", { class: "sp" }), vers),
    edStage(d),   // editor.js: the live slide (select, drag, resize, type, animate)
    h("div", {}, h("div", { class: "small muted", style: "margin:6px 0 2px" }, "The titles alone should tell the story"),
      h("div", { class: "ghostdeck" }, (ED.spec && ED.did === d.id ? ED.spec.slides.map((s, i) => d.slides[baseIndex(i)] || s) : d.slides).map((s, i) => h("div", { class: i === S.slide ? "on" : "", onclick: () => goSlide(i) },
        h("span", {}, String(i + 1)), h("b", { style: "font-weight:inherit", "data-raw": true }, (s.title || "").replace(/==|\*\*/g, "").replace(/\n/g, " ") || `(${s.layout})`))))));
  host.replaceChildren(ribbon(d), film, center, dock(d, cur));
  const on = film.querySelector("button.on");
  if (on) on.scrollIntoView({ block: "nearest", inline: "nearest" });
  if (S.edit && S.edit.slide === S.slide && S.edit.focus) {
    const el = document.querySelector(`[data-path="${CSS.escape(S.edit.focus)}"]`);
    if (el) { el.focus(); el.scrollIntoView({ block: "center" }); el.classList.add("flash"); }
    S.edit.focus = null;
  }
}

const untracedOnly = (d) => (d.untraced || []).filter((u) => !u.rule || u.rule === "untraced");

const RULES = {
  untraced: ["Number not in your data", "Every figure must trace to a cell, total, share or change in your rows. Edit it to a figure the data shows, or remove it."],
  unit: ["Number without its unit", "This figure comes from a column counted in thousands, 万 or millions. Add the unit (371万, 310k) or name it in the sentence."],
  overflow: ["Text does not fit", "Shorten the text in this box."],
  offslide: ["Off the slide", "Something sits outside the slide. Shorten it, or shuffle."],
  out_of_bounds: ["Off the slide", "Something sits outside the slide. Shorten it, or shuffle."],
  title: ["Title too long", "Keep a title to two lines: about 14 words."],
  action_title: ["Title reads like a label", "State the finding: a claim with a number or a verb."],
  evidence: ["Title cites a number the slide does not show", "Show it in a chart, table or tile, or change the title."],
  source: ["No source line", "Slides with numbers need a source. Set it in the brief, or edit this slide."],
  min_font: ["Text too small", "Cut words so the text fits at a readable size."],
  min_prose: ["Small running text", "Shorter text reads at a larger size."],
  shrunk: ["Text shrunk to fit", "Shorten it so it reads at full size."],
  contrast: ["Low contrast", "Try another style, or shuffle."],
  thin: ["Thin page", "Room for more evidence: a table, tiles or a takeaway."],
  sparse: ["Mostly empty card", "A table or text fills little of its card."],
  coverage: ["Page under-filled", "Content covers less of the page than this density aims for."],
  empty_area: ["Empty area", "Shuffle for a tighter composition."],
  rhythm: ["Same layout in a row", "Shuffle, or pick another layout in the storyline."],
  placeholder: ["Placeholder text", "Replace TODO, TBD or lorem ipsum."],
  banned_word: ["Marketing word", "Say what was done and what it changed."],
  repeat_claim: ["Repeated claim", "Two slides say the same thing."],
  answer_first: ["Answer not first", "The first content slide should state the answer."],
  ending: ["No ask at the end", "End on a decision or next steps."],
  font_fallback: ["Font missing", "A pack font is not installed here; a fallback was used."],
  misquote: ["Quote not in your files", "Words in quotation marks must be a passage's own words. Copy them from the file, or remove the quote."],
  cite_missing: ["Evidence not cited", "The slide uses a passage of your files it does not list. Fix the problems to add it, or edit the slide."],
  cite: ["Unknown citation", "A citation must be a passage of your files (E1, E2, ...)."],
};

function evidenceSec(d, cur) {
  const ev = d.evidence;
  if (!ev || (!ev.slides.length && !(ev.research || []).length)) return null;
  const mine = ev.slides.find((s) => cur && s.i === cur.i) || { cites: [], grounded: null };
  const pct = (x) => (x === null || x === undefined ? "-" : `${Math.round(x * 100)}%`);
  const passage = (id) => {
    const p = (ev.passages || {})[id];
    if (!p) return null;
    const where = [p.file, p.page ? `p.${p.page}` : "", p.head || ""].filter(Boolean).join(" · ");
    const long = p.text.length > 260;
    const focus = (mine.focus || {})[id];   // the stretch of the passage this slide rests on
    const body = h("div", { class: "evi-t", "data-raw": true }, long ? (focus || p.text.slice(0, 260) + "...") : p.text);
    const more = long ? h("button", { class: "btn xs ghost", onclick: (e) => { body.textContent = p.text; e.target.remove(); } }, "Show all") : null;
    return h("li", {}, h("div", { class: "evi-h" }, h("code", {}, id), h("span", { class: "muted", "data-raw": true }, where)), body, more);
  };
  const steps = (ev.research || []).map((r) => {
    if (r.tool === "search_files") return h("li", {}, h("b", {}, "Searched "), h("span", { "data-raw": true }, (r.queries || []).map((q) => `"${q}"`).join(", ")), h("span", { class: "muted" }, ` → ${(r.found || []).slice(0, 8).join(", ") || "nothing"}`));
    if (r.tool === "read_passages") return h("li", {}, h("b", {}, "Read "), (r.ids || []).join(", ") || "nothing");
    if (r.tool === "list_quotes") return h("li", {}, h("b", {}, "Listed quotations "), h("span", { class: "muted" }, `→ ${(r.found || []).slice(0, 8).join(", ") || "none"}`));
    if (r.tool === "query_table") return h("li", {}, h("b", {}, "Queried "), h("code", {}, r.dataset), h("span", { class: "muted" }, ` ${Object.keys(r.steps || {}).join(", ") || "all rows"} → ${fmtN(r.rows)} of ${fmtN(r.of)} rows`));
    return null;
  });
  return h("div", { class: "sec" },
    h("h3", {}, "Evidence", h("span", { class: "badge", style: "margin-left:auto", title: "Share of this slide's sentences that its cited passages, your data or the brief support" }, `grounded ${pct(mine.grounded)}`)),
    mine.cites.length ? h("ul", { class: "evi" }, mine.cites.map(passage))
      : h("div", { class: "small muted" }, (ev.passages_total ? "This slide cites no passage of your files." : "No documents uploaded: figures come from your tables.")),
    h("div", { class: "small muted", style: "margin-top:8px" }, `Deck: grounded ${pct(ev.grounded)} · ${Object.keys(ev.passages || {}).length} of ${fmtN(ev.passages_total || 0)} passages cited`),
    steps.length ? h("details", { class: "evi-trace" }, h("summary", {}, `How AI got this (${steps.length} step${steps.length > 1 ? "s" : ""})`), h("ol", {}, steps)) : null);
}
const TEXTFIX = new Set(["untraced", "unit", "overflow", "title", "action_title", "evidence", "min_font", "shrunk", "placeholder", "banned_word", "source", "repeat_claim"]);
const SHUFFLE = new Set(["rhythm", "empty_area", "contrast", "coverage", "offslide", "out_of_bounds", "sparse"]);

function issueItem(x, slideIdx) {
  const [head, help] = RULES[x.rule] || [x.rule, ""];
  const path = (String(x.msg).match(/\(at ([^)]+)\)\s*$/) || [])[1] || null;
  const m = S.info.model.available;
  const fixes = [];
  if (TEXTFIX.has(x.rule)) fixes.push(h("button", { class: "btn xs", onclick: () => openEditor(path || (/title/.test(x.rule) || x.rule === "evidence" ? "title" : x.rule === "source" ? "source" : null)) }, ic("pen"), "Edit text"));
  if (SHUFFLE.has(x.rule)) fixes.push(h("button", { class: "btn xs", onclick: () => rerender({ seed: Math.floor(Math.random() * 9000) + 100, best_of: 2 }) }, ic("shuffle"), "Shuffle"));
  if (m && x.severity === "fail") fixes.push(h("button", { class: "btn xs", onclick: () => revise(`Fix this problem the checker found on this slide (${x.rule}): ${x.msg}. Change nothing else.`, slideIdx) }, ic("wand"), "Ask AI"));
  return h("li", { class: x.severity },
    h("div", { class: "iss-h" }, h("b", {}, head), h("span", { class: "sev" }, x.severity)),
    h("div", { class: "iss-m" }, x.msg),
    help ? h("div", { class: "iss-help" }, help) : null,
    fixes.length ? h("div", { class: "iss-fix" }, fixes) : null);
}

function nextProblem(d) {
  const n = d.slides.length;
  for (let k = 1; k <= n; k++) { const i = (S.slide + k) % n; if (d.slides[i].issues.some((x) => x.severity === "fail")) return i; }
  for (let k = 1; k <= n; k++) { const i = (S.slide + k) % n; if (d.slides[i].issues.length) return i; }
  return -1;
}

function inspector(d, cur) {
  const fails = d.fails || 0, warns = d.warns || 0;
  const ship = fails === 0;
  const issues = (cur && cur.issues) || [];
  const m = S.info.model.available;
  const ta = h("textarea", { class: "field", placeholder: "e.g. Make the chart a table with totals. Shorter title. Split this into two slides." });
  const scope = h("div", { class: "seg" }, [["slide", "This slide"], ["deck", "Whole deck"]].map(([v, t]) => h("button", { class: S.scope === v ? "on" : "", onclick: (e) => {
    S.scope = v; scope.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === e.target));
  } }, t)));
  const tokens = (d.usage || []).reduce((a, u) => ({ i: a.i + (u.input_tokens || 0) + (u.cache_write_tokens || 0), o: a.o + (u.output_tokens || 0), c: a.c + (u.cache_read_tokens || 0) }), { i: 0, o: 0, c: 0 });
  const fmt = ((S.p.understanding || {}).deck || {}).format || (S.p.request || {}).format || "review";
  const looks = h("div", { class: "lookgrid" }, S.info.packs.map((p) => h("button", { class: p.name === d.style.pack ? "on" : "", title: p.label, onclick: () => rerender({ pack: p.name }) },
    lazyImg(`/api/format-preview/${fmt}/${p.name}/0.png`), h("span", {}, p.name))));
  const dens = h("div", { class: "seg", style: "display:flex" }, (S.info.densities || []).map((x) => h("button", { style: "flex:1", class: x === d.style.density ? "on" : "", onclick: () => rerender({ density: x }) }, x)));
  return h("aside", { class: "insp" },
    h("div", { class: "sec" },
      h("div", { class: "score" }, h("b", {}, String(d.score ?? "-")), h("span", { class: "muted small" }, "governance score"),
        h("span", { style: "margin-left:auto", class: "badge " + (ship ? "good" : "bad") }, ship ? "Ready to ship" : `${fails} to fix`)),
      h("div", { class: "kv" }, h("div", {}, h("b", {}, String(fails)), h("span", {}, "fails")), h("div", {}, h("b", {}, String(warns)), h("span", {}, "warns")),
        h("div", {}, h("b", {}, String(untracedOnly(d).length)), h("span", {}, "untraced"))),
      !ship ? h("button", { class: "btn", style: "width:100%;margin-top:12px", disabled: !m, title: m ? "" : "Needs a model key", onclick: () => revise("", null) }, ic("wand"), "Fix the problems") : null),
    panelSec(d, fmt),
    h("div", { class: "sec" }, h("h3", {}, "Ask for a change"),
      h("div", { class: "change" }, ta, h("div", { style: "display:flex;gap:8px;align-items:center" }, scope, h("span", { style: "flex:1" }),
        h("button", { class: "btn accent sm", disabled: !m, title: m ? "" : "Needs a model key", onclick: () => { if (ta.value.trim()) revise(ta.value, S.scope === "slide" ? S.slide : null); } }, "Apply"))),
      !m ? h("div", { class: "hint" }, "Changes in words need a model key: ASCEND_API_KEY or OPENVAULT_KEY.") : null),
    h("div", { class: "sec" }, h("h3", {}, `Slide ${S.slide + 1}`, cur ? h("span", { class: "badge" }, cur.layout || "") : null, cur && cur.score !== undefined ? h("span", { class: "badge", style: "margin-left:auto" }, `score ${cur.score}`) : null),
      issues.length ? h("ul", { class: "issues" }, issues.slice().sort((a, b) => (a.severity === "fail" ? -1 : 0) - (b.severity === "fail" ? -1 : 0)).map((x) => issueItem(x, S.slide)))
        : h("div", { class: "small muted" }, "No issues on this slide.")),
    evidenceSec(d, cur),
    h("div", { class: "sec" }, h("h3", {}, "Look", h("button", { class: "btn ghost sm", style: "margin-left:auto", title: "Same content and look, a new composition", onclick: () => rerender({ seed: Math.floor(Math.random() * 9000) + 100, best_of: 0 }) }, ic("shuffle"), "Shuffle")),
      looks, h("div", { style: "margin-top:10px" }, dens),
      h("div", { class: "seg", style: "display:flex;margin-top:8px;flex-wrap:wrap" }, ["Microsoft YaHei", "Noto Sans SC", "SimSun", "Arial"].map((f) =>
        h("button", { style: "flex:1", onclick: () => rerender({ font_ea: f }) }, f === "Microsoft YaHei" ? "YaHei" : f === "Noto Sans SC" ? "Noto" : f === "SimSun" ? "SimSun" : "Arial"))),
      h("div", { class: "hint" }, "Changing the look, font or density re-renders the same slides; nothing is rewritten."),
      h("div", { class: "row", style: "margin-top:10px;gap:8px;align-items:center;flex-wrap:wrap" },
        h("span", { class: "small" }, "N decks"),
        h("input", { class: "field", id: "manyN", type: "number", min: 1, max: 8, value: String(S.info.many_n || 3), style: "width:64px" }),
        (() => { const s = h("select", { class: "field", id: "manyMode" },
          h("option", { value: "reseed" }, "Same style, new seed"),
          h("option", { value: "styles" }, "One pack per deck")); s.value = S.info.many_mode || "reseed"; return s; })(),
        h("button", { class: "btn sm", onclick: () => makeMany() }, "Make N decks")),
      h("div", { class: "hint" }, "Same-style reseed keeps the pack and varies the seed. Different styles change the pack. No model.")),
    h("div", { class: "sec" }, h("h3", {}, "Download", !ship ? h("span", { class: "badge warn" }, "draft") : null),
      h("div", { class: "dl" }, dl(d, "deck.pptx", "PowerPoint"), dl(d, "deck.pdf", "PDF"), dl(d, "contact.png", "Contact sheet"), dl(d, "spec.json", "Spec JSON")),
      h("div", { class: "hint" }, "PowerPoint text, charts and tables are native and editable.", d.fallbacks && d.fallbacks.length ? ` Pictures: ${d.fallbacks.map((f) => `slide ${f.slide} ${f.why}`).join("; ")}.` : "")),
    (d.data || []).length ? h("div", { class: "sec" }, h("h3", {}, "Data used"),
      h("div", { class: "prov" }, d.data.map((p) => h("div", {}, h("code", {}, p.name), h("span", { class: "muted" }, `${p.origin} · ${fmtN(p.rows_read)} rows to ${fmtN(p.rows_out)}`),
        p.missing ? h("div", { class: "muted", title: p.missing.join("\n") }, "Empty cells are left out of the charts") : null)))) : null,
    (d.untraced || []).length ? h("div", { class: "sec" }, h("h3", {}, "Figures to check"),
      h("ul", { class: "issues" }, d.untraced.map((u) => h("li", { class: "fail" }, h("div", { class: "iss-h" }, h("b", {}, `Slide ${u.slide + 1}: ${u.figure}`)),
        h("div", { class: "iss-m" }, u.rule === "unit" ? `no unit: write ${u.write} (in ${u.path})` : `not in the data (in ${u.path})`),
        h("div", { class: "iss-fix" }, h("button", { class: "btn xs", onclick: () => { S.slide = u.slide; openEditor(u.path); } }, ic("pen"), "Edit")))))) : null,
    h("div", { class: "sec small muted" },
      d.model ? `${d.model} · ${fmtN(tokens.i)} in, ${fmtN(tokens.o)} out, ${fmtN(tokens.c)} cached` + (d.rounds ? ` · ${d.rounds} repair round(s)` : "") : "Laid out with no model.",
      (d.notes || []).map((x) => h("div", { class: "note-line" }, x))));
}

/* ---------------------------------------------------------------- edit in place */

async function openEditor(focus) {
  if (!S.deck) return;
  const slide = S.slide;
  try {
    const r = await api(`/api/decks/${S.deck.id}/text/${slide}`);
    S.edit = { slide, did: S.deck.id, fields: r.fields, values: Object.fromEntries(r.fields.map((f) => [f.path, f.value])), focus: focus || (r.fields[0] && r.fields[0].path) };
    paintDeck($(".deck"));
  } catch (e) { toast(e.message, true); }
}

const KEYNAME = { title: "Title", subtitle: "Subtitle", kicker: "Section label", message: "Key message", source: "Source", text: "Text", takeaway: "Takeaway",
                  note: "Note", caption: "Caption", owner: "Owner", date: "Date", label: "Label" };

function editorSec(d) {
  const E = S.edit;
  const changed = () => E.fields.filter((f) => (E.values[f.path] || "").trim() !== (f.value || "").trim());
  const save = async () => {
    const edits = changed().map((f) => ({ path: f.path, value: E.values[f.path] }));
    if (!edits.length) { toast("Nothing changed yet"); return; }
    try { const r = await api(`/api/decks/${d.id}/edit`, { body: { slide: E.slide, edits } }); watch(r.job, "edit"); }
    catch (e) { toast(e.message, true); }
  };
  const groups = [];
  let last = null;
  for (const f of E.fields) {
    if (f.where !== last) { groups.push(h("div", { class: "ed-where" }, f.where)); last = f.where; }
    const id = `ed-${f.path.replace(/[^\w]/g, "_")}`;
    const long = (f.value || "").length > 48 || ["message", "text", "takeaway"].includes(f.key);
    const el = h(long ? "textarea" : "input", { class: "field", id, "data-path": f.path, rows: long ? 2 : null,
      oninput: (e) => { E.values[f.path] = e.target.value; if (long) { e.target.style.height = "auto"; e.target.style.height = e.target.scrollHeight + "px"; } },
      onkeydown: (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); save(); } if (e.key === "Escape") { S.edit = null; paintDeck($(".deck")); } } });
    el.value = E.values[f.path] || "";
    if (long) setTimeout(() => { el.style.height = "auto"; el.style.height = el.scrollHeight + "px"; });
    groups.push(h("div", { class: "ed-f" }, h("label", { for: id, class: "small" }, KEYNAME[f.key] || f.key), el));
  }
  return h("div", { class: "sec editor" },
    h("h3", {}, `Edit slide ${E.slide + 1}`, h("span", { class: "muted small", style: "margin-left:auto;font-weight:400" }, kbd(MOD), "+", kbd("Enter"), " saves")),
    h("div", { class: "hint", style: "margin:0 0 10px" }, "No model call. Text you leave alone keeps following the data. Figures you type are checked against your rows; ==x== marks the accent, **x** bold."),
    h("div", { class: "ed-list" }, groups),
    h("div", { class: "row-l", style: "margin-top:12px" }, h("button", { class: "btn primary sm", onclick: save }, "Save as new version"),
      h("button", { class: "btn ghost sm", onclick: () => { S.edit = null; paintDeck($(".deck")); } }, "Cancel")));
}

const VERDICT = { pass: ["good", "Pass"], "pass with conditions": ["warn", "Pass with conditions"], "not yet": ["bad", "Not yet"] };

/** The panel review in the inspector: a hard read of the deck as the audience would give it. */
function panelSec(d, fmt) {
  const r = d.panel;
  const running = S.job && S.job.status === "running" && S.job.kind === "panel" && S.job.project === S.pid;
  const who = fmt === "defense" ? "Probation defence panel" : "Panel review";
  const run = () => api(`/api/decks/${d.id}/panel`, { body: {} }).then((x) => watch(x.job, "panel")).catch((e) => toast(e.message, true));
  if (running) return h("div", { class: "sec" }, h("h3", {}, ic("panel"), who), progress());
  if (!r) return h("div", { class: "sec" }, h("h3", {}, ic("panel"), who),
    h("div", { class: "small muted", style: "margin-bottom:10px" }, fmt === "defense"
      ? "Sit the defence before the real one: a hard panel scores your results, effectiveness and the time you spent, asks what they would ask, and answers from your files."
      : "A hard read before the real audience: a score out of 100, the questions they would ask, and the fixes."),
    h("button", { class: "btn", style: "width:100%", onclick: run }, ic("panel"), "Run the panel"));
  const [cls, label] = VERDICT[r.verdict] || VERDICT["not yet"];
  return h("div", { class: "sec" }, h("h3", {}, ic("panel"), who, h("button", { class: "btn ghost sm", style: "margin-left:auto", title: "Review again", onclick: run }, "Again")),
    h("div", { class: "score" }, h("b", {}, String(r.score)), h("span", { class: "muted small" }, "/ 100"),
      h("span", { style: "margin-left:auto", class: "badge " + cls }, label)),
    h("div", { class: "crit" }, (r.criteria || []).map((c) => h("div", { title: c.why, "data-raw": r.by !== "rules" },
      h("span", { "data-ui": true }, c.name), h("i", {}, h("u", { style: `width:${c.score * 20}%`, class: c.score <= 2 ? "lo" : c.score >= 4 ? "hi" : "" })), h("b", {}, `${c.score}/5`)))),
    h("button", { class: "btn", style: "width:100%;margin-top:12px", onclick: openReview }, `${(r.questions || []).length} questions, ${(r.fixes || []).length} fixes`, ic("right")),
    h("div", { class: "hint" }, r.by === "model" ? `By ${r.model || "AI"}.` : "By rules (no model key): a rough read."));
}

function openReview() {
  const d = S.deck;
  const r = d && d.panel;
  if (!r) return;
  const close = () => { scrim.remove(); dr.remove(); document.removeEventListener("keydown", esc); };
  const esc = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", esc);
  const scrim = h("div", { class: "scrim", onclick: close });
  const picks = new Set((r.fixes || []).map((_, i) => i));
  const [cls, label] = VERDICT[r.verdict] || VERDICT["not yet"];
  const m = S.info.model.available;
  const apply = h("button", { class: "btn accent", disabled: !m, title: m ? "" : "Needs a model key", onclick: async () => {
    try { const x = await api(`/api/decks/${d.id}/panel/fix`, { body: { picks: [...picks], best_of: 0 } }); close(); watch(x.job, "revise"); }
    catch (e) { toast(e.message, true); }
  } }, ic("wand"), "Apply the picked fixes");
  const dr = h("aside", { class: "drawer", role: "dialog" },
    h("div", { class: "dr-h" }, h("h2", {}, "Panel review"), h("span", { class: "badge " + cls }, label), h("span", { class: "dr-score" }, `${r.score}/100`),
      h("button", { class: "btn ghost sm icon", style: "margin-left:auto", html: ICON.x, onclick: close })),
    h("div", { class: "dr-b" },
      r.summary ? h("p", { class: "dr-sum", "data-raw": r.by !== "rules" }, r.summary) : null,
      h("div", { class: "crit wide" }, (r.criteria || []).map((c) => h("div", {},
        h("span", {}, c.name), h("i", {}, h("u", { style: `width:${c.score * 20}%`, class: c.score <= 2 ? "lo" : c.score >= 4 ? "hi" : "" })), h("b", {}, `${c.score}/5`),
        c.why ? h("p", { "data-raw": r.by !== "rules" }, c.why) : null))),
      (r.questions || []).length ? [h("h3", {}, "What they will ask"),
        h("div", { class: "qa" }, r.questions.map((q, i) => h("details", { open: i < 2 },
          h("summary", {}, h("span", { class: "n" }, String(i + 1)), h("span", { "data-raw": r.by !== "rules" }, q.question), q.who ? h("i", { "data-raw": r.by !== "rules" }, q.who) : null),
          q.why ? h("div", { class: "small muted" }, "Why they ask: ", h("span", { "data-raw": r.by !== "rules" }, q.why)) : null,
          q.answer ? h("div", { class: "ans" }, h("b", {}, "Answer from your files: "), h("span", { "data-raw": r.by !== "rules" }, q.answer)) : null)))] : null,
      (r.fixes || []).length ? [h("h3", {}, "Fixes"),
        h("div", { class: "fixes" }, r.fixes.map((f, i) => {
          const cb = h("input", { type: "checkbox", checked: true, onchange: () => { cb.checked ? picks.add(i) : picks.delete(i); apply.disabled = !m || !picks.size; } });
          return h("label", {}, cb, h("div", {}, h("b", {}, f.slide ? `Slide ${f.slide}` : "Whole deck"), f.problem ? h("span", { class: "muted", "data-raw": r.by !== "rules" }, ` ${f.problem}`) : null, h("div", { "data-raw": r.by !== "rules" }, f.fix)));
        })),
        h("div", { class: "dr-f" }, h("span", { class: "small muted" }, m ? "AI rewrites the deck with these fixes; every figure is checked again." : "Applying fixes needs a model key."), apply)] : null));
  document.body.append(scrim, dr);
}

/* ---------------------------------------------------------------- rebuild and compare a reference deck */

async function learnRef(r) {
  if (r.learned) { openCompare(r.id); return; }
  try { const x = await api(`/api/projects/${S.pid}/refs/${r.id}/learn`, { method: "POST" }); watch(x.job, "learn"); }
  catch (e) { toast(e.message, true); }
}

function scoreBar(label, v) {
  const tone = v >= 75 ? "hi" : v < 55 ? "lo" : "";
  return h("div", {}, h("span", {}, label), h("i", {}, h("u", { style: `width:${v || 0}%`, class: tone })), h("b", {}, v === undefined || v === null ? "-" : String(Math.round(v))));
}

async function openCompare(rid) {
  let rep;
  try { rep = await api(`/api/projects/${S.pid}/refs/${rid}/learn`); } catch (e) { toast(e.message, true); return; }
  const close = () => { scrim.remove(); dr.remove(); document.removeEventListener("keydown", esc); };
  const esc = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", esc);
  const scrim = h("div", { class: "scrim", onclick: close });
  const base = `/api/projects/${S.pid}/refs/${rid}/learn`;
  const name = h("input", { class: "field", placeholder: "skill name, e.g. dtrb-review", "aria-label": "Skill name",
    value: rep.source.replace(/\.pptx$/i, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40) || "my-deck" });
  const saveSkill = async () => {
    try { const x = await api(`${base}/skill`, { body: { name: name.value } }); toast(`Saved as the skill "${x.name}". Download it under Settings to share it.`); }
    catch (e) { toast(e.message, true); }
  };
  const by = rep.by || {};
  const dr = h("aside", { class: "drawer wide", role: "dialog", "aria-label": "Original against rebuilt" },
    h("div", { class: "dr-h" }, h("h2", {}, "Original against rebuilt"), h("span", { class: "dr-score" }, `${rep.overall ?? "-"}/100`),
      h("button", { class: "btn ghost sm icon", style: "margin-left:auto", html: ICON.x, "aria-label": "Close", onclick: close })),
    h("div", { class: "dr-b" },
      h("p", { class: "dr-sum" }, `${rep.source}: ${rep.slides} slides rebuilt by deck-engine with no model, in ${rep.style.pack}`
        + (rep.style.accent ? ` with the accent ${rep.style.accent}` : "") + `. Governance: ${rep.governance.fails} fail(s).`),
      h("div", { class: "crit wide" }, scoreBar("Layout", by.layout), scoreBar("Structure", by.structure), scoreBar("Words", by.words), scoreBar("Colour", by.colour)),
      h("div", { class: "small muted" }, "Layout: where the ink is. Structure: tables, charts, pictures and text kept. Words: the original's words on the rebuilt slide. Colour: the two pictures' colours. Your pictures are carried over; logos are not; drawings come over as a picture of the original."),
      h("div", { class: "cmp" }, rep.rows.map((r) => h("section", {},
        h("div", { class: "cmp-h" }, h("b", { "data-raw": !!r.title }, `${r.n}. `, r.title || "(no title)"), h("span", { class: "badge" }, r.archetype),
          r.governance.fails ? h("span", { class: "badge bad" }, `${r.governance.fails} fail`) : null,
          h("span", { class: "cmp-s" }, r.scores ? String(Math.round(r.scores.overall)) : "-")),
        h("div", { class: "cmp-p" }, lazyImg(`${base}/original/${r.n}.png`, `original slide ${r.n}`),
          lazyImg(`${base}/rebuilt/${(r.rebuilt || [r.n])[0]}.png`, `rebuilt slide ${r.n}`)),
        (r.notes || []).length ? h("ul", { class: "small muted" }, r.notes.map((x) => h("li", {}, x))) : null))),
      h("div", { class: "dr-f cmp-f" },
        h("span", { class: "small muted" }, "Save it as a skill to reuse or share the structure: slide types, boxes, density, palette, fonts. A skill carries no words, numbers or pictures."),
        h("a", { class: "btn sm", href: `${base}/report.html`, target: "_blank", rel: "noopener" }, ic("file"), "Full report"),
        h("span", { style: "flex:1" }), name, h("button", { class: "btn accent sm", onclick: saveSkill }, "Save as skill"))));
  document.body.append(scrim, dr);
}

function dl(d, name, label) {
  const has = d.files.includes(name);
  return h("a", { class: "btn sm" + (has ? "" : " hide"), href: `/api/decks/${d.id}/file/${name}`, download: "" }, ic("file"), label);
}

async function rerender(change) {
  try { const r = await api(`/api/decks/${S.deck.id}/render`, { body: change }); watch(r.job, "render"); }
  catch (e) { toast(e.message, true); }
}

async function makeMany() {
  const n = Math.max(1, Math.min(8, parseInt((document.getElementById("manyN") || {}).value || "3", 10) || 3));
  const mode = ((document.getElementById("manyMode") || {}).value || "reseed");
  try {
    await api("/api/settings", { method: "PUT", body: { many_n: n, many_mode: mode } });
    S.info.many_n = n; S.info.many_mode = mode;
    const r = await api(`/api/decks/${S.deck.id}/many`, { body: { n, mode } });
    watch(r.job, "many");
  } catch (e) { toast(e.message, true); }
}

async function revise(instruction, slide) {
  try { const r = await api(`/api/decks/${S.deck.id}/revise`, { body: { instruction, slide } }); watch(r.job, "revise"); }
  catch (e) { toast(e.message, true); }
}

/* ---------------------------------------------------------------- models */

function openSettings() {
  const m = S.info.model;
  const close = () => { scrim.remove(); pop.remove(); document.removeEventListener("keydown", esc); };
  const esc = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", esc);
  const scrim = h("div", { class: "scrim", onclick: close });
  const save = async (role, patch) => {
    try { S.info.model = await api("/api/settings", { method: "PUT", body: { [role]: { ...S.info.model.roles[role], ...patch } } }); paintModel(); paint(); }
    catch (e) { toast(e.message, true); }
  };
  const roleBox = (role, name, about) => {
    const r = S.info.model.roles[role];
    const sel = h("select", { class: "field" }, m.models.map((x) => h("option", { value: x.id }, x.label)));
    sel.value = r.model;
    sel.onchange = () => save(role, { model: sel.value });
    const note = (m.models.find((x) => x.id === r.model) || {}).note || "";
    return h("div", { class: "role" }, h("label", { class: "lab" }, name, h("span", {}, about)),
      h("div", { style: "display:flex;gap:10px;align-items:center" }, h("div", { style: "width:150px;flex:none" }, sel), h("span", { class: "small muted" }, note)),
      h("div", { class: "seg" }, m.efforts.map((e) => h("button", { class: r.effort === e.id ? "on" : "", onclick: () => save(role, { effort: e.id }) }, e.label))));
  };
  const pop = h("div", { class: "pop wide", role: "dialog", "aria-label": "Models and providers" });
  let lib = null;
  const putSettings = async (body) => {
    try { const r = await api("/api/settings", { method: "PUT", body }); lib = r; paint(); } catch (e) { toast(e.message, true); }
  };
  const forget = async () => {
    if (!confirm("Forget the house style learned on this computer? Reference readings and change requests are deleted; decks are kept.")) return;
    try { lib = await api("/api/library", { method: "DELETE" }); paint(); toast("Forgotten."); } catch (e) { toast(e.message, true); }
  };
  const keyBox = () => {
    const c = S.info.model.credential || {};
    if (S.info.model.available) return h("div", { class: "note", style: "display:block" }, h("b", {}, `${S.info.model.provider_label} key found `),
      c.from === "file" ? ["in ", h("code", {}, c.file)] : c.from === "windows" ? "in your saved Windows environment variables" : "in the environment",
      ". It is never stored, shown or sent anywhere but the provider.");
    return h("div", { class: "note warn", style: "display:block" }, h("b", {}, "No provider. "), "Without it the studio reads with rules and lays out with no storyline. ",
      "Make a text file ", h("code", {}, c.file || "~/.deck-studio/.env"), " with one line ", h("code", {}, "ASCEND_API_KEY=your-key"), " (key from models.ascend.huawei.com; OpenVault: ", h("code", {}, "OPENVAULT_KEY"), ")",
      " (or save it as a Windows user environment variable), then restart the studio. Never paste the key into a chat.");
  };
  // providers and models (connections.py): like GDE Claw's provider screen, no env file to edit
  let prov = null, pk = null, draft = null, testRes = null, found = null, keyIn = "", busy = false, curlTxt = "", curlRes = null;
  const TYPES = { chat: "Chat", image: "Image", video: "Video", speech: "TTS", asr: "ASR", embedding: "Embed" };
  const addCurl = async () => {
    try {
      const r = await api("/api/providers/curl", { body: { text: curlTxt, save_key: true } });
      prov = r.state; curlTxt = ""; curlRes = r;
      const hit = prov.providers.find((p) => p.label === r.providers[0]);
      if (hit) pk = hit.kind;
      draft = structuredClone(prov.providers.find((p) => p.kind === pk)); testRes = null;
      toast(r.added.length ? `Added ${r.added.length} model(s) to ${r.providers.join(", ")}.` : "Those models were already in the list.");
      await refreshInfo();
    } catch (e) { toast(e.message, true); }
    paint();
  };
  const loadProv = () => api("/api/providers").then((r) => { prov = r; pk = pk || r.active || r.using in Object.fromEntries(r.providers.map((p) => [p.kind, 1])) && r.using || "ascend"; draft = structuredClone(r.providers.find((p) => p.kind === pk)); paint(); }).catch((e) => toast(e.message, true));
  const pick = (k) => { pk = k; draft = structuredClone(prov.providers.find((p) => p.kind === k)); testRes = null; found = null; keyIn = ""; conn = null; newKeys = {}; paint(); };
  const refreshInfo = async () => { try { S.info = await api("/api/info"); paintModel(); } catch (e) {} };
  const body = () => ({ kind: draft.kind, base: draft.base, proxy: draft.proxy, models: draft.models.filter((m) => m.id.trim()),
                        model: draft.model, vision: draft.vision || "", fallback: draft.fallback || [] });
  const saveProv = async (makeActive) => {
    busy = true; paint();
    try {
      prov = await api("/api/providers", { method: "PUT", body: { active: makeActive ? draft.kind : prov.active, providers: [body()] } });
      draft = structuredClone(prov.providers.find((p) => p.kind === pk));
      toast(makeActive ? `Deck Studio now uses ${draft.label} · ${draft.model}.` : "Saved.");
      await refreshInfo();
    } catch (e) { toast(e.message, true); }
    busy = false; paint();
  };
  const saveKey = async (remove) => {
    try {
      prov = await api(`/api/providers/${pk}/key`, { method: "PUT", body: { key: remove ? "" : keyIn } });
      keyIn = ""; toast(remove ? "Key removed from this computer." : "Key saved on this computer."); await refreshInfo();
    } catch (e) { toast(e.message, true); }
    paint();
  };
  const testIt = async () => {
    testRes = { wait: true }; paint();
    try { testRes = await api("/api/providers/test", { body: { provider: body(), model: draft.model } }); }
    catch (e) { testRes = { ok: false, error: e.message }; }
    paint();
  };
  const fetchList = async () => {
    found = { wait: true }; paint();
    try { found = (await api("/api/providers/models", { body: body() })).models; } catch (e) { found = []; toast(e.message, true); }
    paint();
  };
  // key and address in, the rest is found (autoconnect.py): models, what each is for, which key opens it
  let newKeys = {}, conn = null;
  const SLOTS = [["free", "Free key"], ["def", "Default key"], ["max", "Max key"]];
  const connect = async () => {
    conn = { wait: true }; paint();
    try {
      conn = await api(`/api/providers/${pk}/connect`, { body: { base: draft.base, keys: newKeys, proxy: !!draft.proxy } });
      prov = conn.state; if (conn.ok) newKeys = {}; draft = structuredClone(prov.providers.find((p) => p.kind === pk));
      if (conn.ok) toast(`Connected. ${draft.label} writes with ${conn.model}.`);
      await refreshInfo();
    } catch (e) { conn = { ok: false, error: e.message, keys: [], models: [] }; }
    paint();
  };
  const connBox = (cur) => {
    const slots = cur.slots ? SLOTS : [["", "API key"]], has = (s) => cur.slots ? cur.slots[s] : cur.key_set, any = slots.some(([s]) => has(s) || (newKeys[s] || "").trim());
    const job = (id) => [conn.model === id && "writes", conn.routes.strong === id && conn.model !== id && "hard repairs", conn.vision === id && "reads pictures", (conn.fallback || []).includes(id) && "steps in"].filter(Boolean).join(", ");
    return h("div", { class: "note", style: "display:block" }, h("b", {}, "Connect"), h("div", { class: "small muted", style: "margin:4px 0 8px" },
        cur.slots ? ["One key is enough. With up to three, free is used first, then default, and max only when the others are at their limit (max costs about 10 times the quota). Make them in the ", h("a", { href: "https://models.ascend.huawei.com/dashboard", target: "_blank", rel: "noopener" }, "plaza console"), " (W3 login, office network or VPN). Use your own keys, not a colleague's."]
          : "Give the key and the address. The models are found and tested for you."),
      h("div", { class: "pgrid" }, slots.flatMap(([s, t]) => [h("label", {}, t), h("input", { class: "field", type: "password", autocomplete: "off", "aria-label": t, placeholder: has(s) ? "saved (type to replace)" : "paste the key", value: newKeys[s] || "",
        oninput: (e) => { newKeys[s] = e.target.value; const b = document.getElementById("connectBtn"); if (b && !(conn && conn.wait)) b.disabled = !(cur.slots ? SLOTS : [["", ""]]).some(([k]) => has(k) || (newKeys[k] || "").trim()) && pk !== "custom"; } })])),       // no repaint here: it would swallow the next click
      h("div", { class: "row", style: "margin-top:8px" }, h("button", { class: "btn accent sm", id: "connectBtn", onclick: connect, disabled: (conn && conn.wait) || !(any || pk === "custom") }, conn && conn.wait ? "Finding and testing models, up to 2 minutes..." : "Find my models and use them")),
      conn && !conn.wait && conn.keys ? h("div", { style: "margin-top:8px" },
        conn.ok ? null : h("div", { class: "small", style: "color:var(--bad,#b3261e)" }, conn.error),
        conn.keys.map((k) => h("div", { class: "small" }, `${k.slot} key: `, k.error || `${k.models} models`)), (conn.changed || []).map((c) => h("div", { class: "small" }, c)),
        (conn.models || []).length ? h("table", { class: "grid models", style: "margin-top:6px" }, h("tr", {}, ["Model", "For", "Keys", "Now", "Job"].map((t) => h("th", {}, t))),
          conn.models.map((m) => h("tr", {}, h("td", {}, m.id), h("td", {}, TYPES[m.type] + (m.sees ? " + pictures" : "")), h("td", {}, m.keys.join(", ")),
            h("td", {}, m.up === null ? (m.type === "chat" ? "not asked" : "listed, not called") : m.up ? `${(m.ms / 1000).toFixed(1)} s` : { busy: "busy now", slow: "too slow" }[m.why] || "no answer"), h("td", {}, conn.ok ? job(m.id) : "")))) : null) : null);
  };
  const inp = (v, on, attrs = {}) => h("input", { class: "field", value: v ?? "", oninput: (e) => on(e.target.value), ...attrs });
  const provBox = () => {
    if (!prov || !draft) return h("div", { class: "small muted" }, "Loading providers");
    const cur = prov.providers.find((p) => p.kind === pk);
    const ids = draft.models.filter((m) => (m.type || "chat") === "chat").map((m) => m.id).filter(Boolean);
    const sel = (v, on, opts, blank) => { const x = h("select", { class: "field", onchange: (e) => on(e.target.value) }, blank ? h("option", { value: "" }, blank) : null, opts.map((o) => h("option", { value: o }, o))); x.value = v || ""; return x; };
    return h("div", { class: "role llmp" },
      h("label", { class: "lab" }, "Model provider", h("span", {}, prov.available ? `in use: ${S.info.model.provider_label}${S.info.model.llm_model ? " · " + S.info.model.llm_model : ""}` : "none in use yet: the studio lays out with rules only")),
      h("div", { class: "seg wrap" }, prov.providers.map((p) => h("button", { class: p.kind === pk ? "on" : "", onclick: () => pick(p.kind) },
        h("span", { class: "dot " + (prov.active === p.kind && prov.available ? "ok" : p.key_set ? "" : "off") }), p.label))),
      h("div", { class: "small muted" }, cur.note),
      connBox(cur),
      h("div", { class: "note", style: "display:block;margin-top:10px" }, h("b", {}, "Add external model"),
        h("div", { class: "small muted", style: "margin:4px 0 8px" }, "Paste a base URL and key. Models are fetched. Ascend stays the default unless you tick Use."),
        h("div", { class: "pgrid" },
          h("label", {}, "Base URL"), h("input", { class: "field", id: "extBase", placeholder: "https://host/v1", spellcheck: false }),
          h("label", {}, "API key"), h("input", { class: "field", id: "extKey", type: "password", autocomplete: "off", placeholder: "paste the key" }),
          h("label", {}, "Use"), h("label", { class: "small" }, h("input", { type: "checkbox", id: "extUse" }), " Use this external model to write")),
        h("div", { class: "row", style: "margin-top:8px" }, h("button", { class: "btn sm", onclick: async () => {
          try {
            const r = await api("/api/providers/external", { body: { base: (document.getElementById("extBase") || {}).value || "", key: (document.getElementById("extKey") || {}).value || "", use: !!(document.getElementById("extUse") || {}).checked } });
            toast(`Found ${(r.models || []).length} models. ${r.model || ""}`);
            await loadProv(); await refreshInfo();
          } catch (e) { toast(e.message, true); }
        } }, "Fetch models"))),
      h("div", { class: "pgrid" },
        h("label", {}, "Paste a curl"), h("div", {},
          h("textarea", { class: "field", rows: 4, spellcheck: false, placeholder: "Paste one or more curl examples from the model plaza (curl http://.../v1/chat/completions ... \"model\": \"glm-5.3-flash\" ...). Each model is added to the right provider with its type. A real key in the curl is saved too; $NEW_API_KEY is ignored.", value: curlTxt, oninput: (e) => { curlTxt = e.target.value; }, style: "font-family:var(--mono);font-size:12px;min-height:84px" }),
          h("div", { class: "row", style: "margin-top:6px" }, h("button", { class: "btn sm", onclick: addCurl }, "Add the models in it"),
            curlRes ? h("span", { class: "small muted" }, [curlRes.added.map((a) => `${a.model} (${TYPES[a.type]})`).join(", ") || "nothing new",
              curlRes.already.length ? ` · already had ${curlRes.already.join(", ")}` : "", curlRes.key_saved ? " · key saved" : ""].join("")) : null)),
        h("label", {}, "Base URL"), h("div", { class: "row" }, inp(draft.base, (v) => { draft.base = v.trim(); }, { placeholder: "https://host/v1", spellcheck: false }),
          draft.base !== cur.default_base && cur.default_base ? h("button", { class: "btn ghost sm", onclick: () => { draft.base = cur.default_base; paint(); } }, "Default") : null),
        h("label", {}, "Protocol"), h("div", { class: "small" }, "OpenAI-compatible (Chat Completions)"),
        h("label", {}, "API key"), h("div", { class: "row" },
          h("input", { class: "field", type: "password", autocomplete: "off", placeholder: cur.key_set ? "saved on this computer (type to replace)" : "paste the key", value: keyIn, oninput: (e) => { keyIn = e.target.value; } }),
          h("button", { class: "btn sm", onclick: () => saveKey(false), disabled: false }, "Save key"),
          cur.key_set ? h("button", { class: "btn ghost sm", onclick: () => saveKey(true) }, "Remove") : null),
        h("label", {}, ""), h("div", { class: "small muted" }, cur.key_set ? ["Key saved in ", h("code", {}, prov.env_file), ". Never shown again or sent anywhere but this provider."] : "Kept only on this computer, in your own settings file."),
        h("label", {}, "Network"), h("div", { class: "seg" }, [[false, "Direct"], [true, "System proxy"]].map(([v, t]) => h("button", { class: !!draft.proxy === v ? "on" : "", onclick: () => { draft.proxy = v; paint(); } }, t))),
        h("label", {}, "Models"), h("div", {},
          h("table", { class: "grid models" }, h("tr", {}, h("th", {}, "Model ID (exactly as the provider lists it)"), h("th", {}, "Type"), h("th", {}, "Max output"), h("th", {}, "")),
            draft.models.map((m, i) => h("tr", {},
              h("td", {}, inp(m.id, (v) => { m.id = v.trim(); }, { spellcheck: false, onchange: paint })),
              h("td", { style: "width:130px" }, (() => { const x = h("select", { class: "field", onchange: (e) => { m.type = e.target.value; paint(); } }, Object.entries(TYPES).map(([k, t]) => h("option", { value: k }, t))); x.value = m.type || "chat"; return x; })()),
              h("td", { style: "width:110px" }, inp(m.max_tokens, (v) => { m.max_tokens = parseInt(v, 10) || 0; }, { type: "number", min: 256, step: 1024 })),
              h("td", { style: "width:34px" }, h("button", { class: "btn ghost sm icon", html: ICON.x, title: "Remove", onclick: () => { draft.models.splice(i, 1); if (draft.model === m.id) draft.model = ""; paint(); } }))))),
          h("div", { class: "row", style: "margin-top:6px" },
            h("button", { class: "btn ghost sm", onclick: () => { draft.models.push({ id: "", max_tokens: 32768, type: "chat" }); paint(); } }, "+ Add model"),
            h("button", { class: "btn ghost sm", onclick: fetchList }, found && found.wait ? "Asking the provider..." : "Get the list from the provider")),
          Array.isArray(found) ? (found.length ? h("div", { class: "chips" }, found.filter((x) => !ids.includes(x)).slice(0, 60).map((x) => h("button", { class: "chip", onclick: () => { draft.models.push({ id: x, max_tokens: 32768, type: "chat" }); paint(); } }, "+ " + x)))
            : h("div", { class: "small muted" }, "The provider gave no list. Type the model IDs it shows on its own site.")) : null),
        h("label", {}, "Default model"), sel(draft.model, (v) => { draft.model = v; paint(); }, ids, "choose"),
        h("label", {}, "Picture model"), sel(draft.vision, (v) => { draft.vision = v; }, ids, "none (OCR only)"),
        h("label", {}, "If it fails, try"), h("div", { class: "chips" }, ids.filter((x) => x !== draft.model).map((x) => h("button", { class: "chip" + ((draft.fallback || []).includes(x) ? " on" : ""),
          onclick: () => { const f = new Set(draft.fallback || []); f.has(x) ? f.delete(x) : f.add(x); draft.fallback = [...f]; paint(); } }, x)),
          ids.length < 2 ? h("span", { class: "small muted" }, "add a second model to have a fallback") : null)),
      testRes ? h("div", { class: "note " + (testRes.wait ? "" : testRes.ok ? "good" : "bad"), style: "display:block" },
        testRes.wait ? "Testing..." : testRes.ok ? `Connected: ${testRes.model} answered "${testRes.reply}" in ${testRes.ms} ms.` : `Not connected: ${testRes.error}`) : null,
      h("div", { class: "row" },
        h("button", { class: "btn ghost sm", onclick: testIt, disabled: !draft.model }, "Test connection"),
        h("button", { class: "btn ghost sm", onclick: () => saveProv(false), disabled: busy }, "Save"),
        h("button", { class: "btn accent sm", onclick: () => saveProv(true), disabled: busy || !draft.model }, prov.active === pk ? "Save and keep using" : "Use this provider")));
  };
  // Huawei-KB link (team library on the NAS, tailnet): address and token, saved like a provider key
  let kbS = null, kbUrl = "", kbTok = "";
  const loadKB = () => api("/api/kb/status").then((r) => { kbS = r; paint(); }).catch(() => {});
  const saveKB = async () => {
    try { kbS = await api("/api/kb/link", { method: "PUT", body: { url: kbUrl || null, token: kbTok || null } }); kbTok = ""; toast(kbS.ok ? `Linked: ${kbS.decks} decks in Huawei-KB.` : `Saved, but not reachable: ${kbS.error || "check the address and token"}`, !kbS.ok); }
    catch (e) { toast(e.message, true); }
    paint();
  };
  const kbBox = () => h("div", { class: "role llmp" },
    h("label", { class: "lab" }, "Huawei-KB", h("span", {}, kbS ? (kbS.ok ? `linked to ${kbS.host}: ${kbS.decks} decks, ${kbS.files} files to copy looks from` : kbS.configured ? `${kbS.host}: ${kbS.error || "not reachable"}` : "not linked: decks from the team library stay hidden") : "checking")),
    h("div", { class: "pgrid" },
      h("label", {}, "Address"), inp(kbUrl, (v) => { kbUrl = v.trim(); }, { placeholder: kbS && kbS.host ? `now ${kbS.host} (type to change)` : "https://kb.example:8766", spellcheck: false }),
      h("label", {}, "Library token"), h("div", { class: "row" },
        h("input", { class: "field", type: "password", autocomplete: "off", placeholder: kbS && kbS.configured ? "saved (type to replace)" : "the token the library owner gives you", value: kbTok, oninput: (e) => { kbTok = e.target.value; } }),
        h("button", { class: "btn sm", onclick: saveKB }, "Save and test")),
      h("label", {}, ""), h("div", { class: "small muted" }, "Works on the Tailscale network. Your own uploads stay apart from KB decks in every picker.")));
  const libBox = () => {
    if (!lib) return h("div", { class: "small muted" }, "Loading what the studio has learned");
    const s = lib.library || {};
    const learn = lib.learn !== false;
    return h("div", { class: "role" }, h("label", { class: "lab" }, "House style", h("span", {}, "learned from your reference decks and change requests")),
      h("div", { class: "seg" }, [[true, "Learn and use"], [false, "Off"]].map(([v, t]) => h("button", { class: learn === v ? "on" : "", onclick: () => putSettings({ learn: v }) }, t))),
      h("div", { class: "small muted" }, s.references || s.changes ? `${s.references} reference reading(s), ${s.changes} change request(s).` : "Nothing learned yet. Copy a deck's look or ask for changes, and the next deck starts closer to what you want."),
      (s.asks || []).length ? h("div", { class: "small" }, "You often ask: ", h("span", { "data-raw": true }, s.asks.slice(0, 4).join("; "))) : null,
      (s.patterns || []).length ? h("div", { class: "small" }, "Your references: ", h("span", { "data-raw": true }, s.patterns.slice(0, 3).join("; "))) : null,
      s.references || s.changes ? h("button", { class: "btn ghost sm", style: "justify-self:start", onclick: forget }, "Forget it") : null);
  };
  let skills = null;
  const loadSkills = () => api("/api/skills").then((r) => { skills = r; paint(); }).catch(() => {});
  const upSkill = h("input", { type: "file", accept: ".zip", class: "hide", onchange: async (e) => {
    const f = e.target.files[0]; e.target.value = "";
    if (!f) return;
    try { const x = await api(`/api/skills?filename=${encodeURIComponent(f.name)}`, { raw: f }); toast(`Added the skill "${x.name}".`); loadSkills(); }
    catch (err) { toast(err.message, true); }
  } });
  const skillBox = () => h("div", { class: "role" }, h("label", { class: "lab" }, "Skills", h("span", {}, "deck structures to share: no words, numbers or pictures")),
    skills && skills.length ? h("div", { class: "skills" }, skills.map((k) => h("div", {}, h("b", { "data-raw": true }, k.name),
      h("span", { class: "small muted" }, `${k.slides} slides · ${k.pack}${k.accent ? " · " + k.accent : ""} · ${k.types.join(", ")}`),
      h("a", { class: "btn ghost sm", href: `/api/skills/${k.name}.zip`, download: "" }, "Download")))) :
      h("div", { class: "small muted" }, "None yet. Rebuild a reference deck and save it as a skill, or add one someone shared."),
    h("button", { class: "btn ghost sm", style: "justify-self:start", onclick: () => upSkill.click() }, "Add a shared skill (.zip)"), upSkill);
  // the template hub: contribute a deck's page structures (labelled here, nothing leaves until Upload), pull status
  let hubS = null, contrib = null, reading = false;
  const loadHub = () => api("/api/hub/status").then((r) => { hubS = r; paint(); }).catch(() => {});
  const upDeck = h("input", { type: "file", accept: ".pptx", class: "hide", onchange: async (e) => {
    const f = e.target.files[0]; e.target.value = "";
    if (!f) return;
    reading = true; contrib = null; paint();
    try { contrib = await api(`/api/hub/contribute?filename=${encodeURIComponent(f.name)}`, { raw: f }); }
    catch (err) { toast(err.message, true); }
    reading = false; paint(); loadHub();
  } });
  const pullNow = async () => {
    try { hubS = await api("/api/hub/pull", { method: "POST" }); paint(); toast(hubS.error ? `Pull failed: ${hubS.error}` : "Pulled.", !!hubS.error); }
    catch (err) { toast(err.message, true); }
  };
  const sendContrib = async () => {
    try {
      const x = await api(`/api/hub/contrib/${contrib.id}/upload`, { method: "POST" });
      toast(x.duplicate ? "The hub already has this structure; nothing added." : `Uploaded as hub pack ${x.id}.`);
      contrib = null; loadHub();
    } catch (err) { toast(err.message, true); }
  };
  const sigBadge = (s) => !s.last_pull ? null : s.signed ? h("span", { class: "badge " + (s.verified ? "good" : "warn") }, s.verified ? "signed" : "signed, not verified")
    : h("span", { class: "badge warn" }, "UNSIGNED");
  const contribView = () => {
    const canSend = contrib.ok && hubS && hubS.url && hubS.token;
    return h("div", { class: "role" },
      contrib.ok ? null : h("div", { class: "note bad", style: "display:block" }, "Not safe to share: ", contrib.problems.join("; ")),
      contrib.note ? h("div", { class: "small muted" }, contrib.note) : null,
      h("table", { class: "grid" }, h("tr", {}, ["#", "Page type", "Quality", "Style", "Density", "Score"].map((t) => h("th", {}, t))),
        contrib.slides.map((r) => h("tr", {}, h("td", {}, r.n), h("td", {}, r.archetype),
          h("td", {}, h("span", { class: "badge " + (r.quality === "high" ? "good" : r.quality === "low" ? "bad" : "") }, r.quality)),
          h("td", {}, r.style), h("td", {}, r.density), h("td", {}, r.score)))),
      h("div", { class: "small muted" }, `Kept on this computer as contribution ${contrib.id}. Only these labels and the page geometry, colours and fonts would leave it.`),
      h("div", { style: "display:flex;gap:8px;align-items:center" },
        h("button", { class: "btn accent sm", disabled: !canSend, onclick: sendContrib }, "Upload to hub"),
        h("button", { class: "btn ghost sm", onclick: () => { contrib = null; paint(); } }, "Close"),
        canSend || !contrib.ok ? null : h("span", { class: "small muted" }, !(hubS && hubS.url) ? "No hub set (DECK_STUDIO_HUB_URL)." : "No hub token (STORE/hub/token).")));
  };
  const hubBox = () => h("div", { class: "role" }, h("label", { class: "lab" }, "Template hub", h("span", {}, "share page structures with colleagues: no words, numbers or pictures")),
    hubS ? h("div", { class: "small" + (hubS.error ? "" : " muted"), style: "display:flex;gap:6px;align-items:center;flex-wrap:wrap" },
      sigBadge(hubS), hubS.line, hubS.installed ? ` (${hubS.installed} installed)` : "") : h("div", { class: "small muted" }, "Loading hub status"),
    h("div", { style: "display:flex;gap:8px" },
      hubS && hubS.url ? h("button", { class: "btn ghost sm", onclick: pullNow }, "Pull now") : null,
      h("button", { class: "btn ghost sm", disabled: reading, onclick: () => upDeck.click() }, reading ? "Reading every slide on this computer..." : "Contribute a template (.pptx)")),
    contrib ? contribView() : null, upDeck);
  const paint = () => fill(pop,
    h("div", { style: "display:flex;align-items:center" }, h("h3", {}, "Settings · models and providers"), h("button", { class: "btn ghost sm icon", style: "margin-left:auto", html: ICON.x, onclick: close })),
    provBox(),
    // the old key note only when OpenVault or Cursor is really what runs; the page above covers everything else
    (S.info.model.provider === "openvault" && S.info.model.available) || S.info.model.provider === "cursor" ? keyBox() : null,
    kbBox(),
    // OpenVault roles only mean something with OpenVault or Cursor; a direct provider uses its one model for every job
    ...(S.info.model.provider === "openvault" || S.info.model.provider === "cursor" ? [
      roleBox("understand", "Understand", "reads your files once and asks the questions"),
      roleBox("write", "Write", "writes and repairs the slides"),
      S.info.model.roles.review ? roleBox("review", "Review", "the panel that grills the finished deck") : null,
      h("div", { class: "hint", style: "margin:0" }, "Light is fastest and cheapest; Max thinks longest. A good default: Opus at Light to understand, Sonnet at Deep to write, Opus at Deep to review.")] : []),
    libBox(), skillBox(), hubBox());
  paint();
  loadProv();
  loadKB();
  loadSkills();
  loadHub();
  document.body.append(scrim, pop);
  api("/api/settings").then((r) => { lib = r; paint(); }).catch(() => {});
}

function keys(e) {
  if (S.tab !== "deck" || !S.deck || /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
  if (e.key === "ArrowRight" && S.slide < S.deck.slides.length - 1) { S.slide++; render(); }
  if (e.key === "ArrowLeft" && S.slide > 0) { S.slide--; render(); }
}

boot().catch((e) => { document.body.prepend(h("div", { class: "note bad" }, `Deck Studio could not start: ${e.message}`)); });
