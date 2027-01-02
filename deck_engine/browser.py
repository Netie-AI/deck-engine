"""Playwright layer: fit, measure, screenshot, extract. Uses the installed Chrome (or Edge);
no browser download is needed on a laptop. The container image sets DECK_ENGINE_CHROMIUM_ARGS
(whitespace-separated Chromium flags) so Playwright Chromium can run there.
"""
from __future__ import annotations

import base64
import os
from contextlib import contextmanager

from playwright.sync_api import sync_playwright

from .util import IMAGE_POLICY

# Plain names for the boxes that overflow or shrink, with the spec path of their block.
WHERE_JS = r"""
  const NAMES = {'p-body': 'panel body', 'cd-in': 'card', 'cd': 'card', 'kpi': 'KPI tile', 'st-text': 'statement text',
                 'tx': 'text', 'bl': 'list', 'callout': 'callout', 'ic-body': 'icon card', 'tl-body': 'timeline', 'blk': 'block'};
  const where = el => {
    const cls = (el.className.toString().split(' ')[0] || el.tagName.toLowerCase());
    const b = el.closest('[data-bk]');
    const s = el.closest('.slide');
    const part = NAMES[cls] || cls;
    return (b ? b.dataset.bk + ' ' : (s && el.closest('.cv, .cl') ? 'cover/closing ' : '')) + part;
  };
  // px of a table cell's text or status pill that falls outside its box. Cells hide what does not fit (fixed
  // layout), so a wide number shows short (123,456,789,012 as 123,456,789) and no scroll size tells. Only text
  // and pills count: a sparkline or bar drawn wider than its cell changes no figure. Up to 2px is rounding.
  const textCut = c => {
    const cr = c.getBoundingClientRect(), cs = getComputedStyle(c);
    const l = cr.left + parseFloat(cs.borderLeftWidth), r = cr.right - parseFloat(cs.borderRightWidth);
    const t = cr.top + parseFloat(cs.borderTopWidth), b = cr.bottom - parseFloat(cs.borderBottomWidth);
    const w = document.createTreeWalker(c, NodeFilter.SHOW_TEXT);
    let cut = 0;
    const see = q => { cut = Math.max(cut, q.right - r, l - q.left, q.bottom - b, t - q.top); };
    for (let n = w.nextNode(); n; n = w.nextNode()) {
      if (!n.textContent.trim() || n.parentElement.closest('svg')) continue;
      const rg = document.createRange(); rg.selectNodeContents(n);
      for (const q of rg.getClientRects()) see(q);
    }
    for (const p of c.querySelectorAll('.pill')) see(p.getBoundingClientRect());
    return cut > 2 ? Math.round(cut) : 0;
  };
  // every cell of a table that cuts its text: [{text, px}]
  const clippedCells = root => Array.from(root.querySelectorAll('td, th')).map(c => ({text: c.textContent.trim().replace(/\s+/g, ' ').slice(0, 30), px: textCut(c)})).filter(x => x.px);
"""

FIT_JS = r"""
() => {
""" + WHERE_JS + r"""
  const out = [];
  // A word or figure that cannot wrap is cut by its cell. Before any text shrinks, give that column the
  // pixels it lacks from columns whose text leaves room (measured, so no estimate can be off). Cells with
  // a bar, pill or sparkline give nothing. The PPTX reads the widths back, so it matches.
  const textRoom = c => {
    if (c.querySelector('svg, .cbar, .pill')) return 0;
    const cr = c.getBoundingClientRect(), cs = getComputedStyle(c);
    const inner = cr.width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - parseFloat(cs.borderLeftWidth) - parseFloat(cs.borderRightWidth);
    let widest = 0;
    const w = document.createTreeWalker(c, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) {
      if (!n.textContent.trim()) continue;
      const rg = document.createRange(); rg.selectNodeContents(n);
      for (const q of rg.getClientRects()) widest = Math.max(widest, q.width);
    }
    return Math.max(0, Math.floor(inner - widest) - 2);
  };
  for (const tb of document.querySelectorAll('table.tbl')) {
    const head = tb.querySelector('tr');
    if (!head) continue;
    const ths = Array.from(head.children), n = ths.length;
    const need = new Array(n).fill(0), room = new Array(n).fill(Infinity);
    for (const tr of tb.querySelectorAll('tr')) {
      if (tr.children.length !== n) continue;
      Array.from(tr.children).forEach((c, j) => { need[j] = Math.max(need[j], textCut(c)); room[j] = Math.min(room[j], textRoom(c)); });
    }
    const lack = need.reduce((a, b) => a + (b > 0 ? b + 1 : 0), 0);
    const spare = need.reduce((a, b, j) => a + (b > 0 || !isFinite(room[j]) ? 0 : room[j]), 0);
    if (!lack || lack > spare) continue;
    const k = lack / spare;
    const widths = ths.map((th, j) => th.getBoundingClientRect().width + (need[j] > 0 ? need[j] + 1 : -(isFinite(room[j]) ? room[j] : 0) * k));
    ths.forEach((th, j) => { th.style.width = widths[j].toFixed(2) + 'px'; });
  }
  // a cut cell never makes its block overflow: count it, so the block shrinks, and never grows, into a cut number
  const clipsCell = el => Array.from(el.querySelectorAll('table.tbl')).some(tb => clippedCells(tb).length > 0);
  const over = el => el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1 || clipsCell(el);
  const targets = Array.from(document.querySelectorAll('[data-fit], .p-body'));
  for (const el of targets) {
    let k = 1.0;
    if (!over(el)) continue;
    const lo = +(el.dataset.fitMin || 0.76);   // data-fit-min: a canvas box from an original may shrink 10% at most
    while (over(el) && k > lo + 1e-9) { k = +Math.max(lo, k - 0.03).toFixed(2); el.style.setProperty('--fit', k); }
    const slide = el.closest('.slide');
    out.push({slide: +slide.dataset.i, fit: k, ok: !over(el), cls: el.className.toString().slice(0, 40), where: where(el)});
  }
  for (const el of document.querySelectorAll('[data-grow]')) {
    if (over(el) || el.style.getPropertyValue('--fit')) continue;
    let k = 1.0;
    const top = parseFloat(el.dataset.grow) || 1.3;   // data-grow="1.45": cards may grow further than lists
    while (k < top) {
      const nk = Math.min(top, +(k + 0.04).toFixed(2));
      if (nk <= k) break;
      el.style.setProperty('--fit', nk);
      if (over(el)) { el.style.setProperty('--fit', k); break; }
      k = nk;
    }
  }
  return out;
}
"""

