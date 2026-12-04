"""Dual-write newsletter.db and durable file blobs to Render Postgres (Dec 4 2026).

Activated when DATABASE_URL is set. No-op otherwise. Never prints the connection string.

Newsletter rows are stored as real tables (nl_*). Other SQLite files, comms_v2.db and
story_reports.json are stored as bytea blobs. Rebuildable caches (crime rates, map3 last_good,
wx, story photos, x7 log) are not persisted here.

Empty-never-overwrites: a 0-row or much-smaller subscriber list never replaces a non-empty
Postgres copy (same rules as nl_restore_guard.should_save / should_restore). The same rule
applies in the other direction on boot, and empty blobs never replace non-empty ones.
"""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import threading
import time
import traceback

BASE = os.path.dirname(os.path.abspath(__file__))
NL_PREFIX = "nl_"
MAX_BLOB_MB = max(8, int(os.environ.get("BN_PG_BLOB_MAX_MB", "100")))
SYNC_S = max(15, int(os.environ.get("BN_PG_SYNC_S", "30")))
FLUSH_ATTEMPTS = max(1, int(os.environ.get("BN_PG_FLUSH_ATTEMPTS", "3")))
EXTRA_SQLITE = (
    "story_writer.db", "story_places.db", "xtags.db", "cards.db",
    "wire_translate.db", "wire_lastgood.db", "votes.db", "source_submissions.db",
    "webpush.db",
)
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
STATE = {
    "on": False, "url_set": False, "newsletter_rows": 0, "newsletter_active": 0,
    "blobs": 0, "last_sync": None, "last_error": None, "last_reason": "",
    "pushed": False, "pulled": False,
}
_lock = threading.Lock()
_dirty = threading.Event()
_stop = threading.Event()
_started = False
_worker = None


def _log(msg):
    print("pg_durable: " + msg, flush=True)


def enabled():
    if os.environ.get("BN_PG_DURABLE", "").strip() == "0":
        return False
    return bool(database_url())


def database_url():
    return (os.environ.get("DATABASE_URL") or "").strip()


def _qi(name):
    if not _IDENT.match(name or ""):
        raise ValueError("bad identifier")
    return '"' + name + '"'


def _pg_type(decl):
    d = (decl or "TEXT").upper()
    if "BLOB" in d or "BINARY" in d:
        return "BYTEA"
    if "INT" in d:
        return "BIGINT"
    if "REAL" in d or "FLOA" in d or "DOUB" in d:
        return "DOUBLE PRECISION"
    return "TEXT"


def _dsn(url):
    """Append sslmode=prefer and libpq keepalives when unset. Never log the result."""
    out = url
    def _add(fragment):
        nonlocal out
        out = out + ("&" if "?" in out else "?") + fragment
    if "sslmode=" not in out:
        _add("sslmode=prefer")
    if "keepalives=" not in out:
        _add("keepalives=1&keepalives_idle=30&keepalives_interval=10&keepalives_count=5")
    return out


def _transient(ex):
    """True when a Postgres/SSL drop is worth a fresh connection and retry."""
    name = type(ex).__name__
    if name in ("OperationalError", "InterfaceError"):
        return True
    msg = str(ex).lower()
    needles = (
        "ssl syscall", "eof detected", "consuming input", "server closed",
        "connection already closed", "connection refused", "connection reset",
        "broken pipe", "terminating connection", "could not receive data",
        "ssl error", "connection timed out",
    )
    return any(s in msg for s in needles)


def _close(conn):
    if conn is None:
        return
    try:
        conn.rollback()
    except Exception:
        pass
    try:
        conn.close()
    except Exception:
        pass


def connect(url=None):
    """Open a new connection each call (no long-lived pool). Caller must _close. Never logs the URL."""
    u = url or database_url()
    if not u:
        return None
    import psycopg
    return psycopg.connect(_dsn(u), connect_timeout=10)


