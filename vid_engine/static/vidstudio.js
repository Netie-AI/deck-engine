/* The Film part of Media: a new film from the person's own lines, then a storyboard, a timeline and a moving preview.
   #/ a new film   #/p/<id> a film. The navigation, activity panel, language and theme come from /static/shell.js. */
(function () {
  "use strict";

  const { L } = window.dsShell;
  const $ = (id) => document.getElementById(id);
  const LANE_LEFT = 96;
  const esc = (s) => String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const S = {
    info: null, catalog: null, projects: [], project: null, version: null, spec: null, plan: null, report: null, storyboard: null,
    centerMode: "stage", playerSrc: "live", inspTab: "clip", sel: { kind: "scene", index: 0 },
    time: 0.2, playing: false, rafId: null, lastTick: 0, pxPerSec: 32, undoStack: [], previewTimer: null, uploadShotIndex: 0,
    dirty: false, busy: false, form: { aspect: "", look: "light", voice: "silent", music: "calm-ambient" }, checkTimer: null,
  };

  function h(tag, a, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(a || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") e.className = v; else if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v === true ? "" : v);
    }
    for (const c of kids.flat(9)) if (c !== null && c !== undefined && c !== false) e.append(c.nodeType ? c : String(c));
    return e;
  }

  async function api(path, opts = {}) {
    const init = { ...opts };
    if (init.body !== undefined && !init.raw) { init.headers = { "Content-Type": "application/json" }; init.body = JSON.stringify(init.body); }
    let res;
    try { res = await fetch(path, init); } catch (e) { throw new Error(L("The studio is not answering. Is its window still open?", "本机程序没有回应，看看它的窗口是不是关了")); }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error((data.errors || []).join("; ") || (data.detail && data.detail.error) || data.error || res.statusText);
    return data;
  }
  function toast(msg, bad) {
    document.querySelectorAll(".toast:not(.sh)").forEach((x) => x.remove());
    const t = h("div", { class: "toast" + (bad ? " bad" : ""), role: bad ? "alert" : "status" }, say(msg));
    document.body.append(t); setTimeout(() => t.remove(), bad ? 9000 : 5000);
  }
  const guard = (fn) => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message, true); } };
  /* the server speaks English; the lines a person meets most are put in Chinese here */
  const ZH = [[/^Cut the words into shots$/, "把内容拆成镜头"], [/^Draw the film, sound, captions, checks$/, "出画面、声音、字幕，再检查"], [/^Render MP4 and run QC gate$/, "导出 MP4 并检查"], [/^write the film first.*/, "先写内容：一行一个镜头，第一行是标题"], [/^this line is too long for one screen, break it in two: /, "这一行一屏放不下，拆成两行："],
    [/^the words on screen are too long for one shot, shorten them: /, "画面上的字太长，缩短一点："], [/^this would run (\d+) seconds.*/, "会有 $1 秒长，一条片子最多 110 秒：删掉几行"],
    [/^(\d+) shots are too many.*/, "$1 个镜头太多了，拆成两条片子"], [/^ffmpeg is not on this computer.*/, "这台电脑没有 ffmpeg，不能导出 MP4。联网后会自动取来，也可以把 MEDIA_FFMPEG 设成它的路径"], [/^The film tool \(ffmpeg, 31 MB\).*/, "正在取短片工具（31 MB），一分钟后再试"], [/^getting the film tool, (\d+) of (\d+) MB$/, "取短片工具，$1 / $2 MB"], [/^frame (\d+) of (\d+)$/, "第 $1 / $2 帧"],
    [/^the clip is over 80 MB.*/, "片段超过 80 MB，先剪短"], [/^this file is not a video.*/, "这个文件不是视频，只是名字像"], [/^Nothing was changed\..*/, "没有改动。可以这样说：第 4 镜慢一点 / 音乐换温暖的 / 第 2 镜旁白改成：……"],
    [/^Slowed shot #(\d+).*? to ([\d.]+)s.*/, "第 $1 镜放慢到 $2 秒"], [/^Tightened shot #(\d+).*? to ([\d.]+)s.*/, "第 $1 镜缩短到 $2 秒"], [/^Set shot #(\d+).*? to ([\d.]+)s.*/, "第 $1 镜改成 $2 秒"],
    [/^Swapped shot #(\d+) and shot #(\d+).*/, "第 $1 镜和第 $2 镜对调了"], [/^Updated shot #(\d+) VO line.*/, "第 $1 镜的旁白改好了"], [/^Swapped music.*/, "音乐换好了"], [/^Switched aspect ratio to (.*)\.$/, "尺寸改成 $1"],
    [/^(\d+) shots$/, "$1 个镜头"], [/^sound, frames and checks.*/, "配乐、出帧、检查；20 秒的片子要几分钟"], [/^cutting your brief into shots$/, "正在把内容拆成镜头"],
    [/^the film has captions and no voice: .*/, "片子有字幕，没有配音"], [/^no model is connected.*/, "没有连接模型，用的是你自己写的分行"]];
  function say(m) { m = String(m || ""); if (window.dsShell.lang() !== "zh") return m; for (const [rx, z] of ZH) if (rx.test(m)) return m.replace(rx, z); return m; }

  function cleanText(s) {
    return String(s || "").replace(/[\u2013\u2014]+/g, ", ").replace(/\s+/g, " ").trim();
  }

  function ensureApproved(spec, str) {
    const t = cleanText(str);
    if (!t) return "";
    spec.onscreen_copy = spec.onscreen_copy || [];
    if (!spec.onscreen_copy.includes(t)) spec.onscreen_copy.push(t);
    return t;
  }

  function totalDuration() {
    if (!S.spec || !Array.isArray(S.spec.scenes)) return 40;
    return Math.max(1, S.spec.scenes.reduce((acc, s) => acc + (parseFloat(s.dur) || 0), 0));
  }

  function fmtTime(sec) {
    const s = Math.max(0, Number(sec) || 0);
    const m = Math.floor(s / 60);
    const rem = s - m * 60;
    return String(m).padStart(2, "0") + ":" + rem.toFixed(2).padStart(5, "0");
  }

  function pushUndo() {
    if (!S.spec) return;
    S.undoStack.push(JSON.stringify(S.spec));
    if (S.undoStack.length > 30) S.undoStack.shift();
  }
  const own = () => !!(S.spec && S.spec.meta && S.spec.meta.own_words);
  const canMp4 = () => !S.info || S.info.can.find((c) => c.id === "mp4").on;
  function newId() { let n = S.spec.scenes.length + 1; const have = new Set(S.spec.scenes.map((x) => x.id)); while (have.has("N" + n)) n++; return "N" + n; }

  /* ---------------- the words of the page ---------------- */
  const MODES = [["#/", "Poster", "海报"], ["#/picture", "Picture", "图片"], ["#/clip", "Clip", "视频片段"], [null, "Film", "整条短片"], ["#/voice", "Voice", "配音"], ["#/library", "Library", "素材库"]];
  const LOOK = { light: ["Light", "浅色"], dark: ["Dark", "深色"], warm: ["Warm", "暖色"], bold: ["Bold", "醒目"] };
  const TUNE = { "calm-ambient": ["Calm", "安静"], "warm-piano": ["Warm piano", "温暖钢琴"], "clean-pulse": ["Light beat", "轻节奏"], "upbeat-pluck": ["Upbeat", "欢快"], none: ["No music", "不要音乐"] };
  function words() {
    document.title = L("Media Studio: Film", "图片视频：短片"); document.documentElement.lang = window.dsShell.lang() === "zh" ? "zh-CN" : "en";
    $("modes").replaceChildren(...MODES.map(([href, en, z]) => h("button", { type: "button", class: href ? "" : "on", onclick: () => { if (href) location.href = "/media/" + href; else location.hash = "#/"; } }, L(en, z))));
    const T = {
      newBtn: ["New film", "新建短片"], recentH: ["Recent", "最近"], sampleH: ["Example stories", "示例故事"], allFilms: ["New film", "新建短片"],
      nfTitle: ["A short film from your own words", "用你自己的话做一条短片"], briefL: ["One line is one shot. The first line is the title.", "一行一个镜头，第一行是标题。"],
      sizeL: ["Size", "尺寸"], lookL: ["Look", "风格"], voiceL: ["Voice", "配音"], musicL: ["Music", "音乐"], makeBtn: ["Make the film", "生成短片"], outlineH: ["What will be in it", "片子里会有什么"],
      paidL: ["The plaza has only a paid key here. Use it for this film's voice", "这里只有付费 key。这条片子的配音可以用它"], writeL: ["Let the model cut my text into shots (it may not add facts)", "让模型把内容拆成镜头（不许加新的事实）"],
      renderBtn: ["Make MP4", "导出 MP4"], downloadLink: ["Download MP4", "下载 MP4"], chatH: ["Change it in words", "用一句话改"], sendChatBtn: ["Change", "修改"], safeL: ["Safe area", "安全区"],
      addSceneBtn: ["+ Shot", "+ 镜头"], splitSceneBtn: ["Split", "切开"], addTitleBtn: ["+ Title", "+ 标题"], addSfxBtn: ["+ Sound", "+ 音效"], delItemBtn: ["Delete", "删除"], undoBtn: ["Undo", "撤销"], zoomL: ["Zoom", "缩放"],
    };
    for (const [id, t] of Object.entries(T)) $(id).textContent = L(...t);
    $("playBtn").textContent = S.playing ? L("Pause", "暂停") : L("Play", "播放");
    $("stepBackBtn").title = L("One frame back", "上一帧"); $("stepFwdBtn").title = L("One frame on", "下一帧");
    const seg = { centerTabs: { stage: ["Preview", "预览"], storybook: ["Storyboard", "分镜"] }, playerSource: { live: ["Live preview", "实时预览"], mp4: ["Finished MP4", "成片"] }, inspTabs: { clip: ["Shot", "镜头"], audio: ["Sound", "声音"], theme: ["Look", "风格"], qc: ["Checks", "检查"] } };
    for (const [id, m] of Object.entries(seg)) document.querySelectorAll(`#${id} button`).forEach((b) => { b.textContent = L(...m[b.dataset.mode || b.dataset.src || b.dataset.itab]); });
    $("brief").placeholder = L("Safety week starts Monday\nHelmets on before the gate | Please put your helmet on before you reach the gate.\nFire drill Tuesday 14:00\n\nAfter | you can write other words for the voice.",
      "安全周从周一开始\n戴好头盔再进门 | 请先戴好头盔，再走进大门。\n周二 14:00 消防演练\n\n竖线 | 后面可以写另外念的话。");
    $("chatInput").placeholder = L("make shot 2 slower", "第 2 镜慢一点");
    $("chatPane").setAttribute("aria-label", $("chatH").textContent);
    pickers(); can(); samples();
  }
  function segPick(id, rows, key) {
    $(id).replaceChildren(...rows.map(([v, label]) => h("button", { type: "button", class: S.form[key] === v ? "on" : "", "aria-pressed": String(S.form[key] === v), onclick: () => { S.form[key] = v; pickers(); checkBrief(); } }, label)));
  }
  function pickers() {
    if (!S.info) return;
    segPick("nfSize", [["", L("Auto", "自动")], ["16:9", "16:9"], ["9:16", "9:16"], ["4:5", "4:5"]], "aspect");
    segPick("nfLook", S.info.looks.map((x) => [x, L(...(LOOK[x] || [x, x]))]), "look");
    const fill = (id, key, rows) => { const s = $(id); s.replaceChildren(...rows.map(([v, t]) => h("option", { value: v }, t))); s.value = S.form[key]; s.onchange = () => { S.form[key] = s.value; pickers(); }; };
    fill("nfVoice", "voice", [["silent", L("No voice, captions only", "不配音，只有字幕")], ...S.info.voices.map((v) => [v.id, v.label])]);
    fill("nfMusic", "music", S.info.music.map((x) => [x, L(...(TUNE[x] || [x, x]))]));
    const v = S.info.voices.find((x) => x.id === S.form.voice);
    $("paidRow").classList.toggle("hide", !(v && v.paid)); $("writeRow").classList.toggle("hide", !S.info.model);
  }
  function can() {
    if (!S.info) return;
    const off = S.info.can.filter((c) => !c.on);
    $("can").replaceChildren(...(off.length ? [h("b", {}, L("On this computer", "这台电脑上")), h("ul", {}, off.map((c) => h("li", { class: c.id === "mp4" ? "big" : "" }, L(c.en, c.zh))))] : []));
  }
  function samples() {
    if (!S.catalog) return;
    $("sampleList").replaceChildren(h("p", { class: "small muted" }, L("Two invented stories with stock clips, to see what the timeline can do.", "两个虚构故事，用素材库片段，看看时间线能做什么。")),
      ...S.catalog.samples.map((x) => h("button", { class: "sample-btn", type: "button", onclick: guard(() => createSample(x.id)) }, x.title)));
  }

  /* ---------------- a new film ---------------- */
  function checkBrief() {
    clearTimeout(S.checkTimer);
    S.checkTimer = setTimeout(guard(async () => {
      const brief = $("brief").value, out = $("outline"), line = $("briefCheck");
      if (!brief.trim()) { line.textContent = ""; line.className = "nf-check"; out.replaceChildren(h("li", { class: "none" }, L("The shots appear here while you write.", "边写边出现镜头。"))); $("makeBtn").disabled = true; return; }
      const r = await api("/api/video/script/check", { method: "POST", body: { brief, aspect: S.form.aspect || null, look: S.form.look } });
      if (brief !== $("brief").value) return;
      line.className = "nf-check" + (r.ok ? "" : " bad");
      line.textContent = r.ok ? L(`${r.shots.length} shots, about ${r.seconds} s, ${r.aspect}`, `${r.shots.length} 个镜头，约 ${r.seconds} 秒，${r.aspect}`) : say(r.error);
      $("makeBtn").disabled = !r.ok || S.busy;
      if (r.ok) out.replaceChildren(...r.shots.map((x) => h("li", {}, h("b", {}, x.show), x.say && x.say !== x.show ? h("span", {}, L("Voice: ", "念："), x.say) : null)));
    }), 250);
  }
  const makeFilm = guard(async () => {
    if (S.busy) return;
    S.busy = true; $("makeBtn").disabled = true;
    try {
      const f = S.form, body = { brief: $("brief").value, aspect: f.aspect || null, look: f.look, music: f.music, voice: f.voice, paid: $("nfPaid").checked, write: $("nfWrite").checked };
      const p = S.project && !S.version ? S.project : await api("/api/video/projects", { method: "POST" });
      S.project = p;
      const job = await api(`/api/video/projects/${p.id}/script`, { method: "POST", body });
      await waitJob(job.job); $("brief").value = ""; location.hash = `#/p/${p.id}`;
    } finally { S.busy = false; $("makeBtn").disabled = !$("brief").value.trim(); refreshProjects(); }
  });
  async function createSample(id) {
    if (S.busy) return;
    S.busy = true;
    try {
      const p = await api(`/api/video/projects?sample=${encodeURIComponent(id)}`, { method: "POST" });
      const job = await api(`/api/video/projects/${p.id}/build`, { method: "POST", body: { director: true } });
      await waitJob(job.job); location.hash = `#/p/${p.id}`;
    } finally { S.busy = false; refreshProjects(); }
  }

  /* ---------------- films ---------------- */
  async function refreshProjects() {
    S.projects = ((await api("/api/video/projects")).projects || []).filter((p) => p.versions);
    $("recent").replaceChildren(...(S.projects.length ? S.projects.slice(0, 14).map((p) => h("a", { href: "#/p/" + p.id, class: S.project && S.project.id === p.id && S.version ? "on" : "" }, h("span", { class: "t" }, p.title || L("Untitled", "未命名"))))
      : [h("div", { class: "small muted", style: "padding:8px 16px" }, L("What you make appears here.", "做好的会出现在这里。"))]));
  }
  const route = guard(async () => {
    const m = location.hash.match(/^#\/p\/([a-z0-9]{6,32})$/);
    stop();
    $("newView").classList.toggle("hide", !!m); $("editView").classList.toggle("hide", !m); $("allFilms").classList.toggle("hide", !m);
    if (!m) { S.project = S.version = S.spec = null; checkBrief(); refreshProjects(); return; }
    try { await openProject(m[1]); } catch (e) { location.hash = "#/"; throw e; }
  });
  async function openProject(pid) {
    const p = await api(`/api/video/projects/${pid}`);
    S.project = p; S.storyboard = p.storyboard || null; S.undoStack = [];
    $("projTitle").textContent = p.title || L("Untitled", "未命名");
    renderChat();
    if (!(p.version_list || []).length) { location.hash = "#/"; return; }
    await loadVersion(p.version_list[0].id);
    refreshProjects();
  }
  function frame() {
    const pf = $("previewFrame"); pf.onload = () => setPlayhead(S.time);
    pf.src = `/api/video/versions/${S.version.id}/file/preview.html?t=${Date.now()}`;
  }
  async function loadVersion(vid) {
    const v = await api(`/api/video/versions/${vid}`);
    S.version = v; S.spec = v.spec; S.plan = v.plan || (v.spec && v.spec.director_plan) || null; S.report = v.report; S.dirty = !!v.edited;
    S.storyboard = (v.spec && v.spec.storyboard) || S.storyboard; S.sel = { kind: "scene", index: 0 }; S.time = 0.2;
    aspects(); frame();
    const url = `/api/video/versions/${vid}/file/film.mp4`;
    if (v.has_mp4) { $("mp4Player").src = `${url}?t=${Date.now()}`; $("downloadLink").href = url; } else $("mp4Player").removeAttribute("src");
    $("downloadLink").classList.toggle("hide", !v.has_mp4);
    player(v.has_mp4 && !v.edited ? "mp4" : "live"); all(); setPlayhead(0.2);
  }
  function aspects() { const a = (S.spec && S.spec.meta && S.spec.meta.aspect) || "16:9"; document.querySelectorAll("#aspectSwitch button").forEach((b) => b.classList.toggle("on", b.dataset.aspect === a)); }
  function all() { badge(); renderStorybook(); renderTimeline(); renderInspector(); }
  function changed(res) { if (res) { S.spec = res.spec; S.report = res.report; } S.dirty = true; aspects(); player("live"); frame(); all(); }
  function badge() {
    const b = $("qcBadge"), r = S.report || {}, n = (r.skipped || []).length;
    const made = S.version && S.version.has_mp4 && !S.dirty;
    b.className = "qc-badge " + (r.fails ? "fail" : made ? "pass" : "");
    b.textContent = r.fails ? L(`${r.fails} to fix`, `${r.fails} 处要改`) : S.dirty ? L("Changed, make the MP4 again", "有改动，重新导出 MP4") : !made ? L("Preview only", "只有预览") : n ? L(`Checked, ${n} not checked`, `已检查，${n} 项没查`) : L("Checked", "已检查");
    const rb = $("renderBtn"); rb.disabled = !!S.busy; rb.title = canMp4() ? "" : L("The first film also gets the film tool, 31 MB", "第一次会先取短片工具，31 MB");
    $("downloadLink").classList.toggle("primary", !!made); rb.classList.toggle("primary", !made);
  }
  function player(src) {
    if (S.playing) stop();
    if (src === "mp4" && !(S.version && S.version.has_mp4)) src = "live";
    S.playerSrc = src;
    document.querySelectorAll("#playerSource button").forEach((x) => { x.classList.toggle("on", x.dataset.src === src); if (x.dataset.src === "mp4") x.disabled = !(S.version && S.version.has_mp4); });
    $("previewFrame").classList.toggle("hide", src === "mp4"); $("mp4Player").classList.toggle("hide", src !== "mp4");
  }

  /* ---------------- change it in words ---------------- */
  function renderChat() {
    const box = $("chatScroll"), msgs = ((S.project && S.project.intake) || {}).messages || [];
    box.replaceChildren(h("div", { class: "cmsg assistant" }, L("Say one change at a time: make shot 2 slower / swap the music to warmer / swap shot 2 and shot 3 / change shot 3 voice line in the storyboard.", "一次说一个改动：第 2 镜慢一点 / 音乐换温暖的 / 第 2 镜和第 3 镜对调 / 第 3 镜旁白改成：……")),
      ...msgs.filter((m) => m.text).map((m) => h("div", { class: "cmsg " + (m.role === "user" ? "user" : "assistant") }, say(m.text.replace(/^Patched film.json: /, "")))));
    box.scrollTop = box.scrollHeight;
  }
  const sendChat = guard(async () => {
    const msg = $("chatInput").value.trim();
    if (!msg || !S.version) return;
    await flush();
    const res = await api(`/api/video/projects/${S.project.id}/chat`, { method: "POST", body: { message: msg } });
    $("chatInput").value = ""; S.project.intake = res.intake; renderChat();
    if (res.spec && !/^Nothing was changed/.test(res.edit_summary || "")) { pushUndo(); changed(res); }
  });

  addEventListener("ds-job", async (e) => { if (e.detail.engine === "setup" && S.info) { S.info = await api("/api/video/info"); badge(); } });
  async function waitJob(jid) {
    window.dsShell.refresh(); $("jobBar").classList.remove("hide");
    try {
      for (;;) {
        const j = await api(`/api/jobs/${jid}`), n = window.dsLive.card(j, { title: L("Making the film", "正在做短片"), tell: say });
        if ($("jobBar").firstChild !== n) $("jobBar").replaceChildren(n);
        if (j.status === "done") return j.result;
        if (j.status === "error") throw new Error(j.error || L("It did not work", "没有成功"));
        await new Promise((r) => setTimeout(r, 900));
      }
    } finally { $("jobBar").classList.add("hide"); window.dsShell.refresh(); }
  }
  const makeMp4 = guard(async () => {
    if (!S.version || !S.spec || S.busy) return;
    const names = new Set([S.spec.vo && S.spec.vo.voice, ...S.spec.scenes.map((x) => x.vo_voice)]);
    const paid = S.info.voices.some((v) => v.paid && names.has(v.id)) ? confirm(L("The voice needs a paid key. Use it for this film?", "配音要用付费 key，这条片子可以用吗？")) : false;
    S.busy = true; badge();
    try {
      const job = await api(`/api/video/versions/${S.version.id}/render`, { method: "POST", body: { spec: S.spec, aspect: S.spec.meta.aspect, paid } });
      const res = await waitJob(job.job); await openProject(S.project.id); if (res && res.version) await loadVersion(res.version);
    } finally { S.busy = false; badge(); }
  });
  async function push() {
    S.previewTimer = null;
    const res = await api(`/api/video/versions/${S.version.id}/preview`, { method: "POST", body: { spec: S.spec, save: true } });
    S.spec = res.spec; S.report = res.report; frame(); badge(); renderStorybook(); if (S.inspTab === "qc") renderInspector();
  }
  async function flush() { if (S.previewTimer) { clearTimeout(S.previewTimer); await push(); } }
  function scheduleLivePreview() {
    if (!S.version || !S.spec) return;
    S.dirty = true; player("live"); badge(); renderTimeline();
    clearTimeout(S.previewTimer); S.previewTimer = setTimeout(guard(push), 250);
  }

  /* ---------------- Transport & Seeking ---------------- */
  function seekStage(t) {
    const dur = totalDuration();
    S.time = Math.max(0, Math.min(dur - 0.01, Number(t) || 0));
    $("timecode").textContent = `${fmtTime(S.time)} / ${fmtTime(dur)}`;
    $("scrubRange").max = String(dur);
    $("scrubRange").value = String(S.time);
    $("tlPlayhead").style.left = `${LANE_LEFT + S.time * S.pxPerSec}px`;

    const frame = $("previewFrame");
    if (frame && frame.contentWindow) {
      frame.contentWindow.postMessage({ type: "vid-seek", time: S.time }, "*");
    }
    const vid = $("mp4Player");
    if (S.playerSrc === "mp4" && vid && Math.abs((vid.currentTime || 0) - S.time) > 0.15) {
      try { vid.currentTime = S.time; } catch (e) {}
    }
  }

  function setPlayhead(t) { seekStage(t); }

  function stop() { S.playing = false; if (S.rafId) cancelAnimationFrame(S.rafId); $("mp4Player").pause(); $("playBtn").textContent = L("Play", "播放"); }

  function togglePlay() {
    S.playing = !S.playing;
    $("playBtn").textContent = S.playing ? L("Pause", "暂停") : L("Play", "播放");
    const vid = $("mp4Player");
    if (S.playerSrc === "mp4" && vid) {
      if (S.playing) vid.play().catch(() => {}); else vid.pause();
    }
    if (S.playing) {
      S.lastTick = performance.now();
      const step = (now) => {
        if (!S.playing) return;
        const dt = (now - S.lastTick) / 1000;
        S.lastTick = now;
        const dur = totalDuration();
        let next = S.playerSrc === "mp4" && vid ? vid.currentTime : S.time + dt;
        if (next >= dur) { next = 0; stop(); }
        seekStage(next);
        if (S.playing) S.rafId = requestAnimationFrame(step);
      };
      S.rafId = requestAnimationFrame(step);
    } else if (S.rafId) {
      cancelAnimationFrame(S.rafId);
    }
  }

  /* ---------------- storyboard ---------------- */
  const shot = guard(async (payload, path = "shot") => {
    if (!S.version) return;
    await flush(); pushUndo();
    changed(await api(`/api/video/versions/${S.version.id}/${path}`, { method: "POST", body: payload }));
  });
  const runShotAction = (p) => shot(p);
  const stock = (i) => { const q = prompt(L("What should the clip show? A few plain English words. They are sent to Pexels when a Pexels key is set.", "片段里要有什么？写几个英文单词。有 Pexels key 时会发给 Pexels。")); if (q && q.trim()) shot({ action: "swap_footage", shot_index: i, query: q.trim().slice(0, 80) }); };
  const fromMedia = guard(async (i) => {
    const got = (await api("/api/video/media-clips")).clips, d = $("pickClip");
    d.replaceChildren(h("h3", {}, L("Clips you made in Media", "你在图片视频里做的片段")), got.length ? h("div", { class: "clips" }, got.map((c) => h("button", { type: "button", class: "btn", onclick: () => { d.close(); shot({ shot_index: i, item: c.id, v: c.v }, "use-clip"); } }, c.title)))
      : h("p", {}, L("None yet. Make one under Clip, then come back.", "还没有。先在“视频”里做一段，再回来选。")), h("form", { method: "dialog" }, h("button", { class: "btn sm" }, L("Close", "关闭"))));
    d.showModal();
  });
  function clipButtons(i) {
    const b = (t, fn) => h("button", { type: "button", onclick: fn }, t);
    return [b(L("Upload a clip", "上传片段"), () => { S.uploadShotIndex = i; $("clipUploadInput").click(); }), b(L("From Media", "从图片视频选"), () => fromMedia(i)), b(L("Stock clip", "素材库"), () => stock(i))];
  }
  function renderStorybook() {
    const wrap = $("storybookContent"), scenes = (S.spec && S.spec.scenes) || [];
    let t = 0;
    wrap.replaceChildren(h("div", { class: "sb-grid" }, scenes.map((sc, i) => {
      const dur = parseFloat(sc.dur) || 4, start = t; t += dur;
      const img = h("img", { class: "sb-thumb", alt: "", src: `/api/video/versions/${S.version.id}/thumb/${encodeURIComponent(sc.id)}.jpg?t=${S.version.id}`, onerror: (e) => e.target.replaceWith(h("div", { class: "sb-words" }, sc.headline || sc.vo_line || "")) });
      const pic = (S.dirty && own()) || !S.version.has_mp4 ? h("div", { class: "sb-words" }, sc.headline || sc.vo_line || "") : img;
      const line = (label, key, val) => { const f = h("textarea", { class: "field", rows: 2, "aria-label": label }); f.value = val || ""; f.onchange = () => shot({ action: "rewrite", shot_index: i, [key]: f.value }); return [h("div", { class: "sb-field-lbl" }, label), f]; };
      return h("article", { class: "sb-card" + (S.sel.kind === "scene" && S.sel.index === i ? " sel" : "") },
        h("button", { type: "button", class: "sb-thumb-wrap", "aria-label": L(`Shot ${i + 1}`, `镜头 ${i + 1}`), onclick: () => { S.sel = { kind: "scene", index: i }; setPlayhead(start + 0.2); all(); } }, pic, h("span", { class: "sb-badge-top" }, String(i + 1)), h("span", { class: "sb-badge-dur" }, `${dur.toFixed(1)} s`)),
        h("div", { class: "sb-body" }, own() || sc.headline ? line(L("On screen", "画面上的字"), "headline", sc.headline) : null, sc.captions_only ? line(L("Caption", "字幕"), "caption", sc.caption) : line(L("Read out", "念的话"), "vo_line", sc.vo_line)),
        h("div", { class: "sb-actions" }, h("button", { type: "button", disabled: i === 0, title: L("Earlier", "往前"), onclick: () => shot({ action: "reorder", shot_index: i, to_index: i - 1 }) }, "<"), h("button", { type: "button", disabled: i === scenes.length - 1, title: L("Later", "往后"), onclick: () => shot({ action: "reorder", shot_index: i, to_index: i + 1 }) }, ">"), clipButtons(i)));
    })));
  }

  /* ---------------- 6-Track Timeline: Video, Titles, Captions, VO, Music, SFX ---------------- */
  function renderTimeline() {
    const ruler = $("tlRuler");
    const lanes = $("tlLanes");
    ruler.innerHTML = "";
    lanes.innerHTML = "";
    if (!S.spec || !Array.isArray(S.spec.scenes)) return;

    const dur = totalDuration();
    const widthPx = Math.max(680, Math.ceil((dur + 2) * S.pxPerSec));
    $("tlCanvas").style.width = `${LANE_LEFT + widthPx}px`;
    ruler.style.width = `${widthPx}px`;

    const bpm = (S.report && S.report.detected_bpm) || (((S.spec.style || {}).theme || {}).bpm) || 104;
    const beatStep = 60 / Math.max(60, bpm);
    for (let bt = 0; bt <= dur; bt += beatStep) {
      const bdiv = document.createElement("div");
      bdiv.className = "tl-beat-tick";
      bdiv.style.left = `${bt * S.pxPerSec}px`;
      ruler.appendChild(bdiv);
    }
    const secStep = S.pxPerSec < 26 ? 5 : 2;
    for (let s = 0; s <= Math.ceil(dur) + 1; s += secStep) {
      const tick = document.createElement("div");
      tick.className = "tl-tick";
      tick.style.left = `${s * S.pxPerSec}px`;
      tick.textContent = `${s}s`;
      ruler.appendChild(tick);
    }

    function makeLane(label) {
      const row = document.createElement("div");
      row.className = "tl-lane";
      const lbl = document.createElement("div");
      lbl.className = "tl-lane-label";
      lbl.textContent = label;
      const trk = document.createElement("div");
      trk.className = "tl-lane-track";
      trk.style.width = `${widthPx}px`;
      row.append(lbl, trk);
      lanes.appendChild(row);
      return trk;
    }

    const trkVideo = makeLane(L("Shots", "镜头"));
    const trkTitles = makeLane(L("Titles", "标题"));
    const trkCaps = makeLane(L("Captions", "字幕"));
    const trkVo = makeLane(L("Voice", "配音"));
    const trkMusic = makeLane(L("Music", "音乐"));
    const trkSfx = makeLane(L("Sounds", "音效"));

    let cur = 0;
    S.spec.scenes.forEach((sc, idx) => {
      const d = parseFloat(sc.dur) || 4;
      const start = cur;
      cur += d;

      // 1. Video track
      const vClip = document.createElement("div");
      vClip.className = "tl-clip video" + (sc.captions_only ? " chat" : "") + (S.sel.kind === "scene" && S.sel.index === idx ? " sel" : "");
      vClip.style.left = `${start * S.pxPerSec}px`;
      vClip.style.width = `${Math.max(24, d * S.pxPerSec - 2)}px`;
      const trnBadge = idx > 0 && sc.transition && sc.transition !== "cut" ? `<span class="trn-chip">${esc(((t) => t ? L(t.label.en, t.label.zh) : sc.transition)(S.catalog.transitions.find((t) => t.id === sc.transition)))}</span>` : "";
      vClip.innerHTML = `${trnBadge}<span>${idx + 1} · ${esc(sc.headline || sc.action || sc.template)}</span>`;
      vClip.onclick = (ev) => {
        ev.stopPropagation();
        S.sel = { kind: "scene", index: idx };
        setPlayhead(start + 0.2);
        renderTimeline(); renderInspector();
      };
      const trim = document.createElement("div");
      trim.className = "tl-trim";
      trim.onpointerdown = (ev) => {
        ev.stopPropagation(); pushUndo();
        const sx = ev.clientX, origD = d;
        const mv = (me) => { sc.dur = Math.round(Math.max(1.2, Math.min(20, origD + (me.clientX - sx) / S.pxPerSec)) * 10) / 10; renderTimeline(); };
        const up = () => { window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); renderInspector(); scheduleLivePreview(); };
        window.addEventListener("pointermove", mv); window.addEventListener("pointerup", up);
      };
      vClip.appendChild(trim);
      trkVideo.appendChild(vClip);

      // 3. Captions & 4. VO tracks
      if (sc.captions_only) {
        const cClip = document.createElement("div");
        cClip.className = "tl-clip cap";
        cClip.style.left = `${(start + 0.1) * S.pxPerSec}px`;
        cClip.style.width = `${Math.max(18, (d - 0.2) * S.pxPerSec)}px`;
        cClip.textContent = sc.caption || "";
        trkCaps.appendChild(cClip);
      } else if (sc.vo_line) {
        const mute = (sc.vo_voice || (S.spec.vo || {}).voice) === "silent";
        const voClip = document.createElement("div");
        voClip.className = "tl-clip vo";
        voClip.style.left = `${(start + 0.18) * S.pxPerSec}px`;
        voClip.style.width = `${Math.max(18, (d - 0.32) * S.pxPerSec)}px`;
        voClip.textContent = sc.vo_line;
        voClip.onclick = () => { S.sel = { kind: "scene", index: idx }; renderTimeline(); renderInspector(); };
        if (!mute) trkVo.appendChild(voClip);

        if ((S.spec.captions || {}).style !== "none" && !sc.no_caption) {
          const cClip = document.createElement("div");
          cClip.className = "tl-clip cap";
          cClip.style.left = `${(start + 0.18) * S.pxPerSec}px`;
          cClip.style.width = `${Math.max(18, (d - 0.32) * S.pxPerSec)}px`;
          cClip.textContent = sc.vo_line;
          trkCaps.appendChild(cClip);
        }
      }
    });

    // 2. Titles track
    (S.spec.titles || []).forEach((tlObj, tidx) => {
      const at = parseFloat(tlObj.at) || 0;
      const d = parseFloat(tlObj.dur) || 2.2;
      const bar = document.createElement("div");
      bar.className = "tl-clip title" + (S.sel.kind === "title" && S.sel.index === tidx ? " sel" : "");
      bar.style.left = `${at * S.pxPerSec}px`;
      bar.style.width = `${Math.max(24, d * S.pxPerSec)}px`;
      bar.innerHTML = `<span>${esc(tlObj.text)}</span>`;
      bar.onclick = (ev) => { ev.stopPropagation(); S.sel = { kind: "title", index: tidx }; S.inspTab = "clip"; syncInspTabs(); renderTimeline(); renderInspector(); };
      trkTitles.appendChild(bar);
    });

    // 5. Multi-Cue Music track
    const cues = ((S.spec.music || {}).cues) || [];
    if (cues.length) {
      cues.forEach((c) => {
        const cs = parseFloat(c.start_s) || 0;
        const ce = parseFloat(c.end_s) || dur;
        const mBar = document.createElement("div");
        mBar.className = "tl-clip music" + (S.sel.kind === "audio" ? " sel" : "");
        mBar.style.left = `${cs * S.pxPerSec}px`;
        mBar.style.width = `${Math.max(24, (ce - cs) * S.pxPerSec - 2)}px`;
        mBar.innerHTML = `<span class="trn-chip">${esc(c.transition_in || "cue")}</span><span>${esc(c.track)}</span>`;
        mBar.onclick = () => { S.sel = { kind: "audio", index: 0 }; S.inspTab = "audio"; syncInspTabs(); renderTimeline(); renderInspector(); };
        trkMusic.appendChild(mBar);
      });
    } else {
      const mBar = document.createElement("div");
      mBar.className = "tl-clip music";
      mBar.style.left = "0px"; mBar.style.width = `${dur * S.pxPerSec}px`;
      mBar.textContent = ((x) => L(...(TUNE[x] || [x, x])))((S.spec.music || {}).track || "none");
      mBar.onclick = () => { S.sel = { kind: "audio", index: 0 }; S.inspTab = "audio"; syncInspTabs(); renderTimeline(); renderInspector(); };
      trkMusic.appendChild(mBar);
    }

    // 6. SFX track
    (S.spec.sfx || []).forEach((sx, xidx) => {
      const at = parseFloat(sx.at) || 0;
      const d = Math.max(0.6, parseFloat(sx.dur) || 0.8);
      const sBar = document.createElement("div");
      sBar.className = "tl-clip sfx" + (S.sel.kind === "sfx" && S.sel.index === xidx ? " sel" : "");
      sBar.style.left = `${at * S.pxPerSec}px`;
      sBar.style.width = `${Math.max(36, d * S.pxPerSec)}px`;
      sBar.textContent = sx.cue;
      sBar.onpointerdown = (ev) => {
        ev.stopPropagation();
        S.sel = { kind: "sfx", index: xidx };
        S.inspTab = "clip"; syncInspTabs(); renderTimeline(); renderInspector();
        pushUndo();
        const sx0 = ev.clientX, origAt = at;
        let moved = false;
        const mv = (me) => {
          if (Math.abs(me.clientX - sx0) > 3) moved = true;
          if (!moved) return;
          sx.at = Math.round(Math.max(0, Math.min(dur - 0.2, origAt + (me.clientX - sx0) / S.pxPerSec)) * 10) / 10;
          renderTimeline();
        };
        const up = () => { window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); if (moved) { renderInspector(); scheduleLivePreview(); } };
        window.addEventListener("pointermove", mv); window.addEventListener("pointerup", up);
      };
      trkSfx.appendChild(sBar);
    });

    $("tlPlayhead").style.left = `${LANE_LEFT + S.time * S.pxPerSec}px`;
  }

  /* ---------------- Inspector ---------------- */
  function syncInspTabs() {
    document.querySelectorAll("#inspTabs button").forEach((b) => b.classList.toggle("on", b.dataset.itab === S.inspTab));
  }

  function makeSelect(options, current, onChange) {
    const sel = document.createElement("select");
    options.forEach((o) => {
      const opt = document.createElement("option");
      opt.value = o.value; opt.textContent = o.label;
      if (o.value === current) opt.selected = true;
      sel.appendChild(opt);
    });
    sel.onchange = () => onChange(sel.value);
    return sel;
  }

  function addField(parent, label, control) {
    const wrap = document.createElement("div");
    wrap.className = "fg";
    const lbl = document.createElement("label");
    lbl.textContent = label;
    wrap.append(lbl, control);
    parent.appendChild(wrap);
  }

  function renderInspector() {
    const body = $("inspBody");
    body.innerHTML = "";
    if (!S.spec || !S.catalog) {
      return;
    }

    const motionOpts = S.catalog.motion_presets.map((m) => ({ value: m.id, label: L(m.label.en, m.label.zh) }));
    const trnOpts = S.catalog.transitions.map((t) => ({ value: t.id, label: L(t.label.en, t.label.zh) }));
    const sfxOpts = (S.catalog.sfx_cues || []).map((x) => ({ value: x.id, label: x.label }));
    const voiceOpts = [{ value: "silent", label: L("No voice, captions only", "不配音，只有字幕") }, ...S.info.voices.map((v) => ({ value: v.id, label: v.label }))];
    const keep = (v) => { if (v && !voiceOpts.some((o) => o.value === v)) voiceOpts.push({ value: v, label: v + L(" (not on this computer)", "（这台电脑没有）") }); return v; };

    if (S.inspTab === "clip") {
      if (S.sel.kind === "sfx" && S.spec.sfx && S.spec.sfx[S.sel.index]) {
        const sx = S.spec.sfx[S.sel.index];
        addField(body, L("Sound", "音效"), makeSelect(sfxOpts, sx.cue, (v) => { pushUndo(); sx.cue = v; scheduleLivePreview(); }));
        const row = document.createElement("div"); row.className = "fg-row";
        const atIn = document.createElement("input"); atIn.type = "number"; atIn.step = "0.1"; atIn.value = sx.at;
        atIn.onchange = () => { pushUndo(); sx.at = Math.max(0, parseFloat(atIn.value) || 0); scheduleLivePreview(); };
        const volIn = document.createElement("input"); volIn.type = "number"; volIn.step = "0.04"; volIn.value = sx.volume || 0.24;
        volIn.onchange = () => { pushUndo(); sx.volume = Math.max(0, Math.min(1, parseFloat(volIn.value) || 0.24)); scheduleLivePreview(); };
        addField(row, L("Start (s)", "开始（秒）"), atIn); addField(row, L("Volume (0 to 1)", "音量（0 到 1）"), volIn);
        body.appendChild(row);
        return;
      }

      if (S.sel.kind === "title" && S.spec.titles && S.spec.titles[S.sel.index]) {
        const tl = S.spec.titles[S.sel.index];
        const inp = document.createElement("input"); inp.type = "text"; inp.value = tl.text || "";
        inp.onchange = () => { pushUndo(); tl.text = ensureApproved(S.spec, inp.value); inp.value = tl.text; scheduleLivePreview(); };
        addField(body, L("Title words", "标题文字"), inp);

        const row = document.createElement("div"); row.className = "fg-row";
        const atIn = document.createElement("input"); atIn.type = "number"; atIn.step = "0.1"; atIn.value = tl.at;
        atIn.onchange = () => { pushUndo(); tl.at = Math.max(0, parseFloat(atIn.value) || 0); scheduleLivePreview(); };
        const durIn = document.createElement("input"); durIn.type = "number"; durIn.step = "0.1"; durIn.value = tl.dur;
        durIn.onchange = () => { pushUndo(); tl.dur = Math.max(0.5, parseFloat(durIn.value) || 2); scheduleLivePreview(); };
        addField(row, L("Start (s)", "开始（秒）"), atIn); addField(row, L("Length (s)", "时长（秒）"), durIn);
        body.appendChild(row);
        addField(body, L("Place", "位置"), makeSelect(["upper-left", "top-center", "center", "lower-left", "neg-space"].map((p) => ({ value: p, label: p })), tl.place || "upper-left", (v) => { pushUndo(); tl.place = v; scheduleLivePreview(); }));
        addField(body, L("Movement", "动效"), makeSelect(motionOpts, tl.motion || "blur_reveal", (v) => { pushUndo(); tl.motion = v; scheduleLivePreview(); }));
        return;
      }

      const sc = S.spec.scenes[S.sel.index] || S.spec.scenes[0];
      if (!sc) return;
      const tplOpts = S.catalog.scene_templates.map((t) => ({ value: t.id, label: L(t.label.en, t.label.zh) }));
      addField(body, L(`Shot ${S.sel.index + 1}: layout`, `镜头 ${S.sel.index + 1}：版式`), makeSelect(tplOpts, sc.template, (v) => { pushUndo(); sc.template = v; renderInspector(); scheduleLivePreview(); }));

      const row = document.createElement("div"); row.className = "fg-row";
      const durIn = document.createElement("input"); durIn.type = "number"; durIn.step = "0.2"; durIn.value = sc.dur;
      durIn.onchange = () => { pushUndo(); sc.dur = Math.max(1.0, parseFloat(durIn.value) || 4); scheduleLivePreview(); };
      addField(row, L("Length (s)", "时长（秒）"), durIn);
      addField(row, L("Change from the shot before", "转场"), makeSelect(trnOpts, sc.transition || "cut", (v) => { pushUndo(); sc.transition = v; scheduleLivePreview(); }));
      body.appendChild(row);

      const hIn = document.createElement("textarea"); hIn.className = "field"; hIn.rows = 2; hIn.value = sc.headline || "";
      hIn.onchange = () => runShotAction({ action: "rewrite", shot_index: S.sel.index, headline: hIn.value });
      addField(body, L("On screen", "画面上的字"), hIn);
      addField(body, L("Picture behind the words", "字后面的画面"), h("div", { class: "sb-actions" }, clipButtons(S.sel.index)));

      if (!sc.captions_only) {
        const voArea = document.createElement("textarea"); voArea.rows = 2; voArea.value = sc.vo_line || "";
        voArea.onchange = () => { runShotAction({ action: "rewrite", shot_index: S.sel.index, vo_line: voArea.value }); };
        addField(body, L("Read out", "念的话"), voArea);
        addField(body, L("Voice", "声音"), makeSelect(voiceOpts, keep(sc.vo_voice || "silent"), (v) => { pushUndo(); sc.vo_voice = v; scheduleLivePreview(); }));
      }
      return;
    }

    if (S.inspTab === "audio") {
      S.spec.vo = S.spec.vo || {};
      S.spec.music = S.spec.music || {};
      S.spec.captions = S.spec.captions || {};

      addField(body, L("Voice for the whole film", "全片声音"), makeSelect(voiceOpts, keep(S.spec.vo.voice || "silent"), (v) => { pushUndo(); S.spec.vo.voice = v; S.spec.scenes.forEach((x) => { if (x.vo_line) x.vo_voice = v; }); scheduleLivePreview(); }));

      const cOpts = S.catalog.caption_styles.map((c) => ({ value: c.id, label: L(c.label.en, c.label.zh) }));
      addField(body, L("Caption style", "字幕样式"), makeSelect(cOpts, S.spec.captions.style || "clean", (v) => { pushUndo(); S.spec.captions.style = v; S.spec.captions.enabled = v !== "none"; scheduleLivePreview(); }));

      const mOpts = [...S.catalog.music_tracks, { id: "none", title: "" }].map((m) => ({ value: m.id, label: L(...(TUNE[m.id] || [m.title, m.title])) }));
      const cues = S.spec.music.cues || [];
      if (cues.length >= 2) {
        addField(body, L("First music", "第一段音乐"), makeSelect(mOpts, cues[0].track, (v) => { pushUndo(); cues[0].track = v; scheduleLivePreview(); }));
        addField(body, L("Second music", "第二段音乐"), makeSelect(mOpts, cues[1].track, (v) => { pushUndo(); cues[1].track = v; S.spec.music.track = v; scheduleLivePreview(); }));
        addField(body, L("How the music changes", "音乐怎么换"), makeSelect([{ value: "crossfade", label: "Smooth Crossfade" }, { value: "stinger", label: "Stinger Hit" }], cues[1].transition_in || "crossfade", (v) => { pushUndo(); cues[1].transition_in = v; renderTimeline(); }));
      } else {
        addField(body, L("Music", "音乐"), makeSelect(mOpts, S.spec.music.track || "warm-piano", (v) => { pushUndo(); S.spec.music.track = v; scheduleLivePreview(); }));
      }
      return;
    }

    if (S.inspTab === "theme") {
      S.spec.style = S.spec.style || {};
      S.spec.style.theme = S.spec.style.theme || {};
      const th = S.spec.style.theme;

      const pOpts = S.catalog.packs.map((p) => ({ value: p.name, label: L(p.label.en, p.label.zh) }));
      addField(body, L("Look", "风格"), makeSelect(pOpts, S.spec.style.pack || "heartwarming", (v) => { pushUndo(); S.spec.style.pack = v; scheduleLivePreview(); }));

      const fontOpts = S.catalog.fonts.map((f) => ({ value: f, label: f }));
      addField(body, L("Title font", "标题字体"), makeSelect(fontOpts, th.font_title || "Outfit", (v) => { pushUndo(); th.font_title = v; scheduleLivePreview(); }));
      addField(body, L("Caption font", "字幕字体"), makeSelect(fontOpts, th.font_caption || "Inter", (v) => { pushUndo(); th.font_caption = v; scheduleLivePreview(); }));

      [["accent", L("Accent colour", "强调色")], ["bg", L("Background", "背景色")]].forEach(([ck, label]) => {
        const row = document.createElement("div"); row.className = "color-row";
        const cIn = document.createElement("input"); cIn.type = "color"; cIn.value = th[ck] || "#F4A261";
        const hexLbl = document.createElement("span"); hexLbl.textContent = cIn.value;
        cIn.onchange = () => { pushUndo(); th[ck] = cIn.value.toUpperCase(); hexLbl.textContent = th[ck]; scheduleLivePreview(); };
        row.append(cIn, hexLbl); addField(body, label, row);
      });
      return;
    }

    if (S.inspTab === "qc") {
      const rep = S.report || { ok: true, score: 100, fails: 0, warns: 0, issues: [] };
      const n = S.version && S.version.has_mp4 && !S.dirty;
      body.append(h("div", { class: "qc-item " + (rep.fails ? "fail" : "") }, h("b", {}, rep.fails ? L(`${rep.fails} to fix before you send it`, `发出去之前要改 ${rep.fails} 处`) : n ? L("Nothing wrong found", "没有发现问题") : L("The words and the layout are fine so far", "文字和版式目前没问题")),
        rep.size_mb && n ? h("div", { class: "small muted" }, `${rep.size_mb} MB · ${Math.round(rep.duration_s)} s`) : null),
        ...(rep.skipped || []).map((x) => h("div", { class: "qc-item skip" }, h("b", {}, L("Not checked: ", "没有检查：")), L(x.en, x.zh))));

      (rep.issues || []).forEach((iss) => {
        const item = document.createElement("div");
        item.className = `qc-item ${iss.severity}`;
        item.append(h("b", {}, { fail: L("Fix: ", "要改："), warn: L("Look at: ", "看一下："), info: "" }[iss.severity] || ""), say(iss.msg));
        body.appendChild(item);
      });

      if (S.version && S.version.has_mp4 && !S.dirty) {
        const img = document.createElement("img");
        img.className = "contact-thumb";
        img.alt = "Rendered frame contact sheet";
        img.src = `/api/video/versions/${S.version.id}/file/contact.jpg?t=${Date.now()}`;
        body.appendChild(img);
      }
    }
  }

  function bindEvents() {
    $("sendChatBtn").onclick = sendChat; $("renderBtn").onclick = makeMp4; $("makeBtn").onclick = makeFilm; $("brief").oninput = checkBrief;
    $("brief").addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !$("makeBtn").disabled) { e.preventDefault(); makeFilm(); } });
    $("chatInput").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendChat(); } });
    $("clipUploadInput").onchange = guard(async (ev) => {
      const f = ev.target.files && ev.target.files[0]; ev.target.value = "";
      if (!f || !S.version) return;
      await flush(); pushUndo();
      const res = await api(`/api/video/versions/${S.version.id}/upload-clip?shot_index=${S.uploadShotIndex}&filename=${encodeURIComponent(f.name)}`, { method: "POST", body: f, raw: true });
      changed(res);
    });
    document.querySelectorAll("#centerTabs button").forEach((b) => { b.onclick = () => {
      S.centerMode = b.dataset.mode;
      document.querySelectorAll("#centerTabs button").forEach((x) => x.classList.toggle("on", x === b));
      $("stageView").classList.toggle("hide", S.centerMode !== "stage"); $("storybookView").classList.toggle("hide", S.centerMode !== "storybook");
    }; });
    document.querySelectorAll("#playerSource button").forEach((b) => { b.onclick = () => { player(b.dataset.src); setPlayhead(S.time); }; });
    $("safeToggle").onchange = (ev) => $("safeOverlay").classList.toggle("hide", !ev.target.checked);
    document.querySelectorAll("#aspectSwitch button").forEach((b) => { b.onclick = () => {
      if (!S.spec) return;
      pushUndo(); S.spec.meta.aspect = b.dataset.aspect; S.spec.meta.social_cut = b.dataset.aspect !== "16:9"; aspects(); scheduleLivePreview();
    }; });
    document.querySelectorAll("#inspTabs button").forEach((b) => { b.onclick = () => { S.inspTab = b.dataset.itab; syncInspTabs(); renderInspector(); }; });
    $("playBtn").onclick = togglePlay;
    $("stepBackBtn").onclick = () => setPlayhead(S.time - 1 / 30); $("stepFwdBtn").onclick = () => setPlayhead(S.time + 1 / 30);
    $("scrubRange").oninput = (ev) => setPlayhead(parseFloat(ev.target.value));
    $("zoomRange").oninput = (ev) => { S.pxPerSec = parseInt(ev.target.value, 10) || 32; renderTimeline(); };
    $("tlRuler").onpointerdown = (ev) => {
      const at = (cx) => setPlayhead((cx - $("tlRuler").getBoundingClientRect().left) / S.pxPerSec);
      at(ev.clientX);
      const mv = (e) => at(e.clientX), up = () => { removeEventListener("pointermove", mv); removeEventListener("pointerup", up); };
      addEventListener("pointermove", mv); addEventListener("pointerup", up);
    };
    $("addSceneBtn").onclick = () => {
      if (!S.spec) return;
      pushUndo();
      const t = ensureApproved(S.spec, L("New shot", "新镜头"));
      S.spec.scenes.splice(S.sel.index + 1, 0, { id: newId(), beat: "product", template: "stage_plate", dur: 3, motion: "kinetic_rise", transition: "cut", headline: t, ...(own() ? { no_caption: true } : {}) });
      S.sel = { kind: "scene", index: S.sel.index + 1 }; renderInspector(); scheduleLivePreview();
    };
    $("splitSceneBtn").onclick = () => {
      if (!S.spec) return;
      let acc = 0;
      for (let i = 0; i < S.spec.scenes.length; i++) {
        const sc = S.spec.scenes[i], d = parseFloat(sc.dur) || 4;
        if (S.time > acc + 0.8 && S.time < acc + d - 0.8) {
          pushUndo();
          const d1 = Math.round((S.time - acc) * 10) / 10;
          const clone = JSON.parse(JSON.stringify(sc));
          sc.dur = d1; clone.id = newId(); clone.dur = Math.round((d - d1) * 10) / 10; clone.vo_line = ""; if (own()) clone.no_caption = true;
          S.spec.scenes.splice(i + 1, 0, clone);
          S.sel = { kind: "scene", index: i + 1 };
          renderInspector(); scheduleLivePreview();
          break;
        }
        acc += d;
      }
    };

    $("addTitleBtn").onclick = () => {
      if (!S.spec) return;
      pushUndo(); S.spec.titles = S.spec.titles || [];
      S.spec.titles.push({ id: "t" + Date.now().toString(36), text: ensureApproved(S.spec, L("New title", "新标题")), at: Math.round(S.time * 10) / 10, dur: 2.8, place: "upper-left", motion: "blur_reveal", size_pct: 0.052 });
      S.sel = { kind: "title", index: S.spec.titles.length - 1 }; S.inspTab = "clip"; syncInspTabs(); renderInspector(); scheduleLivePreview();
    };

    $("addSfxBtn").onclick = () => {
      if (!S.spec) return;
      pushUndo();
      S.spec.sfx = S.spec.sfx || [];
      S.spec.sfx.push({ id: "sfx" + Date.now().toString(36), cue: "whoosh", at: Math.round(S.time * 10) / 10, dur: 0.55, volume: 0.25, licence: "mixkit" });
      S.sel = { kind: "sfx", index: S.spec.sfx.length - 1 };
      S.inspTab = "clip"; syncInspTabs(); renderInspector(); scheduleLivePreview();
    };

    $("delItemBtn").onclick = () => {
      if (!S.spec) return;
      pushUndo();
      if (S.sel.kind === "sfx" && S.spec.sfx && S.spec.sfx[S.sel.index]) {
        S.spec.sfx.splice(S.sel.index, 1);
      } else if (S.sel.kind === "title" && S.spec.titles && S.spec.titles[S.sel.index]) {
        S.spec.titles.splice(S.sel.index, 1);
      } else if (S.sel.kind === "scene" && S.spec.scenes.length > 1) {
        S.spec.scenes.splice(S.sel.index, 1);
      }
      S.sel = { kind: "scene", index: 0 };
      renderInspector(); scheduleLivePreview();
    };

    $("undoBtn").onclick = () => { if (S.undoStack.length) { S.spec = JSON.parse(S.undoStack.pop()); aspects(); renderStorybook(); renderInspector(); scheduleLivePreview(); } };
    addEventListener("hashchange", route); addEventListener("ds-lang", () => { words(); if (S.version) { renderChat(); all(); } else checkBrief(); refreshProjects(); });
  }

  guard(async () => {
    [S.info, S.catalog] = await Promise.all([api("/api/video/info"), api("/api/video/catalog")]);
    $("ver").textContent = "v" + S.info.version;
    words(); bindEvents(); await route();
  })();
})();
