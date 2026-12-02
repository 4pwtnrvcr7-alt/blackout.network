/* BLACKOUT.NETWORK Messages (Comms Lab): conversations, sealed online messaging, USB radio, auto-flash. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var FW = "1.0.0", HINT_BOOT = "If it does not connect, hold the BOOT button while plugging the device in, then try again.";
  var CODE_RE = /^BN-[A-Z0-9]{4}(-[A-Z0-9]{4}){3}$/;
  var S = { link: null, dev: null, busy: false, phase: "idle", convs: [], msgs: {}, rooms: {}, active: null, compose: false, q: "",
            pendingRadio: [], recent: {}, fresh: {}, sheet: null, sound: true, disc: true, confirmDel: false, bannerT: 0 };
  var app = $("cl_app");

  /* ---------------- storage ---------------- */
  function lget(k, d) { try { var v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } }
  function lset(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  function saveConvs() { lset("bnc_convs", S.convs); }
  function msgsOf(id) { if (!S.msgs[id]) S.msgs[id] = lget("bnc_m_" + id, []); return S.msgs[id]; }
  function saveMsgs(id) { lset("bnc_m_" + id, msgsOf(id).slice(-100)); }
  function conv(id) { for (var i = 0; i < S.convs.length; i++) if (S.convs[i].id === id) return S.convs[i]; return null; }
  function isDesktop() { return window.matchMedia("(min-width: 761px)").matches; }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function myName() {
    if (S.dev && S.dev.name) return S.dev.name;
    try { var n = localStorage.getItem("bnc_name"); if (n) return n; n = "Guest-" + BNRelay.sid().slice(0, 4).toUpperCase(); localStorage.setItem("bnc_name", n); return n; } catch (e) { return "Guest"; }
  }
  function nodeId() { return S.dev && S.dev.node_id ? String(S.dev.node_id) : "!" + BNRelay.sid(); }

  /* ---------------- time ---------------- */
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  function hm(ts) { try { return new Date(ts).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }); } catch (e) { return ""; } }
  function dayStart(d) { return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime(); }
  function dayDiff(ts) { return Math.round((dayStart(new Date()) - dayStart(new Date(ts))) / 86400000); }
  function listTime(ts) {
    if (!ts) return ""; var n = dayDiff(ts);
    if (n <= 0) return hm(ts); if (n === 1) return "Yesterday"; if (n < 7) return DAYS[new Date(ts).getDay()];
    var d = new Date(ts); return (d.getMonth() + 1) + "/" + d.getDate() + "/" + String(d.getFullYear()).slice(2);
  }
  function stamp(ts) {
    var n = dayDiff(ts), d = new Date(ts);
    if (n <= 0) return "Today " + hm(ts); if (n === 1) return "Yesterday " + hm(ts);
    if (n < 7) return DAYS[d.getDay()] + " " + hm(ts);
    return MON[d.getMonth()] + " " + d.getDate() + ", " + d.getFullYear() + " at " + hm(ts);
  }

  /* ---------------- sound (Web Audio, no files) ---------------- */
  var AC = null;
  function actx() { if (AC) return AC; var C = window.AudioContext || window.webkitAudioContext; if (!C) return null; try { AC = new C(); } catch (e) { AC = null; } return AC; }
  function unlock() {
    var c = actx(); if (!c) return;
    try { if (c.state !== "running") c.resume().catch(function () {}); var b = c.createBuffer(1, 1, 22050), s = c.createBufferSource(); s.buffer = b; s.connect(c.destination); s.start(0); } catch (e) {}
  }
  ["pointerdown", "touchend", "keydown", "click"].forEach(function (ev) { window.addEventListener(ev, unlock, { passive: true }); });
  function tone(c, t, f0, f1, dur, type, peak) {
    var o = c.createOscillator(), g = c.createGain();
    o.type = type; o.frequency.setValueAtTime(f0, t); if (f1 !== f0) o.frequency.exponentialRampToValueAtTime(f1, t + dur * 0.8);
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(peak, t + 0.012); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    o.connect(g); g.connect(c.destination); o.start(t); o.stop(t + dur + 0.03);
  }
  function whoosh(c, t, dur, peak) {
    var n = Math.floor(c.sampleRate * dur), b = c.createBuffer(1, n, c.sampleRate), d = b.getChannelData(0);
    for (var i = 0; i < n; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / n);
    var s = c.createBufferSource(), f = c.createBiquadFilter(), g = c.createGain();
    s.buffer = b; f.type = "bandpass"; f.Q.value = 1.2; f.frequency.setValueAtTime(500, t); f.frequency.exponentialRampToValueAtTime(2600, t + dur);
    g.gain.setValueAtTime(peak, t); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    s.connect(f); f.connect(g); g.connect(c.destination); s.start(t);
  }
  function play(kind) {
    if (!S.sound) return;
    var c = actx(); if (!c || c.state !== "running") return;
    try {
      var t = c.currentTime + 0.01;
      if (kind === "sent") { whoosh(c, t, 0.13, 0.05); tone(c, t, 520, 900, 0.14, "sine", 0.14); }
      else { tone(c, t, 1046.5, 1046.5, 0.26, "triangle", 0.11); tone(c, t + 0.115, 1568, 1568, 0.36, "triangle", 0.11); }
    } catch (e) {}
  }

  /* ---------------- avatars ---------------- */
  function mono(c) {
    if (c.def) return "BN";
    var w = String(c.name || "?").replace(/[^A-Za-z0-9 ,]/g, " ").split(/[ ,]+/).filter(Boolean);
    if (!w.length) return "?";
    return (w.length > 1 ? w[0].charAt(0) + w[1].charAt(0) : w[0].charAt(0)).toUpperCase();
  }
  function shade(c) { var h = 0, s = c.id; for (var i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0; var g = 58 + (h % 60); return "linear-gradient(180deg,rgb(" + (g + 40) + "," + (g + 40) + "," + (g + 44) + "),rgb(" + g + "," + g + "," + (g + 4) + "))"; }
  function paintAv(el, c) { el.textContent = mono(c); el.style.background = c.def ? "linear-gradient(180deg,#fff,#c9c9cd)" : shade(c); el.style.color = c.def ? "#000" : "#fff"; }
  function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }

  /* ---------------- conversation data ---------------- */
  function lastMsg(id) { var a = msgsOf(id); return a.length ? a[a.length - 1] : null; }
  function lastTs(c) { var m = lastMsg(c.id); return m ? m.ts : (c.created || 0); }
  function unread(c) { var r = c.read || 0; return msgsOf(c.id).filter(function (m) { return m.dir === "in" && m.ts > r; }).length; }
  function viewing(id) { return S.active === id && !document.hidden && !S.compose && (isDesktop() || app.getAttribute("data-pane") === "thread"); }
  function markRead(id) { var c = conv(id); if (!c) return; var m = lastMsg(id), t = m ? m.ts : 0; if (t > (c.read || 0)) { c.read = t; saveConvs(); } }
  function isGroup(c) { if (c.kind === "group") return true; var seen = {}; msgsOf(c.id).forEach(function (m) { if (m.dir === "in") seen[m.name] = 1; }); return Object.keys(seen).length > 1; }
  function label(m) {
    if (m.on === "ok" || (!m.on && !m.rad)) return "Delivered";
    if (m.rad === "ok") return "Sent via Radio";
    if (m.on === "pending" || m.rad === "pending") return "Sending\u2026";
    return "Not Delivered";
  }
  function statusText(c) {
    var on = BNRelay.online(), radio = !!(S.link && S.dev && S.dev.radio === "ok");
    if (on && radio && c && c.def) return "Online \u00b7 Nearby Radio";
    if (on) return "Online"; if (radio && c && c.def) return "Nearby Radio"; return "Offline";
  }

  function addConv(o) {
    var c = { id: o.id || BNRelay.newId(), name: o.name, code: BNRelay.norm(o.code), kind: o.kind || "direct", pinned: !!o.pinned, read: o.read || 0, def: !!o.def, created: Date.now() };
    S.convs.push(c); saveConvs(); trackConv(c); return c;
  }
  async function trackConv(c) {
    if (!(window.crypto && crypto.subtle)) return;
    try {
      var R = await BNRelay.open(c.code); S.rooms[c.id] = R;
      BNRelay.track(R, function (m, hist) { onIncoming(c.id, m, hist); });
    } catch (e) { console.warn(e); }
  }
  function addMsg(cid, m, live) {
    var a = msgsOf(cid);
    if (m.mid) { for (var i = a.length - 1; i >= 0; i--) if (a[i].mid === m.mid) return null; }
    a.push(m); a.sort(function (x, y) { return x.ts - y.ts; });
    if (a.length > 100) a.splice(0, a.length - 100);
    saveMsgs(cid); S.fresh[m.mid || ""] = live ? 1 : 0;
    if (cid === S.active) { if (viewing(cid)) markRead(cid); renderFeed(); }
    renderList();
    return m;
  }
  function patchMsg(cid, mid, f) {
    var a = msgsOf(cid);
    for (var i = a.length - 1; i >= 0; i--) if (a[i].mid === mid) { f(a[i]); saveMsgs(cid); if (cid === S.active) renderFeed(); renderList(); return; }
  }
  function dupKey(node, text) { return (node || "?") + "|" + text; }
  function sawRecently(k) { var t = S.recent[k]; return t && Date.now() - t < 120000; }
  function remember(k) { S.recent[k] = Date.now(); }

  /* ---------------- rendering: sidebar ---------------- */
  function sorted() { return S.convs.slice().sort(function (a, b) { return lastTs(b) - lastTs(a); }); }
  function preview(c) {
    var m = lastMsg(c.id); if (!m) return "No Messages";
    return (m.dir === "in" && c.kind === "group" ? (m.name || "Unknown") + ": " : "") + m.text;
  }
  function renderList() {
    var q = S.q.trim().toLowerCase(), all = sorted();
    var match = function (c) { return !q || c.name.toLowerCase().indexOf(q) >= 0 || msgsOf(c.id).some(function (m) { return m.text.toLowerCase().indexOf(q) >= 0; }); };
    var pins = all.filter(function (c) { return c.pinned && match(c); }), rows = all.filter(function (c) { return !c.pinned && match(c); });
    var pe = $("cl_pins"); pe.innerHTML = ""; pe.hidden = !pins.length;
    pins.forEach(function (c) {
      var b = el("button", "cl-pin" + (c.id === S.active && !S.compose ? " is-sel" : "")); b.type = "button"; b.setAttribute("data-id", c.id); b.setAttribute("aria-label", c.name);
      var av = el("span", "cl-av cl-av-lg"); paintAv(av, c); b.appendChild(av);
      b.appendChild(el("span", "cl-pn", c.name));
      if (unread(c)) b.appendChild(el("i", "cl-un"));
      pe.appendChild(b);
    });
    var ul = $("cl_list"); ul.innerHTML = "";
    rows.forEach(function (c) {
      var li = el("li", "cl-li"), b = el("button", "cl-row" + (c.id === S.active && !S.compose ? " is-sel" : "")); b.type = "button"; b.setAttribute("data-id", c.id);
      var n = unread(c); if (n) b.appendChild(el("i", "cl-un"));
      var av = el("span", "cl-av"); paintAv(av, c); b.appendChild(av);
      var rb = el("span", "cl-rb"), r1 = el("span", "cl-r1"), r2 = el("span", "cl-r2");
      r1.appendChild(el("b", "cl-rn", c.name)); r1.appendChild(el("time", "cl-rt", listTime(lastMsg(c.id) ? lastTs(c) : 0)));
      r2.appendChild(el("span", "cl-pv" + (n ? " is-un" : ""), preview(c)));
      rb.appendChild(r1); rb.appendChild(r2); b.appendChild(rb); li.appendChild(b); ul.appendChild(li);
    });
    var em = $("cl_empty");
    em.hidden = !!(pins.length || rows.length);
    em.textContent = q ? "No Results" : "No Conversations";
    paintBadges();
  }
  function paintBadges() { $("cl_set_dot").hidden = !S.link; }

  /* ---------------- rendering: thread ---------------- */
  function renderHead() {
    var c = conv(S.active), nw = S.compose;
    $("cl_thead").hidden = nw || !c; $("cl_tonew").hidden = !nw;
    if (!c || nw) return;
    paintAv($("cl_tav"), c);
    $("cl_tname").textContent = c.name; $("cl_tstat").textContent = statusText(c);
    $("cl_tstat").setAttribute("data-s", BNRelay.online() ? "on" : (S.link ? "radio" : "off"));
  }
  function renderFeed() {
    var feed = $("cl_feed"), c = conv(S.active);
    var atEnd = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 90;
    feed.innerHTML = "";
    $("cl_comp").hidden = !c && !S.compose;
    if (!c || S.compose) { return; }
    var a = msgsOf(c.id), grp = isGroup(c), lastOut = -1, i;
    for (i = a.length - 1; i >= 0; i--) if (a[i].dir === "out") { lastOut = i; break; }
    for (i = 0; i < a.length; i++) {
      var m = a[i], p = a[i - 1], n = a[i + 1];
      if (!p || m.ts - p.ts > 15 * 60000 || dayDiff(m.ts) !== dayDiff(p.ts)) feed.appendChild(el("li", "cl-ts", stamp(m.ts)));
      var first = !p || p.dir !== m.dir || m.ts - p.ts > 15 * 60000 || (m.dir === "in" && p.name !== m.name);
      var last = !n || n.dir !== m.dir || n.ts - m.ts > 15 * 60000 || (m.dir === "in" && n.name !== m.name);
      var li = el("li", "cl-m " + (m.dir === "out" ? "cl-out" : "cl-inc") + (first ? " is-first" : "") + (last ? " is-last" : ""));
      if (m.dir === "in" && first && grp) li.appendChild(el("span", "cl-who", m.name || "Unknown"));
      var b = el("div", "cl-bub" + (last ? " tail" : "") + (S.fresh[m.mid || ""] ? " pop" : ""), m.text);
      li.appendChild(b); feed.appendChild(li);
      if (i === lastOut) feed.appendChild(el("li", "cl-dlv", label(m)));
    }
    S.fresh = {};
    if (atEnd || S.forceBottom) feed.scrollTop = feed.scrollHeight;
    S.forceBottom = false;
  }

  /* ---------------- navigation ---------------- */
  function select(id, push) {
    S.compose = false; S.active = id; if (id) { S.forceBottom = true; if (!isDesktop() || push) app.setAttribute("data-pane", "thread"); }
    var c = conv(id);
    if (c && viewing(id)) markRead(id);
    renderHead(); renderFeed(); renderList();
    if (c && isDesktop()) setTimeout(function () { $("cl_in").focus(); }, 30);
  }
  function showList() { S.compose = false; app.setAttribute("data-pane", "list"); if (!isDesktop()) S.active = null; renderHead(); renderFeed(); renderList(); }
  function newMessage() {
    S.compose = true; app.setAttribute("data-pane", "thread"); $("cl_to").value = ""; $("cl_toerr").hidden = true;
    renderHead(); renderFeed(); renderList(); $("cl_comp").hidden = false;
    setTimeout(function () { $("cl_to").focus(); }, 30);
  }
  function cancelNew() { S.compose = false; if (isDesktop()) { if (!conv(S.active) && S.convs.length) S.active = sorted()[0].id; select(S.active); } else showList(); }

  /* ---------------- start a conversation ---------------- */
  function parseJoin(t) {
    var m = /#join=([^&\s]+)(?:&n=([^&\s]+))?/.exec(t);
    if (m) { try { return { code: decodeURIComponent(m[1]).toUpperCase(), name: m[2] ? decodeURIComponent(m[2]) : "" }; } catch (e) {} }
    var u = BNRelay.norm(t);
    if (CODE_RE.test(u) || u === BNRelay.DEFAULT) return { code: u, name: "" };
    return null;
  }
  function createFromTo(text) {
    var t = String(text || "").trim(); if (!t) return null;
    var j = parseJoin(t), c;
    if (j) {
      c = S.convs.filter(function (x) { return x.code === BNRelay.norm(j.code); })[0];
      if (!c) c = addConv({ name: (j.code === BNRelay.DEFAULT ? "BLACKOUT.NETWORK" : (j.name || "New Group")).slice(0, 40), code: j.code, kind: "group" });
    } else {
      var names = t.split(",").map(function (x) { return x.trim(); }).filter(Boolean).slice(0, 8), name = names.join(", ").slice(0, 40);
      c = S.convs.filter(function (x) { return !x.def && x.name.toLowerCase() === name.toLowerCase(); })[0];
      if (!c) c = addConv({ name: name, code: BNRelay.code(), kind: names.length > 1 ? "group" : "direct" });
    }
    S.compose = false; select(c.id, true);
    return c;
  }

  /* ---------------- sending ---------------- */
  async function send(text) {
    text = String(text || "").trim().slice(0, 180);
    if (!text) return;
    var c = conv(S.active);
    if (S.compose) { c = createFromTo($("cl_to").value); if (!c) { $("cl_to").focus(); return; } }
    if (!c) return;
    var cid = c.id, mid = BNRelay.newId(), ts = Date.now();
    var hasRadio = !!(S.link && S.dev && S.dev.radio === "ok"), viaRadio = !!(S.link && c.def), online = navigator.onLine !== false;
    addMsg(cid, { mid: mid, dir: "out", text: text, ts: ts, on: online ? "pending" : "fail", rad: viaRadio ? (hasRadio ? "pending" : "fail") : "" }, true);
    S.forceBottom = true; renderFeed(); play("sent");
    if (viaRadio) {
      S.pendingRadio.push({ cid: cid, mid: mid });
      S.link.send({ cmd: "send", to: "broadcast", text: text }).catch(function () { patchMsg(cid, mid, function (m) { m.rad = "fail"; }); });
    }
    if (online) {
      var R = S.rooms[cid], disc = S.disc;
      try { if (!R) throw new Error("not ready"); await BNRelay.send(R, { v: 1, mid: mid, name: myName(), text: text, node: disc && S.dev ? S.dev.node_id : null, ts: ts }); patchMsg(cid, mid, function (m) { m.on = "ok"; }); }
      catch (e) { patchMsg(cid, mid, function (m) { m.on = "fail"; }); }
    }
  }
  function onIncoming(cid, m, hist) {
    if (!m || typeof m.text !== "string") return;
    if (m._sid === BNRelay.sid() || (m.mid && msgsOf(cid).some(function (x) { return x.mid === m.mid; }))) return;
    var k = dupKey(m.node, m.text); if (m.node && sawRecently(k) && !hist) return; if (m.node) remember(k);
    var ok = addMsg(cid, { mid: m.mid || ("r" + m._ts + (m._sid || "")), dir: "in", name: String(m.name || "Unknown").slice(0, 32), text: m.text.slice(0, 500), ts: m._ts || m.ts || Date.now() }, !hist);
    if (ok && !hist) { play("received"); notifyTitle(); }
  }
  function onDevice(m) {
    if (!m || !m.evt) return;
    var d = S.convs.filter(function (c) { return c.def; })[0];
    if (m.evt === "rx") {
      var k = dupKey(m.from, m.text); if (sawRecently(k)) return; remember(k);
      if (d && addMsg(d.id, { mid: "x" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6), dir: "in", name: m.name || m.from || "Nearby", text: String(m.text || "").slice(0, 500), ts: Date.now(), via: "radio" }, true)) { play("received"); notifyTitle(); }
    } else if (m.evt === "sent") {
      var p = S.pendingRadio.shift(); if (p) patchMsg(p.cid, p.mid, function (x) { x.rad = m.radio_tx ? "ok" : "fail"; });
    } else if (m.evt === "name_set") { if (S.dev) S.dev.name = m.name; paintAll(); }
    else if (m.evt === "ready") { S.dev = m; paintAll(); }
  }
  var baseTitle = document.title, tTimer = 0;
  function notifyTitle() {
    if (!document.hidden) return;
    document.title = "\u25cf Messages | BLACKOUT.NETWORK";
    clearTimeout(tTimer);
  }
  document.addEventListener("visibilitychange", function () { if (!document.hidden) { document.title = baseTitle; if (S.active) { markRead(S.active); renderList(); } } });

  /* ---------------- device sheet pieces ---------------- */
  function status(t) { $("cl_status").textContent = t; $("cl_banner_t").textContent = t; }
  function log(t) { $("cl_log").textContent = t || ""; }
  function bar(p) {
    var b = $("cl_bar"); if (p == null) { b.hidden = true; return; }
    b.hidden = false; $("cl_bar_fill").style.width = p + "%";
  }
  function banner(show, auto) {
    var b = $("cl_banner"); b.hidden = !show; clearTimeout(S.bannerT);
    if (show && auto) S.bannerT = setTimeout(function () { b.hidden = true; }, auto);
  }
  function qrSvg(text) {
    if (typeof qrcode !== "function") return "";
    var q = qrcode(0, "M"); q.addData(text); q.make();
    var n = q.getModuleCount(), pad = 3, d = "";
    for (var r = 0; r < n; r++) for (var c = 0; c < n; c++) if (q.isDark(r, c)) d += "M" + (c + pad) + " " + (r + pad) + "h1v1h-1z";
    var s = n + pad * 2;
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + s + " " + s + '" role="img" aria-label="QR code" shape-rendering="crispEdges"><rect width="' + s + '" height="' + s + '" fill="#fff"/><path d="' + d + '" fill="#000"/></svg>';
  }
  function paintHardware() {
    var plug = $("cl_plug"), note = $("cl_note"), un = $("cl_unplug"), dv = $("cl_dev");
    un.hidden = !S.link; dv.hidden = !S.link;
    if (S.link && S.dev) {
      var ok = S.dev.radio === "ok";
      $("cl_status").textContent = "Connected \u00b7 " + (S.dev.name || "BLACKOUT.NETWORK");
      dv.textContent = "BLACKOUT.NETWORK v" + (S.dev.fw || FW) + " \u00b7 " + (ok ? "Radio ready \u00b7 " + Number(S.dev.freq || 915).toFixed(0) + " MHz" : "No radio found");
      plug.hidden = true; note.textContent = "Your device is connected over USB. Messages to Everyone Nearby also go out over radio.";
      return;
    }
    if (S.busy) return;
    if (window.BNSerialOK) {
      status(S.phase === "lost" ? "Device disconnected. Plug it back in to reconnect." : "Plug in your BLACKOUT.NETWORK device.");
      plug.hidden = false; note.textContent = "Plug in your device over USB. Chrome asks once to confirm the port\u2014after that it\u2019s automatic.";
    } else {
      var ios = /iPad|iPhone|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
      $("cl_status").textContent = ios ? "Messages are live." : "This browser cannot reach USB devices.";
      plug.hidden = true;
      note.textContent = "USB setup and auto-flashing use Chrome or Edge on a Mac or PC" + (ios ? "; iPhone and iPad browsers do not allow web pages to talk to USB devices yet" : "") + ". Messages work everywhere.";
    }
  }
  function paintSettings() {
    $("cl_name_in").value = myName();
    var sn = $("cl_snd"); sn.textContent = S.sound ? "On" : "Off"; sn.setAttribute("aria-checked", String(S.sound));
    var ds = $("cl_disc"); ds.textContent = S.disc ? "Discoverable" : "Private"; ds.setAttribute("aria-checked", String(S.disc));
    $("cl_disc_n").textContent = S.disc ? "Discoverable: your node ID is shared with messages you send." : "Private: your node ID is left out of messages you send.";
    var id = nodeId(); $("cl_node").textContent = id; $("cl_node_s").textContent = S.link ? "Your connected device" : "This browser \u00b7 no device connected";
    try { $("cl_qr").innerHTML = qrSvg("bn:node:" + id); } catch (e) { $("cl_qr").textContent = ""; }
    paintHardware();
  }
  function paintAll() { renderHead(); renderList(); paintBadges(); if (S.sheet === "set") paintSettings(); }

  /* ---------------- sheets ---------------- */
  function openSheet(which) {
    closeSheet(); S.sheet = which; S.confirmDel = false;
    var id = which === "set" ? "cl_sheet_set" : "cl_sheet_info";
    if (which === "set") paintSettings(); else paintInfo();
    $(id).hidden = false; app.classList.add("has-sheet");
    setTimeout(function () { var f = $(id).querySelector("button.cl-pri"); if (f) f.focus({ preventScroll: true }); }, 30);
  }
  function closeSheet() { $("cl_sheet_set").hidden = true; $("cl_sheet_info").hidden = true; S.sheet = null; app.classList.remove("has-sheet"); }
  function paintInfo() {
    var c = conv(S.active); if (!c) return;
    paintAv($("cl_iav"), c); $("cl_iname").textContent = c.name; $("cl_ren_in").value = c.name;
    $("cl_pin").textContent = c.pinned ? "Unpin" : "Pin";
    $("cl_del").hidden = !!c.def; $("cl_del").textContent = S.confirmDel ? "Tap Again to Delete" : "Delete Conversation";
    $("cl_copy_code").textContent = "Copy Invite Code"; $("cl_copy_link").textContent = "Copy Invite Link";
  }
  function inviteLink(c) { return location.origin + "/comms/lab#join=" + encodeURIComponent(c.code) + "&n=" + encodeURIComponent(c.name); }
  function copy(text, btn, orig) {
    var done = function () { btn.textContent = "Copied"; setTimeout(function () { btn.textContent = orig; }, 1500); };
    var fb = function () { var t = document.createElement("textarea"); t.value = text; t.style.cssText = "position:fixed;opacity:0"; document.body.appendChild(t); t.select(); try { document.execCommand("copy"); } catch (e) {} t.remove(); done(); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, fb); else fb();
  }

  /* ---------------- device pipeline (auto-detect, auto-flash) ---------------- */
  function attach(link, ready) {
    S.link = link; S.dev = ready; S.phase = "ready"; link.on(onDevice);
    bar(null); log(""); status("Device ready."); banner(true, 3500); paintAll(); paintHardware();
    renderList(); renderHead();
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
      plug.hidden = true; bar(null); banner(true);
      var u = BNFlash.usbInfo(port);
      status("Device found. Checking firmware\u2026"); log("USB " + BNFlash.hex(u.vid) + ":" + BNFlash.hex(u.pid));
      var got = await tryOpen(port, 2400);
      if (got && got.ready.fw === FW) { S.busy = false; attach(got.link, got.ready); return; }
      if (got) await got.link.close();
      if (BNFlash.isNrf(port)) {
        status("nRF52840 hardware detected.");
        log("v1.0 auto-flashes ESP32 and ESP32-S3 boards. nRF52840 support is next. Messages still work online.");
        plug.hidden = false; return;
      }
      S.phase = "flash";
      var res = await BNFlash.flash(port, status, bar, log);
      S.phase = "reboot"; bar(100);
      status("Opening messages\u2026"); log(res.target.name + " (" + res.chip + ")");
      var deadline = Date.now() + 25000;
      while (Date.now() < deadline) {
        var ports = await navigator.serial.getPorts();
        for (var i = 0; i < ports.length; i++) {
          var g = await tryOpen(ports[i], 2500);
          if (g) { S.busy = false; attach(g.link, g.ready); return; }
        }
        await sleep(700);
      }
      throw new Error("The device was flashed but did not answer after restarting. Unplug it and plug it back in.");
    } catch (e) {
      console.warn(e);
      S.phase = "idle"; bar(null);
      status("Could not finish setup.");
      var em = (e && e.message) || "";
      var busy = /already open|failed to open|access denied|in use/i.test(em) ? "Another tab or app may be using this device. Close other tabs with Messages open, then try again. " : "";
      log((em ? em + " " : "") + busy + HINT_BOOT);
      plug.hidden = false; banner(true);
    } finally { S.busy = false; }
  }
  async function disconnect() {
    var l = S.link; S.link = null; S.dev = null; S.pendingRadio = []; S.phase = "idle";
    if (l) await l.close();
    banner(false); paintAll(); paintHardware();
  }

  /* ---------------- boot ---------------- */
  function loadConvs() {
    S.convs = lget("bnc_convs", []);
    if (!Array.isArray(S.convs)) S.convs = [];
    S.convs = S.convs.filter(function (c) { return c && c.id && c.name && c.code; });
    if (!S.convs.some(function (c) { return c.def; })) {
      S.convs.unshift({ id: "default", name: "BLACKOUT.NETWORK", code: BNRelay.DEFAULT, kind: "group", pinned: false, read: 0, def: true, created: Date.now() });
      var old = ""; try { old = localStorage.getItem("bnc_room") || ""; } catch (e) {}
      if (old && BNRelay.norm(old) !== BNRelay.DEFAULT) S.convs.push({ id: BNRelay.newId(), name: old.slice(0, 40), code: BNRelay.norm(old), kind: "group", pinned: false, read: 0, def: false, created: Date.now() });
    }
    saveConvs();
  }
  function bind() {
    $("cl_set").addEventListener("click", function () { openSheet("set"); });
    $("cl_banner_go").addEventListener("click", function () { openSheet("set"); });
    $("cl_set_done").addEventListener("click", closeSheet);
    $("cl_info_done").addEventListener("click", closeSheet);
    ["cl_sheet_set", "cl_sheet_info"].forEach(function (id) { $(id).addEventListener("click", function (e) { if (e.target === $(id)) closeSheet(); }); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") { if (S.sheet) closeSheet(); else if (S.compose) cancelNew(); } });
    $("cl_new").addEventListener("click", newMessage);
    $("cl_q").addEventListener("input", function () { S.q = this.value; renderList(); });
    function pick(e) { var b = e.target.closest && e.target.closest("[data-id]"); if (b) select(b.getAttribute("data-id"), true); }
    $("cl_list").addEventListener("click", pick); $("cl_pins").addEventListener("click", pick);
    $("cl_back").addEventListener("click", showList); $("cl_to_back").addEventListener("click", cancelNew);
    $("cl_info").addEventListener("click", function () { if (conv(S.active)) openSheet("info"); });
    $("cl_to_x").addEventListener("click", cancelNew);
    $("cl_to_go").addEventListener("click", function () { var c = createFromTo($("cl_to").value); if (!c) $("cl_to").focus(); });
    $("cl_to").addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); $("cl_to_go").click(); } });
    var inp = $("cl_in");
    function grow() { inp.style.height = "auto"; inp.style.height = Math.min(inp.scrollHeight, 120) + "px"; }
    inp.addEventListener("input", grow);
    inp.addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("cl_comp").requestSubmit ? $("cl_comp").requestSubmit() : $("cl_send").click(); } });
    $("cl_comp").addEventListener("submit", function (e) { e.preventDefault(); var t = inp.value; inp.value = ""; grow(); send(t); inp.focus(); });
    $("cl_name_save").addEventListener("click", async function () {
      var v = $("cl_name_in").value.replace(/[|\n\r]/g, " ").trim().slice(0, 24); if (!v) return;
      try { localStorage.setItem("bnc_name", v); } catch (e) {}
      if (S.link) { try { await S.link.send({ cmd: "set_name", name: v }); } catch (e) {} }
      this.textContent = "Saved"; var b = this; setTimeout(function () { b.textContent = "Save"; }, 1400); paintSettings();
    });
    $("cl_snd").addEventListener("click", function () { S.sound = !S.sound; lset("bnc_sound", S.sound ? 1 : 0); paintSettings(); unlock(); if (S.sound) play("received"); });
    $("cl_disc").addEventListener("click", function () { S.disc = !S.disc; lset("bnc_disc", S.disc ? 1 : 0); paintSettings(); });
    $("cl_unplug").addEventListener("click", disconnect);
    $("cl_plug").addEventListener("click", async function () {
      try { var p = await navigator.serial.requestPort(); closeSheet(); pipeline(p); }
      catch (e) { log("No device selected. Plug it in, then choose it in the list."); }
    });
    $("cl_ren_save").addEventListener("click", function () {
      var c = conv(S.active), v = $("cl_ren_in").value.trim().slice(0, 40); if (!c || !v) return;
      c.name = v; saveConvs(); paintInfo(); renderHead(); renderList();
    });
    $("cl_pin").addEventListener("click", function () { var c = conv(S.active); if (!c) return; c.pinned = !c.pinned; saveConvs(); paintInfo(); renderList(); });
    $("cl_copy_code").addEventListener("click", function () { var c = conv(S.active); if (c) copy(c.code, this, "Copy Invite Code"); });
    $("cl_copy_link").addEventListener("click", function () { var c = conv(S.active); if (c) copy(inviteLink(c), this, "Copy Invite Link"); });
    $("cl_clear").addEventListener("click", function () {
      var c = conv(S.active); if (!c) return; S.msgs[c.id] = []; saveMsgs(c.id); c.read = Date.now(); saveConvs(); renderFeed(); renderList(); closeSheet();
    });
    $("cl_del").addEventListener("click", function () {
      var c = conv(S.active); if (!c || c.def) return;
      if (!S.confirmDel) { S.confirmDel = true; paintInfo(); return; }
      var R = S.rooms[c.id]; if (R) BNRelay.untrack(R); delete S.rooms[c.id];
      S.convs = S.convs.filter(function (x) { return x.id !== c.id; }); saveConvs();
      try { localStorage.removeItem("bnc_m_" + c.id); } catch (e) {} delete S.msgs[c.id];
      closeSheet(); S.active = null; if (isDesktop() && S.convs.length) select(sorted()[0].id); else showList();
    });
    window.addEventListener("resize", function () { if (isDesktop()) { app.setAttribute("data-pane", "list"); if (!S.active && S.convs.length && !S.compose) select(sorted()[0].id); } });
  }
  async function start() {
    try { await boot(); }
    catch (e) { console.warn(e); window.BNBooted = true; if (window.BNBootFail) window.BNBootFail("Startup error: " + (e && e.message ? e.message : e)); }
  }
  async function boot() {
    S.sound = lget("bnc_sound", 1) !== 0; S.disc = lget("bnc_disc", 1) !== 0;
    loadConvs(); bind();
    var hashStr = (location.hash || "").indexOf("#join=") === 0 ? location.hash : "";
    paintHardware(); renderList();
    if (isDesktop() && S.convs.length) { S.active = sorted()[0].id; renderHead(); renderFeed(); renderList(); if (viewing(S.active)) markRead(S.active); }
    window.BNBooted = true;
    if (window.crypto && crypto.subtle) {
      BNRelay.start(function () { renderHead(); });
      await Promise.all(S.convs.map(trackConv));
    }
    if (hashStr) { try { history.replaceState(null, "", location.pathname); } catch (e) {} createFromTo(hashStr); }
    if (window.BNSerialOK) try {
      navigator.serial.addEventListener("connect", function (e) { pipeline(e.target || e.port); });
      navigator.serial.addEventListener("disconnect", function (e) {
        var p = e.target || e.port;
        if (S.link && S.link.port === p && S.phase === "ready") { S.link.open = false; S.link = null; S.dev = null; S.phase = "lost"; paintAll(); paintHardware(); }
      });
      try { var ports = await navigator.serial.getPorts(); if (ports.length) pipeline(ports[0]); } catch (e) {}
    } catch (e) { console.warn(e); }
    window.BNComms = { send: send, state: S, play: play };
  }
  if ($("cl_app")) start(); else document.addEventListener("DOMContentLoaded", start);   /* inlined after the markup: boot now */
})();
