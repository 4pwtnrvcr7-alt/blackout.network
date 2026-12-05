/* BLACKOUT.NETWORK photoreal globe for /map (Matt t489u, Dec 4 2026). Loaded after map3.js; talks to it only through window.__m3 and window.bnGlobe.
   - Sky: a WebGL canvas behind the MapLibre canvas. Real stars from the Yale Bright Star Catalogue (9,096 stars to V 6.5, J2000 positions,
     B-V colours), the Milky Way from NASA SVS Deep Star Maps 2020 (Gaia DR2 / Hipparcos / Tycho-2, celestial plate carree), real galaxies
     (M31, M33, LMC, SMC) and the Orion Nebula at their J2000 RA/Dec, and the Sun at its real direction. The sky is turned by Greenwich
     sidereal time, so the stars behind the Earth are the ones really behind it from that viewpoint.
   - Earth: NASA GIBS Blue Marble Shaded Relief + Bathymetry (public domain) to zoom 8, EOX Sentinel-2 cloudless 2016 (CC BY 4.0) from zoom 6,
     AWS Terrain Tiles hillshade from zoom 5, over a low-res Blue Marble mosaic that is always underneath (nothing can go black).
   - Sun: day/night from the real subsolar point, twilight, ocean glint, NASA Black Marble city lights on the night side; MapLibre's
     Rayleigh/Mie atmosphere is lit from the real Sun.
   - Aurora: NOAA SWPC OVATION nowcast (via /api/signal/aurora), drawn as soft moving light on the night side.
   Toggles (Layers + tools sheet): Satellite, Stars, Atmosphere, Aurora; saved in localStorage. */
