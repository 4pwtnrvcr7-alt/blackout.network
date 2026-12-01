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

class Honesty(unittest.TestCase):
    def test_contradiction_checker_drops_off_target_pins(self):
        # headline names one country/state, the pin sits in another
        self.assertFalse(heat3.honest(4.71, -74.07, "exact", "city", "Bogotá, Colombia", "Paraguay's Senate impeaches President Santiago Peña", "CO"))
        self.assertFalse(heat3.honest(55.75, 37.62, "exact", "city", "Moscow, Russia", "White House says Russia struck Kyiv", "RU"))
        self.assertFalse(heat3.honest(-14.2, -51.9, "approx", "country", "Brazil", "Forest fire in Australia (green alert)", "BR"))
        self.assertFalse(heat3.honest(32.4, -94.3, "exact", "county", "Ward County, Texas, United States", "Explosion in Ward, Ala.", "US"))
        self.assertTrue(heat3.honest(50.45, 30.52, "exact", "city", "Kyiv, Ukraine", "White House says Russia struck Kyiv", "UA"))
        self.assertTrue(heat3.honest(40.71, -74.0, "exact", "city", "New York, New York, United States", "Fire in New York City", "US"))
        # convert() must also drop them
        COLS = ["id", "lat", "lon", "rank", "cat", "t", "title", "place", "prec", "watch", "src", "url", "cc", "fam", "tier", "how", "rid", "arch", "fs"]
        def row(i, lat, lon, place, title, cc, tier="exact", prec="city"):
            return [i, lat, lon, 5, "war/conflict", "2026-12-01T12:00:00Z", title, place, prec, 1, "Src", "https://e.x/a", cc, 1, tier, "geo", "", 1, "2026-12-01T12:00:00Z"]
        body = {"cols": COLS, "coverage": {"total": 3}, "rows": [
            row("ok", 50.45, 30.52, "Kyiv, Ukraine", "White House says Russia struck Kyiv", "UA"),
            row("bad", 55.75, 37.62, "Moscow, Russia", "White House says Russia struck Kyiv", "RU"),
            row("bad2", 4.71, -74.07, "Bogotá, Colombia", "Paraguay's Senate impeaches President Santiago Peña", "CO"),
        ]}
        out = heat3.convert(body)
        self.assertEqual([r[0] for r in out["rows"]], ["ok"])

class Page(unittest.TestCase):
    def test_follow_toggle_and_lights_default(self):
        import signal_map
        html = heat3.page({})
        self.assertIn('id="m3_follow"', html)
        m = re.search(r'id="m3_follow"[^>]*>', html).group(0)
        self.assertIn('aria-checked="false"', m)
        self.assertRegex(html, r'data-v="lights" aria-pressed="false"')
        self.assertRegex(html, r'data-v="sun" aria-pressed="false"')
        self.assertRegex(html, r'data-v="24h" aria-pressed="true"')
        self.assertIn('data-v="1h"', html)
        self.assertIn('data-v="6h"', html)
        self.assertIn('id="m3_north"', html)
        js = open(os.path.join(APP, "signal_map_static", "map3.js")).read()
        self.assertIn("lights: false, follow: false", js)
        self.assertIn('time: "24h"', js)
        self.assertIn("sun: false, northLock: false", js)
        self.assertIn("openCard([o], 0)", js)
        self.assertIn("bnCritTest", js)
        self.assertIn("paintSun", js)


class LiveSelfHttp(unittest.TestCase):
    """On live main, heat3_hist must never HTTP-request https://blackout.network (this same site)."""
    def test_live_site_refuses_self_http_even_when_hist_flag_is_on(self):
        import urllib.request
        keys = ("BN_MAP3_HIST", "BN_PREVIEW_TOKEN", "RENDER_EXTERNAL_HOSTNAME", "BN_PUBLIC_HOST", "BN_SITE_HOST")
        prev = {k: os.environ.get(k) for k in keys}
        os.environ["BN_MAP3_HIST"] = "1"
        for k in keys:
            if k != "BN_MAP3_HIST": os.environ.pop(k, None)
        calls = []
        real = urllib.request.urlopen
        def boom(*a, **k):
            calls.append(1)
            raise AssertionError("self-HTTP was attempted")
        urllib.request.urlopen = boom
        try:
            self.assertTrue(H.on())
            self.assertTrue(H.self_src())
            self.assertFalse(H.start())
            with self.assertRaises(RuntimeError):
                H._get("/api/signal/heat")
            self.assertEqual(calls, [])
            self.assertIsNone(heat3._hist())
        finally:
            urllib.request.urlopen = real
            for k, v in prev.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v

    def test_preview_may_read_the_live_site(self):
        keys = ("BN_PREVIEW_TOKEN", "RENDER_EXTERNAL_HOSTNAME", "BN_PUBLIC_HOST", "BN_SITE_HOST")
        prev = {k: os.environ.get(k) for k in keys}
        os.environ["BN_PREVIEW_TOKEN"] = "preview-test-only"
        for k in keys:
            if k != "BN_PREVIEW_TOKEN": os.environ.pop(k, None)
        try:
            self.assertFalse(H.self_src("https://blackout.network"))
            self.assertTrue(H.self_src("http://localhost"))
            self.assertTrue(H.self_src("https://127.0.0.1"))
        finally:
            for k, v in prev.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v

    def test_matching_render_hostname_is_self(self):
        keys = ("BN_PREVIEW_TOKEN", "RENDER_EXTERNAL_HOSTNAME")
        prev = {k: os.environ.get(k) for k in keys}
        os.environ["BN_PREVIEW_TOKEN"] = "preview-test-only"
        os.environ["RENDER_EXTERNAL_HOSTNAME"] = "blackout.network"
        try:
            self.assertTrue(H.self_src("https://blackout.network"))
        finally:
            for k, v in prev.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v


if __name__ == "__main__":
    unittest.main()
