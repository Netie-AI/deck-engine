/* Doc Studio front end. No framework, the same shape as Deck Studio's studio.js: an element helper, one
   state object, hash routes. Flow: composer (words, every file, format, language, look) -> AI reads it
   once and asks a few questions (rules without a key) -> answers -> the document is written and checked ->
   Word and PDF; changes in words; a review panel. */
"use strict";

const S = { info: null, pid: null, p: null, tab: "chat", ver: null, job: null, poll: null, recent: [], answers: null, editing: false,
            draft: { prompt: "", files: [], format: null, lang: null, pack: null } };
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
  if (!r.ok) throw new Error((j && (j.error || (j.detail && JSON.stringify(j.detail)))) || `${r.status} ${r.statusText}`);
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
const fmtOf = (k) => (S.info.formats || []).find((f) => f.key === k);
const fmtLabel = (k, lang) => { const f = fmtOf(k); return f ? f.label[lang === "zh" ? "zh" : "en"] : k; };
const packOf = (k) => S.info.packs.find((p) => p.name === k);
const keyOn = () => S.info.model.available;

const LOOK = { memo: "Memo", "memo-red": "Memo, red", "report-blue": "Annual report", "gov-official": "Official document" };
function lazyImg(src, alt = "") {
  const ph = h("div", { class: "ph" });
  const img = h("img", { alt, decoding: "async" });
  img.onload = () => ph.replaceWith(img);
  img.onerror = () => ph.classList.remove("ph");
  img.src = src;
  return ph;
}
function swatch(pack) {
  const c = (pack && pack.colors) || {};
  return h("span", { class: "sw" }, [c.paper, c.accent, c.accent2 || c.ink].map((x) => h("i", { style: `background:${x || "#ddd"}` })));
}
function seg(options, cur, onpick) {
  return h("div", { class: "seg" }, options.map(([v, t]) => h("button", { class: cur === v ? "on" : "", onclick: () => onpick(v) }, t)));
}

/* ---------------------------------------------------------------- shell */

async function boot() {
  S.info = await api("/api/doc/info");
  $("#ver").textContent = "v" + S.info.version;
  paintModel();
  themeInit();
  $("#modelBtn").onclick = modelInfo;
  $("#tabs").onclick = (e) => { const b = e.target.closest("button"); if (b && S.pid) go(b.dataset.tab); };
  window.addEventListener("hashchange", route);
  await loadRecent();
  route();
}

/* Any model key works; colleagues use the Ascend Model Plaza (ASCEND_API_KEY). */
const KEY_HELP = (file) => [h("code", {}, "ASCEND_API_KEY=your-key"), " (colleagues: the Ascend Model Plaza, models.ascend.huawei.com) or any other model key (",
  h("code", {}, "OPENVAULT_KEY"), ", ", h("code", {}, "DEEPSEEK_API_KEY"), ", ", h("code", {}, "DASHSCOPE_API_KEY"), ", or ", h("code", {}, "DECK_STUDIO_LLM_BASE_URL"),
  " for your own endpoint) in ", h("code", {}, file || "~/.deck-studio/.env")];

function paintModel() {
  const m = S.info.model;
  $("#modelBtn").replaceChildren(h("span", { class: "dot " + (m.available ? "ok" : "off") }),
    h("span", { class: "lbl" }, m.available ? `${m.provider_label || "AI"} writes (${m.llm_model || (m.roles.write || {}).model || ""})` : "No model key · rules only"));
}

