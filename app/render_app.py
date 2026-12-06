#!/usr/bin/env python3
"""blackout.network public web node for Render (free web service).

Runs ONLY the read-mostly web front end (server.py handler + add-ons). Everything heavy stays on the box:
no scanner/jet/newsletter scheduler, no Whisper/ffmpeg/yt-dlp/Argos subprocesses, no background harvest loops.
Data arrives from the box via authenticated pushes to /internal/sync/* (see render_sync.py).

Env vars (set in the Render dashboard; never baked into the image):
  BN_SYNC_SECRET     required: shared HMAC secret, same value the scanner node signs its pushes with
  PORT               set by Render (default 10000)
  BN_ADMIN_PASSCODE  optional: admin passcode; otherwise the box pushes it over the sync channel; otherwise a random one (admin unusable)
  NEWSLETTER_SECRET  optional: otherwise pushed by the box (keeps confirm/unsubscribe links valid on both sides)
  BN_PUBLIC_POST_ALLOW optional: extra comma-separated POST path prefixes the public may call
  BN_HANDOFF_URL     optional: where a freshly deployed instance pulls data from the still-running old instance
                     (default: RENDER_EXTERNAL_URL, set by Render; unset locally = handoff off, old behaviour)
  BN_HANDOFF_WAIT_S / BN_HANDOFF_NOPEER_TRIES / BN_HANDOFF_FREEZE_S  optional tuning (defaults 420 / 3 / 120)
Zero-downtime deploys (2026-11-01): see the "deploy handoff" section below.
Newsletter live sending stays locked here: NEWSLETTER_SENDER is forced to preview and no worker runs."""
import os, sys, io, json, time, hmac, hashlib, tarfile, tempfile, threading, subprocess, sqlite3, secrets, traceback, gzip, shutil

BASE = "/workspace/blackout"
os.chdir(BASE); sys.path.insert(0, BASE)
STATE = os.environ.get("BN_STATE_DIR", "/tmp/bn_state")
os.makedirs(STATE, mode=0o700, exist_ok=True)
SECRET_DIR = os.path.join(STATE, "secrets"); os.makedirs(SECRET_DIR, mode=0o700, exist_ok=True)
for k, v in {"NEWSLETTER_NO_WORKER": "1", "BN_NO_STREAMWATCH": "1", "BN_NO_SNAPSHOTS": "1", "BN_WEB_ONLY": "1",
             "NEWSLETTER_ENV": os.path.join(SECRET_DIR, "newsletter.env"), "BN_TRANSLATE_URL": "http://127.0.0.1:9"}.items():
    os.environ[k] = v
os.makedirs(os.path.join(BASE, "logs"), exist_ok=True)
import render_rules as R

# Dec 4 2026 (site stability, Matt: speed first). This one process runs ~15 CPU-hungry background threads (story-writer, depth mirror, warm builds,
# netwatch, hub...) next to the request threads. With CPython's default 5 ms GIL switch interval a request thread that needs the GIL again after
# every socket/DB call waits a full 5 ms turn behind each busy thread, so a 100 ms request took 1-3 s (even /healthz and /). A 1 ms interval
# measured 2.5 s -> 0.12 s for such a request against 12 busy threads, for a small throughput cost. BN_SWITCH_INTERVAL_S=0.005 restores the default.
try:
    sys.setswitchinterval(max(0.0001, float(os.environ.get("BN_SWITCH_INTERVAL_S", "0.001") or 0.001)))
except Exception:
    pass

SYNC_SECRET = os.environ.get("BN_SYNC_SECRET", "")
MAX_PUSH = int(os.environ.get("BN_SYNC_MAX_MB", "96")) * 1024 * 1024
BOOT_ID = secrets.token_hex(8)
BOOTED = time.time()
MANIFEST_F = os.path.join(STATE, "manifest.json")
SYNC = {"last_push": None, "pushes": 0, "files": 0, "bytes": 0, "restored": False, "last_error": None}
FREEZE = {"until": 0.0}          # set on the OLD instance after it hands its Render-owned DBs to a new deploy (see handoff section)
_mlock = threading.Lock()

# ---------- web-only guards: block background loops and subprocesses started by add-ons ----------
BLOCK_THREAD_NAMES = {"bn-search-index", "politics_hist", "politics_markets", "netstatus", "heatmap_geocoder", "solar_seismic_logger",
                      "video-subs-bg", "streams-live", "bcast-text", "bcast-audio"}
BLOCK_TARGETS = {"_loop", "loop", "_warm_loop", "_indexer", "_text_loop", "_audio_loop", "harvest", "scheduler", "jet_loop", "_harvest"}
# Photo worker targets must be allowed: the guard also blocks any name containing "loop"
# (the #228/#229 `_floop` thread was started in logs but never ran).
ALLOW_TARGETS = {"_watch", "bg", "process_request_thread", "_render_bg", "_photo_jobs", "_run_lookup"}
BLOCKED = []
_orig_start = threading.Thread.start
def _guarded_start(self):
    t = getattr(self, "_target", None); tn = getattr(t, "__name__", "") or ""
    if tn not in ALLOW_TARGETS and (self.name in BLOCK_THREAD_NAMES or tn in BLOCK_TARGETS or any(w in tn.lower() for w in ("loop", "harvest", "indexer"))):
        BLOCKED.append(f"thread:{self.name}:{tn}"); return None
    return _orig_start(self)
threading.Thread.start = _guarded_start

class _FakePopen:
    pid = 0; returncode = 0; stdout = stderr = stdin = None
    def __init__(self, args, *a, **k): BLOCKED.append("popen:" + str(args if isinstance(args, str) else " ".join(map(str, args)))[:120])
    def poll(self): return 0
    def wait(self, *a, **k): return 0
    def communicate(self, *a, **k): return ("", "")
    def kill(self): pass
    terminate = kill
    def __enter__(self): return self
    def __exit__(self, *a): return False
def _fake_run(args, *a, **k):
    BLOCKED.append("run:" + str(args if isinstance(args, str) else " ".join(map(str, args)))[:120])
    out = "" if k.get("text") or k.get("universal_newlines") or k.get("encoding") else b""
    return subprocess.CompletedProcess(args, 127, out, out)
subprocess.Popen = _FakePopen; subprocess.run = _fake_run
subprocess.check_output = lambda *a, **k: (_ for _ in ()).throw(subprocess.CalledProcessError(127, a[0] if a else ""))

# ---------- secrets pushed by the box (or env), stored only under /tmp with 0600 ----------
def _write_secret(path, text):
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f: f.write(text)
    os.replace(tmp, path); os.chmod(path, 0o600)
def apply_secrets(d):
    if d.get("admin_passcode") and not os.environ.get("BN_ADMIN_PASSCODE"):
        _write_secret(os.path.join(BASE, "ADMIN_PASSCODE.txt"), str(d["admin_passcode"]).strip() + "\n")
    ns = os.environ.get("NEWSLETTER_SECRET") or d.get("newsletter_secret")
    if ns:   # sender + provider keys come only from Render env vars (never synced, never logged); default stays preview
        snd = (os.environ.get("NEWSLETTER_SENDER") or "preview").strip()
        if snd.lower() == "preview" and os.environ.get("RESEND_API_KEY"): snd = "resend"   # Nov 8 fix: a secrets sync must never silently drop live sending; live_sending_approved still gates
        lines = [f"NEWSLETTER_SECRET={ns}", "NEWSLETTER_SENDER=" + snd]
        lines += [f"{k}={os.environ[k].strip()}" for k in MAIL_ENV_KEYS if os.environ.get(k)]
        _write_secret(os.environ["NEWSLETTER_ENV"], "\n".join(lines) + "\n")
MAIL_ENV_KEYS = ("RESEND_API_KEY", "BREVO_API_KEY", "SENDGRID_API_KEY", "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS", "SMTP_SECURITY")
if os.environ.get("BN_ADMIN_PASSCODE"): _write_secret(os.path.join(BASE, "ADMIN_PASSCODE.txt"), os.environ["BN_ADMIN_PASSCODE"].strip() + "\n")
if os.environ.get("NEWSLETTER_SECRET"): apply_secrets({})

# ---------- newsletter scheduler (t373): 07:00 / 19:00 America/New_York via newsletter.run_due() ----------
# Runs only when newsletter_config.json (pushed by the box) has render_scheduler=true. run_due is idempotent per slot
# (slot_runs + UNIQUE(subscriber, slot)); an flock keeps a second process/instance on this disk from running it at the same time.
def _nl_lookup(NL, em):
    if not em: return None
    k = NL.db()
    try: r = k.execute("SELECT status, created, confirmed_at FROM subscribers WHERE email=?", (str(em).strip().lower(),)).fetchone()
    finally: k.close()
    return dict(r) if r else "not found"
def _nl_breaking(NL):   # Nov 24: read-only breaking-alert state for the signed status (never fails the status call)
    try: return NL.breaking_status()
    except Exception as ex: return {"error": f"{type(ex).__name__}: {ex}"[:200]}
def _nl_guard_paths():
    import disk_persist
    return (os.path.join(BASE, "newsletter.db"), os.path.join(STATE, "newsletter.lastgood.db"),
            [os.path.join(disk_persist.MIRROR, "newsletter.db"), os.path.join(disk_persist.MIRROR, "newsletter.lastgood.db"),
             os.path.join(STATE, "newsletter.lastgood.db")])
def _nl_guard_tick():
    """Dec 2 2026 (Matt: the subscriber list was wiped to 0 rows by a deploy handoff): if the live newsletter.db has no rows and any backup
    does, restore the backup; otherwise keep a fresh last-good copy. Read-only on the live file unless it is empty."""
    import nl_restore_guard as G
    live, lastgood, cands = _nl_guard_paths()
    if not os.path.exists(live) and not any(os.path.exists(p) for p in cands): return
    if G.recover_if_wiped(live, cands, log=lambda m: print(m, flush=True)): return
    G.keep_lastgood(live, lastgood, log=lambda m: print(m, flush=True))
def _nl_mark_restored_if_ready():
    """Dec 4 2026: a deploy at 6:54 AM ET restored newsletter.db from the persistent disk, skipped the handoff (has_data was
    already true), and never set SYNC['restored']. The scheduler then waited forever and the 7:00 brief never ran. If the live
    subscriber DB already has rows, it is ready: mark restored so _nl_tick can call run_due. Never marks an empty DB ready."""
    if SYNC.get("restored"): return
    try:
        import nl_restore_guard as G
        st = G.stats(os.path.join(BASE, "newsletter.db"))
        if st.get("rows", 0) > 0:
            SYNC["restored"] = True
            print(f"newsletter scheduler: newsletter.db ready ({st.get('active', 0)} active/{st['rows']} rows); marking restored", flush=True)
    except Exception:
        traceback.print_exc()

_NL_HB = {"at": 0.0}
def _nl_heartbeat(NL):
    """Dec 4 2026: one line every 10 min (and on the first tick) saying the scheduler is ticking, what is next, and what is held."""
    if time.time() - _NL_HB["at"] < 600: return
    _NL_HB["at"] = time.time()
    try:
        nxt = NL.next_slots(n=2)
        print("newsletter scheduler: ticking; upcoming " + ", ".join(f"{x['key']} ({x['time_et']})" for x in nxt) + f"; held {sorted(NL.HELD) or 'none'}", flush=True)
    except Exception:
        traceback.print_exc()

NL_READY = {"at": None}   # Nov 16: first moment this process could run the scheduler (restored + render_scheduler on)
def _nl_tick():
    import fcntl
    from datetime import datetime as _dt, timezone as _tz, timedelta as _td
    while True:
        time.sleep(45)
        try:
            if FREEZE["until"] > time.time(): continue                      # handing newsletter.db to a new deploy: it runs the next slot
            if HANDOFF.get("state") != "pending": _nl_guard_tick()          # Dec 2: wipe recovery + last-good copy BEFORE any slot can run
            _nl_mark_restored_if_ready()
            if not SYNC.get("restored") and SYNC_SECRET: continue          # wait until newsletter.db is restored from the mirror
            import newsletter as NL
            if not NL.cfg().get("render_scheduler"): continue
            if NL_READY["at"] is None: NL_READY["at"] = _dt.now(_tz.utc) - _td(seconds=60)   # 60 s grace for the first tick
            # A clean deploy handoff means the previous instance was serving until moments ago (it froze for us): run due slots normally.
            hold = None if HANDOFF.get("state") == "done" else NL_READY["at"]
            with open(os.path.join(STATE, "newsletter_sched.lock"), "w") as lk:
                try: fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError: continue
                for key, st in NL.run_due(hold_before=hold): print(f"newsletter slot {key}: {st}", flush=True)
                _nl_heartbeat(NL)
        except Exception: traceback.print_exc()
