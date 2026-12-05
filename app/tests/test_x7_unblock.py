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
            if len(calls) < 3: raise RuntimeError("xAI HTTP 503")
            return '{"score": 8}', 0.01
        c = P.cfg({"X7_VISION": "1"}); st = P.new_state()
        with mock.patch.object(P, "call_xai", fake), mock.patch.object(P, "_ai_ok", lambda c, st: True), mock.patch("time.sleep", lambda s: None):
            v = P.vision_card(b"x", "story", c, st, None)
        self.assertEqual(v, {"score": 8}); self.assertEqual(len(calls), 3)

    def test_trickling_response_cannot_hold_the_poll_loop(self):
        import io
        class Slow(io.BytesIO):
            def read(self, n=-1):
                time.sleep(0.02); return b"x" * 10
        with self.assertRaises(TimeoutError):
            P.read_deadline(Slow(), 10_000, total_s=0.1)
        self.assertEqual(P.read_deadline(io.BytesIO(b'{"a":1}'), 100, 5), b'{"a":1}')


if __name__ == "__main__":
    unittest.main()
