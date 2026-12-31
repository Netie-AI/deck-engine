/* First steps: learn the app by doing it, one lit control at a time. The levels are data (guide.json); a control is found by its data-guide
   name, and a step ends when the thing has really happened. Loaded before work.js, whose S, h, L, W, go and act are used when a level runs.
   What is kept: level ids and dates, in the store (work/guide.py). The chat of the level stays in this tab only. */
(() => {
  "use strict";
  let G = null, state = null, cur = null, painted = "", timer = 0, call = null, pop = null;
  const slim = () => innerWidth <= 900, calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const T = (x) => (x ? L(x.zh, x.en) : ""), lang = () => L("zh", "en"), ready = () => !!(S.home && S.home.ai.ready);
  const tab = { get: (k) => { try { return JSON.parse(sessionStorage.getItem("gd-" + k)); } catch (e) { return null; } }, set: (k, v) => { try { v ? sessionStorage.setItem("gd-" + k, JSON.stringify(v)) : sessionStorage.removeItem("gd-" + k); } catch (e) { /* private window: it is looked up again */ } } };
  const named = (t) => t.split(/(\[\[.+?\]\])/).map((x) => (x.startsWith("[[") ? h("b", { class: "ctl" }, x.slice(2, -2)) : x));
  const CHECK = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 8.5l3 3 6-7"/></svg>';
  const level = (id) => G.levels.find((x) => x.id === id), count = () => Object.keys(state.done).length;
  const loaded = Promise.all([fetch("/static/guide.json", { cache: "no-cache" }).then((r) => r.json()), fetch("/api/work/guide").then((r) => r.json())]).then(([g, s]) => { G = g; state = s; }).catch(() => null);
  async function mark(x) { try { state = await W("/guide", "POST", x); window.dsShell.steps(); } catch (e) { /* the tour goes on; only the tick is lost */ } }

  /* ---------- where things are */
  const shown = (n) => n.getClientRects().length > 0 && getComputedStyle(n).visibility !== "hidden";
  function find(name) {
    const [n, id] = name.replace("EX", G.example[lang()]).split("@");
    const hit = [...document.querySelectorAll(`[data-guide="${n}"]${id ? `[data-id="${id}"]` : ""}`)].filter((x) => shown(x) || x.closest("#side")).pop() || null;
    if (hit && hit.closest(".sh-more-list") && hit.closest(".sh-more-list").hidden && window.dsShell.openMore) window.dsShell.openMore();
    return hit;
  }
  const here = () => ((/^#\/c\/([^/]+)\/([^/]+)/.exec(location.hash) || []).slice(1).join("/")) || "";
  const talkNow = () => (here() && S.v && S.v.chat && here() === `${S.v.id}/${S.v.chat.id}` ? S.v : null);
  const isDeck = (v) => (v.runs || []).some((r) => r.ext === "pptx" && r.how === "new");
  const runs = () => { const v = talkNow(); return v ? v.chat.messages.filter((m) => m.run).length : 0; };
  const PAGES = { play: () => /^#\/play/.test(location.hash), home: () => !location.hash || location.hash === "#/", connect: () => location.hash === "#/connect", usage: () => /^#\/usage/.test(location.hash), project: () => /^#\/p\//.test(location.hash), chat: () => !!here() && (!cur.chat || cur.chat === here()), deck: () => { const v = talkNow(), p = tab.get("park"); return !!v && (isDeck(v) || !!v.busy && !(p && p.chat === here())); }, edit: () => location.pathname.startsWith("/edit"), know: () => location.pathname.startsWith("/knowledge") };
  const ADDRESS = { play: "#/play", home: "#/", connect: "#/connect", usage: "#/usage" };
  /** A chat with a deck to practise on: the last one used here, else one of the last chats. */
  async function deck() {
    if (PAGES.deck()) return here();
    for (const x of [...new Set([tab.get("deck"), ...S.home.chats.slice(0, 8).map((c) => `${c.pid}/${c.id}`)])].filter(Boolean)) {
      const [p, c] = x.split("/"), v = await W(`/projects/${p}/chats/${c}`).catch(() => null);
      if (v && isDeck(v) && v.chat.messages.some((m) => m.run)) return x;
    }
    return "";
  }

  /* ---------- a level */
  async function start(id, at = 0) {
    await loaded; if (!G) return;
    if (!S.home) await load();
    stop(true); closePop();
    const l = level(id); if (!l) return;
    while (at > 0 && (!l.steps[at].page || l.steps[at].page === "chat")) at--;      // the chat of this step may be gone: go back to a place that can be found
    cur = { l, i: at, skipped: false, auto: true, clicked: new Set() }; painted = "";
    mark({ at: `${id}:${at}` }); timer = setInterval(tick, 160); tick();
  }
  function stop(quiet) {
    clearInterval(timer); if (!cur && !painted) return;
    if (cur && cur.busy && cur.l.steps[cur.i].long) tab.set("park", { l: cur.l.id, chat: here() });      // it is still being made: he is called back
    cur = null; painted = ""; document.querySelectorAll(".gd-hole, .gd-tip").forEach((x) => x.remove());
    if (!quiet && location.hash === "#/first") page();
  }
  function step(n, by) {
    cur.i = n; cur.base = null; cur.busy = false; cur.failed = false; cur.since = 0; cur.moved = false; cur.lit = null; cur.pressed = 0; cur.clicked.clear(); if (by) cur.auto = false;
    if (n < cur.l.steps.length) return mark({ at: `${cur.l.id}:${n}` });
    return finish(cur.skipped);
  }
  async function finish(later) {
    const l = cur.l; clearInterval(timer); cur = null;
    await mark(later ? { later: l.id, at: "" } : { done: l.id, at: "" });
    card(l, later);
  }
  function met(s) {
    const d = s.done, v = talkNow();
    if (d.hash) return new RegExp(d.hash).test(location.hash);
    if (d.fresh) return !!here() && !!cur.base && here() !== cur.base.chat;
    if (d.see) return !!find(d.see) && !!v && !v.busy;
    if (d.filled) {                                             // sent with Enter, written by the button, or typed and then left alone for a moment
      const t = (find(d.filled) || {}).value || ""; if (t !== cur.typed) { cur.typed = t; cur.typedAt = Date.now(); }
      return !!(v && v.busy) || !!t.trim() && (cur.wrote || Date.now() - cur.typedAt > 1300);
    }
    if (d.path) return new RegExp(d.path).test(location.pathname + location.hash);
    if (d.click) return cur.clicked.has(d.click) && (!d.shut || !document.querySelector(".modal"));
    if (d.ready) return ready();
    if (d.inside) return !!v && !v.loose;
    if (!d.run || !v || v.busy || !cur.base) return false;
    return runs() > (cur.base.chat === here() ? cur.base.runs : s.page === "deck" ? Infinity : 0);
  }
  function tick() {
    if (!cur || !S.home) return;
    let s = cur.l.steps[cur.i];
    if (here()) { const prev = cur.i ? cur.l.steps[cur.i - 1] : null; cur.chat = cur.i && cur.l.steps[cur.i].page === "chat" && !(prev && prev.done.fresh) ? cur.chat || here() : here(); if (PAGES.deck()) tab.set("deck", here()); }
    if (met(s)) { cur.wrote = false; return step(cur.i + 1, true); }
    const v = talkNow(), busy = !!(v && v.busy) && !s.done.fresh && (!!cur.base || !s.page || PAGES[s.page]());      // work of this step, not of a chat he comes from
    if (cur.pressed && v && !v.busy && here() === cur.where && v.chat.messages.length > cur.said) { cur.pressed = 0; cur.busy = true; }      // answered before it was seen working
    const pressed = s.wait && !busy && cur.pressed && (Date.now() - cur.pressed < 12000 || cur.lit && cur.lit.isConnected && cur.lit.disabled) && !document.querySelector(".toast2.bad");      // the press is on its way to the server
    if (pressed) return paint("wait", null, T(s.wait), []);
    if (busy && s.wait) { cur.pressed = 0; cur.busy = true; if (cur.base == null) cur.base = { chat: here(), runs: runs() }; return paint("wait", null, T(s.wait), s.long ? [[L("好，先看别的", "Fine, go on"), park, true]] : []); }
    if (cur.busy && !busy) {                                    // it ended without a result: the reason stands in the chat, and the box is empty again
      let back = cur.i - 1; while (back >= 0 && !(cur.l.steps[back].done.filled || cur.l.steps[back].done.fresh)) back--;
      cur.busy = false; cur.base = null;
      if (back >= 0 && /^(send|start)$/.test(s.light[0])) { step(back); cur.failed = true; s = cur.l.steps[cur.i]; } else cur.failed = true;
    }
    const top = [...document.querySelectorAll(".modal")].pop() || document.querySelector(".viewer");
    let name = "", n = null;
    for (const x of s.light) { const y = find(x), a = y && y.getAttribute("href"); if (y && !(a && a.endsWith(location.hash || "#/"))) { name = x; n = y; break; } }
    const right = !s.page || PAGES[s.page](), inside = n && n.closest("#side");
    if (n && right && (s.done.run || s.done.fresh) && !cur.base) cur.base = { chat: here(), runs: runs() };
    if (!right && !(n && s.page === "connect")) return elsewhere(s);
    if (top && !(n && top.contains(n))) { const x = top.querySelector('[data-guide="close"], [data-guide="viewer-close"]'); if (x) return paint("close", x, L("看完了就关上，接着走。", "Close this when you have seen it, then go on."), []); }
    if (!n) { cur.since = cur.since || Date.now(); if (Date.now() - cur.since > 6000) paint("none", null, T(s), extras(s), s.done.ready ? "" : L("这一页现在没有这个按钮，可以先跳过。", "This page does not have that button now. You can skip it.")); return; }
    cur.since = 0;
    if (inside && slim() && !document.body.classList.contains("side-open")) { const m = find("menu"); if (m) return paint("menu", m, L("先点左上角的菜单。", "Open the menu first, top left."), []); }
    const bare = s.model && !ready();
    paint(name, n, T(bare ? s.bare : (s.say && s.say[name]) || s), extras(s), cur.failed ? oops() : "");
  }
  const oops = () => L("刚才没做成，原因写在对话里。再试一次，或者跳过。", "That did not work. The reason is in the chat. Try again or skip it.");
  function extras(s) {
    const out = [];
    if (s.fill && !((find(s.done.filled) || {}).value || "").trim()) { const r = last(), f = ((r && r.report && r.report.forms) || [])[1] || [], line = s.fill[lang()].find(([x]) => !x || f.includes(x))[1]; out.push([line, () => { const b = find("say-box"); if (!b) return; b.value = line; b.dispatchEvent(new Event("input")); cur.wrote = true; }, true]); }
    if (s.none) out.push([T(s.none), () => { cur.skipped = true; step(cur.i + 1); cur.auto = true; }, false, true]);
    if (s.model && !ready()) out.push([L("知道了", "I see"), () => { cur.skipped = true; step(cur.l.steps.length); }, true, true]);
    return out;
  }
  const last = () => { const v = talkNow(), m = v && [...v.chat.messages].reverse().find((x) => x.run); return m && v.runs.find((r) => r.id === m.run); };
  /** The step belongs to another page. At the start of a level he is taken there; later he is asked, he may still be reading. */
  function elsewhere(s) {
    if (s.model && !ready()) return paint("away", null, T(s.bare || s), extras(s));
    if (cur.going) return;
    const there = async () => {
      if (cur.going) return; const me = cur; me.going = true;
      try {
        if (s.page === "know") { location.href = "/knowledge/"; return; }
        if (s.page === "edit") { location.href = "/edit/"; return; }
        let to = ADDRESS[s.page] || (s.page === "chat" ? me.chat && "#/c/" + me.chat : s.page === "project" ? me.chat && "#/p/" + me.chat.split("/")[0] : "");
        if (s.page === "deck") { const x = await deck(); if (cur !== me) return; if (!x) { me.empty = true; return; } to = "#/c/" + x; }
        if (!to) { step(0); me.auto = true; return; }
        me.auto = false; if (location.hash === to) return; go(to);
        const end = Date.now() + 6000; while (cur === me && Date.now() < end && !PAGES[s.page]()) await new Promise((k) => setTimeout(k, 120));
      } finally { me.going = false; }
    };
    if (cur.empty) return paint("empty", null, L("先拿一份做好的来练手，资料是编的。", "First take a finished deck to practise on. Its papers are invented."), [[L("拿一份", "Get one"), async () => { const me = cur; me.going = true; try { const r = await W(`/demos/${G.example[lang()]}/finished`, "POST"); me.empty = false; go(`#/c/${r.pid}/${r.cid}`); setTimeout(() => { me.going = false; }, 1500); } catch (e) { me.going = false; fail(e); } }, true]]);
    if (cur.auto) return void there();
    paint("away", null, !cur.failed && T(s.away) || L("这一关的下一步在另一页。", "The next step is on another page."), [[L("带我去", "Take me there"), there, true]], cur.failed ? oops() : "");
  }

  /* ---------- a deck that takes minutes: he goes on, and is called back */
  function park() {
    const l = cur.l; tab.set("park", { l: l.id, chat: here() }); mark({ at: "" }); cur.busy = false; stop(true);
    const n = after(l.id); if (n) start(n.id); else go("#/first");
  }
  let asking = 0;
  setInterval(async () => {
    const p = tab.get("park"); if (!p || !G || asking || !window.dsShell || document.hidden) return;
    asking = 1;
    try {
      const [a, b] = p.chat.split("/"), v = await W(`/projects/${a}/chats/${b}`).catch(() => null);
      if (v && v.busy) return;
      tab.set("park", null); if (!v) return;
      const ok = (v.chat.messages[v.chat.messages.length - 1] || {}).kind === "run"; if (ok) await mark({ done: p.l });
      if (location.hash === "#/first") page();
      call?.remove(); call = h("div", { class: "gd-call", role: "status" }, h("span", {}, ok ? L("你的胶片做好了。", "Your deck is ready.") : L("那份胶片没做成，原因写在对话里。", "That deck was not made. The reason is in the chat.")),
        h("button", { class: "btn sm accent", onclick: () => { call.remove(); stop(true); go("#/c/" + p.chat); } }, L("打开看看", "Open it")), h("button", { class: "mini", "aria-label": L("关闭", "Close"), html: ICON.x, onclick: () => call.remove() }));
      document.body.append(call);
    } finally { asking = 0; }
  }, 4000);

  /* ---------- the light and the line of text */
  const low = (t, on) => t.classList.toggle("gd-low", !!on || slim() && !!document.querySelector(".viewer"));      // the corner below: the head of the page is needed
  function paint(name, n, text, buttons, note) {
    const l = cur.l, key = [l.id, cur.i, name, text, note, buttons.map((b) => b[0]), lang()].join("|");
    let hole = document.querySelector(".gd-hole"), tip = document.querySelector(".gd-tip");
    if (key !== painted || !tip) {
      painted = key; tip?.remove();
      tip = h("div", { class: "gd-tip", role: "region", "aria-label": L("入门", "First steps") },
        h("div", { class: "gd-top" }, h("span", {}, T(l)), h("i", { class: "gd-dots", "aria-label": `${cur.i + 1} / ${l.steps.length}` }, l.steps.map((_, i) => h("i", { class: i < cur.i ? "was" : i === cur.i ? "now" : null }))), h("button", { class: "mini", "aria-label": L("先不走了", "Leave the tour"), title: L("先不走了（Esc），下次从这里接着", "Leave (Esc). You go on from here next time"), html: ICON.x, onclick: () => stop() })),
        note ? h("p", { class: "gd-note" }, note) : null, h("p", { "aria-live": "polite" }, name === "wait" ? h("i", { class: "gd-spin" }) : null, named(text)),
        l.steps[cur.i] && l.steps[cur.i].expect && name !== "wait" ? h("p", { class: "gd-expect" }, T(l.steps[cur.i].expect)) : null,
        h("div", { class: "gd-btns" }, buttons.map(([t, on, first]) => h("button", { class: "btn sm" + (first ? " primary" : ""), onclick: on }, t)), ["wait", "close", "menu", "empty"].includes(name) || buttons.some((b) => b[3]) ? null : h("button", { class: "gd-skip", onclick: () => { if (name !== "none") cur.skipped = true; step(cur.i + 1); cur.auto = true; } }, L("跳过", "Skip"))));
      document.body.append(tip); cur.scrolled = false;
      const a = document.activeElement; if (n && (!a || a === document.body)) n.focus({ preventScroll: true });
    }
    if (!n) { hole?.remove(); tip.style.cssText = ""; tip.classList.add("gd-dock"); low(tip, name === "none"); return; }
    let r = n.getBoundingClientRect(); const roof = n.closest(".thread2 > div, .wrap") ? 60 : 4, out = () => r.bottom < roof || r.top > innerHeight - 20;      // a talk scrolls under its head
    if (cur.lit !== n) { cur.lit = n; if (r.top < roof || r.bottom > innerHeight - 20) { n.scrollIntoView({ block: "center" }); r = n.getBoundingClientRect(); } }
    else if (out() && !cur.moved) { n.scrollIntoView({ block: "center" }); r = n.getBoundingClientRect(); }
    if (!hole) { hole = h("div", { class: "gd-hole", "aria-hidden": "true" }); document.body.append(hole); }
    const away = out(); hole.hidden = away; tip.classList.toggle("gd-dock", away);
    if (away) { tip.style.cssText = ""; return; }                 // he scrolled off to read: no light, the text waits in the corner
    const p = 5, x = Math.max(3, r.left - p), y = Math.max(3, r.top - p), w = Math.min(innerWidth - 3, r.right + p) - x, t = Math.min(innerHeight - 3, r.bottom + p) - y;
    hole.style.cssText = `left:${x}px;top:${y}px;width:${w}px;height:${t}px`;
    const W0 = tip.offsetWidth, H0 = tip.offsetHeight, gap = 12, m = 10, X = Math.min(Math.max(m, x + w / 2 - W0 / 2), innerWidth - W0 - m), Y = Math.min(Math.max(m, y + t / 2 - H0 / 2), innerHeight - H0 - m);
    const box = name === "send" && n.closest(".composer2"), up = (box ? box.getBoundingClientRect().top : y) - H0 - gap;      // the words he is about to send stay in sight
    const spots = [...(box ? [] : [[X, y + t + gap]]), [X, up], [x + w + gap, Y], [x - W0 - gap, Y]].filter(([a, b]) => a >= m && b >= m && a + W0 <= innerWidth - m && b + H0 <= innerHeight - m);
    const [a, b] = (n.closest("#side") ? spots.find(([a]) => a > x + w) : cur.l.steps[cur.i].above ? spots.find(([, b]) => b < y) : null) || spots[0] || [innerWidth - W0 - m, y > innerHeight / 2 ? m + 50 : innerHeight - H0 - m];
    tip.style.cssText = `left:${a}px;top:${b}px`;
  }
  const follow = () => { if (cur && painted) requestAnimationFrame(tick); };
  addEventListener("resize", follow); addEventListener("scroll", follow, true);
  for (const e of ["wheel", "touchmove"]) addEventListener(e, () => { if (cur) cur.moved = true; }, { passive: true, capture: true });
  addEventListener("click", (e) => { if (!cur) return; for (let n = e.target.closest("[data-guide]"); n; n = n.parentElement && n.parentElement.closest("[data-guide]")) { cur.clicked.add(n.dataset.guide); if (cur.lit === n && !(n.dataset.guide === "send" && !find("say-box").value.trim())) { const v = talkNow(); cur.pressed = Date.now(); cur.where = here(); cur.said = v ? v.chat.messages.length : 0; } } }, true);
  addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !(cur || pop || document.querySelector(".gd-tip"))) return;
    e.preventDefault(); e.stopImmediatePropagation(); if (pop) closePop(); else stop();
  }, true);

  /* ---------- after a level, the list of levels, the last card */
  const after = (id) => { const i = G.levels.findIndex((x) => x.id === id), p = tab.get("park"), left = (x) => !state.done[x.id] && !state.later[x.id] && !(p && p.l === x.id); return [...G.levels.slice(i + 1), ...G.levels.slice(0, Math.max(0, i))].find(left); };
  const bar = () => h("div", { class: "gd-bar", role: "img", "aria-label": `${count()} / ${G.levels.length}` }, G.levels.map((x) => h("i", { class: state.done[x.id] ? "on" : state.later[x.id] ? "half" : null })));
  function card(l, later) {
    document.querySelectorAll(".gd-hole, .gd-tip").forEach((x) => x.remove()); painted = "card";
    const n = after(l.id), nokey = later && l.model && !ready();
    const c = h("div", { class: "gd-tip gd-dock gd-end", role: "region", "aria-label": L("入门", "First steps") }, h("div", { class: "gd-top" }, h("b", {}, later ? null : h("span", { class: "gd-tick", html: CHECK }), T(l)), h("span", {}, `${count()} / ${G.levels.length}`)), bar(),
      h("p", {}, nokey ? L("差一步：连上模型后回来做完。", "One thing is left: come back when a model is connected.") : named(T(l.end))),
      h("div", { class: "gd-btns" }, h("button", { class: "btn sm primary", onclick: () => { c.remove(); painted = ""; n ? start(n.id) : go("#/first"); } }, n ? L("下一关：", "Next: ") + T(n) : L("看看都会了什么", "See what you can do now")), n ? h("button", { class: "btn sm ghost", onclick: () => { c.remove(); painted = ""; } }, L("先到这", "Stop here")) : null));
    document.body.append(c); low(c); c.querySelector(".btn").focus({ preventScroll: true });
  }
  async function page() {
    await loaded; if (!G) return show(h("div", { class: "wrap" }, h("div", { class: "empty" }, L("教程没有打开，请刷新", "The tour did not open, please reload"))));
    const [at, n] = state.at.split(":"), p = tab.get("park"), open = G.levels.filter((x) => !state.done[x.id]), all = !open.length, near = !all && open.every((x) => state.later[x.id]);
    const first = level(at) || open.find((x) => !state.later[x.id]) || open[0];
    show(h("div", { class: "wrap" }, h("h1", {}, all ? L("都会了", "You know it all") : L("入门", "First steps")),
      h("p", { class: "lead" }, all || near ? L("接下来用自己的资料试这三件事。", "Now try these three with papers of your own.") + (near ? L("连上模型后，再回来做完剩下的。", " Come back for the rest when a model is connected.") : "") : L("点着真的按钮学。每一关不到一分钟，随时可以停。", "Learn on the real buttons. A level takes less than a minute, and you can stop at any time.")), bar(),
      all || near ? h("div", { class: "rows2 gd-last" }, G.last.map((x) => h("button", { onclick: () => { if (x.say) S.draft = { text: T(x.say), make: "", files: [], kind: "" }; go(x.go); } }, h("span", { class: "g" }, T(x)), h("span", { class: "muted" }, L("去试", "Try it"))))) : null,
      h("div", { class: "rows2 gd-list" }, G.levels.map((x, i) => { const done = state.done[x.id], half = state.later[x.id], on = at === x.id, wait = p && p.l === x.id; return h("div", {}, h("span", { class: "gd-no" + (done ? " on" : ""), html: done ? CHECK : String(i + 1) }), h("div", { class: "g" }, T(x), wait ? h("small", {}, L("正在做，好了叫你", "Being made, you will be called")) : half && x.model && !ready() ? h("small", {}, L("差一步：先连上模型", "One thing left: connect a model")) : null),
        h("button", { class: "btn sm" + (x === first && !near ? " primary" : done ? " ghost" : ""), onclick: () => start(x.id, on ? +n || 0 : 0) }, on ? L("接着走", "Go on") : done ? L("再走一遍", "Again") : L("开始", "Start"))); }))));
  }
  /** The card of the first visit, in the flow of the front page. It goes for good with "not now", or once there is a chat. */
  function welcome() {
    const box = h("div", { class: "gd-hello gd-chip", hidden: true });
    loaded.then(() => {
      if (!G || state.off || state.at || count() || Object.keys(state.later).length || S.home.chats.length || S.home.projects.length) return;
      box.append(h("span", {}, L("带我看看", "Show me around")),
        h("button", { class: "btn primary sm", onclick: () => start("look") }, L("开始", "Start")), h("button", { class: "btn ghost sm", onclick: () => { box.remove(); mark({ off: true }); } }, L("先不用", "Not now")));
      box.hidden = false;
    });
    return box;
  }
  /* ---------- a small "?" beside two things that need a word */
  function closePop() { pop?.remove(); pop = null; }
  function hint(id) {
    const b = h("button", { class: "gd-q", type: "button", "aria-label": id === "project" ? L("项目是什么", "What is a project?") : L("模板是什么", "What is a template?"), onclick: async (e) => {
      e.stopPropagation(); const was = pop && pop.dataset.id === id; closePop(); await loaded; if (was || !G) return;
      const x = G.hints[id], r = b.getBoundingClientRect(); pop = h("div", { class: "gd-pop", "data-id": id, role: "dialog", "aria-label": b.getAttribute("aria-label") }, h("p", {}, T(x)), h("button", { class: "btn sm primary", onclick: () => { document.body.classList.remove("side-open"); start(x.level); } }, L("带我走一遍", "Show me")));
      document.body.append(pop); pop.style.left = Math.max(10, Math.min(r.left, innerWidth - pop.offsetWidth - 10)) + "px"; pop.style.top = (r.bottom + pop.offsetHeight + 16 > innerHeight ? r.top - pop.offsetHeight - 8 : r.bottom + 8) + "px"; pop.querySelector("button").focus();
    } }, "?");
    return b;
  }
  addEventListener("pointerdown", (e) => { if (pop && !pop.contains(e.target) && !e.target.closest(".gd-q")) closePop(); }, true);
  addEventListener("hashchange", closePop);
  loaded.then(() => {
    try {
      if (!sessionStorage.getItem("gd-resume") || !state || !state.at) return;
      sessionStorage.removeItem("gd-resume");
      const [id, n] = state.at.split(":");
      if (id) start(id, +n || 0);
    } catch (e) { /* private window: he presses First steps */ }
  });
  window.dsGuide = { start, stop, page, welcome, hint };
})();
