"""Dec 3 2026 (t422u): the disk mirror thread must pass render_app's web-only guard (a target containing "loop" never runs),
and the priority files (story ledger + hub) are saved first regardless of has_data()."""
import inspect, os, re, sqlite3, sys, tempfile, unittest
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


class DiskPersistTests(unittest.TestCase):
    def test_thread_target_passes_guard(self):
        import disk_persist
        name = re.search(r"target=(\w+)", inspect.getsource(disk_persist.start)).group(1)
        for w in ("loop", "harvest", "indexer"):
            self.assertNotIn(w, name.lower())

    def test_priority_files_first_and_saved(self):
        import importlib, disk_persist as D
        d = tempfile.mkdtemp()
        D.MIRROR = d + "/db"; D._seen.clear()
        self.assertEqual(D.files()[:2], ["wire_permalinks.db", "wire_hub.db"])
        p = os.path.join(D.BASE, "wire_permalinks.db"); existed = os.path.exists(p)
        try:
            c = sqlite3.connect(p); c.execute("CREATE TABLE IF NOT EXISTS t(x)"); c.commit(); c.close()
            self.assertIn("wire_permalinks.db", D.save_once(only=D.PRIORITY_FILES))
            self.assertTrue(os.path.exists(D.MIRROR + "/wire_permalinks.db"))
        finally:
            if not existed:
                for suf in ("", "-wal", "-shm"):
                    try: os.unlink(p + suf)
                    except OSError: pass


if __name__ == "__main__":
    unittest.main()
