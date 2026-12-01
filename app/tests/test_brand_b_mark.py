"""Lowercase-b brand mark: composition, endpoints, no leftover serif-B / BN-meter icons.

Matt, Dec 1 2026 (t134u, t135u, t136u): the home-page wordmark glyph (Montserrat 700
lowercase b) sits small on the bottom-right rule-of-thirds intersection of a pitch-black
1:1 square.

Run: cd app && NEWSLETTER_NO_WORKER=1 python3 -m unittest tests.test_brand_b_mark -v
"""
from __future__ import annotations

import unittest
from io import BytesIO
from pathlib import Path

from PIL import Image

import install_white_b_icons as inst
import pwa
import static_files


def _ink_stats(im: Image.Image, threshold: int = 16):
    gray = im.convert("L")
    w, h = gray.size
    acc_x = acc_y = total = 0
    # bbox of pixels above threshold
    xs, ys = [], []
    pix = gray.load()
    for y in range(h):
        for x in range(w):
            v = pix[x, y]
            if v >= threshold:
                acc_x += x * v
                acc_y += y * v
                total += v
                xs.append(x)
                ys.append(y)
    if not total:
        return None
    return {
        "cx": acc_x / total / w,
        "cy": acc_y / total / h,
        "gh": (max(ys) - min(ys) + 1) / h,
        "gw": (max(xs) - min(xs) + 1) / w,
        "bbox": (min(xs), min(ys), max(xs) + 1, max(ys) + 1),
    }


class BrandBMark(unittest.TestCase):
    def test_master_is_rule_of_thirds_lowercase_b(self):
        raw = __import__("base64").b64decode("".join(inst.B64.read_text().split()))
        im = Image.open(BytesIO(raw)).convert("RGB")
        self.assertEqual(im.size, (512, 512))
        self.assertFalse(im.info.get("exif"))
        # Corners are pitch-black (the letter is not full-bleed or centered).
        for xy in ((0, 0), (511, 0), (0, 511), (511, 511), (256, 256)):
            self.assertEqual(im.getpixel(xy), (0, 0, 0), xy)
        st = _ink_stats(im)
        self.assertIsNotNone(st)
        # Optical center on the bottom-right rule-of-thirds intersection.
        self.assertAlmostEqual(st["cx"], 2 / 3, delta=0.025)
        self.assertAlmostEqual(st["cy"], 2 / 3, delta=0.025)
        self.assertGreaterEqual(st["gh"], 0.27)
        self.assertLessEqual(st["gh"], 0.34)
        # Letter lives in the bottom-right third (bbox starts past the midline).
        self.assertGreater(st["bbox"][0], 200)
        self.assertGreater(st["bbox"][1], 180)

    def test_share_logo_matches_master_composition(self):
        inst.install()
        im = Image.open(inst.IMG / "share-logo-1200.png").convert("RGB")
        self.assertEqual(im.size, (1200, 1200))
        self.assertEqual(im.getpixel((0, 0)), (0, 0, 0))
        self.assertEqual(im.getpixel((600, 600)), (0, 0, 0))
        st = _ink_stats(im)
        self.assertAlmostEqual(st["cx"], 2 / 3, delta=0.02)
        self.assertAlmostEqual(st["cy"], 2 / 3, delta=0.02)
        self.assertGreaterEqual(st["gh"], 0.27)
        self.assertLessEqual(st["gh"], 0.33)

    def test_icon_and_og_endpoints_are_valid(self):
        inst.install()
        cases = [
            (static_files.handle_get, "/favicon.ico", "image/x-icon", b"\x00\x00\x01\x00"),
            (static_files.handle_get, "/favicon.svg", "image/svg+xml", b"<svg"),
            (static_files.handle_get, "/img/favicon.svg", "image/svg+xml", b"<svg"),
            (static_files.handle_get, "/safari-pinned-tab.svg", "image/svg+xml", b"<svg"),
            (static_files.handle_get, "/bimi/logo.svg", "image/svg+xml", b"<svg"),
            (static_files.handle_get, "/img/share-logo-1200.png", "image/png", b"\x89PNG"),
            (static_files.handle_get, "/img/share-logo-1200-yellow.png", "image/png", b"\x89PNG"),
            (static_files.handle_get, "/img/share-logo-1200-orange.png", "image/png", b"\x89PNG"),
            (static_files.handle_get, "/img/share-logo-1200-red.png", "image/png", b"\x89PNG"),
            (pwa.handle_get, "/apple-touch-icon.png", "image/png", b"\x89PNG"),
            (pwa.handle_get, "/icons/icon-16.png", "image/png", b"\x89PNG"),
            (pwa.handle_get, "/icons/icon-32.png", "image/png", b"\x89PNG"),
            (pwa.handle_get, "/icons/icon-192.png", "image/png", b"\x89PNG"),
            (pwa.handle_get, "/icons/icon-512.png", "image/png", b"\x89PNG"),
            (pwa.handle_get, "/icons/icon-maskable-512.png", "image/png", b"\x89PNG"),
            (pwa.handle_get, "/manifest.webmanifest", "application/manifest+json", b"{"),
        ]
        for handler, path, ct, magic in cases:
            code, body, got_ct = handler(path, {})
            self.assertEqual(code, 200, path)
            self.assertEqual(got_ct, ct, path)
            self.assertTrue(body.startswith(magic) or magic in body[:200], path)
            if ct == "image/png":
                im = Image.open(BytesIO(body))
                self.assertGreaterEqual(im.size[0], 16, path)
                if path.endswith("icon-512.png") or path.endswith("apple-touch-icon.png"):
                    # Center must be black: the old serif B and BN-meter logos were centered.
                    rgb = im.convert("RGB")
                    cx, cy = im.size[0] // 2, im.size[1] // 2
                    self.assertEqual(rgb.getpixel((cx, cy)), (0, 0, 0), path)

        # Manifest cache-busts the new mark.
        man = pwa.handle_get("/manifest.webmanifest", {})[1].decode()
        self.assertIn("?v=b2", man)
        self.assertNotIn("?v=5", man)

    def test_favicon_svg_is_vector_lowercase_b_on_black(self):
        code, body, ct = static_files.handle_get("/img/favicon.svg", {})
        self.assertEqual((code, ct), (200, "image/svg+xml"))
        svg = body.decode()
        self.assertIn('fill="#000000"', svg)
        self.assertIn('fill="#ffffff"', svg)
        self.assertIn("<path", svg)
        self.assertNotIn("<image", svg)  # old favicon embedded a raster BN/serif mark


if __name__ == "__main__":
    unittest.main()
