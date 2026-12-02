"""/api/state micro-cache in render_app (Dec 1 2026): one shared build, fresh 15 s, rebuilt on blackout.db change."""
import os, sys, time, unittest, threading
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import render_app as RA


class StateCache(unittest.TestCase):
    def setUp(self):
        self.calls = 0
        def fake():
            self.calls += 1; return {"n": self.calls, "url": "x"}
        self._orig = RA.server.api_state; RA.server.api_state = fake
        RA.STATE_C.update(b=None, t=0.0, sig=None, busy=False)
        self._sig = RA._db_sig; self.sig = [1]; RA._db_sig = lambda: tuple(self.sig)

    def tearDown(self):
        RA.server.api_state = self._orig; RA._db_sig = self._sig

    def test_shared_until_ttl_or_db_change(self):
        b1 = RA._state_bytes(); self.assertIn(b'"n": 1', b1)
        self.assertEqual(RA._state_bytes(), b1); self.assertEqual(self.calls, 1)
        self.sig = [2]                                   # worker push swapped blackout.db
        self.assertEqual(RA._state_bytes(), b1)          # stale copy served at once ...
        for _ in range(50):
            if not RA.STATE_C["busy"]: break
            time.sleep(0.02)
        self.assertEqual(self.calls, 2)                  # ... while one background rebuild ran
        self.assertIn(b'"n": 2', RA._state_bytes())


if __name__ == "__main__":
    unittest.main()
