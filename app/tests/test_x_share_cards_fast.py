"""Dec 3 2026 (Matt t447u/t448u): a "Post on X" share must get its image card every time.

Root cause: Twitterbot's crawl of /wire/<id> and of /og/topic/<t>/<nn>.jpg waited on request-time work (a full api_state board build, and a
4096x4096 decode + LANCZOS resize + JPEG encode per card) on the 1-vCPU web service at ~100% CPU, so X gave up and posted the link with no image.

Run: cd app && NEWSLETTER_NO_WORKER=1 python3 -m unittest tests.test_x_share_cards_fast -v
"""
from __future__ import annotations

import io, os, tempfile, time, unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import topic_og
import wire_v2


class BakedCards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.picks = [("uap", 6), ("crime", 8), ("cyber", 8), ("quake", 3)]
        for k, v in cls.picks:
            p = cls.dir / k / f"{v:02d}.jpg"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(topic_og.frame_jpeg(topic_og._read_source(topic_og._load_sources()[k][v - 1])))
        (cls.dir / "VERSION").write_text(topic_og.VERSION + "\n")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _use_baked(self):
        topic_og._CACHE.clear()
        topic_og._BAKED_VER.clear()
        return mock.patch.object(topic_og, "BAKED_DIR", self.dir)

    def test_baked_card_is_served_without_decoding_or_resizing(self):
        with self._use_baked(), mock.patch.object(topic_og, "frame_jpeg", side_effect=AssertionError("PIL framing ran in a request")), \
                mock.patch.object(topic_og, "_read_source", side_effect=AssertionError("4096px source was read in a request")):
            for k, v in self.picks:
                t0 = time.perf_counter()
                code, body, ct = topic_og.handle_get(f"/og/topic/{k}/{v:02d}.jpg")
                dt = time.perf_counter() - t0
                self.assertEqual((code, ct), (200, "image/jpeg"), (k, v))
                self.assertLess(dt, 0.2, (k, v, dt))
                self.assertLess(len(body), 300 * 1024, (k, v, len(body)))
                im = Image.open(io.BytesIO(body))
                self.assertEqual((im.format, im.size), ("JPEG", (1200, 630)))

    def test_baked_bytes_are_identical_to_the_framed_card(self):
        """Same bytes (so same ETag) as the request-time render the X / Cloudflare caches already hold."""
        with self._use_baked():
            for k, v in self.picks:
                want = topic_og.frame_jpeg(topic_og._read_source(topic_og._load_sources()[k][v - 1]))
                self.assertEqual(topic_og.render_bytes(k, v), want, (k, v))

    def test_stale_baked_version_is_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "VERSION").write_text("old-version\n")
            (Path(d) / "crime").mkdir()
            (Path(d) / "crime" / "08.jpg").write_bytes(b"\xff\xd8" + b"0" * 5000)
            topic_og._CACHE.clear(); topic_og._BAKED_VER.clear()
            with mock.patch.object(topic_og, "BAKED_DIR", Path(d)):
                self.assertIsNone(topic_og.baked_bytes("crime", 8))
                body = topic_og.render_bytes("crime", 8)       # falls back to framing
                self.assertEqual(Image.open(io.BytesIO(body)).size, (1200, 630))
        topic_og._CACHE.clear(); topic_og._BAKED_VER.clear()

    def test_missing_baked_file_falls_back_to_framing(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(topic_og, "BAKED_DIR", Path(d)):
            topic_og._CACHE.clear(); topic_og._BAKED_VER.clear()
            code, body, ct = topic_og.handle_get("/og/topic/crime/02.jpg")
            self.assertEqual(code, 200)
            self.assertEqual(Image.open(io.BytesIO(body)).size, (1200, 630))
        topic_og._CACHE.clear(); topic_og._BAKED_VER.clear()

    def test_prewarm_plan_skips_baked_cards(self):
        with self._use_baked(), mock.patch.object(topic_og, "render_bytes", return_value=b"x") as rb:
            topic_og.prewarm(step_s=0)
            called = {c.args for c in rb.call_args_list}
            for pick in self.picks:
                self.assertNotIn(pick, called)


class CrawlerPage(unittest.TestCase):
    CID = "h-87ce818d094163"
    UA = "Twitterbot/1.0"

    def setUp(self):
        wire_v2._LIGHT.clear(); wire_v2._LIGHT_INFL.clear()
        self.page = ('<html><head><meta property="og:image" content="https://blackout.network/og/topic/uap/06.jpg?v=%s">'
                     '<meta name="twitter:card" content="summary_large_image"></head></html>' % topic_og.VERSION)

    def test_social_ua_detection(self):
        for ua in ("Twitterbot/1.0", "facebookexternalhit/1.1", "Slackbot-LinkExpanding 1.0", "Mozilla/5.0 (compatible; Discordbot/2.0)", "WhatsApp/2.23"):
            self.assertTrue(wire_v2.is_social_crawler(ua), ua)
        for ua in ("", None, "Mozilla/5.0 (iPhone) Safari", "Googlebot/2.1", "bingbot/2.0"):
            self.assertFalse(wire_v2.is_social_crawler(ua), ua)

    def test_twitterbot_gets_cached_page_and_never_starts_a_board_build(self):
        calls = []
        def light(cid, redirect=True):
            calls.append((cid, redirect)); return self.page
        with mock.patch.object(wire_v2, "_light_story", side_effect=light), mock.patch.object(wire_v2, "_pool", side_effect=AssertionError("board build queued for a social crawler")):
            wire_v2._C.pop(self.CID, None)
            for _ in range(5):
                t0 = time.perf_counter()
                r = wire_v2.handle(f"/wire/{self.CID}", {"s": ["x"]}, headers={"user-agent": self.UA})
                self.assertLess(time.perf_counter() - t0, 0.5)
                self.assertEqual(r[0], 200)
                self.assertIn("summary_large_image", r[1])
        self.assertEqual(calls, [(self.CID, False)])     # built once, no redirect for a social crawler

    def test_stale_page_is_served_at_once_and_refreshed_in_background(self):
        wire_v2._LIGHT[self.CID] = (time.time() - wire_v2._LIGHT_FRESH - 5, self.page)
        done = []
        def light(cid, redirect=True):
            done.append(1); time.sleep(0.3); return self.page + "<!--new-->"
        with mock.patch.object(wire_v2, "_light_story", side_effect=light):
            t0 = time.perf_counter()
            r = wire_v2.handle(f"/wire/{self.CID}", {}, headers={"user-agent": self.UA})
            self.assertLess(time.perf_counter() - t0, 0.2)       # did not wait for the refresh
            self.assertEqual(r[1], self.page)
            time.sleep(0.6)
        self.assertEqual(done, [1])
        self.assertTrue(wire_v2._LIGHT[self.CID][1].endswith("<!--new-->"))

    def test_unknown_story_is_not_cached_and_falls_through(self):
        with mock.patch.object(wire_v2, "_light_story", return_value=None):
            self.assertIsNone(wire_v2.light_cached("h-ffffffffffffff"))
            self.assertNotIn("h-ffffffffffffff", wire_v2._LIGHT)

    def test_light_story_has_no_redirect_for_social_crawlers(self):
        fake = {"title": "Elon Musk makes unexpected revelation about aliens", "rank": 3, "brief": "WHAT: Aliens could watch us from afar.", "category": "UFO/UAP"}
        with mock.patch("story.load", return_value=(fake, [])):
            soc = wire_v2._light_story(self.CID, redirect=False)
            hum = wire_v2._light_story(self.CID, redirect=True)
        for h in (soc, hum):
            self.assertIn('name="twitter:card" content="summary_large_image"', h)
            self.assertIn('property="og:image" content="https://blackout.network/og/topic/', h)
            self.assertIn('property="og:image:width" content="1200"', h)
            self.assertIn('property="og:image:height" content="630"', h)
            self.assertNotIn("share-logo", h)
        self.assertNotIn("http-equiv", soc)
        self.assertNotIn("location.replace", soc)
        self.assertIn("http-equiv", hum)

    def test_warm_share_builds_page_and_card_and_rejects_bad_ids(self):
        self.assertFalse(wire_v2.warm_share("../etc/passwd"))
        self.assertFalse(wire_v2.warm_share(""))
        with mock.patch.object(wire_v2, "_light_story", return_value=self.page), mock.patch.object(topic_og, "render_bytes", return_value=b"x") as rb:
            self.assertTrue(wire_v2.warm_share(self.CID))
            rb.assert_called_once_with("uap", 6)
        self.assertIn(self.CID, wire_v2._LIGHT)


class NewestWarm(unittest.TestCase):
    def setUp(self):
        wire_v2._LIGHT.clear(); wire_v2._LIGHT_INFL.clear()

    def test_loop_builds_newest_hub_stories_once_and_skips_archive_rows(self):
        import wire_timeline as WT
        items = [{"id": f"h-{i:014x}", "t": f"2026-12-03T10:{i:02d}:00Z"} for i in range(1, 21)] + [{"id": "h-aaaaaaaaaaaaaa", "t": "2026-12-03T23:00:00Z", "a": 1}]
        built = []
        def light(cid, redirect=True):
            built.append(cid); return "<html>og</html>"
        class Stop(Exception): pass
        sleeps = []
        def fake_sleep(x):
            sleeps.append(x)
            if len(sleeps) > 40: raise Stop()
        with mock.patch.dict(WT._POOL, {"items": items}), mock.patch.object(wire_v2, "_light_story", side_effect=light), \
                mock.patch.object(wire_v2.time, "sleep", side_effect=fake_sleep):
            with self.assertRaises(Stop):
                wire_v2._xwarm_loop(delay_s=0, gap_s=0, newest=5, every_s=0)
        self.assertEqual(built, [f"h-{i:014x}" for i in range(20, 15, -1)])   # newest 5 only, archive row never, each built once across passes
        self.assertNotIn("h-aaaaaaaaaaaaaa", built)

    def test_kill_switch(self):
        with mock.patch.dict(os.environ, {"BN_XWARM": "0"}):
            wire_v2._XW["started"] = False
            self.assertIsNone(wire_v2.start_xwarm())


if __name__ == "__main__":
    unittest.main()
