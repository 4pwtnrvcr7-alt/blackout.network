/* Dec 4 2026 (Matt t484u-t489u): the Tools sheet of the /map column, and the hook other features use to add a button to it.
   Standalone (no change to map3.js): every control keeps its id, so map3.js still binds all of them. This file only opens and closes the sheet, keeps it
   clear of the other pop-outs and the story card, and lets other scripts add round buttons.

   window.bnTools.add({ id, label, icon, toggle, pressed, persist, onClick, onChange, before })  ->  the <button> (or null before the page is ready; queued calls run once it is)
     id       unique short name ("stars"); the button gets id "m3_tool_<id>"
     label    text under the button (keep it to about 10 characters: "Stars", "Atmosphere")
     icon     an SVG string, or just the inner markup (paths) of a 24x24 line icon (stroke is applied for you)
     toggle   true: a switch (aria-pressed true/false, lit when on); false/omitted: a plain button
     pressed  initial state for a toggle (default false)
     persist  true: the on/off state is remembered in localStorage ("bn_tool_<id>") and restored; onChange(state, true) runs once at add time so the feature is applied
     onClick  function(event, api)       called on every tap
     onChange function(state, restored)  called when a toggle flips
     before   id of an existing tool ("help") to insert in front of; default is the end of the sheet
   Other calls: bnTools.set(id, state) / bnTools.get(id) / bnTools.remove(id) / bnTools.open() / bnTools.close() / bnTools.list().
   A script loaded before this one can call bnTools.add too: the page defines a queueing stub that this file drains. */
