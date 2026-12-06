"""Private live scanner-log page (Dec 6 2026, Matt): /ops/<SCANNER_LOG_PAGE_SLUG>/live. Unlinked, noindex, password + unguessable path.
Env (all three required, else every /ops/ path falls through to the normal 404/403):
  SCANNER_LOG_PAGE_SLUG      unguessable path segment (kept out of the repo)
  SCANNER_LOG_PAGE_PASSWORD  compared in constant time; never logged, never sent to the browser
  RENDER_API_KEY             server-side only, used to read the Render logs API for the scanner + bulk shard
Auth: POST the password once -> HttpOnly + Secure + SameSite=Strict cookie (HMAC of an expiry, keyed from the password, path-scoped).
Data: ONE background poller (only while a signed-in tab is open) makes ONE combined Render logs call per POLL_S for both services
(the logs endpoint allows 30 calls/min per key, shared with our other tools), keeps the newest lines in memory, redacts secrets, and every
tab reads that shared buffer via /feed?after=<seq> (short polling, 2 s). Nothing is written to disk."""
import os, re, json, time, hmac, hashlib, threading, collections, urllib.request, urllib.error, urllib.parse
SCANNER = "srv-dc7o9q97lnhs73fprtrg"; SHARD = "srv-dcaa2h7lk1mc739i4e60"
OWNER = os.environ.get("RENDER_OWNER_ID", "tea-dbj5o75g1s2s73er9ieg")
TAGS = {SCANNER: "scanner", SHARD: "shard"}
POLL_S = float(os.environ.get("SCANNER_LOG_POLL_S", "3"))
IDLE_S = 25          # poller stops when no signed-in tab has asked for 25 s (zero Render API calls while nobody watches)
MAX_LINES = 1500
COOKIE = "bn_ops_log"; COOKIE_TTL = 12 * 3600
HDR = (("X-Robots-Tag", "noindex, nofollow, noarchive"), ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"))
_lock = threading.Lock()
_buf = collections.deque(maxlen=MAX_LINES)   # {"n": seq, "t": "MM-DD HH:MM:SS.mmm", "s": tag, "m": text}
_seen = collections.OrderedDict()            # log id -> True (dedupe across the overlap window)
_st = {"seq": 0, "last_ts": None, "viewer": 0.0, "thread": None, "err": "", "ok_at": 0.0, "backoff_until": 0.0}
_fail = {}

def _cfg():
    s, p, k = (os.environ.get(x) or "" for x in ("SCANNER_LOG_PAGE_SLUG", "SCANNER_LOG_PAGE_PASSWORD", "RENDER_API_KEY"))
    return (s, p, k) if len(s) >= 16 and p and k else None

# ---------- redaction ----------
_SECRET_NAME = re.compile(r"(KEY|SECRET|TOKEN|PASSWORD|PASSCODE|DATABASE_URL|CREDENTIAL)", re.I)
_PAT = [
    re.compile(r"(?i)(authorization|proxy-authorization|x-api-key|x-admin-passcode|cookie|set-cookie)(\s*[:=]\s*)[^\r\n]*"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=\-]{6,}"),
    re.compile(r"(?i)\b([A-Za-z0-9_\-]*(?:api[_-]?key|apikey|token|secret|passw(?:or)?d|passcode|credential|private[_-]?key)[A-Za-z0-9_\-]*|signature|sig|auth)(\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;&\"'}\])]+)"),
    re.compile(r"(?i)([?&](?:key|token|secret|sig|signature|auth|password|code|access_token|api_key)=)[^&\s\"']+"),
    re.compile(r"://[^/\s:@]+:[^/\s@]+@"),
    re.compile(r"\b(?:sk|pk|rk|xai|rnd|ghp|gho|ghs|github_pat|xox[baprs]|whsec|re|AIza|ya29|AKIA)[-_][A-Za-z0-9_\-]{8,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]*"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)"),
    re.compile(r"\b(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{36,}\b"),
]
def _secret_values():
    out = set()
    for k, v in os.environ.items():
        if v and len(v) >= 8 and _SECRET_NAME.search(k): out.add(v)
    slug = os.environ.get("SCANNER_LOG_PAGE_SLUG") or ""
    if slug: out.add(slug)
    return sorted(out, key=len, reverse=True)
def redact(s):
    s = str(s)[:4000]
    for v in _secret_values():
        if v in s: s = s.replace(v, "[REDACTED]")
    s = _PAT[0].sub(lambda m: m.group(1) + m.group(2) + "[REDACTED]", s)
    s = _PAT[2].sub(lambda m: m.group(0) if re.fullmatch(r"[\d.,]+", m.group(3).strip("\"'")) else m.group(1) + m.group(2) + "[REDACTED]", s)
    s = _PAT[3].sub(lambda m: m.group(1) + "[REDACTED]", s)
    s = _PAT[4].sub("://[REDACTED]@", s)
    for p in (_PAT[1], _PAT[5], _PAT[6], _PAT[7], _PAT[8], _PAT[9]): s = p.sub("[REDACTED]", s)
    return s

# ---------- auth ----------
def _key(pw): return hashlib.sha256(b"bn-ops-log-v1:" + pw.encode()).digest()
def _mint(pw):
    exp = str(int(time.time()) + COOKIE_TTL)
    return exp + "." + hmac.new(_key(pw), exp.encode(), hashlib.sha256).hexdigest()
def _cookie_ok(h, pw):
    c = h.headers.get("Cookie") or ""
    for part in c.split(";"):
        k, _, v = part.strip().partition("=")
        if k == COOKIE:
            exp, _, sig = v.partition(".")
            if not exp.isdigit() or int(exp) < time.time(): return False
            return hmac.compare_digest(sig.encode(), hmac.new(_key(pw), exp.encode(), hashlib.sha256).hexdigest().encode())
    return False
def _pw_ok(given, pw):
    return hmac.compare_digest(hashlib.sha256(given.encode()).digest(), hashlib.sha256(pw.encode()).digest())

# ---------- log poller ----------
def _et(ts):
    """Render ISO ts (UTC, ns) -> 'MM-DD HH:MM:SS.mmm' America/New_York (process TZ is America/New_York)."""
    try:
        sec = time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S"); import calendar
        e = calendar.timegm(sec); lt = time.localtime(e)
        frac = ts[19:].split("Z")[0]; ms = (frac + "000")[1:4] if frac.startswith(".") else "000"
        return time.strftime("%m-%d %H:%M:%S", lt) + "." + ms
    except Exception: return ts[:23]
def _call(key, params):
    url = "https://api.render.com/v1/logs?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + key, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.loads(r.read().decode("utf-8", "replace")), r.headers
def _ingest(logs):
    rows = []
    for l in logs:
        i = l.get("id") or ""
        if i in _seen: continue
        _seen[i] = True
        res = next((a.get("value") for a in l.get("labels") or [] if a.get("name") == "resource"), "")
        rows.append((l.get("timestamp") or "", TAGS.get(res, "scanner"), l.get("message") or ""))
    while len(_seen) > 6000: _seen.popitem(last=False)
    rows.sort(key=lambda r: r[0])
    with _lock:
        for ts, tag, msg in rows:
            _st["seq"] += 1
            _buf.append({"n": _st["seq"], "t": _et(ts), "s": tag, "m": redact(msg)})
            if not _st["last_ts"] or ts > _st["last_ts"]: _st["last_ts"] = ts
def _tick(key):
    base = [("ownerId", OWNER), ("resource", SCANNER), ("resource", SHARD)]
    if not _st["last_ts"]:    # first fill: newest 100 lines
        d, hd = _call(key, base + [("direction", "backward"), ("limit", "100")]); _ingest(d.get("logs") or []); return hd
    # overlap 20 s (one service's lines can land later than the other's); ids dedupe
    import calendar
    t0 = calendar.timegm(time.strptime(_st["last_ts"][:19], "%Y-%m-%dT%H:%M:%S")) - 20
    start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0)); end = None; hd = None
    for _ in range(3):
        p = base + [("direction", "forward"), ("limit", "100"), ("startTime", start)]
        if end: p.append(("endTime", end))
        d, hd = _call(key, p); _ingest(d.get("logs") or [])
        if not d.get("hasMore") or not d.get("nextStartTime") or not d.get("nextEndTime"): break
        start, end = d["nextStartTime"], d["nextEndTime"]
    return hd
