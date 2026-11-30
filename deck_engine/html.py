"""Deck spec -> one self-contained HTML file, every slide a 1920x1080 <section>."""
from __future__ import annotations

import re

from . import blocks as B
from . import layouts as L
from .style import resolve, css_vars
from .util import esc, rich, mix, SLIDE_W, SLIDE_H

BASE_CSS = r"""
*{box-sizing:border-box;margin:0;padding:0}
html,body{background:#3b3f45}
body{font-family:var(--f-body);color:var(--ink);-webkit-font-smoothing:antialiased}
.slide{width:1920px;height:1080px;position:relative;overflow:hidden;background:var(--paper);margin:0 auto 24px;
  font-size:var(--t-body);line-height:1.4;font-kerning:normal}
.abs{position:absolute}
em.hl{font-style:normal;color:var(--accent)}
.nw{white-space:nowrap}
b{font-weight:700}
/* head */
.hd{position:absolute}
.hd-title{font-family:var(--f-display);font-size:var(--t-title);font-weight:700;line-height:1.18;letter-spacing:-.005em;color:var(--ink)}
.hd-sub{font-size:var(--t-subtitle);color:var(--muted);line-height:1.4;margin-top:8px}
.hd-kick{font-size:var(--t-small);font-weight:700;letter-spacing:.16em;text-transform:uppercase;color:var(--accent);margin-bottom:10px}
.hd-label{position:absolute;right:0;top:6px;font-size:var(--t-foot);font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--muted);text-align:right}
.hd-rule{position:absolute;left:0;right:0;height:1px;background:var(--line)}
.hd-rule i{position:absolute;left:0;top:-1px;width:96px;height:3px;background:var(--accent)}
.hd-bar{position:absolute;left:0;top:4px;width:8px;background:var(--accent)}
.hd-band{display:flex;justify-content:space-between;font-size:var(--t-foot);letter-spacing:.12em;text-transform:uppercase;font-weight:700;color:var(--ink);
  padding-bottom:8px;border-bottom:2px solid var(--ink);margin-bottom:14px}
.hd-band span:last-child{color:var(--muted)}
.tabs{position:absolute;right:0;top:0;display:flex;gap:4px}
.tab{width:112px;height:30px;display:flex;align-items:center;justify-content:center;font-size:var(--t-foot);color:var(--muted);background:var(--card)}
.tab.on{background:var(--accent);color:var(--accent-ink);font-weight:700}
/* footer */
.ft{position:absolute;display:flex;align-items:center;gap:28px;font-size:var(--t-foot);color:var(--muted);line-height:1.3}
.ft-src{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ft-label{font-weight:700;letter-spacing:.1em;text-transform:uppercase;font-size:var(--t-foot)}
.ft-page{font-family:var(--f-num);font-weight:700;color:var(--ink)}
.ft-rule{position:absolute;height:1px;background:var(--line)}
/* panels */
.panel{position:relative;display:flex;flex-direction:column;overflow:hidden}
.panel-filled{background:var(--card-bg);border-radius:var(--radius)}
.panel-outline{background:var(--paper);border:1px solid var(--card-line);border-radius:var(--radius)}
.panel-glass{background:var(--card-bg);border:1px solid var(--card-line);border-radius:var(--radius)}
.panel-strip{background:var(--paper);border:1px solid var(--card-line)}
.p-head{display:flex;align-items:center;gap:12px;flex:none}
.p-head-filled,.p-head-outline,.p-head-glass{padding:0 20px;margin-top:8px}
.p-head-strip{background:var(--accent);color:var(--accent-ink);padding:0 16px}
.p-head-strip .p-title{color:var(--accent-ink);font-size:var(--t-h3)}
.p-head-none,.p-head-bare{border-bottom:1px solid var(--line);margin-bottom:6px}
.p-title{font-size:var(--t-h3);font-weight:700;color:var(--ink);flex:1;min-width:0;line-height:1.2}
.p-note{font-size:var(--t-foot);color:var(--muted);white-space:nowrap}
.p-head-strip .p-note{color:var(--accent-ink);opacity:.85}
.p-num{font-family:var(--f-num);font-weight:700;font-size:var(--t-h3);color:var(--accent-ink);padding-right:12px;border-right:1px solid rgba(255,255,255,.5)}
.p-head-filled .p-num,.p-head-outline .p-num,.p-head-glass .p-num,.p-head-none .p-num,.p-head-bare .p-num{color:var(--accent);border-right-color:var(--line)}
.panel-filled .bl-card,.panel-glass .bl-card{background:var(--paper)}
.bl-card.bl-s-dot{border-left:4px solid var(--accent)}
.bl-card .bl-dot{display:none}
.bl-spread{justify-content:space-around}
.evs{justify-content:space-around}
.hs-item{justify-content:center}

.p-body{flex:1;min-height:0;position:relative;overflow:hidden}
/* kpis */
.kpis{position:relative}
.kpi{position:absolute;top:0;display:flex;flex-direction:column;padding:18px 22px 16px}
.kpi-card{background:var(--card-bg);border-radius:var(--radius)}
.panel-outline-kpi,.kpi-card.outline{border:1px solid var(--card-line)}
.kpi-rule{border-top:3px solid var(--accent);padding:14px 4px 6px}
.kpi-top{display:flex;justify-content:space-between;align-items:center;gap:10px}
.kpi-label{font-size:var(--t-small);font-weight:600;color:var(--muted)}
.kpi-mid{flex:1;display:flex;align-items:flex-end;justify-content:space-between;gap:10px;min-height:0}
.kpi-val{font-family:var(--f-num);font-weight:700;line-height:1.18;color:var(--ink);letter-spacing:-.02em;white-space:nowrap}
.kpi-unit{font-size:.36em;font-weight:600;color:var(--muted);margin-left:6px;letter-spacing:0}
.kpi-foot{font-size:var(--t-foot);color:var(--muted);margin-top:8px}
.pill{display:inline-flex;align-items:center;padding:2px 10px;border-radius:999px;font-size:var(--t-foot);font-weight:700;white-space:nowrap;line-height:1.5}
.pill-good{background:var(--good-soft);color:var(--good)}
.pill-bad{background:var(--bad-soft);color:var(--bad)}
.pill-warn{background:var(--warn-soft);color:var(--warn-ink)}
.pill-neutral{background:var(--card);color:var(--muted)}
/* tables */
.tbl{border-collapse:collapse;table-layout:fixed;color:var(--ink)}
.tbl th{font-size:calc(var(--t-foot) * var(--fit,1));font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.06em;
  border-bottom:2px solid var(--ink);padding:0 10px;vertical-align:bottom;padding-bottom:8px}
.tbl td{border-bottom:1px solid var(--line);padding:0 10px;vertical-align:middle;overflow:hidden}
.tbl td:first-child,.tbl th:first-child{padding-left:4px}
.tbl tr.tr-hl td{background:var(--accent-soft)}
.tbl tr.tr-total td{font-weight:700;border-top:2px solid var(--ink);border-bottom:none}
.tbl td:first-child{font-weight:600}
.pos{color:var(--good);font-weight:700}.neg{color:var(--bad);font-weight:700}
td.barcell{white-space:nowrap}
.cbar{display:inline-block;width:58%;height:12px;vertical-align:middle;position:relative}
.cbar-fill{position:absolute;left:0;top:0;bottom:0;background:var(--bar)}
.cbar-val{display:inline-block;width:40%;text-align:right;font-variant-numeric:tabular-nums}
.spark{display:inline-block;vertical-align:middle}
td{font-variant-numeric:tabular-nums}
/* bullets */
.bl{list-style:none;display:flex;flex-direction:column;gap:calc(16px * var(--fit,1));overflow:hidden}
.bl-item{display:flex;gap:14px;align-items:flex-start}
.bl-card{flex:1;background:var(--card-bg);border-radius:var(--radius);padding:16px 20px;align-items:center;min-height:0}
.panel-outline .bl-card,.panel-strip .bl-card{background:var(--card)}
.bl-num{flex:none;width:36px;height:36px;border-radius:50%;background:var(--accent);color:var(--accent-ink);display:flex;align-items:center;justify-content:center;
  font-family:var(--f-num);font-weight:700;font-size:var(--t-small)}
.bl-dot{flex:none;width:8px;height:8px;background:var(--accent);margin-top:.62em}
.bl-check{flex:none;color:var(--accent);font-weight:700}
.bl-body{flex:1;min-width:0}
.bl-title{font-size:calc(var(--t-body) * var(--fit,1));font-weight:700;line-height:1.3;color:var(--ink)}
.bl-text{font-size:calc(var(--t-small) * var(--fit,1));color:var(--muted);line-height:1.45;margin-top:3px}
.bl-s-dot .bl-text,.bl-item:not(:has(.bl-title)) .bl-text{font-size:calc(var(--t-body) * var(--fit,1));color:var(--ink);margin-top:0}
.bl-val{flex:none;font-family:var(--f-num);font-weight:700;font-size:calc(var(--t-h3) * 1.15 * var(--fit,1));color:var(--accent);margin-left:auto}
/* text */
.tx{overflow:hidden}
.tx p{font-size:calc(var(--t-body) * var(--fit,1));line-height:1.5;margin-bottom:10px}
.tx .tx-lead{font-size:calc(var(--t-h3) * 1.05 * var(--fit,1));font-weight:700;line-height:1.35}
/* callout */
.callout{display:flex;align-items:center;gap:20px;padding:14px 24px;border-radius:var(--radius);overflow:hidden}
.co-accent{background:var(--accent);color:var(--accent-ink)}
.co-soft{background:var(--accent-soft);color:var(--ink)}
.co-ink{background:var(--ink);color:var(--paper)}
.co-label{flex:none;font-weight:700;font-size:var(--t-small);padding:4px 14px;border-radius:4px;background:rgba(255,255,255,.2)}
.co-soft .co-label{background:var(--accent);color:var(--accent-ink)}
.co-text{font-size:calc(var(--t-body) * var(--fit,1));font-weight:600;line-height:1.4}
/* images */
.fig{display:flex;flex-direction:column}
.img{display:block}
.img-cap{font-size:var(--t-foot);color:var(--muted);font-style:italic;line-height:1.4;padding-top:8px}
.icards{position:relative}
.ic{position:absolute;top:0;display:flex;flex-direction:column}
.ic-img{position:relative;flex:none}
.ic-badge{position:absolute;top:12px;right:12px;background:var(--paper);color:var(--ink);font-weight:700;font-size:var(--t-foot);padding:3px 10px;border-radius:4px}
.ic-body{padding-top:14px;overflow:hidden}
.ic-kicker{font-size:var(--t-foot);font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--accent);margin-bottom:4px}
.ic-title{font-size:calc(var(--t-h3) * var(--fit,1));font-weight:700;line-height:1.25}
.ic-text{font-size:calc(var(--t-small) * var(--fit,1));color:var(--muted);line-height:1.45;margin-top:4px}
/* big number */
.bn{display:flex;flex-direction:column;justify-content:flex-end}
.bn-label{font-size:var(--t-small);font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--accent);margin-bottom:12px}
.bn-row{display:flex;align-items:flex-end;gap:14px}
.bn-val{font-family:var(--f-num);font-weight:700;color:var(--ink);letter-spacing:-.03em}
.bn-unit{font-family:var(--f-display);font-style:italic;font-size:calc(var(--t-h3) * 1.5);color:var(--muted);padding-bottom:.6em}
.bn-text{font-size:var(--t-body);color:var(--muted);margin-top:12px}
/* events */
.evs{list-style:none;overflow:hidden;display:flex;flex-direction:column}
.ev{display:flex;align-items:baseline;gap:12px;padding:calc(12px * var(--fit,1)) 0;border-bottom:1px solid var(--line)}
.ev:last-child{border-bottom:none}
.ev-dot{flex:none;width:10px;height:10px;border-radius:50%;transform:translateY(-1px)}
.dot-accent{background:var(--accent)}.dot-good{background:var(--good)}.dot-bad{background:var(--bad)}.dot-warn{background:var(--warn)}.dot-neutral{background:var(--muted)}
.ev-body{flex:1;min-width:0;font-size:calc(var(--t-small) * var(--fit,1));line-height:1.4}
.ev-t{font-weight:700;color:var(--ink)}.ev-x{color:var(--muted)}
.ev-v{flex:none;font-weight:700;font-size:calc(var(--t-small) * var(--fit,1))}
.v-accent{color:var(--accent)}.v-good{color:var(--good)}.v-bad{color:var(--bad)}.v-warn{color:var(--warn)}.v-neutral{color:var(--muted)}
/* timeline */
.tl{position:relative}
.tl-line{position:absolute;left:0;height:2px;background:var(--line)}
.tl-item{position:absolute;top:0}
.tl-when{font-family:var(--f-num);font-weight:700;font-size:var(--t-small);color:var(--muted);height:26px}
.tl-when.cur{color:var(--accent)}
.tl-dot{position:absolute;top:31px;left:0;width:16px;height:16px;border-radius:50%;background:var(--paper);border:3px solid var(--muted)}
.tl-dot.cur{border-color:var(--accent);background:var(--accent)}
.tl-body{position:absolute;top:64px;left:0;right:0;bottom:0;overflow:hidden}
.tl-title{font-weight:700;font-size:calc(var(--t-body) * var(--fit,1));line-height:1.3}
.tl-text{font-size:calc(var(--t-small) * var(--fit,1));color:var(--muted);line-height:1.45;margin-top:6px}
/* quote */
.qt{display:flex;flex-direction:column;justify-content:center}
.qt-mark{font-family:Georgia,serif;font-size:120px;line-height:.8;color:var(--accent);height:70px}
.qt-mark.big{font-size:220px;height:130px}
.qt-text{font-family:var(--f-display);font-size:calc(var(--t-h3) * 1.4 * var(--fit,1));line-height:1.35;overflow:hidden}
.qt-by{font-size:var(--t-small);color:var(--muted);margin-top:14px;font-weight:700}
/* diagrams */
.diagram{color:var(--ink)}
.dg-center{display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;color:#fff}
.dg-node{font-weight:700;line-height:1.2}
.dg-sub{font-size:var(--t-foot);opacity:.85;font-weight:600;letter-spacing:.06em}
.dg-core{font-weight:700;color:var(--accent);line-height:1.2}
.dg-t{font-weight:700;line-height:1.3;margin-bottom:6px}
.dg-b{font-size:calc(var(--t-small) * var(--fit,1));line-height:1.45;color:var(--muted)}
.dg-note,.dg-level,.dg-col,.dg-cell{height:100%;overflow:hidden;display:flex;flex-direction:column;justify-content:center}
.dg-note.r{border-left:3px solid var(--accent);padding-left:14px}
.dg-note.l{border-right:3px solid var(--accent);padding-right:14px;text-align:right}
.dg-col{justify-content:flex-start}
.dg-list{list-style:none;display:flex;flex-direction:column;gap:6px}
.dg-list li{font-size:calc(var(--t-small) * var(--fit,1));line-height:1.4;padding-left:14px;position:relative;color:var(--ink)}
.dg-list li:before{content:"";position:absolute;left:0;top:.6em;width:6px;height:6px;background:var(--accent)}
.dg-axis{font-size:var(--t-foot);color:var(--muted);font-weight:700;letter-spacing:.08em;text-transform:uppercase}
.hs-lab{background:var(--accent);color:var(--accent-ink);display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:8px;border-radius:var(--radius)}
.hs-label{font-weight:700;font-size:var(--t-h3);line-height:1.25}
.hs-sub{font-size:var(--t-foot);opacity:.85;margin-top:4px}
.hs-box{background:var(--card-bg);border:1px solid var(--card-line);border-radius:var(--radius)}
.hs-item{height:100%;overflow:hidden;padding:12px 16px;display:flex;flex-direction:column;gap:8px}
.hs-head{font-weight:700;color:var(--accent);font-size:calc(var(--t-body) * var(--fit,1));padding-bottom:6px;border-bottom:1px solid var(--line)}
.hs-kv{display:flex;flex-direction:column;gap:6px}
.hs-kvr{display:flex;gap:10px;font-size:calc(var(--t-small) * var(--fit,1));line-height:1.35}
.hs-kvr .k{flex:none;width:3.2em;font-weight:700;color:var(--muted)}
.ly-box{background:var(--card-bg);border:1px solid var(--card-line);border-radius:var(--radius);overflow:hidden}
.ly-row{display:flex;height:100%;align-items:center}
.ly-name{flex:none;width:220px;height:100%;background:var(--accent);color:var(--accent-ink);display:flex;align-items:center;justify-content:center;font-weight:700}
.ly-chips{flex:1;display:flex;flex-wrap:wrap;gap:10px;padding:0 18px}
.chip{background:var(--paper);border:1px solid var(--card-line);padding:6px 14px;border-radius:4px;font-size:var(--t-small);font-weight:600}
/* charts */
.chart{position:relative}
.chart svg{display:block;overflow:visible}
/* cover */
.cv{position:absolute;inset:0;overflow:hidden}
.cv-bg{position:absolute;left:0;top:0}
.cv-faint{opacity:.55}
.cv-scrim{position:absolute;inset:0;background:linear-gradient(90deg,rgba(4,10,22,.92) 0%,rgba(4,10,22,.66) 42%,rgba(4,10,22,.08) 78%),linear-gradient(0deg,rgba(4,10,22,.7) 0%,rgba(4,10,22,0) 34%)}
.cv-top{position:absolute;display:flex;justify-content:space-between;align-items:center}
.cv-brand{font-weight:700;font-size:var(--t-small);letter-spacing:.04em;color:var(--hero-ink)}
.cv-split .cv-brand,.cv-band .cv-brand{color:var(--ink)}
.cv-conf{font-size:var(--t-foot);font-weight:700;letter-spacing:.12em;text-transform:uppercase;padding:5px 12px;border:1px solid currentColor;color:var(--hero-ink);opacity:.85}
.cv-split .cv-conf,.cv-band .cv-conf{color:var(--muted)}
.cv-text{position:absolute;color:var(--hero-ink)}
.cv-text.dark{color:var(--ink)}
.cv-kicker{font-size:var(--t-small);font-weight:700;letter-spacing:.18em;text-transform:uppercase;color:var(--hero-accent);margin-bottom:22px}
.cv-text.dark .cv-kicker{color:var(--accent)}
.cv-title{font-family:var(--f-display);font-size:calc(var(--t-title) * 2.15);line-height:1.06;font-weight:700;letter-spacing:-.02em}
.cv-title em.hl{color:var(--hero-accent)}
.cv-text.dark .cv-title em.hl{color:var(--accent)}
.cv-sub{font-size:calc(var(--t-subtitle) * 1.3);line-height:1.45;margin-top:26px;opacity:.88;max-width:1000px}
.cv-meta{display:flex;gap:80px}
.cv-meta-v{font-size:var(--t-body);font-weight:700}
.cv-meta-l{font-size:var(--t-foot);margin-top:4px}
.cv-credit{font-size:12px;color:rgba(255,255,255,.6)}
.cv-accentbar{position:absolute;width:88px;height:6px;background:var(--accent)}
.cv-bracket{position:absolute;width:44px;height:44px;border-left:4px solid var(--accent);border-top:4px solid var(--accent)}
/* section */
.sc{position:absolute;inset:0;overflow:hidden}
.sc-wmnum{position:absolute;right:60px;bottom:-120px;font-family:var(--f-num);font-weight:700;font-size:620px;line-height:1;color:var(--hero-ink);opacity:.07}
.sc-tag{font-size:var(--t-small);font-weight:700;letter-spacing:.18em;text-transform:uppercase;color:var(--hero-accent);margin-bottom:22px}
.sc-wm .sc-title{color:var(--hero-ink)}
.sc-title{font-family:var(--f-display);font-size:calc(var(--t-title) * 2.1);font-weight:700;line-height:1.08;letter-spacing:-.015em}
.sc-sub{font-size:calc(var(--t-subtitle) * 1.25);margin-top:24px;line-height:1.5;opacity:.85}
.sc-wm .sc-sub{color:var(--hero-ink)}
.sc-num{font-family:var(--f-num);font-weight:700;font-size:150px;line-height:1;color:var(--accent);margin-bottom:18px}
/* statement */
.st-kicker{font-size:var(--t-small);font-weight:700;letter-spacing:.2em;text-transform:uppercase;color:var(--muted);display:flex;align-items:center;gap:12px}
.st-kicker:before{content:"";width:10px;height:10px;border-radius:50%;background:var(--ink)}
.st-text{font-family:var(--f-display);font-size:calc(var(--t-title) * var(--fit,1));line-height:1.32;margin-top:28px;max-height:300px;overflow:hidden}
.st-note{font-size:var(--t-small);color:var(--muted);margin-top:28px;max-width:640px;line-height:1.5}
/* agenda */
.ag-h{font-family:var(--f-display);font-size:calc(var(--t-title) * 1.7);font-weight:700;line-height:1.1}
.ag-bar{width:92px;height:6px;background:var(--accent);margin:28px 0}
.ag-sub{font-size:var(--t-subtitle);color:var(--muted);line-height:1.5}
.ag-row{position:absolute;display:flex;align-items:center;gap:36px;border-bottom:1px solid var(--line)}
.ag-num{font-family:var(--f-num);font-weight:700;font-size:44px;color:var(--muted);width:80px}
.ag-title{font-size:calc(var(--t-h3) * 1.35);font-weight:700}
.ag-text{font-size:var(--t-small);color:var(--muted);margin-top:4px}
.ag-row.on .ag-num,.ag-row.on .ag-title{color:var(--accent)}
/* closing */
.cl{position:absolute;inset:0}
.cl-title{font-family:var(--f-display);font-size:calc(var(--t-title) * 2.4);font-weight:700;color:var(--hero-ink);line-height:1.05}
.cl-sub{font-size:calc(var(--t-subtitle) * 1.25);color:var(--hero-ink);opacity:.85;margin-top:24px}
.cl-list{list-style:none;margin-top:44px;display:flex;flex-direction:column;gap:14px}
.cl-list li{font-size:var(--t-h3);color:var(--hero-ink);padding-left:28px;position:relative}
.cl-list li:before{content:"";position:absolute;left:0;top:.55em;width:12px;height:3px;background:var(--hero-accent)}
.qs-text{font-family:var(--f-display);font-size:calc(var(--t-title) * 1.35);line-height:1.3}
.qs-by{font-size:var(--t-body);color:var(--muted);margin-top:30px;font-weight:700}
/* pack accents */
.pk-editorial em.hl{font-style:italic}
.pk-editorial .hd-title,.pk-editorial .bn-val,.pk-editorial .cv-title,.pk-editorial .sc-title,.pk-editorial .st-text{font-weight:400}
.pk-editorial .bn-val{letter-spacing:-.04em}
.pk-research .p-title{color:var(--accent);font-size:var(--t-small)}
.pk-research .p-head-none{border-bottom:none;margin-bottom:0}
.pk-research .tbl th{border-bottom:1px solid var(--ink)}
.pk-huawei-red .tbl th{background:var(--accent);color:#fff;border-bottom:none;text-align:center !important;vertical-align:middle;padding-bottom:0;letter-spacing:0;text-transform:none;font-size:calc(var(--t-small) * var(--fit,1))}
.pk-huawei-red .tbl td{border:1px solid var(--line)}
.pk-cinematic-blue .hd-title{font-weight:700}
.pk-dark-ops .tbl th{border-bottom-color:var(--line)}
@page{size:1920px 1080px;margin:0}
@media print{html,body{background:none}.slide{margin:0;break-after:page}}
"""


