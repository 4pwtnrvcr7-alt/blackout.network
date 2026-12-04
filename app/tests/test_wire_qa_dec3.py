# -*- coding: utf-8 -*-
"""Matt t442u (Dec 3 2026), "QA checks are failing": the four screenshots.
1. Lady Bird Lake body story: Crime (not #WorldAffairs), and its /wire/<id> X card meta + pre-post card check.
2. World of Warcraft "kill ... character" -> not Crime, not on the Wire.   3. Roblox / Epidemic Sound -> not Health, not on the Wire.
4. PS5 / Attack on Titan -> not War & conflict, not on the Wire.   Plus summary boilerplate ("(Picture: ...)", "... Continued Source")."""
from unittest import mock
import os, re, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_qa_gate as QG, wire_block as WB, wire_timeline as WT, wire_check as WC, x_card_check as XC, topic_og

WOW = "Woman asked gamers to kill her husband\u2019s World of Warcraft character so he would go to bed"
ROBLOX = "Roblox partners with Epidemic Sound to bring royalty-free music to games and on-platform creator content"
PS5 = "PS5 games in December: Rayman, Attack on Titan 3 and Path of Exile 2"
PS5_ES = "Juegos de PS5 en diciembre: Rayman, Attack on Titan 3 y Path of Exile 2"
LADY = "Another body recovered from Lady Bird Lake as October death remains unresolved"


