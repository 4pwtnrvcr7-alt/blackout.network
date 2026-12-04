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

    def test_dsn_adds_keepalives(self):
        dsn = P._dsn("postgresql://u:p@host/db")
        self.assertIn("sslmode=prefer", dsn)
        self.assertIn("keepalives=1", dsn)
        self.assertIn("keepalives_idle=30", dsn)
        already = P._dsn("postgresql://u:p@host/db?sslmode=require&keepalives=1")
        self.assertIn("sslmode=require", already)
        self.assertEqual(already.count("keepalives=1"), 1)

    def test_transient_ssl_eof(self):
        class OperationalError(Exception):
            pass
        OperationalError.__name__ = "OperationalError"
        self.assertTrue(P._transient(OperationalError("consuming input failed: SSL SYSCALL error: EOF detected")))
        class InterfaceError(Exception):
            pass
        InterfaceError.__name__ = "InterfaceError"
        self.assertTrue(P._transient(InterfaceError("connection already closed")))
        self.assertTrue(P._transient(RuntimeError("SSL SYSCALL error: EOF detected")))
        self.assertFalse(P._transient(ValueError("bad identifier")))

    def test_flush_retries_on_ssl_eof(self):
        class OperationalError(Exception):
            pass
        OperationalError.__name__ = "OperationalError"
        hits = {"n": 0}

        class FakeConn:
            def execute(self, sql, params=None):
                class R:
                    def fetchone(self_):
                        if "COUNT" in sql:
                            return (2,)
                        return (1,)
                    def fetchall(self_):
                        return []
                return R()
            def commit(self):
                pass
            def rollback(self):
                pass
            def close(self):
                pass
            def cursor(self):
                raise AssertionError("not used")

        def boom_then_ok(url=None):
            hits["n"] += 1
            if hits["n"] == 1:
                raise OperationalError("consuming input failed: SSL SYSCALL error: EOF detected")
            return FakeConn()

        def schema(conn):
            return None

        def sync(conn, path=None):
            P.STATE["newsletter_rows"] = 5
            P.STATE["newsletter_active"] = 3
            return "skipped", "ok", {"rows": 5, "active": 3}

        def blobs(box, only=None):
            P.STATE["blobs"] = 2
            return 2

        def stats(conn):
            return {"rows": 5, "active": 3, "newest": None, "newest_raw": ""}

        prev = (P.connect, P.ensure_schema, P.sync_newsletter, P.push_blobs, P.pg_newsletter_stats)
        orig_flag = os.environ.get("BN_PG_DURABLE")
        orig_url = os.environ.get("DATABASE_URL")
        try:
            os.environ["BN_PG_DURABLE"] = "1"
            os.environ["DATABASE_URL"] = "postgresql://u:p@host/db"
            P.connect = boom_then_ok
            P.ensure_schema = schema
            P.sync_newsletter = sync
            P.push_blobs = blobs
            P.pg_newsletter_stats = stats
            P.STATE["last_sync"] = None
            P.STATE["last_error"] = "stale"
            self.assertTrue(P.flush_all())
            self.assertEqual(hits["n"], 2)
            self.assertEqual(P.STATE["newsletter_rows"], 5)
            self.assertEqual(P.STATE["newsletter_active"], 3)
            self.assertEqual(P.STATE["blobs"], 2)
            self.assertIsNotNone(P.STATE["last_sync"])
            self.assertIsNone(P.STATE["last_error"])
        finally:
            P.connect, P.ensure_schema, P.sync_newsletter, P.push_blobs, P.pg_newsletter_stats = prev
            if orig_flag is None:
                os.environ.pop("BN_PG_DURABLE", None)
            else:
                os.environ["BN_PG_DURABLE"] = orig_flag
            if orig_url is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = orig_url

    def test_push_blobs_reconnects_after_drop(self):
        class OperationalError(Exception):
            pass
        OperationalError.__name__ = "OperationalError"
        tmp = os.path.join(TMP, "blobdir")
        os.makedirs(tmp, exist_ok=True)
        small = os.path.join(tmp, "votes.db")
        open(small, "wb").write(b"SQLite format 3\x00" + b"x" * 40)

        class Conn:
            def __init__(self, fail_first=False):
                self.fail_first = fail_first
                self.closed = False
                self.rows = {}
                self.n = 0
            def execute(self, sql, params=None):
                self.n += 1
                if self.fail_first and self.n == 1:
                    raise OperationalError("consuming input failed: SSL SYSCALL error: EOF detected")
                su = sql.upper()
                class R:
                    def fetchone(self_):
                        if "COUNT" in su:
                            return (len(self.rows),)
                        if "SELECT NBYTES" in su or "SHA256" in su:
                            name = params[0] if params else None
                            rec = self.rows.get(name)
                            return (rec[1], rec[0]) if rec else None
                        return None
                    def fetchall(self_):
                        return []
                return R()
            def commit(self):
                pass
            def rollback(self):
                pass
            def close(self):
                self.closed = True

        conns = {"n": 0, "items": []}
        def fake_connect(url=None):
            conns["n"] += 1
            c = Conn(fail_first=False)
            conns["items"].append(c)
            return c

        first = Conn(fail_first=True)
        box = [first]
        prev = (P.connect, P.ensure_schema, P.blob_paths, P._consistent_sqlite_copy)
        try:
            P.connect = fake_connect
            P.ensure_schema = lambda c: None
            P.blob_paths = lambda: {"votes.db": small}
            P._consistent_sqlite_copy = lambda src, dest: open(dest, "wb").write(open(src, "rb").read())
            n = P.push_blobs(box)
            self.assertGreaterEqual(n, 1)
            self.assertGreaterEqual(conns["n"], 1)  # reconnected after first EOF
            self.assertIsNot(box[0], first)
        finally:
            P.connect, P.ensure_schema, P.blob_paths, P._consistent_sqlite_copy = prev




if __name__ == "__main__":
    unittest.main()
