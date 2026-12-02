/* The App Studio template: one page that shows whatever data.js holds (window.APP_DATA).
   tables -> overview figures, a bar chart and a searchable, sortable table (a tracker adds items, kept in
   this browser); docs -> searchable sections; qa -> flashcards. No network: everything is in data.js. */
"use strict";
(function () {
  const D = window.APP_DATA || { title: "App", tables: [], docs: [], qa: [] };
  const zh = D.lang === "zh";
  const T = (en, cn) => (zh ? cn : en);
  const $ = (s, el) => (el || document).querySelector(s);
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k === "class") el.className = v;
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const c of kids.flat(9)) if (c !== null && c !== undefined && c !== false) el.append(c.nodeType ? c : String(c));
    return el;
  }
  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch (e) { return false; } },
  };
  const num = (v) => typeof v === "number" && isFinite(v);
  const fmt = (v, unit) => {
    if (!num(v)) return v === null || v === undefined ? "" : String(v);
    const s = Math.abs(v) >= 1000 ? v.toLocaleString(undefined, { maximumFractionDigits: 1 }) : String(Math.round(v * 100) / 100);
    return unit === "%" ? s + "%" : unit ? `${s} ${unit}` : s;
  };
  const tables = (D.tables || []).filter((t) => (t.rows || []).length);
  const docs = (D.docs || []).filter((d) => (d.sections || []).length);
  const qa = D.qa || [];
  const KEY = "app-studio:" + (D.id || D.title);

  $("#sub").textContent = D.summary || "";
  const tabs = [];
  if (tables.length) tabs.push(["overview", T("Overview", "概览")], ["data", D.kind === "tracker" ? T("Items", "事项") : T("Data", "数据")]);
  if (docs.length) tabs.push(["notes", D.kind === "knowledge" ? T("Handbook", "手册") : T("Notes", "资料")]);
  if (qa.length) tabs.push(["cards", T("Flashcards", "抽认卡")]);
  const first = { tracker: "data", knowledge: "notes", quiz: "cards" }[D.kind];
  let cur = tabs.some((t) => t[0] === first) ? first : (tabs[0] || [""])[0];
  function paintTabs() {
    $("#tabs").replaceChildren(...tabs.map(([k, label]) => h("button", { role: "tab", "aria-selected": String(k === cur), onclick: () => { cur = k; paintTabs(); show(); } }, label)));
  }
  function show() {
    const m = $("#main");
    const views = { overview, data: dataView, notes: notesView, cards: cardsView };
    m.replaceChildren(views[cur] ? views[cur]() : h("div", { class: "empty" }, T("Nothing to show yet.", "暂无内容。")));
  }

  /* overview: counts, totals and averages computed here from the rows, and one bar chart per table */
  function overview() {
    const out = h("div");
    const k = h("div", { class: "kpis" });
    for (const t of tables) {
      k.append(h("div", { class: "kpi" }, h("div", { class: "l" }, t.label), h("div", { class: "v" }, String(t.rows.length)), h("div", { class: "l" }, T("rows", "行"))));
    }
    const t0 = tables[0];
    for (const c of t0.columns.filter((c) => c.type === "number").slice(0, 3)) {
      const vals = t0.rows.map((r) => r[c.key]).filter(num);
      if (!vals.length) continue;
      const sum = vals.reduce((a, b) => a + b, 0);
      const ratio = c.unit === "%";
      k.append(h("div", { class: "kpi" }, h("div", { class: "l" }, (ratio ? T("Average ", "平均") : T("Total ", "合计")) + (c.label || c.key)),
        h("div", { class: "v" }, fmt(ratio ? sum / vals.length : sum, c.unit))));
    }
    out.append(k);
    for (const t of tables.slice(0, 3)) {
      const lab = t.columns.find((c) => c.type !== "number");
      const val = t.columns.find((c) => c.type === "number");
      if (!lab || !val) continue;
      let rows = t.rows.filter((r) => num(r[val.key]));
      const timeLike = /date|month|week|year|period|日期|月|周|年/i.test(lab.key + " " + (lab.label || ""));
      if (!timeLike) rows = [...rows].sort((a, b) => b[val.key] - a[val.key]);
      rows = rows.slice(0, 12);
      const max = Math.max(...rows.map((r) => Math.abs(r[val.key])), 1);
      out.append(h("div", { class: "card" }, h("h2", {}, `${val.label || val.key} ${T("by", "按")} ${lab.label || lab.key}`, h("span", { class: "muted small" }, ` · ${t.label}`)),
        h("div", { class: "bars", role: "list" }, rows.map((r) => h("div", { class: "bar", role: "listitem" },
          h("span", { class: "t", title: String(r[lab.key] ?? "") }, String(r[lab.key] ?? "")),
          h("span", { class: "b" }, h("i", { style: `width:${Math.max(1, (Math.abs(r[val.key]) / max) * 100)}%` })),
          h("span", { class: "n" }, fmt(r[val.key], val.unit)))))));
    }
    return out;
  }

  /* data: search, sort, filter by a status-like column, add items (tracker), export CSV */
  let ti = 0, q = "", sortKey = null, sortDir = 1, pick = null;
  function rowsOf(t) {
    const extra = D.kind === "tracker" && ti === 0 ? store.get(KEY + ":added", []) : [];
    return t.rows.concat(extra);
  }
  function dataView() {
    const t = tables[ti];
    const status = t.columns.find((c) => c.type !== "number" && /status|state|stage|progress|状态|进展|阶段/i.test(c.key + " " + (c.label || "")));
    let rows = rowsOf(t);
    const counts = {};
    if (status) for (const r of rows) counts[r[status.key] ?? ""] = (counts[r[status.key] ?? ""] || 0) + 1;
    if (status && pick !== null) rows = rows.filter((r) => String(r[status.key] ?? "") === pick);
    if (q) rows = rows.filter((r) => t.columns.some((c) => String(r[c.key] ?? "").toLowerCase().includes(q.toLowerCase())));
    if (sortKey) rows = [...rows].sort((a, b) => { const x = a[sortKey], y = b[sortKey]; return (num(x) && num(y) ? x - y : String(x ?? "").localeCompare(String(y ?? ""))) * sortDir; });
    const search = h("input", { type: "search", placeholder: T("Search", "搜索"), "aria-label": T("Search", "搜索"), value: q });
    search.addEventListener("input", () => { q = search.value; const p = search.selectionStart; show(); const s2 = $("input[type=search]"); s2.focus(); s2.setSelectionRange(p, p); });
    const tools = h("div", { class: "tools" },
      tables.length > 1 ? h("select", { "aria-label": T("Table", "表"), onchange: (e) => { ti = +e.target.value; pick = null; sortKey = null; show(); } },
        tables.map((x, i) => { const o = h("option", { value: String(i) }, x.label); if (i === ti) o.selected = true; return o; })) : null,
      search,
      h("span", { class: "muted small" }, `${rows.length} ${T("rows", "行")}`),
      h("button", { class: "btn", onclick: () => csv(t, rows) }, T("Export CSV", "导出 CSV")));
    const chips = status ? h("div", { class: "tools" }, h("button", { class: "chip", "aria-pressed": String(pick === null), onclick: () => { pick = null; show(); } }, T("All", "全部")),
      Object.entries(counts).slice(0, 10).map(([v, n]) => h("button", { class: "chip", "aria-pressed": String(pick === v), onclick: () => { pick = v; show(); } }, `${v || T("(blank)", "（空）")} · ${n}`))) : null;
    const head = h("tr", {}, t.columns.map((c) => h("th", { class: c.type === "number" ? "num" : "", scope: "col", onclick: () => { sortDir = sortKey === c.key ? -sortDir : 1; sortKey = c.key; show(); } },
      (c.label || c.key) + (c.unit && c.unit !== "%" ? ` (${c.unit})` : "") + (sortKey === c.key ? (sortDir > 0 ? " ▴" : " ▾") : ""))));
    const body = rows.slice(0, 500).map((r) => h("tr", {}, t.columns.map((c) => h("td", { class: c.type === "number" ? "num" : "" }, fmt(r[c.key], c.unit)))));
    const box = h("div", {}, tools, chips, D.kind === "tracker" && ti === 0 ? addForm(t) : null,
      h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, head), h("tbody", {}, body))),
      rows.length > 500 ? h("p", { class: "muted small" }, T(`First 500 of ${rows.length} rows shown; search to narrow.`, `仅显示前 500 行，共 ${rows.length} 行；可搜索筛选。`)) : null);
    return box;
  }
  function addForm(t) {
    const inputs = t.columns.slice(0, 6).map((c) => h("input", { type: "text", placeholder: c.label || c.key, "aria-label": c.label || c.key }));
    return h("details", {}, h("summary", { class: "small" }, T("Add an item (kept in this browser)", "新增一项（保存在本浏览器）")),
      h("div", { class: "add" }, inputs, h("button", { class: "btn primary", onclick: () => {
        const r = {};
        t.columns.slice(0, 6).forEach((c, i) => { const v = inputs[i].value.trim(); r[c.key] = c.type === "number" && v !== "" && isFinite(+v) ? +v : v; });
        const list = store.get(KEY + ":added", []);
        list.push(r);
        if (!store.set(KEY + ":added", list)) alert(T("This browser does not let the page keep data here.", "此浏览器不允许本页保存数据。"));
        show();
      } }, T("Add", "添加"))));
  }
  function csv(t, rows) {
    const esc = (v) => { const s = String(v ?? ""); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
    const text = [t.columns.map((c) => esc(c.label || c.key)).join(",")].concat(rows.map((r) => t.columns.map((c) => esc(r[c.key])).join(","))).join("\n");
    const a = h("a", { href: URL.createObjectURL(new Blob(["﻿" + text], { type: "text/csv" })), download: (t.label || "table").replace(/[^\w\-]+/g, "-") + ".csv" });
    document.body.append(a); a.click(); a.remove();
  }

  /* notes: the documents as sections, filtered by a search */
  let nq = "";
  function notesView() {
    const search = h("input", { type: "search", placeholder: T("Search the notes", "搜索资料"), "aria-label": T("Search", "搜索"), value: nq });
    search.addEventListener("input", () => { nq = search.value; const p = search.selectionStart; show(); const s2 = $("input[type=search]"); s2.focus(); s2.setSelectionRange(p, p); });
    const hit = (s) => !nq || (s.title + " " + (s.text || "") + " " + (s.items || []).join(" ")).toLowerCase().includes(nq.toLowerCase());
    const mark = (text) => {
      if (!nq) return text;
      const i = text.toLowerCase().indexOf(nq.toLowerCase());
      return i < 0 ? text : [text.slice(0, i), h("mark", {}, text.slice(i, i + nq.length)), text.slice(i + nq.length)];
    };
    const blocks = [];
    let n = 0;
    for (const d of docs) {
      const secs = d.sections.filter(hit);
      if (!secs.length) continue;
      blocks.push(h("div", { class: "card" }, h("h2", {}, d.name), secs.map((s) => {
        n++;
        return h("div", { class: "sec", id: `s${n}` }, s.title ? h("h3", {}, mark(s.title)) : null, s.text ? h("p", {}, mark(s.text)) : null,
          (s.items || []).length ? h("ul", {}, s.items.map((i) => h("li", {}, mark(i)))) : null);
      })));
    }
    return h("div", {}, h("div", { class: "tools" }, search, h("span", { class: "muted small" }, `${n} ${T("sections", "节")}`)),
      blocks.length ? blocks : h("div", { class: "empty" }, T("No section matches.", "没有匹配的内容。")));
  }

  /* flashcards from the questions and answers found in the files */
  let ci = 0, back = false;
  const score = store.get(KEY + ":score", { known: 0, again: 0 });
  function cardsView() {
    const c = qa[ci % qa.length];
    const face = h("div", { class: "face" + (back ? " back" : ""), role: "button", tabindex: "0", "aria-label": T("Turn the card", "翻面"),
      onclick: () => { back = !back; show(); }, onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); back = !back; show(); } } }, back ? c.a : c.q);
    const next = (k) => { if (k) { score[k]++; store.set(KEY + ":score", score); } ci = (ci + 1) % qa.length; back = false; show(); };
    return h("div", { class: "flash" }, h("p", { class: "muted small" }, `${T("Card", "第")} ${(ci % qa.length) + 1} / ${qa.length} · ${T("knew", "会")} ${score.known} · ${T("again", "再看")} ${score.again}`),
      face, h("div", { class: "row" },
        h("button", { class: "btn", onclick: () => next("again") }, T("Not yet", "还不会")),
        h("button", { class: "btn primary", onclick: () => next("known") }, T("Knew it", "会了")),
        h("button", { class: "btn", onclick: () => { for (let i = qa.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [qa[i], qa[j]] = [qa[j], qa[i]]; } ci = 0; back = false; show(); } }, T("Shuffle", "打乱"))));
  }

  $("#foot").textContent = (D.sources && D.sources.length ? T("From: ", "来源：") + D.sources.join(zh ? "、" : ", ") + ". " : "") +
    T("Made with App Studio. Works offline; nothing is sent anywhere.", "由 App Studio 生成。离线可用，不向任何地方发送数据。");
  paintTabs();
  show();
})();
