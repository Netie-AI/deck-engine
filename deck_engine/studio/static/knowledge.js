/* The page of the shelf "Knowledge": search first; every process, role and place is one address, so a link always leads back to it. */
(() => {
  "use strict";
  const L = (zh, en) => (window.dsLang() === "en" ? en : zh), $ = (s) => document.querySelector(s), LG = () => "lg=" + window.dsLang();
  const h = (tag, a, ...kids) => { const n = document.createElement(tag); for (const [k, v] of Object.entries(a || {})) { if (v == null || v === false) continue; if (k.startsWith("on")) n[k] = v; else if (k === "value" || k === "checked") n[k] = v; else n.setAttribute(k, v === true ? "" : v); } for (const x of kids.flat(5)) if (x != null && x !== false) n.append(x.nodeType ? x : document.createTextNode(x)); return n; };
  const say = (t) => { const [zh, en] = String(t || "").split(" | "); return en && window.dsLang() === "en" ? en : zh; };
  const S = { home: null, q: "", asked: "", ans: null, timer: 0, jobs: {} };
  const FIND = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true"><circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5L14 14"/></svg>';

  async function api(path, method, body, raw) {
    let r;
    try { r = await fetch("/api/knowledge" + path, { method: method || "GET", headers: body && !raw ? { "Content-Type": "application/json" } : {}, body: body ? (raw ? body : JSON.stringify(body)) : undefined }); }
    catch (e) { throw new Error(L("程序没有回应。看看右下角时钟旁边的图标还在不在。", "The program does not answer. Is its icon still next to the clock?")); }
    if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(say(j.error || (j.detail && j.detail.error)) || L("没有做成，请再试一次", "That did not work, please try again")); }
    return r;
  }
  const get = async (p) => (await api(p)).json(), post = async (p, b, m) => (await api(p, m || "POST", b)).json();
  function toast(t, bad) { document.querySelectorAll(".toast").forEach((x) => x.remove()); const n = h("div", { class: "toast" + (bad ? " bad" : ""), role: bad ? "alert" : "status" }, t); document.body.append(n); setTimeout(() => n.remove(), bad ? 9000 : 3500); }
  const act = (fn) => async (e) => { const b = e && e.currentTarget; if (b) b.disabled = true; try { await fn(e); } catch (x) { toast(x.message, true); } finally { if (b) b.disabled = false; } };
  const enc = encodeURIComponent, proc = (k) => "#/p/" + enc(k), show = (...k) => $("#page").replaceChildren(...k.flat(4).filter(Boolean));
  /* the words somebody looks for, marked in a line */
  function lit(text, q) {
    const ws = [...new Set((q || "").split(/[\s，,。？?]+/).filter((w) => w.length > 1))].sort((a, b) => b.length - a.length);
    if (!ws.length) return [text];
    const re = new RegExp("(" + ws.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")", "gi");
    return text.split(re).map((x, i) => (i % 2 ? h("mark", {}, x) : x));
  }
  const place = (c) => h("a", { href: c.open.replace("/knowledge/", ""), title: c.quote }, `${c.file} · ${c.loc}`);
  /* one file is named once, then its places */
  function placeRow(cs, head, cls) {
    const by = new Map(); for (const c of cs) by.set(c.file, [...(by.get(c.file) || []), c]);
    return h("div", { class: cls || "place" }, head || L("出处：", "From: "), [...by].map(([f, xs], n) => [n ? L("；", "; ") : "", f, L("：", ": "), xs.map((c, i) => [i ? L("、", ", ") : "", h("a", { href: c.open.replace("/knowledge/", ""), title: c.quote }, c.loc)])]));
  }

  /* ---------- the top: search, then the parts of the page */
  function top() {
    const box = h("input", { type: "search", value: S.q, "data-guide": "know-ask", "aria-label": L("搜索或提问", "Search or ask"), placeholder: L("搜流程、角色、资料，或者直接问：交付评审要哪些资料，谁给？", "Search a process, a role, a paper, or ask: which papers does a review need?"), autocomplete: "off",
      oninput: () => { S.q = box.value; clearTimeout(S.timer); if (box.isComposing) return; S.timer = setTimeout(() => typed(), 140); }, onkeydown: (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); ask(); } if (e.key === "ArrowDown") { const a = $("#page a"); if (a) { e.preventDefault(); a.focus(); } } if (e.key === "Escape" && box.value) { box.value = S.q = ""; go("#/"); } } });
    box.addEventListener("compositionstart", () => { box.isComposing = true; }); box.addEventListener("compositionend", () => { box.isComposing = false; S.q = box.value; typed(); });
    const glass = h("span", { style: "display:inline-flex" }); glass.innerHTML = FIND;
    const on = (x) => { const at = location.hash || "#/"; return (x === "#/" ? /^#\/(p\/.*)?$/.test(at) : x === "#/roles" ? /^#\/r(oles|\/)/.test(at) : x === "#/sources" ? /^#\/(sources|source\/|at\/)/.test(at) : at.startsWith(x)) ? "on" : null; };
    const n = S.home, tab = (x, t) => h("a", { href: x, class: on(x), "aria-current": on(x) ? "page" : null }, t);
    const front = /^(#\/)?$/.test(location.hash) && !S.q;
    $("#top").replaceChildren(h("h1", { class: front ? null : "less" }, L("知识", "Knowledge")), h("p", { class: "lead", hidden: !front }, L("流程、角色、要准备的资料、该找谁。放进来一次，做胶片、文档、表格和提问时都会用，并且写明出处。", "Processes, roles, papers to prepare, who to ask. Put them in once: decks, documents, workbooks and answers use them and say where it stands.")),
      h("form", { class: "ks", role: "search", onsubmit: (e) => { e.preventDefault(); ask(); } }, glass, box, h("button", { class: "btn primary sm", type: "submit" }, L("问", "Ask"))),
      h("nav", { class: "kt", "aria-label": L("知识的部分", "Parts of the shelf") }, tab("#/", L(`流程 ${n.processes.length}`, `Processes ${n.processes.length}`)), tab("#/roles", L(`角色 ${n.roles.length}`, `Roles ${n.roles.length}`)), tab("#/sources", L(`来源 ${n.sources.length}`, `Sources ${n.sources.length}`)), tab("#/share", L("给同事", "For colleagues"))));
    return box;
  }
  const go = (x) => { if (location.hash === x) route(); else location.hash = x; };
  const typed = () => { S.ans = null; if (S.q.trim()) found(); else route(); };

  async function found() {
    const q = S.q.trim(), r = await get(`/search?q=${enc(q)}&${LG()}`).catch((e) => { toast(e.message, true); return null; });
    if (!r || q !== S.q.trim()) return;
    const sect = (t, xs) => (xs.length ? [h("div", { class: "kx" }, h("h2", {}, t)), h("div", { class: "kl" }, xs)] : null);
    const none = !r.processes.length && !r.roles.length && !r.papers.length && !r.steps.length && !r.places.length;
    show(S.ans, none && !S.ans ? h("div", { class: "empty" }, L(`没有找到「${q}」。换个说法，或者按“问”。`, `Nothing found for "${q}". Try other words, or press Ask.`)) : null,
      sect(L("流程", "Processes"), r.processes.map((x) => h("a", { href: proc(x.key) }, h("b", {}, lit(x.name, q)), h("small", {}, x.say)))),
      sect(L("步骤", "Steps"), r.steps.map((x) => h("a", { href: `${proc(x.key)}/${x.n}` }, h("b", {}, lit(x.name, q)), h("small", {}, L(`「${x.process}」第 ${x.n} 步`, `${x.process}, step ${x.n}`))))),
      sect(L("角色", "Roles"), r.roles.map((x) => h("a", { href: "#/r/" + enc(x.key) }, h("b", {}, lit(x.name, q)), h("small", {}, x.say)))),
      sect(L("资料", "Papers"), r.papers.map((x) => h("a", { href: "#/ask/" + enc(L(`${x.name}谁给？`, `who gives ${x.name}?`)) }, h("b", {}, lit(x.name, q)), h("small", {}, x.say ? L(`由 ${x.say} 给`, `given by ${x.say}`) : L("没有写谁给", "nobody named"))))),
      sect(L("原文", "In the text"), r.places.map((x) => h("a", { href: x.open.replace("/knowledge/", "") }, h("b", {}, lit(x.quote.slice(0, 220), q)), h("small", {}, `${x.file} · ${x.loc}`)))));
  }
  async function ask() {
    const q = S.q.trim(); if (!q) return;
    clearTimeout(S.timer);
    S.ans = h("div", { class: "ka", role: "status" }, L("正在找", "Looking")); show(S.ans);
    try {
      const r = await post("/ask", { q });
      if (q !== S.q.trim()) return;
      S.ans = h("div", { class: "ka" + (r.found ? "" : " no"), role: "status" }, h("div", { class: "say" }, r.answer), r.flow ? window.dsKnow.flow(r.flow) : null, r.cites.length ? placeRow(r.cites, "", "src") : null,
        (r.near || []).length ? placeRow(r.near, L("最接近的几处，", "The nearest places, "), "src") : null);
      found();
    } catch (e) { S.ans = null; toast(e.message, true); found(); }
  }

  /* ---------- the parts */
  function questions() {
    const xs = S.home.asks; if (!xs.length) return null;
    const q = xs[0], n = xs.length + (S.home.more_asks || 0), pick = (a) => act(async () => { const r = await post("/answer", { key: q.key, a }); Object.assign(S.home, r); await load(); route(); });
    const words = { steps: [L(`「${q.process}」的步骤，两份资料写得不一样。以哪一份为准？`, `Two sources give different steps for ${q.process}. Which one counts?`)], role: [L(`「${q.a}」和「${q.b}」是同一个角色吗？`, `Are ${q.a} and ${q.b} the same role?`)], who: [L(`「${q.process}」里「${q.step}」由谁做？`, `Who does "${q.step}" in ${q.process}?`)], give: [L(`「${q.paper}」由谁给？（${q.process}要用）`, `Who gives "${q.paper}"? (needed in ${q.process})`)] }[q.kind];
    const name = (o) => (q.kind === "role" ? (o.a === "yes" ? L("是同一个", "Yes, the same") : L("不是", "No")) : o.a === "no" ? L("没有固定的人", "Nobody in particular") : o.name);
    return h("div", { class: "kq" }, h("b", {}, words[0]), h("small", {}, L(`有 ${n} 个地方拿不准，点一下就记住`, `${n} thing${n > 1 ? "s" : ""} it is not sure about; one tap and it is kept`), " · ", h("a", { href: "#/at/" + q.unit }, L("看原文", "see the text"))),
      h("div", { class: "opts" }, q.options.map((o) => h("button", { class: "btn sm", onclick: pick(o.a) }, h("span", {}, name(o), o.say ? h("small", {}, o.say) : null)))));
  }
  function empty() {
    return h("div", {}, intake(), h("div", { class: "empty", style: "padding:20px" }, L("还没有资料。没有现成的？", "Nothing here yet. Nothing at hand? "), " ", h("button", { class: "btn sm", "data-guide": "know-example", onclick: act(async () => { watch((await post("/example")).job, () => go("#/")); }) }, L("用虚构的示例试一下", "Try the invented example"))));
  }
  function processes() {
    const xs = S.home.processes;
    if (!S.home.sources.length) return show(empty());
    show(questions(), xs.length ? h("div", { class: "kg" }, xs.map((p) => h("a", { class: "kc", href: proc(p.key) }, h("b", {}, p.name), h("span", {}, p.say.slice(0, 60)), h("small", {}, [L(`${p.steps} 步`, `${p.steps} steps`), ...p.other].join(" · ")))))
      : h("div", { class: "empty" }, L("资料读好了，可以搜索，但没有认出流程。连上模型以后再读一次会更准。", "The papers can be searched, but no process was recognised. With a model connected, reading again finds more.")));
  }
  function roles() {
    if (!S.home.sources.length) return show(empty());
    show(h("div", { class: "kg" }, S.home.roles.map((x) => h("a", { class: "kc", href: "#/r/" + enc(x.key) }, h("b", {}, x.name), h("span", {}, x.say.slice(0, 60)), h("small", {}, L(`做 ${x.does} 步，给 ${x.gives} 份资料`, `${x.does} steps, gives ${x.gives} papers`))))));
  }
  const names = (xs, to) => xs.map((x, i) => [i ? L("、", ", ") : "", to ? h("a", { href: to + enc(x.key) }, x.name) : x.name]);
  async function process(key, step) {
    const p = await get(`/process/${enc(key)}?${LG()}`);
    const mark = marker(p.mark, async (to) => { const r = await post("/mark", { what: "p:" + key, to }); toast(to === "share" ? L(`可以给同事（${r.parts} 处一起标了）`, `For colleagues (${r.parts} places marked)`) : L(`仅自己（${r.parts} 处一起标了）`, `Only me (${r.parts} places marked)`)); route(); });
    const f = { name: p.name, steps: p.steps.map((s) => ({ n: s.n, name: s.name, role: s.role.map((x) => x.name).join(L("、", ", ")), open: `${proc(key)}/${s.n}` })) };
    const pic = window.dsKnow.flow(f); if (step) { const a = pic.children[step - 1]; if (a) a.firstChild.classList.add("on"); }
    const near = (t, xs) => h("div", {}, h("h3", {}, t), xs.length ? xs.map((x) => h("a", { class: "kc", href: proc(x.key) }, h("b", {}, x.name), h("span", {}, x.say.slice(0, 60)))) : h("span", { class: "place" }, L("没有写", "not named")));
    show(h("div", { class: "krow" }, h("h1", {}, p.name), p.other.length ? h("small", { class: "muted" }, p.other.join(" · ")) : null, h("span", { class: "sp" }), mark),
      p.goal ? h("p", { style: "margin:6px 0 0" }, p.goal) : null, p.when ? h("p", { class: "muted", style: "margin:2px 0 0" }, L("时限：", "When: "), p.when) : null,
      p.steps.length ? pic : null,
      p.need.length ? [h("div", { class: "kx" }, h("h2", {}, L("要准备的资料", "Papers to prepare")), h("small", {}, L("从别处来的，开始前要齐", "from outside this process"))), h("table", { class: "kd need" }, h("thead", {}, h("tr", {}, [L("资料", "Paper"), L("谁给", "From"), L("从哪来", "Out of"), L("模板", "Template")].map((t) => h("th", {}, t)))),
        h("tbody", {}, p.need.map((x) => h("tr", {}, h("td", { "data-l": L("资料", "Paper") }, h("b", { style: "font-weight:500" }, x.name)), h("td", { "data-l": L("谁给", "From") }, x.from.length ? names(x.from, "#/r/") : L("没有写", "not named")), h("td", { "data-l": L("从哪来", "Out of") }, x.out_of ? h("a", { href: `${proc(x.out_of.key)}/${x.out_of.step}` }, L(`「${x.out_of.name}」第 ${x.out_of.step} 步`, `${x.out_of.name}, step ${x.out_of.step}`)) : h("span", { class: "place" }, place(x.at))), h("td", { "data-l": L("模板", "Template") }, x.template.join(L("、", ", ")) || L("无", "none"))))))] : null,
      p.steps.length ? [h("div", { class: "kx" }, h("h2", {}, L("一步一步", "Step by step"))), h("div", { class: "kst" }, p.steps.map((s) => { const row = (t, v) => (v && v.length ? [h("dt", {}, t), h("dd", {}, v)] : null);
        return h("section", { id: "s" + s.n, class: s.n === step ? "on" : null }, h("h3", {}, h("i", {}, s.n), s.name), h("dl", {}, row(L("谁做", "Who"), s.role.length ? names(s.role, "#/r/") : L("没有写", "not named")), row(L("需要", "Needs"), names(s.in)), row(L("产出", "Gives"), names(s.out)), row(L("模板", "Template"), s.template.join(L("、", ", "))), row(L("评审", "Review"), s.review.join(L("、", ", "))), row(L("时限", "When"), s.when), row(L("说明", "About"), s.goal), row(L("找谁", "Ask"), names(s.ask, "#/r/"))), placeRow(s.at)); }))] : null,
      p.review.length ? [h("div", { class: "kx" }, h("h2", {}, L("评审", "Reviews"))), h("div", { class: "kl" }, p.review.map((x) => h("a", { href: x.at.open.replace("/knowledge/", "") }, h("b", {}, x.name), h("small", {}, x.at.quote))))] : null,
      h("div", { class: "kn" }, near(L("之前", "Before this"), p.before), near(L("之后", "After this"), p.next)), h("div", { style: "margin-top:16px" }, placeRow(p.at)));
    if (step) { const s = $("#s" + step); if (s) s.scrollIntoView({ block: "center" }); }
  }
  async function role(key) {
    const r = await get(`/role/${enc(key)}?${LG()}`);
    show(h("h1", {}, r.name), r.other.length ? h("p", { class: "muted", style: "margin:2px 0 0" }, r.other.join(" · ")) : null, r.duty ? h("p", { style: "margin:6px 0 0" }, r.duty) : null, r.ask.length ? h("p", { class: "muted", style: "margin:2px 0 0" }, L("有问题找：", "Questions go to: "), names(r.ask, "#/r/")) : null,
      r.does.length ? [h("div", { class: "kx" }, h("h2", {}, L("要做的事", "What this role does"))), h("div", { class: "kl" }, r.does.map((d) => h("a", { href: proc(d.process) + (d.step ? "/" + d.step : "") }, h("b", {}, d.name || d.in), h("small", {}, d.step ? L(`「${d.in}」第 ${d.step} 步`, `${d.in}, step ${d.step}`) : d.in))))] : null,
      r.gives.length ? [h("div", { class: "kx" }, h("h2", {}, L("要给的资料", "Papers it gives"))), h("div", { class: "kl" }, r.gives.map((x) => h("div", {}, h("b", {}, x.name), h("small", {}, x.used.length ? [L("用在：", "Used in: "), x.used.map((u, i) => [i ? L("、", ", ") : "", h("a", { href: proc(u.key) }, u.name)])] : L("没有写用在哪里", "no use named")))))] : null, h("div", { style: "margin-top:16px" }, placeRow([r.at])));
  }
  async function at(uid) {
    const x = await get(`/at/${uid}?${LG()}`); let part = "";
    const rows = x.rows.map((r) => { const head = r.part !== part && r.part ? h("h3", {}, r.part) : null; part = r.part; return [head, h("p", { class: r.id === uid ? "at" : null, id: r.id === uid ? "here" : null }, h("span", {}, r.text), h("small", {}, r.loc))]; });
    show(h("div", { class: "krow" }, h("h2", {}, x.file), h("span", { class: "sp" }), marker(x.mark, async (to) => { await post("/mark", { what: x.part, to }); toast(to === "share" ? L("这一部分可以给同事", "This part is for colleagues") : L("这一部分仅自己", "This part is only for you")); route(); }), x.file_there ? h("a", { class: "btn sm", href: "/api/knowledge/file/" + x.doc }, L("下载原文件", "Download the file")) : null),
      h("p", { class: "place", style: "margin:2px 0 10px" }, `${x.part_name} · ${x.loc}`), h("div", { class: "kp" }, rows));
    const a = $("#here"); if (a) a.scrollIntoView({ block: "center" });
  }

  /* ---------- putting in, sources, marks */
  function marker(now, set) {
    const b = (v, t, c) => h("button", { type: "button", class: c, "aria-pressed": String(now === v), onclick: act(() => set(v)) }, t);
    return h("span", { class: "mk", role: "group", "aria-label": L("谁能看", "Who may see it") }, b("me", L("仅自己", "Only me")), b("share", L("可以给同事", "For colleagues"), "sh"));
  }
  async function send(files) {
    for (const f of files) {
      try { const r = await (await api(`/files?filename=${enc(f.name)}`, "POST", f, true)).json(); watch(r.job); }
      catch (e) { toast(e.message, true); }
    }
  }
  function intake() {
    const path = h("input", { class: "field", placeholder: L("文件夹的完整路径，例如 D:\\流程手册", "Full path of a folder, e.g. D:\\process-book"), "aria-label": L("文件夹路径", "Folder path") }), keep = h("input", { type: "checkbox", checked: true });
    const box = h("div", { class: "kin", "data-guide": "know-drop" }, h("h2", {}, L("放进来", "Put it in")), h("p", {}, L("流程手册、笔记、清单都行：网页（一个文件或一整个文件夹）、Word、Excel、PowerPoint、PDF、Markdown、压缩包，也可以放同事给的知识包。网页里的程序不会运行。", "Process books, notes, lists: web pages (one file or a folder), Word, Excel, PowerPoint, PDF, Markdown, a zip, or a pack from a colleague. Programs inside a page never run.")),
      h("button", { class: "btn accent", "data-guide": "know-drop", onclick: () => { const i = $("#pick"); i.onchange = () => { const f = [...i.files]; i.value = ""; if (f.length) send(f); }; i.click(); } }, L("选文件", "Choose files")), h("p", {}, L("也可以直接拖到这里。", "Or drop them here.")),
      h("form", { class: "kf2", onsubmit: (e) => { e.preventDefault(); act(async () => { if (!path.value.trim()) return path.focus(); watch((await post("/folders", { path: path.value, watch: keep.checked })).job); path.value = ""; })(); } }, path, h("button", { class: "btn", type: "submit" }, L("连接这个文件夹", "Connect this folder"))), h("label", {}, keep, L("盯着这个文件夹，有变化就自动再读", "Watch this folder and read it again when it changes")),
      h("p", {}, L("内容只留在这台电脑上；要模型帮忙时，只发给昇腾平台。新放进来的都是“仅自己”。", "It stays on this computer; when a model helps, it goes to the Ascend plaza only. Everything new is \"Only me\".")));
    box.ondragover = (e) => { e.preventDefault(); box.classList.add("over"); }; box.ondragleave = () => box.classList.remove("over"); box.ondrop = (e) => { e.preventDefault(); box.classList.remove("over");
      if ([...e.dataTransfer.items].some((x) => x.webkitGetAsEntry && (x.webkitGetAsEntry() || {}).isDirectory)) { path.focus(); return toast(L("文件夹请用下面的框：在资源管理器里右键它，选“复制文件地址”，贴进来就行", "For a folder use the box below: right-click it in Explorer, choose Copy as path, paste it here")); }
      if (e.dataTransfer.files.length) send([...e.dataTransfer.files]); };
    return box;
  }
  function sources() {
    const kind = { file: L("文件", "File"), folder: L("文件夹", "Folder"), pack: L("同事给的", "From a colleague") };
    show(intake(), S.home.sources.length ? h("div", { class: "kx" }, h("h2", {}, L("已经放进来的", "What is here"))) : null, h("div", { class: "so" }, S.home.sources.map((s) => h("div", { class: s.live ? null : "off" }, h("div", { class: "krow" }, h("div", { style: "flex:1;min-width:180px" }, h("b", {}, s.name), h("small", {}, [kind[s.kind], L(`${s.docs} 份`, `${s.docs} files`), s.pages > s.docs ? L(`${s.pages} 页`, `${s.pages} pages`) : "", s.watch ? L("在盯着", "watched") : "", s.live ? "" : L("已停用", "switched off")].filter(Boolean).join(" · "))),
      marker(s.mine === s.parts ? "me" : s.mine === 0 ? "share" : "some", async (to) => { await post("/mark", { what: s.id, to }); await load(); route(); })),
      s.mine && s.mine < s.parts ? h("small", {}, L(`${s.parts} 部分里有 ${s.mine} 部分仅自己`, `${s.mine} of ${s.parts} parts are only for you`)) : null, s.scans ? h("small", {}, L(`${s.scans} 份里有扫描页，没有读出字`, `${s.scans} files have scanned pages without text`)) : null, s.note ? h("small", { style: "color:var(--warn)" }, s.note.split("；").map(say).join(L("；", "; "))) : null,
      h("div", { class: "krow" }, h("a", { class: "btn sm", href: "#/source/" + s.id }, L("看里面，逐个标", "Look inside, mark parts")), s.kind === "folder" ? h("button", { class: "btn sm", onclick: act(async () => { watch((await post(`/sources/${s.id}/read`, {})).job); }) }, L("现在再读一次", "Read again now")) : null,
        s.kind === "folder" ? h("button", { class: "btn ghost sm", onclick: act(async () => { await post("/sources/" + s.id, { watch: !s.watch }, "PATCH"); await load(); route(); }) }, s.watch ? L("不用盯了", "Stop watching") : L("盯着", "Watch")) : null, h("button", { class: "btn ghost sm", onclick: act(async () => { await post("/sources/" + s.id, { live: !s.live }, "PATCH"); await load(); route(); }) }, s.live ? L("先不用它", "Switch off") : L("启用", "Switch on")),
        h("span", { class: "sp" }), h("button", { class: "btn ghost sm", onclick: act(async () => { if (!confirm(L(`把「${s.name}」从知识里拿掉？原来的文件不会动。`, `Take "${s.name}" out of the shelf? The original file stays.`))) return; await api("/sources/" + s.id, "DELETE"); await load(); route(); }) }, L("拿掉", "Take out")))))));
  }
  async function source(sid) {
    const s = await get("/sources/" + sid), set = (what) => async (to) => { await post("/mark", { what, to }); await load(); source(sid); };
    show(h("div", { class: "krow" }, h("h2", {}, s.name), h("span", { class: "sp" }), h("a", { class: "btn sm", href: "#/sources" }, L("回到来源", "Back to sources"))), h("p", { class: "lead" }, L("只有标成“可以给同事”的部分会进导出的文件。", "Only parts marked \"For colleagues\" go into the exported file.")),
      h("div", { class: "pt" }, s.docs.map((d) => [h("div", {}, h("span", { class: "doc" }, d.rel), d.parts.length ? null : marker(d.mark || s.mark, set(d.id))), d.parts.map((p) => h("div", {}, h("span", {}, p.name), marker(p.mark, set(p.id))))])));
  }
  async function shareOut() {
    const name = h("input", { class: "field", value: S.shareName || L("流程手册（同事版）", "Process book for colleagues"), maxlength: 60, "aria-label": L("名字", "Name"), onchange: () => { S.shareName = name.value; shareOut(); } });
    S.shareName = name.value; let x;
    try { x = await get(`/share?name=${enc(name.value)}`); } catch (e) { return show(h("div", { class: "empty" }, e.message)); }
    const body = !x.token ? h("div", { class: "empty" }, L("还没有标成“可以给同事”的内容。在流程页或来源页标一下，再回来。", "Nothing is marked for colleagues yet. Mark a process or a source, then come back."))
      : [h("div", { class: "krow", style: "margin:4px 0 14px" }, h("div", { style: "flex:1;min-width:200px" }, name), h("button", { class: "btn accent", onclick: act(async () => { const r = await api("/share", "POST", { name: name.value, token: x.token }), a = h("a", { href: URL.createObjectURL(await r.blob()), download: name.value.replace(/[\\/:*?"<>|]/g, "_") + ".knowledge.zip" }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 9000); toast(L("导出了。同事把它拖进自己的“知识”就能用，以后给新版会自动换掉旧版。", "Exported. A colleague drops it into their Knowledge page; a newer one replaces it.")); }) }, L("清单没问题，导出", "The list is right, export"))),
        x.twice.length ? h("div", { class: "note warn", style: "margin-bottom:10px" }, L(`这些流程在一处标了“仅自己”，在另一处标了“可以给同事”，会被导出：${x.twice.join("、")}`, `These are "Only me" in one source but shared in another, and will be exported: ${x.twice.join(", ")}`)) : null,
        h("div", { class: "kx" }, h("h2", {}, L("会导出的内容", "What goes out"))), h("div", { class: "kl" }, x.docs.map((d) => h("div", {}, h("b", {}, d.name), h("small", {}, L(`${d.lines} 段：`, `${d.lines} pieces: `) + d.parts.slice(0, 60).join(L("、", ", ")))))),
        h("div", { class: "kx" }, h("h2", {}, L("留在这里的", "What stays here"))), h("p", { class: "muted", style: "margin:0" }, L(`${x.left_out.parts} 部分、${x.left_out.lines} 段仅自己。`, `${x.left_out.parts} parts, ${x.left_out.lines} pieces are only for you. `), x.left_out.files.length ? L(`整份不给的：${x.left_out.files.join("、")}。`, `Files left out whole: ${x.left_out.files.join(", ")}. `) : "", x.blotted ? L(`有 ${x.blotted} 段提到了仅自己的名字，那几个字换成了“未分享”。`, `${x.blotted} pieces named something private; those words were blotted out.`) : "")];
    show(h("p", { class: "lead", style: "margin-top:0" }, L("导出一个文件给同事，里面只有标成“可以给同事”的部分。先看清单，再导出。", "One file for colleagues with only the parts marked for them. Look at the list first.")), body);
  }

  /* ---------- reading in the background */
  function watch(job, then) {
    const n = h("div", { style: "margin-top:12px" }); $("#jobs").append(n);
    const tell = (t) => { const m = /^读了 (\d+) \/ (\d+) 份$/.exec(t), k = /^模型在看第 (\d+) \/ (\d+) 段$/.exec(t); return m ? L(t, `read ${m[1]} of ${m[2]} files`) : k ? L(t, `the model reads part ${k[1]} of ${k[2]}`) : say(t); };
    const tick = async () => {
      let j; try { j = await get("/jobs/" + job); } catch (e) { n.remove(); return toast(e.message, true); }
      if (j.state === "running") { const c = window.dsLive.card({ ...j, engine: "doc" }, { title: j.label ? L(`正在读「${j.label}」`, `Reading ${j.label}`) : L("正在读", "Reading"), tell }); if (n.firstChild !== c) n.replaceChildren(c); return setTimeout(tick, 700); }
      n.remove();
      if (j.state === "failed") toast(say(j.error), true);
      else { const r = j.result || {}; toast(r.news ? { new: L(`装好了「${r.name}」`, `"${r.name}" is in`), newer: L(`「${r.name}」换成了新的一版`, `"${r.name}" was replaced by the newer one`), same: L("这一份已经在了", "This one is here already") }[r.news] : L(`读好了：新读 ${r.read} 份，没变 ${r.same} 份${r.gone ? `，拿掉 ${r.gone} 份` : ""}${(r.bad || []).length ? `，${r.bad.length} 份打不开` : ""}`, `Read: ${r.read} new, ${r.same} unchanged${r.gone ? `, ${r.gone} gone` : ""}${(r.bad || []).length ? `, ${r.bad.length} could not be opened` : ""}`), (r.bad || []).length > 0 && !r.read); }
      await load(); if (then) then(); else route();
    };
    tick();
  }

  async function load() { S.home = await get("?" + LG()); }
  async function route() {
    const [, a, b, c] = (location.hash || "#/").split("/").map((x) => { try { return decodeURIComponent(x); } catch (e) { return x; } });
    if (a === "ask") { S.q = b; history.replaceState(null, "", "#/"); top(); return ask(); }
    if (a && location.hash !== "#/") { S.q = ""; S.ans = null; }
    const box = top();
    try {
      if (!a) { if (S.q.trim()) await found(); else processes(); if (innerWidth > 900) box.focus({ preventScroll: true }); }
      else if (a === "p") await process(b, Number(c) || 0); else if (a === "roles") roles(); else if (a === "r") await role(b); else if (a === "at") await at(b); else if (a === "sources") sources(); else if (a === "source") await source(b); else if (a === "share") await shareOut(); else go("#/");
    } catch (e) { show(h("div", { class: "empty" }, e.message, " ", h("a", { href: "#/" }, L("回到知识", "Back to Knowledge")))); }
    if (a && !c && a !== "at") $("#main").scrollTop = 0;
    document.title = L("知识", "Knowledge") + " · Deck Studio";
  }
  addEventListener("hashchange", route);
  addEventListener("ds-lang", async () => { await load(); route(); });
  addEventListener("ds-job", async (e) => { if (e.detail.engine === "knowledge" && !document.querySelector("#jobs > div")) { await load(); route(); } });
  addEventListener("keydown", (e) => { if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) { e.preventDefault(); $(".ks input").focus(); } });
  load().then(() => { route(); for (const j of S.home.jobs) watch(j.id); }).catch((e) => show(h("div", { class: "empty" }, e.message)));
})();
