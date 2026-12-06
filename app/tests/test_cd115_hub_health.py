"""CD-115 (Dec 6 2026): hub boot stall (GIL convoy in row-by-row SELECTs), not-well-formed feeds, truncated chunked bodies."""
import http.client, os, sqlite3, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_hub as W  # noqa: E402

BAD = (b"<?xml version='1.0'?><rss><channel><title>KTLA</title>\x0b<item><title><![CDATA[Man shot in Tarpon Springs]]></title>"
       b"<link>https://ex.com/a</link><pubDate>Sun, 06 Dec 2026 07:00:00 +0000</pubDate><guid>g1</guid></item>"
       b"<item><title>Fire &bogus; destroys home</title><link>https://ex.com/b</link></item><item><title>cut off")

class HubHealth(unittest.TestCase):
    def test_not_well_formed_feed_still_yields_complete_items(self):
        items = W._rss_items(BAD)
        self.assertEqual([i["title"] for i in items], ["Man shot in Tarpon Springs", "Fire &bogus; destroys home"])
        self.assertEqual(items[0]["link"], "https://ex.com/a"); self.assertEqual(items[0]["guid"], "g1")
        with mock.patch.dict(os.environ, {"BN_HUB_LENIENT_XML": "0"}):
            with self.assertRaises(Exception): W._rss_items(BAD)

    def test_truncated_chunked_body_is_kept(self):
        class R:
            def __enter__(s): raise http.client.IncompleteRead(BAD)
            def __exit__(s, *a): return False
        with mock.patch.object(W.urllib.request, "urlopen", lambda *a, **k: R()):
            st, b, _, _ = W._fetch({"url": "https://ex.com/feed"})
            self.assertEqual((st, b), (200, BAD))
            with mock.patch.dict(os.environ, {"BN_HUB_PARTIAL": "0"}):
                with self.assertRaises(http.client.IncompleteRead): W._fetch({"url": "https://ex.com/feed"})

    def test_rows1_matches_plain_fetch(self):
        c = sqlite3.connect(":memory:"); c.execute("CREATE TABLE t(a TEXT, b INTEGER)")
        c.executemany("INSERT INTO t VALUES(?,?)", [("k%d" % i, i) for i in range(500)])
        self.assertEqual(sorted(W._rows1(c, "SELECT a AS c0, b AS c1 FROM t", 2)), sorted(c.execute("SELECT a, b FROM t").fetchall()))
        self.assertEqual(W._rows1(c, "SELECT a AS c0 FROM t WHERE b<0", 1), [])

if __name__ == "__main__":
    unittest.main()
