#!/usr/bin/env python3
"""t622u: a web deploy (502) or a story-page 500 never blocks a rank 7+ post; our own v6 card that passed the local gate is not held by vision
disagreement (79 hold); an unusable card is rebuilt on a different base. Offline: nothing posts, no network."""
import json, os, sys, time, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import alert_card as AC
import x7_poster as P
from tests.test_x7_card import FIX, IT, SID, cfg, busy_bg, ROWS

NOW = 1796400000.0


def good_card(tag=0):
    img, _ = AC.compose(busy_bg(), "TORNADO WARNING", ROWS)
    return AC.jpeg(img), {"kind": "alert_card", "stats": ROWS, "tag": tag}


class Confidence(unittest.TestCase):
    def stage(self, verdicts, prog=94.0, cards=None):
        out = {"ws": {"where": "x", "when": "y"}, "reasons": []}
        c = cfg(X7_VISION="1")
        with open(FIX) as f: pk = P.nws_pack(json.load(f))
        cards = list(cards or [good_card(0), good_card(1), good_card(2)])
        with mock.patch.object(AC, "card_nws", side_effect=lambda *a, **k: cards.pop(0)) as cn, \
                mock.patch.object(P, "vision_card", side_effect=list(verdicts)) as vc, mock.patch.object(P, "ledger_dup", return_value=None):
            P._card_stage(out, IT, pk, None, None, {}, prog, [], c, P.new_state(), NOW)
        return out, cn, vc

    def test_own_card_is_not_held_by_vision_disagreement(self):
        # Dec 5 7:37 PM ET: programmatic 94 vs vision 79-ish disagreed by > 15 and capped the post at 79 (hold)
        o, _, _ = self.stage([{"score": 10, "legible": True}], prog=84.0)
        self.assertEqual(o["decision"], "post"); self.assertGreaterEqual(o["confidence"], 80.0); self.assertTrue(o["card"])
        o, _, _ = self.stage([{"score": 7.5, "legible": True}], prog=99.0)
        self.assertEqual(o["decision"], "post"); self.assertGreaterEqual(o["confidence"], 80.0)

    def test_own_card_with_vision_timeout_posts_on_the_gate(self):
        o, _, _ = self.stage([None], prog=92.0)
        self.assertEqual(o["decision"], "post"); self.assertTrue(o["card"])

    def test_radar_evidence_score_does_not_hold_a_verified_map_card(self):
        # R-061: the radar/GOES evidence score (Mooringsport: place 92, weak echo, no GOES = 79.0) judges the radar composite, not the map card that posts
        o, _, _ = self.stage([{"score": 9, "legible": True}], prog=76.0)
        self.assertEqual(o["decision"], "post"); self.assertEqual(o["verified"], "map card"); self.assertGreaterEqual(o["confidence"], 80.0)

    def test_text_veto_still_zero(self):
        out = {"ws": {"where": "x", "when": "y"}, "reasons": []}
        with open(FIX) as f: pk = P.nws_pack(json.load(f))
        with mock.patch.object(AC, "card_nws", return_value=good_card()), mock.patch.object(P, "vision_card", return_value={"score": 9}), mock.patch.object(P, "ledger_dup", return_value=None):
            P._card_stage(out, IT, pk, None, None, {}, 94.0, ["text: links"], cfg(X7_VISION="1"), P.new_state(), NOW)
        self.assertEqual(out["confidence"], 0.0); self.assertNotEqual(out["decision"], "post")

    def test_failed_card_is_rebuilt_on_a_different_base_then_posts(self):
        o, cn, vc = self.stage([{"score": 5, "legible": True}, {"score": 8.5, "legible": True}], prog=92.0)
        self.assertEqual(cn.call_count, 2); self.assertEqual(vc.call_count, 2)
        self.assertEqual(o["decision"], "post"); self.assertTrue(o["card"]); self.assertEqual(o["image_meta"]["regen"], 1)
        # the second build is an earlier satellite frame: a different base
        t1 = cn.call_args_list[0].kwargs["when_utc"]; t2 = cn.call_args_list[1].kwargs["when_utc"]
        self.assertGreater((t1 - t2).total_seconds(), 1000)

    def test_regeneration_is_bounded_then_falls_back_to_the_catalog_card(self):
        bad = {"score": 4, "legible": True}
        o, cn, vc = self.stage([bad, bad, bad, bad], prog=92.0)
        self.assertEqual(cn.call_count, 1 + P.CARD_REGEN_MAX)
        self.assertIsNone(o["image"]); self.assertEqual(o["image_meta"]["kind"], "catalog_fallback")

    def test_stock_fallback_keeps_the_80_bar(self):
        o, _, _ = self.stage([{"score": 4}] * 4, prog=92.0)
        self.assertLessEqual(o["confidence"], 85.0)                  # no vision-proven card: min(prog, 85), never lifted by the own-card rule


