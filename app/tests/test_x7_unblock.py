#!/usr/bin/env python3
"""Dec 5 2026 (t602u): why nothing posted to @BLKOUTNTW after #607, and the fixes. Offline: no network, nothing posts."""
import os, sys, tempfile, time, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import x7_poster as P
import story_image as SI


class CardVerdictReachesTheGate(unittest.TestCase):
    CARD = {"score": 8.5, "legible": True, "text_cut_off": False, "muddy": False, "lowercase_b_logo": False, "watermark": False, "credit_text": False,
            "matches_story": True, "notes": "ok"}

    def test_raw_card_verdict_has_no_look_score_so_the_gate_rejected_every_card(self):
        # the bug: story_image.gate reads looks_wonderful, the v6 card verdict only has score (0-10)
        import io
        from PIL import Image
        jpg = io.BytesIO(); Image.new("RGB", (1200, 630), (10, 10, 10)).save(jpg, "JPEG")
        ok, why, _ = SI.gate(jpg.getvalue(), {}, self.CARD)
        self.assertIn("vision: no look score", why)

    def test_mapped_verdict_carries_looks_wonderful(self):
        v = P.card_vision_for_gate(self.CARD)
        self.assertEqual(v["looks_wonderful"], 85.0)
        self.assertFalse(v["watermark_or_logo"] or v["credit_text"])

    def test_flags_map_and_low_score_still_fails_the_gate(self):
        bad = dict(self.CARD, score=6.0, watermark=True)
        v = P.card_vision_for_gate(bad)
        self.assertTrue(v["watermark_or_logo"]); self.assertEqual(v["looks_wonderful"], 60.0)
        self.assertIsNone(P.card_vision_for_gate(None))


class PinFallback(unittest.TestCase):
    def test_own_pin_wins(self):
        self.assertEqual(P.pin_for({"lat": 1.5, "lon": 2.5, "loc": "Fujian, China"}), (1.5, 2.5, "pin"))

    def test_place_without_pin_uses_the_gazetteer_centroid(self):
        lat, lon, src = P.pin_for({"h": "22 dead after truck catches fire inside tunnel in China's Fujian province", "loc": "Fujian, China"})
        self.assertTrue(src.startswith("centroid-")); self.assertTrue(23 < lat < 29 and 115 < lon < 121)

    def test_headline_naming_another_country_gets_no_pin(self):
        lat, lon, why = P.pin_for({"h": "Fire breaks out in Chinese traffic tunnel, killing 22", "loc": "Winnipeg, Manitoba, Canada"})
        self.assertIsNone(lat); self.assertIn("conflicts", why)

    def test_named_city_pins_even_in_a_huge_country(self):
        lat, lon, src = P.pin_for({"h": "Gunman opens fire on Bondi Beach in Sydney", "loc": "Sydney, New South Wales, Australia"})
        self.assertEqual(src, "centroid-city"); self.assertTrue(-35 < lat < -33 and 150 < lon < 152)

    def test_huge_countries_get_no_centroid(self):
        lat, lon, why = P.pin_for({"h": "Blizzard warning for St Lawrence Island", "loc": "St Lawrence Island, USA"})
        self.assertIsNone(lat); self.assertIn("too far", why)

    def test_nothing_to_go_on(self):
        self.assertIsNone(P.pin_for({"h": "x", "loc": ""})[0])


class ScoreCard(unittest.TestCase):
    NOW = 1796339940.0

    def it(self, **kw):
        return dict({"id": "h-1", "h": "22 killed after truck fire in tunnel", "k": "hazard", "fs": "2026-12-03T23:00:00Z"}, **kw)

    def test_fresh_specific_story_with_a_pin_clears_the_gate(self):
        s, parts, v = P.score_card(self.it(), "pin", self.NOW)
        self.assertGreaterEqual(s, 80); self.assertEqual(v, [])

    def test_centroid_still_clears_but_no_pin_does_not(self):
        self.assertGreaterEqual(P.score_card(self.it(), "centroid-state", self.NOW)[0], 80)
        self.assertEqual(P.score_card(self.it(), "none", self.NOW)[2], ["no pin"])


