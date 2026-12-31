/* The one page of the studio: say what you need, see the plan, get the file, change it by clicking or by words.
   No framework, no build. Projects hold papers, memory, talks and results; a talk outside a project has a shelf of its own. */
"use strict";
const $ = (s, r) => (r || document).querySelector(s);
const S = { home: null, v: null, lang: window.dsShell.lang(), draft: { text: "", make: "", files: [], kind: "" }, poll: null, open: {} };
addEventListener("ds-lang", (e) => { S.lang = e.detail; route(); });
const L = (zh, en) => (S.lang === "en" ? en : zh);
// What the server says while it works, in the language of the page: [pattern, Chinese, English]
const STEPS = [
  [/^(?:looking at the columns|把数据表放进本机数据库)$/, "看数据表有哪些列", "looking at the columns"], [/^asking: (.*)/, "查：$1", "asking: $1"],
  [/^reading (?:part )?(\d+).*$/, "读资料", "reading the papers"], [/^read (\d+) of (\d+) parts$/, "读完 $1 / $2 段", "read $1 of $2 parts"],
  [/^(?:planning the pages|想好每页讲什么)$/, "想好每页讲什么", "planning the pages"], [/^wrote (\d+) of (\d+) pages.*$/, "写好 $1 / $2 页", "wrote $1 of $2 pages"], [/^写好 (\d+) \/ (\d+) 页$/, "写好 $1 / $2 页", "wrote $1 of $2 pages"],
  [/^(\d+) page\(s\) to put right$/, "改 $1 页", "$1 pages to put right"], [/^(?:building|画预览图)$/, "做文件、画预览", "building the file"], [/^wrote sheet (.*)$/, "写好表「$1」", "wrote sheet $1"], [/^sheet (.*?): (\d+) thing.*$/, "表「$1」改 $2 处", "sheet $1: $2 things to put right"],
  [/^(?:writing|写文档)$|is writing$/, "写文档", "writing"], [/^checking again.*|^repair round.*/, "再核对一遍", "checking again"], [/^(\d+) blocks$/, "写好了，核对数字", "written, checking the figures"], [/is making the change$/, "正在改", "making the change"],
  [/^every figure traced.*/, "数字都核对过了", "every figure traced"], [/^(?:排版、检查|laying out and checking)$/, "排版、检查", "laying out and checking"], [/^(?:改不合适的页|repairing pages)$/, "改不合适的页", "repairing pages"],
];
// Everything else the server says (results, errors) is Chinese; an English page reads it from say.js.
const english = (t) => (S.lang === "en" && /[\u3400-\u9fff]/.test(t || "") ? window.dsSay.reduce((x, [re, en]) => x.replace(new RegExp(re, "g"), en), t).trim() : t);
const tell = (t) => { for (const [re, zh, en] of STEPS) if (re.test(t || "")) return t.replace(re, L(zh, en)); return english(t); };

function h(tag, a, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(a || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) n[k] = v; else if (k === "value") n.value = v; else if (k === "html") n.innerHTML = v; else n.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat(5)) if (k != null && k !== false) n.append(k.nodeType ? k : document.createTextNode(k));
  return n;
}
const P = (d) => `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const ICON = { plus: P('<path d="M8 3v10M3 8h10"/>'), send: P('<path d="M8 13V3M3.5 7.5L8 3l4.5 4.5"/>'), clip: P('<path d="M12.5 7.5l-5 5a3 3 0 01-4.2-4.2l5.4-5.4a2 2 0 012.9 2.9L6.4 11a1 1 0 01-1.4-1.4l4.6-4.6"/>'),
  folder: P('<path d="M2 4.5A1.5 1.5 0 013.5 3h3L8 4.5h4.5A1.5 1.5 0 0114 6v5.5a1.5 1.5 0 01-1.5 1.5h-9A1.5 1.5 0 012 11.5z"/>'), chat: P('<path d="M2.5 4.5a1.5 1.5 0 011.5-1.5h8a1.5 1.5 0 011.5 1.5v5a1.5 1.5 0 01-1.5 1.5H7l-3 2.5V11a1.5 1.5 0 01-1.5-1.5z"/>'),
  grid: P('<rect x="2.5" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="9" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="2.5" y="9" width="4.5" height="4.5" rx="1"/><rect x="9" y="9" width="4.5" height="4.5" rx="1"/>'), book: P('<path d="M3 3h4a1.5 1.5 0 011 .5A1.5 1.5 0 019 3h4v9.5H9a1 1 0 00-1 .8 1 1 0 00-1-.8H3z"/><path d="M8 3.5v9.5"/>'),
  plug: P('<path d="M6 2v3M10 2v3M4 5h8v2.5a4 4 0 01-8 0zM8 11.5V14"/>'), brain: P('<path d="M8 2.5v11M8 4a2 2 0 00-3.7 1A2.2 2.2 0 003 9a2.3 2.3 0 002 3.4A2 2 0 008 12M8 4a2 2 0 013.7 1A2.2 2.2 0 0113 9a2.3 2.3 0 01-2 3.4A2 2 0 018 12"/>'), file: P('<path d="M4 1.5h5l3 3v10H4z"/><path d="M9 1.5v3h3"/>'), x: P('<path d="M4 4l8 8M12 4l-8 8"/>'), more: P('<path d="M3.5 8h.01M8 8h.01M12.5 8h.01"/>'), gear: P('<circle cx="8" cy="8" r="2"/><path d="M8 1.8v2M8 12.2v2M1.8 8h2M12.2 8h2M3.6 3.6L5 5M11 11l1.4 1.4M3.6 12.4L5 11M11 5l1.4-1.4"/>') };
const ic = (n) => h("span", { html: ICON[n], style: "display:inline-flex" });
const MAKES = () => ({ "": L("自动判断", "Auto"), deck: L("胶片", "Slides"), doc: L("文档", "Document"), sheet: L("表格", "Workbook"), app: L("应用", "App"), poster: L("海报", "Poster"), film: L("短片", "Film") });
const inLang = (x, key) => (S.lang === "en" ? (x[key + "_en"] || x[key]) : (x[key + "_zh"] || x[key]));
const cardSay = (x) => inLang(x, "say"), cardAbout = (x) => inLang(x, "about") || cardSay(x);
async function openHand(pid, cid, rid) {
  try { sessionStorage.setItem("ds-edit-chat", JSON.stringify({ pid, cid: cid || "" })); } catch (e) { /* private window */ }
  const m = await api("/api/edit/run", "POST", { pid, cid: cid || "", rid });
  location.href = "/edit/#/" + m.id;
}
async function editFile(pid, cid, f) {
  try { sessionStorage.setItem("ds-edit-chat", JSON.stringify({ pid, cid: cid || "" })); } catch (e) { /* private window */ }
  const blob = await fetch(`/api/same/projects/${pid}/files/${f.id}`).then((r) => { if (!r.ok) throw new Error(L("打不开这份资料", "This paper does not open")); return r.blob(); });
  const r = await fetch(`/api/edit?filename=${encodeURIComponent(f.name)}`, { method: "POST", body: blob });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error((j.detail && j.detail.error) || j.error || L("这种文件还不能直接改", "This kind of file cannot be edited here yet"));
  location.href = "/edit/#/" + j.id;
}
function goWord(text) {
  const t = (text || "").trim(), low = t.toLowerCase();
  const hit = [
    [/^(知识|打开知识|knowledge)$/i, () => { location.href = "/knowledge/"; }],
    [/^(用量|usage)$/i, () => go("#/usage")],
    [/^(打开文件直接改|打开文件|open and change a file|edit a file)$/i, () => { location.href = "/edit/"; }],
    [/^(做海报|海报|make a poster|poster)$/i, () => { location.href = "/media/"; }],
    [/^(改表格|表格|edit workbook|workbook)$/i, () => { location.href = "/doc/workbook/"; }],
    [/^(示例和教程|examples and guide)$/i, () => go("#/play")],
    [/^(记忆地图|memory map)$/i, () => { location.href = "/memory/"; }],
    [/^(技能|skills)$/i, () => go("#/skills")],
    [/^(连接|connections)$/i, () => go("#/connect")],
  ].find(([re]) => re.test(t) || re.test(low));
  if (!hit) return false;
  hit[1]();
  return true;
}

async function api(path, method, body, raw) {
  let r;
  try { r = await fetch(path, { method: method || "GET", headers: body && !raw ? { "Content-Type": "application/json" } : {}, body: body ? (raw ? body : JSON.stringify(body)) : undefined }); }
  catch (e) { throw new Error(L("连不上本机的程序，请看窗口是不是关了", "The program on this computer does not answer. Is its window closed?")); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error((S.lang !== "en" && j.zh) || tell(j.error || (j.detail && (j.detail.error || (j.detail[0] && j.detail[0].msg) || (typeof j.detail === "string" && j.detail)))) || `${L("出错了", "Something went wrong")} (${r.status})`);
  return j;
}
const W = (p, m, b) => api("/api/work" + p, m, b);
function toast(t, bad) { document.querySelectorAll(".toast2").forEach((x) => x.remove()); const n = h("div", { class: "toast2" + (bad ? " bad" : ""), role: bad ? "alert" : "status" }, t); document.body.append(n); setTimeout(() => n.remove(), bad ? 9000 : 3500); }
const fail = (e) => toast(e.message || String(e), true);
const act = (fn) => async (e) => { const b = e && e.currentTarget; if (b) b.disabled = true; try { await fn(e); } catch (x) { fail(x); } finally { if (b) b.disabled = false; } };
const size = (n) => (n > 1e9 ? (n / 1e9).toFixed(1) + " GB" : n > 1e6 ? (n / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1e3)) + " KB");
const day = (t) => { const d = new Date(t * 1000), n = new Date(); return d.toDateString() === n.toDateString() ? d.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" }) : d.toLocaleDateString(S.lang === "en" ? "en-GB" : "zh-CN", { month: "short", day: "numeric" }); };
const runUrl = (pid, rid, what) => `/api/same/projects/${pid}/runs/${rid}/${what}`;
const pageJpg = (pid, r, n) => runUrl(pid, r.id, `p${String(n).padStart(2, "0")}.jpg`);
const go = (x) => { location.hash = x; };
const customTabs = (on) => h("div", { class: "tabs2", role: "tablist", style: "margin-top:0" }, [["skills", L("技能", "Skills")], ["memory", L("记忆", "Memory")], ["learn", L("学习包", "Learning pack")], ["connect", L("连接", "Connections")]].map(([k, t]) => h("button", { role: "tab", "aria-selected": k === on, class: k === on ? "on" : null, onclick: () => go("#/" + k) }, t)));
function modal(title, ...kids) { const box = h("div", { role: "dialog", "aria-label": title }, h("div", { class: "rh", style: "display:flex;align-items:center" }, h("h2", {}, title), h("span", { style: "flex:1" }), h("button", { class: "mini", "aria-label": L("关闭", "Close"), "data-guide": "close", html: ICON.x, onclick: () => m.remove() })), ...kids); const m = h("div", { class: "modal", onclick: (e) => { if (e.target === m) m.remove(); } }, box); document.body.append(m); return m; }
document.addEventListener("keydown", (e) => { if (e.key !== "Escape") return; const m = [...document.querySelectorAll(".modal")].pop(); if (m) m.remove(); else if ($(".viewer")) closeViewer(); });
function drops(el, send) {
  el.ondragover = (e) => { e.preventDefault(); el.classList.add("over"); };
  el.ondragleave = (e) => { if (!el.contains(e.relatedTarget)) el.classList.remove("over"); };
  el.ondrop = (e) => { e.preventDefault(); el.classList.remove("over"); if (e.dataTransfer.files.length) send([...e.dataTransfer.files]); };
}
function pickFiles(send, accept) { const i = $("#pick"); i.accept = accept || ""; i.onchange = () => { const f = [...i.files]; i.value = ""; if (f.length) send(f); }; i.click(); }

/* ---------------------------------------------------------------- side bar */
function side() {
  const H = S.home, at = location.hash, on = (x) => (at === x || (x !== "#/" && at.startsWith(x)) ? "on" : null);
  const talk = (c, sub) => h("a", { href: `#/c/${c.pid}/${c.id}`, class: on(`#/c/${c.pid}/${c.id}`), title: c.title }, sub ? null : ic("chat"), h("span", {}, c.title));
  const project = (p) => { const mine = H.chats.filter((c) => c.pid === p.id), open = S.open[p.id] ?? at.includes(p.id);
    return h("div", {}, h("a", { href: `#/p/${p.id}`, class: on(`#/p/${p.id}`), title: p.name, onclick: () => { S.open[p.id] = true; } }, ic("folder"), h("span", {}, p.name)), open ? h("div", { class: "sub" }, mine.slice(0, 8).map((c) => talk(c, true))) : null); };
  const loose = H.chats.filter((c) => !c.project).slice(0, 30);
  $("#side").replaceChildren(h("a", { class: "brand", href: "#/" }, h("span", { class: "brand-mark" }), h("b", {}, "Deck Studio")), window.dsShell.nav(),
    h("div", { class: "tree" }, h("div", { class: "side-h" }, L("项目", "Projects"), window.dsGuide.hint("project"), h("button", { class: "mini", title: L("新建项目", "New project"), "aria-label": L("新建项目", "New project"), html: ICON.plus, onclick: newProject })),
      H.projects.slice(0, 12).map(project), H.projects.length ? null : h("div", { class: "small muted", style: "padding:2px 10px 8px" }, L("同一件事的资料、对话和记忆放在一个项目里", "One place for the papers, talks and memory of one matter")),
      loose.length ? h("div", { class: "side-h" }, L("其他对话", "Other chats")) : null, loose.map((c) => talk(c))),
    h("div", { class: "side-foot" }, window.dsShell.foot()));
}
function newProject() {
  const n = h("input", { class: "field", maxlength: 80, placeholder: L("例如：示例港口 智算项目", "e.g. Harbour AI project") }), a = h("textarea", { class: "field", rows: 3, maxlength: 600, placeholder: L("一句话：这个项目是什么、做给谁", "One line: what it is and who it is for") });
  const m = modal(L("新建项目", "New project"), h("label", {}, L("名字", "Name"), n), h("label", {}, L("是什么（可以不写）", "About (optional)"), a), h("div", {}, h("button", { class: "btn primary", onclick: act(async () => { const { pid } = await W("/projects", "POST", { name: n.value, about: a.value }); m.remove(); await load(); go(`#/p/${pid}`); }) }, L("建好", "Create"))));
  n.focus();
}
async function load() { S.home = await W(""); side(); }