class Transient(unittest.TestCase):
    def test_classifier(self):
        for why in ("story page does not serve the image: page check failed: HTTPError HTTP Error 500: Internal Server Error",
                    "story page does not serve the image: page check failed: URLError <urlopen error timed out>",
                    "image not registered on the story page: web node 502", "image not registered on the story page: web node 0",
                    "page HTTP 503", "page fetch as Twitterbot failed: HTTPError HTTP Error 502: Bad Gateway",
                    "share image fetch failed: TimeoutError timed out"):
            self.assertTrue(P.transient_web(why), why)
        for why in ("image gate: blur", "web node refused the image (422): bad", "share image already used (near-duplicate of h-x); no duplicate imagery",
                    "page og:image / twitter:image is not the registered image", "share image bytes differ from the registered card", "story link missing or wrong", "", None):
            self.assertFalse(P.transient_web(why), why)


class Outage(unittest.TestCase):
    def setUp(self):
        P._PENDING.clear()
        self.c = cfg(X7_STATE="/tmp/none_t622.json"); self.st = P.new_state()
        self.link = P.story_link(self.c, SID, "weather", 7)
        self.jpg = good_card()[0]
        self.b = {"id": SID, "rank": 7, "fs": NOW - 5, "text": "T " + self.link, "image": self.jpg, "image_meta": {"kind": "alert_card", "sources": []},
                  "headline": "Tornado Warning", "exp_ts": NOW + 3600, "cluster": "k1"}

    def tearDown(self): P._PENDING.clear()

    def publish(self, b, bad_ensure="", bad_card="", now=NOW):
        with mock.patch.object(P, "ensure_story_image", return_value=bad_ensure), mock.patch.object(P, "card_ready", return_value=bad_card), \
                mock.patch.object(P, "publish", return_value="555") as pub, mock.patch.object(P, "save_state"), mock.patch.object(P, "log_event"), \
                mock.patch.object(P, "ledger_add"), mock.patch("eq_x_poster.Ambiguous", Exception, create=True), mock.patch.object(P.time, "time", return_value=now):
            return P._publish_record(self.c, self.st, b, now), pub

    def test_page_500_defers_instead_of_blocking(self):
        r, pub = self.publish(self.b, bad_ensure="story page does not serve the image: page check failed: HTTPError HTTP Error 500: Internal Server Error")
        self.assertIsNone(r); pub.assert_not_called()
        self.assertIn(SID, P._PENDING); self.assertTrue(self.b["_retry"])
        self.assertEqual([p for p in self.st["posts"] if p["status"] == "blocked"], [])           # NOT recorded as blocked

    def test_card_check_502_defers(self):
        r, pub = self.publish(self.b, bad_card="page fetch as Twitterbot failed: HTTPError HTTP Error 502: Bad Gateway")
        self.assertIsNone(r); self.assertIn(SID, P._PENDING)

    def test_real_card_problem_still_blocks(self):
        r, pub = self.publish(self.b, bad_card="share image already used (near-duplicate of h-x); no duplicate imagery")
        self.assertIsNone(r); self.assertNotIn(SID, P._PENDING)
        self.assertEqual(self.st["posts"][-1]["status"], "blocked")

    def test_expired_warning_or_old_story_is_not_deferred(self):
        r, _ = self.publish(dict(self.b, exp_ts=NOW - 1), bad_ensure="image not registered on the story page: web node 502")
        self.assertNotIn(SID, P._PENDING); self.assertEqual(self.st["posts"][-1]["status"], "blocked")
        self.st["posts"].clear()
        r, _ = self.publish(dict(self.b, fs=NOW - 200 * 60), bad_ensure="image not registered on the story page: web node 502")
        self.assertNotIn(SID, P._PENDING)

    def test_alert_over_60s_logged_once(self):
        b = dict(self.b, fs=NOW - 90)
        with mock.patch.object(P, "_log") as lg, mock.patch.object(P, "log_event") as ev:
            self.publish(b, bad_ensure="image not registered on the story page: web node 502")
            self.publish(b, bad_ensure="image not registered on the story page: web node 502")
        alerts = [a for a in lg.call_args_list if "ALERT over 60s" in a[0][0]]
        self.assertEqual(len(alerts), 1)

    def test_retry_posts_as_soon_as_the_page_is_200(self):
        self.publish(self.b, bad_ensure="image not registered on the story page: web node 502")
        out = {"posted": []}
        with mock.patch.object(P, "wait_story_page", return_value=(False, 10.0, 5)), mock.patch.object(P.time, "time", return_value=NOW + 10):   # outage continues: stays pending
            with mock.patch.object(P, "_publish_record") as pr: P._retry_pending(self.c, self.st, True, out, None)
            pr.assert_not_called()
        self.assertIn(SID, P._PENDING); self.assertEqual(out["posted"], [])
        with mock.patch.object(P, "wait_story_page", return_value=(True, 0.4, 1)), mock.patch.object(P.time, "time", return_value=NOW + 30), \
                mock.patch.object(P, "ensure_story_image", return_value=""), mock.patch.object(P, "card_ready", return_value=""), mock.patch.object(P, "publish", return_value="556") as pub, \
                mock.patch.object(P, "save_state"), mock.patch.object(P, "log_event"), mock.patch.object(P, "ledger_add"), mock.patch("eq_x_poster.Ambiguous", Exception, create=True):
            P._retry_pending(self.c, self.st, True, out, None)
        pub.assert_called_once(); self.assertEqual(out["posted"], ["556"]); self.assertNotIn(SID, P._PENDING)
        self.assertEqual(sum(1 for p in self.st["posts"] if p["status"] == "posted"), 1)          # exactly one post, never a double

    def test_pending_dropped_when_the_warning_expires(self):
        self.publish(self.b, bad_ensure="image not registered on the story page: web node 502")
        out = {"posted": []}
        with mock.patch.object(P.time, "time", return_value=NOW + 7200), mock.patch.object(P, "publish") as pub:
            P._retry_pending(self.c, self.st, True, out, None)
        pub.assert_not_called(); self.assertNotIn(SID, P._PENDING)

    def test_dry_run_never_retries(self):
        self.publish(self.b, bad_ensure="image not registered on the story page: web node 502")
        with mock.patch.object(P, "_publish_record") as pr: P._retry_pending(self.c, self.st, False, {"posted": []}, None)
        pr.assert_not_called()


class WireFallback(unittest.TestCase):
    def test_last_good_answer_used_during_an_outage(self):
        c = cfg()
        items = [{"id": "h-aaaaaaaaaaaaaa", "r": 8}]
        import io
        class R(io.BytesIO):
            status = 200
            def __init__(s): super().__init__(json.dumps({"items": items}).encode())
            def __enter__(s): return s
            def __exit__(s, *a): return False
        P._WIRE_LAST.update(t=0.0, items=[])
        self.assertEqual(P.fetch_wire(c, opener=lambda req, timeout=0: R()), items)
        def boom(req, timeout=0): raise OSError("502 Bad Gateway")
        self.assertEqual(P.fetch_wire(c, opener=boom), items)                           # outage: the last good list, not an error
        P._WIRE_LAST["t"] = time.time() - P.WIRE_STALE_S - 5
        with self.assertRaises(OSError): P.fetch_wire(c, opener=boom)                   # too stale: the real error surfaces
        P._WIRE_LAST.update(t=0.0, items=[])


if __name__ == "__main__":
    unittest.main()