class SeedingNoLongerSwallowsFreshStories(unittest.TestCase):
    NOW = 1796339940.0

    def env(self, tmp):
        return {"X7_STATE": os.path.join(tmp, "x7_state.json"), "X7_ENABLED": "1", "X7_VISION": "0", "X7_NODE": "http://127.0.0.1:9",
                "X_API_KEY": "a", "X_API_SECRET": "b", "X_ACCESS_TOKEN": "c", "X_ACCESS_TOKEN_SECRET": "d"}

    def items(self):
        fresh = {"id": "h-fresh", "t": "2026-12-03T23:00:00Z", "fs": "2026-12-03T23:00:00Z", "h": "x", "r": 7, "k": "hazard"}
        posted = dict(fresh, id="h-posted")
        old = dict(fresh, id="h-old", t="2026-12-03T10:00:00Z", fs="2026-12-03T10:00:00Z")
        return [fresh, posted, old]

    def test_seed_covers_only_old_and_already_posted(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(P, "x_recent_wire_ids", return_value={"h-posted"}):
                out = P.poll_once(items=self.items(), env=self.env(tmp), now=self.NOW)
            self.assertEqual(out["seeded"], 2)
            st = P.load_state(os.path.join(tmp, "x7_state.json"))
            self.assertIn("h-old", str(st["keys"])); self.assertIn("h-posted", str(st["keys"])); self.assertNotIn("h-fresh", str(st["keys"]))

    def test_unreadable_x_seeds_everything(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(P, "x_recent_wire_ids", return_value=None):
                out = P.poll_once(items=self.items(), env=self.env(tmp), now=self.NOW)
            self.assertEqual(out["seeded"], 3)


class Dec5CardAndVisionRetry(unittest.TestCase):
    def test_story_without_a_toll_gets_the_wire_rank_as_its_third_real_row(self):
        import alert_card as AC
        rows = AC.wire_rows({"h": "All hell broke loose as gunman opens fire near Bondi", "loc": "Sydney, New South Wales, Australia", "k": "crime", "r": 7}, 1796400000)
        self.assertEqual([r[0] for r in rows], ["WHEN", "WHERE", "RANK"])
        self.assertEqual(rows[1][1], "Sydney, Australia")
        # below rank 7 nothing is invented
        self.assertEqual(len(AC.wire_rows({"h": "Clashes in the capital", "loc": "Beirut, Lebanon", "k": "unrest", "r": 5}, 1796400000)), 2)

    def test_dark_earth_detector(self):
        import alert_card as AC
        from PIL import Image
        self.assertTrue(AC._dark_earth(Image.new("RGB", (2400, 1260), (3, 6, 12))))
        self.assertFalse(AC._dark_earth(Image.new("RGB", (2400, 1260), (60, 60, 70))))

    def test_vision_retries_a_transient_failure_before_giving_up(self):
        calls = []
        def fake(*a, **k):
            calls.append(1)
            if len(calls) < 2: raise RuntimeError("xAI HTTP 503")
            return '{"score": 8}', 0.01
        c = P.cfg({"X7_VISION": "1", "X7_LEDGER": "0"}); st = P.new_state()
        with mock.patch.object(P, "call_xai", fake), mock.patch.object(P, "_ai_ok", lambda c, st: True), mock.patch("time.sleep", lambda s: None):
            v = P.vision_card(b"x", "story", c, st, None)
        self.assertEqual(v, {"score": 8}); self.assertEqual(len(calls), 2)

    def test_trickling_response_cannot_hold_the_poll_loop(self):
        import io
        class Slow(io.BytesIO):
            def read(self, n=-1):
                time.sleep(0.02); return b"x" * 10
        with self.assertRaises(TimeoutError):
            P.read_deadline(Slow(), 10_000, total_s=0.1)
        self.assertEqual(P.read_deadline(io.BytesIO(b'{"a":1}'), 100, 5), b'{"a":1}')


class ClusterKeyIsPerWarning(unittest.TestCase):
    def test_new_nws_warning_id_or_area_is_a_new_event(self):
        import x7_poster as P
        baylor = {"event": "Tornado Warning", "states": ["TX"], "counties": ["Baylor"], "area": "Baylor, TX",
                  "id": "urn:oid:2.49.0.1.840.0.89401f2ba39ab58a6d422278e0987112ae2028ab.001.1"}
        east = {"event": "Tornado Warning", "states": ["TX"], "counties": ["Cass", "Marion", "Morris"], "area": "3 counties in Northeast Texas",
                "id": "urn:oid:2.49.0.1.840.0.e0134791c4b6e4f9dc5cf34f91dffde3744c255b.001.1"}
        it = {"id": "h-bay", "k": "weather", "h": "Tornado Warning for Baylor, TX", "loc": "Baylor, TX, USA"}
        self.assertNotEqual(P.cluster_key(it, baylor), P.cluster_key(it, east))
        self.assertTrue(P.cluster_key(it, baylor).startswith("nws|id|"))
        self.assertEqual(P.cluster_key(it, baylor), P.cluster_key(it, dict(baylor)))  # same warning is a repeat
        # no id: fall back to event + state + counties, still distinct by area
        baylor.pop("id"); east.pop("id")
        self.assertNotEqual(P.cluster_key(it, baylor), P.cluster_key(it, east))
        self.assertIn("baylor", P.cluster_key(it, baylor))

    def test_nws_pack_keeps_the_alert_id(self):
        import x7_poster as P
        pk = P.nws_pack({"id": "https://api.weather.gov/alerts/urn:oid:2.49.0.1.840.0.abc.001.1",
                         "properties": {"event": "Tornado Warning", "areaDesc": "Baylor, TX", "geocode": {"UGC": ["TXC023"]}}})
        self.assertEqual(pk["id"], "urn:oid:2.49.0.1.840.0.abc.001.1")
        self.assertEqual(pk["counties"], ["Baylor"])

    def test_two_texas_warnings_both_post_when_min_gap_is_zero(self):
        import os, tempfile, unittest
        from unittest import mock
        import x7_poster as P
        from tests.test_x7_poster import env, mk, NOW, JPG
        def build(it, c, st, opener=None, now=None):
            return {"id": it["id"], "rank": 7, "k": "weather", "headline": it["h"], "link": P.map_link(c, it["id"]),
                    "text": "T " + P.map_link(c, it["id"]), "decision": "post", "reasons": [], "scores": {},
                    "confidence": 90.0, "image": JPG, "image_meta": {}, "ws": {},
                    "cluster": "nws|id|" + it["id"]}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, env(tmp, X7_MIN_GAP_S="0")), mock.patch.object(P, "log_event"), \
                mock.patch.object(P, "build", build), mock.patch.object(P, "publish", side_effect=["1", "2"]) as pub, \
                mock.patch("eq_x_poster.creds", return_value=("oauth1", {"k": 1})):
            P.poll_once(items=[], now=NOW)
            out = P.poll_once(items=[mk("h-a1"), mk("h-b2")], now=NOW + 60)
            self.assertEqual(out["posted"], ["1", "2"]); self.assertEqual(pub.call_count, 2)

    def test_manual_timeline_share_of_a_wire_url_is_extracted(self):
        import x7_poster as P
        from unittest import mock
        class R:
            def __init__(self, code, data): self.status_code, self._d = code, data
            def json(self): return self._d
        class Req:
            def get(self, url, headers=None, params=None, timeout=None):
                if url.endswith("/2/users/me"):
                    return R(200, {"data": {"id": "2116699680792776704"}})
                return R(200, {"data": [{"text": "Tornado Warning for Baylor, TX, USA until 4:30PM CST https://t.co/DqNB85Oqzr",
                                         "entities": {"urls": [{"url": "https://t.co/DqNB85Oqzr",
                                                                "expanded_url": "https://blackout.network/wire/h-d2e0f961c6fe31?s=x"}]}}]})
        with mock.patch("eq_x_poster.auth_header", return_value={}), mock.patch("eq_x_poster.oauth1_header", return_value="OAuth x"):
            ids = P.x_recent_wire_ids("oauth1", {"k": 1}, Req())
        self.assertIn("h-d2e0f961c6fe31", ids)


if __name__ == "__main__":
    unittest.main()


class EventDrivenOffer(unittest.TestCase):
    def test_offer_posts_immediately_and_logs_latency_under_60s(self):
        import os, tempfile, time
        from unittest import mock
        import x7_poster as P
        from tests.test_x7_poster import env, mk, NOW, JPG
        def build(it, c, st, opener=None, now=None):
            return {"id": it["id"], "rank": 7, "k": "weather", "headline": it["h"], "link": P.map_link(c, it["id"]),
                    "text": "T " + P.map_link(c, it["id"]), "decision": "post", "reasons": [], "scores": {},
                    "confidence": 90.0, "image": JPG, "image_meta": {"kind": "alert_card"}, "ws": {}, "cluster": "nws|id|" + it["id"]}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, env(tmp, X7_MIN_GAP_S="0")), mock.patch.object(P, "log_event"), \
                mock.patch.object(P, "build", build), mock.patch.object(P, "publish", return_value="42") as pub, \
                mock.patch("eq_x_poster.creds", return_value=("oauth1", {"k": 1})):
            # first offer seeds (empty timeline) then the same item is offered as fresh
            with mock.patch.object(P, "x_recent_wire_ids", return_value=set()):
                t0 = time.time()
                fs = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0 - 5))
                r = P.offer(mk("h-new7", fs=fs, t=fs), identified_at=t0, now=t0)
            self.assertEqual(r["posted"], "42")
            self.assertLess(r["elapsed_s"], 60)
            self.assertEqual(pub.call_count, 1)

    def test_timed_out_vision_keeps_the_alert_card(self):
        import x7_poster as P
        import alert_card as AC
        from unittest import mock
        out = {"id": "h-x", "reasons": [], "ws": {"where": "Baylor, TX", "when": "now"}}
        jpg = b"\xff\xd8" + b"x" * 5000
        meta = {"kind": "A_globe"}
        with mock.patch.object(AC, "card_wire", return_value=(jpg, meta)), mock.patch.object(P.SI, "gate", return_value=(True, [], {})), \
                mock.patch.object(P, "vision_card", return_value=None), mock.patch.object(P, "confidence", return_value=89.0):
            P._card_stage(out, {"id": "h-x", "h": "Tornado Warning", "fs": "2026-12-05T21:47:44Z"}, None, None, None, {}, 89.0, [], P.cfg({"X7_VISION": "1", "X7_LEDGER": "0"}), P.new_state(), 0)
        self.assertEqual(out["decision"], "post")
        self.assertEqual(out["image"], jpg)
        self.assertNotEqual((out.get("image_meta") or {}).get("kind"), "catalog_fallback")
        self.assertTrue(any("vision timed out" in r for r in out["reasons"]))
