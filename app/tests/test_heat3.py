"""Heat Map v3 (Dec 1 2026, Matt t161u). Run: cd app && python3 -m unittest tests.test_heat3 -v"""
import os, re, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import heat3, signal_map

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COLS = ["id", "lat", "lon", "rank", "cat", "t", "title", "place", "prec", "watch", "src", "url", "cc", "fam", "tier", "how", "rid", "arch", "fs"]

def row(i, lat, lon, place, tier="exact", prec="city", title="Fire in town", cat="natural disaster", rank=5):
    return [i, lat, lon, rank, cat, "2026-12-01T12:00:00Z", title, place, prec, 1, "Src", "https://e.x/a", "US", 1, tier, "geo", "", 1, "2026-12-01T12:00:00Z"]

class StrictLocation(unittest.TestCase):
    def test_rules(self):
        self.assertTrue(heat3.located(40.7, -74.0, "exact", "city", "New York, New York, United States"))
        self.assertTrue(heat3.located(48.4, 31.2, "approx", "country", "Ukraine"))
        for args in [(0, 0, "exact", "city", "Somewhere"), (None, None, "global", "", ""), (10, 10, "region", "region", "Middle East"),
                     (10, 10, "exact", "city", "Global"), (10, 10, "exact", "city", "Worldwide"), (10, 10, "exact", "city", " International "),
                     (10, 10, "exact", "city", "Earth"), (10, 10, "exact", "city", ""), (95, 10, "exact", "city", "X"), (float("nan"), 1, "exact", "city", "X")]:
            self.assertFalse(heat3.located(*args), args)
        self.assertFalse(heat3.located(41.5, -99.8, "exact", "state", "Nebraska, United States", "Man arrested in NE Portland park"))
        self.assertTrue(heat3.located(41.5, -99.8, "exact", "state", "Nebraska, United States", "Blizzard hits NE Nebraska"))
        self.assertFalse(heat3.located(39.8, -98.6, "approx", "country", "Caddo Parish, United States"))

    def test_convert_counts_and_columns(self):
        body = {"generated": "2026-12-01T12:00:00Z", "cols": COLS, "coverage": {"total": 6},
                "rows": [row("a", 40.71, -74.0, "New York, New York, United States"), row("b", 0, 0, "Null"), row("c", None, None, "", tier="global"),
                         row("d", 31.5, 34.4, "Gaza", title="Strike in Gaza", cat="war/conflict", rank=8), row("e", 12, 13, "Global")]}
        out = heat3.convert(body)
        self.assertEqual(out["cols"], heat3.COLS)
        ids = [r[0] for r in out["rows"]]
        self.assertEqual(ids, ["a", "d"])
        self.assertEqual(out["counts"], {"wire_total": 6, "mapped": 2, "excluded_no_location": 4})
        ix = {c: i for i, c in enumerate(out["cols"])}
        d = out["rows"][1]
        self.assertEqual(d[ix["k"]], "conflict"); self.assertEqual(d[ix["g"]], "me"); self.assertEqual(d[ix["r"]], 8)
        self.assertEqual(out["rows"][0][ix["g"]], "na")
        for r in out["rows"]:
            self.assertFalse(abs(r[ix["lat"]]) < 0.01 and abs(r[ix["lon"]]) < 0.01)


    def test_convert_keeps_full_headline(self):
        # Matt t445u: /api/signal/map3 must send the entire headline, not a 220-character slice.
        long = ("US Army courts data center developers to keep military bases powered "
                "in potential grid outages after a coastal storm plus additional context. " * 2)
        self.assertGreater(len(long), 220)
        body = {"generated": "2026-12-01T12:00:00Z", "cols": COLS, "coverage": {"total": 1},
                "rows": [row("z", 40.71, -74.0, "New York, New York, United States", title=long)]}
        out = heat3.convert(body)
        ix = {c: i for i, c in enumerate(out["cols"])}
        self.assertEqual(out["rows"][0][ix["h"]], long)
        self.assertIn("additional context", out["rows"][0][ix["h"]])

