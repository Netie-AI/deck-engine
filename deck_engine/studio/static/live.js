/* The one card that shows work in progress, on every page: what is being made, the step now, how far, how long still, and proof
   that it is alive. The figures come from the server (studio/pace.py); between two answers the card counts on by itself, so it
   moves all the time. dsLive.card(job, {title, sub, tell, small}) gives the same element again for the same job: put it in the
   page once and call card() with every answer. */
window.dsLive = (() => {
  "use strict";
  const lang = () => window.dsLang();             // one rule for every page: shell.js
  const L = (en, zh) => (lang() === "zh" ? zh : en);
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  const css = el("link"); css.rel = "stylesheet"; css.href = "/static/live.css"; document.head.append(css);
  const cards = new Map();
  const running = (j) => (j.status || j.state) === "running";

  /** 134 -> "2 min 15 s". Under a minute to the second, above it in steps of 5 s: finer than that would only flicker. */
  function span(s) {
    s = Math.max(0, Math.round(s)); if (s >= 60) s = Math.round(s / 5) * 5;
    const m = Math.floor(s / 60), r = s % 60;
    return m >= 60 ? L(`${Math.floor(m / 60)} h ${m % 60} min`, `${Math.floor(m / 60)} 小时 ${m % 60} 分`) : m ? L(`${m} min${r ? ` ${r} s` : ""}`, `${m} 分${r ? ` ${r} 秒` : "钟"}`) : L(`${r} s`, `${r} 秒`);
  }
  /** Now, from the last answer: seconds spent, seconds left (null: not known), percent (null: not known). */
  function at(j, got) {
    const p = j.pace, on = (Date.now() - got) / 1000;
    if (!p) return { spent: Math.max(0, Date.now() / 1000 - (j.created || j.at || Date.now() / 1000)), left: null, pct: null, on };
    const left = p.left == null ? null : Math.max(0, p.left - on), spent = p.spent + on;
    return { spent, left, pct: left == null ? (p.by === "end" ? p.pct : null) : Math.min(98, Math.max(p.pct, (100 * spent) / (spent + Math.max(left, 1)))), on };
  }
  const leftText = (left) => (left == null ? "" : left < 4 ? L("a few seconds left", "还要几秒") : L(`about ${span(left)} left`, `大约还要 ${span(left)}`));

  /* what is being made, drawn while it is made */
  const LOOK = { deck: "wide", chat: "wide", doc: "tall", workbook: "grid", app: "win", media: "pic", film: "film" };
  const look = (j) => { const d = String(j.does || ""); return /doc/.test(d) ? "tall" : /sheet/.test(d) ? "grid" : /app/.test(d) ? "win" : /film/.test(d) ? "film" : /poster/.test(d) ? "pic" : LOOK[j.engine] || "wide"; };
  function scene(kind) { const s = el("div", "lv-scene lv-s-" + kind); s.setAttribute("aria-hidden", "true"); const p = el("div", "lv-page"); for (let i = 0; i < 6; i++) p.append(el("i")); s.append(el("div", "lv-back"), p); return s; }

  function build(j) {
    const n = el("div", "lv"); n.setAttribute("role", "status"); n.id = "prog";
    const c = { n, j, got: Date.now(), o: {}, title: el("b", "lv-title"), sub: el("div", "lv-sub"), now: el("div", "lv-now"), bar: el("div", "lv-bar"), fill: el("i"), pct: el("span", "lv-pct"), left: el("span", "lv-left"), spent: el("span", "lv-spent"), tiles: el("div", "lv-tiles"), list: el("ol", "lv-steps"), life: el("div", "lv-life"), said: "" };
    c.bar.append(c.fill); c.bar.setAttribute("role", "progressbar"); c.bar.setAttribute("aria-valuemin", "0"); c.bar.setAttribute("aria-valuemax", "100");
    const words = el("div", "lv-words"), top = el("div", "lv-top"), foot = el("div", "lv-foot"); top.append(scene(look(j)), words);
    words.append(c.title, c.sub, c.now); foot.append(c.pct, c.left, c.spent); n.append(top, c.bar, foot, c.tiles, c.list, c.life);
    return c;
  }
  function steps(c) {
    const tell = c.o.tell || ((t) => t), j = c.j, p = j.pace;
    const rows = j.stages && j.stages.length ? j.stages.map((s) => ({ state: s.state, say: tell(s.label), more: s.detail ? tell(s.detail) : "", secs: s.ms == null ? null : s.ms / 1000 }))
      : p ? p.steps.map((s) => ({ state: s.on ? (running(j) ? "running" : "done") : "done", say: tell(s.say), more: "", secs: s.on ? null : s.secs })) : [];
    const key = JSON.stringify(rows); if (key === c.key) return; c.key = key;
    c.list.replaceChildren(...rows.map((r) => { const li = el("li", r.state); li.append(el("span", "ic"), el("span", "lb", r.say), el("span", "ms", r.secs == null || r.secs < .05 ? "" : r.secs < 10 ? L(`${r.secs.toFixed(1)} s`, `${r.secs.toFixed(1)} 秒`) : span(r.secs)));
      if (r.more) li.append(el("span", "dt", r.more)); return li; }));
    const now = rows.find((r) => r.state === "running"); c.now.textContent = now ? [now.say, now.more].filter(Boolean).join(L(": ", "：")) : running(j) ? L("Starting", "开始") : "";
    const n = p && p.count; c.tiles.hidden = !n || n[1] > 40;
    if (n && n[1] <= 40 && c.tiles.dataset.n !== n.join()) { c.tiles.dataset.n = n.join(); c.tiles.replaceChildren(...Array.from({ length: n[1] }, (_, i) => el("i", i < n[0] ? "done" : i === n[0] ? "on" : ""))); c.tiles.title = `${n[0]} / ${n[1]}`; }
  }
  function tick(c) {
    const j = c.j, p = j.pace, t = at(j, c.got), on = running(j);
    c.n.classList.toggle("stopped", !on); c.n.classList.toggle("unknown", on && t.pct == null);
    if (!on) { c.fill.style.width = "100%"; c.pct.textContent = ""; c.left.textContent = ""; c.life.textContent = ""; return; }
    c.fill.style.width = t.pct == null ? "" : `${t.pct.toFixed(1)}%`; c.pct.textContent = t.pct == null ? "" : `${Math.floor(t.pct)}%`;
    if (t.pct == null) c.bar.removeAttribute("aria-valuenow"); else c.bar.setAttribute("aria-valuenow", String(Math.floor(t.pct)));
    c.left.textContent = t.left != null ? (p.by === "typical" ? L(`usually about ${span(t.left)} more`, `一般还要 ${span(t.left)}`) : leftText(t.left)) : p && p.by === "end" ? L("finishing", "收尾中") : p && t.spent > 3 ? L("first time on this computer, the time is not known yet", "这台电脑第一次做，还估不出时间") : "";
    c.left.title = p && p.by === "runs" ? L(`From ${p.runs} earlier runs on this computer`, `按这台电脑之前 ${p.runs} 次估的`) : p && p.by === "typical" ? L("A typical computer; from the second time on it is measured on this one", "按一般的电脑估的，第二次起按这台电脑算") : p && p.by === "count" ? L("From the pace of the parts already done", "按已经做完的部分的速度估的") : "";
    c.spent.textContent = `${Math.floor(t.spent / 60)}:${String(Math.floor(t.spent % 60)).padStart(2, "0")}`;
    let life = "", bad = "";
    if (t.on > 12 && !document.hidden) { bad = "bad"; life = L("Deck Studio is not answering. Is it still running? Look for its icon next to the clock.", "程序没有回应。它还开着吗？看看右下角时钟旁边的图标。"); }
    else if (p && p.asking) { const s = p.asking.secs + t.on, u = p.asking.usual; life = L(`The model is answering${p.asking.n > 1 ? ` ${p.asking.n} questions` : ""}: ${Math.round(s)} s${u ? `, usually ${Math.round(u)} s` : ""}`, `模型正在回答${p.asking.n > 1 ? ` ${p.asking.n} 个问题` : ""}：${Math.round(s)} 秒${u ? `，平时 ${Math.round(u)} 秒` : ""}`); }
    else if (p && p.quiet + t.on > 30) life = L(`Still working on this step, ${span(p.quiet + t.on)} so far`, `这一步还在做，已经 ${span(p.quiet + t.on)}`);
    if (life !== c.said) { c.said = life; c.life.textContent = life; c.life.className = "lv-life " + bad; }
  }
  function card(j, o) {
    let c = cards.get(j.id); if (!c) { c = build(j); cards.set(j.id, c); if (running(j) && window.dsShell) window.dsShell.refresh(); }       // the side panel hears of it at once
    if (j !== c.j || !c.key) { c.j = j; c.got = Date.now(); }
    c.o = { ...c.o, ...(o || {}) }; c.n.classList.toggle("small", !!c.o.small);
    c.title.textContent = c.o.title || ""; c.title.hidden = !c.o.title; c.sub.textContent = c.o.sub || ""; c.sub.hidden = !c.o.sub;
    steps(c); tick(c); return c.n;
  }
  setInterval(() => { for (const [id, c] of cards) { if (c.n.isConnected) { c.seen = true; tick(c); } else if (c.seen && Date.now() - c.got > 60000) cards.delete(id); } }, 250);
  return { card, at, span, leftText, running };
})();