function modelInfo() {
  const m = S.info.model;
  const c = m.credential || {};
  const close = () => { scrim.remove(); pop.remove(); };
  const scrim = h("div", { class: "scrim", onclick: close });
  const pop = h("div", { class: "pop", role: "dialog" },
    h("div", { style: "display:flex;align-items:center" }, h("h3", {}, "Model"), h("button", { class: "btn ghost sm icon", style: "margin-left:auto", html: ICON.x, onclick: close })),
    m.available && m.llm_model ? h("div", { class: "note", style: "display:block" }, h("b", {}, `${m.provider_label || "AI"} key found. `),
      "One model, ", h("b", {}, m.llm_model), ", reads, writes and reviews every document; the studio traces every figure whichever model writes. ",
      "Set ", h("code", {}, "DECK_STUDIO_LLM_MODEL"), " to pick another.")
      : m.available ? h("div", { class: "note", style: "display:block" }, h("b", {}, `${m.provider_label || "AI"} key found. `), "Doc Studio uses the same three roles as Deck Studio: understand ",
      h("b", {}, m.roles.understand.model), ", write ", h("b", {}, m.roles.write.model), ", review ", h("b", {}, m.roles.review.model), ". Change them in the Deck tab's model picker.")
      : h("div", { class: "note warn", style: "display:block" }, h("b", {}, "No model key. "), "Documents are laid out from your files by rules, in their own words. Any model key gives written documents: put ",
        ...KEY_HELP(c.file), " and restart the studio. Never paste a key into a chat."));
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
  S.recent = await api("/api/doc/projects");
  fill($("#recent"), S.recent.length ? S.recent.map((r) => h("a", { href: `#/p/${r.id}`, class: r.id === S.pid ? "on" : "" },
    h("span", { class: "t", "data-raw": !!r.title }, r.title || "Untitled"),
    h("span", { class: "m" }, ago(r.updated), r.pages ? ` · ${r.pages} p` : "",
      r.score !== undefined && r.score !== null ? h("span", { class: "badge " + (r.fails ? "bad" : "good") }, String(r.score)) : null)))
    : h("div", { class: "small muted", style: "padding:8px 10px" }, "Documents you make appear here."));
}

function go(tab) { location.hash = `#/p/${S.pid}/${tab}`; }

async function route() {
  const m = location.hash.match(/^#\/p\/([a-z0-9]+)(?:\/(\w+))?/);
  if (!m) { S.pid = null; S.p = null; $("#top").classList.add("hide"); loadRecent(); return home(); }
  const [, pid, tab] = m;
  if (pid !== S.pid || !S.p) {
    S.pid = pid; S.ver = null; S.answers = null; S.editing = false;
    try { S.p = await api(`/api/doc/projects/${pid}`); } catch (e) { toast(e.message, true); location.hash = "#/"; return; }
  }
  S.tab = ["chat", "doc"].includes(tab) ? tab : (S.p.current && !running() ? "doc" : "chat");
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
  $("#ptitle").textContent = named || "Untitled document";
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === S.tab));
}

function render() {
  if (!S.pid) return;
  $("#view").replaceChildren(S.tab === "doc" ? vDoc() : vChat());
}

/* ---------------------------------------------------------------- home */

