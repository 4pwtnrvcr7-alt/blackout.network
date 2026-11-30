"""Passing validator verdicts survive a restart (preview, Nov 30 2026). Run: cd app && python3 -m unittest tests.test_wire_vr_persist"""
import os, sys, tempfile, time, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_timeline as W

class VRPersist(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.old = W._LG_DB; W._LG_DB = os.path.join(self.d, "wire_lastgood.db")
        self.vr = dict(W._VR); W._VR.clear(); self.p = dict(W._VRP)
    def tearDown(self):
        W._LG_DB = self.old; W._VR.clear(); W._VR.update(self.vr); W._VRP.clear(); W._VRP.update(self.p)

    def test_round_trip_keeps_only_passes(self):
        now = time.time()
        W._VR["a"] = {"ok": True, "k": "cyber", "h": "Hackers breach agency", "loc": "", "lat": None, "lon": None, "why": [], "at": now, "photo": "ok"}
        W._VR["b"] = {"ok": False, "k": "other", "h": "x", "loc": "", "lat": None, "lon": None, "why": ["tags"], "at": now}
        W._VRP.update(loaded=True, saved=0.0)
        W._vr_persist(now)
        W._VR.clear(); W._VRP.update(loaded=False, tried=0.0)       # "restart"
        W._vr_restore()
        self.assertTrue(W._VRP["loaded"])
        self.assertEqual(set(W._VR), {"a"})
        self.assertTrue(W._VR["a"]["ok"] and W._VR["a"]["restored"])
        self.assertEqual(W._VR["a"]["k"], "cyber")

    def test_no_db_does_not_wipe_store_before_restore(self):
        W._VRP.update(loaded=False, tried=0.0, t0=time.time(), saved=0.0)
        W._vr_restore()                       # DB not there yet (handoff still running): stay unloaded
        self.assertFalse(W._VRP["loaded"])
        W._vr_persist(time.time())            # must not create an empty store that would hide the handed-off one
        self.assertFalse(os.path.exists(W._LG_DB))

    def test_falls_back_to_last_good_page(self):
        import json, sqlite3
        c = sqlite3.connect(W._LG_DB)
        c.execute("CREATE TABLE lg(k TEXT PRIMARY KEY, at REAL, js TEXT)")
        c.execute("INSERT INTO lg VALUES('main', ?, ?)", (time.time(), json.dumps({"items": [
            {"id": "live1", "k": "crime", "h": "Shooting in Rosedale", "a": 0}, {"id": "arch1", "k": "quake", "h": "M5", "a": 1}]})))
        c.commit(); c.close()
        W._VRP.update(loaded=False, tried=0.0); W._vr_restore()
        self.assertEqual(set(W._VR), {"live1"})
        self.assertEqual(W._VR["live1"]["k"], "crime")

    def test_kill_switch(self):
        os.environ["BN_WIRE_VR_PERSIST"] = "0"
        try:
            W._VRP.update(loaded=False, tried=0.0); W._vr_restore()
            self.assertTrue(W._VRP["loaded"]); self.assertEqual(W._VR, {})
        finally:
            os.environ.pop("BN_WIRE_VR_PERSIST", None)

if __name__ == "__main__":
    unittest.main()