/* ---------------------------------------------------------------- uploading */
function put(pid, f, say) {
  return new Promise((ok, no) => {
    const x = new XMLHttpRequest();
    x.open("POST", `/api/same/projects/${pid}/files?filename=${encodeURIComponent(f.name)}`);
    x.upload.onprogress = (e) => say(e.loaded / e.total < 1 ? Math.round((e.loaded / e.total) * 100) + "%" : L("正在读", "reading"));
    x.onload = () => { let j = {}; try { j = JSON.parse(x.responseText); } catch (e) {} x.status < 300 ? ok(j) : no(new Error(tell((j.detail && j.detail.error) || j.error) || L("没有读成", "could not be read"))); };
    x.onerror = () => no(new Error(L("没有传成，请再试一次", "Upload failed, try again")));
    x.send(f);
  });
}
const next = (kind) => ({ film: L("继续说：第 2 句改成「…」；加一句：…；竖版；深色；换成钢琴", "Go on: line 2 to \"...\"; add a line: ...; vertical; dark; piano"), poster: L("继续说：标题改成「…」；换成蓝色；手机尺寸；做成会动的", "Go on: title: ...; make it blue; phone size; make it move"), sheet: L("继续说：只看外包；加一页按项目；再做一份汇报胶片", "Go on: only contractors; add a page by project; also as slides"), doc: L("继续说：写短一点；加上风险；再做一份胶片", "Go on: shorter; add the risks; also as slides"), app: L("继续说：加一个按部门筛选；再做一份 Word", "Go on: add a filter by team; also as a Word file") }[kind] || L("继续说：第 3 页换成条形图；写短一点；再做一份 Word", "Go on: page 3 as bars; shorter; also as a Word file"));
/** The box to type in. ctx: {pid, cid} of an open talk, or {pid} of a project, or nothing: then a talk is made with the first file or word. */
function composer(ctx, big) {
  const d = S.draft, chips = h("div", { class: "files" });
  const ta = h("textarea", { rows: big ? 3 : 1, "data-guide": "say-box", "aria-label": L("要做什么", "What to make"), placeholder: big ? L("说要做什么，随便写。例：@销售 这周风险；转正答辩胶片；照着这份做我的", "Say what you need. e.g. @sales this week's risks; probation deck; make mine like this file") : next(ctx.kind),
    oninput: () => { d.text = ta.value; grow(); }, onkeydown: (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } }, onpaste: (e) => { const f = [...(e.clipboardData.files || [])]; if (f.length) { e.preventDefault(); add(f); } } });
  ta.value = d.text;
  const grow = () => { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 260) + "px"; };
  setTimeout(grow);
  const where = async () => {
    const rest = ((d.text || "").match(/@(.+)/) || [])[1] || "";
    const hit = rest && ((S.home && S.home.projects) || []).slice().sort((a, b) => b.name.length - a.name.length).find((p) => { const n = p.name.toLowerCase(), r = rest.toLowerCase(); return r === n || r.startsWith(n) && " \t,，:：?？!！".includes(r[n.length] || ""); });
    if (hit && hit.id !== ctx.pid) { ctx.pid = hit.id; delete ctx.cid; }
    if (!ctx.cid) Object.assign(ctx, await W("/chats" + (ctx.pid ? `?pid=${ctx.pid}` : ""), "POST"));
    return ctx;
  };
  const paint = () => chips.replaceChildren(...d.files.map((f) => h("span", { class: "fchip" + (f.bad ? " bad" : ""), title: f.bad || f.name }, ic("file"), h("span", {}, f.name), h("i", {}, f.bad ? L("没读成", "failed") : f.state || ""), h("button", { "aria-label": L("去掉", "Remove"), onclick: act(async () => { d.files = d.files.filter((x) => x !== f); paint(); if (f.ids) for (const i of f.ids) await api(`/api/same/projects/${ctx.pid}/files/${i}`, "DELETE"); }) }, "×"))));
  let chain = Promise.resolve();
  function add(list) {
    for (const f of list) {
      const x = { name: f.name, state: "0%" };
      d.files.push(x); paint();
      chain = chain.then(async () => { try { const c = await where(); const got = await put(c.pid, f, (s) => { x.state = s; paint(); }); x.ids = got.added.map((a) => a.id); x.state = ""; if (got.skipped.length) toast(got.skipped.join("；"), true); } catch (e) { x.bad = e.message; toast(e.message, true); } paint(); });
    }
  }
  const make = h("select", { class: "field pick", "data-guide": "make", "aria-label": L("做成什么", "Make"), onchange: () => { d.make = make.value; } }, Object.entries(MAKES()).map(([k, t]) => h("option", { value: k }, t)));
  make.value = d.make;
  const modelPick = h("select", { class: "field pick", "data-guide": "model-pick", "aria-label": L("写内容用哪个模型", "The model that writes"), hidden: true });
  if (S.home && S.home.ai && S.home.ai.ready) api("/api/providers").then((p) => {
    const x = (p.providers || []).find((q) => q.kind === (p.active || "ascend")) || (p.providers || [])[0];
    const chats = ((x && (x.found || x.models)) || []).filter((m) => !m.type || m.type === "chat");
    if (!chats.length) return;
    modelPick.hidden = false;
    modelPick.replaceChildren(h("option", { value: "" }, L("自动挑选", "Choose for me")), ...chats.map((m) => h("option", { value: m.id }, m.id)));
    modelPick.value = x.picked === "hand" ? (x.model || "") : "";
    modelPick.onchange = () => api("/api/providers/" + (x.kind || "ascend") + "/pick", "POST", { model: modelPick.value }).catch(fail);
  }).catch(() => {});
  const btn = h("button", { class: "send", "data-guide": "send", "aria-label": L("发送", "Send"), html: ICON.send, onclick: () => send() });
  async function send() {
    d.text = ta.value;
    if (btn.disabled || (!d.text.trim() && !d.files.length)) return ta.focus();
    if (!d.files.length && goWord(d.text)) { S.draft = { text: "", make: "", files: [], kind: "" }; return; }
    btn.disabled = true;
    try {
      await chain;
      const c = await where(), name = { deck: "胶片", doc: "Word 文档", sheet: "Excel 表格", app: "数据应用", poster: "海报", film: "短片" }[d.make], text = d.text.trim();
      await W(`/projects/${c.pid}/chats/${c.cid}/say`, "POST", { text: name && text && !text.includes(name) ? `${text}${text ? "，" : ""}做成${name}` : text, files: d.files.flatMap((f) => f.ids || []), kind: d.kind || "" });
      S.draft = { text: "", make: "", files: [], kind: "" };
      await load();
      if (location.hash === `#/c/${c.pid}/${c.cid}`) await talk(c.pid, c.cid); else go(`#/c/${c.pid}/${c.cid}`);
    } catch (e) { btn.disabled = false; fail(e); }
  }
  const box = h("div", { class: "composer2" }, chips, ta, h("div", { class: "bar" },
    h("button", { class: "btn ghost sm", onclick: () => pickFiles(add) }, ic("clip"), L("资料", "Files")),
    h("button", { class: "btn ghost sm", title: L("从连接里拿", "From a connection"), "aria-label": L("从连接里拿", "From a connection"), onclick: act(async () => fromConnector(async (tk) => { const c = await where(); const got = await W(`/projects/${c.pid}/take`, "POST", { token: tk.token }); d.files.push({ name: tk.filename, ids: got.added.map((a) => a.id) }); paint(); })) }, ic("plug")),
    h("span", { class: "sp" }), big ? make : null, modelPick, btn));
  drops(box, add); paint();
  box.focusIn = () => ta.focus(); box.setText = (t) => { ta.value = d.text = t; grow(); ta.focus(); };
  return box;
}

/* ---------------------------------------------------------------- pages */
function show(...kids) { $("#main").replaceChildren(...kids.flat().filter(Boolean)); $("#main").scrollTop = 0; }
const keysHome = () => { const n = h("div", { class: "home-keys" }); api("/api/providers").then((p) => { n.replaceChildren(keyCard(p, { home: true, compact: true })); if (!S.home.ai.ready && !S.draft.text) n.querySelector("input")?.focus({ preventScroll: true }); }).catch(fail); return n; };      // connect.js

/** One example of every kind first. Every card is in the language of the page. */
function examples(all) {
  const want = S.lang === "en" ? "g-rollout" : "a-analysis";
  const lead = all.find((x) => x.id === want);
  const pool = lead ? [lead, ...all.filter((x) => x !== lead)] : all;
  const first = Object.keys(MAKES()).map((k) => pool.find((x) => x.make === k)).filter(Boolean);
  return [...first, ...pool.filter((x) => !first.includes(x))].slice(0, 6);
}
function home() {
  const typed = $("#main .hello") && $("#main .composer2 textarea");
  if (typed && typed.value) S.draft.text = typed.value;   // a second home paint must not wipe words already in the box
  const c = composer({}, true), H = S.home;
  show(h("div", { class: "wrap" }, h("div", { class: "hello" }, h("h1", {}, L("今天要做什么？", "What do you need today?")), h("p", {}, L("说一句，把资料拖进来。胶片、文档、表格、应用、海报、短片都在这里做。", "Say it in a line and drop your papers. Slides, documents, workbooks, apps, posters and films are all made here."))),
    c, window.dsGuide.welcome(),
    h("div", { class: "sect2" }, h("h2", {}, L("用示例试一次", "Try an example")), h("span", { class: "muted small" }, L("资料是虚构的，已经备好。点一下，再按发送", "Invented papers, ready to use. Click one, then send")), h("a", { class: "small", style: "margin-left:auto", href: "#/play" }, L("全部例子和教程", "All examples and the guide"))),
    h("div", { class: "cards3" }, examples(H.demos).map((x) => h("button", { class: "tile", "data-guide": "example", "data-id": x.id, onclick: act(async () => { const r = await W(`/demos/${x.id}`, "POST"); S.draft = { text: cardSay(x) || (S.lang === "en" ? r.say_en : r.say_zh) || r.say, make: "", files: x.files.map((n, i) => ({ name: n, ids: [r.files[i]] })) }; go(`#/c/${r.pid}/${r.cid}`); }) }, h("b", {}, inLang(x, "title")), h("p", {}, cardAbout(x)), h("div", { class: "foot" }, h("span", { class: "badge" }, MAKES()[x.make]), x.files.length ? h("span", { class: "badge" }, L(`${x.files.length} 份资料`, `${x.files.length} file${x.files.length > 1 ? "s" : ""}`)) : null)))),
    keysHome(),
    kindsBlock(H),
    H.chats.length ? [h("div", { class: "sect2" }, h("h2", {}, L("接着做", "Go on"))), h("div", { class: "rows2" }, H.chats.slice(0, 6).map((t) => h("a", { href: `#/c/${t.pid}/${t.id}` }, ic("chat"), h("div", { class: "g" }, t.title), t.project ? h("span", { class: "badge" }, t.project) : null, h("span", { class: "muted small" }, day(t.at)))))] : null));
  if (S.home.ai.ready) c.focusIn();
}
function kindsBlock(H) {
  const kinds = (H.kinds || []).filter((k) => k.class !== "style");
  const styles = (H.kinds || []).filter((k) => k.class === "style");
  const topics = H.topics || [];
  if (!kinds.length && !styles.length && !topics.length) return null;
  const tile = (k) => h("button", { class: "tile", onclick: act(async () => startKind(k)) }, h("b", {}, S.lang === "en" ? (k.en || k.id) : (k.zh || k.id)), h("p", {}, S.lang === "en" ? (k.topic || (k.class === "style" ? L("样子", "Look") : "")) : (((k.needs || []).slice(0, 3).join(" · ")) || k.topic || (k.class === "style" ? L("样子", "Look") : ""))), h("div", { class: "foot" }, h("span", { class: "badge" }, k.origin === "same" ? L("学会的", "Learned") : L("自带", "Built in")), k.class === "style" ? h("span", { class: "badge" }, L("样子", "Look")) : null, k.topic && S.lang !== "en" ? h("span", { class: "badge" }, k.topic) : null, k.pages ? h("span", { class: "badge" }, L(`${k.pages} 页`, `${k.pages} pages`)) : null));
  return [h("div", { class: "sect2" }, h("h2", {}, L("学会的类型和样子", "Learned types and looks")), h("span", { class: "muted small" }, L("照着样例做过的，可以再选。类型和样子分开。", "From samples you used. Types and looks stay separate."))),
    kinds.length ? h("div", { class: "cards3" }, kinds.slice(0, 8).map(tile)) : null,
    styles.length ? h("div", { class: "cards3", style: "margin-top:8px" }, styles.slice(0, 8).map(tile)) : null,
    topics.length ? h("p", { class: "small muted", style: "margin-top:8px" }, L("按题目：", "By topic: "), ...topics.slice(0, 8).map((t) => h("span", { class: "badge", style: "margin-right:6px" }, t.zh || t.slug))) : null];
}
async function startKind(k) {
  const n = await api(`/api/same/kinds/${k.id}/needs`).catch(() => ({ sources: [], ideas: [] }));
  const src = n.sources || [], ideas = n.ideas || [];
  const m = modal(k.zh || k.id,
    h("p", {}, k.class === "style" ? L("选这个样子时，下一份胶片会用它的配色和对齐。", "When you pick this look, the next deck uses its colours and alignment.") : L("选这个类型时请准备这些资料：", "When you pick this type, please provide:")),
    k.class === "style" ? null : h("ul", {}, ...(src.length ? src.map((s) => h("li", {}, s.zh || s.id, s.why ? " - " + s.why : "")) : [h("li", {}, L("和这个题目有关的报告、纪要、表格", "Reports, minutes and tables about this topic"))])),
    ideas.length ? h("p", { class: "muted small" }, L("想法和章节：", "Ideas and sections: ") + ideas.map((x) => x.zh || x.id).join("、")) : null,
    h("div", {}, h("button", { class: "btn primary", onclick: () => { S.draft = { text: (L("按「", "Using \"") + (k.zh || k.id) + L("」做一份胶片", "\", make a deck")), make: "deck", files: [], kind: k.id }; m.remove(); home(); } }, k.class === "style" ? L("用这个样子", "Use this look") : L("用这个类型", "Use this type"))));
}

