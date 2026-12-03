"""Dec 2 2026 (Matt: "Don't let this happen again"): a 0-row newsletter.db can never overwrite a non-empty subscriber DB.
Covers box restore / deploy handoff (should_restore), disk-mirror save (should_save + disk_persist.save_once), handoff export and wipe recovery.
Run: cd app && python3 -m unittest tests.test_nl_wipe_guard_dec2 -v"""
import os, shutil, sqlite3, sys, tempfile, time, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import nl_restore_guard as G
from tests.test_nl_restore_guard import make_db, LIVE, STALE

class Wipe(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="nlwipe_"); j = lambda n: os.path.join(self.td, n)
        self.live, self.inc, self.bak = j("live.db"), j("inc.db"), j("bak.db")
        os.environ.pop("BN_NL_FORCE_RESTORE", None)
    def tearDown(self):
        os.environ.pop("BN_NL_FORCE_RESTORE", None); shutil.rmtree(self.td, ignore_errors=True)
    def rows(self, p): return G.stats(p)["rows"]

    def test_zero_row_copy_rejected_over_non_empty_live(self):
        make_db(self.live, LIVE); make_db(self.inc, [])
        ok, why = G.should_restore(self.live, self.inc)
        self.assertFalse(ok); self.assertIn("REJECTED 0-row", why); self.assertEqual(self.rows(self.live), 7)
    def test_zero_row_copy_rejected_even_over_empty_or_missing_live(self):
        make_db(self.inc, [])
        make_db(self.live, []); self.assertFalse(G.should_restore(self.live, self.inc)[0])
        self.assertFalse(G.should_restore(os.path.join(self.td, "nope.db"), self.inc)[0])
    def test_missing_table_counts_as_zero_rows(self):
        sqlite3.connect(self.inc).close(); make_db(self.live, LIVE)
        self.assertFalse(G.should_restore(self.live, self.inc)[0])
    def test_force_flag_is_explicit_only(self):
        make_db(self.live, LIVE); make_db(self.inc, [])
        self.assertTrue(G.should_restore(self.live, self.inc, force=True)[0])
        os.environ["BN_NL_FORCE_RESTORE"] = "1"; self.assertTrue(G.should_restore(self.live, self.inc)[0])
    def test_non_empty_copy_onto_empty_live_still_allowed(self):
        make_db(self.live, []); make_db(self.inc, STALE)
        self.assertTrue(G.should_restore(self.live, self.inc)[0])

    def test_save_guard_zero_rows_over_backup(self):
        make_db(self.live, []); make_db(self.bak, LIVE)
        ok, why = G.should_save(self.live, self.bak); self.assertFalse(ok); self.assertIn("REJECTED saving a 0-row", why)
    def test_save_guard_much_smaller(self):
        make_db(self.live, LIVE[:2]); make_db(self.bak, LIVE)
        self.assertFalse(G.should_save(self.live, self.bak)[0])
    def test_save_guard_unsubscribe_and_growth_ok(self):
        un = [dict(r) for r in LIVE]; un[0]["status"] = "unsubscribed"
        make_db(self.live, un); make_db(self.bak, LIVE); self.assertTrue(G.should_save(self.live, self.bak)[0])
        make_db(self.live, LIVE + [{"email": "n@example.invalid", "status": "active"}]); self.assertTrue(G.should_save(self.live, self.bak)[0])

    def test_recover_if_wiped_restores_last_non_empty_backup(self):
        make_db(self.live, []); empty = os.path.join(self.td, "empty.db"); make_db(empty, []); make_db(self.bak, LIVE)
        logs = []
        used = G.recover_if_wiped(self.live, [empty, self.bak], log=logs.append)
        self.assertEqual(used, self.bak); self.assertEqual(G.stats(self.live)["active"], 5); self.assertTrue(any("WIPE RECOVERY" in m for m in logs))
    def test_recover_never_touches_non_empty_live(self):
        make_db(self.live, STALE); make_db(self.bak, LIVE)
        self.assertIsNone(G.recover_if_wiped(self.live, [self.bak])); self.assertEqual(self.rows(self.live), 5)
    def test_recover_missing_live(self):
        make_db(self.bak, LIVE); gone = os.path.join(self.td, "gone.db")
        self.assertEqual(G.recover_if_wiped(gone, [self.bak]), self.bak); self.assertEqual(self.rows(gone), 7)
    def test_keep_lastgood_never_saves_empty(self):
        lg = os.path.join(self.td, "lg.db"); make_db(self.live, LIVE)
        self.assertTrue(G.keep_lastgood(self.live, lg)); self.assertEqual(self.rows(lg), 7)
        make_db(self.live, []); old = time.time() - 4000; os.utime(lg, (old, old))
        self.assertFalse(G.keep_lastgood(self.live, lg)); self.assertEqual(self.rows(lg), 7)

class DiskMirror(unittest.TestCase):
    """disk_persist.save_once must not replace a good mirror with a wiped live DB (the Dec 2 3:59 PM ET failure)."""
    def test_save_once_keeps_good_mirror(self):
        import disk_persist as D
        td = tempfile.mkdtemp(prefix="nlmirror_"); base = os.path.join(td, "base"); mir = os.path.join(td, "mirror"); os.makedirs(base); os.makedirs(mir)
        oB, oM, oF, oOn = D.BASE, D.MIRROR, D.files, D.on
        try:
            D.BASE, D.MIRROR = base, mir; D.files = lambda: ["newsletter.db"]; D._seen.clear()
            make_db(os.path.join(base, "newsletter.db"), LIVE); self.assertEqual(D.save_once(force=True), ["newsletter.db"])
            self.assertEqual(G.stats(os.path.join(mir, "newsletter.db"))["rows"], 7)
            make_db(os.path.join(base, "newsletter.db"), [])                      # the wipe
            self.assertEqual(D.save_once(force=True), [])
            self.assertEqual(G.stats(os.path.join(mir, "newsletter.db"))["rows"], 7)
            self.assertIn("REJECTED", D.STATE["last_error"])
            # boot after the wipe restores the good mirror, and an empty mirror never restores over anything
            D.on = lambda: True
            make_db(os.path.join(base, "newsletter.db"), []); D.restore_on_boot()
            self.assertEqual(G.stats(os.path.join(base, "newsletter.db"))["rows"], 7)
        finally:
            D.BASE, D.MIRROR, D.files, D.on = oB, oM, oF, oOn; D._seen.clear(); shutil.rmtree(td, ignore_errors=True)

if __name__ == "__main__": unittest.main()
