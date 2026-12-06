"""blackout.network newsletter add-on (hot-reloaded by server.py via addons.py).

Pages:  GET /newsletter (signup) · /newsletter/confirm?token= · /newsletter/unsubscribe?token= · /newsletter/manage?token=
        /newsletter/sources?token= (personalized source suggestions; same signed "manage" token as the categories page)
        /newsletter/admin (admin passcode) · /newsletter/sample (live sample issue)
API:    GET  /api/newsletter/meta · /api/newsletter/app.js|app.css|admin.js
        POST /api/newsletter/subscribe · /api/newsletter/manage · /api/newsletter/add_category · /api/newsletter/resubscribe · /api/newsletter/unsubscribe
        POST /newsletter/unsubscribe?token=  (RFC 8058 one-click, used by mail clients)
        POST /api/newsletter/admin/login · /api/newsletter/admin  (session token from login)
Data:   reads blackout.db ONLY via file:blackout.db?mode=ro; writes only newsletter.db, newsletter_outbox/, logs/newsletter.log,
        newsletter_config.json (admin settings) and the secrets file /workspace/.credentials/newsletter.env (created once, chmod 600).
Never changes scanner.py, scoring, push.py, jets.py or config.json. Sending is 'preview' (outbox files, no network) unless a provider
is configured in newsletter.env AND newsletter_config.json has live_sending_approved=true AND a mailing address is set.
"""
import os, re, json, sys, time, hmac, html, base64, hashlib, secrets, sqlite3, threading, subprocess, csv, io, smtplib, ssl, traceback
import urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone, timedelta
from email.message import EmailMessage
from email import policy as _email_policy
from email.utils import formataddr, format_datetime, make_msgid
from zoneinfo import ZoneInfo
import sitenav   # shared header, tab bar and SEO tags (t301/t302)

BASE = os.path.dirname(os.path.abspath(__file__))
ET = ZoneInfo("America/New_York")
UTC = timezone.utc
P = {  # every path is overridable by env var for tests (NEWSLETTER_DB, NEWSLETTER_SRC_DB, ...)
    "cfg": os.environ.get("NEWSLETTER_CONFIG", os.path.join(BASE, "newsletter_config.json")),
    "db": os.environ.get("NEWSLETTER_DB", os.path.join(BASE, "newsletter.db")),
    "src": os.environ.get("NEWSLETTER_SRC_DB", os.path.join(BASE, "blackout.db")),
    "bo_cfg": os.environ.get("NEWSLETTER_BO_CONFIG", os.path.join(BASE, "config.json")),
    "outbox": os.environ.get("NEWSLETTER_OUTBOX", os.path.join(BASE, "newsletter_outbox")),
    "env": os.environ.get("NEWSLETTER_ENV", "/workspace/.credentials/newsletter.env"),
    "pass": os.environ.get("NEWSLETTER_PASSFILE", os.path.join(BASE, "ADMIN_PASSCODE.txt")),
    "log": os.environ.get("NEWSLETTER_LOG", os.path.join(BASE, "logs", "newsletter.log")),
    "static": os.path.join(BASE, "newsletter_static"),
    "disposable": os.path.join(BASE, "newsletter_disposable.txt"),
    "worker": os.path.join(BASE, "newsletter_worker.py"),
    "pid": os.path.join(BASE, "logs", "newsletter_worker.pid"),
    "sources_db": os.environ.get("NEWSLETTER_SOURCES_DB", os.path.join(BASE, "sources.db")),            # Sources catalog (read-only here)
    "dir_db": os.environ.get("NEWSLETTER_DIR_DB", os.path.join(BASE, "sources_dir", "directory.db")),  # global directory (read-only here)
}
BRAND = "BLACKOUT.NETWORK"   # brand is always written in capitals in every email and page (t300)
TAGLINE = "Global threat monitoring"   # Matt, Nov 17 2026 (was "Signal over noise.")   # global tagline (t326u): small supporting line under the masthead domain and in the footer
DISCLAIMER = ("Research only. BLACKOUT.NETWORK is not an official warning service. Items are machine-collected and scored; "
              "always verify with official sources before acting.")
PRIVACY = "Email only used for this newsletter; unsubscribe anytime. We count opens and clicks to improve it; in the EEA, UK and Switzerland only if you tick the box."
END_LINE = "BLACKOUT.NETWORK for more. Follow us on YouTube and X. Get the free newsletter at blackout.network."   # brand end line, exact wording (CHARTER §3)
CATEGORIES = ["war/conflict", "political", "natural disaster", "disease", "cyber", "space weather", "financial", "ufo/uap", "spiritual/religious", "other"]
FREQS = {"twice": "Twice daily (morning + evening)", "morning": "Once daily: morning", "evening": "Once daily: evening"}
SLOTS = ("morning", "evening")
SENDER_MODES = ("preview", "smtp", "resend", "brevo", "sendgrid")
DEFAULTS = {
    "base_url": "https://blackout.network",
    "from_name": "BLACKOUT.NETWORK",
    "from_email": "hello@blackout.network",
    "reply_to": "",
    # Tracked sending identity (email split, Compliance 2026-11-01 email-tracking review). Empty = every email goes from the untracked
    # from_email (today's behaviour). Set to e.g. "hello@news.blackout.network" ONLY after that Resend domain is verified; then newsletter
    # issues/alerts to subscribers for whom tracking_ok() is true go from it (Resend click/open tracking is per domain). Confirmation and
    # other transactional emails, and EEA/UK/CH subscribers without opt-in, always stay on from_email.
    "tracked_from_email": "",
    "tracking_consent_version": "2026-11-02",
    "mailing_address": "PO Box 1228, Lake Mary, FL 32746",
    "slots": {"morning": "07:00", "evening": "19:00"},
    "global_frequency": "per_subscriber",
    "paused": False,
    "catchup_hours": 2,
    "restart_catchup_skip": ["2026-12-04@morning", "2026-12-04@evening", "2026-12-05@morning"],  # slots never auto-run by any restart/handoff catch-up (held for owner send_now); Matt has not approved a catch-up of this one
    "missed_send_alert": True,       # Dec 5 2026: email the owner when a scheduled brief has sent nothing 10 minutes after its slot time
    "missed_send_alert_minutes": 10,
    "missed_send_alert_ack": ["2026-12-04@morning", "2026-12-04@evening", "2026-12-05@morning"],   # already reported to the owner (Dec 5 2026); never re-alert
    "owner_alert_email": "matthewjohnston128@gmail.com",
    "restart_catchup_minutes": 60,  # Dec 4 2026: after a deploy/restart, auto-run a missed slot once if we are still inside this window
    "dedupe_hours": 12,
    "max_window_hours": 24,
    "main_min_rank": None,
    "main_min_sources": None,
    "notable_min_rank": 5,
    # Matt t187u (Dec 1 2026 7 PM brief): Rank 2-3 filler went out because analyst-notes stories skipped every rank check.
    # brief_min_rank is the floor for EVERY story card in an issue (main, politics, notable, updates, developing, notes-listed);
    # followed stories and featured desk stories are exempt. near_min_rank is the floor for the local "Near you" cards.
    "brief_min_rank": 5,
    # Matt Dec 2 2026 (7 PM brief): a Nov 29 quake rode in on the analyst notes. story_max_age_hours is the age cap, measured from the EVENT time
    # (not first_seen / updated), for every card in a regular brief; developing_max_age_hours caps the "still developing" rows (also 36 h: Matt wants nothing multi-day-old).
    "story_max_age_hours": 36,
    "developing_max_age_hours": 36,
    "brief_backfill_rank": 4,   # only when fewer than min_main_items cards clear brief_min_rank: Rank 4 may fill up to that count, Rank 2-3 never
    "near_min_rank": 4,
    # Crime near you: only incidents from the last crime_max_age_hours go out; with none, the section is left out (Matt t187u).
    "crime_max_age_hours": 12,   # Dec 5 2026 (Matt): every brief carries 3-5 NEW crime stories from ITS OWN 12 h window, dated by the source (event/publish time), not by when we logged them
    "crime_min_items": 3, "crime_max_items": 5, "crime_widen_max_hours": 24,   # only if the 12 h window cannot reach 3 (logged loudly); never older than 24 h
    # Dec 5 2026 (Matt, "crime story was old"): nothing enters a brief unless the source's own date is within new_max_age_hours of the issue end.
    # A re-ingested old item (first_seen today, event_time days ago) and anything an earlier brief already carried are rejected.
    "new_max_age_hours": 24,
    "crime_wire_km": 40,
    "min_main_items": 3,
    "min_brief_stories": 7,   # hard floor: a Morning/Evening Brief never sends with fewer than 7 new stories or with quiet filler. ensure_top_stories fills from the wire (rank 3+ first, then lower, deduped); qa_gate blocks a short or quiet send
    "max_main_items": 10,
    "max_notable_items": 3,
    "max_watchlist": 5,
    "confirm_ttl_hours": 48,
    "link_ttl_days": 400,
    "rate_limit": {"ip_per_hour": 5, "email_per_day": 3},
    "mx_check": False,
    "live_sending_approved": False,
    "transactional_sending_approved": False,   # confirm/already emails only; issues still need live_sending_approved
    "outbox_retention_days": 30,
    "retry_backoff_minutes": [2, 10, 30],
    "editorial_ttl_hours": 24,
    "require_story_brief": True,    # Matt, Nov 12: a story card goes out only when its /wire/<id> page shows a full brief (see _hold_unbriefed)
    "dedupe_days": 14,              # a story already sent is never repeated for this long, except as an UPDATE when it develops
    "max_update_items": 5,          # per section (Stories you follow / Developing stories)
    "follow_max": 50,               # active follows per subscriber
    "audience_db": "",              # override for the subscriber list used by live sending (default: render_mirror/newsletter.db when live)
    "breaking": {"enabled": True, "fresh_hours": 6, "min_gap_hours": 2, "max_per_day": 3, "max_items": 3, "quiet_start": 22, "quiet_end": 7, "quiet_min_rank": 9,
                 "require_story_brief": True},   # Matt, Nov 13: a breaking alert waits until its /wire/<id> page shows a full brief (see _breaking_brief_hold)
}
E = lambda s: html.escape("" if s is None else str(s), quote=True)
_LOCK = threading.RLock()

# ------------------------------------------------------------------ config, secrets, logging
def cfg():
    d = json.loads(json.dumps(DEFAULTS))
    try:
        with open(P["cfg"]) as f: user = json.load(f)
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(d.get(k), dict): d[k].update(v)
            else: d[k] = v
    except FileNotFoundError:
        save_cfg(d)
    except Exception: pass
    return d

def save_cfg(d):
    tmp = P["cfg"] + ".tmp"
    with open(tmp, "w") as f: json.dump(d, f, indent=1)
    os.chmod(tmp, 0o644); os.replace(tmp, P["cfg"])

def bo_cfg():
    try:
        with open(P["bo_cfg"]) as f: return json.load(f)
    except Exception: return {}

def watchlist_enabled(c=None):
    """CoS Nov 1: the UNCONFIRMED watchlist is OFF in every subscriber email (brief, sample/preview) until a reviewed filter exists.
    Env NEWSLETTER_WATCHLIST_ENABLED (1/true/yes/on) wins; otherwise newsletter_config.json "watchlist_enabled"; default False.
    The site's own watchlist pages are not affected. Breaking, trending and crime alerts never carry a watchlist."""
    v = (os.environ.get("NEWSLETTER_WATCHLIST_ENABLED") or "").strip().lower()
    if v: return v in ("1", "true", "yes", "on")
    return bool((c or cfg()).get("watchlist_enabled", False))

def main_rule(c=None):
    c = c or cfg(); b = bo_cfg()
    r = c.get("main_min_rank") if c.get("main_min_rank") is not None else b.get("push_min_rank", 7)
    s = c.get("main_min_sources") if c.get("main_min_sources") is not None else b.get("push_min_sources", 2)
    return int(r), int(s)

ENV_TEMPLATE = """# blackout.network newsletter secrets (chmod 600). Never commit or share this file.
# NEWSLETTER_SECRET signs confirm/unsubscribe/manage/admin tokens. Changing it invalidates every link already emailed.
NEWSLETTER_SECRET={secret}
# Sender mode: preview (default: writes newsletter_outbox/, sends nothing) | smtp | resend | brevo | sendgrid
# Live modes ALSO need "live_sending_approved": true and "mailing_address" in newsletter_config.json.
NEWSLETTER_SENDER=preview
# --- smtp ---
# SMTP_HOST=
# SMTP_PORT=587
# SMTP_USER=
# SMTP_PASS=
# SMTP_SECURITY is one of: starttls | ssl | none
# SMTP_SECURITY=starttls
# --- resend ---
# RESEND_API_KEY=
# --- brevo ---
# BREVO_API_KEY=
# --- sendgrid ---
# SENDGRID_API_KEY=
"""

def env():
    path = P["env"]
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f: f.write(ENV_TEMPLATE.format(secret=secrets.token_hex(32)))
        except FileExistsError: pass
    try:
        if (os.stat(path).st_mode & 0o777) != 0o600: os.chmod(path, 0o600)
    except Exception: pass
    out = {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line: continue
            k, v = line.split("=", 1); out[k.strip()] = v.strip().strip('"').strip("'")
    return out

def secret():
    s = env().get("NEWSLETTER_SECRET", "")
    if len(s) < 32: raise RuntimeError("NEWSLETTER_SECRET missing/short in newsletter.env")
    return s.encode()

def log(msg, kind="info"):
    line = f"[{datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')}] {kind}: {msg}"
    try:
        os.makedirs(os.path.dirname(P["log"]), exist_ok=True)
        with open(P["log"], "a") as f: f.write(line + "\n")
    except Exception: pass
    try:
        c = db(); c.execute("INSERT INTO events(ts,kind,detail) VALUES(?,?,?)", (iso(now()), kind, str(msg)[:1000])); c.commit(); c.close()
    except Exception: pass

# ------------------------------------------------------------------ time helpers
def now(): return datetime.now(UTC)
def iso(d): return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None
def parse_t(s):
    if not s: return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except Exception: return None
def fmt_et(d, with_date=True):
    if not d: return "time not reported"
    l = d.astimezone(ET)
    t = l.strftime("%-I:%M %p ") + l.tzname()
    return (l.strftime("%b %-d, %Y ") + t) if with_date else t
def fmt_z(d): return d.astimezone(UTC).strftime("%H%MZ %d %b").upper() if d else ""
def when_str(d): return f"{fmt_et(d)} ({fmt_z(d)})" if d else "time not reported"
def range_str(a, b):
    same = a.astimezone(ET).date() == b.astimezone(ET).date()
    return f"Data range: {fmt_et(a)} – {fmt_et(b, not same)}"

# ------------------------------------------------------------------ database
SCHEMA = """
CREATE TABLE IF NOT EXISTS subscribers(id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE NOT NULL, status TEXT NOT NULL,
  frequency TEXT NOT NULL DEFAULT 'twice', interests TEXT NOT NULL DEFAULT '["all"]', created TEXT, confirmed_at TEXT, unsubscribed_at TEXT,
  updated TEXT, last_sent_at TEXT, confirm_sent_at TEXT, signup_source TEXT, consent_ip_hash TEXT, unsub_reason TEXT);
CREATE TABLE IF NOT EXISTS slot_runs(slot_key TEXT PRIMARY KEY, slot_time TEXT, status TEXT, started TEXT, finished TEXT,
  n_targets INTEGER DEFAULT 0, n_sent INTEGER DEFAULT 0, n_failed INTEGER DEFAULT 0, n_skipped INTEGER DEFAULT 0, note TEXT);
CREATE TABLE IF NOT EXISTS sends(id INTEGER PRIMARY KEY AUTOINCREMENT, subscriber_id INTEGER, slot_key TEXT, status TEXT, attempts INTEGER DEFAULT 0,
  next_retry TEXT, created TEXT, sent_at TEXT, mode TEXT, outbox_file TEXT, subject TEXT, n_main INTEGER DEFAULT 0, n_notable INTEGER DEFAULT 0,
  n_watch INTEGER DEFAULT 0, quiet INTEGER DEFAULT 0, error TEXT, UNIQUE(subscriber_id, slot_key));
CREATE TABLE IF NOT EXISTS sent_items(send_id INTEGER, subscriber_id INTEGER, cluster_id TEXT, title_norm TEXT, section TEXT, sent_at TEXT);
CREATE INDEX IF NOT EXISTS si_sub ON sent_items(subscriber_id, sent_at);
CREATE TABLE IF NOT EXISTS mail_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, kind TEXT, subscriber_id INTEGER, mode TEXT, status TEXT,
  outbox_file TEXT, subject TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS attempts(kind TEXT, k TEXT, ts REAL);
CREATE INDEX IF NOT EXISTS att_k ON attempts(kind, k, ts);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, kind TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS editorial(cluster_id TEXT PRIMARY KEY, added TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS follows(subscriber_id INTEGER NOT NULL, cluster_id TEXT NOT NULL, title TEXT, created TEXT, active INTEGER NOT NULL DEFAULT 1,
  unfollowed_at TEXT, PRIMARY KEY(subscriber_id, cluster_id));
CREATE INDEX IF NOT EXISTS fo_c ON follows(cluster_id, active);
CREATE TABLE IF NOT EXISTS breaking_seen(cluster_id TEXT PRIMARY KEY, ts TEXT, rank INTEGER, rule TEXT, status TEXT, run_id INTEGER);
CREATE TABLE IF NOT EXISTS crime_alert_sent(subscriber_id INTEGER NOT NULL, inc_id TEXT NOT NULL, ts TEXT, mode TEXT, PRIMARY KEY(subscriber_id, inc_id));
CREATE TABLE IF NOT EXISTS breaking_runs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, cluster_ids TEXT, status TEXT, mode TEXT,
  n_targets INTEGER DEFAULT 0, n_sent INTEGER DEFAULT 0, note TEXT);
"""
MIGRATE = [("sent_items", "rank", "INTEGER"), ("sent_items", "n_items", "INTEGER"), ("sent_items", "eff", "INTEGER"), ("sent_items", "fams", "TEXT"),
           ("sent_items", "kind", "TEXT"), ("subscribers", "breaking", "INTEGER NOT NULL DEFAULT 1"),
           ("subscribers", "loc_label", "TEXT"), ("subscribers", "loc_lat", "REAL"), ("subscribers", "loc_lon", "REAL"), ("subscribers", "loc_cc", "TEXT"),
           ("subscribers", "loc_kind", "TEXT"),
           ("subscribers", "crime_brief", "INTEGER NOT NULL DEFAULT 0"), ("subscribers", "crime_alerts", "INTEGER NOT NULL DEFAULT 0"),
           ("subscribers", "net_brief", "INTEGER NOT NULL DEFAULT 0"),                # pt1755u: network outage report in the brief (opt-in, default off)
           ("subscribers", "signup_cc", "TEXT"),                                   # 2-letter CF-IPCountry at signup only (consent region)
           ("subscribers", "tracking_consent", "INTEGER"),                         # NULL = no choice made, 0 = no, 1 = yes (open/click measurement)
           ("subscribers", "tracking_consent_at", "TEXT"), ("subscribers", "tracking_consent_version", "TEXT")]   # consent record (when, which wording)
_INIT = {}
_SEND_RANK = {"sent": 0, "sending": 1, "uncertain": 2, "blocked_qa": 3, "skipped_empty": 4, "skipped_inactive": 5, "gave_up": 6, "failed": 7, "queued": 8}

def _canonical_tables():
    """{table: (create_sql, [(col, decl, notnull, default, pk)], [unique column tuples])} from SCHEMA, built in memory."""
    m = sqlite3.connect(":memory:"); m.executescript(SCHEMA)
    out = {}
    for name, sql in m.execute("SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        cols = [(r[1], r[2], r[3], r[4], r[5]) for r in m.execute(f"PRAGMA table_info({name})")]
        uniq = []
        for ix in m.execute(f"PRAGMA index_list({name})").fetchall():
            if ix[3] in ("u", "pk"): uniq.append(tuple(r[2] for r in m.execute(f"PRAGMA index_info({ix[1]})")))
        pk = tuple(c_[0] for c_ in sorted((c_ for c_ in cols if c_[4]), key=lambda c_: c_[4]))
        out[name] = (sql, cols, set(uniq) | ({pk} if pk else set()))
    m.close(); return out

def _stripped_tables(c):
    """Tables whose primary key / unique constraints are missing. Dec 4 2026 root cause of the missed 7 PM send: pg_durable.pull_newsletter
    rebuilt newsletter.db from Postgres as bare TEXT columns, so sends.id was NULL (the 'sending' claim UPDATE matched no row, nothing
    was ever sent) and INSERT OR IGNORE added three duplicate sends rows every 8 s (4,000+ by morning)."""
    bad = []
    for name, (_sql, cols, uniq) in _canonical_tables().items():
        have = [r for r in c.execute(f"PRAGMA table_info({name})")]
        if not have: continue
        got = set()
        for ix in c.execute(f"PRAGMA index_list({name})").fetchall():
            if ix[3] in ("u", "pk"): got.add(tuple(r[2] for r in c.execute(f"PRAGMA index_info({ix[1]})")))
        pk = tuple(r[1] for r in sorted((r for r in have if r[5]), key=lambda r: r[5]))
        if pk: got.add(pk)
        if not uniq <= got: bad.append(name)
    return bad

def _coerce(val, decl):
    d = (decl or "").upper()
    if val is None: return None
    if "INT" in d:
        try: return int(float(str(val)))
        except Exception: return None
    if "REAL" in d:
        try: return float(val)
        except Exception: return None
    return val

def repair_schema(c, backup_path=None):
    """Rebuild any newsletter table that lost its PRIMARY KEY / UNIQUE constraints (and fix the types), keeping every row. Duplicate
    sends rows collapse to one per (subscriber, slot), best status first (sent beats everything). Backup first, one transaction, refuses
    to shrink the subscriber list. Returns the list of rebuilt tables ([] when nothing was wrong)."""
    bad = _stripped_tables(c)
    if not bad: return []
    if backup_path:
        try:
            b = sqlite3.connect(backup_path); c.backup(b); b.close()
        except Exception as ex: print(f"newsletter schema repair: backup failed ({ex}); continuing inside one transaction", flush=True)
    canon = _canonical_tables(); mig = {}
    for t, col, decl in MIGRATE: mig.setdefault(t, []).append((col, decl))
    c.commit(); c.isolation_level = None
    try:
        c.execute("BEGIN IMMEDIATE")
        before_subs = None
        if "subscribers" in bad:
            before_subs = c.execute("SELECT COUNT(DISTINCT lower(email)) FROM subscribers WHERE email IS NOT NULL AND email<>''").fetchone()[0]
        for t in bad:
            sql, cols, _u = canon[t]
            old_cols = [r[1] for r in c.execute(f"PRAGMA table_info({t})")]
            c.execute(f"DROP TABLE IF EXISTS {t}__new")
            c.execute(sql.replace(f"CREATE TABLE IF NOT EXISTS {t}(", f"CREATE TABLE {t}__new(", 1).replace(f"CREATE TABLE {t}(", f"CREATE TABLE {t}__new(", 1))
            for col, decl in mig.get(t, []):
                if col not in {r[1] for r in c.execute(f"PRAGMA table_info({t}__new)")}:
                    c.execute(f"ALTER TABLE {t}__new ADD COLUMN {col} {decl}")
            newinfo = {r[1]: r for r in c.execute(f"PRAGMA table_info({t}__new)")}
            use = [x for x in old_cols if x in newinfo]
            rows = [dict(zip(old_cols, r)) for r in c.execute(f"SELECT {', '.join(old_cols)} FROM {t}")]
            if t == "sends": rows.sort(key=lambda r: (_SEND_RANK.get(r.get("status"), 9), str(r.get("created") or "")))
            for r in rows:
                vals = {x: _coerce(r.get(x), newinfo[x][2]) for x in use}
                vals = {k: v for k, v in vals.items() if not (v is None and newinfo[k][3])}   # NOT NULL column: let its DEFAULT apply
                if t != "slot_runs" and "id" in vals and vals["id"] is None: del vals["id"]
                if not vals: continue
                c.execute(f"INSERT OR IGNORE INTO {t}__new({', '.join(vals)}) VALUES({', '.join('?' * len(vals))})", list(vals.values()))
        if "subscribers" in bad:
            after = c.execute("SELECT COUNT(*) FROM subscribers__new").fetchone()[0]
            if before_subs is not None and after < before_subs: raise RuntimeError(f"subscriber count would shrink {before_subs} -> {after}")
        for t in bad:
            c.execute(f"DROP TABLE {t}"); c.execute(f"ALTER TABLE {t}__new RENAME TO {t}")
        c.execute("COMMIT")
    except Exception:
        try: c.execute("ROLLBACK")
        except Exception: pass
        raise
    finally: c.isolation_level = ""
    # a slot that already ended must never be sent late because duplicates collapsed into a still-queued row
    try:
        cut = iso(now() - timedelta(hours=float(cfg().get("catchup_hours", 2)) + 1))
        c.execute("""UPDATE sends SET status='gave_up', error=COALESCE(error,'')||' (stale slot closed by schema repair)'
                     WHERE status IN ('queued','failed') AND slot_key IN (SELECT slot_key FROM slot_runs WHERE slot_time<?)""", (cut,))
        c.commit()
    except Exception: pass
    return bad

def ensure_schema(c, backup_path=None):
    c.executescript(SCHEMA)
    for t, col, decl in MIGRATE:   # additive, idempotent column migrations (t303)
        if col not in {x[1] for x in c.execute(f"PRAGMA table_info({t})")}:
            try: c.execute(f"ALTER TABLE {t} ADD COLUMN {col} {decl}")
            except sqlite3.OperationalError: pass
    fixed = []
    try: fixed = repair_schema(c, backup_path)
    except Exception as ex: traceback.print_exc(); print(f"newsletter schema repair FAILED: {type(ex).__name__}: {ex}", flush=True)
    if fixed:
        c.executescript(SCHEMA)   # recreate the indexes that went with the old tables
        print(f"newsletter schema repair: rebuilt {', '.join(fixed)} with their keys restored", flush=True)
    c.commit(); return fixed

def db():
    c = sqlite3.connect(P["db"], timeout=15); c.row_factory = sqlite3.Row
    try: ik = (P["db"], os.stat(P["db"]).st_ino)   # a restored/replaced DB file (new inode) gets the migrations again
    except OSError: ik = (P["db"], 0)
    if _INIT.get(ik) is None:
        c.execute("PRAGMA journal_mode=WAL")
        fixed = ensure_schema(c, P["db"] + ".bak_schema_" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"))
        try: ik = (P["db"], os.stat(P["db"]).st_ino)
        except OSError: pass
        _INIT[ik] = True
        if fixed: log("schema repair: rebuilt " + ", ".join(fixed) + " (constraints had been stripped by a restore)", "error")
    try:
        import pg_durable
        return pg_durable.watch_sqlite(c)
    except Exception:
        return c

def src():
    """Read-only scanner clusters. On the live web node this is blackout.db PLUS wire_hub.db (cluster ids h-...),
    the same TEMP VIEW /wire uses (wire_timeline._attach_hub). Without the merge the brief only sees the Mac-pushed
    blackout.db and misses the hub's live crime (and other) stories — the Dec 5 2026 dry run had 0 crime while /wire
    showed many new ones. Tests that point NEWSLETTER_SRC_DB at a temp file are unchanged (no sibling wire_hub.db)."""
    c = sqlite3.connect(f"file:{P['src']}?mode=ro", uri=True, timeout=10); c.row_factory = sqlite3.Row
    try:
        if os.environ.get("BN_WIRE_HUB_MERGE", "1") == "0": return c
        src_path = os.path.abspath(P["src"])
        hub = os.environ.get("BN_WIRE_HUB_DB") or os.path.join(os.path.dirname(src_path), "wire_hub.db")
        if not os.path.exists(hub) or os.path.abspath(hub) == src_path: return c
        c.execute("ATTACH DATABASE ? AS hub", (f"file:{hub}?mode=ro",))
        mc = [r[1] for r in c.execute("PRAGMA main.table_info(clusters)")]
        hc = {r[1] for r in c.execute("PRAGMA hub.table_info(clusters)")}
        if mc and hc:
            sel = ", ".join(('"%s"' % x) if x in hc else ('NULL AS "%s"' % x) for x in mc)
            c.execute("CREATE TEMP VIEW clusters AS SELECT * FROM main.clusters UNION ALL SELECT " + sel + " FROM hub.clusters")
    except Exception:
        pass
    return c

def _on_wire_sql():
    """Live /wire rows the brief may pick: classic clusters with watchlist=0, plus every cloud-hub story (cluster ids h-...,
    stored as watchlist=1 — the same flag classic clusters use for the UNCONFIRMED watchlist section, which is why a bare
    `watchlist=0` misses the hub). /wire uses watchlist IN (0,1). Hub rows must not be treated as the watchlist section."""
    return "(watchlist=0 OR cluster_id LIKE 'h-%')"

def h(s, n=16): return hashlib.sha256((s or "").encode()).hexdigest()[:n]

# ------------------------------------------------------------------ signed tokens (HMAC-SHA256, expiry, purpose-bound)
def _b64(b): return base64.urlsafe_b64encode(b).rstrip(b"=").decode()
def _unb64(s): return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
def make_token(purpose, sid=0, ttl=3600, t=None, **extra):
    payload = {"p": purpose, "s": sid, "e": int((t or time.time()) + ttl), **extra}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64(hmac.new(secret(), f"{purpose}.{body}".encode(), hashlib.sha256).digest()[:20])
    return f"{body}.{sig}"
def read_token(tok, purpose, t=None):
    """-> (status, payload); status is ok | expired | invalid. Signature is checked before anything in the payload is trusted."""
    try:
        body, sig = str(tok or "").strip().split(".", 1)
        want = _b64(hmac.new(secret(), f"{purpose}.{body}".encode(), hashlib.sha256).digest()[:20])
        if not hmac.compare_digest(want, sig): return "invalid", None
        p = json.loads(_unb64(body))
        if p.get("p") != purpose: return "invalid", None
        if int(p.get("e", 0)) < (t or time.time()): return "expired", p
        return "ok", p
    except Exception: return "invalid", None

def sub_token(purpose, row, ttl=None, t=None):
    c = cfg()
    ttl = ttl or (c["confirm_ttl_hours"] * 3600 if purpose == "confirm" else c["link_ttl_days"] * 86400)
    return make_token(purpose, int(row["id"]), ttl, t=t, x=h(row["email"], 12))
def token_sub(tok, purpose, t=None):
    """-> (status, row|None). A token for an erased or re-created address resolves to 'gone'."""
    st, p = read_token(tok, purpose, t)
    if st == "invalid": return "invalid", None
    c = db(); r = c.execute("SELECT * FROM subscribers WHERE id=?", (int(p.get("s", 0)),)).fetchone(); c.close()
    if st == "expired": return "expired", r if (r and h(r["email"], 12) == p.get("x")) else None
    if not r or h(r["email"], 12) != p.get("x"): return "gone", None
    return "ok", r

def links_for(row, c=None):
    base = (c or cfg())["base_url"].rstrip("/"); mt = sub_token('manage', row)
    return {"unsubscribe": f"{base}/newsletter/unsubscribe?token={sub_token('unsub', row)}",
            "manage": f"{base}/newsletter/manage?token={mt}",
            "breaking_off": f"{base}/newsletter/breaking_off?token={mt}",
            "categories": f"{base}/newsletter/manage?token={mt}",   # "Manage my subscription categories" button
            "sources": f"{base}/newsletter/sources?token={mt}",     # "Find new sources" button
            "confirm": f"{base}/newsletter/confirm?token={sub_token('confirm', row)}",
            **({"stop_tracking": f"{base}/newsletter/stop_tracking?token={mt}"} if tracking_ok(row, c) else {}),
            "scoring": f"{base}/wire", "site": f"{base}/#wire", "signup": f"{base}/newsletter"}

# ------------------------------------------------------------------ t373: subscriber location (offline geocoder; coarse centroid only)
_GEO = {}
def _geo_data():
    if not _GEO:
        hd = os.path.join(BASE, "heatmap_data")
        try: _GEO["zip"] = json.load(open(os.path.join(BASE, "newsletter_zip.json")))         # US Census 2023 ZCTA centroids (public domain)
        except Exception: _GEO["zip"] = {}
        try: _GEO["cc"] = json.load(open(os.path.join(hd, "countries.json")))                 # GeoNames / Natural Earth (CC BY)
        except Exception: _GEO["cc"] = {}
        try: _GEO["a1"] = json.load(open(os.path.join(hd, "admin1.json")))
        except Exception: _GEO["a1"] = {}
        try: cities = json.load(open(os.path.join(hd, "cities.json")))
        except Exception: cities = []
        idx = {}
        for ct in cities:
            for nm in [ct[0], ct[1]] + list(ct[8] or [])[:6]:
                k_ = _fold(nm)
                if k_ and (k_ not in idx or (ct[6] or 0) > (idx[k_][6] or 0)): idx.setdefault(k_, ct) if k_ in idx and (idx[k_][6] or 0) >= (ct[6] or 0) else idx.__setitem__(k_, ct)
        _GEO["city"] = idx; _GEO["cities"] = cities
    return _GEO
def _fold(x):
    import unicodedata
    return re.sub(r"[^a-z0-9 ]", "", unicodedata.normalize("NFKD", str(x or "")).encode("ascii", "ignore").decode().lower()).strip()
def geocode_place(q):
    """-> {label, lat, lon, cc, kind} or None. US ZIP, 'City', 'City, ST', 'City, Country' or a country name/code. Coordinates rounded to 0.1°."""
    q = str(q or "").strip()[:80]
    if not q: return None
    G = _geo_data(); rnd = lambda v: round(float(v), 1)
    m = re.fullmatch(r"(\d{5})(?:-\d{4})?", q)
    if m:
        z = G["zip"].get(m.group(1))
        return {"label": f"{z[2]} {m.group(1)}", "lat": rnd(z[0]), "lon": rnd(z[1]), "cc": "US", "kind": "zip", "admin": z[3]} if z else None
    fq = _fold(q)
    for cc, v in G["cc"].items():
        if fq in {_fold(cc), _fold(v.get("iso3")), _fold(v.get("name"))} | {_fold(x) for x in v.get("ne_names") or []} and v.get("label"):
            return {"label": v["name"], "lat": rnd(v["label"][0]), "lon": rnd(v["label"][1]), "cc": cc, "kind": "country"}
    parts = [p_.strip() for p_ in q.split(",")]
    city = _fold(parts[0]); qual = _fold(parts[1]) if len(parts) > 1 else ""
    cands = [ct for ct in G["cities"] if _fold(ct[0]) == city or _fold(ct[1]) == city] or ([G["city"][city]] if city in G["city"] else [])
    if qual:
        def okq(ct):
            a1 = G["a1"].get(ct[5]) or {}; cv = G["cc"].get(ct[4]) or {}
            return qual in {_fold(ct[4]), _fold(a1.get("postal")), _fold(a1.get("name")), _fold(a1.get("ascii")), _fold(cv.get("name")), _fold(cv.get("iso3"))}
        cands = [ct for ct in cands if okq(ct)] or []
    if not cands: return None
    ct = max(cands, key=lambda x: x[6] or 0); a1 = G["a1"].get(ct[5]) or {}; cv = G["cc"].get(ct[4]) or {}
    lab = f"{ct[0]}, {a1.get('postal') or a1.get('ascii') or ''}" if ct[4] == "US" else f"{ct[0]}, {cv.get('name') or ct[4]}"
    return {"label": lab.strip(", "), "lat": rnd(ct[2]), "lon": rnd(ct[3]), "cc": ct[4], "kind": "city"}
def _km(a, b, c_, d):
    import math
    p = math.pi / 180; x = 0.5 - math.cos((c_ - a) * p) / 2 + math.cos(a * p) * math.cos(c_ * p) * (1 - math.cos((d - b) * p)) / 2
    return 12742 * math.asin(math.sqrt(max(0, x)))
NEAR_KM = {"zip": 300, "city": 300, "country": 150}   # country: name match in the location/title, or within 150 km of its centre
def is_near(sub, r):
    """Distance-based: within NEAR_KM of the subscriber's centroid (country subscribers also match the country name in the location)."""
    if not sub or sub.get("loc_lat") is None: return None
    if r["lat"] is not None and r["lon"] is not None:
        d = _km(sub["loc_lat"], sub["loc_lon"], r["lat"], r["lon"])
        if d <= NEAR_KM.get(sub.get("loc_kind") or "city", 300): return round(d)
    if sub.get("loc_kind") == "country":
        nm = (sub.get("loc_label") or "").lower()
        if nm and nm in f"{r['location'] or ''} {r['title'] or ''}".lower(): return 0
    return None
def _set_loc(k, sid, loc):
    if loc is None: k.execute("UPDATE subscribers SET loc_label=NULL, loc_lat=NULL, loc_lon=NULL, loc_cc=NULL, loc_kind=NULL WHERE id=?", (sid,))
    else: k.execute("UPDATE subscribers SET loc_label=?, loc_lat=?, loc_lon=?, loc_cc=?, loc_kind=? WHERE id=?", (loc["label"], loc["lat"], loc["lon"], loc["cc"], loc["kind"], sid))

# ------------------------------------------------------------------ validation + rate limits
EMAIL_RE = re.compile(r"^[a-z0-9!#$%&'*+/=?^_`{|}~-]+(\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*@((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9])$")
_DISP = {"t": 0, "s": set()}
def disposable():
    try:
        mt = os.path.getmtime(P["disposable"])
        if mt != _DISP["t"]:
            _DISP["s"] = {l.strip().lower() for l in open(P["disposable"]) if l.strip() and not l.startswith("#")}; _DISP["t"] = mt
    except Exception: pass
    return _DISP["s"]
def mx_ok(domain):
    """Optional MX lookup. Needs dnspython and working DNS; the box's DNS is synthetic, so this is off by default and any failure is 'skipped'."""
    if not cfg().get("mx_check"): return "skipped"
    try:
        import dns.resolver  # type: ignore
        ans = dns.resolver.resolve(domain, "MX", lifetime=3)
        return "ok" if len(ans) else "none"
    except ImportError: return "skipped"
    except Exception as ex:
        return "none" if type(ex).__name__ in ("NXDOMAIN", "NoAnswer") else "skipped"
def validate_email(raw):
    """-> (normalized_email, None) or (None, friendly error). Normalizes case and IDN domains."""
    s = (raw or "").strip() if isinstance(raw, str) else ""
    if not s: return None, "Enter your email address."
    if len(s) > 254: return None, "That email address is too long."
    if "@" not in s: return None, "That doesn't look like an email address (missing @)."
    local, _, dom = s.rpartition("@")
    try: dom = dom.encode("idna").decode("ascii")
    except Exception: return None, "That email domain isn't valid."
    s = f"{local}@{dom}".lower(); local = local.lower()
    if not local or len(local) > 64: return None, "The part before @ must be 1–64 characters."
    if not EMAIL_RE.match(s): return None, "That doesn't look like a valid email address."
    d = s.split("@")[1]
    if any(d == x or d.endswith("." + x) for x in disposable()): return None, "Disposable email addresses can't subscribe. Please use a permanent address."
    if mx_ok(d) == "none": return None, "That email domain can't receive mail (no MX record)."
    return s, None

def hits(c, kind, k, window_s):
    return c.execute("SELECT COUNT(*) FROM attempts WHERE kind=? AND k=? AND ts>=?", (kind, k, time.time() - window_s)).fetchone()[0]
def hit(c, kind, k):
    c.execute("INSERT INTO attempts(kind,k,ts) VALUES(?,?,?)", (kind, k, time.time()))
    c.execute("DELETE FROM attempts WHERE ts<?", (time.time() - 3 * 86400,))

# ------------------------------------------------------------------ CSRF (stateless signed token + same-origin check)
def csrf_token(): return make_token("csrf", 0, 4 * 3600, n=secrets.token_hex(4))
def allowed_origins():
    b = cfg()["base_url"].rstrip("/")
    o = {"http://127.0.0.1:8787", "http://localhost:8787", b}
    if b.startswith("https://") and not b.startswith("https://www."): o.add(b.replace("https://", "https://www.", 1))
    try:
        pu = open(os.path.join(BASE, "PUBLIC_URL.txt")).read().strip().rstrip("/")
        if pu: o.add(pu)
    except Exception: pass
    return o
def origin_ok(headers):
    headers = headers or {}
    o = headers.get("origin")
    if o: return o.rstrip("/") in allowed_origins()
    r = headers.get("referer")
    if r:
        pr = urllib.parse.urlparse(r); return f"{pr.scheme}://{pr.netloc}" in allowed_origins()
    return True   # non-browser client: no ambient credentials to abuse; the signed CSRF token is still required
def csrf_ok(d, headers):
    st, p = read_token(d.get("csrf"), "csrf")
    return st == "ok" and origin_ok(headers)

# ------------------------------------------------------------------ content selection
STOP = set("a an the of in on at to for and or by with from is are was were be after as amid over into its it this that new says said".split())
def norm_title(t):
    t = re.sub(r"https?://\S+", " ", (t or "").lower())
    w = [x for x in re.findall(r"[^\W_]+", t) if x not in STOP and len(x) > 1]
    return " ".join(w[:24])
def similar(a, b, th=0.6):
    A, B = set(a.split()), set(b.split())
    if not A or not B: return False
    return len(A & B) / len(A | B) >= th

def _links(r):
    out, seen = [], set()
    try: L = json.loads(r["links"] or "[]")
    except Exception: L = []
    for x in L:
        u = (x or {}).get("url") or ""
        if not re.match(r"^https?://[^\s<>\"']+$", u) or u in seen: continue
        seen.add(u); out.append({"source": (x.get("source") or urllib.parse.urlparse(u).netloc)[:60], "url": u})
    return out[:4]
def _what(r):
    m = re.search(r"WHAT:\s*(.*?)\s*WHERE:", r["brief"] or "", re.S)
    s = (m.group(1) if m else r["title"]) or r["title"] or ""
    s = re.sub(r"\s+", " ", s).strip(); s = re.sub(r"\s+\.", ".", s)
    s = s if len(s) <= 420 else s[:417].rsplit(" ", 1)[0] + "…"
    return s if s.endswith((".", "!", "?", "…", "]")) else s + "."
def _fams(r):
    try: return [f for f in json.loads(r["families"] or "[]") if f]
    except Exception: return []

TIERS = {0: ("Noise", "local trivia"), 1: ("Background", "very local"), 2: ("Minor", "local"), 3: ("Minor regional", "one-region"),
         4: ("Regional", "one region or state"), 5: ("Significant", "regional or national"), 6: ("Serious", "national"),
         7: ("Major", "national or multi-country"), 8: ("Severe", "multi-country or continental"), 9: ("Critical", "global"),
         10: ("Catastrophic", "global")}   # labels + scope from /scoring (scoring.py)
CAT_WHY = {
    "war/conflict": "Armed conflict can escalate fast and ripple into energy prices, shipping lanes, flights and travel advisories.",
    "political": "Emergency declarations, coups and unrest can quickly shift aid, security, travel safety and markets.",
    "natural disaster": "Expect knock-on effects in the affected area: power and water outages, blocked roads, displacement and supply gaps.",
    "disease": "Outbreaks can cross borders before official guidance catches up; watch for health-agency advisories and travel notices.",
    "cyber": "Attacks on widely used systems can knock out services you depend on; check vendor advisories and patch.",
    "space weather": "Strong geomagnetic activity can degrade GPS, HF radio and satellites, and at the extreme it stresses power grids.",
    "financial": "Market shocks can spread to savings, credit, prices and supply chains.",
    "ufo/uap": "Unexplained aerial reports sometimes lead to airspace closures or military responses.",
    "spiritual/religious": "Religious flashpoints can spark unrest, security alerts and travel restrictions.",
    "other": "Could affect safety, services or travel in the affected area.",
}
def tier(rank): return TIERS.get(max(0, min(10, int(rank or 0))), ("", ""))
# Headline keywords win over a stored family default. "earthquake strikes" must not stay war/conflict
# just because the war pattern sees the word "strike" first, or because the feed's default category is war.
_PHYS_CAT = (
    ("natural disaster", re.compile(r"\b(?:earthquakes?|quakes?|magnitude|tsunamis?|hurricanes?|typhoons?|tornado(?:es)?|flood(?:ing|s)?|wildfires?|volcan\w*|eruptions?|landslides?|severe thunderstorms?)\b|\bm\s*[4-9](?:\.\d)?\b", re.I)),
    ("disease", re.compile(r"\b(?:outbreaks?|avian flu|bird flu|h5n1|ebola|marburg|cholera|measles|mpox|dengue|pandemic|epidemic|influenza)\b", re.I)),
    ("space weather", re.compile(r"\b(?:geomagnetic|solar flares?|radiation storms?)\b|\bkp\s*[5-9]\b", re.I)),
    ("cyber", re.compile(r"\b(?:ransomware|data breach|cyber[- ]?attacks?|ddos)\b", re.I)),
)
def display_category(title, brief, stored):
    """Physical-event keywords in the headline beat the stored category (the family fallback)."""
    text = f"{title or ''} {brief or ''}"
    for cat, rx in _PHYS_CAT:
        if rx.search(text): return cat
    return stored or "other"

def _same_line(a, b):
    na, nb = norm_title(a), norm_title(b)
    if not na or not nb: return False
    return na == nb or na in nb or nb in na

def summary_text(title, what):
    """Drop a summary that only repeats the headline, and drop repeated sentences."""
    what = re.sub(r"\s+", " ", (what or "")).strip()
    if not what: return ""
    title_n = norm_title(title)
    if title_n and norm_title(what) == title_n: return ""
    kept, seen = [], set()
    for sent in re.split(r"(?<=[.!?])\s+", what):
        n = norm_title(sent)
        if not n or n in seen or n == title_n: continue
        if title_n and (n in title_n or title_n in n) and abs(len(n) - len(title_n)) < 12: continue
        A, B = set((title_n or "").split()), set(n.split())
        if A and B and len(A & B) / min(len(A), len(B)) >= 0.6: continue
        seen.add(n); kept.append(sent.strip())
    return " ".join(kept).strip()

def _place_from_headline(title, brief):
    """Offline gazetteer read (signal_place). None when the headline does not name one place."""
    try:
        import signal_place
        return signal_place.infer(signal_place.story_text(title or "", "", brief or ""))
    except Exception:
        return None

def _logged_in_window(r, start, at):
    """A story leads only when the event, and the moment we logged it, sit inside this issue's window.
    A later rescore (high_at) is not a new lead. An event from before the window (Paraguay on Nov 6, in an
    Nov 8 brief) goes to Still developing even if the scanner row was touched again."""
    fs = parse_t(_row_get(r, "first_seen"))
    ev = parse_t(_row_get(r, "event_time"))
    if ev and at and ev > at + timedelta(minutes=10): ev = None
    if ev and ev < start: return False
    return fs is not None and start <= fs <= at

# What the brief will lead with and fill with. A match here is a topic gate, not a judgment about the event.
_MAG_RX = (
    re.compile(r"\bmagnitude\s*([0-9]+(?:\.\d+)?)", re.I),
    re.compile(r"\bm\s*([0-9]+(?:\.\d+)?)\b", re.I),
    re.compile(r"\b([0-9]+(?:\.\d+)?)\s*[- ]magnitude\b", re.I),
)
_QUAKE_RX = re.compile(r"\b(?:earthquakes?|quakes?)\b|\bmagnitude\b|\bm\s*[0-9](?:\.\d+)?\b", re.I)
_SEVERE_RX = re.compile(r"\b(?:killed|kills|deaths?|dead|casualt\w+|injur\w+|destroy\w+|damag\w+|collaps\w+|tsunamis?|\bmissing\b)\b", re.I)
_OFFSHORE_RX = re.compile(r"\b(?:off the coast|offshore|at sea)\b", re.I)
_US_RX = re.compile(
    r"\b(?:Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|"
    r"Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|"
    r"New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|"
    r"South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming|"
    r"District of Columbia|D\.C\.|United States|U\.S\.)\b", re.I)
_US_CITY_RX = re.compile(
    r"\b(?:Los Angeles|San Francisco|San Diego|San Jose|Oakland|Sacramento|Seattle|Portland|Denver|Phoenix|Houston|Dallas|"
    r"Austin|San Antonio|Chicago|Detroit|Minneapolis|St\. Louis|Atlanta|Miami|Tampa|Orlando|Boston|New York|Philadelphia|"
    r"Baltimore|Washington|Pittsburgh|Cleveland|Columbus|Nashville|Memphis|New Orleans|Kansas City|Oklahoma City|"
    r"Salt Lake|Las Vegas|Albuquerque|Honolulu|Anchorage|County)\b", re.I)
_WEATHER_RX = re.compile(
    r"\b(?:hurricanes?|typhoons?|tornado(?:es)?|flood(?:ing|s|ed)?|wildfires?|storms?|blizzard|heat\s*waves?|winter storms?|"
    r"thunderstorms?|cyclones?|snowstorms?|weather warnings?|severe weather)\b", re.I)
_PREP_RX = re.compile(
    r"\b(?:state of emergency|emergency declaration|declares? (?:a )?(?:state of )?emergency|evacuations?|evacuated|"
    r"disaster declaration|declared a disaster|shelter[- ]in[- ]place|boil[- ]water|preparedness)\b", re.I)
_WMD_RX = re.compile(r"\b(?:missiles?|ballistic|icbm|nuclear|warheads?|\bwmd\b|chemical weapons?|biological weapons?)\b", re.I)
_WAR_RX = re.compile(r"\b(?:airstrikes?|air ?strikes?|troops|invasion|shelling|artillery|drone strikes?|military|ceasefire|armed forces)\b", re.I)
_TERROR_RX = re.compile(r"\b(?:terror(?:ist|ism|s)?|bombings?|car bomb|suicide bomb|hostages?|\bisis\b|al-qaeda|al qaeda)\b", re.I)
_GOV_RX = re.compile(
    r"\b(?:president|prime minister|premier|parliament|congress|senate|governor|white house|kremlin|elections?|sanctions|"
    r"diplomat\w*|ministry|cabinet|geopolitic\w*|coup(?!\s+de\s+pouce)|impeach\w*|united nations|\bnato\b)\b", re.I)
# Society and freedoms topics. Matching only decides inclusion and sort order. The brief copy stays the sourced facts.
_RIGHTS_RX = re.compile(
    r"\b(?:civil libert\w+|constitutional|constitution|free speech|first amendment|second amendment|censorship|censor(?:ed|ing|s)?|"
    r"surveillance|privacy|digital id|digital identity|\bcbdc\b|central bank digital|gun rights|gun control|due process|"
    r"government overreach|\boverreach\b|emergency powers|\bmandates?\b|election integrity|"
    r"supreme court|appeals court|federal court|court ruling|court ruled|injunction|"
    r"artificial intelligence|\bai\b|a\.i\.|big tech|deplatform\w*|content moderation|"
    r"protests?|unrest|riots?|rioting|uprising|demonstrations?|"
    r"border security|border patrol|southern border|northern border|port of entry|"
    r"supply chain|food supply|food shortage|fuel shortage|drinking water|pipeline|"
    r"bank (?:run|failure|collapse)|market crash|markets? (?:plunge|tumble|crash)|recession|currency crisis|hyperinflation|economic shock)\b",
    re.I)
_CYBER_RX = re.compile(r"\b(?:ransomware|cyber[- ]?attacks?|data breach|hack(?:ed|ers)?|\bddos\b)\b", re.I)
_GRID_RX = re.compile(r"\b(?:blackouts?|power outages?|power grid|grid attack|electrical grid)\b", re.I)
_DISEASE_RX = re.compile(r"\b(?:outbreaks?|pandemic|epidemic|avian flu|bird flu|h5n1|ebola|cholera|measles|mpox|dengue)\b", re.I)
_MAJOR_RX = re.compile(r"\b(?:major|nationwide|infrastructure|pipeline|hospitals?|critical|\bmass\b)\b", re.I)
_WARNING_RX = re.compile(r"\b(?:warnings?|watches|watch|advisories|advisory)\b", re.I)


def _magnitudes(text):
    out = []
    for rx in _MAG_RX:
        for m in rx.finditer(text or ""):
            try: v = float(m.group(1))
            except (TypeError, ValueError): continue
            if 0 < v <= 10: out.append(v)
    return out

def _us_populated(text):
    """A US state or city. A mention of the U.S. Geological Survey is not a US place."""
    cleaned = re.sub(r"\bU\.S\. Geological Survey\b|\bUnited States Geological Survey\b|\bUSGS\b", " ", text or "", flags=re.I)
    if not (_US_RX.search(cleaned) or _US_CITY_RX.search(cleaned)): return False
    if _OFFSHORE_RX.search(cleaned) and not _US_CITY_RX.search(cleaned): return False
    return True

def _severe_event(text):
    """Damage, casualties, or a tsunami threat. 'No tsunami' is not a threat."""
    cleaned = re.sub(r"\bno\s+tsunamis?\b|\btsunamis?\s+(?:is\s+)?not\b|\bwithout\s+(?:a\s+)?tsunamis?\b", " ", text or "", flags=re.I)
    return _SEVERE_RX.search(cleaned) is not None

def _quake_ok(text):
    """M7.0 or above, or damage, casualties, or a tsunami threat, or a US populated-area quake at M5.5 or above."""
    mags = _magnitudes(text)
    mag = max(mags) if mags else None
    quake = _QUAKE_RX.search(text or "") or re.search(r"\btsunamis?\b", text or "", re.I)
    if not quake: return False
    if mag is not None and mag >= 7.0: return True
    if _severe_event(text) and (_QUAKE_RX.search(text or "") or re.search(r"\btsunamis?\b", text or "", re.I)): return True
    if mag is not None and mag >= 5.5 and _us_populated(text): return True
    return False

def controversy_topic(text):
    """True when the headline is one of the society-and-freedoms topics. This only changes selection order."""
    return _RIGHTS_RX.search(text or "") is not None

def topic_on_brief(title, brief="", category="", location="", rank=0):
    """Whether a story may occupy Top threats, Politics, Also notable, Still developing, or the BLUF.
    Routine weather warnings stay out. Weather is included only as preparedness tied to a real threat,
    or when the reports state damage or casualties and the item is not itself a warning. Earthquakes
    follow _quake_ok. Other stories have to be a lead topic."""
    shown = display_category(title, brief, category or "")
    blob = f"{title or ''} {brief or ''} {location or ''}"
    is_quake = _QUAKE_RX.search(blob) is not None
    if is_quake: return _quake_ok(blob)
    if controversy_topic(blob): return True
    if _WMD_RX.search(blob) or shown == "war/conflict" or _WAR_RX.search(blob) or _TERROR_RX.search(blob): return True
    if _WEATHER_RX.search(blob) or (shown == "natural disaster" and not is_quake):
        if _PREP_RX.search(blob): return True
        if _severe_event(blob) and not _WARNING_RX.search(blob): return True
        return False
    if shown == "political" or _GOV_RX.search(blob): return True
    rk = int(rank or 0)
    if (_CYBER_RX.search(blob) or shown == "cyber") and (rk >= 7 or _MAJOR_RX.search(blob)): return True
    if _GRID_RX.search(blob) and (rk >= 7 or _MAJOR_RX.search(blob)): return True
    if (shown == "disease" or _DISEASE_RX.search(blob)) and (rk >= 7 or _severe_event(blob) or re.search(r"outbreak|pandemic|epidemic", blob, re.I)):
        return True
    if _PREP_RX.search(blob): return True
    return False

def topic_tier(title, brief="", category="", location=""):
    """Lower sorts first. War, missiles, and terror stay ahead of the society-topic boost, which sorts ahead of ordinary politics."""
    blob = f"{title or ''} {brief or ''} {location or ''}"
    if _WMD_RX.search(blob) or (category or "") == "war/conflict" or _WAR_RX.search(blob) or _TERROR_RX.search(blob): return 0
    if controversy_topic(blob): return 1
    if (category or "") == "political" or _GOV_RX.search(blob): return 2
    if (category or "") in ("cyber", "disease") or _CYBER_RX.search(blob) or _GRID_RX.search(blob): return 3
    return 4

def _topic_sort_key(it):
    return (-int(it.get("rank") or 0), topic_tier(it.get("title"), it.get("what") or "", it.get("category") or "", it.get("where") or ""), it.get("title") or "")

def _en_rows(rows):
    """Dec 4 2026 (Matt pt481u): newsletter stories read in English. A foreign row is translated now (cache first); one whose English is not
    ready is dropped from this issue rather than sent in its source language."""
    try:
        import wire_translate as _WTR
        return _WTR.rows_en(rows, wait=25.0)
    except Exception:
        return rows


def _on_brief_row(r):
    item = {"cluster_id": _row_get(r, "cluster_id", ""), "title": _row_get(r, "title", ""),
            "brief": _row_get(r, "brief", ""), "category": _row_get(r, "category", ""),
            "location": _row_get(r, "location", ""), "rank": int(_row_get(r, "rank", 0) or 0)}
    import story_gates as SG
    if SG.selection_block_reason(item):
        return False
    return topic_on_brief(item["title"], item["brief"], item["category"], item["location"], item["rank"])

def _story_pool(issue):
    """Stories the brief selected. In-window items lead. Inside that, war and missiles, then the society-topic boost.
    Older 'still developing' items come after, so a story from before this window cannot open the brief.
    Watchlist only when nothing else qualified."""
    def take(secs):
        pool, seen = [], set()
        for it in (it for sec in secs for it in (issue.get(sec) or [])):
            cid = it.get("cluster_id") or id(it)
            if cid in seen: continue
            seen.add(cid); pool.append(it)
        pool.sort(key=_topic_sort_key)
        return pool
    fresh = take(("main", "politics", "follow", "updates", "notable", "near"))
    if fresh: return fresh + [it for it in take(("developing",)) if it.get("cluster_id") not in {x.get("cluster_id") for x in fresh}]
    old = take(("developing",))
    if old: return old
    return take(("watchlist",))

def _why_line(it):
    return _cut(re.sub(r"\s+", " ", (it.get("why") or "")).strip(), 180)

MATTERS = "Here's what matters right now"

def bluf(issue):
    """The opening line of the subject preheader, the BLUF, and the plain-text/social fallback. Names the top stories. Never an empty-state sentence."""
    lines = [MATTERS + "."]
    for i, it in enumerate(_story_pool(issue)[:3], 1):
        why = _why_line(it)
        lines.append(f"{i}. {card_headline(it)}" + (f" — {why}" if why else ""))   # t1134: same complete headline as the card
    return " ".join(lines)

def share_text(issue):
    """Plain-text part and the social fallback. Same lead as the brief."""
    return subject_for(issue) + "\n\n" + bluf(issue)

def _why_lead(title):
    t = re.sub(r"\s+", " ", title or "").strip()
    t = re.sub(r"^[^\w(]+", "", t)
    first = re.split(r"(?<=[.!?])\s+", t, maxsplit=1)[0].strip()
    if first and first[-1] not in ".!?": first += "."
    return _cut(first, 180)

def why_it_matters(r, official=False, category=None):
    """A plain sentence from the headline, then why the rank follows. No shared template across stories."""
    rk = int(r["rank"] or 0); name, scope = tier(rk)
    cat = category or r["category"] or "other"
    title = r["title"] or ""
    try: where = (r["location"] or "").strip()
    except Exception: where = ""
    if re.search(r"not reported|^none$", where, re.I): where = ""
    where = where.split("(")[0].strip()
    hook = _cut(re.sub(r"^[^\w(]+", "", re.sub(r"\s+", " ", title)).strip(), 80).rstrip(".")
    place = f" The reports put it in {where}." if where else ""
    if cat == "natural disaster":
        second = f"With “{hook}”, expect power and water outages, blocked roads, and supply gaps. It is ranked {name} ({rk}/10), {scope} scale.{place}"
    elif cat == "disease":
        second = f"“{hook}” is ranked {name} ({rk}/10). Follow the case count the health agency publishes.{place}"
    elif cat == "cyber":
        second = f"“{hook}” is ranked {name} ({rk}/10). Check whether a service you use is in that report.{place}"
    else:
        second = f"“{hook}” is why this is ranked {name} ({rk}/10), {scope} scale.{place}"
    out = [second]
    m = re.search(r"([\d]+(?:\.\d+)?) million", f"{title} {r['brief'] or ''}")
    if m:
        try: out.append(f"The source estimates about {float(m.group(1)):g} million people affected.")
        except ValueError: pass
    if official: out.append("An official agency is on record.")
    try: m3 = int(r["mentions_3h"] or 0); rising = int(r["rising"] or 0)
    except (KeyError, IndexError, TypeError, ValueError): m3, rising = 0, 0
    if rising and m3 >= 2: out.append(f"{m3} reports arrived in the last 3 hours.")
    return re.sub(r"\s+", " ", " ".join(out)).strip()

def _include_noted(issue):
    """A cluster listed in a fresh analyst-notes file is shown even when the topic filter would skip it."""
    try:
        import newsletter_analysis as NA
        notes = NA.load_notes(at=issue.get("end"))
    except Exception:
        return
    if not notes:
        if issue.get("slot") in ("morning", "evening"):   # Dec 3 2026: the PM notes never reached the live node and nothing said so
            _loud(f"analyst notes file missing, unreadable or older than 18 h for the {issue.get('slot')} brief ending {iso(issue.get('end'))}; "
                  "building from the scanner alone (fallback stories apply if the top section is empty)")
        return
    noted = [cid for cid in notes["by_id"] if " " not in str(cid)]
    have = {}
    for sec in ("near", "main", "politics", "notable", "updates", "follow", "developing", "watchlist"):
        for it in issue.get(sec) or []:
            if it.get("cluster_id"): have[it["cluster_id"]] = sec
    # A listed cluster that only survived as a one-line "still developing" row becomes a full card.
    for cid in noted:
        sec = have.get(cid)
        if sec not in ("developing", "watchlist"): continue
        kept = [it for it in issue.get(sec) or [] if it.get("cluster_id") != cid]
        moved = [it for it in issue.get(sec) or [] if it.get("cluster_id") == cid]
        issue[sec] = kept
        for it in moved:
            it["section"] = "main"
            issue["main"].append(it)
        have[cid] = "main"
    missing = [cid for cid in noted if cid not in have]
    rows = []
    if missing:
        S = src()
        try:
            rows = _en_rows(S.execute(f"SELECT * FROM clusters WHERE cluster_id IN ({','.join('?' * len(missing))})", missing).fetchall())
        except Exception:
            rows = []
        finally:
            try: S.close()
            except Exception: pass
        for r in rows:
            issue["main"].append(item_of(r, "main", 0))
        found = {r["cluster_id"] for r in rows}
        for cid in missing:
            if cid in found: continue
            note = notes["by_id"].get(cid) or {}
            if note.get("headline") or note.get("what_happened"):
                issue["main"].append(_note_only_item(cid, note))
                rows.append(cid)
    if rows or any(have.get(cid) == "main" for cid in noted):
        issue["quiet"] = False

def _note_only_item(cid, note):
    """A listed note whose cluster is no longer in the snapshot. Facts come from the note. No invented place, time, or rank."""
    title = (note.get("headline") or note.get("title") or "Noted story").strip()
    return {"cluster_id": cid, "section": "main", "title": title, "what": "",
            "where": None, "approx": False, "lat": None, "lon": None, "when": None,
            "category": display_category(title, "", "other"), "rank": None, "score": 0, "eff": 0,
            "families": [], "confidence": "", "unconfirmed": False, "official": False, "editorial": False,
            "links": [], "title_norm": norm_title(title), "first_seen": None, "n_items": 0,
            "why": note.get("why_it_matters") or "", "tier": "", "update": None,
            "breaking": False, "followed": False, "rising": False}

def _uniquify_why(issue):
    """If two cards would repeat the same line, the second names its own headline."""
    seen = set()
    for sec in ("near", "main", "politics", "notable", "updates", "follow", "developing", "watchlist"):
        for it in issue.get(sec) or []:
            w = it.get("why") or ""
            if w in seen:
                it["why"] = w.rstrip(".") + f". Separate report: {_short(it.get('title') or '', 80)}."
            seen.add(it.get("why") or "")

def wire_url(cid, since=None, c=None, anchor=""):
    """Permalink of one Wire story on the site (story.py). since= highlights what's new; readers reach the original sources from there."""
    base = (c or cfg())["base_url"].rstrip("/")
    q = ("?" + urllib.parse.urlencode({"since": iso(since)})) if since else ""
    return f"{base}/wire/{cid}{q}{anchor}"

def featured_desk(at=None, c=None):
    """Matt, Nov 13: desk stories (desk_stories.py, data/desk_stories.json) are eligible for the brief. A desk story is featured near the
    top of every issue while its homepage notice window is open (notice.show_from <= at < notice.show_until), or inside an explicit
    "newsletter": {"feature": true, "from": ISO, "until": ISO} window. "newsletter": "hold" (or {"feature": false}) opts one out.
    Brief rule: featured only when the desk story carries a brief with what_happened (its /wire page then shows the full breakdown).
    Config "feature_desk_stories" (default true) turns it off. Fails closed: any error -> []."""
    c = c or cfg(); at = at or now()
    if not c.get("feature_desk_stories", True): return []
    try:
        import desk_stories as DS
        out = []
        for cid in DS.ids():
            s = DS.get(cid) or {}
            nl = s.get("newsletter"); nt = s.get("notice") if isinstance(s.get("notice"), dict) else {}
            if nl == "hold" or (isinstance(nl, dict) and nl.get("feature") is False): continue
            if isinstance(nl, dict) and nl.get("feature"):
                t0, t1 = parse_t(nl.get("from") or nt.get("show_from")), parse_t(nl.get("until") or nt.get("show_until"))
            elif nt:
                t0, t1 = parse_t(nt.get("show_from")), parse_t(nt.get("show_until"))
            else: continue
            if not (t0 and t1 and t0 <= at < t1): continue
            b = s.get("brief") if isinstance(s.get("brief"), dict) else {}
            if not (b.get("what_happened") or "").strip(): continue
            # Nov 13 (t1349u): an explicit newsletter window may carry its own verbatim title/text/kicker and an "order" (0 leads).
            nd = nl if isinstance(nl, dict) else {}
            title = (nd.get("title") or nt.get("title") or b.get("headline") or s.get("title") or "").strip()
            text = (nd.get("text") or nt.get("text") or b.get("why_it_matters") or "").strip()
            if not title: continue
            try: order = int(nd.get("order", 50))
            except Exception: order = 50
            out.append({"cluster_id": cid, "kicker": (nd.get("kicker") or nt.get("kicker") or "Featured").strip(),
                        "tag": (nd.get("tag") or nt.get("tag") or "").strip(), "title": title, "text": text,
                        "link_text": (nd.get("link_text") or nt.get("link_text") or "Read the full breakdown").strip(),
                        "url": wire_url(cid, c=c), "what_to_do": (b.get("what_to_do") or "").strip(), "_o": order,
                        "lead": order < 0})   # Nov 13 4:39 PM ET: order < 0 = the issue's lead story (it names the subject line)
        out.sort(key=lambda x: x["_o"])   # stable: equal orders keep id order
        for x in out: x.pop("_o", None)
        return out[:3]   # Nov 13 4:39 PM ET: FAA ground stop leads, then the Hamas story, then the EAS notice
    except Exception as ex:
        log(f"featured desk stories skipped: {type(ex).__name__}: {ex}"[:300], "analysis"); return []

def _row_get(r, k, d=None):
    try: return r[k]
    except (KeyError, IndexError): return d

# ------------------------------------------------------------------ open/click measurement consent (email split)
# EEA + UK + CH (same set as server.EU_REGION). Unknown country also needs consent.
CONSENT_REGION = set("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO GB CH".split())
TRACK_CONSENT_LABEL = ("Let BLACKOUT.NETWORK count when I open its emails and which links I click, so it can tell which stories are useful "
                       "and stop emailing inactive addresses. Optional. You can turn this off at any time from any email.")
def _cc(v):
    v = str(v or "").strip().upper()
    return v if len(v) == 2 and v.isalpha() and v not in ("XX", "T1") else ""
def consent_needed(r):
    """True when open/click measurement needs a yes first: EEA/UK/CH by signup country or chosen area, or country unknown."""
    cc = _cc(_row_get(r, "signup_cc")) or _cc(_row_get(r, "loc_cc"))
    return (not cc) or cc in CONSENT_REGION or _cc(_row_get(r, "loc_cc")) in CONSENT_REGION
def tracking_ok(r, c=None):
    """May this subscriber's newsletter emails go from the tracked domain? Never when the tracked identity isn't configured."""
    c = c or cfg()
    if not (c.get("tracked_from_email") or "").strip() or r is None or _row_get(r, "status") != "active": return False
    tc = _row_get(r, "tracking_consent")
    return tc == 1 if consent_needed(r) else tc != 0
def set_tracking(k, sid, on, how, c=None):
    """Record a yes/no with time and wording version (consent record, GDPR Art. 7(1)). Caller commits."""
    c = c or cfg(); t = iso(now())
    k.execute("UPDATE subscribers SET tracking_consent=?, tracking_consent_at=?, tracking_consent_version=?, updated=? WHERE id=?",
              (1 if on else 0, t, c.get("tracking_consent_version") or "", t, sid))
    k.execute("INSERT INTO events(ts,kind,detail) VALUES(?,?,?)", (t, "consent", f"subscriber #{sid} open/click measurement {'on' if on else 'off'} ({how})"))

_LEAD = re.compile(r"^[^\w(\"'“‘\[]+")
_HYPE = re.compile(r"^(?:#?(?-i:BREAKING(?: NEWS)?|JUST IN)\b\s*[:!\-–—|]*\s*|(?:BREAKING(?: NEWS)?|JUST IN|URGENT|ALERT|FLASH|DEVELOPING)\s*[:!\-–—|]+\s*)+", re.I)
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D\U000E0000-\U000E007F]+")   # brand rule: no emojis in our mail
def clean_title(t):
    """Readable headline: drop leading flag/emoji runs and dash bullets, trailing @handles, squeeze spaces. Wording is never changed."""
    t = re.sub(r"\s+", " ", _EMOJI.sub("", t or "")).strip()
    t = _LEAD.sub("", t); t = _HYPE.sub("", t); t = _LEAD.sub("", t); t = re.sub(r"(\s+@[A-Za-z0-9_.]{2,30})+\.?$", "", t).strip()
    t = re.sub(r"\s+([.,;:!?])", r"\1", t); t = re.sub(r"(?<!\.)\.\.(?!\.)", ".", t)   # "million ." / "Moscow.." -> one full stop
    return t or re.sub(r"\s+", " ", t or "").strip()

# Nov 21 2026 fix (7 AM brief blocked for 2 of 5 subscribers): alert-card titles look like
# "Ballistic Missile Attack | 9/10 <flag> Ballistic Missile Strike on Zatoka, Odesa Region - 2 OTRK-5\nTwo Russian ballistic ...".
# The card headline used to keep only the text before the first " | ", so the reader got the bare label "Ballistic Missile Attack",
# a cut-short prefix of the story title, and the QA gate (rightly) blocked the issue. The headline is the line after the score.
_ALERT_CARD = re.compile(r"^\s*(?P<label>[^|\n]{2,60}?)\s*\|\s*(?P<score>\d{1,2})\s*/\s*10\b[\s:.\-\u2013\u2014]*(?P<rest>\S.*)$", re.S)
_AGG_TAIL = re.compile(r"\s*(?:\n\s*)?->\s*[^\n]*\|\s*More on\b.*$", re.S | re.I)   # "Headline\n->UN News | More on \"...\""
_OUTLET_TAIL = re.compile(r"^(?P<head>.+?)\s+\|\s+(?P<tail>[^|\n]{2,40})\s*$", re.S)                # "Headline | Daily Sabah"
_VERBISH = re.compile(r"\b(?:is|are|was|were|has|have|had|will|says?|said|warns?|kills?|hits?|strikes?|launch(?:es)?|attacks?|over|after|amid|as|to|of|in|on|for)\b", re.I)

_SMALL = set("a an the of and or nor but to in on at for with from by as into over near off via vs per amid after".split())
_NUMW = set("one two three four five six seven eight nine ten several multiple many".split())
_DEMONYM = re.compile(r"^[A-Z][a-z]+(?:ian|ean|ese|ish|i)$")

def _split_glued_body(t):
    """Alert cards that lost their line break glue the Title Case headline to the sentence-case report:
    "Ballistic Missile Strike on Kyiv Region - Air Alert Active Ballistic missile launches detected ..." The report starts at the
    first capitalised word followed by a lowercase content word ("Ballistic missile"), backed up over a count word ("Two Russian
    ballistic ..."). Only when the part before it is a Title Case headline of 4+ words; otherwise the title is returned unchanged."""
    s = re.sub(r"\s+", " ", t or "").strip()
    toks = list(re.finditer(r"\S+", s))
    word = lambda m: re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9]+$", "", m.group(0))
    for i in range(3, len(toks) - 1):
        w, nx = word(toks[i]), word(toks[i + 1])
        if not (w[:1].isupper() and nx[:1].islower() and nx.lower() not in _SMALL and len(nx) > 2): continue
        j = i
        while j > 3 and (word(toks[j - 1]).lower() in _NUMW or _DEMONYM.search(word(toks[j - 1]))): j -= 1   # "Two Russian ...", "Iranian IRGC claims ..."
        head_toks = [word(m) for m in toks[:j]]
        content = [x for x in head_toks if x and x.lower() not in _SMALL and not x[:1].isdigit()]
        if len(head_toks) < 4 or not content: return s
        if sum(1 for x in content if x[:1].isupper()) / len(content) < 0.8: return s   # sentence-case headline: leave it alone
        head = s[:toks[j].start()].rstrip(" -\u2013\u2014,;:")
        return head if len(head) >= 20 else s
    return s

def headline_text(t):
    """The story's own headline out of a structured scanner title, never a bare label or a fragment of it (Nov 21 2026):
    - alert card "Label | 9/10 Headline\nBody" -> "Headline" (the label and the score are metadata, the body is the report);
    - aggregator "Headline\n->Outlet | More on ..." -> "Headline";
    - "Headline | Outlet" (short trailing outlet/show name) -> "Headline".
    Anything else is returned as is (other " | " titles are kept whole, not cut at the bar). Idempotent; wording never changed."""
    raw = str(t or "")
    m = _ALERT_CARD.match(raw)
    if m:
        rest = m.group("rest")
        # the first line with real words is the headline (a line of only flag emoji, "<flags>\n\nHouthis Strike ...", is skipped)
        lines = [ln for ln in rest.split("\n") if len(re.findall(r"[A-Za-z0-9]+", clean_title(ln))) >= 1]
        first = lines[0] if lines else ""
        raw = first if len(re.findall(r"[A-Za-z0-9]+", clean_title(first))) >= 3 else rest
        if len(lines) <= 1: raw = _split_glued_body(raw)
    raw = _AGG_TAIL.sub("", raw)
    m = _OUTLET_TAIL.match(raw.strip())
    if m and "|" not in m.group("head") and "\n" not in m.group("tail"):
        head, tail = m.group("head").strip(), m.group("tail").strip()
        if len(head.split()) >= 5 and len(tail.split()) <= 4 and not _VERBISH.search(tail) and not tail.endswith(("?", "!")):
            raw = head
    return raw.strip()

def tighten_title(t):
    """A scanner title sometimes glues the headline to a second sentence that says the same thing. Keep the headline."""
    t = clean_title(headline_text(t))
    words = re.findall(r"[A-Za-z0-9.]+", t)
    if len(words) < 8: return t
    # Nov 21 2026: find the repeat in the title itself. The old code mapped a position in a squeezed copy back onto the title by
    # ratio, which landed a word early on titles with "/" or "-" ("... Iskander/S-400 or" instead of "... Iskander/S-400 or S-300").
    pat = r"(?<![A-Za-z0-9])" + r"[^A-Za-z0-9.]+".join(re.escape(w) for w in words[:3]) + r"(?![A-Za-z0-9])"
    hits = list(re.finditer(pat, t, re.I))
    if len(hits) < 2 or hits[1].start() < 24: return t
    out = t[:hits[1].start()].rstrip(" .,;:-\u2013\u2014")
    ws = out.split()
    while len(ws) > 4 and ws[-1].lower().strip(".,;:!?-") in _DANGLING: ws.pop()   # never end the kept headline on "or" / "of"
    out = " ".join(ws).rstrip(" .,;:-\u2013\u2014")
    if len(out) <= 24: return t
    return re.sub(r"\s+[A-Z]$", "", out)

_DANGLING = set("a an the of and or nor but to in on for with from as at by into over after amid its their".split())
# Abbreviations that end in a full stop but never end a sentence ("Nov. 13", "U.S. forces", "Dr. Smith").
_ABBR = re.compile(r"(?:\b(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|Mr|Mrs|Ms|Dr|St|Sen|Rep|Gov|Gen|Lt|Col|Sgt|Capt|Adm|Jr|Sr|No|Vol|vs|approx|est|Inc|Corp|Ltd|Co)|\b(?:[A-Z]\.){1,3}[A-Z]?)\.$")

def _sentences(t):
    """Split on real sentence ends only: a stop that is not part of an abbreviation, then a space and a capital/quote/digit."""
    t = re.sub(r"\s+", " ", t or "").strip()
    out, start = [], 0
    for m in re.finditer(r"[.!?][\"'\u201d\u2019)]?(?=\s+[A-Z0-9\"'\u201c\u2018(])", t):
        chunk = t[start:m.end()]
        if m.group(0)[0] == "." and _ABBR.search(chunk.rstrip("\"'\u201d\u2019)")):
            continue
        out.append(chunk.strip()); start = m.end()
    if t[start:].strip(): out.append(t[start:].strip())
    return out

def _strip_stop(t):
    """Headline style drops a closing full stop, but never the stop of an abbreviation such as "Nov." or "U.S."."""
    t = t.rstrip(" ,;:-")
    if t.endswith(".") and not t.endswith("...") and not _ABBR.search(t):
        t = t[:-1].rstrip()
    return t

def _fit_headline(t, n=140):
    """One headline. Never sliced mid-sentence without saying so: the first full sentence when it fits, else the whole
    title when it fits, else cut on a word with an ellipsis (an explicit, visible cut). (t1134 fix)"""
    t = clean_title(headline_text(t))
    # Nov 21 2026: no more cutting at the first " | " / "->" / ">>". The part before the bar is a label or a fragment
    # ("Ballistic Missile Attack", "Missile Strike"), a cut-short prefix of the story title. headline_text() already took
    # out the structured parts (alert-card label + score, aggregator tail, trailing outlet); what is left is the headline.
    t = t.strip(" -|")
    sents = _sentences(t)
    # a first sentence that closes on a quote/bracket ('... yet?"') reads to the gate as a cut (its whole-sentence exemption only
    # knows a bare . ! ?), so such titles print whole, or with a visible ellipsis when too long (Nov 21 2026)
    if len(sents) > 1 and len(sents[0]) >= 20 and len(sents[0]) <= n and not sents[0].endswith(("\"", "'", "\u201d", "\u2019", ")")):
        t = sents[0]
    if len(t) <= n:
        return _strip_stop(t)
    words = t[:n].split()[:-1] if not t[n:n + 1].isspace() else t[:n].split()
    while len(words) > 3 and words[-1].lower().strip(".,;:!?-") in _DANGLING:
        words.pop()
    return " ".join(words).rstrip(" .,;:-") + "\u2026"

def _first_sentence(t, n=None):
    """The first complete sentence, never cut. n is kept for old callers and ignored. (t1134 fix)"""
    sents = _sentences(t)
    s = sents[0] if sents else ""
    if s and s[-1] not in ".!?\u2026\"'\u201d\u2019)":
        s += "."
    return s

def card_headline(it):
    """Analyst note headline exactly as written (the builder owns its length). Otherwise the scanner title, whole when it
    fits, with a visible ellipsis when it does not. (t1134 fix: no more silent clause/word cuts.)"""
    note = (it.get("display_title") or "").strip()
    if note:
        return _strip_stop(clean_title(note))
    return _fit_headline(it.get("title") or "", 140)

def _subject_title(t, n=72):
    """Subject-line story name: whole headline when it fits, else its first complete clause, else a word cut with an ellipsis."""
    t = _strip_stop(t)
    if len(t) <= n: return t
    for sep in ("; ", ": ", ", ", " as ", " while ", " after "):
        idx = t.find(sep)
        if 30 <= idx <= n:
            head = t[:idx].rstrip(" ,;:-")
            if head.split()[-1].lower() not in _DANGLING:
                return head
    if len(t) <= 100: return t   # whole headline beats a visible cut; the mail app trims long subjects itself
    return _cut(t, n)

def item_of(r, section, official=0, editorial=False):
    fams = _fams(r); eff = int(r["eff_families"] or 0)
    t = parse_t(r["event_time"]) or parse_t(r["first_seen"])
    if t and t > now() + timedelta(minutes=10): t = parse_t(r["first_seen"])   # forecast times: report when first seen
    if editorial:
        conf = "UNCONFIRMED: single source, included under the editorial exception for a potential national- or civilizational-scale event"
    elif eff >= 2:
        conf = f"Confirmed by {eff} independent source{'' if eff == 1 else 's'}"
    else:
        conf = f"Single {'official ' if official else ''}source ({', '.join(fams[:2]) or 'one outlet'})" + ("" if official else ", not independently confirmed")
    title = tighten_title(r["title"])
    cat = display_category(title, r["brief"], r["category"] or "other")
    what = summary_text(title, clean_title(_what(r)))
    loc = (r["location"] or "").strip()
    lat, lon, approx = r["lat"], r["lon"], False
    try:
        import nl_place as _NP
        loc = _NP.fix_place(loc, lat, lon, f"{title} {r['brief'] or ''}") if loc else loc   # Dec 2: Aleutians/Rat Islands are Alaska, never Japan
    except Exception: pass
    if not loc or re.search(r"not (?:specified|reported|recorded)|unknown location", loc, re.I):
        hit = _place_from_headline(title, r["brief"])
        if hit:
            loc, lat, lon, approx = hit["place"], hit["lat"], hit["lon"], True
    elif lat is None or lon is None:
        hit = _place_from_headline(f"{title} {loc}", "")
        if hit: lat, lon = hit["lat"], hit["lon"]
    return {"cluster_id": r["cluster_id"], "section": section, "title": title, "what": what,
            "where": loc or None, "approx": approx, "lat": lat, "lon": lon, "when": t, "category": cat,
            "rank": int(r["rank"] or 0), "score": int(r["score"] or 0), "eff": eff, "families": fams, "confidence": conf,
            "unconfirmed": editorial or eff < 2, "official": bool(official), "editorial": editorial, "links": _links(r),
            "title_norm": norm_title(r["title"]), "first_seen": parse_t(r["first_seen"]), "n_items": int(_row_get(r, "n_items", 0) or 0),
            "why": why_it_matters(r, official, cat), "tier": tier(r["rank"])[0], "update": None, "breaking": False, "followed": False,
            "rising": bool(int(_row_get(r, "rising", 0) or 0))}

# ---- developing stories: what is new in a cluster since a subscriber last got it
def developments(S, cid, since):
    """-> (new alerts since `since`, new independent families not seen before `since`) for one cluster, from blackout.db alerts."""
    rows = S.execute("SELECT source,family,title,first_seen,official,source_url FROM alerts WHERE cluster_id=? ORDER BY first_seen", (cid,)).fetchall()
    old, new = set(), []
    for x in rows:
        t = parse_t(x["first_seen"])
        if t is not None and since is not None and t > since: new.append(x)
        else: old.add(x["family"])
    nf = sorted({x["family"] for x in new if x["family"] and x["family"] not in old})
    return new, nf

def _update_of(r, h0, new, new_fams, followed, since, c=None):
    """UPDATE block for a story the subscriber already got (or follows), or None if nothing qualifies as new.
    Not followed: the rank went up or at least one NEW independent source family reported it.
    Followed: any new report or any rank change."""
    rk = int(r["rank"] or 0); was = h0.get("rank") if h0 else None
    up = was is not None and rk > int(was); down = was is not None and rk < int(was)
    if not (up or new_fams or (followed and (new or down))): return None
    reps = []
    for x in sorted(new, key=lambda y: y["first_seen"] or "", reverse=True)[:4]:
        reps.append({"source": re.sub(r"^(Google News|Bluesky|RSS):\s*", "", str(x["source"] or x["family"] or ""))[:60],
                     "title": _cut(re.sub(r"\s+", " ", x["title"] or "").strip(), 160), "when": parse_t(x["first_seen"]), "official": bool(x["official"])})
    return {"since": since, "rank_from": was, "rank_to": rk, "up": up, "down": down, "n_new": len(new), "new_fams": new_fams, "reports": reps,
            "timeline": wire_url(r["cluster_id"], since, c, "#timeline")}

def _history(sid, at, c):
    """cluster_id -> what this subscriber was last sent about it (time, rank), over the last dedupe_days. Also the normalized titles."""
    out, titles = {}, []
    if not sid: return out, titles
    k = db(); cut = iso(at - timedelta(days=float(c.get("dedupe_days") or 14)))
    try:
        for x in k.execute("SELECT * FROM sent_items WHERE subscriber_id=? AND sent_at>=? ORDER BY sent_at", (sid, cut)):
            out[x["cluster_id"]] = {"sent_at": parse_t(x["sent_at"]), "rank": x["rank"], "kind": x["kind"], "section": x["section"]}
            titles.append(x["title_norm"] or "")
    finally: k.close()
    return out, titles

COLLISION_MINUTES = 60
def breaking_collisions(sid, at, c=None):
    """Same-story rule (CoS Nov 1): at most one email per story per subscriber within collision_minutes (default 60), and a breaking alert wins.
    Story key = blackout.db clusters.cluster_id (the id sent_items, breaking_seen and breaking_runs already use).
    -> cluster ids this subscriber got in a breaking alert in the window (sent_items kind='breaking') or is being sent right now
    (a 'sending' row for a breaking run). build_issue leaves these out of every section, UPDATE and followed stories included."""
    if not sid: return set()
    cut = iso(at - timedelta(minutes=float((c or cfg()).get("collision_minutes") or COLLISION_MINUTES)))
    k = db()
    try:
        ids = {x[0] for x in k.execute("SELECT cluster_id FROM sent_items WHERE subscriber_id=? AND kind='breaking' AND sent_at>=?", (sid, cut))}
        for (cj,) in k.execute("""SELECT r.cluster_ids FROM breaking_runs r JOIN sends s ON s.slot_key='breaking:'||r.id
                                  WHERE s.subscriber_id=? AND s.status='sending' AND r.ts>=?""", (sid, cut)):
            try: ids |= {x for x in json.loads(cj or "[]") if not str(x).startswith("trend:")}
            except ValueError: pass
    finally: k.close()
    return ids

def _breaking_ids():
    try:
        k = db(); ids = {x[0] for x in k.execute("SELECT cluster_id FROM breaking_seen")}; k.close(); return ids
    except Exception: return set()

def _crime_age_h(x, at):
    """Hours since a crime item's date (ISO with offset, or naive = UTC); None when the date cannot be read."""
    d = x.get("date") or x.get("when")
    t = d if isinstance(d, datetime) else parse_t(str(d)) if d else None
    if t is None:
        try: t = datetime.fromisoformat(str(d))
        except Exception: return None
    if t.tzinfo is None: t = t.replace(tzinfo=timezone.utc)
    return (at - t).total_seconds() / 3600

def fresh_crime_items(items, at, max_h):
    """Only items dated inside the last max_h hours (and not more than 30 min in the future), newest first. Undated items are dropped:
    'Crime near you' is current news, so a report we cannot date never goes out (Matt t187u: Nov 9-22 items in the Dec 1 brief)."""
    out = []
    for x in items or []:
        a = _crime_age_h(x, at)
        if a is None or a < -0.5 or a > max_h: continue
        out.append((a, x))
    return [x for _, x in sorted(out, key=lambda t: t[0])]

def _source_time(r):
    """The source's own date for a scanner row: the event / publish time (event_time), else the moment we first logged it. Never high_at
    (a rescore) and never `updated`. A future time (more than 30 min ahead) is not trusted -> first_seen."""
    ev = parse_t(_row_get(r, "event_time")); fs = parse_t(_row_get(r, "first_seen"))
    return ev if ev else fs

def _is_crime_row(r, _ck=None):
    try:
        if _ck is None:
            from wire_timeline import cat_key as _ck
        return _ck(r["category"] or "", r["title"] or "", False) == "crime"
    except Exception:
        return (r["category"] or "").lower() == "crime"

_POOL_CACHE = {}   # (src path, 60 s bucket, hours) -> (monotonic ts, raw rows); one build reads the wire once, not once per tier

def _wire_crime_rows(at, hours):
    """Raw live-wire rows (blackout.db + wire_hub.db view) whose first_seen / high_at / event_time is inside the last `hours`, newest first, cached for 60 s
    so the local lookup, the floor fill and the widened pass of one brief build share ONE read (the live node is CPU-bound: each read cost seconds)."""
    import time as _t
    try: st = os.stat(P["src"]); stamp = (st.st_mtime_ns, st.st_size)
    except OSError: stamp = None
    key = (os.path.abspath(P["src"]), stamp, int(at.timestamp() // 60), float(hours)); now_m = _t.monotonic()
    hit = _POOL_CACHE.get(key)
    if hit and now_m - hit[0] < 90: return hit[1]
    since = iso(at - timedelta(hours=hours))
    S = src()
    try:
        rows = S.execute("""SELECT * FROM clusters WHERE """ + _on_wire_sql() + """ AND (first_seen>=? OR high_at>=? OR event_time>=?)
                            ORDER BY first_seen DESC LIMIT 6000""", (since, since, since)).fetchall()
    finally:
        S.close()
    for k_ in [k_ for k_, v in _POOL_CACHE.items() if now_m - v[0] >= 90]: _POOL_CACHE.pop(k_, None)
    _POOL_CACHE[key] = (now_m, rows)
    return rows

def _wire_crime_pool(at, hours):
    """Every live wire Crime cluster whose SOURCE date is inside the last `hours` (not more than 30 min ahead), as dicts with the source time.
    A row we merely re-ingested (first_seen recent, event_time old) is out. Off-brief topics (gaming etc.) are out (story_gates)."""
    out = []
    try:
        from wire_timeline import cat_key as _ck
    except Exception:
        _ck = None
    rows = _wire_crime_rows(at, hours)
    try:
        import story_gates as SG
    except Exception:
        SG = None
    for r in rows:
        if not _is_crime_row(r, _ck): continue
        if not _crime_title_ok(r["title"]): continue
        t = _source_time(r)
        if not t: continue
        age = (at - t).total_seconds() / 3600.0
        if age > hours or age < -0.5: continue
        if SG is not None:
            try:
                if SG.selection_block_reason({"cluster_id": r["cluster_id"], "title": r["title"] or "", "brief": _row_get(r, "brief") or "",
                                              "category": r["category"] or "", "location": r["location"] or "", "rank": int(r["rank"] or 0)}): continue
            except Exception: pass
        out.append({"title": tighten_title(r["title"] or ""), "cluster_id": r["cluster_id"], "date": iso(t), "place": (r["location"] or "").split(",")[0].strip(),
                    "source": "BLACKOUT.NETWORK wire", "official": False, "wire": True, "rank": int(r["rank"] or 0), "age_h": round(age, 1),
                    "lat": r["lat"], "lon": r["lon"], "loc": r["location"] or ""})
    return out

_CRIME_POS = re.compile(r"\b(?:shot|shoot\w*|gunfire|gunman|gunmen|killed|kill(?:s|ing)?|murder\w*|homicide|manslaughter|stab\w*|robber\w*|robbed|burglar\w*|theft|thieves|stole\w*|steal\w*|carjack\w*|arrest\w*|charged|charges|indict\w*|sentenc\w*|convict\w*|plead\w*|suspect\w*|assault\w*|batter\w*|abus\w*|rape\w*|sexual\w*|molest\w*|kidnap\w*|abduct\w*|trafficking|fentanyl|cocaine|meth\b|drug\w*|fraud\w*|scam\w*|police|deputies|deputy|sheriff\w*|trooper\w*|detectives?|officers?|death investigation|found dead|body found|bodies found|hostage\w*|arson\w*|dui|manhunt|fugitive\w*|inmate\w*|jail\w*|prison\w*|crimin\w*|attack(?:ed|s)?|threat\w*|swat|standoff|gang\w*|weapon\w*|gun\w*|firearm\w*|knife|vandal\w*|trespass\w*|extort\w*|bribe\w*|smuggl\w*)\b", re.I)
_CRIME_NEG = re.compile(r"\b(?:house fire|home fire|structure fire|apartment fire|brush fire|wildfire|blaze|crash(?:es|ed)?|collision|collided|wreck|storm|flood\w*|tornado\w*|hurricane|weather|outage|cats?|dogs?|pets?|animals?|livestock)\b", re.I)
_CRIME_STRONG = re.compile(r"\b(?:arson\w*|arrest\w*|charged|charges|suspect\w*|murder\w*|homicide|manslaughter|shot|shooting|shootout|stab\w*|dui|indict\w*|sentenc\w*|robber\w*|burglar\w*|assault\w*|kidnap\w*|gunman|gunmen)\b", re.I)

def _crime_title_ok(title):
    """A crime-section story must read as a crime or a police matter. The wire's stored 'crime' tag alone is not enough (Dec 5 2026 dry run: 'Multiple cats killed in
    Spring Hill house fire' carried it). Needs a crime / law-enforcement word, and a fire / crash / weather / animal headline also needs a strong one (arrest, charged,
    suspect, shooting, arson ...)."""
    t = title or ""
    if not _CRIME_POS.search(t): return False
    if _CRIME_NEG.search(t) and not _CRIME_STRONG.search(t): return False
    return True

_TZ_OFF = {"EST": -5, "EDT": -4, "CST": -6, "CDT": -5, "MST": -7, "MDT": -6, "PST": -8, "PDT": -7, "AKST": -9, "AKDT": -8, "HST": -10, "AST": -4, "UTC": 0, "GMT": 0}
_UNTIL_RX = re.compile(r"\buntil\s+(?:([A-Z][a-z]{2,8})\s+(\d{1,2})\s+at\s+)?(\d{1,2})(?::(\d{2}))?\s?([AP]M)\s+([A-Z]{3,4})\b")
_MON = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"])}

def _alert_expired(title, at):
    """True when a weather-alert headline ('Tornado Warning issued December 5 at 3:08PM CST until December 5 at 4:15PM CST by NWS ...') names an end time that has already
    passed at `at`. An expired NWS warning is not news in a morning brief; it is skipped by the 7-story fill. False when the headline has no parseable end time."""
    try:
        ms = list(_UNTIL_RX.finditer(title or ""))
        if not ms: return False
        m = ms[-1]; mon, day, hh, mm, ap, tz = m.groups()
        off = _TZ_OFF.get(tz)
        if off is None: return False
        hh = int(hh) % 12 + (12 if ap == "PM" else 0); mm = int(mm or 0)
        base = at.astimezone(timezone(timedelta(hours=off)))
        if mon and day:
            mo = _MON.get(mon.lower()) or next((v for k_, v in _MON.items() if k_.startswith(mon.lower()[:3])), None)
            if not mo: return False
            end = datetime(base.year, mo, int(day), hh, mm, tzinfo=timezone(timedelta(hours=off)))
            if end > base + timedelta(days=200): end = end.replace(year=end.year - 1)
        else:
            end = base.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if end < base - timedelta(hours=12): end += timedelta(days=1)
        return end < at
    except Exception:
        return False

def _wire_crime_near(sub, at, max_h, km):
    """Live BLACKOUT.NETWORK wire clusters in the Crime category within km of the subscriber's area, dated (by the source) in the last max_h hours."""
    if not sub or sub.get("loc_lat") is None or sub.get("loc_lon") is None: return []
    out = []
    for x in _wire_crime_pool(at, max_h):
        if x["lat"] is None or x["lon"] is None: continue
        d = _km(sub["loc_lat"], sub["loc_lon"], x["lat"], x["lon"])
        if d > km: continue
        out.append(dict(x, km=round(d)))
    return out

def crime_floor_fill(sub, at, c, have, hist=(), sent_titles=(), exclude_titles=()):
    """Per-section floor (Matt, Dec 5 2026): every brief carries at least crime_min_items (3) and at most crime_max_items (5) NEW crime stories.
    `have` = items already chosen (local reports first). Fill order: local (within crime_wire_km of the subscriber), then the region (400 km),
    then the country (a US reader: US places), then the world. All dated by the source within crime_max_age_hours (24 h); if still short the
    window widens to crime_widen_max_hours (48 h), never further. Never a story an earlier brief carried (hist ids / similar titles) and never
    a duplicate of one already chosen. -> (items, tier_counts)."""
    need = int(c.get("crime_min_items") or 3); top = int(c.get("crime_max_items") or 5)
    items = [dict(x, tier=x.get("tier") or "local") for x in have]
    seen_t = [norm_title(x["title"]) for x in items] + [t for t in exclude_titles if t]
    seen_id = {x.get("cluster_id") for x in items if x.get("cluster_id")} | set(hist)
    banned = list(sent_titles)
    counts = {"local": len(items)}
    base_h = float(c.get("crime_max_age_hours") or 24); wide_h = max(base_h, float(c.get("crime_widen_max_hours") or 48))
    lat, lon = (sub or {}).get("loc_lat"), (sub or {}).get("loc_lon"); cc = str((sub or {}).get("loc_cc") or "").upper()
    wkm = c.get("crime_wire_km"); wkm = 40.0 if wkm is None else float(wkm)
    def tier_of(x):
        if lat is not None and lon is not None and x.get("lat") is not None and x.get("lon") is not None:
            d = _km(lat, lon, x["lat"], x["lon"])
            if d <= wkm: return 0, d, "local"
            if d <= 400: return 1, d, "region"
        if cc in ("", "US") and (_US_RX.search(x.get("loc") or "") or _US_CITY_RX.search(x.get("loc") or "")): return 2, 0, "national"
        return 3, 0, "world"
    for hours in (base_h, wide_h) if wide_h > base_h else (base_h,):
        if len(items) >= need: break
        pool = _wire_crime_pool(at, hours)
        ranked = sorted(((tier_of(x), x) for x in pool), key=lambda t: (t[0][0], t[0][1], -int(t[1]["rank"] or 0), t[1]["age_h"]))
        for (tr, d, label), x in ranked:
            if len(items) >= top: break
            if len(items) >= need and tr >= 1: break   # past the floor only the subscriber's own neighbourhood adds more
            cid = x["cluster_id"]
            if cid in seen_id: continue
            tn = norm_title(x["title"])
            if any(similar(tn, y) for y in seen_t + banned): continue
            seen_id.add(cid); seen_t.append(tn)
            it = {k: v for k, v in x.items() if k not in ("lat", "lon", "loc")}; it["tier"] = label
            if label == "local": it["km"] = round(d)
            items.append(it); counts[label] = counts.get(label, 0) + 1
    return items[:top], counts

def _police_feed_near(sub, at, max_h):
    """Serious violent reports from a near-real-time city police open-data feed covering the subscriber (category and hour only)."""
    try:
        import crime as _crime, time as _t
        if not sub or sub.get("loc_kind") not in ("zip", "city") or sub.get("loc_cc") != "US": return []
        f = _crime.feed_for(sub.get("loc_lat"), sub.get("loc_lon"))
        if not f: return []
        out = []
        for r in _crime.qa("SELECT id, ts_utc, local, glat, glon, cat FROM serious WHERE feed=? AND ts_utc>=? ORDER BY ts_utc DESC LIMIT 50",
                           (f["id"], int(at.timestamp() - max_h * 3600))):
            d = _crime._km(sub["loc_lat"], sub["loc_lon"], r["glat"], r["glon"])
            if d > (_crime.ALERT_KM if sub.get("loc_kind") == "zip" else _crime.ALERT_KM_CITY) * 2: continue
            out.append({"title": f"{r['cat']} reported about {d:.0f} km from the center of {sub.get('loc_label')} (block-level location)",
                        "date": datetime.fromtimestamp(int(r["ts_utc"]), timezone.utc).isoformat(), "place": f.get("city") or "",
                        "source": f"{f.get('city') or 'City'} police open data", "url": f.get("url"), "official": True})
        return out[:3]
    except Exception:
        return []

def _issue_story_keys(issue):
    """(cluster ids, normalized titles) of every story card already in this brief, so the crime section never repeats a card of the same brief."""
    ids, titles = set(), []
    for sec in ("near", "main", "politics", "notable", "updates", "follow", "developing", "watchlist"):
        for it in (issue or {}).get(sec) or []:
            if it.get("cluster_id"): ids.add(it["cluster_id"])
            if it.get("title"): titles.append(norm_title(it["title"]))
    return ids, titles

def _subscriber_crime(sub, at=None, c=None, issue=None):
    """Local crime section for one subscriber's brief, or None.

    Used by build_issue, so also by preview_issue and test_send. Requires an explicit
    saved loc_label and crime_brief=1. Never invents a default place when the
    subscriber has no area.
    Matt t187u (Dec 1 2026): only reports from the last crime_max_age_hours (72 h) go out. crime.brief_for backfills a quiet week with
    up to 30-day-old headlines for the /crime page; here those are dropped. Fresh items come from the local police / news reports layer
    (crime_news), the live wire's Crime clusters near the area, and a city police open-data feed when one covers the area. With no fresh
    item the whole section is left out (None), never padded with old news.
    """
    if not sub or not _row_get(sub, "crime_brief", 0):
        return None
    if not str(sub.get("loc_label") or "").strip():
        return None
    c = c or cfg(); at = at or now(); max_h = float(c.get("crime_max_age_hours") or 24)
    try:
        import crime as _crime
        cr = _crime.brief_for(dict(sub))
    except Exception as ex:
        log(f"crime section failed: {type(ex).__name__}: {ex}"[:300], "qa")
        cr = None
    pool = list((cr or {}).get("items") or [])
    wkm = c.get("crime_wire_km"); wkm = 40.0 if wkm is None else float(wkm)
    try: pool += _wire_crime_near(sub, at, max_h, wkm) if wkm > 0 else []
    except Exception as ex: log(f"crime wire lookup skipped: {type(ex).__name__}: {ex}"[:300], "qa")
    pool += _police_feed_near(sub, at, max_h)
    hist, sent_titles = _history(sub.get("id"), at, c)   # an earlier brief's crime story is never repeated (crime rows are recorded in sent_items)
    here_ids, here_titles = _issue_story_keys(issue)   # nor a story card this same brief already carries
    hist_all = set(hist) | here_ids
    fresh, seen = [], []
    for x in fresh_crime_items(pool, at, max_h):
        if not x.get("title") or not _crime_title_ok(x["title"]): continue
        if x.get("cluster_id") and x["cluster_id"] in hist_all: continue
        nt = norm_title(x["title"])
        if any(similar(nt, y) for y in seen + list(sent_titles) + here_titles): continue
        seen.append(nt); fresh.append(x)
    dropped = len([x for x in pool if x not in fresh])
    local_n = len(fresh)
    try:
        fresh, tiers = crime_floor_fill(sub, at, c, fresh[:int(c.get("crime_max_items") or 5)], hist=hist_all, sent_titles=sent_titles, exclude_titles=here_titles)
    except Exception as ex:
        log(f"crime floor fill skipped: {type(ex).__name__}: {ex}"[:300], "qa"); tiers = {"local": local_n}
    if not fresh:
        log(f"crime section left out for {sub.get('loc_label')}: no new crime story anywhere on the wire in the last {int(c.get('crime_widen_max_hours') or 48)} h ({len(pool)} local report(s) rejected)", "qa")
        return None
    log(f"crime section for {sub.get('loc_label')}: {len(fresh)} new report(s) {tiers}, dropped {dropped} older, repeated or duplicate", "qa")
    if len(fresh) < int(c.get("crime_min_items") or 3):
        _loud(f"CRIME FLOOR: only {len(fresh)} new crime stories for {sub.get('loc_label')} (floor {int(c.get('crime_min_items') or 3)}); nothing else new qualified")
    if not cr:
        lab = str(sub.get("loc_label") or "").strip()
        cr = {"label": lab, "url": f"{c['base_url'].rstrip('/')}/wire", "lines": [], "rates": [],
              "source": "Local police and news reports"}
    ages = [a_ for a_ in (_crime_age_h(x, at) for x in fresh) if a_ is not None]
    return dict(cr, items=fresh, fresh_hours=int(max([max_h] + [a_ + 1 for a_ in ages])), tiers=tiers)

def _global_crime(issue, sub=None, at=None, c=None, hist=(), sent_titles=()):
    """Short global crime block for readers without a saved area: this issue's own Crime-category stories (real wire clusters), topped up from the
    wire's new crime stories to the floor (3, at most 5), or None. Dated by the source; never a story an earlier brief carried."""
    try:
        c = c or cfg(); at = at or issue.get("end") or now()
        # Dec 5 2026: the crime block is its own 3-5 stories from the brief's 12 h window; a card the brief already carries is never repeated in it.
        its = []
        here_ids, here_titles = _issue_story_keys(issue)
        try:
            its, tiers = crime_floor_fill(sub or {}, at, c, its, hist=set(hist) | here_ids, sent_titles=sent_titles, exclude_titles=here_titles)
        except Exception as ex:
            log(f"global crime floor fill skipped: {type(ex).__name__}: {ex}"[:300], "qa"); tiers = {}
        if len(its) < 1: return None
        ages = [a_ for a_ in (_crime_age_h(x, at) for x in its) if a_ is not None]
        return {"label": "Major stories", "global": True, "url": "https://blackout.network/wire", "lines": [], "items": its[:int(c.get("crime_max_items") or 5)],
                "rates": [], "source": "BLACKOUT.NETWORK wire", "fresh_hours": int(max([float(c.get("crime_max_age_hours") or 24)] + [a_ + 1 for a_ in ages])), "tiers": tiers}
    except Exception:
        return None

def build_issue(sub, at=None, since=None, slot="morning", conn=None, c=None):
    """Select content for one subscriber. sub: dict with id (None for previews), frequency, interests, last_sent_at, follows (cluster ids).
    Window: since the subscriber's last send, capped at max_window_hours (24 h).
    Dedupe: a story this subscriber already got (any edition or breaking alert in the last dedupe_days, or a near-duplicate title) is never
    repeated. It comes back only as an UPDATE when it is developing (rank up, or a new independent source; for followed stories any new report
    or rank change), showing only what is new since they last got it.
    Returns follow / main / updates / notable / watchlist / bluf / quiet / empty."""
    c = c or cfg(); at = at or now()
    win = timedelta(hours=float(c["max_window_hours"]))
    last = parse_t(sub.get("last_sent_at")) if sub else None
    start = since or (max(last, at - win) if last else at - win)
    rmin, smin = main_rule(c)
    try: ints = set(json.loads(sub.get("interests") or '["all"]')) if sub else {"all"}
    except Exception: ints = {"all"}
    allcats = "all" in ints or not ints
    follows = set((sub or {}).get("follows") or [])
    hist, sent_titles = _history(sub.get("id") if sub else None, at, c)
    collide = breaking_collisions(sub.get("id") if sub else None, at, c)   # breaking alert in the last 60 min wins over the brief
    s0, s1 = iso(start), iso(at)
    ed_ids = []
    try:
        k = db(); ed_ids = [x[0] for x in k.execute("SELECT cluster_id FROM editorial WHERE added>=?", (iso(at - timedelta(hours=float(c["editorial_ttl_hours"]))),))]; k.close()
    except Exception: pass
    own = conn is None; S = conn or src(); dev = {}
    try:
        rows = S.execute("""SELECT * FROM clusters WHERE """ + _on_wire_sql() + """ AND rank>=? AND
              ((first_seen>=? AND first_seen<=?) OR (high_at>=? AND high_at<=?)) ORDER BY rank DESC, score DESC, eff_families DESC LIMIT 400""",
              (int(c["notable_min_rank"]), s0, s1, s0, s1)).fetchall()
        wrows = S.execute("""SELECT * FROM clusters WHERE watchlist=1 AND cluster_id NOT LIKE 'h-%' AND first_seen>=? AND first_seen<=?
              ORDER BY rank DESC, score DESC, mentions_3h DESC, first_seen DESC LIMIT 300""", (s0, s1)).fetchall()
        erows = S.execute(f"SELECT * FROM clusters WHERE cluster_id IN ({','.join('?' * len(ed_ids))})", ed_ids).fetchall() if ed_ids else []
        track = sorted(set(hist) | follows)
        trows = S.execute(f"SELECT * FROM clusters WHERE cluster_id IN ({','.join('?' * len(track))})", track).fetchall() if track else []
        rows, wrows, erows, trows = _en_rows(rows), _en_rows(wrows), _en_rows(erows), _en_rows(trows)
        ids = list({r["cluster_id"] for r in list(rows) + list(erows) + list(trows)})
        offi = {}
        if ids:
            for x in S.execute(f"SELECT cluster_id, MAX(official) o FROM alerts WHERE cluster_id IN ({','.join('?' * len(ids))}) GROUP BY cluster_id", ids):
                offi[x["cluster_id"]] = x["o"] or 0
        for r in trows:
            h0 = hist.get(r["cluster_id"])
            dev[r["cluster_id"]] = developments(S, r["cluster_id"], h0["sent_at"] if h0 else start)
    finally:
        if own: S.close()
    brk = _breaking_ids()
    follow_u, updates = [], []
    for r in trows:
        cid = r["cluster_id"]; followed = cid in follows; h0 = hist.get(cid)
        if cid in collide or not _on_brief_row(r): continue
        if not followed:
            if not h0 or r["watchlist"] or int(r["rank"] or 0) < int(c["notable_min_rank"]): continue
            if not allcats and (r["category"] or "other") not in ints: continue
        new, nf = dev.get(cid, ([], []))
        u = _update_of(r, h0, new, nf, followed, h0["sent_at"] if h0 else start, c)
        if not u: continue
        it = item_of(r, "follow" if followed else "update", offi.get(cid, 0)); it["update"] = u; it["followed"] = followed
        (follow_u if followed else updates).append(it)
    keyf = lambda x: (-(x["rank"]), -(x["update"]["n_new"] if x["update"] else 0))
    follow_u = sorted(follow_u, key=keyf)[:int(c.get("max_update_items") or 5)]
    updates = sorted(updates, key=keyf)[:int(c.get("max_update_items") or 5)]
    picked_titles = [x["title_norm"] for x in follow_u + updates]; used = {x["cluster_id"] for x in follow_u + updates}
    def take(r):
        if not _on_brief_row(r): return False
        if r["cluster_id"] in hist or r["cluster_id"] in used or r["cluster_id"] in collide: return False
        if not allcats and (r["category"] or "other") not in ints and r["cluster_id"] not in follows: return False
        tn = norm_title(r["title"])
        if any(similar(tn, x) for x in sent_titles + picked_titles): return False
        picked_titles.append(tn); used.add(r["cluster_id"]); return True
    main, notable, watch, near = [], [], [], []
    if sub and sub.get("loc_lat") is not None:
        S2 = src(); n0 = iso(min(start, at - timedelta(hours=24)))   # local news looks back 24 h (dedupe still applies)
        try:
            nmin = int(c.get("near_min_rank") or 4)
            nrows = S2.execute("""SELECT * FROM clusters WHERE """ + _on_wire_sql() + """ AND rank>=? AND lat IS NOT NULL AND
                  ((first_seen>=? AND first_seen<=?) OR (high_at>=? AND high_at<=?)) ORDER BY rank DESC, score DESC LIMIT 600""", (nmin, n0, s1, n0, s1)).fetchall()
            if sub.get("loc_kind") == "country":
                nrows = list(nrows) + list(S2.execute("""SELECT * FROM clusters WHERE """ + _on_wire_sql() + """ AND rank>=? AND (location LIKE ? OR title LIKE ?) AND
                  ((first_seen>=? AND first_seen<=?) OR (high_at>=? AND high_at<=?)) LIMIT 200""", (nmin, f"%{sub['loc_label']}%", f"%{sub['loc_label']}%", n0, s1, n0, s1)))
            noff = {x["cluster_id"]: x["o"] or 0 for x in S2.execute("SELECT cluster_id, MAX(official) o FROM alerts WHERE first_seen>=? GROUP BY cluster_id", (iso(start - timedelta(days=2)),))}
        finally: S2.close()
        nrows = _en_rows(nrows)
        cand = []
        for r in nrows:
            dk = is_near(sub, r)
            if dk is None or not (int(r["eff_families"] or 0) >= 2 or noff.get(r["cluster_id"])): continue   # confirmed or official only
            cand.append((-(int(r["rank"] or 0)), dk, r))
        seen_ = set()
        for _, dk, r in sorted(cand, key=lambda x: (x[0], x[1])):
            if len(near) >= 5 or r["cluster_id"] in seen_: continue
            seen_.add(r["cluster_id"])
            if not _logged_in_window(r, start, at): continue
            if take(r):
                it = item_of(r, "near", noff.get(r["cluster_id"], 0)); it["dist_km"] = dk; near.append(it)
    for r in erows:
        if len(main) < int(c["max_main_items"]) and take(r): main.append(item_of(r, "main", offi.get(r["cluster_id"], 0), editorial=True))
    developing = []
    for r in rows:
        if not _logged_in_window(r, start, at):
            if int(r["rank"] or 0) >= int(c["notable_min_rank"]) and len(developing) < 5 and take(r):
                developing.append(item_of(r, "developing", offi.get(r["cluster_id"], 0)))
            continue
        if int(r["rank"] or 0) >= rmin and int(r["eff_families"] or 0) >= smin and len(main) < int(c["max_main_items"]) and take(r):
            main.append(item_of(r, "main", offi.get(r["cluster_id"], 0)))
    for r in rows:
        if len(notable) >= int(c["max_notable_items"]): break
        if not _logged_in_window(r, start, at): continue
        rk, ef = int(r["rank"] or 0), int(r["eff_families"] or 0)
        if r["cluster_id"] in used: continue
        ok = (ef >= 2) or (rk >= rmin and offi.get(r["cluster_id"]))   # confirmed rank 5-6, or a rank-7+ item from one official source
        if ok and take(r): notable.append(item_of(r, "notable", offi.get(r["cluster_id"], 0)))
    for r in (wrows if watchlist_enabled(c) else []):
        if len(watch) >= int(c["max_watchlist"]): break
        if take(r): watch.append(item_of(r, "watchlist"))
    politics = [x for x in main + notable if x["category"] == "political"]
    main = [x for x in main if x["category"] != "political"]; notable = [x for x in notable if x["category"] != "political"]
    for r in rows:   # more confirmed political items (rank 5+, 2+ independent sources) for the Politics & Government section
        if len(politics) >= int(c.get("max_politics_items") or 4): break
        if not _logged_in_window(r, start, at): continue
        if (r["category"] or "") == "political" and int(r["eff_families"] or 0) >= 2 and take(r):
            it = item_of(r, "politics", offi.get(r["cluster_id"], 0))
            if it["category"] == "political": politics.append(it)
    for it in politics: it["section"] = "politics"
    main.sort(key=_topic_sort_key)
    notable.sort(key=_topic_sort_key)
    politics.sort(key=_topic_sort_key)
    developing.sort(key=_topic_sort_key)
    for it in follow_u + main + updates + notable + politics:
        it["breaking"] = it["cluster_id"] in brk; it["followed"] = it["cluster_id"] in follows
    if not allcats:   # personal relevance: chosen topics first within the same rank
        main.sort(key=lambda x: (-x["rank"], x["category"] not in ints))
    quiet = not main and not notable and not updates and not follow_u and not politics and not near
    issue = {"near": near, "loc_label": (sub or {}).get("loc_label"), "main": main, "notable": notable, "watchlist": watch, "updates": updates, "follow": follow_u, "politics": politics, "developing": developing, "quiet": quiet, "start": start,
             "end": at, "slot": slot, "empty": not (main or notable or watch or updates or follow_u or politics or near), "rule": {"rank": rmin, "sources": smin}}
    issue["videos"] = videos_for(issue, c)
    issue["empty"] = issue["empty"] and not issue["videos"]
    issue["_crime_required"] = bool(sub and _row_get(sub, "crime_brief", 0))
    issue["crime"] = _subscriber_crime(sub, at=at, c=c, issue=issue)   # only when they opted in AND saved an area; never invents a default place
    if not issue["crime"] and sub and _row_get(sub, "crime_brief", 0) and not str(sub.get("loc_label") or "").strip():
        issue["crime"] = _global_crime(issue, sub, at, c, hist, sent_titles)   # Nov 28 (Matt): opted in but no ZIP -> 3-5 major crime stories from the wire, never a made-up place
    try:   # pt1754u: weather forecast + major weather alerts (local with a saved area, else US overview); None on any failure
        import newsletter_wx as _WX; issue["weather"] = _WX.for_sub(sub, c)
    except Exception as ex:
        issue["weather"] = None; log(f"weather section failed: {type(ex).__name__}: {ex}"[:300], "qa")
    try:   # Nov 28: a missing local section is never silent again (events table), only for readers who asked for it and have an area
        _who = f"subscriber #{(sub or {}).get('id')}"
        if (sub or {}).get("id") and str((sub or {}).get("loc_label") or "").strip():
            if not issue.get("weather"): log(f"weather section empty for {_who} (area saved, no forecast/alerts came back)", "qa")
            if _row_get(sub, "crime_brief", 0) and not issue.get("crime"): log(f"crime section left out for {_who} (opted in, area saved, no local report in the last {int(c.get('crime_max_age_hours') or 72)} h)", "qa")
    except Exception: pass
    try:   # pt1755u: network outage report (only for readers who opted in); None on any failure = no section
        import newsletter_net as _NET; issue["network"] = _NET.for_sub(sub, c)
    except Exception: issue["network"] = None
    issue["empty"] = False   # CoS Nov 1: the brief always goes out on schedule; a quiet one carries the matters lead (no separate "nothing confirmed" email)
    _include_noted(issue)
    _uniquify_why(issue)
    issue["bluf"] = bluf(issue)
    lead_ids = {it.get("cluster_id") for it in _story_pool(issue)[:3]}
    for sec in ("near", "main", "politics", "notable", "updates", "follow", "developing"):
        for it in issue.get(sec) or []:
            it["lead"] = it.get("cluster_id") in lead_ids
    _attach_analysis(issue, at, c)
    try:
        import story_gates as SG
        SG.prune_issue(issue)
    except Exception as ex:
        log(f"story_gates prune skipped: {type(ex).__name__}: {ex}"[:300], "analysis")
    _hold_unbriefed(issue, c)
    issue["featured"] = featured_desk(at, c)   # Matt, Nov 13: desk stories (EAS test) featured near the top
    apply_rank_floor(issue, c)   # Matt t187u: no Rank 2-3 filler, including stories pulled in by the analyst notes
    try: apply_recency_floor(issue, c)   # Matt Dec 2: no multi-day-old story in a fresh Morning/Evening Brief
    except Exception as ex: log(f"recency floor skipped: {type(ex).__name__}: {ex}"[:300], "analysis")
    try: merge_same_event(issue)   # one event = one card (NL-DEDUPE-1); the QA gate re-checks (NL-DEDUPE-2)
    except Exception as ex: log(f"same-event merge skipped: {type(ex).__name__}: {ex}"[:300], "analysis")
    try: ensure_top_stories(issue, at, c, hist=set(hist), sent_titles=sent_titles, collide=set(collide), follows=follows, ints=ints)   # never an empty top section (Dec 3 2026)
    except Exception as ex: _loud(f"TOP SECTION fallback failed: {type(ex).__name__}: {ex}")
    issue.pop("_floor_pool", None)
    try: apply_recency_floor(issue, c, accumulate=True)   # the fill can never bring back an old story (source date)
    except Exception as ex: log(f"recency floor (after fill) skipped: {type(ex).__name__}: {ex}"[:300], "analysis")
    issue["bluf"] = bluf(issue)
    if issue.get("notes_lead"):
        issue["bluf"] = MATTERS + ". " + issue["notes_lead"]
    lead_ids = {it.get("cluster_id") for it in _story_pool(issue)[:3]}
    for sec in ("near", "main", "politics", "notable", "updates", "follow", "developing"):
        for it in issue.get(sec) or []:
            it["lead"] = it.get("cluster_id") in lead_ids
    sort_sections(issue)
    return issue

# ---------------------------------------------------------------- never an empty top section (Matt, Dec 3 2026 7 PM Evening Brief)
_TOP_SECTIONS = ("near", "main", "politics", "notable", "updates", "follow", "developing")

def top_is_empty(issue):
    return not (any(issue.get(sec) for sec in _TOP_SECTIONS) or issue.get("featured"))

def _loud(msg):
    """Logged to the newsletter log + events table AND stdout, so it shows in the Render service logs."""
    log(msg[:900], "qa")
    try: print(f"[newsletter] {msg}"[:1000], flush=True)
    except Exception: pass

def _desk_note_items(at, cap_h, skip):
    """{cluster_id: card} for stories whose story page carries a desk note written in the last cap_h hours (story_reports.json 'notes').
    Rank and time come from the scanner cluster when it still exists; the card text comes from the note."""
    import story_report as SR
    R = SR.reports() or {}; notes = R.get("notes")
    if not isinstance(notes, dict): return {}
    ids = {}
    for cid, n in notes.items():
        if not isinstance(n, dict) or cid in skip or " " in str(cid) or not (n.get("what_happened") or "").strip(): continue
        g = parse_t(n.get("generated_at"))
        if g and at - timedelta(hours=cap_h) <= g <= at + timedelta(minutes=10): ids[cid] = n
    if not ids: return {}
    rows = {}
    S = src()
    try:
        keys = list(ids)
        for i in range(0, len(keys), 300):
            part = keys[i:i + 300]
            for r in _en_rows(S.execute(f"SELECT * FROM clusters WHERE cluster_id IN ({','.join('?' * len(part))})", part).fetchall()): rows[r["cluster_id"]] = r
    finally: S.close()
    out = {}
    for cid, n in ids.items():
        r = rows.get(cid)
        if r is not None and (int(r["watchlist"] or 0) or not _on_brief_row(r)): continue
        it = item_of(r, "main", 0) if r is not None else _note_only_item(cid, n)
        head = (n.get("headline") or "").strip()
        if head: it["title"] = head; it["title_norm"] = norm_title(head)
        if n.get("why_it_matters"): it["why"] = n["why_it_matters"]
        if r is None: it["when"] = parse_t(n.get("generated_at"))
        out[cid] = it
    return out

def brief_story_count(issue):
    """Distinct story cards a brief carries: near, main, politics, notable, updates, follow, plus featured desk stories."""
    ids = set()
    for sec in ("near", "main", "politics", "notable", "updates", "follow"):
        for it in issue.get(sec) or []: ids.add(it.get("cluster_id") or id(it))
    for f_ in issue.get("featured") or []: ids.add(f_.get("cluster_id") or id(f_))
    return len(ids)

def brief_floor_blockers(issue, c=None):
    """Hard floor (Matt, Dec 3–5 2026): a Morning or Evening Brief never goes out with quiet filler or fewer than
    min_brief_stories (7) new stories. Returns blocker strings; empty means the issue may send (other QA still applies).
    Set min_brief_stories to 0 only in tests that pin the strict gates."""
    if (issue or {}).get("slot") not in ("morning", "evening"):
        return []
    c = c or cfg()
    need = int(c.get("min_brief_stories") if c.get("min_brief_stories") is not None else 7)
    if need <= 0:
        return []
    n = brief_story_count(issue)
    out = []
    if n < need:
        out.append(f"brief has only {n} new stories (floor is {need}); will not send a short brief or quiet filler")
    if issue.get("quiet") or n == 0:
        out.append("quiet filler: no new stories; will not send")
    # Dec 5 2026 (Matt): every brief carries 3-5 new crime stories when the reader opted in to the crime section.
    if issue.get("_crime_required"):
        cn = len((issue.get("crime") or {}).get("items") or [])
        need_c = int(c.get("crime_min_items") or 3)
        if cn < need_c:
            out.append(f"crime section has only {cn} new stories (floor is {need_c}); will not send")
    return out

def ensure_top_stories(issue, at, c=None, hist=(), sent_titles=(), collide=(), follows=(), ints=None):
    """Matt, Dec 3 2026 (t456u/t457u): 'We pulled over a thousand news stories today and you couldn't find 1?' ... 'at least 7 new ones each send'.
    Every Morning and Evening Brief carries at least min_brief_stories (7) new stories from its window. The strict gates run first (topic, rank
    floor, 36 h recency, dedupe, story-page brief). When they leave fewer than 7, the gate is relaxed in stages, best candidates first, until
    there are 7 (merging same-event cards as it goes):
      1  desk-note stories (the analyst picks, including ones the rank floor dropped), rank 4+, 36 h
      2  scanner clusters rank 4+ confirmed by 2+ families or an official source, 36 h
      3  desk notes rank 2+, 36 h
      4  scanner rank 3+ confirmed, 36 h
      5  scanner rank 2+ confirmed, 36 h
      6  window widened to 48 h: desk notes rank 2+, scanner rank 3+
      7  window widened to 72 h: desk notes rank 2+, scanner rank 2+ (any source count)
      8  last resort, 72 h: also drops the story-page-brief requirement and the reader's topic filter
      9  still short: wire stories over 7 days (rank 3+ first, then 2+, then rank 1+ in 72 h), still deduped
      10 wire sweep, 7 days, rank 1+: drops the on-brief topic filter; story_gates still blocks off-topic (gaming etc.)
    Never a repeat of anything this reader already got, never an off-brief topic (story_gates), never a Quick-brief card before stage 8.
    If the build is still short, qa_gate blocks the send (no quiet filler, no brief under 7 stories).
    Every relaxation is logged loudly (events table, newsletter log and stdout). -> [(cluster_id, rank, stage)]"""
    c = c or cfg()
    pool = issue.pop("_floor_pool", None) or {}
    need = int(c.get("min_brief_stories") if c.get("min_brief_stories") is not None else 7)
    if need <= 0 or issue.get("slot") not in ("morning", "evening") or brief_story_count(issue) >= need: return []
    strict = brief_story_count(issue)
    ready = _brief_ready_fn(c)
    stale = {cid for _, cid, _ in (issue.get("stale") or [])}
    hist = set(hist); collide = set(collide)
    picked_t = list(sent_titles); added = []
    skip_ids = lambda: hist | collide | {cid for cid, *_ in added}
    notes_order = {cid: i for i, cid in enumerate(issue.get("notes_ids") or ())}
    newcap = float(c.get("new_max_age_hours") or 24)   # Dec 5 2026 (Matt): the SOURCE's own date must be inside this, whatever the stage; no 72 h / 7 d fill
    def fresh(it, hours):
        t = _event_time(it)
        return t is None or (at - t).total_seconds() / 3600.0 <= min(hours, newcap)
    rk = lambda it: int(it["rank"]) if it.get("rank") is not None else -1
    # desk-note stories (one read, 72 h)
    desk = dict(pool)
    try:
        for cid, it in _desk_note_items(at, 72.0, hist | collide | set(desk)).items(): desk.setdefault(cid, it)
    except Exception as ex:
        _loud(f"BRIEF FALLBACK could not read the desk notes: {type(ex).__name__}: {ex}")
    # scanner clusters (one read, 72 h, rank 2+)
    scan = []
    try:
        # Every fill stage is capped at new_max_age_hours (24 h) by the SOURCE date below, so reading 7 days of the wire (the live web node sorts the
        # blackout.db + wire_hub.db union by rank, seconds per read under load) only ever fed rows that were rejected afterwards. Read newcap + 2 h.
        S = src(); s0 = iso(at - timedelta(hours=newcap + 2.0)); s1 = iso(at)
        try:
            rows = S.execute("""SELECT * FROM clusters WHERE """ + _on_wire_sql() + """ AND rank>=1 AND ((first_seen>=? AND first_seen<=?) OR (high_at>=? AND high_at<=?))
                                ORDER BY rank DESC, eff_families DESC, score DESC LIMIT 2500""", (s0, s1, s0, s1)).fetchall()
            rows = _en_rows(rows)
            offi = {}
            ids = [r["cluster_id"] for r in rows]
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                for x in S.execute(f"SELECT cluster_id, MAX(official) o FROM alerts WHERE cluster_id IN ({','.join('?' * len(part))}) GROUP BY cluster_id", part):
                    offi[x["cluster_id"]] = x["o"] or 0
        finally: S.close()
        scan = [(r, offi.get(r["cluster_id"], 0)) for r in rows]
    except Exception as ex:
        _loud(f"BRIEF FALLBACK could not read the scanner DB: {type(ex).__name__}: {ex}")
    on_brief_cache = {}
    def on_brief(r):
        k = r["cluster_id"]
        if k not in on_brief_cache:
            try: on_brief_cache[k] = bool(_on_brief_row(r))
            except Exception: on_brief_cache[k] = False
        return on_brief_cache[k]
    def stage_items(kind, min_rank, hours, confirmed, relax_interests, skip_on_brief=False):
        if kind == "desk":
            # a note whose cluster is gone from the scanner has no rank: only the widest, lowest stages may use it
            out = [it for cid, it in desk.items() if cid not in stale and ((it.get("rank") is None and min_rank <= 2 and hours >= 48) or rk(it) >= min_rank) and fresh(it, hours)]
            return sorted(out, key=lambda x: (-rk(x), notes_order.get(x.get("cluster_id"), 10 ** 6), -_when_ts(x)))
        out = []
        for r, off in scan:
            if int(r["rank"] or 0) < min_rank or r["cluster_id"] in stale: continue
            if confirmed and int(r["eff_families"] or 0) < 2 and not off: continue
            if not relax_interests and not allcats_ok(r, ints, follows): continue
            if skip_on_brief:
                try:
                    import story_gates as SG
                    item = {"cluster_id": r["cluster_id"], "title": r["title"] or "", "brief": r["brief"] or "",
                            "category": r["category"] or "", "location": r["location"] or "", "rank": int(r["rank"] or 0)}
                    if SG.selection_block_reason(item): continue
                except Exception:
                    pass
            elif not on_brief(r):
                continue
            t = parse_t(r["event_time"]) or parse_t(r["first_seen"])
            if t and (at - t).total_seconds() / 3600.0 > min(hours, newcap): continue
            if not t: continue   # an undated row cannot be shown to be new
            out.append((r, off))
        return out
    STAGES = [("1 desk notes R4+ 36h", "desk", 4, 36, False, True, False), ("2 scanner R4+ confirmed 36h", "scan", 4, 36, True, True, False),
              ("3 desk notes R2+ 36h", "desk", 2, 36, False, True, False), ("4 scanner R3+ confirmed 36h", "scan", 3, 36, True, True, False),
              ("5 scanner R2+ confirmed 36h", "scan", 2, 36, True, True, False), ("6a desk notes R2+ 48h", "desk", 2, 48, False, True, False),
              ("6b scanner R3+ 48h", "scan", 3, 48, False, True, False), ("7a desk notes R2+ 72h", "desk", 2, 72, False, True, False),
              ("7b scanner R2+ 72h", "scan", 2, 72, False, True, False),
              ("8 last resort: no story-page-brief or topic filter, 72h", "scan", 2, 72, False, False, True),
              # hard floor (Dec 5 2026): keep pulling real wire stories rather than send quiet filler or a short brief
              ("9a scanner R3+ 7d, no confirm or page brief", "scan", 3, 168, False, False, False),
              ("9b scanner R2+ 7d, no confirm or page brief", "scan", 2, 168, False, False, False),
              ("9c scanner R1+ 72h, no confirm or page brief", "scan", 1, 72, False, False, False),
              ("10 wire sweep: rank 1+ over 7d, on-brief topic filter off", "scan", 1, 168, False, False, True)]
    used_stages = []
    for name, kind, mr, hrs, conf, need_brief, last in STAGES:
        if brief_story_count(issue) >= need: break
        skip_ob = last  # only the final wire sweep drops the on-brief topic filter (story_gates still blocks off-topic)
        if last:   # also lets desk notes in without the brief test (they have one by definition) and widens the reader's topics
            cands = stage_items("desk", 2, hrs, False, True, skip_ob) + stage_items("scan", mr, hrs, False, True, skip_ob)
        else:
            cands = stage_items(kind, mr, hrs, conf, False, skip_ob)
        took = 0
        for cand in cands:
            if brief_story_count(issue) >= need: break
            if isinstance(cand, tuple): r, off = cand; cid = r["cluster_id"]
            else: cid = cand.get("cluster_id")
            if cid in skip_ids() or cid in stale and not last: continue
            it = item_of(r, "main", off) if isinstance(cand, tuple) else cand
            tn = it.get("title_norm") or norm_title(it.get("title") or "")
            if any(similar(tn, x) for x in picked_t): continue
            if _alert_expired(it.get("title"), at): continue   # an NWS warning whose end time has passed is not news in a brief
            if need_brief and ready is not None and not ready(cid): continue
            picked_t.append(tn); it["section"] = "main"; it["fallback"] = name
            issue.setdefault("main", []).append(it); added.append((cid, it.get("rank"), name)); took += 1
            try: merge_same_event(issue)   # one event = one card; a dropped duplicate does not count toward the 7
            except Exception as ex: log(f"same-event merge skipped: {type(ex).__name__}: {ex}"[:300], "analysis")
        if took: used_stages.append(f"{name}: +{took}")
    final = brief_story_count(issue)
    if not added:
        _loud(f"BRIEF HAS ONLY {final} STORIES ({issue.get('slot')} ending {iso(at)}): the strict gate gave {strict} and no candidate was left to add "
              f"(floored {len(issue.get('floored') or [])}, stale {len(stale)}, held {len(issue.get('held') or [])}).")
        return []
    issue["quiet"] = False; issue["top_fallback"] = added
    _loud(f"BRIEF RELAXED to reach {need} stories ({issue.get('slot')} ending {iso(at)}): strict gate gave {strict}, final {final}; " + "; ".join(used_stages)
          + ("" if final >= need else f". STILL BELOW {need}: nothing else qualified.")
          + " Added: " + ", ".join(f"{cid} R{r_}" for cid, r_, _ in added))
    _attach_analysis(issue, at, c)   # analyst notes and trend for the cards just added (also restores the notes lead)
    sort_sections(issue)
    return added

def allcats_ok(r, ints, follows):
    if not ints or "all" in ints: return True
    return (r["category"] or "other") in ints or r["cluster_id"] in (follows or ())

# ---------------------------------------------------------------- rank floor + strict rank order (Matt t187u, Dec 1 2026 7 PM brief)
_FLOOR_SECTIONS = ("main", "politics", "notable", "updates", "developing")

def apply_rank_floor(issue, c=None):
    """Drop every story card ranked below brief_min_rank (near: near_min_rank). Followed stories, featured desk stories and
    note-only items with no rank on file are kept. Covers stories the analyst notes pulled in (_include_noted), which used to skip
    every rank check, so Rank 2-3 items reached the 7 PM Dec 1 brief. Returns [(section, cluster_id, rank)], also on issue["floored"]."""
    c = c or cfg(); dropped = []
    floor = int(c.get("brief_min_rank") if c.get("brief_min_rank") is not None else c.get("notable_min_rank") or 5)
    nfloor = int(c.get("near_min_rank") if c.get("near_min_rank") is not None else 4)
    for sec in _FLOOR_SECTIONS + ("near",):
        f_ = nfloor if sec == "near" else floor
        kept = []
        for it in issue.get(sec) or []:
            rk = it.get("rank")
            if rk is not None and int(rk) < f_ and not it.get("followed"):
                dropped.append((sec, it.get("cluster_id"), int(rk))); issue.setdefault("_floored_items", {})[it.get("cluster_id")] = it; continue
            kept.append(it)
        if sec in issue: issue[sec] = kept
    # A thin window (fewer than min_main_items cards at the floor) may take back the strongest Rank-4 cards up to that count; Rank 2-3 never.
    bf = int(c.get("brief_backfill_rank") if c.get("brief_backfill_rank") is not None else floor)
    have = sum(len(issue.get(sec) or []) for sec in _FLOOR_SECTIONS)
    need = int(c.get("min_main_items") or 3) - have
    if need > 0 and bf < floor:
        back = sorted([(sec, cid, rk) for sec, cid, rk in dropped if sec != "near" and rk >= bf], key=lambda x: -x[2])[:need]
        if back:
            for sec, cid, rk in back:
                it = issue.setdefault("_floored_items", {}).get(cid)
                if it is not None:
                    issue.setdefault(sec, []).append(it); dropped.remove((sec, cid, rk))
            log(("rank floor backfill (thin window): " + "; ".join(f"{sec} {cid} (rank {rk})" for sec, cid, rk in back))[:600], "analysis")
    issue["_floor_pool"] = {cid: it for cid, it in (issue.pop("_floored_items", None) or {}).items()}   # ensure_top_stories may take back the strongest
    issue["floored"] = dropped
    if dropped:
        ids = {cid for _, cid, _ in dropped}
        an = issue.get("analysis")
        if isinstance(an, dict) and an.get("items"):
            an["items"] = [x for x in an["items"] if str(x.get("cluster_id") or "") not in ids]
        if issue.get("notes_ids"): issue["notes_ids"] = [x for x in issue["notes_ids"] if x not in ids]
        issue["quiet"] = not any(issue.get(sec) for sec in _HOLD_SECTIONS if sec != "watchlist")
        log(("rank floor: " + "; ".join(f"{sec} {cid} (rank {rk})" for sec, cid, rk in dropped))[:900], "analysis")
    return dropped

_RECENCY_SECTIONS = ("main", "politics", "notable", "near", "developing")

def _event_time(it):
    """The story's event time (item_of stores event_time, else first_seen, in "when"). None when unknown (note-only items)."""
    t = it.get("when")
    if isinstance(t, str): t = parse_t(t)
    return t if isinstance(t, datetime) else None

def apply_recency_floor(issue, c=None, accumulate=False):
    """Drop cards whose EVENT is older than story_max_age_hours (36 h; developing rows developing_max_age_hours, also 36 h) before the issue end.
    Followed stories, 'updates' (new information on something the reader already got) and featured desk stories are exempt; items with
    no known event time are kept. Covers stories pulled in by the analyst notes. Returns [(section, cluster_id, age_hours)], also issue["stale"]."""
    c = c or cfg(); at = issue.get("end") or now(); dropped = []
    cap = float(c.get("story_max_age_hours") or 36); dcap = float(c.get("developing_max_age_hours") or 36)
    ncap = float(c.get("new_max_age_hours") or 0)   # Dec 5 2026 (Matt): the source's own date must be new (24 h), re-ingested old items and old developing rows out
    if ncap: cap, dcap = min(cap, ncap), min(dcap, ncap)
    for sec in _RECENCY_SECTIONS:
        kept = []
        for it in issue.get(sec) or []:
            t = _event_time(it)
            age = (at - t).total_seconds() / 3600.0 if t else None
            lim = dcap if sec == "developing" else cap
            if age is not None and age > lim and not it.get("followed"):
                dropped.append((sec, it.get("cluster_id"), round(age, 1))); continue
            if sec != "updates" and not it.get("followed") and _alert_expired(it.get("title"), at):   # Dec 5 2026: a weather warning whose end time passed is not news
                dropped.append((sec, it.get("cluster_id"), round(age, 1) if age is not None else 0.0)); continue
            kept.append(it)
        if sec in issue: issue[sec] = kept
    issue["stale"] = (list(issue.get("stale") or []) + dropped) if accumulate else dropped
    if dropped:
        ids = {cid for _, cid, _ in dropped}
        an = issue.get("analysis")
        if isinstance(an, dict) and an.get("items"):
            an["items"] = [x for x in an["items"] if str(x.get("cluster_id") or "") not in ids]
        if issue.get("notes_ids"): issue["notes_ids"] = [x for x in issue["notes_ids"] if x not in ids]
        issue["quiet"] = not any(issue.get(sec) for sec in _HOLD_SECTIONS if sec != "watchlist")
        log(("recency floor: " + "; ".join(f"{sec} {cid} ({age} h old)" for sec, cid, age in dropped))[:900], "analysis")
    return dropped

def _when_ts(it):
    for k in ("when", "first_seen"):
        t = it.get(k)
        if isinstance(t, datetime): return t.timestamp()
        t = parse_t(t) if t else None
        if t: return t.timestamp()
    return 0.0

def rank_order_key(it):
    """Strict order inside a rendered section: highest rank first, then the newest report (unranked desk items last)."""
    r = it.get("rank")
    return (-(int(r) if r is not None else -1), -_when_ts(it))

def sort_sections(issue):
    """Issue sections: rank first (strict), then the existing topic tier (war/missiles ahead at equal rank), then newest."""
    for sec in ("near", "main", "politics", "notable", "updates", "follow", "developing"):
        if issue.get(sec):
            issue[sec] = sorted(issue[sec], key=lambda it: (rank_order_key(it)[0], _topic_sort_key(it)[1], -_when_ts(it)))
    return issue

_HOLD_SECTIONS = ("near", "main", "politics", "notable", "updates", "follow", "developing", "watchlist")

# ---------------------------------------------------------------- one event = one card (Matt, Nov 13 2026; standards NL-DEDUPE-1/2)
_DEDUPE_SECTIONS = ("near", "main", "politics", "follow", "updates", "notable", "developing", "watchlist")
# Matt t187u (Dec 1 2026): two Ebola-in-DR-Congo cards (Rank 7 update + Rank 4) went out in one issue because the reports were more
# than 48 h apart. Inside one issue, the same named outbreak/hazard is one story for 30 days.
ISSUE_HAZARD_WINDOW_H = 30 * 24

_DEDUPE_GAZ_MEMO = {}

def _dedupe_gazetteer(title):
    """Place(s) a headline names, for the same-event check. Memoized by title: merge_same_event runs after every story the 7-story fill adds, and each
    run used to re-infer the place of every card from the gazetteer (the live web node is CPU-bound, so that dominated the build)."""
    k = title if isinstance(title, str) else str(title)
    hit = _DEDUPE_GAZ_MEMO.get(k)
    if hit is not None: return list(hit)
    h = _place_from_headline(title, "")
    out = [h["place"]] if h and h.get("place") and h.get("precision") not in ("country", "continent", "region") else []
    if len(_DEDUPE_GAZ_MEMO) > 4000: _DEDUPE_GAZ_MEMO.clear()
    _DEDUPE_GAZ_MEMO[k] = tuple(out)
    return out

def _dedupe_probe(it, R=None):
    """The fields event_dedupe compares, for one issue item (story card, watchlist line or featured desk story)."""
    cid = it.get("cluster_id") or ""
    title = it.get("display_title") or it.get("title") or ""
    alias = (R or {}).get("alias") or {}
    sid = alias.get(cid) if isinstance(alias.get(cid), str) else None
    ppl = []
    try:
        import people as PP
        text = " ".join(str(x) for x in (title, it.get("title"), (it.get("analyst") or {}).get("what"), it.get("what")) if x)
        for p_ in PP.people_for(cid, text) or []:
            try: hit = re.search(p_.get("rx") or "~~", text)
            except re.error: hit = None
            if hit and p_.get("slug"): ppl.append(p_["slug"])
    except Exception:
        pass
    return {"cluster_id": cid or None, "story_id": sid or cid or None, "title": title, "where": "" if it.get("approx") else (it.get("where") or ""),
            "when": it.get("when"), "rank": it.get("rank"), "people": ppl}

def _issue_entries(issue):
    """[(section, item)] in priority order: featured desk stories, then the brief's own story order, then still-developing, then watchlist."""
    out, seen = [], set()
    for f_ in issue.get("featured") or []:
        if isinstance(f_, dict) and f_.get("title"): out.append(("featured", f_)); seen.add(id(f_))
    pos = {}
    for sec in _DEDUPE_SECTIONS:
        for it in issue.get(sec) or []:
            pos.setdefault(id(it), sec)
    try: pool = _story_pool(issue)
    except Exception: pool = []
    for it in pool:
        if id(it) in pos and id(it) not in seen: out.append((pos[id(it)], it)); seen.add(id(it))
    for sec in _DEDUPE_SECTIONS:
        for it in issue.get(sec) or []:
            if id(it) not in seen: out.append((sec, it)); seen.add(id(it))
    return out

def same_event_pairs(issue):
    """Every pair of issue items that describe one event: [(section_a, item_a, section_b, item_b, reason)]. QA gate input."""
    import event_dedupe as ED
    try:
        import story_report as SR
        R = SR.reports() or {}
    except Exception:
        R = {}
    ent = _issue_entries(issue); probes = [_dedupe_probe(it, R) for _, it in ent]
    idx = {id(p_): i for i, p_ in enumerate(probes)}
    return [(ent[idx[id(a)]][0], ent[idx[id(a)]][1], ent[idx[id(b)]][0], ent[idx[id(b)]][1], why)
            for a, b, why in ED.duplicates(probes, _dedupe_gazetteer, ISSUE_HAZARD_WINDOW_H)]

def merge_same_event(issue):
    """Matt, Nov 13: one event appears once per issue. Two items about the same event (same cluster/story id, same place + event type
    within 48 h, same named outbreak, shared named people + place, or near-identical headlines) are merged before layout: the
    higher-ranked one stays (featured desk stories always stay; watchlist lines lose to story cards) and the other angle is folded in
    as one "Also:" line that points readers to the kept story page. Applies to Top 3, every section and the watchlist.
    Returns [(kept_cluster_id, dropped_cluster_id, reason)], also on issue["merged"]."""
    import event_dedupe as ED
    try:
        import story_report as SR
        R = SR.reports() or {}
    except Exception:
        R = {}
    ent = _issue_entries(issue)
    probes = [_dedupe_probe(it, R) for _, it in ent]
    back = {id(p_): ent[i] for i, p_ in enumerate(probes)}
    tier = {"featured": 0, "watchlist": 2}
    prio = lambda p_: (tier.get(back[id(p_)][0], 1), 0 if back[id(p_)][0] == "featured" else -int(p_.get("rank") or 0), probes.index(p_))
    kept, folded = ED.merge(probes, _dedupe_gazetteer, prio, ISSUE_HAZARD_WINDOW_H)
    merged = []
    for kp, dp, why in folded:
        (ksec, kit), (dsec, dit) = back[id(kp)], back[id(dp)]
        if dsec == "featured": continue   # never drop a featured desk story (Hamas pin, EAS)
        issue[dsec] = [x for x in issue.get(dsec) or [] if x is not dit]
        line = clean_title(dp.get("title") or "").rstrip(" .")
        if line and dp.get("cluster_id") != kp.get("cluster_id"):
            kit.setdefault("also", [])
            if line not in [a["text"] for a in kit["also"]]:
                kit["also"].append({"text": line, "cluster_id": dp.get("cluster_id"), "reason": why})
        merged.append((kp.get("cluster_id"), dp.get("cluster_id"), why))
        log(f"same event merged: kept {kp.get('cluster_id')} dropped {dp.get('cluster_id')} ({dsec}): {why}"[:300], "analysis")
    issue["merged"] = merged
    return merged

def also_line(it):
    """One short 'Also:' sentence for angles merged into this story (merge_same_event); empty when none."""
    a = [x["text"] for x in (it.get("also") or []) if x.get("text")]
    return ("Also: " + "; ".join(a[:2]) + ".") if a else ""

def _brief_ready_fn(c=None):
    """-> callable(cluster_id) -> bool: does the story page have a desk brief (the same test _hold_unbriefed applies)?  None when
    story_reports.json is unavailable (fails open, like the hold)."""
    c = c or cfg()
    if not c.get("require_story_brief", True): return None
    try:
        import story_report as SR
        R = SR.reports() or {}
    except Exception:
        return None
    notes = R.get("notes")
    if not isinstance(notes, dict): return None
    alias = R.get("alias") or {}
    hold = {str(x) for x in (R.get("newsletter_hold") or []) if isinstance(x, str)}
    def ready(cid):
        cid = str(cid or "")
        if cid in hold: return False
        n = notes.get(cid) or notes.get(alias.get(cid) or "")
        return isinstance(n, dict) and bool((n.get("what_happened") or "").strip())
    return ready

def _hold_unbriefed(issue, c=None):
    """Matt, Nov 12: nothing goes out in the newsletter unless its story page has a full breakdown ready. Drops every story card whose
    /wire/<id> page would show the automatic "Quick brief" placeholder (no desk brief or analyst note with a what_happened in
    data/story_reports.json, by cluster id or by its alias), and every story on the desk hold list (story_reports.json newsletter_hold).
    Fails open only when story_reports.json is missing or unreadable (logged), so a missing file cannot empty every issue; the box
    pre-send gate (newsletter/qa/brief_gate.py) covers that case. Returns [(section, cluster_id, reason)]; also on issue["held"]."""
    c = c or cfg(); held = []
    issue["held"] = held
    if not c.get("require_story_brief", True): return held
    try:
        import story_report as SR
        R = SR.reports() or {}
    except Exception as ex:
        log(f"brief hold skipped (story_report unavailable): {type(ex).__name__}: {ex}"[:300], "analysis"); return held
    notes = R.get("notes")
    if not isinstance(notes, dict):
        log("brief hold skipped: data/story_reports.json missing or unreadable", "analysis"); return held
    alias = R.get("alias") or {}
    hold = {str(x) for x in (R.get("newsletter_hold") or []) if isinstance(x, str)}
    def ready(cid):
        n = notes.get(cid) or notes.get(alias.get(cid) or "")
        return isinstance(n, dict) and bool((n.get("what_happened") or "").strip())
    for sec in _HOLD_SECTIONS:
        kept = []
        for it in issue.get(sec) or []:
            cid = str((it or {}).get("cluster_id") or "")
            why = "desk hold list" if cid in hold else (None if cid and ready(cid) else "no brief on its story page yet")
            if why: held.append((sec, cid, why))
            else: kept.append(it)
        if sec in issue: issue[sec] = kept
    if held:
        ids = {cid for _, cid, _ in held}
        an = issue.get("analysis")
        if isinstance(an, dict) and an.get("items"):
            an["items"] = [x for x in an["items"] if str(x.get("cluster_id") or "") not in ids]
        issue["quiet"] = not any(issue.get(sec) for sec in _HOLD_SECTIONS if sec != "watchlist")
        log(("brief hold: " + "; ".join(f"{sec} {cid} ({why})" for sec, cid, why in held))[:900], "analysis")
    return held

_BRK_HELD = {"ids": None, "held": [], "at": None}

def _breaking_brief_hold(cands, c=None):
    """Matt, Nov 13 (same rule as the newsletter's require_story_brief, _hold_unbriefed): a breaking alert goes out only when its story
    page already shows a full brief (a desk brief or analyst note with a what_happened in data/story_reports.json, by cluster id or by
    its alias) and the story is not on the desk hold list (story_reports.json newsletter_hold). Held stories are NOT marked as seen, so
    they alert on a later tick once the brief is live, while they are still inside breaking.fresh_hours; after that they lead the next
    brief as usual. Unlike the brief gate this fails CLOSED: with data/story_reports.json missing or unreadable, every story is held
    (there is no box pre-send gate for breaking alerts). Off with breaking.require_story_brief=false.
    cands: [(row, rule, official)]. -> (kept, held) where held = [(cluster_id, reason)]."""
    c = c or cfg(); b = c.get("breaking") or {}
    if not b.get("require_story_brief", True): return list(cands), []
    notes, alias, hold = None, {}, set()
    try:
        import story_report as SR
        R = SR.reports() or {}
        notes = R.get("notes") if isinstance(R.get("notes"), dict) else None
        alias = R.get("alias") or {}
        hold = {str(x) for x in (R.get("newsletter_hold") or []) if isinstance(x, str)}
    except Exception as ex:
        log(f"breaking brief hold: story_report unavailable ({type(ex).__name__}); holding every story"[:300], "breaking")
    kept, held = [], []
    for x in cands:
        cid = str(x[0]["cluster_id"] or "")
        if notes is None: why = "story briefs unavailable (data/story_reports.json missing or unreadable)"
        elif cid in hold: why = "desk hold list"
        else:
            n = notes.get(cid) or notes.get(alias.get(cid) or "")
            why = None if isinstance(n, dict) and (n.get("what_happened") or "").strip() else "no brief on its story page yet"
        if why: held.append((cid, why))
        else: kept.append(x)
    ids = tuple(sorted(cid for cid, _ in held))
    _BRK_HELD["held"] = [{"cluster_id": cid, "reason": why} for cid, why in held]; _BRK_HELD["at"] = iso(now())
    if held and ids != _BRK_HELD["ids"]:   # log when the held set changes, not every 45 s tick
        log(("breaking brief hold: " + "; ".join(f"{cid} ({why})" for cid, why in held))[:900], "breaking")
    _BRK_HELD["ids"] = ids
    return kept, held

def breaking_status(n=5):
    """Nov 24 (read-only, for the box-signed status): the last breaking runs and what the brief hold is holding right now, so a quiet
    breaking channel can be told apart from a broken one. No subscriber data."""
    k = db()
    try:
        runs = [dict(r) for r in k.execute("SELECT id, ts, cluster_ids, status, mode, n_targets, n_sent, note FROM breaking_runs ORDER BY id DESC LIMIT ?", (int(n),))]
        seen = {r["status"]: r["n"] for r in k.execute("SELECT status, COUNT(*) n FROM breaking_seen GROUP BY status")}
        optout = k.execute("SELECT COUNT(*) FROM subscribers WHERE status='active' AND breaking=0").fetchone()[0]
    finally: k.close()
    for r in runs: r["ts_et"] = fmt_et(parse_t(r["ts"]))
    b = cfg().get("breaking") or {}
    return {"enabled": bool(b.get("enabled", True)), "require_story_brief": bool(b.get("require_story_brief", True)), "runs": runs, "seen": seen,
            "held_now": list(_BRK_HELD.get("held") or []), "held_checked": _BRK_HELD.get("at"), "active_opted_out": optout}

def _attach_analysis(issue, at, c=None):
    """Analyst brief (what happened, analysis, trajectory, what to do). Read-only. A failure leaves the rest of the issue intact."""
    try:
        import newsletter_analysis as NA
        NA.attach(issue, P["src"], at, P["db"], (c or cfg())["base_url"])
        an = issue.get("analysis") or {}
        by = {x["cluster_id"]: x for x in (an.get("items") or [])}
        preview = (env().get("NEWSLETTER_SENDER") or "preview").strip().lower() == "preview"
        for a in an.get("items") or []:
            if not a.get("trend_from_history") and preview:
                a["trajectory"] = a.get("trajectory") or "Steady"
                a["trend_detail"] = "trend data loading"
        for sec in ("main", "follow", "updates", "politics", "near", "notable", "developing"):
            for it in issue.get(sec) or []:
                a = by.get(it.get("cluster_id"))
                if a:
                    it["analyst"] = a
                    if a.get("trajectory"): it["trajectory"] = a["trajectory"]
                    if a.get("trend_detail"): it["trend_detail"] = a["trend_detail"]
                    it["trend_from_history"] = bool(a.get("trend_from_history"))
                    if a.get("card_confidence"):
                        it["confidence"] = a["card_confidence"]
                        if a.get("card_unconfirmed") is not None: it["unconfirmed"] = a["card_unconfirmed"]
                    if not a.get("takeaway") and it.get("why"):
                        a["takeaway"] = _first_sentence(it["why"])
                if not it.get("trend_from_history") and not (it.get("analyst") or {}).get("from_note") and preview:
                    it["trajectory"] = it.get("trajectory") or "Steady"
                    it["trend_detail"] = "trend data loading"
        if issue.get("notes_lead"):
            issue["bluf"] = MATTERS + ". " + issue["notes_lead"]
    except Exception as ex:
        log(f"analysis layer skipped: {type(ex).__name__}: {ex}"[:300], "analysis")
        issue["analysis"] = None

def _analysis_html(issue, c):
    an = issue.get("analysis")
    if not an: return ""
    try:
        import newsletter_analysis as NA
        return NA.html_section(an, (c or cfg())["base_url"])
    except Exception:
        return ""

def _analysis_text(issue, c):
    an = issue.get("analysis")
    if not an: return []
    try:
        import newsletter_analysis as NA
        return NA.text_section(an, (c or cfg())["base_url"])
    except Exception:
        return []

def _short(t, n=90): return _cut(re.sub(r"^[^\w(\"'“]+", "", t or "").strip() or (t or ""), n)

# ------------------------------------------------------------------ rendering (HTML email: tables + inline CSS; plain-text alternative)
# Brand: Signal (t324/t326u). Spec: /workspace/brand_concepts/A/README.md. Dark is the default (inline styles); a light variant is applied by the
# @media (prefers-color-scheme: light) block in <head> where the client supports it (Apple Mail, iOS Mail, Outlook for Mac). Clients that strip
# <style> (Gmail, Outlook.com) get the dark design. The logo is a hosted PNG (email clients do not load web fonts reliably); every text style has a
# web-safe fallback stack. All text is left-aligned. Masthead = BN tile + small domain + tagline (t333u).
# apple_v1 (Nov 3 2026): the email mirrors the minimal site (review/design/apple_style_v1/STYLE_GUIDE.md): text wordmark only, big clean
# headline, quiet rounded cards with no borders, yellow pill buttons, red only for rank 7+. Dark stays the inline default; light via @media.
PAL = {"bg": "#0B0C0F", "surf": "#16181C", "surf2": "#121418", "line": "#2A2D33", "tx": "#F5F5F7", "mu": "#A1A1A6", "ac": "#F5F5F7", "ink": "#0B0C0F",
       "band": "#1B2933", "meta": "#C4CDD2",
       "sev": ("#F5F5F7", "#AEAEB2", "#C8102E"), "empty": "#2A2D33", "body": "#D2D2D7", "fill": "#AEAEB2", "red": "#C8102E", "onred": "#FFFFFF"}
PAL_LIGHT = {"bg": "#F5F5F7", "surf": "#FFFFFF", "surf2": "#FBFBFD", "line": "#D2D2D7", "tx": "#1D1D1F", "mu": "#6E6E73", "ac": "#1D1D1F", "ink": "#0B0D10",
             "sev": ("#1D1D1F", "#6E6E73", "#C8102E"), "empty": "#D2D2D7", "body": "#424245", "fill": "#8E8E93", "red": "#C8102E", "onred": "#FFFFFF"}
FB = "Inter,Arial,Helvetica,sans-serif"
FH = "Inter,Arial,Helvetica,sans-serif"
FACE = FB
LOGO_ALT = "BLACKOUT.NETWORK"
def logo_url(theme="dark", c=None):
    """Hosted white B mark (Matt, Nov 25 2026). New filename busts mail-client image caches. Served by social.py /social/thumb/."""
    return f'{(c or cfg())["base_url"].rstrip("/")}/social/thumb/white_b_168.png'
def _logo_html(c, size=48):
    """Masthead / footer mark: the BLACKOUT text wordmark only (no tile image), like the site's top bar. size>=44: masthead; smaller: footer
    lockup with BLACKOUT.NETWORK and the tagline."""
    if size >= 44:
        try:
            import newsletter_art as ART
            mark = ART.img(ART.logo_src(), "BN BLACKOUT.NETWORK", 48, 48)
        except Exception:
            mark = ""
        return (f'{mark}<div class="bnt" style="font:600 17px/1.2 {FH};letter-spacing:2.4px;color:{PAL["tx"]};margin-top:8px">BLACKOUT</div>'
                f'<div class="bnm" style="font:400 13px/1.4 {FB};color:{PAL["mu"]};margin-top:2px">{E(TAGLINE)}</div>')
    return (f'<div class="bnt" style="font:600 12px/1.4 {FH};letter-spacing:1.6px;color:{PAL["tx"]}">BLACKOUT.NETWORK</div>'
            f'<div class="bnm" style="font:400 12px/1.5 {FB};color:{PAL["mu"]};margin-top:2px">{E(TAGLINE)}</div>')
# Dark only. A light-mode client must not repaint the brief white. The same colours are repeated inside
# prefers-color-scheme: light with !important so Apple Mail and the preview browser stay on the dark plates.
_DARK_LOCK = (
    ":root{color-scheme:dark only;supported-color-schemes:dark}"
    f"body,.bnb{{background:{PAL['bg']}!important;color:{PAL['tx']}!important}}"
    f".bns,.bncard{{background:{PAL['surf']}!important;color:{PAL['tx']}!important}}"
    f".bns2{{background:{PAL['surf2']}!important;color:{PAL['tx']}!important}}"
    f".bnt,.tg{{color:{PAL['tx']}!important}}.bnm{{color:{PAL['mu']}!important}}.bnx{{color:{PAL['body']}!important}}"
    f".bnr,.ta{{color:{PAL['ac']}!important}}"
    "@media (prefers-color-scheme: light){"
    f"body,.bnb{{background:{PAL['bg']}!important;color:{PAL['tx']}!important}}"
    f".bns,.bncard{{background:{PAL['surf']}!important;color:{PAL['tx']}!important}}"
    f".bns2{{background:{PAL['surf2']}!important;color:{PAL['tx']}!important}}"
    f".bnt,.tg{{color:{PAL['tx']}!important}}.bnm{{color:{PAL['mu']}!important}}.bnx{{color:{PAL['body']}!important}}"
    f".bnr,.ta{{color:{PAL['ac']}!important}}"
    "}"
    "a[x-apple-data-detectors]{color:inherit!important;text-decoration:none!important}"
    "@media only screen and (max-width:480px){.bnh1{font-size:28px!important;line-height:32px!important}.bnpad{padding-left:16px!important;padding-right:16px!important}}"
    "@media only screen and (min-width:481px){.bnpad{padding-left:24px!important;padding-right:24px!important}}")
def _head(title):
    return ('<!DOCTYPE html><html lang="en" xmlns="http://www.w3.org/1999/xhtml"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="x-apple-disable-message-reformatting"><meta name="color-scheme" content="dark"><meta name="supported-color-schemes" content="dark">'
            f'<title>{E(title)}</title><style>{_DARK_LOCK}</style></head>')

def sev_band(r):
    r = max(0, min(10, int(r or 0)))
    return 0 if r <= 3 else (1 if r <= 6 else 2)
RANK_COLORS = [PAL["red"] if i >= 7 else PAL["fill"] for i in range(11)]   # kept for callers: grey below rank 7, red for rank 7+ (site rule; no yellow, pt1754u)
_SEVCLS = ("sg", "sa", "sr"); _SEVTXT = ("tg", "ta", "tr")
def rank_color(r): return RANK_COLORS[max(0, min(10, int(r or 0)))]
def slot_label(slot): return {"morning": "Morning", "evening": "Evening", "breaking": "Breaking"}.get(slot, "Special")
def _cut(s, n): return s if len(s) <= n else s[:n - 3].rsplit(" ", 1)[0] + "…"

def meter_html(rank, big=False, rank_from=None):
    """Signal Rank Meter: 10 segments filled to the rank (segment colour by its own band), always followed by the numeral (e.g. 7/10)."""
    rk = max(0, min(10, int(rank or 0))); w, hgt, fs = (9, 16, 24) if big else (7, 12, 17)
    cells = "".join(
        f'<td class="{"sf" if i <= rk else "se"}" width="{w}" height="{hgt}" style="width:{w}px;height:{hgt}px;padding:0;font-size:0;line-height:0;'
        f'border-radius:3px;background:{(PAL["red"] if rk >= 7 else PAL["fill"]) if i <= rk else PAL["empty"]}">&nbsp;</td><td width="2" style="width:2px;padding:0;font-size:0;line-height:0">&nbsp;</td>'
        for i in range(1, 11))
    chg = ""
    if rank_from is not None and rank_from != rk:
        chg = f'<span class="bnm" style="font:700 12px {FH};color:{PAL["mu"]};letter-spacing:.3px">&nbsp;{"▲" if rk > rank_from else "▼"} from {int(rank_from)}</span>'
    return ('<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="border-collapse:separate"><tr>' + cells +
            f'<td style="padding:0 0 0 8px;white-space:nowrap;vertical-align:middle"><span class="bnt" style="font:600 {fs}px/1 {FH};color:{PAL["tx"]}">{rk}</span>'
            f'<span class="bnm" style="font:700 {round(fs * .62)}px/1 {FH};color:{PAL["mu"]}">/10</span>{chg}</td></tr></table>')

def _shown_stories(issue):
    """The order the cards are numbered in. Story 1 is the first of these."""
    out = []
    for sec in ("near", "main", "politics", "notable", "updates", "follow"):
        out.extend(issue.get(sec) or [])
    if out: return out
    leads = [it for it in (issue.get("developing") or []) if it.get("lead")]
    return leads or list(issue.get("developing") or []) or list(issue.get("watchlist") or [])

def _notes_top_shown(issue):
    """When a fresh notes file is on the issue, the first listed story that is actually in this brief."""
    order = issue.get("notes_ids") or ()
    if not order:
        return None
    have = {}
    for it in _shown_stories(issue):
        cid = it.get("cluster_id")
        if cid and cid not in have:
            have[cid] = it
    for cid in order:
        if cid in have:
            return have[cid]
    return None

def subject_for(issue):
    """Names story 1 using its analyst-note headline when there is one.

    When a fresh notes file exists, the subject uses the first notes-file story
    that is actually in this issue, not whichever card sorted first by rank or section.
    """
    d = issue["end"].astimezone(ET).strftime("%b %-d"); lab = slot_label(issue["slot"])
    shown = _shown_stories(issue)
    try:   # Nov 13 4:39 PM ET (FAA ground stop): a featured desk story with newsletter.order < 0 leads the subject too
        fl = next((f_ for f_ in issue.get("featured") or [] if isinstance(f_, dict) and f_.get("lead") and f_.get("title")), None)
    except Exception:
        fl = None
    if not shown:
        return f"{lab} Brief, {d}: " + (_subject_title(str(fl["title"]), 72) if fl else MATTERS)
    lead = _notes_top_shown(issue) or shown[0]
    title = _subject_title(str(fl["title"]), 72) if fl else _subject_title(card_headline(lead), 72)
    extra = len(_story_pool(issue)) - 1
    return f"{lab} Brief, {d}: {title}" + (f" + {extra} more" if extra else "")

def follow_links(row, cid, c=None):
    """One-click, no-login Follow / Unfollow links for one story (signed, purpose-bound, bound to the address). Previews without a
    subscriber point at the story page's follow section instead."""
    c = c or cfg(); base = c["base_url"].rstrip("/")
    if not row or not _row_get(row, "id"): return {"follow": f"{base}/wire/{cid}#follow", "unfollow": None}
    ttl = int(c["link_ttl_days"]) * 86400; x = h(row["email"], 12)
    return {"follow": f"{base}/newsletter/follow?token={make_token('follow', int(row['id']), ttl, x=x, c=cid)}",
            "unfollow": f"{base}/newsletter/unfollow?token={make_token('unfollow', int(row['id']), ttl, x=x, c=cid)}"}

# Status chips (BREAKING / UPDATE / UNCONFIRMED) and the kicker line under the meter.
def _pill(txt):   # rank 7+ / breaking only: red pill, white text (AA in both themes)
    return (f'<span style="display:inline-block;background:{PAL["red"]};color:{PAL["onred"]};border-radius:999px;padding:2px 9px;'
            f'font:600 11px/1.4 {FH};letter-spacing:.8px">{E(txt)}</span>')
def _chip(txt, kind):
    if kind == "red": return _pill(txt)
    return f'<span class="ta" style="font:600 11px/1.4 {FH};letter-spacing:.8px;color:{PAL["sev"][1]}">{E(txt)}</span>'
def _badge(txt, bg, fg="#ffffff", bd=None):   # legacy helper kept for compatibility (not used by the Signal layout)
    return f'<span style="display:inline-block;border-radius:4px;font:600 11px/1.4 {FH};letter-spacing:.5px;padding:2px 7px;margin:0 4px 4px 0;background:{bg};color:{fg};border:1px solid {bd or bg}">{E(txt)}</span>'
def _kicker(it):
    sep = f'<span class="bnm" style="color:{PAL["mu"]}"> · </span>'
    tier = (it.get("tier") or "").upper()
    parts = ([_pill(tier) if int(it.get("rank") or 0) >= 7 else f'<span class="bnt" style="color:{PAL["tx"]}">{E(tier)}</span>'] if tier else [])
    parts.append(f'<span class="bnm" style="color:{PAL["mu"]}">{E((it.get("category") or "other").upper())}</span>')
    if it.get("breaking"): parts.append(_chip("BREAKING", "red"))
    if it.get("update"): parts.append(_chip("UPDATE", "amber"))
    if it.get("editorial") or it.get("section") == "watchlist": parts.append(_chip("UNCONFIRMED", "amber"))
    return f'<div style="font:600 11px/1.5 {FH};letter-spacing:1px;margin:8px 0 4px 0">{sep.join(parts)}</div>'
def _rank_badge(it):
    u = it.get("update") or {}
    return meter_html(it["rank"], rank_from=u.get("rank_from"))

_L = f"color:{PAL['tx']};text-decoration:underline"
_BTN = (f"display:inline-block;background:{PAL['fill']};color:{PAL['ink']};font:700 16px/20px {FACE};text-decoration:none;"
        f"border-radius:999px;padding:12px 18px;margin:16px 8px 0 0;border:1px solid {PAL['fill']}")
_BTN2 = (f"display:inline-block;background:{PAL['surf']};color:{PAL['tx']};font:700 16px/20px {FACE};text-decoration:none;"
         f"border-radius:999px;padding:12px 18px;margin:16px 8px 0 0;border:1px solid {PAL['line']}")
def _btn(label, url, primary=True):
    return f'<a href="{E(url)}" class="{"bnp" if primary else "bng"}" style="{_BTN if primary else _BTN2}">{label}</a>'

def _where(it):
    w = it.get("where") or ""
    if not w: return "Location not reported"
    if it.get("approx") and "approximate" not in w.lower(): w += " (approximate)"
    if it.get("lat") is not None and it.get("lon") is not None and not it.get("approx"):
        try: w += f" ({float(it['lat']):.2f}, {float(it['lon']):.2f})"
        except (TypeError, ValueError): pass
    return w

def _follow_html(it, links, c):
    fl = follow_links(links.get("_row"), it["cluster_id"], c)
    if it.get("followed") and fl["unfollow"]:
        return (f'<span class="tg" style="display:inline-block;margin:10px 8px 0 0;font:700 13px {FH};color:{PAL["sev"][0]}">Following</span> '
                f'<a href="{E(fl["unfollow"])}" class="bnm" style="font:400 13px {FB};color:{PAL["mu"]}">Unfollow</a>')
    return _btn("Follow this story", fl["follow"], primary=False)

_P = f'class="bnx" style="margin:0 0 8px 0;font:400 15px/1.55 {FB};color:{PAL["body"]}"'
def _lbl(t): return f'<b class="bnt" style="font:600 11px {FH};letter-spacing:1px;color:{PAL["tx"]}">{t}</b>'
_ROWTD = f'class="bnl" style="padding:20px;border-top:1px solid {PAL["line"]}"'   # legacy row (kept for callers)
_CARD_O = ('<tr><td class="bnpad" bgcolor="' + PAL["bg"] + f'" style="padding:6px 20px;background:{PAL["bg"]}"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{PAL["surf"]}" '
           f'style="border-collapse:separate;table-layout:fixed;background:{PAL["surf"]}"><tr><td class="bns bncard" bgcolor="{PAL["surf"]}" style="padding:24px 22px;background:{PAL["surf"]};border-radius:18px;color:{PAL["tx"]};word-break:break-word;overflow-wrap:anywhere">')
_CARD_C = '</td></tr></table></td></tr>'

_NLF = {"t": 0, "d": {}}
def _nl_figures():
    if time.time() - _NLF["t"] > 600:
        try: _NLF["d"] = json.load(open(os.path.join(BASE, "static", "social", "nl_figures.json")))
        except Exception: _NLF["d"] = {}
        _NLF["t"] = time.time()
    return _NLF["d"]
_NLI = {"t": 0, "d": {}}
def _nl_images():
    if time.time() - _NLI["t"] > 300:
        try: _NLI["d"] = json.load(open(os.path.join(BASE, "static", "social", "nl_images.json")))
        except Exception: _NLI["d"] = {}
        _NLI["t"] = time.time()
    return _NLI["d"]
def _visuals_html(it, url, c):
    """t373: per-item visuals (absolute blackout.network URLs, alt text): locator map, headshots of named people, video thumbnail."""
    base = c["base_url"].rstrip("/"); cid = it["cluster_id"]; out = []
    loc = it.get("where") or "the event location"; ev = _nl_images().get(cid)
    _IMG = "display:block;width:100%;max-width:600px;height:auto;border:0;border-radius:12px;margin:0 0 4px 0"
    _CR = f'margin:0 0 10px 0;font:400 11px/1.4 {FB};color:{PAL["mu"]}'
    if ev and os.path.exists(os.path.join(BASE, "static", "social", ev["file"])):
        out.append(f'<a href="{E(url)}"><img src="{base}/social/thumb/{E(ev["file"])}" width="600" alt="{E(ev["credit"].split(" (")[0])}: {E(loc)}" style="{_IMG}"></a>'
                   f'<p class="bnm" style="{_CR}">Image: <a href="{E(ev["source"])}" class="bnm" style="color:{PAL["mu"]}">{E(ev["credit"])}</a></p>')
    elif os.path.exists(os.path.join(BASE, "static", "social", f"nl_{cid}.jpg")):
        out.append(f'<a href="{E(url)}"><img src="{base}/social/thumb/nl_{E(cid)}.jpg" width="600" alt="Map showing {E(loc)}" style="{_IMG}"></a>'
                   f'<p class="bnm" style="{_CR}">Map imagery: NASA GIBS Blue Marble (public domain)</p>')
    else:
        cat = re.sub("[^a-z]", "", (it.get("category") or "other").lower())
        cat = cat if os.path.exists(os.path.join(BASE, "static", "social", f"nlc_{cat}.jpg")) else "other"
        pass   # apple_v1: no generic category placeholder image (old tile art); real photos and locator maps only
    text = f"{it.get('title') or ''} {it.get('brief') or ''} {it.get('what') or ''}"
    def _hit(v):
        try: return re.search(v.get("rx") or re.escape(v["name"]), text) or v["name"] in text
        except re.error: return v["name"] in text
    faces = [(k, v) for k, v in _nl_figures().items() if _hit(v)][:4]
    if faces:
        out.append('<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 10px 0"><tr>' + "".join(
            f'<td style="padding:0 10px 0 0;vertical-align:top;text-align:center;font:400 11px/1.3 {FB};color:{PAL["mu"]}">'
            f'<a href="{base}/#figures"><img src="{base}/social/thumb/nlf_{E(k)}.jpg" width="56" height="56" alt="{E(v["name"])}" style="display:block;width:56px;height:56px;border-radius:28px;border:0;margin:0 auto 4px auto"></a>{E(v["name"].split()[-1])}</td>'
            for k, v in faces) + '</tr></table>')
    vid = next((s_ for s_ in load_stories() if cid in (s_.get("cluster_ids") or []) and s_.get("youtube_id")), None)
    if vid:
        yt = f'https://www.youtube.com/shorts/{vid["youtube_id"]}'
        out.append(f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 10px 0"><tr><td style="padding:0 10px 0 0">'
                   f'<a href="{E(yt)}"><img src="https://i.ytimg.com/vi/{E(vid["youtube_id"])}/mqdefault.jpg" width="160" alt="Watch the video: {E(it.get("title") or "")}" style="display:block;width:160px;height:auto;border:0;border-radius:12px"></a></td>'
                   f'<td style="font:700 14px/1.4 {FH}"><a href="{E(yt)}" class="bnt" style="{_L}">Watch the video</a></td></tr></table>')
    return "".join(out)

_KIND_LABEL = {
    "missile": "Missile", "conflict": "Conflict", "quake": "Earthquake", "storm": "Storm", "flood": "Flood",
    "fire": "Fire", "outbreak": "Outbreak", "grid": "Power and grid", "cyber": "Cyber", "space": "Space weather",
    "politics": "Politics", "financial": "Economy", "rights": "Rights", "surveillance": "Surveillance",
    "protest": "Unrest", "border": "Border", "place": "Place", "other": "Report",
    "nuclear": "Nuclear", "terror": "Terror",
}

def _story_open():
    return (f'<tr><td class="bnpad" bgcolor="{PAL["bg"]}" style="padding:12px 16px;background:{PAL["bg"]}">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{PAL["surf"]}" '
            f'style="background:{PAL["surf"]}"><tr><td bgcolor="{PAL["surf"]}" style="padding:0;background:{PAL["surf"]}">')

def _story_body():
    return (f'</td></tr><tr><td class="bncard" bgcolor="{PAL["surf"]}" style="padding:12px 16px 16px 16px;background:{PAL["surf"]};'
            f'color:{PAL["tx"]};word-break:break-word;overflow-wrap:anywhere">')

def _one_line(s, n=36):
    s = re.sub(r"\s+", " ", s or "").strip()
    if len(s) <= n: return s
    cut = s[:n + 1].rsplit(" ", 1)[0].rstrip(" .,;:-")
    return (cut or s[:n].rstrip()) + "…"

def _band_when(d):
    if not d: return ""
    l = d.astimezone(ET)
    return l.strftime("%b %-d, %-I:%M %p ") + (l.tzname() or "ET")

def _band_html(it):
    """Compact band: a bold symbol on a category-tinted panel, facts in a grid beside it."""
    kind, mark, rail, trend = "other", "", PAL["ac"], ""
    try:
        import newsletter_art as ART
        kind = ART.event_kind(it.get("title"), it.get("category"))
        mark = ART.img(ART.symbol_src(kind), "", 72, 72)
        rail = ART.mark_hex(kind)
        traj = it.get("trajectory") or (it.get("analyst") or {}).get("trajectory") or "Steady"
        trend = ART.trend_lozenge_html(traj, inline=True)
    except Exception:
        pass
    label = _KIND_LABEL.get(kind) or (it.get("category") or "Report")
    if it.get("rank") is None:
        sev_html = ""
    else:
        rk = int(it.get("rank") or 0)
        tier_name = it.get("tier") or tier(rk)[0]
        sev = PAL["red"] if rk >= 7 else PAL["tx"]
        sev_html = f'<div style="font:700 14px/19px {FACE};color:{sev};margin-top:4px">Rank {rk}/10 · {E(tier_name)}</div>'
    flags = []
    if it.get("breaking"): flags.append("Breaking")
    if it.get("update"): flags.append("Update")
    if it.get("editorial") or it.get("section") == "watchlist": flags.append("Unconfirmed")
    flag = (" · " + " · ".join(flags)) if flags else ""
    place = (it.get("where") or "").strip()
    if place and it.get("approx") and "approx" not in place.lower(): place += " (approx.)"
    bits = [b for b in (place, _band_when(it.get("when"))) if b]
    joined = " · ".join(bits)
    if len(joined) > 38 and len(bits) == 2:   # t1134: place and time on two lines instead of cutting the time to "6:19 PM…"
        meta_html = "".join(f'<div style="font:400 14px/19px {FACE};color:{PAL["meta"]};margin-top:{6 if i == 0 else 0}px;white-space:nowrap">{E(_one_line(b, 38))}</div>' for i, b in enumerate(bits))
    else:
        meta_html = (f'<div style="font:400 14px/19px {FACE};color:{PAL["meta"]};margin-top:6px;white-space:nowrap">{E(_one_line(joined, 38))}</div>' if bits else "")
    band, panel = "#121826", "#121826"
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{band}" style="background:{band}"><tr>'
            f'<td width="2" bgcolor="{rail}" style="width:2px;background:{rail};font-size:0;line-height:0">&nbsp;</td>'
            f'<td width="102" valign="middle" align="center" bgcolor="{panel}" style="width:102px;background:{panel};padding:18px 12px;border-radius:0 16px 16px 0">{mark}</td>'
            f'<td valign="middle" bgcolor="{band}" style="padding:16px 12px;background:{band};font-family:{FACE}">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>'
            f'<td valign="middle" style="font:700 16px/20px {FACE};color:{PAL["tx"]}">{E(label)}{E(flag)}</td>'
            f'<td valign="middle" align="right" style="text-align:right;white-space:nowrap">{trend}</td></tr></table>'
            f'{sev_html}{meta_html}</td></tr></table>')

def _item_html(it, links, c):
    url = wire_url(it["cluster_id"], c=c); u = it.get("update")
    conf_cls, conf_col = ("ta", PAL["sev"][1]) if it["unconfirmed"] else ("tg", PAL["sev"][0])
    num = f'{it["map_n"]}. ' if it.get("map_n") else ""
    try:
        import newsletter_analysis as NA
        block = NA.card_fragment(it.get("analyst"))
    except Exception:
        block = ""
    H = [_story_open() + _band_html(it) + _story_body()
         + f'<div style="margin:0"><a href="{E(url)}" class="bnt bnh1" style="font:700 24px/29px {FACE};color:{PAL["tx"]};text-decoration:none">{num}{E(card_headline(it))}</a></div>']
    H.append(_visuals_html(it, url, c))
    if u:
        bits = []
        if u["rank_from"] is not None and u["rank_from"] != u["rank_to"]:
            bits.append(f"Rank {'raised' if u['up'] else 'lowered'} {u['rank_from']} → {u['rank_to']}.")
        if u["n_new"]:
            bits.append(f"{u['n_new']} new report{'s' if u['n_new'] != 1 else ''}" + (f", {len(u['new_fams'])} from new independent source{'s' if len(u['new_fams']) != 1 else ''} ({', '.join(u['new_fams'][:4])})" if u["new_fams"] else "") + ".")
        H.append(f'<p {_P}><b class="ta" style="font:600 11px {FH};letter-spacing:1px;color:{PAL["sev"][1]}">WHAT\'S NEW</b> '
                 f'<span class="bnm" style="color:{PAL["mu"]}">since {E(fmt_et(u["since"]))}:</span> {E(" ".join(bits) or "Updated.")}</p>')
        if u["reports"]:
            H.append('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 8px 0">' + "".join(
                f'<tr><td class="bnx bga" style="padding:3px 0 3px 10px;border-left:2px solid {PAL["sev"][1]};font:400 14px/1.45 {FB};color:{PAL["body"]}">'
                f'<span class="bnm" style="color:{PAL["mu"]}">{E(fmt_et(x["when"], with_date=False))} · {E(x["source"])}{" · official" if x["official"] else ""}:</span> {E(x["title"])}</td></tr>'
                for x in u["reports"]) + '</table>')
        H.append(f'<div style="margin-top:16px">{block}</div>' if block else f'<p style="margin:16px 0;font:400 17px/26px {FACE};color:{PAL["body"]}">{_lbl("WHY IT MATTERS")} {E(it["why"])}</p>')
        H.append(f'<div>{_btn("Story timeline", u["timeline"])}{_follow_html(it, links, c)}</div>' + _CARD_C)
        return "".join(H)
    if it.get("what") and not block:
        H.append(f'<p style="margin:8px 0 0 0;font:400 17px/26px {FACE};color:{PAL["body"]}">{E(it["what"])}</p>')
    H.append(f'<div style="margin-top:16px">{block}</div>' if block else (f'<p style="margin:16px 0 0 0;font:400 17px/26px {FACE};color:{PAL["body"]}">{_lbl("WHY IT MATTERS")} {E(it["why"])}</p>'
                       f'<p style="margin:16px 0 0 0;font:400 17px/26px {FACE};color:{PAL["body"]}">{_lbl("CONFIDENCE")} <span class="{conf_cls}" style="color:{conf_col}">{E(it["confidence"])}</span>.</p>'))
    H.append(f'<div>{_btn("Full story &amp; sources", url)}{_follow_html(it, links, c)}</div>' + _CARD_C)
    return "".join(H)

# Issue footer: distinct buttons. Inline styles only (email clients strip <style>).
BTN_PRIMARY = _BTN
BTN_SECONDARY = _BTN2
def footer_buttons_html(links):
    cat = links.get("categories") or links.get("manage"); srcs = links.get("sources") or links.get("site")
    return (f'<tr><td class="bnl" style="padding:16px 20px 4px 20px;border-top:1px solid {PAL["line"]}">'
            f'{_btn("Manage my subscription categories", cat)}{_btn("Find new sources", srcs, primary=False)}</td></tr>'
            f'<tr><td align="left" style="padding:14px 20px 22px 20px;text-align:left;font:400 12px/1.5 {FB}">'
            + (f'<a href="{E(links["stop_tracking"])}" class="bnm" style="color:{PAL["mu"]};text-decoration:underline">Stop tracking my opens and clicks</a>'
               f'<span class="bnm" style="color:{PAL["mu"]}"> · </span>' if links.get("stop_tracking") else "")
            + f'<a href="{E(links["unsubscribe"])}" class="bnm" style="color:{PAL["mu"]};text-decoration:underline">Unsubscribe</a>'
            f'<span class="bnm" style="color:{PAL["mu"]}"> (one click, no login)</span>'
            + (f' · <a href="{E(links["breaking_off"])}" class="bnm" style="color:{PAL["mu"]};text-decoration:underline">Stop breaking alerts (keep briefs)</a>' if links.get("breaking_off") else "")
            + '</td></tr>')
def footer_buttons_text(links):
    return [f"Manage my subscription categories: {links.get('categories') or links.get('manage')}",
            f"Find new sources: {links.get('sources') or links.get('site')}", "",
            *([f"Stop tracking my opens and clicks: {links['stop_tracking']}"] if links.get("stop_tracking") else []),
            f"Unsubscribe (one click): {links['unsubscribe']}"] + ([f"Stop breaking alerts, keep briefs: {links['breaking_off']}"] if links.get("breaking_off") else [])

def _addr(c):
    a = (c.get("mailing_address") or "").strip()
    return a, (E(a) if a else (f'<span class="ta" style="color:{PAL["sev"][1]}">Postal address: [PENDING] (CAN-SPAM requires a physical postal address in every issue; '
                                'live issue sending stays locked until it is set)</span>'))

def _sevbar():
    """apple_v1: no colour strip (the site has none); kept as a no-op for callers."""
    return ""

_UTM_SKIP = re.compile(r"/newsletter/(unsubscribe|manage|breaking_off|stop_tracking|confirm|follow|unfollow|sources)\b|[?&]token=")
_UTM_SITE = re.compile(r"https?://(www\.)?blackout\.network(/|$)")
# Dec 1 2026 (Matt t2213u): GA4 campaign names. Renderers pass "<kind>-<YYYY-MM-DD>"; GA4 gets one stable name per mail type.
_CAMP = {"morning": "morning_brief", "evening": "evening_brief", "brief": "daily_brief", "breaking": "breaking_alert",
         "trending": "trending_alert", "crime": "crime_alert", "crime_alert": "crime_alert"}
def utm_campaign(campaign):
    k = re.split(r"[-_](?=\d{4}-\d{2}-\d{2}$)", str(campaign or "").strip().lower())[0]
    return _CAMP.get(k) or (re.sub(r"[^a-z0-9_]+", "_", k).strip("_")[:40] or "newsletter")
def utm_content(u):
    """Section or story id for utm_content: /wire/<id> -> story_<id>, /story/<slug> -> story_<slug>, /#wire -> wire, /scoring -> scoring."""
    pr = urllib.parse.urlsplit(u); segs = [x for x in pr.path.split("/") if x]
    if len(segs) >= 2 and segs[0] in ("wire", "story"): v = "story_" + segs[1]
    elif segs: v = segs[0]
    else: v = (pr.fragment.split("/")[0].split("=")[0] if pr.fragment else "") or "home"
    return re.sub(r"[^a-z0-9_-]+", "_", v.lower()).strip("_")[:80] or "home"
def _utm_url(u, campaign):
    if not _UTM_SITE.match(u) or _UTM_SKIP.search(u): return u
    pr = urllib.parse.urlsplit(u); q = urllib.parse.parse_qsl(pr.query, keep_blank_values=True)
    src = next((v for k, v in q if k == "utm_source"), None)
    if src is not None and src != "newsletter": return u     # e.g. the forward-to-a-friend signup link keeps its own tags
    q = [(k, v) for k, v in q if not k.lower().startswith("utm_")]
    q += [("utm_source", "newsletter"), ("utm_medium", "email"), ("utm_campaign", utm_campaign(campaign)), ("utm_content", utm_content(u))]
    return urllib.parse.urlunsplit((pr.scheme, pr.netloc, pr.path, urllib.parse.urlencode(q, quote_via=urllib.parse.quote), pr.fragment))
def utm_tag(html_, text, campaign):
    """UTM-tag every link back to blackout.network (never token links: unsubscribe/manage/confirm/follow stay clean).
    GA4 reads them from page_location: utm_source=newsletter, utm_medium=email, utm_campaign=morning_brief|evening_brief|breaking_alert|
    trending_alert|crime_alert, utm_content=<section or story id>. build_mime strips them again for subscribers without tracking_ok()."""
    h_ = re.sub(r'href="(https?://[^"]+)"', lambda m: 'href="' + _utm_url(html.unescape(m.group(1)), campaign).replace("&", "&amp;") + '"', html_)
    t_ = re.sub(r"https?://(?:www\.)?blackout\.network[^\s)]*", lambda m: _utm_url(m.group(0), campaign), text)
    return h_, t_
def _utm_strip_url(u):
    if not _UTM_SITE.match(u) or "utm_" not in u: return u
    pr = urllib.parse.urlsplit(u); q = urllib.parse.parse_qsl(pr.query, keep_blank_values=True)
    if dict(q).get("utm_source") not in ("newsletter", None): return u
    q = [(k, v) for k, v in q if not k.lower().startswith("utm_")]
    return urllib.parse.urlunsplit((pr.scheme, pr.netloc, pr.path, urllib.parse.urlencode(q, quote_via=urllib.parse.quote), pr.fragment))
def utm_strip(html_, text):
    """No newsletter UTM tags for subscribers without tracking_ok() (EEA/UK/CH without opt-in, unknown country, stop-tracking)."""
    h_ = re.sub(r'href="(https?://[^"]+)"', lambda m: 'href="' + _utm_strip_url(html.unescape(m.group(1))).replace("&", "&amp;") + '"', html_)
    t_ = re.sub(r"https?://(?:www\.)?blackout\.network[^\s)]*", lambda m: _utm_strip_url(m.group(0)), text)
    return h_, t_
FORWARD_URL = "https://blackout.network/newsletter?utm_source=email&utm_medium=forward"
def _follow_bar():
    b = lambda lab, u: (f'<a href="{u}" class="bnt" style="display:inline-block;margin:0 8px 8px 0;padding:12px 16px;border:1px solid {PAL["line"]};'
                        f'border-radius:999px;font:700 16px/20px {FACE};color:{PAL["tx"]};text-decoration:underline">{lab}</a>')
    return (f'<tr><td class="bnl bnpad" style="padding:4px 20px 14px 20px;text-align:left">'
            + b("Follow on X @BlkoutNtw", "https://x.com/BlkoutNtw") + b("YouTube @blkoutntw", "https://www.youtube.com/@blkoutntw") + '</td></tr>')
def _shell(title, pre, head_html, body_rows, links, c, why_line):
    """One column, fluid to 600px. Outlook gets a fixed 600px wrapper. Phones use the full width."""
    addr, addr_html = _addr(c); mu = PAL["mu"]
    return (_head(title) + f'<body bgcolor="{PAL["bg"]}" class="bnb" style="margin:0;padding:0;background:{PAL["bg"]};color:{PAL["tx"]};-webkit-text-size-adjust:100%">'
            f'<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:{PAL["bg"]}">{E(pre)}&#847;&zwnj;&nbsp;&#847;&zwnj;&nbsp;&#847;&zwnj;&nbsp;</div>'
            f'<table role="presentation" class="bnb" bgcolor="{PAL["bg"]}" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{PAL["bg"]}"><tr><td bgcolor="{PAL["bg"]}" align="center" style="padding:0;background:{PAL["bg"]}">'
            '<!--[if mso]><table role="presentation" width="600" align="center" cellpadding="0" cellspacing="0" border="0"><tr><td><![endif]-->'
            f'<table role="presentation" class="bnb" bgcolor="{PAL["bg"]}" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:600px;background:{PAL["bg"]};'
            f'font-family:{FACE};color:{PAL["tx"]};text-align:left">'
            + _sevbar() + head_html + "".join(body_rows) + _follow_bar() +
            f'<tr><td bgcolor="{PAL["bg"]}" style="padding:32px 16px 0 16px;background:{PAL["bg"]};font-size:0;line-height:0">&nbsp;</td></tr>'
            f'<tr><td class="bnl bnpad" bgcolor="{PAL["bg"]}" style="padding:22px 20px 8px 20px;background:{PAL["bg"]};border-top:1px solid {PAL["line"]};text-align:left">{_logo_html(c, 32)}</td></tr>'
            f'<tr><td class="bnm" bgcolor="{PAL["bg"]}" style="padding:8px 20px 4px 20px;background:{PAL["bg"]};font:400 12px/1.6 {FB};color:{mu};text-align:left">'
            f'<p style="margin:0 0 8px 0">Every story links to its page on {BRAND}, where you can open each original source. '
            f'<a href="{E(links["scoring"])}" class="bnt" style="{_L}">How we score</a> · <a href="{E(links["site"])}" class="bnt" style="{_L}">Open the live dashboard</a></p>'
            f'<p style="margin:0 0 8px 0">{E(why_line)}</p>'
            f'<p style="margin:0 0 8px 0"><a href="https://blackout.network" class="bnt" style="{_L}">BLACKOUT.NETWORK</a> for more. Follow us on '
            f'<a href="https://www.youtube.com/@blkoutntw" class="bnt" style="{_L}">YouTube</a> and <a href="https://x.com/BlkoutNtw" class="bnt" style="{_L}">X</a>. '
            f'Get the free newsletter at <a href="https://blackout.network/newsletter" class="bnt" style="{_L}">blackout.network</a>.</p>'
            f'<p style="margin:0 0 8px 0">Know someone who should get this? <a href="{FORWARD_URL}" class="bnt" style="{_L}">Forward to a friend: blackout.network/newsletter</a></p>'
            f'<p style="margin:0">{BRAND} · {addr_html}</p></td></tr>'
            + footer_buttons_html(links) + '</table>'
            '<!--[if mso]></td></tr></table><![endif]-->'
            '</td></tr></table></body></html>')

def _head_html(kicker, kcol, line2, rng):
    """Compact wordmark, edition, and a gold rule. About 90px before the lead."""
    kicker_html = _pill(kicker) if kicker.upper().startswith("BREAKING") else E(kicker)
    return (f'<tr><td class="bnpad" bgcolor="{PAL["bg"]}" style="padding:16px 16px 12px 16px;background:{PAL["bg"]};text-align:left;font-family:{FACE}">'
            f'<div style="font:700 26px/29px {FACE};color:{PAL["tx"]}">BLACKOUT.NETWORK</div>'
            f'<div style="font:700 14px/19px {FACE};color:{PAL["ac"]};margin-top:4px">{kicker_html} · {E(line2)}</div>'
            f'<div style="font:400 14px/19px {FACE};color:{PAL["mu"]};margin-top:2px">{E(TAGLINE)} {E(rng)}</div>'
            f'<div style="height:2px;background:{PAL["ac"]};margin-top:12px;font-size:0;line-height:2px">&nbsp;</div></td></tr>')

_SECCOL = {"#e6e9ee": ("bnt", PAL["tx"]), "green": ("bnt", PAL["tx"]), "amber": ("bnt", PAL["tx"]), "red": ("bnt", PAL["tx"])}
def _sec_html(title, sub_, col="#e6e9ee"):
    """Section row: the same navy panel as a story, smaller, beside a live heading."""
    try:
        import newsletter_art as ART
        mark = ART.section_mark_html(ART.section_kind(title), f"Section {title}")
    except Exception:
        mark = ""
    sub = f'<div style="font:400 14px/19px {FACE};color:{PAL["meta"]};margin-top:2px">{E(sub_)}</div>' if sub_ else ""
    return (f'<tr><td class="bnpad" bgcolor="{PAL["bg"]}" style="padding:24px 16px 8px 16px;background:{PAL["bg"]};text-align:left">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>'
            f'{mark}'
            f'<td valign="middle" style="padding:0 0 0 10px;font:700 20px/25px {FACE};color:{PAL["tx"]}">{E(title)}{sub}</td>'
            f'</tr></table></td></tr>')

def _number_map(issue):
    n = 1
    for sec in ("near", "main", "politics", "notable", "updates", "follow"):
        for it in issue.get(sec) or []:
            it["map_n"] = n; n += 1

def _map_html(issue):
    pts = []
    for sec in ("near", "main", "politics", "notable", "updates", "follow"):
        for it in issue.get(sec) or []:
            if it.get("lat") is None or it.get("lon") is None or not it.get("map_n"): continue
            pts.append({"lon": it["lon"], "lat": it["lat"], "n": it["map_n"], "category": it.get("category"), "rank": it.get("rank")})
    if not pts: return ""
    try:
        import newsletter_art as ART
        src = ART.data_uri(ART.story_map(pts))
    except Exception:
        return ""
    return ('<tr><td class="bnpad" style="padding:8px 20px 12px 20px">'
            + ART.img(src, "Story map", 560, 280)
            + f'<div class="bnm" style="font:400 12px/1.4 {FB};color:{PAL["mu"]};margin-top:6px">Where these stories name a place. Numbers match the stories. Inferred places are marked approximate.</div></td></tr>')

def _category_chart_html(issue):
    counts = {}
    for sec in ("near", "main", "politics", "notable", "updates", "follow"):
        for it in issue.get(sec) or []:
            cat = it.get("category") or "other"
            counts[cat] = counts.get(cat, 0) + 1
    if not counts: return ""
    try:
        import newsletter_art as ART
        raw = ART.category_bars(counts)
        if not raw: return ""
        return '<tr><td class="bnpad" style="padding:4px 20px 12px 20px">' + ART.img(ART.data_uri(raw), "Category chart", 560, 28 + 22 * min(6, len(counts))) + '</td></tr>'
    except Exception:
        return ""

def _bluf_html(txt, label="HERE'S WHAT MATTERS"):
    return (f'<tr><td class="bnpad" style="padding:0 20px 8px 20px"><div class="bns bnt" style="background:{PAL["surf"]};border-radius:18px;'
            f'padding:20px 22px;font:400 17px/1.5 {FB};color:{PAL["tx"]}"><div class="bnr" style="font:600 12px/1.4 {FH};letter-spacing:1.2px;color:{PAL["ac"]};margin:0 0 6px 0">{label}</div>{E(txt)}</div></td></tr>')

def _featured_html(f_):
    """One featured desk story card (Matt, Nov 13). Green kicker, headline linking to its /wire story page, one-line text, link."""
    kick = E(f_["kicker"].upper()) + ((" · " + E(f_["tag"].upper())) if f_.get("tag") else "")
    return (f'<tr><td class="bnpad" bgcolor="{PAL["bg"]}" style="padding:0 20px 8px 20px;background:{PAL["bg"]}">'
            f'<div class="bns" style="background:{PAL["surf"]};border-radius:18px;padding:20px 22px;color:{PAL["tx"]};border-left:4px solid #22C55E">'
            f'<div class="bnr" style="font:600 12px/1.4 {FH};letter-spacing:1.2px;color:#22C55E;margin:0 0 6px 0">{kick}</div>'
            f'<a href="{E(f_["url"])}" class="bnt bnh1" style="font:700 22px/28px {FACE};color:{PAL["tx"]};text-decoration:none">{E(f_["title"])}</a>'
            + (f'<p class="bnt" style="margin:10px 0 0 0;font:400 17px/26px {FACE};color:{PAL["tx"]}">{E(f_["text"])}</p>' if f_.get("text") else "")
            + f'<p style="margin:12px 0 0 0;font:700 15px/1.4 {FH}"><a href="{E(f_["url"])}" class="bnt" style="{_L}">{E(f_["link_text"])}</a></p>'
            '</div></td></tr>')

def _matters_html(issue):
    if issue.get("notes_lead"):
        bits = [f'<p class="bnt" style="margin:12px 0 0 0;font:400 17px/26px {FACE};color:{PAL["tx"]}">{E(issue["notes_lead"])}</p>']
        return (f'<tr><td class="bnpad" bgcolor="{PAL["bg"]}" style="padding:0 20px 8px 20px;background:{PAL["bg"]}">'
                f'<div class="bns" style="background:{PAL["surf"]};border-radius:18px;padding:20px 22px;color:{PAL["tx"]}">'
                f'<div class="bnt bnh1" style="font:700 28px/32px {FACE};color:{PAL["tx"]}">{MATTERS}</div>{"".join(bits)}</div></td></tr>')
    bits = []
    for i, it in enumerate(_story_pool(issue)[:3], 1):
        why = _why_line(it)
        bits.append(f'<p class="bnt" style="margin:12px 0 0 0;font:400 17px/26px {FACE};color:{PAL["tx"]}"><b style="font-weight:700">{i}. {E(card_headline(it))}</b>'
                    + (f' — {E(why)}' if why else "") + "</p>")
    return (f'<tr><td class="bnpad" bgcolor="{PAL["bg"]}" style="padding:0 20px 8px 20px;background:{PAL["bg"]}">'
            f'<div class="bns" style="background:{PAL["surf"]};border-radius:18px;padding:20px 22px;color:{PAL["tx"]}">'
            f'<div class="bnt bnh1" style="font:700 28px/32px {FACE};color:{PAL["tx"]}">{MATTERS}</div>{"".join(bits)}</div></td></tr>')

def window_str(a, b):
    hrs = (b - a).total_seconds() / 3600
    return f"Data window: {fmt_et(a)} – {fmt_et(b, a.astimezone(ET).date() != b.astimezone(ET).date())} ({hrs:.0f} h)"

def _text_item(it, n):
    u = it.get("update"); T = []
    if it.get("rank") is None:
        tags = ["NOTED", it["category"]]
    else:
        tags = [f"RANK {it['rank']}/10 {(it.get('tier') or '').upper()}", it["category"]]
    tags += (["BREAKING"] if it.get("breaking") else []) + (["UPDATE"] if u else []) + \
           (["UNCONFIRMED"] if it["editorial"] or it["section"] == "watchlist" else [])
    T.append(f"{n}. [{' · '.join(tags)}] {card_headline(it)}")
    if u:
        bits = []
        if u["rank_from"] is not None and u["rank_from"] != u["rank_to"]: bits.append(f"Rank {u['rank_from']} -> {u['rank_to']}.")
        if u["n_new"]: bits.append(f"{u['n_new']} new report(s)" + (f", new independent sources: {', '.join(u['new_fams'][:4])}" if u["new_fams"] else "") + ".")
        T.append(f"   WHAT'S NEW since {fmt_et(u['since'])}: {' '.join(bits) or 'Updated.'}")
        for x in u["reports"]: T.append(f"   - {fmt_et(x['when'], with_date=False)} · {x['source']}: {x['title']}")
    else:
        if it.get("what"): T.append(f"   BRIEF: {it['what']}")
        if it.get("where") or it.get("when"):
            T.append(f"   WHERE: {_where(it)} · WHEN: {when_str(it['when'])}")
    a_ = it.get("analyst") or {}
    if a_:
        if a_.get("what"):
            T.append(f"   WHAT HAPPENED: {a_.get('what')}")
        if a_.get("analysis"):
            T.append(f"   {a_.get('analysis')}")
        traj = (a_.get("trajectory") or "").strip()
        outl = (a_.get("outlook") or "").strip()
        if traj or outl:
            T.append(f"   TRAJECTORY: {traj}{('. ' + outl) if outl else '.'}")
        conf = (a_.get("confidence") or "").strip()
        cline = (a_.get("confidence_line") or "").strip()
        if conf or cline:
            T.append(f"   CONFIDENCE: {conf}{('. ' + cline) if cline else '.'}")
        for act in a_.get("actions") or []:
            if act.get("action"):
                T.append(f"   WHAT TO DO: {act.get('action')} Guide: {act.get('name')} {act.get('url')}")
    else:
        T.append(f"   WHY IT MATTERS: {it['why']}")
        T.append(f"   CONFIDENCE: {it['confidence']}.")
    return T

def render(issue, links, c=None):
    """-> (subject, html, text). links: dict with unsubscribe, manage, scoring, site (+ _row: the subscriber row, for Follow links).
    Layout v2 (newsletter_v2.py, Nov 13 2026) by default; BN_NL_V2=0 or config "template": "v1" restores this layout; any v2 error falls back to this layout."""
    c = c or cfg()
    try:
        import newsletter_v4 as NV4   # layout v4 (Nov 17 2026): site design; BN_NL_V4=0 or "template": "v2" falls back to v2
        if NV4.on(c):
            return NV4.render(issue, links, c)
    except Exception as ex:
        log(f"layout v4 failed, using v2: {type(ex).__name__}: {ex}"[:300], "qa")
    try:
        import newsletter_v2 as NV2
        if NV2.on(c):
            return NV2.render(issue, links, c)
    except Exception as ex:
        log(f"layout v2 failed, using v1: {type(ex).__name__}: {ex}"[:300], "qa")
    subj = subject_for(issue); rr = issue["rule"]
    rng = window_str(issue["start"], issue["end"]); addr, _ = _addr(c)
    lab = slot_label(issue["slot"]); day = issue["end"].astimezone(ET).strftime("%A, %B %-d, %Y")
    if issue.get("label"): day = issue["label"]
    B = []; a = B.append
    _number_map(issue)
    a(_matters_html(issue))
    for f_ in issue.get("featured") or []: a(_featured_html(f_))
    a(_map_html(issue))
    a(_category_chart_html(issue))
    _an = _analysis_html(issue, c)
    if _an: a(_an)
    _tv = next((v for v in (issue.get("videos") or []) if v.get("youtube_id")), None)
    if _tv:
        a(f'<tr><td class="bnl" style="padding:0 20px 12px 20px;font:700 15px/1.4 {FH}"><a href="https://www.youtube.com/shorts/{E(_tv["youtube_id"])}" class="bnt" style="{_L}">Watch today\'s top story</a></td></tr>')
    if issue.get("near"):
        a(_sec_html(f"Near you — {issue.get('loc_label') or 'your area'}", "Confirmed or official reports within about 300 km of your area (or anywhere in it, for a country), highest rank first.", "green"))
        for it in issue["near"]: a(_item_html(it, links, c))
    if issue.get("crime"):
        cr = issue["crime"]
        a(_sec_html(f"Crime near you — {cr['label']}", f"Official statistics and recent police reports. Source: {cr['source']}."))
        a(f'<tr><td style="padding:4px 20px 6px 20px;font:400 15px/1.55 {FB};color:{PAL["body"]}">' + "".join(f'<p style="margin:0 0 8px 0">{E(x)}</p>' for x in cr["lines"])
          + f'<p style="margin:4px 0 12px 0"><a href="{E(cr["url"])}" class="bnt" style="{_L}">Map and full numbers for {E(cr["label"])}</a></p></td></tr>')
    if issue.get("follow"):
        a(_sec_html("Stories you follow", "Updates on stories you chose to follow: only what is new since your last brief.", "green"))
        for it in issue["follow"]: a(_item_html(it, links, c))
    if issue["main"]:
        a(_sec_html("Top threats", "New since your last brief, highest rank first."))
        for it in issue["main"]: a(_item_html(it, links, c))
    if issue.get("politics"):
        a(_sec_html("Politics & Government", "Government actions, emergency declarations, sanctions and political crises, confirmed by 2+ independent sources."))
        for it in issue["politics"]: a(_item_html(it, links, c))
    vids = issue.get("videos") or []
    if vids:
        a(_sec_html("Watch: new on BLACKOUT.NETWORK", "Our latest video reports. Each one has a full written report with every source on its BLACKOUT.NETWORK page."))
        for s_ in vids: a(_video_html(s_, c, issue["slot"]))
    if issue.get("developing"):
        a(_sec_html("Still developing", "Logged before this brief's window. Shown so they are not mistaken for new leads."))
        for it in issue["developing"]:
            if it.get("lead"):
                a(_item_html(it, links, c))
            else:
                a(f'<tr><td class="bnpad" bgcolor="{PAL["bg"]}" style="padding:4px 20px 8px 20px;background:{PAL["bg"]};font:400 15px/1.5 {FB};color:{PAL["body"]}">'
                  f'R{int(it.get("rank") or 0)} <a href="{E(wire_url(it["cluster_id"], c=c))}" class="bnt" style="color:{PAL["tx"]};text-decoration:underline">{E(_cut(it["title"], 140))}</a>'
                  f' · first logged {E(fmt_et(it.get("first_seen")))}</td></tr>')
    if issue.get("updates"):
        a(_sec_html("Developing stories", "Stories from earlier briefs with new independent sources or a higher rank. Only what changed is shown.", "amber"))
        for it in issue["updates"]: a(_item_html(it, links, c))
    if issue["notable"]:
        a(_sec_html("Also notable", f"Below the top-threats bar: confirmed rank 5–6 items, or a rank-{rr['rank']}+ item from a single official source."))
        for it in issue["notable"]: a(_item_html(it, links, c))
    if issue["watchlist"]:
        a(_sec_html("Watchlist: unconfirmed", "Low-confidence, single-source reports. Not yet confirmed. Shown so you can watch for confirmation.", "amber"))
        for it in issue["watchlist"]:
            rk = int(it.get("rank") or 0)
            a(f'<tr><td class="bnl" style="padding:12px 20px;border-top:1px solid {PAL["line"]};font:400 14px/1.5 {FB}">'
              f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%"><tr>'
              f'<td width="34" valign="top" class="{_SEVTXT[sev_band(rk)]}" style="width:34px;font:600 20px/1.1 {FH};color:{rank_color(rk)}">{rk}</td>'
              f'<td valign="top"><a href="{E(wire_url(it["cluster_id"], c=c))}" class="bnt" style="font:700 15px/1.35 {FH};color:{PAL["tx"]};text-decoration:none">{E(_cut(it["title"], 180))}</a>'
              f'<div style="font:600 11px/1.6 {FH};letter-spacing:1px;margin-top:3px">{_chip("UNCONFIRMED", "amber")}'
              f'<span class="bnm" style="color:{PAL["mu"]}"> · {E((it["category"] or "").upper())} · {E(fmt_et(it["first_seen"]).upper())}</span></div></td></tr></table></td></tr>')
    pre = issue["bluf"]
    why = f"You get this because you confirmed a subscription to the {BRAND} newsletter. Change how often it arrives, or turn off breaking alerts, under Manage."
    html_ = _shell(subj, pre, _head_html(f"{lab.upper()} BRIEF", PAL["ac"], day, rng), B, links, c, why)
    T = [share_text(issue), "", day, rng, ""]
    for f_ in issue.get("featured") or []:
        T += [f"{f_['kicker'].upper()}" + (f" · {f_['tag'].upper()}" if f_.get("tag") else ""), f_["title"]] + ([f_["text"]] if f_.get("text") else []) + [f"{f_['link_text']}: {f_['url']}", ""]
    T.extend(_analysis_text(issue, c))
    def tsec(title, items):
        T.extend([title.upper(), "=" * len(title)])
        for i, it in enumerate(items, 1):
            T.extend(_text_item(it, i))
            T.append(f"   {'Story timeline' if it.get('update') else 'Full story & sources'}: {(it['update'] or {}).get('timeline') or wire_url(it['cluster_id'], c=c)}")
            fl = follow_links(links.get("_row"), it["cluster_id"], c)
            T.append(f"   Unfollow: {fl['unfollow']}" if it.get("followed") and fl["unfollow"] else f"   Follow this story: {fl['follow']}")
            T.append("")
    if issue.get("near"): tsec(f"Near you — {issue.get('loc_label') or 'your area'}", issue["near"])
    if issue.get("crime"):
        cr = issue["crime"]; T += [f"CRIME WORLDWIDE — {cr['label'].upper()}" if cr.get("global") else f"CRIME NEAR YOU — {cr['label'].upper()}"]
        its = []
        for x in (cr.get("items") or []):
            if not x.get("title"): continue
            url = x.get("url") or (wire_url(x["cluster_id"], c=c) if x.get("cluster_id") else "")
            if url: its.append((x, url))
        if its:
            for x, url in its[:5]:
                T += [f"- {x['title']} ({str(x.get('date') or '')[:10]}, {x.get('source') or ''})", f"  {url}"]
        else:
            T += [cr.get("empty_line") or "No reported incidents in the last 48 hours from local police and news sources."]
        T += cr["lines"][:3] + [f"{'Crime map' if cr.get('global') else 'Map and full numbers'}: {cr['url']}", ""]
    if issue.get("follow"): tsec("Stories you follow", issue["follow"])
    if issue["main"]: tsec("Top threats", issue["main"])
    if issue.get("politics"): tsec("Politics & Government", issue["politics"])
    if vids:
        T.extend(["WATCH: NEW ON BLACKOUT.NETWORK", "=" * 30])
        for s_ in vids: T.extend(_video_text(s_, c, issue["slot"]))
    if issue.get("developing"):
        T += ["STILL DEVELOPING (logged before this window)", ""]
        for it in issue["developing"]:
            T.append(f"- R{int(it.get('rank') or 0)} {it['title']} (first logged {fmt_et(it.get('first_seen'))}) {wire_url(it['cluster_id'], c=c)}")
        T.append("")
    if issue.get("updates"): tsec("Developing stories", issue["updates"])
    if issue["notable"]: tsec("Also notable", issue["notable"])
    if issue["watchlist"]:
        T += ["WATCHLIST: UNCONFIRMED (single-source, not yet confirmed)", "=" * 30]
        for it in issue["watchlist"]:
            T.append(f"- UNCONFIRMED · {_cut(it['title'], 180)} ({it['category']}, {fmt_et(it['first_seen'])}) {wire_url(it['cluster_id'], c=c)}")
        T.append("")
    T += [f"Forward to a friend: {FORWARD_URL}", END_LINE, "https://blackout.network · YouTube: https://www.youtube.com/@blkoutntw · X: https://x.com/BlkoutNtw", ""]
    T += ["--", f"How we score: {links['scoring']}", f"Dashboard: {links['site']}", why,
          f"{BRAND} · {TAGLINE}", f"{addr or 'Postal address: [PENDING] (required by CAN-SPAM before live sending)'}", ""]
    T += footer_buttons_text(links)
    html_, txt_ = utm_tag(html_, "\n".join(T), f"{issue.get('slot') or 'brief'}-{issue['end'].astimezone(ET).strftime('%Y-%m-%d')}")
    return subj, html_, txt_


# ------------------------------------------------------------------ breaking / emergency alerts
# Trigger (documented in NEWSLETTER.md, "Breaking alerts"). A main-Wire story (not watchlist) that first appeared, or reached its high
# rank, in the last breaking.fresh_hours (6 h) qualifies when ANY rule holds:
#   B1  rank 9-10 (Critical / Catastrophic: nuclear use, WHO PHEIC or pandemic, G5 storm) with an official source or 2+ independent families
#   B2  rank 8 (Severe) with 3+ independent source families AND (an official source OR a major-event pattern below)
#   B3  rank 7+ with 2+ independent source families AND a war-outbreak / novel-pathogen / nuclear pattern (WAR_PATHOGEN_RX)
# Rate limits: at most one alert email every min_gap_hours (3 h) and max_per_day (3) per rolling 24 h; up to max_items (3) stories per
# email. A story alerts once; it can alert again only if it later escalates into rank 9+. Stories held back by the rate limit are not
# re-sent as a separate alert: they lead the next scheduled brief, tagged BREAKING.
WAR_PATHOGEN_RX = re.compile(
    r"declar\w* (of )?war|war (has )?(breaks?|broke|broken) out|outbreak of war|full[- ]scale (war|invasion|offensive|attack)|invasion of|invades?\b|invaded\b|"
    r"troops (cross|crossed|enter|entered|pour)|ground (offensive|invasion)|nuclear (strike|attack|detonation|war|exchange|test)|"
    r"novel (virus|pathogen|coronavirus|influenza|flu|strain|disease)|new (virus|pathogen|strain|variant) (detected|identified|discovered|emerges?)|"
    r"unknown (disease|illness|pathogen|virus)|mystery (illness|disease|virus)|human[- ]to[- ]human|pandemic|\bPHEIC\b|"
    r"public health emergency of international concern", re.I)
MAJOR_RX = re.compile(WAR_PATHOGEN_RX.pattern + r"|ballistic missiles?|missile (strike|attack)s?|air ?strikes? (on|against|hit)|"
                      r"tsunami warning|martial law|\bcoup\b|assassinat|state of war|mass casualt|\bM ?[89]\.\d|magnitude [89]", re.I)
def breaking_rule(r, official):
    rk, ef = int(r["rank"] or 0), int(r["eff_families"] or 0)
    text = f"{r['title'] or ''} {r['brief'] or ''}"
    if ef < 2: return None                 # t373: never single-source / unconfirmed
    if rk >= 9: return "B1"
    if rk >= 7: return "B2"
    return None
BREAKING_RULES = {"B1": "rank 9-10 confirmed by 2+ independent sources",
                  "B2": "rank 7+ confirmed by 2+ independent sources",
                  "T1": "one of our posts is trending (engagement well above our recent baseline)"}

def load_trending():
    """social_trending.json (written by the box engagement check, pushed via sync): [{id, title, url, platform, metric, value, baseline, at}]."""
    try: return json.load(open(os.path.join(BASE, "social_trending.json"))).get("items") or []
    except Exception: return []

def trend_ok(t, S=None): return trend_check(t, S)[0]
def trend_check(t, S=None):
    """-> (ok, cluster_id or None, reason). CoS Nov 1 guard: a trending alert may never carry a watchlist or unconfirmed story. A trend is about one of our own posts; if it is
    linked to stories (its own cluster_id / cluster_ids, or a social_stories.json entry with the same YouTube id or URL), every linked
    cluster must be in blackout.db, on the main feed (watchlist=0) and confirmed (eff_families >= 2, the item_of() bar). Unknown -> refused."""
    ids = set(t.get("cluster_ids") or []) | ({t["cluster_id"]} if t.get("cluster_id") else set())
    key = {str(t.get("id") or ""), str(t.get("url") or "")} - {""}
    for st in load_stories():
        if key & {str(st.get("youtube_id") or ""), str(st.get("youtube_url") or ""), str(st.get("url") or "")} - {""}: ids |= set(st.get("cluster_ids") or [])
    if not ids: return True, None, ""
    own = S is None; S = S or src()
    try:
        rows = {r["cluster_id"]: r for r in S.execute(f"SELECT cluster_id, watchlist, eff_families FROM clusters WHERE cluster_id IN ({','.join('?' * len(ids))})", sorted(ids))}
    except Exception as ex: return False, ",".join(sorted(ids)), f"story lookup failed ({type(ex).__name__})"
    finally:
        if own: S.close()
    for i in sorted(ids):
        if i not in rows: return False, i, "story not found in blackout.db"
        if rows[i]["watchlist"]: return False, i, "story is on the watchlist"
        if int(rows[i]["eff_families"] or 0) < 2: return False, i, f"story is unconfirmed ({int(rows[i]['eff_families'] or 0)} independent sources)"
    return True, None, ""

def breaking_candidates(at=None, c=None, S=None):
    """-> [(row, rule, official)] fresh stories meeting the trigger, strongest first."""
    c = c or cfg(); at = at or now(); b = c.get("breaking") or {}
    cut = iso(at - timedelta(hours=float(b.get("fresh_hours", 6)))); s1 = iso(at)
    own = S is None; S = S or src()
    try:
        rows = S.execute("""SELECT * FROM clusters WHERE """ + _on_wire_sql() + """ AND rank>=7 AND ((first_seen>=? AND first_seen<=?) OR (high_at>=? AND high_at<=?))
                            ORDER BY rank DESC, eff_families DESC, score DESC LIMIT 100""", (cut, s1, cut, s1)).fetchall()
        offi = {}
        if rows:
            ids = [r["cluster_id"] for r in rows]
            for x in S.execute(f"SELECT cluster_id, MAX(official) o FROM alerts WHERE cluster_id IN ({','.join('?' * len(ids))}) GROUP BY cluster_id", ids):
                offi[x["cluster_id"]] = x["o"] or 0
    finally:
        if own: S.close()
    rows = _en_rows(rows)
    out = []
    for r in rows:
        rule = breaking_rule(r, offi.get(r["cluster_id"], 0))
        if rule: out.append((r, rule, offi.get(r["cluster_id"], 0)))
    return out

def _trend_row(t):
    return (f'<tr><td class="bnl" style="padding:16px 20px;border-top:1px solid {PAL["line"]};font:400 15px/1.55 {FB};color:{PAL["tx"]}">'
            f'<p style="margin:0 0 6px 0;font:600 12px/1.4 {FH};letter-spacing:.08em;color:{PAL["ac"]}">TRENDING ON {BRAND}</p>'
            f'<p style="margin:0 0 10px 0;font:700 18px/1.3 {FH}">{E(t.get("title") or "")}</p>'
            f'<p class="bnm" style="margin:0 0 12px 0;color:{PAL["mu"]};font-size:13px">{E(t.get("platform") or "")}: {E(t.get("value"))} {E(t.get("metric") or "views")}, about {E(t.get("ratio") or "")}× our recent average.</p>'
            f'{_btn("Watch it", t["url"])}</td></tr>')
def render_trending(t, links, at, c=None):
    ok, cid, why = trend_check(t)   # re-checked at build time: the story may have changed since run_breaking picked the trend
    if not ok:
        log(f"trending alert skipped: trend {t.get('id')} linked story {cid}: {why}", "breaking"); return None
    c = c or cfg(); addr, _ = _addr(c)
    subj = f"Trending on {BRAND}: {_cut(t.get('title') or '', 90)}"
    pre = f"One of our posts is taking off: {_cut(t.get('title') or '', 120)}"
    why = f"You get breaking alerts because you subscribed to the {BRAND} newsletter. Turn them off with the link below or under Manage."
    html_ = _shell(subj, pre, _head_html("TRENDING", PAL["ac"], fmt_et(at), f"As of {fmt_et(at)}"), [_bluf_html(pre), _trend_row(t)], links, c, why)
    text = "\n".join([subj, "", pre, f"Watch: {t['url']}", "", END_LINE, "--",
                      f"{BRAND} · {addr}", *footer_buttons_text(links)])
    html_, text = utm_tag(html_, text, f"trending-{at.astimezone(ET).strftime('%Y-%m-%d')}")
    return subj, html_, text

def render_breaking(items, links, at, c=None, trend=None):
    """items: item_of() dicts with 'rule'. -> (subject, html, text)."""
    if not items and trend: return render_trending(trend, links, at, c)
    c = c or cfg()
    try:   # Matt, Nov 21: breaking alerts follow the same style as the 7 AM / 7 PM issue (layout v4); any error falls back to the layout below
        import newsletter_v4 as NV4
        if NV4.on(c): return NV4.render_breaking(items, links, at, c)
    except Exception as ex:
        traceback.print_exc(); log(f"breaking v4 layout failed, using the fallback layout: {type(ex).__name__}: {ex}"[:300], "breaking")
    top = items[0]; addr, _ = _addr(c)
    subj = f"BREAKING · {BRAND}: R{top['rank']} {_cut(_short(top['title'], 200), 80)}" + (f" (+{len(items) - 1} more)" if len(items) > 1 else "")
    _tt = _short(top['title'], 140).rstrip(" .")
    pre = f"{top['tier']} ({top['rank']}/10): {_tt}. {top['confidence']}."
    B = [_bluf_html(pre)]
    if items:
        shell = {"main": items, "notable": [], "updates": [], "follow": [], "politics": [], "near": [], "watchlist": [],
                 "start": at - timedelta(hours=6), "end": at, "slot": "breaking"}
        _attach_analysis(shell, at, c)
        frag = _analysis_html(shell, c)
        if frag: B.append(frag)
    for it in items: B.append(_item_html(it, links, c))
    ids = {it["cluster_id"] for it in items}
    vids = [s_ for s_ in load_stories() if ids & set(s_.get("cluster_ids") or []) and (parse_t(s_.get("publish_at")) or at) <= at][:2]
    for s_ in vids: B.append(_video_html(s_, c, "breaking"))
    rules = "; ".join(sorted({f"{it['rule']}: {BREAKING_RULES[it['rule']]}" for it in items if it.get("rule")}))
    B.append(f'<tr><td class="bnl bnm" style="padding:14px 20px;border-top:1px solid {PAL["line"]};font:400 13px/1.55 {FB};color:{PAL["mu"]}">'
             f'<b class="bnt" style="color:{PAL["tx"]}">Why you got this:</b> it met the {BRAND} breaking-alert bar ({E(rules)}). Breaking alerts are rare: at most one every '
             f'{(c.get("breaking") or {}).get("min_gap_hours", 3)} hours and {(c.get("breaking") or {}).get("max_per_day", 3)} a day. Your regular briefs continue as usual.</td></tr>')
    why = f"You get breaking alerts because you subscribed to the {BRAND} newsletter. Turn them off under Manage, or unsubscribe below."
    html_ = _shell(subj, pre, _head_html("BREAKING ALERT", PAL["ac"], fmt_et(at), f"Data as of {fmt_et(at)} ({fmt_z(at)})"), B, links, c, why)
    T = [f"{BRAND} — BREAKING ALERT", TAGLINE, fmt_et(at), "", f"BLUF: {pre}", ""]
    if items:
        shell = {"main": items, "notable": [], "updates": [], "follow": [], "politics": [], "near": [], "watchlist": [],
                 "start": at - timedelta(hours=6), "end": at, "slot": "breaking"}
        _attach_analysis(shell, at, c)
        T.extend(_analysis_text(shell, c))
    for i, it in enumerate(items, 1):
        T.extend(_text_item(it, i)); T.append(f"   Full story & sources: {wire_url(it['cluster_id'], c=c)}")
        T.append(f"   Follow this story: {follow_links(links.get('_row'), it['cluster_id'], c)['follow']}"); T.append("")
    T += [f"Why you got this: it met the breaking-alert bar ({rules}).", "", END_LINE, "--", why,
          f"{BRAND} · {TAGLINE}", f"{addr or 'Postal address: [PENDING] (required by CAN-SPAM before live sending)'}", ""] + footer_buttons_text(links)
    html_, txt_ = utm_tag(html_, "\n".join(T), f"breaking-{at.astimezone(ET).strftime('%Y-%m-%d')}")
    return subj, html_, txt_

# ------------------------------------------------------------------ launch / video stories (social_stories.json, built by tools/build_social_stories.py)
def load_stories():
    """Published-or-scheduled video stories. The site story page (/story/<slug>) is the hub; YouTube and X are supplemental."""
    try:
        with open(os.environ.get("NEWSLETTER_STORIES", os.path.join(BASE, "social_stories.json"))) as f: return json.load(f).get("stories", [])
    except Exception: return []
def story_url(slug, c=None, utm=None):
    base = (c or cfg())["base_url"].rstrip("/")
    return f"{base}/story/{slug}" + (f"?utm_source=newsletter&utm_medium=email&utm_campaign={urllib.parse.quote(utm)}" if utm else "")
def videos_for(issue, c=None, include_upcoming=False):
    """Video stories that went public inside this issue's window (or, for previews, the upcoming launch lineup)."""
    out = []
    for s in load_stories():
        t = parse_t(s.get("publish_at"))
        if not t: continue
        if (issue["start"] < t <= issue["end"]) or (include_upcoming and t > issue["end"]): out.append(s)
    return sorted(out, key=lambda s: (s.get("order", 99), s.get("publish_at") or ""))[:int((c or cfg()).get("max_videos") or 4)]
def _video_html(s, c, camp):
    base = c["base_url"].rstrip("/"); site = story_url(s["slug"], c, camp)
    img = f'{base}/social/thumb/{urllib.parse.quote(s["thumb"])}' if s.get("thumb") else None
    alt = s.get("thumb_alt") or f'Thumbnail: {s["title"]}'
    yt = f'https://www.youtube.com/watch?v={s["youtube_id"]}' if s.get("youtube_id") else (s.get("youtube_url") or "https://www.youtube.com/@blkoutntw")
    btns = (_btn(f"Read &amp; watch on {BRAND}", site) + _btn("Watch on YouTube", yt, primary=False)
            + _btn("Watch on X", s.get("x_url") or "https://x.com/BLKOUTNTW", primary=False))
    pic = (f'<a href="{E(site)}" style="text-decoration:none"><img src="{E(img)}" width="600" alt="{E(alt)}" '
           f'style="display:block;width:100%;max-width:600px;height:auto;border:0;border-radius:12px;background:{PAL["surf"]};color:{PAL["body"]};font:400 13px {FB}"></a>') if img else ""
    meter = meter_html(s["rank"]) if isinstance(s.get("rank"), int) else ""
    kind = (s.get("kind") or s.get("category") or "video report").upper()
    return (_CARD_O + f'{pic}<div style="height:12px;line-height:12px;font-size:0">&nbsp;</div>{meter}'
            f'<div class="bnm" style="font:600 11px/1.5 {FH};letter-spacing:1px;color:{PAL["mu"]};margin:6px 0 4px 0">{E(kind)}{" · " + E(s["duration_label"]) if s.get("duration_label") else ""}</div>'
            f'<div style="margin:0 0 8px 0"><a href="{E(site)}" class="bnt" style="font:600 19px/1.3 {FH};color:{PAL["tx"]};text-decoration:none">{E(s["title"])}</a></div>'
            f'<p {_P}>{E(s.get("dek") or "")}</p>'
            f'<div>{btns}</div>' + _CARD_C)
def _video_text(s, c, camp):
    T = [f"- {s['title']}", f"  {s.get('dek') or ''}", f"  Read & watch on {BRAND}: {story_url(s['slug'], c, camp)}"]
    T.append(f"  Watch on YouTube: " + (f"https://www.youtube.com/watch?v={s['youtube_id']}" if s.get("youtube_id") else (s.get("youtube_url") or "https://www.youtube.com/@blkoutntw")))
    T.append(f"  Watch on X: {s.get('x_url') or 'https://x.com/BLKOUTNTW'}")
    return T + [""]
def render_simple(title, paras, button=None, c=None, extra_links=None):
    """Transactional email (confirm / already-subscribed / crime alert). paras: plain strings. button: (label, url). extra_links: [(label, url)].
    pt1754u: same look as the 7 AM / 7 PM issue (layout v4): black, white/grey type, text wordmark only (no logo image), outlined white button, no yellow."""
    c = c or cfg(); addr = (c.get("mailing_address") or "").strip()
    import newsletter_v4 as V
    F = V.FACE
    row = lambda inner, pad: f'<tr><td class="bnpad" bgcolor="{V.BG}" style="padding:{pad};background:{V.BG};text-align:left">{inner}</td></tr>'
    rule = row(f'<div style="height:1px;line-height:1px;font-size:0;background:{V.LINE}">&nbsp;</div>', "0 24px")
    body = "".join(f'<p class="bnx" style="margin:0 0 14px 0;font:400 16px/25px {F};color:{V.BODY}">{E(p)}</p>' for p in paras)
    btn = (V.button(button[0], button[1])
           + f'<p class="bnm" style="margin:18px 0 0 0;font:400 12px/18px {F};color:{V.DIM};word-break:break-all">Or paste this link into your browser: {E(button[1])}</p>') if button else ""
    xl = "".join(f'<a href="{E(u)}" class="bnm" style="display:inline-block;padding:10px 18px 0 0;font:500 13px/20px {F};color:{V.MU};text-decoration:underline">{E(l)}</a>'
                 for l, u in (extra_links or []))
    base = (c.get("base_url") or "https://blackout.network").rstrip("/")
    FT = f"font:400 12px/19px {F};color:{V.DIM}"
    html_ = (V._head(title) + f'<body bgcolor="{V.BG}" class="bnb body" style="margin:0;padding:0;background:{V.BG};color:{V.TX};-webkit-text-size-adjust:100%">'
             f'<table role="presentation" class="bnb" bgcolor="{V.BG}" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{V.BG}"><tr><td bgcolor="{V.BG}" align="center" style="padding:0;background:{V.BG}">'
             f'<table role="presentation" class="bnb" bgcolor="{V.BG}" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:{V.W}px;background:{V.BG};font-family:{F};color:{V.TX};text-align:left">'
             + row(f'<a href="{E(base)}/" class="bnt" style="font:600 22px/26px {F};letter-spacing:-0.2px;color:{V.TX};text-decoration:none">{V.WORDMARK}</a>'
                   f'<div class="bnm" style="font:400 13px/18px {F};letter-spacing:1.8px;color:{V.MU};margin:6px 0 0 0">{V.TAGLINE.upper()}</div>', "36px 24px 28px 24px")
             + rule
             + row(f'<div class="bnt bnh1" style="font:600 30px/36px {F};letter-spacing:-0.3px;color:{V.TX};margin:0 0 18px 0">{E(title)}</div>' + body + btn + xl, "36px 24px 8px 24px")
             + row(f'<div style="height:1px;line-height:1px;font-size:0;background:{V.LINE}">&nbsp;</div>', "48px 24px 0 24px")
             + row(f'<div class="bnt" style="font:600 18px/22px {F};color:{V.TX}">{V.WORDMARK}</div>'
                   f'<div class="bnm" style="font:400 12px/18px {F};letter-spacing:1.6px;color:{V.MU};margin:4px 0 14px 0">{V.TAGLINE.upper()}</div>'
                    f'<p class="bnm" style="margin:0 0 8px 0;{FT}">{E(END_LINE)}</p>'
                   f'<p class="bnm" style="margin:0;{FT}">{BRAND} &middot; {E(addr) if addr else "https://BLACKOUT.NETWORK"}</p>', "26px 24px 40px 24px")
             + '</table></td></tr></table></body></html>')
    text = "\n\n".join([f"{BRAND} — {title}", TAGLINE, *paras] + ([f"{button[0]}: {button[1]}"] if button else [])
                       + [f"{l}: {u}" for l, u in (extra_links or [])] + ["--", END_LINE, f"{BRAND} · {TAGLINE} · {addr or 'https://BLACKOUT.NETWORK'}"])
    return html_, text

# ------------------------------------------------------------------ MIME + pluggable senders
_POLICY = _email_policy.default.clone(max_line_length=998)
def build_mime(to, subject, html_, text, unsub_url=None, kind="issue", c=None, tracked=False):
    """tracked=True (newsletter mail to a subscriber with tracking_ok) sends from tracked_from_email; replies still go to from_email."""
    c = c or cfg(); m = EmailMessage(policy=_POLICY)   # 998-char lines: keeps List-Unsubscribe a plain <URL> (no RFC 2047 encoding)
    tf = (c.get("tracked_from_email") or "").strip() if tracked else ""
    if kind == "issue" and not tracked: html_, text = utm_strip(html_, text)   # Dec 1 2026: GA4 UTMs only with tracking_ok()
    frm = tf or c["from_email"]
    m["From"] = formataddr((c["from_name"], frm)); m["To"] = to; m["Subject"] = subject
    m["Date"] = format_datetime(now()); m["Message-ID"] = make_msgid(domain=(frm.split("@")[-1] or "blackout.network"))
    if c.get("reply_to") or tf: m["Reply-To"] = c.get("reply_to") or c["from_email"]
    if tf: m["X-BN-Tracked"] = "1"
    if unsub_url:
        m["List-Unsubscribe"] = f"<{unsub_url}>"
        m["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    m["List-Id"] = f"{BRAND} newsletter <newsletter.blackout.network>"
    m["X-Blackout-Kind"] = kind
    if kind != "issue": m["Auto-Submitted"] = "auto-generated"
    m.set_content(text); m.add_alternative(html_, subtype="html")
    try:
        import newsletter_analysis as NA
        NA.embed_sparklines(m)
    except Exception:
        pass
    return m

RESERVED = re.compile(r"(@|\.)(example\.(com|net|org)|test|invalid|localhost|example)$")
TRANSACTIONAL_KINDS = ("confirm", "already", "test_live", "x7_hold")   # test_live: admin one-off test issue; x7_hold: rank 7+ X HOLD mail to X7_HOLD_TO
def sender_status(kind="issue"):
    """Effective mode + why. Never returns secret values, only whether each required key is present.
    Transactional mail (confirm / already-subscribed) may go live with transactional_sending_approved alone; issues stay gated by
    live_sending_approved + mailing_address."""
    tx = kind in TRANSACTIONAL_KINDS
    e = env(); c = cfg(); want = (e.get("NEWSLETTER_SENDER") or "preview").strip().lower()
    if want not in SENDER_MODES: return {"requested": want, "mode": "preview", "reason": f"unknown sender '{want}': using preview"}
    need = {"smtp": ["SMTP_HOST", "SMTP_USER", "SMTP_PASS"], "resend": ["RESEND_API_KEY"], "brevo": ["BREVO_API_KEY"], "sendgrid": ["SENDGRID_API_KEY"]}.get(want, [])
    missing = [k for k in need if not e.get(k)]
    st = {"requested": want, "keys_present": {k: bool(e.get(k)) for k in need}, "live_sending_approved": bool(c.get("live_sending_approved")),
          "mailing_address_set": bool((c.get("mailing_address") or "").strip()), "from": c["from_email"]}
    if want == "preview": return {**st, "mode": "preview", "reason": "preview mode: emails are written to newsletter_outbox/ and nothing is sent"}
    if missing: return {**st, "mode": "preview", "reason": f"{want} selected but {', '.join(missing)} not set: using preview"}
    if tx and (c.get("transactional_sending_approved") or c.get("live_sending_approved")):
        return {**st, "mode": want, "reason": f"live (transactional only): sending {kind} email through {want}"}
    if not c.get("live_sending_approved"): return {**st, "mode": "preview", "reason": f"{want} configured but live_sending_approved is false: using preview"}
    if not st["mailing_address_set"]: return {**st, "mode": "preview", "reason": f"{want} configured but mailing_address is empty (CAN-SPAM): using preview"}
    return {**st, "mode": want, "reason": f"live: sending through {want}"}

def _outbox_write(msg, kind, sid):
    os.makedirs(P["outbox"], exist_ok=True)
    stem = f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}_{kind}_{h(str(sid) + str(msg['To']), 8)}_{secrets.token_hex(2)}"
    with open(os.path.join(P["outbox"], stem + ".html"), "w") as f: f.write(msg.get_body(preferencelist=("html",)).get_content())
    with open(os.path.join(P["outbox"], stem + ".eml"), "wb") as f: f.write(bytes(msg))
    return stem + ".html"

def _http_json(url, payload, headers):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST", headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "blackout.network-newsletter/1.0 (+https://blackout.network)", **headers})
    with urllib.request.urlopen(req, timeout=20) as r: return r.status, r.read(2000).decode("utf-8", "replace")

def _inline_attachments(msg):
    """Image parts with a Content-ID (from embed_sparklines), as Resend inline attachments. The HTML references them as cid:<id>."""
    out = []
    for part in msg.walk():
        cid = part.get("Content-ID")
        if not cid or part.get_content_maintype() != "image": continue
        raw = part.get_payload(decode=True) or b""
        if not raw: continue
        out.append({"filename": part.get_filename() or (cid.strip("<>").split("@")[0] + ".png"),
                    "content": base64.b64encode(raw).decode(), "content_id": cid.strip("<>"),
                    "content_type": part.get_content_type()})
    return out

def deliver(msg, kind="issue", sid=None, force_preview=False):
    """Send one message with the effective sender. Returns (ok, mode, outbox_file|None, error|None)."""
    mode = "preview" if force_preview else sender_status(kind)["mode"]
    to = str(msg["To"])
    if mode != "preview" and RESERVED.search(to.lower()): mode = "preview"   # never hand a reserved/test domain to a real provider
    if mode == "preview":
        return True, "preview", _outbox_write(msg, kind, sid), None
    e = env(); c = cfg()
    html_ = msg.get_body(preferencelist=("html",)).get_content(); text = msg.get_body(preferencelist=("plain",)).get_content()
    hdrs = {k: str(msg[k]) for k in ("List-Unsubscribe", "List-Unsubscribe-Post") if msg[k]}
    try:
        if mode == "smtp":
            host, port = e["SMTP_HOST"], int(e.get("SMTP_PORT") or 587); sec = (e.get("SMTP_SECURITY") or "starttls").lower()
            S = smtplib.SMTP_SSL(host, port, timeout=30, context=ssl.create_default_context()) if sec == "ssl" else smtplib.SMTP(host, port, timeout=30)
            with S:
                if sec == "starttls": S.starttls(context=ssl.create_default_context())
                S.login(e["SMTP_USER"], e["SMTP_PASS"]); S.send_message(msg)
        elif mode == "resend":
            p = {"from": str(msg["From"]), "to": [to], "subject": str(msg["Subject"]), "html": html_, "text": text, "headers": hdrs}
            if msg["Reply-To"] or c.get("reply_to"): p["reply_to"] = str(msg["Reply-To"] or c["reply_to"])
            att = _inline_attachments(msg)   # Nov 8: CID images (engravings, map, charts) must travel as Resend inline attachments
            if att: p["attachments"] = att
            idem = {"Idempotency-Key": str(msg["X-BN-Idem"])} if msg["X-BN-Idem"] else {}
            try: code, body = _http_json("https://api.resend.com/emails", p, {"Authorization": "Bearer " + e["RESEND_API_KEY"], **idem})
            except urllib.error.HTTPError as hx:   # Dec 1 2026: if Resend refuses the tracked domain (403/422), resend once from the untracked from_email
                if not (msg["X-BN-Tracked"] and hx.code in (403, 422)): raise
                log(f"tracked domain refused by resend (HTTP {hx.code}); sending from {c['from_email']} instead", "error")
                p["from"] = formataddr((c["from_name"], c["from_email"])); p["reply_to"] = c.get("reply_to") or c["from_email"]
                if idem: idem = {"Idempotency-Key": idem["Idempotency-Key"] + "-apex"}
                code, body = _http_json("https://api.resend.com/emails", p, {"Authorization": "Bearer " + e["RESEND_API_KEY"], **idem})
            if code >= 300: raise RuntimeError(f"resend HTTP {code}: {body[:200]}")
            try: return True, mode, "resend:" + str(json.loads(body).get("id") or ""), None
            except Exception: pass
        elif mode == "brevo":
            p = {"sender": {"name": c["from_name"], "email": c["from_email"]}, "to": [{"email": to}], "subject": str(msg["Subject"]),
                 "htmlContent": html_, "textContent": text, "headers": hdrs}
            if c.get("reply_to"): p["replyTo"] = {"email": c["reply_to"]}
            code, body = _http_json("https://api.brevo.com/v3/smtp/email", p, {"api-key": e["BREVO_API_KEY"]})
            if code >= 300: raise RuntimeError(f"brevo HTTP {code}: {body[:200]}")
        elif mode == "sendgrid":
            p = {"personalizations": [{"to": [{"email": to}]}], "from": {"email": c["from_email"], "name": c["from_name"]}, "subject": str(msg["Subject"]),
                 "content": [{"type": "text/plain", "value": text}, {"type": "text/html", "value": html_}], "headers": hdrs}
            if c.get("reply_to"): p["reply_to"] = {"email": c["reply_to"]}
            code, body = _http_json("https://api.sendgrid.com/v3/mail/send", p, {"Authorization": "Bearer " + e["SENDGRID_API_KEY"]})
            if code >= 300: raise RuntimeError(f"sendgrid HTTP {code}: {body[:200]}")
        return True, mode, None, None
    except Exception as ex:
        err = str(ex)
        for v in e.values():
            if v and len(v) >= 8: err = err.replace(v, "***")
        return False, mode, None, err[:300]

def send_transactional(row, kind):
    """kind: confirm | already. Logged to mail_log. Returns ok."""
    c = cfg(); L = links_for(row, c)
    if kind == "confirm":
        title = f"Confirm your {BRAND} newsletter subscription"
        paras = [f"Tap the button to start the {BRAND} brief for {row['email']}: {FREQS.get(row['frequency'], 'twice daily').lower()}, ranked and sourced, with your local weather.",
                 f"The link expires in {c['confirm_ttl_hours']} hours. Didn't ask for this? Ignore this email and nothing will be sent."]
        hb, tx = render_simple(title, paras, ("Confirm subscription", L["confirm"]), c=c); unsub = None
    else:
        title = f"You're already subscribed to {BRAND}"
        paras = [f"Someone asked to subscribe {row['email']}, which is already an active subscriber. Nothing was changed.",
                 "To change how often you get the brief or which categories you see, use Manage preferences. To stop, use the unsubscribe link."]
        hb, tx = render_simple(title, paras, ("Manage preferences", L["manage"]), c=c, extra_links=[("Unsubscribe", L["unsubscribe"])]); unsub = L["unsubscribe"]
    msg = build_mime(row["email"], title, hb, tx, unsub, kind=kind, c=c)
    ok, mode, f, err = deliver(msg, kind, row["id"])
    k = db(); k.execute("INSERT INTO mail_log(ts,kind,subscriber_id,mode,status,outbox_file,subject,error) VALUES(?,?,?,?,?,?,?,?)",
                        (iso(now()), kind, row["id"], mode, "sent" if ok else "failed", f, title, err)); k.commit(); k.close()
    log(f"{kind} email for subscriber #{row['id']} via {mode}: {'ok' if ok else err}" + (f" -> newsletter_outbox/{f}" if f else ""), "mail")
    return ok

# ------------------------------------------------------------------ subscribe / confirm / unsubscribe / manage
GENERIC_OK = ("Almost done. If this address can be subscribed, a confirmation link is on its way. "
              "Open it within {ttl} hours to start receiving the brief. Check spam if you don't see it.")
def _clean_ints(ints):
    if isinstance(ints, str): ints = ["all"] if ints == "all" else [x for x in re.split(r"[,]+", ints) if x.strip()]
    ints = [x for x in (ints or []) if x == "all" or x in CATEGORIES] or ["all"]
    return ["all"] if ("all" in ints or set(ints) >= set(CATEGORIES)) else sorted(set(ints), key=CATEGORIES.index)

def _flag(v): return 1 if str(v or "").strip().lower() in ("1", "on", "true", "yes") else 0

def _ga4_nl(event_name, headers=None, ip="", campaign="", edition="", target_url=""):
    """Fire-and-forget GA4 newsletter event. Never raises, never delays the response."""
    try:
        import ga4_security_telemetry as GT
        try:
            import usage_stats
            if usage_stats.ga_skip_reason("", headers):
                return
        except Exception:
            pass
        hdrs = {}
        if headers and hasattr(headers, "items"):
            hdrs = {str(k).lower(): ("" if v is None else str(v)) for k, v in headers.items()}
        def _hh(n):
            return (hdrs.get(n.lower()) or "").strip()
        GT.record_newsletter_event(
            event_name,
            campaign=campaign,
            edition=edition,
            target_url=target_url,
            country_code=_hh("CF-IPCountry") or "unknown",
            city=_hh("CF-IPCity"),
            region=_hh("CF-Region"),
            client_ip=ip or _hh("CF-Connecting-IP"),
            user_agent=_hh("User-Agent"),
        )
    except Exception:
        return


def subscribe(d, ip="", headers=None):
    """-> (code, {ok, message}). Same response whether the address is new, pending, active or unsubscribed (no enumeration)."""
    c = cfg(); rl = c["rate_limit"]
    if not csrf_ok(d, headers): return 403, {"ok": False, "message": "This form expired or came from another site. Reload the page and try again."}
    ipk = h("ip:" + (ip or "?")); generic = {"ok": True, "message": GENERIC_OK.format(ttl=c["confirm_ttl_hours"])}
    k = db()
    try:
        if hits(k, "sub_ip", ipk, 3600) >= int(rl["ip_per_hour"]):
            return 429, {"ok": False, "message": "Too many signup attempts from your network. Please try again in an hour."}
        hit(k, "sub_ip", ipk); k.commit()
        if str(d.get("website") or "").strip():          # honeypot: bots fill hidden fields; pretend success, store nothing
            log("honeypot tripped (signup ignored)", "abuse"); return 200, generic
        email, err = validate_email(d.get("email"))
        if err: return 400, {"ok": False, "message": err, "field": "email"}
        freq = d.get("frequency") or "twice"
        if freq not in FREQS: return 400, {"ok": False, "message": "Choose a frequency.", "field": "frequency"}
        ints = _clean_ints(d.get("interests") or ["all"])
        loc = None
        if str(d.get("location") or "").strip():
            loc = geocode_place(d.get("location"))
            if not loc: return 400, {"ok": False, "message": "We couldn't find that place. Try a US ZIP code, a city (e.g. Denver, CO) or a country.", "field": "location"}
        ek = h("em:" + email)
        if hits(k, "sub_email", ek, 86400) >= int(rl["email_per_day"]):
            return 429, {"ok": False, "message": "This address has had several signup attempts today. Please try again tomorrow, or use the link already sent."}
        hit(k, "sub_email", ek)
        t = iso(now()); r = k.execute("SELECT * FROM subscribers WHERE email=?", (email,)).fetchone()
        if r is None:
            k.execute("""INSERT INTO subscribers(email,status,frequency,interests,created,updated,signup_source,consent_ip_hash,confirm_sent_at)
                         VALUES(?,?,?,?,?,?,?,?,?)""", (email, "pending", freq, json.dumps(ints), t, t, str(d.get("source") or "form")[:20], ipk, t))
            kind = "confirm"
        elif r["status"] == "active":
            kind = "already"   # don't let a third party change an active subscriber's settings; tell the owner instead
        else:                  # pending or unsubscribed: (re)start double opt-in with the new choices
            k.execute("UPDATE subscribers SET status='pending', frequency=?, interests=?, updated=?, consent_ip_hash=?, confirm_sent_at=? WHERE id=?",
                      (freq, json.dumps(ints), t, ipk, t, r["id"]))
            kind = "confirm"
        if kind == "confirm" and loc: k.execute("UPDATE subscribers SET loc_label=?, loc_lat=?, loc_lon=?, loc_cc=?, loc_kind=? WHERE email=?", (loc["label"], loc["lat"], loc["lon"], loc["cc"], loc["kind"], email))
        if kind == "confirm":   # t392: crime opt-ins (default off; only meaningful with an area)
            k.execute("UPDATE subscribers SET crime_brief=?, crime_alerts=? WHERE email=?", (_flag(d.get("crime_brief")), _flag(d.get("crime_alerts")), email))
            k.execute("UPDATE subscribers SET net_brief=? WHERE email=?", (_flag(d.get("net_brief")), email))   # pt1755u: network outage report opt-in
        if kind == "confirm":   # open/click measurement: store only the 2-letter signup country; unticked box = no (EEA/UK/CH/unknown need a yes)
            k.execute("UPDATE subscribers SET signup_cc=? WHERE email=?", (_cc((headers or {}).get("cf-ipcountry")) or None, email))
            rr = k.execute("SELECT * FROM subscribers WHERE email=?", (email,)).fetchone(); yes = bool(_flag(d.get("track_consent")))
            if yes or consent_needed(rr) or _flag(d.get("trk_shown")): set_tracking(k, rr["id"], yes, "signup", c)
            else: k.execute("UPDATE subscribers SET tracking_consent=NULL, tracking_consent_at=NULL, tracking_consent_version=NULL WHERE id=?", (rr["id"],))
        k.commit(); row = k.execute("SELECT * FROM subscribers WHERE email=?", (email,)).fetchone()
    finally: k.close()
    send_transactional(row, kind)
    if kind == "confirm":
        _ga4_nl("newsletter_subscribe", headers, ip, campaign="signup")
    return 200, generic

def confirm(tok):
    """-> (ok|already|expired|invalid, row)."""
    st, r = token_sub(tok, "confirm")
    if st == "invalid" or st == "gone": return "invalid", None
    if st == "expired":
        return ("already", r) if (r is not None and r["status"] == "active") else ("expired", None)
    if r["status"] == "active": return "already", r
    if r["status"] != "pending": return "invalid", None     # unsubscribed since this link was sent: needs a fresh signup
    k = db(); t = iso(now())
    k.execute("UPDATE subscribers SET status='active', confirmed_at=?, unsubscribed_at=NULL, updated=? WHERE id=?", (t, t, r["id"])); k.commit()
    r = k.execute("SELECT * FROM subscribers WHERE id=?", (r["id"],)).fetchone(); k.close()
    log(f"subscriber #{r['id']} confirmed", "sub"); return "ok", r

def unsubscribe(tok, how="link"):
    """Idempotent. Signed tokens for erased addresses also report success (nothing is left to send to). Expired-but-genuine tokens still work."""
    st, r = token_sub(tok, "unsub")
    if st == "invalid": return "invalid", None
    if r is None: return "ok", None
    if r["status"] == "unsubscribed": return "ok", r
    k = db(); t = iso(now())
    k.execute("UPDATE subscribers SET status='unsubscribed', unsubscribed_at=?, updated=?, unsub_reason=? WHERE id=?", (t, t, how, r["id"]))
    try:   # unsubscribing deletes this subscriber's per-recipient open/click/delivery events (email_events.py)
        import email_events; email_events.purge_subscriber(k, r["id"])
    except Exception: pass
    k.commit()
    r = k.execute("SELECT * FROM subscribers WHERE id=?", (r["id"],)).fetchone(); k.close()
    log(f"subscriber #{r['id']} unsubscribed ({how})", "sub"); return "ok", r

def resubscribe(tok):
    """Undo from the unsubscribe page: allowed for 7 days, only for an address that had confirmed before."""
    st, r = token_sub(tok, "unsub")
    if st != "ok" or r is None or not r["confirmed_at"]: return False
    if r["status"] == "active": return True
    u = parse_t(r["unsubscribed_at"])
    if r["status"] != "unsubscribed" or not u or now() - u > timedelta(days=7): return False
    k = db(); t = iso(now()); k.execute("UPDATE subscribers SET status='active', unsubscribed_at=NULL, updated=? WHERE id=?", (t, r["id"])); k.commit(); k.close()
    log(f"subscriber #{r['id']} resubscribed (undo)", "sub"); return True

def manage(tok, d):
    st, r = token_sub(tok, "manage")
    if st != "ok" or r is None: return 400, {"ok": False, "message": "This link is invalid or expired. Use the link in your latest email."}
    if r["status"] != "active": return 400, {"ok": False, "message": "This address isn't subscribed right now. Sign up again to restart the brief."}
    freq = d.get("frequency") or r["frequency"]
    if freq not in FREQS: return 400, {"ok": False, "message": "Choose a frequency."}
    ints = _clean_ints(d.get("interests") or ["all"])
    brk = _row_get(r, "breaking", 1)
    if "breaking_present" in d or "breaking" in d:   # checkbox (absent = off) when the form says it rendered one
        brk = 1 if str(d.get("breaking") or "") in ("1", "on", "true", "True", "yes") else 0
    cb, ca = _row_get(r, "crime_brief", 0) or 0, _row_get(r, "crime_alerts", 0) or 0
    if "crime_present" in d or "crime_brief" in d or "crime_alerts" in d:   # t392 checkboxes (absent = off when the form rendered them)
        cb, ca = _flag(d.get("crime_brief")), _flag(d.get("crime_alerts"))
    nb = _row_get(r, "net_brief", 0) or 0
    if "net_present" in d or "net_brief" in d:   # pt1755u: network outage report checkbox (absent = off when the form rendered it)
        nb = _flag(d.get("net_brief"))
    loc = "keep"
    if "location" in d:
        if str(d.get("location") or "").strip():
            loc = geocode_place(d.get("location"))
            if not loc: return 400, {"ok": False, "message": "We couldn't find that place. Try a US ZIP code, a city (e.g. Denver, CO) or a country."}
        else: loc = None
    k = db()
    if loc != "keep": _set_loc(k, r["id"], loc)
    k.execute("UPDATE subscribers SET frequency=?, interests=?, breaking=?, crime_brief=?, crime_alerts=?, net_brief=?, updated=? WHERE id=?",
              (freq, json.dumps(ints), int(brk if brk is not None else 1), cb, ca, int(nb), iso(now()), r["id"]))
    if "trk_present" in d:   # "Count my opens and clicks" (absent checkbox = off); only a real change is logged
        on = bool(_flag(d.get("track_consent"))); cur = tracking_effective(r)
        if on != cur or _row_get(r, "tracking_consent") is None: set_tracking(k, r["id"], on, "preferences")
    k.commit(); k.close()
    log(f"subscriber #{r['id']} changed preferences", "sub")
    has_loc = (loc not in (None, "keep")) or (loc == "keep" and _row_get(r, "loc_label"))
    crime_msg = (f", local crime summary {'on' if cb else 'off'}, crime alerts {'on' if ca else 'off'}" + (" (add your area to use them)" if (cb or ca) and not has_loc else ""))
    return 200, {"ok": True, "message": f"Saved: {FREQS[freq].lower()}, {'all categories' if ints == ['all'] else ', '.join(ints)}, breaking alerts {'on' if brk else 'off'}{crime_msg}."}

def add_category(tok, cat):
    """'Add this category' on the Find new sources page. Same signed manage token; frequency is left alone."""
    st, r = token_sub(tok, "manage")
    if st != "ok" or r is None: return 400, {"ok": False, "message": "This link is invalid or expired. Use the link in your latest email."}
    if r["status"] != "active": return 400, {"ok": False, "message": "This address isn't subscribed right now. Sign up again to restart the brief."}
    if cat not in CATEGORIES: return 400, {"ok": False, "message": "Unknown category."}
    try: cur = json.loads(r["interests"] or '["all"]')
    except Exception: cur = ["all"]
    if "all" in cur or cat in cur: return 200, {"ok": True, "message": f"You already get {cat}.", "interests": _clean_ints(cur)}
    ints = _clean_ints(cur + [cat])
    k = db(); k.execute("UPDATE subscribers SET interests=?, updated=? WHERE id=?", (json.dumps(ints), iso(now()), r["id"])); k.commit(); k.close()
    log(f"subscriber #{r['id']} added category {cat}", "sub")
    return 200, {"ok": True, "message": f"Added {cat}. It applies from the next send.", "interests": ints}

# ------------------------------------------------------------------ personalized source suggestions (real Sources catalog + global directory only)
# Newsletter category -> global-directory categories (the published registries behind /sources). Empty: no matching directory section.
DIR_MAP = {"war/conflict": ["News & media", "Government & public agencies"], "political": ["Government & public agencies", "Local government"],
           "natural disaster": ["Emergency management", "Seismic, volcanic & geophysical", "Weather, radar & ocean", "Hydrology & flood gauges"],
           "disease": ["Health & medical institutions"], "cyber": ["Security & cyber", "Internet outage sensors"], "space weather": ["Satellites & space"],
           "financial": [], "ufo/uap": [], "spiritual/religious": [], "other": ["Police & law enforcement", "Scanner & public-safety audio"]}
_URL_OK = re.compile(r"^https?://[^\s<>\"']+$")
def _ro(path):
    if not os.path.exists(path): return None
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5); c.row_factory = sqlite3.Row; return c
def catalog_picks(cat, n=5, skip=()):
    """Top-rated sources in the Sources catalog that mainly report on this category (rating 7+/10, its top category or 30%+ of its items, live link)."""
    c = None
    try:
        c = _ro(P["sources_db"])
        if c is None: return []
        jp = '$."' + cat.replace('"', "") + '"'
        rows = c.execute("""SELECT key,name,type,link,rating,n_items,origin FROM sources WHERE link LIKE 'http%' AND rating>=7
                            AND COALESCE(status,'') NOT LIKE 'disabled%' AND COALESCE(json_extract(categories, ?),0)>0
                            AND (top_category=? OR 1.0 * json_extract(categories, ?) / MAX(n_items, 1) >= 0.3)
                            ORDER BY rating DESC, json_extract(categories, ?) DESC, n_items DESC LIMIT ?""", (jp, cat, jp, jp, n + len(skip) + 5)).fetchall()
    except Exception: return []
    finally:
        if c: c.close()
    out = []
    for r in rows:
        if r["key"] in skip or not _URL_OK.match(r["link"] or ""): continue
        out.append({"key": r["key"], "name": r["name"], "type": r["type"], "url": r["link"], "rating": r["rating"], "n": r["n_items"] or 0})
        if len(out) >= n: break
    return out
def directory_picks(dcat, n=3, day=None):
    """A few entries from the global directory for one directory category: link-checked entries first, then a daily rotation."""
    c = None
    try:
        c = _ro(P["dir_db"])
        if c is None: return []
        day = day if day is not None else int(time.time() // 86400)
        rows = c.execute("""SELECT name,url,kind,cc,reg FROM d WHERE cat=? AND url LIKE 'http%'
                            ORDER BY checked IS NULL, (id * 7919 + ?) % 100003 LIMIT ?""", (dcat, day, n)).fetchall()
        return [dict(r) for r in rows if _URL_OK.match(r["url"] or "")]
    except Exception: return []
    finally:
        if c: c.close()
def suggestions(row):
    """-> {'mine': [(cat, [catalog picks], [(dircat, [dir picks])])], 'more': [(cat, [catalog picks])], 'all': bool, 'have': [cats]}"""
    try: ints = json.loads(row["interests"] or '["all"]')
    except Exception: ints = ["all"]
    allc = "all" in ints or not ints
    have = list(CATEGORIES) if allc else [x for x in CATEGORIES if x in ints]
    per = 4 if allc else 6; seen = set(); mine = []
    for cat in have:
        picks = catalog_picks(cat, per, seen); seen.update(p["key"] for p in picks)
        dirs = [(d, directory_picks(d, 2 if allc else 3)) for d in DIR_MAP.get(cat, [])[:2]]
        dirs = [(d, x) for d, x in dirs if x]
        if picks or dirs: mine.append((cat, picks, dirs))
    more = []
    if not allc:
        for cat in CATEGORIES:
            if cat in have: continue
            more.append((cat, catalog_picks(cat, 3, seen)))
    return {"mine": mine, "more": more, "all": allc, "have": have}

# ------------------------------------------------------------------ schedule (slots, idempotency, catch-up, retry)
def slot_time(day, name, c=None):
    c = c or cfg(); hh, mm = map(int, c["slots"][name].split(":"))
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=ET).astimezone(UTC)
def slot_key(day, name): return f"{day.isoformat()}@{name}"
def eligible(freq, slot, c=None):
    c = c or cfg(); g = c.get("global_frequency", "per_subscriber")
    if c.get("paused"): return False
    if g == "twice": return True
    if g == "once": return slot == ("evening" if freq == "evening" else "morning")
    return freq == "twice" or freq == slot
def next_slots(at=None, n=4, c=None):
    c = c or cfg(); at = at or now(); out = []
    d0 = at.astimezone(ET).date()
    for dd in range(0, 3):
        day = d0 + timedelta(days=dd)
        for s in SLOTS:
            t = slot_time(day, s, c)
            if t > at: out.append({"key": slot_key(day, s), "slot": s, "time": iso(t), "time_et": fmt_et(t)})
    return sorted(out, key=lambda x: x["time"])[:n]

def audience_path(c=None):
    """Where the real subscriber list lives. Signups, confirmations, unsubscribes and Follow clicks happen on the public node (Render owns
    newsletter.db there); the box mirrors it to render_mirror/newsletter.db every sync cycle. Live issue sending on the box reads that
    mirror (read-only). While issue sending is locked (preview), the box's own newsletter.db is used, so no outbox spam for real people."""
    c = c or cfg()
    p = (c.get("audience_db") or "").strip() or os.environ.get("NEWSLETTER_AUDIENCE_DB", "")
    if p: return p
    m = os.path.join(BASE, "render_mirror", "newsletter.db")
    if not os.environ.get("BN_WEB_ONLY") and os.path.exists(m) and sender_status("issue")["mode"] != "preview": return m
    return P["db"]

def audience(c=None):
    """{id: active subscriber dict + 'follows' (active followed cluster ids) + 'last_sent_at' from this node's send ledger}."""
    p = audience_path(c); local = os.path.abspath(p) == os.path.abspath(P["db"])
    if local: k = db()
    else: k = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=15); k.row_factory = sqlite3.Row
    try:
        subs = {r["id"]: dict(r) for r in k.execute("SELECT * FROM subscribers WHERE status='active'")}
        try:
            for f in k.execute("SELECT subscriber_id, cluster_id FROM follows WHERE active=1"):
                if f[0] in subs: subs[f[0]].setdefault("follows", []).append(f[1])
        except sqlite3.OperationalError: pass     # a mirror taken before the follows table existed
    finally: k.close()
    L = db()
    try:
        for s in subs.values():
            s.setdefault("follows", []); s["breaking"] = 1 if s.get("breaking") is None else int(s["breaking"])
            r = L.execute("""SELECT MAX(r.slot_time) FROM sends s JOIN slot_runs r ON r.slot_key=s.slot_key
                             WHERE s.subscriber_id=? AND s.status='sent'""", (s["id"],)).fetchone()[0]
            s["last_sent_at"] = max([x for x in (s.get("last_sent_at"), r) if x] or [None], key=lambda x: x or "")
    finally: L.close()
    return subs

def record_sent(k, send_id, sid, issue_or_items, at, kind=None):
    """Remember what went to this subscriber (cluster, rank, title) so later editions only repeat it as an UPDATE."""
    secs = issue_or_items if isinstance(issue_or_items, list) else [it for s in ("follow", "near", "main", "updates", "politics", "notable", "watchlist") for it in issue_or_items.get(s, [])]
    for it in secs:
        k.execute("INSERT INTO sent_items(send_id,subscriber_id,cluster_id,title_norm,section,sent_at,rank,n_items,eff,fams,kind) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (send_id, sid, it["cluster_id"], it["title_norm"], it["section"], iso(at), it["rank"], it.get("n_items"), it["eff"],
                   json.dumps(it["families"][:20]), kind or ("update" if it.get("update") else "new")))

def record_crime_sent(k, send_id, sid, issue, at):
    """The crime section's stories go into sent_items too (section 'crime'), keyed by their wire cluster id (or a hash of the link/title for a local
    news item), so _history excludes them from every later brief. Rows already recorded for the same send are not doubled."""
    cr = (issue or {}).get("crime") or {}
    for x in cr.get("items") or []:
        cid = x.get("cluster_id") or ("crime:" + h(x.get("url") or x.get("title") or ""))
        tn = norm_title(x.get("title") or "")
        if k.execute("SELECT 1 FROM sent_items WHERE send_id=? AND cluster_id=? AND section='crime'", (send_id, cid)).fetchone(): continue
        k.execute("INSERT INTO sent_items(send_id,subscriber_id,cluster_id,title_norm,section,sent_at,rank,n_items,eff,fams,kind) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (send_id, sid, cid, tn, "crime", iso(at), int(x.get("rank") or 0), 1, 0, "[]", "new"))

def _send_one(k, srow, sub, key, slot, at, c):
    """Build + deliver one issue. Caller holds the 'sending' claim on srow."""
    issue = build_issue(dict(sub), at=at, slot=slot, c=c)
    if issue["empty"]:   # never send an empty email
        k.execute("UPDATE sends SET status='skipped_empty', sent_at=? WHERE id=?", (iso(now()), srow["id"])); k.commit(); return "skipped"
    L = links_for(sub, c); L["_row"] = sub; subj, hb, tx = render(issue, L, c)
    qa = qa_gate(issue, subj, hb, tx, c)
    if qa is not None and not qa["ok"]:   # t1134: never mail a brief with cut-off headlines or leads
        err = ("QA gate blocked send: " + " | ".join(qa["blockers"][:5]))[:300]
        k.execute("UPDATE sends SET status='blocked_qa', error=?, attempts=attempts+1 WHERE id=?", (err, srow["id"]))
        k.execute("INSERT INTO mail_log(ts,kind,subscriber_id,mode,status,subject,error) VALUES(?,?,?,?,?,?,?)", (iso(now()), "issue", sub["id"], "qa", "blocked_qa", subj, err))
        k.commit(); log(f"issue {key} to subscriber #{sub['id']} BLOCKED by QA gate ({len(qa['blockers'])} problems): {err}", "error"); return "blocked"
    msg = build_mime(sub["email"], subj, hb, tx, L["unsubscribe"], "issue", c, tracked="stop_tracking" in L)
    msg["X-BN-Idem"] = f"bn-{key}-{sub['id']}"   # Resend Idempotency-Key: a restored/stale DB can never double-send this slot
    ok, mode, f, err = deliver(msg, "issue", sub["id"])
    t = iso(now())
    if ok:
        k.execute("""UPDATE sends SET status='sent', sent_at=?, mode=?, outbox_file=?, subject=?, n_main=?, n_notable=?, n_watch=?, quiet=?, error=NULL,
                     attempts=attempts+1 WHERE id=?""", (t, mode, f, subj, len(issue["main"]) + len(issue["updates"]) + len(issue["follow"]) + len(issue["politics"]), len(issue["notable"]),
                                                       len(issue["watchlist"]), int(issue["quiet"]), srow["id"]))
        record_sent(k, srow["id"], sub["id"], issue, at)
        try: record_crime_sent(k, srow["id"], sub["id"], issue, at)   # Dec 5 2026: a crime story one brief carried is never repeated in the next
        except Exception as ex: log(f"crime sent rows skipped: {type(ex).__name__}: {ex}"[:300], "qa")
        try:   # Matt pt647u: every picture that went out is recorded in the persistent image ledger, so it is never used again
            import nl_images as _NI; _NI.commit(issue)
        except Exception as ex: log(f"image ledger commit skipped: {type(ex).__name__}: {ex}"[:300], "qa")
        k.execute("UPDATE subscribers SET last_sent_at=? WHERE id=?", (iso(at), sub["id"]))
        k.execute("INSERT INTO mail_log(ts,kind,subscriber_id,mode,status,outbox_file,subject) VALUES(?,?,?,?,?,?,?)", (t, "issue", sub["id"], mode, "sent", f, subj))
        k.commit(); return "sent"
    att = (srow["attempts"] or 0) + 1; back = c["retry_backoff_minutes"]; final = att > len(back)
    nr = None if final else iso(now() + timedelta(minutes=back[att - 1]))
    k.execute("UPDATE sends SET status=?, attempts=?, next_retry=?, error=?, mode=? WHERE id=?", ("gave_up" if final else "failed", att, nr, err, mode, srow["id"]))
    k.execute("INSERT INTO mail_log(ts,kind,subscriber_id,mode,status,subject,error) VALUES(?,?,?,?,?,?,?)", (t, "issue", sub["id"], mode, "failed", subj, err))
    k.commit(); log(f"issue {key} to subscriber #{sub['id']} failed (attempt {att}): {err}", "error"); return "failed"

def qa_gate(issue, subj, html_, text, c=None):
    """Pre-send truncation check (newsletter_qa). Config "qa_gate": "block" (default) | "warn" | "off". None when off/unavailable."""
    mode = str(((c or {}).get("qa_gate")) or "block").lower()
    if mode == "off": return None
    try:
        import newsletter_qa as QA
        r = QA.check(subj, html_, text, QA.sources_from_issue(issue), QA.titles_from_issue(issue))
        dup = QA.duplicate_events(issue)   # NL-DEDUPE-2: two items about one event fail the issue
        if dup: r = dict(r, ok=False, blockers=list(r["blockers"]) + dup)
        floor = brief_floor_blockers(issue, c)
        if floor: r = dict(r, ok=False, blockers=list(r["blockers"]) + floor)
    except Exception as ex:   # a broken gate must not silently pass: block, and say why
        r = {"ok": False, "blockers": [f"QA gate error: {type(ex).__name__}: {ex}"[:200]], "warnings": []}
    if r["warnings"]: log(f"QA gate warnings: {' | '.join(r['warnings'][:5])}"[:600], "qa")
    if mode == "warn" and not r["ok"]:
        log(f"QA gate (warn mode) would block: {' | '.join(r['blockers'][:5])}"[:600], "qa"); return dict(r, ok=True)
    return r

def run_slot(key, slot, at, c):
    k = db()
    try:
        aud = audience(c)
        for s in aud.values():
            if (s.get("confirmed_at") or "9") <= iso(at) and eligible(s["frequency"], slot, c):
                k.execute("INSERT OR IGNORE INTO sends(subscriber_id,slot_key,status,created) VALUES(?,?,?,?)", (s["id"], key, "queued", iso(now())))
        k.commit()
        # a send claimed but never finished (worker killed mid-send) is never retried, so a restart can't cause a duplicate
        k.execute("UPDATE sends SET status='uncertain', error='worker stopped mid-send; not retried to avoid a duplicate' WHERE slot_key=? AND status='sending' AND next_retry<?",
                  (key, iso(now() - timedelta(minutes=15))))
        k.commit()
        due = k.execute("SELECT * FROM sends WHERE slot_key=? AND (status='queued' OR (status='failed' AND next_retry<=?))", (key, iso(now()))).fetchall()
        for srow in due:
            cur = k.execute("UPDATE sends SET status='sending', next_retry=? WHERE id=? AND status IN ('queued','failed')", (iso(now()), srow["id"])); k.commit()
            if cur.rowcount != 1:
                if srow["id"] is None:   # Dec 5 2026: a sends table without row ids can never claim a send; fail loudly instead of looping silently
                    log("sends row has no id: newsletter.db lost its keys; repairing now", "error")
                    try: _INIT.clear(); ensure_schema(k, P["db"] + ".bak_schema_" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"))
                    except Exception as ex: log(f"in-flight schema repair failed: {ex}", "error")
                    break
                continue
            sub = aud.get(srow["subscriber_id"])
            if not sub or sub["status"] != "active":
                k.execute("UPDATE sends SET status='skipped_inactive' WHERE id=?", (srow["id"],)); k.commit(); continue
            try: _send_one(k, k.execute("SELECT * FROM sends WHERE id=?", (srow["id"],)).fetchone(), sub, key, slot, at, c)
            except Exception as ex:
                traceback.print_exc()
                k.execute("UPDATE sends SET status='failed', attempts=attempts+1, next_retry=?, error=? WHERE id=?",
                          (iso(now() + timedelta(minutes=c["retry_backoff_minutes"][0])), str(ex)[:300], srow["id"])); k.commit()
        agg = {r["status"]: r["n"] for r in k.execute("SELECT status, COUNT(*) n FROM sends WHERE slot_key=? GROUP BY status", (key,))}
        pending = agg.get("queued", 0) + agg.get("failed", 0) + agg.get("sending", 0)
        status = "running" if pending else ("done_with_errors" if (agg.get("gave_up") or agg.get("uncertain") or agg.get("blocked_qa")) else "done")
        k.execute("UPDATE slot_runs SET status=?, n_targets=?, n_sent=?, n_failed=?, n_skipped=?, finished=? WHERE slot_key=?",
                  (status, sum(agg.values()), agg.get("sent", 0), agg.get("gave_up", 0) + agg.get("failed", 0) + agg.get("uncertain", 0) + agg.get("blocked_qa", 0),
                   agg.get("skipped_empty", 0) + agg.get("skipped_inactive", 0), None if pending else iso(now()), key))
        k.commit(); return status, agg
    finally: k.close()

def run_breaking(at=None, c=None, dry_run=False):
    """Check the breaking-alert trigger and send (or, while issue sending is locked, record + write one outbox preview). Rate-limited.
    -> list of (key, status). dry_run=True evaluates only: nothing is written."""
    c = c or cfg(); at = at or now(); b = c.get("breaking") or {}
    if not b.get("enabled", True) or c.get("paused"): return []
    cands = breaking_candidates(at, c)
    k = db()
    try:
        seen = {r["cluster_id"]: r for r in k.execute("SELECT * FROM breaking_seen")}
        briefed = {x[0] for x in k.execute("SELECT DISTINCT cluster_id FROM sent_items WHERE sent_at>=?", (iso(at - timedelta(days=float(c.get("dedupe_days") or 14))),))}
        fresh = [(r, rule, o) for r, rule, o in cands if r["cluster_id"] not in briefed and (r["cluster_id"] not in seen
                 or (int(r["rank"] or 0) >= 9 and int(seen[r["cluster_id"]]["rank"] or 0) < 9))]   # escalation into rank 9+ may alert again
        fresh, _held = _breaking_brief_hold(fresh, c)   # Matt, Nov 13: no breaking alert before the story page has its full brief
        hr = at.astimezone(ET).hour
        if hr >= int(b.get("quiet_start", 22)) or hr < int(b.get("quiet_end", 7)):   # overnight: only rank 9+
            fresh = [x for x in fresh if int(x[0]["rank"] or 0) >= int(b.get("quiet_min_rank", 9))]
        trend = None
        if not fresh and not (hr >= int(b.get("quiet_start", 22)) or hr < int(b.get("quiet_end", 7))):
            for t_ in load_trending():
                tid = "trend:" + str(t_.get("id") or "")
                if tid != "trend:" and tid not in seen and t_.get("url") and (parse_t(t_.get("at")) or at) > at - timedelta(hours=12) and trend_ok(t_): trend = t_; break
        if not fresh and not trend: return []
        if dry_run: return [(f"breaking:dry:{r['cluster_id']}", rule) for r, rule, o in fresh]
        runs = [parse_t(x[0]) for x in k.execute("SELECT ts FROM breaking_runs WHERE status IN ('sent','locked','running','done') AND ts>=?",
                                                 (iso(at - timedelta(hours=24)),))]
        lastr = max([x for x in runs if x] or [None], key=lambda x: x or datetime.min.replace(tzinfo=UTC))
        limited = (lastr and at - lastr < timedelta(hours=float(b.get("min_gap_hours", 3)))) or len(runs) >= int(b.get("max_per_day", 3))
        if limited:
            for r, rule, o in fresh:
                k.execute("INSERT OR REPLACE INTO breaking_seen(cluster_id,ts,rank,rule,status,run_id) VALUES(?,?,?,?,?,NULL)",
                          (r["cluster_id"], iso(at), int(r["rank"] or 0), rule, "held"))
            k.commit(); log(f"breaking: {len(fresh)} qualifying stor(ies) held by the rate limit; they lead the next brief", "breaking")
            return [("breaking:held", len(fresh))]
        take = fresh[:int(b.get("max_items", 3))]
        items = []
        if trend:
            k.execute("INSERT OR REPLACE INTO breaking_seen(cluster_id,ts,rank,rule,status,run_id) VALUES(?,?,?,?,?,NULL)", ("trend:" + str(trend["id"]), iso(at), 0, "T1", "pending")); k.commit()
        for r, rule, o in take:
            it = item_of(r, "main", o); it["rule"] = rule; it["breaking"] = True; items.append(it)
        mode = sender_status("issue")["mode"]
        status = "locked" if mode == "preview" else "running"
        note = "issue sending is locked (preview): one outbox preview written, no email sent" if status == "locked" else ""
        cur = k.execute("INSERT INTO breaking_runs(ts,cluster_ids,status,mode,note) VALUES(?,?,?,?,?)", (iso(at), json.dumps([i["cluster_id"] for i in items] or ["trend:" + str(trend["id"])]), status, mode, note))
        run_id = cur.lastrowid
        for it in items:
            k.execute("INSERT OR REPLACE INTO breaking_seen(cluster_id,ts,rank,rule,status,run_id) VALUES(?,?,?,?,?,?)", (it["cluster_id"], iso(at), it["rank"], it["rule"], status, run_id))
        k.commit()
    finally: k.close()
    base = c["base_url"].rstrip("/")
    if status == "locked":
        L = {"unsubscribe": f"{base}/newsletter", "manage": f"{base}/newsletter", "categories": f"{base}/newsletter", "sources": f"{base}/newsletter",
             "scoring": f"{base}/wire", "site": f"{base}/#wire", "_row": None}
        r_ = render_breaking(items, L, at, c, trend)
        if r_ is None: return [(f"breaking:{run_id}", _skip_run(run_id, trend))]
        subj, hb, tx = r_
        f = _outbox_write(build_mime("preview@blackout.invalid", subj, hb, tx, None, "breaking", c), "breaking_preview", run_id)
        log(f"breaking run #{run_id} ({', '.join(i['cluster_id'] + ' ' + i['rule'] for i in items)}): LOCKED, preview -> newsletter_outbox/{f}", "breaking")
        return [(f"breaking:{run_id}", "locked")]
    key = f"breaking:{run_id}"; n_sent = n_t = 0
    k = db()
    try:
        aud = audience(c)
        for s in aud.values():
            if not s.get("breaking", 1): continue
            try: ints = set(json.loads(s.get("interests") or '["all"]'))
            except Exception: ints = {"all"}
            mine = [i for i in items if "all" in ints or not ints or i["category"] in ints or i["cluster_id"] in (s.get("follows") or [])]
            if not mine and not (trend and not items): continue
            cur = k.execute("INSERT OR IGNORE INTO sends(subscriber_id,slot_key,status,created) VALUES(?,?,?,?)", (s["id"], key, "sending", iso(now()))); k.commit()
            if cur.rowcount != 1: continue
            n_t += 1; srow_id = k.execute("SELECT id FROM sends WHERE subscriber_id=? AND slot_key=?", (s["id"], key)).fetchone()[0]
            for i in mine: i["followed"] = i["cluster_id"] in (s.get("follows") or [])
            L = links_for(s, c); L["_row"] = s
            r_ = render_breaking(mine, L, at, c, trend if not items else None)
            if r_ is None:   # trend refused at build time: drop this alert for everyone, nothing was sent
                k.execute("DELETE FROM sends WHERE id=?", (srow_id,)); k.commit(); k.close(); k = None
                return [(key, _skip_run(run_id, trend))]
            subj, hb, tx = r_
            bm = build_mime(s["email"], subj, hb, tx, L["unsubscribe"], "issue", c, tracked="stop_tracking" in L); bm["X-BN-Idem"] = f"bn-{key}-{s['id']}-{iso(at)[:13]}"
            ok, mode, f, err = deliver(bm, "issue", s["id"])
            k.execute("UPDATE sends SET status=?, sent_at=?, mode=?, outbox_file=?, subject=?, n_main=?, error=?, attempts=1 WHERE id=?",
                      ("sent" if ok else "gave_up", iso(now()), mode, f, subj, len(mine), err, srow_id))
            if ok: record_sent(k, srow_id, s["id"], mine, at, "breaking"); n_sent += 1
            k.execute("INSERT INTO mail_log(ts,kind,subscriber_id,mode,status,outbox_file,subject,error) VALUES(?,?,?,?,?,?,?,?)",
                      (iso(now()), "breaking", s["id"], mode, "sent" if ok else "failed", f, subj, err))
            k.commit()
        k.execute("UPDATE breaking_runs SET status='done', n_targets=?, n_sent=? WHERE id=?", (n_t, n_sent, run_id)); k.commit()
    finally:
        if k is not None: k.close()
    log(f"breaking run #{run_id}: sent {n_sent}/{n_t}", "breaking")
    return [(key, "done")]

def _skip_run(run_id, trend):
    """Mark a breaking run whose trending alert was refused at build time as skipped (no email went out). -> 'skipped'."""
    k = db()
    try:
        k.execute("UPDATE breaking_runs SET status='skipped', n_targets=0, n_sent=0, note=? WHERE id=?", ("trend refused at build time (linked story not confirmed)", run_id))
        if trend: k.execute("UPDATE breaking_seen SET status='skipped' WHERE cluster_id=?", ("trend:" + str(trend.get("id")),))
        k.commit()
    finally: k.close()
    return "skipped"

def run_crime_alerts(at=None, c=None, dry_run=False, only_email=None):
    """t392: real-time crime alerts for opted-in ZIP/city subscribers. GATED: does nothing unless newsletter_config.json has
    crime_alerts.enabled=true, and while crime_alerts.test_only (default true) only addresses containing '+bntest' qualify.
    Rule: serious violent reports (crime.SERIOUS) that occurred in the last 24 h within ~5 km of the subscriber's area centre, from a
    near-real-time city feed; deduped per subscriber+incident; one email bundles up to 5; at least breaking.min_gap_hours between crime
    alerts, and crime + breaking alerts share the breaking.max_per_day cap per subscriber. -> list of (email_masked, status, n)."""
    c = c or cfg(); at = at or now(); ca = c.get("crime_alerts") or {}
    if not dry_run and (not ca.get("enabled") or c.get("paused")): return []
    test_only = ca.get("test_only", True); b = c.get("breaking") or {}
    try: import crime as _crime
    except Exception: return []
    hr = at.astimezone(ET).hour
    if not dry_run and (hr >= int(b.get("quiet_start", 22)) or hr < int(b.get("quiet_end", 7))): return []   # no crime alerts overnight
    out = []; k = db()
    try:
        for s in audience(c).values():
            if not _row_get(s, "crime_alerts", 0): continue
            em = s["email"]
            if only_email and em != only_email: continue
            if test_only and "+bntest" not in em: continue
            seen = {x[0] for x in k.execute("SELECT inc_id FROM crime_alert_sent WHERE subscriber_id=?", (s["id"],))}
            inc = _crime.alert_candidates(s, at.timestamp(), seen)
            if not inc: continue
            day = iso(at - timedelta(hours=24))
            n24 = k.execute("SELECT COUNT(*) FROM mail_log WHERE subscriber_id=? AND kind IN ('breaking','crime_alert') AND status='sent' AND ts>=?", (s["id"], day)).fetchone()[0]
            last = k.execute("SELECT MAX(ts) FROM mail_log WHERE subscriber_id=? AND kind='crime_alert' AND status='sent'", (s["id"],)).fetchone()[0]
            if n24 >= int(b.get("max_per_day", 3)) or (last and parse_t(last) and at - parse_t(last) < timedelta(hours=float(b.get("min_gap_hours", 2)))):
                out.append((mask_email(em), "capped", len(inc))); continue
            city = inc[0]["city"]; tz = ZoneInfo(inc[0]["tz"])
            lines = [f"{x['cat']}: reported for {datetime.fromisoformat(x['local']).strftime('%a %b %-d, about %-I %p')} {datetime.fromisoformat(x['local']).replace(tzinfo=tz).strftime('%Z')}, "
                     f"roughly {x['km']:.0f} km from the center of {s.get('loc_label')} (block-level location)." for x in inc]
            paras = [f"{len(inc)} serious violent report{'s' if len(inc) > 1 else ''} near {s.get('loc_label')} appeared in {city}'s police open data in the last 24 hours."] + lines + [
                f"Source: {inc[0]['source']}. These are initial police reports and may be reclassified. We never show names or addresses.",
                "If you are in danger, call 911. You get this because you turned on crime alerts; change it in Manage preferences."]
            L = links_for(s, c)
            url = f"{c['base_url'].rstrip('/')}/wire?utm_source=newsletter&utm_medium=email&utm_campaign=crime_alert&utm_content=crime_map"
            subj = f"Crime alert near {s.get('loc_label')}: {inc[0]['cat'].lower()}" + (f" and {len(inc) - 1} more" if len(inc) > 1 else "")
            if dry_run: out.append((mask_email(em), "dry_run", len(inc), subj, lines)); continue
            hb, tx = render_simple(subj, paras, ("See the map", url), c, ([("Police data source", inc[0]["src_url"])] if inc[0].get("src_url") else [])
                                   + [("Manage preferences", L["manage"]), ("Unsubscribe", L["unsubscribe"])])
            msg = build_mime(em, subj, hb, tx, L["unsubscribe"], "issue", c, tracked="stop_tracking" in L); msg["X-BN-Idem"] = f"bn-crime-{s['id']}-{inc[0]['id']}"
            ok, mode, f, err = deliver(msg, "issue", s["id"])
            k.execute("INSERT INTO mail_log(ts,kind,subscriber_id,mode,status,outbox_file,subject,error) VALUES(?,?,?,?,?,?,?,?)",
                      (iso(now()), "crime_alert", s["id"], mode, "sent" if ok else "failed", f, subj, err))
            if ok:
                k.executemany("INSERT OR IGNORE INTO crime_alert_sent(subscriber_id,inc_id,ts,mode) VALUES(?,?,?,?)", [(s["id"], x["id"], iso(now()), mode) for x in inc])
            k.commit(); out.append((mask_email(em), ("sent" if ok else "failed") + f":{mode}", len(inc)))
    finally: k.close()
    if out: log(f"crime alerts: {out}", "breaking")
    return out

HELD = {}   # slots older than restart_catchup_minutes this process will not catch up on its own; owner sends via send_now
def run_due(at=None, hold_before=None):
    """Called every ~30 s by the Render scheduler (and newsletter_worker.py on the box). Idempotent per slot: the slot_runs row is
    written before anything is sent, each (subscriber, slot) pair is UNIQUE in sends, and each message carries X-BN-Idem as the
    Resend Idempotency-Key, so restarts never double-send. Catch-up: a slot missed while the box was down is sent once if we're
    within catchup_hours (2 h) of it, otherwise recorded as skipped. After a deploy/restart (hold_before set), a missed slot is
    auto-run once if we are still within restart_catchup_minutes (default 60); older than that still needs owner send_now.
    Failed sends retry with backoff (2, 10, 30 min). The breaking-alert trigger (run_breaking) runs first, so an alert takes
    precedence over a brief due in the same tick."""
    c = cfg(); at = at or now(); res = []
    with _LOCK:
        try: res += run_breaking(at, c)   # CoS Nov 1: breaking runs BEFORE the brief slots, so it takes precedence (see breaking_collisions)
        except Exception as ex: traceback.print_exc(); log(f"breaking check failed: {ex}", "error")
        d0 = at.astimezone(ET).date()
        k = db(); fresh = k.execute("SELECT COUNT(*) FROM slot_runs").fetchone()[0] == 0; k.close()
        for day in (d0 - timedelta(days=1), d0):
            for s in SLOTS:
                t = slot_time(day, s, c); key = slot_key(day, s)
                if t > at: continue
                k = db(); r = k.execute("SELECT * FROM slot_runs WHERE slot_key=?", (key,)).fetchone()
                late = (at - t) > timedelta(hours=float(c["catchup_hours"]))
                if r is None:
                    if key in (c.get("restart_catchup_skip") or []) and (at - t) > timedelta(minutes=5):
                        # Dec 4 2026: owner has not approved a catch-up of this slot. Never auto-send it (restart or clean handoff).
                        # No row is written, so an owner send_now stays possible; the normal "skipped" record lands after catchup_hours.
                        if key not in HELD:
                            HELD[key] = iso(at); log(f"slot {key} ({fmt_et(t)}): held: listed in restart_catchup_skip; catch-up needs owner OK (send_now)", "slot")
                            print(f"newsletter slot {key} ({fmt_et(t)}): HELD, not sent: in restart_catchup_skip; owner send_now only", flush=True)
                        k.close(); continue
                    if hold_before is not None and t < hold_before and not late and not c.get("paused") and (at - t) > timedelta(minutes=5):
                        # Dec 4 2026: a deploy at 6:54 AM ET left the 7:00 brief unsent. Auto-run a missed slot once if we are still
                        # inside restart_catchup_minutes (default 60). Idempotent (slot_runs PK, UNIQUE(subscriber, slot), Resend key).
                        # Older than that: still leave it for an owner-approved /internal/newsletter/send_now (no row is written).
                        window = timedelta(minutes=float(c.get("restart_catchup_minutes") or 60))
                        if (at - t) > window:
                            if key not in HELD:
                                HELD[key] = iso(at); log(f"slot {key} ({fmt_et(t)}): held: missed while this instance was down; more than {int(window.total_seconds()//60)} min late, catch-up needs owner OK (send_now)", "slot")
                                print(f"newsletter slot {key} ({fmt_et(t)}): HELD, not sent: more than {int(window.total_seconds()//60)} min late after a restart; owner send_now only", flush=True)
                            k.close(); continue
                    if c.get("paused"): status, note = "paused", "pause-all was on at slot time"
                    elif late and fresh: status, note = "skipped", "before the newsletter was installed"
                    elif late: status, note = "skipped", f"missed (worker or box down at slot time); more than {c['catchup_hours']} h late, so not sent"
                    else:
                        status, note = "running", ("catch-up send" if (at - t) > timedelta(minutes=5) else "on time")
                        if note == "catch-up send": print(f"newsletter slot {key} ({fmt_et(t)}): catch-up send starting ({int((at - t).total_seconds()//60)} min late)", flush=True)
                    try: k.execute("INSERT INTO slot_runs(slot_key,slot_time,status,started,note) VALUES(?,?,?,?,?)", (key, iso(t), status, iso(at), note)); k.commit()
                    except sqlite3.IntegrityError: k.close(); continue
                    k.close(); log(f"slot {key} ({fmt_et(t)}): {status}: {note}", "slot")
                    if status != "running": res.append((key, status)); continue
                elif r["status"] != "running": k.close(); continue
                else:
                    if (at - t) > timedelta(hours=float(c["catchup_hours"]) + 1):   # stop retrying well after the window
                        k.execute("UPDATE sends SET status='gave_up', error=COALESCE(error,'')||' (retry window closed)' WHERE slot_key=? AND status IN ('queued','failed')", (key,))
                        # Dec 5 2026: close the slot for good. Before this it stayed 'running' forever and run_slot kept inserting a fresh queued row for
                        # every subscriber each tick (4,000+ rows on Dec 4 evening once the sends table had lost its UNIQUE key).
                        agg = {x["status"]: x["n"] for x in k.execute("SELECT status, COUNT(*) n FROM sends WHERE slot_key=? GROUP BY status", (key,))}
                        if not agg.get("sending"):
                            k.execute("UPDATE slot_runs SET status=?, n_targets=?, n_sent=?, n_failed=?, n_skipped=?, finished=? WHERE slot_key=?",
                                      ("done_with_errors" if (agg.get("sent", 0) < sum(agg.values())) else "done", sum(agg.values()), agg.get("sent", 0),
                                       agg.get("gave_up", 0) + agg.get("failed", 0) + agg.get("uncertain", 0) + agg.get("blocked_qa", 0),
                                       agg.get("skipped_empty", 0) + agg.get("skipped_inactive", 0), iso(now()), key))
                            k.commit(); k.close(); continue
                        k.commit()
                    k.close()
                st, agg = run_slot(key, s, at if r is None else max(parse_t(r["started"]) or at, t), c)
                res.append((key, st))
        try: res += [("crime_alert", x[1]) for x in run_crime_alerts(at, c)]   # t392: gated off unless crime_alerts.enabled
        except Exception as ex: traceback.print_exc(); log(f"crime alert check failed: {ex}", "error")
        try: res += check_missed_sends(at, c)
        except Exception as ex: traceback.print_exc(); log(f"missed-send check failed: {ex}", "error")
    return res

_MISSED = {"checked": 0.0}
def check_missed_sends(at=None, c=None):
    """Dec 5 2026 (Matt t602u): the 7 PM Dec 4 brief never went out and nobody knew. For each brief slot of the last 24 h that is more than
    missed_send_alert_minutes old and not deliberately held/paused/skipped: if nothing was sent to any active subscriber, log it as a
    'missed_send' event and email the owner once per slot and reason. Reads only; never sends a brief. -> [(key, 'missed_send_alert')]"""
    c = c or cfg(); at = at or now()
    if not c.get("missed_send_alert", True) or c.get("paused"): return []
    if time.time() - _MISSED["checked"] < 60: return []
    _MISSED["checked"] = time.time()
    grace = timedelta(minutes=float(c.get("missed_send_alert_minutes") or 10)); out = []
    d0 = at.astimezone(ET).date(); k = db()
    try:
        active = k.execute("SELECT COUNT(*) FROM subscribers WHERE status='active'").fetchone()[0]
        if not active: return []
        for day in (d0 - timedelta(days=1), d0):
            for sl in SLOTS:
                t = slot_time(day, sl, c); key = slot_key(day, sl)
                if t + grace > at or at - t > timedelta(hours=24) or key in (c.get("missed_send_alert_ack") or []): continue
                if key in (c.get("restart_catchup_skip") or []) and not k.execute("SELECT 1 FROM slot_runs WHERE slot_key=?", (key,)).fetchone(): why = "held by restart_catchup_skip and never approved"
                else:
                    sent = k.execute("SELECT COUNT(*) FROM sends WHERE slot_key=? AND status='sent'", (key,)).fetchone()[0]
                    if sent: continue
                    r = k.execute("SELECT status, note FROM slot_runs WHERE slot_key=?", (key,)).fetchone()
                    if r and r["status"] == "skipped" and "before the newsletter was installed" in str(r["note"] or ""): continue
                    agg = {x["status"]: x["n"] for x in k.execute("SELECT status, COUNT(*) n FROM sends WHERE slot_key=? GROUP BY status", (key,))}
                    if agg.get("skipped_empty") and len(agg) == 1: why = "every send skipped as empty"
                    else: why = ("no slot run recorded" if not r else f"slot status {r['status']}, sends {agg or 'none'}")
                tag = f"MISSED SEND {key}"
                if k.execute("SELECT 1 FROM events WHERE kind='missed_send' AND detail LIKE ?", (tag + "%",)).fetchone(): continue
                msg = f"{tag}: nothing was sent to {active} active subscriber(s) {int((at - t).total_seconds() // 60)} min after {fmt_et(t)} ({why})"
                k.execute("INSERT INTO events(ts,kind,detail) VALUES(?,?,?)", (iso(now()), "missed_send", msg[:1000])); k.commit()
                print(msg, flush=True); out.append((key, "missed_send_alert"))
                _owner_alert(f"[BLACKOUT.NETWORK] Scheduled brief NOT sent: {fmt_et(t)}", msg + "\n\nNo catch-up is sent automatically. Check /internal/newsletter/status, the QA gate and the schema check, then decide on send_now.", c)
    finally: k.close()
    return out

def _owner_alert(subject, body, c=None):
    """One plain email to the owner through the live Resend key (ops alert, not a brief; never to subscribers)."""
    c = c or cfg(); to = (c.get("owner_alert_email") or "").strip()
    if not to or sender_status("issue")["mode"] != "resend": return False
    try:
        e = env()
        p = {"from": formataddr((c["from_name"], c["from_email"])), "to": [to], "subject": subject[:200], "text": body}
        code, _b = _http_json("https://api.resend.com/emails", p, {"Authorization": "Bearer " + e["RESEND_API_KEY"], "Idempotency-Key": "bn-opsalert-" + h(subject + body[:80], 24)})
        return code < 300
    except Exception as ex:
        print(f"owner alert email failed: {type(ex).__name__}: {ex}", flush=True); return False

def cleanup_outbox(days=None):
    days = days if days is not None else int(cfg()["outbox_retention_days"])
    cut = time.time() - days * 86400; n = 0
    for f in (os.listdir(P["outbox"]) if os.path.isdir(P["outbox"]) else []):
        if f.startswith("sample_issue"): continue
        p = os.path.join(P["outbox"], f)
        if os.path.isfile(p) and os.path.getmtime(p) < cut: os.remove(p); n += 1
    keep = float(cfg().get("dedupe_days") or 14) + 1
    k = db(); k.execute("DELETE FROM sent_items WHERE sent_at<?", (iso(now() - timedelta(days=keep)),)); k.commit(); k.close()
    return n

# ------------------------------------------------------------------ background worker (separate light process, launched like streams_worker)
_W = {"checked": 0}
def worker_alive():
    try:
        pid = int(open(P["pid"]).read().strip())
        return "newsletter_worker" in open(f"/proc/{pid}/cmdline").read()
    except Exception: return False
def ensure_worker(force=False):
    if os.environ.get("NEWSLETTER_NO_WORKER"): return False
    if not force and time.time() - _W["checked"] < 60: return None
    _W["checked"] = time.time()
    if worker_alive(): return True
    os.makedirs(os.path.join(BASE, "logs"), exist_ok=True)
    lg = open(os.path.join(BASE, "logs", "newsletter_worker.log"), "a")
    subprocess.Popen(["nice", "-n", "10", "python3", P["worker"]], cwd=BASE, stdout=lg, stderr=lg, stdin=subprocess.DEVNULL, start_new_session=True)
    return True

# ------------------------------------------------------------------ admin
def admin_login(d, ip):
    k = db(); ipk = h("adm:" + (ip or "?"))
    try:
        if hits(k, "admin_fail", ipk, 600) >= 5: return 429, {"ok": False, "message": "Too many attempts. Wait 10 minutes."}
        try: real = open(P["pass"]).read().strip()
        except Exception: return 503, {"ok": False, "message": "Admin passcode file (ADMIN_PASSCODE.txt) is missing."}
        given = str(d.get("passcode") or "")
        if given and real and hmac.compare_digest(given.encode(), real.encode()):
            log("admin unlocked", "admin")
            return 200, {"ok": True, "session": make_token("admin", 0, 8 * 3600, ph=h(real, 12))}
        hit(k, "admin_fail", ipk); k.commit()
        return 403, {"ok": False, "message": "Wrong passcode."}
    finally: k.close()
def admin_ok(d):
    st, p = read_token(d.get("session"), "admin")
    if st != "ok": return False
    try: return p.get("ph") == h(open(P["pass"]).read().strip(), 12)   # changing the passcode ends every admin session
    except Exception: return False

def mask_email(e):
    l, _, d = (e or "").partition("@")
    return (l[:2] + "•" * max(1, min(6, len(l) - 2))) + "@" + d

def crime_diag(sub, at, c):
    """Read-only facts for the crime floor (probe only). Uses the same pool the send path uses (LIMIT 4000, _on_wire_sql);
    never SELECT * of the whole window (that closed the #652/#654 dry-run connections once the hub was attached)."""
    out = {}
    try:
        S = src()
        try:
            out["clusters_total"] = S.execute("SELECT COUNT(*) n FROM clusters").fetchone()[0]
            out["category_like_crime_total"] = S.execute("SELECT COUNT(*) n FROM clusters WHERE category LIKE '%rime%'").fetchone()[0]
            sample = S.execute("SELECT cluster_id, category, event_time, first_seen, rank, watchlist FROM clusters WHERE category LIKE '%rime%' OR cluster_id LIKE 'h-%' ORDER BY first_seen DESC LIMIT 5").fetchall()
            out["latest_crime_rows"] = [{"id": r["cluster_id"], "cat": r["category"], "event_time": r["event_time"], "first_seen": r["first_seen"], "rank": r["rank"], "watchlist": r["watchlist"]} for r in sample]
        finally:
            S.close()
        for h in (12, 24):
            pool = _wire_crime_pool(at, h)
            out[f"h{h}"] = {"pool_after_gates": len(pool),
                            "sample": [{"id": x["cluster_id"], "age_h": x.get("age_h"), "place": x.get("place"), "rank": x.get("rank")} for x in pool[:8]]}
        hist, sent_titles = _history(sub.get("id"), at, c)
        out["history_ids"] = len(hist); out["sent_titles"] = len(sent_titles)
        items, tiers = crime_floor_fill(sub, at, c, [], hist=hist, sent_titles=sent_titles)
        out["floor_fill_from_empty"] = {"n": len(items), "tiers": tiers,
                                        "items": [{"id": x.get("cluster_id"), "tier": x.get("tier"), "age_h": x.get("age_h"), "title": x.get("title"), "place": x.get("place")} for x in items]}
    except Exception as ex:
        out["error"] = f"{type(ex).__name__}: {ex}"[:300]
    return out

_PROBE_JOBS = {}

def probe_async_start(email, slot=None, profile=False):
    """Run probe_subscriber on a background thread and return {"job": id}: the full dry run takes minutes on the CPU-bound web node and the public proxy
    closes a request that long (Dec 5 2026). Box-signed status endpoint only; read-only like the probe. With profile=True the result carries the top
    cumulative cProfile lines of the build so the slow step is visible."""
    import threading, time as _t, uuid
    for k_ in sorted(_PROBE_JOBS, key=lambda k: _PROBE_JOBS[k].get("t0", 0))[:-4]: _PROBE_JOBS.pop(k_, None)
    jid = uuid.uuid4().hex[:10]; job = {"state": "running", "t0": _t.time()}; _PROBE_JOBS[jid] = job
    def run():
        prof = None
        try:
            if profile:
                import cProfile; prof = cProfile.Profile(); prof.enable()
            out = probe_subscriber(email, slot)
            if prof:
                prof.disable()
                import pstats, io
                s = io.StringIO(); pstats.Stats(prof, stream=s).sort_stats("cumulative").print_stats(45)
                out["profile_top"] = s.getvalue()[-9000:]
            job["probe"] = out; job["state"] = "done"
        except Exception as ex:
            job["state"] = "error"; job["error"] = f"{type(ex).__name__}: {ex}"[:300]
        job["elapsed_s"] = round(_t.time() - job["t0"], 1)
    threading.Thread(target=run, name="nl-probe", daemon=True).start()
    return {"job": jid}

def probe_async_get(jid):
    import time as _t
    j = _PROBE_JOBS.get(str(jid))
    if not j: return {"state": "unknown"}
    out = {k: v for k, v in j.items() if k != "t0"}
    out["age_s"] = round(_t.time() - j["t0"], 1)
    return out

def probe_ledger_check(items):
    """Read-only (dry-run proof): for each {url, sha, dh, ph} the box hashed from the public site, does the persistent image ledger already hold that picture for
    ANYTHING (same URL, same file bytes, or a near-duplicate by dHash/pHash)? -> {"n_ledger": rows, "results": [{"url", "dup": row-or-None}]}. Never writes."""
    import image_ledger as IL
    res = []
    for it in list(items or [])[:60]:
        try:
            dh = it.get("dh"); ph = it.get("ph")
            dup = IL.find_dup(url=it.get("url") or "", sha=it.get("sha") or "", dh=int(dh) if dh is not None else None, ph=int(ph) if ph is not None else None, story="nl:probe-readonly")
        except Exception as ex:
            dup = {"error": f"{type(ex).__name__}: {ex}"[:120]}
        res.append({"url": it.get("url"), "dup": dup})
    return {"n_ledger": IL.count(), "results": res}

def probe_subscriber(email, slot=None):
    """Read-only dry run for ONE active subscriber, through the same audience -> build_issue -> render -> qa_gate path a scheduled send uses.
    Never sends, never writes a send/sent_items/mail_log row. -> dict of facts (no address, no HTML) so a missing weather or crime section
    can be explained from the live node. Box-signed /internal/newsletter/status only (probe_email)."""
    em = str(email or "").strip().lower(); c = cfg()
    sub = next((s for s in audience(c).values() if str(s.get("email") or "").lower() == em), None)
    if not sub: return {"found": False}
    at = now(); slot = slot if slot in ("morning", "evening") else next_slots(at, 1, c)[0]["slot"]
    out = {"found": True, "id": sub["id"], "slot": slot, "area": sub.get("loc_label"), "loc_kind": sub.get("loc_kind"), "loc_cc": sub.get("loc_cc"),
           "has_latlon": sub.get("loc_lat") is not None and sub.get("loc_lon") is not None, "crime_brief": int(_row_get(sub, "crime_brief", 0) or 0),
           "weather_env_off": os.environ.get("BN_NL_WEATHER", "").strip() == "0", "weather_cfg_off": c.get("weather_section", True) is False,
           "v4_env_off": os.environ.get("BN_NL_V4", "").strip() == "0", "template": c.get("template"), "crime_news_env": os.environ.get("BN_CRIME_NEWS")}
    try:
        import newsletter_wx as WX, time as _t
        t0 = _t.time(); lat, lon = sub.get("loc_lat"), sub.get("loc_lon")
        if lat is not None and lon is not None:
            for nm, fn in (("nws_days", lambda: WX._nws_days(float(lat), float(lon))), ("nws_alerts", lambda: WX._local_alerts(float(lat), float(lon)))):
                try: v = fn(); out["wx_" + nm] = "none" if v is None else ("ok:%d" % len(v.get("days", v) if isinstance(v, dict) else v))
                except Exception as ex: out["wx_" + nm] = f"EXC {type(ex).__name__}: {ex}"[:160]
        out["wx_probe_s"] = round(_t.time() - t0, 2)
    except Exception as ex: out["wx_probe"] = f"EXC {type(ex).__name__}: {ex}"[:160]
    try:
        import crime as CR
        lab = str(sub.get("loc_label") or ""); q = lab.split(" ")[-1] if sub.get("loc_kind") == "zip" else lab
        d = CR.lookup(q) if q else None
        out["crime_lookup_ok"] = bool(d and d.get("ok")); out["crime_county"] = bool(d and d.get("county")); out["crime_feed"] = bool(d and d.get("feed"))
    except Exception as ex: out["crime_lookup"] = f"EXC {type(ex).__name__}: {ex}"[:160]
    import nl_images as _NID, time as _tm
    _t0 = _tm.time()
    with _NID.DryRun():   # a probe never claims or seeds an image
        issue = build_issue(dict(sub), at=at, slot=slot, c=c)
        out["build_issue_s"] = round(_tm.time() - _t0, 1)
        _w = issue.get("weather")
        L0 = links_for(sub, c); L0["_row"] = sub; _t1 = _tm.time(); _s0, _hb0, _tx0 = render(issue, L0, c); out["render_s"] = round(_tm.time() - _t1, 1)
    w = issue.get("weather"); cr = issue.get("crime")
    out["issue_weather"] = None if not w else {"scope": w.get("scope"), "label": w.get("label"), "forecast_days": len((w.get("fc") or {}).get("days") or []),
                                               "alerts": len(w.get("alerts") or []), "nat_alerts": len(w.get("nat_alerts") or []), "storms": len(w.get("storms") or [])}
    try: out["crime_diag"] = crime_diag(sub, at, c)
    except Exception as ex: out["crime_diag"] = {"error": str(ex)[:200]}
    out["issue_crime"] = None if not cr else {"label": cr.get("label"), "lines": len(cr.get("lines") or []), "items": len(cr.get("items") or [])}
    subj, hb, tx = _s0, _hb0, _tx0
    out["html_bytes"] = len(hb.encode()); out["html_has_weather"] = hb.upper().count("WEATHER · ") + hb.upper().count("WEATHER &MIDDOT; ")
    out["html_has_weather_alerts"] = hb.upper().count("MAJOR WEATHER ALERTS"); out["html_has_crime"] = hb.upper().count("CRIME NEAR YOU")
    out["v5_storm_check"] = "STORM CHECK" in hb.upper(); out["v5_nlwx_img"] = "/nlwx/" in hb
    try:   # Dec 2: the hourly chart URL (weather numbers only, signed) so the box can fetch it from the public site and prove HTTP 200
        _m = re.search(r'src="([^"]*/nlwx/[A-Za-z0-9_-]+\.[0-9a-f]{20}\.png)"', hb)
        out["v5_nlwx_url"] = _m.group(1) if _m else None
        out["v5_hazard_photos"] = re.findall(r"/bnt/media/(nlhaz[a-z]+-d\.jpg)", hb); out["v5_places"] = re.findall(r"ALEUTIAN[^<]{0,40}", hb.upper())[:3]
    except Exception: pass
    out["v5_wx_photo"] = "/bnt/media/nlwx" in hb; out["v5_crime_photo"] = "/bnt/media/nlcrime" in hb
    out["v5_crime_bars"] = "VIOLENT" in hb.upper() and "PROPERTY" in hb.upper() and "per 100,000" in hb
    out["v5_tiles"] = "CHANCE OF RAIN" in hb.upper() and "TEMPERATURE" in hb.upper()
    out["text_has_weather"] = "WEATHER" in tx.upper().split("MAJOR WEATHER")[0] and "WEATHER ·" in tx.upper(); out["text_has_crime"] = "CRIME NEAR YOU" in tx.upper()
    out["text_has_storm_check"] = "STORM CHECK" in tx.upper() or "No major storms" in tx or "Major storm" in tx
    out["stories_main"] = len(issue.get("main") or []); out["layout"] = "v4" if (lambda m: m.on(c))(__import__("newsletter_v4")) else "v2/v1"
    qa = qa_gate(issue, subj, hb, tx, c); out["qa_ok"] = None if qa is None else bool(qa["ok"]); out["qa_blockers"] = [] if not qa else qa["blockers"][:3]
    try:   # Dec 5 2026 (Matt pt647u): proof facts, read-only. Every picture of the brief, whether the ledger holds it for anything else, the crime
        # section's stories (tier, source date, age) and how old every story is by the source's own date. No addresses, no HTML.
        import nl_images as _NI
        srcs = [u for u in re.findall(r'<img[^>]+src="([^"]+)"', hb) if "/bnt/media/" in u or "/og/card/" in u]
        IL = _NI._il(); key = lambda u: IL.url_key(u) if IL else u
        out["images"] = [{"src": u, "unique_in_brief": srcs.count(u) == 1, "ledger_owner": (IL.owner(u) if IL else None)} for u in srcs]
        out["images_picked"] = _NI.report(issue)
        out["images_all_unique"] = len({key(u) for u in srcs}) == len(srcs)
        out["images_none_in_ledger_for_another"] = all(((IL.owner(u) if IL else None) in (None,) or str(IL.owner(u)).startswith("nl:")) for u in srcs)
        crx = (issue.get("crime") or {}).get("items") or []
        out["crime_stories"] = len(crx); out["crime_tiers"] = (issue.get("crime") or {}).get("tiers")
        out["crime_items"] = [{"title": x.get("title"), "tier": x.get("tier"), "date": x.get("date"), "age_h": (round(_crime_age_h(x, issue["end"]), 1) if _crime_age_h(x, issue["end"]) is not None else None)} for x in crx]
        ages = []
        for sec in ("near", "main", "politics", "notable", "updates", "follow"):
            for it in issue.get(sec) or []:
                t = _event_time(it); ages.append({"sec": sec, "id": it.get("cluster_id"), "age_h": round((issue["end"] - t).total_seconds() / 3600, 1) if t else None})
        out["story_ages"] = ages
        out["story_list"] = [{"sec": sec, "id": it.get("cluster_id"), "rank": it.get("rank"), "title": it.get("title"), "where": it.get("where"),
                              "source_time": iso(_event_time(it)) if _event_time(it) else None, "sources": it.get("eff"), "category": it.get("category")}
                             for sec in ("near", "main", "politics", "notable", "updates", "follow") for it in issue.get(sec) or []]
        out["window_start"] = iso(issue.get("start")) if isinstance(issue.get("start"), datetime) else str(issue.get("start"))
        out["window_end"] = iso(issue.get("end"))
        out["crime_window_h"] = float(c.get("crime_max_age_hours") or 12); out["crime_widen_h"] = float(c.get("crime_widen_max_hours") or 24)
        _ids = [x.get("cluster_id") for x in crx]; _main_ids = {it.get("cluster_id") for sec in ("near", "main", "politics", "notable", "updates", "follow") for it in issue.get(sec) or []}
        out["crime_not_in_other_sections"] = not (set(_ids) & _main_ids)
        out["crime_sources"] = sorted({str(x.get("source") or "") for x in crx})
        out["stories_total"] = brief_story_count(issue)
        out["all_stories_new"] = all(a_["age_h"] is None or a_["age_h"] <= float(c.get("new_max_age_hours") or 24) for a_ in ages)
    except Exception as ex: out["proof_error"] = f"{type(ex).__name__}: {ex}"[:200]
    return out

def preview_issue(at=None, c=None):
    """The next issue as a 'twice daily, all categories' subscriber with no send history would get it."""
    c = c or cfg(); at = at or now()
    k = db(); last = k.execute("SELECT MAX(slot_time) FROM slot_runs WHERE status LIKE 'done%'").fetchone()[0]; k.close()
    nxt = next_slots(at, 1, c)[0]
    since = max(parse_t(last) or at - timedelta(hours=12), at - timedelta(hours=float(c["max_window_hours"])))
    issue = build_issue({"id": None, "frequency": "twice", "interests": '["all"]'}, at=at, since=since, slot=nxt["slot"], c=c)
    base = c["base_url"].rstrip("/")
    L = {"unsubscribe": f"{base}/newsletter", "manage": f"{base}/newsletter", "categories": f"{base}/newsletter", "sources": f"{base}/newsletter",
         "scoring": f"{base}/wire", "site": f"{base}/#wire", "_row": None}
    import nl_images as _NID
    with _NID.DryRun(): subj, hb, tx = render(issue, L, c)
    return issue, subj, hb, tx, nxt

def admin_stats():
    c = cfg(); k = db()
    try:
        cnt = {r["status"]: r["n"] for r in k.execute("SELECT status, COUNT(*) n FROM subscribers GROUP BY status")}
        freq = {r["frequency"]: r["n"] for r in k.execute("SELECT frequency, COUNT(*) n FROM subscribers WHERE status='active' GROUP BY frequency")}
        d0 = (now() - timedelta(days=13)).astimezone(ET).date(); growth = []
        for i in range(14):
            dd = d0 + timedelta(days=i); a0 = datetime(dd.year, dd.month, dd.day, tzinfo=ET); a, b = iso(a0), iso(a0 + timedelta(days=1))
            growth.append({"day": dd.isoformat(),
                           "signups": k.execute("SELECT COUNT(*) FROM subscribers WHERE created>=? AND created<?", (a, b)).fetchone()[0],
                           "confirmed": k.execute("SELECT COUNT(*) FROM subscribers WHERE confirmed_at>=? AND confirmed_at<?", (a, b)).fetchone()[0],
                           "unsubscribed": k.execute("SELECT COUNT(*) FROM subscribers WHERE unsubscribed_at>=? AND unsubscribed_at<?", (a, b)).fetchone()[0]})
        runs = [dict(r) for r in k.execute("SELECT * FROM slot_runs ORDER BY slot_time DESC LIMIT 20")]
        for r in runs:
            x = k.execute("SELECT COALESCE(SUM(n_main),0) m, COALESCE(SUM(n_notable),0) n, COALESCE(SUM(n_watch),0) w, COALESCE(SUM(quiet),0) q FROM sends WHERE slot_key=? AND status='sent'", (r["slot_key"],)).fetchone()
            r.update({"items_main": x["m"], "items_notable": x["n"], "items_watch": x["w"], "quiet": x["q"], "slot_time_et": fmt_et(parse_t(r["slot_time"]))})
        mails = [dict(r) for r in k.execute("SELECT ts,kind,mode,status,outbox_file,subject,error FROM mail_log ORDER BY id DESC LIMIT 15")]
        for m in mails: m["ts_et"] = fmt_et(parse_t(m["ts"]))
        recent = [{"id": r["id"], "email": mask_email(r["email"]), "status": r["status"], "frequency": r["frequency"],
                   "interests": json.loads(r["interests"] or '["all"]'), "created_et": fmt_et(parse_t(r["created"]))}
                  for r in k.execute("SELECT * FROM subscribers ORDER BY id DESC LIMIT 25")]
        ev = [dict(r) for r in k.execute("SELECT ts,kind,detail FROM events ORDER BY id DESC LIMIT 20")]
        for e in ev: e["ts_et"] = fmt_et(parse_t(e["ts"]))
        ed = [dict(r) for r in k.execute("SELECT * FROM editorial ORDER BY added DESC")]
    finally: k.close()
    outbox = len([f for f in os.listdir(P["outbox"]) if f.endswith(".eml")]) if os.path.isdir(P["outbox"]) else 0
    rmin, smin = main_rule(c)
    return {"counts": {"active": cnt.get("active", 0), "pending": cnt.get("pending", 0), "unsubscribed": cnt.get("unsubscribed", 0)},
            "active_by_frequency": freq, "growth": growth, "runs": runs, "mail": mails, "recent": recent, "events": ev, "editorial": ed,
            "next_slots": next_slots(n=4, c=c), "sender": sender_status(), "sender_transactional": sender_status("confirm"), "worker_running": worker_alive(), "outbox_eml": outbox,
            "settings": {x: c[x] for x in ("global_frequency", "paused", "slots", "max_watchlist", "min_main_items", "dedupe_hours", "catchup_hours",
                                           "base_url", "from_email", "from_name", "mailing_address", "live_sending_approved")},
            "rule": {"main_min_rank": rmin, "main_min_sources": smin}, "now_et": fmt_et(now())}

def admin_action(d):
    a = d.get("action")
    if a == "stats": return 200, admin_stats()
    if a == "preview":
        issue, subj, hb, tx, nxt = preview_issue()
        return 200, {"subject": subj, "html": hb, "text": tx, "next": nxt, "counts": {x: len(issue[x]) for x in ("main", "notable", "watchlist")},
                     "range": range_str(issue["start"], issue["end"])}
    if a == "test_outbox":
        issue, subj, hb, tx, nxt = preview_issue()
        msg = build_mime("preview@outbox.invalid", "[TEST] " + subj, hb, tx, cfg()["base_url"].rstrip("/") + "/newsletter", "test")
        ok, mode, f, err = deliver(msg, "test", 0, force_preview=True)
        k = db(); k.execute("INSERT INTO mail_log(ts,kind,subscriber_id,mode,status,outbox_file,subject) VALUES(?,?,?,?,?,?,?)", (iso(now()), "test", None, mode, "sent", f, "[TEST] " + subj)); k.commit(); k.close()
        log(f"admin test issue written to newsletter_outbox/{f}", "admin")
        return 200, {"ok": True, "file": f, "message": f"Written to newsletter_outbox/{f} (plus .eml). Nothing was sent."}
    if a == "test_send":   # one real issue to ONE confirmed subscriber (not recorded as sent, so it never affects dedupe)
        em = str(d.get("email") or "").strip().lower(); c = cfg()
        k = db(); r = k.execute("SELECT * FROM subscribers WHERE email=? AND status='active' AND confirmed_at IS NOT NULL", (em,)).fetchone(); k.close()
        if not r: return 404, {"ok": False, "message": "No confirmed, active subscriber with that address."}
        if d.get("location"):
            loc = geocode_place(d["location"])
            if not loc: return 400, {"ok": False, "message": "location not found"}
            k = db(); _set_loc(k, r["id"], loc); k.commit(); r = k.execute("SELECT * FROM subscribers WHERE id=?", (r["id"],)).fetchone(); k.close()
        sub = dict(r); at = now(); nxt = next_slots(at, 1, c)[0]
        issue = build_issue(sub, at=at, since=at - timedelta(hours=12), slot=nxt["slot"], c=c)
        L = links_for(sub, c); L["_row"] = sub; subj, hb, tx = render(issue, L, c)
        ok, mode, f, err = deliver(build_mime(sub["email"], "[TEST] " + subj, hb, tx, L["unsubscribe"], "issue", c, tracked="stop_tracking" in L), "test_live", sub["id"])
        k = db(); k.execute("INSERT INTO mail_log(ts,kind,subscriber_id,mode,status,outbox_file,subject,error) VALUES(?,?,?,?,?,?,?,?)",
                            (iso(now()), "test_live", sub["id"], mode, "sent" if ok else "failed", f, "[TEST] " + subj, err)); k.commit(); k.close()
        return 200, {"ok": ok, "mode": mode, "id": f, "error": err, "subject": "[TEST] " + subj, "sent_at_et": fmt_et(now()), "html": hb}
    if a == "settings":
        c = cfg(); s = d.get("settings") or {}
        if "global_frequency" in s:
            if s["global_frequency"] not in ("per_subscriber", "once", "twice"): return 400, {"error": "global_frequency must be per_subscriber, once or twice"}
            c["global_frequency"] = s["global_frequency"]
        if "paused" in s: c["paused"] = bool(s["paused"])
        if "slots" in s:
            new = dict(c["slots"])
            for nm in SLOTS:
                v = (s["slots"] or {}).get(nm)
                if v is None: continue
                if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(v)): return 400, {"error": f"{nm} time must be HH:MM (24 h, Eastern)"}
                new[nm] = v
            if new["morning"] >= new["evening"]: return 400, {"error": "the morning time must be earlier than the evening time"}
            c["slots"] = new
        for nm, lo, hi in (("max_watchlist", 0, 10), ("min_main_items", 0, 10)):
            if nm in s:
                try: v = int(s[nm])
                except Exception: return 400, {"error": f"{nm} must be a number"}
                if not lo <= v <= hi: return 400, {"error": f"{nm} must be {lo}–{hi}"}
                c[nm] = v
        save_cfg(c); log(f"admin changed settings: {json.dumps(s)[:300]}", "admin")
        return 200, {"ok": True, "settings": admin_stats()["settings"], "next_slots": next_slots(c=c)}
    if a == "export":
        k = db(); rows = k.execute("SELECT email, frequency, interests, created, confirmed_at FROM subscribers WHERE status='active' ORDER BY id").fetchall(); k.close()
        buf = io.StringIO(); w = csv.writer(buf); w.writerow(["email", "frequency", "interests", "created_utc", "confirmed_utc"])
        for r in rows:
            w.writerow([("'" + r["email"]) if r["email"][:1] in "=+-@" else r["email"], r["frequency"], ",".join(json.loads(r["interests"] or '["all"]')), r["created"], r["confirmed_at"]])
        log(f"admin exported {len(rows)} active subscribers (CSV)", "admin")
        return 200, {"filename": f"blackout_newsletter_active_{now().astimezone(ET).strftime('%Y%m%d')}.csv", "csv": buf.getvalue(), "count": len(rows)}
    if a == "erase":
        k = db()
        try:
            if d.get("id"): r = k.execute("SELECT * FROM subscribers WHERE id=?", (int(d["id"]),)).fetchone()
            else:
                em, _ = validate_email(d.get("email")); em = em or str(d.get("email") or "").strip().lower()
                r = k.execute("SELECT * FROM subscribers WHERE email=?", (em,)).fetchone()
            if not r: return 404, {"ok": False, "message": "No subscriber with that address or id."}
            k.execute("DELETE FROM sent_items WHERE subscriber_id=?", (r["id"],)); k.execute("DELETE FROM sends WHERE subscriber_id=?", (r["id"],))
            k.execute("DELETE FROM follows WHERE subscriber_id=?", (r["id"],))
            k.execute("UPDATE mail_log SET subscriber_id=NULL WHERE subscriber_id=?", (r["id"],))
            k.execute("DELETE FROM attempts WHERE k=?", (h("em:" + r["email"]),))
            k.execute("DELETE FROM subscribers WHERE id=?", (r["id"],)); k.commit()
        finally: k.close()
        removed = 0   # outbox copies addressed to them (preview mode) are erased too
        if os.path.isdir(P["outbox"]):
            for f in os.listdir(P["outbox"]):
                if f.endswith(".eml"):
                    p = os.path.join(P["outbox"], f)
                    try:
                        with open(p, "rb") as fh: head = fh.read(4000).decode("utf-8", "replace")
                        if re.search(r"^To: " + re.escape(r["email"]) + r"\s*$", head, re.M | re.I):
                            os.remove(p); removed += 1
                            hp = p[:-4] + ".html"
                            if os.path.exists(hp): os.remove(hp)
                    except Exception: pass
        log(f"admin erased subscriber #{r['id']} (row, send history and {removed} outbox file(s) deleted)", "admin")
        return 200, {"ok": True, "message": f"Erased subscriber #{r['id']}: their row, send history and {removed} outbox copies are gone."}
    if a == "candidates":
        S = src()
        try:
            rows = S.execute("""SELECT cluster_id,title,category,rank,score,first_seen FROM clusters WHERE watchlist=1 AND first_seen>=?
                                ORDER BY score DESC, rank DESC LIMIT 25""", (iso(now() - timedelta(hours=24)),)).fetchall()
        finally: S.close()
        return 200, {"items": [dict(r) for r in rows]}
    if a in ("editorial_add", "editorial_remove"):
        cid = str(d.get("cluster_id") or "")
        if not re.fullmatch(r"[0-9a-f]{8,40}", cid): return 400, {"error": "cluster_id required"}
        k = db()
        if a == "editorial_add": k.execute("INSERT OR REPLACE INTO editorial(cluster_id,added,note) VALUES(?,?,?)", (cid, iso(now()), str(d.get("note") or "")[:200]))
        else: k.execute("DELETE FROM editorial WHERE cluster_id=?", (cid,))
        k.commit(); k.close(); log(f"admin {a} {cid}", "admin")
        return 200, {"ok": True}
    return 400, {"error": "unknown action"}

# ------------------------------------------------------------------ Follow this story (one click, signed token, no login)
def _story_title(cid):
    try:
        S = src(); r = S.execute("SELECT title FROM clusters WHERE cluster_id=?", (cid,)).fetchone(); S.close()
        return re.sub(r"\s+", " ", r[0]).strip() if r and r[0] else None
    except Exception: return None

def follow(tok, on=True):
    """-> (ok|invalid|inactive|limit, row, cluster_id, title). Idempotent. The token names one subscriber + one story cluster."""
    purpose = "follow" if on else "unfollow"
    st, p = read_token(tok, purpose)
    if st == "invalid" or not p: return "invalid", None, None, None
    cid = str(p.get("c") or "")
    if not re.match(r"^[0-9a-f]{8,40}$", cid): return "invalid", None, None, None
    k = db()
    try:
        r = k.execute("SELECT * FROM subscribers WHERE id=?", (int(p.get("s", 0)),)).fetchone()
        if not r or h(r["email"], 12) != p.get("x"): return "invalid", None, cid, None
        if on and r["status"] != "active": return "inactive", r, cid, None
        title = _story_title(cid); t = iso(now())
        if on:
            n = k.execute("SELECT COUNT(*) FROM follows WHERE subscriber_id=? AND active=1", (r["id"],)).fetchone()[0]
            cur = k.execute("SELECT active FROM follows WHERE subscriber_id=? AND cluster_id=?", (r["id"], cid)).fetchone()
            if not (cur and cur[0]) and n >= int(cfg().get("follow_max") or 50): return "limit", r, cid, title
            k.execute("""INSERT INTO follows(subscriber_id,cluster_id,title,created,active) VALUES(?,?,?,?,1)
                         ON CONFLICT(subscriber_id,cluster_id) DO UPDATE SET active=1, unfollowed_at=NULL, title=COALESCE(excluded.title, follows.title)""",
                      (r["id"], cid, title, t))
        else:
            k.execute("UPDATE follows SET active=0, unfollowed_at=? WHERE subscriber_id=? AND cluster_id=?", (t, r["id"], cid))
            if not title:
                x = k.execute("SELECT title FROM follows WHERE subscriber_id=? AND cluster_id=?", (r["id"], cid)).fetchone(); title = x[0] if x else None
        k.commit()
    finally: k.close()
    log(f"subscriber #{r['id']} {'followed' if on else 'unfollowed'} story {cid}", "follow")
    return "ok", r, cid, title

def follows_of(sid):
    k = db()
    try: return [dict(x) for x in k.execute("SELECT cluster_id, title, created FROM follows WHERE subscriber_id=? AND active=1 ORDER BY created DESC", (sid,))]
    finally: k.close()

# ------------------------------------------------------------------ HTML pages
def page(title, body, robots="noindex"):
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="robots" content="{robots}">' + sitenav.head_html("newsletter") +
            '<link rel="stylesheet" href="/theme.css"><link rel="icon" href="/favicon.ico?v=b2" sizes="any"><link rel="stylesheet" href="/api/newsletter/app.css">'
            '<link rel="stylesheet" href="/api/translate/app.css"></head><body class="nl-page"><a class="skip" href="#main">Skip to content</a>'
            + sitenav.site_top("newsletter") +
            f'<div class="nl-wrap" id="main" role="main">{body}</div>'
            f'<footer>Research-only data · {BRAND} · <a href="/#wire">Dashboard</a> · <a href="/wire">The Wire</a> · <a href="/newsletter">Newsletter</a> · <a href="/privacy">Privacy</a> · <a href="/tos">Terms</a><br>{BRAND} · PO Box 1228, Lake Mary, FL 32746</footer>'
            '<script src="/api/translate/app.js"></script><script src="/api/search/app.js"></script></body></html>')

NL_IMG_HERO = "https://images-assets.nasa.gov/image/iss073e0982450/iss073e0982450~medium.jpg"   # NASA, public domain (ISS, Oct 25 2025)
NL_IMG_STORM = "https://images-assets.nasa.gov/image/iss042e237320/iss042e237320~medium.jpg"  # NASA, public domain (ISS, Feb 9 2015)

def _hm(v):
    try:
        h, m = (int(x) for x in str(v).split(":")[:2]); return f'{(h % 12) or 12}{":%02d" % m if m else ""} {"AM" if h < 12 else "PM"}'
    except Exception: return str(v)

def form_html(mode="page"):
    """Server-rendered signup form (works without JavaScript; app.js enhances it in place). Same field names as before (t1754u redesign).
    mode='comms' is the slim /comms lander: email + button only, source stored as signup_source='comms'."""
    c = cfg(); sl = c["slots"]; slim = (mode == "comms")
    uid = "nlp" if mode == "page" else ("nlcm" if slim else "nlc")
    btn = "Notify me" if slim else "Get the brief"
    am, pm = _hm(sl["morning"]), _hm(sl["evening"])
    extras = ""
    if slim:
        extras = '<input type="hidden" name="next" value="/comms">'
    else:
        cats = "".join(f'<label class="nl-chk"><input type="checkbox" name="interests" value="{E(x)}" checked> {E(x)}</label>' for x in CATEGORIES)
        seg = "".join(f'<label class="nlx-seg"><input type="radio" name="frequency" value="{k}"{" checked" if k == "twice" else ""}><span>{E(v)}</span></label>'
                      for k, v in (("twice", f"{am} + {pm}"), ("morning", am), ("evening", pm)))
        tog = lambda n, t: (f'<label class="nlx-tog"><input type="checkbox" name="{n}" value="1"><span class="nlx-sw" aria-hidden="true"></span><span>{E(t)}</span></label>')
        extras = (f'<fieldset class="nlx-segs"><legend class="nlx-vh">When (Eastern Time)</legend>{seg}</fieldset>'
                  f'<label for="{uid}_loc" class="nl-loc-l nlx-vh">Your area (optional)</label>'
                  f'<input id="{uid}_loc" class="nl-loc" type="text" name="location" maxlength="80" autocomplete="postal-code" placeholder="ZIP or city (optional)">'
                  '<div class="nl-crime nlx-togs">' + tog("crime_brief", "Local crime report") + tog("crime_alerts", "Crime alerts near me") + tog("net_brief", "Network outage report") + '</div>'
                  f'<details class="nl-cats-d"><summary>Topics: all</summary><div class="nl-cats">{cats}</div></details>')
    return (f'<form method="post" action="/api/newsletter/subscribe" class="nl-form nlx-form" data-nl-form novalidate>'
            f'<input type="hidden" name="csrf" value="{E(csrf_token())}"><input type="hidden" name="source" value="{E(mode)}">{extras}'
            f'<label for="{uid}_email" class="nlx-vh">Email address</label>'
            f'<div class="nl-row"><input id="{uid}_email" type="email" name="email" required maxlength="254" autocomplete="email" inputmode="email" placeholder="Your email" aria-describedby="{uid}_msg">'
            f'<button class="pri" type="submit">{E(btn)}</button></div>'
            f'<div class="nl-trk" hidden><label class="nl-chk"><input type="checkbox" name="track_consent" value="1"> {E(TRACK_CONSENT_LABEL)}</label></div>'
            '<div class="nl-hp" aria-hidden="true"><label>Leave this empty <input type="text" name="website" tabindex="-1" autocomplete="off"></label></div>'
            f'<p class="nl-msg" id="{uid}_msg" role="status" aria-live="polite"></p>'
            f'<p class="nl-sm nl-priv">{consent_line(btn, release=("Comms" if slim else ""))}</p></form>')

def consent_line(action="Get the brief", release=""):
    """Signup consent wording (Compliance global-legal-gap K, CASL-grade): names the sender and its contact details and says consent can be withdrawn.
    The submit button itself is the express action; no pre-ticked box. release= names an extra product update (e.g. Comms) when used off /newsletter."""
    c = cfg(); frm = E(c.get("from_email") or "hello@blackout.network"); addr = E((c.get("mailing_address") or DEFAULTS["mailing_address"]).strip())
    extra = f" We will also use this subscription to tell you when {E(release)} is released." if release else ""
    return (f'By tapping <b>{E(action)}</b>, you agree to get the BLACKOUT.NETWORK brief and, if you choose, breaking alerts by email from BLACKOUT.NETWORK '
            f'({frm}, {addr}). We\'ll send a confirmation email first, and nothing else arrives until you confirm.{extra} You can withdraw consent and '
            'unsubscribe at any time with the link in every email. We count opens and clicks to improve the newsletter; in the EEA, UK and Switzerland '
            'only if you tick the box. See our <a href="/privacy#email-tracking">Privacy Policy</a> and <a href="/tos">Terms</a>.')

def _nlx_example():
    """Example issue preview: generic, labeled example data only (no real events, no specific places)."""
    row = lambda k, h, t: f'<div class="nlx-ex-it"><div class="nlx-ex-k">{k}</div><div class="nlx-ex-h">{h}</div><div class="nlx-ex-t">{t}</div></div>'
    days = "".join(f'<div class="nlx-d"><b>{d}</b><span>{hi}&deg;</span><i>{lo}&deg;</i><em>{r}</em></div>'
                   for d, hi, lo, r in (("Today", 78, 64, "40%"), ("Tue", 81, 66, "20%"), ("Wed", 74, 60, "60%"), ("Thu", 72, 58, "10%")))
    return ('<div class="nlx-phone" aria-label="Example issue"><div class="nlx-ex-top"><span>BLACKOUT.NETWORK</span><span class="nlx-ex-tag">Example</span></div>'
            '<div class="nlx-ex-title">Evening brief</div><div class="nlx-ex-sub">The last 12 hours, ranked and sourced.</div>'
            '<div class="nlx-ex-sec">Weather in your area</div>'
            f'<div class="nlx-ex-wx">{days}</div>'
            + row("Weather alert", "Flood watch until 8 PM", "Heavy rain expected after sunset. Example data.")
            + '<div class="nlx-ex-sec">Crime report in your area</div>'
            + row("Last 24 h within 5 km", "3 reports, down from 5 last week", "Theft and burglary, no violent reports. Example data.")
            + '<div class="nlx-ex-sec">Top threats</div>'
            + row("Rank 6 &middot; 3 sources", "Major storm system moving inland", "What happened, where, and the source links. Example data.")
            + row("Rank 5 &middot; 2 sources", "Regional power outages after high winds", "Example data.")
            + '</div>')

def signup_page():
    rmin, smin = main_rule()
    body = ('<section class="nlx-hero" style="background-image:linear-gradient(180deg,rgba(0,0,0,.25),rgba(0,0,0,.72) 55%,#000),url(' + NL_IMG_HERO + ')">'
            '<div class="nlx-hero-in"><div class="nlx-kick">The Brief</div>'
            '<h1>Global threats.<br>Your inbox.</h1>'
            '<p class="nlx-lede">Ranked and sourced, with your local weather. 7 AM and 7 PM ET. Free.</p>'
            '<div id="nl_app" data-mode="page" class="nlx-card">' + form_html("page") + '</div>'
            '<p class="nlx-credit">Photo: NASA, ISS, Oct 2025</p></div></section>'
            '<section class="nlx-show"><div class="nlx-show-tx"><div class="nlx-kick">Inside every issue</div>'
            '<ul class="nlx-list"><li><b>Top threats</b><span>Ranked 0 to 10, with every source linked.</span></li>'
            '<li><b>Your weather</b><span>Forecast and major alerts for your area.</span></li>'
            '<li><b>Local crime</b><span>Optional report for your area.</span></li>'
            '<li><b>Two minutes</b><span>Nothing repeated. Quiet days stay short.</span></li></ul>'
            '<figure class="nlx-fig"><img src="' + NL_IMG_STORM + '" alt="Thunderstorm tops seen from the International Space Station" width="640" height="427">'
            '<figcaption>Thunderstorm from orbit. Photo: NASA, ISS, Feb 2015</figcaption></figure>'
            '<p class="nlx-more"><a href="/newsletter/sample" target="_blank" rel="noopener">See a full sample issue</a></p></div>'
            + _nlx_example() + '</section>'
            '<section class="nlx-fine"><details><summary>How it works</summary><ul>'
            '<li>Double opt-in: we email you a confirmation link. Nothing else is sent until you tap it.</li>'
            f'<li>Top threats are rank {rmin}+ items confirmed by {smin}+ independent sources. <a href="/wire">The Wire</a>.</li>'
            + ('<li>A short watchlist of single-source reports, each labeled UNCONFIRMED.</li>' if watchlist_enabled() else '') +
            '<li>Rare breaking alerts for truly major events only. Turn them off any time from Manage.</li>'
            '<li>Your area is stored as a place name and rough location (about 10 km), never your address.</li>'
            '<li>Every email has one-click unsubscribe and a manage link. No account or login.</li></ul></details>'
            f'<p>{E(PRIVACY)} Your address is never sold, shared or shown publicly.</p><p>{E(DISCLAIMER)}</p>'
            '<p>Photos: NASA (public domain). Example issue shows sample data, not real reports.</p></section>'
            '<script src="/api/newsletter/app.js"></script>')
    return page("Newsletter", body, robots="index")

def result_page(title, msg, ok=True, extra=""):
    """Confirm / unsubscribe / follow / preferences result pages (pt1754u): same look as the signup page, no symbols."""
    return page(title, f'<section class="nl-result nlx-res {"ok" if ok else "warn"}" style="background-image:linear-gradient(180deg,rgba(0,0,0,.35),rgba(0,0,0,.82) 60%,#000),url({NL_IMG_HERO})">'
                f'<div class="nlx-res-in"><div class="nlx-kick">The Brief</div><h1>{E(title)}</h1><p class="nlx-lede">{E(msg)}</p>{extra}'
                '<p class="nlx-res-l"><a href="/">Live site</a><a href="/newsletter">Newsletter</a></p></div></section>')

def tracking_effective(r):
    """What the preferences toggle shows: the subscriber's measurement setting, independent of whether the tracked domain is live yet."""
    tc = _row_get(r, "tracking_consent")
    return tc == 1 if consent_needed(r) else tc != 0

def tracking_fieldset(r):
    on = tracking_effective(r)
    return ('<fieldset id="tracking"><legend>Open and click measurement</legend><input type="hidden" name="trk_present" value="1">'
            f'<label class="nl-chk"><input type="checkbox" name="track_consent" value="1"{" checked" if on else ""}> Count my opens and clicks</label>'
            f'<p class="nl-sm">{E(TRACK_CONSENT_LABEL)} Off means your emails come without the tracking image or tracked links. '
            '<a href="/privacy#email-tracking">How it works</a>.</p></fieldset>')

def prefs_form(tok, r):
    try: ints = json.loads(r["interests"] or '["all"]')
    except Exception: ints = ["all"]
    allc = "all" in ints
    return (f'<form class="nl-form" id="nl_manage" method="post" action="/api/newsletter/manage"><input type="hidden" name="token" value="{E(tok)}">'
            '<fieldset class="nl-freq"><legend>How often</legend>' + "".join(
                f'<label class="nl-radio"><input type="radio" name="frequency" value="{k}"{" checked" if r["frequency"] == k else ""}> {E(v)}</label>' for k, v in FREQS.items()) + '</fieldset>'
            '<fieldset><legend>Categories</legend><div class="nl-cats">' +
            "".join(f'<label class="nl-chk"><input type="checkbox" name="interests" value="{E(x)}"{" checked" if allc or x in ints else ""}> {E(x)}</label>' for x in CATEGORIES) +
            '</div><p class="nl-sm">Leave all ticked (or none) to get every category.</p></fieldset>'
            '<fieldset><legend>Your area</legend><label for="nl_m_loc">US ZIP, city or country (leave empty for none)</label>'
            f'<input id="nl_m_loc" class="nl-loc" type="text" name="location" maxlength="80" value="{E(_row_get(r, "loc_label", "") or "")}" placeholder="e.g. 80202, Denver, CO or Germany">'
            '<p class="nl-sm">Used for the "Near you" section and local breaking alerts. Stored as a place name and rough location only.</p></fieldset>'
            '<fieldset><legend>Breaking alerts</legend><input type="hidden" name="breaking_present" value="1">'
            f'<label class="nl-chk"><input type="checkbox" name="breaking" value="1"{" checked" if _row_get(r, "breaking", 1) else ""}> Send me rare breaking alerts for truly major events (at most 3 a day, 2+ hours apart)</label></fieldset>'
            '<fieldset><legend>Crime in your area</legend><input type="hidden" name="crime_present" value="1">'
            f'<label class="nl-chk"><input type="checkbox" name="crime_brief" value="1"{" checked" if _row_get(r, "crime_brief", 0) else ""}> Include local crime summary in my briefs</label>'
            f'<label class="nl-chk"><input type="checkbox" name="crime_alerts" value="1"{" checked" if _row_get(r, "crime_alerts", 0) else ""}> Real-time crime alerts for my area</label>'
            '<p class="nl-sm">Uses your area above. The summary uses official FBI rates and, in 16 US cities, recent police reports. Alerts cover serious violent reports '
            '(homicide, shooting, robbery, aggravated assault, kidnapping) within about 5 km in cities with near-real-time police data, and count toward the same 3-a-day limit as breaking alerts. '
            '<a href="/wire">See The Wire</a>.</p></fieldset>'
            '<fieldset><legend>Network outages</legend><input type="hidden" name="net_present" value="1">'
            f'<label class="nl-chk"><input type="checkbox" name="net_brief" value="1"{" checked" if _row_get(r, "net_brief", 0) else ""}> Include the network outage report in my briefs</label>'
            '<p class="nl-sm">Internet, mobile, cloud, payments and power outages from official status pages, IODA and ODIN. '
            '<a href="/grid">See the live outage map</a>.</p></fieldset>'
            + tracking_fieldset(r) +
            '<button class="pri" type="submit">Save preferences</button> '
            '<p class="nl-msg" role="status" aria-live="polite"></p></form>')

def _src_li(p):
    meta = " · ".join(x for x in (E(p["type"]), f'rated {int(p["rating"])}/10' if p.get("rating") is not None else "",
                                   f'{p["n"]:,} items seen' if p.get("n") else "") if x)
    return (f'<li><a href="{E(p["url"])}" target="_blank" rel="noopener nofollow">{E(p["name"])}</a> '
            f'<span class="nl-sm">{meta}</span></li>')
def _dir_li(p):
    meta = " · ".join(E(x) for x in (p.get("kind"), p.get("cc"), ("from " + p["reg"]) if p.get("reg") else "") if x)
    return f'<li><a href="{E(p["url"])}" target="_blank" rel="noopener nofollow">{E(p["name"])}</a> <span class="nl-sm">{meta}</span></li>'
def sources_body(tok, r):
    S = suggestions(r); mt = E(tok)
    head = ('<section class="nl-card"><h2>Find new sources</h2>'
            f'<p>Picked for <b>{E(mask_email(r["email"]))}</b> from the categories you get: <b>{"all categories" if S["all"] else E(", ".join(S["have"]))}</b>. '
            'Every suggestion links to the real source. They come from the BLACKOUT.NETWORK <a href="/wire">The Wire</a> (rated 7/10 or higher) '
            'and its global directory of published registries.</p>'
            f'<p><a class="nl-btn" href="/newsletter/manage?token={mt}">Manage my subscription categories</a></p></section>')
    out = [head]
    if not S["mine"]:
        out.append('<section class="nl-card"><p>Source suggestions are still loading. Try again in a few minutes, or <a href="/wire">open The Wire</a>.</p></section>')
    for cat, picks, dirs in S["mine"]:
        blk = [f'<section class="nl-card nl-src"><h3>Because you get {E(cat)}</h3>']
        if picks: blk.append('<p class="nl-sm">Top-rated sources in the catalog for this category:</p><ul class="nl-srclist">' + "".join(_src_li(p) for p in picks) + '</ul>')
        for d, xs in dirs:
            blk.append(f'<p class="nl-sm">From the directory: {E(d)}</p><ul class="nl-srclist">' + "".join(_dir_li(p) for p in xs) + '</ul>')
        blk.append('</section>'); out.append("".join(blk))
    if S["more"]:
        out.append('<section class="nl-card"><h2>Categories you don\'t get yet</h2><p class="nl-sm">Add one to start getting it in your brief. Each shows a few of the sources behind it.</p>')
        for cat, picks in S["more"]:
            out.append(f'<div class="nl-more"><form class="nl-addcat" method="post" action="/api/newsletter/add_category" data-nl-addcat>'
                       f'<input type="hidden" name="token" value="{mt}"><input type="hidden" name="category" value="{E(cat)}">'
                       f'<b>{E(cat)}</b> <button class="pri nl-btn" type="submit">Add this category</button> <span class="nl-msg" role="status" aria-live="polite"></span></form>'
                       + (('<ul class="nl-srclist">' + "".join(_src_li(p) for p in picks) + '</ul>') if picks else '<p class="nl-sm">No catalog sources rated 7+ for this category yet.</p>')
                       + '</div>')
        out.append('</section>')
    out.append('<p class="nl-sm"><a href="/wire">Open The Wire</a></p>'
               '<script src="/api/newsletter/app.js"></script>')
    return "".join(out)

def _follows_card(r):
    fs = follows_of(r["id"])
    if not fs: return ('<section class="nl-card"><h3>Stories you follow</h3><p class="nl-sm">None yet. Tap <b>Follow this story</b> under any item in a brief '
                       'to get its updates.</p></section>')
    li = "".join(f'<li><a href="/wire/{E(f["cluster_id"])}">{E(_cut(f["title"] or f["cluster_id"], 140))}</a> · '
                 f'<a class="nl-sm" href="{E(follow_links(r, f["cluster_id"])["unfollow"])}">Unfollow</a></li>' for f in fs)
    return f'<section class="nl-card"><h3>Stories you follow ({len(fs)})</h3><ul class="nl-srclist">{li}</ul></section>'

def _confirm_result(tok, headers=None, ip=""):
    """Activate a pending subscription (POST only, see handle_get) and return the result page."""
    st, r = confirm(tok)
    if st == "ok":
        _ga4_nl("newsletter_subscribe", headers, ip, campaign="confirm")
        return 200, result_page("You're in", f"{r['email']} gets the {FREQS[r['frequency']].lower()} brief, starting with the next scheduled send. "
                                "One-click unsubscribe in every email.", True,
                                f'<p><a class="nl-btn" href="/newsletter/manage?token={E(sub_token("manage", r))}">Manage preferences</a></p>'), "text/html"
    if st == "already": return 200, result_page("Already confirmed", "This subscription was already confirmed. Nothing changed.", True), "text/html"
    if st == "expired":
        return 410, result_page("Confirmation link expired", f"Confirmation links expire after {cfg()['confirm_ttl_hours']} hours. Sign up again to get a new one.", False,
                                '<p><a class="nl-btn" href="/newsletter">Sign up again</a></p>'), "text/html"
    return 400, result_page("Link not valid", "This confirmation link is invalid, was altered, or the address was unsubscribed since it was sent. Sign up again for a fresh link.", False,
                            '<p><a class="nl-btn" href="/newsletter">Go to signup</a></p>'), "text/html"

def handle_get(path, qs):
    if "/admin" in path: return 404, {"error": "not found"}   # admin is not part of the public node
    if path.startswith("/newsletter/img/"):   # v2 email images (newsletter_img.py): served before, and without, the worker check
        import newsletter_img as NI
        return NI.handle_get(path)
    ensure_worker()
    q1 = lambda k: (qs.get(k) or [""])[0]
    if path.startswith("/api/newsletter/"):
        name = path[len("/api/newsletter/"):]
        if name in ("app.js", "app.css"):
            with open(os.path.join(P["static"], name), "rb") as f: return 200, f.read(), ("application/javascript" if name.endswith(".js") else "text/css")
        if name == "meta":
            c = cfg()
            return 200, {"csrf": csrf_token(), "frequencies": FREQS, "categories": CATEGORIES, "slots": c["slots"], "privacy": PRIVACY,
                         "disclaimer": DISCLAIMER, "rule": dict(zip(("rank", "sources"), main_rule(c))), "confirm_ttl_hours": c["confirm_ttl_hours"]}
        if name == "form": return 200, form_html((qs.get("mode") or ["card"])[0] if (qs.get("mode") or ["card"])[0] in ("card", "page") else "card"), "text/html"
        return 404, {"error": "not found"}
    if path == "/api/newsletter": return 200, {"ok": True, "pages": ["/newsletter", "/newsletter/sample"]}
    if path == "/newsletter": return 200, signup_page(), "text/html"
    if path == "/newsletter/sample":
        issue, subj, hb, tx, nxt = preview_issue()
        bar = (f'<div style="background:{PAL["surf2"]};color:{PAL["mu"]};font:400 12px/1.5 {FB};padding:8px 20px;text-align:left;border-bottom:1px solid {PAL["line"]}">Sample issue, built live from '
               f'the current data window. Subject line: <b style="color:{PAL["tx"]}">{E(subj)}</b> · <a style="{_L}" href="/newsletter">Subscribe</a> · '
               f'<a style="{_L}" href="/#wire">Dashboard</a></div>')
        return 200, re.sub(r'(<body [^>]*>)', lambda m: m.group(1) + bar, hb, count=1), "text/html"
    if path == "/newsletter/confirm":   # scanner-safe double opt-in: GET only shows a button; the POST below activates
        tok = q1("token"); st, r = token_sub(tok, "confirm")
        if st == "ok" and r is not None and r["status"] == "pending":
            return 200, result_page("One more tap", f"Start the {BRAND} brief for {r['email']}.", False,
                                    f'<form method="post" action="/newsletter/confirm"><input type="hidden" name="token" value="{E(tok)}">'
                                    '<button type="submit" class="nl-btn">Yes, start my brief</button></form>'), "text/html"
        return _confirm_result(tok)
    if path == "/newsletter/unsubscribe":
        tok = q1("token"); st, r = unsubscribe(tok, "link")
        if st == "ok":
            undo = (f'<form class="nl-undo" method="post" action="/api/newsletter/resubscribe"><input type="hidden" name="token" value="{E(tok)}">'
                    '<button type="submit" class="nl-btn-ghost">Unsubscribed by mistake? Resubscribe</button></form>') if (r is not None and r["confirmed_at"]) else ""
            return 200, result_page("You're unsubscribed", "You won't get any more newsletter emails at this address. No login needed, and opening this link again changes nothing.", True, undo), "text/html"
        return 400, result_page("Link not valid", "This unsubscribe link is invalid or was altered. Use the unsubscribe link from your most recent email.", False), "text/html"
    if path in ("/newsletter/follow", "/newsletter/unfollow"):
        on = path.endswith("/follow"); tok = q1("token"); st, r, cid, title = follow(tok, on)
        story = f'/wire/{E(cid)}' if cid else "/#wire"; tl = E(title or "this story")
        if st == "ok" and on:
            fl = follow_links(r, cid)
            return 200, result_page("You're following this story", f"Following: {title or 'this story'}. Updates (new independent sources, rank changes) will lead your "
                                    "next brief until you unfollow. No login needed.", True,
                                    f'<p><a class="nl-btn" href="{story}">Open the story</a> <a href="{E(fl["unfollow"])}">Unfollow</a></p>'), "text/html"
        if st == "ok":
            fl = follow_links(r, cid)
            return 200, result_page("Unfollowed", f"You won't get separate updates on: {title or 'this story'}. Your regular brief continues.", True,
                                    f'<p><a class="nl-btn" href="{story}">Open the story</a> <a href="{E(fl["follow"])}">Follow again</a></p>'), "text/html"
        if st == "inactive":
            return 200, result_page("Not currently subscribed", "This address isn't receiving the newsletter, so there is nothing to follow with. Sign up again first.", False,
                                    '<p><a class="nl-btn" href="/newsletter">Sign up</a></p>'), "text/html"
        if st == "limit":
            return 200, result_page("Too many followed stories", f"You already follow {cfg().get('follow_max', 50)} stories. Unfollow some on your manage page first.", False), "text/html"
        return 400, result_page("Link not valid", "This follow link is invalid or was altered. Use the link in your latest email.", False,
                                f'<p><a class="nl-btn" href="{story}">Open the story</a></p>'), "text/html"
    if path == "/newsletter/breaking_off":
        tok = q1("token"); st, r = token_sub(tok, "manage")
        if st != "ok" or r is None:
            return 400, result_page("Link not valid", "This link is invalid or expired. Use the link in your latest email.", False), "text/html"
        k = db(); k.execute("UPDATE subscribers SET breaking=0, updated=? WHERE id=?", (iso(now()), r["id"])); k.commit(); k.close()
        log(f"subscriber #{r['id']} turned breaking alerts off (footer link)", "sub")
        return 200, result_page("Breaking alerts off", "Done. You'll still get your Morning and Evening Briefs. Turn breaking alerts back on any time under Manage.", True,
                                f'<p><a class="nl-btn" href="/newsletter/manage?token={E(tok)}">Manage preferences</a></p>'), "text/html"
    if path == "/newsletter/stop_tracking":   # footer link in tracked emails; GET only shows a button (link scanners never switch it)
        tok = q1("token"); st, r = token_sub(tok, "manage")
        if st != "ok" or r is None:
            return 400, result_page("Link not valid", "This link is invalid or expired. Use the link in your latest email, or your preferences page.", False), "text/html"
        return 200, result_page("Stop tracking my opens and clicks?", "Your emails will then come without the tracking image or tracked links, from the next send. "
                                "You keep getting the newsletter.", False,
                                f'<form method="post" action="/newsletter/stop_tracking"><input type="hidden" name="token" value="{E(tok)}">'
                                '<button type="submit" class="nl-btn">Stop tracking</button></form>'
                                f'<p class="nl-sm"><a href="/newsletter/manage?token={E(tok)}#tracking">Manage preferences</a></p>'), "text/html"
    if path == "/newsletter/manage":
        tok = q1("token"); st, r = token_sub(tok, "manage")
        if st != "ok" or r is None:
            return 400, result_page("Link not valid", "This preferences link is invalid, expired, or the subscription was erased. Use the link in your latest email.", False), "text/html"
        if r["status"] != "active":
            return 200, result_page("Not currently subscribed", "This address isn't receiving the newsletter. Sign up again to restart it.", False,
                                    '<p><a class="nl-btn" href="/newsletter">Sign up</a></p>'), "text/html"
        body = (f'<section class="nl-card" id="categories"><h2>Manage my subscription categories</h2><p>Subscribed: <b>{E(mask_email(r["email"]))}</b>. '
                'Tick the threat categories you want in your brief and choose how often it arrives. Changes apply from the next send.</p>'
                + prefs_form(tok, r) + '</section>'
                f'<section class="nl-card"><h3>Find new sources</h3><p>See top-rated sources and registries for the categories you follow, plus categories you could add.</p>'
                f'<p><a class="nl-btn" href="/newsletter/sources?token={E(tok)}">Find new sources</a></p>'
                f'<p class="nl-sm"><a href="/newsletter/unsubscribe?token={E(sub_token("unsub", r))}">Unsubscribe instead</a></p></section>'
                + _follows_card(r) + '<script src="/api/newsletter/app.js"></script>')
        return 200, page("Subscription categories", body), "text/html"
    if path == "/newsletter/sources":
        tok = q1("token"); st, r = token_sub(tok, "manage")
        if st != "ok" or r is None:
            return 400, result_page("Link not valid", "This link is invalid, expired, or the subscription was erased. Use the Find new sources button in your latest email.", False,
                                    '<p><a class="nl-btn" href="/wire">Open The Wire</a></p>'), "text/html"
        if r["status"] != "active":
            return 200, result_page("Not currently subscribed", "This address isn't receiving the newsletter. Sign up again to restart it.", False,
                                    '<p><a class="nl-btn" href="/newsletter">Sign up</a></p>'), "text/html"
        return 200, page("Find new sources", sources_body(tok, r)), "text/html"
    if path == "/newsletter/admin":
        body = ('<section class="nl-card" id="nla_login"><h2>Newsletter admin</h2><p>Enter the dashboard admin passcode (the same one that changes the scan interval).</p>'
                '<form id="nla_form" class="nl-form" autocomplete="off"><label for="nla_pass">Admin passcode</label><div class="nl-row"><input type="password" id="nla_pass" autocomplete="current-password" required>'
                '<button class="pri" type="submit">Unlock</button></div><p class="nl-msg" role="status" aria-live="polite"></p></form></section>'
                '<div id="nla_app" hidden></div><script src="/api/newsletter/admin.js"></script>')
        return 200, page("Newsletter admin", body), "text/html"
    return 404, {"error": "not found"}

def _form(raw):
    try:
        f = urllib.parse.parse_qs((raw or b"").decode("utf-8", "replace"), keep_blank_values=True)
        return {k: (v if k == "interests" else v[0]) for k, v in f.items()}
    except Exception: return {}

def handle_post(path, d, ip=None, qs=None, headers=None, raw=None):
    if "/admin" in path: return 404, {"error": "not found"}   # admin is not part of the public node
    ensure_worker()
    qs = qs or {}; headers = {k.lower(): v for k, v in (headers or {}).items()}
    html_mode = False
    if not d and raw:   # classic form post (no JavaScript) or RFC 8058 one-click body
        d = _form(raw); html_mode = "x-www-form-urlencoded" in (headers.get("content-type") or "")
    if path in ("/newsletter/unsubscribe", "/api/newsletter/unsubscribe"):
        tok = (qs.get("token") or [""])[0] or d.get("token")
        st, r = unsubscribe(tok, "one-click" if path == "/newsletter/unsubscribe" else "page")
        if path == "/newsletter/unsubscribe": return (200, "Unsubscribed.", "text/plain") if st == "ok" else (400, "Invalid unsubscribe link.", "text/plain")
        return (200, {"ok": True}) if st == "ok" else (400, {"ok": False, "message": "Invalid link."})
    if path == "/api/newsletter/subscribe":
        code, body = subscribe(d, ip or "", headers)
        if html_mode:
            nxt = str(d.get("next") or "")
            if nxt not in ("/comms", "/newsletter"): nxt = "/newsletter"
            return code, result_page("Check your inbox" if body.get("ok") else "Couldn't subscribe", body["message"], bool(body.get("ok")),
                                     "" if body.get("ok") else f'<p><a class="nl-btn" href="{E(nxt)}">Try again</a></p>'), "text/html"
        return code, body
    if not origin_ok(headers): return 403, {"ok": False, "message": "Cross-site request blocked."}
    if path == "/newsletter/confirm": return _confirm_result((qs.get("token") or [""])[0] or d.get("token"), headers=headers, ip=ip or "")
    if path == "/newsletter/stop_tracking":
        tok = (qs.get("token") or [""])[0] or d.get("token"); st, r = token_sub(tok, "manage")
        if st != "ok" or r is None:
            return 400, result_page("Link not valid", "This link is invalid or expired. Use the link in your latest email.", False), "text/html"
        k = db(); set_tracking(k, r["id"], False, "footer link"); k.commit(); k.close()
        return 200, result_page("Tracking off", "Done. From the next send your emails come without the tracking image or tracked links. "
                                "You can turn it back on any time under Manage preferences.", True,
                                f'<p><a class="nl-btn" href="/newsletter/manage?token={E(tok)}#tracking">Manage preferences</a></p>'), "text/html"
    if path == "/api/newsletter/resubscribe":
        ok = resubscribe(d.get("token"))
        if html_mode:
            return (200, result_page("Resubscribed", "Welcome back. You'll get the brief again from the next send.", True), "text/html") if ok else \
                   (400, result_page("Couldn't resubscribe", "The 7-day undo window has passed or the link is invalid. Sign up again instead.", False,
                                     '<p><a class="nl-btn" href="/newsletter">Sign up</a></p>'), "text/html")
        return (200, {"ok": True}) if ok else (400, {"ok": False})
    if path == "/api/newsletter/manage":
        code, body = manage(d.get("token"), d)
        if html_mode: return code, result_page("Preferences saved" if body.get("ok") else "Couldn't save", body["message"], bool(body.get("ok"))), "text/html"
        return code, body
    if path == "/api/newsletter/add_category":
        tok = d.get("token"); code, body = add_category(tok, str(d.get("category") or ""))
        if html_mode:
            back = f'<p><a class="nl-btn" href="/newsletter/sources?token={E(tok or "")}">Back to Find new sources</a></p>'
            return code, result_page("Category added" if body.get("ok") else "Couldn't add", body["message"], bool(body.get("ok")), back), "text/html"
        return code, body
    if path == "/api/newsletter/admin/login": return admin_login(d, ip or "")
    if path == "/api/newsletter/admin":
        if not admin_ok(d): return 401, {"error": "Admin session expired. Unlock again."}
        return admin_action(d)
    return 404, {"error": "not found"}


def render_preview_html(notes, out, at=None, clean=False):
    """Write one preview HTML from the public cluster API plus an analyst notes file. Does not send."""
    import tempfile, urllib.request
    at = at or now()
    os.environ["NEWSLETTER_ANALYSIS_JSON"] = os.path.abspath(notes)
    tmp = tempfile.mkdtemp(prefix="nlpreview_")
    src = os.path.join(tmp, "src.db")
    os.environ["NEWSLETTER_SRC_DB"] = src
    P["src"] = src
    live = False
    try:
        req = urllib.request.Request("https://blackout.network/api/state", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=40) as r:
            data = json.load(r)
        rows = list(data.get("main") or []) + list(data.get("watchlist") or [])
        c = sqlite3.connect(src)
        c.executescript("""
        CREATE TABLE alerts(id TEXT PRIMARY KEY, source TEXT, family TEXT, title TEXT, category TEXT, source_url TEXT,
          event_time TEXT, lat REAL, lon REAL, location TEXT, base INTEGER, official INTEGER, extra TEXT,
          first_seen TEXT, last_seen TEXT, cluster_id TEXT);
        CREATE TABLE clusters(cluster_id TEXT PRIMARY KEY, title TEXT, category TEXT, location TEXT, lat REAL, lon REAL,
          event_time TEXT, first_seen TEXT, updated TEXT, score INTEGER, confidence TEXT, n_items INTEGER, n_families INTEGER,
          families TEXT, links TEXT, watchlist INTEGER, brief TEXT, high_at TEXT, rising INTEGER, mentions_3h INTEGER,
          eff_families INTEGER, rank INTEGER, pushed_at TEXT);
        CREATE TABLE scans(id INTEGER PRIMARY KEY, started TEXT, finished TEXT, trigger TEXT, fetched INTEGER, new_items INTEGER, ok_sources INTEGER, failed_sources INTEGER, error TEXT);
        """)
        for it in rows:
            cid = it.get("cluster_id")
            if not cid: continue
            fs = it.get("first_seen") or it.get("event_time")
            fams = it.get("families") if isinstance(it.get("families"), list) else []
            links = it.get("links") if isinstance(it.get("links"), list) else []
            c.execute("""INSERT OR REPLACE INTO clusters(cluster_id,title,category,location,lat,lon,event_time,first_seen,updated,score,confidence,
                         n_items,n_families,families,links,watchlist,brief,high_at,rising,mentions_3h,eff_families,rank)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (cid, it.get("title"), it.get("category") or "other", it.get("location"), it.get("lat"), it.get("lon"),
                       it.get("event_time"), fs, it.get("updated") or fs, int(it.get("score") or 0), it.get("confidence") or "",
                       int(it.get("n_items") or 0), int(it.get("n_families") or it.get("eff_families") or 0),
                       json.dumps(fams), json.dumps(links), int(it.get("watchlist") or 0), it.get("brief"),
                       it.get("high_at"), int(it.get("rising") or 0), int(it.get("mentions_3h") or 0),
                       int(it.get("eff_families") or 0), int(it.get("rank") or 0)))
        c.commit(); c.close()
        live = True
    except Exception as ex:
        print("live fetch failed:", type(ex).__name__, file=sys.stderr)
        return 1
    issue = build_issue({"id": None, "frequency": "twice", "interests": '["all"]'}, at=at, since=at - timedelta(hours=24), slot=("evening" if at.astimezone(ET).hour >= 12 else "morning"))
    links = {"unsubscribe": "https://blackout.network/newsletter", "manage": "https://blackout.network/newsletter",
             "categories": "https://blackout.network/newsletter", "sources": "https://blackout.network/newsletter",
             "scoring": "https://blackout.network/wire", "site": "https://blackout.network/#wire", "_row": None}
    _subj, html, _text = render(issue, links)
    qa = qa_gate(issue, _subj, html, _text, {"qa_gate": "block"})
    print("QA gate:", "PASS" if qa["ok"] else f"BLOCK ({len(qa['blockers'])})", file=sys.stderr)
    for b in qa["blockers"] + ["warning: " + w for w in qa["warnings"]]: print("  -", b, file=sys.stderr)
    if live and not clean:
        banner = ('<div style="background:#E5E5EA;color:#0B0C0F;font:600 14px/1.45 Inter,system-ui,sans-serif;padding:12px 16px">'
                  'Preview only. Live cluster snapshot from blackout.network/api/state. Nothing was emailed.</div>')
        html = html.replace("<body ", banner + "<body ", 1)
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    with open(out, "w") as f: f.write(html)
    print(out, len(html.encode()))
    return 0


def _cli(argv):
    if len(argv) < 2 or argv[1] != "render-preview":
        print("usage: python3 newsletter.py render-preview --notes FILE --out HTML [--clean]", file=sys.stderr)
        return 2
    notes, out, clean = None, None, False
    i = 2
    while i < len(argv):
        if argv[i] == "--notes" and i + 1 < len(argv): notes = argv[i + 1]; i += 2
        elif argv[i] == "--out" and i + 1 < len(argv): out = argv[i + 1]; i += 2
        elif argv[i] == "--clean": clean = True; i += 1
        else: i += 1
    if not notes or not out:
        print("usage: python3 newsletter.py render-preview --notes FILE --out HTML [--clean]", file=sys.stderr)
        return 2
    return render_preview_html(notes, out, clean=clean)


if __name__ == "__main__":
    sys.exit(_cli(sys.argv))
