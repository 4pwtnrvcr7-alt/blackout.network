# -*- coding: utf-8 -*-
"""/wire and Heat Map crash-and-reload every 20-30 min on iPhone/iPad (Matt t333u, Dec 2 2026).

Root cause: the hub scan bar was eased in JS. Every animation frame (~55/s, forever, because a poll lands every 0.8-1.2 s) it rewrote
--p and the % label. Each write restarted the clip-path transition on three layers and replaced a text node, which woke every
document-wide MutationObserver (link guard x2, growth, report, icons): ~120 timers and ~80 frames per second for the life of the tab.
The map also re-sent three GeoJSON sources on every live read even when nothing changed (MapLibre re-tiles them and rebuilds GPU
buffers each time). These tests keep the per-frame loop, the observer wake-ups and the redundant setData from coming back."""
import json, os, re, shutil, subprocess, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def rd(*p):
    with open(os.path.join(APP, *p), encoding="utf-8") as f: return f.read()

WIRE_JS, WIRE_CSS = rd("wire_timeline_static", "app.js"), rd("wire_timeline_static", "app.css")
MAP_JS, MAP_CSS = rd("signal_map_static", "map3.js"), rd("signal_map_static", "map3.css")

class ScanBarNoFrameLoop(unittest.TestCase):
    def test_no_per_frame_easing_loop(self):
        for js in (WIRE_JS, MAP_JS):
            self.assertNotRegex(js, r"requestAnimationFrame\(\s*hbAnim\s*\)")
            self.assertNotIn("hbRAF", js)
            self.assertIn("function hbAnim", js)   # kept as the one-shot setter

    def test_values_written_only_when_they_change(self):
        self.assertIn("if(pv!==hbPW){hbPW=pv;el.style.setProperty(\"--p\",pv)}", WIRE_JS)
        self.assertIn("if(pc!==hbPcW){hbPcW=pc;", WIRE_JS)
        self.assertIn('if (pv !== hbPW) { hbPW = pv; el.style.setProperty("--p", pv); }', MAP_JS)
        self.assertIn("if (pc !== hbPcW) { hbPcW = pc;", MAP_JS)

    def test_live_pulse_ring_not_clipped_by_label_overflow(self):
        # Matt t354u / t365u: overflow:hidden on the 11px-tall label cropped the 6px box-shadow pulse into a D.
        # 8px padding on left/top/bottom clears the ring; matching negative margin keeps the 40px bar and ellipsis unmoved.
        # Same inset is required on /map #m3_hb .m3-hb-t (the /wire-only fix left the map ping clipped).
        for css, sel in ((WIRE_CSS, r"#tl_hb \.tl-hb-t\{([^}]*)\}"), (MAP_CSS, r"#m3_hb \.m3-hb-t\{([^}]*)\}")):
            body = " ".join(re.findall(sel, css))
            self.assertIn("overflow:hidden", body)
            self.assertIn("text-overflow:ellipsis", body)
            self.assertIn("padding:8px 0 8px 8px", body)
            self.assertIn("margin:-8px 0 -8px -8px", body)
        self.assertRegex(WIRE_CSS, r"#tl_hb\{[^}]*height:40px")
        self.assertRegex(MAP_CSS, r"#m3_hb\{[^}]*height:40px")

    def test_css_eases_the_fill_with_the_server_eta(self):
        for css, sel in ((WIRE_CSS, "#tl_hb"), (MAP_CSS, "#m3_hb")):
            self.assertEqual(css.count("transition:clip-path var(--hb-dur,.9s)"), 2, sel)
            self.assertNotIn("transition:clip-path .9s", css)

    def test_wire_pipe_poll_cannot_hang(self):
        i = WIRE_JS.index("function hbPoll(){"); body = WIRE_JS[i:WIRE_JS.index("function scrollToKey", i)]
        self.assertIn("new AbortController()", body); self.assertIn("ac.abort()", body); self.assertIn("clearTimeout(kill)", body)

    def test_release_log_is_bounded(self):
        self.assertIn("if(W.BN_HB_LOG.length>60)W.BN_HB_LOG.splice(0,W.BN_HB_LOG.length-60)", WIRE_JS)

def _node_run(src):
    return json.loads(subprocess.run(["node", "-e", src], capture_output=True, text=True, timeout=30, check=True).stdout)

FAKE_DOM = r"""
var W={AbortController:null},d={hidden:false},writes={p:0,dur:0,text:0},els={};
function mkEl(id){var e={id:id,attrs:{},style:{setProperty:function(k,v){if(k==="--p")writes.p++;else if(k==="--hb-dur")writes.dur++;this[k]=v}},
  classList:{toggle:function(){}},setAttribute:function(k,v){this.attrs[k]=v},getAttribute:function(k){return this.attrs[k]||""},
  kids:{},querySelector:function(s){if(!this.kids[s]){var t={_t:"",attrs:{},setAttribute:function(k,v){this.attrs[k]=v},getAttribute:function(k){return this.attrs[k]||""}};
   Object.defineProperty(t,"textContent",{get:function(){return this._t},set:function(v){writes.text++;this._t=v}});
   Object.defineProperty(t,"innerHTML",{get:function(){return this._t},set:function(v){this._t=v}});this.kids[s]=t}return this.kids[s]}};return e}
function $(id){return els[id]||(els[id]=mkEl(id))}
function esc(s){return String(s)}
"""

