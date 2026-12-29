/* Memory map: what is remembered, by scope and type, with edit and forget. */
(() => {
  "use strict";
  const L = (zh, en) => (window.dsLang() === "zh" ? zh : en);
  const $ = (s) => document.querySelector(s);
  const h = (t, a, ...kids) => {
    const n = document.createElement(t);
    for (const [k, v] of Object.entries(a || {})) {
      if (v == null || v === false) continue;
      if (k.startsWith("on")) n[k] = v;
      else if (k === "value") n.value = v;
      else n.setAttribute(k, v === true ? "" : v);
    }
    for (const k of kids.flat(3)) if (k != null && k !== false) n.append(k.nodeType ? k : document.createTextNode(k));
    return n;
  };
  const S = { rows: [], scope: "", typ: "", err: "", q: "" };

  async function api(path, method, body) {
    const r = await fetch(path, { method: method || "GET", headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });
    const t = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(t.error || r.statusText);
    return t;
  }

  async function load() {
    S.err = "";
    try {
      const q = new URLSearchParams();
      if (S.scope) q.set("scope", S.scope);
      if (S.typ) q.set("typ", S.typ);
      const got = await api("/api/memory?" + q.toString());
      S.rows = got.live || [];
    } catch (e) {
      S.err = String(e.message || e);
    }
    draw();
  }

  function draw() {
    const pg = $("#pg");
    const scopes = [["", L("全部范围", "All scopes")], ["user", L("我", "User")], ["project", L("项目", "Project")], ["session", L("这次对话", "Session")]];
    const types = [["", L("全部类型", "All types")], ["preference", "preference"], ["style", "style"], ["correction", "correction"], ["fact", "fact"], ["person", "person"], ["word", "word"], ["open", "open"], ["form", "form"], ["lesson", "lesson"], ["pick", "pick"], ["edit", "edit"], ["delete", "delete"], ["session", "session"]];
    const scopeSel = h("select", { onchange: (e) => { S.scope = e.target.value; load(); } }, scopes.map(([v, t]) => h("option", { value: v, selected: S.scope === v }, t)));
    const typSel = h("select", { onchange: (e) => { S.typ = e.target.value; load(); } }, types.map(([v, t]) => h("option", { value: v, selected: S.typ === v }, t)));
    const find = h("input", { value: S.q, placeholder: L("检索", "Retrieve"), onkeydown: (e) => { if (e.key === "Enter") { S.q = e.target.value; retrieve(); } } });
    const addText = h("input", { maxlength: 400, placeholder: L("记住一句", "Remember a line"), style: "min-width:220px" });
    const groups = {};
    for (const r of S.rows) {
      const k = r.scope + (r.scope_id ? " / " + r.scope_id : "") + " · " + r.type;
      (groups[k] || (groups[k] = [])).push(r);
    }
    const body = [];
    for (const k of Object.keys(groups).sort()) {
      body.push(h("div", { class: "grp" }, k));
      for (const r of groups[k]) {
        const inp = h("input", { value: r.text, maxlength: 400, "aria-label": L("改这一条", "Edit") });
        inp.onchange = async () => { try { await api("/api/memory/" + r.id, "PATCH", { text: inp.value }); await load(); } catch (e) { S.err = String(e.message || e); draw(); } };
        const prov = r.provenance || {};
        const src = [prov.by, prov.where, prov.source, r.folded].filter(Boolean).join(" · ");
        body.push(h("div", { class: "row" },
          h("span", { class: "badge" }, "v" + r.version),
          h("div", {}, inp, h("small", {}, src + (r.valid_until ? L(" · 已结束", " · ended") : "") + " · " + Number(r.importance).toFixed(2))),
          h("button", { class: "btn ghost sm", onclick: async () => { await api("/api/memory/" + r.id, "DELETE"); await load(); } }, L("忘掉", "Forget"))));
      }
    }
    pg.replaceChildren(
      h("h1", {}, L("记忆地图", "Memory map")),
      h("p", { class: "lead" }, L("按范围和类型列出记住的内容。改一句或忘掉一句会写回本地库。折叠行指向表格库、口味、教训和同样式学习，不复制那些文件。", "What is remembered, by scope and type. Edit or forget writes back to the local store. Folded lines point at the form bank, taste, lessons and same-mode learning; they do not copy those files.")),
      h("div", { class: "tools" }, scopeSel, typSel, find,
        h("button", { class: "btn", onclick: () => { S.q = find.value; retrieve(); } }, L("检索", "Retrieve")),
        h("span", { class: "sp" }),
        h("a", { class: "btn ghost", href: "/api/memory/map.md" }, L("下载地图", "Download map")),
        h("button", { class: "btn", onclick: async () => { await api("/api/memory/consolidate", "POST"); await load(); } }, L("整理", "Consolidate"))),
      h("div", { class: "tools" }, addText, h("button", { class: "btn primary", onclick: async () => { try { await api("/api/memory", "POST", { text: addText.value, type: "preference", scope: "user" }); addText.value = ""; await load(); } catch (e) { S.err = String(e.message || e); draw(); } } }, L("记住", "Remember"))),
      ...(S.err ? [h("p", { class: "err" }, S.err)] : []),
      ...(S.rows.length ? body : [h("p", { class: "lead" }, L("还没有记住什么。", "Nothing is remembered yet."))]),
    );
  }

  async function retrieve() {
    try {
      const got = await api("/api/memory/retrieve?q=" + encodeURIComponent(S.q) + "&budget=400");
      S.rows = got.hits || [];
      S.err = "";
    } catch (e) {
      S.err = String(e.message || e);
    }
    draw();
  }

  load();
})();
