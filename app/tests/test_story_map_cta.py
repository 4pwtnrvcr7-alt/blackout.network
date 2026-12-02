"""Regression: story locator map contrast + newsletter CTA pill contrast (t356u).

The Natural Earth locator on /wire/<id> used a ~1.7:1 land-vs-ocean palette
that looked like a solid black box around interior cities (e.g. Montréal),
and the newsletter CTA could render as a white/light pill with white text
because bn-v3 .bng-p filled --bn-brand (#F2F2F4) while growth CSS kept
color:#F2F2F4, and iOS Safari painted native white buttons over a
transparent submit with light ink.
"""
from __future__ import annotations

import base64
import io
import os
import re
import sys
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

WEBP = ROOT / "growth_static" / "world.webp"
WEBP_B64 = Path(str(WEBP) + ".b64")
CSS = (ROOT / "growth_static" / "app.css").read_text(encoding="utf-8")
STORY = (ROOT / "story.py").read_text(encoding="utf-8")
GROWTH_PY = (ROOT / "growth.py").read_text(encoding="utf-8")
GROWTH_JS = (ROOT / "growth_static" / "app.js").read_text(encoding="utf-8")
ASSETS = (ROOT / ".." / "tools" / "growth_assets.py").read_text(encoding="utf-8")

CARD = (12, 15, 20)  # #0c0f14, the .bng-loc-lg background


def _srgb_lum(rgb):
    def f(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb[:3]
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a, b):
    L1, L2 = _srgb_lum(a), _srgb_lum(b)
    if L1 < L2:
        L1, L2 = L2, L1
    return (L1 + 0.05) / (L2 + 0.05)


def _hex(s):
    s = s.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def sample(im, lon, lat):
    w, h = im.size
    x = int((lon + 180) / 360 * w)
    y = int((90 - lat) / 180 * h)
    x = max(0, min(w - 1, x))
    y = max(0, min(h - 1, y))
    return im.getpixel((x, y))


