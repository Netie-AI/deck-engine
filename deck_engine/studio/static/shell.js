/* The one shell of the studio. Every page has the same left side: new chat, projects, results, then More for the rest, then
   what this page lists, then one foot (what runs now, and a menu for language and look). A new page is one line in NAV or MORE.
   An editor's page has <nav class="engines"> where the navigation goes; the front page (work.js) places nav() and foot() itself. */
(() => {
  "use strict";
  const I = (d) => `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const NAV = [
    ["chat", "/", "New chat", "新对话", I('<path d="M8 3v10M3 8h10"/>')],
    ["projects", "/#/projects", "Projects", "项目", I('<path d="M2 4.5A1.5 1.5 0 013.5 3h3L8 4.5h4.5A1.5 1.5 0 0114 6v5.5a1.5 1.5 0 01-1.5 1.5h-9A1.5 1.5 0 012 11.5z"/>')],
    ["library", "/#/library", "Results", "成果", I('<rect x="2.5" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="9" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="2.5" y="9" width="4.5" height="4.5" rx="1"/><rect x="9" y="9" width="4.5" height="4.5" rx="1"/>')],
  ];
  const EDITORS = [
    ["deck", "/deck/", "Slides", "胶片", I('<rect x="1.8" y="2.5" width="12.4" height="8.5" rx="1.2"/><path d="M8 11v2.6M5.4 13.6h5.2M5 7.8V6.4M8 7.8V5M11 7.8V6"/>')],
    ["doc", "/doc/", "Documents", "文档", I('<path d="M4 1.8h5l3 3v9.4H4z"/><path d="M6 8h4M6 10.6h4M9 1.8v3h3"/>')],
    ["book", "/doc/workbook/", "Workbooks", "表格", I('<rect x="2" y="2.5" width="12" height="11" rx="1.4"/><path d="M2 6h12M2 9.7h12M6.2 6v7.5"/>')],
    ["app", "/app/", "Apps", "应用", I('<rect x="2" y="2.5" width="12" height="11" rx="1.4"/><path d="M2 5.6h12M5.4 8.4h2.2v2.6H5.4zM10 8.6h1.6M10 10.8h1.6"/>')],
    ["media", "/media/", "Posters and video", "海报和视频", I('<rect x="1.8" y="2.8" width="12.4" height="10.4" rx="1.4"/><path d="M2.4 11.4l3.2-3.3 2.4 2.3 2.2-2 3.4 3.2"/><circle cx="6" cy="5.9" r="1"/>')],
  ];
  const MORE = [
    ["play", "/#/play", "Examples and guide", "示例和教程", I('<path d="M8 4.2C6.6 3.2 4.6 2.9 2.2 3v9.4c2.4-.1 4.4.2 5.8 1.2 1.4-1 3.4-1.3 5.8-1.2V3c-2.4-.1-4.4.2-5.8 1.2zM8 4.2v9.4"/>')],
    ["custom", "/#/skills", "Skills, memory, connections", "技能、记忆、连接", I('<path d="M2.5 5h7M12.5 5h1M2.5 11h1M6.5 11h7"/><circle cx="11" cy="5" r="1.5"/><circle cx="5" cy="11" r="1.5"/>')],
    ["memory", "/memory/", "Memory map", "记忆地图", I('<path d="M3 4.5h10v8H3z"/><path d="M5.5 7h5M5.5 9.5h3.5"/>')],
    ["knowledge", "/knowledge/", "Knowledge", "知识", I('<path d="M3 13V3.8A1.3 1.3 0 014.3 2.5H13v9H4.3A1.3 1.3 0 003 12.8a1.2 1.2 0 001.3 1H13"/><path d="M5.8 5.5h4.4M5.8 8h3"/>')],
    ["edit", "/edit/", "Open and change a file", "打开文件直接改", I('<path d="M8.5 13.5h5"/><path d="M10.6 2.9a1.4 1.4 0 012 2L5.4 12.1l-2.9.8.8-2.9z"/>')],
    ...EDITORS,
  ];
  const DOTS = I('<path d="M3.5 8h.01M8 8h.01M12.5 8h.01"/>'), CHEV = I('<path d="M6 4l4 4-4 4"/>'), MENU = I('<path d="M2.5 4.5h11M2.5 8h11M2.5 11.5h11"/>');
  const get = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const put = (k, v) => { try { v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (e) { /* private window: the choice lasts for this page */ } };
  let said = null;
  /* The language, one rule for every page: the choice somebody made, else English in an English browser, else Chinese. */
  const lang = window.dsLang = () => { const v = said || get("ds-lang"); return v === "zh" || v === "en" ? v : (navigator.language || "").toLowerCase().startsWith("en") ? "en" : "zh"; };
  const L = (en, zh) => (lang() === "zh" ? zh : en);
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; };
  const path = location.pathname, front = path === "/";

  function current() {
    if (front) { const h = location.hash; return !h || h === "#/" ? "chat" : /^#\/(projects|p\/)/.test(h) ? "projects" : h.startsWith("#/library") ? "library" : h.startsWith("#/play") ? "play" : /^#\/(skills|memory|connect)/.test(h) ? "custom" : ""; }
    if (path.startsWith("/cases")) return "projects";
    if (path.startsWith("/annotate")) return "media";
    if (path.startsWith("/video")) return "media";              // the film page is a part of posters and video
    if (path.startsWith("/memory")) return "memory";
    if (path.startsWith("/knowledge")) return "knowledge";
    if (path.startsWith("/edit")) return "edit";
    return ([...EDITORS].sort((a, b) => b[1].length - a[1].length).find((t) => path.startsWith(t[1])) || [""])[0];
  }
  function link(t, on) {
    const a = el("a", t[0] === on ? "on" : ""); a.href = t[1]; a.dataset.guide = "nav-" + t[0]; a.innerHTML = t[4]; a.append(el("span", "", L(t[2], t[3])));
    if (t[0] === on) a.setAttribute("aria-current", "page");
    return a;
  }
  /** The navigation, the same on every page. */
  function nav() {
    const on = current(), box = el("nav", "engines shell"), here = MORE.some((t) => t[0] === on), kept = get("ds-more");
    box.setAttribute("aria-label", L("Main", "主导航"));
    const list = el("div", "sh-ed sh-more-list"), head = el("button", "sh-more"); head.type = "button"; head.dataset.guide = "nav-more"; head.innerHTML = CHEV; head.append(el("span", "", L("More", "更多")));
    head.title = L("Examples, skills, editors and the other pages", "示例、技能、编辑页和其他页");
    const open = (b) => { list.hidden = !b; head.setAttribute("aria-expanded", String(b)); };
    head.onclick = () => { open(list.hidden); put("ds-more", list.hidden ? "0" : "1"); };
    list.append(...MORE.map((t) => link(t, on))); open(here || kept === "1");
    box.append(...NAV.map((t) => link(t, on)), head, list);
    window.dsShell.openMore = () => open(true);
    return box;
  }

  /* ---------- what runs, on any page */
  const WHERE = { chat: (j) => `/#/c/${j.project}/${j.chat}`, deck: (j) => (j.project ? `/deck/#/p/${j.project}` : "/deck/"), doc: (j) => `/doc/#/p/${j.project}`, workbook: (j) => `/doc/workbook/#${j.project}`, app: (j) => `/app/#/p/${j.project}`, media: (j) => `/media/#/i/${j.project}`, film: (j) => `/video/#/p/${j.project}`, usage: (j) => `/#/usage/${j.project}`, setup: () => "/media/", knowledge: () => "/knowledge/", cases: (j) => `/cases/#${j.kind === "learn" ? "t" : "p"}/${j.project}` };
  const NAME = { chat: ["Chat", "对话"], deck: ["Slides", "胶片"], doc: ["Document", "文档"], workbook: ["Workbook", "表格"], app: ["App", "应用"], media: ["Poster and video", "海报和视频"], film: ["Film", "短片"], usage: ["Comparing keys", "比较 key"], setup: ["Film tool", "短片工具"], knowledge: ["Knowledge", "知识"], cases: ["Project deck", "项目胶片"] };
  const name = (j) => L(...(NAME[j.engine] || NAME.deck)), where = (j) => (WHERE[j.engine] || WHERE.deck)(j);
  let rows = [], known = null, btn = null, pop = null, timer = 0;
  const since = (t) => { const s = Math.max(0, Date.now() / 1000 - t); return s < 60 ? `${Math.floor(s)} s` : `${Math.floor(s / 60)} min`; };
  let got = 0, ready = "";
  const far = (j) => window.dsLive.at(j, got);
  /** The browser tab says how far the work is, also while the person reads something else. */
  function tab(run) {
    const bare = document.title.replace(/^(?:\d+% · |… · |✓ )+/, "");
    const p = run.length ? far(run[0]).pct : null, t = (run.length ? (p == null ? "… · " : `${Math.floor(p)}% · `) : ready) + bare;
    if (document.title !== t) document.title = t;
  }
  function paint() {
    const run = rows.filter((j) => j.status === "running");
    tab(run);
    if (!btn) return;
    btn.classList.toggle("busy", run.length > 0);
    btn.lastChild.textContent = run.length > 1 ? L(`${run.length} running`, `${run.length} 件在做`) : run.length ? one(run[0]) : L("Nothing running", "没有在做的事");
    if (!pop || pop.dataset.what !== "jobs") return;
    pop.replaceChildren(el("h3", "", L("Last hour", "最近一小时")), ...(rows.length ? rows.map((j) => {
      const a = el("a"), b = el("b", "", `${name(j)}${j.label ? " · " + j.label : ""}`); a.href = where(j);
      b.append(el("em", j.status === "error" ? "bad" : j.status === "done" ? "good" : "", j.status === "running" ? (far(j).left == null ? `${j.of ? `${j.done}/${j.of} · ` : ""}${since(j.created)}` : `${Math.floor(far(j).pct)}% · ${window.dsLive.leftText(far(j).left)}`) : j.status === "error" ? L("failed", "没做成") : L("done", "做好了")));
      a.append(b); const s = j.error || j.now; if (s) a.append(el("small", "", s)); a.onclick = close; return a;
    }) : [el("small", "", L("What you make shows up here, from every page.", "在哪一页做的都会出现在这里。"))]));
  }
  const one = (j) => { const t = far(j); return `${name(j)}${t.pct == null ? L(": working", "：正在做") : ` ${Math.floor(t.pct)}%`}${t.left == null || t.left < 4 ? "" : ` · ${L(`${window.dsLive.span(t.left)} left`, `还要 ${window.dsLive.span(t.left)}`)}`}`; };
  function close() { pop?.remove(); pop = null; removeEventListener("pointerdown", away, true); }
  const away = (e) => { if (pop && !pop.contains(e.target) && !e.target.closest(".sh-row")) close(); };
  function openPop(what, from) {
    const same = pop && pop.dataset.what === what; close(); if (same) return null;
    pop = el("div", "sh-pop"); pop.dataset.what = what; document.body.append(pop);
    const r = from.getBoundingClientRect(); pop.style.left = "12px"; pop.style.bottom = `${innerHeight - r.top + 8}px`;
    addEventListener("pointerdown", away, true); return pop;
  }
  function done(j) {
    if (j.engine === "knowledge" && current() === "knowledge") return;       // that page tells it itself
    if ((j.engine === "chat" ? location.hash.includes(j.chat) : j.engine === current()) && location.hash.includes(j.project || "\0")) return;       // it is on the screen
    document.querySelectorAll(".toast.sh").forEach((x) => x.remove());
    const a = el("a", "toast sh" + (j.status === "error" ? " bad" : ""), `${name(j)}${j.label ? " · " + j.label : ""}: ${j.status === "error" ? L("not made", "没做成") : L("ready, open it", "好了，打开看看")}`);
    a.href = where(j); a.setAttribute("role", "status"); document.body.append(a); setTimeout(() => a.remove(), 9000);
  }
  async function poll() {
    clearTimeout(timer);
    if (!document.hidden || rows.some((j) => j.status === "running")) {
      try {
        const r = await fetch("/api/activity" + (document.hidden ? "" : "?seen=1")); if (r.ok) { rows = await r.json(); got = Date.now(); }
        const now = new Map(rows.map((j) => [j.id, j.status]));
        if (known) for (const j of rows) if (known.get(j.id) === "running" && j.status !== "running") { if (document.hidden) ready = "✓ "; dispatchEvent(new CustomEvent("ds-job", { detail: j })); done(j); }
        known = now; paint();
      } catch (e) { /* the studio is restarting: the next round finds it */ }
    }
    timer = setTimeout(poll, rows.some((j) => j.status === "running") ? 1800 : 9000);
  }

  /* ---------- the foot: is a model connected, then one row */
  let ai = null;
  async function askModel() { try { const r = await fetch("/api/info"); if (r.ok) ai = (await r.json()).model; } catch (e) { return; } document.querySelectorAll(".sh-model").forEach((a) => a.replaceWith(model())); }
  function model() {
    const a = el("a", "model sh-model"); a.href = "/#/connect"; a.dataset.guide = "key-link"; const on = ai && ai.available;
    a.append(el("span", "dot " + (on ? "ok" : ai ? "off" : "")), el("span", "lbl", on ? L("Model connected", "模型已连上") : ai ? L("No model yet: add your key", "还没连模型，点这里填 key") : L("Checking the model", "正在检查模型")));
    if (on) a.title = [ai.provider_label, ai.llm_model || ai.model].filter(Boolean).join(" · ");
    return a;
  }
  /* First steps (guide.js on the front page): how many levels are done, on every page */
  let steps = null;
  async function askSteps() { try { const r = await fetch("/api/work/guide"); if (r.ok) steps = await r.json(); } catch (e) { return; } document.querySelectorAll(".sh-first").forEach((a) => a.replaceWith(first())); }
  function first() { const a = el("a", "sh-first", L("First steps", "入门")); a.href = "/#/first"; a.hidden = !steps; a.append(el("b", "", steps ? `${Object.keys(steps.done).length}/${steps.of}` : "")); return a; }
  function setTheme(v) { if (v === "auto") { delete document.documentElement.dataset.theme; put("ds-theme", null); } else { document.documentElement.dataset.theme = v; put("ds-theme", v); } }
  function choice(label, opts, now, set) {
    const row = el("div", "sh-set"), seg = el("div", "seg"); row.append(el("span", "", label), seg);
    for (const [v, t] of opts) { const b = el("button", v === now() ? "on" : "", t); b.type = "button"; b.onclick = () => { set(v); [...seg.children].forEach((x) => x.classList.toggle("on", x === b)); }; seg.append(b); }
    return row;
  }
  function row() {
    const f = el("div", "sh-foot"); f.append(first(), model());
    const r = el("div", "sh-row"); btn = el("button", "sh-act"); btn.type = "button"; btn.append(el("i"), el("span"));
    btn.onclick = () => { if (openPop("jobs", r)) paint(); };
    const more = el("button", "sh-lang"); more.type = "button"; more.innerHTML = DOTS; more.title = L("Language and look", "语言和外观"); more.setAttribute("aria-label", more.title);
    more.onclick = () => { const p = openPop("menu", r); if (!p) return;
      p.append(choice(L("Language", "语言"), [["zh", "中文"], ["en", "English"]], lang, (v) => { said = v; put("ds-lang", v); close(); if (english) return location.reload(); mount(); dispatchEvent(new CustomEvent("ds-lang", { detail: v })); }),
        choice(L("Look", "外观"), [["light", L("Light", "浅色")], ["auto", L("System", "跟随系统")], ["dark", L("Dark", "深色")]], () => get("ds-theme") || "auto", setTheme));
      const a = el("a", "", L("Connect a model", "连接模型")); a.href = "/#/connect"; a.onclick = close; p.append(a);
      const u = el("a", "", L("Usage", "用量")); u.href = "/#/usage"; u.dataset.guide = "usage"; u.onclick = close; p.append(u); };
    r.append(btn, more); f.append(r); paint(); return f;
  }
  /** Puts the shell into a page that has <nav class="engines">. */
  function mount() {
    const box = document.querySelector("nav.engines"); if (!box || front) return;
    document.documentElement.lang = lang() === "zh" ? "zh-CN" : "en";
    box.replaceWith(nav());
    const b = document.querySelector(".side .brand"); if (b) { b.href = "/"; b.querySelector("b").textContent = "Deck Studio"; }
    const side = document.querySelector(".side"); let f = side.querySelector(".side-foot"); if (!f) { f = el("div", "side-foot"); side.append(f); }
    f.querySelector(".sh-foot")?.remove(); f.append(row());
  }
  /** Narrow windows: the side slides in over the page. */
  function drawer() {
    const b = el("button", "sh-menu"); b.type = "button"; b.innerHTML = MENU; b.dataset.guide = "menu"; b.setAttribute("aria-label", L("Menu", "菜单")); b.setAttribute("aria-expanded", "false");
    const set = (on) => { document.body.classList.toggle("side-open", on); b.setAttribute("aria-expanded", String(on)); };
    b.onclick = () => set(!document.body.classList.contains("side-open")); document.body.append(b);
    addEventListener("click", (e) => { if (document.body.classList.contains("side-open") && !e.target.closest(".sh-menu, .sh-pop") && (!e.target.closest(".side") || e.target.closest(".side a"))) set(false); });
    addEventListener("hashchange", () => set(false));
  }
  /* ---------- the editors were written in English: zh.js puts their labels in Chinese, never what sits under data-raw */
  const english = !front && /^\/(deck|doc|doc\/workbook|app)\/$/.test(path);
  if (english && lang() === "zh") { const w = el("script"); w.src = "/static/zh.js"; document.head.append(w); }
  const css = el("link"); css.rel = "stylesheet"; css.href = "/static/shell.css"; document.head.append(css);
  window.dsShell = { lang, L, nav, foot: row, refresh: poll, model: askModel, steps: askSteps };
  mount(); drawer(); poll(); askModel(); askSteps();
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { ready = ""; poll(); } });
  setInterval(() => { if (rows.some((j) => j.status === "running")) paint(); }, 1000);
  addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
})();
