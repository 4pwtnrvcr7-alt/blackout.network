"""Scanner worker (Dec 1 2026, Matt t201u): ownership marker, Mac refusal + stale fallback, blocked sources."""
import os, re, sqlite3, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import worker_owner as WO


def _db(path, updated=None, owner="scanner-worker"):
    c = sqlite3.connect(path); c.execute("CREATE TABLE IF NOT EXISTS clusters(cluster_id TEXT)")
    if updated is not None:
        c.execute("CREATE TABLE IF NOT EXISTS bn_origin(k TEXT PRIMARY KEY, v TEXT)")
        c.execute("INSERT OR REPLACE INTO bn_origin VALUES('owner',?)", (owner,))
        c.execute("INSERT OR REPLACE INTO bn_origin VALUES('updated',?)", (updated,))
    c.commit(); c.close()


class Ownership(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); WO.DB = os.path.join(self.d, "blackout.db"); WO._C.clear()
        os.environ.pop("BN_WORKER_OWNS", None); os.environ.pop("BN_WORKER_STALE_S", None)

    def iso(self, ago): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))

    def test_no_db_or_mac_db_accepts_mac(self):
        self.assertFalse(WO.worker_owns()); self.assertFalse(WO.refuse_mac_file("blackout.db"))
        _db(WO.DB); WO._C.clear()
        self.assertFalse(WO.worker_owns()); self.assertFalse(WO.ignore_mac_rows())

    def test_fresh_worker_marker_refuses_mac_db_and_geo_only(self):
        _db(WO.DB, self.iso(60))
        self.assertTrue(WO.worker_owns())
        self.assertTrue(WO.refuse_mac_file("blackout.db")); self.assertTrue(WO.refuse_mac_file("geo.db"))
        self.assertFalse(WO.refuse_mac_file("search.db")); self.assertFalse(WO.refuse_mac_file("timeline.db"))
        self.assertTrue(WO.ignore_mac_rows())

    def test_stale_marker_falls_back_to_mac(self):
        _db(WO.DB, self.iso(3600))
        self.assertFalse(WO.worker_owns()); self.assertFalse(WO.refuse_mac_file("blackout.db"))

    def test_kill_switch_and_foreign_owner(self):
        _db(WO.DB, self.iso(10)); os.environ["BN_WORKER_OWNS"] = "0"
        self.assertFalse(WO.worker_owns())
        os.environ.pop("BN_WORKER_OWNS"); WO._C.clear(); _db(WO.DB, self.iso(10), owner="mac")
        self.assertFalse(WO.worker_owns())


class WorkerSources(unittest.TestCase):
    def test_blocked_sources_removed(self):   # fresh interpreter: the worker's sys.path must win over an already-imported scanner
        import subprocess
        if "Fake" in getattr(subprocess.Popen, "__name__", ""):
            self.skipTest("render_app imported earlier in this run (it fakes subprocess); run this module on its own")
        code = """
import scanner_worker as W
sc = W.load_scanner()
names = " ".join(n for n, _, _ in sc.SOURCES).lower()
assert not [b for b in ("google news", "telegram", "youtube", "gdelt", "bluesky", "mastodon") if b in names], names
assert not [u for _, u, _ in sc.SOURCES if W.BLOCK_HOST.search(u or "")]
assert not ({getattr(f, "__name__", "") for _, _, f in sc.SOURCES} & W.BLOCK_FNS)
assert len(sc.SOURCES) > 150, len(sc.SOURCES)
try:
    sc.get("https://news.google.com/rss/search?q=x"); raise SystemExit("not blocked")
except RuntimeError:
    pass
print("ok", len(sc.SOURCES))
"""
        r = subprocess.run([sys.executable, "-c", code], cwd=HERE, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertTrue(r.stdout.startswith("ok"))


if __name__ == "__main__":
    unittest.main()
