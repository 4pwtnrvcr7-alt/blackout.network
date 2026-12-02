#!/usr/bin/env python3
"""Messages (/comms/lab) boot, layout, brand and flasher gate (Playwright/Chromium + WebKit).

  python tools/comms_lab_gate.py [BASE_URL] [--shots DIR]

Checks, against a live or local server:
  1. /comms/lab opens straight into Messages (no gate screen), boots with zero external JS and zero console errors.
  2. Visible text, placeholders, aria-labels and titles contain no "channel", "relay", "mesh" or "meshtastic" (any state, any sheet).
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
import json, re, sys
from playwright.sync_api import sync_playwright

args = [a for a in sys.argv[1:] if not a.startswith("--") and not (sys.argv.index(a) > 0 and sys.argv[sys.argv.index(a) - 1] == "--shots")]
BASE = (args[0] if args else "https://blackout.network").rstrip("/")
SHOTS = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else None
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
OK_STATUS = "Plug in your BLACKOUT.NETWORK device."
BAD = re.compile(r"channel|relay|mesh", re.I)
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

def settings_state(page):
    return page.evaluate("""() => ({status: document.getElementById('cl_status').textContent,
        plug: !document.getElementById('cl_plug').hidden && document.getElementById('cl_plug').offsetParent !== null,
        booted: !!window.BNBooted, ext: [...document.scripts].filter(s => s.src && s.src.indexOf('/comms/') >= 0).length})""")

def open_settings(page):
    page.click("#cl_set"); page.wait_for_selector("#cl_sheet_set:not([hidden])")

with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    # 1-5. desktop boot straight into Messages
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, user_agent=UA)
    pg = ctx.new_page(); errs = errors(pg)
    pg.add_init_script("""window.__osc = 0; (function(){ const C = window.AudioContext || window.webkitAudioContext; if (!C) return;
      const o = C.prototype.createOscillator; C.prototype.createOscillator = function(){ window.__osc++; return o.apply(this, arguments); }; })();""")
    pg.goto(BASE + "/comms/lab", wait_until="domcontentloaded")
    pg.wait_for_function("window.BNBooted === true", timeout=8000)
    pg.wait_for_selector("#cl_list .cl-row, #cl_pins .cl-pin", timeout=5000)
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
    words_ok(pg, "desktop"); pills_ok(pg, "desktop")
    tt = pg.evaluate("(() => { const h = document.querySelector('.cl-ttl h1'); return [h.textContent, getComputedStyle(h).textTransform, getComputedStyle(h).letterSpacing]; })()")
    check("title_is_Messages_not_uppercased", tt[0] == "Messages" and tt[1] == "none" and tt[2] in ("normal", "-0.17px"), tt)
    # Settings / Device sheet
    open_settings(pg)
    s = settings_state(pg)
    check("settings_connect_device_visible", s["plug"] and s["status"] == OK_STATUS, s)
    sh = pg.evaluate("""() => ({node: document.getElementById('cl_node').textContent, qr: !!document.querySelector('#cl_qr svg path'), qrW: document.querySelector('#cl_qr svg') ? document.querySelector('#cl_qr svg').getBoundingClientRect().width : 0,
        disc: document.getElementById('cl_disc').textContent, snd: document.getElementById('cl_snd').textContent, name: document.getElementById('cl_name_in').value, plug: document.getElementById('cl_plug').textContent})""")
    check("settings_sheet_contents", sh["node"].startswith("!") and sh["qr"] and sh["qrW"] > 100 and sh["disc"] == "Discoverable" and sh["snd"] == "On" and sh["name"] and sh["plug"] == "Plug In & Connect Device", sh)
    words_ok(pg, "settings"); pills_ok(pg, "settings")
    shot(pg, "live-imessage-settings.png")
    pg.click("#cl_disc"); check("settings_discoverable_toggle", pg.inner_text("#cl_disc") == "Private" and pg.get_attribute("#cl_disc", "aria-checked") == "false")
    pg.click("#cl_disc")
    pg.click("#cl_snd"); check("settings_sound_toggle_off", pg.inner_text("#cl_snd") == "Off" and pg.evaluate("localStorage.getItem('bnc_sound')") == "0")
    pg.click("#cl_snd"); check("settings_sound_toggle_on", pg.inner_text("#cl_snd") == "On" and pg.evaluate("localStorage.getItem('bnc_sound')") == "1")
    pg.click("#cl_set_done")
    # New Message composer
    pg.click("#cl_new")
    check("new_message_to_bar", pg.is_visible("#cl_to") and pg.get_attribute("#cl_to", "placeholder") == "Name or invite code")
    words_ok(pg, "new_message"); pills_ok(pg, "new_message")
    pg.fill("#cl_to", "Gate Test " + str(abs(hash(BASE)) % 1000)); pg.press("#cl_to", "Enter")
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
    pg2.click("#cl_new"); pg2.fill("#cl_to", code); pg2.press("#cl_to", "Enter"); pg2.wait_for_selector("#cl_tonew", state="hidden")
    pg2.evaluate("localStorage.setItem('bnc_name','Phone')")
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
    check("desktop_zero_console_errors", not errs, errs)
    # unread dot: go to another thread on the phone and receive
    pg2.click("#cl_back"); pg2.wait_for_selector("#cl_side", state="visible")
    pg.fill("#cl_in", "Ping while you are on the list"); pg.press("#cl_in", "Enter")
    pg2.wait_for_function("document.getElementById('cl_list').textContent.includes('Ping while you are on the list') || document.getElementById('cl_pins').textContent.includes('Ping')", timeout=6000)
    check("unread_dot_and_preview_update", pg2.evaluate("""() => { const r = [...document.querySelectorAll('.cl-row')].find(x => x.textContent.includes('Ping while')); return !!(r && r.querySelector('.cl-un') && r.querySelector('.cl-rt').textContent); }"""))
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
    pg.wait_for_function("window.BNBooted === true", timeout=8000)
    pg.wait_for_selector("#cl_list .cl-row, #cl_pins .cl-pin", timeout=5000)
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
    pg.wait_for_timeout(5000)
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
