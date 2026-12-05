"""story_reports.json deploy persist: never let an empty file overwrite a non-empty one (same rule as newsletter.db).

Run: cd app && python3 -m unittest tests.test_story_reports_persist -v
"""
from __future__ import annotations

import json, os, shutil, sys, tempfile, unittest

import story_reports_persist as S


def write(path, notes=None, generated_at="2026-12-04T11:31:03+00:00", extra=None, raw=None):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if raw is not None:
        with open(path, "w") as f: f.write(raw)
        return
    d = {"generated_at": generated_at, "notes": notes if notes is not None else {}, "alias": {}}
    if extra: d.update(extra)
    with open(path, "w") as f: json.dump(d, f)


def notes(n, prefix="a"):
    return {f"{prefix}{i:015x}": {"what_happened": f"Brief {i}.", "analysis": "A."} for i in range(n)}


class T(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="srp_")
        self.live = os.path.join(self.td, "live.json")
        self.disk = os.path.join(self.td, "disk.json")
        self._old = dict(S.STATE); S.STATE.update(on=False, disk=None, restored=False, saved=None, last_error=None, last_why="")
        self._env = os.environ.get("BN_STORY_REPORTS_DISK")
        os.environ["BN_STORY_REPORTS_DISK"] = self.disk

    def tearDown(self):
        if self._env is None: os.environ.pop("BN_STORY_REPORTS_DISK", None)
        else: os.environ["BN_STORY_REPORTS_DISK"] = self._env
        S.STATE.clear(); S.STATE.update(self._old)
        shutil.rmtree(self.td, ignore_errors=True)

    def test_empty_and_invalid_are_not_full(self):
        self.assertFalse(S.stats(os.path.join(self.td, "missing.json"))["ok"])
        write(self.live, raw="")
        self.assertFalse(S.stats(self.live)["ok"])
        write(self.live, raw="{}")
        self.assertFalse(S.stats(self.live)["ok"])
        write(self.live, notes={})
        self.assertFalse(S.stats(self.live)["ok"])
        write(self.live, raw='{"notes": "nope"}')
        self.assertFalse(S.stats(self.live)["ok"])
        write(self.live, raw='{"notes":{')
        self.assertFalse(S.stats(self.live)["ok"])

    def test_full_file_counts_notes(self):
        write(self.live, notes=notes(3))
        st = S.stats(self.live)
        self.assertTrue(st["ok"]); self.assertEqual(st["notes"], 3)
        self.assertEqual(st["generated_at"], "2026-12-04T11:31:03+00:00")

    def test_restore_fills_missing_or_empty_live(self):
        write(self.disk, notes=notes(5))
        ok, why = S.should_restore(self.live, self.disk)
        self.assertTrue(ok, why); self.assertIn("no live", why)
        write(self.live, notes={})
        ok, why = S.should_restore(self.live, self.disk)
        self.assertTrue(ok, why)

    def test_empty_incoming_never_overwrites_full_live(self):
        write(self.live, notes=notes(5))
        write(self.disk, notes={})
        ok, why = S.should_restore(self.live, self.disk)
        self.assertFalse(ok); self.assertIn("REJECTED", why)
        write(self.disk, raw="")
        ok, why = S.should_restore(self.live, self.disk)
        self.assertFalse(ok)

    def test_thinner_or_older_incoming_rejected(self):
        write(self.live, notes=notes(5), generated_at="2026-12-04T12:00:00+00:00")
        write(self.disk, notes=notes(2), generated_at="2026-12-04T13:00:00+00:00")
        ok, why = S.should_restore(self.live, self.disk)
        self.assertFalse(ok, why); self.assertIn("fewer notes", why)
        write(self.disk, notes=notes(5), generated_at="2026-12-04T11:00:00+00:00")
        ok, why = S.should_restore(self.live, self.disk)
        self.assertFalse(ok, why); self.assertIn("older", why)

    def test_newer_or_richer_incoming_allowed(self):
        write(self.live, notes=notes(5), generated_at="2026-12-04T11:00:00+00:00")
        write(self.disk, notes=notes(5), generated_at="2026-12-04T12:00:00+00:00")
        ok, why = S.should_restore(self.live, self.disk)
        self.assertTrue(ok, why)
        write(self.disk, notes=notes(8), generated_at="2026-12-04T10:00:00+00:00")
        ok, why = S.should_restore(self.live, self.disk)
        self.assertTrue(ok, why)

    def test_save_never_writes_empty_over_full_disk(self):
        write(self.disk, notes=notes(5))
        write(self.live, notes={})
        ok, why = S.should_save(self.live, self.disk)
        self.assertFalse(ok); self.assertIn("REJECTED", why)
        # undated / same-timestamp thinner copy still never replaces the disk copy
        write(self.live, notes=notes(3), generated_at="2026-12-04T11:31:03+00:00")
        write(self.disk, notes=notes(5), generated_at="2026-12-04T11:31:03+00:00")
        ok, why = S.should_save(self.live, self.disk)
        self.assertFalse(ok); self.assertIn("fewer notes", why)

    def test_save_and_restore_roundtrip(self):
        # Point the module at our temp live + disk paths
        old_live = S.live_path
        S.live_path = lambda: self.live
        try:
            write(self.live, notes=notes(4), generated_at="2026-12-04T11:31:03+00:00")
            self.assertTrue(S.save_once())
            self.assertTrue(os.path.isfile(self.disk))
            self.assertEqual(S.stats(self.disk)["notes"], 4)
            os.unlink(self.live)
            self.assertTrue(S.restore_on_boot())
            self.assertTrue(os.path.isfile(self.live))
            self.assertEqual(S.stats(self.live)["notes"], 4)
            # empty live must not wipe the disk
            write(self.live, notes={})
            self.assertFalse(S.save_once())
            self.assertEqual(S.stats(self.disk)["notes"], 4)
        finally:
            S.live_path = old_live

    def test_kill_switch(self):
        os.environ["BN_STORY_REPORTS_DISK"] = "0"
        self.assertIsNone(S.disk_path())
        self.assertFalse(S.on())
        self.assertFalse(S.restore_on_boot())
        self.assertFalse(S.save_once())