function home() {
  const d = S.draft;
  const v = $("#view");
  v.scrollTop = 0;
  const ta = h("textarea", { rows: 3, placeholder: "e.g. My weekly report for week 6 from these notes and the task log, for my supervisor. / 根据这些笔记写一份训练营学习总结报告。", oninput: () => { d.prompt = ta.value; grow(); } });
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
  const paintLang = () => fill(langBox, seg([[null, "Auto"], ["zh", "中文"], ["en", "English"]], d.lang, (v2) => { d.lang = v2; paintLang(); paintFormats(); }));
  paintLang();
  const goBtn = h("button", { class: "btn accent", onclick: () => start(goBtn) }, "Start", ic("right"));
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) start(goBtn); });
  const comp = h("div", { class: "composer" }, ta, att,
    h("div", { class: "bar" },
      h("button", { class: "btn ghost sm", onclick: () => $("#files").click(), title: "Select everything at once: notes, Word, PDF, Excel, PowerPoint, screenshots." }, ic("plus"), "Add files"),
      langBox, h("span", { class: "sp" }), h("span", { class: "small muted" }, "Ctrl+Enter"), goBtn));
  ["dragenter", "dragover"].forEach((ev) => comp.addEventListener(ev, (e) => { e.preventDefault(); comp.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => comp.addEventListener(ev, (e) => { e.preventDefault(); comp.classList.remove("over"); }));
  comp.addEventListener("drop", (e) => addFiles([...e.dataTransfer.files]));

  const grid = h("div", { class: "dformats" });
  const paintFormats = () => fill(grid, S.info.formats.map((f) => h("button", { class: "dfmt" + (d.format === f.key ? " on" : ""),
    onclick: () => { d.format = d.format === f.key ? null : f.key; paintFormats(); } },
    h("div", { class: "shot" }, lazyImg(`/api/doc/format-preview/${f.key}.png`)),
    h("div", { class: "meta" }, h("b", {}, f.label.en, h("span", { class: "zh" }, f.label.zh), d.format === f.key ? h("span", { class: "badge acc" }, "Chosen") : null),
      h("span", {}, d.lang === "zh" ? f.about.zh : f.about.en),
      h("div", { class: "tags" }, h("span", { class: "badge" }, `${f.pages} pages`), h("span", { class: "badge" }, LOOK[f.pack] || f.pack))))));
  paintFormats();
  const looks = h("div", { class: "looks" });
  const paintLooks = () => fill(looks,
    h("button", { class: "look" + (!d.pack ? " on" : ""), onclick: () => { d.pack = null; paintLooks(); } }, h("span", { class: "sw" }, h("i", { style: "background:linear-gradient(90deg,#eee,#bbb)" })), "The format's own"),
    S.info.packs.map((p) => h("button", { class: "look" + (d.pack === p.name ? " on" : ""), title: p.label, onclick: () => { d.pack = p.name; paintLooks(); } }, swatch(p), LOOK[p.name] || p.name)));
  paintLooks();
  const likes = h("div", { class: "looks" });
  const paintLikes = () => fill(likes,
    h("button", { class: "look" + (!d.like ? " on" : ""), onclick: () => { d.like = null; paintLikes(); } }, "Off"),
    (S.samples || []).map((x) => h("span", { class: "look" + (d.like === x.id ? " on" : ""), style: "display:inline-flex;gap:6px;align-items:center" },
      h("button", { style: "all:unset;cursor:pointer", "aria-pressed": String(d.like === x.id), title: `${x.counts.sections} sections, ${x.counts.fields} fields, ${x.counts.tables} tables`, onclick: () => { d.like = x.id; paintLikes(); } }, h("span", { "data-raw": true }, x.name)),
      h("button", { style: "all:unset;cursor:pointer", title: "Forget this format", "aria-label": `Forget ${x.name}`, html: ICON.x, onclick: async () => { await api(`/api/doc/samples/${x.id}`, { method: "DELETE" }); S.samples = S.samples.filter((y) => y !== x); if (d.like === x.id) d.like = null; paintLikes(); } }))),
    h("button", { class: "look", onclick: () => { const f = h("input", { type: "file", accept: ".docx", onchange: async () => {
      if (!f.files[0]) return;
      try { const got = await api(`/api/doc/samples?filename=${encodeURIComponent(f.files[0].name)}`, { raw: f.files[0] }); S.samples = [got, ...(S.samples || [])]; d.like = got.id; toast(`Learned: ${got.counts.sections} sections, ${got.counts.fields} fields, ${got.counts.tables} tables`); }
      catch (e) { toast(e.message, true); }
      paintLikes(); } }); f.click(); } }, "+ Add a finished Word file"));
  paintLikes();
  api("/api/doc/samples").then((x) => { S.samples = x; paintLikes(); }).catch(() => {});
  const recent = S.recent.slice(0, 8);
  fill(v, h("div", { class: "hero" },
    h("h1", {}, "What should the document ", h("em", {}, "say"), "?"),
    h("p", { class: "lead" }, "Say it in your own words and drop in every file you have: notes, Word reports, task logs, minutes, screenshots. ",
      keyOn() ? "AI reads them all once, asks a few questions, then writes the document. " : "", "Every figure is checked against your files. Word and PDF out."),
    comp,
    !keyOn() ? h("div", { class: "note warn", style: "margin-top:14px;display:block" }, "No model yet: your files are laid out by rules, in their own words. ", h("a", { href: "/#/connect" }, "Connect a model")) : null,
    h("div", { class: "sect" }, h("h2", {}, "Same format"), h("span", { class: "muted" }, "Give a finished report or minutes as the sample, and the new record above.")),
    likes,
    h("div", { class: "sect" }, h("h2", {}, "Format"), h("span", { class: "muted" }, "What the document is. Optional; it is guessed from your words and files if you don't pick one.")),
    grid,
    h("div", { class: "sect" }, h("h2", {}, "Look"), h("span", { class: "muted" }, "Page, type and headers. Change it any time after.")),
    looks,
    recent.length ? [h("div", { class: "sect" }, h("h2", {}, "Recent")),
      h("div", { class: "recents" }, recent.map((r) => h("a", { class: "rc", href: `#/p/${r.id}` },
        r.current ? h("img", { src: `/api/doc/versions/${r.current}/page/1.png`, loading: "lazy", alt: "", style: "aspect-ratio:210/297;object-fit:cover;object-position:top" }) : h("div", { class: "ph0" }),
        h("div", { class: "meta" }, h("b", { "data-raw": !!r.title }, r.title || "Untitled"), h("span", {}, ago(r.updated))))))] : null));
  if (!d.prompt) ta.focus();
}

async function start(btn) {
  const d = S.draft;
  if (!d.prompt.trim() && !d.files.length) { toast("Say what the document is for, or add files", true); return; }
  const label = (t) => { btn.disabled = true; btn.replaceChildren(t, h("span", { class: "thinking" }, h("i"), h("i"), h("i"))); };
  try {
    label("Starting");
    const { id } = await api("/api/doc/projects", { method: "POST" });
    let k = 0;
    for (const f of d.files) {
      k++;
      label(d.files.length > 2 ? `Reading ${k} of ${d.files.length}` : `Reading ${f.name}`);
      try { await api(`/api/doc/projects/${id}/files?filename=${encodeURIComponent(f.name)}`, { raw: f }); }
      catch (e) { toast(`${f.name}: ${e.message}`, true); }
    }
    label("Handing over");
    const r = d.like ? await api(`/api/doc/projects/${id}/like`, { body: { sample: d.like, prompt: d.prompt } }) : await api(`/api/doc/projects/${id}/start`, { body: { prompt: d.prompt, format: d.format, lang: d.lang, pack: d.pack } });
    const how = d.like ? "like" : "understand";
    S.draft = { prompt: "", files: [], format: null, lang: null, pack: null, like: d.like };
    S.pid = id; S.p = await api(`/api/doc/projects/${id}`); S.tab = "chat"; S.ver = null; S.answers = null;
    location.hash = `#/p/${id}/chat`;
    watch(r.job, how);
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
      req.format ? h("span", { class: "chip" }, h("span", {}, fmtLabel(req.format, req.lang))) : null,
      req.lang ? h("span", { class: "chip" }, h("span", {}, req.lang === "zh" ? "中文" : "English")) : null,
      req.pack ? h("span", { class: "chip" }, swatch(packOf(req.pack)), h("span", {}, req.pack)) : null)));
  const j = S.job && S.job.project === S.pid ? S.job : null;
  if (j && j.kind === "understand" && j.status !== "done") c.append(h("div", { class: "msg" }, who(keyOn() ? "AI" : "Doc Studio"), progress()));
  if (p.understanding) c.append(understanding(p.understanding));
  if (j && j.kind === "like" && j.status !== "done") c.append(h("div", { class: "msg" }, who("Writing"), progress()));
  for (const x of p.like || []) c.append(likeCard(x));
  if (j && j.kind === "build" && j.status !== "done") c.append(h("div", { class: "msg" }, who("Writing"), progress()));
  if (p.current) {
    c.append(resultCard());
    for (const v of p.versions.slice(0, -1).reverse()) c.append(h("div", { class: "sysline" }, `v${v.rev || "?"} · ${v.label || ""} · score ${v.score ?? "-"}`));
  }
  if (j && ["revise", "render"].includes(j.kind) && j.status !== "done") c.append(h("div", { class: "msg" }, who("Changing the document"), progress()));
  if (p.current) c.append(h("div", { class: "dock" }, changeBox()));
  return c;
}

