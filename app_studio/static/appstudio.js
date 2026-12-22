/* App Studio front end. No framework, the same shape as Deck Studio's studio.js and Doc Studio's doc.js: an
   element helper, one state object, hash routes. Flow: composer (words, every file, kind, language) -> a
   Cursor agent or the studio model (any key) reads it once and asks a few questions (rules without a key) -> answers -> the app is built,
   checked and run -> live preview in a sandboxed frame, zip download; changes in words; a review panel. */
"use strict";

const S = { info: null, pid: null, p: null, tab: "chat", ver: null, job: null, poll: null, recent: [], answers: null, editing: false,
            device: "laptop", draft: { prompt: "", files: [], kind: null, lang: null } };
const $ = (sel, el = document) => el.querySelector(sel);
const OK_EXT = /\.(csv|tsv|json|xlsx|xlsm|docx|pdf|pptx|html?|txt|md|markdown|png|jpe?g|webp)$/i;
const TABLE_EXT = /\.(csv|tsv|json|xlsx|xlsm)$/i;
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
  x: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M4 4l8 8M12 4l-8 8"/></svg>',
  plus: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M8 3v10M3 8h10"/></svg>',
  right: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M6 4l4 4-4 4"/></svg>',
  send: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M8 13V3M3.5 7.5L8 3l4.5 4.5"/></svg>',
  file: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><path d="M4 1.5h5l3 3v10H4z"/><path d="M9 1.5v3h3"/></svg>',
  table: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2" y="3" width="12" height="10" rx="1.5"/><path d="M2 6.5h12M6 6.5V13"/></svg>',
  spark: '<svg viewBox="0 0 16 16" fill="currentColor"><path d="M8 1.5l1.4 4.1 4.1 1.4-4.1 1.4L8 12.5 6.6 8.4 2.5 7l4.1-1.4z"/></svg>',
  wand: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M3 13l7-7M9 3v2M12 6h2M11.5 3.5l1-1M4 3l.5 1.5L6 5l-1.5.5L4 7l-.5-1.5L2 5l1.5-.5z"/></svg>',
  doc: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"><path d="M4 1.5h5l3 3v10H4z"/><path d="M6 8h4M6 10.5h4M6 5.5h2"/></svg>',
  image: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><rect x="2" y="3" width="12" height="10" rx="1.5"/><circle cx="6" cy="6.5" r="1.2"/><path d="M2.5 12l3.5-3.5 2.5 2.5 2-2 3 3"/></svg>',
  app: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><rect x="2" y="2.5" width="12" height="11" rx="2"/><path d="M2 5.5h12"/><path d="M5 8.5h3M5 10.5h6"/></svg>',
  panel: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><circle cx="4" cy="5" r="1.6"/><circle cx="8" cy="4" r="1.6"/><circle cx="12" cy="5" r="1.6"/><path d="M1.5 13c0-2 1.2-3.5 2.5-3.5S6.5 11 6.5 13M5.5 12c0-2.2 1.1-4 2.5-4s2.5 1.8 2.5 4M9.5 13c0-2 1.2-3.5 2.5-3.5s2.5 1.5 2.5 3.5"/></svg>',
};
const ic = (name) => h("span", { html: ICON[name], style: "display:inline-flex" });
const fill = (el, ...kids) => el.replaceChildren(...kids.flat(9).filter((x) => x !== null && x !== undefined && x !== false));

