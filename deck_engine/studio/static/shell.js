/* The shell every tab shares. One list of tabs: a new one is one line here, not an edit in seven pages.
   It fills <nav class="engines">, adds the activity panel (GET /api/activity: what runs on any tab), a language switch
   for the pages that read it, the theme switch where a page has none, and a bottom bar in narrow windows. */
(() => {
  "use strict";
  const I = (d) => `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const TABS = [
    ["home", "/", "Home", "首页", I('<path d="M2.2 7.4L8 2.6l5.800 4.800M3.800 6.200v7.200h8.400V6.200"/>')],
    ["deck", "/deck/", "Deck", "胶片", I('<rect x="1.8" y="2.5" width="12.4" height="8.5" rx="1.2"/><path d="M8 11v2.6M5.4 13.6h5.2M5 7.8V6.4M8 7.8V5M11 7.8V6"/>')],
    ["doc", "/doc/", "Doc", "文档", I('<path d="M4 1.8h5l3 3v9.4H4z"/><path d="M6 8h4M6 10.6h4M9 1.8v3h3"/>')],
    ["app", "/app/", "App", "应用", I('<rect x="2" y="2.5" width="12" height="11" rx="1.4"/><path d="M2 5.6h12M5.4 8.4h2.2v2.6H5.4zM10 8.6h1.6M10 10.8h1.6"/>')],
    ["media", "/media/", "Media", "图片视频", I('<rect x="1.8" y="2.8" width="12.4" height="10.4" rx="1.4"/><path d="M2.4 11.4l3.2-3.3 2.4 2.3 2.2-2 3.4 3.2"/><circle cx="6" cy="5.9" r="1"/>')],
    null,
    ["project", "/cases/", "Project", "项目胶片", I('<path d="M1.8 4.2c0-.7.5-1.2 1.2-1.2h3l1.4 1.6H13c.7 0 1.2.5 1.2 1.2v6c0 .7-.5 1.2-1.2 1.2H3c-.7 0-1.2-.5-1.2-1.2z"/>')],
  ];
  const get = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const put = (k, v) => { try { v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (e) { /* private window: the choice lasts for this page */ } };
  const lang = window.dsLang;                      // lang.js: one rule for every page
  const L = (en, zh) => (lang() === "zh" ? zh : en);
  const path = location.pathname;
  const cur = path.startsWith("/video/") ? "media" : (TABS.find((t) => t && t[1] !== "/" && path.startsWith(t[1])) || TABS[0])[0];   // Film is a part of Media
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; };

  /* Deck, Doc and App are written in English: zh.js puts them in Chinese. It stays loaded after a switch back. */
  function words() {
    if (lang() !== "zh" || !["deck", "doc", "app"].includes(cur) || document.querySelector("script[data-zh]")) return;
    const s = el("script"); s.src = "/static/zh.js"; s.setAttribute("data-zh", ""); s.onload = paint; document.head.append(s);
  }
  const t9 = (s) => (window.dsZh ? window.dsZh(s || "") : s || "");
  const now9 = (s) => { const [a, ...b] = String(s || "").split(": "); return b.length ? `${t9(a)}${L(": ", "：")}${t9(b.join(": "))}` : t9(a); };

  const css = el("link"); css.rel = "stylesheet"; css.href = "/static/shell.css"; document.head.append(css);

  function link(t, n) {
    const a = el("a", t[0] === cur ? "on" : ""); a.href = t[1]; a.innerHTML = t[4];
    a.append(el("span", "", L(t[2], t[3])));
    if (t[0] === cur) a.setAttribute("aria-current", "page");
    if (n) { const k = el("kbd", "", String(n)); a.title = `Alt+${n}`; a.append(k); }
    return a;
  }
  function nav() {
    const box = document.querySelector("nav.engines"); if (!box) return;
    box.classList.add("shell");
    let n = 0;
    box.replaceChildren(...TABS.map((t) => (t ? link(t, ++n) : el("div", "sep"))));
    document.querySelector(".sh-bar")?.remove();
    const bar = el("nav", "sh-bar"); bar.setAttribute("aria-label", L("Tabs", "页签"));
    bar.append(...TABS.filter(Boolean).map((t) => link(t))); document.body.append(bar);
  }
  addEventListener("keydown", (e) => {
    if (!e.altKey || e.ctrlKey || e.metaKey || !/^Digit[1-9]$/.test(e.code)) return;
    const t = TABS.filter(Boolean)[+e.code[5] - 1]; if (t) { e.preventDefault(); location.href = t[1]; }
  });

  /* ---------- activity */
  const WHERE = { deck: (j) => (j.project ? `/deck/#/p/${j.project}` : "/deck/"), doc: (j) => `/doc/#/p/${j.project}`, app: (j) => `/app/#/p/${j.project}`, media: (j) => `/media/#/i/${j.project}`, film: (j) => `/video/#/p/${j.project}`, workbook: (j) => `/doc/workbook/#${j.project}` };
  const NAME = { deck: ["Deck", "胶片"], doc: ["Doc", "文档"], app: ["App", "应用"], media: ["Media", "图片视频"], film: ["Film", "影片"], workbook: ["Workbook", "表格"] };
  let rows = [], known = null, btn = null, pop = null, timer = 0;
  const since = (t) => { const s = Math.max(0, Date.now() / 1000 - t); return s < 60 ? `${Math.floor(s)} s` : `${Math.floor(s / 60)} min`; };
  function paint() {
    if (!btn) return;
    const run = rows.filter((j) => j.status === "running");
    btn.classList.toggle("busy", run.length > 0);
    btn.lastChild.textContent = run.length ? (run.length > 1 ? L(`${run.length} running`, `${run.length} 个在运行`) : `${L(...(NAME[run[0].engine] || NAME.deck))}: ${lang() === "zh" ? `进行中 ${run[0].done}/${run[0].of}` : run[0].now || run[0].label || ""}`) : L("Activity", "动态");
    if (!pop) return;
    pop.replaceChildren(el("h3", "", L("Activity, last hour", "最近一小时")), ...(rows.length ? rows.map((j) => {
      const a = el("a"); a.href = (WHERE[j.engine] || WHERE.deck)(j);
      const b = el("b", "", `${L(...(NAME[j.engine] || NAME.deck))} · ${t9(j.label || j.kind)}`);
      const st = j.status === "running" ? `${j.done}/${j.of} · ${since(j.created)}` : j.status === "error" ? L("failed", "失败") : L("done", "完成");
      b.append(el("em", j.status === "error" ? "bad" : j.status === "done" ? "good" : "", st));
      a.append(b); const s = j.error ? t9(j.error) : now9(j.now); if (s) a.append(el("small", "", s)); a.onclick = close; return a;
    }) : [el("small", "", L("Nothing has run yet.", "还没有任务。"))]));
  }
  function close() { pop?.remove(); pop = null; removeEventListener("pointerdown", away, true); }
  const away = (e) => { if (pop && !pop.contains(e.target) && !btn.contains(e.target)) close(); };
  function done(j) {
    const here = (j.engine === cur || (j.engine === "film" && path.startsWith("/video/"))) && location.hash.includes(j.project || "\0");
    if (here) return;
    document.querySelectorAll(".toast.sh").forEach((x) => x.remove());
    const a = el("a", "toast sh" + (j.status === "error" ? " bad" : ""), `${L(...(NAME[j.engine] || NAME.deck))} · ${t9(j.label)}: ${j.status === "error" ? L("failed", "失败") : L("ready, open it", "好了，打开看看")}`);
    a.href = (WHERE[j.engine] || WHERE.deck)(j); a.setAttribute("role", "status"); document.body.append(a); setTimeout(() => a.remove(), 9000);
  }
  async function poll() {
    clearTimeout(timer);
    if (!document.hidden) {
      try {
        const r = await fetch("/api/activity"); if (r.ok) rows = await r.json();
        const now = new Map(rows.map((j) => [j.id, j.status]));
        if (known) for (const j of rows) if (known.get(j.id) === "running" && j.status !== "running") done(j);
        known = now; paint();
      } catch (e) { /* the studio is restarting: the next round finds it */ }
    }
    timer = setTimeout(poll, rows.some((j) => j.status === "running") ? 1800 : 9000);
  }
  function foot() {
    document.querySelectorAll("#theme button").forEach((b) => { const t = { light: ["Light", "浅色"], auto: ["System", "跟随"], dark: ["Dark", "深色"] }[b.dataset.v]; if (t) b.textContent = L(...t); });
    const side = document.querySelector(".side"); if (!side) return;
    let f = side.querySelector(".side-foot"); if (!f) { f = el("div", "side-foot"); side.append(f); }
    f.querySelector(".sh-row")?.remove();
    const row = el("div", "sh-row");
    btn = el("button", "sh-act"); btn.type = "button"; btn.append(el("i"), el("span")); btn.onclick = () => { if (pop) return close(); pop = el("div", "sh-pop"); document.body.append(pop); paint(); addEventListener("pointerdown", away, true); };
    const lg = el("button", "sh-lang", lang() === "zh" ? "EN" : "中文"); lg.type = "button"; lg.title = L("Switch to Chinese", "切换到英文");
    lg.onclick = () => { put("ds-lang", lang() === "zh" ? "en" : "zh"); nav(); foot(); words(); dispatchEvent(new CustomEvent("ds-lang", { detail: lang() })); };
    row.append(btn, lg); f.prepend(row);
    if (!document.querySelector("#theme") && !f.querySelector(".sh-theme")) {
      const seg = el("div", "seg sh-theme");
      const mark = () => { const v = get("ds-theme") || "auto"; [...seg.children].forEach((b) => b.classList.toggle("on", b.dataset.v === v)); };
      for (const [v, en, zh] of [["light", "Light", "浅色"], ["auto", "System", "跟随"], ["dark", "Dark", "深色"]]) {
        const b = el("button", "", L(en, zh)); b.type = "button"; b.dataset.v = v;
        b.onclick = () => { if (v === "auto") { delete document.documentElement.dataset.theme; put("ds-theme", null); } else { document.documentElement.dataset.theme = v; put("ds-theme", v); } mark(); };
        seg.append(b);
      }
      f.append(seg); mark();
    }
    paint();
  }
  window.dsShell = { lang, L, refresh: poll };
  nav(); foot(); words(); poll();
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
  addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
})();
