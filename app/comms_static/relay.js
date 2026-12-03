/* BLACKOUT.NETWORK Comms Lab: sealed online messaging for many conversations at once. Every conversation has its own
   AES-GCM-256 key (PBKDF2 from its invite code). The server only ever holds ciphertext, briefly, in memory.
   One batched poll per second covers every conversation, so new messages land the moment they exist. */
(function () {
  "use strict";
  var DEFAULT = "BLACKOUT GLOBAL TEST", te = new TextEncoder(), td = new TextDecoder();
  var S = { rooms: [], online: false, sid: null, busy: false, again: false, fails: 0, slow: 0, timer: null, epoch: null, onState: null, started: false };
  function b64(u8) { var s = ""; for (var i = 0; i < u8.length; i++) s += String.fromCharCode(u8[i]); return btoa(s); }
  function unb64(s) { var b = atob(s), u = new Uint8Array(b.length); for (var i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u; }
  function rnd(n) { var u = new Uint8Array(n); crypto.getRandomValues(u); return Array.from(u).map(function (b) { return b.toString(16).padStart(2, "0"); }).join(""); }
  function norm(p) { return String(p || "").trim().replace(/\s+/g, " ").toUpperCase() || DEFAULT; }
  S.sid = (function () { try { var v = localStorage.getItem("bnc_sid"); if (!v) { v = rnd(8); localStorage.setItem("bnc_sid", v); } return v; } catch (e) { return rnd(8); } })();
  function setOnline(v) { if (v !== S.online) { S.online = v; if (S.onState) S.onState(v); } }

  /* Derive the key and the hashed room id for one invite code. */
  async function open(pass) {
    var p = norm(pass);
    var base = await crypto.subtle.importKey("raw", te.encode(p), "PBKDF2", false, ["deriveKey"]);
    var key = await crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt: te.encode("BLACKOUT.NETWORK/comms/v1/key"), iterations: 150000 },
      base, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
    var h = new Uint8Array(await crypto.subtle.digest("SHA-256", te.encode("BLACKOUT.NETWORK/comms/v1/room|" + p)));
    var id = Array.from(h.slice(0, 16)).map(function (b) { return b.toString(16).padStart(2, "0"); }).join("");
    return { id: id, key: key, pass: p, after: 0, first: true, cb: null };
  }
  async function seal(R, obj) {
    var iv = new Uint8Array(12); crypto.getRandomValues(iv);
    var ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv }, R.key, te.encode(JSON.stringify(obj))));
    return { iv: b64(iv), ct: b64(ct) };
  }
  async function unseal(R, ev) {
    var pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(ev.iv) }, R.key, unb64(ev.ct));
    return JSON.parse(td.decode(pt));
  }
  /* opts.eph: a short-lived signal (typing dots) the server keeps only a few seconds, outside the room's message history. */
  async function send(R, payload, opts) {
    if (!R || !R.key) throw new Error("not ready");
    var env = await seal(R, payload), body = { room: R.id, sender_id: S.sid, iv: env.iv, ct: env.ct };
    if (opts && opts.eph) body.eph = 1;
    var r = await fetch("/comms/relay/send", { credentials: "same-origin", method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body) });
    if (!r.ok) throw new Error("send " + r.status);
    setOnline(true);
    return r.json();
  }

  /* One request for every tracked conversation: /comms/relay/poll_many?r=<room>:<after>&r=... */
  async function pollOnce() {
    if (S.busy) { S.again = true; return; }
    var all = S.rooms.slice();
    if (!all.length) return;
    S.busy = true;
    try {
      /* The server answers up to 24 conversations per request, so every tracked conversation (inbox first) is polled in batches: none can starve. */
      for (var off = 0; off < all.length; off += 24) {
        var rooms = all.slice(off, off + 24);
        var q = rooms.map(function (R) { return "r=" + R.id + ":" + R.after; }).join("&");
        var r = await fetch("/comms/relay/poll_many?" + q, { credentials: "same-origin", cache: "no-store" });
        if (r.status === 429) { S.slow = Date.now() + 20000; return; }
        if (!r.ok) throw new Error("poll " + r.status);
        var j = await r.json();
        if (S.epoch && j.epoch !== S.epoch) all.forEach(function (R) { R.after = 0; R.first = true; });
        S.epoch = j.epoch; S.fails = 0; setOnline(true);
        for (var i = 0; i < rooms.length; i++) {
          var R = rooms[i], d = (j.rooms || {})[R.id];
          if (!d) { R.first = false; continue; }
          var hist = R.first;
          for (var k = 0; k < (d.events || []).length; k++) {
            var ev = d.events[k];
            if (ev.id > R.after) R.after = ev.id;
            try { var m = await unseal(R, ev); m._sid = ev.sender_id; m._ts = ev.ts; if (R.cb) R.cb(m, hist); } catch (e) { /* sealed for another key */ }
          }
          if (typeof d.last_id === "number" && d.last_id > R.after) R.after = d.last_id;
          R.first = false;
        }
      }
    } catch (e) { if (++S.fails >= 2) setOnline(false); }
    finally { S.busy = false; if (S.again) { S.again = false; setTimeout(pollOnce, 0); } }
  }
  /* ~1 s while the page is visible; slower in a background tab or after a 429 (the site caps /api/* per IP). */
  function delay() { return (S.slow && Date.now() < S.slow) ? 6000 : document.hidden ? 5000 : 1000; }
  function loop() { S.timer = setTimeout(function () { pollOnce().then(loop, loop); }, delay()); }
  function start(onState) {
    S.onState = onState || null;
    if (S.started) return; S.started = true;
    pollOnce(); loop();
    var now = function () { S.slow = 0; pollOnce(); };
    document.addEventListener("visibilitychange", function () { if (!document.hidden) now(); });
    window.addEventListener("focus", now); window.addEventListener("pageshow", now);
    window.addEventListener("online", now); window.addEventListener("offline", function () { setOnline(false); });
  }
  function track(R, cb, first) { R.cb = cb; if (S.rooms.indexOf(R) < 0) { if (first) S.rooms.unshift(R); else S.rooms.push(R); } pollOnce(); }
  function untrack(R) { S.rooms = S.rooms.filter(function (x) { return x !== R; }); }
  function code() {
    var A = "ABCDEFGHJKMNPQRSTUVWXYZ23456789", u = new Uint8Array(16), s = "BN";
    crypto.getRandomValues(u);
    for (var i = 0; i < 16; i++) { if (i % 4 === 0) s += "-"; s += A.charAt(u[i] % A.length); }
    return s;
  }
  function setSid(v) { v = String(v || ""); if (!/^[A-Za-z0-9_-]{4,40}$/.test(v)) return; S.sid = v; try { localStorage.setItem("bnc_sid", v); } catch (e) {} }
  function reset() { S.rooms = []; S.epoch = null; }
  window.BNRelay = { DEFAULT: DEFAULT, setSid: setSid, reset: reset, norm: norm, open: open, send: send, track: track, untrack: untrack, start: start, refresh: pollOnce, code: code,
    sid: function () { return S.sid; }, online: function () { return S.online; }, newId: function () { return rnd(8); } };
})();