async function api(path, opts = {}) {
  const init = { method: opts.method || (opts.body !== undefined || opts.raw ? "POST" : "GET"), headers: {} };
  if (opts.raw) { init.body = opts.raw; init.headers["Content-Type"] = "application/octet-stream"; }
  else if (opts.body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.body); }
  const r = await fetch(path, init);
  const t = await r.text();
  let j = null;
  try { j = t ? JSON.parse(t) : null; } catch (e) { j = null; }
  if (!r.ok) throw new Error((j && (j.error || (j.detail && (j.detail.error || JSON.stringify(j.detail))))) || `${r.status} ${r.statusText}`);
  return j;
}
let toastT = 0;
function toast(msg, bad) {
  document.querySelectorAll(".toast").forEach((x) => x.remove());
  const el = h("div", { class: "toast" + (bad ? " bad" : "") }, msg);
  document.body.append(el);
  clearTimeout(toastT);
  toastT = setTimeout(() => el.remove(), bad ? 8000 : 3200);
}
const kb = (n) => (n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`);
const ago = (t) => {
  if (!t) return "";
  const s = Date.now() / 1000 - t;
  if (s < 60) return "just now"; if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(t * 1000).toLocaleDateString();
};
const OLD_KIND = { dashboard: "insights", knowledge: "handbook" };
const kindOf = (k) => (S.info.kinds || []).find((f) => f.key === (OLD_KIND[k] || k));
const kindLabel = (k, lang) => { const f = kindOf(k); return f ? f.label[lang === "zh" ? "zh" : "en"] : k || ""; };
/* Who writes the app: "cursor" (CURSOR_API_KEY), "model" (any studio model key; colleagues use ASCEND_API_KEY) or "rules". */
const writer = () => S.info.writer || { by: S.info.cursor && S.info.cursor.found ? "cursor" : "rules", label: "Cursor agent" };
const keyOn = () => writer().by !== "rules";
const isCursor = () => writer().by === "cursor";
const writerName = () => (isCursor() ? "Cursor" : `the ${writer().label}`);
const byName = (by, w) => (by === "cursor" ? "by Cursor" : by === "model" ? `by ${w || "the model"}` : by === "rules" ? "by rules" : "template");
const KEY_HELP = () => [h("code", {}, "ASCEND_API_KEY=your-key"), " (colleagues: the Ascend Model Plaza, models.ascend.huawei.com) or any other model key (",
  h("code", {}, "CURSOR_API_KEY"), ", ", h("code", {}, "DEEPSEEK_API_KEY"), ", ", h("code", {}, "DASHSCOPE_API_KEY"), ", ", h("code", {}, "OPENVAULT_KEY"), ") in ",
  h("code", {}, ((S.info.model || {}).credential || {}).file || (S.info.cursor || {}).file || "~/.deck-studio/.env")];
const ART = {
  dashboard: () => [h("div", { class: "row" }, h("i"), h("i"), h("i")), h("i", { class: "acc", style: "width:80%" }), h("i", { class: "acc", style: "width:55%" }), h("i", { class: "acc", style: "width:35%" })],
  tracker: () => [h("div", { class: "row" }, h("i", { style: "flex:.35;height:18px" }), h("i", { style: "flex:.35;height:18px" })), h("i"), h("i", { style: "width:90%" }), h("i", { style: "width:70%" }), h("i", { style: "width:85%" })],
  knowledge: () => [h("i", { style: "width:40%;height:10px" }), h("i"), h("i", { style: "width:92%" }), h("i", { style: "width:60%" }), h("i", { style: "width:40%;height:10px;margin-top:4px" }), h("i", { style: "width:88%" })],
  quiz: () => [h("div", { class: "card" }, "Q?"), h("div", { class: "row" }, h("i", { style: "height:14px" }), h("i", { style: "height:14px" }))],
};

/* ---------------------------------------------------------------- shell */

async function boot() {
  S.info = await api("/api/app/info");
  $("#ver").textContent = "v" + S.info.version;
  paintModel();
  themeInit();
  $("#modelBtn").onclick = modelInfo;
  $("#tabs").onclick = (e) => { const b = e.target.closest("button"); if (b && S.pid) go(b.dataset.tab); };
  window.addEventListener("hashchange", route);
  await loadRecent();
  route();
}

function paintModel() {
  $("#modelBtn").replaceChildren(h("span", { class: "dot " + (keyOn() ? "ok" : "off") }),
    h("span", { class: "lbl" }, isCursor() ? `Cursor builds${S.info.cursor.model ? ` (${S.info.cursor.model})` : ""}`
      : keyOn() ? `${writer().label} builds` : "No model key · rules only"));
}

function modelInfo() {
  const c = S.info.cursor || {};
  const close = () => { scrim.remove(); pop.remove(); };
  const scrim = h("div", { class: "scrim", onclick: close });
  const pop = h("div", { class: "pop", role: "dialog" },
    h("div", { style: "display:flex;align-items:center" }, h("h3", {}, "Who writes the app"), h("button", { class: "btn ghost sm icon", style: "margin-left:auto", html: ICON.x, onclick: close })),
    isCursor() ? h("div", { class: "note", style: "display:block" }, h("b", {}, "Cursor key found. "),
      "Each app is built by a Cursor cloud agent through the Cloud Agents API (", h("code", {}, c.base || "https://api.cursor.com/v1"), "). ",
      "The model is ", h("b", {}, c.model || "your Cursor default"), "; set ", h("code", {}, "APP_STUDIO_CURSOR_MODEL"), " to pick another. ",
      "Your key must be allowed to start an agent without a repository. A build takes a few minutes.")
      : keyOn() ? h("div", { class: "note", style: "display:block" }, h("b", {}, `${writer().label} writes each app. `),
        "No Cursor key, so the studio's model writes app.json from the same prompt pack; the studio checks it on your data, runs it in a locked browser and sends problems back for repair rounds. ",
        "A Cursor key (", h("code", {}, "CURSOR_API_KEY"), ") would use a Cursor cloud agent instead.")
      : h("div", { class: "note warn", style: "display:block" }, h("b", {}, "No model key. "), "Apps are written by rules from your files (the rules floor). Any model key gives an app designed by a model: put ",
        ...KEY_HELP(), " and restart the studio. Never paste a key into a chat."));
  document.body.append(scrim, pop);
}

function themeInit() {
  let cur = "auto";
  try { cur = localStorage.getItem("ds-theme") || "auto"; } catch (e) {}
  const el = $("#theme");
  const paint = () => el.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.v === cur));
  el.onclick = (e) => {
    const b = e.target.closest("button"); if (!b) return;
    cur = b.dataset.v;
    if (cur === "auto") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = cur;
    try { cur === "auto" ? localStorage.removeItem("ds-theme") : localStorage.setItem("ds-theme", cur); } catch (e) {}
    paint();
  };
  paint();
}

async function loadRecent() {
  S.recent = await api("/api/app/projects");
  fill($("#recent"), S.recent.length ? S.recent.map((r) => h("a", { href: `#/p/${r.id}`, class: r.id === S.pid ? "on" : "" },
    h("span", { class: "t", "data-raw": !!r.title }, r.title || "Untitled"),
    h("span", { class: "m" }, ago(r.updated), r.kind ? ` · ${kindLabel(r.kind, "en")}` : "",
      r.score !== undefined && r.score !== null ? h("span", { class: "badge " + (r.fails ? "bad" : "good") }, String(r.score)) : null)))
    : h("div", { class: "small muted", style: "padding:8px 10px" }, "Apps you make appear here."));
}

function go(tab) { location.hash = `#/p/${S.pid}/${tab}`; }

async function route() {
  const m = location.hash.match(/^#\/p\/([a-z0-9]+)(?:\/(\w+))?/);
  if (!m) { S.pid = null; S.p = null; $("#top").classList.add("hide"); loadRecent(); return home(); }
  const [, pid, tab] = m;
  if (pid !== S.pid || !S.p) {
    S.pid = pid; S.ver = null; S.answers = null; S.editing = false;
    try { S.p = await api(`/api/app/projects/${pid}`); } catch (e) { toast(e.message, true); location.hash = "#/"; return; }
  }
  S.tab = ["chat", "app"].includes(tab) ? tab : (S.p.current && !running() ? "app" : "chat");
  paintTop();
  loadRecent();
  render();
}

function running(kinds) {
  const j = S.job;
  return !!(j && j.status === "running" && j.project === S.pid && (!kinds || kinds.includes(j.kind)));
}

function paintTop() {
  $("#top").classList.remove("hide");
  const prompt = (S.p.request && S.p.request.prompt) || "";
  const named = S.p.title || prompt.split("\n")[0].slice(0, 160);
  $("#ptitle").toggleAttribute("data-raw", !!named);        // the user's words: zh.js leaves them alone
  $("#ptitle").textContent = named || "Untitled app";
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === S.tab));
}

