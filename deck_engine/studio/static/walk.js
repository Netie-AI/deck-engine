/* Continues First steps on /edit/ and /knowledge/, which do not load guide.js. Same guide.json, same store. */
(() => {
  "use strict";
  if (!/^\/(edit|knowledge)\//.test(location.pathname)) return;
  const L = (zh, en) => ((window.dsLang && window.dsLang()) === "en" ? en : zh);
  const h = (tag, a, ...kids) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(a || {})) { if (v == null || v === false) continue; if (k.startsWith("on")) n[k] = v; else if (k === "html") n.innerHTML = v; else n.setAttribute(k, v === true ? "" : v); }
    for (const x of kids.flat(5)) if (x != null && x !== false) n.append(x.nodeType ? x : document.createTextNode(x));
    return n;
  };
  const named = (t) => String(t || "").split(/(\[\[.+?\]\])/).map((x) => (x.startsWith("[[") ? h("b", { class: "ctl" }, x.slice(2, -2)) : x));
  const shown = (n) => n.getClientRects().length > 0 && getComputedStyle(n).visibility !== "hidden";
  const find = (name) => {
    const all = [...document.querySelectorAll(`[data-guide="${name.split("@")[0]}"]`)];
    const hit = all.filter((x) => shown(x) || x.closest("#side") || x.closest(".side")).pop() || null;
    if (hit && hit.closest(".sh-more-list") && hit.closest(".sh-more-list").hidden && window.dsShell && window.dsShell.openMore) window.dsShell.openMore();
    return hit && (shown(hit) || hit.closest(".sh-more-list")) ? hit : all.filter(shown).pop() || hit;
  };
  let G = null, state = null, cur = null, painted = "";
  const page = () => (location.pathname.startsWith("/edit") ? "edit" : location.pathname.startsWith("/knowledge") ? "know" : "");
  async function mark(x) { try { state = await (await fetch("/api/work/guide", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(x) })).json(); } catch (e) { /* the light still works */ } }
  function resume() { try { sessionStorage.setItem("gd-resume", "1"); } catch (e) { /* private window */ } }
  function met(s) {
    const d = s.done || {};
    if (d.path) return new RegExp(d.path).test(location.pathname + location.hash);
    if (d.click) return cur && cur.clicked.has(d.click);
    if (d.see) return !!find(d.see);
    return false;
  }
  function paint(n, s) {
    const l = cur.l, text = L((s.say && n && s.say[n.dataset.guide]) ? s.say[n.dataset.guide].zh : s.zh, (s.say && n && s.say[n.dataset.guide]) ? s.say[n.dataset.guide].en : s.en);
    const key = [l.id, cur.i, text].join("|");
    let tip = document.querySelector(".gd-tip"), hole = document.querySelector(".gd-hole");
    if (key !== painted || !tip) {
      painted = key; tip?.remove();
      tip = h("div", { class: "gd-tip", role: "region", "aria-label": L("入门", "First steps") },
        h("div", { class: "gd-top" }, h("span", {}, L(l.zh, l.en)), h("i", { class: "gd-dots" }, l.steps.map((_, i) => h("i", { class: i < cur.i ? "was" : i === cur.i ? "now" : null })))),
        h("p", {}, named(text)), s.expect ? h("p", { class: "gd-expect" }, L(s.expect.zh, s.expect.en)) : null);
      document.body.append(tip);
    }
    if (!n) { hole?.remove(); tip.classList.add("gd-dock"); tip.style.cssText = ""; return; }
    const r = n.getBoundingClientRect();
    if (!hole) { hole = h("div", { class: "gd-hole", "aria-hidden": "true" }); document.body.append(hole); }
    hole.style.cssText = `left:${Math.max(3, r.left - 5)}px;top:${Math.max(3, r.top - 5)}px;width:${r.width + 10}px;height:${r.height + 10}px`;
    tip.style.cssText = `left:${Math.min(innerWidth - 330, Math.max(10, r.left))}px;top:${Math.min(innerHeight - 160, r.bottom + 12)}px`;
  }
  async function tick() {
    if (!cur || !G) return;
    const s = cur.l.steps[cur.i];
    if (!s) return;
    if (met(s)) {
      const n = cur.i + 1;
      if (n >= cur.l.steps.length) { await mark({ done: cur.l.id, at: "" }); resume(); location.href = "/#/first"; return; }
      await mark({ at: `${cur.l.id}:${n}` }); cur.i = n; cur.clicked = new Set(); painted = ""; return;
    }
    if (s.page && s.page !== page()) { resume(); return; }
    let n = null;
    for (const x of s.light || []) { const y = find(x); if (y) { n = y; break; } }
    paint(n, s);
  }
  addEventListener("click", (e) => { if (!cur) return; for (let n = e.target.closest("[data-guide]"); n; n = n.parentElement && n.parentElement.closest("[data-guide]")) cur.clicked.add(n.dataset.guide); }, true);
  Promise.all([fetch("/static/guide.json", { cache: "no-cache" }).then((r) => r.json()), fetch("/api/work/guide").then((r) => r.json())]).then(([g, s]) => {
    G = g; state = s;
    const [id, n] = String(state.at || "").split(":");
    const l = G.levels.find((x) => x.id === id);
    if (!l) return;
    cur = { l, i: +n || 0, clicked: new Set() };
    const here = page();
    const step = l.steps[cur.i];
    if (!step) return;
    const mine = step.page === here || !!(step.done && step.done.path && new RegExp(step.done.path).test(location.pathname));
    if (!mine) return;
    if (step.done && step.done.path && new RegExp(step.done.path).test(location.pathname)) {
      mark({ at: `${l.id}:${cur.i + 1}` }).then(() => { cur.i += 1; tick(); });
    }
    setInterval(tick, 200); tick();
  }).catch(() => null);
})();