threading.Thread(target=_nl_tick, name="nl-sched", daemon=True).start()

import server  # noqa: E402  (imports scanner/push/jets modules only; their loops are never started here)

# ---------- manifest of what the box has pushed ----------
def _load_manifest():
    try: return json.load(open(MANIFEST_F))
    except Exception: return {}
MAN = _load_manifest()
def _save_manifest():
    tmp = MANIFEST_F + ".tmp"
    with open(tmp, "w") as f: json.dump(MAN, f)
    os.replace(tmp, MANIFEST_F)
def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
CARDS_HANDOFF_MB = float(os.environ.get("BN_CARDS_HANDOFF_MB", "300"))   # deploy handoff copy of cards.db (fits the 120 s export)
CARDS_MIRROR_MB = float(os.environ.get("BN_CARDS_MIRROR_MB", "80"))      # box mirror copy: one push under BN_SYNC_MAX_MB (96)
def _db_snapshot(src_rel, slim_mb=None):
    """Consistent copy of a Render-owned sqlite DB (backup API, WAL inclusive), returned as a temp file path.
    cards.db with slim_mb: photo JPEGs + newest PNG cards within slim_mb (Nov 25 2026, restart-safe images)."""
    import handoff_db
    if src_rel == "cards.db" and slim_mb:
        return handoff_db.slim_cards_snapshot(os.path.join(BASE, src_rel), STATE, slim_mb)
    return handoff_db.snapshot_sqlite(os.path.join(BASE, src_rel), STATE)

def _db_snapshot_path(path):
    import handoff_db
    return handoff_db.snapshot_sqlite(path, STATE)

def _disk_status():
    try:
        import disk_persist
        st = disk_persist.status()
        return {"on": st.get("on"), "dir": st.get("dir"), "restored": len(st.get("restored") or []), "last_save": st.get("last_save"),
                "mirrored": st.get("mirrored"), "used_mb": st.get("disk_used_mb"), "total_mb": st.get("disk_total_mb"), "error": st.get("last_error")}
    except Exception:
        return {"on": False}

def _pg_status():
    """Dec 4 2026: Postgres dual-write counts for /healthz (no emails, no URLs)."""
    try:
        import pg_durable
        st = pg_durable.status()
        return {k: st.get(k) for k in ("on", "url_set", "newsletter_rows", "newsletter_active", "blobs", "last_sync", "last_error")}
    except Exception:
        return {"on": False}

def _permalinks_status():
    """CD-29: durable permalink ledger counts for /healthz (rows, hub rows, wanted ids, rescued, last cycle)."""
    try:
        import wire_permalinks
        st = wire_permalinks.status()
        return {k: st.get(k) for k in ("alive", "rows", "hub_rows", "wanted", "rescued", "sweeps", "last_cycle", "err")}
    except Exception:
        return {"alive": False}

def has_data(): return os.path.exists(os.path.join(BASE, "blackout.db"))

# ---------- auth ----------
def verify(h, method, path, body_sha):
    if len(SYNC_SECRET) < 32: return False, "sync disabled: BN_SYNC_SECRET not set (needs 32+ chars)"
    ts = h.headers.get("X-BN-Ts") or ""; sig = h.headers.get("X-BN-Sig") or ""
    try: skew = abs(time.time() - float(ts))
    except Exception: return False, "bad timestamp"
    if skew > 300: return False, "timestamp skew"
    want = hmac.new(SYNC_SECRET.encode(), f"{ts}\n{method}\n{path}\n{body_sha}".encode(), hashlib.sha256).hexdigest()
    return (True, "") if hmac.compare_digest(want, sig) else (False, "bad signature")

WORKER_SECRET = os.environ.get("BN_WORKER_SECRET", "")   # Dec 1 2026 (Matt t201u): scanner worker service; scoped to push/manifest/seed
def verify_worker(h, method, path, body_sha):
    if len(WORKER_SECRET) < 32: return False, "worker sync disabled"
    ts = h.headers.get("X-BN-Ts") or ""; sig = h.headers.get("X-BN-Sig") or ""
    try: skew = abs(time.time() - float(ts))
    except Exception: return False, "bad timestamp"
    if skew > 300: return False, "timestamp skew"
    want = hmac.new(WORKER_SECRET.encode(), f"{ts}\n{method}\n{path}\n{body_sha}".encode(), hashlib.sha256).hexdigest()
    return (True, "") if hmac.compare_digest(want, sig) else (False, "bad signature")

REFUSED_WHY = {}              # Dec 4 2026: rel -> why the last push refused it (REJECTED: ...); echoed in the /internal/sync/push response

def _install(rel, tmp_path, kind):
    dest = os.path.join(BASE, rel)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if kind in ("db", "owned"):
        try:
            c = sqlite3.connect(f"file:{tmp_path}?mode=ro", uri=True); ok = c.execute("PRAGMA quick_check").fetchone()[0] == "ok"; c.close()
        except Exception: ok = False
        if not ok: os.unlink(tmp_path); raise ValueError(f"{rel}: failed sqlite quick_check")
    os.chmod(tmp_path, 0o644)
    os.replace(tmp_path, dest)
    if kind in ("db", "owned"):
        for suf in ("-wal", "-shm"):
            try: os.unlink(dest + suf)       # stale WAL/SHM from the previous file must never be applied to the new one
            except FileNotFoundError: pass
        if rel == "cards.db":
            try:
                import handoff_db
                handoff_db.reopen_cards(dest)
            except Exception:
                pass

MAC_SEEN = {}                 # Dec 1 2026: rel -> hash of the Mac's last refused copy (echoed in the manifest so it stops re-uploading)
def _wo():
    import worker_owner
    return worker_owner

PUSHED_SINCE_BOOT = set()     # files the box pushed to THIS instance; a deploy handoff never overwrites them (box data is newer)
def _apply_tar(tmp, source="push", worker=False):
    """Install a signed tar.gz (box push or deploy handoff). Returns (installed, refused, meta)."""
    done, refused, meta = [], [], {}
    with tarfile.open(tmp, "r:gz") as tf:
        for m in tf:
            if m.name == "__meta__.json" and m.isfile():
                meta = json.load(tf.extractfile(m)); continue
            kind = R.sync_kind(m.name)
            if not m.isfile() or kind is None or (kind == "owned" and m.name not in (meta.get("restore") or [])):
                refused.append(m.name); continue
            if source == "handoff" and m.name in PUSHED_SINCE_BOOT:
                refused.append(m.name); continue
            if worker and (m.name not in ("blackout.db", "geo.db") or kind != "db"):   # worker secret may only install these two
                refused.append(m.name); continue
            if source == "push" and not worker:
                try: _mac_refused = _wo().refuse_mac_file(m.name)
                except Exception: traceback.print_exc(); _mac_refused = False
                if _mac_refused:                     # scanner worker owns blackout.db/geo.db (worker_owner.py); Mac copy ignored
                    refused.append(m.name)
                    h_mac = (meta.get("hashes") or {}).get(m.name)
                    if h_mac: MAC_SEEN[m.name] = h_mac
                    continue
            src = tf.extractfile(m)
            dfd, dtmp = tempfile.mkstemp(dir=os.path.dirname(os.path.join(BASE, m.name)) if os.path.isdir(os.path.dirname(os.path.join(BASE, m.name))) else BASE, prefix=".bnsync_")
            with os.fdopen(dfd, "wb") as out: shutil.copyfileobj(src, out)
            # Nov 24 (pt1847u): never replace a live newsletter.db with an older or smaller box-mirror copy
            if kind == "owned" and m.name == "newsletter.db":
                import nl_restore_guard as _NLG
                _ok, _why = _NLG.should_restore(os.path.join(BASE, m.name), dtmp)
                print("newsletter.db restore: " + _why, flush=True)
                if not _ok:
                    try: os.unlink(dtmp)
                    except FileNotFoundError: pass
                    refused.append(m.name)
                    SYNC["restored"] = True   # the live list was kept; do not leave the scheduler waiting on a skipped restore
                    continue
            if m.name in ("data/story_reports.json", "newsletter_analysis.json"):   # Dec 4 2026: empty/older/truncated files never replace a good one; a newer one wins even with fewer notes
                try:
                    if m.name == "newsletter_analysis.json":
                        import nl_analysis_persist as _SRP
                    else:
                        import story_reports_persist as _SRP
                    _ok, _why = _SRP.should_restore(os.path.join(BASE, m.name), dtmp)
                    print(os.path.basename(m.name) + " restore: " + _why, flush=True)
                    if not _ok:
                        try: os.unlink(dtmp)
                        except FileNotFoundError: pass
                        refused.append(m.name)
                        REFUSED_WHY[m.name] = _why   # returned to the pusher so render_sync / push.py can fail loudly instead of saying "pushed"
                        continue
                except Exception:
                    traceback.print_exc()
            _install(m.name, dtmp, kind)
            if m.name in ("data/story_reports.json", "newsletter_analysis.json"):
                try:
                    if m.name == "newsletter_analysis.json":
                        import nl_analysis_persist as _SRP
                    else:
                        import story_reports_persist as _SRP
                    _SRP.save_once()
                except Exception:
                    traceback.print_exc()
            if m.name == "cards.db" and source == "push": _kick_card_rebuild()   # box restore after an eviction (the handoff path has the boot rebuild)
            with _mlock: MAN[m.name] = (meta.get("hashes") or {}).get(m.name) or _sha(os.path.join(BASE, m.name))
            if source == "push": PUSHED_SINCE_BOOT.add(m.name)
            done.append(m.name); SYNC["bytes"] += m.size
    if meta.get("secrets") and not worker: apply_secrets(meta["secrets"])
    with _mlock: _save_manifest()
    return done, refused, meta

def handle_push(h):
    n = int(h.headers.get("Content-Length") or 0)
    if n <= 0 or n > MAX_PUSH: return 413, {"error": f"push must be 1..{MAX_PUSH} bytes"}
    fd, tmp = tempfile.mkstemp(dir=STATE, suffix=".tgz"); hsh = hashlib.sha256(); left = n
    try:   # Nov 25 2026: the upload read is inside the try, so a dropped push never leaves its partial .tgz in /tmp
        with os.fdopen(fd, "wb") as f:
            while left > 0:
                b = h.rfile.read(min(left, 1 << 20))
                if not b: break
                f.write(b); hsh.update(b); left -= len(b)
        if left: return 400, {"error": "short body"}
        ok, why = verify(h, "POST", "/internal/sync/push", hsh.hexdigest())
        worker = False
        if not ok:
            ok, _ = verify_worker(h, "POST", "/internal/sync/push", hsh.hexdigest()); worker = ok
        if not ok: return 403, {"error": why}
        done, refused, meta = _apply_tar(tmp, "push", worker=worker)
        if worker:
            try: _wo().ST["worker_pushes"] += 1; _wo().ST["last_worker_push"] = _iso(time.time())
            except Exception: pass
            _refresh_state()
            try: _rt().after_sync(done)
            except Exception: traceback.print_exc()
            return 200, {"status": "ok", "installed": len(done), "refused": refused[:50], "refused_why": {k: REFUSED_WHY.get(k, "refused") for k in refused[:50]}, "boot_id": BOOT_ID}
        if meta.get("restore_done"): SYNC["restored"] = True
        SYNC.update(last_push=time.time(), pushes=SYNC["pushes"] + 1, files=SYNC["files"] + len(done))
        _refresh_state()
        try: _rt().after_sync(done)        # Nov 21 2026 (pt1688u): re-apply realtime deltas the upload raced past, push new items to browsers
        except Exception: traceback.print_exc()
        return 200, {"status": "ok", "installed": len(done), "refused": refused[:50], "refused_why": {k: REFUSED_WHY.get(k, "refused") for k in refused[:50]}, "boot_id": BOOT_ID}
    except Exception as ex:
        SYNC["last_error"] = str(ex)[:300]; traceback.print_exc(); return 500, {"error": str(ex)[:300]}
    finally:
        try: os.unlink(tmp)
        except FileNotFoundError: pass

# ---------- realtime stream (Nov 21 2026, Matt pt1688u): small signed deltas from the Mac's rt_push.py, see realtime.py ----------
RT_MAX = int(os.environ.get("BN_RT_MAX_MB", "16")) * 1024 * 1024
def _rt():
    return server._addon_mod("realtime")
