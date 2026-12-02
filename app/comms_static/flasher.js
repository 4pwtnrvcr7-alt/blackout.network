/* BLACKOUT.NETWORK Comms Lab v1.0: detect the board and write BLACKOUT.NETWORK firmware over USB. */
(function () {
  "use strict";
  var NRF_VIDS = [0x239A, 0x1915];
  var BRIDGE_VIDS = [0x10C4, 0x1A86, 0x0403];
  var lib = null, manifest = null;
  function hex(n) { return "0x" + (n || 0).toString(16).toUpperCase().padStart(4, "0"); }
  async function loadLib() { if (!lib) lib = await import("/api/comms/esptool-js.bundle.js"); return lib; }
  async function loadManifest() {
    if (!manifest) { var r = await fetch("/api/comms/firmware/manifest.json", { cache: "no-store" }); if (!r.ok) throw new Error("manifest " + r.status); manifest = await r.json(); }
    return manifest;
  }
  function usbInfo(port) { var i = {}; try { i = port.getInfo() || {}; } catch (e) {} return { vid: i.usbVendorId || 0, pid: i.usbProductId || 0 }; }
  function isNrf(port) { return NRF_VIDS.indexOf(usbInfo(port).vid) >= 0; }
  function pickTarget(m, chip, vid) {
    var by = function (id) { return m.targets.filter(function (t) { return t.id === id; })[0]; };
    if (chip === "ESP32-S3") return vid === 0x303A ? by("xiao_esp32s3") : (BRIDGE_VIDS.indexOf(vid) >= 0 ? by("heltec_v3") : by("xiao_esp32s3"));
    if (chip === "ESP32") return by("esp32_generic");
    return null;
  }
  async function sha256(buf) {
    var d = await crypto.subtle.digest("SHA-256", buf);
    return Array.from(new Uint8Array(d)).map(function (b) { return b.toString(16).padStart(2, "0"); }).join("");
  }
  /* port must be closed. onStep(text), onProgress(pct). Returns {target, chip}. */
  async function flash(port, onStep, onProgress) {
    var L = await loadLib(), m = await loadManifest(), u = usbInfo(port);
    onStep("Detecting board\u2026");
    var transport = new L.Transport(port, false);
    var loader = new L.ESPLoader({ transport: transport, baudrate: 460800, romBaudrate: 115200,
      terminal: { clean: function () {}, writeLine: function () {}, write: function () {} } });
    var chip;
    try {
      await loader.main();
      chip = loader.chip && loader.chip.CHIP_NAME;
      var t = pickTarget(m, chip, u.vid);
      if (!t) throw new Error("This board (" + (chip || "unknown chip") + ") is not supported in v1.0 yet.");
      onStep("Downloading BLACKOUT.NETWORK v" + t.version + " for " + t.name + "\u2026");
      var r = await fetch(t.url, { cache: "no-store" });
      if (!r.ok) throw new Error("firmware download " + r.status);
      var buf = await r.arrayBuffer();
      if (crypto.subtle && (await sha256(buf)) !== t.sha256) throw new Error("firmware checksum mismatch");
      onStep("Flashing BLACKOUT.NETWORK v" + t.version + " \u2014 0%"); onProgress(0);
      await loader.writeFlash({
        fileArray: [{ data: new Uint8Array(buf), address: parseInt(t.offset, 16) }],
        flashMode: "keep", flashFreq: "keep", flashSize: "keep", eraseAll: false, compress: true,
        reportProgress: function (i, written, total) {
          var pct = Math.min(100, Math.round(written / total * 100));
          onProgress(pct); onStep("Flashing BLACKOUT.NETWORK v" + t.version + " \u2014 " + pct + "%");
        }
      });
      onStep("Restarting your device\u2026");
      try { await loader.after("hard_reset"); } catch (e) {}
      return { target: t, chip: chip };
    } finally {
      try { await transport.disconnect(); } catch (e) {}
    }
  }
  window.BNFlash = { flash: flash, isNrf: isNrf, usbInfo: usbInfo, hex: hex, loadManifest: loadManifest };
})();
