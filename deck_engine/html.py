"""Deck spec -> one self-contained HTML file, every slide a 1920x1080 <section>."""
from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

from . import archetypes as ARCH
from . import blocks as B
from . import fonts as FONTS
from . import iconpick
from . import layouts as L
from . import pitch as PITCH
from . import presets as PR
from . import stage as STAGE
from .style import sans_cjk, resolve, css_vars, color_css_vars, slide_style
from .util import esc, kicker_html, rich, mix, contrast, hex_rgb, luminance, on_color, page_size, SLIDE_W, SLIDE_H

BASE_CSS = r"""
*{box-sizing:border-box;margin:0;padding:0}
html,body{background:#3b3f45}
body{font-family:var(--f-body);color:var(--ink);-webkit-font-smoothing:antialiased}
.slide{width:1920px;height:1080px;position:relative;overflow:hidden;background:var(--paper);color:var(--ink);margin:0 auto 24px;
  font-size:var(--t-body);line-height:1.4;font-kerning:normal}
.abs{position:absolute}
em.hl{font-style:normal;font-weight:800;color:var(--hl,var(--accent-text,var(--accent)))}
.slide.pitch-tpl .cl em.hl,.slide.pitch-tpl .cl-title em.hl,.slide.pitch-tpl .cl-sub em.hl{color:var(--hero-accent)}
.pk-pitch-light em.hl{color:#1E3557}
.pk-pitch-light .on-dark em.hl{color:#FFFFFF}
.pk-huawei-dense em.hl{color:#8F2F28}
.pk-pitch-light .ico-plate,.pk-huawei-dense .ico-plate{flex:none;display:inline-flex;align-items:center;justify-content:center;border-radius:28%;
  background:var(--plate,linear-gradient(145deg,#6FA2D8,#375787));
  box-shadow:var(--e2),inset 0 2px 0 rgba(255,255,255,.35),inset 0 -3px 6px rgba(15,39,71,.25)}
.pk-huawei-dense .ico-plate{background:linear-gradient(145deg,#D46A60,#86241C);
  box-shadow:var(--e2),inset 0 2px 0 rgba(255,255,255,.35),inset 0 -3px 6px rgba(80,16,12,.28)}
.pk-pitch-light .glass-light{background:linear-gradient(135deg,rgba(255,255,255,.42),rgba(255,255,255,.16));
  backdrop-filter:blur(24px) saturate(160%);border:1.5px solid rgba(255,255,255,.55);
  box-shadow:var(--e4),inset 0 1px 0 rgba(255,255,255,.70);border-radius:24px}
.pk-pitch-light .glass-dark,.pk-huawei-dense .glass-dark{background:linear-gradient(135deg,rgba(14,28,52,.56),rgba(14,28,52,.32));
  backdrop-filter:blur(28px) saturate(140%);border:1.5px solid rgba(255,255,255,.18);
  box-shadow:var(--e4),inset 0 1px 0 rgba(255,255,255,.22);border-radius:24px}
.pk-pitch-light .glass-panel{background:rgba(255,255,255,.86);backdrop-filter:blur(12px);
  border:1.5px solid rgba(255,255,255,.9);box-shadow:var(--e3);border-radius:40px}
.nw{white-space:nowrap}
b{font-weight:700}
/* head */
.hd{position:absolute}
.hd-title{font-family:var(--f-display);font-size:var(--t-title);font-weight:var(--title-weight,700);line-height:1.18;letter-spacing:-.005em;color:var(--title-ink,var(--ink))}
.hd-sub{font-size:var(--t-subtitle);color:var(--muted);line-height:1.4;margin-top:8px}
.hd-kick{font-size:var(--t-small);font-weight:700;letter-spacing:.16em;text-transform:uppercase;color:var(--accent-text,var(--accent));margin-bottom:10px}
.brand-logo{display:block;object-fit:contain}
.hd-logo{position:absolute;right:0;top:2px}
.ft-brand{display:flex;align-items:center}
.fl-logo{position:absolute;z-index:3}
.cv-logo{display:flex;align-items:center}
.hd-label{position:absolute;right:0;top:6px;font-size:var(--t-foot);font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--muted);text-align:right}
.hd-rule{position:absolute;left:0;right:0;height:1px;background:var(--line)}
.hd-rule i{position:absolute;left:0;top:-1px;width:96px;height:3px;background:var(--accent)}
.hd-c .hd-title,.hd-c .hd-sub,.hd-c .hd-kick{text-align:center;margin-left:auto;margin-right:auto}
.hd-c .hd-title{text-wrap:balance}
.hd-c .hd-rule i{left:50%;margin-left:-48px}
.hd-bar{position:absolute;left:0;top:4px;width:8px;background:var(--accent)}
.hd-band{display:flex;justify-content:space-between;font-size:var(--t-foot);letter-spacing:.12em;text-transform:uppercase;font-weight:700;color:var(--ink);
  padding-bottom:8px;border-bottom:2px solid var(--ink);margin-bottom:14px}
.hd-band span:last-child{color:var(--muted)}
.hd-num b{font-size:1.5em;font-weight:800;margin-right:.35em;letter-spacing:0}
.hd-rail{position:absolute;background:var(--accent)}
.tabs{position:absolute;right:0;top:0;display:flex;gap:4px}
.tab{width:112px;height:30px;display:flex;align-items:center;justify-content:center;font-size:var(--t-foot);color:var(--muted);background:var(--card)}
.tab.on{background:var(--accent);color:var(--accent-ink);font-weight:700}
/* footer */
.ft{position:absolute;display:flex;align-items:center;gap:28px;font-size:var(--t-foot);color:var(--muted);line-height:1.3}
.ft-src{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ft-label{font-weight:700;letter-spacing:.1em;text-transform:uppercase;font-size:var(--t-foot)}
.ft-page{font-family:var(--f-num);font-weight:700;color:var(--ink)}
.ft-logo{flex:none;display:block;margin:0 18px}
.ft-rule{position:absolute;height:1px;background:var(--line)}
/* panels */
.panel{position:relative;display:flex;flex-direction:column;overflow:hidden}
.panel-filled{background:var(--card-bg);border-radius:var(--radius)}
.panel-outline{background:var(--paper);border:1px solid var(--card-line);border-radius:var(--radius)}
.panel-glass{background:var(--card-bg);border:1px solid var(--card-line);border-radius:var(--radius)}
.panel-strip{background:var(--paper);border:1px solid var(--card-line)}
/* layering measured on real decks: fade strip heads, halo and drop-shadow panels */
.panel-fade{background:var(--paper);border:1px solid var(--card-line)}
.panel-halo{background:var(--paper);border-radius:var(--radius);box-shadow:0 0 12px rgba(0,0,0,.2)}
.panel-lift{background:var(--paper);border-radius:var(--radius);box-shadow:4px 4px 8px rgba(0,0,0,.3)}
.p-head{display:flex;align-items:center;gap:12px;flex:none}
.p-head-filled,.p-head-outline,.p-head-glass,.p-head-halo,.p-head-lift,.p-head-top{padding:0 20px;margin-top:8px}
.p-head-fade{padding:0 18px;border-left:6px solid var(--accent)}
.p-head-fade .p-title{color:var(--accent-text,var(--accent))}
.p-head-strip{background:var(--accent);color:var(--accent-ink);padding:0 16px}
.p-head-strip .p-title{color:var(--accent-ink);font-size:var(--t-h3)}
.p-head-none,.p-head-bare{border-bottom:1px solid var(--line);margin-bottom:6px}
.p-title{font-size:var(--t-h3);font-weight:700;color:var(--ink);flex:1;min-width:0;line-height:1.2}
.p-note{font-size:var(--t-foot);color:var(--muted);white-space:nowrap}
.p-head-strip .p-note{color:var(--accent-ink);opacity:.85}
.p-num{font-family:var(--f-num);font-weight:700;font-size:var(--t-h3);color:var(--accent-ink);padding-right:12px;border-right:1px solid rgba(255,255,255,.5)}
.p-head-filled .p-num,.p-head-outline .p-num,.p-head-glass .p-num,.p-head-fade .p-num,.p-head-halo .p-num,.p-head-lift .p-num,.p-head-none .p-num,.p-head-top .p-num,.p-head-bare .p-num{color:var(--accent);border-right-color:var(--line)}
.panel-filled .bl-card,.panel-glass .bl-card{background:var(--paper)}
.bl-card.bl-s-dot{border-left:4px solid var(--accent)}
.bl-card .bl-dot{display:none}
.bl-spread{justify-content:space-around}
.bl.bl-row{flex-direction:row;align-items:flex-start;gap:48px}.bl-row>.bl-item{flex:1 1 0;min-width:0}
.evs{justify-content:space-around}
.hs-item{justify-content:center}

.p-body{flex:1;min-height:0;position:relative;overflow:hidden}
.p-take{flex:none;display:flex;align-items:flex-start;gap:12px;padding-top:10px;border-top:1px solid var(--line);overflow:hidden}
.p-take-mark{flex:none;width:9px;height:9px;margin-top:.5em;background:var(--accent)}
.p-take-text{font-size:calc(var(--t-small) * var(--fit,1));font-weight:700;color:var(--ink);line-height:1.4}
/* key message */
.msg{position:absolute;z-index:4;display:flex;align-items:center;gap:18px;padding:0 24px 0 18px;background:var(--accent-soft);border-left:6px solid var(--accent);overflow:hidden}
.stg,.stg-sheet{z-index:0}
.msg-label{flex:none;min-width:126px;white-space:nowrap;font-weight:700;font-size:var(--t-small);color:var(--accent-on-soft,var(--accent));line-height:1.3}
.msg-text{flex:1;min-width:0;font-size:calc(var(--t-body) * var(--fit,1));font-weight:700;line-height:1.4;color:var(--ink)}
/* kpis */
.kpis{position:relative}
.kpi{position:absolute;top:0;display:flex;flex-direction:column;padding:18px 22px 16px;overflow:hidden}
.kpi-card{background:var(--card-bg);border-radius:var(--radius)}
.kpi-glass{background:rgba(16,23,38,.78);border:1px solid rgba(255,255,255,.24);border-radius:max(var(--radius),12px)}
.panel-outline-kpi,.kpi-card.outline{border:1px solid var(--card-line)}
.kpi-rule{border-top:3px solid var(--accent);padding:14px 4px 6px}
.kpi-top{display:flex;justify-content:space-between;align-items:center;gap:10px;min-width:0}
.kpi-label{flex:1;min-width:3.5em;overflow:hidden;font-size:var(--t-small);font-weight:600;color:var(--muted);line-height:1.3}
.kpi-mid{flex:1;display:flex;align-items:flex-end;justify-content:space-between;gap:10px;min-height:0}
.kpi-val{font-family:var(--f-num);font-weight:700;line-height:1.18;color:var(--ink);letter-spacing:-.02em;white-space:nowrap}
.kpi-unit{font-size:.36em;font-weight:600;color:var(--muted);margin-left:6px;letter-spacing:0}
.kpi-foot{font-size:var(--t-foot);color:var(--muted);margin-top:8px}
.kpi.kpi-side{flex-direction:row;align-items:center;gap:22px;padding:8px 22px}
.kpi-side .kpi-val{flex:none}.kpi-side .kpi-words{min-width:7.5em;flex:1}.kpi-side .kpi-top{justify-content:flex-start}.kpi-side .kpi-foot{margin-top:4px}
.pill{display:inline-flex;align-items:center;padding:2px 10px;border-radius:999px;font-size:var(--t-foot);font-weight:700;white-space:nowrap;line-height:1.5}
.tbl-grown .pill{font-size:max(var(--t-foot),.84em)}
.pill-good{background:var(--good-soft);color:var(--good-ink)}
.pill-bad{background:var(--bad-soft);color:var(--bad-ink)}
.pill-warn{background:var(--warn-soft);color:var(--warn-ink)}
.pill-done{background:#E4F1E8;color:#1E6B3A}
.pill-accent{background:var(--accent);color:#FFFFFF}
.pill-neutral{background:var(--card);color:var(--muted)}
/* tables */
.tbl{border-collapse:collapse;table-layout:fixed;color:var(--ink)}
.tbl th{font-size:calc(var(--t-foot) * var(--fit,1));font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.06em;
  border-bottom:2px solid var(--ink);padding:0 10px;vertical-align:bottom;padding-bottom:8px}
.tbl.tbl-house th{background:var(--table-header);color:var(--table-header-ink,#FFFFFF);text-transform:none;letter-spacing:0;
  border-bottom:none;text-align:center;vertical-align:middle;padding-bottom:0}
.tbl td{border-bottom:1px solid var(--line);padding:0 10px;vertical-align:middle;overflow:hidden}
.tbl td:first-child{white-space:normal}
.tbl td.numcell,.tbl td.barcell,.tbl td.heatcell,.tbl td.pillcell{white-space:nowrap;word-break:normal}
.tbl td:first-child,.tbl th:first-child{padding-left:4px}
.tbl tr.tr-hl td{background:var(--accent-soft)}
/* glass: translucent header and banded cells with white gaps (fact tables on real decks) */
.tbl.tbl-glass td,.tbl.tbl-glass th{border:2px solid var(--paper) !important}
.tbl.tbl-glass th{background:var(--glass-head) !important;color:#FFFFFF !important;text-align:center}
.tbl.tbl-glass td{background:var(--glass-cell)}
.tbl.tbl-glass td:first-child{background:var(--glass-key);padding-left:10px}
.tbl.tbl-glass tr.tr-hl td{background:var(--accent-soft)}
.tbl.tbl-glass tr.tr-total td{background:var(--glass-key)}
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
.bl-card{flex:1;background:var(--card-bg);border-radius:var(--radius);padding:16px 20px;align-items:center;min-height:min-content}.bl-tight .bl-card{padding:7px 16px}
.panel-outline .bl-card,.panel-strip .bl-card,.panel-fade .bl-card,.panel-halo .bl-card,.panel-lift .bl-card{background:var(--card)}
.bl-num{flex:none;width:36px;height:36px;border-radius:50%;background:var(--accent);color:var(--accent-ink);display:flex;align-items:center;justify-content:center;
  font-family:var(--f-num);font-weight:700;font-size:var(--t-small)}
.bl-dot{flex:none;width:8px;height:8px;background:var(--accent);margin-top:.62em}
.bl-check{flex:none;color:var(--accent);font-weight:700}
.bl-body{flex:1;min-width:0}
.bl-body.bl-inline{display:flex;align-items:baseline;gap:12px;flex-wrap:nowrap}
.bl-body.bl-inline .bl-title{flex:none}
.bl-body.bl-inline .bl-text{margin-top:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bl-title{font-size:calc(var(--t-body) * var(--fit,1));font-weight:700;line-height:1.3;color:var(--ink)}
.bl-text{font-size:calc(var(--t-small) * var(--fit,1));color:var(--muted);line-height:1.45;margin-top:3px}
.bl-s-dot .bl-text,.bl-item:not(:has(.bl-title)) .bl-text{font-size:calc(var(--t-body) * var(--fit,1));color:var(--ink);margin-top:0}
.bl-flow{display:grid;position:relative;gap:0 18px;align-content:start}
.bl-flow .bl-item{flex-direction:column;align-items:center;text-align:center;gap:10px;position:relative;z-index:1}
.bl-flow .bl-num{width:44px;height:44px;font-size:var(--t-body);box-shadow:0 0 0 6px var(--paper)}
.bl-flow .bl-body{width:100%}
.bl-flow .bl-title{font-size:calc(var(--t-h3) * var(--fit,1));color:var(--accent-text,var(--accent))}
.bl-flow .bl-text{color:var(--ink);font-size:calc(var(--t-body) * var(--fit,1))}
.bl-rail{position:absolute;height:2px;background:var(--accent);opacity:.35;z-index:0}
.bl-val{flex:none;font-family:var(--f-num);font-weight:700;font-size:calc(var(--t-h3) * 1.15 * var(--fit,1));color:var(--accent-text,var(--accent));margin-left:auto}
/* text */
.tx{overflow:hidden}
.tx p{font-size:calc(var(--t-body) * var(--fit,1));line-height:1.5;margin-bottom:10px}
.tx .tx-lead{font-size:calc(var(--t-h3) * 1.05 * var(--fit,1));font-weight:700;line-height:1.35}
/* callout */
.callout{display:flex;align-items:center;gap:20px;padding:14px 24px;border-radius:var(--radius);overflow:hidden}
.co-accent{background:var(--accent);color:var(--accent-ink)}
.co-soft{background:var(--accent-soft);color:var(--ink)}
.co-ink{background:var(--ink);color:var(--paper)}
.co-lift{background:var(--card);color:var(--ink);box-shadow:4px 4px 8px rgba(0,0,0,.3)}
.co-lift .co-label{background:var(--accent);color:var(--accent-ink)}
.co-lift .co-text{font-weight:700}
.co-accent em.hl,.co-ink em.hl{color:inherit;text-decoration:underline;text-underline-offset:5px}
.co-label{flex:none;font-weight:700;font-size:var(--t-small);padding:4px 14px;border-radius:4px;background:rgba(255,255,255,.2)}
.co-soft .co-label{background:var(--accent);color:var(--accent-ink)}
.co-text{font-size:calc(var(--t-body) * var(--fit,1));font-weight:600;line-height:1.4}
/* images */
.fig{display:flex;flex-direction:column}
.img{display:block}
.img-frame{display:flex;flex-direction:column;overflow:hidden;background:var(--card);border:1px solid var(--card-line);border-radius:max(var(--radius),10px);box-shadow:0 6px 18px rgba(0,0,0,.14)}
.img-bbar{display:flex;align-items:center;gap:6px;padding:0 12px;background:var(--card);border-bottom:1px solid var(--card-line);flex:none}
.img-bdot{width:8px;height:8px;border-radius:50%;background:var(--muted);opacity:.5}
.img-burl{margin-left:8px;font-family:var(--f-num);font-size:var(--t-foot);color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.img-bbody{position:relative;overflow:hidden;flex:1;min-height:0}
.img-cap{font-size:var(--t-foot);color:var(--muted);font-style:italic;line-height:1.4;padding-top:8px}
.icards{position:relative}
.ic{position:absolute;top:0;display:flex;flex-direction:column;background:var(--card-bg);border:1px solid var(--card-line);border-radius:var(--radius);overflow:hidden}
.ic.ic-horiz{flex-direction:row;align-items:stretch}
.ic-horiz .ic-body{display:flex;flex-direction:column;justify-content:center;padding:16px 20px}
.ic-img{position:relative;flex:none;display:flex;justify-content:center}
.ic-badge{position:absolute;top:12px;right:12px;background:var(--paper);color:var(--ink);font-weight:700;font-size:var(--t-foot);padding:3px 10px;border-radius:4px;border:1px solid var(--card-line)}
.ic-body{padding:14px 18px 12px;overflow:hidden}
.ic-head{display:flex;align-items:center;gap:10px}
.ic-kicker{font-size:var(--t-foot);font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--accent-text,var(--accent));margin-bottom:4px}
.ic-title{font-size:calc(var(--t-h3) * var(--fit,1));font-weight:700;line-height:1.25;min-width:0}
.ic-text{font-size:calc(var(--t-small) * var(--fit,1));color:var(--muted);line-height:1.45;margin-top:6px}
.offer-was{font-family:var(--f-num);font-size:var(--t-small);color:var(--muted);text-decoration:line-through;margin-bottom:4px}
/* big number */
.bn{display:flex;flex-direction:column;justify-content:flex-end}
.blk .bn{justify-content:center;padding-bottom:18px}
.bn-label{font-size:var(--t-small);font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--accent-text,var(--accent));margin-bottom:12px}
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
.v-accent{color:var(--accent-text,var(--accent))}.v-good{color:var(--good)}.v-bad{color:var(--bad)}.v-warn{color:var(--warn)}.v-neutral{color:var(--muted)}
/* icons (icons.py): a soft tile, circle badge, or bare inline glyph */
.ico-tile{flex:none;display:inline-flex;align-items:center;justify-content:center;border-radius:calc(var(--radius) * .8);background:var(--accent-soft)}
.ico-badge{border-radius:50%}
.ico-accent2,.ico-neutral,.ico-ink{background:var(--accent2-soft)}.ico-good{background:var(--good-soft)}.ico-bad{background:var(--bad-soft)}.ico-warn{background:var(--warn-soft)}
.ico-bare{flex:none;display:inline-flex;align-items:center;justify-content:center}
.ico-tile svg,.ico-bare svg{display:block}
.bl-item:has(.bl-ico){align-items:flex-start}
.bl-card:has(.bl-ico){align-items:center}
.kpi-top .pill{margin-left:auto}
.kpi-top:has(.kpi-ico){justify-content:flex-start}
.ev-has-ico{align-items:center}
/* cards: icon or number, title, figure, body, points, tags */
.cds{position:relative}
.cd{position:absolute;display:flex;flex-direction:column;border-radius:var(--radius);overflow:hidden;background:var(--paper);border:1px solid var(--card-line)}
.cd-s-soft{background:var(--card);border-color:var(--card)}
.cd-s-top{border-top:4px solid var(--accent)}
.cd-s-float{background:var(--paper);border-color:transparent;border-radius:max(var(--radius),14px);box-shadow:6px 8px 18px rgba(0,0,0,.16);overflow:visible}
.cd-hl{border:2px solid var(--accent);background:var(--accent-soft)}
.cd-dash{border-style:dashed}
.cd-chart{flex:none;position:relative}
.cd-join{position:absolute;display:flex;align-items:center;justify-content:center}
.cd-tag-head{margin-left:auto;flex:none}
.bl-tag{margin-left:8px;vertical-align:2px}
.rl{position:absolute;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;padding:12px 10px;border-radius:var(--radius);text-align:center;overflow:hidden}
.rl-accent{background:var(--accent);color:var(--accent-ink)}.rl-ink{background:var(--ink);color:var(--paper)}
.rl-accent2{background:var(--accent2);color:var(--accent-ink)}.rl-soft{background:var(--accent-soft);color:var(--accent)}
.rl-t{font-size:var(--t-h3);font-weight:700;line-height:1.25}
.kr{position:absolute;top:0;display:flex;flex-direction:column;align-items:center;gap:12px;text-align:center}
.kr-side{flex-direction:row;align-items:center;text-align:left;gap:20px}
.kr-ring{flex:none;border-radius:50%;border:4px solid var(--accent);display:flex;align-items:center;justify-content:center;background:var(--paper)}
.kr-accent2,.kr-neutral,.kr-ink{border-color:var(--accent2)}.kr-good{border-color:var(--good)}.kr-bad{border-color:var(--bad)}.kr-warn{border-color:var(--warn)}
.kr-val{font-family:var(--f-num);font-weight:700;line-height:1;white-space:nowrap;letter-spacing:-.02em}
.kr-unit{font-size:.45em;margin-left:2px;color:var(--muted)}
.kr-words{min-width:0;flex:1;overflow:hidden}
.kr-label{font-size:calc(var(--t-body) * var(--fit,1));font-weight:700;color:var(--ink);line-height:1.3}
.kr-foot{font-size:calc(var(--t-small) * var(--fit,1));color:var(--muted);line-height:1.4;margin-top:4px}
.panel-tint{border-radius:var(--radius)}
.dg-ico,.dg-step-ico{display:inline-flex;flex:none}
.dg-step-ico{margin-bottom:8px}
.hs-headrow{display:flex;align-items:center;gap:8px}
.ly-row .dg-ico{margin-right:10px}
.rl-s{font-size:var(--t-foot);line-height:1.35}
.cd-band{flex:none;display:flex;align-items:center;gap:12px;padding:14px 22px;background:var(--accent)}
.cd-band .cd-title{color:var(--accent-ink)}
.cd-in{flex:1;min-height:0;display:flex;flex-direction:column;gap:calc(12px * var(--fit,1));padding:calc(20px * var(--fit,1)) 22px calc(18px * var(--fit,1));overflow:hidden}
.slide.pitch-tpl .cd-wide .cd-in{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);gap:12px 48px;align-items:start}
.slide.pitch-tpl .cd-wide .cd-wide-side{display:flex;flex-direction:column;gap:calc(12px * var(--fit,1));min-width:0}
.cd-head{display:flex;align-items:center;gap:14px}
.cd-head-stack{flex-direction:column;align-items:flex-start;gap:14px}
.cd-toprow{display:flex;align-items:center;justify-content:space-between;width:100%;gap:12px}
.cd-num-right{margin-left:auto;opacity:.55}
.cd-ibanner{flex:none;display:flex;align-items:center;justify-content:center;position:relative;background:var(--accent-soft);border-bottom:1px solid var(--card-line)}
.cd-ban-num{position:absolute;right:18px;top:16px;opacity:.45}
.cd-surf-dark .cd-ibanner,.cd-surf-accent .cd-ibanner{background:rgba(255,255,255,.07);border-bottom-color:rgba(255,255,255,.14)}
.cd-surf-dark .cd-title,.cd-surf-dark .cd-val,.cd-surf-accent .cd-title,.cd-surf-accent .cd-val{color:#FFFFFF}
.cd-surf-dark .cd-num,.cd-surf-accent .cd-num{color:rgba(255,255,255,.86)}
.cd-surf-dark .cd-unit,.cd-surf-dark .cd-text,.cd-surf-dark .cd-pt-t,.cd-surf-dark .cd-lab{color:#CBD5E1}
.cd-surf-accent .cd-unit,.cd-surf-accent .cd-text,.cd-surf-accent .cd-pt-t,.cd-surf-accent .cd-lab{color:#E6FFFA}
.cd-surf-dark .cd-tag,.cd-surf-accent .cd-tag{background:rgba(255,255,255,.16);color:#FFFFFF}
.cd-num{flex:none;font-family:var(--f-num);font-weight:700;font-size:calc(var(--t-h3) * 1.35 * var(--fit,1));color:var(--accent-text,var(--accent));line-height:1}
.cd-band .cd-num{color:var(--accent-ink)}
.cd-title{font-size:calc(var(--t-h3) * var(--fit,1));font-weight:700;line-height:1.28;color:var(--ink);min-width:0}
.cd-fig{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}
.cd-val{font-family:var(--f-num);font-weight:700;font-size:calc(var(--t-kpi) * .9 * var(--fit,1));line-height:1.1;letter-spacing:-.01em;white-space:nowrap}
.cd-unit{font-size:.5em;margin-left:3px}
.cd:not(.cd-surf-dark):not(.cd-surf-accent) .cd-unit{color:var(--muted)}
.cd-lab{font-size:calc(var(--t-small) * var(--fit,1));color:var(--muted);line-height:1.35}
.cd-text{font-size:calc(var(--t-body) * var(--fit,1));line-height:1.5;color:var(--ink)}
.cd-pts{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:calc(7px * var(--fit,1))}
.cd-pt{display:flex;gap:10px;align-items:flex-start;font-size:calc(var(--t-small) * var(--fit,1));line-height:1.45}
.cd-pt-dot{flex:none;width:6px;height:6px;margin-top:.6em;background:var(--accent)}
.cd-pt-t{color:var(--muted);min-width:0}
.cd-end{margin-top:auto;display:flex;flex-direction:column;gap:10px}
.cd-end:empty{display:none}
.cd-tags{display:flex;flex-wrap:wrap;gap:8px}
.cd-tag{font-size:calc(var(--t-foot) * var(--fit,1));padding:3px 12px;border-radius:999px;background:var(--accent-soft);color:var(--accent-on-soft,var(--accent));font-weight:600;line-height:1.4;white-space:nowrap}
.cd-foot{font-size:calc(var(--t-foot) * var(--fit,1));color:var(--muted);border-top:1px solid var(--line);padding-top:8px;line-height:1.4}
/* timeline */
.tl{position:relative}
.tl-line{position:absolute;left:0;height:2px;background:var(--line)}
.tl-item{position:absolute;top:0}
.tl-when{font-family:var(--f-num);font-weight:700;font-size:var(--t-small);color:var(--muted);height:26px}
.tl-when.cur{color:var(--accent-text,var(--accent))}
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
.dg-step-fig{margin-top:auto;padding-top:16px;border-top:1px solid var(--line)}
.dg-step-fv{font-weight:800;line-height:1.05;color:var(--ink);font-variant-numeric:tabular-nums}
.dg-step-fv:last-child{padding-bottom:.2em}
.dg-step-n{font-weight:800;line-height:1;margin-bottom:14px;font-variant-numeric:tabular-nums}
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
.cv-title{font-family:var(--f-display);font-size:var(--t-cover,calc(var(--t-title) * 2.15));line-height:1.06;font-weight:700;letter-spacing:-.02em}
.cv-title em.hl{color:var(--hero-accent)}
.cv-text.dark .cv-title em.hl{color:var(--accent)}
.cv-sub{font-size:calc(var(--t-subtitle) * 1.3);line-height:1.45;margin-top:26px;opacity:.88;max-width:1000px}
.cv-meta{display:flex;gap:80px}
.cv-meta-v{font-size:var(--t-body);font-weight:700}
.cv-meta-l{font-size:var(--t-foot);margin-top:4px}
.cv-credit{font-size:14px;color:rgba(255,255,255,.7)}
.cv-wash-fade{position:absolute;inset:0;background:linear-gradient(90deg,rgba(255,255,255,.95) 0%,rgba(255,255,255,.86) 36%,rgba(255,255,255,.35) 58%,rgba(255,255,255,0) 72%)}
.cv-wash .cv-brand{color:var(--ink)}.cv-wash .cv-conf{color:var(--muted)}.cv-wash .cv-credit{color:var(--muted)}
.cv-accentbar{position:absolute;width:88px;height:6px;background:var(--accent)}
.cv-bracket{position:absolute;width:44px;height:44px;border-left:4px solid var(--accent);border-top:4px solid var(--accent)}
/* section */
.sc{position:absolute;inset:0;overflow:hidden}
.sc-wmnum{position:absolute;right:60px;bottom:0;height:620px;font-family:var(--f-num);font-weight:700;font-size:620px;line-height:1;white-space:nowrap;color:var(--hero-ink)}
.sc-tag{font-size:var(--t-small);font-weight:700;letter-spacing:.18em;text-transform:uppercase;color:var(--hero-accent);margin-bottom:22px}
.sc-wm .sc-title{color:var(--hero-ink)}
.sc-title{font-family:var(--f-display);font-size:calc(var(--t-title) * 2.1);font-weight:700;line-height:1.08;letter-spacing:-.015em}
.sc-sub{font-size:calc(var(--t-subtitle) * 1.25);margin-top:24px;line-height:1.5;opacity:.85}
.sc-wm .sc-sub{color:var(--hero-ink)}
.sc-num{font-family:var(--f-num);font-weight:700;font-size:150px;line-height:1;color:var(--accent);margin-bottom:18px}
/* statement */
/* page shape choices (style.msg_style, callout_style, card top, interlude) */
.slide .msg.msg-rail{background:var(--paper);border-left:8px solid var(--accent);border-radius:0}
.slide .msg.msg-line{background:var(--paper);border-left:0;border-radius:0;padding-left:0;border-bottom:2px solid var(--accent)}
.slide .msg.msg-plain{background:var(--paper);border-left:0;border-radius:0;padding-left:0}
.slide .msg.msg-plain .msg-label,.slide .msg.msg-line .msg-label{width:auto;flex:none;letter-spacing:.14em}
.slide .co-note{background:none;color:var(--ink);border-left:6px solid var(--accent);border-radius:0;padding-left:22px}
.slide .co-note .co-label{background:none;color:var(--accent-text,var(--accent));padding:0}
.slide .co-outline{background:none;color:var(--ink);border:2px solid var(--accent);padding:12px 22px}
.slide .co-outline .co-label{background:var(--accent);color:var(--accent-ink)}
.panel-top{background:var(--paper);border:1px solid var(--card-line);border-top:5px solid var(--accent);border-radius:0 0 var(--radius) var(--radius)}
.panel-top .bl-card{background:var(--card)}
.stmt-dark{position:absolute;inset:0;color:var(--hero-ink);background:var(--hero-bg);--ink:var(--hero-ink);--accent:var(--hero-accent);--accent-text:var(--hero-accent);}
.st-kicker{font-size:var(--t-small);font-weight:700;letter-spacing:.2em;text-transform:uppercase;color:var(--muted);display:flex;align-items:center;gap:12px}
.st-kicker:before{content:"";width:10px;height:10px;border-radius:50%;background:var(--ink)}
.st-text{font-family:var(--f-display);font-size:calc(var(--t-title) * var(--fit,1));line-height:1.32;margin:calc(28px - .16em) 0 -.16em;padding:.16em 0;max-height:calc(300px + .32em);overflow:hidden}
.st-note{font-size:var(--t-small);color:var(--muted);margin-top:28px;max-width:640px;line-height:1.5}
.st-center{display:flex;flex-direction:column}
.st-center>.st-big{margin-top:auto}
.st-center>:last-child{margin-bottom:auto}
.st-center .st-text{font-weight:700}
.st-fact{position:absolute;display:flex;flex-direction:column;justify-content:center;gap:6px;padding:16px 28px;background:var(--card-bg);border-left:6px solid var(--accent);overflow:hidden}
.st-fact-val{font-family:var(--f-num);font-weight:700;line-height:1.1;color:var(--ink);letter-spacing:-.02em;white-space:nowrap}
.st-fact-unit{font-size:.42em;font-weight:600;color:var(--muted);margin-left:8px;letter-spacing:0}
.st-fact-label{font-size:calc(var(--t-body) * var(--fit,1));font-weight:700;color:var(--ink);line-height:1.35}
.st-fact-text{font-size:calc(var(--t-small) * var(--fit,1));color:var(--muted);line-height:1.45}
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
/* Chinese display headings: Chrome may break between any two characters, so a big title split words
   (分析报 / 告). The loader marks word boundaries (browser.WORDS_JS); breaks fall only there, lines balanced. */
:lang(zh) :is(.cv-title,.sc-title,.ag-h,.cl-title,.st-text){word-break:keep-all;overflow-wrap:anywhere;text-wrap:balance}
.cl-list{list-style:none;margin-top:44px;display:flex;flex-direction:column;gap:14px}
.cl-list li{font-size:var(--t-h3);color:var(--hero-ink);padding-left:28px;position:relative}
.cl-list li:before{content:"";position:absolute;left:0;top:.55em;width:12px;height:3px;background:var(--hero-accent)}
.cl-left{display:flex;flex-direction:column;justify-content:center;overflow:hidden}
.cl-kicker{font-size:var(--t-small);font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--hero-accent);margin-bottom:22px}
.cl-title-s{font-size:calc(var(--t-title) * 1.45 * var(--fit,1));line-height:1.18}
.cl-actions .cl-sub{font-size:calc(var(--t-subtitle) * var(--fit,1));line-height:1.5}
.cl-act{position:absolute;display:flex;align-items:center;gap:28px;padding:0 30px 0 24px;background:var(--paper);border:1px solid var(--card-line);border-left:6px solid var(--accent);overflow:hidden}
.cl-num{flex:none;width:58px;font-family:var(--f-num);font-weight:700;font-size:40px;color:var(--accent-text,var(--accent))}
.cl-body{flex:1;min-width:0;height:100%;display:flex;flex-direction:column;justify-content:center;overflow:hidden}
.cl-act-t{font-size:calc(var(--t-h3) * 1.1 * var(--fit,1));font-weight:700;color:var(--ink);line-height:1.3}
.cl-act-x{font-size:calc(var(--t-small) * var(--fit,1));color:var(--muted);line-height:1.45;margin-top:6px}
.cl-meta{flex:none;display:flex;flex-direction:column;align-items:flex-end;gap:6px;min-width:150px;text-align:right}
.cl-owner{font-size:var(--t-small);font-weight:700;color:var(--ink)}
.cl-date{font-family:var(--f-num);font-size:var(--t-small);font-weight:700;color:var(--accent-text,var(--accent))}
.cl-kpis{display:grid;gap:calc(16px * var(--fit,1)) 22px;margin-top:calc(36px * var(--fit,1))}
.cl-kpi{border-top:3px solid var(--hero-accent);padding:calc(12px * var(--fit,1)) 2px 0;min-width:0}
.cl-kpi-v{font-family:var(--f-num);font-weight:700;font-size:calc(var(--t-kpi) * var(--fit,1));line-height:1.15;color:var(--hero-ink);letter-spacing:-.01em;white-space:nowrap}
.cl-kpi-v.on{color:var(--hero-accent)}
.cl-kpi-u{font-size:.42em;font-weight:600;margin-left:6px;letter-spacing:0}
.cl-kpi-l{font-size:calc(var(--t-small) * var(--fit,1));color:var(--hero-ink);line-height:1.4;margin-top:6px}
.cl-list.cl-points{margin-top:calc(30px * var(--fit,1));gap:calc(10px * var(--fit,1))}
.cl-points li{font-size:calc(var(--t-body) * var(--fit,1));line-height:1.45}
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
/* hw-report: measured from the work-report page library (mono red kicker, 600 title, white hairline cards) */
.pk-hw-report .hd-kick{font-family:var(--f-num);font-size:18px;font-weight:400;letter-spacing:.12em;text-transform:none;color:var(--accent);margin-bottom:10px}
.pk-hw-report .hd-title{font-weight:600;letter-spacing:-.02em;line-height:1.2;text-wrap:balance}
.pk-hw-report .cv-title{font-size:calc(var(--t-title) * 1.5);font-weight:600;line-height:1.18;text-wrap:balance}
.pk-hw-report .tabs{top:-40px;right:0;gap:6px}
.pk-hw-report .tab{width:auto;height:26px;padding:0 14px;border-radius:999px;background:transparent;border:1px solid var(--line);color:var(--neutral);font-size:14px}
.pk-hw-report .tab.on{background:var(--accent);border-color:var(--accent);color:var(--accent-ink)}
.pk-hw-report .p-title{font-weight:600}
.pk-hw-report .p-num,.pk-hw-report .p-note,.pk-hw-report .msg-label{font-family:var(--f-num);letter-spacing:.08em}
.pk-hw-report .p-note{color:var(--neutral)}
.pk-hw-report .kpi-card{background:var(--paper);border:1px solid var(--card-line);border-radius:var(--radius)}
.pk-hw-report .kpi-val{font-family:var(--f-num);color:var(--accent2);letter-spacing:-.01em}
.pk-hw-report .kpi:first-child .kpi-val{color:var(--accent)}
.pk-hw-report .msg{border-left-width:5px;border-radius:10px}
.pk-hw-report .bl-num{font-family:var(--f-num);width:32px;height:32px}
.pk-hw-report .tbl th{background:#F2F2F4;color:var(--ink);border-bottom:1px solid var(--card-line);text-transform:none;letter-spacing:.02em;vertical-align:middle;padding-bottom:0}
.pk-hw-report .callout{border-radius:10px}
.pk-hw-report .co-soft{border-left:5px solid var(--accent)}
.pk-hw-report .ft-page{font-family:var(--f-num);color:var(--neutral);font-weight:400}
.pk-hw-report .ft-src{color:var(--neutral)}
.cv-hero-title{font-size:calc(var(--t-title) * 1.72 * var(--fit,1));line-height:1.08}
.cv-hero-sub{font-size:calc(var(--t-subtitle) * 1.15 * var(--fit,1));margin-top:18px}
.hero-facts{display:grid;gap:14px;margin-top:26px}
.hf-card{display:flex;align-items:flex-start;gap:12px;padding:14px 16px;border-radius:max(var(--radius),6px);background:var(--card-bg);border:1px solid var(--card-line)}
.cv-hero-fb .hf-card{background:rgba(12,18,30,.76);border-color:rgba(255,255,255,.22)}
.hf-body{min-width:0;flex:1}
.hf-val{font-family:var(--f-num);font-weight:700;font-size:calc(var(--t-h3) * var(--fit,1));color:var(--hero-accent)}
.cv-text.dark .hf-val{color:var(--accent-text,var(--accent))}
.hf-label{font-size:calc(var(--t-body) * var(--fit,1));font-weight:700;line-height:1.3}
.hf-text{font-size:calc(var(--t-small) * var(--fit,1));color:var(--muted);line-height:1.4;margin-top:4px}
.cv-hero-fb .hf-text{color:rgba(248,250,252,.78)}
.st-fact-top{display:flex;align-items:center;gap:12px}
.cl-ico{flex:none}
.cl-offer{margin-top:22px;padding:14px 18px;border-left:4px solid var(--hero-accent);background:rgba(255,255,255,.06);border-radius:var(--radius)}
.cl-offer-val{font-family:var(--f-num);font-size:calc(var(--t-kpi) * 1.05 * var(--fit,1));font-weight:800;color:var(--hero-accent);line-height:1.1}
.pk-bento-grid .cd,.pk-bento-grid .panel-outline,.pk-bento-grid .kpi-card,.pk-bento-grid .ic{border:1px solid var(--card-line);box-shadow:0 4px 16px rgba(17,19,24,.06)}
.pk-bento-grid .qt{background:var(--card);border:1px solid var(--card-line);border-radius:var(--radius);padding:22px 28px;box-shadow:0 4px 16px rgba(17,19,24,.06)}
.pk-swiss-grid .hd-title{letter-spacing:-.025em}
.pk-swiss-grid .cd,.pk-swiss-grid .panel-outline,.pk-swiss-grid .ic,.pk-swiss-grid .kpi-card{border-width:2px}
.pk-editorial-data .cd-s-top{background:transparent;border-left:none;border-right:none;border-bottom:1px solid var(--line);border-radius:0}
.pk-netie-dark .tbl th,.pk-dark-minimal-photo .tbl th,.pk-mixed-slate .tbl th{border-bottom-color:var(--line)}
.pk-cinematic-blue .hd-title{font-weight:700}
.pk-dark-ops .tbl th{border-bottom-color:var(--line)}
@page{size:1920px 1080px;margin:0}
@media print{html,body{background:none}.slide{margin:0;break-after:page}}
"""