def handle_rt(h, path):
    n = int(h.headers.get("Content-Length") or 0)
    if n < 0 or n > RT_MAX: return 413, {"error": f"delta must be 0..{RT_MAX} bytes"}
    raw = h.rfile.read(n) if n else b""
    if len(raw) != n: return 400, {"error": "short body"}
    ok, why = verify(h, "POST", path, hashlib.sha256(raw).hexdigest())
    if not ok: return 403, {"error": why}
    if not has_data(): return 409, {"error": "no data yet; the full sync fills this node first"}
    try:
        rt = _rt()
        if path == "/internal/rt/poll": return rt.poll(raw)
        code, body = rt.ingest(raw)
        if code == 200 and body.get("scans"): _refresh_state()
        return code, body
    except Exception as ex:
        traceback.print_exc(); return 500, {"error": str(ex)[:200]}

def _kick_card_rebuild():
    """After a cards.db install (handoff or box restore), build missing PNG cards from the stored JPEGs, newest first.
    One background thread; share_card's rebuild lock makes a second call a no-op while a rebuild runs."""
    try:
        import wire_check as WC
        if not WC.story_cards_on():
            return
    except Exception:
        if os.environ.get("BN_STORY_CARDS", "0") != "1":
            return
    def _cards_after_install():
        try:
            import story_photo as SP, share_card
            have = set(SP.card_cids(5000))
            rows = SP._read(lambda k: k.execute("SELECT cid FROM story_photos WHERE none=0 AND jpg IS NOT NULL "
                                                "ORDER BY stored_at DESC LIMIT 600").fetchall())
            todo = [r[0] for r in rows or [] if r and r[0] and r[0] not in have]
            if todo:
                print(f"cards restore: building {len(todo)} PNG cards from stored photos", flush=True)
                share_card.rebuild_card_photos(todo, pause=0.2)
        except Exception:
            traceback.print_exc()
    try: threading.Thread(target=_cards_after_install, name="bn-cards-restore", daemon=True).start()
    except Exception: pass

_FP_CACHE = {}
def _owned_fp(p):
    # cards.db changes on every card write; let the box re-pull its slim copy at most every 15 min
    if p.endswith("cards.db"):
        hit = _FP_CACHE.get(p)
        if hit and time.time() - hit[0] < 900: return hit[1]
        fp = _owned_fp_now(p); _FP_CACHE[p] = (time.time(), fp); return fp
    return _owned_fp_now(p)
def _owned_fp_now(p):
    parts = []
    for suf in ("", "-wal"):
        try: st = os.stat(p + suf); parts.append(f"{suf}:{st.st_size}:{st.st_mtime_ns}")
        except FileNotFoundError: parts.append(f"{suf}:-")
    return "fp:" + hashlib.sha256("|".join(parts).encode()).hexdigest()

def manifest():
    owned = {}
    for rel in R.RENDER_OWNED:
        p = os.path.join(BASE, rel)
        if os.path.exists(p):
            # Nov 25 2026: fingerprint from size+mtime of the DB and its WAL, not a full snapshot. The box calls this every
            # cycle and only compares it with the value it saw last time; snapshotting cards.db (~600 MB) here filled /tmp.
            try: owned[rel] = _owned_fp(p)
            except Exception as ex: owned[rel] = "error:" + str(ex)[:80]
    with _mlock:   # t338: only files that are really on disk (a restart can keep /tmp/bn_state but lose the pushed data -> "Syncing" forever)
        for rel in [r for r in MAN if not os.path.exists(os.path.join(BASE, r))]: MAN.pop(rel, None)
        files = dict(MAN)
        files.update(MAC_SEEN)
    return {"boot_id": BOOT_ID, "booted": BOOTED, "files": files, "owned": owned, "restored": SYNC["restored"],
            "has_data": has_data(), "sync": SYNC, "blocked_background": len(BLOCKED)}

# ---------- memory (t353): Render free plan = 512 MB; report RSS publicly (no secrets) and hand freed heap back to the OS ----------
def _mem():
    d = {}
    try:
        for l in open("/proc/self/status"):
            k, _, v = l.partition(":")
            if k in ("VmRSS", "VmHWM", "Threads"): d[k] = int(v.split()[0])
    except Exception: pass
    return {"rss_mb": round(d.get("VmRSS", 0) / 1024, 1), "peak_rss_mb": round(d.get("VmHWM", 0) / 1024, 1), "threads": d.get("Threads")}
try:
    import ctypes; _libc = ctypes.CDLL("libc.so.6"); _trim = lambda: _libc.malloc_trim(0)
except Exception: _trim = lambda: None

def _iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t)) if t else None
def _scan_stats(limit=8):
    """Recent scan cycle times from the synced blackout.db (read-only, no secrets)."""
    try:
        c = sqlite3.connect(f"file:{BASE}/blackout.db?mode=ro", uri=True, timeout=5)
        try:
            rows = list(c.execute(
                "SELECT started, finished, trigger, fetched, new_items, ok_sources, failed_sources "
                "FROM scans WHERE finished IS NOT NULL ORDER BY id DESC LIMIT ?", (limit,)))
        finally:
            c.close()
        out = []
        parse = getattr(getattr(server, "scanner", None), "parse_t", None)
        for started, finished, trigger, fetched, new, ok, failed in rows:
            dur = None
            try:
                a = parse(started) if parse else None
                b = parse(finished) if parse else None
                if a and b:
                    dur = round((b - a).total_seconds(), 1)
            except Exception:
                pass
            out.append({"started": started, "finished": finished, "trigger": trigger, "fetched": fetched,
                        "new": new, "ok": ok, "failed": failed, "duration_s": dur})
        return out
    except Exception:
        return []

def public_status():
    """Public, secret-free freshness report: when the box last pushed data and when the scanner last finished."""
    lp = SYNC["last_push"]; ls = server.state.get("last_scan")
    age = round(time.time() - lp) if lp else None
    return {"ok": True, "node": "render-public", "has_data": has_data(), "boot_id": BOOT_ID, "booted": _iso(BOOTED),
            "last_sync": _iso(lp), "last_sync_age_s": age, "sync_healthy": bool(lp) and age < 900,
            "pushes_since_boot": SYNC["pushes"], "files_installed_since_boot": SYNC["files"], "owned_restored": SYNC["restored"],
            "last_scan": _iso(ls), "last_scan_age_s": round(time.time() - ls) if ls else None, "now": _iso(time.time()),
            "scans": _scan_stats(),
            "deploy_handoff": {k: HANDOFF[k] for k in ("state", "files", "bytes", "seconds")}, "writes_paused": FREEZE["until"] > time.time(),
            "memory": {**_mem(), "limit_mb": 512, "malloc_arena_max": os.environ.get("MALLOC_ARENA_MAX")}, "realtime": _rt_public(),
            "scanner_worker": _wo_public(),
            "state_cache": {k: STATE_C[k] for k in ("builds", "build_s", "busy")}}
def _wo_public():
    try: return _wo().status()
    except Exception as ex: return {"error": str(ex)[:120]}
def _rt_public():
    try: return _rt().public()
    except Exception as ex: return {"enabled": False, "error": str(ex)[:120]}