function render() {
  if (!S.pid) return;
  $("#view").replaceChildren(S.tab === "app" ? vApp() : vChat());
}

/* ---------------------------------------------------------------- home */

function home() {
  const d = S.draft;
  const v = $("#view");
  v.scrollTop = 0;
  const ta = h("textarea", { rows: 3, placeholder: "e.g. A tracker for these site visits, filter by status and region. / 用这些学习资料做一个可以搜索的知识手册。", oninput: () => { d.prompt = ta.value; grow(); } });
  ta.value = d.prompt;
  const grow = () => { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 320) + "px"; };
  setTimeout(grow);
  const att = h("div", { class: "att" });
  const paintAtt = () => fill(att, d.files.map((f, i) => h("span", { class: "chip" }, ic(TABLE_EXT.test(f.name) ? "table" : PIC_EXT.test(f.name) ? "image" : "doc"),
    h("span", { "data-raw": true }, f.name), h("i", {}, kb(f.size)), h("button", { title: "Remove", html: ICON.x, onclick: () => { d.files.splice(i, 1); paintAtt(); } }))),
    d.files.length > 1 ? h("span", { class: "small muted", style: "align-self:center" }, `${d.files.length} files`) : null);
  paintAtt();
  const addFiles = (list) => {
    const bad = [];
    for (const f of list) (OK_EXT.test(f.name) ? d.files.push(f) : bad.push(f.name));
    if (bad.length) toast(`Skipped ${bad.slice(0, 3).join(", ")}: the studio reads Word, PDF, PowerPoint, Excel, CSV, web pages, text and pictures`, true);
    paintAtt();
  };
  $("#files").onchange = (e) => { addFiles([...e.target.files]); e.target.value = ""; };
  const langBox = h("span", { class: "langs" });
  const paintLang = () => fill(langBox, seg([[null, "Auto"], ["zh", "中文"], ["en", "English"]], d.lang, (v2) => { d.lang = v2; paintLang(); paintKinds(); }));
  paintLang();
  const goBtn = h("button", { class: "btn accent", onclick: () => start(goBtn) }, "Start", ic("right"));
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) start(goBtn); });
  const comp = h("div", { class: "composer" }, ta, att,
    h("div", { class: "bar" },
      h("button", { class: "btn ghost sm", onclick: () => $("#files").click(), title: "Select everything at once: tables, notes, Word, PDF, screenshots." }, ic("plus"), "Add files"),
      langBox, h("span", { class: "sp" }), h("span", { class: "small muted" }, "Ctrl+Enter"), goBtn));
  ["dragenter", "dragover"].forEach((ev) => comp.addEventListener(ev, (e) => { e.preventDefault(); comp.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => comp.addEventListener(ev, (e) => { e.preventDefault(); comp.classList.remove("over"); }));
  comp.addEventListener("drop", (e) => addFiles([...e.dataTransfer.files]));

  const grid = h("div", { class: "akinds" });
  const paintKinds = () => fill(grid, S.info.kinds.map((f) => h("button", { class: "akind" + (d.kind === f.key ? " on" : ""),
    onclick: () => { d.kind = d.kind === f.key ? null : f.key; paintKinds(); } },
    h("div", { class: "art", "aria-hidden": "true" }, (ART[f.key] || ART.dashboard)()),
    h("div", { class: "meta" }, h("b", {}, f.label.en, h("span", { class: "zh" }, f.label.zh), d.kind === f.key ? h("span", { class: "badge acc" }, "Chosen") : null),
      h("span", {}, d.lang === "zh" ? f.about.zh : f.about.en)))));
  paintKinds();
  const recent = S.recent.slice(0, 8);
  fill(v, h("div", { class: "hero" },
    h("h1", {}, "What should the app ", h("em", {}, "do"), "?"),
    h("p", { class: "lead" }, "Say it in your own words and drop in every file you have: tables, notes, Word, PDF, screenshots. ",
      isCursor() ? "A Cursor agent reads them once, asks a few questions, then writes the app. " : keyOn() ? `${writer().label} reads them, asks a few questions, then writes the app. ` : "",
      "The studio writes the app's data from your files, checks it, runs it, and hands you a zip that works offline."),
    comp,
    !keyOn() ? h("div", { class: "note warn", style: "margin-top:14px;display:block" }, "No model yet: apps are made by rules from your files. ", h("a", { href: "/#/connect" }, "Connect a model")) : null,
    readyApps(d),
    h("div", { class: "sect" }, h("h2", {}, "Kind"), h("span", { class: "muted" }, "What the app is for. Optional; it is guessed from your words and files.")),
    grid,
    recent.length ? [h("div", { class: "sect" }, h("h2", {}, "Recent")),
      h("div", { class: "recents" }, recent.map((r) => h("a", { class: "rc", href: `#/p/${r.id}` },
        r.current ? h("img", { src: `/api/app/versions/${r.current}/shot.png`, loading: "lazy", alt: "", style: "aspect-ratio:16/10;object-fit:cover;object-position:top" }) : h("div", { class: "ph0" }),
        h("div", { class: "meta" }, h("b", { "data-raw": !!r.title }, r.title || "Untitled"), h("span", {}, ago(r.updated))))))] : null));
  if (!d.prompt) ta.focus();
}

/* Ready-made apps: whole systems with invented rows, opened in a few seconds without a model. */
function readyApps(d) {
  const zh = (d.lang || window.dsLang()) === "zh", box = h("div");
  const open = async (r, rows, btn) => {
    box.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    btn.replaceChildren("Opening", h("span", { class: "thinking" }, h("i"), h("i"), h("i")));
    try { const got = await api(`/api/app/ready/${r.id}`, { body: { lang: zh ? "zh" : "en", rows } }); location.hash = `#/p/${got.id}`; S.tab = "app"; }
    catch (e) { toast(e.message, true); render(); }
  };
  api("/api/app/ready").then(({ apps }) => {
    const groups = [...new Set(apps.map((a) => a.group))];
    fill(box, h("div", { class: "sect" }, h("h2", {}, "Ready-made apps"), h("span", { class: "muted" }, "Whole systems, open in seconds, no model needed. All rows are invented.")),
      groups.map((g) => [h("h3", { class: "rgroup", "data-raw": true }, apps.find((a) => a.group === g).group_name[zh ? "zh" : "en"]),
        h("div", { class: "akinds" }, apps.filter((a) => a.group === g).map((a) => h("div", { class: "akind ready", id: `ready-${a.id}` },
          h("img", { src: `/app/static/ready/${a.id}-${zh ? "zh" : "en"}.jpg`, alt: "", loading: "lazy" }),
          h("div", { class: "meta" }, h("b", { "data-raw": true }, a.name[zh ? "zh" : "en"]), h("span", { "data-raw": true }, a.about[zh ? "zh" : "en"]),
            h("div", { class: "ract" }, h("button", { class: "btn sm accent", onclick: (e) => open(a, true, e.currentTarget) }, "Open with examples"),
              h("button", { class: "btn sm", onclick: (e) => open(a, false, e.currentTarget) }, "Start empty"),
              h("a", { class: "small", href: `/api/app/ready/${a.id}/tables.zip?lang=${zh ? "zh" : "en"}` }, "Tables as CSV"))))))]));
  }).catch(() => {});
  return box;
}

function seg(options, cur, onpick) {
  return h("div", { class: "seg" }, options.map(([v, t]) => h("button", { class: cur === v ? "on" : "", onclick: () => onpick(v) }, t)));
}

async function start(btn) {
  const d = S.draft;
  if (!d.prompt.trim() && !d.files.length) { toast("Say what the app is for, or add files", true); return; }
  const label = (t) => { btn.disabled = true; btn.replaceChildren(t, h("span", { class: "thinking" }, h("i"), h("i"), h("i"))); };
  try {
    label("Starting");
    const { id } = await api("/api/app/projects", { method: "POST" });
    let k = 0;
    for (const f of d.files) {
      k++;
      label(d.files.length > 2 ? `Reading ${k} of ${d.files.length}` : `Reading ${f.name}`);
      try { await api(`/api/app/projects/${id}/files?filename=${encodeURIComponent(f.name)}`, { raw: f }); }
      catch (e) { toast(`${f.name}: ${e.message}`, true); }
    }
    label("Handing over");
    const r = await api(`/api/app/projects/${id}/start`, { body: { prompt: d.prompt, kind: d.kind, lang: d.lang } });
    S.draft = { prompt: "", files: [], kind: null, lang: null };
    S.pid = id; S.p = await api(`/api/app/projects/${id}`); S.tab = "chat"; S.ver = null; S.answers = null;
    location.hash = `#/p/${id}/chat`;
    watch(r.job, "understand");
  } catch (e) {
    toast(e.message, true);
    btn.disabled = false; btn.replaceChildren("Start", ic("right"));
  }
}

/* ---------------------------------------------------------------- conversation */

function who(name) { return h("div", { class: "who" }, h("span", { class: "av", html: ICON.spark }), name); }

function vChat() {
  const p = S.p;
  const c = h("div", { class: "convo" });
  const req = p.request || {};
  c.append(h("div", { class: "msg me" }, h("div", { class: "bubble", "data-raw": !!req.prompt }, req.prompt || "(no words: read the files)"),
    h("div", { class: "att" },
      (p.files || []).map((n) => h("span", { class: "chip", title: n.note || "" }, ic(n.kind === "picture" ? "image" : "doc"), h("span", { "data-raw": true }, n.name),
        h("i", {}, n.pages ? `${n.pages} p` : n.chars ? `${Math.max(1, Math.round(n.chars / 1000))}k chars` : n.images ? "picture" : ""))),
      [...new Set((p.tables || []).map((t) => t.file || t.label))].map((f) => h("span", { class: "chip" }, ic("table"), h("span", { "data-raw": true }, f))),
      req.kind ? h("span", { class: "chip" }, h("span", {}, kindLabel(req.kind, req.lang))) : null,
      req.lang ? h("span", { class: "chip" }, h("span", {}, req.lang === "zh" ? "中文" : "English")) : null)));
  const j = S.job && S.job.project === S.pid ? S.job : null;
  if (j && j.kind === "understand" && j.status !== "done") c.append(h("div", { class: "msg" }, who(isCursor() ? "Cursor" : keyOn() ? writer().label : "App Studio"), progress()));
  if (p.understanding) c.append(understanding(p.understanding));
  if (j && j.kind === "build" && j.status !== "done") c.append(h("div", { class: "msg" }, who("Building"), progress()));
  if (p.current) {
    c.append(resultCard());
    for (const v of p.versions.slice(0, -1).reverse()) c.append(h("div", { class: "sysline" }, `v${v.rev || "?"} · ${v.label || ""} · score ${v.score ?? "-"}`));
  }
  if (j && ["revise", "kind"].includes(j.kind) && j.status !== "done") c.append(h("div", { class: "msg" }, who("Changing the app"), progress()));
  if (p.current) c.append(h("div", { class: "dock" }, changeBox()));
  return c;
}

function understanding(u) {
  const p = S.p;
  const m = h("div", { class: "msg" }, who(u.by === "cursor" ? "Cursor" : u.by === "model" ? (u.writer || "Model") : "App Studio"));
  m.append(h("div", { class: "say", "data-raw": !!(u.by && u.by !== "rules") }, (u.summary || "").split(/\n+/).map((t) => h("p", {}, t))));
  const facts = h("div", { class: "facts" });
  const a = u.app || {};
  facts.append(h("div", { class: "fact form" }, h("span", { class: "k", html: ICON.app }),
    h("div", {}, h("b", {}, kindLabel(a.kind, a.lang)), ` in ${a.lang === "zh" ? "Chinese" : "English"}`, h("span", { "data-raw": true }, a.title ? `: ${a.title}` : "", a.purpose ? `. ${a.purpose}` : ""), ".")));
  if (u.cursor_error) facts.append(h("div", { class: "fact priv" }, h("span", { class: "k" }, "!"), h("div", {}, h("b", {}, "Cursor did not answer: "), u.cursor_error, ". The template app is used.")));
  if (u.model_error) facts.append(h("div", { class: "fact priv" }, h("span", { class: "k" }, "!"), h("div", {}, h("b", {}, "The model did not answer while reading: "), u.model_error, ". The questions come from rules; the build still asks the model.")));
  const byId = Object.fromEntries((p.files || []).map((n) => [n.id, n]));
  for (const f of u.files || []) {
    const n = byId[f.file];
    if (!n) continue;
    facts.append(h("div", { class: "fact" + (f.use ? " data" : "") }, h("span", { class: "k", html: n.kind === "picture" ? ICON.image : ICON.doc }),
      h("div", {}, h("b", { "data-raw": true }, n.name), f.about ? h("span", { "data-raw": !!(u.by && u.by !== "rules") }, `: ${f.about}`) : "", !f.use ? h("span", { class: "muted" }, " Not used.") : null)));
  }
  for (const t of p.tables || []) facts.append(h("div", { class: "fact data" }, h("span", { class: "k" }, "#"), h("div", {}, h("b", { "data-raw": true }, t.label), t.untidy ? ": a form-like sheet, read as text." : `: ${t.rows} rows, ${t.columns.length} columns.`)));
  const priv = [...new Set([...(p.tables || []).flatMap((t) => (t.private || []).map((x) => x.kind)), ...(p.files || []).flatMap((n) => n.private || [])])];
  if (priv.length) facts.append(h("div", { class: "fact priv" }, h("span", { class: "k" }, "!"), h("div", {}, h("b", {}, "Personal data found and kept out of the app: "), priv.join(", "), keyOn() ? `. ${isCursor() ? "Cursor" : "The model"} only sees it masked.` : ".")));
  for (const s of u.suggest || []) facts.append(h("div", { class: "fact sugg" }, h("span", { class: "k" }, "+"), h("div", {}, h("b", {}, "Could add: "), h("span", { "data-raw": !!(u.by && u.by !== "rules") }, s))));
  m.append(facts);
  if (p.current && !S.editing) {
    const rows = (u.questions || []).map((q) => { const x = (p.answers || {})[q.id]; return x ? h("div", {}, h("span", { class: "muted", "data-raw": !!(u.by && u.by !== "rules") }, q.question), h("b", { "data-raw": !!(u.by && u.by !== "rules") || ![].concat(x).every((o) => q.options.includes(o)) }, Array.isArray(x) ? x.join(", ") : x)) : null; }).filter(Boolean);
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
  (u.questions || []).forEach((q, i) => qs.append(questionCard(q, i, u.by && u.by !== "rules")));
  const note = h("textarea", { class: "field", rows: 2, placeholder: "Anything else? A screen you need, a filter, what to leave out." });
  note.value = S.answers._note || "";
  note.oninput = () => { S.answers._note = note.value; };
  qs.append(h("div", { class: "q" }, h("h3", {}, h("span", { class: "n" }, String((u.questions || []).length + 1)), "Anything else?"), note));
  m.append(qs, answersBar(u));
  return m;
}

function questionCard(q, i, by) {      // by: a model wrote it, so its words stay as they are
  const card = h("div", { class: "q", style: `animation-delay:${i * 90}ms` });
  const opts = h("div", { class: "opts" });
  const other = h("input", { class: "field other", placeholder: "Your answer" });
  const a0 = S.answers[q.id];
  if (!q.multi && a0 && !q.options.includes(a0)) { other.value = a0; card.classList.add("has-other"); }
  other.oninput = () => { S.answers[q.id] = other.value; };
  const paint = () => {
    const a = S.answers[q.id];
    fill(opts, q.options.map((o, k) => h("button", { class: "opt" + ((q.multi ? (a || []).includes(o) : a === o) ? " on" : ""), onclick: () => {
      if (q.multi) { const cur = new Set(S.answers[q.id] || []); cur.has(o) ? cur.delete(o) : cur.add(o); S.answers[q.id] = [...cur]; }
      else { S.answers[q.id] = o; card.classList.remove("has-other"); }
      paint();
    } }, h("span", { "data-raw": !!by }, o), k === q.recommended ? h("span", { class: "rec" }, "suggested") : null)),
    q.multi ? null : h("button", { class: "opt" + (card.classList.contains("has-other") ? " on" : ""), onclick: () => {
      card.classList.add("has-other"); S.answers[q.id] = other.value; paint(); setTimeout(() => other.focus(), 30); } }, "Other..."));
  };
  paint();
  card.append(h("h3", {}, h("span", { class: "n" }, String(i + 1)), h("span", { "data-raw": !!by }, q.question), q.multi ? h("span", { class: "small muted" }, "pick any") : null), opts, other);
  return card;
}

function answersBar(u) {
  const req = S.p.request || {};
  const a = u.app || {};
  const kind = h("select", { title: "Kind" }, S.info.kinds.map((f) => h("option", { value: f.key }, `${f.label.en} · ${f.label.zh}`)));
  kind.value = req.kind || a.kind || "dashboard";
  const lang = h("select", { title: "Language" }, S.info.langs.map((l) => h("option", { value: l.key }, l.label)));
  lang.value = req.lang || a.lang || "en";
  const asksKind = (u.questions || []).some((q) => q.options.filter((o) => S.info.kinds.some((f) => f.label.en === o || f.label.zh === o)).length >= 2);
  const btn = h("button", { class: "btn accent lg", onclick: () => buildApp(btn, asksKind ? null : kind.value, lang.value) }, ic("wand"), S.p.current ? "Rebuild the app" : "Build the app");
  btn.disabled = running();
  return h("div", { class: "answers-bar" },
    asksKind ? null : [h("span", { class: "small muted" }, "Kind"), kind],
    h("span", { class: "small muted" }, "Language"), lang, h("span", { class: "sp" }),
    S.editing ? h("button", { class: "btn ghost", onclick: () => { S.editing = false; S.answers = null; render(); } }, "Cancel") : null, btn);
}

async function buildApp(btn, kind, lang) {
  try {
    btn.disabled = true;
    const r = await api(`/api/app/projects/${S.pid}/build`, { body: { answers: S.answers || {}, kind, lang } });
    S.editing = false;
    S.p = await api(`/api/app/projects/${S.pid}`);
    watch(r.job, "build");
  } catch (e) { toast(e.message, true); btn.disabled = false; }
}

function resultCard() {
  const cur = S.p.versions.find((x) => x.id === S.p.current) || {};
  const vid = S.p.current;
  return h("div", { class: "result" },
    h("div", { class: "strip app", onclick: () => go("app") }, h("img", { src: `/api/app/versions/${vid}/shot.png`, loading: "lazy", alt: "The app's first screen" })),
    h("div", { class: "rb" }, h("b", { "data-raw": !!S.p.title }, S.p.title || "Your app"),
      cur.score !== undefined ? h("span", { class: "badge " + (cur.fails ? "bad" : "good") }, cur.fails ? `${cur.fails} to fix` : `score ${cur.score}`) : null,
      cur.by ? h("span", { class: "small muted" }, byName(cur.by)) : null,
      h("span", { style: "flex:1" }),
      h("a", { class: "btn sm", href: `/api/app/versions/${vid}/app.zip`, download: "" }, ic("file"), "Zip"),
      h("button", { class: "btn primary sm", onclick: () => go("app") }, "Open the app", ic("right"))));
}

function changeBox() {
  const ta = h("textarea", { rows: 1, placeholder: "Ask for a change: a chart by month, a filter by owner, bigger cards, write it in Chinese..." });
  const send = async () => {
    if (!ta.value.trim()) return;
    try { const r = await api(`/api/app/versions/${S.p.current}/revise`, { body: { instruction: ta.value } }); ta.value = ""; watch(r.job, "revise"); }
    catch (e) { toast(e.message, true); }
  };
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });
  ta.addEventListener("input", () => { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 200) + "px"; });
  return h("div", { class: "composer" }, ta, h("div", { class: "bar" },
    h("span", { class: "small muted" }, keyOn() ? `Enter to send. ${isCursor() ? "Cursor" : writer().label} changes the app, the studio checks and runs it again.`
      : "Changes in words need a model key: any works (colleagues use ASCEND_API_KEY, the Ascend Model Plaza). Changing the kind works without one."),
    h("span", { class: "sp" }), h("button", { class: "btn accent sm icon", title: "Send", disabled: !keyOn(), onclick: send, html: ICON.send })));
}

