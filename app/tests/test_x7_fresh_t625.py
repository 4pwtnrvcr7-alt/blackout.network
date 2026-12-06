#!/usr/bin/env python3
"""t625u (Dec 5 2026, Matt's 60 s rule): (1) the web hands x7 each rank 7+ story through the signed fresh feed; (2) the image registration + card check of every story
in a batch run in parallel with the others' builds, while the posts stay sequential, in rank order, with every gate unchanged. Offline."""
import os, sys, tempfile, threading, time, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import x7_poster as P
from tests.test_x7_latency_t623 import live_env, JPG
from tests.test_x7_poster import mk

if hasattr(P, "_cfg_real"): P.cfg = P._cfg_real


class Pipelined(unittest.TestCase):
    BUILD = 0.5
    CHECK = 1.0

    def run_batch(self, ids_ranks, xrec_ids=(), image_result="", card_result="", prep_env="1", check_sleep=None):
        B, K = self.BUILD, (self.CHECK if check_sleep is None else check_sleep)
        calls = {"image": [], "card": [], "posted": []}
        def fake_build(it, c, st, opener=None, now=None):
            time.sleep(B)
            return {"id": it["id"], "rank": it["r"], "k": "weather", "headline": it["h"], "link": P.story_link(c, it["id"], "weather", 7), "text": "T " + P.story_link(c, it["id"], "weather", 7),
                    "decision": "post", "reasons": [], "scores": {}, "confidence": 95.0, "image": JPG, "image_meta": {"kind": "alert_card"}, "ws": {}, "cluster": "nws|" + it["id"]}
        def ensure(c, b, *a, **k):
            time.sleep(K); calls["image"].append((b["id"], threading.current_thread().name)); return image_result(b) if callable(image_result) else image_result
        def card(c, link, sha=None, *a, **k):
            calls["card"].append(link); return card_result
        def publish(c, text, jpg, requests=None):
            calls["posted"].append(text); return str(3000 + len(calls["posted"]))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, live_env(tmp, X7_MIN_GAP_S="0", X7_PREPARE=prep_env)), mock.patch.object(P, "log_event"), \
                mock.patch.object(P, "build", fake_build), mock.patch.object(P, "wait_story_page", lambda c, sid, dl, **k: (True, 0.0, 1)), \
                mock.patch.object(P, "x_recent_wire_ids", lambda *a, **k: set(xrec_ids)), mock.patch.object(P, "x_recent_cached", lambda *a, **k: set()), \
                mock.patch.object(P, "ensure_story_image", ensure), mock.patch.object(P, "card_ready", card), mock.patch.object(P, "BURST_GAP_S", 0.0), \
                mock.patch.object(P, "publish", publish), mock.patch.object(P, "deeplink_ready", return_value=True), \
                mock.patch("eq_x_poster.creds", return_value=("oauth1", {"k": 1})):
            P._PENDING.clear(); P._SEEN_AT.clear()
            P.poll_once(items=[], now=time.time())
            fs = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 1))
            items = [dict(mk(i), fs=fs, t=fs, r=r) for i, r in ids_ranks]
            t0 = time.time(); recs = P.offer_batch(items, identified_at=t0 - 1); wall = time.time() - t0
        return recs, calls, wall

    def test_three_stories_checks_overlap_posts_in_rank_order(self):
        recs, calls, wall = self.run_batch([("h-a1", 7), ("h-b2", 9), ("h-c3", 8)])
        self.assertEqual(len(calls["posted"]), 3)
        self.assertEqual([t.split("/wire/")[1][:4].rstrip("?") for t in calls["posted"]], ["h-b2", "h-c3", "h-a1"])      # rank 9, 8, 7
        self.assertLess(wall, self.BUILD + self.CHECK + 0.9)             # builds AND checks overlap; one after the other would be 3 x 1.5 s
        self.assertEqual(len(calls["image"]), 3)                         # each story registered its own image exactly once

    def test_switch_off_runs_the_checks_in_order(self):
        recs, calls, wall = self.run_batch([("h-a1", 7), ("h-b2", 9), ("h-c3", 8)], prep_env="0")
        self.assertEqual(len(calls["posted"]), 3)
        self.assertGreater(wall, self.BUILD + 3 * self.CHECK - 0.3)
        self.assertEqual(len(calls["image"]), 3)

    def test_hard_refusal_in_the_parallel_check_blocks_the_post(self):
        recs, calls, wall = self.run_batch([("h-a1", 7), ("h-b2", 9)], image_result=lambda b: "image gate: too small" if b["id"] == "h-a1" else "", check_sleep=0.1)
        self.assertEqual(len(calls["posted"]), 1)
        self.assertIn("h-b2", calls["posted"][0])
        self.assertEqual(len(calls["image"]), 2)                         # the refusal was reused, not re-run

    def test_transient_web_error_is_rerun_in_order_then_posts(self):
        n = {"i": 0}
        def flaky(b):
            n["i"] += 1
            return "web node 502" if n["i"] == 1 else ""
        recs, calls, wall = self.run_batch([("h-a1", 7)], image_result=flaky, check_sleep=0.05)
        self.assertEqual(len(calls["posted"]), 1)
        self.assertEqual(n["i"], 2)

    def test_manual_post_on_x_still_wins_after_the_parallel_check(self):
        recs, calls, wall = self.run_batch([("h-a1", 7), ("h-b2", 9)], xrec_ids={"h-a1"}, check_sleep=0.05)
        self.assertEqual(len(calls["posted"]), 1)
        self.assertIn("h-b2", calls["posted"][0])

    def test_card_check_failure_blocks_even_when_image_is_fine(self):
        recs, calls, wall = self.run_batch([("h-a1", 7)], card_result="share image already used (sha) of an earlier post; no duplicate imagery", check_sleep=0.05)
        self.assertEqual(calls["posted"], [])


