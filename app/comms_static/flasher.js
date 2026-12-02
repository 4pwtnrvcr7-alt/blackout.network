/* BLACKOUT.NETWORK Comms Lab v1.0: detect the board and write BLACKOUT.NETWORK firmware over USB. */
(function () {
  "use strict";
  var NRF_VIDS = [0x239A, 0x1915];
  var BRIDGE_VIDS = [0x10C4, 0x1A86, 0x0403];
  var lib = null, manifest = null;
  function hex(n) { return "0x" + (n || 0).toString(16).toUpperCase().padStart(4, "0"); }
  async function loadLib() { if (!lib) lib = await import("/comms/assets/esptool-js.bundle.js"); return lib; }
  async function loadManifest() {
    if (!manifest) { var r = await fetch("/comms/assets/firmware/manifest.json", { cache: "no-store" }); if (!r.ok) throw new Error("manifest " + r.status); manifest = await r.json(); }
    return manifest;
  }
  function usbInfo(port) { var i = {}; try { i = port.getInfo() || {}; } catch (e) {} return { vid: i.usbVendorId || 0, pid: i.usbProductId || 0 }; }
  function isNrf(port) { return NRF_VIDS.indexOf(usbInfo(port).vid) >= 0; }
  /* esptool-js reports CHIP_NAME ("ESP32", "ESP32-S3", "ESP32-C3", ...); descriptions add variants such as
     "ESP32-S3 (QFN56) (revision v0.2)" or "ESP32-D0WD-V3". Match by prefix, never treat S2/C3/C6/H2/P4 as a classic ESP32. */
  function chipFamily(name) {
    var n = String(name || "").toUpperCase().replace(/\s+/g, " ").trim();
    if (n.indexOf("ESP32-S3") === 0) return "ESP32-S3";
    if (/^ESP32-(S2|C\d|H\d|P\d)/.test(n)) return n.split(/[ (]/)[0];
    if (n === "ESP32" || /^ESP32(\s|\(|-D|-U|-PICO|-SOLO)/.test(n)) return "ESP32";
    return n || "unknown";
  }
  function pickTarget(m, chip, vid) {
    var by = function (id) { return m.targets.filter(function (t) { return t.id === id; })[0]; };
    var fam = chipFamily(chip);
    if (fam === "ESP32-S3") return vid === 0x303A ? by("xiao_esp32s3") : (BRIDGE_VIDS.indexOf(vid) >= 0 ? by("heltec_v3") : by("xiao_esp32s3"));
    if (fam === "ESP32") return by("esp32_generic");
    return null;
  }
  /* writeFlash in esptool-js 0.7.1 rejects anything that is not a Uint8Array ("File N data must be a Uint8Array"). */
  function toFlashData(buf) { return buf instanceof Uint8Array ? buf : new Uint8Array(buf); }
  async function sha256(buf) {
    var d = await crypto.subtle.digest("SHA-256", buf);
    return Array.from(new Uint8Array(d)).map(function (b) { return b.toString(16).padStart(2, "0"); }).join("");
  }
  /* port must be closed. onStep(text), onProgress(pct). Returns {target, chip}. */
  /* port must be closed. onStep(text), onProgress(pct), onLog(text). Returns {target, chip}. */
  async function flash(port, onStep, onProgress, onLog) {
    var say = onLog || function () {}, u = usbInfo(port), usb = "USB " + hex(u.vid) + ":" + hex(u.pid);
    onStep("Loading the flasher\u2026"); say(usb);
    var L = await loadLib(), m = await loadManifest();
    onStep("Detecting board\u2026");
    var transport = new L.Transport(port, false);
    var lines = [];
    var term = { clean: function () {}, write: function () {},
      writeLine: function (t) { t = String(t || "").trim(); if (!t) return; lines.push(t); say(usb + " \u00b7 " + t); } };
    var loader = new L.ESPLoader({ transport: transport, baudrate: 460800, romBaudrate: 115200, terminal: term });
    var chip, desc;
    try {
      desc = await loader.main();
      chip = (loader.chip && loader.chip.CHIP_NAME) || desc;
      say(usb + " \u00b7 chip " + (desc || chip));
      var t = pickTarget(m, chip, u.vid);
      if (!t) throw new Error("This board (" + (desc || chip || "unknown chip") + ") is not supported in v1.0 yet.");
      onStep("Downloading BLACKOUT.NETWORK v" + t.version + " for " + t.name + "\u2026");
      var r = await fetch(t.url, { cache: "no-store" });
      if (!r.ok) throw new Error("firmware download " + r.status);
      var buf = await r.arrayBuffer();
      if (t.size && buf.byteLength !== t.size) throw new Error("firmware size mismatch (" + buf.byteLength + " bytes)");
      if (crypto.subtle && (await sha256(buf)) !== t.sha256) throw new Error("firmware checksum mismatch");
      say(usb + " \u00b7 " + (desc || chip) + " \u00b7 " + t.name + " \u00b7 " + buf.byteLength + " bytes, checksum OK");
      onStep("Flashing BLACKOUT.NETWORK v" + t.version + " \u2014 0%"); onProgress(0);
      await loader.writeFlash({
        fileArray: [{ data: toFlashData(buf), address: parseInt(t.offset, 16) }],
        flashMode: "keep", flashFreq: "keep", flashSize: "keep", eraseAll: false, compress: true,
        reportProgress: function (i, written, total) {
          var pct = total ? Math.min(100, Math.round(written / total * 100)) : 0;
          onProgress(pct); onStep("Flashing BLACKOUT.NETWORK v" + t.version + " \u2014 " + pct + "%");
        }
      });
      onStep("Restarting your device\u2026");
      try { await loader.after("hard_reset"); } catch (e) {}
      return { target: t, chip: desc || chip };
    } finally {
      try { await transport.disconnect(); } catch (e) {}
    }
  }
  window.BNFlash = { flash: flash, chipFamily: chipFamily, pickTarget: pickTarget, toFlashData: toFlashData, loadLib: loadLib, isNrf: isNrf, usbInfo: usbInfo, hex: hex, loadManifest: loadManifest };
})();