(function () {
  "use strict";
  var W = window, d = document, R = Math.PI / 180;
  var LSK = { photo: "bn.g3.photo", stars: "bn.g3.stars", atmo: "bn.g3.atmo", aurora: "bn.g3.aurora", sun: "bn.g3.sun" };
  function lsGet(k, def) { try { var v = localStorage.getItem(k); return v === null ? def : v === "1"; } catch (e) { return def; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v ? "1" : "0"); } catch (e) {} }
  var S = { photo: lsGet(LSK.photo, true), stars: lsGet(LSK.stars, true), atmo: lsGet(LSK.atmo, true), aurora: lsGet(LSK.aurora, true) };
  var qs = {}; try { (location.search || "").replace(/^\?/, "").split("&").forEach(function (p) { var kv = p.split("="); if (kv[0]) qs[kv[0]] = decodeURIComponent(kv[1] || ""); }); } catch (e) {}
  if (qs.g3 === "0") return;   /* kill switch: /map?g3=0 is the plain map exactly as before */
  var touch = matchMedia("(pointer:coarse)").matches, small = innerWidth < 700 || innerHeight < 500;
  var mem = navigator.deviceMemory || 8, cores = navigator.hardwareConcurrency || 8;
  var weak = mem <= 3 || cores <= 3 || qs.g3lo === "1";
  var reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var AV = "?v=g3a";
  var AURORA_LIVE = true;    /* increment 2 turns on the OVATION aurora (needs /api/signal/aurora) */
  if (!AURORA_LIVE) S.aurora = false;
  var A = {
    under: "/api/signal/" + (small || weak ? "earth1024.webp" : "earth2048.webp") + AV,
    sky: "/api/signal/" + (small || weak ? "milkyway2048.webp" : "milkyway2048.webp") + AV,
    sky2: (small || weak) ? null : "/api/signal/milkyway4096.webp" + AV,
    stars: "/api/signal/stars.bin" + AV,
    lights: "/api/signal/" + (small || weak ? "bm2048.webp" : "bm4096.webp") + "?v=1"
  };
  var GIBS = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_ShadedRelief_Bathymetry/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg";
  var EOX = "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg";
  var DEM = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";
  var COORDS = [[-180, 85.0511], [180, 85.0511], [180, -85.0511], [-180, -85.0511]];
  var map = null, isReady = false, readyCbs = [], st0 = null, layersOn = false, sunOn = true;
  var need = { under: 0, sky: 0, stars: 0, night: 0 }, log = [];
  function L(m) { log.push(Math.round(performance.now()) + " " + m); if (log.length > 80) log.shift(); }
  function checkReady() {
    if (isReady || !(need.under && need.sky && need.stars && need.night && layersOn)) return;
    isReady = true; L("ready"); var cbs = readyCbs.splice(0); cbs.forEach(function (f) { try { f(); } catch (e) {} });
    setTimeout(warmGlobal, 1500);
  }
  /* never hold the map back forever: after 9 s the globe reports ready with whatever it has (the underlay is the only must-have for no-black) */
  setTimeout(function () { if (!isReady) { L("ready by timeout " + JSON.stringify(need) + " layers " + layersOn); need.sky = need.stars = need.night = 1; checkReady(); } }, 9000);
  setTimeout(function () { if (!isReady) { L("ready by hard cap " + JSON.stringify(need) + " layers " + layersOn); need.under = 1; layersOn = true; checkReady(); } }, 20000);

  /* ---------- small math ---------- */
  function sm(a, b, x) { var t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); }
  function sunNow(t) {
    var d0 = ((t || Date.now()) - Date.UTC(2000, 0, 1, 12)) / 864e5;
    var g = (357.529 + 0.98560028 * d0) * R, Ls = (280.459 + 0.98564736 * d0) * R + (1.915 * Math.sin(g) + 0.020 * Math.sin(2 * g)) * R;
    var e = (23.439 - 0.00000036 * d0) * R, dec = Math.asin(Math.sin(e) * Math.sin(Ls)), ra = Math.atan2(Math.cos(e) * Math.sin(Ls), Math.cos(Ls));
    var gh = (18.697374558 + 24.06570982441908 * d0) % 24; if (gh < 0) gh += 24;
    var gmst = gh * 15 * R, lon = ra - gmst; lon = Math.atan2(Math.sin(lon), Math.cos(lon));
    return { dec: dec, ra: ra, gmst: gmst, lon: lon };
  }
  function v3(ra, dec) { return [Math.cos(dec) * Math.cos(ra), Math.cos(dec) * Math.sin(ra), Math.sin(dec)]; }
  function cross(a, b) { return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]; }
  function nrm(a) { var l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l]; }

  /* ---------- sky renderer ---------- */
  var SK = { cv: null, gl: null, pb: null, ps: null, buf: null, sbuf: null, nStars: 0, tex: null, texOK: false, w: 0, h: 0, dpr: 1, lost: false, frames: 0 };
  /* galaxies and the Orion Nebula: J2000 RA/Dec (deg), semi-major axis (deg), axis ratio, position angle (deg E of N), brightness, kind */
  var GAL = [
    [10.6847, 41.2690, 1.55, 0.32, 35, 0.55, 0],    /* M31 Andromeda Galaxy, 190' x 60' */
    [23.4621, 30.6599, 0.55, 0.59, 23, 0.22, 0],    /* M33 Triangulum Galaxy, 70.8' x 41.7' */
    [80.8938, -69.7561, 4.6, 0.85, 170, 0.10, 1],   /* Large Magellanic Cloud */
    [13.1867, -72.8286, 2.3, 0.64, 45, 0.09, 1],    /* Small Magellanic Cloud */
    [83.8221, -5.3911, 0.45, 0.9, 0, 0.30, 2]       /* M42 Orion Nebula, 65' x 60' */
  ];
  var VS = "attribute vec2 p;varying vec2 q;void main(){q=p;gl_Position=vec4(p,0.,1.);}";
  var FS = "precision highp float;varying vec2 q;uniform mat3 uR;uniform vec2 uT;uniform sampler2D uMw;uniform float uMg,uOk,uSg;uniform vec3 uSun;" +
    "uniform vec3 uGc[5];uniform vec3 uGa[5];uniform vec4 uGp[5];" +
    "void main(){vec3 r=normalize(uR*vec3(q.x*uT.x,q.y*uT.y,1.));vec3 c=vec3(0.004,0.005,0.009);" +
    "if(uOk>0.5){float ra=atan(r.y,r.x);float de=asin(clamp(r.z,-1.,1.));vec2 uv=vec2(fract(0.5-ra/6.2831853),0.5-de/3.1415927);" +
    "vec3 m=texture2D(uMw,uv).rgb;m=max(m-0.075,0.)*1.08;m=mix(vec3(dot(m,vec3(0.3,0.5,0.2))),m,0.55);c+=m*m*uMg*1.6+m*uMg*0.10;" +
    "for(int i=0;i<5;i++){vec3 gc=uGc[i];float dd=dot(r,gc);if(dd>0.99){vec3 ga=uGa[i];vec3 gb=cross(gc,ga);vec4 gp=uGp[i];" +
    "float x=dot(r,ga)/gp.x;float y=dot(r,gb)/(gp.x*gp.y);float r2=x*x+y*y;float I=gp.z*(0.45*exp(-r2*3.2)+0.9*exp(-r2*45.));" +
    "vec3 col=gp.w<0.5?mix(vec3(0.62,0.72,1.0),vec3(1.0,0.9,0.75),exp(-r2*12.)):(gp.w<1.5?vec3(0.85,0.85,0.95):vec3(1.0,0.5,0.62));c+=col*I*uMg;}}}" +
    "float ca=dot(r,uSun);if(ca>0.95){float a=acos(clamp(ca,-1.,1.));c+=vec3(1.0,0.97,0.9)*(smoothstep(0.0054,0.0046,a)*6.+0.9*exp(-a/0.010)+0.22*exp(-a/0.07))*uSg;}" +
    "c=1.-exp(-c*1.05);gl_FragColor=vec4(c,1.);}";
  var VS2 = "attribute vec3 aD;attribute vec2 aM;attribute vec3 aC;uniform mat3 uR;uniform vec2 uT;uniform float uP,uG;varying vec3 vC;varying float vB;" +
    "void main(){vec3 c=aD*uR;if(c.z<=0.0){gl_Position=vec4(2.,2.,2.,1.);gl_PointSize=0.;return;}" +
    "gl_Position=vec4(c.x/(c.z*uT.x),c.y/(c.z*uT.y),0.,1.);gl_PointSize=aM.x*uP;vC=aC;vB=aM.y*uG;}";
  var FS2 = "precision mediump float;varying vec3 vC;varying float vB;void main(){vec2 q=gl_PointCoord*2.-1.;float r2=dot(q,q);if(r2>1.)discard;" +
    "float k=exp(-r2*10.)+0.22*exp(-r2*2.6);gl_FragColor=vec4(vC*k*vB,1.);}";
  function sh(gl, t, s) { var o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(o)); return o; }
  function prog(gl, a, b) { var p = gl.createProgram(); gl.attachShader(p, sh(gl, gl.VERTEX_SHADER, a)); gl.attachShader(p, sh(gl, gl.FRAGMENT_SHADER, b)); gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p)); return p; }
  function bvRGB(bv) {   /* B-V -> temperature (Ballesteros 2012) -> sRGB, softened toward white like the eye sees it */
    var T = 4600 * (1 / (0.92 * bv + 1.7) + 1 / (0.92 * bv + 0.62)), t = T / 100, r, g, b;
    r = t <= 66 ? 255 : 329.7 * Math.pow(t - 60, -0.1332); g = t <= 66 ? 99.47 * Math.log(t) - 161.12 : 288.12 * Math.pow(t - 60, -0.0755);
    b = t >= 66 ? 255 : (t <= 19 ? 0 : 138.52 * Math.log(t - 10) - 305.04);
    var c = [r, g, b].map(function (x) { return Math.max(0, Math.min(255, x)) / 255; });
    return c.map(function (x) { return 0.45 + 0.55 * x; });
  }
  function skyInit() {
    var cv = d.createElement("canvas"); cv.id = "g3_sky"; cv.className = "g3-sky-cv"; cv.setAttribute("aria-hidden", "true");
    var m = d.getElementById("m3_map"); if (!m) return false; m.parentNode.insertBefore(cv, m); SK.cv = cv;
    var gl = null; try { gl = cv.getContext("webgl", { alpha: false, antialias: false, depth: false, stencil: false, premultipliedAlpha: false, preserveDrawingBuffer: false }); } catch (e) {}
    if (!gl) { cv.parentNode.removeChild(cv); SK.cv = null; return false; }
    SK.gl = gl;
    cv.addEventListener("webglcontextlost", function (e) { e.preventDefault(); SK.lost = true; L("sky context lost"); });
    cv.addEventListener("webglcontextrestored", function () { SK.lost = false; try { skyGL(); if (SK.img) skyTex(SK.img); if (SK.starData) skyStars(SK.starData); } catch (e) {} skyDraw(); });
    skyGL(); d.body.classList.add("g3-sky"); skySize(); return true;
  }
  function skyGL() {
    var gl = SK.gl;
    SK.pb = prog(gl, VS, FS); SK.ps = prog(gl, VS2, FS2);
    SK.buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, SK.buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    SK.u = {}; ["uR", "uT", "uMw", "uMg", "uOk", "uSg", "uSun", "uGc", "uGa", "uGp"].forEach(function (k) { SK.u[k] = gl.getUniformLocation(SK.pb, k); });
    SK.u2 = {}; ["uR", "uT", "uP", "uG"].forEach(function (k) { SK.u2[k] = gl.getUniformLocation(SK.ps, k); });
    SK.texOK = false; SK.nStars = 0;
    var gc = [], ga = [], gp = [];
    GAL.forEach(function (g) { var c = v3(g[0] * R, g[1] * R), n = nrm([-Math.sin(g[1] * R) * Math.cos(g[0] * R), -Math.sin(g[1] * R) * Math.sin(g[0] * R), Math.cos(g[1] * R)]), e = nrm(cross([0, 0, 1], c)), pa = g[4] * R;
      var a = nrm([n[0] * Math.cos(pa) + e[0] * Math.sin(pa), n[1] * Math.cos(pa) + e[1] * Math.sin(pa), n[2] * Math.cos(pa) + e[2] * Math.sin(pa)]);
      gc.push(c[0], c[1], c[2]); ga.push(a[0], a[1], a[2]); gp.push(g[2] * R, g[3], g[5], g[6]); });
    gl.useProgram(SK.pb); gl.uniform3fv(SK.u.uGc, gc); gl.uniform3fv(SK.u.uGa, ga); gl.uniform4fv(SK.u.uGp, gp);
  }
  function skyTex(img) {
    var gl = SK.gl; if (!gl) return; SK.img = img;
    if (!SK.tex) SK.tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, SK.tex); gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, img);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    SK.texOK = true;
  }
  function skyStars(ab) {
    var gl = SK.gl; if (!gl) return; SK.starData = ab;
    var dv = new DataView(ab), n = Math.floor(ab.byteLength / 8), lim = weak ? 5.6 : 6.5, out = [], k = 0;
    for (var i = 0; i < n; i++) {
      var o = i * 8, x = dv.getInt16(o, true) / 32767, y = dv.getInt16(o + 2, true) / 32767, z = dv.getInt16(o + 4, true) / 32767;
      var m = dv.getUint8(o + 6) / 25 - 2, bv = dv.getUint8(o + 7) / 100 - 0.5; if (m > lim) break;
      var dm = Math.max(0, 6.5 - m), size = 2.1 + 0.95 * dm, br = Math.min(1.5, 0.16 + 0.135 * dm + 0.012 * dm * dm), c = bvRGB(bv);
      out.push(x, y, z, size, br, c[0], c[1], c[2]); k++;
    }
    SK.nStars = k; if (!SK.sbuf) SK.sbuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, SK.sbuf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(out), gl.STATIC_DRAW);
  }
  function skySize() {
    if (!SK.cv) return; var dpr = Math.min(W.devicePixelRatio || 1, weak ? 1.25 : 2), w = Math.max(1, Math.round(innerWidth * dpr)), h = Math.max(1, Math.round(innerHeight * dpr));
    if (w !== SK.w || h !== SK.h) { SK.cv.width = w; SK.cv.height = h; SK.w = w; SK.h = h; SK.dpr = dpr; }
  }
  function camBasis(sun) {
    var c = map.getCenter(), la = c.lat * R, lo = c.lng * R, b = (map.getBearing() || 0) * R, p = (map.getPitch() || 0) * R;
    var f = [Math.cos(la) * Math.cos(lo), Math.cos(la) * Math.sin(lo), Math.sin(la)], n = [-Math.sin(la) * Math.cos(lo), -Math.sin(la) * Math.sin(lo), Math.cos(la)], e = [-Math.sin(lo), Math.cos(lo), 0];
    var u = [0, 1, 2].map(function (i) { return n[i] * Math.cos(b) + e[i] * Math.sin(b); }), r = [0, 1, 2].map(function (i) { return e[i] * Math.cos(b) - n[i] * Math.sin(b); });
    var fw = [0, 1, 2].map(function (i) { return -f[i] * Math.cos(p) + u[i] * Math.sin(p); }), up = [0, 1, 2].map(function (i) { return u[i] * Math.cos(p) + f[i] * Math.sin(p); });
    var g = sun.gmst, cg = Math.cos(g), sg = Math.sin(g);
    function z(v) { return [v[0] * cg - v[1] * sg, v[0] * sg + v[1] * cg, v[2]]; }   /* Earth-fixed -> celestial (rotate by GMST) */
    var rr = z(r), uu = z(up), ff = z(fw);
    return new Float32Array([rr[0], rr[1], rr[2], uu[0], uu[1], uu[2], ff[0], ff[1], ff[2]]);
  }
  var lastSkyKey = "", skySun = null, skySunT = 0;
  function skyDraw(force) {
    if (!SK.gl || SK.lost || !map) return;
    var flat = d.body.classList.contains("m3-flat"); if (flat) return;
    skySize();
    var now = Date.now(); if (!skySun || now - skySunT > 20000) { skySun = sunNow(now); skySunT = now; }
    var M = camBasis(skySun), fov = 36.87 * R;
    try { var tr = map.transform; if (tr) fov = tr.fovInRadians || (tr.fov ? tr.fov * R : fov); } catch (e) {}
    var ty = Math.tan(fov / 2), tx = ty * SK.w / SK.h;
    var key = Array.prototype.join.call(M, ",") + tx + ty + S.stars + SK.texOK + SK.nStars + skySunT;
    if (!force && key === lastSkyKey) return; lastSkyKey = key;
    var gl = SK.gl; gl.viewport(0, 0, SK.w, SK.h); gl.disable(gl.BLEND);
    gl.useProgram(SK.pb);
    gl.uniformMatrix3fv(SK.u.uR, false, M); gl.uniform2f(SK.u.uT, tx, ty);
    var sv = v3(skySun.ra, skySun.dec); gl.uniform3f(SK.u.uSun, sv[0], sv[1], sv[2]);
    var fwS = M[6] * sv[0] + M[7] * sv[1] + M[8] * sv[2], dim = 1 - 0.8 * sm(0.80, 0.995, fwS);   /* stars fade when the Sun itself is in the frame */
    gl.uniform1f(SK.u.uMg, S.stars ? 0.4 * dim : 0); gl.uniform1f(SK.u.uOk, S.stars && SK.texOK ? 1 : 0); gl.uniform1f(SK.u.uSg, 1);
    gl.activeTexture(gl.TEXTURE0); if (SK.tex) gl.bindTexture(gl.TEXTURE_2D, SK.tex); gl.uniform1i(SK.u.uMw, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, SK.buf); var ap = gl.getAttribLocation(SK.pb, "p"); gl.enableVertexAttribArray(ap); gl.vertexAttribPointer(ap, 2, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLES, 0, 3); gl.disableVertexAttribArray(ap);
    if (S.stars && SK.nStars) {
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE); gl.useProgram(SK.ps);
      gl.uniformMatrix3fv(SK.u2.uR, false, M); gl.uniform2f(SK.u2.uT, tx, ty); gl.uniform1f(SK.u2.uP, SK.dpr); gl.uniform1f(SK.u2.uG, dim);
      gl.bindBuffer(gl.ARRAY_BUFFER, SK.sbuf);
      var aD = gl.getAttribLocation(SK.ps, "aD"), aM = gl.getAttribLocation(SK.ps, "aM"), aC = gl.getAttribLocation(SK.ps, "aC");
      gl.enableVertexAttribArray(aD); gl.enableVertexAttribArray(aM); gl.enableVertexAttribArray(aC);
      gl.vertexAttribPointer(aD, 3, gl.FLOAT, false, 32, 0); gl.vertexAttribPointer(aM, 2, gl.FLOAT, false, 32, 12); gl.vertexAttribPointer(aC, 3, gl.FLOAT, false, 32, 20);
      gl.drawArrays(gl.POINTS, 0, SK.nStars);
      gl.disableVertexAttribArray(aD); gl.disableVertexAttribArray(aM); gl.disableVertexAttribArray(aC);
    }
    SK.frames++;
  }

  /* ---------- asset loading ---------- */
  function loadImg(url) { return new Promise(function (ok, no) { var im = new Image(); im.decoding = "async"; im.onload = function () { ok(im); }; im.onerror = function () { no(new Error("img " + url)); }; im.src = url; }); }
  var P = {
    under: loadImg(A.under),
    sky: loadImg(A.sky),
    stars: fetch(A.stars).then(function (r) { if (!r.ok) throw new Error("stars " + r.status); return r.arrayBuffer(); }),
    lights: loadImg(A.lights)
  };

  /* ---------- night side, twilight, glint and city lights: one canvas laid out in Web Mercator rows ---------- */
  var NI = { n: (small || weak) ? 1024 : 2048, cv: null, cx: null, im: null, lum: null, water: null, sl: null, cl: null, cosL: null, sinL: null, t: 0 };
  function nightPrep(under, lights) {
    var n = NI.n, c = d.createElement("canvas"); c.width = n; c.height = n; var x = c.getContext("2d", { willReadFrequently: true });
    x.drawImage(lights, 0, 0, n, n); var a = x.getImageData(0, 0, n, n).data; NI.lum = new Uint8Array(n * n);
    for (var i = 0, j = 0; j < n * n; i += 4, j++) NI.lum[j] = Math.max(a[i], a[i + 1], a[i + 2]);
    x.clearRect(0, 0, n, n); x.drawImage(under, 0, 0, n, n); a = x.getImageData(0, 0, n, n).data; NI.water = new Uint8Array(n * n);
    for (i = 0, j = 0; j < n * n; i += 4, j++) { var r = a[i], g = a[i + 1], b = a[i + 2]; NI.water[j] = (b > r * 1.25 && b > g * 1.02 && r < 120) ? 255 : 0;
      if (Math.min(r, g, b) > 165) NI.lum[j] = 0; }   /* Black Marble shows the Greenland and Antarctic ice faintly lit: that is not city light, so it is dropped */
    NI.sl = new Float32Array(n); NI.cl = new Float32Array(n); NI.cosL = new Float32Array(n); NI.sinL = new Float32Array(n);
    for (var y = 0; y < n; y++) { var lat = Math.atan(Math.sinh(Math.PI * (1 - 2 * (y + 0.5) / n))); NI.sl[y] = Math.sin(lat); NI.cl[y] = Math.cos(lat); }
    for (var k = 0; k < n; k++) { var lon = ((k + 0.5) / n * 360 - 180) * R; NI.cosL[k] = Math.cos(lon); NI.sinL[k] = Math.sin(lon); }
    NI.cv = d.createElement("canvas"); NI.cv.width = n; NI.cv.height = n; NI.cx = NI.cv.getContext("2d"); NI.im = NI.cx.createImageData(n, n);
  }
  function nightPaint() {
    if (!NI.cx) return; var t0 = performance.now();
    var n = NI.n, s = sunNow(), sd = Math.sin(s.dec), cd = Math.cos(s.dec), cs = Math.cos(s.lon), ss = Math.sin(s.lon), D = NI.im.data, lum = NI.lum, wat = NI.water;
    for (var y = 0; y < n; y++) {
      var a = NI.sl[y] * sd, b = NI.cl[y] * cd, row = y * n;
      for (var x = 0; x < n; x++) {
        var z = a + b * (NI.cosL[x] * cs + NI.sinL[x] * ss), j = row + x, o = j * 4;
        var nf = 1 - sm(-0.11, 0.045, z);                       /* 0 day .. 1 night (civil twilight ends near z = -0.105) */
        var dayShade = z > 0 ? 0.30 * (1 - sm(0.0, 0.55, z)) : 0;   /* low Sun: the ground is lit at a grazing angle */
        var Aa = Math.max(nf * 0.84, dayShade), pr = 2 * Aa, pg = 5 * Aa, pb = 14 * Aa;
        var tw = z > -0.12 && z < 0.06 ? 0.05 * Math.exp(-Math.pow((z + 0.03) / 0.03, 2)) : 0;   /* a thin warm band on the terminator */
        if (tw > 0.002) { pr += 210 * tw; pg += 120 * tw; pb += 85 * tw; Aa += tw * (1 - Aa); }
        var lv = lum[j]; if (lv > 10 && z < 0.02) { var li = Math.pow(lv / 255, 1.5) * (1 - sm(-0.10, 0.01, z)) * 1.25; if (li > 0.004) { pr += 255 * li; pg += 196 * li; pb += 128 * li; } }
        if (wat[j] && z > 0.55) { var q = 1 - z, gl = 0.30 * Math.exp(-q / 0.010) + 0.07 * Math.exp(-q / 0.09); pr += 255 * gl; pg += 250 * gl; pb += 238 * gl; Aa += gl * (1 - Aa) * 0.6; }
        var mx = Math.max(pr, pg, pb) / 255; if (mx > Aa) Aa = Math.min(1, mx);
        if (Aa < 0.004) { D[o + 3] = 0; continue; }
        D[o] = pr / Aa; D[o + 1] = pg / Aa; D[o + 2] = pb / Aa; D[o + 3] = Aa * 255;
      }
    }
    NI.cx.putImageData(NI.im, 0, 0); NI.t = Math.round(performance.now() - t0); pulse("g3-night"); polePaint(s);
  }
  function pulse(id) { try { var src = map.getSource(id); if (!src || !src.play) return; src.play(); map.once("render", function () { try { src.pause(); } catch (e) {} }); } catch (e) {} }
  /* 85.05 deg is the mercator clip (no tile exists beyond it). A dark ring forms at that edge; cover it with sector fills painted the colour the imagery and the Sun give just south of the clip. */
  var POLE = { n: [16, 42, 86], s: [232, 238, 244] };
  /* Dec 4 2026 (Matt "Circle again", satellite): one fixed Arctic blue under the cap did not match the imagery next to it (a lighter or darker disc).
     The cap now takes the average colour of the imagery's own edge rows all round the pole, read from the lowest-zoom polar tiles. */
  var POLE_BIN = { n: [], s: [] }, POLE_Z = { n: 99, s: 99 }, poleT = 0;
  function poleLearn(key, z, x, n, src, w) {
    if (z > 3 || z > POLE_Z[key]) return;
    if (z < POLE_Z[key]) { POLE_Z[key] = z; POLE_BIN[key] = []; }
    var acc = {}, i, px, b;
    for (px = 0; px < w; px++) {
      b = Math.min(15, Math.floor(((x + (px + 0.5) / w) / n) * 16)); if (!acc[b]) acc[b] = [0, 0, 0, 0];
      for (var ry = 0; ry < 4; ry++) { i = (ry * w + px) * 4; acc[b][0] += src[i]; acc[b][1] += src[i + 1]; acc[b][2] += src[i + 2]; acc[b][3]++; }
    }
    for (b in acc) POLE_BIN[key][b] = [acc[b][0] / acc[b][3], acc[b][1] / acc[b][3], acc[b][2] / acc[b][3]];
    clearTimeout(poleT); poleT = setTimeout(function () { polePaint(); }, 250);
  }
  /* MapLibre globe will not draw a geojson fill past ~85.05° (the mercator clip), and a single 360° ring that crosses the antimeridian is dropped. Cover the 85° clip seam with 16 longitude sectors just south of the limit. Color is set on the layer, not via setData. */
  /* Dec 4 2026 (Matt 1:23 PM, "Circle again"): the cap is the colour of the composited bottom row, which these sectors set; as one flat opaque band it showed as a disc with a
     hard edge. Now 8 stacked layers of 16 sectors (outermost first, 1/8, 1/7 ... 1 opaque) so the cap colour fades in over the last 0.8 degree of latitude and meets the imagery with no edge. */
  var POLE_N = 8, POLE_STEP = 0.1;    /* a thin band (84.25-85.05) over open polar sea and ice sheet only: a wider one laid a flat tint over Greenland's tip and read as rings */
  function poleFC(sign) {
    var s = sign > 0 ? 1 : -1, nSec = 16, lat1 = s * 85.051, feats = [], i, k, lon0, lon1, ring, lat0, al;
    for (k = 0; k < POLE_N; k++) {
      lat0 = s * (85.051 - (POLE_N - k) * POLE_STEP); al = 1 / (POLE_N - k);
      for (i = 0; i < nSec; i++) {
        lon0 = -180 + (360 * i / nSec);
        lon1 = (i === nSec - 1) ? 180 : -180 + (360 * (i + 1) / nSec);
        ring = [[lon0, lat0], [lon1, lat0], [lon1, lat1], [lon0, lat1], [lon0, lat0]];
        feats.push({ type: "Feature", properties: { a: al, i: i, c: "rgb(0,0,0)" }, geometry: { type: "Polygon", coordinates: [ring] } });
      }
    }
    return { type: "FeatureCollection", features: feats };
  }
  function poleCol(base, sign, s) {
    var z = sign * Math.sin(s.dec) * Math.sin(87.5 * R), nf = sunOn ? 1 - sm(-0.11, 0.045, z) : 0;
    var night = [0, 12, 33];   /* matches the night-shaded imagery just south of 85°, so the cap does not leave a dark ring */
    return "rgb(" + base.map(function (c, i) { return Math.round(c * (1 - nf) + night[i] * nf); }).join(",") + ")";
  }
  function polePaint(s) {
    try {
      s = s || sunNow();
      [["n", 1], ["s", -1]].forEach(function (q) {
        var src = map.getSource("g3-pole-" + q[0]); if (!src) return;
        var fc = poleFC(q[1]);
        var bins = POLE_BIN[q[0]].filter(Boolean), m = bins.length ? [0, 1, 2].map(function (k) { return bins.reduce(function (a, v) { return a + v[k]; }, 0) / bins.length; }) : POLE[q[0]];
        var col = poleCol(m, q[1], s);   /* one colour for the whole cap (per-sector colours were stretched into a pinwheel by the globe), the mean of the imagery all round the pole */
        fc.features.forEach(function (f) { f.properties.c = col; });
        src.setData(fc);
      });
    } catch (e) {}
  }

  /* ---------- aurora (NOAA SWPC OVATION nowcast) ---------- */
  /* lat1 is 85° (just inside the mercator clip); both canvas edges fade over AU.fade degrees so the oval never ends in a hard line */
  var AU = { w: (small || weak) ? 480 : 720, h: (small || weak) ? 100 : 150, lat0: 38, lat1: 85, fade: 5, grid: null, base: null, cv: {}, cx: {}, im: {}, n1: null, n2: null, n3: null, on: false, raf: 0, last: 0, obs: "", t: 0, err: "" };
  function ym(lat) { return Math.log(Math.tan(Math.PI / 4 + lat * R / 2)); }
  function auroraPrep() {
    ["n", "s"].forEach(function (h) { var c = d.createElement("canvas"); c.width = AU.w; c.height = AU.h; AU.cv[h] = c; AU.cx[h] = c.getContext("2d"); AU.im[h] = AU.cx[h].createImageData(AU.w, AU.h); });
    function noise(len, oct) { var out = new Float32Array(len), seed = 1234.5 * oct; for (var o = 0; o < oct; o++) { var step = Math.max(2, len >> (o + 3)), amp = 1 / (o + 1), pts = [];
      for (var i = 0; i <= len / step + 1; i++) { seed = (seed * 9301 + 49297) % 233280; pts.push(seed / 233280); }
      for (var x = 0; x < len; x++) { var u = x / step, i0 = Math.floor(u), f = u - i0; f = f * f * (3 - 2 * f); out[x] += amp * (pts[i0] * (1 - f) + pts[i0 + 1] * f); } }
      var mx = 0; for (x = 0; x < len; x++) mx = Math.max(mx, out[x]); for (x = 0; x < len; x++) out[x] /= mx || 1; return out; }
    AU.n1 = noise(1024, 4); AU.n2 = noise(1024, 3); AU.n3 = noise(1024, 2);
  }
  function auroraLoad() {
    fetch("/api/signal/aurora", { cache: "no-store" }).then(function (r) { if (!r.ok) throw new Error("aurora " + r.status); return r.json(); }).then(function (j) {
      if (!j || !j.g) { setTimeout(auroraLoad, 8000); return; }
      var bin = atob(j.g), g = new Uint8Array(bin.length); for (var i = 0; i < bin.length; i++) g[i] = bin.charCodeAt(i);
      AU.grid = g; AU.obs = j.obs || ""; auroraBase(); L("aurora " + AU.obs);
      setTimeout(auroraLoad, 5 * 60000);
    }).catch(function (e) { AU.err = String(e && e.message || e); setTimeout(auroraLoad, 60000); });
  }
  function gridAt(lon, lat) {   /* bilinear OVATION sample, lon 0..359, lat -90..90 (1 deg) */
    var g = AU.grid; if (!g) return 0; var x = ((lon % 360) + 360) % 360, y = lat + 90, x0 = Math.floor(x), y0 = Math.floor(y), fx = x - x0, fy = y - y0, x1 = (x0 + 1) % 360, y1 = Math.min(180, y0 + 1);
    return (g[y0 * 360 + x0] * (1 - fx) + g[y0 * 360 + x1] * fx) * (1 - fy) + (g[y1 * 360 + x0] * (1 - fx) + g[y1 * 360 + x1] * fx) * fy;
  }
  function auroraBase() {
    if (!AU.grid) return; var s = sunNow(), sd = Math.sin(s.dec), cd = Math.cos(s.dec), w = AU.w, h = AU.h, top = ym(AU.lat1), bot = ym(AU.lat0);
    AU.base = { n: new Float32Array(w * h), s: new Float32Array(w * h) };
    /* OVATION values are percent probability: ~10-20 on a quiet night (Kp 0-3), 40-100 in a storm. A fixed 5..55 ramp left quiet nights at
       <10% alpha (invisible), so the ramp now scales to the night's own peak: quiet nights still show a faint oval, storms get brighter and wider. */
    var gmx = 0; for (var gi = 0; gi < AU.grid.length; gi++) if (AU.grid[gi] > gmx) gmx = AU.grid[gi];
    var hi = Math.max(14, Math.min(55, gmx * 0.8)), lo = 1.5; AU.hi = hi; AU.gmax = gmx;
    for (var y = 0; y < h; y++) {
      var lat = Math.atan(Math.sinh(top + (bot - top) * (y + 0.5) / h)) / R;
      for (var x = 0; x < w; x++) {
        var lon = (x + 0.5) / w * 360 - 180;
        var edge = sm(AU.lat0, AU.lat0 + AU.fade, lat) * sm(AU.lat1, AU.lat1 - AU.fade, lat);
        ["n", "s"].forEach(function (hh) { var la = hh === "n" ? lat : -lat, v = gridAt(lon, la);
          var z = Math.sin(la * R) * sd + Math.cos(la * R) * cd * Math.cos(lon * R - s.lon), dark = 1 - sm(-0.06, 0.08, z);
          AU.base[hh][(hh === "n" ? y : h - 1 - y) * w + x] = sm(lo, hi, v) * dark * edge; });
      }
    }
    AU.t = Date.now(); auroraFrame(true);
    try { acBuild(); } catch (e) { AC.err = String(e && e.message || e); }
  }
  function auroraVisible() { if (!S.aurora || !map || !AU.base) return false; var z = map.getZoom(); return z < 7.5; }
  function auroraFrame(once) {
    if (!AU.base) return; var t = performance.now() / 1000, w = AU.w, h = AU.h, n1 = AU.n1, n2 = AU.n2, n3 = AU.n3;
    var o1 = (t * 9) | 0, o2 = (t * 4) | 0, o3 = (t * 1.5) | 0;
    ["n", "s"].forEach(function (hh) {
      var B = AU.base[hh], D = AU.im[hh].data;
      for (var y = 0; y < h; y++) { var yy = hh === "n" ? y : h - 1 - y;
        for (var x = 0; x < w; x++) {
          var j = y * w + x, b = B[j], o = j * 4; if (b < 0.01) { D[o + 3] = 0; continue; }
          var xs = x * 1024 / w;
          var f1 = n1[((xs * 2.2 + yy * 1.4 + o1) | 0) & 1023], f2 = n2[((xs * 0.9 - yy * 3.1 + o2) | 0) & 1023], f3 = n3[((xs * 0.35 + o3) | 0) & 1023];
          var fil = f1 * f1 * (0.45 + 0.55 * f2), k = b * (0.22 + 0.95 * fil) * (0.6 + 0.55 * f3), a = Math.min(1, Math.pow(k, 1.1)) * 0.62;
          var red = Math.max(0, 0.35 - b) * 0.9;
          /* Matt Dec 5 t602u: green oval glow with yellow where strong and a blue fringe where faint — not pink/magenta. */
          D[o] = 30 + 50 * k + 90 * Math.max(0, k - 0.55); D[o + 1] = 150 + 90 * k; D[o + 2] = 70 + 40 * f2 + 90 * red; D[o + 3] = a * 255;
        } }
      AU.cx[hh].putImageData(AU.im[hh], 0, 0);
    });
    pulse("g3-aur-n"); pulse("g3-aur-s");
  }
  function auroraLoop(now) {
    AU.raf = 0; if (!auroraVisible() || d.hidden) { AU.on = false; return; }
    if (!AU.last || now - AU.last > (reduce ? 1500 : 83)) { AU.last = now; auroraFrame(); }
    AU.raf = requestAnimationFrame(auroraLoop); AU.on = true;
  }
  function auroraKick() { if (!AU.raf && auroraVisible()) AU.raf = requestAnimationFrame(auroraLoop); }

  /* ---------- aurora curtains (3D, Matt Dec 4 2026 2:43 PM; colours Dec 5 t602u / follow-up) ----------
     Real aurora is a set of vertical light curtains 100-300 km up that follow the auroral oval. A custom WebGL layer draws them as folded, ray-streaked
     sheets standing on the globe (elevation in metres through MapLibre's own globe projection, depth-tested against the globe so the far side hides),
     so a tilted view shows them rising off the horizon. Colour by height, like a real curtain: a visible blue/violet fringe at the lower edge and the
     ends, a vivid green body (always dominant), a soft yellow-green mid, and a noticeable but soft red/crimson upper curtain, with variation along
     the oval rather than one flat colour. The #620 ramp had the right hues but the height profile faded the tops and foot to nearly nothing; this
     follow-up keeps those hues and raises the upper lobe and lower fringe just enough to read in horizon and ray views. Fine rays fade in as you zoom.
     The oval (latitude and strength per longitude) and the night side come from the same OVATION grid as the glow below. */
  var AC = { segs: (small || weak) ? 180 : 360, rows: (small || weak) ? 8 : 12, sheets: (small || weak) ? 2 : 3, n: 0, buf: null, prog: {}, err: "", built: 0, drawn: 0, verts: null, t0: performance.now() };
  var AC_LO = 100000, AC_HI = 300000;
  function acOval(h) {
    var out = [], s = sunNow(), sd = Math.sin(s.dec), cd = Math.cos(s.dec), hi = AU.hi || 20, lo = 1.5, i, la, v, best, bl, lon, z, dark;
    for (i = 0; i <= AC.segs; i++) {
      lon = -180 + 360 * i / AC.segs; best = 0; bl = 67;
      for (la = 52; la <= 84; la += 0.5) { v = gridAt(lon, h === "n" ? la : -la); if (v > best) { best = v; bl = la; } }
      var L2 = h === "n" ? bl : -bl; z = Math.sin(L2 * R) * sd + Math.cos(L2 * R) * cd * Math.cos(lon * R - s.lon); dark = 1 - sm(-0.10, 0.06, z);
      out.push([lon, bl, sm(lo, hi, best) * dark]);
    }
    /* smooth the peak latitude round the oval so the curtain line is a calm arc, not a staircase of 0.5 degree steps */
    var sm2 = out.map(function (o, k) { var a = 0, w = 0; for (var j = -6; j <= 6; j++) { var q = out[(k + j + out.length) % out.length], ww = 7 - Math.abs(j); a += q[1] * ww; w += ww; } return [o[0], a / w, o[2]]; });
    return sm2;
  }
  function acMerc(lon, lat) { var x = (lon + 180) / 360, y = 0.5 - Math.log(Math.tan(Math.PI / 4 + lat * R / 2)) / (2 * Math.PI); return [x, y]; }
  function acBuild() {
    if (!AU.grid) return;
    var V = [], hs = ["n", "s"];
    hs.forEach(function (h) {
      var ov = acOval(h), sign = h === "n" ? 1 : -1;
      for (var sh = 0; sh < AC.sheets; sh++) {
        var off = (sh - (AC.sheets - 1) / 2) * 1.1, ph = sh * 1.7;
        var P = ov.map(function (o, k) {
          var lat = o[1] + off + 0.55 * Math.sin(o[0] * R * 9 + ph) + 0.25 * Math.sin(o[0] * R * 23 + ph * 2.3);   /* folds */
          var m = acMerc(o[0], sign * Math.min(84.5, lat)); return [m[0], m[1], o[2] * (sh === 1 ? 1 : 0.72), k / AC.segs * 360];
        });
        for (var k = 0; k < AC.segs; k++) {
          var a = P[k], b = P[k + 1]; if (a[2] < 0.02 && b[2] < 0.02) continue;
          for (var r = 0; r < AC.rows; r++) {
            var v0 = r / AC.rows, v1 = (r + 1) / AC.rows, e0 = AC_LO + (AC_HI - AC_LO) * v0, e1 = AC_LO + (AC_HI - AC_LO) * v1;
            var q = [[a, v0, e0], [b, v0, e0], [b, v1, e1], [a, v0, e0], [b, v1, e1], [a, v1, e1]];
            q.forEach(function (c) { V.push(c[0][0], c[0][1], c[2], c[0][3], c[1], c[0][2], sh); });
          }
        }
      }
    });
    AC.verts = new Float32Array(V); AC.n = V.length / 7; AC.built = Date.now(); AC.dirty = true;
    try { map && map.triggerRepaint(); } catch (e) {}
  }
  var AC_VS = "in vec2 a_pos; in float a_ele; in float a_u; in float a_v; in float a_k; in float a_sh;\n" +
    "out float v_u; out float v_v; out float v_k; out float v_sh;\n" +
    "void main() { v_u = a_u; v_v = a_v; v_k = a_k; v_sh = a_sh; gl_Position = projectTileFor3D(a_pos, a_ele); }";
  var AC_FS = "precision highp float; in float v_u; in float v_v; in float v_k; in float v_sh; uniform float u_t; uniform float u_det; uniform float u_a; out vec4 fragColor;\n" +
    "float h1(float x) { return fract(sin(x * 127.1) * 43758.5453); }\n" +
    "float n1(float x) { float i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f); return mix(h1(i), h1(i + 1.0), f); }\n" +
    "void main() {\n" +
    "  float u = v_u + v_sh * 37.0;\n" +
    "  float drift = u_t * 0.35;\n" +
    "  float rays = 0.45 + 0.55 * n1(u * 1.3 + drift);\n" +                                   /* broad bands */
    "  rays *= 0.55 + 0.45 * pow(n1(u * 6.0 - drift * 2.0 + v_v * 0.8), 2.0);\n" +            /* rays */
    "  rays *= mix(1.0, 0.35 + 0.65 * pow(n1(u * 28.0 + drift * 3.0 + v_v * 1.5), 3.0), u_det);\n" +   /* fine rays when zoomed in */
    "  float pulse = 0.75 + 0.25 * n1(u * 0.25 + u_t * 0.12);\n" +
    "  float along = n1(u * 0.18 + 2.7);\n" +                                      /* slow variation along the curtain */
    "  float body = smoothstep(0.0, 0.05, v_v) * exp(-1.70 * v_v);\n" +             /* bright green body, still peaks low-mid */
    "  float tip = smoothstep(0.58, 0.72, v_v) * (1.0 - smoothstep(0.86, 1.0, v_v)) * (0.26 + 0.08 * along);\n" +  /* soft upper lobe so crimson reads */
    "  float prof = body + tip;\n" +
    "  float topShift = 0.18 * (along - 0.5);\n" +
    "  vec3 bluev = vec3(0.18, 0.36, 1.0);\n" +                                     /* blue lower fringe */
    "  vec3 violet = vec3(0.50, 0.18, 0.98);\n" +                                   /* violet at the foot and the ends */
    "  vec3 green = vec3(0.10, 1.0, 0.30);\n" +                                     /* vivid oxygen green, the dominant body */
    "  vec3 ygreen = vec3(0.90, 1.0, 0.14);\n" +                                    /* yellow-green mid */
    "  vec3 crimson = vec3(1.0, 0.13, 0.10);\n" +                                   /* red/crimson upper curtain */
    "  vec3 c = mix(bluev, green, smoothstep(0.0, 0.16, v_v));\n" +
    "  float foot = 1.0 - smoothstep(0.0, 0.11, v_v);\n" +                          /* punch the bottom ~11% so the blue fringe is visible */
    "  c = mix(c, mix(bluev, violet, 0.40), 0.62 * foot);\n" +
    "  c = mix(c, ygreen, smoothstep(0.40 + topShift, 0.60 + topShift, v_v) * (0.40 + 0.45 * along));\n" +
    "  c = mix(c, crimson, (0.78 + 0.22 * along) * smoothstep(0.62 + topShift, 0.82 + topShift, v_v));\n" +
    "  float ends = 1.0 - smoothstep(0.08, 0.42, v_k);\n" +                         /* weaker ends pick up a stronger blue/violet fringe */
    "  float low = 1.0 - smoothstep(0.12, 0.48, v_v);\n" +
    "  c = mix(c, mix(bluev, violet, 0.60), 0.72 * ends * low);\n" +
    "  c *= vec3(0.90 + 0.18 * along, 1.0, 0.88 + 0.18 * n1(u * 0.41));\n" +         /* slight tint variation along the oval */
    "  float a = clamp(v_k * prof * rays * pulse * u_a, 0.0, 1.0);\n" +
    "  fragColor = vec4(c * a, a);\n" +
    "}";
  function acProgram(gl, sd) {
    var key = sd.variantName; if (AC.prog[key]) return AC.prog[key];
    function sh(type, src) { var s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; }
    var vs = "#version 300 es\n" + sd.vertexShaderPrelude + "\n" + sd.define + "\n" + AC_VS, fs = "#version 300 es\n" + AC_FS;
    var p = gl.createProgram(); gl.attachShader(p, sh(gl.VERTEX_SHADER, vs)); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    var o = { p: p, a: {}, u: {} };
    ["a_pos", "a_ele", "a_u", "a_v", "a_k", "a_sh"].forEach(function (n) { o.a[n] = gl.getAttribLocation(p, n); });
    ["u_projection_matrix", "u_projection_fallback_matrix", "u_projection_tile_mercator_coords", "u_projection_clipping_plane", "u_projection_transition", "u_t", "u_det", "u_a"].forEach(function (n) { o.u[n] = gl.getUniformLocation(p, n); });
    AC.prog[key] = o; return o;
  }
  var acLayer = { id: "g3-aur3d", type: "custom", renderingMode: "3d",
    onAdd: function (m, gl) { AC.gl = gl; AC.buf = gl.createBuffer(); },
    render: function (gl, args) {
      if (!S.aurora || !AC.n || AC.err || !args || !args.shaderData) return;
      var z = map.getZoom(); if (z > 7.5) return;
      try {
        var pr = acProgram(gl, args.shaderData), pd = args.defaultProjectionData;
        gl.useProgram(pr.p);
        gl.bindBuffer(gl.ARRAY_BUFFER, AC.buf);
        if (AC.dirty) { gl.bufferData(gl.ARRAY_BUFFER, AC.verts, gl.STATIC_DRAW); AC.dirty = false; }
        var st = 28, off = 0;
        [["a_pos", 2], ["a_ele", 1], ["a_u", 1], ["a_v", 1], ["a_k", 1], ["a_sh", 1]].forEach(function (a) { var l = pr.a[a[0]]; if (l >= 0) { gl.enableVertexAttribArray(l); gl.vertexAttribPointer(l, a[1], gl.FLOAT, false, st, off); } off += a[1] * 4; });
        gl.uniformMatrix4fv(pr.u.u_projection_matrix, false, pd.mainMatrix);
        if (pr.u.u_projection_fallback_matrix) gl.uniformMatrix4fv(pr.u.u_projection_fallback_matrix, false, pd.fallbackMatrix);
        if (pr.u.u_projection_tile_mercator_coords) gl.uniform4f(pr.u.u_projection_tile_mercator_coords, pd.tileMercatorCoords[0], pd.tileMercatorCoords[1], pd.tileMercatorCoords[2], pd.tileMercatorCoords[3]);
        if (pr.u.u_projection_clipping_plane) gl.uniform4f(pr.u.u_projection_clipping_plane, pd.clippingPlane[0], pd.clippingPlane[1], pd.clippingPlane[2], pd.clippingPlane[3]);
        if (pr.u.u_projection_transition) gl.uniform1f(pr.u.u_projection_transition, pd.projectionTransition);
        gl.uniform1f(pr.u.u_t, reduce ? 0 : (performance.now() - AC.t0) / 1000);
        gl.uniform1f(pr.u.u_det, sm(2.5, 5.5, z));
        gl.uniform1f(pr.u.u_a, (S.photo ? 1.0 : 0.8) * (1 - sm(6.5, 7.5, z)));
        gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false); gl.disable(gl.CULL_FACE);
        gl.drawArrays(gl.TRIANGLES, 0, AC.n);
        AC.drawn++;
        if (!reduce) map.triggerRepaint();   /* the rays drift; MapLibre only redraws when asked */
      } catch (e) { AC.err = String(e && e.message || e).slice(0, 300); try { console.warn("aurora curtains off:", AC.err); } catch (x) {} }
    } };
  function acAdd() {
    if (!map || map.getLayer("g3-aur3d")) return;
    try { map.addLayer(acLayer, before("road-minor") || before("heat")); } catch (e) { AC.err = String(e && e.message || e); }
  }

  /* ---------- map layers ---------- */
  var ATTR = { gibs: '<a href="https://earthdata.nasa.gov/gibs" target="_blank" rel="noopener">NASA GIBS</a> Blue Marble',
    eox: '<a href="https://s2maps.eu" target="_blank" rel="noopener">Sentinel-2 cloudless 2016</a> by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2016, CC BY 4.0)',
    dem: 'Terrain: <a href="https://registry.opendata.aws/terrain-tiles/" target="_blank" rel="noopener">AWS Terrain Tiles</a> (Mapzen; SRTM, GMTED, ETOPO1, NED and others)',
    sky: 'Sky: <a href="https://svs.gsfc.nasa.gov/4851" target="_blank" rel="noopener">NASA SVS Deep Star Maps 2020</a> (Gaia DR2: ESA/Gaia/DPAC), Yale Bright Star Catalogue',
    aur: 'Aurora: <a href="https://www.swpc.noaa.gov/products/aurora-30-minute-forecast" target="_blank" rel="noopener">NOAA SWPC OVATION</a>' };
  /* The globe draws its two pole caps (beyond 85.05 deg, where no tile exists) by stretching the edge row of the top and bottom tiles.
     For those tiles only, the edge rows are replaced by their average colour (no radial streaks) shaded by the real Sun at each longitude,
     so the Arctic is dark in polar night and lit in polar day. Every other tile is passed through untouched (same URL, same browser cache). */
  var protoOK = false;
  function proto() {
    if (protoOK || !W.maplibregl || !maplibregl.addProtocol) return; protoOK = true;
    maplibregl.addProtocol("g3gibs", function (params, ac) {
      var url = params.url.replace(/^g3gibs:\/\//, "https://");
      return fetch(url, { signal: ac && ac.signal, credentials: "same-origin", mode: "cors" }).then(function (r) { if (!r.ok) throw new Error("tile " + r.status); return r.arrayBuffer(); }).then(function (buf) {
        var m = /\/(\d+)\/(\d+)\/(\d+)\.jpeg/.exec(url); if (!m) return { data: buf };
        var z = +m[1], y = +m[2], x = +m[3], n = 1 << z;
        if (!(y === 0 || y === n - 1) || typeof OffscreenCanvas === "undefined" || !W.createImageBitmap) return { data: buf };
        return createImageBitmap(new Blob([buf])).then(function (bmp) {
          var oc = new OffscreenCanvas(bmp.width, bmp.height), cx = oc.getContext("2d"), w = bmp.width, h = bmp.height; cx.drawImage(bmp, 0, 0);
          var top = y === 0, R0 = top ? 0 : h - 4, im = cx.getImageData(0, R0, w, 4), D = im.data, avg = [0, 0, 0], cnt = 0, lat = top ? 85 : -85;
          var src = cx.getImageData(0, top ? 4 : h - 8, w, 4).data; for (var i = 0; i < src.length; i += 4) { avg[0] += src[i]; avg[1] += src[i + 1]; avg[2] += src[i + 2]; cnt++; }
          avg = avg.map(function (v) { return v / cnt; });
          try { poleLearn(top ? "n" : "s", z, x, n, src, w); } catch (e) {}
          var s = sunNow(), sd = Math.sin(s.dec), cd = Math.cos(s.dec);
          for (var px = 0; px < w; px++) {
            var lon = ((x + (px + 0.5) / w) / n * 360 - 180) * R, zz = Math.sin(lat * R) * sd + Math.cos(lat * R) * cd * Math.cos(lon - s.lon);
            var nf = sunOn ? 1 - sm(-0.11, 0.045, zz) : 0, A2 = nf * 0.74;
            for (var ry = 0; ry < 4; ry++) { var o = (ry * w + px) * 4; D[o] = avg[0] * (1 - A2) + 2 * A2; D[o + 1] = avg[1] * (1 - A2) + 5 * A2; D[o + 2] = avg[2] * (1 - A2) + 14 * A2; D[o + 3] = 255; }
          }
          cx.putImageData(im, 0, R0);
          return oc.convertToBlob({ type: "image/png" }).then(function (b) { return b.arrayBuffer(); }).then(function (ab) { return { data: ab }; });
        }).catch(function () { return { data: buf }; });
      });
    });
  }
  var PHOTO_HIDE = ["park", "landuse", "waterway", "building", "ice", "road-minor", "road-major", "road-lbl", "admin-state", "admin-country"];
  function before(id) { return map.getLayer(id) ? id : undefined; }
  function addLayers() {
    if (!map || map.getSource("g3-under")) return;
    var b0 = before("waterway") || before("road-minor");
    map.addSource("g3-under", { type: "image", url: A.under, coordinates: COORDS });
    map.addLayer({ id: "g3-under", type: "raster", source: "g3-under", paint: { "raster-fade-duration": 0, "raster-resampling": "linear", "raster-saturation": 0.05, "raster-contrast": 0.04 } }, b0);
    try { proto(); } catch (e) { protoOK = false; }
    map.addSource("g3-bm", { type: "raster", tiles: [protoOK ? GIBS.replace("https://", "g3gibs://") : GIBS], tileSize: 256, maxzoom: 8, attribution: ATTR.gibs });
    map.addLayer({ id: "g3-bm", type: "raster", source: "g3-bm", paint: { "raster-fade-duration": 180, "raster-resampling": "linear", "raster-saturation": 0.05, "raster-contrast": 0.04,
      "raster-opacity": ["interpolate", ["linear"], ["zoom"], 8.5, 1, 9.5, 0] } }, b0);
    map.addSource("g3-s2", { type: "raster", tiles: [EOX], tileSize: 256, minzoom: 5, maxzoom: 14, attribution: ATTR.eox });
    map.addLayer({ id: "g3-s2", type: "raster", source: "g3-s2", minzoom: 5.6, paint: { "raster-fade-duration": 180, "raster-resampling": "linear", "raster-contrast": 0.06, "raster-saturation": 0.08,
      "raster-opacity": ["interpolate", ["linear"], ["zoom"], 5.6, 0, 7, 1] } }, b0);
    map.addSource("g3-dem", { type: "raster-dem", tiles: [DEM], tileSize: 256, maxzoom: 14, minzoom: 4, encoding: "terrarium", attribution: ATTR.dem });
    map.addLayer({ id: "g3-hill", type: "hillshade", source: "g3-dem", minzoom: 5, paint: { "hillshade-exaggeration": ["interpolate", ["linear"], ["zoom"], 5, 0.12, 8, 0.28, 12, 0.38],
      "hillshade-shadow-color": "rgba(12,16,24,0.55)", "hillshade-highlight-color": "rgba(255,250,240,0.18)", "hillshade-accent-color": "rgba(0,0,0,0)" } }, b0);
    var b1 = before("road-minor") || before("heat");
    addNight();
    if (AU.cv.n) {
      map.addSource("g3-aur-n", { type: "canvas", canvas: AU.cv.n, coordinates: [[-180, AU.lat1], [180, AU.lat1], [180, AU.lat0], [-180, AU.lat0]], animate: false, attribution: ATTR.aur });
      map.addSource("g3-aur-s", { type: "canvas", canvas: AU.cv.s, coordinates: [[-180, -AU.lat0], [180, -AU.lat0], [180, -AU.lat1], [-180, -AU.lat1]], animate: false });
      ["n", "s"].forEach(function (h) { map.addLayer({ id: "g3-aur-" + h, type: "raster", source: "g3-aur-" + h, maxzoom: 7.5, paint: { "raster-fade-duration": 0, "raster-resampling": "linear",
        "raster-opacity": ["interpolate", ["linear"], ["zoom"], 0, 0.55, 5, 0.5, 7.5, 0] } }, b1); });   /* the oval's ground glow under the curtains (was the whole aurora) */
    }
    acAdd();
    if (!map.getSource("g3-pole-n")) {
      var pb = before("g3-aur-n") || b1;
      map.addSource("g3-pole-n", { type: "geojson", data: poleFC(1) });
      map.addSource("g3-pole-s", { type: "geojson", data: poleFC(-1) });
      map.addLayer({ id: "g3-pole-n", type: "fill", source: "g3-pole-n", paint: { "fill-color": ["get", "c"], "fill-opacity": ["get", "a"], "fill-antialias": false } }, pb);
      map.addLayer({ id: "g3-pole-s", type: "fill", source: "g3-pole-s", paint: { "fill-color": ["get", "c"], "fill-opacity": ["get", "a"], "fill-antialias": false } }, pb);
    }
    polePaint();
    layersOn = true; apply(); L("layers added");
  }
  /* the night layer needs the underlay and the city lights; it joins as soon as both are in (it may come after the base imagery) */
  function addNight() {
    if (!map || !NI.cv || !map.getSource("g3-under") || map.getSource("g3-night")) return;
    var b1 = before("road-minor") || before("heat");
    map.addSource("g3-night", { type: "canvas", canvas: NI.cv, coordinates: COORDS, animate: false });
    map.addLayer({ id: "g3-night", type: "raster", source: "g3-night", paint: { "raster-fade-duration": 0, "raster-resampling": "linear",
      "raster-opacity": ["interpolate", ["linear"], ["zoom"], 0, 1, 6, 0.92, 8.5, 0.6, 11, 0] } }, b1);
    var au = map.getLayer("g3-aur-n") ? "g3-aur-n" : null; if (au) { try { map.moveLayer("g3-night", au); } catch (e) {} }
    var pbefore = au || before("road-minor") || before("heat");
    ["g3-pole-n", "g3-pole-s"].forEach(function (id) { if (map.getLayer(id)) { try { map.moveLayer(id, pbefore); } catch (e) {} } });
    apply(); L("night added");
  }
  function vis(id, on) { try { if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", on ? "visible" : "none"); } catch (e) {} }
  function apply() {
    if (!map || !layersOn) return;
    ["g3-under", "g3-bm", "g3-s2", "g3-hill"].forEach(function (l) { vis(l, S.photo); });
    PHOTO_HIDE.forEach(function (l) { vis(l, !S.photo); });
    vis("g3-night", S.photo && sunOn);
    ["sun", "polecap"].forEach(function (l) { if (S.photo) vis(l, false); });
    vis("g3-pole-n", S.photo); vis("g3-pole-s", S.photo);
    vis("g3-aur-n", S.aurora); vis("g3-aur-s", S.aurora); vis("g3-aur3d", S.aurora); if (S.aurora) auroraKick();
    polePaint();
    sky(); setLight();
    if (SK.cv) SK.cv.style.visibility = "visible";
    skyDraw(true); try { map.triggerRepaint(); } catch (e) {}
  }
  function atmoBlend() { return !S.atmo ? 0 : S.photo ? ["interpolate", ["linear"], ["zoom"], 0, 1, 4.5, 0.9, 7, 0] : ["interpolate", ["linear"], ["zoom"], 0, 0.12, 4.5, 0.08, 7, 0]; }   /* Dec 4 2026 (t513u): a full-strength atmosphere washes the Dark and Standard styles out to a pale haze; keep only a thin rim glow there */
  function sky() { if (!map) return; try { var s = map.getSky ? map.getSky() : null; var o = {}; if (s) for (var k in s) o[k] = s[k]; o["atmosphere-blend"] = atmoBlend(); if (!S.photo && o["sky-color"]) { o["horizon-color"] = o["sky-color"]; } map.setSky(o); } catch (e) {} }
  /* MapLibre's atmosphere is a Rayleigh/Mie scatter shader lit by the style light. With anchor "map" the light sits in the globe's own frame,
     so pointing it at the real subsolar point makes the day-side limb glow blue and the night-side limb fade, like the real Earth. */
  function setLight() {
    if (!map || !map.setLight) return; var s = sunNow(), la = s.dec, lo = s.lon;
    var S3 = [Math.sin(lo) * Math.cos(la), Math.sin(la), Math.cos(lo) * Math.cos(la)], p = [-S3[0], -S3[1], -S3[2]];
    var polar = Math.acos(Math.max(-1, Math.min(1, p[2]))) / R, az = Math.atan2(p[1], p[0]) / R - 90; az = ((az % 360) + 360) % 360;
    try { map.setLight({ anchor: "map", position: [1.5, az, polar], color: "#ffffff", intensity: 0.5 }); } catch (e) { L("light " + e.message); }
  }

  /* ---------- prefetch: tiles for where the camera is going, before it gets there ---------- */
  var PF = { q: [], busy: 0, seen: {}, n: 0, hit: 0 };
  function lon2t(lon, z) { return Math.floor((lon + 180) / 360 * (1 << z)); }
  function lat2t(lat, z) { var r = Math.max(-85.05, Math.min(85.05, lat)) * R; return Math.floor((1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2 * (1 << z)); }
  function pfPump() {
    while (PF.busy < 8 && PF.q.length) { var u = PF.q.shift(); PF.busy++; PF.n++;
      fetch(u, { credentials: "same-origin", mode: "cors" }).then(function (r) { return r.arrayBuffer(); }).catch(function () {}).then(function () { PF.busy--; pfPump(); }); }
  }
  function pfAdd(tpl, z, x, y, yFirst) { var n = 1 << z; x = ((x % n) + n) % n; if (y < 0 || y >= n) return;
    var u = tpl.replace("{z}", z).replace("{x}", x).replace("{y}", y); if (PF.seen[u]) return; PF.seen[u] = 1; if (yFirst) PF.q.unshift(u); else PF.q.push(u); }
  function prefetch(lon, lat, zoom, r) {
    if (!map) return 0; var n0 = PF.q.length, rad = r == null ? 1 : r, z = Math.max(0, zoom), list = [];
    if (S.photo) { list.push([GIBS, Math.min(8, Math.round(z + 1))]); list.push([GIBS, Math.min(8, Math.max(0, Math.round(z)))]);
      if (z >= 5.5) list.push([EOX, Math.min(14, Math.round(z + 1))]); if (z >= 5) list.push([DEM, Math.min(14, Math.round(z))]); }
    try { var vs = map.getSource("omt"), vt = vs && (vs.tiles || (vs._options && vs._options.tiles)); if (vt && vt[0]) list.push([vt[0], Math.min(14, Math.max(0, Math.floor(z)))]); } catch (e) {}
    list.forEach(function (it) { var tz = it[1], cx = lon2t(lon, tz), cy = lat2t(lat, tz);
      for (var dy = -rad; dy <= rad; dy++) for (var dx = -rad - 1; dx <= rad + 1; dx++) pfAdd(it[0], tz, cx + dx, cy + dy, dx === 0 && dy === 0); });
    pfPump(); return PF.q.length - n0;
  }
  /* once the globe is up: the whole Earth at globe zooms goes into the browser cache, so a fast spin never waits on the network */
  function warmGlobal() {
    if (!S.photo) return; var zmax = (small || weak) ? 2 : 3;
    for (var z = 1; z <= zmax; z++) { var n = 1 << z; for (var x = 0; x < n; x++) for (var y = 0; y < n; y++) pfAdd(GIBS, z, x, y); }
    pfPump();
  }

  /* ---------- toggles (Layers group, and the tools sheet when it exists) ---------- */
  var ICO = { photo: '<path d="M3 6.5h18v11H3z"/><path d="M3 15l5-4.5 4 3.5 3-2.5 6 4.5"/><circle cx="16.5" cy="9.5" r="1.3"/>',
    stars: '<path d="M12 3.5l1.9 5.1 5.4.3-4.2 3.4 1.4 5.2L12 14.6 7.5 17.5l1.4-5.2-4.2-3.4 5.4-.3z"/>',
    atmo: '<circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="9.2" stroke-dasharray="2 2.4"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 3v2.5M12 18.5V21M3 12h2.5M18.5 12H21M5.6 5.6l1.8 1.8M16.6 16.6l1.8 1.8M5.6 18.4l1.8-1.8M16.6 7.4l1.8-1.8"/>',
    aurora: '<path d="M3 17c3-6 6-9 9-9s6 3 9 9"/><path d="M6 17c2-3.5 4-5 6-5s4 1.5 6 5"/>' };
  var LBL = { photo: "Satellite", stars: "Stars", atmo: "Atmosphere", aurora: "Aurora", sun: "Day/Night" };
  function setOpt(k, on, quiet) {
    S[k] = !!on; lsSet(LSK[k], S[k]);
    d.querySelectorAll('[data-g="' + k + '"]').forEach(function (b) { b.setAttribute("aria-pressed", String(S[k])); });
    try { if (W.bnTools && W.bnTools.set) W.bnTools.set("g3-" + k, S[k]); } catch (e) {}
    apply();
    if (k === "photo") { try { if (W.__m3 && W.__m3.lv) W.__m3.lv(); } catch (e) {} }
    if (k === "aurora" && on) auroraKick();
    if (!quiet) toastNote(LBL[k] + (S[k] ? " on" : " off"));
  }
  function toastNote(txt) { var el = d.getElementById("m3_toast"); if (!el) return; el.innerHTML = '<i class="m3-live poll"></i><span><b>' + txt + "</b></span><em></em>"; el.hidden = false;
    requestAnimationFrame(function () { el.classList.add("on"); }); clearTimeout(toastNote.t); toastNote.t = setTimeout(function () { el.classList.remove("on"); setTimeout(function () { el.hidden = true; }, 400); }, 2600); }
  /* Day/Night: a Tools-sheet toggle (never a floating bar). It drives map3's own Day/Night state through that button, so both stay in step; the tooltip carries the Sun position. */
  function sunTxt() { var s = sunNow(), la = s.dec / R, lo = s.lon / R; return "Sun over " + Math.abs(la).toFixed(0) + "\u00B0" + (la < 0 ? "S " : "N ") + Math.abs(lo).toFixed(0) + "\u00B0" + (lo < 0 ? "W" : "E"); }
  function sunTool() {
    var leg = function () { return d.querySelector('#m3_lyr button[data-v="sun"]'); };
    var cur = function () { var b = leg(); return b ? b.getAttribute("aria-pressed") === "true" : sunOn; };
    try { W.bnTools.add({ id: "g3-sun", icon: ICO.sun, label: LBL.sun, toggle: true, pressed: cur(),
      onChange: function (v) { var b = leg(); if (b && (b.getAttribute("aria-pressed") === "true") !== !!v) b.click(); } }); } catch (e) {}
    function tip() { var bt = d.getElementById("m3_tool_g3-sun"); if (bt) { var t = "Day/Night \u00B7 " + sunTxt(); bt.title = t; bt.setAttribute("aria-label", t); }
      try { if (W.bnTools.get("g3-sun") !== cur()) W.bnTools.set("g3-sun", cur()); } catch (e) {} }
    tip(); setInterval(tip, 20000);
    var lb = leg(); if (lb && W.MutationObserver) new MutationObserver(tip).observe(lb, { attributes: true, attributeFilter: ["aria-pressed"] });
  }
  function buttons() {
    /* Dec 4 2026 (Matt t513u): the globe's own toggles (Stars, Atmosphere, Aurora) live in the Layers group of the Map sheet, beside Pins, Heat glow,
       Day/Night and City lights. Satellite is no longer a toggle: it is the "Satellite" map style (Map sheet), set through bnGlobe.set("photo"). */
    var KS = ["stars", "atmo"].concat(AURORA_LIVE ? ["aurora"] : []);
    var g = d.getElementById("m3_lyr");
    if (g && !g.querySelector("[data-g]")) KS.forEach(function (k) {
      var b = d.createElement("button"); b.type = "button"; b.setAttribute("data-g", k); b.setAttribute("aria-pressed", String(S[k])); b.textContent = LBL[k];
      b.addEventListener("click", function () { setOpt(k, !S[k]); }); g.appendChild(b); });
    try { d.dispatchEvent(new CustomEvent("bn:g3buttons")); } catch (e) {}
  }
  function css() {
    var s = d.createElement("style"); s.id = "g3_css";
    s.textContent = ".g3-sky-cv{position:fixed;inset:0;width:100vw;height:100vh;height:100dvh;display:block;pointer-events:none;background:#010103}" +
      "html body.g3-sky .m3-map{background:transparent}html body.g3-sky.m3-flat .m3-map{background:#04060b}body.m3-flat .g3-sky-cv{display:none}" +
      ".m3-cell[data-tool^=\"g3-\"] .m3-sl{overflow:visible;text-overflow:clip;letter-spacing:-.02em}";
    d.head.appendChild(s);
  }

  /* ---------- fps probe (QA) ---------- */
  function fpsSample(ms) { return new Promise(function (ok) { var t0 = performance.now(), last = t0, n = 0, worst = 0, ds = [];
    (function f(now) { n++; var dt = now - last; last = now; if (n > 1) { ds.push(dt); worst = Math.max(worst, dt); } if (now - t0 < (ms || 3000)) requestAnimationFrame(f);
      else { ds.sort(function (a, b) { return a - b; }); ok({ fps: Math.round((n - 1) / ((now - t0) / 1000) * 10) / 10, p95ms: Math.round(ds[Math.floor(ds.length * 0.95)] || 0), worstMs: Math.round(worst), frames: n }); } })(t0); }); }

  /* ---------- boot ---------- */
  function attach(m) {
    map = m; L("attach");
    /* map3.js may have started before this file ran (deferred scripts): apply the saved Day/Night choice (on by default) to its state now */
    try { var st = W.__m3.state(); if (st && !st._g3) { st._g3 = 1; st.sun = lsGet(LSK.sun, true); sunOn = st.sun;
      var sb = d.querySelector('#m3_lyr button[data-v="sun"]'); if (sb) sb.setAttribute("aria-pressed", String(st.sun));
      if (map.loaded() && W.__m3.lv) W.__m3.lv(); } } catch (e) {}
    var skyOK = false; try { skyOK = skyInit(); } catch (e) { L("sky init failed " + e.message); }
    if (!skyOK) need.sky = need.stars = 1;
    P.sky.then(function (im) { if (skyOK) skyTex(im); need.sky = 1; skyDraw(true); checkReady();
      if (A.sky2 && skyOK) setTimeout(function () { loadImg(A.sky2).then(function (im2) { skyTex(im2); skyDraw(true); L("sky 4k"); }).catch(function () {}); }, 4000); })
      .catch(function (e) { need.sky = 1; L("sky " + e.message); checkReady(); });
    P.stars.then(function (ab) { if (skyOK) skyStars(ab); need.stars = 1; skyDraw(true); checkReady(); }).catch(function (e) { need.stars = 1; L("stars " + e.message); checkReady(); });
    Promise.all([P.under, P.lights]).then(function (r) { try { nightPrep(r[0], r[1]); nightPaint(); } catch (e) { L("night " + e.message); } need.night = 1; whenLoaded(); })
      .catch(function (e) { L("night assets " + e.message); need.night = 1; whenLoaded(); });
    P.under.then(function () { need.under = 1; whenLoaded(); }).catch(function () { need.under = 1; whenLoaded(); });
    if (AURORA_LIVE) { try { auroraPrep(); auroraLoad(); } catch (e) { L("aurora " + e.message); } }
    function whenLoaded() { function go() { try { addLayers(); addNight(); } catch (e) { L("layers " + e.message); layersOn = true; } checkReady(); }
      (function wait() { if (map.isStyleLoaded() || map.loaded()) go(); else setTimeout(wait, 80); })(); }
    map.on("render", function () { skyDraw(false); });
    map.on("move", function () { if (S.aurora) auroraKick(); });
    map.on("zoomend", function () { if (S.aurora) auroraKick(); });
    W.addEventListener("resize", function () { skySize(); skyDraw(true); });
    d.addEventListener("visibilitychange", function () { if (!d.hidden) { auroraKick(); skyDraw(true); } });
    setInterval(function () { skyDraw(true); }, 30000);
    setInterval(function () { if (S.photo && sunOn) nightPaint(); setLight(); }, 120000);
    setInterval(function () { if (AU.grid) auroraBase(); }, 10 * 60000);
    map.on("styledata", function () { if (layersOn && !map.getSource("g3-under")) { layersOn = false; try { addLayers(); } catch (e) {} } });
  }
  css();
  W.bnGlobe = {
    aur3d: function () { return { n: AC.n, drawn: AC.drawn, err: AC.err, built: AC.built, layer: !!(map && map.getLayer("g3-aur3d")), on: S.aurora }; },
    ready: function () { return isReady; },
    onReady: function (f) { if (isReady) f(); else readyCbs.push(f); },
    prefetch: prefetch,
    photo: function () { return S.photo; },
    sunDefault: function () { return lsGet(LSK.sun, true); },
    sun: function (on) { sunOn = !!on; lsSet(LSK.sun, sunOn); vis("g3-night", S.photo && sunOn); if (sunOn && NI.cx) nightPaint(); else polePaint(); try { map && map.triggerRepaint(); } catch (e) {} },
    atmoBlend: atmoBlend,
    set: setOpt,
    state: function () { return { photo: S.photo, stars: S.stars, atmo: S.atmo, aurora: S.aurora, sun: sunOn, weak: weak, ready: isReady, need: need, nStars: SK.nStars, skyFrames: SK.frames, nightMs: NI.t,
      aurora: { obs: AU.obs, on: AU.on, err: AU.err, gmax: AU.gmax, hi: AU.hi }, prefetch: { done: PF.n, queued: PF.q.length }, log: log.slice(-30) }; },
    sunNow: sunNow, fps: fpsSample,
    _attach: attach
  };
  (function wait(n) {   /* map3.js builds the map inside its own start(); pick it up as soon as it exists */
    var m = W.__m3 && W.__m3.map && W.__m3.map(); if (m) { attach(m); buttons(); return; }
    if (n < 600) setTimeout(function () { wait(n + 1); }, 25);
  })(0);
})();
