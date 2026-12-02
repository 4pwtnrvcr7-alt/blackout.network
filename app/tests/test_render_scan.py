"""Render-side scanner ownership rules (Dec 1 2026, Matt t191u/t192u)."""
import os, sqlite3, sys, tempfile, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import render_scan as RS


class RenderScanOwnership(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.db = os.path.join(self.d, "blackout.db"); self.gdb = os.path.join(self.d, "geo.db")
        RS.DB, RS.GDB = self.db, self.gdb
        RS._OWN_CACHE.clear()
        os.environ.pop("BN_RENDER_SCANNER", None)
        c = sqlite3.connect(self.db); c.execute("CREATE TABLE clusters(cluster_id TEXT PRIMARY KEY, first_seen TEXT)"); c.commit(); c.close()

    def test_mac_seed_accepted_until_render_scans(self):
        self.assertFalse(RS.owns(self.db))
        self.assertFalse(RS.refuse_mac_file("blackout.db"))
        self.assertFalse(RS.ignore_mac_rows())

    def test_after_mark_mac_pushes_refused(self):
        RS._mark(self.db)
        self.assertTrue(RS.owns(self.db))
        self.assertTrue(RS.refuse_mac_file("blackout.db"))
        self.assertTrue(RS.refuse_mac_file("geo.db"))
        self.assertFalse(RS.refuse_mac_file("search.db"))      # other Mac files still flow
        self.assertFalse(RS.refuse_mac_file("newsletter.db"))
        self.assertTrue(RS.ignore_mac_rows())

    def test_mark_idempotent_and_kill_switch(self):
        RS._mark(self.db); RS._mark(self.db)
        c = sqlite3.connect(self.db); n = c.execute("SELECT COUNT(*) FROM render_owner").fetchone()[0]; c.close()
        self.assertEqual(n, 2)
        os.environ["BN_RENDER_SCANNER"] = "0"
        try:
            self.assertFalse(RS.refuse_mac_file("blackout.db"))
            self.assertFalse(RS.ignore_mac_rows())
        finally:
            os.environ.pop("BN_RENDER_SCANNER", None)

    def test_interval_floor(self):
        os.environ["BN_RENDER_SCAN_MIN"] = "1"
        try: self.assertEqual(RS.interval_s(), 300)
        finally: os.environ.pop("BN_RENDER_SCAN_MIN", None)
        self.assertEqual(RS.interval_s(), 600)

    def test_thread_targets_not_blocked_by_web_guard(self):
        # render_app blocks thread targets named *loop* / *harvest* / *indexer*
        import disk_persist
        for fn in (RS._worker, disk_persist._disk_saver):
            n = fn.__name__.lower()
            self.assertFalse(any(w in n for w in ("loop", "harvest", "indexer")), n)


if __name__ == "__main__":
    unittest.main()
