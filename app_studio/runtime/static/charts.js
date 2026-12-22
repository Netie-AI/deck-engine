/* App runtime charts: SVG, no library, no network. Fixed code shipped in every app.
   Charts.draw(el, kind, rows, opts) where rows are query rows and opts:
     x        category or date column (bar, hbar, line, area, stacked, funnel, bullet, waterfall, heatmap)
     y        one or more value columns (array)
     series   a column that splits rows into series (long format; pivoted here)
     y2       heatmap: the second category column; scatter: the y value column
     size     scatter: bubble size column; label: a label column
     target   bullet: the target column
     fmt      value format (number, int, money, percent, pct100), cur (currency code), lang, decimals (fixed digits)
     xLabel, yLabel  axis titles; labels {column: words}; targetLabel  the bullet's word for its target
   Month (YYYY-MM), date and week categories print as Jan / 3 Jan / W01 with the year under the first and at
   each change of year. Every mark has a <title> tooltip with the exact value. */
(function () {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg';
  var PAL = 8;

  function el(tag, attrs, parent) {
    var e = document.createElementNS(NS, tag);
    for (var k in attrs) if (attrs[k] !== undefined && attrs[k] !== null) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function text(parent, x, y, s, cls, anchor) {
    var t = el('text', { x: x, y: y, 'class': cls || 'ct', 'text-anchor': anchor || 'start' }, parent);
    t.textContent = s;
    return t;
  }
  function tip(node, s) { var t = el('title', {}, node); t.textContent = s; }
  function num(v) { return v === null || v === undefined || v === '' ? null : (typeof v === 'number' ? v : Number(v)); }

  function fmtFactory(o) {
    var lang = o.lang === 'zh' ? 'zh-CN' : 'en';
    var f = o.fmt || 'number';
    var make = function (oo) { return fmtFactory(oo); };
    var dec = o.decimals === undefined || o.decimals === null ? null : Math.max(0, Math.min(4, o.decimals | 0));
    var fn = function (v, compact) {
      if (v === null || v === undefined || isNaN(v)) return '-';
      var big = compact && Math.abs(v) >= 10000;
      var opt = { maximumFractionDigits: Math.abs(v) < 10 && !Number.isInteger(v) ? 2 : (Math.abs(v) < 100 ? 1 : 0) };
      if (dec !== null) { opt.minimumFractionDigits = dec; opt.maximumFractionDigits = dec; }
      var pd = dec !== null ? { minimumFractionDigits: dec, maximumFractionDigits: dec } : { maximumFractionDigits: 1 };
      if (f === 'percent') return new Intl.NumberFormat(lang, Object.assign({ style: 'percent' }, pd)).format(v);
      if (f === 'pct100') return new Intl.NumberFormat(lang, pd).format(v) + '%';
      if (f === 'money') {
        if (o.cur) { opt.style = 'currency'; opt.currency = o.cur; opt.currencyDisplay = 'narrowSymbol'; if (!compact && dec === null) { var cents = Math.abs(v) < 100 && !Number.isInteger(v); opt.maximumFractionDigits = opt.minimumFractionDigits = cents ? 2 : 0; } }
        if (opt.minimumFractionDigits === undefined) opt.minimumFractionDigits = 0;
      }
      if (f === 'int') { opt.maximumFractionDigits = 0; if (opt.minimumFractionDigits) opt.minimumFractionDigits = 0; }
      if (big) {
        /* compact: an axis tick keeps one digit (its step decides the rest); a value label keeps at least
           3 significant digits so 13,050 and 13,420 read 13.1K and 13.4K, not 13K twice */
        opt.notation = 'compact'; opt.minimumFractionDigits = 0; opt.maximumFractionDigits = o._cd || 1;
        if (!o._tick) { opt.maximumSignificantDigits = 3; opt.roundingPriority = 'morePrecision'; }
      }
      try { return new Intl.NumberFormat(lang, opt).format(v); } catch (e) { return String(v); }
    };
    /* an axis formatter: as many digits as the tick step needs, the same on every tick */
    fn.ticks = function (step, cd) {
      var unit = f === 'percent' ? step * 100 : step, d = 0;
      while (d < 4 && Math.abs(unit * Math.pow(10, d) - Math.round(unit * Math.pow(10, d))) > 1e-6) d++;
      return make(Object.assign({}, o, { decimals: d, _tick: true, _cd: cd }));
    };
    return fn;
  }

  function nice(min, max, n) {
    if (min === max) { if (max === 0) return { lo: 0, hi: 1, step: 0.25 }; min = Math.min(0, min); max = max * 1.1; }
    var span = max - min, raw = span / (n || 5), mag = Math.pow(10, Math.floor(Math.log10(raw))), r = raw / mag;
    var step = (r <= 1 ? 1 : r <= 2 ? 2 : r <= 5 ? 5 : 10) * mag;
    return { lo: Math.floor(min / step) * step, hi: Math.ceil(max / step) * step, step: step };
  }

  /* labels that share a long prefix (2026-W01, 2026-W02 ...) lose it when they would not fit */
  function shorten(cats) {
    if (cats.length < 3) return cats;
    var p = cats[0];
    cats.forEach(function (c) { while (p && c.indexOf(p) !== 0) p = p.slice(0, -1); });
    var cut = Math.max(p.lastIndexOf('-'), p.lastIndexOf('/'), p.lastIndexOf(' '));
    return cut >= 3 ? cats.map(function (c) { return c.slice(cut + 1); }) : cats;
  }

  /* rows -> {cats, series:[{name, vals}]} ; long format (series column) is pivoted */
  function shape(rows, o) {
    var x = o.x, ys = o.y || [], cats = [], idx = {}, series = [];
    if (o.series) {
      var sIdx = {};
      rows.forEach(function (r) {
        var c = String(r[x] === null ? '' : r[x]), s = String(r[o.series] === null ? '' : r[o.series]);
        if (!(c in idx)) { idx[c] = cats.length; cats.push(c); }
        if (!(s in sIdx)) { sIdx[s] = series.length; series.push({ name: s, vals: [] }); }
      });
      series.forEach(function (s) { s.vals = cats.map(function () { return null; }); });
      rows.forEach(function (r) {
        var c = idx[String(r[x] === null ? '' : r[x])], s = sIdx[String(r[o.series] === null ? '' : r[o.series])];
        var v = num(r[ys[0]]);
        series[s].vals[c] = (series[s].vals[c] || 0) + (v || 0);
      });
    } else {
      rows.forEach(function (r) { cats.push(String(r[x] === null ? '' : r[x])); });
      series = ys.map(function (y) { return { name: (o.labels && o.labels[y]) || y, vals: rows.map(function (r) { return num(r[y]); }) }; });
    }
    return { cats: cats, series: series };
  }

  function frame(host, h) {
    var w = Math.max(260, Math.floor(host.clientWidth || 600));
    var svg = el('svg', { viewBox: '0 0 ' + w + ' ' + h, width: '100%', height: h, role: 'img', 'class': 'chart' });
    host.appendChild(svg);
    return { svg: svg, w: w, h: h };
  }

  function legend(host, names) {
    if (names.length < 2) return;
    var lg = document.createElement('div');
    lg.className = 'legend';
    names.forEach(function (n, i) {
      var s = document.createElement('span');
      var dot = document.createElement('i');
      dot.className = 'c' + (i % PAL);
      s.appendChild(dot);
      s.appendChild(document.createTextNode(n));
      lg.appendChild(s);
    });
    host.appendChild(lg);
  }

  /* text width in Latin character units (about 0.55 em each, 7px at the 12px label size): a CJK or
     full-width character is about 1 em, so it counts 1.8. Every margin, wrap and trim measures with this. */
  function cw(c) { return (c >= 0x3000 && c <= 0x9fff) || (c >= 0xff00 && c <= 0xffef) ? 1.8 : 1; }
  function units(s) { s = String(s); var u = 0; for (var i = 0; i < s.length; i++) u += cw(s.charCodeAt(i)); return u; }
  /* the longest start of s that fits in n units (at least one character) */
  function fit(s, n) {
    var u = 0, i = 0;
    for (; i < s.length; i++) { var w = cw(s.charCodeAt(i)); if (u + w > n) break; u += w; }
    return s.slice(0, Math.max(1, i));
  }
  function trim(s, n) { s = String(s); return units(s) > n ? fit(s, Math.max(1, n - 1)) + '\u2026' : s; }

  /* category labels: months, dates and weeks get a short name plus the year (drawn at each change of year) */
  var MON = /^(\d{4})-(\d{2})$/, DAY = /^(\d{4})-(\d{2})-(\d{2})$/, WEEK = /^(\d{4})-?W(\d{1,2})$/i;
  function catLabels(cats, o) {
    var zh = o.lang === 'zh', loc = zh ? 'zh-CN' : 'en';
    /* the year line: 2026 in English, 2026 plus the year character in Chinese */
    var yr = function (y) { return zh ? y + '\u5e74' : y; };
    function every(re) { return cats.length > 0 && cats.every(function (c) { return re.test(c); }); }
    try {
      if (every(MON)) {
        var mf = new Intl.DateTimeFormat(loc, { month: 'short', timeZone: 'UTC' });
        return cats.map(function (c) { var m = MON.exec(c); return { a: mf.format(new Date(Date.UTC(+m[1], +m[2] - 1, 1))), y: yr(m[1]) }; });
      }
      if (every(DAY)) {
        var df = new Intl.DateTimeFormat(loc, { month: 'short', day: 'numeric', timeZone: 'UTC' });
        return cats.map(function (c) { var m = DAY.exec(c); return { a: df.format(new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]))), y: yr(m[1]) }; });
      }
    } catch (e) { /* fall through to plain labels */ }
    if (every(WEEK)) return cats.map(function (c) { var m = WEEK.exec(c); return { a: 'W' + ('0' + m[2]).slice(-2), y: yr(m[1]) }; });
    return cats.map(function (c) { return { a: c, y: '' }; });
  }
  /* a period with its year on one line: Oct 2026 in English; in Chinese the year comes first (2026 year, 10 month) */
  function withYear(l, o) { return o.lang === 'zh' ? l.y + l.a : l.a + '\u00a0' + l.y; }
  /* one label on its own: a month reads Oct 2026, a date 3 Oct 2026 (year first in Chinese) */
  function one(s, o) {
    s = String(s);
    var l = catLabels([s], o)[0];
    if (l.y && !WEEK.test(s)) return withYear(l, o);
    /* a month inside words (Headcount 2025-12) reads Headcount Dec 2025, kept on one line */
    return s.replace(/\b(\d{4})-(0[1-9]|1[0-2])\b/g, function (m) { return withYear(catLabels([m], o)[0], o); });
  }
  /* rows for few-row charts: spread to fill a panel next to a taller chart, bars keep their thickness */
  function rowsH(n, o) { return n ? Math.max(26, Math.min(56, Math.floor(((o.height || 260) - 20) / n))) : 26; }
  /* up to two lines of at most n characters, split at spaces or hyphens; the rest is cut with an ellipsis */
  function wrap(s, n) {
    s = String(s); n = Math.max(3, n);
    if (units(s) <= n) return [s];
    var words = s.split(/(?<=[ \/])|(?<=[A-Za-z]-)/), one = '';
    while (words.length && units((one + words[0]).trimEnd()) <= n) one += words.shift();
    if (!one) { var head = fit(s, n); return [head, trim(s.slice(head.length), n)]; }
    return [one.trim(), trim(words.join('').trim(), n)];
  }
  /* draws one category label centred at x; the year line comes under it when it differs from the last shown */
  function catText(svg, x, y, lab, n, state) {
    var lines = lab.y ? [trim(lab.a, n)] : wrap(lab.a, n);
    if (lab.y && lab.y !== state.year) { lines.push(lab.y); state.year = lab.y; }
    lines.slice(0, 2).forEach(function (s, k) { text(svg, x, y + k * 13, s, k && lab.y ? 'cx yr' : 'cx', 'middle'); });
  }
  /* which category labels to draw when they must thin out: every k-th counted back from the last (the latest
     period), so the spacing stays even and the last label always shows */
  function shown(n, every) {
    var on = {};
    for (var i = 0; i < n; i++) if ((n - 1 - i) % every === 0) on[i] = true;
    return on;
  }
  function axisTitles(svg, o, fr, m, xKey, yKey) {
    var xl = o.xLabel || null, yl = o.yLabel || null;
    if (xl) text(svg, fr.w - m.r, fr.h - 2, xl, 'cy', 'end');
    if (yl) text(svg, 4, 11, yl, 'cy', 'start');
  }

  /* vertical bars: grouped, or stacked when o.stacked */
  function bars(host, rows, o) {
    var d = shape(rows, o), F = fmtFactory(o), stacked = o.stacked && d.series.length > 1;
    var H = o.height || 280, m = { l: 56, r: 12, t: o.yLabel ? 24 : 14, b: o.xLabel ? 50 : 44 };
    var fr = frame(host, H), svg = fr.svg, W = fr.w - m.l - m.r, h = H - m.t - m.b;
    axisTitles(svg, o, fr, m);
    var tops = d.cats.map(function (_, i) {
      if (!stacked) return Math.max.apply(null, d.series.map(function (s) { return s.vals[i] || 0; }));
      return d.series.reduce(function (a, s) { return a + Math.max(0, s.vals[i] || 0); }, 0);
    });
    var lows = d.cats.map(function (_, i) { return Math.min.apply(null, d.series.map(function (s) { return s.vals[i] || 0; })); });
    var sc = nice(Math.min(0, Math.min.apply(null, lows)), Math.max(0, Math.max.apply(null, tops)), 5);
    var Y = function (v) { return m.t + h - (v - sc.lo) / (sc.hi - sc.lo) * h; };
    axisY(svg, sc, Y, m.l, fr.w - m.r, F);
    var band = W / Math.max(1, d.cats.length), gap = band * 0.22, inner = band - gap;
    var bw = stacked ? inner : inner / d.series.length, cl = catLabels(d.cats, o), dated = cl.length && cl[0].y;
    var short = dated ? null : shorten(d.cats);
    var every = band < 34 ? Math.ceil(34 / band) : 1, room = Math.floor((band * every - 4) / 7), ys = { year: null }, on = shown(d.cats.length, every);
    var showVals = d.cats.length * (stacked ? 1 : d.series.length) <= 14;
    d.cats.forEach(function (c, i) {
      var x0 = m.l + i * band + gap / 2, acc = 0;
      d.series.forEach(function (s, j) {
        var v = s.vals[i]; if (v === null) return;
        var bx = stacked ? x0 : x0 + j * bw, base = stacked ? acc : 0, top = base + v;
        var y1 = Y(Math.max(base, top)), y2 = Y(Math.min(base, top));
        var r = el('rect', { x: bx + 1, y: y1, width: Math.max(1, bw - 2), height: Math.max(1, y2 - y1), 'class': 'm c' + (j % PAL), rx: 2 }, svg);
        tip(r, c + (d.series.length > 1 ? ' / ' + s.name : '') + ': ' + F(v));
        if (stacked) acc = top;
        if (showVals && !stacked) text(svg, bx + bw / 2, (v >= 0 ? y1 - 4 : y2 + 12), F(v, true), 'cv', 'middle');
      });
      if (showVals && stacked) text(svg, x0 + inner / 2, Y(acc) - 4, F(acc, true), 'cv', 'middle');
      if (on[i]) catText(svg, x0 + inner / 2, H - m.b + 16, dated ? cl[i] : { a: room < units(c) ? short[i] : c, y: '' }, room, ys);
    });
    legend(host, d.series.length > 1 ? d.series.map(function (s) { return s.name; }) : []);
  }

  /* horizontal bars: rankings and long labels. Several y columns (or a series column) draw one thin bar per
     series inside each row, with a legend. o.sort 'desc' or 'asc' orders the rows by the first value;
     otherwise the query's order is kept. */
  function hbars(host, rows, o) {
    var d = shape(rows, o), F = fmtFactory(o), k = Math.max(1, d.series.length);
    if ((o.sort === 'desc' || o.sort === 'asc') && d.series.length) {
      var first = d.series[0].vals, dir = o.sort === 'asc' ? 1 : -1;
      var order = d.cats.map(function (_, i) { return i; }).sort(function (a, b) {
        var va = first[a], vb = first[b];
        if (va === null || vb === null) return ((va === null) - (vb === null)) || a - b;
        return (va - vb) * dir || a - b;
      });
      d.cats = order.map(function (i) { return d.cats[i]; });
      d.series.forEach(function (s) { s.vals = order.map(function (i) { return s.vals[i]; }); });
    }
    var n = d.cats.length, rowH = Math.max(rowsH(n, o), k > 1 ? k * 14 + 10 : 0), H = Math.max(80, n * rowH + 24);
    var bar = k > 1 ? Math.max(4, Math.min(14, Math.floor((rowH - 8) / k))) : Math.min(rowH - 8, 22), gap = k > 1 ? 2 : 0;
    var fr = frame(host, H), svg = fr.svg;
    var names = d.cats.map(function (c) { return one(c, o); });
    var labW = Math.min(200, Math.max(90, Math.floor(fr.w * 0.4)), 12 + 7 * Math.max.apply(null, names.map(function (c) { return Math.min(26, units(c)); }).concat([3])));
    var room = Math.max(3, (labW - 12) / 7);
    var all = [];
    d.series.forEach(function (s) { s.vals.forEach(function (v) { if (v !== null) all.push(v); }); });
    var valW = Math.max.apply(null, all.map(function (v) { return units(F(v, true)); }).concat([3]));
    var hi = Math.max.apply(null, all.concat([0])), lo = Math.min.apply(null, all.concat([0]));
    /* a value below zero prints left of its bar: keep that room clear of the category names */
    var negW = Math.max.apply(null, all.filter(function (v) { return v < 0; }).map(function (v) { return units(F(v, true)); }).concat([0]));
    var m = { l: labW + (negW ? Math.ceil(10 + 6.5 * negW) : 0), r: Math.max(40, Math.ceil(10 + 6.5 * valW)), t: 6 };
    var W = fr.w - m.l - m.r;
    var span = (hi - lo) || 1, zero = m.l + (-lo) / span * W;
    d.cats.forEach(function (c, i) {
      var y = m.t + i * rowH, top = y + (rowH - (k * bar + (k - 1) * gap)) / 2;
      text(svg, labW - 8, y + rowH / 2 + 4, trim(names[i], room), 'cx', 'end');
      d.series.forEach(function (s, j) {
        var v = s.vals[i]; if (v === null) return;
        var w = Math.abs(v) / span * W, x = v >= 0 ? zero : zero - w, by = top + j * (bar + gap);
        var r = el('rect', { x: x, y: by, width: Math.max(1, w), height: bar, 'class': 'm c' + (j % PAL), rx: 2 }, svg);
        tip(r, c + (k > 1 ? ' / ' + s.name : '') + ': ' + F(v));
        text(svg, (v >= 0 ? x + w + 6 : x - 6), by + bar / 2 + 4, F(v, true), 'cv', v >= 0 ? 'start' : 'end');
      });
    });
    legend(host, k > 1 ? d.series.map(function (s) { return s.name; }) : []);
  }

  /* lines and areas over categories (dates sort as given by the query) */
  function lines(host, rows, o, area) {
    var d = shape(rows, o), F = fmtFactory(o);
    o._ends = [];
    var ends = d.series.length <= 4;
    var H = o.height || 280, m = { l: 56, r: ends ? 58 : 16, t: o.yLabel ? 24 : 14, b: o.xLabel ? 50 : 44 };
    var fr = frame(host, H), svg = fr.svg, W = fr.w - m.l - m.r, h = H - m.t - m.b;
    axisTitles(svg, o, fr, m);
    var all = [];
    d.series.forEach(function (s) { s.vals.forEach(function (v) { if (v !== null) all.push(v); }); });
    if (o.ref !== undefined && o.ref !== null) all.push(o.ref);
    var lo = Math.min.apply(null, all.concat(all.length ? [] : [0])), hi = Math.max.apply(null, all.concat(all.length ? [] : [1]));
    /* an area fills down to zero, so its axis starts at zero; a line shows the change, so its axis fits the data
       unless zero is near anyway (a rate between 92% and 99% gets 90% to 100%, not 0 to 100%) */
    var dLo = lo, dHi = hi;
    if (area || (lo >= 0 && lo < 0.4 * hi) || (hi <= 0 && hi > 0.4 * lo)) { lo = Math.min(0, lo); hi = Math.max(0, hi); }
    else { var pad = (hi - lo) * 0.08 || Math.abs(hi) * 0.05 || 1; lo -= pad; hi += pad; }
    /* a rate axis spans at least 5 percentage points, centred on the data and kept inside 0 to 100%, so
       99.2% to 99.8% does not fill the chart and make noise look like a swing */
    var minSpan = o.fmt === 'percent' ? 0.05 : o.fmt === 'pct100' ? 5 : 0;
    if (minSpan && hi - lo < minSpan) {
      var top = Math.max(minSpan * 20, dHi), bot = Math.min(0, dLo), mid = (lo + hi) / 2;
      lo = mid - minSpan / 2; hi = mid + minSpan / 2;
      if (hi > top) { lo -= hi - top; hi = top; }
      if (lo < bot) { hi = Math.min(top, hi + bot - lo); lo = bot; }
    }
    var sc = nice(lo, hi, 5);
    var Y = function (v) { return m.t + h - (v - sc.lo) / (sc.hi - sc.lo) * h; };
    var n = d.cats.length, inset = Math.min(16, W / 20), X = function (i) { return m.l + (n === 1 ? W / 2 : inset + i * (W - 2 * inset) / (n - 1)); };
    axisY(svg, sc, Y, m.l, fr.w - m.r, F);
    var cl = catLabels(d.cats, o), dated = cl.length && cl[0].y;
    var every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(W / (dated ? 44 : 70)))));
    var short = shorten(d.cats), ys = { year: null }, room = Math.max(4, Math.floor(Math.min(W / Math.max(1, n - 1) * every, 120) / 7));
    var on = shown(n, every);
    d.cats.forEach(function (c, i) {
      if (on[i]) catText(svg, X(i), H - m.b + 16, dated ? cl[i] : { a: W / n < 8 * units(c) ? short[i] : c, y: '' }, room, ys);
    });
    d.series.forEach(function (s, j) {
      var pts = [];
      s.vals.forEach(function (v, i) { if (v !== null) pts.push([X(i), Y(v), v, i]); });
      if (!pts.length) return;
      if (area && d.series.length === 1) {
        var ap = 'M' + pts[0][0] + ',' + Y(Math.max(0, sc.lo)) + pts.map(function (p) { return 'L' + p[0] + ',' + p[1]; }).join('') + 'L' + pts[pts.length - 1][0] + ',' + Y(Math.max(0, sc.lo)) + 'Z';
        el('path', { d: ap, 'class': 'a c' + (j % PAL) }, svg);
      }
      el('path', { d: pts.map(function (p, k) { return (k ? 'L' : 'M') + p[0] + ',' + p[1]; }).join(''), 'class': 'l c' + (j % PAL) }, svg);
      pts.forEach(function (p) {
        var c = el('circle', { cx: p[0], cy: p[1], r: n <= 24 ? 3.5 : 2, 'class': 'p c' + (j % PAL) }, svg);
        tip(c, d.cats[p[3]] + (d.series.length > 1 ? ' / ' + s.name : '') + ': ' + F(p[2]));
      });
      var last = pts[pts.length - 1], ly = last[1] + 4;
      for (var guard = 0; guard < 6; guard++) {
        var hit = o._ends.filter(function (y0) { return Math.abs(ly - y0) < 13; })[0];
        if (hit === undefined) break;
        ly = hit + (ly <= hit ? -13 : 13);
      }
      o._ends.push(ly);
      if (ends) text(svg, last[0] + 7, ly, F(last[2], true), 'cv', 'start');
    });
    if (o.ref !== undefined && o.ref !== null) {
      el('line', { x1: m.l, x2: fr.w - m.r, y1: Y(o.ref), y2: Y(o.ref), 'class': 'ref' }, svg);
      text(svg, fr.w - m.r, Y(o.ref) - 4, ((o.refLabel || '') + ' ' + F(o.ref, true)).trim(), 'cv', 'end');
    }
    legend(host, d.series.length > 1 ? d.series.map(function (s) { return s.name; }) : []);
  }

  function axisY(svg, sc, Y, x1, x2, F) {
    var T = F.ticks ? F.ticks(sc.step) : F, vs = [];
    for (var k = 0, v = sc.lo; v <= sc.hi + sc.step / 2; k++, v = sc.lo + k * sc.step) vs.push(Math.abs(v) < sc.step / 1e6 ? 0 : v);
    /* compact ticks that would print the same twice (1.3M next to 1.3M) get a second digit, then print in full */
    var dup = function (ls) { return ls.some(function (s, i) { return i && s === ls[i - 1]; }); };
    var labs = vs.map(function (v) { return T(v, true); });
    if (dup(labs) && F.ticks) { var T2 = F.ticks(sc.step, 2); labs = vs.map(function (v) { return T2(v, true); }); }
    if (dup(labs)) labs = vs.map(function (v) { return T(v, false); });
    vs.forEach(function (v, i) {
      var y = Y(v);
      el('line', { x1: x1, x2: x2, y1: y, y2: y, 'class': v === 0 ? 'zero' : 'grid' }, svg);
      text(svg, x1 - 6, y + 4, labs[i], 'cy', 'end');
    });
  }

  /* part of whole: donut, the largest slices first, the rest as Other past 7 */
  function donut(host, rows, o) {
    var d = shape(rows, o), F = fmtFactory(o), H = o.height || 240;
    var items = d.cats.map(function (c, i) { return { c: c, v: Math.max(0, d.series[0].vals[i] || 0) }; })
      .sort(function (a, b) { return b.v - a.v; });
    if (items.length > 7) {
      var rest = items.slice(6).reduce(function (a, b) { return a + b.v; }, 0);
      items = items.slice(0, 6).concat([{ c: (o.words && o.words.other) || (o.lang === 'zh' ? '其他' : 'Other'), v: rest }]);
    }
    var total = items.reduce(function (a, b) { return a + b.v; }, 0) || 1;
    /* a narrow card: the names go under the ring, never on top of each other */
    var slim = (host.clientWidth || 600) < 420, HR = slim ? 190 : H;
    var fr = frame(host, slim ? HR + 14 + items.length * 24 : H), svg = fr.svg, R = slim ? HR / 2 - 10 : Math.min(H / 2 - 10, fr.w / 4), cx = slim ? fr.w / 2 : R + 14, cy = HR / 2, r0 = R * 0.58, a0 = -Math.PI / 2;
    items.forEach(function (it, i) {
      var a1 = a0 + it.v / total * Math.PI * 2;
      if (it.v > 0) {
        var big = a1 - a0 > Math.PI ? 1 : 0;
        var p = 'M' + (cx + R * Math.cos(a0)) + ',' + (cy + R * Math.sin(a0)) + 'A' + R + ',' + R + ' 0 ' + big + ' 1 ' + (cx + R * Math.cos(a1 - 1e-6)) + ',' + (cy + R * Math.sin(a1 - 1e-6)) +
          'L' + (cx + r0 * Math.cos(a1 - 1e-6)) + ',' + (cy + r0 * Math.sin(a1 - 1e-6)) + 'A' + r0 + ',' + r0 + ' 0 ' + big + ' 0 ' + (cx + r0 * Math.cos(a0)) + ',' + (cy + r0 * Math.sin(a0)) + 'Z';
        tip(el('path', { d: p, 'class': 'm c' + (i % PAL) }, svg), it.c + ': ' + F(it.v) + ' (' + (it.v / total * 100).toFixed(1) + '%)');
      }
      a0 = a1;
      var ly = (slim ? HR + 14 : 20) + i * 24, lx = slim ? 2 : cx + R + 28;
      el('rect', { x: lx, y: ly - 10, width: 10, height: 10, 'class': 'm c' + (i % PAL), rx: 2 }, svg);
      text(svg, lx + 16, ly, trim(one(it.c, o), slim ? 12 : 22), 'cx');
      text(svg, Math.min(fr.w - 8, lx + 300), ly, F(it.v, true) + '  ' + (it.v / total * 100).toFixed(1) + '%', 'cv', 'end');
    });
    text(svg, cx, cy + 5, F(total, true), 'ctot', 'middle');
  }

  /* correlation: x and y numbers, optional size and label */
  function scatter(host, rows, o) {
    /* format is the y axis (the measure people compare); xFmt the x axis when it differs (margin % against revenue) */
    var F = fmtFactory(o), FX = o.xFmt ? fmtFactory(Object.assign({}, o, { fmt: o.xFmt, decimals: undefined })) : F;
    var H = o.height || 300, m = { l: 56, r: 16, t: 24, b: 40 };
    var xs = o.x, ys = o.y2 || (o.y && o.y[0]);
    var pts = rows.map(function (r) { return { x: num(r[xs]), y: num(r[ys]), s: o.size ? num(r[o.size]) : null, l: o.label ? r[o.label] : null }; })
      .filter(function (p) { return p.x !== null && p.y !== null; });
    var fr = frame(host, H), svg = fr.svg, W = fr.w - m.l - m.r, h = H - m.t - m.b, placed = [];
    if (!pts.length) return;
    /* padded by 8% of the range so a bubble at the edge does not sit on the axis labels */
    var pad = function (lo, hi) { var d = (hi - lo) || Math.abs(hi) || 1; return [lo >= 0 && lo - d * 0.08 < 0 ? 0 : lo - d * 0.08, hi + d * 0.08]; };
    var ex = pad(Math.min.apply(null, pts.map(function (p) { return p.x; })), Math.max.apply(null, pts.map(function (p) { return p.x; })));
    var ey = pad(Math.min.apply(null, pts.map(function (p) { return p.y; })), Math.max.apply(null, pts.map(function (p) { return p.y; })));
    var sx = nice(ex[0], ex[1], 5), sy = nice(ey[0], ey[1], 5);
    var X = function (v) { return m.l + (v - sx.lo) / (sx.hi - sx.lo) * W; }, Y = function (v) { return m.t + h - (v - sy.lo) / (sy.hi - sy.lo) * h; };
    axisY(svg, sy, Y, m.l, fr.w - m.r, F);
    for (var v = sx.lo; v <= sx.hi + sx.step / 2; v += sx.step) text(svg, X(v), H - m.b + 16, FX(v, true), 'cx', 'middle');
    var smax = Math.max.apply(null, pts.map(function (p) { return p.s || 0; }).concat([1]));
    var xn = o.xLabel || (o.labels && o.labels[xs]) || xs, yn = o.yLabel || (o.labels && o.labels[ys]) || ys;
    pts.forEach(function (p) {
      p.r = p.s !== null ? 4 + Math.sqrt(Math.max(0, p.s) / smax) * 16 : 5; p.cx = X(p.x); p.cy = Y(p.y);
      tip(el('circle', { cx: p.cx, cy: p.cy, r: p.r, 'class': 'm c0 dot' }, svg), (p.l ? p.l + ': ' : '') + xn + ' ' + FX(p.x) + ', ' + yn + ' ' + F(p.y));
    });
    /* point labels, the largest points first, each tries right, left, above, below; a place that covers another
       point is used only when nothing else is free, and a label that would cover another label in every place
       is left out (its point keeps the tooltip) */
    var hits = function (b, list) { return list.some(function (q) { return b.x0 < q.x1 && q.x0 < b.x1 && b.y0 < q.y1 && q.y0 < b.y1; }); };
    placed.push({ x0: 0, y0: 0, x1: 8 + units(yn) * 7, y1: 14 });
    if (pts.length <= 20) pts.filter(function (p) { return p.l; }).sort(function (a, b) { return b.r - a.r; }).forEach(function (p) {
      var lab = trim(p.l, 18), w = units(lab) * 6.5, c = p.cx, y = p.cy, r = p.r;
      /* a label beside its point stays inside the plot's height (as before); one above or below must fit as it is */
      var yMin = m.t + 10, yMax = H - m.b, side = Math.max(yMin, Math.min(yMax, y + 4));
      var places = [[c + r + 3, side, 'start'], [c - r - 3, side, 'end'], [c, y - r - 4, 'middle'], [c, y + r + 12, 'middle']].map(function (q) {
        var x0 = q[2] === 'start' ? q[0] : q[2] === 'end' ? q[0] - w : q[0] - w / 2;
        return { x: q[0], y: q[1], a: q[2], b: { x0: x0, x1: x0 + w, y0: q[1] - 10, y1: q[1] + 2 } };
      }).filter(function (q) { return q.b.x0 >= m.l - 4 && q.b.x1 <= fr.w - 2 && q.y >= yMin && q.y <= yMax + 3; });
      var dots = pts.filter(function (q) { return q !== p; }).map(function (q) { return { x0: q.cx - q.r, x1: q.cx + q.r, y0: q.cy - q.r, y1: q.cy + q.r }; });
      var free = places.filter(function (q) { return !hits(q.b, placed); });
      var pick = free.filter(function (q) { return !hits(q.b, dots); })[0] || free[0];
      if (!pick) return;
      placed.push(pick.b);
      text(svg, pick.x, pick.y, lab, 'cv', pick.a);
    });
    text(svg, fr.w - m.r, H - 4, xn, 'cy', 'end');
    text(svg, 4, 11, yn, 'cy', 'start');
  }

  /* funnel: stages in order with conversion from the first and the step before */
  function funnel(host, rows, o) {
    var d = shape(rows, o), F = fmtFactory(o), vals = d.series[0].vals, n = d.cats.length, rowH = 34;
    var fr = frame(host, n * rowH + 10), svg = fr.svg, W = Math.max(80, fr.w - 130 - 190), first = vals[0] || 0;
    var mx = Math.max.apply(null, vals.map(function (v) { return v || 0; }).concat([1]));
    d.cats.forEach(function (c, i) {
      var v = vals[i] || 0, w = v / mx * W, x = 130 + (W - w) / 2, y = 4 + i * rowH;
      tip(el('rect', { x: x, y: y, width: Math.max(1, w), height: rowH - 6, 'class': 'm c' + (i % PAL), rx: 3 }, svg), c + ': ' + F(v));
      text(svg, 122, y + rowH / 2 + 2, trim(one(c, o), 18), 'cx', 'end');
      var conv = i && vals[i - 1] ? '  ' + (v / vals[i - 1] * 100).toFixed(0) + '% ' + ((o.words && o.words.ofPrev) || 'of prev') : '';
      text(svg, 130 + W + 8, y + rowH / 2 + 2, F(v, true) + conv, 'cv');
    });
  }

  /* target vs actual per category: bar for actual, tick for target, gap labelled */
  function bullet(host, rows, o) {
    var F = fmtFactory(o), x = o.x, a = o.y[0], t = o.target, n = rows.length, rowH = Math.max(30, rowsH(n, o));
    var rate = o.fmt === 'percent' || o.fmt === 'pct100', tw = o.targetLabel || 'target';
    var pctOf = (o.words && o.words.pctOf) || '{p} of {t}';
    /* the words right of each bar: the value, then the gap in points (rates) or the share of the target */
    var says = rows.map(function (r) {
      var av = num(r[a]), tv = num(r[t]), gap = '';
      if (av !== null && tv !== null && rate) {
        var pp = (av - tv) * (o.fmt === 'percent' ? 100 : 1);
        gap = (pp > 0.05 ? '+' : '') + (Math.abs(pp) < 0.05 ? '0.0' : pp.toFixed(1)) + ' pp';
      } else if (av !== null && tv) gap = pctOf.replace('{p}', (av / tv * 100).toFixed(1) + '%').replace('{t}', tw);
      return F(av, true) + (gap ? ', ' + gap : '');
    });
    var sayW = 14 + 6.5 * Math.max.apply(null, says.map(units).concat([8]));
    var fr = frame(host, n * rowH + 14), svg = fr.svg, l = 130, W = Math.max(60, fr.w - l - sayW);
    var cl = catLabels(rows.map(function (r) { return String(r[x]); }), o);
    var mx = Math.max.apply(null, rows.map(function (r) { return Math.max(num(r[a]) || 0, num(r[t]) || 0); }).concat([1]));
    rows.forEach(function (r, i) {
      var y = 6 + i * rowH, av = num(r[a]), tv = num(r[t]), mid = y + rowH / 2;
      text(svg, l - 8, mid + 4, trim(cl[i].y ? withYear(cl[i], o) : r[x], 18), 'cx', 'end');
      el('rect', { x: l, y: mid - 10, width: W, height: 20, 'class': 'track', rx: 2 }, svg);
      if (av !== null) tip(el('rect', { x: l, y: mid - 6, width: Math.max(1, av / mx * W), height: 12, 'class': 'm ' + (tv === null ? 'c0' : (o.good === 'down' ? av > tv : av < tv) ? 'bad' : 'good'), rx: 2 }, svg), r[x] + ': ' + F(av) + (tv !== null ? ' / ' + tw + ' ' + F(tv) : ''));
      if (tv !== null) el('line', { x1: l + tv / mx * W, x2: l + tv / mx * W, y1: mid - 12, y2: mid + 12, 'class': 'target' }, svg);
      text(svg, l + W + 8, mid + 4, says[i], 'cv');
    });
  }

  /* bridge: the first row is the start, the last the end, rows between are changes */
  function waterfall(host, rows, o) {
    var F = fmtFactory(o), x = o.x, y = o.y[0], H = o.height || 280, m = { l: 56, r: 12, t: 16, b: 44 };
    var fr = frame(host, H), svg = fr.svg, W = fr.w - m.l - m.r, h = H - m.t - m.b, n = rows.length;
    var steps = [], acc = 0;
    rows.forEach(function (r, i) {
      var v = num(r[y]) || 0;
      if (i === 0) { steps.push({ c: r[x], a: 0, b: v, k: 'total', v: v }); acc = v; }
      else if (i === n - 1 && o.endTotal !== false) { steps.push({ c: r[x], a: 0, b: v, k: 'total', v: v }); }
      else { steps.push({ c: r[x], a: acc, b: acc + v, k: v >= 0 ? 'up' : 'down', v: v }); acc += v; }
    });
    /* levels are the totals and every running sum; when the largest step is small next to the lowest level
       (a cash bridge, totals of 2.25M with steps of 10K) the axis starts at a baseline under the lowest level,
       totals rise from it with a break mark, and the lowest tick names the baseline */
    var levels = [], big = 0;
    steps.forEach(function (s) { if (s.k === 'total') levels.push(s.b); else { levels.push(s.a, s.b); big = Math.max(big, Math.abs(s.v)); } });
    var lowL = Math.min.apply(null, levels), highL = Math.max.apply(null, levels), sc = null;
    if (lowL > 0 && big > 0 && big < 0.15 * lowL) {
      var pad = Math.max((highL - lowL) * 0.35, big * 0.5);
      sc = nice(lowL - pad, highL + (highL - lowL) * 0.06, 5);
      if (sc.lo <= 0) sc = null;
    }
    var cut = !!sc;
    if (!sc) { var all = []; steps.forEach(function (s) { all.push(s.a, s.b); }); sc = nice(Math.min.apply(null, all.concat([0])), Math.max.apply(null, all), 5); }
    var base = cut ? sc.lo : 0;
    var Y = function (v) { return m.t + h - (v - sc.lo) / (sc.hi - sc.lo) * h; };
    axisY(svg, sc, Y, m.l, fr.w - m.r, F);
    /* o.good: 'up' (default) an increase is good, 'down' (a cost bridge) an increase is bad, 'none' neutral */
    var tone = function (k) { return o.good === 'none' ? 'c7' : (k === 'up') === (o.good !== 'down') ? 'good' : 'bad'; };
    var band = W / Math.max(1, n), bw = band * 0.7;
    steps.forEach(function (s, i) {
      var a = s.k === 'total' ? base : s.a;
      var bx = m.l + i * band + (band - bw) / 2, y1 = Y(Math.max(a, s.b)), y2 = Y(Math.min(a, s.b));
      tip(el('rect', { x: bx, y: y1, width: bw, height: Math.max(1, y2 - y1), 'class': 'm ' + (s.k === 'total' ? 'c0' : tone(s.k)), rx: 2 }, svg), s.c + ': ' + F(s.v));
      if (cut && s.k === 'total' && y2 - y1 > 24) {
        var zy = y2 - 9, zz = 'M' + (bx - 2) + ',' + (zy + 3);
        for (var q = 1; q <= 6; q++) zz += 'L' + (bx - 2 + q * (bw + 4) / 6) + ',' + (zy + (q % 2 ? -3 : 3));
        el('path', { d: zz, style: 'fill:none;stroke:var(--panel);stroke-width:3' }, svg);
      }
      text(svg, bx + bw / 2, y1 - 4, (s.k === 'up' ? '+' : '') + F(s.v, true), 'cv', 'middle');
      catText(svg, bx + bw / 2, H - m.b + 16, { a: one(s.c, o), y: '' }, Math.max(4, Math.floor((band - 4) / 7)), {});
    });
  }

  /* heatmap: x is the column category, y2 the row category, y[0] the value. With o.mid (a number, such as 1 for
     100% attainment) the scale diverges at mid: below shades toward bad, above toward good (the other way
     round when o.good is 'down'), both sides on one scale so equal gaps look equal. */
  function heatmap(host, rows, o) {
    var F = fmtFactory(o), x = o.x, yk = o.y2, v = o.y[0], xs = [], ys = [], cell = {};
    rows.forEach(function (r) {
      var a = String(r[x]), b = String(r[yk]);
      if (xs.indexOf(a) < 0) xs.push(a);
      if (ys.indexOf(b) < 0) ys.push(b);
      cell[a + '\u0000' + b] = num(r[v]);
    });
    var vals = Object.keys(cell).map(function (k) { return cell[k]; }).filter(function (z) { return z !== null; });
    var lo = Math.min.apply(null, vals.concat([0])), hi = Math.max.apply(null, vals.concat([1]));
    var mid = num(o.mid), div = mid !== null && !isNaN(mid);
    var reach = div ? Math.max.apply(null, vals.map(function (z) { return Math.abs(z - mid); }).concat([0])) || 1 : 1;
    var upCls = o.good === 'down' ? 'bad' : 'good', downCls = o.good === 'down' ? 'good' : 'bad';
    var l = Math.min(160, Math.max(120, 14 + 7 * Math.max.apply(null, ys.map(function (b) { return Math.min(20, units(b)); }).concat([4])))), t = 24, cw, chh = 26;
    var fr = frame(host, t + ys.length * chh + 8), svg = fr.svg;
    cw = (fr.w - l - 8) / Math.max(1, xs.length);
    var hl = catLabels(xs, o);
    xs.forEach(function (a, i) { text(svg, l + i * cw + cw / 2, 16, trim(hl[i].a, Math.max(3, Math.floor(cw / 7))), 'cx', 'middle'); });
    ys.forEach(function (b, j) {
      text(svg, l - 8, t + j * chh + chh / 2 + 4, trim(b, (l - 14) / 7), 'cx', 'end');
      xs.forEach(function (a, i) {
        var z = cell[a + '\u0000' + b], none = z === null || z === undefined;
        var k = none ? 0 : div ? Math.abs(z - mid) / reach : (z - lo) / ((hi - lo) || 1);
        var cls = div && !none ? (z >= mid ? upCls : downCls) : 'heat';
        var r = el('rect', { x: l + i * cw + 1, y: t + j * chh + 1, width: cw - 2, height: chh - 2, 'class': cls, rx: 2, style: 'fill-opacity:' + (none ? 0.04 : (0.12 + 0.88 * k).toFixed(3)) }, svg);
        tip(r, a + ' / ' + b + ': ' + F(z));
        if (cw > 44 && !none) text(svg, l + i * cw + cw / 2, t + j * chh + chh / 2 + 4, F(z, true), k > 0.55 ? 'cv inv' : 'cv', 'middle');
      });
    });
  }

  function spark(host, vals) {
    var w = 120, h = 32, pts = vals.map(num).filter(function (v) { return v !== null; });
    if (pts.length < 2) return;
    var lo = Math.min.apply(null, pts), hi = Math.max.apply(null, pts), svg = el('svg', { viewBox: '0 0 ' + w + ' ' + h, width: w, height: h, 'class': 'spark', 'aria-hidden': 'true' });
    el('path', { d: pts.map(function (v, i) { return (i ? 'L' : 'M') + (i * (w - 4) / (pts.length - 1) + 2) + ',' + (h - 3 - (v - lo) / ((hi - lo) || 1) * (h - 6)); }).join(''), 'class': 'l c0' }, svg);
    host.appendChild(svg);
  }

  var KINDS = {
    bar: function (h, r, o) { bars(h, r, o); },
    stacked: function (h, r, o) { o.stacked = true; bars(h, r, o); },
    hbar: hbars, line: function (h, r, o) { lines(h, r, o, false); }, area: function (h, r, o) { lines(h, r, o, true); },
    donut: donut, scatter: scatter, funnel: funnel, bullet: bullet, waterfall: waterfall, heatmap: heatmap
  };

  window.Charts = {
    kinds: Object.keys(KINDS),
    draw: function (host, kind, rows, opts) {
      host.textContent = '';
      if (!rows || !rows.length) { var p = document.createElement('p'); p.className = 'empty'; p.textContent = opts.empty || 'No rows for this view.'; host.appendChild(p); return; }
      if (!KINDS[kind]) { var x = document.createElement('p'); x.className = 'w-error'; x.textContent = 'unknown chart kind ' + kind; host.appendChild(x); throw new Error('unknown chart kind ' + kind); }
      KINDS[kind](host, rows, opts || {});
    },
    spark: spark,
    fmt: fmtFactory
  };
})();
