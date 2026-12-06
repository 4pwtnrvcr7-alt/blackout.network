"""t625 (Matt 60 s rule): rank 7+ hub rows release at once (same _verify gate), and the x7 fresh feed lists them with a trace.
Run: cd app && NEWSLETTER_NO_WORKER=1 python3 -m unittest tests.test_x7_fresh_web_t625 -v
"""
import json, os, sys, tempfile, threading, time, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_hub as H
import wire_hub_sources as WS
import x7_fresh as F


def _row(cid, rank, title="Tornado Warning issued for Grady County, OK until 9:15 PM CST"):
    return {"cluster_id": cid, "title": title, "category": "natural disaster", "location": "Grady County, OK", "lat": 35.0, "lon": -97.9,
            "event_time": None, "links": [{"source": "weather.gov", "url": "https://api.weather.gov/x/" + cid}], "families": ["weather.gov"],
            "brief": None, "rank": rank, "confidence": "High", "src": "nws"}


class Hub(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.old = H.DB
        H.DB = os.path.join(self.d, "hub.db")
        H.ensure_db()
        H.PIPE.update(stage="idle", cid=None)

    def tearDown(self):
        H.DB = self.old

    def _queue(self, cid, rank, at=None):
        c = H._db()
        with c: c.execute("INSERT INTO hub_queue(cid, at, rank, row) VALUES (?,?,?,?)", (cid, at or time.time() - 3, rank, json.dumps(_row(cid, rank))))
        c.close()

    def _clusters(self):
        c = H._db()
        try: return {r[0]: r[1] for r in c.execute("SELECT cluster_id, rank FROM clusters")}
        finally: c.close()

    def _queued(self):
        c = H._db()
        try: return {r[0] for r in c.execute("SELECT cid FROM hub_queue")}
        finally: c.close()

    def test_rank7_released_immediately_lower_rank_stays_paced(self):
        self._queue("h-aaaa", 7); self._queue("h-bbbb", 8); self._queue("h-cccc", 5); self._queue("h-dddd", 3)
        with mock.patch.object(H, "_verify", return_value=(None, 1, 1)), mock.patch.object(H, "_place_for", return_value=None):
            done = H.release_fast(time.time())
        self.assertEqual({d[0] for d in done}, {"h-aaaa", "h-bbbb"})
        self.assertEqual(self._clusters(), {"h-aaaa": 7, "h-bbbb": 8})
        self.assertEqual(self._queued(), {"h-cccc", "h-dddd"})        # rank 5 and 3 still wait for the staged publisher

    def test_release_gate_still_applies(self):
        self._queue("h-aaaa", 7); self._queue("h-bbbb", 8)
        def verify(c, now, cid, row):
            return ("duplicate of a published story", 1, 1) if cid == "h-aaaa" else (None, 1, 1)
        with mock.patch.object(H, "_verify", side_effect=verify), mock.patch.object(H, "_place_for", return_value=None):
            done = H.release_fast(time.time())
        self.assertEqual([d[0] for d in done], ["h-bbbb"])
        self.assertEqual(self._clusters(), {"h-bbbb": 8})
        self.assertEqual(self._queued(), set())                        # the rejected row is dropped, never retried

    def test_same_rank_oldest_first_and_accepted_time_returned(self):
        now = time.time()
        self._queue("h-new", 7, now - 2); self._queue("h-old", 7, now - 9)
        with mock.patch.object(H, "_verify", return_value=(None, 1, 1)), mock.patch.object(H, "_place_for", return_value=None):
            done = H.release_fast(now)
        self.assertEqual([d[0] for d in done], ["h-old", "h-new"])
        self.assertAlmostEqual(dict(done)["h-old"], now - 9, places=2)

    def test_burst_releases_highest_rank_first(self):
        now = time.time()
        self._queue("h-r7", 7, now - 5); self._queue("h-r9", 9, now - 1); self._queue("h-r8", 8, now - 3)
        with mock.patch.object(H, "_verify", return_value=(None, 1, 1)), mock.patch.object(H, "_place_for", return_value=None):
            done = H.release_fast(now)
        self.assertEqual([d[0] for d in done], ["h-r9", "h-r8", "h-r7"])

    def test_off_switch(self):
        self._queue("h-aaaa", 7)
        with mock.patch.object(H, "FAST_RANK", 99), mock.patch.object(H, "_verify", return_value=(None, 1, 1)), mock.patch.object(H, "_place_for", return_value=None), \
                mock.patch.object(H, "_after_release") as ar:
            H.release_due(time.time())
        self.assertEqual(self._clusters(), {})
        ar.assert_not_called()

    def test_release_due_runs_fast_lane_and_hooks(self):
        self._queue("h-aaaa", 8)
        with mock.patch.object(H, "_verify", return_value=(None, 1, 1)), mock.patch.object(H, "_place_for", return_value=None), \
                mock.patch.object(H, "_after_release") as ar:
            out = H.release_due(time.time())
        self.assertEqual(out, ["h-aaaa"])
        self.assertEqual(ar.call_args[0][0], ["h-aaaa"])
        self.assertTrue(ar.call_args[1].get("fast"))

    def test_nws_polled_every_15s(self):
        nws = next(s for s in WS.S if s["id"] == "nws")
        self.assertLessEqual(nws["every"], 15)


class Fresh(unittest.TestCase):
    def setUp(self):
        F.RING.clear()

    def _item(self, cid, r):
        return {"id": cid, "r": r, "h": "Tornado Warning for Grady County, OK", "l": "Grady County, OK", "k": "weather", "fs": "2026-12-06T03:00:00Z"}

    def _wt(self, items):
        m = mock.Mock(); m.hub_item = lambda cid: items.get(cid); return m

    def test_listed_with_trace_after_page_prewarm(self):
        calls = []
        with mock.patch.dict(sys.modules, {"wire_timeline": self._wt({"h-1": self._item("h-1", 7)})}), \
                mock.patch.object(F, "_prewarm", side_effect=lambda cid: (calls.append(cid), (True, 0.2))[1]):
            t0 = time.time()
            F.on_release(["h-1"], {"h-1": t0 - 4}, t0)
            out = []
            for _ in range(50):
                out = F.since(0)
                if out: break
                time.sleep(0.05)
        self.assertEqual([e["id"] for e in out], ["h-1"])
        tr = out[0]["tr"]
        self.assertEqual(calls, ["h-1"])
        self.assertTrue(tr["page_ok"])
        self.assertLess(tr["listed"] - tr["released"], 2)
        self.assertAlmostEqual(tr["released"] - tr["accepted"], 4, places=2)

    def test_hidden_or_low_rank_never_listed(self):
        items = {"h-low": self._item("h-low", 6)}                       # h-gone is not public: hub_item gives None
        with mock.patch.dict(sys.modules, {"wire_timeline": self._wt(items)}), mock.patch.object(F, "_prewarm", return_value=(True, 0.1)):
            F.on_release(["h-low", "h-gone"], {}, time.time())
            time.sleep(0.4)
        self.assertEqual(F.since(0), [])

    def test_slow_page_does_not_hold_the_story(self):
        def slow(cid): time.sleep(3); return True, 3
        with mock.patch.dict(sys.modules, {"wire_timeline": self._wt({"h-1": self._item("h-1", 8)})}), \
                mock.patch.object(F, "_prewarm", side_effect=slow), mock.patch.object(F, "PAGE_BUDGET_S", 0.3):
            F.on_release(["h-1"], {}, time.time())
            time.sleep(0.9)
            out = F.since(0)
        self.assertEqual(len(out), 1)
        self.assertFalse(out[0]["tr"]["page_ok"])

    def test_since_filters_and_longpoll_wakes(self):
        now = time.time()
        F.RING.append({"id": "h-old", "item": {}, "tr": {"listed": now - 30}})
        self.assertEqual(F.since(now - 10), [])
        got = []
        th = threading.Thread(target=lambda: got.extend(F.since(now - 10, wait=5)))
        th.start(); time.sleep(0.2)
        with F._CV:
            F.RING.append({"id": "h-new", "item": {}, "tr": {"listed": time.time()}}); F._CV.notify_all()
        th.join(3)
        self.assertEqual([e["id"] for e in got], ["h-new"])

    def test_handle_and_switch(self):
        F.RING.append({"id": "h-1", "item": {"id": "h-1"}, "tr": {"listed": time.time()}})
        code, out = F.handle({"since": 0})
        self.assertEqual((code, [e["id"] for e in out["items"]]), (200, ["h-1"]))
        with mock.patch.dict(os.environ, {"BN_X7_FRESH": "0"}):
            self.assertEqual(F.handle({"since": 0})[1]["items"], [])
            F.on_release(["h-2"], {}, time.time())      # no thread, no entry
        self.assertEqual(len(F.RING), 1)


if __name__ == "__main__":
    unittest.main()
