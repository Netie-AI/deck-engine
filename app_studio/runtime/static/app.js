/* App runtime UI: renders app.json screens from the API of server.py. Fixed code shipped in every app; the
   model writes app.json, never this file. No network beyond this app's own /api, no innerHTML with data. */
(function () {
  'use strict';
  var S = { spec: null, filters: {}, user: '', lang: 'en', screen: null, refCache: {}, timers: [] };
  var WORDS = {
    en: { you: 'You', change: 'change', search: 'Search', add: 'Add', save: 'Save', cancel: 'Cancel', del: 'Delete', undo: 'Undo',
      saved: 'Saved', created: 'Added', deleted: 'Deleted', undone: 'Undone', export: 'Export CSV', exportx: 'Export Excel', all: 'All', close: 'Close',
      history: 'History', related: 'Related', none: 'Nothing here yet.', loading: 'Loading', required: 'required', rows: 'rows',
      confirmDel: 'Delete this record? You can undo it right after.', yourName: 'Your name (used for owner and history)', setName: 'Set your name', pickName: 'Pick your name as it appears in the data', assumption: 'Set when the app was made, not read from your files: check and edit.',
      knew: 'Knew it', notyet: 'Not yet', flip: 'Show answer', next: 'Next', shuffle: 'Shuffle', score: 'Score',
      contents: 'Contents', results: 'results', source: 'Source', open: 'Open', moveTo: 'Move to', of: 'of', prior: 'prior', target: 'target', vs: 'vs ', nameFirst: 'Set your name first (top right), then save.', pctOf: '{p} of {t}', other: 'Other', overdue: 'Overdue', ofPrev: 'of prev', showMore: 'Show {n} more', auto: 'Filled automatically', meFirst: 'Showing everyone. Set your name to see only yours.',
      created_by: 'created', updated_by: 'changed', deleted_by: 'deleted', undo_by: 'undid', more: 'more', page: 'Page', menu: 'Menu',
      findAll: 'Search everything', findHint: 'Type a name, a number or a word', print: 'Print or PDF', notes: 'Notes', notePh: 'Write a note. Type @ to link another record', noteAdd: 'Add note',
      mentions: 'Mentioned in', made: 'Made', calc: 'worked out from the other fields', today: 'Today', prevM: 'Earlier month', nextM: 'Later month', addOn: 'Add on', cant: 'needs',
      left: 'Turn left', right: 'Turn right', bigger: 'Zoom in', smaller: 'Zoom out', above: 'From above', stl: 'Save STL', hint3: 'Drag to turn. Point at a shape to read it, click to open it.' },
    zh: { you: '当前用户', change: '更改', search: '搜索', add: '新增', save: '保存', cancel: '取消', del: '删除', undo: '撤销',
      saved: '已保存', created: '已新增', deleted: '已删除', undone: '已撤销', export: '导出 CSV', exportx: '导出 Excel', all: '全部', close: '关闭',
      history: '修改记录', related: '相关记录', none: '暂无内容。', loading: '加载中', required: '必填', rows: '行',
      confirmDel: '删除这条记录？删除后可立即撤销。', yourName: '你的名字（用于负责人和修改记录）', setName: '设置你的名字', pickName: '选择数据中你的名字', assumption: '建应用时设定的假设，不来自你的文件：请核对并修改。',
      knew: '记住了', notyet: '还没记住', flip: '看答案', next: '下一张', shuffle: '打乱', score: '得分',
      contents: '目录', results: '条结果', source: '来源', open: '打开', moveTo: '移到', of: '/', prior: '上期', target: '目标', vs: '较', nameFirst: '请先在右上角设置你的名字，再保存。', pctOf: '占{t} {p}', other: '其他', overdue: '逾期', ofPrev: '较上一步', showMore: '再显示 {n} 条', auto: '自动填写', meFirst: '当前显示全部。设置你的名字后只看你的。',
      created_by: '新增', updated_by: '修改', deleted_by: '删除', undo_by: '撤销', more: '更多', page: '页', menu: '菜单',
      findAll: '搜索全部', findHint: '输入名称、编号或关键词', print: '打印或存 PDF', notes: '备注', notePh: '写备注。输入 @ 可以关联另一条记录', noteAdd: '添加备注',
      mentions: '在这些地方被提到', made: '已生成', calc: '由其他字段算出', today: '今天', prevM: '上个月', nextM: '下个月', addOn: '新增到', cant: '需要',
      left: '左转', right: '右转', bigger: '放大', smaller: '缩小', above: '俯视', stl: '保存 STL', hint3: '拖动可以转动。指向一个物体看说明，点击打开。' }
  };
  function T(k) { return (WORDS[S.lang] || WORDS.en)[k] || k; }

  /* ---------------------------------------------------------------- DOM and API helpers */
  /* the day on the wall, not in Greenwich */
  function today() { var d = new Date(); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); }

  function h(tag, attrs) {
    var e = document.createElement(tag);
    if (attrs) for (var k in attrs) {
      var v = attrs[k];
      if (v === undefined || v === null || v === false) continue;
      if (k === 'class') e.className = v;
      else if (k === 'text') e.textContent = v;
      else if (k.slice(0, 2) === 'on') e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? '' : v);
    }
    for (var i = 2; i < arguments.length; i++) add(e, arguments[i]);
    return e;
  }
  function add(e) {
    for (var i = 1; i < arguments.length; i++) {
      var kid = arguments[i];
      if (kid === null || kid === undefined || kid === false) continue;
      if (Array.isArray(kid)) { kid.forEach(function (k) { add(e, k); }); continue; }
      e.appendChild(typeof kid === 'object' ? kid : document.createTextNode(String(kid)));
    }
    return e;
  }
  function store(k, v) {
    try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; }
    return null;
  }
  function api(method, path, body) {
    var opt = { method: method, headers: { 'X-User': encodeURIComponent(S.user || '') } };
    if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    return fetch('api/' + path, opt).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) { var e = new Error(j.error || ('HTTP ' + r.status)); e.status = r.status; e.data = j; throw e; }
        return j;
      });
    });
  }
  function qs(obj) {
    var p = [];
    for (var k in obj) if (obj[k] !== undefined && obj[k] !== null && obj[k] !== '') p.push(encodeURIComponent(k) + '=' + encodeURIComponent(obj[k]));
    return p.length ? '?' + p.join('&') : '';
  }

  /* ---------------------------------------------------------------- formats */
  function locale() { return S.lang === 'zh' ? 'zh-CN' : 'en'; }
  function colOf(table, key) { var t = S.spec.tables[table]; return (t && t.columns && t.columns[key]) || {}; }
  function fmt(v, f, cur, dec) {
    if (v === null || v === undefined || v === '') return '-';
    f = f || (typeof v === 'number' ? 'number' : 'text');
    if (f === 'text' || f === 'email' || f === 'url') return String(v);
    if (f === 'date') return String(v).slice(0, 10);
    if (f === 'month') {
      var mm = /^(\d{4})-(\d{2})$/.exec(String(v).slice(0, 7));
      if (!mm) return String(v);
      try { return new Intl.DateTimeFormat(locale(), { month: 'short', year: 'numeric', timeZone: 'UTC' }).format(new Date(Date.UTC(+mm[1], +mm[2] - 1, 1))); } catch (e) { return String(v).slice(0, 7); }
    }
    if (f === 'boolean') return v ? 'Yes' : 'No';
    var n = Number(v);
    if (isNaN(n)) return String(v);
    var fixed = dec !== undefined && dec !== null ? { minimumFractionDigits: dec, maximumFractionDigits: dec } : null;
    var o = { maximumFractionDigits: Math.abs(n) < 10 && !Number.isInteger(n) ? 2 : (Math.abs(n) < 1000 ? 1 : 0) };
    if (f === 'int' || f === 'integer') o.maximumFractionDigits = 0;
    if (f === 'percent') return new Intl.NumberFormat(locale(), Object.assign({ style: 'percent', maximumFractionDigits: 1 }, fixed || {})).format(n);
    if (f === 'pct100') return new Intl.NumberFormat(locale(), fixed || { maximumFractionDigits: 1 }).format(n) + '%';
    if (f === 'money') { o.maximumFractionDigits = Math.abs(n) < 100 ? 2 : 0; if (cur) { o.style = 'currency'; o.currency = cur; o.currencyDisplay = 'narrowSymbol'; } }
    if (fixed) { o.minimumFractionDigits = fixed.minimumFractionDigits; o.maximumFractionDigits = fixed.maximumFractionDigits; }
    try { return new Intl.NumberFormat(locale(), o).format(n); } catch (e) { return String(n); }
  }
  /* the digits a column needs so every row shows the same number of them (no 1% beside 0.9%) */
  function decimalsFor(vals, f) {
    if (['percent', 'pct100', 'number', 'money'].indexOf(f) < 0) return null;
    var nums = vals.filter(function (v) { return typeof v === 'number'; });
    if (!nums.length) return null;
    var big = Math.max.apply(null, nums.map(Math.abs));
    if (f === 'money') return big >= 100 ? 0 : null;
    var scale = f === 'percent' ? 100 : 1, d = 0;
    nums.forEach(function (v) { var x = Math.abs(v * scale); if (Math.abs(x - Math.round(x)) > 0.05) d = 1; });
    return f === 'number' && big >= 1000 ? 0 : d;
  }
  function colFmt(c) {
    var t = c.type || 'text';
    return c.format || ({ integer: 'int', number: 'number', money: 'money', percent: 'percent', date: 'date', month: 'month', boolean: 'boolean' })[t] || 'text';
  }
  function cur() { return (S.spec.app || {}).currency; }
  var ACR = { kpi: 'KPI', otif: 'OTIF', ebitda: 'EBITDA', aov: 'AOV', ytd: 'YTD', mtd: 'MTD', qtd: 'QTD', yoy: 'YoY', mom: 'MoM', hr: 'HR',
    id: 'ID', sku: 'SKU', crm: 'CRM', roi: 'ROI', pnl: 'P&L', ly: 'LY', pp: 'pp', pct: '%', usd: 'USD', myr: 'MYR', sla: 'SLA', nps: 'NPS', vs: 'vs' };
  function human(key) {
    var s = String(key).split('_').filter(Boolean).map(function (w) { return ACR[w.toLowerCase()] || w; }).join(' ').replace(/ %/g, ' %');
    return s ? s.charAt(0).toUpperCase() + s.slice(1) : String(key);
  }
  function labelOf(table, key) { var c = colOf(table, key); return c.label || human(key); }
  /* a query column's header: the widget's own words, the preferred table's label, a label every table that has
     the column agrees on, else the name made readable (never another table's label for a different figure) */
  function colLabel(key, prefer, own) {
    if (own && own[key]) return own[key];
    if (prefer) { var p = colOf(prefer, key); if (p.label) return p.label; }
    var found = [];
    Object.keys(S.spec.tables).forEach(function (t) { var c = colOf(t, key); if (c.label && found.indexOf(c.label) < 0) found.push(c.label); });
    return found.length === 1 ? found[0] : human(key);
  }
  function anyLabel(key, prefer) { return colLabel(key, prefer); }
  function titleOf(table, row) {
    var t = S.spec.tables[table] || {}, k = t.title;
    if (k && row[k] !== null && row[k] !== undefined && row[k] !== '') return String(row[k]);
    var key = t.key || 'id';
    return (t.label || table) + ' ' + row[key];
  }

  /* ---------------------------------------------------------------- boot */
  function boot() {
    api('GET', 'spec').then(function (spec) {
      S.spec = spec;
      var app = spec.app || {};
      S.lang = app.lang === 'zh' ? 'zh' : 'en';
      document.documentElement.lang = S.lang === 'zh' ? 'zh-CN' : 'en';
      document.title = app.title || 'App';
      if (app.accent && /^#[0-9a-fA-F]{6}$/.test(app.accent)) {
        var rootEl = document.documentElement, rgb = function (x) { return [1, 3, 5].map(function (i) { return parseInt(x.slice(i, i + 2), 16); }); };
        rootEl.style.setProperty('--accent', app.accent);
        for (var ci = 1; ci < 8; ci++) {      /* two series never share the app's own colour */
          var cv = getComputedStyle(rootEl).getPropertyValue('--c' + ci).trim();
          if (!/^#[0-9a-fA-F]{6}$/.test(cv)) continue;
          var a1 = rgb(cv), a2 = rgb(app.accent), far = Math.abs(a1[0] - a2[0]) + Math.abs(a1[1] - a2[1]) + Math.abs(a1[2] - a2[2]);
          if (far < 110) rootEl.style.setProperty('--c' + ci, '#2563eb');
        }
      }
      S.user = store('app-user:' + (app.title || '')) || '';
      (spec.filters || []).forEach(function (f) {
        var d = f['default'];
        S.filters[f.param] = d === 'me' ? S.user : (d === undefined || d === null ? '' : String(d));
      });
      shell();
      window.addEventListener('hashchange', route);
      route();
    }).catch(function (e) {
      document.body.textContent = '';
      add(document.body, h('main', { class: 'fatal' }, h('h1', { text: 'This app could not start' }), h('p', { text: e.message })));
    });
  }

  function shell() {
    var app = S.spec.app || {};
    var body = document.body;
    body.textContent = '';
    var who = needsName() ? h('button', { class: 'who', type: 'button', title: T('yourName'), onclick: function () { askName(); } }, S.user ? T('you') + ': ' + S.user : T('setName')) : null;
    var tabs = h('nav', { class: 'tabs', role: 'tablist', 'aria-label': app.title || 'Screens' });
    var all = S.spec.screens || [], side = all.length > 7 || all.some(function (s) { return s.group; }), last = null;
    body.className = side ? 'side' : '';
    all.forEach(function (s) {
      if (side && s.group && s.group !== last) add(tabs, h('div', { class: 'tg', role: 'presentation' }, s.group));
      last = s.group || last;
      add(tabs, h('a', { role: 'tab', href: '#/s/' + encodeURIComponent(s.id), id: 'tab-' + s.id, 'data-screen': s.id }, s.title || s.id));
    });
    add(body, h('header', { class: 'top' },
      h('div', { class: 'brand' }, h('h1', { text: app.title || 'App' }), app.purpose ? h('p', { class: 'purpose', text: app.purpose }) : null),
      h('div', { class: 'topr' }, h('button', { class: 'find', type: 'button', onclick: palette }, h('span', { text: T('findAll') }), h('kbd', { text: 'Ctrl K' })), who)), tabs, h('section', { id: 'filters', class: 'filters', 'aria-label': 'Filters' }),
      h('main', { id: 'main', tabindex: '-1' }), h('aside', { id: 'drawer', class: 'drawer', 'aria-hidden': 'true' }),
      h('div', { id: 'toast', class: 'toast', role: 'status', 'aria-live': 'polite' }),
      h('footer', { class: 'foot' }, (S.spec.sources || []).length ? (T('source') + ': ' + S.spec.sources.join(', ')) : ''));
  }

  /* one box over every record, note, document and screen */
  function palette() {
    var old = document.getElementById('find'); if (old) { old.remove(); return; }
    var list = h('ul', { class: 'fres', role: 'listbox' }), input = h('input', { type: 'search', placeholder: T('findHint'), 'aria-label': T('findAll') });
    var box = h('div', { id: 'find', class: 'findbox', role: 'dialog', 'aria-label': T('findAll'), onclick: function (e) { if (e.target === box) box.remove(); } }, h('div', { class: 'findin' }, input, list));
    var tm = null, seq = 0;
    function row(label, title, sub, go) {
      return h('li', null, h('button', { type: 'button', onclick: function () { box.remove(); go(); } }, h('span', { class: 'fl', text: label }), h('b', { text: title }), sub ? h('span', { class: 'fs', text: sub }) : null));
    }
    function load() {
      var v = input.value.trim(), mine = ++seq;
      var scr = (S.spec.screens || []).filter(function (s) { return !v || String(s.title).toLowerCase().indexOf(v.toLowerCase()) >= 0; })
        .map(function (s) { return row(s.group || T('menu'), s.title, '', function () { location.hash = '#/s/' + s.id; }); });
      if (!v) { list.textContent = ''; add(list, scr); return; }
      api('GET', 'find' + qs({ q: v })).then(function (j) {
        if (mine !== seq) return;
        list.textContent = '';
        add(list, scr.slice(0, 4), j.rows.filter(function (r) { return r.table; }).map(function (r) {
          return row(r.label, r.title, r.sub, function () { location.hash = '#/r/' + r.table + '/' + encodeURIComponent(r.id); });
        }), j.rows.filter(function (r) { return !r.table; }).map(function (r) {
          var d = (S.spec.screens || []).filter(function (s) { return (s.widgets || []).some(function (w) { return w.type === 'docs'; }); })[0];
          return d ? row(r.label, r.title, r.sub, function () { location.hash = '#/s/' + d.id; }) : null;
        }));
        if (!list.childNodes.length) add(list, h('li', { class: 'empty', text: T('none') }));
      }).catch(function (e) { list.textContent = ''; add(list, h('li', { class: 'w-error', text: e.message })); });
    }
    input.addEventListener('input', function () { clearTimeout(tm); tm = setTimeout(load, 160); });
    box.addEventListener('keydown', function (e) {
      var bs = Array.prototype.slice.call(list.querySelectorAll('button')), i = bs.indexOf(document.activeElement);
      if (e.key === 'Escape') { e.stopPropagation(); box.remove(); }
      if (e.key === 'ArrowDown' && bs.length) { e.preventDefault(); bs[Math.min(bs.length - 1, i + 1)].focus(); }
      if (e.key === 'ArrowUp') { e.preventDefault(); if (i <= 0) input.focus(); else bs[i - 1].focus(); }
      if (e.key === 'Enter' && document.activeElement === input && bs.length) { e.preventDefault(); bs[0].click(); }
    });
    add(document.body, box); load(); input.focus();
  }
  document.addEventListener('keydown', function (e) { if ((e.ctrlKey || e.metaKey) && String(e.key).toLowerCase() === 'k' && S.spec) { e.preventDefault(); palette(); } });

  function needsName() {
    if ((S.spec.filters || []).some(function (f) { return f['default'] === 'me'; })) return true;
    return Object.keys(S.spec.tables).some(function (n) {
      var t = S.spec.tables[n]; if (!t.edit) return false;
      return Object.keys(t.columns || {}).some(function (k) { return t.columns[k]['default'] === 'me'; });
    });
  }
  function askName(after) {
    var body = openDrawer(T('yourName'));
    var listId = 'names-' + Math.random().toString(36).slice(2, 7);
    var input = h('input', { type: 'text', value: S.user || '', list: listId, 'aria-label': T('yourName') });
    var dl = h('datalist', { id: listId });
    var f = (S.spec.filters || []).filter(function (x) { return x.column === 'owner' || x['default'] === 'me'; })[0];
    if (f) api('GET', 'options/' + encodeURIComponent(f.param)).then(function (j) { j.options.forEach(function (o) { add(dl, h('option', { value: String(o) })); }); }).catch(function () {});
    var form = h('form', { class: 'form' }, h('label', { class: 'field' }, h('span', { text: T('pickName') }), input, dl),
      h('div', { class: 'acts' }, h('button', { type: 'submit', class: 'primary' }, T('save'))));
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      if (after && !input.value.trim()) { input.focus(); return; }
      S.user = input.value.trim().slice(0, 60);
      store('app-user:' + ((S.spec.app || {}).title || ''), S.user);
      (S.spec.filters || []).forEach(function (x) { if (x['default'] === 'me') S.filters[x.param] = S.user; });
      closeDrawer(true);
      if (after) { var b = document.querySelector('.who'); if (b) b.textContent = T('you') + ': ' + S.user; after(); } else { shell(); route(); }
    });
    add(body, form);
    input.focus();
  }

  function route() {
    var hsh = decodeURIComponent(location.hash.replace(/^#\/?/, ''));
    var parts = hsh.split('/');
    var screens = S.spec.screens || [];
    if (parts[0] === 'r' && parts[1] && parts[2] !== undefined) {
      if (!S.screen) showScreen(screens[0] && screens[0].id);
      openRecord(parts[1], parts.slice(2).join('/'));
      return;
    }
    closeDrawer(true);
    var sid = parts[0] === 's' ? parts[1] : (screens[0] && screens[0].id);
    showScreen(sid);
  }

  /* ---------------------------------------------------------------- screens and filters */
  function screenParams(screen) {
    var used = {};
    (screen.widgets || []).forEach(function (w) {
      [w.query].concat((w.items || []).map(function (i) { return i.query; })).concat(textQueries(w.text || '')).forEach(function (qn) {
        var qd = qn && S.spec.queries[qn];
        if (qd) qd.params.forEach(function (p) { used[p] = 1; });
      });
      if (w.table) (S.spec.filters || []).forEach(function (f) { if (f.column && colOf(w.table, f.column).type !== undefined) used[f.param] = 1; });
    });
    return used;
  }

  function showScreen(sid) {
    var screens = S.spec.screens || [];
    var screen = screens.filter(function (s) { return s.id === sid; })[0] || screens[0];
    if (!screen) return;
    S.screen = screen;
    Array.prototype.forEach.call(document.querySelectorAll('.tabs [role=tab]'), function (a) {
      var on = a.getAttribute('data-screen') === screen.id;
      a.setAttribute('aria-selected', on ? 'true' : 'false');
      a.className = on ? 'on' : '';
    });
    renderFilters(screen);
    renderScreen(screen);
  }

  function renderFilters(screen) {
    var box = document.getElementById('filters');
    box.textContent = '';
    var used = screenParams(screen);
    (S.spec.filters || []).forEach(function (f) {
      if (!used[f.param]) return;
      var id = 'f-' + f.param, input;
      var onchange = function () { S.filters[f.param] = input.value; renderScreen(S.screen); };
      if (f.type === 'date') input = h('input', { id: id, type: 'date', value: S.filters[f.param] || '', onchange: onchange });
      else if (f.type === 'text' || f.type === 'number') input = h('input', { id: id, type: f.type === 'number' ? 'number' : 'search', value: S.filters[f.param] || '', onchange: onchange });
      else {
        input = h('select', { id: id, onchange: onchange }, h('option', { value: '' }, f.empty || T('all')));
        api('GET', 'options/' + encodeURIComponent(f.param)).then(function (j) {
          j.options.forEach(function (o) { add(input, h('option', { value: String(o), selected: String(o) === S.filters[f.param] }, String(o))); });
          if (S.filters[f.param] && !j.options.map(String).includes(S.filters[f.param])) add(input, h('option', { value: S.filters[f.param], selected: true }, S.filters[f.param]));
        }).catch(function () {});
      }
      add(box, h('label', { class: 'filter', for: id }, h('span', { text: f.label || f.param }), input));
    });
    box.hidden = !box.childNodes.length;
  }

  function params(qn) {
    var qd = S.spec.queries[qn], out = {};
    if (qd) qd.params.forEach(function (p) { out[p] = S.filters[p]; });
    return out;
  }
  function runQuery(qn) {
    if (!S.spec.queries[qn]) return Promise.reject(new Error('no query ' + qn));
    return api('GET', 'q/' + encodeURIComponent(qn) + qs(params(qn)));
  }

  var WIDTH = { kpis: 4, chart: 2, table: 4, records: 4, board: 4, form: 2, text: 4, docs: 4, quiz: 4, sources: 4, timeline: 2, calendar: 4, space: 4 };

  function renderScreen(screen) {
    var main = document.getElementById('main');
    main.textContent = '';
    var grid = h('div', { class: 'grid' });
    add(main, screen.intro ? words(h('p', { class: 'intro' }), screen.intro) : null, grid);
    var ws = screen.widgets || [];
    /* a 'my ...' screen before the person has a name shows everyone: say so, with the way out */
    var mine = (S.spec.filters || []).filter(function (f) { return f['default'] === 'me' && !S.filters[f.param]; });
    var usesMine = !S.user && mine.some(function (f) {
      return ws.some(function (w) {
        var qps = [w.query].concat((w.items || []).map(function (it) { return it.query; })).map(function (qn) { return ((S.spec.queries || {})[qn] || {}).params || []; });
        return qps.some(function (ps) { return ps.indexOf(f.param) >= 0; }) || !!(f.column && w.table && colOf(w.table, f.column).type !== undefined);
      });
    });
    if (usesMine) add(grid, h('div', { class: 'notice' }, h('span', { text: T('meFirst') }),
      h('button', { type: 'button', class: 'primary', onclick: function () { askName(); } }, T('setName'))));
    var widths = ws.map(function (w) { return Math.max(1, Math.min(4, w.width || WIDTH[w.type] || 2)); });
    var used = 0;                       // a widget left alone in its row takes the rest of the row
    widths.forEach(function (wd, i) {
      if (used && used + wd > 4) { widths[i - 1] += 4 - used; used = 0; }
      used = (used + wd) % 4;
    });
    if (used && widths.length) widths[widths.length - 1] += 4 - used;
    ws.forEach(function (w, i) {
      var width = widths[i];
      var card = h('section', { class: 'w w-' + w.type + ' span' + width, 'data-widget': w.type, 'data-state': 'loading', id: 'w-' + screen.id + '-' + i });
      if (w.title) add(card, words(h('h2'), w.title));
      if (w.type === 'records' && (S.spec.tables[w.table] || {}).assumption) add(card, h('p', { class: 'note', text: T('assumption') }));
      if (w.note) add(card, words(h('p', { class: 'note' }), w.note));
      var bodyEl = h('div', { class: 'wb' }, h('p', { class: 'loading', text: T('loading') }));
      add(card, bodyEl);
      add(grid, card);
      var fn = WIDGETS[w.type];
      var done = function () { if (card.getAttribute('data-state') === 'loading') card.setAttribute('data-state', 'ok'); };
      try {
        Promise.resolve(fn ? fn(bodyEl, w, card) : Promise.reject(new Error('unknown widget ' + w.type))).then(done).catch(function (e) { fail(card, bodyEl, e); });
      } catch (e) { fail(card, bodyEl, e); }
    });
  }
  /* words with {{query.column}} placeholders: filled once their queries answer */
  function words(el, s) {
    var names = textQueries(s);
    if (!names.length) { el.textContent = s; return el; }
    el.textContent = String(s).replace(/\{\{[^}]*\}\}/g, '...');
    Promise.all(names.map(runQuery)).then(function (res) {
      var data = {}; names.forEach(function (n, i) { data[n] = res[i]; });
      el.textContent = bindText(s, data);
    }).catch(function () {});
    return el;
  }
  function fail(card, bodyEl, e) {
    card.setAttribute('data-state', 'error');
    bodyEl.textContent = '';
    add(bodyEl, h('p', { class: 'w-error', text: e.message || String(e) }));
    if (window.console) console.error('widget failed: ' + (e.message || e));
  }
  function empty(bodyEl, card) { bodyEl.textContent = ''; add(bodyEl, h('p', { class: 'empty', text: T('none') })); card.setAttribute('data-state', 'empty'); }

  /* ---------------------------------------------------------------- widgets */
  var WIDGETS = {};

  WIDGETS.kpis = function (bodyEl, w, card) {
    var groups = {};
    (w.items || []).forEach(function (it) { var qn = it.query || w.query; (groups[qn] = groups[qn] || []).push(it); });
    (w.items || []).forEach(function (it) { if (it.spark && it.spark.query && !groups[it.spark.query]) groups[it.spark.query] = []; });
    (w.items || []).forEach(function (it) {
      textQueries([it.label, it.compare_label, it.target_label].join(' ')).forEach(function (qn) { if (!groups[qn] && S.spec.queries[qn]) groups[qn] = []; });
    });
    var names = Object.keys(groups);
    return Promise.all(names.map(runQuery)).then(function (res) {
      var data = {};
      names.forEach(function (n, i) { data[n] = res[i]; });
      bodyEl.textContent = '';
      var row = h('div', { class: 'kpis' });
      (w.items || []).forEach(function (it) {
        var r = res[names.indexOf(it.query || w.query)].rows[0] || {};
        var v = r[it.value], f = it.format || (typeof v === 'number' ? 'number' : 'text');
        var dec = it.decimals;
        var tile = h('div', { class: 'kpi' }, h('div', { class: 'kl', text: it.label ? bindText(it.label, data) : human(it.value) }), h('div', { class: 'kv', text: fmt(v, f, cur(), dec) }));
        [['compare', 'prior'], ['target', 'target']].forEach(function (pair) {
          var col = it[pair[0]];
          if (!col || r[col] === null || r[col] === undefined || v === null || v === undefined) return;
          var base = Number(r[col]), d = Number(v) - base, good = it.good === 'down' ? d <= 0 : d >= 0;
          var rate = f === 'percent' || f === 'pct100';
          var mode = it.delta || (rate ? 'pp' : 'pct'), digits = dec !== undefined ? dec : 1, txt, shown;
          var word = pair[0] === 'compare' ? (it.compare_label ? bindText(it.compare_label, data) : T('prior'))
            : (it.target_label ? bindText(it.target_label, data) : T('target'));
          if (mode === 'of' && base) {     /* 42.6% of quota: a share of the target, not a change */
            var share = Number(v) / base, ok = it.good === 'down' ? share <= 1 : share >= 1;
            add(tile, h('div', { class: 'kd ' + (it.good === 'none' ? '' : ok ? 'good' : 'bad'),
              text: T('pctOf').replace('{p}', fmt(share, 'percent', null, digits)).replace('{t}', word) + ' (' + fmt(base, f, cur(), dec) + ')' }));
            return;
          }
          if (mode === 'pp') { shown = rate && f === 'percent' ? d * 100 : d; txt = shown.toFixed(digits) + ' pp'; }
          else if (mode === 'abs' || !base) { shown = d; txt = fmt(d, f, cur(), dec); }
          else { shown = d / Math.abs(base) * 100; txt = fmt(d / Math.abs(base), 'percent', null, digits); }
          var zero = Math.abs(shown) < 0.5 * Math.pow(10, -(mode === 'abs' || (!base && mode !== 'pp') ? (dec || 0) : digits));
          if (zero) txt = mode === 'pp' ? (0).toFixed(digits) + ' pp' : (mode === 'pct' && base ? '0%' : fmt(0, f, cur(), dec));
          else if (d > 0) txt = '+' + txt;
          var lab = T('vs') + word;
          add(tile, h('div', { class: 'kd ' + (zero || it.good === 'none' ? '' : good ? 'good' : 'bad'), text: txt + ' ' + lab + ' (' + fmt(base, f, cur(), dec) + ')' }));
        });
        if (it.spark && data[it.spark.query]) window.Charts.spark(tile, data[it.spark.query].rows.map(function (x) { return x[it.spark.y]; }));
        if (it.sub && r[it.sub] !== undefined) add(tile, h('div', { class: 'ks', text: String(r[it.sub]) }));
        add(row, tile);
      });
      add(bodyEl, row);
      if (!(w.items || []).length) empty(bodyEl, card);
    });
  };

  WIDGETS.chart = function (bodyEl, w, card) {
    return runQuery(w.query).then(function (res) {
      bodyEl.textContent = '';
      if (!res.rows.length) return empty(bodyEl, card);
      var host = h('div', { class: 'chart-host' });
      add(bodyEl, host);
      var y = Array.isArray(w.y) ? w.y : (w.y ? [w.y] : []);
      var labels = {};
      y.concat([w.x, w.y2]).forEach(function (k) { if (k) labels[k] = colLabel(k, null, w.labels); });
      var opts = { x: w.x, y: y, series: w.series, y2: w.y2, size: w.size, label: w.label, target: w.target, fmt: w.format, good: w.good,
        cur: cur(), lang: S.lang, labels: labels, height: w.height, endTotal: w.end_total, decimals: w.decimals,
        xLabel: w.x_label, yLabel: w.y_label, targetLabel: w.target_label || T('target'), sort: w.sort, mid: w.mid,
        words: { pctOf: T('pctOf'), other: T('other'), ofPrev: T('ofPrev') }, xFmt: w.x_format };
      var draw = function () { window.Charts.draw(host, w.chart || 'bar', res.rows, opts); };
      draw();
      var tm = null;
      window.addEventListener('resize', function () { clearTimeout(tm); tm = setTimeout(function () { if (host.isConnected) draw(); }, 150); });
      if (w.export !== false) { add(bodyEl, exportLink('q/' + w.query, params(w.query))); add(bodyEl, exportLink('q/' + w.query, params(w.query), 'xlsx')); }
    });
  };

  function exportLink(path, p, kind) {
    const x = kind === 'xlsx';
    return h('a', { class: 'export', href: 'api/export/' + path + (x ? '.xlsx' : '.csv') + qs(p || {}), download: '' }, T(x ? 'exportx' : 'export'));
  }

  /* identifiers print as they are: order 10512, not 10,512 */
  function isId(key) { return /(^|_)(id|no|code|ref|sku)$/i.test(String(key)); }
  function cellText(table, key, v, colSpec) {
    var c = table ? colOf(table, key) : {};
    if (isId(key) && !(colSpec && colSpec.format) && !c.ref && v !== null && v !== undefined) return String(v);
    var f = (colSpec && colSpec.format) || (table ? colFmt(c) : (typeof v === 'number' ? 'number' : 'text'));
    if (c.ref && v !== null && v !== undefined && S.refCache[c.ref] && S.refCache[c.ref][v] !== undefined) return S.refCache[c.ref][v];
    return fmt(v, f, cur(), colSpec ? colSpec.dec : undefined);
  }

  function dataTable(rows, cols, opts) {
    var sortKey = null, dir = 1, filterText = '', shown = 60;
    var wrap = h('div', { class: 'tw' });
    var tbl = h('table', { class: 'tbl' + (cols.length > 7 ? ' dense' : '') });
    var thead = h('thead'), tbody = h('tbody');
    add(tbl, thead, tbody);
    var hr = h('tr');
    cols.forEach(function (c) {
      var th = h('th', { scope: 'col', class: c.num ? 'num' : '' }, opts.sortable === false ? c.label : h('button', { type: 'button', onclick: function () { dir = sortKey === c.key ? -dir : 1; sortKey = c.key; draw(); } }, c.label));
      add(hr, th);
    });
    add(thead, hr);
    function draw() {
      tbody.textContent = '';
      var list = rows.filter(function (r) {
        if (!filterText) return true;
        return cols.some(function (c) { return (String(r[c.key] === null ? '' : r[c.key]) + '\n' + cellText(opts.table, c.key, r[c.key], c)).toLowerCase().indexOf(filterText) >= 0; });   /* the words people see, a customer's name too */
      });
      if (sortKey) list = list.slice().sort(function (a, b) {
        var x = a[sortKey], y = b[sortKey];
        if (x === y) return 0; if (x === null || x === undefined) return 1; if (y === null || y === undefined) return -1;
        return (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y))) * dir;
      });
      var cap = opts.limit || 500, end = Math.min(cap, shown, list.length);
      list.slice(0, end).forEach(function (r) {
        var tot = opts.totalCol && /^(sub)?total$/i.test(String(r[opts.totalCol] || ''));
        var tr = h('tr', opts.onrow ? { tabindex: '0', class: 'click' + (tot ? ' tot' : ''), onclick: function () { opts.onrow(r); }, onkeydown: function (e) { if (e.key === 'Enter') opts.onrow(r); } } : (tot ? { class: 'tot' } : null));
        cols.forEach(function (c) {
          var long = !c.num && typeof r[c.key] === 'string' && r[c.key].length > 40;    /* comments wrap instead of being cut */
          add(tr, h('td', { class: c.num ? 'num' : (long ? 'long' : '') }, cellText(opts.table, c.key, r[c.key], c)));
        });
        add(tbody, tr);
      });
      moreBtn.hidden = end >= Math.min(cap, list.length);
      moreBtn.textContent = T('showMore').replace('{n}', Math.min(100, Math.min(cap, list.length) - end));
      count.textContent = list.length + ' ' + T('rows') + (list.length > (opts.limit || 500) ? ' (' + (opts.limit || 500) + ' shown)' : '');
    }
    var count = h('span', { class: 'count' }), moreBtn = h('button', { type: 'button', class: 'more', onclick: function () { shown += 100; draw(); } });
    var tools = h('div', { class: 'tools' });
    if (opts.search !== false) add(tools, h('input', { type: 'search', placeholder: T('search'), 'aria-label': T('search'), oninput: function (e) { filterText = e.target.value.toLowerCase(); draw(); } }));
    add(tools, count, opts.extra || null);
    add(wrap, tools, h('div', { class: 'scroll' }, tbl), moreBtn);
    draw();
    return wrap;
  }

  function colsFrom(spec, available, table, own) {
    var list = spec && spec.length ? spec : available;
    return list.map(function (c) {
      var key = typeof c === 'string' ? c : c.key;
      var col = table ? colOf(table, key) : {};
      var num = ['integer', 'number', 'money', 'percent'].indexOf(col.type) >= 0 || (typeof c === 'object' && ['number', 'money', 'percent', 'int', 'pct100'].indexOf(c.format) >= 0);
      if (isId(key) && !(typeof c === 'object' && c.format)) num = false;
      return { key: key, label: (typeof c === 'object' && c.label) || (own && own[key]) || (table ? labelOf(table, key) : colLabel(key, S.prefer)), format: typeof c === 'object' ? c.format : undefined, num: num, id: isId(key) };
    });
  }

  WIDGETS.table = function (bodyEl, w, card) {
    return runQuery(w.query).then(function (res) {
      bodyEl.textContent = '';
      if (!res.rows.length) return empty(bodyEl, card);
      S.prefer = w.link && w.link.table;
      var avail = res.columns.filter(function (k) { return k !== w.total_col; });
      var cols = colsFrom(w.columns, avail, null, w.labels);
      S.prefer = null;
      cols.forEach(function (c) {
        if (c.num === false && !c.id && res.rows.length && typeof res.rows[0][c.key] === 'number') c.num = true;
        if (!c.format) c.format = (w.formats && w.formats[c.key]) || (w.format && typeof w.format === 'object' ? w.format[c.key] : undefined);
        if (!c.format && res.rows.length && res.rows.every(function (r) { return r[c.key] === null || /^\d{4}-(0[1-9]|1[0-2])$/.test(String(r[c.key])); })) c.format = 'month';
        c.dec = w.decimals && typeof w.decimals === 'object' && w.decimals[c.key] !== undefined ? w.decimals[c.key]
          : decimalsFor(res.rows.map(function (r) { return r[c.key]; }), c.format || (c.num ? 'number' : 'text'));
      });
      var link = w.link;
      add(bodyEl, dataTable(res.rows, cols, { search: w.search, limit: w.limit, sortable: w.sortable, totalCol: w.total_col,
        onrow: link && link.table ? function (r) { location.hash = '#/r/' + link.table + '/' + encodeURIComponent(r[link.key || 'id']); } : null,
        extra: w.export === false ? null : exportLink('q/' + w.query, params(w.query)) }));
    });
  };

  function tableFilterArgs(table) {
    var a = {};
    (S.spec.filters || []).forEach(function (f) { if (f.column && colOf(table, f.column).type !== undefined && S.filters[f.param]) a[f.column] = S.filters[f.param]; });
    return a;
  }

  function loadRefs(table) {
    var cols = (S.spec.tables[table] || {}).columns || {};
    return Promise.all(Object.keys(cols).filter(function (k) { return cols[k].ref; }).map(function (k) {
      var ref = cols[k].ref;
      if (S.refCache[ref]) return null;
      return api('GET', 't/' + ref + '?limit=1000').then(function (j) {
        var m = {}, key = (S.spec.tables[ref] || {}).key || 'id';
        j.rows.forEach(function (r) { m[r[key]] = titleOf(ref, r); });
        S.refCache[ref] = m;
      }).catch(function () {});
    }));
  }

  WIDGETS.records = function (bodyEl, w, card) {
    var t = S.spec.tables[w.table];
    if (!t) return Promise.reject(new Error('no table ' + w.table));
    return loadRefs(w.table).then(function () { return api('GET', 't/' + w.table + qs(Object.assign({ limit: 1000 }, tableFilterArgs(w.table), w.sort ? { sort: w.sort, dir: w.dir } : {}))); }).then(function (res) {
      bodyEl.textContent = '';
      var key = t.key || 'id';
      var cols = colsFrom(w.columns, Object.keys(t.columns).filter(function (k) { return k !== key || (t.columns[k].type || 'text') === 'text'; }).slice(0, 8), w.table);   /* an order number is read, a row number is not */
      var extra = h('span', { class: 'acts' },
        (w.add !== false && t.edit) ? h('button', { type: 'button', class: 'primary', onclick: function () { openForm(w.table, {}, null); } }, T('add') + ' ' + (t.label_one || t.label || w.table)) : null,
        exportLink('t/' + w.table, tableFilterArgs(w.table)));
      add(bodyEl, dataTable(res.rows, cols, { table: w.table, search: w.search, limit: w.limit || 500, extra: extra,
        onrow: function (r) { location.hash = '#/r/' + w.table + '/' + encodeURIComponent(r[key]); } }));
      if (res.total > res.rows.length) add(bodyEl, h('p', { class: 'note', text: res.rows.length + ' ' + T('of') + ' ' + res.total }));
    });
  };

  WIDGETS.board = function (bodyEl, w, card) {
    var t = S.spec.tables[w.table];
    if (!t) return Promise.reject(new Error('no table ' + w.table));
    var gcol = colOf(w.table, w.group), key = t.key || 'id';
    return loadRefs(w.table).then(function () { return api('GET', 't/' + w.table + qs(Object.assign({ limit: 1000 }, tableFilterArgs(w.table)))); }).then(function (res) {
      bodyEl.textContent = '';
      var lanes = (gcol.options || []).slice();
      res.rows.forEach(function (r) { var g = r[w.group] === null ? '' : String(r[w.group]); if (lanes.indexOf(g) < 0) lanes.push(g); });
      var board = h('div', { class: 'board' });
      /* done lanes: the values a stamped date column fills on (resolved, closed), else the usual words */
      var done = [], stampCol = null;
      Object.keys(t.columns || {}).forEach(function (k) { var st = t.columns[k].stamp; if (st && st.when === w.group && st['in']) { done = done.concat(st['in'].map(String)); stampCol = stampCol || k; } });
      if (!done.length) done = lanes.filter(function (l) { return /^(done|closed|resolved|completed|complete|won|lost|cancell?ed|archived)$|已完成|已关闭|已解决|赢单|输单|已取消/i.test(l); });
      var due = Object.keys(t.columns || {}).filter(function (k) { return ['date', 'datetime'].indexOf(t.columns[k].type) >= 0 && /(^|[_\s])(due|deadline)($|[_\s])|期限|截止/i.test(k + ' ' + (t.columns[k].label || '')); })[0];
      var now = today();
      var unit = String(t.label || '').toLowerCase();
      lanes.forEach(function (lane) {
        var items = res.rows.filter(function (r) { return String(r[w.group] === null ? '' : r[w.group]) === lane; });
        var total = w.value ? items.reduce(function (a, r) { return a + (Number(r[w.value]) || 0); }, 0) : null;
        var isDone = done.indexOf(lane) >= 0;
        if (isDone && stampCol) items = items.slice().sort(function (a, b) { return String(b[stampCol] || '').localeCompare(String(a[stampCol] || '')); });
        var col = h('div', { class: 'lane' + (isDone ? ' done' : ''), 'data-lane': lane },
          h('div', { class: 'lh' }, h('strong', { text: lane || '-' }),
            h('span', { text: items.length + (unit && S.lang !== 'zh' ? ' ' + unit : '') + (total !== null ? ' · ' + fmt(total, colFmt(colOf(w.table, w.value)), cur()) : '') })));
        var cap = isDone ? 6 : 40, hidden = [];
        col.addEventListener('dragover', function (e) { e.preventDefault(); col.classList.add('over'); });
        col.addEventListener('dragleave', function () { col.classList.remove('over'); });
        col.addEventListener('drop', function (e) {
          e.preventDefault(); col.classList.remove('over');
          var id = e.dataTransfer.getData('text/plain');
          if (id) move(id, lane);
        });
        items.forEach(function (r, i) {
          var late = due && !isDone && r[due] && String(r[due]).slice(0, 10) < now;
          var cardEl = h('article', { class: 'card' + (late ? ' late' : ''), draggable: t.edit ? 'true' : null, tabindex: '0',
            ondragstart: function (e) { e.dataTransfer.setData('text/plain', String(r[key])); },
            onclick: function () { location.hash = '#/r/' + w.table + '/' + encodeURIComponent(r[key]); } },
            h('div', { class: 'ct1', text: titleOf(w.table, r) }), late ? h('span', { class: 'chip bad', text: T('overdue') }) : null);
          if (i >= cap) { cardEl.hidden = true; hidden.push(cardEl); }
          (w.card || []).forEach(function (k) { if (k !== t.title) add(cardEl, h('div', { class: 'cf' }, h('span', { text: labelOf(w.table, k) }), h('b', { text: cellText(w.table, k, r[k]) }))); });
          if (t.edit && gcol.options) {
            var sel = h('select', { 'aria-label': T('moveTo'), onclick: function (e) { e.stopPropagation(); }, onchange: function (e) { move(r[key], e.target.value); } });
            gcol.options.forEach(function (o) { add(sel, h('option', { value: o, selected: o === lane }, o)); });
            add(cardEl, h('label', { class: 'mv' }, h('span', { text: T('moveTo') }), sel));
          }
          add(col, cardEl);
        });
        if (hidden.length) {    /* a done lane shows its latest cards; the rest open on demand */
          var more = h('button', { type: 'button', class: 'more', onclick: function () { hidden.forEach(function (x) { x.hidden = false; }); more.remove(); } },
            T('showMore').replace('{n}', hidden.length));
          add(col, more);
        }
        add(board, col);
      });
      add(bodyEl, board);
      function move(id, lane) {
        var b = {}; b[w.group] = lane;
        api('PATCH', 't/' + w.table + '/' + encodeURIComponent(id), b).then(function (j) { toast(T('saved'), j.audit); renderScreen(S.screen); })
          .catch(function (e) { toast(e.message); });
      }
    });
  };

  WIDGETS.form = function (bodyEl, w, card) {
    var t = S.spec.tables[w.table];
    if (!t) return Promise.reject(new Error('no table ' + w.table));
    return loadRefs(w.table).then(function () {
      bodyEl.textContent = '';
      add(bodyEl, buildForm(w.table, w.defaults || {}, null, w.fields, function (j) {
        toast(T('created'), j.audit);
        if (w.after === 'open') location.hash = '#/r/' + w.table + '/' + encodeURIComponent(j.row[t.key || 'id']);
        else renderScreen(S.screen);
      }, w.submit));
    });
  };

  function bindText(s, data) {
    return String(s).replace(/\{\{\s*([A-Za-z_]\w*)\.([A-Za-z_]\w*)(?:\|([a-z0-9]+))?\s*\}\}/g, function (_m, qn, col, f) {
      var r = (data[qn] && data[qn].rows[0]) || {};
      var v = r[col];
      if (!f && typeof v === 'string' && /^\d{4}-(0[1-9]|1[0-2])$/.test(v)) f = 'month';   // 2026-10 reads Oct 2026
      var dec;      /* a rate in words keeps one decimal (14.96% reads 15.0%, never a rounded 15%) unless it is whole */
      if ((f === 'percent' || f === 'pct100') && typeof v === 'number') dec = Math.abs(v * (f === 'percent' ? 100 : 1) % 1) < 1e-9 ? 0 : 1;
      return fmt(v, f || (typeof v === 'number' ? 'number' : 'text'), cur(), dec);
    });
  }
  function textQueries(s) {
    var out = [], re = /\{\{\s*([A-Za-z_]\w*)\./g, m;
    while ((m = re.exec(String(s)))) if (out.indexOf(m[1]) < 0) out.push(m[1]);
    return out;
  }
  function inline(el, s) {
    String(s).split(/(\*\*[^*]+\*\*)/).forEach(function (part) {
      if (/^\*\*[^*]+\*\*$/.test(part)) add(el, h('strong', { text: part.slice(2, -2) })); else add(el, part);
    });
    return el;
  }
  function paragraphs(el, s) {
    var list = null;
    String(s).split(/\n/).forEach(function (ln) {
      var m = /^\s*[-*]\s+(.*)$/.exec(ln);
      if (m) { if (!list) { list = h('ul'); add(el, list); } add(list, inline(h('li'), m[1])); return; }
      list = null;
      if (/^\s*#{1,3}\s+/.test(ln)) add(el, h('h3', { text: ln.replace(/^\s*#+\s+/, '') }));
      else if (ln.trim()) add(el, inline(h('p'), ln));
    });
  }

  WIDGETS.text = function (bodyEl, w) {
    var names = textQueries(w.text || '');
    return Promise.all(names.map(runQuery)).then(function (res) {
      var data = {};
      names.forEach(function (n, i) { data[n] = res[i]; });
      bodyEl.textContent = '';
      paragraphs(bodyEl, bindText(w.text || '', data));
    });
  };

  WIDGETS.timeline = function (bodyEl, w, card) {
    return runQuery(w.query).then(function (res) {
      bodyEl.textContent = '';
      if (!res.rows.length) return empty(bodyEl, card);
      var ol = h('ol', { class: 'timeline' });
      res.rows.forEach(function (r) {
        add(ol, h('li', null, h('time', { text: fmt(r[w.date || 'date'], 'date') }), h('strong', { text: r[w.title_col || 'title'] === null ? '' : String(r[w.title_col || 'title']) }),
          w.body && r[w.body] ? h('p', { text: String(r[w.body]) }) : null));
      });
      add(bodyEl, ol);
    });
  };

  function toneOf(w, r) { var m = w.colors || {}, v = w.color ? String(r[w.color]) : ''; return m[v] || 'c0'; }
  function opener(w, r) { return w.link && S.spec.tables[w.link.table] && r[w.link.key || 'id'] !== null ? function () { location.hash = '#/r/' + w.link.table + '/' + encodeURIComponent(r[w.link.key || 'id']); } : null; }
  function legend(w, rows) {
    var seen = {}; rows.forEach(function (r) { if (w.color && r[w.color] !== null && r[w.color] !== '') seen[r[w.color]] = toneOf(w, r); });
    return Object.keys(seen).length > 1 ? h('div', { class: 'legend' }, Object.keys(seen).map(function (k) { return h('span', null, h('i', { class: seen[k] }), k); })) : null;
  }

  WIDGETS.calendar = function (bodyEl, w, card) {
    return runQuery(w.query).then(function (res) {
      var rows = res.rows.filter(function (r) { return r[w.date]; }), now = today();
      var months = rows.map(function (r) { return String(r[w.date]).slice(0, 7); });
      var at = card.getAttribute('data-month') || (months.sort().filter(function (m) { return m >= now.slice(0, 7); })[0] || months[months.length - 1] || now.slice(0, 7));   /* this month, else the next with something in it */
      function shift(n) { var y = +at.slice(0, 4), m = +at.slice(5, 7) - 1 + n; at = new Date(Date.UTC(y, m, 1)).toISOString().slice(0, 7); draw(); }
      function draw() {
        card.setAttribute('data-month', at);
        bodyEl.textContent = '';
        var first = new Date(at + '-01T00:00:00Z'), pad = (first.getUTCDay() + 6) % 7, start = new Date(first.getTime() - pad * 864e5);
        add(bodyEl, h('div', { class: 'calh' }, h('strong', { text: fmt(at, 'month') }), h('button', { type: 'button', class: 'small', onclick: function () { shift(-1); } }, T('prevM')),
          h('button', { type: 'button', class: 'small', onclick: function () { at = now.slice(0, 7); draw(); } }, T('today')), h('button', { type: 'button', class: 'small', onclick: function () { shift(1); } }, T('nextM')), legend(w, rows)));
        var grid = h('div', { class: 'cal' });
        for (var i = 0; i < 7; i++) add(grid, h('div', { class: 'cald', text: new Intl.DateTimeFormat(locale(), { weekday: 'short', timeZone: 'UTC' }).format(new Date(start.getTime() + i * 864e5)) }));
        var weeks = Math.ceil((pad + new Date(Date.UTC(+at.slice(0, 4), +at.slice(5, 7), 0)).getUTCDate()) / 7);
        for (var k = 0; k < weeks * 7; k++) (function (day) {
          var on = rows.filter(function (r) { var a = String(r[w.date]).slice(0, 10), b = w.end && r[w.end] ? String(r[w.end]).slice(0, 10) : a; return a <= day && day <= b; });
          var cell = h('div', { class: 'day' + (day.slice(0, 7) !== at ? ' off' : '') + (day === now ? ' now' : '') }, h('div', { class: 'dn' }, String(+day.slice(8)),
            w.add ? h('button', { type: 'button', class: 'plus', title: T('addOn') + ' ' + day, 'aria-label': T('addOn') + ' ' + day, onclick: function () { var p = {}; p[w.add_date] = day; openForm(w.add, p, null); } }, '+') : null));
          var more = null;
          on.forEach(function (r, i) {
            var go = opener(w, r), ev = h(go ? 'button' : 'div', { class: 'ev ' + toneOf(w, r), type: go ? 'button' : null, title: String(r[w.title_col || 'title']), onclick: go }, String(r[w.title_col || 'title']));
            if (i > 3) { ev.hidden = true; if (!more) more = h('button', { type: 'button', class: 'more', onclick: function () { cell.querySelectorAll('[hidden]').forEach(function (x) { x.hidden = false; }); more.remove(); } }, '+' + (on.length - 4)); }
            add(cell, ev);
          });
          add(cell, more); add(grid, cell);
        })(new Date(start.getTime() + k * 864e5).toISOString().slice(0, 10));
        add(bodyEl, h('div', { class: 'calw' }, grid));
      }
      draw();
      if (!rows.length) card.setAttribute('data-state', 'empty');
    });
  };

  WIDGETS.space = function (bodyEl, w, card) {
    return runQuery(w.query).then(function (res) {
      bodyEl.textContent = '';
      if (!res.rows.length) return empty(bodyEl, card);
      var u = w.unit || 'm', things = res.rows.map(function (r) {
        var g = function (k, d) { var v = r[w[k] || k]; return v === null || v === undefined || v === '' ? d : Number(v); };
        var t = { x: g('x', 0), y: g('y', 0), z: g('z', 0), w: g('w', 1), d: g('d', 1), h: g('h', 1), label: w.label ? String(r[w.label] === null ? '' : r[w.label]) : '',
          shape: w.shape && /cyl|圆/i.test(String(r[w.shape])) ? 'cylinder' : 'box', cls: toneOf(w, r), open: opener(w, r) };
        t.tip = [w.tip ? r[w.tip] : t.label, w.color ? r[w.color] : null, [t.w, t.d, t.h].map(function (v) { return fmt(v, 'number'); }).join(' x ') + ' ' + u].filter(Boolean).join('  ');
        return t;
      });
      var host = h('div', { class: 'space-host' });
      add(bodyEl, host);
      window.Space.draw(host, things, { height: w.height || 440, floor: w.floor, stl: w.stl, name: w.title || '3D',
        words: { left: T('left'), right: T('right'), bigger: T('bigger'), smaller: T('smaller'), above: T('above'), stl: T('stl'), hint: T('hint3') } });
      add(bodyEl, legend(w, res.rows));
    });
  };

  WIDGETS.docs = function (bodyEl, w, card) {
    var results = h('div', { class: 'docres' }), view = h('article', { class: 'docview' });
    var input = h('input', { type: 'search', placeholder: T('search'), 'aria-label': T('search') });
    var tm = null;
    input.addEventListener('input', function () { clearTimeout(tm); tm = setTimeout(load, 200); });
    function load() {
      return api('GET', 'docs' + qs({ q: input.value })).then(function (j) {
        results.textContent = '';
        if (!j.rows.length) { add(results, h('p', { class: 'empty', text: T('none') })); return; }
        if (input.value) add(results, h('p', { class: 'note', text: j.rows.length + ' ' + T('results') }));
        var ul = h('ul', { class: 'toc' });
        j.rows.forEach(function (r) {
          var li = h('li', { class: 'lv' + (r.level || 1) }, h('button', { type: 'button', onclick: function () { show(r); } }, r.title || r.doc));
          if (input.value && r.snippet) add(li, mark(h('p', { class: 'snip' }), r.snippet));
          add(ul, li);
        });
        add(results, ul);
      });
    }
    function mark(el, s) {
      String(s).split(/(\[\[[^\]]*\]\])/).forEach(function (p) { if (/^\[\[.*\]\]$/.test(p)) add(el, h('mark', { text: p.slice(2, -2) })); else add(el, p); });
      return el;
    }
    function show(r) {
      view.textContent = '';
      add(view, h('h3', { text: r.title || r.doc }), h('p', { class: 'note', text: r.doc }));
      paragraphs(view, r.body || r.snippet || '');
      if (view.scrollIntoView) view.scrollIntoView({ block: 'nearest' });
    }
    bodyEl.textContent = '';
    add(bodyEl, input, h('div', { class: 'docs' }, results, view));
    return load().then(function () { if (!results.querySelector('li')) card.setAttribute('data-state', 'empty'); });
  };

  WIDGETS.quiz = function (bodyEl, w, card) {
    var src = w.query ? runQuery(w.query) : api('GET', 'qa');
    return src.then(function (res) {
      var cards = res.rows.map(function (r) { return { q: r[w.q || 'q'], a: r[w.a || 'a'] }; }).filter(function (c) { return c.q; });
      bodyEl.textContent = '';
      if (!cards.length) return empty(bodyEl, card);
      var i = 0, knew = 0, seen = 0, shown = false;
      var face = h('div', { class: 'qcard', tabindex: '0' }), stat = h('p', { class: 'note' });
      function draw() {
        face.textContent = '';
        var c = cards[i];
        add(face, h('div', { class: 'qq', text: c.q }));
        if (shown) add(face, h('div', { class: 'qa', text: c.a || '' }));
        stat.textContent = (i + 1) + ' ' + T('of') + ' ' + cards.length + '   ' + T('score') + ': ' + knew + '/' + seen;
      }
      function next(ok) { if (ok !== undefined) { seen++; if (ok) knew++; } shown = false; i = (i + 1) % cards.length; draw(); }
      add(bodyEl, face, stat, h('div', { class: 'acts' },
        h('button', { type: 'button', onclick: function () { shown = true; draw(); } }, T('flip')),
        h('button', { type: 'button', class: 'primary', onclick: function () { next(true); } }, T('knew')),
        h('button', { type: 'button', onclick: function () { next(false); } }, T('notyet')),
        h('button', { type: 'button', onclick: function () { cards.sort(function () { return Math.random() - 0.5; }); i = 0; knew = seen = 0; shown = false; draw(); } }, T('shuffle'))));
      draw();
    });
  };

  WIDGETS.sources = function (bodyEl, w, card) {
    var t = w.table;
    return api('GET', 't/' + t + qs(Object.assign({ limit: 1000 }, tableFilterArgs(t)))).then(function (res) {
      bodyEl.textContent = '';
      if (!res.rows.length) return empty(bodyEl, card);
      var g = w.group, groups = {}, order = [];
      res.rows.forEach(function (r) { var k = g ? String(r[g] || '-') : ''; if (!(k in groups)) { groups[k] = []; order.push(k); } groups[k].push(r); });
      order.forEach(function (k) {
        var box = h('div', { class: 'srcgroup' }, g ? h('h3', { text: k }) : null);
        groups[k].forEach(function (r) {
          var url = r[w.url || 'url'];
          var safe = typeof url === 'string' && /^https?:\/\//i.test(url);
          add(box, h('div', { class: 'finding' },
            h('p', { class: 'claim' }, inline(h('span'), String(r[w.claim || 'claim'] || ''))),
            r[w.quote || 'quote'] ? h('blockquote', { text: String(r[w.quote || 'quote']) }) : null,
            h('p', { class: 'cite' }, safe ? h('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, String(r[w.source || 'source'] || url)) : String(r[w.source || 'source'] || ''),
              r[w.date || 'published'] ? '  ' + String(r[w.date || 'published']) : '')));
        });
        add(bodyEl, box);
      });
    });
  };

  /* ---------------------------------------------------------------- forms */
  function inputFor(table, k, c, value) {
    var id = 'in-' + table + '-' + k + '-' + Math.random().toString(36).slice(2, 7), el;
    var v = value === null || value === undefined ? '' : value;
    if (c.ref) {
      el = h('select', { id: id, name: k }, h('option', { value: '' }, '-'));
      var m = S.refCache[c.ref] || {};
      Object.keys(m).sort(function (a, b) { return String(m[a]).localeCompare(String(m[b]), undefined, { sensitivity: 'base', numeric: true }); }).forEach(function (rid) { add(el, h('option', { value: rid, selected: String(rid) === String(v) }, m[rid])); });
    } else if (c.options) {
      /* no silent first choice: an empty pick stays empty until someone chooses (required then says so) */
      el = h('select', { id: id, name: k }, h('option', { value: '' }, c.required && v === '' ? '...' : '-'));
      c.options.forEach(function (o) { add(el, h('option', { value: o, selected: String(o) === String(v) }, o)); });
    } else if (c.type === 'boolean') {
      el = h('input', { id: id, name: k, type: 'checkbox', checked: !!v });
    } else if (c.long) {
      el = h('textarea', { id: id, name: k, rows: 3 }); el.value = v;
    } else {
      var type = { date: 'date', month: 'month', integer: 'number', number: 'number', money: 'number', percent: 'number', email: 'email', url: 'url' }[c.type] || 'text';
      el = h('input', { id: id, name: k, type: type, value: v, step: c.type === 'integer' ? '1' : (type === 'number' ? 'any' : null),
        placeholder: c.type === 'month' ? 'YYYY-MM' : null });   /* browsers without a month picker show a text box */
    }
    if (c.required) el.setAttribute('required', '');
    return { id: id, el: el };
  }
  function defaultOf(c) {
    var d = c['default'];
    if (d === 'me') return S.user; if (d === 'today') return today();
    return d === undefined ? '' : d;
  }
  function buildForm(table, preset, row, fields, onsaved, submitLabel) {
    var t = S.spec.tables[table], key = t.key || 'id';
    var keys = fields && fields.length ? fields : Object.keys(t.columns).filter(function (k) { return !t.columns[k].computed && !(k === key && (t.columns[k].type || 'integer') === 'integer'); });
    var form = h('form', { class: 'form', novalidate: true });
    var msg = h('p', { class: 'form-msg', role: 'alert' }), inputs = {};
    keys.forEach(function (k) {
      var c = t.columns[k] || {};
      if (c.computed) return;
      var v = row ? row[k] : (preset[k] !== undefined ? preset[k] : defaultOf(c));
      if (v === 'me') v = S.user;
      if (v === 'today') v = today().slice(0, c.type === 'month' ? 7 : 10);
      var inp = inputFor(table, k, c, v);
      var auto = !row && k === key && t.auto_key;     /* a text key like IT-4129 numbers itself */
      if (auto) { inp.el.removeAttribute('required'); inp.el.setAttribute('placeholder', t.auto_key); }
      if (c.stamp || c.calc) { inp.el.disabled = true; inp.el.removeAttribute('required'); } else { inputs[k] = inp.el; }   /* filled by the server when the status changes */
      add(form, h('label', { class: 'field', for: inp.id }, h('span', null, labelOf(table, k), c.required && !auto && !c.stamp && !c.calc ? h('em', { text: ' ' + T('required') }) : null), inp.el,
        c.stamp ? h('small', { text: T('auto') + ' (' + labelOf(table, c.stamp.when) + ': ' + [].concat(c.stamp['in']).join(', ') + ')' })
          : c.calc ? h('small', { text: T('calc') }) : (c.help ? h('small', { text: c.help }) : (auto ? h('small', { text: T('auto') }) : null)), h('small', { class: 'err', 'data-err': k })));
    });
    add(form, msg, h('div', { class: 'acts' }, h('button', { type: 'submit', class: 'primary' }, submitLabel || T('save'))));
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var mine = Object.keys(inputs).filter(function (k) { return (t.columns[k] || {})['default'] === 'me' && !inputs[k].value; });
      if (mine.length && !S.user) {
        if (form.closest && form.closest('#drawer')) { msg.textContent = T('nameFirst'); return; }
        askName(function () { mine.forEach(function (k) { inputs[k].value = S.user; }); form.dispatchEvent(new Event('submit', { cancelable: true })); });
        return;
      }
      var body = {};
      Object.keys(inputs).forEach(function (k) {
        var el = inputs[k];
        body[k] = el.type === 'checkbox' ? el.checked : el.value;
        if (row && String(row[k] === null ? '' : row[k]) === String(body[k])) delete body[k];
      });
      Object.keys(preset || {}).forEach(function (k) { if (!(k in body) && !row) body[k] = preset[k]; });
      Array.prototype.forEach.call(form.querySelectorAll('.err'), function (x) { x.textContent = ''; });
      msg.textContent = '';
      var req = row ? api('PATCH', 't/' + table + '/' + encodeURIComponent(row[key]), body) : api('POST', 't/' + table, body);
      req.then(function (j) { S.refCache[table] = null; onsaved(j); }).catch(function (err) {
        msg.textContent = err.message;
        var d = err.data || {};
        if (d.existing !== undefined) add(msg, ' ', h('a', { href: '#/r/' + table + '/' + encodeURIComponent(d.existing) }, T('open')));
        if (d.field) { var x = form.querySelector('[data-err="' + d.field + '"]'); if (x) x.textContent = err.message; }
      });
    });
    return form;
  }

  /* ---------------------------------------------------------------- record drawer */
  function closeDrawer(silent) {
    var d = document.getElementById('drawer');
    if (!d) return;
    d.textContent = ''; d.setAttribute('aria-hidden', 'true'); d.className = 'drawer';
    if (!silent && /^#\/?r\//.test(location.hash)) location.hash = '#/s/' + (S.screen ? S.screen.id : '');
  }
  function openDrawer(title) {
    var d = document.getElementById('drawer');
    d.textContent = ''; d.className = 'drawer open'; d.setAttribute('aria-hidden', 'false');
    add(d, h('div', { class: 'dh' }, h('h2', { text: title }), h('button', { type: 'button', class: 'x', 'aria-label': T('close'), onclick: function () { closeDrawer(false); } }, T('close'))));
    var body = h('div', { class: 'db' });
    add(d, body);
    return body;
  }
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeDrawer(false); });

  function openForm(table, preset, row) {
    var t = S.spec.tables[table];
    loadRefs(table).then(function () {
      var body = openDrawer(T('add') + ' ' + (t.label_one || t.label || table));
      add(body, buildForm(table, preset, row, null, function (j) {
        toast(T('created'), j.audit);
        location.hash = '#/r/' + table + '/' + encodeURIComponent(j.row[t.key || 'id']);
        renderScreen(S.screen);
      }));
    });
  }

  function openRecord(table, rid) {
    var t = S.spec.tables[table];
    if (!t) return;
    loadRefs(table).then(function () { return api('GET', 't/' + table + '/' + encodeURIComponent(rid)); }).then(function (j) {
      var key = t.key || 'id', row = j.row;
      var body = openDrawer(titleOf(table, row));
      var bar = h('div', { class: 'acts do' });
      (j.actions || []).forEach(function (a) {
        if (a.made !== null && a.made !== undefined) { add(bar, h('a', { class: 'chip good', href: '#/r/' + a.to + '/' + encodeURIComponent(a.made) }, T('made') + ': ' + (S.spec.tables[a.to].label_one || a.to) + ' ' + a.made)); return; }
        add(bar, h('button', { type: 'button', class: a.why ? null : 'primary', disabled: !!a.why, title: a.why ? T('cant') + ' ' + a.why : null, onclick: function () {
          api('POST', 't/' + table + '/' + encodeURIComponent(rid) + '/do/' + a.id).then(function (r) {
            S.refCache = {}; toast(a.label + ': ' + (r.id === null ? T('saved') : r.id), r.audit); renderScreen(S.screen);
            if (r.id !== null && S.spec.tables[r.table]) location.hash = '#/r/' + r.table + '/' + encodeURIComponent(r.id); else openRecord(table, rid);
          }).catch(function (e) { toast(e.message); });
        } }, a.label));
      });
      if (t.print) add(bar, h('a', { class: 'btnl', target: '_blank', rel: 'noopener', href: 'api/print/' + table + '/' + encodeURIComponent(row[key]) }, T('print')));
      if (bar.childNodes.length) add(body, bar);
      if (t.edit) {
        add(body, buildForm(table, {}, row, null, function (res) { toast(T('saved'), res.audit); renderScreen(S.screen); openRecord(table, rid); }));
        add(body, h('div', { class: 'acts' }, h('button', { type: 'button', class: 'danger', onclick: function () {
          if (!window.confirm(T('confirmDel'))) return;
          api('DELETE', 't/' + table + '/' + encodeURIComponent(rid)).then(function (r) { toast(T('deleted'), r.audit); closeDrawer(false); renderScreen(S.screen); })
            .catch(function (e) { toast(e.message); });
        } }, T('del'))));
      } else {
        var dl = h('dl', { class: 'fields' });
        Object.keys(t.columns).forEach(function (k) { add(dl, h('dt', { text: labelOf(table, k) }), h('dd', { text: cellText(table, k, row[k]) })); });
        add(body, dl);
      }
      (j.related || []).forEach(function (rel) {
        var rt = S.spec.tables[rel.table] || {}, rkey = rt.key || 'id';
        var box = h('section', { class: 'rel' }, h('h3', null, rel.label + ' (' + rel.rows.length + ')',
          rel.edit ? h('button', { type: 'button', class: 'small', onclick: function () { var p = {}; p[rel.via] = row[key]; openForm(rel.table, p, null); } }, T('add')) : null));
        var cols = colsFrom(null, Object.keys(rt.columns || {}).filter(function (k) { return k !== rkey && k !== rel.via; }).slice(0, 4), rel.table);
        if (rel.rows.length) add(box, dataTable(rel.rows, cols, { table: rel.table, search: false, limit: 50,
          onrow: function (r) { location.hash = '#/r/' + rel.table + '/' + encodeURIComponent(r[rkey]); } }));
        add(body, box);
      });
      add(body, notesBox(table, rid, j));
      if ((j.history || []).length) {
        var ul = h('ul', { class: 'history' });
        j.history.forEach(function (x) {
          add(ul, h('li', null, h('time', { text: x.at.replace('T', ' ') }), ' ', x.user + ' ' + T(x.action + '_by') + (x.changed.length && x.action === 'update' ? ': ' + x.changed.map(function (k) { return labelOf(table, k); }).join(', ') : ''),
            x.action !== 'undo' && t.edit ? h('button', { type: 'button', class: 'small', onclick: function () { undo(x.id); } }, T('undo')) : null));
        });
        add(body, h('section', { class: 'rel' }, h('h3', { text: T('history') }), ul));
      }
    }).catch(function (e) { var b = openDrawer(table); add(b, h('p', { class: 'w-error', text: e.message })); });
  }

  /* notes on a record; @ picks another record, and the note then shows on both */
  function noteText(el, s) {
    var re = /@\[([^\]\n]{1,160})\]\(([A-Za-z_]\w*)\/([^)\n]{1,120})\)/g, at = 0, m;
    while ((m = re.exec(s))) { add(el, s.slice(at, m.index), h('a', { href: '#/r/' + m[2] + '/' + encodeURIComponent(m[3]) }, m[1])); at = m.index + m[0].length; }
    return add(el, s.slice(at));
  }
  function notesBox(table, rid, j) {
    var ta = h('textarea', { rows: 2, placeholder: T('notePh'), 'aria-label': T('notes') }), pick = h('ul', { class: 'pick' }), msg = h('p', { class: 'form-msg', role: 'alert' }), tm = null, seq = 0;
    ta.addEventListener('input', function () {
      clearTimeout(tm); var mine = ++seq, m = /@([^@\[\]\n]{1,40})$/.exec(ta.value.slice(0, ta.selectionStart));
      if (!m) { pick.textContent = ''; return; }
      tm = setTimeout(function () {
        api('GET', 'find' + qs({ q: m[1].trim() })).then(function (r) {
          if (mine !== seq) return;
          pick.textContent = '';
          r.rows.filter(function (x) { return x.table; }).slice(0, 6).forEach(function (x) {
            add(pick, h('li', null, h('button', { type: 'button', onclick: function () {
              var at = ta.selectionStart, pre = ta.value.slice(0, at).replace(/@[^@\[\]\n]{1,40}$/, ''), tag = '@[' + x.title.replace(/[\[\]\n]/g, ' ') + '](' + x.table + '/' + x.id + ') ';
              ta.value = pre + tag + ta.value.slice(at); pick.textContent = ''; ta.focus();
            } }, h('span', { class: 'fl', text: x.label }), x.title)));
          });
        }).catch(function () {});
      }, 160);
    });
    var box = h('section', { class: 'rel notes' }, h('h3', { text: T('notes') }), ta, pick, msg, h('div', { class: 'acts' }, h('button', { type: 'button', onclick: function () {
      api('POST', 'notes/' + table + '/' + encodeURIComponent(rid), { text: ta.value }).then(function () { openRecord(table, rid); }).catch(function (e) { msg.textContent = e.message; });
    } }, T('noteAdd'))));
    (j.notes || []).forEach(function (n) {
      add(box, h('div', { class: 'nt' }, h('p', { class: 'note' }, n.user + '  ' + n.at.replace('T', ' ').slice(0, 16), n.user === (S.user || 'local user') ? h('button', { type: 'button', class: 'small', onclick: function () {
        api('DELETE', 'notes/' + n.id).then(function () { openRecord(table, rid); }).catch(function (e) { msg.textContent = e.message; });
      } }, T('del')) : null), noteText(h('p'), n.text)));
    });
    if ((j.mentions || []).length) {
      add(box, h('h3', { text: T('mentions') }));
      j.mentions.forEach(function (n) { add(box, h('div', { class: 'nt' }, h('p', { class: 'note' }, h('a', { href: '#/r/' + n.tbl + '/' + encodeURIComponent(n.rid) }, n.label + ': ' + n.title), '  ' + n.user), noteText(h('p'), n.text))); });
    }
    return box;
  }

  /* ---------------------------------------------------------------- toast and undo */
  function undo(aid) {
    api('POST', 'undo/' + aid).then(function () { toast(T('undone')); S.refCache = {}; route(); renderScreen(S.screen); }).catch(function (e) { toast(e.message); });
  }
  function toast(msg, aid) {
    var el = document.getElementById('toast');
    el.textContent = '';
    add(el, h('span', { text: msg }), aid ? h('button', { type: 'button', onclick: function () { undo(aid); } }, T('undo')) : null);
    el.className = 'toast show';
    clearTimeout(S.toastT);
    S.toastT = setTimeout(function () { el.className = 'toast'; }, 6000);
  }

  window.__app = { state: S, widgets: Object.keys(WIDGETS) };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
