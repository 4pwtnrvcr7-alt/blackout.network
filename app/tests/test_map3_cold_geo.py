"""Dec 5 2026 (Matt t620u): after the 4:44 PM deploy /api/signal/map3 sat unanswered ~10 min although the disk copy was installed 0.02 s after boot:
the answer ran hub_place.fix_row_place over every row, and a cold process loads the offline gazetteer inside that request (200-440 s on Render).
Until the gazetteer is warm the request path only applies memoised fixes; bn-geo-warm fills the memo, then place fixes go live."""
import json, os, re, sys, tempfile, threading, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import heat3, hub_place

N = 150
SLEEP = 0.02          # a cold gazetteer step per row: N * SLEEP = 3 s if the request path ever computed a fix


def row(i):
    r = ["id%d" % i] + [None] * (len(heat3.COLS) - 1)
    ix = {c: j for j, c in enumerate(heat3.COLS)}
    r[ix["t"]] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    r[ix["h"]] = "Wildfire spreads through hillside community number %d overnight" % i
    r[ix["loc"]] = "Colombia"; r[ix["src"]] = "Semana"; r[ix["lat"]] = 4.0; r[ix["lon"]] = -74.0
    return r


class ColdGeo(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(); self.path = os.path.join(self.dir, "map3", "last_good.json")
        os.makedirs(os.path.dirname(self.path))
        os.environ["BN_MAP3_DISK"] = self.path
        for k in ("BN_M3_DISK", "BN_M3_SWR", "BN_M3_HQ_COLD"): os.environ.pop(k, None)
        json.dump({"saved": time.time() - 100, "cols": heat3.COLS, "v": {"cols": heat3.COLS, "rows": [row(i) for i in range(N)], "counts": {}, "generated": "x"}}, open(self.path, "w"))
        heat3._C.update(src=None, v=None, hv=0, hr=0, older=None, bt=0.0); heat3._WC.clear(); heat3._WLAST.clear()
        heat3._DK.update(tried=False, saved=0.0, kick=0.0, n=0); heat3._GEO.clear(); hub_place._FIXROW.clear()
        self.calls = 0
        self.orig = (hub_place.is_home_label, hub_place.locate_headline_first, heat3._kick_build)
        def home(loc, src): self.calls += 1; time.sleep(SLEEP); return loc == "Colombia"
        def loc_first(title, body, src): time.sleep(SLEEP); return {"label": "Colombian hillside, Colombia", "lat": 5.5, "lon": -73.0, "how": "headline"}
        hub_place.is_home_label = home; hub_place.locate_headline_first = loc_first
        heat3._kick_build = lambda force=False: None          # no real Wire here
        heat3._hx_disk_prime = lambda: heat3._HXD.update(tried=True)

    def tearDown(self):
        hub_place.is_home_label, hub_place.locate_headline_first, heat3._kick_build = self.orig
        for k in ("BN_MAP3_DISK", "BN_M3_HQ_COLD"): os.environ.pop(k, None)
        heat3._GEO.set()

    def test_disk_copy_is_answered_at_once_while_the_gazetteer_is_cold(self):
        self.assertTrue(heat3.disk_prime()); self.assertFalse(heat3.geo_ready())
        t0 = time.time(); o = heat3.payload({}); dt = time.time() - t0
        self.assertLess(dt, 1.0, "map3 must not compute a place fix on the request thread (%.1f s)" % dt)
        self.assertEqual(len(o["rows"]), N); self.assertEqual(self.calls, 0); self.assertTrue(o.get("disk"))

    def test_live_and_second_window_answers_are_also_instant_when_cold(self):
        heat3.disk_prime(); t0 = time.time()
        for qs in ({"win": ["1h"]}, {"win": ["6h"]}, {"win": ["24h"]}, {}):
            heat3.payload(qs)
        self.assertLess(time.time() - t0, 1.5); self.assertEqual(self.calls, 0)

    def test_the_warm_fills_the_memo_then_the_fixes_go_live_without_waiting(self):
        heat3.disk_prime()
        t = threading.Thread(target=heat3.hq_warm_all); t.start(); t.join(60)
        self.assertTrue(heat3.geo_ready()); self.assertGreaterEqual(self.calls, N)
        before = self.calls; t0 = time.time(); o = heat3.payload({}); dt = time.time() - t0
        self.assertLess(dt, 1.0); self.assertEqual(self.calls, before, "memoised: no second compute on the request path")
        ix = {c: j for j, c in enumerate(heat3.COLS)}
        self.assertTrue(all(r[ix["loc"]] == "Colombian hillside, Colombia" and r[ix["lat"]] == 5.5 for r in o["rows"]))

    def test_cold_rows_keep_their_stored_place_not_a_guess(self):
        heat3.disk_prime(); o = heat3.payload({}); ix = {c: j for j, c in enumerate(heat3.COLS)}
        self.assertTrue(all(r[ix["loc"]] == "Colombia" for r in o["rows"]))

    def test_kill_switch_restores_the_old_in_request_compute(self):
        os.environ["BN_M3_HQ_COLD"] = "1"; self.assertTrue(heat3.geo_ready())

    def test_a_failed_warm_never_leaves_the_fixes_off(self):
        heat3.disk_prime()
        orig = heat3.hq_warm_rows
        heat3.hq_warm_rows = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        try: heat3.hq_warm_all()
        finally: heat3.hq_warm_rows = orig
        self.assertTrue(heat3.geo_ready())


class BootOrder(unittest.TestCase):
    src = open(os.path.join(os.path.dirname(__file__), "..", "render_app.py"), encoding="utf-8").read()

    def test_port_opens_before_the_boot_warm_by_default(self):
        main = self.src[self.src.index('if __name__ == "__main__":'):]
        self.assertIn("BOOT_WARM_PRE_BIND", main)
        self.assertRegex(main, r'else:\s+threading\.Thread\(target=_boot_tail, name="bn-boot-tail"')
        self.assertLess(main.index("bn-boot-tail"), main.index("serve_forever"))
        self.assertEqual(os.environ.get("BN_BOOT_WARM_PRE_BIND", "0"), "0")
        self.assertIn('os.environ.get("BN_BOOT_WARM_PRE_BIND", "0") == "1"', self.src)

    def test_gazetteer_and_disk_copy_start_before_the_disk_restore(self):
        main = self.src[self.src.index('if __name__ == "__main__":'):]
        self.assertLess(main.index("heat3.disk_prime()"), main.index("disk_persist.restore_on_boot()"))
        self.assertLess(main.index('name="bn-geo-warm"'), main.index("disk_persist.restore_on_boot()"))

    def test_boot_phase_log_and_first_answer_probe_exist(self):
        self.assertIn("boot phases (s after process start)", self.src); self.assertIn("boot first answer:", self.src)

    def test_new_thread_targets_are_not_blocked_by_the_web_only_guard(self):
        for name in ("_geo_warm", "_boot_tail", "_first_answer_probe"):
            self.assertNotIn("loop", name)


if __name__ == "__main__":
    unittest.main()


class PgBootPush(unittest.TestCase):
    def test_the_blob_push_is_not_in_the_boot_path_by_default(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "pg_durable.py"), encoding="utf-8").read()
        boot = src[src.index("def restore_on_boot"):src.index("def flush_all")]
        self.assertIn('os.environ.get("BN_PG_BOOT_PUSH_BLOBS", "0") == "1"', boot)
        self.assertNotRegex(boot, r"\n        push_blobs\(conn\)")      # only the gated, deeper-indented call remains
        self.assertIn("sync_newsletter(conn, path)", boot)         # the subscriber list is still compared and synced before serving
        self.assertIn("push_blobs(conn)", src[src.index("def flush_all"):src.index("def schedule_sync")])   # the 30 s worker still pushes
