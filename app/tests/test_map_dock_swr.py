"""Dec 3 2026 (Matt t452u/t453u): /map right-side control dock markup, and the stale-while-revalidate base build in heat3.payload."""
import os, sys, threading, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import heat3

HERE = os.path.dirname(__file__)
CSS = open(os.path.join(HERE, "..", "signal_map_static", "map3.css"), encoding="utf-8").read()
JS = open(os.path.join(HERE, "..", "signal_map_static", "map3.js"), encoding="utf-8").read()


class Dock(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.h = heat3.page({})

    def test_everything_from_the_top_is_inside_the_dock(self):
        h = self.h
        a = h.index('<aside class="m3-dock" id="m3_dock"'); b = h.index("</aside>", a)
        dock = h[a:b]
        for i in ("m3_fbtn", "m3_stat", "bnm_ref", "m3_hideall", "m3_keybtn", "m3_key", "m3_followb", "m3_soundb", "m3_time", "m3_panel", "m3_jump", "m3_types", "m3_regs", "m3_q"):
            self.assertIn('id="%s"' % i, dock, i)
        self.assertEqual(h.count('id="m3_jump"'), 1)
        self.assertLess(dock.index('id="m3_fbtn"'), dock.index('id="m3_jump"'))     # the countries live in the Filters section
        self.assertLess(dock.index('id="m3_panel"'), dock.index('id="m3_jump"'))
        self.assertNotIn('<nav class="m3-jump" id="m3_jump"', h[:a] + h[b:])

    def test_toggle_and_badge(self):
        h = self.h
        self.assertIn('id="m3_dtog"', h); self.assertIn('id="m3_dbadge"', h); self.assertIn('aria-controls="m3_dock"', h)
        self.assertLess(h.index('id="m3_hb"'), h.index('id="m3_dtog"'))

    def test_js_state_and_hide_all(self):
        for k in ('bn_map_dock"', 'bn_map_dock_f"', "function setDock(", '"m3_dock", "m3_dtog"', 'getElementById' if False else "m3_dbadge"): self.assertIn(k, JS)
        self.assertNotIn("m3_pclose", JS)

    def test_css_is_pills_and_cache_busted(self):
        self.assertIn(".m3-dock{position:fixed", CSS); self.assertIn("border-radius:9999px", CSS)
        self.assertIn("b=t539", self.h); self.assertIn("/api/signal/map3.js?v=", self.h)

    def test_closed_dock_does_not_block_the_map(self):
        self.assertIn(".m3-dock[hidden]{display:none}", CSS)
        self.assertIn("pointer-events:none;color:#F0F0FA}", CSS)


class Swr(unittest.TestCase):
    def setUp(self):
        import signal_map
        self.sm = signal_map; self.orig = (signal_map.heat_payload, heat3.convert, heat3.wire_fill)
        heat3._C.update(src=None, v=None, hv=0, hr=0, older=None, bt=0.0); heat3._WC.clear(); heat3._WLAST.clear()
        self.calls = 0; self.delay = 0.0; self.gen = 0
        def convert(body):
            r = ["g%d" % body["g"]] + [None] * (len(heat3.COLS) - 1); r[heat3.COLS.index("t")] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            return {"cols": heat3.COLS, "rows": [r], "counts": {}, "generated": "x"}
        def fill(known):
            self.calls += 1; time.sleep(self.delay); return []
        heat3.convert = convert; heat3.wire_fill = fill
        self.bodies = {}
        def hp(force=False):
            if self.gen not in self.bodies: self.bodies[self.gen] = {"source": "wire", "g": self.gen, "rows": [0] * 500}
            return self.bodies[self.gen]
        signal_map.heat_payload = hp
        os.environ.pop("BN_M3_SWR", None)
    def tearDown(self):
        self.sm.heat_payload, heat3.convert, heat3.wire_fill = self.orig; os.environ.pop("BN_M3_SWR", None)
        for _ in range(100):
            if not heat3._BLD.locked(): break
            time.sleep(0.05)

    def rid(self, out): return out["rows"][0][0] if out.get("rows") else None

    def test_serves_the_last_good_copy_while_one_thread_rebuilds(self):
        o = heat3.payload({"win": ["24h"]}); self.assertEqual(self.rid(o), "g0"); self.assertEqual(self.calls, 1)
        self.gen = 1; self.delay = 1.2
        t0 = time.time(); outs = [heat3.payload({"win": ["24h"]}) for _ in range(5)]; dt = time.time() - t0
        self.assertLess(dt, 0.6); self.assertTrue(all(self.rid(x) == "g0" for x in outs))      # stale copy, at once
        time.sleep(1.8)
        self.assertEqual(self.calls, 2)         # single flight: one rebuild for five requests
        self.assertEqual(self.rid(heat3.payload({"win": ["24h"]})), "g1")

    def test_refresh_waits_for_the_background_build(self):
        heat3.payload({"win": ["24h"]}); self.gen = 1; self.delay = 0.6
        t0 = time.time(); o = heat3.payload({"win": ["24h"], "fresh": ["1"]}); dt = time.time() - t0
        self.assertGreaterEqual(dt, 0.5); self.assertLess(dt, heat3.FRESH_WAIT_S + 1); self.assertEqual(self.rid(o), "g1")

    def test_cold_node_still_builds_in_the_request(self):
        self.delay = 0.3; t0 = time.time(); o = heat3.payload({"win": ["24h"]})
        self.assertGreaterEqual(time.time() - t0, 0.3); self.assertEqual(self.rid(o), "g0")

    def test_kill_switch_restores_inline_rebuild(self):
        heat3.payload({"win": ["24h"]}); self.gen = 1; self.delay = 0.4; os.environ["BN_M3_SWR"] = "0"
        t0 = time.time(); o = heat3.payload({"win": ["24h"]})
        self.assertGreaterEqual(time.time() - t0, 0.4); self.assertEqual(self.rid(o), "g1")

    def test_a_copy_older_than_the_max_age_is_not_served(self):
        heat3.payload({"win": ["24h"]}); self.gen = 1; self.delay = 0.3
        with heat3._LK: heat3._C["bt"] = time.time() - heat3.SWR_MAX_AGE - 5
        t0 = time.time(); o = heat3.payload({"win": ["24h"]})
        self.assertGreaterEqual(time.time() - t0, 0.3); self.assertEqual(self.rid(o), "g1")

    def test_a_failed_rebuild_keeps_serving_the_last_good_copy(self):
        heat3.payload({"win": ["24h"]}); self.gen = 1
        def boom(known): raise RuntimeError("down")
        heat3.wire_fill = boom
        o = heat3.payload({"win": ["24h"]}); time.sleep(0.4)
        self.assertEqual(self.rid(o), "g0")
        # the failed fill is logged and swallowed inside the build; the new base is still stored
        self.assertIn(self.rid(heat3.payload({"win": ["24h"]})), ("g0", "g1"))


class Windows(unittest.TestCase):
    def test_window_is_served_stale_then_rebuilt_once(self):
        cols = heat3.COLS; ti = cols.index("t")
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        mk = lambda i: ["w%d" % i] + [None] * (len(cols) - 1)
        def row(i): r = mk(i); r[ti] = now; return r
        heat3._WC.clear(); heat3._WLAST.clear()
        base1 = [row(1)]; base2 = [row(1), row(2)]
        orig = heat3.hist_state
        heat3.hist_state = lambda: {"rows": [], "ver": 3, "ok": True, "building": False, "err": None, "oldest": "", "newest": "", "ms": 0, "scanned": 0, "t": 0}
        try:
            r1, _ = heat3.window_rows(base1, cols, "7d")
            self.assertEqual(len(r1), 1)
            r2, _ = heat3.window_rows(base2, cols, "7d")
            self.assertEqual(len(r2), 1)                    # the previous answer, at once
            for _ in range(60):
                if "7d" not in heat3._WBUSY and len(heat3.window_rows(base2, cols, "7d")[0]) == 2: break
                time.sleep(0.05)
            self.assertEqual(len(heat3.window_rows(base2, cols, "7d")[0]), 2)
            os.environ["BN_M3_SWR"] = "0"
            r3, _ = heat3.window_rows([row(1), row(2), row(3)], cols, "7d")
            self.assertEqual(len(r3), 3)                    # kill switch: inline
        finally:
            heat3.hist_state = orig; os.environ.pop("BN_M3_SWR", None)


if __name__ == "__main__": unittest.main()
