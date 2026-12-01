/* BLACKOUT.NETWORK menu background: a true 3D perspective field of
   propagating luminous radio waves radiating into the distance.
   Original, code-rendered canvas (no images, no libraries). Lazy-loaded
   by menu5.py the first time a menu opens.
   Projection: real (x, y, z) camera space, focal length, depth sorting
   and atmospheric distance fog. Slow orbital camera drift plus soft
   pointer parallax. Pauses requestAnimationFrame when the menu is closed
   or the tab is hidden; prefers-reduced-motion draws one static frame.
   DPR <= 2 and a pixel budget. Soft kill switch: window.BN_MENU_3D_OFF=true.
   The canvas is pointer-events:none and sits behind the menu links. */
(function () {
  "use strict";
  if (window.__bnCity) return;
  var T = 24, STATIC_T = 7.4, RM = false, COARSE = false;
  try { RM = matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) {}
  try { COARSE = matchMedia("(pointer: coarse)").matches; } catch (e) {}
  var MENUS = "#bn-menu.bn-open,#h_menu.open,#w2_menu:not([hidden])";
  var TAU = 6.283185307179586, PI = 3.141592653589793;

  function sm(x) { x = x < 0 ? 0 : x > 1 ? 1 : x; return x * x * (3 - 2 * x); }
  function cl(x, a, b) { return x < a ? a : x > b ? b : x; }
  function lerp(a, b, t) { return a + (b - a) * t; }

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
    this.raf = 0;
    this.on = false;
    this.last = 0;
    this.minDt = 14.5;
    this.ema = 0;
    this.iv = 0;
    this.slow = 0;
    this.prev = 0;
    this.t0 = 0;
    this.fixed = null;
    this.dirty = 0;
    this.vis = true;
    this.ptrX = 0;
    this.ptrY = 0;
    this.ptrTX = 0;
    this.ptrTY = 0;
    this.capCache = {};
    this.halo = bakeHalo();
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
    var S = {
      W: W, H: H, cssW: cssW, cssH: cssH, dpr: dpr, u: u,
      cx: W * 0.45, cy: H * 0.42,
      focal: Math.min(W, H) * 1.12,
      near: 1.1, far: 70,
      txs: makeTxs(),
      arcs: makeArcs(),
      ribbons: makeRibbons(),
      pulses: makePulses(),
      lite: COARSE || cssW < 700
    };
    this.bakeScrims(S);
    this.S = S;
    this.capCache = {};
    return S;
  };

  function makeTxs() {
    // Origins sit on the ground plane, biased left so the right-hand nav stays quiet.
    return [
      { x: -3.8, y: 0, z: 8.6, h: 1.75, p: 5.8, ph: 0.00, n: 7, rmax: 21, kind: 0, pow: 1.00 },
      { x:  6.0, y: 0, z: 16.6, h: 1.40, p: 7.0, ph: 1.85, n: 6, rmax: 19, kind: 1, pow: 0.70 },
      { x: -10.4, y: 0, z: 24.2, h: 1.55, p: 7.8, ph: 3.20, n: 6, rmax: 23, kind: 0, pow: 0.55 },
      { x:  2.4, y: 0, z: 33.0, h: 1.30, p: 8.8, ph: 4.55, n: 5, rmax: 25, kind: 1, pow: 0.40 }
    ];
  }

  function makeArcs() {
    return [
      { ax: -3.8, az: 8.6,  bx:  9.0, bz: 32.0, h: 6.4, p: 7.6, ph: 0.4, kind: 0 },
      { ax: -3.8, az: 8.6,  bx: -16.0, bz: 38.0, h: 7.2, p: 8.8, ph: 2.1, kind: 1 },
      { ax:  6.0, az: 16.6, bx: -8.0, bz: 42.0, h: 5.6, p: 9.6, ph: 3.8, kind: 0 },
      { ax: -10.4, az: 24.2, bx: 11.0, bz: 46.0, h: 7.4, p: 10.8, ph: 1.2, kind: 1 }
    ];
  }

  function makeRibbons() {
    var out = [], i, txs = makeTxs(), tx, k, angs;
    for (i = 0; i < txs.length; i++) {
      tx = txs[i];
      angs = [ -0.28 + i * 0.06, 0.62 + i * 0.09 ];
      if (COARSE || i > 2) angs = angs.slice(0, 1);
      for (k = 0; k < angs.length; k++) {
        out.push({
          x: tx.x, z: tx.z, ang: angs[k],
          amp: (0.32 + 0.08 * k) * tx.pow,
          lam: 4.4 + k * 0.5,
          spd: 0.72 + k * 0.07,
          ph: i * 0.8 + k * 1.2,
          len: 13 + i * 1.4,
          kind: (k + i) % 2,
          pow: tx.pow * (0.8 - k * 0.1)
        });
      }
    }
    return out;
  }

  function makePulses() {
    var out = [], i, txs = makeTxs();
    for (i = 0; i < txs.length; i++) {
      out.push({ x: txs[i].x, z: txs[i].z, ang: -0.28 + i * 0.22, p: 6.0 + i * 0.55, ph: i * 1.1, len: 16 + i, kind: txs[i].kind, pow: txs[i].pow });
      if (!COARSE) out.push({ x: txs[i].x, z: txs[i].z, ang: 0.72 + i * 0.33, p: 7.4 + i * 0.5, ph: i * 0.8 + 2.2, len: 18 + i, kind: 1 - txs[i].kind, pow: txs[i].pow * 0.7 });
    }
    return out;
  }

  Field.prototype.bakeScrims = function (S) {
    var ctx = this.ctx, W = S.W, H = S.H, f, a, b, c;
    var sky = ctx.createLinearGradient(0, 0, 0, H);
    sky.addColorStop(0, "#000000");
    sky.addColorStop(0.36, "#000000");
    sky.addColorStop(0.50, "#030508");
    sky.addColorStop(1, "#000000");
    S.skyG = sky;
    var haz = ctx.createRadialGradient(S.cx, H * 0.42, 0, S.cx, H * 0.42, Math.max(W, H) * 0.58);
    haz.addColorStop(0, "rgba(255,184,92,0.13)");
    haz.addColorStop(0.38, "rgba(126,200,216,0.055)");
    haz.addColorStop(1, "rgba(0,0,0,0)");
    S.hazG = haz;
    var right = ctx.createLinearGradient(W * 0.40, 0, W, 0);
    right.addColorStop(0, "rgba(0,0,0,0)");
    right.addColorStop(0.50, "rgba(0,0,0,0.34)");
    right.addColorStop(1, "rgba(0,0,0,0.78)");
    S.rightG = right;
    var bot = ctx.createLinearGradient(0, H * 0.50, 0, H);
    bot.addColorStop(0, "rgba(0,0,0,0)");
    bot.addColorStop(0.50, "rgba(0,0,0,0.26)");
    bot.addColorStop(1, "rgba(0,0,0,0.66)");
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
    var yaw = 0.042 * Math.sin(t * 0.11) + 0.024 * Math.sin(t * 0.037) + px * 0.09;
    var pitch = -0.33 + 0.024 * Math.sin(t * 0.09 + 0.4) + py * 0.05;
    var x = 0.48 * Math.sin(t * 0.048) + px * 1.05;
    var y = 6.7 + 0.20 * Math.sin(t * 0.08);
    var z = -3.55 + 0.34 * Math.sin(t * 0.065);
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

  Field.prototype.draw = function (t) {
    var S = this.S, ctx = this.ctx, W = S.W, H = S.H, cam;
    if (this.killed()) { ctx.fillStyle = "#000000"; ctx.fillRect(0, 0, W, H); return; }
    if (!RM) {
      this.ptrX += (this.ptrTX - this.ptrX) * 0.045;
      this.ptrY += (this.ptrTY - this.ptrY) * 0.045;
    }
    cam = this.cam(t, S);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
    ctx.fillStyle = S.skyG; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = S.hazG; ctx.fillRect(0, 0, W, H);
    this.drawHorizon(ctx, S, cam);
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

  Field.prototype.drawHorizon = function (ctx, S, cam) {
    var a = { x: 0, y: 0, z: 0, s: 0 }, b = { x: 0, y: 0, z: 0, s: 0 };
    if (!project(-90, 0, 64, cam, a) || !project(90, 0, 64, cam, b)) return;
    var y = (a.y + b.y) * 0.5, H = S.H, W = S.W;
    var g = ctx.createLinearGradient(0, y - H * 0.10, 0, y + H * 0.18);
    g.addColorStop(0, "rgba(126,200,216,0)");
    g.addColorStop(0.46, "rgba(126,200,216,0.055)");
    g.addColorStop(0.54, "rgba(255,184,92,0.09)");
    g.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = g;
    ctx.fillRect(0, y - H * 0.10, W, H * 0.28);
    ctx.strokeStyle = "rgba(200,212,224,0.08)";
    ctx.lineWidth = Math.max(1, S.dpr * 0.55);
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke();
  };

  Field.prototype.strokeWorldCircle = function (ctx, cam, cx, cy, cz, radius, segs, color, width, wob, phase) {
    var i, ang, prev = 0, cur = { x: 0, y: 0, z: 0, s: 0 }, any = 0, y, buf = this._cbuf || (this._cbuf = []);
    ctx.beginPath();
    for (i = 0; i <= segs; i++) {
      ang = (i / segs) * TAU;
      cur = buf[i] || (buf[i] = { x: 0, y: 0, z: 0, s: 0 });
      y = cy + (wob ? wob * Math.sin(ang * 2 + phase) : 0);
      if (!project(cx + Math.cos(ang) * radius, y, cz + Math.sin(ang) * radius, cam, cur)) { prev = 0; continue; }
      if (!prev) ctx.moveTo(cur.x, cur.y);
      else ctx.lineTo(cur.x, cur.y);
      prev = 1; any = 1;
    }
    if (!any) return false;
    ctx.strokeStyle = color;
    ctx.lineWidth = Math.max(0.5, width);
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    ctx.stroke();
    return true;
  };

  Field.prototype.drawRings = function (ctx, S, cam, t) {
    var txs = S.txs, i, k, tx, age, r, lift, fg, w, segs, crest, bloom, wave, n = 0;
    var items = this._rings || (this._rings = []);
    for (i = 0; i < txs.length; i++) {
      tx = txs[i];
      for (k = 0; k < tx.n; k++) {
        age = (t / tx.p + tx.ph / TAU + k / tx.n) % 1;
        r = 0.7 + age * tx.rmax;
        if (r > tx.rmax * 0.97) continue;
        lift = tx.h * 0.16 * Math.sin(age * PI);
        items[n++] = { tx: tx, r: r, age: age, lift: lift, z: tx.z, kind: tx.kind, pow: tx.pow, ph: t * 0.35 + k };
      }
    }
    items.length = n;
    items.sort(function (A, B) { return (B.z + B.r * 0.22) - (A.z + A.r * 0.22); });
    ctx.globalCompositeOperation = "lighter";
    for (i = 0; i < n; i++) {
      wave = items[i];
      tx = wave.tx;
      fg = fog(tx.z + wave.r * 0.38, cam) * (1 - sm((wave.age - 0.74) / 0.26)) * sm(wave.age / 0.10) * wave.pow;
      if (fg < 0.016) continue;
      segs = S.lite ? (wave.r > 14 ? 32 : 40) : (wave.r > 16 ? 40 : 52);
      if (wave.kind === 0) {
        bloom = "rgba(255,138,31," + (0.10 * fg).toFixed(3) + ")";
        crest = "rgba(255,184,92," + (0.70 * fg).toFixed(3) + ")";
      } else {
        bloom = "rgba(126,200,216," + (0.08 * fg).toFixed(3) + ")";
        crest = "rgba(200,220,230," + (0.58 * fg).toFixed(3) + ")";
      }
      w = (2.2 + 2.6 * (1 - wave.age)) * S.dpr * (0.55 + 0.7 * fg);
      this.strokeWorldCircle(ctx, cam, tx.x, wave.lift, tx.z, wave.r, segs, bloom, w * 2.1, 0.18, wave.ph);
      this.strokeWorldCircle(ctx, cam, tx.x, wave.lift, tx.z, wave.r, segs, crest, Math.max(0.7, w * 0.48), 0.18, wave.ph);
    }
    ctx.globalCompositeOperation = "source-over";
  };

  Field.prototype.drawRibbons = function (ctx, S, cam, t) {
    var ribs = S.ribbons, i, j, rb, steps, u, dist, x, y, z, amp, ph, p = { x: 0, y: 0, z: 0, s: 0 }, prev, fg, col, w, midZ, cnt;
    steps = S.lite ? 26 : 36;
    ctx.globalCompositeOperation = "lighter";
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    for (i = 0; i < ribs.length; i++) {
      rb = ribs[i];
      prev = 0; midZ = 0; cnt = 0;
      ctx.beginPath();
      for (j = 0; j <= steps; j++) {
        u = j / steps;
        dist = 1.2 + u * rb.len;
        ph = rb.ph + t * rb.spd - dist / rb.lam * TAU;
        amp = rb.amp * Math.sin(ph) * sm(u / 0.14) * (1 - sm((u - 0.74) / 0.26));
        x = rb.x + Math.sin(rb.ang) * dist;
        z = rb.z + Math.cos(rb.ang) * dist;
        y = 0.20 + amp;
        if (!project(x, y, z, cam, p)) { prev = 0; continue; }
        if (!prev) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y);
        prev = 1; midZ += p.z; cnt++;
      }
      if (!cnt) continue;
      fg = fog(midZ / cnt, cam) * rb.pow;
      if (fg < 0.025) continue;
      w = Math.max(0.6, S.dpr * 1.05 * fg);
      col = rb.kind === 0 ? "rgba(255,184,92," + (0.38 * fg).toFixed(3) + ")" : "rgba(160,214,224," + (0.32 * fg).toFixed(3) + ")";
      ctx.strokeStyle = col;
      ctx.lineWidth = w * 1.8;
      ctx.globalAlpha = 0.7;
      ctx.stroke();
      ctx.lineWidth = Math.max(0.5, w * 0.55);
      ctx.globalAlpha = 1;
      ctx.strokeStyle = rb.kind === 0 ? "rgba(255,230,200," + (0.36 * fg).toFixed(3) + ")" : "rgba(230,244,248," + (0.30 * fg).toFixed(3) + ")";
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
  };

  Field.prototype.blitGlow = function (ctx, x, y, r, tint, alpha) {
    if (alpha <= 0.01 || r < 0.5) return;
    ctx.globalAlpha = alpha;
    ctx.fillStyle = tint;
    var prev = ctx.globalCompositeOperation;
    ctx.drawImage(this.halo, x - r, y - r, r * 2, r * 2);
    ctx.globalAlpha = 1;
  };

  Field.prototype.drawArcs = function (ctx, S, cam, t) {
    var arcs = S.arcs, i, j, ar, u, x, y, z, p = { x: 0, y: 0, z: 0, s: 0 }, prev, fg, steps, midZ, cnt, pr;
    steps = S.lite ? 22 : 30;
    ctx.globalCompositeOperation = "lighter";
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    for (i = 0; i < arcs.length; i++) {
      ar = arcs[i];
      prev = 0; midZ = 0; cnt = 0;
      ctx.beginPath();
      for (j = 0; j <= steps; j++) {
        u = j / steps;
        x = lerp(ar.ax, ar.bx, u);
        z = lerp(ar.az, ar.bz, u);
        y = 4 * u * (1 - u) * ar.h;
        if (!project(x, y, z, cam, p)) { prev = 0; continue; }
        if (!prev) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y);
        prev = 1; midZ += p.z; cnt++;
      }
      if (!cnt) continue;
      fg = fog(midZ / cnt, cam) * 0.80;
      if (fg < 0.02) continue;
      ctx.strokeStyle = ar.kind === 0 ? "rgba(255,138,31," + (0.15 * fg).toFixed(3) + ")" : "rgba(126,200,216," + (0.13 * fg).toFixed(3) + ")";
      ctx.lineWidth = Math.max(0.6, S.dpr * 1.15 * fg);
      ctx.stroke();
      u = sm((t / ar.p + ar.ph / TAU) % 1);
      x = lerp(ar.ax, ar.bx, u);
      z = lerp(ar.az, ar.bz, u);
      y = 4 * u * (1 - u) * ar.h;
      if (project(x, y, z, cam, p)) {
        pr = cl(p.s * 0.10, 2.0 * S.dpr, 9 * S.dpr);
        ctx.globalAlpha = 0.85 * fg;
        if (ar.kind === 0) ctx.fillStyle = "#ffb85c"; else ctx.fillStyle = "#c8e6ee";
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
      dist = 1.3 + sm(u) * pu.len;
      x = pu.x + Math.sin(pu.ang) * dist;
      z = pu.z + Math.cos(pu.ang) * dist;
      y = 0.30 + 0.45 * Math.sin(u * PI);
      if (!project(x, y, z, cam, p)) continue;
      fg = fog(p.z, cam) * pu.pow * (1 - sm((u - 0.82) / 0.18)) * sm(u / 0.08);
      if (fg < 0.02) continue;
      pr = cl(p.s * 0.11, 1.8 * S.dpr, 8 * S.dpr);
      ctx.globalAlpha = 0.80 * fg;
      ctx.drawImage(this.halo, p.x - pr * 3.2, p.y - pr * 3.2, pr * 6.4, pr * 6.4);
    }
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
  };


  Field.prototype.drawOrigins = function (ctx, S, cam, t) {
    var txs = S.txs, i, tx, a = { x: 0, y: 0, z: 0, s: 0 }, fg, pulse, pr;
    ctx.globalCompositeOperation = "lighter";
    for (i = 0; i < txs.length; i++) {
      tx = txs[i];
      if (!project(tx.x, 0.02, tx.z, cam, a)) continue;
      fg = fog(a.z, cam) * tx.pow;
      if (fg < 0.03) continue;
      pulse = 0.82 + 0.18 * Math.sin(t * (TAU / tx.p) + tx.ph);
      pr = cl(a.s * 0.55, 10 * S.dpr, 46 * S.dpr) * (0.85 + 0.15 * pulse);
      ctx.globalAlpha = 0.42 * fg * pulse;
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
      pulse = 0.78 + 0.22 * Math.sin(t * (TAU / tx.p) + tx.ph);
      lw = cl(0.018 * b.s, 0.7 * S.dpr, 2.0 * S.dpr);
      ctx.strokeStyle = tx.kind === 0 ? "rgba(255,184,92," + (0.55 * fg * pulse).toFixed(3) + ")" : "rgba(200,220,230," + (0.50 * fg * pulse).toFixed(3) + ")";
      ctx.lineWidth = lw;
      ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
      pr = cl(0.09 * b.s, 2.4 * S.dpr, 10 * S.dpr) * pulse;
      ctx.globalAlpha = 0.85 * fg * pulse;
      ctx.drawImage(this.halo, b.x - pr * 2.6, b.y - pr * 2.6, pr * 5.2, pr * 5.2);
      ctx.globalAlpha = 1;
      ctx.fillStyle = tx.kind === 0 ? "rgba(255,230,200," + (0.9 * fg * pulse).toFixed(3) + ")" : "rgba(240,248,252," + (0.9 * fg * pulse).toFixed(3) + ")";
      ctx.beginPath(); ctx.arc(b.x, b.y, Math.max(0.8, lw * 0.7), 0, TAU); ctx.fill();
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

  Field.prototype.cap = function (txt, S) {
    var key = txt, c = this.capCache[key]; if (c) return c;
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
    x.fillStyle = "rgba(140,226,255,0.95)";
    x.fillRect(0, y - 4, 8, 8);
    x.fillStyle = "rgba(190,238,255,0.95)";
    var cx = 17;
    for (i = 0; i < txt.length; i++) { x.fillText(txt[i], cx, y); cx += m.measureText(txt[i]).width + sp; }
    c = { cv: cv, w: cw, h: chh }; this.capCache[key] = c; return c;
  };

  Field.prototype.caption = function (t, S) {
    var full = "blackout.network activated", txt, al, ctx = this.ctx, c, loop = t % T;
    var start = 1.15, type = 1.35, hold = 20.2;
    if (this.fixed != null || RM) { txt = full; al = 0.84; }
    else if (loop < start) return;
    else {
      var k = cl((loop - start) / type, 0, 1);
      txt = full.slice(0, Math.max(1, Math.floor(sm(k) * full.length + 0.0001)));
      if (loop >= start + type) txt = full;
      al = sm(cl((loop - start) / 0.35, 0, 1));
      if (loop > hold) al *= 1 - sm(cl((loop - hold) / (T - hold), 0, 1));
      else if (loop >= start + type) al = 0.62 + 0.12 * Math.sin(t * 1.05);
    }
    if (!txt || al <= 0.01) return;
    c = this.cap(txt, S);
    ctx.globalAlpha = al;
    ctx.drawImage(c.cv, 18 * S.dpr, 58 * S.dpr - c.h * S.dpr / 2, c.w * S.dpr, c.h * S.dpr);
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
    this.on = true;
    this.last = 0;
    this.prev = 0;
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