class NewerWins(unittest.TestCase):
    """Dec 4 2026 6:08 PM ET: 'REJECTED: incoming has fewer notes (392 < 401); live kept' froze every story page on 6:31 AM data."""
    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="srp_newer_")
        self.live = os.path.join(self.td, "live.json"); self.inc = os.path.join(self.td, "inc.json")
    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def test_the_incident_392_vs_401_newer_is_accepted(self):
        write(self.live, notes=notes(401), generated_at="2026-12-04T11:31:03+00:00")
        write(self.inc, notes=notes(392), generated_at="2026-12-04T23:08:00+00:00")
        ok, why = S.should_restore(self.live, self.inc)
        self.assertTrue(ok, why); self.assertIn("newer", why); self.assertIn("9 expired", why)
        write(self.inc, notes=notes(385), generated_at="2026-12-04T23:25:17+00:00")
        ok, why = S.should_restore(self.live, self.inc)
        self.assertTrue(ok, why)

    def test_naive_and_z_timestamps_compare(self):
        write(self.live, notes=notes(10), generated_at="2026-12-04T11:00:00")
        write(self.inc, notes=notes(9), generated_at="2026-12-04T12:00:00Z")
        ok, why = S.should_restore(self.live, self.inc)
        self.assertTrue(ok, why)

    def test_more_than_half_dropped_is_rejected_even_when_newer(self):
        write(self.live, notes=notes(400), generated_at="2026-12-04T11:00:00+00:00")
        write(self.inc, notes=notes(150), generated_at="2026-12-04T23:00:00+00:00")
        ok, why = S.should_restore(self.live, self.inc)
        self.assertFalse(ok); self.assertIn("REJECTED", why); self.assertIn("truncated", why)
        write(self.inc, notes=notes(200), generated_at="2026-12-04T23:00:00+00:00")   # exactly half is allowed
        ok, why = S.should_restore(self.live, self.inc)
        self.assertTrue(ok, why)

    def test_zero_notes_and_corrupt_never_replace_even_when_newer(self):
        write(self.live, notes=notes(400), generated_at="2026-12-04T11:00:00+00:00")
        for kw in ({"notes": {}}, {"raw": ""}, {"raw": '{"generated_at": "2026-12-05T00:00:00+00:00", "notes": {'}):
            write(self.inc, generated_at="2026-12-05T00:00:00+00:00", **kw)
            ok, why = S.should_restore(self.live, self.inc)
            self.assertFalse(ok, why); self.assertIn("REJECTED", why)

    def test_older_file_with_fewer_or_equal_notes_rejected(self):
        write(self.live, notes=notes(400), generated_at="2026-12-04T11:00:00+00:00")
        write(self.inc, notes=notes(399), generated_at="2026-12-04T10:00:00+00:00")
        ok, why = S.should_restore(self.live, self.inc)
        self.assertFalse(ok); self.assertIn("older", why); self.assertIn("fewer notes", why)

    def test_same_timestamp_fewer_notes_rejected_undated_too(self):
        write(self.live, notes=notes(400), generated_at="2026-12-04T11:00:00+00:00")
        write(self.inc, notes=notes(399), generated_at="2026-12-04T11:00:00+00:00")
        self.assertFalse(S.should_restore(self.live, self.inc)[0])
        write(self.inc, notes=notes(399), generated_at="")
        self.assertFalse(S.should_restore(self.live, self.inc)[0])

    def test_save_direction_uses_the_same_rule(self):
        write(self.live, notes=notes(385), generated_at="2026-12-04T23:25:17+00:00")   # new live file
        write(self.inc, notes=notes(401), generated_at="2026-12-04T11:31:03+00:00")    # old disk copy
        ok, why = S.should_save(self.live, self.inc)
        self.assertTrue(ok, why)


