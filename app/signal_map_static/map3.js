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
  var touch = matchMedia("(pointer:coarse)").matches, hover = matchMedia("(hover:hover) and (pointer:fine)").matches;
  var reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var GENERIC = /^\s*(global|worldwide|world|international|earth|planet|multiple|various|several|unknown|unspecified|n\/?a|none|online|internet|cyberspace|space|orbit|nationwide|everywhere|globe|the world|multiple countries|multiple locations)\s*$/i;
  var rows = [], byId = {}, shown = [], map = null, ready = false, globe = true, spin = !reduce, lastInt = 0, firstLoad = 0;
  var st = { q: "", k: {}, g: {}, loc: null, rad: 25, time: "24h", sev: "", heat: true, pins: true, lights: false, follow: false, sun: false, northLock: false };
  var ripples = [], rafOn = false, counts = null, rtMode = "off", warming = false, inWin = 0, snapUsed = false, preT = 0;
  function W0() { return innerWidth; }
  function small() { return W0() < 700; }
  /* globe framing: MapLibre's globe is ~460 CSS px across at zoom 1.55; size it to fill the screen (big, not cropped) */
  function gz() { var t = Math.min(innerWidth * (small() ? 0.94 : 0.9), (innerHeight - 120) * 0.98) * (small() ? 0.84 : 1); return Math.max(0.3, Math.min(3, 1.55 + Math.log(t / 460) / Math.LN2)); }
  var HOME = function () { return { center: [-40, 30], zoom: gz(), pitch: 0, bearing: 0 }; };
  var JUMP = { na: [[-100, 40], 2.6], la: [[-62, -14], 2.5], eu: [[14, 50], 3.2], me: [[44, 29], 3.6], af: [[20, 3], 2.6], as: [[100, 28], 2.4], oc: [[145, -26], 2.9] };

  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function band(r) { return r >= 7 ? "high" : r >= 4 ? "elev" : "calm"; }
  function bandC(r) { return r >= 7 ? RED : r >= 4 ? ELEV : CALM; }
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

  /* ---------- rows ---------- */
  function fromCols(cols, list) {
    var ix = {}; (cols || []).forEach(function (c, i) { ix[c] = i; });
    return (list || []).map(function (a) { var o = {}; for (var k in ix) o[k] = a[ix[k]]; return o; });
  }
  function add(o, isNew) {
    if (!o || !o.id || !okLL(o.lat, o.lon) || !o.loc || GENERIC.test(o.loc)) return null;
    if (/^country$/i.test(o.prec || "") && o.loc.indexOf(",") >= 0) return null;   /* a country-centre pin labeled with a county or city ("Marion County, United States") is never drawn */
    var old = byId[o.id];
    if (old) { for (var k in o) if (o[k] !== undefined && o[k] !== "" && o[k] !== null) old[k] = o[k]; return null; }
    o.r = Math.max(0, Math.min(10, +o.r || 0)); o.k = TL[o.k] ? o.k : "other"; o.g = RL[o.g] && o.g !== "gl" ? o.g : regLL(o.lat, o.lon);
    o.approx = /^(country|state|admin1|province)$/i.test(o.prec || "") ? 1 : 0;
    o.ts = Date.parse(o.t) || 0; o.nw = isNew ? Date.now() : 0;
    o.hay = ((o.h || "") + " " + (o.s || "") + " " + (o.loc || "") + " " + (o.src || "") + " " + (TL[o.k] || "")).toLowerCase();
    byId[o.id] = o; rows.push(o); return o;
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
    if (st.sev === "0-3" && o.r > 3) return false; if (st.sev === "4-6" && (o.r < 4 || o.r > 6)) return false; if (st.sev === "7-10" && o.r < 7) return false;
    if (st.loc && miles(st.loc.lat, st.loc.lon, o.lat, o.lon) > st.rad) return false;
    if (st.q) { var ws = st.q.toLowerCase().split(/\s+/).filter(Boolean); for (var i = 0; i < ws.length; i++) if (o.hay.indexOf(ws[i]) < 0) return false; }
    return true;
  }
  function anyOn(m) { for (var k in m) if (m[k]) return true; return false; }
  function nActive() { return (anyOn(st.k) ? 1 : 0) + (anyOn(st.g) ? 1 : 0) + (st.loc ? 1 : 0) + (st.time && st.time !== "24h" ? 1 : 0) + (st.sev ? 1 : 0) + (st.q ? 1 : 0); }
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
    ["m3_types", "m3_regs"].forEach(function (id, i) { var on = !anyOn(i ? st.g : st.k); $(id).classList.toggle("m3-allon", on); var b = $(i ? "m3_allregs" : "m3_alltypes"); if (b) b.setAttribute("aria-pressed", String(on)); });
    var n = nActive(); $("m3_fn").hidden = !n; $("m3_fn").textContent = n;
    $("m3_dn").textContent = shown.length.toLocaleString();
    $("m3_pn").textContent = n ? n + " active" : "";
    countLine();
    if (ready) { setPts(); map.getSource("heat").setData(fc(shown)); }
  }
  function countLine() {
    var n = shown.length, tot = inWin;
    if (!rows.length && (warming || !loadedOnce)) { $("m3_count").textContent = warming ? "Warming up the live Wire…" : "Loading signals…"; $("m3_dot").className = "m3-live poll"; return; }
    $("m3_count").textContent = small() ? (n.toLocaleString() + (n !== tot ? " of " + tot.toLocaleString() : "") + " mapped" + (rtMode === "live" ? " · Live" : ""))
      : "Showing " + n.toLocaleString() + " mapped signal" + (n === 1 ? "" : "s") + (n !== tot ? " of " + tot.toLocaleString() : "") + (rtMode === "live" ? " · Live" : "");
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
    if (!W.maplibregl) { $("m3_count").textContent = "The map could not start in this browser."; veil(false); return; }
    var h = HOME();
    try {
      map = new maplibregl.Map({ container: "m3_map", style: style(), center: h.center, zoom: h.zoom, minZoom: 0.2, maxZoom: 17.5, attributionControl: false,
        maplibreLogo: false, renderWorldCopies: true, fadeDuration: 200, maxPitch: 60, hash: false, dragRotate: true, pitchWithRotate: true, touchPitch: true,
        canvasContextAttributes: { antialias: true } });
    } catch (e) { $("m3_count").textContent = "The map could not start in this browser (WebGL is off)."; veil(false); return; }
    W.__m3 = { map: function () { return map; }, rows: function () { return shown.length; }, inject: function (o) { return injectNew(o); }, state: function () { return st; }, all: function () { return rows.length; }, landed: function () { return landedLog; }, lastFollow: function () { return lastFollowed; }, crit: function (rk) { return W.bnCritTest(rk == null ? 8 : rk); }, sun: function (dt) { var x = sunPos(dt || new Date()); return { lat: x.dec * 180 / Math.PI, lon: x.lon }; }, frameSun: frameSun, poleCol: poleCol, card: function (id) { var o = (id && byId[id]) || shown[0]; if (o) openCard([o], 0); return o ? o.id : null; }, snap: function () { return snapUsed; }, warming: function () { return warming; } };   /* QA hook */
    ldSet(0.2, "Map engine online");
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
      map.addLayer({ id: "heat", type: "heatmap", source: "heat", maxzoom: 11, paint: {
        "heatmap-weight": ["get", "w"],
        "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 0, 1.6, 3, 1.6, 6, 2.2, 10, 3],
        "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 0, 0.28, 3, 0.45, 6, 0.8, 9, 1],
        "heatmap-radius": ["interpolate", ["exponential", 1.5], ["zoom"], 0, 9, 2, 16, 4, 28, 7, 50, 10, 72],
        "heatmap-opacity": ["interpolate", ["linear"], ["zoom"], 0, 0.8, 6, 0.72, 9, 0.25, 11, 0],
        "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"], 0, "rgba(0,0,0,0)", 0.08, "rgba(80,8,18,0.28)", 0.25, "rgba(140,16,28,0.5)",
          0.45, "rgba(205,32,40,0.68)", 0.65, "rgba(255,77,79,0.8)", 0.85, "rgba(255,150,130,0.9)", 1, "rgba(255,238,232,0.96)"] } }, before);
      map.addLayer({ id: "rad-f", type: "fill", source: "rad", paint: { "fill-color": "rgba(240,240,250,0.04)" } }, before);
      map.addLayer({ id: "rad-l", type: "line", source: "rad", paint: { "line-color": "rgba(240,240,250,0.55)", "line-width": 1.4, "line-dasharray": [2, 2] } }, before);
      /* clusters */
      map.addLayer({ id: "cl-h", type: "circle", source: "pts", filter: ["has", "point_count"], paint: {
        "circle-color": ["case", [">=", ["get", "hi"], 3], RED, [">=", ["get", "mx"], 4], ELEV, CALM], "circle-opacity": 0.14, "circle-blur": 0.6,
        "circle-radius": ["interpolate", ["linear"], ["get", "point_count"], 2, 18, 20, 26, 200, 38] } });
      map.addLayer({ id: "cl", type: "circle", source: "pts", filter: ["has", "point_count"], paint: {
        "circle-color": "rgba(8,10,16,0.88)", "circle-stroke-color": ["case", [">=", ["get", "hi"], 3], RED, [">=", ["get", "mx"], 4], ELEV, CALM], "circle-stroke-width": 1.6,
        "circle-radius": ["interpolate", ["linear"], ["get", "point_count"], 2, 12, 20, 16, 200, 23], "circle-pitch-alignment": "map" } });
      map.addLayer({ id: "cl-n", type: "symbol", source: "pts", filter: ["has", "point_count"], layout: { "text-field": ["get", "point_count_abbreviated"], "text-font": FB, "text-size": 11.5, "text-allow-overlap": true },
        paint: { "text-color": "#F0F0FA" } });
      /* pins */
      var R = ["interpolate", ["linear"], ["zoom"], 1, ["+", 3, ["*", 0.32, ["get", "r"]]], 6, ["+", 5, ["*", 0.45, ["get", "r"]]], 12, ["+", 7, ["*", 0.55, ["get", "r"]]]];
      map.addLayer({ id: "pin-h", type: "circle", source: "pts", filter: ["!", ["has", "point_count"]], paint: {
        "circle-color": ["case", [">=", ["get", "r"], 7], RED, ["get", "c"]], "circle-blur": 1, "circle-opacity": ["case", ["==", ["get", "nw"], 1], 0.8, 0.42],
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 1, ["+", 7, ["*", 0.8, ["get", "r"]]], 6, ["+", 12, ["*", 1.1, ["get", "r"]]], 12, ["+", 16, ["*", 1.4, ["get", "r"]]]] } });
      map.addLayer({ id: "pin", type: "circle", source: "pts", filter: ["!", ["has", "point_count"]], paint: {
        "circle-color": ["case", ["==", ["get", "a"], 1], "rgba(5,6,10,0.35)", ["get", "c"]],
        "circle-stroke-color": ["case", [">=", ["get", "r"], 7], RED, "rgba(240,240,250,0.85)"], "circle-stroke-width": ["case", ["==", ["get", "a"], 1], 2, 1.5],
        "circle-radius": R, "circle-pitch-alignment": "map" } });
      map.addLayer({ id: "pin2-h", type: "circle", source: "fresh", paint: {
        "circle-color": ["case", [">=", ["get", "r"], 7], RED, ["get", "c"]], "circle-blur": 1, "circle-opacity": 0.8,
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 1, ["+", 9, ["*", 0.8, ["get", "r"]]], 6, ["+", 14, ["*", 1.1, ["get", "r"]]], 12, ["+", 18, ["*", 1.4, ["get", "r"]]]] } });
      map.addLayer({ id: "pin2", type: "circle", source: "fresh", paint: {
        "circle-color": ["get", "c"], "circle-stroke-color": ["case", [">=", ["get", "r"], 7], RED, "#FFFFFF"], "circle-stroke-width": 2,
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 1, ["+", 4, ["*", 0.32, ["get", "r"]]], 6, ["+", 6, ["*", 0.45, ["get", "r"]]], 12, ["+", 8, ["*", 0.55, ["get", "r"]]]], "circle-pitch-alignment": "map" } });
      /* ripples: native circle layer, radius/opacity from each feature's own progress (p 0..1) */
      map.addLayer({ id: "rip", type: "circle", source: "rip", paint: {
        "circle-radius": ["+", 6, ["*", 42, ["get", "p"]]], "circle-color": "rgba(0,0,0,0)", "circle-pitch-alignment": "map",
        "circle-stroke-color": ["get", "c"], "circle-stroke-width": ["-", 2.2, ["*", 1.6, ["get", "p"]]], "circle-stroke-opacity": ["*", 0.85, ["-", 1, ["get", "p"]]] } });
      ready = true; freeSpin(); apply(); layerVis(); wire(); veilWhenDrawn(); map.on("rotate", setNeedle); map.on("move", setNeedle); setNeedle();
      if (spin) spinTick();
    });
  }
  function veil(on) { $("m3_veil").classList.toggle("off", !on); d.body.classList.toggle("m3-ready", !on); }
  /* Loading screen (Matt t196u). It stays up until the last-24-hours pins are fetched AND drawn: rows in hand, the base map's tiles loaded and the map idle.
     The bar only moves on real steps. A safety timer (LD_MAX) lets it fade whatever happens, so it can never hang. */
  var LD = { t0: Date.now(), pct: 0, armed: false, done: false }, LD_MAX = 12000, LD_MIN = 1300;
  function ldSet(p, label, sub) {
    if (LD.done) return; if (p > LD.pct) LD.pct = p;
    var b = $("m3_vb"), l = $("m3_vl"), s = $("m3_vs"), bar = $("m3_vbar");
    if (b) b.style.width = Math.round(LD.pct * 100) + "%"; if (bar) bar.setAttribute("aria-valuenow", String(Math.round(LD.pct * 100)));
    if (l && label) l.textContent = label; if (s && sub) s.textContent = sub;
  }
  function ldFinish(forced) {
    if (LD.done) return; var wait = Math.max(0, LD_MIN - (Date.now() - LD.t0));
    if (!forced && wait) { setTimeout(function () { ldFinish(false); }, wait); return; }
    var n = shown.length;
    ldSet(1, n ? "Signals locked" : "Live feed standing by", n ? n.toLocaleString() + " pins from the last 24 hours" : "Pins will appear as the Wire fills");
    LD.done = true; var b = $("m3_vb"); if (b) b.style.width = "100%";
    setTimeout(function () { veil(false); }, forced && !n ? 0 : 420);
  }
  function ldCheck() {
    if (LD.done || LD.armed || !ready) return;
    if (!(shown.length > 0 && (loadedOnce || (snapUsed && Date.now() - LD.t0 > 2500)))) return;
    LD.armed = true; ldSet(0.85, "Placing signals", shown.length.toLocaleString() + " pins from the last 24 hours");
    map.once("idle", function () { requestAnimationFrame(function () { ldFinish(false); }); });
    try { map.triggerRepaint(); } catch (e) {}
    setTimeout(function () { ldFinish(false); }, 4500);
  }
  function veilWhenDrawn() { ldSet(0.4, "Base map online"); ldCheck(); }
  setTimeout(function () { ldFinish(true); }, LD_MAX);
  function layerVis() { if (!ready) return;
    map.setLayoutProperty("heat", "visibility", st.heat ? "visible" : "none");
    ["cl-h", "cl", "cl-n", "pin-h", "pin", "pin2-h", "pin2"].forEach(function (l) { map.setLayoutProperty(l, "visibility", st.pins ? "visible" : "none"); });
    lightsVis(); sunVis(); }
  /* City lights are OFF at first load (the clean dark globe). The Black Marble image is only requested when the user turns them on. */
  function lightsVis() { if (!ready) return;
    if (st.lights && !map.getLayer("lights")) {
      map.addSource("bm", { type: "image", url: "/api/signal/" + ((touch || small()) ? "bm2048.webp" : "bm4096.webp") + "?v=1",
        coordinates: [[-180, 85.0511], [180, 85.0511], [180, -85.0511], [-180, -85.0511]] });
      map.addLayer({ id: "lights", type: "raster", source: "bm", maxzoom: 7.5, paint: { "raster-saturation": -1, "raster-contrast": 0.35, "raster-brightness-max": 0.92,
        "raster-opacity": ["interpolate", ["linear"], ["zoom"], 0, 0.95, 3.5, 0.85, 5.5, 0.35, 7.5, 0], "raster-fade-duration": 0, "raster-resampling": "linear" } }, "water");
    }
    if (map.getLayer("lights")) map.setLayoutProperty("lights", "visibility", st.lights ? "visible" : "none"); }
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
  function poleCol(sign, date) {
    var sun = sunPos(date || new Date()), z = sign * Math.sin(sun.dec), f = sm(-0.075, 0.035, z), zp = z > 0 ? Math.sqrt(z) : 0;
    var na = 0.91, da = 0.02 + 0.13 * zp, A = na + (da - na) * f, k = 255 * da * f / (A || 1), base = sign > 0 ? [31, 95, 168] : [228, 237, 246];   /* Arctic: the ocean tone; Antarctica: the ice tone over the ocean */
    var nr = [0.5 * na, 1.5 * na, 6 * na], out = [];
    for (var i = 0; i < 3; i++) { var prem = nr[i] * (1 - f) + 255 * da * f; out.push(Math.round(Math.min(255, prem + base[i] * (1 - A)))); }
    var t = (z + 0.03) / 0.045, tw = 0.62 * Math.exp(-t * t);
    if (tw > 0.002) { var c2 = [112, 118, 214]; for (var j = 0; j < 3; j++) out[j] = Math.round(Math.min(255, out[j] * (1 - tw) + c2[j] * tw)); }
    return "rgb(" + out[0] + "," + out[1] + "," + out[2] + ")";
  }
  function poleData(date) {
    function ring(a, b) { return [[-180, a], [180, a], [180, b], [-180, b], [-180, a]]; }
    return { type: "FeatureCollection", features: [
      { type: "Feature", properties: { c: poleCol(1, date) }, geometry: { type: "Polygon", coordinates: [ring(85, 89.99)] } },
      { type: "Feature", properties: { c: poleCol(-1, date) }, geometry: { type: "Polygon", coordinates: [ring(-89.99, -85)] } }] };
  }
  /* Day/Night ON also lights the basemap itself like the Earth from space (blue ocean, light land, white ice); OFF puts the clean dark globe back exactly. */
  var TONES = [["bg", "background-color", "#151a27", "#8d9a8e"], ["water", "fill-color", "#04060b", "#1f5fa8"], ["water", "fill-opacity", null, 1], ["ice", "fill-color", "#1a1f2b", "#eef4fa"],
    ["ice", "fill-opacity", 0.55, 0.95], ["admin-country", "line-color", "rgba(240,240,250,.26)", "rgba(12,24,44,.55)"], ["admin-state", "line-color", "rgba(240,240,250,.10)", "rgba(12,24,44,.28)"],
    ["park", "fill-color", "#121722", "#6f8a72"], ["landuse", "fill-color", "#151a26", "#9aa49c"]];
  var toneBase = {};
  function dayTone(on) {
    TONES.forEach(function (t) { try {
      if (!map.getLayer(t[0])) return; var k = t[0] + t[1];
      if (!(k in toneBase)) toneBase[k] = map.getPaintProperty(t[0], t[1]);
      map.setPaintProperty(t[0], t[1], on ? t[3] : toneBase[k]); } catch (e) {} });
  }
  var sunTimer = 0;
  function sunNote() { var s = sunPos(new Date()), la = s.dec * 180 / Math.PI, k = $("m3_sunkey");
    if (!k) { k = d.createElement("div"); k.id = "m3_sunkey"; k.className = "m3-sunkey"; k.setAttribute("role", "note"); ($("m3_keyrow") || d.body).appendChild(k); }
    k.innerHTML = '<span class="m3-sk"><i class="m3-skd"></i>Day</span><span class="m3-sk"><i class="m3-skn"></i>Night</span><em>Sun over ' + Math.abs(la).toFixed(0) + "°" + (la < 0 ? "S " : "N ") + Math.abs(s.lon).toFixed(0) + "°" + (s.lon < 0 ? "W" : "E") + "</em>";
    k.hidden = !st.sun; }
  function sunVis() {
    if (!ready) return;
    if (st.sun && !map.getLayer("sun")) {
      var coords = [[-180, 85.0511], [180, 85.0511], [180, -85.0511], [-180, -85.0511]];
      if (!map.getSource("sun")) map.addSource("sun", { type: "image", url: paintSun(), coordinates: coords });
      var before = map.getLayer("lbl-country") ? "lbl-country" : (map.getLayer("heat") ? "heat" : undefined);
      map.addLayer({ id: "sun", type: "raster", source: "sun", paint: { "raster-opacity": 1, "raster-fade-duration": 0, "raster-resampling": "linear" } }, before);
      if (!map.getSource("polecap")) map.addSource("polecap", { type: "geojson", data: poleData() });
      map.addLayer({ id: "polecap", type: "fill", source: "polecap", paint: { "fill-color": ["get", "c"], "fill-opacity": 1, "fill-antialias": false } }, before);
      clearInterval(sunTimer);
      sunTimer = setInterval(function () { if (st.sun && map.getSource("sun") && map.getSource("sun").updateImage) { map.getSource("sun").updateImage({ url: paintSun() }); try { map.getSource("polecap").setData(poleData()); } catch (e) {} sunNote(); } }, 60000);
    }
    ["sun", "polecap"].forEach(function (l) { if (map.getLayer(l)) map.setLayoutProperty(l, "visibility", st.sun ? "visible" : "none"); });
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
    if (Date.now() - lastInt < 9000 || map.isMoving() || map.getZoom() > 3.2 || d.hidden || !$("m3_card").hidden || !$("m3_panel").hidden && small()) { setTimeout(spinTick, 1200); return; }
    var c = map.getCenter(); c.lng -= 5.5;
    map.easeTo({ center: c, duration: 2000, easing: function (t) { return t; }, essential: false });
    map.once("moveend", function () { setTimeout(spinTick, 0); });
  }
  function userTouched() { lastInt = Date.now(); }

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
      feats.push({ type: "Feature", geometry: { type: "Point", coordinates: [x.o.lon, x.o.lat] }, properties: { p: 1 - Math.pow(1 - p, 2.2), c: x.o.r >= 7 ? RED : "#F0F0FA" } }); });
    map.getSource("rip").setData({ type: "FeatureCollection", features: feats });
    if (ripples.length) requestAnimationFrame(rafRip); else { rafOn = false; map.getSource("rip").setData({ type: "FeatureCollection", features: [] }); }
  }
  var toastT = 0, toastN = 0, toastLast = null;
  function toast(o) {
    toastN++; toastLast = o; var el = $("m3_toast");
    el.innerHTML = '<i class="m3-live on"></i><span><b>Live</b> · +' + toastN + " new signal" + (toastN === 1 ? "" : "s") + '</span><em>' + esc((o.loc || "").split(",")[0]) + "</em>";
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
    if (tgt) followTo(tgt);
    added.forEach(function (o, i) { if (pass(o, null, cut)) setTimeout(function () { ripple(o); toast(o); }, i * 450 + (o === tgt && !reduce ? 900 : 0)); });
    added.forEach(function (o) { if (typeof critFlash === "function") critFlash({ id: o.id, r: o.r, fs: o.fs || o.t, t: o.t, _qa: o._qa }); });
    setTimeout(function () { setPts(); }, 95000);   /* new-pin glow fades */
  }
  /* Follow new pins (off by default): glide the camera (globe or flat) to the newest pin at a zoom where the drop and ripple read clearly */
  function followTo(o) {
    if (!ready || !map || !st.follow) return;
    lastInt = Date.now(); hideTip(); lastFollowed = { id: o.id, lat: o.lat, lon: o.lon, loc: o.loc, at: Date.now() };
    var z = Math.min(Math.max(map.getZoom(), small() ? 4.4 : 5), 8);
    map.flyTo({ center: [o.lon, o.lat], zoom: z, pitch: st.northLock ? 0 : map.getPitch(), bearing: st.northLock ? 0 : 0, speed: 0.9, curve: 1.35, duration: reduce ? 0 : 2200, essential: true });
    function openFollowed() { openCard([o], 0); }
    if (reduce) openFollowed(); else map.once("moveend", openFollowed);
  }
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
    if (warming) ldSet(0.5, "Warming up the live Wire", "Waking the feed. This can take a few seconds");
    if (warming && !warmT) warmT = setTimeout(function () { warmT = 0; load(false); }, 8000); }
  /* the last good 24 h read is kept in this browser: a returning visit paints its pins and Type counts at once, before the network answers */
  var SNAP = "bnm3.snap.v1";
  function snapSave(j) { try { if (j.win !== "24h" || (j.counts && j.counts.warming) || !j.rows || j.rows.length < 100) return;
    localStorage.setItem(SNAP, JSON.stringify({ t: Date.now(), cols: j.cols, rows: j.rows })); } catch (e) {} }
  function snapLoad() { try { var x = JSON.parse(localStorage.getItem(SNAP) || "null");
    if (!x || !x.rows || Date.now() - x.t > 36 * 3600000) return;
    fromCols(x.cols, x.rows).forEach(function (o) { add(o, false); }); if (rows.length) { snapUsed = true; apply(); ldSet(0.5, "Signals restored", rows.length.toLocaleString() + " pins from your last visit"); } } catch (e) {} }
  /* one quiet read of every window right after the first paint, so Type chips can answer for 7 days, 30 days and All without another wait */
  function preloadAll() { preT = 0; if (haveWin.all || !loadedOnce) return;
    if (warming) { preT = setTimeout(preloadAll, 8000); return; }
    fetch("/api/signal/map3?win=all", { cache: "default" }).then(function (r) { if (!r.ok) throw r.status; return r.json(); }).then(function (j) {
      if (!j || j.same || !j.rows || (j.counts && j.counts.warming)) { preT = setTimeout(preloadAll, 12000); return; }
      fromCols(j.cols, j.rows).forEach(function (o) { add(o, false); }); haveWin.all = true; apply();
    }).catch(function () { preT = setTimeout(preloadAll, 20000); }); }
  /* tap a Type that has nothing in this window: widen to the nearest window that has it, and say so */
  function widenFor(kind) {
    function has(w) { var c = timeCut(w); return rows.some(function (o) { return o.k === kind && (!c || o.ts >= c); }); }
    if (has(st.time)) return;
    var order = ["24h", "7d", "30d", "all"], i0 = Math.max(0, order.indexOf(st.time));
    for (var i = i0 + 1; i < order.length; i++) if (has(order[i])) {
      st.time = order[i]; var lab = { "7d": "7 days", "30d": "30 days", all: "All time" }[order[i]];
      d.querySelectorAll("#m3_time button").forEach(function (x) { x.setAttribute("aria-pressed", String(x.getAttribute("data-v") === st.time)); });
      note("No " + (TL[kind] || kind) + " signals in this window", "Showing " + lab); return; } }
  var haveWin = {};
  function depth(w) { return w === "all" ? 4 : (w === "30d" || w === "30") ? 3 : (w === "7d" || w === "7") ? 2 : 1; }
  function needFetch(w) {
    var d0 = depth(w), max = 0;
    for (var k in haveWin) if (haveWin[k] && depth(k) > max) max = depth(k);
    return d0 > max;
  }
  function load(first) {
    first = first || !loadedOnce;   /* until one read succeeds, a re-read is the first read (no ripple storm) */
    var win = winOf();
    var q = "?win=" + encodeURIComponent(win) + (first ? "" : "&v=" + encodeURIComponent(curV) + "&_=" + Math.floor(Date.now() / 15000));
    return fetch("/api/signal/map3" + q, { cache: first ? "default" : "no-store" }).then(function (r) { if (!r.ok) throw r.status; return r.json(); }).then(function (j) {
      if (j.same) { counts = j.counts || counts; setWarm(); return; }
      counts = j.counts || counts; setWarm(); loadedOnce = true; curV = j.v || ""; ldSet(0.65, "Signals received", (j.rows ? j.rows.length : 0).toLocaleString() + " from the last 24 hours"); if (!warming) haveWin[j.win || win] = true; snapSave(j);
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
    }).catch(function () { if (first) $("m3_count").textContent = "Signals are loading slowly. Retrying…"; });
  }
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
    var hv = ev.heat || {}, got = [], need = [];
    fromCols(hv.cols, hv.rows).forEach(function (h) {
      var it = items[h.id] || {};
      if (!okLL(h.lat, h.lon) || (h.tier && h.tier !== "exact" && h.tier !== "approx") || !h.place || GENERIC.test(h.place)) { need.push(h.id); return; }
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
    var c = $("m3_card"), href = "/wire/" + encodeURIComponent(o.id);   /* Matt t181u: our own write-up page, never the outside source (the source stays listed on that page) */
    var nav = group.length > 1 ? '<div class="m3-step"><button type="button" class="m3-sb" data-s="-1" aria-label="Previous story">&#8249;</button><span>' + (gi + 1) + " of " + group.length + ' here</span><button type="button" class="m3-sb" data-s="1" aria-label="Next story">&#8250;</button></div>' : "";
    c.innerHTML = '<div class="m3-grab" aria-hidden="true"></div><button type="button" class="m3-x m3-cx" aria-label="Close">' + '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>' +
      '<div class="m3-tt"><span class="m3-sev ' + band(o.r) + '" title="Severity ' + o.r + ' of 10">' + o.r + '<small>/10</small></span><span class="m3-cat"><i style="background:' + esc(TC[o.k]) + '"></i>' + esc(TL[o.k] || "Other") + "</span>" +
      '<span class="m3-reg">' + esc(RL[o.g] || "") + "</span></div>" +
      '<h2 class="m3-h">' + esc(o.h) + "</h2>" + '<p class="m3-s" id="m3_sum">' + esc(o.s || "") + "</p>" +
      '<dl class="m3-meta"><div><dt>Location</dt><dd>' + esc(o.loc) + (o.approx ? ' <em>(' + esc((o.prec || "area").toLowerCase()) + " level)</em>" : "") + "</dd></div>" +
      "<div><dt>Time</dt><dd>" + esc(et(o.t)) + " · " + esc(ago(o.t)) + "</dd></div><div><dt>Source</dt><dd>" + esc(o.src || "—") + "</dd></div></dl>" +
      '<div class="m3-act"><a class="m3-read" href="' + esc(href) + '">Read full story<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg></a>' +
      '<button type="button" class="m3-zoomto">Zoom here</button></div>' +
      '<a class="m3-post" id="m3_post" href="' + esc(o.xu || xIntent(o)) + '" target="_blank" rel="noopener noreferrer">Post on X</a>' + nav;
    c.hidden = false; requestAnimationFrame(function () { c.classList.add("on"); });
    /* the summary and the 5-hashtag Post on X link come from the same server code /wire uses; until they arrive the pill already opens X with the full headline and our story link */
    if (!o.s || !o.xu) fetch("/api/signal/map3/item?id=" + encodeURIComponent(o.id)).then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
      if (!j || group[gi] !== o) return;
      if (j.s || j.d) { o.s = o.s || j.s || j.d; var e = $("m3_sum"); if (e) e.textContent = o.s; }
      if (j.xu) { o.xu = j.xu; var a = $("m3_post"); if (a) a.href = j.xu; } }).catch(function () {});
    c.querySelector(".m3-cx").onclick = closeCard;
    c.querySelector(".m3-zoomto").onclick = function () { userTouched(); map.flyTo({ center: [o.lon, o.lat], zoom: Math.max(map.getZoom(), o.approx ? 5 : 10), duration: 1600, essential: true }); };
    c.querySelectorAll(".m3-sb").forEach(function (b) { b.onclick = function () { var n = (gi + (+b.getAttribute("data-s")) + group.length) % group.length; openCard(group, n); }; });
  }
  function closeCard() { var c = $("m3_card"); c.classList.remove("on"); setTimeout(function () { c.hidden = true; }, 250); }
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
      st[key] = b.getAttribute("data-v"); if (key === "rad") { st.rad = +st.rad; drawRad(true); } apply(); });
  }
  function chips(id, attr, key) {
    $(id).addEventListener("click", function (e) { var b = e.target.closest("button[" + attr + "]"); if (!b) return; var v = b.getAttribute(attr);
      st[key][v] = !st[key][v]; b.setAttribute("aria-pressed", String(!!st[key][v])); if (key === "k" && st.k[v]) widenFor(v); apply(); });
  }
  function circle(lat, lon, mi) {
    var pts = [], R = 3958.8, p = Math.PI / 180, dr = mi / R;
    for (var i = 0; i <= 96; i++) { var b = (i / 96) * 2 * Math.PI, la = Math.asin(Math.sin(lat * p) * Math.cos(dr) + Math.cos(lat * p) * Math.sin(dr) * Math.cos(b));
      var lo = lon * p + Math.atan2(Math.sin(b) * Math.sin(dr) * Math.cos(lat * p), Math.cos(dr) - Math.sin(lat * p) * Math.sin(la)); pts.push([lo / p, la / p]); }
    return { type: "Feature", geometry: { type: "Polygon", coordinates: [pts] }, properties: {} };
  }
  function drawRad(fly) {
    if (!ready) return;
    map.getSource("rad").setData({ type: "FeatureCollection", features: st.loc ? [circle(st.loc.lat, st.loc.lon, st.rad)] : [] });
    if (st.loc && fly) { var z = Math.max(3, Math.min(11, 9.6 - Math.log2(st.rad / 10))); userTouched(); map.flyTo({ center: [st.loc.lon, st.loc.lat], zoom: z, duration: reduce ? 0 : 2200, essential: true }); }
  }
  function setPanel(open) {
    if (open) setKey(false);
    var p = $("m3_panel"); $("m3_fbtn").setAttribute("aria-expanded", String(open));
    if (open) { p.hidden = false; requestAnimationFrame(function () { p.classList.add("on"); }); d.body.classList.add("m3-pon"); }
    else { p.classList.remove("on"); d.body.classList.remove("m3-pon"); setTimeout(function () { if (!p.classList.contains("on")) p.hidden = true; }, 300); }
  }
  function setKey(open) { $("m3_keybtn").setAttribute("aria-expanded", String(open)); $("m3_key").hidden = !open; }
  function controls() {
    $("m3_keybtn").onclick = function () { setKey($("m3_key").hidden); };
    $("m3_keyx").onclick = function () { setKey(false); $("m3_keybtn").focus(); };
    d.addEventListener("pointerdown", function (e) { if (!$("m3_key").hidden && !e.target.closest("#m3_key,#m3_keybtn")) setKey(false); });
    $("m3_fbtn").onclick = function () { setPanel($("m3_panel").hidden); };
    $("m3_pclose").onclick = $("m3_done").onclick = function () { setPanel(false); };
    var qt = 0; $("m3_q").addEventListener("input", function () { clearTimeout(qt); var v = this.value; qt = setTimeout(function () { st.q = v.trim().slice(0, 80); apply(); }, 160); });
    chips("m3_types", "data-k", "k"); chips("m3_regs", "data-g", "g");
    d.querySelectorAll("[data-clear]").forEach(function (b) { b.onclick = function () { var k = b.getAttribute("data-clear"); st[k] = {};
      d.querySelectorAll(k === "k" ? "#m3_types button" : "#m3_regs button").forEach(function (x) { x.setAttribute("aria-pressed", "false"); }); apply(); }; });
    seg("m3_rad", "rad"); seg("m3_sev", "sev"); seg("m3_lyr", null, true);
    $("m3_time").addEventListener("click", function (e) {
      var b = e.target.closest("button[data-v]"); if (!b) return;
      st.time = b.getAttribute("data-v") || "24h";
      $("m3_time").querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
      if (needFetch(st.time)) load(false); else apply();
    });
    $("m3_locf").addEventListener("submit", function (e) { e.preventDefault(); var q = $("m3_loc").value.trim(), m = $("m3_locmsg");
      if (!q) { st.loc = null; m.hidden = true; drawRad(false); apply(); return; }
      m.hidden = false; m.textContent = "Finding " + q + "…";
      fetch("/api/wire_tl/geo?q=" + encodeURIComponent(q)).then(function (r) { return r.json(); }).then(function (j) {
        if (!j || !j.ok || !j.place) { m.textContent = (j && j.message) || "We couldn't find that place."; return; }
        st.loc = { lat: +j.place.lat, lon: +j.place.lon, label: j.place.label || q }; m.textContent = "Within " + st.rad + " mi of " + st.loc.label;
        drawRad(true); apply(); if (small()) setPanel(false);
      }).catch(function () { m.textContent = "Location lookup failed. Try again."; }); });
    $("m3_clear").onclick = function () {
      st.q = ""; st.k = {}; st.g = {}; st.loc = null; st.time = "24h"; st.sev = ""; $("m3_q").value = ""; $("m3_loc").value = ""; $("m3_locmsg").hidden = true;
      d.querySelectorAll("#m3_types button,#m3_regs button").forEach(function (x) { x.setAttribute("aria-pressed", "false"); });
      [["m3_time", "24h"], ["m3_sev", ""]].forEach(function (a) { $(a[0]).querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", String(x.getAttribute("data-v") === a[1])); }); });
      drawRad(false); apply(); };
    $("m3_follow").onclick = function () { st.follow = !st.follow; this.setAttribute("aria-checked", String(st.follow));
      $("m3_follow_s").textContent = st.follow ? "On · the map glides to each new pin and opens its story" : "Off · the map stays where you put it"; };
    /* Matt t196u: the compass only turns the view back to north when tapped. It never locks, and nothing in the map forces north while you spin. */
    $("m3_north").onclick = function () {
      if (!map) return; userTouched(); st.northLock = false;
      this.setAttribute("aria-pressed", "false"); this.setAttribute("aria-label", "Face north"); this.title = "Face north";
      map.easeTo({ bearing: 0, pitch: 0, duration: reduce ? 0 : 600, essential: true });
      setNeedle();
    };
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
      if (j === "world") { goHome(); return; } var v = JUMP[j]; map.flyTo({ center: v[0], zoom: small() ? v[1] - 0.6 : v[1], pitch: 0, bearing: 0, duration: reduce ? 0 : 2200, essential: true }); });
    $("m3_toast").onclick = function () { if (toastLast && map) { userTouched(); map.flyTo({ center: [toastLast.lon, toastLast.lat], zoom: Math.max(map.getZoom(), 5), duration: 1800 }); } };
    d.addEventListener("keydown", function (e) { if (e.key === "Escape") { if (!$("m3_key").hidden) setKey(false); else if (!$("m3_card").hidden) closeCard(); else if (!$("m3_panel").hidden) setPanel(false); } });
    if (!small()) setPanel(false);
  }

  /* the shared Refresh button: the server drops caches and asks for anything newer, then the map re-reads */
  function refreshNow(btn) {
    var R = W.BNRefresh, b = btn || $("bnm_ref"), n0 = rows.length;
    if (b && R && R.isBusy && R.isBusy(b)) return Promise.resolve(0);
    if (b && R) { R.busy(b, true); R.stage(b, 8); }
    return (W.BNRT ? (R && b && R.stage(b, 25), BNRT.refresh()) : Promise.resolve({})).then(function () { if (b && R) R.stage(b, 60); return load(false); }).then(function () {
      var n = Math.max(0, rows.length - n0); if (b && R) { R.stage(b, 100); setTimeout(function () { R.busy(b, false); R.done && R.done(b, n ? n + " new" : "Updated"); }, reduce ? 0 : 220); } return n;
    }).catch(function () { if (b && R) { R.stage(b, 100); R.busy(b, false); } return 0; });
  }
  W.bnRefreshPage = function () { return refreshNow($("bnm_ref")); };
  function start() {
    controls(); boot();
    if (W.BNRefresh && $("bnm_ref")) BNRefresh.bind($("bnm_ref"), function () { return refreshNow($("bnm_ref")); });
    snapLoad(); load(true);
    setInterval(function () { if (!d.hidden) load(false); }, 15000);
    if (W.BNRT) { BNRT.onMode(function (m) { rtMode = m; countLine(); }); BNRT.on(onRT); }
    setInterval(function () { if (!$("m3_card").hidden && group[gi]) { /* keep "x min ago" fresh */ } countLine(); }, 30000);
  }
  if (d.readyState === "loading") d.addEventListener("DOMContentLoaded", start); else start();

  /* Critical Alert (same as /wire): full-red #e01212 for 5s + War Room DEFCON Pulse #14.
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
  function critMuted(){return !!(W.BN_CRIT_OFF||W.BN_CRIT_MUTE)}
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
    var el=$("tl_crit");if(el)el.remove();
    critStopTone();
  }
  function showCrit(){
    if(W.BN_CRIT_OFF)return;
    hideCrit();
    var el=d.createElement("div");
    el.id="tl_crit";el.setAttribute("role","alert");el.setAttribute("aria-live","assertive");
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
    showCrit();
  }
  W.bnCritAlert=showCrit;
  W.bnCritHide=hideCrit;
  W.bnCritPlay=critPlayTone;
  W.bnCritAudioState=function(){var el=CRIT_AUD.el,src=CRIT_AUD.src;return{unlocked:!!CRIT_AUD.unlocked,hasBuf:!!CRIT_AUD.buf,hasEl:!!el,playing:!!(src||(el&&!el.paused&&!el.ended)),t:el?el.currentTime:0,muted:critMuted(),url:CRIT_AUDIO_URL,ac:!!CRIT_AUD.ac}};
  W.bnCritTest=function(rk,id,extra){var it={id:id||("crit-test-"+Date.now()),r:rk,fs:new Date().toISOString(),_qa:1};if(extra){for(var k in extra)if(Object.prototype.hasOwnProperty.call(extra,k))it[k]=extra[k]}critFlash(it);return!!document.getElementById("tl_crit")};


})();