class FreshFeed(unittest.TestCase):
    def setUp(self):
        P.FRESH.update(since=100.0, n=0, last=None); P._FRESH_TR.clear()

    def test_step_offers_new_rank7_items_and_advances_since(self):
        sent = []
        def caller(c, path, payload, timeout=30):
            sent.append((path, payload["since"]))
            return {"now": 1.0, "items": [{"id": "h-1", "item": mk("h-1", r=7), "tr": {"accepted": 190.0, "released": 192.0, "listed": 194.0, "page_ok": True}},
                                          {"id": "h-2", "item": mk("h-2", r=5), "tr": {"accepted": 190.0, "released": 192.0, "listed": 195.0}}]}
        got = []
        with mock.patch.dict(os.environ, live_env(tempfile.mkdtemp(), X7_FRESH_COALESCE_S="0")):
            P.fresh_step(P.cfg(), caller=caller, offerer=lambda items: got.append([i["id"] for i in items]) or ["rec"])
        self.assertEqual(sent, [("/internal/x7/fresh", 100.0)])
        self.assertEqual(got, [["h-1"]])                                  # rank 5 is never offered
        self.assertEqual(P.FRESH["since"], 195.0)
        self.assertEqual(P._FRESH_TR["h-1"]["released"], 192.0)

    def test_burst_siblings_are_collected_into_one_batch(self):
        calls = []
        def caller(c, path, payload, timeout=30):
            calls.append(payload["wait"])
            if len(calls) == 1: return {"items": [{"id": "h-1", "item": mk("h-1", r=8), "tr": {"listed": 200.0}}]}
            return {"items": [{"id": "h-2", "item": mk("h-2", r=7), "tr": {"listed": 200.2}}, {"id": "h-1", "item": mk("h-1", r=8), "tr": {"listed": 200.0}}]}
        got = []
        with mock.patch.dict(os.environ, live_env(tempfile.mkdtemp(), X7_FRESH_COALESCE_S="0.05")):
            P.fresh_step(P.cfg(), caller=caller, offerer=lambda items: got.append([i["id"] for i in items]) or [])
        self.assertEqual(got, [["h-1", "h-2"]])                           # one offer, no duplicate
        self.assertEqual(calls[1], 0.0)                                   # the second read does not long-poll
        self.assertEqual(P.FRESH["since"], 200.2)

    def test_empty_round_offers_nothing(self):
        called = []
        with mock.patch.dict(os.environ, live_env(tempfile.mkdtemp())):
            out = P.fresh_step(P.cfg(), caller=lambda *a, **k: {"now": 1.0, "items": []}, offerer=lambda items: called.append(items))
        self.assertEqual((out, called), ([], []))

    def test_web_error_propagates_so_the_loop_backs_off(self):
        def boom(*a, **k): raise OSError("web down")
        with mock.patch.dict(os.environ, live_env(tempfile.mkdtemp())):
            with self.assertRaises(OSError): P.fresh_step(P.cfg(), caller=boom)

    def test_latency_breakdown_has_the_web_stages(self):
        P._FRESH_TR["h-1"] = {"accepted": 1000.0, "released": 1003.0, "listed": 1004.5}
        logs = []
        now = time.time()
        b = {"id": "h-1", "fs": now - 20, "t_seen": now - 18, "t_build0": now - 17, "t_built": now - 8, "t_pub0": now - 7, "confidence": 90}
        with mock.patch.dict(os.environ, live_env(tempfile.mkdtemp())), mock.patch.object(P, "_log", logs.append), mock.patch.object(P, "log_event") as le:
            P._latency(P.cfg(), b, "99")
        st = le.call_args[0][1]["stages"]
        self.assertEqual((st["hub_wait"], st["web_list"]), (3.0, 1.5))
        self.assertIn("to_seen", st)


if __name__ == "__main__":
    unittest.main()
