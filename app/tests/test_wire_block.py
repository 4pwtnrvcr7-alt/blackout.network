# -*- coding: utf-8 -*-
"""Times Now World blocklist (Matt t104u, Dec 1 2026) and preloaded filter helpers."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_block as B

MATT_HEADLINE = "[LIVE] Times Now World: IRAN NEWS LIVE | Nuclear Attack | Araghchi issues final warning, Trump moves toward Iran war"

class Blocklist(unittest.TestCase):
    def setUp(self):
        os.environ.pop("BN_WIRE_BLOCK", None)

    def test_title_and_source(self):
        self.assertTrue(B.title_blocked(MATT_HEADLINE))
        self.assertTrue(B.source_blocked("YouTube LIVE: Times Now World"))
        self.assertTrue(B.source_blocked("youtube live: times now world"))
        self.assertTrue(B.source_blocked("YouTube LIVE: Times Now"))
        self.assertTrue(B.source_blocked("Times Now World"))
        self.assertFalse(B.source_blocked("The Seattle Times"))
        self.assertFalse(B.source_blocked("Reuters"))
        self.assertFalse(B.source_blocked("Telegram @ClashReport"))
        self.assertFalse(B.title_blocked("Iran issues a warning after talks, Reuters reports"))

    def test_primary_source_drops_the_story(self):
        self.assertTrue(B.story_blocked(MATT_HEADLINE, ["YouTube LIVE: Times Now World", "Telegram @ClashReport"]))
        self.assertTrue(B.story_blocked("Some other headline", ["YouTube LIVE: Times Now World", "Bluesky firehose"]))

    def test_secondary_chip_is_stripped_not_dropped(self):
        self.assertFalse(B.story_blocked("US officials brief Congress on Iran", ["Reuters", "YouTube LIVE: Times Now World"]))
        srcs, links = B.strip_sources(
            ["Reuters", "YouTube LIVE: Times Now World", "Bluesky firehose"],
            [{"s": "Reuters", "u": "https://reuters.com/x"},
             {"s": "YouTube LIVE: Times Now World", "u": "https://youtube.com/x"},
             {"s": "Bluesky firehose", "u": "https://bsky.app/x"}],
        )
        self.assertEqual(srcs, ["Reuters", "Bluesky firehose"])
        self.assertEqual([l["s"] for l in links], ["Reuters", "Bluesky firehose"])

    def test_row_blocked_from_sqlite_shaped_dict(self):
        row = {"title": MATT_HEADLINE, "links": '[{"s":"YouTube LIVE: Times Now World","url":"https://youtube.com"}]', "sources": []}
        self.assertTrue(B.row_blocked(row))
        other = {"title": "Quake in Chile", "links": '[{"s":"USGS"}]', "sources": ["USGS"]}
        self.assertFalse(B.row_blocked(other))

    def test_kill_switch(self):
        os.environ["BN_WIRE_BLOCK"] = "0"
        self.assertFalse(B.story_blocked(MATT_HEADLINE, ["YouTube LIVE: Times Now World"]))
        self.assertFalse(B.source_blocked("YouTube LIVE: Times Now World"))
        os.environ.pop("BN_WIRE_BLOCK", None)

if __name__ == "__main__":
    unittest.main()