# ---------- keep "last scan / next scan" meaningful from synced data ----------
# Dec 1 2026 (scanner worker QA): /api/state was rebuilt from blackout.db on every request (5 queries + story filters + link
# rewrite on ~200 KB of JSON), 10-60 s on the busy 1-CPU node. Serve one shared copy: fresh for BN_STATE_TTL_S (15) seconds and
# rebuilt at once when blackout.db changes (worker push); a stale copy is served while ONE background rebuild runs. Same JSON
# as server.api_state() (built by it); BN_STATE_CACHE=0 = old per-request build.
STATE_C = {"b": None, "t": 0.0, "sig": None, "busy": False, "builds": 0, "build_s": None}
_state_lk = threading.Lock()
def _db_sig():
    try: st = os.stat(os.path.join(BASE, "blackout.db")); return (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError: return None
def _state_build():
    t0 = time.time()
    try:
        b = json.dumps(server.api_state(), default=str)
        try:
            import display_links; b = display_links.rewrite_json(b)
        except Exception: pass
        b = b.encode()
        with _state_lk: STATE_C.update(b=b, t=time.time(), sig=_db_sig(), builds=STATE_C["builds"] + 1, build_s=round(time.time() - t0, 2))
        return b
    except Exception:
        traceback.print_exc(); return None
    finally:
        with _state_lk: STATE_C["busy"] = False
def _state_bytes():
    ttl = float(os.environ.get("BN_STATE_TTL_S", "15") or 15)
    with _state_lk:
        b = STATE_C["b"]; fresh = b is not None and time.time() - STATE_C["t"] < ttl and STATE_C["sig"] == _db_sig()
        if fresh: return b
        start = not STATE_C["busy"]
        if start: STATE_C["busy"] = True
    if b is None:   # first request: build inline (or wait briefly for the build already running)
        if start: return _state_build()
        for _ in range(100):
            time.sleep(0.1)
            if STATE_C["b"] is not None: return STATE_C["b"]
        return None
    if start: threading.Thread(target=_state_build, name="state-cache-build", daemon=True).start()
    return b

def _refresh_state():
    try:
        if not has_data(): return
        c = sqlite3.connect(f"file:{BASE}/blackout.db?mode=ro", uri=True, timeout=10)
        try: r = c.execute("SELECT finished FROM scans WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
        finally: c.close()
        if r and r[0]:
            t = server.scanner.parse_t(r[0]).timestamp()
            server.state["last_scan"] = t; server.state["next_scan"] = t + server.cfg()["interval_minutes"] * 60
    except Exception: traceback.print_exc()

# ---------- deploy handoff (2026-11-01, zero-downtime rule) ----------
# Root cause of the 2-minute 503 after each deploy: Render's disk starts empty, /healthz said 200 at once, so Render moved traffic
# to the new instance before any data was there, and the box only refilled it on its next sync cycle (up to 60 s + ~25 s upload).
# Now a new instance with no data:
#   1. asks the still-live OLD instance (public RENDER_EXTERNAL_URL: during a deploy Render keeps routing it to the old one)
#      for a signed export of everything the box pushed ("bulk"), then of the Render-owned DBs ("owned"), and installs both;
#   2. answers /healthz with 503 until that is done, so Render keeps serving the old instance meanwhile;
#   3. gives up (=> /healthz 200, the old behaviour; the box sync fills it) when there is no live old instance (cold start
#      or crash) or after BN_HANDOFF_WAIT_S, well inside Render's 15-minute deploy health-check limit.
# The OLD instance pauses public writes to the owned DBs (newsletter/votes/push signups get "try again in a minute") and its
# newsletter scheduler for BN_HANDOFF_FREEZE_S after the owned export, so nothing written in the switch-over gap is lost.
# Same HMAC (BN_SYNC_SECRET) as the box sync; no new credential, no paid service.
import urllib.request, urllib.error
HANDOFF_URL = (os.environ.get("BN_HANDOFF_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").rstrip("/")
if os.environ.get("BN_HANDOFF", "1") == "0": HANDOFF_URL = ""          # kill switch: BN_HANDOFF=0 restores the old behaviour
HANDOFF_WAIT_S = int(os.environ.get("BN_HANDOFF_WAIT_S", "420"))
HANDOFF_NOPEER_TRIES = int(os.environ.get("BN_HANDOFF_NOPEER_TRIES", "3"))
HANDOFF_FREEZE_S = int(os.environ.get("BN_HANDOFF_FREEZE_S", "120"))
HANDOFF = {"state": "off", "detail": None, "files": 0, "bytes": 0, "seconds": None, "peer_boot": None}
_export_lock = threading.Lock()

def ready():
    """Render health: serve traffic only with data, unless the handoff is off, finished or gave up."""
    if HANDOFF["state"] == "pending" and time.time() - BOOTED > HANDOFF_WAIT_S + 60: HANDOFF["state"] = "gave_up"   # belt and braces
    return HANDOFF["state"] != "pending"

# Zero-downtime (Nov 25): /healthz stays 503 until this instance can actually serve a wire page and an og card,
# so Render (when healthCheckPath=/healthz) keeps the old instance on the public URL. Pre-warm runs after the
# handoff and BEFORE the port is opened. The live service's healthCheckPath must be /healthz (render.yaml already
# sets it; confirm in the dashboard — an empty path means Render cuts over as soon as the port opens).
BOOT_WARM = {"wire": False, "og": False, "n": 0, "done": False, "error": ""}

def can_serve_wire_og():
    return bool(BOOT_WARM["wire"] and BOOT_WARM["og"])

_WIRE_RETRY = {"t": 0.0, "ok": False}

def _reprobe_wire():
    """If boot_warm left wire=false (a slow first /wire page, or the 'Loading the full story' stub),
    retry a cheap in-process story page at most every 8 s so /healthz can recover without a new deploy."""
    if BOOT_WARM["wire"]:
        return True
    now = time.time()
    if now - _WIRE_RETRY["t"] < 8:
        return _WIRE_RETRY["ok"]
    _WIRE_RETRY["t"] = now
    try:
        import story
        cid = ""
        try:
            c = sqlite3.connect(f"file:{os.path.join(BASE, 'blackout.db')}?mode=ro", uri=True, timeout=2)
            row = c.execute("SELECT cluster_id FROM clusters WHERE watchlist IN (0,1) ORDER BY COALESCE(updated, first_seen) DESC LIMIT 1").fetchone()
            c.close()
            cid = (row or [""])[0] or ""
        except Exception:
            cid = ""
        if not cid:
            _WIRE_RETRY["ok"] = bool(has_data())
        else:
            res = story.handle_get("/wire/" + cid, {})
            st = res[0] if isinstance(res, (tuple, list)) else res
            html = res[1] if isinstance(res, (tuple, list)) and len(res) > 1 else ""
            html = html if isinstance(html, str) else (html.decode("utf-8", "replace") if isinstance(html, (bytes, bytearray)) else "")
            ok = st == 200 and "Loading the full story" not in html
            if ok:
                BOOT_WARM["wire"] = True
            _WIRE_RETRY["ok"] = ok
    except Exception:
        _WIRE_RETRY["ok"] = bool(has_data())
    return _WIRE_RETRY["ok"]


def public_ready():
    """True only when Render should send public traffic here."""
    if not ready():
        return False
    if not has_data():
        # A deploy that saw a live peer must keep /healthz unready so Render stays on the old instance.
        # Cold start (no peer) may go public empty so the box sync can fill this node.
        import handoff_db
        if not handoff_db.allow_public_without_data(HANDOFF):
            return False
        return HANDOFF["state"] in ("gave_up", "off", "")  # cold start: do not block the box sync
    if can_serve_wire_og():
        return True
    # boot_warm is one-shot; a false wire flag after a slow first page must not 503 forever
    # (Render would keep the instance unhealthy and can replace it).
    return bool(BOOT_WARM["og"] and _reprobe_wire())

def _boot_warm(timeout=45):
    """In-process: prove /wire and /og work, and pre-warm a few story cards so the first Twitterbot hit has a PNG."""
    t0 = time.time()
    home_ok = False
    try:
        import og
        st, body, ctype = og.handle_get("/og/home.png")
        home_ok = st == 200 and (ctype or "").startswith("image/png") and bool(body)
    except Exception as ex:
        BOOT_WARM["error"] = "og:" + type(ex).__name__
        home_ok = False
    BOOT_WARM["og"] = False
    cids = []
    try:
        if has_data():
            c = sqlite3.connect(f"file:{os.path.join(BASE, 'blackout.db')}?mode=ro", uri=True, timeout=5)
            cids = [r[0] for r in c.execute(
                "SELECT cluster_id FROM clusters WHERE watchlist IN (0,1) "
                "ORDER BY COALESCE(updated, first_seen) DESC LIMIT 30")]
            c.close()
    except Exception:
        cids = []
    try:
        import story_photo
        for cid in story_photo.card_cids(40):
            if cid not in cids:
                cids.append(cid)
    except Exception:
        pass
    if cids:
        try:
            import story
            res = story.handle_get("/wire/" + cids[0], {})
            st = res[0] if isinstance(res, (tuple, list)) else res
            html = res[1] if isinstance(res, (tuple, list)) and len(res) > 1 else ""
            html = html if isinstance(html, str) else (html.decode("utf-8", "replace") if isinstance(html, (bytes, bytearray)) else "")
            BOOT_WARM["wire"] = st == 200 and "Loading the full story" not in html
        except Exception as ex:
            BOOT_WARM["error"] = (BOOT_WARM["error"] + " wire:" + type(ex).__name__).strip()
            BOOT_WARM["wire"] = False
        try:
            import wire_check as WC
            cards = WC.story_cards_on()
        except Exception:
            cards = os.environ.get("BN_STORY_CARDS", "0") == "1"
        if not cards:
            # Story cards are off: page OG (/og/home.png) is enough for og-ready. Do not
            # start the photo worker or require a designed /og/wire/<id>.png card.
            BOOT_WARM["og"] = home_ok
            BOOT_WARM["n"] = 0
        else:
          try:
            import share_card
            # Designed cards (map at least; photo if the lookup finishes) must exist before og=true.
            left = max(8, timeout - (time.time() - t0))
            BOOT_WARM["n"] = share_card.boot_warm_cards(cids, timeout=left)
            designed = False
            try:
                st, body, ctype = og.handle_get("/og/wire/" + cids[0] + ".png")
                if st == 200 and (ctype or "").startswith("image/png") and body and body.startswith(b"\x89PNG") and len(body) > 2000:
                    # Reject the 1200x630 earth fallback: a designed card is 1200x675.
                    try:
                        from PIL import Image
                        import io as _io
                        im = Image.open(_io.BytesIO(body))
                        designed = im.size == (1200, 675)
                    except Exception:
                        designed = False
                    if designed:
                        BOOT_WARM["og"] = True
            except Exception:
                pass
            if not designed and BOOT_WARM["n"] > 0:
                # Maps were built in-process even if the handle_get check failed.
                BOOT_WARM["og"] = True
          except Exception:
            pass
    else:
        try:
            import story
            BOOT_WARM["wire"] = BOOT_WARM["wire"] or has_data()
        except Exception:
            pass
        BOOT_WARM["og"] = home_ok
    BOOT_WARM["done"] = True
    print(f"boot warm: wire={BOOT_WARM['wire']} og={BOOT_WARM['og']} cards={BOOT_WARM['n']} in {time.time()-t0:.1f}s {BOOT_WARM['error']}", flush=True)
    return can_serve_wire_og()

def _card_backfill():
    """One boot thread: audit, then a single paced v3 photo-rebuild worker (bounded RAM)."""
    try:
        import wire_check as WC
        if not WC.story_cards_on():
            return
    except Exception:
        if os.environ.get("BN_STORY_CARDS", "0") != "1":
            return
    cids = []
    try:
        if has_data():
            c = sqlite3.connect(f"file:{os.path.join(BASE, 'blackout.db')}?mode=ro", uri=True, timeout=5)
            cids = [r[0] for r in c.execute(
                "SELECT cluster_id FROM clusters WHERE watchlist IN (0,1) "
                "ORDER BY COALESCE(updated, first_seen) DESC LIMIT 400")]
            c.close()
    except Exception:
        cids = []
    try:
        import story_photo
        for cid in story_photo.card_cids(50):
            if cid not in cids:
                cids.append(cid)
    except Exception:
        pass
    try:
        import share_card
        share_card.audit_stored_photo_cards()
        share_card.force_rebuild_listed_cards()
        share_card.rebuild_maplike_place_cards()
        share_card.rebuild_hazard_place_cards()
        share_card.rebuild_card_places()
        if share_card.card_photo_on():
            # Newest stories first (cids already DESC), then any other stored cards.
            try:
                import story_photo
                extra = [c for c in story_photo.card_cids(400) if c not in cids]
            except Exception:
                extra = []
            share_card.rebuild_card_photos(list(cids) + extra, pause=0.4)
        else:
            share_card.backfill_photos(cids, pause=0.6)
    except Exception:
        traceback.print_exc()

def _sign_get(path):
    ts = str(int(time.time()))
    sig = hmac.new(SYNC_SECRET.encode(), f"{ts}\nGET\n{path}\n{hashlib.sha256(b'').hexdigest()}".encode(), hashlib.sha256).hexdigest()
    return {"X-BN-Ts": ts, "X-BN-Sig": sig, "User-Agent": "blackout-handoff/1.0"}

def _handoff_timeout_detail(ex):
    import handoff_db
    return handoff_db.err_is_timeout(ex)

def _peer_get(path, timeout, to_file=None, want=None):
    """GET from the peer (old) instance. Returns (status, bytes|None); with to_file the body is streamed to disk.
    want = the old instance's boot_id: during a deploy Render can route the public URL to EITHER instance (Nov 1 push 2: the new
    instance reached itself), so an instance that is not `want` answers 421 at once and we simply ask again."""
    h = _sign_get(path)
    if want: h["X-BN-Want-Boot"] = want
    req = urllib.request.Request(HANDOFF_URL + path, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if to_file is None: return r.status, r.read(1 << 20)
            with open(to_file, "wb") as f: shutil.copyfileobj(r, f, 1 << 20)
            return r.status, None
    except urllib.error.HTTPError as e: return e.code, e.read(4096)

def export_tar(part, out):
    """OLD instance side: write a tar.gz of the box-pushed files (bulk) or the Render-owned DBs (owned) to out."""
    meta = {"boot_id": BOOT_ID, "part": part, "hashes": {}, "restore": []}
    items = []                                            # (rel, path, is_temp)
    try:
        if part == "bulk":
            with _mlock: files = dict(MAN)
            for rel, h in sorted(files.items()):
                p = os.path.join(BASE, rel); kind = R.sync_kind(rel)
                if rel in R.RENDER_OWNED or kind in (None, "owned") or not os.path.exists(p): continue
                items.append((rel, _db_snapshot(rel), True) if kind == "db" else (rel, p, False)); meta["hashes"][rel] = h
        else:
            for rel in R.RENDER_OWNED:
                if os.path.exists(os.path.join(BASE, rel)):
                    sp = _db_snapshot(rel, CARDS_HANDOFF_MB)
                    if rel == "newsletter.db":   # Dec 2 2026: never hand a 0-row subscriber DB to the next deploy while a non-empty backup exists
                        try:
                            import nl_restore_guard as G
                            if G.stats(sp)["rows"] == 0:
                                _live, _lg, _c = _nl_guard_paths(); alt = G.best_backup(_c)
                                if alt:
                                    print(f"deploy handoff: REJECTED 0-row newsletter.db; handing off the last non-empty backup {alt}", flush=True)
                                    os.unlink(sp); sp = _db_snapshot_path(alt)
                        except Exception: traceback.print_exc()
                    items.append((rel, sp, True)); meta["restore"].append(rel); meta["hashes"][rel] = _sha(sp)
            meta["restored"] = bool(SYNC["restored"])
            try:   # analytics 2026-11-01: today's visitor key + hash set, so the new instance doesn't recount today's visitors
                import usage_stats; meta["usage"] = usage_stats.export_state()
            except Exception: pass
            if not os.environ.get("NEWSLETTER_SECRET"):
                try:
                    for line in open(os.environ["NEWSLETTER_ENV"]):
                        if line.startswith("NEWSLETTER_SECRET="): meta["secrets"] = {"newsletter_secret": line.split("=", 1)[1].strip()}
                except Exception: pass
            FREEZE["until"] = time.time() + HANDOFF_FREEZE_S   # from here on, owned writes would be lost in the switch-over
        with tarfile.open(out, "w:gz", compresslevel=3) as tf:
            mb = json.dumps(meta).encode(); ti = tarfile.TarInfo("__meta__.json"); ti.size = len(mb); ti.mtime = int(time.time())
            tf.addfile(ti, io.BytesIO(mb))
            for rel, p, _ in items:
                ti = tf.gettarinfo(p, arcname=rel); ti.uid = ti.gid = 0; ti.uname = ti.gname = ""; ti.mode = 0o644
                with open(p, "rb") as fh: tf.addfile(ti, fh)
    finally:
        for _, p, tmp in items:
            if tmp:
                try: os.unlink(p)
                except FileNotFoundError: pass
    return len(items)

def _handoff():
    t0 = time.time(); misses = 0; done_parts = {}
    def _done(state, detail):
        HANDOFF.update(state=state, detail=detail, seconds=round(time.time() - t0, 1))
        print(f"deploy handoff: {state} ({detail}) after {HANDOFF['seconds']} s", flush=True)
        try:
            import story_reports_persist as _SRP
            _SRP.save_once()
        except Exception:
            traceback.print_exc()
        try:
            import nl_analysis_persist as _NAP
            _NAP.save_once()
        except Exception:
            traceback.print_exc()
        if state == "gave_up" and (HANDOFF.get("peer_boot") or _handoff_timeout_detail(detail)):
            try:
                import story_writer
                story_writer.mark_ledger_untrusted(reason=detail or "handoff gave_up")
            except Exception:
                traceback.print_exc()
    owned_only = False
    while time.time() - t0 < HANDOFF_WAIT_S:
        if SYNC["pushes"] and has_data():
            # Dec 2 2026 (CD-29): a box / scanner-worker push only replaces the bulk files (blackout.db, geo.db). It must not cancel the
            # Render-owned DBs (wire_hub.db, wire_permalinks.db, story_writer.db, cards.db ...): on Dec 2 02:52 UTC that early return
            # booted an empty wire_hub.db and every hub story tweeted before then 404'd. Keep asking the old instance for "owned".
            # Dec 4 2026: a push of blackout.db also used to skip the bulk export, so data/story_reports.json never arrived and
            # every /wire page lost its analyst briefs until the next push.py. Still fetch bulk when that file is missing or empty.
            try:
                import story_reports_persist as _SRP
                _need_sr = not _SRP.is_full()
            except Exception:
                _need_sr = not os.path.exists(os.path.join(BASE, "data", "story_reports.json"))
            if (os.environ.get("BN_HANDOFF_OWNED_AFTER_PUSH", "1") == "0" or "owned" in done_parts) and not _need_sr:
                return _done("superseded", "the box sync filled this instance first")
            if not _need_sr:
                if not owned_only:
                    print("deploy handoff: bulk filled by a push; still fetching the Render-owned DBs from the old instance", flush=True)
                owned_only = True
                done_parts.setdefault("bulk", 0)
            elif owned_only is False or "bulk" not in done_parts:
                print("deploy handoff: briefs file missing; still fetching bulk from the old instance", flush=True)
        try:
            code, body = _peer_get("/healthz", int(os.environ.get("BN_HANDOFF_PEER_HEALTHZ_S", "30")))
            try: info = json.loads(body or b"{}")
            except Exception: info = {}
            if info.get("boot_id") == BOOT_ID:              # Render routed us to ourselves: not a miss, just ask again
                time.sleep(1); continue
            if info.get("boot_id") and info.get("has_data"):
                if HANDOFF["peer_boot"] != info["boot_id"]: done_parts = {"bulk": 0} if owned_only else {}
                HANDOFF["peer_boot"] = info["boot_id"]
                for part, tmo in (("bulk", 300), ("owned", int(os.environ.get("BN_HANDOFF_OWNED_S", "300")))):
                    if part in done_parts: continue
                    for attempt in range(40):                # each try may land on either instance; 409/421 = wrong one
                        fd, tmp = tempfile.mkstemp(dir=STATE, suffix=".handoff.tgz"); os.close(fd)
                        try:
                            c, b = _peer_get(f"/internal/sync/export?part={part}", tmo, to_file=tmp, want=HANDOFF["peer_boot"])
                            if c in (409, 421, 429, 502, 503):
                                time.sleep(0.5 if c != 429 else 3); continue
                            if c != 200: raise RuntimeError(f"export {part} -> HTTP {c}: {(b or b'')[:120]!r}")
                            done, refused, meta = _apply_tar(tmp, "handoff")
                            if meta.get("boot_id") != HANDOFF["peer_boot"]: continue   # a stray answer from another instance
                            HANDOFF["bytes"] += os.path.getsize(tmp); done_parts[part] = len(done)
                            if part == "owned" and meta.get("restored"): SYNC["restored"] = True
                            if part == "owned" and meta.get("usage"):
                                try:
                                    import usage_stats; print(f"deploy handoff: visitor hashes adopted: {usage_stats.import_state(meta['usage'])}", flush=True)
                                except Exception: traceback.print_exc()
                            break
                        finally:
                            try: os.unlink(tmp)
                            except FileNotFoundError: pass
                    if part not in done_parts: raise RuntimeError(f"export {part}: never reached the old instance")
                HANDOFF["files"] = sum(done_parts.values()); _refresh_state()
                _seed_wire_lastgood()
                if owned_only and has_data():
                    return _done("superseded", f"push filled bulk; {HANDOFF['files']} Render-owned files from instance {HANDOFF['peer_boot']}")
                if has_data(): return _done("done", f"{HANDOFF['files']} files from instance {HANDOFF['peer_boot']}")
                raise RuntimeError("export had no blackout.db")
            misses += 1; HANDOFF["detail"] = f"no live peer with data (HTTP {code})"
        except Exception as ex:
            HANDOFF["detail"] = str(ex)[:200]
            print(f"deploy handoff: attempt failed: {HANDOFF['detail']}", flush=True)
            # A busy old instance (photo/writer) times out /healthz at 10s; that is not "no peer".
            # Keep retrying until BN_HANDOFF_WAIT_S so Render stays on the live node.
            if _handoff_timeout_detail(ex):
                time.sleep(2)
                continue
            misses += 1
        if misses >= HANDOFF_NOPEER_TRIES:
            if owned_only: return _done("superseded", "the box sync filled this instance first; Render-owned DBs not reached: " + str(HANDOFF["detail"]))
            return _done("gave_up", HANDOFF["detail"])
        time.sleep(10)
    if owned_only:
        return _done("superseded", "the box sync filled this instance first; Render-owned DBs not reached: timeout " + str(HANDOFF["detail"]))
    _done("gave_up", "timeout: " + str(HANDOFF["detail"]))

def _seed_wire_lastgood():
    """Nov 29 2026: best effort. The first page the old instance is serving right now becomes this instance's last good Wire page, so /wire has
    rows from its first request even when the old code had no wire_lastgood.db to hand over. Never raises, at most ~20 s."""
    try:
        import wire_timeline as WT
        end = time.time() + 20
        while time.time() < end:
            try:
                req = urllib.request.Request(HANDOFF_URL + "/api/wire_tl?limit=100&_=%d" % int(time.time()), headers={"Cache-Control": "no-store"})
                with urllib.request.urlopen(req, timeout=8) as r: d = json.loads(r.read(4 << 20))
                if WT.seed_lastgood(d):
                    print(f"deploy handoff: Wire last good page seeded from the old instance ({len(d.get('items') or [])} rows)", flush=True); return
            except Exception: pass
            time.sleep(1.5)
    except Exception: traceback.print_exc()

def start_handoff():
    if has_data() or not HANDOFF_URL or len(SYNC_SECRET) < 32: return
    HANDOFF["state"] = "pending"
    threading.Thread(target=_handoff, name="deploy-handoff", daemon=True).start()

# ---------- translation: no Argos on Render -> serve cached translations; language list pushed by the box ----------
_orig_addon_mod = server._addon_mod
def _addon_mod(name):
    m = _orig_addon_mod(name)
    if name == "translate" and not getattr(m, "_bn_render_patched", False):
        def langs():
            try: return json.load(open(os.path.join(BASE, "translate_langs.json")))["langs"]
            except Exception: return []
        m.langs = langs; m._bn_render_patched = True
    return m
server._addon_mod = _addon_mod

POST_ALLOW = ["/api/vote", "/api/newsletter", "/newsletter", "/api/translate", "/api/search", "/api/sources", "/sources",
              "/api/report", "/api/reports", "/api/alerts", "/api/refresh-all", "/api/comms/relay", "/comms/relay", "/comms/map", "/comms/auth", "/comms/invite"] + \
             [x for x in os.environ.get("BN_PUBLIC_POST_ALLOW", "").split(",") if x]
OWNED_WRITERS = ["/api/vote", "/api/newsletter", "/newsletter", "/api/alerts"]
BOX_ONLY = {"/api/refresh": "Scans run on the blackout.network scanner node; this page updates automatically every few minutes.",
            "/api/interval": "Scan settings are managed on the scanner node.", "/api/jets/settings": "Jet settings are managed on the scanner node.",
            "/api/settings": "Alert settings are managed on the scanner node."}
WARMING = b"""<!doctype html><html><head><meta charset=utf-8><meta http-equiv=refresh content=20><meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover"><title>BLACKOUT.NETWORK &middot; Global threat monitoring</title>
<meta name=description content="Independent, sourced early-warning signals on US and global threats: threat alerts and breaking news, updated around the clock. Not official alerts."><link rel=canonical href="https://blackout.network/"><meta property="og:type" content="website"><meta property="og:site_name" content="BLACKOUT.NETWORK"><meta property="og:title" content="BLACKOUT.NETWORK &middot; Global threat monitoring"><meta property="og:url" content="https://blackout.network/"><meta property="og:description" content="Independent, sourced early-warning signals on US and global threats: threat alerts and breaking news, updated around the clock. Not official alerts."><meta property="og:image" content="https://blackout.network/static/og/home-02.jpg?v=20261202"><meta property="og:image:secure_url" content="https://blackout.network/static/og/home-02.jpg?v=20261202"><meta property="og:image:type" content="image/jpeg"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="https://blackout.network/static/og/home-02.jpg?v=20261202"><meta name="twitter:site" content="@BlkoutNtw"><link rel=stylesheet href=/theme.css><link rel="manifest" href="/manifest.webmanifest?v=b2"><link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png?v=b2"><link rel="icon" type="image/png" sizes="32x32" href="/icons/icon-32.png?v=b2"><link rel="icon" type="image/png" sizes="16x16" href="/icons/icon-16.png?v=b2"><meta name="theme-color" content="#0b0d10"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="Blackout"><meta name="apple-mobile-web-app-status-bar-style" content="black-translucent"><link rel="stylesheet" href="/install-guide.css"><script src="/install-guide.js" defer></script></head><body style="font-family:system-ui;background:#0b0f14;color:#d7dde5;display:grid;place-items:center;height:100vh">
<div style="text-align:center"><h1>blackout.network</h1><p>Global threat monitoring</p>
<p>Syncing the latest data&hellip; this page refreshes automatically.</p></div></body></html>"""

# ---------- no-data relay (2026-11-03): a fresh instance never answers 503 to visitors ----------
# During a deploy Render can route public traffic to the NEW instance before it has data (it waits for the handoff or the box
# sync; on Nov 3 3:12 PM ET that took ~60 s of 503s). Until data arrives, page/API GETs are relayed to the public URL with a hop
# header: the OLD instance (has data) answers normally; if the request lands back on a data-less instance it answers 421 at once
# and we ask again. Bounded: 16 relays at a time, 3 tries, 6 s each, 4 MB cap. If the relay fails, "/" gets a 200 fallback page.
_relay_sem = threading.BoundedSemaphore(16)
RELAY_HOP = "X-BN-Relay"
RELAY_MAX = 4 << 20
RELAY_COPY = ("Content-Type", "Cache-Control", "ETag", "Last-Modified", "Vary", "Content-Language", "Location", "Content-Encoding", "Expires")
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
_relay_opener = urllib.request.build_opener(_NoRedirect)
def relay(h):
    """Fetch h.path from the instance that has data. Returns (code, headers, body) or None."""
    if not HANDOFF_URL or not _relay_sem.acquire(timeout=2): return None
    try:
        hdr = {RELAY_HOP: BOOT_ID, "User-Agent": h.headers.get("User-Agent", "blackout-relay/1.0")[:300]}
        for k in ("Accept", "Accept-Language", "Accept-Encoding", "Cookie"):
            if h.headers.get(k): hdr[k] = h.headers[k]
        if os.environ.get("BN_INTERNAL_TOKEN"): hdr["X-BN-Internal"] = os.environ["BN_INTERNAL_TOKEN"]
        for _ in range(3):
            if has_data(): return None
            try:
                with _relay_opener.open(urllib.request.Request(HANDOFF_URL + h.path, headers=hdr), timeout=6) as r:
                    code, hh, body = r.status, r.headers, r.read(RELAY_MAX + 1)
            except urllib.error.HTTPError as e:
                if e.code == 421: time.sleep(0.2); continue
                code, hh, body = e.code, e.headers, e.read(RELAY_MAX + 1)
            except Exception: return None
            if len(body) > RELAY_MAX or code >= 500: return None
            return code, [(k, hh[k]) for k in RELAY_COPY if hh.get(k)], body
        return None
    finally: _relay_sem.release()
FALLBACK = WARMING.replace(b"content=20", b"content=8").replace(b"<h1>blackout.network</h1><p>Global threat monitoring</p>", b"<h1>BLACKOUT.NETWORK</h1><p>Global threat monitoring</p>").replace(b"Syncing the latest data&hellip;", b"Updating&hellip;")

class RH(server.H):
    server_version = "Blackout/1.0"
    # Visitor counter env vars (analytics 2026-11-01): BN_INTERNAL_TOKEN (optional; our own tools send it as X-BN-Internal and those
    # requests are left out of the counter, counted only as internal_requests; unset = header check skipped, User-Agent/cookie checks
    # still apply). BN_HIT_BEACON=0 removes the visitor beacon script from pages (unique visitors then stay 0).
    def send_response(self, code, message=None):
        try:   # Dec 3 2026 (Matt t451u): short public cache on the allowlisted read-only data APIs (edge_cache.py; BN_EDGE_CACHE=0 = off)
            import edge_cache; self._bn_edge = edge_cache.policy(self, code)
        except Exception: self._bn_edge = None
        try:   # privacy-safe aggregate traffic counters (usage_stats.py); pulled by the box over the signed reports sync
            import usage_stats; usage_stats.record(self.path, code, self.command, self.ip(), self.headers.get("User-Agent", ""), self.headers.get("Referer", ""), self.headers)
        except Exception: pass
        r = super().send_response(code, message)
        if self.command in ("GET", "HEAD") and "internal=" in self.path:   # staff link: /?internal=1 sets bn_internal=1 (1 year), /?internal=0 clears it
            try:
                import usage_stats; c = usage_stats.internal_cookie_header(self.path)
                if c: self.send_header("Set-Cookie", c)
            except Exception: pass
        return r
    def send_header(self, keyword, value):
        if getattr(self, "_bn_edge", None) and keyword.lower() == "cache-control":
            return            # replaced in end_headers (edge_cache policy)
        return super().send_header(keyword, value)
    def end_headers(self):
        pol = getattr(self, "_bn_edge", None)
        if pol:
            self._bn_edge = None
            try: sent = b"".join(getattr(self, "_headers_buffer", []) or []).lower()
            except Exception: sent = b"set-cookie:"
            if b"set-cookie:" in sent:
                super().send_header("Cache-Control", "no-store")
            else:
                super().send_header("Cache-Control", pol[0]); super().send_header("CDN-Cache-Control", pol[1])
        return super().end_headers()
    def ip(self):
        return self.headers.get("CF-Connecting-IP") or (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip() or self.client_address[0]
    def do_GET(self):
        try:
            import bot_shield
            if bot_shield.enforce(self):
                return
        except Exception:
            pass
        path = self.path.split("?", 1)[0]
        try:
            import sitenav_ui
            sitenav_ui.set_page_path(path)
        except Exception:
            pass
        if path.startswith("/ops/"):   # private live scanner-log page (ops_log_page.py): slug + password; any other /ops/ path falls through to the normal 404
            import ops_log_page
            if ops_log_page.handle(self, path, "GET"): return
        if path == "/test" or path.startswith("/test/"):   # Wire 2.0 test page (Matt 5:02 PM ET Nov 29): unlinked, noindex, data pushed by the engine
            import wire2_test; return wire2_test.handle_get(self, path)
        if path == "/healthz":
            r = public_ready()
            ps = {}
            try:
                import share_card
                ps = share_card.photo_status() or {}
            except Exception:
                ps = {}
            return self.send(200 if r else 503, {"ok": r, "has_data": has_data(), "boot_id": BOOT_ID, "handoff": HANDOFF["state"], "disk": _disk_status(), "pg": _pg_status(), "permalinks": _permalinks_status(),
                                                 "wire": BOOT_WARM["wire"], "og": BOOT_WARM["og"],
                                                 "photo_q": int(ps.get("depth") or 0), "photo_last": ps.get("last") or "",
                                                 "photo_worker": bool(ps.get("worker")),
                                                 "photo_n": int(ps.get("photos") or 0),
                                                 "card_n": int(ps.get("cards") or 0),
                                                 "photo_cards": int(ps.get("photo_cards") or 0),
                                                 "photo_audit_checked": int(ps.get("audit_checked") or 0),
                                                 "photo_audit_deleted": int(ps.get("audit_deleted") or 0),
                                                 "photo_deleted_cids": list(ps.get("audit_deleted_cids") or []),
                                                 "photo_audit_downgraded": int(ps.get("audit_downgraded") or 0),
                                                 "photo_audit_done": bool(ps.get("audit_done")),
                                                 "photo_rebuild_done": bool(ps.get("rebuild_done")),
                                                 "photo_rebuild_ids": int(ps.get("rebuild_ids") or 0),
                                                 "photo_debug": ps.get("photo_debug") or []})
        if path == "/internal/sync/export":
            ok, why = verify(self, "GET", self.path, hashlib.sha256(b"").hexdigest())
            if not ok: return self.send(403, {"error": why})
            part = "owned" if "part=owned" in self.path else "bulk"
            want = self.headers.get("X-BN-Want-Boot")
            if want and want != BOOT_ID: return self.send(421, {"error": "wrong instance", "boot_id": BOOT_ID})
            if not has_data(): return self.send(409, {"error": "no data to hand off"})
            if not _export_lock.acquire(timeout=120): return self.send(429, {"error": "export busy"})
            fd, tmp = tempfile.mkstemp(dir=STATE, suffix=".export.tgz"); os.close(fd)
            try:
                n = export_tar(part, tmp); size = os.path.getsize(tmp)
                print(f"deploy handoff: exported {part} ({n} files, {size} bytes)", flush=True)
                self.send_response(200); self.send_header("Content-Type", "application/gzip"); self.send_header("Content-Length", str(size))
                self.send_header("Cache-Control", "no-store"); self.end_headers()
                with open(tmp, "rb") as f: shutil.copyfileobj(f, self.wfile, 1 << 20)
                return
            except Exception as ex:
                traceback.print_exc(); return self.send(500, {"error": str(ex)[:200]})
            finally:
                _export_lock.release()
                try: os.unlink(tmp)
                except FileNotFoundError: pass
        if path in ("/api/status", "/api/sync_status"): return self.send(200, public_status())
        if path == "/internal/writer/status":   # Nov 21 2026: read-only story writer status; box-signed GET or the admin passcode header
            ok, _ = verify(self, "GET", path, hashlib.sha256(b"").hexdigest())
            if not ok: ok = _writer_admin_ok(self)
            if ok is None: return self.send(429, {"error": "too many attempts, wait 10 min"})
            if not ok: return self.send(403, {"error": "admin passcode required"})
            import story_writer
            return self.send(200, story_writer.status())
        if path == "/internal/sync/manifest":
            ok, why = verify(self, "GET", path, hashlib.sha256(b"").hexdigest())
            if ok: return self.send(200, manifest())
            if verify_worker(self, "GET", path, hashlib.sha256(b"").hexdigest())[0]:   # worker: boot id + its own files only
                with _mlock: wf = {k: v for k, v in MAN.items() if k in ("blackout.db", "geo.db")}
                return self.send(200, {"boot_id": BOOT_ID, "files": wf, "has_data": has_data(), "worker": _wo().status()})
            return self.send(403, {"error": why})
        if path == "/internal/worker/seed":   # worker cold start: its own last DBs back (only when this node holds a worker-made copy)
            if not verify_worker(self, "GET", self.path, hashlib.sha256(b"").hexdigest())[0]: return self.send(403, {"error": "forbidden"})
            from urllib.parse import urlparse, parse_qs
            rel = (parse_qs(urlparse(self.path).query).get("file") or [""])[0]
            if rel not in ("blackout.db", "geo.db") or not os.path.exists(os.path.join(BASE, rel)) or _wo().marker()[0] != _wo().OWNER:
                return self.send(404, {"error": "no worker copy"})
            tmp = _db_snapshot(rel)
            try: data = gzip.compress(open(tmp, "rb").read(), 6)
            finally: os.unlink(tmp)
            return self.send(200, data, "application/gzip")
        if path == "/internal/sync/pull":
            ok, why = verify(self, "GET", self.path, hashlib.sha256(b"").hexdigest())
            if not ok: return self.send(403, {"error": why})
            from urllib.parse import urlparse, parse_qs
            rel = (parse_qs(urlparse(self.path).query).get("file") or [""])[0]
            if rel not in R.RENDER_OWNED or not os.path.exists(os.path.join(BASE, rel)): return self.send(404, {"error": "not found"})
            tmp = _db_snapshot(rel, CARDS_MIRROR_MB)
            try: data = gzip.compress(open(tmp, "rb").read(), 6)
            finally: os.unlink(tmp)
            return self.send(200, data, "application/gzip")
        if not has_data():
            if self.headers.get(RELAY_HOP): return self.send(421, {"error": "no data here", "boot_id": BOOT_ID})
            if not path.startswith(("/internal/", "/api/report/", "/api/reports/", "/api/comms/", "/comms/assets/", "/comms/relay/", "/comms/map/", "/comms/auth/")) and not (os.path.splitext(path)[1] and not path.endswith(".html")):
                r = relay(self)
                if r:
                    code, hh, body = r
                    self.send_response(code)
                    for k, v in hh: self.send_header(k, v)
                    self.send_header("Content-Length", str(len(body))); self.send_header("X-BN-Relayed", "1"); self.end_headers()
                    if self.command != "HEAD": self.wfile.write(body)
                    return
            if path in ("/", "/index.html"):
                self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(FALLBACK))); self.end_headers(); self.wfile.write(FALLBACK); return
            if path.startswith("/api/") and not path.startswith(("/api/report/", "/api/reports/", "/api/comms/")):   # problem reports + Comms (no DB) work without synced data
                return self.send(503, {"error": "warming up: waiting for the first data sync"})
        if path == "/api/state" and os.environ.get("BN_STATE_CACHE", "1") != "0":   # Dec 1 2026: micro-cache (see _state_bytes)
            b = _state_bytes()
            if b is not None: return self.send(200, b, "application/json; charset=utf-8")
        return super().do_GET()
    def do_POST(self):
        try:
            import bot_shield
            if bot_shield.enforce(self):
                return
        except Exception:
            pass
        path = self.path.split("?", 1)[0]
        if path.startswith("/ops/"):   # private live scanner-log page: password form POST (ops_log_page.py)
            import ops_log_page
            if ops_log_page.handle(self, path, "POST"): return
        if path == "/test/ingest" or path == "/test/ingest/":
            import wire2_test; return wire2_test.handle_post(self, path)
        if path == "/internal/sync/push": return self.send(*handle_push(self))
        if path in ("/internal/rt/push", "/internal/rt/poll"): return self.send(*handle_rt(self, path))
        if path == "/api/rt/refresh":       # public Refresh button (rate-limited per IP inside realtime.refresh)
            self.body()
            try: return self.send(*_rt().refresh(self.ip()))
            except Exception as ex: traceback.print_exc(); return self.send(500, {"error": str(ex)[:200]})
        if path == "/internal/writer/spend":   # box-signed: raise today's spend ledger floor (never decreases the cap or the counts)
            raw = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 400000))
            ok, why = verify(self, "POST", path, hashlib.sha256(raw).hexdigest())
            if not ok: return self.send(403, {"error": why})
            try:
                import story_writer
                return self.send(200, story_writer.seed_spend(json.loads(raw or b"{}")))
            except ValueError as ex:
                return self.send(400, {"error": str(ex)[:200]})
            except Exception as ex:
                traceback.print_exc(); return self.send(500, {"error": str(ex)[:200]})
        if path == "/internal/x7/event":    # Dec 4 2026 (t459u): rank 7+ X poster log + HOLD email; scanner-signed (BN_WORKER_SECRET)
            raw = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 400000))
            ok, why = verify_worker(self, "POST", path, hashlib.sha256(raw).hexdigest())
            if not ok: return self.send(403, {"error": why})
            try:
                import x7_node
                return self.send(*x7_node.handle(json.loads(raw or b"{}")))
            except Exception as ex: traceback.print_exc(); return self.send(500, {"error": str(ex)[:200]})
        if path == "/internal/x7/fresh":    # Dec 5 2026 (t625): uncached fresh rank 7+ feed + release trace for the x7 poster; scanner-signed
            raw = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 20000))
            ok, why = verify_worker(self, "POST", path, hashlib.sha256(raw).hexdigest())
            if not ok: return self.send(403, {"error": why})
            try:
                import x7_fresh
                return self.send(*x7_fresh.handle(json.loads(raw or b"{}")))
            except Exception as ex: traceback.print_exc(); return self.send(500, {"error": str(ex)[:200]})
        if path == "/internal/x7/ledger":   # Dec 5 2026 (t615u): no-duplicate-image ledger (check / add); scanner-signed
            raw = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 2000000))
            ok, why = verify_worker(self, "POST", path, hashlib.sha256(raw).hexdigest())
            if not ok: return self.send(403, {"error": why})
            try:
                import image_ledger
                return self.send(*image_ledger.handle(json.loads(raw or b"{}")))
            except Exception as ex: traceback.print_exc(); return self.send(500, {"error": str(ex)[:200]})
        if path == "/internal/x7/image":    # Dec 4 2026 (t519u/t520u): the x7 image (same bytes as the X post) becomes the story page hero + share card; scanner-signed
            raw = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 6000000))
            ok, why = verify_worker(self, "POST", path, hashlib.sha256(raw).hexdigest())
            if not ok: return self.send(403, {"error": why})
            try:
                import x7_node
                return self.send(*x7_node.handle_image(json.loads(raw or b"{}")))
            except Exception as ex: traceback.print_exc(); return self.send(500, {"error": str(ex)[:200]})
        if path == "/internal/wire/qa":     # Matt 11:18 PM ET: box-signed post-publish QA (holds + read-only card facts)
            raw = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 400000))
            ok, why = verify(self, "POST", path, hashlib.sha256(raw).hexdigest())
            if not ok: return self.send(403, {"error": why})
            try:
                import wire_timeline as WT
                return self.send(200, WT.qa_endpoint(json.loads(raw or b"{}")))
            except Exception as ex: traceback.print_exc(); return self.send(500, {"error": str(ex)[:200]})
        if path in ("/internal/newsletter/test", "/internal/newsletter/status", "/internal/newsletter/send_now"):   # t373: box-signed (BN_SYNC_SECRET HMAC) newsletter ops
            self.body(); raw = getattr(self, "_raw", b"") or b""
            ok, why = verify(self, "POST", path, hashlib.sha256(raw).hexdigest())
            if not ok: return self.send(403, {"error": why})
            import newsletter as NL
            try: d = json.loads(raw or b"{}")
            except Exception: d = {}
            if path.endswith("/status"):
                st = NL.admin_stats()
                if d.get("probe_async"):   # Dec 5 2026: the dry run as a background job (poll with probe_job); box-signed only
                    return self.send(200, NL.probe_async_start(d.get("probe_async"), d.get("slot"), bool(d.get("profile"))))
                if d.get("probe_job"):
                    return self.send(200, NL.probe_async_get(d.get("probe_job")))
                if d.get("ledger_check"):   # Dec 5 2026: read-only "is this picture already used anywhere?" for the dry-run proof; box-signed only
                    try: return self.send(200, {"ledger_check": NL.probe_ledger_check(d.get("ledger_check"))})
                    except Exception as ex: return self.send(200, {"ledger_check": {"error": f"{type(ex).__name__}: {ex}"[:200]}})
                if d.get("probe_email"):   # Nov 28: read-only per-subscriber dry run (no send, no writes to sends/mail_log); box-signed only
                    try: return self.send(200, {"probe": NL.probe_subscriber(d.get("probe_email"), d.get("slot"))})
                    except Exception as ex: traceback.print_exc(); return self.send(200, {"probe": {"error": f"{type(ex).__name__}: {ex}"[:300]}})
                return self.send(200, {"counts": st["counts"], "sender": st["sender"], "next_slots": st["next_slots"], "runs": st["runs"][:6],
                                       "mail": st["mail"][:8], "render_scheduler": bool(NL.cfg().get("render_scheduler")), "restored": SYNC["restored"], "held": dict(NL.HELD),
                                       "lookup": _nl_lookup(NL, d.get("email")), "active_by_frequency": st.get("active_by_frequency"),
                                       "breaking": _nl_breaking(NL)})
            if path.endswith("/send_now"):   # Nov 8: owner-approved one-off send of a brief slot (e.g. a missed morning). Box-signed; once per key.
                slot = d.get("slot") if d.get("slot") in ("morning", "evening") else None
                tag = "".join(ch for ch in str(d.get("tag") or "manual") if ch.isalnum())[:20] or "manual"
                if not slot: return self.send(400, {"error": "slot must be morning or evening"})
                at = NL.now(); key = f"{at.astimezone(NL.ET).date().isoformat()}@{slot}-{tag}"
                k = NL.db()
                try:
                    k.execute("INSERT INTO slot_runs(slot_key,slot_time,status,started,note) VALUES(?,?,?,?,?)", (key, NL.iso(at), "running", NL.iso(at), "manual send approved by owner")); k.commit()
                except Exception as ex: k.close(); return self.send(409, {"error": f"already ran: {key}"})
                k.close()
                with NL._LOCK: st, agg = NL.run_slot(key, slot, at, NL.cfg())
                return self.send(200, {"key": key, "status": st, "counts": agg, "sender_mode": NL.sender_status()["mode"]})
            return self.send(*NL.admin_action({"action": "test_send", "email": d.get("email"), "location": d.get("location")}))
        if path == "/api/hit":   # own visitor counter beacon (usage_stats.beacon): no cookies, no body beyond the page path, always 204
            self.body(); raw = getattr(self, "_raw", b"") or b""
            try:
                import usage_stats; usage_stats.beacon(self.ip(), self.headers.get("User-Agent", ""), self.headers, raw)
            except Exception: pass
            self.send_response(204); self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", "0"); self.end_headers(); return
        if path == "/api/email-events":   # Resend webhook (Svix-signed; off unless RESEND_WEBHOOK_SECRET is set). See email_events.py
            import email_events as EV, newsletter as NL
            n = int(self.headers.get("Content-Length") or 0)
            if not EV.enabled(): return self.send(404, {"error": "not found"})
            if n > EV.MAX_BODY: return self.send(413, {"error": "too large"})
            raw = self.rfile.read(n) if n > 0 else b""
            if FREEZE["until"] > time.time() or (SYNC_SECRET and not SYNC["restored"]):   # newsletter.db is being handed off/restored: Resend retries later
                return self.send(503, {"error": "busy, retry"})
            return self.send(*EV.handle(self.headers, raw, NL.P["db"]))
        if path in BOX_ONLY:
            self.body(); return self.send(503 if path == "/api/refresh" else 403, {"status": "unavailable", "error": BOX_ONLY[path]})
        if not any(path == p or path.startswith(p + "/") or path.startswith(p + "?") for p in POST_ALLOW):
            self.body(); return self.send(403, {"error": "read-only public node"})
        if any(path == p or path.startswith(p + "/") for p in OWNED_WRITERS) and FREEZE["until"] > time.time():
            self.body(); return self.send(503, {"error": "The site is updating. Please try again in a minute."})
        if any(path == p or path.startswith(p + "/") for p in OWNED_WRITERS) and SYNC_SECRET and not SYNC["restored"] and time.time() - BOOTED < 900:
            self.body(); return self.send(503, {"error": "The site just restarted and is syncing. Please try again in a minute."})
        return super().do_POST()

