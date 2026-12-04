"""Comms Lab accounts: Username + Password sign-in with a zero-knowledge encrypted vault (task CD-5, Dec 2 2026).

The browser derives two independent keys from the password with PBKDF2-SHA-256 (150,000 rounds): an `auth` key (sent as a 64-hex string)
and a `vault` key (AES-GCM-256, never leaves the device). The server only ever sees `auth_hash`, which it re-hashes with a per-user random
salt (scrypt) and compares in constant time, plus an opaque AES-GCM ciphertext. No email, no phone, no plaintext, no password.

Storage: a dedicated SQLite file (WAL, chmod 600), NEVER blackout.db:
  BN_COMMS_VAULT_DB  explicit path (tests / local dev)
  <BN_PERSIST_DIR or /var/data>/comms/comms_v2.db   when that Render disk is a real mount (survives deploys)
  <BN_STATE_DIR or tmp>/comms_v2.db                  otherwise (EPHEMERAL)

Dec 4 2026 (Matt pt180u, "ditch the old accounts, blank slate"): accounts start fresh in comms_v2.db. The previous file
comms_vaults.db is never opened read-write again. Before comms_v2.db is first created, archive_v1() copies every file in the disk's
comms/ folder (comms_vaults.db + -wal/-shm, boosters.json) into comms/archive_20261204/ (files 0400, folder 0500, MANIFEST.json with
sha256). Nothing serves /var/data, and the original files stay in place, so a code rollback restores the old accounts unchanged.
Routes live under /comms/auth/* (outside /api/*, so the /api rate limit never applies); this module has its own limits.
"""
import os, re, json, time, hmac, hashlib, base64, sqlite3, secrets, threading, tempfile, collections