def tone_soft(color: str, st) -> str:
    """The soft fill of a status pill. A tone close to grey (the slate 'bad' of the red packs) gets a
    deeper tint, so a bad pill never reads as the neutral grey one."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    k = 0.78 if st.dark else 0.86
    if not st.dark and max(r, g, b) - min(r, g, b) < 48:
        k = 0.72
    return mix(color, st.c["paper"], k)


def tone_ink(color: str, bg: str, st) -> str:
    """Pill text in the tone's own colour, darkened (lightened on dark packs) until it reads at 4.5:1."""
    to = "#FFFFFF" if st.dark else "#000000"
    ink = color
    for _ in range(12):
        if contrast(ink, bg) >= 4.5:
            break
        ink = mix(ink, to, 0.08)
    return ink


def _rgba(hx: str, a: float) -> str:
    r, g, b = hex_rgb(hx)
    return f"rgba({r},{g},{b},{a:.2f})"


def _glass(c) -> str:
    """Glass tables tint from a blue the way the reference fact tables do: accent2 when it has colour,
    else a fixed slate blue (the report packs' accent2 is grey)."""
    r, g, b = hex_rgb(c["accent2"])
    return c["accent2"] if max(r, g, b) - min(r, g, b) > 60 and luminance(c["accent2"]) < 0.45 else "#2F6AAE"


