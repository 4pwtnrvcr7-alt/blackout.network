"""Comms Lab accounts: Username + Password sign-in with a zero-knowledge encrypted vault (task CD-5, Dec 2 2026).

The browser derives two independent keys from the password with PBKDF2-SHA-256 (150,000 rounds): an `auth` key (sent as a 64-hex string)
and a `vault` key (AES-GCM-256, never leaves the device). The server only ever sees `auth_hash`, which it re-hashes with a per-user random
salt (scrypt) and compares in constant time, plus an opaque AES-GCM ciphertext. No email, no phone, no plaintext, no password.

Storage: a dedicated SQLite file (WAL, chmod 600), NEVER blackout.db:
  BN_COMMS_VAULT_DB  explicit path (tests / local dev)
  <BN_PERSIST_DIR or /var/data>/comms/comms_vaults.db   when that Render disk is a real mount (survives deploys)
  <BN_STATE_DIR or tmp>/comms_vaults.db                  otherwise (EPHEMERAL on Render without a disk; clients self-heal, see app.js)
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
LIM_IP = 20                   # register / login / password per IP per 5 min
LIM_CHECK = 60                # username availability checks per IP per 5 min
LIM_VAULT = 90                # vault uploads per IP per 5 min
LIM_FAIL_USER = 10            # failed logins per username per 5 min
NO_STORE = {"X-Robots-Tag": "noindex, nofollow"}
GENERIC = "Incorrect username or password."

_lock = threading.RLock()
_hits = collections.defaultdict(list)     # (kind, key) -> [timestamps]
_conn = None
_conn_path = None
_secret = None


def db_path():
    f = os.environ.get("BN_COMMS_VAULT_DB")
    if f: return f
    d = os.environ.get("BN_PERSIST_DIR") or "/var/data"
    try:
        if os.path.ismount(d) and os.access(d, os.W_OK): return os.path.join(d, "comms", "comms_vaults.db")
    except Exception: pass
    return os.path.join(os.environ.get("BN_STATE_DIR") or os.path.join(tempfile.gettempdir(), "bn_state"), "comms_vaults.db")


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
        c = sqlite3.connect(p, check_same_thread=False, timeout=10, isolation_level=None)
        try: c.execute("PRAGMA journal_mode=WAL")
        except Exception: pass
        c.execute("PRAGMA synchronous=FULL")
        c.execute("CREATE TABLE IF NOT EXISTS comms_vaults (username TEXT PRIMARY KEY, salt BLOB NOT NULL, verifier BLOB NOT NULL, epoch INTEGER NOT NULL DEFAULT 1,"
                  " vault_iv TEXT NOT NULL, vault_ct TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL)")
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


def _limited(kind, key, limit, count=True):
    now = time.time()
    with _lock:
        L = [t for t in _hits[(kind, key)] if now - t < WINDOW]
        over = len(L) >= limit
        if count and not over: L.append(now)
        _hits[(kind, key)] = L
        if len(_hits) > 20000:
            for k in [k for k, v in _hits.items() if not v or now - v[-1] > WINDOW][:10000]: _hits.pop(k, None)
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
    u = (u or "").strip()
    if _limited("chk", _ip(ip), LIM_CHECK): return 429, {"error": "Too many tries. Wait a few minutes."}
    if not USER_RE.match(u): return 400, {"error": "Use 2 to 20 lowercase letters, numbers, dots, dashes or underscores.", "available": False}
    row = _db().execute("SELECT 1 FROM comms_vaults WHERE username=?", (u,)).fetchone()
    return 200, {"available": row is None}


def register(d, ip=None):
    if not isinstance(d, dict): return 400, {"error": "Invalid request."}
    if _limited("reg", _ip(ip), LIM_IP): return 429, {"error": "Too many tries. Wait a few minutes."}
    u, ah = d.get("username"), d.get("auth_hash")
    if not (isinstance(u, str) and USER_RE.match(u) and isinstance(ah, str) and HEX64.match(ah)): return 400, {"error": "Invalid username or password."}
    bad = _vault_ok(d)
    if bad: return bad[0], {"error": bad[1]}
    salt = secrets.token_bytes(16); ver = _scrypt(ah, salt); now = time.time(); c = _db()
    try:
        with _lock:
            c.execute("INSERT INTO comms_vaults(username,salt,verifier,epoch,vault_iv,vault_ct,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                      (u, salt, ver, 1, d["vault_iv"], d["vault_ct"], now, now))
    except sqlite3.IntegrityError:
        return 409, {"error": "That username is taken."}
    return 200, {"ok": True, "token": _token(u, 1), "updated_at": now}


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


def handle_get(path, qs, headers=None):
    p = (path or "").rstrip("/")
    if p == "/comms/auth/check":
        code, body = check(qs, ip=_hdr_ip(headers)); return code, body, "application/json", dict(NO_STORE)
    return 404, {"error": "not found"}, "application/json", dict(NO_STORE)


def handle_post(path, data, headers=None, ip=None):
    p = (path or "").rstrip("/"); ip = ip or _hdr_ip(headers)
    fn = {"/comms/auth/register": lambda: register(data, ip=ip), "/comms/auth/login": lambda: login(data, ip=ip),
          "/comms/auth/password": lambda: change_password(data, headers, ip=ip), "/comms/auth/vault": lambda: put_vault(data, headers, ip=ip)}.get(p)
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
        _hits.clear()
        if _conn is not None:
            try: _conn.close()
            except Exception: pass
        _conn = _conn_path = None
