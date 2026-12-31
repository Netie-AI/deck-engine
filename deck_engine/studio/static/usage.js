/* What the models used (#/usage), the comparison of the keys (#/usage/<id>), and the small line under every result. Loaded before work.js,
   whose h, L, api, act, modal and show it uses when it is called. Figures come from /api/usage; nothing is worked out here but the money. */
"use strict";
const tok = (n) => (S.lang === "en" ? (n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? (n / 1e3).toFixed(1) + "k" : String(n)) : n >= 1e4 ? (n / 1e4).toFixed(1) + " 万" : String(n));
const took = (s) => (s == null ? "" : s < 1 ? L("不到 1 秒", "under 1 s") : window.dsLive.span(s));
/** Tokens of a sum: "at least" when a model did not say, "not known" when none did. Never a guess, never 0 for unknown. */
const tokens = (u) => (u.unknown && u.unknown >= u.answers ? L("tokens 不知道", "tokens not known") : `${u.unknown ? L("至少 ", "at least ") : ""}${tok(u.in + u.out)} tokens`);
const units = (q) => (q == null ? L("不知道", "not known") : q >= 100 || q === 0 ? tok(Math.round(q)) : q.toFixed(1));
const money = (q, unit) => (q == null || !unit || !unit.units ? "" : ((q / unit.units) * unit.money).toFixed(2) + " " + (unit.name || ""));
const keyName = (k) => (k === "none" ? L("没有 key", "no key") : k === "key" ? "key" : k + " key");
/** The line under a finished result. */
function usageLine(r) {
  if (!r.job) return null;
  const u = r.spend;
  if (!u || (!u.answers && !u.tasks)) return h("p", { class: "small muted useline" }, L("没有用到模型", "No model was used"));
  return h("p", { class: "small muted useline" }, h("a", { href: "#/usage", title: L("看全部用量", "See all usage") }, [tokens(u), took(r.seconds), u.keys.map(keyName).join(L("、", ", ")), u.quota == null ? "" : L(`额度 ${units(u.quota)}`, `${units(u.quota)} quota units`)].filter(Boolean).join(L("，", ", "))));
}
const WHAT = { chat: ["对话", "Chat"], deck: ["胶片", "Slides"], doc: ["文档", "Document"], workbook: ["表格", "Workbook"], app: ["应用", "App"], media: ["海报和视频", "Poster and video"], film: ["短片", "Film"], cases: ["项目胶片", "Project deck"], compare: ["比较", "Comparison"] };
const whatOf = (w) => (w.id === "other" ? L("没有归到哪件事的提问", "Questions of no piece of work") : L(...(WHAT[w.kind] || ["其他", "Other"])));