function understanding(u) {
  const p = S.p;
  const m = h("div", { class: "msg" }, who(u.by ? "AI" : "Doc Studio"));
  m.append(h("div", { class: "say", "data-raw": !!(u.by) }, (u.summary || "").split(/\n+/).map((t) => h("p", {}, t))));
  const facts = h("div", { class: "facts" });
  const dd = u.doc || {};
  facts.append(h("div", { class: "fact form" }, h("span", { class: "k", html: ICON.doc }),
    h("div", {}, h("b", {}, fmtLabel(dd.format, dd.lang)), ` in ${dd.lang === "zh" ? "Chinese" : "English"}`, dd.audience ? h("span", {}, `, for ${dd.audience}`) : "", dd.period ? h("span", { "data-raw": true }, `, ${dd.period}`) : "", ".")));
  const byId = Object.fromEntries((p.files || []).map((n) => [n.id, n]));
  for (const f of u.files || []) {
    const n = byId[f.file];
    if (!n) continue;
    facts.append(h("div", { class: "fact" + (f.use ? " data" : "") }, h("span", { class: "k", html: n.kind === "picture" ? ICON.image : ICON.doc }),
      h("div", {}, h("b", { "data-raw": true }, n.name), f.about ? h("span", { "data-raw": !!(u.by) }, `: ${f.about}`) : "", n.read ? h("span", { class: "badge acc", style: "margin-left:6px" }, "pictures read by AI") : null,
        !f.use ? h("span", { class: "muted" }, " Not used.") : null)));
  }
  for (const t of p.tables || []) facts.append(h("div", { class: "fact data" }, h("span", { class: "k" }, "#"), h("div", {}, h("b", { "data-raw": true }, t.label), t.untidy ? ": a form-like sheet, read line by line." : `: ${t.rows} rows, ${t.columns.length} columns.`)));
  const priv = [...new Set([...(p.tables || []).flatMap((t) => (t.private || []).map((x) => x.kind)), ...(p.files || []).flatMap((n) => n.private || [])])];
  if (priv.length) facts.append(h("div", { class: "fact priv" }, h("span", { class: "k" }, "!"), h("div", {}, h("b", {}, "Personal data found and kept out of the document: "), priv.join(", "), keyOn() ? ". AI only sees it masked." : ".")));
  for (const s of u.suggest || []) facts.append(h("div", { class: "fact sugg" }, h("span", { class: "k" }, "+"), h("div", {}, h("b", {}, "Could add: "), h("span", { "data-raw": !!(u.by) }, s))));
  m.append(facts);
  if (p.current && !S.editing) {
    const rows = (u.questions || []).map((q) => { const a = (p.answers || {})[q.id]; return a ? h("div", {}, h("span", { class: "muted", "data-raw": !!(u.by) }, q.question), h("b", { "data-raw": !!(u.by) || ![].concat(a).every((o) => q.options.includes(o)) }, Array.isArray(a) ? a.join(", ") : a)) : null; }).filter(Boolean);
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
  const note = h("textarea", { class: "field", rows: 2, placeholder: "Anything else? A section you need, what to stress, what to leave out." });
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
  const dd = u.doc || {};
  const fmt = h("select", { title: "Format" }, S.info.formats.map((f) => h("option", { value: f.key }, `${f.label.en} · ${f.label.zh}`)));
  fmt.value = req.format || dd.format || "learning";
  const lang = h("select", { title: "Language" }, S.info.langs.map((l) => h("option", { value: l.key }, l.label)));
  lang.value = req.lang || dd.lang || "en";
  const look = h("select", { title: "Look" }, h("option", { value: "" }, "Format's own look"), S.info.packs.map((p) => h("option", { value: p.name }, p.name)));
  look.value = req.pack || "";
  const asksFormat = (u.questions || []).some((q) => q.options.filter((o) => S.info.formats.some((f) => f.label.en === o || f.label.zh === o)).length >= 2);
  const btn = h("button", { class: "btn accent lg", onclick: () => buildDoc(btn, asksFormat ? null : fmt.value, lang.value, look.value) }, ic("wand"), S.p.current ? "Rebuild the document" : "Write the document");
  btn.disabled = running();
  return h("div", { class: "answers-bar" },
    asksFormat ? null : [h("span", { class: "small muted" }, "Format"), fmt],
    h("span", { class: "small muted" }, "Language"), lang, h("span", { class: "small muted" }, "Look"), look, h("span", { class: "sp" }),
    S.editing ? h("button", { class: "btn ghost", onclick: () => { S.editing = false; S.answers = null; render(); } }, "Cancel") : null, btn);
}

async function buildDoc(btn, format, lang, pack) {
  try {
    btn.disabled = true;
    const r = await api(`/api/doc/projects/${S.pid}/build`, { body: { answers: S.answers || {}, format, lang, pack: pack || "" } });
    S.editing = false;
    S.p = await api(`/api/doc/projects/${S.pid}`);
    watch(r.job, "build");
  } catch (e) { toast(e.message, true); btn.disabled = false; }
}

function likeCard(x) {
  const r = x.report, list = (t, xs, open) => xs.length ? h("details", { open }, h("summary", {}, `${t} (${xs.length})`), h("ul", { "data-raw": true }, xs.map((y) => h("li", {}, y)))) : null;
  return h("div", { class: "result" }, h("div", { class: "rb", style: "display:block" }, h("b", { "data-raw": !!S.p.title }, S.p.title || "Your document"), " ", h("span", { class: "badge " + (r.ok ? "good" : "bad") }, r.ok ? "checked" : "look at the points below"),
    h("div", { class: "small muted" }, `In the format of ${x.sample}. Read ${r.lines} lines: ${Object.entries(r.collected).map(([k, n]) => `${n} ${k}`).join(", ")}.`),
    h("a", { class: "btn accent sm", style: "margin:8px 0;display:inline-block", href: `/api/doc/projects/${S.pid}/like/${x.id}.docx`, download: `${(S.p.title || "document").slice(0, 60)}.docx` }, "Download Word"),
    r.cut ? h("div", { class: "note warn" }, r.cut) : null,
    list("Left out of the document", r.missed, true), list("Old words still in it", r.leftovers, true), list("待确认 / to confirm", r.confirm, true), list("Ask", r.asks.map((a) => a.ask + (a.who ? ` (${a.who})` : "")), true),
    list("Taken off: not in your files", r.dropped.map((d) => `${d.text}: ${d.why}`), false), list("Kept from the sample's header and footer", r.frame, false),
    r.pictures ? h("div", { class: "small muted" }, `${r.pictures} picture(s) of the sample were not carried over.`) : null));
}

function resultCard() {
  const cur = S.p.versions.find((x) => x.id === S.p.current) || {};
  const vid = S.p.current;
  const n = Math.min(4, cur.pages || 1);
  return h("div", { class: "result" },
    h("div", { class: "strip doc", onclick: () => go("doc") }, Array.from({ length: n }, (_, i) => h("img", { src: `/api/doc/versions/${vid}/page/${i + 1}.png`, loading: "lazy", alt: "" }))),
    h("div", { class: "rb" }, h("b", { "data-raw": !!S.p.title }, S.p.title || "Your document"),
      cur.score !== undefined ? h("span", { class: "badge " + (cur.fails ? "bad" : "good") }, cur.fails ? `${cur.fails} to fix` : `score ${cur.score}`) : null,
      cur.pages ? h("span", { class: "small muted" }, `${cur.pages} page(s)`) : null,
      h("span", { style: "flex:1" }),
      h("a", { class: "btn sm", href: `/api/doc/versions/${vid}/file/doc.docx`, download: "" }, ic("file"), "Word"),
      h("a", { class: "btn sm", href: `/api/doc/versions/${vid}/file/doc.pdf`, download: "" }, ic("file"), "PDF"),
      h("button", { class: "btn primary sm", onclick: () => go("doc") }, "Open the document", ic("right"))));
}

function changeBox() {
  const ta = h("textarea", { rows: 1, placeholder: "Ask for a change: shorter, a table of next steps, more about the assessments, write it in Chinese..." });
  const send = async () => {
    if (!ta.value.trim()) return;
    try { const r = await api(`/api/doc/versions/${S.p.current}/revise`, { body: { instruction: ta.value } }); ta.value = ""; watch(r.job, "revise"); }
    catch (e) { toast(e.message, true); }
  };
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });
  ta.addEventListener("input", () => { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 200) + "px"; });
  return h("div", { class: "composer" }, ta, h("div", { class: "bar" },
    h("span", { class: "small muted" }, keyOn() ? "Enter to send. The model rewrites, the studio checks every figure again." : "Changes in words need a model key: any works (colleagues use ASCEND_API_KEY, the Ascend Model Plaza). Rebuilding with another format, language or look works without one."),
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
    S.p = await api(`/api/doc/projects/${pid}`);
    if (kind === "understand") { S.answers = null; S.editing = !!S.p.current; if (S.tab !== "chat") go("chat"); else render(); }
    else if (j.result && j.result.version) { S.ver = null; S.editing = false; if (S.tab !== "doc") go("doc"); else render(); }
    else render();
    paintTop(); loadRecent();
  };
  S.poll = setInterval(tick, 700);
  tick();
  render();
  setTimeout(() => { const v = $("#view"); if (S.tab === "chat") v.scrollTop = v.scrollHeight; }, 60);
}

