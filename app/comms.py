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
LAB_JS = ("qr.js", "serial.js", "flasher.js", "relay.js", "app.js")
_inline_cache = {}

# Runs before the app bundle: any boot error lands on screen instead of freezing the page.
BOOT_GUARD = r"""(function(){"use strict";
var shown=0;function say(m){try{var b=document.getElementById("cl_banner"),t=document.getElementById("cl_banner_t"),l=document.getElementById("cl_log");
if(!window.BNBooted){if(t)t.textContent="Messages hit a problem while starting.";if(b)b.hidden=false;}if(l)l.textContent=String(m||"Unknown error").slice(0,400);}catch(e){}}
window.BNBootFail=function(m){if(shown++<5)say(m);};
window.addEventListener("error",function(e){var f=(e&&e.filename)||"";if(f&&f.indexOf("/comms/")<0)return;
window.BNBootFail("Error: "+((e&&e.message)||"script error"));});
window.addEventListener("unhandledrejection",function(e){var r=e&&e.reason;window.BNBootFail("Error: "+((r&&r.message)||r||"unhandled rejection"));});
setTimeout(function(){if(!window.BNBooted)window.BNBootFail("Startup took too long; reload the page if a button does nothing.");},4000);
})();"""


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


_SVG = {
    "gear": '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2.2" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="8" cy="17" r="2.2" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>',
    "compose": '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M11 4H7a3 3 0 0 0-3 3v10a3 3 0 0 0 3 3h10a3 3 0 0 0 3-3v-4"/><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M17.5 3.5l3 3L12 15l-4 1 1-4z"/></svg>',
    "search": '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><circle cx="11" cy="11" r="6.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M16 16l4.5 4.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
    "back": '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M15 5l-7 7 7 7" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "info": '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M12 11v5.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><circle cx="12" cy="7.8" r="1.2" fill="currentColor"/></svg>',
    "up": '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M12 19V6M6 11.5L12 5.5l6 6" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "close": '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg>',
}


