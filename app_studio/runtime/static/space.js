/* App runtime 3D view: boxes and cylinders on a floor, drawn as SVG, no library, no network. Fixed code shipped in every app.
   Space.draw(host, things, opts)   things: [{x, y, z, w, d, h, label, shape, cls, tip, open}] in one unit; x, y are the corner on the
   floor (x to the right, y away from you: as on a floor plan), z the height above it. Drag turns it, the buttons turn, zoom and look from above. opts: words, height, floor, stl, name.
   Order of drawing: two things that a flat wall can part are drawn far side first (exact for boxes that do not cut into each other). */
(function () {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg';
  function el(tag, attrs, parent) {
    var e = document.createElementNS(NS, tag);
    for (var k in attrs) if (attrs[k] !== undefined && attrs[k] !== null) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function ring(t, n) {              /* the outline of a cylinder seen from above */
    var out = [];
    for (var i = 0; i < n; i++) { var a = i / n * Math.PI * 2; out.push([t.x + t.w / 2 + Math.cos(a) * t.w / 2, t.y + t.d / 2 + Math.sin(a) * t.d / 2]); }
    return out;
  }
  function inFront(a, b, sx, sy) {   /* 1: a hides b, -1: b hides a, 0: neither */
    var e = 1e-6;
    if (a.z >= b.z + b.h - e) return 1; if (b.z >= a.z + a.h - e) return -1;
    if (Math.abs(sx) > 1e-4) { if (a.x >= b.x + b.w - e) return sx > 0 ? 1 : -1; if (b.x >= a.x + a.w - e) return sx > 0 ? -1 : 1; }
    if (Math.abs(sy) > 1e-4) { if (a.y >= b.y + b.d - e) return sy > 0 ? 1 : -1; if (b.y >= a.y + a.d - e) return sy > 0 ? -1 : 1; }
    return 0;
  }
  function order(ts, sx, sy, boxOf) {
    var n = ts.length, before = ts.map(function () { return []; }), bb = ts.map(boxOf);
    for (var i = 0; i < n; i++) for (var j = i + 1; j < n; j++) {
      if (bb[i][2] < bb[j][0] || bb[j][2] < bb[i][0] || bb[i][3] < bb[j][1] || bb[j][3] < bb[i][1]) continue;   /* apart on the screen */
      var f = inFront(ts[i], ts[j], sx, sy);
      if (f > 0) before[i].push(j); else if (f < 0) before[j].push(i);
    }
    var state = new Array(n).fill(0), out = [];
    function visit(i) { if (state[i]) return; state[i] = 1; before[i].forEach(visit); out.push(ts[i]); }
    for (var k = 0; k < n; k++) visit(k);
    return out;
  }
  function draw(host, things, o) {
    var W = o.words || {}, ts = things.filter(function (t) { return t.w > 0 && t.d > 0 && t.h > 0; });
    var x0 = Math.min.apply(null, ts.map(function (t) { return t.x; })), x1 = Math.max.apply(null, ts.map(function (t) { return t.x + t.w; }));
    var y0 = Math.min.apply(null, ts.map(function (t) { return t.y; })), y1 = Math.max.apply(null, ts.map(function (t) { return t.y + t.d; }));
    var z1 = Math.max.apply(null, ts.map(function (t) { return t.z + t.h; }));
    var size = Math.max(x1 - x0, y1 - y0, z1), pad = o.floor === false ? 0 : size * 0.06, cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
    var view = { yaw: 0.62, pitch: 0.62, zoom: 1 };
    var svg = el('svg', { class: 'space', role: 'img', 'aria-label': o.name || '3D', height: o.height || 440 });
    var say = document.createElement('p'); say.className = 'note space-say'; say.textContent = W.hint || '';
    var bar = document.createElement('div'); bar.className = 'space-bar';
    [[W.left, function () { view.yaw += 0.4; }], [W.right, function () { view.yaw -= 0.4; }], [W.bigger, function () { view.zoom = Math.min(6, view.zoom * 1.25); }],
      [W.smaller, function () { view.zoom = Math.max(0.4, view.zoom / 1.25); }], [W.above, function () { view.pitch = view.pitch > 1.4 ? 0.62 : 1.5; }]].forEach(function (b) {
      var x = document.createElement('button'); x.type = 'button'; x.className = 'small'; x.textContent = b[0]; x.addEventListener('click', function () { b[1](); paint(); }); bar.appendChild(x);
    });
    if (o.stl) {
      var s = document.createElement('button'); s.type = 'button'; s.className = 'small primary'; s.textContent = W.stl;
      s.addEventListener('click', function () { save((o.name || 'shape') + '.stl', stl(ts)); }); bar.appendChild(s);
    }
    host.appendChild(bar); host.appendChild(svg); host.appendChild(say);
    function paint() {
      var wpx = host.clientWidth || 700, hpx = +(o.height || 440);
      svg.setAttribute('width', wpx); svg.setAttribute('viewBox', '0 0 ' + wpx + ' ' + hpx); svg.textContent = '';
      var ca = Math.cos(view.yaw), sa = Math.sin(view.yaw), cp = Math.cos(view.pitch), sp = Math.sin(view.pitch);
      function raw(x, y, z) { var X = x - cx, Y = cy - y; return [X * ca - Y * sa, (X * sa + Y * ca) * sp - z * cp]; }
      var c = []; [x0 - pad, x1 + pad].forEach(function (x) { [y0 - pad, y1 + pad].forEach(function (y) { [0, z1].forEach(function (z) { c.push(raw(x, y, z)); }); }); });
      var mx = c.map(function (p) { return p[0]; }), my = c.map(function (p) { return p[1]; });
      var k = Math.min((wpx - 40) / (Math.max.apply(null, mx) - Math.min.apply(null, mx)), (hpx - 40) / (Math.max.apply(null, my) - Math.min.apply(null, my))) * view.zoom;
      var ox = wpx / 2 - (Math.max.apply(null, mx) + Math.min.apply(null, mx)) / 2 * k, oy = hpx / 2 - (Math.max.apply(null, my) + Math.min.apply(null, my)) / 2 * k;
      function P(x, y, z) { var r = raw(x, y, z); return [ox + r[0] * k, oy + r[1] * k]; }
      function pts(a) { return a.map(function (p) { return p[0].toFixed(1) + ',' + p[1].toFixed(1); }).join(' '); }
      if (o.floor !== false) {
        el('polygon', { class: 'floor', points: pts([P(x0 - pad, y0 - pad, 0), P(x1 + pad, y0 - pad, 0), P(x1 + pad, y1 + pad, 0), P(x0 - pad, y1 + pad, 0)]) }, svg);
        var step = Math.pow(10, Math.floor(Math.log(size) / Math.LN10)); if (size / step < 3) step /= 2; else if (size / step > 12) step *= 2;
        var g = el('g', { class: 'fgrid' }, svg), v;
        for (v = Math.ceil((x0 - pad) / step) * step; v <= x1 + pad; v += step) { var a = P(v, y0 - pad, 0), b = P(v, y1 + pad, 0); el('line', { x1: a[0], y1: a[1], x2: b[0], y2: b[1] }, g); }
        for (v = Math.ceil((y0 - pad) / step) * step; v <= y1 + pad; v += step) { a = P(x0 - pad, v, 0); b = P(x1 + pad, v, 0); el('line', { x1: a[0], y1: a[1], x2: b[0], y2: b[1] }, g); }
      }
      function screen(t) {
        var xs = [], ys = [];
        [t.x, t.x + t.w].forEach(function (x) { [t.y, t.y + t.d].forEach(function (y) { [t.z, t.z + t.h].forEach(function (z) { var p = P(x, y, z); xs.push(p[0]); ys.push(p[1]); }); }); });
        return [Math.min.apply(null, xs), Math.min.apply(null, ys), Math.max.apply(null, xs), Math.max.apply(null, ys)];
      }
      var faces = [], names = [];
      order(ts, sa, -ca, screen).forEach(function (t, at) {
        var g = el('g', { class: 'thing ' + (t.cls || 'c0'), tabindex: t.open ? '0' : null, role: t.open ? 'link' : null, 'aria-label': t.label }, svg), top = t.z + t.h;
        el('title', {}, g).textContent = t.tip || t.label || '';
        function face(p, shade, side) { faces.push([at, p]); el('polygon', { class: side ? 'fc side' : 'fc', points: pts(p) }, g); if (shade) el('polygon', { class: 'sh', opacity: shade, points: pts(p) }, g); }
        if (t.shape === 'cylinder') {
          var r = ring(t, 28);
          r.forEach(function (p, i) {
            var q = r[(i + 1) % r.length], nx = (p[0] + q[0]) / 2 - t.x - t.w / 2, ny = (p[1] + q[1]) / 2 - t.y - t.d / 2;
            var near = nx * sa - ny * ca; if (near <= 0) return;
            var side = (nx * ca + ny * sa) / Math.hypot(nx, ny);
            face([P(p[0], p[1], t.z), P(q[0], q[1], t.z), P(q[0], q[1], top), P(p[0], p[1], top)], 0.16 + 0.14 * side, true);
          });
          face(r.map(function (p) { return P(p[0], p[1], top); }), 0);
        } else {
          var X = sa > 0 ? t.x + t.w : t.x, Y = ca > 0 ? t.y : t.y + t.d;
          if (cp > 0.02) {
            face([P(X, t.y, t.z), P(X, t.y + t.d, t.z), P(X, t.y + t.d, top), P(X, t.y, top)], 0.3);
            face([P(t.x, Y, t.z), P(t.x + t.w, Y, t.z), P(t.x + t.w, Y, top), P(t.x, Y, top)], 0.14);
          }
          face([P(t.x, t.y, top), P(t.x + t.w, t.y, top), P(t.x + t.w, t.y + t.d, top), P(t.x, t.y + t.d, top)], 0);
        }
        var m = P(t.x + t.w / 2, t.y + t.d / 2, top), l = P(t.x, t.y + t.d / 2, top), rr = P(t.x + t.w, t.y + t.d / 2, top), u = P(t.x + t.w / 2, t.y, top), dd = P(t.x + t.w / 2, t.y + t.d, top);
        var room = Math.max(Math.abs(rr[0] - l[0]), Math.abs(dd[0] - u[0])), chars = String(t.label || '').replace(/[\u3000-\u9fff]/g, 'xx').length;
        if (t.label && room > chars * 6 + 4) names.push([at, m, t.label]);
        if (t.open) { g.addEventListener('click', function () { if (!moved) t.open(); }); g.addEventListener('keydown', function (e) { if (e.key === 'Enter') t.open(); }); }
        g.addEventListener('pointerenter', function () { say.textContent = t.tip || t.label || ''; });
      });
      names.forEach(function (n) {      /* a name shows only where nothing in front covers it */
        var hid = faces.some(function (f) {
          if (f[0] <= n[0]) return false;
          for (var i = 0, j = f[1].length - 1, inside = false; i < f[1].length; j = i++) {
            var a = f[1][i], b = f[1][j];
            if ((a[1] > n[1][1]) !== (b[1] > n[1][1]) && n[1][0] < (b[0] - a[0]) * (n[1][1] - a[1]) / (b[1] - a[1]) + a[0]) inside = !inside;
          }
          return inside;
        });
        if (!hid) el('text', { x: n[1][0], y: n[1][1] + 4, 'text-anchor': 'middle', class: 'sl' }, svg).textContent = n[2];
      });
    }
    var from = null, moved = false;
    svg.addEventListener('pointerdown', function (e) { from = [e.clientX, e.clientY, view.yaw, view.pitch]; moved = false; });
    window.addEventListener('pointermove', function (e) {
      if (!from || !svg.isConnected) return;
      var dx = e.clientX - from[0], dy = e.clientY - from[1];
      if (Math.abs(dx) + Math.abs(dy) > 4) moved = true;
      if (!moved) return;
      view.yaw = from[2] - dx * 0.008; view.pitch = Math.max(0.12, Math.min(1.5, from[3] + dy * 0.006)); paint();
    });
    window.addEventListener('pointerup', function () { from = null; });
    window.addEventListener('resize', function () { if (svg.isConnected) paint(); });
    paint();
  }
  /* binary STL: every thing as its own closed shell, in the unit of the data */
  function stl(ts) {
    var tri = [];
    ts.forEach(function (t) {
      var r = t.shape === 'cylinder' ? ring(t, 96) : [[t.x, t.y], [t.x + t.w, t.y], [t.x + t.w, t.y + t.d], [t.x, t.y + t.d]], a = t.z, b = t.z + t.h;
      for (var i = 0; i < r.length; i++) {
        var p = r[i], q = r[(i + 1) % r.length];
        tri.push([[p[0], p[1], a], [q[0], q[1], a], [q[0], q[1], b]], [[p[0], p[1], a], [q[0], q[1], b], [p[0], p[1], b]]);
        if (i > 0 && i < r.length - 1) tri.push([[r[0][0], r[0][1], b], [p[0], p[1], b], [q[0], q[1], b]], [[r[0][0], r[0][1], a], [q[0], q[1], a], [p[0], p[1], a]]);
      }
    });
    var v = new DataView(new ArrayBuffer(84 + tri.length * 50)), at = 84;
    v.setUint32(80, tri.length, true);
    tri.forEach(function (f) {
      var u = [0, 1, 2].map(function (i) { return f[1][i] - f[0][i]; }), w = [0, 1, 2].map(function (i) { return f[2][i] - f[0][i]; });
      var n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]], len = Math.hypot(n[0], n[1], n[2]) || 1;
      n.map(function (x) { return x / len; }).concat(f[0], f[1], f[2]).forEach(function (x) { v.setFloat32(at, x, true); at += 4; });
      at += 2;
    });
    return v.buffer;
  }
  function save(name, buf) {
    var a = document.createElement('a'), u = URL.createObjectURL(new Blob([buf], { type: 'model/stl' }));
    a.href = u; a.download = name.replace(/[\\/:*?"<>|]/g, ' '); document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(u); }, 2000);
  }
  window.Space = { draw: draw, stl: stl, order: order };
})();
