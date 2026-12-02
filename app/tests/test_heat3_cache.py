"""Heat Map v3 shared last-good cache (Dec 1 2026, Matt t180u): a cold or degraded build never serves 0 pins."""
import os, sys, json, time, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import heat3_cache as C

def body(n, source="wire"):
    return {"source": source, "cols": ["id", "lat", "lon", "t"], "rows": [["i%d" % i, 1.0, 2.0, "2026-12-01T00:00:00Z"] for i in range(n)]}

class Cache(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); C.PATH = os.path.join(self.d, "bn_map3_cache.json")
        C._G.update({"body": None, "at": 0.0, "wrote": 0.0, "file_mtime": 0.0})

    def test_good_body_is_kept_and_written_atomically(self):
        b, deg = C.settle(body(400))
        self.assertFalse(deg); self.assertEqual(len(b["rows"]), 400)
        self.assertTrue(os.path.exists(C.PATH))
        self.assertEqual([f for f in os.listdir(self.d) if f.endswith(".tmp")], [])
        self.assertEqual(len(json.load(open(C.PATH))["body"]["rows"]), 400)

    def test_fallback_never_replaces_good(self):
        C.settle(body(400))
        b, deg = C.settle(body(210, "heatmap"))
        self.assertTrue(deg); self.assertEqual(len(b["rows"]), 400)

    def test_half_hydrated_db_never_replaces_good(self):
        C.settle(body(1000))
        b, deg = C.settle(body(300))
        self.assertTrue(deg); self.assertEqual(len(b["rows"]), 1000)

    def test_normal_dip_is_accepted(self):
        C.settle(body(1000))
        b, deg = C.settle(body(800))
        self.assertFalse(deg); self.assertEqual(len(b["rows"]), 800)

    def test_cold_worker_reads_the_shared_file(self):
        C.settle(body(500))
        C._G.update({"body": None, "at": 0.0, "wrote": 0.0, "file_mtime": 0.0})      # a second worker: empty memory, same file
        b = C.cold()
        self.assertIsNotNone(b); self.assertEqual(len(b["rows"]), 500)

    def test_other_workers_newer_file_wins(self):
        C.settle(body(500))
        time.sleep(0.05)
        C._G["wrote"] = 0.0
        other = {"saved": time.time(), "body": body(700)}
        with open(C.PATH, "w") as f: json.dump(other, f)
        os.utime(C.PATH, (time.time() + 5, time.time() + 5))
        self.assertEqual(len(C.load()["rows"]), 700)

    def test_corrupt_or_old_file_is_ignored(self):
        open(C.PATH, "w").write("{not json")
        self.assertIsNone(C.cold())
        json.dump({"saved": time.time() - 7 * 3600, "body": body(500)}, open(C.PATH, "w"))
        self.assertIsNone(C.cold())

    def test_nothing_good_serves_degraded_marked(self):
        b, deg = C.settle(body(210, "heatmap"))
        self.assertTrue(deg); self.assertEqual(len(b["rows"]), 210)

    def test_kill_switch(self):
        os.environ["BN_MAP3_CACHE"] = "0"
        try:
            C.settle(body(400)); b, deg = C.settle(body(10, "points"))
            self.assertFalse(deg); self.assertEqual(len(b["rows"]), 10); self.assertIsNone(C.cold())
        finally: os.environ.pop("BN_MAP3_CACHE")