(function () {
  "use strict";
  var W = window, d = document;
  function $(i) { return d.getElementById(i); }
  var sheet, tb, grid, items = {}, queue = (W.bnTools && W.bnTools.q) || [];
  var LS = "bn_tool_";
  function ls(k, v) { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) {} return null; }

  function isOpen() { return !!(sheet && sheet.classList.contains("on")); }
  function place() {
    if (!sheet || !tb) return;
    var r = tb.getBoundingClientRect(), h = sheet.offsetHeight || 200, top0 = 64;
    var want = r.bottom - h, max = innerHeight - h - 12;
    sheet.style.top = Math.round(Math.max(top0 < max ? top0 : 8, Math.min(want, max))) + "px";
  }
  /* the pop-outs of map3.js (filters, key, time, count) are closed through their own buttons, so its state stays consistent */
  function closeOthers() {
    if (W.bnMapSheet) W.bnMapSheet.close();
    ["m3_fbtn", "m3_placeb", "m3_keybtn", "m3_tbtn", "m3_stat"].forEach(function (id) { var b = $(id); if (b && b.getAttribute("aria-expanded") === "true") b.click(); });
    var l = $("m3_lblb"); if (l && l.getAttribute("aria-expanded") === "true") l.click();
  }
  function set(on) {
    on = !!on; if (!sheet || on === isOpen()) return;
    if (on) { closeOthers(); place(); try { if (W.bnRailTip && W.bnRailTip.hide) W.bnRailTip.hide(); } catch (e) {} }
    sheet.classList.toggle("on", on);
    if ("inert" in sheet) sheet.inert = !on;
    tb.setAttribute("aria-expanded", String(on));
    d.body.classList.toggle("m3-toolson", on);
    if (on) { place(); requestAnimationFrame(place); }
  }
  function ready() {
    sheet = $("m3_tools"); tb = $("m3_toolsb"); grid = $("m3_tgrid");
    if (!sheet || !tb || !grid) return false;
    tb.addEventListener("click", function (e) { e.stopPropagation(); set(!isOpen()); });
    /* the buttons that open their own pop-out (count, key) or leave the sheet (hide all, help): the sheet steps aside first */
    ["m3_stat", "m3_keybtn", "m3_hideall", "m3_lblb"].forEach(function (id) { var b = $(id); if (b) b.addEventListener("click", function () { set(false); }, true); });
    ["m3_fbtn", "m3_placeb", "m3_tbtn", "m3_proj", "m3_reset", "m3_north", "m3_followb", "m3_zin", "m3_zout"].forEach(function (id) { var b = $(id); if (b) b.addEventListener("pointerdown", function () { set(false); }, true); });
    d.addEventListener("pointerdown", function (e) { var t = e.target; if (isOpen() && t && t.closest && !t.closest("#m3_tools,#m3_toolsb")) set(false); }, true);
    d.addEventListener("keydown", function (e) { if (e.key === "Escape" && isOpen()) { set(false); try { tb.focus(); } catch (x) {} } });
    W.addEventListener("resize", function () { if (isOpen()) place(); });
    /* the story card and Hide all take the screen: close the sheet */
    try {
      var c = $("m3_card");
      if (c && W.MutationObserver) new MutationObserver(function () { if (!c.hidden) set(false); }).observe(c, { attributes: true, attributeFilter: ["hidden", "class"] });
      new MutationObserver(function () { if (d.documentElement.classList.contains("m3-ui-off")) set(false); }).observe(d.documentElement, { attributes: true, attributeFilter: ["class"] });
    } catch (e) {}
    return true;
  }

  function svgOf(icon) {
    icon = String(icon || "");
    if (/^\s*<svg/i.test(icon)) return icon;
    return '<svg viewBox="0 0 24 24" aria-hidden="true">' + icon + "</svg>";
  }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }

  var api = {
    add: function (o) {
      o = o || {}; var id = String(o.id || "").replace(/[^A-Za-z0-9_-]/g, "");
      if (!id) return null;
      if (!grid) { queue.push(o); return null; }
      if (items[id]) return items[id].btn;
      var cell = d.createElement("div"); cell.className = "m3-cell"; cell.setAttribute("data-tool", id);
      var b = d.createElement("button"); b.type = "button"; b.className = "m3-b m3-cb m3-xtool"; b.id = "m3_tool_" + id;
      b.setAttribute("aria-label", o.label || id); b.title = o.label || id; b.innerHTML = svgOf(o.icon);
      var lab = d.createElement("span"); lab.className = "m3-sl"; lab.textContent = o.label || id;
      cell.appendChild(b); cell.appendChild(lab);
      var ref = o.before && grid.querySelector('[data-tool="' + String(o.before).replace(/[^A-Za-z0-9_-]/g, "") + '"]');
      if (ref) grid.insertBefore(cell, ref); else grid.appendChild(cell);
      var it = { id: id, btn: b, cell: cell, o: o, state: !!o.pressed };
      if (o.toggle) {
        if (o.persist) { var sv = ls(LS + id); if (sv === "1" || sv === "0") it.state = sv === "1"; }
        b.setAttribute("aria-pressed", String(it.state));
      }
      items[id] = it;
      b.addEventListener("click", function (e) {
        if (o.toggle) { it.state = !it.state; b.setAttribute("aria-pressed", String(it.state)); if (o.persist) ls(LS + id, it.state ? "1" : "0");
          try { if (o.onChange) o.onChange(it.state, false); } catch (x) { if (W.console) console.error(x); } }
        try { if (o.onClick) o.onClick(e, api); } catch (x) { if (W.console) console.error(x); }
      });
      if (o.toggle && o.persist) { try { if (o.onChange) o.onChange(it.state, true); } catch (x) { if (W.console) console.error(x); } }
      if (isOpen()) place();
      return b;
    },
    set: function (id, on) { var it = items[id]; if (!it || !it.o.toggle) return false; it.state = !!on; it.btn.setAttribute("aria-pressed", String(it.state)); if (it.o.persist) ls(LS + id, it.state ? "1" : "0"); return true; },
    get: function (id) { var it = items[id]; return it ? it.state : null; },
    remove: function (id) { var it = items[id]; if (!it) return false; if (it.cell.parentNode) it.cell.parentNode.removeChild(it.cell); delete items[id]; if (isOpen()) place(); return true; },
    open: function () { set(true); }, close: function () { set(false); }, isOpen: isOpen,
    list: function () { return Object.keys(items); }
  };

  /* the Day / Night legend that map3.js drops on <body>: it lives in the Key panel, never as a floating bar */
  function homeSun() {
    var k = $("m3_sunkey"), key = $("m3_key");
    if (k && key && k.parentNode !== key) key.appendChild(k);
  }
  function watchSun() {
    homeSun();
    try { if (W.MutationObserver) new MutationObserver(homeSun).observe(d.body, { childList: true }); } catch (e) {}
  }

  /* ---- Dec 4 2026 (Matt t513u): the Map sheet (style, globe / flat, layers, go to) opened by the Map button at the top of the column ---- */
  var MS = { el: null, b: null };
  var STY_LS = "bn_map_style";
  function msOpen() { return !!(MS.el && !MS.el.hidden); }
  function msSet(on) {
    if (!MS.el || !MS.b) return; on = !!on; if (on === msOpen()) return;
    if (on) { set(false); ["m3_fbtn", "m3_placeb", "m3_keybtn", "m3_tbtn", "m3_stat"].forEach(function (id) { var b = $(id); if (b && b.getAttribute("aria-expanded") === "true") b.click(); });
      try { if (W.bnRailTip && W.bnRailTip.hide) W.bnRailTip.hide(); } catch (e) {} }
    MS.el.hidden = !on; MS.el.classList.toggle("on", on); MS.b.setAttribute("aria-expanded", String(on));
    d.body.classList.toggle("m3-mapon", on);
    if (on) { styPaint(); viewPaint(); }
  }
  function curStyle() {
    var g = W.bnGlobe, photo = !!(g && g.photo && g.photo()), th = "dark";
    try { th = (W.__m3x && W.__m3x.theme()) || "dark"; } catch (e) {}
    return photo ? "satellite" : th === "light" ? "light" : "dark";
  }
  function styPaint() { var c = curStyle(); d.querySelectorAll("#m3_style .m3-styb").forEach(function (b) { b.setAttribute("aria-checked", String(b.getAttribute("data-style") === c)); }); }
  function styApply(sty, quiet) {
    var g = W.bnGlobe; if (sty === "satellite" && !(g && g.set)) sty = "dark";
    try { if (g && g.set) g.set("photo", sty === "satellite", true); } catch (e) {}
    try { if (W.__m3x && W.__m3x.theme) W.__m3x.theme(sty === "light" ? "light" : "dark"); } catch (e) {}
    try { localStorage.setItem(STY_LS, sty); } catch (e) {}
    styPaint();
    d.body.classList.toggle("m3-sty-light", sty === "light");
    if (!quiet) toast({ satellite: "Satellite", dark: "Dark", light: "Standard" }[sty] || sty);
  }
  function toast(txt) { var el = $("m3_toast"); if (!el) return; el.innerHTML = '<i class="m3-live poll"></i><span><b>' + esc(txt) + "</b></span><em></em>"; el.hidden = false;
    requestAnimationFrame(function () { el.classList.add("on"); }); clearTimeout(toast.t); toast.t = setTimeout(function () { el.classList.remove("on"); setTimeout(function () { el.hidden = true; }, 400); }, 2200); }
  function viewPaint() { var flat = d.body.classList.contains("m3-flat"); d.querySelectorAll("#m3_view button[data-view]").forEach(function (b) { b.setAttribute("aria-pressed", String((b.getAttribute("data-view") === "flat") === flat)); }); }
  function mapSheet() {
    MS.el = $("m3_mapsheet"); MS.b = $("m3_mapb"); if (!MS.el || !MS.b) return;
    MS.b.addEventListener("click", function (e) { e.stopPropagation(); msSet(!msOpen()); });
    var x = $("m3_mapx"); if (x) x.addEventListener("click", function () { msSet(false); try { MS.b.focus(); } catch (e) {} });
    $("m3_style").addEventListener("click", function (e) { var b = e.target.closest(".m3-styb"); if (b) styApply(b.getAttribute("data-style")); });
    $("m3_view").addEventListener("click", function (e) { var b = e.target.closest("button[data-view]"); if (!b) return;
      var wantFlat = b.getAttribute("data-view") === "flat", p = $("m3_proj");
      if (p && wantFlat !== d.body.classList.contains("m3-flat")) p.click(); viewPaint(); });
    ["m3_fbtn", "m3_placeb", "m3_tbtn", "m3_keybtn", "m3_stat", "m3_toolsb"].forEach(function (id) { var b = $(id); if (b) b.addEventListener("pointerdown", function () { msSet(false); }, true); });
    d.addEventListener("pointerdown", function (e) { var t = e.target; if (msOpen() && t && t.closest && !t.closest("#m3_mapsheet,#m3_mapb")) msSet(false); }, true);
    d.addEventListener("keydown", function (e) { if (e.key === "Escape" && msOpen()) { msSet(false); try { MS.b.focus(); } catch (x) {} } });
    try { var c = $("m3_card"); if (c && W.MutationObserver) new MutationObserver(function () { if (!c.hidden && innerWidth < 700) msSet(false); }).observe(c, { attributes: true, attributeFilter: ["hidden"] }); } catch (e) {}
    /* filters and help close from their own X */
    var fx = $("m3_fx"); if (fx) fx.addEventListener("click", function () { var f = $("m3_fbtn"); if (f && f.getAttribute("aria-expanded") === "true") f.click(); });
    W.bnMapSheet = { open: function () { msSet(true); }, close: function () { msSet(false); }, isOpen: msOpen, style: curStyle, setStyle: function (s) { styApply(s, true); } };
    /* restore the saved style once the map (and the photoreal globe, when it is on) are up */
    (function wait(n) {
      var ok = W.__m3x && W.__m3x.theme && (W.bnGlobe ? (W.bnGlobe.ready && W.bnGlobe.ready()) : true);
      if (!W.bnGlobe && n < 150 && !/[?&]g3=0/.test(location.search)) ok = false;      /* globe3.js loads after this file: give it 15 s to appear */
      if (!ok && n < 600) { setTimeout(function () { wait(n + 1); }, 100); return; }
      var sv = null; try { sv = localStorage.getItem(STY_LS); } catch (e) {}
      if (!W.bnGlobe) { var sat = d.querySelector('#m3_style [data-style="satellite"]'); if (sat) sat.hidden = true; }
      if (sv === "satellite" || sv === "dark" || sv === "light") styApply(sv, true); else styPaint();
      viewPaint();
      try { new MutationObserver(viewPaint).observe(d.body, { attributes: true, attributeFilter: ["class"] }); } catch (e) {}
    })(0);
  }


  /* Menu help tips live in a single #m3_bltip on the body (position:fixed, z-index 80) so the
     column's overflow:hidden cannot clip them. Desktop: hover. Touch: tap shows the tip without
     eating the button action, then it hides after a couple of seconds. Flips to stay in view. */
  function railTips() {
    var tip = $("m3_bltip");
    if (!tip) {
      tip = d.createElement("div");
      tip.id = "m3_bltip";
      tip.className = "m3-bltip";
      tip.setAttribute("role", "tooltip");
      tip.hidden = true;
      (d.body || d.documentElement).appendChild(tip);
    }
    var cur = null, hideT = 0, savedTitle = "";
    function isRailBtn(el) {
      return el && el.closest && el.closest("#m3_col button, button#m3_toolsb");
    }
    function textOf(b) {
      var bl = b.querySelector(".m3-bl");
      if (bl) { var t = (bl.textContent || "").replace(/\s+/g, " ").trim(); if (t) return t; }
      var title = (b.getAttribute("data-tip") || b.getAttribute("title") || "").trim();
      if (title) return title;
      var a = (b.getAttribute("aria-label") || "").trim();
      if (!a) return "";
      return (a.split(".")[0] || a).trim();
    }
    function hide() {
      clearTimeout(hideT);
      if (cur && savedTitle && !cur.getAttribute("title")) cur.setAttribute("title", savedTitle);
      if (cur) cur.removeAttribute("aria-describedby");
      tip.hidden = true; tip.textContent = ""; cur = null; savedTitle = "";
    }
    function place(b) {
      var txt = textOf(b); if (!txt) { hide(); return; }
      if (cur && cur !== b) {
        if (savedTitle && !cur.getAttribute("title")) cur.setAttribute("title", savedTitle);
        cur.removeAttribute("aria-describedby");
      }
      savedTitle = b.getAttribute("title") || "";
      if (savedTitle) b.removeAttribute("title");
      tip.textContent = txt; tip.hidden = false;
      tip.style.left = "0px"; tip.style.top = "0px";
      var r = b.getBoundingClientRect(), tw = tip.offsetWidth, th = tip.offsetHeight, pad = 8, gap = 10;
      var left = r.left - tw - gap, top = r.top + r.height / 2 - th / 2;
      if (left < pad) left = r.right + gap;
      if (left + tw > innerWidth - pad) left = Math.max(pad, innerWidth - tw - pad);
      if (top < pad) top = pad;
      if (top + th > innerHeight - pad) top = Math.max(pad, innerHeight - th - pad);
      tip.style.left = Math.round(left) + "px";
      tip.style.top = Math.round(top) + "px";
      b.setAttribute("aria-describedby", "m3_bltip");
      cur = b;
    }
    d.addEventListener("pointerover", function (e) {
      var b = e.target && e.target.closest && isRailBtn(e.target.closest("button"));
      if (!b || e.pointerType === "touch") return;
      clearTimeout(hideT); place(b);
    }, true);
    d.addEventListener("pointerout", function (e) {
      var b = e.target && e.target.closest && isRailBtn(e.target.closest("button"));
      if (!b || e.pointerType === "touch") return;
      if (e.relatedTarget && (b === e.relatedTarget || b.contains(e.relatedTarget))) return;
      hideT = setTimeout(hide, 80);
    }, true);
    d.addEventListener("pointerdown", function (e) {
      var b = e.target && e.target.closest && isRailBtn(e.target.closest("button"));
      if (!b) { if (cur) hide(); return; }
      if (e.pointerType === "touch" || e.pointerType === "pen") {
        clearTimeout(hideT); place(b);
        hideT = setTimeout(hide, 2200);
      }
    }, true);
    d.addEventListener("focusin", function (e) {
      var b = e.target && isRailBtn(e.target.closest && e.target.closest("button"));
      if (b) { clearTimeout(hideT); place(b); }
    });
    d.addEventListener("focusout", function (e) {
      var b = e.target && isRailBtn(e.target.closest && e.target.closest("button"));
      if (!b) return;
      if (e.relatedTarget && b.contains(e.relatedTarget)) return;
      hideT = setTimeout(hide, 80);
    });
    d.addEventListener("scroll", function () { if (cur) hide(); }, true);
    W.addEventListener("resize", function () { if (cur) hide(); });
    W.bnRailTip = { show: place, hide: hide, el: tip };
  }

  function boot() {
    if (!ready()) { setTimeout(boot, 60); return; }
    watchSun();
    try { mapSheet(); } catch (e) { if (W.console) console.error(e); }
    try { railTips(); } catch (e) { if (W.console) console.error(e); }
    var q = queue.slice(); queue.length = 0; W.bnTools = api;
    q.forEach(function (o) { api.add(o); });
  }
  W.bnTools = (function () { var s = W.bnTools; W.bnTools = s; return s; })() || { q: queue, add: function (o) { queue.push(o); return null; } };
  boot();
})();