def _head_alpha(hx: str, paper: str) -> float:
    """As see-through as white header text allows: from 0.66 (measured) up until 4.6:1 on the paper."""
    a = 0.66
    while a < 1 and contrast("#FFFFFF", mix(hx, paper, 1 - a)) < 4.6:
        a += 0.02
    return round(min(a, 1.0), 2)


def soft_vars(st) -> str:
    c = st.c
    p = c["paper"]
    soft = {t: tone_soft(c[t], st) for t in ("good", "bad", "warn")}
    warn_ink = tone_ink(mix(c["warn"], "#000000", 0.25) if not st.dark else c["warn"], soft["warn"], st)
    bar = c["series"][0] if st.pack["name"] not in ("huawei-red",) else c["accent2"]
    glass = _glass(c)
    return (f"--good-soft:{soft['good']};--bad-soft:{soft['bad']};--warn-soft:{soft['warn']};"
            f"--good-ink:{tone_ink(c['good'], soft['good'], st)};--bad-ink:{tone_ink(c['bad'], soft['bad'], st)};"
            f"--warn-ink:{warn_ink};--bar:{bar};--accent2-soft:{mix(c['accent2'], p, 0.88)};"
            f"--glass-head:{_rgba(glass, _head_alpha(glass, p))};--glass-key:{_rgba(glass, 0.2)};--glass-cell:{_rgba(glass, 0.09)};")


