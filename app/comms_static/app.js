/* BLACKOUT.NETWORK Comms Lab v1.0: plug in -> detect -> flash if needed -> messaging. Online relay + USB radio. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var FW = "1.0.0", HINT_BOOT = "If it does not connect, hold the BOOT button while plugging the device in, then try again.";
  var S = { link: null, dev: null, busy: false, phase: "idle", view: "connect", seen: {}, recent: {}, pendingRadio: [], els: {} };
  var app = $("cl_app");

  function status(t) { $("cl_status").textContent = t; }
  function log(t) { $("cl_log").textContent = t || ""; }
  function bar(p) { var b = $("cl_bar"); if (p == null) { b.hidden = true; return; } b.hidden = false; $("cl_bar_fill").style.width = p + "%"; }
  function view(v) { S.view = v; app.setAttribute("data-view", v); $("cl_connect").hidden = v !== "connect"; $("cl_msg").hidden = v !== "msg"; if (v === "msg") setTimeout(function () { $("cl_in").focus(); }, 50); }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function hm(ts) { try { return new Date(ts).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }); } catch (e) { return ""; } }
  function myName() {
    if (S.dev && S.dev.name) return S.dev.name;
    try { var n = localStorage.getItem("bnc_name"); if (n) return n; n = "Guest-" + BNRelay.sid().slice(0, 4).toUpperCase(); localStorage.setItem("bnc_name", n); return n; } catch (e) { return "Guest"; }
  }

  /* ---------------- top bar ---------------- */
  function paintBar() {
    $("cl_name").textContent = myName();
    var on = BNRelay.online(), mode = $("cl_mode");
    $("cl_mode_t").textContent = on ? "ONLINE RELAY" : (S.link ? "OFF-GRID RADIO" : "OFFLINE");
    mode.classList.toggle("is-on", on); mode.classList.toggle("is-off", !on);
    var r = $("cl_radio");
    r.hidden = !S.link;
    if (S.link && S.dev) {
      var ok = S.dev.radio === "ok";
      $("cl_radio_t").textContent = ok ? "RADIO READY \u00b7 " + Number(S.dev.freq || 915).toFixed(0) + " MHz" : "USB CONNECTED \u00b7 NO RADIO";
      r.classList.toggle("is-on", ok); r.classList.toggle("is-warn", !ok);
    }
    $("cl_fw").hidden = !S.link; if (S.dev) $("cl_fw").textContent = "v" + (S.dev.fw || FW);
    $("cl_disc").textContent = S.link ? "Disconnect" : "Leave";
    var ch = BNRelay.channel();
    $("cl_chan").textContent = "Channel: " + ch + " \u00b7 end-to-end encrypted" + (S.link && S.dev ? " \u00b7 device " + S.dev.node_id : "");
  }

  /* ---------------- feed ---------------- */
  function addMsg(m) {
    var li = document.createElement("li");
    li.className = "cl-m " + (m.dir === "out" ? "cl-out" : m.dir === "sys" ? "cl-sys" : "cl-inc");
    if (m.dir !== "sys") {
      var who = document.createElement("div"); who.className = "cl-who";
      var bits = [m.dir === "out" ? "You" : (m.name || "Unknown"), hm(m.ts || Date.now())];
      if (m.rssi != null) bits.push(m.rssi + " dBm" + (m.snr != null ? " \u00b7 SNR " + m.snr : ""));
      who.textContent = bits.join(" \u00b7 ");
      li.appendChild(who);
    }
    var b = document.createElement("div"); b.className = "cl-bub"; b.textContent = m.text; li.appendChild(b);
    var meta = document.createElement("div"); meta.className = "cl-meta"; meta.textContent = m.meta || ""; li.appendChild(meta);
    var feed = $("cl_feed"), atEnd = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 80;
    feed.appendChild(li);
    while (feed.children.length > 300) feed.removeChild(feed.firstChild);
    if (atEnd || m.dir === "out") feed.scrollTop = feed.scrollHeight;
    if (m.mid) { S.els[m.mid] = { li: li, meta: meta, relay: "", radio: m.radio || "" }; setMeta(m.mid, "relay", m.relay || ""); }
    return li;
  }
  function setMeta(mid, key, val) {
    var e = S.els[mid]; if (!e) return; e[key] = val;
    var parts = []; if (e.relay) parts.push("Relay " + e.relay); if (e.radio) parts.push("Radio " + e.radio);
    e.meta.textContent = parts.join(" \u00b7 ");
  }
  function dupKey(node, text) { return (node || "?") + "|" + text; }
  function sawRecently(k) { var t = S.recent[k]; return t && Date.now() - t < 120000; }
  function remember(k) { S.recent[k] = Date.now(); }

  /* ---------------- sending ---------------- */
  async function send(text) {
    text = String(text || "").trim().slice(0, 180);
    if (!text) return;
    var mid = BNRelay.newId(); S.seen[mid] = 1;
    var hasRadio = !!(S.link && S.dev && S.dev.radio === "ok"), online = navigator.onLine !== false;
    addMsg({ dir: "out", text: text, ts: Date.now(), mid: mid, relay: online ? "sending" : "", radio: S.link ? (hasRadio ? "sending" : "no radio") : "" });
    if (S.link) {
      S.pendingRadio.push(mid);
      S.link.send({ cmd: "send", to: "broadcast", text: text }).catch(function () { setMeta(mid, "radio", "failed"); });
    }
    if (online) {
      try { await BNRelay.send({ v: 1, mid: mid, name: myName(), text: text, node: S.dev ? S.dev.node_id : null, ts: Date.now() }); setMeta(mid, "relay", "sent"); }
      catch (e) { setMeta(mid, "relay", "offline"); }
    }
    paintBar();
  }
  function onRelay(m) {
    if (!m || typeof m.text !== "string") return;
    if (m._sid === BNRelay.sid() || (m.mid && S.seen[m.mid])) return;
    if (m.mid) S.seen[m.mid] = 1;
    var k = dupKey(m.node, m.text); if (m.node && sawRecently(k)) return; if (m.node) remember(k);
    addMsg({ dir: "in", name: String(m.name || "Unknown").slice(0, 32), text: m.text.slice(0, 500), ts: m._ts || m.ts, meta: "via relay" });
  }
  function onDevice(m) {
    if (!m || !m.evt) return;
    if (m.evt === "rx") {
      var k = dupKey(m.from, m.text); if (sawRecently(k)) return; remember(k);
      addMsg({ dir: "in", name: m.name || m.from, text: m.text, ts: Date.now(), rssi: m.rssi, snr: m.snr, meta: "via radio" });
    } else if (m.evt === "sent") {
      var mid = S.pendingRadio.shift(); if (mid) setMeta(mid, "radio", m.radio_tx ? "sent" : "not sent");
    } else if (m.evt === "name_set") { if (S.dev) S.dev.name = m.name; paintBar(); }
    else if (m.evt === "ready") { S.dev = m; paintBar(); }
  }

  /* ---------------- device pipeline ---------------- */
  function attach(link, ready) {
    S.link = link; S.dev = ready; S.phase = "ready"; link.on(onDevice);
    bar(null); log(""); paintBar(); view("msg");
    addMsg({ dir: "sys", text: "Connected to " + ready.name + " (" + ready.board + ", firmware v" + ready.fw + (ready.radio === "ok" ? ", radio ready" : ", no radio found") + ")." });
  }
  async function tryOpen(port, ms) {
    var link = new BNLink(port);
    try { await link.start(); } catch (e) { return null; }
    var r = await link.probe(ms);
    if (r) return { link: link, ready: r };
    await link.close(); return null;
  }
  async function pipeline(port) {
    if (S.busy || S.link) return;
    S.busy = true; S.phase = "probe";
    var plug = $("cl_plug");
    try {
      plug.hidden = true; bar(null);
      var u = BNFlash.usbInfo(port);
      status("Device found. Checking firmware\u2026"); log("USB " + BNFlash.hex(u.vid) + ":" + BNFlash.hex(u.pid));
      var got = await tryOpen(port, 2400);
      if (got && got.ready.fw === FW) { attach(got.link, got.ready); return; }
      if (got) await got.link.close();
      if (BNFlash.isNrf(port)) {
        status("nRF52840 hardware detected.");
        log("v1.0 auto-flashes ESP32 and ESP32-S3 boards. nRF52840 support is next. You can still chat on the online relay.");
        plug.hidden = false; return;
      }
      S.phase = "flash";
      var res = await BNFlash.flash(port, status, bar, log);
      S.phase = "reboot"; bar(100);
      status("Opening messaging\u2026"); log(res.target.name + " (" + res.chip + ")");
      var deadline = Date.now() + 25000;
      while (Date.now() < deadline) {
        var ports = await navigator.serial.getPorts();
        for (var i = 0; i < ports.length; i++) {
          var g = await tryOpen(ports[i], 2500);
          if (g) { attach(g.link, g.ready); return; }
        }
        await sleep(700);
      }
      throw new Error("The device was flashed but did not answer after restarting. Unplug it and plug it back in.");
    } catch (e) {
      console.warn(e);
      S.phase = "idle"; bar(null);
      status("Could not finish setup.");
      var em = (e && e.message) || "";
      var busy = /already open|failed to open|access denied|in use/i.test(em) ? "Another tab or app may be using this device. Close other Comms Lab tabs, then try again. " : "";
      log((em ? em + " " : "") + busy + HINT_BOOT);
      plug.hidden = false;
    } finally { S.busy = false; }
  }
  async function disconnect() {
    var l = S.link; S.link = null; S.dev = null; S.pendingRadio = []; S.phase = "idle";
    if (l) await l.close();
    paintBar(); bootConnect(true);
  }

  /* ---------------- relay ---------------- */
  async function openRelay() {
    view("msg"); paintBar();
    if (!$("cl_feed").children.length) addMsg({ dir: "sys", text: "Online relay open on " + BNRelay.channel() + ". Messages are sealed in your browser before they leave it." });
  }
  async function changeRoom() {
    var cur = BNRelay.channel() === BNRelay.DEFAULT ? "" : BNRelay.channel();
    var v = window.prompt("Private channel code (leave empty for " + BNRelay.DEFAULT + "). Everyone with the same code can read the channel.", cur);
    if (v === null) return;
    await BNRelay.join(v); S.seen = {}; S.els = {}; $("cl_feed").innerHTML = "";
    addMsg({ dir: "sys", text: "Switched to " + BNRelay.channel() + "." }); BNRelay.pollOnce(); paintBar();
  }
  async function rename() {
    var v = window.prompt("Device name", myName()); if (v === null) return;
    v = v.replace(/[|\n\r]/g, " ").trim().slice(0, 24); if (!v) return;
    if (S.link) { try { await S.link.send({ cmd: "set_name", name: v }); } catch (e) {} }
    else { try { localStorage.setItem("bnc_name", v); } catch (e) {} }
    paintBar();
  }

  /* ---------------- boot ---------------- */
  function bootConnect(again) {
    view("connect"); bar(null); log("");
    var relayBtn = $("cl_relay"), plug = $("cl_plug"), note = $("cl_note");
    if (window.BNSerialOK) {
      status(again ? "Device disconnected. Plug it back in to reconnect." : "Plug in your BLACKOUT.NETWORK device.");
      plug.hidden = false; relayBtn.className = "cl-btn cl-sec";
      note.textContent = "Plug in your device over USB. Chrome asks once to confirm the port\u2014after that it\u2019s automatic.";
    } else {
      var ios = /iPad|iPhone|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
      status(ios ? "Chat live on the online relay." : "This browser cannot reach USB devices.");
      plug.hidden = true; relayBtn.className = "cl-btn cl-pri";
      note.textContent = "USB setup and auto-flashing need Chrome or Edge on a Mac or PC" + (ios ? "; iPhone and iPad browsers do not allow web pages to talk to USB devices yet" : "") + ". You can still chat with every connected device on the encrypted online relay.";
    }
  }
  async function start() {
    try { await boot(); }
    catch (e) {
      console.warn(e); window.BNBooted = true;
      try { bootConnect(false); } catch (e2) {}
      log("Startup error: " + (e && e.message ? e.message : e));
    }
  }
  async function boot() {
    $("cl_relay").addEventListener("click", openRelay);
    $("cl_room").addEventListener("click", changeRoom);
    $("cl_name").addEventListener("click", rename);
    $("cl_disc").addEventListener("click", disconnect);
    $("cl_comp").addEventListener("submit", function (e) { e.preventDefault(); var i = $("cl_in"); var t = i.value; i.value = ""; send(t); });
    $("cl_plug").addEventListener("click", async function () {
      try { var p = await navigator.serial.requestPort(); pipeline(p); }
      catch (e) { log("No device selected. Plug it in, then choose it in the list."); }
    });
    bootConnect(false); window.BNBooted = true;
    if (window.crypto && crypto.subtle) {
      try { await BNRelay.join(BNRelay.saved()); BNRelay.start(onRelay, paintBar); } catch (e) { console.warn(e); }
    } else { $("cl_relay").hidden = true; }
    if (window.BNSerialOK) {
      navigator.serial.addEventListener("connect", function (e) { pipeline(e.target || e.port); });
      navigator.serial.addEventListener("disconnect", function (e) {
        var p = e.target || e.port;
        if (S.link && S.link.port === p && S.phase === "ready") { S.link.open = false; S.link = null; S.dev = null; paintBar(); bootConnect(true); }
      });
      try { var ports = await navigator.serial.getPorts(); if (ports.length) pipeline(ports[0]); } catch (e) {}
    }
    window.BNComms = { send: send, openRelay: openRelay, state: S };
  }
  if ($("cl_app")) start(); else document.addEventListener("DOMContentLoaded", start);   /* inlined after the markup: boot now */
})();