class Screenshots(unittest.TestCase):
    _KEYS = ("BN_WIRE_ENTERTAINMENT", "BN_WIRE_BLOCK")

    def setUp(self):
        self._env = {k: os.environ.get(k) for k in self._KEYS}      # other test modules set BN_* switches at import: restore, never clear
        for k in self._KEYS: os.environ.pop(k, None)

    def tearDown(self):
        for k, v in self._env.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v

    def test_gaming_stories_are_rejected(self):
        for t in (WOW, ROBLOX, PS5, PS5_ES):
            self.assertTrue(QG.entertainment_reason(t), t)
            self.assertTrue(WB.title_blocked(t), t)           # wire_block is applied by the hub ingest, the timeline, the pool and the map rows
            self.assertTrue(WB.story_blocked(t, ["Metro"], None), t)

    def test_other_gaming_entertainment_terms(self):
        for t in ("Xbox and Nintendo reveal holiday console bundles", "Steam Deck sale starts today", "Ubisoft delays Rayman Legends again",
                  "Fortnite esports finals draw record crowd", "Elden Ring DLC adds new boss", "Path of Exile 2 patch notes",
                  "Netflix series season finale breaks viewing records", "Attack on Titan anime finale premieres", "Grammys nominees announced",
                  "Chiefs beat Raiders 31-17 in thriller", "Celebrity gossip: red carpet looks from the Met Gala"):
            self.assertTrue(QG.entertainment_reason(t), t)

    def test_real_threats_in_gaming_headlines_still_publish(self):
        for t in ("Roblox hit by data breach exposing 2 million accounts", "Ransomware attack takes Ubisoft servers offline",
                  "Man arrested after killing roommate in dispute over Xbox", "Fortnite streamer swatted as police respond to hoax call",
                  "Roblox sued over child safety and grooming claims, police say", "PlayStation Network outage hits millions of players",
                  "Steam pipe explosion injures three in Manhattan", "Tractor trailer overturns on I-95, two killed"):
            self.assertIsNone(QG.entertainment_reason(t), t)
            self.assertFalse(WB.title_blocked(t), t)

    def test_real_news_with_threat_words_is_untouched(self):
        for t in (LADY, "Russian forces attack Kyiv as Ukraine war escalates", "Epidemic of measles spreads across Texas schools",
                  "Blizzard warning issued for Denver", "Diablo winds fan wildfire in Northern California",
                  "Cyber attack hits hospital network", "'Critical': Feds urge immediate nationwide update to critical cyber systems"):
            self.assertIsNone(QG.entertainment_reason(t), t)

    def test_kill_switch(self):
        os.environ["BN_WIRE_ENTERTAINMENT"] = "0"
        self.assertIsNone(QG.entertainment_reason(WOW))
        self.assertFalse(WB.title_blocked(WOW))

    def test_collisions_never_classify(self):
        # Wire display category (wire_timeline.cat_key), what a stored mislabel would be corrected to
        self.assertNotEqual(WT.cat_key("", WOW, False), "crime")
        self.assertNotEqual(WT.cat_key("", ROBLOX, False), "disease")
        self.assertNotEqual(WT.cat_key("", PS5, False), "conflict")
        self.assertNotEqual(WT.cat_key("", PS5_ES, False), "conflict")
        # the validator's rescue
        self.assertNotEqual(WC.category("disease", ROBLOX), "disease")
        self.assertNotEqual(WC.category("conflict", PS5), "conflict")

    def test_hub_title_rules(self):
        import wire_hub as WH
        self.assertEqual(WH._cat_title(WOW), "")
        self.assertNotEqual(WH._cat_title(ROBLOX), "disease")
        self.assertNotEqual(WH._cat_title(PS5), "war/conflict")
        self.assertEqual(WH._cat_title(LADY), "crime")
        # the hub refuses them at ingestion
        for t in (WOW, ROBLOX, PS5):
            self.assertTrue(WH._reject(t, "", 3, ["metro.co.uk"], False, "Metro"), t)

    def test_lady_bird_lake_is_crime_not_world_affairs(self):
        self.assertEqual(WT.cat_key("other", LADY, False), "crime")
        self.assertEqual(WC.category("other", LADY), "crime")
        for t in ("Body found in Colorado River near downtown", "Human remains found in wooded area, sheriff says",
                  "Unidentified body pulled from creek", "Second body recovered from the lake this year",
                  "Woman found dead at apartment complex", "Suspicious death under investigation in Tulsa"):
            self.assertEqual(WT.cat_key("other", t, False), "crime", t)
        import wire_tags
        tags = wire_tags.subject_tags("crime", LADY)
        self.assertNotIn("WorldAffairs", tags)
        self.assertIn("Crime", tags)

    def test_body_rule_does_not_steal_disasters(self):
        self.assertEqual(WT.cat_key("", "Bodies recovered from earthquake rubble in Turkey", False), "quake")
        self.assertEqual(WT.cat_key("war/conflict", "Bodies found after Russian airstrike on Kharkiv", False), "conflict")

    def test_summary_boilerplate(self):
        s = QG.strip_boilerplate("The wife of a World of Warcraft gamer put a call out (Picture: AFP/Getty Images) A sleep-deprived woman plotted.")
        self.assertNotIn("Picture", s); self.assertNotIn("Getty", s); self.assertIn("A sleep-deprived woman plotted.", s)
        d = QG.strip_boilerplate("Players will also be able to add the music to gameplay clips they share \u2026 Continued Source")
        self.assertNotIn("Continued", d); self.assertNotIn("Source", d); self.assertTrue(d.endswith("share\u2026"))
        for raw in ("Text (Photo: Reuters) more", "Text (Image: Getty) more", "Text [Photo: AP] more", "Story text ... Continued", "Story text ... Source"):
            out = QG.strip_boilerplate(raw)
            self.assertNotRegex(out, r"Photo|Image|Getty|Continued|Source|Reuters|\bAP\b", raw)
        self.assertEqual(QG.strip_boilerplate("The open Source movement grew."), "The open Source movement grew.")
        self.assertEqual(QG.strip_boilerplate(""), "")
        # applied on the Wire serializers
        self.assertNotIn("Picture", WT._sent("A call went out (Picture: AFP/Getty Images) to players.", 200))
        self.assertNotIn("Continued Source", WT._brief("WHAT: Roblox has partnered with Epidemic \u2026 Continued Source").get("what", ""))
        import wire_hub as WH
        self.assertNotIn("Continued Source", WH._txt("<p>royalty-free music \u2026 Continued Source</p>"))

    def test_x_poster_never_posts_gaming(self):
        import wire_x_poster as XP
        c = XP.cfg({})
        self.assertFalse(XP.eligible({"k": "crime", "r": 5, "h": WOW}, c))
        self.assertFalse(XP.eligible({"k": "disease", "r": 6, "h": ROBLOX}, c))
        self.assertTrue(XP.eligible({"k": "crime", "r": 5, "h": "Man arrested after downtown shooting"}, c))

    def test_map_pins_hide_gaming_rows(self):
        import map_pins
        cols = ["title", "place", "prec", "tier", "lat", "lon", "cc", "how", "confidence"]
        rows = [[ROBLOX, "Stockholm, Sweden", "city", "", 59.33, 18.07, "SE", "story place (AI read)", "high"]]
        out, dropped = map_pins.filter_heat_rows(rows, cols)
        self.assertEqual(dropped, 1)
        self.assertFalse(map_pins.row_eligible(out[0], cols))


