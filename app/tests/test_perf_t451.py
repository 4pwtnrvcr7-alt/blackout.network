"""Dec 3 2026 (Matt t451u): edge-cache header policy and the automatic maintenance allowlist."""
import os, sys, sqlite3, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import edge_cache, auto_maintenance

class FakeH:
    def __init__(self, path, command="GET", headers=None):
        self.path, self.command, self.headers = path, command, headers or {}

class EdgeCache(unittest.TestCase):
    def test_public_data_apis_get_short_cache(self):
        for p in ("/api/wire_tl?limit=100", "/api/wire_tl/pool?_=1", "/api/wire_tl/meta", "/api/signal/map3?win=24h"):
            cc, cdn = edge_cache.policy(FakeH(p), 200)
            self.assertIn("public", cc); self.assertIn("s-maxage=20", cc); self.assertIn("max-age=20", cdn)
    def test_everything_else_stays_no_store(self):
        for p in ("/", "/wire", "/map", "/admin", "/api/newsletter/subscribe", "/newsletter/unsubscribe", "/api/comms/x", "/api/wire_tl/scan"):
            self.assertIsNone(edge_cache.policy(FakeH(p), 200), p)
        self.assertIsNone(edge_cache.policy(FakeH("/api/wire_tl"), 503))
        self.assertIsNone(edge_cache.policy(FakeH("/api/wire_tl", "POST"), 200))
        self.assertIsNone(edge_cache.policy(FakeH("/api/wire_tl?internal=1"), 200))
        self.assertIsNone(edge_cache.policy(FakeH("/api/wire_tl", headers={"X-Admin-Passcode": "x"}), 200))
    def test_kill_switch(self):
        os.environ["BN_EDGE_CACHE"] = "0"
        try: self.assertIsNone(edge_cache.policy(FakeH("/api/wire_tl"), 200))
        finally: os.environ.pop("BN_EDGE_CACHE")

class AutoMaint(unittest.TestCase):
    def test_never_touches_subscriber_or_scanner_dbs(self):
        d = tempfile.mkdtemp()
        for n in ("newsletter.db", "votes.db", "blackout.db", "wire_permalinks.db", "cards.db"):
            sqlite3.connect(os.path.join(d, n)).close()
        self.assertFalse(auto_maintenance._safe(os.path.join(d, "newsletter.db")))
        self.assertFalse(auto_maintenance._safe(os.path.join(d, "votes.db")))
        self.assertFalse(auto_maintenance._safe(os.path.join(d, "blackout.db")))
        self.assertFalse(auto_maintenance._safe(os.path.join(d, "wire_permalinks.db")))
        self.assertFalse(auto_maintenance._safe("/var/data/cards.db"))
        self.assertTrue(auto_maintenance._safe(os.path.join(d, "cards.db")))
        for p in auto_maintenance._db_paths():
            self.assertNotIn("newsletter", p)
    def test_maint_db_keeps_rows(self):
        d = tempfile.mkdtemp(); p = os.path.join(d, "cards.db")
        c = sqlite3.connect(p); c.execute("PRAGMA journal_mode=WAL"); c.execute("CREATE TABLE t(x)"); c.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(50)]); c.commit()
        r = auto_maintenance._maint_db(p)
        self.assertIn("ckpt", r)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM t").fetchone()[0], 50); c.close()

if __name__ == "__main__":
    unittest.main()