USER_RE = re.compile(r"^[a-z0-9_.-]{2,20}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
B64_RE = re.compile(r"^[A-Za-z0-9+/]+={0,2}$")
IV_MAX = 24
CT_MAX = 2_800_000            # base64 chars, about 2 MB of ciphertext
CT_MIN = 16
TOKEN_TTL = 30 * 86400
WINDOW = 300
LIM_IP = 40                   # login / password per IP per 5 min (a household with several devices signs in often)
LIM_REG = 5                   # new accounts per IP per 5 min (open signup since Dec 4 2026: no invitation code)
LIM_REG_HOUR = 12             # new accounts per IP per hour
LIM_REG_GLOBAL = 300          # new accounts per hour, all IPs together
LIM_DEL = 20                  # account deletions per IP per 5 min
LIM_CHECK = 60                # username availability checks per IP per 5 min
LIM_VAULT = 90                # vault uploads per IP per 5 min
LIM_DIR = 300                  # directory publishes / lookups per IP per 5 min
INBOX_RE = re.compile(r"^BN(-[A-Z0-9]{4}){4}$")
B64U_RE = re.compile(r"^[A-Za-z0-9_-]{40,50}$")
LIM_FAIL_USER = 10            # failed logins per username per 5 min
NO_STORE = {"X-Robots-Tag": "noindex, nofollow"}
GENERIC = "Incorrect username or password."

_lock = threading.RLock()
_hits = collections.defaultdict(list)     # (kind, key) -> [timestamps]
_conn = None
_conn_path = None
_secret = None


DB_FILE = "comms_v2.db"          # blank slate (Dec 4 2026); the old comms_vaults.db is archived, never loaded
OLD_FILES = ("comms_vaults.db", "comms_vaults.db-wal", "comms_vaults.db-shm", "boosters.json")
ARCHIVE_DIR = "archive_20261204"
ARCHIVE = {"state": "not_run"}


def _disk_comms_dir():
    d = os.environ.get("BN_PERSIST_DIR") or "/var/data"
    try:
        if os.path.ismount(d) and os.access(d, os.W_OK): return os.path.join(d, "comms")
    except Exception: pass
    return None


def db_path():
    f = os.environ.get("BN_COMMS_VAULT_DB")
    if f: return f
    d = _disk_comms_dir()
    if d: return os.path.join(d, DB_FILE)
    return os.path.join(os.environ.get("BN_STATE_DIR") or os.path.join(tempfile.gettempdir(), "bn_state"), DB_FILE)


def archive_v1(comms_dir):
    """One-time, idempotent, copy-only backup of the previous Comms data into <comms_dir>/archive_20261204/ (read-only).
    Never writes, moves or deletes the originals. Returns a small status dict (no secrets, no row data)."""
    import shutil
    arc = os.path.join(comms_dir, ARCHIVE_DIR); man = os.path.join(arc, "MANIFEST.json")
    if os.path.exists(man):
        try:
            with open(man) as fh: m = json.load(fh)
            return {"state": "present", "dir": arc, "files": sorted(m.get("files", {})), "created": m.get("created")}
        except Exception:
            return {"state": "present", "dir": arc}
    have = [f for f in OLD_FILES if os.path.isfile(os.path.join(comms_dir, f))]
    if not have: return {"state": "nothing_to_archive", "dir": arc}
    os.makedirs(arc, mode=0o700, exist_ok=True)
    os.chmod(arc, 0o700)
    files = {}
    for f in have:                                   # exact byte copies (db + wal + shm keep every committed row)
        src = os.path.join(comms_dir, f); dst = os.path.join(arc, f)
        shutil.copy2(src, dst)
        h = hashlib.sha256()
        with open(dst, "rb") as fh:
            for blk in iter(lambda: fh.read(1 << 20), b""): h.update(blk)
        files[f] = {"bytes": os.path.getsize(dst), "sha256": h.hexdigest()}
    if "comms_vaults.db" in have:                    # plus one consolidated snapshot (sqlite backup API, read-only source)
        try:
            snap = os.path.join(arc, "comms_vaults.snapshot.db")
            tmpd = tempfile.mkdtemp(prefix="bn_comms_arc_")   # work on a scratch copy, so the originals' -shm is not touched either
            for f in have:
                if f.startswith("comms_vaults.db"): shutil.copy2(os.path.join(arc, f), os.path.join(tmpd, f))
            src = sqlite3.connect(os.path.join(tmpd, "comms_vaults.db"), timeout=10)
            dst = sqlite3.connect(snap)
            with dst: src.backup(dst)
            n = dst.execute("SELECT COUNT(*) FROM comms_vaults").fetchone()[0]
            dst.close(); src.close(); shutil.rmtree(tmpd, ignore_errors=True)
            files["comms_vaults.snapshot.db"] = {"bytes": os.path.getsize(snap), "accounts": int(n)}
        except Exception as e:
            files["comms_vaults.snapshot.db"] = {"error": type(e).__name__}
    with open(man, "w") as fh:
        json.dump({"created": time.strftime("%Y-%m-%d %H:%M:%S %Z"), "created_ts": time.time(), "source": comms_dir,
                   "reason": "Comms blank slate (Matt pt180u, Dec 4 2026); originals left in place for rollback", "files": files}, fh, indent=1)
    for f in os.listdir(arc):
        try: os.chmod(os.path.join(arc, f), 0o400)
        except Exception: pass
    os.chmod(arc, 0o500)
    return {"state": "created", "dir": arc, "files": sorted(files)}


def _archive_once(p):
    d = os.path.dirname(p)
    if ARCHIVE.get("state") in ("created", "present", "nothing_to_archive") or os.environ.get("BN_COMMS_VAULT_DB"): return
    if d != (_disk_comms_dir() or ""): return
    try: ARCHIVE.clear(); ARCHIVE.update(archive_v1(d))
    except Exception as e: ARCHIVE.clear(); ARCHIVE.update({"state": "error", "error": type(e).__name__})


def backing():
    p = db_path()
    return {"path_kind": "persistent_disk" if p.startswith((os.environ.get("BN_PERSIST_DIR") or "/var/data") + os.sep) else "ephemeral" if "BN_COMMS_VAULT_DB" not in os.environ else "explicit", "engine": "sqlite-wal"}


def _db():
    global _conn, _conn_path, _secret
    p = db_path()
    with _lock:
        if _conn is not None and _conn_path == p: return _conn
        if _conn is not None:
            try: _conn.close()
            except Exception: pass
        os.makedirs(os.path.dirname(p) or ".", mode=0o700, exist_ok=True)
        _archive_once(p)                 # backup the previous Comms data BEFORE the new file exists
        if ARCHIVE.get("state") == "error" and not os.path.exists(p):
            raise RuntimeError("comms archive failed; refusing to start a new account store")
        c = sqlite3.connect(p, check_same_thread=False, timeout=10, isolation_level=None)
        try: c.execute("PRAGMA journal_mode=WAL")
        except Exception: pass
        c.execute("PRAGMA synchronous=FULL")
        c.execute("CREATE TABLE IF NOT EXISTS comms_vaults (username TEXT PRIMARY KEY, salt BLOB NOT NULL, verifier BLOB NOT NULL, epoch INTEGER NOT NULL DEFAULT 1,"
                  " vault_iv TEXT NOT NULL, vault_ct TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL)")
        have = {r[1] for r in c.execute("PRAGMA table_info(comms_vaults)").fetchall()}
        for col in ("inbox_code", "dh_pub", "display_name", "avatar"):      # directory columns: PUBLIC data only (never a private key)
            if col not in have:
                try: c.execute("ALTER TABLE comms_vaults ADD COLUMN %s TEXT DEFAULT ''" % col)
                except sqlite3.OperationalError: pass
        c.execute("CREATE TABLE IF NOT EXISTS comms_meta (k TEXT PRIMARY KEY, v BLOB NOT NULL)")
        row = c.execute("SELECT v FROM comms_meta WHERE k='token_secret'").fetchone()
        if not row:
            c.execute("INSERT OR IGNORE INTO comms_meta(k,v) VALUES('token_secret',?)", (secrets.token_bytes(32),))
            row = c.execute("SELECT v FROM comms_meta WHERE k='token_secret'").fetchone()
        _secret = bytes(row[0])
        try:
            for suf in ("", "-wal", "-shm"):
                if os.path.exists(p + suf): os.chmod(p + suf, 0o600)
        except Exception: pass
        _conn, _conn_path = c, p
        return c


def _hit(kind, key):
    with _lock: _hits[(kind, key)].append(time.time())


def _limited(kind, key, limit, count=True, window=None):
    now = time.time()
    with _lock:
        w = window or (3600 if kind in ("regh", "regg") else WINDOW)
        L = [t for t in _hits[(kind, key)] if now - t < w]
        over = len(L) >= limit
        if count and not over: L.append(now)
        _hits[(kind, key)] = L
        if len(_hits) > 20000:
            for k in [k for k, v in _hits.items() if not v or now - v[-1] > 3600][:10000]: _hits.pop(k, None)
        return over


def _b64u(b): return base64.urlsafe_b64encode(b).decode().rstrip("=")
def _unb64u(s): return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _scrypt(auth_hex, salt):
    return hashlib.scrypt(bytes.fromhex(auth_hex), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)


def _token(username, epoch):
    _db()
    pl = _b64u(json.dumps({"u": username, "e": epoch, "x": int(time.time()) + TOKEN_TTL}, separators=(",", ":")).encode())
    return pl + "." + _b64u(hmac.new(_secret, pl.encode(), hashlib.sha256).digest())


def _check_token(headers):
    h = headers or {}
    a = h.get("authorization") or h.get("Authorization") or ""
    if not a.lower().startswith("bearer "): return None
    tok = a[7:].strip()
    try:
        pl, sig = tok.split(".", 1)
        _db()
        if not hmac.compare_digest(_b64u(hmac.new(_secret, pl.encode(), hashlib.sha256).digest()), sig): return None
        d = json.loads(_unb64u(pl))
        if int(d["x"]) < time.time() or not USER_RE.match(d["u"]): return None
        row = _db().execute("SELECT epoch FROM comms_vaults WHERE username=?", (d["u"],)).fetchone()
        if not row or int(row[0]) != int(d["e"]): return None
        return d["u"]
    except Exception:
        return None


def _vault_ok(d):
    iv, ct = d.get("vault_iv"), d.get("vault_ct")
    if not (isinstance(iv, str) and isinstance(ct, str)): return 400, "Invalid vault."
    if len(ct) > CT_MAX: return 413, "Vault is too large."
    if not (8 <= len(iv) <= IV_MAX and B64_RE.match(iv) and CT_MIN <= len(ct) and B64_RE.match(ct)): return 400, "Invalid vault."
    return None


def _ip(ip): return ip or "?"


def check(qs, ip=None):
    u = qs.get("username") if isinstance(qs, dict) else None
    if isinstance(u, list): u = u[0] if u else ""
    u = (u or "").strip().lstrip("@").strip().lower() if isinstance(u, str) else ""
    if _limited("chk", _ip(ip), LIM_CHECK): return 429, {"error": "Too many tries. Wait a few minutes."}
    if not USER_RE.match(u): return 400, {"error": "Use 2 to 20 lowercase letters, numbers, dots, dashes or underscores.", "available": False}
    row = _db().execute("SELECT 1 FROM comms_vaults WHERE username=?", (u,)).fetchone()
    return 200, {"available": row is None}


def register(d, ip=None):
    if not isinstance(d, dict): return 400, {"error": "Invalid request."}
    if _limited("reg", _ip(ip), LIM_REG, count=False) or _limited("regh", _ip(ip), LIM_REG_HOUR, count=False) or _limited("regg", "*", LIM_REG_GLOBAL, count=False):
        return 429, {"error": "Too many new accounts from this network. Try again later."}
    u, ah = d.get("username"), d.get("auth_hash")
    if not (isinstance(u, str) and USER_RE.match(u) and isinstance(ah, str) and HEX64.match(ah)): return 400, {"error": "Invalid username or password."}
    bad = _vault_ok(d)
    if bad: return bad[0], {"error": bad[1]}
    inbox, pub, err = "", "", None
    if d.get("inbox_code") is not None or d.get("dh") is not None:      # optional: publish the PUBLIC directory entry at signup so the account is reachable immediately
        inbox, pub, err = _dir_keys(d)
        if err: return 400, {"error": err}
    dn = _clean_dn(d.get("display_name"))
    av, err = _clean_av(d.get("avatar"))
    if err: return 400, {"error": err}
    salt = secrets.token_bytes(16); ver = _scrypt(ah, salt); now = time.time(); c = _db()
    try:
        with _lock:
            c.execute("INSERT INTO comms_vaults(username,salt,verifier,epoch,vault_iv,vault_ct,created_at,updated_at,inbox_code,dh_pub,display_name,avatar) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                      (u, salt, ver, 1, d["vault_iv"], d["vault_ct"], now, now, inbox, pub, dn, av))
    except sqlite3.IntegrityError:
        return 409, {"error": "That username is taken."}
    for k, key in (("reg", _ip(ip)), ("regh", _ip(ip)), ("regg", "*")): _hit(k, key)
    return 200, {"ok": True, "token": _token(u, 1), "updated_at": now, "ready": bool(inbox and pub)}


def login(d, ip=None):
    if not isinstance(d, dict): return 400, {"error": "Invalid request."}
    if _limited("log", _ip(ip), LIM_IP): return 429, {"error": "Too many tries. Wait a few minutes."}
    u, ah = d.get("username"), d.get("auth_hash")
    if not (isinstance(u, str) and USER_RE.match(u) and isinstance(ah, str) and HEX64.match(ah)): return 401, {"error": GENERIC}
    if _limited("fail", u, LIM_FAIL_USER, count=False): return 429, {"error": "Too many tries. Wait a few minutes."}
    row = _db().execute("SELECT salt,verifier,epoch,vault_iv,vault_ct,updated_at FROM comms_vaults WHERE username=?", (u,)).fetchone()
    salt = bytes(row[0]) if row else b"\0" * 16
    got = _scrypt(ah, salt)                      # always hash, so unknown names cost the same time
    if not row or not hmac.compare_digest(got, bytes(row[1])):
        _limited("fail", u, LIM_FAIL_USER)       # count the failure
        return 401, {"error": GENERIC}
    return 200, {"ok": True, "token": _token(u, int(row[2])), "vault_iv": row[3], "vault_ct": row[4], "updated_at": row[5]}


def put_vault(d, headers=None, ip=None):
    if not isinstance(d, dict): return 400, {"error": "Invalid request."}
    if _limited("vlt", _ip(ip), LIM_VAULT): return 429, {"error": "Too many tries. Wait a few minutes."}
    u = _check_token(headers)
    if not u: return 401, {"error": "Please sign in again."}
    bad = _vault_ok(d)
    if bad: return bad[0], {"error": bad[1]}
    now = time.time()
    with _lock: _db().execute("UPDATE comms_vaults SET vault_iv=?, vault_ct=?, updated_at=? WHERE username=?", (d["vault_iv"], d["vault_ct"], now, u))
    return 200, {"ok": True, "updated_at": now}


def change_password(d, headers=None, ip=None):
    if not isinstance(d, dict): return 400, {"error": "Invalid request."}
    if _limited("pw", _ip(ip), LIM_IP): return 429, {"error": "Too many tries. Wait a few minutes."}
    u = _check_token(headers)
    if not u: return 401, {"error": "Please sign in again."}
    oh, nh = d.get("old_auth_hash"), d.get("new_auth_hash")
    if not (isinstance(oh, str) and HEX64.match(oh) and isinstance(nh, str) and HEX64.match(nh)): return 400, {"error": "Invalid password."}
    bad = _vault_ok(d)
    if bad: return bad[0], {"error": bad[1]}
    if _limited("fail", u, LIM_FAIL_USER, count=False): return 429, {"error": "Too many tries. Wait a few minutes."}
    c = _db(); row = c.execute("SELECT salt,verifier,epoch FROM comms_vaults WHERE username=?", (u,)).fetchone()
    if not row or not hmac.compare_digest(_scrypt(oh, bytes(row[0])), bytes(row[1])):
        _limited("fail", u, LIM_FAIL_USER); return 401, {"error": GENERIC}
    salt = secrets.token_bytes(16); ver = _scrypt(nh, salt); ep = int(row[2]) + 1; now = time.time()
    with _lock:
        c.execute("UPDATE comms_vaults SET salt=?, verifier=?, epoch=?, vault_iv=?, vault_ct=?, updated_at=? WHERE username=?", (salt, ver, ep, d["vault_iv"], d["vault_ct"], now, u))
    return 200, {"ok": True, "token": _token(u, ep), "updated_at": now}


def norm_user(u):
    u = (u or "").strip().lstrip("@").strip().lower()
    return u if USER_RE.match(u) else ""


def _dir_keys(d):
    """Validate a PUBLIC inbox code + ECDH public key. Returns (inbox, pub_json, error). Private `d` and extra fields are dropped."""
    inbox, dh = d.get("inbox_code"), d.get("dh")
    if not (isinstance(inbox, str) and INBOX_RE.match(inbox)): return "", "", "Invalid inbox."
    if not (isinstance(dh, dict) and dh.get("kty") == "EC" and dh.get("crv") == "P-256" and isinstance(dh.get("x"), str) and isinstance(dh.get("y"), str)
            and B64U_RE.match(dh["x"]) and B64U_RE.match(dh["y"])): return "", "", "Invalid key."
    return inbox, json.dumps({"kty": "EC", "crv": "P-256", "x": dh["x"], "y": dh["y"]}, separators=(",", ":")), None


def _clean_dn(dn):
    return re.sub(r"[\x00-\x1f<>]", "", dn).strip()[:32] if isinstance(dn, str) else ""


AV_MAX = 24000                  # profile photo: a small square JPEG data URL (the app sends about 160 px, under 16 KB)
AV_RE = re.compile(r"^data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/]+={0,2}$")


def _clean_av(av):
    if av is None or av == "": return "", None
    if not (isinstance(av, str) and len(av) <= AV_MAX and AV_RE.match(av)): return "", "Invalid photo."
    return av, None


def publish_directory(d, headers=None, ip=None):
    """Save this account's PUBLIC inbox code + ECDH public key so others can message it by username. Private `d` is never stored."""
    if not isinstance(d, dict): return 400, {"error": "Invalid request."}
    if _limited("dir", _ip(ip), LIM_DIR): return 429, {"error": "Too many tries. Wait a few minutes."}
    u = _check_token(headers)
    if not u: return 401, {"error": "Please sign in again."}
    inbox, pub, err = _dir_keys(d)
    if err: return 400, {"error": err}
    dn = _clean_dn(d.get("display_name"))
    if "avatar" in d:
        av, err = _clean_av(d.get("avatar"))
        if err: return 400, {"error": err}
        with _lock: _db().execute("UPDATE comms_vaults SET inbox_code=?, dh_pub=?, display_name=?, avatar=? WHERE username=?", (inbox, pub, dn, av, u))
    else:
        with _lock: _db().execute("UPDATE comms_vaults SET inbox_code=?, dh_pub=?, display_name=? WHERE username=?", (inbox, pub, dn, u))
    return 200, {"ok": True}


def delete_account(d, headers=None, ip=None):
    """Delete the signed-in account (token AND the password-derived auth_hash). Removes only that one row."""
    if not isinstance(d, dict): return 400, {"error": "Invalid request."}
    if _limited("del", _ip(ip), LIM_DEL): return 429, {"error": "Too many tries. Wait a few minutes."}
    u = _check_token(headers)
    if not u: return 401, {"error": "Please sign in again."}
    ah = d.get("auth_hash")
    if not (isinstance(ah, str) and HEX64.match(ah)): return 401, {"error": GENERIC}
    if _limited("fail", u, LIM_FAIL_USER, count=False): return 429, {"error": "Too many tries. Wait a few minutes."}
    c = _db(); row = c.execute("SELECT salt,verifier FROM comms_vaults WHERE username=?", (u,)).fetchone()
    if not row or not hmac.compare_digest(_scrypt(ah, bytes(row[0])), bytes(row[1])):
        _limited("fail", u, LIM_FAIL_USER); return 401, {"error": GENERIC}
    with _lock: c.execute("DELETE FROM comms_vaults WHERE username=?", (u,))
    return 200, {"ok": True, "deleted": u}


def _invite_on():
    try:
        import comms as _c
        return bool(getattr(_c, "GATE_ENABLED", True))
    except Exception:
        return True


def status():
    """Public, no secrets: which store is in use and whether the Dec 4 archive exists."""
    _db()
    a = {k: ARCHIVE.get(k) for k in ("state", "files", "created") if ARCHIVE.get(k) is not None}
    if ARCHIVE.get("dir"): a["dir"] = ARCHIVE["dir"]
    return 200, {"ok": True, "store": DB_FILE if not os.environ.get("BN_COMMS_VAULT_DB") else "explicit", "schema": 2,
                 "backing": backing()["path_kind"], "archive": a, "invite_required": _invite_on()}


def lookup(qs, headers=None, ip=None):
    u = qs.get("username") if isinstance(qs, dict) else None
    if isinstance(u, list): u = u[0] if u else ""
    if _limited("lkp", _ip(ip), LIM_DIR): return 429, {"error": "Too many tries. Wait a few minutes."}
    if not _check_token(headers): return 401, {"error": "Please sign in again."}
    u = norm_user(u)
    if not u: return 404, {"found": False}
    row = _db().execute("SELECT inbox_code, dh_pub, display_name, avatar FROM comms_vaults WHERE username=?", (u,)).fetchone()
    if not row: return 404, {"found": False}
    if not (row[0] and row[1]): return 200, {"found": True, "ready": False, "username": u}
    try: dh = json.loads(row[1])
    except Exception: return 200, {"found": True, "ready": False, "username": u}
    return 200, {"found": True, "ready": True, "username": u, "display_name": row[2] or u, "inbox_code": row[0], "dh": dh, "avatar": row[3] or ""}


LIM_SEARCH = 300              # people searches per IP per 5 min (typing is debounced client-side)
SEARCH_MAX = 50
_COLLAPSE = re.compile(r"[\s_.\-]+")


def _qs1(qs, k):
    v = qs.get(k) if isinstance(qs, dict) else None
    if isinstance(v, list): v = v[0] if v else ""
    return v if isinstance(v, str) else ""


def search(qs, headers=None, ip=None):
    """Directory search over every registered account: username OR display name, case-insensitive, spaces/_/./- ignored. PUBLIC fields only."""
    if _limited("srch", _ip(ip), LIM_SEARCH): return 429, {"error": "Too many tries. Wait a few minutes.", "users": []}
    if not _check_token(headers): return 401, {"error": "Please sign in again.", "users": []}
    q = re.sub(r"[\x00-\x1f]", "", _qs1(qs, "q")).strip().lstrip("@").strip().lower()[:64]
    try: lim = int(_qs1(qs, "limit") or 20)
    except ValueError: lim = 20
    lim = max(1, min(SEARCH_MAX, lim))
    qc = _COLLAPSE.sub("", q)
    if not qc: return 200, {"users": []}
    out = []
    for u, dn, ib, dh, av in _db().execute("SELECT username, display_name, inbox_code, dh_pub, avatar FROM comms_vaults").fetchall():
        dn = dn or ""; dl = dn.lower(); dc = _COLLAPSE.sub("", dl); uc = _COLLAPSE.sub("", u)
        if q == u or q == dl or qc == uc or qc == dc: rank = 0
        elif u.startswith(q) or dl.startswith(q) or uc.startswith(qc) or dc.startswith(qc) or any(w.startswith(q) for w in re.split(r"[\s_.\-]+", dl) if w): rank = 1
        elif q in u or q in dl or qc in uc or qc in dc: rank = 2
        else: continue
        out.append((rank, 0 if (ib and dh) else 1, u, {"username": u, "display_name": dn, "ready": bool(ib and dh), "avatar": av or ""}))
    out.sort(key=lambda t: t[:3])
    return 200, {"users": [t[3] for t in out[:lim]]}


def handle_get(path, qs, headers=None):
    p = (path or "").rstrip("/")
    if p == "/comms/auth/check":
        code, body = check(qs, ip=_hdr_ip(headers)); return code, body, "application/json", dict(NO_STORE)
    if p == "/comms/auth/lookup":
        code, body = lookup(qs, headers, ip=_hdr_ip(headers)); return code, body, "application/json", dict(NO_STORE)
    if p == "/comms/auth/status":
        code, body = status(); return code, body, "application/json", dict(NO_STORE)
    if p == "/comms/auth/search":
        code, body = search(qs, headers, ip=_hdr_ip(headers)); return code, body, "application/json", dict(NO_STORE)
    return 404, {"error": "not found"}, "application/json", dict(NO_STORE)


def handle_post(path, data, headers=None, ip=None):
    p = (path or "").rstrip("/"); ip = ip or _hdr_ip(headers)
    fn = {"/comms/auth/register": lambda: register(data, ip=ip), "/comms/auth/login": lambda: login(data, ip=ip),
          "/comms/auth/password": lambda: change_password(data, headers, ip=ip), "/comms/auth/vault": lambda: put_vault(data, headers, ip=ip),
          "/comms/auth/directory": lambda: publish_directory(data, headers, ip=ip),
          "/comms/auth/delete": lambda: delete_account(data, headers, ip=ip)}.get(p)
    if not fn: return 404, {"error": "not found"}, "application/json", dict(NO_STORE)
    code, body = fn(); return code, body, "application/json", dict(NO_STORE)


def handle_put(path, data, headers=None, ip=None):
    if (path or "").rstrip("/") != "/comms/auth/vault": return 404, {"error": "not found"}, "application/json", dict(NO_STORE)
    code, body = put_vault(data, headers, ip=ip or _hdr_ip(headers)); return code, body, "application/json", dict(NO_STORE)


def _hdr_ip(headers):
    h = headers or {}
    return h.get("cf-connecting-ip") or (h.get("x-forwarded-for") or "").split(",")[0].strip() or None


def _reset():   # tests
    global _conn, _conn_path
    with _lock:
        _hits.clear(); ARCHIVE.clear(); ARCHIVE["state"] = "not_run"
        if _conn is not None:
            try: _conn.close()
            except Exception: pass
        _conn = _conn_path = None
