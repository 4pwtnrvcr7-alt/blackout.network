"""Dec 4 2026: the last good 24 h map rows live on the persistent disk, so the first /map request after a deploy is served at once."""
from unittest import mock
import json, os, sys, tempfile, threading, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import heat3


def rowv(i, t=None):
    r = ["id%d" % i] + [None] * (len(heat3.COLS) - 1)
    r[heat3.COLS.index("t")] = t or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return r


class Disk(unittest.TestCase):
    def setUp(self):
        import signal_map
        _p = mock.patch.dict(os.environ, {"BN_WIRE_STRICT": "0", "BN_MAP_STRICT": "0"}); _p.start(); self.addCleanup(_p.stop)   # synthetic headlines: the strict gate has its own tests (test_wire_strict)
        self.sm = signal_map; self.orig = (signal_map.heat_payload, heat3.convert, heat3.wire_fill)
        self.dir = tempfile.mkdtemp(); self.path = os.path.join(self.dir, "map3", "last_good.json")
        os.environ["BN_MAP3_DISK"] = self.path; os.environ.pop("BN_M3_DISK", None); os.environ.pop("BN_M3_SWR", None)
        heat3._C.update(src=None, v=None, hv=0, hr=0, older=None, bt=0.0); heat3._WC.clear(); heat3._WLAST.clear()
        heat3._DK.update(tried=False, saved=0.0, kick=0.0, n=0)
        self.delay = 0.0; self.n = 400; self.builds = 0
        def convert(body):
            return {"cols": heat3.COLS, "rows": [rowv(i) for i in range(self.n)], "counts": {}, "generated": "x"}
        def fill(known): self.builds += 1; time.sleep(self.delay); return []
        heat3.convert = convert; heat3.wire_fill = fill
        def hp(force=False): return self.body
        self.body = {"source": "wire", "rows": [0] * 500}
        signal_map.heat_payload = hp
    def tearDown(self):
        self.sm.heat_payload, heat3.convert, heat3.wire_fill = self.orig
        for k in ("BN_MAP3_DISK", "BN_M3_DISK", "BN_M3_SWR"): os.environ.pop(k, None)
        for _ in range(100):
            if not heat3._BLD.locked(): break
            time.sleep(0.05)
    def cold(self):
        heat3._C.update(src=None, v=None, hv=0, hr=0, older=None, bt=0.0); heat3._WC.clear(); heat3._WLAST.clear(); heat3._DK.update(tried=False, kick=0.0)

    def test_a_good_build_is_saved_and_a_cold_process_serves_it_at_once(self):
        o = heat3.payload({"win": ["24h"]}); self.assertEqual(len(o["rows"]), 400)
        for _ in range(60):
            if os.path.exists(self.path): break
            time.sleep(0.05)
        self.assertTrue(os.path.exists(self.path))
        j = json.load(open(self.path)); self.assertEqual(j["cols"], heat3.COLS); self.assertEqual(len(j["v"]["rows"]), 400)
        self.cold(); self.delay = 1.5; self.builds = 0
        t0 = time.time(); o2 = heat3.payload({"win": ["24h"]}); dt = time.time() - t0
        self.assertLess(dt, 0.8); self.assertEqual(len(o2["rows"]), 400); self.assertTrue(o2.get("disk"))
        for _ in range(100):                      # the real build finishes in the background and replaces the disk copy
            if heat3._C["src"] is not None: break
            time.sleep(0.1)
        self.assertIsNotNone(heat3._C["src"]); self.assertFalse(heat3._C["v"].get("disk")); self.assertEqual(self.builds, 1)

    def test_boot_prime_installs_the_copy_without_any_request(self):
        heat3.payload({"win": ["24h"]})
        for _ in range(60):
            if os.path.exists(self.path): break
            time.sleep(0.05)
        self.cold(); self.assertTrue(heat3.disk_prime()); self.assertEqual(len(heat3._C["v"]["rows"]), 400)
        self.assertFalse(heat3.disk_prime())      # already serving rows: nothing to install

    def test_no_file_means_the_old_in_request_build(self):
        self.assertIsNone(heat3._cold_serve({})); o = heat3.payload({"win": ["24h"]}); self.assertEqual(len(o["rows"]), 400)

    def test_old_or_wrong_or_small_copies_are_never_served(self):
        os.makedirs(os.path.dirname(self.path))
        def put(at, cols, n): json.dump({"saved": at, "cols": cols, "v": {"cols": cols, "rows": [rowv(i) for i in range(n)]}}, open(self.path, "w"))
        put(time.time() - heat3.SWR_MAX_AGE - 5, heat3.COLS, 400); self.assertIsNone(heat3._disk_load())
        put(time.time(), heat3.COLS[:-1], 400); self.assertIsNone(heat3._disk_load())
        put(time.time(), heat3.COLS, 20); self.assertIsNone(heat3._disk_load())
        put(time.time(), heat3.COLS, 400); self.assertIsNotNone(heat3._disk_load())
        open(self.path, "w").write("{not json"); self.assertIsNone(heat3._disk_load())

    def test_a_degraded_first_build_does_not_replace_the_disk_copy(self):
        os.makedirs(os.path.dirname(self.path))
        json.dump({"saved": time.time(), "cols": heat3.COLS, "v": {"cols": heat3.COLS, "rows": [rowv(i) for i in range(400)], "counts": {}}}, open(self.path, "w"))
        self.n = 30                                # the Wire is still filling: far fewer rows than the copy
        o = heat3.payload({"win": ["24h"]}); self.assertEqual(len(o["rows"]), 400)
        for _ in range(100):
            if not heat3._BLD.locked(): break
            time.sleep(0.05)
        self.assertIsNone(heat3._C["src"]); self.assertEqual(len(heat3._C["v"]["rows"]), 400)
        self.assertEqual(len(heat3.payload({"win": ["24h"]})["rows"]), 400)
        self.n = 410; heat3._DK["kick"] = 0.0; heat3.payload({"win": ["24h"]})        # the Wire is back: the next retry takes over
        for _ in range(100):
            if heat3._C["src"] is not None: break
            time.sleep(0.05)
        self.assertEqual(len(heat3._C["v"]["rows"]), 410)

    def test_kill_switch_and_no_disk(self):
        heat3.payload({"win": ["24h"]}); time.sleep(0.3); self.assertTrue(os.path.exists(self.path))
        os.environ["BN_M3_DISK"] = "0"; self.cold(); self.assertFalse(heat3.disk_prime()); self.assertIsNone(heat3._cold_serve({}))
        os.environ.pop("BN_M3_DISK"); os.environ["BN_MAP3_DISK"] = ""; self.assertIsNone(heat3.disk_path() if not os.environ.get("RENDER") else None)

    def test_seed_requests_and_small_builds_are_not_saved(self):
        self.n = 20; heat3.payload({"win": ["24h"]}); time.sleep(0.3); self.assertFalse(os.path.exists(self.path))


if __name__ == "__main__": unittest.main()
