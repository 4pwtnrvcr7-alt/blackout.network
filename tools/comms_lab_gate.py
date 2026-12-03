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
  6b. v3: live character count (500 / 180 with a USB radio), in-chat photos (canvas shrink, encrypted send, IndexedDB, lightbox),
      double-click / double-tap Tapback round trip, inline reply quote + scroll-to-original, swipe-right reply, swipe-left times, scroll physics,
      offline photo notice.
  6c. Comms Map: toolbar Map button, vendored map library, dark tiles, Share Location (Off by default, Approximate / Exact) + presence API,
      person card + Message (sealed invite), + Add Booster create / render / persist / remove, All / People / Boosters filters.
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
    page.on("console", lambda m: errs.append(m.text) if m.type == "error" and not (re.search(r"\b(401|409)\b", m.text) and "/comms/auth/" in (m.location.get("url") or "")) else None)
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

RUN = "".join(__import__("random").choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(5))
def uname(name):
    return (re.sub(r"[^a-z0-9_.-]", "", name.lower().replace(" ", "_"))[:13] or "gate") + "-" + RUN

def onboard(page, name="gate", nick="", photo=None, wait=True):
    """Finish the first-visit Create Account (no-op when it is not showing). Username = name + a per-run suffix, so live runs never collide."""
    page.wait_for_function("window.BNBooted === true", timeout=10000)
    if page.is_visible("#cl_onb"):
        if photo:
            page.set_input_files("#onb_file", photo); page.wait_for_selector("#onb_av img", timeout=5000)
        page.fill("#onb_name", uname(name)); page.fill("#onb_pw1", PASS + " 1")
        if nick: page.fill("#onb_nick", nick)
        page.click("#onb_go"); page.wait_for_selector("#cl_onb", state="hidden", timeout=15000)
    if wait: page.wait_for_selector("#cl_list .cl-row, #cl_pins .cl-pin", timeout=6000)

def choose_backup(page, button, path):
    with page.expect_file_chooser(timeout=5000) as fc: page.click(button)
    check_accept = fc.value.element.get_attribute("accept")
    fc.value.set_files(path)
    return check_accept

def open_settings(page):
    page.click("#cl_set"); page.wait_for_selector("#cl_sheet_set:not([hidden])")


IDB_PUT = """([store, key, val]) => new Promise(res => { const q = indexedDB.open('bn_comms_v1'); q.onerror = () => res(false);
  q.onsuccess = () => { const db = q.result, t = db.transaction(store, 'readwrite'); t.objectStore(store).put(val, key); t.oncomplete = () => { db.close(); res(true); }; t.onerror = () => { db.close(); res(false); }; }; })"""
ACCT_KEY = """() => new Promise(res => { const q = indexedDB.open('bn_comms_v1'); q.onsuccess = () => { const g = q.result.transaction('profile').objectStore('profile').get('acct');
  g.onsuccess = () => { const r = g.result || {}; q.result.close(); res({user: r.user || '', hasAuth: !!r.auth, cryptoKey: typeof CryptoKey !== 'undefined' && r.vkey instanceof CryptoKey, extractable: r.vkey ? r.vkey.extractable : null, raw: !!r.vraw}); }; }; })"""

