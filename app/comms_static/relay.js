/* BLACKOUT.NETWORK Comms Lab v1.0: blind online relay. Messages are sealed in this browser with AES-GCM-256
   (key from the channel passphrase via PBKDF2). The server only stores ciphertext, briefly, in memory. */
(function () {
  "use strict";
  var DEFAULT = "BLACKOUT GLOBAL TEST", te = new TextEncoder(), td = new TextDecoder();
  var S = { key: null, room: null, pass: DEFAULT, after: 0, epoch: null, timer: null, onMsg: null, onState: null,
            online: false, sid: null, busy: false, fails: 0, slow: 0 };
  function b64(u8) { var s = ""; for (var i = 0; i < u8.length; i++) s += String.fromCharCode(u8[i]); return btoa(s); }
  function unb64(s) { var b = atob(s), u = new Uint8Array(b.length); for (var i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u; }
  function rnd(n) { var u = new Uint8Array(n); crypto.getRandomValues(u); return Array.from(u).map(function (b) { return b.toString(16).padStart(2, "0"); }).join(""); }
  function norm(p) { return String(p || "").trim().replace(/\s+/g, " ").toUpperCase() || DEFAULT; }
  S.sid = (function () { try { var v = localStorage.getItem("bnc_sid"); if (!v) { v = rnd(8); localStorage.setItem("bnc_sid", v); } return v; } catch (e) { return rnd(8); } })();
  function setOnline(v) { if (v !== S.online) { S.online = v; if (S.onState) S.onState(v); } }
  async function join(pass) {
    var p = norm(pass);
    var base = await crypto.subtle.importKey("raw", te.encode(p), "PBKDF2", false, ["deriveKey"]);
    S.key = await crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt: te.encode("BLACKOUT.NETWORK/comms/v1/key"), iterations: 150000 },
      base, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
    var h = new Uint8Array(await crypto.subtle.digest("SHA-256", te.encode("BLACKOUT.NETWORK/comms/v1/room|" + p)));
    S.room = Array.from(h.slice(0, 16)).map(function (b) { return b.toString(16).padStart(2, "0"); }).join("");
    S.pass = p; S.after = 0; S.epoch = null;
    try { localStorage.setItem("bnc_room", p === DEFAULT ? "" : p); } catch (e) {}
    return { room: S.room, name: p, isDefault: p === DEFAULT };
  }
  async function seal(obj) {
    var iv = new Uint8Array(12); crypto.getRandomValues(iv);
    var ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv }, S.key, te.encode(JSON.stringify(obj))));
    return { iv: b64(iv), ct: b64(ct) };
  }
  async function open(ev) {
    var pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(ev.iv) }, S.key, unb64(ev.ct));
    return JSON.parse(td.decode(pt));
  }
  async function send(payload) {
    if (!S.key) throw new Error("no channel");
    var env = await seal(payload);
    var r = await fetch("/api/comms/relay/send", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ room: S.room, sender_id: S.sid, iv: env.iv, ct: env.ct }) });
    if (!r.ok) throw new Error("relay " + r.status);
    setOnline(true);
    return r.json();
  }
  async function pollOnce() {
    if (S.busy || !S.room) return; S.busy = true;
    var room = S.room;
    try {
      var r = await fetch("/api/comms/relay/poll?room=" + room + "&after=" + S.after, { cache: "no-store" });
      if (r.status === 429) { S.slow = Date.now() + 30000; return; }
      if (!r.ok) throw new Error("poll " + r.status);
      var j = await r.json();
      if (room !== S.room) return;
      if (S.epoch && j.epoch !== S.epoch) S.after = 0;
      S.epoch = j.epoch; S.fails = 0; setOnline(true);
      for (var i = 0; i < (j.events || []).length; i++) {
        var ev = j.events[i];
        if (ev.id > S.after) S.after = ev.id;
        try { var m = await open(ev); m._sid = ev.sender_id; m._ts = ev.ts; if (S.onMsg) S.onMsg(m); } catch (e) { /* not for this key */ }
      }
      if (typeof j.last_id === "number" && j.last_id > S.after) S.after = j.last_id;
    } catch (e) { if (++S.fails >= 2) setOnline(false); }
    finally { S.busy = false; }
  }
  /* ~1.5 s while visible; slower in a background tab or after a 429 (the site caps /api/* per IP). */
  function delay() { return (S.slow && Date.now() < S.slow) ? 8000 : document.hidden ? 6000 : 1500; }
  function loop() { S.timer = setTimeout(function () { pollOnce().then(loop, loop); }, delay()); }
  function start(onMsg, onState) {
    S.onMsg = onMsg; S.onState = onState;
    if (S.timer) clearTimeout(S.timer);
    pollOnce(); loop();
    document.addEventListener("visibilitychange", function () { if (!document.hidden) pollOnce(); });
    window.addEventListener("offline", function () { setOnline(false); });
    window.addEventListener("online", pollOnce);
  }
  function stop() { if (S.timer) clearTimeout(S.timer); S.timer = null; }
  window.BNRelay = { DEFAULT: DEFAULT, join: join, send: send, start: start, stop: stop, pollOnce: pollOnce,
    sid: function () { return S.sid; }, online: function () { return S.online; }, channel: function () { return S.pass; },
    saved: function () { try { return localStorage.getItem("bnc_room") || ""; } catch (e) { return ""; } }, newId: function () { return rnd(8); } };
})();
