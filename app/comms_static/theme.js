/* Comms color themes: Obsidian (default), Midnight, Amber, Emerald, Crimson. Saved in localStorage as bn_comms_theme. */
(function () {
  "use strict";
  var KEY = "bn_comms_theme", OK = ["obsidian", "midnight", "amber", "emerald", "crimson"];
  var root = document.documentElement, btn = document.getElementById("cl_theme"), pop = document.getElementById("cl_themep");
  if (!btn || !pop) return;
  function cur() { var t = root.getAttribute("data-comms-theme"); return OK.indexOf(t) < 0 ? "obsidian" : t; }
  function mark() {
    var t = cur(), os = pop.querySelectorAll(".cl-topt");
    for (var i = 0; i < os.length; i++) os[i].setAttribute("aria-checked", os[i].getAttribute("data-t") === t ? "true" : "false");
  }
  function apply(t) {
    if (OK.indexOf(t) < 0) return;
    root.setAttribute("data-comms-theme", t);
    try { localStorage.setItem(KEY, t); } catch (e) {}
    mark();
  }
  function shut() { pop.hidden = true; btn.setAttribute("aria-expanded", "false"); }
  function open() { mark(); pop.hidden = false; btn.setAttribute("aria-expanded", "true"); }
  btn.addEventListener("click", function (e) { e.stopPropagation(); if (pop.hidden) open(); else shut(); });
  pop.addEventListener("click", function (e) {
    var b = e.target.closest ? e.target.closest(".cl-topt") : null;
    if (b) { apply(b.getAttribute("data-t")); }
  });
  document.addEventListener("click", function (e) { if (!pop.hidden && !pop.contains(e.target) && e.target !== btn) shut(); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !pop.hidden) { shut(); btn.focus(); } });
  mark();
})();
