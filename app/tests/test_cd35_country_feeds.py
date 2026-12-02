"""CD-35 Wave 1: global country mini-feeds and hub due-batch tiering."""
import os, sys, unittest, collections
from urllib.parse import urlparse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_hub as H
import wire_hub_sources as WS
import hub_place as HP

BAN = ("google.", "bing.com", "youtube", "youtu.be", "t.me", "telegram", "x.com", "twitter.com")

# 81 Wave 1 countries (ISO2) — one dedicated live-verified feed each
WAVE1_CC = {
    "AF","AG","AL","AM","AZ","BA","BB","BF","BG","BH","BN","BO","BS","BW","BZ",
    "CD","CF","CG","CL","CM","CV","DM","EC","ER","GA","GD","GE","GN","GR","HN",
    "HT","ID","IQ","JO","KG","LC","LI","LK","LR","LT","LY","MA","MC","ME","MG",
    "MH","MK","ML","MN","MT","MU","MZ","NA","NI","OM","PA","PE","PW","PY","RO",
    "RS","RW","SB","SK","SL","SM","SN","SR","SS","ST","TJ","TL","TN","TO","UG",
    "UY","UZ","VC","VE","VU","YE",
}


class Catalog(unittest.TestCase):
    def test_cd35_feeds(self):
        c = [s for s in WS.S if s["id"].startswith("cd35_")]
        self.assertEqual(len(c), 81)
        self.assertEqual(len({s["url"] for s in c}), 81)
        self.assertEqual(len({s["id"] for s in c}), 81)
        ccs = set()
        for s in c:
            self.assertEqual(s["kind"], "rss")
            self.assertTrue(s["url"].startswith("https://"))
            host = (urlparse(s["url"]).netloc or "").lower()
            self.assertFalse(any(b in host or b in s["url"] for b in BAN), s["url"])
            self.assertIn(s.get("region"), {"eu", "la", "as", "af", "me", "oc"})
            self.assertGreaterEqual(int(s["every"]), 600)
            self.assertTrue(HP.source_home(s["name"]), s["name"])
            home = HP.source_home(s["name"])
            self.assertEqual(home.get("mode"), "country", s["name"])
            self.assertIn(home.get("cc"), WAVE1_CC, s["name"])
            ccs.add(home["cc"])
        self.assertEqual(ccs, WAVE1_CC)

    def test_catalog_grew(self):
        self.assertGreaterEqual(len(WS.S), 892 + 81)


class BatchTier(unittest.TestCase):
    def test_select_due_batch_caps_slow_when_backlog_is_long(self):
        # 8 frequent + 8 slow, batch 12, 4 slow slots: 8 fast + 4 slow
        due = [{"id": f"fast{i}", "every": 180} for i in range(8)]
        due += [{"id": f"slow{i}", "every": 900} for i in range(8)]
        nxt = {s["id"]: 0 for s in due}
        out = H.select_due_batch(due, nxt, batch=12, slow_slots=4)
        self.assertEqual(len(out), 12)
        self.assertEqual(sum(1 for s in out if s["every"] >= 600), 4)
        self.assertEqual(sum(1 for s in out if s["every"] < 600), 8)

    def test_select_due_batch_still_prefers_critical(self):
        due = [{"id": "nws", "every": 90}, {"id": "slow0", "every": 900},
               {"id": "fast0", "every": 180}, {"id": "usgs", "every": 60}]
        nxt = {s["id"]: i for i, s in enumerate(due)}
        out = H.select_due_batch(due, nxt, batch=3, slow_slots=1)
        ids = [s["id"] for s in out]
        self.assertEqual(ids[0], "nws")
        self.assertEqual(ids[1], "usgs")

    def test_select_due_batch_short_queue_unchanged(self):
        due = [{"id": "slow0", "every": 900}, {"id": "slow1", "every": 900}]
        out = H.select_due_batch(due, {"slow0": 0, "slow1": 0}, batch=12, slow_slots=4)
        self.assertEqual([s["id"] for s in out], ["slow0", "slow1"])

    def test_env_defaults(self):
        self.assertEqual(H.HUB_BATCH, int(os.environ.get("BN_HUB_BATCH", "12") or 12))
        self.assertEqual(H.HUB_SLOW_SLOTS, int(os.environ.get("BN_HUB_SLOW_SLOTS", "4") or 0))


if __name__ == "__main__":
    unittest.main()