MEASURE_JS = r"""
() => {
""" + WHERE_JS + r"""
  const res = [];
  const parse = c => { const m = c.match(/[\d.]+/g); if (!m) return null; return {r:+m[0], g:+m[1], b:+m[2], a: m.length > 3 ? +m[3] : 1}; };
  const lum = c => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const hex = h => ({r: parseInt(h.slice(1, 3), 16), g: parseInt(h.slice(3, 5), 16), b: parseInt(h.slice(5, 7), 16), a: 1});
  function bgOf(el) {
    let e = el;
    while (e) {
      if (e.dataset && e.dataset.bg) return hex(e.dataset.bg);
      const cs = getComputedStyle(e);
      if (cs.backgroundImage && cs.backgroundImage !== 'none') return null;
      const c = parse(cs.backgroundColor);
      if (c && c.a > 0.5) return c;
      if (e.classList && e.classList.contains('slide')) return (c && c.a > 0.5) ? c : null;
      // something painted behind (image, svg) -> unknown
      e = e.parentElement;
    }
    return null;
  }
  for (const slide of document.querySelectorAll('.slide')) {
    const sr = slide.getBoundingClientRect();
    const i = +slide.dataset.i;
    const layout = slide.dataset.layout;
    const issues = [];
    // overflow inside clipped containers
    for (const el of slide.querySelectorAll('.p-body, [data-fit], .blk, .kpi, .ic-body, .tl-body')) {
      const dy = el.scrollHeight - el.clientHeight, dx = el.scrollWidth - el.clientWidth;
      if (dy > 2 || dx > 2) issues.push({rule: 'overflow', severity: 'fail', msg: `${where(el)} overflows by ${Math.max(dx, dy)}px`});
    }
    // a table cell that cuts off its number or pill, or lets it run into the next column
    for (const tb of slide.querySelectorAll('table.tbl')) {
      const bad = clippedCells(tb);
      if (bad.length) issues.push({rule: 'overflow', severity: 'fail',
        msg: `${where(tb.closest('.p-body') || tb)}: ${bad.length} table cell${bad.length > 1 ? 's' : ''} cut off by the column (` +
             bad.slice(0, 3).map(x => `"${x.text}" by ${x.px}px`).join(', ') + '); widen the column, shorten the value or drop a column'});
    }
    // a line of text wider than its own box (a figure that never wraps runs into the next one)
    for (const el of slide.querySelectorAll('[data-x="text"]')) {
      if (el.closest('svg') || !el.textContent.trim()) continue;
      const cs = getComputedStyle(el);
      if (cs.display === 'inline' || cs.overflowX !== 'visible' || el.clientWidth === 0) continue;
      const dx = el.scrollWidth - el.clientWidth;
      if (dx > 3) issues.push({rule: 'overflow', severity: 'fail', msg: `${where(el)} is ${dx}px wider than its box: "${el.textContent.trim().slice(0, 30)}"`});
    }
    // half-empty cards: a table or text that uses little of the card it sits in
    for (const el of slide.querySelectorAll('.blk table.tbl, .blk .tx, .cd-in, .blk ul.bl:not(.bl-spread), .tl')) {
      const body = el.classList.contains('cd-in') ? el : (el.closest('.p-body') || el.parentElement);
      const br = body.getBoundingClientRect();
      let bottom = el.getBoundingClientRect().bottom;
      if (el.classList.contains('tx')) { const ps = el.querySelectorAll('p'); if (!ps.length) continue; bottom = ps[ps.length - 1].getBoundingClientRect().bottom; }
      if (el.classList.contains('cd-in') || el.tagName === 'UL') {
        // content bottom: the last text that is not pinned to the card foot
        let last = null;
        for (const t of el.querySelectorAll('.cd-head, .cd-fig, .cd-chart, .cd-text, .cd-pt, .bl-item')) last = t;
        if (!last) continue;
        bottom = last.getBoundingClientRect().bottom;
      }
      if (el.classList.contains('tl')) {   // a timeline: its lowest title or text
        let b = 0; for (const t of el.querySelectorAll('.tl-title, .tl-text')) b = Math.max(b, t.getBoundingClientRect().bottom);
        if (!b) continue;
        bottom = b;
      }
      const fill = (bottom - br.top) / Math.max(br.height, 1);
      if (br.height > 260 && fill < 0.5) {
        const what = el.classList.contains('tl') ? 'timeline' : el.tagName === 'TABLE' ? 'table' : el.classList.contains('cd-in') ? 'card' : el.tagName === 'UL' ? 'list' : 'text';
        issues.push({rule: 'sparse', severity: 'warn', msg: `a ${what} fills ${Math.round(fill * 100)}% of its card`});
      }
    }
    // text out of slide, min font, contrast
    // a figure of 200px or more set behind the page like a picture (canvas box, role "art"): things stand in front of it on purpose
    const backdrop = (el) => el.closest('[data-bk$=" art"]') && parseFloat(getComputedStyle(el).fontSize) >= 200;
    let minFont = 999, minProse = 999;
    const type = {};                       // words set at each size in ems (a Chinese character is 1, a Latin one .52), so a page can be asked how large it speaks
    const ems = (t) => { let n = 0; for (const c of t.trim()) n += c.codePointAt(0) > 0x2E7F ? 1 : .52; return n; };
    const texts = slide.querySelectorAll('[data-x="text"], th, td, text');
    for (const el of texts) {
      if (!el.textContent.trim() || backdrop(el)) continue;
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      if (r.right > sr.right + 2 || r.bottom > sr.bottom + 2 || r.left < sr.left - 2 || r.top < sr.top - 2)
        issues.push({rule: 'out_of_bounds', severity: 'fail', msg: `text outside slide: "${el.textContent.trim().slice(0, 40)}"`});
      const cs = getComputedStyle(el);
      const fs = parseFloat(cs.fontSize);
      minFont = Math.min(minFont, fs);
      if (!el.closest('.ft') && !el.closest('.chart')) {
        const parts = [...el.querySelectorAll('span,b,em,div')].filter(q => !q.children.length && q.textContent.trim());
        let own = ems(el.textContent);
        for (const q of parts) { const z = parseFloat(getComputedStyle(q).fontSize), n = ems(q.textContent); if (Math.abs(z - fs) > .5) { type[Math.round(z)] = (type[Math.round(z)] || 0) + n; own -= n; } }
        if (own > .1) type[Math.round(fs)] = (type[Math.round(fs)] || 0) + own;
      }
      if (el.tagName !== 'text' && !el.closest('.ft') && el.textContent.trim().length > 40) minProse = Math.min(minProse, fs);
      if (el.tagName !== 'text' && !el.closest('.cv')) {
        const fg = parse(cs.color), bg = bgOf(el);
        if (fg && bg) {
          const cr = ratio(fg, bg);
          const big = fs >= 24 || (fs >= 19 && +cs.fontWeight >= 700);
          if (cr < 3) issues.push({rule: 'contrast', severity: 'fail', msg: `contrast ${cr.toFixed(2)} on "${el.textContent.trim().slice(0, 30)}"`});
          else if (cr < 4.5 && !big) issues.push({rule: 'contrast', severity: 'warn', msg: `contrast ${cr.toFixed(2)} on small text "${el.textContent.trim().slice(0, 30)}"`});
        }
        // words marked in another colour inside the line (a figure in the accent) have to be read as well
        for (const q of el.querySelectorAll('b, em, mark, span')) {
          const c = parse(getComputedStyle(q).color), on = c && bgOf(q);
          if (!on || q.children.length || !q.textContent.trim() || q.closest('[data-x="text"], th, td, text') !== el || fg && c.r === fg.r && c.g === fg.g && c.b === fg.b) continue;
          const cr = ratio(c, on);
          if (cr < 3) issues.push({rule: 'contrast', severity: 'fail', msg: `contrast ${cr.toFixed(2)} on the marked words "${q.textContent.trim().slice(0, 30)}"`});
        }
      }
    }
    for (const el of slide.querySelectorAll('[data-x="box"]')) {        // a badge or a number whose words stand in the box itself
      if (el.closest('.cv, .ft, .tabs') || ![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
      const c = parse(getComputedStyle(el).color), on = bgOf(el);
      if (c && on && ratio(c, on) < 2) issues.push({rule: 'contrast', severity: 'fail', msg: `contrast ${ratio(c, on).toFixed(2)} on the label "${el.textContent.trim().slice(0, 20)}"`});
    }
    // what is seen and not read: charts, drawings and pictures, as shares of the page
    const seen = {chart: 0, art: 0};
    for (const el of slide.querySelectorAll('.chart, .diagram, img')) {
      if (el.tagName !== 'IMG' && el.parentElement.closest('.chart, .diagram')) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 90 || r.height < 90) continue;             // an icon
      const a = Math.max(0, Math.min(r.right, sr.right) - Math.max(r.left, sr.left)) * Math.max(0, Math.min(r.bottom, sr.bottom) - Math.max(r.top, sr.top)) / (sr.width * sr.height);
      seen[el.tagName === 'IMG' ? 'art' : 'chart'] += a;
    }
    // title
    const t = slide.querySelector('.hd-title');
    let titleLines = 0;
    if (t) { const cs = getComputedStyle(t); titleLines = Math.round(t.getBoundingClientRect().height / parseFloat(cs.lineHeight)); }
    // ink coverage on a 40px grid inside the content area
    const m = 40, cols = Math.floor(1920 / m), rows = Math.floor(1080 / m);
    const grid = new Uint8Array(cols * rows);
    const mark = (r) => {
      const x0 = Math.max(0, Math.floor((r.left - sr.left) / m)), x1 = Math.min(cols - 1, Math.floor((r.right - sr.left - 1) / m));
      const y0 = Math.max(0, Math.floor((r.top - sr.top) / m)), y1 = Math.min(rows - 1, Math.floor((r.bottom - sr.top - 1) / m));
      for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) grid[y * cols + x] = 1;
    };
    const range = document.createRange();
    for (const el of slide.querySelectorAll('[data-x="text"], td, th')) {
      for (const n of el.childNodes) if (n.nodeType === 3 && n.textContent.trim()) { range.selectNodeContents(n); for (const r of range.getClientRects()) mark(r); }
      for (const n of el.querySelectorAll('span,b,em')) for (const r of n.getClientRects()) if (n.textContent.trim()) mark(r);
    }
    // a chart fills its plot; a diagram counts by what it draws (its steps, shapes and words), so a tall
    // panel holding a short process row reads as the empty space it is
    for (const el of slide.querySelectorAll('.chart, table')) mark(el.getBoundingClientRect());   // a table fills its ruled rows
    for (const el of slide.querySelectorAll('img, svg rect, svg path, svg polygon, svg polyline, svg circle, svg line, svg text, [data-x="box"]')) {
      const cs = getComputedStyle(el);
      if (el.matches('.stg, .stg-sheet')) continue;             // a ground is not content: an empty page on it is still empty
      if (el.matches('[data-x="box"]') && (parse(cs.backgroundColor) || {a: 0}).a < 0.05 && cs.borderTopWidth === '0px') continue;
      const br = el.getBoundingClientRect();
      if (el.matches('.panel') && br.height > 200 && el.querySelector('[data-x="text"], td, th, .chart, svg, img')) continue;   // an exhibit's tall panel is a container, not ink (cards and KPI tiles are)
      // any other large frame (panel, layer cell, tall band) is a container, not content: a blank panel is
      // still blank. KPI tiles, bullet cards and callouts stay ink, as above; so does a strip under 120px.
      if (el.matches('[data-x="box"]') && !el.matches('.kpi, .bl-card, .callout') && br.height > 120
          && br.width * br.height > 90000 && cs.backgroundImage === 'none'
          && el.querySelector('[data-x], .chart, .diagram, table, img')) continue;
      mark(br);
    }
    // content area = below head, above footer, inside margins
    const head = slide.querySelector('.hd'), foot = slide.querySelector('.ft');
    let top = 0, bottom = rows, left = 0, right = cols;
    if (head && foot) {
      const hr = head.getBoundingClientRect(), fr = foot.getBoundingClientRect();
      top = Math.ceil((hr.bottom - sr.top) / m); bottom = Math.floor((fr.top - sr.top) / m);
      left = Math.ceil((hr.left - sr.left) / m); right = Math.floor((hr.right - sr.left) / m);
    }
    let cov = 0, tot = 0, best = 0;
    const dp = new Array(cols).fill(0);
    for (let y = top; y < bottom; y++) {
      let prev = 0;
      for (let x = left; x < right; x++) {
        const v = grid[y * cols + x];
        tot++; if (v) cov++;
        const tmp = dp[x];
        dp[x] = v ? 0 : (x > left && y > top ? Math.min(dp[x], dp[x - 1], prev) + 1 : 1);
        best = Math.max(best, dp[x]);
        prev = tmp;
      }
    }
    // largest empty rectangle (histogram method): where the page is blank, not only how much
    const hist = new Array(cols).fill(0);
    let hole = {a: 0};
    for (let y = top; y < bottom; y++) {
      for (let x = left; x < right; x++) hist[x] = grid[y * cols + x] ? 0 : hist[x] + 1;
      const stack = [];
      for (let x = left; x <= right; x++) {
        const hgt = x < right ? hist[x] : 0;
        let start = x;
        while (stack.length && stack[stack.length - 1][1] >= hgt) {
          const [sx, sh] = stack.pop();
          const a = sh * (x - sx);
          if (a > hole.a) hole = {a, x: sx, y: y - sh + 1, w: x - sx, h: sh};
          start = sx;
        }
        stack.push([start, hgt]);
      }
    }
    const holeOut = hole.a ? {x: hole.x * m, y: hole.y * m, w: hole.w * m, h: hole.h * m, share: +(hole.a / Math.max(tot, 1)).toFixed(3)} : null;
    // plot height of each chart whose value axis runs up the page (a card's mini chart and horizontal bars
    // aside): a chart squeezed under a table reads as a strip, its steps too small to see
    const plots = [];
    for (const el of slide.querySelectorAll('.chart[data-chart]')) {
      if (el.closest('.cd-chart')) continue;
      let sp = null;
      try { sp = JSON.parse(el.dataset.chart); } catch (e) { continue; }
      if (!sp || ['hbar', 'donut'].includes(sp.chart)) continue;
      const f = (sp.frame && sp.frame.plot) || sp.box;
      if (!f) continue;
      plots.push({chart: sp.chart, h: Math.round(el.getBoundingClientRect().height * f[3])});
    }
    // the lines of every leaf text element (one box per line, not the union of a wrapped paragraph), for the
    // text_overlap gate: [x, y, w, h] on the slide frame
    const textRects = [];
    for (const el of slide.querySelectorAll('[data-x="text"]')) {
      if (el.querySelector('[data-x="text"]') || !el.textContent.trim() || backdrop(el)) continue;
      range.selectNodeContents(el);
      const lines = [];
      for (const r of range.getClientRects()) {
        if (r.width < 1 || r.height < 1) continue;
        const l = lines.find(q => Math.abs(q[1] - (r.top - sr.top)) < 3 && Math.abs(q[3] - r.height) < 6 && r.left - sr.left <= q[0] + q[2] + 4);
        if (l) { const x1 = Math.max(l[0] + l[2], r.right - sr.left); l[0] = Math.min(l[0], r.left - sr.left); l[2] = x1 - l[0]; }
        else lines.push([r.left - sr.left, r.top - sr.top, r.width, r.height]);
      }
      if (!lines.length) continue;
      const hold = el.closest('[data-bk]');
      textRects.push({r: lines.slice(0, 12).map(l => l.map(Math.round)), t: el.textContent.trim().slice(0, 24), bk: hold ? hold.dataset.bk : ''});
      if (textRects.length >= 300) break;
    }
    const vIcons = slide.querySelectorAll('svg.ico:not(.cd-arrow)').length;
    const vImages = slide.querySelectorAll('img[data-x="image"]:not(.brand-logo):not(.ft-logo)').length;
    const vCharts = slide.querySelectorAll('.chart[data-chart]').length;
    const vDiagrams = slide.querySelectorAll('.diagram, .arch').length;
    const vTables = slide.querySelectorAll('table[data-x="table"]').length;
    const vKpis = slide.querySelectorAll('.kpi, .kr, .bn, .st-fact, .cl-kpi').length;
    const vImageCards = slide.querySelectorAll('.ic').length;
    const vSteps = slide.querySelectorAll('.bl-flow .bl-num, .tl-item').length;
    const vBadges = slide.querySelectorAll('[data-visual="badge"]').length;
    const vChips = slide.querySelectorAll('[data-visual="chip"]').length;
    const vDevices = slide.querySelectorAll('svg[data-x="pic"]:not(.ico):not(.cd-arrow):not(.bg-tex), [data-prim]').length;
    const visuals = {
      icons: vIcons, images: vImages, charts: vCharts, diagrams: vDiagrams,
      tables: vTables, kpis: vKpis, image_cards: vImageCards, steps: vSteps,
      badges: vBadges, chips: vChips, devices: vDevices,
      total: vIcons + vImages + vCharts + vDiagrams + vTables + vKpis + vImageCards + vSteps + vBadges + vChips + vDevices,
      rich: vIcons + vImages + vImageCards + vDevices,
    };
    res.push({i, layout, issues, metrics: {type, seen, min_font: minFont === 999 ? null : minFont, min_prose: minProse === 999 ? null : minProse,
      title_lines: titleLines, coverage: tot ? +(cov / tot).toFixed(3) : null, empty_square_px: best * m, empty_rect: holeOut,
      chart_plots: plots, text_rects: textRects, visuals}});
  }
  return res;
}
"""

