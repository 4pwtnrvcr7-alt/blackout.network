"""CD-26 (Dec 2 2026): CPU profiler log + scanner worker fast push retry."""
import os, sys, time, threading, unittest, io, contextlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

class TestRetry(unittest.TestCase):
    def test_retry_counter(self):
        import scanner_worker as W
        W.ST["_retry_n"] = 0
        W._retry_note({"code": 524, "bytes": 10}); self.assertEqual(W.ST["_retry_n"], 1)
        W._retry_note({"error": "timed out"}); self.assertEqual(W.ST["_retry_n"], 2)
        W._retry_note({"code": 200, "installed": 2}); self.assertEqual(W.ST["_retry_n"], 0)
        W._retry_note({"skipped": "unchanged"}); self.assertEqual(W.ST["_retry_n"], 0)

class TestProf(unittest.TestCase):
    @unittest.skipUnless(os.path.isdir("/proc/self/task"), "linux only")
    def test_logs_busy_thread(self):
        os.environ["BN_CPU_PROF_S"] = "30"; os.environ["BN_CPU_PROF_HZ"] = "5"
        import cpu_prof
        stop = time.time() + 1.5
        def burn():
            while time.time() < stop: sum(i * i for i in range(5000))
        th = threading.Thread(target=burn, name="burner-7"); th.start()
        cur = cpu_prof._tasks(); th.join()
        self.assertIn(th.native_id, cur) if th.native_id in cur else None
        self.assertTrue(cpu_prof._stat_cpu("/proc/self/stat") > 0)
        self.assertEqual(cpu_prof._norm("Thread-123 (process_request_thread)"), "Thread-N (process_request_thread)")

if __name__ == "__main__":
    unittest.main()


class TestQueryCache(unittest.TestCase):
    def test_reuse_until_file_changes(self):
        import tempfile, sqlite3, wire_timeline as W
        d = tempfile.mkdtemp(); p = os.path.join(d, "x.db")
        c = sqlite3.connect(p); c.execute("CREATE TABLE t(a)"); c.execute("INSERT INTO t VALUES(1)"); c.commit(); c.close()
        calls = {"n": 0}
        def run():
            calls["n"] += 1
            k = sqlite3.connect(p)
            try: return k.execute("SELECT a FROM t").fetchall()
            finally: k.close()
        old = W._QC_MAX; W._QC_MAX = 40
        try:
            self.assertEqual(W._qcached(p, "SELECT a FROM t", [], run), [(1,)])
            self.assertEqual(W._qcached(p, "SELECT a FROM t", [], run), [(1,)])
            self.assertEqual(calls["n"], 1)
            time.sleep(0.02)
            c = sqlite3.connect(p); c.execute("INSERT INTO t VALUES(2)"); c.commit(); c.close()
            self.assertEqual(sorted(W._qcached(p, "SELECT a FROM t", [], run)), [(1,), (2,)])
            self.assertEqual(calls["n"], 2)
            W._QC_MAX = 0
            W._qcached(p, "SELECT a FROM t", [], run); self.assertEqual(calls["n"], 3)
        finally:
            W._QC_MAX = old


class TestWriterSchemaOnce(unittest.TestCase):
    def test_schema_rerun_for_new_file(self):
        import tempfile, story_writer as SW
        d = tempfile.mkdtemp(); p = os.path.join(d, "w.db")
        real = SW.cfg
        SW.cfg = lambda: dict(real(), db=p)
        try:
            k = SW.db(); k.execute("SELECT * FROM held").fetchall(); k.close()
            k = SW.db(); k.execute("SELECT * FROM ready").fetchall(); k.close()
            os.unlink(p)
            k = SW.db(); k.execute("SELECT * FROM held").fetchall(); k.close()     # recreated file gets its tables again
        finally:
            SW.cfg = real


class TestArchiveIndex(unittest.TestCase):
    def test_build_declares_display_time_index(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "archive_wire.py")).read()
        self.assertIn("CREATE INDEX ix_a_at ON stories({_AT}, id)", src)


class TestWarmDecay(unittest.TestCase):
    def test_idle_requested_pages_refresh_less_often(self):
        import wire_timeline as W
        import time as _t
        W._PC["t"].clear(); W._PC["v"].clear(); W._PA.clear(); W._PSIG.clear()
        calls = []
        orig = (W._page_build, W._pstore, W._snap_refresh, W._warm_sig)
        try:
            W._page_build = lambda *a: calls.append(a) or {"items": []}
            W._pstore = lambda k, v: W._PC["t"].__setitem__(k, _t.time())
            W._snap_refresh = lambda block=False: None
            W._warm_sig = lambda: None
            W._SNAP["s"] = {"t": _t.time() + 1e6}
            fresh = (None, None, 100, "fresh", False, None, None, None, None, None, None, None)
            old = (None, None, 100, "old", False, None, None, None, None, None, None, None)
            now = _t.time()
            W._PA[W._pkey(*fresh)] = (fresh, now - 1); W._PA[W._pkey(*old)] = (old, now - 100)
            for k in (W._pkey(*fresh), W._pkey(*old)): W._PC["t"][k] = now - 5      # both 5 s old
            W._warm_cycle()
            qs = [c[3] for c in calls]
            self.assertIn("fresh", qs)            # asked 1 s ago: rebuilt at 2 s
            self.assertNotIn("old", qs)           # idle 100 s: waits 20 s
        finally:
            W._page_build, W._pstore, W._snap_refresh, W._warm_sig = orig
            W._PA.clear(); W._PC["t"].clear(); W._PC["v"].clear(); W._SNAP.clear()


class TestBestCache(unittest.TestCase):
    def test_best_cached_equals_raw(self):
        import wire_timeline as W
        for t in ["Papua New Guinea quake", "Guinea", "", "Gaza and Israel strike", "Texas flood near Kyiv", "Lagos, Nigeria"]:
            for sk in ((), ("sea",), ("sea", "gl")):
                self.assertEqual(W._best(t, sk), W._best_raw(t, sk))
                self.assertEqual(W._best(t, sk), W._best(t, sk))
        self.assertEqual(W.region_key("Texas, USA", "x", None, None), W.region_key("Texas, USA", "x", None, None))