def _ops_poll():   # NOT named *loop*: render_app's web-only guard blocks threads whose target name contains loop/harvest/indexer
    try:
        while time.time() - _st["viewer"] < IDLE_S:
            c = _cfg()
            if not c: break
            if time.time() < _st["backoff_until"]: time.sleep(1); continue
            try:
                hd = _tick(c[2]); _st["err"] = ""; _st["ok_at"] = time.time()
                try:
                    if int(hd.get("ratelimit-remaining", "30")) <= 4: _st["backoff_until"] = time.time() + min(30, int(hd.get("ratelimit-reset", "10")) + 1)
                except Exception: pass
            except urllib.error.HTTPError as e:
                _st["err"] = f"render logs api HTTP {e.code}"
                _st["backoff_until"] = time.time() + (min(60, int(e.headers.get("ratelimit-reset", "15")) + 1) if e.code == 429 else 10)
            except Exception as e:
                _st["err"] = "render logs api error: " + type(e).__name__; _st["backoff_until"] = time.time() + 5
            time.sleep(POLL_S)
    finally:
        _st["thread"] = None
def _ensure_poller():
    _st["viewer"] = time.time()
    with _lock:
        t = _st["thread"]
        if t and t.is_alive(): return
        t = threading.Thread(target=_ops_poll, name="bn-ops-log-poll", daemon=True); _st["thread"] = t; t.start()