# What each slide shows, as a reader sees it after the fit: visible text nodes (SVG chart labels too),
# grouped by the element that holds them, in page order. A caller's number guard judges this, not the
# spec keys it guesses are text. The footer slide number (page_number) and the ordinals the engine
# numbers rows with itself (01, 02 on agenda, closing, cards; data-ordinal) are kept apart (markers), and so
# are chart axis tick labels (ticks; data-tick): the scale the engine chose, not a figure of the data.
PAGE_TEXT_JS = r"""
() => {
  const HOLD = '[data-x], text, td, th, li, p, h1, h2, h3, figcaption';
  const seen = new Map();
  const shown = el => {
    for (let e = el; e && !e.classList?.contains('slide'); e = e.parentElement) {
      if (seen.has(e)) { if (!seen.get(e)) return false; continue; }
      const cs = getComputedStyle(e);
      const ok = cs.display !== 'none' && cs.visibility !== 'hidden' && +cs.opacity > 0.02;
      seen.set(e, ok);
      if (!ok) return false;
    }
    return true;
  };
  return Array.from(document.querySelectorAll('section.slide')).map((slide, i) => {
    const groups = new Map();
    let pageNo = null;
    const markers = [];
    const ticks = [];
    const walker = document.createTreeWalker(slide, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const t = n.textContent.replace(/\s+/g, ' ');
      const el = n.parentElement;
      if (!t.trim() || !el || el.closest('style, script') || !shown(el)) continue;
      if (el.closest('.ft-page')) { pageNo = t.trim(); continue; }
      if (el.closest('[data-ordinal]')) { markers.push(t.trim()); continue; }
      if (el.closest('[data-tick]')) { ticks.push(t.trim()); continue; }
      const key = el.closest(HOLD) || el;
      groups.set(key, (groups.get(key) || '') + t);
    }
    const text = [];
    for (const v of groups.values()) { const s = v.replace(/\s+/g, ' ').trim(); if (s) text.push(s); }
    return {slide: i + 1, text, page_number: pageNo, markers, ticks};
  });
}
"""