_WFAIL = {}
def _writer_admin_ok(h):
    """True / False, or None when this IP is locked out (5 bad tries in 10 min). Header X-Admin-Passcode only (never a query string)."""
    ip = h.headers.get("X-Forwarded-For", "").split(",")[0].strip() or h.client_address[0]; t = time.time()
    _WFAIL[ip] = [x for x in _WFAIL.get(ip, []) if t - x < 600]
    if len(_WFAIL[ip]) >= 5: return None
    given = str(h.headers.get("X-Admin-Passcode") or "")
    if given and hmac.compare_digest(given.encode(), server.passcode().encode()): return True
    _WFAIL[ip].append(t); return False

def _map3_prewarm():
    t0 = time.time()
    try:    # Dec 4 2026: serve the last good map rows from the persistent disk at once (no waiting for the handoff or the Wire); kill switch BN_M3_DISK=0
        import heat3
        if heat3.disk_prime(): print(f"map3 disk copy installed {round(time.time() - t0, 2)} s after the prewarm thread started", flush=True)
    except Exception as ex: print("map3 disk prime:", str(ex)[:120], flush=True)
    while HANDOFF.get("state") == "pending" and time.time() - t0 < 600: time.sleep(2)
    time.sleep(3)
    out = {}
    try:
        import heat3_geo
        t = time.time()
        for lab in ("Phoenix, AZ, USA", "Cook County, IL, USA", "Texas, USA", "Ekiti State, Nigeria", "Lagos, Nigeria", "Japan"):
            heat3_geo.resolve(lab)
        out["geo_s"] = round(time.time() - t, 2)
    except Exception as ex: out["geo_err"] = str(ex)[:120]
    try:
        import heat3
        t = time.time(); heat3.payload({}); out["map3_s"] = round(time.time() - t, 2)
        t = time.time(); heat3.live({"live": ["1"]}); out["live_s"] = round(time.time() - t, 2)
        heat3.hist_kick()       # t446u: read the stored Wire history for the 7 d / 30 d / All map windows in the background
    except Exception as ex: out["map3_err"] = str(ex)[:120]
    print(f"map3 prewarm: {out} total {round(time.time() - t0, 1)} s after boot", flush=True)

