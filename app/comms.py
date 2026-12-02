""" /comms — coming-soon lander for the Comms product (pt2031u, pt2040u).

Full-viewport black hero (100svh minus the header, edge to edge, no inner box).
Copy is only "Coming soon" and "Comms", plus the standard site header and
(below the fold) the standard legal footer. No Follow band, tagline, form,
or other on-page text. Does not mention radio protocols or hardware vendors.
"""
import sitenav

CSS = """
/* Beat html.bna-pg body{background:var(--a-bg)} (#0B0D10) and the apple
   column (max-width: calc(var(--a-max) + 2*var(--a-gut))) so the lander
   is one full-bleed black hero, not a boxed panel on a grey page. */
html,html.bna-pg{background:#000!important}
html.bna-pg body.comms-page,body.comms-page{
  background:#000!important;color:#fff;margin:0;display:block;min-height:0;
  color-scheme:dark}
body.comms-page a.skip{position:absolute;left:-999px}
body.comms-page a.skip:focus{left:12px;top:8px;z-index:99;background:#111;color:#fff;padding:8px 12px}
html.bna-pg body.comms-page>main,
html.bna-pg body.comms-page>main#main,
html.bna-pg body.comms-page>main.comms-main,
html.bna-pg body.comms-page>main#main.comms-main,
body.comms-page>main.comms-main{
  max-width:none!important;width:100%!important;
  margin:0!important;padding:0!important;
  padding-left:env(safe-area-inset-left)!important;
  padding-right:env(safe-area-inset-right)!important;
  box-sizing:border-box;background:#000!important;
  min-height:calc(100svh - var(--bn-tbar-h,60px));
  display:flex;flex-direction:column;align-items:center;justify-content:center;
  position:relative}
.comms-in,html.bna-pg body.comms-page .comms-in{
  width:100%;max-width:none!important;margin:0;padding:0 20px;
  background:none!important;border:0!important;border-radius:0!important;
  box-shadow:none!important;text-align:center;box-sizing:border-box}
.comms-k,html.bna-pg body.comms-page .comms-k{
  margin:0 0 clamp(16px,2vw,28px);
  font:600 clamp(11px,1.05vw,13px)/1 var(--bn-font-ui,Montserrat,Inter,system-ui,sans-serif)!important;
  letter-spacing:.42em;text-transform:uppercase;
  color:rgba(242,242,244,.55)!important}
.comms-in h1,html.bna-pg body.comms-page .comms-in h1,html.bna-pg body.comms-page main h1{
  margin:0;
  font:700 clamp(64px,14vw,200px)/.86 var(--bn-font-ui,Montserrat,Inter,system-ui,sans-serif)!important;
  letter-spacing:-.045em;text-transform:uppercase;color:#fff!important;
  text-align:center}
/* Beat sitenav html body>#main {margin-left:var(--bn-col-m);width:auto} — edge to edge. */
html body.comms-page>main#main.comms-main{
  margin:0!important;margin-left:0!important;margin-right:0!important;
  width:100%!important;max-width:none!important;padding:0!important;
  padding-left:env(safe-area-inset-left)!important;
  padding-right:env(safe-area-inset-right)!important}
"""


def _page():
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        '<meta name="robots" content="index,follow">'
        + sitenav.head_html("comms")
        + '<link rel="stylesheet" href="/theme.css"><link rel="icon" href="/favicon.ico?v=b2" sizes="any">'
        f'<style>{CSS}</style></head>'
        '<body class="comms-page"><a class="skip" href="#main">Skip to content</a>'
        + sitenav.header_html("")
        + '<main class="comms-main" id="main">'
        '<div class="comms-in"><p class="comms-k">Coming soon</p>'
        '<h1>Comms</h1></div></main>'
        '<script src="/api/search/app.js" defer></script>'
        '</body></html>'
    )


# ---------------------------------------------------------------- /comms/lab (hidden v1.0 core test)
import os, re, json, time, base64, threading, collections

BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(BASE, "comms_static")
LAB_TYPES = {".css": "text/css", ".js": "application/javascript", ".json": "application/json",
             ".bin": "application/octet-stream", ".txt": "text/plain"}
_ASSET = re.compile(r"^(?:firmware/)?[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
NO_STORE = {"X-Robots-Tag": "noindex, nofollow"}   # send() already marks non-versioned responses no-store


ASSETS = "/comms/assets/"   # static assets + firmware live OUTSIDE /api/* so the per-IP /api rate limit and warm-up gate never touch them
LAB_JS = ("serial.js", "flasher.js", "relay.js", "app.js")
_inline_cache = {}

# Runs before the app bundle: any boot error lands on screen instead of freezing on the first status line.
BOOT_GUARD = r'''(function(){"use strict";
var shown=0;function say(m){try{var s=document.getElementById("cl_status"),l=document.getElementById("cl_log"),p=document.getElementById("cl_plug");
if(s&&!window.BNBooted)s.textContent="Comms hit a problem while starting.";if(l)l.textContent=String(m||"Unknown error").slice(0,400);
if(p&&window.BNSerialOK&&!window.BNBooted)p.hidden=false;}catch(e){}}
window.BNBootFail=function(m){if(shown++<5)say(m);};
window.addEventListener("error",function(e){var f=(e&&e.filename)||"";if(f&&f.indexOf("/comms/")<0)return;
window.BNBootFail("Error: "+((e&&e.message)||"script error"));});
window.addEventListener("unhandledrejection",function(e){var r=e&&e.reason;window.BNBootFail("Error: "+((r&&r.message)||r||"unhandled rejection"));});
setTimeout(function(){var s=document.getElementById("cl_status");if(!window.BNBooted&&s&&/Checking this browser/.test(s.textContent)){
s.textContent=window.BNSerialOK?"Plug in your BLACKOUT.NETWORK device.":"Chat live on the online relay.";
var p=document.getElementById("cl_plug");if(p&&window.BNSerialOK)p.hidden=false;window.BNBootFail("Startup took too long; reload the page if a button does nothing.");}},4000);
})();'''


def _read_static(name):
    f = os.path.join(STATIC, name)
    mt = os.path.getmtime(f)
    c = _inline_cache.get(name)
    if not c or c[0] != mt:
        with open(f, encoding="utf-8") as fh:
            txt = fh.read()
        _inline_cache[name] = c = (mt, txt)
    return c[1]


def _inline_js():
    parts = [BOOT_GUARD]
    for n in LAB_JS:
        parts.append("/* " + n + " */\ntry{\n" + _read_static(n) + "\n}catch(e){window.BNBootFail&&window.BNBootFail('" + n + ": '+(e&&e.message||e));}")
    js = "\n".join(parts).replace("</", "<\\/")
    return "<script>" + js + "</script>"


def _inline_css():
    return "<style>" + _read_static("app.css").replace("</", "<\\/") + "</style>"


def _lab_page():
    return (
        '<!DOCTYPE html><html lang="en" data-theme="dark" data-bn-nomenu><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        '<meta name="robots" content="noindex, nofollow">'
        '<title>Comms Lab | BLACKOUT.NETWORK</title>'
        '<meta name="theme-color" content="#000000"><meta name="color-scheme" content="dark">'
        + _inline_css() +
        '</head><body class="cl-body">'
        '<div class="cl-app" id="cl_app" data-view="boot">'
        '<header class="cl-top"><a class="cl-brand" href="/">BLACKOUT.NETWORK</a><span class="cl-tag">Comms Lab v1.0</span></header>'
        # connect view
        '<section class="cl-view cl-connect" id="cl_connect" aria-live="polite">'
        '<div class="cl-hero"><p class="cl-k">BLACKOUT.NETWORK</p><h1>Comms</h1>'
        '<p class="cl-status" id="cl_status">Checking this browser…</p>'
        '<div class="cl-bar" id="cl_bar" hidden><div class="cl-bar-fill" id="cl_bar_fill"></div></div>'
        '<div class="cl-actions">'
        '<button class="cl-btn cl-pri" id="cl_plug" type="button" hidden>Plug In &amp; Connect Device</button>'
        '<button class="cl-btn cl-sec" id="cl_relay" type="button">Open Comms (Online Relay)</button>'
        '</div>'
        '<p class="cl-note" id="cl_note">Plug in your device over USB. Chrome asks once to confirm the port—after that it’s automatic.</p>'
        '<p class="cl-log" id="cl_log"></p>'
        '</div></section>'
        # messaging view
        '<section class="cl-view cl-msg" id="cl_msg" hidden>'
        '<div class="cl-mbar">'
        '<button class="cl-name" id="cl_name" type="button" title="Rename this device">Comms</button>'
        '<span class="cl-pill cl-mode" id="cl_mode"><i class="cl-dot"></i><span id="cl_mode_t">ONLINE RELAY</span></span>'
        '<span class="cl-pill cl-radio" id="cl_radio" hidden><i class="cl-dot"></i><span id="cl_radio_t">RADIO READY · 915 MHz</span></span>'
        '<span class="cl-pill cl-fw" id="cl_fw" hidden>v1.0.0</span>'
        '<span class="cl-sp"></span>'
        '<button class="cl-btn cl-sec cl-sm" id="cl_room" type="button" title="Change channel">Channel</button>'
        '<button class="cl-btn cl-sec cl-sm" id="cl_disc" type="button">Disconnect</button>'
        '</div>'
        '<p class="cl-chan" id="cl_chan"></p>'
        '<ol class="cl-feed" id="cl_feed" aria-live="polite"></ol>'
        '<form class="cl-comp" id="cl_comp" autocomplete="off">'
        '<input class="cl-in" id="cl_in" type="text" maxlength="180" placeholder="Message" enterkeyhint="send" aria-label="Message">'
        '<button class="cl-btn cl-pri cl-send" id="cl_send" type="submit">Send</button>'
        '</form></section>'
        '</div>'
        + _inline_js() +
        '</body></html>'
    )


def _asset(name):
    if not _ASSET.match(name or "") or ".." in name:
        return 404, {"error": "not found"}
    ext = os.path.splitext(name)[1].lower()
    if ext not in LAB_TYPES:
        return 404, {"error": "not found"}
    f = os.path.join(STATIC, name)
    if os.path.isfile(f):
        with open(f, "rb") as fh:
            data = fh.read()
    elif ext == ".bin" and os.path.isfile(f + ".b64"):   # text-safe master, same convention as static/og/*.jpg.b64
        with open(f + ".b64", "r", encoding="ascii") as fh:
            data = base64.b64decode(fh.read())
    else:
        return 404, {"error": "not found"}
    if ext in (".bin", ".json") or name.startswith("firmware/"):
        return 200, data, LAB_TYPES[ext], dict(NO_STORE)
    return 200, data, LAB_TYPES[ext]


# ---------------------------------------------------------------- blind relay (in memory only)
# The server only ever sees sealed AES-GCM envelopes: a hashed room id, a random sender id, an IV and ciphertext.
# Nothing is written to disk; a restart or deploy clears every room.
RELAY_MAX_PER_ROOM = 100
RELAY_MAX_ROOMS = 5000
RELAY_ROOM_TTL = 6 * 3600
RELAY_SEND_PER_MIN = 30
RELAY_POLL_PER_MIN = 240
RELAY_MAX_CT = 2048
_ROOM_RE = re.compile(r"^[a-f0-9]{16,64}$")
_SENDER_RE = re.compile(r"^[A-Za-z0-9_-]{4,40}$")
_B64_RE = re.compile(r"^[A-Za-z0-9+/=_-]+$")
_EPOCH = format(int(time.time() * 1000), "x")
_lock = threading.Lock()
_rooms = collections.OrderedDict()   # room -> {"seq": int, "items": deque, "t": last activity}
_hits = {}                           # (kind, ip) -> deque of timestamps


def _limited(kind, ip, per_min):
    now = time.time()
    key = (kind, ip or "?")
    with _lock:
        q = _hits.get(key)
        if q is None:
            if len(_hits) > 20000: _hits.clear()
            q = _hits[key] = collections.deque()
        while q and now - q[0] > 60: q.popleft()
        if len(q) >= per_min: return True
        q.append(now)
    return False


def _prune(now):
    for r in [r for r, v in _rooms.items() if now - v["t"] > RELAY_ROOM_TTL]:
        _rooms.pop(r, None)
    while len(_rooms) > RELAY_MAX_ROOMS:
        _rooms.popitem(last=False)


def relay_send(d, ip=None):
    if not isinstance(d, dict): return 400, {"error": "bad request"}
    room, sid, iv, ct = (str(d.get(k) or "") for k in ("room", "sender_id", "iv", "ct"))
    if not _ROOM_RE.match(room): return 400, {"error": "bad room"}
    if not _SENDER_RE.match(sid): return 400, {"error": "bad sender_id"}
    if not (8 <= len(iv) <= 32 and _B64_RE.match(iv)): return 400, {"error": "bad iv"}
    if not (16 <= len(ct) <= RELAY_MAX_CT and _B64_RE.match(ct)): return 400, {"error": "bad ct"}
    if _limited("send", ip, RELAY_SEND_PER_MIN): return 429, {"error": "slow down", "retry_after_s": 10}
    now = time.time(); ts = int(now * 1000)
    with _lock:
        r = _rooms.get(room)
        if r is None:
            r = _rooms[room] = {"seq": 0, "items": collections.deque(maxlen=RELAY_MAX_PER_ROOM), "t": now}
        r["seq"] += 1; r["t"] = now
        r["items"].append({"id": r["seq"], "ts": ts, "sender_id": sid, "iv": iv, "ct": ct})
        _rooms.move_to_end(room)
        _prune(now)
        seq = r["seq"]
    return 200, {"id": seq, "ts": ts, "epoch": _EPOCH}


def relay_poll(qs, ip=None):
    g = lambda k: ((qs or {}).get(k) or [""])[0] if isinstance((qs or {}).get(k), list) else str((qs or {}).get(k) or "")
    room = g("room")
    if not _ROOM_RE.match(room): return 400, {"error": "bad room"}
    try: after = max(0, int(g("after") or 0))
    except ValueError: after = 0
    if ip and _limited("poll", ip, RELAY_POLL_PER_MIN): return 429, {"error": "slow down", "retry_after_s": 5}
    with _lock:
        r = _rooms.get(room)
        if r is None: return 200, {"events": [], "last_id": 0, "epoch": _EPOCH}
        last = r["seq"]
        if after > last: after = 0   # server restarted: replay what we have
        ev = [dict(x) for x in r["items"] if x["id"] > after]
    return 200, {"events": ev, "last_id": last, "epoch": _EPOCH}


def _reset_relay():   # tests
    with _lock:
        _rooms.clear(); _hits.clear()


def handle_get(path, qs, headers=None):
    p = (path or "").rstrip("/") or "/"
    if p == "/comms":
        return 200, _page(), "text/html"
    if p == "/comms/lab":
        return 200, _lab_page(), "text/html", dict(NO_STORE)
    if p in ("/api/comms/relay/poll", "/comms/relay/poll"):
        h = headers or {}
        ip = h.get("cf-connecting-ip") or (h.get("x-forwarded-for") or "").split(",")[0].strip() or None
        code, body = relay_poll(qs, ip=ip)
        return code, body, "application/json", dict(NO_STORE)
    if p.startswith(ASSETS):
        return _asset(p[len(ASSETS):])
    if p.startswith("/api/comms/"):   # legacy alias (v1.0 first push)
        return _asset(p[len("/api/comms/"):])
    return 404, "Not found", "text/plain"


def handle_post(path, data, ip=None):
    p = (path or "").rstrip("/")
    if p in ("/api/comms/relay/send", "/comms/relay/send"):
        code, body = relay_send(data, ip=ip)
        return code, body, "application/json", dict(NO_STORE)
    return 404, {"error": "not found"}
