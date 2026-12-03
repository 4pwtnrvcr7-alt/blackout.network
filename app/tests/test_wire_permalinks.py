"""CD-29 / t249u: /wire/h-<id> permalinks never 404. Ledger survives a lost wire_hub.db; unknown ids 302 to /wire after being queued for self-heal."""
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

    def test_unknown_id_redirects_to_wire_and_queues_repair(self):
        self.story._C.clear()
        r = self.story.handle_get("/wire/h-00000000000000", {})
        self.assertEqual(r[0], 200)              # Dec 3 2026 (t422u): never a silent 302 to the bare /wire feed
        self.assertNotIn("Location", (r[3] if len(r) > 3 else {}))
        self.assertIn("Restoring this story", r[1].decode() if isinstance(r[1], bytes) else r[1])
        self.assertEqual(r[3].get("Cache-Control"), "no-store")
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
