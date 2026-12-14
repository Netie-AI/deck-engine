"""DOM + CDP + PNG aesthetic QA evaluator implementing checks C1-C30 (docs/DESIGN-CRAFT.md sec 12)."""
from __future__ import annotations

import io
import math
import re
import statistics

from pptx import Presentation
from pptx.oxml.ns import qn

from . import aesthetic as AE
from . import private_assets
from .util import plain

CRAFT_DOM_JS = r"""
() => {
  const slides = [...document.querySelectorAll('.slide')];
  const parseRgba = (s) => {
    if (!s) return [0, 0, 0, 0];
    const m = s.match(/[\d.]+/g);
    if (!m || m.length < 3) return [0, 0, 0, 0];
    return [+m[0], +m[1], +m[2], m.length > 3 ? +m[3] : 1];
  };
  const effOpacity = (el, root) => {
    let a = 1, cur = el;
    while (cur && cur !== root) { a *= (+getComputedStyle(cur).opacity || 1); cur = cur.parentElement; }
    return a;
  };
  const solidBg = (el, root) => {
    let cur = el;
    while (cur && cur !== document.body) {
      const c = parseRgba(getComputedStyle(cur).backgroundColor);
      if (c[3] >= 0.85) return [c[0], c[1], c[2]];
      cur = cur.parentElement;
    }
    return [247, 242, 238];
  };
  const lineChars = (el) => {
    const t = el.textContent || '';
    if (!t.trim()) return {count: 0, per_line: [], last_words: 0, last_cjk: 0};
    const rg = document.createRange();
    const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const lines = [];
    for (let n = tw.nextNode(); n; n = tw.nextNode()) {
      for (let k = 0; k < n.data.length; k++) {
        rg.setStart(n, k); rg.setEnd(n, k + 1);
        const q = rg.getClientRects()[0];
        if (!q || q.height < 1) continue;
        const mid = q.top + q.height / 2;
        let ln = lines.find(L => Math.abs(L.mid - mid) <= Math.min(L.h, q.height) * 0.55);
        if (!ln) { ln = {mid, h: q.height, s: ''}; lines.push(ln); }
        ln.s += n.data[k];
      }
    }
    lines.sort((a, b) => a.mid - b.mid);
    const last = lines.length ? lines[lines.length - 1].s.trim() : '';
    const cjk = (last.match(/[\u3400-\u9fff]/g) || []).length;
    const words = last ? last.split(/\s+/).filter(Boolean).length : 0;
    return {count: lines.length, per_line: lines.map(L => L.s.trim().length), last_words: words, last_cjk: cjk,
            cjk_heavy: (t.match(/[\u3400-\u9fff]/g) || []).length > t.trim().length * 0.35};
  };
  const fontsReady = document.fonts ? document.fonts.status : 'loaded';
  return slides.map((slide) => {
    const sr = slide.getBoundingClientRect();
    const R = e => { const b = e.getBoundingClientRect(); return [+(b.left - sr.left).toFixed(1), +(b.top - sr.top).toFixed(1), +b.width.toFixed(1), +b.height.toFixed(1)]; };
    const vis = e => { const cs = getComputedStyle(e); return cs.display !== 'none' && cs.visibility !== 'hidden' && +cs.opacity > 0.01; };
    const text = [...slide.querySelectorAll('[data-x="text"]')].filter(vis).map(e => {
      const cs = getComputedStyle(e), rgba = parseRgba(cs.color), r = R(e);
      const clip = (cs.overflow === 'hidden' || cs.overflowX === 'hidden' || cs.overflowY === 'hidden' || cs.textOverflow === 'ellipsis')
        && (e.scrollWidth > e.clientWidth + 2 || e.scrollHeight > e.clientHeight + 2);
      const lc = lineChars(e);
      return {
        r, px: +parseFloat(cs.fontSize).toFixed(2), w: +cs.fontWeight || 400, fam: cs.fontFamily,
        rgb: rgba.slice(0, 3), alpha: +(rgba[3] * effOpacity(e, slide)).toFixed(3),
        lh: parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.25,
        clip, empty: !e.textContent.trim(), ghost: !!e.closest('[data-ghost]'),
        is_source: !!e.closest('.source, .ft, .cv-meta-l, .cv-credit, .img-burl, [data-role="source"], [data-role="footer"]'),
        is_title: e.matches('.hd-title, .cv-title, .sc-title, [data-role="title"]'),
        is_body: e.matches('.cd-text, .cd-pt-t, .bl-text, p, [data-role="body"]'),
        is_hero: e.matches('[data-role="hero-num"], .bn-val') || parseFloat(cs.fontSize) >= 88,
        is_kpi_num: e.matches('[data-kpi-num], .kpi-val, .kr-val, .bn-val, .cd-val'),
        tabular: cs.fontVariantNumeric.includes('tabular') || cs.fontFeatureSettings.includes('tnum'),
        over_media: !!e.closest('[data-over-media], [data-glass], .glass-light, .glass-dark, .glass-panel'),
        has_scrim: !!e.closest('[data-scrim], [data-glass="dark"], .glass-dark') || !!slide.querySelector('[data-scrim], .auto-scrim, .cv-scrim'),
        on_solid: (() => { let cur = e; while (cur && cur !== slide) {
          const c = parseRgba(getComputedStyle(cur).backgroundColor); if (c[3] >= 0.82) return true; cur = cur.parentElement; } return false; })(),
        txt: e.textContent.replace(/\s+/g, ' ').trim(),
        upper: cs.textTransform === 'uppercase',
        lines: lc.count, per_line: lc.per_line, last_words: lc.last_words, last_cjk: lc.last_cjk, cjk_heavy: lc.cjk_heavy,
      };
    });
    const spans = [...slide.querySelectorAll('.hl,mark,strong,em')].map(e => {
      const cs = getComputedStyle(e), rgba = parseRgba(cs.color);
      return {r: R(e), empty: !e.textContent.trim(), rgb: rgba.slice(0, 3), bg: solidBg(e, slide), px: parseFloat(cs.fontSize), bold: +cs.fontWeight >= 600};
    });
    const cards = [...slide.querySelectorAll('[data-card]')].filter(vis).map(c => {
      const cs = getComputedStyle(c), cr = R(c);
      const pt = parseFloat(cs.paddingTop) || 0, pb = parseFloat(cs.paddingBottom) || 0;
      const pl = parseFloat(cs.paddingLeft) || 0, pr = parseFloat(cs.paddingRight) || 0;
      const inner = [cr[0] + pl, cr[1] + pt, Math.max(1, cr[2] - pl - pr), Math.max(1, cr[3] - pt - pb)];
      const directRows = [...c.querySelectorAll(':scope > [data-card-part], :scope > [data-x]')].filter(k => vis(k) && !k.hasAttribute('data-overhang'));
      const kids = (directRows.length ? directRows : [...c.querySelectorAll('[data-x]')].filter(k => vis(k) && !k.hasAttribute('data-overhang'))).map(R);
      return {r: inner, outer: cr, kids};
    });
    const deco = [...slide.querySelectorAll('[data-layer="L1"]')].filter(vis).map(e => ({
      r: R(e), a: +(parseFloat(e.dataset.alpha || getComputedStyle(e).opacity) || 1), bleed: e.hasAttribute('data-bleed'),
    }));
    const overhangs = [...slide.querySelectorAll('[data-overhang]')].filter(vis).map(R);
    const outside = [...slide.querySelectorAll('[data-x], [data-layer]')].filter(e => {
      if (!vis(e) || e.closest('[data-bleed]')) return false;
      const r = R(e); return r[0] < -2 || r[1] < -2 || r[0] + r[2] > 1922 || r[1] + r[3] > 1082;
    }).map(R);
    const surfEls = [...slide.querySelectorAll('[data-surface], [data-card], .panel, .ic, .kpi')].filter(vis);
    const surfaces = surfEls.map(e => {
      const cs = getComputedStyle(e);
      return {r: R(e), rad: Math.round(parseFloat(cs.borderTopLeftRadius) || 0), sh: cs.boxShadow || 'none', elev: e.dataset.elev || ''};
    });
    const gaps = [];
    for (const parent of slide.querySelectorAll('[data-gap-group], [data-card]')) {
      const ch = [...parent.children].filter(k => vis(k) && !k.hasAttribute('data-overhang') && getComputedStyle(k).position !== 'absolute').map(R);
      for (let k = 1; k < ch.length; k++) {
        const dy = Math.round(ch[k][1] - (ch[k - 1][1] + ch[k - 1][3]));
        const dx = Math.round(ch[k][0] - (ch[k - 1][0] + ch[k - 1][2]));
        if (dy > 0 && Math.abs(ch[k][0] - ch[k - 1][0]) < 20) gaps.push(dy);
        else if (dx > 0 && Math.abs(ch[k][1] - ch[k - 1][1]) < 20) gaps.push(dx);
      }
    }
    const seq = [];
    let textBeforeL1 = false, seenText = false;
    const tw = document.createTreeWalker(slide, NodeFilter.SHOW_ELEMENT);
    for (let n = tw.nextNode(); n; n = tw.nextNode()) {
      if (!vis(n)) continue;
      if (n.dataset && n.dataset.layer && /^L[0-4]$/.test(n.dataset.layer)) {
        const lv = +n.dataset.layer.slice(1);
        seq.push(lv);
        if (lv === 1 && seenText) textBeforeL1 = true;
      }
      if (n.dataset && n.dataset.x === 'text' && !n.closest('[data-ghost]') && n.textContent.trim()) seenText = true;
    }
    const plates = [...slide.querySelectorAll('[data-plate], .ico-plate, .ico-tile')].filter(vis).map(e => {
      const r = R(e); return {sz: Math.round(Math.max(r[2], r[3])), iset: e.dataset.iconSet || ''};
    });
    const bands = [...slide.querySelectorAll('[data-takeaway], [data-footer], .ft')].filter(vis).map(R);
    const photos = [...slide.querySelectorAll('[data-photo], img[data-x="image"]:not(.brand-logo):not(.ft-logo)')].filter(vis).map(R);
    const prims = [...slide.querySelectorAll('[data-prim]')].filter(vis).map(e => ({name: e.dataset.prim, tier: e.dataset.tier}));
    const vtypes = {
      plate: plates.length > 0,
      ring_chart: slide.querySelectorAll('.chart[data-chart], .prim-arc_ring_kpi, .prim-half_gauge, .prim-donut_segments, .prim-sparkline, .prim-mini_bars, .prim-progress_pill').length > 0,
      structure: slide.querySelectorAll('.diagram, .arch, .prim-chevron_flow, .prim-curved_connector, .prim-cycle_arrows, .prim-timeline_nodes, .prim-stairs, .prim-rising_arrow, .prim-hub_spoke, .prim-orbit_rings, .prim-funnel, .prim-pyramid, .prim-matrix_2x2, .prim-venn, .prim-isometric_stack, .prim-ellipse_podium, .prim-house_roof, .prim-pillar').length > 0,
      photo: photos.length > 0 || slide.querySelectorAll('.prim-photo_circle, .prim-photo_wavy, .prim-photo_slices, .prim-ridge_layers, .prim-skyline').length > 0,
      badge_kpi: slide.querySelectorAll('[data-visual="badge"], [data-visual="chip"], .kpi, .kr, .bn, .prim-tab_header, .prim-ribbon_banner, .prim-callout').length > 0,
    };
    return {fonts_status: fontsReady, text, spans, cards, deco, overhangs, outside, surfaces, gaps, seq, text_before_l1: textBeforeL1, plates, photos, bands, prims, vtypes};
  });
}
"""