class Seed(unittest.TestCase):
    def setUp(self): C.SEED.update({"cols": None, "rows": None, "at": 0.0, "ver": 0})
    def v(self, ids): return {"cols": ["id", "t"], "rows": [[i, "2026-12-01T00:00:00Z"] for i in ids], "counts": {}}
    def test_new_instance_serves_the_seed_plus_its_own_newer_rows(self):
        C.seed_set(["id", "t"], [["s%d" % i, "x"] for i in range(2000)])
        out = C.merge_seed(self.v(["s1", "new1", "new2"]), ["id", "t"])
        self.assertTrue(out["seeded"]); self.assertEqual(len(out["rows"]), 2002)
        self.assertEqual([r for r in out["rows"] if r[0] == "s1"][0][1], "x")      # the seed's finished row wins for a shared id
    def test_healthy_instance_ignores_the_seed(self):
        C.seed_set(["id", "t"], [["s%d" % i, "x"] for i in range(2000)])
        out = C.merge_seed(self.v(["a%d" % i for i in range(1500)]), ["id", "t"])
        self.assertNotIn("seeded", out)
    def test_no_seed_no_change_and_never_in_tests(self):
        v = self.v(["a"]); self.assertIs(C.merge_seed(v, ["id", "t"]), v); self.assertFalse(C.start_seed())
    def test_payload_serves_the_seed_while_the_local_wire_is_empty(self):
        import heat3, signal_map
        cols = heat3.COLS; now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        mk = lambda i: [("s%d" % i), 10.0, 20.0, 5, "conflict", "x", "gl", now, "Kyiv, Ukraine", "src", "http://u", "city", now, ""]
        C.seed_set(cols, [mk(i) for i in range(1500)])
        small = {"source": "wire", "cols": ["id", "lat", "lon", "rank", "cat", "t", "title", "place", "prec", "watch", "src", "url", "cc", "fam"], "rows": []}
        orig = signal_map.heat_payload; signal_map.heat_payload = lambda force=False: small
        try:
            out = heat3.payload({"win": ["24h"]})
            self.assertEqual(len(out["rows"]), 1500); self.assertFalse(out["counts"]["warming"])
        finally:
            signal_map.heat_payload = orig; C.SEED.update({"cols": None, "rows": None, "at": 0.0, "ver": 0})
    def test_seed_endpoint_refuses_when_not_built(self):
        import heat3, signal_map
        small = {"source": "wire", "cols": ["id", "lat", "lon", "rank", "cat", "t", "title", "place", "prec", "watch", "src", "url", "cc", "fam"], "rows": []}
        orig = signal_map.heat_payload; signal_map.heat_payload = lambda force=False: small
        try:
            self.assertEqual(heat3.payload({"seed": ["1"]}).get("seed"), 0)
        finally: signal_map.heat_payload = orig

class Wired(unittest.TestCase):
    """signal_map.heat_payload with the cache wired in: a failed or half-hydrated rebuild never turns into an empty map."""
    def setUp(self):
        self.d = tempfile.mkdtemp(); C.PATH = os.path.join(self.d, "bn_map3_cache.json")
        C._G.update({"body": None, "at": 0.0, "wrote": 0.0, "file_mtime": 0.0})
        import signal_map as SM; self.SM = SM
        SM._HEAT.update({"t": 0.0, "v": None}); self.orig = SM._heat_build
    def tearDown(self): self.SM._heat_build = self.orig; self.SM._HEAT.update({"t": 0.0, "v": None})
    def test_degraded_rebuild_keeps_serving_the_good_body(self):
        seq = [body(600), body(210, "heatmap"), body(5, "points")]
        self.SM._heat_build = lambda: seq.pop(0)
        self.assertEqual(len(self.SM.heat_payload()["rows"]), 600)
        for _ in range(2):
            self.SM._heat_rebuild()
            self.assertEqual(len(self.SM._HEAT["v"]["rows"]), 600)
        self.assertTrue(self.SM._HEAT["deg"]); self.assertLess(time.time() - self.SM._HEAT["t"], 60)
    def test_cold_process_serves_the_shared_file_at_once(self):
        C.settle(body(700))
        self.SM._HEAT.update({"t": 0.0, "v": None}); C._G.update({"body": None, "at": 0.0, "wrote": 0.0, "file_mtime": 0.0})
        self.SM._heat_build = lambda: body(701)
        self.assertEqual(len(self.SM.heat_payload()["rows"]), 700)
        import threading
        for t in threading.enumerate():
            if t.name == "heat_rebuild": t.join(3)       # the background rebuild finishes before the next test swaps _heat_build

