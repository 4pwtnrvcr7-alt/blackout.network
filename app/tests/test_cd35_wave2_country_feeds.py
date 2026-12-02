"""CD-35 Wave 2: remaining country mini-feeds (23 more countries)."""
import os, sys, unittest
from urllib.parse import urlparse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_hub_sources as WS
import hub_place as HP
from tests.test_cd35_country_feeds import WAVE1_CC, BAN

WAVE2_CC = {
    "AD","SV","KN","BT","KI","LA","FM","WS","TV","TM","LB","PS","QA",
    "AO","KM","CI","DJ","GQ","SZ","GM","LS","NE","SC",
}


class Wave2Catalog(unittest.TestCase):
    def test_cd35w2_feeds(self):
        c = [s for s in WS.S if s["id"].startswith("cd35w2_")]
        self.assertEqual(len(c), 39)
        self.assertEqual(len({s["url"] for s in c}), 39)
        self.assertEqual(len({s["id"] for s in c}), 39)
        self.assertEqual(len({s["name"] for s in c}), 39)
        ccs = set()
        for s in c:
            self.assertEqual(s["kind"], "rss")
            self.assertTrue(s["url"].startswith("https://"))
            host = (urlparse(s["url"]).netloc or "").lower()
            self.assertFalse(any(b in host or b in s["url"] for b in BAN), s["url"])
            self.assertIn(s.get("region"), {"eu", "la", "as", "af", "me", "oc"})
            self.assertGreaterEqual(int(s["every"]), 600)
            home = HP.source_home(s["name"])
            self.assertTrue(home, s["name"])
            self.assertEqual(home.get("mode"), "country", s["name"])
            self.assertEqual(s["id"].split("_")[1].upper(), home["cc"], s["id"])
            self.assertIn(home["cc"], WAVE2_CC, s["name"])
            ccs.add(home["cc"])
        self.assertEqual(ccs, WAVE2_CC)

    def test_waves_do_not_overlap(self):
        self.assertFalse(WAVE1_CC & WAVE2_CC)

    def test_catalog_grew(self):
        self.assertGreaterEqual(len(WS.S), 973 + 39)
        self.assertLessEqual(len(WS.S), 1200)


if __name__ == "__main__":
    unittest.main()
