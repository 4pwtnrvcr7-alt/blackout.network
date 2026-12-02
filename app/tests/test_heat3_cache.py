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
    def test_day_night_paints_both_halves(self):
        for k in ("twilight", "specular", "frameSun", "Math.sinh", "m3_sunkey"): self.assertIn(k, self.js)
        self.assertIn("sun: false", self.js)        # still OFF by default

if __name__ == "__main__":
    unittest.main()
