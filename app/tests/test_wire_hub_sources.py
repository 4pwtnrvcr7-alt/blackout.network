"""Cloud hub source catalog integrity: size, unique URLs, no banned domains, legal kinds."""
import os, sys, re, unittest, collections
from urllib.parse import urlparse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_hub_sources as WS

BAN_HOST = re.compile(r"(^|\.)((t\.me)|(telegram\.)|(youtube\.com)|(youtu\.be)|(news\.google\.)|(timesnownews\.)|(timesnow\.))", re.I)
KINDS = {"nws", "usgs", "gdacs", "seattle", "ukflood", "emsc", "swpc", "eonet", "kev", "tsunami", "bsky", "rss", "sfpd", "dallaspd"}   # CD-30: police dispatch

class Catalog(unittest.TestCase):
    def test_count_and_unique(self):
        self.assertGreaterEqual(len(WS.S), 600)
        self.assertLessEqual(len(WS.S), 1300)  # Dec 2 2026: CD-35 Wave 1 country feeds + CD-27 political/figures feeds
        ids = [s["id"] for s in WS.S]
        urls = [s["url"] for s in WS.S]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(urls), len(set(urls)))

    def test_no_banned_domains_or_times_now(self):
        for s in WS.S:
            host = (urlparse(s["url"]).netloc or "").lower()
            blob = " ".join([s["url"], s.get("name") or "", s["id"]])
            self.assertFalse(BAN_HOST.search(host), (s["id"], host))
            self.assertNotRegex((s.get("name") or "") + " " + s["url"], re.compile(r"times\s*now\s*world", re.I))
            self.assertTrue((s.get("kind") or "rss") in KINDS, s)
            self.assertTrue(str(s["url"]).startswith("https://"), s["id"])
            self.assertGreaterEqual(int(s["every"]), 15 if s["id"] == "nws" else 60)   # t625: the NWS alert feed (one URL) is polled every 15 s for the 60 s X rule
            self.assertLessEqual(int(s["every"]), 3600)

    def test_sensors_and_beats_present(self):
        ids = {s["id"] for s in WS.S}
        kinds = {s["kind"] for s in WS.S}
        cats = {s.get("cat") for s in WS.S}
        for k in ("nws", "usgs", "emsc", "swpc", "eonet", "kev", "seattle"):
            self.assertIn(k, kinds, k)
        for c in ("space weather", "patent", "financial", "obituary", "cyber", "disease",
                  "spiritual/religious", "ufo/uap", "political", "people"):
            self.assertIn(c, cats, c)
        self.assertIn("nws", ids)
        self.assertIn("usgs", ids)
        self.assertIn("swpc_alerts", ids)
        self.assertIn("cisa_kev", ids)
        # confirmed dead existing feed must stay gone
        self.assertNotIn("loc3_45", ids)
        # Dec 1 2026 (Matt t140u): GovInfo bills.xml metadata feed is disabled
        self.assertNotIn("mac_p_www_govinfo_gov_govinfo_bills", ids)
        self.assertFalse(any("govinfo.gov/rss/bills.xml" in (s.get("url") or "") for s in WS.S))

    def test_regions_cover_all_nine(self):
        regs = {s.get("region") for s in WS.S}
        for r in ("na", "eu", "as", "af", "la", "me", "oc", "sea", "gl"):
            self.assertIn(r, regs, r)
            self.assertGreaterEqual(sum(1 for s in WS.S if s.get("region") == r), 8, r)
        self.assertTrue(all(s.get("region") in {"na","eu","as","af","la","me","oc","sea","gl"} for s in WS.S))


if __name__ == "__main__":
    unittest.main()