def auth_e2e(browser, eng, ua, mobile):
    """Username + Password: Create Account (photo) -> conversation + message -> Sign Out -> Sign In (same + brand-new context) restores everything."""
    T = eng + "_auth"; U = uname("e2e-" + eng); PW1 = PASS + " one"; PW2 = PASS + " two"
    vp = {"width": 390, "height": 844} if mobile else {"width": 1280, "height": 800}
    kw = dict(viewport=vp, user_agent=ua)
    if mobile: kw.update(device_scale_factor=2, is_mobile=True, has_touch=True)
    def newp():
        c = browser.new_context(**kw); pg = c.new_page(); er = []
        pg.on("console", lambda m: er.append(m.text) if m.type == "error" and not (re.search(r"\b(401|409)\b", m.text) and "/comms/auth/" in (m.location.get("url") or "")) and "Content Security Policy" not in m.text else None)
        pg.on("pageerror", lambda e: er.append("pageerror: " + str(e)))
        pg.goto(BASE + "/comms/lab", wait_until="domcontentloaded"); pg.wait_for_function("window.BNBooted === true", timeout=12000)
        return c, pg, er
    def signin(pg, u, pw):
        pg.click("#onb_t_in"); pg.fill("#onb_iu", u); pg.fill("#onb_ip", pw); pg.click("#onb_in_go")
        pg.wait_for_selector("#cl_onb", state="hidden", timeout=25000)
        pg.wait_for_selector("#cl_list .cl-row, #cl_pins .cl-pin", timeout=8000)
    def snap(pg):
        return pg.evaluate("""() => { const S = BNComms.state, ms = []; S.convs.forEach(c => (S.msgs[c.id] || []).forEach(m => ms.push(m.text)));
          return {handle: S.prof && S.prof.handle, nick: S.prof && S.prof.nickname, av: !!(S.prof && S.prof.avatarDataUrl), avLen: S.prof ? (S.prof.avatarDataUrl || '').length : 0, tag: S.ident && S.ident.tag,
                  convs: S.convs.map(c => c.name), msgs: ms, contacts: Object.keys(S.contacts).length}; }""")
    def synced(pg, t=20000):
        pg.wait_for_function("(() => { const a = BNComms.acct(); return a.state === 'on' && !a.dirty && a.pushed > 0; })()", timeout=t)
    # 1. Create Account with username + password + photo
    c1, p1, e1 = newp()
    p1.set_input_files("#onb_file", PHOTO_A); p1.wait_for_selector("#onb_av img", timeout=5000)
    p1.fill("#onb_name", U.upper()); p1.fill("#onb_pw1", PW1); p1.fill("#onb_nick", "E2E Nick")
    p1.click("#onb_go"); p1.wait_for_selector("#cl_onb", state="hidden", timeout=30000)
    p1.wait_for_selector("#cl_list .cl-row, #cl_pins .cl-pin", timeout=8000)
    s1 = snap(p1)
    check(T + "_create_account_lowercases_username_and_keeps_photo", s1["handle"] == U and s1["nick"] == "E2E Nick" and s1["av"], s1)
    k = p1.evaluate(ACCT_KEY); REPORT[T + "_key_storage"] = k
    check(T + "_vault_key_stored_locally_and_non_extractable_or_raw_fallback", k["user"] == U and k["hasAuth"] and ((k["cryptoKey"] and k["extractable"] is False) or k["raw"]), k)
    # 2. conversation + message
    p1.click("#cl_new"); p1.fill("#cl_to", "Vault Friends"); p1.press("#cl_to", "Enter"); p1.wait_for_selector("#cl_tonew", state="hidden")
    p1.wait_for_timeout(1200); p1.fill("#cl_in", "Vault hello " + RUN); p1.press("#cl_in", "Enter")
    p1.wait_for_selector(".cl-out .cl-bub", timeout=6000)
    synced(p1)
    a1 = p1.evaluate("BNComms.acct()"); check(T + "_auto_sync_pushed_after_changes", a1["state"] == "on" and not a1["dirty"] and a1["pushed"] > 0, a1)
    # 3. settings: account state, forbidden words, pills
    if mobile: p1.click("#cl_back"); p1.wait_for_timeout(300)
    open_settings(p1)
    st = p1.inner_text("#cl_acct_s")
    check(T + "_settings_shows_encrypted_sync_on", st == "Encrypted Sync On \u00b7 " + U and p1.is_visible("#cl_acct_chg") and p1.is_visible("#cl_acct_out") and not p1.is_visible("#cl_acct_setf"), st)
    words_ok(p1, T + "_settings"); pills_ok(p1, T + "_settings")
    # 4. Sign Out (inline confirmation) -> local data gone
    p1.click("#cl_acct_out"); check(T + "_sign_out_needs_confirmation", p1.inner_text("#cl_acct_out") == "Tap Again to Sign Out")
    p1.click("#cl_acct_out"); p1.wait_for_function("document.readyState === 'complete'", timeout=15000)
    p1.wait_for_function("window.BNBooted === true", timeout=15000); p1.wait_for_selector("#cl_onb:not([hidden])", timeout=10000)
    left = p1.evaluate(IDB_GET, ["profile", "me"]); left2 = p1.evaluate(IDB_GET, ["profile", "acct"]); left3 = p1.evaluate(IDB_GET, ["messages", None])
    check(T + "_sign_out_clears_local_session", left is None and left2 is None and not left3, [left is None, left2 is None, len(left3 or [])])
    # 5. wrong password, then Sign In with the same username + password restores everything
    p1.click("#onb_t_in"); p1.fill("#onb_iu", U); p1.fill("#onb_ip", "wrong " + PW1); p1.click("#onb_in_go")
    p1.wait_for_function("document.getElementById('onb_msg').textContent.length > 0", timeout=15000)
    check(T + "_wrong_password_generic", p1.inner_text("#onb_msg") == "Incorrect username or password.", p1.inner_text("#onb_msg"))
    shot(p1, "auth-%s-signin.png" % eng)
    signin(p1, U, PW1)
    s2 = snap(p1)
    check(T + "_sign_in_restores_profile_avatar_identity_conversations_messages", s2["handle"] == U and s2["nick"] == "E2E Nick" and s2["av"] and s2["avLen"] == s1["avLen"] and s2["tag"] == s1["tag"]
          and "Vault Friends" in s2["convs"] and ("Vault hello " + RUN) in s2["msgs"], s2)
    check(T + "_zero_console_errors_session1", not e1, e1)
    # 6. brand-new browser context (empty IndexedDB) signs in with the same username + password
    c2, p2, e2 = newp()
    check(T + "_fresh_context_starts_signed_out", p2.is_visible("#cl_onb"))
    signin(p2, U.upper(), PW1)
    s3 = snap(p2)
    check(T + "_fresh_context_sign_in_restores_everything", s3["handle"] == U and s3["av"] and s3["tag"] == s1["tag"] and "Vault Friends" in s3["convs"] and ("Vault hello " + RUN) in s3["msgs"], s3)
    # page reload stays signed in (session in IndexedDB)
    p2.reload(wait_until="domcontentloaded"); p2.wait_for_function("window.BNBooted === true", timeout=12000); p2.wait_for_selector("#cl_list .cl-row, #cl_pins .cl-pin", timeout=8000)
    a2 = p2.evaluate("BNComms.acct()"); check(T + "_reload_stays_signed_in", a2["user"] == U and not p2.is_visible("#cl_onb"), a2)
    # 7. an edit auto-syncs (debounced) and shows up on the next sign in
    open_settings(p2); p2.fill("#cl_nick_in", "Edited Nick"); p2.click("#cl_prof_save"); p2.wait_for_function("document.getElementById('cl_prof_msg').textContent === 'Saved'", timeout=3000)
    p2.wait_for_function("(() => { const a = BNComms.acct(); return a.dirty || a.state !== 'on' || a.pushed > 0; })()", timeout=4000)
    p2.wait_for_timeout(2500); synced(p2)
    # 8. Change Password
    p2.click("#cl_acct_chg"); p2.fill("#cl_acct_op", "not it"); p2.fill("#cl_acct_np2", PW2); p2.click("#cl_acct_pgo")
    p2.wait_for_function("document.getElementById('cl_acct_m').textContent.length > 0 && document.getElementById('cl_acct_m').textContent !== 'Changing\u2026'", timeout=20000)
    check(T + "_change_password_wrong_current_rejected", p2.inner_text("#cl_acct_m") == "Your current password is not right.", p2.inner_text("#cl_acct_m"))
    p2.fill("#cl_acct_op", PW1); p2.click("#cl_acct_pgo")
    p2.wait_for_function("document.getElementById('cl_acct_m').textContent === 'Password changed.'", timeout=20000)
    shot(p2, "auth-%s-settings.png" % eng)
    p2.click("#cl_acct_out"); p2.click("#cl_acct_out"); p2.wait_for_selector("#cl_onb:not([hidden])", timeout=20000)
    p2.click("#onb_t_in"); p2.fill("#onb_iu", U); p2.fill("#onb_ip", PW1); p2.click("#onb_in_go")
    p2.wait_for_function("document.getElementById('onb_msg').textContent.length > 0", timeout=15000)
    check(T + "_old_password_no_longer_works", p2.inner_text("#onb_msg") == "Incorrect username or password.", p2.inner_text("#onb_msg"))
    signin(p2, U, PW2)
    s4 = snap(p2)
    check(T + "_new_password_works_and_synced_edit_restored", s4["nick"] == "Edited Nick" and "Vault Friends" in s4["convs"] and s4["tag"] == s1["tag"], s4)
    check(T + "_zero_console_errors_session2", not e2, e2)
    words_ok(p2, T + "_after_sign_in"); pills_ok(p2, T + "_after_sign_in")
    # 9. duplicate username is refused
    c3, p3, e3 = newp()
    p3.fill("#onb_name", U); p3.fill("#onb_pw1", "another password"); p3.click("#onb_go")
    p3.wait_for_function("document.getElementById('onb_msg').textContent.length > 0", timeout=15000)
    check(T + "_duplicate_username_refused", p3.inner_text("#onb_msg") == "That username is taken." and p3.is_visible("#cl_onb"), p3.inner_text("#onb_msg"))
    # 10. legacy local-only profile can claim a username without losing data
    c4, p4, e4 = newp(); L = uname("legacy-" + eng)
    ident = p4.evaluate("BNComms.state.ident")
    prof = {"handle": L, "tag": ident["tag"], "uniqueHandle": L + "#" + ident["tag"], "nickname": "", "avatarDataUrl": "", "nodeId": "!abcd1234", "sid": "abcd1234", "discoverable": True, "soundOn": True, "createdAt": 1}
    p4.evaluate(IDB_PUT, ["profile", "me", prof]); p4.reload(wait_until="domcontentloaded"); p4.wait_for_function("window.BNBooted === true", timeout=12000)
    p4.wait_for_selector("#cl_list .cl-row, #cl_pins .cl-pin", timeout=8000); open_settings(p4)
    check(T + "_legacy_profile_shows_local_only_and_set_password", p4.inner_text("#cl_acct_s") == "Local Only" and p4.is_visible("#cl_acct_setf") and p4.inner_text("#cl_acct_set") == "Set Sign-In Password" and not p4.is_visible("#cl_acct_out"), p4.inner_text("#cl_acct_s"))
    p4.fill("#cl_acct_np", PW1); p4.click("#cl_acct_set")
    p4.wait_for_function("document.getElementById('cl_acct_s').textContent.indexOf('Encrypted Sync On') === 0", timeout=25000)
    check(T + "_legacy_claim_enables_sync_keeps_data", p4.inner_text("#cl_acct_s") == "Encrypted Sync On \u00b7 " + L and snap(p4)["handle"] == L, p4.inner_text("#cl_acct_s"))
    shot(p4, "auth-%s-legacy.png" % eng)
    check(T + "_zero_console_errors_session3", not e3 and not e4, [e3, e4])
    for c in (c1, c2, c3, c4): c.close()
    # 11. visual: Create Account / Sign In at a desktop or phone size
    c5, p5, e5 = newp()
    pills_ok(p5, T + "_create_view"); words_ok(p5, T + "_create_view")
    p5.click("#onb_t_in"); pills_ok(p5, T + "_signin_view"); words_ok(p5, T + "_signin_view")
    c5.close()

