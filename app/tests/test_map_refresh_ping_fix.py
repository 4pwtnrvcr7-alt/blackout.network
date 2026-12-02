# -*- coding: utf-8 -*-
""" /map Refresh parity with /wire, unclipped scan-ping pill, and a complete 360° radius circle
    (Matt t365u, t366u, Dec 2 2026). """
import json, os, re, shutil, subprocess, unittest

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def rd(*p):
    with open(os.path.join(APP, *p), encoding="utf-8") as f:
        return f.read()

WIRE_CSS = rd("wire_timeline_static", "app.css")
MAP_CSS = rd("signal_map_static", "map3.css")
MAP_JS = rd("signal_map_static", "map3.js")
REF_CSS = rd("static", "bn-refresh.css")


class MapRefreshMatchesWire(unittest.TestCase):
    def test_map_does_not_hide_shared_fill_or_spin_the_icon(self):
        self.assertNotIn(".m3-bar .bn-ref .bn-ref-fill,.m3-bar .bn-ref .tl-ref-fill,.m3-bar .bn-ref .bn-ref-sheen,.m3-bar .bn-ref .tl-ref-sheen{display:none!important}", MAP_CSS)
        self.assertNotIn("animation:m3-spin", MAP_CSS)
        self.assertNotIn("clip-path:none!important", MAP_CSS)
        self.assertNotIn("width:38px!important", MAP_CSS)
        # Shared button rules still describe the fill used on /wire and /map.
        self.assertIn(".bn-ref.busy .bn-ref-fill,.bn-ref.is-filling .bn-ref-fill", REF_CSS.replace("\n", ""))
        self.assertIn("border-radius:var(--bn-radius-pill, 9999px)", REF_CSS)

    def test_map_refresh_keeps_hud_placement_only(self):
        self.assertIn(".m3-bar .bn-ref,#bnm_ref{flex:none}", MAP_CSS)
        # No map-only size/type fork that would desync from /wire.
        self.assertNotRegex(MAP_CSS, r"\.m3-bar \.bn-ref\{[^}]*height:38px")
        self.assertNotRegex(MAP_CSS, r"#bnm_ref\{[^}]*font-size:10\.5px")



class MapRefreshOpaqueOverGlobe(unittest.TestCase):
    """Matt t378u: /map Refresh must be an opaque dark pill so labels/pings never bleed through."""

    def test_map_refresh_has_opaque_dark_surface(self):
        self.assertIn("background:#0c1018", MAP_CSS)
        self.assertIn("background:rgba(12,16,24,.94)", MAP_CSS)
        self.assertIn("backdrop-filter:blur(10px)", MAP_CSS)
        self.assertIn("-webkit-backdrop-filter:blur(10px)", MAP_CSS)
        # Hover and result states must not fall back to the shared transparent track.
        self.assertIn("body.m3 #bnm_ref.busy:hover", MAP_CSS)
        self.assertIn("body.m3 .m3-bar .bn-ref.is-filling:hover", MAP_CSS)
        # The transparent hover from the shared sheet is overridden with the same opaque fill.
        start = MAP_CSS.index("body.m3 .m3-bar .bn-ref:hover")
        chunk = MAP_CSS[start:start + 500]
        self.assertIn("background:rgba(16,22,32,.98)", chunk)
        self.assertNotIn("background:transparent", chunk)
        self.assertIn("#bnm_ref.is-result{background:#0c1018;background:rgba(12,16,24,.94)}", MAP_CSS.replace("\n", ""))

    def test_map_refresh_icon_never_collides_with_percent(self):
        self.assertIn("min-width:8.9rem", MAP_CSS)
        self.assertIn("padding:0 16px", MAP_CSS)
        self.assertIn("gap:10px", MAP_CSS)
        self.assertIn("flex-shrink:0", MAP_CSS)
        self.assertIn("#bnm_ref.busy>svg,#bnm_ref.is-filling>svg{display:none!important", MAP_CSS.replace("\n", "").replace("\n", ""))
        # Still a full capsule, same 40px height as /wire (no 38px fork).
        self.assertIn("border-radius:var(--bn-radius-pill, 9999px)", REF_CSS)

    def test_map_refresh_fill_label_is_high_contrast(self):
        self.assertIn("#bnm_ref .tl-ref-lab-b{color:#05060a}", MAP_CSS.replace("\n", ""))
        # Shared dual-layer clip-path is still what paints the letters across the fill edge.
        self.assertIn("clip-path:inset(0 0 0 var(--tl-ref-p))", REF_CSS)
        self.assertIn("clip-path:inset(0 calc(100% - var(--tl-ref-p)) 0 0)", REF_CSS)


class MapPingPillUnclipped(unittest.TestCase):
    def test_pulse_inset_matches_wire(self):
        for css, sel in (
            (WIRE_CSS, r"#tl_hb \.tl-hb-t\{([^}]*)\}"),
            (MAP_CSS, r"#m3_hb \.m3-hb-t\{([^}]*)\}"),
        ):
            body = " ".join(re.findall(sel, css))
            self.assertIn("padding:8px 0 8px 8px", body, sel)
            self.assertIn("margin:-8px 0 -8px -8px", body, sel)
            self.assertIn("overflow:hidden", body, sel)

    def test_map_pill_is_full_width_of_unclipped_wrapper(self):
        self.assertRegex(MAP_CSS, r"\.m3-hbw\{[^}]*overflow:visible")
        self.assertRegex(MAP_CSS, r"#m3_hb\{[^}]*width:100%")
        self.assertRegex(MAP_CSS, r"#m3_hb\{[^}]*max-width:min\(980px,100%\)")
        self.assertRegex(MAP_CSS, r"#m3_hb\{[^}]*border-radius:9999px")
        self.assertRegex(MAP_CSS, r"#m3_hb\{[^}]*box-sizing:border-box")


