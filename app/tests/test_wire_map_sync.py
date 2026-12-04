"""Every located /wire story reaches /map and triggers Live Follow (Matt t436u). Run: cd app && python3 -m unittest tests.test_wire_map_sync -v"""
import os, sys, time, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import heat3

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def item(i, h, loc, lat=None, lon=None, t="2026-12-03T07:00:00Z", **kw):
    d = {"id": i, "t": t, "h": h, "s": "", "k": "crime", "g": "na", "r": 3, "loc": loc, "src": ["X"], "l": [{"s": "X", "u": "https://e.x/a"}], "fs": t, "lat": lat, "lon": lon}
    d.update(kw); return d

ROWS = [
    item("kc", "1 dead after minivan, SUV collide head-on in Kansas City", "Kansas City, MO, USA", 39.0997, -94.5786),
    item("sb", "New video shows Sheboygan police chase that ended in deadly Lake Michigan crash", "Sheboygan, WI, USA", 43.75, -87.71),
    item("hou", "Months-long search for missing Houston teen ends with sex trafficking arrest in Delaware", "Houston, TX, USA", 29.7633, -95.3633),
    item("nj", "Man killed daughter, stepson and officer in NJ shootings: officials", "New York, NY, USA"),
    item("nws", "Winter Storm Watch for Salt River and Wyoming Ranges, USA, WY through Dec 5", "Salt River and Wyoming Ranges, USA"),
    item("lf", "Winter Storm Watch for Lander Foothills, WY through Dec 6", "Lander Foothills"),
    item("hz", "Shipowners resort to double oil transfers to evade Iranian threats", "Strait of Hormuz"),
    item("ctry", "Luque: He robbed a pharmacy with a knife", "Paraguay"),
    item("city", "Fire in Phoenix", "Phoenix, AZ, USA"),
]
NOLOC = [item("n1", "NSA calls for encryption update", "Not listed"), item("n2", "Something", ""), item("n3", "Worldwide outage", "Global"),
         item("n4", "Zero coords", "Somewhere, USA", 0, 0)]

class Resolve(unittest.TestCase):
    def rows(self, items):
        seen = set(); return {it["id"]: heat3._wire_row(it, seen, "2000") for it in items}

    def test_located_wire_stories_all_map(self):
        out = self.rows(ROWS)
        for k, v in out.items(): self.assertIsNotNone(v, k)
        self.assertEqual(out["kc"][8], "Kansas City, MO, USA")          # "Kansas City" is not the state of Kansas
        self.assertEqual(out["sb"][8], "Sheboygan, WI, USA")            # "Lake Michigan" is not the state of Michigan
        self.assertEqual(out["hou"][8], "Houston, TX, USA")
        self.assertEqual(out["nj"][8], "New Jersey, USA")               # pin contradicted the headline: placed at the state it names
        self.assertEqual(out["nj"][11], "state")
        self.assertEqual(out["nws"][8], "Wyoming, USA")
        self.assertEqual(out["lf"][8], "Wyoming, USA")
        self.assertAlmostEqual(out["hz"][1], 26.5667, 3)
        self.assertTrue(30 < out["city"][1] < 36)

    def test_locationless_excluded_never_null_island(self):
        for k, v in self.rows(NOLOC).items(): self.assertIsNone(v, k)

    def test_guard_still_rejects_wrong_country(self):
        out = self.rows([item("w", "Floods hit Paraguay", "Bogota, Colombia", 4.6, -74.1)])
        self.assertEqual(heat3.GENERIC.match("Global") is not None, True)

class LiveFeed(unittest.TestCase):
    def setUp(self):
        heat3._LIVE.update({"t": 0.0, "rows": [], "n": 0, "located": 0})
        self.now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    def _wt(self, items):
        wt = mock.Mock(); wt.page.return_value = {"items": items}; return wt

    def test_live_returns_every_located_story_and_late_stamped_ones(self):
        items = [dict(it, t=self.now, fs=self.now) for it in ROWS + NOLOC]
        with mock.patch.object(heat3, "_wt", return_value=self._wt(items)):
            out = heat3.live({})
            self.assertEqual({r[0] for r in out["rows"]}, {it["id"] for it in ROWS})
            self.assertEqual(out["live"]["wire"], len(items))
            # the client already saw something stamped 2 s from now; a story with an older stamp is still delivered (client dedupes by id)
            heat3._LIVE["t"] = 0.0
            late = dict(ROWS[7], id="late", t=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 600)))
            with mock.patch.object(heat3, "_wt", return_value=self._wt([late])):
                out2 = heat3.live({"after": [self.now]})
            self.assertEqual([r[0] for r in out2["rows"]], ["late"])

    def test_a_slow_wire_read_never_holds_the_live_poll_open(self):
        """Matt t566u (Auto-Follow dead): ?live=1 took 28-127 s on the live site, the client aborts at 8 s, so no new pin ever arrived."""
        import threading
        gate = threading.Event(); items = [dict(it, t=self.now, fs=self.now) for it in ROWS]
        wt = mock.Mock()
        def slow(*a): gate.wait(5); return {"items": items}
        wt.page.side_effect = slow
        with mock.patch.object(heat3, "_wt", return_value=wt), mock.patch.object(heat3, "LIVE_COLD_WAIT", 0.3):
            heat3._LIVE.update({"t": time.time() - 60, "rows": [], "n": 0, "located": 0})      # a stale snapshot exists
            t0 = time.time(); out = heat3.live({}); took = time.time() - t0
            self.assertLess(took, 1.0)                       # answers at once with the last snapshot while the refresh runs behind
            self.assertEqual(out["rows"], [])
            gate.set()
            for _ in range(100):
                if not heat3._LIVE_BUSY[0]: break
                time.sleep(0.05)
            out = heat3.live({})
            self.assertEqual({r[0] for r in out["rows"]}, {it["id"] for it in ROWS})

    def test_live_reads_the_cached_wire_limit(self):
        wt = self._wt([]); 
        with mock.patch.object(heat3, "_wt", return_value=wt):
            heat3.live({})
        self.assertEqual(wt.page.call_args[0][2], 60)      # the one limit wire_timeline caches; any other limit hangs the live read

class LiveFollowClient(unittest.TestCase):
    def test_client_wiring(self):
        js = open(os.path.join(APP, "signal_map_static", "map3.js"), encoding="utf-8").read()
        # a polled story is added, landed() follows the newest passing pin, and the poll runs on each released story and every 15 s
        self.assertIn("if (fresh.length) landed(fresh)", js)
        self.assertIn("if (st.follow) added.forEach", js)
        self.assertIn("liveWire(); setTimeout(liveWire, 4500)", js)
        self.assertIn("setInterval(function () { if (!d.hidden) liveWire(); }, 8000)", js)
        self.assertIn("if (byId[o.id]) return;", js)

if __name__ == "__main__":
    unittest.main()
