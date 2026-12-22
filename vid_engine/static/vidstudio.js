/* Video Studio Round 2: Director Planner + Storybook + 6-Track Timeline + Natural-Language Chat Edits */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const LANE_LEFT = 96;

  const S = {
    catalog: null,
    projects: [],
    project: null,
    version: null,
    spec: null,
    plan: null,
    report: null,
    storyboard: null,
    centerMode: "stage",
    playerSrc: "live",
    inspTab: "clip",
    sel: { kind: "scene", index: 0 }, // scene | title | sfx | audio
    time: 0.2,
    playing: false,
    rafId: null,
    lastTick: 0,
    pxPerSec: 32,
    undoStack: [],
    pendingAnswers: {},
    previewTimer: null,
    uploadShotIndex: 0,
  };

  async function api(path, opts = {}) {
    const init = { headers: { "Content-Type": "application/json" }, ...opts };
    if (init.body && typeof init.body !== "string" && !(init.body instanceof Blob)) {
      init.body = JSON.stringify(init.body);
    }
    const res = await fetch(path, init);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || (data.errors || []).join("; ") || res.statusText);
    return data;
  }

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

  function initTheme() {
    const cur = localStorage.getItem("ds-theme") || "dark";
    document.documentElement.dataset.theme = cur;
    document.querySelectorAll("#theme button").forEach((b) => {
      b.classList.toggle("on", b.dataset.v === cur);
      b.onclick = () => {
        localStorage.setItem("ds-theme", b.dataset.v);
        if (b.dataset.v === "auto") delete document.documentElement.dataset.theme;
        else document.documentElement.dataset.theme = b.dataset.v;
        document.querySelectorAll("#theme button").forEach((x) => x.classList.toggle("on", x === b));
      };
    });
  }

  async function loadCatalogAndProjects() {
    S.catalog = await api("/api/video/catalog");
    $("ver").textContent = "v" + (S.catalog.version || "0.2");
    const sList = $("sampleList");
    sList.innerHTML = "";
    (S.catalog.samples || []).forEach((samp) => {
      const btn = document.createElement("button");
      btn.className = "sample-btn";
      btn.textContent = samp.title;
      btn.onclick = () => createProject(samp.id);
      sList.appendChild(btn);
    });
    await refreshProjects();
    if (S.projects.length) await openProject(S.projects[0].id);
    else await createProject();
  }

  async function refreshProjects() {
    const res = await api("/api/video/projects");
    S.projects = res.projects || [];
    const nav = $("recent");
    nav.innerHTML = "";
    S.projects.forEach((p) => {
      const a = document.createElement("a");
      a.href = "#/p/" + p.id;
      a.className = S.project && S.project.id === p.id ? "on" : "";
      a.textContent = p.title || "Untitled Film";
      a.onclick = (ev) => { ev.preventDefault(); openProject(p.id); };
      nav.appendChild(a);
    });
  }

  async function createProject(sampleId) {
    const url = sampleId ? `/api/video/projects?sample=${encodeURIComponent(sampleId)}` : "/api/video/projects";
    const p = await api(url, { method: "POST", body: {} });
    await refreshProjects();
    await openProject(p.id);
    if (sampleId) triggerBuild();
  }

  async function openProject(pid) {
    const p = await api(`/api/video/projects/${pid}`);
    S.project = p;
    S.storyboard = p.storyboard || (p.intake && p.intake.storyboard) || null;
    S.pendingAnswers = {};
    $("projTitle").textContent = p.title || "New Film";
    renderChat();

    if (p.version_list && p.version_list.length) {
      await loadVersion(p.version_list[0].id);
    } else {
      S.version = null; S.spec = null; S.plan = null; S.report = null;
      updateTopBadges();
      renderStorybook();
      renderTimeline();
      renderInspector();
      $("previewFrame").srcdoc = "<body style='background:#070a10;color:#94a3b8;font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;'>Describe your film or pick a Director Sample on the left, then click Plan &amp; Render Film.</body>";
    }
    await refreshProjects();
  }

  async function loadVersion(vid) {
    const v = await api(`/api/video/versions/${vid}`);
    S.version = v;
    S.spec = v.spec;
    S.plan = v.plan || (v.spec && v.spec.director_plan) || null;
    S.report = v.report;
    S.storyboard = (v.spec && v.spec.storyboard) || S.storyboard;
    S.sel = { kind: "scene", index: 0 };

    const aspect = (S.spec && S.spec.meta && S.spec.meta.aspect) || "16:9";
    document.querySelectorAll("#aspectSwitch button").forEach((b) => b.classList.toggle("on", b.dataset.aspect === aspect));

    const pf = $("previewFrame");
    pf.removeAttribute("srcdoc");
    pf.onload = () => setPlayhead(S.time);
    pf.src = `/api/video/versions/${vid}/file/preview.html?t=${Date.now()}`;

    if (v.has_mp4) {
      const mp4Url = `/api/video/versions/${vid}/file/film.mp4?t=${Date.now()}`;
      $("mp4Player").src = mp4Url;
      $("downloadLink").href = mp4Url;
      $("downloadLink").classList.remove("hide");
    } else {
      $("downloadLink").classList.add("hide");
    }
    $("directorLink").href = `/api/video/versions/${vid}/file/director.md`;
    $("directorLink").classList.toggle("hide", !v.has_director_md);
    $("editMdLink").href = `/api/video/versions/${vid}/file/edit.md`;
    $("editMdLink").classList.toggle("hide", !v.has_edit_md);

    updateTopBadges();
    renderStorybook();
    renderTimeline();
    renderInspector();
    setPlayhead(0.25);
  }

  function updateTopBadges() {
    const badge = $("qcBadge");
    if (!S.report) {
      badge.textContent = S.storyboard ? "PLANNED" : "INTAKE";
      badge.className = "qc-badge";
      return;
    }
    if (S.report.ok) {
      badge.textContent = `QC PASS · ${S.report.score}`;
      badge.className = "qc-badge pass";
    } else {
      badge.textContent = `DRAFT · ${S.report.fails} FAIL`;
      badge.className = "qc-badge fail";
    }
  }

  /* ---------------- Chat Intake & Natural-Language Patching ---------------- */
  function renderChat() {
    const box = $("chatScroll");
    box.innerHTML = "";
    const intake = (S.project && S.project.intake) || { messages: [], questions: [], ready: false };
    $("intakeStatus").textContent = S.version ? "NL Edit Ready" : (intake.ready ? "Ready to plan" : `${(intake.missing || []).length || 6} open`);

    if (!intake.messages || !intake.messages.length) {
      const welcome = document.createElement("div");
      welcome.className = "cmsg assistant";
      welcome.textContent = "Describe a film or paste a client link. Once built, type natural-language edits right here (e.g. 'make shot 4 slower' or 'swap the music to warmer').";
      box.appendChild(welcome);
    } else {
      intake.messages.forEach((m, idx) => {
        const div = document.createElement("div");
        div.className = "cmsg " + (m.role === "user" ? "user" : "assistant");
        const txt = document.createElement("div");
        txt.textContent = m.text;
        div.appendChild(txt);

        if (m.role === "assistant" && idx === intake.messages.length - 1 && Array.isArray(m.questions) && m.questions.length && !S.version) {
          m.questions.forEach((q) => {
            const card = document.createElement("div");
            card.className = "qcard";
            const qt = document.createElement("div");
            qt.className = "qcard-title";
            qt.textContent = q.question;
            card.appendChild(qt);

            const opts = document.createElement("div");
            opts.className = "qopts";
            (q.options || []).forEach((opt) => {
              const pill = document.createElement("button");
              pill.type = "button";
              const key = q.slot || q.id;
              const picked = S.pendingAnswers[key] === opt || (intake.slots && intake.slots[key] === opt);
              pill.className = "qpill" + (picked ? " picked" : "");
              pill.textContent = opt;
              pill.onclick = () => { S.pendingAnswers[key] = opt; renderChat(); };
              opts.appendChild(pill);
            });
            card.appendChild(opts);
            div.appendChild(card);
          });
        }
        box.appendChild(div);
      });
    }
    box.scrollTop = box.scrollHeight;
  }

  async function sendChat(settle = false) {
    if (!S.project) return;
    const msg = $("chatInput").value.trim();
    const answers = Object.keys(S.pendingAnswers).length ? { ...S.pendingAnswers } : null;
    if (!msg && !answers && !settle) return;
    $("chatInput").value = "";
    S.pendingAnswers = {};
    const res = await api(`/api/video/projects/${S.project.id}/chat`, {
      method: "POST",
      body: { message: msg, answers, settle },
    });
    S.project.intake = res.intake;
    if (res.spec && res.patched_version) {
      pushUndo();
      S.spec = res.spec;
      S.report = res.report;
      const pf = $("previewFrame");
      pf.removeAttribute("srcdoc");
      pf.src = `/api/video/versions/${res.patched_version}/file/preview.html?t=${Date.now()}`;
      updateTopBadges();
      renderStorybook();
      renderTimeline();
      renderInspector();
    } else if (res.storyboard) {
      S.storyboard = res.storyboard;
      renderStorybook();
      updateTopBadges();
    }
    renderChat();
  }

  async function waitJob(jid) {
    $("jobBar").classList.remove("hide");
    try {
      while (true) {
        const j = await api(`/api/jobs/${jid}`);
        const running = (j.stages || []).find((s) => s.state === "running") || (j.stages || [])[j.stages.length - 1];
        $("jobText").textContent = running ? `${running.label}${running.detail ? ": " + running.detail : ""}` : j.label;
        if (j.status === "done") return j.result;
        if (j.status === "error") throw new Error(j.error || "Job failed");
        await new Promise((r) => setTimeout(r, 650));
      }
    } finally {
      $("jobBar").classList.add("hide");
    }
  }

  async function triggerBuild() {
    if (!S.project) return;
    if ($("chatInput").value.trim() || Object.keys(S.pendingAnswers).length) await sendChat(true);
    const job = await api(`/api/video/projects/${S.project.id}/build`, {
      method: "POST",
      body: { slots: S.pendingAnswers, director: true },
    });
    const res = await waitJob(job.job);
    await openProject(S.project.id);
    if (res && res.version) await loadVersion(res.version);
  }

  async function triggerRenderMp4(aspectOverride) {
    if (!S.version || !S.spec) return triggerBuild();
    const aspect = aspectOverride || (S.spec.meta && S.spec.meta.aspect) || "16:9";
    S.spec.meta.aspect = aspect;
    const job = await api(`/api/video/versions/${S.version.id}/render`, {
      method: "POST",
      body: { spec: S.spec, aspect },
    });
    const res = await waitJob(job.job);
    await openProject(S.project.id);
    if (res && res.version) await loadVersion(res.version);
  }

  function scheduleLivePreview() {
    if (!S.version || !S.spec) return;
    renderTimeline();
    if (S.previewTimer) clearTimeout(S.previewTimer);
    S.previewTimer = setTimeout(async () => {
      try {
        const res = await api(`/api/video/versions/${S.version.id}/preview`, {
          method: "POST",
          body: { spec: S.spec, save: true },
        });
        S.spec = res.spec;
        S.report = res.report;
        const pf = $("previewFrame");
        pf.removeAttribute("srcdoc");
        pf.src = `/api/video/versions/${S.version.id}/file/preview.html?t=${Date.now()}`;
        updateTopBadges();
        if (S.inspTab === "qc") renderInspector();
      } catch (err) {
        console.warn("Live preview warning:", err);
      }
    }, 180);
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

  function togglePlay() {
    S.playing = !S.playing;
    $("playBtn").textContent = S.playing ? "Pause" : "Play";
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
        let next = S.time + dt;
        if (next >= dur) { next = 0; S.playing = false; $("playBtn").textContent = "Play"; }
        seekStage(next);
        if (S.playing) S.rafId = requestAnimationFrame(step);
      };
      S.rafId = requestAnimationFrame(step);
    } else if (S.rafId) {
      cancelAnimationFrame(S.rafId);
    }
  }

  /* ---------------- Storybook Page (Thumbnails + VO + Caption + SFX + Music + Single-Shot Regen/Swap) ---------------- */
  async function runShotAction(payload) {
    if (!S.version) return;
    pushUndo();
    const res = await api(`/api/video/versions/${S.version.id}/shot`, { method: "POST", body: payload });
    S.spec = res.spec;
    S.report = res.report;
    const pf = $("previewFrame");
    pf.removeAttribute("srcdoc");
    pf.src = `/api/video/versions/${S.version.id}/file/preview.html?t=${Date.now()}`;
    updateTopBadges();
    renderStorybook();
    renderTimeline();
    renderInspector();
  }

  function renderStorybook() {
    const wrap = $("storybookContent");
    wrap.innerHTML = "";
    const scenes = (S.spec && S.spec.scenes) || [];
    if (!scenes.length) {
      wrap.innerHTML = "<div class='sb-banner'>No shots planned yet. Pick a Director Sample or click Plan &amp; Render Film.</div>";
      return;
    }

    const dp = (S.spec && S.spec.director_plan) || S.plan || {};
    const sb = S.storyboard || {};
    const assetsMap = {};
    ((S.spec && S.spec.assets) || []).forEach((a) => { assetsMap[a.id] = a; });
    const sfxByShot = {};
    ((S.spec && S.spec.sfx) || []).forEach((x) => { if (x.shot) sfxByShot[x.shot] = x; });
    const cues = ((S.spec && S.spec.music && S.spec.music.cues) || []);

    const ban = document.createElement("div");
    ban.className = "sb-banner";
    const chars = (dp.character_bible || []).map((c) => `<span class="sb-chip">${c.id} · ${c.role} · Voice: ${c.voice}</span>`).join("");
    ban.innerHTML =
      `<b>Logline:</b> ${dp.logline || sb.cause_chain || ""}` +
      `<div class="sb-chips">` +
      `<span class="sb-chip">Tone: ${(dp.tone && dp.tone.picked) || (S.spec.style && S.spec.style.tone) || "warm"}</span>` +
      `<span class="sb-chip">Structure: ${(S.spec.style && S.spec.style.structure) || "S1"}</span>` +
      `<span class="sb-chip">Slogan: ${(S.spec.meta && S.spec.meta.slogan) || "Do more. Hire less."}</span>` +
      chars +
      `</div>`;
    wrap.appendChild(ban);

    const grid = document.createElement("div");
    grid.className = "sb-grid";
    let accT = 0;

    scenes.forEach((sc, idx) => {
      const dur = parseFloat(sc.dur) || 4;
      const startT = accT;
      accT += dur;
      const sid = sc.id || `SH0${idx + 1}`;
      const asset = assetsMap[sc.asset] || {};
      const sfxEv = sfxByShot[sid] || {};
      const activeCue = cues.find((c) => startT >= (c.start_s || 0) - 0.1 && startT < (c.end_s || 999)) || cues[0] || { track: (S.spec.music && S.spec.music.track) || "warm-piano" };

      const card = document.createElement("div");
      card.className = "sb-card" + (S.sel.kind === "scene" && S.sel.index === idx ? " sel" : "");

      const thumbUrl = S.version ? `/api/video/versions/${S.version.id}/thumb/${sid}.jpg?t=${Date.now()}` : "";
      const thumbWrap = document.createElement("div");
      thumbWrap.className = "sb-thumb-wrap";
      thumbWrap.innerHTML =
        (thumbUrl ? `<img class="sb-thumb" src="${thumbUrl}" alt="${sid}">` : "") +
        `<span class="sb-badge-top">${idx + 1}. ${sid} · ${(sc.beat || "shot").toUpperCase()} (${sc.pace || "med"})</span>` +
        `<span class="sb-badge-dur">${startT.toFixed(1)}s · ${dur.toFixed(1)}s</span>`;
      thumbWrap.onclick = () => {
        S.sel = { kind: "scene", index: idx };
        setPlayhead(startT + 0.2);
        renderStorybook(); renderTimeline(); renderInspector();
      };
      card.appendChild(thumbWrap);

      const body = document.createElement("div");
      body.className = "sb-body";
      body.innerHTML = `<div class="sb-framing">${sc.framing || "Medium Shot"} · ${asset.provider || "plate"}${asset.score ? " (" + asset.score + ")" : ""}</div>`;

      // Editable VO or Captions-only chat note
      const voLbl = document.createElement("div");
      voLbl.className = "sb-field-lbl";
      voLbl.textContent = sc.captions_only ? "Captions-Only Chat Beat" : `VO (${sc.vo_speaker || "@Narrator"} · ${sc.vo_voice || "bf_emma"})`;
      body.appendChild(voLbl);

      const voIn = document.createElement("input");
      voIn.className = "sb-input";
      voIn.value = sc.captions_only ? (sc.caption || "") : (sc.vo_line || "");
      voIn.onchange = () => {
        if (sc.captions_only) runShotAction({ action: "rewrite", shot_index: idx, caption: voIn.value });
        else runShotAction({ action: "rewrite", shot_index: idx, vo_line: voIn.value });
      };
      body.appendChild(voIn);

      // Cues strip (Caption + SFX + Music Cue)
      const cuesRow = document.createElement("div");
      cuesRow.className = "sb-cues";
      cuesRow.innerHTML =
        `<span class="cue-pill">SFX: ${sfxEv.cue || "none"}</span>` +
        `<span class="cue-pill">Music: ${activeCue.track}</span>`;
      body.appendChild(cuesRow);
      card.appendChild(body);

      // Per-shot actions (Reorder, Swap Footage, Upload, Regenerate Single Shot)
      const acts = document.createElement("div");
      acts.className = "sb-actions";

      const leftBtn = document.createElement("button");
      leftBtn.textContent = "<-"; leftBtn.title = "Move earlier"; leftBtn.disabled = idx === 0;
      leftBtn.onclick = () => runShotAction({ action: "reorder", shot_index: idx, to_index: idx - 1 });

      const rightBtn = document.createElement("button");
      rightBtn.textContent = "->"; rightBtn.title = "Move later"; rightBtn.disabled = idx === scenes.length - 1;
      rightBtn.onclick = () => runShotAction({ action: "reorder", shot_index: idx, to_index: idx + 1 });

      const swapBtn = document.createElement("button");
      swapBtn.textContent = "Swap Clip";
      swapBtn.onclick = () => runShotAction({ action: "swap_footage", shot_index: idx });

      const upBtn = document.createElement("button");
      upBtn.textContent = "Upload";
      upBtn.onclick = () => { S.uploadShotIndex = idx; $("clipUploadInput").click(); };

      const regenBtn = document.createElement("button");
      regenBtn.textContent = "Regen Shot";
      regenBtn.onclick = () => runShotAction({ action: "regenerate", shot_index: idx });

      acts.append(leftBtn, rightBtn, swapBtn, upBtn, regenBtn);
      card.appendChild(acts);
      grid.appendChild(card);
    });
    wrap.appendChild(grid);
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

    const trkVideo = makeLane("V1 Video");
    const trkTitles = makeLane("T1 Titles");
    const trkCaps = makeLane("CC Captions");
    const trkVo = makeLane("VO Voice");
    const trkMusic = makeLane("MU Music");
    const trkSfx = makeLane("FX SFX");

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
      const trnBadge = idx > 0 && sc.transition && sc.transition !== "cut" ? `<span class="trn-chip">${sc.transition}</span>` : "";
      vClip.innerHTML = `${trnBadge}<span>${sc.id || "SH" + (idx + 1)} · ${sc.action || sc.headline || sc.template}</span>`;
      vClip.onclick = (ev) => {
        ev.stopPropagation();
        S.sel = { kind: "scene", index: idx };
        setPlayhead(start + 0.2);
        renderTimeline(); renderInspector();
      };
      const trim = document.createElement("div");
      trim.className = "tl-trim";
      trim.onmousedown = (ev) => {
        ev.stopPropagation(); pushUndo();
        const sx = ev.clientX, origD = d;
        const mv = (me) => { sc.dur = Math.round(Math.max(1.2, Math.min(20, origD + (me.clientX - sx) / S.pxPerSec)) * 10) / 10; renderTimeline(); };
        const up = () => { window.removeEventListener("mousemove", mv); window.removeEventListener("mouseup", up); renderInspector(); scheduleLivePreview(); };
        window.addEventListener("mousemove", mv); window.addEventListener("mouseup", up);
      };
      vClip.appendChild(trim);
      trkVideo.appendChild(vClip);

      // 3. Captions & 4. VO tracks
      if (sc.captions_only) {
        const cClip = document.createElement("div");
        cClip.className = "tl-clip cap";
        cClip.style.left = `${(start + 0.1) * S.pxPerSec}px`;
        cClip.style.width = `${Math.max(18, (d - 0.2) * S.pxPerSec)}px`;
        cClip.textContent = `[Chat Captions] ${sc.caption || ""}`;
        trkCaps.appendChild(cClip);
      } else if (sc.vo_line) {
        const voClip = document.createElement("div");
        voClip.className = "tl-clip vo";
        voClip.style.left = `${(start + 0.18) * S.pxPerSec}px`;
        voClip.style.width = `${Math.max(18, (d - 0.32) * S.pxPerSec)}px`;
        voClip.textContent = `${sc.vo_speaker || "VO"} (${sc.vo_voice || "bf_emma"}): ${sc.vo_line}`;
        voClip.onclick = () => { S.sel = { kind: "scene", index: idx }; renderTimeline(); renderInspector(); };
        trkVo.appendChild(voClip);

        if ((S.spec.captions || {}).style !== "none") {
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
      bar.innerHTML = `<span>${tlObj.text}</span>`;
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
        mBar.innerHTML = `<span class="trn-chip">${c.transition_in || "cue"}</span><span>${c.track} (ducked)</span>`;
        mBar.onclick = () => { S.sel = { kind: "audio", index: 0 }; S.inspTab = "audio"; syncInspTabs(); renderTimeline(); renderInspector(); };
        trkMusic.appendChild(mBar);
      });
    } else {
      const mBar = document.createElement("div");
      mBar.className = "tl-clip music";
      mBar.style.left = "0px"; mBar.style.width = `${dur * S.pxPerSec}px`;
      mBar.textContent = `Mixkit: ${((S.spec.music || {}).track) || "warm-piano"} (-16 LUFS ducked)`;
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
      sBar.onmousedown = (ev) => {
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
        const up = () => { window.removeEventListener("mousemove", mv); window.removeEventListener("mouseup", up); if (moved) { renderInspector(); scheduleLivePreview(); } };
        window.addEventListener("mousemove", mv); window.addEventListener("mouseup", up);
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
      body.innerHTML = "<div style='color:var(--ink-2)'>Plan &amp; Render a film first to inspect shots, titles, VO, music cues and SFX.</div>";
      return;
    }

    const motionOpts = S.catalog.motion_presets.map((m) => ({ value: m.id, label: m.label.en }));
    const trnOpts = S.catalog.transitions.map((t) => ({ value: t.id, label: t.label.en }));
    const sfxOpts = (S.catalog.sfx_cues || []).map((x) => ({ value: x.id, label: `${x.label} (${x.id})` }));
    const voiceOpts = S.catalog.voices.map((v) => ({ value: v.id, label: v.label }));

    if (S.inspTab === "clip") {
      if (S.sel.kind === "sfx" && S.spec.sfx && S.spec.sfx[S.sel.index]) {
        const sx = S.spec.sfx[S.sel.index];
        addField(body, "SFX Cue Type", makeSelect(sfxOpts, sx.cue, (v) => { pushUndo(); sx.cue = v; scheduleLivePreview(); }));
        const row = document.createElement("div"); row.className = "fg-row";
        const atIn = document.createElement("input"); atIn.type = "number"; atIn.step = "0.1"; atIn.value = sx.at;
        atIn.onchange = () => { pushUndo(); sx.at = Math.max(0, parseFloat(atIn.value) || 0); scheduleLivePreview(); };
        const volIn = document.createElement("input"); volIn.type = "number"; volIn.step = "0.04"; volIn.value = sx.volume || 0.24;
        volIn.onchange = () => { pushUndo(); sx.volume = Math.max(0, Math.min(1, parseFloat(volIn.value) || 0.24)); scheduleLivePreview(); };
        addField(row, "Start (s)", atIn); addField(row, "Volume (0..1)", volIn);
        body.appendChild(row);
        return;
      }

      if (S.sel.kind === "title" && S.spec.titles && S.spec.titles[S.sel.index]) {
        const tl = S.spec.titles[S.sel.index];
        const inp = document.createElement("input"); inp.type = "text"; inp.value = tl.text || "";
        inp.onchange = () => { pushUndo(); tl.text = ensureApproved(S.spec, inp.value); inp.value = tl.text; scheduleLivePreview(); };
        addField(body, "Editorial Title (added in edit)", inp);

        const row = document.createElement("div"); row.className = "fg-row";
        const atIn = document.createElement("input"); atIn.type = "number"; atIn.step = "0.1"; atIn.value = tl.at;
        atIn.onchange = () => { pushUndo(); tl.at = Math.max(0, parseFloat(atIn.value) || 0); scheduleLivePreview(); };
        const durIn = document.createElement("input"); durIn.type = "number"; durIn.step = "0.1"; durIn.value = tl.dur;
        durIn.onchange = () => { pushUndo(); tl.dur = Math.max(0.5, parseFloat(durIn.value) || 2); scheduleLivePreview(); };
        addField(row, "Start (s)", atIn); addField(row, "Duration (s)", durIn);
        body.appendChild(row);
        addField(body, "Placement", makeSelect(["upper-left", "top-center", "center", "lower-left", "neg-space"].map((p) => ({ value: p, label: p })), tl.place || "upper-left", (v) => { pushUndo(); tl.place = v; scheduleLivePreview(); }));
        addField(body, "Motion", makeSelect(motionOpts, tl.motion || "blur_reveal", (v) => { pushUndo(); tl.motion = v; scheduleLivePreview(); }));
        return;
      }

      const sc = S.spec.scenes[S.sel.index] || S.spec.scenes[0];
      if (!sc) return;
      const tplOpts = S.catalog.scene_templates.map((t) => ({ value: t.id, label: t.label.en }));
      addField(body, `Shot #${S.sel.index + 1} (${sc.id || ""}) Template`, makeSelect(tplOpts, sc.template, (v) => { pushUndo(); sc.template = v; renderInspector(); scheduleLivePreview(); }));

      const row = document.createElement("div"); row.className = "fg-row";
      const durIn = document.createElement("input"); durIn.type = "number"; durIn.step = "0.2"; durIn.value = sc.dur;
      durIn.onchange = () => { pushUndo(); sc.dur = Math.max(1.0, parseFloat(durIn.value) || 4); scheduleLivePreview(); };
      addField(row, "Duration (s)", durIn);
      addField(row, "Transition In", makeSelect(trnOpts, sc.transition || "cut", (v) => { pushUndo(); sc.transition = v; scheduleLivePreview(); }));
      body.appendChild(row);

      const qIn = document.createElement("input"); qIn.type = "text"; qIn.value = sc.footage_query || "";
      qIn.onchange = () => { runShotAction({ action: "swap_footage", shot_index: S.sel.index, query: qIn.value }); };
      addField(body, "Stock Footage Query (Enter to re-search)", qIn);

      if (!sc.captions_only) {
        const voArea = document.createElement("textarea"); voArea.rows = 2; voArea.value = sc.vo_line || "";
        voArea.onchange = () => { runShotAction({ action: "rewrite", shot_index: S.sel.index, vo_line: voArea.value }); };
        addField(body, `Shot VO Line (${sc.vo_speaker || "@Narrator"})`, voArea);
        addField(body, "Character Voice", makeSelect(voiceOpts, sc.vo_voice || "bf_emma", (v) => { pushUndo(); sc.vo_voice = v; scheduleLivePreview(); }));
      }
      return;
    }

    if (S.inspTab === "audio") {
      S.spec.vo = S.spec.vo || {};
      S.spec.music = S.spec.music || {};
      S.spec.captions = S.spec.captions || {};

      const provOpts = (S.catalog.tts_providers || []).map((p) => ({ value: p.id, label: `${p.label}${p.ready ? " [ready]" : ""}` }));
      addField(body, "Pluggable TTS Engine (Commercial-OK)", makeSelect(provOpts, S.spec.vo.provider || "kokoro", (v) => { pushUndo(); S.spec.vo.provider = v; }));
      addField(body, "Default Narrator Voice", makeSelect(voiceOpts, S.spec.vo.voice || "bf_emma", (v) => { pushUndo(); S.spec.vo.voice = v; renderTimeline(); }));

      const cOpts = S.catalog.caption_styles.map((c) => ({ value: c.id, label: c.label.en }));
      addField(body, "Word-Matched Subtitle Style", makeSelect(cOpts, S.spec.captions.style || "clean", (v) => { pushUndo(); S.spec.captions.style = v; S.spec.captions.enabled = v !== "none"; scheduleLivePreview(); }));

      const mOpts = S.catalog.music_tracks.map((m) => ({ value: m.id, label: `${m.title} (${m.id}, ${m.bpm} BPM)` }));
      const cues = S.spec.music.cues || [];
      if (cues.length >= 2) {
        addField(body, "Cue 1 (Setup Music)", makeSelect(mOpts, cues[0].track, (v) => { pushUndo(); cues[0].track = v; renderTimeline(); }));
        addField(body, "Cue 2 (Twist & Payoff Music)", makeSelect(mOpts, cues[1].track, (v) => { pushUndo(); cues[1].track = v; S.spec.music.track = v; renderTimeline(); }));
        addField(body, "Cue Change Transition", makeSelect([{ value: "crossfade", label: "Smooth Crossfade" }, { value: "stinger", label: "Stinger Hit" }], cues[1].transition_in || "crossfade", (v) => { pushUndo(); cues[1].transition_in = v; renderTimeline(); }));
      } else {
        addField(body, "Mixkit Music Bed", makeSelect(mOpts, S.spec.music.track || "warm-piano", (v) => { pushUndo(); S.spec.music.track = v; renderTimeline(); }));
      }
      return;
    }

    if (S.inspTab === "theme") {
      S.spec.style = S.spec.style || {};
      S.spec.style.theme = S.spec.style.theme || {};
      const th = S.spec.style.theme;

      const pOpts = S.catalog.packs.map((p) => ({ value: p.name, label: `${p.label.en} (${p.name})` }));
      addField(body, "Visual Pack", makeSelect(pOpts, S.spec.style.pack || "heartwarming", (v) => { pushUndo(); S.spec.style.pack = v; scheduleLivePreview(); }));

      const fontOpts = S.catalog.fonts.map((f) => ({ value: f, label: f }));
      addField(body, "Title Font", makeSelect(fontOpts, th.font_title || "Outfit", (v) => { pushUndo(); th.font_title = v; scheduleLivePreview(); }));
      addField(body, "Subtitle Font", makeSelect(fontOpts, th.font_caption || "Inter", (v) => { pushUndo(); th.font_caption = v; scheduleLivePreview(); }));

      [["accent", "Accent Colour"], ["bg", "Stage Background"]].forEach(([ck, label]) => {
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
      const sum = document.createElement("div");
      sum.className = "qc-item " + (rep.ok ? "pass" : "fail");
      sum.innerHTML = `<b>${rep.ok ? "SHIPPABLE" : "BLOCKED BY QC"}</b> · Score ${rep.score}/100 · ${rep.fails} fail(s), ${rep.warns} warn(s)` +
        (rep.detected_bpm ? `<br><span style="color:var(--ink-2)">BPM: ${rep.detected_bpm} · VO: ${rep.vo_method || "-"} · Music: ${rep.music_origin || "-"} · Size: ${rep.size_mb || "-"} MB</span>` : "");
      body.appendChild(sum);

      (rep.issues || []).forEach((iss) => {
        const item = document.createElement("div");
        item.className = `qc-item ${iss.severity}`;
        item.innerHTML = `<b>[${iss.severity.toUpperCase()} · ${iss.rule}]</b> ${iss.msg}`;
        body.appendChild(item);
      });

      if (S.version && S.version.has_mp4) {
        const img = document.createElement("img");
        img.className = "contact-thumb";
        img.alt = "Rendered frame contact sheet";
        img.src = `/api/video/versions/${S.version.id}/file/contact.jpg?t=${Date.now()}`;
        body.appendChild(img);
      }
    }
  }

  function bindEvents() {
    $("newBtn").onclick = () => createProject();
    $("sendChatBtn").onclick = () => sendChat(false);
    $("buildDraftBtn").onclick = () => triggerBuild();
    $("renderBtn").onclick = () => triggerRenderMp4();
    $("chatInput").addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); sendChat(false); }
    });

    $("clipUploadInput").onchange = async (ev) => {
      const f = ev.target.files && ev.target.files[0];
      if (!f || !S.version) return;
      const buf = await f.arrayBuffer();
      const res = await fetch(`/api/video/versions/${S.version.id}/upload-clip?shot_index=${S.uploadShotIndex}&filename=${encodeURIComponent(f.name)}`, {
        method: "POST", body: buf,
      });
      const data = await res.json();
      if (data.spec) {
        S.spec = data.spec; S.report = data.report;
        renderStorybook(); renderTimeline(); renderInspector(); scheduleLivePreview();
      }
      ev.target.value = "";
    };

    document.querySelectorAll("#centerTabs button").forEach((b) => {
      b.onclick = () => {
        S.centerMode = b.dataset.mode;
        document.querySelectorAll("#centerTabs button").forEach((x) => x.classList.toggle("on", x === b));
        $("stageView").classList.toggle("hide", S.centerMode !== "stage");
        $("storybookView").classList.toggle("hide", S.centerMode !== "storybook");
        if (S.centerMode === "storybook") renderStorybook();
      };
    });

    document.querySelectorAll("#playerSource button").forEach((b) => {
      b.onclick = () => {
        S.playerSrc = b.dataset.src;
        document.querySelectorAll("#playerSource button").forEach((x) => x.classList.toggle("on", x === b));
        const showMp4 = S.playerSrc === "mp4" && S.version && S.version.has_mp4;
        $("previewFrame").classList.toggle("hide", showMp4);
        $("mp4Player").classList.toggle("hide", !showMp4);
      };
    });

    $("safeToggle").onchange = (ev) => $("safeOverlay").classList.toggle("hide", !ev.target.checked);

    document.querySelectorAll("#aspectSwitch button").forEach((b) => {
      b.onclick = () => {
        document.querySelectorAll("#aspectSwitch button").forEach((x) => x.classList.toggle("on", x === b));
        if (S.spec) {
          pushUndo();
          S.spec.meta.aspect = b.dataset.aspect;
          S.spec.meta.social_cut = b.dataset.aspect !== "16:9";
          scheduleLivePreview();
        }
      };
    });

    document.querySelectorAll("#inspTabs button").forEach((b) => {
      b.onclick = () => { S.inspTab = b.dataset.itab; syncInspTabs(); renderInspector(); };
    });

    $("playBtn").onclick = togglePlay;
    $("stepBackBtn").onclick = () => setPlayhead(S.time - 1 / 30);
    $("stepFwdBtn").onclick = () => setPlayhead(S.time + 1 / 30);
    $("scrubRange").oninput = (ev) => setPlayhead(parseFloat(ev.target.value));
    $("zoomRange").oninput = (ev) => { S.pxPerSec = parseInt(ev.target.value, 10) || 32; renderTimeline(); };

    $("tlRuler").onmousedown = (ev) => {
      const scrubAt = (cx) => setPlayhead((cx - $("tlRuler").getBoundingClientRect().left) / S.pxPerSec);
      scrubAt(ev.clientX);
      const mv = (me) => scrubAt(me.clientX);
      const up = () => { window.removeEventListener("mousemove", mv); window.removeEventListener("mouseup", up); };
      window.addEventListener("mousemove", mv); window.addEventListener("mouseup", up);
    };

    $("addSceneBtn").onclick = () => {
      if (!S.spec) return;
      pushUndo();
      S.spec.scenes.splice(S.sel.index + 1, 0, {
        id: "SH" + String(S.spec.scenes.length + 1).padStart(2, "0"),
        beat: "setup", pace: "medium", template: "footage_shot", dur: 4.0,
        motion: "blur_reveal", transition: "cut", action: "Craft close-up",
        footage_query: "pouring coffee cup table",
      });
      S.sel = { kind: "scene", index: S.sel.index + 1 };
      renderInspector(); scheduleLivePreview();
    };

    $("addChatBtn").onclick = () => {
      if (!S.spec) return;
      pushUndo();
      const hdr = ensureApproved(S.spec, "Order Desk");
      const m1 = ensureApproved(S.spec, "Adding ten bags for morning pickup.");
      const m2 = ensureApproved(S.spec, "Already weighed and ready.");
      S.spec.scenes.splice(S.sel.index + 1, 0, {
        id: "SH" + String(S.spec.scenes.length + 1).padStart(2, "0"),
        beat: "setup", pace: "medium", template: "chat_conversation", dur: 4.6,
        motion: "blur_reveal", transition: "cut", captions_only: true, caption: m2,
        chat: { device: "phone", header: hdr, messages: [{ sender: "them", text: m1 }, { sender: "me", text: m2 }] },
      });
      S.sel = { kind: "scene", index: S.sel.index + 1 };
      renderInspector(); scheduleLivePreview();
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
          sc.dur = d1; clone.id = sc.id + "B"; clone.dur = Math.round((d - d1) * 10) / 10; clone.vo_line = "";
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
      pushUndo();
      S.spec.titles = S.spec.titles || [];
      const txt = ensureApproved(S.spec, "Do more. Hire less.");
      S.spec.titles.push({ id: "t" + Date.now().toString(36), text: txt, at: Math.round(S.time * 10) / 10, dur: 2.8, place: "upper-left", motion: "blur_reveal", size_pct: 0.052 });
      S.sel = { kind: "title", index: S.spec.titles.length - 1 };
      S.inspTab = "clip"; syncInspTabs(); renderInspector(); scheduleLivePreview();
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

    $("undoBtn").onclick = () => {
      if (!S.undoStack.length) return;
      S.spec = JSON.parse(S.undoStack.pop());
      renderStorybook(); renderInspector(); scheduleLivePreview();
    };
  }

  initTheme();
  bindEvents();
  loadCatalogAndProjects();
})();