class Client(unittest.TestCase):
    """Source checks on map3.js: Types preload, warming, Day/Night."""
    @classmethod
    def setUpClass(cls):
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cls.js = open(os.path.join(base, "signal_map_static", "map3.js")).read()
        cls.py = open(os.path.join(base, "heat3.py")).read()
    def test_types_painted_in_html_and_preloaded(self):
        self.assertIn("_page_counts", self.py); self.assertIn('rel="preload" as="fetch" href="/api/signal/map3?win=24h"', self.py)
        self.assertIn("m3-allon", self.py); self.assertIn("preloadAll", self.js); self.assertIn("snapLoad", self.js)
    def test_warming_never_shows_false_zero(self):
        self.assertIn('warming ? "…" : "0"', self.js); self.assertIn("Warming up the live Wire", self.js)
    def test_key_button_matches_the_rendered_pins(self):
        for k in ('id="m3_keybtn" aria-expanded="false"', 'class="m3-kc c2"', "Red ring", "Hollow ring", "Fewer, calmer"): self.assertIn(k, self.py)
        for k in ("setKey", '"aria-expanded", String(open)'): self.assertIn(k, self.js)
        self.assertIn('RED = "#FF4D4F", ELEV = "#C9CDD3", CALM = "#6B7076"', self.js)      # the key's ring colours are these three
    def test_card_links_to_our_story_page_and_posts_on_x(self):
        self.assertIn('"/wire/" + encodeURIComponent(o.id)', self.js); self.assertIn("Read full story", self.js)
        self.assertNotIn("Read the full story", self.js)
        self.assertIn('class="m3-post" id="m3_post"', self.js); self.assertIn("x.com/intent/post?text=", self.js)
        self.assertIn("https://blackout.network/wire/", self.js); self.assertIn("j.xu", self.js)
        self.assertIn('"xu": xu', self.py)
    def test_day_night_paints_both_halves(self):
        for k in ("twilight", "specular", "frameSun", "Math.sinh", "m3_sunkey"): self.assertIn(k, self.js)
        self.assertIn("sun: false", self.js)        # still OFF by default

if __name__ == "__main__":
    unittest.main()

class T196Client(unittest.TestCase):
    """Matt t196u: loading screen, free globe spin, no pole disc."""
    APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    JS = open(os.path.join(APP, "signal_map_static", "map3.js")).read()
    CSS = open(os.path.join(APP, "signal_map_static", "map3.css")).read()

    def test_loader_waits_for_pins_with_safety_timeout(self):
        js = self.JS
        self.assertIn("LD_MAX = 12000", js)
        self.assertIn("function ldCheck()", js)
        self.assertIn("shown.length > 0", js)
        self.assertIn('map.once("idle"', js)
        self.assertIn("ldFinish(true)", js)
        import heat3
        r = heat3.page({}); html = r[1] if isinstance(r, tuple) else r
        html = html.decode() if isinstance(html, bytes) else str(html)
        for k in ('id="m3_vl"', 'id="m3_vb"', 'role="progressbar"', "m3-ring", "m3-sweep", "m3-orbit"):
            self.assertIn(k, html)
        self.assertNotIn("Loading the globe", html)
        self.assertIn("@keyframes m3pu", self.CSS)

    def test_free_spin_and_compass_never_lock_north(self):
        js = self.JS
        self.assertIn("function freeSpin()", js)
        self.assertIn("function spinBy(", js)
        self.assertIn("touchAction", js)
        self.assertNotIn("st.northLock = !", js)
        self.assertNotIn("dragRotate.disable", js)
        self.assertNotIn("touchZoomRotate.disableRotation", js)
        i = js.index('$("m3_north").onclick'); blk = js[i:i + 700]
        self.assertIn("bearing: 0", blk); self.assertIn("northLock = false", blk)

    def test_pole_caps_follow_the_sun(self):
        js = self.JS
        self.assertIn('id: "polecap"', js)
        self.assertIn('"fill-opacity": 1', js)       # opaque ocean: the pole cap is not a darker disc
        self.assertIn("function poleCol(", js)



