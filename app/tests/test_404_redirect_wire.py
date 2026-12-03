"""Matt t249u: missing HTML pages and unresolvable /wire/<id> 302 to /wire; APIs and assets stay 404."""
import os, sys, tempfile, unittest
from pathlib import Path

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import server


def _handler(path, accept=""):
    hits = []

    class H:
        def __init__(self):
            self.path = path
            self.headers = {"Accept": accept, "User-Agent": "cd30-test"}

        def send_response(self, c):
            hits.append(("status", c))

        def send_header(self, k, v):
            hits.append((k, v))

        def end_headers(self):
            hits.append("end")

        def send(self, code, body, ctype="application/json", headers=None):
            hits.append(("send", code, ctype, headers))

    H.not_found_page = server.H.not_found_page
    H._keep_real_404 = server.H._keep_real_404
    H._ASSET_EXT = server.H._ASSET_EXT
    H.TAB_PATHS = getattr(server.H, "TAB_PATHS", set())
    return H(), hits


class Sitewide404Redirect(unittest.TestCase):
    def test_missing_html_page_redirects_to_wire(self):
        h, hits = _handler("/does-not-exist-404-test")
        self.assertTrue(server.H.not_found_page(h, "/does-not-exist-404-test"))
        self.assertIn(("status", 302), hits)
        self.assertIn(("Location", "/wire"), hits)

    def test_missing_api_stays_404(self):
        h, hits = _handler("/api/does-not-exist")
        self.assertFalse(server.H.not_found_page(h, "/api/does-not-exist"))
        self.assertEqual(hits, [])

    def test_missing_static_js_stays_404(self):
        h, hits = _handler("/static/does-not-exist.js")
        self.assertFalse(server.H.not_found_page(h, "/static/does-not-exist.js"))
        self.assertEqual(hits, [])

    def test_missing_asset_extensions_stay_404(self):
        for path in ("/missing.css", "/img/n.png", "/foo.json", "/x.woff2", "/app.webmanifest", "/robots.txt"):
            h, hits = _handler(path)
            self.assertFalse(server.H.not_found_page(h, path), path)
            self.assertEqual(hits, [], path)

    def test_json_accept_stays_404(self):
        h, hits = _handler("/does-not-exist-404-test", accept="application/json")
        self.assertFalse(server.H.not_found_page(h, "/does-not-exist-404-test"))
        self.assertEqual(hits, [])
        h, hits = _handler("/does-not-exist-404-test", accept="application/json; charset=utf-8")
        self.assertFalse(server.H.not_found_page(h, "/does-not-exist-404-test"))


class UnresolvableWireStory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        os.environ["BN_PERMALINK_DB"] = cls.d + "/wire_permalinks.db"
        os.environ["BN_WIRE_HUB_DB"] = cls.d + "/wire_hub.db"
        import importlib, wire_permalinks, story
        cls.WP = importlib.reload(wire_permalinks)
        cls.story = importlib.reload(story)

    def test_unresolvable_hub_id_queues_repair_and_redirects(self):
        self.story._C.clear()
        r = self.story.handle_get("/wire/h-00000000000000", {})
        self.assertEqual(r[0], 200)              # Dec 3 2026 (t422u): never a silent 302 to the bare /wire feed
        self.assertNotIn("Location", (r[3] if len(r) > 3 else {}))
        self.assertIn("Restoring this story", r[1].decode() if isinstance(r[1], bytes) else r[1])
        self.assertEqual(r[3].get("Cache-Control"), "no-store")
        self.assertGreaterEqual(self.WP.status().get("wanted", 0), 1)

    def test_recovered_tweeted_stories_still_200(self):
        for cid, word in (("h-e45babe4acee6d", "Mauritania"), ("h-caeedd6bcb7660", "Ebola")):
            self.story._C.clear()
            r = self.story.handle_get("/wire/" + cid, {})
            body = r[1].decode() if isinstance(r[1], (bytes, bytearray)) else str(r[1])
            self.assertEqual(r[0], 200, cid)
            self.assertIn(word, body)
            self.assertIn("og:title", body)


if __name__ == "__main__":
    unittest.main()