/* ---------------------------------------------------------------- jobs */

function watch(jid, kind) {
  S.job = { id: jid, kind, project: S.pid, status: "running", stages: [], created: Date.now() / 1000 };
  clearInterval(S.poll);
  const pid = S.pid;
  const tick = async () => {
    let j;
    try { j = await api(`/api/jobs/${jid}`); } catch (e) { return; }
    S.job = j;
    const box = $("#prog");
    if (box && S.pid === pid) box.replaceWith(progress());
    if (j.status === "running") return;
    clearInterval(S.poll);
    if (S.pid !== pid) { loadRecent(); return; }
    if (j.status === "error") { toast(j.error, true); render(); return; }
    if (kind === "panel") {
      if (S.ver && j.result && j.result.panel) S.ver.panel = j.result.panel;
      render();
      if (j.result && j.result.panel) openReview();
      return;
    }
    S.p = await api(`/api/app/projects/${pid}`);
    if (kind === "understand") { S.answers = null; S.editing = !!S.p.current; if (S.tab !== "chat") go("chat"); else render(); }
    else if (j.result && j.result.version) { S.ver = null; S.editing = false; if (S.tab !== "app") go("app"); else render(); }
    else render();
    paintTop(); loadRecent();
  };
  S.poll = setInterval(tick, 900);
  tick();
  render();
  setTimeout(() => { const v = $("#view"); if (S.tab === "chat") v.scrollTop = v.scrollHeight; }, 60);
}

