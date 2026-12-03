/* BLACKOUT.NETWORK menu background: a zoomed-out 3D perspective field of
   slow, silky radio waves radiating over a city skyline as a rolling
   blackout sweeps the grid dark, then restores it.
   Original, code-rendered canvas (no images, no libraries). Lazy-loaded
   by menu5.py the first time a menu opens.
   Projection: real (x, y, z) camera space, focal length, depth sorting
   and atmospheric distance fog. Slow orbital camera drift plus soft
   pointer parallax. Every wave path is a high-segment smooth quadratic
   curve (no jagged polylines). Pauses requestAnimationFrame when the
   menu is closed or the tab is hidden; prefers-reduced-motion draws one
   static frame. DPR <= 2 and a pixel budget.
   Soft kill switch: window.BN_MENU_3D_OFF=true.
   The canvas is pointer-events:none and sits behind the menu links. */
(function () {
  "use strict";
  if (window.__bnCity) return;
  var T = 52, STATIC_T = 30.0, RM = false, COARSE = false;
  try { RM = matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) {}
  try { COARSE = matchMedia("(pointer: coarse)").matches; } catch (e) {}
  var MENUS = "#bn-menu.bn-open,#h_menu.open,#w2_menu:not([hidden])";
  var TAU = 6.283185307179586, PI = 3.141592653589793;
  var LIT_END = 12, SWEEP_END = 24, DARK_END = 36, REST_END = 48;

  function sm(x) { x = x < 0 ? 0 : x > 1 ? 1 : x; return x * x * (3 - 2 * x); }
  function cl(x, a, b) { return x < a ? a : x > b ? b : x; }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function hash(a, b) {
    var h = Math.imul(a ^ 0x9E3779B1, 0x85EBCA6B) ^ Math.imul((b + 0x7F4A7C15) | 0, 0xC2B2AE35);
    h ^= h >>> 13; h = Math.imul(h, 0x27D4EB2F); h ^= h >>> 15;
    return (h >>> 0) / 4294967296;
  }

  function bakeHalo() {
    var cv = document.createElement("canvas"); cv.width = 64; cv.height = 64;
    var x = cv.getContext("2d"), g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
    g.addColorStop(0, "rgba(255,255,255,1)");
    g.addColorStop(0.22, "rgba(255,255,255,0.45)");
    g.addColorStop(0.55, "rgba(255,255,255,0.10)");
    g.addColorStop(1, "rgba(255,255,255,0)");
    x.fillStyle = g; x.fillRect(0, 0, 64, 64);
    return cv;
  }

  function Field(cv) {
    this.cv = cv;
    this.ctx = cv.getContext("2d", { alpha: false });
    this.S = null;
    this.raf = 0; this.on = false; this.last = 0; this.minDt = 14.5;
    this.ema = 0; this.iv = 0; this.slow = 0; this.prev = 0; this.t0 = 0;
    this.fixed = null; this.dirty = 0; this.vis = true;
    this.ptrX = 0; this.ptrY = 0; this.ptrTX = 0; this.ptrTY = 0;
    this.capCache = {};
    this.halo = bakeHalo();
    this._pts = [];
    this._ptn = 0;
  }

  Field.prototype.killed = function () { return !!window.BN_MENU_3D_OFF; };

  Field.prototype.stale = function () {
    var S = this.S, r = this.cv.getBoundingClientRect();
    if (!S) return true;
    return Math.abs(S.cssW - r.width) > 1 || Math.abs(S.cssH - r.height) > 1;
  };

  Field.prototype.rebuild = function () {
    var cv = this.cv, r = cv.getBoundingClientRect(), cssW = Math.max(1, r.width), cssH = Math.max(1, r.height);
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (cssW * cssH * dpr * dpr > 1800000) dpr = Math.max(1, Math.sqrt(1800000 / (cssW * cssH)));
    var W = Math.max(1, Math.round(cssW * dpr)), H = Math.max(1, Math.round(cssH * dpr));
    if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
    var u = Math.min(cssW, cssH) / 390;
    var lite = COARSE || cssW < 700;
    var S = {
      W: W, H: H, cssW: cssW, cssH: cssH, dpr: dpr, u: u,
      cx: W * 0.42, cy: H * 0.38,
      focal: Math.min(W, H) * 1.02,
      near: 1.4, far: 96,
      txs: makeTxs(),
      arcs: makeArcs(),
      ribbons: makeRibbons(lite),
      pulses: makePulses(lite),
      city: makeCity(lite),
      ridge: makeRidge(),
      lite: lite
    };
    this.bakeScrims(S);
    this.S = S;
    this.capCache = {};
    return S;
  };

  function makeTxs() {
    // Origins live among the mid/far city so waves radiate out above the skyline.
    return [
      { x: -6.2, y: 0, z: 22.0, h: 2.05, p: 12.8, ph: 0.00, n: 6, rmax: 26, kind: 0, pow: 1.00 },
      { x:  5.4, y: 0, z: 31.0, h: 1.70, p: 15.4, ph: 1.85, n: 5, rmax: 24, kind: 1, pow: 0.68 },
      { x: -13.5, y: 0, z: 42.0, h: 1.85, p: 17.2, ph: 3.20, n: 5, rmax: 28, kind: 0, pow: 0.50 },
      { x:  1.6, y: 0, z: 54.0, h: 1.55, p: 19.4, ph: 4.55, n: 4, rmax: 30, kind: 1, pow: 0.36 }
    ];
  }

  function makeArcs() {
    return [
      { ax: -6.2, az: 22.0, bx:  11.0, bz: 48.0, h: 8.4, p: 16.8, ph: 0.4, kind: 0 },
      { ax: -6.2, az: 22.0, bx: -20.0, bz: 56.0, h: 9.2, p: 19.4, ph: 2.1, kind: 1 },
      { ax:  5.4, az: 31.0, bx: -10.0, bz: 62.0, h: 7.4, p: 21.2, ph: 3.8, kind: 0 },
      { ax: -13.5, az: 42.0, bx: 12.0, bz: 68.0, h: 9.6, p: 23.8, ph: 1.2, kind: 1 }
    ];
  }

  function makeRibbons(lite) {
    var out = [], i, txs = makeTxs(), tx, k, angs;
    for (i = 0; i < txs.length; i++) {
      tx = txs[i];
      angs = lite || i > 2 ? [ -0.22 + i * 0.05 ] : [ -0.22 + i * 0.05, 0.58 + i * 0.07 ];
      for (k = 0; k < angs.length; k++) {
        out.push({
          x: tx.x, z: tx.z, ang: angs[k],
          amp: (0.28 + 0.06 * k) * tx.pow,
          lam: 5.6 + k * 0.6,
          spd: 0.33 + k * 0.03,
          ph: i * 0.8 + k * 1.2,
          len: 16 + i * 1.6,
          kind: (k + i) % 2,
          pow: tx.pow * (0.78 - k * 0.1)
        });
      }
    }
    return out;
  }

  function makePulses(lite) {
    var out = [], i, txs = makeTxs();
    for (i = 0; i < txs.length; i++) {
      out.push({ x: txs[i].x, z: txs[i].z, ang: -0.24 + i * 0.2, p: 13.2 + i * 1.2, ph: i * 1.1, len: 18 + i, kind: txs[i].kind, pow: txs[i].pow });
      if (!lite) out.push({ x: txs[i].x, z: txs[i].z, ang: 0.7 + i * 0.28, p: 16.4 + i * 1.1, ph: i * 0.8 + 2.2, len: 20 + i, kind: 1 - txs[i].kind, pow: txs[i].pow * 0.7 });
    }
    return out;
  }


  function makeRidge() {
    var pts = [], i, n = 64, x;
    for (i = 0; i <= n; i++) {
      x = -40 + (i / n) * 62;
      pts.push({
        x: x,
        z: 62 + 5 * hash(i + 3, 2),
        h: 0.8 + 2.8 * Math.pow(hash(i + 3, 4), 0.65) * (0.5 + 0.5 * Math.abs(Math.sin(i * 0.55 + 0.4)))
      });
    }
    return pts;
  }

  function makeCity(lite) {
    var b = [], layer, i, n, x, z, w, d, h, seed, x0, x1, z0, z1, w0, w1, h0, h1, gap, step;
    var layers = lite
      ? [
        { n: 48, z0: 44, z1: 66, x0: -32, x1: 18, w0: 0.55, w1: 1.5, h0: 1.4, h1: 3.2, gap: 0.12, layer: 0 },
        { n: 34, z0: 28, z1: 44, x0: -28, x1: 15, w0: 0.8, w1: 2.0, h0: 2.2, h1: 4.8, gap: 0.18, layer: 1 },
        { n: 18, z0: 16, z1: 28, x0: -24, x1: 11, w0: 1.0, w1: 2.3, h0: 2.6, h1: 5.6, gap: 0.28, layer: 2 }
      ]
      : [
        { n: 72, z0: 44, z1: 68, x0: -36, x1: 20, w0: 0.5, w1: 1.6, h0: 1.3, h1: 3.4, gap: 0.08, layer: 0 },
        { n: 48, z0: 28, z1: 44, x0: -30, x1: 16, w0: 0.75, w1: 2.1, h0: 2.2, h1: 5.2, gap: 0.14, layer: 1 },
        { n: 22, z0: 15.5, z1: 28, x0: -26, x1: 12, w0: 0.95, w1: 2.5, h0: 2.7, h1: 6.0, gap: 0.22, layer: 2 }
      ];
    for (layer = 0; layer < layers.length; layer++) {
      var L = layers[layer];
      x = L.x0;
      for (i = 0; i < L.n; i++) {
        seed = (L.layer + 1) * 131 + i * 17 + 23;
        w = L.w0 + (L.w1 - L.w0) * hash(seed, 4);
        d = w * (0.5 + 0.65 * hash(seed, 5));
        h = L.h0 + (L.h1 - L.h0) * Math.pow(hash(seed, 6), 0.62);
        z = L.z0 + (L.z1 - L.z0) * hash(seed, 7);
        if (hash(seed, 8) > 0.04) {
          b.push({
            x: x + w * 0.5, z: z, w: w, d: d, h: h,
            layer: L.layer, seed: seed,
            cols: Math.max(2, Math.round(w * (L.layer === 0 ? 1.0 : 1.55))),
            rows: Math.max(2, Math.round(h * (L.layer === 0 ? 1.2 : 2.0))),
            beacon: hash(seed, 9) < (L.layer === 0 ? 0.08 : 0.28) && h > (L.h0 + L.h1) * 0.42,
            spire: hash(seed, 11) < 0.22 ? h * (0.12 + 0.18 * hash(seed, 12)) : 0
          });
        }
        step = w + L.gap * (0.45 + 0.9 * hash(seed, 10));
        x += step;
        if (x > L.x1) x = L.x0 + hash(seed, 13) * 1.4;
      }
    }
    b.sort(function (A, B) { return B.z - A.z; });
    return b;
  }

  function lightOf(b, t) {
    var u = cl((b.x + 30) / 52, 0, 1);
    var cycle = t % T, lit = 1, dark = 0, flick = 0, edge, front;
    if (cycle < LIT_END) lit = 1;
    else if (cycle < SWEEP_END) {
      front = (cycle - LIT_END) / (SWEEP_END - LIT_END);
      edge = front - u;
      if (edge < -0.07) lit = 1;
      else if (edge < 0.015) {
        flick = 1;
        var env = sm(1 - Math.abs(edge) / 0.085);
        var pulse = 0.42 + 0.58 * (0.5 + 0.5 * Math.sin(cycle * 16 + b.seed * 0.01));
        lit = lerp(1, pulse, env);
      } else { lit = 0; dark = 1; }
    } else if (cycle < DARK_END) { lit = 0; dark = 1; }
    else if (cycle < REST_END) {
      front = (cycle - DARK_END) / (REST_END - DARK_END);
      edge = front - u;
      if (edge < 0) { lit = 0; dark = 1; }
      else lit = sm(cl(edge / 0.1, 0, 1));
    } else lit = 1;
    return { lit: lit, dark: dark, flick: flick };
  }

  function cityGlow(t) {
    var cycle = t % T, i, u, acc = 0, n = 8;
    for (i = 0; i < n; i++) {
      u = (i + 0.5) / n;
      acc += lightOf({ x: -30 + u * 52, seed: 1 }, t).lit;
    }
    return acc / n;
  }

  Field.prototype.bakeScrims = function (S) {
    var ctx = this.ctx, W = S.W, H = S.H, f, a, b, c;
    var sky = ctx.createLinearGradient(0, 0, 0, H);
    sky.addColorStop(0, "#000000");
    sky.addColorStop(0.34, "#000000");
    sky.addColorStop(0.48, "#030508");
    sky.addColorStop(1, "#000000");
    S.skyG = sky;
    var right = ctx.createLinearGradient(W * 0.40, 0, W, 0);
    right.addColorStop(0, "rgba(0,0,0,0)");
    right.addColorStop(0.50, "rgba(0,0,0,0.36)");
    right.addColorStop(1, "rgba(0,0,0,0.80)");
    S.rightG = right;
    var bot = ctx.createLinearGradient(0, H * 0.50, 0, H);
    bot.addColorStop(0, "rgba(0,0,0,0)");
    bot.addColorStop(0.50, "rgba(0,0,0,0.28)");
    bot.addColorStop(1, "rgba(0,0,0,0.68)");
    S.botG = bot;
    f = Math.min(56 * S.dpr, W * 0.13);
    a = ctx.createLinearGradient(0, 0, f, 0);
    a.addColorStop(0, "rgba(0,0,0,1)"); a.addColorStop(1, "rgba(0,0,0,0)");
    b = ctx.createLinearGradient(W - f, 0, W, 0);
    b.addColorStop(0, "rgba(0,0,0,0)"); b.addColorStop(1, "rgba(0,0,0,1)");
    c = ctx.createLinearGradient(0, H - f * 0.9, 0, H);
    c.addColorStop(0, "rgba(0,0,0,0)"); c.addColorStop(1, "rgba(0,0,0,1)");
    S.fadeG = [a, b, c]; S.fadeW = f;
  };

  Field.prototype.cam = function (t, S) {
    var px = this.ptrX, py = this.ptrY;
    var yaw = 0.020 * Math.sin(t * 0.05) + 0.012 * Math.sin(t * 0.017) + px * 0.04;
    var pitch = -0.255 + 0.012 * Math.sin(t * 0.04 + 0.4) + py * 0.024;
    var x = 0.22 * Math.sin(t * 0.022) + px * 0.5;
    var y = 11.6 + 0.16 * Math.sin(t * 0.036);
    var z = -11.8 + 0.26 * Math.sin(t * 0.03);
    return {
      x: x, y: y, z: z,
      cy: Math.cos(yaw), sy: Math.sin(yaw),
      cp: Math.cos(pitch), sp: Math.sin(pitch),
      focal: S.focal, cx: S.cx, cy0: S.cy, near: S.near, far: S.far
    };
  };

  function project(x, y, z, cam, out) {
    var dx = x - cam.x, dy = y - cam.y, dz = z - cam.z;
    var x1 = dx * cam.cy - dz * cam.sy;
    var z1 = dx * cam.sy + dz * cam.cy;
    var y1 = dy * cam.cp - z1 * cam.sp;
    var z2 = dy * cam.sp + z1 * cam.cp;
    if (z2 < cam.near) return null;
    var s = cam.focal / z2;
    out.x = cam.cx + x1 * s;
    out.y = cam.cy0 - y1 * s;
    out.z = z2;
    out.s = s;
    return out;
  }

  function fog(z, cam) {
    var t = (z - cam.near) / (cam.far - cam.near);
    if (t < 0) t = 0; else if (t > 1) t = 1;
    return (1 - t) * (1 - t);
  }

  Field.prototype.pt = function () {
    var p = this._pts[this._ptn];
    if (!p) { p = { x: 0, y: 0, z: 0, s: 0 }; this._pts[this._ptn] = p; }
    this._ptn++;
    return p;
  };

  // Silky quadratic mid-point stroke. Open or closed. Never a jagged polyline.
  Field.prototype.strokeSmooth = function (ctx, pts, n, closed) {
    var i, a, b, mx, my, j;
    if (n < 2) return false;
    if (n === 2) {
      ctx.beginPath(); ctx.moveTo(pts[0].x, pts[0].y); ctx.lineTo(pts[1].x, pts[1].y); ctx.stroke();
      return true;
    }
    ctx.beginPath();
    if (closed && n >= 3) {
      mx = (pts[n - 1].x + pts[0].x) * 0.5;
      my = (pts[n - 1].y + pts[0].y) * 0.5;
      ctx.moveTo(mx, my);
      for (i = 0; i < n; i++) {
        j = (i + 1) % n;
        ctx.quadraticCurveTo(pts[i].x, pts[i].y, (pts[i].x + pts[j].x) * 0.5, (pts[i].y + pts[j].y) * 0.5);
      }
      ctx.closePath();
    } else {
      ctx.moveTo(pts[0].x, pts[0].y);
      ctx.lineTo((pts[0].x + pts[1].x) * 0.5, (pts[0].y + pts[1].y) * 0.5);
      for (i = 1; i < n - 1; i++) {
        ctx.quadraticCurveTo(pts[i].x, pts[i].y, (pts[i].x + pts[i + 1].x) * 0.5, (pts[i].y + pts[i + 1].y) * 0.5);
      }
      ctx.lineTo(pts[n - 1].x, pts[n - 1].y);
    }
    ctx.stroke();
    return true;
  };

  Field.prototype.draw = function (t) {
    var S = this.S, ctx = this.ctx, W = S.W, H = S.H, cam, glow;
    if (this.killed()) { ctx.fillStyle = "#000000"; ctx.fillRect(0, 0, W, H); return; }
    if (!RM) {
      this.ptrX += (this.ptrTX - this.ptrX) * 0.03;
      this.ptrY += (this.ptrTY - this.ptrY) * 0.03;
    }
    cam = this.cam(t, S);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
    ctx.fillStyle = S.skyG; ctx.fillRect(0, 0, W, H);
    glow = cityGlow(t);
    this.drawHorizon(ctx, S, cam, glow);
    this.drawRidge(ctx, S, cam, glow);
    this.drawCity(ctx, S, cam, t);
    this.drawArcs(ctx, S, cam, t);
    this.drawRibbons(ctx, S, cam, t);
    this.drawRings(ctx, S, cam, t);
    this.drawPulses(ctx, S, cam, t);
    this.drawOrigins(ctx, S, cam, t);
    this.drawMasts(ctx, S, cam, t);
    ctx.globalCompositeOperation = "source-over";
    ctx.globalAlpha = 1;
    ctx.fillStyle = S.rightG; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = S.botG; ctx.fillRect(0, 0, W, H);
    this.fade(S);
    this.caption(t, S);
  };

  Field.prototype.drawHorizon = function (ctx, S, cam, glow) {
    var a = { x: 0, y: 0, z: 0, s: 0 }, b = { x: 0, y: 0, z: 0, s: 0 };
    if (!project(-110, 0, 86, cam, a) || !project(110, 0, 86, cam, b)) return;
    var y = (a.y + b.y) * 0.5, H = S.H, W = S.W, g;
    g = ctx.createLinearGradient(0, y - H * 0.12, 0, y + H * 0.22);
    g.addColorStop(0, "rgba(126,200,216,0)");
    g.addColorStop(0.46, "rgba(126,200,216," + (0.04 + 0.03 * glow).toFixed(3) + ")");
    g.addColorStop(0.56, "rgba(255,184,92," + (0.05 + 0.10 * glow).toFixed(3) + ")");
    g.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = g;
    ctx.fillRect(0, y - H * 0.12, W, H * 0.34);
    ctx.strokeStyle = "rgba(200,212,224," + (0.06 + 0.04 * glow).toFixed(3) + ")";
    ctx.lineWidth = Math.max(1, S.dpr * 0.5);
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke();
  };


  Field.prototype.drawRidge = function (ctx, S, cam, glow) {
    var pts = S.ridge, i, p = { x: 0, y: 0, z: 0, s: 0 }, q = { x: 0, y: 0, z: 0, s: 0 }, started = 0, firstG = null, lastG = null;
    ctx.beginPath();
    for (i = 0; i < pts.length; i++) {
      if (!project(pts[i].x, pts[i].h, pts[i].z, cam, p)) continue;
      if (!started) { ctx.moveTo(p.x, p.y); started = 1; }
      else ctx.lineTo(p.x, p.y);
      if (project(pts[i].x, 0, pts[i].z, cam, q)) {
        if (!firstG) firstG = { x: q.x, y: q.y };
        lastG = { x: q.x, y: q.y };
      }
    }
    if (!started || !firstG || !lastG) return;
    ctx.lineTo(lastG.x, lastG.y);
    ctx.lineTo(firstG.x, firstG.y);
    ctx.closePath();
    ctx.globalAlpha = 0.55 + 0.2 * glow;
    ctx.fillStyle = "rgba(10,12,16,0.85)";
    ctx.fill();
    ctx.globalAlpha = 1;
  };

  Field.prototype.drawCity = function (ctx, S, cam, t) {
    var list = S.city, i, b, lit, fg, A, B, C, D, E, F, half, zf, zb, side, p1, p2, p3, p4, p5, p6;
    var fill, win, wr, wc, r, c, on, wx, wy, ww, wh, pr, pulse, topY;
    ctx.globalCompositeOperation = "source-over";
    ctx.lineJoin = "miter";
    for (i = 0; i < list.length; i++) {
      b = list[i];
      lit = lightOf(b, t);
      fg = fog(b.z, cam);
      if (fg < 0.02) continue;
      half = b.w * 0.5;
      zf = b.z - b.d * 0.45;
      zb = b.z + b.d * 0.45;
      this._ptn = 0;
      A = this.pt(); B = this.pt(); C = this.pt(); D = this.pt();
      if (!project(b.x - half, 0, zf, cam, A)) continue;
      if (!project(b.x + half, 0, zf, cam, B)) continue;
      if (!project(b.x + half, b.h, zf, cam, C)) continue;
      if (!project(b.x - half, b.h, zf, cam, D)) continue;
      // volume side
      side = cam.x < b.x ? 1 : -1;
      E = this.pt(); F = this.pt();
      var sx = b.x + side * half;
      var sideOk = project(sx, 0, zb, cam, E) && project(sx, b.h, zb, cam, F);
      var warm = lit.lit, bodyR, bodyG, bodyB, bodyA;
      if (warm > 0.12) {
        bodyR = 18 + 16 * warm * fg; bodyG = 16 + 10 * warm * fg; bodyB = 14 + 4 * warm * fg;
        bodyA = 0.62 + 0.34 * fg;
      } else {
        bodyR = 16; bodyG = 18; bodyB = 22;
        bodyA = 0.58 + 0.34 * fg;
      }
      fill = "rgba(" + bodyR.toFixed(0) + "," + bodyG.toFixed(0) + "," + bodyB.toFixed(0) + "," + bodyA.toFixed(3) + ")";
      ctx.globalAlpha = 1;
      ctx.fillStyle = fill;
      if (sideOk) {
        ctx.beginPath();
        if (side < 0) {
          ctx.moveTo(A.x, A.y); ctx.lineTo(E.x, E.y); ctx.lineTo(F.x, F.y); ctx.lineTo(D.x, D.y);
        } else {
          ctx.moveTo(B.x, B.y); ctx.lineTo(E.x, E.y); ctx.lineTo(F.x, F.y); ctx.lineTo(C.x, C.y);
        }
        ctx.closePath(); ctx.fill();
      }
      ctx.beginPath();
      ctx.moveTo(A.x, A.y); ctx.lineTo(B.x, B.y); ctx.lineTo(C.x, C.y); ctx.lineTo(D.x, D.y);
      ctx.closePath(); ctx.fill();
      if (b.spire > 0) {
        p1 = this.pt(); p2 = this.pt(); p3 = this.pt();
        if (project(b.x, b.h + b.spire, zf, cam, p1) && project(b.x - half * 0.18, b.h, zf, cam, p2) && project(b.x + half * 0.18, b.h, zf, cam, p3)) {
          ctx.beginPath(); ctx.moveTo(p2.x, p2.y); ctx.lineTo(p1.x, p1.y); ctx.lineTo(p3.x, p3.y); ctx.closePath(); ctx.fill();
        }
      }
      // windows
      if (lit.lit > 0.03 && b.layer > 0 && (C.y < A.y - 8)) {
        wr = b.rows; wc = b.cols;
        ww = (B.x - A.x) / (wc + 1);
        wh = (A.y - D.y) / (wr + 1);
        if (ww >= 1.1 * S.dpr && wh >= 1.1 * S.dpr) {
          ctx.globalAlpha = lit.lit * (0.7 + 0.3 * fg);
          for (r = 0; r < wr; r++) {
            for (c = 0; c < wc; c++) {
              on = hash(b.seed, r * 31 + c * 3) > 0.34;
              if (!on) continue;
              wx = A.x + ww * (c + 0.65);
              wy = D.y + wh * (r + 0.65);
              win = hash(b.seed, r * 17 + c) > 0.72 ? "rgba(255,230,210,0.92)" : "rgba(255,184,92,0.88)";
              if (hash(b.seed, r + c * 9) > 0.88) win = "rgba(210,228,235,0.86)";
              ctx.fillStyle = win;
              ctx.fillRect(wx, wy, Math.max(1, ww * 0.42), Math.max(1, wh * 0.42));
            }
          }
          ctx.globalAlpha = 1;
        }
      }
      // beacons
      if (b.beacon) {
        p1 = this.pt();
        topY = b.h + b.spire;
        if (project(b.x, topY, zf, cam, p1)) {
          if (lit.dark) {
            pulse = 0.62 + 0.38 * (0.5 + 0.5 * Math.sin(t * 2.1 + b.seed * 0.02));
            ctx.globalCompositeOperation = "lighter";
            ctx.globalAlpha = 0.95 * fg * pulse;
            pr = cl(p1.s * 0.11, 2.6 * S.dpr, 11 * S.dpr);
            ctx.drawImage(this.halo, p1.x - pr * 2.8, p1.y - pr * 2.8, pr * 5.6, pr * 5.6);
            ctx.fillStyle = "rgba(220,48,42," + (0.98 * pulse).toFixed(3) + ")";
            ctx.beginPath(); ctx.arc(p1.x, p1.y, Math.max(1.0, 1.35 * S.dpr), 0, TAU); ctx.fill();
            ctx.globalCompositeOperation = "source-over";
            ctx.globalAlpha = 1;
          } else if (lit.lit > 0.4) {
            ctx.globalCompositeOperation = "lighter";
            ctx.globalAlpha = 0.55 * fg * lit.lit;
            pr = cl(p1.s * 0.05, 1.4 * S.dpr, 5.5 * S.dpr);
            ctx.drawImage(this.halo, p1.x - pr * 2.2, p1.y - pr * 2.2, pr * 4.4, pr * 4.4);
            ctx.globalCompositeOperation = "source-over";
            ctx.globalAlpha = 1;
          }
        }
      }
    }
    ctx.globalAlpha = 1;
  };

  Field.prototype.collectCircle = function (cam, cx, cy, cz, radius, segs, wob, phase, dest) {
    var i, ang, y, n = 0, p, ok, run = [], runs = dest || [];
    run = [];
    for (i = 0; i < segs; i++) {
      ang = (i / segs) * TAU;
      y = cy + (wob ? wob * Math.sin(ang + phase) : 0);
      p = { x: 0, y: 0, z: 0, s: 0 };
      ok = project(cx + Math.cos(ang) * radius, y, cz + Math.sin(ang) * radius, cam, p);
      if (ok) run.push(p);
      else if (run.length) { runs.push(run); run = []; }
    }
    if (run.length) runs.push(run);
    return runs;
  };

  Field.prototype.drawRings = function (ctx, S, cam, t) {
    var txs = S.txs, i, k, tx, age, r, lift, fg, w, segs, crest, bloom, wave, n = 0, runs, ri, closed;
    var items = this._rings || (this._rings = []);
    for (i = 0; i < txs.length; i++) {
      tx = txs[i];
      for (k = 0; k < tx.n; k++) {
        age = (t / tx.p + tx.ph / TAU + k / tx.n) % 1;
        r = 0.9 + age * tx.rmax;
        if (r > tx.rmax * 0.97) continue;
        lift = 1.15 + tx.h * 0.18 * Math.sin(age * PI);
        items[n++] = { tx: tx, r: r, age: age, lift: lift, z: tx.z, kind: tx.kind, pow: tx.pow, ph: t * 0.16 + k };
      }
    }
    items.length = n;
    items.sort(function (A, B) { return (B.z + B.r * 0.22) - (A.z + A.r * 0.22); });
    ctx.globalCompositeOperation = "lighter";
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    for (i = 0; i < n; i++) {
      wave = items[i];
      tx = wave.tx;
      fg = fog(tx.z + wave.r * 0.38, cam) * (1 - sm((wave.age - 0.74) / 0.26)) * sm(wave.age / 0.10) * wave.pow;
      if (fg < 0.016) continue;
      segs = S.lite ? (wave.r > 16 ? 72 : 88) : (wave.r > 18 ? 96 : 120);
      if (wave.kind === 0) {
        bloom = "rgba(255,138,31," + (0.09 * fg).toFixed(3) + ")";
        crest = "rgba(255,184,92," + (0.66 * fg).toFixed(3) + ")";
      } else {
        bloom = "rgba(126,200,216," + (0.07 * fg).toFixed(3) + ")";
        crest = "rgba(200,220,230," + (0.54 * fg).toFixed(3) + ")";
      }
      w = (2.0 + 2.3 * (1 - wave.age)) * S.dpr * (0.5 + 0.65 * fg);
      runs = this.collectCircle(cam, tx.x, wave.lift, tx.z, wave.r, segs, 0.10, wave.ph, []);
      for (ri = 0; ri < runs.length; ri++) {
        closed = runs.length === 1 && runs[ri].length >= segs - 1;
        ctx.strokeStyle = bloom; ctx.lineWidth = w * 2.0;
        this.strokeSmooth(ctx, runs[ri], runs[ri].length, closed);
        ctx.strokeStyle = crest; ctx.lineWidth = Math.max(0.7, w * 0.46);
        this.strokeSmooth(ctx, runs[ri], runs[ri].length, closed);
      }
    }
    ctx.globalCompositeOperation = "source-over";
  };

  Field.prototype.collectPath = function (cam, fn, steps) {
    var j, p, run = [], runs = [], ok;
    for (j = 0; j <= steps; j++) {
      p = { x: 0, y: 0, z: 0, s: 0 };
      ok = fn(j / steps, p, cam);
      if (ok) run.push(p);
      else if (run.length) { runs.push(run); run = []; }
    }
    if (run.length) runs.push(run);
    return runs;
  };

  Field.prototype.drawRibbons = function (ctx, S, cam, t) {
    var ribs = S.ribbons, i, rb, steps, u, dist, x, y, z, amp, ph, fg, w, runs, ri, midZ, cnt, j;
    steps = S.lite ? 64 : 88;
    ctx.globalCompositeOperation = "lighter";
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    for (i = 0; i < ribs.length; i++) {
      rb = ribs[i];
      runs = this.collectPath(cam, function (uu, p, cam) {
        var dist = 1.4 + uu * rb.len;
        var ph = rb.ph + t * rb.spd - dist / rb.lam * TAU;
        var amp = rb.amp * Math.sin(ph) * sm(uu / 0.14) * (1 - sm((uu - 0.74) / 0.26));
        var x = rb.x + Math.sin(rb.ang) * dist;
        var z = rb.z + Math.cos(rb.ang) * dist;
        var y = 1.15 + amp;
        return project(x, y, z, cam, p);
      }, steps);
      for (ri = 0; ri < runs.length; ri++) {
        if (runs[ri].length < 3) continue;
        midZ = 0; cnt = runs[ri].length;
        for (j = 0; j < cnt; j++) midZ += runs[ri][j].z;
        fg = fog(midZ / cnt, cam) * rb.pow;
        if (fg < 0.025) continue;
        w = Math.max(0.6, S.dpr * 1.0 * fg);
        ctx.strokeStyle = rb.kind === 0 ? "rgba(255,184,92," + (0.34 * fg).toFixed(3) + ")" : "rgba(160,214,224," + (0.28 * fg).toFixed(3) + ")";
        ctx.lineWidth = w * 1.7;
        this.strokeSmooth(ctx, runs[ri], runs[ri].length, false);
        ctx.strokeStyle = rb.kind === 0 ? "rgba(255,230,200," + (0.32 * fg).toFixed(3) + ")" : "rgba(230,244,248," + (0.26 * fg).toFixed(3) + ")";
        ctx.lineWidth = Math.max(0.5, w * 0.5);
        this.strokeSmooth(ctx, runs[ri], runs[ri].length, false);
      }
    }
    ctx.globalCompositeOperation = "source-over";
  };

  Field.prototype.drawArcs = function (ctx, S, cam, t) {
    var arcs = S.arcs, i, ar, u, x, y, z, fg, steps, runs, ri, midZ, cnt, j, p = { x: 0, y: 0, z: 0, s: 0 }, pr;
    steps = S.lite ? 64 : 84;
    ctx.globalCompositeOperation = "lighter";
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    for (i = 0; i < arcs.length; i++) {
      ar = arcs[i];
      runs = this.collectPath(cam, function (uu, p, cam) {
        var x = lerp(ar.ax, ar.bx, uu);
        var z = lerp(ar.az, ar.bz, uu);
        var y = 4 * uu * (1 - uu) * ar.h;
        return project(x, y, z, cam, p);
      }, steps);
      for (ri = 0; ri < runs.length; ri++) {
        if (runs[ri].length < 3) continue;
        midZ = 0; cnt = runs[ri].length;
        for (j = 0; j < cnt; j++) midZ += runs[ri][j].z;
        fg = fog(midZ / cnt, cam) * 0.80;
        if (fg < 0.02) continue;
        ctx.strokeStyle = ar.kind === 0 ? "rgba(255,138,31," + (0.14 * fg).toFixed(3) + ")" : "rgba(126,200,216," + (0.12 * fg).toFixed(3) + ")";
        ctx.lineWidth = Math.max(0.6, S.dpr * 1.1 * fg);
        this.strokeSmooth(ctx, runs[ri], runs[ri].length, false);
      }
      u = sm((t / ar.p + ar.ph / TAU) % 1);
      x = lerp(ar.ax, ar.bx, u);
      z = lerp(ar.az, ar.bz, u);
      y = 4 * u * (1 - u) * ar.h;
      if (project(x, y, z, cam, p)) {
        pr = cl(p.s * 0.09, 2.0 * S.dpr, 8.5 * S.dpr);
        ctx.globalAlpha = 0.8 * fog(p.z, cam);
        ctx.drawImage(this.halo, p.x - pr * 3, p.y - pr * 3, pr * 6, pr * 6);
        ctx.globalAlpha = 1;
      }
    }
    ctx.globalCompositeOperation = "source-over";
  };

  Field.prototype.drawPulses = function (ctx, S, cam, t) {
    var list = S.pulses, i, pu, u, dist, x, y, z, p = { x: 0, y: 0, z: 0, s: 0 }, fg, pr;
    ctx.globalCompositeOperation = "lighter";
    for (i = 0; i < list.length; i++) {
      pu = list[i];
      u = (t / pu.p + pu.ph / TAU) % 1;
      dist = 1.4 + sm(u) * pu.len;
      x = pu.x + Math.sin(pu.ang) * dist;
      z = pu.z + Math.cos(pu.ang) * dist;
      y = 1.2 + 0.4 * Math.sin(u * PI);
      if (!project(x, y, z, cam, p)) continue;
      fg = fog(p.z, cam) * pu.pow * (1 - sm((u - 0.82) / 0.18)) * sm(u / 0.08);
      if (fg < 0.02) continue;
      pr = cl(p.s * 0.10, 1.6 * S.dpr, 7.5 * S.dpr);
      ctx.globalAlpha = 0.78 * fg;
      ctx.drawImage(this.halo, p.x - pr * 3.0, p.y - pr * 3.0, pr * 6.0, pr * 6.0);
    }
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
  };

  Field.prototype.drawOrigins = function (ctx, S, cam, t) {
    var txs = S.txs, i, tx, a = { x: 0, y: 0, z: 0, s: 0 }, fg, pulse, pr;
    ctx.globalCompositeOperation = "lighter";
    for (i = 0; i < txs.length; i++) {
      tx = txs[i];
      if (!project(tx.x, 0.04, tx.z, cam, a)) continue;
      fg = fog(a.z, cam) * tx.pow;
      if (fg < 0.03) continue;
      pulse = 0.86 + 0.14 * Math.sin(t * (TAU / tx.p) + tx.ph);
      pr = cl(a.s * 0.48, 8 * S.dpr, 36 * S.dpr) * (0.88 + 0.12 * pulse);
      ctx.globalAlpha = 0.36 * fg * pulse;
      ctx.drawImage(this.halo, a.x - pr, a.y - pr * 0.62, pr * 2, pr * 1.24);
    }
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
  };

  Field.prototype.drawMasts = function (ctx, S, cam, t) {
    var txs = S.txs, i, tx, a = { x: 0, y: 0, z: 0, s: 0 }, b = { x: 0, y: 0, z: 0, s: 0 }, fg, pulse, pr, lw;
    ctx.globalCompositeOperation = "lighter";
    ctx.lineCap = "round";
    for (i = 0; i < txs.length; i++) {
      tx = txs[i];
      if (!project(tx.x, 0.02, tx.z, cam, a) || !project(tx.x, tx.h, tx.z, cam, b)) continue;
      fg = fog(a.z, cam) * tx.pow;
      if (fg < 0.03) continue;
      pulse = 0.82 + 0.18 * Math.sin(t * (TAU / tx.p) + tx.ph);
      lw = cl(0.016 * b.s, 0.6 * S.dpr, 1.8 * S.dpr);
      ctx.strokeStyle = tx.kind === 0 ? "rgba(255,184,92," + (0.52 * fg * pulse).toFixed(3) + ")" : "rgba(200,220,230," + (0.48 * fg * pulse).toFixed(3) + ")";
      ctx.lineWidth = lw;
      ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
      pr = cl(0.08 * b.s, 2.0 * S.dpr, 8 * S.dpr) * pulse;
      ctx.globalAlpha = 0.8 * fg * pulse;
      ctx.drawImage(this.halo, b.x - pr * 2.4, b.y - pr * 2.4, pr * 4.8, pr * 4.8);
      ctx.globalAlpha = 1;
      ctx.fillStyle = tx.kind === 0 ? "rgba(255,230,200," + (0.9 * fg * pulse).toFixed(3) + ")" : "rgba(240,248,252," + (0.9 * fg * pulse).toFixed(3) + ")";
      ctx.beginPath(); ctx.arc(b.x, b.y, Math.max(0.7, lw * 0.7), 0, TAU); ctx.fill();
    }
    ctx.globalCompositeOperation = "source-over";
  };

  Field.prototype.fade = function (S) {
    var ctx = this.ctx, W = S.W, H = S.H, f = S.fadeW;
    ctx.globalCompositeOperation = "destination-out";
    ctx.fillStyle = S.fadeG[0]; ctx.fillRect(0, 0, f, H);
    ctx.fillStyle = S.fadeG[1]; ctx.fillRect(W - f, 0, f, H);
    ctx.fillStyle = S.fadeG[2]; ctx.fillRect(0, H - f * 0.9, W, f * 0.9);
    ctx.globalCompositeOperation = "source-over";
  };

  Field.prototype.cap = function (txt, mark, S) {
    var key = mark + "|" + txt, c = this.capCache[key]; if (c) return c;
    var dpr = S.dpr, u = Math.min(S.u, 1.35), fs = 10 * u, sp = 1.55 * u, i, w = 17;
    var mcv = document.createElement("canvas"); mcv.width = 8; mcv.height = 8;
    var m = mcv.getContext("2d");
    m.font = "600 " + fs.toFixed(1) + "px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace";
    for (i = 0; i < txt.length; i++) w += m.measureText(txt[i]).width + sp;
    var cw = Math.ceil(w + 8), chh = Math.ceil(16 * u + 8);
    var cv = document.createElement("canvas"); cv.width = Math.max(1, Math.round(cw * dpr)); cv.height = Math.max(1, Math.round(chh * dpr));
    var x = cv.getContext("2d"); x.scale(dpr, dpr);
    x.font = m.font; x.textBaseline = "middle";
    var y = chh / 2;
    x.fillStyle = mark === 1 ? "rgba(255,206,150,0.95)" : mark === 2 ? "rgba(150,160,172,0.9)" : "rgba(140,226,255,0.95)";
    if (mark === 2) { x.strokeStyle = x.fillStyle; x.lineWidth = 1; x.strokeRect(0.5, y - 3.5, 7, 7); }
    else x.fillRect(0, y - 4, 8, 8);
    x.fillStyle = mark === 3 ? "rgba(190,238,255,0.95)" : "rgba(200,210,220,0.95)";
    var cx = 17;
    for (i = 0; i < txt.length; i++) { x.fillText(txt[i], cx, y); cx += m.measureText(txt[i]).width + sp; }
    c = { cv: cv, w: cw, h: chh, end: cx, u: u }; this.capCache[key] = c; return c;
  };

  Field.prototype.caption = function (t, S) {
    var loop = ((t % T) + T) % T, txt = "", al = 0, mark = 0, full, k, ctx = this.ctx, c;
    function fade(t0, tin, hold, tout) {
      if (loop < t0 || loop > tout) return 0;
      if (loop < t0 + tin) return sm((loop - t0) / tin);
      if (loop < hold) return 1;
      return 1 - sm((loop - hold) / Math.max(0.05, tout - hold));
    }
    if (loop < 9.6) { txt = "GRID ONLINE"; mark = 1; al = fade(0.5, 0.5, 8.4, 9.6); }
    else if (loop < 23.6) { txt = "GRID DOWN"; mark = 2; al = fade(10.0, 0.45, 22.4, 23.6); }
    else if (loop < 47.2) {
      full = "blackout.network activated";
      k = cl((loop - 24.0) / 1.6, 0, 1);
      txt = full.slice(0, Math.max(1, Math.floor(sm(k) * full.length + 0.0001)));
      if (loop >= 25.6) txt = full;
      mark = 3; al = fade(23.7, 0.4, 45.6, 47.2);
    } else { txt = "GRID RESTORED"; mark = 1; al = fade(47.4, 0.4, 51.0, 52.0); }
    if (RM && this.fixed == null) { txt = "blackout.network activated"; mark = 3; al = 0.86; }
    if (!txt || al <= 0.01) return;
    c = this.cap(txt, mark, S);
    ctx.globalAlpha = al;
    ctx.drawImage(c.cv, 18 * S.dpr, 58 * S.dpr - c.h * S.dpr / 2, c.w * S.dpr, c.h * S.dpr);
    if (mark === 2 && Math.floor(loop * 2.2) % 2 === 0) {
      ctx.fillStyle = "rgba(200,210,220,0.95)";
      ctx.fillRect(18 * S.dpr + c.end * S.dpr, 58 * S.dpr - 5 * S.dpr, 5 * c.u * S.dpr, 9 * c.u * S.dpr);
    }
    ctx.globalAlpha = 1;
  };

  Field.prototype.frame = function (now) {
    if (!this.on) return;
    var self = this;
    this.raf = requestAnimationFrame(function (n) { self.frame(n); });
    if (this.killed()) {
      if (this.S) { this.ctx.fillStyle = "#000000"; this.ctx.fillRect(0, 0, this.S.W, this.S.H); }
      this.stop();
      return;
    }
    if (!this.S || this.dirty) {
      if (!(this.dirty && now - this.dirty < 180)) { this.dirty = 0; this.rebuild(); }
    }
    if (!this.S) return;
    if (this.prev) { var iv = now - this.prev; if (iv < 120) this.iv = this.iv ? this.iv * 0.96 + iv * 0.04 : iv; }
    this.prev = now;
    if (now - this.last < this.minDt) return;
    this.last = now;
    var w0 = performance.now();
    var t = this.fixed != null ? this.fixed : ((now - this.t0) / 1000) % T;
    this.draw(t);
    var dt = performance.now() - w0;
    this.ema = this.ema ? this.ema * 0.92 + dt * 0.08 : dt;
    if (this.minDt < 20 && (this.ema > 11 || this.iv > 25)) { if (++this.slow > 100) { this.minDt = 31; this.slow = 0; } } else this.slow = 0;
  };

  Field.prototype.start = function () {
    if (this.on || this.killed()) return;
    this.on = true; this.last = 0; this.prev = 0;
    if (!this.t0) this.t0 = performance.now();
    var self = this;
    this.raf = requestAnimationFrame(function (n) { self.frame(n); });
  };

  Field.prototype.stop = function () {
    this.on = false;
    if (this.raf) cancelAnimationFrame(this.raf);
    this.raf = 0;
  };

  Field.prototype.still = function (t) {
    if (this.killed()) {
      if (!this.S) this.rebuild();
      this.ctx.fillStyle = "#000000";
      this.ctx.fillRect(0, 0, this.S.W, this.S.H);
      return;
    }
    if (!this.S) this.rebuild();
    this.draw(t != null ? t : (this.fixed != null ? this.fixed : STATIC_T));
  };

  var all = [];
  function inMenu(cv) { return cv.closest("#bn-menu,#h_menu,#w2_menu"); }
  function menuOpen(cv) { var m = inMenu(cv); return m ? m.matches(MENUS) : true; }
  function sync(c) {
    var want = !document.hidden && menuOpen(c.cv) && c.vis !== false && !c.killed();
    if (RM) { if (want) c.still(); return; }
    if (want) c.start(); else c.stop();
  }
  function onPtr(e) {
    var ev = e.touches && e.touches[0] ? e.touches[0] : e, i, c, r, x, y;
    for (i = 0; i < all.length; i++) {
      c = all[i];
      if (!c.on && !(RM && menuOpen(c.cv))) continue;
      r = c.cv.getBoundingClientRect();
      if (!r.width || !r.height) continue;
      x = (ev.clientX - r.left) / r.width * 2 - 1;
      y = (ev.clientY - r.top) / r.height * 2 - 1;
      c.ptrTX = cl(x, -1, 1);
      c.ptrTY = cl(y, -1, 1);
    }
  }
  function init(cv) {
    if (cv.__bnCity) return;
    var c = cv.__bnCity = new Field(cv);
    all.push(c);
    var m = inMenu(cv);
    if (m && window.MutationObserver) new MutationObserver(function () { sync(c); }).observe(m, { attributes: true, attributeFilter: ["class", "hidden"] });
    if (window.ResizeObserver) new ResizeObserver(function () {
      if (!c.S) return;
      if (c.on) c.dirty = performance.now();
      else if (RM) {
        clearTimeout(c.rt);
        c.rt = setTimeout(function () { if (c.stale() && menuOpen(cv)) { c.S = null; c.still(); } }, 250);
      }
    }).observe(cv);
    if (window.IntersectionObserver) new IntersectionObserver(function (es) { c.vis = es[es.length - 1].isIntersecting; sync(c); }).observe(cv);
    sync(c);
  }
  function scan() { var l = document.querySelectorAll("canvas.m5-city"); for (var i = 0; i < l.length; i++) init(l[i]); }
  document.addEventListener("visibilitychange", function () { for (var i = 0; i < all.length; i++) sync(all[i]); });
  document.addEventListener("mousemove", onPtr, { passive: true });
  document.addEventListener("touchmove", onPtr, { passive: true });
  window.__bnCity = {
    all: all,
    scan: scan,
    T: T,
    freeze: function (t) {
      for (var i = 0; i < all.length; i++) { all[i].fixed = t; all[i].stop(); all[i].still(t); }
    }
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", scan); else scan();
})();
