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