function progress() {
  const j = S.job || { stages: [] };
  const secs = Math.max(0, Math.round(Date.now() / 1000 - (j.created || Date.now() / 1000)));
  const titles = { understand: "Reading your request and files", build: "Writing your document", revise: "Making the change", render: "Changing the look", panel: "The panel is reviewing" };
  const subs = { understand: keyOn() ? "One look at everything, then only the questions that change the document." : "Reading the files with rules.",
                 build: keyOn() ? "AI writes, the studio checks every figure and personal identifier, then lays out Word and PDF." : "Sorting your files into the sections, checking, laying out Word and PDF.",
                 revise: "AI rewrites; every figure is checked again.", render: "Same words, another look.",
                 panel: keyOn() ? "AI reads it as its readers would: a score, their questions, the fixes." : "Scoring with rules." };
  return h("div", { class: "prog", id: "prog" },
    h("div", { class: "prog-h" }, h("h3", {}, j.status === "error" ? "Stopped" : titles[j.kind] || "Working"),
      j.status === "running" ? h("span", { class: "thinking" }, h("i"), h("i"), h("i")) : null,
      h("span", { class: "elapsed" }, `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`)),
    h("div", { class: "small muted" }, j.status === "error" ? "Something stopped it. The message below says what." : subs[j.kind] || ""),
    h("ol", { class: "stages" }, (j.stages || []).map((s) => h("li", { class: s.state },
      h("span", { class: "ic" }), h("span", { class: "lb" }, s.label), h("span", { class: "ms" }, s.ms ? `${(s.ms / 1000).toFixed(1)} s` : ""),
      s.detail ? h("span", { class: "dt" }, s.detail) : null))));
}