class WireFill(unittest.TestCase):
    """Matt t204u: the map table can be days behind the Wire; the Wire's own located stories fill the last 24 h so the globe is never empty."""
    def test_fill_from_wire_items(self):
        import heat3
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        old = "2026-01-01T00:00:00Z"
        items = [{"id": "h-1", "t": now, "h": "Fire damages warehouse in Warren County", "loc": "Warren County, OH, USA", "lat": 39.428, "lon": -84.167, "r": 3, "k": "crime", "g": "na", "src": ["WCPO"], "l": [{"s": "WCPO", "u": "https://x.test/a"}]},
                 {"id": "h-2", "t": now, "h": "No place here", "loc": "", "lat": None, "lon": None},
                 {"id": "h-3", "t": old, "h": "Too old", "loc": "Paris, France", "lat": 48.85, "lon": 2.35},
                 {"id": "h-4", "t": now, "h": "Duplicate", "loc": "Paris, France", "lat": 48.85, "lon": 2.35}]
        class WT:
            @staticmethod
            def page(*a): return {"items": items, "next": None}
        orig = heat3._wt; heat3._wt = lambda: WT
        try:
            out = heat3.wire_fill({"h-4"})
        finally:
            heat3._wt = orig
        self.assertEqual([r[0] for r in out], ["h-1"])
        r = out[0]; self.assertEqual(len(r), len(heat3.COLS)); self.assertEqual(r[8], "Warren County, OH, USA"); self.assertEqual(r[3], 3)

    def test_payload_fills_when_map_table_is_stale(self):
        import heat3, signal_map, heat_all
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        items = [{"id": "h-%d" % i, "t": now, "h": "Story %d in Ohio" % i, "loc": "Warren County, OH, USA", "lat": 39.4 + i / 1000.0, "lon": -84.1, "r": 3, "k": "crime", "g": "na", "src": ["WCPO"], "l": []} for i in range(30)]
        class WT:
            @staticmethod
            def page(*a): return {"items": items, "next": None}
            cat_key = staticmethod(lambda *a: "other"); region_key = staticmethod(lambda *a: "na"); _reg_ll = staticmethod(lambda *a: "na")
        stale = {"source": "wire", "cols": heat_all.COLS, "rows": [], "generated": now, "coverage": {"total": 2700}}
        o_wt, o_hp = heat3._wt, signal_map.heat_payload
        heat3._wt = lambda: WT; signal_map.heat_payload = lambda force=False: stale
        heat3._C.update({"src": None, "v": None})
        try:
            out = heat3.payload({"win": ["24h"]})
        finally:
            heat3._wt, signal_map.heat_payload = o_wt, o_hp; heat3._C.update({"src": None, "v": None})
        self.assertEqual(len(out["rows"]), 30)
        self.assertFalse(out["counts"]["warming"])
        # and a table with nothing at all is "warming", never "0 mapped"
        class Empty:
            @staticmethod
            def page(*a): return {"items": []}
        heat3._wt = lambda: Empty; signal_map.heat_payload = lambda force=False: stale
        try:
            out2 = heat3.payload({"win": ["24h"]})
        finally:
            heat3._wt, signal_map.heat_payload = o_wt, o_hp; heat3._C.update({"src": None, "v": None})
        self.assertEqual(len(out2["rows"]), 0); self.assertTrue(out2["counts"]["warming"])

class LocateClient(unittest.TestCase):
    JS = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "signal_map_static", "map3.js")).read()
    def test_crosshair_asks_for_location_synchronously(self):
        i = self.JS.index('$("m3_reset").onclick = function () {'); blk = self.JS[i:i + 3200]
        self.assertIn("navigator.geolocation.getCurrentPosition(", blk)
        self.assertIn("enableHighAccuracy: true, timeout: 10000, maximumAge: 60000", blk)
        self.assertLess(blk.index("getCurrentPosition"), blk.index("flyTo"))
        self.assertNotIn("setTimeout(function () { navigator", blk)
        for k in ("Location access denied", "Couldn't get your location", "m3-me"):
            self.assertIn(k, self.JS)
