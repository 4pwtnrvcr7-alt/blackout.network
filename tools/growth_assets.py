#!/usr/bin/env python3
"""Build static growth/SEO graphics (box only; needs Pillow + Natural Earth in /workspace/geodata):
  app/growth_static/world.webp   2:1 equirectangular dark locator base map (Natural Earth, public domain) used for Wire thumbnails
  app/static/pwa/icon-og-v2-1200x630.png (+ legacy name icon-og-1200x630.png)  branded Open Graph / Twitter card image (all pages),
  with the logo V2-final tile (tools/logo_v2_assets.py; needs cairosvg, run with /workspace/.brandenv/bin/python)"""
import json, sys, os, base64
from PIL import Image, ImageDraw, ImageFilter
sys.path.insert(0, '/workspace/launch/brand'); import bn_signal as B
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEO = json.load(open('/workspace/geodata/ne_50m_admin_0_countries.geojson'))
def polys():
    for f in GEO['features']:
        g = f['geometry']
        for p in (g['coordinates'] if g['type'] == 'MultiPolygon' else [g['coordinates']]): yield p[0]
def world(W, H, bg, land, line, ox=0, oy=0, img=None):
    im = img or Image.new('RGB', (W, H), bg); d = ImageDraw.Draw(im)
    for ring in polys():
        pts = [(ox + (x + 180) / 360 * W, oy + (90 - y) / 180 * H) for x, y in ring]
        if len(pts) > 2: d.polygon(pts, fill=land, outline=line)
    return im
# 1) locator base map 1600x800 (CSS-cropped around the event). Land/coast/admin1
#    contrast must stay readable when zoomed (260%/400%) around an interior city
#    such as Montréal on the #0c0f14 card (the previous 1.7:1 palette looked blank).
OCEAN, LAND, COAST, ADMIN1 = (14, 18, 24), (112, 124, 144), (186, 196, 210), (168, 178, 194)
m = world(1600, 800, OCEAN, LAND, None)
def _rings(path):
    for f in json.load(open(path))['features']:
        g = f.get('geometry') or {}
        for poly in (g['coordinates'] if g.get('type') == 'MultiPolygon' else [g['coordinates']] if g.get('type') == 'Polygon' else []):
            if poly and poly[0] and len(poly[0]) > 2: yield poly[0]
def _stroke(im, path, color, width=1):
    d = ImageDraw.Draw(im)
    for ring in _rings(path):
        pts = [((x + 180) / 360 * 1600, (90 - y) / 180 * 800) for x, y, *_ in ring]
        if len(pts) > 1: d.line(pts + [pts[0]], fill=color, width=width)
_stroke(m, '/workspace/geodata/ne_50m_admin_1_states_provinces.geojson', ADMIN1)
_stroke(m, '/workspace/geodata/ne_50m_admin_0_countries.geojson', COAST)
m.save(f'{ROOT}/app/growth_static/world.webp', 'WEBP', quality=86, method=6)
open(f'{ROOT}/app/growth_static/world.webp.b64', 'wb').write(base64.b64encode(open(f'{ROOT}/app/growth_static/world.webp', 'rb').read()))
# 2) OG image 1200x630
W, H = 1200, 630
og = Image.new('RGB', (W, H), B.BG if hasattr(B, 'BG') else (11, 13, 16))
wm = world(1500, 750, (11, 13, 16), (24, 29, 36), (36, 42, 52)).crop((150, 60, 150 + W, 60 + H))
og.paste(wm, (0, 0))
shade = Image.new('L', (W, H)); sd = ImageDraw.Draw(shade)
for x in range(W): sd.line([(x, 0), (x, H)], fill=int(235 * max(0, 1 - x / (W * .78))))
og = Image.composite(Image.new('RGB', (W, H), (11, 13, 16)), og, shade)
dots = [(77, 16.5, 8), (31, 49, 9), (139, 36, 5), (24, 0, 6), (51, 32, 7), (168, -15, 4)]
glow = Image.new('RGBA', (W, H), (0, 0, 0, 0)); gd = ImageDraw.Draw(glow)
for lon, lat, r in dots:
    x = (lon + 180) / 360 * 1500 - 150; y = (90 - lat) / 180 * 750 - 60
    col = B.sev(r); gd.ellipse([x - 16, y - 16, x + 16, y + 16], fill=col + (70,))
glow = glow.filter(ImageFilter.GaussianBlur(6)); og.paste(glow, (0, 0), glow)
gd = ImageDraw.Draw(og)
for lon, lat, r in dots:
    x = (lon + 180) / 360 * 1500 - 150; y = (90 - lat) / 180 * 750 - 60
    gd.ellipse([x - 5, y - 5, x + 5, y + 5], fill=B.sev(r))
d = ImageDraw.Draw(og)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import logo_v2_assets as LV2   # logo V2-final (Nov 1 2026)
_t = LV2.png(LV2.tile('dark', 1024, rx=200, stroke='#2A3038', sw=10), 104); og.paste(_t, (70, 66), _t)
d.text((72, 210), 'BLACKOUT.', font=B.mont(64, 900), fill=(236, 239, 243))
d.text((72 + d.textlength('BLACKOUT.', font=B.mont(64, 900)), 210), 'NETWORK', font=B.mont(64, 900), fill=B.RED)
d.text((74, 292), 'Global threat monitoring', font=B.inter(34, 600), fill=(201, 209, 219))
y = 360
for line in ['Global threats, ranked 0–10 and linked', 'to their sources. Free, updated hourly.']:
    d.text((74, y), line, font=B.inter(27, 400), fill=(150, 160, 174)); y += 38
B.meter(d, 74, 462, 30, 7)
d.text((74, 548), 'blackout.network', font=B.mont(28, 800), fill=(236, 239, 243))
x2 = 74 + d.textlength('blackout.network', font=B.mont(28, 800)) + 22
d.text((x2, 553), '·   X @BlkoutNtw   ·   YouTube @blkoutntw', font=B.inter(23, 500), fill=(150, 160, 174))
og.save(f'{ROOT}/app/static/pwa/icon-og-v2-1200x630.png', optimize=True)   # new name busts X/YouTube/Facebook preview caches
og.save(f'{ROOT}/app/static/pwa/icon-og-1200x630.png', optimize=True)
print('ok')