EXTRACT_JS = r"""
(i) => {
  const slide = document.getElementById('s' + i);
  const sr = slide.getBoundingClientRect();
  const items = [];
  const rel = r => ({x: r.left - sr.left, y: r.top - sr.top, w: r.width, h: r.height});
  const vis = el => { const cs = getComputedStyle(el); return cs.display !== 'none' && cs.visibility !== 'hidden' && +cs.opacity > 0.02; };
  const BLOCK = new Set(['DIV','P','LI','H1','H2','H3','FIGCAPTION','UL']);
  function runsOf(el) {
    const paras = [[]];
    let meta = null;           // a canvas paragraph's bullet and level, given to its first run
    const walk = (node, inheritedUpper) => {
      for (const n of node.childNodes) {
        if (n.nodeType === 3) {
          let t = n.textContent.replace(/\s+/g, ' ');
          if (!t.trim() && !paras[paras.length - 1].length) continue;
          const cs = getComputedStyle(n.parentElement);
          if (cs.textTransform === 'uppercase') t = t.toUpperCase();
          const run = {t, color: cs.color, size: parseFloat(cs.fontSize), bold: +cs.fontWeight >= 600,
            italic: cs.fontStyle === 'italic', font: cs.fontFamily, ls: parseFloat(cs.letterSpacing) || 0,
            u: !!n.parentElement.closest('u, [data-u="1"]')};
          if (meta && !paras[paras.length - 1].length) { Object.assign(run, meta); meta = null; }
          paras[paras.length - 1].push(run);
        } else if (n.nodeType === 1) {
          if (n.dataset && n.dataset.x && n !== el) continue;   // nested marked element exports itself
          if (n.tagName === 'BR') { paras.push([]); if (n.closest('[data-soft]')) meta = {cont: true}; continue; }
          if (!vis(n)) continue;
          const isBlock = BLOCK.has(n.tagName) || getComputedStyle(n).display === 'block' || getComputedStyle(n).display === 'flex';
          if (isBlock && paras[paras.length - 1].length) paras.push([]);
          if (n.dataset && n.dataset.soft) meta = {bu: n.dataset.bu || null, num: n.dataset.num || null, lvl: +(n.dataset.lvl || 0), buc: n.dataset.buc || null, bus: n.dataset.bus ? +n.dataset.bus : null, sb: n.dataset.sb ? +n.dataset.sb : null, sa: n.dataset.sa ? +n.dataset.sa : null, lh: n.dataset.lh ? +n.dataset.lh : null, lhpx: n.dataset.lhpx ? +n.dataset.lhpx : null};
          walk(n);
          if (isBlock) paras.push([]);
        }
      }
    };
    walk(el);
    return paras.filter(p => p.length).map(p => { p[0].t = p[0].t.replace(/^\s+/, ''); p[p.length - 1].t = p[p.length - 1].t.replace(/\s+$/, ''); return p; });
  }
  // Lines Chrome actually drew: line boxes from the text's client rects, grouped by vertical centre
  // (a big figure and its small unit share a line). PPTX turns wrapping off where every paragraph
  // was one line, so PowerPoint's slightly wider CJK metrics cannot add a line and overlap the next.
  function lineCount(el) {
    const rg = document.createRange();
    rg.selectNodeContents(el);
    const rs = [...rg.getClientRects()].filter(q => q.width >= 1 && q.height >= 1).map(q => [q.top + q.height / 2, q.height]).sort((a, b) => a[0] - b[0]);
    let n = 0, c = null, hh = 0;
    for (const [m, h] of rs) {
      if (c === null || m - c > Math.min(hh, h) * 0.5) { n++; c = m; hh = h; }
    }
    return n;
  }
  // Where Chrome started each new line of a Chinese display heading, counted in characters other than spaces:
  // PowerPoint gets the same lines instead of breaking inside a word.
  function breaksOf(el) {
    if (!el.matches('.cv-title, .sc-title, .ag-h, .cl-title, .st-text') || !/[\u3400-\u9fff]/.test(el.textContent)) return null;
    const out = [], rg = document.createRange();
    let seen = 0, last = null, lastH = 0;
    const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = tw.nextNode(); n; n = tw.nextNode()) {
      let p = n.parentElement, own = true;
      for (; p && p !== el; p = p.parentElement) if (p.dataset && p.dataset.x) { own = false; break; }
      if (!own || !vis(n.parentElement)) continue;
      for (let k = 0; k < n.data.length; k++) {
        if (/\s/.test(n.data[k])) continue;
        rg.setStart(n, k); rg.setEnd(n, k + 1);
        const q = rg.getClientRects()[0];
        if (q && q.height >= 1) {
          const mid = q.top + q.height / 2;
          if (last !== null && mid - last > Math.min(lastH, q.height) * 0.5) out.push(seen);
          last = mid; lastH = q.height;
        }
        seen++;
      }
    }
    return out.length ? out : null;
  }
  function textItem(el, kind) {
    const cs = getComputedStyle(el);
    const r = rel(el.getBoundingClientRect());
    let anchor = 't';
    const disp = cs.display;
    if ((disp.includes('flex') && (cs.alignItems === 'center' && cs.flexDirection === 'row' || cs.justifyContent === 'center' && cs.flexDirection === 'column'))) anchor = 'm';
    if (disp.includes('flex') && cs.flexDirection === 'column' && /^(flex|flow)?-?end$/.test(cs.justifyContent)) anchor = 'b';
    const lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.25;
    let align = cs.textAlign;
    if (disp.includes('flex') && ((cs.flexDirection !== 'column' && cs.justifyContent === 'center') || (cs.flexDirection === 'column' && cs.alignItems === 'center'))) align = 'center';
    return {kind, ...r, paras: runsOf(el), align, anchor, line_px: lh,
      pad: [parseFloat(cs.paddingLeft), parseFloat(cs.paddingTop), parseFloat(cs.paddingRight), parseFloat(cs.paddingBottom)],
      nowrap: cs.whiteSpace === 'nowrap', lines: lineCount(el), breaks: breaksOf(el), bullet: el.tagName === 'LI' && !!el.closest('.dg-list, .cl-list'),
      rotate: cs.transform && cs.transform !== 'none' ? cs.transform : null};
  }
  // A plain linear gradient (colour stops only) exports as a native gradient fill with per-stop
  // alpha: the fades real decks use (accent to transparent, grey floor shadow, header band fade).
  function parseGrad(v) {
    if (!v || !v.startsWith('linear-gradient(') || v.includes('url(') || (v.match(/gradient\(/g) || []).length > 1) return null;
    const body = v.slice(16, -1), parts = [];
    let depth = 0, cur = '';
    for (const ch of body) {
      if (ch === '(') depth++;
      if (ch === ')') depth--;
      if (ch === ',' && depth === 0) { parts.push(cur.trim()); cur = ''; } else cur += ch;
    }
    parts.push(cur.trim());
    let angle = 180;
    if (/deg$/.test(parts[0])) angle = parseFloat(parts.shift());
    else if (parts[0].startsWith('to ')) { const m = {'to top': 0, 'to right': 90, 'to bottom': 180, 'to left': 270}; angle = m[parts.shift()]; if (angle === undefined) return null; }
    const stops = parts.map(p => { const m = p.match(/^(rgba?\([^)]*\))\s*([\d.]+%)?$/); return m ? {c: m[1], p: m[2] ? parseFloat(m[2]) : null} : null; });
    if (stops.length < 2 || stops.some(x => !x)) return null;
    stops.forEach((x, i) => { if (x.p === null) x.p = i / (stops.length - 1) * 100; });
    return {angle, stops};
  }
  // First outer box-shadow (computed form: "rgba(0, 0, 0, 0.2) 0px 6px 12px 0px"): exports as a
  // native outer shadow, the halo and drop-shadow cards of real decks.
  function parseShadow(v) {
    if (!v || v === 'none') return null;
    let depth = 0, cur = '', first = null;
    for (const ch of v + ',') {
      if (ch === '(') depth++;
      if (ch === ')') depth--;
      if (ch === ',' && depth === 0) { if (!/inset/.test(cur)) { first = cur.trim(); break; } cur = ''; } else cur += ch;
    }
    if (!first) return null;
    const c = (first.match(/rgba?\([^)]*\)/) || [null])[0];
    const n = first.replace(/rgba?\([^)]*\)/, '').trim().split(/\s+/).map(parseFloat);
    if (!c || n.length < 3 || n.some(isNaN)) return null;
    return {c, x: n[0], y: n[1], blur: n[2], spread: n[3] || 0};
  }
  function boxStyle(el) {
    const cs = getComputedStyle(el);
    const sides = ['Top','Right','Bottom','Left'].map(s => ({w: parseFloat(cs['border' + s + 'Width']) || 0, c: cs['border' + s + 'Color'], s: cs['border' + s + 'Style']}));
    const grad = cs.backgroundImage !== 'none' ? parseGrad(cs.backgroundImage) : null;
    return {bg: cs.backgroundColor, bgimg: cs.backgroundImage !== 'none' && !grad, grad, radius: parseFloat(cs.borderTopLeftRadius) || 0, borders: sides, opacity: +cs.opacity,
            oval: !!(el.dataset && el.dataset.oval === '1'),
            shadow: parseShadow(cs.boxShadow),
            shape: el.dataset ? (el.dataset.shape || null) : null, tip: el.dataset && el.dataset.tip ? +el.dataset.tip : null};
  }
  // morph names: a block marked data-morph, or the slide title, gives its shapes a stable name so
  // PowerPoint's morph transition pairs them across slides (pptx_out names them "!!<id>-<n>")
  let cur = null;
  const morphOf = (el) => { if (!el || !el.closest) return null; const m = el.closest('[data-morph]');
    return m ? m.dataset.morph : (el.closest('.hd-title') ? 'title' : null); };
  // animation targets: the spec path of the block or canvas box an item comes from (blocks[2], boxes[0]),
  // or 'title' for the slide title, so pptx_out can point p:timing at the shapes it made
  const tgtOf = (el) => { if (!el || !el.closest) return null; if (el.closest('.hd-title')) return 'title';
    const b = el.closest('[data-bk]'); return b ? b.dataset.bk.split(' ')[0] : null; };
  items.push = function (o) { const m = morphOf(cur); if (m && o && o.kind !== 'bg') o.morph = m;
    const t = tgtOf(cur); if (t && o && o.kind !== 'bg') o.tgt = t; return Array.prototype.push.call(this, o); };
  const walker = (root) => {
    for (const el of root.children) {
      if (!vis(el)) continue;
      cur = el;
      const x = el.dataset ? el.dataset.x : null;
      const r = el.getBoundingClientRect();
      if (x === 'chart') { items.push({kind: 'chart', ...rel(r), spec: JSON.parse(el.dataset.chart)}); continue; }
      if (x === 'shape') { items.push({kind: 'shape', ...rel(r), shape: JSON.parse(el.dataset.shape), idx: items.length}); el.setAttribute('data-pic-id', items.length - 1); continue; }
      if (x === 'pic') {
        const why = el.dataset.why || (el.classList.contains('cv-scrim') ? 'gradient scrim' : el.classList.contains('ico') ? 'line icon' : 'diagram geometry');
        let bx = rel(r);
        if (el.dataset.bleed) {
          const x0 = Math.max(0, bx.x), y0 = Math.max(0, bx.y);
          const x1 = Math.min(sr.width, bx.x + bx.w), y1 = Math.min(sr.height, bx.y + bx.h);
          bx = {x: x0, y: y0, w: Math.max(1, x1 - x0), h: Math.max(1, y1 - y0)};
        }
        items.push({kind: 'pic', ...bx, sel: null, idx: items.length, why, prim: el.dataset.prim || null});
        el.setAttribute('data-pic-id', items.length - 1);
        continue;
      }
      if (x === 'image') {
        items.push({kind: 'image', ...rel(r), src_kind: el.dataset.kind, path: el.dataset.path, gray: el.dataset.gray === '1',
          nw: el.naturalWidth, nh: el.naturalHeight, pos: getComputedStyle(el).objectPosition, fit: getComputedStyle(el).objectFit, opacity: +getComputedStyle(el).opacity});
        el.setAttribute('data-pic-id', items.length - 1);
        continue;
      }
      if (x === 'spark') { items.push({kind: 'spark', ...rel(r), points: JSON.parse(el.dataset.points), color: el.dataset.color}); continue; }
      if (x === 'table') {
        const rows = [];
        for (const tr of el.querySelectorAll('tr')) {
          const cells = [];
          for (const td of tr.children) {
            const cs = getComputedStyle(td);
            const parts = td.tagName === 'TH' ? [td] : Array.from(td.querySelectorAll('[data-ct]'));
            const first = parts[0] ? getComputedStyle(parts[0]) : cs;
            const tbg = getComputedStyle(tr).backgroundColor;
            const txt = p => (p.querySelector && p.querySelector('br') ? p.innerText : p.textContent);
            cells.push({t: parts.map(p => (getComputedStyle(p).textTransform === 'uppercase' ? txt(p).toUpperCase() : txt(p))).join(' ').trim(),
              w: td.getBoundingClientRect().width, color: first.color, size: parseFloat(first.fontSize), bold: +first.fontWeight >= 600,
              align: cs.textAlign, bg: cs.backgroundColor !== 'rgba(0, 0, 0, 0)' ? cs.backgroundColor : tbg, valign: cs.verticalAlign,
              bt: [parseFloat(cs.borderTopWidth) || 0, cs.borderTopColor], bb: [parseFloat(cs.borderBottomWidth) || 0, cs.borderBottomColor],
              bl: [parseFloat(cs.borderLeftWidth) || 0, cs.borderLeftColor], br: [parseFloat(cs.borderRightWidth) || 0, cs.borderRightColor],
              font: first.fontFamily, padr: parseFloat(cs.paddingRight), rs: td.rowSpan || 1, cs: td.colSpan || 1,
              tw: td.tagName !== 'TH' && parts.length ? Math.max(...parts.map(q => q.getBoundingClientRect().right)) - Math.min(...parts.map(q => q.getBoundingClientRect().left)) : 0,
              // a bar drawn before the number: the native cell text starts where Chrome put it, after the bar
              padl: (td.tagName !== 'TH' && parts[0] && td.querySelector('[data-x]')) ? Math.max(parseFloat(cs.paddingLeft), parts[0].getBoundingClientRect().left - td.getBoundingClientRect().left) : parseFloat(cs.paddingLeft)});
          }
          rows.push({h: tr.getBoundingClientRect().height, cells});
        }
        const cols = Array.from(el.querySelectorAll(':scope > colgroup > col')).map(c => c.getBoundingClientRect().width);
        items.push({kind: 'table', ...rel(r), rows, cols: cols.length ? cols : null});
        walker(el);   // bars, pills and sparklines inside cells go on top
        continue;
      }
      if (x === 'box') {
        const it = {kind: 'box', ...rel(r), style: boxStyle(el)};
        const direct = Array.from(el.childNodes).some(n => n.nodeType === 3 && n.textContent.trim());
        if (direct) Object.assign(it, {text: textItem(el, 'text')});
        items.push(it);
        if (!direct) walker(el);
        continue;
      }
      if (x === 'text') {
        const cs = getComputedStyle(el);
        const bgc = cs.backgroundColor;
        if (bgc && bgc !== 'rgba(0, 0, 0, 0)') items.push({kind: 'box', ...rel(r), style: boxStyle(el)});
        items.push(textItem(el, 'text'));
        continue;
      }
      // unmarked containers: painted background or borders become shapes
      const DECO = ['panel','hs-box','ly-box','hs-lab','ag-row','cl','sc','p-head','kpi','ly-name','bl-card','callout','cv'];
      // A table cell's fill is exported with the native table, never as a shape over it.
      const cell = el.tagName === 'TD' || el.tagName === 'TH';
      if (!cell && el.classList && (DECO.some(c => el.classList.contains(c)) || (el.getAttribute('style') || '').includes('background'))) {
        const bs = boxStyle(el);
        const hasBg = !bs.bgimg && ((bs.bg && bs.bg !== 'rgba(0, 0, 0, 0)') || !!bs.grad);
        const hasBorder = bs.borders.some(b => b.w > 0);
        if (bs.bgimg) { items.push({kind: 'pic', ...rel(r), why: 'gradient background'}); el.setAttribute('data-pic-id', items.length - 1); el.setAttribute('data-pic-bg', '1'); }
        else if (hasBg || hasBorder) items.push({kind: 'box', ...rel(r), style: bs});
      }
      walker(el);
    }
  };
  // slide background
  const scs = getComputedStyle(slide);
  items.push({kind: 'bg', color: scs.backgroundColor});
  walker(slide);
  return items;
}
"""


