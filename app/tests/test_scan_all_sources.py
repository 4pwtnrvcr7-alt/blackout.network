"""CI guard (blackout-network-source-health, Matt 2026-12-04: ALL SOURCES ALWAYS PUSHING ALL THE TIME).

Fails the build if the scheduler can skip, defer or demote any configured source in a cycle.
Run: cd app && NEWSLETTER_NO_WORKER=1 python3 -m unittest tests.test_scan_all_sources -v
"""
from __future__ import annotations

import io
import re
import sys
import time
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import scanner as S

SRC = (Path(__file__).resolve().parents[1] / "scanner.py").read_text()


class NoSkipLogic(unittest.TestCase):
    def test_no_lane_demotion_or_kick_code_in_scanner(self):
        for bad in (r"_SLOW\b", r"_kick_slow", r"_slow_worker", r"_partition_sources", r"_is_slow_fn", r"SLOW_EVERY_S", r"SLOW_MS", r"SLOW_FNS"):
            self.assertIsNone(re.search(bad, SRC), f"scanner.py must not contain {bad}: every source runs every cycle")

    def test_scan_iterates_the_full_sources_list(self):
        body = SRC[SRC.index("def scan("):SRC.index("def ingest_items(")]
        self.assertIn("_pool_fetch(list(SOURCES)", body)


class EverySourceEveryCycle(unittest.TestCase):
    def _run_scan(self, sources, **env):
        calls = []
        def mk(name, delay=0.0, boom=False):
            def fn():
                calls.append(name)
                time.sleep(delay)
                if boom:
                    raise RuntimeError("HTTPError: 429 Too Many Requests")
                return [], {}
            return (name, "http://x.test/" + re.sub(r"\W", "", name), fn)
        pairs = [mk(*a) if isinstance(a, tuple) else mk(a) for a in sources]
        tmp = tempfile.mkdtemp()
        with mock.patch.object(S, "SOURCES", pairs), mock.patch.object(S, "FAILED_SOURCES", []), \
             mock.patch.object(S, "DB", str(Path(tmp) / "t.db")), mock.patch.object(S, "geo_hook", create=True, new=None):
            buf = io.StringIO()
            with redirect_stdout(buf):
                r1 = S.scan("test1")
                r2 = S.scan("test2")
        return calls, r1, r2, buf.getvalue(), len(pairs)

    def test_every_source_is_called_every_cycle_even_after_slow_or_failing_cycles(self):
        names = ["a", ("slow", 0.4), ("bad", 0.0, True), "d", "e", ("gdelt-like", 0.3), "g", "h"]
        calls, r1, r2, out, n = self._run_scan(names)
        self.assertEqual(r1["status"], "ok"); self.assertEqual(r2["status"], "ok")
        for key in ("a", "slow", "bad", "d", "e", "gdelt-like", "g", "h"):
            self.assertEqual(calls.count(key), 2, f"{key} must be fetched in each of the 2 cycles")
        self.assertEqual(r1["configured_sources"], n); self.assertEqual(r1["fetched_sources"], n)
        self.assertEqual(r2["configured_sources"], n); self.assertEqual(r2["fetched_sources"], n)
        self.assertIn(f"configured={n} fetched={n}", out)
        self.assertIn("scan watchdog:", out)
        self.assertIn("failing=['bad']", out)

    def test_budget_overrun_counts_the_source_as_failed_not_skipped(self):
        pairs = [("fast", "http://f", lambda: ([], {})), ("hung", "http://h", lambda: (time.sleep(1.5), ([], {}))[1])]
        out = S._pool_fetch(pairs, workers=2, budget_s=0.3)
        self.assertEqual(sorted(r["name"] for r in out), ["fast", "hung"])
        hung = [r for r in out if r["name"] == "hung"][0]
        self.assertEqual(hung["ok"], 0); self.assertIn("TimeoutError", hung["err"])

    def test_pool_returns_exactly_one_result_per_source_for_a_large_set(self):
        pairs = [(f"s{i}", f"http://x/{i}", (lambda: ([], {}))) for i in range(200)]
        out = S._pool_fetch(pairs, workers=16)
        self.assertEqual(len(out), 200)
        self.assertEqual(len({r["name"] for r in out}), 200)


if __name__ == "__main__":
    unittest.main()
