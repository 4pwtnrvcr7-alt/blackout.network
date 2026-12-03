/* BLACKOUT.NETWORK Messages: Comms Map. Opt-in Nearby People (ephemeral, Off by default) and Public Boosters.
   The map library loads on first open from /comms/assets/ (never a third-party script host); tiles are dark monochrome. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  if (!$("cl_map")) return;
  /* Dark gray canvas raster tiles (no key); the grid behind them shows through when offline */
  var TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}";
  var LABELS = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}";
  var GRID = 0.0135, BEAT = 120000, POLL = 10000;
  var M = { open: false, map: null, L: null, loading: null, people: {}, boosters: [], filter: "all", share: false, exact: false, me: null, shared: null,
            timer: 0, beat: 0, av: {}, pick: false, draft: null, draftMk: null, lp: null, lb: null, mk: {}, bmk: {}, meMk: null, sel: null, fitted: false, busy: false };
  function C() { return window.BNComms || {}; }
  function P() { var s = C().state; return s && s.prof; }
  function lget(k, d) { try { var v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } }
  function lset(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  function hex(n) { var u = new Uint8Array(n); crypto.getRandomValues(u); return Array.from(u).map(function (b) { return b.toString(16).padStart(2, "0"); }).join(""); }
  function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
  function msg(t) { var m = $("cl_mcount"); m.setAttribute("data-msg", t ? "1" : ""); if (t) { m.textContent = t; clearTimeout(M.msgT); M.msgT = setTimeout(function () { m.setAttribute("data-msg", ""); paintCount(); }, 4200); } else paintCount(); }
  function mono(name) { var w = String(name || "?").replace(/[^A-Za-z0-9 ]/g, " ").split(/ +/).filter(Boolean); if (!w.length) return "?"; return (w.length > 1 ? w[0].charAt(0) + w[1].charAt(0) : w[0].charAt(0)).toUpperCase(); }
  function ago(ms) { var s = Math.max(0, Math.round(ms / 1000)); if (s < 60) return "just now"; var m = Math.round(s / 60); if (m < 60) return m + " min ago"; var h = Math.round(m / 60); if (h < 48) return h + " hr ago"; return Math.round(h / 24) + " days ago"; }
  function miles(a, b) {
    var R = 3958.8, r = Math.PI / 180, dLat = (b.lat - a.lat) * r, dLng = (b.lng - a.lng) * r;
    var x = Math.sin(dLat / 2) * Math.sin(dLat / 2) + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return 2 * R * Math.asin(Math.min(1, Math.sqrt(x)));
  }
  function distText(p) {
    if (!M.me) return p.approx ? "Approximate location" : "";
    var d = miles(M.me, p), t = d < 0.1 ? "Right nearby" : "About " + (d < 10 ? d.toFixed(1) : Math.round(d)) + " mi away";
    return t + (p.approx ? " \u00b7 approximate" : "");
  }
  function ident() {
    var p = P(); if (!p) return null;
    if (!p.mapId || !p.mapKey) { p.mapId = hex(8); p.mapKey = hex(16); if (C().saveProfile) C().saveProfile(); }
    return { id: p.mapId, key: p.mapKey };
  }
  function fuzz(lat, lng) {
    var la = (Math.floor(lat / GRID) + 0.5) * GRID, g2 = GRID / Math.max(0.2, Math.cos(la * Math.PI / 180));
    return { lat: Math.round(la * 1e5) / 1e5, lng: Math.round((Math.floor(lng / g2) + 0.5) * g2 * 1e5) / 1e5 };
  }

  /* ---------------- map library (vendored, same origin) ---------------- */
  function loadLib() {
    if (window.L && window.L.map) return Promise.resolve(window.L);
    if (M.loading) return M.loading;
    M.loading = new Promise(function (res, rej) {
      var c = document.createElement("link"); c.rel = "stylesheet"; c.href = "/comms/assets/leaflet.css"; document.head.appendChild(c);
      var s = document.createElement("script"); s.src = "/comms/assets/leaflet.js"; s.async = true;
      s.onload = function () { if (window.L && window.L.map) res(window.L); else { M.loading = null; rej(new Error("map")); } };
      s.onerror = function () { M.loading = null; s.remove(); rej(new Error("map")); };
      document.head.appendChild(s);
    });
    return M.loading;
  }
  function initMap(L) {
    if (M.map) return;
    M.L = L;
    var v = lget("bnc_map_view", null), ctr = v && v.c ? v.c : [39.5, -98.35], z = v && v.z ? v.z : 4;
    M.map = L.map($("cl_mapc"), { zoomControl: false, attributionControl: false, worldCopyJump: true, minZoom: 2, maxZoom: 18, zoomSnap: 0.5, inertia: true, tapTolerance: 18 }).setView(ctr, z);
    M.fitted = !!v;
    L.control.attribution({ position: "topleft", prefix: false }).addTo(M.map);
    L.tileLayer(TILES, { maxNativeZoom: 16, maxZoom: 18, attribution: "Esri, HERE, Garmin, \u00a9 OpenStreetMap", crossOrigin: true }).addTo(M.map);
    L.tileLayer(LABELS, { maxNativeZoom: 16, maxZoom: 18, crossOrigin: true, className: "cl-labels" }).addTo(M.map);
    M.lp = L.layerGroup().addTo(M.map); M.lb = L.layerGroup().addTo(M.map);
    M.map.on("click", function (e) { if (M.pick) setDraft(e.latlng.lat, e.latlng.lng); else closeCards(); });
    M.map.on("moveend", function () { var c = M.map.getCenter(); lset("bnc_map_view", { c: [Math.round(c.lat * 1e4) / 1e4, Math.round(c.lng * 1e4) / 1e4], z: M.map.getZoom() }); });
    applyFilter();
  }

  /* ---------------- markers ---------------- */
  function personIcon(p, mine) {
    var w = el("span", "cl-pinp" + (mine ? " is-me" : "") + (p.has_radio ? " has-radio" : "")), av = M.av[p.id] || (mine && P() ? P().avatarDataUrl : "");
    if (av) { var im = document.createElement("img"); im.alt = ""; im.draggable = false; im.src = av; w.appendChild(im); }
    else w.appendChild(el("b", "", mine ? "You" : mono(p.name)));
    return M.L.divIcon({ className: "cl-mk cl-mkp", html: w, iconSize: [44, 44], iconAnchor: [22, 22] });
  }
  function boosterIcon(draft) {
    var w = el("span", "cl-pinb" + (draft ? " is-draft" : "")); w.appendChild(el("i"));
    return M.L.divIcon({ className: "cl-mk cl-mkb", html: w, iconSize: [38, 38], iconAnchor: [19, 19] });
  }
  function myPin() { var i = ident(); return i ? i.id : ""; }
  function paintMarkers() {
    if (!M.map) return;
    var L = M.L, seen = {}, me = myPin();
    Object.keys(M.people).forEach(function (id) {
      var p = M.people[id]; seen[id] = 1;
      var key = [p.lat, p.lng, p.name, !!M.av[id], p.has_radio].join("|"), mk = M.mk[id];
      if (mk && mk._bnk === key) return;
      if (mk) M.lp.removeLayer(mk);
      mk = L.marker([p.lat, p.lng], { icon: personIcon(p, id === me), keyboard: true, title: "", riseOnHover: true, zIndexOffset: id === me ? 900 : 500 });
      mk._bnk = key; mk.on("click", function (e) { if (e.originalEvent) L.DomEvent.stopPropagation(e); openPerson(id); });
      mk.addTo(M.lp); M.mk[id] = mk;
      var ic = mk.getElement(); if (ic) ic.setAttribute("aria-label", (id === me ? "You" : p.name) + ", Nearby People");
    });
    Object.keys(M.mk).forEach(function (id) { if (!seen[id]) { M.lp.removeLayer(M.mk[id]); delete M.mk[id]; } });
    var bs = {};
    M.boosters.forEach(function (b) {
      bs[b.id] = 1; if (M.bmk[b.id]) return;
      var mk = L.marker([b.lat, b.lng], { icon: boosterIcon(false), keyboard: true, title: "", zIndexOffset: 300 });
      mk.on("click", function (e) { if (e.originalEvent) L.DomEvent.stopPropagation(e); openBooster(b.id); });
      mk.addTo(M.lb); M.bmk[b.id] = mk;
      var ic = mk.getElement(); if (ic) ic.setAttribute("aria-label", b.name + ", Public Booster");
    });
    Object.keys(M.bmk).forEach(function (id) { if (!bs[id]) { M.lb.removeLayer(M.bmk[id]); delete M.bmk[id]; } });
    paintCount();
  }
  function paintCount() {
    var m = $("cl_mcount"); if (m.getAttribute("data-msg") === "1") return;
    var n = Object.keys(M.people).filter(function (id) { return id !== myPin(); }).length, b = M.boosters.length, f = M.filter, t = [];
    if (f !== "boosters") t.push(n + (n === 1 ? " Nearby Person" : " Nearby People"));
    if (f !== "people") t.push(b + (b === 1 ? " Public Booster" : " Public Boosters"));
    m.textContent = t.join(" \u00b7 ");
  }
  function applyFilter() {
    var mc = $("cl_mcount"); if (mc) { clearTimeout(M.msgT); mc.setAttribute("data-msg", ""); }
    [].forEach.call(document.querySelectorAll("#cl_map .cl-fp"), function (b) { var on = b.getAttribute("data-f") === M.filter; b.classList.toggle("is-on", on); b.setAttribute("aria-pressed", on ? "true" : "false"); });
    if (M.map) {
      var showP = M.filter !== "boosters", showB = M.filter !== "people";
      if (showP && !M.map.hasLayer(M.lp)) M.lp.addTo(M.map); if (!showP && M.map.hasLayer(M.lp)) M.map.removeLayer(M.lp);
      if (showB && !M.map.hasLayer(M.lb)) M.lb.addTo(M.map); if (!showB && M.map.hasLayer(M.lb)) M.map.removeLayer(M.lb);
    }
    paintCount();
  }

  /* ---------------- server: ephemeral state ---------------- */
  async function refresh() {
    if (M.busy) return; M.busy = true;
    try {
      var q = M.me ? "?lat=" + M.me.lat.toFixed(3) + "&lng=" + M.me.lng.toFixed(3) : "";
      var r = await fetch("/comms/map/state" + q, { credentials: "same-origin", cache: "no-store" });
      if (!r.ok) throw new Error("state " + r.status);
      var j = await r.json(), ppl = {};
      (j.people || []).forEach(function (p) { if (p && p.id) ppl[p.id] = p; });
      M.people = ppl; M.boosters = (j.boosters || []).filter(function (b) { return b && b.id; });
      paintMarkers(); fetchAvatars();
      if (!M.fitted && M.map) fitAll();
      $("cl_map").setAttribute("data-live", "1");
    } catch (e) { console.warn(e); $("cl_map").setAttribute("data-live", "0"); }
    finally { M.busy = false; }
  }
  function fitAll() {
    var pts = [];
    if (M.me) pts.push([M.me.lat, M.me.lng]);
    Object.keys(M.people).forEach(function (id) { pts.push([M.people[id].lat, M.people[id].lng]); });
    M.boosters.forEach(function (b) { pts.push([b.lat, b.lng]); });
    if (!pts.length) return;
    M.fitted = true;
    if (pts.length === 1) M.map.setView(pts[0], 12); else M.map.fitBounds(pts, { padding: [70, 70], maxZoom: 13 });
  }
  var avBusy = {};
  function fetchAvatars() {
    var n = 0;
    Object.keys(M.people).forEach(function (id) {
      var p = M.people[id]; if (!p.has_avatar || M.av[id] !== undefined || avBusy[id] || n >= 12) return;
      n++; avBusy[id] = 1;
      fetch("/comms/map/person?id=" + encodeURIComponent(id), { cache: "no-store", credentials: "same-origin" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
        var a = j && j.person && j.person.avatar; M.av[id] = typeof a === "string" && /^data:image\/(jpeg|png|webp);base64,/.test(a) ? a : "";
        delete avBusy[id]; paintMarkers(); if (M.sel === id) openPerson(id);
      }).catch(function () { delete avBusy[id]; });
    });
  }
  function locate(exact) {
    return new Promise(function (res, rej) {
      if (!navigator.geolocation) { rej(new Error("none")); return; }
      navigator.geolocation.getCurrentPosition(function (p) { res({ lat: p.coords.latitude, lng: p.coords.longitude }); }, function (e) { rej(e); },
        { enableHighAccuracy: !!exact, timeout: 12000, maximumAge: 60000 });
    });
  }
  function locErr(e) { return e && e.code === 1 ? "Location is off for this site. Turn it on in your browser settings, then try again." : "Could not find your location. Try again in a moment."; }
  async function beat() {
    if (!M.share) return;
    var id = ident(), p = P(); if (!id || !p) return;
    try { M.me = await locate(M.exact); } catch (e) { msg(locErr(e)); if (e && e.code === 1) setShare(false); return; }
    var at = M.exact ? { lat: Math.round(M.me.lat * 1e5) / 1e5, lng: Math.round(M.me.lng * 1e5) / 1e5 } : fuzz(M.me.lat, M.me.lng);
    var av = p.avatarDataUrl && p.avatarDataUrl.length < 24000 ? p.avatarDataUrl : "";
    var body = { id: id.id, key: id.key, name: (C().myName ? C().myName() : p.handle), lat: at.lat, lng: at.lng, approx: !M.exact, has_radio: !!(C().hasRadio && C().hasRadio()),
                 invite_code: C().inboxCode ? C().inboxCode() : "", dh: C().dhPub ? C().dhPub() : null };
    if (av) body.avatar = av;
    try {
      var r = await fetch("/comms/map/presence", { credentials: "same-origin", method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (!r.ok) throw new Error("presence " + r.status);
      M.shared = at; M.av[id.id] = av;
      M.people[id.id] = { id: id.id, name: body.name, lat: at.lat, lng: at.lng, approx: !M.exact, has_radio: body.has_radio, has_avatar: !!av, age_s: 0 };
      paintMarkers();
    } catch (e) { console.warn(e); msg("Could not share right now. Check your connection."); }
  }
  async function unshare() {
    var id = ident(); if (!id) return;
    try { await fetch("/comms/map/presence", { credentials: "same-origin", method: "DELETE", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: id.id, key: id.key }) }); } catch (e) {}
    delete M.people[id.id]; M.shared = null; paintMarkers();
  }
  function setShare(on, quiet) {
    M.share = !!on; var p = P(); if (p) { p.mapShare = M.share; p.mapExact = M.exact; if (C().saveProfile) C().saveProfile(); }
    var b = $("cl_share"); b.textContent = M.share ? "On" : "Off"; b.setAttribute("aria-checked", String(M.share));
    clearInterval(M.beat); M.beat = 0;
    if (M.share) { M.beat = setInterval(beat, BEAT); if (!quiet) beat(); } else if (!quiet) unshare();
  }
  function setPrec(exact) {
    M.exact = !!exact;
    [].forEach.call(document.querySelectorAll("#cl_map .cl-pp"), function (b) { var on = (b.getAttribute("data-p") === "exact") === M.exact; b.classList.toggle("is-on", on); b.setAttribute("aria-pressed", on ? "true" : "false"); });
    var p = P(); if (p) { p.mapExact = M.exact; if (C().saveProfile) C().saveProfile(); }
    $("cl_mnote").textContent = M.exact ? "Exact shows your real spot to anyone on the map. Pins disappear 15 minutes after you stop." : "Off by default. Approximate moves your pin about 1.5 km. Pins disappear 15 minutes after you stop.";
    if (M.share) beat();
  }

  /* ---------------- cards ---------------- */
  function closeCards() { $("cl_pcard").hidden = true; $("cl_bcard").hidden = true; M.sel = null; $("cl_map").classList.remove("has-card"); }
  function openPerson(id) {
    var p = M.people[id]; if (!p) return;
    closeCards(); M.sel = id;
    var me = id === myPin(), av = $("cl_pc_av"), a = M.av[id] || (me && P() ? P().avatarDataUrl : "");
    av.textContent = ""; av.style.background = ""; av.style.color = "";
    if (a) { var im = document.createElement("img"); im.alt = ""; im.src = a; av.appendChild(im); } else av.textContent = mono(p.name);
    $("cl_pc_n").textContent = me ? p.name + " (You)" : p.name;
    $("cl_pc_s").textContent = p.has_radio ? "Nearby Radio" : "Online";
    $("cl_pc_s").setAttribute("data-s", p.has_radio ? "radio" : "on");
    $("cl_pc_d").textContent = me ? (p.approx ? "Your approximate pin" : "Your exact pin") : distText(p);
    $("cl_pc_msg").hidden = me;
    $("cl_pcard").hidden = false; $("cl_map").classList.add("has-card");
  }
  function boosterKeys() { return lget("bnc_map_bkeys", {}); }
  function openBooster(id) {
    var b = M.boosters.filter(function (x) { return x.id === id; })[0]; if (!b) return;
    closeCards(); M.sel = id;
    $("cl_bc_n").textContent = b.name; $("cl_bc_note").textContent = b.note || "";
    $("cl_bc_note").hidden = !b.note;
    $("cl_bc_by").textContent = (b.added_by ? "Added by " + b.added_by + " \u00b7 " : "Added ") + ago(Date.now() - (b.created_at || Date.now())) + (M.me ? " \u00b7 " + distText({ lat: b.lat, lng: b.lng }) : "");
    $("cl_bc_rm").hidden = !boosterKeys()[id];
    $("cl_bcard").hidden = false; $("cl_map").classList.add("has-card");
  }

  /* ---------------- add a Public Booster ---------------- */
  function setDraft(lat, lng) {
    M.draft = { lat: lat, lng: lng };
    if (M.draftMk) M.draftMk.setLatLng([lat, lng]);
    else if (M.map) { M.draftMk = M.L.marker([lat, lng], { icon: boosterIcon(true), keyboard: false, interactive: false, zIndexOffset: 1000 }).addTo(M.map); }
    $("cl_bs_hint").textContent = "Pin placed. Tap the map again to move it.";
    paintSheet();
  }
  function paintSheet() { $("cl_bs_save").disabled = !(M.draft && $("cl_bs_name").value.trim()); }
  function openSheet() {
    closeCards(); M.pick = true; M.draft = null;
    if (M.draftMk && M.map) { M.map.removeLayer(M.draftMk); M.draftMk = null; }
    $("cl_bs_name").value = ""; $("cl_bs_note").value = ""; $("cl_bs_msg").textContent = "";
    $("cl_bs_hint").textContent = "Tap the map to place the pin, or use your location.";
    $("cl_bsheet").hidden = false; $("cl_map").classList.add("is-pick"); paintSheet();
  }
  function closeSheet() {
    M.pick = false; $("cl_bsheet").hidden = true; $("cl_map").classList.remove("is-pick");
    if (M.draftMk && M.map) { M.map.removeLayer(M.draftMk); M.draftMk = null; }
    M.draft = null;
  }
  async function saveBooster() {
    if (!M.draft) { $("cl_bs_msg").textContent = "Tap the map to place the pin first."; return; }
    var name = $("cl_bs_name").value.trim(); if (!name) { $("cl_bs_msg").textContent = "Add a short name."; return; }
    $("cl_bs_save").disabled = true; $("cl_bs_msg").textContent = "Saving\u2026";
    try {
      var r = await fetch("/comms/map/boosters", { credentials: "same-origin", method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name, note: $("cl_bs_note").value.trim(), lat: M.draft.lat, lng: M.draft.lng, added_by: C().myName ? C().myName() : "" }) });
      var j = await r.json().catch(function () { return {}; });
      if (!r.ok || !j.booster) throw new Error(j.error || "save");
      var k = boosterKeys(); k[j.booster.id] = j.key; lset("bnc_map_bkeys", k);
      M.boosters.push(j.booster); closeSheet(); paintMarkers(); msg("Public Booster added.");
    } catch (e) { $("cl_bs_msg").textContent = e && e.message === "slow down" ? "Too many pins at once. Wait a minute and try again." : "Could not save. Check your connection and try again."; paintSheet(); }
  }
  async function removeBooster(id) {
    var k = boosterKeys(); if (!k[id]) return;
    try {
      var r = await fetch("/comms/map/boosters", { credentials: "same-origin", method: "DELETE", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: id, key: k[id] }) });
      if (!r.ok && r.status !== 404) throw new Error("rm");
      delete k[id]; lset("bnc_map_bkeys", k);
      M.boosters = M.boosters.filter(function (b) { return b.id !== id; }); closeCards(); paintMarkers(); msg("Public Booster removed.");
    } catch (e) { msg("Could not remove right now."); }
  }

  /* ---------------- open / close ---------------- */
  function open() {
    if (M.open) return;
    M.open = true; $("cl_map").hidden = false; $("cl_app").classList.add("has-map");
    if (window.BNComms && BNComms.closeSheet) BNComms.closeSheet();
    var p = P(); if (p && p.mapExact !== undefined && !M.share) setPrec(!!p.mapExact);
    $("cl_map").setAttribute("data-ready", "0");
    loadLib().then(function (L) {
      initMap(L); $("cl_map").classList.remove("is-off");
      setTimeout(function () { if (M.map) M.map.invalidateSize(); }, 30);
      $("cl_map").setAttribute("data-ready", "1");
      paintMarkers(); refresh();
    }).catch(function () { $("cl_map").classList.add("is-off"); $("cl_map").setAttribute("data-ready", "1"); msg("The map could not load. Check your connection."); refresh(); });
    clearInterval(M.timer); M.timer = setInterval(refresh, POLL);
    setTimeout(function () { $("cl_map_back").focus({ preventScroll: true }); }, 40);
  }
  function close() {
    if (!M.open) return;
    M.open = false; closeSheet(); closeCards(); clearInterval(M.timer); M.timer = 0;
    $("cl_map").hidden = true; $("cl_app").classList.remove("has-map");
    setTimeout(function () { var b = $("cl_mapb"); if (b && b.offsetParent) b.focus({ preventScroll: true }); }, 30);
  }
  function bind() {
    $("cl_mapb").addEventListener("click", open);
    $("cl_map_back").addEventListener("click", close);
    [].forEach.call(document.querySelectorAll("#cl_map .cl-fp"), function (b) { b.addEventListener("click", function () { M.filter = b.getAttribute("data-f"); applyFilter(); closeCards(); }); });
    [].forEach.call(document.querySelectorAll("#cl_map .cl-pp"), function (b) { b.addEventListener("click", function () { setPrec(b.getAttribute("data-p") === "exact"); }); });
    $("cl_share").addEventListener("click", function () { setShare(!M.share); });
    $("cl_zin").addEventListener("click", function () { if (M.map) M.map.zoomIn(); });
    $("cl_zout").addEventListener("click", function () { if (M.map) M.map.zoomOut(); });
    $("cl_locate").addEventListener("click", async function () {
      try { M.me = await locate(M.exact); if (M.map) M.map.setView([M.me.lat, M.me.lng], Math.max(M.map.getZoom(), 12)); }
      catch (e) { msg(locErr(e)); }
    });
    $("cl_add_b").addEventListener("click", function () { if ($("cl_bsheet").hidden) openSheet(); else closeSheet(); });
    $("cl_bs_x").addEventListener("click", closeSheet);
    $("cl_bs_name").addEventListener("input", paintSheet);
    $("cl_bs_name").addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); $("cl_bs_note").focus(); } });
    $("cl_bs_note").addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); if (!$("cl_bs_save").disabled) saveBooster(); } });
    $("cl_bs_save").addEventListener("click", saveBooster);
    $("cl_bs_loc").addEventListener("click", async function () {
      $("cl_bs_msg").textContent = "Finding you\u2026";
      try { var at = await locate(true); M.me = at; setDraft(at.lat, at.lng); if (M.map) M.map.setView([at.lat, at.lng], Math.max(M.map.getZoom(), 14)); $("cl_bs_msg").textContent = ""; }
      catch (e) { $("cl_bs_msg").textContent = locErr(e); }
    });
    $("cl_pc_x").addEventListener("click", closeCards); $("cl_bc_x").addEventListener("click", closeCards);
    $("cl_bc_rm").addEventListener("click", function () { if (M.sel) removeBooster(M.sel); });
    $("cl_pc_msg").addEventListener("click", async function () {
      var p = M.people[M.sel]; if (!p || !C().messagePerson) return;
      close(); await C().messagePerson(p);
    });
    /* resume sharing after a reload only when the person had it on (still Off by default) */
    var tries = 0, t = setInterval(function () {
      var p = P(); if (!p && ++tries < 40) return; clearInterval(t); if (!p) return;
      M.exact = !!p.mapExact; setPrec(M.exact);
      if (p.mapShare) setShare(true);
    }, 250);
  }
  window.BNMap = { open: open, close: close, isOpen: function () { return M.open; }, state: M, refresh: refresh, setShare: setShare, fuzz: fuzz };
  bind();
})();
