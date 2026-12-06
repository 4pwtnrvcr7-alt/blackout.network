/* BLACKOUT.NETWORK Heat Map v3 (/map, preview, Dec 1 2026, Matt t161u).
   One MapLibre GL JS 5 renderer: a 3D globe (projection "globe", atmosphere) or a flat map, OpenFreeMap dark vector base,
   NASA Black Marble city lights (greyscale), the heat as a native heatmap layer, and every located Wire story as a native pin.
   New stories (realtime stream + a 15 s re-read) drop a pin with a subtle ripple drawn by a native circle layer in the same
   WebGL scene, so pins and ripples stay locked to the ground while the globe spins, pans and zooms.
   Strict rule: only stories with a real, specific place are drawn (server: heat3.py; repeated here for streamed rows). */
(function () {
  "use strict";
  var d = document, W = window, $ = function (id) { return d.getElementById(id); };
  var CFG = W.BNM3 || {}, TYPES = CFG.types || [], REGS = CFG.regions || [];
  var TL = {}, TC = {}; TYPES.forEach(function (t) { TL[t.k] = t.l; TC[t.k] = t.c; });
  var RL = {}; REGS.forEach(function (r) { RL[r.k] = r.l; });
  var RED = "#FF4D4F", ELEV = "#C9CDD3", CALM = "#6B7076";
  /* Dec 1 2026 (Matt t213u): one severity scale for the pins, the bubbles, the heat glow and the Key.
     Low 0-3 cool steel blue, Mid 4-6 amber, High 7-8 orange-red, Critical 9-10 crimson with a halo. */
  var SEV = { low: "#4FA8D8", mid: "#F2A93B", high: "#FF5A2C", crit: "#FF1F4D" };
  function sevC(r) { return r >= 9 ? SEV.crit : r >= 7 ? SEV.high : r >= 4 ? SEV.mid : SEV.low; }
  function sevX(get) { return ["step", get, SEV.low, 4, SEV.mid, 7, SEV.high, 9, SEV.crit]; }
  var touch = matchMedia("(pointer:coarse)").matches, hover = matchMedia("(hover:hover) and (pointer:fine)").matches;
  var reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var GENERIC = /^\s*(global|worldwide|world|international|earth|planet|multiple|various|several|unknown|unspecified|n\/?a|none|online|internet|cyberspace|space|orbit|nationwide|everywhere|globe|the world|multiple countries|multiple locations)\s*$/i;
  var rowsRev = 0, dataSig = "";
  var rows = [], byId = {}, shown = [], map = null, ready = false, globe = true, spin = !reduce, lastInt = 0, firstLoad = 0, spinning = false;
  var st = { q: "", k: {}, g: {}, loc: null, rad: 25, time: "24h", sev: "", sevs: {}, heat: true, pins: true, lights: false, follow: false, sun: false, northLock: false, theme: "dark", labels: false, santa: false };
  /* Dec 2 2026 (Matt pt338u): Type, Region, Time and Rank restore from the page URL, same keys as /wire (?types= &regions= &time= &ranks=) */
  var U0 = W.BNFilterURL ? W.BNFilterURL.read() : null;
  if (U0) { U0.types.forEach(function (k) { if (TL[k]) st.k[k] = true; }); U0.regions.forEach(function (k) { if (RL[k]) st.g[k] = true; }); if (U0.time) st.time = U0.time; U0.ranks.forEach(function (r) { st.sevs[r] = true; }); }
  function writeURL() { if (W.BNFilterURL) W.BNFilterURL.write({ types: Object.keys(st.k).filter(function (k) { return st.k[k]; }), regions: Object.keys(st.g).filter(function (k) { return st.g[k]; }),
    time: st.time, ranks: Object.keys(st.sevs).filter(function (k) { return st.sevs[k]; }).map(Number).sort(function (a, b) { return a - b; }) }, "24h"); }
  var ripples = [], rafOn = false, counts = null, rtMode = "off", warming = false, inWin = 0, snapUsed = false, preT = 0;
  function W0() { return innerWidth; }
  function small() { return W0() < 700; }
  /* globe framing: MapLibre's globe is ~460 CSS px across at zoom 1.55; size it to fill the screen (big, not cropped) */
  function gz() { var t = Math.min(innerWidth * (small() ? 0.94 : 0.9), (innerHeight - 120) * 0.98) * (small() ? 0.84 : 1); return Math.max(0.3, Math.min(3, 1.55 + Math.log(t / 460) / Math.LN2)); }
  var HOME = function () { return { center: [-40, 30], zoom: gz(), pitch: 0, bearing: 0 }; };
  var JUMP = { na: [[-100, 40], 2.6], la: [[-62, -14], 2.5], eu: [[14, 50], 3.2], me: [[44, 29], 3.6], af: [[20, 3], 2.6], as: [[100, 28], 2.4], oc: [[145, -26], 2.9] };

  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "\x26amp;", "<": "\x26lt;", ">": "\x26gt;", '"': "\x26quot;", "'": "\x26#39;" }[c]; }); }
  function band(r) { return r >= 7 ? "high" : r >= 4 ? "elev" : "calm"; }
  function bandC(r) { return sevC(r); }
  function et(iso) { var t = Date.parse(iso); if (!isFinite(t)) return ""; try { return new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }).format(new Date(t)) + " ET"; } catch (e) { return ""; } }
  function ago(iso) { var t = Date.parse(iso); if (!isFinite(t)) return ""; var s = Math.max(0, (Date.now() - t) / 1000);
    return s < 60 ? "just now" : s < 3600 ? Math.round(s / 60) + " min ago" : s < 86400 ? Math.round(s / 3600) + " h ago" : Math.round(s / 86400) + " d ago"; }
  function okLL(lat, lon) { return typeof lat === "number" && typeof lon === "number" && isFinite(lat) && isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180 && !(Math.abs(lat) < 0.01 && Math.abs(lon) < 0.01); }
  function miles(a, b, c, e) { var R = 3958.8, p = Math.PI / 180, x = Math.sin((c - a) * p / 2), y = Math.sin((e - b) * p / 2); var h = x * x + Math.cos(a * p) * Math.cos(c * p) * y * y; return 2 * R * Math.asin(Math.min(1, Math.sqrt(h))); }
  function regLL(lat, lon) {
    if (lat < -60 || lat > 75) return lat < -60 ? "sea" : (lon > -170 && lon < -10 ? "na" : "eu");
    if (lon >= -170 && lon <= -50 && lat >= 15) return "na"; if (lon >= -120 && lon <= -30 && lat < 15) return "la";
    if (lon >= -25 && lon <= 45 && lat >= 35 && lat <= 72) return "eu"; if (lon >= 25 && lon <= 63 && lat >= 12 && lat < 42) return "me";
    if (lon >= -20 && lon <= 52 && lat >= -36 && lat < 37) return "af"; if (lon >= 60 && lon <= 150 && lat >= -11 && lat <= 75) return "as";
    if ((lon >= 110 && lon <= 180 && lat >= -50 && lat < -11) || (lon >= 150 && lat < 0)) return "oc"; return "sea";
  }
  var HEATK = { "war/conflict": "conflict", "natural disaster": "weather", "disease": "disease", "cyber": "cyber", "political": "politics", "financial": "markets", "space weather": "space", "infrastructure": "infra", "crime": "crime", "wreck": "wreck", "other": "other" };

  /* X deep link (Dec 4 2026, t459u; marker bnStoryDeepLink, checked live by x7_poster before it posts a link):
     /map?story=<id> flies to the story's pin and opens its card (the story page SHOW ON MAP / View on map button uses this).
     Optional &s=x marks a link from an X post; it is ignored here. The pin is read by id when the loaded rows do not have it;
     a story with no pin goes to its /wire page instead. Same flight as the critical alert (zoom 8.5, 7.5 on a phone, 4.5 for an area pin).
     storyHold is set the moment the URL is read, so the loader's jump-to-latest and Live Follow cannot move the camera off this story. */
  var storyHold = false;
  try {
    var _sid = new URLSearchParams(W.location.search).get("story");
    if (_sid && /^[0-9a-zA-Z_-]{4,60}$/.test(_sid)) { storyHold = true; st.userMoved = true; }
  } catch (e) {}
  function storyDeepLink() {
    var q; try { q = new URLSearchParams(W.location.search); } catch (e) { return; }
    var id = q.get("story"); if (!id || !/^[0-9a-zA-Z_-]{4,60}$/.test(id)) return;
    var done = false;
    storyHold = true; st.userMoved = true;
    function reveal(o) {
      try {
        if (typeof pass === "function" && !pass(o)) {
          if (st.time !== "all") { st.time = "all"; if (typeof paintTime === "function") paintTime(); }
          if (typeof apply === "function") apply();
        }
      } catch (e) {}
    }
    function fly() {
      var o = byId[id]; if (!o || !map || done) return; done = true;
      reveal(o);
      lastInt = Date.now(); try { hideTip(); } catch (e) {}
      try { ++followTok; MA.stopGlide(); } catch (e) {}
      var z = o.approx ? 4.5 : (small() ? 7.5 : 8.5), opened = false;
      function open() { if (opened) return; opened = true; try { ripple(o); } catch (e) {} openCard([o], 0); }
      if (reduce) { map.jumpTo({ center: [o.lon, o.lat], zoom: Math.max(map.getZoom(), z) }); open(); return; }
      map.flyTo({ center: [o.lon, o.lat], zoom: Math.max(map.getZoom(), z), pitch: 0, bearing: 0, duration: 2600, essential: true });
      map.once("moveend", open); setTimeout(open, 3800);
      setTimeout(function () { storyHold = false; }, 20000);
    }
    function fetchPin(tries) {
      fetch("/api/signal/map3?ids=" + encodeURIComponent(id), { cache: "no-store" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
        if (j && j.rows) fromCols(j.cols, j.rows).forEach(function (x) { add(x, false); });
        if (byId[id]) { apply(); setTimeout(fly, 300); }
        else if (tries < 1) setTimeout(function () { fetchPin(tries + 1); }, 1600);
        else W.location.replace("/wire/" + encodeURIComponent(id) + "?s=x");
      }).catch(function () {
        if (tries < 1) setTimeout(function () { fetchPin(tries + 1); }, 1600);
      });
    }
    (function wait(n) {
      if (ready && map && loadedOnce) {
        if (byId[id]) { setTimeout(fly, 300); return; }
        fetchPin(0);
        return;
      }
      if (n < 240) setTimeout(function () { wait(n + 1); }, 150);
    })(0);
  }
  setTimeout(storyDeepLink, 500);
  W.bnStoryDeepLink = storyDeepLink;

  /* ---------- rows ---------- */
  function fromCols(cols, list) {
    var ix = {}; (cols || []).forEach(function (c, i) { ix[c] = i; });
    return (list || []).map(function (a) { var o = {}; for (var k in ix) o[k] = a[ix[k]]; return o; });
  }
  /* Dec 4 2026 (Matt: "titles on the map are very very short"): the client backstop of the server's headline gate (headline_gate.py). The sheet never renders a
     headline that is only a place, a source, a bare label or a thin fragment: it is completed from the story's own kind + place (+ source). Never trims, never drops. */
  var KLEAD = { conflict: "Fighting reported", terror: "Attack reported", unrest: "Unrest reported", hurricane: "Tropical cyclone activity reported", crash: "Crash reported", wreck: "Crash reported",
    hazard: "Hazard reported", infra: "Infrastructure disruption reported", outage: "Outage reported", tornado: "Tornado activity reported", flood: "Flooding reported", winter: "Winter weather reported",
    weather: "Severe weather reported", quake: "Earthquake reported", volcano: "Volcanic activity reported", wildfire: "Wildfire reported", crime: "Crime incident reported",
    politics: "Political development reported", outbreak: "Disease outbreak reported", cyber: "Cyber incident reported", uap: "UAP report", markets: "Market move reported",
    crypto: "Crypto market move reported", space: "Space event reported" };
  function nrm(x) { return String(x || "").toLowerCase().replace(/[\s:;,.\-\u2013\u2014'"]+/g, " ").trim(); }
  function fullHead(o) {
    var h = String(o.h == null ? "" : o.h).replace(/\s+/g, " ").trim(), loc = String(o.loc || ""), src = String(o.src || "");
    /* Dec 5 2026 (Matt 4:19 AM ET, a quake sheet read "EMSC"): a feed prefix ("EMSC: ...") is never part of a headline, and "M 4.4 - Panama" is completed. */
    h = h.replace(/^(?:INGV|JMA|EMSC|USGS|GFZ|GDACS|GEOFON|GeoNet|LastQuake|BMKG|PHIVOLCS|PAGASA|SWPC|EONET)\s*:\s*/i, "");
    var qm = h.match(/^M\s?(\d+(?:\.\d+)?)\s*(?:[-\u2013\u2014]\s*|\s+)?(?:earthquakes?|quakes?)?\b\s*(.*)$/i);
    if (qm && (o.k === "quake" || /earthquake|quake/i.test(h)) && !/^M\s?\d+(?:\.\d+)?\s+(?:earthquake|quake)\s+(?:near|in|off|of|offshore|\d+\s*km)\b/i.test(h) && (loc || qm[2]))
      return "M" + qm[1] + " earthquake near " + (loc || qm[2]);
    var n = nrm(h);
    var w = (h.match(/[A-Za-z0-9\u00C0-\u024F][A-Za-z0-9\u00C0-\u024F'\u2019.\/-]*/g) || []).length, lp = loc.split(",").map(nrm);
    var quake = /^(?:[A-Za-z]{2,8}:\s*)?M\s?\d+(?:\.\d+)?\s+(?:earthquake|quake)\s+(?:near|in|off|of|offshore|\d+\s*km)\b/i.test(h);
    if (n && !(w < 5 && !quake) && n !== nrm(loc) && n !== nrm(src) && !(w <= 4 && lp.indexOf(n) >= 0)) return h;
    if (n && n !== nrm(loc) && n !== nrm(src) && lp.indexOf(n) < 0 && w >= 2) return loc && nrm(h).indexOf(lp[0]) < 0 ? h + ", " + loc : h;
    var out = (KLEAD[o.k] || "Incident reported") + (loc ? " in " + loc : "");
    if ((out.match(/\S+/g) || []).length < 6 && src && n !== nrm(src)) out += ", per " + src.replace(/\s*\([^)]*\)\s*$/, "");
    if ((out.match(/\S+/g) || []).length < 5) out += " (details developing)";
    return out;
  }
  function add(o, isNew) {
    if (!o || !o.id || !okLL(o.lat, o.lon) || !o.loc || GENERIC.test(o.loc)) return null;
    if (o.h !== undefined) o.h = fullHead(o);
    if (/^country$/i.test(o.prec || "") && o.loc.indexOf(",") >= 0) return null;   /* a country-centre pin labeled with a county or city ("Marion County, United States") is never drawn */
    var old = byId[o.id];
    if (old) {   /* a re-read of a known row: normalise like a new row, then count only real changes (t333u: no re-send when nothing moved) */
      if (o.r !== undefined && o.r !== "" && o.r !== null) o.r = Math.max(0, Math.min(10, +o.r || 0));
      if (o.k) o.k = TL[o.k] ? o.k : "other";
      if (o.g) o.g = RL[o.g] && o.g !== "gl" ? o.g : regLL(o.lat, o.lon);
      for (var k in o) if (o[k] !== undefined && o[k] !== "" && o[k] !== null && old[k] !== o[k]) { old[k] = o[k]; rowsRev++; }
      return null; }
    o.r = Math.max(0, Math.min(10, +o.r || 0)); o.k = TL[o.k] ? o.k : "other"; o.g = RL[o.g] && o.g !== "gl" ? o.g : regLL(o.lat, o.lon);
    o.approx = /^(country|state|admin1|province)$/i.test(o.prec || "") ? 1 : 0;
    o.ts = Date.parse(o.t) || 0; o.nw = isNew ? Date.now() : 0;
    if (firstLoad && liveInfo.polls > 1) o.addedAt = Date.now();   /* CD-116c: when this pin reached the map after the first paint (the push-fly below keys on it) */
    o.hay = ((o.h || "") + " " + (o.s || "") + " " + (o.loc || "") + " " + (o.src || "") + " " + (TL[o.k] || "")).toLowerCase();
    byId[o.id] = o; rows.push(o); rowsRev++; return o;
  }

  /* ---------- filters ---------- */
  function timeCut(w0) {
    var w = w0 || st.time || "24h";
    if (w === "all" || w === "") return 0;
    if (w === "1h") return Date.now() - 3600000;
    if (w === "6h") return Date.now() - 6 * 3600000;
    if (w === "24h" || w === "1") return Date.now() - 86400000;
    if (w === "7d" || w === "7") return Date.now() - 7 * 86400000;
    if (w === "30d" || w === "30") return Date.now() - 30 * 86400000;
    if (w === "today") { try { var p = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", hour: "numeric", minute: "numeric", second: "numeric", hourCycle: "h23" }).formatToParts(new Date());
      var g = {}; p.forEach(function (x) { g[x.type] = +x.value; }); return Date.now() - ((g.hour * 3600 + g.minute * 60 + g.second) * 1000); } catch (e) { return Date.now() - 86400000; } }
    return Date.now() - (+w) * 86400000;
  }
  function pass(o, skip, cut) {
    if (skip !== "k" && anyOn(st.k) && !st.k[o.k]) return false;
    if (skip !== "g" && anyOn(st.g) && !st.g[o.g]) return false;
    if (cut && o.ts < cut) return false;
    if (!sevPass(o)) return false;
    if (st.loc && miles(st.loc.lat, st.loc.lon, o.lat, o.lon) > st.rad) return false;
    if (st.q) { var ws = st.q.toLowerCase().split(/\s+/).filter(Boolean); for (var i = 0; i < ws.length; i++) if (o.hay.indexOf(ws[i]) < 0) return false; }
    return true;
  }
  function sevPass(o) {
    if (anyOn(st.sevs)) return !!st.sevs[Math.max(0, Math.min(10, Math.round(o.r)))];
    if (st.sev === "0-3" && o.r > 3) return false; if (st.sev === "4-6" && (o.r < 4 || o.r > 6)) return false; if (st.sev === "7-10" && o.r < 7) return false;
    return true;
  }
  function anyOn(m) { for (var k in m) if (m[k]) return true; return false; }
  /* how many rows would show with some filters swapped out (used by the empty-state hint) */
  function countWith(over) {
    var keep = {}, n = 0, cut, k; for (k in over) { keep[k] = st[k]; st[k] = over[k]; }
    cut = timeCut(); rows.forEach(function (o) { if (pass(o, null, cut)) n++; });
    for (k in keep) st[k] = keep[k]; return n;
  }
  function sevActive() { var n = 0, i; if (st.sev) return true; for (i = 0; i <= 10; i++) if (st.sevs[i] || st.sevs[String(i)]) n++; return n > 0 && n < 11; }
  function nFilter() { return (anyOn(st.k) ? 1 : 0) + (st.time && st.time !== "24h" ? 1 : 0) + (sevActive() ? 1 : 0); }
  function nPlace() { return (anyOn(st.g) ? 1 : 0) + (st.loc ? 1 : 0) + (st.q ? 1 : 0); }
  function nActive() { return nFilter() + nPlace(); }
  function apply() {
    var cut = timeCut();
    shown = rows.filter(function (o) { return pass(o, null, cut); });
    var ck = {}, cg = {};
    rows.forEach(function (o) { if (pass(o, "k", cut)) ck[o.k] = (ck[o.k] || 0) + 1; if (pass(o, "g", cut)) cg[o.g] = (cg[o.g] || 0) + 1; });
    inWin = 0; rows.forEach(function (o) { if (!cut || o.ts >= cut) inWin++; });
    /* Dec 1 2026 (Matt t180u): every Type and Region chip always carries a number. The server paints the 24 h Type counts into the HTML; until a read
       lands (or while the Wire is still warming up) a chip says "…", never a false 0. */
    var haveData = rows.length > 0 || (loadedOnce && !warming);
    function put(sel, cnt) { d.querySelectorAll(sel + " [data-n]").forEach(function (e) {
      var n = cnt[e.getAttribute("data-n")] || 0;
      if (!haveData) { if (!e.textContent || warming) e.textContent = "…"; return; }
      e.textContent = n ? n.toLocaleString() : (warming ? "…" : "0"); e.parentNode.classList.toggle("m3-zero", !n && !warming); }); }
    put("#m3_types", ck); put("#m3_regs", cg);
    paintKinds();
    writeURL();
    var nf = nFilter(), np = nPlace(); $("m3_fn").hidden = !nf; $("m3_fn").textContent = nf;
    var pln = $("m3_pln"); if (pln) { pln.hidden = !np; pln.textContent = np; }
    $("m3_dn").textContent = shown.length.toLocaleString();
    emptyState();
    $("m3_pn").textContent = nf ? nf + " active" : "";
    countLine();
    /* Dec 2 2026 (t333u): apply() runs on every live read (every 15 s, plus twice per released story). Re-sending three GeoJSON sources
       when nothing changed made MapLibre re-tile them and rebuild their GPU buffers each time (about 24 new WebGL buffers a second on a
       phone). The sources are only re-sent when a row was added or changed or the filtered set is different. */
    var sig = rowsRev + "|" + shown.map(function (o) { return o.id; }).join(",");
    if (ready && sig !== dataSig) { dataSig = sig; setPts(); map.getSource("heat").setData(fc(shown)); }
  }
  /* Dec 4 2026 (Matt 1:23 PM, "SHOW 0 SIGNALS and not a single pin"): a filter set that matches nothing says so, says why, and offers the way out. */
  var WLAB = { "1h": "the last hour", "6h": "the last 6 hours", today: "today", "24h": "the last 24 hours", "7d": "the last 7 days", "30d": "the last 30 days", all: "all time" };
  function emptyWhy() {
    var tw = WLAB[st.time || "24h"] || "this window", kinds = Object.keys(st.k).filter(function (k) { return st.k[k]; }).map(function (k) { return TL[k] || k; });
    var klab = kinds.length ? (kinds.length > 2 ? kinds.length + " types" : kinds.join(" and ")) : "";
    var sv = sevActive() ? (RKF ? RKF.label() : "this severity").replace(/^Ranks? /, "rank ") : "";
    var parts = [], hint = "", n;
    if (inWin === 0) return { msg: "No mapped signals in " + tw + ".", hint: "Try a longer Time window." };
    if (sv && klab) {
      n = countWith({ sevs: {}, sev: "" });
      if (n) return { msg: "No " + klab + " signals at " + sv + " in " + tw + ".", hint: n.toLocaleString() + " " + klab + (n === 1 ? " signal matches" : " signals match") + " at any severity. Lower Severity or pick another type." };
      n = countWith({ k: {} });
      if (n) return { msg: "No " + klab + " signals in " + tw + ".", hint: n.toLocaleString() + " signals at " + sv + " are about other types. Choose All types or a longer window." };
    }
    if (sv) { n = countWith({ sevs: {}, sev: "" }); return { msg: "No signals at " + sv + " in " + tw + ".", hint: (n ? n.toLocaleString() + " signals show at any severity. " : "") + "Tap All in Severity or choose a longer window." }; }
    if (klab) { return { msg: "No " + klab + " signals in " + tw + ".", hint: "Choose All types or a longer Time window." }; }
    if (anyOn(st.g) || st.loc || st.q) return { msg: "Nothing matches this place or search.", hint: "Clear Place, or widen the radius." };
    return { msg: "No signals match these filters.", hint: "Tap Clear all to start over." };
  }
  function emptyState() {
    var el = $("m3_empty"), btn = $("m3_done"); if (!el) return;
    var empty = shown.length === 0 && loadedOnce && !warming && rows.length > 0;   /* audit: also while older stories load (it used to stay blank with no message) */
    el.hidden = !empty; if (btn) btn.classList.toggle("m3-none", shown.length === 0);
    var fh = $("m3_fhint");
    if (!empty) { if (fh) fh.hidden = true; return; }
    var w = emptyWhy(); if (histOn2) w = { msg: w.msg, hint: "Older stories are still loading, so more may appear. " + w.hint };
    $("m3_empty_msg").textContent = w.msg; $("m3_empty_hint").textContent = w.hint;
    if (fh) { fh.hidden = false; fh.textContent = w.msg + " " + w.hint; }
  }
  function countLine() {
    var n = shown.length, tot = inWin;
    if (!rows.length && (warming || !loadedOnce)) { $("m3_count").textContent = warming ? "Warming up the live Wire…" : "Loading signals…"; $("m3_dot").className = "m3-live poll"; return; }
    var full = n.toLocaleString() + (n !== tot ? " of " + tot.toLocaleString() : "") + " mapped" + (rtMode === "live" ? " · Live" : "");
    $("m3_stat").setAttribute("aria-label", full);
    var bg = $("m3_dbadge"); if (bg) { bg.textContent = n >= 10000 ? Math.round(n / 1000) + "k" : n >= 1000 ? (Math.round(n / 100) / 10) + "k" : String(n); }
    var capNote = (counts && counts.capped && counts.cap) ? " (most recent and highest rank, cap " + Number(counts.cap).toLocaleString() + ")" : "";
    $("m3_count").textContent = n.toLocaleString() + " mapped signal" + (n === 1 ? "" : "s") + (n !== tot ? " of " + tot.toLocaleString() : "") + (rtMode === "live" ? " · Live" : "") + capNote;      /* Dec 3 2026: the count lives in the dock, there is room for the whole line */
    $("m3_dot").className = "m3-live" + (rtMode === "live" ? " on" : rtMode === "polling" ? " poll" : " on");
    $("m3_stat").title = counts ? (counts.mapped + " mapped · " + counts.excluded_no_location + " Wire stories have no specific location and are not mapped") : "";
  }
  /* a pin dropped in the last 90 s lives in its own unclustered source, so a new story is always seen as itself, never inside a "12" bubble */
  function isFresh(o) { return !!(o.nw && Date.now() - o.nw < 90000); }
  function setPts() { if (!ready) return; var f = [], c = []; shown.forEach(function (o) { (isFresh(o) ? f : c).push(o); });
    map.getSource("pts").setData(fc(c)); map.getSource("fresh").setData(fc(f)); }
  function fc(list) {
    var now = Date.now();
    return { type: "FeatureCollection", features: list.map(function (o) {
      return { type: "Feature", geometry: { type: "Point", coordinates: [o.lon, o.lat] },
        properties: { id: o.id, r: o.r, c: TC[o.k] || "#73787F", b: bandC(o.r), a: o.approx, w: Math.max(0.12, Math.pow((o.r + 1) / 11, 1.5)) * (now - o.ts > 30 * 86400000 ? 0.4 : 1), nw: o.nw && now - o.nw < 90000 ? 1 : 0 } }; }) };
  }

  /* heat ramp in severity order (Matt t213u: the old dark-red-to-white scale read backwards): calm areas glow steel blue, busier and more
     severe areas pass through amber and orange-red to crimson at the core. Nothing turns white. */
  var HEAT_RAMP = ["interpolate", ["linear"], ["heatmap-density"], 0, "rgba(0,0,0,0)", 0.06, "rgba(79,168,216,0.30)", 0.22, "rgba(79,168,216,0.55)",
    0.40, "rgba(242,169,59,0.72)", 0.62, "rgba(255,90,44,0.86)", 0.82, "rgba(255,31,77,0.94)", 1, "rgba(255,31,77,1)"];
  function HEAT_INT() { var k = st.theme === "hc" ? 1.4 : st.theme === "light" ? 1.15 : 1;
    return ["interpolate", ["linear"], ["zoom"], 0, 0.7 * k, 3, 0.95 * k, 6, 1.5 * k, 9, 1.9 * k, 13, 2.2 * k]; }
  function HEAT_OP() { var k = st.theme === "hc" ? 1 : st.theme === "light" ? 0.95 : 0.9;
    return ["interpolate", ["linear"], ["zoom"], 0, k, 6, k * 0.92, 9, k * 0.7, 11, k * 0.45, 13, k * 0.22, 14, 0]; }

  /* ---------- base style ---------- */
  var F = ["Noto Sans Regular"], FB = ["Noto Sans Bold"];
  function nm() { return ["coalesce", ["get", "name:en"], ["get", "name_en"], ["get", "name"]]; }
  function style() {
    var lbl = "rgba(240,240,250,", halo = "rgba(5,6,10,.92)";
    return {
      version: 8, glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
      projection: { type: "globe" },
      sky: { "sky-color": "#0a0d16", "sky-horizon-blend": 0.6, "horizon-color": "#2a3550", "horizon-fog-blend": 0.7, "fog-color": "#0a0d16", "fog-ground-blend": 0.4,
             "atmosphere-blend": ["interpolate", ["linear"], ["zoom"], 0, 1, 4, 0.85, 7, 0] },
      sources: {
        omt: { type: "vector", url: "https://tiles.openfreemap.org/planet", attribution: "" },
      },
      layers: [
        { id: "bg", type: "background", paint: { "background-color": "#151a27" } },
        { id: "water", type: "fill", source: "omt", "source-layer": "water", paint: { "fill-color": "#04060b", "fill-opacity": 1 } },   /* opaque: the globe's pole caps are filled from the water colour, so a see-through ocean left a visible disc at the top (Matt t196u) */
        { id: "ice", type: "fill", source: "omt", "source-layer": "landcover", filter: ["==", ["get", "subclass"], "glacier"], paint: { "fill-color": "#1a1f2b", "fill-opacity": 0.55 } },
        { id: "park", type: "fill", source: "omt", "source-layer": "park", minzoom: 8, paint: { "fill-color": "#121722", "fill-opacity": 0.7 } },
        { id: "landuse", type: "fill", source: "omt", "source-layer": "landuse", minzoom: 9, filter: ["match", ["get", "class"], ["residential", "commercial", "industrial", "retail"], true, false], paint: { "fill-color": "#151a26", "fill-opacity": 0.6 } },
        { id: "waterway", type: "line", source: "omt", "source-layer": "waterway", minzoom: 7, paint: { "line-color": "#05070d", "line-width": ["interpolate", ["linear"], ["zoom"], 7, 0.5, 14, 2.4] } },
        { id: "building", type: "fill", source: "omt", "source-layer": "building", minzoom: 13, paint: { "fill-color": "#1b2130", "fill-outline-color": "#242b3c", "fill-opacity": ["interpolate", ["linear"], ["zoom"], 13, 0, 14.5, 0.85] } },
        { id: "road-minor", type: "line", source: "omt", "source-layer": "transportation", minzoom: 11, filter: ["match", ["get", "class"], ["minor", "service", "tertiary", "secondary", "street"], true, false],
          layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": "rgba(240,240,250,.09)", "line-width": ["interpolate", ["linear"], ["zoom"], 11, 0.4, 16, 5] } },
        { id: "road-major", type: "line", source: "omt", "source-layer": "transportation", minzoom: 5, filter: ["match", ["get", "class"], ["motorway", "trunk", "primary"], true, false],
          layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": "rgba(240,240,250,.13)", "line-width": ["interpolate", ["linear"], ["zoom"], 5, 0.3, 10, 1.2, 16, 7] } },
        { id: "admin-state", type: "line", source: "omt", "source-layer": "boundary", minzoom: 2.5, filter: ["all", ["==", ["get", "admin_level"], 4], ["!=", ["get", "maritime"], 1]],
          paint: { "line-color": "rgba(240,240,250,.10)", "line-width": ["interpolate", ["linear"], ["zoom"], 3, 0.4, 8, 1.1], "line-dasharray": [3, 2] } },
        { id: "admin-country", type: "line", source: "omt", "source-layer": "boundary", filter: ["all", ["==", ["get", "admin_level"], 2], ["!=", ["get", "maritime"], 1], ["!=", ["get", "disputed"], 1]],
          paint: { "line-color": "rgba(240,240,250,.26)", "line-width": ["interpolate", ["linear"], ["zoom"], 0, 0.5, 5, 1, 10, 1.8] } },
        { id: "road-lbl", type: "symbol", source: "omt", "source-layer": "transportation_name", minzoom: 13,
          layout: { "symbol-placement": "line", "text-field": nm(), "text-font": F, "text-size": 11 }, paint: { "text-color": lbl + ".42)", "text-halo-color": halo, "text-halo-width": 1 } },
        { id: "lbl-country", type: "symbol", source: "omt", "source-layer": "place", minzoom: 1.6, maxzoom: 7, filter: ["==", ["get", "class"], "country"],
          layout: { "text-field": nm(), "text-font": FB, "text-transform": "uppercase", "text-letter-spacing": 0.2, "text-size": ["interpolate", ["linear"], ["zoom"], 1.6, 9, 4, 11.5, 6, 13.5], "text-max-width": 7, "symbol-sort-key": ["coalesce", ["get", "rank"], 9] },
          paint: { "text-color": lbl + ".46)", "text-halo-color": halo, "text-halo-width": 1.3 } },
        { id: "lbl-state", type: "symbol", source: "omt", "source-layer": "place", minzoom: 4, maxzoom: 8, filter: ["==", ["get", "class"], "state"],
          layout: { "text-field": nm(), "text-font": F, "text-transform": "uppercase", "text-letter-spacing": 0.22, "text-size": 9.5, "text-max-width": 8 },
          paint: { "text-color": lbl + ".30)", "text-halo-color": halo, "text-halo-width": 1 } },
        { id: "lbl-city", type: "symbol", source: "omt", "source-layer": "place", minzoom: 3, filter: ["==", ["get", "class"], "city"],
          layout: { "text-field": nm(), "text-font": F, "text-size": ["interpolate", ["linear"], ["zoom"], 3, 10, 8, 13, 12, 15.5], "text-max-width": 8, "symbol-sort-key": ["coalesce", ["get", "rank"], 20],
            "text-variable-anchor": ["top", "bottom", "left", "right"], "text-radial-offset": 0.7 },
          paint: { "text-color": lbl + ".62)", "text-halo-color": halo, "text-halo-width": 1.3, "text-opacity": ["interpolate", ["linear"], ["zoom"], 3, 0.55, 5, 1] } },
        { id: "lbl-town", type: "symbol", source: "omt", "source-layer": "place", minzoom: 7.5, filter: ["==", ["get", "class"], "town"],
          layout: { "text-field": nm(), "text-font": F, "text-size": 11.5, "text-max-width": 8 }, paint: { "text-color": lbl + ".5)", "text-halo-color": halo, "text-halo-width": 1 } },
        { id: "lbl-village", type: "symbol", source: "omt", "source-layer": "place", minzoom: 10.5, filter: ["match", ["get", "class"], ["village", "suburb", "neighbourhood"], true, false],
          layout: { "text-field": nm(), "text-font": F, "text-size": 10.5, "text-max-width": 8 }, paint: { "text-color": lbl + ".4)", "text-halo-color": halo, "text-halo-width": 1 } }
      ]
    };
  }

  /* ---------- map ---------- */
  function boot() {
    tlStart();
    if (!W.maplibregl) { $("m3_count").textContent = "The map could not start in this browser."; veil(false); return; }
    var h = HOME();
    try {
      map = new maplibregl.Map({ container: "m3_map", style: style(), center: h.center, zoom: h.zoom, minZoom: 0.2, maxZoom: 17.5, attributionControl: false,
        maplibreLogo: false, renderWorldCopies: true, fadeDuration: 200, maxPitch: 60, hash: false, dragRotate: true, pitchWithRotate: true, touchPitch: true,
        canvasContextAttributes: { antialias: true } });
    } catch (e) { $("m3_count").textContent = "The map could not start in this browser (WebGL is off)."; veil(false); return; }
    W.__m3x = { sound: function () { return !MA.muted(); }, follow: function () { return st.follow; }, live: function () { return liveInfo; }, card: function () { var c = $("m3_card"); return { acc: c.classList.contains("m3-acc"), col: c.classList.contains("m3-col"), hidden: c.hidden, h: Math.round(c.getBoundingClientRect().height) }; }, audio: function () { return MA.info(); }, alog: function () { return MA.log; }, flog: function () { return followLog; }, pf: function () { return pf; }, klog: function () { return keyLog; },
      theme: function (t) { if (t) setTheme(t); return st.theme; }, santa: function () { return santaInfo(); }, hb: function () { return hbInfo; }, lead: LEAD_MS, fly: FLY_MS };
    W.__m3 = { map: function () { return map; }, pins: function () { var n = 0, f = [].concat(map.querySourceFeatures("pts"), map.querySourceFeatures("fresh")), seen = {}; f.forEach(function (x) { var p = x.properties || {}; if (p.cluster) { var k = "c" + p.cluster_id; if (!seen[k]) { seen[k] = 1; n += p.point_count || 0; } } else { var j = "p" + p.id; if (!seen[j]) { seen[j] = 1; n++; } } }); return n; }, shownIds: function () { return shown.map(function (o) { return o.id; }); }, allRows: function () { return rows.map(function (o) { return { id: o.id, r: o.r, k: o.k, g: o.g, ts: o.ts, lat: o.lat, lon: o.lon }; }); }, setTime: setTime, empty: function () { var e = $("m3_empty"); return { hidden: !e || e.hidden, msg: e ? $("m3_empty_msg").textContent : "", hint: e ? $("m3_empty_hint").textContent : "" }; }, rows: function () { return shown.length; }, inject: function (o) { return injectNew(o); }, state: function () { return st; }, all: function () { return rows.length; }, landed: function () { return landedLog; }, lastFollow: function () { return lastFollowed; }, crit: function (rk) { return W.bnCritTest(rk == null ? 8 : rk); }, sun: function (dt) { var x = sunPos(dt || new Date()); return { lat: x.dec * 180 / Math.PI, lon: x.lon }; }, frameSun: frameSun, poleCol: poleCol, lv: function () { layerVis(); }, card: function (id) { var o = (id && byId[id]) || shown[0]; if (o) openCard([o], 0); return o ? o.id : null; }, snap: function () { return snapUsed; }, warming: function () { return warming; }, rad: function (lat, lon, mi) { st.loc = { lat: +lat, lon: +lon, label: "QA" }; if (mi) st.rad = +mi; drawRad(true); return { lat: +lat, lon: +lon, rad: st.rad }; } };   /* QA hook */
    ldSet(0.18, "Loading map");
    map.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: '<a href="https://openfreemap.org" target="_blank" rel="noopener">OpenFreeMap</a> <a href="https://www.openmaptiles.org/" target="_blank" rel="noopener">&copy; OpenMapTiles</a> Data from <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> · City lights <a href="https://www.earthdata.nasa.gov/engage/open-data-services-software/earthdata-developer-portal/gibs-api" target="_blank" rel="noopener">NASA GIBS</a> (VIIRS Black Marble)' }), "bottom-right");
    setTimeout(function () { var a = d.querySelector(".maplibregl-ctrl-attrib"); if (a) a.classList.remove("maplibregl-compact-show"); }, 50);
    map.on("error", function (e) { if (W.console && e && e.error) console.warn("map:", e.error.message || e.error); });
    map.on("load", function () {
      map.addSource("heat", { type: "geojson", data: fc(shown), buffer: 64 });
      map.addSource("fresh", { type: "geojson", data: fc([]) });
      map.addSource("pts", { type: "geojson", data: fc(shown), cluster: true, clusterRadius: 38, clusterMaxZoom: 9, clusterProperties: { mx: ["max", ["get", "r"]], hi: ["+", ["case", [">=", ["get", "r"], 7], 1, 0]] } });
      map.addSource("rip", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addSource("rad", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      var before = "lbl-country";
      map.addLayer({ id: "heat", type: "heatmap", source: "heat", maxzoom: 14, paint: {
        "heatmap-weight": ["get", "w"],
        "heatmap-intensity": HEAT_INT(),
        "heatmap-radius": ["interpolate", ["exponential", 1.5], ["zoom"], 0, 9, 2, 16, 4, 28, 7, 50, 10, 72],
        "heatmap-opacity": HEAT_OP(),
        "heatmap-color": HEAT_RAMP } }, before);
      map.addLayer({ id: "rad-f", type: "fill", source: "rad", filter: ["==", ["get", "kind"], "fill"], paint: { "fill-color": "rgba(240,240,250,0.04)", "fill-antialias": true } }, before);
      map.addLayer({ id: "rad-l", type: "line", source: "rad", filter: ["==", ["get", "kind"], "line"], paint: { "line-color": "rgba(240,240,250,0.55)", "line-width": 1.4, "line-dasharray": [2, 2], "line-join": "round", "line-cap": "round" } }, before);
      /* clusters */
      map.addLayer({ id: "cl-h", type: "circle", source: "pts", filter: ["has", "point_count"], paint: {
        "circle-color": sevX(["get", "mx"]), "circle-opacity": ["case", [">=", ["get", "mx"], 9], 0.34, 0.2], "circle-blur": 0.6,
        "circle-radius": ["interpolate", ["linear"], ["get", "point_count"], 2, 18, 20, 26, 200, 38] } });
      map.addLayer({ id: "cl", type: "circle", source: "pts", filter: ["has", "point_count"], paint: {
        "circle-color": "rgba(8,10,16,0.9)", "circle-stroke-color": sevX(["get", "mx"]), "circle-stroke-width": 2,
        "circle-radius": ["interpolate", ["linear"], ["get", "point_count"], 2, 12, 20, 16, 200, 23], "circle-pitch-alignment": "map" } });
      map.addLayer({ id: "cl-n", type: "symbol", source: "pts", filter: ["has", "point_count"], layout: { "text-field": ["get", "point_count_abbreviated"], "text-font": FB, "text-size": 11.5, "text-allow-overlap": true },
        paint: { "text-color": "#F0F0FA" } });
      /* pins */
      var R = ["interpolate", ["linear"], ["zoom"], 1, ["+", 3, ["*", 0.32, ["get", "r"]]], 6, ["+", 5, ["*", 0.45, ["get", "r"]]], 12, ["+", 7, ["*", 0.55, ["get", "r"]]]];
      map.addLayer({ id: "pin-h", type: "circle", source: "pts", filter: ["!", ["has", "point_count"]], paint: {
        "circle-color": sevX(["get", "r"]), "circle-blur": 1, "circle-opacity": ["case", ["==", ["get", "nw"], 1], 0.85, [">=", ["get", "r"], 9], 0.75, [">=", ["get", "r"], 7], 0.5, 0.32],
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 1, ["+", 7, ["*", 0.8, ["get", "r"]], ["case", [">=", ["get", "r"], 9], 6, 0]], 6, ["+", 12, ["*", 1.1, ["get", "r"]], ["case", [">=", ["get", "r"], 9], 8, 0]], 12, ["+", 16, ["*", 1.4, ["get", "r"]], ["case", [">=", ["get", "r"], 9], 10, 0]]] } });
      map.addLayer({ id: "pin", type: "circle", source: "pts", filter: ["!", ["has", "point_count"]], paint: {
        "circle-color": ["case", ["==", ["get", "a"], 1], "rgba(5,6,10,0.35)", sevX(["get", "r"])],
        "circle-stroke-color": ["case", ["==", ["get", "a"], 1], sevX(["get", "r"]), PIN_EDGE()], "circle-stroke-width": ["case", ["==", ["get", "a"], 1], 2.2, 1.4],
        "circle-radius": R, "circle-pitch-alignment": "map" } });
      map.addLayer({ id: "pin2-h", type: "circle", source: "fresh", paint: {
        "circle-color": sevX(["get", "r"]), "circle-blur": 1, "circle-opacity": 0.85,
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 1, ["+", 9, ["*", 0.8, ["get", "r"]]], 6, ["+", 14, ["*", 1.1, ["get", "r"]]], 12, ["+", 18, ["*", 1.4, ["get", "r"]]]] } });
      map.addLayer({ id: "pin2", type: "circle", source: "fresh", paint: {
        "circle-color": sevX(["get", "r"]), "circle-stroke-color": "#FFFFFF", "circle-stroke-width": 2,
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 1, ["+", 4, ["*", 0.32, ["get", "r"]]], 6, ["+", 6, ["*", 0.45, ["get", "r"]]], 12, ["+", 8, ["*", 0.55, ["get", "r"]]]], "circle-pitch-alignment": "map" } });
      /* ripples: native circle layer, radius/opacity from each feature's own progress (p 0..1) */
      map.addLayer({ id: "rip", type: "circle", source: "rip", paint: {
        "circle-radius": ["+", 6, ["*", 42, ["get", "p"]]], "circle-color": "rgba(0,0,0,0)", "circle-pitch-alignment": "map",
        "circle-stroke-color": ["get", "c"], "circle-stroke-width": ["-", 2.2, ["*", 1.6, ["get", "p"]]], "circle-stroke-opacity": ["*", 0.85, ["-", 1, ["get", "p"]]] } });
      ready = true; freeSpin(); apply(); layerVis(); applyTheme(st.theme); wire(); veilWhenDrawn(); map.on("rotate", setNeedle); map.on("move", setNeedle); setNeedle();
      if (spin) spinTick();
    });
  }
  function veil(on) { $("m3_veil").classList.toggle("off", !on); d.body.classList.toggle("m3-ready", !on); }
  /* Loading screen (Matt t196u). It stays up until the last-24-hours pins are fetched AND drawn: rows in hand, the base map's tiles loaded and the map idle.
     The bar only moves on real steps. A safety timer (LD_MAX) lets it fade whatever happens, so it can never hang. */
  var LD = { t0: Date.now(), pct: 0, disp: 0, armed: false, done: false, last: "", peak: 0 }, LD_MAX = 13000, LD_MIN = 1500;
  /* Thermal dot-matrix loader (Matt t423u): a 2D canvas (no WebGL, so it never fights MapLibre) of evenly spaced dots in the map-01 orange/red palette.
     Drifting heat clusters, live signal pings and a radar sweep all scale with the real loading fraction. Stops its rAF and drops the canvas when revealed. */
  var TH = { cv: null, cx: null, raf: 0, w: 0, h: 0, dpr: 1, gap: 13, cols: 0, rows: 0, pings: [], nextPing: 0, trail: [], t0: 0, last: 0, on: false };
  var TH_PAL = (function () { var st = [[0, [36, 30, 26, .28]], [.22, [72, 34, 22, .42]], [.42, [118, 50, 28, .55]], [.62, [162, 68, 38, .68]], [.82, [196, 88, 58, .8]], [1, [225, 148, 112, .9]]], out = [];
    for (var i = 0; i <= 11; i++) { var v = i / 11, k = 0; while (k < st.length - 2 && v > st[k + 1][0]) k++; var A = st[k], B = st[k + 1], f = (v - A[0]) / (B[0] - A[0]), c = [];
      for (var q = 0; q < 4; q++) c.push(A[1][q] + (B[1][q] - A[1][q]) * f); out.push("rgba(" + Math.round(c[0]) + "," + Math.round(c[1]) + "," + Math.round(c[2]) + "," + c[3].toFixed(2) + ")"); }
    return out; })();
  function tlSize() {
    var cv = TH.cv; if (!cv) return; TH.dpr = Math.min(W.devicePixelRatio || 1, 3); TH.w = W.innerWidth; TH.h = W.innerHeight;
    cv.width = Math.round(TH.w * TH.dpr); cv.height = Math.round(TH.h * TH.dpr); TH.gap = TH.w < 700 ? 7 : 8;
    TH.cols = Math.ceil(TH.w / TH.gap) + 1; TH.rows = Math.ceil(TH.h / TH.gap) + 1;
  }
  function tlPing(strength) {
    var p = LD.disp, R = 0.2 + 0.38 * p, ang = Math.random() * 6.283, r = (0.08 + Math.sqrt(Math.random()) * R) * 0.5 * Math.max(TH.w, TH.h);
    var x = TH.w / 2 + Math.cos(ang) * r * 1.1, y = TH.h / 2 + Math.sin(ang) * r * 0.8;
    x = Math.max(0, Math.min(TH.w, x)); y = Math.max(0, Math.min(TH.h, y));
    var prev = TH.pings[TH.pings.length - 1]; if (prev && !reduce) TH.trail.push({ x0: prev.x, y0: prev.y, x1: x, y1: y, t: 0 }); if (TH.trail.length > 6) TH.trail.shift();
    TH.pings.push({ x: x, y: y, t: 0, s: strength || 1 }); if (TH.pings.length > 5) TH.pings.shift();
  }
  function tlFrame(now) {
    if (!TH.on) return; TH.raf = requestAnimationFrame(tlFrame);
    if (reduce && now - TH.last < 100) return;
    var dt = Math.min(0.05, (now - (TH.last || now)) / 1000); TH.last = now; var t = (now - TH.t0) / 1000;
    /* displayed fraction eases to the real one, with a slow creep so it never looks frozen between real milestones (never past the next real step) */
    var tgt = Math.min(LD.done ? 1 : 0.985, LD.pct + (LD.done ? 0 : Math.min(0.06, (t - (LD.at || 0)) * 0.012)));
    LD.disp += (tgt - LD.disp) * Math.min(1, dt * 4);
    var p = LD.disp, boost = LD.peak ? Math.max(0, 1 - (now - LD.peak) / 260) : 0;
    var pctEl = TH.pe; var n = Math.round(p * 100); if (TH.shown !== n) { TH.shown = n; if (pctEl) pctEl.textContent = n; var bb = $("m3_vb"); if (bb) bb.style.width = (p * 100).toFixed(1) + "%"; var br = $("m3_vbar"); if (br) br.setAttribute("aria-valuenow", String(n)); }
    if (!reduce) { TH.nextPing -= dt; while (TH.nextPing <= 0) { tlPing(1); TH.nextPing += 1 / (0.35 + 1.4 * p) * (1.0 + Math.random() * 1.2); } }
    else if (!TH.pings.length) { tlPing(.6); }
    var cx = TH.cx, g = TH.gap, dpr = TH.dpr; cx.setTransform(dpr, 0, 0, dpr, 0, 0); cx.fillStyle = "#050507"; cx.fillRect(0, 0, TH.w, TH.h);
    var R = (0.2 + 0.38 * p), halfD = Math.hypot(TH.w, TH.h) / 2, sweep = (t * (reduce ? .15 : .45)) % 6.283;
    var sp = reduce ? .25 : 1; var bl = [];
    for (var k = 0; k < 3; k++) bl.push({ x: TH.w * (0.5 + 0.22 * Math.sin(t * 0.09 * sp * (k + 1) + k * 1.7)), y: TH.h * (0.48 + 0.2 * Math.cos(t * 0.08 * sp * (k + 2) + k * 2.3)), r: (0.12 + 0.04 * k) * Math.max(TH.w, TH.h) });
    var buckets = []; for (var i = 0; i < 12; i++) buckets.push([]);
    for (var pa = TH.pings.length - 1; pa >= 0; pa--) { TH.pings[pa].t += dt; if (TH.pings[pa].t > 3.2) TH.pings.splice(pa, 1); }
    for (var ta = TH.trail.length - 1; ta >= 0; ta--) { TH.trail[ta].t += dt; if (TH.trail[ta].t > 1.6) TH.trail.splice(ta, 1); }
    var spd = Math.max(TH.w, TH.h) * 0.14;
    for (var r = 0; r < TH.rows; r++) {
      var y = r * g;
      for (var c = 0; c < TH.cols; c++) {
        var x = c * g, dx = x - TH.w / 2, dy = y - TH.h / 2, dn = Math.hypot(dx, dy) / halfD;
        var cover = Math.max(0, Math.min(1, (R - dn) / 0.36 + 0.05));
        var h = 0; for (var k2 = 0; k2 < 3; k2++) { var b = bl[k2], ddx = x - b.x, ddy = y - b.y, q = (ddx * ddx + ddy * ddy) / (b.r * b.r); if (q < 9) h += Math.exp(-q); }
        /* slow texture so clusters look organic rather than perfect blobs */
        h *= 0.78 + 0.22 * Math.sin(x * 0.045 + t * 0.7 * sp) * Math.sin(y * 0.05 - t * 0.5 * sp);
        var v = 0.06 + h * cover * (0.22 + 0.48 * p);
        var ang = Math.atan2(dy, dx), da = (sweep - ang + 12.566) % 6.283;
        if (da < 0.5) v += (1 - da / 0.5) * 0.07 * cover;
        for (var pi = 0; pi < TH.pings.length; pi++) {
          var P = TH.pings[pi], px = x - P.x, py = y - P.y, d = Math.sqrt(px * px + py * py), wr = P.t * spd, ring = (d - wr) / (g * 2.2);
          if (d < wr + g * 3 && d > wr - g * 4) v += Math.exp(-ring * ring) * 0.32 * Math.max(0, 1 - P.t / 3.2) * P.s;
          if (d < g * 1.4 && P.t < 1.0) v += (1 - d / (g * 1.4)) * (1 - P.t / 1.0) * 0.5;
        }
        v += boost * 0.15 * cover; if (v < 0.05) v = 0.05; if (v > 0.92) v = 0.92;
        buckets[Math.round(v * 11)].push(x, y);
      }
    }
    for (var L = 0; L < 12; L++) {
      var arr = buckets[L]; if (!arr.length) continue; var rad = g * (0.14 + 0.18 * (L / 11));
      cx.fillStyle = TH_PAL[L]; cx.beginPath();
      for (var m = 0; m < arr.length; m += 2) { cx.moveTo(arr[m] + rad, arr[m + 1]); cx.arc(arr[m], arr[m + 1], rad, 0, 6.2832); }
      cx.fill();
    }
    cx.lineWidth = 1; for (var tr = 0; tr < TH.trail.length; tr++) { var T = TH.trail[tr], al = Math.max(0, 1 - T.t / 1.6) * 0.35; cx.strokeStyle = "rgba(160,70,40," + (al * 0.45).toFixed(3) + ")"; cx.beginPath(); cx.moveTo(T.x0, T.y0); cx.lineTo(T.x0 + (T.x1 - T.x0) * Math.min(1, T.t * 2.5), T.y0 + (T.y1 - T.y0) * Math.min(1, T.t * 2.5)); cx.stroke(); }
  }
  function tlStart() {
    var cv = $("m3_tc"); if (!cv || TH.on) return; TH.cv = cv; TH.cx = cv.getContext("2d"); if (!TH.cx) return; TH.pe = $("m3_vp"); TH.on = true; TH.t0 = performance.now();
    tlSize(); W.addEventListener("resize", tlSize); TH.raf = requestAnimationFrame(tlFrame);
  }
  function tlStop() {
    TH.on = false; if (TH.raf) cancelAnimationFrame(TH.raf); TH.raf = 0; W.removeEventListener("resize", tlSize);
    var cv = TH.cv; if (cv && cv.parentNode) cv.parentNode.removeChild(cv); TH.cv = TH.cx = null; TH.pings = []; TH.trail = [];
  }
  function ldSet(p, label, sub) {
    if (LD.done) return; if (p > LD.pct) { LD.pct = p; LD.at = (performance.now() - TH.t0) / 1000; }
    var l = $("m3_vl"); if (l && label) l.textContent = label;
    if (!TH.on) tlStart();
  }
  function latestRow() { var b = null; shown.forEach(function (o) { if (!b || (o.ts || 0) > (b.ts || 0)) b = o; }); return b; }
  function ldFinish(forced) {
    if (LD.done) return; var wait = Math.max(0, LD_MIN - (Date.now() - LD.t0));
    if (!forced && wait) { setTimeout(function () { ldFinish(false); }, wait); return; }
    var n = shown.length, lt = n ? latestRow() : null;
    /* the camera is already on the newest signal when the loader lifts, so the first thing seen is a populated, tracking globe.
       t483u follow-up: a critical alert (and /map?alertdemo) owns the camera the same way ?story= does. Without this, a late
       veil-lift — common on a wide desktop while the photoreal globe is still loading — jumps to the latest pin and leaves the
       alert card open over the wrong place (Harris TX card, camera over Israel/Gaza at 1440). */
    var critOwns = (typeof critBusyUntil === "number" && Date.now() < critBusyUntil) || (W.BNCrit && W.BNCrit.active && W.BNCrit.active());
    if (lt && map && ready && !st.userMoved && !storyHold && !critOwns) { try { map.jumpTo({ center: [lt.lon, lt.lat] }); lastFollowed = { id: lt.id, lat: lt.lat, lon: lt.lon, loc: lt.loc, at: Date.now() }; } catch (e) {} }
    ldSet(1, "Live");
    LD.pct = 1; LD.done = true; LD.peak = performance.now();
    var cut = forced && !n ? 0 : 280;
    setTimeout(function () {
      veil(false); if (lt && map && ready) { try { ripple(lt); } catch (e) {} }
      setTimeout(tlStop, 460);
    }, cut);
  }
  function ldCheck() {
    if (LD.done || LD.armed || !ready) return;
    /* t489u: the map is revealed only once the photoreal globe has its Earth underlay, stars and night side in hand (LD_MAX still caps the wait) */
    if (W.bnGlobe && !W.bnGlobe.ready()) { if (!LD.gw) { LD.gw = 1; ldSet(0.6, "Loading the Earth and the stars"); W.bnGlobe.onReady(function () { ldCheck(); }); } return; }
    if (!(shown.length > 0 && (loadedOnce || (snapUsed && Date.now() - LD.t0 > 2500)))) return;
    LD.armed = true; var lt = latestRow();
    ldSet(0.78, "Placing live signals");
    setTimeout(function () { ldSet(0.9, "Locking latest signal"); }, 350);
    map.once("idle", function () { requestAnimationFrame(function () { ldFinish(false); }); });
    try { map.triggerRepaint(); } catch (e) {}
    setTimeout(function () { ldFinish(false); }, 4500);
  }
  function veilWhenDrawn() { ldSet(0.42, "Loading map"); ldCheck(); }
  setTimeout(function () { ldFinish(true); }, LD_MAX);
  /* Matt t213u: Heat glow, Pins and City lights are three independent switches. Each one reads only its own state, sets only its own layers,
     and the map is asked to repaint at once (iOS Safari could keep showing the old frame behind the open Filters sheet until the next change). */
  var PIN_LAYERS = ["cl-h", "cl", "cl-n", "pin-h", "pin", "pin2-h", "pin2", "rip"];
  function vis(l, on) { try { if (map.getLayer(l)) map.setLayoutProperty(l, "visibility", on ? "visible" : "none"); } catch (e) {} }
  function layerVis() { if (!ready) return;
    vis("heat", st.heat);
    PIN_LAYERS.forEach(function (l) { vis(l, st.pins); });
    lightsVis(); sunVis(); try { map.triggerRepaint(); } catch (e) {} }
  /* City lights are OFF at first load (the clean dark globe). The Black Marble image is only requested when the user turns them on. */
  function lightsVis() { if (!ready) return;
    if (st.lights && !map.getLayer("lights")) {
      map.addSource("bm", { type: "image", url: "/api/signal/" + ((touch || small()) ? "bm2048.webp" : "bm4096.webp") + "?v=1",
        coordinates: [[-180, 85.0511], [180, 85.0511], [180, -85.0511], [-180, -85.0511]] });
      map.addLayer({ id: "lights", type: "raster", source: "bm", maxzoom: 9, paint: { "raster-saturation": -1, "raster-contrast": 0.35, "raster-brightness-max": 0.92,
        "raster-opacity": ["interpolate", ["linear"], ["zoom"], 0, 0.95, 3.5, 0.9, 5.5, 0.7, 7, 0.45, 9, 0], "raster-fade-duration": 0, "raster-resampling": "linear" } }, "water");
      /* Matt t213u: the Black Marble image is about 10 km a pixel, so zoomed in it turned into a soft blur and then faded out. Past zoom 5 the
         lights are drawn from the vector map itself (towns and cities as glow points, streets and built-up areas as lit lines and fills),
         which stay sharp at every zoom. */
      var LW = "rgba(255,244,228,";
      map.addLayer({ id: "lights-urban", type: "fill", source: "omt", "source-layer": "landuse", minzoom: 8,
        filter: ["match", ["get", "class"], ["residential", "commercial", "industrial", "retail"], true, false],
        paint: { "fill-color": LW + "1)", "fill-opacity": ["interpolate", ["linear"], ["zoom"], 8, 0, 9.5, 0.10, 13, 0.07] } }, "road-lbl");
      map.addLayer({ id: "lights-roads", type: "line", source: "omt", "source-layer": "transportation", minzoom: 5,
        filter: ["match", ["get", "class"], ["motorway", "trunk", "primary", "secondary", "tertiary", "minor", "street"], true, false],
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": ["match", ["get", "class"], ["motorway", "trunk", "primary"], LW + "0.95)", LW + "0.75)"],
          "line-width": ["interpolate", ["linear"], ["zoom"], 5, 0.4, 9, 1.1, 13, 2.4, 16, 5], "line-blur": ["interpolate", ["linear"], ["zoom"], 5, 0.6, 12, 1.4],
          "line-opacity": ["interpolate", ["linear"], ["zoom"], 5, 0, 6.5, 0.55, 9, 0.8, 14, 0.7] } }, "road-lbl");
      map.addLayer({ id: "lights-glow", type: "heatmap", source: "omt", "source-layer": "place", minzoom: 4,
        filter: ["match", ["get", "class"], ["city", "town", "village", "suburb"], true, false],
        paint: { "heatmap-weight": ["match", ["get", "class"], "city", 1, "town", 0.55, 0.25],
          "heatmap-radius": ["interpolate", ["exponential", 1.6], ["zoom"], 4, 6, 7, 16, 10, 34, 14, 70],
          "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 4, 0.6, 10, 1.1],
          "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"], 0, "rgba(0,0,0,0)", 0.2, LW + "0.18)", 0.5, LW + "0.42)", 0.8, LW + "0.7)", 1, LW + "0.9)"],
          "heatmap-opacity": ["interpolate", ["linear"], ["zoom"], 4, 0, 5.5, 0.75, 14, 0.6] } }, "road-lbl");
    }
    ["lights", "lights-urban", "lights-roads", "lights-glow"].forEach(function (l) { vis(l, st.lights); }); }
  function setNeedle() {
    if (!map) return;
    var b = map.getBearing() || 0, n = d.querySelector("#m3_north .m3-needle");
    if (n) n.style.transform = "rotate(" + (-b) + "deg)";
    if (st.northLock && Math.abs(b) > 0.25) { try { map.setBearing(0); } catch (e) {} }
  }
  /* Day/Night sunlight (OFF by default): a terminator shade from the current UTC sun position. */
  function sunPos(date) {
    var d0 = (date.getTime() - Date.UTC(2000, 0, 1, 12)) / 86400000;
    var g = (357.529 + 0.98560028 * d0) * Math.PI / 180;
    var L = (280.459 + 0.98564736 * d0) * Math.PI / 180 + (1.915 * Math.sin(g) + 0.020 * Math.sin(2 * g)) * Math.PI / 180;
    var e = (23.439 - 0.00000036 * d0) * Math.PI / 180;
    var dec = Math.asin(Math.sin(e) * Math.sin(L));
    var ra = Math.atan2(Math.cos(e) * Math.sin(L), Math.cos(L));
    var gmst = (18.697374558 + 24.06570982441908 * d0) % 24; if (gmst < 0) gmst += 24;
    var lon = ra * 180 / Math.PI - gmst * 15;
    lon = ((lon + 540) % 360) - 180;
    return { dec: dec, lon: lon };
  }
  /* Dec 1 2026 (Matt t180u: "Light dark doesn't work"). The old layer only darkened the night side of an already black basemap, so nothing could be seen.
     Now both halves are painted: a lit, brightened day side with a soft specular glow under the sun, a blue twilight band along the terminator,
     and a deepened midnight side. The image is laid out in Web-Mercator rows (what an image source expects), so the line is exact on the
     globe and on the flat map. cosz is the cosine of the angle from the sub-solar point (1 under the sun, 0 on the terminator, -1 at midnight). */
  function sm(a, b, x) { var t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); }
  function paintSun(date) {
    var W2 = 1024, H2 = 512, c = d.createElement("canvas"); c.width = W2; c.height = H2;
    var ctx = c.getContext("2d"), im = ctx.createImageData(W2, H2), sun = sunPos(date || new Date());
    var sd = Math.sin(sun.dec), cd = Math.cos(sun.dec), sl = sun.lon * Math.PI / 180, data = im.data;
    for (var y = 0; y < H2; y++) {
      var lat = Math.atan(Math.sinh(Math.PI * (1 - 2 * (y + 0.5) / H2))), sa = Math.sin(lat) * sd, ca = Math.cos(lat) * cd;
      for (var x = 0; x < W2; x++) {
        var lon = ((x + 0.5) / W2 * 360 - 180) * Math.PI / 180;
        var z = sa + ca * Math.cos(lon - sl), f = sm(-0.075, 0.035, z);           /* 0 night .. 1 day: a crisp but soft-edged terminator */
        var zp = z > 0 ? Math.sqrt(z) : 0;
        /* night: a deep blue-black veil over the (daylit) basemap, so continents stay faintly readable; day: only a gentle sun-angle brightening */
        var na = 0.91, nr = 0.5 * na, ng = 1.5 * na, nb = 6 * na;
        var da = 0.02 + 0.13 * zp, dr = 255 * da, dg = 255 * da, db = 255 * da;
        var A = na + (da - na) * f, R = nr + (dr - nr) * f, G = ng + (dg - ng) * f, B = nb + (db - nb) * f;
        /* specular sheen under the sun: broad soft pool plus a small bright core (white) */
        var q = 1 - z; if (q < 0.5) { var gl = 0.20 * Math.exp(-q / 0.05) + 0.34 * Math.exp(-q / 0.004); R += 255 * gl * (1 - A); G += 255 * gl * (1 - A); B += 255 * gl * (1 - A); A += gl * (1 - A); }
        /* twilight: a narrow dusk band (steel blue into violet) hugging the terminator, strongest just inside the night side */
        var t = (z + 0.03) / 0.045, tw = 0.62 * Math.exp(-t * t);
        if (tw > 0.002) { R += 112 * tw * (1 - A); G += 118 * tw * (1 - A); B += 214 * tw * (1 - A); A += tw * (1 - A); }
        var i = (y * W2 + x) * 4;
        if (A <= 0.001) { data[i + 3] = 0; continue; }
        data[i] = Math.min(255, R / A); data[i + 1] = Math.min(255, G / A); data[i + 2] = Math.min(255, B / A); data[i + 3] = Math.min(255, A * 255);
      }
    }
    ctx.putImageData(im, 0, 0);
    return c.toDataURL("image/png");
  }
  /* The globe's two pole caps (beyond +-85.05 deg, where no map tile or image exists) are painted from the ocean colour and never get the sun image.
     With Day/Night ON that showed as a flat blue disc on top of the globe (Matt t196u "big circle"). A polar fill layer, drawn above the sun image,
     paints each cap the colour the image would give at that pole (night side dark, lit side bright), so the sphere reads as one surface. */
  /* Dec 4 2026 (Matt 1:23 PM, "Circle again", second pass): the cap is the colour the Day/Night image would give the THEME's own pole colour (Antarctic ice over the
     theme land, the theme's Arctic water), at that longitude. It used to composite a fixed daylit ice white, which no longer matches since Day/Night stopped
     repainting the basemap (t513u), so Dark showed a pale disc. Same maths as paintSun, so cap and image meet with no seam. */
  function poleCol(sign, date, lon, base) {
    var sun = sunPos(date || new Date()), la = sign * 85.0511 * Math.PI / 180, sl = sun.lon * Math.PI / 180, lo = (lon || 0) * Math.PI / 180;
    var z = Math.sin(la) * Math.sin(sun.dec) + Math.cos(la) * Math.cos(sun.dec) * Math.cos(lo - sl), f = sm(-0.075, 0.035, z), zp = z > 0 ? Math.sqrt(z) : 0;
    var na = 0.91, da = 0.02 + 0.13 * zp, nr = [0.5 * na, 1.5 * na, 6 * na], A = na + (da - na) * f, P = [0, 0, 0];
    for (var i = 0; i < 3; i++) P[i] = nr[i] * (1 - f) + 255 * da * f;
    var t = (z + 0.03) / 0.045, tw = 0.62 * Math.exp(-t * t), c2 = [112, 118, 214];
    if (tw > 0.002) { for (var j = 0; j < 3; j++) P[j] += c2[j] * tw * (1 - A); A += tw * (1 - A); }
    base = base || poleBase(sign);
    var op = st.theme === "light" ? 0.5 : 1;   /* the sun layer's own raster-opacity for this theme (applyTheme: Standard has a softer night side) */
    return "rgb(" + [0, 1, 2].map(function (k) { return Math.round(Math.min(255, P[k] * op + base[k] * (1 - A * op))); }).join(",") + ")";
  }
  /* Dec 4 2026 (Matt 1:23 PM, "Circle again"): the cap used to be one flat fan that did not match the land around it (a pale or dark disc with a hard edge and a pie slice).
     Now: 16 longitude sectors (a single ring across the antimeridian is dropped by the globe) stacked 8 deep from the Mercator clip toward the equator, each layer a little
     more opaque (1/8, 1/7 ... 1), so the cap colour fades in over ~6 degrees of latitude and the cap itself covers the clip edge row the globe stretches to the pole.
     Colour: with Day/Night ON the sun-lit colour the image gives at that pole; with it OFF the theme's own land (Antarctica: ice over background) or ocean (Arctic). */
  function hex3(h) { h = String(h || "#000").replace("#", ""); if (h.length === 3) h = h.replace(/./g, "$&$&"); return [parseInt(h.substr(0, 2), 16), parseInt(h.substr(2, 2), 16), parseInt(h.substr(4, 2), 16)]; }
  function poleBase(sign) {
    var T = (typeof THEMES !== "undefined" && THEMES[st.theme]) || { bg: "#151a27", water: "#04060b", ice: ["#1a1f2b", 0.55] };
    if (sign > 0) return hex3(T.water);
    var bg = hex3(T.bg), ic = hex3(T.ice[0]), a = T.ice[1];
    return bg.map(function (v, i) { return Math.round(v * (1 - a) + ic[i] * a); });
  }
  function poleTheme(sign) { return "rgb(" + poleBase(sign).join(",") + ")"; }
  function poleData(date) {
    var feats = [], N = 8, NS = 16, CLIP = 85.0511, STEP = 0.75;
    [1, -1].forEach(function (sign) {
      var base = poleBase(sign);
      for (var k = 0; k < N; k++) {
        var lat0 = sign * (CLIP - (N - k) * STEP), lat1 = sign * CLIP, a = 1 / (N - k);      /* outermost layer first and faintest, innermost last and opaque */
        for (var i = 0; i < NS; i++) {
          var lo0 = -180 + 360 * i / NS, lo1 = i === NS - 1 ? 180 : -180 + 360 * (i + 1) / NS;
          var col = st.sun ? poleCol(sign, date, (lo0 + lo1) / 2, base) : poleTheme(sign);
          feats.push({ type: "Feature", properties: { c: col, a: a }, geometry: { type: "Polygon", coordinates: [[[lo0, lat0], [lo1, lat0], [lo1, lat1], [lo0, lat1], [lo0, lat0]]] } });
        }
      }
    });
    return { type: "FeatureCollection", features: feats };
  }
  /* Day/Night ON also lights the basemap itself like the Earth from space (blue ocean, light land, white ice); OFF puts the clean dark globe back exactly. */
  var TONES = [["bg", "background-color", "#151a27", "#8d9a8e"], ["water", "fill-color", "#04060b", "#1f5fa8"], ["water", "fill-opacity", null, 1], ["ice", "fill-color", "#1a1f2b", "#eef4fa"],
    ["ice", "fill-opacity", 0.55, 0.95], ["admin-country", "line-color", "rgba(240,240,250,.26)", "rgba(12,24,44,.55)"], ["admin-state", "line-color", "rgba(240,240,250,.10)", "rgba(12,24,44,.28)"],
    ["park", "fill-color", "#121722", "#6f8a72"], ["landuse", "fill-color", "#151a26", "#9aa49c"]];
  var toneBase = {};
  function dayTone(on) {
    /* Dec 4 2026 (t513u): the map style (Dark / Standard) keeps its own colours with Day/Night on; the night side is the shade layer on top.
       (The old day palette repainted land and water, so Dark and Light looked the same in daylight.) */
    applyTheme(st.theme, true); return;
    if (!on) { applyTheme(st.theme, true); return; }
    TONES.forEach(function (t) { try {
      if (!map.getLayer(t[0])) return; var k = t[0] + t[1];
      if (!(k in toneBase)) toneBase[k] = map.getPaintProperty(t[0], t[1]);
      map.setPaintProperty(t[0], t[1], t[3]); } catch (e) {} });
  }
  var sunTimer = 0;
  /* Dec 4 2026 (Matt, iPad 3:19 AM): the old "Day / Night - Sun over ..." strip was appended to <body> once #m3_keyrow left the page and floated across the middle of the map.
     It is gone: Day/Night is a toggle in the Tools sheet (globe3.js, id g3-sun) and the Sun position is that button's tooltip. Any stale strip is removed here. */
  function sunNote() { var k = $("m3_sunkey"); if (k && k.parentNode) k.parentNode.removeChild(k); }
  function sunVis() {
    if (!ready) return;
    /* t489u: with the photoreal globe (globe3.js) on, Day/Night drives its real-Sun night side (city lights, twilight, glint) instead of this tint */
    if (W.bnGlobe && W.bnGlobe.photo()) { ["sun", "polecap"].forEach(function (l) { if (map.getLayer(l)) map.setLayoutProperty(l, "visibility", "none"); }); W.bnGlobe.sun(!!st.sun); var sk = $("m3_sunkey"); if (sk) sk.hidden = true; return; }
    if (st.sun && !map.getLayer("sun")) {
      var coords = [[-180, 85.0511], [180, 85.0511], [180, -85.0511], [-180, -85.0511]];
      if (!map.getSource("sun")) map.addSource("sun", { type: "image", url: paintSun(), coordinates: coords });
      var before = map.getLayer("lbl-country") ? "lbl-country" : (map.getLayer("heat") ? "heat" : undefined);
      map.addLayer({ id: "sun", type: "raster", source: "sun", paint: { "raster-opacity": 1, "raster-fade-duration": 0, "raster-resampling": "linear" } }, before);
      if (!map.getSource("polecap")) map.addSource("polecap", { type: "geojson", data: poleData() });
      map.addLayer({ id: "polecap", type: "fill", source: "polecap", paint: { "fill-color": ["get", "c"], "fill-opacity": ["get", "a"], "fill-antialias": false } }, before);
      clearInterval(sunTimer);
      sunTimer = setInterval(function () { if (st.sun && map.getSource("sun") && map.getSource("sun").updateImage) { map.getSource("sun").updateImage({ url: paintSun() }); try { map.getSource("polecap").setData(poleData()); } catch (e) {} sunNote(); } }, 60000);
    }
    if (map.getLayer("sun")) map.setLayoutProperty("sun", "visibility", st.sun ? "visible" : "none");
    if (map.getLayer("polecap")) { map.setLayoutProperty("polecap", "visibility", "visible"); try { map.getSource("polecap").setData(poleData()); } catch (e) {} }
    dayTone(!!st.sun);
    sunNote();
  }
  /* turning Day/Night on turns the globe (or the flat map) so the terminator splits the view: day on one side, night on the other */
  function frameSun() {
    if (!ready || !map) return;
    var s = sunPos(new Date()), la = s.dec * 180 / Math.PI, lon = s.lon - (globe ? 70 : 50); lon = ((lon + 540) % 360) - 180;
    userTouched(); hideTip();
    map.flyTo({ center: [lon, Math.max(-32, Math.min(32, la * 0.8))], zoom: globe ? Math.min(Math.max(map.getZoom(), HOME().zoom), 2.4) : Math.max(map.getZoom(), 1.2), pitch: 0, bearing: 0, duration: reduce ? 0 : 1600, essential: true });
  }

  /* auto-spin on the globe until the user touches it */
  function spinTick() {
    if (!spin || !ready || !globe) return;
    if (Date.now() - lastInt < 9000 || map.isMoving() || map.getZoom() > 3.2 || d.hidden || !$("m3_card").hidden || dockOpen() && small()) { setTimeout(spinTick, 1200); return; }
    var c = map.getCenter(); c.lng -= 5.5;
    spinning = true;
    map.easeTo({ center: c, duration: 2000, easing: function (t) { return t; }, essential: false });
    map.once("moveend", function () { spinning = false; setTimeout(spinTick, 0); });
  }
  function userTouched() { lastInt = Date.now(); if (NS && NS.mode === "auto") northTouch(); }

  /* Free spin (Matt t196u). MapLibre's globe drag only moves the centre, so north always stayed up and the globe could never be turned over a pole.
     On the globe a one-finger / left-button drag is now a trackball: the point under the finger follows it, in any direction, past the poles (the
     centre and the bearing are updated together). Right-drag / ctrl-drag, two-finger twist, pinch and wheel stay MapLibre's. Zoomed in close it pans. */
  function spinOrient() {
    var c = map.getCenter(), la = c.lat * Math.PI / 180, lo = c.lng * Math.PI / 180, b = map.getBearing() * Math.PI / 180;
    var f = [Math.cos(la) * Math.cos(lo), Math.cos(la) * Math.sin(lo), Math.sin(la)];
    var n = [-Math.sin(la) * Math.cos(lo), -Math.sin(la) * Math.sin(lo), Math.cos(la)], e = [-Math.sin(lo), Math.cos(lo), 0];
    var u = [n[0] * Math.cos(b) + e[0] * Math.sin(b), n[1] * Math.cos(b) + e[1] * Math.sin(b), n[2] * Math.cos(b) + e[2] * Math.sin(b)];
    return { f: f, u: u, r: [e[0] * Math.cos(b) - n[0] * Math.sin(b), e[1] * Math.cos(b) - n[1] * Math.sin(b), e[2] * Math.cos(b) - n[2] * Math.sin(b)] };
  }
  function cross(a, b) { return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]; }
  function dot(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
  function rot(x, k, ang) { var c = Math.cos(ang), s = Math.sin(ang), kx = cross(k, x), kd = dot(k, x) * (1 - c);
    return [x[0] * c + kx[0] * s + k[0] * kd, x[1] * c + kx[1] * s + k[1] * kd, x[2] * c + kx[2] * s + k[2] * kd]; }
  function spinBy(dx, dy) {
    if (!map || (!dx && !dy)) return;
    if (map.getZoom() > 5.5) { map.panBy([-dx, -dy], { duration: 0 }); return; }
    var R = 512 * Math.pow(2, map.getZoom()) / (2 * Math.PI), ang = Math.hypot(dx, dy) / R, o = spinOrient();
    var v = [o.r[0] * dx - o.u[0] * dy, o.r[1] * dx - o.u[1] * dy, o.r[2] * dx - o.u[2] * dy], vl = Math.hypot(v[0], v[1], v[2]) || 1;
    var k = cross(o.f, [v[0] / vl, v[1] / vl, v[2] / vl]), kl = Math.hypot(k[0], k[1], k[2]) || 1; k = [k[0] / kl, k[1] / kl, k[2] / kl];
    var f2 = rot(o.f, k, -ang), u2 = rot(o.u, k, -ang);
    var la = Math.asin(Math.max(-1, Math.min(1, f2[2]))), lo = Math.atan2(f2[1], f2[0]);
    var n2 = [-Math.sin(la) * Math.cos(lo), -Math.sin(la) * Math.sin(lo), Math.cos(la)], e2 = [-Math.sin(lo), Math.cos(lo), 0];
    var b2 = Math.atan2(dot(u2, e2), dot(u2, n2)) * 180 / Math.PI;
    map.jumpTo({ center: [lo * 180 / Math.PI, Math.max(-84.9, Math.min(84.9, la * 180 / Math.PI))], bearing: b2 });
  }
  function freeSpin() {
    var el = map.getCanvasContainer(), P = null, V = { x: 0, y: 0, t: 0 }, raf = 0;
    try { map.dragPan.disable(); } catch (e) {}
    el.style.touchAction = "none";
    function stop() { if (raf) { cancelAnimationFrame(raf); raf = 0; } }
    el.addEventListener("pointerdown", function (e) {
      if (!globe || (e.pointerType === "mouse" && (e.button !== 0 || e.ctrlKey || e.metaKey))) return;
      stop();
      if (P && P.id !== e.pointerId) { P = null; return; }          /* a second finger: MapLibre's pinch / twist takes over */
      P = { id: e.pointerId, x: e.clientX, y: e.clientY, moved: false }; V = { x: 0, y: 0, t: performance.now() };
    });
    el.addEventListener("pointermove", function (e) {
      if (!P || P.id !== e.pointerId) return;
      var dx = e.clientX - P.x, dy = e.clientY - P.y;
      if (!P.moved && Math.hypot(dx, dy) < 4) return;
      if (!P.moved) { P.moved = true; userTouched(); hideTip(); try { map.stop(); } catch (er) {} try { el.setPointerCapture(e.pointerId); } catch (er) {} }
      P.x = e.clientX; P.y = e.clientY; userTouched();
      var now = performance.now(), dt = Math.max(1, now - V.t); V = { x: dx / dt * 0.6 + V.x * 0.4, y: dy / dt * 0.6 + V.y * 0.4, t: now };
      spinBy(dx, dy);
    });
    function up(e) {
      if (!P || P.id !== e.pointerId) return;
      var moved = P.moved; P = null; if (!moved || reduce) return;
      var vx = V.x, vy = V.y; if (performance.now() - V.t > 90 || Math.hypot(vx, vy) < 0.25) return;
      var last = performance.now();
      (function glide() { var now = performance.now(), dt = now - last; last = now; vx *= Math.pow(0.0025, dt / 1000); vy *= Math.pow(0.0025, dt / 1000);
        if (Math.hypot(vx, vy) < 0.02) { raf = 0; return; } spinBy(vx * dt, vy * dt); userTouched(); raf = requestAnimationFrame(glide); })();
    }
    el.addEventListener("pointerup", up); el.addEventListener("pointercancel", function (e) { if (P && P.id === e.pointerId) P = null; });
    map.on("projectiontransition", function () {});
    W.__m3spin = { by: spinBy, orient: spinOrient };
  }

  /* ---------- ripples ---------- */
  function ripple(o) {
    if (!ready) return;
    var t0 = performance.now();
    ripples.push({ o: o, t0: t0 }, { o: o, t0: t0 + 700 });
    if (!rafOn) { rafOn = true; requestAnimationFrame(rafRip); }
  }
  function rafRip(now) {
    var DUR = reduce ? 900 : 2400, feats = [];
    ripples = ripples.filter(function (x) { return now - x.t0 < DUR; });
    ripples.forEach(function (x) { var p = (now - x.t0) / DUR; if (p < 0) return;
      feats.push({ type: "Feature", geometry: { type: "Point", coordinates: [x.o.lon, x.o.lat] }, properties: { p: 1 - Math.pow(1 - p, 2.2), c: sevC(x.o.r) } }); });
    map.getSource("rip").setData({ type: "FeatureCollection", features: feats });
    if (ripples.length) requestAnimationFrame(rafRip); else { rafOn = false; map.getSource("rip").setData({ type: "FeatureCollection", features: [] }); }
  }
  var toastT = 0, toastN = 0, toastLast = null;
  function toast(o) {
    toastN++; toastLast = o; var el = $("m3_toast");
    el.innerHTML = '<i class="m3-live on"></i><span><b>Live</b> · +' + toastN + " new signal" + (toastN === 1 ? "" : "s") + '</span>' + (toastN === 1 ? '<em>' + esc((o.loc || "").split(",")[0]) + "</em>" : "");   /* t576u: a place only when ONE signal landed; "+28 new signals Turkey" named the last pin for all 28 */
    el.hidden = false; requestAnimationFrame(function () { el.classList.add("on"); });
    clearTimeout(toastT); toastT = setTimeout(function () { el.classList.remove("on"); setTimeout(function () { el.hidden = true; toastN = 0; }, 400); }, 5200);
  }
  function note(a, b) { toastLast = null; toastN = 0; var el = $("m3_toast");
    el.innerHTML = '<i class="m3-live poll"></i><span><b>' + esc(a) + '</b></span><em>' + esc(b || "") + "</em>";
    el.hidden = false; requestAnimationFrame(function () { el.classList.add("on"); });
    clearTimeout(toastT); toastT = setTimeout(function () { el.classList.remove("on"); setTimeout(function () { el.hidden = true; }, 400); }, 4200); }
  var landedLog = [], lastFollowed = null;
  function landed(list) {
    var added = list.filter(Boolean); if (!added.length) return;
    added.forEach(function (o) { landedLog.push({ id: o.id, loc: o.loc, lat: o.lat, lon: o.lon, t: o.t, fs: o.fs, at: Date.now() }); }); if (landedLog.length > 60) landedLog.splice(0, landedLog.length - 60);
    apply();
    var cut = timeCut();
    var tgt = null;
    if (st.follow) added.forEach(function (o) { if (pass(o, null, cut) && (!tgt || o.ts >= tgt.ts)) tgt = o; });   /* the newest pin that passes the filters */
    if (tgt && pipeFlyOff() && !(pipeFly.id && tgt.id === pipeFly.id) && !(typeof critWill === "function" && critWill({ id: tgt.id, r: tgt.r, fs: tgt.fs || tgt.t, t: tgt.t }))) followTo(tgt);   /* a pin that raises the critical alert is flown to by the alert itself at 0 */
    added.forEach(function (o, i) { if (pass(o, null, cut)) setTimeout(function () { ripple(o); toast(o); }, i * 450 + (o === tgt && !reduce ? 900 : 0)); });
    added.forEach(function (o) { if (typeof critFlash === "function") critFlash({ id: o.id, r: o.r, fs: o.fs || o.t, t: o.t, _qa: o._qa, h: o.h, loc: o.loc }); });
    setTimeout(function () { setPts(); }, 95000);   /* new-pin glow fades */
  }
  /* CD-116 (Matt t26u, Dec 6 2026): when the Wire pushes a story (ticker reaches "Pushing to Wire", then the pin lands) the globe flies to THAT pin,
     opens its card, holds ~6 s, then zooms back out and resumes rotation. Independent of the Live Follow switch; never hijacks a touching/dragging
     user. Kill switch: window.BN_M3_PIPEFLY = 0 (or localStorage bn_m3_pipefly = "0"). */
  var pipeFly = { id: "" };
  function pipeFlyOff() { try { return W.BN_M3_PIPEFLY === 0 || localStorage.getItem("bn_m3_pipefly") === "0"; } catch (e) { return W.BN_M3_PIPEFLY === 0; } }
  function pipeFlyGo(id, n) {
    if (pipeFly.id !== id) return;
    var o = byId[id];
    if (!o) { if (n < 16) { if (n === 2 || n === 6 || n === 10) liveWire(); setTimeout(function () { pipeFlyGo(id, n + 1); }, 1000); } else pipeFly.id = ""; return; }
    pipeFly.id = "";
    if (pipeTouching() || !pass(o, null, timeCut())) return;   /* user is on the map, or filtered it out: leave it alone */
    followTo(o, true);
  }
  /* a finger counts as down only while the last map touch is recent (iOS can drop a pointerup, which would otherwise freeze every flight) */
  function pipeTouching() { var q = Date.now() - lastInt; return q < 3500 || (!!NS && NS.down > 0 && q < 15000); }
  /* CD-116c (Dec 6 2026, t30u x3): every pin that reaches the map after the first paint gets ONE flight: globe flies to it, its card opens, holds ~6.5 s, zooms back
     out and the idle spin resumes. A pushed story becomes a pin 20 s to a few minutes after the ticker says Pushed, so this keys on the pin arriving, not on the ticker.
     It does not go through followTo (Live Follow switch, story-link hold, audio and alert guards all live there); only a finger on the map, the kill switch or a
     hidden tab stop it. window.__m3x.pf() shows the last decisions. Kill switch: window.BN_M3_PIPEFLY = 0 (or localStorage bn_m3_pipefly = "0"). */
  var pf = { busyUntil: 0, log: [], n: 0 };
  function pfLog(a, b) { pf.log.push([Date.now() % 1e6, a, b || ""]); if (pf.log.length > 30) pf.log.shift(); }
  function pushFlyDo(o) {
    var z = o.approx ? 4.5 : (small() ? 6.5 : 7.5), tok = ++followTok, tEnd = 0;
    pf.n++; pf.busyUntil = Date.now() + 2600 + 6500 + 3000; pfLog("fly", o.id);
    lastInt = Date.now(); try { hideTip(); } catch (e) {}
    try { MA.stopGlide(); } catch (e) {}
    function open() { if (tok !== followTok) return; try { ripple(o); } catch (e) {} openCard([o], 0); tEnd = Date.now(); pfLog("card", o.id);
      setTimeout(function () { if (tok !== followTok || lastInt > tEnd || (NS && NS.down > 0)) { pfLog("noreturn"); return; }
        try { closeCard(); lastInt = 0; map.easeTo({ zoom: Math.min(map.getZoom(), HOME().zoom), pitch: 0, duration: 1800, essential: true }); pfLog("return"); } catch (e) {} }, +W.BN_M3_PIPEFLY_HOLD || 6500); }
    if (reduce) { map.jumpTo({ center: [o.lon, o.lat], zoom: z }); open(); return; }
    try { MA.followIn(2600); } catch (e) {}
    map.flyTo({ center: [o.lon, o.lat], zoom: Math.max(map.getZoom(), z), pitch: 0, bearing: 0, duration: 2600, essential: true });
    var fin = false; function once() { if (fin) return; fin = true; open(); }
    map.once("moveend", once); setTimeout(once, 3800);
  }
  function pushFlyTick() {
    if (pipeFlyOff() || !ready || !map || !firstLoad || d.hidden) return;
    var now = Date.now(); if (now < pf.busyUntil) return;
    var cut = timeCut(), cand = [], best = null;
    for (var i = rows.length - 1; i >= 0 && i > rows.length - 400; i--) { var o = rows[i];
      if (o.addedAt && !o.pfDone && now - o.addedAt < 120000 && (Date.parse(o.fs || o.t) || 0) > now - 3 * 3600000) cand.push(o); }
    if (!cand.length) return;
    cand.forEach(function (o) { if (pass(o, null, cut) && (!best || o.addedAt >= best.addedAt)) best = o; });
    if (!best) { cand.forEach(function (o) { if (now - o.addedAt > 20000) o.pfDone = 1; }); return; }
    if (pipeTouching()) { if (!pf.waitLogged) { pf.waitLogged = 1; pfLog("wait-touch"); } return; }
    pf.waitLogged = 0; cand.forEach(function (o) { o.pfDone = 1; });
    if (typeof critWill === "function" && critWill({ id: best.id, r: best.r, fs: best.fs || best.t, t: best.t })) { pfLog("crit-owns", best.id); return; }
    try { pushFlyDo(best); } catch (e) { pfLog("err", String(e && e.message || e).slice(0, 80)); }
  }
  setInterval(pushFlyTick, 1500);
  function pipeFlyArm(id) { /* CD-116c: superseded by pushFlyTick (the pin arriving is the trigger) */ }
  /* Follow new pins (off by default): glide the camera (globe or flat) to the newest pin at a zoom where the drop and ripple read clearly */
  function followTo(o, force) {
    if (!ready || !map || (!st.follow && !force) || storyHold) return;
    if (typeof critBusyUntil !== "undefined" && Date.now() < critBusyUntil) return;   /* the critical alert owns the camera until it has flown to its pin */
    if (W.BNCrit && W.BNCrit.active && W.BNCrit.active()) return;
    lastInt = Date.now(); hideTip(); lastFollowed = { id: o.id, lat: o.lat, lon: o.lon, loc: o.loc, at: Date.now() };
    var z = Math.min(Math.max(map.getZoom(), small() ? 4.4 : 5), 8);
    if (W.bnGlobe) { try { W.bnGlobe.prefetch(o.lon, o.lat, z, small() ? 1 : 2); } catch (e) {} }   /* t489u: tiles at the landing spot start loading before the camera leaves */
    function openFollowed() { openCard([o], 0); }
    if (reduce) { map.jumpTo({ center: [o.lon, o.lat], zoom: z }); openFollowed(); return; }
    /* Matt t213u: "1-2-3, then the transition, Oooooh, and the sound stops right as the map stops". Three short pulses over LEAD ms, then a
       flyTo with a fixed duration FLY_MS (MapLibre honours an explicit duration exactly), and a glide scheduled on the audio clock to end at
       start + FLY_MS. moveend is the hard stop: if the camera lands early (or the user grabs the map) the glide fades out in 60 ms. */
    var tok = ++followTok;
    MA.followIn(FLY_MS);
    setTimeout(function () {
      if (tok !== followTok || !map) return;
      followLog.push({ id: o.id, flyAt: Math.round(performance.now()), dur: FLY_MS });
      map.flyTo({ center: [o.lon, o.lat], zoom: z, pitch: st.northLock ? 0 : map.getPitch(), bearing: 0, duration: FLY_MS, essential: true });
      map.once("moveend", function () { if (tok !== followTok) return; followLog.push({ id: o.id, endAt: Math.round(performance.now()) }); MA.stopGlide(); openFollowed();
        if (force) { try { ripple(o); } catch (e) {} var tEnd = Date.now();   /* CD-116: hold a few seconds, then close the card and zoom back out so the idle rotation resumes (not if the user touched the map meanwhile) */
          setTimeout(function () { if (tok !== followTok || lastInt > tEnd || (NS && NS.down > 0)) return; try { closeCard(); lastInt = 0; map.easeTo({ zoom: Math.min(map.getZoom(), HOME().zoom), pitch: 0, duration: 1800, essential: true }); } catch (e) {} }, +W.BN_M3_PIPEFLY_HOLD || 6500); } });
    }, LEAD_MS);
  }
  var followTok = 0, followLog = [], LEAD_MS = 420, FLY_MS = 2600;
  function injectNew(o) { var x = add(Object.assign({ t: new Date().toISOString(), fs: new Date().toISOString(), r: 5, k: "other", src: "QA", prec: "city" }, o), true); landed([x]); return !!x; }

  /* ---------- data ---------- */
  var pending = {}, loadedOnce = false, curV = "", histOn = false, histV = "", histDone = false;
  /* older stories (the Wire archive, backfilled on the preview): one extra read after the first paint, then again until the server says it is complete. No ripple, no toast. */
  function loadHist() {
    fetch("/api/signal/map3?hist=1&v=" + encodeURIComponent(histV), { cache: "no-store" }).then(function (r) { if (!r.ok) throw r.status; return r.json(); }).then(function (j) {
      histDone = !!j.done;
      if (!j.same) {
        histV = j.v || histV; var n = 0;
        fromCols(j.cols, j.rows).forEach(function (o) { o.hist = 1; if (add(o, false)) n++; });
        if (j.counts) counts = Object.assign({}, counts || {}, j.counts);
        if (n) apply();
      }
    }).catch(function () {}).then(function () { if (!histDone) setTimeout(loadHist, 25000); else setTimeout(loadHist, 20 * 60000); });
  }
  function winOf() { return st.time || "24h"; }
  /* Dec 1 2026 (Matt t180u): the Wire can be warming up right after a deploy (the server then says so); retry soon and show "…", never a false empty map. */
  var warmT = 0;
  function setWarm() { warming = !!(counts && counts.warming);
    if (warming) ldSet(0.5, "Loading live signals");
    if (warming && !warmT) warmT = setTimeout(function () { warmT = 0; load(false); }, 8000); }
  /* the last good 24 h read is kept in this browser: a returning visit paints its pins and Type counts at once, before the network answers */
  var SNAP = "bnm3.snap.v1";
  function snapSave(j) { try { if (j.win !== "24h" || (j.counts && j.counts.warming) || !j.rows || j.rows.length < 100) return;
    localStorage.setItem(SNAP, JSON.stringify({ t: Date.now(), cols: j.cols, rows: j.rows })); } catch (e) {} }
  function snapLoad() { try { var x = JSON.parse(localStorage.getItem(SNAP) || "null");
    if (!x || !x.rows || Date.now() - x.t > 36 * 3600000) return;
    fromCols(x.cols, x.rows).forEach(function (o) { add(o, false); }); if (rows.length) { snapUsed = true; apply(); ldSet(0.5, "Loading live signals"); } } catch (e) {} }
  /* one quiet read of every window right after the first paint, so Type chips can answer for 7 days, 30 days and All without another wait */
  function preloadAll() { preT = 0; if (haveWin.all || !loadedOnce) return;
    if (warming) { preT = setTimeout(preloadAll, 8000); return; }
    fetch("/api/signal/map3?win=all&_=" + Math.floor(Date.now() / 20000), { cache: "default" }).then(function (r) { if (!r.ok) throw r.status; return r.json(); }).then(function (j) {
      if (!j || j.same || !j.rows || (j.counts && j.counts.warming)) { preT = setTimeout(preloadAll, 12000); return; }
      fromCols(j.cols, j.rows).forEach(function (o) { add(o, false); });
      if (j.partial) { preT = setTimeout(preloadAll, 8000); apply(); return; }       /* the server is still reading the stored history: ask again */
      haveWin.all = true; apply();
    }).catch(function () { preT = setTimeout(preloadAll, 20000); }); }
  /* tap a Type that has nothing in this window: widen to the nearest window that has it, and say so */
  function widenFor(kind) {
    function has(w) { var c = timeCut(w); return rows.some(function (o) { return o.k === kind && (!c || o.ts >= c) && sevPass(o); }); }
    if (has(st.time)) return;
    var order = ["24h", "7d", "30d", "all"], i0 = Math.max(0, order.indexOf(st.time));
    for (var i = i0 + 1; i < order.length; i++) if (has(order[i])) {
      st.time = order[i]; var lab = { "7d": "7 days", "30d": "30 days", all: "All time" }[order[i]];
      d.querySelectorAll("#m3_time button").forEach(function (x) { x.setAttribute("aria-pressed", String(x.getAttribute("data-v") === st.time)); }); paintTime();
      note("No " + (TL[kind] || kind) + " signals in this window", "Showing " + lab); return; } }
  var haveWin = {};
  function depth(w) { return w === "all" ? 4 : (w === "30d" || w === "30") ? 3 : (w === "7d" || w === "7") ? 2 : 1; }
  function needFetch(w) {
    var d0 = depth(w), max = 0;
    for (var k in haveWin) if (haveWin[k] && depth(k) > max) max = depth(k);
    return d0 > max;
  }
  function load(first, fresh) {
    first = first || !loadedOnce;   /* until one read succeeds, a re-read is the first read (no ripple storm) */
    var win = winOf();
    var q = "?win=" + encodeURIComponent(win) + (first ? "" : "&v=" + encodeURIComponent(curV) + "&_=" + Math.floor(Date.now() / 15000)) + (fresh ? "&fresh=1" : "");
    if (depth(win) > 1) histLoading(true);
    return fetch("/api/signal/map3" + q, { cache: (first && depth(win) < 2) ? "default" : "no-store" }).then(function (r) { if (!r.ok) throw r.status; return r.json(); }).then(function (j) {
      histSeen(j, win);
      if (j.same) { counts = j.counts || counts; setWarm(); return; }
      counts = j.counts || counts; setWarm(); loadedOnce = true; curV = j.v || ""; ldSet(0.6, "Loading live signals"); if (!warming && !j.partial) haveWin[j.win || win] = true; snapSave(j);
      var list = fromCols(j.cols, j.rows), fresh = [];
      list.forEach(function (o) {
        var isNew = !first && !byId[o.id] && (Date.parse(o.fs || o.t) || 0) > Date.now() - 45 * 60000;
        var x = add(o, isNew); if (x && isNew) fresh.push(x);
      });
      if (first || !fresh.length) {
        if (first) { firstLoad = Date.now(); if (typeof critRemember === "function") rows.forEach(critRemember); setTimeout(function () { if (typeof critArm === "function") critArm(); }, 2500); }
        apply(); ldCheck();
      } else landed(fresh);
      if (first && !preT) preT = setTimeout(preloadAll, 3500);
      if (first) setTimeout(liveWire, 1200);
    }).catch(function () { if (first) $("m3_count").textContent = "Signals are loading slowly. Retrying…"; else if (depth(winOf()) > 1) histRetry(8000); });
  }
  /* t446u: 7 days / 30 days / All. The server reads the stored Wire history in the background (cached 5 min); until that read is ready it answers with the
     rows it has and partial:true. The Time chip pulses quietly (never blocks the map), the pins already drawn stay, and the read repeats until it is complete. */
  var histT = 0, histOn2 = false;
  var TLAB = { "1h": "1H", "6h": "6H", "today": "DAY", "24h": "24H", "7d": "7D", "30d": "30D", "all": "ALL" };
  function paintTime() { var l = $("m3_tlab"), b = $("m3_tbtn"); if (!l || !b) return; var v = st.time || "24h"; l.textContent = TLAB[v] || String(v).toUpperCase();
    d.querySelectorAll("#m3_ftime button[data-ft]").forEach(function (x) { x.setAttribute("aria-pressed", String(x.getAttribute("data-ft") === v)); });
    d.querySelectorAll("#m3_time button[data-v]").forEach(function (x) { x.setAttribute("aria-pressed", String(x.getAttribute("data-v") === v)); });
    var on = d.querySelector('#m3_time button[data-v="' + v + '"]'); b.setAttribute("aria-label", "Time window: " + (on ? on.textContent.trim() : v) + ". Tap to change"); b.title = "Time · " + (on ? on.textContent.trim() : v); }
  function setTime(v, fromPop) {
    st.time = v || "24h";
    paintTime();
    if (fromPop) setPop("t", false);
    if (depth(st.time) < 2) { clearTimeout(histT); histT = 0; histLoading(false); }
    apply();   /* audit t589: paint the window from the stories already in memory at once (the pill and Show N agree), then refine when the read lands */
    if (needFetch(st.time)) load(false);
  }
  function histLoading(on) { histOn2 = !!on; setTimeout(emptyState, 0); var el = $("m3_time"), c = $("m3_count"); if (el) { el.classList.toggle("m3-busy", !!on); el.setAttribute("aria-busy", on ? "true" : "false"); } var f2 = $("m3_ftime"); if (f2) { f2.classList.toggle("m3-busy", !!on); f2.setAttribute("aria-busy", on ? "true" : "false"); } if (c) c.classList.toggle("m3-hb", !!on); }
  function histRetry(ms) { clearTimeout(histT); histT = setTimeout(function () { histT = 0; if (depth(winOf()) > 1 && needFetch(winOf())) load(false); else histLoading(false); }, ms); }
  function histSeen(j, win) {
    if (depth(win) < 2 || win !== winOf()) { if (depth(winOf()) < 2) histLoading(false); return; }
    if (j && j.partial) { histLoading(true); histRetry(5000); } else { clearTimeout(histT); histT = 0; histLoading(false); }
  }
  /* Matt t215u/t216u: the Wire and the map stay in sync. The newest located Wire stories (the hub's own place, or its place label
     placed with the offline gazetteer) are read from one shared server snapshot (?live=1, refreshed at most every 5 s): right after
     the first paint, whenever the scanning bar reports a released story, and every 15 s. New pins drop in and Auto-follow flies to them. */
  var liveAfter = "", liveBusy = 0, liveInfo = { polls: 0, rows: 0, added: 0, last: null, stat: null };
  function liveWire() {
    if (liveBusy || !loadedOnce) return; liveBusy = 1; liveInfo.polls++;
    var ac = W.AbortController ? new AbortController() : null, kill = setTimeout(function () { if (ac) ac.abort(); }, 8000);
    fetch("/api/signal/map3?live=1&after=" + encodeURIComponent(liveAfter) + "&_=" + Date.now(), { cache: "no-store", signal: ac ? ac.signal : undefined }).then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
      if (!j || !j.rows) return; liveInfo.stat = j.live || null; liveInfo.rows = j.rows.length;
      var fresh = [], ti = (j.cols || []).indexOf("t"), fi = (j.cols || []).indexOf("fs");
      j.rows.forEach(function (r) { var m = r[ti] > (r[fi] || "") ? r[ti] : (r[fi] || r[ti]); if (m > liveAfter) liveAfter = m; });
      fromCols(j.cols, j.rows).forEach(function (o) {
        if (byId[o.id]) return;
        var isNew = liveInfo.polls > 1 && (Date.parse(o.fs || o.t) || 0) > Date.now() - 45 * 60000;   /* the first read after the paint only fills in, no flights */
        var x = add(o, isNew); if (x && isNew) fresh.push(x); else if (x) liveInfo.added++;
      });
      liveInfo.added += fresh.length; liveInfo.last = Date.now();
      if (fresh.length) landed(fresh); else apply();
    }).catch(function () {}).then(function () { clearTimeout(kill); liveBusy = 0; });
  }
  setInterval(function () { if (!d.hidden) liveWire(); }, 8000);   /* t436u: faster than the 15 s re-read so a released story flies in promptly even when the pipe poll is missed */
  function askIds(ids, delay) {
    ids = ids.filter(function (i) { return !byId[i] && !pending[i]; }); if (!ids.length) return;
    ids.forEach(function (i) { pending[i] = 1; });
    setTimeout(function () {
      fetch("/api/signal/map3?ids=" + encodeURIComponent(ids.slice(0, 60).join(",")), { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (j) {
        var got = fromCols(j.cols, j.rows).map(function (o) { return add(o, true); }); landed(got);
      }).catch(function () {}).then(function () { ids.forEach(function (i) { delete pending[i]; }); });
    }, delay);
  }
  function onRT(ev) {
    if (!ev || ev.reset) { load(false); return; }
    var items = {}; (ev.items || []).forEach(function (x) { items[x.id] = x; });
    var hv = ev.heat || {}, got = [], need = [], m3 = {};
    if (hv.m3 && hv.m3.rows) fromCols(hv.m3.cols, hv.m3.rows).forEach(function (o) { m3[o.id] = o; });
    fromCols(hv.cols, hv.rows).forEach(function (h) {
      var it = items[h.id] || {};
      if (!okLL(h.lat, h.lon) || (h.tier && h.tier !== "exact" && h.tier !== "approx") || !h.place || GENERIC.test(h.place)) { need.push(h.id); return; }
      if (m3[h.id]) { got.push(add(m3[h.id], true)); return; }   /* the server's gated map3 row (headline gate + category), never the raw feed title */
      got.push(add({ id: h.id, lat: h.lat, lon: h.lon, r: h.rank, k: it.k || HEATK[(h.cat || "").toLowerCase()] || "other", g: "", t: h.t, h: it.h || h.title, s: it.s || "",
        loc: h.place, src: h.src, u: h.url, prec: h.prec, fs: h.fs || h.t }, true));
    });
    (ev.new || []).forEach(function (i) { if (!byId[i] && need.indexOf(i) < 0) need.push(i); });
    landed(got);
    if (need.length) { askIds(need.slice(), 6000); setTimeout(function () { askIds(need.slice(), 0); }, 40000); setTimeout(function () { askIds(need.slice(), 0); }, 110000); }
    if (hv.reload) setTimeout(function () { load(false); }, 2000 + Math.random() * 4000);
  }

  /* ---------- hover + tap ---------- */
  function tipHTML(o) {
    return '<div class="m3-tt"><span class="m3-sev ' + band(o.r) + '">' + o.r + '</span><span class="m3-cat"><i style="background:' + esc(TC[o.k]) + '"></i>' + esc(TL[o.k] || "Other") + "</span></div>" +
      "<b>" + esc(o.h) + '</b><p class="m3-tl">' + esc(o.loc) + " · " + esc(ago(o.t)) + "</p>";
  }
  /* same fallback link /wire uses (wire_timeline_static/app.js xIntent): full headline + our story page; the server's tagged link replaces it */
  function xIntent(o) { return "https://x.com/intent/post?text=" + encodeURIComponent(String(o.h || "").slice(0, 240)) + "&url=" + encodeURIComponent("https://blackout.network/wire/" + o.id + "?s=x"); }
  var group = [], gi = 0;
  function openCard(list, i) {
    group = list; gi = i || 0; var o = group[gi]; if (!o) return; hideTip();
    if (small() && dockOpen()) closePops();      /* a phone shows one sheet at a time: the story card takes the screen, the pop-outs come back from their buttons */
    var c = $("m3_card"), href = "/wire/" + encodeURIComponent(o.id);   /* Matt t181u / t421u: our own write-up page only; never show a source or time on the map card */
    var nav = group.length > 1 ? '<div class="m3-step"><button type="button" class="m3-sb" data-s="-1" aria-label="Previous story">&#8249;</button><span>' + (gi + 1) + " of " + group.length + ' here</span><button type="button" class="m3-sb" data-s="1" aria-label="Next story">&#8250;</button></div>' : "";
    var acc = cardAcc(), col = acc && !cardExp();
    var loc = esc(o.loc) + (o.approx ? ' <em>(' + esc((o.prec || "area").toLowerCase()) + " level)</em>" : "");
    c.classList.toggle("m3-acc", acc); c.classList.toggle("m3-col", col);
    c.innerHTML = '<div class="m3-grab" aria-hidden="true"></div><button type="button" class="m3-x m3-cx" aria-label="Close">' + '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>' +
      (acc ? '<button type="button" class="m3-tog" id="m3_tog" aria-controls="m3_more" aria-expanded="' + String(!col) + '" aria-label="' + (col ? "Show the story details" : "Hide the story details") + '"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg></button>' : "") +
      '<div class="m3-tt"><span class="m3-sev ' + band(o.r) + '" title="Severity ' + o.r + ' of 10">' + o.r + '<small>/10</small></span><span class="m3-cat"><i style="background:' + esc(TC[o.k]) + '"></i>' + esc(TL[o.k] || "Other") + "</span>" +
      '<span class="m3-reg">' + esc(RL[o.g] || "") + "</span></div>" +
      '<h2 class="m3-h">' + esc(o.h) + "</h2>" + '<div class="m3-more" id="m3_more"><div class="m3-mi">' +
      '<p class="m3-place"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s7-6.8 7-11.2a7 7 0 1 0-14 0C5 14.2 12 21 12 21z"/><circle cx="12" cy="9.8" r="2.3"/></svg><span>' + loc + "</span></p>" +
      '<div class="m3-act"><a class="m3-read" href="' + esc(href) + '">Read full story<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg></a>' +
      '<button type="button" class="m3-zoomto">Zoom here</button>' +
      '<a class="m3-post" id="m3_post" href="' + esc(o.xu || xIntent(o)) + '" target="_blank" rel="noopener noreferrer">Post on X</a></div>' + nav + "</div></div>";
    c.setAttribute("data-cid", o.id || "");
    c.setAttribute("data-cat", String(TL[o.k] || o.k || "").slice(0, 80));
    c.setAttribute("data-rank", String(o.r || ""));
    c.setAttribute("data-source", String(o.src || "").slice(0, 100));
    c.setAttribute("data-region", String(o.loc || RL[o.g] || "").slice(0, 100));
    try { if (window.bnTrack) window.bnTrack("map_interaction", { action: "pin", story_id: o.id || "", content_category: TL[o.k] || o.k || "", story_rank: o.r || 0, content_source: o.src || "", content_region: o.loc || RL[o.g] || "" }); } catch (e) {}
    c.hidden = false; requestAnimationFrame(function () { c.classList.add("on"); cardClear(); setTimeout(cardClear, 320); });
    /* the summary and the 5-hashtag Post on X link come from the same server code /wire uses; until they arrive the pill already opens X with the full headline and our story link */
    if (!o.s || !o.xu) fetch("/api/signal/map3/item?id=" + encodeURIComponent(o.id)).then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
      if (!j || group[gi] !== o) return;
      if (j.s || j.d) { o.s = o.s || j.s || j.d; var e = $("m3_sum"); if (e) e.textContent = o.s; }
      if (j.xu) { o.xu = j.xu; var a = $("m3_post"); if (a) a.href = j.xu; } }).catch(function () {});
    c.querySelector(".m3-cx").onclick = closeCard;
    var tg = $("m3_tog"); if (tg) { tap1(tg, function () { cardTogAt = Date.now(); setCardExp(c.classList.contains("m3-col")); }); var hh = c.querySelector(".m3-h"); if (hh) hh.onclick = function () { if (c.classList.contains("m3-col")) setCardExp(true); }; }
    c.querySelector(".m3-zoomto").onclick = function () { userTouched(); map.flyTo({ center: [o.lon, o.lat], zoom: Math.max(map.getZoom(), o.approx ? 5 : 10), duration: 1600, essential: true }); };
    c.querySelectorAll(".m3-sb").forEach(function (b) { b.onclick = function () { var n = (gi + (+b.getAttribute("data-s")) + group.length) % group.length; openCard(group, n); }; });
  }
  /* Matt t214u / t421u: on a phone (768 px and narrower) the story sheet is an accordion. New visitors get the compact strip
     (type, headline, chevron); the expanded sheet is only headline, location, and share/action pills — no source or time.
     Expanding or collapsing is remembered (bn_map_card) and applies to every story after it, tapped or auto-followed. */
  var cardTogAt = 0;
  function cardAcc() { return !!(W.matchMedia && W.matchMedia("(max-width:768px)").matches); }
  function cardExp() { try { return localStorage.getItem("bn_map_card") === "1"; } catch (e) { return false; } }
  function setCardExp(on) { try { localStorage.setItem("bn_map_card", on ? "1" : "0"); } catch (e) {}
    var c = $("m3_card"), tg = $("m3_tog"); if (!c) return; c.classList.toggle("m3-col", !on);
    if (tg) { tg.setAttribute("aria-expanded", String(!!on)); tg.setAttribute("aria-label", on ? "Hide the story details" : "Show the story details"); } }
  /* phone: the story sheet rises from the bottom; the buttons it would cover step aside (only while it reaches them) */
  function cardClear() {
    var c = $("m3_card"), a = $("m3_col"), r = $("m3_ctl"); if (!c || !a || !r) return;
    if (!small() || c.hidden || !c.classList.contains("on")) { d.body.classList.remove("m3-cardon"); return; }
    var t = c.getBoundingClientRect().top, bt = Math.max(a.getBoundingClientRect().bottom, r.getBoundingClientRect().bottom);
    d.body.classList.toggle("m3-cardon", t < bt + 10);
  }
  try { if (W.ResizeObserver) new W.ResizeObserver(cardClear).observe($("m3_card")); } catch (e) {}
  W.addEventListener("resize", cardClear);
  function closeCard() { var c = $("m3_card"); c.classList.remove("on"); d.body.classList.remove("m3-cardon"); setTimeout(function () { c.hidden = true; }, 250); }
  var tipFor = null;
  function showTip(o, pt) { var t = $("m3_tip"); if (tipFor !== o) { t.innerHTML = tipHTML(o); tipFor = o; } t.hidden = false;
    var w = t.offsetWidth, h = t.offsetHeight, x = pt.x + 16, y = pt.y - h - 12;
    if (x + w > innerWidth - 12) x = pt.x - w - 16; if (y < 70) y = pt.y + 18; t.style.transform = "translate(" + Math.round(x) + "px," + Math.round(y) + "px)"; }
  function hideTip() { $("m3_tip").hidden = true; tipFor = null; }
  function near(pt) {
    var pad = touch ? 18 : 10, fs = map.queryRenderedFeatures([[pt.x - pad, pt.y - pad], [pt.x + pad, pt.y + pad]], { layers: ["pin", "pin2"] });
    var out = [], s = {}; fs.forEach(function (f) { var o = byId[f.properties.id]; if (o && !s[o.id]) { s[o.id] = 1; out.push(o); } });
    out.sort(function (a, b) { return (b.r - a.r) || (b.ts - a.ts); }); return out;
  }
  function wire() {
    ["dragstart", "zoomstart", "rotatestart", "pitchstart", "wheel", "touchstart", "mousedown"].forEach(function (e) { map.on(e, function (ev) { if (ev && ev.originalEvent) userTouched(); }); });
    if (hover) {
      map.on("mousemove", function (e) {
        var l = near(e.point); map.getCanvas().style.cursor = l.length ? "pointer" : (map.queryRenderedFeatures(e.point, { layers: ["cl"] }).length ? "zoom-in" : "");
        if (l.length) showTip(l[0], e.point); else hideTip(); });
      map.on("mouseout", hideTip);
      map.on("movestart", hideTip);
    }
    /* taps: handled from touchstart/touchend so a tap opens the card even where the browser does not synthesize a click */
    var tp = null, tapAt = 0;
    map.on("touchstart", function (e) { var oe = e.originalEvent; tp = oe && oe.touches && oe.touches.length === 1 ? { x: e.point.x, y: e.point.y, t: Date.now() } : null; });
    map.on("touchmove", function (e) { if (tp && (Math.abs(e.point.x - tp.x) > 9 || Math.abs(e.point.y - tp.y) > 9)) tp = null; });
    map.on("touchend", function (e) { if (!tp || Date.now() - tp.t > 600) { tp = null; return; } var pt = { x: tp.x, y: tp.y }; tp = null; tapAt = Date.now(); pick({ point: pt }); });
    map.on("click", function (e) { if (Date.now() - tapAt < 700) return; pick(e); });
    function pick(e) {
      if (Date.now() - cardTogAt < 650) return;      /* the tap that folded the story sheet must not land on the map under it */
      userTouched();
      var l = near(e.point);
      if (l.length) { openCard(l, 0); return; }
      var cf = map.queryRenderedFeatures([[e.point.x - 6, e.point.y - 6], [e.point.x + 6, e.point.y + 6]], { layers: ["cl"] })[0];
      if (cf) {
        var src = map.getSource("pts"), cid = cf.properties.cluster_id, n = cf.properties.point_count;
        src.getClusterExpansionZoom(cid).then(function (z) {
          if (z > 9.5 || map.getZoom() >= 9) { return src.getClusterLeaves(cid, 60, 0).then(function (lv) {
            openCard(lv.map(function (f) { return byId[f.properties.id]; }).filter(Boolean).sort(function (a, b) { return (b.r - a.r) || (b.ts - a.ts); }), 0); }); }
          map.easeTo({ center: cf.geometry.coordinates, zoom: Math.min(z + 0.3, 16), duration: 900 });
        }).catch(function () {});
        return;
      }
      if (!$("m3_card").hidden) closeCard();
    }
  }

  /* ---------- controls ---------- */
  function seg(id, key, multi) {
    $(id).addEventListener("click", function (e) { var b = e.target.closest("button[data-v]"); if (!b) return;
      if (multi) { st[b.getAttribute("data-v")] = b.getAttribute("aria-pressed") !== "true"; b.setAttribute("aria-pressed", String(st[b.getAttribute("data-v")])); layerVis(); if (b.getAttribute("data-v") === "sun" && st.sun) frameSun(); return; }
      $(id).querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
      st[key] = b.getAttribute("data-v"); if (key === "rad") { st.rad = +st.rad; drawRad(true); }
      apply(); });
  }
  function kindKeys(id, attr) {
    return Array.prototype.map.call(d.querySelectorAll("#" + id + " button[" + attr + "]"), function (x) { return x.getAttribute(attr); }).filter(Boolean);
  }
  function paintKinds() {
    [["m3_types", "data-k", "k", "m3_alltypes"], ["m3_regs", "data-g", "g", "m3_allregs"]].forEach(function (row) {
      var id = row[0], attr = row[1], key = row[2], allId = row[3];
      var keys = kindKeys(id, attr);
      var all = !anyOn(st[key]) || (keys.length && keys.every(function (k) { return !!st[key][k]; }));
      if (all) st[key] = {};
      if ($(id)) $(id).classList.toggle("m3-allon", all);
      var b = $(allId); if (b) b.setAttribute("aria-pressed", String(all));
      d.querySelectorAll("#" + id + " button[" + attr + "]").forEach(function (x) {
        x.setAttribute("aria-pressed", String(all || !!st[key][x.getAttribute(attr)]));
      });
    });
  }
  function chips(id, attr, key) {
    $(id).addEventListener("click", function (e) { var b = e.target.closest("button[" + attr + "]"); if (!b) return; var v = b.getAttribute(attr);
      var keys = kindKeys(id, attr), use = keys;
      if (!anyOn(st[key])) { keys.forEach(function (k) { st[key][k] = k !== v; }); }
      else {
        st[key][v] = !st[key][v];
        var nOn = use.filter(function (k) { return st[key][k]; }).length;
        if (nOn === 0 || nOn === use.length) st[key] = {};
      }
      if (key === "k" && st.k[v]) widenFor(v); apply();
      try { if (window.bnTrack) window.bnTrack("map_interaction", { action: "filter", content_category: key === "k" ? (TL[v] || v || "") : "", content_region: key === "g" ? (RL[v] || v || "") : "" }); } catch (e2) {} });
  }
  function wrapLon(lon) { lon = ((lon + 540) % 360) - 180; return lon === 180 ? -180 : lon; }
  function closeRing(pts) {
    if (!pts.length) return pts;
    var a = pts[0], b = pts[pts.length - 1];
    if (a[0] !== b[0] || a[1] !== b[1]) pts.push(a.slice()); else pts[pts.length - 1] = a.slice();
    return pts;
  }
  function destPt(lat, lon, brg, dr) {
    var p = Math.PI / 180, sinLat = Math.sin(lat * p), cosLat = Math.cos(lat * p), sinDr = Math.sin(dr), cosDr = Math.cos(dr);
    var la = Math.asin(Math.max(-1, Math.min(1, sinLat * cosDr + cosLat * sinDr * Math.cos(brg))));
    var lo = lon * p + Math.atan2(Math.sin(brg) * sinDr * cosLat, cosDr - sinLat * Math.sin(la));
    return [lo / p, la / p];
  }
  function circleRim(lat, lon, mi, n) {
    n = n || 128;
    var R = 3958.8, dr = Math.min(Math.PI - 1e-6, mi / R), pts = [], i, brg, pt, lo, d;
    for (i = 0; i <= n; i++) {
      brg = (i === n) ? 0 : (i / n) * 2 * Math.PI;
      pt = destPt(lat, lon, brg, dr);
      lo = pt[0]; d = lo - lon;
      while (d > 180) { lo -= 360; d -= 360; }
      while (d < -180) { lo += 360; d += 360; }
      pts.push([lo, pt[1]]);
    }
    return closeRing(pts);
  }
  function cutRingAtSeam(pts, seam) {
    var a = [], b = [], i, p, q, t, y, po, qo;
    function over(pt) { return seam === 180 ? pt[0] > 180 : pt[0] < -180; }
    function clip(pt) { return [wrapLon(pt[0]), pt[1]]; }
    for (i = 0; i < pts.length - 1; i++) {
      p = pts[i]; q = pts[i + 1]; po = over(p); qo = over(q);
      (po ? b : a).push(clip(p));
      if (po !== qo) {
        t = (seam - p[0]) / (q[0] - p[0]); y = p[1] + t * (q[1] - p[1]);
        a.push([seam, y]); b.push([seam === 180 ? -180 : 180, y]);
      }
    }
    closeRing(a); closeRing(b);
    return [a, b].filter(function (r) { return r.length >= 4; });
  }
  /* Dec 2 2026 (Matt t366u): geodesic location-radius disc as a complete 360° polygon (exact first=last close, lon unwrapped from the centre, antimeridian split, asin clamped). Fill and outline are separate features so a dateline cut never draws a spoke from the centre. */
  function circleFeatures(lat, lon, mi) {
    var rim = circleRim(lat, lon, mi, 128), minL = Infinity, maxL = -Infinity, i, rings, fills;
    for (i = 0; i < rim.length; i++) { if (rim[i][0] < minL) minL = rim[i][0]; if (rim[i][0] > maxL) maxL = rim[i][0]; }
    if (minL >= -180 && maxL <= 180) rings = [rim];
    else rings = cutRingAtSeam(rim, maxL > 180 ? 180 : -180);
    fills = rings.map(function (ring) { return { type: "Feature", properties: { kind: "fill" }, geometry: { type: "Polygon", coordinates: [ring] } }; });
    var lineGeoms = [];
    rings.forEach(function (ring) {
      var arc = [ring[0].slice()];
      for (i = 1; i < ring.length; i++) {
        if (Math.abs(ring[i][0]) === 180 && Math.abs(ring[i - 1][0]) === 180 && ring[i][0] !== ring[i - 1][0]) {
          if (arc.length > 1) lineGeoms.push(arc);
          arc = [ring[i].slice()];
        } else arc.push(ring[i].slice());
      }
      if (arc.length > 1) lineGeoms.push(arc);
    });
    var lineFeat = lineGeoms.length === 1
      ? { type: "Feature", properties: { kind: "line" }, geometry: { type: "LineString", coordinates: lineGeoms[0] } }
      : { type: "Feature", properties: { kind: "line" }, geometry: { type: "MultiLineString", coordinates: lineGeoms } };
    return fills.concat([lineFeat]);
  }
  function circle(lat, lon, mi) { return circleFeatures(lat, lon, mi)[0]; }
  function drawRad(fly) {
    if (!ready) return;
    map.getSource("rad").setData({ type: "FeatureCollection", features: st.loc ? circleFeatures(st.loc.lat, st.loc.lon, st.rad) : [] });
    if (st.loc && fly) { var z = Math.max(3, Math.min(11, 9.6 - Math.log2(st.rad / 10))); userTouched(); map.flyTo({ center: [st.loc.lon, st.loc.lat], zoom: z, duration: reduce ? 0 : 2200, essential: true }); }
  }
  /* Dec 3 2026 (Matt t466u): a column of individual round buttons down the right edge. Filters (with the countries), Key, Time and the count badge
     each open their own pop-out beside the column, one at a time; Refresh, Hide all, Live Follow and Sound act at once.
     localStorage bn_map_dock_f remembers an open Filters pop-out (desktop and tablet only). */
  var DOCKF_LS = "bn_map_dock_f";
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  var POPS = { f: ["m3_fbtn", "m3_panel"], p: ["m3_placeb", "m3_placesheet"], k: ["m3_keybtn", "m3_key"], t: ["m3_tbtn", "m3_tpop"], s: ["m3_stat", "m3_spop"] };
  function popIs(n) { var e = $(POPS[n][1]); return !!(e && !e.hidden); }
  function dockOpen() { return d.body.classList.contains("m3-don"); }
  function anchorPop(n) {
    if (n !== "t" && n !== "s") return;
    var e = $(POPS[n][1]), b = $(POPS[n][0]); if (!e || !b) return;
    var r = b.getBoundingClientRect(), top = Math.round(r.top + r.height / 2 - 18);
    var hh = e.offsetHeight || 40; e.style.top = Math.max(8, Math.min(top, innerHeight - hh - 12)) + "px";
  }
  function setPop(n, open, quiet) {
    open = !!open; var e = $(POPS[n][1]), b = $(POPS[n][0]); if (!e || !b) return;
    if (open) { for (var o in POPS) if (o !== n && popIs(o)) setPop(o, false, true); setLabels(false);
      try { if (W.bnTools && W.bnTools.close) W.bnTools.close(); } catch (e) {}
      try { if (W.bnMapSheet && W.bnMapSheet.close) W.bnMapSheet.close(); } catch (e) {}
      try { if (W.bnRailTip && W.bnRailTip.hide) W.bnRailTip.hide(); } catch (e) {}
      if (small() && $("m3_card") && !$("m3_card").hidden) closeCard(); }
    b.setAttribute("aria-expanded", String(open));
    e.hidden = !open; e.classList.toggle("on", open);
    if (open) anchorPop(n);
    var any = false; for (var k in POPS) if (popIs(k)) any = true;
    d.body.classList.toggle("m3-don", any); d.body.classList.toggle("m3-fon", popIs("f"));
    if (n === "f" && !quiet) lsSet(DOCKF_LS, open ? "1" : "0");
    if (n === "k") keyLog.push({ open: open, t: Math.round(performance.now()) });
  }
  function closePops(quiet) { for (var n in POPS) if (popIs(n)) setPop(n, false, quiet); }
  function setPanel(open, quiet) { if (!open && !popIs("f")) return; setPop("f", open, quiet); }
  function setDock(open) { if (!open) closePops(); }
  function setKey(open) { if (!open && $("m3_key").hidden) return;
    if (open) { try { if (W.bnTools && W.bnTools.close) W.bnTools.close(); } catch (e) {} try { if (W.bnMapSheet && W.bnMapSheet.close) W.bnMapSheet.close(); } catch (e) {} }
    setPop("k", open); }
  var keyLog = [];

  var UI_LS = "bn_map_hide_all";
  var UI_CHROME = ["m3_col", "m3_panel", "m3_placesheet", "m3_key", "m3_tpop", "m3_spop", "m3_ctl", "m3_card", "m3_hbw", "m3_santab", "m3_toast", "m3_tip"];
  function uiOff() { return d.documentElement.classList.contains("m3-ui-off"); }
  function setUiOff(on, fromUser) {
    on = !!on;
    d.documentElement.classList.toggle("m3-ui-off", on);
    if (d.body) d.body.classList.toggle("m3-ui-off", on);
    var hideb = $("m3_hideall"), showb = $("m3_showall"), i;
    if (hideb) {
      hideb.setAttribute("aria-pressed", on ? "true" : "false");
      hideb.setAttribute("aria-label", on ? "Map menus hidden. Tap Show all to restore them" : "Hide map menus and panels");
    }
    if (showb) {
      showb.setAttribute("aria-hidden", on ? "false" : "true");
      showb.setAttribute("aria-pressed", on ? "true" : "false");
      if ("inert" in showb) showb.inert = !on;
      if (on) showb.removeAttribute("tabindex"); else showb.setAttribute("tabindex", "-1");
    }
    for (i = 0; i < UI_CHROME.length; i++) {
      var el = $(UI_CHROME[i]);
      if (el && "inert" in el) el.inert = on;
    }
    try { localStorage.setItem(UI_LS, on ? "1" : "0"); } catch (e) {}
    if (fromUser) {
      var focusEl = on ? showb : hideb;
      if (focusEl && focusEl.focus) try { focusEl.focus(); } catch (e) {}
    }
    if (map && map.resize) { try { map.resize(); } catch (e) {} }
  }
  function hideAllBtns() {
    var hideb = $("m3_hideall"), showb = $("m3_showall"), saved = false;
    if (hideb) hideb.addEventListener("click", function () { setUiOff(true, true); });
    if (showb) showb.addEventListener("click", function () { setUiOff(false, true); });
    try { saved = localStorage.getItem(UI_LS) === "1"; } catch (e) {}
    setUiOff(saved || uiOff(), false);
  }

  function controls() {
    /* Matt t213u: KEY opens on the first tap, every time. One handler on pointerup and click, de-duplicated, so a touch that iOS does not turn
       into a click (or turns into two) still toggles exactly once. Taps elsewhere close it. */
    tap1($("m3_keybtn"), function () { setKey($("m3_key").hidden); });
    $("m3_keyx").onclick = function () { setKey(false); $("m3_keybtn").focus(); };
    d.addEventListener("pointerdown", function (e) { var t = e.target; if (!t || !t.closest) return;
      [["k", "#m3_key,#m3_keybtn"], ["t", "#m3_tpop,#m3_tbtn"], ["s", "#m3_spop,#m3_stat"], ["p", "#m3_placesheet,#m3_placeb"]].forEach(function (a) { if (popIs(a[0]) && !t.closest(a[1])) setPop(a[0], false); }); });
    $("m3_fbtn").onclick = function () { setPop("f", !popIs("f")); };
    $("m3_placeb").onclick = function () { setPop("p", !popIs("p")); };
    var px = $("m3_placex"); if (px) px.onclick = function () { setPop("p", false); try { $("m3_placeb").focus(); } catch (e) {} };
    $("m3_done").onclick = function () { setPanel(false); };
    $("m3_tbtn").onclick = function () { setPop("t", !popIs("t")); };
    $("m3_stat").onclick = function () { setPop("s", !popIs("s")); };
    var qt = 0; $("m3_q").addEventListener("input", function () { clearTimeout(qt); var v = this.value; qt = setTimeout(function () { st.q = v.trim().slice(0, 80); apply(); }, 160); });
    chips("m3_types", "data-k", "k"); chips("m3_regs", "data-g", "g"); paintKinds();
    d.querySelectorAll("#m3_time button").forEach(function (x) { x.setAttribute("aria-pressed", String(x.getAttribute("data-v") === st.time)); }); paintTime();
    d.querySelectorAll("[data-clear]").forEach(function (b) { b.onclick = function () { var k = b.getAttribute("data-clear"); st[k] = {}; apply(); }; });
    seg("m3_rad", "rad"); layerBtns(); sevPills(); themeBtns(); rail(); santaBtns(); hbStart(); hideAllBtns();
    $("m3_time").addEventListener("click", function (e) {
      var b = e.target.closest("button[data-v]"); if (!b) return;
      setTime(b.getAttribute("data-v") || "24h", true);
    });
    /* Filters Time is single-select and calls setTime directly (never a hidden Time-pop click, which can no-op or leave two pills lit) */
    var ft = $("m3_ftime"); if (ft) ft.addEventListener("click", function (e) { var b = e.target.closest("button[data-ft]"); if (!b) return;
      setTime(b.getAttribute("data-ft") || "24h", false); });
    $("m3_locf").addEventListener("submit", function (e) { e.preventDefault(); var q = $("m3_loc").value.trim(), m = $("m3_locmsg");
      if (!q) { st.loc = null; m.hidden = true; drawRad(false); apply(); return; }
      m.hidden = false; m.textContent = "Finding " + q + "…";
      fetch("/api/wire_tl/geo?q=" + encodeURIComponent(q)).then(function (r) { return r.json(); }).then(function (j) {
        if (!j || !j.ok || !j.place) { m.textContent = (j && j.message) || "We couldn't find that place."; return; }
        st.loc = { lat: +j.place.lat, lon: +j.place.lon, label: j.place.label || q }; m.textContent = "Within " + st.rad + " mi of " + st.loc.label;
        drawRad(true); apply(); if (small()) setPop("p", false);
      }).catch(function () { m.textContent = "Location lookup failed. Try again."; }); });
    var er = $("m3_empty_reset"); if (er) er.onclick = function () { st.k = {}; sevSet([]); st.sevs = {}; if (RKF) RKF.set([], true); apply(); };
    $("m3_clear").onclick = function () {
      st.q = ""; st.k = {}; st.g = {}; st.loc = null; st.time = "24h"; st.sev = ""; st.sevs = {}; if (RKF) RKF.set([], true); $("m3_q").value = ""; $("m3_loc").value = ""; $("m3_locmsg").hidden = true;
      d.querySelectorAll("#m3_types button,#m3_regs button").forEach(function (x) { x.setAttribute("aria-pressed", "false"); });
      [["m3_time", "24h"]].forEach(function (a) { $(a[0]).querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", String(x.getAttribute("data-v") === a[1])); }); }); paintTime();
      drawRad(false); apply(); };
    var pclr = $("m3_placeclear"); if (pclr) pclr.onclick = function () {
      st.q = ""; st.g = {}; st.loc = null; $("m3_q").value = ""; $("m3_loc").value = ""; $("m3_locmsg").hidden = true;
      d.querySelectorAll("#m3_regs button").forEach(function (x) { x.setAttribute("aria-pressed", "false"); });
      drawRad(false); apply(); };
    $("m3_follow").onclick = function () { setFollow(!st.follow); };
    tap1($("m3_followb"), function () { setFollow(!st.follow); });
    /* Dec 4 2026 (Matt t513u): North is a two-state toggle, remembered in localStorage bn_map_north ("auto" / "off", default off).
       Auto: about 1.7 s after the last touch, drag, pinch, twist or wheel (and after any glide has stopped), the bearing eases back to north in 750 ms
       (pitch and centre stay where they are). Any new interaction cancels the ease at once. Off: free rotation, nothing ever snaps. */
    northInit();
    $("m3_zin").onclick = function () { userTouched(); map && map.zoomIn({ duration: 400 }); };
    $("m3_zout").onclick = function () { userTouched(); map && map.zoomOut({ duration: 400 }); };
    function goHome() { if (!map) return; var h = HOME(); lastInt = 0; map.flyTo({ center: h.center, zoom: h.zoom, pitch: 0, bearing: 0, duration: reduce ? 0 : 1800, essential: true }); }
    W.__m3goHome = goHome;
    /* The crosshair is "My location" (Matt t204u: it used to be a silent view reset, so it never asked for location). iOS Safari only prompts when
       getCurrentPosition is called synchronously inside the tap, so it is the first thing this handler does. The view reset lives on the "Whole globe" pill. */
    var meMk = null, locBusy = false;
    function locDone(btn) { locBusy = false; btn.classList.remove("busy"); btn.removeAttribute("aria-busy"); }
    function showMe(lng, lat) {
      var el = d.createElement("div"); el.className = "m3-me"; el.setAttribute("aria-label", "Your location"); el.innerHTML = "<i></i><b></b>";
      if (meMk) meMk.remove(); meMk = new maplibregl.Marker({ element: el, anchor: "center" }).setLngLat([lng, lat]).addTo(map);
    }
    $("m3_reset").onclick = function () {
      var btn = this; if (!map || locBusy) return;
      if (!navigator.geolocation) { note("Location isn't available", "This browser can't share it"); return; }
      locBusy = true; btn.classList.add("busy"); btn.setAttribute("aria-busy", "true");
      var guard = setTimeout(function () { if (locBusy) { locDone(btn); note("Couldn't get your location", "It took too long. Try again"); } }, 14000);
      navigator.geolocation.getCurrentPosition(function (pos) {
        clearTimeout(guard); locDone(btn);
        var lng = pos.coords.longitude, lat = pos.coords.latitude; if (!okLL(lat, lng)) { note("Couldn't get your location", "Unusable position"); return; }
        userTouched(); spin = false; var sp = $("m3_spin"); if (sp) { sp.setAttribute("aria-pressed", "false"); sp.setAttribute("aria-label", "Spin the globe"); }
        try { map.stop(); } catch (e) {}
        showMe(lng, lat); st.userLoc = { lat: lat, lon: lng };
        map.flyTo({ center: [lng, lat], zoom: small() ? 7.6 : 8.6, pitch: 0, bearing: 0, duration: reduce ? 0 : 2200, essential: true });
        note("You are here", "Stories near you");
      }, function (err) {
        clearTimeout(guard); locDone(btn);
        var c = err && err.code;
        if (c === 1) note("Location access denied", "Enable it in Settings");
        else if (c === 3) note("Couldn't get your location", "It took too long. Try again");
        else note("Couldn't get your location", "Location is unavailable");
      }, { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 });
    };
    $("m3_proj").onclick = function () { if (!map) return; globe = !globe; map.setProjection({ type: globe ? "globe" : "mercator" });
      try { if (globe) map.dragPan.disable(); else map.dragPan.enable(); } catch (e) {}
      $("m3_projl").textContent = globe ? "2D" : "3D"; this.setAttribute("aria-label", globe ? "Switch to flat map" : "Switch to 3D globe"); d.body.classList.toggle("m3-flat", !globe);
      if (!globe && map.getZoom() < 1.2) map.easeTo({ zoom: small() ? 0.9 : 1.6, duration: 500 }); if (globe && spin) spinTick(); };
    $("m3_spin").onclick = function () { spin = !spin; this.setAttribute("aria-pressed", String(spin)); this.setAttribute("aria-label", spin ? "Pause the globe spin" : "Spin the globe"); if (spin) { lastInt = 0; spinTick(); } else if (map) map.stop(); };
    $("m3_jump").addEventListener("click", function (e) { var b = e.target.closest("button[data-j]"); if (!b || !map) return; userTouched(); var j = b.getAttribute("data-j");
      if (j === "world") { goHome(); return; } var v = JUMP[j]; map.flyTo({ center: v[0], zoom: small() ? v[1] - 0.6 : v[1], pitch: 0, bearing: 0, duration: reduce ? 0 : 2200, essential: true }); if (small()) closePops(); });
    $("m3_toast").onclick = function () { if (toastLast && map) { userTouched(); map.flyTo({ center: [toastLast.lon, toastLast.lat], zoom: Math.max(map.getZoom(), 5), duration: 1800 }); } };
    d.addEventListener("keydown", function (e) { if (e.key === "Escape") { if (st.labels) setLabels(false); if (!$("m3_key").hidden) setKey(false); else if (!$("m3_card").hidden) closeCard(); else if (dockOpen()) { var ob = null; for (var n in POPS) if (popIs(n)) ob = $(POPS[n][0]); closePops(); try { ob && ob.focus(); } catch (e2) {} } } });
    var sf = false; try { sf = localStorage.getItem(DOCKF_LS) === "1"; } catch (e) {}
    setPanel(sf && !small(), true); paintTime();
  }


  /* ---------- North: Auto / Off (Matt t513u) ---------- */
  var NORTH_LS = "bn_map_north", NORTH_IDLE = +W.BN_M3_NORTH_IDLE || 1700, NORTH_MS = 750;
  var NS = { mode: "auto", t: 0, easing: false, down: 0, last: 0, log: [] };
  function northPaint() {
    var b = $("m3_north"); if (!b) return; var on = NS.mode === "auto";
    b.setAttribute("aria-pressed", String(on));
    b.setAttribute("aria-label", on ? "North: Auto. The map turns back to north when you let go. Tap to turn it off" : "North: Off. The map turns freely. Tap for Auto north");
    b.title = on ? "North: Auto" : "North: Off";
    b.classList.toggle("m3-nauto", on);
  }
  function northEaseNow() {
    if (!map || NS.mode !== "auto") return;
    var br = map.getBearing() || 0;
    if (Math.abs(br) < 0.3) { if (br) map.setBearing(0); return; }
    if (NS.down || (map.isMoving() && !spinning) || (map.isRotating && map.isRotating()) || (Date.now() - NS.last) < NORTH_IDLE - 50) { northArm(400); return; }
    NS.easing = true; NS.log.push({ at: Math.round(performance.now()), from: Math.round(br * 10) / 10 });
    map.easeTo({ bearing: 0, duration: reduce ? 0 : NORTH_MS, easing: function (t) { return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }, essential: true });
    map.once("moveend", function () { NS.easing = false; NS.log.push({ end: Math.round(performance.now()), b: Math.round((map.getBearing() || 0) * 10) / 10 }); });
  }
  function northArm(ms) { clearTimeout(NS.t); if (NS.mode !== "auto") return; NS.t = setTimeout(northEaseNow, ms == null ? NORTH_IDLE : ms); }
  /* every user interaction lands here (userTouched() and the canvas listeners below) */
  function northTouch() { NS.last = Date.now(); if (NS.easing && map) { NS.easing = false; try { map.stop(); } catch (e) {} NS.log.push({ cancel: Math.round(performance.now()) }); } northArm(); }
  function northSet(mode, fromUser) {
    NS.mode = mode === "auto" ? "auto" : "off"; try { localStorage.setItem(NORTH_LS, NS.mode); } catch (e) {}
    northPaint();
    if (NS.mode === "auto") { NS.last = 0; northArm(fromUser ? 0 : 400); } else { clearTimeout(NS.t); }
    if (fromUser) note(NS.mode === "auto" ? "North: Auto" : "North: Off", NS.mode === "auto" ? "Turns back to north when you let go" : "Rotate freely");
  }
  function northInit() {
    var m0 = "auto"; try { m0 = localStorage.getItem(NORTH_LS) === "off" ? "off" : "auto"; } catch (e) {}   /* Matt 10:13 ET: new visitors start on Auto; a saved "off" is respected */
    NS.mode = m0; northPaint();
    var b = $("m3_north"); if (b) tap1(b, function () { userTouched(); northSet(NS.mode === "auto" ? "off" : "auto", true); });
    (function hook(n) {
      if (!map) { if (n < 400) setTimeout(function () { hook(n + 1); }, 50); return; }
      var el = map.getCanvasContainer();
      el.addEventListener("pointerdown", function () { NS.down++; lastInt = Date.now(); northTouch(); }, true);   /* any press also pauses the idle spin */
      var up = function () { NS.down = Math.max(0, NS.down - 1); northTouch(); };
      W.addEventListener("pointerup", up, true); W.addEventListener("pointercancel", up, true);
      el.addEventListener("pointermove", function (e) { if (e.buttons || e.pointerType === "touch") northTouch(); }, true);
      el.addEventListener("wheel", function () { lastInt = Date.now(); northTouch(); }, { passive: true, capture: true });
      el.addEventListener("touchstart", northTouch, { passive: true, capture: true });
      el.addEventListener("touchmove", northTouch, { passive: true, capture: true });
      el.addEventListener("touchend", function (e) { if (!e.touches || !e.touches.length) NS.down = 0; northTouch(); }, { passive: true, capture: true });
      map.on("rotateend", function () { if (NS.mode === "auto" && !NS.easing) northArm(); });
      map.on("moveend", function () { if (NS.mode === "auto" && !NS.easing && Math.abs(map.getBearing() || 0) >= 0.3) northArm(); });
      if (NS.mode === "auto") northArm(800);
    })(0);
    W.__m3north = { state: function () { return { mode: NS.mode, down: NS.down, easing: NS.easing, idle: Date.now() - NS.last, log: NS.log.slice(-8) }; }, set: function (m) { northSet(m, false); } };
  }

  /* ---------- Dec 1 2026 (Matt t213u) controls ---------- */
  function tap1(el, fn) { if (!el) return; var last = 0;
    function go(e) { var now = Date.now(); if (now - last < 450) { if (e && e.type === "click") e.preventDefault(); return; } last = now; fn(e); }
    el.addEventListener("pointerup", function (e) { if (e.pointerType === "mouse" && e.button !== 0) return; go(e); });
    el.addEventListener("click", go); }
  var lyrLog = [];
  function layerBtns() {
    d.querySelectorAll("#m3_lyr button[data-v]").forEach(function (b) { var k = b.getAttribute("data-v");
      b.setAttribute("aria-pressed", String(!!st[k]));
      tap1(b, function () { st[k] = !st[k]; b.setAttribute("aria-pressed", String(st[k])); lyrLog.push(k + ":" + st[k]); layerVis();
        if (k === "sun" && st.sun) frameSun();
        note({ heat: "Heat glow", pins: "Pins", lights: "City lights", sun: "Day/Night" }[k] + (st[k] ? " on" : " off")); }); });
  }
  /* Dec 2 2026 (Matt pt328u): the shared colour-coded 0-10 rank filter (same component, colours and taps as /wire).
     With All on, tapping 7 shows only 7; tap 8 and 9 to add them; tap a lit rank to drop it; the last one off returns to All.
     Pins, the heat glow, clusters and the counts all follow st.sevs through apply(). Kept in the URL as ?ranks=. */
  var RKF = null;
  function sevSet(a) { st.sevs = {}; (a || []).forEach(function (r) { st.sevs[r] = true; }); st.sev = ""; }
  function sevPills() { var g = $("m3_rkf"); if (!g || !W.BNRankFilter) return;
    var a0 = U0 ? U0.ranks : W.BNRankFilter.fromURL(); sevSet(a0);
    RKF = W.BNRankFilter.mount(g, { value: a0, url: false, onChange: function (a) { sevSet(a); apply();
      try { if (window.bnTrack) window.bnTrack("map_interaction", { action: "rank_filter", content_category: a.join(",") || "all" }); } catch (e) {} } });
  }
  function paintFollow() {
    $("m3_follow").setAttribute("aria-checked", String(st.follow));
    $("m3_follow_s").textContent = st.follow ? "On · the map glides to each new pin and opens its story" : "Off · the map stays where you put it";
    var b = $("m3_followb"); if (!b) return;
    b.setAttribute("aria-checked", String(st.follow));
    b.setAttribute("aria-label", st.follow ? "Live Follow is on. Tap to turn it off" : "Live Follow is off. Tap to follow new threats");
  }
  function setFollow(on) { st.follow = !!on; paintFollow();
    try { localStorage.setItem("bn_map_follow", st.follow ? "1" : "0"); } catch (e) {}
    note(st.follow ? "Live Follow on" : "Live Follow off");
  }
  /* Matt t241u: one-tap Sound / Mute, same keys /wire already honours (bn_wire_sound, bn_wire_mute), so the preference is shared. */
  function paintSound() {
    var on = !MA.muted(), b = $("m3_soundb"); if (!b) return;
    b.setAttribute("aria-pressed", String(on));
    b.setAttribute("aria-label", on ? "Sound is on. Tap to mute" : "Sound is muted. Tap to turn it on");
    var lab = b.querySelector(".m3-snd-lab"); if (lab) lab.textContent = on ? "Sound" : "Muted";
  }
  function setSound(on) { MA.setMuted(!on); paintSound(); note(on ? "Sound on" : "Sound muted"); }
  /* rail labels: a "?" at the foot of the rail slides a name out beside every button, then folds them away after 5 s or on the next tap */
  var lblT = 0;
  function setLabels(on) { st.labels = !!on; var c = $("m3_ctl"); if (!c) return; c.classList.toggle("lbl", st.labels); var cc = $("m3_col"); if (cc) cc.classList.toggle("lbl", st.labels); d.body.classList.toggle("m3-lbl", st.labels);
    var b = $("m3_lblb"); if (b) b.setAttribute("aria-expanded", String(st.labels));
    /* the Refresh name sits just left of the Refresh button, in its row, so it never lands on a rail name */
    var rl = d.querySelector(".m3-rlbl"), rb = $("bnm_ref");
    if (rl && rb && st.labels) { var r = rb.getBoundingClientRect(); rl.style.top = Math.round(r.top + r.height / 2) + "px"; rl.style.right = Math.round(innerWidth - r.left + 8) + "px"; rl.hidden = r.width > 70; }   /* the wide button already says REFRESH */
    clearTimeout(lblT); if (st.labels) lblT = setTimeout(function () { setLabels(false); }, +W.BN_M3_LBL_MS || 5000); }
  function rail() {
    tap1($("m3_lblb"), function () { setLabels(!st.labels); });
    d.addEventListener("pointerdown", function (e) { var t = e.target; if (st.labels && !(t && t.closest && t.closest("#m3_lblb"))) setTimeout(function () { setLabels(false); }, 120); }, true);
    /* Matt t219u: Auto-follow is on for a new visitor; turning it off is remembered ("0") */
    var f = true; try { f = localStorage.getItem("bn_map_follow") !== "0"; } catch (e) {}
    st.follow = !!f; paintFollow();
    paintSound();
    tap1($("m3_soundb"), function () { setSound(MA.muted()); });   /* muted() is the current state; setSound(true) turns sound on */
  }
  /* themes: Dark (default), Light, High contrast, Day. Pins, heat, borders and labels are re-coloured for each; the controls keep their dark glass. */
  var LBL_A = { "road-lbl": 0.42, "lbl-country": 0.46, "lbl-state": 0.30, "lbl-city": 0.62, "lbl-town": 0.5, "lbl-village": 0.4 };
  var THEMES = {
    dark: { bg: "#151a27", water: "#04060b", ice: ["#1a1f2b", 0.55], park: "#121722", landuse: "#151a26", waterway: "#05070d", building: "#1b2130",
      rmin: "rgba(240,240,250,.09)", rmaj: "rgba(240,240,250,.13)", ast: "rgba(240,240,250,.10)", aco: "rgba(240,240,250,.26)", acw: 1, lab: "240,240,250", la: 1, halo: "rgba(5,6,10,.92)", hw: 1.3,
      sky: ["#0a0d16", "#2a3550"] },
    light: { bg: "#efefea", water: "#a7c3dc", ice: ["#ffffff", 0.9], park: "#d9e6cf", landuse: "#e7e7e1", waterway: "#a7c3dc", building: "#dcdcd6",
      rmin: "rgba(20,24,32,.10)", rmaj: "rgba(20,24,32,.24)", ast: "rgba(20,24,32,.30)", aco: "rgba(20,24,32,.62)", acw: 1.2, lab: "16,18,24", la: 1.5, halo: "rgba(255,255,255,.95)", hw: 1.4,
      sky: ["#0a0d16", "#1c2333"] },
    hc: { bg: "#202020", water: "#000000", ice: ["#3a3a3a", 1], park: "#202020", landuse: "#262626", waterway: "#000000", building: "#333333",
      rmin: "rgba(255,255,255,.28)", rmaj: "rgba(255,255,255,.5)", ast: "rgba(255,255,255,.6)", aco: "#FFFFFF", acw: 1.8, lab: "255,255,255", la: 9, halo: "#000000", hw: 2,
      sky: ["#000000", "#3a3a3a"] },
    day: { bg: "#8d9a8e", water: "#1f5fa8", ice: ["#eef4fa", 0.95], park: "#6f8a72", landuse: "#9aa49c", waterway: "#1f5fa8", building: "#a9b0aa",
      rmin: "rgba(255,255,255,.35)", rmaj: "rgba(255,255,255,.6)", ast: "rgba(12,24,44,.35)", aco: "rgba(12,24,44,.7)", acw: 1.2, lab: "10,14,22", la: 1.5, halo: "rgba(255,255,255,.9)", hw: 1.5,
      sky: ["#7fa7d6", "#d8e6f5"] } };
  function PIN_EDGE() { return st.theme === "light" || st.theme === "day" ? "rgba(10,12,18,0.85)" : st.theme === "hc" ? "#FFFFFF" : "rgba(240,240,250,0.85)"; }
  function applyTheme(t, keepSun) {
    var T = THEMES[t] || THEMES.dark; if (!map || !map.getLayer || !map.getLayer("bg")) return;
    function pp(l, k, v) { try { if (map.getLayer(l)) map.setPaintProperty(l, k, v); } catch (e) {} }
    var sunOn = false;
    if (!sunOn) { pp("bg", "background-color", T.bg); pp("water", "fill-color", T.water); pp("water", "fill-opacity", 1); pp("ice", "fill-color", T.ice[0]); pp("ice", "fill-opacity", T.ice[1]);
      pp("park", "fill-color", T.park); pp("landuse", "fill-color", T.landuse); pp("admin-state", "line-color", T.ast); pp("admin-country", "line-color", T.aco); }
    pp("waterway", "line-color", T.waterway); pp("building", "fill-color", T.building); pp("road-minor", "line-color", T.rmin); pp("road-major", "line-color", T.rmaj);
    pp("admin-country", "line-width", ["interpolate", ["linear"], ["zoom"], 0, 0.5 * T.acw, 5, 1 * T.acw, 10, 1.8 * T.acw]);
    Object.keys(LBL_A).forEach(function (l) { pp(l, "text-color", "rgba(" + T.lab + "," + Math.min(1, LBL_A[l] * T.la) + ")"); pp(l, "text-halo-color", T.halo); pp(l, "text-halo-width", T.hw); });
    pp("pin", "circle-stroke-color", ["case", ["==", ["get", "a"], 1], sevX(["get", "r"]), PIN_EDGE()]);
    pp("pin", "circle-stroke-width", ["case", ["==", ["get", "a"], 1], t === "hc" ? 3 : 2.2, t === "hc" ? 2 : 1.4]);
    pp("pin2", "circle-stroke-color", t === "light" || t === "day" ? "#0a0c12" : "#FFFFFF");
    pp("heat", "heatmap-opacity", HEAT_OP()); pp("heat", "heatmap-intensity", HEAT_INT());
    pp("sun", "raster-opacity", t === "light" ? 0.5 : 1);   /* Standard: a softer night side so the light map does not turn to a black half */
    var lw = t === "light" || t === "day" ? "rgba(150,88,10," : "rgba(255,244,228,";
    pp("lights-roads", "line-color", ["match", ["get", "class"], ["motorway", "trunk", "primary"], lw + "0.95)", lw + "0.75)"]);
    pp("lights-urban", "fill-color", lw + "1)");
    pp("lights-glow", "heatmap-color", ["interpolate", ["linear"], ["heatmap-density"], 0, "rgba(0,0,0,0)", 0.2, lw + "0.18)", 0.5, lw + "0.42)", 0.8, lw + "0.7)", 1, lw + "0.9)"]);
    pp("rad-l", "line-color", t === "light" || t === "day" ? "rgba(10,12,18,0.7)" : "rgba(240,240,250,0.55)");
    try { map.setSky({ "sky-color": T.sky[0], "sky-horizon-blend": 0.6, "horizon-color": (W.bnGlobe && W.bnGlobe.photo && W.bnGlobe.photo()) ? T.sky[1] : T.sky[0], "horizon-fog-blend": 0.7, "fog-color": T.sky[0], "fog-ground-blend": 0.4,
      "atmosphere-blend": W.bnGlobe ? W.bnGlobe.atmoBlend() : ["interpolate", ["linear"], ["zoom"], 0, 0.12, 4, 0.08, 7, 0] }); } catch (e) {}
    try { map.triggerRepaint(); } catch (e) {}
  }
  function setTheme(t) { if (t === "hc") t = "dark"; if (t === "day") t = "light"; if (!THEMES[t]) t = "dark"; st.theme = t;   /* Dec 4 2026 (t513u): the map styles are Satellite, Dark and Standard (light); old Contrast / Day choices map onto them */
    ["dark", "light", "hc", "day"].forEach(function (x) { d.body.classList.toggle("m3-th-" + x, x === t); });
    d.querySelectorAll("#m3_theme button[data-t]").forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-t") === t)); });
    try { localStorage.setItem("bn_map_theme", t); } catch (e) {}
    if (ready) { applyTheme(t); if (st.sun) dayTone(true); try { if (map.getSource("polecap")) map.getSource("polecap").setData(poleData()); } catch (e) {} }
  }
  function themeBtns() { var g = $("m3_theme"); if (g) g.addEventListener("click", function (e) { var b = e.target.closest("button[data-t]"); if (b) setTheme(b.getAttribute("data-t")); });
    var t = "dark"; try { t = localStorage.getItem("bn_map_theme") || "dark"; } catch (e) {} setTheme(t); }

  /* ---------- the Wire's scanning bar (same pill as /wire #tl_hb, fed by the same /api/wire_tl/pipe) ---------- */
  var hbT = 0, hbCur = 0, hbTgt = 0, hbEta = 900, hbScan = 0, hbSeq = null, hbPW = "", hbPcW = "", hbDurW = "", hbInfo = { polls: 0, ok: 0, stage: "", text: "", p: 0 };
  function hbSetText(s) { var el = $("m3_hb"); if (!el || !s || !s.text) return;
    el.setAttribute("data-stage", s.stage || "");
    el.classList.toggle("scanning", !!(s.scanning || (s.stage && s.stage !== "idle" && s.stage !== "off" && s.stage !== "rejected" && s.stage !== "pushed")));
    var txt = s.text, dot = '<i class="m3-hb-live" aria-hidden="true"></i>';
    ["m3_hb_a", "m3_hb_b"].forEach(function (id) { var x = $(id); if (!x) return; var t = x.querySelector(".m3-hb-t"); if (!t) return;
      if ((t.getAttribute("data-tx") || "") !== txt) { t.setAttribute("data-tx", txt); t.innerHTML = dot + '<span class="m3-hb-tx">' + esc(txt) + "</span>"; } }); }
  /* Dec 2 2026 (Matt t333u: the Heat Map and /wire crashed and reloaded every 20-30 min on iPhone/iPad). The bar was eased in JS: every
     animation frame it rewrote --p and the % label, restarting the clip-path transition and waking every document-wide MutationObserver
     (~120 timers and ~80 frames a second for the life of the tab). Now each value is written only when it changes (once per poll at most)
     and the fill eases on the compositor (transition clip-path var(--hb-dur) = the server's eta). Same as /wire. */
  function hbSetP(p01, ms) { var el = $("m3_hb"); if (!el) return; var p = Math.max(0, Math.min(1, p01)) * 100;
    var pv = p.toFixed(1) + "%", pc = Math.round(p) + "%", dur = Math.max(0, Math.round(ms == null ? 900 : ms)) + "ms"; hbInfo.p = Math.round(p);
    if (dur !== hbDurW) { hbDurW = dur; el.style.setProperty("--hb-dur", dur); }
    if (pv !== hbPW) { hbPW = pv; el.style.setProperty("--p", pv); }
    if (pc !== hbPcW) { hbPcW = pc; ["m3_hb_a", "m3_hb_b"].forEach(function (id) { var x = $(id); if (!x) return; var b = x.querySelector(".m3-hb-pc"); if (b && b.textContent !== pc) b.textContent = pc; }); } }
  function hbAnim(ms) { hbCur = hbTgt; hbSetP(hbTgt, ms == null ? hbEta : ms); }   /* one write; the CSS transition does the easing */
  function hbPaint(s) { if (!s || !s.text) return;
    var p = Math.max(0, Math.min(1, Number(s.p) || 0)), nxt = s.p_next != null ? Math.max(0, Math.min(1, Number(s.p_next))) : p;
    var snap = p + 0.04 < hbCur && p < 0.35;
    hbTgt = Math.max(p, nxt);
    hbEta = Math.max(700, Math.min(4000, ((s.eta_s != null && s.eta_s > 0) ? s.eta_s : 1.1) * 1000));
    hbSetText(s); hbScan = s.scanning ? 1 : 0; hbInfo.stage = s.stage || ""; hbInfo.text = s.text;
    hbAnim(snap ? 250 : hbEta); }
  function hbPoll() { clearTimeout(hbT); if (!$("m3_hb")) return;
    if (d.hidden) { hbT = setTimeout(hbPoll, 4000); return; }
    hbInfo.polls++;
    /* Matt t214u: the bar is the Wire's real state, so it must never freeze on a phone. A stalled request is dropped after 5 s
       (the next poll goes out), the poll restarts the moment the tab or a restored page is shown again, and a feed silent for 12 s says so. */
    var ac = W.AbortController ? new AbortController() : null, kill = setTimeout(function () { if (ac) ac.abort(); }, 5000);
    if (hbOkAt && Date.now() - hbOkAt > 12000) hbSetText({ stage: "reconnecting", text: "Reconnecting to the Wire" });
    fetch("/api/wire_tl/pipe?_=" + Date.now(), { credentials: "same-origin", cache: "no-store", signal: ac ? ac.signal : undefined }).then(function (r) { return r.ok ? r.json() : null; }).then(function (s) {
      if (s && s.stage && s.stage !== "off") { hbInfo.ok++; hbOkAt = Date.now(); hbInfo.at = hbOkAt; hbPaint(s);
        /* a story was just released by the hub: the map re-reads at once so its pin drops in (and Auto-follow flies to it) */
        if (hbSeq != null && s.seq > hbSeq && s.last_id) { pipeFlyArm(s.last_id); liveWire(); setTimeout(liveWire, 1500); setTimeout(liveWire, 4500); load(false); }
        hbSeq = s.seq; }
      else if (s && s.stage === "off") { $("m3_hb").hidden = true; d.body.classList.add("m3-nohb"); }
    }).catch(function () {}).then(function () { clearTimeout(kill); hbT = setTimeout(hbPoll, hbScan ? 800 : 1200); }); }
  var hbOkAt = 0;
  function hbWake() { if (!d.hidden && $("m3_hb") && !$("m3_hb").hidden) { hbPoll(); liveWire(); } }
  function hbStart() { if (W.BN_M3_HB === 0) { var e = $("m3_hb"); if (e) e.hidden = true; d.body.classList.add("m3-nohb"); return; } hbPoll();
    d.addEventListener("visibilitychange", hbWake); W.addEventListener("pageshow", hbWake); W.addEventListener("focus", hbWake); W.addEventListener("online", hbWake); }

  /* ---------- sound (same engine as /wire #415: Web Audio buffers, iOS "playback" session, unlock on every gesture, idle suspend, mute keys) ---------- */
  var MA = (function () {
    var STEMS = { w1: "ptr-womp-1", w2: "ptr-womp-2", w3: "ptr-womp-3", dn: "ptr-womp-down" };
    var SYN = { w1: [125, 185, .20, .73], w2: [160, 235, .20, .79], w3: [205, 305, .21, .86], dn: [275, 135, .34, .85] };
    var AU = { ac: null, buf: {}, src: {}, ab: {}, loading: {}, voices: [], q: [], keep: null, keepT: 0, idle: 0, stuck: 0, lastTry: 0, lastRec: 0, recT: [], plays: 0, glide: null };
    var log = [];
    function muted() { try { if (W.BN_PTR_OFF || W.BN_PTR_MUTE || W.BN_M3_MUTE) return true; var a = localStorage.getItem("bn_wire_sound"); if (a === "0" || a === "off") return true;
      if (localStorage.getItem("bn_wire_mute") === "1") return true; } catch (e) {} return false; }
    function synth(c, k) { var p = SYN[k], sr = c.sampleRate || 44100, n = Math.round(p[2] * sr), b = c.createBuffer(1, n, sr), o = b.getChannelData(0);
      var dn = k === "dn", tau = dn ? .075 : .032, pk = dn ? .09 : .045, dec = dn ? .123 : .08, ph = 0, m = 0, i, t, f, a, s2;
      for (i = 0; i < n; i++) { t = i / sr; f = p[1] + (p[0] - p[1]) * Math.exp(-t / tau); ph += 6.283185307 * f / sr;
        a = (1 - Math.exp(-t / .008)) * (t < pk ? 1 : Math.exp(-(t - pk) / dec)) * Math.min(1, (p[2] - t) / .025);
        s2 = a * (Math.sin(ph) + .3 * Math.sin(2 * ph) + .1 * Math.sin(3 * ph)); o[i] = s2; if (s2 > m) m = s2; else if (-s2 > m) m = -s2; }
      if (m > 0) { var g = p[3] / m; for (i = 0; i < n; i++) o[i] *= g; } return b; }
    function synthAll(c) { Object.keys(STEMS).forEach(function (k) { if (!AU.buf[k]) { try { AU.buf[k] = synth(c, k); AU.src[k] = "synth"; } catch (e) {} } }); }
    function decode(k) { var c = AU.ac; if (!c || !AU.ab[k] || AU.src[k] === "mp3") return;
      function ok(b) { if (b && AU.ac === c) { AU.buf[k] = b; AU.src[k] = "mp3"; } }
      try { var p = c.decodeAudioData(AU.ab[k].slice(0), ok, function () {}); if (p && p.then) p.then(ok).catch(function () {}); } catch (e) {} }
    function prefetch() { Object.keys(STEMS).forEach(function (k) { if (AU.ab[k] || AU.loading[k]) return; AU.loading[k] = 1;
      try { fetch("/audio/" + STEMS[k] + ".mp3?v=4").then(function (r) { if (!r || !r.ok) throw 0; return r.arrayBuffer(); }).then(function (ab) { AU.ab[k] = ab; AU.loading[k] = 0; decode(k); }).catch(function () { AU.loading[k] = 0; }); } catch (e) { AU.loading[k] = 0; } }); }
    function session() { try { var S = navigator.audioSession; if (S && !muted() && S.type !== "playback") S.type = "playback"; } catch (e) {} }
    function ctx() { try { if (AU.ac && AU.ac.state !== "closed") return AU.ac; var AC = W.AudioContext || W.webkitAudioContext; if (!AC) return null;
        session(); var c = AU.ac = new AC(); AU.buf = {}; AU.src = {}; AU.voices = []; synthAll(c); Object.keys(STEMS).forEach(decode);
        try { c.onstatechange = function () { if (AU.ac === c && c.state === "running") flush(); }; } catch (e) {} return c; } catch (e) { return null; } }
    function recOk(now) { AU.recT = AU.recT.filter(function (t) { return now - t < 60000; }); return AU.recT.length < 6; }
    function recreate() { AU.recT.push(Date.now()); var o = AU.ac; AU.ac = null; AU.q = []; try { if (o && o.state !== "closed" && o.close) o.close().catch(function () {}); } catch (e) {} return ctx(); }
    function kick(c) { try { var z = c.createBuffer(1, 1, 22050), s2 = c.createBufferSource(); s2.buffer = z; s2.connect(c.destination); s2.start(0); } catch (e) {} }
    function resume(c) { try { var p = c.resume(); if (p && p.then) p.then(flush, function () {}); } catch (e) {} }
    function wake() { if (muted()) return null; var c = ctx(); if (!c) return null;
      if (c.state === "running") { AU.stuck = 0; AU.lastTry = 0; return c; }
      if (AU.idle && c.state === "suspended") { AU.idle = 0; AU.stuck = 0; AU.lastTry = 0; session(); resume(c); return c; }
      var now = Date.now(); if (AU.lastTry && now - AU.lastTry >= 700) { AU.stuck++; AU.lastTry = now; } else if (!AU.lastTry) AU.lastTry = now;
      if (recOk(now) && ((c.state === "interrupted" && now - AU.lastRec > 1500) || AU.stuck >= 3)) { AU.lastRec = now; AU.stuck = 0; AU.lastTry = now; c = recreate(); if (!c) return null; }
      session(); resume(c); kick(c); return c; }
    ["touchstart", "touchend", "pointerdown", "pointerup", "mousedown", "click", "keydown"].forEach(function (ev) { d.addEventListener(ev, function () { try { wake(); } catch (e) {} }, { passive: true, capture: true }); });
    W.addEventListener("wheel", function () { try { wake(); } catch (e) {} }, { passive: true, capture: true });
    function revive() { if (d.visibilityState === "hidden") return; var c = AU.ac; if (!c) return; if (c.state === "closed") ctx(); else if (c.state !== "running" && !AU.idle) resume(c); }
    d.addEventListener("visibilitychange", revive); W.addEventListener("pageshow", revive);
    setTimeout(function () { if (!muted()) { ctx(); prefetch(); } }, 0);
    var IDLE_MS = +W.BN_PTR_IDLE_MS || 8000;
    function idleSoon() { clearTimeout(AU.idleT); AU.idleT = setTimeout(function () { var c = AU.ac; if (!c || c.state !== "running") return;
      if (AU.voices.length || AU.keep || AU.glide) { idleSoon(); return; } AU.idle = 1; try { var p = c.suspend(); if (p && p.catch) p.catch(function () {}); } catch (e) {} }, IDLE_MS); }
    function keep(on) { clearInterval(AU.keepT);
      if (!on) { if (AU.keep) { var k = AU.keep; AU.keep = null; try { k.g.gain.value = 0; k.o.stop(0); } catch (e) {} } idleSoon(); return; }
      var c = AU.ac; if (c && !AU.keep) { try { var o = c.createOscillator(), g = c.createGain(); o.frequency.value = 30; g.gain.value = .0002; o.connect(g); g.connect(c.destination); o.start(0); AU.keep = { o: o, g: g }; } catch (e) {} }
      AU.keepT = setInterval(function () { var c2 = AU.ac; if (!c2) return; if (c2.state !== "running") resume(c2); }, 400); }
    function start(k, c, when) { try { var b = AU.buf[k]; if (!b) { synthAll(c); b = AU.buf[k]; }
        var s2 = c.createBufferSource(), g = c.createGain(); s2.buffer = b; s2.connect(g); g.connect(c.destination);
        var v = { s: s2, g: g, k: k }; AU.voices.push(v); s2.onended = function () { var i = AU.voices.indexOf(v); if (i >= 0) AU.voices.splice(i, 1); try { s2.disconnect(); g.disconnect(); } catch (e) {} };
        s2.start(when); AU.plays++; log.push({ k: k, at: +when.toFixed(3), now: +c.currentTime.toFixed(3), src: AU.src[k] || "", t: Math.round(performance.now()) }); idleSoon(); return true; } catch (e) { return false; } }
    function flush() { var c = AU.ac; if (!c || c.state !== "running" || !AU.q.length) return; var q = AU.q; AU.q = []; var now = Date.now();
      q.forEach(function (e) { if (muted() || now - e.t0 > e.ttl) return; if (e.fn) e.fn(c); else start(e.k, c, c.currentTime + (e.off || 0)); }); }
    function withCtx(fn, ttl) { if (muted()) { log.push({ k: "muted", t: Math.round(performance.now()) }); return false; }
      var c = ctx(); if (!c) return false;
      if (c.state !== "running") { AU.idle = 0; resume(c); if (c.state !== "running") { AU.q.push({ fn: fn, t0: Date.now(), ttl: ttl || 6000 }); if (AU.q.length > 12) AU.q.shift(); return false; } }
      fn(c); return true; }
    function play(k) { try { return withCtx(function (c) { start(k, c, c.currentTime); }, k === "dn" ? 15000 : 6000); } catch (e) { return false; } }
    /* Auto-follow: pulses at 0 / 140 / 280 ms (the 1-2-3), then a glide that starts with the flight (LEAD_MS) and is scheduled to end exactly
       FLY_MS later on the audio clock. If the context only wakes part-way, the glide still ends on time (it starts late and shorter). */
    function followIn(dur) { var t0 = performance.now(), lead = LEAD_MS / 1000, D = dur / 1000;
      try { withCtx(function (c) { var late = (performance.now() - t0) / 1000, base = c.currentTime - late;
        ["w1", "w2", "w3"].forEach(function (k, i) { var at = base + i * 0.14; if (at >= c.currentTime - 0.02) start(k, c, Math.max(c.currentTime, at)); });
        glide(c, base + lead, base + lead + D); }, 3000); } catch (e) {} }
    function glide(c, t0, t1) { stopGlide(true);
      var now = c.currentTime, a = Math.max(now, t0); if (t1 - a < 0.15) return;
      try { var o = c.createOscillator(), o2 = c.createOscillator(), f = c.createBiquadFilter(), g = c.createGain();
        o.type = "sine"; o2.type = "triangle"; f.type = "lowpass"; f.Q.value = 0.7;
        o.frequency.setValueAtTime(240, a); o.frequency.exponentialRampToValueAtTime(118, t1);
        o2.frequency.setValueAtTime(361, a); o2.frequency.exponentialRampToValueAtTime(176, t1);
        f.frequency.setValueAtTime(2400, a); f.frequency.exponentialRampToValueAtTime(520, t1);
        var g2 = c.createGain(); g2.gain.value = 0.22; o2.connect(g2); g2.connect(f); o.connect(f); f.connect(g); g.connect(c.destination);
        g.gain.setValueAtTime(0.0001, a); g.gain.exponentialRampToValueAtTime(0.42, a + Math.min(0.28, (t1 - a) * 0.25));
        g.gain.setValueAtTime(0.42, Math.max(a + 0.3, t1 - 0.45)); g.gain.exponentialRampToValueAtTime(0.0001, t1); g.gain.setValueAtTime(0, t1 + 0.005);
        o.start(a); o2.start(a); o.stop(t1 + 0.02); o2.stop(t1 + 0.02);
        var v = AU.glide = { o: o, o2: o2, g: g, t0: a, t1: t1 };
        o.onended = function () { if (AU.glide === v) AU.glide = null; try { o.disconnect(); o2.disconnect(); f.disconnect(); g.disconnect(); g2.disconnect(); } catch (e) {} idleSoon(); };
        log.push({ k: "glide", at: +a.toFixed(3), end: +t1.toFixed(3), now: +now.toFixed(3), t: Math.round(performance.now()) });
      } catch (e) {} }
    function stopGlide(silent) { var v = AU.glide, c = AU.ac; if (!v || !c) return; AU.glide = null;
      var now = c.currentTime; if (!silent) log.push({ k: "stop", now: +now.toFixed(3), end: +v.t1.toFixed(3), early: +(v.t1 - now).toFixed(3), t: Math.round(performance.now()) });
      if (now >= v.t1) return;
      try { v.g.gain.cancelScheduledValues(now); v.g.gain.setValueAtTime(Math.max(0.0001, v.g.gain.value), now); v.g.gain.exponentialRampToValueAtTime(0.0001, now + 0.06);
        v.o.stop(now + 0.07); v.o2.stop(now + 0.07); } catch (e) {} }
    function setMuted(on) {
      try { if (on) { localStorage.setItem("bn_wire_sound", "0"); localStorage.setItem("bn_wire_mute", "1"); }
        else { localStorage.setItem("bn_wire_sound", "1"); localStorage.setItem("bn_wire_mute", "0"); } } catch (e) {}
      if (on) {
        AU.q = []; stopGlide(true); keep(false);
        AU.voices.slice().forEach(function (v) { try { v.g.gain.value = 0; v.s.stop(0); } catch (e) {} });
        AU.voices = [];
        try { if (AU.ac && AU.ac.state === "running") AU.ac.suspend(); AU.idle = 1; } catch (e) {}
      } else { AU.idle = 0; wake(); prefetch(); }
    }
    function info() { var c = AU.ac; return { state: c ? c.state : "none", src: AU.src, plays: AU.plays, queued: AU.q.length, muted: muted(), glide: !!AU.glide, keep: !!AU.keep,
      session: (navigator.audioSession && navigator.audioSession.type) || "n/a" }; }
    return { wake: wake, play: play, keep: keep, followIn: followIn, stopGlide: function () { stopGlide(false); }, info: info, log: log, muted: muted, setMuted: setMuted };
  })();

  /* ---------- NORAD Santa Tracker, an Easter egg (snowflake in the Key and Filters footers, highlighted in December) ---------- */
  var SANTA = [["North Pole", 90, 0], ["Provideniya", 64.4, -173.2], ["Auckland", -36.85, 174.76], ["Sydney", -33.87, 151.21], ["Tokyo", 35.68, 139.69], ["Seoul", 37.57, 126.98],
    ["Beijing", 39.9, 116.4], ["Bangkok", 13.76, 100.5], ["New Delhi", 28.61, 77.21], ["Dubai", 25.2, 55.27], ["Nairobi", -1.29, 36.82], ["Moscow", 55.76, 37.62],
    ["Cairo", 30.04, 31.24], ["Athens", 37.98, 23.73], ["Rome", 41.9, 12.5], ["Paris", 48.86, 2.35], ["London", 51.51, -0.13], ["Reykjavik", 64.15, -21.94],
    ["Rio de Janeiro", -22.91, -43.17], ["New York", 40.71, -74.0], ["Washington", 38.9, -77.04], ["Chicago", 41.88, -87.63], ["Mexico City", 19.43, -99.13],
    ["Denver", 39.74, -104.99], ["Los Angeles", 34.05, -118.24], ["Vancouver", 49.28, -123.12], ["Anchorage", 61.22, -149.9], ["Honolulu", 21.31, -157.86], ["North Pole", 90, 0]];
  var santaMk = null, santaT = 0, SANTA_LOOP = 240000;
  function santaPos(now) { var n = SANTA.length - 1, u = ((now || Date.now()) % SANTA_LOOP) / SANTA_LOOP * n, i = Math.min(n - 1, Math.floor(u)), f = u - i, a = SANTA[i], b = SANTA[i + 1];
    var lb = b[2], la = a[2]; if (Math.abs(lb - la) > 180) lb += lb < la ? 360 : -360;
    var lon = la + (lb - la) * f; lon = ((lon + 540) % 360) - 180; return { lat: a[1] + (b[1] - a[1]) * f, lon: lon, i: i, next: b[0], last: a[0] }; }
  function santaRoute() { var c = []; SANTA.forEach(function (p, i) { var lon = p[2]; if (i && Math.abs(lon - c[c.length - 1][0]) > 180) lon += lon < c[c.length - 1][0] ? 360 : -360; c.push([lon, Math.min(85, p[1])]); });
    return { type: "FeatureCollection", features: [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: c } }] }; }
  function santaInfo() { var p = santaPos(); return { on: st.santa, marker: !!santaMk, layer: !!(map && map.getLayer && map.getLayer("santa-l")), badge: !!($("m3_santab") && !$("m3_santab").hidden), next: p.next, lat: +p.lat.toFixed(2), lon: +p.lon.toFixed(2) }; }
  function santaAllowed() { return CFG.santa === true || CFG.santa === 1 || CFG.santa === "1"; }
  function setSanta(on) { if (!santaAllowed()) on = false; st.santa = !!on;
    d.querySelectorAll(".m3-santa").forEach(function (b) { b.setAttribute("aria-pressed", String(st.santa)); });
    var bd = $("m3_santab"); if (bd) bd.hidden = !st.santa;
    clearInterval(santaT);
    if (!ready || !map) return;
    if (st.santa) {
      setKey(false); if (!$("m3_panel").hidden) setPanel(false);
      if (!map.getSource("santa")) map.addSource("santa", { type: "geojson", data: santaRoute() });
      if (!map.getLayer("santa-l")) map.addLayer({ id: "santa-l", type: "line", source: "santa", layout: { "line-cap": "round" }, paint: { "line-color": "rgba(220,236,255,0.7)", "line-width": 1.6, "line-dasharray": [1.5, 2] } });
      if (!santaMk) { var el = d.createElement("div"); el.className = "m3-sleigh"; el.setAttribute("aria-label", "Santa's sleigh (Easter egg)");
        el.innerHTML = '<svg viewBox="0 0 64 32" aria-hidden="true"><path d="M4 22h30c6 0 10-4 11-9l1-5h-6l-1 4c-1 3-3 4-6 4H14L10 9H4l3 9z" fill="#F0F0FA"/><path d="M2 26h36c3 0 5-1 7-3" stroke="#9fc4ff" stroke-width="2" fill="none" stroke-linecap="round"/><path d="M48 14l6-6 4 2-3 4 5 1-1 3-6-1-3 5h-3z" fill="#cfe2ff"/><circle cx="60" cy="9" r="1.6" fill="#ffffff"/></svg>';
        santaMk = new maplibregl.Marker({ element: el, anchor: "center" }); }
      var tick = function () { var p = santaPos(); santaMk.setLngLat([p.lon, p.lat]); if (!santaMk._map) santaMk.addTo(map);
        var t = $("m3_santan"); if (t) t.textContent = "Next stop: " + p.next; };
      tick(); santaT = setInterval(tick, 1000);
      var p0 = santaPos(); userTouched(); map.easeTo({ center: [p0.lon, Math.max(-60, Math.min(70, p0.lat))], zoom: Math.min(map.getZoom(), globe ? gz() : 2), duration: reduce ? 0 : 1400, essential: true });
    } else {
      if (santaMk) { santaMk.remove(); santaMk = null; }
      ["santa-l"].forEach(function (l) { if (map.getLayer(l)) map.removeLayer(l); }); if (map.getSource("santa")) map.removeSource("santa");
    } }
  function santaBtns() {
    if (!santaAllowed()) {
      st.santa = false;
      d.querySelectorAll(".m3-santa").forEach(function (b) { b.hidden = true; b.setAttribute("hidden", ""); b.style.display = "none"; });
      var bd = $("m3_santab"); if (bd) { bd.hidden = true; bd.setAttribute("hidden", ""); }
      return;
    }
    var dec = new Date().getMonth() === 11;
    d.querySelectorAll(".m3-santa").forEach(function (b) { b.classList.toggle("m3-dec", dec); b.onclick = function () { setSanta(!st.santa); }; });
    var x = $("m3_santax"); if (x) x.onclick = function () { setSanta(false); }; }

  /* the shared Refresh button: the server drops caches and asks for anything newer, then the map re-reads */
  var refBusy = 0;
  function refreshNow(btn) {
    var R = W.BNRefresh, b = btn || $("bnm_ref"), n0 = rows.length;
    if (b && R && R.isBusy && R.isBusy(b)) return Promise.resolve(0);
    if (refBusy && Date.now() - refBusy < 20000) return Promise.resolve(0);
    refBusy = Date.now(); setTimeout(function () { refBusy = 0; }, 1200);
    if (b && R) { R.busy(b, true); R.stage(b, 8); }
    MA.wake(); MA.keep(true); var done = function () { MA.keep(false); MA.play("dn"); };
    return (W.BNRT ? (R && b && R.stage(b, 25), BNRT.refresh()) : Promise.resolve({})).then(function () { if (b && R) R.stage(b, 60); return load(false, true); }).then(function () {
      var n = Math.max(0, rows.length - n0); if (b && R) { R.stage(b, 100); setTimeout(function () { R.busy(b, false); R.done && R.done(b, n ? n + " new" : "Updated"); note(n ? n + " new signal" + (n === 1 ? "" : "s") : "Map updated"); done(); }, reduce ? 0 : 220); } else done(); return n;
    }).catch(function () { MA.keep(false); if (b && R) { R.stage(b, 100); R.busy(b, false); } return 0; });
  }
  W.bnRefreshPage = function () { return refreshNow($("bnm_ref")); };
  /* Matt t435u: if map3.css has not applied yet (a dropped stylesheet request is being retried by the page head), wait for it so the map never boots into a zero-size container */
  function start() { var n = 0; (function w() { var m = $("m3_map"), ok = true; try { ok = !m || W.getComputedStyle(m).position === "fixed"; } catch (e) {} if (ok || n++ > 45) start0(); else setTimeout(w, 200); })(); }
  function start0() {
    if (W.bnGlobe && W.bnGlobe.sunDefault) { try { st.sun = !!W.bnGlobe.sunDefault(); } catch (e) {} }   /* t489u: the real Sun is on by default with the photoreal globe */
    controls(); boot();
    if (W.BNRefresh && $("bnm_ref")) BNRefresh.bind($("bnm_ref"), function () { return refreshNow($("bnm_ref")); });
    else if ($("bnm_ref")) $("bnm_ref").addEventListener("click", function () { refreshNow($("bnm_ref")); });   /* bn-refresh.js missing or late: the button still refreshes */
    /* a touch that the browser does not turn into a click (a slow tap while the map is busy) still refreshes; refreshNow ignores a second call while busy */
    if ($("bnm_ref")) $("bnm_ref").addEventListener("pointerup", function (e) { if (e.pointerType !== "mouse") refreshNow($("bnm_ref")); });
    snapLoad(); load(true);
    setInterval(function () { if (!d.hidden) load(false); }, 15000);
    if (W.BNRT) { BNRT.onMode(function (m) { rtMode = m; countLine(); }); BNRT.on(onRT); }
    setInterval(function () { if (!$("m3_card").hidden && group[gi]) { /* keep "x min ago" fresh */ } countLine(); }, 30000);
  }
  if (d.readyState === "loading") d.addEventListener("DOMContentLoaded", start); else start();

  /* Critical Alert (same Breaking Red screen as /wire, Matt t483u): the full-screen "Locating your story in 5-4-3-2-1" countdown (crit.js, BNCrit, mode "map")
     + War Room DEFCON Pulse #14. At 0 the map stays put: the alert fades away while the camera flies to the story's pin and opens its card.
     If crit.js did not load, the old plain red screen (#tl_crit_fb) is the fallback.
     Unlock AudioContext with a silent 1-sample buffer on first touch (never attach the MP3
     during unlock — that leaked the tone on Refresh). Kill switches: BN_CRIT_OFF, BN_CRIT_MUTE. */
  var CRIT_KEY="bn.wire.crit.v1",CRIT_SKEW=15000,CRIT_MS=5000,CRIT_BOOT=Date.now();
  var CRIT={ids:{},t:0,ready:0,hold:0};
  (function(){
    function ingest(raw){try{var a=JSON.parse(raw||"[]");if(Array.isArray(a))a.forEach(function(id){if(id)CRIT.ids[String(id)]=1})}catch(e){}}
    try{ingest(sessionStorage.getItem(CRIT_KEY))}catch(e){}
    try{ingest(localStorage.getItem(CRIT_KEY))}catch(e){}
  })();
  function critId(it){return it&&it.id!=null&&String(it.id).trim()?String(it.id).trim():""}
  function critKeys(it){
    var id=critId(it),out=[];
    if(!id)return out;
    out.push(id);
    if(/^h-/i.test(id)){var alt=id.slice(2);if(alt)out.push(alt)}
    else out.push("h-"+id);
    return out;
  }
  function critKnown(it){return critKeys(it).some(function(k){return !!CRIT.ids[k]})}
  function critSave(){try{var a=JSON.stringify(Object.keys(CRIT.ids));sessionStorage.setItem(CRIT_KEY,a);localStorage.setItem(CRIT_KEY,a)}catch(e){}}
  function critArm(){CRIT.ready=1}
  function critHold(on){CRIT.hold=Math.max(0,CRIT.hold+(on?1:-1))}
  function critRemember(it){
    var keys=critKeys(it),i,ch=0;
    if(!keys.length)return;
    for(i=0;i<keys.length;i++)if(!CRIT.ids[keys[i]]){CRIT.ids[keys[i]]=1;ch=1}
    if(ch)critSave();
  }
  function rkDisp(r){
    if(r==null||r==="")return null;
    var n=Number(r);
    if(!isFinite(n))return null;
    n=Math.round(n);
    if(n<0||n>10)return null;
    return n;
  }
  function critStamp(it){
    var raw=it&&(it.fs||it.t),t=raw?Date.parse(raw):NaN;
    return isFinite(t)?t:0;
  }
  function critLive(it){return critStamp(it)>=(CRIT_BOOT-CRIT_SKEW)}
  var CRIT_AUDIO_URL="/api/signal/crit-alert-defcon.mp3?v=2";
  var CRIT_AUD={ac:null,buf:null,ab:null,src:null,el:null,unlocked:0,loading:0,raf:0};
  var CRIT_RED_A=[255,30,30],CRIT_RED_B=[224,18,18];
  function critMuted(){return !!(W.BN_CRIT_OFF||W.BN_CRIT_MUTE||(typeof MA!=='undefined'&&MA.muted&&MA.muted()))}
  function critCtx(){
    try{
      if(CRIT_AUD.ac)return CRIT_AUD.ac;
      var AC=W.AudioContext||W.webkitAudioContext;if(!AC)return null;
      CRIT_AUD.ac=new AC();return CRIT_AUD.ac;
    }catch(e){return null}
  }
  function critDecode(){
    var c=critCtx(),ab=CRIT_AUD.ab;
    if(!c||!ab||CRIT_AUD.buf)return;
    function ok(buf){if(buf)CRIT_AUD.buf=buf}
    try{
      var p=c.decodeAudioData(ab.slice(0),ok,function(){});
      if(p&&p.then)p.then(ok).catch(function(){});
    }catch(e){}
  }
  function critPrefetch(){
    if(CRIT_AUD.ab||CRIT_AUD.buf||CRIT_AUD.loading)return;
    CRIT_AUD.loading=1;
    try{
      fetch(CRIT_AUDIO_URL).then(function(r){if(!r||!r.ok)throw new Error("tone");return r.arrayBuffer()}).then(function(ab){
        CRIT_AUD.ab=ab;CRIT_AUD.loading=0;
        if(CRIT_AUD.unlocked)critDecode();
      }).catch(function(){CRIT_AUD.loading=0});
    }catch(e){CRIT_AUD.loading=0}
  }
  function critUnlock(){
    try{
      var c=critCtx();
      if(c){
        if(c.state==="suspended")c.resume();
        if(!CRIT_AUD.silentOk){
          var z=c.createBuffer(1,1,22050),src=c.createBufferSource();
          src.buffer=z;src.connect(c.destination);src.start(0);
          CRIT_AUD.silentOk=1;
        }
      }
    }catch(e){}
    CRIT_AUD.unlocked=1;
    if(CRIT_AUD.ab)critDecode();else critPrefetch();
  }
  function critEnsureEl(){
    if(CRIT_AUD.el)return CRIT_AUD.el;
    try{
      var el=d.createElement("audio");
      el.preload="auto";el.src=CRIT_AUDIO_URL;el.setAttribute("playsinline","");
      el.setAttribute("webkit-playsinline","");el.setAttribute("aria-hidden","true");
      el.style.cssText="position:absolute;width:0;height:0;opacity:0;pointer-events:none";
      (d.body||d.documentElement).appendChild(el);
      CRIT_AUD.el=el;return el;
    }catch(e){return null}
  }
  function critSynthPlay(){
    try{
      var c=critCtx();if(!c)return;
      if(c.state==="suspended")c.resume();
      var t=c.currentTime;
      [[0.04,0.42],[0.88,0.42],[1.72,0.42]].forEach(function(stv){
        var t0=t+stv[0],dur=stv[1];
        [98.0,146.83,196.0,293.66].forEach(function(f,j){
          [-5,0,7].forEach(function(cents){
            var o=c.createOscillator();o.type="sawtooth";
            o.frequency.value=f*Math.pow(2,cents/1200);
            var ftr=c.createBiquadFilter();ftr.type="lowpass";
            ftr.frequency.setValueAtTime(420,t0);ftr.frequency.exponentialRampToValueAtTime(180,t0+dur);ftr.Q.value=3.2;
            var g=c.createGain(),amp=(0.22-j*0.03)*0.35;
            g.gain.setValueAtTime(0.0001,t0);g.gain.exponentialRampToValueAtTime(amp,t0+0.02);
            g.gain.exponentialRampToValueAtTime(0.0001,t0+dur);
            o.connect(ftr);ftr.connect(g);g.connect(c.destination);o.start(t0);o.stop(t0+dur+0.02);
          });
        });
      });
    }catch(e){}
  }
  function critStopTone(){
    try{if(CRIT_AUD.src){CRIT_AUD.src.onended=null;CRIT_AUD.src.stop(0)}}catch(e){}
    CRIT_AUD.src=null;
    try{if(CRIT_AUD.el){CRIT_AUD.el.pause();CRIT_AUD.el.currentTime=0}}catch(e){}
  }
  function critFallbackPlay(){
    if(critMuted())return;
    var el=critEnsureEl();
    if(el){
      try{
        el.currentTime=0;
        var p=el.play();
        if(p&&p.catch)p.catch(function(){critSynthPlay()});
        return;
      }catch(e){}
    }
    critSynthPlay();
  }
  function critStartBuffer(){
    var c=critCtx();
    if(!c||!CRIT_AUD.buf||critMuted())return false;
    try{
      var src=c.createBufferSource();src.buffer=CRIT_AUD.buf;src.connect(c.destination);
      src.start(0);CRIT_AUD.src=src;return true;
    }catch(e){return false}
  }
  function critPlayTone(){
    if(critMuted())return;
    critUnlock();
    critStopTone();
    function go(){
      if(critMuted())return;
      if(critStartBuffer())return;
      var c=critCtx();
      if(c&&CRIT_AUD.ab&&!CRIT_AUD.buf){
        try{
          function ok(buf){
            if(buf)CRIT_AUD.buf=buf;
            if(!critMuted()&&buf){critStopTone();if(!critStartBuffer())critFallbackPlay()}
          }
          var p=c.decodeAudioData(CRIT_AUD.ab.slice(0),ok,function(){critFallbackPlay()});
          if(p&&p.then)p.then(ok).catch(function(){critFallbackPlay()});
          return;
        }catch(e){}
      }
      critFallbackPlay();
    }
    var c=critCtx();
    if(c&&c.state==="suspended"){
      try{
        var rp=c.resume();
        if(rp&&rp.then){rp.then(go).catch(go);return}
      }catch(e){}
    }
    go();
  }
  ["touchstart","touchend","pointerdown","click","keydown"].forEach(function(ev){
    d.addEventListener(ev,critUnlock,{passive:true,capture:true});
  });
  critPrefetch();
  function critStyleOverlay(el){
    el.style.cssText=[
      "position:fixed","top:0","right:0","bottom:0","left:0","inset:0",
      "z-index:2147483647","display:flex","align-items:center","justify-content:center",
      "margin:0","padding:6vw 5vw","box-sizing:border-box","width:100%","height:100%",
      "min-height:100vh","background:#e01212","background-color:#ff1e1e","opacity:1",
      "pointer-events:none","color-scheme:only light","forced-color-adjust:none",
      "-webkit-filter:none","filter:none","mix-blend-mode:normal","isolation:isolate","transform:none"
    ].join(";");
    var msg=el.querySelector(".tl-crit-msg");
    if(msg){
      msg.style.cssText="margin:0;max-width:92vw;color:#ffffff;-webkit-text-fill-color:#ffffff;font:900 clamp(28px,8.4vw,96px)/1.08 Inter,system-ui,sans-serif;letter-spacing:.01em;text-align:center";
    }
  }
  function critPulse(el){
    var t0=Date.now();
    function tick(){
      if(!el||!el.isConnected){CRIT_AUD.raf=0;return}
      var p=(Date.now()-t0)/CRIT_MS;
      if(p>=1){CRIT_AUD.raf=0;return}
      var u=0.5-0.5*Math.cos(p*Math.PI*6);
      var r=Math.round(CRIT_RED_A[0]+(CRIT_RED_B[0]-CRIT_RED_A[0])*u);
      var g=Math.round(CRIT_RED_A[1]+(CRIT_RED_B[1]-CRIT_RED_A[1])*u);
      var b=Math.round(CRIT_RED_A[2]+(CRIT_RED_B[2]-CRIT_RED_A[2])*u);
      el.style.backgroundColor="rgb("+r+","+g+","+b+")";
      CRIT_AUD.raf=W.requestAnimationFrame(tick);
    }
    if(CRIT_AUD.raf)W.cancelAnimationFrame(CRIT_AUD.raf);
    tick();
  }
  function hideCrit(){
    clearTimeout(CRIT.t);CRIT.t=0;
    if(CRIT_AUD.raf){W.cancelAnimationFrame(CRIT_AUD.raf);CRIT_AUD.raf=0}
    var el=$("tl_crit_fb");if(el)el.remove();
    var c=W.BNCrit&&W.BNCrit.active&&W.BNCrit.active();if(c)c.close("hide");
    critStopTone();
  }
  var critBusyUntil=0;
  /* would critFlash raise the alert for this item right now? (same gate, no side effects) */
  function critWill(it){
    var rk=rkDisp(it&&it.r);
    if(!it||rk==null||rk<7||rk>10||critKnown(it)||!critLive(it)||W.BN_CRIT_OFF)return false;
    if(!CRIT.ready||CRIT.hold)return false;
    return !!(W.BNCrit&&W.BNCrit.show);
  }
  /* the pin for an alert: known already (the usual case, it just landed), or read by id; resolves false when the story has no pin */
  function critMapPin(it){
    function ok(){var o=byId[it.id];return !!(o&&okLL(o.lat,o.lon))}
    function whenReady(){return new Promise(function(res){var n=0;(function w(){if(ready&&map)return res(true);if(++n>60)return res(false);setTimeout(w,150)})()})}
    if(ok())return whenReady();
    if(!it.id||!/^[0-9a-zA-Z_-]{4,60}$/.test(String(it.id)))return Promise.resolve(false);
    return fetch("/api/signal/map3?ids="+encodeURIComponent(it.id),{cache:"no-store"}).then(function(r){return r.ok?r.json():null}).then(function(j){
      if(j&&j.rows)fromCols(j.cols,j.rows).forEach(function(x){add(x,false)});
      if(!ok())return false;apply();return whenReady();
    }).catch(function(){return false});
  }
  /* at 0: stay on the map, fly to the story's pin and open its card */
  function critFlyToPin(it){
    var o=byId[it.id];if(!o||!map||!ready)return;
    st.userMoved=true;   /* stop the loader's jump-to-latest from undoing this flight when the veil lifts */
    lastInt=Date.now();hideTip();++followTok;try{MA.stopGlide()}catch(e){}   /* a follow flight in progress must not open its own card over ours */
    var z=o.approx?4.5:(small()?7.5:8.5),opened=false;
    function open(){if(opened)return;opened=true;try{if(pass(o,null,timeCut()))ripple(o)}catch(e){}openCard([o],0)}
    if(reduce){map.jumpTo({center:[o.lon,o.lat],zoom:Math.max(map.getZoom(),z)});open();return}
    map.flyTo({center:[o.lon,o.lat],zoom:Math.max(map.getZoom(),z),pitch:st.northLock?0:map.getPitch(),bearing:0,duration:2400,essential:true});
    map.once("moveend",open);
    setTimeout(open,3600);
  }
  function showCrit(it,demo){
    if(W.BN_CRIT_OFF)return;
    if(W.BNCrit&&W.BNCrit.show&&it&&it.id){
      if(W.BNCrit.active&&W.BNCrit.active())return;
      var c=W.BNCrit.show(it,{mode:"map",prepare:critMapPin,onGo:critFlyToPin,onClose:function(why){critBusyUntil=why==="go"?Date.now()+4500:0;if(why!=="go")critStopTone()}});
      if(c){st.userMoved=true;critBusyUntil=Date.now()+11500;if(!W.BN_CRIT_MUTE)critPlayTone();return}
    }
    hideCrit();
    var el=d.createElement("div");
    el.id="tl_crit_fb";el.setAttribute("role","alert");el.setAttribute("aria-live","assertive");
    el.innerHTML='<p class="tl-crit-msg">Critical Alert Identified</p>';
    critStyleOverlay(el);
    (d.body||d.documentElement).appendChild(el);
    critPulse(el);
    CRIT.t=setTimeout(hideCrit,CRIT_MS);
    if(!W.BN_CRIT_MUTE)critPlayTone();
  }
  function critFlash(it){
    var rk=rkDisp(it&&it.r);
    if(!it||rk==null||rk<7||rk>10||critKnown(it)||!critLive(it))return;
    if((!CRIT.ready||CRIT.hold)&&!it._qa){critRemember(it);return}
    critRemember(it);
    showCrit(it);
  }
  /* Preview trigger (t483u): /map?alertdemo=<story id> runs the same alert on that real story once the map has its first rows. It calls
     showCrit directly, so it never touches the seen-ID store and cannot change which real alerts flash. Optional &r=9 changes the rank badge. */
  function critDemoMap(){
    var q;try{q=new URLSearchParams(W.location.search)}catch(e){return}
    var id=q.get("alertdemo");if(!id||!/^[0-9a-zA-Z_-]{4,60}$/.test(id))return;
    st.userMoved=true;   /* same as ?story=: claim the camera before the loader can jump to the latest pin */
    var rr=q.get("r"),tries=0;
    function go(){
      var o=byId[id],it;
      if(o)it={id:id,h:o.h,loc:o.loc,r:o.r};
      else if(tries<2){tries++;return critMapPin({id:id}).then(function(){setTimeout(go,50)})}
      else it={id:id,h:"Critical alert",loc:"",r:9};
      if(rr!=null&&rr!==""&&isFinite(+rr))it.r=Math.max(0,Math.min(10,Math.round(+rr)));
      showCrit(JSON.parse(JSON.stringify(it)),true);
    }
    (function wait(n){if(loadedOnce&&ready&&map)return setTimeout(go,400);if(n>200)return go();setTimeout(function(){wait(n+1)},150)})(0);
  }
  setTimeout(critDemoMap,600);
  W.bnCritAlert=function(it){return showCrit(it||{id:"crit-demo-"+Date.now(),h:"Critical alert",r:9},!!it)};
  W.bnCritHide=hideCrit;
  W.bnCritPlay=critPlayTone;
  W.bnCritAudioState=function(){var el=CRIT_AUD.el,src=CRIT_AUD.src;return{unlocked:!!CRIT_AUD.unlocked,hasBuf:!!CRIT_AUD.buf,hasEl:!!el,playing:!!(src||(el&&!el.paused&&!el.ended)),t:el?el.currentTime:0,muted:critMuted(),url:CRIT_AUDIO_URL,ac:!!CRIT_AUD.ac}};
  W.bnCritTest=function(rk,id,extra){var it={id:id||("crit-test-"+Date.now()),r:rk,fs:new Date().toISOString(),_qa:1};if(extra){for(var k in extra)if(Object.prototype.hasOwnProperty.call(extra,k))it[k]=extra[k]}critFlash(it);return!!document.getElementById("tl_crit")};


})();