DENSE_SCALE = (16, 18, 20, 24, 26, 28, 32, 44, 52, 64, 88)
PITCH_SCALE = (18, 22, 24, 26, 30, 34, 40, 56, 64, 72, 96, 120, 160, 320)
GAP_TOKENS = (8, 12, 16, 24, 32, 48)
RADIUS_TOKENS = (0, 4, 8, 14, 24, 40, 999)
PLATE_SIZES = (40, 48, 56, 64, 72, 80, 96)


def _issue(cid: str, msg: str, sev_override: str | None = None) -> dict:
    rule, csev = AE.CRAFT_CHECKS[cid]
    sev = sev_override or ("fail" if csev == "block" else "warn")
    return {"check": cid, "rule": rule, "severity": sev, "craft_sev": csev, "msg": msg}


def _grid_lines(kind: str) -> list[float]:
    if kind == "pitch":
        return [108 + i * (120 + 24) for i in range(12)]
    cw = (1920 - 96 - 11 * 16) / 12
    return [48 + i * (cw + 16) for i in range(12)]


def measure_page(page, n_slides: int, declared_faces: list[str] = ()) -> list[dict]:
    """Run DOM + CDP font inspection + hidden-text PNG capture per slide on an open Playwright page."""
    doms = page.evaluate(CRAFT_DOM_JS)
    face_checks = {}
    if declared_faces:
        face_checks = page.evaluate(
            "(faces) => Object.fromEntries(faces.map(f => [f, document.fonts ? document.fonts.check('16px \"' + f + '\"') : true]))",
            list(declared_faces),
        )
    cdp = page.context.new_cdp_session(page)
    try:
        cdp.send("DOM.enable")
        cdp.send("CSS.enable")
        root = cdp.send("DOM.getDocument", {"depth": 0})["root"]["nodeId"]
        for i in range(min(n_slides, len(doms))):
            fams = []
            custom_map = {}
            try:
                nids = cdp.send("DOM.querySelectorAll", {"nodeId": root, "selector": f'#s{i} [data-x="text"], #s{i} svg text'}).get("nodeIds", [])
                for nid in nids:
                    for f in cdp.send("CSS.getPlatformFontsForNode", {"nodeId": nid}).get("fonts", []):
                        fn = f.get("familyName", "")
                        if fn and fn not in fams:
                            fams.append(fn)
                        custom_map[fn] = custom_map.get(fn, False) or bool(f.get("isCustomFont"))
            except Exception:
                pass
            doms[i]["platform_fonts"] = fams
            doms[i]["custom_fonts"] = custom_map
            doms[i]["face_checks"] = face_checks
    finally:
        cdp.detach()
    for i in range(min(n_slides, len(doms))):
        page.evaluate(
            f"() => {{ for (const e of document.querySelectorAll('#s{i} [data-x=\"text\"], #s{i} svg text')) "
            f"e.dataset._prevVis = e.style.visibility, e.style.visibility = 'hidden'; }}"
        )
        try:
            doms[i]["png_no_text"] = page.locator(f"#s{i}").screenshot(type="png")
        finally:
            page.evaluate(
                f"() => {{ for (const e of document.querySelectorAll('#s{i} [data-x=\"text\"], #s{i} svg text')) "
                f"{{ e.style.visibility = e.dataset._prevVis || ''; delete e.dataset._prevVis; }} }}"
            )
    return doms