function progress() {
  const j = S.job || { stages: [] };
  const secs = Math.max(0, Math.round(Date.now() / 1000 - (j.created || Date.now() / 1000)));
  const titles = { understand: "Reading your request and files", build: "Building your app", revise: "Making the change", kind: "Changing the kind", panel: "The panel is reviewing" };
  const W = isCursor() ? "Cursor" : writer().label;
  const subs = { understand: isCursor() ? "A Cursor cloud agent looks at everything once, then asks only what changes the app. Agents take a minute or two to start."
                   : keyOn() ? `${W} reads everything once, then asks only what changes the app.` : "Reading the files with rules.",
                 build: keyOn() ? `${W} writes the app; the studio writes its data from your files, checks it, runs it in a locked browser and repairs it.` : "No model key: the rules floor writes the app from your files, then it is checked and run.",
                 revise: `${W} changes the app; it is checked and run again.`, kind: "Same data, another first screen.",
                 panel: isCursor() ? "A fresh Cursor agent reads it as its users would: a score, their questions, the fixes."
                   : keyOn() ? `${W} reads it as its users would: a score, their questions, the fixes.` : "Scoring with rules." };
  return h("div", { class: "prog", id: "prog" },
    h("div", { class: "prog-h" }, h("h3", {}, j.status === "error" ? "Stopped" : titles[j.kind] || "Working"),
      j.status === "running" ? h("span", { class: "thinking" }, h("i"), h("i"), h("i")) : null,
      h("span", { class: "elapsed" }, `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`)),
    h("div", { class: "small muted" }, j.status === "error" ? "Something stopped it. The message below says what." : subs[j.kind] || ""),
    h("ol", { class: "stages" }, (j.stages || []).map((s) => h("li", { class: s.state },
      h("span", { class: "ic" }), h("span", { class: "lb" }, s.label), h("span", { class: "ms" }, s.ms ? `${(s.ms / 1000).toFixed(1)} s` : ""),
      s.detail ? h("span", { class: "dt" }, s.detail) : null))));
}

