"""CD-29 (Matt t235u): /wire/h-<id> permalinks never 404. Ledger survives a lost wire_hub.db; unknown ids get the Archived Wire signal page."""
import json, os, sqlite3, sys, tempfile, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


class PermalinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        os.environ["BN_PERMALINK_DB"] = cls.d + "/wire_permalinks.db"
        os.environ["BN_WIRE_HUB_DB"] = cls.d + "/wire_hub.db"
        import importlib, wire_permalinks, story, wire_hub
        cls.WP = importlib.reload(wire_permalinks)
        cls.story = importlib.reload(story)
        cls.WH = wire_hub
        cls.WH.DB = os.environ["BN_WIRE_HUB_DB"]; cls.WH.ensure_db()

    def get(self, cid):
        self.story._C.clear()
        r = self.story.handle_get("/wire/" + cid, {})
        b = r[1].decode() if isinstance(r[1], (bytes, bytearray)) else str(r[1])
        return r[0], b

    def test_recovered_tweeted_stories_render(self):
        for cid, word in (("h-e45babe4acee6d", "Mauritania"), ("h-caeedd6bcb7660", "Ebola")):
            code, b = self.get(cid)
            self.assertEqual(code, 200)
            self.assertIn(word, b)
            self.assertIn('og:title', b)

    def test_unknown_id_is_archived_page_not_404(self):
        code, b = self.get("h-ffffffffffff01")
        self.assertEqual(code, 200)
        self.assertIn("Archived Wire signal", b)
        self.assertIn("border-radius:9999px", b)
        self.assertIn('href="/wire"', b)
        self.assertNotIn("Page not found", b)
        self.assertGreaterEqual(self.WP.status().get("wanted", 0), 1)

    def test_hub_story_survives_lost_hub_db(self):
        k = sqlite3.connect(self.WH.DB)
        with k:
            k.execute("INSERT INTO clusters(cluster_id,title,category,location,first_seen,updated,links,families,watchlist,rank,brief,confidence) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                      ("h-0123456789abcd", "Flood closes bridge in Testville", "natural disaster", "Testville, TX, USA", "2026-12-02T05:00:00Z",
                       "2026-12-02T05:00:00Z", json.dumps([{"source": "Test News", "url": "https://example.com/a"}]), json.dumps(["example.com"]),
                       1, 5, "WHAT: A flood closed the bridge in Testville on Tuesday night after heavy rain.", "Low"))
        self.assertGreaterEqual(self.WP.backfill(full=True), 1)
        with k:
            k.execute("DELETE FROM clusters")
        k.close()
        code, b = self.get("h-0123456789abcd")
        self.assertEqual(code, 200)
        self.assertIn("Testville", b)

    def test_thread_target_passes_render_guard(self):
        import inspect, re
        src = inspect.getsource(self.WP.start)
        name = re.search(r"target=(\w+)", src).group(1)
        for w in ("loop", "harvest", "indexer"):
            self.assertNotIn(w, name.lower())

    def test_pack_roundtrip(self):
        v = {"a": "é", "n": 1}
        self.assertEqual(self.WP._unpack(self.WP._pack(v)), v)
        self.assertEqual(self.WP._unpack('{"x": 2}'), {"x": 2})


if __name__ == "__main__":
    unittest.main()
