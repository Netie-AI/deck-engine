/* One key in, everything else found (autoconnect.py). keyCard() is the box on the home page while no model is connected and the top
   of the Connections page: paste, watch the models being found, read who does what, choose another writer. Helpers come from work.js. */
"use strict";
const PLAZA = "https://models.ascend.huawei.com/dashboard";
const GROUP = () => ({ free: "free", def: "default", max: "max", key: L("没有标明", "not labelled"), "": L("没有标明", "not labelled") });
const DOES = () => ({ chat: L("写内容", "writes"), image: L("做图片", "makes pictures"), video: L("做视频", "makes video"), speech: L("配音", "reads aloud"), asr: L("听录音", "hears speech"), embedding: L("找资料", "finds papers") });
const steps3 = () => h("ol", { class: "ck-steps" },
  h("li", {}, L("打开", "Open the "), h("a", { href: PLAZA, target: "_blank", rel: "noopener" }, L("昇腾模型广场", "Ascend model plaza")), L("，用 W3 账号登录（要在公司内网或 VPN 里）。", " and sign in with W3 (office network or VPN).")),
  h("li", {}, L("点「创建 API 密钥」，分组选 default。", "Click 创建 API 密钥 (create API key), group default.")),
  h("li", {}, L("复制整串 key，回到这里粘贴，会自动开始。", "Copy the whole key and paste it here. It starts by itself.")));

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