class Page(unittest.TestCase):
    def test_page_and_routes(self):
        with mock.patch.dict(os.environ, {"BN_MAP3": "1"}):
            code, body, ctype = signal_map.handle_get("/map", {})
        self.assertEqual((code, ctype), (200, "text/html"))
        self.assertIn('id="m3_map"', body)
        self.assertEqual(len(re.findall(r'class="m3-c[^"]*" data-k=', body)), 20)
        self.assertEqual(len(re.findall(r'class="m3-c" data-g=', body)), 9)
        for lab in ("War &amp; conflict", "Quakes &amp; volcanoes", "UFO / UAP", "Religion", "Oceans &amp; poles", "Global"):
            self.assertIn(lab, body)
        for v in ('data-v="10"', 'data-v="25"', 'data-v="50"', 'data-v="100"', 'data-v="1h"', 'data-v="6h"', 'data-v="24h"', 'data-v="7d"', 'data-v="30d"', 'data-v="all"', 'data-v="today"', 'data-p="7"', 'id="m3_q"', 'id="m3_loc"', 'id="m3_clear"', 'id="m3_north"'):
            self.assertIn(v, body)
        self.assertIn('id="bnm_ref"', body)
        self.assertIn("/api/signal/map3.js?v=", body)
        self.assertIn('id="m3_hideall"', body)
        self.assertIn('id="m3_showall"', body)
        self.assertIn("Show all", body)
        self.assertIn('class="m3-b m3-cb m3-hideall"', body)
        self.assertIn('class="m3-pill m3-showall"', body)
        self.assertIn('aria-pressed="false"', body)
        self.assertIn("bn_map_hide_all", body)
        self.assertNotRegex(body, "[\U0001F300-\U0001FAFF]")
        with mock.patch.dict(os.environ, {"BN_MAP3": "0"}):
            _, body2, _ = signal_map.handle_get("/map", {})
        self.assertIn('id="bnm_map"', body2)
        _, b3, _ = signal_map.handle_get("/map", {"v2": ["1"]})
        self.assertIn('id="bnm_map"', b3)

    def test_static(self):
        for n in ("map3.js", "map3.css"):
            code, b, ct = signal_map.handle_get("/api/signal/" + n, {})
            self.assertEqual(code, 200); self.assertGreater(len(b), 1000)
        code, b, ct = signal_map.handle_get("/api/signal/bm2048.webp", {})
        self.assertEqual((code, ct), (200, "image/webp")); self.assertEqual(b[:4], b"RIFF")
        js = open(os.path.join(APP, "signal_map_static", "map3.js")).read()
        self.assertIn('projection: { type: "globe" }', js)
        self.assertIn('id: "rip", type: "circle"', js)      # ripples are a native map layer, not an overlay canvas
        # getContext("2d") is only used to paint the optional Day/Night terminator texture (a map image source), not a pin overlay
        self.assertIn("function paintSun", js)
        self.assertLess(js.count('getContext("2d")'), 3)   # + the loader dot-matrix canvas (t423u)
        self.assertIn("function setUiOff", js)
        self.assertIn("function hideAllBtns", js)
        self.assertIn("bn_map_hide_all", js)
        self.assertIn("localStorage.setItem(UI_LS", js)
        css = open(os.path.join(APP, "signal_map_static", "map3.css")).read()
        self.assertIn("m3-ui-off", css)
        self.assertIn("m3-showall", css)
        self.assertIn("border-radius:9999px", css)
        self.assertNotRegex(re.sub(r"/\*.*?\*/", "", css.lower(), flags=re.S), r"#ff[cd][0-9a-f]00|yellow|gold")

    def test_map_title_css_wraps_instead_of_clamping(self):
        # Matt t445u: every story preview headline on /map (card, collapsed accordion, hover tip) shows the full title.
        css = open(os.path.join(APP, "signal_map_static", "map3.css"), encoding="utf-8").read()
        bodies = []
        for raw in css.split("}"):
            head, _, body = raw.strip().partition("{")
            sel = head.strip()
            if re.search(r"\.m3-h\b", sel) or sel == ".m3-tip b":
                bodies.append(body)
        self.assertTrue(bodies, "missing .m3-h / tooltip headline rules")
        joined = "\n".join(bodies)
        self.assertNotIn("-webkit-line-clamp", joined)
        self.assertNotIn("text-overflow:ellipsis", joined)
        self.assertNotIn("white-space:nowrap", joined)
        self.assertIn("overflow:visible", joined)
        self.assertIn("overflow-wrap:anywhere", joined)
        self.assertIn("white-space:normal", joined)
        _, html, _ = signal_map.handle_get("/map", {})
        self.assertIn("b=t599", html)
        js = open(os.path.join(APP, "signal_map_static", "map3.js"), encoding="utf-8").read()
        self.assertIn('\'<h2 class="m3-h">\' + esc(o.h) + "</h2>"', js)
        self.assertIn('"<b>" + esc(o.h)', js)
        # Previews must not ellipsize the headline. xIntent may still slice tweet text to 240.
        self.assertNotIn("esc(o.h).slice", js)

if __name__ == "__main__":
    unittest.main()
