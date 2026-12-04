"""Caption-title quality gate (t482u): no photo captions or alt text as headlines."""
import os, sys, sqlite3, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import headline_quality as HQ
import wire_hub as WH
import wire_check as WC


TVN_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:media="http://search.yahoo.com/mrss/" version="2.0">
  <channel>
    <title>TVN Panama</title>
    <item>
      <title><![CDATA[El petroleo cae tras repunte por las tensiones en Medio Oriente]]></title>
      <link><![CDATA[https://www.tvn-2.com/mundo/petroleo-cae-repunte-tensiones-medio-oriente_1_2273927.html]]></link>
      <description><![CDATA[El precio del barril de Brent del Mar del Norte para entrega en febrero cayo un 2,51%, hasta los 92,94 dolares.]]></description>
      <guid isPermaLink="true"><![CDATA[https://www.tvn-2.com/mundo/petroleo-cae-repunte-tensiones-medio-oriente_1_2273927.html]]></guid>
      <pubDate><![CDATA[Fri, 04 Dec 2026 04:00:12 +0000]]></pubDate>
      <media:content url="https://example.com/pump.webp" type="image/jpeg"/>
      <media:title><![CDATA[Una bomba extractora de petroleo .]]></media:title>
      <media:thumbnail url="https://example.com/pump.webp"/>
    </item>
    <item>
      <title><![CDATA[A second real headline about a storm warning]]></title>
      <link>https://www.tvn-2.com/other.html</link>
      <description>Rain is falling.</description>
      <media:title>A photo of a palm tree.</media:title>
    </item>
  </channel>
</rss>
"""

SUMMARY = "The price of a barrel of North Sea Brent for delivery in February fell 2.51%, to $92.94."
QUAKES = "M 5.3 earthquake off the coast of Panama"
USN = "USN-9527-1: rsyslog vulnerabilities"
POLICE = "Spokane Police respond to 'possible shooting' along N. Hogan St."
STORM = "A powerful storm drenched Southern California on Tuesday evening."
MPOX = "Bangladesh detects first Mpox case"
TORNADO = "Tornado risk increases this weekend"
BOMB = "A bomb exploded on a bus in Baghdad, killing 12"
BOMBA_ES = "Una bomba exploto en una estacion de Madrid"


class RssMediaTitle(unittest.TestCase):
    def test_item_title_wins_over_media_title(self):
        items = WH._rss_items(TVN_RSS)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["title"], "El petroleo cae tras repunte por las tensiones en Medio Oriente")
        self.assertNotIn("bomba extractora", items[0]["title"].lower())
        self.assertNotEqual(items[0]["title"].lower(), "una bomba extractora de petroleo .")
        self.assertIn("Brent", items[0].get("desc") or "")
        self.assertEqual(items[1]["title"], "A second real headline about a storm warning")
        self.assertNotIn("palm tree", items[1]["title"])

    def test_media_title_only_feed_does_not_use_the_caption(self):
        xml = b"""<?xml version="1.0"?>
        <rss xmlns:media="http://search.yahoo.com/mrss/" version="2.0"><channel>
        <item>
          <media:title>An oil extraction pump.</media:title>
          <description>Useful summary sentence about a fire that killed three people in Colon.</description>
          <link>https://example.com/x</link>
        </item>
        </channel></rss>"""
        items = WH._rss_items(xml)
        # No RSS/Atom title: do not fall back to media:title (a caption).
        self.assertEqual(items, [])


class CaptionDetect(unittest.TestCase):
    def test_matt_screenshot_is_a_caption(self):
        self.assertTrue(HQ.is_caption_title("An oil extraction pump."))
        self.assertTrue(HQ.is_caption_title("Una bomba extractora de petroleo."))
        self.assertTrue(HQ.is_caption_title("Una bomba extractora de petroleo ."))
        self.assertTrue(HQ.is_caption_title("A photo of a burning building"))
        self.assertTrue(HQ.is_caption_title("File photo"))
        self.assertTrue(HQ.is_caption_title("File image of the port."))
        self.assertTrue(HQ.is_caption_title("AFP / Getty Images"))

    def test_real_headlines_are_kept(self):
        for t in (QUAKES, USN, POLICE, STORM, MPOX, TORNADO, BOMB,
                  "Jews targeted in more than half of NYC hate crimes in 2026 to date",
                  "Severe Thunderstorms",
                  "Nominations Sent to the Senate",
                  "Tornado warning, Harris County TX"):
            self.assertFalse(HQ.is_caption_title(t), t)


class Gate(unittest.TestCase):
    def test_oil_pump_caption_is_dropped_as_market_news(self):
        new, reason = HQ.apply("An oil extraction pump.", SUMMARY)
        self.assertIsNone(new)
        self.assertIn("market", reason)

    def test_spanish_brent_brief_is_also_dropped(self):
        brief = "El precio del barril de Brent del Mar del Norte para entrega en febrero cayo un 2,51%, hasta los 92,94 dolares."
        new, reason = HQ.apply("An oil extraction pump.", brief)
        self.assertIsNone(new)
        self.assertIn("market", reason)
        new, reason = HQ.apply("Una bomba extractora de petroleo.", brief)
        self.assertIsNone(new)

    def test_caption_rewrites_from_summary_when_it_is_a_real_event(self):
        summary = "A fire at a fuel depot in Colon killed three workers late Thursday."
        new, reason = HQ.apply("An oil extraction pump.", summary)
        self.assertIsNotNone(new)
        self.assertIn("Colon", new)
        self.assertIn("killed", new.lower())
        self.assertEqual(HQ.gate("An oil extraction pump.", summary)["action"], "rewrite")

    def test_caption_without_summary_is_dropped(self):
        new, reason = HQ.apply("An oil extraction pump.", "")
        self.assertIsNone(new)
        self.assertIn("caption", reason)

    def test_good_headline_unchanged(self):
        new, reason = HQ.apply(BOMB, "Witnesses said the blast hit a crowded market.")
        self.assertEqual(new, BOMB)
        self.assertEqual(reason, "ok")


class CategoryBomba(unittest.TestCase):
    def test_pump_caption_is_not_war_and_conflict(self):
        raw = "Una bomba extractora de petroleo."
        # After the pump is neutralized, War & Conflict must not stick.
        self.assertEqual(WC.category("conflict", raw, SUMMARY), "markets")
        self.assertEqual(WC.category("other", raw, ""), "other")
        self.assertEqual(WC.category("conflict", "An oil extraction pump.", SUMMARY), "markets")

    def test_real_bomb_stories_stay_conflict(self):
        self.assertEqual(WC.category("conflict", BOMB, ""), "conflict")
        self.assertEqual(WC.category("other", BOMB, ""), "conflict")
        self.assertEqual(WC.category("conflict", BOMBA_ES, ""), "conflict")


class Backfill(unittest.TestCase):
    def test_sweep_rewrites_and_drops_live_rows(self):
        c = sqlite3.connect(":memory:")
        c.execute("CREATE TABLE clusters(cluster_id TEXT, title TEXT, category TEXT, brief TEXT, watchlist INTEGER)")
        c.executemany(
            "INSERT INTO clusters VALUES (?,?,?,?,?)",
            [
                ("h-oil", "An oil extraction pump.", "war/conflict", SUMMARY, 1),
                ("h-fire", "An oil extraction pump.", "war/conflict",
                 "A fire at a fuel depot in Colon killed three workers late Thursday.", 1),
                ("h-good", BOMB, "war/conflict", "A crowded market was hit.", 1),
            ],
        )
        out = HQ.sweep_clusters(c)
        actions = {r[0]: r[1] for r in out}
        self.assertEqual(actions["h-oil"], "drop")
        self.assertEqual(actions["h-fire"], "rewrite")
        self.assertNotIn("h-good", actions)
        rows = {r[0]: r for r in c.execute("SELECT cluster_id, title, watchlist FROM clusters")}
        self.assertEqual(rows["h-oil"][2], 2)
        self.assertIn("Colon", rows["h-fire"][1])
        self.assertEqual(rows["h-good"][1], BOMB)
        self.assertEqual(rows["h-good"][2], 1)


if __name__ == "__main__":
    unittest.main()
