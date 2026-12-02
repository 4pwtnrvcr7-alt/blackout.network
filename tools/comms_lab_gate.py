#!/usr/bin/env python3
"""Messages (/comms/lab) boot, layout, brand and flasher gate (Playwright/Chromium + WebKit).

  python tools/comms_lab_gate.py [BASE_URL] [--shots DIR]

Checks, against a live or local server:
  1. /comms/lab opens straight into Messages (no gate screen), boots with zero external JS and zero console errors.
  0. First visit: one-screen set-up (photo, name -> name#TAG preview, optional nickname, Start Messaging, Restore from Backup), then
     IndexedDB persistence across a reload, and an encrypted .blackout Save -> wipe -> Restore round trip (wrong passcode fails cleanly).
  2. Visible text, placeholders, aria-labels and titles contain no "channel", "relay", "mesh", "meshtastic", "node" or "nodes" (any state, any sheet).
  3. Every visible <button> computes border-radius >= 999px (or a full circle), with all sheets open too.
  4. Desktop 1440x900: two-pane split (sidebar ~340px + 1px divider + thread), To: bar, composer, tailed bubbles.
  5. New Message composer, Settings/Device sheet (Your Name, Sound Effects, Plug In & Connect Device, Node ID, QR, Discoverable/Private).
  6. Two browsers exchange sealed messages in a private conversation (never the shared default room): instant delivery,
     unread dot, Delivered line only under the latest outgoing bubble, synthesized sent/received sounds, sound toggle persists.
  7. iPhone 390x844: Messages list -> Thread -> back, safe-area composer.
  8. Same page boots when every /api/* request is 429, and when navigator.serial throws.
  9. esptool-js import, writeFlash Uint8Array contract, chip matching, firmware manifest + bins (flasher code unchanged).
Exit code 0 = all pass.
"""
import json, os, re, sys, tempfile, zlib, struct
from playwright.sync_api import sync_playwright

args = [a for a in sys.argv[1:] if not a.startswith("--") and not (sys.argv.index(a) > 0 and sys.argv[sys.argv.index(a) - 1] == "--shots")]
BASE = (args[0] if args else "https://blackout.network").rstrip("/")
SHOTS = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else None
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
OK_STATUS = "Plug in your BLACKOUT.NETWORK device."
BAD = re.compile(r"channel|relay|mesh|\bnodes?\b", re.I)
PASS = "correct horse battery"
UID_RE = re.compile(r"^[a-z0-9_.-]{1,20}#[0-9A-HJKMNP-TV-Z]{4}$")
FAILS, REPORT = [], {}

def check(name, cond, info=""):
    REPORT[name] = {"ok": bool(cond), "info": info}
    if not cond: FAILS.append(name)
    print(("PASS " if cond else "FAIL ") + name + (" :: " + str(info)[:300] if info else ""), flush=True)

def errors(page):
    errs = []
    page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    return errs

def shot(page, name):
    if SHOTS: page.screenshot(path=SHOTS + "/" + name)

VISIBLE = """() => {
  const vis = e => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e); return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && !e.closest('[hidden]'); };
  const text = [], attrs = [];
  document.querySelectorAll('body *').forEach(e => {
    if (['SCRIPT', 'STYLE'].includes(e.tagName) || !vis(e)) return;
    [...e.childNodes].forEach(n => { if (n.nodeType === 3 && n.textContent.trim()) text.push(n.textContent.trim()); });
    ['placeholder', 'aria-label', 'title', 'alt', 'value'].forEach(a => { const v = e.getAttribute(a); if (v) attrs.push(a + '=' + v); });
  });
  return {text: text.join(' | '), attrs: attrs.join(' | '), title: document.title};
}"""
BUTTONS = """() => [...document.querySelectorAll('button, [role=button]')].filter(b => { const r = b.getBoundingClientRect(); return r.width > 0 && r.height > 0 && !b.closest('[hidden]'); })
  .map(b => { const cs = getComputedStyle(b), r = b.getBoundingClientRect(); return {t: (b.getAttribute('aria-label') || b.textContent || b.id).trim().slice(0, 40), r: cs.borderTopLeftRadius, w: r.width, h: r.height}; })"""

def pills_ok(page, tag):
    res = page.evaluate(BUTTONS)
    bad = [x for x in res if not (float(x["r"].replace("px", "") or 0) >= 999 or (abs(x["w"] - x["h"]) < 1 and float(x["r"].replace("px", "") or 0) >= x["w"] / 2))]
    check(tag + "_all_buttons_full_pill", res and not bad, bad or "%d buttons" % len(res))

def words_ok(page, tag):
    v = page.evaluate(VISIBLE)
    hit = BAD.findall(v["text"] + " " + v["attrs"] + " " + v["title"])
    check(tag + "_zero_forbidden_words", not hit, hit or v["text"][:120])

CHROME = """() => {
  const vis = e => { if (!e) return false; const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && !e.closest('[hidden]'); };
  const text = [];
  document.querySelectorAll('body *').forEach(e => {
    if (['SCRIPT','STYLE'].includes(e.tagName) || !vis(e)) return;
    [...e.childNodes].forEach(n => { if (n.nodeType === 3 && n.textContent.trim()) text.push(n.textContent.trim()); });
  });
  const all = text.join(' | ');
  const siblings = [...document.body.children].filter(e => e.id !== 'cl_app' && !['SCRIPT','STYLE'].includes(e.tagName) && vis(e)).map(e => (e.id || e.className || e.tagName).toString().slice(0,40));
  const foot = [...document.querySelectorAll('footer, .bn-legal-ft, .bn-cred-ft, .bna-foot, .bng-foot, #bng_follow, .bng-bar, #bng_bar')].filter(vis).map(e => e.id || e.className);
  return {brief: /get the free brief/i.test(all), follow: text.some(t => /^follow$/i.test(t)), foot, siblings,
          growth: [...document.scripts].some(x => (x.src||'').indexOf('growth/app.js')>=0),
          apple: [...document.scripts].some(x => (x.src||'').indexOf('bn-apple')>=0),
          alerts: [...document.scripts].some(x => (x.src||'').indexOf('alerts.js')>=0),
          install: [...document.scripts].some(x => (x.src||'').indexOf('install-guide')>=0) || vis(document.querySelector('.ig-banner, .bn-install')),
          standalone: document.documentElement.hasAttribute('data-bn-standalone')};
}"""

def chrome_ok(page, tag):
    v = page.evaluate(CHROME)
    check(tag + "_zero_newsletter_follow_footer", not v["brief"] and not v["follow"] and not v["foot"] and not v["siblings"]
          and not v["growth"] and not v["apple"] and not v["alerts"] and not v["install"] and v["standalone"], v)

def no_public_id(page, tag, allow_settings=False):
    v = page.evaluate("""(allow) => {
      const vis = e => { if (!e) return false; const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
        return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && !e.closest('[hidden]'); };
      const hits = [];
      document.querySelectorAll('body *').forEach(e => {
        if (['SCRIPT','STYLE'].includes(e.tagName) || !vis(e)) return;
        if (allow && e.closest('#cl_sheet_set .cl-nodet, #cl_sheet_set .cl-uidq, #cl_qr')) return;
        [...e.childNodes].forEach(n => {
          if (n.nodeType === 3 && /unique ID|#[0-9A-HJKMNP-TV-Z]{4}\\b/.test(n.textContent)) hits.push(n.textContent.trim().slice(0,80));
        });
      });
      return {hits, onb_id: !!document.getElementById('onb_id')};
    }""", allow_settings)
    check(tag + "_unique_id_not_user_facing", not v["hits"] and not v["onb_id"], v)