/* ---------------------------------------------------------------- the app */

function vApp() {
  if (running(["build", "revise", "kind"])) return h("div", { class: "page" }, progress());
  if (!S.p.current) return h("div", { class: "page" }, h("div", { class: "empty" }, h("h2", {}, "No app yet"),
    h("p", {}, "Answer the questions in the conversation and build it."), h("button", { class: "btn primary", onclick: () => go("chat") }, "Go to the conversation")));
  const host = h("div", { class: "appview" }, h("div", { class: "empty", style: "grid-column:1/-1" }, "Loading"));
  const vid = S.ver && S.p.versions.some((x) => x.id === S.ver.id) ? S.ver.id : S.p.current;
  if (S.ver && S.ver.id === vid) { paintApp(host); return host; }
  api(`/api/app/versions/${vid}`).then((d) => { S.ver = d; paintApp(host); }).catch((e) => toast(e.message, true));
  return host;
}

const VERDICT = { pass: ["good", "Pass"], "pass with conditions": ["warn", "Pass with conditions"], "not yet": ["bad", "Not yet"] };

function paintApp(host) {
  const d = S.ver;
  const stack = d.engine === "stack";
  const src = d.preview || `/api/app/versions/${d.id}/site/index.html`;
  // a full-stack preview runs the studio's own fixed UI (the model writes only app.json), so it may reach this
  // origin's run API; a static app's own scripts stay sandboxed with no connections
  const frame = h("iframe", { src, title: "App preview", referrerpolicy: "no-referrer", loading: "lazy",
    sandbox: stack ? "allow-scripts allow-same-origin allow-forms allow-downloads allow-modals" : "allow-scripts" });
  const stage = h("div", { class: "stage" + (S.device === "phone" ? " phone" : "") });
  const devBox = h("span", {});
  const pickDevice = (v) => { S.device = v; stage.classList.toggle("phone", v === "phone"); paintDevices(); };
  const paintDevices = () => fill(devBox, seg([["laptop", "Laptop"], ["phone", "Phone"]], S.device, pickDevice));
  paintDevices();
  fill(stage, h("div", { class: "bar" }, h("b", { class: "small", "data-raw": !!d.title }, d.title || "App"), h("span", { class: "small muted" }, `v${d.rev || 1} · ${kindLabel(d.app_kind, d.lang)}`),
    h("span", { class: "sp", style: "flex:1" }), devBox,
    h("button", { class: "btn ghost sm", onclick: () => { frame.src = src + "?r=" + Date.now(); } }, "Reload"),
    h("a", { class: "btn ghost sm", href: src, target: "_blank", rel: "noopener" }, "New tab")),
    h("div", { class: "well" }, frame));
  const issues = (d.issues || []).filter((x) => x.severity !== "info");
  const dat = d.data || {};
  fill(host, stage, h("aside", { class: "insp" },
    h("div", { class: "sec" }, h("div", { class: "score" }, h("b", {}, String(d.score ?? "-")), h("span", { class: "muted small" }, "/ 100 governance"),
      h("span", { style: "margin-left:auto", class: "badge " + (d.fails ? "bad" : "good") }, d.fails ? `${d.fails} fail(s): draft` : "ready")),
      h("div", { class: "small muted" }, `${kindLabel(d.app_kind, d.lang)} · ${d.lang === "zh" ? "中文" : "English"} · ${byName(d.by, d.writer)} · ${kb(d.bytes || 0)}`)),
    h("div", { class: "sec" }, h("h3", {}, "Download"), h("div", { class: "dls" },
      h("a", { class: "btn sm", href: `/api/app/versions/${d.id}/app.zip`, download: "" }, ic("file"), stack ? "Zip (run.cmd, or ./run.sh)" : "Zip (open index.html)")),
      stack ? h("div", { class: "small muted", style: "margin-top:6px" }, "A full app: database, server and screens. Needs Python 3.10+, nothing else. Edits made in the preview are in the zip.") : null),
    stack && (d.shots || []).length ? h("div", { class: "sec" }, h("h3", {}, "Screens as checked"), h("div", { class: "shots" },
      d.shots.map((n) => h("a", { href: `/api/app/versions/${d.id}/check/${n}`, target: "_blank", rel: "noopener", title: n },
        h("img", { src: `/api/app/versions/${d.id}/check/${n}`, loading: "lazy", alt: n }))))) : null,
    panelSec(d),
    h("div", { class: "sec" }, h("h3", {}, "Data from your files"), h("div", { class: "small", style: "display:grid;gap:3px;color:var(--ink-2)" },
      (dat.tables || []).map((t) => h("div", {}, h("b", { "data-raw": true }, t.label), `: ${t.rows}${t.of != null && t.of !== t.rows ? ` of ${t.of}` : ""} rows, ${t.columns} columns${t.edit ? ", editable" : ""}`)),
      (dat.assumptions || []).length ? h("div", { class: "muted" }, `Starting values to check: ${dat.assumptions.map((a) => a.table || a).join(", ")}`) : null,
      dat.sections ? h("div", {}, `${dat.sections} section(s) of text`) : null, dat.cards ? h("div", {}, `${dat.cards} flashcard(s)`) : null,
      !(dat.tables || []).length && !dat.sections && !dat.cards ? h("div", { class: "muted" }, "No data: add a table or a document.") : null)),
    issues.length ? h("div", { class: "sec" }, h("h3", {}, "Checks"), h("div", { class: "issues" }, issues.slice(0, 12).map((x) => h("div", { class: x.severity }, x.msg)))) : null,
    (d.gaps || []).length ? h("div", { class: "sec" }, h("h3", {}, "Not in your files"), h("ul", { class: "gaps", "data-raw": true }, d.gaps.map((g) => h("li", {}, g)))) : null,
    d.by !== "cursor" || stack ? h("div", { class: "sec" }, h("h3", {}, "Kind"), h("div", { class: "kinds" }, S.info.kinds.map((k) => h("button", { class: d.app_kind === k.key ? "on" : "",
      onclick: () => { if (k.key !== d.app_kind) api(`/api/app/versions/${d.id}/kind`, { body: { kind: k.key } }).then((r) => watch(r.job, "kind")).catch((e) => toast(e.message, true)); } }, k.label.en)))) : null,
    h("div", { class: "sec" }, h("h3", {}, "Files"), h("ol", { class: "flist", "data-raw": true }, (d.files || []).map((f) => h("li", {}, f.path, h("span", {}, ` ${kb(f.bytes)}`))))),
    h("div", { class: "sec" }, h("h3", {}, "Change it"), changeBox()),
    S.p.versions.length > 1 ? h("div", { class: "sec" }, h("h3", {}, "Versions"), h("div", { class: "versions" }, [...S.p.versions].reverse().map((v) =>
      h("button", { class: v.id === d.id ? "on" : "", onclick: () => api(`/api/app/versions/${v.id}`).then((x) => { S.ver = x; render(); }) },
        `v${v.rev} · ${v.label || ""} · ${v.score ?? "-"}`)))) : null));
}