def soft_vars(st) -> str:
    c = st.c
    p = c["paper"]
    k = 0.78 if st.dark else 0.86
    warn_ink = mix(c["warn"], "#000000", 0.25) if not st.dark else c["warn"]
    bar = c["series"][0] if st.pack["name"] not in ("huawei-red",) else c["accent2"]
    return (f"--good-soft:{mix(c['good'], p, k)};--bad-soft:{mix(c['bad'], p, k)};--warn-soft:{mix(c['warn'], p, k)};"
            f"--warn-ink:{warn_ink};--bar:{bar};")


def head_html(s, st, fr, deck_meta) -> str:
    x, y, w, h = fr["head"]
    out = []
    ts = st.title_style
    kick = s.get("kicker", "")
    tabs = s.get("_tabs")
    inner = []
    if ts == "band":
        inner.append(f'<div class="hd-band"><span data-x="text">{esc(kick or deck_meta.get("org", ""))}</span><span data-x="text">{esc(deck_meta.get("date", ""))}</span></div>')
    if ts == "kicker" and kick:
        inner.append(f'<div data-x="text" class="hd-kick">{esc(kick)}</div>')
    pad = 30 if ts == "bar" else 0
    inner.append(f'<div data-x="text" class="hd-title" style="padding-left:{pad}px;max-width:{fr["title_w"]:.0f}px">{rich(s.get("title", ""))}</div>')
    if s.get("subtitle"):
        inner.append(f'<div data-x="text" class="hd-sub" style="padding-left:{pad}px;max-width:{fr["title_w"]:.0f}px">{rich(s["subtitle"])}</div>')
    if ts == "bar":
        out.append(f'<div data-x="box" class="hd-bar" style="height:{st.t["title"] * 1.1:.0f}px"></div>')
    if ts == "rule":
        out.append(f'<div class="hd-rule" data-x="box" style="top:{h - 8:.0f}px"><i data-x="box"></i></div>')
    if tabs and st.chrome.get("tabs"):
        cur = s.get("_tab")
        out.append('<div class="tabs">' + "".join(f'<span data-x="box" class="tab{" on" if i == cur else ""}">{esc(t)}</span>' for i, t in enumerate(tabs)) + "</div>")
    elif kick and ts in ("plain", "rule", "bar"):
        out.append(f'<div data-x="text" class="hd-label">{esc(kick)}</div>')
    return f'<div class="hd" style="left:{x:.0f}px;top:{y:.0f}px;width:{w:.0f}px;height:{h:.0f}px">{"".join(inner)}{"".join(out)}</div>'


