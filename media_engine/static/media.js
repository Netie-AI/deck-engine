/* Media Studio front end. No framework, the same shape as studio.js: an element helper, one state object, hash routes.
   #/ poster   #/picture   #/clip   #/voice   #/library   #/i/<id> one item.
   The poster on the right is the page that will be printed, laid out by the same rules (fit.js), so it is live. */
"use strict";
const { L } = window.dsShell;
const $ = (s, r = document) => r.querySelector(s);
const S = { info: null, mode: "poster", items: [], it: null, spec: null, brief: "", dirty: false, touched: {}, live: true, ver: null, job: null, route: "auto", paid: false, limit: 1, n: 2, draft: null, lint: null, clip: null, pic: null, voice: null, filter: "all" };

function h(tag, a, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(a || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") e.className = v; else if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (k === "html") e.innerHTML = v;   // static icon markup only
    else if (k === "style") e.setAttribute("style", v); else if (k in e && typeof v !== "string") e[k] = v; else e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat(9)) if (c !== null && c !== undefined && c !== false) e.append(c.nodeType ? c : String(c));
  return e;
}
const svg = (d) => `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const IC = { x: svg('<path d="M4 4l8 8M12 4l-8 8"/>'), plus: svg('<path d="M8 3v10M3 8h10"/>'), ok: svg('<path d="M3.5 8.5l3 3 6-7"/>'), bad: svg('<path d="M4.5 4.5l7 7M11.5 4.5l-7 7"/>'), warn: svg('<path d="M8 2.5l6 11H2zM8 6.5v3.2M8 11.6v.1"/>'),
  dl: svg('<path d="M8 2.5v7.5M4.8 7L8 10.2 11.2 7M3 13.5h10"/>'), star: svg('<path d="M8 2l1.8 3.8 4.2.5-3.1 2.9.8 4.1L8 11.3l-3.7 2 .8-4.1L2 6.3l4.2-.5z"/>'), bin: svg('<path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5"/>'),
  sound: svg('<path d="M3 6.5v3h2.5L9 12.5v-9L5.5 6.5zM11.5 6c1 1.2 1 2.8 0 4"/>'), play: svg('<path d="M5 3.5l7 4.5-7 4.5z"/>') };
const ic = (n) => h("span", { html: IC[n], style: "display:inline-flex" });
async function api(path, o = {}) {
  const i = { method: o.method || (o.body !== undefined || o.raw ? "POST" : "GET"), headers: {} };
  if (o.raw) i.body = o.raw; else if (o.body !== undefined) { i.headers["Content-Type"] = "application/json"; i.body = JSON.stringify(o.body); }
  let r; try { r = await fetch(path, i); } catch (e) { throw new Error(L("The studio is not answering. Is its window still open?", "本机程序没有回应，看看它的窗口是不是关了")); }
  const t = await r.text(); if (o.text && r.ok) return t;
  let j = null; try { j = t ? JSON.parse(t) : null; } catch (e) { /* not JSON */ }
  if (!r.ok) { const d = j && (j.error || j.detail); throw new Error((d && (d.error || (Array.isArray(d) ? d.map((x) => x.msg).join("; ") : d))) || `${r.status}`); }
  return j;
}
let tt = 0;
function toast(msg, bad, act) { document.querySelectorAll(".toast:not(.sh)").forEach((x) => x.remove()); const t = h("div", { class: "toast" + (bad ? " bad" : ""), role: bad ? "alert" : "status" }, msg, act ? h("button", { class: "btn sm", style: "margin-left:12px", onclick: () => { t.remove(); act[1](); } }, act[0]) : null); document.body.append(t); clearTimeout(tt); tt = setTimeout(() => t.remove(), bad ? 9000 : act ? 7000 : 3500); }
const later = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const zh = () => window.dsShell.lang() === "zh";
const money = (x) => "$" + (x < 10 ? x.toFixed(2) : x.toFixed(0));
const put = (el, ...kids) => { el.replaceChildren(...kids.flat(9).filter((x) => x !== null && x !== undefined && x !== false)); return el; };

/* ---------------------------------------------------------------- shell */
const MODES = [["poster", "Poster", "海报"], ["picture", "Picture", "图片"], ["clip", "Clip", "视频片段"], ["film", "Film", "整条短片"], ["voice", "Voice", "配音"], ["library", "Library", "素材库"]];      // film has its own page (/video/)
async function boot() {
  S.info = await api("/api/media/info"); $("#ver").textContent = "v" + S.info.version;
  theme(); addEventListener("hashchange", route); addEventListener("ds-lang", () => { chrome(); draw(); });
  addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { const b = $("#go"); if (b && !b.disabled) { e.preventDefault(); b.click(); } } });
  addEventListener("resize", later(() => paintStage(), 120));
  await recent(); route();
}
/** Films need ffmpeg. It comes by itself in the background; this asks for it now. */
async function getTool() {
  try { const r = await api("/api/media/ffmpeg", { body: {} }); window.dsShell.refresh(); if (r.job) return toast(L("Getting the film tool, 31 MB. The bottom left shows how far it is.", "正在取短片工具，31 MB，左下角能看到进度。")); S.info = await api("/api/media/info"); draw(); toast(S.info.ffmpeg ? L("The film tool is ready", "短片工具好了") : L("There is no ready-made film tool for this computer", "这台电脑没有现成的短片工具"), !S.info.ffmpeg); } catch (e) { toast(say2(e.message), true); }
}
addEventListener("ds-job", async (e) => { if (e.detail.engine !== "setup" || !S.info) return; S.info = await api("/api/media/info"); draw(); });
function chrome() {
  const m = S.it ? { poster: "poster", picture: "picture", clip: "clip", voice: "voice" }[S.it.kind] : S.mode;
  put($("#modes"), MODES.map(([k, en, z]) => h("button", { class: k === m ? "on" : "", role: "tab", "aria-selected": String(k === m), title: { clip: L("One shot, made by a model, billed per second", "一个镜头，由模型生成，按秒计费"), film: L("Several shots from your own lines, free", "多个镜头，用你自己的话来做，免费") }[k], onclick: () => { if (k === "film") { location.href = "/video/"; return; } location.hash = k === "poster" ? "#/" : `#/${k}`; } }, L(en, z))));
  $("#guide").textContent = L("How to use", "使用指南"); $("#recentH").textContent = L("Recent", "最近"); $("#newBtn").textContent = L("New poster", "新建海报");
  $("#hint").textContent = !S.info.plaza.on ? L("No key: free photos and own art", "没有 key：用免费照片和自带图形") : S.info.reader.on === false ? L("Text reader not installed: finished files are not read back", "没装文字识别：成品不会回读核对") : "";
}
function theme() {
  const el = $("#theme"); let cur = "auto"; try { cur = localStorage.getItem("ds-theme") || "auto"; } catch (e) { /* */ }
  const paint = () => el.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.v === cur));
  el.onclick = (e) => { const b = e.target.closest("button"); if (!b) return; cur = b.dataset.v; if (cur === "auto") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = cur; try { cur === "auto" ? localStorage.removeItem("ds-theme") : localStorage.setItem("ds-theme", cur); } catch (x) { /* */ } paint(); };
  paint();
}
async function recent() {
  S.items = await api("/api/media/items");
  put($("#recent"), S.items.length ? S.items.slice(0, 12).map((x) => h("a", { href: `#/i/${x.id}`, class: S.it && S.it.id === x.id ? "on" : "" }, x.thumb ? h("img", { class: "th", src: x.thumb, alt: "" }) : null,
    h("span", { class: "t" }, x.title || L("Untitled", "未命名")), h("span", { class: "m" }, L(...KIND[x.last === "clip" ? "clip" : x.kind]), x.score != null ? h("span", { class: "badge " + (x.fails ? "bad" : "good") }, x.fails ? L("check", "待改") : String(x.score)) : null)))
    : h("div", { class: "small muted", style: "padding:8px 10px" }, L("What you make appears here.", "做好的会出现在这里。")));
}
const KIND = { poster: ["Poster", "海报"], picture: ["Pictures", "图片"], clip: ["Clip", "视频"], voice: ["Voice", "配音"] };
async function route() {
  const m = location.hash.match(/^#\/(?:i\/([a-z0-9]{12})|(\w+))?/);
  clearTimeout(S.poll); S.job = null; document.querySelectorAll(".toast.bad").forEach((x) => x.remove());
  if (m && m[2] === "film") { location.replace("/video/"); return; }
  if (m && m[1]) {
    try { S.it = await api(`/api/media/items/${m[1]}`); } catch (e) { toast(say2(e.message), true); location.hash = "#/library"; return; }
    S.mode = S.it.kind; S.ver = null; S.live = !S.it.versions.length; S.dirty = false; S.draft = S.it.id;
    if (S.it.spec) { S.spec = structuredClone(S.it.spec); S.brief = S.it.brief; }
    if (S.it.job) watch(S.it.job);
  } else {
    let from = null; try { from = JSON.parse(sessionStorage.getItem("ds-say") || "null"); sessionStorage.removeItem("ds-say"); } catch (e) { /* the page opens empty */ }      // words said in a chat (work.js toMedia)
    if (from && from.text && m && m[2] === from.tool) { if (from.tool === "voice") S.voice = { text: from.text, voice: S.info.voices[0], speed: 1 }; else S.pic = { scene: from.text, size: "wide", style: "photo", n: 4, route: "generate" }; }
    S.it = null; S.mode = m && MODES.some((x) => x[0] === m[2]) ? m[2] : "poster";
    if (S.mode === "poster") { S.spec = null; S.brief = ""; S.draft = null; S.touched = {}; S.live = true; S.route = "auto"; }
  }
  chrome(); draw(); recent();
}
function draw() { ({ poster: posterView, picture: pictureView, clip: clipView, voice: voiceView, library: libraryView }[S.mode] || posterView)(); }

/* ---------------------------------------------------------------- jobs */
async function start(path, body) {
  const b = $("#go"); if (b) b.disabled = true;
  try { const r = await api(path, { body }); window.dsShell.refresh(); if (!S.it || S.it.id !== r.item) location.hash = `#/i/${r.item}`; else watch(r.job); }
  catch (e) { toast(say2(e.message), true); if (b) b.disabled = false; }
}
async function watch(id) {
  clearTimeout(S.poll);
  try { S.job = await api(`/api/jobs/${id}`); } catch (e) { S.job = null; return; }
  if (S.job.status === "running") { paintJob(); S.poll = setTimeout(() => watch(id), 900); return; }
  const j = S.job; S.job = null;
  if (j.status === "error") toast(say2(j.error), true);
  if (S.it) { S.it = await api(`/api/media/items/${S.it.id}`); if (S.it.spec) S.spec = structuredClone(S.it.spec); S.ver = null; S.live = !S.it.versions.length; S.dirty = false; }
  draw(); recent();
}
function paintJob() { const box = $("#job"); if (box) { const n = jobCard(); if (box.firstChild !== n || box.childNodes.length > 1) put(box, n); } const g = $("#go"); if (g) g.disabled = true; }
function jobCard() {
  if (!S.job) return null;
  return window.dsLive.card(S.job, { title: L("Working on it", "正在做"), tell: (t) => (zh() ? STAGE[t] || say2(t) : say2(t)) });
}
const STAGE = { "Read the brief": "读需求", "Find or make the picture": "找图或生成图", "Set the words, judge, build the files": "排字、核对、出文件", "Make the pictures and judge them": "生成图片并打分", "Film the poster": "把海报做成视频", "Make the clip": "生成视频", "Set the words and judge": "加字并核对", "Read the lines": "朗读" };

/* ---------------------------------------------------------------- shared pieces */
const pick = (opts, cur, on) => h("div", { class: "chips2" }, opts.map(([v, t, title]) => h("button", { type: "button", class: "pick" + (v === cur ? " on" : ""), "aria-pressed": String(v === cur), title, onclick: () => on(v) }, t)));
const seg = (opts, cur, on) => h("div", { class: "seg" }, opts.map(([v, t]) => h("button", { type: "button", class: v === cur ? "on" : "", onclick: () => on(v) }, t)));
const blk = (title, right, ...kids) => h("section", { class: "blk" }, h("h3", {}, title, right || null), ...kids);
function sceneBox(get, set, kind, secs) {
  const ta = h("textarea", { class: "field", rows: 4, "aria-label": L("Scene", "画面") }), meter = h("div", { class: "meter" }), tips = h("div", { class: "tips" });
  ta.value = get();
  let sug = "";
  const use = h("button", { type: "button", class: "btn sm", onclick: () => { if (sug) { ta.value = sug; set(sug); run(); } } }, L("Use the suggestion", "用建议句"));
  const run = async () => {
    let r; try { r = await api("/api/media/lint", { body: { scene: ta.value, kind, seconds: secs ? secs() : 5 } }); } catch (e) { return; }
    meter.className = "meter " + (r.score >= 80 ? "good" : r.score < 45 ? "low" : ""); sug = r.suggestion; use.disabled = !sug;
    put(meter, h("b", {}, String(r.score)), h("div", { class: "bar" }, h("i", { style: `width:${r.score}%` })), use);
    const o = r.taken_out;
    meter.hidden = !ta.value.trim();
    put(tips, ta.value.trim() && r.items.map((x) => h("span", { class: x.ok ? "" : "no", title: zh() ? x.tip_zh : x.tip_en }, x.ok ? (zh() ? x.zh : x.en) : (zh() ? x.tip_zh : x.tip_en))),
      o.words.length ? h("span", { class: "out" }, L("goes to the type layer, not the picture: ", "不进画面，用真字来排：") + o.words.join(", ")) : null,
      o.empty.length ? h("span", { class: "out" }, L("dropped, changes nothing: ", "已去掉，对画面没有作用：") + o.empty.join(", ")) : null);
  };
  const soon = later(run, 350); ta.oninput = () => { set(ta.value); soon(); };
  const write = h("button", { type: "button", class: "btn ghost sm", onclick: async () => { write.disabled = true; try { const r = await api("/api/media/scene", { body: { scene: ta.value || S.brief, kind, seconds: secs ? secs() : 5 } }); ta.value = r.scene; set(r.scene); run(); if (r.by === "rules") toast(L("No model key: filled in by rules", "没有模型 key：按规则补全")); } catch (e) { toast(say2(e.message), true); } write.disabled = false; } }, L("Write it for me", "帮我写"));
  run();
  return { write, box: h("div", { class: "blk" }, ta, meter, tips), run };
}
function payRow(kind, units, redraw) {
  const p = S.info.plaza; if (!p.on) return h("div", { class: "note", style: "display:block" }, L("No plaza key yet. Posters work without one: free photos and the engine's own art. To generate pictures and clips, add your key under Connections.", "还没有平台 key。海报不用 key 也能做：免费照片和自带图形。要生成图片和视频，到「连接」里填 key。"));
  const cb = h("input", { type: "checkbox", checked: S.paid, onchange: () => { S.paid = cb.checked; redraw(); } });
  const lim = h("input", { class: "field", type: "number", min: 0, step: .2, value: String(S.limit), oninput: () => { S.limit = Math.max(0, +lim.value || 0); redraw(); }, "aria-label": L("Most to spend", "最多花多少") });
  return h("div", { class: "pay" }, h("label", {}, cb, L("A paid key may be used, up to $", "可以用付费 key，最多 $")), lim);
}
async function costLine(el, kind, units, route) {
  const p = S.info.plaza; if (!p.on || route === "photo" || route === "own" || route === "upload") return put(el, h("b", {}, L("Free", "免费")));
  let e; try { e = await api("/api/media/estimate", { body: { kind, units } }); } catch (x) { return; }
  const c = e.cost == null ? L("price not known", "价格未知") : `${money(e.cost)}`;
  put(el, e.free ? [h("b", {}, L("Free key first. ", "先用免费 key。")), S.paid ? L(`Else a paid key, about ${c}, limit ${money(S.limit)}`, `不行再用付费 key，约 ${c}，上限 ${money(S.limit)}`) : L("No paid key will be used.", "不会用付费 key。")]
    : S.paid ? [h("b", {}, L("About ", "约 ") + c), L(`, limit ${money(S.limit)}`, `，上限 ${money(S.limit)}`)] : kind === "image" && route === "auto" ? [h("b", {}, L("Free", "免费")), L(": photos or own art", "：照片或自带图形")] : [h("b", {}, L("Needs your OK", "需要你同意")), L(": only paid keys are set", "：只有付费 key")]);
}
const ZH = [[/^all (\d+) pieces of text are on the page, letter for letter$/, "$1 处文字都在，一字不差"], [/^everything is inside the page$/, "没有出界"], [/^no text sits on other text$/, "没有压字"],
  [/^smallest type (\d+) px, limit (\d+)$/, "最小字号 $1，下限 $2"], [/^lowest contrast ([\d.]+):1, measured.*$/, "最低对比度 $1:1，按每行字背后的真实像素量"], [/^read back from the finished file: (\d+) of (\d+) found, title (\d+)%$/, "从成品里读回：$2 处认出 $1 处，标题 $3%"],
  [/^this is not a poster: .*$/, "这不像一张海报：请发整张图，短边至少 160 像素"], [/^this file is not a picture: .*$/, "这个文件不是图片：请发 PNG、JPG 或 WebP"],
  [/^no letters on it that nobody asked for$/, "没有多出来的字"], [/^the QR code opens (.*)$/, "二维码扫出 $1"], [/^PNG (\d+) x (\d+), PDF and PowerPoint opened again.*$/, "PNG $1 x $2；PDF 和 PowerPoint 重新打开过，里面是真字"],
  [/^every figure, date and link on it is in your brief$/, "图上的数字、日期、链接都来自你的原话"], [/^typed in later, not in your first brief: (.*)$/, "后来填的，原话里没有：$1"], [/^not in your words: (.*)$/, "你的原话里没有：$1"],
  [/^letters that nobody asked for: (.*)$/, "多出来的字：$1"], [/^too small to read.*$/, "字太小，看不清：把文字改短"], [/^hard to read on the picture: (.*)$/, "压在图上看不清：$1"], [/^the words do not fit this layout.*$/, "这个版式放不下这么多字：改短，或换大尺寸"],
  [/^overlap: (.*)$/, "压字：$1"], [/^runs off the page: (.*)$/, "出界：$1"], [/^the reader could not find: (.*)\. Look at it yourself$/, "没读回来：$1，请自己看一眼"], [/^the finished picture was not read back: .*$/, "没有装文字识别，成品没有回读"],
  [/^the QR code was computed.*$/, "二维码是算出来的，但这台电脑没法扫，请用手机试一下"], [/^the picture carries letters of its own: (.*)$/, "图里自带乱字：$1"], [/^the picture is busy where the words go$/, "放字的地方太花"], [/^the picture has no sharp edge anywhere$/, "整张图发糊"],
  [/^the picture is almost one single tone.*$/, "几乎是一片单色，没画出东西"], [/^(\d+)% of the picture is pure black or white$/, "$1% 是死黑或死白"], [/^kept the best of (\d+) pictures \((\d+) of 100\)$/, "$1 张里留了最好的一张（$2 分）"], [/^drawn by the engine$/, "用自带图形"],
  [/^a picture made earlier for the same scene.*$/, "同样的画面以前生成过，直接用，不花钱"], [/^no free key for the picture model: trying free photos$/, "图片模型没有免费 key，改找免费照片"], [/^photo search is offline.*$/, "找不到免费照片（没联网），用自带图形"], [/^this layout is type only.*$/, "这个版式只有字，不用图"],
  [/^order (\S+) placed with the (\w+) key(.*)$/, "已下单 $1，用 $2 key$3"], [/^version (\d+): score (\d+), (\d+) fail\(s\), (\d+) warning\(s\), (\d+) not checked$/, "第 $1 版：$2 分，$3 项不过，$4 项提醒，$5 项未检查"], [/^the plaza is (?:drawing|filming): (\d+) s$/, "平台正在做：$1 秒"],
  [/^asking for (\d+) pictures?$/, "正在要 $1 张图"], [/^judging picture (\d+) of (\d+)$/, "正在给第 $1/$2 张打分"], [/^laying out$/, "排版"], [/^reading the finished picture back$/, "回读成品核对"], [/^setting the words$/, "排字"], [/^frame (\d+) of (\d+)$/, "第 $1/$2 帧"], [/^score (\d+)$/, "$1 分"],
  [/^([\d.]+) s for ([\d.]+) s asked$/, "要 $2 秒，给了 $1 秒"], [/^(\d+) x (\d+) for (\S+) asked$/, "要 $3，给了 $1 x $2"], [/^no blank frame$/, "没有空白帧"], [/^it moves$/, "画面在动"], [/^almost nothing moves$/, "几乎不动"], [/^no letters of its own$/, "画面里没有乱字"], [/^the clip has letters of its own: (.*)$/, "视频里自带乱字：$1"],
  [/^'(.*)' read back from the finished clip: (\d+)%$/, "从成品读回「$1」：$2%"], [/^every word stands still for ([\d.]+) s$/, "字停住不动 $1 秒，看得完"], [/^([\d.]+) s, (\d+) x (\d+)(?:, (with|no) sound)?$/, "$1 秒，$2 x $3"], [/^(\d+) of (\d+) lines read, ([\d.]+) s in all$/, "$2 行读了 $1 行，共 $3 秒"],
  [/^only a free key may be used.*$/, "没有免费 key。要用付费 key，先在左边勾选并填上限"], [/^no key for the media models.*$/, "还没有 key，到「连接」里填"], [/^cannot reach the model plaza.*$/, "连不上模型平台：先连 VPN 或公司网络"], [/^the plaza (?:did not confirm|'s gateway broke off).*$/, "平台没有确认是否收单。为了不重复扣费没有再发，请先到平台任务列表看一眼"],
  [/^this would cost ([\d.]+), more than the ([\d.]+) you agreed to$/, "要花 $1，超过你同意的 $2"], [/^no picture was good enough.*$/, "没有一张够好。图都留在下面，自己挑一张，或改画面再来"]];
const say2 = (m) => { if (!zh() || !m) return m; for (const [a, b] of ZH) if (a.test(m)) return m.replace(a, b); return m; };
function outPane(...kids) { return h("aside", { class: "outp" }, ...kids); }
const verNow = () => (S.it && S.it.versions.length ? S.it.versions.find((v) => v.v === S.ver) || S.it.versions.at(-1) : null);
const fileUrl = (v, f, d) => `/api/media/items/${S.it.id}/files/${v.folder}/${f}${d ? "?download=1" : ""}`;
function checksBox(rep) {
  if (!rep) return null;
  const n = rep.checks.filter((c) => c.severity !== "pass").length;
  return h("div", { class: "blk" }, h("div", { class: "verdict" }, h("b", {}, String(rep.score)), rep.ok ? (n ? L("Good to use. Read the notes below.", "可以用，看一下下面的提醒。") : L("Every check passed.", "全部检查通过。")) : L("Not ready: fix what is red.", "还不能用：先改红色的。")),
    h("div", { class: "checks" }, [...rep.checks].sort((a, b) => ["fail", "warn", "skipped", "pass"].indexOf(a.severity) - ["fail", "warn", "skipped", "pass"].indexOf(b.severity)).map((c) => h("div", { class: c.severity }, ic(c.severity === "pass" ? "ok" : c.severity === "fail" ? "bad" : "warn"), h("span", {}, c.severity === "skipped" ? L("Not checked: ", "未检查：") : "", say2(c.msg))))));
}
const logBox = () => (S.it && S.it.log.length ? h("details", {}, h("summary", { class: "small muted", style: "cursor:pointer" }, L("Log", "日志")), h("div", { class: "log" }, S.it.log.slice().reverse().map((x) => h("div", { class: x.level }, h("time", {}, new Date(x.t * 1000).toTimeString().slice(0, 8)), h("span", {}, say2(x.msg)))))) : null);
function choose(accept = "image/png,image/jpeg,image/webp") { return new Promise((ok) => { const f = $("#file"); f.accept = accept; f.value = ""; f.onchange = () => ok(f.files[0] || null); f.click(); }); }

/* ---------------------------------------------------------------- poster */
const STARTS = [["训练课", "Training", "AI小课「十分钟做周报」\n时间：周四 12:30-13:00\n地点：5楼会议室\n主讲：\n带上自己的电脑", "Lunch class: a weekly report in ten minutes\nWhen: Thursday 12:30-13:00\nWhere: Level 5 meeting room\nSpeaker: \nBring your laptop"],
  ["通知", "Notice", "通知：机房停电检修\n时间：周六 22:00-次日 06:00\n地点：B栋三层机房\n请提前关停测试环境，确认备份已经完成。\n落款：", "Notice: power work in the server room\nWhen: Saturday 22:00 to Sunday 06:00\nWhere: Block B, level 3\nShut down test systems before then and confirm your backups.\nSigned: "],
  ["喜报", "Award", "喜报「交付之星」\n祝贺项目组\n落款：", "Award: \"Team of the month\"\nCongratulations to the project team\nSigned: "],
  ["战报", "Result", "战报「本月交付」\n交付 128 台服务器\n比计划提前 6 天", "Result: \"Delivered this month\"\n128 servers delivered\n6 days ahead of plan"],
  ["节日", "Greeting", "贺卡「冬至快乐」\n一碗汤圆，一屋子人\n落款：", "Card: \"Happy holidays\"\nThank you for a good year\nSigned: "],
  ["日程", "Schedule", "日程「项目工作坊」\n地点：5楼\n09:00 开场 | \n09:30-10:30 需求对齐 | \n10:45 现场演示 | \n12:00 午餐", "Schedule: \"Project workshop\"\nWhere: Level 5\n09:00 Welcome | \n09:30-10:30 Requirements | \n10:45 Live demo | \n12:00 Lunch"],
  ["招募", "Join us", "招募「周末志愿者」\n时间：周日 9:00\n地点：\n报名：", "Join us: \"Weekend volunteers\"\nWhen: Sunday 9:00\nWhere: \nSign up: "]];
const LONG = [["title", "Title", "标题"], ["subtitle", "Subtitle", "副标题"], ["kicker", "Line above", "眉题"], ["cta", "Call to action", "行动句"], ["sign", "Signed", "落款"], ["foot", "Small print", "页脚"]];
const FACTS = [["clock", "When", "时间"], ["map-pin", "Where", "地点"], ["user", "Speaker", "主讲"], ["users", "For", "对象"], ["send", "Sign up", "报名"], ["building", "Host", "主办"], ["check", "Bring", "请带"]];

const reread = later(async () => {
  if (S.mode !== "poster" || S.it) return;
  if (!S.brief.trim()) { S.spec = null; drawFields(); return paintStage(); }
  try {
    const r = await api("/api/media/read", { body: { brief: S.brief, want: S.touched } });
    if (S.it) return; S.spec = r.spec; S.dirty = false; S.remembered = r.remembered; drawFields(); paintStage();
  } catch (e) { toast(say2(e.message), true); }
}, 380);

function posterView() {
  const ta = h("textarea", { class: "field brief", id: "brief", placeholder: L("What is it for, and the words that must be on it. One thing per line.\nWhen: ...   Where: ...   Link: https://... (becomes a QR code)", "写清楚做什么用，以及必须出现的字，一行一件事。\n时间：…  地点：…  链接：https://…（会变成二维码）") });
  ta.value = S.brief; ta.oninput = () => { S.brief = ta.value; reread(); };
  put($("#view"), h("div", { class: "two" }, h("div", { class: "form" }, h("div", { class: "scroll" },
    S.it ? null : blk(L("Your words", "你的话"), S.info.model.available ? h("button", { type: "button", class: "btn sm", onclick: async (e) => {
      const b = e.currentTarget; if (!S.brief.trim()) return ta.focus(); b.disabled = true; b.textContent = L("Thinking", "想一想");
      try { const r = await api("/api/media/plan", { body: { brief: S.brief, want: S.touched } }); S.spec = r.spec; S.live = true; drawFields(); paintStage(); toast(r.note || L("Worded by the model. Check the fields.", "模型已排好字，请核对。"), !!r.note); } catch (x) { toast(x.message, true); }
      b.disabled = false; b.textContent = L("Let AI word it", "让 AI 排字"); } }, L("Let AI word it", "让 AI 排字")) : null, ta, h("div", { class: "chips2" }, STARTS.map(([z, e, bz, be]) => h("button", { type: "button", class: "pick", onclick: () => { ta.value = S.brief = L(be, bz); S.touched = {}; reread(); ta.focus(); } }, L(e, z))))),
    h("div", { id: "fields", style: "display:contents" })), h("div", { class: "mfoot" }, h("div", { class: "cost", id: "cost" }), h("span", { class: "sp" }), h("span", { class: "small muted" }, "Ctrl+Enter"), h("button", { class: "btn accent lg", id: "go", onclick: makePoster }))),
  outPane(h("div", { class: "stagebox", id: "stage" }), h("div", { class: "below", id: "below" }))));
  drawFields(); paintStage(); paintBelow();
}
function changed(k, v) { S.spec[k] = v; if (!S.it) S.touched[k] = v; S.live = true; }
function edited() { S.dirty = true; S.live = true; paintGo(); soonStage(); }
const soonStage = later(() => paintStage(), 160);
function paintGo() {
  const g = $("#go"); if (!g) return;
  g.disabled = !S.spec || !!S.job; g.textContent = S.it && S.it.versions.length ? L("Make a new version", "出新版本") : L("Make the poster", "生成海报");
  const needs = S.spec && S.info.layouts[S.spec.layout].pic, same = S.it && S.it.versions.length && !S.repic;
  const c = $("#cost"); if (c) needs && !same ? costLine(c, "image", S.n, S.route) : put(c, h("b", {}, L("Free", "免费")), same && needs ? L(": keeps the picture", "：沿用现在的图") : "");
}
function drawFields() {
  const box = $("#fields"); if (!box) return;
  const s = S.spec; if (!s) { put(box); return paintGo(); }
  const t = s.text;
  const inp = (get, set, f, ph) => { const i = h("input", { class: "field", "data-f": f, placeholder: ph || "" }); i.value = get() || ""; i.oninput = () => { set(i.value); edited(); }; return i; };
  const del = (fn) => h("button", { type: "button", class: "btn ghost icon", title: L("Remove", "删除"), "aria-label": L("Remove", "删除"), html: IC.x, onclick: () => { fn(); drawFields(); edited(); } });
  const rows = [];
  for (const [k, en, z] of LONG) if (t[k] !== undefined || k === "title") rows.push(h("div", { class: "wrow" }, h("label", {}, L(en, z)), inp(() => t[k], (v) => { t[k] = v; }, k), k === "title" ? h("span") : del(() => delete t[k])));
  if (t.figure) rows.push(h("div", { class: "wrow three" }, h("label", {}, L("Figure", "数字")), inp(() => t.figure.label, (v) => { t.figure.label = v; }, "figure.label"), inp(() => t.figure.value, (v) => { t.figure.value = v; }, "figure.value"), del(() => delete t.figure)));
  (t.facts || []).forEach((f, i) => rows.push(h("div", { class: "wrow" }, (() => { const x = h("select", { class: "field k", "aria-label": L("Kind", "类别") }, FACTS.map(([n, en, z]) => h("option", { value: n, selected: n === f.icon }, L(en, z)))); x.onchange = () => { f.icon = x.value; const r = FACTS.find((y) => y[0] === x.value); f.k = s.lang === "zh" ? r[2] : r[1]; edited(); }; return x; })(), inp(() => f.v, (v) => { f.v = v; }, `facts.${i}.v`), del(() => t.facts.splice(i, 1)))));
  (t.rows || []).forEach((r, i) => rows.push(h("div", { class: "wrow three" }, inp(() => r.at, (v) => { r.at = v; }, `rows.${i}.at`, "09:00"), inp(() => r.what, (v) => { r.what = v; }, `rows.${i}.what`, L("What", "内容")), inp(() => r.who, (v) => { r.who = v; }, `rows.${i}.who`, L("Who", "谁")), del(() => t.rows.splice(i, 1)))));
  (t.lines || []).forEach((_x, i) => rows.push(h("div", { class: "wrow" }, h("label", {}, i ? "" : L("Lines", "正文")), inp(() => t.lines[i], (v) => { t.lines[i] = v; }, `lines.${i}`), del(() => t.lines.splice(i, 1)))));
  if (s.link || S.linkOpen) rows.push(h("div", { class: "wrow" }, h("label", {}, L("QR link", "二维码链接")), (() => { const i = h("input", { class: "field", placeholder: "https://" }); i.value = s.link || ""; i.oninput = () => { if (!i.value || /^https?:\/\/\S+\.\S+/.test(i.value)) { s.link = i.value; edited(); } }; return i; })(), del(() => { s.link = ""; S.linkOpen = false; })));
  const add = (name, fn, f) => h("button", { type: "button", class: "pick", onclick: () => { fn(); drawFields(); edited(); const e = f && $(`#fields [data-f="${f()}"]`); if (e) e.focus(); } }, "+ ", name);
  const words = blk(L("Words, set as real type", "文字，用真字排版"), null, h("div", { class: "words" }, rows), h("div", { class: "chips2" },
    LONG.filter(([k]) => k !== "title" && t[k] === undefined).map(([k, en, z]) => add(L(en, z), () => { t[k] = ""; }, () => k)),
    (t.facts || []).length < 5 ? add(L("Time, place, person", "时间地点人"), () => { (t.facts = t.facts || []).push({ icon: "clock", k: s.lang === "zh" ? "时间" : "When", v: "" }); }, () => `facts.${t.facts.length - 1}.v`) : null,
    (t.lines || []).length < 8 ? add(L("Line", "正文"), () => { (t.lines = t.lines || []).push(""); }, () => `lines.${t.lines.length - 1}`) : null,
    add(L("Schedule row", "日程"), () => { (t.rows = t.rows || []).push({ at: "", what: "", who: "" }); if (s.layout !== "agenda") changed("layout", "agenda"); }, () => `rows.${t.rows.length - 1}.at`),
    t.figure ? null : add(L("Big figure", "大数字"), () => { t.figure = { value: "", label: "" }; changed("layout", "figure"); }, () => "figure.value"),
    s.link ? null : add(L("QR code", "二维码"), () => { S.linkOpen = true; }),
    h("button", { type: "button", class: "pick", onclick: async () => { const f = await choose(); if (!f) return; try { await ensureDraft(); await api(`/api/media/items/${S.draft}/upload?what=logo`, { raw: f }); if (S.it) S.it = await api(`/api/media/items/${S.it.id}`); edited(); toast(L("Logo added as it is", "Logo 原样放上")); } catch (e) { toast(say2(e.message), true); } } }, "+ Logo")));
  const okLay = (k) => (k === "agenda" ? (t.rows || []).length : k === "figure" ? t.figure : true);
  const lays = h("div", { class: "lays" }, Object.entries(S.info.layouts).filter(([k]) => okLay(k)).map(([k, v]) => h("button", { type: "button", class: "lay" + (s.layout === k ? " on" : ""), "aria-pressed": String(s.layout === k), "data-lay": k, onclick: () => { changed("layout", k); drawFields(); paintStage(); } }, h("span", { class: "mini" }), h("span", { class: "n" }, zh() ? v.zh : v.en))));
  const acc = h("input", { type: "color", value: (s.accent || S.info.palettes[s.palette][3]).toLowerCase(), "aria-label": L("Own colour", "自定颜色"), oninput: () => { changed("accent", acc.value.toUpperCase()); edited(); } });
  const look = blk(L("Look", "样子"), h("button", { type: "button", class: "btn sm", id: "like", title: L("Takes size, layout and colours. Its words and picture stay behind.", "只取尺寸、版式和颜色，它的字和图不会带过来"), onclick: likeThis }, L("Like this poster", "照着一张海报")), pick(Object.entries(S.info.sizes).map(([k, v]) => [k, zh() ? v.zh : v.en, `${v.w} x ${v.h}`]), s.size, (v) => { changed("size", v); drawFields(); paintStage(); }), lays,
    h("div", { class: "pals" }, Object.entries(S.info.palettes).map(([k, c]) => h("button", { type: "button", class: "pal" + (s.palette === k && !s.accent ? " on" : ""), title: k, "aria-label": k, onclick: () => { delete S.spec.accent; delete S.touched.accent; changed("palette", k); drawFields(); paintStage(); } }, h("i", { style: `background:${c[0]}` }), h("i", { style: `background:${c[3]}` }), h("i", { style: `background:${c[1]}` }))), h("label", { class: "acc" }, acc, L("Own colour", "自定")),
      S.remembered && Object.keys(S.remembered).length && !S.it ? h("span", { class: "small muted" }, L("Starts from what you chose last time. ", "沿用你上次的选择。"), h("a", { href: "#", onclick: async (e) => { e.preventDefault(); await api("/api/media/memory/forget", { method: "POST" }); S.remembered = null; reread(); } }, L("Forget", "不用"))) : null));
  let pic = null;
  if (S.info.layouts[s.layout].pic) {
    const routes = [["auto", L("Free first", "免费优先")], ["generate", L("Generate", "生成")], ["photo", L("Free photo", "免费照片")], ["own", L("Own art", "自带图形")], ["upload", L("My picture", "我的图")]];
    const sc = S.route === "auto" || S.route === "generate" ? sceneBox(() => s.scene, (v) => { s.scene = v; S.repic = true; S.dirty = true; if (!S.it) S.touched.scene = v; paintGo(); }, "image") : null;
    pic = blk(L("Picture, never holds the words", "画面，里面不放字"), sc && sc.write, pick(routes, S.route, async (v) => {
      if (v === "upload") { const f = await choose(); if (!f) return; try { await ensureDraft(); await api(`/api/media/items/${S.draft}/upload`, { raw: f }); if (S.it) S.it = await api(`/api/media/items/${S.it.id}`); } catch (e) { return toast(say2(e.message), true); } }
      S.route = v; S.repic = true; S.live = true; drawFields(); paintStage();
    }), sc ? [sc.box, h("div", { class: "pay" }, pick([["photo", L("Photo", "纪实照片")], ["still", L("Still life", "静物")], ["flat", L("Flat", "扁平插画")], ["paper", L("Paper cut", "剪纸")], ["clay", L("Clay", "黏土")]], s.style, (v) => { changed("style", v); S.repic = true; drawFields(); }), h("span", {}, L("Candidates", "候选")), seg([[1, "1"], [2, "2"], [4, "4"]], S.n, (v) => { S.n = v; drawFields(); })), payRow("image", S.n, paintGo)] : null,
      S.route === "photo" ? h("div", { class: "wrow" }, h("label", {}, L("Search words", "搜索词")), inp(() => s.query, (v) => { s.query = v; S.repic = true; }, "query"), h("span")) : null);
  }
  put(box, words, look, pic); paintGo(); minis();
}
async function likeThis() {
  const f = await choose(); if (!f) return; const b = $("#like"); b.disabled = true; b.textContent = L("Looking", "在看");
  try {
    const r = await api("/api/media/reference", { raw: f }), t = S.spec.text, ok = (k) => (k === "agenda" ? (t.rows || []).length : k === "figure" ? t.figure : true), lay = r.layouts.find(ok);
    delete S.spec.accent; delete S.touched.accent;
    for (const [k, v] of Object.entries({ ...r.look, layout: lay })) changed(k, v);
    S.dirty = true; drawFields(); paintStage(); const n = S.info.layouts[lay], z = S.info.sizes[r.look.size];
    toast(L(`Taken over: ${n.en}, ${z.en}, colours. Its words and picture were left behind.`, `已照着排：${n.zh}，${z.zh}，颜色。它的字和图没有带过来。`) + (r.reader ? "" : L(" No text reader here, so check the layout.", "这台电脑没有文字识别，版式请自己看一眼。")));
  } catch (e) { toast(say2(e.message), true); drawFields(); }
}
async function ensureDraft() { if (!S.draft) S.draft = (await api("/api/media/items", { body: { kind: "poster" } })).id; return S.draft; }
const strip = (s) => { const c = structuredClone(s), t = c.text; for (const k of Object.keys(t)) if (t[k] === "") delete t[k]; for (const k of ["lines"]) if (t[k]) t[k] = t[k].filter((x) => x.trim()); if (t.facts) t.facts = t.facts.filter((f) => f.v.trim()); if (t.rows) t.rows = t.rows.filter((r) => r.what.trim()); if (t.figure && !t.figure.value) delete t.figure; return c; };
async function page(spec) { return api("/api/media/html", { body: { spec: strip(spec), item: S.draft || (S.it && S.it.id), picture: S.route === "own" ? "none" : undefined }, text: true }); }
async function frame(box, spec, scale, click) {
  const z = S.info.sizes[spec.size], me = (box.turn = (box.turn || 0) + 1); let html; try { html = await page(spec); } catch (e) { return e.message; }
  if (box.turn !== me || !box.isConnected) return null;
  const f = h("iframe", { title: L("Poster", "海报"), sandbox: "allow-same-origin", tabindex: "-1", style: `width:${z.w}px;height:${z.h}px;transform:scale(${scale});visibility:hidden` });
  await new Promise((ok) => { f.onload = ok; f.srcdoc = html; box.append(f); });
  if (!f.contentDocument || box.turn !== me) { f.remove(); return null; }
  window.mediaFit(f.contentDocument);
  if (click) f.contentDocument.addEventListener("click", (e) => { const el = e.target.closest("[data-f]"); const i = el && $(`#fields [data-f="${el.dataset.f}"]`); if (i) { i.scrollIntoView({ block: "center", behavior: "smooth" }); i.focus({ preventScroll: true }); i.select(); } });
  f.style.visibility = "visible"; [...box.children].forEach((x) => x !== f && x.remove());
  return null;
}
const minis = later(async () => { for (const b of document.querySelectorAll(".lay")) { const m = $(".mini", b), z = S.spec && S.info.sizes[S.spec.size]; if (!z || !m.isConnected) return; const k = Math.max(m.clientWidth / z.w, m.clientHeight / z.h); await frame(m, { ...S.spec, layout: b.dataset.lay }, k); } }, 500);
let seq = 0;
async function paintStage() {
  const st = $("#stage"); if (!st || S.mode !== "poster") return;
  const v = verNow(), live = S.live || !v, s = live ? S.spec : v.spec, me = ++seq;
  if (!s) return put(st, h("div", { class: "big-empty" }, L("The poster appears here while you type. Nothing is spent until you press the button.", "边打字，海报边出现在这里。按下按钮之前不花钱。")));
  const z = S.info.sizes[s.size], pane = st.parentElement, W = pane.clientWidth - 36, H = Math.max(260, (innerWidth <= 900 ? innerHeight * .5 : pane.clientHeight * .62)), k = Math.min(W / z.w, H / z.h);
  const clipV = !live && v.kind === "clip";
  const tabs = h("div", { class: "tabs2" }, v ? seg([["live", L("Editing", "编辑中")], ["done", L("Finished file", "成品")]], live ? "live" : "done", (x) => { S.live = x === "live"; paintStage(); paintBelow(); }) : h("span", { class: "small muted" }, L("Live. Click a word to change it.", "实时预览，点字就能改。")),
    S.it && S.it.versions.length > 1 ? (() => { const x = h("select", { class: "field vers", "aria-label": L("Version", "版本") }, S.it.versions.slice().reverse().map((y) => h("option", { value: String(y.v), selected: y === v }, `v${y.v} ${y.label}`.slice(0, 34)))); x.onchange = () => { S.ver = +x.value; const y = verNow(); if (y.spec) S.spec = structuredClone(y.spec); S.live = false; drawFields(); paintStage(); paintBelow(); }; return x; })() : null);
  const css = `width:${Math.round(z.w * k)}px;height:${Math.round(z.h * k)}px`, old = live && st.dataset.live === s.size ? $(".canvas", st) : null;
  const cv = old || h("div", { class: "canvas" }); cv.setAttribute("style", css);
  st.dataset.live = live ? s.size : "";
  put(st, tabs, cv);
  if (live) { const err = await frame(cv, s, k, true); if (err && me === seq) put(cv, h("div", { class: "big-empty" }, err)); }
  else if (clipV) put(cv, h("video", { src: fileUrl(v, v.files[0]), controls: true, autoplay: true, muted: true, loop: true, playsinline: true }));
  else put(cv, h("img", { src: fileUrl(v, "poster.jpg"), alt: v.spec.text.title }));
}
function paintBelow() {
  const b = $("#below"); if (!b) return;
  const v = verNow(), it = S.it, jb = h("div", { id: "job" }, jobCard());
  if (!it) return put(b, jb);
  const pics = it.pictures.length > 1 || (it.pictures.length && !it.versions.length) ? h("div", { class: "blk" }, h("b", {}, L("Pictures", "候选图")), h("div", { class: "pgrid2" }, it.pictures.slice().reverse().map((p) => pcard(p, p.id === it.picked, () => act("change", { spec: strip(S.spec), picture: p.id }))))) : null;
  const say = h("input", { class: "field", placeholder: L('Say a change: "title: ...", "make it blue", "phone size"', "说一句改动：标题改成…、换成蓝色、手机长图") });
  const send = () => { if (say.value.trim()) act("change", { spec: strip(S.spec), say: say.value }); };
  say.onkeydown = (e) => { if (e.key === "Enter" && !e.ctrlKey && !e.metaKey) send(); };
  put(b, jb, !v && it.error ? h("div", { class: "note bad" }, say2(it.error)) : null, v ? [h("div", { class: "dl" }, v.files.map((f) => h("a", { class: "btn sm", href: fileUrl(v, f, true) }, ic("dl"), { png: "PNG", jpg: "JPG", pdf: "PDF", pptx: L("PowerPoint, editable", "PowerPoint 可编辑"), mp4: "MP4" }[f.split(".").pop()] || f)),
    h("button", { class: "btn sm", disabled: !!S.job, title: S.info.ffmpeg ? L("Free, made on this computer, about 30 s", "免费，本机生成，约 30 秒") : L("The first time it gets the film tool, 31 MB", "第一次会先取短片工具，31 MB"), onclick: () => (S.info.ffmpeg ? act("motion", { seconds: 6 }) : getTool()) }, ic("play"), L("Make it move", "做成视频")), it.picked ? deckBtn(it.picked) : null),
    h("div", { class: "say" }, say, h("button", { class: "btn", onclick: send, disabled: !!S.job }, L("Change", "改"))), checksBox(v.report)] : null, pics, logBox());
}
const act = (path, body) => start(`/api/media/items/${S.it.id}/${path}`, body);
function pcard(p, on, click) {
  const j = p.judged || {}, bad = (j.issues || [])[0];
  return h("button", { type: "button", class: "pcard" + (on ? " on" : ""), onclick: click }, h("img", { src: `/api/media/items/${S.it.id}/pictures/${p.id}-thumb.jpg`, alt: "", loading: "lazy" }), h("span", { class: "pm" }, h("b", {}, j.score != null ? `${j.score} / 100` : "", on ? " · " + L("in use", "在用") : ""), bad ? h("span", { class: "bad" }, say2(bad.msg)) : h("span", {}, { generated: L("generated", "生成"), photo: p.licence, upload: L("your picture", "你的图") }[p.from] || "")));
}
function makePoster() {
  const s = strip(S.spec); if (!s.text.title) return toast(L("A poster needs a title", "先写标题"), true);
  if (S.it && S.it.versions.length) { const b = { spec: s, paid: S.paid, limit: S.paid ? S.limit : null, n: S.n }; if (S.repic) b.route = S.route; S.repic = false; return act("change", b); }
  start("/api/media/posters", { brief: S.brief || s.text.title, item: S.draft, route: S.route, paid: S.paid, limit: S.paid ? S.limit : null, n: S.n, spec: s }); S.repic = false;     // what is on the screen is what is made
}
function deckBtn(pid) {
  return h("button", { class: "btn sm", onclick: async (e) => {
    const b = e.currentTarget; let ps; try { ps = await api("/api/projects"); } catch (x) { return toast(x.message, true); } ps = (ps.items || ps).slice(0, 12);
    if (!ps.length) return toast(L("Make a deck first, then put this on its cover", "先建一份胶片，再把图放到封面"), true);
    const sel = h("select", { class: "field", style: "height:30px;width:200px" }, h("option", { value: "" }, L("Cover of which deck?", "放到哪份胶片封面？")), ps.map((p) => h("option", { value: p.id }, p.title || p.id)));
    sel.onchange = async () => { try { await api(`/api/media/items/${S.it.id}/to-deck`, { body: { project: sel.value, picture: pid } }); toast(L("Set as the cover. Re-render that deck to see it.", "已设为封面，重新渲染那份胶片就能看到。")); } catch (x) { toast(x.message, true); } sel.replaceWith(b); }; b.replaceWith(sel); sel.focus();
  } }, L("Deck cover", "放到胶片封面"));
}

/* ---------------------------------------------------------------- picture */
const SCENES = [["机房", "Server room", "工程师在机房里核对机柜指示灯，左侧冷光，中景，金属机柜的细节", "An engineer checks the lights on a server rack, cool light from the left, medium shot, brushed metal"],
  ["会议", "Meeting", "四位同事围着木桌看一张图纸，窗边晨光，平视中景，自然表情", "Four colleagues around a wooden table reading a drawing, morning window light, eye level, natural faces"],
  ["城市", "City", "清晨的海边城市天际线，薄雾，低角度暖光，远景", "A harbour skyline at dawn, thin mist, low warm light, wide shot"],
  ["产品", "Product", "一台黑色服务器放在浅灰台面上，柔和侧光，45 度近景，细腻磨砂质感", "A black server on a pale grey table, soft side light, 45 degree close shot, fine matte texture"]];
function pictureView() {
  const o = (S.pic = S.pic || { scene: "", size: "wide", style: "photo", n: 4, route: "generate" }); if (S.it && !o.from) { o.scene = S.it.brief; }
  const sc = sceneBox(() => o.scene, (v) => { o.scene = v; go.disabled = !v.trim(); }, "image");
  const cost = h("div", { class: "cost" }), re = () => costLine(cost, "image", o.n, o.route);
  const go = h("button", { class: "btn accent lg", id: "go", disabled: !o.scene.trim() || !!S.job, onclick: () => start("/api/media/pictures", { brief: o.scene, opts: { size: o.size, style: o.style, n: o.n, route: o.route }, paid: S.paid, limit: S.paid ? S.limit : null }) }, L("Make pictures", "生成图片"));
  const it = S.it, out = it && it.pictures.length ? [h("div", { class: "pgrid2", style: "grid-template-columns:repeat(2,minmax(0,1fr))" }, it.pictures.map((p) => h("div", { class: "blk" }, pcard(p, p.id === it.picked, () => open(`/api/media/items/${it.id}/pictures/${p.file}`, "_blank")), h("div", { class: "dl" }, h("a", { class: "btn sm", href: `/api/media/items/${it.id}/pictures/${p.file}`, download: p.file }, ic("dl"), L("Save", "保存")), h("button", { class: "btn sm", onclick: () => { S.clip = { ...(S.clip || {}), first: `${it.id}/${p.id}`, scene: it.brief }; location.hash = "#/clip"; } }, L("Start a clip", "做成视频开头")), deckBtn(p.id))))), logBox()]
    : h("div", { class: "big-empty" }, S.job ? "" : L("Each picture is judged on arrival: letters in it, sharpness, blank areas. The best is marked.", "每张图到了就打分：有没有乱字、清不清楚、是不是空白，最好的会标出来。"));
  put($("#view"), h("div", { class: "two" }, h("div", { class: "form" }, h("div", { class: "scroll" }, blk(L("The scene", "画面"), sc.write, sc.box, o.scene.trim() ? null : h("div", { class: "chips2" }, SCENES.map(([z, e, bz, be]) => h("button", { type: "button", class: "pick", onclick: () => { o.scene = L(be, bz); pictureView(); } }, L(e, z))))),
    blk(L("Kind", "类型"), null, pick([["generate", L("Generate", "生成")], ["photo", L("Free photo, English words", "免费照片，用英文词")]], o.route, (v) => { o.route = v; pictureView(); }), pick([["photo", L("Photo", "纪实照片")], ["still", L("Still life", "静物")], ["flat", L("Flat", "扁平插画")], ["paper", L("Paper cut", "剪纸")], ["clay", L("Clay", "黏土")]], o.style, (v) => { o.style = v; pictureView(); }), pick(Object.entries(S.info.sizes).map(([k, v]) => [k, zh() ? v.zh : v.en]), o.size, (v) => { o.size = v; pictureView(); })),
    blk(L("How many", "几张"), seg([[1, "1"], [2, "2"], [4, "4"]], o.n, (v) => { o.n = v; pictureView(); }), payRow("image", o.n, re)), h("div", { class: "note" }, L("Words belong on a poster: they are set as real type there, so they are always right.", "要放字就去做海报：那里用真字排，不会写错。"))), h("div", { class: "mfoot" }, cost, h("span", { class: "sp" }), go)),
  outPane(h("div", { class: "below", style: "padding-top:18px" }, h("div", { id: "job" }, jobCard()), it && it.error && !it.pictures.length ? h("div", { class: "note bad" }, say2(it.error)) : null, out)))); re();
}

/* ---------------------------------------------------------------- clip */
/* The words of a clip at their real place and time, over a grey frame: free, before anything is ordered. */
function clipStage(o) {
  const tall = o.size.endsWith("9:16"), box = h("div", { class: "cstage" + (tall ? " tall" : "") }), t = h("div", { class: "ct" }), c = h("span"), bar = h("i"), tick = h("div", { class: "cticks" }), sc = h("div", { class: "cs" }), warn = h("div", { class: "small", style: "color:var(--bad)" });
  box.append(sc, t, h("div", { class: "cc" }, c), h("div", { class: "cbar" }, bar)); let t0 = performance.now();
  const step = () => {
    if (!box.isConnected) return; const s = o.seconds, at = ((performance.now() - t0) / 1000) % s, caps = o.captions.split("\n").map((x) => x.trim()).filter(Boolean), n = beats(s), i = Math.min(n - 1, Math.floor(at / s * n));
    const say = (el, v) => { if (el.textContent !== v) el.textContent = v; };
    // the same rule as film.layers: title from 0.4 s, captions share the time evenly
    say(t, o.title.trim().slice(0, 40)); t.style.opacity = t.textContent && at >= .4 && at < Math.min(s - .2, Math.max(2.4, Math.min(4.5, s * .7))) ? 1 : 0; t.style.bottom = caps.length ? "24%" : "12%";
    t.style.background = S.info.palettes[o.palette][3]; t.style.color = S.info.palettes[o.palette][4];
    say(c, caps.length ? caps[Math.min(caps.length - 1, Math.floor(at / s * caps.length))].slice(0, 80) : ""); warn.textContent = caps.length && s / caps.length < .8 ? L(`${caps.length} captions in ${s} s: too fast to read. Longer clip or fewer captions.`, `${s} 秒放 ${caps.length} 条字幕，太快看不清：加长或减少字幕。`) : ""; say(sc, o.steps[i] || o.scene.trim().slice(0, 60) || L("The scene", "画面"));
    bar.style.width = `${at / s * 100}%`; [...tick.children].forEach((x, k) => x.classList.toggle("on", k === i)); setTimeout(step, 120);
  };
  const ticks = () => put(tick, Array.from({ length: beats(o.seconds) }, (_, i) => h("span", {}, `${+(o.seconds / beats(o.seconds) * i).toFixed(1)} s`)));
  ticks(); setTimeout(step, 30);
  return { el: h("div", { class: "blk" }, h("span", { class: "small muted" }, L("Rehearsal: your words at their time. The picture comes from the model.", "预演：字幕按真实时间出现，画面由模型生成。")), box, tick, warn), ticks };
}
const beats = (s) => (s <= 3 ? 1 : s <= 6 ? 2 : s <= 10 ? 3 : 4);
function clipView() {
  const o = (S.clip = S.clip || {}); const d = { scene: "", seconds: 5, size: "720p-16:9", steps: [], camera: "", sound: "", title: "", captions: "", palette: "red", first: "" }; for (const k in d) if (o[k] === undefined) o[k] = d[k];
  if (S.it && S.it.clip && o.of !== S.it.id) { const c = S.it.clip; Object.assign(o, { of: S.it.id, scene: S.it.brief, seconds: c.seconds, size: c.size, steps: c.steps || [], camera: c.camera || "", sound: c.sound || "", title: (c.words || {}).title || "", captions: ((c.words || {}).captions || []).map((x) => x.text).join("\n") }); }
  const words = () => ({ title: o.title.trim(), captions: o.captions.split("\n").map((x) => x.trim()).filter(Boolean).map((text) => ({ text })) });
  const cost = h("div", { class: "cost" }), re = () => costLine(cost, "video", o.seconds, "generate");
  const sc = sceneBox(() => o.scene, (v) => { o.scene = v; go.disabled = !v.trim(); }, "video", () => o.seconds);
  const go = h("button", { class: "btn accent lg", id: "go", disabled: !o.scene.trim() || !!S.job || !S.info.plaza.on, onclick: () => start("/api/media/clips", { brief: o.scene, opts: { seconds: o.seconds, size: o.size, steps: o.steps.filter(Boolean), camera: o.camera, sound: o.sound, palette: o.palette, first: o.first || undefined, words: words() }, paid: S.paid, limit: S.paid ? S.limit : null }) }, L("Make the clip", "生成视频"));
  const lab = h("span", { class: "num" }, `${o.seconds} s`), steps = h("div", { class: "words" });
  const drawSteps = () => put(steps, Array.from({ length: beats(o.seconds) }, (_, i) => { const x = h("input", { class: "field", placeholder: [L("opens the rack door", "打开机柜门"), L("looks along the lights", "顺着指示灯看过去"), L("notes it on a tablet", "在平板上记下来"), L("closes the door", "关上柜门")][i] }); x.value = o.steps[i] || ""; x.oninput = () => { o.steps[i] = x.value; }; return h("div", { class: "wrow" }, h("label", {}, L(`Step ${i + 1}`, `第 ${i + 1} 步`)), x, h("span")); }));
  const rng = h("input", { type: "range", min: 1, max: 15, step: 1, value: String(o.seconds), "aria-label": L("Seconds", "秒数"), oninput: () => { o.seconds = +rng.value; lab.textContent = `${o.seconds} s`; drawSteps(); reh.ticks(); re(); } }); drawSteps();
  const f = (k, ph) => { const x = h("input", { class: "field", placeholder: ph }); x.value = o[k]; x.oninput = () => { o[k] = x.value; }; return x; };
  const cap = h("textarea", { class: "field", rows: 2, placeholder: L("One caption per line, shown one after another", "一行一条字幕，依次出现") }); cap.value = o.captions; cap.oninput = () => { o.captions = cap.value; };
  const it = S.it, v = verNow(), reh = clipStage(o);
  put($("#view"), h("div", { class: "two" }, h("div", { class: "form" }, h("div", { class: "scroll" },
    blk(L("The scene", "画面"), sc.write, sc.box, o.first ? h("div", { class: "chips2" }, h("span", { class: "badge acc" }, L("starts from a library picture", "从素材库的图开始")), h("button", { type: "button", class: "pick", onclick: () => { o.first = ""; clipView(); } }, L("Remove", "去掉"))) : null),
    blk(L("What happens", "发生什么"), lab, rng, steps, h("div", { class: "small muted" }, L("One change every 3 to 4 seconds. More than that turns to mush.", "每 3 到 4 秒只放一个变化，多了会糊。"))),
    blk(L("Camera and sound", "镜头和声音"), null, pick([["", L("Steady", "固定")], [L("slow push in", "镜头缓慢推近"), L("Push in", "推近")], [L("slow pull back", "镜头缓慢拉远"), L("Pull back", "拉远")], [L("follow shot, steady", "平稳跟拍"), L("Follow", "跟拍")], [L("slow pan to the right", "镜头缓慢右移"), L("Pan", "横移")]], o.camera, (x) => { o.camera = x; clipView(); }), f("sound", L("What is heard, e.g. quiet fan noise, footsteps", "听到什么，例如：轻微风扇声、脚步声")), pick(S.info.video_sizes.map((x) => [x, x]), o.size, (x) => { o.size = x; clipView(); })),
    blk(L("Words, set as real type", "文字，用真字排版"), it && v ? h("button", { class: "btn sm", disabled: !!S.job, onclick: () => act("words", words()) }, L("Set the words again, free", "只换字，免费")) : null, f("title", L("Title, optional", "标题，可不填")), cap), payRow("video", o.seconds, re)),
  h("div", { class: "mfoot" }, cost, h("span", { class: "sp" }), go)),
  outPane(h("div", { class: "below", style: "padding-top:18px" }, h("div", { id: "job" }, jobCard()), it && it.error && !v ? h("div", { class: "note bad" }, say2(it.error)) : null,
    v ? [h("video", { src: fileUrl(v, "clip.mp4"), controls: true, playsinline: true, style: "width:100%;max-height:60vh;background:#000;border-radius:10px" }), h("div", { class: "dl" }, v.files.map((x) => h("a", { class: "btn sm", href: fileUrl(v, x, true) }, ic("dl"), x.startsWith("clean") ? L("Without words", "无字版") : x.endsWith("srt") ? L("Subtitles", "字幕文件") : "MP4"))), checksBox(v.report), logBox()]
      : S.job ? null : [reh.el, h("div", { class: "note" }, L("Billed per second by the plaza. The price shows bottom left before you press. Want free? Make a poster, then press Make it move.", "平台按秒计费，按下之前左下角会显示价格。想免费：先做海报，再点「做成视频」。"))])))); re();
}

/* ---------------------------------------------------------------- voice */
const VOICE = { "知性女声": "Calm woman", "沉稳男声": "Steady man", "元气女声": "Lively woman", "少年音": "Young man" };
function voiceView() {
  const o = (S.voice = S.voice || { text: "", voice: S.info.voices[0], speed: 1 }), it = S.it, v = verNow(); if (it && o.of !== it.id) { o.of = it.id; o.text = it.brief; }
  const ta = h("textarea", { class: "field brief", placeholder: L("One line, one file. Each gets its start and end time.", "一行一个音频，自动给出起止时间。") }); ta.value = o.text;
  const sec = h("span", { class: "small muted num" }), n = () => { sec.textContent = L(`about ${Math.ceil(o.text.replace(/\s/g, "").length / 4.2)} s`, `约 ${Math.ceil(o.text.replace(/\s/g, "").length / 4.2)} 秒`); go.disabled = !o.text.trim() || !!S.job || !S.info.plaza.on; };
  const go = h("button", { class: "btn accent lg", id: "go", onclick: () => start("/api/media/voices", { brief: o.text, opts: { voice: o.voice, speed: o.speed }, paid: S.paid }) }, L("Read it", "开始朗读"));
  ta.oninput = () => { o.text = ta.value; n(); };
  put($("#view"), h("div", { class: "two" }, h("div", { class: "form" }, h("div", { class: "scroll" }, blk(L("Lines", "台词"), null, ta, sec), blk(L("Voice", "音色"), null, pick(S.info.voices.map((x) => [x, zh() ? x : VOICE[x] || x]), o.voice, (x) => { o.voice = x; voiceView(); }), seg([[.85, L("Slow", "慢")], [1, L("Normal", "正常")], [1.15, L("Fast", "快")]], o.speed, (x) => { o.speed = x; voiceView(); })), payRow("voice", 1, () => {})), h("div", { class: "mfoot" }, h("span", { class: "sp" }), go)),
  outPane(h("div", { class: "below", style: "padding-top:18px" }, h("div", { id: "job" }, jobCard()), it && it.error && !v ? h("div", { class: "note bad" }, say2(it.error)) : null, v ? [v.lines.map((x, i) => h("div", { class: "vline" }, h("span", { class: "num muted" }, String(i + 1)), h("span", {}, x.text, h("div", { class: "small muted num" }, `${x.from.toFixed(1)} - ${x.to.toFixed(1)} s`)), h("audio", { controls: true, preload: "none", src: fileUrl(v, x.file) }))), h("div", { class: "dl" }, v.files.map((x) => h("a", { class: "btn sm", href: fileUrl(v, x, true) }, ic("dl"), x))), checksBox(v.report)] : S.job ? null : h("div", { class: "big-empty" }, L("The lines play here.", "读好的音频会在这里。")))))); n();
}

/* ---------------------------------------------------------------- library */
async function libraryView() {
  await recent();
  const f = S.filter, rows = S.items.filter((x) => f === "all" || (f === "star" ? x.star : f === "clip" ? x.last === "clip" : x.kind === f && x.last !== "clip"));
  const card = (x) => {
    const st = h("button", { class: x.star ? "on" : "", title: L("Star", "收藏"), "aria-label": L("Star", "收藏"), html: IC.star, onclick: async (e) => { e.preventDefault(); try { await api(`/api/media/items/${x.id}/star`, { method: "PUT", body: { star: !x.star } }); libraryView(); } catch (er) { toast(er.message, true); } } });
    const rm = h("button", { title: L("Delete", "删除"), "aria-label": L("Delete", "删除"), html: IC.bin, onclick: async (e) => { e.preventDefault(); try { await api(`/api/media/items/${x.id}`, { method: "DELETE" }); libraryView(); toast(L("Moved to the trash folder", "已移到回收文件夹"), false, [L("Undo", "撤销"), async () => { await api(`/api/media/items/${x.id}/restore`, { method: "POST" }); libraryView(); }]); } catch (er) { toast(er.message, true); } } });
    return h("a", { class: "li", href: `#/i/${x.id}` }, h("span", { class: "im" }, x.thumb ? h("img", { src: x.thumb, alt: "", loading: "lazy" }) : ic(x.kind === "voice" ? "sound" : "warn")), h("span", { class: "nm" }, x.title || L("Untitled", "未命名")), h("span", { class: "mt" }, L(...KIND[x.last === "clip" ? "clip" : x.kind]), x.score != null ? ` · ${x.score}` : "", x.versions > 1 ? ` · v${x.versions}` : "", x.status === "error" ? " · " + L("failed", "失败") : ""), h("span", { class: "act" + (x.star ? " keep" : "") }, st, rm));
  };
  put($("#view"), h("div", { class: "lib" }, pick([["all", L("All", "全部")], ["poster", L("Posters", "海报")], ["picture", L("Pictures", "图片")], ["clip", L("Clips", "视频")], ["voice", L("Voice", "配音")], ["star", L("Starred", "收藏")]], f, (v) => { S.filter = v; libraryView(); }),
    rows.length ? h("div", { class: "lgrid" }, rows.map(card)) : h("div", { class: "big-empty" }, L("Nothing here yet.", "这里还没有内容。")), h("div", { class: "small muted" }, L("Files are on this computer: ", "文件在这台电脑上："), S.info.store)));
}
boot().catch((e) => put($("#view"), h("div", { class: "big-empty" }, e.message)));
