"""Postgres dual-write guards (pg_durable.py). No network, no DATABASE_URL, no real Postgres.

Run: cd app && python3 -m unittest tests.test_pg_durable -v
"""
import os, sqlite3, sys, tempfile, time, unittest
from datetime import datetime, timezone, timedelta

TMP = tempfile.mkdtemp(prefix="pgdur_")
os.environ["BN_PG_DURABLE"] = "0"          # never try a real connection in these tests
os.environ.pop("DATABASE_URL", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pg_durable as P
import nl_restore_guard as G


def _stats(rows, active, newest=None):
    raw = newest or ""
    parsed = G._parse_ts(newest) if newest else None
    return {"rows": rows, "active": active, "newest": parsed, "newest_raw": raw}


def _nl_db(path, rows, active=None, newest="2026-12-04T14:00:00Z"):
    """Write a tiny newsletter.db. `active` of the `rows` are status=active; the rest pending."""
    if os.path.exists(path):
        os.unlink(path)
    if active is None:
        active = rows
    k = sqlite3.connect(path)
    k.execute("CREATE TABLE subscribers(id INTEGER PRIMARY KEY, email TEXT, status TEXT, created TEXT, updated TEXT, last_sent_at TEXT)")
    k.execute("CREATE TABLE events(id INTEGER PRIMARY KEY, ts TEXT, kind TEXT, detail TEXT)")
    for i in range(rows):
        st = "active" if i < active else "pending"
        email = f"s{i}@test.example"
        k.execute("INSERT INTO subscribers(email,status,created,updated,last_sent_at) VALUES(?,?,?,?,?)",
                  (email, st, newest, newest, newest))
    k.execute("INSERT INTO events(ts,kind,detail) VALUES(?,?,?)", (newest, "info", "t"))
    k.commit(); k.close()
    return path


class Guards(unittest.TestCase):
    def test_empty_sqlite_never_pushes_over_postgres(self):
        ok, why = P.should_push_newsletter(_stats(5, 3, "2026-12-04T14:00:00Z"), _stats(0, 0))
        self.assertFalse(ok)
        self.assertIn("0-row", why)

    def test_empty_postgres_never_pulls_over_live(self):
        ok, why = P.should_pull_newsletter(_stats(5, 3, "2026-12-04T14:00:00Z"), _stats(0, 0))
        self.assertFalse(ok)
        self.assertIn("0-row", why)

    def test_empty_dest_accepts_nonempty_src(self):
        ok, why = P.should_push_newsletter(_stats(0, 0), _stats(5, 3, "2026-12-04T14:00:00Z"))
        self.assertTrue(ok)
        ok, why = P.should_pull_newsletter(_stats(0, 0), _stats(5, 3, "2026-12-04T14:00:00Z"))
        self.assertTrue(ok)

    def test_fewer_rows_or_active_rejected(self):
        dest = _stats(5, 3, "2026-12-04T14:00:00Z")
        ok, why = P.should_push_newsletter(dest, _stats(2, 2, "2026-12-04T15:00:00Z"))
        self.assertFalse(ok)
        self.assertIn("fewer", why)
        ok, why = P.should_push_newsletter(dest, _stats(5, 1, "2026-12-04T15:00:00Z"))
        self.assertFalse(ok)
        self.assertIn("fewer active", why)

    def test_older_newest_rejected(self):
        dest = _stats(5, 3, "2026-12-04T16:00:00Z")
        ok, why = P.should_push_newsletter(dest, _stats(5, 3, "2026-12-04T12:00:00Z"))
        self.assertFalse(ok)
        self.assertIn("older", why)

    def test_equal_or_better_allowed(self):
        dest = _stats(5, 3, "2026-12-04T14:00:00Z")
        ok, why = P.should_push_newsletter(dest, _stats(5, 3, "2026-12-04T14:00:00Z"))
        self.assertTrue(ok)
        ok, why = P.should_push_newsletter(dest, _stats(6, 4, "2026-12-04T15:00:00Z"))
        self.assertTrue(ok)

    def test_live_5_3_matches_current_counts(self):
        # The live list is 5 rows / 3 active; a 0-row or 2-row incoming copy must lose.
        dest = _stats(5, 3, "2026-12-04T00:00:37Z")
        self.assertFalse(P.should_push_newsletter(dest, _stats(0, 0))[0])
        self.assertFalse(P.should_push_newsletter(dest, _stats(2, 2, "2026-12-05T00:00:00Z"))[0])
        self.assertTrue(P.should_push_newsletter(dest, _stats(5, 3, "2026-12-04T00:00:37Z"))[0])

    def test_blob_empty_never_overwrites(self):
        ok, why = P.should_replace_blob(100, 0)
        self.assertFalse(ok)
        self.assertIn("empty", why)
        ok, why = P.should_replace_blob(100, 20)
        self.assertFalse(ok)
        self.assertIn("smaller", why)
        ok, why = P.should_replace_blob(0, 50)
        self.assertTrue(ok)
        ok, why = P.should_replace_blob(100, 80)
        self.assertTrue(ok)

    def test_identifiers_and_types(self):
        self.assertEqual(P._qi("subscribers"), '"subscribers"')
        with self.assertRaises(ValueError):
            P._qi("subscribers; drop")
        with self.assertRaises(ValueError):
            P._qi("nl;x")
        self.assertEqual(P._pg_type("INTEGER PRIMARY KEY AUTOINCREMENT"), "BIGINT")
        self.assertEqual(P._pg_type("TEXT"), "TEXT")
        self.assertEqual(P._pg_type("BLOB"), "BYTEA")
        self.assertEqual(P._pg_type("REAL"), "DOUBLE PRECISION")

    def test_dsn_adds_sslmode_prefer(self):
        self.assertIn("sslmode=prefer", P._dsn("postgresql://u:p@host/db"))
        self.assertIn("sslmode=require", P._dsn("postgresql://u:p@host/db?sslmode=require"))
        # never leak a password into a failure message: function returns the url, we only check flags
        self.assertTrue(P._dsn("postgresql://u:p@host/db").startswith("postgresql://"))

    def test_enabled_off_without_url(self):
        self.assertFalse(P.enabled())
        self.assertIsNone(P.connect())

    def test_watch_sqlite_schedules(self):
        P._dirty.clear()
        db = os.path.join(TMP, "watch.db")
        k = sqlite3.connect(db)
        k.execute("CREATE TABLE t(x INT)")
        k = P.watch_sqlite(k)
        k.execute("INSERT INTO t VALUES(1)")
        k.commit()
        self.assertTrue(P._dirty.is_set())
        # wrapping twice is idempotent
        k2 = P.watch_sqlite(k)
        self.assertIs(k2, k)
        k.close()

    def test_sqlite_table_dump_roundtrip_shape(self):
        path = _nl_db(os.path.join(TMP, "nl.db"), 5, 3)
        tables = {n: (cols, rows) for n, cols, _cn, rows in P._sqlite_tables(path)}
        self.assertIn("subscribers", tables)
        self.assertEqual(len(tables["subscribers"][1]), 5)
        st = G.stats(path)
        self.assertEqual((st["rows"], st["active"]), (5, 3))

    def test_push_does_not_call_connection_executemany(self):
        # psycopg 3 Connection has execute() but not executemany(); the live
        # #605 boot hit AttributeError: 'Connection' object has no attribute 'executemany'.
        with open(P.__file__) as f:
            src = f.read()
        self.assertNotIn("conn.executemany", src)
        self.assertIn("cur.executemany", src)

    def test_status_has_no_url(self):
        st = P.status()
        self.assertIn("on", st)
        self.assertIn("newsletter_rows", st)
        blob = str(st)
        self.assertNotIn("postgresql", blob.lower())
        self.assertNotIn("DATABASE_URL", blob)

    def test_hooks_wired(self):
        root = os.path.dirname(P.__file__)
        with open(os.path.join(root, "render_app.py")) as f:
            src = f.read()
        self.assertIn("pg_durable.restore_on_boot()", src)
        self.assertIn("pg_durable.start()", src)
        self.assertIn('"pg": _pg_status()', src)
        with open(os.path.join(root, "newsletter.py")) as f:
            nl = f.read()
        self.assertIn("pg_durable.watch_sqlite", nl)
        # In the git checkout, requirements.txt sits next to app/. In the Render
        # image only app/ is copied to /workspace/blackout, so require the package
        # itself rather than the repo-root file.
        req_path = os.path.join(os.path.dirname(root), "requirements.txt")
        if os.path.isfile(req_path):
            with open(req_path) as f:
                self.assertIn("psycopg", f.read())
        else:
            import importlib.util
            self.assertIsNotNone(importlib.util.find_spec("psycopg"), "psycopg must be installed in the image")


if __name__ == "__main__":
    unittest.main()
