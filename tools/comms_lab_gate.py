#!/usr/bin/env python3
"""Comms Lab v1.0 boot + flasher gate (Playwright/Chromium).

  python tools/comms_lab_gate.py [BASE_URL] [--shots DIR]

Checks, against a live or local server:
  1. /comms/lab boots with zero external JS: #cl_plug visible, status "Plug in your BLACKOUT.NETWORK device.", no console errors.
  2. Same page still boots when every /api/* request is rate limited (429), as with many open tabs.
  3. A thrown error inside navigator.serial never leaves "Checking this browser..." on screen.
  4. import("/comms/assets/esptool-js.bundle.js") works; Transport, ESPLoader and ESPLoader.prototype.writeFlash exist.
  5. writeFlash rejects an ArrayBuffer and accepts BNFlash.toFlashData(buf) (Uint8Array) past its input check.
  6. BNFlash.chipFamily / pickTarget map the chip names esptool-js reports.
  7. Firmware manifest + bins load from /comms/assets/ with matching size and SHA-256.
Exit code 0 = all pass.
"""
import json, sys
from playwright.sync_api import sync_playwright

args = [a for a in sys.argv[1:] if not a.startswith("--")]
BASE = (args[0] if args else "https://blackout.network").rstrip("/")
SHOTS = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else None
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
OK_STATUS = "Plug in your BLACKOUT.NETWORK device."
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

def state(page):
    return page.evaluate("""() => ({status: document.getElementById('cl_status').textContent,
        plug: !document.getElementById('cl_plug').hidden && document.getElementById('cl_plug').offsetParent !== null,
        log: document.getElementById('cl_log').textContent, booted: !!window.BNBooted,
        ext: [...document.scripts].filter(s => s.src && s.src.indexOf('/comms/') >= 0).length})""")

with sync_playwright() as p:
    b = p.chromium.launch()
    # 1. normal desktop boot
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, user_agent=UA)
    pg = ctx.new_page(); errs = errors(pg)
    pg.goto(BASE + "/comms/lab", wait_until="domcontentloaded")
    pg.wait_for_function("window.BNBooted === true", timeout=8000)
    s = state(pg)
    check("desktop_boot_plug_visible", s["plug"], s)
    check("desktop_boot_status", s["status"] == OK_STATUS, s["status"])
    check("desktop_no_external_comms_js", s["ext"] == 0, s["ext"])
    pg.wait_for_timeout(2500)
    if SHOTS: pg.screenshot(path=SHOTS + "/live-fix-desktop.png")

    # 4 + 5 + 6. real esptool-js bundle, writeFlash contract, chip matching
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
    check("desktop_zero_console_errors", not errs, errs)
    ctx.close()

    # 2. every /api/* request rate limited (6+ tabs)
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, user_agent=UA)
    ctx.route("**/api/**", lambda route: route.fulfill(status=429, body="rate limited", headers={"Retry-After": "60"}))
    pg = ctx.new_page()
    pg.goto(BASE + "/comms/lab", wait_until="domcontentloaded")
    pg.wait_for_function("window.BNBooted === true", timeout=8000)
    s = state(pg)
    check("api_429_still_boots", s["plug"] and s["status"] == OK_STATUS, s)
    imp = pg.evaluate("async () => { try { const L = await import('/comms/assets/esptool-js.bundle.js'); return typeof L.ESPLoader; } catch (e) { return 'ERR ' + e.message; } }")
    check("api_429_flasher_still_loads", imp == "function", imp)
    ctx.close()

    # 3. serial API throws during boot
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, user_agent=UA)
    ctx.add_init_script("Object.defineProperty(navigator,'serial',{configurable:true,value:{requestPort:async()=>{throw new Error('x')},"
                        "getPorts:async()=>{throw new Error('boom getPorts')},addEventListener:()=>{throw new Error('boom listener')}}});")
    pg = ctx.new_page()
    pg.goto(BASE + "/comms/lab", wait_until="domcontentloaded")
    pg.wait_for_timeout(5000)
    s = state(pg)
    check("serial_throw_never_stuck", "Checking this browser" not in s["status"] and s["plug"], s)
    ctx.close()

    # iPhone 390x844 (WebKit when available, else Chromium mobile emulation)
    try:
        wb = p.webkit.launch(); eng = "webkit"
    except Exception:
        wb = b; eng = "chromium"
    ctx = wb.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True, has_touch=True,
                         user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1")
    pg = ctx.new_page(); ierrs = errors(pg)
    pg.goto(BASE + "/comms/lab", wait_until="domcontentloaded")
    pg.wait_for_function("window.BNBooted === true", timeout=10000)
    s = state(pg)
    check("iphone_boot_" + eng, "Checking this browser" not in s["status"] and not s["plug"], s)
    pg.wait_for_timeout(2500)
    if SHOTS: pg.screenshot(path=SHOTS + "/live-fix-iphone.png")
    real = [e for e in ierrs if "Content Security Policy" not in e]   # WebKit logs site-wide report-only CSP directive notices as console errors
    REPORT["iphone_csp_notices"] = [e[-160:] for e in ierrs if e not in real]
    print("iphone CSP report-only notices (site-wide, ignored):", REPORT["iphone_csp_notices"])
    check("iphone_zero_console_errors", not real, real)
    ctx.close()
    b.close()

print(json.dumps({"base": BASE, "fails": FAILS}, indent=1))
sys.exit(1 if FAILS else 0)