def nearby_land(im, lon, lat, radius=4):
    """Median-ish land sample; pin coordinates can land on a bright coastline pixel."""
    w, h = im.size
    cx = int((lon + 180) / 360 * w)
    cy = int((90 - lat) / 180 * h)
    pix = []
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            x = max(0, min(w - 1, cx + dx))
            y = max(0, min(h - 1, cy + dy))
            pix.append(im.getpixel((x, y)))
    # pick the most common mid-luminance (land) rather than ocean or a 1px coast
    land = [p for p in pix if _srgb_lum(p) > 0.08]
    if not land:
        return pix[len(pix) // 2]
    land.sort(key=_srgb_lum)
    return land[len(land) // 2]


class WorldMapContrast(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = base64.b64decode(WEBP_B64.read_bytes()) if WEBP_B64.is_file() else WEBP.read_bytes()
        cls.im = Image.open(io.BytesIO(raw)).convert("RGB")
        cls.raw = raw

    def test_size_and_file(self):
        self.assertTrue(WEBP_B64.is_file() or WEBP.is_file())
        self.assertEqual(self.im.size, (1600, 800))

    def test_route_prefers_b64_over_stale_raw(self):
        import growth as G
        G._FILE_CACHE.clear()
        status, body, ctype = G.handle_get("/api/growth/world.webp", {})
        self.assertEqual(status, 200)
        self.assertEqual(ctype, "image/webp")
        self.assertEqual(body, base64.b64decode(WEBP_B64.read_bytes()))
        self.assertEqual(body[:4], b"RIFF")

    def test_interior_and_coastal_land_beats_ocean_and_card(self):
        ocean = sample(self.im, 0, 0)
        atlantic = sample(self.im, -65.0, 38.0)
        self.assertLess(contrast(ocean, CARD), 1.3, "ocean should stay a dark-theme sea")
        self.assertLess(contrast(atlantic, CARD), 1.3)
        places = {
            "Montréal": (-73.5673, 45.5017),
            "New York": (-74.006, 40.7128),
            "Denver": (-104.9903, 39.7392),
            "London": (-0.1276, 51.5074),
            "Tokyo": (139.6917, 35.6895),
        }
        for name, (lon, lat) in places.items():
            px = nearby_land(self.im, lon, lat)
            with self.subTest(place=name, pixel=px):
                self.assertGreaterEqual(
                    contrast(px, ocean), 3.0,
                    f"{name} land {px} vs ocean {ocean} is below 3:1",
                )
                self.assertGreaterEqual(
                    contrast(px, CARD), 3.0,
                    f"{name} land {px} vs card {CARD} is below 3:1",
                )

    def test_builder_keeps_the_readable_palette(self):
        self.assertIn("(112, 124, 144)", ASSETS)
        self.assertIn("(186, 196, 210)", ASSETS)
        self.assertIn("admin_1_states_provinces", ASSETS)
        self.assertNotIn("(30, 36, 45)", ASSETS.split("OG image")[0])


class LocatorMarkup(unittest.TestCase):
    def test_story_locator_uses_a_real_img(self):
        import growth as G
        html = G.locator_html(45.5017, -73.5673, "Montréal, Quebec, Canada")
        self.assertIn('class="bng-loc bng-loc-lg"', html)
        self.assertIn('style="--fx:0.2956;--fy:0.2472"', html)
        self.assertIn('<img class="bng-map" src="/api/growth/world.webp"', html)
        self.assertIn("Montréal, Quebec, Canada", html)
        self.assertIn("Natural Earth", html)
        self.assertIn('class="bng-dot"', html)

    def test_locator_skips_bad_coords(self):
        import growth as G
        self.assertEqual(G.locator_html(None, None, "x"), "")
        self.assertEqual(G.locator_html("n/a", 0, "x"), "")

    def test_map_css_paints_on_img_and_span(self):
        self.assertIn("display:block", CSS)
        self.assertRegex(CSS, r"\.bng-map\{[^}]*aspect-ratio:2/1")
        self.assertIn("background-image:url(/api/growth/world.webp)", CSS)
        self.assertIn("-webkit-transform:translate", CSS)
        self.assertIn("img.bng-map{max-width:none", CSS)
        self.assertIn(".bng-loc-lg .bng-map{width:260%}", CSS)


class CtaPillContrast(unittest.TestCase):
    def test_primary_pill_pairs_light_fill_with_dark_ink(self):
        # Must be a single rule so bn-v3 cannot fill #F2F2F4 while growth keeps #F2F2F4 text.
        m = re.search(r"\.bng-btn\.bng-p\{([^}]+)\}", CSS)
        self.assertIsNotNone(m, ".bng-btn.bng-p rule missing")
        body = m.group(1)
        self.assertIn("background:#F2F2F4!important", body)
        self.assertIn("color:#05060a!important", body)
        self.assertIn("-webkit-text-fill-color:#05060a!important", body)
        self.assertGreaterEqual(contrast(_hex("F2F2F4"), _hex("05060a")), 12.0)

    def test_submit_and_fallback_pills_match(self):
        self.assertIn("html body .bng-nlbox form button[type=submit]", CSS)
        self.assertIn("html body .bng-nlbox form button.pri", CSS)
        self.assertIn(".bng-inline-slot a.btn.p", CSS)
        self.assertIn(".bng-inline a.btn.p", CSS)
        # same high-contrast pair, iOS native appearance disabled, full pill
        block = CSS[CSS.index("html body .bng-nlbox form button[type=submit]"):]
        rule = block[:block.index("}")]
        self.assertIn("background:#F2F2F4!important", rule)
        self.assertIn("background-color:#F2F2F4!important", rule)
        self.assertIn("color:#05060a!important", rule)
        self.assertIn("-webkit-text-fill-color:#05060a!important", rule)
        self.assertIn("-webkit-appearance:none!important", rule)
        self.assertIn("appearance:none!important", rule)
        self.assertIn("border-radius:9999px", rule)

    def test_story_and_js_fallbacks_use_the_primary_pill(self):
        self.assertIn('class="bng-btn bng-p btn p"', STORY)
        self.assertIn('class="bng-btn bng-p"', GROWTH_JS)
        self.assertIn("Get the free brief", GROWTH_JS[GROWTH_JS.index("function mountForm"):])


if __name__ == "__main__":
    unittest.main()
