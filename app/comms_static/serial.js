/* BLACKOUT.NETWORK Comms Lab v1.0: USB serial link (newline-delimited JSON at 115200). */
(function () {
  "use strict";
  function BNLink(port) {
    this.port = port; this.reader = null; this.writer = null; this.open = false;
    this.listeners = []; this.buf = ""; this._loop = null;
  }
  BNLink.prototype.on = function (fn) { this.listeners.push(fn); return this; };
  BNLink.prototype.start = async function () {
    if (!this.port.readable) await this.port.open({ baudRate: 115200, bufferSize: 4096 });
    this.open = true;
    this.writer = this.port.writable.getWriter();
    var self = this, dec = new TextDecoder();
    this._loop = (async function () {
      while (self.open && self.port.readable) {
        self.reader = self.port.readable.getReader();
        try {
          for (;;) {
            var r = await self.reader.read();
            if (r.done) break;
            self.buf += dec.decode(r.value, { stream: true });
            var i;
            while ((i = self.buf.indexOf("\n")) >= 0) {
              var line = self.buf.slice(0, i).trim(); self.buf = self.buf.slice(i + 1);
              if (line.charAt(0) !== "{") continue;
              var msg; try { msg = JSON.parse(line); } catch (e) { continue; }
              self.listeners.forEach(function (fn) { try { fn(msg); } catch (e) { console.warn(e); } });
            }
            if (self.buf.length > 8192) self.buf = "";
          }
        } catch (e) { /* device unplugged or reset */ }
        finally { try { self.reader.releaseLock(); } catch (e) {} self.reader = null; }
        if (!self.open) break;
        await new Promise(function (res) { setTimeout(res, 50); });
      }
    })();
    return this;
  };
  BNLink.prototype.send = async function (obj) {
    if (!this.writer) throw new Error("not open");
    await this.writer.write(new TextEncoder().encode(JSON.stringify(obj) + "\n"));
  };
  BNLink.prototype.waitFor = function (pred, ms) {
    var self = this;
    return new Promise(function (resolve) {
      var done = false;
      var fn = function (m) { if (!done && pred(m)) { done = true; resolve(m); } };
      self.listeners.push(fn);
      setTimeout(function () {
        if (!done) { done = true; resolve(null); }
        self.listeners = self.listeners.filter(function (f) { return f !== fn; });
      }, ms);
    });
  };
  /* Ask for the ready packet a few times: some boards reset when the port opens and need ~1.5 s to boot. */
  BNLink.prototype.probe = async function (totalMs) {
    var deadline = Date.now() + (totalMs || 2400), self = this;
    var got = this.waitFor(function (m) { return m && m.evt === "ready" && m.brand === "BLACKOUT.NETWORK"; }, totalMs || 2400);
    (async function () {
      while (Date.now() < deadline) {
        try { await self.send({ cmd: "ping" }); } catch (e) { return; }
        await new Promise(function (r) { setTimeout(r, 800); });
      }
    })();
    return got;
  };
  BNLink.prototype.close = async function () {
    this.open = false;
    try { if (this.reader) await this.reader.cancel(); } catch (e) {}
    try { if (this._loop) await this._loop; } catch (e) {}
    try { if (this.writer) { this.writer.releaseLock(); } } catch (e) {}
    this.writer = null;
    try { await this.port.close(); } catch (e) {}
  };
  window.BNLink = BNLink;
  window.BNSerialOK = !!(navigator.serial && navigator.serial.requestPort);
})();