def _chromium_args():
    raw = os.environ.get("DECK_ENGINE_CHROMIUM_ARGS", "").strip()
    return raw.split() if raw else []


@contextmanager
def session(scale=1):
    args = _chromium_args()
    with sync_playwright() as p:
        browser = None
        for ch in ("chrome", "msedge", None):
            try:
                browser = p.chromium.launch(channel=ch, args=args) if ch else p.chromium.launch(args=args)
                break
            except Exception:
                continue
        if browser is None:
            raise RuntimeError("no Chrome, Edge or Playwright Chromium found")
        ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=scale)
        if not IMAGE_POLICY["remote"]:  # API mode: the renderer never makes a network request
            ctx.route("**/*", lambda route: route.abort() if route.request.url.startswith(("http:", "https:", "ftp:", "ws:", "wss:", "file:")) else route.continue_())
        page = ctx.new_page()
        page.set_default_timeout(int(os.environ.get("DECK_ENGINE_PAGE_TIMEOUT") or 120) * 1000)     # 30 s ended a finished deck on a loaded machine (23 Dec)
        try:
            yield page
        finally:
            browser.close()


# Chinese display headings: Chrome may break between any two Chinese characters, so a big title split a word
# (分析报 / 告). On load, Intl.Segmenter (built into Chrome) cuts the text into words and a <wbr> goes where a
# line may break; with word-break:keep-all (html.py) Chrome breaks only there, at punctuation, or, for a run too
# long for the line, anywhere. The dictionary leaves unknown compounds as single characters (滨|江|新|区), so
# runs of them pair up two by two; particles (的, 了) never start a line; prepositions, conjunctions, numerals and
# prefixes (从, 和, 四, 本, 新) never end one; a lone character opening a clause keeps to the next word; digits stay
# with their characters (降至81单).
DISPLAY_HEADS = ".cv-title, .sc-title, .ag-h, .cl-title, .st-text"
WORDS_JS = r"""
(sel) => {
  if (!(window.Intl && Intl.Segmenter)) return 0;
  const seg = new Intl.Segmenter('zh', {granularity: 'word'});
  const HAN = /^[㐀-鿿豈-﫿]+$/;
  const TRAIL = new Set('的了着过吗呢吧啊地得们'.split(''));
  const LEAD = new Set('从在对把被将由为向给让按请和与及或并而但也就都很更最是本该各每此其一二三四五六七八九十两几百千新老大小总副全高低主次原现'.split(''));
  const han = w => HAN.test(w);
  const one = w => han(w) && w.length === 1 && !TRAIL.has(w) && !LEAD.has(w);
  function breaks(parts) {
    const n = parts.length, start = new Array(n).fill(-1), len = new Array(n).fill(0), allow = new Array(n).fill(false);
    for (let k = 0; k < n; ) {
      if (!one(parts[k])) { k++; continue; }
      let j = k;
      while (j < n && one(parts[j])) j++;
      for (let m = k; m < j; m++) { start[m] = k; len[m] = j - k; }
      k = j;
    }
    for (let k = 1; k < n; k++) {
      const a = parts[k - 1], b = parts[k];
      if (!han(a) || !han(b) || TRAIL.has(b) || LEAD.has(a)) continue;
      if (LEAD.has(b) || TRAIL.has(a)) { allow[k] = true; continue; }
      if (one(b)) { const off = k - start[k]; allow[k] = len[k] >= 2 && off % 2 === 0 && len[k] - off >= 2; continue; }
      allow[k] = !(one(a) && len[k - 1] === 1 && (start[k - 1] === 0 || !han(parts[start[k - 1] - 1])));   // a lone character opening a clause stays with the next word
    }
    return allow;
  }
  let n = 0;
  for (const el of document.querySelectorAll(sel)) {
    const lang = (el.closest('[lang]') || document.documentElement).getAttribute('lang') || '';
    if (!lang.toLowerCase().startsWith('zh')) continue;
    const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const nodes = [];
    for (let t = tw.nextNode(); t; t = tw.nextNode()) nodes.push(t);
    for (const t of nodes) {
      const parts = [...seg.segment(t.data)].map(x => x.segment);
      if (parts.length < 2) continue;
      const allow = breaks(parts), frag = document.createDocumentFragment();
      parts.forEach((w, k) => {
        if (allow[k]) { frag.appendChild(document.createElement('wbr')); n++; }
        frag.appendChild(document.createTextNode(w));
      });
      t.replaceWith(frag);
    }
  }
  return n;
}
"""


