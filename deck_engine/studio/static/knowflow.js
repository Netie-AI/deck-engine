/* What the knowledge shelf shows on more than one page: a process as a small picture, and the places of the process a file rests on. */
window.dsKnow = (() => {
  "use strict";
  const L = (zh, en) => (window.dsLang() === "en" ? en : zh);
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  const css = el("link"); css.rel = "stylesheet"; css.href = "/static/knowflow.css"; document.head.append(css);

  /** f: {name, steps: [{n, name, role, open}]}. Boxes in a row that wraps; every box leads to the step. tab: open in a new tab. */
  function flow(f, tab) {
    const box = el("ol", "kf"); box.setAttribute("aria-label", L(`「${f.name}」的步骤`, `Steps of ${f.name}`));
    for (const s of f.steps) {
      const li = el("li"), a = el("a", "kf-s"); a.href = s.open || "#"; if (tab) a.target = "_blank";
      a.append(el("i", "", s.n), el("b", "", s.name)); a.append(el("span", s.role ? "" : "none", s.role || L("没写谁负责", "nobody named")));
      li.append(a); box.append(li);
    }
    return box;
  }
  const link = (x) => { const a = el("a", "", `${x.from ? x.from + " · " : ""}${x.loc || L("打开", "open")}`); a.href = x.open; a.target = "_blank"; return a; };
  /** Hints: where the papers of a project and the process do not agree. */
  function hints(xs) {
    if (!xs || !xs.length) return null;
    const d = el("div", "kh"), ul = el("ul"); d.append(el("b", "", L("和流程对了一遍，请看这几处", "Checked against the process, please look at these")), ul);
    for (const x of xs) { const li = el("li", "", x.text + " "); if (x.open) li.append(link({ open: x.open, loc: L("看流程", "see the process") })); ul.append(li); }
    return d;
  }
  /** Which lines of the process stand in a finished file: h = {items, hints}. */
  function used(h) {
    if (!h || !(h.items || []).length) return null;
    const d = el("details", "ku"), ul = el("ul"); d.append(el("summary", "", L(`按流程写的 ${h.items.length} 处`, `${h.items.length} places written from the process`)), ul);
    for (const x of h.items) { const li = el("li", "", x.text.replace(/^(按流程：|By the process: )/, "") + (x.on.length ? L(`（第 ${x.on.join("、")} 页）`, ` (page ${x.on.join(", ")})`) : "") + " "); li.append(link({ open: x.open, loc: x.loc })); ul.append(li); }
    return d;
  }
  return { flow, hints, used };
})();
