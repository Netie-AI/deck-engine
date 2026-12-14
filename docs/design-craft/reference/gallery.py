import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from primitives import *
RED="#A83B33"; BLUE="#4986C8"
cells = [
 ("arc_ring_kpi", arc_ring_kpi(180, .85, 16, RED, text="85%"), 0),
 ("chevron_flow", chevron_flow(520, 84, ("Map","Build","Prove","Run"), font_px=22), 0),
 ("hub_spoke", hub_spoke(320, 6, 52, 30, labels=list("ABCDEF"), font_px=18), 0),
 ("wave_band x3", wave_band(520, 140, 3, 22, 1.5, BLUE, .55, -.15, dy=18), 0),
 ("bleeding_circle", bleeding_circle(520, 200, .9, .15, 150, BLUE, .6, ring=3), 0),
 ("glass_card (on mesh)", None, 1),
 ("isometric_stack", isometric_stack(240, 4, 22, 12, RED), 0),
 ("funnel", funnel(300, 220, 4, 1, .35, 6, RED, labels=["Lead","Demo","Pilot","Live"], font_px=18), 0),
 ("timeline_nodes", timeline_nodes(520, 150, 5, 26, RED, 15, labels=["Map","Build","Prove","Run","Scale"], font_px=15), 0),
 ("curved_connector", curved_connector(300, 140, 10, 120, 290, 20, color=RED), 0),
 ("pyramid", pyramid(280, 200, 4, 6, RED, labels=["Vision","Strategy","Plan","Do"], font_px=17), 0),
 ("venn x3", venn(260, 3, labels=["A","B","C"]), 0),
 ("matrix_2x2", matrix_2x2(320, 220, labels=("Later","Plan","Skip","Do now"), font_px=16), 0),
 ("swoosh_arc", swoosh_arc(480, 220, color=BLUE), 0),
 ("donut_segments", donut_segments(200, center_text="4"), 0),
 ("orbit_rings", orbit_rings(240), 0),
 ("ellipse_podium", ellipse_podium(420, 190, 3, RED, 28, .26, .2), 0),
 ("house_roof", house_roof(480, 70, .09, RED, "Strategy house", font_px=22), 0),
 ("blob x2", blob(180, 7, 8, .2, BLUE) + blob(180, 21, 7, .22, "#D7B977"), 0),
 ("gradient_mesh", gradient_mesh(420, 200), 0),
 ("ribbon_banner", ribbon_banner(400, 62, 22, RED, "Why now", font_px=22), 0),
 ("rising_arrow", rising_arrow(160, 190, BLUE), 0),
 ("stairs", stairs(360, 190, 5, RED, labels=list("12345"), font_px=18), 0),
 ("dot_grid", dot_grid(360, 190, alpha=.5), 0),
 ("cycle_arrows", cycle_arrows(240, 3, 34, 14, ("#A83B33","#D46A60","#C48A2C"), labels=["Plan","Do","Check"]), 0),
 ("tab_header", tab_header(340, 54, text="STEP 01", tag="Readiness", font_px=22), 0),
 ("callout", callout(260, 80, 16, "bl", text="85% lower cost", font_px=18), 0),
 ("photo_circle", photo_circle(200), 0),
 ("photo_wavy", photo_wavy(300, 180), 0),
 ("photo_slices", photo_slices(320, 170, 4), 0),
 ("sparkline+bars+gauge+pill", sparkline(180, 60) + mini_bars(140, 60) + half_gauge(180, .72, 20, RED, "72") + progress_pill(180, 14, .7), 0),
 ("sunburst", sunburst(220), 0),
 ("ridge_layers", ridge_layers(420, 200), 0),
 ("skyline", skyline(420, 180), 0),
 ("curly_brace + pillar", curly_brace(30, 170) + pillar(90, 170), 0),
]
mesh = gradient_mesh(480, 260)
glass = ('<div style="position:relative;width:420px;height:200px;border-radius:12px;overflow:hidden">' + mesh +
  '<div style="position:absolute;left:36px;top:36px;width:240px;height:120px;border-radius:24px;background:linear-gradient(135deg,rgba(255,255,255,.42),rgba(255,255,255,.16));'
  'backdrop-filter:blur(24px) saturate(160%);-webkit-backdrop-filter:blur(24px) saturate(160%);border:1.5px solid rgba(255,255,255,.55);'
  'box-shadow:0 18px 40px -12px rgba(30,53,87,.28),0 2px 6px rgba(30,53,87,.10),inset 0 1px 0 rgba(255,255,255,.7);padding:20px;font:700 22px Inter;color:#1E3557">Glass card<div style="font:500 14px Inter;margin-top:6px">blur 24 · fill .42→.16 · stroke .55</div></div></div>')
html = ['<html><body style="margin:0;background:#E9ECF1;font-family:Inter"><div style="display:grid;grid-template-columns:repeat(4,1fr);gap:14px;padding:16px;width:2000px">']
for name, s, kind in cells:
    html.append('<div style="background:#fff;border-radius:10px;padding:10px;min-height:250px;display:flex;flex-direction:column;align-items:flex-start;gap:6px;overflow:hidden"><div style="font:600 13px Inter;color:#666">%s</div><div style="flex:1;display:flex;align-items:center;gap:8px;max-width:100%%">%s</div></div>' % (name, glass if kind == 1 else s))
html.append('</div></body></html>')
pathlib.Path(__file__).with_name("gallery.html").write_text("".join(html))
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    pg = b.new_page(viewport={"width": 2032, "height": 1200}); pg.goto("file://" + str(pathlib.Path(__file__).with_name("gallery.html")))
    pg.wait_for_timeout(500); pg.screenshot(path=str(pathlib.Path(__file__).with_name("gallery.png")), full_page=True); b.close()
print("ok", len(cells))