IPHONE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    if "--auth-only" in sys.argv:   # quick loop: only the Username + Password E2E, Chromium then WebKit
        PHOTO_A = TMP_A = tempfile.mkdtemp() + "/a.png"; make_png(PHOTO_A, 400, 300, 1)
        auth_e2e(b, "chromium", UA, False); wk = p.webkit.launch(); auth_e2e(wk, "webkit", IPHONE_UA, True)
        print(json.dumps({"base": BASE, "fails": FAILS}, indent=1)); sys.exit(1 if FAILS else 0)
    # 1-5. desktop boot straight into Messages
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, user_agent=UA)
    pg = ctx.new_page(); errs = errors(pg)
    pg.add_init_script("""window.__osc = 0; (function(){ const C = window.AudioContext || window.webkitAudioContext; if (!C) return;
      const o = C.prototype.createOscillator; C.prototype.createOscillator = function(){ window.__osc++; return o.apply(this, arguments); }; })();""")
    pg.add_init_script("""window.__persist = 0; (function(){ if (!navigator.storage || !navigator.storage.persist) return; const o = navigator.storage.persist.bind(navigator.storage);
      navigator.storage.persist = function(){ window.__persist++; return o(); }; })();""")
    pg.goto(BASE + "/comms/lab", wait_until="domcontentloaded")
    pg.wait_for_function("window.BNBooted === true", timeout=8000)

    # 0. first visit: Create Account / Sign In (Username + Password)
    MYH = uname("gate_mac")
    ob = pg.evaluate("""() => { const r = document.querySelector('.cl-onbc').getBoundingClientRect(), t = id => document.getElementById(id), vis = id => { const e = t(id), b = e.getBoundingClientRect(); return !e.hidden && b.width > 0; };
      return {h2: t('onb_h').textContent, h2tt: getComputedStyle(t('onb_h')).textTransform, eyebrow: document.querySelector('.cl-eyebrow2').textContent,
        cx: Math.round(r.left + r.width / 2), cy: Math.round(r.top + r.height / 2), w: Math.round(r.width),
        seg: [t('onb_t_new').textContent, t('onb_t_in').textContent], segTop: t('onb_t_new').getBoundingClientRect().top < t('onb_name').getBoundingClientRect().top,
        go: t('onb_go').textContent, goType: t('onb_go').type, restore: t('onb_restore').textContent, addPhoto: t('onb_av').textContent.trim(),
        u: ['name', 'autocomplete', 'autocapitalize', 'autocorrect', 'spellcheck', 'placeholder'].map(a => t('onb_name').getAttribute(a)),
        p: ['name', 'type', 'autocomplete', 'placeholder'].map(a => t('onb_pw1').getAttribute(a)), dn: t('onb_nick').placeholder, accept: t('onb_file').getAttribute('accept'),
        formAuto: [t('onb_f_new').getAttribute('autocomplete'), t('onb_f_in').getAttribute('autocomplete')], showBtn: t('onb_show').textContent,
        inVisible: vis('onb_f_in'), priv: document.querySelector('.cl-priv').textContent, side: t('cl_side').inert, thread: t('cl_thread').inert,
        hasId: !!t('onb_id'), onbText: t('cl_onb').innerText}; }""")
    REPORT["onboarding_desktop"] = ob
    check("onboarding_create_account_copy", ob["h2"] == "Messages" and ob["h2tt"] == "none" and ob["eyebrow"] == "BLACKOUT.NETWORK" and ob["seg"] == ["Create Account", "Sign In"] and ob["segTop"]
          and ob["go"] == "Create Account" and ob["goType"] == "submit" and ob["restore"] == "Restore from Backup" and ob["addPhoto"] == "Add Photo"
          and ob["priv"] == "No email or phone number. Your account is encrypted on this device." and ob["dn"] == "Display Name (optional)" and ob["showBtn"] == "Show" and not ob["inVisible"], ob)
    check("onboarding_autofill_attributes", ob["u"] == ["username", "username", "none", "off", "false", "Username"] and ob["p"] == ["password", "password", "new-password", "Password (8+ characters)"] and ob["formAuto"] == ["on", "on"], ob)
    check("onboarding_card_centered_desktop", abs(ob["cx"] - 720) <= 2 and abs(ob["cy"] - 450) <= 8 and ob["w"] <= 440, ob)
    check("onboarding_photo_picker_is_image_only_and_messages_locked_behind", ob["accept"] == "image/*" and ob["side"] and ob["thread"], ob)
    words_ok(pg, "onboarding"); pills_ok(pg, "onboarding"); chrome_ok(pg, "onboarding"); no_public_id(pg, "onboarding")
    check("onboarding_hides_unique_id", (not ob["hasId"]) and "unique ID" not in (ob["onbText"] or "").lower() and not re.search(r"#[0-9A-HJKMNP-TV-Z]{4}", ob["onbText"] or ""), ob["onbText"])
    shot(pg, "live-onboard-desktop.png")
    pg.click("#onb_t_in"); pg.wait_for_timeout(100)
    si = pg.evaluate("""() => { const t = id => document.getElementById(id); return {go: t('onb_in_go').textContent, type: t('onb_in_go').type, newHidden: t('onb_f_new').hidden,
        u: ['name', 'autocomplete', 'autocapitalize', 'autocorrect', 'placeholder'].map(a => t('onb_iu').getAttribute(a)), p: ['name', 'type', 'autocomplete'].map(a => t('onb_ip').getAttribute(a)),
        pressed: [t('onb_t_new').getAttribute('aria-pressed'), t('onb_t_in').getAttribute('aria-pressed')]}; }""")
    check("onboarding_sign_in_tab_autofill_attributes", si["go"] == "Sign In" and si["type"] == "submit" and si["newHidden"] and si["u"] == ["username", "username", "none", "off", "Username"]
          and si["p"] == ["password", "password", "current-password"] and si["pressed"] == ["false", "true"], si)
    words_ok(pg, "onboarding_signin"); pills_ok(pg, "onboarding_signin"); shot(pg, "live-onboard-signin-desktop.png")
    pg.fill("#onb_iu", "nobody-" + RUN); pg.fill("#onb_ip", "wrong password"); pg.click("#onb_in_go")
    pg.wait_for_function("document.getElementById('onb_msg').textContent.length > 0", timeout=15000)
    check("sign_in_wrong_password_generic_message", pg.inner_text("#onb_msg") == "Incorrect username or password.", pg.inner_text("#onb_msg"))
    pg.click("#onb_t_new")
    tag0 = pg.evaluate("BNComms.state.ident && BNComms.state.ident.tag")
    check("onboarding_identity_tag_ready", bool(re.match(r"^[0-9A-HJKMNP-TV-Z]{4}$", tag0 or "")), tag0)
    pg.set_input_files("#onb_file", PHOTO_A); pg.wait_for_selector("#onb_av img", timeout=5000)
    ph = pg.evaluate("""() => { const i = document.querySelector('#onb_av img'); return {src: i.src.slice(0, 23), bytes: Math.round((i.src.length - i.src.indexOf(',') - 1) * 0.75), w: i.naturalWidth, h: i.naturalHeight,
        shape: getComputedStyle(document.getElementById('onb_av')).borderTopLeftRadius, rm: !document.getElementById('onb_rm').hidden}; }""")
    check("onboarding_photo_cropped_160_jpeg_under_16kb", ph["src"] == "data:image/jpeg;base64," and ph["w"] == 160 and ph["h"] == 160 and 1000 < ph["bytes"] < 16384 and ph["rm"], ph)
    pg.fill("#onb_name", MYH); pg.fill("#onb_pw1", PASS + " 1")
    pg.click("#onb_show"); check("onboarding_password_show_hide", pg.get_attribute("#onb_pw1", "type") == "text" and pg.inner_text("#onb_show") == "Hide")
    pg.click("#onb_show")
    pg.wait_for_function("document.getElementById('onb_uhint').textContent.length > 0", timeout=8000)
    check("onboarding_username_hint_available", pg.inner_text("#onb_uhint") == "Username is available.", pg.inner_text("#onb_uhint"))
    no_public_id(pg, "onboarding_named")
    pg.fill("#onb_nick", "Mac Matt")
    shot(pg, "live-onboard-filled-desktop.png")
    pg.reload(wait_until="domcontentloaded"); pg.wait_for_function("window.BNBooted === true", timeout=8000)
    tag_reload = pg.evaluate("BNComms.state.ident && BNComms.state.ident.tag")
    check("onboarding_tag_stable_across_reload_same_identity", tag_reload == tag0, (tag0, tag_reload))
    check("onboarding_no_profile_saved_before_start", pg.evaluate(IDB_GET, ["profile", "me"]) is None)
    pg.fill("#onb_name", MYH); pg.fill("#onb_pw1", PASS + " 1")
    pg.fill("#onb_pw1", "short"); pg.click("#onb_go"); pg.wait_for_timeout(300)
    check("create_account_short_password_rejected", "at least 8" in pg.inner_text("#onb_msg") and pg.is_visible("#cl_onb"), pg.inner_text("#onb_msg"))
    pg.fill("#onb_pw1", PASS + " 1")
    pg.set_input_files("#onb_file", PHOTO_A); pg.wait_for_selector("#onb_av img", timeout=5000)
    pg.fill("#onb_nick", "Mac Matt")
    pg.click("#onb_go"); pg.wait_for_selector("#cl_onb", state="hidden", timeout=20000)
    pg.wait_for_selector("#cl_list .cl-row, #cl_pins .cl-pin", timeout=5000)
    MYUID = MYH + "#" + tag0
    prof = pg.evaluate(IDB_GET, ["profile", "me"])
    check("profile_saved_in_indexeddb", prof and prof["handle"] == MYH and prof["tag"] == tag0 and prof["uniqueHandle"] == MYUID and prof["nickname"] == "Mac Matt"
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
    check("desktop_toolbar_and_to_bar", lay["hdrBtns"] == ["Settings", "Map", "New Message"] and lay["toVis"] and lay["to"] == "To:" and lay["search"] == "Search" and lay["ph"] == "Message" and lay["name"] == "BLACKOUT.NETWORK", lay)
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
    check("settings_sheet_contents", sh["node"].startswith("!") and sh["qr"] and sh["qrW"] > 100 and sh["disc"] == "Discoverable" and sh["snd"] == "On" and sh["name"] == MYH and sh["plug"] == "Plug In & Connect Device", sh)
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
    pg.fill("#cl_name_in", MYH); pg.fill("#cl_nick_in", "Mac Matt"); pg.click("#cl_prof_save"); pg.wait_for_function("document.getElementById('cl_prof_msg').textContent === 'Saved'", timeout=3000)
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
    av = pg.evaluate("""(pre) => { const c = BNComms.state.contacts, k = Object.keys(c).filter(u => u.indexOf(pre) === 0), li = document.querySelector('.cl-inc.cl-g'), im = document.querySelector('.cl-inc .cl-av-s img');
      return {contacts: k, who: (document.querySelector('.cl-who') || {}).textContent, imgW: im ? im.getBoundingClientRect().width : 0, round: getComputedStyle(document.querySelector('.cl-inc .cl-av-s')).borderTopLeftRadius,
              msgUh: BNComms.state.msgs[BNComms.state.active].filter(m => m.dir === 'in').map(m => m.uh), av: k.length ? c[k[0]].av.slice(0, 23) : ''}; }""", uname("phone") + "#")
    check("contact_sees_senders_photo_and_clean_name", len(av["contacts"]) == 1 and UID_RE.match(av["contacts"][0]) and av["contacts"][0].startswith(uname("phone") + "#") and av["imgW"] == 28 and av["av"] == "data:image/jpeg;base64,"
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

    # 6b. v3 iMessage set: live character count, in-chat photos, Tapback reactions, inline replies, swipe-left times, scroll physics
    pg2.click("#cl_list .cl-row:has-text('Ping while')"); pg2.wait_for_selector("#cl_feed .cl-inc .cl-bub", timeout=5000)
    pg.fill("#cl_in", "x" * 14)
    cnt = pg.evaluate("() => { const c = document.getElementById('cl_cnt'); return {t: c.textContent, vis: !c.hidden && c.offsetParent !== null, max: document.getElementById('cl_in').maxLength, warn: c.classList.contains('is-warn')}; }")
    check("char_counter_live_14_of_500", cnt["t"] == "14 / 500" and cnt["vis"] and cnt["max"] == 500 and not cnt["warn"], cnt)
    pg.fill("#cl_in", "y" * 485)
    w1 = pg.evaluate("() => [document.getElementById('cl_cnt').textContent, document.getElementById('cl_cnt').className]")
    pg.fill("#cl_in", "z" * 640)
    w2 = pg.evaluate("() => [document.getElementById('cl_cnt').textContent, document.getElementById('cl_cnt').className, document.getElementById('cl_in').value.length, getComputedStyle(document.getElementById('cl_cnt')).color]")
    check("char_counter_warns_near_limit_and_enforces_500", w1[0] == "485 / 500" and "is-warn" in w1[1] and w2[0] == "500 / 500" and "is-max" in w2[1] and w2[2] == 500, (w1, w2))
    radio = pg.evaluate("""() => { const S = BNComms.state; S.link = {send: async () => ({}), close: async () => {}, on: () => {}}; S.dev = {node_id: '!gate', fw: '1.0.0', radio: 'ok'};
        const i = document.getElementById('cl_in'); i.value = 'r'.repeat(14); i.dispatchEvent(new Event('input')); const a = [document.getElementById('cl_cnt').textContent, i.maxLength];
        i.value = 'r'.repeat(300); i.dispatchEvent(new Event('input')); const b = [document.getElementById('cl_cnt').textContent, i.value.length];
        S.link = null; S.dev = null; i.value = ''; i.dispatchEvent(new Event('input')); return {a, b, after: [document.getElementById('cl_cnt').hidden, i.maxLength]}; }""")
    check("char_counter_switches_to_180_with_usb_radio", radio["a"] == ["14 / 180", 180] and radio["b"] == ["180 / 180", 180] and radio["after"] == [True, 500], radio)
    check("char_counter_hidden_when_empty", pg.evaluate("document.getElementById('cl_cnt').hidden"))
    # photo: + button left of the bar, canvas shrink, preview with remove pill, encrypted send, render, IndexedDB, lightbox
    lay3 = pg.evaluate("""() => { const p = document.getElementById('cl_photo').getBoundingClientRect(), i = document.getElementById('cl_in').getBoundingClientRect();
        return {left: p.right <= i.left + 1, round: getComputedStyle(document.getElementById('cl_photo')).borderTopLeftRadius, w: p.width, h: p.height, accept: document.getElementById('cl_mfile').getAttribute('accept'), label: document.getElementById('cl_photo').getAttribute('aria-label')}; }""")
    check("photo_plus_button_left_of_message_bar", lay3["left"] and lay3["round"] == "9999px" and abs(lay3["w"] - lay3["h"]) < 1 and lay3["accept"] == "image/*" and lay3["label"] == "Add Photo", lay3)
    BIG = make_png(TMP + "/big.png", 1600, 1200, 30)
    pg.set_input_files("#cl_mfile", BIG); pg.wait_for_selector("#cl_att:not([hidden]) #cl_att_im img", timeout=8000)
    pv = pg.evaluate("""() => new Promise(res => { const a = BNComms.state.att, im = new Image(); im.onload = () => res({len: a.length, w: im.naturalWidth, h: im.naturalHeight, jpeg: a.indexOf('data:image/jpeg;base64,') === 0,
        rm: !document.getElementById('cl_att_x').hidden && getComputedStyle(document.getElementById('cl_att_x')).borderTopLeftRadius}); im.src = a; })""")
    check("photo_compressed_on_canvas_720px_jpeg_under_28kb", pv["jpeg"] and max(pv["w"], pv["h"]) <= 720 and pv["w"] == 720 and pv["len"] <= 38000 and pv["rm"] == "9999px", pv)
    pg.click("#cl_att_x"); check("photo_preview_remove_pill", pg.is_hidden("#cl_att") and not pg.evaluate("BNComms.state.att"))
    pg.set_input_files("#cl_mfile", PHOTO_A); pg.wait_for_selector("#cl_att:not([hidden]) #cl_att_im img", timeout=8000)
    pg.fill("#cl_in", "Photo from the Mac"); pg.press("#cl_in", "Enter")
    pg.wait_for_selector(".cl-out .cl-media img", timeout=6000)
    pg2.wait_for_selector(".cl-inc .cl-media img", timeout=8000)
    ph2 = pg2.evaluate("""async () => { const S = BNComms.state, m = S.msgs[S.active].filter(x => x.img).slice(-1)[0], im = document.querySelector('.cl-inc .cl-media img'), r = im.getBoundingClientRect();
        return {src: im.src.slice(0, 23), text: m && m.text, img: m && m.img.length, w: Math.round(r.width), cap: document.getElementById('cl_feed').textContent.includes('Photo from the Mac'),
                radius: getComputedStyle(document.querySelector('.cl-inc .cl-media')).borderTopLeftRadius, mid: m && m.mid}; }""")
    stored = [r for r in (pg2.evaluate(IDB_GET, ["messages", None]) or []) if r.get("mid") == ph2.get("mid")]
    check("photo_received_encrypted_rendered_in_media_bubble", ph2["src"] == "data:image/jpeg;base64," and ph2["text"] == "Photo from the Mac" and ph2["cap"] and ph2["w"] > 100 and ph2["radius"] == "18px", ph2)
    check("photo_saved_in_indexeddb_both_sides", len(stored) == 1 and stored[0].get("img", "").startswith("data:image/jpeg") and any(r.get("img") for r in pg.evaluate(IDB_GET, ["messages", None]) or []), len(stored))
    pg2.click(".cl-inc .cl-media"); pg2.wait_for_selector("#cl_lb:not([hidden]) #cl_lb_im img", timeout=3000)
    lb = pg2.evaluate("() => ({bg: getComputedStyle(document.getElementById('cl_lb')).backgroundColor, close: document.getElementById('cl_lb_x').textContent, r: getComputedStyle(document.getElementById('cl_lb_x')).borderTopLeftRadius})")
    check("photo_tap_opens_fullscreen_monochrome_lightbox", lb["close"] == "Close" and lb["r"] == "9999px" and lb["bg"].startswith("rgba(0, 0, 0"), lb)
    words_ok(pg2, "lightbox"); pills_ok(pg2, "lightbox")
    pg2.click("#cl_lb_x"); check("lightbox_close_pill", pg2.is_hidden("#cl_lb"))
    # Tapback: double-click (desktop) and double-tap -> bar with 6 reactions + Reply; badge; encrypted react event both ways
    tgt = pg2.locator(".cl-inc .cl-bub:not(.cl-media)").filter(has_text="Ping while you are on the list").last
    tgt.dblclick(); pg2.wait_for_selector("#cl_tbw:not([hidden])", timeout=3000)
    tb = pg2.evaluate("() => ({labels: [...document.querySelectorAll('#cl_tb .cl-tbb')].map(b => b.getAttribute('aria-label')), keys: [...document.querySelectorAll('#cl_tb .cl-tbb')].map(b => b.dataset.e), reply: document.getElementById('cl_tb_reply').textContent.trim(), dim: document.getElementById('cl_feed').classList.contains('has-tb')})")
    check("tapback_bar_six_reactions_plus_reply", tb["labels"] == ["Heart", "Like", "Dislike", "Laugh", "Emphasize", "Question"]
          and tb["keys"] == ["\u2764\ufe0f", "\U0001f44d", "\U0001f44e", "\U0001f602", "!!", "?"] and tb["reply"] == "Reply" and tb["dim"], tb)
    words_ok(pg2, "tapback"); pills_ok(pg2, "tapback")
    pg2.click("#cl_tb [aria-label=Like]")
    pg.wait_for_selector(".cl-out .cl-tbk[aria-label='Reactions: Like']", timeout=8000)
    r1 = pg.evaluate("""() => { const S = BNComms.state, m = S.msgs[S.active].filter(x => x.text === 'Ping while you are on the list')[0]; return {reacts: m && m.reacts, badge: !!document.querySelector('.cl-out .cl-tbk svg')}; }""")
    mine2 = pg2.evaluate("() => { const S = BNComms.state, m = S.msgs[S.active].filter(x => x.text === 'Ping while you are on the list')[0]; return m && m.reacts; }")
    check("tapback_round_trip_live_to_other_browser", r1["badge"] and list((r1["reacts"] or {}).values()) == ["\U0001f44d"] and "me" not in (r1["reacts"] or {}) and mine2 == {"me": "\U0001f44d"}, (r1, mine2))
    idb_r = [r for r in pg.evaluate(IDB_GET, ["messages", None]) if r.get("text") == "Ping while you are on the list"]
    check("tapback_persists_in_indexeddb", idb_r and list((idb_r[0].get("reacts") or {}).values()) == ["\U0001f44d"], idb_r and idb_r[0].get("reacts"))
    tgt.dblclick(); pg2.wait_for_selector("#cl_tbw:not([hidden]) .cl-tbb.is-on[aria-label=Like]", timeout=3000)
    pg2.click("#cl_tb [aria-label=Like]")
    pg.wait_for_function("!document.querySelector('.cl-out .cl-tbk')", timeout=8000)
    check("tapback_toggles_off_live", pg.evaluate("() => { const S = BNComms.state, m = S.msgs[S.active].filter(x => x.text === 'Ping while you are on the list')[0]; return !m.reacts || !Object.keys(m.reacts).length; }"))
    pg.locator(".cl-inc .cl-bub").filter(has_text="Got it, replying from the phone").last.dblclick(); pg.wait_for_selector("#cl_tbw:not([hidden])", timeout=3000)
    pg.click("#cl_tb [aria-label=Heart]")
    pg2.wait_for_selector(".cl-out .cl-tbk[aria-label='Reactions: Heart']", timeout=8000)
    check("tapback_desktop_double_click_heart_reaches_phone", pg.is_visible(".cl-inc .cl-tbk.is-mine"))
    # inline reply: Reply pill -> banner -> reply_to in the sealed payload -> quoted pill -> tap scrolls + pulses the original
    tgt.dblclick(); pg2.wait_for_selector("#cl_tbw:not([hidden])"); pg2.click("#cl_tb_reply")
    rb = pg2.evaluate("() => ({vis: !document.getElementById('cl_rpb').hidden, k: document.querySelector('.cl-rpbk').textContent, t: document.getElementById('cl_rpb_t').textContent, tb: document.getElementById('cl_tbw').hidden, x: getComputedStyle(document.getElementById('cl_rpb_x')).borderTopLeftRadius})")
    check("reply_banner_replying_to_name_preview_cancel_pill", rb["vis"] and rb["k"].startswith("Replying to ") and rb["t"] == "Ping while you are on the list" and rb["tb"] and rb["x"] == "9999px", rb)
    words_ok(pg2, "reply_banner"); pills_ok(pg2, "reply_banner")
    pg2.fill("#cl_in", "Inline reply from the phone"); pg2.press("#cl_in", "Enter")
    pg.wait_for_selector(".cl-inc .cl-q", timeout=8000)
    rq = pg.evaluate("""() => { const q = [...document.querySelectorAll('.cl-inc .cl-q')].slice(-1)[0], S = BNComms.state, m = S.msgs[S.active].filter(x => x.text === 'Inline reply from the phone')[0];
        return {q: q.textContent, goto: q.dataset.goto, rt: m && m.reply_to, next: (() => { const k = [...q.parentElement.children]; const bw = q.parentElement.querySelector('.cl-bw'); return bw && k.indexOf(bw) > k.indexOf(q) ? 'cl-bw' : ''; })(), r: getComputedStyle(q).borderTopLeftRadius}; }""")
    orig_mid = pg.evaluate("() => { const S = BNComms.state; return S.msgs[S.active].filter(x => x.text === 'Ping while you are on the list')[0].mid; }")
    check("reply_renders_quoted_pill_above_reply_bubble", "Ping while you are on the list" in rq["q"] and rq["goto"] == orig_mid and rq["rt"] and rq["rt"]["mid"] == orig_mid and "cl-bw" in (rq["next"] or "") and rq["r"] == "9999px", rq)
    pg.evaluate("document.getElementById('cl_feed').scrollTop = document.getElementById('cl_feed').scrollHeight")
    pg.click(".cl-inc .cl-q >> nth=-1"); pg.wait_for_timeout(250)
    hl = pg.evaluate("(mid) => { const h = document.querySelector('.cl-m.is-hl'); return {mid: h && h.dataset.mid, anim: h ? getComputedStyle(h.querySelector('.cl-bub')).animationName : ''}; }", orig_mid)
    check("reply_quote_tap_scrolls_to_original_and_pulses", hl["mid"] == orig_mid and hl["anim"] == "clhl", hl)
    # swipe right on one bubble = reply (desktop pointer drag)
    bb = pg.locator(".cl-inc .cl-bub").filter(has_text="Got it, replying from the phone").last.bounding_box()
    pg.mouse.move(bb["x"] + 20, bb["y"] + bb["height"] / 2); pg.mouse.down()
    pg.mouse.move(bb["x"] + 60, bb["y"] + bb["height"] / 2, steps=4); pg.mouse.move(bb["x"] + 150, bb["y"] + bb["height"] / 2, steps=6); pg.mouse.up(); pg.wait_for_timeout(200)
    check("swipe_right_on_bubble_starts_reply", pg.is_visible("#cl_rpb") and pg.inner_text("#cl_rpb_t") == "Got it, replying from the phone", pg.inner_text("#cl_rpb_t") if pg.is_visible("#cl_rpb") else "")
    pg.click("#cl_rpb_x"); check("reply_cancel_pill_clears_banner", pg.is_hidden("#cl_rpb"))
    # swipe left anywhere on the feed reveals per-message times, then springs back
    fb = pg.locator("#cl_feed").bounding_box(); cy = fb["y"] + fb["height"] * 0.55
    pg.mouse.move(fb["x"] + fb["width"] * 0.6, cy); pg.mouse.down()
    pg.mouse.move(fb["x"] + fb["width"] * 0.6 - 30, cy, steps=3); pg.mouse.move(fb["x"] + fb["width"] * 0.6 - 140, cy, steps=6); pg.wait_for_timeout(80)
    sw = pg.evaluate("""() => { const f = document.getElementById('cl_feed'), fr = f.getBoundingClientRect(), o = [...f.querySelectorAll('.cl-out')].slice(-1)[0], t = o.querySelector('.cl-mt').getBoundingClientRect(),
        ti = [...f.querySelectorAll('.cl-inc .cl-mt')].slice(-1)[0].getBoundingClientRect();
        return {sx: getComputedStyle(f).getPropertyValue('--sx').trim(), tr: getComputedStyle(o).transform, inT: t.right <= fr.right + 1 && t.left >= fr.left, inc: ti.right <= fr.right + 1,
                txt: o.querySelector('.cl-mt').textContent, drag: f.classList.contains('is-drag')}; }""")
    shot(pg, "live-v3-desktop-swipe.png")
    pg.mouse.up(); pg.wait_for_timeout(650)
    back = pg.evaluate("""() => { const f = document.getElementById('cl_feed'), fr = f.getBoundingClientRect(), o = [...f.querySelectorAll('.cl-out')].slice(-1)[0], t = o.querySelector('.cl-mt').getBoundingClientRect();
        return {sx: getComputedStyle(f).getPropertyValue('--sx').trim(), hidden: t.left >= fr.right - 18, ease: getComputedStyle(o).transitionTimingFunction}; }""")
    check("swipe_left_reveals_per_message_times", abs(float(sw["sx"].replace("px", "") or 0) + 64) < 0.01 and "-64" in sw["tr"] and sw["inT"] and sw["inc"] and re.match(r"^\d{1,2}:\d{2} (AM|PM)$", sw["txt"] or "") and sw["drag"], sw)
    check("swipe_release_springs_back_cubic_bezier", abs(float(back["sx"].replace("px", "") or 1)) < 0.01 and back["hidden"] and "cubic-bezier(0.22, 1, 0.36, 1)" in back["ease"], back)
    sp = pg.evaluate("""() => { const f = getComputedStyle(document.getElementById('cl_feed')), l = getComputedStyle(document.getElementById('cl_list')), b = getComputedStyle(document.body);
        return {fo: f.overscrollBehaviorY, fy: f.overflowY, ta: f.touchAction, lo: l.overscrollBehaviorY, bo: b.overflow, bh: Math.round(parseFloat(b.height)), vh: innerHeight, html: getComputedStyle(document.documentElement).overscrollBehaviorY}; }""")
    check("scroll_physics_native_momentum_body_locked", sp["fo"] == "auto" and sp["fy"] == "auto" and sp["ta"] == "pan-y" and sp["lo"] == "auto" and sp["bo"] == "hidden" and sp["bh"] == sp["vh"] and sp["html"] == "none", sp)
    # offline: photos need the internet, text still works over radio
    ctx2.set_offline(True)
    pg2.evaluate("window.dispatchEvent(new Event('offline'))")
    pg2.wait_for_function("!BNComms.isOnline()", timeout=8000)
    pg2.click("#cl_photo", force=True); pg2.wait_for_timeout(200)
    off = pg2.evaluate("() => ({vis: !document.getElementById('cl_offn').hidden, t: document.getElementById('cl_offn').textContent, dis: document.getElementById('cl_photo').getAttribute('aria-disabled')})")
    check("offline_photo_notice_text_still_works_over_radio", off["vis"] and off["t"] == "Photos need an internet connection. Text still works over radio." and off["dis"] == "true", off)
    words_ok(pg2, "offline_notice")
    ctx2.set_offline(False); pg2.evaluate("window.dispatchEvent(new Event('online'))")
    pg2.wait_for_function("BNComms.isOnline() && document.getElementById('cl_offn').hidden", timeout=10000)
    check("online_again_hides_photo_notice", pg2.is_hidden("#cl_offn"))
    # final strict checks with every v3 element on screen, then the two chat shots
    words_ok(pg, "thread_v3"); pills_ok(pg, "thread_v3"); no_public_id(pg, "thread_v3"); chrome_ok(pg, "thread_v3")
    words_ok(pg2, "iphone_thread_v3"); pills_ok(pg2, "iphone_thread_v3"); no_public_id(pg2, "iphone_thread_v3")
    pg.evaluate("document.getElementById('cl_feed').scrollTop = document.getElementById('cl_feed').scrollHeight"); pg.wait_for_timeout(150)
    pg.fill("#cl_in", "Typing a reply with a live count"); pg.wait_for_timeout(200)
    shot(pg, "live-v3-desktop-chat.png")
    pg.fill("#cl_in", ""); pg.evaluate("document.getElementById('cl_in').dispatchEvent(new Event('input'))")
    pg2.evaluate("document.getElementById('cl_feed').scrollTop = document.getElementById('cl_feed').scrollHeight"); pg2.wait_for_timeout(200)
    fb2 = pg2.locator("#cl_feed").bounding_box(); cy2 = fb2["y"] + fb2["height"] * 0.6
    pg2.mouse.move(fb2["x"] + fb2["width"] * 0.7, cy2); pg2.mouse.down(); pg2.mouse.move(fb2["x"] + fb2["width"] * 0.7 - 30, cy2, steps=3); pg2.mouse.move(fb2["x"] + fb2["width"] * 0.7 - 140, cy2, steps=6); pg2.wait_for_timeout(80)
    shot(pg2, "live-v3-iphone-chat.png")
    pg2.mouse.up(); pg2.wait_for_timeout(600)
    pg2.click("#cl_back"); pg2.wait_for_selector("#cl_side", state="visible")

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
    errs2 = [e for e in errs2 if "ERR_INTERNET_DISCONNECTED" not in e]  # the offline photo test drops the network on purpose
    check("iphone_zero_console_errors", not errs2, errs2)
    ctx2.close()

    # 6c. Comms Map: opt-in Nearby People + Public Boosters, zero user database
    GEO_A, GEO_B = {"latitude": 40.71272, "longitude": -74.00602}, {"latitude": 40.72851, "longitude": -73.99512}
    cA = b.new_context(viewport={"width": 1440, "height": 900}, user_agent=UA, permissions=["geolocation"], geolocation=GEO_A)
    cB = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, user_agent=UA, permissions=["geolocation"], geolocation=GEO_B)
    ma, mb = cA.new_page(), cB.new_page(); ea, eb = errors(ma), errors(mb)
    for mp in (ma, mb):
        mp.add_init_script("localStorage.removeItem('bnc_map_view')")
        mp.goto(BASE + "/comms/lab", wait_until="domcontentloaded")
    onboard(ma, name="Map Mac"); onboard(mb, name="Map Phone")
    tool = ma.evaluate("() => [...document.querySelectorAll('.cl-tool .cl-ic')].map(b => [b.getAttribute('aria-label'), getComputedStyle(b).borderTopLeftRadius, Math.round(b.getBoundingClientRect().width)])")
    check("map_button_in_toolbar_next_to_settings_and_compose", [t[0] for t in tool] == ["Settings", "Map", "New Message"] and all(t[1] == "9999px" for t in tool), tool)
    ma.click("#cl_mapb"); ma.wait_for_function("document.getElementById('cl_map').dataset.ready === '1'", timeout=20000)
    ma.wait_for_function("document.querySelectorAll('#cl_mapc .leaflet-tile-loaded').length >= 4", timeout=20000)
    m0 = ma.evaluate("""() => { const r = document.getElementById('cl_map').getBoundingClientRect(), srcs = [...document.scripts].map(s => s.src).filter(Boolean);
        return {w: Math.round(r.width), h: Math.round(r.height), lib: srcs.filter(s => s.indexOf('/comms/assets/leaflet.js') >= 0).length, third: srcs.filter(s => new URL(s).origin !== location.origin),
          css: [...document.querySelectorAll('link[rel=stylesheet]')].map(l => l.href).filter(h => h.indexOf('/comms/assets/leaflet.css') >= 0).length,
          tile: (document.querySelector('#cl_mapc .leaflet-tile') || {}).src || '', back: document.getElementById('cl_map_back').textContent, side: document.getElementById('cl_side').offsetParent !== null,
          share: [document.getElementById('cl_share').textContent, document.getElementById('cl_share').getAttribute('aria-checked')], prec: [...document.querySelectorAll('.cl-pp.is-on')].map(b => b.textContent),
          filt: [...document.querySelectorAll('.cl-fp')].map(b => b.textContent + (b.classList.contains('is-on') ? '*' : '')), add: document.getElementById('cl_add_b').textContent,
          bg: getComputedStyle(document.querySelector('.cl-mbot')).backgroundColor, grid: getComputedStyle(document.getElementById('cl_mapc')).backgroundImage.indexOf('linear-gradient') >= 0}; }""")
    REPORT["map_open"] = m0
    check("map_opens_full_viewport_from_toolbar", m0["w"] == 1440 and m0["h"] == 900 and m0["back"] == "Messages", m0)
    check("map_library_vendored_same_origin_no_cdn", m0["lib"] == 1 and m0["css"] == 1 and not m0["third"], m0)
    check("map_dark_monochrome_tiles_with_offline_grid", "World_Dark_Gray_Base" in m0["tile"] and m0["grid"], m0["tile"])
    check("map_share_location_off_by_default_approximate", m0["share"] == ["Off", "false"] and m0["prec"] == ["Approximate"] and m0["add"] == "+ Add Booster", m0)
    check("map_filter_pills_all_people_boosters", m0["filt"] == ["All*", "People", "Boosters"], m0["filt"])
    words_ok(ma, "map"); pills_ok(ma, "map"); chrome_ok(ma, "map")
    st0 = ma.evaluate("fetch('/comms/map/state').then(r => r.json())")
    my_a = ma.evaluate("BNComms.state.prof.mapId")
    check("map_presence_off_by_default_not_on_server", not any(p["id"] == my_a for p in st0["people"]), len(st0["people"]))
    ma.click("#cl_share"); ma.wait_for_function("document.getElementById('cl_share').getAttribute('aria-checked') === 'true'")
    ma.wait_for_function("(id) => fetch('/comms/map/state').then(r => r.json()).then(j => j.people.some(p => p.id === id))", arg=my_a, timeout=10000)
    st1 = ma.evaluate("fetch('/comms/map/state').then(r => r.json())"); pa = [p for p in st1["people"] if p["id"] == my_a][0]
    check("map_share_on_posts_ephemeral_presence_approx_fuzzed", pa["approx"] is True and pa["name"] == uname("Map Mac") and (pa["lat"], pa["lng"]) != (GEO_A["latitude"], GEO_A["longitude"])
          and abs(pa["lat"] - GEO_A["latitude"]) < 0.0136 and abs(pa["lng"] - GEO_A["longitude"]) < 0.02 and pa["invite_code"].startswith("BN-") and pa["dh"]["x"] and "key" not in pa and "avatar" not in pa and st1["ttl_s"] == 900, pa)
    mb.click("#cl_mapb"); mb.wait_for_function("document.getElementById('cl_map').dataset.ready === '1'", timeout=20000)
    mb.click(".cl-pp[data-p=exact]"); mb.click("#cl_share")
    my_b = mb.evaluate("BNComms.state.prof.mapId")
    mb.wait_for_function("(id) => fetch('/comms/map/state').then(r => r.json()).then(j => j.people.some(p => p.id === id))", arg=my_b, timeout=10000)
    pb_ = [p for p in mb.evaluate("fetch('/comms/map/state').then(r => r.json())")["people"] if p["id"] == my_b][0]
    check("map_exact_precision_shares_real_spot", pb_["approx"] is False and abs(pb_["lat"] - GEO_B["latitude"]) < 1e-4 and abs(pb_["lng"] - GEO_B["longitude"]) < 1e-4, pb_)
    ma.evaluate("BNMap.refresh()"); ma.wait_for_function("(id) => !!BNMap.state.mk[id]", arg=my_b, timeout=8000)
    ma.evaluate("(id) => { const m = BNMap.state.mk[id]; BNMap.state.map.setView(m.getLatLng(), 13); }", my_b); ma.wait_for_timeout(500)
    ma.evaluate("(id) => BNMap.state.mk[id].getElement().click()", my_b); ma.wait_for_selector("#cl_pcard:not([hidden])", timeout=4000)
    pc = ma.evaluate("() => ({n: document.getElementById('cl_pc_n').textContent, s: document.getElementById('cl_pc_s').textContent, d: document.getElementById('cl_pc_d').textContent, msg: document.getElementById('cl_pc_msg').textContent, av: !!document.querySelector('#cl_pc_av'), pins: document.querySelectorAll('#cl_mapc .cl-pinp').length})")
    check("map_person_pin_card_avatar_name_status_distance_message", pc["n"] == uname("Map Phone") and pc["s"] == "Online" and re.search(r"mi away|Right nearby", pc["d"]) and pc["msg"] == "Message" and pc["av"] and pc["pins"] >= 2, pc)
    words_ok(ma, "map_person_card"); pills_ok(ma, "map_person_card")
    ma.click("#cl_pc_x")
    # + Add Booster: tap the map, name + note, save -> rendered + persisted
    ma.click("#cl_add_b"); ma.wait_for_selector("#cl_bsheet:not([hidden])")
    check("add_booster_sheet_save_disabled_until_pin_and_name", ma.is_disabled("#cl_bs_save") and ma.inner_text("#cl_bs_h") == "Add Public Booster")
    words_ok(ma, "map_add_booster"); pills_ok(ma, "map_add_booster")
    mbx = ma.locator("#cl_mapc").bounding_box(); ma.mouse.click(mbx["x"] + mbx["width"] * 0.42, mbx["y"] + mbx["height"] * 0.42)
    ma.fill("#cl_bs_name", "Gate Rooftop"); ma.fill("#cl_bs_note", "Solar powered, 915 MHz")
    ma.click("#cl_bs_save"); ma.wait_for_selector("#cl_bsheet", state="hidden", timeout=8000)
    bid = ma.evaluate("BNMap.state.boosters.filter(b => b.name === 'Gate Rooftop').map(b => b.id)[0] || ''")
    st2 = ma.evaluate("fetch('/comms/map/state').then(r => r.json())"); sb = [x for x in st2["boosters"] if x["id"] == bid]
    check("add_booster_creates_pin_on_server", bid and sb and sb[0]["note"] == "Solar powered, 915 MHz" and sb[0]["added_by"] == uname("Map Mac") and sb[0]["created_at"] > 0 and "key" not in sb[0], sb)
    check("booster_rendered_as_white_diamond_marker", ma.evaluate("(id) => { const m = BNMap.state.bmk[id], e = m && m.getElement(); return !!(e && e.querySelector('.cl-pinb i') && getComputedStyle(e.querySelector('.cl-pinb i')).backgroundColor === 'rgb(255, 255, 255)'); }", bid))
    mb.evaluate("BNMap.refresh()"); mb.wait_for_function("(id) => !!BNMap.state.bmk[id]", arg=bid, timeout=8000)
    mb.evaluate("(id) => { BNMap.state.map.setView(BNMap.state.bmk[id].getLatLng(), 6); }", bid); mb.wait_for_timeout(400)
    mb.evaluate("(id) => BNMap.state.bmk[id].getElement().click()", bid); mb.wait_for_selector("#cl_bcard:not([hidden])", timeout=4000)
    bc = mb.evaluate("() => ({n: document.getElementById('cl_bc_n').textContent, note: document.getElementById('cl_bc_note').textContent, by: document.getElementById('cl_bc_by').textContent, k: document.querySelector('#cl_bcard .cl-pck').textContent, rm: document.getElementById('cl_bc_rm').hidden})")
    check("other_browser_sees_booster_card", bc["n"] == "Gate Rooftop" and bc["note"] == "Solar powered, 915 MHz" and bc["by"].startswith("Added by " + uname("Map Mac")) and bc["k"] == "Public Booster" and bc["rm"], bc)
    mb.click("#cl_bc_x")
    # filters
    ma.click(".cl-fp[data-f=people]"); fp = ma.evaluate("() => ({p: document.querySelectorAll('#cl_mapc .cl-pinp').length, b: document.querySelectorAll('#cl_mapc .cl-pinb').length, c: document.getElementById('cl_mcount').textContent})")
    ma.click(".cl-fp[data-f=boosters]"); fb_ = ma.evaluate("() => ({p: document.querySelectorAll('#cl_mapc .cl-pinp').length, b: document.querySelectorAll('#cl_mapc .cl-pinb').length, c: document.getElementById('cl_mcount').textContent})")
    ma.click(".cl-fp[data-f=all]"); fa = ma.evaluate("() => ({p: document.querySelectorAll('#cl_mapc .cl-pinp').length, b: document.querySelectorAll('#cl_mapc .cl-pinb').length, on: document.querySelector('.cl-fp.is-on').textContent})")
    check("map_filter_pills_people_boosters_all", fp["p"] >= 2 and fp["b"] == 0 and re.search(r"Nearby (Person|People)", fp["c"]) and fb_["p"] == 0 and fb_["b"] >= 1 and "Public Booster" in fb_["c"] and fa["p"] >= 2 and fa["b"] >= 1 and fa["on"] == "All", (fp, fb_, fa))
    # persistence across a reload
    ma.reload(wait_until="domcontentloaded"); ma.wait_for_function("window.BNBooted === true", timeout=10000); ma.wait_for_selector("#cl_list .cl-row, #cl_pins .cl-pin", timeout=8000)
    ma.click("#cl_mapb"); ma.wait_for_function("(id) => document.getElementById('cl_map').dataset.ready === '1' && !!BNMap.state.bmk[id]", arg=bid, timeout=20000)
    try: ma.wait_for_function("document.getElementById('cl_share').getAttribute('aria-checked') === 'true'", timeout=8000)
    except Exception: pass
    check("booster_persists_and_renders_after_reload_share_resumes", ma.evaluate("document.getElementById('cl_share').getAttribute('aria-checked')") == "true", ma.evaluate("document.getElementById('cl_share').textContent"))
    ma.wait_for_function("(id) => !!BNMap.state.mk[id]", arg=my_b, timeout=12000)
    ma.evaluate("(ids) => { const pts = [BNMap.state.mk[ids[0]].getLatLng(), BNMap.state.bmk[ids[1]].getLatLng()]; if (BNMap.state.mk[ids[2]]) pts.push(BNMap.state.mk[ids[2]].getLatLng()); BNMap.state.map.fitBounds(pts, {padding: [160, 160], maxZoom: 12}); }", [my_b, bid, my_a])
    ma.wait_for_timeout(1500)
    shot(ma, "live-v3-desktop-map.png")
    mb.evaluate("(ids) => { const pts = [BNMap.state.bmk[ids[1]].getLatLng()]; if (BNMap.state.mk[ids[0]]) pts.push(BNMap.state.mk[ids[0]].getLatLng()); if (BNMap.state.mk[ids[2]]) pts.push(BNMap.state.mk[ids[2]].getLatLng()); BNMap.state.map.fitBounds(pts, {padding: [70, 70], maxZoom: 12}); }", [my_a, bid, my_b])
    mb.evaluate("BNMap.refresh()"); mb.wait_for_timeout(1800)
    words_ok(mb, "iphone_map"); pills_ok(mb, "iphone_map"); chrome_ok(mb, "iphone_map")
    shot(mb, "live-v3-iphone-map.png")
    # Message from a pin: ECDH-sealed invite -> private conversation on both sides
    ma.evaluate("(id) => BNMap.state.mk[id].getElement().click()", my_b); ma.wait_for_selector("#cl_pcard:not([hidden])")
    ma.click("#cl_pc_msg"); ma.wait_for_selector("#cl_map", state="hidden", timeout=5000)
    try: ma.wait_for_function("document.getElementById('cl_tname').textContent === '%s'" % uname("Map Phone"), timeout=8000)
    except Exception: pass
    check("map_message_opens_conversation", ma.inner_text("#cl_tname") == uname("Map Phone") and ma.is_visible("#cl_comp"), ma.inner_text("#cl_tname"))
    ma.wait_for_timeout(1500)
    ma.fill("#cl_in", "Hello from the map"); ma.press("#cl_in", "Enter")
    mb.click("#cl_map_back"); mb.wait_for_selector("#cl_map", state="hidden")
    mb.wait_for_function("document.getElementById('cl_list').textContent.includes('Hello from the map')", timeout=15000)
    inv = mb.evaluate("() => { const S = BNComms.state, c = S.convs.filter(x => x.name === '%s')[0]; return {c: !!c, code: c && c.code, kind: c && c.kind, t: c ? (S.msgs[c.id] || []).map(m => m.text) : []}; }" % uname("Map Mac"))
    acode = ma.evaluate("BNComms.state.convs.filter(x => x.name === '%s')[0].code" % uname("Map Phone"))
    check("map_message_reaches_person_via_sealed_invite", inv["c"] and inv["code"] == acode and inv["kind"] == "direct" and inv["t"] == ["Hello from the map"], inv)
    # cleanup: Share Off -> DELETE; remove the test booster
    ma.click("#cl_mapb"); ma.wait_for_function("document.getElementById('cl_map').dataset.ready === '1'")
    ma.click("#cl_share"); ma.wait_for_function("(id) => fetch('/comms/map/state').then(r => r.json()).then(j => !j.people.some(p => p.id === id))", arg=my_a, timeout=8000)
    check("map_share_off_deletes_presence_immediately", ma.evaluate("document.getElementById('cl_share').textContent") == "Off")
    ma.evaluate("(id) => { BNMap.state.map.setView(BNMap.state.bmk[id].getLatLng(), 8); }", bid); ma.wait_for_timeout(400)
    ma.evaluate("(id) => BNMap.state.bmk[id].getElement().click()", bid); ma.wait_for_selector("#cl_bcard:not([hidden]) #cl_bc_rm:not([hidden])", timeout=4000)
    ma.click("#cl_bc_rm"); ma.wait_for_function("(id) => fetch('/comms/map/state').then(r => r.json()).then(j => !j.boosters.some(b => b.id === id))", arg=bid, timeout=8000)
    check("booster_owner_can_remove_test_pin", not ma.evaluate("(id) => !!BNMap.state.bmk[id]", bid))
    mb.click("#cl_mapb"); mb.wait_for_function("document.getElementById('cl_map').dataset.ready === '1'"); mb.click("#cl_share")
    mb.wait_for_function("(id) => fetch('/comms/map/state').then(r => r.json()).then(j => !j.people.some(p => p.id === id))", arg=my_b, timeout=8000)
    ma.click("#cl_map_back"); ma.wait_for_selector("#cl_map", state="hidden")
    check("map_close_returns_to_messages", ma.is_visible("#cl_side") and ma.is_visible("#cl_thread"))
    real_a = [e for e in ea if "Failed to load resource" not in e]; real_b = [e for e in eb if "Failed to load resource" not in e]
    check("map_zero_console_errors", not real_a and not real_b, (real_a, real_b))
    cA.close(); cB.close()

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
    pg.fill("#onb_name", uname("Phone Legacy")); pg.fill("#onb_pw1", PASS + " 1"); pg.click("#onb_go"); pg.wait_for_selector("#cl_onb", state="hidden", timeout=20000)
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
    check("iphone_onboarding_visible_" + eng, pg.is_visible("#onb_name") and pg.is_visible("#onb_go") and pg.is_visible("#onb_t_in"))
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
    auth_e2e(b, "chromium", UA, False)
    try:
        wk = p.webkit.launch()
    except Exception as ex:
        wk = None; check("webkit_available_for_auth_e2e", False, str(ex)[:200])
    if wk:
        auth_e2e(wk, "webkit", IPHONE_UA, True)
        wk.close()
    b.close()

print(json.dumps({"base": BASE, "fails": FAILS}, indent=1))
sys.exit(1 if FAILS else 0)