def _render_bg():
    while True:
        _refresh_state()
        try:
            import feed_health
            feed_health.tick()
        except Exception:
            traceback.print_exc()
        try: _trim()
        except Exception: pass
        time.sleep(60)

# ---------- bind late (2026-11-12, zero-downtime rule) ----------
# Every push still gave ~60-165 s of public /healthz 503 from the NEW boot_id (DEPLOY_LOG Nov 10-11): Render was routing public
# traffic to the new instance as soon as its port opened, while the handoff above was still running (health-check gating was not
# holding traffic on the old instance). Pages survived via the relay, but /healthz, CSS/JS and writes on the new instance did not,
# and a page whose /bn-apple.css 503'd showed the old wide top bar. Fix: do the handoff BEFORE opening the port. Render only
# routes to an instance whose port it can see, so the old instance keeps serving every request until this one has its data.
# Bounded by BN_BIND_WAIT_S (default 240 s; typical handoff 85-165 s): after that we bind anyway and the old behaviour applies
# (/healthz 503 until the handoff ends, relay for pages). Cold start / no peer: the handoff gives up in seconds, so we bind at once.
# BN_BIND_WAIT_S=0 restores binding immediately.
BIND_WAIT_S = int(os.environ.get("BN_BIND_WAIT_S", "240"))
def wait_before_bind():
    if BIND_WAIT_S <= 0 or HANDOFF["state"] != "pending": return 0.0
    t0 = time.time()
    while HANDOFF["state"] == "pending" and time.time() - t0 < BIND_WAIT_S: time.sleep(0.5)
    waited = round(time.time() - t0, 1)
    print(f"bind late: waited {waited} s for the handoff (state {HANDOFF['state']}) before opening the port", flush=True)
    return waited