def _font_allowed(fam_name: str, custom_map: dict) -> bool:
    if custom_map.get(fam_name):
        return True
    low = fam_name.lower()
    if any(bad in low for bad in AE.FORBIDDEN_SYSTEM_FONTS):
        return False
    for ok in AE.ALLOWED_CRAFT_FONTS:
        if low == ok.lower() or low.startswith(ok.lower() + " "):
            return True
    return False


def _weighted_median(pairs: list[tuple[float, float]]) -> float | None:
    if not pairs:
        return None
    pairs = sorted(pairs, key=lambda kv: kv[0])
    tot = sum(w for _, w in pairs)
    if tot <= 0:
        return pairs[len(pairs) // 2][0]
    acc = 0.0
    for val, w in pairs:
        acc += w
        if acc >= tot * 0.5:
            return val
    return pairs[-1][0]


def _eval_c1_to_c13(kind: str, slide_spec: dict, rec: dict, dom: dict, is_cover: bool) -> list[dict]:
    issues: list[dict] = []
    texts = [t for t in dom.get("text", []) if not t.get("empty")]
    custom_map = dom.get("custom_fonts") or {}
    # C1 font_fallback (block)
    bad_faces = [f for f, ok in (dom.get("face_checks") or {}).items() if not ok]
    bad_plat = [f for f in dom.get("platform_fonts", []) if not _font_allowed(f, custom_map)]
    if dom.get("fonts_status") != "loaded" or bad_faces or bad_plat:
        issues.append(_issue("C1", f"font fallback or unloaded face: platform={bad_plat}, unloaded={bad_faces}, status={dom.get('fonts_status')}"))
    # C2 min_font_px (block)
    non_ghost = [t for t in texts if not t.get("ghost")]
    floor_main = 18.0 if kind == "dense" else 22.0
    floor_src = 16.0 if kind == "dense" else 18.0
    for t in non_ghost:
        fl = floor_src if t.get("is_source") else floor_main
        if t["px"] + 0.25 < fl:
            issues.append(_issue("C2", f"text '{t['txt'][:28]}' at {t['px']}px is below floor {fl:.0f}px"))
            break
    body_pairs = [(t["px"], max(1.0, t["r"][2] * t["r"][3])) for t in non_ghost if t.get("is_body")]
    bmed = _weighted_median(body_pairs)
    med_floor = 24.0 if kind == "dense" else 28.0
    if bmed is not None and not is_cover and bmed + 0.25 < med_floor:
        issues.append(_issue("C2", f"area-weighted body median {bmed:.1f}px is below {med_floor:.0f}px"))
    # C3 size_in_scale (warn)
    scale = DENSE_SCALE if kind == "dense" else PITCH_SCALE
    off_scale = [t["px"] for t in non_ghost if not any(abs(t["px"] - s) <= 0.6 for s in scale)]
    if off_scale:
        issues.append(_issue("C3", f"font sizes off preset scale: {sorted(set(off_scale))[:4]}"))
    # C4 type_variety (warn)
    n_sz = len({round(t["px"], 1) for t in non_ghost})
    n_wt = len({t["w"] for t in non_ghost})
    n_fm = len({t["fam"].split(",")[0].strip().strip("'\"") for t in non_ghost})
    if n_sz > 7 or n_wt > 4 or n_fm > 3:
        issues.append(_issue("C4", f"type variety {n_sz} sizes / {n_wt} weights / {n_fm} families exceeds 7/4/3"))
    # C5 empty_span & title fidelity (block)
    spans = dom.get("spans", [])
    if any(sp.get("empty") for sp in spans):
        issues.append(_issue("C5", "empty highlight/mark/strong/em span rendered on slide"))
    spec_title = plain(slide_spec.get("title", "")).replace("  ", " ").strip()
    title_nodes = [t for t in texts if t.get("is_title")]
    if spec_title and title_nodes:
        rendered_t = " ".join(t["txt"] for t in title_nodes).replace("  ", " ").strip()
        cmp_a = spec_title.upper() if title_nodes[0].get("upper") else spec_title
        cmp_b = rendered_t.upper() if title_nodes[0].get("upper") else rendered_t
        if re.sub(r"\s+", " ", cmp_a) != re.sub(r"\s+", " ", cmp_b):
            issues.append(_issue("C5", f"rendered title '{rendered_t}' != spec title '{spec_title}'"))
    png_nt = dom.get("png_no_text")
    for sp in spans:
        if sp.get("empty") or sp["r"][2] < 1 or sp["r"][3] < 1:
            continue
        req = 3.0 if (sp["px"] >= 56 and sp["bold"]) else 4.5
        cr = AE.text_over_image_contrast(png_nt, sp["r"], sp["rgb"])[0] if png_nt else AE.contrast(sp["rgb"], sp["bg"])
        if cr + 0.05 < req:
            issues.append(_issue("C5", f"highlight span contrast {cr:.2f} < {req:.1f}"))
            break
    # C6 title_form (warn)
    if title_nodes and not is_cover:
        tn = title_nodes[0]
        if tn["lines"] > 2:
            issues.append(_issue("C6", f"title wraps to {tn['lines']} lines (max 2)"))
        if tn["txt"].endswith((".", "。")):
            issues.append(_issue("C6", "title ends with a period"))
        if tn["lines"] >= 2 and ((tn["cjk_heavy"] and tn["last_cjk"] < 3) or (not tn["cjk_heavy"] and tn["last_words"] < 2)):
            issues.append(_issue("C6", "title last line is a single-word/short orphan"))
    # C7 alignment_edges (warn)
    rects_align = [tuple(t["r"]) for t in non_ghost if not t.get("is_source")] + [tuple(s["r"]) for s in dom.get("surfaces", [])]
    if rects_align:
        le, _ = AE.alignment_edges(rects_align, tol=3)
        lim = 14 if kind == "dense" else 9
        surf_r = [tuple(s["r"]) for s in dom.get("surfaces", [])]
        snap = AE.grid_snap_ratio(surf_r, _grid_lines(kind), tol=3) if surf_r else 1.0
        if le > lim or snap < 0.85:
            issues.append(_issue("C7", f"alignment left-edges={le} (max {lim}), grid snap={snap:.2f} (min 0.85)"))
    # C8 token_sets (warn)
    gaps = dom.get("gaps", [])
    bad_gaps = [g for g in gaps if not any(abs(g - tk) <= 1 for tk in GAP_TOKENS)]
    radii = [s["rad"] for s in dom.get("surfaces", []) if s["rad"] > 0]
    bad_rad = [r for r in radii if not any(abs(r - tk) <= 1 for tk in RADIUS_TOKENS) and r < 400]
    elevs = {s["elev"] or s["sh"] for s in dom.get("surfaces", []) if s["sh"] != "none"}
    if bad_gaps or len(set(gaps)) > 5 or bad_rad or len(elevs) > 3:
        issues.append(_issue("C8", f"off-token spacing/radius/elevation: gaps={bad_gaps[:3]}, radii={bad_rad[:3]}, elev_levels={len(elevs)}"))
    # C9 card_fill (block on dense, warn on pitch)
    c9_sev = "fail" if kind == "dense" else "warn"
    med_gap = statistics.median(gaps) if gaps else 16.0
    hole_lim = max(48.0, 1.5 * med_gap)
    for idx_c, c in enumerate(dom.get("cards", [])):
        fill_r, hole = AE.card_fill(tuple(c["r"]), [tuple(k) for k in c["kids"]])
        if fill_r + 0.01 < 0.80 or hole > hole_lim + 1.0:
            issues.append(_issue("C9", f"card {idx_c + 1} fill={fill_r:.2f} (min 0.80), hole={hole:.0f}px (max {hole_lim:.0f}px)", sev_override=c9_sev))
            break
    # C10 text_over_image_contrast (block)
    if png_nt:
        for t in non_ghost:
            if not (t.get("over_media") or any(AE.inter(tuple(t["r"]), tuple(ph)) > 16 for ph in dom.get("photos", []))):
                continue
            cr, busy = AE.text_over_image_contrast(png_nt, tuple(t["r"]), t["rgb"])
            req = 3.0 if (t["px"] >= 96 or (t["px"] >= 56 and t["w"] >= 600)) else 4.5
            if cr + 0.05 < req or (busy and not t.get("has_scrim") and cr < 7.0):
                issues.append(_issue("C10", f"text '{t['txt'][:24]}' over image contrast={cr:.2f} (min {req:.1f}), busy={busy}, scrim={t.get('has_scrim')}"))
                break
    # C11 collisions (block)
    t_rects = [tuple(t["r"]) for t in non_ghost]
    if AE.text_collisions(t_rects, t_rects, min_area=24):
        issues.append(_issue("C11", "text-on-text collision exceeds 24 px^2"))
    elif AE.text_collisions(t_rects, [tuple(o) for o in dom.get("overhangs", [])], min_area=1):
        issues.append(_issue("C11", "text collides with overhanging badge/plate"))
    elif dom.get("outside"):
        issues.append(_issue("C11", f"{len(dom['outside'])} element(s) extend outside slide without data-bleed"))
    else:
        for d in dom.get("deco", []):
            if d["a"] > 0.22 and AE.text_collisions(t_rects, [tuple(d["r"])], min_area=4):
                issues.append(_issue("C11", f"text collides with L1 deco of alpha {d['a']:.2f} (> 0.22)"))
                break
    # C12 bleed_state (warn)
    decos = dom.get("deco", [])
    states = [AE.bleed_state(tuple(d["r"])) for d in decos]
    bleeds = [d for d, st in zip(decos, states) if st == "bleed"]
    deco_area = sum(max(0.0, min(1920.0, d["r"][0] + d["r"][2]) - max(0.0, d["r"][0])) * max(0.0, min(1080.0, d["r"][1] + d["r"][3]) - max(0.0, d["r"][1])) for d in decos) / (1920 * 1080)
    if "tangent" in states or (not is_cover and not (1 <= len(bleeds) <= 4)) or (bleeds and max(max(d["r"][2], d["r"][3]) for d in bleeds) < 380) or deco_area > 0.35:
        issues.append(_issue("C12", f"L1 bleed states={states}, bleed_count={len(bleeds)}, area={deco_area:.2f}"))
    # C13 safe_margin (block)
    mx, mt, mb = (48, 40, 44) if kind == "dense" else (108, 72, 72)
    for t in non_ghost:
        if t.get("is_source") or is_cover:
            continue
        x, y, w, h = t["r"]
        if x < mx - 2.5 or y < mt - 2.5 or x + w > 1920 - mx + 2.5 or y + h > 1080 - mb + 2.5:
            issues.append(_issue("C13", f"text '{t['txt'][:24]}' at ({x:.0f},{y:.0f},{w:.0f},{h:.0f}) breaches safe margin ({mx},{mt},{mb})"))
            break
    return issues


def evaluate_slide(
    kind: str,
    slide_spec: dict,
    rec: dict,
    dom: dict,
    vis_total: int,
    empty_rep: dict | None,
    png_bytes: bytes | None,
    palette_hexes: list[str] = (),
) -> list[dict]:
    is_cover = rec["family"] in ("cover", "section") or rec["layout"] in ("cover", "hero_image", "sky-banner-cover", "section", "section-divider")
    issues = _eval_c1_to_c13(kind, slide_spec, rec, dom, is_cover)
    texts = [t for t in dom.get("text", []) if not t.get("empty")]
    non_ghost = [t for t in texts if not t.get("ghost")]
    # C14 overflow (block)
    clipped = [t for t in non_ghost if t.get("clip")]
    if clipped:
        issues.append(_issue("C14", f"text container clips/overflows: '{clipped[0]['txt'][:28]}'"))
    # C15 visual_density (block)
    if not is_cover:
        v_floor = 16 if kind == "dense" else 6
        vt_floor = 4 if kind == "dense" else 2
        vt_count = sum(1 for v in (dom.get("vtypes") or {}).values() if v)
        if vis_total < v_floor or vt_count < vt_floor:
            issues.append(_issue("C15", f"visual density total={vis_total} (min {v_floor}), distinct_types={vt_count} (min {vt_floor})"))
    # C16 empty_area (block)
    if empty_rep is not None:
        ifs, ler = empty_rep["ink_free_share"], empty_rep["largest_empty_rect"]
        if is_cover:
            if ler > 0.18:
                issues.append(_issue("C16", f"cover/section largest empty rectangle {ler:.3f} > 0.180"))
        else:
            ifs_lim = 0.26 if kind == "dense" else 0.36
            ler_lim = 0.080 if kind == "dense" else 0.10
            if ifs > ifs_lim or ler > ler_lim:
                issues.append(_issue("C16", f"empty_area ink_free_share={ifs:.3f} (max {ifs_lim:.2f}), largest_empty_rect={ler:.3f} (max {ler_lim:.3f})"))
    # C27 text_over_busy_background (block): titles, KPIs, footers, any over-media text.
    sample = dom.get("png_no_text") or png_bytes
    if sample:
        for t in non_ghost:
            if t.get("on_solid") or t["r"][2] < 24 or t["r"][3] < 12:
                continue
            watch = (
                t.get("is_title") or t.get("is_source") or t.get("is_hero")
                or t.get("is_kpi_num") or t.get("over_media") or kind == "pitch"
            )
            if not watch:
                continue
            std, edge, busy = AE.backdrop_busy(sample, tuple(t["r"]))
            if busy:
                issues.append(_issue(
                    "C27",
                    f"text '{t['txt'][:24]}' over busy backdrop std={std:.1f} edge={edge:.3f}; add a scrim or solid plate",
                ))
                break
    # C28 unused vertical space inside a container > 35% (block on dense)
    for idx_c, c in enumerate(dom.get("cards", [])):
        fill_r, _hole = AE.card_fill(tuple(c["r"]), [tuple(k) for k in c["kids"]])
        unused = 1.0 - fill_r
        if kind == "dense" and c["r"][3] >= 220 and unused > 0.35:
            issues.append(_issue("C28", f"card {idx_c + 1} unused vertical space {unused:.0%} (> 35%)"))
            break
    # C29 sibling boxes overlap footer / takeaway (block)
    bands = [tuple(b) for b in dom.get("bands", [])]
    sibs = [tuple(c.get("outer") or c["r"]) for c in dom.get("cards", [])] + [tuple(s["r"]) for s in dom.get("surfaces", [])]
    if bands and AE.text_collisions(sibs, bands, min_area=24):
        issues.append(_issue("C29", "card or surface overlaps the footer or takeaway band"))
    # C30 truncated sentences (block)
    for t in non_ghost:
        if AE.truncated_sentence(t.get("txt") or "", bool(t.get("clip"))):
            issues.append(_issue("C30", f"truncated sentence '{t['txt'][:40]}'"))
            break
    # C17 palette (warn)
    if png_bytes and palette_hexes:
        pf = AE.palette_fidelity(png_bytes, palette_hexes, [tuple(p) for p in dom.get("photos", [])])
        if pf < 0.90:
            issues.append(_issue("C17", f"palette fidelity {pf:.2f} < 0.90 outside photo regions"))
    # C18 hierarchy (warn)
    title_px = max([t["px"] for t in non_ghost if t.get("is_title")] or [0.0])
    body_pxs = [t["px"] for t in non_ghost if t.get("is_body")]
    body_ref = statistics.median(body_pxs) if body_pxs else (26.0 if kind == "dense" else 30.0)
    heroes = [t for t in non_ghost if t.get("is_hero")]
    min_tb = 1.8 if kind == "dense" else 2.2
    if not is_cover and title_px > 0 and title_px / max(body_ref, 1.0) + 0.05 < min_tb:
        issues.append(_issue("C18", f"title/body hierarchy ratio {title_px / max(body_ref, 1.0):.2f} < {min_tb}"))
    elif len(heroes) > 1 or (heroes and heroes[0]["px"] / max(body_ref, 1.0) + 0.05 < 3.5 and not is_cover):
        issues.append(_issue("C18", f"hero numeral hierarchy violation (count={len(heroes)})"))
    # C19 line_length (warn)
    for t in non_ghost:
        if not t.get("is_body") or len(t.get("per_line", [])) < 2:
            continue
        mx_c = max(t["per_line"])
        lim_hi = 32 if t["cjk_heavy"] else (60 if kind == "dense" else 72)
        if mx_c > lim_hi:
            issues.append(_issue("C19", f"line length {mx_c} chars exceeds {lim_hi}"))
            break
    # C20 text_alpha (block)
    ghosts = [tuple(t["r"]) for t in texts if t.get("ghost")]
    if any(t["alpha"] + 0.01 < 0.60 for t in non_ghost):
        issues.append(_issue("C20", "visible non-ghost text has effective alpha < 0.60"))
    elif ghosts and AE.text_collisions([tuple(t["r"]) for t in non_ghost], ghosts, min_area=12):
        issues.append(_issue("C20", "text overlaps a [data-ghost] numeral"))
    # C21 z_order (warn)
    seq = dom.get("seq", [])
    if seq != sorted(seq) or dom.get("text_before_l1"):
        issues.append(_issue("C21", "DOM z-order violates L0<=L1<=L2<=L3<=L4 or places text before L1 deco"))
    # C22 icon_consistency (warn)
    plates = dom.get("plates", [])
    isets = {p["iset"] for p in plates if p.get("iset")}
    bad_psz = [p["sz"] for p in plates if not any(abs(p["sz"] - s) <= 2 for s in PLATE_SIZES)]
    big_plates = sum(1 for p in plates if p["sz"] >= 70)
    if len(isets) > 1 or bad_psz or (kind == "dense" and not is_cover and plates and big_plates < 4):
        issues.append(_issue("C22", f"icon plate consistency: sets={sorted(isets)}, off_sizes={bad_psz[:3]}, >=72px={big_plates}"))
    # C23 numerals (warn)
    knums = [t for t in non_ghost if t.get("is_kpi_num")]
    if any(not t.get("tabular") for t in knums):
        issues.append(_issue("C23", "KPI numerals missing font-variant-numeric: tabular-nums"))
    # C24 slide surface cluster check (warn)
    sz_counts: dict[tuple[int, int], int] = {}
    for s in dom.get("surfaces", []):
        key = (round(s["r"][2] / 4) * 4, round(s["r"][3] / 4) * 4)
        sz_counts[key] = sz_counts.get(key, 0) + 1
    if sz_counts and max(sz_counts.values()) > 4 and rec["family"] != "table":
        issues.append(_issue("C24", f"cluster of {max(sz_counts.values())} identical-size surfaces (> 4)"))
    return issues


def evaluate_deck(kind: str, slide_layouts: list[str], doms: list[dict], repo_root=None) -> list[dict]:
    issues: list[dict] = []
    # C6 deck-wide title top/size drift across content slides
    t_pos = []
    for lay, d in zip(slide_layouts, doms):
        if lay in ("cover", "hero_image", "sky-banner-cover", "section", "closing", "glass-card-agenda"):
            continue
        tns = [t for t in d.get("text", []) if t.get("is_title") and not t.get("empty")]
        if tns:
            t_pos.append((tns[0]["r"][1], tns[0]["px"]))
    if len(t_pos) >= 2:
        ys, pxs = [a for a, _ in t_pos], [b for _, b in t_pos]
        if max(ys) - min(ys) > 3.0 or max(pxs) - min(pxs) > 2.5:
            issues.append(_issue("C6", f"title top/size drift across content slides: y={min(ys):.0f}..{max(ys):.0f}, px={min(pxs):.0f}..{max(pxs):.0f}"))
    # C24 monotony: no 3 consecutive slides with the same archetype
    for i in range(2, len(slide_layouts)):
        if slide_layouts[i] == slide_layouts[i - 1] == slide_layouts[i - 2]:
            issues.append(_issue("C24", f"3 consecutive slides use archetype '{slide_layouts[i]}'"))
            break
    # C26 private_gate (block)
    if repo_root is not None:
        dirty = private_assets.check_repo_clean(repo_root)
        if dirty:
            issues.append(_issue("C26", f"private asset path(s) present in repo: {dirty[:3]}"))
    return issues


def check_pptx_parity(pptx_bytes: bytes, doms: list[dict], fallbacks: list[dict]) -> list[dict]:
    """C25: check PPTX text run typefaces and verify every Tier-P primitive appears in pptx_fallbacks."""
    prs = Presentation(io.BytesIO(pptx_bytes))
    bad_fonts = set()
    for slide in prs.slides:
        for el in slide._element.iter():
            if el.tag in (qn("a:latin"), qn("a:ea")):
                tf = el.get("typeface", "")
                if tf and not tf.startswith("+") and not _font_allowed(tf, {}):
                    bad_fonts.add(tf)
    fb_by_slide: dict[int, list[str]] = {}
    for f in fallbacks or ():
        fb_by_slide.setdefault(int(f.get("slide", 0)), []).append(f.get("prim") or f.get("why", ""))
    missing_p = []
    for si, d in enumerate(doms):
        listed = fb_by_slide.get(si + 1, [])
        for pr in d.get("prims", []):
            if pr.get("tier") == "P" and not any(pr["name"] in item for item in listed):
                missing_p.append(f"s{si + 1}:{pr['name']}")
    out = []
    if bad_fonts or missing_p:
        out.append(_issue("C25", f"PPTX parity warning: non-craft fonts={sorted(bad_fonts)}, unlisted P-prims={missing_p}"))
    return out