async function usagePage(part) {
  if (/^[0-9a-f]{12}$/.test(part || "")) return comparePage(part);
  const period = ["week", "month"].includes(part) ? part : "today", here = location.hash;
  const [U, C] = await Promise.all([api("/api/usage?period=" + period), api("/api/usage/compare")]);
  if (location.hash !== here) return;
  const t = U.total, cost = money(t.quota, U.unit);
  const tile = (name, big, sub) => h("div", { class: "ustat" }, h("span", {}, name), h("b", {}, big), h("small", {}, sub || "\u00a0"));
  const line = (u) => [`${u.calls} ${L("次", u.calls === 1 ? "question" : "questions")}${u.failed ? L(`（${u.failed} 次没答成）`, ` (${u.failed} failed)`) : ""}`, u.answers ? tokens(u) : "", u.tasks ? L(`${u.tasks} 件图片或配音`, `${u.tasks} pictures or voice lines`) : "", took(u.secs)].filter(Boolean).join(" · ");
  const right = (u) => h("span", { class: "uq" }, u.quota == null ? (u.answers || u.tasks ? L("价格不知道", "price not known") : "") : [L("额度 ", ""), h("b", {}, units(u.quota)), L("", " units"), money(u.quota, U.unit) ? h("small", {}, money(u.quota, U.unit)) : null]);
  const rows = (xs, name, open) => h("div", { class: "rows2" }, xs.map((x) => h(open && x.open ? "a" : "div", open && x.open ? { href: x.open } : {}, h("div", { class: "g" }, name(x), h("small", {}, line(x), open ? " · " + x.keys.map(keyName).join(L("、", ", ")) : "")), right(x))));
  const most = Math.max(1, ...U.keys.map((k) => k.in + k.out), ...U.models.map((k) => k.in + k.out));
  const bar = (x, name) => h("div", { class: "ubar" }, h("div", {}, h("b", {}, name), h("small", { class: "muted" }, line(x))), h("i", { "aria-hidden": "true" }, h("i", { style: `width:${Math.max(1, (100 * (x.in + x.out)) / most).toFixed(1)}%` })), right(x));
  const day = (s) => new Date(s * 1000).toLocaleDateString(S.lang === "en" ? "en-GB" : "zh-CN", { year: "numeric", month: "short", day: "numeric" });
  const title = (w) => (w.kind === "compare" ? whatOf(w) + (w.title ? L("：", ": ") + w.title : "") : w.title || whatOf(w));
  show(h("div", { class: "wrap wide usage" },
    h("div", { class: "uhead" }, h("h1", { "data-guide": "usage" }, L("用量", "Usage")), h("span", { class: "sp" }), C.plaza ? [h("button", { class: "btn accent", "data-guide": "compare", onclick: () => compareBox(C, {}) }, L("比一比我的 key", "Compare my keys")), h("button", { class: "btn", onclick: () => compareBox(C, { all: true }) }, L("全部示例做一遍要多少", "What does everything cost"))] : null),
    h("p", { class: "lead" }, L("每件事问了模型几次、读写了多少（tokens 是模型计量读写多少的单位）、用了多久。只记在这台电脑上，只有数字，没有你的内容。", "For each piece of work: how often a model was asked, how much it read and wrote (counted in tokens) and how long it took. Kept on this computer only: figures, none of your content.")),
    h("div", { class: "tabs2", role: "tablist" }, [["today", L("今天", "Today")], ["week", L("这周", "This week")], ["month", L("这个月", "This month")]].map(([k, n]) => h("button", { role: "tab", "aria-selected": String(k === period), class: k === period ? "on" : null, onclick: () => go("#/usage" + (k === "today" ? "" : "/" + k)) }, n))),
    h("div", { class: "ustats" }, tile("tokens", t.unknown && t.unknown >= t.answers ? L("不知道", "not known") : tok(t.in + t.out), t.answers ? (t.unknown ? L(`有 ${t.unknown} 次模型没报，没算进来`, `${t.unknown} answers did not say, not counted`) : L(`读 ${tok(t.in)}，写 ${tok(t.out)}`, `read ${tok(t.in)}, wrote ${tok(t.out)}`)) : ""),
      tile(L("问模型", "Questions"), `${t.calls}`, t.failed ? L(`${t.failed} 次没答成`, `${t.failed} failed`) : t.calls ? L("都答了", "all answered") : ""), tile(L("模型答题用时", "Models answering"), t.calls ? took(t.secs) : "0", t.calls ? L("同时问的只算一次", "side by side counts once") : ""),
      tile(L("额度", "Quota units"), t.calls ? units(t.quota) : "0", t.calls && t.quota == null ? L(`${t.priced} / ${t.answers} 次知道价格`, `price known for ${t.priced} of ${t.answers}`) : cost)),
    h("div", { class: "sect2" }, h("h2", {}, L("按事情", "By piece of work"))), U.work.length ? rows(U.work, title, true) : h("p", { class: "muted" }, L("这段时间没有问过模型。", "No model was asked in this time.")), U.more ? h("p", { class: "small muted" }, L(`还有 ${U.more} 件更早的`, `${U.more} earlier ones not shown`)) : null,
    U.keys.length ? h("div", { class: "utwo" }, h("div", {}, h("div", { class: "sect2" }, h("h2", {}, L("按 key", "By key"))), U.keys.map((x) => bar(x, keyName(x.id)))), h("div", {}, h("div", { class: "sect2" }, h("h2", {}, L("按模型", "By model"))), U.models.map((x) => bar(x, x.id)))) : null,
    C.past.length ? [h("div", { class: "sect2" }, h("h2", {}, L("做过的比较", "Comparisons made"))), h("div", { class: "rows2" }, C.past.slice(0, 20).map((c) => h("a", { href: "#/usage/" + c.id }, h("div", { class: "g" }, c.kind === "all" ? L("全部示例做一遍", "Every example once") : L(c.demos[0].title, c.demos[0].title_en), h("small", {}, `${c.keys.join(L("、", ", "))}${c.times > 1 ? L(`，各 ${c.times} 次`, `, ${c.times} times each`) : ""}`)), h("span", { class: "badge " + (c.state === "done" ? "good" : "warn") }, STATE(c.state)), h("span", { class: "small muted" }, day(c.at)))))] : null,
    h("div", { class: "sect2" }, h("h2", {}, L("价格", "Prices"))),
    h("p", { class: "small muted" }, U.prices ? L(`价目表是 ${day(U.prices.seen)} 从模型广场取的，有 ${U.prices.models} 个模型。额度 =（读的 + 写的 × 输出倍率）× 模型倍率 × key 的倍率。`, `Price list of the model plaza from ${day(U.prices.seen)}, ${U.prices.models} models. Quota units = (read + written x output ratio) x model ratio x key ratio.`) : L("还没有取到模型广场的价目表，所以只有 tokens 和用时，没有额度。", "No price list from the model plaza yet: there are tokens and time, but no quota units."), " ", L("以模型广场的账单为准；没答成的提问不报用量，广场可能照样计费。", "The plaza's own bill decides. A question that failed reports no usage; the plaza may still count it.")),
    h("div", { class: "row", style: "display:flex;gap:8px;flex-wrap:wrap" }, U.plaza ? h("button", { class: "btn sm", onclick: act(async () => { const r = await api("/api/usage/prices", "POST"); toast(r.ok ? L("取到了", "Got it") : { "not reached": L("连不上模型广场，请连上公司网络再试", "The plaza was not reached: connect to the office network and try again"), "not a price list": L("广场给的不是认识的价目表", "The plaza did not give a price list this program can read") }[r.why] || L("没有取到", "Not fetched"), !r.ok); await usagePage(part); }) }, L("重新取价目表", "Fetch the price list")) : null,
      h("button", { class: "btn sm", onclick: () => unitBox(U.unit, part) }, U.unit.units ? L(`${tok(U.unit.units)} 额度 = ${U.unit.money} ${U.unit.name}`, `${tok(U.unit.units)} units = ${U.unit.money} ${U.unit.name}`) : L("填一下额度值多少钱", "Say what a unit costs")))));
  if (U.plaza && !U.prices && t.calls && !S.askedPrices) { S.askedPrices = true; S.poll = setTimeout(() => location.hash === here && usagePage(part), 3000); }      // the first list is on its way
}
function unitBox(u, part) {
  const n = h("input", { class: "field", type: "number", min: 0, step: "any", value: u.units ?? "", placeholder: "500000" }), m = h("input", { class: "field", type: "number", min: 0, step: "any", value: u.money ?? "" }), c = h("input", { class: "field", maxlength: 12, value: u.name || "", placeholder: L("元", "CNY") });
  const save = (b) => act(async () => { await api("/api/usage/unit", "PUT", b()); box.remove(); await usagePage(part); });
  const box = modal(L("额度值多少钱", "What a unit costs"), h("p", { class: "small muted" }, L("模型广场只给额度，不给钱。你知道怎么换算就填在这里；不填就只显示额度。", "The plaza counts in units, not in money. If you know the rate, type it here; without it only units are shown.")),
    h("div", { class: "lines2" }, h("label", { class: "fl" }, L("多少额度", "So many units"), n), h("label", { class: "fl" }, L("值多少钱", "cost so much"), m), h("label", { class: "fl" }, L("什么钱", "Currency"), c)),
    h("div", { style: "display:flex;gap:8px" }, h("button", { class: "btn primary", onclick: (e) => { if (!(+n.value > 0) || m.value === "") return toast(L("两个数都要填", "Both figures are needed"), true); save(() => ({ units: +n.value, money: +m.value, name: c.value }))(e); } }, L("记下", "Save")), u.units ? h("button", { class: "btn", onclick: save(() => ({ units: null, money: null })) }, L("不要了", "Remove")) : null));
  n.focus();
}