# ---------- boot speed (Dec 5 2026, Matt t620u: every web deploy was 1-4 min of 502s, and map3 was empty ~10 min after #635) ----------
# The Render disk allows only one instance, so every deploy is stop-then-start: the public 502 lasts from the old instance stopping until
# THIS process opens its port. Measured on #635: ~13 s python start + ~28 s disk restore + ~11 s pg sync + ~6 s boot warm = 59 s; the slower
# deploys spent a further 150-180 s in _boot_warm (a story page build that loads the offline gazetteer on the shared core) BEFORE the port opened.
# Now the port opens right after the restore/sync steps; the warm-ups (boot warm, Wire/OG warm, card backfill) run in bn-boot-tail afterwards, and
# the gazetteer loads in bn-geo-warm from the very first second so it overlaps the disk restore (I/O bound). /healthz stays 503 until the
# boot warm proves a Wire page and an OG card, exactly as before. BN_BOOT_WARM_PRE_BIND=1 restores the old order.
BOOT_MARKS = []
def boot_mark(name):
    try:
        BOOT_MARKS.append((name, round(time.time() - _PROC_T0, 1)))
    except Exception: pass

def _proc_start_time():
    """Seconds since epoch when this process started (from /proc), else the time this module was imported."""
    try:
        with open("/proc/self/stat") as f: st = f.read().rsplit(")", 1)[1].split()
        ticks = float(st[19]); hz = os.sysconf("SC_CLK_TCK")
        with open("/proc/uptime") as f: up = float(f.read().split()[0])
        return time.time() - (up - ticks / hz)
    except Exception:
        return BOOTED
_PROC_T0 = _proc_start_time()
BOOT_WARM_PRE_BIND = os.environ.get("BN_BOOT_WARM_PRE_BIND", "0") == "1"

def _geo_warm():
    """Load the offline gazetteer (geo.gaz, the small-places database, hub_place indexes), then memoise the map's place fixes for the persistent-disk
    copy and the stored history, then mark them ready (heat3.geo_ready). Until then map3 answers from the disk copy without computing any fix."""
    t0 = time.time(); out = {}
    try:
        import heat3_geo, heat3
        for lab in ("Phoenix, AZ, USA", "Cook County, IL, USA", "Texas, USA", "Ekiti State, Nigeria", "Lagos, Nigeria", "Japan"):
            heat3_geo.resolve(lab)
        try:
            import hub_place
            hub_place.locate_headline_first("Tornado warning for Baylor County, TX", "", "NWS")
            hub_place.is_home_label("Colombia", "Semana")
        except Exception as ex: out["hub_err"] = str(ex)[:100]
        out["gaz_s"] = round(time.time() - t0, 1)
        heat3.hq_warm_all()
    except Exception as ex:
        out["err"] = str(ex)[:120]
        try:
            import heat3; heat3._GEO.set()      # never leave the fixes off forever because a warm step failed
        except Exception: pass
    print(f"geo warm: {out} total {round(time.time() - t0, 1)} s", flush=True)

