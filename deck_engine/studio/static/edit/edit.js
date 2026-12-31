/* The shell of the editors (docs/EDITORS.md): open, name, undo, redo, history, saved, download. What is inside belongs to the kind:
   /static/edit/<kind>.js calls edKind("sheet", async (ed) => ({ refresh(), tools: [nodes], key(e), leave(), save(button) })). save: this kind asks what to download itself.
   ed.step({...}) changes the file; nothing is kept in the page only. */
"use strict";
const $ = (s, r) => (r || document).querySelector(s);
const L = (zh, en) => (window.dsShell.lang() === "en" ? en : zh);
const both = (t) => { const p = String(t || "").split(" | "); return p.length === 2 ? L(p[0], p[1]) : t; };
function h(tag, a, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(a || {})) { if (v == null || v === false) continue; if (k.startsWith("on")) n[k] = v; else if (k === "value") n.value = v; else if (k === "html") n.innerHTML = v; else n.setAttribute(k, v === true ? "" : v); }
  for (const k of kids.flat(5)) if (k != null && k !== false) n.append(k.nodeType ? k : document.createTextNode(k));
  return n;
}
const svg = (d) => `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const EI = { back: svg('<path d="M10 3L5 8l5 5"/>'), undo: svg('<path d="M4 6.5h6a3.5 3.5 0 010 7H7"/><path d="M6.5 4L4 6.5 6.5 9"/>'), redo: svg('<path d="M12 6.5H6a3.5 3.5 0 000 7h3"/><path d="M9.5 4L12 6.5 9.5 9"/>'), hist: svg('<circle cx="8" cy="8" r="5.5"/><path d="M8 5v3.2l2 1.3"/>'), x: svg('<path d="M4 4l8 8M12 4l-8 8"/>') };
const EK = {}, edKind = (name, make) => { EK[name] = make; };
const ibtn = (icon, title, onclick, o) => h("button", { class: "e-ib", type: "button", title, "aria-label": title, html: icon, onclick, ...(o || {}) });
async function api(path, method, body, raw) {
  let r;
  try { r = await fetch(path, { method: method || "GET", headers: body && !raw ? { "Content-Type": "application/json" } : {}, body: body ? (raw ? body : JSON.stringify(body)) : undefined }); }
  catch (e) { throw new Error(L("连不上本机的程序，请看窗口是不是关了", "The program on this computer does not answer. Is its window closed?")); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { const d = j.detail || j; throw new Error(both(d.error || (typeof d === "string" ? d : "")) || L("没有做成，请再试一次", "That did not work, please try again")); }
  return j;
}
function toast(t, bad) { document.querySelectorAll(".e-toast").forEach((x) => x.remove()); const n = h("div", { class: "e-toast" + (bad ? " bad" : ""), role: bad ? "alert" : "status" }, t); document.body.append(n); setTimeout(() => n.remove(), bad ? 7000 : 2600); }
const ed = {
  id: null, m: null, on: null, line: Promise.resolve(), busy: 0, h, L, api, toast, ibtn, svg,
  view: (q) => api(`/api/edit/${ed.id}/view?` + new URLSearchParams(q || {})),
  /** One change of the file. Steps go one after the other; the page may draw the change at once and must redraw when it is refused. */
  step(step, o) {
    ed.busy++; bar();
    const p = ed.line.then(async () => { ed.m = await api(`/api/edit/${ed.id}/step`, "POST", { step, at: ed.m.now, by: o && o.by }); });
    ed.line = p.catch(() => {});
    return p.then(async () => { ed.busy--; bar(); if (!(o && o.quiet)) await ed.on.refresh(step); }, async (e) => { ed.busy--; ed.bad = e.message; bar(); toast(e.message, true); if (ed.on.refresh) await ed.on.refresh(null); throw e; });
  },
  async go(n) { await ed.line; ed.m = await api(`/api/edit/${ed.id}/go/${n}`, "POST"); bar(); hist(true); await ed.on.refresh(null); },
  /** One step back (-1) or on (1). What is typed but not sent yet (on.flush) goes first, so undo takes back the last thing he sees. */
  async by(d) { if (ed.on && ed.on.flush) ed.on.flush(); await ed.line; if (d < 0 ? ed.m.undo : ed.m.redo) await ed.go(ed.m.now + d); },
  /** A panel at the side (below on a phone). side(null) closes it. */
  side(title, ...kids) { const s = $("#side"); s.hidden = !title; if (title) s.replaceChildren(h("h2", {}, h("span", {}, title), ibtn(EI.x, L("关上", "Close"), () => ed.side(null))), ...kids.flat(5).filter(Boolean)); },
};
/** Back to where the file came from. What was changed goes along: it is the newest version in the chat, the one before stays above it. */
async function home() {
  const o = ed.m.origin; if (!o || !o.cid) { location.href = "/edit/"; return; }
  if (ed.on && ed.on.flush) ed.on.flush(); await ed.line;
  if (ed.m.now && ed.m.now !== ed.m.back) await api(`/api/work/projects/${o.pid}/chats/${o.cid}/hand/${ed.id}`, "POST");
  location.href = `/#/c/${o.pid}/${o.cid}`;
}
function bar() {
  const m = ed.m, fromChat = !!(m.origin && m.origin.cid), due = fromChat && m.now && m.now !== m.back;      // due: changes the chat does not have yet; Put it back is always there when it came from a chat
  const put = fromChat ? h("button", { type: "button", class: "btn sm" + (due ? " accent" : ""), "data-guide": "put-back", onclick: () => home().catch(oops) }, L("放回对话", "Put it back")) : null;
  const dl = h("a", { class: "btn sm" + (due ? "" : " accent"), "data-guide": "download", href: `/api/edit/${ed.id}/file`, onclick: async (e) => { if (ed.on && ed.on.save) { e.preventDefault(); return ed.on.save(e.currentTarget); } if (ed.on && ed.on.flush) ed.on.flush(); if (!ed.busy) return; e.preventDefault(); await ed.line; location.href = `/api/edit/${ed.id}/file`; } }, L("下载", "Download"));
  $("#top").replaceChildren(ibtn(EI.back, L("返回", "Back"), () => home().catch(oops)), h("span", { class: "name", title: m.name }, m.name),
    ibtn(EI.undo, m.undo ? L("撤销：", "Undo: ") + both(m.undo) : L("撤销", "Undo"), () => ed.by(-1).catch(oops), { disabled: !m.undo }), ibtn(EI.redo, m.redo ? L("重做：", "Redo: ") + both(m.redo) : L("重做", "Redo"), () => ed.by(1).catch(oops), { disabled: !m.redo }), ibtn(EI.hist, L("历史", "History"), () => ($("#side .e-hist") ? ed.side(null) : hist())),
    ...((ed.on && ed.on.tools) || []), h("span", { class: "sp" }), h("span", { class: "saved" + (ed.bad ? " bad" : ""), role: "status" }, ed.busy ? L("正在保存", "Saving") : ed.bad ? L("上一步没有存上", "The last step was not saved") : L("已保存", "Saved")), h("span", { class: "e-end" }, put, dl));
  if (!ed.busy) ed.bad = null;
}
const oops = (e) => toast(e.message, true);
function hist(only) {
  if (only && !$("#side .e-hist")) return;
  const m = ed.m, all = [{ n: 0, say: "打开时的样子 | As it was opened", at: null }, ...m.history].reverse();
  ed.side(L("历史", "History"), h("div", { class: "e-hist" }, all.map((s) => h("button", { type: "button", class: s.n > m.now ? "gone" : "", "aria-current": String(s.n === m.now), onclick: () => ed.go(s.n).catch(oops) }, both(s.say), s.at ? h("small", {}, new Date(s.at * 1000).toLocaleTimeString(L("zh-CN", "en-GB"), { hour: "2-digit", minute: "2-digit" }) + (s.by === "model" ? L(" · AI 改的", " · by AI") : "")) : null))));
}
const NAMED = () => ({ slides: "PowerPoint", sheet: "Excel", word: "Word", image: L("图片", "pictures") });
async function start() {
  const { files, kinds } = await api("/api/edit"), exts = Object.values(kinds).flat(), pick = $("#pick");
  const take = async (f) => { if (!f) return; try { const m = await api(`/api/edit?filename=${encodeURIComponent(f.name)}`, "POST", f, true); location.hash = "#/" + m.id; } catch (e) { oops(e); } };
  ed.take = take;
  pick.accept = exts.map((e) => "." + e).join(","); pick.onchange = () => { take(pick.files[0]); pick.value = ""; };
  const drop = h("button", { type: "button", class: "e-drop", onclick: () => pick.click(), ondragover: (e) => { e.preventDefault(); drop.classList.add("over"); }, ondragleave: () => drop.classList.remove("over"), ondrop: (e) => { e.preventDefault(); drop.classList.remove("over"); take(e.dataTransfer.files[0]); } }, h("b", {}, L("把文件拖到这里，或点一下选；截图可以直接粘贴", "Drop a file here, or click to choose. A screenshot can be pasted")), h("span", { title: exts.map((e) => "." + e).join(" ") }, Object.keys(kinds).map((k) => NAMED()[k] || k).join(L("、", ", "))));
  $("#top").replaceChildren(ibtn(EI.back, L("返回", "Back"), () => { location.href = "/"; }), h("span", { class: "name" }, L("自己动手改", "Edit by hand"))); ed.side(null);
  $("#main").replaceChildren(h("div", { class: "e-open" }, h("h1", {}, L("打开一个文件，直接改", "Open a file and change it")), h("p", {}, L("原来的文件不会动，每一步都能撤销。", "The original stays as it is. Every step can be undone.")), drop, h("div", { class: "e-rec" }, files.map((f) => h("a", { href: "#/" + f.id }, f.name, h("small", {}, new Date(f.at * 1000).toLocaleDateString(L("zh-CN", "en-GB"))))))));
  $("#chat").hidden = true;
}
async function beside() {
  const box = $("#chat"), o = (ed.m && ed.m.origin) || {};
  let chat = { pid: o.pid, cid: o.cid };
  try { const s = JSON.parse(sessionStorage.getItem("ds-edit-chat") || "null"); if (s && s.pid) chat = { pid: s.pid, cid: s.cid || chat.cid }; } catch (e) { /* private window */ }
  if (!chat.pid || !chat.cid) { box.hidden = true; return; }
  box.hidden = false;
  const paint = async () => {
    const v = await api(`/api/work/projects/${chat.pid}/chats/${chat.cid}`).catch(() => null);
    if (!v) { box.hidden = true; return; }
    const ta = h("textarea", { class: "field", rows: 3, "aria-label": L("在对话里说一句", "Say a line in the chat") });
    const send = h("button", { class: "btn sm primary", type: "button", onclick: async () => { if (!ta.value.trim()) return; await api(`/api/work/projects/${chat.pid}/chats/${chat.cid}/say`, "POST", { text: ta.value.trim(), files: [] }); ta.value = ""; await paint(); } }, L("发送", "Send"));
    box.replaceChildren(h("h2", {}, L("对话", "Chat")), h("div", { class: "e-msgs" }, (v.chat.messages || []).slice(-12).map((m) => h("div", { class: "e-msg" }, m.text || ""))), ta, send, h("a", { class: "small", href: `/#/c/${chat.pid}/${chat.cid}` }, L("回到对话", "Back to the chat")));
  };
  await paint();
}
async function route() {
  if (ed.on && ed.on.leave) ed.on.leave();
  ed.on = null; const id = (location.hash.match(/^#\/([0-9a-f]{12})$/) || [])[1];
  try {
    if (!id) return await start();
    ed.id = id; ed.m = await api("/api/edit/" + id); document.title = ed.m.name; bar(); ed.side(null); $("#main").replaceChildren(h("div", { class: "e-open" }, h("p", {}, L("正在打开", "Opening"))));
    if (!EK[ed.m.kind]) await new Promise((ok, no) => { const s = h("script", { src: `/static/edit/${ed.m.kind}.js`, onload: ok, onerror: () => no(new Error(L("这种文件的编辑器还没有装好", "The editor of this kind of file is missing"))) }); document.head.append(s); if (["sheet", "word", "slides", "image"].includes(ed.m.kind)) document.head.append(h("link", { rel: "stylesheet", href: `/static/edit/${ed.m.kind}.css` })); });
    ed.on = await EK[ed.m.kind](ed, $("#main")); bar(); await ed.on.refresh(null); await beside();
  } catch (e) { $("#main").replaceChildren(h("div", { class: "e-open" }, h("h1", {}, L("打不开", "It does not open")), h("p", {}, e.message), h("p", {}, h("a", { href: "/edit/" }, L("打开别的文件", "Open another file"))))); }
}
addEventListener("keydown", (e) => {
  if (!ed.on) return;
  if (ed.on.key && ed.on.key(e)) { e.preventDefault(); return; }
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable;
  if (!(e.ctrlKey || e.metaKey) || typing) return;
  const k = e.key.toLowerCase();
  if (k === "z" && !e.shiftKey && ed.m.undo) { e.preventDefault(); ed.by(-1).catch(oops); } else if ((k === "y" || (k === "z" && e.shiftKey)) && ed.m.redo) { e.preventDefault(); ed.by(1).catch(oops); } else if (k === "s") { e.preventDefault(); toast(L("每一步都已经存好了", "Every step is already saved")); }
});
/** A screenshot pasted on the opening page is opened like a file. */
addEventListener("paste", (e) => { const f = !ed.on && $(".e-drop") && [...e.clipboardData.files][0]; if (!f) return; e.preventDefault(); const at = new Date(), two = (n) => String(n).padStart(2, "0"); ed.take(/^image\.\w+$/.test(f.name) ? new File([f], L("截图", "Screenshot") + ` ${two(at.getMonth() + 1)}-${two(at.getDate())} ${two(at.getHours())}${two(at.getMinutes())}.${f.type === "image/jpeg" ? "jpg" : "png"}`, { type: f.type }) : f); });
addEventListener("hashchange", route); addEventListener("ds-lang", route);
route();
