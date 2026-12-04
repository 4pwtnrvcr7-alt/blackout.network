"""After a Render restart, a missed slot is auto-run once if we are still within restart_catchup_minutes (default 60).
Older than that is held for owner-approved send_now. On-time slots and slots after a clean deploy handoff run normally.
Idempotent: a second tick does not send again. No network, no email sent.
Run: cd app && python3 -m unittest tests.test_newsletter_boot_hold -v"""
import json, os, socket, sys, tempfile, unittest
from datetime import datetime, timedelta
TMP = tempfile.mkdtemp(prefix="nlboot_")
for k, v in {"NEWSLETTER_DB": "nl.db", "NEWSLETTER_SRC_DB": "src.db", "NEWSLETTER_CONFIG": "nl_config.json",
             "NEWSLETTER_OUTBOX": "outbox", "NEWSLETTER_ENV": "creds/newsletter.env", "NEWSLETTER_PASSFILE": "PASS.txt",
             "NEWSLETTER_LOG": "nl.log", "NEWSLETTER_BO_CONFIG": "bo.json"}.items():
    os.environ[k] = os.path.join(TMP, v)
os.environ["NEWSLETTER_NO_WORKER"] = "1"
os.makedirs(os.path.join(TMP, "creds"), exist_ok=True)
open(os.path.join(TMP, "PASS.txt"), "w").write("x\n"); open(os.path.join(TMP, "bo.json"), "w").write("{}")
open(os.path.join(TMP, "nl_config.json"), "w").write(json.dumps({"live_sending_approved": False, "base_url": "https://blackout.network"}))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
def _blocked(*a, **k): raise RuntimeError("network access attempted during tests")
socket.socket.connect = _blocked; socket.create_connection = _blocked
import newsletter as NL

class BootHold(unittest.TestCase):
    def setUp(self):
        self.calls = []; self._rs = NL.run_slot; self._rb = NL.run_breaking; self._rc = NL.run_crime_alerts
        def _rs(key, s, at, c):
            self.calls.append(key)
            k = NL.db(); k.execute("UPDATE slot_runs SET status='done' WHERE slot_key=?", (key,)); k.commit(); k.close()
            return "sent", {}
        NL.run_slot = _rs
        NL.run_breaking = lambda at, c: []; NL.run_crime_alerts = lambda at, c: []
        k = NL.db(); k.execute("DELETE FROM slot_runs"); k.execute("INSERT INTO slot_runs(slot_key,slot_time,status,started,note) VALUES('x','x','done','x','seed')"); k.commit(); k.close()
        NL.HELD.clear()
    def tearDown(self): NL.run_slot = self._rs; NL.run_breaking = self._rb; NL.run_crime_alerts = self._rc
    def t(self, h, m): return datetime(2026, 11, 16, h, m, tzinfo=NL.ET)
    def test_restart_within_60_min_catches_up_once(self):
        NL.run_due(at=self.t(7, 20), hold_before=self.t(7, 15))
        self.assertIn("2026-11-16@morning", self.calls)
        self.assertNotIn("2026-11-16@morning", NL.HELD)
        k = NL.db(); r = k.execute("SELECT status, note FROM slot_runs WHERE slot_key='2026-11-16@morning'").fetchone(); k.close()
        self.assertEqual(r["status"], "done")
        self.assertIn("catch-up", r["note"])
        # second tick must not send again (slot already done; UNIQUE(subscriber, slot) + Resend idempotency also apply in run_slot)
        before = list(self.calls)
        NL.run_due(at=self.t(7, 21), hold_before=self.t(7, 15))
        self.assertEqual(self.calls, before)

    def test_skip_list_holds_even_after_clean_handoff(self):
        # the Dec 4 morning slot is on restart_catchup_skip: never auto-sent, with or without hold_before
        for hb in (None, self.t(7, 25)):
            NL.HELD.clear(); self.calls.clear()
            c = NL.cfg(); c["restart_catchup_skip"] = ["2026-11-16@morning"]
            orig = NL.cfg; NL.cfg = lambda: c
            try: NL.run_due(at=self.t(7, 32), hold_before=hb)
            finally: NL.cfg = orig
            self.assertNotIn("2026-11-16@morning", self.calls)
            self.assertIn("2026-11-16@morning", NL.HELD)
            k = NL.db(); r = k.execute("SELECT * FROM slot_runs WHERE slot_key='2026-11-16@morning'").fetchone(); k.close()
            self.assertIsNone(r)

    def test_default_skip_lists_dec4_morning(self):
        self.assertIn("2026-12-04@morning", NL.DEFAULTS["restart_catchup_skip"])

    def test_restart_after_60_min_holds(self):
        NL.run_due(at=self.t(8, 10), hold_before=self.t(8, 5))
        self.assertNotIn("2026-11-16@morning", self.calls); self.assertIn("2026-11-16@morning", NL.HELD)
        k = NL.db(); r = k.execute("SELECT * FROM slot_runs WHERE slot_key='2026-11-16@morning'").fetchone(); k.close()
        self.assertIsNone(r)   # no row: owner send_now still possible, normal 'skipped' lands after the window
    def test_up_before_slot_runs_on_time(self):
        NL.run_due(at=self.t(7, 0) + timedelta(seconds=40), hold_before=self.t(6, 50))
        self.assertIn("2026-11-16@morning", self.calls)
    def test_no_hold_after_handoff(self):
        NL.run_due(at=self.t(7, 20), hold_before=None)
        self.assertIn("2026-11-16@morning", self.calls)
    def test_after_window_skipped(self):
        NL.run_due(at=self.t(9, 30), hold_before=self.t(9, 20))
        self.assertNotIn("2026-11-16@morning", self.calls)
        k = NL.db(); r = k.execute("SELECT status FROM slot_runs WHERE slot_key='2026-11-16@morning'").fetchone(); k.close()
        self.assertEqual(r["status"], "skipped")
class RenderAppHook(unittest.TestCase):
    def test_scheduler_marks_restored_and_calls_run_due(self):
        src = open(os.path.join(os.path.dirname(NL.__file__), "render_app.py"), encoding="utf-8").read()
        self.assertIn("def _nl_mark_restored_if_ready(", src)
        self.assertIn("_nl_mark_restored_if_ready()", src)
        self.assertIn("st.get(\"rows\", 0) > 0", src)
        self.assertIn("restart_catchup_minutes", open(NL.__file__, encoding="utf-8").read())

if __name__ == "__main__": unittest.main()