SOURCE_ZH = {"Source: ": "资料来源：", "Data: ": "数据来源："}
LABELLED = re.compile(r"\s*(?:Source|Data|资料来源|数据来源|来源)\s*[:：]", re.I)


def source_label(st, deck_meta, src) -> str:
    """The pack's footer label in the deck's language; none when the line already has one."""
    if LABELLED.match(str(src or "")):
        return ""
    label = st.chrome.get("source_label", "Source: ")
    if deck_meta.get("lang") == "zh":
        label = st.chrome.get("source_label_zh") or SOURCE_ZH.get(label, label)
    return label


def foot_html(s, st, fr, idx, total, deck_meta) -> str:
    x, y, w, h = fr["foot"]
    src = s.get("source")
    src_html = f'<span data-x="text" class="ft-src">{esc(source_label(st, deck_meta, src))}{rich(src)}</span>' if src else '<span class="ft-src"></span>'
    label = f'<span data-x="text" class="ft-label">{esc(deck_meta["label"])}</span>' if deck_meta.get("label") else ""
    page = f'<span data-x="text" class="ft-page">{idx + 1}</span>'
    rule = ""
    if st.chrome.get("footer_rule"):
        rule = f'<div data-x="box" class="ft-rule" style="left:{x:.0f}px;top:{y - 10:.0f}px;width:{w:.0f}px"></div>'
    return rule + f'<div class="ft" style="left:{x:.0f}px;top:{y:.0f}px;width:{w:.0f}px;height:{h:.0f}px">{src_html}{label}{page}</div>'