def ensure_schema(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS durable_blobs (
             name TEXT PRIMARY KEY,
             payload BYTEA NOT NULL,
             sha256 TEXT NOT NULL,
             nbytes BIGINT NOT NULL,
             updated TIMESTAMPTZ NOT NULL DEFAULT NOW())"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS durable_meta (
             key TEXT PRIMARY KEY,
             value TEXT)"""
    )
    conn.commit()


def pg_newsletter_stats(conn):
    """Same shape as nl_restore_guard.stats: {rows, active, newest, newest_raw}."""
    out = {"rows": 0, "active": 0, "newest": None, "newest_raw": ""}
    try:
        cur = conn.execute(
            "SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name='nl_subscribers'"
        )
        if cur.fetchone() is None:
            return out
        out["rows"] = int(conn.execute("SELECT COUNT(*) FROM nl_subscribers").fetchone()[0])
        try:
            out["active"] = int(
                conn.execute("SELECT COUNT(*) FROM nl_subscribers WHERE status='active'").fetchone()[0]
            )
        except Exception:
            out["active"] = 0
        import nl_restore_guard as G
        cols = [r[0] for r in conn.execute(
            """SELECT column_name FROM information_schema.columns
               WHERE table_schema='public' AND table_name='nl_subscribers'"""
        ).fetchall()]
        use = [c for c in G.TS_COLS if c in cols]
        best, best_raw = None, ""
        for c in use:
            rows = conn.execute(
                f"SELECT {_qi(c)} FROM nl_subscribers WHERE {_qi(c)} IS NOT NULL AND TRIM({_qi(c)})<>''"
            ).fetchall()
            for (t,) in rows:
                p = G._parse_ts(t)
                if p is None:
                    continue
                from datetime import timezone
                if p.tzinfo is None:
                    p = p.replace(tzinfo=timezone.utc)
                if best is None or p > best:
                    best, best_raw = p, str(t)
        out["newest"], out["newest_raw"] = best, best_raw
    except Exception:
        return {"rows": 0, "active": 0, "newest": None, "newest_raw": ""}
    return out


def should_push_newsletter(pg_stats, sqlite_stats, force=False):
    """May we copy sqlite -> Postgres? Never when incoming has 0 rows, or shrinks a non-empty PG list."""
    import nl_restore_guard as G
    if force or G.force_allowed():
        return True, "forced"
    inc, dest = sqlite_stats, pg_stats
    desc = f"sqlite {inc['active']} active/{inc['rows']} rows; postgres {dest['active']} active/{dest['rows']} rows"
    if inc["rows"] == 0:
        return False, "REJECTED 0-row sqlite newsletter; leaving postgres untouched; " + desc
    if dest["rows"] == 0 and dest["active"] == 0:
        return True, "postgres empty; installing sqlite copy; " + desc
    why = []
    if inc["active"] < dest["active"]:
        why.append(f"fewer active ({inc['active']} < {dest['active']})")
    if inc["rows"] < dest["rows"]:
        why.append(f"fewer rows ({inc['rows']} < {dest['rows']})")
    if inc["newest"] is not None and dest["newest"] is not None and inc["newest"] < dest["newest"]:
        why.append(f"older (newest {inc.get('newest_raw')} < {dest.get('newest_raw')})")
    if why:
        return False, "skipping push of newsletter to postgres: sqlite is " + " and ".join(why) + "; " + desc
    return True, "copy ok; " + desc


def should_pull_newsletter(sqlite_stats, pg_stats, force=False):
    """May we install Postgres into the live sqlite file? Same empty-never-overwrites rule."""
    import nl_restore_guard as G
    if force or G.force_allowed():
        return True, "forced"
    live, inc = sqlite_stats, pg_stats
    desc = f"live {live['active']} active/{live['rows']} rows; postgres {inc['active']} active/{inc['rows']} rows"
    if inc["rows"] == 0:
        return False, "REJECTED 0-row postgres newsletter; keeping the live list; " + desc
    if live["rows"] == 0 and live["active"] == 0:
        return True, "no live subscriber list; installing postgres copy; " + desc
    why = []
    if inc["active"] < live["active"]:
        why.append(f"fewer active ({inc['active']} < {live['active']})")
    if inc["rows"] < live["rows"]:
        why.append(f"fewer rows ({inc['rows']} < {live['rows']})")
    if inc["newest"] is not None and live["newest"] is not None and inc["newest"] < live["newest"]:
        why.append(f"older (newest {inc.get('newest_raw')} < {live.get('newest_raw')})")
    if why:
        return False, "skipping pull of newsletter from postgres: copy is " + " and ".join(why) + "; " + desc
    return True, "copy ok; " + desc


def _sqlite_tables(path):
    k = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=20)
    try:
        names = [r[0] for r in k.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )]
        out = []
        for name in names:
            if not _IDENT.match(name):
                continue
            cols = list(k.execute(f"PRAGMA table_info({name})").fetchall())
            # cid, name, type, notnull, default, pk
            col_names = [c[1] for c in cols if _IDENT.match(c[1])]
            if not col_names:
                continue
            rows = k.execute(f"SELECT {', '.join(_qi(c) for c in col_names)} FROM {name}").fetchall()
            out.append((name, cols, col_names, rows))
        return out
    finally:
        k.close()


def _ensure_nl_table(conn, name, cols):
    pg = NL_PREFIX + name
    parts = []
    pk = []
    for c in cols:
        cname, decl, notnull, _default, is_pk = c[1], c[2], c[3], c[4], c[5]
        if not _IDENT.match(cname):
            continue
        parts.append(f"{_qi(cname)} {_pg_type(decl)}" + (" NOT NULL" if notnull and not is_pk else ""))
        if is_pk:
            pk.append(cname)
    if pk and all(_IDENT.match(x) for x in pk):
        parts.append("PRIMARY KEY (" + ", ".join(_qi(x) for x in pk) + ")")
    conn.execute(f"CREATE TABLE IF NOT EXISTS {_qi(pg)} (" + ", ".join(parts) + ")")
    existing = {r[0] for r in conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s",
        (pg,),
    ).fetchall()}
    for c in cols:
        cname, decl = c[1], c[2]
        if not _IDENT.match(cname) or cname in existing:
            continue
        conn.execute(f"ALTER TABLE {_qi(pg)} ADD COLUMN {_qi(cname)} {_pg_type(decl)}")


def push_newsletter(conn, sqlite_path):
    tables = _sqlite_tables(sqlite_path)
    with conn.transaction():
        for name, cols, col_names, rows in tables:
            _ensure_nl_table(conn, name, cols)
            pg = NL_PREFIX + name
            conn.execute(f"TRUNCATE {_qi(pg)}")
            if not rows:
                continue
            placeholders = ", ".join(["%s"] * len(col_names))
            sql = f"INSERT INTO {_qi(pg)} ({', '.join(_qi(c) for c in col_names)}) VALUES ({placeholders})"
            # psycopg 3: executemany lives on Cursor, not Connection
            with conn.cursor() as cur:
                cur.executemany(sql, [tuple(r) for r in rows])
    conn.commit()
    st = pg_newsletter_stats(conn)
    STATE["newsletter_rows"] = st["rows"]
    STATE["newsletter_active"] = st["active"]
    return st


def pull_newsletter(conn, sqlite_path):
    """Write Postgres nl_* tables into a temp sqlite file and atomically install if the guard allows."""
    import tempfile
    import nl_restore_guard as G
    cur = conn.execute(
        """SELECT table_name FROM information_schema.tables
           WHERE table_schema='public' AND table_name LIKE 'nl_%' ORDER BY table_name"""
    )
    tables = [r[0] for r in cur.fetchall()]
    fd, tmp = tempfile.mkstemp(prefix="nl_pg_pull_", suffix=".db")
    os.close(fd)
    try:
        d = sqlite3.connect(tmp)
        try:
            for pg in tables:
                name = pg[len(NL_PREFIX):]
                if not _IDENT.match(name):
                    continue
                cols = [r[0] for r in conn.execute(
                    """SELECT column_name FROM information_schema.columns
                       WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position""",
                    (pg,),
                ).fetchall() if _IDENT.match(r[0])]
                if not cols:
                    continue
                d.execute("CREATE TABLE IF NOT EXISTS " + _qi(name) + " (" + ", ".join(_qi(c) + " TEXT" for c in cols) + ")")
                rows = conn.execute(f"SELECT {', '.join(_qi(c) for c in cols)} FROM {_qi(pg)}").fetchall()
                if rows:
                    ph = ", ".join(["?"] * len(cols))
                    d.executemany(
                        f"INSERT INTO {_qi(name)} ({', '.join(_qi(c) for c in cols)}) VALUES ({ph})",
                        [tuple(r) for r in rows],
                    )
            d.commit()
        finally:
            d.close()
        ok, why = should_pull_newsletter(G.stats(sqlite_path), G.stats(tmp))
        if not ok:
            return False, why
        os.makedirs(os.path.dirname(sqlite_path) or ".", exist_ok=True)
        G.snapshot_to(tmp, sqlite_path)
        return True, why
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass


def should_replace_blob(existing_nbytes, incoming_nbytes, force=False):
    if force:
        return True, "forced"
    if incoming_nbytes <= 0:
        return False, "REJECTED empty blob; leaving existing copy" if existing_nbytes > 0 else "nothing worth saving"
    if existing_nbytes > 0 and incoming_nbytes < existing_nbytes * 0.5:
        return False, "REJECTED much smaller blob over a non-empty copy"
    return True, "copy ok"


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _consistent_sqlite_copy(src, dest):
    """WAL-inclusive consistent copy via the sqlite backup API."""
    tmp = dest + ".tmp"
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=20)
    d = sqlite3.connect(tmp)
    try:
        s.backup(d)
        d.commit()
    finally:
        d.close()
        s.close()
    os.replace(tmp, dest)


def blob_paths():
    """name -> absolute path for every durable file we keep in Postgres."""
    names = []
    try:
        import disk_persist
        names.extend(disk_persist.files())
    except Exception:
        names.extend(["wire_permalinks.db", "wire_hub.db", "newsletter.db", "blackout.db", "geo.db", "trends_history.db"])
    for f in EXTRA_SQLITE:
        if f not in names:
            names.append(f)
    out = {}
    for f in names:
        out[f] = os.path.join(BASE, f)
    # story reports: live path under BASE
    out["data/story_reports.json"] = os.path.join(BASE, "data", "story_reports.json")
    try:
        import comms_auth
        p = comms_auth.db_path()
        if p:
            out["comms/comms_v2.db"] = p
    except Exception:
        p = os.path.join(os.environ.get("BN_PERSIST_DIR") or "/var/data", "comms", "comms_v2.db")
        out["comms/comms_v2.db"] = p
    return out


def _unlink_quiet(path):
    if not path:
        return
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def _push_one_blob(conn, name, path):
    """Upsert one durable file. Returns True if the row is represented in Postgres (written or already current)."""
    import tempfile
    if not path or not os.path.isfile(path):
        return False
    size = os.path.getsize(path)
    if size <= 0:
        return False
    if size > MAX_BLOB_MB * 1024 * 1024:
        _log(f"skip blob {name}: {size} bytes over {MAX_BLOB_MB} MB cap")
        return False
    src = path
    tmp = None
    if src.endswith(".db"):
        fd, tmp = tempfile.mkstemp(prefix="pgblob_", suffix=".db")
        os.close(fd)
        try:
            _consistent_sqlite_copy(path, tmp)
            src = tmp
            size = os.path.getsize(src)
        except Exception:
            _unlink_quiet(tmp)
            src = path
            tmp = None
    try:
        existing = conn.execute(
            "SELECT nbytes, sha256 FROM durable_blobs WHERE name=%s", (name,)
        ).fetchone()
        inc_sha = _sha256_file(src)
        exist_n = int(existing[0]) if existing else 0
        if existing and existing[1] == inc_sha:
            return True
        if name == "newsletter.db" and existing:
            import nl_restore_guard as G
            fd2, old = tempfile.mkstemp(prefix="pgblob_old_", suffix=".db")
            os.close(fd2)
            try:
                payload = conn.execute("SELECT payload FROM durable_blobs WHERE name=%s", (name,)).fetchone()
                if payload and payload[0]:
                    with open(old, "wb") as f:
                        f.write(bytes(payload[0]))
                    ok, why = G.should_save(src, old)
                    if not ok:
                        _log(why)
                        return False
            finally:
                _unlink_quiet(old)
        else:
            ok, why = should_replace_blob(exist_n, size)
            if not ok:
                _log(f"{name}: {why}")
                return False
        with open(src, "rb") as f:
            payload = f.read()
        conn.execute(
            """INSERT INTO durable_blobs(name, payload, sha256, nbytes, updated)
               VALUES (%s, %s, %s, %s, NOW())
               ON CONFLICT (name) DO UPDATE SET payload=EXCLUDED.payload, sha256=EXCLUDED.sha256,
                 nbytes=EXCLUDED.nbytes, updated=NOW()""",
            (name, payload, inc_sha, size),
        )
        conn.commit()
        return True
    finally:
        _unlink_quiet(tmp)


def push_blobs(box, only=None):
    """Push durable files, smallest first. `box` is a one-element list holding the live connection
    so a dropped SSL socket can be replaced mid-cycle without aborting the rest of the set.
    """
    conn = box[0]
    paths = blob_paths()
    items = []
    for name, path in paths.items():
        if only and name not in only:
            continue
        if not path or not os.path.isfile(path):
            continue
        try:
            size = os.path.getsize(path)
        except OSError:
            continue
        if size <= 0:
            continue
        items.append((size, name, path))
    items.sort()  # smaller first so a large-blob drop still leaves blobs > 0
    n = 0
    for size, name, path in items:
        attempts = 2
        for i in range(attempts):
            try:
                if _push_one_blob(conn, name, path):
                    n += 1
                break
            except Exception as ex:
                if _transient(ex) and i + 1 < attempts:
                    _log(f"blob {name} dropped ({type(ex).__name__}); reconnecting")
                    _close(conn)
                    conn = connect()
                    if conn is None:
                        raise
                    ensure_schema(conn)
                    box[0] = conn
                    continue
                _log(f"skip blob {name}: {type(ex).__name__}: {str(ex)[:160]}")
                if _transient(ex):
                    _close(conn)
                    conn = connect()
                    if conn is None:
                        raise
                    ensure_schema(conn)
                    box[0] = conn
                break
    conn = box[0]
    try:
        STATE["blobs"] = n if only else conn.execute("SELECT COUNT(*) FROM durable_blobs").fetchone()[0]
    except Exception as ex:
        if not _transient(ex):
            raise
        _log("blob count dropped; reconnecting")
        _close(conn)
        conn = connect()
        if conn is None:
            raise
        ensure_schema(conn)
        box[0] = conn
        STATE["blobs"] = n if only else conn.execute("SELECT COUNT(*) FROM durable_blobs").fetchone()[0]
    return n


def pull_blobs(conn):
    """Restore blobs that are missing or empty locally, never overwriting a larger live file with a smaller copy."""
    rows = conn.execute("SELECT name, payload, sha256, nbytes FROM durable_blobs").fetchall()
    paths = blob_paths()
    restored = []
    for name, payload, sha, nbytes in rows:
        dest = paths.get(name)
        if not dest or payload is None:
            continue
        incoming = bytes(payload)
        if len(incoming) <= 0:
            continue
        live_n = os.path.getsize(dest) if os.path.isfile(dest) else 0
        if live_n > 0:
            # Disk (or a previous restore) already has a non-empty copy; do not replace it.
            continue
        os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
        tmp = dest + ".pgrestore_tmp"
        with open(tmp, "wb") as f:
            f.write(incoming)
        os.replace(tmp, dest)
        restored.append(name)
        _log(f"restored blob {name} ({nbytes} bytes)")
    return restored


def newsletter_path():
    try:
        import newsletter as NL
        return NL.P["db"]
    except Exception:
        return os.path.join(BASE, "newsletter.db")


def sync_newsletter(conn, path=None):
    import nl_restore_guard as G
    path = path or newsletter_path()
    pg = pg_newsletter_stats(conn)
    sq = G.stats(path)
    ok, why = should_push_newsletter(pg, sq)
    STATE["last_reason"] = why
    if ok:
        st = push_newsletter(conn, path)
        STATE["pushed"] = True
        _log(f"pushed newsletter ({why})")
        return "pushed", why, st
    _log(why)
    return "skipped", why, pg


def restore_on_boot():
    """After disk_persist.restore_on_boot: pull from Postgres if the live files are empty, then push."""
    STATE["url_set"] = bool(database_url())
    if not enabled():
        _log("off (no DATABASE_URL or BN_PG_DURABLE=0)")
        return False
    last_ex = None
    for attempt in range(FLUSH_ATTEMPTS):
        box = [None]
        try:
            box[0] = connect()
            conn = box[0]
            ensure_schema(conn)
            import nl_restore_guard as G
            path = newsletter_path()
            pg = pg_newsletter_stats(conn)
            sq = G.stats(path)
            # Prefer an exact sqlite blob when present; fall back to nl_* tables.
            blob = conn.execute("SELECT payload, nbytes FROM durable_blobs WHERE name='newsletter.db'").fetchone()
            pulled = False
            if blob and blob[0] and int(blob[1] or 0) > 0:
                import tempfile as _tf
                fd, tmp = _tf.mkstemp(prefix="nl_pg_blob_", suffix=".db")
                os.close(fd)
                try:
                    with open(tmp, "wb") as f:
                        f.write(bytes(blob[0]))
                    inc = G.stats(tmp)
                    ok, why = should_pull_newsletter(sq, inc)
                    if ok:
                        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
                        G.snapshot_to(tmp, path)
                        pulled = True
                        STATE["pulled"] = True
                        _log("restored newsletter from postgres blob: " + why)
                    else:
                        _log(why)
                finally:
                    _unlink_quiet(tmp)
            if not pulled:
                pull_ok, pull_why = should_pull_newsletter(sq, pg)
                if pull_ok:
                    ok, why = pull_newsletter(conn, path)
                    STATE["pulled"] = bool(ok)
                    _log(("restored newsletter from postgres tables: " if ok else "pull failed: ") + why)
                else:
                    _log(pull_why)
            # blobs: restore missing/empty local files first, then push
            restored = pull_blobs(conn)
            if restored:
                STATE["pulled"] = True
            sync_newsletter(conn, path)
            push_blobs(box)
            conn = box[0]
            st = pg_newsletter_stats(conn)
            STATE["on"] = True
            STATE["newsletter_rows"] = st["rows"]
            STATE["newsletter_active"] = st["active"]
            STATE["blobs"] = conn.execute("SELECT COUNT(*) FROM durable_blobs").fetchone()[0]
            STATE["last_sync"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            STATE["last_error"] = None
            _log(f"boot sync done; postgres newsletter {st['active']} active/{st['rows']} rows, blobs={STATE['blobs']}")
            return True
        except Exception as ex:
            last_ex = ex
            STATE["last_error"] = type(ex).__name__ + ": " + str(ex)[:200]
            _log("restore_on_boot failed: " + STATE["last_error"])
            if _transient(ex) and attempt + 1 < FLUSH_ATTEMPTS:
                _log(f"restore_on_boot retry {attempt+1}/{FLUSH_ATTEMPTS-1}")
                time.sleep(min(8, 1.0 * (attempt + 1)))
                continue
            traceback.print_exc()
            return False
        finally:
            _close(box[0])
    return False


def flush_all():
    if not enabled():
        return False
    with _lock:
        for attempt in range(FLUSH_ATTEMPTS):
            box = [None]
            try:
                box[0] = connect()
                if box[0] is None:
                    return False
                ensure_schema(box[0])
                sync_newsletter(box[0])
                push_blobs(box)
                conn = box[0]
                st = pg_newsletter_stats(conn)
                STATE["on"] = True
                STATE["newsletter_rows"] = st["rows"]
                STATE["newsletter_active"] = st["active"]
                STATE["blobs"] = conn.execute("SELECT COUNT(*) FROM durable_blobs").fetchone()[0]
                STATE["last_sync"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                STATE["last_error"] = None
                return True
            except Exception as ex:
                STATE["last_error"] = type(ex).__name__ + ": " + str(ex)[:200]
                _log("flush failed: " + STATE["last_error"])
                if _transient(ex) and attempt + 1 < FLUSH_ATTEMPTS:
                    _log(f"flush retry {attempt+1}/{FLUSH_ATTEMPTS-1}")
                    time.sleep(min(8, 1.0 * (attempt + 1)))
                    continue
                return False
            finally:
                _close(box[0])
        return False


def schedule_sync():
    _dirty.set()


class _CommitWatch:
    """Proxy around sqlite3.Connection: commit() (and a successful with-block) schedules a sync.

    Connection.commit is read-only on Python 3.13, so we cannot assign it in place.
    """
    def __init__(self, conn):
        object.__setattr__(self, "_c", conn)

    def commit(self, *a, **k):
        r = self._c.commit(*a, **k)
        try:
            schedule_sync()
        except Exception:
            pass
        return r

    def __enter__(self):
        self._c.__enter__()
        return self

    def __exit__(self, *a):
        r = self._c.__exit__(*a)
        if a[0] is None:
            try:
                schedule_sync()
            except Exception:
                pass
        return r

    def __getattr__(self, name):
        return getattr(self._c, name)

    def __setattr__(self, name, value):
        if name == "_c":
            object.__setattr__(self, name, value)
        else:
            setattr(self._c, name, value)


def watch_sqlite(conn):
    """Return a connection proxy whose commit() schedules a Postgres sync. Idempotent."""
    if isinstance(conn, _CommitWatch):
        return conn
    return _CommitWatch(conn)


def _install_sigterm():
    try:
        import signal
        if threading.current_thread() is not threading.main_thread():
            return
        prev = signal.getsignal(signal.SIGTERM)

        def _h(signum, frame):
            try:
                flush_all()
            except Exception:
                pass
            if callable(prev):
                return prev(signum, frame)
            signal.signal(signal.SIGTERM, signal.SIG_DFL)
            os.kill(os.getpid(), signal.SIGTERM)

        signal.signal(signal.SIGTERM, _h)
    except Exception:
        traceback.print_exc()


def _worker_loop():
    while not _stop.wait(SYNC_S):
        try:
            if _dirty.is_set() or True:
                _dirty.clear()
                flush_all()
        except Exception:
            traceback.print_exc()
    try:
        flush_all()
    except Exception:
        pass


def start():
    global _started, _worker
    STATE["url_set"] = bool(database_url())
    if not enabled():
        return False
    if _started:
        return True
    _stop.clear()
    _worker = threading.Thread(target=_worker_loop, name="bn-pg-durable", daemon=True)
    _worker.start()
    _install_sigterm()
    _started = True
    STATE["on"] = True
    _log(f"started; sync every {SYNC_S}s")
    return True


def status():
    return {
        "on": STATE["on"],
        "url_set": STATE["url_set"] or bool(database_url()),
        "newsletter_rows": STATE["newsletter_rows"],
        "newsletter_active": STATE["newsletter_active"],
        "blobs": STATE["blobs"],
        "last_sync": STATE["last_sync"],
        "last_error": STATE["last_error"],
        "last_reason": STATE["last_reason"],
        "pushed": STATE["pushed"],
        "pulled": STATE["pulled"],
    }