/** The card of the work in progress of a talk: the same element with every answer. */
const liveCard = (j) => window.dsLive.card(j, { title: L("正在做", "Working on it"), tell });
async function talk(pid, cid) {
  clearTimeout(S.poll);
  if (!(S.v && S.v.chat && S.v.id === pid && S.v.chat.id === cid)) {      // the address is already the new chat: the last plan must not stay, or First steps takes it as this chat's
    S.v = null;
    show(h("div", { class: "talk" }, h("div", { class: "empty" }, L("正在打开这个对话", "Opening this chat"))));
  }
  const v = await W(`/projects/${pid}/chats/${cid}`);
  if (location.hash !== `#/c/${pid}/${cid}`) return;
  S.v = v;
  const ctx = { pid, cid };
  const runs = Object.fromEntries(v.runs.map((r) => [r.id, r]));
  ctx.kind = (runs[([...v.chat.messages].reverse().find((m) => m.run) || {}).run] || {}).kind;
  const list = h("div", {}), scroller = h("div", { class: "thread2" }, list);
  const last = [...v.chat.messages].reverse().find((m) => m.run);
  for (const m of v.chat.messages) list.append(m.role === "me" ? mine(m) : m.kind === "plan" ? plan(v, cid, m) : m.kind === "run" ? result(v, cid, m, runs[m.run], last === m) : h("div", { class: "it" }, h("div", { class: "say2" }, tell(m.text)), choices(m, pid, cid, m === v.chat.messages[v.chat.messages.length - 1]), m.again && !v.busy && m === v.chat.messages[v.chat.messages.length - 1] ? tryAgain(m, pid, cid) : null, m.flow ? window.dsKnow.flow(m.flow, true) : null, window.dsKnow.hints(m.hints), m.tool ? toMedia(m) : null, sources(m), usedRow(pid, cid, m.used, (x) => W(`/projects/${pid}/chats/${cid}/messages/${m.id}/without`, "POST", { kind: x.kind, id: x.id, chat: cid })), kept(m, pid, cid), askKeep(m, pid, cid)));
  if (v.busy) list.append(liveCard(v.busy));
  const err = S.failed && S.failed.cid === cid ? S.failed : null;
  if (err && err.error !== (v.chat.messages[v.chat.messages.length - 1] || {}).text) list.append(h("div", { class: "note bad" }, tell(err.error)));
  if (!v.chat.messages.length) list.append(h("div", { class: "empty" }, v.loose ? L("说一句要做什么。", "Say what you need.") : L(`这个对话在项目「${v.name}」里，会用项目的资料和记忆。`, `This chat is inside "${v.name}" and uses its papers and memory.`)));
  const comp = composer(ctx, !v.chat.messages.length);
  show(h("div", { class: "talk" }, h("div", { class: "head2" }, v.loose ? h("button", { class: "btn sm", "data-guide": "move", onclick: () => joinBox(pid, cid, "", v.chat.title) }, ic("folder"), L("放进项目", "Move to a project")) : h("a", { class: "crumb", "data-guide": "crumb", href: `#/p/${pid}` }, ic("folder"), v.name), h("h1", { title: v.chat.title }, v.chat.title || L("新对话", "New chat")), h("span", { class: "sp" }),
    h("button", { class: "btn ghost sm", onclick: () => papers(pid, cid) }, `${L("资料", "Papers")} ${v.files.length}`), h("button", { class: "mini", title: L("删掉这个对话", "Delete chat"), html: ICON.x, onclick: act(async () => { if (!confirm(L("删掉这个对话？做好的文件如果不在项目里也会一起删掉。", "Delete this chat? Files outside a project go with it."))) return; await W(`/projects/${pid}/chats/${cid}`, "DELETE"); await load(); go("#/"); }) })), scroller, h("div", { class: "dock2" }, h("div", {}, comp))));
  const end = () => { scroller.scrollTop = scroller.scrollHeight; }, t1 = Date.now();
  end();
  scroller.querySelectorAll("img").forEach((i) => i.complete || i.addEventListener("load", () => { if (Date.now() - t1 < 4000) end(); }, { once: true }));      // pictures arrive later and push the newest result out of sight
  if (!v.busy) { if (!v.chat.messages.length || !S.draft.text) comp.focusIn(); return; }
  const tick = async () => {
    if (location.hash !== `#/c/${pid}/${cid}`) return;
    try {
      const j = await W("/jobs/" + v.busy.id);
      if (j.state === "running") { liveCard(j); S.poll = setTimeout(tick, 900); return; }
      S.failed = j.state === "failed" ? { cid, error: j.error } : null;
    } catch (e) { S.failed = { cid, error: e.message }; }
    await load(); await talk(pid, cid);
  };
  S.poll = setTimeout(tick, 700);
}
const mine = (m) => h("div", { class: "me2" }, m.text, m.files && m.files.length ? h("div", { class: "files" }, m.files.map((f) => h("span", { class: "fchip" }, ic("file"), h("span", {}, f.name)))) : null);
/* a picture or a voice line is made on the media page: the words go along */
const toMedia = (m) => h("div", { style: "margin-top:10px" }, h("button", { class: "btn accent", onclick: () => { try { sessionStorage.setItem("ds-say", JSON.stringify({ tool: m.tool, text: m.said })); } catch (e) { /* private window: the page opens empty */ } location.href = "/media/#/" + m.tool; } }, m.tool === "voice" ? L("去配音", "Open voice") : L("去做图片", "Open pictures")));
const sources = (m) => (m.src && m.src.length ? h("details", { class: "small muted", style: "margin-top:8px" }, h("summary", {}, L("依据", "Based on")), h("ul", { style: "margin:4px 0;padding-left:18px" }, m.src.map((t) => h("li", {}, t)))) : null);
function usedRow(pid, cid, xs, drop) {
  const rows = (xs || []).filter((x) => x && x.open);
  if (!rows.length) return null;
  const kind = { memory: L("记忆", "memory"), file: L("资料", "paper"), sample: L("样例", "sample"), how: L("知识", "knowledge") };
  // seventeen places of one paper are one paper: the places are there when somebody wants them
  const one = (x, name) => h("span", { class: "fchip" }, h("span", { title: x.name }, name),
    h("a", { href: x.open, target: /^https?:|^\/(?:api|knowledge)\//.test(x.open || "") ? "_blank" : null, rel: "noopener noreferrer" }, L("打开", "Open")),
    h("button", { "aria-label": L("去掉 ", "Remove ") + x.name, onclick: act(async () => { await drop(x); await talk(pid, cid); }) }, L("去掉", "Remove")));
  const by = new Map();
  for (const x of rows) { const [, src, at] = x.name.match(/^(.+?\.\w{2,5}) ([a-z]+ \S*\d\S*: .*)$/s) || [null, x.name, ""]; if (!by.has(src)) by.set(src, { whole: null, at: [] }); if (at) by.get(src).at.push([x, at]); else by.get(src).whole = x; }
  const card = ([src, g]) => (g.at.length < (g.whole ? 1 : 2) ? [g.whole, ...g.at.map(([x]) => x)].filter(Boolean).map((x) => one(x, `${kind[x.kind] || x.kind} · ${x.name}`))
    : [g.whole ? one(g.whole, `${kind[g.whole.kind] || g.whole.kind} · ${src}`) : null, h("details", { class: "places" }, h("summary", {}, g.whole ? L(`其中 ${g.at.length} 处`, g.at.length > 1 ? `${g.at.length} places in it` : "1 place in it") : L(`${src} 里的 ${g.at.length} 处`, `${g.at.length} places in ${src}`)), h("div", { class: "usedrow" }, g.at.map(([x, at]) => one(x, at))))]);
  return h("details", { class: "used2", "data-guide": "used", open: true }, h("summary", {}, L(`用了这 ${by.size} 份`, `I used these ${by.size}`)), h("div", { class: "usedrow" }, [...by].map(card)));
}
function kept(m, pid) {
  if (!m.kept || !m.kept.length) return null;
  const box = h("div", { class: "kept" }, L("记住了：", "Remembered: "), m.kept.map((k) => { const b = h("span", { class: "badge", title: k.for === "me" ? L("所有项目都用", "Used in every project") : L("只在这个项目用", "Only in this project") }, k.text, h("button", { title: L("不要记", "Forget"), onclick: act(async () => { await W(`/memory/${k.id}${k.for === "me" ? "" : `?project=${pid}`}`, "DELETE"); b.remove(); }) }, "×")); return b; }));
  return box;
}
const tryAgain = (m, pid, cid) => h("div", { style: "margin-top:10px;display:flex;gap:8px;flex-wrap:wrap" }, h("button", { class: "btn accent", onclick: act(async () => { await W(`/projects/${pid}/chats/${cid}/messages/${m.id}/again`, "POST"); await talk(pid, cid); }) }, L("再试一次", "Try again")), h("a", { class: "btn", href: "#/connect" }, L("看看连接", "Look at the connection")));
/* one question with its likely answers; typing another answer below works too */
function choices(m, pid, cid, open) {
  if (!open || !(m.choices || []).length) return null;
  return h("div", { class: "choice2", style: "margin-top:8px" }, m.choices.map((t) => h("button", { class: "pill", onclick: act(async () => { await W(`/projects/${pid}/chats/${cid}/say`, "POST", { text: t, files: [] }); await talk(pid, cid); }) }, t)));
}
function askKeep(m, pid, cid) {
  const a = m.ask_keep;
  if (!a || a.answered) return null;
  const pick = (keep) => act(async () => { await W(`/memory/${a.id}/keep`, "POST", { keep, project: pid || "", chat: cid || "", message: m.id }); await talk(pid, cid); });
  return h("div", { class: "kept" }, L("只这一次，还是以后都这样？", "Only this time, or always?"),
    h("button", { class: "btn sm", onclick: pick("once") }, L("只这一次", "Only this time")),
    h("button", { class: "btn primary sm", onclick: pick("always") }, L("以后都这样", "Always")));
}
function joinBox(pid, cid, hint, title) {
  const n = h("input", { class: "field", value: title || "", maxlength: 80 });
  const move = (q) => act(async () => { const r = await W(`/projects/${pid}/move?${q()}`, "POST"); m.remove(); await load(); go(`#/c/${r.pid}/${cid}`); });
  const m = modal(L("放进项目", "Move to a project"), h("p", { class: "muted", style: "margin:0" }, L("同一个项目的对话共用资料和记忆。资料、成果会一起搬过去。", "Chats of one project share papers and memory. Papers and results move along.")),
    S.home.projects.length ? h("div", { class: "rows2" }, S.home.projects.map((p) => h("a", { href: "javascript:void 0", onclick: move(() => `into=${p.id}`) }, ic("folder"), h("div", { class: "g" }, p.name, p.about ? h("small", {}, p.about.slice(0, 80)) : null)))) : null,
    h("div", { style: "display:flex;gap:8px" }, n, h("button", { class: "btn primary", "data-guide": "move-new", onclick: move(() => `name=${encodeURIComponent(n.value)}`) }, L("新建并放进去", "Create and move"))));
}

/* any of these can be the format; a PDF or a picture can become slides, a document or a workbook */
const LOOSE = /\.(pdf|png|jpe?g|webp|bmp|tiff?|gif|heic|heif|svg)$/i, FORMAT = /\.(pptx|docx|xlsx|pptm|ppsx|ppsm|potx|potm|ppt|pps|dps|odp|docm|dotx|dotm|doc|wps|odt|rtf|xlsm|xltx|xltm|xls|xlsb|et|ods|csv|tsv|txt|md|html?|pdf|png|jpe?g|webp|bmp|tiff?|gif|heic|heif|svg)$/i;

/* the plan card: what was understood, everything can be changed, nothing has to be */
function plan(v, cid, m) {
  const b = { ...m.brief, answers: m.brief.answers || [] }, pid = v.id;
  const name = (id) => (v.files.find((f) => f.id === id) || {}).name;
  if (m.state !== "open") return h("div", { class: "plan done" }, h("p", { class: "lead2" }, `${MAKES()[b.make]}${L("：", ": ")}${b.request}`), b.answers.filter((a) => a.a).map((a) => h("div", { class: "small muted" }, `${a.q} ${a.a}`)));
  const pills = (opts, cur, set) => { const box = h("div", { class: "choice2" }); const paint = () => box.replaceChildren(...opts.map(([k, t]) => h("button", { class: "pill" + (cur() === k ? " on" : ""), "aria-pressed": cur() === k, title: t, onclick: () => { set(k); paint(); } }, t))); paint(); box.paint = paint; return box; };
  const office = v.files.filter((f) => FORMAT.test(f.name)), EXT = { deck: /\.(pptx|pptm|ppsx|potx|ppt|pps|dps|odp)$/i, doc: /\.(docx|docm|dotx|doc|wps|odt|rtf|txt|md|html?)$/i, sheet: /\.(xlsx|xlsm|xltx|xls|xlsb|et|ods|csv|tsv)$/i }, KIND = { deck: "PowerPoint", doc: "Word", sheet: "Excel" };
  const ways = h("div");
  const paintWays = () => {
    const opts = [["new", { deck: L("华为汇报风（自动排版）", "Work-report look (laid out for you)"), poster: L("自动排版，做好后能换", "Laid out for you, can be changed after"), film: L("浅色，字幕加免费音乐，做好后能换", "Light, captions and free music, can be changed after") }[b.make] || (b.make === "app" && b.ready && !v.files.length ? L("现成应用，马上能用", "Ready-made app, works at once") : L("标准格式", "Standard format"))]];
    if (b.like_run) opts.push(["run:" + b.like_run, L("和上次一样", "Same as last time")]);
    for (const f of office) if (EXT[b.make] && (EXT[b.make].test(f.name) || LOOSE.test(f.name) && (f.id === b.sample || f.role === "sample" || office.length < 4))) opts.push(["f:" + f.id, L("照着 ", "Like ") + f.name]);
    for (const s of S.home.samples.filter((s) => s.kind === b.make).slice(0, 5)) if (!office.some((f) => f.name === s.file)) opts.push(["s:" + s.id, L("照着模板 ", "Template ") + s.name]);
    if (b.make === "deck") for (const x of (S.home.recipes || []).filter((x) => x.id === b.recipe).concat((S.home.recipes || []).filter((x) => x.id !== b.recipe)).slice(0, 5)) opts.push(["r:" + x.id, L("按做法 ", "Recipe ") + x.zh]);
    const cur = () => (b.way !== "same" ? "new" : b.recipe ? "r:" + b.recipe : b.sample ? "f:" + b.sample : b.sample_lib ? "s:" + b.sample_lib : b.like_run ? "run:" + b.like_run : "new");
    if (!opts.some(([k]) => k === cur())) b.way = "new";
    ways.replaceChildren(pills(opts, cur, (k) => { const [t, i] = k.split(":"); b.way = t === "new" ? "new" : "same"; b.sample = t === "f" ? i : ""; b.sample_lib = t === "s" ? i : ""; b.recipe = t === "r" ? i : ""; if (t !== "run" && t !== "new") b.like_run = b.like_run; }));
  };
  const ask = b.questions.length ? h("div", { class: "ask2" }, b.questions.map((q, i) => {
    const a = b.answers[i] = { q: q.q, a: q.default || "" }, inp = h("input", { class: "pill-in", placeholder: L("或者自己写", "or type it"), oninput: () => { a.a = inp.value; box.paint(); } });
    const box = pills(q.options.map((o) => [o, o]), () => a.a, (k) => { a.a = a.a === k ? "" : k; inp.value = ""; });
    return h("div", {}, h("p", {}, q.q, q.why ? h("small", { class: "muted", style: "font-weight:400;display:block" }, q.why) : null), h("div", { class: "choice2" }, box, inp)); })) : null;
  const req = h("textarea", { class: "field", rows: 2, oninput: () => { b.request = req.value; } }); req.value = b.request;
  const pages = h("input", { class: "pill-in", style: "width:92px", type: "number", min: 2, max: 24, value: b.pages || "", placeholder: L("自动", "auto"), oninput: () => { b.pages = +pages.value || null; } });
  const extra = h("div", { class: "kv", style: "margin-top:10px" }, h("span", {}, L("页数", "Pages")), h("div", { class: "choice2" }, pages), h("span", {}, L("语言", "Language")), pills([["zh", "中文"], ["en", "English"]], () => b.lang, (k) => { b.lang = k; }));
  if (b.web === undefined) b.web = true;
  if (b.find === undefined) b.find = true;
  if (b.learn === undefined) b.learn = true;
  const start = act(async () => { const { questions, here, ...rest } = b; await W(`/projects/${S.v.id}/chats/${cid}/go`, "POST", { message: m.id, change: rest }); await talk(S.v.id, cid); });
  const target = b.project && S.home.projects.find((p) => p.id === b.project);
  const mv = (q) => act(async () => { const r = await W(`/projects/${pid}/move?${q}`, "POST"); await load(); go(`#/c/${r.pid}/${cid}`); });
  const join = v.loose && b.wants_project ? h("div", { class: "join" }, h("p", {}, target ? L(`这件事像是项目「${target.name}」的。放进去做吗？资料和记忆就能共用。`, `This looks like part of "${target.name}". Work inside it? Papers and memory are then shared.`) : L("这类事通常会做好几次。放进一个项目里做吗？下次不用再交代一遍。", "This kind of work comes back. Do it inside a project, so you never explain it twice?")),
    h("div", { class: "choice2" }, target ? h("button", { class: "btn sm primary", onclick: mv(`into=${target.id}`) }, L(`放进「${target.name}」`, `Use "${target.name}"`)) : null, h("button", { class: "btn sm", onclick: mv(`name=${encodeURIComponent(b.title)}`) }, L(`新建项目「${b.title}」`, `New project "${b.title}"`)), S.home.projects.length && !target ? h("button", { class: "btn sm ghost", onclick: () => joinBox(pid, cid, "", b.title) }, L("选别的项目", "Pick another")) : null, h("button", { class: "btn sm ghost", onclick: () => join.remove() }, L("先不用", "Not now")))) : null;
  const samples = v.files.filter((f) => f.role !== "sample" && f.id !== b.sample);
  const drop = h("button", { class: "drop2", onclick: () => pickFiles(more) }, h("b", {}, L("还没有资料，拖进来或点这里", "No papers yet: drop them here or click")), L("周报、纪要、方案、表格、照片、压缩包都行", "Reports, minutes, plans, tables, photos, zips"));
  const more = async (fs) => { try { for (const f of fs) { drop.firstChild.textContent = `${L("正在读", "Reading")} ${f.name}`; await put(pid, f, () => {}); } } catch (e) { fail(e); } await talk(pid, cid); };
  drops(drop, more);
  paintWays();
  // a poster and a film are made of the words themselves: they stand in a box to be changed, and no papers are needed
  const startBtn = h("button", { class: "btn accent", "data-guide": "start", onclick: start }, L("开始做", "Make it"));
  const own = h("textarea", { class: "field", rows: 5, style: "margin-top:12px", oninput: () => { if (b.make === "film") b.script = own.value; else b.said = own.value; paintStart(); } });
  const size = pills([["", L("自动", "Auto")], ["16:9", L("横版 16:9", "Wide 16:9")], ["9:16", L("手机竖版 9:16", "Phone 9:16")], ["4:5", "4:5"]], () => b.aspect || "", (k) => { b.aspect = k; });
  const shots = h("div", { class: "small muted", style: "margin-top:8px" }, L("一行是一个镜头，第一行是标题。画面上只有你写的字。", "One line is one shot, the first line is the title. Only your words are on screen. "), S.home.ai.ready ? L("只写一两行时，模型会帮你分成几个镜头。", "With only a line or two, the model cuts it into shots. ") : "", L("一条 20 秒的短片要几分钟。要配音，做好后点「细调」。", "A 20 second film takes a few minutes. For a voice, press Fine-tune afterwards."));
  const words = h("div", { class: "note", style: "margin-top:12px" }, h("span", {}, L("海报上只写你说的字。", "Only your words go on the poster. "), v.pictures.length ? L("会用你放进来的照片。", "Your photo is used. ") : h("button", { class: "btn sm", style: "margin-right:8px", onclick: () => pickFiles(more, "image/*") }, L("加一张照片", "Add a photo")), null));
  const paperRow = h("div", { style: "display:contents" }, h("span", {}, L("资料", "Papers")), samples.length ? h("div", { class: "choice2" }, samples.slice(0, 8).map((f) => h("span", { class: "fchip" }, ic("file"), h("span", {}, f.name))), samples.length > 8 ? h("span", { class: "muted small" }, `+${samples.length - 8}`) : null, h("button", { class: "btn ghost sm", onclick: () => pickFiles(more) }, L("再加", "Add"))) : drop);
  const whole = () => b.make === "app" && b.ready && !samples.length;        // a ready-made app brings its own tables: no papers, no model
  // "this month's staffing, for the boss": the figures are in the team's own papers. The web cannot know them, so it does not start on the web alone.
  const ownFigures = () => { const t = `${b.said || ""} ${b.request || ""}`; return b.way !== "same" && !/\d/.test(t) && /这个月|本月|上个?月|这周|本周|上周|(this|last) (week|month)/i.test(t) && /分析|报告|周报|月报|日报|汇报|report|analysis|review/i.test(t); };
  const paintStart = () => { startBtn.disabled = b.make === "poster" || b.make === "film" ? !own.value.trim() : !samples.length && !whole() && ownFigures() ? true : !samples.length && !whole() && !b.web && !(b.way === "same" && (b.said || "").length > 20) && !b.looks; };
  const paintMake = () => {
    const p = b.make === "poster", f = b.make === "film", o = p || f || whole(); paperRow.hidden = o; paperRow.style.display = o ? "none" : "contents"; words.hidden = !p; own.hidden = !(p || f); shots.hidden = !f; sizeRow.style.display = f ? "contents" : "none"; denseRow.style.display = b.make === "deck" ? "contents" : "none"; if (ask) ask.hidden = p || f;
    if (f && b.script === undefined) b.script = b.said || b.request;
    if (p || f) { own.value = f ? (Array.isArray(b.script) ? b.script.join("\n") : b.script) : b.said ?? b.request; own.setAttribute("aria-label", f ? L("短片的字", "Words of the film") : L("海报上的字", "Words on the poster")); own.placeholder = f ? L("安全周从周一开始\n进门先戴好安全帽\n有问题马上说", "Safety week starts Monday\nHelmet on before the gate\nSee it, say it") : L("标题\n时间：…\n地点：…", "Title\nWhen: ...\nWhere: ..."); }
    paintStart(); };
  const web = pills([["1", L("上网查", "Search the web")], ["", L("不上网", "Off")]], () => (b.web ? "1" : ""), (k) => { b.web = !!k; paintStart(); });
  const webRow = h("div", { style: "display:contents" }, h("span", {}, L("上网", "Internet")), h("div", { class: "choice2" }, web, h("span", { class: "muted small" }, L("只发出你打的字，文件内容不会发出去。查到的网页会列出来", "Only the words you typed are sent, never your files. Every page used is listed"))));
  const find = pills([["1", L("找图", "Find photos")], ["", L("不找", "Off")]], () => (b.find !== false ? "1" : ""), (k) => { b.find = !!k; });
  const learnOn = pills([["1", L("学习", "Learn")], ["", L("不学", "Off")]], () => (b.learn !== false ? "1" : ""), (k) => { b.learn = !!k; });
  const reqBox = h("div", { hidden: true, style: "margin-top:12px" }, h("span", { class: "muted small" }, L("要求（可以改）", "Request (editable)")), req,
    h("div", { class: "kv", style: "margin-top:10px" }, webRow, h("span", {}, L("找图", "Photos")), find, h("span", {}, L("学习", "Learn")), learnOn), extra);
  const sizeRow = h("div", { style: "display:contents" }, h("span", {}, L("尺寸", "Size")), size);
  const denseRow = h("div", { style: "display:contents" }, h("span", {}, L("排法", "Layout")), h("div", { class: "choice2" }, pills([["", L("普通", "Usual")], ["1", L("密排", "Dense")]], () => (b.dense ? "1" : ""), (k) => { b.dense = !!k; }), h("span", { class: "muted small" }, L("密排把资料的每一节、每张表都排上去，要多等几分钟", "Dense gives every section and table of your papers a place, and takes a few minutes more"))));
  paintMake();
  return h("div", { class: "plan", "data-guide": "plan" }, h("p", { class: "lead2" }, b.about || b.request),
    b.no_model ? h("div", { class: "note warn", style: "margin:0 0 12px" }, h("span", {}, L("现在连不上模型，先按规则读了这句话。胶片和文档要连上才能写。", "The model does not answer, so this was read by rules. Slides and documents need it. "), h("a", { href: "#/connect" }, L("看连接", "Check the connection")))) : null,
    h("div", { class: "kv" }, h("span", {}, L("做成", "Make")), pills(Object.entries(MAKES()).slice(1), () => b.make, (k) => { b.make = k; b.way = "new"; paintWays(); paintMake(); }), h("span", {}, L("样子", "Look")), ways,
      denseRow, sizeRow, paperRow), own, shots, words,
    (b.how || []).length ? h("p", { class: "small muted", style: "margin:10px 0 0" }, L("会按「", "Follows "), h("a", { href: "/knowledge/", target: "_blank" }, L("知识", "Knowledge")), L(`」里的流程来写：${b.how.join("、")}`, `: ${b.how.join(", ")}`)) : null, b.kind_name ? h("p", { class: "small muted", style: "margin:10px 0 0" }, L(`会用到技能「${b.kind_name}」`, `Uses the skill "${/^[\x20-\x7e]+$/.test(b.kind_name) ? b.kind_name : skillName({ slug: b.kind, name: b.kind_name })}"`)) : null, ask, join,
    h("div", { class: "go" }, startBtn, h("button", { class: "btn ghost sm", onclick: () => { reqBox.hidden = !reqBox.hidden; } }, L("改细节", "Details")), h("span", { class: "muted small" }, b.questions.length ? (b.book ? L("已经替你选好，不对再改", "Already filled in; change what is wrong") : L("问题不答也可以", "Questions are optional")) : "")), reqBox);
}

/* a finished deck as a way of working: its design, its pages, and which paper feeds which page */
function saveRecipe(pid, r) {
  const t = h("input", { class: "field", maxlength: 24, value: (r.title || "").slice(0, 24), "aria-label": L("做法的名字", "Name of the recipe") });
  const m = modal(L("存成做法", "Save as a recipe"), h("p", { class: "muted" }, L("下次放进新资料，选这个做法，就按同样的页、同样的风格做。导出给同事时只带结构：没有标题、文件名、表头和数字。", "Next time, add new papers and choose it: the same pages in the same design. A copy for a colleague holds structure only: no titles, file names, headers or figures.")), t,
    h("div", {}, h("button", { class: "btn primary", "data-guide": "recipe-save", onclick: act(async () => { const x = await W(`/projects/${pid}/runs/${r.id}/recipe`, "POST", { name: t.value }); m.remove(); await load(); toast(L(`存好了：${x.zh}（${x.pages} 页，${x.papers.length} 份资料）`, `Saved: ${x.zh} (${x.pages} pages, ${x.papers.length} papers)`)); }) }, L("存", "Save"))));
  t.focus();
}

/* a finished file */
function result(v, cid, m, r, newest) {
  if (!r) return h("div", { class: "it muted" }, L("这个结果已经删掉了", "This result was deleted"));
  const pid = v.id, R = r.report || {}, imgs = Array.from({ length: r.previews || 0 }, (_, i) => i + 1), grid = h("div", { class: "thumbs" });
  const few = newest ? 8 : 4; if (r.kind === "poster") grid.classList.add("one"); const film = r.kind === "film";
  const paint = (all) => grid.replaceChildren(...imgs.slice(0, all ? 99 : few).map((n) => { const im = h("img", { loading: "lazy", src: pageJpg(pid, r, n), alt: `${L("第", "Page ")}${n}${L("页", "")}` }); im.onload = () => { if (im.naturalHeight > im.naturalWidth) grid.classList.add("tall"); }; return h("button", { onclick: () => viewer(pid, cid, r, n) }, im, h("span", { class: "no" }, n)); }));
  paint(false);
  const list = (t, xs, bad) => (xs && xs.length ? h("details", { open: bad }, h("summary", {}, `${t}（${xs.length}）`), h("ul", { style: "margin:4px 0;padding-left:18px" }, xs.slice(0, 20).map((x) => h("li", {}, typeof x === "string" ? x : `${x.text || ""}${L("：", ": ")}${tell(x.why || "")}`)))) : null);
  const asks = (R.asks || R.confirm || []).map((a) => (typeof a === "string" ? a : a.q || a.ask)).filter(Boolean).slice(0, 4);
  const again = r.ext === "pptx" && r.how === "new" ? h("button", { class: "btn sm", "data-guide": "look", onclick: act(async () => { await W(`/projects/${pid}/runs/${r.id}/look?chat=${cid}`, "POST"); await talk(pid, cid); }) }, L("换个样子", "Another look")) : null;
  const picks = R.picks || [];
  const pickRow = picks.length ? h("div", { class: "thumbs", style: "margin-top:8px" }, picks.map((p, i) => h("button", { title: L("用这个版式", "Keep this look"), onclick: act(async () => { await W(`/projects/${pid}/runs/${r.id}/pick`, "POST", { i, chat: cid }); toast(L("记下了这个版式", "Kept this look")); await talk(pid, cid); }) }, h("img", { src: pageJpg(pid, r, i + 1), alt: p.zh || String(i + 1) }), h("span", { class: "no" }, (p.zh || String(i + 1)).slice(0, 8))))) : null;
  const wholes = r.ext === "pptx" && r.how === "new" && !picks.length ? R.suites || [] : [];
  const suiteRow = wholes.length ? h("div", { class: "suites" }, h("p", { class: "small muted" }, L("整份换一个风格（字和数字不变，以后这个项目都用它）", "Another design for the whole deck (words and figures stay, the project keeps it)")), h("div", { class: "suiterow" }, wholes.map((x, i) => h("button", { class: "suite", title: L("整份用这个风格", "Use for the whole deck"), onclick: act(async () => { await W(`/projects/${pid}/runs/${r.id}/restyle`, "POST", { i, chat: cid }); await talk(pid, cid); }) },
    h("span", { class: "strip" }, Array.from({ length: x.shots }, (_, j) => h("img", { loading: "lazy", src: runUrl(pid, r.id, `s${i + 1}-${j + 1}.jpg`), alt: "" }))), h("span", { class: "nm" }, h("i", { style: `background:${/^#[0-9A-Fa-f]{6}$/.test(x.accent) ? x.accent : "#999"}` }), L(x.zh, x.en)))))) : null;
  const deckTools = r.ext === "pptx" && r.how === "new" && !picks.length && cid ? [h("button", { class: "btn sm", onclick: act(async () => { await W(`/projects/${pid}/runs/${r.id}/suites?chat=${cid}`, "POST"); await talk(pid, cid); }) }, wholes.length ? L("再来几个风格", "More designs") : L("整份换风格", "Designs for the whole deck")),
    h("button", { class: "btn sm", "data-guide": "recipe", onclick: () => saveRecipe(pid, r) }, L("存成做法", "Save as a recipe"))] : null;
  const fid = R.fidelity || {};
  const fidBadge = fid.vision === "model" && fid.score != null ? h("span", { class: "badge" }, L(`像样例 ${fid.score}`, `Like sample ${fid.score}`)) : (fid.vision === "failed" ? h("span", { class: "badge" }, L("观感核对失败", "Visual check failed")) : (fid.vision === "skipped" || R.visual_check === "skipped" || R.visual_check === "failed" ? h("span", { class: "badge" }, L("观感核对已跳过", "Visual check skipped")) : (fid.score != null ? h("span", { class: "badge" }, L(`结构 ${fid.score}`, `Structure ${fid.score}`)) : null)));
  return h("div", { class: "it" }, h("div", { class: "say2", style: "margin-bottom:10px" }, tell(m.text)), h("div", { class: "res" }, h("div", { class: "rh" }, h("b", {}, r.title || r.sample), h("span", { class: "badge" }, KIND_OF(r)), r.how === "hand" ? h("span", { class: "badge" }, L("你改过的", "Changed by you")) : R.ok ? h("span", { class: "badge good" }, L("检查通过", "Checked")) : h("span", { class: "badge warn" }, L("有地方要看", "Please check")), fidBadge, h("span", { class: "sp" }),
      r.ext === "app" ? [h("a", { class: "btn sm accent", href: R.app, target: "_blank" }, L("打开应用", "Open")), R.edit ? h("a", { class: "btn sm", href: R.edit }, L("细调", "Fine-tune")) : null, h("a", { class: "btn sm", href: R.zip }, L("下载", "Download"))] : [imgs.length ? h("button", { class: "btn sm", "data-guide": "view", onclick: () => viewer(pid, cid, r, 1) }, r.ext === "pptx" || r.ext === "png" ? L("看和改", "View and edit") : r.ext === "mp4" ? L("播放", "Play") : L("看", "View")) : null, again, deckTools, (R.more || []).map((x) => h("a", { class: "btn sm", href: x.url, target: /download/.test(x.url) ? null : "_blank" }, L(x.name, x.en))), R.edit ? h("a", { class: "btn sm", href: R.edit }, L("细调", "Fine-tune")) : null, S.home.edits && S.home.edits.includes(r.ext) ? h("button", { class: "btn sm", "data-guide": "hand", onclick: act(async () => { await openHand(pid, cid, r.id); }) }, L("自己动手改", "Edit by hand")) : null, h("a", { class: "btn sm accent", "data-guide": "download", href: runUrl(pid, r.id, "file") }, L("下载", "Download"))]),
    !imgs.length && ["pptx", "docx", "xlsx"].includes(r.ext) ? h("p", { class: "small muted", style: "margin:8px 0 0" }, L("这台电脑没有 Office，画不出预览图。文件是完整的，点「自己动手改」就能看每一页。", "No Office on this computer, so there are no preview pictures. The file is complete: press Edit by hand to see every page.")) : null,
    grid, pickRow, suiteRow, imgs.length > few ? h("button", { class: "btn ghost sm", style: "margin-top:8px", onclick: (e) => { paint(true); e.target.remove(); } }, film ? L(`全部 ${imgs.length} 个镜头`, `All ${imgs.length} shots`) : L(`全部 ${imgs.length} 页`, `All ${imgs.length} pages`)) : null,
    R.read && R.read.length ? h("details", { open: true }, h("summary", {}, L("从图上读到的数字，请核对", "Figures read from the picture, please check")), h("ul", { style: "margin:4px 0;padding-left:18px" }, R.read.slice(0, 20).map((x) => h("li", {}, x)))) : null,
    newest && (asks.length || (R.photos_needed || []).length) ? h("div", { class: "todo" }, h("b", {}, L("只有你知道，回一句就补上", "Only you know this. Reply and it goes in")), h("ul", {}, [...asks, ...(R.photos_needed || []).map((x) => L("要放照片：", "Photo: ") + x)].map((a) => h("li", {}, a)))) : null,
    R.rebuilt ? h("p", { class: "small muted", style: "margin:10px 0 0" }, tell(R.rebuilt)) : null,
    R.web && R.web.pages.length ? h("details", { open: true }, h("summary", {}, L(`网上来的内容（${R.web.pages.length} 页），请核对`, `From the internet (${R.web.pages.length} pages), please check`)), h("ul", { style: "margin:4px 0;padding-left:18px" }, R.web.pages.map((x) => h("li", {}, h("a", { href: /^https:/.test(x.url) ? x.url : "#", target: "_blank", rel: "noopener noreferrer" }, x.title), ` ${x.at}`)))) : null,
    R.web ? list(L("网上没有读到的", "Not reached on the internet"), R.web.failed) : null, list(L("照样例原文保留的话，请看还对不对", "Standard wording kept from the sample: still true?"), R.kept), list(L("没有数字、也没有写出处的句子，请看一眼", "Sentences without a figure or a source: please read"), R.loose),
    list(L("还没改好的", "Not solved yet"), R.open, true), list(L("字压在字上，请改短", "Text over text: shorten it"), R.over, true), list(L("放不下的", "Left out for room"), R.no_room, true), list(L("样例的内容还留着，请删掉", "Words of the sample still there"), R.left, true), list(L("去掉了：资料里没有依据", "Left out: not in the papers"), R.dropped), R.asks && R.asks.length ? list(L("文件里写着待确认的", "Marked to confirm in the file"), R.confirm) : null, list(L("资料里有，没写进去", "In the papers, not in the report"), R.skipped), list(L("听错的词，已改正", "Misheard words put right"), (R.fixes || []).map((x) => `${x.was} → ${x.now}`)), list(L("没有用上的图片", "Unused pictures"), R.pictures_unused),
    usageLine(r), r.knowledge ? [window.dsKnow.hints(r.knowledge.hints), window.dsKnow.used(r.knowledge)] : null, usedRow(pid, cid, r.used, (x) => W(`/projects/${pid}/runs/${r.id}/without`, "POST", { kind: x.kind, id: x.id, chat: cid })),
    h("details", {}, h("summary", {}, L("过程", "How it was made")), h("p", { class: "muted", style: "margin:4px 0" }, `${r.what ? tell(r.what) + L("。", ". ") : ""}${L("用时", "Took")} ${r.seconds} s，${L("问模型", "model calls")} ${r.calls}。`, h("a", { href: runUrl(pid, r.id, "record.md") }, L("下载全部提示词和回答", "Download all prompts and answers"))))), kept(m, pid), askKeep(m, pid, cid));
}

/* the viewer: click a visual, pick another form; say what to change on this page */
function closeViewer() { const v = $(".viewer"); if (v) v.remove(); }
async function viewer(pid, cid, r, n) {
  closeViewer();
  const live = r.ext === "pptx", parts = live ? await W(`/projects/${pid}/runs/${r.id}/parts`).catch(() => ({ pages: [] })) : { pages: [] };
  const list = h("div", { class: "vlist" }), main = h("div", { class: "vmain" }), sidebar = h("div", { class: "vside" }), total = r.previews;
  let cur = n, sel = null, typing = false;
  const first = parts.first || 0, last = parts.count ? first + parts.count : 0, mine = (p) => live && !!cid && p > first && p <= last, url = `/projects/${pid}/runs/${r.id}`;
  const post = (path, body, at) => job(() => W(`${url}/${path}`, "POST", { chat: cid || "", page: cur, ...body }), at);
  const job = async (start, at) => {
    sidebar.replaceChildren(h("div", { class: "busy" }, h("i"), L("正在改", "Changing")));
    try {
      const { job: id } = await start();
      for (;;) {
        await new Promise((k) => setTimeout(k, 700));
        const j = await W("/jobs/" + id);
        if (j.state === "running") { const n = liveCard(j); if (sidebar.firstChild !== n) sidebar.replaceChildren(n); continue; }
        if (j.state === "failed") throw new Error(tell(j.error));
        const v = S.v = await W(`/projects/${pid}`), nr = v.runs.find((x) => x.id === j.result.run);
        if (location.hash.startsWith("#/c/")) await talk(pid, cid);
        return viewer(pid, cid, nr, Math.min(at || cur, nr.previews));
      }
    } catch (e) { fail(e); paint(); }
  };
  function paint() {
    box.classList.toggle("typing", typing);
    list.replaceChildren(...Array.from({ length: total }, (_, i) => h("button", { class: i + 1 === cur ? "on" : null, onclick: () => { cur = i + 1; sel = null; typing = false; paint(); }, "aria-label": `${L("第", "Page ")}${i + 1}`, draggable: mine(i + 1) ? "true" : null, ondragstart: (e) => e.dataTransfer.setData("text/page", String(i + 1)), ondragover: (e) => { if (mine(i + 1)) { e.preventDefault(); e.currentTarget.classList.add("over"); } }, ondragleave: (e) => e.currentTarget.classList.remove("over"), ondrop: (e) => { e.preventDefault(); e.currentTarget.classList.remove("over"); const from = Number(e.dataTransfer.getData("text/page")); if (from && from !== i + 1) post("page", { page: from, do: "move", to: i + 1 }, i + 1); } }, h("img", { src: pageJpg(pid, r, i + 1), alt: "", draggable: "false" }), h("span", { class: "no" }, i + 1))));
    const here = (parts.pages || []).find((p) => p.page === cur), stage = h("div", { class: "stage" }, r.ext === "mp4" ? h("video", { src: runUrl(pid, r.id, "file"), poster: pageJpg(pid, r, 1), controls: true, autoplay: true, muted: true, style: "max-width:100%;max-height:calc(100vh - 100px);display:block" }) : h("img", { src: pageJpg(pid, r, cur), alt: `${cur}` }));
    for (const x of here && !typing ? here.parts : []) stage.append(h("button", { class: "spot" + (sel === x ? " on" : ""), style: `left:${x.at[0] * 100}%;top:${x.at[1] * 100}%;width:${x.at[2] * 100}%;height:${x.at[3] * 100}%`, "aria-label": x.label, onclick: () => { sel = x; paint(); } }, h("span", {}, x.label)));
    main.replaceChildren(stage);
    if (typing && mine(cur)) return form();
    const b = (zh, en, on, off, why) => h("button", { class: "btn sm", disabled: off ? "" : null, title: why || null, onclick: on }, L(zh, en));
    const tools = mine(cur) ? h("div", {}, h("h3", {}, L(`第 ${cur} 页`, `Page ${cur}`)), h("div", { class: "tools" },
      b("改字和数字", "Edit words and figures", () => { typing = true; sel = null; paint(); }),
      parts.same ? null : b("换个排法", "New layout", () => post("page", { do: "layout" })),
      parts.same ? null : b("用资料库版式", "Knowledge base design", () => post("design", { pages: [cur] }), false, L("内容不变，放到资料库的版式上；再点一次换下一种", "Same content on a page design from the knowledge base; click again for the next one")),
      b("上移", "Move up", () => post("page", { do: "move", to: cur - 1 }, cur - 1), !mine(cur - 1)), b("下移", "Move down", () => post("page", { do: "move", to: cur + 1 }, cur + 1), !mine(cur + 1)),
      b("复制", "Duplicate", () => post("page", { do: "copy" }, cur + 1)), b("删除", "Delete", () => post("page", { do: "drop" }, Math.max(1, cur - 1)), parts.count < 2))) : null;
    const ta = h("textarea", { class: "field", rows: 3, placeholder: r.kind === "poster" || r.kind === "film" ? next(r.kind) : L("例如：这页太空，加上时间；标题写短一点；换成对比", "e.g. too empty, add dates; shorter title; show it as a comparison") });
    const say = cid ? h("div", {}, h("h3", {}, r.kind === "poster" ? L("改这张海报", "Change this poster") : r.kind === "film" ? L("改这条短片", "Change this film") : L(`改第 ${cur} 页`, `Change page ${cur}`)), h("div", { style: "display:grid;gap:8px;margin-top:8px" }, ta, h("button", { class: "btn sm primary", onclick: () => { if (!ta.value.trim()) return ta.focus(); job(() => W(`/projects/${pid}/chats/${cid}/say`, "POST", { text: (r.kind === "poster" || r.kind === "film" ? "" : L(`第 ${cur} 页：`, `Page ${cur}: `)) + ta.value.trim() })); } }, r.kind === "poster" || r.kind === "film" ? L("改", "Change") : L("改这一页", "Change this page")))) : null;
    const pic = (o) => { const ph = h("div", { class: "ph2" }, o.now ? L("现在", "now") : "…"); const im = h("img", { alt: o.label }); im.onload = () => ph.replaceChildren(im); im.onerror = () => { ph.textContent = L("预览没画出来", "no preview"); }; im.src = `/api/work/projects/${pid}/runs/${r.id}/swap/${cur}/${sel.block}/${o.form}.jpg`; return ph; };
    sidebar.replaceChildren(...[sel ? h("div", {}, h("h3", {}, L("换一种画法", "Show it another way")), h("p", { class: "small muted", style: "margin:4px 0 10px" }, L("数字和文字不变", "Figures and words stay the same")), h("div", { class: "forms2" }, sel.options.map((o) => h("button", { class: o.now ? "now" : null, onclick: () => { if (!o.now) job(() => W(`/projects/${pid}/runs/${r.id}/swap`, "POST", { page: cur, block: sel.block, form: o.form, chat: cid || "" })); } }, pic(o), h("b", {}, o.label))))) : live && here ? h("div", { class: "note" }, L("点页面上的图或表，可以换成同类的其他画法。", "Click a chart, diagram or table on the page to show it another way.")) : null, tools, say,
      h("div", { class: "small muted" }, h("a", { href: runUrl(pid, r.id, "file") }, { pptx: L("下载后也能在 PowerPoint 里直接改", "The file can also be edited in PowerPoint") }[r.ext] || L("下载文件", "Download the file")))].filter(Boolean));
  }
  async function form() {
    sidebar.replaceChildren(h("div", { class: "busy" }, h("i"), L("打开这一页", "Opening the page")));
    const at = cur; let f;
    try { f = await W(`${url}/fields/${cur}`); } catch (e) { typing = false; fail(e); return paint(); }
    if (at !== cur || !typing) return;
    const inputs = [], put1 = (c, big) => { const i = big ? h("textarea", { class: "field", rows: Math.min(5, Math.ceil(String(c.v).length / 22)) }) : h("input", { class: "field", inputmode: c.num ? "decimal" : null }); i.value = c.v; inputs.push([c, i]); return i; };
    const sets = () => inputs.filter(([c, i]) => i.value !== String(c.v)).map(([c, i]) => ({ at: c.at, v: i.value }));
    const row = (g, i, what) => post("edit", { sets: sets(), rows: [{ at: g.list, i, do: what }] });
    const grids = f.grids.map((g) => h("div", {}, h("h3", {}, g.title), h("div", { class: "gridbox" }, h("table", { class: "grid" }, h("thead", {}, h("tr", {}, g.cols.map((c) => h("th", {}, c)), h("th", {}))), h("tbody", {}, g.rows.map((r2, i) => h("tr", {}, r2.map((c) => h("td", {}, c ? put1(c) : null)), h("td", {}, h("button", { class: "btn ghost sm", title: L("在下面加一行", "Add a row below"), "aria-label": L("加一行", "Add a row"), onclick: () => row(g, i, "add") }, "+"), h("button", { class: "btn ghost sm", title: L("删掉这一行", "Delete this row"), "aria-label": L("删一行", "Delete the row"), onclick: () => row(g, i, "drop") }, "-")))))))));
    const lines = (on) => f.lines.filter((c) => (c.block < 0) === on).map((c) => h("label", { class: "line" }, h("span", { class: "small muted" }, c.name), put1(c, !c.num && String(c.v).length > 24)));
    const save = () => { const s = sets(); if (!s.length) return toast(L("还没有改动", "Nothing changed yet")); post("edit", { sets: s }); };
    const bar = h("div", { class: "savebar" }, h("button", { class: "btn sm primary", onclick: save }, L("保存", "Save")), h("button", { class: "btn sm", onclick: () => { typing = false; paint(); } }, L("取消", "Cancel")));
    sidebar.replaceChildren(h("div", {}, h("h3", {}, L(`第 ${cur} 页的字和数字`, `Words and figures of page ${cur}`)), h("p", { class: "small muted", style: "margin:4px 0 0" }, L("你填的数字直接上页面，图会跟着变", "What you type goes on the page as it is; charts follow"), f.lines.some((c) => /==.+==/.test(c.v)) ? L("。==两个等号之间== 的字会标红", ". Words ==between two equal signs== are marked red") : "")), bar, h("div", { class: "lines" }, lines(true)), ...grids, h("div", { class: "lines" }, lines(false)));
  }
  const step = (d) => { if (typing) return; cur = Math.max(1, Math.min(total, cur + d)); sel = null; paint(); };
  const box = h("div", { class: "viewer", "data-guide": "viewer", tabindex: -1, onkeydown: (e) => { if (/TEXTAREA|INPUT/.test(e.target.tagName)) return; if (["ArrowRight", "ArrowDown", "PageDown"].includes(e.key)) { e.preventDefault(); step(1); } if (["ArrowLeft", "ArrowUp", "PageUp"].includes(e.key)) { e.preventDefault(); step(-1); } } }, h("div", { class: "head2" }, h("h1", {}, r.title || r.sample), h("span", { class: "sp" }), live && cid && r.parent ? h("button", { class: "btn sm", onclick: async () => { try { const m = await W(`${url}/undo?chat=${cid}`, "POST"), v = S.v = await W(`/projects/${pid}`), up = v.runs.find((x) => x.id === m.run); if (location.hash.startsWith("#/c/")) await talk(pid, cid); viewer(pid, cid, up, Math.min(cur, up.previews)); } catch (e) { fail(e); } } }, L("撤销", "Undo")) : null, live && cid && r.how === "new" ? [h("button", { class: "btn sm", onclick: () => post("design", {}), title: L("每个内容页换一种版式，内容不变", "Every content page gets a design of its own; the content stays") }, L("全部用资料库版式", "Knowledge base designs")), h("button", { class: "btn sm", onclick: () => job(() => W(`/projects/${pid}/runs/${r.id}/look?chat=${cid}`, "POST")) }, L("换个样子", "Another look"))] : null, h("a", { class: "btn sm accent", href: runUrl(pid, r.id, "file") }, L("下载", "Download")), h("button", { class: "btn sm", "data-guide": "viewer-close", onclick: closeViewer }, L("关闭", "Close"))), list, main, sidebar);
  document.body.append(box); paint(); box.focus();
}

/* papers of a talk or a project */
function paperRows(v, again) {
  const pid = v.id;
  return h("div", { class: "rows2" }, v.files.map((f) => h("div", { class: "paper", onclick: act(async (e) => { if (e.target.closest("button, select, a")) return; await editFile(pid, v.chat && v.chat.id, f); }) }, ic("file"), h("div", { class: "g" }, f.name, h("small", {}, [f.kind === "table" ? L("数据表，用 SQL 算", "table, read with SQL") : f.kind === "picture" ? L("图片", "picture") : `${(f.chars || 0).toLocaleString()} ${L("字", "characters")}`, size(f.size), f.note].filter(Boolean).join(" · "))),
    FORMAT.test(f.name) ? h("select", { class: "field", style: "width:auto;height:30px;font-size:12.5px", "aria-label": L("当什么用", "Use as"), onchange: act(async (e) => { await W(`/projects/${pid}/files/${f.id}/role/${e.target.value}`, "POST"); again(); }) }, h("option", { value: "paper", selected: f.role !== "sample" }, L("当资料", "As content")), h("option", { value: "sample", selected: f.role === "sample" }, L("只借格式", "As format"))) : null,
    h("button", { class: "mini", "aria-label": L("去掉 ", "Remove ") + f.name, html: ICON.x, onclick: act(async () => { await api(`/api/same/projects/${pid}/files/${f.id}`, "DELETE"); again(); }) }))));
}
async function papers(pid, cid) {
  const v = await W(`/projects/${pid}`), again = async () => { m.remove(); await talk(pid, cid); papers(pid, cid); };
  const pics = v.pictures.length ? h("details", {}, h("summary", {}, L(`图片 ${v.pictures.length} 张：说明写清楚，放的位置就准`, `${v.pictures.length} pictures: a clear caption puts them in the right place`)), h("div", { class: "cards3", style: "margin-top:8px" }, v.pictures.map((q) => { const t = h("input", { class: "field", value: q.about, "aria-label": L("说明", "Caption"), onchange: () => api(`/api/same/projects/${pid}`, "PATCH", { pictures: { [q.id]: { about: t.value } } }).catch(fail) }); const box = h("div", { class: "tile" + (q.use ? "" : " off"), style: "cursor:default" }, h("img", { loading: "lazy", src: `/api/same/projects/${pid}/pictures/${q.id}`, alt: q.about, style: "width:100%;height:110px;object-fit:contain" }), t); const c = h("input", { type: "checkbox", onchange: () => { box.classList.toggle("off", !c.checked); api(`/api/same/projects/${pid}`, "PATCH", { pictures: { [q.id]: { use: c.checked } } }).catch(fail); } }); c.checked = q.use; box.append(h("label", { class: "small" }, c, L(" 可以用", " may be used"))); return box; }))) : null;
  const m = modal(L("资料", "Papers"), v.files.length ? paperRows(v, again) : h("p", { class: "muted" }, L("还没有资料", "No papers yet")), pics, h("button", { class: "btn", onclick: () => pickFiles(async (fs) => { for (const f of fs) await put(pid, f, () => {}).catch(fail); again(); }) }, ic("plus"), L("加资料", "Add papers")));
}

async function projectPage(pid, tab) {
  const v = S.v = await W(`/projects/${pid}`), again = () => projectPage(pid, tab), T = { chats: L("对话", "Chats"), papers: `${L("资料", "Papers")} ${v.files.length}`, runs: `${L("成果", "Results")} ${v.runs.length}`, memory: `${L("记忆", "Memory")} ${v.memory.length}` };
  tab = T[tab] ? tab : "chats";
  const name = h("input", { class: "field", value: v.name, maxlength: 80, onchange: () => W(`/projects/${pid}`, "PATCH", { name: name.value }).then(load).catch(fail), style: "font-size:20px;font-weight:600;height:44px;max-width:520px" }), about = h("textarea", { class: "field", rows: 2, maxlength: 600, placeholder: L("一句话：这个项目是什么、做给谁。读资料时按这句挑内容", "One line: what this is and who it is for"), onchange: () => W(`/projects/${pid}`, "PATCH", { about: about.value }).catch(fail) }, v.about || "");
  const views = {
    chats: () => [composer({ pid }, true), h("div", { class: "rows2", style: "margin-top:18px" }, v.chats.length ? v.chats.map((c) => h("a", { href: `#/c/${pid}/${c.id}` }, ic("chat"), h("div", { class: "g" }, c.title), h("span", { class: "muted small" }, day(c.at)))) : h("div", { class: "muted" }, L("还没有对话。上面说一句就开始。", "No chats yet. Say something above.")))],
    papers: () => [v.files.length ? paperRows(v, again) : null, (() => { const z = h("button", { class: "drop2", style: "margin-top:12px", onclick: () => pickFiles(up) }, h("b", {}, L("把资料拖进来，或者点这里", "Drop papers here or click")), L("读一次，这个项目的所有对话都能用。只加新的时，也只读新的", "Read once, used by every chat of this project")); const up = async (fs) => { for (const f of fs) await put(pid, f, (s) => { z.firstChild.textContent = `${f.name} ${s}`; }).catch(fail); again(); }; drops(z, up); return z; })(),
      h("label", { class: "small", style: "display:flex;gap:8px;align-items:center;margin-top:14px" }, h("input", { type: "checkbox", checked: !v.no_knowledge, onchange: (e) => api(`/api/knowledge/projects/${pid}`, "PATCH", { on: e.target.checked }).catch(fail) }), h("span", {}, L("这个项目也用「", "This project also uses "), h("a", { href: "/knowledge/", "data-guide": "nav-knowledge" }, L("知识", "Knowledge")), L("」里的流程、角色和资料清单", ": processes, roles and lists of papers")))],
    runs: () => [v.runs.length ? h("div", { class: "cards3" }, v.runs.map((r) => runTile(pid, r))) : h("div", { class: "empty" }, L("做好的文件会放在这里", "Finished files appear here"))],
    memory: () => [memoryList(v.memory, pid, again)],
  };
  show(h("div", { class: "wrap" }, name, h("div", { style: "margin-top:10px" }, about), h("div", { class: "tabs2", role: "tablist" }, Object.entries(T).map(([k, t]) => h("button", { role: "tab", "data-guide": "tab-" + k, "aria-selected": k === tab, class: k === tab ? "on" : null, onclick: () => projectPage(pid, k) }, t)), h("span", { style: "flex:1" }), h("button", { class: "btn ghost sm", onclick: act(async () => { if (!confirm(L("删掉这个项目，连同资料、对话和成果？", "Delete this project with its papers, chats and results?"))) return; await api(`/api/same/projects/${pid}`, "DELETE"); await load(); go("#/projects"); }) }, L("删掉项目", "Delete"))), views[tab]()));
}
const KIND_OF = (r) => (r.kind === "film" ? L("短片", "Film") : { app: L("应用", "App"), png: L("海报", "Poster"), mp4: L("会动的海报", "Moving poster") }[r.ext] || r.ext.toUpperCase());
const runTile = (pid, r, sub) => h("button", { class: "tile", onclick: act(async () => { if (S.home.edits && S.home.edits.includes(r.ext)) return openHand(pid, r.chat || "", r.id); if (r.previews) viewer(pid, null, r, 1); else location.href = runUrl(pid, r.id, "file"); }) }, r.previews ? h("img", { src: pageJpg(pid, r, 1), loading: "lazy", alt: "", style: `width:100%;aspect-ratio:16/9;object-fit:${r.kind === "poster" || r.kind === "film" ? "contain" : "cover"};background:var(--sunk);object-position:top;border-radius:6px;margin-bottom:8px` }) : null, h("b", {}, r.title || r.sample), h("p", {}, [r.what, sub, day(r.at)].filter(Boolean).join(" · ")), h("div", { class: "foot" }, h("span", { class: "badge" }, KIND_OF(r)), h("span", { class: "badge " + (r.report && r.report.ok ? "good" : "warn") }, r.report && r.report.ok ? L("检查通过", "Checked") : L("要看", "Check"))));

function projectsPage() {
  show(h("div", { class: "wrap wide" }, h("div", { class: "sect2", style: "margin-top:0" }, h("h1", {}, L("项目", "Projects")), h("span", { class: "sp" }), h("button", { class: "btn primary", onclick: newProject }, ic("plus"), L("新建项目", "New project"))), h("p", { class: "muted" }, L("一个项目里可以有很多个对话。它们共用资料、记忆和样子；项目和项目之间互不串。", "A project holds many chats. They share papers, memory and look. Projects never see each other.")),
    S.home.projects.length ? h("div", { class: "cards3" }, S.home.projects.map((p) => h("a", { class: "tile", href: `#/p/${p.id}` }, h("b", {}, p.name), h("p", {}, (p.about || "").slice(0, 90)), h("div", { class: "foot" }, h("span", { class: "badge" }, `${p.files} ${L("份资料", "papers")}`), h("span", { class: "badge" }, `${p.chats} ${L("个对话", "chats")}`), h("span", { class: "badge" }, `${p.runs} ${L("个成果", "results")}`))))) : h("div", { class: "empty" }, L("还没有项目", "No projects yet")),
    h("div", { class: "sect2" }, h("h2", {}, L("知识", "Knowledge")), h("span", { class: "muted small" }, L("公司怎么做事：流程、角色、要准备的资料。每个项目提问和做文件时都会用。", "How the company works: processes, roles, papers to prepare. Every project uses it when it answers and when it makes a file."))),
    h("div", { class: "rows2" }, h("a", { href: "/knowledge/", "data-guide": "nav-knowledge" }, ic("book"), h("div", { class: "g" }, L("知识", "Knowledge"), h("small", {}, L("放进来一次，答案会写出出处", "Put it in once. Answers name the source"))))),
    h("div", { class: "sect2" }, h("h2", {}, L("评审资料逐项核对", "Check review papers line by line"))), h("div", { class: "rows2" }, h("a", { href: "/cases/" }, ic("folder"), h("div", { class: "g" }, L("DTRb 核对和评审胶片", "DTRb check and review deck"), h("small", {}, L("把 PO、SOW、BOQ、纪要里的数字和条款逐条对一遍，冲突的列成问题，再出评审胶片", "Checks PO, SOW, BOQ and minutes line by line, turns conflicts into questions, then makes the review deck")))))));
}

async function library() {
  await load();
  const all = [], K = { deck: "PowerPoint", sheet: "Excel", doc: "Word" };
  const from = [...S.home.projects.slice(0, 12).map((p) => [p.id, p.name]), ...S.home.chats.filter((c) => !c.project).slice(0, 12).map((c) => [c.pid, ""])];
  for (const [id, runs, name] of await Promise.all(from.map(async ([id, name]) => [id, (await W(`/projects/${id}`).catch(() => ({ runs: [] }))).runs, name]))) all.push(...runs.slice(0, 6).map((r) => [id, r, name]));
  all.sort((a, b) => b[1].at - a[1].at);
  const up = act(async (fs) => { for (const f of fs) { await api(`/api/same/samples?filename=${encodeURIComponent(f.name)}`, "POST", f, true); const g = await api(`/api/work/learnkit/ingest?filename=${encodeURIComponent(f.name)}&mode=same`, "POST", f, true).catch(() => null); toast(g && g.skill_offer ? L(`学会了 ${f.name} 的格式，可存成技能`, `Learned the format of ${f.name}; can save as a skill`) : L(`学会了 ${f.name} 的格式`, `Learned the format of ${f.name}`)); if (g && g.skill_offer) { const m = modal(L("存成技能？", "Save as a skill?"), h("p", {}, L("下次同类请求会按这个结构来问和排。原文只作上下文，不会删。", "The next request of this kind will use this structure. Original wording stays as context.")), h("div", {}, h("button", { class: "btn primary", onclick: act(async () => { await api("/api/work/learnkit/skill", "POST", { text: g.skill_offer.text }); m.remove(); toast(L("技能已保存", "Skill saved")); }) }, L("保存技能", "Save skill")))); } } library(); });
  const z = h("button", { class: "drop2", onclick: () => pickFiles(up) }, h("b", {}, L("放一份做好的文件，以后照着做", "Add a finished file to copy its format")), L("PowerPoint、Word、Excel、WPS、PDF、截图、网页都行。只学格式，里面的内容不会带到新文件里", "PowerPoint, Word, Excel, WPS, PDF, screenshots, web pages. Only the format is learned, never the content"));
  drops(z, up);
  const learned = (S.home.kinds || []).filter((k) => k.origin === "same");
  const packIn = act(async (fs) => { for (const f of fs) { const r = await api("/api/same/kinds/install", "POST", f, true); toast(L(`装好了 ${((r.kinds || {}).installed || []).join("、") || "0"} 个类型`, `Installed ${((r.kinds || {}).installed || []).length} types`)); } await load(); library(); });
  const varyOf = (s) => act(async () => {
    const r = await api(`/api/same/samples/${s.id}/vary`, "POST", { n: 3, request: (S.draft && S.draft.text) || (s.requests && s.requests[0]) || "" });
    const box = h("div", { class: "cards3" }, (r.items || []).map((x) => {
      const nn = String(x.i).padStart(2, "0");
      return h("div", { class: "tile", style: "cursor:default" }, x.png ? h("img", { src: `/api/same/samples/${s.id}/vary/${nn}.png`, alt: "", style: "width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:6px" }) : null, h("b", {}, L(`样子 ${x.i}`, `Look ${x.i}`)), h("p", {}, L("观感检查通过", "Passed the look check")), h("div", { class: "acts" }, h("button", { class: "btn sm", onclick: act(async () => { await api(`/api/same/samples/${s.id}/vary/pick`, "POST", { i: x.i }); toast(L("已选这个样子", "This look is chosen")); }) }, L("用这个", "Use this")), x.pptx ? h("a", { class: "btn ghost sm", href: `/api/same/samples/${s.id}/vary/${nn}.pptx` }, L("下载", "Download")) : null));
    }));
    modal(L("几种样子（原样仍可照着做）", "A few looks (exact-same stays available)"), h("p", { class: "muted" }, L("模型从样例和内容设计，引擎画出。原样仍是忠实选项。", "The model designs from the sample and the content; the engine draws them. Exact-same stays the faithful option.")), box);
  });
  show(h("div", { class: "wrap wide" }, h("h1", {}, L("成果和模板", "Results and templates")), h("div", { class: "sect2" }, h("h2", {}, L("我的模板", "My templates")), window.dsGuide.hint("same")), z, h("div", { class: "cards3", style: "margin-top:12px" }, S.home.samples.map((s) => h("div", { class: "tile", style: "cursor:default" }, h("b", {}, s.name), h("p", {}, s.say), (s.rules || []).map((r, i) => h("div", { class: "small" }, "· " + r, h("button", { class: "mini", style: "display:inline-grid", "aria-label": L("删掉", "Delete"), html: ICON.x, onclick: act(async () => { await api(`/api/same/samples/${s.id}/rules/${i}`, "DELETE"); library(); }) }))),
      h("div", { class: "foot" }, h("span", { class: "badge" }, K[s.kind])), h("div", { class: "acts" }, h("button", { class: "btn ghost sm", onclick: () => { const t = h("input", { class: "field", maxlength: 400, placeholder: L("例如：每页标题写结论", "e.g. every title states the result") }); const m = modal(L("用这份模板时每次都要注意", "Always, with this template"), t, h("div", {}, h("button", { class: "btn primary", onclick: act(async () => { await api(`/api/same/samples/${s.id}/rules`, "POST", { text: t.value }); m.remove(); library(); }) }, L("记住", "Remember")))); t.focus(); } }, L("加注意事项", "Add a rule")), s.has_struct ? h("button", { class: "btn ghost sm", onclick: varyOf(s) }, L("几种样子", "A few looks")) : null, h("button", { class: "btn ghost sm", onclick: act(async () => { if (!confirm(L("去掉这份模板？", "Remove this template?"))) return; await api(`/api/same/samples/${s.id}`, "DELETE"); library(); }) }, L("去掉", "Remove")))))),
    learned.length ? [h("div", { class: "sect2" }, h("h2", {}, L("学会的类型（可分享）", "Learned types (shareable)")), h("span", { class: "muted small" }, L("只导出结构，不含样例内容。", "Structure only, no sample content."))), h("div", { class: "cards3" }, learned.map((k) => h("div", { class: "tile", style: "cursor:default" }, h("b", {}, k.zh || k.id), h("p", {}, k.topic || ""), h("div", { class: "acts" }, h("a", { class: "btn ghost sm", href: `/api/same/kinds/${k.id}/pack.zip` }, L("导出给同事", "Export")), h("button", { class: "btn ghost sm", onclick: act(async () => startKind(k)) }, L("要准备的资料", "What to fetch"))))), h("button", { class: "btn sm", onclick: () => pickFiles(packIn, ".zip") }, L("从文件装类型", "Install a type")))] : h("button", { class: "btn sm", style: "margin-top:8px", onclick: () => pickFiles(packIn, ".zip") }, L("从文件装类型", "Install a type")),
    h("div", { class: "sect2" }, h("h2", {}, L("做法（可分享）", "Recipes (shareable)")), h("span", { class: "muted small" }, L("胶片做好后点「存成做法」。同事装上后，放进自己的资料就能做。", "Press Save as a recipe on a finished deck. A colleague installs it and adds their own papers.")), h("span", { class: "sp", style: "flex:1" }), h("button", { class: "btn sm", onclick: () => pickFiles(act(async (fs) => { for (const f of fs) { const x = await api("/api/work/recipes", "POST", f, true); toast(L(`装好了：${x.zh}`, `Installed: ${x.zh}`)); } await load(); library(); }), ".zip") }, L("装一个做法", "Install one"))),
    (S.home.recipes || []).length ? h("div", { class: "cards3" }, S.home.recipes.map((x) => h("div", { class: "tile", style: "cursor:default" }, h("b", {}, x.zh), h("p", {}, L(`${x.pages} 页，要 ${x.papers.length} 份资料：`, `${x.pages} pages from ${x.papers.length} papers: `) + x.papers.slice(0, 4).join(L("、", ", "))), h("div", { class: "acts" }, h("a", { class: "btn ghost sm", "data-guide": "export", href: `/api/work/recipes/${x.id}/file` }, L("导出给同事", "Export")), h("button", { class: "btn ghost sm", onclick: act(async () => { await W(`/recipes/${x.id}`, "DELETE"); await load(); library(); }) }, L("删掉", "Delete")))))) : null,
    h("div", { class: "sect2" }, h("h2", {}, L("最近的成果", "Recent results"))), all.length ? h("div", { class: "cards3" }, all.slice(0, 18).map(([pid, r, n]) => runTile(pid, r, n))) : h("div", { class: "empty" }, L("做好的文件会出现在这里", "Finished files appear here"))));
}

function memoryList(items, pid, again) {
  const kinds = pid ? { fact: L("项目情况", "Project"), how: L("做法", "How"), people: L("人和分工", "People"), word: L("叫法", "Terms"), open: L("还没定的", "Open") } : { how: L("做法和偏好", "How I like it"), me: L("关于我", "About me") };
  const all = { ...kinds, me: L("关于我", "About me") }, k = h("select", { class: "field", style: "width:auto" }, Object.entries(kinds).map(([a, b]) => h("option", { value: a }, b))), t = h("input", { class: "field", maxlength: 200, placeholder: pid ? L("例如：验收标准以 12 月 3 日的版本为准", "e.g. acceptance follows the 3 Dec version") : L("例如：标题写结论，不要写工号", "e.g. titles state the result; no staff IDs") });
  const add = act(async () => { await W("/memory", "POST", { text: t.value, kind: k.value, project: pid || "" }); again(); });
  t.onkeydown = (e) => { if (e.key === "Enter") add({}); };
  return h("div", {}, h("div", { style: "display:flex;gap:8px;margin-bottom:12px" }, k, t, h("button", { class: "btn", onclick: add }, L("记住", "Remember"))), items.length ? h("div", { class: "rows2" }, [...items].reverse().map((x) => { const e = h("input", { class: "field", value: x.text, maxlength: 200, style: "border-color:transparent;background:none;padding:0", "aria-label": L("改这一条", "Edit"), onchange: () => W(`/memory/${x.id}`, "PATCH", { text: e.value, project: pid || "" }).catch(fail) }); return h("div", {}, h("span", { class: "badge" }, all[x.kind] || x.kind), h("div", { class: "g" }, e, h("small", {}, `${x.where === "project" ? L("从资料里读到的", "read in the papers") : x.where === "change" ? L("改文件时记下的", "noted from a change") : (x.by === "said" ? L("你说的", "you said") : L("从对话里学到的", "learned from a chat")) + (x.where ? L("，", ", ") + x.where : "")}${L("，", ", ")}${day(x.at)}`)), h("button", { class: "mini", "aria-label": L("忘掉", "Forget"), html: ICON.x, onclick: act(async () => { await W(`/memory/${x.id}${pid ? `?project=${pid}` : ""}`, "DELETE"); again(); }) })); })) : h("div", { class: "empty" }, L("还没有记住什么。做完一件事会自动记几条，也可以在对话里说「记住…」。", "Nothing yet. A few lines are kept after each job, or say \"remember ...\" in a chat.")));
}
async function memoryPage() {
  const m = await W("/memory");
  show(h("div", { class: "wrap wide" }, customTabs("memory"), h("p", { class: "muted" }, L("这里是关于你的，所有项目都会用。每个项目自己的记忆在项目页里，不会串到别的项目。密码、密钥、证件号不会被记住。", "This is about you and is used everywhere. Each project keeps its own memory on its page. Passwords, keys and ID numbers are never kept."), " ", h("a", { href: "/memory/" }, L("打开记忆地图", "Open the memory map"))), memoryList(m.me, null, memoryPage),
    S.home.projects.length ? [h("div", { class: "sect2" }, h("h2", {}, L("各项目的记忆", "Project memory"))), h("div", { class: "rows2" }, S.home.projects.map((p) => h("a", { href: `#/p/${p.id}/memory` }, ic("folder"), h("div", { class: "g" }, p.name))))] : null));
}

async function learnPage() {
  const s = await W("/learnkit").catch(() => ({ cards: 0, usable: 0, glossary: 0, memory: 0 }));
  const up = act(async (fs) => { for (const f of fs) { const r = await api("/api/work/learnkit/import", "POST", f, true); toast(L(`导入了 ${r.files} 个文件`, `Imported ${r.files} files`)); } learnPage(); });
  show(h("div", { class: "wrap wide" }, customTabs("learn"),
    h("p", { class: "muted" }, L("把本机学到的目录、知识和做法带到另一台电脑。不含密钥，不含原文文件。", "Take the catalog, knowledge and style to another laptop. No keys, no original files.")),
    h("div", { class: "cards3" },
      h("div", { class: "tile", style: "cursor:default" }, h("b", {}, L("目录卡片", "Catalog cards")), h("p", {}, `${s.usable || 0} / ${s.cards || 0}`)),
      h("div", { class: "tile", style: "cursor:default" }, h("b", {}, L("术语", "Glossary")), h("p", {}, String(s.glossary || 0))),
      h("div", { class: "tile", style: "cursor:default" }, h("b", {}, L("记住的来源", "Remembered sources")), h("p", {}, String(s.memory || 0)))),
    h("div", { class: "acts", style: "margin-top:16px" },
      h("a", { class: "btn primary", href: "/api/work/learnkit/export" }, L("导出 zip", "Export zip")),
      h("button", { class: "btn", onclick: () => pickFiles(up, ".zip") }, L("导入 zip", "Import zip")))));
}

/* skills. A built-in one says what it is for in Chinese, then in English: the card shows the half of the page's language. */
const zhPage = () => L("zh", "en") === "zh";
const oneLang = (t) => { const m = /^(.*?[\u3400-\u9fff].*?。)\s*([A-Z][^\u3400-\u9fff]+)$/s.exec(t || ""); return m ? m[zhPage() ? 1 : 2] : t; };
const skillName = (s) => (s.mine || zhPage() ? s.name : s.slug === "dtrb" ? "DTRb review" : (s.slug[0].toUpperCase() + s.slug.slice(1)).replace(/-/g, " "));
async function skillsPage() {
  const { skills } = await api("/api/skillbook");
  const make = act(async () => skillEditor(null, "")), draft = h("input", { class: "field", maxlength: 300, placeholder: L("用一句话说要学会什么，例如：每月给客户的运维月报，5 页，先说可用率", "One line: what it should learn, e.g. the monthly service report for a customer") });
  const card = (s) => h("div", { class: "tile" + (s.on ? "" : " off"), style: "cursor:default" }, h("b", {}, skillName(s)), h("p", {}, oneLang(s.description)), h("div", { class: "foot" }, h("span", { class: "badge" + (s.mine ? " acc" : "") }, s.mine ? L("我的", "Mine") : L("自带", "Built in")), (s.triggers || []).slice(0, 3).map((t) => h("span", { class: "badge" }, t))), h("div", { class: "acts" }, h("button", { class: "btn ghost sm", onclick: act(async () => { const x = await api("/api/skillbook/" + s.slug); skillEditor(s, x.text); }) }, L("看和改", "View and edit")), h("button", { class: "btn ghost sm", onclick: act(async () => { await api(`/api/skillbook/${s.slug}/on`, "POST", { on: !s.on }); skillsPage(); }) }, s.on ? L("停用", "Turn off") : L("启用", "Turn on"))));
  const up = act(async (fs) => { for (const f of fs) { const r = await api(`/api/skillbook/import?filename=${encodeURIComponent(f.name)}`, "POST", f, true); toast(L(`装好了：${r.installed.map((x) => x.name).join("、")}${r.dropped.length ? "。没有装的文件：" + r.dropped.length + " 个" : ""}`, `Installed: ${r.installed.map((x) => x.name).join(", ")}`)); } skillsPage(); });
  const url = h("input", { class: "field", placeholder: "https://github.com/..." });
  const link = act(async () => { const p = await api("/api/skillbook/import-url", "POST", { url: url.value, confirm: false }); const m = modal(L("先看一眼再装", "Look before you install"), p.skills.map((s) => h("div", {}, h("b", {}, s.name), h("p", { class: "muted small", style: "margin:2px 0" }, s.description), (s.warnings || []).map((w) => h("div", { class: "note warn" }, w)), h("details", {}, h("summary", {}, L("全文", "Full text")), h("pre", { style: "white-space:pre-wrap;font-size:12px;max-height:300px;overflow:auto" }, s.text || s.head || "")))), h("div", {}, h("button", { class: "btn primary", onclick: act(async () => { await api("/api/skillbook/import-url", "POST", { url: url.value, confirm: true, sha256: p.sha256 }); m.remove(); skillsPage(); }) }, L("装上", "Install")))); });
  show(h("div", { class: "wrap wide" }, customTabs("skills"), h("p", { class: "muted" }, L("技能说明一类文件怎么做：讲哪几页、要问什么、有哪些规矩。说到触发词就会自动用上。都是文字，可以改成你们团队的做法。", "A skill says how one kind of file is made: which pages, what to ask, which rules. It is used when its words come up. Plain text you can change.")),
    h("div", { class: "cards3" }, h("div", { class: "tile", style: "cursor:default" }, h("b", {}, L("教一个新的", "Teach a new one")), draft, h("div", { class: "foot" }, h("button", { class: "btn sm primary", onclick: act(async () => { if (!draft.value.trim()) return make({}); const r = await api("/api/skillbook/draft", "POST", { say: draft.value }); skillEditor(null, r.text); }) }, L("帮我写", "Draft it")), h("button", { class: "btn sm", onclick: make }, L("自己写", "Write it")))), h("div", { class: "tile", style: "cursor:default" }, h("b", {}, L("从文件装", "From a file")), h("p", {}, L(".zip 或 SKILL.md。脚本不会运行，也不会装", ".zip or SKILL.md. Scripts are never run or installed")), h("div", { class: "foot" }, h("button", { class: "btn sm", onclick: () => pickFiles(up, ".zip,.md") }, L("选文件", "Choose")))), h("div", { class: "tile", style: "cursor:default" }, h("b", {}, L("从网址装", "From a link")), url, h("div", { class: "foot" }, h("button", { class: "btn sm", onclick: link }, L("看看内容", "Preview"))))),
    h("div", { class: "sect2" }, h("h2", {}, L("已经会的", "What it knows"))), h("div", { class: "cards3" }, skills.map(card))));
}
const SKILL0 = "---\nname: \ndescription: \ntriggers: \noutput: deck\n---\n## 页面\n1. \n\n## 问题\n- 问题？ 选项一 / 选项二\n\n## 规则\n- \n";
function skillEditor(s, text) {
  const t = h("textarea", { class: "field" }); t.value = text || SKILL0;
  const m = modal(s ? s.name : L("新技能", "New skill"), h("div", { class: "edit" }, t), h("div", { style: "display:flex;gap:8px" }, h("button", { class: "btn primary", onclick: act(async () => { if (s) await api("/api/skillbook/" + s.slug, "PUT", { text: t.value }); else await api("/api/skillbook", "POST", { text: t.value }); m.remove(); toast(L("存好了", "Saved")); skillsPage(); }) }, L("存", "Save")), s ? h("a", { class: "btn", href: `/api/skillbook/${s.slug}.zip` }, L("导出给同事", "Export")) : null, s && s.mine ? h("button", { class: "btn ghost", onclick: act(async () => { if (!confirm(s.builtin ? L("改回自带的版本？", "Back to the built-in version?") : L("删掉这个技能？", "Delete this skill?"))) return; await api("/api/skillbook/" + s.slug, "DELETE"); m.remove(); skillsPage(); }) }, s.builtin ? L("恢复自带的", "Reset") : L("删掉", "Delete")) : null));
}

/* connections: the model, and places to fetch papers from */
const KINDS = () => ({ folder: [L("本机文件夹", "Local folder"), L("只读。按名字找文件，拿来当资料", "Read only. Find files by name")], mcp: [L("MCP 服务", "MCP server"), L("内部系统提供的 MCP 地址，只用读取类工具", "An MCP address; only its reading tools are used")], http: [L("内部接口", "Internal address"), L("返回 JSON 或 CSV 的地址，可以带一个请求头", "An address that returns JSON or CSV")], web: [L("网页", "Web pages"), L("公开网页或文件的地址", "Public pages and files")] });
async function connectPage() {
  const [prov, { connectors }, dshWrap] = await Promise.all([api("/api/providers"), api("/api/connectors"), api("/api/dsh").catch(() => ({ dsh: { found: false, providers: [] } }))]);
  const ext = h("div", { class: "res", style: "margin-top:16px" });
  const paintExt = () => { const base = h("input", { class: "field", placeholder: "https://host/v1", spellcheck: "false" }), key = h("input", { class: "field", type: "password", autocomplete: "off", placeholder: L("把 key 粘在这里", "paste the key here") }), out = h("div"), use = h("input", { type: "checkbox" });
    ext.replaceChildren(h("div", { class: "rh" }, h("b", {}, L("加一个外部模型", "Add external model"))), h("p", { class: "small muted" }, L("只给非公司内容用。粘贴地址和 key，模型会自动找到。默认还是昇腾。", "For content that is not the company's. Paste the address and key; the models are found. Ascend is the default.")), h("div", { class: "lines2", style: "margin-top:12px" }, h("div", { class: "fl" }, L("地址", "Address"), base), h("div", { class: "fl" }, "key", key), h("label", { class: "small" }, use, L(" 用这个外接模型写（不勾选则只保存）", " Use this external model to write (leave unticked to save only)"))), h("div", { class: "go", style: "display:flex;gap:10px;margin-top:10px" }, h("button", { class: "btn", onclick: act(async () => { out.replaceChildren(h("div", { class: "busy" }, h("i"), L("正在读取模型", "Fetching models"))); const r = await api("/api/providers/external", "POST", { base: base.value.trim(), key: key.value, use: !!use.checked }).catch((e) => { out.replaceChildren(h("div", { class: "note bad" }, e.message)); throw e; }); key.value = ""; await load(); window.dsShell.model(); out.replaceChildren(h("div", { class: "note" }, L(`读到 ${(r.models || []).length} 个模型，当前：${r.model || ""}`, `Found ${(r.models || []).length} models, using ${r.model || ""}`))); }) }, L("读取模型", "Fetch models"))), out); };
  paintExt();
  const dsh = (dshWrap && dshWrap.dsh) || {};
  const dshModels = (dsh.providers || []).flatMap((x) => (x.models || []).map((m) => ({ pid: x.id, mid: m.id, label: (x.label || x.id) + ": " + (m.name || m.id), has: !!x.has_key })));
  const dshPick = h("select", { class: "field" }, h("option", { value: "" }, L("从 DeepSeek Harness 选用模型", "Pick a DeepSeek Harness model")), dshModels.map((m) => h("option", { value: m.pid + "\t" + m.mid }, m.label + (m.has ? "" : L("（没有 key）", " (no key)")))));
  const dshNote = h("div", { class: "note", style: "display:none" });
  const dshBox = h("div", { class: "res", style: "margin-top:16px" },
    h("div", { class: "rh" }, h("b", {}, "DeepSeek Harness"), h("span", { class: "badge" + (dsh.found ? " good" : " warn") }, dsh.found ? (dsh.default && dsh.default.model ? dsh.default.model : L("已发现", "found")) : L("未发现", "not found"))),
    dsh.found && dshModels.length ? h("p", { class: "small muted" }, L("Harness 里已经配好的模型。选一个用到前台；key 仍只在这台电脑上。", "Models already set up in Harness. Pick one for this studio; keys stay on this computer.")) : h("p", { class: "small muted" }, L("没有发现 DeepSeek Harness。装好后，这里可以看见并选用它的模型。", "No DeepSeek Harness found. After you install it, its models show here.")),
    dsh.found && dshModels.length ? h("div", { class: "go", style: "display:flex;gap:10px;align-items:center" }, dshPick, h("button", { class: "btn sm", onclick: act(async () => { const v = dshPick.value; if (!v) return; const [pid, mid] = v.split("\t"); dshNote.style.display = "block"; dshNote.className = "note"; dshNote.textContent = L("正在选用...", "Switching..."); await api("/api/dsh/use", "POST", { provider: pid, model: mid }); await load(); if (window.dsShell && window.dsShell.model) window.dsShell.model(); dshNote.textContent = L("已选用 " + mid, "Using " + mid); }) }, L("用这个", "Use this"))) : null,
    dshNote);
  const rows = connectors.map((c) => { const say = h("small", {}, c.url || c.path || ""); return h("div", {}, ic("plug"), h("div", { class: "g" }, c.name, " ", h("span", { class: "badge" }, (KINDS()[c.kind] || [c.kind])[0]), say), h("button", { class: "btn sm", onclick: act(async () => { say.textContent = L("正在试", "testing"); const r = await api(`/api/connectors/${c.id}/test`, "POST"); say.textContent = r.say + (r.tools && r.tools.length ? `（${r.tools.filter((t) => t.reads).length} ${L("个可用工具", "usable tools")}）` : ""); }) }, L("试一下", "Test")), h("button", { class: "mini", "aria-label": L("去掉", "Remove"), html: ICON.x, onclick: act(async () => { if (!confirm(L("去掉这个连接？", "Remove this connection?"))) return; await api("/api/connectors/" + c.id, "DELETE"); connectPage(); }) })); });
  show(h("div", { class: "wrap wide" }, customTabs("connect"), keyCard(prov), h("details", { class: "more2", open: !!rows.length }, h("summary", {}, L("更多：外部模型、从哪里拿资料", "More: external models, where papers come from")), ext, dshBox, h("div", { class: "sect2" }, h("h2", {}, L("从哪里拿资料", "Where papers come from")), h("span", { class: "sp" })), rows.length ? h("div", { class: "rows2" }, rows) : null, h("div", { class: "cards3", style: "margin-top:12px;grid-template-columns:repeat(2,minmax(0,1fr))" }, Object.entries(KINDS()).map(([k, [t, d]]) => h("button", { class: "tile", onclick: () => addConnector(k) }, h("b", {}, "+ " + t), h("p", {}, d)))), h("p", { class: "small muted" }, L("连接只会读取，不会往里面写。每次拿什么都由你点。", "Connections only read. You choose what is fetched every time.")), h("p", { class: "small" }, h("a", { href: "/deck/#settings" }, L("模型的全部设置", "All model settings"))))));
}
function addConnector(k) {
  const f = {}, field = (n, t, ph, type) => h("div", { class: "fl" }, t, f[n] = h("input", { class: "field", placeholder: ph || "", type: type || "text", autocomplete: "off" }));
  const m = modal(KINDS()[k][0], h("div", { class: "lines2" }, field("name", L("名字", "Name"), KINDS()[k][0]), k === "folder" ? field("path", L("文件夹", "Folder"), "D:\\Projects\\2026") : field("url", L("地址", "Address"), k === "mcp" ? "http://10.0.0.8:8000/mcp" : "https://"), k === "mcp" || k === "http" ? [field("header", L("请求头", "Header"), "Authorization"), field("secret", L("值（会保密）", "Value (kept secret)"), "", "password")] : null),
    h("div", {}, h("button", { class: "btn primary", onclick: act(async () => { const c = await api("/api/connectors", "POST", { kind: k, ...Object.fromEntries(Object.entries(f).map(([a, b]) => [a, b.value.trim()]).filter(([, b]) => b)), name: f.name.value.trim() || KINDS()[k][0] }); const r = await api(`/api/connectors/${c.id}/test`, "POST").catch((e) => ({ ok: false, say: e.message })); m.remove(); toast(r.say, !r.ok); connectPage(); }) }, L("加上并测试", "Add and test"))));
  f.name.focus();
}
async function fromConnector(done) {
  const { connectors } = await api("/api/connectors");
  if (!connectors.length) { toast(L("还没有连接。先在「连接」里加一个文件夹或内部系统", "No connection yet. Add a folder or an internal system first")); return go("#/connect"); }
  let cur = connectors[0];
  const q = h("input", { class: "field", placeholder: cur.kind === "web" ? "https://" : L("找什么", "Search") }), list = h("div");
  const find = act(async () => { list.replaceChildren(h("div", { class: "busy" }, h("i"), L("正在找", "Searching"))); const { results } = await api(`/api/connectors/${cur.id}/search?q=${encodeURIComponent(q.value)}`).catch((e) => { list.replaceChildren(h("div", { class: "note bad" }, e.message)); throw e; });
    list.replaceChildren(results.length ? h("div", { class: "rows2" }, results.slice(0, 60).map((x) => { const args = h("input", { class: "field", style: "max-width:220px", placeholder: Object.keys((x.args && x.args.properties) || {}).join(", ") }); const need = x.args && Object.keys(x.args.properties || {}); return h("div", {}, h("div", { class: "g" }, x.name, h("small", {}, [x.about, x.size ? size(x.size) : ""].filter(Boolean).join(" · "))), need && need.length ? args : null, h("button", { class: "btn sm", onclick: act(async () => { const a = {}; if (need && need.length) { const vs = args.value.split(/[,，]/); need.forEach((n, i) => { if ((vs[i] || "").trim()) a[n] = vs[i].trim(); }); } const t = await api(`/api/connectors/${cur.id}/take`, "POST", { what: x.what, args: a }); await done(t); toast(L(`拿到了 ${t.filename}`, `Got ${t.filename}`)); }) }, L("拿来", "Take"))); })) : h("div", { class: "muted" }, L("没有找到", "Nothing found"))); });
  q.onkeydown = (e) => { if (e.key === "Enter") find({}); };
  modal(L("从连接里拿", "From a connection"), h("div", { class: "choice2" }, connectors.map((c) => h("button", { class: "pill" + (c === cur ? " on" : ""), onclick: (e) => { cur = c; e.target.parentNode.querySelectorAll(".pill").forEach((b) => b.classList.toggle("on", b === e.target)); find({}); } }, c.name))), h("div", { style: "display:flex;gap:8px" }, q, h("button", { class: "btn", onclick: find }, L("找", "Find"))), list);
  if (cur.kind !== "web") find({});
}

/* ---------------------------------------------------------------- the playbook: every example with its words, papers and finished file */
async function playPage(part) {
  const B = S.play || (S.play = await W("/playbook")), k = S.lang === "en" ? "en" : "zh";
  const named = (t) => t.split(/(\[\[.+?\]\])/).map((x) => (x.startsWith("[[") ? h("b", { class: "ctl" }, x.slice(2, -2)) : x));
  const pic = (c) => { const p = (c.pic || "").replace("LANG", k); return !p ? null : p.startsWith("/") ? p : `/api/work/playbook/${encodeURIComponent(p.replace(/\//g, "-"))}`; };
  const open = async (c) => {
    if (c.do.demo) { const r = await W(`/demos/${c.do.demo}`, "POST"); S.draft = { text: (S.lang === "en" ? r.say_en : r.say_zh) || r.say, make: "", files: c.files.map((n, i) => ({ name: n, ids: [r.files[i]] })) }; go(`#/c/${r.pid}/${r.cid}`); }
    else if (c.do.ready) { toast(L("正在打开，几秒钟", "Opening, a few seconds")); const r = await api(`/api/app/ready/${c.do.ready}`, "POST", { lang: k, rows: true }); location.href = `/app/#/p/${r.id}`; }
    else location.href = c.do.open;
  };
  const card = (c) => { const x = c[k], src = pic(c) || (c.finished ? `/api/work/playbook/${c.id}.jpg` : null);
    return h("article", { class: "play", id: "case-" + c.id }, src ? h("img", { src, alt: "", loading: "lazy" }) : null,
      h("div", { class: "pb" }, h("h3", {}, x.title), h("p", { class: "muted" }, x.use),
        x.say ? h("div", { class: "sayit" }, h("pre", {}, x.say), h("button", { class: "btn sm", onclick: act(async () => { await navigator.clipboard.writeText(x.say); toast(L("复制好了", "Copied")); }) }, L("复制", "Copy"))) : null,
        h("ol", {}, x.steps.map((s) => h("li", {}, named(s)))),
        x.then.length ? h("p", { class: "small" }, L("接着说：", "Then say: "), x.then.map((t) => h("span", { class: "badge" }, t))) : null,
        c.files.length ? h("p", { class: "small muted" }, L("资料：", "Papers: "), c.files.map((f, i) => [i ? L("、", ", ") : "", h("a", { href: c.do.demo ? `/api/work/demos/${c.do.demo}/${encodeURIComponent(f)}` : `/api/work/playbook/${encodeURIComponent(f)}` }, f)])) : null,
        h("div", { class: "acts" }, c.do.demo || c.do.ready || c.do.open ? h("button", { class: "btn sm accent", "data-guide": "try", "data-id": c.id, onclick: act(() => open(c)) }, L("试一次", "Try it")) : null,
          c.finished ? h("button", { class: "btn sm" + (c.do.spec ? " accent" : ""), "data-guide": "finished", "data-id": c.id, onclick: act(async () => { const r = await W(`/playbook/${c.id}/finished`, "POST"); go(`#/c/${r.pid}/${r.cid}`); }) }, L("看成品", "See it finished")) : null))); };
  const parts = B.parts.filter(([id]) => B.cases.some((c) => c.part === id)), on = parts.some(([id]) => id === part) ? part : "";
  show(h("div", { class: "wrap wide" }, h("h1", {}, L("示例和教程", "Examples and guide")),
    h("p", { class: "lead" }, L("每个例子都写了要打的话、要放的资料和每一步按哪里。「试一次」由你来按发送；「看成品」不用模型，几秒就有。", "Every example has the words to type, the papers and what to press. Try it leaves the sending to you; See it finished needs no model and takes seconds.")),
    h("div", { class: "row", style: "gap:8px;flex-wrap:wrap;display:flex;margin:14px 0" }, B.guide ? h("a", { class: "btn sm", href: "/api/work/playbook/guide.pdf", target: "_blank" }, L("带标注的教程（PDF）", "Guide with marked pictures (PDF)")) : null,
      h("a", { class: "btn sm", href: "/api/work/playbook/pack.zip" }, L("下载示例包：资料、提示词、成品", "Download the pack: papers, prompts, finished files"))),
    h("div", { class: "tabs2", role: "tablist" }, [["", L("全部", "All")], ...parts.map(([id, zh, en]) => [id, L(zh, en)])].map(([id, t]) => h("button", { role: "tab", "aria-selected": id === on, class: id === on ? "on" : "", onclick: () => go("#/play" + (id ? "/" + id : "")) }, t))),
    parts.filter(([id]) => !on || id === on).map(([id, zh, en]) => [h("h2", { class: "partname" }, L(zh, en)), h("div", { class: "plays" }, B.cases.filter((c) => c.part === id).map(card))])));
}

let going = 0;
async function route() {
  const mine = ++going;
  if (/^#\/p\/[^/]+\/(?!memory$)./.test(location.hash)) { location.replace("/deck/" + location.hash); return; }      // an address saved from the editor when it was the front page
  clearTimeout(S.poll); closeViewer(); document.querySelectorAll(".modal").forEach((m) => m.remove());
  document.documentElement.lang = S.lang === "en" ? "en" : "zh-CN";
  const m = location.hash.slice(2).split("/");
  try {
    if (!S.home || m[0] === "" || m[0] === "projects" || m[0] === "p") await load(); else side();
    if (mine !== going) return;                         // a later hash already started; that paint wins
    if (m[0] === "c") await talk(m[1], m[2]); else if (m[0] === "p") await projectPage(m[1], m[2]); else if (m[0] === "projects") projectsPage(); else if (m[0] === "library") await library(); else if (m[0] === "skills") await skillsPage(); else if (m[0] === "memory") await memoryPage(); else if (m[0] === "learn") await learnPage(); else if (m[0] === "connect") await connectPage(); else if (m[0] === "play") await playPage(m[1]); else if (m[0] === "usage") await usagePage(m[1]); else if (m[0] === "first") window.dsGuide.page(); else if (m[0] === "tools") location.replace("#/projects"); else home();
  } catch (e) { fail(e); if (mine === going && (m[0] === "c" || m[0] === "p")) { await load().catch(() => {}); home(); } }
}
addEventListener("hashchange", route); route();
