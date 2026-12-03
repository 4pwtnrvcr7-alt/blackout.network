/* BLACKOUT.NETWORK Messages (Comms Lab): conversations, sealed online messaging, USB radio, auto-flash. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var FW = "1.0.0", HINT_BOOT = "If it does not connect, hold the BOOT button while plugging the device in, then try again.";
  var CODE_RE = /^BN-[A-Z0-9]{4}(-[A-Z0-9]{4}){3}$/;
  var S = { link: null, dev: null, busy: false, phase: "idle", convs: [], msgs: {}, rooms: {}, active: null, compose: false, q: "",
            pendingRadio: [], recent: {}, fresh: {}, sheet: null, sound: true, disc: true, confirmDel: false, bannerT: 0,
            prof: null, ident: null, signKey: null, contacts: {}, onb: false, pendingJoin: "", pend: {}, acct: null, chips: [], swOpen: null, swDel: "" };
  var te = new TextEncoder(), td = new TextDecoder(), HIST_MAX = 3000, PHOTO_MAX = 21800, PBKDF_ITER = 150000,
      CHAT_IMG_MAX = 38000, TXT_MAX = 500, RADIO_MAX = 180;
  var app = $("cl_app");

  /* ---------------- storage: IndexedDB "bn_comms_v1" (profile, identity, conversations, messages, contacts) ---------------- */
  function lget(k, d) { try { var v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } }
  function lset(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  var STORES = ["profile", "identity", "conversations", "messages", "contacts"], KP = { conversations: "id", messages: "k", contacts: "uh" };
  var DB = { db: null, mem: {}, kind: "none" };
  function idbOpen() {
    return new Promise(function (res, rej) {
      var q, done = false;
      try { q = indexedDB.open("bn_comms_v1", 1); } catch (e) { rej(e); return; }
      var tm = setTimeout(function () { if (!done) { done = true; rej(new Error("storage timeout")); } }, 2500);
      q.onupgradeneeded = function () {
        var d = q.result; d.createObjectStore("profile"); d.createObjectStore("identity");
        d.createObjectStore("conversations", { keyPath: "id" });
        d.createObjectStore("messages", { keyPath: "k" }).createIndex("cid", "cid");
        d.createObjectStore("contacts", { keyPath: "uh" });
      };
      q.onsuccess = function () { clearTimeout(tm); if (done) { try { q.result.close(); } catch (e) {} return; } done = true; res(q.result); };
      q.onerror = function () { clearTimeout(tm); if (!done) { done = true; rej(q.error || new Error("storage error")); } };
      q.onblocked = function () { clearTimeout(tm); if (!done) { done = true; rej(new Error("storage blocked")); } };
    });
  }
  async function storeOpen() {
    try { DB.db = await idbOpen(); DB.kind = "indexeddb"; }
    catch (e) { console.warn(e); DB.db = null; DB.kind = "fallback"; }
  }
  function mem(store) { if (!DB.mem[store]) DB.mem[store] = lget("bnc_fb_" + store, {}); return DB.mem[store]; }
  function memSave(store) { lset("bnc_fb_" + store, DB.mem[store]); }
  function dbReq(store, mode, fn) {
    return new Promise(function (res, rej) {
      var t = DB.db.transaction(store, mode), r = fn(t.objectStore(store));
      t.oncomplete = function () { res(r ? r.result : undefined); };
      t.onerror = t.onabort = function () { rej(t.error || new Error("storage error")); };
    });
  }
  function dbGet(store, key) { if (!DB.db) return Promise.resolve(mem(store)[key]); return dbReq(store, "readonly", function (o) { return o.get(key); }); }
  function dbAll(store) { if (!DB.db) { var m = mem(store); return Promise.resolve(Object.keys(m).map(function (k) { return m[k]; })); } return dbReq(store, "readonly", function (o) { return o.getAll(); }); }
  function dbPut(store, val, key) {
    if (!(store === "profile" && key === "acct")) markDirty();
    if (!DB.db) { mem(store)[key != null ? key : val[KP[store]]] = val; memSave(store); return Promise.resolve(); }
    return dbReq(store, "readwrite", function (o) { return key != null ? o.put(val, key) : o.put(val); });
  }
  function dbDel(store, key) { markDirty(); if (!DB.db) { delete mem(store)[key]; memSave(store); return Promise.resolve(); } return dbReq(store, "readwrite", function (o) { return o.delete(key); }); }
  function dbClear(store) { if (store !== "profile") markDirty(); if (!DB.db) { DB.mem[store] = {}; memSave(store); return Promise.resolve(); } return dbReq(store, "readwrite", function (o) { return o.clear(); }); }
  function dbDelMsgs(cid) {
    markDirty();
    if (!DB.db) { var m = mem("messages"); Object.keys(m).forEach(function (k) { if (m[k].cid === cid) delete m[k]; }); memSave("messages"); return Promise.resolve(); }
    return new Promise(function (res, rej) {
      var t = DB.db.transaction("messages", "readwrite"), o = t.objectStore("messages"), q = o.index("cid").openKeyCursor(IDBKeyRange.only(cid));
      q.onsuccess = function () { var c = q.result; if (c) { o.delete(c.primaryKey); c.continue(); } };
      t.oncomplete = function () { res(); }; t.onerror = t.onabort = function () { rej(t.error); };
    });
  }
  function quiet(p) { return p && p.catch ? p.catch(function (e) { console.warn(e); }) : p; }
  function msgKey(cid, m) { return cid + "|" + String(m.ts || 0).padStart(14, "0") + "|" + (m.mid || ""); }
  function putMsg(cid, m) { var r = {}; for (var k in m) r[k] = m[k]; r.cid = cid; r.k = msgKey(cid, m); quiet(dbPut("messages", r)); }
  function saveConvs() { S.convs.forEach(function (c) { quiet(dbPut("conversations", c)); }); }
  function saveProfile() { if (S.prof) quiet(dbPut("profile", S.prof, "me")); }
  function msgsOf(id) { if (!S.msgs[id]) S.msgs[id] = []; return S.msgs[id]; }
  function conv(id) { for (var i = 0; i < S.convs.length; i++) if (S.convs[i].id === id) return S.convs[i]; return null; }
  function isDesktop() { return window.matchMedia("(min-width: 761px)").matches; }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function myName() { return S.prof ? (S.prof.nickname || S.prof.handle) : "Guest-" + BNRelay.sid().slice(0, 4).toUpperCase(); }
  function nodeId() { return S.dev && S.dev.node_id ? String(S.dev.node_id) : "!" + (S.prof ? S.prof.sid : BNRelay.sid()); }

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
  /* one short percussive voice through a low-pass: f0 -> f1 over dur, ~3 ms attack, fast exponential decay */
  function thump(c, t, f0, f1, dur, peak, cut) {
    var o = c.createOscillator(), g = c.createGain(), lp = c.createBiquadFilter();
    o.type = "sine"; o.frequency.setValueAtTime(f0, t); o.frequency.exponentialRampToValueAtTime(f1, t + dur);
    lp.type = "lowpass"; lp.frequency.setValueAtTime(cut, t); lp.Q.value = 0.7;
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(peak, t + 0.003); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    o.connect(lp); lp.connect(g); g.connect(c.destination); o.start(t); o.stop(t + dur + 0.02);
  }
  function tick(c, t, dur, peak, cut) {
    var n = Math.max(1, Math.floor(c.sampleRate * dur)), b = c.createBuffer(1, n, c.sampleRate), d = b.getChannelData(0);
    for (var i = 0; i < n; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / n, 3);
    var s = c.createBufferSource(), f = c.createBiquadFilter(), g = c.createGain();
    s.buffer = b; f.type = "lowpass"; f.frequency.value = cut; g.gain.value = peak;
    s.connect(f); f.connect(g); g.connect(c.destination); s.start(t);
  }
  function play(kind) {
    if (!S.sound) return;
    var c = actx(); if (!c || c.state !== "running") return;
    try {
      var t = c.currentTime + 0.005;
      if (kind === "sent") { thump(c, t, 240, 140, 0.045, 0.32, 900); tick(c, t, 0.008, 0.05, 1800); }
      else { thump(c, t, 420, 320, 0.065, 0.2, 1400); thump(c, t, 210, 160, 0.05, 0.08, 600); }
    } catch (e) {}
  }

  /* ---------------- avatars ---------------- */
  function mono(c) {
    if (c.def) return "BN";
    var w = String(cname(c) || "?").replace(/[^A-Za-z0-9 ,]/g, " ").split(/[ ,]+/).filter(Boolean);
    if (!w.length) return "?";
    return (w.length > 1 ? w[0].charAt(0) + w[1].charAt(0) : w[0].charAt(0)).toUpperCase();
  }
  function shade(c) { return "linear-gradient(180deg,#5c5c60,#3a3a3c)"; }   /* Apple Messages monogram: one soft vertical gray gradient */
  function convAv(c) {
    if (!c || c.def || c.kind === "group") return "";
    var a = msgsOf(c.id);
    for (var i = a.length - 1; i >= 0; i--) if (a[i].dir === "in" && a[i].uh && S.contacts[a[i].uh] && S.contacts[a[i].uh].av) return S.contacts[a[i].uh].av;
    return "";
  }
  function validAv(v) { return typeof v === "string" && v.length < 24000 && /^data:image\/(jpeg|png|webp);base64,[A-Za-z0-9+\/=]{20,}$/.test(v); }
  function paintAv(el, c) {
    var av = c.av !== undefined ? c.av : convAv(c);
    el.textContent = "";
    if (av && validAv(av)) {
      el.style.background = "#1c1c1e"; el.style.color = "#fff";
      var im = document.createElement("img"); im.alt = ""; im.draggable = false; im.src = av; el.appendChild(im);
      return;
    }
    el.textContent = mono(c); el.style.background = c.def ? "linear-gradient(180deg,#fff,#c9c9cd)" : shade(c); el.style.color = c.def ? "#000" : "#fff";
  }
  function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }

  /* ---------------- contacts: saved people, nicknames, notes, favorites, blocked. Kept in the profile (so the encrypted
     account vault carries them to every signed-in device) with a localStorage mirror. Entries are last-writer-wins by .at ---------------- */
  function book() { if (!S.prof) return {}; if (!S.prof.book || typeof S.prof.book !== "object") S.prof.book = {}; return S.prof.book; }
  function blockedMap() { if (!S.prof) return {}; if (!S.prof.blocked || typeof S.prof.blocked !== "object") S.prof.blocked = {}; return S.prof.blocked; }
  function bookEnt(u) { var b = u ? book()[u] : null; return b && !b.del ? b : null; }
  function isBlocked(u) { var x = u ? blockedMap()[u] : null; return !!(x && x.on); }
  function blockedList() { var b = blockedMap(); return Object.keys(b).filter(function (u) { return b[u] && b[u].on; }).sort(); }
  function nickOf(u) { var b = bookEnt(u); return b && b.nick ? b.nick : ""; }
  function cname(c) { if (c && c.kind === "direct" && c.peerUser) { var n = nickOf(c.peerUser); if (n) return n; } return c ? String(c.name || "") : ""; }
  function personName(u, fb) { var b = bookEnt(u); return (b && (b.nick || b.n)) || fb || ("@" + u); }
  function mirrorBook() { lset("bnc_book", { book: book(), blocked: blockedMap() }); }
  function savePrefs() { saveProfile(); mirrorBook(); }
  function setBook(u, f) { var b = book(), e = b[u] && !b[u].del ? b[u] : { u: u, n: "", nick: "", notes: "", fav: false }; delete e.del; f(e); e.at = Date.now(); b[u] = e; savePrefs(); }
  function unbook(u) { book()[u] = { u: u, del: true, at: Date.now() }; savePrefs(); }
  function setBlocked(u, on) { blockedMap()[u] = { on: !!on, at: Date.now() }; savePrefs(); }
  function handleUser(uh) { var m = /^([a-z0-9_.-]{1,20})#/.exec(String(uh || "")); return m ? m[1] : ""; }
  function avFor(u) { for (var k in S.contacts) if (handleUser(k) === u && S.contacts[k].av) return S.contacts[k].av; return ""; }
  function convPref(c) { c.prefAt = Date.now(); saveConvs(); }
  /* Merge another device's contacts + thread preferences (from the encrypted vault). Returns true when this device holds newer entries. */
  function mergePrefs(snap) {
    if (!snap || !S.prof) return false;
    var P = snap.profile || {}, mine = false, changed = false;
    [["book", book()], ["blocked", blockedMap()]].forEach(function (pair) {
      var theirs = P[pair[0]] && typeof P[pair[0]] === "object" ? P[pair[0]] : {}, ours = pair[1];
      Object.keys(theirs).forEach(function (u) { var t = theirs[u], o = ours[u]; if (!t || typeof t !== "object" || !USER_RE.test(u)) return; if (!o || (t.at || 0) > (o.at || 0)) { ours[u] = t; changed = true; } });
      Object.keys(ours).forEach(function (u) { var t = theirs[u]; if (!t || (ours[u].at || 0) > (t.at || 0)) mine = true; });
    });
    (snap.conversations || []).forEach(function (sc) {
      if (!sc || !sc.code) return; var c = S.convs.filter(function (x) { return x.code === sc.code; })[0]; if (!c) return;
      if ((sc.prefAt || 0) > (c.prefAt || 0)) { c.pinned = !!sc.pinned; c.muted = !!sc.muted; c.prefAt = sc.prefAt; changed = true; }
      else if ((c.prefAt || 0) > (sc.prefAt || 0)) mine = true;
    });
    if (changed) { saveConvs(); saveProfile(); mirrorBook(); renderList(); if (S.active) { renderHead(); } if (S.sheet === "ct") renderContacts(); if (S.sheet === "info") paintInfo(); }
    return mine;
  }

  /* ---------------- conversation data ---------------- */
  function lastMsg(id) { var a = msgsOf(id); return a.length ? a[a.length - 1] : null; }
  function lastTs(c) { var m = lastMsg(c.id); return m ? m.ts : (c.created || 0); }
  function unread(c) { var r = c.read || 0, n = msgsOf(c.id).filter(function (m) { return m.dir === "in" && m.ts > r; }).length; return n || (c.unr ? 1 : 0); }
  function viewing(id) { return S.active === id && !document.hidden && !S.compose && (isDesktop() || app.getAttribute("data-pane") === "thread"); }
  function markRead(id) { var c = conv(id); if (!c) return; var m = lastMsg(id), t = m ? m.ts : 0; if (t > (c.read || 0) || c.unr) { c.read = Math.max(c.read || 0, t); c.unr = false; saveConvs(); } }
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
    var c = { id: o.id || BNRelay.newId(), name: o.name, code: BNRelay.norm(o.code), kind: o.kind || "direct", pinned: !!o.pinned, read: o.read || 0, def: false, created: Date.now() };
    if (o.peerUser) c.peerUser = o.peerUser; if (o.members) c.members = o.members;
    S.convs.push(c); saveConvs(); trackConv(c); return c;
  }
  function trackConv(c) { var p = trackConv2(c); S.pend[c.id] = p; return p; }
  async function trackConv2(c) {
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
    if (a.length > HIST_MAX) a.splice(0, a.length - HIST_MAX).forEach(function (o) { quiet(dbDel("messages", msgKey(cid, o))); });
    putMsg(cid, m); S.fresh[m.mid || ""] = live ? 1 : 0;
    if (cid === S.active) { if (viewing(cid)) markRead(cid); renderFeed(); }
    renderList();
    return m;
  }
  function patchMsg(cid, mid, f) {
    var a = msgsOf(cid);
    for (var i = a.length - 1; i >= 0; i--) if (a[i].mid === mid) { f(a[i]); putMsg(cid, a[i]); if (cid === S.active) renderFeed(); renderList(); return; }
  }
  function dupKey(node, text) { return (node || "?") + "|" + text; }
  function sawRecently(k) { var t = S.recent[k]; return t && Date.now() - t < 120000; }
  function remember(k) { S.recent[k] = Date.now(); }

  /* ---------------- rendering: sidebar ---------------- */
  function sorted() { return S.convs.slice().sort(function (a, b) { return lastTs(b) - lastTs(a); }); }
  function preview(c) {
    var m = lastMsg(c.id); if (!m) return "No Messages";
    return (m.dir === "in" && c.kind === "group" ? (m.name || "Unknown") + ": " : "") + (m.text || (m.img ? "Photo" : ""));
  }
  /* live people search in the sidebar: debounced, stale responses are dropped by request id */
  var PS = { id: 0, t: 0, list: [], busy: false, fail: false };
  function peopleShown(have) {
    var mine = {}; have.forEach(function (c) { if (c.kind === "direct" && c.peerUser) mine[c.peerUser] = 1; });
    return PS.list.filter(function (p) { return !mine[p.username]; });
  }
  function schedPeople() {
    clearTimeout(PS.t);
    var q = S.q.trim();
    if (!squash(q)) { PS.id++; PS.list = []; PS.busy = false; PS.fail = false; return; }
    PS.busy = true; PS.fail = false;
    var id = ++PS.id;
    PS.t = setTimeout(async function () {
      var r = await searchPeople(q);
      if (id !== PS.id) return;
      PS.busy = false; PS.fail = !!r.fail; PS.list = r.users; renderList();
    }, 150);
  }
  function clearSearch() { $("cl_q").value = ""; S.q = ""; schedPeople(); renderList(); }
  async function openPerson(u) {
    if (S.creating || !u) return;
    var c = S.convs.filter(function (x) { return x.kind === "direct" && x.peerUser === u; })[0];
    if (c) { clearSearch(); select(c.id, true); return; }
    NOTE.on = true; note("");
    try { c = await createFromTo(u); } finally { NOTE.on = false; }
    if (c) clearSearch();
  }
  var ICO = {
    chev: '<svg viewBox="0 0 24 24" width="11" height="11" aria-hidden="true"><path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    bell: '<svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path d="M6 16.5h12l-1.6-2.2V10a4.4 4.4 0 0 0-8.8 0v4.3z M10.2 19a1.9 1.9 0 0 0 3.6 0" fill="currentColor"/><path d="M4 4l16 16" stroke="#000" stroke-width="3.6" stroke-linecap="round"/><path d="M4.5 4.5l15 15" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
    smile: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><circle cx="12" cy="12" r="8.5" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="9.2" cy="10" r="1.2" fill="currentColor"/><circle cx="14.8" cy="10" r="1.2" fill="currentColor"/><path d="M8.6 13.8a4 4 0 0 0 6.8 0" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
    star: '<svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path d="M12 3.6l2.5 5.3 5.8.7-4.3 4 1.1 5.7L12 16.5l-5.1 2.8 1.1-5.7-4.3-4 5.8-.7z" fill="currentColor"/></svg>',
    xs: '<svg viewBox="0 0 24 24" width="9" height="9" aria-hidden="true"><path d="M7 7l10 10M17 7L7 17" stroke="currentColor" stroke-width="3.4" stroke-linecap="round"/></svg>'
  };
  function rowMeta(c) {
    var m = el("span", "cl-rm");
    if (c.muted) { var mu = el("i", "cl-mute"); mu.setAttribute("aria-label", "Alerts hidden"); mu.innerHTML = ICO.bell; m.appendChild(mu); }
    m.appendChild(el("time", "cl-rt", listTime(lastMsg(c.id) ? lastTs(c) : 0)));
    var ch = el("i", "cl-rch"); ch.innerHTML = ICO.chev; m.appendChild(ch);
    return m;
  }
  function swBtn(act, label, cls) { var b = el("button", "cl-btn cl-swb" + (cls ? " " + cls : ""), label); b.type = "button"; b.setAttribute("data-sw", act); b.tabIndex = -1; return b; }
  function renderList() {
    var q = S.q.trim().toLowerCase(), all = sorted();
    var match = function (c) { return !q || cname(c).toLowerCase().indexOf(q) >= 0 || String(c.name || "").toLowerCase().indexOf(q) >= 0 || msgsOf(c.id).some(function (m) { return String(m.text || "").toLowerCase().indexOf(q) >= 0; }); };
    var pins = all.filter(function (c) { return c.pinned && match(c); }), rows = all.filter(function (c) { return !c.pinned && match(c); });
    var qx = $("cl_qx"); if (qx) qx.hidden = !S.q;
    var pe = $("cl_pins"); pe.innerHTML = ""; pe.hidden = !pins.length;
    pins.forEach(function (c) {
      var b = el("button", "cl-pin" + (c.id === S.active && !S.compose ? " is-sel" : "")); b.type = "button"; b.setAttribute("data-id", c.id); b.setAttribute("aria-label", cname(c));
      var av = el("span", "cl-av cl-av-lg"); paintAv(av, c); b.appendChild(av);
      var pn = el("span", "cl-pn", cname(c)); if (c.muted) { var mu = el("i", "cl-mute"); mu.innerHTML = ICO.bell; pn.insertBefore(mu, pn.firstChild); } b.appendChild(pn);
      if (unread(c)) b.appendChild(el("i", "cl-un"));
      pe.appendChild(b);
    });
    var ul = $("cl_list"); ul.innerHTML = "";
    rows.forEach(function (c) {
      var open = S.swOpen && S.swOpen.cid === c.id ? " sw-" + S.swOpen.side : "";
      var li = el("li", "cl-li" + open); li.setAttribute("data-cid", c.id);
      var n = unread(c), sl = el("div", "cl-swl"), sr = el("div", "cl-swr");
      sl.appendChild(swBtn("unr", n ? "Read" : "Unread")); sl.appendChild(swBtn("pin", c.pinned ? "Unpin" : "Pin"));
      sr.appendChild(swBtn("mute", c.muted ? "Show Alerts" : "Hide Alerts")); sr.appendChild(swBtn("del", S.swDel === c.id ? "Confirm" : "Delete", "cl-swdel"));
      li.appendChild(sl); li.appendChild(sr);
      var b = el("button", "cl-row" + (c.id === S.active && !S.compose ? " is-sel" : "")); b.type = "button"; b.setAttribute("data-id", c.id);
      if (n) b.appendChild(el("i", "cl-un"));
      var av = el("span", "cl-av"); paintAv(av, c); b.appendChild(av);
      var rb = el("span", "cl-rb"), r1 = el("span", "cl-r1"), r2 = el("span", "cl-r2");
      r1.appendChild(el("b", "cl-rn", cname(c))); r1.appendChild(rowMeta(c));
      r2.appendChild(el("span", "cl-pv" + (n ? " is-un" : ""), preview(c)));
      rb.appendChild(r1); rb.appendChild(r2); b.appendChild(rb); li.appendChild(b); ul.appendChild(li);
    });
    var people = q ? peopleShown(pins.concat(rows)) : [];
    if (people.length) {
      var hd = el("li", "cl-sec", "People"); hd.setAttribute("role", "presentation"); ul.appendChild(hd);
      people.forEach(function (p) {
        var li = el("li", "cl-li"), b = el("button", "cl-row cl-person" + (p.ready ? "" : " is-nr")); b.type = "button"; b.setAttribute("data-user", p.username);
        var nm = personName(p.username, p.display_name || ("@" + p.username));
        var av = el("span", "cl-av"); paintAv(av, { id: p.username, name: nm, av: "" }); b.appendChild(av);
        var rb = el("span", "cl-rb"), r1 = el("span", "cl-r1"), r2 = el("span", "cl-r2");
        r1.appendChild(el("b", "cl-rn", nm));
        r2.appendChild(el("span", "cl-pv", "@" + p.username));
        if (!p.ready) { var st = el("span", "cl-pv cl-nr", "Needs to open Comms once"); rb.appendChild(r1); rb.appendChild(r2); rb.appendChild(st); }
        else { rb.appendChild(r1); rb.appendChild(r2); }
        b.appendChild(rb); li.appendChild(b); ul.appendChild(li);
      });
    } else if (q && PS.busy && (pins.length || rows.length)) ul.appendChild(el("li", "cl-sec cl-sec-s", "Searching\u2026"));
    var em = $("cl_empty");
    em.hidden = !!(pins.length || rows.length || people.length);
    em.textContent = "";
    if (q && PS.busy) em.appendChild(el("span", "cl-es-s", "Searching\u2026"));
    else if (q && PS.fail) { em.appendChild(el("span", "cl-es-t", "No Results")); em.appendChild(el("span", "cl-es-s", "Couldn't search for people right now. Check your connection.")); }
    else if (q) em.appendChild(el("span", "cl-es-t", "No Results"));
    else {
      em.appendChild(el("span", "cl-es-t", "No Messages"));
      em.appendChild(el("span", "cl-es-s", "Tap Compose to message someone by their name or username, or start a group."));
      var eb = el("button", "cl-es-b", "New Message"); eb.type = "button"; eb.addEventListener("click", newMessage); em.appendChild(eb);
    }
    paintBadges();
  }
  function paintBadges() {
    $("cl_set_dot").hidden = !S.link;
    var n = 0; S.convs.forEach(function (c) { if (c.id !== S.active || S.compose) n += unread(c); });
    var bk = $("cl_back_n"); if (bk) { bk.hidden = !n; bk.textContent = n > 99 ? "99+" : n ? String(n) : ""; }
    var bb = $("cl_back"); if (bb) bb.classList.toggle("has-n", !!n);
  }

  /* ---------------- rendering: thread ---------------- */
  function renderHead() {
    var c = conv(S.active), nw = S.compose;
    $("cl_thead").hidden = nw; $("cl_tonew").hidden = !nw; if (!nw) hideSug();
    $("cl_thead").classList.toggle("is-empty", !c); $("cl_tc").hidden = !c;   /* empty pane keeps the menu pill */
    if (!c || nw) return;
    paintAv($("cl_tav"), c);
    $("cl_tname").textContent = cname(c); $("cl_tstat").textContent = statusText(c);
    $("cl_tc").setAttribute("aria-label", (c.kind === "group" ? "Group Info: " : "Contact Info: ") + cname(c));
    $("cl_tstat").setAttribute("data-s", BNRelay.online() ? "on" : (S.link ? "radio" : "off"));
  }
  function who(m) { return m.uh || m.name || ""; }
  var TAPS = [["\u2764\ufe0f", "Heart"], ["\ud83d\udc4d", "Like"], ["\ud83d\udc4e", "Dislike"], ["\ud83d\ude02", "Laugh"], ["!!", "Emphasize"], ["?", "Question"]];
  var TAP_SVG = {
    Heart: '<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path fill="currentColor" d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8l1 1.1L12 21.2l7.8-7.7 1-1.1a5.5 5.5 0 0 0 0-7.8z"/></svg>',
    Like: '<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path fill="currentColor" d="M2 21h3V10H2v11zm20-10c0-1.1-.9-2-2-2h-6.3l.9-4.6v-.3c0-.4-.2-.8-.4-1.1L13.1 2 7.6 7.6c-.4.3-.6.8-.6 1.4V19c0 1.1.9 2 2 2h9c.8 0 1.5-.5 1.8-1.2l3-7.1c.1-.2.2-.5.2-.7v-1z"/></svg>',
    Dislike: '<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path fill="currentColor" d="M22 3h-3v11h3V3zM2 13c0 1.1.9 2 2 2h6.3l-.9 4.6v.3c0 .4.2.8.4 1.1l1.1 1 5.5-5.6c.4-.3.6-.8.6-1.4V5c0-1.1-.9-2-2-2H6c-.8 0-1.5.5-1.8 1.2l-3 7.1c-.1.2-.2.5-.2.7v1z"/></svg>'};
  function tapName(e) { for (var i = 0; i < TAPS.length; i++) if (TAPS[i][0] === e) return TAPS[i][1]; return ""; }
  function tapGlyph(e, cls) {
    var n = tapName(e), s = el("span", "cl-tg2 " + (cls || ""));
    if (TAP_SVG[n]) s.innerHTML = TAP_SVG[n]; else s.textContent = n === "Laugh" ? "HA HA" : e;
    s.setAttribute("data-t", n); return s;
  }
  function validImg(v) { return typeof v === "string" && v.length <= CHAT_IMG_MAX + 2000 && /^data:image\/jpeg;base64,[A-Za-z0-9+\/=]{40,}$/.test(v); }
  function cleanReply(r) {
    if (!r || typeof r !== "object" || typeof r.mid !== "string" || !/^[A-Za-z0-9_-]{1,64}$/.test(r.mid)) return null;
    return { mid: r.mid, name: String(r.name || "").slice(0, 32), text: String(r.text || "").slice(0, 90) };
  }
  function reactList(m) {
    var r = m.reacts || {}, seen = [], k;
    for (k in r) if (r[k] && tapName(r[k]) && seen.indexOf(r[k]) < 0) seen.push(r[k]);
    return seen;
  }
  function reactCount(m) { var r = m.reacts || {}, n = 0; for (var k in r) if (r[k] && tapName(r[k])) n++; return n; }
  var GRP_MS = 2 * 60000, DIV_MS = 20 * 60000, HOVER = window.matchMedia && window.matchMedia("(hover: hover) and (pointer: fine)").matches;
  function senderLabel(m) { var hu = handleUser(m.uh); return (hu && nickOf(hu)) || m.name || "Unknown"; }
  function renderFeed() {
    var feed = $("cl_feed"), c = conv(S.active), prevTop = feed.scrollTop, smooth = S.smoothNext;
    var atEnd = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 90;
    S.smoothNext = false;
    feed.innerHTML = "";
    $("cl_comp").hidden = !c && !S.compose;
    if (!c || S.compose) { $("cl_down").hidden = true; return; }
    var a = msgsOf(c.id), grp = isGroup(c), lastOut = -1, i;
    for (i = a.length - 1; i >= 0; i--) if (a[i].dir === "out") { lastOut = i; break; }
    for (i = 0; i < a.length; i++) {
      var m = a[i], p = a[i - 1], n = a[i + 1];
      var brk = !p || m.ts - p.ts > DIV_MS || dayDiff(m.ts) !== dayDiff(p.ts);
      if (brk) feed.appendChild(el("li", "cl-ts", stamp(m.ts)));
      var first = brk || p.dir !== m.dir || m.ts - p.ts > GRP_MS || (m.dir === "in" && who(p) !== who(m));
      var nbrk = !n || n.ts - m.ts > DIV_MS || dayDiff(n.ts) !== dayDiff(m.ts);
      var last = nbrk || n.dir !== m.dir || n.ts - m.ts > GRP_MS || (m.dir === "in" && who(n) !== who(m));
      var pos = first && last ? " g-solo" : first ? " g-first" : last ? " g-last" : " g-mid";
      var rx = reactList(m), rn = reactCount(m);
      var li = el("li", "cl-m " + (m.dir === "out" ? "cl-out" : "cl-inc") + (first ? " is-first" : "") + (last ? " is-last" : "") + pos + (m.dir === "in" && grp ? " cl-g" : "") + (rx.length ? " has-tbk" : "") + (m.reply_to ? " has-q" : ""));
      li.setAttribute("data-mid", m.mid || "");
      if (m.dir === "in" && first && grp) li.appendChild(el("span", "cl-who", senderLabel(m)));
      if (m.reply_to && m.reply_to.mid) {
        var q = el("button", "cl-q"); q.type = "button"; q.setAttribute("data-goto", m.reply_to.mid);
        q.setAttribute("aria-label", "Show original message from " + (m.reply_to.name || "them"));
        q.appendChild(el("b", "cl-qn", m.reply_to.name || "")); q.appendChild(el("span", "cl-qt", m.reply_to.text || "Photo"));
        li.appendChild(q);
      }
      if (m.dir === "in" && grp && last) { var sa = el("span", "cl-av cl-av-s"); paintAv(sa, { id: m.uh || m.name || "?", name: senderLabel(m), av: m.uh && S.contacts[m.uh] ? S.contacts[m.uh].av || "" : "" }); li.appendChild(sa); }
      var bw = el("div", "cl-bw"), pop = S.fresh[m.mid || ""] ? " pop" : "", tm = hm(m.ts);
      if (m.img && validImg(m.img)) {
        var mb = el("div", "cl-bub cl-media" + pop); mb.tabIndex = 0; mb.setAttribute("aria-label", "Photo"); mb.title = tm;
        var im = document.createElement("img"); im.alt = ""; im.draggable = false; im.decoding = "async"; im.src = m.img; mb.appendChild(im);
        bw.appendChild(mb);
      }
      if (m.text) { var tb0 = el("div", "cl-bub" + (last ? " tail" : "") + pop, m.text); tb0.title = tm; bw.appendChild(tb0); }
      if (rx.length) {
        var tb = el("span", "cl-tbk"); tb.setAttribute("aria-label", "Reactions: " + rx.map(tapName).join(", "));
        rx.slice(0, 3).forEach(function (e) { tb.appendChild(tapGlyph(e)); });
        if (rn > 1) tb.appendChild(el("b", "cl-tbn", String(rn)));
        if (m.reacts && m.reacts.me) tb.classList.add("is-mine");
        bw.appendChild(tb);
      }
      if (HOVER) { var hr = el("button", "cl-hr"); hr.type = "button"; hr.setAttribute("aria-label", "React"); hr.title = "React"; hr.tabIndex = -1; hr.innerHTML = ICO.smile; bw.appendChild(hr); }
      li.appendChild(bw);
      li.appendChild(el("time", "cl-mt", tm));
      feed.appendChild(li);
      if (i === lastOut) feed.appendChild(el("li", "cl-dlv", label(m)));
    }
    S.fresh = {};
    if (atEnd || S.forceBottom) {
      if (smooth && atEnd && feed.scrollTo) { feed.scrollTop = prevTop; feed.scrollTo({ top: feed.scrollHeight, behavior: "smooth" }); }
      else feed.scrollTop = feed.scrollHeight;
      $("cl_down").hidden = true;
    } else { feed.scrollTop = prevTop; if (smooth) $("cl_down").hidden = false; }
    S.forceBottom = false;
    paintTyping();
    paintComposer();
  }
  /* ---------------- typing dots: ephemeral sealed signal, sent at most every 3 s, shown for 5 s ---------------- */
  var TYP = {}, TYPS = { at: 0, cid: "" };
  function typers(cid) { var t = TYP[cid] || {}, now = Date.now(), out = []; Object.keys(t).forEach(function (k) { if (now - t[k].at < 5000) out.push(t[k]); else delete t[k]; }); return out; }
  function paintTyping() {
    var c = conv(S.active), feed = $("cl_feed"); if (!feed) return;
    var atEnd = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 90;
    [].forEach.call(feed.querySelectorAll(".cl-typ"), function (x) { x.remove(); });
    if (!c || S.compose) return;
    var ty = typers(c.id); if (!ty.length) return;
    var li = el("li", "cl-m cl-inc is-first is-last g-solo cl-typ"); li.setAttribute("aria-label", (ty.length > 1 ? "Several people are" : (ty[0].name || "Someone") + " is") + " typing");
    var bw = el("div", "cl-bw"), b = el("div", "cl-bub tail cl-dots"); b.appendChild(el("i")); b.appendChild(el("i")); b.appendChild(el("i"));
    bw.appendChild(b); li.appendChild(bw); feed.appendChild(li);
    if (atEnd) feed.scrollTop = feed.scrollHeight;
  }
  function typingPing() {
    var c = conv(S.active); if (!c || S.compose || !isOnline() || !$("cl_in").value.trim()) return;
    var now = Date.now(); if (TYPS.cid === c.id && now - TYPS.at < 3000) return;
    TYPS.at = now; TYPS.cid = c.id; sendEvent(c.id, { kind: "typing" }, true);
  }

  /* ---------------- navigation ---------------- */
  function select(id, push) {
    if (id !== S.active) { S.reply = null; S.att = ""; }
    closeTapback(); closeCm(); closePlm(); closeSwipe();
    S.compose = false; S.active = id; if (id) { S.forceBottom = true; if (!isDesktop() || push) app.setAttribute("data-pane", "thread"); }
    var c = conv(id);
    if (c && viewing(id)) markRead(id);
    renderHead(); renderFeed(); renderList();
    if (c && isDesktop()) setTimeout(function () { $("cl_in").focus(); }, 30);
  }
  function showList() { closeTapback(); closeCm(); closePlm(); S.compose = false; app.setAttribute("data-pane", "list"); if (!isDesktop()) S.active = null; renderHead(); renderFeed(); renderList(); }
  /* New Message: live autocomplete for the recipient being typed (after the last comma) */
  var SUG = { id: 0, t: 0, list: [], sel: -1 };
  function hideSug() { clearTimeout(SUG.t); SUG.id++; SUG.list = []; SUG.sel = -1; var g = $("cl_sug"); if (g) { g.hidden = true; g.textContent = ""; } }
  function toToken() { var v = $("cl_to").value, i = Math.max(v.lastIndexOf(","), v.lastIndexOf(";")); return { head: v.slice(0, i + 1), tok: v.slice(i + 1).trim().replace(/^@+/, "").trim() }; }
  function markSug() { var it = $("cl_sug").querySelectorAll("[data-user]"); for (var i = 0; i < it.length; i++) it[i].classList.toggle("is-sel", i === SUG.sel); if (it[SUG.sel]) it[SUG.sel].scrollIntoView({ block: "nearest" }); }
  function onToInput() {
    toErr(""); clearTimeout(SUG.t);
    var t = toToken().tok;
    if (!squash(t) || /#join=/i.test(t) || CODE_RE.test(String(t).toUpperCase())) { hideSug(); return; }
    var id = ++SUG.id;
    SUG.t = setTimeout(async function () {
      var r = await searchPeople(t, 8);
      if (id !== SUG.id || !S.compose) return;
      SUG.list = r.users; SUG.sel = -1;
      var g = $("cl_sug"); g.textContent = "";
      if (!r.users.length) { if (r.fail) { g.hidden = false; g.appendChild(el("li", "cl-sug-n", "Couldn't search right now.")); } else g.hidden = true; return; }
      g.hidden = false;
      r.users.forEach(function (p) {
        var li = el("li", "cl-sug-li"), b = el("button", "cl-sug-b" + (p.ready ? "" : " is-nr")); b.type = "button"; b.setAttribute("data-user", p.username);
        var nm = p.display_name || ("@" + p.username), av = el("span", "cl-av cl-av-s"); paintAv(av, { id: p.username, name: nm, av: "" }); b.appendChild(av);
        var tx = el("span", "cl-sug-t"); tx.appendChild(el("b", "cl-rn", nm));
        tx.appendChild(el("span", "cl-pv", (p.display_name ? "@" + p.username : "") + (p.ready ? "" : (p.display_name ? " \u00b7 " : "") + "Needs to open Comms once")));
        b.appendChild(tx); li.appendChild(b); g.appendChild(li);
      });
    }, 150);
  }
  function pickSug(u) {
    var p = SUG.list.filter(function (x) { return x.username === u; })[0], h = toToken().head;
    hideSug(); $("cl_to").focus();
    if (p && !p.ready) { toErr("@" + u + " needs to open Comms once to receive messages."); return; }
    addChip(u, personName(u, p && p.display_name ? p.display_name : "@" + u));
    $("cl_to").value = h ? h.replace(/[,;\s]+$/, "") + ", " : ""; toErr("");
  }
  /* To: recipients become removable pills, like iMessage */
  function paintChips() {
    var box = $("cl_chips"); if (!box) return; box.textContent = "";
    S.chips.forEach(function (ch, i) {
      var b = el("button", "cl-chip"); b.type = "button"; b.setAttribute("data-ci", String(i)); b.setAttribute("aria-label", "Remove " + ch.n); b.title = "@" + ch.u;
      b.appendChild(el("span", "cl-chipn", ch.n)); var x = el("i", "cl-chipx"); x.innerHTML = ICO.xs; b.appendChild(x); box.appendChild(b);
    });
    $("cl_to").placeholder = S.chips.length ? "" : "Name or username";
  }
  function addChip(u, n) { if (!u || S.chips.some(function (x) { return x.u === u; })) return; S.chips.push({ u: u, n: String(n || "@" + u).slice(0, 32) }); paintChips(); }
  function toValue() { var v = S.chips.map(function (x) { return x.u; }), t = $("cl_to").value.trim(); if (t) v.push(t); return v.join(", "); }
  function newMessage() {
    hideSug();
    closeTapback(); closeCm(); closePlm();
    S.compose = true; app.setAttribute("data-pane", "thread"); $("cl_to").value = ""; $("cl_toerr").hidden = true; S.chips = []; paintChips();
    renderHead(); renderFeed(); renderList(); $("cl_comp").hidden = false;
    setTimeout(function () { $("cl_to").focus(); }, 30);
  }
  function cancelNew() { S.compose = false; if (isDesktop()) { if (!conv(S.active) && S.convs.length) S.active = sorted()[0].id; select(S.active); } else showList(); }

  /* ---------------- start a conversation ---------------- */
  function parseJoin(t) {
    var m = /#join=([^&\s]+)(?:&n=([^&\s]+))?/.exec(t);
    if (m) { try { var jc = decodeURIComponent(m[1]).toUpperCase(); if (CODE_RE.test(jc)) return { code: jc, name: m[2] ? decodeURIComponent(m[2]) : "" }; } catch (e) {} return null; }
    var u = BNRelay.norm(t);
    if (CODE_RE.test(u)) return { code: u, name: "" };
    return null;
  }
  var NOTE = { on: false, t: 0 };
  function note(t) {            /* short notice at the top of the sidebar (outside New Message) */
    var e = $("cl_note"); if (!e) return; clearTimeout(NOTE.t);
    e.textContent = t || ""; e.hidden = !t;
    if (t) NOTE.t = setTimeout(function () { e.hidden = true; }, 6000);
  }
  function toErr(t) { if (NOTE.on) { if (t) note(t); return; } var e = $("cl_toerr"); e.textContent = t || ""; e.hidden = !t; }
  function myUser() { return S.acct && S.acct.user ? S.acct.user : ""; }
  function cleanUser(v) { return String(v || "").trim().replace(/^@+/, "").trim().toLowerCase(); }
  async function lookupUser(u) {
    var r = await fetch("/comms/auth/lookup?username=" + encodeURIComponent(u), { cache: "no-store", credentials: "same-origin" });
    if (r.status === 404) return { miss: true };
    if (!r.ok) return { fail: true };
    var j = await r.json();
    if (!j || !j.found) return { miss: true };
    if (!j.ready || !j.inbox_code || !j.dh) return { notReady: true, username: j.username || u };
    return j;
  }
  /* People directory search: every registered account by username or display name (GET /comms/auth/search, invite-gated like lookup). */
  async function searchPeople(q, limit) {
    try {
      var r = await fetch("/comms/auth/search?q=" + encodeURIComponent(q) + "&limit=" + (limit || 20), { cache: "no-store", credentials: "same-origin" });
      if (!r.ok) return { fail: true, users: [] };
      var j = await r.json(), me = myUser();
      return { users: (j && Array.isArray(j.users) ? j.users : []).filter(function (u) { return u && USER_RE.test(u.username) && u.username !== me; }) };
    } catch (e) { return { fail: true, users: [] }; }
  }
  function squash(v) { return String(v || "").toLowerCase().replace(/[\s@_.\-]+/g, ""); }
  async function uniqueByName(n) {      /* "Elon Musk" typed in To: and Start pressed: accept an exact name match or a single result */
    var r = await searchPeople(n, 10); if (!r.users.length) return "";
    var q = squash(n), ex = r.users.filter(function (u) { return squash(u.username) === q || squash(u.display_name) === q; });
    if (ex.length === 1) return ex[0].username;
    return !ex.length && r.users.length === 1 ? r.users[0].username : "";
  }
  async function sealInvite(rec, payload) {
    var eph = await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, true, ["deriveKey"]);
    var ej = await crypto.subtle.exportKey("jwk", eph.publicKey), k = await dhAes(eph.privateKey, rec.dh.x, rec.dh.y, "encrypt");
    var iv = crypto.getRandomValues(new Uint8Array(12));
    var ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv }, k, te.encode(JSON.stringify(payload))));
    var R = await BNRelay.open(rec.inbox_code);
    await BNRelay.send(R, { kind: "invite", v: 1, epk: { x: ej.x, y: ej.y }, iv: b64(iv), ct: b64(ct), ts: Date.now() });
  }
  function invTag(rec) { return rec.inbox_code + ":" + (rec.dh && rec.dh.x); }
  /* A person who has not answered yet may have missed the invite (offline for days, or the relay restarted): quietly send it again before the next message. */
  async function reinvite(c) {
    if (!c || c.kind !== "direct" || !c.peerUser || c.reinv || !hasCrypto()) return;
    if (msgsOf(c.id).some(function (m) { return m.dir === "in"; })) return;
    if (Date.now() - (c.invAt || 0) < 120000) return;
    c.reinv = true;
    try {
      var rec = await lookupUser(c.peerUser);
      if (rec && rec.inbox_code && rec.dh) { await sealInvite(rec, { code: c.code, kind: "direct", name: myName(), from_user: myUser(), from_name: myName() }); c.invTo = invTag(rec); c.invAt = Date.now(); saveConvs(); }
    } catch (e) { console.warn(e); }
    c.reinv = false;
  }
  function dropConv(c) {
    var R = S.rooms[c.id]; if (R) BNRelay.untrack(R); delete S.rooms[c.id];
    S.convs = S.convs.filter(function (x) { return x.id !== c.id; });
    quiet(dbDel("conversations", c.id)); quiet(dbDelMsgs(c.id)); delete S.msgs[c.id];
  }
  async function createFromTo(text) {
    var t = String(text || "").trim(); if (!t) return null;
    toErr("");
    var j = parseJoin(t), c;
    if (j) {
      c = S.convs.filter(function (x) { return x.code === BNRelay.norm(j.code); })[0];
      if (!c) c = addConv({ name: (j.name || "New Group").slice(0, 40), code: j.code, kind: "group" });
      S.compose = false; select(c.id, true);
      return c;
    }
    if (S.creating) return null;
    var names = [];
    t.split(/[,;\n]/).map(cleanUser).filter(Boolean).forEach(function (n) { if (names.indexOf(n) < 0) names.push(n); });
    names = names.slice(0, 8);
    if (!names.length) return null;
    if (!hasCrypto()) { toErr("This browser can't send private messages."); return null; }
    if (!netUp()) { toErr("You need an internet connection."); return null; }
    S.creating = true;
    try {
      var recs = [];
      for (var i = 0; i < names.length; i++) {
        var n = names[i], r = null;
        if (USER_RE.test(n)) { try { r = await lookupUser(n); } catch (e) { r = { fail: true }; } } else r = { miss: true };
        if (r.miss) {       /* not a username: try it as a name */
          var alt = await uniqueByName(n);
          if (alt) { n = alt; try { r = await lookupUser(n); } catch (e) { r = { fail: true }; } }
        }
        if (r.fail) { toErr("Couldn't reach the server. Try again."); return null; }
        if (r.miss) { toErr("Couldn't find @" + n.slice(0, 20) + "."); return null; }
        if (n === myUser()) { toErr("That's you. Enter someone else's username."); return null; }
        if (r.notReady) { toErr("@" + n + " needs to open Comms once to receive messages."); return null; }
        if (recs.some(function (x) { return x.username === r.username; })) continue;
        recs.push(r);
      }
      if (!recs.length) return null;
      var fresh = false, made = false;
      if (recs.length === 1) {
        var u = recs[0].username;
        c = S.convs.filter(function (x) { return x.kind === "direct" && x.peerUser === u; })[0];
        if (!c) { c = addConv({ name: String(recs[0].display_name || u).slice(0, 40), code: BNRelay.code(), kind: "direct", peerUser: u }); fresh = true; made = true; }
        else if (c.invTo !== invTag(recs[0])) fresh = true;      /* an existing thread whose invite was never confirmed for their current inbox: send it again (they ignore duplicates) */
      } else {
        c = addConv({ name: recs.map(function (x) { return x.display_name || x.username; }).join(", ").slice(0, 40), code: BNRelay.code(), kind: "group",
                      members: recs.map(function (x) { return x.username; }) });
        fresh = true; made = true;
      }
      if (fresh) {
        try {
          var all = recs.map(function (x) { return x.username; }); if (myUser()) all.push(myUser());
          for (var k = 0; k < recs.length; k++) {
            await sealInvite(recs[k], { code: c.code, kind: c.kind, name: c.kind === "group" ? c.name : myName(), from_user: myUser(), from_name: myName(), members: c.kind === "group" ? all : undefined });
            if (c.kind === "direct") { c.invTo = invTag(recs[k]); c.invAt = Date.now(); }
          }
          saveConvs();
        } catch (e) { console.warn(e); if (made) dropConv(c); toErr("Couldn't reach them right now. Try again."); return null; }
      }
      S.compose = false; select(c.id, true);
      return c;
    } finally { S.creating = false; }
  }

  /* ---------------- sending ---------------- */
  function hasRadio() { return !!(S.link && S.dev); }
  function limit() { return hasRadio() ? RADIO_MAX : TXT_MAX; }
  function isOnline() { return navigator.onLine !== false && BNRelay.online(); }
  async function send(text) {
    text = String(text || "").trim().slice(0, limit());
    var img = S.att || "", rp = S.reply;
    if (!text && !img) return;
    if (img && !isOnline()) { paintComposer(true); return; }
    var c = conv(S.active);
    if (S.compose) {
      c = await createFromTo(toValue());
      if (!c) { var ci = $("cl_in"); if (ci && !ci.value) { ci.value = text; ci.dispatchEvent(new Event("input")); } $("cl_to").focus(); return; }
    }
    S.att = ""; S.reply = null;
    if (!c) return;
    var cid = c.id, mid = BNRelay.newId(), ts = Date.now(); TYPS.at = 0;
    var radioOk = !!(S.link && S.dev && S.dev.radio === "ok"), viaRadio = !!(S.link && c.def && text), online = navigator.onLine !== false;
    var out = { mid: mid, dir: "out", text: text, ts: ts, on: online ? "pending" : "fail", rad: viaRadio ? (radioOk ? "pending" : "fail") : "" };
    if (img) out.img = img; if (rp) out.reply_to = rp;
    S.smoothNext = true;
    addMsg(cid, out, true);
    S.forceBottom = true; renderFeed(); play("sent");
    if (viaRadio) {
      S.pendingRadio.push({ cid: cid, mid: mid });
      S.link.send({ cmd: "send", to: "broadcast", text: text }).catch(function () { patchMsg(cid, mid, function (m) { m.rad = "fail"; }); });
    }
    if (online) {
      var R = S.rooms[cid], disc = S.disc;
      if (!R && S.pend[cid]) { try { await S.pend[cid]; } catch (e) {} R = S.rooms[cid]; }
      reinvite(c);
      var pl = { v: 2, mid: mid, name: myName(), text: text, node: disc && S.dev ? S.dev.node_id : null, ts: ts };
      if (img) pl.img = img; if (rp) pl.reply_to = rp;
      try { if (!R) throw new Error("not ready"); await BNRelay.send(R, await signedPayload(pl, !!img)); patchMsg(cid, mid, function (m) { m.on = "ok"; }); }
      catch (e) { patchMsg(cid, mid, function (m) { m.on = "fail"; }); }
    }
  }
  async function sendEvent(cid, ev, eph) {
    if (!isOnline()) return;
    var R = S.rooms[cid];
    if (!R && S.pend[cid]) { try { await S.pend[cid]; } catch (e) {} R = S.rooms[cid]; }
    if (!R) return;
    ev.v = 2; ev.mid = BNRelay.newId(); ev.name = myName(); ev.text = ""; ev.ts = Date.now();
    try { await BNRelay.send(R, await signedPayload(ev, true), eph ? { eph: true } : undefined); } catch (e) { if (!eph) console.warn(e); }
  }
  function react(cid, mid, emoji) {
    var on = false, found = false;
    patchMsg(cid, mid, function (m) { found = true; m.reacts = m.reacts || {}; if (m.reacts.me === emoji) delete m.reacts.me; else { m.reacts.me = emoji; on = true; } });
    if (found) sendEvent(cid, { kind: "react", target_mid: mid, emoji: emoji, on: on });
    return on;
  }
  function applyReact(cid, m, who, hist) {
    if (typeof m.target_mid !== "string" || !tapName(m.emoji)) return;
    var a = msgsOf(cid), mine = false, hit = false;
    for (var i = a.length - 1; i >= 0; i--) if (a[i].mid === m.target_mid) {
      var t = a[i]; t.reacts = t.reacts || {}; hit = true; mine = t.dir === "out";
      if (m.on) t.reacts[who] = m.emoji; else if (t.reacts[who] === m.emoji) delete t.reacts[who];
      putMsg(cid, t); break;
    }
    if (!hit) return;
    if (cid === S.active) renderFeed();
    var cc = conv(cid); if (!hist && m.on && mine && !(cc && cc.muted)) play("received");
  }
  async function onIncoming(cid, m, hist) {
    if (!m) return;
    var cv = conv(cid), pblk = !!(cv && cv.kind === "direct" && cv.peerUser && isBlocked(cv.peerUser));
    if (m.kind === "typing") {
      if (hist || pblk || m._sid === BNRelay.sid()) return;
      var tu = await verifyMsg(m); if (isBlocked(handleUser(tu))) return;
      (TYP[cid] = TYP[cid] || {})[m._sid || "?"] = { name: String(m.name || "").slice(0, 32), at: Date.now() };
      if (cid === S.active) paintTyping();
      setTimeout(function () { if (cid === S.active) paintTyping(); }, 5100);
      return;
    }
    if (m.kind === "react") { if (m._sid === BNRelay.sid() || pblk) return; var ru = await verifyMsg(m); if (isBlocked(handleUser(ru))) return; applyReact(cid, m, ru || ("s:" + (m._sid || "?")), hist); return; }
    if (m.kind || typeof m.text !== "string") return;
    if (m._sid === BNRelay.sid() || (m.mid && msgsOf(cid).some(function (x) { return x.mid === m.mid; }))) return;
    var k = dupKey(m.node, m.text); if (m.node && sawRecently(k) && !hist) return; if (m.node) remember(k);
    var uh = await verifyMsg(m);
    if (pblk || isBlocked(handleUser(uh))) return;            /* blocked: silently ignored until unblocked */
    if (TYP[cid]) delete TYP[cid][m._sid || "?"];
    if (uh) learnContact(uh, m);
    var inm = { mid: m.mid || ("r" + m._ts + (m._sid || "")), dir: "in", name: String(m.name || "Unknown").slice(0, 32), uh: uh, text: m.text.slice(0, TXT_MAX), ts: m._ts || m.ts || Date.now() };
    if (validImg(m.img)) inm.img = m.img;
    var rq = cleanReply(m.reply_to); if (rq) inm.reply_to = rq;
    if (!inm.text && !inm.img) return;
    if (!hist) S.smoothNext = true;
    var ok = addMsg(cid, inm, !hist);
    if (ok && !hist) { if (!(cv && cv.muted)) { play("received"); notifyTitle(cname(cv)); } }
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
  function notifyTitle(who) {
    if (!document.hidden) return;
    document.title = "\u25cf " + (who ? String(who).slice(0, 32) + " | " : "") + "Messages | BLACKOUT.NETWORK";
    clearTimeout(tTimer);
  }
  document.addEventListener("visibilitychange", function () { if (!document.hidden) { document.title = baseTitle; if (S.active) { markRead(S.active); renderList(); } } });

  /* ---------------- identity: a key made on this device; its short tag makes "name#TAG" unique with no server ---------------- */
  var A32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ", vkeys = {};
  function b64(u8) { var s = "", i = 0; for (; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000)); return btoa(s); }
  function unb64(t) { var b = atob(t), u = new Uint8Array(b.length); for (var i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u; }
  function hasCrypto() { return !!(window.crypto && crypto.subtle); }
  async function tagFor(x, y) {
    var h = new Uint8Array(await crypto.subtle.digest("SHA-256", te.encode("BLACKOUT.NETWORK/comms/v1/tag|" + x + "." + y)));
    var bits = (h[0] << 12) | (h[1] << 4) | (h[2] >> 4), t = "";
    for (var i = 3; i >= 0; i--) t += A32.charAt((bits >> (i * 5)) & 31);
    return t;
  }
  async function ensureIdentity() {
    var id = await dbGet("identity", "me");
    if (!(id && id.jwk && id.jwk.d && id.x && id.y)) {
      var kp = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
      var j = await crypto.subtle.exportKey("jwk", kp.privateKey);
      id = { jwk: { kty: j.kty, crv: j.crv, x: j.x, y: j.y, d: j.d, ext: true }, x: j.x, y: j.y, created: Date.now() };
      await dbPut("identity", id, "me");
    }
    S.signKey = await crypto.subtle.importKey("jwk", id.jwk, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
    try {
      if (!(id.dh && id.dh.d)) {
        var dk = await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, true, ["deriveKey"]);
        var dj = await crypto.subtle.exportKey("jwk", dk.privateKey);
        id.dh = { kty: dj.kty, crv: dj.crv, x: dj.x, y: dj.y, d: dj.d, ext: true }; await dbPut("identity", id, "me");
      }
      S.dhKey = await crypto.subtle.importKey("jwk", { kty: "EC", crv: "P-256", x: id.dh.x, y: id.dh.y, d: id.dh.d, ext: true }, { name: "ECDH", namedCurve: "P-256" }, false, ["deriveKey"]);
    } catch (e) { console.warn(e); S.dhKey = null; }
    id.tag = await tagFor(id.x, id.y); S.ident = id;
    return id;
  }
  function sigExt(m) {
    if (!(m.kind || m.img || m.reply_to)) return "";
    var r = m.reply_to || {};
    return JSON.stringify([m.kind || "", m.img || "", r.mid || "", r.name || "", r.text || "", m.target_mid || "", m.emoji || "", m.on === undefined ? "" : !!m.on]);
  }
  function signStr(m) { var p = ["bn1", m.mid, m.ts, m.text, m.uh, m.name, m.av || ""], x = sigExt(m); if (x) p.push(x); return p.join("|"); }
  async function signedPayload(base, noAv) {
    if (!(S.prof && S.ident && S.signKey)) return base;
    base.uh = S.prof.uniqueHandle;
    if (!noAv && S.prof.avatarDataUrl && S.prof.avatarDataUrl.length < PHOTO_MAX) base.av = S.prof.avatarDataUrl;
    base.pk = { x: S.ident.x, y: S.ident.y };
    base.sig = b64(new Uint8Array(await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, S.signKey, te.encode(signStr(base)))));
    return base;
  }
  async function verifyMsg(m) {
    try {
      if (!(m.sig && m.pk && typeof m.pk.x === "string" && typeof m.pk.y === "string" && typeof m.uh === "string" && hasCrypto())) return "";
      var mm = /^([a-z0-9_.-]{1,20})#([0-9A-HJKMNP-TV-Z]{4})$/.exec(m.uh);
      if (!mm || (await tagFor(m.pk.x, m.pk.y)) !== mm[2]) return "";
      var c = S.contacts[m.uh]; if (c && c.x && c.x !== m.pk.x) return "";
      var ck = m.pk.x + "." + m.pk.y, key = vkeys[ck];
      if (!key) key = vkeys[ck] = await crypto.subtle.importKey("jwk", { kty: "EC", crv: "P-256", x: m.pk.x, y: m.pk.y, ext: true }, { name: "ECDSA", namedCurve: "P-256" }, false, ["verify"]);
      return (await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, key, unb64(m.sig), te.encode(signStr(m)))) ? m.uh : "";
    } catch (e) { return ""; }
  }
  function learnContact(uh, m) {
    var c = S.contacts[uh] || { uh: uh, x: m.pk.x, name: "", av: "" }, nm = String(m.name || "").slice(0, 32), av = validAv(m.av) ? m.av : c.av || "";
    var changed = !S.contacts[uh] || c.name !== nm || c.av !== av;
    c.name = nm; c.av = av; c.seen = Date.now(); S.contacts[uh] = c;
    if (changed) { quiet(dbPut("contacts", c)); if (S.active) { renderFeed(); renderHead(); } renderList(); }
  }
  function normHandle(v) { return String(v || "").toLowerCase().replace(/\s+/g, "_").replace(/[^a-z0-9_.-]/g, "").slice(0, 20); }
  function cleanNick(v) { return String(v || "").replace(/[|\n\r\t]/g, " ").replace(/\s+/g, " ").trim().slice(0, 24); }

  /* ---------------- photo: pick, centre-crop, shrink to 160x160 ---------------- */
  function processPhoto(file) {
    return new Promise(function (res, rej) {
      if (!file) { rej(new Error("no photo")); return; }
      var url = URL.createObjectURL(file), im = new Image();
      im.onload = function () {
        try {
          var w = im.naturalWidth, h = im.naturalHeight, n = Math.min(w, h);
          if (!n) throw new Error("empty");
          var cv = document.createElement("canvas"); cv.width = 160; cv.height = 160;
          var cx = cv.getContext("2d"); cx.fillStyle = "#000"; cx.fillRect(0, 0, 160, 160);
          cx.drawImage(im, (w - n) / 2, (h - n) / 2, n, n, 0, 0, 160, 160);
          var q = 0.8, d = cv.toDataURL("image/jpeg", q);
          while (d.length > 20000 && q > 0.25) { q -= 0.1; d = cv.toDataURL("image/jpeg", q); }
          URL.revokeObjectURL(url); res(d);
        } catch (e) { URL.revokeObjectURL(url); rej(e); }
      };
      im.onerror = function () { URL.revokeObjectURL(url); rej(new Error("bad photo")); };
      im.src = url;
    });
  }

  function processChatPhoto(file) {
    return new Promise(function (res, rej) {
      if (!file) { rej(new Error("no photo")); return; }
      var url = URL.createObjectURL(file), im = new Image();
      im.onload = function () {
        try {
          var w = im.naturalWidth, h = im.naturalHeight; if (!w || !h) throw new Error("empty");
          var side = 720, q = 0.72, d = "", cv = document.createElement("canvas"), cx = cv.getContext("2d");
          for (var pass = 0; pass < 10; pass++) {
            var k = Math.min(1, side / Math.max(w, h));
            cv.width = Math.max(1, Math.round(w * k)); cv.height = Math.max(1, Math.round(h * k));
            cx.fillStyle = "#000"; cx.fillRect(0, 0, cv.width, cv.height); cx.drawImage(im, 0, 0, cv.width, cv.height);
            d = cv.toDataURL("image/jpeg", q);
            if (d.length <= CHAT_IMG_MAX) break;
            if (q > 0.5) q = Math.round((q - 0.1) * 100) / 100; else side = Math.round(side * 0.82);
          }
          URL.revokeObjectURL(url);
          if (d.length > CHAT_IMG_MAX || d.indexOf("data:image/jpeg") !== 0) throw new Error("big");
          res(d);
        } catch (e) { URL.revokeObjectURL(url); rej(e); }
      };
      im.onerror = function () { URL.revokeObjectURL(url); rej(new Error("bad photo")); };
      im.src = url;
    });
  }

  /* ---------------- composer: photo, reply banner, live character count, offline notice ---------------- */
  function paintComposer(flash) {
    var inp = $("cl_in"); if (!inp) return;
    var max = limit(), n = inp.value.length;
    if (String(inp.maxLength) !== String(max)) inp.maxLength = max;
    if (n > max) { inp.value = inp.value.slice(0, max); n = max; }
    var ct = $("cl_cnt"); ct.textContent = n + " / " + max; ct.hidden = !n;
    ct.classList.toggle("is-warn", n >= max - Math.max(20, Math.round(max * 0.1))); ct.classList.toggle("is-max", n >= max);
    var at = $("cl_att"); at.hidden = !S.att;
    if (S.att) { var box = $("cl_att_im"); if (box.getAttribute("data-src") !== String(S.att.length) + S.att.slice(-24)) { box.textContent = ""; var im = document.createElement("img"); im.alt = ""; im.src = S.att; box.appendChild(im); box.setAttribute("data-src", String(S.att.length) + S.att.slice(-24)); } }
    var rb = $("cl_rpb"); rb.hidden = !S.reply;
    if (S.reply) { $("cl_rpb_n").textContent = S.reply.name || ""; $("cl_rpb_t").textContent = S.reply.text || "Photo"; }
    var off = !isOnline() && !!conv(S.active);
    $("cl_offn").hidden = !(off && (S.att || flash || S.offNote));
    if (flash) S.offNote = true;
    if (!off) S.offNote = false;
    $("cl_photo").setAttribute("aria-disabled", off ? "true" : "false");
    $("cl_send").classList.toggle("is-on", !!(inp.value.trim() || S.att));
  }
  function startReply(mid) {
    var c = conv(S.active); if (!c) return;
    var m = msgsOf(c.id).filter(function (x) { return x.mid === mid; })[0]; if (!m) return;
    S.reply = { mid: m.mid, name: m.dir === "out" ? "You" : (m.name || "Unknown"), text: (m.text || (m.img ? "Photo" : "")).slice(0, 90) };
    paintComposer(); closeTapback();
    setTimeout(function () { $("cl_in").focus(); }, 20);
  }
  function gotoMsg(mid) {
    var t = null, list = $("cl_feed").querySelectorAll(".cl-m");
    for (var i = 0; i < list.length; i++) if (list[i].getAttribute("data-mid") === mid) { t = list[i]; break; }
    if (!t) return false;
    t.scrollIntoView({ behavior: "smooth", block: "center" });
    t.classList.remove("is-hl"); void t.offsetWidth; t.classList.add("is-hl");
    setTimeout(function () { t.classList.remove("is-hl"); }, 1700);
    return true;
  }
  /* ---------------- Tapback bar (double-tap / double-click a bubble) ---------------- */
  var TBK = { mid: "", at: 0 };
  function openTapback(li) {
    var c = conv(S.active); if (!li || !c) return;
    var mid = li.getAttribute("data-mid"), m = msgsOf(c.id).filter(function (x) { return x.mid === mid; })[0]; if (!m) return;
    TBK.mid = mid; TBK.at = Date.now(); TBK.del = false;
    $("cl_tb_copy").hidden = !m.text; $("cl_tb_del").textContent = "Delete";
    var w = $("cl_tbw"), bar = $("cl_tb"), mine = (m.reacts && m.reacts.me) || "";
    [].forEach.call(bar.children, function (b) { var on = b.getAttribute("data-e") === mine; b.classList.toggle("is-on", on); b.setAttribute("aria-pressed", on ? "true" : "false"); });
    w.hidden = false; w.classList.toggle("is-out", m.dir === "out");
    var th = $("cl_thread").getBoundingClientRect(), bub = li.querySelector(".cl-bub") || li, r = bub.getBoundingClientRect(), hd = $("cl_thead").getBoundingClientRect();
    /* Apple layout: reactions above the bubble, actions below it (both below when there is no room on top) */
    var bh = bar.offsetHeight, ww, wh, top = r.top - th.top - bh - 8, minTop = $("cl_top").getBoundingClientRect().bottom - th.top + 6;
    w.style.setProperty("--tbg", Math.round(r.height + 8) + "px");
    if (top < minTop) { w.style.setProperty("--tbg", "0px"); top = r.bottom - th.top + 8; }
    ww = w.offsetWidth; wh = w.offsetHeight;
    var maxTop = $("cl_comp").getBoundingClientRect().top - th.top - wh - 8;
    if (top > maxTop) top = Math.max(minTop, maxTop);
    var left = m.dir === "out" ? r.right - th.left - ww : r.left - th.left;
    left = Math.max(8, Math.min(th.width - ww - 8, left));
    w.style.top = Math.round(top) + "px"; w.style.left = Math.round(left) + "px";
    li.classList.add("is-tb"); $("cl_feed").classList.add("has-tb");
  }
  function closeTapback() {
    var w = $("cl_tbw"); if (!w || w.hidden) return;
    w.hidden = true; TBK.mid = "";
    var f = $("cl_feed"); f.classList.remove("has-tb"); [].forEach.call(f.querySelectorAll(".is-tb"), function (x) { x.classList.remove("is-tb"); });
  }
  function openLightbox(src) {
    var b = $("cl_lb_im"); b.textContent = ""; var im = document.createElement("img"); im.alt = "Photo"; im.src = src; b.appendChild(im);
    $("cl_lb").hidden = false; setTimeout(function () { $("cl_lb_x").focus({ preventScroll: true }); }, 20);
  }
  function closeLightbox() { $("cl_lb").hidden = true; $("cl_lb_im").textContent = ""; }

  /* ---------------- map invites: an ECDH-sealed invite code, readable only by the person you tapped ---------------- */
  function inboxCode() { if (!S.prof) return ""; if (!S.prof.inbox) { S.prof.inbox = BNRelay.code(); saveProfile(); markDirty(); } return S.prof.inbox; }
  function dhPub() { return S.ident && S.ident.dh ? { x: S.ident.dh.x, y: S.ident.dh.y } : null; }
  async function importDh(j) {
    return crypto.subtle.importKey("jwk", { kty: "EC", crv: "P-256", x: j.x, y: j.y, d: j.d, ext: true }, { name: "ECDH", namedCurve: "P-256" }, false, ["deriveKey"]);
  }
  /* Every inbox this account has ever published (this device's current one plus the ones other devices used) is watched, so an invite sealed to any of them is read. */
  async function trackInbox() {
    if (!(S.prof && hasCrypto() && S.dhKey)) return;
    var want = [{ code: inboxCode(), key: S.dhKey }];
    var leg = (S.ident && S.ident.legacy) || [];
    for (var i = 0; i < leg.length; i++) {
      try { if (leg[i] && leg[i].inbox && leg[i].dh && leg[i].dh.d) want.push({ code: leg[i].inbox, key: await importDh(leg[i].dh) }); } catch (e) { console.warn(e); }
    }
    S.inboxes = S.inboxes || [];
    for (var k = 0; k < want.length; k++) {
      if (S.inboxes.some(function (x) { return x.code === want[k].code; })) continue;
      await watchInbox(want[k].code, want[k].key);
    }
  }
  async function watchInbox(code, key) {
    try {
      var R = await BNRelay.open(code); S.inboxes.push({ code: code, key: key, R: R });
      BNRelay.track(R, function (m, h) { m._hist = !!h; onInvite(m, key); }, true);
    } catch (e) { console.warn(e); }
  }
  function untrackInboxes() { (S.inboxes || []).forEach(function (x) { try { BNRelay.untrack(x.R); } catch (e) {} }); S.inboxes = []; }
  async function dhAes(priv, x, y, use) {
    var pub = await crypto.subtle.importKey("jwk", { kty: "EC", crv: "P-256", x: x, y: y, ext: true }, { name: "ECDH", namedCurve: "P-256" }, false, []);
    return crypto.subtle.deriveKey({ name: "ECDH", public: pub }, priv, { name: "AES-GCM", length: 256 }, false, [use]);
  }
  async function onInvite(m, dkey) {
    dkey = dkey || S.dhKey;
    if (!m || m.kind !== "invite" || m._sid === BNRelay.sid() || !dkey || !(m.epk && m.iv && m.ct)) return;
    try {
      var k = await dhAes(dkey, m.epk.x, m.epk.y, "decrypt");
      var o = JSON.parse(td.decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(m.iv) }, k, unb64(m.ct))));
      if (!o || !CODE_RE.test(o.code || "") || S.convs.some(function (c) { return c.code === o.code; })) return;
      var grp = o.kind === "group", fu = typeof o.from_user === "string" && USER_RE.test(o.from_user) ? o.from_user : "";
      if (fu && isBlocked(fu)) return;
      var nm = String(grp ? (o.name || "New Group") : (o.from_name || o.name || fu || "New Message")).slice(0, 40);
      var mem = grp && Array.isArray(o.members) ? o.members.filter(function (x) { return typeof x === "string" && USER_RE.test(x); }).slice(0, 12) : null;
      var c = addConv({ name: nm, code: o.code, kind: grp ? "group" : "direct", peerUser: grp ? "" : fu, members: mem });
      renderList();
      if (S.pend[c.id]) { try { await S.pend[c.id]; } catch (e) {} }
      BNRelay.refresh();
      if (!m._hist) { play("received"); notifyTitle(); }
    } catch (e) { /* sealed for someone else */ }
  }
  /* Publish this account's PUBLIC inbox code + ECDH public key so people can message it by username. No private key ever leaves the device. */
  var DIR = { ok: false, busy: false, again: false };
  function wait(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  /* The PUBLIC directory entry for a profile (inbox code + ECDH public key + display name). Never includes a private key. */
  function dirFields(prof) {
    var dh = dhPub(), o = { display_name: prof ? (prof.nickname || prof.handle || "") : "" };
    if (prof && dh && hasCrypto()) { if (!prof.inbox) { prof.inbox = BNRelay.code(); saveProfile(); markDirty(); } o.inbox_code = prof.inbox; o.dh = { kty: "EC", crv: "P-256", x: dh.x, y: dh.y }; }
    return o;
  }
  /* Awaits the identity keys, retries with backoff on network/5xx/429, refreshes the token on 401, and re-runs on online/visibility until it is confirmed. */
  /* One account, many devices: the encrypted vault is the single source of truth for the account's messaging keys. If another device already
     stored a different key pair, adopt it (and keep this device's old pair so invites sealed to it still open). If the vault has none, store ours first. */
  var KS = { t: 0 };
  async function syncKeys(force) {
    var A = S.acct; if (!(A && A.vk && S.ident && S.prof && hasCrypto() && netUp())) return;
    if (!force && Date.now() - KS.t < 20000) return;
    KS.t = Date.now();
    var r = await api("POST", "/comms/auth/login", { username: A.user, auth_hash: A.auth });
    if (r.status === 200 && r.body.token) { A.token = r.body.token; A.at = Date.now(); }
    if (!(r.status === 200 && r.body.vault_ct)) return;
    var snap; try { snap = await openVault(A.vk, r.body.vault_iv, r.body.vault_ct); } catch (e) { return; }
    var newer = false; try { newer = mergePrefs(snap); } catch (e) { console.warn(e); }
    var I = S.ident, sI = snap.identity || {}, sd = sI.dh, sp = snap.profile && snap.profile.inbox, changed = false;
    var leg = (I.legacy || []).slice();
    (sI.legacy || []).forEach(function (x) { if (x && x.inbox && x.dh && x.dh.d && !leg.some(function (y) { return y.inbox === x.inbox; })) { leg.push(x); changed = true; } });
    if (sd && sd.d && sd.x && sp) {
      if (!(I.dh && I.dh.x === sd.x && S.prof.inbox === sp)) {
        if (I.dh && I.dh.d && S.prof.inbox && !leg.some(function (y) { return y.inbox === S.prof.inbox; })) leg.push({ inbox: S.prof.inbox, dh: I.dh });
        leg = leg.filter(function (y) { return y.inbox !== sp; });
        I.dh = { kty: sd.kty, crv: sd.crv, x: sd.x, y: sd.y, d: sd.d, ext: true }; S.prof.inbox = sp;
        try { S.dhKey = await importDh(I.dh); } catch (e) { console.warn(e); }
        changed = true;
      }
    } else changed = true;                      /* the vault has no messaging keys yet: this device's become the account's */
    I.legacy = leg.slice(-8);
    if (changed) {
      await dbPut("identity", I, "me"); saveProfile();
      untrackInboxes(); await trackInbox();
      ACC.dirty = true; await pushVault();
    } else if (newer) { ACC.dirty = true; await pushVault(); }
  }
  /* bring contacts + preferences from the other signed-in devices when this one comes back to the foreground */
  var PREF = { t: 0 };
  function pullPrefs() { if (!(S.acct && S.acct.vk && S.prof) || document.hidden || !netUp() || Date.now() - PREF.t < 60000) return; PREF.t = Date.now(); syncKeys(true).catch(function () {}); }
  document.addEventListener("visibilitychange", pullPrefs); window.addEventListener("focus", pullPrefs);
  async function publishDir() {
    if (DIR.busy) { DIR.again = true; return DIR.ok; }
    if (!(S.acct && S.acct.token && S.prof && hasCrypto())) return false;
    DIR.busy = true;
    try {
      try { if (!(S.ident && S.dhKey)) await ensureIdentity(); await syncKeys(); } catch (e) { console.warn(e); }
      for (var n = 0; n < 6; n++) {
        if (!(S.acct && S.acct.token)) break;
        if (!netUp()) break;
        if (!(S.ident && S.dhKey && S.ident.dh)) { try { await ensureIdentity(); } catch (e) { console.warn(e); } }
        if (!(S.dhKey && dhPub())) { await wait(500 * (n + 1)); continue; }
        var f = dirFields(S.prof); if (!f.inbox_code) { await wait(500 * (n + 1)); continue; }
        try {
          var r = await api("POST", "/comms/auth/directory", f, S.acct.token);
          if (r.status === 401 && await reauth()) r = await api("POST", "/comms/auth/directory", f, S.acct.token);
          if (r.status === 200) { DIR.ok = true; return true; }
          if (r.status === 400 || r.status === 403 || r.status === 401) break;      /* not retryable here; the next sign-in or online event tries again */
        } catch (e) { console.warn(e); }
        await wait(Math.min(8000, 600 * Math.pow(2, n)));
      }
      return false;
    } finally { DIR.busy = false; if (DIR.again) { DIR.again = false; if (!DIR.ok) setTimeout(publishDir, 1500); } }
  }
  function dirRetry() { if (S.acct && S.prof && !document.hidden && (!DIR.ok || Date.now() - KS.t > 300000)) { if (DIR.ok) DIR.ok = false; publishDir(); } }
  window.addEventListener("online", dirRetry);
  document.addEventListener("visibilitychange", dirRetry);
  setInterval(dirRetry, 45000);
  async function messagePerson(p) {
    if (!p || !p.id) return null;
    var c = S.convs.filter(function (x) { return x.peer === p.id; })[0];
    if (!c) {
      c = addConv({ name: String(p.name || "Nearby").slice(0, 40), code: BNRelay.code(), kind: "direct" }); c.peer = p.id; saveConvs();
      if (p.invite_code && p.dh && hasCrypto()) {
        try {
          var eph = await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, true, ["deriveKey"]);
          var ej = await crypto.subtle.exportKey("jwk", eph.publicKey), k = await dhAes(eph.privateKey, p.dh.x, p.dh.y, "encrypt");
          var iv = crypto.getRandomValues(new Uint8Array(12));
          var ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv }, k, te.encode(JSON.stringify({ code: c.code, name: myName(), uh: S.prof ? S.prof.uniqueHandle : "" }))));
          var R = await BNRelay.open(p.invite_code);
          await BNRelay.send(R, { kind: "invite", v: 1, epk: { x: ej.x, y: ej.y }, iv: b64(iv), ct: b64(ct), ts: Date.now() });
        } catch (e) { console.warn(e); }
      }
    }
    closeSheet(); select(c.id, true);
    return c;
  }

  /* ---------------- encrypted backup (.blackout): PBKDF2-SHA256 150,000 + AES-GCM-256, all in this browser ---------------- */
  async function backupKey(pass, salt, iter, use) {
    var base = await crypto.subtle.importKey("raw", te.encode(pass), "PBKDF2", false, ["deriveKey"]);
    return crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt: salt, iterations: iter }, base, { name: "AES-GCM", length: 256 }, false, [use]);
  }
  function snapshot() {
    var msgs = [];
    S.convs.forEach(function (c) { msgsOf(c.id).forEach(function (m) { var r = {}; for (var k in m) r[k] = m[k]; r.cid = c.id; r.k = msgKey(c.id, m); msgs.push(r); }); });
    return { v: 1, created: Date.now(), profile: S.prof, identity: { jwk: S.ident.jwk, x: S.ident.x, y: S.ident.y, created: S.ident.created || 0, dh: S.ident.dh || null, legacy: S.ident.legacy || [] },
             conversations: S.convs, messages: msgs, contacts: Object.keys(S.contacts).map(function (k) { return S.contacts[k]; }) };
  }
  async function sealBackup(pass) {
    var salt = crypto.getRandomValues(new Uint8Array(16)), iv = crypto.getRandomValues(new Uint8Array(12));
    var key = await backupKey(pass, salt, PBKDF_ITER, "encrypt");
    var ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv }, key, te.encode(JSON.stringify(snapshot()))));
    return JSON.stringify({ app: "BLACKOUT.NETWORK Messages backup", v: 1, kdf: "PBKDF2-SHA256", iter: PBKDF_ITER, cipher: "AES-GCM-256", salt: b64(salt), iv: b64(iv), data: b64(ct) });
  }
  async function openBackup(text, pass) {
    var f; try { f = JSON.parse(text); } catch (e) { throw new Error("file"); }
    if (!f || f.app !== "BLACKOUT.NETWORK Messages backup" || f.v !== 1 || !f.salt || !f.iv || !f.data || !(f.iter >= 1000 && f.iter <= 1000000)) throw new Error("file");
    var snap;
    try {
      var key = await backupKey(pass, unb64(f.salt), f.iter, "decrypt");
      snap = JSON.parse(td.decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(f.iv) }, key, unb64(f.data))));
    } catch (e) { throw new Error("pass"); }
    var P = snap && snap.profile, I = snap && snap.identity;
    if (!(P && /^[a-z0-9_.-]{1,20}$/.test(P.handle || "") && I && I.jwk && I.jwk.d && Array.isArray(snap.conversations) && Array.isArray(snap.messages))) throw new Error("file");
    return snap;
  }
  function today() { var d = new Date(), z = function (n) { return (n < 10 ? "0" : "") + n; }; return d.getFullYear() + "-" + z(d.getMonth() + 1) + "-" + z(d.getDate()); }
  function download(name, text) {
    var u = URL.createObjectURL(new Blob([text], { type: "application/octet-stream" })), a = document.createElement("a");
    a.href = u; a.download = name; a.style.display = "none"; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(u); }, 5000);
  }
  async function applySnapshot(snap) {
    ACC.applying = true;
    await Promise.all(STORES.map(dbClear));
    await dbPut("profile", snap.profile, "me"); await dbPut("identity", snap.identity, "me");
    for (var i = 0; i < snap.conversations.length; i++) { var c = snap.conversations[i]; if (c && c.id && c.name && c.code) await dbPut("conversations", c); }
    for (var j = 0; j < snap.messages.length; j++) { var m = snap.messages[j]; if (m && m.cid && m.k) await dbPut("messages", m); }
    for (var q = 0; q < (snap.contacts || []).length; q++) { var ct = snap.contacts[q]; if (ct && ct.uh) await dbPut("contacts", ct); }
    BNRelay.setSid(snap.profile.sid);
    Object.keys(S.rooms).forEach(function (id) { try { BNRelay.untrack(S.rooms[id]); } catch (e) {} });
    BNRelay.reset(); S.inboxes = []; S.rooms = {}; S.msgs = {}; S.contacts = {}; S.fresh = {}; S.recent = {}; S.active = null; S.compose = false; vkeys = {};
    await loadState();
    ACC.applying = false;
    if (S.acct) await saveAcct();
    closeSheet(); hideOnboarding(); app.setAttribute("data-pane", "list");
    await enterApp();
  }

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
    [].forEach.call(document.querySelectorAll(".cl-hwg"), function (g) { g.hidden = !S.link; });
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
  function paintProfile() {
    var P = S.prof; if (!P) return;
    paintAv($("cl_pav"), { id: "me", name: myName(), av: P.avatarDataUrl || "" });
    $("cl_pphoto").textContent = P.avatarDataUrl ? "Change Photo" : "Add Photo"; $("cl_pphoto_rm").hidden = !P.avatarDataUrl;
    $("cl_name_in").value = P.handle; $("cl_nick_in").value = P.nickname || ""; $("cl_prof_msg").textContent = "";
  }
  function contactURI() {
    var P = S.prof || {}, I = S.ident || {}, q = [];
    if (P.uniqueHandle) q.push("h=" + encodeURIComponent(P.uniqueHandle));
    var n = myName(); if (n) q.push("n=" + encodeURIComponent(n));
    if (I.x && I.y) { q.push("x=" + encodeURIComponent(I.x)); q.push("y=" + encodeURIComponent(I.y)); }
    var d = nodeId(); if (d) q.push("d=" + encodeURIComponent(d));
    return "blackout://contact?" + q.join("&");
  }
  function paintSettings() {
    var sn = $("cl_snd"); sn.textContent = S.sound ? "On" : "Off"; sn.setAttribute("aria-checked", String(S.sound));
    var ds = $("cl_disc"); ds.textContent = S.disc ? "Discoverable" : "Private"; ds.setAttribute("aria-checked", String(S.disc));
    $("cl_disc_n").textContent = S.disc ? "Discoverable: your device ID is shared with messages you send." : "Private: your device ID is left out of messages you send.";
    var id = nodeId(); $("cl_node").textContent = id; $("cl_node_s").textContent = S.link ? "Your connected device" : "This browser \u00b7 no device connected";
    $("cl_uid").textContent = (S.prof && S.prof.uniqueHandle) || "";
    try { $("cl_qr").innerHTML = qrSvg(contactURI()); } catch (e) { $("cl_qr").textContent = ""; }
    paintHardware(); paintAcctSettings();
  }
  function paintAll() { renderHead(); renderList(); paintBadges(); paintComposer(); if (S.sheet === "set") paintSettings(); }

  /* ---------------- sheets ---------------- */
  function openSheet(which) {
    closeSheet(); S.sheet = which; S.confirmDel = false; ACC.confirmOut = false; ACC.forceOut = false;
    var id = which === "set" ? "cl_sheet_set" : "cl_sheet_info";
    if (which === "set") { paintProfile(); bkReset(); paintSettings(); } else paintInfo();
    $(id).hidden = false; app.classList.add("has-sheet");
    setTimeout(function () { var f = $(id).querySelector("button.cl-pri"); if (f) f.focus({ preventScroll: true }); }, 30);
  }
  function closeSheet() { $("cl_sheet_set").hidden = true; $("cl_sheet_info").hidden = true; $("cl_sheet_ct").hidden = true; S.sheet = null; app.classList.remove("has-sheet"); }
  /* ---------------- Contact Card / Group Info (one sheet) ---------------- */
  var CARD = { u: "", cid: "", confirm: "", edit: false, net: null };
  function cardConv() { return CARD.cid ? conv(CARD.cid) : null; }
  function cardName() { var c = cardConv(); return CARD.u ? personName(CARD.u, (CARD.net && CARD.net.display_name) || (c ? c.name : "")) : (c ? cname(c) : ""); }
  function openCard(o) {
    closeSheet(); closeCm(); closeTapback();
    CARD.u = o && o.u || ""; CARD.cid = o && o.cid || ""; CARD.confirm = ""; CARD.edit = false; CARD.net = null; S.confirmDel = false;
    if (!CARD.cid && CARD.u) { var dc = S.convs.filter(function (x) { return x.kind === "direct" && x.peerUser === CARD.u; })[0]; if (dc) CARD.cid = dc.id; }
    if (!CARD.u && CARD.cid) { var cc = conv(CARD.cid); if (cc && cc.kind === "direct" && cc.peerUser) CARD.u = cc.peerUser; }
    if (!CARD.u && !cardConv()) return;
    S.sheet = "info"; $("cl_i_msgn").textContent = "";
    paintInfo(); $("cl_sheet_info").hidden = false; app.classList.add("has-sheet");
    var u = CARD.u;
    if (u && !(bookEnt(u) && bookEnt(u).n)) searchPeople(u, 5).then(function (r) { var p = r.users.filter(function (x) { return x.username === u; })[0]; if (p && CARD.u === u) { CARD.net = p; if (S.sheet === "info") paintInfo(); } });
    setTimeout(function () { var f = $("cl_info_done"); if (f) f.focus({ preventScroll: true }); }, 30);
  }
  function paintInfo() {
    var c = cardConv(), u = CARD.u, grp = !!(c && c.kind === "group"), e = u ? bookEnt(u) : null, disp = cardName();
    if (!c && !u) return;
    $("cl_info_h").textContent = grp ? "Group" : "Contact";
    var iav = $("cl_iav"), stk = $("cl_iavs");
    if (grp) {
      iav.hidden = true; stk.hidden = false; stk.textContent = "";
      var mem = (c.members || []).filter(function (x) { return x !== myUser(); });
      (mem.length ? mem.slice(0, 3) : [c.name]).forEach(function (mu) { var a = el("span", "cl-av cl-av-lg"); paintAv(a, { id: mu, name: mem.length ? personName(mu) : c.name, av: mem.length ? avFor(mu) : "" }); stk.appendChild(a); });
    } else { iav.hidden = false; stk.hidden = true; paintAv(iav, c && !u ? c : { id: c ? c.id : u, name: disp, av: c ? convAv(c) : avFor(u) }); }
    $("cl_iname").textContent = disp;
    $("cl_iuser").textContent = u ? "@" + u : grp ? ((c.members || []).length ? c.members.length + " People" : "Group") : "";
    var real = (e && e.n) || (CARD.net && CARD.net.display_name) || "";
    $("cl_ialt").textContent = e && e.nick && real && real !== e.nick ? real : "";
    $("cl_ialt").hidden = !$("cl_ialt").textContent;
    $("cl_i_msg").hidden = !u || u === myUser();
    var mt = $("cl_i_mute"); mt.hidden = !c; if (c) { mt.setAttribute("aria-checked", c.muted ? "true" : "false"); mt.textContent = c.muted ? "Alerts Hidden" : "Hide Alerts"; }
    $("cl_qa").hidden = $("cl_i_msg").hidden && mt.hidden;
    $("cl_c_edit").hidden = !u || u === myUser(); $("cl_c_edit").textContent = CARD.edit ? "Cancel" : "Edit";
    $("cl_c_editf").hidden = !(u && CARD.edit);
    if (CARD.edit && document.activeElement !== $("cl_c_nick") && document.activeElement !== $("cl_c_notes")) { $("cl_c_nick").value = e && e.nick || ""; $("cl_c_notes").value = e && e.notes || ""; $("cl_c_nick").placeholder = real || "Nickname"; }
    $("cl_c_notesv").hidden = !(e && e.notes && !CARD.edit); $("cl_c_notest").textContent = e && e.notes || "";
    $("cl_g_name").hidden = !(c && (grp || !u)); if (c && document.activeElement !== $("cl_ren_in")) $("cl_ren_in").value = c.name;
    $("cl_g_mem").hidden = !grp;
    var ml = $("cl_i_mem"); ml.textContent = "";
    if (grp) {
      var people = (c.members || []).filter(function (x) { return x !== myUser(); });
      people.forEach(function (mu) {
        var li = el("li", "cl-ctli"), b = el("button", "cl-ctr"); b.type = "button"; b.setAttribute("data-mem", mu);
        var a = el("span", "cl-av cl-av-s2"); paintAv(a, { id: mu, name: personName(mu), av: avFor(mu) }); b.appendChild(a);
        var t = el("span", "cl-ctt"); t.appendChild(el("b", "cl-rn", personName(mu))); t.appendChild(el("span", "cl-pv", "@" + mu + (isBlocked(mu) ? " \u00b7 Blocked" : ""))); b.appendChild(t);
        var ch = el("i", "cl-rch"); ch.innerHTML = ICO.chev; b.appendChild(ch);
        li.appendChild(b); ml.appendChild(li);
      });
      if (!people.length) ml.appendChild(el("li", "cl-sug-n", "People you add appear here."));
    }
    var bk = $("cl_c_book"); bk.hidden = !u || u === myUser(); bk.textContent = e ? (CARD.confirm === "unbook" ? "Tap Again to Remove" : "Remove Contact") : "Save to Contacts";
    bk.classList.toggle("cl-danger", !!e);
    var fv = $("cl_c_fav"); fv.hidden = !u || u === myUser(); fv.textContent = e && e.fav ? "Remove from Favorites" : "Add to Favorites";
    $("cl_pin").hidden = !c; if (c) $("cl_pin").textContent = c.pinned ? "Unpin" : "Pin";
    $("cl_copy_code").hidden = !grp; $("cl_copy_link").hidden = !grp;
    $("cl_copy_code").textContent = "Copy Invite Code"; $("cl_copy_link").textContent = "Copy Invite Link";
    var bl = $("cl_c_block"); bl.hidden = !u || u === myUser();
    bl.textContent = isBlocked(u) ? "Unblock Contact" : CARD.confirm === "block" ? "Tap Again to Block" : "Block Contact";
    $("cl_c_danger").hidden = !c;
    $("cl_clear").textContent = CARD.confirm === "clear" ? "Tap Again to Clear" : "Clear Messages";
    $("cl_del").hidden = !c || !!c.def; $("cl_del").textContent = S.confirmDel ? (grp ? "Tap Again to Leave" : "Tap Again to Delete") : (grp ? "Leave Group" : "Delete Conversation");
  }
  /* Group Info > Add Person: a sealed invite to the room, readable only by them */
  async function addMember(gid, u) {
    var c = conv(gid); if (!c || c.kind !== "group" || !u) return;
    var say = function (t) { openCard({ cid: gid }); $("cl_i_msgn").textContent = t; };
    if ((c.members || []).indexOf(u) >= 0) { say(personName(u) + " is already in this group."); return; }
    if (u === myUser()) { say("You're already in this group."); return; }
    var rec; try { rec = await lookupUser(u); } catch (e) { rec = { fail: true }; }
    if (!rec || rec.fail || rec.miss) { say("Couldn't add @" + u + " right now. Try again."); return; }
    if (rec.notReady) { say("@" + u + " needs to open Comms once first."); return; }
    var mem = (c.members || []).concat([u]).slice(0, 12), all = mem.slice(); if (myUser() && all.indexOf(myUser()) < 0) all.push(myUser());
    try { await sealInvite(rec, { code: c.code, kind: "group", name: c.name, from_user: myUser(), from_name: myName(), members: all }); }
    catch (e) { console.warn(e); say("Couldn't reach @" + u + " right now. Try again."); return; }
    c.members = mem; saveConvs(); say(personName(u, rec.display_name) + " was added.");
  }

  /* ---------------- Contacts: Favorites, A to Z, search everyone, Add, Blocked ---------------- */
  var CT = { mode: "", q: "", net: [], id: 0, t: 0, busy: false, blk: false, gid: "" };
  function ctLabel(e) { return e.nick || e.n || ("@" + e.u); }
  function openContacts(mode, opt) {
    var gid = mode === "add" ? (CARD.cid || S.active) : "";
    closeSheet(); closeCm(); closeTapback(); closePlm();
    S.sheet = "ct"; CT.mode = mode || ""; CT.q = ""; CT.net = []; CT.busy = false; CT.blk = !!(opt && opt.blocked); CT.gid = gid;
    $("cl_ct_q").value = ""; $("cl_ct_q").placeholder = "Search";
    $("cl_ct_h").textContent = CT.mode === "add" ? "Add Person" : CT.mode === "pick" ? "Choose Contact" : CT.blk ? "Blocked Contacts" : "Contacts";
    $("cl_sheet_ct").hidden = false; app.classList.add("has-sheet"); renderContacts();
    if (isDesktop() || CT.mode) setTimeout(function () { $("cl_ct_q").focus({ preventScroll: true }); }, 40);
  }
  function ctRow(u, name, sub, act) {
    var li = el("li", "cl-ctli"), b = el("button", "cl-ctr"); b.type = "button"; b.setAttribute("data-ct", u);
    var av = el("span", "cl-av cl-av-s2"); paintAv(av, { id: u, name: name, av: avFor(u) }); b.appendChild(av);
    var t = el("span", "cl-ctt"), nb = el("b", "cl-rn", name);
    var e = bookEnt(u); if (e && e.fav) { var st = el("i", "cl-star"); st.setAttribute("aria-label", "Favorite"); st.innerHTML = ICO.star; nb.appendChild(st); }
    t.appendChild(nb); if (sub) t.appendChild(el("span", "cl-pv", sub)); b.appendChild(t); li.appendChild(b);
    if (act) { var a = el("button", "cl-btn cl-sm cl-cta" + (act.pri ? " cl-pri" : ""), act.label); a.type = "button"; a.setAttribute("data-" + act.act, u); a.setAttribute("aria-label", act.label + " " + name); li.appendChild(a); }
    return li;
  }
  function ctSec(ul, t, cls) { var h = el("li", "cl-sec" + (cls ? " " + cls : ""), t); h.setAttribute("role", "presentation"); ul.appendChild(h); }
  function renderContacts() {
    var ul = $("cl_ct_list"), q = squash(CT.q), b = book(), list = [];
    ul.textContent = ""; $("cl_ct_qx").hidden = !CT.q;
    var hint = $("cl_ct_hint");
    hint.textContent = CT.mode === "add" ? "Choose someone to add to this group." : CT.mode === "pick" ? "Choose who to message." : CT.addHint ? "Search everyone on BLACKOUT.NETWORK by name or username, then tap Add." : "";
    hint.hidden = !hint.textContent;
    if (CT.blk) {
      var bl = blockedList();
      bl.forEach(function (u) { ul.appendChild(ctRow(u, personName(u), "@" + u, { act: "unb", label: "Unblock" })); });
      if (!bl.length) { var em0 = el("li", "cl-ctem"); em0.appendChild(el("b", "cl-es-t", "No Blocked Contacts")); em0.appendChild(el("span", "cl-es-s", "People you block can't send you messages or invites.")); ul.appendChild(em0); }
      return;
    }
    Object.keys(b).forEach(function (u) {
      var e = b[u]; if (!e || e.del || !USER_RE.test(u)) return; e.u = u;
      if (q && squash(ctLabel(e)).indexOf(q) < 0 && squash(u).indexOf(q) < 0 && squash(e.n).indexOf(q) < 0) return;
      list.push(e);
    });
    var byL = function (x, y) { return ctLabel(x).replace(/^@/, "").localeCompare(ctLabel(y).replace(/^@/, ""), undefined, { sensitivity: "base" }); };
    list.sort(byL);
    var act = CT.mode ? { act: "pk", label: CT.mode === "add" ? "Add" : "Choose", pri: true } : { act: "msg", label: "Message" };
    var favs = list.filter(function (e) { return e.fav; });
    if (favs.length && !q) { ctSec(ul, "Favorites"); favs.forEach(function (e) { ul.appendChild(ctRow(e.u, ctLabel(e), "@" + e.u, act)); }); }
    var cur = "";
    list.forEach(function (e) {
      var L = ctLabel(e).replace(/^@/, "").charAt(0).toUpperCase(); if (!/[A-Z]/.test(L)) L = "#";
      if (L !== cur) { cur = L; ctSec(ul, L, "cl-az"); }
      ul.appendChild(ctRow(e.u, ctLabel(e), "@" + e.u + (isBlocked(e.u) ? " \u00b7 Blocked" : ""), act));
    });
    if (q) {
      var net = CT.net.filter(function (p) { return !bookEnt(p.username); });
      if (CT.busy && !net.length) ctSec(ul, "Searching\u2026", "cl-sec-s");
      else if (net.length) {
        ctSec(ul, "On BLACKOUT.NETWORK");
        net.forEach(function (p) { ul.appendChild(ctRow(p.username, p.display_name || "@" + p.username, "@" + p.username + (p.ready ? "" : " \u00b7 Needs to open Comms once"), CT.mode ? act : { act: "add", label: "Add", pri: true })); });
      }
    }
    if (!ul.children.length) {
      var em = el("li", "cl-ctem");
      em.appendChild(el("b", "cl-es-t", q ? "No Results" : "No Contacts"));
      em.appendChild(el("span", "cl-es-s", q ? "No one on BLACKOUT.NETWORK matches that name or username." : "Tap + to find people on BLACKOUT.NETWORK and save them here."));
      ul.appendChild(em);
    }
    if (!q && !CT.mode) { var bl2 = blockedList(); if (bl2.length) { ctSec(ul, "Blocked"); bl2.forEach(function (u) { ul.appendChild(ctRow(u, personName(u), "@" + u, { act: "unb", label: "Unblock" })); }); } }
  }
  function schedCt() {
    clearTimeout(CT.t); var q = CT.q.trim();
    if (!squash(q) || CT.blk) { CT.id++; CT.net = []; CT.busy = false; renderContacts(); return; }
    CT.busy = true; renderContacts();
    var id = ++CT.id;
    CT.t = setTimeout(async function () { var r = await searchPeople(q, 20); if (id !== CT.id) return; CT.busy = false; CT.net = r.users; renderContacts(); }, 160);
  }
  function netName(u) { var p = CT.net.filter(function (x) { return x.username === u; })[0]; return p ? p.display_name || "" : ""; }
  function pickContact(u) {
    var nm = personName(u, netName(u) || "@" + u), mode = CT.mode, gid = CT.gid;
    closeSheet();
    if (mode === "add") { addMember(gid, u); return; }
    if (!S.compose) newMessage();
    addChip(u, nm); setTimeout(function () { $("cl_to").focus(); }, 30);
  }

  /* ---------------- conversation actions: right-click / long-press menu and swipe actions ---------------- */
  var CM = { cid: "", del: false };
  function paintCm() {
    var c = conv(CM.cid), m = $("cl_cm"); if (!c) return; m.textContent = "";
    [["pin", c.pinned ? "Unpin" : "Pin"], ["mute", c.muted ? "Show Alerts" : "Hide Alerts"], ["unr", unread(c) ? "Mark as Read" : "Mark as Unread"],
     ["info", c.kind === "group" ? "Group Info" : "Contact Info"], ["del", CM.del ? "Tap Again to Delete" : "Delete"]].forEach(function (it) {
      var b = el("button", "cl-btn cl-cmb" + (it[0] === "del" ? " cl-danger" : ""), it[1]); b.type = "button"; b.setAttribute("role", "menuitem"); b.setAttribute("data-cm", it[0]); m.appendChild(b);
    });
  }
  function openCm(cid, x, y) {
    if (!conv(cid)) return; closeTapback(); closePlm(); closeSwipe();
    CM.cid = cid; CM.del = false; paintCm(); CM.at = Date.now();
    var m = $("cl_cm"), r = app.getBoundingClientRect(); m.hidden = false;
    var w = m.offsetWidth, h = m.offsetHeight;
    m.style.left = Math.round(Math.max(8, Math.min(r.width - w - 8, x - r.left))) + "px";
    m.style.top = Math.round(Math.max(8, Math.min(r.height - h - 8, y - r.top))) + "px";
    var f = m.querySelector("button"); if (f) f.focus({ preventScroll: true });
  }
  function closeCm() { var m = $("cl_cm"); if (m && !m.hidden) m.hidden = true; CM.cid = ""; }
  function removeConv(c) {
    dropConv(c); saveConvs(); S.swOpen = null; S.swDel = "";
    if (S.active === c.id) { closeSheet(); S.active = null; if (isDesktop() && S.convs.length) select(sorted()[0].id); else showList(); }
    else renderList();
  }
  function convAct(cid, act) {
    var c = conv(cid); if (!c) return;
    if (act === "pin") { c.pinned = !c.pinned; convPref(c); }
    else if (act === "mute") { c.muted = !c.muted; convPref(c); }
    else if (act === "unr") { if (unread(c)) { var lm = lastMsg(c.id); c.read = Math.max(c.read || 0, lm ? lm.ts : 0); c.unr = false; } else c.unr = true; saveConvs(); }
    else if (act === "info") { openCard({ cid: cid }); return; }
    else if (act === "del") { removeConv(c); return; }
    S.swOpen = null; renderList(); if (S.active === cid) renderHead();
  }
  function closeSwipe() { if (!S.swOpen && !S.swDel) return; S.swOpen = null; S.swDel = ""; [].forEach.call(document.querySelectorAll("#cl_list .cl-li.sw-l, #cl_list .cl-li.sw-r"), function (li) { li.classList.remove("sw-l", "sw-r"); }); }
  /* composer + menu (Photos, Location) */
  function closePlm() { var p = $("cl_plm"); if (p && !p.hidden) { p.hidden = true; $("cl_photo").setAttribute("aria-expanded", "false"); } }
  function copyText(t) {
    var fb = function () { var x = document.createElement("textarea"); x.value = t; x.style.cssText = "position:fixed;opacity:0"; document.body.appendChild(x); x.select(); try { document.execCommand("copy"); } catch (e) {} x.remove(); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).catch(fb); else fb();
  }
  function deleteMsg(mid) {
    var c = conv(S.active); if (!c) return; var a = msgsOf(c.id);
    for (var i = a.length - 1; i >= 0; i--) if (a[i].mid === mid) { quiet(dbDel("messages", msgKey(c.id, a[i]))); a.splice(i, 1); break; }
    closeTapback(); renderFeed(); renderList();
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
    if (S.prof && (!ready || ready.name !== myName())) { try { link.send({ cmd: "set_name", name: myName() }).catch(function () {}); } catch (e) {} }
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
  async function migrateLegacy() {
    if ((await dbAll("conversations")).length || (await dbGet("profile", "me"))) return;
    var old = lget("bnc_convs", []);
    if (!Array.isArray(old)) return;
    for (var i = 0; i < old.length; i++) {
      var c = old[i]; if (!(c && c.id && c.name && c.code)) continue;
      await dbPut("conversations", c);
      var ms = lget("bnc_m_" + c.id, []);
      if (Array.isArray(ms)) for (var j = 0; j < ms.length; j++) if (ms[j] && ms[j].mid && ms[j].text != null) { var r = {}; for (var k in ms[j]) r[k] = ms[j][k]; r.cid = c.id; r.k = msgKey(c.id, r); await dbPut("messages", r); }
    }
  }
  async function loadState() {
    S.prof = (await dbGet("profile", "me")) || null;
    S.convs = (await dbAll("conversations")).filter(function (c) { return c && c.id && c.name && c.code; });
    S.msgs = {}; S.contacts = {};
    (await dbAll("messages")).forEach(function (r) { var cid = r.cid; delete r.cid; delete r.k; (S.msgs[cid] = S.msgs[cid] || []).push(r); });
    Object.keys(S.msgs).forEach(function (id) { S.msgs[id].sort(function (x, y) { return x.ts - y.ts; }); });
    (await dbAll("contacts")).forEach(function (c) { if (c && c.uh) S.contacts[c.uh] = c; });
    var legacy = S.convs.filter(function (c) { return c.def || c.code === BNRelay.DEFAULT; });   /* no public room: private people and groups only */
    if (legacy.length) {
      S.convs = S.convs.filter(function (c) { return !(c.def || c.code === BNRelay.DEFAULT); });
      legacy.forEach(function (c) { quiet(dbDel("conversations", c.id)); quiet(dbDelMsgs(c.id)); delete S.msgs[c.id]; });
    }
    try { localStorage.removeItem("bnc_room"); } catch (e) {}
    if (hasCrypto()) await ensureIdentity();
    if (S.prof) {
      S.sound = S.prof.soundOn !== false; S.disc = S.prof.discoverable !== false;
      if (S.ident && S.prof.tag !== S.ident.tag) { S.prof.tag = S.ident.tag; S.prof.uniqueHandle = S.prof.handle + "#" + S.ident.tag; saveProfile(); }
      if (S.prof.sid !== BNRelay.sid()) BNRelay.setSid(S.prof.sid);
    }
  }
  async function enterApp() {
    if (S.prof && !S.prof.book) { var mb = lget("bnc_book", null); if (mb && mb.book && typeof mb.book === "object") { S.prof.book = mb.book; S.prof.blocked = mb.blocked && typeof mb.blocked === "object" ? mb.blocked : {}; } }
    hideOnboarding(); renderList(); paintHardware(); renderHead(); renderFeed();
    if (isDesktop() && S.convs.length) { S.active = sorted()[0].id; renderHead(); renderFeed(); renderList(); if (viewing(S.active)) markRead(S.active); }
    if (hasCrypto()) {
      BNRelay.start(function () { renderHead(); paintComposer(); });
      await Promise.all(S.convs.map(trackConv));
      trackInbox();
      if (S.acct) await Promise.race([publishDir(), wait(4000)]);       /* retries continue in the background if it takes longer */
    }
    if (S.pendingJoin) { var j = S.pendingJoin; S.pendingJoin = ""; createFromTo(j); }
  }

  function netUp() { return navigator.onLine !== false; }
  /* ---------------- accounts: Username + Password, zero-knowledge encrypted vault (/comms/auth/*) ---------------- */
  /* The password never leaves this device. PBKDF2-SHA-256 (150,000) derives two independent keys: an auth string the server re-hashes, and an AES-GCM vault key that stays here. */
  var ACC = { applying: false, busy: false, again: false, timer: 0, last: 0, dirty: false, pushed: 0, state: "off" };
  var USER_RE = /^[a-z0-9_.-]{2,20}$/, VAULT_PLAIN_MAX = 1400000, VAULT_PER_CONV = 300;
  function hex(u8) { var t = ""; for (var i = 0; i < u8.length; i++) t += (u8[i] < 16 ? "0" : "") + u8[i].toString(16); return t; }
  function normUser(v) { return String(v || "").trim().toLowerCase(); }
  async function deriveAcct(user, pass) {
    var base = await crypto.subtle.importKey("raw", te.encode(pass), "PBKDF2", false, ["deriveBits"]);
    function bits(tag) { return crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: te.encode(tag + user), iterations: PBKDF_ITER }, base, 256); }
    var a = new Uint8Array(await bits("BN-COMMS-AUTH-V1|")), v = new Uint8Array(await bits("BN-COMMS-VAULT-V1|"));
    var vk = await crypto.subtle.importKey("raw", v, { name: "AES-GCM" }, false, ["encrypt", "decrypt"]);
    return { auth: hex(a), vk: vk, vraw: b64(v) };
  }
  async function saveAcct() {
    var A = S.acct; if (!A) return;
    var rec = { user: A.user, auth: A.auth, token: A.token || "", at: A.at || 0, fb: 0 };
    if (DB.db && A.vk) { try { rec.vkey = A.vk; await dbPut("profile", rec, "acct"); A.keyMode = "cryptokey"; return; } catch (e) { delete rec.vkey; } }
    rec.vraw = A.vraw || ""; rec.fb = 1; A.keyMode = "raw"; await dbPut("profile", rec, "acct");
  }
  async function loadAcct() {
    var r = await dbGet("profile", "acct");
    if (!(r && r.user && r.auth)) { S.acct = null; return; }
    var vk = r.vkey && typeof CryptoKey !== "undefined" && r.vkey instanceof CryptoKey ? r.vkey : null;
    if (!vk && r.vraw) { try { vk = await crypto.subtle.importKey("raw", unb64(r.vraw), { name: "AES-GCM" }, false, ["encrypt", "decrypt"]); } catch (e) { vk = null; } }
    if (!vk) { S.acct = null; return; }
    S.acct = { user: r.user, auth: r.auth, vk: vk, vraw: r.vraw || "", token: r.token || "", at: r.at || 0, keyMode: r.vkey ? "cryptokey" : "raw" };
  }
  function vaultSnapshot() {
    var snap = snapshot(), by = {};
    snap.messages.forEach(function (m) { (by[m.cid] = by[m.cid] || []).push(m); });
    var keep = [];
    Object.keys(by).forEach(function (c) { by[c].sort(function (x, y) { return (x.ts || 0) - (y.ts || 0); }); keep = keep.concat(by[c].slice(-VAULT_PER_CONV)); });
    keep.sort(function (x, y) { return (y.ts || 0) - (x.ts || 0); });
    snap.messages = keep; var txt = JSON.stringify(snap);
    while (txt.length > VAULT_PLAIN_MAX && snap.messages.length) { snap.messages = snap.messages.slice(0, Math.floor(snap.messages.length * 0.8)); txt = JSON.stringify(snap); }
    return txt;
  }
  async function sealVault(vk) {
    var iv = crypto.getRandomValues(new Uint8Array(12));
    var ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv }, vk, te.encode(vaultSnapshot())));
    return { vault_iv: b64(iv), vault_ct: b64(ct) };
  }
  async function openVault(vk, iv, ct) {
    var plain;
    try { plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(iv) }, vk, unb64(ct)); } catch (e) { throw new Error("vault"); }
    var snap = JSON.parse(td.decode(plain));
    if (!snap || snap.v !== 1 || !snap.profile || !snap.profile.handle || !snap.identity || !snap.identity.jwk || !Array.isArray(snap.conversations) || !Array.isArray(snap.messages)) throw new Error("vault");
    return snap;
  }
  async function api(method, path, body, token) {
    var h = { "Content-Type": "application/json" }; if (token) h.Authorization = "Bearer " + token;
    var r = await fetch(path, { method: method, headers: h, body: body ? JSON.stringify(body) : undefined, cache: "no-store", credentials: "same-origin" });
    var j = {}; try { j = await r.json(); } catch (e) {}
    return { status: r.status, body: j || {} };
  }
  function markDirty() {
    if (!S.acct || ACC.applying) return;
    ACC.dirty = true; paintAcctLine();
    clearTimeout(ACC.timer);
    var wait = Math.max(2000, ACC.last + 5000 - Date.now());
    ACC.timer = setTimeout(pushVault, wait);
  }
  async function reauth() {
    var A = S.acct; if (!A) return false;
    var r = await api("POST", "/comms/auth/login", { username: A.user, auth_hash: A.auth });
    if (r.status === 200 && r.body.token) { A.token = r.body.token; A.at = Date.now(); await saveAcct(); return true; }
    if (r.status === 401) {   /* account is missing on the server (or the password changed elsewhere): re-create it from this device */
      var sealed = await sealVault(A.vk);
      var g = await api("POST", "/comms/auth/register", Object.assign({ username: A.user, auth_hash: A.auth, vault_iv: sealed.vault_iv, vault_ct: sealed.vault_ct }, S.prof ? dirFields(S.prof) : {}));
      if (g.status === 400) g = await api("POST", "/comms/auth/register", { username: A.user, auth_hash: A.auth, vault_iv: sealed.vault_iv, vault_ct: sealed.vault_ct });
      if (g.status === 200) DIR.ok = g.body.ready === true;
      if (g.status === 200 && g.body.token) { A.token = g.body.token; A.at = Date.now(); ACC.dirty = false; await saveAcct(); return true; }
      if (g.status === 409) { ACC.state = "relogin"; paintAcctLine(); return false; }
    }
    return false;
  }
  async function pushVault() {
    clearTimeout(ACC.timer);
    var A = S.acct; if (!A || ACC.state === "relogin") return;
    if (ACC.busy) { ACC.again = true; return; }
    if (!netUp()) { ACC.state = "wait"; paintAcctLine(); return; }
    ACC.busy = true; ACC.state = "sync"; paintAcctLine();
    try {
      var sealed = await sealVault(A.vk), r = await api("PUT", "/comms/auth/vault", sealed, A.token);
      if (r.status === 401) { if (await reauth()) r = await api("PUT", "/comms/auth/vault", sealed, A.token); }
      if (r.status === 200) { ACC.dirty = false; ACC.state = "on"; ACC.pushed = Date.now(); }
      else if (ACC.state !== "relogin") ACC.state = r.status === 429 ? "wait" : "err";
    } catch (e) { ACC.state = "wait"; }
    ACC.last = Date.now(); ACC.busy = false;
    paintAcctLine();
    if (ACC.again || (ACC.dirty && ACC.state === "wait")) { var ag = ACC.again; ACC.again = false; if (ag) ACC.timer = setTimeout(pushVault, 3000); }
  }
  function acctSetup(A) { S.acct = A; ACC.state = "on"; ACC.dirty = false; }
  function msgIn(id, t) { var m = $(id); if (m) m.textContent = t || ""; }
  function acctErr(code, fallback) {
    return code === 409 ? "That username is taken." : code === 429 ? "Too many tries. Wait a few minutes." : code === 401 ? "Incorrect username or password." : code === 413 ? "Your account data is too large to sync." : fallback;
  }
  function pwOk(p) { return typeof p === "string" && p.length >= 8 && p.length <= 128; }

  /* ---------------- first-visit: Create Account / Sign In ---------------- */
  var ONB = { av: "", tab: "new", busy: false, chk: 0 };
  function onbTab(t) {
    ONB.tab = t; $("onb_f_new").hidden = t !== "new"; $("onb_f_in").hidden = t !== "in";
    $("onb_t_new").classList.toggle("is-on", t === "new"); $("onb_t_in").classList.toggle("is-on", t === "in");
    $("onb_t_new").setAttribute("aria-pressed", String(t === "new")); $("onb_t_in").setAttribute("aria-pressed", String(t === "in"));
    $("onb_msg").textContent = "";
    if (isDesktop()) setTimeout(function () { $(t === "new" ? "onb_name" : "onb_iu").focus(); }, 30);
  }
  function showOnboarding() {
    S.onb = true; ONB.av = ""; $("cl_onb").hidden = false; $("cl_side").inert = true; $("cl_thread").inert = true;
    var legacy = ""; try { legacy = localStorage.getItem("bnc_name") || ""; } catch (e) {}
    if (legacy && !/^Guest/.test(legacy)) $("onb_name").value = normHandle(legacy);
    paintOnb(); onbTab("new");
  }
  function hideOnboarding() { S.onb = false; $("cl_onb").hidden = true; $("cl_side").inert = false; $("cl_thread").inert = false; }
  function paintOnb() {
    var h = normHandle($("onb_name").value);
    paintAv($("onb_av"), { id: "me", name: h || "?", av: ONB.av });
    if (!ONB.av) { $("onb_av").textContent = ""; $("onb_av").appendChild(el("span", "cl-avt", "Add Photo")); $("onb_av").style.background = ""; $("onb_av").style.color = ""; }
    $("onb_rm").hidden = !ONB.av;
  }
  function onbBusy(on, label, id) { ONB.busy = on; ["onb_go", "onb_in_go"].forEach(function (b) { $(b).disabled = on; }); $(id).textContent = on ? label : (id === "onb_go" ? "Create Account" : "Sign In"); }
  async function createAccount() {
    if (ONB.busy) return;
    var u = normUser($("onb_name").value), p = $("onb_pw1").value, msg = $("onb_msg");
    if (!hasCrypto() || !S.ident) { msg.textContent = "This browser cannot create a secure account."; return; }
    if (!USER_RE.test(u)) { msg.textContent = "Username: 2 to 20 letters, numbers, dots, dashes or underscores."; return; }
    if (!pwOk(p)) { msg.textContent = "Use a password with at least 8 characters."; return; }
    if (!netUp()) { msg.textContent = "You need an internet connection to create an account."; return; }
    onbBusy(true, "Creating\u2026", "onb_go"); msg.textContent = "";
    try {
      var chk = await api("GET", "/comms/auth/check?username=" + encodeURIComponent(u));
      if (chk.status === 200 && chk.body.available === false) { msg.textContent = "That username is taken."; return; }
      if (chk.status === 429) { msg.textContent = acctErr(429); return; }
      var sid = BNRelay.sid();
      var prof = { handle: u, tag: S.ident.tag, uniqueHandle: u + "#" + S.ident.tag, nickname: cleanNick($("onb_nick").value), avatarDataUrl: ONB.av || "",
                   nodeId: "!" + sid, sid: sid, discoverable: S.disc, soundOn: S.sound, createdAt: Date.now() };
      var keys = await deriveAcct(u, p), prev = S.prof; S.prof = prof;
      var sealed, df = dirFields(prof);
      try { sealed = await sealVault(keys.vk); } finally { S.prof = prev; }
      var r = await api("POST", "/comms/auth/register", Object.assign({ username: u, auth_hash: keys.auth, vault_iv: sealed.vault_iv, vault_ct: sealed.vault_ct }, df));
      if (r.status === 400 && df.inbox_code) r = await api("POST", "/comms/auth/register", { username: u, auth_hash: keys.auth, vault_iv: sealed.vault_iv, vault_ct: sealed.vault_ct, display_name: df.display_name });
      DIR.ok = r.status === 200 && r.body.ready === true;
      if (r.status !== 200 || !r.body.token) { msg.textContent = acctErr(r.status, "Could not create the account. Please try again."); return; }
      S.prof = prof; await dbPut("profile", prof, "me");
      acctSetup({ user: u, auth: keys.auth, vk: keys.vk, vraw: keys.vraw, token: r.body.token, at: Date.now() }); await saveAcct();
      $("onb_pw1").value = ""; unlock(); await enterApp();
      try { if (navigator.storage && navigator.storage.persist) navigator.storage.persist(); } catch (e) {}
    } catch (e) { console.warn(e); msg.textContent = "Could not reach the server. Check your connection and try again."; }
    finally { onbBusy(false, "", "onb_go"); }
  }
  async function signIn() {
    if (ONB.busy) return;
    var u = normUser($("onb_iu").value), p = $("onb_ip").value, msg = $("onb_msg");
    if (!hasCrypto()) { msg.textContent = "This browser cannot sign in securely."; return; }
    if (!USER_RE.test(u) || !p) { msg.textContent = "Incorrect username or password."; return; }
    if (!netUp()) { msg.textContent = "You need an internet connection to sign in."; return; }
    onbBusy(true, "Signing In\u2026", "onb_in_go"); msg.textContent = "";
    try {
      var keys = await deriveAcct(u, p);
      var r = await api("POST", "/comms/auth/login", { username: u, auth_hash: keys.auth });
      if (r.status !== 200 || !r.body.token) { msg.textContent = acctErr(r.status, "Could not sign in. Please try again."); return; }
      var snap = await openVault(keys.vk, r.body.vault_iv, r.body.vault_ct);
      S.acct = { user: u, auth: keys.auth, vk: keys.vk, vraw: keys.vraw, token: r.body.token, at: Date.now() };
      await applySnapshot(snap);
      acctSetup(S.acct); await saveAcct();
      $("onb_ip").value = "";
      try { if (navigator.storage && navigator.storage.persist) navigator.storage.persist(); } catch (e) {}
    } catch (e) { console.warn(e); S.acct = null; ACC.applying = false; msg.textContent = e && e.message === "vault" ? "This account could not be opened on this device." : "Could not reach the server. Check your connection and try again."; }
    finally { onbBusy(false, "", "onb_in_go"); }
  }
  var uchkT = 0;
  function uhint() {
    var u = normUser($("onb_name").value), h = $("onb_uhint"); clearTimeout(uchkT); h.textContent = "";
    if (!u) return;
    if (!USER_RE.test(u)) { h.textContent = u.length < 2 ? "" : "Letters, numbers, dots, dashes and underscores only."; return; }
    if (!netUp()) return;
    var n = ++ONB.chk;
    uchkT = setTimeout(async function () {
      try { var r = await api("GET", "/comms/auth/check?username=" + encodeURIComponent(u)); if (n === ONB.chk && r.status === 200) h.textContent = r.body.available ? "Username is available." : "That username is taken."; } catch (e) {}
    }, 450);
  }

  /* ---------------- settings: account ---------------- */
  function paintAcctLine() {
    var st = $("cl_acct_s"); if (!st) return;
    var A = S.acct;
    st.textContent = A ? (ACC.state === "relogin" ? "Sign in again to resume sync" : "Encrypted Sync On \u00b7 " + A.user) : "Local Only";
    st.setAttribute("data-s", A ? ACC.state : "local");
    var n = $("cl_acct_n");
    n.textContent = A ? (ACC.state === "wait" ? "Waiting for a connection. Changes sync automatically." : ACC.state === "sync" ? "Syncing\u2026" : ACC.state === "err" ? "Sync paused. It will try again." : ACC.state === "relogin" ? "Your password was changed on another device. Sign out, then sign in with the new one." : ACC.dirty ? "Changes sync in a moment." : "Everything is encrypted before it leaves this device.")
      : "Your account is only on this device. Set a password to sign in anywhere with your username.";
  }
  function paintAcctSettings() {
    var A = S.acct; paintAcctLine();
    $("cl_acct_setf").hidden = !!A || !S.prof; $("cl_acct_chg").hidden = !A; $("cl_acct_out").hidden = !A;
    if (A) $("cl_acct_pwf").hidden = $("cl_acct_pwf").hidden; else $("cl_acct_pwf").hidden = true;
    if (!A && S.prof) $("cl_acct_set").textContent = "Set Sign-In Password";
    $("cl_acct_out").textContent = ACC.confirmOut ? "Tap Again to Sign Out" : "Sign Out";
  }
  async function setPassword() {
    var m = "cl_acct_m", p = $("cl_acct_np").value, P = S.prof;
    if (!P || S.acct || ACC.busy) return;
    var u = normUser(P.handle);
    if (!USER_RE.test(u)) { msgIn(m, "Change your name first: 2 to 20 letters, numbers, dots, dashes or underscores."); return; }
    if (!pwOk(p)) { msgIn(m, "Use a password with at least 8 characters."); return; }
    if (!netUp()) { msgIn(m, "You need an internet connection."); return; }
    $("cl_acct_set").disabled = true; msgIn(m, "Setting up\u2026");
    try {
      var keys = await deriveAcct(u, p), sealed = await sealVault(keys.vk);
      var r = await api("POST", "/comms/auth/register", Object.assign({ username: u, auth_hash: keys.auth, vault_iv: sealed.vault_iv, vault_ct: sealed.vault_ct }, dirFields(S.prof)));
      if (r.status === 400) r = await api("POST", "/comms/auth/register", { username: u, auth_hash: keys.auth, vault_iv: sealed.vault_iv, vault_ct: sealed.vault_ct, display_name: myName() });
      if (r.status !== 200 || !r.body.token) { msgIn(m, r.status === 409 ? "That username is taken. Change your name above, then try again." : acctErr(r.status, "Could not set the password. Please try again.")); return; }
      acctSetup({ user: u, auth: keys.auth, vk: keys.vk, vraw: keys.vraw, token: r.body.token, at: Date.now() }); await saveAcct();
      $("cl_acct_np").value = ""; msgIn(m, "Encrypted sync is on. Sign in anywhere with " + u + "."); paintAcctSettings(); publishDir();
    } catch (e) { console.warn(e); msgIn(m, "Could not reach the server. Try again."); }
    finally { $("cl_acct_set").disabled = false; }
  }
  async function changePassword() {
    var A = S.acct, m = "cl_acct_m", op = $("cl_acct_op").value, np = $("cl_acct_np2").value;
    if (!A || ACC.busy) return;
    if (!op) { msgIn(m, "Enter your current password."); return; }
    if (!pwOk(np)) { msgIn(m, "Use a new password with at least 8 characters."); return; }
    if (!netUp()) { msgIn(m, "You need an internet connection."); return; }
    $("cl_acct_pgo").disabled = true; msgIn(m, "Changing\u2026"); ACC.busy = true;
    try {
      var oldK = await deriveAcct(A.user, op), newK = await deriveAcct(A.user, np), sealed = await sealVault(newK.vk);
      var r = await api("POST", "/comms/auth/password", { old_auth_hash: oldK.auth, new_auth_hash: newK.auth, vault_iv: sealed.vault_iv, vault_ct: sealed.vault_ct }, A.token);
      if (r.status === 401 && A.token) { ACC.busy = false; if (await reauth()) { ACC.busy = true; r = await api("POST", "/comms/auth/password", { old_auth_hash: oldK.auth, new_auth_hash: newK.auth, vault_iv: sealed.vault_iv, vault_ct: sealed.vault_ct }, A.token); } }
      if (r.status !== 200 || !r.body.token) { msgIn(m, r.status === 401 ? "Your current password is not right." : acctErr(r.status, "Could not change the password. Please try again.")); return; }
      A.auth = newK.auth; A.vk = newK.vk; A.vraw = newK.vraw; A.token = r.body.token; A.at = Date.now(); ACC.state = "on"; ACC.dirty = false; await saveAcct();
      $("cl_acct_op").value = ""; $("cl_acct_np2").value = ""; $("cl_acct_pwf").hidden = true; msgIn(m, "Password changed."); paintAcctSettings();
    } catch (e) { console.warn(e); msgIn(m, "Could not reach the server. Try again."); }
    finally { ACC.busy = false; $("cl_acct_pgo").disabled = false; }
  }
  async function signOut() {
    if (!S.acct) return;
    if (!ACC.confirmOut) { ACC.confirmOut = true; paintAcctSettings(); msgIn("cl_acct_m", "Your encrypted account stays safe on the server. Sign in again with your username and password."); return; }
    msgIn("cl_acct_m", "Signing out\u2026"); $("cl_acct_out").disabled = true;
    if (ACC.dirty && netUp()) { try { ACC.busy = false; await pushVault(); } catch (e) {} }
    if (ACC.dirty && !ACC.forceOut) { ACC.forceOut = true; $("cl_acct_out").disabled = false; msgIn("cl_acct_m", "Some changes have not synced yet. Tap again to sign out anyway."); return; }
    try { Object.keys(S.rooms).forEach(function (id) { try { BNRelay.untrack(S.rooms[id]); } catch (e) {} }); } catch (e) {}
    ACC.applying = true; S.acct = null;
    try { await Promise.all(STORES.map(dbClear)); } catch (e) { console.warn(e); }
    try { Object.keys(localStorage).forEach(function (k) { if (/^bnc_/.test(k)) localStorage.removeItem(k); }); } catch (e) {}
    location.reload();
  }

  async function pickPhoto(file, apply, msgEl) {
    if (!file) return;
    var d = "";
    try { d = await processPhoto(file); if (msgEl) msgEl.textContent = ""; }
    catch (e) { d = ""; }
    if (d) apply(d);
    else if (msgEl) msgEl.textContent = "That photo could not be opened. Try a different one.";
  }

  /* ---------------- backup: save / restore ---------------- */
  var BK = { mode: "", file: null, where: "set" };
  function bkMsg(t) { var m = BK.where === "onb" ? $("onb_msg") : $("cl_bk_msg"); m.textContent = t || ""; }
  function bkReset() { BK.mode = ""; BK.file = null; $("cl_bk_panel").hidden = true; $("cl_bk_pw").value = ""; $("cl_bk_msg").textContent = ""; }
  function bkOpen(where, mode) {
    BK.where = where; BK.mode = mode; bkMsg("");
    if (where === "onb") { $("onb_panel").hidden = false; $("onb_pw").value = ""; setTimeout(function () { $("onb_pw").focus(); }, 30); return; }
    $("cl_bk_panel").hidden = false; $("cl_bk_pw").value = "";
    $("cl_bk_lbl").textContent = mode === "save" ? "Pick a passcode to lock your backup" : "Enter your backup passcode";
    $("cl_bk_go").textContent = mode === "save" ? "Save" : "Restore";
    setTimeout(function () { $("cl_bk_pw").focus(); }, 30);
  }
  async function bkGo(where) {
    var pw = $(where === "onb" ? "onb_pw" : "cl_bk_pw").value; BK.where = where;
    if (!pw || pw.length < 6) { bkMsg("Use at least 6 characters."); return; }
    if (!hasCrypto()) { bkMsg("This browser cannot make a secure backup."); return; }
    try {
      if (BK.mode === "save") {
        bkMsg("Locking your backup\u2026");
        download("blackout-backup-" + today() + ".blackout", await sealBackup(pw));
        $("cl_bk_panel").hidden = true; $("cl_bk_pw").value = "";
        bkMsg("Backup saved. Keep the file somewhere safe, and remember your passcode.");
      } else {
        if (!BK.file) { bkMsg("Choose a backup file first."); return; }
        bkMsg("Restoring\u2026");
        var snap = await openBackup(await BK.file.text(), pw);
        await applySnapshot(snap);
        BK.file = null; $("onb_panel").hidden = true; $("onb_pw").value = ""; $("onb_msg").textContent = "";
        bkMsg(""); $("cl_bk_msg").textContent = "Restored.";
      }
    } catch (e) {
      console.warn(e); ACC.applying = false;
      bkMsg(e && e.message === "pass" ? "That passcode did not work. Try again." : e && e.message === "file" ? "That file is not a BLACKOUT.NETWORK backup." : "Something went wrong. Please try again.");
    }
  }
  function bind() {
    $("cl_set").addEventListener("click", function () { openSheet("set"); });
    $("cl_banner_go").addEventListener("click", function () { openSheet("set"); });
    $("cl_set_done").addEventListener("click", closeSheet);
    $("cl_info_done").addEventListener("click", closeSheet);
    var infoBtn = $("cl_info"); if (infoBtn) infoBtn.addEventListener("click", function () { if (conv(S.active)) openCard({ cid: S.active }); });
    ["cl_sheet_set", "cl_sheet_info"].forEach(function (id) { $(id).addEventListener("click", function (e) { if (e.target === $(id)) closeSheet(); }); });
    document.addEventListener("keydown", function (e) {
      if (e.key !== "Escape") return;
      var bm = document.getElementById("bn-menu");
      if (bm && bm.classList.contains("bn-open")) { var bx = bm.querySelector(".bn-close"); if (bx) { e.preventDefault(); bx.click(); return; } }
      if (!$("cl_lb").hidden) closeLightbox(); else if (!$("cl_cm").hidden) closeCm(); else if (!$("cl_plm").hidden) closePlm(); else if (!$("cl_tbw").hidden) closeTapback(); else if (S.sheet) closeSheet(); else if (S.compose) cancelNew();
      else if (window.BNMap && window.BNMap.isOpen()) window.BNMap.close();
    });
    $("cl_new").addEventListener("click", newMessage);
    $("cl_q").addEventListener("input", function () { S.q = this.value; renderList(); schedPeople(); });
    $("cl_qx").addEventListener("click", function () { clearSearch(); $("cl_q").focus(); });
    $("cl_list").addEventListener("click", function (e) { var b = e.target.closest && e.target.closest("[data-user]"); if (b) openPerson(b.getAttribute("data-user")); });
    var LP = { t: 0, at: 0 }, SWG = null;
    function pick(e) {
      var sw = e.target.closest && e.target.closest("[data-sw]");
      if (sw) {
        var li = sw.closest(".cl-li"), cid = li && li.getAttribute("data-cid"), act = sw.getAttribute("data-sw");
        if (act === "del" && S.swDel !== cid) { S.swDel = cid; sw.textContent = "Confirm"; return; }
        convAct(cid, act); return;
      }
      var b = e.target.closest && e.target.closest("[data-id]"); if (!b) return;
      if (Date.now() - LP.at < 700 || Date.now() - (S.swAt || 0) < 400) return;
      if (S.swOpen) { closeSwipe(); return; }
      select(b.getAttribute("data-id"), true);
    }
    $("cl_list").addEventListener("click", pick); $("cl_pins").addEventListener("click", pick);
    /* right-click (desktop) / long-press (touch) on a conversation = Pin, Hide Alerts, Unread, Info, Delete */
    ["cl_list", "cl_pins"].forEach(function (id) {
      var box = $(id);
      box.addEventListener("contextmenu", function (e) { var b = e.target.closest("[data-id]"); if (!b) return; e.preventDefault(); openCm(b.getAttribute("data-id"), e.clientX, e.clientY); });
      box.addEventListener("pointerdown", function (e) {
        var b = e.target.closest("[data-id]"); clearTimeout(LP.t); if (!b || e.pointerType === "mouse" || e.target.closest("[data-sw]")) return;
        var x = e.clientX, y = e.clientY; LP.x = x; LP.y = y;
        LP.t = setTimeout(function () { LP.at = Date.now(); if (navigator.vibrate) try { navigator.vibrate(8); } catch (z) {} openCm(b.getAttribute("data-id"), x, y); }, 480);
        if (id === "cl_list" && b.classList.contains("cl-row")) SWG = { id: e.pointerId, x: x, y: y, li: b.parentNode, row: b, mode: "", base: b.parentNode.classList.contains("sw-r") ? -148 : b.parentNode.classList.contains("sw-l") ? 148 : 0, dx: 0 };
      });
      box.addEventListener("pointermove", function (e) {
        if (Math.abs(e.clientX - (LP.x || 0)) > 8 || Math.abs(e.clientY - (LP.y || 0)) > 8) clearTimeout(LP.t);
        var g = SWG; if (!g || e.pointerId !== g.id) return;
        var dx = e.clientX - g.x, dy = e.clientY - g.y;
        if (!g.mode) { if (Math.abs(dx) < 10 && Math.abs(dy) < 10) return; if (Math.abs(dx) > Math.abs(dy) * 1.3) { g.mode = "sw"; try { box.setPointerCapture(e.pointerId); } catch (z) {} g.li.classList.add("is-swg"); } else { SWG = null; return; } }
        g.dx = Math.max(-170, Math.min(170, g.base + dx)); g.row.style.transform = "translateX(" + g.dx.toFixed(1) + "px)"; if (e.cancelable) e.preventDefault();
      });
      function swEnd(e) {
        clearTimeout(LP.t); var g = SWG; if (!g || (e && e.pointerId !== g.id)) return; SWG = null;
        if (g.mode !== "sw") return;
        S.swAt = Date.now(); g.li.classList.remove("is-swg"); g.row.style.transform = "";
        var cid = g.li.getAttribute("data-cid");
        [].forEach.call(document.querySelectorAll("#cl_list .cl-li.sw-l, #cl_list .cl-li.sw-r"), function (li) { if (li !== g.li) li.classList.remove("sw-l", "sw-r"); });
        g.li.classList.remove("sw-l", "sw-r"); S.swDel = "";
        if (g.dx < -60) { g.li.classList.add("sw-r"); S.swOpen = { cid: cid, side: "r" }; } else if (g.dx > 60) { g.li.classList.add("sw-l"); S.swOpen = { cid: cid, side: "l" }; } else S.swOpen = null;
      }
      box.addEventListener("pointerup", swEnd); box.addEventListener("pointercancel", swEnd);
    });
    app.appendChild($("cl_cm"));
    $("cl_cm").addEventListener("click", function (e) {
      var b = e.target.closest("[data-cm]"); if (!b) return; var act = b.getAttribute("data-cm"), cid = CM.cid;
      if (act === "del" && !CM.del) { CM.del = true; paintCm(); var d = $("cl_cm").querySelector('[data-cm="del"]'); if (d) d.focus({ preventScroll: true }); return; }
      closeCm(); convAct(cid, act);
    });
    document.addEventListener("pointerdown", function (e) {
      if (!$("cl_cm").hidden && !e.target.closest("#cl_cm") && Date.now() - (CM.at || 0) > 250) closeCm();
      if (!$("cl_plm").hidden && !e.target.closest("#cl_plm") && !e.target.closest("#cl_photo")) closePlm();
      if (S.swOpen && !e.target.closest("#cl_list .sw-l, #cl_list .sw-r")) { closeSwipe(); S.swAt = Date.now(); }
    }, true);
    $("cl_back").addEventListener("click", showList); $("cl_to_back").addEventListener("click", cancelNew);
    $("cl_tc").addEventListener("click", function () { var c = conv(S.active); if (c) openCard({ cid: c.id }); });
    $("cl_contacts").addEventListener("click", function () { openContacts(""); });
    $("cl_to_add").addEventListener("click", function () { openContacts("pick"); });
    $("cl_chips").addEventListener("click", function (e) { var b = e.target.closest("[data-ci]"); if (!b) return; S.chips.splice(+b.getAttribute("data-ci"), 1); paintChips(); $("cl_to").focus(); });
    $("cl_tow").addEventListener("click", function (e) { if (e.target === this) $("cl_to").focus(); });
    $("cl_to_x").addEventListener("click", cancelNew);
    $("cl_to_go").addEventListener("click", function () { createFromTo(toValue()).then(function (c) { if (!c) $("cl_to").focus(); }); });
    $("cl_to").addEventListener("input", onToInput);
    $("cl_to").addEventListener("keydown", function (e) {
      var sg = $("cl_sug"), items = sg ? sg.querySelectorAll("[data-user]") : [];
      if (!sg.hidden && items.length && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
        e.preventDefault(); SUG.sel = (SUG.sel + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length; markSug(); return;
      }
      if (e.key === "Escape" && !sg.hidden) { e.preventDefault(); e.stopPropagation(); hideSug(); return; }
      if (e.key === "Backspace" && !this.value && S.chips.length) { e.preventDefault(); S.chips.pop(); paintChips(); return; }
      if (e.key === "Enter") {
        e.preventDefault();
        if (!sg.hidden && SUG.sel >= 0 && items[SUG.sel]) { pickSug(items[SUG.sel].getAttribute("data-user")); return; }
        $("cl_to_go").click();
      }
    });
    $("cl_sug").addEventListener("mousedown", function (e) { e.preventDefault(); });   /* keep focus (and the on-screen keyboard) in To: */
    $("cl_sug").addEventListener("click", function (e) { var b = e.target.closest && e.target.closest("[data-user]"); if (b) pickSug(b.getAttribute("data-user")); });
    var inp = $("cl_in");
    /* auto-growing pill: one line, then up to about five lines with a softer radius */
    function grow() { inp.style.height = "auto"; var h = Math.min(inp.scrollHeight + 2, 128); inp.style.height = h + "px"; inp.classList.toggle("is-multi", h > 44); }
    var TOUCH = !!(window.matchMedia && window.matchMedia("(hover: none) and (pointer: coarse)").matches);
    if (TOUCH) inp.setAttribute("enterkeyhint", "enter");
    inp.addEventListener("input", function () { grow(); paintComposer(); typingPing(); });
    /* Enter sends on a keyboard (Shift+Enter = new line); on touch screens Enter is a new line and the Send pill sends */
    inp.addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.shiftKey && !e.isComposing && !TOUCH) { e.preventDefault(); $("cl_comp").requestSubmit ? $("cl_comp").requestSubmit() : $("cl_send").click(); } });
    $("cl_comp").addEventListener("submit", function (e) {
      e.preventDefault();
      if (S.att && !isOnline()) { paintComposer(true); return; }
      var t = inp.value; inp.value = ""; grow(); send(t); paintComposer(); inp.focus();
    });
    $("cl_photo").setAttribute("aria-haspopup", "menu"); $("cl_photo").setAttribute("aria-expanded", "false");
    $("cl_photo").addEventListener("click", function () { var p = $("cl_plm"), open = p.hidden; closeTapback(); p.hidden = !open; this.setAttribute("aria-expanded", open ? "true" : "false"); });
    $("cl_pl_photo").addEventListener("click", function () { closePlm(); if (!isOnline()) { paintComposer(true); return; } $("cl_mfile").click(); });
    $("cl_pl_map").addEventListener("click", function () { closePlm(); if (window.BNMap && window.BNMap.open) window.BNMap.open(); });
    $("cl_down").addEventListener("click", function () { var f = $("cl_feed"); if (f.scrollTo) f.scrollTo({ top: f.scrollHeight, behavior: "smooth" }); else f.scrollTop = f.scrollHeight; this.hidden = true; });
    $("cl_mfile").addEventListener("change", async function () {
      var f = this.files && this.files[0]; this.value = ""; if (!f) return;
      try { S.att = await processChatPhoto(f); } catch (e) { S.att = ""; }
      paintComposer(); inp.focus();
    });
    $("cl_att_x").addEventListener("click", function () { S.att = ""; paintComposer(); inp.focus(); });
    $("cl_rpb_x").addEventListener("click", function () { S.reply = null; paintComposer(); inp.focus(); });
    window.addEventListener("online", function () { paintComposer(); }); window.addEventListener("offline", function () { paintComposer(); });
    /* Tapback bar */
    var tbar = $("cl_tb");
    TAPS.forEach(function (t) {
      var b = el("button", "cl-tbb"); b.type = "button"; b.setAttribute("data-e", t[0]); b.setAttribute("aria-label", t[1]); b.title = t[1];
      b.appendChild(tapGlyph(t[0])); tbar.appendChild(b);
    });
    tbar.addEventListener("click", function (e) {
      var b = e.target.closest && e.target.closest("[data-e]"), c = conv(S.active); if (!b || !c || !TBK.mid) return;
      react(c.id, TBK.mid, b.getAttribute("data-e")); closeTapback();
    });
    $("cl_tb_reply").addEventListener("click", function () { if (TBK.mid) startReply(TBK.mid); });
    $("cl_tb_copy").addEventListener("click", function () { var c = conv(S.active), m = c && msgsOf(c.id).filter(function (x) { return x.mid === TBK.mid; })[0]; if (m && m.text) copyText(m.text); closeTapback(); });
    $("cl_tb_del").addEventListener("click", function () { if (!TBK.mid) return; if (!TBK.del) { TBK.del = true; this.textContent = "Tap Again to Delete"; return; } deleteMsg(TBK.mid); });
    document.addEventListener("pointerdown", function (e) { if (!$("cl_tbw").hidden && !e.target.closest("#cl_tbw") && Date.now() - TBK.at > 250) closeTapback(); }, true);
    $("cl_lb_x").addEventListener("click", closeLightbox);
    $("cl_lb").addEventListener("click", function (e) { if (e.target === $("cl_lb") || e.target.closest("#cl_lb_im")) closeLightbox(); });
    /* feed gestures: swipe left anywhere = per-message times; swipe right on a bubble = reply; double-tap = Tapback */
    var feed = $("cl_feed"), G = null, lastTap = { t: 0, mid: "" }, mediaT = 0;
    feed.addEventListener("pointerdown", function (e) {
      if (e.button > 0 || e.target.closest(".cl-q") || e.target.closest(".cl-hr")) return;
      if (!isDesktop() && e.pointerType !== "mouse" && e.clientX < 24) return;      /* left edge belongs to swipe-back */
      var li = e.target.closest(".cl-m:not(.cl-typ)");
      G = { id: e.pointerId, x: e.clientX, y: e.clientY, mode: "", li: li, type: e.pointerType, bub: e.target.closest(".cl-bub"), r: 0 };
      if (e.pointerType === "mouse") feed.classList.add("is-armed");
      else if (li && G.bub) { var g0 = G; G.lp = setTimeout(function () { if (G === g0 && !g0.mode) { g0.mode = "lp"; if (navigator.vibrate) try { navigator.vibrate(8); } catch (z) {} openTapback(li); } }, 430); }
    });
    feed.addEventListener("contextmenu", function (e) { var b = e.target.closest(".cl-bub"); if (!b || b.closest(".cl-typ")) return; e.preventDefault(); if (!$("cl_tbw").hidden && TBK.mid === (b.closest(".cl-m") || {}).getAttribute("data-mid")) return; openTapback(b.closest(".cl-m")); });
    feed.addEventListener("pointermove", function (e) {
      if (!G || e.pointerId !== G.id) return;
      var dx = e.clientX - G.x, dy = e.clientY - G.y;
      if (G.mode === "lp") return;
      if (!G.mode) {
        if (Math.abs(dx) < 8 && Math.abs(dy) < 8) return;
        clearTimeout(G.lp);
        if (Math.abs(dx) > Math.abs(dy) * 1.2) {
          G.mode = dx < 0 ? "time" : (G.li && G.bub ? "reply" : "none");
          try { feed.setPointerCapture(e.pointerId); } catch (x) {}
          if (G.mode === "time") feed.classList.add("is-drag");
          if (G.li && G.mode === "reply") G.li.classList.add("is-rpd");
        } else { G.mode = "scroll"; return; }
      }
      if (G.mode === "time") { feed.style.setProperty("--sx", Math.max(-64, Math.min(0, dx * 0.75)).toFixed(1) + "px"); if (e.cancelable) e.preventDefault(); }
      else if (G.mode === "reply") { G.r = Math.max(0, Math.min(76, dx * 0.6)); G.li.style.transform = "translateX(" + G.r.toFixed(1) + "px)"; G.li.classList.toggle("is-rp", G.r >= 46); if (e.cancelable) e.preventDefault(); }
    });
    function endG(e) {
      if (!G || (e && e.pointerId !== G.id)) return;
      var g = G; G = null; feed.classList.remove("is-armed"); clearTimeout(g.lp);
      if (g.mode === "time") { feed.classList.remove("is-drag"); feed.style.setProperty("--sx", "0px"); }
      else if (g.mode === "reply") { g.li.classList.remove("is-rpd"); g.li.style.transform = ""; g.li.classList.remove("is-rp"); if (g.r >= 46) startReply(g.li.getAttribute("data-mid")); }
      else if (!g.mode && e && e.type === "pointerup" && g.bub && g.li && g.type !== "mouse") {
        var mid = g.li.getAttribute("data-mid"), now = Date.now();
        if (lastTap.mid === mid && now - lastTap.t < 330) { lastTap = { t: 0, mid: "" }; clearTimeout(mediaT); openTapback(g.li); }
        else lastTap = { t: now, mid: mid };
      }
      if (g.li) g.li.classList.remove("is-rpd");
    }
    feed.addEventListener("pointerup", endG); feed.addEventListener("pointercancel", endG);
    feed.addEventListener("dblclick", function (e) {
      var b = e.target.closest(".cl-bub"); if (!b) return;
      e.preventDefault(); clearTimeout(mediaT); try { window.getSelection().removeAllRanges(); } catch (x) {}
      openTapback(b.closest(".cl-m"));
    });
    feed.addEventListener("click", function (e) {
      var hr = e.target.closest(".cl-hr"); if (hr) { openTapback(hr.closest(".cl-m")); return; }
      var q = e.target.closest(".cl-q"); if (q) { gotoMsg(q.getAttribute("data-goto")); return; }
      var md = e.target.closest(".cl-media"); if (!md) return;
      var src = (md.querySelector("img") || {}).src; if (!src) return;
      clearTimeout(mediaT); mediaT = setTimeout(function () { if ($("cl_tbw").hidden) openLightbox(src); }, 300);
    });
    feed.addEventListener("keydown", function (e) { var md = e.target.closest && e.target.closest(".cl-media"); if (md && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); openLightbox(md.querySelector("img").src); } });
    feed.addEventListener("scroll", function () { closeTapback(); if (feed.scrollHeight - feed.scrollTop - feed.clientHeight < 60) $("cl_down").hidden = true; }, { passive: true });
    /* frosted header + composer float over the thread: the feed pads itself by their live heights so messages scroll underneath */
    var thr = $("cl_thread");
    function syncChrome() { thr.style.setProperty("--th", $("cl_top").offsetHeight + "px"); thr.style.setProperty("--cb", ($("cl_comp").hidden ? 0 : $("cl_comp").offsetHeight) + "px"); }
    if (window.ResizeObserver) { var ro = new ResizeObserver(function () { var end = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 90; syncChrome(); if (end) feed.scrollTop = feed.scrollHeight; }); ro.observe($("cl_top")); ro.observe($("cl_comp")); }
    syncChrome(); window.addEventListener("resize", syncChrome);
    /* iPhone: drag from the left edge of a thread back to the Messages list */
    var EG = null, side = $("cl_side");
    thr.addEventListener("pointerdown", function (e) { if (isDesktop() || e.pointerType === "mouse" || app.getAttribute("data-pane") !== "thread" || e.clientX > 24 || S.sheet) return; EG = { id: e.pointerId, x: e.clientX, y: e.clientY, on: false, dx: 0 }; }, true);
    thr.addEventListener("pointermove", function (e) {
      if (!EG || e.pointerId !== EG.id) return; var dx = e.clientX - EG.x, dy = e.clientY - EG.y;
      if (!EG.on) { if (dx > 10 && dx > Math.abs(dy) * 1.2) { EG.on = true; try { thr.setPointerCapture(e.pointerId); } catch (z) {} app.classList.add("is-edge"); } else if (Math.abs(dy) > 12 || dx < -6) { EG = null; return; } else return; }
      var w = thr.offsetWidth || 1; EG.dx = Math.max(0, Math.min(w, dx));
      thr.style.transform = "translateX(" + EG.dx.toFixed(1) + "px)"; side.style.transform = "translateX(" + (-28 + 28 * EG.dx / w).toFixed(2) + "%)";
      if (e.cancelable) e.preventDefault();
    }, true);
    function edgeEnd(e) {
      if (!EG || (e && e.pointerId !== EG.id)) return; var g = EG; EG = null; if (!g.on) return;
      app.classList.remove("is-edge"); thr.style.transform = ""; side.style.transform = "";
      if (g.dx > (thr.offsetWidth || 1) * 0.33) { if (S.compose) cancelNew(); else showList(); }
    }
    thr.addEventListener("pointerup", edgeEnd, true); thr.addEventListener("pointercancel", edgeEnd, true);
    $("cl_prof_save").addEventListener("click", async function () {
      var P = S.prof; if (!P) return;
      var h = normHandle($("cl_name_in").value), msg = $("cl_prof_msg");
      if (!h) { msg.textContent = "Type a name first."; return; }
      P.handle = h; P.uniqueHandle = h + "#" + P.tag; P.nickname = cleanNick($("cl_nick_in").value); saveProfile(); DIR.ok = false; publishDir();
      if (S.link) { try { await S.link.send({ cmd: "set_name", name: myName() }); } catch (e) {} }
      paintProfile(); paintSettings(); msg.textContent = "Saved";
    });
    $("cl_uid_copy").addEventListener("click", function () { if (S.prof) copy(S.prof.uniqueHandle, this, "Copy"); });
    function choosePhoto() { $("cl_pfile").click(); }
    $("cl_pav").addEventListener("click", choosePhoto); $("cl_pphoto").addEventListener("click", choosePhoto);
    $("cl_pfile").addEventListener("change", function () {
      var f = this.files && this.files[0]; this.value = "";
      pickPhoto(f, function (d) { S.prof.avatarDataUrl = d; saveProfile(); paintProfile(); $("cl_prof_msg").textContent = "Photo saved"; }, $("cl_prof_msg"));
    });
    $("cl_pphoto_rm").addEventListener("click", function () { S.prof.avatarDataUrl = ""; saveProfile(); paintProfile(); $("cl_prof_msg").textContent = "Photo removed"; });
    $("cl_bk_save").addEventListener("click", function () { bkOpen("set", "save"); });
    $("cl_bk_restore").addEventListener("click", function () { BK.where = "set"; BK.mode = "restore"; $("bk_file").click(); });
    $("cl_bk_go").addEventListener("click", function () { bkGo("set"); });
    $("cl_bk_cancel").addEventListener("click", bkReset);
    $("cl_bk_pw").addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); bkGo("set"); } });
    $("bk_file").addEventListener("change", function () {
      var f = this.files && this.files[0]; this.value = ""; if (!f) return;
      BK.file = f; bkOpen(BK.where, "restore");
    });
    $("cl_snd").addEventListener("click", function () { S.sound = !S.sound; if (S.prof) { S.prof.soundOn = S.sound; saveProfile(); } paintSettings(); unlock(); if (S.sound) play("received"); });
    $("cl_disc").addEventListener("click", function () { S.disc = !S.disc; if (S.prof) { S.prof.discoverable = S.disc; saveProfile(); } paintSettings(); });
    /* first-visit: Create Account / Sign In */
    $("onb_name").addEventListener("input", function () { paintOnb(); uhint(); });
    $("onb_t_new").addEventListener("click", function () { onbTab("new"); }); $("onb_t_in").addEventListener("click", function () { onbTab("in"); });
    $("onb_f_new").addEventListener("submit", function (e) { e.preventDefault(); createAccount(); });
    $("onb_f_in").addEventListener("submit", function (e) { e.preventDefault(); signIn(); });
    $("onb_show").addEventListener("click", function () { var f = $("onb_pw1"), on = f.type === "password"; f.type = on ? "text" : "password"; this.textContent = on ? "Hide" : "Show"; this.setAttribute("aria-pressed", String(on)); });
    $("onb_av").addEventListener("click", function () { $("onb_file").click(); });
    $("onb_file").addEventListener("change", function () {
      var f = this.files && this.files[0]; this.value = "";
      pickPhoto(f, function (d) { ONB.av = d; paintOnb(); }, $("onb_msg"));
    });
    $("onb_rm").addEventListener("click", function () { ONB.av = ""; paintOnb(); });
    /* settings: account */
    $("cl_acct_setf").addEventListener("submit", function (e) { e.preventDefault(); setPassword(); });
    $("cl_acct_chg").addEventListener("click", function () { var f = $("cl_acct_pwf"); f.hidden = !f.hidden; msgIn("cl_acct_m", ""); if (!f.hidden) setTimeout(function () { $("cl_acct_op").focus(); }, 30); });
    $("cl_acct_pcancel").addEventListener("click", function () { $("cl_acct_pwf").hidden = true; $("cl_acct_op").value = ""; $("cl_acct_np2").value = ""; msgIn("cl_acct_m", ""); });
    $("cl_acct_pwf").addEventListener("submit", function (e) { e.preventDefault(); changePassword(); });
    $("cl_acct_out").addEventListener("click", signOut);
    window.addEventListener("online", function () { if (S.acct && (ACC.dirty || ACC.state === "wait")) pushVault(); });
    $("onb_restore").addEventListener("click", function () { BK.where = "onb"; BK.mode = "restore"; $("onb_msg").textContent = ""; $("bk_file").click(); });
    $("onb_pw_go").addEventListener("click", function () { bkGo("onb"); });
    $("onb_pw").addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); bkGo("onb"); } });
    $("onb_pw_cancel").addEventListener("click", function () { BK.file = null; $("onb_panel").hidden = true; $("onb_pw").value = ""; $("onb_msg").textContent = ""; });
    $("cl_unplug").addEventListener("click", disconnect);
    $("cl_plug").addEventListener("click", async function () {
      try { var p = await navigator.serial.requestPort(); closeSheet(); pipeline(p); }
      catch (e) { log("No device selected. Plug it in, then choose it in the list."); }
    });
    $("cl_ren_save").addEventListener("click", function () {
      var c = cardConv(), v = $("cl_ren_in").value.trim().slice(0, 40); if (!c || !v) return;
      c.name = v; saveConvs(); paintInfo(); renderHead(); renderList();
    });
    $("cl_pin").addEventListener("click", function () { var c = cardConv(); if (!c) return; c.pinned = !c.pinned; convPref(c); paintInfo(); renderList(); });
    $("cl_copy_code").addEventListener("click", function () { var c = cardConv(); if (c) copy(c.code, this, "Copy Invite Code"); });
    $("cl_copy_link").addEventListener("click", function () { var c = cardConv(); if (c) copy(inviteLink(c), this, "Copy Invite Link"); });
    $("cl_clear").addEventListener("click", function () {
      var c = cardConv(); if (!c) return;
      if (CARD.confirm !== "clear") { CARD.confirm = "clear"; paintInfo(); return; }
      S.msgs[c.id] = []; quiet(dbDelMsgs(c.id)); c.read = Date.now(); c.unr = false; saveConvs(); CARD.confirm = ""; if (S.active === c.id) renderFeed(); renderList(); paintInfo();
    });
    $("cl_del").addEventListener("click", function () {
      var c = cardConv(); if (!c || c.def) return;
      if (!S.confirmDel) { S.confirmDel = true; paintInfo(); return; }
      closeSheet(); removeConv(c);
    });
    $("cl_i_msg").addEventListener("click", function () { var u = CARD.u; if (!u) return; closeSheet(); if (isBlocked(u)) { note("Unblock @" + u + " to message them."); return; } openPerson(u); });
    $("cl_i_mute").addEventListener("click", function () { var c = cardConv(); if (!c) return; c.muted = !c.muted; convPref(c); paintInfo(); renderList(); });
    $("cl_c_edit").addEventListener("click", function () { CARD.edit = !CARD.edit; paintInfo(); if (CARD.edit) setTimeout(function () { $("cl_c_nick").focus(); }, 30); });
    $("cl_c_cancel").addEventListener("click", function () { CARD.edit = false; paintInfo(); });
    $("cl_c_save").addEventListener("click", function () {
      var u = CARD.u; if (!u) return; var nk = cleanNick($("cl_c_nick").value).slice(0, 32), nt = String($("cl_c_notes").value || "").slice(0, 500), real = (CARD.net && CARD.net.display_name) || "";
      var c = cardConv();
      setBook(u, function (e) { e.nick = nk; e.notes = nt; if (!e.n) e.n = real || (c && c.name) || ""; });
      CARD.edit = false; $("cl_c_nick").blur(); paintInfo(); renderList(); renderHead(); if (S.active) renderFeed();
    });
    $("cl_c_book").addEventListener("click", function () {
      var u = CARD.u; if (!u) return; var c = cardConv();
      if (bookEnt(u)) { if (CARD.confirm !== "unbook") { CARD.confirm = "unbook"; paintInfo(); return; } unbook(u); CARD.confirm = ""; }
      else setBook(u, function (e) { e.n = (CARD.net && CARD.net.display_name) || (c && c.name) || ""; });
      paintInfo(); renderList(); renderHead();
    });
    $("cl_c_fav").addEventListener("click", function () { var u = CARD.u; if (!u) return; var c = cardConv(); setBook(u, function (e) { e.fav = !e.fav; if (!e.n) e.n = (CARD.net && CARD.net.display_name) || (c && c.name) || ""; }); paintInfo(); });
    $("cl_c_block").addEventListener("click", function () {
      var u = CARD.u; if (!u) return;
      if (isBlocked(u)) setBlocked(u, false);
      else { if (CARD.confirm !== "block") { CARD.confirm = "block"; paintInfo(); return; } setBlocked(u, true); }
      CARD.confirm = ""; paintInfo(); renderList();
    });
    $("cl_i_add").addEventListener("click", function () { openContacts("add"); });
    $("cl_i_mem").addEventListener("click", function (e) { var b = e.target.closest("[data-mem]"); if (b) openCard({ u: b.getAttribute("data-mem") }); });
    /* Contacts sheet */
    $("cl_ct_done").addEventListener("click", closeSheet);
    $("cl_sheet_ct").addEventListener("click", function (e) { if (e.target === this) closeSheet(); });
    $("cl_ct_q").addEventListener("input", function () { CT.q = this.value; schedCt(); });
    $("cl_ct_qx").addEventListener("click", function () { $("cl_ct_q").value = ""; CT.q = ""; schedCt(); $("cl_ct_q").focus(); });
    $("cl_ct_add").addEventListener("click", function () { CT.blk = false; CT.addHint = true; $("cl_ct_h").textContent = CT.mode === "add" ? "Add Person" : CT.mode === "pick" ? "Choose Contact" : "Add Contact"; $("cl_ct_q").placeholder = "Name or username"; renderContacts(); $("cl_ct_q").focus(); });
    $("cl_ct_list").addEventListener("click", function (e) {
      var t = e.target.closest("button"); if (!t) return;
      var u;
      if ((u = t.getAttribute("data-msg"))) { closeSheet(); if (isBlocked(u)) { note("Unblock @" + u + " to message them."); return; } openPerson(u); return; }
      if ((u = t.getAttribute("data-add"))) { var nn = netName(u); setBook(u, function (x) { if (!x.n) x.n = nn; }); renderContacts(); renderList(); return; }
      if ((u = t.getAttribute("data-unb"))) { setBlocked(u, false); renderContacts(); return; }
      if ((u = t.getAttribute("data-pk"))) { pickContact(u); return; }
      if ((u = t.getAttribute("data-ct"))) { if (CT.mode) pickContact(u); else { var n2 = netName(u); openCard({ u: u }); if (n2 && !CARD.net) { CARD.net = { username: u, display_name: n2 }; paintInfo(); } } }
    });
    $("cl_set_ct").addEventListener("click", function () { openContacts(""); });
    $("cl_set_blk").addEventListener("click", function () { openContacts("", { blocked: true }); });
    window.addEventListener("resize", function () { if (isDesktop()) { app.setAttribute("data-pane", "list"); if (!S.active && S.convs.length && !S.compose) select(sorted()[0].id); } });
  }
  async function start() {
    try { await boot(); }
    catch (e) { console.warn(e); window.BNBooted = true; if (window.BNBootFail) window.BNBootFail("Startup error: " + (e && e.message ? e.message : e)); }
  }
  async function boot() {
    S.sound = lget("bnc_sound", 1) !== 0; S.disc = lget("bnc_disc", 1) !== 0;   /* only seeds first-visit defaults; the profile owns these afterwards */
    window.BNComms = { send: send, state: S, play: play, contactURI: contactURI, messagePerson: messagePerson, myName: myName, hasRadio: hasRadio,
                       dhPub: dhPub, inboxCode: inboxCode, saveProfile: saveProfile, react: react, startReply: startReply, gotoMsg: gotoMsg, openTapback: openTapback,
                       limit: limit, isOnline: isOnline, closeSheet: closeSheet,
                       acct: function () { return { user: S.acct ? S.acct.user : "", state: S.acct ? ACC.state : "local", dirty: ACC.dirty, keyMode: S.acct ? S.acct.keyMode || "" : "", pushed: ACC.pushed }; } };
    await storeOpen(); await migrateLegacy(); await loadState(); try { await loadAcct(); } catch (e) { S.acct = null; }
    bind();
    var hashStr = (location.hash || "").indexOf("#join=") === 0 ? location.hash : "";
    if (hashStr) { try { history.replaceState(null, "", location.pathname); } catch (e) {} S.pendingJoin = hashStr; }
    paintHardware();
    try { if (navigator.storage && navigator.storage.persist) navigator.storage.persist(); } catch (e) {}
    window.BNBooted = true;
    if (S.prof) await enterApp(); else showOnboarding();
    if (S.acct && S.prof) { ACC.state = "on"; setTimeout(function () { if (netUp()) reauth().then(function (ok) { if (ok && ACC.dirty) pushVault(); if (ok) publishDir(); }).catch(function () {}); }, 2500); }
    if (window.BNSerialOK) try {
      navigator.serial.addEventListener("connect", function (e) { pipeline(e.target || e.port); });
      navigator.serial.addEventListener("disconnect", function (e) {
        var p = e.target || e.port;
        if (S.link && S.link.port === p && S.phase === "ready") { S.link.open = false; S.link = null; S.dev = null; S.phase = "lost"; paintAll(); paintHardware(); }
      });
      try { var ports = await navigator.serial.getPorts(); if (ports.length) pipeline(ports[0]); } catch (e) {}
    } catch (e) { console.warn(e); }
  }
  if ($("cl_app")) start(); else document.addEventListener("DOMContentLoaded", start);   /* inlined after the markup: boot now */
})();