/** The card. o.home: on the front page (no title of a settings page, gone once the person moves on). prov: the answer of /api/providers. */
function keyCard(prov, o = {}) {
  const one = (p) => p.providers.find((q) => q.kind === "ascend"), card = h("section", { class: "res ck", "aria-label": L("连接昇腾模型", "Connect the Ascend models") }), out = h("div", { "aria-live": "polite" }), found = h("div");
  let x = one(prov), other = !!prov.active && prov.active !== "ascend", busy = false, held = "";
  const box = h("input", { class: "field", type: "password", autocomplete: "off", spellcheck: "false", "aria-label": L("昇腾 key", "Ascend key") });
  const btn = h("button", { class: "btn accent", type: "submit" }), again = h("button", { class: "btn", type: "button", onclick: () => run({}) }, L("再找一次", "Look again"));
  const badge = h("span", { class: "badge", role: "status" }), lead = h("p", { class: "ck-lead" }), three = { free: null, def: null, max: null };
  for (const s of Object.keys(three)) three[s] = h("input", { class: "field", type: "password", autocomplete: "off", "aria-label": `${GROUP()[s]} key` });
  const paint = () => {
    const any = x.key_set, on = any && !!x.checked && !other;
    badge.className = "badge " + (on ? "good" : "warn"); badge.textContent = on ? L("已连上", "Connected") : any && other ? L("现在用的是别的模型", "Another model is in use") : any ? L("key 已存，还没找到模型", "Key saved, no models found yet") : L("还没连上", "Not connected");
    btn.textContent = L("连接", "Connect"); btn.className = "btn" + (on ? "" : " accent"); btn.disabled = busy; again.disabled = busy; again.hidden = !any; steps.open = !any;
    box.placeholder = on ? L("再加一个 key，或换一个新的", "Add another key, or a new one") : L("把 key 粘贴在这里", "Paste the key here");
    lead.textContent = on ? L("以后不用再管它。想换模型、加 key，都在这里。", "Nothing more to do. Change the model or add a key here.") : L("粘贴一个 key 就行，能用的模型会自动找好、试好。", "Paste one key. The models you can use are found and tried for you.");
    for (const n of [lead, box, btn, steps, more]) n.hidden = !!o.home && on;             // on the front page the next thing is to say what you need
    for (const s of Object.keys(three)) three[s].placeholder = x.slots && x.slots[s] ? L("已经存好，不改就留空", "Saved. Leave empty to keep it") : L("没有就留空", "Leave empty if you have none");
    found.replaceChildren(...[foundView(x, true, async (look, state) => { x = one(state); await after(); if (look) return run({}); paint(); })].filter(Boolean));
  };
  const after = async () => { await load(); window.dsShell.model(); };
  const words = (n) => { const g = GROUP()[n.slot || ""]; return n.code === "" ? L(`key 已存好（${g}）。`, `Key saved (${g}).`) : n.code === "same" ? L("这个 key 之前就存好了。", "This key was saved before.") : n.code === "new" ? L(`旧的 key 已经不能用，换成了新的（${g}）。`, `The old key no longer worked; the new one took its place (${g}).`) : L(n.zh, n.en); };
  async function run(body) {
    if (busy) return; busy = true; paint(); found.replaceChildren();
    const j = { id: "connect-" + Date.now(), engine: "setup", status: "running", created: Date.now() / 1000, stages: [] }, names = [L("读模型名单", "Read the list of models"), L("逐个试一试", "Try them one by one"), L("看谁能看图", "See which can read pictures")], at = { list: 0, ask: 1, see: 2 };
    let live = null, off = false;
    const show = (n) => { const k = n && n.on ? at[n.stage] : 0, m = (n && n.models) || [];
      j.stages = names.map((label, i) => ({ label, state: i < k ? "done" : i === k ? "running" : "pending", detail: i === 0 && n && n.found ? L(`找到 ${n.found} 个模型`, `${n.found} models found`) : i === 1 && k >= 1 ? L(`${m.length} / ${n.of}：`, `${m.length} of ${n.of}: `) + m.map((q) => q.id + (q.up ? " ✓" : " ×")).join(L("、", ", ")) : "" }));
      live = window.dsLive.card({ ...j }, { title: L("正在找你能用的模型", "Finding the models you can use"), sub: L("一般不到一分钟，不用守着", "Usually under a minute") }); if (!live.isConnected) out.replaceChildren(live); };
    show(null);
    const poll = async () => { while (!off) { await new Promise((ok) => setTimeout(ok, 400)); if (off) return; try { const n = await api("/api/providers/progress"); if (!off) show(n); } catch (e) { /* the answer itself tells */ } } };
    poll();
    let r; try { r = await api("/api/providers/ascend/connect", "POST", body); } catch (e) { r = { ok: false, why: { zh: e.message, en: e.message } }; }
    off = true; busy = false;
    if (r.state) { x = one(r.state); other = !!r.state.active && r.state.active !== "ascend"; }
    const kept = (r.new || []).filter((n) => ["", "same", "new"].includes(n.code)).length;
    if (r.ok || kept) { box.value = held = ""; Object.values(three).forEach((i) => { i.value = ""; }); }
    await after().catch(() => {}); paint();
    const told = (r.new || []).filter((n) => r.ok || n.code === "" || n.code === "new").map(words), bad = (r.keys || []).filter((k) => r.ok && k.why).map((k) => `${GROUP()[k.slot]} key：` + L(k.why.zh, k.why.en));
    const only = r.ok && r.keys.length && r.keys.every((k) => k.slot === "max" || k.group === "max") ? [L("你现在只有 max key，额度消耗大约是 default 的 10 倍。建议再建一个 default 的 key。", "You only have a max key, which spends about 10 times the quota of default. A default key as well is a good idea.")] : [];
    const gone = r.ok && (r.changed || []).length ? [L("之前用的模型已经没有了，换了一个。", "The model used before is gone; another took its place.")] : [];
    out.replaceChildren(h("div", { class: "note " + (r.ok ? "ok" : "bad"), role: r.ok ? "status" : "alert" }, h("div", {}, h("b", {}, r.ok ? L("连上了，可以开始做。", "Connected. You can start.") : L("还没有连上。", "Not connected yet.")), " ", r.ok ? "" : L(r.why.zh, r.why.en), [...told, ...bad, ...only, ...gone].map((t) => h("div", {}, t)))));
  }
  const start = () => { const v = (held || box.value).trim(); if (v) run({ paste: v }); else if (x.key_set) run({}); else box.focus(); };
  box.onpaste = (e) => { const t = (e.clipboardData || { getData: () => "" }).getData("text"); if (!t.trim()) return; e.preventDefault(); held = t; box.value = t.trim().replace(/\s+/g, " "); start(); };      // a password field would swallow the line breaks between keys
  box.oninput = () => { held = ""; };
  const steps = h("details", {}, h("summary", {}, L("没有 key？三步拿到", "No key yet? Three steps")), steps3());
  const more = h("details", {}, h("summary", {}, L("我有不止一个 key", "I have more than one key")), h("p", { class: "small muted" }, L("一起粘在上面的框里也行。想自己分清楚，就填在这里：先用 free，再用 default，前面的到上限了才用 max（额度消耗约是 default 的 10 倍）。", "You can paste them together in the box above. To label them yourself, use these: free is spent first, then default, and max only when the others are at their limit (about 10 times the quota of default).")),
    h("form", { class: "lines2", onsubmit: (e) => { e.preventDefault(); const keys = Object.fromEntries(Object.entries(three).map(([s, i]) => [s, i.value.trim()]).filter(([, v]) => v)); if (Object.keys(keys).length) run({ keys }); } }, Object.entries(three).map(([s, i]) => h("label", { class: "fl" }, h("span", {}, GROUP()[s]), i)), h("div", {}, h("button", { class: "btn", type: "submit" }, L("用这几个 key", "Use these keys")))));
  card.append(h("div", { class: "rh" }, h("b", {}, L("连接昇腾模型", "Connect the Ascend models")), badge),
    lead, h("form", { class: "ck-row", onsubmit: (e) => { e.preventDefault(); start(); } }, box, btn, again), out, found, steps, more,
    h("p", { class: "small muted" }, L("key 只存在这台电脑上，不会显示，也不会发给别人。公司内容只发给昇腾模型。", "Keys stay on this computer and are never shown. Company content goes to the Ascend models only."), o.home && !S.home.ai.ready ? [" ", L("没有 key 也能先做海报、短片、现成应用和看成品。", "Without a key, posters, films, ready-made apps and finished examples work already.")] : null));
  paint();
  return card;
}