def _boot_tail(port=None):
    """Everything between 'restore done' and 'port open' that is not needed to open the port: runs after the bind."""
    try:
        try:
            import wire_check as WC
            if WC.story_cards_on():
                import share_card
                share_card._ensure_fworker()
        except Exception:
            traceback.print_exc()
        _boot_warm()
    except Exception:
        traceback.print_exc()
        BOOT_WARM["done"] = True
    boot_mark("boot_warm_done")
    for name, fn in (("wire warm", lambda: __import__("wire_timeline").start_warm()),
                     ("og prewarm", lambda: __import__("topic_og").start_prewarm()),
                     ("xwarm", lambda: __import__("wire_v2").start_xwarm())):
        try: fn()
        except Exception: traceback.print_exc()
    try:   # after og=true: one-time throttled photo backfill of the top Wire items (does not block healthz)
        if BOOT_WARM.get("og"):
            threading.Thread(target=_card_backfill, name="card-backfill", daemon=True).start()
    except Exception:
        traceback.print_exc()

def _first_answer_probe(port):
    """Log how long the first public answers took once the port was open (measured on this instance, loopback): /api/signal/map3 and /healthz."""
    import urllib.request
    time.sleep(0.3)
    for path in ("/api/signal/map3", "/healthz", "/"):
        t = time.time(); code = 0; n = 0
        try:
            with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"User-Agent": "bn-boot-probe"}), timeout=300) as r:
                n = len(r.read()); code = r.status
        except Exception as ex:
            code = getattr(ex, "code", 0) or -1
        print(f"boot first answer: {path} HTTP {code} {n} bytes in {round(time.time() - t, 2)} s ({round(time.time() - _PROC_T0, 1)} s after process start)", flush=True)

if __name__ == "__main__":
    server.passcode()      # creates a random one if none was provided (admin then unusable until the box pushes the real one)
    port = int(os.environ.get("PORT", "10000"))
    try:   # Dec 2 2026 (CD-26): per-thread CPU profile to the app log every 5 min (cpu_prof.py; read-only; BN_CPU_PROF=0 = off)
        import cpu_prof
        cpu_prof.start()
    except Exception:
        traceback.print_exc()
    boot_mark("imports_done")
    try:   # Dec 5 2026: the map's last good rows are on the disk already: install them now (one file read) and load the gazetteer in the background
        # while the disk restore below (I/O bound) runs; map3 never waits on either.
        import heat3
        if heat3.disk_prime(): boot_mark("map3_disk_primed")
        threading.Thread(target=_geo_warm, name="bn-geo-warm", daemon=True).start()
    except Exception:
        traceback.print_exc()
    if not SYNC_SECRET: print("WARNING: BN_SYNC_SECRET not set; the box cannot push data", flush=True)
    try:   # Nov 30 2026 (Matt t87u): 5 GB Render disk at /var/data. Restore the DB mirror BEFORE the handoff/readers start, then keep it
        # fresh in the background (disk_persist.py). No-op without a mounted disk (BN_DISK_PERSIST=0 = off).
        import disk_persist
        disk_persist.restore_on_boot()
        boot_mark("disk_restored")
        disk_persist.start(ready=lambda: has_data() and HANDOFF["state"] != "pending")
    except Exception:
        traceback.print_exc()
    try:
        _nl_mark_restored_if_ready()
    except Exception:
        traceback.print_exc()
    try:   # Dec 4 2026: data/story_reports.json lives on the ephemeral disk and used to vanish on every deploy; restore the
        # persistent-disk copy (same empty-file rule as newsletter.db) and register it in the sync manifest. Kill: BN_STORY_REPORTS_DISK=0.
        import story_reports_persist as _SRP
        if _SRP.restore_on_boot():
            rel = _SRP.REL
            with _mlock:
                MAN[rel] = _sha(os.path.join(BASE, rel))
                _save_manifest()
    except Exception:
        traceback.print_exc()
    try:   # Dec 4 2026 (evening): newsletter_analysis.json (analyst notes) was wiped by the 6:07 PM deploy; same disk copy + same empty-file rule
        import nl_analysis_persist as _NAP
        if _NAP.restore_on_boot():
            rel = _NAP.REL
            with _mlock:
                MAN[rel] = _sha(os.path.join(BASE, rel))
                _save_manifest()
    except Exception:
        traceback.print_exc()
    try:   # Dec 4 2026: dual-write newsletter + durable blobs to Render Postgres when DATABASE_URL is set.
        import pg_durable
        pg_durable.restore_on_boot()
        boot_mark("pg_synced")
        pg_durable.start()
    except Exception:
        traceback.print_exc()
    t = threading.Thread(target=_render_bg, daemon=True); t.start()
    start_handoff()
    print(f"deploy handoff: {HANDOFF['state']} (peer url set: {bool(HANDOFF_URL)})", flush=True)
    try:   # Nov 23 2026: new stories' map place read once by the xAI API and stored (story_places.py; BN_PLACES=0 = off)
        import story_places
        story_places.start(ready=lambda: has_data() and HANDOFF["state"] != "pending", paused=lambda: FREEZE["until"] > time.time())
    except Exception as ex:
        print("story_places start:", ex, flush=True)
    try:   # Nov 21 2026: story writer (story_writer.py). Templates + publish gate run even when BN_WRITER=0; the paid API writer is idle without XAI_API_KEY or when BN_WRITER=0
        import story_writer
        story_writer.start(ready=lambda: has_data() and HANDOFF["state"] != "pending", paused=lambda: FREEZE["until"] > time.time())
    except Exception: traceback.print_exc()
    try:   # Nov 22 2026 (pt1745u): during the handoff (before we bind) the weather map takes the old instance's Open-Meteo grids, so a deploy never refills them
        threading.Thread(target=lambda: server._addon_mod("wxmap").warm_once(), name="wxmap-boot", daemon=True).start()
    except Exception: traceback.print_exc()
    try:   # Dec 3 2026 (t468u): warm /crime in the background (bundled FBI rates DB, geocoder tables, county/world JSON) so the first visitor does not wait ~24 s
        threading.Thread(target=lambda: server._addon_mod("crime").warm_once(), name="crime-boot", daemon=True).start()
    except Exception: traceback.print_exc()
    try:   # Water advisories: restore last snapshot and refresh in the background so /api/water/map never blocks the map
        threading.Thread(target=lambda: server._addon_mod("water").warm_once(), name="water-boot", daemon=True).start()
    except Exception: traceback.print_exc()
    wait_before_bind()
    boot_mark("handoff_settled")
    if BOOT_WARM_PRE_BIND:      # old order (kill switch): boot warm, Wire warm, OG prewarm and xwarm all run before the port opens
        try:
            try:
                import wire_check as WC
                if WC.story_cards_on():
                    import share_card
                    share_card._ensure_fworker()
            except Exception:
                traceback.print_exc()
            _boot_warm()
        except Exception:
            traceback.print_exc()
            BOOT_WARM["done"] = True
        try:   # Nov 25 2026: start the one Wire warm thread (bn-wire-warm) at boot so the first /api/wire_tl is a cache hit
            import wire_timeline
            wire_timeline.start_warm()
        except Exception:
            traceback.print_exc()
        try:   # Dec 3 2026 (Matt t442u): warm every /og/topic card so a story's X card never waits on a cold 2 s render. Kill switch: BN_OG_PREWARM=0.
            import topic_og
            topic_og.start_prewarm()
        except Exception:
            traceback.print_exc()
        try:   # Dec 3 2026 (Matt t447u/t448u): build the crawler page of the newest Wire stories ahead of any share. Kill switch: BN_XWARM=0.
            import wire_v2
            wire_v2.start_xwarm()
        except Exception:
            traceback.print_exc()
    else:
        threading.Thread(target=_boot_tail, name="bn-boot-tail", daemon=True).start()
    try:   # Dec 2 2026 (CD-26): the first /api/signal/map3 and ?live=1 after a deploy took 10.5 s / 21.9 s while the offline gazetteer
        # (heat3_geo) loaded and the map rows were built inside a visitor's request. Build both once in the background right after boot.
        # Kill switch: BN_MAP3_PREWARM=0.
        if os.environ.get("BN_MAP3_PREWARM", "1") != "0":
            threading.Thread(target=_map3_prewarm, name="bn-map3-prewarm", daemon=True).start()
    except Exception:
        traceback.print_exc()
    try:   # Nov 30 2026 (Matt): cloud wire hub (wire_hub.py) - own database wire_hub.db (Render-owned, carried by the deploy handoff);
        # blackout.db and the Mac pushes are untouched. Off unless BN_WIRE_HUB=1. Starts after the handoff settles; this thread then
        # stays as the hub's watchdog (restarts a dead ingest/publisher thread every 30 s).
        def _hub_wait():
            t0 = time.time()
            while HANDOFF.get("state") == "pending" and time.time() - t0 < 600:
                time.sleep(3)
            import wire_hub
            print(f"wire hub: on={wire_hub.on()} handoff={HANDOFF.get('state')} db={os.path.basename(wire_hub.DB)}", flush=True)
            while True:
                try:
                    wire_hub.start()
                except Exception:
                    traceback.print_exc()
                time.sleep(30)
        threading.Thread(target=_hub_wait, name="bn-wire-hub-wait", daemon=True).start()
    except Exception:
        traceback.print_exc()
    try:   # Dec 2 2026 (CD-29): durable /wire/<id> permalink ledger (wire_permalinks.py). Starts after the handoff settles (so a handed-over
        # wire_permalinks.db is installed first), then backfills every hub + scanner story each minute. Kill switch: BN_PERMALINKS=0.
        def _permalinks_wait():
            t0 = time.time()
            while HANDOFF.get("state") == "pending" and time.time() - t0 < 600:
                time.sleep(3)
            import wire_permalinks
            print(f"permalinks: on={wire_permalinks.on()} handoff={HANDOFF.get('state')}", flush=True)
            while True:
                try:
                    wire_permalinks.start()
                except Exception:
                    traceback.print_exc()
                time.sleep(60)
        threading.Thread(target=_permalinks_wait, name="bn-permalinks-wait", daemon=True).start()
    except Exception:
        traceback.print_exc()
    try:   # Dec 1 2026 (Matt pt157u "It's a ghost town"): Wire filter depth store (wire_depth.py) - its own wire_depth_data/wire_depth.db,
        # every Type / Region filter reads it by index. Starts after the handoff settles (the CPU is busy installing during it);
        # this thread then stays as its watchdog. Kill switch: BN_WIRE_DEPTH=0.
        def _depth_wait():
            t0 = time.time()
            while HANDOFF.get("state") == "pending" and time.time() - t0 < 600:
                time.sleep(3)
            import wire_depth
            print(f"wire depth: on={wire_depth.on()} handoff={HANDOFF.get('state')}", flush=True)
            while True:
                try:
                    wire_depth.start()
                except Exception:
                    traceback.print_exc()
                time.sleep(30)
        threading.Thread(target=_depth_wait, name="bn-wire-depth-wait", daemon=True).start()
    except Exception:
        traceback.print_exc()
    try:   # Nov 25 2026: /tmp hit Render's 2 GB eviction limit 4x; one thread trims stale archives and rebuildable caches
        import tmp_janitor
        tmp_janitor.start()
    except Exception:
        traceback.print_exc()
    try:   # Dec 3 2026 (Matt t451u "cleaning automatically"): WAL checkpoint + PRAGMA optimize on the Render-written cache/Wire DBs and
        # in-memory cache trim every 3 h (auto_maintenance.py; never opens newsletter.db or the scanner data). Kill switch: BN_AUTO_CLEANUP=0.
        import auto_maintenance
        auto_maintenance.start()
    except Exception:
        traceback.print_exc()
    try:   # after og=true: one-time throttled photo backfill of the top Wire items (does not block healthz); the new order starts it in bn-boot-tail
        if BOOT_WARM_PRE_BIND and BOOT_WARM.get("og"):
            threading.Thread(target=_card_backfill, name="card-backfill", daemon=True).start()
    except Exception:
        traceback.print_exc()
    boot_mark("port_open")
    print(f"boot phases (s after process start): {BOOT_MARKS}", flush=True)
    threading.Thread(target=_first_answer_probe, args=(port,), name="bn-boot-probe", daemon=True).start()
    print(f"blackout.network public node on 0.0.0.0:{port} (boot {BOOT_ID}); background jobs blocked so far: {len(BLOCKED)}", flush=True)
    server.ThreadingHTTPServer.daemon_threads = True
    server.ThreadingHTTPServer.request_queue_size = 256   # t338: the default listen backlog (5) overflowed on page loads (~40 parallel requests) -> Render 502s
    server.ThreadingHTTPServer(("0.0.0.0", port), RH).serve_forever()
