/* Up to three keys in, everything else found (autoconnect.py). keyCard() is the card on the home page while no model is connected and the
   top of the Connections page: three boxes (free, default, max), one button, then which key works, which models were found, who does what,
   and the choice of another writer. Helpers come from work.js. */
"use strict";
const PLAZA = "https://models.ascend.huawei.com/dashboard";
const GROUP = () => ({ free: "free", def: "default", max: "max", key: L("备用", "spare"), "": L("备用", "spare") });
const SPENT = () => ({ free: L("最先用这个", "Used first"), def: L("free 用完或太忙时用", "Used when free is full or busy"), max: L("最后才用，额度消耗约 10 倍", "Used last, about 10 times the quota"), key: L("没有写明是哪一组，前两个之后用", "No group known, used after the first two") });
const TROUBLE = () => ({ key: L("不对、过期了，或被停用", "wrong, expired or switched off"), empty: L("没有能写内容的模型", "has no model that writes"), text: L("这不像一个 key", "this is not a key"), busy: L("现在忙，或额度暂时用完", "busy, or at its limit for now"), silent: L("现在没有回答", "does not answer now"), full: L("没有存，这一格已有能用的", "not saved, this box holds a working one") });
const keysIn = (t) => [...new Set((t || "").split(/[\s,;，；、]+/).map((w) => w.replace(/^["'`]+|["'`]+$/g, "")).filter((w) => /^[A-Za-z0-9._-]{6,400}$/.test(w) && /[-0-9]/.test(w)))];       // the same rule as autoconnect.read_keys
const DOES = () => ({ chat: L("写内容", "writes"), image: L("做图片", "makes pictures"), video: L("做视频", "makes video"), speech: L("配音", "reads aloud"), asr: L("听录音", "hears speech"), embedding: L("找资料", "finds papers") });
const steps3 = () => h("ol", { class: "ck-steps" },
  h("li", {}, L("打开", "Open the "), h("a", { href: PLAZA, target: "_blank", rel: "noopener" }, L("昇腾模型广场", "Ascend model plaza")), L("，用 W3 账号登录（要在公司内网或 VPN 里）。", " and sign in with W3 (office network or VPN).")),
  h("li", {}, L("点「创建 API 密钥」，建三个 key，分组分别选 free、default、max。", "Click 创建 API 密钥 (create API key) and make three keys, one per group: free, default, max.")),
  h("li", {}, L("每个 key 整串复制，粘进上面同名的框，再点「连接」。", "Copy each whole key into the box above with the same name, then press Connect.")));

/** The models of the last search, as the server saved them, or null when there was none. */
function foundView(x, open, change) {
  if (!x || !x.checked) return null;
  const all = x.found || x.models.map((m) => ({ id: m.id, type: m.type, up: null, keys: [] })), chats = all.filter((m) => m.type === "chat"), up = chats.filter((m) => m.up), r = x.routes || {};
  const costly = (m) => (m.dear ? L("（只有 max key 能用，额度消耗约 10 倍）", " (max key only, about 10 times the quota)") : ""), dear = (id) => { const m = all.find((q) => q.id === id); return m ? costly(m) : ""; };
  const sel = h("select", { class: "field", "aria-label": L("写内容用哪个模型", "The model that writes") }, h("option", { value: "" }, L("自动挑选", "Choose for me") + (x.picked === "hand" ? "" : L("：", ": ") + x.model)), chats.map((m) => h("option", { value: m.id }, m.id + (m.up === false ? L("（刚才没有回答）", " (did not answer just now)") : "") + costly(m))));
  sel.value = x.picked === "hand" ? x.model : "";
  const say = h("div", { class: "small", role: "status" });
  sel.onchange = async () => { sel.disabled = true; say.className = "small muted"; say.textContent = L("正在试这个模型", "Trying this model");
    try { const q = await api("/api/providers/ascend/pick", "POST", { model: sel.value }); if (!q.ok) throw new Error(L(q.why.zh, q.why.en)); await change(!sel.value, q.state); }
    catch (e) { say.className = "small ck-bad"; say.textContent = e.message; sel.value = x.picked === "hand" ? x.model : ""; } sel.disabled = false; };
  const line = (what, ...v) => h("div", { class: "ck-job" }, h("span", {}, what), h("div", {}, v)), hard = r.strong && r.strong !== x.model ? r.strong : x.model;
  const state = (m) => (m.type !== "chat" ? "" : m.up ? L("能用", "works") : m.up === false ? ({ busy: L("现在忙", "busy now"), slow: L("太慢", "too slow") }[m.why] || L("没有回答", "no answer")) : L("没有试", "not tried"));
  return h("div", { class: "ck-found" },
    h("p", {}, h("b", {}, L(`找到 ${all.length} 个模型`, `${all.length} models found`)), L(`，其中 ${up.length} 个写内容的已经试过，能用。`, `; ${up.length} that write were tried and work.`)),
    line(L("写内容", "Writes"), sel, dear(x.model) ? h("div", { class: "small muted" }, dear(x.model)) : null, say),
    line(L("改难改的地方", "Hard corrections"), hard, dear(hard)),
    line(L("看图片、扫描件", "Reads pictures"), x.vision ? [x.vision, dear(x.vision)] : L("没有能看图的模型，图片里的字由本机读", "None can. Words in pictures are read on this computer")),
    (x.fallback || []).length ? line(L("忙的时候顶上", "Steps in when busy"), x.fallback.join(L("、", ", "))) : null,
    h("details", { open: open && all.length <= 12 }, h("summary", {}, L(`全部 ${all.length} 个模型`, `All ${all.length} models`)), h("ul", { class: "ck-list" }, all.map((m) => h("li", {}, h("span", {}, m.id), h("small", {}, [(DOES()[m.type] || "") + (m.sees ? L("、看图", ", reads pictures") : ""), state(m)].filter(Boolean).join(" · ")))))));
}

/** The card. o.home: on the front page, where it goes once the person moves on. prov: the answer of /api/providers. */
function keyCard(prov, o = {}) {
  const one = (p) => p.providers.find((q) => q.kind === "ascend");
  if (o.home && o.compact && !o.open && one(prov) && one(prov).key_set && one(prov).checked) {
    const chip = h("button", { class: "key-chip", type: "button", "data-guide": "key-link" }, h("span", { class: "dot ok" }), L("模型已连上", "Model connected"), h("span", { class: "muted small" }, L("点开改 key", "Press to change keys")));
    chip.onclick = () => { const n = chip.parentNode; if (n) n.replaceChildren(keyCard(prov, { home: true, compact: true, open: true })); };
    return chip;
  }
  const card = h("section", { class: "res ck" + (o.compact ? " ck-home" : ""), "aria-label": L("连接昇腾模型", "Connect the Ascend models") }), out = h("div", { "aria-live": "polite" }), found = h("div");
  let x = one(prov), other = !!prov.active && prov.active !== "ascend", busy = false, spare = [], tried = x.tried || [], wrong = {};      // wrong: box -> what is the matter with the key that stands in it
  const btn = h("button", { class: "btn", type: "submit" }), badge = h("span", { class: "badge", role: "status" }), lead = h("p", { class: "ck-lead" });
  const BOX = ["free", "def", "max"], saved = (s) => !!(x.slots && x.slots[s]), cells = {};
  for (const s of [...BOX, "key"]) {
    const c = cells[s] = { say: h("div", { class: "ck-say", id: "ck-say-" + s }), del: h("button", { class: "ck-del", type: "button", onclick: act(() => remove(s)) }, L("去掉", "Remove")) };
    c.box = s === "key" ? null : h("input", { class: "field ck-mask", type: "text", autocomplete: "off", autocapitalize: "off", spellcheck: "false", id: "ck-" + s, "aria-label": `${GROUP()[s]} key`, "aria-describedby": "ck-say-" + s });       // not a password field: the browser would offer to keep it
    c.del.setAttribute("aria-label", L(`去掉 ${GROUP()[s]} key`, `Remove the ${GROUP()[s]} key`));
    c.el = h("div", { class: "ck-key" }, h("label", { for: "ck-" + s }, h("b", {}, GROUP()[s]), h("small", {}, SPENT()[s])), c.box, c.say);
    if (c.box) { c.box.onpaste = (e) => pasted(e, s); c.box.oninput = () => { delete wrong[s]; paint(); }; }
  }
  const typed = () => BOX.some((s) => cells[s].box.value.trim());
  function status(s) {
    const k = tried.find((q) => q.slot === s), w = wrong[s], c = cells[s];
    const [cls, t] = w ? ["ck-bad", "× " + (TROUBLE()[w] || L("这次没连上", "could not be tried"))] : !saved(s) ? ["muted", ""] : !k ? ["muted", L("已存好，还没试过", "Saved, not tried yet")]
      : k.why ? ["ck-bad", "× " + (TROUBLE()[k.why.code] || L("这次没连上", "could not be tried"))] : ["ck-good", L(`✓ 能用，${k.models} 个模型`, `✓ Works, ${k.models} models`)];
    c.say.replaceChildren(h("span", { class: cls }, t), saved(s) ? c.del : ""); c.del.disabled = busy;
    if (c.box) { c.box.placeholder = saved(s) ? L("已存好，粘贴新的就能换", "Saved. Paste a new one to replace it") : L("把 key 粘贴在这里", "Paste the key here"); c.box.disabled = busy; }
  }
  const paint = () => {
    const any = x.key_set, on = any && !!x.checked && !other;
    badge.className = "badge " + (on ? "good" : "warn"); badge.textContent = on ? L("已连上", "Connected") : any && other ? L("现在用的是别的模型", "Another model is in use") : any ? L("key 已存，还没找到模型", "Key saved, no models found yet") : L("还没连上", "Not connected");
    const go = !any || typed(); btn.textContent = go ? L("连接", "Connect") : L("再找一次", "Look again"); btn.className = "btn" + (on && !go ? "" : " accent"); btn.disabled = busy;
    lead.textContent = L("填一个 key 就能用，三个都填最好：一个忙了，自动换下一个。", "One key is enough. All three is best: when one is busy, the next steps in.");
    cells.key.el.hidden = !saved("key"); [...BOX, "key"].forEach(status);
  };
  const show = () => { paint(); found.replaceChildren(...[x.key_set ? foundView(x, true, async (look, state) => { x = one(state); await after(); if (look) return run({}); show(); }) : null].filter(Boolean)); };
  const after = async () => { await load(); window.dsShell.model(); };
  /** The next box without a key, after this one first. None left: the button. */
  const next = (s) => { const i = BOX.indexOf(s); return [...BOX.slice(i + 1), ...BOX.slice(0, i)].map((b) => (saved(b) || cells[b].box.value.trim() ? null : cells[b].box)).find(Boolean); };
  function pasted(e, s) {
    const t = ((e.clipboardData && e.clipboardData.getData("text")) || "").trim(); if (!t) return;
    e.preventDefault(); const ks = keysIn(t); delete wrong[s];
    cells[s].box.value = ks[0] || t.replace(/\s+/g, " ");
    for (const k of ks.slice(1)) { const b = next(s); if (b) b.value = k; else spare.push(k); }       // several at once: one per box, the rest go along
    paint(); (next(s) || btn).focus();
  }
  async function remove(s) {
    if (!confirm(L(`从这台电脑去掉 ${GROUP()[s]} key？`, `Remove the ${GROUP()[s]} key from this computer?`))) return;
    const p = await api("/api/providers/ascend/key", "PUT", { key: "", slot: s === "key" ? "" : s }); x = one(p); tried = tried.filter((k) => k.slot !== s); out.replaceChildren();
    await after(); show(); if (x.key_set) await run({});                            // who does what may have changed with it
  }
  const where = (n) => { const g = GROUP()[n.slot || ""], from = n.box && n.box !== n.slot ? GROUP()[n.box] : "", kind = n.group ? GROUP()[n.group] : "";
    if (n.code === "same") return from ? L(`${from} 那一格的 key 之前就存好了，在 ${g} 那一格。`, `The key in the ${from} box was saved already, in the ${g} box.`) : "";
    if (from && n.slot) return L(`${from} 那一格的 key 是 ${kind} 组的，已经帮你放到 ${g} 那一格。`, `The key in the ${from} box belongs to the group ${kind}; it now stands in the ${g} box.`);
    if (from) return L(`${from} 那一格的 key 也是 ${kind} 组的，已经存好当备用。`, `The key in the ${from} box is one more of the group ${kind}; it is kept as a spare.`);
    return n.code === "new" ? L(`${g} 那一格旧的 key 已经不能用，换成了新的。`, `The old ${g} key no longer worked; the new one took its place.`) : ""; };
  async function run(body) {
    if (busy) return; busy = true; wrong = {}; paint(); found.replaceChildren();
    const j = { id: "connect-" + Date.now(), engine: "setup", status: "running", created: Date.now() / 1000, stages: [] }, names = [L("读模型名单", "Read the list of models"), L("逐个试一试", "Try them one by one"), L("看谁能看图", "See which can read pictures")], at = { list: 0, ask: 1, see: 2 };
    let live = null, off = false;
    const step = (n) => { const k = n && n.on ? at[n.stage] : 0, m = (n && n.models) || [];
      j.stages = names.map((label, i) => ({ label, state: i < k ? "done" : i === k ? "running" : "pending", detail: i === 0 && n && n.found ? L(`找到 ${n.found} 个模型`, `${n.found} models found`) : i === 1 && k >= 1 ? L(`${m.length} / ${n.of}：`, `${m.length} of ${n.of}: `) + m.map((q) => q.id + (q.up ? " ✓" : " ×")).join(L("、", ", ")) : "" }));
      live = window.dsLive.card({ ...j }, { title: L("正在找你能用的模型", "Finding the models you can use"), sub: L("一般不到一分钟，不用守着", "Usually under a minute") }); if (!live.isConnected) out.replaceChildren(live); };
    step(null);
    const poll = async () => { while (!off) { await new Promise((ok) => setTimeout(ok, 400)); if (off) return; try { const n = await api("/api/providers/progress"); if (!off) step(n); } catch (e) { /* the answer itself tells */ } } };
    poll();
    let r; try { r = await api("/api/providers/ascend/connect", "POST", body); } catch (e) { r = { ok: false, why: { zh: e.message, en: e.message } }; }
    off = true; busy = false;
    if (r.state) { x = one(r.state); other = !!r.state.active && r.state.active !== "ascend"; }
    if ((r.keys || []).length) tried = r.keys;
    const now = r.new || [], bad = now.filter((n) => n.zh), lines = new Map();
    for (const n of bad) if (n.box) wrong[n.box] = n.code;
    if (r.new) { spare = []; for (const s of BOX) if (!wrong[s]) cells[s].box.value = ""; }          // what was not saved stays where it is, to be put right
    await after().catch(() => {}); show();
    for (const [n, w] of [...bad.map((q) => [q.box, q]), ...(r.keys || []).filter((k) => k.why).map((k) => [k.slot, k.why])]) lines.set(w.code, { w, of: [...((lines.get(w.code) || {}).of || []), ...(n ? [GROUP()[n]] : [])] });
    const told = [...lines.values()].map(({ w, of }) => (of.length ? [...new Set(of)].join(L("、", ", ")) + L("：", ": ") : "") + L(w.zh, w.en));
    if (!r.ok && !told.length) told.push(L(r.why.zh, r.why.en));
    const still = !r.ok && x.key_set && !!x.checked && bad.length === now.length && now.length, good = (r.keys || []).filter((k) => !k.why);
    if (r.ok && good.length && good.every((k) => k.slot === "max" || k.group === "max")) told.push(L("现在能用的只有 max，额度消耗约 10 倍。再加一个 free 或 default 的 key 会省很多。", "Only max works now, at about 10 times the quota. A free or default key as well saves a lot."));
    if (r.ok && (r.changed || []).length) told.push(L("之前用的模型已经没有了，换了一个。", "The model used before is gone; another took its place."));
    out.replaceChildren(h("div", { class: "note " + (r.ok ? "ok" : "bad"), role: r.ok ? "status" : "alert" }, h("div", {}, h("b", {}, r.ok ? L("连上了，可以开始做。", "Connected. You can start.") : still ? L("新的 key 没有存，原来的不变。", "The new key was not saved. What you had stays.") : L("还没有连上。", "Not connected yet.")), [...now.map(where), ...told].filter(Boolean).map((t) => h("div", {}, t)))));
    if (r.ok) steps.open = false;
    if (!r.ok) (BOX.map((s) => (wrong[s] ? cells[s].box : null)).find(Boolean) || btn).focus();
  }
  const start = () => { if (busy) return; const keys = Object.fromEntries(BOX.map((s) => [s, cells[s].box.value.trim()]).filter(([, v]) => v)); if (Object.keys(keys).length) run({ keys, paste: spare.join(" ") }); else if (x.key_set) run({}); else cells.free.box.focus(); };
  const steps = h("details", { open: !x.key_set && !o.home }, h("summary", {}, L("没有 key？三步拿到", "No key yet? Three steps")), steps3());
  card.append(h("div", { class: "rh" }, h("b", {}, L("连接昇腾模型", "Connect the Ascend models")), badge), lead,
    h("form", { "data-guide": "key", onsubmit: (e) => { e.preventDefault(); start(); } }, h("div", { class: "ck-keys" }, BOX.map((s) => cells[s].el), cells.key.el), h("div", { class: "ck-go" }, btn)), out, found, steps,
    h("p", {}, h("a", { href: "#/usage", "data-guide": "usage" }, L("用量", "Usage")), " · ", h("a", { href: "#/usage", "data-guide": "compare" }, L("比一比我的 key", "Compare my keys"))),
    h("p", { class: "small muted" }, L("key 只存在这台电脑上，不会显示，也不会发给别人。公司内容只发给昇腾模型。", "Keys stay on this computer and are never shown. Company content goes to the Ascend models only."), o.home && !S.home.ai.ready ? [" ", L("没有 key 也能先做海报、短片、现成应用和看成品。", "Without a key, posters, films, ready-made apps and finished examples work already.")] : null));
  show();
  return card;
}
