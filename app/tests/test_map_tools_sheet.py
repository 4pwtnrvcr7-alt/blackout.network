"""Dec 4 2026 (Matt t489u): the frosted single-column /map controls: assets are served and cache-busted, and the window.bnTools hook (for the globe worker's Stars / Atmosphere toggles) exists."""
import os, re, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import heat3, signal_map

HERE = os.path.dirname(__file__)
ST = os.path.join(HERE, "..", "signal_map_static")
CSS = open(os.path.join(ST, "map3_tools.css"), encoding="utf-8").read()
JS = open(os.path.join(ST, "map3_tools.js"), encoding="utf-8").read()
M3JS = open(os.path.join(ST, "map3.js"), encoding="utf-8").read()


class ToolsAssets(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.h = heat3.page({})

    def test_page_links_the_css_js_and_defines_the_hook_stub_first(self):
        h = self.h
        self.assertTrue(re.search(r"/api/signal/map3_tools\.css\?v=[^\"&]+&b=t\d+", h)); self.assertTrue(re.search(r"/api/signal/map3_tools\.js\?v=[^\"&]+&b=t\d+", h))
        self.assertLess(h.index("window.bnTools=window.bnTools||"), h.index("map3_tools.js"))     # other scripts can call bnTools.add at any point
        self.assertLess(h.index("map3.css"), h.index("map3_tools.css"))                           # the column styles win over the old ones

    def test_assets_are_in_the_static_allowlist(self):
        src = open(os.path.join(HERE, "..", "signal_map.py"), encoding="utf-8").read()
        self.assertIn('"map3_tools.css": "text/css"', src); self.assertIn('"map3_tools.js": "application/javascript"', src)
        self.assertTrue(os.path.isfile(os.path.join(ST, "map3_tools.css"))); self.assertTrue(os.path.isfile(os.path.join(ST, "map3_tools.js")))

    def test_css_is_a_frosted_column(self):
        for k in ("backdrop-filter:blur(", "border-radius:9999px", "--m3-bw:44px", ".m3-sheet", "html.m3-ui-off", "m3-cardon", "#m3_cap3{display:none}"): self.assertIn(k, CSS)

    def test_hook_api(self):
        for k in ("add: function", "remove: function", "get: function", "set: function", "open:", "close:", "toggle", "persist", "before", "bn_tool_", "m3_tool_"): self.assertIn(k, JS)
        self.assertIn("W.bnTools.q", JS)

    def test_map3_js_is_not_touched_by_the_column(self):
        self.assertNotIn("bnTools", M3JS)

    def test_sheet_buttons_keep_their_ids_for_map3_js(self):
        for i in ("m3_stat", "bnm_ref", "m3_hideall", "m3_keybtn", "m3_soundb", "m3_spin", "m3_lblb", "m3_toolsb", "m3_tgrid", "m3_tools"): self.assertIn('id="%s"' % i, self.h)


if __name__ == "__main__": unittest.main()


class HeadlineAndLegend(unittest.TestCase):
    def test_display_headline_drops_usa_and_state_code(self):
        f = heat3.display_headline
        self.assertEqual(f("Severe Thunderstorm Warning for 3 counties in Southwest Louisiana, USA, LA until 3:00AM CST"), "Severe Thunderstorm Warning for 3 counties in Southwest Louisiana until 3:00AM CST")
        self.assertEqual(f("Flood Warning for 6 counties in Northeast Louisiana, USA, MS until 9:15PM CST"), "Flood Warning for 6 counties in Northeast Louisiana until 9:15PM CST")
        self.assertEqual(f("ATM theft in Mandeville, LA, USA"), "ATM theft in Mandeville, LA")
        self.assertEqual(f("Flood in Paris, France"), "Flood in Paris, France")
        self.assertEqual(f("M 2.8 - 27 km NW of Ocotillo, CA"), "M 2.8 - 27 km NW of Ocotillo, CA")
        self.assertEqual(f(""), "")

    def test_scrub_applies_it_to_the_served_rows(self):
        body = {"cols": heat3.COLS, "rows": [["i1", 1, 2, 5, "weather", "na", "t", "Warning in Southwest Louisiana, USA, LA until 3AM", "Southwest Louisiana, USA", "NWS", "", "city", "t", ""]]}
        out = heat3._hq_scrub(body)
        self.assertEqual(out["rows"][0][7], "Warning in Southwest Louisiana until 3AM"); self.assertEqual(out["rows"][0][8], "Southwest Louisiana, USA")
        self.assertIn("Louisiana, USA, LA", body["rows"][0][7])      # the input is not mutated

    def test_sun_legend_goes_into_the_key_panel_and_card_has_room(self):
        self.assertIn("m3_sunkey", JS); self.assertIn("m3_key", JS)
        self.assertIn("body>.m3-sunkey{display:none!important}", CSS)
        self.assertIn("var(--m3-bw) + 28px", CSS); self.assertIn("var(--m3-top) + 14px", CSS)
