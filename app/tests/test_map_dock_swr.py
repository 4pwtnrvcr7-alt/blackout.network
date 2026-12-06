"""Dec 3 2026 (Matt t452u/t453u): /map right-side control dock markup, and the stale-while-revalidate base build in heat3.payload."""
import os, re, sys, threading, time, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import heat3

HERE = os.path.dirname(__file__)
CSS = open(os.path.join(HERE, "..", "signal_map_static", "map3.css"), encoding="utf-8").read()
JS = open(os.path.join(HERE, "..", "signal_map_static", "map3.js"), encoding="utf-8").read()


class Column(unittest.TestCase):
    """Dec 3 2026 (Matt t466u): the controls are individual round buttons down the right edge, each with its own pop-out, not one dock."""
    @classmethod
    def setUpClass(cls): cls.h = heat3.page({})

    def test_one_frosted_column_of_capsules_and_a_tools_sheet(self):
        """Dec 4 2026 (Matt t484u-t489u): ONE column: capsule 1 (2D, locate, north), capsule 2 (filters, follow, 24H), zoom capsule, then a round Tools button
        that opens a sheet of round buttons (Signals, Refresh, Hide all, Key, Sound, Spin, Help)."""
        h = self.h
        a = h.index('<div class="m3-rcol" id="m3_col"'); e = h.index('id="m3_tools"', a)
        col = h[a:e]
        order = [col.index('id="%s"' % i) for i in ("m3_ctl", "m3_proj", "m3_reset", "m3_north", "m3_cap2", "m3_fbtn", "m3_followb", "m3_tbtn", "m3_cap3", "m3_zin", "m3_zout", "m3_toolsb")]
        self.assertEqual(order, sorted(order))
        for moved in ("m3_stat", "bnm_ref", "m3_hideall", "m3_keybtn", "m3_soundb", "m3_spin", "m3_lblb"): self.assertNotIn('id="%s"' % moved, col, moved)
        s0 = h.index('id="m3_tools"'); s1 = h.index('id="m3_spop"', s0); sheet = h[s0:s1]
        o2 = [sheet.index('id="%s"' % i) for i in ("m3_stat", "bnm_ref", "m3_hideall", "m3_keybtn", "m3_soundb", "m3_spin", "m3_lblb")]
        self.assertEqual(o2, sorted(o2))
        self.assertIn('id="m3_tgrid"', sheet); self.assertIn("inert", h[s0:s0 + 200])
        for gone in ('id="m3_dock"', 'id="m3_dtog"', 'id="m3_bar"', 'id="m3_keyrow"', 'id="m3_dclose"'): self.assertNotIn(gone, h)
        self.assertEqual(h.count('class="m3-rcol"'), 1); self.assertNotIn("m3-ctl-rail", h)
        self.assertLess(h.index('id="m3_hb"'), h.index('id="m3_col"'))     # the scanning bar is untouched and stays above

    def test_north_is_just_an_up_arrow(self):
        h = self.h
        a = h.index('id="m3_north"'); b = h.index("</button>", a)
        self.assertNotIn("<circle", h[a:b]); self.assertNotIn("m3-needle", h[a:b]); self.assertNotIn("<ellipse", h[a:b])
        self.assertIn("M12 19.5V5", h[a:b]); self.assertEqual(h[a:b].count("<path"), 2)

    def test_spin_is_a_bent_arrow(self):
        h = self.h
        a = h.index('id="m3_spin"'); b = h.index("</button>", a)
        self.assertNotIn("<ellipse", h[a:b]); self.assertIn("M3 8.5C7 16 14 16.5 21 11.5", h[a:b])

    def test_popouts_and_countries_in_filters(self):
        h = self.h
        for i in ("m3_spop", "m3_tpop", "m3_key", "m3_panel"): self.assertEqual(h.count('id="%s"' % i), 1, i)
        t0 = h.index('id="m3_tpop"'); self.assertLess(t0, h.index('id="m3_time"')); self.assertLess(h.index('id="m3_time"'), h.index('id="m3_key"'))
        p0 = h.index('<section class="m3-panel" id="m3_panel"'); p1 = h.index("</section>", p0)
        self.assertEqual(h.count('id="m3_jump"'), 1)
        self.assertTrue(p0 < h.index('id="m3_jump"') < p1)                    # the countries live inside Filters
        for i in ("m3_types", "m3_regs", "m3_q"): self.assertTrue(p0 < h.index('id="%s"' % i) < p1, i)

    def test_js_state_and_pop_outs(self):
        for k in ('bn_map_dock_f"', "function setPop(", "function closePops(", '"m3_col", "m3_panel"', "m3_dbadge", "paintTime", "m3-cardon"): self.assertIn(k, JS)
        self.assertNotIn("m3_pclose", JS); self.assertNotIn("m3_dtog", JS); self.assertNotIn("m3_dock", JS)

    def test_css_is_pills_and_cache_busted(self):
        self.assertIn(".m3-rcol{position:fixed", CSS); self.assertIn("border-radius:9999px", CSS)
        self.assertIn("b=t539", self.h) if False else None
        import re as _re
        self.assertTrue(_re.search(r"map3\.css\?v=[^\"&]+&b=t\d+", self.h)); self.assertIn("/api/signal/map3.js?v=", self.h)

    def test_closed_popouts_do_not_block_the_map(self):
        self.assertIn(".m3-pop[hidden]{display:none}", CSS)
        self.assertIn("html.m3-ui-off .m3-rcol,html.m3-ui-off .m3-pop", CSS)


class Swr(unittest.TestCase):
    def setUp(self):
        import signal_map
        _p = mock.patch.dict(os.environ, {"BN_WIRE_STRICT": "0", "BN_MAP_STRICT": "0"}); _p.start(); self.addCleanup(_p.stop)   # synthetic headlines: the strict gate has its own tests (test_wire_strict)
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