function panelSec(d) {
  const r = d.panel;
  const run = () => api(`/api/app/versions/${d.id}/panel`, { body: {} }).then((x) => watch(x.job, "panel")).catch((e) => toast(e.message, true));
  if (running(["panel"])) return h("div", { class: "sec" }, h("h3", {}, ic("panel"), "Review panel"), progress());
  if (!r) return h("div", { class: "sec" }, h("h3", {}, ic("panel"), "Review panel"),
    h("div", { class: "small muted", style: "margin-bottom:10px" }, "A hard look before you share it: a score out of 100, the questions its users would ask, and the fixes."),
    h("button", { class: "btn", style: "width:100%", onclick: run }, ic("panel"), "Run the panel"));
  const [cls, label] = VERDICT[r.verdict] || VERDICT["not yet"];
  return h("div", { class: "sec" }, h("h3", {}, ic("panel"), "Review panel", h("button", { class: "btn ghost sm", style: "margin-left:auto", onclick: run }, "Again")),
    h("div", { class: "score" }, h("b", {}, String(r.score)), h("span", { class: "muted small" }, "/ 100"), h("span", { style: "margin-left:auto", class: "badge " + cls }, label)),
    h("div", { class: "crit" }, (r.criteria || []).map((c) => h("div", { title: c.why, "data-raw": r.by !== "rules" }, h("span", { "data-ui": true }, c.name),
      h("i", {}, h("u", { style: `width:${c.score * 20}%`, class: c.score <= 2 ? "lo" : c.score >= 4 ? "hi" : "" })), h("b", {}, `${c.score}/5`)))),
    h("button", { class: "btn", style: "width:100%;margin-top:12px", onclick: openReview }, `${(r.questions || []).length} questions, ${(r.fixes || []).length} fixes`, ic("right")),
    h("div", { class: "hint" }, r.by === "cursor" ? "By a Cursor agent." : r.by === "model" ? `By the ${r.model || "model"}.` : "By rules (no model key): a rough read."));
}