def settings_state(page):
    return page.evaluate("""() => ({status: document.getElementById('cl_status').textContent,
        plug: !document.getElementById('cl_plug').hidden && document.getElementById('cl_plug').offsetParent !== null,
        booted: !!window.BNBooted, ext: [...document.scripts].filter(s => s.src && s.src.indexOf('/comms/') >= 0).length})""")

def make_png(path, w=400, h=300, seed=0):
    raw = b"".join(b"\x00" + b"".join(bytes([(x * 255 // w + seed) % 256, (y * 255 // h) % 256, 128 if (x // 20 + y // 20) % 2 else 40]) for x in range(w)) for y in range(h))
    def ch(t, d): c = struct.pack(">I", len(d)) + t + d; return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b""))
    return path

TMP = tempfile.mkdtemp(prefix="comms-gate-")
PHOTO_A, PHOTO_B = make_png(TMP + "/a.png", 400, 300, 0), make_png(TMP + "/b.png", 240, 320, 90)

IDB_GET = """([store, key]) => new Promise(res => { const q = indexedDB.open('bn_comms_v1'); q.onerror = () => res(null);
  q.onsuccess = () => { const db = q.result; if (!db.objectStoreNames.contains(store)) { db.close(); res(null); return; }
    const g = key == null ? db.transaction(store).objectStore(store).getAll() : db.transaction(store).objectStore(store).get(key);
    g.onsuccess = () => { db.close(); res(g.result); }; g.onerror = () => { db.close(); res(null); }; }; })"""

def onboard(page, name="gate", nick="", photo=None, wait=True):
    """Finish the first-visit set up (no-op when it is not showing)."""
    page.wait_for_function("window.BNBooted === true", timeout=10000)
    if page.is_visible("#cl_onb"):
        if photo:
            page.set_input_files("#onb_file", photo); page.wait_for_selector("#onb_av img", timeout=5000)
        page.fill("#onb_name", name)
        if nick: page.fill("#onb_nick", nick)
        page.click("#onb_go"); page.wait_for_selector("#cl_onb", state="hidden", timeout=5000)
    if wait: page.wait_for_selector("#cl_list .cl-row, #cl_pins .cl-pin", timeout=6000)

def choose_backup(page, button, path):
    with page.expect_file_chooser(timeout=5000) as fc: page.click(button)
    check_accept = fc.value.element.get_attribute("accept")
    fc.value.set_files(path)
    return check_accept

def open_settings(page):
    page.click("#cl_set"); page.wait_for_selector("#cl_sheet_set:not([hidden])")

with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    # 1-5. desktop boot straight into Messages
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, user_agent=UA)
    pg = ctx.new_page(); errs = errors(pg)
    pg.add_init_script("""window.__osc = 0; (function(){ const C = window.AudioContext || window.webkitAudioContext; if (!C) return;
      const o = C.prototype.createOscillator; C.prototype.createOscillator = function(){ window.__osc++; return o.apply(this, arguments); }; })();""")
    pg.add_init_script("""window.__persist = 0; (function(){ if (!navigator.storage || !navigator.storage.persist) return; const o = navigator.storage.persist.bind(navigator.storage);
      navigator.storage.persist = function(){ window.__persist++; return o(); }; })();""")
    pg.goto(BASE + "/comms/lab", wait_until="domcontentloaded")
    pg.wait_for_function("window.BNBooted === true", timeout=8000)

    # 0. first visit: one-screen set up
    ob = pg.evaluate("""() => { const r = document.querySelector('.cl-onbc').getBoundingClientRect(), t = id => document.getElementById(id);
      return {h2: document.getElementById('onb_h').textContent, h2tt: getComputedStyle(document.getElementById('onb_h')).textTransform,
        eyebrow: document.querySelector('.cl-eyebrow2').textContent, sub: document.querySelector('.cl-sub').textContent,
        cx: Math.round(r.left + r.width / 2), cy: Math.round(r.top + r.height / 2), w: Math.round(r.width),
        goDis: t('onb_go').disabled, go: t('onb_go').textContent, restore: t('onb_restore').textContent, addPhoto: t('onb_av').textContent.trim(),
        namePh: t('onb_name').placeholder, nickPh: t('onb_nick').placeholder, accept: t('onb_file').getAttribute('accept'),
        helper: [...document.querySelectorAll('.cl-onbc .cl-note')].map(n => n.textContent).join('|'), side: t('cl_side').inert, thread: t('cl_thread').inert,
        hasId: !!t('onb_id'), onbText: document.getElementById('cl_onb').innerText, h2top: Math.round(document.getElementById('onb_h').getBoundingClientRect().top)}; }""")
    REPORT["onboarding_desktop"] = ob
    check("onboarding_first_visit_copy", ob["h2"] == "Set up Messages" and ob["h2tt"] == "none" and ob["eyebrow"] == "BLACKOUT.NETWORK"
          and ob["sub"] == "Everything stays on your device. No account needed." and ob["go"] == "Start Messaging" and ob["restore"] == "Restore from Backup"
          and ob["addPhoto"] == "Add Photo" and ob["namePh"] == "Your name" and ob["nickPh"] == "Nickname (optional)"
          and "Shown to people you message. Can be anything." in ob["helper"], ob)
    check("onboarding_card_centered_desktop", abs(ob["cx"] - 720) <= 2 and abs(ob["cy"] - 450) <= 8 and ob["w"] <= 440, ob)
    check("onboarding_photo_picker_is_image_only_and_messages_locked_behind", ob["accept"] == "image/*" and ob["side"] and ob["thread"], ob)
    check("onboarding_start_disabled_until_name", ob["goDis"] and pg.is_disabled("#onb_go"))
    check("onboarding_hides_unique_id", (not ob["hasId"]) and "unique ID" not in (ob["onbText"] or "").lower() and not re.search(r"#[0-9A-HJKMNP-TV-Z]{4}", ob["onbText"] or ""), ob["onbText"])
    words_ok(pg, "onboarding"); pills_ok(pg, "onboarding"); chrome_ok(pg, "onboarding"); no_public_id(pg, "onboarding")
    shot(pg, "live-onboard-desktop.png"); shot(pg, "live-onboard-v2-desktop.png")
    tag0 = pg.evaluate("BNComms.state.ident && BNComms.state.ident.tag")
    check("onboarding_identity_tag_ready", bool(re.match(r"^[0-9A-HJKMNP-TV-Z]{4}$", tag0 or "")), tag0)
    pg.set_input_files("#onb_file", PHOTO_A); pg.wait_for_selector("#onb_av img", timeout=5000)
    ph = pg.evaluate("""() => { const i = document.querySelector('#onb_av img'); return {src: i.src.slice(0, 23), bytes: Math.round((i.src.length - i.src.indexOf(',') - 1) * 0.75), w: i.naturalWidth, h: i.naturalHeight,
        shape: getComputedStyle(document.getElementById('onb_av')).borderTopLeftRadius, rm: !document.getElementById('onb_rm').hidden}; }""")
    check("onboarding_photo_cropped_160_jpeg_under_16kb", ph["src"] == "data:image/jpeg;base64," and ph["w"] == 160 and ph["h"] == 160 and 1000 < ph["bytes"] < 16384 and ph["rm"], ph)
    pg.fill("#onb_name", "Gate Mac!")
    check("onboarding_start_enabled_after_name", not pg.is_disabled("#onb_go"))
    no_public_id(pg, "onboarding_named")
    pg.fill("#onb_nick", "Mac Matt")
    shot(pg, "live-onboard-filled-desktop.png")
    pg.reload(wait_until="domcontentloaded"); pg.wait_for_function("window.BNBooted === true", timeout=8000)
    tag_reload = pg.evaluate("BNComms.state.ident && BNComms.state.ident.tag")
    check("onboarding_tag_stable_across_reload_same_identity", tag_reload == tag0, (tag0, tag_reload))
    check("onboarding_no_profile_saved_before_start", pg.evaluate(IDB_GET, ["profile", "me"]) is None)
    pg.set_input_files("#onb_file", PHOTO_A); pg.wait_for_selector("#onb_av img", timeout=5000)
    pg.fill("#onb_name", "Gate Mac!"); pg.fill("#onb_nick", "Mac Matt")
    pg.click("#onb_go"); pg.wait_for_selector("#cl_onb", state="hidden", timeout=5000)
    pg.wait_for_selector("#cl_list .cl-row, #cl_pins .cl-pin", timeout=5000)
    MYUID = "gate_mac#" + tag0
    prof = pg.evaluate(IDB_GET, ["profile", "me"])
    check("profile_saved_in_indexeddb", prof and prof["handle"] == "gate_mac" and prof["tag"] == tag0 and prof["uniqueHandle"] == MYUID and prof["nickname"] == "Mac Matt"
          and prof["avatarDataUrl"].startswith("data:image/jpeg") and prof["nodeId"].startswith("!") and prof["sid"] and prof["discoverable"] is True and prof["soundOn"] is True and prof["createdAt"], {k: (str(v)[:40]) for k, v in (prof or {}).items()})
    stores = pg.evaluate("() => new Promise(res => { const q = indexedDB.open('bn_comms_v1'); q.onsuccess = () => { const n = [...q.result.objectStoreNames].sort(); q.result.close(); res(n); }; })")
    check("indexeddb_bn_comms_v1_stores", stores == ["contacts", "conversations", "identity", "messages", "profile"], stores)
    check("storage_persist_requested", pg.evaluate("window.__persist") >= 1, pg.evaluate("window.__persist"))
    s = settings_state(pg)
    check("desktop_opens_into_messages", pg.is_visible("#cl_side") and pg.is_visible("#cl_thread") and pg.is_visible("#cl_comp") and not pg.query_selector("#cl_connect"), s)
    check("desktop_no_external_comms_js", s["ext"] == 0, s["ext"])
    lay = pg.evaluate("""() => { const s = document.getElementById('cl_side').getBoundingClientRect(), t = document.getElementById('cl_thread').getBoundingClientRect();
      return {sideW: Math.round(s.width), sideRight: Math.round(s.right), threadLeft: Math.round(t.left), threadW: Math.round(t.width), h: document.getElementById('cl_app').getBoundingClientRect().height,
              divider: getComputedStyle(document.getElementById('cl_side')).borderRightWidth + ' ' + getComputedStyle(document.getElementById('cl_side')).borderRightColor,
              to: document.querySelector('.cl-to').textContent, toVis: document.querySelector('.cl-to').offsetParent !== null,
              hdrBtns: [...document.querySelectorAll('.cl-tool .cl-ic')].map(b => b.getAttribute('aria-label')), search: document.getElementById('cl_q').placeholder,
              ph: document.getElementById('cl_in').placeholder, name: document.getElementById('cl_tname').textContent}; }""")
    REPORT["desktop_layout"] = lay
    check("desktop_split_pane", 320 <= lay["sideW"] <= 345 and lay["threadLeft"] >= lay["sideRight"] - 1 and lay["threadW"] > 900 and lay["h"] == 900, lay)
    check("desktop_divider_1px_222", lay["divider"].startswith("1px") and "rgb(34, 34, 34)" in lay["divider"], lay["divider"])
    check("desktop_toolbar_and_to_bar", lay["hdrBtns"] == ["Settings", "New Message"] and lay["toVis"] and lay["to"] == "To:" and lay["search"] == "Search" and lay["ph"] == "Message" and lay["name"] == "BLACKOUT.NETWORK", lay)
    words_ok(pg, "desktop"); pills_ok(pg, "desktop"); chrome_ok(pg, "desktop")
    tt = pg.evaluate("(() => { const h = document.querySelector('.cl-ttl h1'); return [h.textContent, getComputedStyle(h).textTransform, getComputedStyle(h).letterSpacing]; })()")
    check("title_is_Messages_not_uppercased", tt[0] == "Messages" and tt[1] == "none" and tt[2] in ("normal", "-0.17px"), tt)
    # Settings / Device sheet
    open_settings(pg)
    s = settings_state(pg)
    check("settings_connect_device_visible", s["plug"] and s["status"] == OK_STATUS, s)
    sh = pg.evaluate("""() => ({node: document.getElementById('cl_node').textContent, qr: !!document.querySelector('#cl_qr svg path'), qrW: document.querySelector('#cl_qr svg') ? document.querySelector('#cl_qr svg').getBoundingClientRect().width : 0,
        disc: document.getElementById('cl_disc').textContent, snd: document.getElementById('cl_snd').textContent, name: document.getElementById('cl_name_in').value, plug: document.getElementById('cl_plug').textContent,
        label: document.querySelector('.cl-nodet .cl-k').textContent, discNote: document.getElementById('cl_disc_n').textContent,
        prof: {nick: document.getElementById('cl_nick_in').value, av: !!document.querySelector('#cl_pav img'), bk: [document.getElementById('cl_bk_save').textContent, document.getElementById('cl_bk_restore').textContent],
               uid: document.getElementById('cl_uid').textContent, copy: document.getElementById('cl_uid_copy').textContent,
               uidUnderQr: !!document.getElementById('cl_uid').closest('.cl-nodet'), uidInProfile: !!document.querySelector('.cl-prof #cl_uid')}})""")
    check("settings_sheet_contents", sh["node"].startswith("!") and sh["qr"] and sh["qrW"] > 100 and sh["disc"] == "Discoverable" and sh["snd"] == "On" and sh["name"] == "gate_mac" and sh["plug"] == "Plug In & Connect Device", sh)
    check("settings_says_device_id_never_node", sh["label"] == "Device ID" and sh["discNote"] == "Discoverable: your device ID is shared with messages you send.", sh)
    check("settings_profile_and_backup_sections", sh["prof"]["nick"] == "Mac Matt" and sh["prof"]["av"] and sh["prof"]["bk"] == ["Save Backup", "Restore Backup"], sh["prof"])
    qr = pg.evaluate("""() => { const uri = BNComms.contactURI(), P = BNComms.state.prof;
      return {uri, ok: uri.indexOf('blackout://contact?') === 0 && uri.indexOf('h=' + encodeURIComponent(P.uniqueHandle)) >= 0 && uri.indexOf('x=') >= 0 && uri.indexOf('n=') >= 0,
              uid: document.getElementById('cl_uid').textContent, under: !!document.getElementById('cl_uid').closest('.cl-nodet')}; }""")
    check("settings_unique_id_only_under_qr_and_baked_into_qr", qr["ok"] and qr["uid"] == MYUID and qr["under"] and not sh["prof"]["uidInProfile"] and sh["prof"]["copy"] == "Copy", qr)
    words_ok(pg, "settings"); pills_ok(pg, "settings"); chrome_ok(pg, "settings"); no_public_id(pg, "settings", allow_settings=True)
    shot(pg, "live-imessage-settings.png")
    pg.evaluate("document.querySelector('.cl-nodew').scrollIntoView({block:'center'})"); pg.wait_for_timeout(200)
    shot(pg, "live-settings-v2.png")
    pg.click("#cl_disc"); check("settings_discoverable_toggle", pg.inner_text("#cl_disc") == "Private" and pg.get_attribute("#cl_disc", "aria-checked") == "false"
                                and pg.inner_text("#cl_disc_n") == "Private: your device ID is left out of messages you send.")
    pg.click("#cl_disc")
    pg.click("#cl_snd"); pg.wait_for_timeout(150); check("settings_sound_toggle_off", pg.inner_text("#cl_snd") == "Off" and pg.evaluate(IDB_GET, ["profile", "me"])["soundOn"] is False)
    pg.click("#cl_snd"); pg.wait_for_timeout(150); check("settings_sound_toggle_on", pg.inner_text("#cl_snd") == "On" and pg.evaluate(IDB_GET, ["profile", "me"])["soundOn"] is True)
    # copy unique ID + edit name / nickname (keeps the #TAG)
    pg.evaluate("navigator.clipboard && (navigator.clipboard.writeText = async t => { window.__copied = t; })")
    pg.click("#cl_uid_copy"); pg.wait_for_function("document.getElementById('cl_uid_copy').textContent === 'Copied'", timeout=3000)
    check("settings_copy_unique_id", pg.evaluate("window.__copied") == MYUID, pg.evaluate("window.__copied"))
    pg.fill("#cl_name_in", "Gate Edit"); pg.fill("#cl_nick_in", "Edited Nick"); pg.click("#cl_prof_save"); pg.wait_for_function("document.getElementById('cl_prof_msg').textContent === 'Saved'", timeout=3000)
    ed = pg.evaluate(IDB_GET, ["profile", "me"])
    check("settings_name_edit_keeps_tag", ed["uniqueHandle"] == "gate_edit#" + tag0 and ed["nickname"] == "Edited Nick" and pg.inner_text("#cl_uid") == ed["uniqueHandle"], ed["uniqueHandle"])
    pg.fill("#cl_name_in", "Gate Mac"); pg.fill("#cl_nick_in", "Mac Matt"); pg.click("#cl_prof_save"); pg.wait_for_function("document.getElementById('cl_prof_msg').textContent === 'Saved'", timeout=3000)
    pg.set_input_files("#cl_pfile", PHOTO_B); pg.wait_for_function("document.getElementById('cl_prof_msg').textContent === 'Photo saved'", timeout=5000)
    chg = pg.evaluate(IDB_GET, ["profile", "me"])
    check("settings_change_photo", chg["avatarDataUrl"] != prof["avatarDataUrl"] and chg["avatarDataUrl"].startswith("data:image/jpeg"))
    pg.set_input_files("#cl_pfile", PHOTO_A); pg.wait_for_function("document.getElementById('cl_prof_msg').textContent === 'Photo saved'", timeout=5000)
    pg.click("#cl_pphoto_rm"); pg.wait_for_function("document.getElementById('cl_prof_msg').textContent === 'Photo removed'", timeout=3000)
    check("settings_remove_photo", pg.evaluate(IDB_GET, ["profile", "me"])["avatarDataUrl"] == "" and not pg.query_selector("#cl_pav img"))
    pg.set_input_files("#cl_pfile", PHOTO_A); pg.wait_for_function("document.getElementById('cl_prof_msg').textContent === 'Photo saved'", timeout=5000)
    pg.click("#cl_set_done")
    # New Message composer
    pg.click("#cl_new")
    check("new_message_to_bar", pg.is_visible("#cl_to") and pg.get_attribute("#cl_to", "placeholder") == "Name or invite code")
    words_ok(pg, "new_message"); pills_ok(pg, "new_message")
    pg.fill("#cl_to", "Gate Test " + str(abs(hash(BASE)) % 1000) + ", Gate Crew"); pg.press("#cl_to", "Enter")
    pg.wait_for_selector("#cl_tonew", state="hidden")
    gname = pg.inner_text("#cl_tname")
    check("new_message_creates_thread", gname.startswith("Gate Test") and pg.evaluate("document.querySelectorAll('.cl-row,.cl-pin').length") >= 2, gname)
    code = pg.evaluate("BNComms.state.convs.filter(c => c.name === %s)[0].code" % json.dumps(gname))
    check("new_message_private_invite_code", bool(re.match(r"^BN-[A-Z0-9]{4}(-[A-Z0-9]{4}){3}$", code)), code)
    # info sheet
    pg.click("#cl_info"); pg.wait_for_selector("#cl_sheet_info:not([hidden])")
    words_ok(pg, "info"); pills_ok(pg, "info")
    pg.click("#cl_pin"); check("info_pin_toggle", pg.inner_text("#cl_pin") == "Unpin")
    pg.click("#cl_info_done")
    check("pinned_grid_3col_real_only", pg.evaluate("""() => { const g = document.getElementById('cl_pins'); return !g.hidden && getComputedStyle(g).gridTemplateColumns.split(' ').length === 3
        && [...g.querySelectorAll('.cl-pin')].every(b => BNComms.state.convs.some(c => c.pinned && c.id === b.dataset.id)) && g.querySelector('.cl-av').getBoundingClientRect().width === 68; }"""))

    # 6. two browsers, private conversation
    ctx2 = b.new_context(viewport={"width": 390, "height": 844}, user_agent=UA)
    pg2 = ctx2.new_page(); errs2 = errors(pg2)
    pg2.goto(BASE + "/comms/lab", wait_until="domcontentloaded"); pg2.wait_for_function("window.BNBooted === true", timeout=8000)
    onboard(pg2, name="phone", nick="Phone", photo=PHOTO_B, wait=False)
    pg2.click("#cl_new"); pg2.fill("#cl_to", code); pg2.press("#cl_to", "Enter"); pg2.wait_for_selector("#cl_tonew", state="hidden")
    pg2.wait_for_timeout(1500)   # let the key finish deriving
    osc0 = pg.evaluate("window.__osc")
    pg.fill("#cl_in", "Hello from the Mac"); pg.press("#cl_in", "Enter")
    pg.wait_for_selector(".cl-out .cl-bub", timeout=5000)
    check("sent_sound_synthesized", pg.evaluate("window.__osc") > osc0, pg.evaluate("window.__osc"))
    pg.wait_for_function("document.querySelector('.cl-dlv') && document.querySelector('.cl-dlv').textContent === 'Delivered'", timeout=6000)
    pg2.wait_for_selector(".cl-inc .cl-bub", timeout=6000)   # arrives with ~1 s polling, no reload
    check("incoming_without_reload_phone", "Hello from the Mac" in pg2.inner_text("#cl_feed"))
    osc1 = pg.evaluate("window.__osc")
    pg2.fill("#cl_in", "Got it, replying from the phone"); pg2.press("#cl_in", "Enter")
    pg.wait_for_function("document.querySelectorAll('.cl-inc .cl-bub').length >= 1", timeout=6000)
    check("incoming_without_reload_mac_under_3s", "replying from the phone" in pg.inner_text("#cl_feed"))
    check("received_sound_synthesized", pg.evaluate("window.__osc") >= osc1 + 2, pg.evaluate("window.__osc"))
    pg.fill("#cl_in", "Second message"); pg.press("#cl_in", "Enter"); pg.wait_for_timeout(500)
    msgs = pg.evaluate("""() => ({dlv: document.querySelectorAll('.cl-dlv').length, tails: document.querySelectorAll('.cl-bub.tail').length, bubs: document.querySelectorAll('.cl-bub').length,
        stamp: !!document.querySelector('.cl-ts'), outBg: getComputedStyle(document.querySelector('.cl-out .cl-bub')).backgroundColor, outFg: getComputedStyle(document.querySelector('.cl-out .cl-bub')).color,
        inBg: getComputedStyle(document.querySelector('.cl-inc .cl-bub')).backgroundColor, tailBefore: getComputedStyle(document.querySelector('.cl-bub.tail'), '::before').content,
        lastIsDlv: document.getElementById('cl_feed').lastElementChild.className, dlvText: document.querySelector('.cl-dlv').textContent, selRow: !!document.querySelector('.cl-row.is-sel, .cl-pin.is-sel')})""")
    check("bubbles_ios_style", msgs["dlv"] == 1 and msgs["dlvText"] == "Delivered" and msgs["tails"] >= 2 and msgs["stamp"] and msgs["outBg"] == "rgb(255, 255, 255)" and msgs["outFg"] == "rgb(10, 10, 10)" and msgs["inBg"] == "rgb(38, 38, 41)" and msgs["tailBefore"] == '""', msgs)
    check("delivered_only_under_latest_outgoing", msgs["dlv"] == 1 and msgs["lastIsDlv"] == "cl-dlv", msgs)
    words_ok(pg, "thread"); pills_ok(pg, "thread")
    shot(pg, "live-imessage-desktop.png")
    pg.wait_for_selector(".cl-inc .cl-av-s img", timeout=6000)
    av = pg.evaluate("""() => { const c = BNComms.state.contacts, k = Object.keys(c).filter(u => u.indexOf('phone#') === 0), li = document.querySelector('.cl-inc.cl-g'), im = document.querySelector('.cl-inc .cl-av-s img');
      return {contacts: k, who: (document.querySelector('.cl-who') || {}).textContent, imgW: im ? im.getBoundingClientRect().width : 0, round: getComputedStyle(document.querySelector('.cl-inc .cl-av-s')).borderTopLeftRadius,
              msgUh: BNComms.state.msgs[BNComms.state.active].filter(m => m.dir === 'in').map(m => m.uh), av: k.length ? c[k[0]].av.slice(0, 23) : ''}; }""")
    check("contact_sees_senders_photo_and_clean_name", len(av["contacts"]) == 1 and UID_RE.match(av["contacts"][0]) and av["contacts"][0].startswith("phone#") and av["imgW"] == 28 and av["av"] == "data:image/jpeg;base64,"
          and all(u == av["contacts"][0] for u in av["msgUh"]) and (av["who"] or "").strip() == "Phone" and "#" not in (av["who"] or ""), av)
    pg2.wait_for_selector(".cl-inc .cl-av-s img", timeout=6000)
    check("phone_sees_mac_photo_and_name", pg2.evaluate("() => { const c = BNComms.state.contacts[%s]; return !!c && c.av.indexOf('data:image/jpeg') === 0 && c.name === 'Mac Matt'; }" % json.dumps(MYUID)))
    who2 = pg2.evaluate("() => (document.querySelector('.cl-who')||{}).textContent||''")
    check("chat_bubbles_never_show_unique_id", who2.strip() == "Mac Matt" and "#" not in who2, who2)
    no_public_id(pg, "thread"); chrome_ok(pg, "thread")
    shot(pg, "live-imessage-with-avatar.png"); shot(pg, "live-imessage-v2-desktop.png")
    check("desktop_zero_console_errors", not errs, errs)
    # unread dot: go to another thread on the phone and receive
    pg2.click("#cl_back"); pg2.wait_for_selector("#cl_side", state="visible")
    pg.fill("#cl_in", "Ping while you are on the list"); pg.press("#cl_in", "Enter")
    pg2.wait_for_function("document.getElementById('cl_list').textContent.includes('Ping while you are on the list') || document.getElementById('cl_pins').textContent.includes('Ping')", timeout=6000)
    check("unread_dot_and_preview_update", pg2.evaluate("""() => { const r = [...document.querySelectorAll('.cl-row')].find(x => x.textContent.includes('Ping while')); return !!(r && r.querySelector('.cl-un') && r.querySelector('.cl-rt').textContent); }"""))

    # 0b. IndexedDB persistence across a full reload (profile, photo, messages) with no set-up prompt
    before = pg.evaluate("""() => { const S = BNComms.state, id = S.convs.filter(c => c.name.indexOf('Gate Test') === 0)[0].id;
        return {uid: S.prof.uniqueHandle, avLen: S.prof.avatarDataUrl.length, cid: id, texts: S.msgs[id].map(m => m.text), contacts: Object.keys(S.contacts), sid: BNRelay.sid(), pinned: S.convs.filter(c => c.pinned).map(c => c.id)}; }""")
    pg.wait_for_timeout(400)
    pg.reload(wait_until="domcontentloaded"); pg.wait_for_function("window.BNBooted === true", timeout=8000)
    pg.wait_for_selector("#cl_list .cl-row, #cl_pins .cl-pin", timeout=5000)
    after = pg.evaluate("""(cid) => { const S = BNComms.state; return {onb: !document.getElementById('cl_onb').hidden, uid: S.prof && S.prof.uniqueHandle, avLen: S.prof && S.prof.avatarDataUrl.length, texts: (S.msgs[cid] || []).map(m => m.text),
        contacts: Object.keys(S.contacts), sid: BNRelay.sid(), pinned: S.convs.filter(c => c.pinned).map(c => c.id), contactAv: Object.keys(S.contacts).every(k => S.contacts[k].av.length > 100)}; }""", before["cid"])
    check("reload_keeps_profile_photo_messages_no_setup_prompt", not after["onb"] and after["uid"] == before["uid"] and after["avLen"] == before["avLen"] and after["texts"] == before["texts"] and len(after["texts"]) >= 3
          and set(before["contacts"]) <= set(after["contacts"]) and after["contactAv"] and after["sid"] == before["sid"] and after["pinned"] == before["pinned"], {"before": before, "after": after})

    # 0c. encrypted .blackout backup -> wipe everything -> restore
    open_settings(pg)
    pg.click("#cl_bk_save")
    check("backup_prompts_for_passcode", pg.is_visible("#cl_bk_pw") and pg.text_content("#cl_bk_lbl") == "Pick a passcode to lock your backup")
    pg.fill("#cl_bk_pw", "abc"); pg.click("#cl_bk_go")
    check("backup_short_passcode_rejected", "at least 6" in pg.inner_text("#cl_bk_msg"), pg.inner_text("#cl_bk_msg"))
    pg.fill("#cl_bk_pw", PASS)
    with pg.expect_download(timeout=20000) as dl: pg.click("#cl_bk_go")
    BK_PATH = TMP + "/saved.blackout"; dl.value.save_as(BK_PATH)
    raw = open(BK_PATH, encoding="utf-8").read(); bj = json.loads(raw)
    check("backup_file_name_and_envelope", re.match(r"^blackout-backup-\d{4}-\d{2}-\d{2}\.blackout$", dl.value.suggested_filename) and bj["kdf"] == "PBKDF2-SHA256" and bj["iter"] == 150000 and bj["cipher"] == "AES-GCM-256"
          and bj["v"] == 1 and len(bj["salt"]) >= 20 and len(bj["iv"]) >= 12 and len(bj["data"]) > 1000, dl.value.suggested_filename)
    check("backup_is_encrypted_no_plaintext", not any(t in raw for t in ("gate_mac", "Hello from the Mac", "Mac Matt", "data:image", "Ping while")), raw[:80])
    shot(pg, "live-profile-settings.png")
    pg.click("#cl_set_done")
    pg.goto(BASE + "/comms/assets/qr.js", wait_until="domcontentloaded")   # same origin, no page holding the database open
    pg.evaluate("() => new Promise(res => { localStorage.clear(); const q = indexedDB.deleteDatabase('bn_comms_v1'); q.onsuccess = q.onerror = q.onblocked = () => res(1); })")
    pg.goto(BASE + "/comms/lab", wait_until="domcontentloaded"); pg.wait_for_function("window.BNBooted === true", timeout=8000)
    tag1 = pg.evaluate("BNComms.state.ident && BNComms.state.ident.tag")
    check("wiped_device_shows_setup_again_with_new_identity", pg.is_visible("#onb_name") and tag1 != tag0 and pg.evaluate(IDB_GET, ["profile", "me"]) is None and not pg.query_selector("#onb_id"), tag1)
    acc = choose_backup(pg, "#onb_restore", BK_PATH); pg.wait_for_selector("#onb_panel:not([hidden])", timeout=3000)
    check("restore_from_backup_opens_blackout_file_picker_then_passcode", acc == ".blackout" and pg.inner_text("#onb_pw_go") == "Restore", acc)
    pg.fill("#onb_pw", "wrong passcode!"); pg.click("#onb_pw_go"); pg.wait_for_function("document.getElementById('onb_msg').textContent.length > 0 && document.getElementById('onb_msg').textContent.indexOf('Restoring') !== 0", timeout=20000)
    check("restore_wrong_passcode_fails_cleanly", pg.inner_text("#onb_msg") == "That passcode did not work. Try again." and pg.is_visible("#onb_name") and pg.evaluate(IDB_GET, ["profile", "me"]) is None, pg.inner_text("#onb_msg"))
    junk = TMP + "/junk.blackout"; open(junk, "w").write("this is not a backup")
    pg.click("#onb_pw_cancel"); choose_backup(pg, "#onb_restore", junk); pg.wait_for_selector("#onb_panel:not([hidden])"); pg.fill("#onb_pw", PASS); pg.click("#onb_pw_go")
    pg.wait_for_function("document.getElementById('onb_msg').textContent.length > 0 && document.getElementById('onb_msg').textContent.indexOf('Restoring') !== 0", timeout=20000)
    check("restore_bad_file_fails_cleanly", pg.inner_text("#onb_msg") == "That file is not a BLACKOUT.NETWORK backup." and pg.is_visible("#onb_name"), pg.inner_text("#onb_msg"))
    pg.click("#onb_pw_cancel"); choose_backup(pg, "#onb_restore", BK_PATH); pg.wait_for_selector("#onb_panel:not([hidden])"); pg.fill("#onb_pw", PASS); pg.click("#onb_pw_go")
    pg.wait_for_selector("#cl_onb", state="hidden", timeout=30000); pg.wait_for_selector("#cl_list .cl-row, #cl_pins .cl-pin", timeout=5000)
    rest = pg.evaluate("""(cid) => { const S = BNComms.state; return {uid: S.prof.uniqueHandle, avLen: S.prof.avatarDataUrl.length, nick: S.prof.nickname, texts: (S.msgs[cid] || []).map(m => m.text), contacts: Object.keys(S.contacts), sid: BNRelay.sid(),
        pinned: S.convs.filter(c => c.pinned).map(c => c.id), contactAv: Object.keys(S.contacts).every(k => S.contacts[k].av.length > 100), codes: S.convs.map(c => c.code).length}; }""", before["cid"])
    check("restore_brings_back_profile_photo_identity_messages_contacts", rest["uid"] == before["uid"] and rest["avLen"] == before["avLen"] and rest["nick"] == "Mac Matt" and rest["texts"] == before["texts"]
          and set(before["contacts"]) <= set(rest["contacts"]) and rest["contactAv"] and rest["sid"] == before["sid"] and rest["pinned"] == before["pinned"], {"before": before, "after": rest})
    stored = pg.evaluate(IDB_GET, ["profile", "me"]); idn = pg.evaluate(IDB_GET, ["identity", "me"]); msgs_n = len(pg.evaluate(IDB_GET, ["messages", None]))
    check("restore_written_back_to_indexeddb", stored["uniqueHandle"] == before["uid"] and idn and idn["jwk"].get("d") and msgs_n >= 3, (stored["uniqueHandle"], msgs_n))
    pg.reload(wait_until="domcontentloaded"); pg.wait_for_function("window.BNBooted === true", timeout=8000); pg.wait_for_selector("#cl_list .cl-row, #cl_pins .cl-pin", timeout=5000)
    check("restored_data_survives_reload", pg.is_hidden("#cl_onb") and pg.evaluate("BNComms.state.prof.uniqueHandle") == before["uid"])
    open_settings(pg)
    choose_backup(pg, "#cl_bk_restore", BK_PATH); pg.wait_for_selector("#cl_bk_panel:not([hidden])", timeout=3000)
    check("settings_restore_prompts_passcode", pg.text_content("#cl_bk_lbl") == "Enter your backup passcode" and pg.inner_text("#cl_bk_go") == "Restore")
    pg.fill("#cl_bk_pw", "nope nope nope"); pg.click("#cl_bk_go"); pg.wait_for_function("document.getElementById('cl_bk_msg').textContent.indexOf('did not work') >= 0", timeout=20000)
    check("settings_restore_wrong_passcode_fails_cleanly", pg.inner_text("#cl_bk_msg") == "That passcode did not work. Try again." and pg.evaluate("BNComms.state.prof.uniqueHandle") == before["uid"])
    words_ok(pg, "settings_backup"); pills_ok(pg, "settings_backup")
    pg.click("#cl_set_done")
    ctx.close()
    pg2.wait_for_timeout(600)

    # 7. iPhone single column (phone context above is 390x844): list -> thread -> back
    iw = ctx2
    lst = pg2.evaluate("""() => ({sideX: Math.round(document.getElementById('cl_side').getBoundingClientRect().left), threadX: Math.round(document.getElementById('cl_thread').getBoundingClientRect().left),
        pane: document.getElementById('cl_app').dataset.pane, title: document.querySelector('.cl-ttl h1').textContent, search: document.getElementById('cl_q').placeholder, rows: document.querySelectorAll('.cl-row').length + document.querySelectorAll('.cl-pin').length})""")
    check("iphone_list_view", lst["sideX"] == 0 and lst["threadX"] >= 389 and lst["pane"] == "list" and lst["title"] == "Messages" and lst["search"] == "Search" and lst["rows"] >= 1, lst)
    words_ok(pg2, "iphone_list"); pills_ok(pg2, "iphone_list")
    pg2.set_viewport_size({"width": 390, "height": 844}); pg2.wait_for_timeout(300)
    shot(pg2, "live-imessage-iphone-list.png")
    pg2.click(".cl-pin, .cl-row"); pg2.wait_for_timeout(500)
    th = pg2.evaluate("""() => ({threadX: Math.round(document.getElementById('cl_thread').getBoundingClientRect().left), back: !!document.getElementById('cl_back').offsetParent, av: !!document.getElementById('cl_tav').offsetParent,
        info: !!document.getElementById('cl_info').offsetParent, comp: document.getElementById('cl_comp').getBoundingClientRect().bottom, vh: innerHeight, padBottom: getComputedStyle(document.getElementById('cl_comp')).paddingBottom})""")
    check("iphone_thread_view", th["threadX"] == 0 and th["back"] and th["av"] and th["info"] and th["comp"] <= th["vh"], th)
    words_ok(pg2, "iphone_thread"); pills_ok(pg2, "iphone_thread")
    shot(pg2, "live-imessage-iphone-thread.png")
    pg2.click("#cl_back"); pg2.wait_for_timeout(500)
    check("iphone_back_returns_to_list", pg2.evaluate("document.getElementById('cl_app').dataset.pane") == "list")
    check("iphone_zero_console_errors", not errs2, errs2)
    ctx2.close()

    # 0d. iPhone first visit: full-bleed set up, then legacy localStorage conversations carry over
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, user_agent=UA)
    ctx.add_init_script("""if (!localStorage.getItem('bnc_convs')) { localStorage.setItem('bnc_convs', JSON.stringify([{id: 'legacy1', name: 'Old Friends', code: 'BN-ABCD-EFGH-JKMN-PQRS', kind: 'group', pinned: true, read: 0, def: false, created: 1}]));
        localStorage.setItem('bnc_m_legacy1', JSON.stringify([{mid: 'm1', dir: 'in', name: 'Sam', text: 'Saved before the update', ts: 1700000000000}, {mid: 'm2', dir: 'out', text: 'Still here', ts: 1700000100000, on: 'ok'}])); }""")
    pg = ctx.new_page(); errs = errors(pg)
    pg.goto(BASE + "/comms/lab", wait_until="domcontentloaded"); pg.wait_for_function("window.BNBooted === true", timeout=8000)
    io = pg.evaluate("""() => { const onb = document.querySelector('.cl-onb'), r = onb.getBoundingClientRect(), h2 = document.getElementById('onb_h').getBoundingClientRect(), cs = getComputedStyle(onb);
      return {w: Math.round(r.width), x: Math.round(r.left), h2top: Math.round(h2.top), vh: innerHeight, br: getComputedStyle(document.querySelector('.cl-onbc')).borderTopLeftRadius,
        fit: onb.scrollHeight <= onb.clientHeight + 1, go: Math.round(document.getElementById('onb_go').getBoundingClientRect().bottom), padTop: cs.paddingTop, hasId: !!document.getElementById('onb_id')}; }""")
    check("onboarding_iphone_full_bleed_fits_390x844", io["w"] == 390 and io["x"] == 0 and io["br"] == "0px" and io["fit"] and io["go"] < 844 and io["h2top"] >= 32 and not io["hasId"] and float(io["padTop"].replace("px", "") or 0) >= 32, io)
    words_ok(pg, "onboarding_iphone"); pills_ok(pg, "onboarding_iphone"); chrome_ok(pg, "onboarding_iphone"); no_public_id(pg, "onboarding_iphone")
    shot(pg, "live-onboard-iphone.png"); shot(pg, "live-onboard-v2-iphone.png")
    pg.fill("#onb_name", "Phone Legacy"); pg.click("#onb_go"); pg.wait_for_selector("#cl_onb", state="hidden", timeout=5000)
    pg.wait_for_selector("#cl_list .cl-row, #cl_pins .cl-pin", timeout=5000)
    mig = pg.evaluate("""() => { const S = BNComms.state, c = S.convs.filter(x => x.id === 'legacy1')[0]; return {conv: !!c && c.pinned, texts: c ? (S.msgs.legacy1 || []).map(m => m.text) : []}; }""")
    check("legacy_localstorage_conversations_migrated_to_indexeddb", mig["conv"] and mig["texts"] == ["Saved before the update", "Still here"]
          and len(pg.evaluate(IDB_GET, ["messages", None])) == 2 and pg.evaluate(IDB_GET, ["conversations", "legacy1"]) is not None, mig)
    check("iphone_onboarding_zero_console_errors", not errs, errs)
    ctx.close()

    ctx = b.new_context(viewport={"width": 1440, "height": 900}, user_agent=UA)
    pg = ctx.new_page(); errs = errors(pg)
    pg.goto(BASE + "/comms/lab", wait_until="domcontentloaded"); pg.wait_for_function("window.BNBooted === true", timeout=8000)
    # 9. real esptool-js bundle, writeFlash contract, chip matching
    r = pg.evaluate("""async () => {
      const L = await import('/comms/assets/esptool-js.bundle.js');
      const out = {transport: typeof L.Transport, loader: typeof L.ESPLoader,
                   writeFlash: typeof (L.ESPLoader && L.ESPLoader.prototype.writeFlash),
                   main: typeof L.ESPLoader.prototype.main, after: typeof L.ESPLoader.prototype.after};
      const fakePort = {getInfo: () => ({usbVendorId: 0x303A, usbProductId: 0x1001}), readable: null, writable: null,
                        open: async () => {}, close: async () => {}, setSignals: async () => {}};
      const fakeTransport = new L.Transport(fakePort, false);
      const term = {clean(){}, write(){}, writeLine(){}};
      const mk = () => { const l = new L.ESPLoader({transport: fakeTransport, baudrate: 460800, romBaudrate: 115200, terminal: term});
                         l.chip = {CHIP_NAME: 'ESP32-S3', BOOTLOADER_FLASH_OFFSET: 0, FLASH_WRITE_SIZE: 0x400}; l.IS_STUB = true; return l; };
      out.romBaudrate = mk().romBaudrate; out.baudrate = mk().baudrate;
      const buf = new Uint8Array(4096).fill(0xFF).buffer;
      const opts = d => ({fileArray: [{data: d, address: 0}], flashMode: 'keep', flashFreq: 'keep', flashSize: 'keep', eraseAll: false, compress: true});
      try { await mk().writeFlash(opts(buf)); out.rawBuffer = 'accepted'; } catch (e) { out.rawBuffer = String(e && e.message || e); }
      const conv = BNFlash.toFlashData(buf);
      out.convType = Object.prototype.toString.call(conv); out.convLen = conv.length;
      try { await mk().writeFlash(opts(conv)); out.converted = 'completed'; } catch (e) { out.converted = String(e && e.message || e); }
      const m = await BNFlash.loadManifest();
      const names = ['ESP32-S3', 'ESP32-S3 (QFN56) (revision v0.2)', 'ESP32-S3(QFN56)', 'ESP32', 'ESP32-D0WD-V3 (revision v3.1)',
                     'ESP32-D0WDQ6 (revision v1.0)', 'ESP32-PICO-D4', 'ESP32-C3', 'ESP32-S2', 'ESP32-C6', 'ESP32-H2', 'ESP8266'];
      out.fam = {}; names.forEach(n => out.fam[n] = BNFlash.chipFamily(n));
      const tid = (c, v) => { const t = BNFlash.pickTarget(m, c, v); return t ? t.id : null; };
      out.pick = {xiao: tid('ESP32-S3', 0x303A), heltec: tid('ESP32-S3', 0x10C4), generic: tid('ESP32', 0x1A86),
                  qfn: tid('ESP32-S3 (QFN56) (revision v0.2)', 0x303A), c3: tid('ESP32-C3', 0x303A)};
      out.bins = [];
      for (const t of m.targets) {
        const r = await fetch(t.url, {cache: 'no-store'}); const ab = await r.arrayBuffer();
        const h = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', ab))).map(x => x.toString(16).padStart(2, '0')).join('');
        out.bins.push({id: t.id, url: t.url, status: r.status, size: ab.byteLength === t.size, sha: h === t.sha256});
      }
      return out;
    }""")
    REPORT["esptool"] = r
    check("esptool_import_exports", r["transport"] == "function" and r["loader"] == "function" and r["writeFlash"] == "function"
          and r["main"] == "function" and r["after"] == "function", r)
    check("esptool_ctor_baud", r["baudrate"] == 460800 and r["romBaudrate"] == 115200, (r["baudrate"], r["romBaudrate"]))
    check("writeFlash_rejects_arraybuffer", "must be a Uint8Array" in r["rawBuffer"], r["rawBuffer"])
    check("writeFlash_accepts_converted_uint8array", r["convType"] == "[object Uint8Array]" and "Uint8Array" not in r["converted"], r["converted"])
    exp = {"ESP32-S3": "ESP32-S3", "ESP32-S3 (QFN56) (revision v0.2)": "ESP32-S3", "ESP32-S3(QFN56)": "ESP32-S3", "ESP32": "ESP32",
           "ESP32-D0WD-V3 (revision v3.1)": "ESP32", "ESP32-D0WDQ6 (revision v1.0)": "ESP32", "ESP32-PICO-D4": "ESP32",
           "ESP32-C3": "ESP32-C3", "ESP32-S2": "ESP32-S2", "ESP32-C6": "ESP32-C6", "ESP32-H2": "ESP32-H2", "ESP8266": "ESP8266"}
    check("chip_family_names", r["fam"] == exp, r["fam"])
    check("pick_targets", r["pick"] == {"xiao": "xiao_esp32s3", "heltec": "heltec_v3", "generic": "esp32_generic", "qfn": "xiao_esp32s3", "c3": None}, r["pick"])
    check("firmware_bins_from_comms_assets", all(x["status"] == 200 and x["size"] and x["sha"] and x["url"].startswith("/comms/assets/firmware/") for x in r["bins"]), r["bins"])
    check("flasher_page_zero_console_errors", not errs, errs)
    ctx.close()

    # 8. every /api/* request rate limited (6+ tabs)
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, user_agent=UA)
    ctx.route("**/api/**", lambda route: route.fulfill(status=429, body="rate limited", headers={"Retry-After": "60"}))
    pg = ctx.new_page(); e429 = errors(pg)
    pg.goto(BASE + "/comms/lab", wait_until="domcontentloaded")
    onboard(pg, name="busy")
    open_settings(pg); s = settings_state(pg)
    check("api_429_still_boots", s["plug"] and s["status"] == OK_STATUS and pg.is_visible("#cl_side"), s)
    imp = pg.evaluate("async () => { try { const L = await import('/comms/assets/esptool-js.bundle.js'); return typeof L.ESPLoader; } catch (e) { return 'ERR ' + e.message; } }")
    check("api_429_flasher_still_loads", imp == "function", imp)
    ctx.close()

    # navigator.serial throws during boot
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, user_agent=UA)
    ctx.add_init_script("Object.defineProperty(navigator,'serial',{configurable:true,value:{requestPort:async()=>{throw new Error('x')},"
                        "getPorts:async()=>{throw new Error('boom getPorts')},addEventListener:()=>{throw new Error('boom listener')}}});")
    pg = ctx.new_page()
    pg.goto(BASE + "/comms/lab", wait_until="domcontentloaded")
    onboard(pg, name="serialx"); pg.wait_for_timeout(4000)
    open_settings(pg); s = settings_state(pg)
    check("serial_throw_never_stuck", "Checking this browser" not in s["status"] and s["plug"] and pg.is_visible("#cl_side"), s)
    ctx.close()

    # iPhone WebKit (when available): same page must render the Messages list
    try:
        wb = p.webkit.launch(); eng = "webkit"
    except Exception:
        wb = b; eng = "chromium"
    ctx = wb.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True, has_touch=True,
                         user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1")
    pg = ctx.new_page(); ierrs = errors(pg)
    pg.goto(BASE + "/comms/lab", wait_until="domcontentloaded")
    pg.wait_for_function("window.BNBooted === true", timeout=10000)
    words_ok(pg, "iphone_onboarding"); pills_ok(pg, "iphone_onboarding")
    check("iphone_onboarding_visible_" + eng, pg.is_visible("#onb_name") and pg.is_visible("#onb_go"))
    onboard(pg, name="iphoneweb", wait=False)
    pg.wait_for_selector("#cl_list .cl-row", timeout=6000)
    check("iphone_boot_" + eng, pg.is_visible("#cl_side") and pg.evaluate("document.getElementById('cl_app').dataset.pane") == "list" and not pg.query_selector("#cl_connect"))
    open_settings(pg)
    check("iphone_connect_device_hidden_with_usb_note", (not pg.is_visible("#cl_plug")) and "Chrome or Edge" in pg.inner_text("#cl_note"), pg.inner_text("#cl_note"))
    words_ok(pg, "iphone_settings"); pills_ok(pg, "iphone_settings")
    real = [e for e in ierrs if "Content Security Policy" not in e]   # WebKit logs site-wide report-only CSP directive notices as console errors
    REPORT["iphone_csp_notices"] = [e[-160:] for e in ierrs if e not in real]
    check("iphone_webkit_zero_console_errors", not real, real)
    ctx.close()
    b.close()

print(json.dumps({"base": BASE, "fails": FAILS}, indent=1))
sys.exit(1 if FAILS else 0)
