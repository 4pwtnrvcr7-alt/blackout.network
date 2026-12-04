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

.comms-inv{margin:clamp(28px,4vw,48px) auto 0;display:flex;gap:10px;justify-content:center;align-items:center;
  width:100%;max-width:440px;padding:0 20px;box-sizing:border-box}
.comms-inv input{flex:1 1 auto;min-width:0;height:40px;box-sizing:border-box;border-radius:9999px;border:1px solid rgba(255,255,255,.28);
  background:#0a0a0a;color:#fff;padding:0 20px;font:500 16px/1 var(--bn-font-ui,Inter,system-ui,sans-serif);outline:none;text-align:center;
  -webkit-appearance:none;appearance:none}
.comms-inv input::placeholder{color:rgba(255,255,255,.45)}
.comms-inv input:focus{border-color:#fff}
.comms-inv button{flex:0 0 auto;height:48px;box-sizing:border-box;border-radius:9999px;border:1px solid #fff;background:#fff;color:#000;
  padding:0 24px;font:600 15px/1 var(--bn-font-ui,Inter,system-ui,sans-serif);cursor:pointer;-webkit-appearance:none;appearance:none}
.comms-inv button:disabled{opacity:.5;cursor:default}
.comms-err{min-height:20px;margin:14px 0 0;font:500 13px/20px var(--bn-font-ui,Inter,system-ui,sans-serif);color:rgba(255,255,255,.6);text-align:center}
@media(max-width:480px){.comms-inv{max-width:360px}}
/* This page only: every control is a full pill (Matt, Dec 4). */
body.comms-page button,body.comms-page input,body.comms-page a.bna-cta,body.comms-page a.bn-cta,
body.comms-page .bn-pop-btn,body.comms-page .bn-close,body.comms-page .bns-x{
  border-radius:9999px!important}
"""

INVITE_JS = (
    "(function(){var f=document.getElementById('comms_inv'),i=document.getElementById('comms_code'),b=document.getElementById('comms_go'),e=document.getElementById('comms_err');"
    "if(!f)return;f.addEventListener('submit',function(ev){ev.preventDefault();var v=(i.value||'').trim();if(!v){e.textContent='Enter your invitation code.';return}"
    "b.disabled=true;e.textContent='';"
    "fetch('/comms/invite',{method:'POST',headers:{'Content-Type':'application/json'},credentials:'same-origin',body:JSON.stringify({code:v})})"
    ".then(function(r){return r.json().catch(function(){return{}}).then(function(j){return[r.status,j]})})"
    ".then(function(a){if(a[0]===200&&a[1].ok){location.reload();return}b.disabled=false;"
    "e.textContent=a[0]===429?'Too many attempts. Try again in a minute.':'That code is not valid.';i.value='';i.focus()})"
    ".catch(function(){b.disabled=false;e.textContent='Something went wrong. Try again.'})})})();"
)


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
        '<h1>Comms</h1>'
        '<form class="comms-inv" id="comms_inv" autocomplete="off" novalidate>'
        '<input id="comms_code" name="code" type="password" placeholder="Invitation code" aria-label="Invitation code" '
        'autocomplete="off" autocapitalize="none" autocorrect="off" spellcheck="false" enterkeyhint="go" maxlength="128">'
        '<button id="comms_go" type="submit">Unlock</button></form>'
        '<p class="comms-err" id="comms_err" role="status" aria-live="polite"></p></div></main>'
        '<script src="/api/search/app.js" defer></script>'
        '<script>' + INVITE_JS + '</script>'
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
LAB_JS = ("qr.js", "serial.js", "flasher.js", "relay.js", "app.js", "map.js")
_inline_cache = {}

# Runs before the app bundle: any boot error lands on screen instead of freezing the page.
BOOT_GUARD = r"""(function(){"use strict";
document.addEventListener("click",function(e){var t=e.target.closest&&e.target.closest("a.cl-sitemenu");if(!t)return;e.preventDefault();var d=document.getElementById("bn-menu");if(!d)return;if(window.bnMenuOpen&&window.bnMenuClose){(d.classList.contains("bn-open")&&!d.classList.contains("bn-closing"))?window.bnMenuClose():window.bnMenuOpen();}else{location.hash=t.getAttribute("href")||"#bn-menu";}});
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
    "menu": '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M5 7h14M5 12h14M5 17h14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
    "up": '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M12 19V6M6 11.5L12 5.5l6 6" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "map": '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" d="M9 4L3.5 6v14L9 18l6 2 5.5-2V4L15 6z"/><path d="M9 4v14M15 6v14" stroke="currentColor" stroke-width="1.8"/></svg>',
    "plus": '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg>',
    "reply": '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M10 8L5 12.5 10 17M5.5 12.5H14a5 5 0 0 1 5 5V19" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "locate": '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><circle cx="12" cy="12" r="4" fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
    "zin": '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg>',
    "zout": '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M5 12h14" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg>',
    "close": '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg>',
    "chev": '<svg class="cl-chev" viewBox="0 0 24 24" width="12" height="12" aria-hidden="true"><path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "contacts": '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="12" cy="10" r="3.2" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M6.6 18.2c1.2-2.2 3.1-3.3 5.4-3.3s4.2 1.1 5.4 3.3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
    "xs": '<svg viewBox="0 0 24 24" width="10" height="10" aria-hidden="true"><path d="M7 7l10 10M17 7L7 17" stroke="currentColor" stroke-width="3.2" stroke-linecap="round"/></svg>',
    "down": '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M12 5v13M6 12.5l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "photos": '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><rect x="3.5" y="5" width="17" height="14" rx="3" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="9" cy="10" r="1.6" fill="currentColor"/><path d="M4 17l5-4.5 3.5 3 3-2.5L20 17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>',
    "pinloc": '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M12 21s-6.5-6.1-6.5-11a6.5 6.5 0 0 1 13 0c0 4.9-6.5 11-6.5 11z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><circle cx="12" cy="10" r="2.3" fill="currentColor"/></svg>',
}



def _menu_btn(sid, extra=""):
    """Hamburger that opens the shared #bn-menu drawer, styled as a Comms header pill."""
    cls = "cl-ic cl-sitemenu" + ((" " + extra) if extra else "")
    return (
        '<a class="' + cls + '" id="' + sid + '" href="#bn-menu" role="button" '
        'aria-label="Open menu" aria-controls="bn-menu" aria-expanded="false" '
        'aria-haspopup="dialog" title="Menu">' + _SVG["menu"] + '</a>'
    )


def _lab_page():
    S = _SVG
    return (
        '<!DOCTYPE html><html lang="en" data-theme="dark" data-bn-nomenu data-bn-standalone><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        '<meta name="robots" content="noindex, nofollow">'
        '<title>Messages | BLACKOUT.NETWORK</title>'
        '<meta name="theme-color" content="#000000"><meta name="color-scheme" content="dark">'
        + sitenav.UI.THEME_SCRIPT
        + '<link rel="stylesheet" href="/sitenav.css"><link rel="stylesheet" href="/bn-v3.css">'
        + '<link rel="icon" href="/favicon.ico?v=b2" sizes="any">'
        + _inline_css()
        + '<script src="/sitenav.js" defer></script><script src="/bn-v3.js" defer></script><script src="/api/search/app.js" defer></script>'
        + '</head><body class="cl-body">'
        + sitenav.UI.drawer(sitenav, "")   # keep #bn-menu; no top blackout.network bar
        + '<div class="cl-app" id="cl_app" data-pane="list">'
        # ---- sidebar (conversations)
        '<aside class="cl-side" id="cl_side" aria-label="Messages">'
        '<div class="cl-tool"><div class="cl-tg3">'
        '<button class="cl-ic" id="cl_set" type="button" aria-label="Settings" title="Settings">' + S["gear"] + '<i class="cl-dotb" id="cl_set_dot" hidden></i></button>'
        + _menu_btn("cl_menu_list", "cl-menu-list") + '</div>'
        '<div class="cl-ttl"><span class="cl-eyebrow">BLACKOUT.NETWORK</span><h1>Messages</h1></div>'
        '<div class="cl-tg3 cl-tg3r"><button class="cl-ic" id="cl_mapb" type="button" aria-label="Map" title="Map">' + S["map"] + '</button>'
        '<button class="cl-ic" id="cl_contacts" type="button" aria-label="Contacts" title="Contacts">' + S["contacts"] + '</button>'
        '<button class="cl-ic" id="cl_new" type="button" aria-label="New Message" title="New Message">' + S["compose"] + '</button></div>'
        '</div>'
        '<div class="cl-search">' + S["search"] + '<input id="cl_q" type="search" placeholder="Search" aria-label="Search" autocomplete="off" autocapitalize="off" spellcheck="false">'
        '<button class="cl-qx" id="cl_qx" type="button" aria-label="Clear Search" title="Clear" hidden>' + S["xs"] + '</button></div>'
        '<p class="cl-note" id="cl_note" role="status" aria-live="polite" hidden></p>'
        '<div class="cl-pins" id="cl_pins" hidden></div>'
        '<ul class="cl-list" id="cl_list"></ul>'
        '<div class="cl-empty" id="cl_empty" hidden></div>'
        '</aside>'
        # ---- thread
        '<main class="cl-thread" id="cl_thread">'
        '<ol class="cl-feed" id="cl_feed" aria-live="polite"></ol>'
        '<div class="cl-top" id="cl_top">'
        '<header class="cl-thead" id="cl_thead">'
        '<button class="cl-ic cl-back" id="cl_back" type="button" aria-label="Messages" title="Messages">' + S["back"] + '<span class="cl-bkn" id="cl_back_n" hidden></span></button>'
        '<button class="cl-tc" id="cl_tc" type="button" aria-label="Contact Info" title="Contact Info"><span class="cl-av cl-av-t" id="cl_tav" aria-hidden="true"></span>'
        '<span class="cl-tt"><span class="cl-tnw"><b class="cl-tn" id="cl_tname"></b>' + S["chev"] + '</span><span class="cl-stat" id="cl_tstat"></span></span></button>'
        + _menu_btn("cl_menu") +
        '</header>'
        '<header class="cl-thead cl-tonew" id="cl_tonew" hidden>'
        '<button class="cl-ic cl-back" id="cl_to_back" type="button" aria-label="Messages" title="Messages">' + S["back"] + '</button>'
        '<div class="cl-tow" id="cl_tow"><label for="cl_to" class="cl-to">To:</label><span class="cl-chips" id="cl_chips"></span>'
        '<input class="cl-toin" id="cl_to" type="text" placeholder="Name or username" aria-label="To" autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="120"></div>'
        '<button class="cl-ic cl-toadd" id="cl_to_add" type="button" aria-label="Add from Contacts" title="Add from Contacts">' + S["plus"] + '</button>'
        '<button class="cl-btn cl-pri cl-sm" id="cl_to_go" type="button">Start</button>'
        '<button class="cl-ic" id="cl_to_x" type="button" aria-label="Cancel" title="Cancel">' + S["close"] + '</button>'
        '</header>'
        '<p class="cl-toerr" id="cl_toerr" hidden></p>'
        '<ul class="cl-sug" id="cl_sug" role="listbox" aria-label="People" hidden></ul>'
        '</div>'
        '<button class="cl-down" id="cl_down" type="button" aria-label="Scroll to Latest" title="Latest" hidden>' + S["down"] + '</button>'
        '<div class="cl-tbw" id="cl_tbw" hidden><div class="cl-tb" id="cl_tb" role="group" aria-label="Reactions"></div>'
        '<div class="cl-tbm" role="menu" aria-label="Message actions">'
        '<button class="cl-btn cl-sm cl-tbr" id="cl_tb_reply" type="button" role="menuitem">' + S["reply"] + 'Reply</button>'
        '<button class="cl-btn cl-sm cl-tbr" id="cl_tb_copy" type="button" role="menuitem">Copy</button>'
        '<button class="cl-btn cl-sm cl-tbr cl-danger" id="cl_tb_del" type="button" role="menuitem">Delete</button></div></div>'
        '<div class="cl-cm" id="cl_cm" role="menu" aria-label="Conversation actions" hidden></div>'
        '<div class="cl-plm" id="cl_plm" role="menu" aria-label="Add to message" hidden>'
        '<button class="cl-btn cl-plb" id="cl_pl_photo" type="button" role="menuitem">' + S["photos"] + 'Photos</button>'
        '<button class="cl-btn cl-plb" id="cl_pl_map" type="button" role="menuitem">' + S["pinloc"] + 'Location</button></div>'
        '<form class="cl-comp" id="cl_comp" autocomplete="off">'
        '<p class="cl-offn" id="cl_offn" hidden role="status">Photos need an internet connection. Text still works over radio.</p>'
        '<div class="cl-rpb" id="cl_rpb" hidden><div class="cl-rpbt"><span class="cl-rpbk">Replying to <b id="cl_rpb_n"></b></span><span class="cl-rpbp" id="cl_rpb_t"></span></div>'
        '<button class="cl-ic cl-ic-s" id="cl_rpb_x" type="button" aria-label="Cancel Reply" title="Cancel Reply">' + S["close"] + '</button></div>'
        '<div class="cl-att" id="cl_att" hidden><span class="cl-attim" id="cl_att_im"></span>'
        '<button class="cl-ic cl-ic-s cl-attx" id="cl_att_x" type="button" aria-label="Remove Photo" title="Remove Photo">' + S["close"] + '</button></div>'
        '<div class="cl-crow">'
        '<button class="cl-ic cl-plus" id="cl_photo" type="button" aria-label="Add Photo" title="Add Photo">' + S["plus"] + '</button>'
        '<input id="cl_mfile" type="file" accept="image/*" hidden>'
        '<div class="cl-inw"><textarea class="cl-in" id="cl_in" rows="1" maxlength="500" placeholder="Message" enterkeyhint="send" aria-label="Message"></textarea>'
        '<span class="cl-cnt" id="cl_cnt" aria-live="polite" hidden>0 / 500</span></div>'
        '<button class="cl-send" id="cl_send" type="submit" aria-label="Send" title="Send">' + S["up"] + '</button>'
        '</div></form>'
        '</main>'
        # ---- Comms Map (Nearby People + Public Boosters)
        '<section class="cl-map" id="cl_map" hidden aria-label="Map">'
        '<div class="cl-mapc" id="cl_mapc"></div>'
        '<div class="cl-mtop"><button class="cl-btn cl-sm cl-mback" id="cl_map_back" type="button">' + S["back"] + 'Messages</button>'
        '<div class="cl-mf" role="group" aria-label="Show on map">'
        '<button class="cl-btn cl-sm cl-fp is-on" type="button" data-f="all" aria-pressed="true">All</button>'
        '<button class="cl-btn cl-sm cl-fp" type="button" data-f="people" aria-pressed="false">People</button>'
        '<button class="cl-btn cl-sm cl-fp" type="button" data-f="boosters" aria-pressed="false">Boosters</button></div></div>'
        '<div class="cl-mside">'
        '<button class="cl-ic" id="cl_zin" type="button" aria-label="Zoom In" title="Zoom In">' + S["zin"] + '</button>'
        '<button class="cl-ic" id="cl_zout" type="button" aria-label="Zoom Out" title="Zoom Out">' + S["zout"] + '</button>'
        '<button class="cl-ic" id="cl_locate" type="button" aria-label="Center on Me" title="Center on Me">' + S["locate"] + '</button></div>'
        '<p class="cl-mcount" id="cl_mcount" role="status"></p>'
        '<div class="cl-mbot" id="cl_mbot">'
        '<div class="cl-rowf cl-split"><span class="cl-mlbl">Share Location</span>'
        '<button class="cl-btn cl-tg" id="cl_share" type="button" role="switch" aria-checked="false" aria-label="Share Location">Off</button></div>'
        '<div class="cl-rowf cl-mrow2"><div class="cl-mprec" role="group" aria-label="Location precision">'
        '<button class="cl-btn cl-sm cl-pp is-on" type="button" data-p="approx" aria-pressed="true">Approximate</button>'
        '<button class="cl-btn cl-sm cl-pp" type="button" data-p="exact" aria-pressed="false">Exact</button></div>'
        '<button class="cl-btn cl-pri cl-sm" id="cl_add_b" type="button">+ Add Booster</button></div>'
        '<p class="cl-mnote" id="cl_mnote">Off by default. Approximate moves your pin about 1.5 km. Pins disappear 15 minutes after you stop.</p></div>'
        '<div class="cl-mcard" id="cl_pcard" hidden role="dialog" aria-labelledby="cl_pc_n">'
        '<div class="cl-pch"><span class="cl-av cl-av-lg" id="cl_pc_av" aria-hidden="true"></span>'
        '<div class="cl-pct"><b id="cl_pc_n"></b><span class="cl-pcs" id="cl_pc_s"></span><span class="cl-pcd" id="cl_pc_d"></span></div></div>'
        '<div class="cl-rowf cl-pcb"><button class="cl-btn cl-pri cl-sm" id="cl_pc_msg" type="button">Message</button>'
        '<button class="cl-btn cl-sm" id="cl_pc_x" type="button">Close</button></div></div>'
        '<div class="cl-mcard" id="cl_bcard" hidden role="dialog" aria-labelledby="cl_bc_n">'
        '<div class="cl-pch"><span class="cl-bdia" aria-hidden="true"><i></i></span>'
        '<div class="cl-pct"><span class="cl-pck">Public Booster</span><b id="cl_bc_n"></b><span class="cl-pcs" id="cl_bc_note"></span><span class="cl-pcd" id="cl_bc_by"></span></div></div>'
        '<div class="cl-rowf cl-pcb"><button class="cl-btn cl-sm" id="cl_bc_rm" type="button" hidden>Remove</button>'
        '<button class="cl-btn cl-sm" id="cl_bc_x" type="button">Close</button></div></div>'
        '<div class="cl-mcard cl-msheet" id="cl_bsheet" hidden role="dialog" aria-labelledby="cl_bs_h">'
        '<h3 id="cl_bs_h">Add Public Booster</h3>'
        '<p class="cl-mnote cl-mnote0" id="cl_bs_hint">Tap the map to place the pin, or use your location.</p>'
        '<button class="cl-btn cl-sm cl-wide2" id="cl_bs_loc" type="button">' + S["locate"] + 'Use My Location</button>'
        '<input class="cl-fld cl-fldw" id="cl_bs_name" type="text" maxlength="40" placeholder="Name, like Downtown Rooftop" aria-label="Booster name" autocomplete="off" spellcheck="false">'
        '<input class="cl-fld cl-fldw" id="cl_bs_note" type="text" maxlength="120" placeholder="Note (optional), like Solar powered, 915 MHz" aria-label="Note (optional)" autocomplete="off" spellcheck="false">'
        '<p class="cl-mnote cl-merr" id="cl_bs_msg" role="status"></p>'
        '<div class="cl-rowf cl-pcb"><button class="cl-btn cl-pri cl-sm" id="cl_bs_save" type="button" disabled>Save</button>'
        '<button class="cl-btn cl-sm" id="cl_bs_x" type="button">Cancel</button></div></div>'
        '</section>'
        # ---- photo viewer
        '<div class="cl-lb" id="cl_lb" hidden role="dialog" aria-modal="true" aria-label="Photo"><div class="cl-lbi" id="cl_lb_im"></div>'
        '<button class="cl-btn cl-sm cl-lbx" id="cl_lb_x" type="button">Close</button></div>'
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
        '<div class="cl-rowf cl-saverow"><button class="cl-btn cl-pri cl-sm" id="cl_prof_save" type="button">Save</button><span class="cl-note cl-note0" id="cl_prof_msg" role="status"></span></div></div>'
        '<div class="cl-grp" id="cl_acct"><span class="cl-lbl">Account</span>'
        '<p class="cl-status cl-acs" id="cl_acct_s" role="status"></p><p class="cl-note cl-note00" id="cl_acct_n"></p>'
        '<form class="cl-acf" id="cl_acct_setf" autocomplete="on" hidden novalidate><label class="cl-lbl cl-lbl2" for="cl_acct_np">Set Sign-In Password</label>'
        '<input class="cl-fld cl-fldw" id="cl_acct_np" name="password" type="password" maxlength="128" placeholder="Password (8+ characters)" aria-label="Password" autocomplete="new-password" autocapitalize="none" autocorrect="off" spellcheck="false">'
        '<button class="cl-btn cl-pri cl-wide" id="cl_acct_set" type="submit">Set Sign-In Password</button></form>'
        '<button class="cl-btn cl-wide" id="cl_acct_chg" type="button" hidden>Change Password</button>'
        '<form class="cl-acf" id="cl_acct_pwf" autocomplete="on" hidden novalidate>'
        '<input class="cl-fld cl-fldw" id="cl_acct_op" name="old_password" type="password" maxlength="128" placeholder="Current password" aria-label="Current password" autocomplete="current-password" autocapitalize="none" spellcheck="false">'
        '<input class="cl-fld cl-fldw" id="cl_acct_np2" name="password" type="password" maxlength="128" placeholder="New password (8+ characters)" aria-label="New password" autocomplete="new-password" autocapitalize="none" spellcheck="false">'
        '<div class="cl-rowf cl-saverow"><button class="cl-btn cl-pri cl-sm" id="cl_acct_pgo" type="submit">Change Password</button><button class="cl-btn cl-sm" id="cl_acct_pcancel" type="button">Cancel</button></div></form>'
        '<button class="cl-btn cl-wide" id="cl_acct_out" type="button" hidden>Sign Out</button>'
        '<p class="cl-note" id="cl_acct_m" role="status"></p></div>'
        '<div class="cl-grp"><span class="cl-lbl">Backup &amp; Restore</span>'
        '<p class="cl-note cl-note00">Your messages and photo live only on this device. Save a backup to keep them safe.</p>'
        '<div class="cl-bkb"><button class="cl-btn cl-wide" id="cl_bk_save" type="button">Save Backup</button><button class="cl-btn cl-wide" id="cl_bk_restore" type="button">Restore Backup</button></div>'
        '<div class="cl-bkp" id="cl_bk_panel" hidden><label class="cl-lbl cl-lbl2" id="cl_bk_lbl" for="cl_bk_pw">Pick a passcode to lock your backup</label>'
        '<input class="cl-fld cl-fldw" id="cl_bk_pw" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="Passcode" aria-label="Passcode">'
        '<div class="cl-rowf cl-saverow"><button class="cl-btn cl-pri cl-sm" id="cl_bk_go" type="button">Save</button><button class="cl-btn cl-sm" id="cl_bk_cancel" type="button">Cancel</button></div></div>'
        '<p class="cl-note" id="cl_bk_msg" role="status"></p></div>'
        '<div class="cl-grp"><span class="cl-lbl">Contacts</span><div class="cl-acts">'
        '<button class="cl-btn cl-wide" id="cl_set_ct" type="button">Contacts</button>'
        '<button class="cl-btn cl-wide" id="cl_set_blk" type="button">Blocked Contacts</button></div></div>'
        '<div class="cl-grp"><div class="cl-rowf cl-split"><span class="cl-lbl">Sound Effects</span><button class="cl-btn cl-tg" id="cl_snd" type="button" role="switch" aria-checked="true" aria-label="Sound Effects">On</button></div></div>'
        '<div class="cl-grp cl-hwg" hidden><span class="cl-lbl">Hardware Device</span>'
        '<p class="cl-status" id="cl_status">Checking this browser…</p>'
        '<button class="cl-btn cl-pri cl-wide" id="cl_plug" type="button" hidden>Plug In &amp; Connect Device</button>'
        '<button class="cl-btn cl-wide" id="cl_unplug" type="button" hidden>Disconnect Device</button>'
        '<p class="cl-note" id="cl_note"></p><p class="cl-dev" id="cl_dev" hidden></p><p class="cl-log" id="cl_log"></p></div>'
        '<div class="cl-grp cl-hwg" hidden><span class="cl-lbl">About Device</span>'
        '<div class="cl-nodew"><div class="cl-qr" id="cl_qr" aria-label="QR code for this device"></div>'
        '<div class="cl-nodet"><span class="cl-k">Device ID</span><code class="cl-node" id="cl_node">—</code><span class="cl-k2" id="cl_node_s"></span>'
        '<div class="cl-uidq"><code class="cl-uid" id="cl_uid">—</code><button class="cl-btn cl-sm" id="cl_uid_copy" type="button">Copy</button></div></div></div>'
        '<div class="cl-rowf cl-split"><span class="cl-note cl-note0" id="cl_disc_n"></span><button class="cl-btn cl-tg" id="cl_disc" type="button" role="switch" aria-checked="true" aria-label="Discoverable or Private">Discoverable</button></div></div>'
        '</div></section></div>'
        # ---- conversation details sheet
        '<div class="cl-bg" id="cl_sheet_info" hidden><section class="cl-sheet cl-card" role="dialog" aria-modal="true" aria-labelledby="cl_info_h">'
        '<header class="cl-sh"><button class="cl-btn cl-sm" id="cl_c_edit" type="button">Edit</button><h2 id="cl_info_h">Contact</h2><button class="cl-btn cl-pri cl-sm" id="cl_info_done" type="button">Done</button></header>'
        '<div class="cl-sb"><div class="cl-idh"><span class="cl-avs" id="cl_iavs" aria-hidden="true" hidden></span><span class="cl-av cl-av-xl" id="cl_iav" aria-hidden="true"></span>'
        '<b id="cl_iname"></b><span class="cl-iuser" id="cl_iuser"></span><span class="cl-ialt" id="cl_ialt"></span></div>'
        '<div class="cl-qa" id="cl_qa"><button class="cl-btn cl-pri cl-sm" id="cl_i_msg" type="button">Message</button>'
        '<button class="cl-btn cl-sm cl-tg" id="cl_i_mute" type="button" role="switch" aria-checked="false">Hide Alerts</button></div>'
        '<div class="cl-grp" id="cl_c_editf" hidden><label class="cl-lbl" for="cl_c_nick">Nickname</label>'
        '<input class="cl-fld cl-fldw" id="cl_c_nick" type="text" maxlength="32" placeholder="Nickname" aria-label="Nickname" autocomplete="off" spellcheck="false">'
        '<label class="cl-lbl cl-lbl2" for="cl_c_notes">Notes</label>'
        '<textarea class="cl-fld cl-fldw cl-notes" id="cl_c_notes" maxlength="500" rows="3" placeholder="Notes" aria-label="Notes"></textarea>'
        '<div class="cl-rowf cl-saverow"><button class="cl-btn cl-pri cl-sm" id="cl_c_save" type="button">Save</button><button class="cl-btn cl-sm" id="cl_c_cancel" type="button">Cancel</button></div></div>'
        '<div class="cl-grp" id="cl_c_notesv" hidden><span class="cl-lbl">Notes</span><p class="cl-notev" id="cl_c_notest"></p></div>'
        '<div class="cl-grp" id="cl_g_name"><label class="cl-lbl" for="cl_ren_in">Group Name</label><div class="cl-rowf"><input class="cl-fld" id="cl_ren_in" type="text" maxlength="40" autocomplete="off" spellcheck="false"><button class="cl-btn cl-sm" id="cl_ren_save" type="button">Save</button></div></div>'
        '<div class="cl-grp" id="cl_g_mem"><span class="cl-lbl" id="cl_g_memh">Members</span><ul class="cl-mem" id="cl_i_mem"></ul>'
        '<button class="cl-btn cl-wide" id="cl_i_add" type="button">Add Person</button><p class="cl-note" id="cl_i_msgn" role="status"></p></div>'
        '<div class="cl-grp cl-acts" id="cl_c_acts">'
        '<button class="cl-btn cl-wide" id="cl_c_book" type="button">Save to Contacts</button>'
        '<button class="cl-btn cl-wide" id="cl_c_fav" type="button">Add to Favorites</button>'
        '<button class="cl-btn cl-wide" id="cl_pin" type="button">Pin</button>'
        '<button class="cl-btn cl-wide" id="cl_copy_code" type="button">Copy Invite Code</button>'
        '<button class="cl-btn cl-wide" id="cl_copy_link" type="button">Copy Invite Link</button>'
        '<button class="cl-btn cl-wide cl-danger" id="cl_c_block" type="button">Block Contact</button></div>'
        '<div class="cl-grp cl-acts" id="cl_c_danger">'
        '<button class="cl-btn cl-wide cl-danger" id="cl_clear" type="button">Clear Messages</button>'
        '<button class="cl-btn cl-wide cl-danger" id="cl_del" type="button">Delete Conversation</button>'
        '</div></div></section></div>'
        # ---- contacts
        '<div class="cl-bg" id="cl_sheet_ct" hidden><section class="cl-sheet cl-ctsheet" role="dialog" aria-modal="true" aria-labelledby="cl_ct_h">'
        '<header class="cl-sh"><button class="cl-ic" id="cl_ct_add" type="button" aria-label="Add Contact" title="Add Contact">' + S["plus"] + '</button>'
        '<h2 id="cl_ct_h">Contacts</h2><button class="cl-btn cl-pri cl-sm" id="cl_ct_done" type="button">Done</button></header>'
        '<div class="cl-search cl-ctq">' + S["search"] + '<input id="cl_ct_q" type="search" placeholder="Search" aria-label="Search Contacts" autocomplete="off" autocapitalize="off" spellcheck="false">'
        '<button class="cl-qx" id="cl_ct_qx" type="button" aria-label="Clear Search" title="Clear" hidden>' + S["xs"] + '</button></div>'
        '<p class="cl-note cl-cthint" id="cl_ct_hint" hidden></p>'
        '<ul class="cl-ctl" id="cl_ct_list"></ul>'
        '</section></div>'
        # ---- first-visit: Create Account / Sign In (Username + Password, encrypted vault)
        '<section class="cl-onb" id="cl_onb" hidden aria-labelledby="onb_h"><div class="cl-onbc">'
        '<span class="cl-eyebrow cl-eyebrow2">BLACKOUT.NETWORK</span><h2 id="onb_h">Messages</h2>'
        '<div class="cl-seg" role="group" aria-label="Account">'
        '<button class="cl-btn cl-seg-b is-on" id="onb_t_new" type="button" aria-pressed="true">Create Account</button>'
        '<button class="cl-btn cl-seg-b" id="onb_t_in" type="button" aria-pressed="false">Sign In</button></div>'
        # create account
        '<form class="cl-onbf" id="onb_f_new" autocomplete="on" novalidate>'
        '<div class="cl-onbav"><button class="cl-av cl-av-xl cl-av-btn" id="onb_av" type="button" aria-label="Add Photo" title="Add Photo"><span class="cl-avt">Add Photo</span></button>'
        '<button class="cl-btn cl-sm" id="onb_rm" type="button" hidden>Remove Photo</button></div>'
        '<input id="onb_file" type="file" accept="image/*" hidden>'
        '<input class="cl-fld cl-fldw" id="onb_name" name="username" type="text" maxlength="20" placeholder="Username" aria-label="Username" autocomplete="username" autocapitalize="none" autocorrect="off" spellcheck="false" enterkeyhint="next">'
        '<p class="cl-note cl-note00 cl-uhint" id="onb_uhint" role="status"></p>'
        '<div class="cl-pww"><input class="cl-fld cl-fldw" id="onb_pw1" name="password" type="password" maxlength="128" placeholder="Password (8+ characters)" aria-label="Password" autocomplete="new-password" autocapitalize="none" autocorrect="off" spellcheck="false" enterkeyhint="next">'
        '<button class="cl-btn cl-sm cl-pwt" id="onb_show" type="button" aria-pressed="false">Show</button></div>'
        '<input class="cl-fld cl-fldw" id="onb_nick" name="display_name" type="text" maxlength="24" placeholder="Display Name (optional)" aria-label="Display Name (optional)" autocomplete="off" spellcheck="false" enterkeyhint="done">'
        '<button class="cl-btn cl-pri cl-wide cl-sub1" id="onb_go" type="submit">Create Account</button>'
        '</form>'
        # sign in
        '<form class="cl-onbf" id="onb_f_in" autocomplete="on" novalidate hidden>'
        '<input class="cl-fld cl-fldw" id="onb_iu" name="username" type="text" maxlength="20" placeholder="Username" aria-label="Username" autocomplete="username" autocapitalize="none" autocorrect="off" spellcheck="false" enterkeyhint="next">'
        '<input class="cl-fld cl-fldw" id="onb_ip" name="password" type="password" maxlength="128" placeholder="Password" aria-label="Password" autocomplete="current-password" autocapitalize="none" autocorrect="off" spellcheck="false" enterkeyhint="go">'
        '<button class="cl-btn cl-pri cl-wide cl-sub1" id="onb_in_go" type="submit">Sign In</button>'
        '</form>'
        '<p class="cl-note cl-note00 cl-priv">No email or phone number. Your account is encrypted on this device.</p>'
        '<p class="cl-note cl-err" id="onb_msg" role="status"></p>'
        '<button class="cl-btn cl-sm cl-ghost cl-lnk" id="onb_restore" type="button">Restore from Backup</button>'
        '<div class="cl-bkp" id="onb_panel" hidden><label class="cl-lbl cl-lbl2" for="onb_pw">Enter your backup passcode</label>'
        '<input class="cl-fld cl-fldw" id="onb_pw" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="Passcode" aria-label="Passcode">'
        '<div class="cl-rowf cl-saverow"><button class="cl-btn cl-pri cl-sm" id="onb_pw_go" type="button">Restore</button><button class="cl-btn cl-sm" id="onb_pw_cancel" type="button">Cancel</button></div></div>'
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
RELAY_ROOM_TTL = 72 * 3600
RELAY_SEND_PER_MIN = 60
RELAY_POLL_PER_MIN = 900
RELAY_MAX_CT = 72000          # a sealed message may carry a small (<28 KB) in-chat photo, or the sender's (<16 KB) profile photo
RELAY_MAX_ROOM_BYTES = 768 * 1024   # oldest sealed messages fall off first once a room holds more than this
RELAY_MAX_TOTAL_BYTES = 48 * 1024 * 1024
# Ephemeral signals (the "typing" dots): kept a few seconds in their own small ring, never counted against a room's
# message history or byte budget, so they can never push a real message out of the offline backfill.
RELAY_EPH_TTL_MS = 8000
RELAY_EPH_PER_ROOM = 24
RELAY_EPH_MAX_CT = 6000
RELAY_EPH_PER_MIN = 90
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
    if d.get("eph"):
        if len(ct) > RELAY_EPH_MAX_CT: return 400, {"error": "bad ct"}
        if _limited("eph", ip, RELAY_EPH_PER_MIN): return 429, {"error": "slow down", "retry_after_s": 5}
        now = time.time(); ts = int(now * 1000)
        with _lock:
            r = _rooms.get(room)
            if r is None:
                r = _rooms[room] = {"seq": 0, "items": collections.deque(), "t": now, "bytes": 0}
            r["seq"] += 1
            q = r.get("eph")
            if q is None: q = r["eph"] = collections.deque(maxlen=RELAY_EPH_PER_ROOM)
            q.append({"id": r["seq"], "ts": ts, "sender_id": sid, "iv": iv, "ct": ct, "eph": 1})
            _prune(now)
            seq = r["seq"]
        return 200, {"id": seq, "ts": ts, "epoch": _EPOCH}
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
        ev = _events(r, after)
    return 200, {"events": ev, "last_id": last, "epoch": _EPOCH}


RELAY_MAX_POLL_ROOMS = 24


def _events(r, after):
    """Sealed messages after `after`, plus any still-fresh ephemeral signals, in id order (caller holds _lock)."""
    ev = [dict(x) for x in r["items"] if x["id"] > after]
    q = r.get("eph")
    if q:
        cut = int(time.time() * 1000) - RELAY_EPH_TTL_MS
        fresh = [dict(x) for x in q if x["id"] > after and x["ts"] >= cut]
        if fresh:
            ev = sorted(ev + fresh, key=lambda x: x["id"])
    return ev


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
            out[room] = {"events": _events(r, after), "last_id": last}
    return 200, {"rooms": out, "epoch": _EPOCH}


def _reset_relay():   # tests
    with _lock:
        _rooms.clear(); _hits.clear()

# ---------------------------------------------------------------- Comms Map (opt-in, ephemeral; zero user database)
# Nearby People: in memory only, Off by default, each pin auto-expires MAP_PEOPLE_TTL after its last update.
# Public Boosters: a tiny JSON file (never blackout.db), capped at MAP_MAX_BOOSTERS, plain text only.
import hashlib, math, tempfile
MAP_PEOPLE_TTL = 15 * 60
MAP_MAX_PEOPLE = 4000
MAP_STATE_PEOPLE = 400
MAP_MAX_BOOSTERS = 500
MAP_PRESENCE_PER_MIN = 20
MAP_BOOSTER_PER_MIN = 4
MAP_STATE_PER_MIN = 90
MAP_AV_MAX = 24000
_MAP_ID_RE = re.compile(r"^[a-f0-9]{16,32}$")
_MAP_KEY_RE = re.compile(r"^[a-f0-9]{32,64}$")
_INVITE_RE = re.compile(r"^BN-[A-Z0-9]{4}(-[A-Z0-9]{4}){3}$")
_B64URL_RE = re.compile(r"^[A-Za-z0-9_-]{40,48}$")
_AV_RE = re.compile(r"^data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]{20,}$")
_people = collections.OrderedDict()   # id -> pin (+ "key", "t")
_boosters = None                       # list, loaded lazily from _boosters_file()
_map_lock = threading.Lock()


def _boosters_file():
    f = os.environ.get("BN_COMMS_MAP_FILE")
    if f: return f
    d = os.environ.get("BN_PERSIST_DIR") or "/var/data"
    try:
        if os.path.ismount(d) and os.access(d, os.W_OK): return os.path.join(d, "comms", "boosters.json")
    except Exception: pass
    return os.path.join(os.environ.get("BN_STATE_DIR") or os.path.join(tempfile.gettempdir(), "bn_state"), "comms_boosters.json")


def _load_boosters():
    global _boosters
    if _boosters is None:
        try:
            with open(_boosters_file(), encoding="utf-8") as fh: raw = json.load(fh)
            _boosters = [b for b in raw if isinstance(b, dict) and _MAP_ID_RE.match(str(b.get("id") or ""))][-MAP_MAX_BOOSTERS:] if isinstance(raw, list) else []
        except Exception:
            _boosters = []
    return _boosters


def _save_boosters():
    f = _boosters_file()
    try:
        os.makedirs(os.path.dirname(f), exist_ok=True)
        tmp = f + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh: json.dump(_boosters, fh)
        os.replace(tmp, f)
    except Exception as ex:
        print("comms map: could not save boosters: %s" % ex, flush=True)


def _plain(v, n):
    t = re.sub(r"[\x00-\x1f\x7f<>]", " ", str(v or "")).replace("://", " ")
    return re.sub(r"\s+", " ", t).strip()[:n]


def _coord(d):
    try: lat, lng = float(d.get("lat")), float(d.get("lng"))
    except (TypeError, ValueError): return None
    if not (math.isfinite(lat) and math.isfinite(lng) and -85.1 <= lat <= 85.1 and -180 <= lng <= 180): return None
    return round(lat, 5), round(lng, 5)


def _map_prune(now):
    for k in [k for k, v in _people.items() if now - v["t"] > MAP_PEOPLE_TTL]:
        _people.pop(k, None)
    while len(_people) > MAP_MAX_PEOPLE:
        _people.popitem(last=False)


def _pub_person(v, now, av=False):
    o = {k: v[k] for k in ("id", "name", "lat", "lng", "approx", "has_radio", "invite_code", "dh") if k in v}
    o["age_s"] = int(now - v["t"]); o["has_avatar"] = bool(v.get("avatar"))
    if av: o["avatar"] = v.get("avatar") or ""
    return o


def _pub_booster(b):
    return {k: b[k] for k in ("id", "name", "lat", "lng", "note", "added_by", "created_at")}


def map_presence(d, ip=None):
    if not isinstance(d, dict): return 400, {"error": "bad request"}
    pid, key = str(d.get("id") or ""), str(d.get("key") or "")
    if not _MAP_ID_RE.match(pid) or not _MAP_KEY_RE.match(key): return 400, {"error": "bad id"}
    c = _coord(d)
    if not c: return 400, {"error": "bad location"}
    name = _plain(d.get("name"), 32)
    if not name: return 400, {"error": "bad name"}
    av = d.get("avatar") or ""
    if av and not (isinstance(av, str) and len(av) <= MAP_AV_MAX and _AV_RE.match(av)): av = ""
    inv = str(d.get("invite_code") or "")
    dh = d.get("dh") if isinstance(d.get("dh"), dict) else {}
    if _limited("map_presence", ip, MAP_PRESENCE_PER_MIN): return 429, {"error": "slow down", "retry_after_s": 10}
    now = time.time()
    pin = {"id": pid, "key": hashlib.sha256(key.encode()).hexdigest(), "name": name, "lat": c[0], "lng": c[1],
           "approx": bool(d.get("approx", True)), "has_radio": bool(d.get("has_radio")), "avatar": av, "t": now}
    if _INVITE_RE.match(inv): pin["invite_code"] = inv
    if _B64URL_RE.match(str(dh.get("x") or "")) and _B64URL_RE.match(str(dh.get("y") or "")): pin["dh"] = {"x": dh["x"], "y": dh["y"]}
    with _map_lock:
        old = _people.get(pid)
        if old and old["key"] != pin["key"]: return 403, {"error": "not yours"}
        _people[pid] = pin; _people.move_to_end(pid)
        _map_prune(now)
    return 200, {"ok": True, "ttl_s": MAP_PEOPLE_TTL}


def map_presence_delete(d, ip=None):
    d = d if isinstance(d, dict) else {}
    pid, key = str(d.get("id") or ""), str(d.get("key") or "")
    if not _MAP_ID_RE.match(pid) or not _MAP_KEY_RE.match(key): return 400, {"error": "bad id"}
    with _map_lock:
        old = _people.get(pid)
        if old and old["key"] != hashlib.sha256(key.encode()).hexdigest(): return 403, {"error": "not yours"}
        _people.pop(pid, None)
    return 200, {"ok": True}


def map_booster_add(d, ip=None):
    if not isinstance(d, dict): return 400, {"error": "bad request"}
    c = _coord(d)
    if not c: return 400, {"error": "bad location"}
    name = _plain(d.get("name"), 40)
    if not name: return 400, {"error": "add a name"}
    if _limited("map_booster", ip, MAP_BOOSTER_PER_MIN): return 429, {"error": "slow down", "retry_after_s": 30}
    key = os.urandom(16).hex()
    b = {"id": os.urandom(8).hex(), "name": name, "lat": c[0], "lng": c[1], "note": _plain(d.get("note"), 120),
         "added_by": _plain(d.get("added_by"), 32), "created_at": int(time.time() * 1000), "key": hashlib.sha256(key.encode()).hexdigest()}
    with _map_lock:
        L = _load_boosters(); L.append(b)
        del L[:-MAP_MAX_BOOSTERS]
        _save_boosters()
    return 200, {"ok": True, "booster": _pub_booster(b), "key": key}


def map_booster_delete(d, ip=None):
    d = d if isinstance(d, dict) else {}
    bid, key = str(d.get("id") or ""), str(d.get("key") or "")
    if not _MAP_ID_RE.match(bid) or not re.match(r"^[a-f0-9]{32}$", key): return 400, {"error": "bad id"}
    h = hashlib.sha256(key.encode()).hexdigest()
    with _map_lock:
        L = _load_boosters(); n = len(L)
        L[:] = [b for b in L if not (b["id"] == bid and b.get("key") == h)]
        if len(L) == n: return 404, {"error": "not found"}
        _save_boosters()
    return 200, {"ok": True}


def map_state(qs, ip=None):
    g = lambda k: ((qs or {}).get(k) or [""])[0] if isinstance((qs or {}).get(k), list) else str((qs or {}).get(k) or "")
    if ip and _limited("map_state", ip, MAP_STATE_PER_MIN): return 429, {"error": "slow down", "retry_after_s": 10}
    now = time.time()
    with _map_lock:
        _map_prune(now)
        ppl = list(_people.values()); bst = [_pub_booster(b) for b in _load_boosters()]
    c = _coord({"lat": g("lat"), "lng": g("lng")}) if g("lat") else None
    if c and len(ppl) > MAP_STATE_PEOPLE:
        ppl.sort(key=lambda v: (v["lat"] - c[0]) ** 2 + ((v["lng"] - c[1]) * math.cos(math.radians(c[0]))) ** 2)
    else:
        ppl.reverse()
    return 200, {"people": [_pub_person(v, now) for v in ppl[:MAP_STATE_PEOPLE]], "boosters": bst, "ttl_s": MAP_PEOPLE_TTL, "now": int(now * 1000)}


def map_person(qs, ip=None):
    pid = (((qs or {}).get("id") or [""])[0]) if isinstance((qs or {}).get("id"), list) else str((qs or {}).get("id") or "")
    if not _MAP_ID_RE.match(pid): return 400, {"error": "bad id"}
    if ip and _limited("map_state", ip, MAP_STATE_PER_MIN): return 429, {"error": "slow down", "retry_after_s": 10}
    now = time.time()
    with _map_lock:
        _map_prune(now); v = _people.get(pid)
        if not v: return 404, {"error": "not found"}
        return 200, {"person": _pub_person(v, now, av=True)}


def _reset_map():   # tests
    global _boosters
    with _map_lock:
        _people.clear(); _boosters = []


def _hdr_ip(headers):
    h = headers or {}
    return h.get("cf-connecting-ip") or (h.get("x-forwarded-for") or "").split(",")[0].strip() or None


# ---------------------------------------------------------------- invitation-only gate (Dec 2 2026, Matt t90u/t91u)
# Without a valid signed bn_comms_invite cookie ONLY `GET /comms` (Coming Soon + code box) and `POST /comms/invite` work.
# Every other /comms* and /api/comms* route is refused (GET /comms/lab* redirects to /comms). The code lives only in the
# COMMS_INVITE_CODE environment variable; unset = fail closed.
import hmac, hashlib
from urllib.parse import parse_qs
GATE_ENABLED = True            # tests only
INVITE_COOKIE = "bn_comms_invite"
INVITE_TTL = 2592000
INVITE_FAIL_MAX = 10
INVITE_FAIL_WINDOW = 60
_inv_fails = {}
_inv_lock = threading.Lock()
GATE_HEADERS = {"X-Robots-Tag": "noindex, nofollow", "Cache-Control": "private, no-store"}


def _invite_code():
    return (os.environ.get("COMMS_INVITE_CODE") or "").strip()


def _invite_key(code):
    import comms_auth
    comms_auth._db()
    return hmac.new(comms_auth._secret, b"bn-comms-invite-v1|" + hashlib.sha256(code.encode()).digest(), hashlib.sha256).digest()


def _invite_sig(key, exp):
    return hmac.new(key, ("invite|%d" % exp).encode(), hashlib.sha256).hexdigest()


def _cookie_val(headers, name):
    for part in ((headers or {}).get("cookie") or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == name: return v
    return ""


def invite_ok(headers):
    if not GATE_ENABLED: return True
    code = _invite_code()
    if not code: return False
    try:
        exp_s, _, sig = _cookie_val(headers, INVITE_COOKIE).partition(".")
        exp = int(exp_s)
        if exp < time.time(): return False
        return hmac.compare_digest(sig, _invite_sig(_invite_key(code), exp))
    except Exception:
        return False


def _hdr_ip2(headers):
    h = headers or {}
    return h.get("cf-connecting-ip") or (h.get("x-forwarded-for") or "").split(",")[0].strip() or "?"


def invite_submit(data, ip=None, headers=None, raw=None):
    code = _invite_code()
    if not code:
        return 503, {"ok": False, "error": "invite_unavailable"}, "application/json", dict(GATE_HEADERS)
    ip = ip or _hdr_ip2(headers); now = time.time()
    with _inv_lock:
        L = [t for t in _inv_fails.get(ip, []) if now - t < INVITE_FAIL_WINDOW]
        _inv_fails[ip] = L
        if len(L) >= INVITE_FAIL_MAX:
            return 429, {"ok": False, "error": "too_many_attempts"}, "application/json", dict(GATE_HEADERS)
    sub = data.get("code") if isinstance(data, dict) else None
    if sub is None and raw:
        try: sub = (parse_qs(raw.decode("utf-8", "replace")).get("code") or [None])[0]
        except Exception: sub = None
    sub = str(sub or "").strip()[:256]
    a = hashlib.sha256(sub.encode()).digest(); b = hashlib.sha256(code.encode()).digest()
    if not (hmac.compare_digest(a, b) and sub):
        with _inv_lock: _inv_fails.setdefault(ip, []).append(now)
        return 401, {"ok": False, "error": "invalid_code"}, "application/json", dict(GATE_HEADERS)
    exp = int(now) + INVITE_TTL
    ck = "%s=%d.%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Lax" % (INVITE_COOKIE, exp, _invite_sig(_invite_key(code), exp), INVITE_TTL)
    if ((headers or {}).get("x-forwarded-proto") or "").lower() == "https": ck += "; Secure"
    h = dict(GATE_HEADERS); h["Set-Cookie"] = ck
    return 200, {"ok": True}, "application/json", h


def _is_comms_path(p):
    """Dec 4 2026 (Matt pt190u): /comms, accounts and message delivery sit behind the existing invitation cookie again.
    Only POST /comms/invite is open (GET /comms is handled separately and serves the invite page when locked)."""
    if p in OPEN_PATHS or (OPEN_PREFIXES and p.startswith(OPEN_PREFIXES)): return False
    return p == "/comms" or p.startswith("/comms/") or p == "/api/comms" or p.startswith("/api/comms/")


OPEN_PATHS = ("/comms/invite",)
OPEN_PREFIXES = ()


def _denied():
    return 403, {"error": "invite_required"}, "application/json", dict(GATE_HEADERS)


def handle_delete(path, data, ip=None, headers=None):
    p = (path or "").rstrip("/")
    if _is_comms_path(p) and not invite_ok(headers): return _denied()
    if p == "/comms/map/presence":
        code, body = map_presence_delete(data, ip=ip); return code, body, "application/json", dict(NO_STORE)
    if p == "/comms/map/boosters":
        code, body = map_booster_delete(data, ip=ip); return code, body, "application/json", dict(NO_STORE)
    return 404, {"error": "not found"}


def handle_get(path, qs, headers=None):
    p = (path or "").rstrip("/") or "/"
    if p == "/comms/lab" or p.startswith("/comms/lab/"):   # v1.0 lab retired (blank slate): its old sessions must not come back
        return 302, "", "text/plain", dict(GATE_HEADERS, Location="/comms")
    if p == "/comms":                                        # locked: existing invite page; unlocked: Comms 2.0
        if invite_ok(headers):
            import comms2
            return 200, comms2.page(real=True), "text/html", dict(GATE_HEADERS)
        return 200, _page(), "text/html", dict(GATE_HEADERS)
    if _is_comms_path(p) and not invite_ok(headers):
        return _denied()
    if p.startswith("/comms/auth/"):
        import comms_auth
        return comms_auth.handle_get(p, qs, headers)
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
    if p == "/comms/map/state":
        code, body = map_state(qs, ip=_hdr_ip(headers)); return code, body, "application/json", dict(NO_STORE)
    if p == "/comms/map/person":
        code, body = map_person(qs, ip=_hdr_ip(headers)); return code, body, "application/json", dict(NO_STORE)
    if p.startswith(ASSETS):
        return _asset(p[len(ASSETS):])
    if p.startswith("/api/comms/"):   # legacy alias (v1.0 first push)
        return _asset(p[len("/api/comms/"):])
    return 404, "Not found", "text/plain"


def handle_put(path, data, ip=None, qs=None, headers=None, raw=None):
    if _is_comms_path((path or "").rstrip("/")) and not invite_ok(headers): return _denied()
    import comms_auth
    return comms_auth.handle_put(path, data, headers, ip=ip)


def handle_post(path, data, ip=None, qs=None, headers=None, raw=None):
    p = (path or "").rstrip("/")
    if p == "/comms/invite": return invite_submit(data, ip=ip, headers=headers, raw=raw)
    if _is_comms_path(p) and not invite_ok(headers): return _denied()
    if p.startswith("/comms/auth/"):
        import comms_auth
        return comms_auth.handle_post(p, data, headers, ip=ip)
    if p in ("/api/comms/relay/send", "/comms/relay/send"):
        code, body = relay_send(data, ip=ip)
        return code, body, "application/json", dict(NO_STORE)
    if p == "/comms/map/presence":
        code, body = (map_presence_delete if isinstance(data, dict) and data.get("off") else map_presence)(data, ip=ip)
        return code, body, "application/json", dict(NO_STORE)
    if p == "/comms/map/boosters":
        code, body = map_booster_add(data, ip=ip)
        return code, body, "application/json", dict(NO_STORE)
    return 404, {"error": "not found"}
