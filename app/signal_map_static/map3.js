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
  var st = { q: "", k: {}, g: {}, loc: null, rad: 25, time: "", sev: "", heat: true, pins: true, lights: false, follow: false };
  var ripples = [], rafOn = false, counts = null, rtMode = "off";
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
  function timeCut() {
    var w = st.time; if (!w) return 0;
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
  function nActive() { return (anyOn(st.k) ? 1 : 0) + (anyOn(st.g) ? 1 : 0) + (st.loc ? 1 : 0) + (st.time ? 1 : 0) + (st.sev ? 1 : 0) + (st.q ? 1 : 0); }
  function apply() {
    var cut = timeCut();
    shown = rows.filter(function (o) { return pass(o, null, cut); });
    var ck = {}, cg = {};
    rows.forEach(function (o) { if (pass(o, "k", cut)) ck[o.k] = (ck[o.k] || 0) + 1; if (pass(o, "g", cut)) cg[o.g] = (cg[o.g] || 0) + 1; });
    d.querySelectorAll("#m3_types [data-n]").forEach(function (e) { var n = ck[e.getAttribute("data-n")] || 0; e.textContent = n ? n.toLocaleString() : "0"; e.parentNode.classList.toggle("m3-zero", !n); });
    d.querySelectorAll("#m3_regs [data-n]").forEach(function (e) { var n = cg[e.getAttribute("data-n")] || 0; e.textContent = n ? n.toLocaleString() : "0"; e.parentNode.classList.toggle("m3-zero", !n); });
    var n = nActive(); $("m3_fn").hidden = !n; $("m3_fn").textContent = n;
    $("m3_dn").textContent = shown.length.toLocaleString();
    $("m3_pn").textContent = n ? n + " active" : "";
    countLine();
    if (ready) { setPts(); map.getSource("heat").setData(fc(shown)); }
  }
  function countLine() {
    var n = shown.length, tot = rows.length;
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
        { id: "water", type: "fill", source: "omt", "source-layer": "water", paint: { "fill-color": "#04060b", "fill-opacity": ["interpolate", ["linear"], ["zoom"], 0, 0.82, 5, 0.95, 8, 1] } },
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
    W.__m3 = { map: function () { return map; }, rows: function () { return shown.length; }, inject: function (o) { return injectNew(o); }, state: function () { return st; }, all: function () { return rows.length; }, landed: function () { return landedLog; }, lastFollow: function () { return lastFollowed; } };   /* QA hook */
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
      ready = true; apply(); layerVis(); wire(); veilWhenDrawn();
      if (spin) spinTick();
    });
  }
  function veil(on) { $("m3_veil").classList.toggle("off", !on); d.body.classList.toggle("m3-ready", !on); }
  function veilWhenDrawn() { var done = false; function go() { if (done) return; done = true; veil(false); }
    map.once("idle", go); setTimeout(go, 6000); }
  function layerVis() { if (!ready) return;
    map.setLayoutProperty("heat", "visibility", st.heat ? "visible" : "none");
    ["cl-h", "cl", "cl-n", "pin-h", "pin", "pin2-h", "pin2"].forEach(function (l) { map.setLayoutProperty(l, "visibility", st.pins ? "visible" : "none"); });
    lightsVis(); }
  /* City lights are OFF at first load (the clean dark globe). The Black Marble image is only requested when the user turns them on. */
  function lightsVis() { if (!ready) return;
    if (st.lights && !map.getLayer("lights")) {
      map.addSource("bm", { type: "image", url: "/api/signal/" + ((touch || small()) ? "bm2048.webp" : "bm4096.webp") + "?v=1",
        coordinates: [[-180, 85.0511], [180, 85.0511], [180, -85.0511], [-180, -85.0511]] });
      map.addLayer({ id: "lights", type: "raster", source: "bm", maxzoom: 7.5, paint: { "raster-saturation": -1, "raster-contrast": 0.35, "raster-brightness-max": 0.92,
        "raster-opacity": ["interpolate", ["linear"], ["zoom"], 0, 0.95, 3.5, 0.85, 5.5, 0.35, 7.5, 0], "raster-fade-duration": 0, "raster-resampling": "linear" } }, "water");
    }
    if (map.getLayer("lights")) map.setLayoutProperty("lights", "visibility", st.lights ? "visible" : "none"); }

  /* auto-spin on the globe until the user touches it */
  function spinTick() {
    if (!spin || !ready || !globe) return;
    if (Date.now() - lastInt < 9000 || map.isMoving() || map.getZoom() > 3.2 || d.hidden || !$("m3_card").hidden || !$("m3_panel").hidden && small()) { setTimeout(spinTick, 1200); return; }
    var c = map.getCenter(); c.lng -= 5.5;
    map.easeTo({ center: c, duration: 2000, easing: function (t) { return t; }, essential: false });
    map.once("moveend", function () { setTimeout(spinTick, 0); });
  }
  function userTouched() { lastInt = Date.now(); }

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
    setTimeout(function () { setPts(); }, 95000);   /* new-pin glow fades */
  }
  /* Follow new pins (off by default): glide the camera (globe or flat) to the newest pin at a zoom where the drop and ripple read clearly */
  function followTo(o) {
    if (!ready || !map || !st.follow) return;
    lastInt = Date.now(); hideTip(); lastFollowed = { id: o.id, lat: o.lat, lon: o.lon, loc: o.loc, at: Date.now() };
    var z = Math.min(Math.max(map.getZoom(), small() ? 4.4 : 5), 8);
    map.flyTo({ center: [o.lon, o.lat], zoom: z, pitch: 0, bearing: 0, speed: 0.9, curve: 1.35, duration: reduce ? 0 : 2200, essential: true });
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
  function load(first) {
    first = first || !loadedOnce;   /* until one read succeeds, a re-read is the first read (no ripple storm) */
    return fetch("/api/signal/map3" + (first ? "" : "?v=" + encodeURIComponent(curV) + "&_=" + Math.floor(Date.now() / 15000)), { cache: first ? "default" : "no-store" }).then(function (r) { if (!r.ok) throw r.status; return r.json(); }).then(function (j) {
      if (j.same) { counts = j.counts || counts; return; }       /* nothing changed since the last read: a few bytes, no redraw */
      counts = j.counts || counts; loadedOnce = true; curV = j.v || "";
      var list = fromCols(j.cols, j.rows), fresh = [];
      var seen = {}; list.forEach(function (o) { seen[o.id] = 1; });
      if (!first) { rows = rows.filter(function (o) { return seen[o.id] || o.hist || Date.now() - o.ts > 6 * 86400000 || (o.nw && Date.now() - o.nw < 600000); }); var m = {}; rows.forEach(function (o) { m[o.id] = o; }); byId = m; }
      list.forEach(function (o) {
        var isNew = !first && !byId[o.id] && (Date.parse(o.fs || o.t) || 0) > Date.now() - 45 * 60000;
        var x = add(o, isNew); if (x && isNew) fresh.push(x);
      });
      if (first || !fresh.length) { if (first) firstLoad = Date.now(); apply(); } else landed(fresh);
      if (!histOn) { histOn = true; setTimeout(loadHist, first ? 300 : 0); }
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
  var group = [], gi = 0;
  function openCard(list, i) {
    group = list; gi = i || 0; var o = group[gi]; if (!o) return; hideTip();
    var c = $("m3_card"), href = /^https?:\/\//i.test(o.u || "") ? o.u : "/wire";
    var nav = group.length > 1 ? '<div class="m3-step"><button type="button" class="m3-sb" data-s="-1" aria-label="Previous story">&#8249;</button><span>' + (gi + 1) + " of " + group.length + ' here</span><button type="button" class="m3-sb" data-s="1" aria-label="Next story">&#8250;</button></div>' : "";
    c.innerHTML = '<div class="m3-grab" aria-hidden="true"></div><button type="button" class="m3-x m3-cx" aria-label="Close">' + '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>' +
      '<div class="m3-tt"><span class="m3-sev ' + band(o.r) + '" title="Severity ' + o.r + ' of 10">' + o.r + '<small>/10</small></span><span class="m3-cat"><i style="background:' + esc(TC[o.k]) + '"></i>' + esc(TL[o.k] || "Other") + "</span>" +
      '<span class="m3-reg">' + esc(RL[o.g] || "") + "</span></div>" +
      '<h2 class="m3-h">' + esc(o.h) + "</h2>" + '<p class="m3-s" id="m3_sum">' + esc(o.s || "") + "</p>" +
      '<dl class="m3-meta"><div><dt>Location</dt><dd>' + esc(o.loc) + (o.approx ? ' <em>(' + esc((o.prec || "area").toLowerCase()) + " level)</em>" : "") + "</dd></div>" +
      "<div><dt>Time</dt><dd>" + esc(et(o.t)) + " · " + esc(ago(o.t)) + "</dd></div><div><dt>Source</dt><dd>" + esc(o.src || "—") + "</dd></div></dl>" +
      '<div class="m3-act"><a class="m3-read" href="' + esc(href) + '"' + (href !== "/wire" ? ' target="_blank" rel="noopener"' : "") + ">Read the full story<svg viewBox=\"0 0 24 24\" aria-hidden=\"true\"><path d=\"M7 17L17 7M9 7h8v8\"/></svg></a>" +
      '<button type="button" class="m3-zoomto">Zoom here</button></div>' + nav;
    c.hidden = false; requestAnimationFrame(function () { c.classList.add("on"); });
    if (!o.s) fetch("/api/signal/map3/item?id=" + encodeURIComponent(o.id)).then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
      if (j && (j.s || j.d) && group[gi] === o) { o.s = j.s || j.d; var e = $("m3_sum"); if (e) e.textContent = o.s; } }).catch(function () {});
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
      if (multi) { st[b.getAttribute("data-v")] = b.getAttribute("aria-pressed") !== "true"; b.setAttribute("aria-pressed", String(st[b.getAttribute("data-v")])); layerVis(); return; }
      $(id).querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
      st[key] = b.getAttribute("data-v"); if (key === "rad") { st.rad = +st.rad; drawRad(true); } apply(); });
  }
  function chips(id, attr, key) {
    $(id).addEventListener("click", function (e) { var b = e.target.closest("button[" + attr + "]"); if (!b) return; var v = b.getAttribute(attr);
      st[key][v] = !st[key][v]; b.setAttribute("aria-pressed", String(!!st[key][v])); apply(); });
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
    var p = $("m3_panel"); $("m3_fbtn").setAttribute("aria-expanded", String(open));
    if (open) { p.hidden = false; requestAnimationFrame(function () { p.classList.add("on"); }); d.body.classList.add("m3-pon"); }
    else { p.classList.remove("on"); d.body.classList.remove("m3-pon"); setTimeout(function () { if (!p.classList.contains("on")) p.hidden = true; }, 300); }
  }
  function controls() {
    $("m3_fbtn").onclick = function () { setPanel($("m3_panel").hidden); };
    $("m3_pclose").onclick = $("m3_done").onclick = function () { setPanel(false); };
    var qt = 0; $("m3_q").addEventListener("input", function () { clearTimeout(qt); var v = this.value; qt = setTimeout(function () { st.q = v.trim().slice(0, 80); apply(); }, 160); });
    chips("m3_types", "data-k", "k"); chips("m3_regs", "data-g", "g");
    d.querySelectorAll("[data-clear]").forEach(function (b) { b.onclick = function () { var k = b.getAttribute("data-clear"); st[k] = {};
      d.querySelectorAll(k === "k" ? "#m3_types button" : "#m3_regs button").forEach(function (x) { x.setAttribute("aria-pressed", "false"); }); apply(); }; });
    seg("m3_rad", "rad"); seg("m3_time", "time"); seg("m3_sev", "sev"); seg("m3_lyr", null, true);
    $("m3_locf").addEventListener("submit", function (e) { e.preventDefault(); var q = $("m3_loc").value.trim(), m = $("m3_locmsg");
      if (!q) { st.loc = null; m.hidden = true; drawRad(false); apply(); return; }
      m.hidden = false; m.textContent = "Finding " + q + "…";
      fetch("/api/wire_tl/geo?q=" + encodeURIComponent(q)).then(function (r) { return r.json(); }).then(function (j) {
        if (!j || !j.ok || !j.place) { m.textContent = (j && j.message) || "We couldn't find that place."; return; }
        st.loc = { lat: +j.place.lat, lon: +j.place.lon, label: j.place.label || q }; m.textContent = "Within " + st.rad + " mi of " + st.loc.label;
        drawRad(true); apply(); if (small()) setPanel(false);
      }).catch(function () { m.textContent = "Location lookup failed. Try again."; }); });
    $("m3_clear").onclick = function () {
      st.q = ""; st.k = {}; st.g = {}; st.loc = null; st.time = ""; st.sev = ""; $("m3_q").value = ""; $("m3_loc").value = ""; $("m3_locmsg").hidden = true;
      d.querySelectorAll("#m3_types button,#m3_regs button").forEach(function (x) { x.setAttribute("aria-pressed", "false"); });
      [["m3_time", ""], ["m3_sev", ""]].forEach(function (a) { $(a[0]).querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", String(x.getAttribute("data-v") === a[1])); }); });
      drawRad(false); apply(); };
    $("m3_follow").onclick = function () { st.follow = !st.follow; this.setAttribute("aria-checked", String(st.follow));
      $("m3_follow_s").textContent = st.follow ? "On · the map glides to each new pin" : "Off · the map stays where you put it"; };
    $("m3_zin").onclick = function () { userTouched(); map && map.zoomIn({ duration: 400 }); };
    $("m3_zout").onclick = function () { userTouched(); map && map.zoomOut({ duration: 400 }); };
    $("m3_reset").onclick = function () { if (!map) return; var h = HOME(); lastInt = 0; map.flyTo({ center: h.center, zoom: h.zoom, pitch: 0, bearing: 0, duration: reduce ? 0 : 1800, essential: true }); };
    $("m3_proj").onclick = function () { if (!map) return; globe = !globe; map.setProjection({ type: globe ? "globe" : "mercator" });
      $("m3_projl").textContent = globe ? "2D" : "3D"; this.setAttribute("aria-label", globe ? "Switch to flat map" : "Switch to 3D globe"); d.body.classList.toggle("m3-flat", !globe);
      if (!globe && map.getZoom() < 1.2) map.easeTo({ zoom: small() ? 0.9 : 1.6, duration: 500 }); if (globe && spin) spinTick(); };
    $("m3_spin").onclick = function () { spin = !spin; this.setAttribute("aria-pressed", String(spin)); this.setAttribute("aria-label", spin ? "Pause the globe spin" : "Spin the globe"); if (spin) { lastInt = 0; spinTick(); } else if (map) map.stop(); };
    $("m3_jump").addEventListener("click", function (e) { var b = e.target.closest("button[data-j]"); if (!b || !map) return; userTouched(); var j = b.getAttribute("data-j");
      if (j === "world") { $("m3_reset").onclick(); return; } var v = JUMP[j]; map.flyTo({ center: v[0], zoom: small() ? v[1] - 0.6 : v[1], pitch: 0, bearing: 0, duration: reduce ? 0 : 2200, essential: true }); });
    $("m3_toast").onclick = function () { if (toastLast && map) { userTouched(); map.flyTo({ center: [toastLast.lon, toastLast.lat], zoom: Math.max(map.getZoom(), 5), duration: 1800 }); } };
    d.addEventListener("keydown", function (e) { if (e.key === "Escape") { if (!$("m3_card").hidden) closeCard(); else if (!$("m3_panel").hidden) setPanel(false); } });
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
    load(true);
    setInterval(function () { if (!d.hidden) load(false); }, 15000);
    if (W.BNRT) { BNRT.onMode(function (m) { rtMode = m; countLine(); }); BNRT.on(onRT); }
    setInterval(function () { if (!$("m3_card").hidden && group[gi]) { /* keep "x min ago" fresh */ } countLine(); }, 30000);
  }
  if (d.readyState === "loading") d.addEventListener("DOMContentLoaded", start); else start();
})();