def head_html(s, st, fr, deck_meta) -> str:
    x, y, w, h = fr["head"]
    out = []
    ts = st.title_style
    kick = s.get("kicker", "")
    tabs = s.get("_tabs")
    inner = []
    if ts == "band":
        inner.append(f'<div class="hd-band"><span data-x="text">{kicker_html(kick, s.get("_kicker_auto")) if kick else esc(deck_meta.get("org", ""))}</span><span data-x="text">{esc(deck_meta.get("date", ""))}</span></div>')
    if ts == "kicker" and kick:
        inner.append(f'<div data-x="text" class="hd-kick">{kicker_html(kick, s.get("_kicker_auto"))}</div>')
    if ts == "number":     # a numbered kicker: the page's number in the accent, then the kicker
        inner.append(f'<div data-x="text" class="hd-kick hd-num"><b data-ordinal>{int(s.get("_i", 0)) + 1:02d}</b>{" / " + kicker_html(kick, s.get("_kicker_auto")) if kick else ""}</div>')
    centre = fr.get("centre", False)
    pad = 30 if ts == "bar" and not centre else 0
    inner.append(f'<div data-x="text" class="hd-title" style="padding-left:{pad}px;max-width:{fr["title_w"]:.0f}px">{rich(s.get("title", ""))}</div>')
    if s.get("subtitle"):
        inner.append(f'<div data-x="text" class="hd-sub" style="padding-left:{pad}px;max-width:{fr["title_w"]:.0f}px">{rich(s["subtitle"])}</div>')
    if ts == "bar" and not centre:   # a left bar does not sit with a centred title
        out.append(f'<div data-x="box" class="hd-bar" style="height:{st.t["title"] * 1.1:.0f}px"></div>')
    if ts == "rail" and not centre:       # a heavy accent rail from the page edge, as tall as the title block
        out.append(f'<div data-x="box" class="hd-rail" style="left:{-x:.0f}px;top:{-y:.0f}px;width:{max(x * 0.7, 30):.0f}px;height:{y + h:.0f}px"></div>')
    if ts == "rule":
        out.append(f'<div class="hd-rule" data-x="box" style="top:{h - 8:.0f}px"><i data-x="box"></i></div>')
    logo_right = 0
    if L.logo_place(st) == "top-right" and not (tabs and st.chrome.get("tabs")):
        out.append(f'<div class="hd-logo">{L.logo_img(st, L.LOGO_HEAD)}</div>')
        logo_right = L.logo_box_w(st, L.LOGO_HEAD) + 24
    if tabs and st.chrome.get("tabs"):
        cur = s.get("_tab")
        out.append('<div class="tabs">' + "".join(f'<span data-x="box" class="tab{" on" if i == cur else ""}">{esc(t)}</span>' for i, t in enumerate(tabs)) + "</div>")
    elif kick and ts in ("plain", "rule", "bar", "rail"):
        out.append(f'<div data-x="text" class="hd-label" style="right:{logo_right:.0f}px">{kicker_html(kick, s.get("_kicker_auto"))}</div>')
    cls = "hd hd-c" if centre else "hd"
    return f'<div class="{cls}" style="left:{x:.0f}px;top:{y:.0f}px;width:{w:.0f}px;height:{h:.0f}px">{"".join(inner)}{"".join(out)}</div>'


