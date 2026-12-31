/* The picture editor (docs/EDITORS.md, "Pictures"). The file is the original; what was done to it is a list (S), and every change is one step on
   that list. The page draws the list on a canvas; edit/image_draw.py draws the same list for the download. Every rule of drawing stands in both,
   with the same names: change both. Places in S are pixels of the picture after mirror, turn and straightening; q in put() is already in canvas pixels. */
"use strict";
edKind("image", (ed, main) => {
  const { h, L, api, toast, svg } = ed;
  const bi = (t) => { const x = String(t || "").split(" | "); return x.length === 2 ? L(x[0], x[1]) : t; };
  const phone = () => innerWidth <= 720, clone = (x) => JSON.parse(JSON.stringify(x)), rid = () => Math.random().toString(36).slice(2, 10).padEnd(8, "0"), clamp = (v, a, b) => Math.min(b, Math.max(a, v));

  // ---------------------------------------------------------------- places (the same as in image_draw.py)
  const mul = (m, n) => [m[0] * n[0] + m[1] * n[3], m[0] * n[1] + m[1] * n[4], m[0] * n[2] + m[1] * n[5] + m[2], m[3] * n[0] + m[4] * n[3], m[3] * n[1] + m[4] * n[4], m[3] * n[2] + m[4] * n[5] + m[5]];
  const inv = (m) => { const d = m[0] * m[4] - m[1] * m[3], a = m[4] / d, b = -m[1] / d, c = -m[3] / d, e = m[0] / d; return [a, b, -(a * m[2] + b * m[5]), c, e, -(c * m[2] + e * m[5])]; };
  const at = (m, x, y) => [m[0] * x + m[1] * y + m[2], m[3] * x + m[4] * y + m[5]];
  const turned = (deg, x = 0, y = 0) => { const c = Math.cos(deg * Math.PI / 180), s = Math.sin(deg * Math.PI / 180); return [c, -s, x, s, c, y]; };
  const stageSize = (s) => (s.turn % 2 ? [s.h, s.w] : [s.w, s.h]);
  const frameOf = (s) => { const [W, H] = stageSize(s); return mul(mul(turned(s.angle + 90 * s.turn, W / 2, H / 2), [s.flip ? -1 : 1, 0, 0, 0, 1, 0]), [1, 0, -s.w / 2, 0, 1, -s.h / 2]); };
  const use = (c, m) => c.transform(m[0], m[3], m[1], m[4], m[2], m[5]);

  // ---------------------------------------------------------------- letters
  const PAD_X = .35, PAD_Y = .2, LINE = 1.35, BASE = .88, NO_START = new Set("，。、；：？！）》」』】〕…,.;:?!)]}%”’·～"), NO_END = new Set("（《「『【〔([{“‘");
  const SPARE = '"Microsoft YaHei", "Noto Sans CJK SC", "PingFang SC", "SimSun", "Segoe UI Symbol", "DejaVu Sans", sans-serif';
  const pen0 = document.createElement("canvas").getContext("2d"), wide = (c) => c.codePointAt(0) >= 0x2e80;
  const family = (id) => { const f = (V ? V.fonts : []).find((x) => x.id === id); return (f && f.id !== "hei" ? `"${f.css}", ` : "") + `"DS Hei", ` + SPARE; };
  const fontOf = (q, size) => `${q.bold ? 700 : 400} ${size}px ${family(q.font)}`;
  const adv = new Map();
  function advance(c, q) { const k = q.font + (q.bold ? "b" : "") + c; let v = adv.get(k); if (v == null) { pen0.font = fontOf(q, 1000); v = pen0.measureText(c).width / 1000; adv.set(k, v); } return v; }
  function letters(s) { const out = []; for (const c of s) { const l = out.length - 1; if (l >= 0 && (/\p{M}/u.test(c) || c === "\u200d" || c === "\ufe0f" || out[l].endsWith("\u200d"))) out[l] += c; else out.push(c); } return out; }
  /** The lines of a text layer from its left top corner, without its turn. */
  function lay(q) {
    const size = q.size, room = q.w ? q.w - 2 * PAD_X * size : 0, lines = [];
    for (const par of q.text.split("\n")) {
      let line = [], x = 0, brk = 0;
      for (const c of letters(par)) {
        const a = advance(c, q) * size;
        if (line.length) { const p = line[line.length - 1][0]; if (p === " " || p === "-" || ((wide(p) || wide(c)) && !NO_START.has(c) && !NO_END.has(p) && c !== " ")) brk = line.length; }
        while (room && line.length && x + a > room + .01 && c !== " ") { const n = brk || line.length; lines.push(line.slice(0, n)); line = line.slice(n); brk = 0; x = line.reduce((t, r) => t + r[1], 0); }
        line.push([c, a]); x += a;
      }
      lines.push(line);
    }
    const out = lines.map((line) => { let x = 0, end = 0; const row = line.map(([c, a]) => { const r = [c, x]; x += a; if (c !== " ") end = x; return r; }); return [row, end]; });
    const W = q.w || Math.max(0, ...out.map((r) => r[1])) + 2 * PAD_X * size, inner = W - 2 * PAD_X * size, shift = { left: 0, center: .5, right: 1 }[q.align];
    return { lines: out.map(([row, w]) => row.filter(([c]) => c.trim()).map(([c, x]) => [c, PAD_X * size + (inner - w) * shift + x])), w: W, h: out.length * LINE * size + 2 * PAD_Y * size };
  }

  // ---------------------------------------------------------------- shapes as points
  function boxOf(q) {
    if (q.kind === "text") { const z = lay(q); return [q.x, q.y, z.w, z.h]; }
    if (q.kind === "arrow" || q.kind === "line") return [Math.min(q.x1, q.x2), Math.min(q.y1, q.y2), Math.abs(q.x2 - q.x1), Math.abs(q.y2 - q.y1)];
    if (q.kind === "num") return [q.x - q.r, q.y - q.r, 2 * q.r, 2 * q.r];
    return [q.x, q.y, q.w, q.h];
  }
  const local = (q, b = boxOf(q)) => mul(turned(q.rot || 0, b[0] + b[2] / 2, b[1] + b[3] / 2), [1, 0, -b[2] / 2, 0, 1, -b[3] / 2]);
  const corners = (q, more = 0) => { const b = boxOf(q), m = local(q, b), [, , w, hh] = b; return [[-more, -more], [w + more, -more], [w + more, hh + more], [-more, hh + more]].map((p) => at(m, ...p)); };
  const bounds = (q) => { const p = corners(q), xs = p.map((a) => a[0]), ys = p.map((a) => a[1]); return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; };
  function arrow(q) {
    const dx = q.x2 - q.x1, dy = q.y2 - q.y1, n = Math.hypot(dx, dy) || 1, w = q.width, head = Math.min(5 * w, n), ux = dx / n, uy = dy / n, half = w / 2, wing = head / 2;
    return [[0, -half], [n - head, -half], [n - head, -wing], [n, 0], [n - head, wing], [n - head, half], [0, half]].map(([a, b]) => [q.x1 + ux * a - uy * b, q.y1 + uy * a + ux * b]);
  }
  function brace(q) {
    const { w, h: hh, side } = q, upright = side === "left" || side === "right", long = upright ? hh : w, deep = upright ? w : hh, r = Math.min(deep / 2, long / 4), pts = [], k = Math.PI / 20;
    for (let i = 0; i < 11; i++) pts.push([deep - deep / 2 * Math.sin(i * k), r - r * Math.cos(i * k)]);
    for (let i = 0; i < 11; i++) pts.push([deep / 2 * Math.cos(i * k), long / 2 - r + r * Math.sin(i * k)]);
    for (const [x, y] of [...pts].reverse()) pts.push([x, long - y]);
    return pts.map(([x, y]) => ({ left: [x, y], right: [w - x, y], top: [y, x], bottom: [y, hh - x] })[side]);
  }
  const roundBox = (w, hh, r) => [[w - r, r, 270], [w - r, hh - r, 0], [r, hh - r, 90], [r, r, 180]].flatMap(([cx, cy, a]) => Array.from({ length: 11 }, (_, i) => { const t = (a + i * 9) * Math.PI / 180; return [cx + r * Math.cos(t), cy + r * Math.sin(t)]; }));
  const rgb = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
  const over = (c) => { const [r, g, b] = rgb(c); return .299 * r + .587 * g + .114 * b > 165 ? "#1F1C18" : "#FFFFFF"; };

  // ---------------------------------------------------------------- light
  const ADJ = ["light", "contrast", "colour", "warm", "sharp"];
  const summed = (adj, look) => { const p = (V.looks[look] || [])[2] || {}, r = { levels: p.levels || [0, 1] }; for (const k of ADJ) r[k] = clamp((adj[k] || 0) + (p[k] || 0), -100, 100); return r; };
  const plain = (a) => !ADJ.some((k) => a[k]) && a.levels[0] === 0 && a.levels[1] === 1;
  function curve(a) {
    const [lo, hi] = a.levels, g = 2 ** (-a.light / 100), c = a.contrast / 100, k = 1 + c * (c > 0 ? .8 : .6), w = a.warm / 100 * .14, out = new Uint8Array(768); let i = 0;
    for (const gain of [1 + w, 1, 1 - w]) for (let v = 0; v < 256; v++) { const x = clamp((v / 255 - lo) / (hi - lo), 0, 1) ** g; out[i++] = Math.floor(clamp(((x - .5) * k + .5) * gain * 255, 0, 255) + .5); }
    return out;
  }
  /** Light, contrast, warmth, colour and sharpness on the pixels of d. long: the longest side of the whole picture in these pixels. */
  function lit(d, w, hh, a, long) {
    const t = curve(a), n = w * hh * 4, s = 1 + a.colour / 100, r0 = .299 * (1 - s), g0 = .587 * (1 - s), b0 = .114 * (1 - s), col = a.colour !== 0;
    for (let i = 0; i < n; i += 4) {
      let r = t[d[i]], g = t[256 + d[i + 1]], b = t[512 + d[i + 2]];
      if (col) { const y = r0 * r + g0 * g + b0 * b; r = y + s * r; g = y + s * g; b = y + s * b; }
      d[i] = r; d[i + 1] = g; d[i + 2] = b;
    }
    if (!a.sharp) return;
    const m = w * hh, y = new Float32Array(m), k = a.sharp / 100 * (a.sharp > 0 ? 1.5 : .8); for (let i = 0, j = 0; j < m; i += 4, j++) y[j] = .299 * d[i] + .587 * d[i + 1] + .114 * d[i + 2];
    const soft = blurred(y, w, hh, Math.max(.5, long / 1400));
    for (let i = 0, j = 0; j < m; i += 4, j++) { const e = (y[j] - soft[j]) * k; d[i] += e; d[i + 1] += e; d[i + 2] += e; }
  }
  /** Pillow's BoxBlur: a square of 2 r + 1, the outermost row counted in part. */
  function blurred(src, w, hh, r) {
    const n = Math.floor(r), f = r - n, size = 2 * r + 1, tmp = new Float32Array(src.length), out = new Float32Array(src.length);
    const run = (a, b, len, lines, step, next) => { for (let l = 0; l < lines; l++) { const o = l * next, p = (i) => a[o + clamp(i, 0, len - 1) * step]; let sum = 0; for (let i = -n; i <= n; i++) sum += p(i); for (let i = 0; i < len; i++) { b[o + i * step] = (sum + f * (p(i - n - 1) + p(i + n + 1))) / size; sum += p(i + n + 1) - p(i - n); } } };
    run(src, tmp, w, hh, 1, w); run(tmp, out, hh, w, w, 1); return out;
  }

  // ---------------------------------------------------------------- pictures: the original and the added ones, each with smaller copies
  const canvas = (w, hh, read) => { const c = document.createElement("canvas"); c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(hh)); c.ctx = c.getContext("2d", { willReadFrequently: !!read }); return c; };
  const store = new Map();
  function picture(url) {
    let p = store.get(url); if (p) return p;
    const img = new Image(); p = { img, ready: false, small: [] }; store.set(url, p); img.src = url;
    p.wait = img.decode().then(() => { p.w = img.naturalWidth; p.h = img.naturalHeight; p.ready = true; paint(); }, () => { p.bad = true; throw new Error(L("图片没有读出来，请刷新一下", "The picture could not be read. Please reload the page")); });
    p.wait.catch(() => {}); return p;
  }
  /** The smallest copy that still has a pixel for every pixel on the screen (k: how large it is drawn). */
  function copyFor(p, k) {
    const long = Math.max(p.w, p.h), need = long * k; let from = p.img, best = p.img;
    for (const m of [3000, 1500, 750]) { if (long < m * 1.3 || need > m) break; let c = p.small.find((x) => x.m === m); if (!c) { const f = m / long; c = canvas(p.w * f, p.h * f); c.m = m; c.ctx.imageSmoothingQuality = "high"; c.ctx.drawImage(from, 0, 0, c.width, c.height); p.small.push(c); } from = best = c; }
    return best;
  }
  const picUrl = (src) => `/api/edit/${ed.id}/image/pic/${src}`;

  // ---------------------------------------------------------------- drawing the list
  const path = (c, pts) => { c.beginPath(); pts.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y))); c.closePath(); };
  const scaled = (q, k, dx, dy) => { const r = { ...q }; for (const a of ["x", "x1", "x2"]) if (a in r) r[a] = (r[a] + dx) * k; for (const a of ["y", "y1", "y2"]) if (a in r) r[a] = (r[a] + dy) * k; for (const a of ["w", "h", "size", "width", "r"]) if (a in r) r[a] *= k; return r; };
  const cells = (w, hh) => { const c = Math.max(Math.min(w, hh) / 3, 1); return [clamp(Math.ceil(w / c - .001), 1, 400), clamp(Math.ceil(hh / c - .001), 1, 400)]; };
  const noise = (i, j, seed) => { let v = (Math.imul(i + 1, 73856093) ^ Math.imul(j + 1, 19349663) ^ Math.imul(seed + 1, 83492791)) >>> 0; v = Math.imul(v ^ (v >>> 13), 1274126177) >>> 0; return ((v ^ (v >>> 16)) >>> 0) % 41 - 20; };
  const softEdge = (q) => Math.max(1, Math.min(q.w, q.h) * .18);

  function drawText(c, q) {
    const z = lay(q); c.save(); use(c, local(q, [q.x, q.y, z.w, z.h]));
    if (q.back) { path(c, roundBox(z.w, z.h, .18 * q.size)); c.fillStyle = q.back; c.fill(); }
    c.font = fontOf(q, q.size); c.textBaseline = "alphabetic"; c.textAlign = "left"; c.lineJoin = "round"; c.miterLimit = 2;
    const each = (f) => z.lines.forEach((row, i) => { const y = PAD_Y * q.size + i * LINE * q.size + (LINE - 1) / 2 * q.size + BASE * q.size; row.forEach(([t, x]) => f(t, x, y)); });
    if (q.edge) { c.strokeStyle = q.edge; c.lineWidth = .12 * q.size; each((t, x, y) => c.strokeText(t, x, y)); }
    c.fillStyle = q.color; each((t, x, y) => c.fillText(t, x, y)); c.restore();
  }
  function drawNum(c, q) {
    const s = String(q.n), size = q.r * (s.length < 2 ? 1.15 : s.length < 3 ? .95 : .72), f = { font: "hei", bold: true };
    for (const [r, col] of [[q.r, "#FFFFFF"], [q.r * .9, q.color]]) { c.beginPath(); c.arc(q.x, q.y, r, 0, 7); c.fillStyle = col; c.fill(); }
    let x = q.x - [...s].reduce((a, t) => a + advance(t, f), 0) * size / 2; c.font = fontOf(f, size); c.textBaseline = "alphabetic"; c.textAlign = "left"; c.fillStyle = over(q.color);
    for (const t of s) { c.fillText(t, x, q.y + .36 * size); x += advance(t, f) * size; }
  }
  const grids = new Map();
  /** What is left of a hidden place: the means of a few large cells of all that lies under it. i: which layer of s it is. */
  function gridOf(s, i) {
    const q = s.layers[i], b = bounds(q), below = s.layers.slice(0, i).filter((o) => { const p = bounds(o); return o.kind === "tone" && o.out || p[0] < b[2] && p[2] > b[0] && p[1] < b[3] && p[3] > b[1]; });
    const ready = picture(`/api/edit/${ed.id}/image/base`).ready && below.every((o) => o.kind !== "pic" || picture(picUrl(o.src)).ready), key = JSON.stringify([q.x, q.y, q.w, q.h, q.rot, q.seed, below, s.flip, s.turn, s.angle, s.crop, s.adj, s.look, ready]);
    let g = grids.get(q.id); if (g && g.key === key) return g;
    const [nx, ny] = cells(q.w, q.h), k = Math.min(1, 8 / Math.min(q.w / nx, q.h / ny)), n = 8;
    const under = canvas((b[2] - b[0]) * k + 4, (b[3] - b[1]) * k + 4), T = { k, x: -b[0] * k + 2, y: -b[1] * k + 2 };
    ground(under.ctx, under.width, under.height, T, s); layersOn(under.ctx, under.width, under.height, T, { ...s, layers: s.layers.slice(0, i) });
    const p = canvas(nx * n, ny * n, true); p.ctx.imageSmoothingQuality = "high"; use(p.ctx, mul([nx * n / q.w, 0, 0, 0, ny * n / q.h, 0], mul(inv(local(q)), [1 / k, 0, -T.x / k, 0, 1 / k, -T.y / k]))); p.ctx.drawImage(under, 0, 0);
    const d = p.ctx.getImageData(0, 0, nx * n, ny * n).data, out = canvas(nx + 2, ny + 2), im = out.ctx.createImageData(nx + 2, ny + 2);
    for (let y = 0; y < ny + 2; y++) for (let x = 0; x < nx + 2; x++) {                   // one more cell round the edge, the same as its neighbour, so nothing fades there
      const cx = clamp(x - 1, 0, nx - 1), cy = clamp(y - 1, 0, ny - 1); let r = 0, gg = 0, bb = 0, a = 0;
      for (let v = 0; v < n; v++) for (let u = 0; u < n; u++) { const o = ((cy * n + v) * nx * n + cx * n + u) * 4, w = d[o + 3]; r += d[o] * w; gg += d[o + 1] * w; bb += d[o + 2] * w; a += w; }
      const o = (y * (nx + 2) + x) * 4, e = noise(cx, cy, q.seed); [r, gg, bb].forEach((v, z) => { im.data[o + z] = (a ? v / a : 160) + e; }); im.data[o + 3] = 255;
    }
    out.ctx.putImageData(im, 0, 0); g = { key, pic: out, nx, ny }; grids.set(q.id, g); return g;
  }
  function drawHide(c, q, s, i) {
    c.save();
    if (!q.rot) { const a = Math.floor(q.x), b = Math.floor(q.y); path(c, [[a, b], [Math.ceil(q.x + q.w), b], [Math.ceil(q.x + q.w), Math.ceil(q.y + q.h)], [a, Math.ceil(q.y + q.h)]]); } else path(c, corners(q, .75));
    if (q.how === "cover") { c.fillStyle = q.color; c.fill(); } else {
      const g = gridOf(s, i), w = q.w / g.nx, hh = q.h / g.ny; c.clip(); use(c, local(q)); c.imageSmoothingEnabled = q.how === "blur"; c.imageSmoothingQuality = "low"; c.drawImage(g.pic, -w, -hh, q.w + 2 * w, q.h + 2 * hh);
    }
    c.restore();
  }
  function drawTone(c, cw, ch, q, long) {
    const p = q.out ? [0, 0, cw, ch] : bounds(q), x0 = Math.max(0, Math.floor(p[0])), y0 = Math.max(0, Math.floor(p[1])), w = Math.min(cw, Math.ceil(p[2])) - x0, hh = Math.min(ch, Math.ceil(p[3])) - y0; if (w < 1 || hh < 1) return;
    const im = c.getImageData(x0, y0, w, hh), d = im.data, was = new Uint8ClampedArray(d), m = inv(local(q)), f = softEdge(q), ease = (v) => { const t = clamp(v / f, 0, 1); return t * t * (3 - 2 * t); }; lit(d, w, hh, summed(q.adj, "none"), long);
    for (let y = 0, o = 0; y < hh; y++) for (let x = 0; x < w; x++, o += 4) {
      const X = x0 + x + .5, Y = y0 + y + .5, lx = m[0] * X + m[1] * Y + m[2], ly = m[3] * X + m[4] * Y + m[5]; let a = ease(Math.min(lx, q.w - lx)) * ease(Math.min(ly, q.h - ly)); if (q.out) a = 1 - a;
      if (a < 1) for (let z = 0; z < 3; z++) d[o + z] = was[o + z] + (d[o + z] - was[o + z]) * a;
    }
    c.putImageData(im, x0, y0);
  }
  /** One layer of s (number i), drawn as q, which is already in canvas pixels. */
  function put(c, cw, ch, q, s, i, long) {
    if (q.kind === "text") return drawText(c, q);
    if (q.kind === "num") return drawNum(c, q);
    if (q.kind === "hide") return drawHide(c, q, s, i);
    if (q.kind === "tone") return drawTone(c, cw, ch, q, long);
    c.save();
    if (q.kind === "shine") { path(c, corners(q)); c.globalCompositeOperation = "multiply"; c.fillStyle = q.color; c.fill(); }
    else if (q.kind === "pic") { const p = picture(picUrl(q.src)); if (p.ready) { use(c, local(q)); c.globalAlpha = q.share; c.imageSmoothingQuality = "high"; c.drawImage(copyFor(p, q.w / p.w), 0, 0, q.w, q.h); } }
    else if (q.kind === "arrow") { path(c, arrow(q)); c.fillStyle = q.color; c.fill(); }
    else {
      c.strokeStyle = c.fillStyle = q.color; c.lineWidth = q.width;
      if (q.kind === "line") { c.beginPath(); c.moveTo(q.x1, q.y1); c.lineTo(q.x2, q.y2); c.stroke(); }
      else {
        use(c, local(q)); c.beginPath();
        if (q.kind === "bracket") { c.lineJoin = "round"; brace(q).forEach(([x, y], j) => (j ? c.lineTo(x, y) : c.moveTo(x, y))); } else if (q.kind === "box") c.rect(0, 0, q.w, q.h); else c.ellipse(q.w / 2, q.h / 2, q.w / 2, q.h / 2, 0, 0, 7);
        if (q.fill) { c.globalAlpha = .22; c.fill(); c.globalAlpha = 1; } c.stroke();
      }
    }
    c.restore();
  }
  /** The picture itself. T: canvas pixel = k times picture pixel plus x, y. */
  function ground(c, cw, ch, T, s, o) {
    const p = picture(`/api/edit/${ed.id}/image/base`); if (!p.ready) return;
    const [x, y, w, hh] = s.crop, X0 = T.x + x * T.k, Y0 = T.y + y * T.k, X1 = X0 + w * T.k, Y1 = Y0 + hh * T.k;
    c.save(); c.beginPath(); c.rect(X0, Y0, X1 - X0, Y1 - Y0); c.clip();
    const a = summed(s.adj, s.look), src = o && o.quick && !plain(a) ? quickCopy(p, a) : copyFor(p, T.k * p.w / s.w); use(c, mul([T.k, 0, T.x, 0, T.k, T.y], frameOf(s))); c.imageSmoothingQuality = "high"; c.drawImage(src, 0, 0, s.w, s.h); c.restore();
    if (plain(a) || o && o.quick) return;
    const l = clamp(Math.floor(X0), 0, cw), t = clamp(Math.floor(Y0), 0, ch), r = clamp(Math.ceil(X1), 0, cw), b = clamp(Math.ceil(Y1), 0, ch); if (r <= l || b <= t) return;
    const im = c.getImageData(l, t, r - l, b - t); lit(im.data, r - l, b - t, a, Math.max(w, hh) * T.k); c.putImageData(im, l, t);
  }
  let quick = null;                                                      // the whole picture, small, with its light: shown while it moves under the finger
  function quickCopy(p, a) { const key = JSON.stringify(a); if (!quick || quick.key !== key) { const f = Math.min(1, 1500 / Math.max(p.w, p.h)), c = canvas(p.w * f, p.h * f, true); c.ctx.drawImage(copyFor(p, f), 0, 0, c.width, c.height); const im = c.ctx.getImageData(0, 0, c.width, c.height); lit(im.data, c.width, c.height, a, Math.max(c.width, c.height)); c.ctx.putImageData(im, 0, 0); c.key = key; quick = c; } return quick; }
  function layersOn(c, cw, ch, T, s, o) {
    const [x, y, w, hh] = s.crop; c.save(); c.beginPath(); c.rect(T.x + x * T.k, T.y + y * T.k, w * T.k, hh * T.k); c.clip();
    s.layers.forEach((q, i) => { if (!(o && o.skip && o.skip === q.id)) put(c, cw, ch, scaled(q, T.k, T.x / T.k, T.y / T.k), s, i, Math.max(w, hh) * T.k); }); c.restore();
  }
  /** The finished picture as the page draws it, for a test and for the small looks. k: size of a picture pixel, 0 for the size of the download. */
  function shot(k, s = S) { k = k || Math.max(...outSize()) / Math.max(s.crop[2], s.crop[3]); const c = canvas(s.crop[2] * k, s.crop[3] * k, true), T = { k, x: -s.crop[0] * k, y: -s.crop[1] * k }; ground(c.ctx, c.width, c.height, T, s); layersOn(c.ctx, c.width, c.height, T, s); return c; }

  // ---------------------------------------------------------------- the page
  let V = null, S = null, view = { k: 1, x: 0, y: 0 }, fitted = true, tool = "select", sel = [], crop = null, ghost = null, edit = null, hold = false, area = null, dead = false, moving = false, lines = [], drag = null, space = false, trial = null;
  const pen = { color: "#C8102E", ink: "#FFFFFF", width: 6, fill: false, shine: "#FFE24A", how: "mosaic", side: "left", font: "hei", size: 40, bold: true, align: "left", back: "#C8102E", edge: "", ...(() => { try { return JSON.parse(localStorage.getItem("ds-image-pen")) || {}; } catch (e) { return {}; } })() };
  const keepPen = () => { try { localStorage.setItem("ds-image-pen", JSON.stringify(pen)); } catch (e) { /* private window */ } };
  const cv = canvas(10, 10), ov = canvas(10, 10); cv.className = "im-cv"; ov.className = "im-ov"; let gc = null, gkey = "";
  const stage = h("div", { class: "im-stage", tabindex: "0", role: "application", "aria-label": L("图片。Tab 键选图上的东西，方向键移动", "The picture. Tab selects what is on it, the arrow keys move it") }, cv, ov), live = h("div", { class: "im-live", "aria-live": "polite" });
  const rail = h("div", { class: "im-rail", role: "toolbar", "aria-label": L("工具", "Tools") }), opt = h("div", { class: "im-opt", role: "toolbar", "aria-label": L("选项", "Options") }), foot = h("div", { class: "im-foot" });
  main.replaceChildren(h("div", { class: "im-app" }, rail, opt, stage, foot, live));
  const unit = () => Math.max(S.crop[2], S.crop[3]) / 1000;                                   // widths and letters are chosen in thousandths of the picture, so they look alike on a screenshot and on a large photo
  const cur = () => trial || (crop ? { ...S, ...crop, layers: crop.layers } : S), byId = (id) => S.layers.find((q) => q.id === id), picked = () => sel.map(byId).filter(Boolean);
  const say = (t) => { live.textContent = t; };

  let asked = 0; const paint = () => { if (!asked && !dead) asked = requestAnimationFrame(() => { asked = 0; if (S && V && !dead) draw(); }); };
  const dpr = () => Math.min(devicePixelRatio || 1, 2);
  function draw() {
    const d = dpr(), W = Math.round(stage.clientWidth * d), H = Math.round(stage.clientHeight * d), open = !!crop, s = open ? { ...cur(), crop: wholeOf(cur()) } : cur(), T = { k: view.k * d, x: view.x * d, y: view.y * d }; if (W < 2 || H < 2) return;
    for (const c of [cv, ov]) if (c.width !== W || c.height !== H) { c.width = W; c.height = H; }
    const c = cv.ctx, [x, y, w, hh] = s.crop, X = T.x + x * T.k, Y = T.y + y * T.k;
    c.clearRect(0, 0, W, H);
    if (!open) { c.save(); c.shadowColor = "rgba(31,28,24,.22)"; c.shadowBlur = 14 * d; c.fillStyle = "#fff"; c.fillRect(X, Y, w * T.k, hh * T.k); c.restore(); if (seeThrough) { c.save(); c.beginPath(); c.rect(X, Y, w * T.k, hh * T.k); c.clip(); c.fillStyle = squares(c, d); c.fillRect(Math.max(0, X), Math.max(0, Y), Math.min(W, w * T.k), Math.min(H, hh * T.k)); c.restore(); } }
    const lookOf = summed(s.adj, s.look), pix = !plain(lookOf) && !hold, slow = pix && moving && W * H > 6e5, key = JSON.stringify([W, H, T, s.flip, s.turn, s.angle, s.crop, hold || [s.adj, s.look], slow, picture(`/api/edit/${ed.id}/image/base`).ready]);
    if (key !== gkey || !gc) { if (!gc || gc.width !== W || gc.height !== H || gc.read !== pix) { gc = canvas(W, H, pix); gc.read = pix; } else gc.ctx.clearRect(0, 0, W, H); ground(gc.ctx, W, H, T, hold ? { ...s, adj: {}, look: "none" } : s, { quick: slow }); gkey = key; }
    c.drawImage(gc, 0, 0); if (!hold) layersOn(c, W, H, T, s, { skip: edit && !edit.neu ? edit.q.id : null });
    marks(d); placeEdit();
  }
  let pattern = null; const squares = (c, d) => { if (!pattern) { const p = canvas(16, 16); p.ctx.fillStyle = "#fff"; p.ctx.fillRect(0, 0, 16, 16); p.ctx.fillStyle = "#e4e0d8"; p.ctx.fillRect(0, 0, 8, 8); p.ctx.fillRect(8, 8, 8, 8); pattern = c.createPattern(p, "repeat"); } return pattern; };
  let seeThrough = false; const settle = () => { clearTimeout(settle.t); settle.t = setTimeout(() => { moving = false; paint(); }, 140); };
  /** The place the whole picture takes when it is turned a little: what crop mode shows. */
  function wholeOf(s) { const m = frameOf(s), p = [[0, 0], [s.w, 0], [s.w, s.h], [0, s.h]].map((q) => at(m, ...q)), xs = p.map((q) => q[0]), ys = p.map((q) => q[1]), x = Math.min(...xs), y = Math.min(...ys); return [x, y, Math.max(...xs) - x, Math.max(...ys) - y]; }

  // ---------------------------------------------------------------- what stands over the picture: handles, lines, the frame of a cut
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim() || "#C15F3C";
  const toScreen = (p) => [p[0] * view.k + view.x, p[1] * view.k + view.y], toPic = (p) => [(p[0] - view.x) / view.k, (p[1] - view.y) / view.k];
  const far = () => (phone() || coarse ? 26 : 22); let coarse = false;
  /** The places to take hold of one layer: [name, x, y] on the screen. */
  function grips(q) {
    if (q.kind === "arrow" || q.kind === "line") return [["p1", ...toScreen([q.x1, q.y1])], ["p2", ...toScreen([q.x2, q.y2])]];
    if (q.kind === "num") return [["r", ...toScreen([q.x + q.r * .75, q.y + q.r * .75])]];
    const b = boxOf(q), m = local(q, b), w = b[2], hh = b[3], S2 = (x, y) => toScreen(at(m, x, y)), big = w * view.k > (coarse ? 130 : 56), tall = hh * view.k > (coarse ? 130 : 56), out = [];
    out.push(["nw", ...S2(0, 0)], ["ne", ...S2(w, 0)], ["se", ...S2(w, hh)], ["sw", ...S2(0, hh)]); if (tall || q.kind === "text") out.push(["e", ...S2(w, hh / 2)], ["w", ...S2(0, hh / 2)]); if (big && q.kind !== "text") out.push(["n", ...S2(w / 2, 0)], ["s", ...S2(w / 2, hh)]);
    out.push(["rot", ...S2(w / 2, -far() / view.k)]); return out;
  }
  function marks(d) {
    const c = ov.ctx, A = css("--accent"); c.setTransform(1, 0, 0, 1, 0, 0); c.clearRect(0, 0, ov.width, ov.height); c.setTransform(d, 0, 0, d, 0, 0); if (hold) return;
    const poly = (pts, col, w) => { path(c, pts); c.strokeStyle = "rgba(255,255,255,.85)"; c.lineWidth = w + 2; c.stroke(); c.strokeStyle = col; c.lineWidth = w; c.stroke(); };
    if (crop) {
      const [x, y, w, hh] = crop.crop, [X, Y] = toScreen([x, y]), W = w * view.k, H = hh * view.k, sw = stage.clientWidth, sh = stage.clientHeight;
      c.fillStyle = "rgba(20,18,15,.58)"; c.beginPath(); c.rect(0, 0, sw, sh); c.rect(X, Y, W, H); c.fill("evenodd"); c.strokeStyle = "rgba(255,255,255,.55)"; c.lineWidth = 1; c.beginPath();
      for (let i = 1; i < 3; i++) { c.moveTo(X + W * i / 3, Y); c.lineTo(X + W * i / 3, Y + H); c.moveTo(X, Y + H * i / 3); c.lineTo(X + W, Y + H * i / 3); } c.stroke(); c.strokeStyle = "#fff"; c.lineWidth = 1.5; c.strokeRect(X, Y, W, H);
      c.lineWidth = 4; c.lineCap = "round"; c.beginPath(); const n = Math.min(20, W / 3, H / 3); for (const [cx, cy, sx, sy] of [[X, Y, 1, 1], [X + W, Y, -1, 1], [X + W, Y + H, -1, -1], [X, Y + H, 1, -1]]) { c.moveTo(cx + sx * n, cy); c.lineTo(cx, cy); c.lineTo(cx, cy + sy * n); } for (const [a, b, e, f] of [[X + W / 2 - n / 2, Y, X + W / 2 + n / 2, Y], [X + W / 2 - n / 2, Y + H, X + W / 2 + n / 2, Y + H], [X, Y + H / 2 - n / 2, X, Y + H / 2 + n / 2], [X + W, Y + H / 2 - n / 2, X + W, Y + H / 2 + n / 2]]) { c.moveTo(a, b); c.lineTo(e, f); } c.stroke(); c.lineCap = "butt"; return;
    }
    if (area) { const [x, y] = toScreen([area[0], area[1]]); c.setLineDash([6, 4]); poly([[x, y], [x + area[2] * view.k, y], [x + area[2] * view.k, y + area[3] * view.k], [x, y + area[3] * view.k]], A, 1.5); c.setLineDash([]); }
    if (trial) return;
    if (ghost) { const T = { k: view.k, x: view.x / view.k, y: view.y / view.k }; if (ghost.kind === "text") poly(corners(scaled({ ...ghost, kind: "box" }, T.k, T.x, T.y)), A, 1.5); else if (ghost.kind === "hide" || ghost.kind === "tone") poly(corners(scaled({ ...ghost, kind: "box" }, T.k, T.x, T.y)), A, 1.5); else put(c, ov.width, ov.height, scaled(ghost, T.k, T.x, T.y), S, 0, 1000); }
    if (edit) return;
    for (const q of picked()) if (q.kind !== "arrow" && q.kind !== "line") poly(corners(q).map(toScreen), A, 1.5);
    const one = picked(); if (one.length === 1 && !(drag && drag.moved && drag.what === "move")) {
      const g = grips(one[0]), rot = g.find((x) => x[0] === "rot"); if (rot) { const b = boxOf(one[0]), t = toScreen(at(local(one[0], b), b[2] / 2, 0)); c.strokeStyle = A; c.lineWidth = 1.5; c.beginPath(); c.moveTo(...t); c.lineTo(rot[1], rot[2]); c.stroke(); }
      const r = coarse ? 8 : 5.5; for (const [n, x, y] of g) { c.beginPath(); if (n === "rot" || n[0] === "p" || n === "r") c.arc(x, y, r, 0, 7); else c.rect(x - r + .5, y - r + .5, 2 * r - 1, 2 * r - 1); c.fillStyle = n === "rot" ? A : "#fff"; c.fill(); c.strokeStyle = A; c.lineWidth = 1.5; c.stroke(); }
    }
    c.strokeStyle = "#E5007E"; c.lineWidth = 1; for (const [v, p] of lines) { c.beginPath(); if (v === "x") { const X = p * view.k + view.x; c.moveTo(X, 0); c.lineTo(X, stage.clientHeight); } else { const Y = p * view.k + view.y; c.moveTo(0, Y); c.lineTo(stage.clientWidth, Y); } c.stroke(); }
    if (drag && drag.tip) { c.font = "12px Inter, sans-serif"; const w = c.measureText(drag.tip).width + 14; c.fillStyle = "#1F1C18"; const x = clamp(drag.at[0] + 14, 4, stage.clientWidth - w - 4), y = clamp(drag.at[1] + 18, 4, stage.clientHeight - 26); c.beginPath(); c.roundRect(x, y, w, 22, 5); c.fill(); c.fillStyle = "#fff"; c.textBaseline = "middle"; c.fillText(drag.tip, x + 7, y + 11.5); }
  }

  // ---------------------------------------------------------------- how large it is shown
  const shownBox = () => (crop ? wholeOf(cur()) : cur().crop);
  function fit() { const [x, y, w, hh] = shownBox(), m = phone() ? 12 : crop ? 36 : 28, W = stage.clientWidth, H = stage.clientHeight, k = Math.max(.005, Math.min((W - 2 * m) / w, (H - 2 * m) / hh, crop ? 1e9 : Math.max(1, 480 / Math.max(w, hh)))); view = { k, x: (W - w * k) / 2 - x * k, y: (H - hh * k) / 2 - y * k }; fitted = true; footer(); paint(); }
  function zoom(k, px, py) { const lo = Math.min(.05, view.k), [x, y, w, hh] = shownBox(); k = clamp(k, Math.min(lo, 40 / Math.max(w, hh)), 32); const X = px == null ? stage.clientWidth / 2 : px, Y = py == null ? stage.clientHeight / 2 : py, p = toPic([X, Y]); view = { k, x: X - p[0] * k, y: Y - p[1] * k }; fitted = false; inside(); moving = true; settle(); footer(); paint(); }
  /** The picture can be pushed about but never lost out of sight. */
  function inside() { const [x, y, w, hh] = shownBox(), W = stage.clientWidth, H = stage.clientHeight, e = 60, a = view.x + x * view.k, b = view.y + y * view.k; view.x += clamp(a, e - w * view.k, W - e) - a; view.y += clamp(b, e - hh * view.k, H - e) - b; }
  const outSize = () => { const s = cur(), w = s.crop[2], hh = s.crop[3], long = s.long || Math.max(Math.round(w), Math.round(hh)), k = long / Math.max(w, hh); return [Math.max(1, Math.round(w * k)), Math.max(1, Math.round(hh * k))]; };

  // ---------------------------------------------------------------- the file
  const send = (step, by) => { soon(); return ed.step(step, { quiet: true, by }).then(() => true, () => false); };
  let later = 0; function soon() { clearTimeout(later); later = setTimeout(async () => { if (dead) return; if (ed.busy || drag || edit || crop || nudge) return soon(); const at_ = ed.m.now, v = await ed.view().catch(() => null); if (!v || dead) return; if (ed.busy || drag || edit || crop || nudge || ed.m.now !== at_) return soon(); take(v); }, 500); }
  function take(v) { V = v; S = v.state; sel = sel.filter(byId); if (!ed.busy) panel && panel.again && panel.again(); options(); footer(); paint(); }
  async function refresh() {
    const old = S && JSON.stringify([S.crop, S.turn]); const v = await ed.view(); if (dead) return; crop = null; trial = null; clearTimeout(nudge); nudge = 0; if (edit) closeEdit(false); if (tool === "crop") tool = "select"; take(v); railOn();
    const p = picture(`/api/edit/${ed.id}/image/base`); if (!p.ready) { await Promise.all([p.wait, faces]); if (dead) return; adv.clear(); seeThrough = v.info.format !== "JPEG" && hasHoles(p); fit(); } else if (fitted || JSON.stringify([S.crop, S.turn]) !== old) fit();
  }
  function hasHoles(p) { const c = canvas(64, 64, true); c.ctx.drawImage(p.img, 0, 0, 64, 64); const d = c.ctx.getImageData(0, 0, 64, 64).data; for (let i = 3; i < d.length; i += 4) if (d[i] < 250) return true; return false; }
  const faces = Promise.all([["DS Hei", "hei"], ["DS Song", "song"]].map(([n, u]) => [...document.fonts].some((f) => f.family.replace(/"/g, "") === n) ? null : new FontFace(n, `url(/api/edit-image/font/${u})`, { weight: "100 900" }).load().then((f) => document.fonts.add(f)))).then(() => { adv.clear(); paint(); }, () => toast(L("字体没有装上，文字的样子可能和下载的不一样", "The letters did not load: text may look different in the download"), true));

  function add(q, o) { q = { id: rid(), ...q }; S.layers.push(q); sel = [q.id]; send({ do: "add", layer: q }, o && o.by); options(); paint(); say(L("已加上", "Added")); return q; }
  function change(map) { const sets = {}; for (const [id, v] of Object.entries(map)) { const q = byId(id); if (!q) continue; Object.assign(q, v); sets[id] = v; } if (Object.keys(sets).length) send({ do: "set", sets }); options(); paint(); }
  function remove(ids = sel) { if (!ids.length) return; S.layers = S.layers.filter((q) => !ids.includes(q.id)); send({ do: "del", ids }); sel = []; options(); paint(); say(L("已删除", "Deleted")); }
  const shiftOf = (q, dx, dy) => (q.kind === "arrow" || q.kind === "line" ? { x1: q.x1 + dx, y1: q.y1 + dy, x2: q.x2 + dx, y2: q.y2 + dy } : { x: q.x + dx, y: q.y + dy });
  function paste(qs, dx, dy) { const got = qs.map((q) => ({ ...clone(q), ...shiftOf(q, dx, dy), id: rid() })); if (!got.length) return; S.layers.push(...got); sel = got.map((q) => q.id); send(got.length === 1 ? { do: "add", layer: got[0] } : { do: "many", steps: got.map((q) => ({ do: "add", layer: q })) }); options(); paint(); }
  const twice = () => { const d = 24 / view.k; paste(picked(), d, d); };
  function order(way) { const ids = sel, rest = S.layers.filter((q) => !ids.includes(q.id)), i = S.layers.findIndex((q) => ids.includes(q.id)), to = { front: rest.length, back: 0, up: i + 1, down: i - 1 }[way]; if (to < 0 || to > rest.length) return; S.layers = [...rest.slice(0, to), ...picked(), ...rest.slice(to)]; send({ do: "order", ids, to }); options(); paint(); }
  function align(way) {
    const qs = picked(), box = qs.map(bounds), all = qs.length > 1 ? [Math.min(...box.map((b) => b[0])), Math.min(...box.map((b) => b[1])), Math.max(...box.map((b) => b[2])), Math.max(...box.map((b) => b[3]))] : [S.crop[0], S.crop[1], S.crop[0] + S.crop[2], S.crop[1] + S.crop[3]], map = {};
    qs.forEach((q, i) => { const b = box[i], d = { left: [all[0] - b[0], 0], center: [(all[0] + all[2] - b[0] - b[2]) / 2, 0], right: [all[2] - b[2], 0], top: [0, all[1] - b[1]], middle: [0, (all[1] + all[3] - b[1] - b[3]) / 2], bottom: [0, all[3] - b[3]] }[way]; map[q.id] = shiftOf(q, ...d); }); change(map);
  }
  let nudge = 0, nudged = null; function push(dx, dy) { if (!nudged) nudged = true; for (const q of picked()) Object.assign(q, shiftOf(q, dx, dy)); clearTimeout(nudge); nudge = setTimeout(endNudge, 600); paint(); }
  function endNudge() { clearTimeout(nudge); nudge = 0; if (!nudged) return; nudged = null; const map = {}; for (const q of picked()) map[q.id] = shiftOf(q, 0, 0); change(map); }
  /** What is not sent yet goes first: a cut that is still open, a text that is still being typed, a few taps on an arrow key. */
  function flush() { endNudge(); if (edit) closeEdit(true); if (crop) endCrop(true); }

  // ---------------------------------------------------------------- cutting and turning
  const held = (s, c) => { const m = inv(frameOf(s)), [x, y, w, hh] = c; return [[x, y], [x + w, y], [x + w, y + hh], [x, y + hh]].every((p) => { const [a, b] = at(m, ...p); return a >= -.5 && b >= -.5 && a <= s.w + .5 && b <= s.h + .5; }); };
  function fitCrop(s, c) {
    let [x, y, w, hh] = c; const [W, H] = stageSize(s);
    if (!s.angle) { w = Math.min(W, w); hh = Math.min(H, hh); return [clamp(x, 0, W - w), clamp(y, 0, H - hh), w, hh]; }
    if (held(s, c)) return c; let cx = x + w / 2, cy = y + hh / 2; if (!held(s, [cx, cy, 0, 0])) { cx = W / 2; cy = H / 2; } let lo = 0, hi = 1; for (let i = 0; i < 24; i++) { const k = (lo + hi) / 2; if (held(s, [cx - w * k / 2, cy - hh * k / 2, w * k, hh * k])) lo = k; else hi = k; }
    return [cx - w * lo / 2, cy - hh * lo / 2, w * lo, hh * lo];
  }
  /** A layer after the frame changed: it stays on the thing it marks; words, numbers and pictures stay upright (image.py, moved). */
  function moved(q, m) {
    const r = { ...q }; if (q.kind === "arrow" || q.kind === "line") { [r.x1, r.y1] = at(m, q.x1, q.y1); [r.x2, r.y2] = at(m, q.x2, q.y2); return r; } if (q.kind === "num") { [r.x, r.y] = at(m, q.x, q.y); return r; }
    let [x, y, w, hh] = boxOf(q); const [cx, cy] = at(m, x + w / 2, y + hh / 2);
    if (q.kind !== "text" && q.kind !== "pic") {
      const a = (q.rot || 0) * Math.PI / 180, mirror = m[0] * m[4] - m[1] * m[3] < 0; let rot = Math.atan2(m[3] * Math.cos(a) + m[4] * Math.sin(a), m[0] * Math.cos(a) + m[1] * Math.sin(a)) * 180 / Math.PI; const t = Math.round(rot / 90); rot -= 90 * t; if (t % 2) [w, hh] = [hh, w];
      if (q.kind === "bracket") { const ring = ["top", "right", "bottom", "left"], i = ring.indexOf(q.side); r.side = ring[((mirror && i % 2 === 0 ? 2 - i : i) + t + 8) % 4]; } r.w = w; r.h = hh; r.rot = rot;
    }
    r.x = cx - w / 2; r.y = cy - hh / 2; return r;
  }
  function startCrop() { sel = []; crop = { flip: S.flip, turn: S.turn, angle: S.angle, crop: [...S.crop], layers: S.layers, wish: [...S.crop], ratio: 0, name: "free", from: { flip: S.flip, turn: S.turn, angle: S.angle, crop: [...S.crop], layers: S.layers } }; fit(); options(); }
  function reframe(next) {
    const was = frameOf(cur()); reframeQuiet(next); const m = mul(frameOf(cur()), inv(was)), [x, y, w, hh] = crop.wish, [cx, cy] = at(m, x + w / 2, y + hh / 2), side = Math.abs(m[0]) < Math.abs(m[1]), a = side ? hh : w, b = side ? w : hh;
    crop.wish = [cx - a / 2, cy - b / 2, a, b]; if (side && crop.ratio) { crop.ratio = 1 / crop.ratio; crop.name = { "4:3": "3:4", "3:4": "4:3", A4: "A4-wide", "A4-wide": "A4", "1:1": "1:1", same: "same" }[crop.name] || ""; } crop.crop = fitCrop(cur(), crop.wish); fit(); options();
  }
  function setRatio(name, r) { crop.name = name; crop.ratio = r; if (r) { const s = cur(), [W, H] = stageSize(s), [x, y, w, hh] = crop.crop, cx = x + w / 2, cy = y + hh / 2; let a = Math.max(w, hh * r), b = a / r; const k = Math.min(1, W / a, H / b); a *= k; b *= k; crop.wish = [clamp(cx - a / 2, 0, Math.max(0, W - a)), clamp(cy - b / 2, 0, Math.max(0, H - b)), a, b]; crop.crop = fitCrop(s, crop.wish); } options(); footer(); paint(); }
  function endCrop(ok) {
    const c = crop; if (!c) return; crop = null; if (tool === "crop") tool = "select"; const f = c.from, same = f.flip === c.flip && f.turn === c.turn && f.angle === c.angle && f.crop.every((v, i) => Math.abs(v - c.crop[i]) < .5);
    if (ok && !same) { const box = c.angle ? c.crop : c.crop.map(Math.round); Object.assign(S, { flip: c.flip, turn: c.turn, angle: c.angle, crop: box, layers: c.layers }); send({ do: "frame", flip: c.flip, turn: c.turn, angle: c.angle, crop: box }); }
    railOn(); options(); fit();
  }
  function dragCrop(p) {
    const d = drag, s = cur(), dx = p[0] - d.p[0], dy = p[1] - d.p[1], [x, y, w, hh] = d.crop, least = Math.max(8 / view.k, 4), g = d.grip, r = crop.ratio; let c;
    const reach = (from, to) => { if (held(s, to)) return to; let lo = 0, hi = 1; for (let i = 0; i < 18; i++) { const k = (lo + hi) / 2; if (held(s, from.map((v, j) => v + (to[j] - v) * k))) lo = k; else hi = k; } return from.map((v, j) => v + (to[j] - v) * lo); };
    if (g === "move") { c = reach(crop.crop, [x + dx, crop.crop[1], w, hh]); c = reach(c, [c[0], y + dy, w, hh]); } else {
      let x0 = x, y0 = y, x1 = x + w, y1 = y + hh; if (/w/.test(g)) x0 = Math.min(x0 + dx, x1 - least); if (/e/.test(g)) x1 = Math.max(x1 + dx, x0 + least); if (/n/.test(g)) y0 = Math.min(y0 + dy, y1 - least); if (/s/.test(g)) y1 = Math.max(y1 + dy, y0 + least);
      if (r) { let a = x1 - x0, b = y1 - y0; if (g === "n" || g === "s") a = b * r; else if (g === "e" || g === "w") b = a / r; else if (a / b > r) b = a / r; else a = b * r; if (/w/.test(g)) x0 = x1 - a; else if (/e/.test(g)) x1 = x0 + a; else { x0 = x + w / 2 - a / 2; x1 = x0 + a; } if (/n/.test(g)) y0 = y1 - b; else if (/s/.test(g)) y1 = y0 + b; else { y0 = y + hh / 2 - b / 2; y1 = y0 + b; } c = reach(crop.crop, [x0, y0, x1 - x0, y1 - y0]); }
      else { c = reach(crop.crop, [x0, crop.crop[1], x1 - x0, crop.crop[3]]); c = reach(c, [c[0], y0, c[2], y1 - y0]); }
    }
    crop.crop = c; crop.wish = [...c]; drag.tip = `${Math.round(c[2])} × ${Math.round(c[3])}`; footer();
  }

  // ---------------------------------------------------------------- the pointer
  const pos = (e) => { const r = stage.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  const near = (a, b, r) => Math.hypot(a[0] - b[0], a[1] - b[1]) <= r;
  const toLine = (p, a, b) => { const dx = b[0] - a[0], dy = b[1] - a[1], t = clamp(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy || 1), 0, 1); return Math.hypot(p[0] - a[0] - dx * t, p[1] - a[1] - dy * t); };
  function gripAt(p) { const one = picked(); if (one.length !== 1 || edit) return null; const r = coarse ? 22 : 10, all = grips(one[0]).filter((g) => near(p, [g[1], g[2]], r)); all.sort((a, b) => Math.hypot(a[1] - p[0], a[2] - p[1]) - Math.hypot(b[1] - p[0], b[2] - p[1])); return all[0] ? all[0][0] : null; }
  /** The layer under a point: first what is really drawn there, then the inside of an empty frame. */
  function layerAt(p) {
    const P = toPic(p), slack = (coarse ? 14 : 6) / view.k; let inner = null;
    for (const q of [...S.layers].reverse()) {
      if (q.kind === "arrow" || q.kind === "line") { if (toLine(P, [q.x1, q.y1], [q.x2, q.y2]) <= q.width * (q.kind === "arrow" ? 1.2 : .5) + slack) return q; continue; }
      const b = boxOf(q), [x, y] = at(inv(local(q, b)), ...P), w = b[2], hh = b[3], s = slack / 2; if (x < -s || y < -s || x > w + s || y > hh + s) continue;
      const hollow = (q.kind === "box" || q.kind === "circle") && !q.fill || q.kind === "tone"; if (!hollow) return q; const e = (q.width || 0) / 2 + slack;
      const rim = q.kind === "circle" ? Math.abs(Math.hypot((x - w / 2) / (w / 2), (y - hh / 2) / (hh / 2)) - 1) * Math.min(w, hh) / 2 <= e : x < e || y < e || x > w - e || y > hh - e; if (rim) return q; if (!q.out && !inner) inner = q;
    }
    return inner;
  }
  const cropGrip = (p) => { const [x, y, w, hh] = crop.crop, [X, Y] = toScreen([x, y]), W = w * view.k, H = hh * view.k, r = coarse ? 26 : 14, l = Math.abs(p[0] - X) < r, rr = Math.abs(p[0] - X - W) < r, t = Math.abs(p[1] - Y) < r, b = Math.abs(p[1] - Y - H) < r, inX = p[0] > X - r && p[0] < X + W + r, inY = p[1] > Y - r && p[1] < Y + H + r; const v = t && inX ? "n" : b && inX ? "s" : "", z = l && inY ? "w" : rr && inY ? "e" : ""; return v + z || (p[0] > X && p[0] < X + W && p[1] > Y && p[1] < Y + H ? "move" : ""); };
  const DRAWS = new Set(["box", "circle", "arrow", "line", "bracket", "shine", "hide", "tone", "text", "area"]);
  const fresh = (kind, a, b) => {
    const u = unit(), c = { kind, color: kind === "shine" ? pen.shine : pen.color };
    if (kind === "arrow" || kind === "line") return { ...c, x1: a[0], y1: a[1], x2: b[0], y2: b[1], width: pen.width * u };
    const r = { ...c, x: Math.min(a[0], b[0]), y: Math.min(a[1], b[1]), w: Math.max(1, Math.abs(b[0] - a[0])), h: Math.max(1, Math.abs(b[1] - a[1])), rot: 0 };
    if (kind === "box" || kind === "circle") return { ...r, width: pen.width * u, fill: pen.fill }; if (kind === "bracket") return { ...r, width: pen.width * u, side: pen.side };
    if (kind === "hide") return { ...r, color: "#1F1C18", how: pen.how, seed: Math.floor(Math.random() * 99999) }; if (kind === "tone") return { kind, x: r.x, y: r.y, w: r.w, h: r.h, rot: 0, out: false, adj: { light: 40 } }; return r;
  };
  const newText = (p, w) => ({ id: rid(), kind: "text", x: p[0], y: p[1], w: w || 0, size: Math.round(pen.size * unit() * 10) / 10, text: "", color: pen.ink, back: pen.back, edge: pen.edge, font: pen.font, bold: pen.bold, align: pen.align, rot: 0 });

  const fingers = new Map(); let pinch = null;
  stage.onpointerdown = (e) => {
    if (e.target.closest(".im-type") || !S) return; coarse = e.pointerType === "touch"; const p = pos(e); fingers.set(e.pointerId, p);
    if (fingers.size === 2) { if (drag) stop(true); const [a, b] = [...fingers.values()]; pinch = { d: Math.hypot(a[0] - b[0], a[1] - b[1]) || 1, m: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], view: { ...view } }; return; }
    if (fingers.size > 2 || e.button === 2) return; unpop(); if (edit) { closeEdit(true); if (tool === "text") { setTool("select"); return; } }
    e.preventDefault(); stage.focus({ preventScroll: true }); try { stage.setPointerCapture(e.pointerId); } catch (x) { /* the finger is already up */ }
    const P = toPic(p), base = { p: P, at: p, start: p, moved: false, id: e.pointerId }; endNudge();
    if (trial) { drag = { ...base, what: "pan", view: { ...view } }; return; }
    if (space || e.button === 1 || tool === "hand") { drag = { ...base, what: "pan", view: { ...view } }; cursor(p); return; }
    if (crop) { const g = cropGrip(p); drag = g ? { ...base, what: "crop", grip: g, crop: [...crop.crop] } : { ...base, what: "pan", view: { ...view } }; return; }
    if (tool === "num") { const n = Math.max(0, ...S.layers.filter((q) => q.kind === "num").map((q) => q.n)) + 1, q = add({ kind: "num", x: P[0], y: P[1], r: pen.width * unit() * 1.7 + 12 * unit(), n: Math.min(999, n), color: pen.color }); drag = { ...base, what: "move", was: [clone(q)] }; return; }
    if (DRAWS.has(tool)) { drag = { ...base, what: "draw" }; return; }
    const g = gripAt(p); if (g) { drag = { ...base, what: "grip", grip: g, q: clone(picked()[0]) }; return; }
    const q = layerAt(p), many = e.shiftKey || e.ctrlKey || e.metaKey;
    if (q) { if (many) sel = sel.includes(q.id) ? sel.filter((i) => i !== q.id) : [...sel, q.id]; else if (!sel.includes(q.id)) sel = [q.id]; options(); drag = { ...base, what: "move", was: picked().map(clone), only: many ? null : q.id }; } else { if (!many && sel.length) { sel = []; options(); } drag = { ...base, what: "pan", view: { ...view } }; } paint();
  };
  stage.onpointermove = (e) => {
    const p = pos(e); if (fingers.has(e.pointerId)) fingers.set(e.pointerId, p);
    if (pinch && fingers.size >= 2) { const [a, b] = [...fingers.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]), m = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]; view = { ...pinch.view }; const q = toPic(pinch.m), k = clamp(view.k * d / pinch.d, .02, 32); view = { k, x: m[0] - q[0] * k, y: m[1] - q[1] * k }; fitted = false; inside(); moving = true; settle(); footer(); paint(); return; }
    if (!drag) { if (e.pointerType !== "touch") cursor(p); return; } if (e.pointerId !== drag.id) return;
    if (!drag.moved && near(p, drag.start, coarse ? 7 : 3)) return; drag.moved = true; drag.at = p; follow(p, e);
  };
  function follow(p, e) {
    const d = drag, P = toPic(p), dx = P[0] - d.p[0], dy = P[1] - d.p[1]; lines = [];
    if (d.what === "pan") { view.x = d.view.x + p[0] - d.start[0]; view.y = d.view.y + p[1] - d.start[1]; fitted = false; inside(); moving = true; settle(); }
    else if (d.what === "crop") dragCrop(P);
    else if (d.what === "draw") {
      let b = [...P]; if (e.shiftKey) { if (tool === "arrow" || tool === "line") { const n = Math.hypot(dx, dy), a = Math.round(Math.atan2(dy, dx) / (Math.PI / 4)) * Math.PI / 4; b = [d.p[0] + n * Math.cos(a), d.p[1] + n * Math.sin(a)]; } else { const n = Math.max(Math.abs(dx), Math.abs(dy)); b = [d.p[0] + n * (Math.sign(dx) || 1), d.p[1] + n * (Math.sign(dy) || 1)]; } }
      if (tool === "area") area = [Math.min(d.p[0], b[0]), Math.min(d.p[1], b[1]), Math.abs(b[0] - d.p[0]), Math.abs(b[1] - d.p[1])]; else ghost = fresh(tool === "text" ? "box" : tool, d.p, b); if (ghost && tool === "text") ghost.kind = "text"; if (tool !== "arrow" && tool !== "line") d.tip = `${Math.round(Math.abs(b[0] - d.p[0]))} × ${Math.round(Math.abs(b[1] - d.p[1]))}`;
    } else if (d.what === "move") {
      let [x, y] = [dx, dy]; if (e.shiftKey) { if (Math.abs(x) > Math.abs(y)) y = 0; else x = 0; }
      if (!e.altKey) { const b = d.was.map(bounds), box = [Math.min(...b.map((v) => v[0])) + x, Math.min(...b.map((v) => v[1])) + y, Math.max(...b.map((v) => v[2])) + x, Math.max(...b.map((v) => v[3])) + y], [sx, sy] = snap([box[0], (box[0] + box[2]) / 2, box[2]], [box[1], (box[1] + box[3]) / 2, box[3]]); x += sx; y += sy; }
      for (const w of d.was) { const q = byId(w.id); if (q) Object.assign(q, shiftOf(w, x, y)); }
    } else if (d.what === "grip") Object.assign(byId(d.q.id), shaped(d.q, d.grip, P, e, d));
    paint();
  }
  /** Lines of the picture and of the other layers that are close enough to stick to. */
  function snap(xs, ys) {
    const t = 6 / view.k, [cx, cy, cw, ch] = S.crop, X = [cx, cx + cw / 2, cx + cw], Y = [cy, cy + ch / 2, cy + ch]; for (const q of S.layers) if (!sel.includes(q.id)) { const b = bounds(q); X.push(b[0], (b[0] + b[2]) / 2, b[2]); Y.push(b[1], (b[1] + b[3]) / 2, b[3]); }
    const best = (mine, all, axis) => { let d = null, line = 0; for (const a of mine) for (const b of all) if (Math.abs(b - a) <= t && (d == null || Math.abs(b - a) < Math.abs(d))) { d = b - a; line = b; } if (d == null) return 0; lines.push([axis, line]); return d; }; return [best(xs, X, "x"), best(ys, Y, "y")];
  }
  function shaped(q, g, P, e, d) {
    if (g === "p1" || g === "p2") { const o = g === "p1" ? [q.x2, q.y2] : [q.x1, q.y1]; let p = P; if (e.shiftKey) { const n = Math.hypot(P[0] - o[0], P[1] - o[1]), a = Math.round(Math.atan2(P[1] - o[1], P[0] - o[0]) / (Math.PI / 4)) * Math.PI / 4; p = [o[0] + n * Math.cos(a), o[1] + n * Math.sin(a)]; } else if (!e.altKey) { const [sx, sy] = snap([P[0]], [P[1]]); p = [P[0] + sx, P[1] + sy]; } return g === "p1" ? { x1: p[0], y1: p[1] } : { x2: p[0], y2: p[1] }; }
    if (g === "r") return { r: clamp(Math.hypot(P[0] - q.x, P[1] - q.y) / .75 * .71, 6 / view.k, 2000) };
    const b = boxOf(q), m = local(q, b), w = b[2], hh = b[3], c = [b[0] + w / 2, b[1] + hh / 2];
    if (g === "rot") { let a = Math.atan2(P[1] - c[1], P[0] - c[0]) * 180 / Math.PI + 90; const s = e.shiftKey ? 15 : 0; if (s) a = Math.round(a / s) * s; else for (const v of [-180, -90, 0, 90, 180, 270]) if (Math.abs(a - v) < 3) a = v; a = ((a + 180) % 360 + 360) % 360 - 180; d.tip = Math.round(a) + "°"; return { rot: a }; }
    if (!q.rot && !e.altKey) { const [sx, sy] = snap(/[ew]/.test(g) ? [P[0]] : [], /[ns]/.test(g) ? [P[1]] : []); P = [P[0] + sx, P[1] + sy]; }
    const [x, y] = at(inv(m), ...P), least = 6 / view.k; let x0 = 0, y0 = 0, x1 = w, y1 = hh; if (/w/.test(g)) x0 = Math.min(x, w - least); if (/e/.test(g)) x1 = Math.max(x, least); if (/n/.test(g)) y0 = Math.min(y, hh - least); if (/s/.test(g)) y1 = Math.max(y, least);
    const corner = g.length === 2, lock = corner && (q.kind === "text" || (q.kind === "pic") !== e.shiftKey); let k = 1;
    if (lock) { k = Math.max((x1 - x0) / w, (y1 - y0) / hh); if (/w/.test(g)) x0 = w - w * k; else x1 = w * k; if (/n/.test(g)) y0 = hh - hh * k; else y1 = hh * k; }
    if (q.kind === "text") { const r = corner ? { size: clamp(q.size * k, 4, 4000) } : { w: Math.max(x1 - x0, q.size * 2) }; if (corner && q.w) r.w = q.w * k; const n = boxOf({ ...q, ...r }), ax = /w/.test(g) ? w - n[2] : 0, ay = /n/.test(g) ? hh - n[3] : 0, mid = at(m, ax + n[2] / 2, ay + n[3] / 2); d.tip = Math.round(r.size || q.size) + ""; if (!corner) d.tip = ""; return { ...r, x: mid[0] - n[2] / 2, y: mid[1] - n[3] / 2 }; }
    const mid = at(m, (x0 + x1) / 2, (y0 + y1) / 2); d.tip = `${Math.round(x1 - x0)} × ${Math.round(y1 - y0)}`; return { w: x1 - x0, h: y1 - y0, x: mid[0] - (x1 - x0) / 2, y: mid[1] - (y1 - y0) / 2 };
  }
  function stop(cancel) {
    const d = drag; drag = null; lines = []; const g = ghost; ghost = null; if (!d) return;
    if (cancel) { for (const w of d.was || (d.q ? [d.q] : [])) { const i = S.layers.findIndex((q) => q.id === w.id); if (i >= 0) S.layers[i] = w; } if (d.what === "crop") crop.crop = d.crop; if (tool === "area") area = null; paint(); return; }
    if (d.what === "move") { if (d.moved) { const map = {}; for (const q of picked()) map[q.id] = shiftOf(q, 0, 0); change(map); } else if (d.only && sel.length > 1) { sel = [d.only]; options(); } }
    else if (d.what === "grip" && d.moved) { const q = byId(d.q.id), keys = d.grip === "p1" ? ["x1", "y1"] : d.grip === "p2" ? ["x2", "y2"] : d.grip === "r" ? ["r"] : d.grip === "rot" ? ["rot"] : q.kind === "text" ? ["x", "y", "w", "size"] : ["x", "y", "w", "h"], v = {}; for (const k of keys) v[k] = q[k]; if (q.kind === "text") { pen.size = clamp(Math.round(q.size / unit()), 8, 400); keepPen(); } change({ [q.id]: v }); }
    else if (d.what === "draw") {
      const u = unit(), tiny = !d.moved || g && Math.max(g.w || 0, g.h || 0, Math.abs((g.x2 || 0) - (g.x1 || 0)), Math.abs((g.y2 || 0) - (g.y1 || 0))) < 5 / view.k;
      if (tool === "area") { if (!d.moved) area = null; setTool("select"); if (panel && panel.again) panel.again(); }
      else if (tool === "text") startEdit(newText(tiny ? d.p : [g.x, g.y], tiny ? 0 : g.w), true);
      else { const t = tool, s = 90 * u, q = tiny ? (t === "arrow" || t === "line" ? fresh(t, [d.p[0] - 1.6 * s, d.p[1] + (t === "arrow" ? s : 0)], d.p) : fresh(t, [d.p[0] - s, d.p[1] - s * .6], [d.p[0] + s, d.p[1] + s * .6])) : g; setTool("select"); add(q); }
    }
    options(); paint();
  }
  const up = (e) => { fingers.delete(e.pointerId); if (pinch) { if (fingers.size < 2) pinch = null; return; } if (drag && e.pointerId === drag.id) stop(e.type === "pointercancel"); cursor(pos(e)); };
  stage.onpointerup = up; stage.onpointercancel = up; stage.oncontextmenu = (e) => { const p = pos(e), q = !crop && layerAt(p); if (coarse) { e.preventDefault(); return; } if (!q) return; e.preventDefault(); if (!sel.includes(q.id)) { sel = [q.id]; options(); paint(); } pop({ x: e.clientX, y: e.clientY }, menuItems()); };
  stage.ondblclick = (e) => { if (crop) return endCrop(true); const q = layerAt(pos(e)); if (q && q.kind === "text" && !edit) startEdit(q); };
  stage.addEventListener("wheel", (e) => { if (e.target.closest(".im-type")) return; e.preventDefault(); if (!S) return; const p = pos(e); if (e.shiftKey) { view.x -= e.deltaY || e.deltaX; fitted = false; inside(); moving = true; settle(); paint(); return; } const d = e.deltaMode ? e.deltaY * 30 : e.deltaY; zoom(view.k * Math.exp(-clamp(d, -120, 120) * (e.ctrlKey ? .008 : .0022)), ...p); }, { passive: false });
  function cursor(p) {
    let c = "default"; if (space || tool === "hand" || drag && drag.what === "pan") c = drag ? "grabbing" : "grab"; else if (crop) { const g = cropGrip(p); c = g === "move" ? "move" : g ? { n: "ns", s: "ns", e: "ew", w: "ew", nw: "nwse", se: "nwse", ne: "nesw", sw: "nesw" }[g] + "-resize" : "grab"; } else if (tool === "text") c = "text"; else if (tool !== "select") c = "crosshair";
    else { const g = gripAt(p); if (g) c = g === "rot" ? "grab" : g[0] === "p" || g === "r" ? "move" : ["ns", "nesw", "ew", "nwse"][Math.round((({ n: 0, ne: 45, e: 90, se: 135, s: 180, sw: 225, w: 270, nw: 315 })[g] + (picked()[0].rot || 0) + 360) / 45) % 4] + "-resize"; else if (layerAt(p)) c = "move"; } stage.style.cursor = c;
  }

  // ---------------------------------------------------------------- typing on the picture
  function startEdit(q, neu) {
    if (edit) closeEdit(true); const box = h("textarea", { class: "im-type", rows: "1", spellcheck: "false", "aria-label": L("图上的文字", "Text on the picture"), value: q.text }), before = { ...view }; edit = { q: clone(q), neu, box, comp: false, was: q.text, before };
    sel = neu ? [] : [q.id]; stage.append(box); if (q.size * view.k < 17) { const [x, y] = toScreen([q.x, q.y]), k = 18 / q.size; zoom(k, x, y); edit.zoomed = true; const [X, Y] = toScreen([q.x, q.y]); view.x += clamp(X, 24, stage.clientWidth * .35) - X; view.y += clamp(Y, 40, stage.clientHeight * .4) - Y; }
    box.addEventListener("compositionstart", () => { edit && (edit.comp = true); }); box.addEventListener("compositionend", () => { if (edit) { edit.comp = false; edit.q.text = box.value; placeEdit(); } });
    box.oninput = () => { edit.q.text = box.value; placeEdit(); }; box.onblur = (e) => { if (e.relatedTarget && (opt.contains(e.relatedTarget) || popped && popped.contains(e.relatedTarget))) return; if (edit && edit.box === box) closeEdit(true); };
    box.onkeydown = (e) => { if (e.isComposing || e.keyCode === 229 || edit && edit.comp) return; if (e.key === "Escape" || (e.key === "Enter" && (e.ctrlKey || e.metaKey))) { e.preventDefault(); e.stopPropagation(); closeEdit(true); stage.focus({ preventScroll: true }); } };
    placeEdit(); box.focus({ preventScroll: true }); if (!neu) box.select(); options(); paint();
  }
  function placeEdit() {
    if (!edit) return; const { q, box } = edit, k = view.k, z = lay({ ...q, text: q.text || " " }), slack = q.w ? 1.5 : q.size * k * .6, [x, y] = toScreen([q.x, q.y]);
    Object.assign(box.style, { left: x + "px", top: y + "px", width: z.w * k + slack + "px", height: z.h * k + 2 + "px", font: fontOf(q, q.size * k), lineHeight: LINE * q.size * k + "px", padding: `${PAD_Y * q.size * k}px ${PAD_X * q.size * k}px`, paddingRight: 0, color: q.color, background: q.back || "transparent", textAlign: q.align, whiteSpace: q.w ? "pre-wrap" : "pre", transform: q.rot ? `rotate(${q.rot}deg)` : "", transformOrigin: `${z.w * k / 2}px ${z.h * k / 2}px`, webkitTextStroke: "", textShadow: q.edge ? [[1, 0], [-1, 0], [0, 1], [0, -1]].map(([a, b]) => `${a * .05 * q.size * k}px ${b * .05 * q.size * k}px 0 ${q.edge}`).join(",") : "" });
  }
  function closeEdit(ok) {
    const x = edit; if (!x) return; edit = null; x.q.text = x.box.value.replace(/\s+$/, ""); x.box.onblur = null; x.box.remove(); if (tool === "text") setTool("select"); if (x.zoomed) { view = x.before; footer(); }
    const old = byId(x.q.id); if (ok && x.q.text.trim()) { if (x.neu) { const z = lay(x.q), [cx, cy, cw, ch] = S.crop, e = 6 * unit(); x.q.x = clamp(x.q.x, cx + e, Math.max(cx + e, cx + cw - z.w - e)); x.q.y = clamp(x.q.y, cy + e, Math.max(cy + e, cy + ch - z.h - e)); add(x.q); } else if (old) { const v = {}; for (const k of ["text", "size", "w", "color", "back", "edge", "font", "bold", "align"]) if (old[k] !== x.q[k]) v[k] = x.q[k]; if (Object.keys(v).length) change({ [old.id]: v }); } } else if (ok && old && !x.neu) remove([old.id]); options(); paint();
  }

  // ---------------------------------------------------------------- tools and options
  const I = { select: '<path d="M4 2l8 6.200-3.700.6L6.600 13z"/>', crop: '<path d="M4.500 1.500v10h10M1.500 4.500h10v10"/>', adjust: '<circle cx="8" cy="8" r="3"/><path d="M8 1.500v1.800M8 12.700v1.800M1.500 8h1.800M12.700 8h1.800M3.400 3.400l1.300 1.300M11.300 11.300l1.300 1.300M12.600 3.400l-1.300 1.300M4.700 11.300l-1.300 1.300"/>', size: '<path d="M2 9.500V14h4.500M14 6.500V2H9.500M2.500 13.500l11-11"/>', text: '<path d="M3 4V2.500h10V4M8 2.500v11M6 13.500h4"/>', arrow: '<path d="M2.500 13.500L13 3M7 3h6v6"/>', box: '<rect x="2" y="3.500" width="12" height="9"/>', circle: '<ellipse cx="8" cy="8" rx="6.200" ry="4.800"/>', line: '<path d="M2.500 13L13.500 3"/>', bracket: '<path d="M10.500 2C8 2 8.500 4 8.500 5.500S8 8 5.500 8c2.500 0 3 1 3 2.500S8 14 10.500 14"/>', num: '<circle cx="8" cy="8" r="6"/><path d="M6.900 6.200L8.400 5v6"/>', shine: '<path d="M4 10l5.500-6.500 3 2.500L7 12.500H4.500zM2 14.500h12"/>', hide: '<rect x="2" y="2.500" width="12" height="11"/><path d="M6 2.500v11M10 2.500v11M2 6.200h12M2 9.800h12"/><path d="M2 2.500h4v3.700H2zM10 6.200h4v3.600h-4zM6 9.800h4v3.700H6z" fill="currentColor"/>', tone: '<circle cx="8" cy="8" r="5.800"/><path d="M8 2.200a5.800 5.800 0 010 11.600z" fill="currentColor"/>', pic: '<rect x="2" y="3" width="12" height="10" rx="1.200"/><path d="M2.500 11.500l3.200-3.200 2.300 2.200 2.200-2 3.300 3.100"/><circle cx="6" cy="6" r=".9"/>', layers: '<path d="M8 2L14 5.500 8 9 2 5.500zM2 8.500L8 12l6-3.500M2 11.200l6 3.500 6-3.500"/>', ai: '<path d="M8 2l1.400 3.900L13.300 7.300 9.400 8.700 8 12.600 6.600 8.700 2.700 7.300l3.900-1.400zM12.800 11.300l.5 1.300 1.300.5-1.300.5-.5 1.300-.5-1.300-1.300-.5 1.300-.5z"/>',
    left: '<path d="M4 9.500a4.500 4.500 0 104.500-5H5"/><path d="M7.500 2L5 4.500 7.500 7"/>', right: '<path d="M12 9.500a4.500 4.500 0 11-4.500-5H11"/><path d="M8.500 2L11 4.500 8.500 7"/>', flip: '<path d="M8 1.500v13M6 4L2 12h4zM10 4l4 8h-4z"/>', flop: '<path d="M1.500 8h13M4 6l8-4v4zM4 10l8 4v-4z"/>', bin: '<path d="M3 4.500h10M6.500 4.500V3h3v1.500M4.500 4.500l.5 9h6l.5-9M7 7v4M9 7v4"/>', copy: '<rect x="5.500" y="5.500" width="8" height="8" rx="1"/><path d="M3.500 10.500h-1v-8h8v1"/>', order: '<rect x="2" y="2" width="7.500" height="7.500"/><path d="M12 6.500h2V14H6.500v-2"/>', align: '<path d="M8 1.500v13M3.500 4h9v2.800h-9zM5 9.200h6V12H5z"/>', al: '<path d="M2 3h12M2 6.300h8M2 9.600h12M2 13h8"/>', ac: '<path d="M2 3h12M4 6.300h8M2 9.600h12M4 13h8"/>', ar: '<path d="M2 3h12M6 6.300h8M2 9.600h12M6 13h8"/>', eye: '<path d="M1.500 8S4 3.500 8 3.500 14.500 8 14.500 8 12 12.500 8 12.500 1.500 8 1.500 8z"/><circle cx="8" cy="8" r="2"/>', plus: '<path d="M8 3v10M3 8h10"/>', minus: '<path d="M3 8h10"/>', up: '<path d="M8 13V3M4 7l4-4 4 4"/>', down: '<path d="M8 3v10M4 9l4 4 4-4"/>', edit: '<path d="M3 13l.6-2.600 7-7 2 2-7 7zM9 13h5"/>', ok: '<path d="M3 8.500l3.300 3.300L13 4.500"/>' };
  const pickPic = h("input", { type: "file", accept: "image/*", multiple: true, hidden: true, onchange: () => { addPics([...pickPic.files]); pickPic.value = ""; } }); main.append(pickPic);
  const TOOLS = [["select", "选择", "Select"], ["crop", "裁剪旋转", "Cut, turn"], ["adjust", "亮度颜色", "Light, colour"], ["size", "大小", "Size"], ["text", "文字", "Text"], ["arrow", "箭头", "Arrow"], ["box", "方框", "Box"], ["circle", "圆圈", "Circle"], ["num", "序号", "Number"], ["shine", "荧光笔", "Highlight"], ["line", "直线", "Line"], ["bracket", "括号", "Bracket"], ["hide", "遮住", "Hide"], ["tone", "局部提亮", "Light a part"], ["pic", "加图片", "Add picture"], ["layers", "图上内容", "On the picture"]], railB = {};
  function railDraw() { rail.replaceChildren(...TOOLS.map(([k, z, e]) => (railB[k] = h("button", { type: "button", class: "im-t", "data-tool": k, onclick: () => (k === "pic" ? pickPic.click() : PANELS[k] ? (panel && panel.name === k ? ed.side(null) : PANELS[k]()) : setTool(tool === k && k !== "select" ? "select" : k)), html: svg(I[k]) }, h("span", {}, L(z, e))))), railB.ai = h("button", { type: "button", class: "im-t ai", "data-tool": "ai", onclick: () => (panel && panel.name === "ai" ? ed.side(null) : PANELS.ai()), html: svg(I.ai) }, h("span", {}, L("让 AI 改", "Ask AI")))); railOn(); }
  function railOn() { for (const [k, b] of Object.entries(railB)) b.setAttribute("aria-pressed", String(k === tool || !!panel && panel.name === k)); }
  function setTool(k) { if (crop && k !== "crop") { tool = k; endCrop(true); tool = k; } else tool = k; if (edit && k !== "text") closeEdit(true); if (trial) endTrial(); if (phone() && panel && k !== "select" && k !== "area") ed.side(null); if (k === "crop" && !crop) startCrop(); else if (k !== "select" && k !== "area") sel = []; stage.style.cursor = k === "select" ? "default" : k === "text" ? "text" : "crosshair"; railOn(); options(); paint(); }

  let popped = null;
  function pop(at_, ...kids) {
    unpop(); const n = h("div", { class: "im-pop", role: "menu" }, kids.flat(5).filter(Boolean)); document.body.append(n); popped = n; n._at = at_.nodeType ? at_ : null; if (n._at) n._at.setAttribute("aria-expanded", "true"); const r = n._at ? at_.getBoundingClientRect() : { left: at_.x, bottom: at_.y - 4, top: at_.y }, w = n.offsetWidth, hh = n.offsetHeight;
    n.style.left = clamp(r.left, 8, Math.max(8, innerWidth - w - 8)) + "px"; n.style.top = (r.bottom + 4 + hh > innerHeight - 8 && r.top - hh - 4 > 8 ? r.top - hh - 4 : clamp(r.bottom + 4, 8, Math.max(8, innerHeight - hh - 8))) + "px"; n.onmousedown = (e) => { if (!/INPUT|SELECT/.test(e.target.tagName)) e.preventDefault(); };
    n.onkeydown = (e) => { const f = [...n.querySelectorAll("button,input")], i = f.indexOf(document.activeElement); if (e.key === "Escape") { e.stopPropagation(); unpop(); stage.focus({ preventScroll: true }); } else if (/Arrow(Down|Right)/.test(e.key) && e.target.type !== "range") { e.preventDefault(); (f[i + 1] || f[0]).focus(); } else if (/Arrow(Up|Left)/.test(e.key) && e.target.type !== "range") { e.preventDefault(); (f[i - 1] || f[f.length - 1]).focus(); } }; return n;
  }
  function unpop() { if (popped) { if (popped._at) popped._at.removeAttribute("aria-expanded"); popped.remove(); popped = null; } }
  const away = (e) => { if (popped && !popped.contains(e.target) && !(popped._at && popped._at.contains(e.target))) unpop(); }; addEventListener("pointerdown", away, true);
  const b = (icon, title, onclick, o) => { const n = h("button", { type: "button", class: "im-b", title, "aria-label": title, html: I[icon] ? svg(I[icon]) : icon, onclick, ...(o || {}) }); n.onmousedown = (e) => e.preventDefault(); return n; };
  const menu = (icon, title, make, o) => { const n = b(icon, title, () => (popped && popped._at === n ? unpop() : pop(n, make())), { "aria-haspopup": "menu", ...(o || {}) }); return n; };
  const item = (icon, t, fn, key, o) => h("button", { type: "button", class: "it", role: "menuitem", onclick: () => { unpop(); fn(); }, ...(o || {}) }, icon ? h("i", { html: svg(I[icon]) }) : null, t, key ? h("small", {}, key) : null);
  const COL = [["#C8102E", "红", "Red"], ["#E36C09", "橙", "Orange"], ["#FFC000", "黄", "Yellow"], ["#2F7D4F", "绿", "Green"], ["#1F5FAE", "蓝", "Blue"], ["#7030A0", "紫", "Purple"], ["#1F1C18", "黑", "Black"], ["#7A7268", "灰", "Grey"], ["#FFFFFF", "白", "White"]], INK = [["#FFE24A", "黄", "Yellow"], ["#9BE564", "绿", "Green"], ["#7FD8F5", "蓝", "Blue"], ["#FFB3D1", "粉", "Pink"], ["#FFC37A", "橙", "Orange"]];
  const swatches = (list, now, fn, none) => [h("div", { class: "im-sw" }, list.map(([c, z, e]) => h("button", { type: "button", style: "background:" + c, class: c === now ? "on" : "", title: L(z, e), "aria-label": L(z, e), onclick: () => { unpop(); fn(c); } })), h("label", { class: "own", title: L("别的颜色", "Another colour") }, "+", h("input", { type: "color", value: now || "#C8102E", "aria-label": L("别的颜色", "Another colour"), onchange: (e) => { const v = e.target.value.toUpperCase(); unpop(); fn(v); } }))), none ? item(null, none, () => fn("")) : null];
  const dot = (c) => `<i class="dot${c ? "" : " none"}" style="background:${c || "transparent"}"></i>`;
  /** What the options act on: the text being typed, what is selected, or what is drawn next. */
  const goal = () => (edit ? [edit.q] : picked());
  function put1(set, p) { if (p !== false) { Object.assign(pen, p || set); keepPen(); } if (edit) { Object.assign(edit.q, set); placeEdit(); edit.box.focus({ preventScroll: true }); options(); paint(); return; } const map = {}; for (const q of picked()) { const v = {}; for (const k of Object.keys(set)) if (k in q) v[k] = set[k]; if (Object.keys(v).length) map[q.id] = v; } if (Object.keys(map).length) change(map); else options(); }
  const sep = () => h("span", { class: "sep" }), word = (t) => h("span", { class: "lab" }, t), seg = (list, now, fn, name) => h("span", { class: "im-seg", role: "group", "aria-label": name }, list.map(([v, t, title]) => { const n = h("button", { type: "button", "aria-pressed": String(v === now), title: title || t, onclick: () => fn(v) }, t); n.onmousedown = (e) => e.preventDefault(); return n; }));
  const HOW = [["mosaic", "马赛克", "Mosaic"], ["blur", "模糊", "Blur"], ["cover", "全盖住", "Solid"]], WID = [[3, "细", "Thin"], [6, "中", "Medium"], [11, "粗", "Thick"], [18, "特粗", "Heavy"]], SIZ = [[24, "小", "Small"], [40, "中", "Medium"], [60, "大", "Large"], [90, "特大", "Huge"]];
  const LOOKS_T = [["", "", "只有字", "Letters only", null], ["#C8102E", "", "红底白字", "White on red", "#FFFFFF"], ["#FFFFFF", "", "白底黑字", "Black on white", "#1F1C18"], ["#1F1C18", "", "黑底白字", "White on black", "#FFFFFF"], ["#FFE24A", "", "黄底黑字", "Black on yellow", "#1F1C18"], ["", "#FFFFFF", "红字白边", "Red, white edge", "#C8102E"], ["", "#1F1C18", "白字黑边", "White, black edge", "#FFFFFF"]];
  const menuItems = () => { const qs = picked(), one = qs.length === 1 && qs[0]; return [one && one.kind === "text" ? item("edit", L("改文字", "Change the text"), () => startEdit(one)) : null, item("copy", L("复制", "Copy"), () => document.execCommand("copy"), "Ctrl+C"), item("copy", L("再来一个", "Duplicate"), twice, "Ctrl+D"), item("up", L("放到最上面", "To the front"), () => order("front")), item("down", L("放到最下面", "To the back"), () => order("back")), item("bin", L("删除", "Delete"), () => remove(), "Delete")]; };
  let optKey = "";
  function options() {
    if (!S) return; const qs = goal(), t = !crop && qs.length ? qs[0].kind : tool, one = qs.length === 1 ? qs[0] : null, any = (k) => qs.length ? qs.some((q) => k in q) : false, q = qs[0] || {}, u = unit(), out = [];
    const key = JSON.stringify([tool, sel, !!edit, crop && [crop.name, crop.ratio, crop.angle], trial ? 1 : 0, qs.map((x) => ({ ...x, x: 0, y: 0, w: x.kind === "text" ? !!x.w : 0, h: 0, x1: 0, y1: 0, x2: 0, y2: 0, r: 0, text: 0, rot: 0 })), pen, S.layers.length, V.odd, ed.L("z", "e")]); if (key === optKey) return; optKey = key;
    if (trial) out.push(word(L("这是 AI 改的样子，还没有算数", "This is what the AI would do. It does not count yet")));
    else if (crop) out.push(...cropOptions());
    else if (tool === "area") out.push(word(L("在图上拉一个框，告诉 AI 说的是哪里", "Drag a frame on the picture to show the AI where")));
    else if (!qs.length && tool === "select") out.push(word(phone() ? L("选下面的工具，或点图上的东西", "Choose a tool below, or tap something") : L("选左边的工具，或点图上的东西来改。截图可以直接粘贴 Ctrl+V", "Choose a tool, or click something on the picture. Paste a screenshot with Ctrl+V")));
    else {
      const isText = t === "text", colour = (n, now, list, fn, none) => menu(dot(now) + `<span>${n}</span>`, n, () => swatches(list, now, fn, none));
      if (t === "hide") { out.push(seg(HOW.map(([v, z, e]) => [v, L(z, e)]), one ? one.how : pen.how, (v) => put1({ how: v }, { how: v }), L("怎么遮", "How")), word((one ? one.how : pen.how) === "cover" ? L("下面的内容会从文件里去掉", "What is under it leaves the file") : L("号码和密码请用「全盖住」，最保险", "For numbers and passwords, Solid is the safest"))); if (one && one.how === "cover") out.push(colour(L("颜色", "Colour"), one.color, COL, (c) => put1({ color: c }, false))); }
      else if (t === "tone") { const a = one ? one.adj.light || 0 : 40; if (one) out.push(word(L("亮度", "Light")), h("input", { type: "range", min: -100, max: 100, step: 5, value: a, "aria-label": L("亮度", "Light"), oninput: (e) => { one.adj = { ...one.adj, light: +e.target.value }; paint(); }, onchange: (e) => change({ [one.id]: { adj: { ...one.adj, light: +e.target.value } } }) }), seg([[false, L("框里面", "Inside")], [true, L("框外面", "Outside")]], one.out, (v) => change({ [one.id]: { out: v } }), L("哪一边", "Which side"))); else out.push(word(L("拉一个框，框里的地方会变亮，边上慢慢过渡", "Drag a frame: that part gets lighter, with a soft edge"))); }
      else if (t === "shine") out.push(colour(L("颜色", "Colour"), one ? one.color : pen.shine, INK, (c) => put1({ color: c }, { shine: c })));
      else if (t === "pic") out.push(word(L("透明", "See-through")), h("input", { type: "range", min: 10, max: 100, step: 5, value: 110 - Math.round((q.share || 1) * 100), "aria-label": L("透明", "See-through"), oninput: (e) => { q.share = (110 - e.target.value) / 100; paint(); }, onchange: (e) => change({ [q.id]: { share: (110 - e.target.value) / 100 } }) }));
      else {
        const col = qs.length ? q.color : isText ? pen.ink : pen.color; out.push(colour(isText ? L("字的颜色", "Letters") : L("颜色", "Colour"), col, COL, (c) => put1({ color: c }, isText ? { ink: c } : { color: c })));
        if (isText) {
          const size = qs.length ? q.size / u : pen.size, close = SIZ.find(([v]) => Math.abs(v - size) < 1.5), f = qs.length ? q.font : pen.font, bold = (V.fonts.find((x) => x.id === f) || {}).bold !== false, setSize = (v) => put1({ size: Math.round(clamp(v, 4, 600) * u * 10) / 10 }, { size: clamp(v, 4, 600) });
          const bk = qs.length ? q.back : pen.back, eg = qs.length ? q.edge : pen.edge, st = LOOKS_T.find((x) => x[0] === bk && x[1] === eg) || LOOKS_T[0];
          out.push(menu(`${dot(bk || (eg ? eg : ""))}<span>${L(st[2], st[3])}</span>`, L("底色和描边", "Background and edge"), () => LOOKS_T.map(([bg, edge, z, e, c]) => h("button", { type: "button", class: "it", role: "menuitem", onclick: () => { unpop(); const v = { back: bg, edge, color: c || (bk || eg ? "#C8102E" : col) }; put1(v, { back: v.back, edge: v.edge, ink: v.color }); } }, h("b", { class: "eg", style: `background:${bg || "transparent"};color:${c || "#C8102E"};${edge ? `text-shadow:1px 0 ${edge},-1px 0 ${edge},0 1px ${edge},0 -1px ${edge}` : ""}` }, L("字", "Aa")), L(z, e)))),
            h("select", { title: L("字体", "Font"), "aria-label": L("字体", "Font"), onchange: (e) => put1({ font: e.target.value }, { font: e.target.value }) }, V.fonts.map((x) => h("option", { value: x.id, selected: x.id === f }, L(x.zh, x.en)))),
            b("<b>A</b><small>-</small>", L("字小一点", "Smaller"), () => setSize(size / 1.15)), h("select", { title: L("字号", "Size"), "aria-label": L("字号", "Size"), onchange: (e) => +e.target.value && setSize(+e.target.value) }, close ? null : h("option", { value: 0, selected: true }, Math.round(size) + ""), SIZ.map(([v, z, e]) => h("option", { value: v, selected: !!close && close[0] === v }, L(z, e)))), b("<b style='font-size:17px'>A</b><small>+</small>", L("字大一点", "Larger"), () => setSize(size * 1.15)),
            b("<b>B</b>", L("加粗", "Bold"), () => { const v = !(qs.length ? q.bold : pen.bold); put1({ bold: v }, { bold: v }); }, { "aria-pressed": String(!!(qs.length ? q.bold : pen.bold)), disabled: !bold }), ...[["left", "al", "左对齐", "Left"], ["center", "ac", "居中", "Centre"], ["right", "ar", "右对齐", "Right"]].map(([v, ic, z, e]) => b(ic, L(z, e), () => put1({ align: v }, { align: v }), { "aria-pressed": String((qs.length ? q.align : pen.align) === v) })));
        } else if (t !== "num") {
          const w = qs.length && any("width") ? q.width / u : pen.width, c = WID.reduce((a, x) => (Math.abs(x[0] - w) < Math.abs(a - w) ? x[0] : a), 6); out.push(seg(WID.map(([v, z, e]) => [v, L(z, e)]), c, (v) => put1({ width: Math.round(v * u * 100) / 100 }, { width: v }), L("粗细", "Thickness")));
          if (t === "box" || t === "circle") out.push(b(`<span>${L("填淡色", "Tint")}</span>`, L("里面填一层淡淡的颜色", "Fill it with a light tint"), () => { const v = !(qs.length ? q.fill : pen.fill); put1({ fill: v }, { fill: v }); }, { "aria-pressed": String(!!(qs.length ? q.fill : pen.fill)) }));
          if (t === "bracket") out.push(seg([["left", "{", L("朝左", "Left")], ["right", "}", L("朝右", "Right")], ["top", L("上", "Up"), L("朝上", "Up")], ["bottom", L("下", "Down"), L("朝下", "Down")]], qs.length ? q.side : pen.side, (v) => put1({ side: v }, { side: v }), L("朝哪边", "Side")));
        } else if (one) out.push(word(L("号码", "Number")), h("input", { type: "number", class: "n", min: 0, max: 999, value: one.n, "aria-label": L("号码", "Number"), onchange: (e) => change({ [one.id]: { n: clamp(Math.round(+e.target.value) || 0, 0, 999) } }) })); else out.push(word(L("点一下放一个，号码自己往上加", "Click to place one. The numbers count up")));
      }
      if (qs.length && !edit) out.push(sep(), menu("align", L("对齐", "Align"), () => [h("p", {}, qs.length > 1 ? L("互相对齐", "With each other") : L("和图片对齐", "With the picture")), [["left", "靠左", "Left"], ["center", "左右居中", "Centre"], ["right", "靠右", "Right"], ["top", "靠上", "Top"], ["middle", "上下居中", "Middle"], ["bottom", "靠下", "Bottom"]].map(([v, z, e]) => item(null, L(z, e), () => align(v)))]), menu("order", L("上下次序", "In front or behind"), () => [item("up", L("放到最上面", "To the front"), () => order("front")), item("up", L("往上一层", "One up"), () => order("up")), item("down", L("往下一层", "One down"), () => order("down")), item("down", L("放到最下面", "To the back"), () => order("back"))]), b("copy", L("再来一个 Ctrl+D", "Duplicate Ctrl+D"), twice), phone() ? null : b("bin", L("删除 Delete", "Delete"), () => remove())); if (qs.length && !edit && phone()) out.unshift(b("bin", L("删除", "Delete"), () => remove()));
      if (one && one.kind === "text" && !edit) out.unshift(b("edit", L("改文字（双击也行）", "Change the text (or double-click)"), () => startEdit(one)));
      if (one && V.odd[one.id]) out.push(h("span", { class: "warn" }, L(`这几个字没有字体能画：${V.odd[one.id].join(" ")}`, `No font here can draw: ${V.odd[one.id].join(" ")}`)));
      if (edit) out.push(b(`${svg(I.ok)}<span>${L("写好了", "Done")}</span>`, L("写好了（Esc）", "Done (Esc)"), () => closeEdit(true), { class: "im-b go" }));
    }
    opt.replaceChildren(...out.filter(Boolean)); if (panel && panel.name === "layers") panel.again();
  }
  function cropOptions() {
    const R = V.ratios, s = cur(), [W, H] = stageSize(s), set = [["free", "自由", "Free", 0], ["same", "原比例", "As it was", W / H], ["16:9", "16:9", "16:9", R["16:9"]], ["4:3", "4:3", "4:3", R["4:3"]], ["1:1", "1:1", "1:1", 1], ["3:4", "3:4", "3:4", R["3:4"]], ["A4", "A4 竖", "A4 tall", R.A4], ["A4-wide", "A4 横", "A4 wide", R["A4-wide"]]];
    const deg = h("output", {}, `${crop.angle}°`), slide = h("input", { type: "range", min: -15, max: 15, step: .1, value: crop.angle, "aria-label": L("拉平", "Straighten"), oninput: (e) => { let v = Math.round(+e.target.value * 10) / 10; if (Math.abs(v) < .25) v = 0; reframeQuiet({ angle: v }); deg.textContent = v + "°"; }, ondblclick: () => { slide.value = 0; reframeQuiet({ angle: 0 }); deg.textContent = "0°"; } });
    return [seg(set.map(([v, z, e]) => [v, L(z, e)]), crop.name, (v) => setRatio(v, set.find((x) => x[0] === v)[3]), L("形状", "Shape")), sep(), b("left", L("向左转", "Turn left"), () => reframe({ turn: (crop.turn + 3) % 4 })), b("right", L("向右转", "Turn right"), () => reframe({ turn: (crop.turn + 1) % 4 })), b("flip", L("左右翻", "Mirror"), () => reframe({ flip: !crop.flip, turn: (4 - crop.turn) % 4, angle: -crop.angle || 0 })), b("flop", L("上下翻", "Flip upside down"), () => reframe({ flip: !crop.flip, turn: (6 - crop.turn) % 4, angle: -crop.angle || 0 })), sep(), word(L("拉平", "Straighten")), slide, deg, sep(),
      b(`${svg(I.ok)}<span>${L("裁好了", "Done")}</span>`, L("裁好了（回车）", "Done (Enter)"), () => endCrop(true), { class: "im-b go" }), b(`<span>${L("取消", "Cancel")}</span>`, L("取消（Esc）", "Cancel (Esc)"), () => endCrop(false), { class: "im-b no" })];
  }
  /** While the slider moves the bar stays as it is: a new bar would take the slider out of his hand. */
  function reframeQuiet(next) { Object.assign(crop, next); const m = mul(frameOf(cur()), inv(frameOf({ ...S, ...crop.from }))); crop.layers = crop.from.layers.map((q) => moved(q, m)); crop.crop = fitCrop(cur(), crop.wish); fit(); }

  // ---------------------------------------------------------------- panels at the side
  let panel = null; const open = (name, title, make) => { const body = h("div", { class: "im-side" }); ed.side(title, body); panel = { name, body, again: () => { if (!body.isConnected || $side().hidden) { panel = null; railOn(); return; } if (!body.contains(document.activeElement) || !/INPUT|TEXTAREA/.test(document.activeElement.tagName)) body.replaceChildren(...make().flat(5).filter(Boolean)); } }; body.replaceChildren(...make().flat(5).filter(Boolean)); railOn(); };
  const $side = () => document.getElementById("side"), watch = new MutationObserver(() => { if (panel && ($side().hidden || !panel.body.isConnected)) { const was = panel.name; panel = null; if (was === "ai") { endTrial(); area = null; } railOn(); options(); paint(); } }); watch.observe($side(), { attributes: true, childList: true });
  const PANELS = {
    adjust() {
      const names = { light: ["亮度", "Light"], contrast: ["对比", "Contrast"], colour: ["颜色浓淡", "Colour"], warm: ["冷暖", "Warmth"], sharp: ["清晰", "Sharpness"] }; if (crop) endCrop(true); if (tool !== "select") setTool("select");
      open("adjust", L("亮度和颜色", "Light and colour"), () => {
        const looks = h("div", { class: "im-looks", role: "group", "aria-label": L("风格", "Looks") }), k = 96 / Math.max(S.crop[2], S.crop[3]), small = (l) => { const c = shot(k * 1.5, { ...S, look: l, adj: {}, layers: [], long: 0 }); c.setAttribute("aria-hidden", "true"); return c; };
        for (const [l, [z, e]] of Object.entries(V.looks)) looks.append(h("button", { type: "button", "aria-pressed": String(S.look === l), onclick: () => { S.look = l; send({ do: "look", look: l }); document.activeElement.blur(); panel.again(); paint(); } }, small(l), h("span", {}, L(z, e))));
        const row = (a) => { const val = h("output", {}, S.adj[a] || 0), r = h("input", { type: "range", min: -100, max: 100, value: S.adj[a] || 0, "aria-label": L(...names[a]), oninput: () => { let v = +r.value; if (Math.abs(v) < 3) v = 0; S.adj = { ...S.adj, [a]: v }; val.textContent = v; paint(); }, onchange: () => send({ do: "adjust", set: { [a]: S.adj[a] || 0 } }), ondblclick: () => { r.value = 0; r.oninput(); r.onchange(); } }); return h("label", { class: "row" }, h("span", {}, L(...names[a])), val, r); };
        const any = Object.values(S.adj).some(Boolean) || S.look !== "none"; return [looks, ADJ.map(row), h("button", { type: "button", class: "btn sm", disabled: !any, onclick: () => { S.adj = {}; S.look = "none"; send({ do: "many", say: "亮度和颜色还原 | Light and colour as they were", steps: [{ do: "look", look: "none" }, { do: "adjust", set: Object.fromEntries(ADJ.map((a) => [a, 0])) }] }); document.activeElement.blur(); panel.again(); paint(); } }, L("全部还原", "Put it all back"))];
      });
    },
    size() {
      if (crop) endCrop(true); if (tool !== "select") setTool("select");
      open("size", L("图片大小", "Picture size"), () => {
        const [w, hh] = outSize(), box = Math.max(Math.round(S.crop[2]), Math.round(S.crop[3])), r = S.crop[2] / S.crop[3], set = (long) => { long = clamp(Math.round(long), 1, 12000); S.long = long === box ? 0 : long; send({ do: "size", long }); document.activeElement.blur(); panel.again(); footer(); paint(); };
        const iw = h("input", { type: "number", min: 1, max: 12000, value: w, "aria-label": L("宽", "Width"), onchange: () => { const v = +iw.value; if (v > 0) set(r >= 1 ? v : v / r); } }), ih = h("input", { type: "number", min: 1, max: 12000, value: hh, "aria-label": L("高", "Height"), onchange: () => { const v = +ih.value; if (v > 0) set(r >= 1 ? v * r : v); } }); for (const i of [iw, ih]) i.onkeydown = (e) => { if (e.key === "Enter") i.blur(); };
        const exact = (a, c) => { const q = a / c, cw = r < q ? S.crop[2] : S.crop[3] * q, ch = cw / q; send({ do: "many", say: `大小改成 ${a} × ${c} | Size ${a} x ${c}`, steps: [{ do: "crop", box: [S.crop[0] + (S.crop[2] - cw) / 2, S.crop[1] + (S.crop[3] - ch) / 2, cw, ch] }, { do: "size", long: Math.max(a, c) }] }).then((ok) => { if (ok) ed.on.refresh().then(() => panel && panel.again()); }); };
        return [h("div", { class: "wh" }, h("label", {}, L("宽", "Width"), iw), h("span", {}, "×"), h("label", {}, L("高", "Height"), ih), h("small", {}, L("像素", "pixels"))), h("p", {}, L("宽和高一起变，图片不会变形。", "Width and height change together, so nothing is stretched.")), (S.long || box) > box ? h("p", { class: "warn" }, L("比原来大：不会更清楚，只是文件变大。", "Larger than it was: it does not get sharper, only the file grows.")) : null,
          h("b", {}, L("最长的一边", "Longest side")), h("div", { class: "im-chips" }, [[0, "原来大小", "As it was"], [3000, "3000"], [2000, "2000"], [1200, "1200 发消息", "1200 for a message"], [800, "800"]].filter(([v]) => !v || v < box).map(([v, z, e]) => h("button", { type: "button", "aria-pressed": String((S.long || 0) === v), onclick: () => set(v || box) }, L(z, e || z)))), h("b", {}, L("正好这么大（多出来的边会裁掉）", "Exactly this size (what sticks out is cut off)")), h("div", { class: "im-chips" }, [[1920, 1080, "投影", "Slides"], [1280, 720], [1080, 1080], [1080, 1440, "手机竖图", "Phone"]].map(([a, c, z, e]) => h("button", { type: "button", onclick: () => exact(a, c) }, `${a} × ${c}` + (z ? " " + L(z, e) : ""))))];
      });
    },
    layers() {
      const nm = { text: ["文字", "Text"], box: ["方框", "Box"], circle: ["圆圈", "Circle"], arrow: ["箭头", "Arrow"], line: ["直线", "Line"], bracket: ["括号", "Bracket"], num: ["序号", "Number"], shine: ["荧光笔", "Highlight"], hide: ["遮住的地方", "Hidden place"], tone: ["局部亮度", "Light for a part"], pic: ["图片", "Picture"] };
      open("layers", L("图上内容", "On the picture"), () => (S.layers.length ? [h("p", {}, L("上面的盖住下面的。", "The upper ones cover the lower ones.")), h("div", { class: "list" }, [...S.layers].reverse().map((q) => h("div", { class: "li" + (sel.includes(q.id) ? " on" : "") }, h("button", { type: "button", class: "nm", "aria-pressed": String(sel.includes(q.id)), onclick: (e) => { sel = e.shiftKey ? [...new Set([...sel, q.id])] : [q.id]; if (tool !== "select") setTool("select"); options(); paint(); } }, h("i", { html: svg(I[q.kind]), style: q.color ? `color:${q.color === "#FFFFFF" ? "var(--ink-4)" : q.color}` : null }), q.kind === "text" ? q.text.replace(/\n/g, " ").slice(0, 22) : L(...nm[q.kind]) + (q.kind === "num" ? " " + q.n : "")), b("up", L("往上一层", "One up"), () => { sel = [q.id]; order("up"); }), b("down", L("往下一层", "One down"), () => { sel = [q.id]; order("down"); }), b("bin", L("删除", "Delete"), () => remove([q.id])))))] : [h("p", {}, L("还没有加东西。左边选文字、箭头或方框，在图上点一下或拉一下。", "Nothing yet. Choose text, an arrow or a box, then click or drag on the picture."))]));
    },
    ai() { if (crop) endCrop(true); wish(); },
  };

  // ---------------------------------------------------------------- a wish in words
  let trialGone = null; function endTrial() { if (!trial) return; trial = null; if (trialGone) trialGone(); stage.classList.remove("trial"); options(); footer(); fit(); }
  function wish() {
    let said = "", got = null, busy = false, bad = "", asked_ = "";
    const run = async (more) => {
      const t = body.querySelector("textarea"); if (t) said = t.value; if (!said.trim()) { if (t) t.focus(); return; } trialGone = null; endTrial(); trialGone = () => { got = null; if (body.isConnected && !busy) show(); }; busy = true; bad = ""; got = null; asked_ = more || ""; show();
      flush(); await ed.line; const q = picked(); try { got = await api(`/api/edit/${ed.id}/image/say`, "POST", { wish: said, answer: more || "", area, ids: q.map((x) => x.id) }); if (got.state) { trial = got.state; sel = []; stage.classList.add("trial"); optKey = ""; } } catch (e) { bad = e.message; } busy = false; if (panel && panel.name === "ai") { show(); options(); footer(); fit(); } else endTrial();
    };
    const body = h("div", { class: "im-side" }), eg = [["把画面调亮一点", "Make it a bit brighter"], ["裁成 16:9", "Cut it to 16:9"], ["右上角加红色箭头指着门", "Add a red arrow at the door"], ["把牌子上的名字打码", "Hide the name on the plate"]];
    const show = () => {
      const t = h("textarea", { rows: 3, placeholder: L("想怎么改？比如：把牌子上的名字打码", "What should change? For example: hide the name on the plate"), "aria-label": L("想怎么改", "What should change"), value: said, oninput: () => { said = t.value; }, onkeydown: (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); run(); } } });
      const keep = async () => { const steps = got.steps, text = got.say; trial = null; stage.classList.remove("trial"); got = null; const ok = await send({ do: "many", steps, say: text }, "model"); if (ok) { said = ""; area = null; await ed.on.refresh(); toast(L("改好了，不满意可以撤销", "Done. Undo takes it back")); } show(); };
      body.replaceChildren(...[t, h("div", { class: "row2" }, h("button", { type: "button", class: "btn sm", "aria-pressed": String(!!area), onclick: () => { if (area) { area = null; show(); paint(); } else { endTrial(); setTool("area"); if (phone()) toast(L("在图上拉一个框", "Drag a frame on the picture")); } } }, area ? L("取消圈出的地方", "Drop the marked place") : L("圈出一块地方", "Mark a place")), h("button", { type: "button", class: "btn sm accent", disabled: busy, onclick: () => run() }, busy ? L("正在看", "Looking") : L("看看效果", "Show me"))),
        !got && !busy && !bad ? h("div", { class: "im-chips" }, eg.map(([z, e]) => h("button", { type: "button", onclick: () => { said = L(z, e); show(); body.querySelector("textarea").focus(); } }, L(z, e)))) : null, busy ? h("p", { role: "status" }, L("AI 在看图片和你说的话，一般要几秒到半分钟。", "The AI looks at the picture and your words. It takes some seconds, half a minute at most.")) : null, bad ? h("p", { class: "bad", role: "alert" }, bad) : null,
        got && got.ask ? h("div", { class: "im-card" }, h("b", {}, got.ask), h("div", { class: "im-chips" }, (got.choices || []).map((c) => h("button", { type: "button", onclick: () => run(c) }, c)))) : null, got && got.note ? h("p", { class: "warn" }, bi(got.note)) : null,
        got && got.steps ? h("div", { class: "im-card" }, h("b", {}, L("会这样改：", "It would do this:")), h("ol", {}, got.lines.map((l) => h("li", {}, bi(l)))), h("p", {}, L("图上已经画出来给你看，还没有算数。", "The picture shows it already. It does not count yet.")), h("div", { class: "row2" }, h("button", { type: "button", class: "btn sm accent", onclick: keep }, L("就这样改", "Keep it")), h("button", { type: "button", class: "btn sm", onclick: () => endTrial() }, L("不要", "No")))) : null,
        h("p", { class: "tiny" }, L("AI 只会用这里有的工具，不会重画照片。发给它的是现在看到的图，遮住的地方它也看不到。", "The AI only uses the tools you see here. It does not repaint the photo. It gets the picture as shown now, without what is hidden."))].filter(Boolean));
    };
    ed.side(L("让 AI 改", "Ask AI"), body); panel = { name: "ai", body, again: () => { if (body.isConnected && !busy) show(); } }; if (tool !== "select") setTool("select"); show(); railOn(); if (!phone()) body.querySelector("textarea").focus();
  }

  // ---------------------------------------------------------------- pictures in, pictures out
  async function addPics(files, p) {
    files = files.filter((f) => f && (/^image\//.test(f.type) || /\.(png|jpe?g|webp|bmp|gif|heic|tiff?)$/i.test(f.name))); if (!files.length) return toast(L("这不是图片", "That is not a picture"), true); flush();
    for (const f of files) try {
      const r = await api(`/api/edit/${ed.id}/image/pic`, "POST", f, true), [cx, cy, cw, ch] = S.crop, k = Math.min(1, cw * .6 / r.w, ch * .6 / r.h), w = r.w * k, hh = r.h * k, mid = p ? toPic(p) : toPic([stage.clientWidth / 2, stage.clientHeight / 2]);
      if (tool !== "select") setTool("select"); await picture(picUrl(r.src)).wait; add({ kind: "pic", src: r.src, share: 1, rot: 0, w, h: hh, x: clamp(mid[0] - w / 2, cx, Math.max(cx, cx + cw - w)), y: clamp(mid[1] - hh / 2, cy, Math.max(cy, cy + ch - hh)) });
    } catch (e) { toast(e.message, true); }
  }
  const typing = (t) => t && t.closest && t.closest("input, textarea, select, [contenteditable]"), MARK = "application/x-ds-image"; let kept = null;
  async function copyAll() { try { await navigator.clipboard.write([new ClipboardItem({ "image/png": ed.line.then(() => fetch(`/api/edit/${ed.id}/image/out.png`)).then((r) => { if (!r.ok) throw new Error(); return r.blob(); }) })]); toast(L("整张图已复制，可以粘贴到聊天或文档里", "The picture is copied. Paste it into a chat or a document")); } catch (e) { toast(L("没有复制成功，请用下载", "It was not copied. Please use Download"), true); } }
  const onCopy = (e) => { if (typing(e.target) || String(getSelection())) return; e.preventDefault(); flush(); const q = picked(); if (!q.length) { copyAll(); return; } kept = JSON.stringify({ id: ed.id, layers: q }); e.clipboardData.setData(MARK, kept); const t = q.filter((x) => x.kind === "text").map((x) => x.text).join("\n"); if (t) e.clipboardData.setData("text/plain", t); if (e.type === "cut") remove(); else toast(L("已复制，Ctrl+V 再放一个", "Copied. Ctrl+V puts another one")); };
  const onPaste = (e) => {
    if (typing(e.target) || crop) return; const d = e.clipboardData, files = [...d.files], own = d.getData(MARK); if (own) { e.preventDefault(); const j = JSON.parse(own), far_ = 24 / view.k; if (j.id !== ed.id && j.layers.some((q) => q.kind === "pic")) toast(L("图片层只能在同一张图里复制", "Picture layers can only be copied inside one picture"), true); return paste(j.layers.filter((q) => j.id === ed.id || q.kind !== "pic"), far_, far_); }
    if (files.length) { e.preventDefault(); return addPics(files); } const t = d.getData("text/plain").trim(); if (!t) return; e.preventDefault(); const [x, y] = toPic([stage.clientWidth / 2, stage.clientHeight / 2]), q = { ...newText([0, 0]), text: t.slice(0, 2000) }; q.w = 0; if (lay(q).w > S.crop[2] * .7) q.w = Math.round(S.crop[2] * .6); const z = lay(q); q.x = x - z.w / 2; q.y = y - z.h / 2; add(q);
  };
  document.addEventListener("copy", onCopy); document.addEventListener("cut", onCopy); document.addEventListener("paste", onPaste);
  stage.ondragover = (e) => { if ([...e.dataTransfer.items].some((i) => i.kind === "file")) { e.preventDefault(); stage.classList.add("over"); } }; stage.ondragleave = () => stage.classList.remove("over"); stage.ondrop = (e) => { e.preventDefault(); stage.classList.remove("over"); addPics([...e.dataTransfer.files], pos(e)); };

  /** The download: what kind, how good, how large it gets. The file is made first, so its size is the true one. */
  async function save(from) {
    flush(); endTrial(); await ed.line; let fmt = pen.fmt || (V.info.format === "JPEG" ? "jpg" : "png"), q = pen.q || 90, made = null, turn = 0; const KIND = [["png", "PNG", "最清楚，截图和文字用这个", "Sharpest. For screenshots and text"], ["jpg", "JPG", "照片用这个，文件小", "For photos. A small file"], ["webp", "WebP", "更小，老软件可能打不开", "Smaller still. Old programs may not open it"], ["pdf", "PDF", "一页 A4，可以直接打印", "One A4 page, ready to print"], ["pptx", "放进幻灯片", "文字、箭头、方框在 PowerPoint 里还能改", "Text, arrows and boxes stay editable in PowerPoint", "On a slide"]];
    const sizeLine = h("p", { class: "big", role: "status" }), hint = h("p"), go = h("button", { type: "button", class: "btn accent", onclick: () => { if (!made) return; const a = h("a", { href: URL.createObjectURL(made.blob), download: made.name }); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); unpop(); } }, L("下载", "Download")), here = h("button", { type: "button", class: "btn", hidden: true, onclick: async () => { try { const r = await api(`/api/edit/${ed.id}/image/slide`, "POST", {}); if (r.id) { unpop(); location.hash = "#/" + r.id; } else { here.hidden = true; toast(L("这里还没有幻灯片编辑器，请下载后用 PowerPoint 打开", "There is no slide editor here. Download it and open it in PowerPoint"), true); } } catch (e) { toast(e.message, true); } } }, L("在这里打开接着改", "Open it here"));
    const val = h("output", {}, q), rng = h("input", { type: "range", min: 40, max: 97, value: q, "aria-label": L("清晰程度", "Quality"), oninput: () => { val.textContent = rng.value; }, onchange: () => { q = pen.q = +rng.value; keepPen(); make(); } }), qrow = h("label", { class: "row" }, h("span", {}, L("清晰程度", "Quality")), val, rng);
    const kinds = h("div", { class: "im-fmt", role: "radiogroup", "aria-label": L("文件种类", "Kind of file") }, KIND.map(([k, n, , , en]) => h("button", { type: "button", role: "radio", "data-fmt": k, onclick: () => { fmt = k; if (k !== "pptx") { pen.fmt = k; keepPen(); } make(); } }, en ? L(n, en) : n)));
    const info = V.info, gone = info.place && info.camera ? L("原图里的拍摄地点、时间和相机信息不会带出去。", "The place, time and camera noted in the original stay behind.") : info.place ? L("原图里的拍摄地点不会带出去。", "The place noted in the original stays behind.") : info.camera ? L("原图里的时间和相机信息不会带出去。", "The time and camera noted in the original stay behind.") : L("文件里只有这张图，没有别的信息。", "The file holds the picture and nothing else.");
    async function make() {
      const n = ++turn, k = KIND.find((x) => x[0] === fmt); made = null; go.disabled = true; kinds.querySelectorAll("button").forEach((x) => x.setAttribute("aria-checked", String(x.dataset.fmt === fmt))); hint.textContent = L(k[2], k[3]); qrow.hidden = fmt !== "jpg" && fmt !== "webp"; here.hidden = fmt !== "pptx"; const [w, hh] = outSize(); sizeLine.textContent = `${w} × ${hh} ` + L("像素，正在算大小", "pixels, working out the size");
      try { const r = await fetch(`/api/edit/${ed.id}/image/out.${fmt}?q=${q}`); if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error((((j.detail || {}).error || "").split(" | ")[L(0, 1)]) || L("没有做成，请再试一次", "That did not work, please try again")); } const blob = await r.blob(); if (n !== turn) return; const name = decodeURIComponent((r.headers.get("content-disposition") || "").split("''")[1] || "picture." + fmt); made = { blob, name }; go.disabled = false; const kb = blob.size / 1024; sizeLine.textContent = (fmt === "pdf" ? L("一页 A4，", "One A4 page, ") : fmt === "pptx" ? L("一页幻灯片，", "One slide, ") : `${w} × ${hh} ` + L("像素，", "pixels, ")) + (kb < 1000 ? `${Math.max(1, Math.round(kb))} KB` : `${(kb / 1024).toFixed(1)} MB`); }
      catch (e) { if (n === turn) sizeLine.textContent = e.message; }
    }
    const holes = (S.layers.some((x) => x.kind === "hide") ? L("遮住的地方在文件里已经真的去掉了。", "What is hidden is really gone from the file.") + " " : "") + gone; const n = pop(from, h("div", { class: "im-save" }, kinds, hint, qrow, sizeLine, h("div", { class: "row2" }, go, here), h("p", { class: "tiny" }, holes))); n.setAttribute("role", "dialog"); n.setAttribute("aria-label", L("下载", "Download")); await make(); if (popped === n && !go.disabled) go.focus();
  }

  // ---------------------------------------------------------------- foot, keys, end
  const F = {}; function footer() {
    if (!S || !V) return; const [w, hh] = outSize(); if (!F.size) { F.size = h("span"); F.pc = h("button", { type: "button", class: "pc", title: L("看全图", "Fit"), "aria-label": L("看全图", "Fit"), onclick: () => fit() }); const cmp = b(`${svg(I.eye)}<span>${L("按住看原图", "Hold to see the original")}</span>`, L("按住看原图", "Hold to see the original"), null, { class: "im-b im-cmp" }), on = (v) => () => { if (hold === v) return; hold = v; cmp.setAttribute("aria-pressed", String(v)); paint(); }; cmp.onpointerdown = (e) => { cmp.setPointerCapture(e.pointerId); on(true)(); }; cmp.onpointerup = cmp.onpointercancel = cmp.onblur = on(false); cmp.onkeydown = (e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); on(true)(); } }; cmp.onkeyup = on(false); cmp.oncontextmenu = (e) => e.preventDefault(); foot.replaceChildren(F.size, cmp, h("span", { class: "sp" }), b("minus", L("缩小", "Zoom out"), () => zoom(view.k / 1.25)), F.pc, b("plus", L("放大", "Zoom in"), () => zoom(view.k * 1.25)), b(`<span>${L("全图", "Fit")}</span>`, L("看全图 Ctrl+0", "Fit Ctrl+0"), () => fit())); }
    F.size.textContent = `${w} × ${hh} ` + L("像素", "px"); F.pc.textContent = Math.round(view.k * 100) + "%";
  }
  function key(e) {
    if (!S) return false; const inField = typing(e.target), mod = e.ctrlKey || e.metaKey, k = e.key.toLowerCase(); if (e.isComposing || e.keyCode === 229) return false; if (e.target.closest && e.target.closest(".im-type")) return false;
    if (e.key === "Escape") { if (popped) { unpop(); return true; } if (drag) { stop(true); return true; } if (crop) { endCrop(false); return true; } if (trial) { endTrial(); return true; } if (tool !== "select") { setTool("select"); return true; } if (sel.length) { sel = []; options(); paint(); return true; } return false; }
    if (inField && e.target.type !== "range") return false;
    if (e.key === "Enter" && crop && !(e.target.closest && e.target.closest("button"))) { endCrop(true); return true; } const free = !(e.target.closest && e.target.closest("button, .e-side, .im-pop, .e-top")); 
    if (mod && k === "0") { fit(); return true; } if (mod && (k === "=" || k === "+")) { zoom(view.k * 1.25); return true; } if (mod && k === "-") { zoom(view.k / 1.25); return true; } if (mod && k === "d" && sel.length) { twice(); return true; } if (mod && k === "a" && !crop && !inField) { sel = S.layers.map((q) => q.id); options(); paint(); return true; }
    if (e.key === " " && free) { space = true; stage.style.cursor = "grab"; return true; } if ((e.key === "Delete" || e.key === "Backspace") && sel.length && !inField) { remove(); return true; } if (mod || inField) return false;
    const a = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]; if (a && free && !trial) { const n = e.shiftKey ? 10 : 1; if (crop) { crop.crop = fitCrop(cur(), [crop.crop[0] + a[0] * n, crop.crop[1] + a[1] * n, crop.crop[2], crop.crop[3]]); crop.wish = [...crop.crop]; paint(); return true; } if (sel.length) { push(a[0] * n, a[1] * n); return true; } }
    if (e.key === "Enter" && free && sel.length === 1 && byId(sel[0]).kind === "text") { startEdit(byId(sel[0])); return true; }
    if (e.key === "Tab" && document.activeElement === stage && S.layers.length && !crop) { const i = S.layers.findIndex((q) => q.id === sel[0]), n = i + (e.shiftKey ? -1 : 1); if (sel.length && (n < 0 || n >= S.layers.length)) { sel = []; options(); paint(); return false; } sel = [S.layers[sel.length ? n : e.shiftKey ? S.layers.length - 1 : 0].id]; options(); paint(); say(S.layers.find((q) => q.id === sel[0]).text || L("第 " + (S.layers.findIndex((q) => q.id === sel[0]) + 1) + " 个", "Number " + (S.layers.findIndex((q) => q.id === sel[0]) + 1))); return true; } return false;
  }
  const keyup = (e) => { if (e.key === " ") { space = false; stage.style.cursor = "default"; } }, lost = () => { space = false; hold = false; paint(); }; addEventListener("keyup", keyup); addEventListener("blur", lost);
  const sized = new ResizeObserver(() => { if (S && picture(`/api/edit/${ed.id}/image/base`).ready) { if (fitted) fit(); else paint(); } }); sized.observe(stage);
  railDraw();
  return { refresh, key, flush, save, leave() { dead = true; clearTimeout(later); clearTimeout(nudge); sized.disconnect(); watch.disconnect(); unpop(); document.removeEventListener("copy", onCopy); document.removeEventListener("cut", onCopy); document.removeEventListener("paste", onPaste); removeEventListener("keyup", keyup); removeEventListener("blur", lost); removeEventListener("pointerdown", away, true); }, get now() { return { S, view, sel, tool, crop, edit, trial, area }; }, shot, lay, fit, zoom };
});