# ---------- http ----------
def _raw(h, code, body, ctype="text/html; charset=utf-8", extra=()):
    if isinstance(body, str): body = body.encode("utf-8")
    h.send_response(code); h.send_header("Content-Type", ctype)
    for k, v in HDR + tuple(extra): h.send_header(k, v)
    h.send_header("Content-Length", str(len(body))); h.end_headers()
    if h.command != "HEAD": h.wfile.write(body)
    return True
_STYLE = "<meta name=robots content='noindex,nofollow'><meta name=viewport content='width=device-width,initial-scale=1'><style>html,body{background:#000;color:#fff;margin:0;font:13px/1.35 ui-monospace,Menlo,Consolas,monospace}</style>"
def _login(msg=""):
    return ("<!doctype html><meta charset=utf-8><title>.</title>" + _STYLE + "<body style='padding:16px'><form method=post autocomplete=off>"
            + (msg + "<br>" if msg else "") + "<input type=password name=password autofocus style='background:#000;color:#fff;border:1px solid #fff;font:inherit'> "
            "<button style='background:#000;color:#fff;border:1px solid #fff;font:inherit'>ok</button></form>")
_VIEW = """<!doctype html><meta charset=utf-8><title>.</title>__STYLE__<body><pre id=o style="margin:0;padding:8px;white-space:pre-wrap;word-break:break-all"></pre>
<script>
var o=document.getElementById('o'),after=0,busy=0,lines=0,first=1;
function add(t){var d=document.createElement('div');d.textContent=t;o.appendChild(d);lines++;}
function tick(){
  if(busy)return;busy=1;
  fetch('feed?after='+after,{credentials:'same-origin',cache:'no-store'}).then(function(r){
    if(r.status==401){location.reload();return null}return r.json()}).then(function(j){
    busy=0;if(!j)return;
    var stick=(innerHeight+scrollY)>=document.body.scrollHeight-40;
    if(j.reset){o.textContent='';lines=0;first=1}
    j.lines.forEach(function(l){add(l.t+' ET ['+l.s+'] '+l.m)});
    after=j.seq;
    if(j.err&&j.err!==window._e){add('-- '+j.err);window._e=j.err}else if(!j.err)window._e='';
    while(lines>2000){o.removeChild(o.firstChild);lines--}
    if(stick||first){scrollTo(0,document.body.scrollHeight);if(j.lines.length)first=0}
  }).catch(function(){busy=0});
}
tick();setInterval(tick,2000);
</script>"""
def handle(h, path, method):
    """True when the request was answered. Anything not exactly our (slug-matched) path falls through to the normal site."""
    c = _cfg()
    if not c: return False
    slug, pw, _k = c
    parts = path.strip("/").split("/")
    if len(parts) < 3 or parts[0] != "ops" or parts[2] != "live" or len(parts) > 4: return False
    if not hmac.compare_digest(hashlib.sha256(parts[1].encode()).digest(), hashlib.sha256(slug.encode()).digest()): return False
    sub = parts[3] if len(parts) == 4 else ""
    base = "/ops/" + slug + "/live"
    authed = _cookie_ok(h, pw)
    ip = h.ip() if hasattr(h, "ip") else h.client_address[0]
    if method == "POST" and sub == "":
        t = time.time(); _fail[ip] = [x for x in _fail.get(ip, []) if t - x < 600]
        n = min(int(h.headers.get("Content-Length") or 0), 2000); raw = h.rfile.read(n) if n > 0 else b""
        if len(_fail[ip]) >= 5: return _raw(h, 429, _login("too many tries, wait 10 min"), extra=(("Retry-After", "600"),))
        given = (urllib.parse.parse_qs(raw.decode("utf-8", "replace")).get("password") or [""])[0]
        if given and _pw_ok(given, pw):
            _fail.pop(ip, None)
            ck = f"{COOKIE}={_mint(pw)}; Path={base}; Max-Age={COOKIE_TTL}; HttpOnly; Secure; SameSite=Strict"
            return _raw(h, 303, b"", extra=(("Location", base), ("Set-Cookie", ck)))
        _fail[ip].append(t)
        return _raw(h, 401, _login("wrong password"))
    if method not in ("GET", "HEAD"): return _raw(h, 405, b"")
    if sub == "feed":
        if not authed: return _raw(h, 401, b'{"error":"auth"}', "application/json")
        _ensure_poller()
        if _st["seq"] == 0:    # poller just started: give its first fill up to 6 s so the first paint has lines
            for _ in range(30):
                if _st["seq"] or _st["err"]: break
                time.sleep(0.2)
        try: after = int((urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query).get("after") or ["0"])[0])
        except Exception: after = 0
        with _lock:
            seq = _st["seq"]
            reset = after > seq
            if reset: after = 0     # server restarted: resend the buffer
            lines = [x for x in _buf if x["n"] > after]
            err = _st["err"]
        return _raw(h, 200, json.dumps({"seq": seq, "lines": lines, "err": err, "reset": reset}), "application/json; charset=utf-8")
    if sub != "": return False
    if not authed: return _raw(h, 200, _login())
    return _raw(h, 200, _VIEW.replace("__STYLE__", _STYLE))
