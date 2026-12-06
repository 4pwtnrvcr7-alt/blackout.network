#!/usr/bin/env python3
"""Scanner Standard 2 GB plan (Dec 6 2026): up to 3 card/radar renders may run at once
(X7_RENDER_CONCURRENCY, default 3). X7_RENDER_CONCURRENCY=1 restores the old one-at-a-time lock.
Posts stay sequential and in rank order; every safety gate is unchanged. Offline."""
import os, sys, tempfile, threading, time, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import x7_poster as P
from tests.test_x7_latency_t623 import live_env, JPG
from tests.test_x7_poster import mk

if hasattr(P, "_cfg_real"): P.cfg = P._cfg_real


class Parse(unittest.TestCase):
    def test_default_is_3(self):
        self.assertEqual(P.render_concurrency({}), 3)
        self.assertEqual(P.render_concurrency({"X7_RENDER_CONCURRENCY": ""}), 3)
        self.assertEqual(P.render_concurrency({"X7_RENDER_CONCURRENCY": "  "}), 3)

    def test_1_restores_the_old_lock(self):
        self.assertEqual(P.render_concurrency({"X7_RENDER_CONCURRENCY": "1"}), 1)

    def test_2_is_allowed(self):
        self.assertEqual(P.render_concurrency({"X7_RENDER_CONCURRENCY": "2"}), 2)

    def test_invalid_and_out_of_range(self):
        self.assertEqual(P.render_concurrency({"X7_RENDER_CONCURRENCY": "nope"}), 3)
        self.assertEqual(P.render_concurrency({"X7_RENDER_CONCURRENCY": "0"}), 1)
        self.assertEqual(P.render_concurrency({"X7_RENDER_CONCURRENCY": "-2"}), 1)
        self.assertEqual(P.render_concurrency({"X7_RENDER_CONCURRENCY": "99"}), 3)


class Gate(unittest.TestCase):
    def _peak(self, n_jobs, env_n, hold=0.12, rendezvous=None):
        live, peak = [0], [0]; lk = threading.Lock()
        bar = threading.Barrier(rendezvous, timeout=5) if rendezvous else None
        def work():
            with P._RENDER_LK:
                with lk: live[0] += 1; peak[0] = max(peak[0], live[0])
                if bar is not None:
                    try: bar.wait()
                    except threading.BrokenBarrierError: pass
                time.sleep(hold)
                with lk: live[0] -= 1
        with mock.patch.dict(os.environ, {"X7_RENDER_CONCURRENCY": str(env_n)}):
            fs = [P.pool().submit(work) for _ in range(n_jobs)]
            for f in fs: f.result(timeout=20)
        return peak[0]

    def test_default_three_run_together(self):
        self.assertEqual(self._peak(5, 3, rendezvous=3), 3)

    def test_one_serializes(self):
        self.assertEqual(self._peak(4, 1), 1)

    def test_two_caps_at_two(self):
        self.assertEqual(self._peak(4, 2, rendezvous=2), 2)


class PostsStaySafe(unittest.TestCase):
    BUILD = 0.15
    CHECK = 0.08

    def run_batch(self, ids_ranks, xrec_ids=(), image_result="", card_result="", conc="3"):
        calls = {"posted": []}
        def fake_build(it, c, st, opener=None, now=None):
            time.sleep(self.BUILD)
            return {"id": it["id"], "rank": it["r"], "k": "weather", "headline": it["h"],
                    "link": P.story_link(c, it["id"], "weather", 7),
                    "text": "T " + P.story_link(c, it["id"], "weather", 7),
                    "decision": "post", "reasons": [], "scores": {}, "confidence": 95.0,
                    "image": JPG, "image_meta": {"kind": "alert_card"}, "ws": {}, "cluster": "nws|" + it["id"]}
        def ensure(c, b, *a, **k):
            time.sleep(self.CHECK); return image_result(b) if callable(image_result) else image_result
        def publish(c, text, jpg, requests=None):
            calls["posted"].append((time.time(), text)); return str(4000 + len(calls["posted"]))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, live_env(tmp, X7_MIN_GAP_S="0", X7_RENDER_CONCURRENCY=conc)), \
                mock.patch.object(P, "log_event"), mock.patch.object(P, "build", fake_build), \
                mock.patch.object(P, "wait_story_page", lambda c, sid, dl, **k: (True, 0.0, 1)), \
                mock.patch.object(P, "x_recent_wire_ids", lambda *a, **k: set(xrec_ids)), \
                mock.patch.object(P, "x_recent_cached", lambda *a, **k: set()), \
                mock.patch.object(P, "ensure_story_image", ensure), mock.patch.object(P, "card_ready", lambda *a, **k: card_result), \
                mock.patch.object(P, "BURST_GAP_S", 0.0), mock.patch.object(P, "publish", publish), \
                mock.patch.object(P, "deeplink_ready", return_value=True), \
                mock.patch("eq_x_poster.creds", return_value=("oauth1", {"k": 1})):
            P._PENDING.clear(); P._SEEN_AT.clear()
            P.poll_once(items=[], now=time.time())
            fs = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 1))
            items = [dict(mk(i), fs=fs, t=fs, r=r) for i, r in ids_ranks]
            t0 = time.time(); recs = P.offer_batch(items, identified_at=t0 - 1); wall = time.time() - t0
        return recs, calls, wall

    def test_three_posts_in_rank_order_back_to_back(self):
        recs, calls, wall = self.run_batch([("h-a1", 7), ("h-b2", 9), ("h-c3", 8)])
        ids = [t.split("/wire/")[1][:4].rstrip("?") for _, t in calls["posted"]]
        self.assertEqual(ids, ["h-b2", "h-c3", "h-a1"])
        times = [t for t, _ in calls["posted"]]
        self.assertEqual(len(times), 3)
        self.assertGreater(times[1], times[0])
        self.assertGreater(times[2], times[1])
        self.assertLess(wall, 1.0)

    def test_rank_6_never_posts(self):
        recs, calls, wall = self.run_batch([("h-a1", 6), ("h-b2", 7)])
        ids = [t.split("/wire/")[1][:4].rstrip("?") for _, t in calls["posted"]]
        self.assertEqual(ids, ["h-b2"])

    def test_manual_post_still_wins(self):
        recs, calls, wall = self.run_batch([("h-a1", 7), ("h-b2", 9)], xrec_ids={"h-a1"})
        ids = [t.split("/wire/")[1][:4].rstrip("?") for _, t in calls["posted"]]
        self.assertEqual(ids, ["h-b2"])

    def test_duplicate_image_still_blocks(self):
        recs, calls, wall = self.run_batch([("h-a1", 7)], card_result="share image already used (sha) of an earlier post; no duplicate imagery")
        self.assertEqual(calls["posted"], [])

    def test_same_story_twice_posts_once(self):
        recs, calls, wall = self.run_batch([("h-a1", 7), ("h-a1", 7)])
        self.assertEqual(len(calls["posted"]), 1)


if __name__ == "__main__":
    unittest.main()