/* ---------------------------------------------------------------- the comparison */
const STATE = (s) => ({ done: L("做完了", "done"), running: L("正在做", "running"), stopped: L("停下了", "stopped"), broken: L("中途断了", "broken off"), failed: L("没做成", "failed"), waiting: L("等着", "waiting") }[s] || s);
/** What to compare, what it will probably use, and the one question before it starts. */
function compareBox(C, o) {
  if (!C.keys.length) { toast(L("还没有 free、default 或 max key。先在「连接」里填好", "No free, default or max key yet: add them under Connections first"), true); return go("#/connect"); }
  const all = !!o.all, demo = h("select", { class: "field", onchange: () => guess() }, C.demos.map((d) => h("option", { value: d.id }, L(d.title, d.title_en)))), said = h("div", { class: "note", role: "status" }), name = "k" + Date.now();
  demo.value = o.demo || C.first;
  const boxes = C.order.map((k) => { const has = C.keys.includes(k); return h("input", { type: all ? "radio" : "checkbox", name, value: k, disabled: !has, checked: has && (all ? k === C.keys[0] : !o.keys || o.keys.includes(k)), onchange: () => guess() }); });
  const times = h("select", { class: "field", onchange: () => guess() }, [[1, L("各 1 次（只是提示）", "once each (a hint)")], [3, L("各 3 次（更可靠）", "three times each (tells more)")]].map(([v, t]) => h("option", { value: v }, t)));
  times.value = o.times || 1;
  const picked = () => boxes.filter((b) => b.checked).map((b) => b.value), ask = () => ({ demo: demo.value, keys: picked(), times: +times.value, all, lang: S.lang === "en" ? "en" : "zh" });
  const start = h("button", { class: "btn primary", onclick: act(async () => { const r = await api("/api/usage/compare", "POST", ask()); box.remove(); go("#/usage/" + r.id); }) }, L("开始，用我的 key", "Start, use my keys"));
  let turn = 0;
  async function guess() {
    const me = ++turn, ks = picked(); start.disabled = !ks.length;
    if (!ks.length) return said.replaceChildren(L("先选一把 key", "Pick a key first"));
    const e = await api("/api/usage/compare/estimate", "POST", ask()).catch(() => null); if (me !== turn || !e) return;
    said.replaceChildren(h("div", {}, h("b", {}, L("大概要用", "Will use about")), h("ul", {}, ks.map((k) => { const t = e.keys[k]; return h("li", {}, keyName(k) + L("：", ": "), t ? [`${tok(t.tokens)} tokens`, took(t.secs), t.quota == null ? L("价格不知道", "price not known") : L(`额度 ${units(t.quota)}`, `${units(t.quota)} quota units`)].join(L("，", ", ")) : L("第一次做，还估不出", "first time, no estimate")); })),
      e.missing.length && ks.some((k) => e.keys[k]) ? h("div", {}, L(`有 ${e.missing.length} 个示例没做过，没算进来。`, `${e.missing.length} examples were never made here and are not counted.`)) : null,
      ks.includes("max") ? h("div", {}, e.ratio ? L(`同一个模型，max 用的额度是 default 的 ${e.ratio} 倍（价目表）。`, `For the same model max uses ${e.ratio} times the quota of default (price list).`) : L("max 用的额度大约是 default 的十倍。", "max uses about ten times the quota of default.")) : null));
  }
  const keyrow = h("div", { class: "choice2", role: "group", "aria-label": "key" }, C.order.map((k, i) => h("label", { class: "ukey" }, boxes[i], keyName(k), C.keys.includes(k) ? null : h("small", { class: "muted" }, L("（没有填）", " (not added)")))));
  const box = modal(all ? L("全部示例做一遍", "Every example once") : L("比一比我的 key", "Compare my keys"),
    h("p", { class: "small muted", style: "margin:0" }, all ? L(`${C.demos.length} 个示例用同一把 key 一个接一个做一遍，最后给出总数。可以随时停下。`, `All ${C.demos.length} examples, one after the other with one key, and the sum at the end. You can stop at any time.`) : L("同一个示例，每把 key 各做一遍，一个接一个。每次只用那一把 key：它不行就是没做成，不会换另一把。资料都是编的。", "The same example with each key, one after the other. Every run uses its own key only: when it fails, the run failed, no other key steps in. The papers are invented.")),
    h("div", { class: "lines2" }, all ? null : h("label", { class: "fl" }, L("示例", "Example"), demo), h("div", { class: "fl" }, "key", keyrow), all ? null : h("label", { class: "fl" }, L("做几次", "How often"), times)), said,
    h("div", { style: "display:flex;gap:8px;flex-wrap:wrap" }, start, h("button", { class: "btn", onclick: () => box.remove() }, L("先不做", "Not now"))));
  guess();
}
async function comparePage(cid) {
  const here = location.hash, c = await api("/api/usage/compare/" + cid); if (location.hash !== here) return;
  const all = c.kind === "all", on = c.state === "running", name = (id) => { const d = c.demos.find((x) => x.id === id) || {}; return L(d.title, d.title_en); }, done = c.runs.filter((r) => !["waiting", "running"].includes(r.state)).length, cur = c.runs.find((r) => r.state === "running");
  const url = (r, f) => `/api/usage/compare/${cid}/${r.demo}.${r.slot}.${r.n}/${f}`, none = () => L("不知道", "not known");
  const used = (r) => (!r.usage || !r.usage.answers ? "" : r.usage.unknown ? none() : tok(r.usage.in + r.usage.out)), q = (r) => (!r.usage || !r.usage.answers ? "" : units(r.usage.quota) + (money(r.usage.quota, c.unit) ? ` (${money(r.usage.quota, c.unit)})` : ""));
  const cell = (r, f) => (["waiting", "running"].includes(r.state) ? "" : f(r)), result = (r) => (r.state === "done" ? (r.ok ? L("做成，检查通过", "made, checks passed") : L("做成，有地方要看", "made, something to look at")) : STATE(r.state));
  const measures = [[L("用时", "Time"), (r) => took(r.secs)], [L("问模型", "Questions"), (r) => (r.usage ? `${r.usage.calls}${r.usage.failed ? L(`（${r.usage.failed} 次没答成）`, ` (${r.usage.failed} failed)`) : ""}` : "")], ["tokens", used], [L("额度", "Quota units"), q], [L("检查出的毛病", "Faults found"), (r) => r.faults ?? ""], [L("分数", "Score"), (r) => r.score ?? (r.state === "done" ? L("这类文件没有", "none for this kind") : "")], [L("页数", "Pages"), (r) => r.pages ?? ""], [L("用的模型", "Models"), (r) => Object.keys(r.by_model || {}).join(", ")]];
  const why = (r) => (r.error ? h("small", { class: "ubad", title: r.error }, tell(L(r.said.zh, r.said.en))) : null);
  const side = () => h("div", { class: "uscroll" }, h("table", { class: "utable" }, h("thead", {}, h("tr", {}, h("td", {}), c.runs.map((r) => h("th", { scope: "col" }, keyName(r.slot), c.times > 1 ? h("small", {}, L(` 第 ${r.n} 次`, ` run ${r.n}`)) : null)))),
    h("tbody", {}, h("tr", {}, h("th", { scope: "row" }, L("结果", "Result")), c.runs.map((r) => h("td", {}, result(r), why(r)))), measures.map(([t, f]) => h("tr", {}, h("th", { scope: "row" }, t), c.runs.map((r) => h("td", {}, cell(r, f))))))));
  const down = () => { const s = c.sums[c.keys[0]]; return h("div", { class: "uscroll" }, h("table", { class: "utable" }, h("thead", {}, h("tr", {}, [L("示例", "Example"), L("结果", "Result"), L("用时", "Time"), L("问模型", "Questions"), "tokens", L("额度", "Quota units")].map((t) => h("th", { scope: "col" }, t)))),
    h("tbody", {}, c.runs.map((r) => h("tr", {}, h("th", { scope: "row" }, name(r.demo)), h("td", {}, result(r), why(r)), [0, 1, 2, 3].map((i) => h("td", {}, cell(r, measures[i][1]))))), h("tr", { class: "usum" }, h("th", { scope: "row" }, L("一共", "Total")), h("td", {}, `${s.done} / ${s.runs}`), h("td", {}, took(s.all_secs)), h("td", {}, c.runs.reduce((a, r) => a + (r.usage ? r.usage.calls : 0), 0)), h("td", {}, (s.unknown ? L("至少 ", "at least ") : "") + tok(s.all_tokens)), h("td", {}, s.all_quota == null ? none() : units(s.all_quota) + (money(s.all_quota, c.unit) ? ` (${money(s.all_quota, c.unit)})` : "")))))); };
  const pics = c.runs.filter((r) => (r.pics || []).length);
  const live = on && c.job ? liveCard(c.job) : null, again = (o) => act(async () => compareBox(await api("/api/usage/compare"), o));
  show(h("div", { class: "wrap wide usage" }, h("a", { class: "crumb", href: "#/usage" }, L("回到用量", "Back to usage")),
    h("div", { class: "uhead" }, h("h1", {}, all ? L("全部示例做一遍", "Every example once") : name(c.demos[0].id)), h("span", { class: "badge " + (c.state === "done" && c.runs.every((r) => r.state === "done") ? "good" : on ? "" : "warn") }, STATE(c.state)), h("span", { class: "sp" }),
      on ? h("button", { class: "btn", onclick: act(async (e) => { const b = e.currentTarget; await api(`/api/usage/compare/${cid}/stop`, "POST"); b.textContent = L("等这次回答完就停", "Stops after this answer"); }) }, L("停下", "Stop")) : [h("a", { class: "btn", href: `/api/usage/compare/${cid}/report.html`, target: "_blank" }, L("打开成一页报告", "Open as one page")), all ? null : c.times < 3 ? h("button", { class: "btn accent", onclick: again({ demo: c.demos[0].id, keys: c.keys, times: 3 }) }, L("各做 3 次", "Three times each")) : h("button", { class: "btn", onclick: again({ demo: c.demos[0].id, keys: c.keys, times: 3 }) }, L("再做一次", "Again"))]),
    on ? h("p", { class: "muted" }, L(`第 ${Math.min(done + 1, c.runs.length)} / ${c.runs.length} 份`, `File ${Math.min(done + 1, c.runs.length)} of ${c.runs.length}`), cur ? `${L("：", ": ")}${name(cur.demo)}, ${keyName(cur.slot)}` : "", L("。可以离开这一页，它会接着做。", ". You can leave this page, it goes on.")) : null, live,
    !on && c.verdict.zh ? h("div", { class: "note" + (c.verdict.enough ? "" : " warn"), style: "margin:14px 0" }, L(c.verdict.zh, c.verdict.en)) : null,
    all ? down() : side(), all ? h("p", { class: "small muted" }, keyName(c.keys[0])) : null,
    pics.length ? h("div", { class: "ucols" }, pics.map((r) => h("section", {}, h("h3", {}, all ? name(r.demo) : keyName(r.slot), c.times > 1 ? L(` 第 ${r.n} 次`, ` run ${r.n}`) : "", " ", r.file ? h("a", { class: "small", href: url(r, r.file) }, L("下载", "Download")) : null), h("div", { class: "upics" }, r.pics.slice(0, 12).map((p, i) => h("a", { href: url(r, p), target: "_blank" }, h("img", { src: url(r, p), loading: "lazy", alt: `${name(r.demo)}, ${keyName(r.slot)}, ${L(`第 ${i + 1} 页`, `page ${i + 1}`)}` }))))))) : null,
    h("p", { class: "small muted" }, L("每次都从空白开始：同样的资料、同样的话、同样的回答、同一个版式编号。模型每次写得都不一样，所以一次的差别说明不了多少。", "Every run starts empty: the same papers, words, answers and design number. A model never writes the same twice, so one difference says little."))));
  if (!on) return;
  const tick = async () => { if (location.hash !== here) return; try { const x = await api("/api/usage/compare/" + cid); if (x.state === "running" && x.runs.filter((r) => !["waiting", "running"].includes(r.state)).length === done && x.runs.findIndex((r) => r.state === "running") === c.runs.indexOf(cur) && !!x.job === !!live) { if (x.job) liveCard(x.job); S.poll = setTimeout(tick, 1200); return; } } catch (e) { return fail(e); } await comparePage(cid); };
  S.poll = setTimeout(tick, 1000);
}
