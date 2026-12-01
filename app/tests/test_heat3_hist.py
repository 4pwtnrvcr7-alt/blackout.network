"""Heat Map v3 historical backfill + the Dec 1 tweaks (Matt t168u). Run: cd app && python3 -m unittest tests.test_heat3_hist -v"""
import os, re, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("BN_MAP3_HIST", "1")
import heat3, heat3_hist as H

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def tl(i, lat, lon, loc, a=1, r=5, t="2020-01-01T00:00:00Z", h="M 5.5 - 17 km WNW of Jiangyou, China"):
    return {"id": i, "t": t, "h": h, "s": "sum", "k": "quake", "g": "as", "r": r, "loc": loc, "lat": lat, "lon": lon, "a": a, "src": ["USGS"], "l": [{"s": "USGS", "u": "https://e.x/1"}], "fs": t}

class Backfill(unittest.TestCase):
    def test_rows_follow_the_same_location_rules(self):
        self.assertIsNotNone(H.row_from_tl(tl("a", 31.85, 104.55, "17 km WNW of Jiangyou, China")))
        for it in [tl("b", 0, 0, "Nowhere"), tl("c", None, None, "China"), tl("d", 10, 10, "Global"), tl("e", 10, 10, ""), tl("f", 10, 10, "IR"),
                   tl("g", 10, 10, "Worldwide")]:
            self.assertIsNone(H.row_from_tl(it), it["id"])

    def test_country_centre_labeled_as_a_smaller_place_is_dropped(self):
        import json
        d = json.load(open(os.path.join(APP, "heatmap_data", "countries.json")))
        lat, lon = d["US"]["label"]
        self.assertTrue(H.centre_mismatch(lat, lon, "Caddo Parish, United States"))
        self.assertFalse(H.centre_mismatch(lat, lon, "United States"))
        self.assertIsNone(H.row_from_tl(tl("h", lat, lon, "Harris County, Texas")))

    def test_row_shape(self):
        r = H.row_from_tl(tl("a", 31.85, 104.55, "17 km WNW of Jiangyou, China"))
        self.assertEqual(len(r), len(heat3.COLS))

    def test_merge_local_wins_and_splits_by_age(self):
        ix = {c: i for i, c in enumerate(heat3.COLS)}
        from datetime import datetime, timezone, timedelta
        now = datetime.now(timezone.utc); iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
        def mk(i, t, h): return [i, 40.0, -74.0, 5, "crime", "na", t, h, "New York, United States", "S", "u", "city", t, "s"]
        local = {"cols": heat3.COLS, "rows": [mk("L1", iso(now), "Local headline")], "counts": {"wire_total": 3, "mapped": 1, "excluded_no_location": 2}}
        with H._LK:
            H._S["recent"] = {"L1": mk("L1", iso(now), "Dup by id"), "R2": mk("R2", iso(now - timedelta(days=2)), "Recent one"),
                              "R3": mk("R3", iso(now - timedelta(days=1)), "Local headline!")}
            H._S["old"] = {"O1": mk("O1", iso(now - timedelta(days=400)), "Old one")}
            H._S["total"] = 50
        main, older = H.merge(local, now)
        self.assertEqual(sorted(r[0] for r in main["rows"]), ["L1", "R2"])
        self.assertEqual([r[0] for r in older], ["O1"])
        self.assertEqual(main["counts"]["mapped"], 2)
        self.assertGreaterEqual(main["counts"]["wire_total"], 2)

    def test_off_means_off(self):
        old = os.environ.get("BN_MAP3_HIST")
        os.environ["BN_MAP3_HIST"] = "0"
        try: self.assertFalse(H.on()); self.assertFalse(H.start())
        finally: os.environ["BN_MAP3_HIST"] = old

class Page(unittest.TestCase):
    def test_follow_toggle_and_lights_default(self):
        import signal_map
        html = heat3.page({})
        self.assertIn('id="m3_follow"', html)
        m = re.search(r'id="m3_follow"[^>]*>', html).group(0)
        self.assertIn('aria-checked="false"', m)
        self.assertRegex(html, r'data-v="lights" aria-pressed="false"')
        js = open(os.path.join(APP, "signal_map_static", "map3.js")).read()
        self.assertIn("lights: false, follow: false", js)

if __name__ == "__main__":
    unittest.main()