/* ---------------------------------------------------------------- the document */

function vDoc() {
  if (running(["build", "revise", "render"])) return h("div", { class: "page" }, progress());
  if (!S.p.current) return h("div", { class: "page" }, h("div", { class: "empty" }, h("h2", {}, "No document yet"),
    h("p", {}, "Answer the questions in the conversation and write it."), h("button", { class: "btn primary", onclick: () => go("chat") }, "Go to the conversation")));
  const host = h("div", { class: "docview" }, h("div", { class: "empty", style: "grid-column:1/-1" }, "Loading"));
  const vid = S.ver && S.p.versions.some((x) => x.id === S.ver.id) ? S.ver.id : S.p.current;
  if (S.ver && S.ver.id === vid) { paintDoc(host); return host; }
  api(`/api/doc/versions/${vid}`).then((d) => { S.ver = d; paintDoc(host); }).catch((e) => toast(e.message, true));
  return host;
}

const VERDICT = { pass: ["good", "Pass"], "pass with conditions": ["warn", "Pass with conditions"], "not yet": ["bad", "Not yet"] };

function paintDoc(host) {
  const d = S.ver;
  const pages = h("div", { class: "pages" }, Array.from({ length: d.pages || 0 }, (_, i) => h("div", { class: "pg" }, lazyImg(`/api/doc/versions/${d.id}/page/${i + 1}.png`, `Page ${i + 1}`), h("i", {}, String(i + 1)))),
    d.page_count > d.pages ? h("div", { class: "small muted" }, `${d.page_count - d.pages} more page(s) in the PDF`) : null);
  const issues = (d.issues || []).filter((x) => x.severity !== "info");
  const looks = h("div", { class: "looks" }, S.info.packs.map((p) => h("button", { class: "look" + (d.pack === p.name ? " on" : ""), title: p.label,
    onclick: () => { if (p.name !== d.pack) api(`/api/doc/versions/${d.id}/render`, { body: { pack: p.name } }).then((r) => watch(r.job, "render")).catch((e) => toast(e.message, true)); } }, swatch(p), p.name)));
  fill(host, pages, h("aside", { class: "insp" },
    h("div", { class: "sec" }, h("div", { class: "score" }, h("b", {}, String(d.score ?? "-")), h("span", { class: "muted small" }, "/ 100 governance"),
      h("span", { style: "margin-left:auto", class: "badge " + (d.fails ? "bad" : "good") }, d.fails ? `${d.fails} fail(s): draft` : "ready")),
      h("div", { class: "small muted" }, `${fmtLabel(d.format, d.lang)} · ${d.lang === "zh" ? "中文" : "English"} · ${d.page_count || d.pages} page(s) · v${d.rev || 1}`)),
    h("div", { class: "sec" }, h("h3", {}, "Download"), h("div", { class: "dls" },
      d.files.includes("doc.docx") ? h("a", { class: "btn sm", href: `/api/doc/versions/${d.id}/file/doc.docx`, download: "" }, ic("file"), "Word") : null,
      d.files.includes("doc.pdf") ? h("a", { class: "btn sm", href: `/api/doc/versions/${d.id}/file/doc.pdf`, download: "" }, ic("file"), "PDF") : null)),
    panelSec(d),
    h("div", { class: "sec" }, h("h3", {}, "Sections"), h("ol", { class: "outline" }, d.outline.map((t) => h("li", { "data-raw": !!t }, t || "(untitled)")))),
    issues.length ? h("div", { class: "sec" }, h("h3", {}, "Checks"), h("div", { class: "issues" }, issues.slice(0, 12).map((x) => h("div", { class: x.severity }, x.msg)))) : null,
    (d.gaps || []).length ? h("div", { class: "sec" }, h("h3", {}, "Not in your files"), h("ul", { class: "gaps", "data-raw": true }, d.gaps.map((g) => h("li", {}, g)))) : null,
    h("div", { class: "sec" }, h("h3", {}, "Look"), looks),
    h("div", { class: "sec" }, h("h3", {}, "Change it"), changeBox()),
    S.p.versions.length > 1 ? h("div", { class: "sec" }, h("h3", {}, "Versions"), h("div", { class: "versions" }, [...S.p.versions].reverse().map((v) =>
      h("button", { class: v.id === d.id ? "on" : "", onclick: () => api(`/api/doc/versions/${v.id}`).then((x) => { S.ver = x; render(); }) },
        `v${v.rev} · ${v.label || ""} · ${v.score ?? "-"}`)))) : null));
}