def _lab_page():
    S = _SVG
    return (
        '<!DOCTYPE html><html lang="en" data-theme="dark" data-bn-nomenu><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        '<meta name="robots" content="noindex, nofollow">'
        '<title>Messages | BLACKOUT.NETWORK</title>'
        '<meta name="theme-color" content="#000000"><meta name="color-scheme" content="dark">'
        + _inline_css() +
        '</head><body class="cl-body">'
        '<div class="cl-app" id="cl_app" data-pane="list">'
        # ---- sidebar (conversations)
        '<aside class="cl-side" id="cl_side" aria-label="Messages">'
        '<div class="cl-tool">'
        '<button class="cl-ic" id="cl_set" type="button" aria-label="Settings" title="Settings">' + S["gear"] + '<i class="cl-dotb" id="cl_set_dot" hidden></i></button>'
        '<div class="cl-ttl"><span class="cl-eyebrow">BLACKOUT.NETWORK</span><h1>Messages</h1></div>'
        '<button class="cl-ic" id="cl_new" type="button" aria-label="New Message" title="New Message">' + S["compose"] + '</button>'
        '</div>'
        '<div class="cl-search">' + S["search"] + '<input id="cl_q" type="search" placeholder="Search" aria-label="Search" autocomplete="off" autocapitalize="off" spellcheck="false"></div>'
        '<div class="cl-pins" id="cl_pins" hidden></div>'
        '<ul class="cl-list" id="cl_list"></ul>'
        '<p class="cl-empty" id="cl_empty" hidden></p>'
        '</aside>'
        # ---- thread
        '<main class="cl-thread" id="cl_thread">'
        '<header class="cl-thead" id="cl_thead">'
        '<button class="cl-ic cl-back" id="cl_back" type="button" aria-label="Messages" title="Messages">' + S["back"] + '</button>'
        '<div class="cl-tc"><span class="cl-av cl-av-t" id="cl_tav" aria-hidden="true"></span>'
        '<div class="cl-tt"><span class="cl-to">To:</span><b class="cl-tn" id="cl_tname"></b><span class="cl-stat" id="cl_tstat"></span></div></div>'
        '<button class="cl-ic" id="cl_info" type="button" aria-label="Details" title="Details">' + S["info"] + '</button>'
        '</header>'
        '<header class="cl-thead cl-tonew" id="cl_tonew" hidden>'
        '<button class="cl-ic cl-back" id="cl_to_back" type="button" aria-label="Messages" title="Messages">' + S["back"] + '</button>'
        '<label class="cl-to" for="cl_to">To:</label>'
        '<input class="cl-toin" id="cl_to" type="text" placeholder="Name or invite code" aria-label="To" autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="120">'
        '<button class="cl-btn cl-pri cl-sm" id="cl_to_go" type="button">Start</button>'
        '<button class="cl-ic" id="cl_to_x" type="button" aria-label="Cancel" title="Cancel">' + S["close"] + '</button>'
        '</header>'
        '<p class="cl-toerr" id="cl_toerr" hidden></p>'
        '<ol class="cl-feed" id="cl_feed" aria-live="polite"></ol>'
        '<form class="cl-comp" id="cl_comp" autocomplete="off">'
        '<textarea class="cl-in" id="cl_in" rows="1" maxlength="180" placeholder="Message" enterkeyhint="send" aria-label="Message"></textarea>'
        '<button class="cl-send" id="cl_send" type="submit" aria-label="Send" title="Send">' + S["up"] + '</button>'
        '</form>'
        '</main>'
        # ---- banner (device setup progress)
        '<div class="cl-banner" id="cl_banner" hidden role="status"><span class="cl-banner-t" id="cl_banner_t"></span>'
        '<div class="cl-bar" id="cl_bar" hidden><div class="cl-bar-fill" id="cl_bar_fill"></div></div>'
        '<button class="cl-btn cl-sm" id="cl_banner_go" type="button">Details</button></div>'
        # ---- settings sheet
        '<div class="cl-bg" id="cl_sheet_set" hidden><section class="cl-sheet" role="dialog" aria-modal="true" aria-labelledby="cl_set_h">'
        '<header class="cl-sh"><h2 id="cl_set_h">Settings</h2><button class="cl-btn cl-pri cl-sm" id="cl_set_done" type="button">Done</button></header>'
        '<div class="cl-sb">'
        '<div class="cl-grp"><span class="cl-lbl">Profile</span>'
        '<div class="cl-prof"><button class="cl-av cl-av-lg cl-av-btn" id="cl_pav" type="button" aria-label="Change Photo" title="Change Photo"></button>'
        '<div class="cl-profb"><button class="cl-btn cl-sm" id="cl_pphoto" type="button">Change Photo</button><button class="cl-btn cl-sm" id="cl_pphoto_rm" type="button" hidden>Remove Photo</button></div></div>'
        '<input id="cl_pfile" type="file" accept="image/*" hidden>'
        '<label class="cl-lbl cl-lbl2" for="cl_name_in">Name</label><input class="cl-fld cl-fldw" id="cl_name_in" type="text" maxlength="20" autocomplete="off" autocapitalize="off" spellcheck="false">'
        '<label class="cl-lbl cl-lbl2" for="cl_nick_in">Nickname (optional)</label><input class="cl-fld cl-fldw" id="cl_nick_in" type="text" maxlength="24" autocomplete="off" spellcheck="false" placeholder="Nickname (optional)">'
        '<div class="cl-rowf cl-split cl-uidrow"><div class="cl-uidw"><span class="cl-k">Your unique ID</span><code class="cl-uid" id="cl_uid">\u2014</code></div><button class="cl-btn cl-sm" id="cl_uid_copy" type="button">Copy</button></div>'
        '<div class="cl-rowf cl-saverow"><button class="cl-btn cl-pri cl-sm" id="cl_prof_save" type="button">Save</button><span class="cl-note cl-note0" id="cl_prof_msg" role="status"></span></div></div>'
        '<div class="cl-grp"><span class="cl-lbl">Backup &amp; Restore</span>'
        '<p class="cl-note cl-note00">Your messages and photo live only on this device. Save a backup to keep them safe.</p>'
        '<div class="cl-bkb"><button class="cl-btn cl-wide" id="cl_bk_save" type="button">Save Backup</button><button class="cl-btn cl-wide" id="cl_bk_restore" type="button">Restore Backup</button></div>'
        '<div class="cl-bkp" id="cl_bk_panel" hidden><label class="cl-lbl cl-lbl2" id="cl_bk_lbl" for="cl_bk_pw">Pick a passcode to lock your backup</label>'
        '<input class="cl-fld cl-fldw" id="cl_bk_pw" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="Passcode" aria-label="Passcode">'
        '<div class="cl-rowf cl-saverow"><button class="cl-btn cl-pri cl-sm" id="cl_bk_go" type="button">Save</button><button class="cl-btn cl-sm" id="cl_bk_cancel" type="button">Cancel</button></div></div>'
        '<p class="cl-note" id="cl_bk_msg" role="status"></p></div>'
        '<div class="cl-grp"><div class="cl-rowf cl-split"><span class="cl-lbl">Sound Effects</span><button class="cl-btn cl-tg" id="cl_snd" type="button" role="switch" aria-checked="true" aria-label="Sound Effects">On</button></div></div>'
        '<div class="cl-grp"><span class="cl-lbl">Hardware Device</span>'
        '<p class="cl-status" id="cl_status">Checking this browser…</p>'
        '<button class="cl-btn cl-pri cl-wide" id="cl_plug" type="button" hidden>Plug In &amp; Connect Device</button>'
        '<button class="cl-btn cl-wide" id="cl_unplug" type="button" hidden>Disconnect Device</button>'
        '<p class="cl-note" id="cl_note"></p><p class="cl-dev" id="cl_dev" hidden></p><p class="cl-log" id="cl_log"></p></div>'
        '<div class="cl-grp"><span class="cl-lbl">About Device</span>'
        '<div class="cl-nodew"><div class="cl-qr" id="cl_qr" aria-label="QR code for this device"></div>'
        '<div class="cl-nodet"><span class="cl-k">Device ID</span><code class="cl-node" id="cl_node">—</code><span class="cl-k2" id="cl_node_s"></span></div></div>'
        '<div class="cl-rowf cl-split"><span class="cl-note cl-note0" id="cl_disc_n"></span><button class="cl-btn cl-tg" id="cl_disc" type="button" role="switch" aria-checked="true" aria-label="Discoverable or Private">Discoverable</button></div></div>'
        '</div></section></div>'
        # ---- conversation details sheet
        '<div class="cl-bg" id="cl_sheet_info" hidden><section class="cl-sheet" role="dialog" aria-modal="true" aria-labelledby="cl_info_h">'
        '<header class="cl-sh"><h2 id="cl_info_h">Details</h2><button class="cl-btn cl-pri cl-sm" id="cl_info_done" type="button">Done</button></header>'
        '<div class="cl-sb"><div class="cl-idh"><span class="cl-av cl-av-lg" id="cl_iav" aria-hidden="true"></span><b id="cl_iname"></b></div>'
        '<div class="cl-grp"><label class="cl-lbl" for="cl_ren_in">Name</label><div class="cl-rowf"><input class="cl-fld" id="cl_ren_in" type="text" maxlength="40" autocomplete="off" spellcheck="false"><button class="cl-btn cl-sm" id="cl_ren_save" type="button">Save</button></div></div>'
        '<div class="cl-grp cl-acts">'
        '<button class="cl-btn cl-wide" id="cl_pin" type="button">Pin</button>'
        '<button class="cl-btn cl-wide" id="cl_copy_code" type="button">Copy Invite Code</button>'
        '<button class="cl-btn cl-wide" id="cl_copy_link" type="button">Copy Invite Link</button>'
        '<button class="cl-btn cl-wide" id="cl_clear" type="button">Clear Messages</button>'
        '<button class="cl-btn cl-wide cl-danger" id="cl_del" type="button">Delete Conversation</button>'
        '</div></div></section></div>'
        # ---- first-visit set up
        '<section class="cl-onb" id="cl_onb" hidden aria-labelledby="onb_h"><div class="cl-onbc">'
        '<span class="cl-eyebrow cl-eyebrow2">BLACKOUT.NETWORK</span><h2 id="onb_h">Set up Messages</h2>'
        '<p class="cl-sub">Everything stays on your device. No account needed.</p>'
        '<div class="cl-onbav"><button class="cl-av cl-av-xl cl-av-btn" id="onb_av" type="button" aria-label="Add Photo" title="Add Photo"><span class="cl-avt">Add Photo</span></button>'
        '<button class="cl-btn cl-sm" id="onb_rm" type="button" hidden>Remove Photo</button></div>'
        '<input id="onb_file" type="file" accept="image/*" hidden>'
        '<label class="cl-lbl cl-lbl2" for="onb_name">Choose your name</label>'
        '<input class="cl-fld cl-fldw" id="onb_name" type="text" maxlength="20" placeholder="Your name" aria-label="Your name" autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="next">'
        '<p class="cl-uidp" id="onb_id">Your unique ID: <b>yourname#</b></p>'
        '<label class="cl-lbl cl-lbl2" for="onb_nick">Nickname (optional)</label>'
        '<input class="cl-fld cl-fldw" id="onb_nick" type="text" maxlength="24" placeholder="Nickname (optional)" aria-label="Nickname (optional)" autocomplete="off" spellcheck="false" enterkeyhint="done">'
        '<p class="cl-note cl-note00">Shown to people you message. Can be anything.</p>'
        '<button class="cl-btn cl-pri cl-wide" id="onb_go" type="button" disabled>Start Messaging</button>'
        '<button class="cl-btn cl-wide cl-ghost" id="onb_restore" type="button">Restore from Backup</button>'
        '<div class="cl-bkp" id="onb_panel" hidden><label class="cl-lbl cl-lbl2" for="onb_pw">Enter your backup passcode</label>'
        '<input class="cl-fld cl-fldw" id="onb_pw" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="Passcode" aria-label="Passcode">'
        '<div class="cl-rowf cl-saverow"><button class="cl-btn cl-pri cl-sm" id="onb_pw_go" type="button">Restore</button><button class="cl-btn cl-sm" id="onb_pw_cancel" type="button">Cancel</button></div></div>'
        '<p class="cl-note cl-err" id="onb_msg" role="status"></p>'
        '</div></section>'
        '<input id="bk_file" type="file" accept=".blackout" hidden>'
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
RELAY_MAX_CT = 40000          # a sealed message may carry the sender's small (<16 KB) profile photo
RELAY_MAX_ROOM_BYTES = 768 * 1024   # oldest sealed messages fall off first once a room holds more than this
RELAY_MAX_TOTAL_BYTES = 48 * 1024 * 1024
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
    total = sum(v.get("bytes", 0) for v in _rooms.values())
    while total > RELAY_MAX_TOTAL_BYTES and len(_rooms) > 1:
        _, v = _rooms.popitem(last=False); total -= v.get("bytes", 0)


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
            r = _rooms[room] = {"seq": 0, "items": collections.deque(), "t": now, "bytes": 0}
        r["seq"] += 1; r["t"] = now
        n = len(ct) + len(iv)
        r["items"].append({"id": r["seq"], "ts": ts, "sender_id": sid, "iv": iv, "ct": ct})
        r["bytes"] = r.get("bytes", 0) + n
        while len(r["items"]) > 1 and (len(r["items"]) > RELAY_MAX_PER_ROOM or r["bytes"] > RELAY_MAX_ROOM_BYTES):
            o = r["items"].popleft(); r["bytes"] -= len(o["ct"]) + len(o["iv"])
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


RELAY_MAX_POLL_ROOMS = 24


def relay_poll_many(qs, ip=None):
    """One request for several rooms: ?r=<room>:<after>&r=... -> {"epoch", "rooms": {room: {"events", "last_id"}}}."""
    raw = (qs or {}).get("r") or []
    if not isinstance(raw, list): raw = [raw]
    want = []
    for item in raw[:RELAY_MAX_POLL_ROOMS]:
        room, _, a = str(item).partition(":")
        if not _ROOM_RE.match(room): return 400, {"error": "bad room"}
        try: after = max(0, int(a or 0))
        except ValueError: after = 0
        want.append((room, after))
    if not want: return 400, {"error": "no rooms"}
    if ip and _limited("poll", ip, RELAY_POLL_PER_MIN): return 429, {"error": "slow down", "retry_after_s": 5}
    out = {}
    with _lock:
        for room, after in want:
            r = _rooms.get(room)
            if r is None:
                out[room] = {"events": [], "last_id": 0}; continue
            last = r["seq"]
            if after > last: after = 0
            out[room] = {"events": [dict(x) for x in r["items"] if x["id"] > after], "last_id": last}
    return 200, {"rooms": out, "epoch": _EPOCH}


def _reset_relay():   # tests
    with _lock:
        _rooms.clear(); _hits.clear()


def handle_get(path, qs, headers=None):
    p = (path or "").rstrip("/") or "/"
    if p == "/comms":
        return 200, _page(), "text/html"
    if p == "/comms/lab":
        return 200, _lab_page(), "text/html", dict(NO_STORE)
    if p in ("/api/comms/relay/poll_many", "/comms/relay/poll_many"):
        h = headers or {}
        ip = h.get("cf-connecting-ip") or (h.get("x-forwarded-for") or "").split(",")[0].strip() or None
        code, body = relay_poll_many(qs, ip=ip)
        return code, body, "application/json", dict(NO_STORE)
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