@unittest.skipUnless(shutil.which("node"), "node not installed")
class ScanBarWritesPerPoll(unittest.TestCase):
    def _run(self, code, paint):
        return _node_run(FAKE_DOM + code + """
for (var i = 0; i < 200; i++) hbPaint({text: "Scanning", stage: "scan", p: 0.42, p_next: 0.5, eta_s: 2});
var a = JSON.parse(JSON.stringify(writes));
hbPaint({text: "Scanning", stage: "scan", p: 0.55, p_next: 0.6, eta_s: 2});
console.log(JSON.stringify({same: a, next: writes}));""")

    def test_wire_200_identical_polls_write_once(self):
        i = WIRE_JS.index("var hbT=0,hbSeq=null"); j = WIRE_JS.index("function hbPoll(){")
        r = self._run(WIRE_JS[i:j], "hbPaint")
        self.assertEqual(r["same"], {"p": 1, "dur": 1, "text": 2})          # one --p, one duration, one label per layer
        self.assertEqual(r["next"], {"p": 2, "dur": 1, "text": 4})          # a new server value is one more write each

    def test_map_200_identical_polls_write_once(self):
        i = MAP_JS.index("  var hbT = 0, hbCur = 0"); j = MAP_JS.index("  function hbPoll() {")
        r = self._run(MAP_JS[i:j], "hbPaint")
        self.assertEqual(r["same"], {"p": 1, "dur": 1, "text": 2})
        self.assertEqual(r["next"], {"p": 2, "dur": 1, "text": 4})

class ObserversIgnoreTextOnlyChanges(unittest.TestCase):
    def test_link_guard_growth_report(self):
        lg = rd("extras_static", "linkguard.js")
        self.assertEqual(lg.count("function bnElAdded(ms)"), 2)
        self.assertIn("new MutationObserver(function(ms){if(!bnElAdded(ms))return;", lg)
        self.assertIn("new MutationObserver(function(ms){if(tm||!bnElAdded(ms))return;", lg)
        g = rd("growth_static", "app.js")
        self.assertIn("new MutationObserver(function(ms){if(t||!elAdded(ms))return;", g)
        r = rd("reports_static", "app.js")
        self.assertIn("function sched(ms){if(pend||!elAdded(ms))return;", r)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_filter_semantics(self):
        lg = rd("extras_static", "linkguard.js")
        fn = re.search(r"function bnElAdded\(ms\)\{.*?return false\}", lg).group(0)
        r = _node_run(fn + """
var text = [{addedNodes: [{nodeType: 3}]}, {addedNodes: []}], el = [{addedNodes: [{nodeType: 3}, {nodeType: 1}]}];
console.log(JSON.stringify([bnElAdded(text), bnElAdded(el)]));""")
        self.assertEqual(r, [False, True])

class MapSkipsRedundantSetData(unittest.TestCase):
    def test_apply_only_resends_sources_when_rows_or_filter_change(self):
        self.assertIn("var rowsRev = 0, dataSig = \"\";", MAP_JS)
        self.assertIn("if (ready && sig !== dataSig) { dataSig = sig; setPts(); map.getSource(\"heat\").setData(fc(shown)); }", MAP_JS)
        self.assertIn("byId[o.id] = o; rows.push(o); rowsRev++; return o;", MAP_JS)
        self.assertIn("old[k] !== o[k]) { old[k] = o[k]; rowsRev++; }", MAP_JS)
        self.assertIn('if (o.g) o.g = RL[o.g] && o.g !== "gl" ? o.g : regLL(o.lat, o.lon);', MAP_JS)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_apply_behaviour(self):
        i = MAP_JS.index("  function add(o, isNew) {"); j = MAP_JS.index("  /* ---------- filters ---------- */")
        a = MAP_JS.index("  function apply() {"); b = MAP_JS.index("  function countLine() {")
        sig_line = [l for l in MAP_JS[a:b].splitlines() if "var sig =" in l or "sig !== dataSig" in l]
        self.assertEqual(len(sig_line), 2)
        r = _node_run("""
var rows = [], byId = {}, rowsRev = 0, dataSig = "", ready = true, shown = [], sets = 0, GENERIC = /^$/, TL = {other: 1, conflict: 1}, RL = {na: 1};
function okLL() { return true; } function regLL() { return "na"; }
""" + MAP_JS[i:j] + """
function applyLite() { shown = rows.slice();
""" + "\n".join(sig_line) .replace("setPts(); map.getSource(\"heat\").setData(fc(shown));", "sets++;") + """
}
add({id: "a", lat: 1, lon: 2, loc: "X", r: 5, k: "other", t: "2026-12-02T00:00:00Z"}, false); applyLite();
// live reads of the same row, as the server sends it (string rank, unknown type, "gl" region): nothing new, nothing re-sent
for (var n = 0; n < 50; n++) { add({id: "a", lat: 1, lon: 2, loc: "X", r: "5", k: "zzz", g: "gl", t: "2026-12-02T00:00:00Z"}, false); applyLite(); }
var idle = sets;
add({id: "a", lat: 1, lon: 2, loc: "X", r: 8, k: "other", t: "2026-12-02T00:00:00Z"}, false); applyLite();   // rank changed
add({id: "b", lat: 3, lon: 4, loc: "Y", r: 2, k: "other", t: "2026-12-02T00:01:00Z"}, true); applyLite();  // new row
console.log(JSON.stringify({idle: idle, total: sets}));""")
        self.assertEqual(r, {"idle": 1, "total": 3})

if __name__ == "__main__":
    unittest.main()