def build(spec: dict, base_dir=None) -> tuple[str, dict]:
    st = resolve(spec.get("style"))
    meta = dict(spec.get("meta", {}))
    slides = spec.get("slides", [])
    sections = meta.get("sections")
    parts, info = [], []
    for i, s in enumerate(slides):
        s = dict(s)
        s["_i"] = i
        if sections and st.chrome.get("tabs") and s.get("tab") is not None:
            s["_tabs"], s["_tab"] = sections, s["tab"]
        ctx = {"slide": i, "meta": meta, "base_dir": base_dir}
        layout = s.get("layout", "auto")
        record = {"i": i, "title": s.get("title", ""), "source": s.get("source"), "blocks": []}
        if layout in L.FULL:
            inner = L.FULL_FN[layout](s, st, ctx)
            record["layout"] = layout
        else:
            s["blocks"] = [dict(b) for b in s.get("blocks", [])]
            layout, fr, placed = L.place(s, st)
            record["layout"] = layout
            body = []
            for (x, y, w, h, b) in placed:
                body.append(f'<div class="abs blk" data-type="{b["type"]}" style="left:{x:.0f}px;top:{y:.0f}px;width:{w:.0f}px;height:{h:.0f}px">'
                            f'{B.render(b, w, h, st, ctx)}</div>')
                record["blocks"].append({"type": b["type"], "box": [round(x), round(y), round(w), round(h)],
                                         "has_source": bool(b.get("source"))})
            inner = head_html(s, st, fr, meta) + "".join(body) + foot_html(s, st, fr, i, len(slides), meta)
        record["family"] = L.FAMILY.get(record["layout"], record["layout"])
        info.append(record)
        parts.append(f'<section class="slide pk-{st.pack["name"]}" id="s{i}" data-i="{i}" data-layout="{record["layout"]}">{inner}</section>')
    doc = (f'<!doctype html><html lang="{esc(meta.get("lang", "en"))}"><head><meta charset="utf-8">'
           f'<title>{esc(meta.get("title", "Deck"))}</title>'
           f'<style>:root{{{css_vars(st)}{soft_vars(st)}}}{BASE_CSS}</style></head>'
           f'<body>{"".join(parts)}</body></html>')
    return doc, {"style": {"pack": st.pack["name"], "seed": st.seed, "density": st.density,
                           "title_style": st.title_style, "card": st.card},
                 "coverage_target": st.coverage_target, "slides": info, "_style": st}