function panelSec(d) {
  const r = d.panel;
  const run = () => api(`/api/doc/versions/${d.id}/panel`, { body: {} }).then((x) => watch(x.job, "panel")).catch((e) => toast(e.message, true));
  if (running(["panel"])) return h("div", { class: "sec" }, h("h3", {}, ic("panel"), "Review panel"), progress());
  if (!r) return h("div", { class: "sec" }, h("h3", {}, ic("panel"), "Review panel"),
    h("div", { class: "small muted", style: "margin-bottom:10px" }, "A hard read before you send it: a score out of 100, the questions its readers would ask, and the fixes."),
    h("button", { class: "btn", style: "width:100%", onclick: run }, ic("panel"), "Run the panel"));
  const [cls, label] = VERDICT[r.verdict] || VERDICT["not yet"];
  return h("div", { class: "sec" }, h("h3", {}, ic("panel"), "Review panel", h("button", { class: "btn ghost sm", style: "margin-left:auto", onclick: run }, "Again")),
    h("div", { class: "score" }, h("b", {}, String(r.score)), h("span", { class: "muted small" }, "/ 100"), h("span", { style: "margin-left:auto", class: "badge " + cls }, label)),
    h("div", { class: "crit" }, (r.criteria || []).map((c) => h("div", { title: c.why, "data-raw": r.by !== "rules" }, h("span", { "data-ui": true }, c.name),
      h("i", {}, h("u", { style: `width:${c.score * 20}%`, class: c.score <= 2 ? "lo" : c.score >= 4 ? "hi" : "" })), h("b", {}, `${c.score}/5`)))),
    h("button", { class: "btn", style: "width:100%;margin-top:12px", onclick: openReview }, `${(r.questions || []).length} questions, ${(r.fixes || []).length} fixes`, ic("right")),
    h("div", { class: "hint" }, r.by === "model" ? `By ${r.model || "AI"}.` : "By rules (no model key): a rough read."));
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
  const apply = h("button", { class: "btn accent", disabled: !keyOn(), title: keyOn() ? "" : "Needs a model key (any; colleagues use ASCEND_API_KEY)", onclick: async () => {
    try { const x = await api(`/api/doc/versions/${d.id}/panel/fix`, { body: { picks: [...picks] } }); close(); watch(x.job, "revise"); }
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
        return h("label", {}, cb, h("div", {}, h("b", {}, f.slide ? `Section ${f.slide}` : "Whole document"), f.problem ? h("span", { class: "muted", "data-raw": r.by !== "rules" }, ` ${f.problem}`) : null, h("div", { "data-raw": r.by !== "rules" }, f.fix)));
      })), h("div", { class: "dr-f" }, h("span", { class: "small muted" }, keyOn() ? "AI rewrites with these fixes; every figure is checked again." : "Applying fixes needs a model key: any works (colleagues use ASCEND_API_KEY)."), apply)] : null));
  document.body.append(scrim, dr);
}

boot().catch((e) => { document.body.prepend(h("div", { class: "note bad" }, `Doc Studio could not start: ${e.message}`)); });