def msg_html(s, st, fr, deck_meta) -> str:
    if not fr.get("msg"):
        return ""
    x, y, w, h = fr["msg"]
    label = s.get("message_label")
    if label is None:
        label = "核心观点" if deck_meta.get("lang") == "zh" else "Key message"
    lab = f'<span data-x="text" class="msg-label">{esc(label)}</span>' if label else ""
    return (f'<div data-x="box" class="msg msg-{st.msg_style}" data-fit style="left:{x:.0f}px;top:{y:.0f}px;width:{w:.0f}px;height:{h:.0f}px">'
            f'{lab}<div data-x="text" class="msg-text">{rich(s["message"])}</div></div>')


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
    logo = deck_meta.get("_logo_html", "")   # the caller's own logo (meta.logo); the repo ships none (law 2)
    if L.logo_place(st) == "footer" or (L.logo_place(st) == "top-right" and s.get("_tabs") and st.chrome.get("tabs")):
        page = f'<span class="ft-brand">{L.logo_img(st, L.LOGO_FOOT)}</span>' + page
    rule = ""
    if st.chrome.get("footer_rule"):
        rule = f'<div data-x="box" class="ft-rule" style="left:{x:.0f}px;top:{y - 10:.0f}px;width:{w:.0f}px"></div>'
    return rule + f'<div class="ft" style="left:{x:.0f}px;top:{y:.0f}px;width:{w:.0f}px;height:{h:.0f}px">{src_html}{label}{logo}{page}</div>'