class RadiusCircleIsClosed(unittest.TestCase):
    def test_layers_split_fill_and_line(self):
        self.assertIn('filter: ["==", ["get", "kind"], "fill"]', MAP_JS)
        self.assertIn('filter: ["==", ["get", "kind"], "line"]', MAP_JS)
        self.assertIn("function circleFeatures", MAP_JS)
        self.assertIn("function cutRingAtSeam", MAP_JS)
        self.assertIn("circleFeatures(st.loc.lat, st.loc.lon, st.rad)", MAP_JS)

    def test_pole_caps_are_fans_not_antimeridian_rectangles(self):
        self.assertNotIn("function ring(a, b) { return [[-180, a], [180, a], [180, b], [-180, b], [-180, a]]; }", MAP_JS)
        self.assertIn("ring = [[0, pole]]", MAP_JS)
        self.assertIn("ring.push([0, pole])", MAP_JS)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_geodesic_circles_are_complete(self):
        start = MAP_JS.index("  function wrapLon")
        end = MAP_JS.index("  function drawRad")
        src = MAP_JS[start:end]
        r = json.loads(subprocess.run(
            ["node", "-e", src + r"""
function check(lat, lon, mi) {
  var feats = circleFeatures(lat, lon, mi);
  var fills = feats.filter(function (f) { return f.properties.kind === "fill"; });
  var lines = feats.filter(function (f) { return f.properties.kind === "line"; });
  var jump = 0, open = 0, maxGap = 0, brgs = [];
  function pip(pt, ring) {
    var ok = false, j, k, x = pt[0], y = pt[1];
    for (j = 0, k = ring.length - 1; j < ring.length; k = j++) {
      var xj = ring[j][0], yj = ring[j][1], xk = ring[k][0], yk = ring[k][1];
      if (((yj > y) !== (yk > y)) && (x < (xk - xj) * (y - yj) / ((yk - yj) || 1e-12) + xj)) ok = !ok;
    }
    return ok;
  }
  function inFill(pt) {
    return fills.some(function (f) { return pip(pt, f.geometry.coordinates[0]); });
  }
  fills.forEach(function (f) {
    var ring = f.geometry.coordinates[0];
    var a = ring[0], b = ring[ring.length - 1];
    if (a[0] !== b[0] || a[1] !== b[1]) open++;
    for (var i = 1; i < ring.length; i++) {
      var d = Math.abs(ring[i][0] - ring[i - 1][0]);
      if (d > 180) jump++;
    }
    // Angular spacing of rim vertices around the centre (except the closing duplicate).
    for (i = 0; i < ring.length - 1; i++) {
      var dlon = (ring[i][0] - lon) * Math.PI / 180, dlat = (ring[i][1] - lat) * Math.PI / 180;
      var ang = Math.atan2(Math.sin(dlon) * Math.cos(ring[i][1] * Math.PI / 180),
                           Math.cos(lat * Math.PI / 180) * Math.sin(ring[i][1] * Math.PI / 180) -
                           Math.sin(lat * Math.PI / 180) * Math.cos(ring[i][1] * Math.PI / 180) * Math.cos(dlon));
      brgs.push((ang * 180 / Math.PI + 360) % 360);
    }
  });
  brgs.sort(function (a, b) { return a - b; });
  for (var i = 1; i < brgs.length; i++) maxGap = Math.max(maxGap, brgs[i] - brgs[i - 1]);
  if (brgs.length) maxGap = Math.max(maxGap, brgs[0] + 360 - brgs[brgs.length - 1]);
  var inside = 0, outside = 0, n = 120, dr = Math.min(Math.PI - 1e-6, mi / 3958.8);
  function norm(pt) { return [wrapLon(pt[0]), pt[1]]; }
  for (i = 0; i < n; i++) {
    var brg = (i / n) * 2 * Math.PI;
    if (inFill(norm(destPt(lat, lon, brg, dr * 0.9)))) inside++;
    if (inFill(norm(destPt(lat, lon, brg, dr * 1.15)))) outside++;
  }
  return { fills: fills.length, lines: lines.length, open: open, jump: jump, inside: inside, outside: outside, n: n, maxGap: maxGap };
}
var cases = {
  detroit: check(42.3314, -83.0458, 25),
  chicago: check(41.8781, -87.6298, 100),
  alaska: check(61.2181, -149.9003, 100),
  dateline: check(-16.5, 179.5, 100),
  datelineW: check(0, -179.5, 50)
};
console.log(JSON.stringify(cases));
"""],
            capture_output=True, text=True, timeout=30,
        ).stdout)
        stderr = subprocess.run(["node", "-e", "console.log(1)"], capture_output=True, text=True).returncode
        self.assertIsInstance(r, dict)
        for name, got in r.items():
            self.assertEqual(got["open"], 0, name)
            self.assertEqual(got["jump"], 0, name)
            self.assertGreaterEqual(got["fills"], 1, name)
            self.assertGreaterEqual(got["lines"], 1, name)
            # Interior samples every 3° must sit in the fill; just-outside samples must not. No ~20° pie-slice gap.
            self.assertGreaterEqual(got["inside"] / got["n"], 0.98, name + " " + json.dumps(got))
            self.assertLessEqual(got["outside"] / got["n"], 0.05, name + " " + json.dumps(got))
            self.assertLessEqual(got["maxGap"], 6, name + " " + json.dumps(got))
        self.assertEqual(r["detroit"]["fills"], 1)
        self.assertGreaterEqual(r["dateline"]["fills"], 2)
        self.assertGreaterEqual(r["datelineW"]["fills"], 2)


if __name__ == "__main__":
    unittest.main()
