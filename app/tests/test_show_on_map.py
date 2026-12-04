"""Dec 4 2026 (Matt t545u): Show on map on /wire cards and /wire/<id> when the story has coordinates or a resolved Where."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Helpers(unittest.TestCase):
    def test_href_matches_x7_deep_link(self):
        import story_v4 as S
        import wire_timeline as WT
        import x7_poster as X
        cid = "h-83db4b5fb8d9b4"
        href = S.map_story_href(cid)
        self.assertEqual(href, "/map?story=h-83db4b5fb8d9b4&s=x")
        self.assertEqual(WT._map_href(cid), href)
        self.assertEqual(X.map_link({"site": "https://blackout.network"}, cid), "https://blackout.network" + href)

    def test_has_map_location(self):
        import story_v4 as S
        import wire_timeline as WT
        self.assertTrue(S.has_map_location(43.1566, -77.6088, ""))
        self.assertTrue(S.has_map_location(None, None, "Rochester, NY, USA"))
        self.assertFalse(S.has_map_location(None, None, ""))
        self.assertFalse(S.has_map_location(None, None, "Not listed"))
        self.assertFalse(S.has_map_location(0, 0, ""))
        self.assertFalse(S.has_map_location("x", "y", ""))
        self.assertTrue(WT._has_map_loc({"lat": 43.15, "lon": -77.6, "loc": ""}))
        self.assertTrue(WT._has_map_loc({"lat": None, "lon": None, "loc": "Tulsa, OK, USA"}))
        self.assertFalse(WT._has_map_loc({"lat": None, "lon": None, "loc": "Not listed"}))
        self.assertFalse(WT._has_map_loc({"lat": None, "lon": None, "loc": ""}))


class WireCard(unittest.TestCase):
    def test_drawer_uses_ml_and_outlined_pill(self):
        app = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        js = open(os.path.join(app, "wire_timeline_static", "app.js"), encoding="utf-8").read()
        css = open(os.path.join(app, "wire_v2_static", "wire2.css"), encoding="utf-8").read()
        self.assertIn("var mapBtn=it.ml?", js)
        self.assertIn("Show on map", js)
        self.assertIn("esc(it.ml)", js)
        self.assertIn("class=\"w2-btn tl-go\"", js)
        self.assertIn("'+go+mapBtn+xshare+", js)
        tl = open(os.path.join(app, "wire_timeline.py"), encoding="utf-8").read()
        self.assertIn("/map?story=", tl)
        self.assertIn("d[\"ml\"]", tl)
        # same outlined full-pill style as Full story / Post on X
        block = css[css.find(".w2-btn{display:inline-flex"):css.find(".w2-btn{display:inline-flex")+600]
        self.assertIn("border-radius:9999px", css)
        self.assertIn("text-transform:uppercase", block)
        self.assertIn("border:1px solid #fff", block)
        self.assertIn("background:transparent", block)
        self.assertIn('href="/wire/', js)
        self.assertIn(">Post on X</a>", js)


if __name__ == "__main__":
    unittest.main()