_TAG = re.compile(r"<(style|script)\b.*?</\1>|<[^>]+>", re.S)
_WORDY = re.compile(r"[A-Za-z]{3,}|[\u4e00-\u9fff]{2,}")


def _spec_strings(obj, out: list) -> list:
    if isinstance(obj, str):
        out.append(re.sub(r"\s+", " ", obj.replace("==", "")).strip())
    elif isinstance(obj, dict):
        for v in obj.values():
            _spec_strings(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _spec_strings(v, out)
    return out


def invented_text(inner: str, slide: dict, meta: dict) -> list[str]:
    """Words a layout put on the slide that the spec never gave it (built-in sample copy, English
    filler on a Chinese deck). A layout may arrange, shorten and number the user's words, never add its own."""
    import html as _h
    known = _spec_strings(slide, _spec_strings(meta, []))
    blob = "\n".join(known)
    bad = []
    for run in _TAG.sub("\n", inner).split("\n"):
        t = re.sub(r"\s+", " ", _h.unescape(run)).strip().rstrip("\u2026.").strip()
        if not t or not _WORDY.search(t) or t in blob:
            continue
        if t not in bad:
            bad.append(t)
    return bad


JOIN_GLYPH = {"right": "&#8594;", "left": "&#8592;", "down": "&#8595;", "up": "&#8593;"}


def join_html(cx, cy, d, st) -> str:
    """The round arrow between two linked panels: an accent disc with a paper ring, so it reads over
    either panel edge, and the arrow as text (a native oval with its text in PPTX, no picture)."""
    r = L.JOIN / 2
    return (f'<div class="abs pjoin" data-x="box" style="left:{cx - r:.0f}px;top:{cy - r:.0f}px;width:{L.JOIN}px;height:{L.JOIN}px;'
            f'border-radius:50%;background:{st.c["accent"]};border:4px solid {st.c["paper"]};box-sizing:border-box;'
            f'color:{on_color(st.c["accent"])};font-size:30px;font-weight:700;line-height:{L.JOIN - 8}px;text-align:center">'
            f'{JOIN_GLYPH[d]}</div>')


def build(spec: dict, base_dir=None) -> tuple[str, dict]:
    spec = PR.adapt_spec(spec)
    if PITCH.of_spec(spec):
        spec = PITCH.prepare(spec)
    st = resolve(spec.get("style"), live_talk=bool(spec.get("live_talk")))
    st.pitch_tpl = PITCH.of_spec(spec)
    if st.pitch_tpl:
        PITCH.scale_type(st)
    if str((spec.get("meta") or {}).get("lang") or "").lower().startswith("zh"):
        sans_cjk(st)        # Chinese titles and body in a sans face, unless the pack is a serif look
    want_auto_icons = spec.get("auto_icons") is True or (spec.get("auto_icons") is not False and st.auto_icons)
    picked_icons: list[dict] = []
    if want_auto_icons:
        spec, picked_icons = iconpick.apply(spec)
    logo_src = (st.brand or {}).get("logo")
    if logo_src:
        from .brand import load_logo
        st.logo = load_logo(logo_src, base_dir)
    meta = dict(spec.get("meta", {}))
    slides = spec.get("slides", [])
    sections = meta.get("sections")
    accepted: dict = {}   # picture files image_ref accepted; the PPTX builder places only these
    images_used: list[dict] = []
    private_used: list[dict] = []
    if isinstance(meta.get("logo"), dict) and meta["logo"].get("src"):
        lg = meta["logo"]
        lh = int(lg.get("height", 30))
        src, kind = B.image_src(lg, 200, lh, st, {"slide": "logo", "base_dir": base_dir, "image_files": accepted, "images_used": images_used})
        path = lg["src"] if not str(lg["src"]).startswith("data:") else ""
        if path and base_dir and not Path(path).is_absolute():
            path = str(Path(base_dir) / path)
        meta["_logo_html"] = (f'<img class="ft-logo" data-x="image" data-kind="{kind}" data-path="{esc(path)}" data-gray="0" src="{esc(src)}" '
                              f'style="height:{lh}px;width:auto;object-fit:contain" alt="{esc(lg.get("alt", "logo"))}">')
    parts, info = [], []
    in_tab: dict[int, int] = {}
    _pw, page_h = page_size(spec)
    auto_n = 0          # slides that ask the engine for their section number ("auto_kicker": true)
    for i, s in enumerate(slides):
        s = {k: v for k, v in s.items() if k != "_kicker_auto"}      # only the engine says a number is its own
        s["_i"] = i
        if sections and st.chrome.get("tabs") and s.get("tab") is not None:
            s["_tabs"], s["_tab"] = sections, s["tab"]
        tab = s.get("tab")
        if st.chrome.get("auto_kicker") and sections and isinstance(tab, int) and 0 <= tab < len(sections):
            in_tab[tab] = in_tab.get(tab, 0) + 1
            if not s.get("kicker") and s.get("layout") not in ("cover", "hero_image", "sky-banner-cover", "closing", "glass-card-agenda", "agenda"):
                s["kicker"] = f"{tab + 1}.{in_tab[tab]} · {sections[tab]}"   # "2.1 · section", as the reference pages do
                s["_kicker_auto"] = True
        if s.get("auto_kicker") is True and not s.get("kicker"):
            # The engine writes the number, so a spec cannot put a figure here; page_text calls it a marker.
            auto_n += 1
            s["kicker"], s["_kicker_auto"] = f"{auto_n:02d}", True
        ctx = {"slide": i, "meta": meta, "base_dir": base_dir, "image_files": accepted, "images_used": images_used, "private_assets": private_used,
               "page_h": page_h}
        layout = s.get("layout", "auto")
        st_s = slide_style(st, i, layout)
        louder = ""
        if isinstance(s.get("text_scale"), (int, float)) and 1 < s["text_scale"] <= 1.6:      # studio/taste.py: a page with little on it speaks louder
            k = float(s["text_scale"])
            st_s = replace(st_s, t={n: round(v * (1 + (k - 1) * .4 if n in ("title", "cover", "big") else k)) for n, v in st_s.t.items()})
            louder = "".join(f"--t-{n}:{v}px;" for n, v in st_s.t.items())
        record = {"i": i, "title": s.get("title", ""), "source": s.get("source"), "blocks": []}
        if layout in ARCH.RENDERERS:
            inner = ARCH.render_slide(layout, s, st_s, ctx, i)
            record["invented"] = invented_text(inner, s, meta)
            if layout not in ("sky-banner-cover",) and L.logo_place(st_s) != "none":
                m = st_s.margin
                lw = L.logo_box_w(st_s, L.LOGO_HEAD)
                inner += f'<div class="fl-logo" style="left:{SLIDE_W - m - lw:.0f}px;top:{m * 0.6:.0f}px">{L.logo_img(st_s, L.LOGO_HEAD)}</div>'
            record["layout"] = layout
        elif layout in L.FULL:
            inner = L.FULL_FN[layout](s, st_s, ctx)
            if layout == "statement" and s.get("source"):  # figures on a statement still cite their source
                inner += foot_html(s, st_s, L.frame(s, st_s), i, len(slides), meta)
            if layout not in ("cover", "hero_image") and L.logo_place(st_s) != "none":
                m = st_s.margin
                lw = L.logo_box_w(st_s, L.LOGO_HEAD)
                inner += f'<div class="fl-logo" style="left:{SLIDE_W - m - lw:.0f}px;top:{m * 0.6:.0f}px">{L.logo_img(st_s, L.LOGO_HEAD)}</div>'
            record["layout"] = layout
        elif layout == "photo_kpi_overlay":
            inner, rec_blocks = L.render_photo_kpi_overlay(s, st_s, ctx, i, len(slides), meta)
            record["layout"] = layout
            record["blocks"] = rec_blocks
        else:
            s["blocks"] = [{**{k: v for k, v in b.items() if k != "_num_auto"}, "_j": j} for j, b in enumerate(s.get("blocks", []))]
            layout, fr, placed = L.place(s, st_s)
            placed, jn, skipped = L.joins(placed, s, st_s)
            record["layout"] = layout
            record["pre_issues"] = [{"rule": "links", "severity": "warn",
                                     "msg": f"from {ln.get('from')} to {ln.get('to')} not drawn: {why}; link two blocks that sit next to each other"}
                                    for ln, why in skipped]
            # where the title and key message sit, for the studio editor's selection boxes
            record["head"] = [round(v) for v in fr["head"]]
            record["msg"] = [round(v) for v in fr["msg"]] if fr.get("msg") else None
            record["title_px"] = st_s.t.get("title")
            body, stage, ground, behind = [], STAGE.of(s, st_s), "", ""
            if stage:                     # depth: a ground behind the page, every block on a sheet in front of it
                ground, behind = STAGE.ground(stage["kind"], bool(stage.get("flip", i % 2)), fr, st_s,
                                             lambda w, h: B.img_tag({**(stage.get("image") or {"art": st_s.rng.pick("stage-art", ["skyline", "mountains", "aisles", "facade"])})}, w, h, st_s, ctx))
                record["stage"] = stage["kind"]
            for (x, y, w, h, b) in placed:
                if stage and b["type"] not in ("callout", "spacer"):
                    body.append(STAGE.sheet(x, y, w, h, st_s))
                    if b["type"] != "image" and B.panel_style(b, st_s) in ("bare", "none"):
                        x, y, w, h = x + STAGE.BARE_IN, y + STAGE.BARE_IN * .7, w - 2 * STAGE.BARE_IN, h - 1.4 * STAGE.BARE_IN
                # findings name the spec path (blocks[2] cards), not a CSS class, so a model can repair it
                k = b.get("_j") if b.get("_j") is not None else next((j for j, o in enumerate(s["blocks"]) if o is b), None)
                bk = f' data-bk="blocks[{k}] {b["type"]}"' if k is not None else f' data-bk="{b["type"]}"'
                if b.get("morph"):
                    bk += f' data-morph="{esc(str(b["morph"]))}"'
                body.append(f'<div class="abs blk"{bk} data-type="{b["type"]}" style="left:{x:.0f}px;top:{y:.0f}px;width:{w:.0f}px;height:{h:.0f}px">'
                            f'{B.render(b, w, h, st_s, ctx)}</div>')
                record["blocks"].append({"type": b["type"], "j": b.get("_j"), "box": [round(x), round(y), round(w), round(h)],
                                         "has_source": bool(b.get("source"))})
            body += [join_html(cx, cy, d, st_s) for cx, cy, d in jn]
            top = head_html(s, st_s, fr, meta) + msg_html(s, st_s, fr, meta)
            if behind:                    # a deep head: white words, and the contrast check is told what they stand on
                for cls in ('class="hd', 'class="msg '):
                    top = top.replace(cls, f'data-bg="{behind}" {cls}', 1)
                top = f'<div class="stg-head">{top}</div>'
            inner = ground + top + "".join(body) + foot_html(s, st_s, fr, i, len(slides), meta)
        if s.get("links") and "pre_issues" not in record:
            record["pre_issues"] = [{"rule": "links", "severity": "warn",
                                     "msg": f"layout '{record['layout']}' draws no arrow between blocks; use a layout with panels, or drop links"}]
        record["family"] = L.FAMILY.get(record["layout"], record["layout"])
        info.append(record)
        s_vars = f' style="{color_css_vars(st_s)}{soft_vars(st_s)}{louder}"' if st_s is not st else ""
        look = st.pack.get("look")  # a pack built on another pack's look also gets that pack's CSS (hw-vivid on hw-report)
        cls = f'slide pk-{st.pack["name"]}{" pk-" + look if look and look != st.pack["name"] else ""}'
        if st.pitch_tpl:
            cls += f' pitch-tpl dens-{st.density}'
        parts.append(f'<section class="{cls}" id="s{i}" data-i="{i}" data-layout="{record["layout"]}"{s_vars}>{inner}</section>')
    declared = list(st.pack.get("declared_faces") or ())
    face_css = FONTS.css_faces(declared) if declared else ""
    doc = (f'<!doctype html><html lang="{esc(meta.get("lang", "en"))}"><head><meta charset="utf-8">'
           f'<title>{esc(meta.get("title", "Deck"))}</title>'
           f'<style>:root{{{css_vars(st)}{soft_vars(st)}}}{face_css}{BASE_CSS}{STAGE.CSS}'
           + (f".slide{{height:{page_h}px}}@page{{size:1920px {page_h}px;margin:0}}" if page_h != SLIDE_H else "")
           + '</style></head>'
           f'<body>{"".join(parts)}</body></html>')
    style_out = {"pack": st.pack["name"], "seed": st.seed, "density": st.density,
                 "title_style": st.title_style, "card": st.card,
                 "icon_set": st.icon_set, "icon_style": st.icon_style}
    if st.preset:
        style_out["preset"] = st.preset
    return doc, {"style": style_out, "page_h": page_h,
                 "coverage_target": st.coverage_target, "slides": info, "_style": st, "_adapted_spec": spec,
                 "_image_files": set(accepted), "auto_icons": picked_icons, "auto_icons_enabled": want_auto_icons,
                 "images": images_used, "private_assets": private_used, "live_talk": st.live_talk,
                 "visual_qc": st.visual_qc, "visual_min": st.visual_min,
                 "visual_target": st.visual_target, "visual_fail": st.visual_fail,
                 "ink_free_max": st.ink_free_max, "ler_max": st.ler_max, "craft": st.craft,
                 "palette_hexes": [v for v in st.c.values() if isinstance(v, str) and v.startswith("#")],
                 "declared_faces": declared,
                 "visual_share": st.visual_share, "word_limit": st.word_limit}