class XCard(unittest.TestCase):
    PAGE = ('<html><head><meta property="og:image" content="https://blackout.network/og/topic/crime/04.jpg?v=20261202-rect2">'
            '<meta name="twitter:card" content="summary_large_image">'
            '<meta name="twitter:image" content="https://blackout.network/og/topic/crime/04.jpg?v=20261202-rect2"></head></html>')

    def fetcher(self, page=None, status=200, img_status=200, img_s=0.1, img_type="image/jpeg", img=b"x" * 60000, final=None, log=None):
        def f(url, **kw):
            if log is not None: log.append(url)
            if "/og/topic/" in url:
                return {"status": img_status, "type": img_type, "body": img, "url": url, "s": img_s}
            return {"status": status, "type": "text/html", "body": (self.PAGE if page is None else page).encode(), "url": final or url, "s": 0.2}
        return f

    def test_ready(self):
        r = XC.card_ready("https://blackout.network/wire/h-a84fd264980c3e?s=x", fetch=self.fetcher())
        self.assertTrue(r["ok"], r)

    def test_not_ready_cases(self):
        u = "https://blackout.network/wire/h-a84fd264980c3e"
        for kw, frag in ((dict(status=404), "page HTTP 404"), (dict(status=302), "page HTTP 302"),
                         (dict(page="<html><head></head></html>"), "twitter:card"),
                         (dict(page=self.PAGE.replace("summary_large_image", "summary")), "twitter:card"),
                         (dict(page=self.PAGE.replace("/og/topic/crime/04.jpg?v=20261202-rect2", "/static/share-logo-1200.png")), "banned"),
                         (dict(img_status=404), "image HTTP 404"), (dict(img_s=9.0), "slow"), (dict(img_type="text/html"), "image type"),
                         (dict(img=b""), "image size"), (dict(final="https://example.com/x"), "redirected")):
            r = XC.card_ready(u, fetch=self.fetcher(**kw))
            self.assertFalse(r["ok"], kw)
            self.assertTrue(any(frag in x for x in r["reasons"]), (kw, r))

    def test_wait_ready_retries_then_posts(self):
        calls = {"n": 0}
        good = self.fetcher()
        def flaky(url, **kw):
            if "/og/topic/" not in url:
                calls["n"] += 1
                if calls["n"] < 3: return {"status": 404, "type": "", "body": b"", "url": url, "s": 0.1}
            return good(url)
        slept = []
        r = XC.wait_ready("https://blackout.network/wire/h-x", tries=4, pause_s=1, fetch=flaky, sleep=slept.append)
        self.assertTrue(r["ok"]); self.assertEqual(r["tries"], 3); self.assertEqual(slept, [1, 1])
        r = XC.wait_ready("https://blackout.network/wire/h-x", tries=2, pause_s=1, fetch=self.fetcher(status=404), sleep=lambda s: None)
        self.assertFalse(r["ok"]); self.assertEqual(r["tries"], 2)

    def test_checker_never_raises(self):
        def boom(url, **kw): raise RuntimeError("x")
        self.assertFalse(XC.card_ready("https://blackout.network/wire/h-x", fetch=boom)["ok"])

    def test_wire_page_always_has_card_meta(self):
        import og
        for story_id, cat, title in (("h-a84fd264980c3e", "other", LADY), ("h-00000000000000", "", ""), ("0123456789abcdef", "weird-unknown", "Anything")):
            m = og.tags(title=title or "BLACKOUT.NETWORK", desc="d", url="https://blackout.network/wire/" + story_id, story_id=story_id, rank=3, category=cat, og_type="article")
            self.assertIn('name="twitter:card" content="summary_large_image"', m)
            self.assertRegex(m, r'name="twitter:image" content="https://blackout\.network/og/topic/[a-z]+/(?:[a-z0-9]+/)?\d\d\.jpg\?v=')
            self.assertRegex(m, r'property="og:image" content="https://blackout\.network/og/topic/')
            self.assertNotIn("share-logo", m)
        self.assertIn("/og/topic/crime/", topic_og.story_image_url("h-a84fd264980c3e", category="other", title=LADY))

    def test_card_cache_holds_the_whole_catalog_and_prewarms(self):
        self.assertGreaterEqual(topic_og._CACHE_MAX, 200)       # 20 topics x <=10 variants = 195
        # Dec 3 2026 (t447u): cards baked into the image need no prewarm (a request is a file read), so exercise the render path with no baked set.
        import tempfile, pathlib
        _empty = tempfile.TemporaryDirectory(); _bk = mock.patch.object(topic_og, "BAKED_DIR", pathlib.Path(_empty.name)); _bk.start(); self.addCleanup(_bk.stop); self.addCleanup(_empty.cleanup)
        topic_og._BAKED_VER.clear(); self.addCleanup(topic_og._BAKED_VER.clear)
        topic_og._CACHE.clear()
        n = topic_og.prewarm(step_s=0, stop=lambda: len(topic_og._CACHE) >= 3)
        self.assertGreaterEqual(len(topic_og._CACHE), 3)
        topic_og._CACHE.clear()
        t0 = __import__("time").time()
        topic_og.prewarm(step_s=0.01, stop=lambda: len(topic_og._CACHE) >= 2, max_backoff=3)   # the yielding path runs and is bounded
        self.assertGreaterEqual(len(topic_og._CACHE), 2); self.assertLess(__import__("time").time() - t0, 30)
        os.environ["BN_OG_PREWARM"] = "0"
        try:
            self.assertIsNone(topic_og.start_prewarm())
        finally:
            os.environ.pop("BN_OG_PREWARM", None)


if __name__ == "__main__":
    unittest.main()
