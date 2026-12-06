#!/usr/bin/env python3
"""t624u (Dec 5 2026): a scanner cycle that finds several rank 7+ stories at once (tornado outbreak) offers them TOGETHER, so their builds overlap instead of
queueing one behind the other. Same safety as the single offer: seen / on-X / ineligible are skipped, a manual post wins, no double post. Offline."""
import os, sys, tempfile, time, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import x7_poster as P
from tests.test_x7_latency_t623 import live_env, JPG
from tests.test_x7_poster import mk

if hasattr(P, "_cfg_real"): P.cfg = P._cfg_real


class OfferBatch(unittest.TestCase):
    BUILD = 0.8

    def run_offer(self, ids, xrec_ids=(), seen=(), r=7):
        B = self.BUILD
        def fake_build(it, c, st, opener=None, now=None):
            time.sleep(B)
            return {"id": it["id"], "rank": 7, "k": "weather", "headline": it["h"], "link": P.story_link(c, it["id"], "weather", 7), "text": "T " + P.story_link(c, it["id"], "weather", 7),
                    "decision": "post", "reasons": [], "scores": {}, "confidence": 95.0, "image": JPG, "image_meta": {"kind": "alert_card"}, "ws": {}, "cluster": "nws|" + it["id"]}
        posted, xcalls = [], [0]
        def xrec(kind, cr, requests=None, n=50): xcalls[0] += 1; return set(xrec_ids)
        def publish(c, text, jpg, requests=None): posted.append(text); return str(2000 + len(posted))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, live_env(tmp, X7_MIN_GAP_S="0")), mock.patch.object(P, "log_event"), \
                mock.patch.object(P, "build", fake_build), mock.patch.object(P, "wait_story_page", lambda c, sid, dl, **k: (True, 0.0, 1)), \
                mock.patch.object(P, "x_recent_wire_ids", xrec), mock.patch.object(P, "x_recent_cached", lambda *a, **k: set()), \
                mock.patch.object(P, "ensure_story_image", lambda *a, **k: ""), mock.patch.object(P, "card_ready", lambda *a, **k: ""), \
                mock.patch.object(P, "publish", publish), mock.patch.object(P, "deeplink_ready", return_value=True), \
                mock.patch("eq_x_poster.creds", return_value=("oauth1", {"k": 1})):
            P._PENDING.clear(); P._SEEN_AT.clear()
            P.poll_once(items=[], now=time.time())                                    # first boot seed
            if seen:
                st = P.load_state(P.cfg()["state"])
                for i in seen: st["keys"]["i:" + i] = int(time.time())
                P.save_state(P.cfg()["state"], st)
            fs = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 1))
            items = [dict(mk(i), fs=fs, t=fs, r=r) for i in ids]
            t0 = time.time(); recs = P.offer_batch(items, identified_at=t0 - 1); wall = time.time() - t0
        return recs, posted, wall, xcalls[0]

    def test_three_warnings_build_at_once_and_all_post(self):
        recs, posted, wall, x = self.run_offer(["h-a1", "h-b2", "h-c3"])
        self.assertEqual(len(posted), 3)
        self.assertEqual([r["decision"] for r in recs], ["posted"] * 3); self.assertTrue(all(r["posted"] for r in recs))
        self.assertLess(wall, 3 * self.BUILD - 0.4)                                   # serial offers would be >= 3 builds back to back
        self.assertEqual(x, 1 + 1 + 3)                                               # first-boot seed + ONE batch pre-check read + one fresh manual-post read per story (serial offers: 1 + 3 x 2)

    def test_manual_post_and_seen_story_are_skipped_the_rest_posts(self):
        recs, posted, wall, x = self.run_offer(["h-a1", "h-b2", "h-c3"], xrec_ids={"h-a1"}, seen=["h-b2"])
        by = {r["id"]: r for r in recs}
        self.assertEqual(by["h-a1"]["decision"], "skip"); self.assertEqual(by["h-b2"]["decision"], "skip"); self.assertEqual(by["h-c3"]["decision"], "posted")
        self.assertEqual(len(posted), 1)

    def test_same_batch_twice_never_double_posts(self):
        recs, posted, wall, x = self.run_offer(["h-a1", "h-a1"])
        self.assertEqual(len(posted), 1)

    def test_below_rank_7_never_posts(self):
        recs, posted, wall, x = self.run_offer(["h-a1"], r=6)
        self.assertEqual(posted, [])

    def test_offer_fresh_uses_the_batch(self):
        with mock.patch.object(P, "fetch_wire", return_value=[mk("h-a1", r=7), mk("h-b2", r=3)]), mock.patch.object(P, "offer_batch", return_value=["x"]) as ob:
            out = P.offer_fresh(identified_at=1.0)
        self.assertEqual(out, ["x"]); self.assertEqual([i["id"] for i in ob.call_args[0][0]], ["h-a1"])     # only rank 7+ are offered

    def test_memory_is_handed_back_after_a_batch_and_never_raises(self):
        with mock.patch("gc.collect", side_effect=RuntimeError("x")):
            P._release_memory()
        with mock.patch.object(P, "_release_memory") as rm:
            self.run_offer(["h-a1"])
        self.assertTrue(rm.called)


if __name__ == "__main__":
    unittest.main()
