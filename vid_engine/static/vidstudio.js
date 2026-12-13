/* Video Studio Frontend: Chat Intake + Storyboard + Live HyperFrames Stage + Multi-Track Timeline */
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
    report: null,
    storyboard: null,
    previewHtml: "",
    centerMode: "stage",
    playerSrc: "live",
    inspTab: "clip",
    sel: { kind: "scene", index: 0 }, // kind: scene | title | audio
    time: 0.15,
    playing: false,
    rafId: null,
    lastTick: 0,
    pxPerSec: 46,
    undoStack: [],
    pendingAnswers: {},
    previewTimer: null,
  };

  async function api(path, opts = {}) {
    const init = { headers: { "Content-Type": "application/json" }, ...opts };
    if (init.body && typeof init.body !== "string") init.body = JSON.stringify(init.body);
    const res = await fetch(path, init);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || (data.errors || []).join("; ") || res.statusText);
    return data;
  }

  function cleanText(s) {
    return String(s || "").replace(/[\u2013\u2014]+/g, " - ").replace(/\s+/g, " ").trim();
  }

  function ensureApproved(spec, str) {
    const t = cleanText(str);
    if (!t) return "";
    spec.onscreen_copy = spec.onscreen_copy || [];
    if (!spec.onscreen_copy.includes(t)) spec.onscreen_copy.push(t);
    return t;
  }

  function totalDuration() {
    if (!S.spec || !Array.isArray(S.spec.scenes)) return 24;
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

  /* ---------------- Theme switcher ---------------- */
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

  /* ---------------- Projects & Samples ---------------- */
  async function loadCatalogAndProjects() {
    S.catalog = await api("/api/video/catalog");
    $("ver").textContent = "v" + (S.catalog.version || "0.1");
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
    $("projTitle").textContent = p.title || "New Video";
    renderChat();

    if (p.version_list && p.version_list.length) {
      await loadVersion(p.version_list[0].id);
    } else {
      S.version = null;
      S.spec = null;
      S.report = null;
      updateTopBadges();
      renderStoryboard();
      renderTimeline();
      renderInspector();
      $("previewFrame").srcdoc = "<body style='background:#080c14;color:#94a3b8;font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;'>Describe your video in the chat panel, then click Build Storyboard & Draft.</body>";
    }
    await refreshProjects();
  }

  async function loadVersion(vid) {
    const v = await api(`/api/video/versions/${vid}`);
    S.version = v;
    S.spec = v.spec;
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

    updateTopBadges();
    renderStoryboard();
    renderTimeline();
    renderInspector();
    setPlayhead(0.15);
  }

  function updateTopBadges() {
    const badge = $("qcBadge");
    if (!S.report) {
      badge.textContent = S.storyboard ? "STORYBOARD READY" : "INTAKE";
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

  /* ---------------- Chat & Conversational Intake ---------------- */
  function renderChat() {
    const box = $("chatScroll");
    box.innerHTML = "";
    const intake = (S.project && S.project.intake) || { messages: [], questions: [], ready: false };
    $("intakeStatus").textContent = intake.ready ? "All 6 slots ready" : `${(intake.missing || []).length || 6} details open`;

    if (!intake.messages || !intake.messages.length) {
      const welcome = document.createElement("div");
      welcome.className = "cmsg assistant";
      welcome.textContent = "Tell me what video you want to make. I will ask back for audience, 剧情 story structure (warm, twist or payoff), style, length, assets and verbatim claims.";
      box.appendChild(welcome);
    } else {
      intake.messages.forEach((m, idx) => {
        const div = document.createElement("div");
        div.className = "cmsg " + (m.role === "user" ? "user" : "assistant");
        const txt = document.createElement("div");
        txt.textContent = m.text;
        div.appendChild(txt);

        if (m.role === "assistant" && idx === intake.messages.length - 1 && Array.isArray(m.questions) && m.questions.length) {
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
              pill.onclick = () => {
                S.pendingAnswers[key] = opt;
                renderChat();
              };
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
    if (res.storyboard) {
      S.storyboard = res.storyboard;
      renderStoryboard();
      updateTopBadges();
    }
    renderChat();
  }

  /* ---------------- Background Job Polling ---------------- */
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
    if ($("chatInput").value.trim() || Object.keys(S.pendingAnswers).length) {
      await sendChat(true);
    }
    const job = await api(`/api/video/projects/${S.project.id}/build`, {
      method: "POST",
      body: { slots: S.pendingAnswers },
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

  /* ---------------- Live Preview Sync (Debounced) ---------------- */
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
        $("previewFrame").srcdoc = res.preview_html;
        setTimeout(() => seekStage(S.time), 80);
        updateTopBadges();
        if (S.inspTab === "qc") renderInspector();
      } catch (err) {
        console.warn("Live preview warning:", err);
      }
    }, 160);
  }

  /* ---------------- Stage Transport & Seeking ---------------- */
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

  function setPlayhead(t) {
    seekStage(t);
  }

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
        if (next >= dur) {
          next = 0;
          S.playing = false;
          $("playBtn").textContent = "Play";
        }
        seekStage(next);
        if (S.playing) S.rafId = requestAnimationFrame(step);
      };
      S.rafId = requestAnimationFrame(step);
    } else if (S.rafId) {
      cancelAnimationFrame(S.rafId);
    }
  }

  /* ---------------- Storyboard & Flow View ---------------- */
  function renderStoryboard() {
    const wrap = $("storyboardContent");
    wrap.innerHTML = "";
    const sb = S.storyboard;
    const scenes = (S.spec && S.spec.scenes) || (sb && sb.beats) || [];
    if (!scenes.length) {
      wrap.innerHTML = "<div class='sb-banner'>No storyboard yet. Answer the intake questions in the left chat panel and click Build Storyboard &amp; Draft.</div>";
      return;
    }
    if (sb) {
      const ban = document.createElement("div");
      ban.className = "sb-banner";
      ban.innerHTML = `<b>剧情 Structure:</b> ${sb.structure || "S1"} (${sb.structure_name || sb.arc || "twist"})<br>` +
        `<b>Cause-Effect Chain:</b> ${sb.cause_chain || ""}<br>` +
        `<b>Planted Twist Clue:</b> ${sb.twist_seed || ""}`;
      wrap.appendChild(ban);
    }
    const grid = document.createElement("div");
    grid.className = "sb-grid";
    let accT = 0;
    scenes.forEach((sc, idx) => {
      const card = document.createElement("div");
      card.className = "sb-card" + (S.sel.kind === "scene" && S.sel.index === idx ? " sel" : "");
      const dur = parseFloat(sc.dur) || 4;
      const startT = accT;
      accT += dur;
      card.innerHTML =
        `<div class="sb-role">${idx + 1}. ${sc.beat || sc.role || "scene"} · ${sc.template || "stage_plate"}</div>` +
        `<div class="sb-head">${sc.headline || (sc.chat && sc.chat.header) || "Scene " + (idx + 1)}</div>` +
        `<div class="sb-meta">${startT.toFixed(1)}s - ${(startT + dur).toFixed(1)}s (${dur.toFixed(1)}s) · Motion: ${sc.motion || "blur_reveal"}</div>` +
        (sc.vo_line ? `<div class="sb-meta">VO: "${sc.vo_line}"</div>` : `<div class="sb-meta">Captions-only beat</div>`);
      card.onclick = () => {
        S.sel = { kind: "scene", index: idx };
        setPlayhead(startT + 0.15);
        renderStoryboard();
        renderTimeline();
        renderInspector();
      };
      grid.appendChild(card);
    });
    wrap.appendChild(grid);
  }

  /* ---------------- Multi-Track Timeline ---------------- */
  function renderTimeline() {
    const ruler = $("tlRuler");
    const lanes = $("tlLanes");
    ruler.innerHTML = "";
    lanes.innerHTML = "";
    if (!S.spec || !Array.isArray(S.spec.scenes)) return;

    const dur = totalDuration();
    const widthPx = Math.max(640, Math.ceil((dur + 2) * S.pxPerSec));
    $("tlCanvas").style.width = `${LANE_LEFT + widthPx}px`;
    ruler.style.width = `${widthPx}px`;

    // BPM beat ticks + 1s ticks
    const bpm = (((S.spec.style || {}).theme || {}).bpm) || 112;
    const beatStep = 60 / Math.max(60, bpm);
    for (let bt = 0; bt <= dur; bt += beatStep) {
      const bdiv = document.createElement("div");
      bdiv.className = "tl-beat-tick";
      bdiv.style.left = `${bt * S.pxPerSec}px`;
      ruler.appendChild(bdiv);
    }
    const secStep = S.pxPerSec < 35 ? 2 : 1;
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
      row.appendChild(lbl);
      row.appendChild(trk);
      lanes.appendChild(row);
      return trk;
    }

    const v1 = makeLane("V1 Scenes");
    const fx = makeLane("FX Motion");
    const t1 = makeLane("T1 Text");
    const cc = makeLane("CC Captions");
    const a1 = makeLane("A1 VO/Music");

    // V1 Scenes + FX Motion
    let cur = 0;
    S.spec.scenes.forEach((sc, idx) => {
      const d = parseFloat(sc.dur) || 3;
      const start = cur;
      cur += d;

      const clip = document.createElement("div");
      const tplCls = sc.template === "chat_conversation" ? " chat" : (sc.template === "end_card" ? " end" : "");
      clip.className = `tl-clip scene${tplCls}` + (S.sel.kind === "scene" && S.sel.index === idx ? " sel" : "");
      clip.style.left = `${start * S.pxPerSec}px`;
      clip.style.width = `${Math.max(24, d * S.pxPerSec - 2)}px`;
      const trnBadge = idx > 0 && sc.transition && sc.transition !== "cut" ? `<span class="trn-chip">${sc.transition}</span>` : "";
      clip.innerHTML = `${trnBadge}<span>${sc.headline || sc.template}</span>`;
      clip.onclick = (ev) => {
        ev.stopPropagation();
        S.sel = { kind: "scene", index: idx };
        setPlayhead(start + 0.15);
        renderTimeline();
        renderInspector();
      };

      // Right-edge duration trim drag
      const trim = document.createElement("div");
      trim.className = "tl-trim";
      trim.onmousedown = (ev) => {
        ev.stopPropagation();
        pushUndo();
        const startX = ev.clientX;
        const origDur = d;
        const onMove = (me) => {
          const deltaS = (me.clientX - startX) / S.pxPerSec;
          sc.dur = Math.round(Math.max(0.8, Math.min(20, origDur + deltaS)) * 10) / 10;
          renderTimeline();
        };
        const onUp = () => {
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
          renderInspector();
          scheduleLivePreview();
        };
        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      };
      clip.appendChild(trim);
      v1.appendChild(clip);

      // FX chip
      const fxClip = document.createElement("div");
      fxClip.className = "tl-clip fx";
      fxClip.style.left = `${start * S.pxPerSec}px`;
      fxClip.style.width = `${Math.max(24, Math.min(d, 1.4) * S.pxPerSec)}px`;
      fxClip.textContent = sc.motion || "blur_reveal";
      fxClip.onclick = () => {
        S.sel = { kind: "scene", index: idx };
        renderTimeline();
        renderInspector();
      };
      fx.appendChild(fxClip);

      // Caption indicator
      if (sc.captions_only || ((S.spec.captions || {}).style !== "none" && sc.vo_line)) {
        const cClip = document.createElement("div");
        cClip.className = "tl-clip cap";
        cClip.style.left = `${(start + 0.1) * S.pxPerSec}px`;
        cClip.style.width = `${Math.max(20, (d - 0.2) * S.pxPerSec)}px`;
        cClip.textContent = sc.captions_only ? `[Chat Captions] ${sc.caption || ""}` : `[${(S.spec.captions || {}).style || "clean"}] ${sc.vo_line}`;
        cc.appendChild(cClip);
      }
    });

    // T1 Text Layers (draggable start + right-edge trim)
    (S.spec.titles || []).forEach((tlObj, tidx) => {
      const at = parseFloat(tlObj.at) || 0;
      const d = parseFloat(tlObj.dur) || 2;
      const bar = document.createElement("div");
      bar.className = "tl-clip title" + (S.sel.kind === "title" && S.sel.index === tidx ? " sel" : "");
      bar.style.left = `${at * S.pxPerSec}px`;
      bar.style.width = `${Math.max(28, d * S.pxPerSec)}px`;
      bar.innerHTML = `<span>${tlObj.text}</span>`;
      bar.onmousedown = (ev) => {
        if (ev.target.classList.contains("tl-trim")) return;
        ev.stopPropagation();
        S.sel = { kind: "title", index: tidx };
        renderTimeline();
        renderInspector();
        pushUndo();
        const sx = ev.clientX;
        const origAt = at;
        let moved = false;
        const onMove = (me) => {
          if (Math.abs(me.clientX - sx) > 3) moved = true;
          if (!moved) return;
          tlObj.at = Math.round(Math.max(0, Math.min(dur - 0.4, origAt + (me.clientX - sx) / S.pxPerSec)) * 10) / 10;
          renderTimeline();
        };
        const onUp = () => {
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
          if (moved) { renderInspector(); scheduleLivePreview(); }
        };
        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      };
      const trim = document.createElement("div");
      trim.className = "tl-trim";
      trim.onmousedown = (ev) => {
        ev.stopPropagation();
        pushUndo();
        const sx = ev.clientX;
        const origD = d;
        const onMove = (me) => {
          tlObj.dur = Math.round(Math.max(0.5, origD + (me.clientX - sx) / S.pxPerSec) * 10) / 10;
          renderTimeline();
        };
        const onUp = () => {
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
          renderInspector();
          scheduleLivePreview();
        };
        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      };
      bar.appendChild(trim);
      t1.appendChild(bar);
    });

    // A1 Audio (VO + Mixkit Music bed)
    const musTrack = ((S.spec.music || {}).track) || "warm-piano";
    const voVoice = ((S.spec.vo || {}).voice) || "bf_emma";
    const aBar = document.createElement("div");
    aBar.className = "tl-clip audio" + (S.sel.kind === "audio" ? " sel" : "");
    aBar.style.left = "0px";
    aBar.style.width = `${dur * S.pxPerSec}px`;
    aBar.textContent = `VO: ${voVoice}  +  Mixkit Bed: ${musTrack} (-16 LUFS ducked)`;
    aBar.onclick = () => {
      S.sel = { kind: "audio", index: 0 };
      S.inspTab = "audio";
      syncInspTabButtons();
      renderTimeline();
      renderInspector();
    };
    a1.appendChild(aBar);

    $("tlPlayhead").style.left = `${LANE_LEFT + S.time * S.pxPerSec}px`;
  }

  /* ---------------- Inspector Panel ---------------- */
  function syncInspTabButtons() {
    document.querySelectorAll("#inspTabs button").forEach((b) => b.classList.toggle("on", b.dataset.itab === S.inspTab));
  }

  function makeSelect(options, current, onChange) {
    const sel = document.createElement("select");
    options.forEach((o) => {
      const opt = document.createElement("option");
      opt.value = o.value;
      opt.textContent = o.label;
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
    wrap.appendChild(lbl);
    wrap.appendChild(control);
    parent.appendChild(wrap);
  }

  function renderInspector() {
    const body = $("inspBody");
    body.innerHTML = "";
    if (!S.spec || !S.catalog) {
      body.innerHTML = "<div style='color:var(--ink-2)'>Build a draft video first to edit clips, text layers, audio and theme.</div>";
      return;
    }

    const motionOpts = S.catalog.motion_presets.map((m) => ({ value: m.id, label: m.label.en }));
    const trnOpts = S.catalog.transitions.map((t) => ({ value: t.id, label: t.label.en }));

    if (S.inspTab === "clip") {
      if (S.sel.kind === "title" && S.spec.titles && S.spec.titles[S.sel.index]) {
        const tl = S.spec.titles[S.sel.index];
        const inp = document.createElement("input");
        inp.type = "text";
        inp.value = tl.text || "";
        inp.onchange = () => {
          pushUndo();
          tl.text = ensureApproved(S.spec, inp.value);
          inp.value = tl.text;
          scheduleLivePreview();
        };
        addField(body, "Text Layer Copy (synced to approved copy)", inp);

        const row = document.createElement("div");
        row.className = "fg-row";
        const atIn = document.createElement("input");
        atIn.type = "number"; atIn.step = "0.1"; atIn.value = tl.at;
        atIn.onchange = () => { pushUndo(); tl.at = Math.max(0, parseFloat(atIn.value) || 0); scheduleLivePreview(); };
        const durIn = document.createElement("input");
        durIn.type = "number"; durIn.step = "0.1"; durIn.value = tl.dur;
        durIn.onchange = () => { pushUndo(); tl.dur = Math.max(0.4, parseFloat(durIn.value) || 1.5); scheduleLivePreview(); };
        addField(row, "Start (s)", atIn);
        addField(row, "Duration (s)", durIn);
        body.appendChild(row);

        const placeOpts = ["neg-space", "top-center", "center", "upper-left", "lower-left"].map((p) => ({ value: p, label: p }));
        addField(body, "Placement", makeSelect(placeOpts, tl.place || "neg-space", (v) => { pushUndo(); tl.place = v; scheduleLivePreview(); }));
        addField(body, "Motion Preset", makeSelect(motionOpts, tl.motion || "scale_slam", (v) => { pushUndo(); tl.motion = v; scheduleLivePreview(); }));
        return;
      }

      const sc = S.spec.scenes[S.sel.index] || S.spec.scenes[0];
      if (!sc) return;

      const tplOpts = S.catalog.scene_templates.map((t) => ({ value: t.id, label: t.label.en }));
      addField(body, `Scene #${S.sel.index + 1} Template`, makeSelect(tplOpts, sc.template, (v) => {
        pushUndo();
        sc.template = v;
        if (v === "chat_conversation" && !sc.chat) {
          sc.captions_only = true;
          sc.chat = {
            device: "phone",
            header: ensureApproved(S.spec, ((S.spec.style || {}).brand || {}).name || "Messages"),
            messages: [
              { sender: "them", text: ensureApproved(S.spec, "Is it ready?") },
              { sender: "me", text: ensureApproved(S.spec, S.spec.onscreen_copy[0] || "Ready now") },
            ],
          };
        }
        renderInspector();
        scheduleLivePreview();
      }));

      const durIn = document.createElement("input");
      durIn.type = "number"; durIn.step = "0.2"; durIn.min = "0.8"; durIn.max = "20"; durIn.value = sc.dur;
      durIn.onchange = () => { pushUndo(); sc.dur = Math.max(0.8, parseFloat(durIn.value) || 3); scheduleLivePreview(); };
      addField(body, "Duration (seconds)", durIn);

      addField(body, "Motion Preset", makeSelect(motionOpts, sc.motion || "blur_reveal", (v) => { pushUndo(); sc.motion = v; scheduleLivePreview(); }));
      addField(body, "Transition In", makeSelect(trnOpts, sc.transition || "cut", (v) => { pushUndo(); sc.transition = v; scheduleLivePreview(); }));

      if (sc.template === "chat_conversation") {
        sc.chat = sc.chat || { device: "phone", header: "Chat", messages: [] };
        addField(body, "Device Frame", makeSelect([{ value: "phone", label: "Phone" }, { value: "laptop", label: "Laptop" }], sc.chat.device || "phone", (v) => {
          pushUndo(); sc.chat.device = v; scheduleLivePreview();
        }));
        const msgWrap = document.createElement("div");
        msgWrap.className = "fg";
        msgWrap.innerHTML = "<label>Chat Messages (Captions-Only Scene)</label>";
        (sc.chat.messages || []).forEach((m, mi) => {
          const r = document.createElement("div");
          r.className = "msg-edit-row";
          const sSel = makeSelect([{ value: "them", label: "Them" }, { value: "me", label: "Me" }], m.sender, (v) => {
            pushUndo(); m.sender = v; scheduleLivePreview();
          });
          const mIn = document.createElement("input");
          mIn.type = "text"; mIn.value = m.text;
          mIn.onchange = () => { pushUndo(); m.text = ensureApproved(S.spec, mIn.value); mIn.value = m.text; scheduleLivePreview(); };
          r.appendChild(sSel);
          r.appendChild(mIn);
          msgWrap.appendChild(r);
        });
        const addM = document.createElement("button");
        addM.className = "tbtn"; addM.textContent = "+ Add Bubble";
        addM.onclick = () => {
          if ((sc.chat.messages || []).length >= 6) return;
          pushUndo();
          sc.chat.messages.push({ sender: "me", text: ensureApproved(S.spec, S.spec.onscreen_copy[0] || "Confirmed") });
          renderInspector();
          scheduleLivePreview();
        };
        msgWrap.appendChild(addM);
        body.appendChild(msgWrap);
      } else {
        const hIn = document.createElement("input");
        hIn.type = "text"; hIn.value = sc.headline || "";
        hIn.onchange = () => { pushUndo(); sc.headline = ensureApproved(S.spec, hIn.value); hIn.value = sc.headline; scheduleLivePreview(); };
        addField(body, "Headline (verbatim approved)", hIn);

        const sIn = document.createElement("input");
        sIn.type = "text"; sIn.value = sc.subline || "";
        sIn.onchange = () => { pushUndo(); sc.subline = sIn.value ? ensureApproved(S.spec, sIn.value) : ""; sIn.value = sc.subline; scheduleLivePreview(); };
        addField(body, "Subline", sIn);
      }
      return;
    }

    if (S.inspTab === "audio") {
      S.spec.vo = S.spec.vo || {};
      S.spec.music = S.spec.music || {};
      S.spec.captions = S.spec.captions || {};

      const voArea = document.createElement("textarea");
      voArea.rows = 4; voArea.value = S.spec.vo.script || "";
      voArea.onchange = () => {
        pushUndo();
        S.spec.vo.script = ensureApproved(S.spec, voArea.value);
        voArea.value = S.spec.vo.script;
        scheduleLivePreview();
      };
      addField(body, "Voiceover Script (Kokoro TTS)", voArea);

      const vOpts = S.catalog.voices.map((v) => ({ value: v.id, label: v.label }));
      addField(body, "Kokoro Voice", makeSelect(vOpts, S.spec.vo.voice || "bf_emma", (v) => {
        pushUndo(); S.spec.vo.voice = v; S.spec.vo.enabled = v !== "none"; scheduleLivePreview();
      }));

      const cOpts = S.catalog.caption_styles.map((c) => ({ value: c.id, label: c.label.en }));
      addField(body, "Caption Style", makeSelect(cOpts, S.spec.captions.style || "clean", (v) => {
        pushUndo(); S.spec.captions.style = v; S.spec.captions.enabled = v !== "none"; scheduleLivePreview();
      }));

      const mOpts = S.catalog.music_tracks.map((m) => ({ value: m.id, label: `${m.title} (${m.id}, ${m.bpm} BPM)` }))
        .concat([{ value: "none", label: "No Music" }]);
      addField(body, "Mixkit Music Bed", makeSelect(mOpts, S.spec.music.track || "warm-piano", (v) => {
        pushUndo(); S.spec.music.track = v; renderTimeline();
      }));

      const volIn = document.createElement("input");
      volIn.type = "range"; volIn.min = "0.05"; volIn.max = "0.6"; volIn.step = "0.02";
      volIn.value = S.spec.music.volume || 0.22;
      volIn.onchange = () => { S.spec.music.volume = parseFloat(volIn.value); };
      addField(body, "Music Bed Level (ducks under VO to -16 LUFS)", volIn);
      return;
    }

    if (S.inspTab === "theme") {
      S.spec.style = S.spec.style || {};
      S.spec.style.theme = S.spec.style.theme || {};
      const th = S.spec.style.theme;

      const pOpts = S.catalog.packs.map((p) => ({ value: p.name, label: `${p.label.en} (${p.name})` }));
      addField(body, "Style Pack", makeSelect(pOpts, S.spec.style.pack || "apple-reveal", (v) => {
        pushUndo();
        const pk = S.catalog.packs.find((x) => x.name === v);
        S.spec.style.pack = v;
        if (pk) {
          Object.assign(th, pk.colors, {
            font_title: pk.fonts.title, font_body: pk.fonts.body, font_caption: pk.fonts.caption,
            bpm: pk.motion.bpm,
          });
        }
        renderInspector();
        scheduleLivePreview();
      }));

      const stOpts = S.catalog.structures.map((s) => ({ value: s.id, label: `${s.id} - ${s.name.en} (${s.arc})` }));
      addField(body, "剧情 Story Structure", makeSelect(stOpts, S.spec.style.structure || "S1", (v) => {
        pushUndo(); S.spec.style.structure = v; scheduleLivePreview();
      }));

      const fontOpts = S.catalog.fonts.map((f) => ({ value: f, label: f }));
      addField(body, "Title Font", makeSelect(fontOpts, th.font_title || "Inter", (v) => { pushUndo(); th.font_title = v; scheduleLivePreview(); }));
      addField(body, "Caption Font", makeSelect(fontOpts, th.font_caption || "Inter", (v) => { pushUndo(); th.font_caption = v; scheduleLivePreview(); }));

      [["bg", "Background"], ["surface", "Card Surface"], ["ink", "Primary Text"], ["accent", "Accent"]].forEach(([ck, label]) => {
        const row = document.createElement("div");
        row.className = "color-row";
        const cIn = document.createElement("input");
        cIn.type = "color"; cIn.value = th[ck] || "#0B0F17";
        const hexLbl = document.createElement("span");
        hexLbl.textContent = cIn.value;
        cIn.onchange = () => {
          pushUndo(); th[ck] = cIn.value.toUpperCase(); hexLbl.textContent = th[ck]; scheduleLivePreview();
        };
        row.appendChild(cIn); row.appendChild(hexLbl);
        addField(body, label, row);
      });

      const bpmIn = document.createElement("input");
      bpmIn.type = "number"; bpmIn.min = "60"; bpmIn.max = "180"; bpmIn.value = th.bpm || 112;
      bpmIn.onchange = () => { pushUndo(); th.bpm = parseInt(bpmIn.value, 10) || 112; scheduleLivePreview(); };
      addField(body, "Beat Tempo (BPM)", bpmIn);

      const copyArea = document.createElement("textarea");
      copyArea.rows = 5;
      copyArea.value = (S.spec.onscreen_copy || []).join("\n");
      copyArea.onchange = () => {
        pushUndo();
        S.spec.onscreen_copy = copyArea.value.split("\n").map(cleanText).filter(Boolean);
        scheduleLivePreview();
      };
      addField(body, "Approved On-Screen Copy (1 verbatim line per row)", copyArea);
      return;
    }

    if (S.inspTab === "qc") {
      const rep = S.report || { ok: true, score: 100, fails: 0, warns: 0, issues: [] };
      const sum = document.createElement("div");
      sum.className = "qc-item " + (rep.ok ? "pass" : "fail");
      sum.innerHTML = `<b>${rep.ok ? "SHIPPABLE" : "BLOCKED BY QC"}</b> · Score ${rep.score}/100 · ${rep.fails} fail(s), ${rep.warns} warn(s)` +
        (rep.renderer ? `<br><span style="color:var(--ink-2)">Renderer: ${rep.renderer} · VO: ${rep.vo_method || "-"} · Aspect: ${rep.aspect || ""}</span>` : "");
      body.appendChild(sum);

      if (!(rep.issues || []).length) {
        const clean = document.createElement("div");
        clean.className = "qc-item";
        clean.textContent = "All gates green: < 15 MB, no secrets/emails/URLs/QR/editor UI/vendor models, zero em/en dashes, all on-screen claims verbatim.";
        body.appendChild(clean);
      } else {
        rep.issues.forEach((iss) => {
          const item = document.createElement("div");
          item.className = `qc-item ${iss.severity}`;
          item.innerHTML = `<b>[${iss.severity.toUpperCase()} · ${iss.rule}]</b> ${iss.msg}` +
            (iss.fix ? `<div style="color:var(--ink-2);margin-top:3px;">Fix: ${iss.fix}</div>` : "");
          body.appendChild(item);
        });
      }

      if (S.version && S.version.has_mp4) {
        const img = document.createElement("img");
        img.className = "contact-thumb";
        img.alt = "Rendered frame contact sheet";
        img.src = `/api/video/versions/${S.version.id}/file/contact.jpg?t=${Date.now()}`;
        body.appendChild(img);
      }
    }
  }

  /* ---------------- Timeline Editing Actions ---------------- */
  function bindEvents() {
    $("newBtn").onclick = () => createProject();
    $("sendChatBtn").onclick = () => sendChat(false);
    $("buildDraftBtn").onclick = () => triggerBuild();
    $("renderBtn").onclick = () => triggerRenderMp4();
    $("chatInput").addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); sendChat(false); }
    });

    document.querySelectorAll("#centerTabs button").forEach((b) => {
      b.onclick = () => {
        S.centerMode = b.dataset.mode;
        document.querySelectorAll("#centerTabs button").forEach((x) => x.classList.toggle("on", x === b));
        $("stageView").classList.toggle("hide", S.centerMode !== "stage");
        $("storyboardView").classList.toggle("hide", S.centerMode !== "storyboard");
        if (S.centerMode === "storyboard") renderStoryboard();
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
          scheduleLivePreview();
        }
      };
    });

    document.querySelectorAll("#inspTabs button").forEach((b) => {
      b.onclick = () => {
        S.inspTab = b.dataset.itab;
        syncInspTabButtons();
        renderInspector();
      };
    });

    $("playBtn").onclick = togglePlay;
    $("stepBackBtn").onclick = () => setPlayhead(S.time - 1 / 30);
    $("stepFwdBtn").onclick = () => setPlayhead(S.time + 1 / 30);
    $("scrubRange").oninput = (ev) => setPlayhead(parseFloat(ev.target.value));
    $("zoomRange").oninput = (ev) => { S.pxPerSec = parseInt(ev.target.value, 10) || 46; renderTimeline(); };

    // Scrub on ruler click/drag
    $("tlRuler").onmousedown = (ev) => {
      const scrubAt = (clientX) => {
        const rect = $("tlRuler").getBoundingClientRect();
        setPlayhead((clientX - rect.left) / S.pxPerSec);
      };
      scrubAt(ev.clientX);
      const mv = (me) => scrubAt(me.clientX);
      const up = () => { window.removeEventListener("mousemove", mv); window.removeEventListener("mouseup", up); };
      window.addEventListener("mousemove", mv);
      window.addEventListener("mouseup", up);
    };

    $("addSceneBtn").onclick = () => {
      if (!S.spec) return;
      pushUndo();
      const line = ensureApproved(S.spec, S.spec.onscreen_copy[0] || "Key moment");
      S.spec.scenes.splice(S.sel.index + 1, 0, {
        id: "s" + Date.now().toString(36),
        beat: "product",
        template: "kinetic_card",
        dur: 3.0,
        motion: "scale_slam",
        transition: "logo_swipe",
        headline: line,
      });
      S.sel = { kind: "scene", index: S.sel.index + 1 };
      renderInspector();
      scheduleLivePreview();
    };

    $("addChatBtn").onclick = () => {
      if (!S.spec) return;
      pushUndo();
      const hdr = ensureApproved(S.spec, ((S.spec.style || {}).brand || {}).name || "Chat");
      const m1 = ensureApproved(S.spec, "Any update on the order?");
      const m2 = ensureApproved(S.spec, S.spec.onscreen_copy[0] || "Ready now");
      S.spec.scenes.splice(S.sel.index + 1, 0, {
        id: "chat" + Date.now().toString(36),
        beat: "warm",
        template: "chat_conversation",
        dur: 4.5,
        motion: "blur_reveal",
        transition: "logo_swipe",
        captions_only: true,
        caption: m2,
        chat: { device: "phone", header: hdr, messages: [{ sender: "them", text: m1 }, { sender: "me", text: m2 }] },
      });
      S.sel = { kind: "scene", index: S.sel.index + 1 };
      renderInspector();
      scheduleLivePreview();
    };

    $("splitSceneBtn").onclick = () => {
      if (!S.spec) return;
      let acc = 0;
      for (let i = 0; i < S.spec.scenes.length; i++) {
        const sc = S.spec.scenes[i];
        const d = parseFloat(sc.dur) || 3;
        if (S.time > acc + 0.6 && S.time < acc + d - 0.6) {
          pushUndo();
          const firstDur = Math.round((S.time - acc) * 10) / 10;
          const remDur = Math.round((d - firstDur) * 10) / 10;
          const clone = JSON.parse(JSON.stringify(sc));
          sc.dur = firstDur;
          clone.id = sc.id + "_b";
          clone.dur = remDur;
          clone.transition = "cut";
          S.spec.scenes.splice(i + 1, 0, clone);
          S.sel = { kind: "scene", index: i + 1 };
          renderInspector();
          scheduleLivePreview();
          break;
        }
        acc += d;
      }
    };

    $("addTitleBtn").onclick = () => {
      if (!S.spec) return;
      pushUndo();
      S.spec.titles = S.spec.titles || [];
      const txt = ensureApproved(S.spec, S.spec.onscreen_copy[0] || "Approved highlight");
      S.spec.titles.push({
        id: "t" + Date.now().toString(36),
        text: txt,
        at: Math.round(S.time * 10) / 10,
        dur: 2.4,
        place: "neg-space",
        motion: "scale_slam",
        size_pct: 0.052,
      });
      S.sel = { kind: "title", index: S.spec.titles.length - 1 };
      S.inspTab = "clip";
      syncInspTabButtons();
      renderInspector();
      scheduleLivePreview();
    };

    $("delItemBtn").onclick = () => {
      if (!S.spec) return;
      if (S.sel.kind === "title" && S.spec.titles && S.spec.titles[S.sel.index]) {
        pushUndo();
        S.spec.titles.splice(S.sel.index, 1);
        S.sel = { kind: "scene", index: 0 };
        renderInspector();
        scheduleLivePreview();
      } else if (S.sel.kind === "scene" && S.spec.scenes.length > 1) {
        pushUndo();
        S.spec.scenes.splice(S.sel.index, 1);
        S.sel.index = Math.max(0, S.sel.index - 1);
        renderInspector();
        scheduleLivePreview();
      }
    };

    $("undoBtn").onclick = () => {
      if (!S.undoStack.length) return;
      S.spec = JSON.parse(S.undoStack.pop());
      renderInspector();
      scheduleLivePreview();
    };
  }

  initTheme();
  bindEvents();
  loadCatalogAndProjects();
})();