function openReview() {
  const d = S.ver;
  const r = d && d.panel;
  if (!r) return;
  const close = () => { scrim.remove(); dr.remove(); document.removeEventListener("keydown", esc); };
  const esc = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", esc);
  const scrim = h("div", { class: "scrim", onclick: close });
  const picks = new Set((r.fixes || []).map((_, i) => i));
  const [cls, label] = VERDICT[r.verdict] || VERDICT["not yet"];
  const files = d.panel_files || [];
  const apply = h("button", { class: "btn accent", disabled: !keyOn(), title: keyOn() ? "" : "Needs a model key (any; colleagues use ASCEND_API_KEY)", onclick: async () => {
    try { const x = await api(`/api/app/versions/${d.id}/panel/fix`, { body: { picks: [...picks] } }); close(); watch(x.job, "revise"); }
    catch (e) { toast(e.message, true); }
  } }, ic("wand"), "Apply the picked fixes");
  const dr = h("aside", { class: "drawer", role: "dialog" },
    h("div", { class: "dr-h" }, h("h2", {}, "Panel review"), h("span", { class: "badge " + cls }, label), h("span", { class: "dr-score" }, `${r.score}/100`),
      h("button", { class: "btn ghost sm icon", style: "margin-left:auto", html: ICON.x, onclick: close })),
    h("div", { class: "dr-b" },
      r.summary ? h("p", { class: "dr-sum", "data-raw": r.by !== "rules" }, r.summary) : null,
      h("div", { class: "crit wide" }, (r.criteria || []).map((c) => h("div", {}, h("span", {}, c.name),
        h("i", {}, h("u", { style: `width:${c.score * 20}%`, class: c.score <= 2 ? "lo" : c.score >= 4 ? "hi" : "" })), h("b", {}, `${c.score}/5`), c.why ? h("p", { "data-raw": r.by !== "rules" }, c.why) : null))),
      (r.questions || []).length ? [h("h3", {}, "What they will ask"), h("div", { class: "qa" }, r.questions.map((q, i) => h("details", { open: i < 2 },
        h("summary", {}, h("span", { class: "n" }, String(i + 1)), h("span", { "data-raw": r.by !== "rules" }, q.question), q.who ? h("i", { "data-raw": r.by !== "rules" }, q.who) : null),
        q.why ? h("div", { class: "small muted" }, "Why they ask: ", h("span", { "data-raw": r.by !== "rules" }, q.why)) : null,
        q.answer ? h("div", { class: "ans" }, h("b", {}, "Answer from your files: "), h("span", { "data-raw": r.by !== "rules" }, q.answer)) : null)))] : null,
      (r.fixes || []).length ? [h("h3", {}, "Fixes"), h("div", { class: "fixes" }, r.fixes.map((f, i) => {
        const cb = h("input", { type: "checkbox", checked: true, onchange: () => { cb.checked ? picks.add(i) : picks.delete(i); apply.disabled = !keyOn() || !picks.size; } });
        return h("label", {}, cb, h("div", {}, h("b", {}, f.slide && files[f.slide - 1] ? files[f.slide - 1] : "Whole app"), f.problem ? h("span", { class: "muted", "data-raw": r.by !== "rules" }, ` ${f.problem}`) : null, h("div", { "data-raw": r.by !== "rules" }, f.fix)));
      })), h("div", { class: "dr-f" }, h("span", { class: "small muted" }, keyOn() ? `${isCursor() ? "Cursor" : writer().label} changes the app with these fixes; it is checked and run again.` : "Applying fixes needs a model key: any works (colleagues use ASCEND_API_KEY)."), apply)] : null));
  document.body.append(scrim, dr);
}

boot().catch((e) => { document.body.prepend(h("div", { class: "note bad" }, `App Studio could not start: ${e.message}`)); });