class PushResponse(unittest.TestCase):
    def test_check_response_flags_a_refused_file(self):
        sys.path.insert(0, os.path.join(os.path.dirname(S.__file__), "..", "tools", "story_reports"))
        import push as P
        ok = json.dumps({"status": "ok", "installed": 1, "refused": []}).encode()
        self.assertEqual(P.check_response([(200, ok)]), "")
        bad = json.dumps({"status": "ok", "installed": 0, "refused": ["data/story_reports.json"],
                          "refused_why": {"data/story_reports.json": "REJECTED: incoming has fewer notes (392 < 401); live kept"}}).encode()
        self.assertIn("REJECTED", P.check_response([(200, bad)]))
        old_server = json.dumps({"status": "ok", "installed": 0, "refused": ["data/story_reports.json"]}).encode()   # no refused_why yet
        self.assertTrue(P.check_response([(200, old_server)]))
        other = json.dumps({"status": "ok", "installed": 1, "refused": ["blackout.db"]}).encode()
        self.assertEqual(P.check_response([(200, other)]), "")
        self.assertTrue(P.check_response([(200, b"<html>502")]))

    def test_push_script_exits_3_on_refusal_and_never_says_pushed(self):
        src = open(os.path.join(os.path.dirname(S.__file__), "..", "tools", "story_reports", "push.py"), encoding="utf-8").read()
        self.assertIn("return 3", src); self.assertIn("check_response(seen)", src)
        self.assertLess(src.index("check_response(seen)"), src.index("pushed 1 file"))

    def test_server_returns_refused_why(self):
        src = open(os.path.join(os.path.dirname(S.__file__), "render_app.py"), encoding="utf-8").read()
        self.assertEqual(src.count('"refused_why"'), 2)
        self.assertIn("REFUSED_WHY[m.name] = _why", src)


class Hooked(unittest.TestCase):
    def test_render_app_wires_restore_save_and_handoff(self):
        src = open(os.path.join(os.path.dirname(S.__file__), "render_app.py"), encoding="utf-8").read()
        self.assertIn("import story_reports_persist", src)
        self.assertIn("_SRP.restore_on_boot()", src)
        self.assertIn("_SRP.save_once()", src)
        self.assertIn('"data/story_reports.json", "newsletter_analysis.json"', src)
        self.assertIn("should_restore(", src)
        # When a box push already filled blackout.db, still fetch bulk if the briefs file is missing
        self.assertIn("_SRP.is_full()", src)
        # newsletter_analysis.json: same disk copy, same hooks (boot restore, guard on push, save after install, save at handoff end)
        self.assertIn("import nl_analysis_persist", src)
        self.assertIn("_NAP.restore_on_boot()", src)
        self.assertIn('if m.name == "newsletter_analysis.json":', src)
        self.assertIn("_NAP.save_once()", src)
        # #613 must stay out: no startup blob push into Postgres from this change
        import nl_analysis_persist as N
        with open(N.__file__, encoding="utf-8") as f: self.assertNotIn("pg_durable", f.read())


if __name__ == "__main__":
    unittest.main()