def load(page, html: str):
    page.set_content(html, wait_until="load")
    page.evaluate(WORDS_JS, DISPLAY_HEADS)
    page.evaluate("document.fonts.ready.then(() => true)")
    page.wait_for_timeout(50)


def fit(page):
    return page.evaluate(FIT_JS)


def measure(page):
    return page.evaluate(MEASURE_JS)


def page_text(page) -> list[dict]:
    return page.evaluate(PAGE_TEXT_JS)


def extract(page, i):
    return page.evaluate(EXTRACT_JS, i)


def slide_png(page, i) -> bytes:
    return page.locator(f"#s{i}").screenshot(type="png")


def slide_jpeg(page, i, quality=78) -> bytes:
    """Preview shot: JPEG straight from the browser, no re-encode. A slide is about 80 KB."""
    return page.locator(f"#s{i}").screenshot(type="jpeg", quality=quality)


def element_png(page, i, pic_id) -> bytes:
    """Transparent PNG of one element only: hide the slide, show the element."""
    sel = f'#s{i} [data-pic-id="{pic_id}"]'
    js_on = """([sel]) => {
      const el = document.querySelector(sel); const slide = el.closest('.slide') || el.parentElement;
      document.documentElement.style.background = 'transparent'; document.body.style.background = 'transparent';
      slide.style.visibility = 'hidden'; el.style.visibility = 'visible';
      if (el.dataset.picBg) { for (const c of el.children) c.style.visibility = 'hidden'; }
      el.scrollIntoView({block: 'center'});
      const r = el.getBoundingClientRect(), sr = slide.getBoundingClientRect();
      const vw = window.innerWidth, vh = window.innerHeight;
      let x, y, w, h;
      if (el.dataset.bleed) {
        const x0 = Math.max(sr.left, r.left), y0 = Math.max(sr.top, r.top);
        const x1 = Math.min(sr.right, r.right), y1 = Math.min(sr.bottom, r.bottom);
        x = Math.max(0, x0); y = Math.max(0, y0); w = Math.max(1, x1 - x0); h = Math.max(1, y1 - y0);
      } else {
        x = Math.max(0, r.left); y = Math.max(0, r.top); w = Math.max(1, r.width); h = Math.max(1, r.height);
      }
      w = Math.max(1, Math.min(w, vw - x)); h = Math.max(1, Math.min(h, vh - y));
      return {x, y, w, h};
    }"""
    js_off = """([sel]) => {
      const el = document.querySelector(sel); const slide = el.closest('.slide') || el.parentElement;
      document.documentElement.style.background = ''; document.body.style.background = '';
      slide.style.visibility = ''; el.style.visibility = '';
      if (el.dataset.picBg) { for (const c of el.children) c.style.visibility = ''; }
    }"""
    r = page.evaluate(js_on, [sel])
    clip = {"x": r["x"], "y": r["y"], "width": max(r["w"], 1), "height": max(r["h"], 1)}
    try:
        try:
            png = page.screenshot(clip=clip, omit_background=True, type="png")
        except Exception:  # noqa: BLE001  (Chrome 159: a clip on a just-timed-out GPU can fail once)
            png = page.screenshot(clip=clip, omit_background=True, type="png")
    finally:
        page.evaluate(js_off, [sel])
    return png


def pdf(page, height: int = 1080) -> bytes:
    return page.pdf(width="1920px", height=f"{height}px", print_background=True, margin={"top": "0", "bottom": "0", "left": "0", "right": "0"})


def b64(png: bytes) -> str:
    return base64.b64encode(png).decode()


def platform_fonts(page, selectors: dict) -> dict:
    """Ask Chrome which installed font really drew each role (first matching element)."""
    cdp = page.context.new_cdp_session(page)
    cdp.send("DOM.enable")
    cdp.send("CSS.enable")
    root = cdp.send("DOM.getDocument", {"depth": 0})["root"]["nodeId"]
    out = {}
    for role, sel in selectors.items():
        try:
            nid = cdp.send("DOM.querySelector", {"nodeId": root, "selector": sel})["nodeId"]
            if not nid:
                continue
            fonts = cdp.send("CSS.getPlatformFontsForNode", {"nodeId": nid})["fonts"]
            out[role] = [f["familyName"] for f in sorted(fonts, key=lambda f: -f["glyphCount"])]
        except Exception:
            continue
    cdp.detach()
    return out
