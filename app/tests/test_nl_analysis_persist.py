"""newsletter_analysis.json survives deploys (the 6:07 PM ET Dec 4 deploy wiped it).

Run: cd app && python3 -m unittest tests.test_nl_analysis_persist -v
"""
from __future__ import annotations

import json, os, shutil, tempfile, unittest

import nl_analysis_persist as N


def write(path, items=None, generated_at="2026-12-04T23:00:00+00:00", raw=None):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if raw is not None:
        with open(path, "w") as f: f.write(raw)
        return
    with open(path, "w") as f: json.dump({"generated_at": generated_at, "items": items if items is not None else {}, "lead": "x"}, f)


def items(n):
    return {f"{i:016x}": {"what": "w", "why": "y"} for i in range(n)}


class T(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="nlap_")
        self.live = os.path.join(self.td, "live", "newsletter_analysis.json")
        self.disk = os.path.join(self.td, "disk", "newsletter_analysis", "newsletter_analysis.json")
        self._old = dict(N.STATE); self._live = N.live_path
        N.live_path = lambda: self.live
        self._env = os.environ.get("BN_NL_ANALYSIS_DISK")
        os.environ["BN_NL_ANALYSIS_DISK"] = self.disk

    def tearDown(self):
        N.live_path = self._live
        if self._env is None: os.environ.pop("BN_NL_ANALYSIS_DISK", None)
        else: os.environ["BN_NL_ANALYSIS_DISK"] = self._env
        N.STATE.clear(); N.STATE.update(self._old)
        shutil.rmtree(self.td, ignore_errors=True)

    def test_deploy_wipe_then_boot_restore(self):
        write(self.live, items(8))
        self.assertTrue(N.save_once()); self.assertTrue(os.path.isfile(self.disk))
        os.unlink(self.live)                                     # the deploy wipes the ephemeral copy
        self.assertTrue(N.restore_on_boot())
        self.assertEqual(N.stats(self.live)["notes"], 8)

    def test_empty_never_overwrites_either_direction(self):
        write(self.disk, items(8)); write(self.live, items={})
        self.assertFalse(N.save_once()); self.assertEqual(N.stats(self.disk)["notes"], 8)
        write(self.live, raw="")
        self.assertTrue(N.restore_on_boot())                      # live empty -> the disk copy installs
        self.assertEqual(N.stats(self.live)["notes"], 8)
        write(self.disk, raw="{"); 
        ok, why = N.should_restore(self.live, self.disk)
        self.assertFalse(ok); self.assertIn("REJECTED", why)

    def test_newer_issue_with_fewer_items_wins_older_does_not(self):
        write(self.live, items(10), generated_at="2026-12-04T11:00:00+00:00")        # morning
        write(self.disk, items(6), generated_at="2026-12-04T23:00:00+00:00")         # evening, fewer stories
        ok, why = N.should_restore(self.live, self.disk)
        self.assertTrue(ok, why)
        write(self.disk, items(30), generated_at="2026-12-04T09:00:00+00:00")
        write(self.live, items(10), generated_at="2026-12-04T11:00:00+00:00")
        self.assertTrue(N.should_restore(self.live, self.disk)[0])                   # older but richer: old rule allows it
        write(self.disk, items(5), generated_at="2026-12-04T09:00:00+00:00")
        ok, why = N.should_restore(self.live, self.disk)
        self.assertFalse(ok); self.assertIn("older", why)

    def test_kill_switch(self):
        os.environ["BN_NL_ANALYSIS_DISK"] = "0"
        self.assertIsNone(N.disk_path()); self.assertFalse(N.restore_on_boot()); self.assertFalse(N.save_once())

    def test_no_postgres_no_network(self):
        with open(N.__file__, encoding="utf-8") as f: src = f.read()
        for word in ("psycopg", "DATABASE_URL", "urllib", "requests", "socket"):
            self.assertNotIn(word, src)


if __name__ == "__main__":
    unittest.main()
