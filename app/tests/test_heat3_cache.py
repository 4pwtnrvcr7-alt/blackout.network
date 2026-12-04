"""Heat Map v3 shared last-good cache (Dec 1 2026, Matt t180u): a cold or degraded build never serves 0 pins."""
import os, sys, json, time, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import heat3_cache as C

def body(n, source="wire"):
    return {"source": source, "cols": ["id", "lat", "lon", "t"], "rows": [["i%d" % i, 1.0, 2.0, "2026-12-01T00:00:00Z"] for i in range(n)]}

class Cache(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); C.PATH = os.path.join(self.d, "bn_map3_cache.json")
        C._G.update({"body": None, "at": 0.0, "wrote": 0.0, "file_mtime": 0.0})

    def test_good_body_is_kept_and_written_atomically(self):
        b, deg = C.settle(body(400))
        self.assertFalse(deg); self.assertEqual(len(b["rows"]), 400)
        self.assertTrue(os.path.exists(C.PATH))
        self.assertEqual([f for f in os.listdir(self.d) if f.endswith(".tmp")], [])
        self.assertEqual(len(json.load(open(C.PATH))["body"]["rows"]), 400)

    def test_fallback_never_replaces_good(self):
        C.settle(body(400))
        b, deg = C.settle(body(210, "heatmap"))
        self.assertTrue(deg); self.assertEqual(len(b["rows"]), 400)

    def test_half_hydrated_db_never_replaces_good(self):
        C.settle(body(1000))
        b, deg = C.settle(body(300))
        self.assertTrue(deg); self.assertEqual(len(b["rows"]), 1000)

    def test_normal_dip_is_accepted(self):
        C.settle(body(1000))
        b, deg = C.settle(body(800))
        self.assertFalse(deg); self.assertEqual(len(b["rows"]), 800)

    def test_cold_worker_reads_the_shared_file(self):
        C.settle(body(500))
        C._G.update({"body": None, "at": 0.0, "wrote": 0.0, "file_mtime": 0.0})      # a second worker: empty memory, same file
        b = C.cold()
        self.assertIsNotNone(b); self.assertEqual(len(b["rows"]), 500)

    def test_other_workers_newer_file_wins(self):
        C.settle(body(500))
        time.sleep(0.05)
        C._G["wrote"] = 0.0
        other = {"saved": time.time(), "body": body(700)}
        with open(C.PATH, "w") as f: json.dump(other, f)
        os.utime(C.PATH, (time.time() + 5, time.time() + 5))
        self.assertEqual(len(C.load()["rows"]), 700)

    def test_corrupt_or_old_file_is_ignored(self):
        open(C.PATH, "w").write("{not json")
        self.assertIsNone(C.cold())
        json.dump({"saved": time.time() - 7 * 3600, "body": body(500)}, open(C.PATH, "w"))
        self.assertIsNone(C.cold())

    def test_nothing_good_serves_degraded_marked(self):
        b, deg = C.settle(body(210, "heatmap"))
        self.assertTrue(deg); self.assertEqual(len(b["rows"]), 210)

    def test_kill_switch(self):
        os.environ["BN_MAP3_CACHE"] = "0"
        try:
            C.settle(body(400)); b, deg = C.settle(body(10, "points"))
            self.assertFalse(deg); self.assertEqual(len(b["rows"]), 10); self.assertIsNone(C.cold())
        finally: os.environ.pop("BN_MAP3_CACHE")

class Seed(unittest.TestCase):
    def setUp(self): C.SEED.update({"cols": None, "rows": None, "at": 0.0, "ver": 0})
    def v(self, ids): return {"cols": ["id", "t"], "rows": [[i, "2026-12-01T00:00:00Z"] for i in ids], "counts": {}}
    def test_new_instance_serves_the_seed_plus_its_own_newer_rows(self):
        C.seed_set(["id", "t"], [["s%d" % i, "x"] for i in range(2000)])
        out = C.merge_seed(self.v(["s1", "new1", "new2"]), ["id", "t"])
        self.assertTrue(out["seeded"]); self.assertEqual(len(out["rows"]), 2002)
        self.assertEqual([r for r in out["rows"] if r[0] == "s1"][0][1], "x")      # the seed's finished row wins for a shared id
    def test_healthy_instance_ignores_the_seed(self):
        C.seed_set(["id", "t"], [["s%d" % i, "x"] for i in range(2000)])
        out = C.merge_seed(self.v(["a%d" % i for i in range(1500)]), ["id", "t"])
        self.assertNotIn("seeded", out)
    def test_no_seed_no_change_and_never_in_tests(self):
        v = self.v(["a"]); self.assertIs(C.merge_seed(v, ["id", "t"]), v); self.assertFalse(C.start_seed())
    def test_payload_serves_the_seed_while_the_local_wire_is_empty(self):
        import heat3, signal_map
        heat3._C.update(src=None, v=None, bt=0.0)      # a cold node: nothing stale to serve
        with heat3._HX_LK:
            heat3._HX.update(rows=[], t=0.0, ok=False, building=False, oldest="", newest="", ver=heat3._HX["ver"] + 1)
        heat3._WC.clear(); heat3._WLAST.clear()
        cols = heat3.COLS; now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        mk = lambda i: [("s%d" % i), 10.0, 20.0, 5, "conflict", "x", "gl", now, "Kyiv, Ukraine", "src", "http://u", "city", now, ""]
        C.seed_set(cols, [mk(i) for i in range(1500)])
        small = {"source": "wire", "cols": ["id", "lat", "lon", "rank", "cat", "t", "title", "place", "prec", "watch", "src", "url", "cc", "fam"], "rows": []}
        orig = signal_map.heat_payload; signal_map.heat_payload = lambda force=False: small
        owt = heat3._wt; heat3._wt = lambda: None          # no local Wire at all (the high-rank Wire pass must not add rows here)
        try:
            out = heat3.payload({"win": ["24h"]})
            self.assertEqual(len(out["rows"]), 1500); self.assertFalse(out["counts"]["warming"])
        finally:
            heat3._wt = owt
            signal_map.heat_payload = orig; C.SEED.update({"cols": None, "rows": None, "at": 0.0, "ver": 0})
    def test_seed_endpoint_refuses_when_not_built(self):
        import heat3, signal_map
        small = {"source": "wire", "cols": ["id", "lat", "lon", "rank", "cat", "t", "title", "place", "prec", "watch", "src", "url", "cc", "fam"], "rows": []}
        orig = signal_map.heat_payload; signal_map.heat_payload = lambda force=False: small
        try:
            self.assertEqual(heat3.payload({"seed": ["1"]}).get("seed"), 0)
        finally: signal_map.heat_payload = orig

class Wired(unittest.TestCase):
    """signal_map.heat_payload with the cache wired in: a failed or half-hydrated rebuild never turns into an empty map."""
    def setUp(self):
        self.d = tempfile.mkdtemp(); C.PATH = os.path.join(self.d, "bn_map3_cache.json")
        C._G.update({"body": None, "at": 0.0, "wrote": 0.0, "file_mtime": 0.0})
        import signal_map as SM; self.SM = SM
        SM._HEAT.update({"t": 0.0, "v": None}); self.orig = SM._heat_build
    def tearDown(self): self.SM._heat_build = self.orig; self.SM._HEAT.update({"t": 0.0, "v": None})
    def test_degraded_rebuild_keeps_serving_the_good_body(self):
        seq = [body(600), body(210, "heatmap"), body(5, "points")]
        self.SM._heat_build = lambda: seq.pop(0)
        self.assertEqual(len(self.SM.heat_payload()["rows"]), 600)
        for _ in range(2):
            self.SM._heat_rebuild()
            self.assertEqual(len(self.SM._HEAT["v"]["rows"]), 600)
        self.assertTrue(self.SM._HEAT["deg"]); self.assertLess(time.time() - self.SM._HEAT["t"], 60)
    def test_cold_process_serves_the_shared_file_at_once(self):
        C.settle(body(700))
        self.SM._HEAT.update({"t": 0.0, "v": None}); C._G.update({"body": None, "at": 0.0, "wrote": 0.0, "file_mtime": 0.0})
        self.SM._heat_build = lambda: body(701)
        self.assertEqual(len(self.SM.heat_payload()["rows"]), 700)
        import threading
        for t in threading.enumerate():
            if t.name == "heat_rebuild": t.join(3)       # the background rebuild finishes before the next test swaps _heat_build

class Client(unittest.TestCase):
    """Source checks on map3.js: Types preload, warming, Day/Night."""
    @classmethod
    def setUpClass(cls):
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cls.js = open(os.path.join(base, "signal_map_static", "map3.js")).read()
        cls.py = open(os.path.join(base, "heat3.py")).read()
    def test_types_painted_in_html_and_preloaded(self):
        self.assertIn("_page_counts", self.py); self.assertIn('rel="preload" as="fetch" href="/api/signal/map3?win=24h"', self.py)
        self.assertIn("m3-allon", self.py); self.assertIn("preloadAll", self.js); self.assertIn("snapLoad", self.js)
    def test_warming_never_shows_false_zero(self):
        self.assertIn('warming ? "…" : "0"', self.js); self.assertIn("Warming up the live Wire", self.js)
    def test_key_button_matches_the_rendered_pins(self):
        for k in ('id="m3_keybtn" aria-expanded="false"', "Blue 0–3, amber 4–6, orange 7–8, crimson 9–10", "A ring is a country or state", "<b>Bubble</b>"): self.assertIn(k, self.py)
        for k in ("setKey", '"aria-expanded", String(open)'): self.assertIn(k, self.js)
        self.assertIn('RED = "#FF4D4F", ELEV = "#C9CDD3", CALM = "#6B7076"', self.js)      # the key's ring colours are these three
    def test_card_links_to_our_story_page_and_posts_on_x(self):
        self.assertIn('"/wire/" + encodeURIComponent(o.id)', self.js); self.assertIn("Read full story", self.js)
        self.assertNotIn("Read the full story", self.js)
        self.assertIn('class="m3-post" id="m3_post"', self.js); self.assertIn("x.com/intent/post?text=", self.js)
        self.assertIn("https://blackout.network/wire/", self.js); self.assertIn("j.xu", self.js)
        self.assertIn('"xu": xu', self.py)
    def test_day_night_paints_both_halves(self):
        for k in ("twilight", "specular", "frameSun", "Math.sinh", "m3_sunkey"): self.assertIn(k, self.js)
        self.assertIn("sun: false", self.js)        # still OFF by default

if __name__ == "__main__":
    unittest.main()

class T196Client(unittest.TestCase):
    """Matt t196u: loading screen, free globe spin, no pole disc."""
    APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    JS = open(os.path.join(APP, "signal_map_static", "map3.js")).read()
    CSS = open(os.path.join(APP, "signal_map_static", "map3.css")).read()

    def test_loader_waits_for_pins_with_safety_timeout(self):
        js = self.JS
        self.assertIn("LD_MAX = 13000", js)
        self.assertIn("function ldCheck()", js)
        self.assertIn("shown.length > 0", js)
        self.assertIn('map.once("idle"', js)
        self.assertIn("ldFinish(true)", js)
        import heat3
        r = heat3.page({}); html = r[1] if isinstance(r, tuple) else r
        html = html.decode() if isinstance(html, bytes) else str(html)
        for k in ('id="m3_vl"', 'id="m3_vb"', 'role="progressbar"', "m3_tc", "m3_vp", "bnCssRetry"):
            self.assertIn(k, html)
        self.assertNotIn("Loading the globe", html)
        self.assertIn("m3-tc", self.CSS)

    def test_free_spin_and_compass_never_lock_north(self):
        js = self.JS
        self.assertIn("function freeSpin()", js)
        self.assertIn("function spinBy(", js)
        self.assertIn("touchAction", js)
        self.assertNotIn("st.northLock = !", js)
        self.assertNotIn("dragRotate.disable", js)
        self.assertNotIn("touchZoomRotate.disableRotation", js)
        # Dec 4 2026 (t513u): North is a two-state toggle. Auto (default for new visitors) eases back to north after the user lets go;
        # Off rotates freely. Any interaction cancels the ease; the choice is remembered.
        for k in ('NORTH_LS = "bn_map_north"', 'var m0 = "auto"', 'localStorage.getItem(NORTH_LS) === "off" ? "off" : "auto"',
                  "function northTouch()", "map.stop()", "function northInit()", "northInit();"): self.assertIn(k, js)
        i = js.index("function northEaseNow()"); blk = js[i:i + 900]
        self.assertIn("bearing: 0", blk); self.assertIn("NORTH_MS", blk)

    def test_pole_caps_follow_the_sun(self):
        js = self.JS
        self.assertIn('id: "polecap"', js)
        self.assertIn('"fill-opacity": 1', js)       # opaque ocean: the pole cap is not a darker disc
        self.assertIn("function poleCol(", js)



class WireFill(unittest.TestCase):
    """Matt t204u: the map table can be days behind the Wire; the Wire's own located stories fill the last 24 h so the globe is never empty."""
    def test_fill_from_wire_items(self):
        import heat3
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        old = "2026-01-01T00:00:00Z"
        items = [{"id": "h-1", "t": now, "h": "Fire damages warehouse in Warren County", "loc": "Warren County, OH, USA", "lat": 39.428, "lon": -84.167, "r": 3, "k": "crime", "g": "na", "src": ["WCPO"], "l": [{"s": "WCPO", "u": "https://x.test/a"}]},
                 {"id": "h-2", "t": now, "h": "No place here", "loc": "", "lat": None, "lon": None},
                 {"id": "h-3", "t": old, "h": "Too old", "loc": "Paris, France", "lat": 48.85, "lon": 2.35},
                 {"id": "h-4", "t": now, "h": "Duplicate", "loc": "Paris, France", "lat": 48.85, "lon": 2.35}]
        class WT:
            @staticmethod
            def page(*a): return {"items": items, "next": None}
        orig = heat3._wt; heat3._wt = lambda: WT
        try:
            out = heat3.wire_fill({"h-4"})
        finally:
            heat3._wt = orig
        self.assertEqual([r[0] for r in out], ["h-1"])
        r = out[0]; self.assertEqual(len(r), len(heat3.COLS)); self.assertEqual(r[8], "Warren County, OH, USA"); self.assertEqual(r[3], 3)

    def test_payload_fills_when_map_table_is_stale(self):
        import heat3, signal_map, heat_all
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        items = [{"id": "h-%d" % i, "t": now, "h": "Story %d in Ohio" % i, "loc": "Warren County, OH, USA", "lat": 39.4 + i / 1000.0, "lon": -84.1, "r": 3, "k": "crime", "g": "na", "src": ["WCPO"], "l": []} for i in range(30)]
        class WT:
            @staticmethod
            def page(*a): return {"items": items, "next": None}
            cat_key = staticmethod(lambda *a: "other"); region_key = staticmethod(lambda *a: "na"); _reg_ll = staticmethod(lambda *a: "na")
        stale = {"source": "wire", "cols": heat_all.COLS, "rows": [], "generated": now, "coverage": {"total": 2700}}
        o_wt, o_hp = heat3._wt, signal_map.heat_payload
        o_hs, o_hk = heat3.hist_state, heat3.hist_kick      # Dec 4 2026: 24 h also merges a ready history; this test is about the base feed only
        heat3.hist_state = lambda: {"ok": False, "ver": 0, "building": False, "rows": 0}; heat3.hist_kick = lambda *a, **k: None
        self.addCleanup(lambda: (setattr(heat3, "hist_state", o_hs), setattr(heat3, "hist_kick", o_hk)))
        heat3._wt = lambda: WT; signal_map.heat_payload = lambda force=False: stale
        heat3._C.update({"src": None, "v": None})
        try:
            out = heat3.payload({"win": ["24h"]})
        finally:
            heat3._wt, signal_map.heat_payload = o_wt, o_hp; heat3._C.update({"src": None, "v": None})
        self.assertEqual(len(out["rows"]), 30)
        self.assertFalse(out["counts"]["warming"])
        # and a table with nothing at all is "warming", never "0 mapped"
        class Empty:
            @staticmethod
            def page(*a): return {"items": []}
        heat3._wt = lambda: Empty; signal_map.heat_payload = lambda force=False: stale
        try:
            out2 = heat3.payload({"win": ["24h"]})
        finally:
            heat3._wt, signal_map.heat_payload = o_wt, o_hp; heat3._C.update({"src": None, "v": None})
        self.assertEqual(len(out2["rows"]), 0); self.assertTrue(out2["counts"]["warming"])

class LocateClient(unittest.TestCase):
    JS = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "signal_map_static", "map3.js")).read()
    def test_crosshair_asks_for_location_synchronously(self):
        i = self.JS.index('$("m3_reset").onclick = function () {'); blk = self.JS[i:i + 3200]
        self.assertIn("navigator.geolocation.getCurrentPosition(", blk)
        self.assertIn("enableHighAccuracy: true, timeout: 10000, maximumAge: 60000", blk)
        self.assertLess(blk.index("getCurrentPosition"), blk.index("flyTo"))
        self.assertNotIn("setTimeout(function () { navigator", blk)
        for k in ("Location access denied", "Couldn't get your location", "m3-me"):
            self.assertIn(k, self.JS)


import re

class T213(unittest.TestCase):
    """Matt t213u: scanning bar, Follow + rail labels, Filters (20 types, 100 mi, 0..10 pills, independent layers, crisp lights), KEY first tap,
    severity scale, themes, iOS-safe sounds synced to Follow, Santa Easter egg."""
    @classmethod
    def setUpClass(cls):
        import heat3
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cls.js = open(os.path.join(base, "signal_map_static", "map3.js")).read()
        cls.css = open(os.path.join(base, "signal_map_static", "map3.css")).read()
        cls.html = heat3.page({})
    def test_scanning_bar_above_filters(self):
        h = self.html
        self.assertIn('id="m3_hb"', h); self.assertLess(h.index('id="m3_hb"'), h.index('id="m3_fbtn"'))
        for k in ('id="m3_hb_a"', 'id="m3_hb_b"', "m3-hb-fill", "m3-hb-pc"): self.assertIn(k, h)
        self.assertIn('"/api/wire_tl/pipe?_="', self.js); self.assertIn("hbPaint", self.js)
        self.assertIn("linear-gradient(90deg,#FFE566 0%,#FF9A1A 55%,#FF5A3C 100%)", self.css)
    def test_all_twenty_wire_types(self):
        import wire_timeline as WT
        keys = re.findall(r'class="m3-c[^"]*" data-k="([^"]+)"', self.html)
        self.assertEqual(len(keys), 20); self.assertEqual(keys, [k for k, _, _ in WT.CATS])
    def test_radius_defaults_to_25_like_the_wire(self):
        m = re.search(r'id="m3_rad".*?</div>', self.html).group(0)
        self.assertIn('data-v="25" aria-pressed="true"', m); self.assertEqual(m.count('aria-pressed="true"'), 1)
        self.assertIn("rad: 25,", self.js)
    def test_severity_presets_and_pills(self):
        # Dec 2 2026 (Matt pt328u): the shared colour-coded 0-10 rank filter replaced the Any/0-3/4-6/7-10 segment.
        m = re.search(r'id="m3_rkf".*?</div></div>', self.html).group(0)
        for v in ('data-p="all" aria-pressed="true"', 'data-p="5"', 'data-p="7"'): self.assertIn(v, m)
        pills = re.findall(r'class="bn-rkn" data-r="(\d+)" aria-pressed="true" style="--c:(#[0-9A-F]{6})"', self.html)
        self.assertEqual([int(p[0]) for p in pills], list(range(11)))
        cols = [p[1] for p in pills]
        self.assertEqual(set(cols[:4]), {"#4FA8D8"}); self.assertEqual(set(cols[4:7]), {"#F2A93B"}); self.assertEqual(set(cols[7:9]), {"#FF5A2C"}); self.assertEqual(set(cols[9:]), {"#FF1F4D"})
        self.assertNotIn('id="m3_sev"', self.html); self.assertIn("W.BNRankFilter={mount:mount", self.html)
        self.assertIn("st.sevs[Math.max(0, Math.min(10, Math.round(o.r)))]", self.js); self.assertNotIn('type="range"', self.html)
    def test_independent_layer_toggles(self):
        self.assertNotIn('seg("m3_lyr", null, true)', self.js)
        self.assertIn("st[k] = !st[k]; b.setAttribute(\"aria-pressed\", String(st[k]))", self.js)
        self.assertIn('vis("heat", st.heat)', self.js); self.assertIn("PIN_LAYERS.forEach(function (l) { vis(l, st.pins); })", self.js)
        self.assertIn("map.triggerRepaint()", self.js)
    def test_city_lights_stay_sharp_zoomed_in(self):
        for k in ('id: "lights-roads"', 'id: "lights-glow"', 'id: "lights-urban"'): self.assertIn(k, self.js)
        self.assertNotIn('"raster-opacity": ["interpolate", ["linear"], ["zoom"], 0, 0.95, 3.5, 0.85, 5.5, 0.35, 7.5, 0]', self.js)
    def test_key_first_tap(self):
        self.assertIn('tap1($("m3_keybtn")', self.js); self.assertIn('el.addEventListener("pointerup"', self.js)
        self.assertIn(".m3-keyrow{z-index:31}", self.css)
    def test_severity_scale_everywhere(self):
        self.assertIn('SEV = { low: "#4FA8D8", mid: "#F2A93B", high: "#FF5A2C", crit: "#FF1F4D" }', self.js)
        self.assertIn('["step", get, SEV.low, 4, SEV.mid, 7, SEV.high, 9, SEV.crit]', self.js)
        self.assertIn('"heatmap-color": HEAT_RAMP', self.js); self.assertNotIn("rgba(255,238,232,0.96)", self.js)     # the old ramp ended in white
        r = re.search(r"var HEAT_RAMP = (.*?);\n", self.js, re.S).group(1)
        self.assertLess(r.index("79,168,216"), r.index("242,169,59")); self.assertLess(r.index("242,169,59"), r.index("255,90,44")); self.assertLess(r.index("255,90,44"), r.index("255,31,77"))
        self.assertIn("Blue 0–3, amber 4–6, orange 7–8, crimson 9–10", self.html)      # Dec 4 2026: the short Help sheet
    def test_themes(self):
        for t in ("satellite", "dark", "light"): self.assertIn('data-style="%s"' % t, self.html)      # Dec 4 2026 (t513u): Satellite / Dark / Standard
        self.assertNotIn('data-t="hc"', self.html); self.assertNotIn('data-t="day"', self.html)
        self.assertIn('d.body.classList.toggle("m3-th-" + x, x === t)', self.js)
        for t in ("light", "hc", "day"): self.assertIn("body.m3-th-" + t, self.css)
        for t in ("dark:", "light:", "hc:", "day:"): self.assertIn("    " + t, self.js)
        self.assertIn('localStorage.setItem("bn_map_theme", t)', self.js); self.assertIn("applyTheme(st.theme)", self.js)
    def test_rail_follow_and_labels(self):
        h = self.html
        self.assertIn('id="m3_followb"', h); self.assertIn('id="m3_soundb"', h); self.assertIn('id="m3_mapb"', h); self.assertIn('id="m3_north"', h)
        for lab in ("Map", "Zoom In", "Zoom Out", "My Location", "North", "Place", "More", "Refresh"): self.assertIn(">%s</span>" % lab, h)
        self.assertNotIn("Auto-Follow", h)          # t238u: Follow left the rail; it is a HUD pill beside Key
        self.assertLess(h.index('id="m3_followb"'), h.index('id="m3_keybtn"'))      # Dec 4 2026: follow is in capsule 2; Key and Sound are in the Tools sheet
        self.assertLess(h.index('id="m3_fbtn"'), h.index('id="m3_placeb"'))
        self.assertLess(h.index('id="m3_placeb"'), h.index('id="m3_followb"'))
        self.assertLess(h.index('id="m3_tools"'), h.index('id="m3_soundb"')); self.assertLess(h.index('id="m3_tools"'), h.index('id="m3_keybtn"'))      # Sound and Help sit in the More sheet
        self.assertNotIn('id="m3_lblb"', h)      # Dec 4 2026 (t513u): the Labels button left the More sheet (labels show on hover / tap)
        self.assertNotIn(".m3-follow[aria-pressed=true]{background:#19E3A6", self.css)
        self.assertIn("BN_M3_LBL_MS || 5000", self.js)
    def test_filters_are_only_time_rank_type_and_tips_are_portaled(self):
        # Dec 4 2026 (t595): Filters holds time, severity and type only. Region / search / radius are the Place sheet.
        # Menu help tips render in #m3_bltip (fixed, high z-index) so the column cannot clip them; tap works on phones.
        h, js = self.html, self.js
        p0, p1 = h.index('id="m3_panel"'), h.index("</section>", h.index('id="m3_panel"'))
        panel = h[p0:p1]
        self.assertIn('id="m3_ftime"', panel); self.assertIn('id="m3_types"', panel); self.assertIn('id="m3_rkf"', panel)
        self.assertNotIn('id="m3_regs"', panel); self.assertNotIn('id="m3_q"', panel); self.assertNotIn('id="m3_locf"', panel)
        self.assertIn('id="m3_placeb"', h); self.assertIn('id="m3_placesheet"', h)
        ps = h[h.index('id="m3_placesheet"'):h.index("</section>", h.index('id="m3_placesheet"'))]
        self.assertIn('id="m3_regs"', ps); self.assertIn('id="m3_q"', ps); self.assertIn('id="m3_locf"', ps); self.assertIn('id="m3_rad"', ps)
        self.assertIn("<b>Filters</b>Time, severity and type", h)
        self.assertIn("<b>Place</b>Region, search, and a distance from a ZIP or city", h)
        self.assertNotIn("Time, severity, type, region and place", h)
        self.assertIn('p: ["m3_placeb", "m3_placesheet"]', js)
        self.assertIn("function nFilter()", js); self.assertIn("function nPlace()", js)
        self.assertIn("if (ready && map && loadedOnce) {", js)
        self.assertNotIn("loadedOnce && LD.done", js)
        tools = open(__import__("os").path.join(__import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))), "signal_map_static", "map3_tools.js")).read()
        tcss = open(__import__("os").path.join(__import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))), "signal_map_static", "map3_tools.css")).read()
        self.assertIn("function railTips", tools)
        self.assertIn('id = "m3_bltip"', tools)
        self.assertIn("z-index:80", tcss)
        self.assertIn("#m3_bltip", tcss)
        self.assertIn("#m3_placesheet", tcss)
    def test_refresh_sound(self):
        self.assertIn('MA.keep(true); var done = function () { MA.keep(false); MA.play("dn"); }', self.js)
        for k in ('ptr-womp-down', 'navigator.audioSession', 'S.type = "playback"', '"bn_wire_sound"', '"bn_wire_mute"', "IDLE_MS"): self.assertIn(k, self.js)
        self.assertIn('fetch("/audio/" + STEMS[k] + ".mp3?v=4")', self.js)
        self.assertNotIn('fetch("/audio/" + STEMS[k] + ".mp3?v=3")', self.js)
        self.assertIn('dn: [275, 135, .34, .85]', self.js)
        self.assertNotIn('dn: [275, 490, .34, .85]', self.js)
        self.assertIn('var CRIT_AUDIO_URL="/api/signal/crit-alert-defcon.mp3?v=2";', self.js)
    def test_follow_audio_synced_to_flight(self):
        self.assertIn("LEAD_MS = 420, FLY_MS = 2600", self.js)
        self.assertIn("duration: FLY_MS, essential: true", self.js)
        self.assertIn("glide(c, base + lead, base + lead + D)", self.js)
        self.assertIn('MA.stopGlide(); openFollowed();', self.js)
        self.assertIn("exponentialRampToValueAtTime(0.0001, t1)", self.js)
    def test_santa_easter_egg(self):
        # Matt t518u: hidden by default (BN_SANTA off). Code stays in map3.js so a flag flip restores it.
        self.assertEqual(self.html.count('class="m3-santa"'), 0)
        self.assertNotIn("NORAD Santa Tracker", self.html)
        self.assertNotIn('id="m3_santab"', self.html)
        self.assertNotIn('m3-santacell', self.html)
        self.assertNotIn('>Santa</span>', self.html)
        self.assertIn('"santa": false', self.html)
        for k in ("function setSanta", "function santaAllowed", "santaMk.remove()", 'map.removeSource("santa")', "getMonth() === 11"):
            self.assertIn(k, self.js)
        self.assertIn("if (!santaAllowed()) on = false", self.js)
        import heat3
        old = os.environ.get("BN_SANTA")
        try:
            os.environ["BN_SANTA"] = "1"
            on = heat3.page({})
        finally:
            if old is None:
                os.environ.pop("BN_SANTA", None)
            else:
                os.environ["BN_SANTA"] = old
        self.assertEqual(on.count('class="m3-santa"'), 1)  # one Santa cell, in the More sheet (#598)
        self.assertIn("NORAD Santa Tracker · Easter Egg", on)
        self.assertIn('"santa": true', on)
        self.assertIn("m3-santacell", on)

    def test_no_emoji_or_secret(self):
        for s in (self.html, self.js, self.css):
            self.assertIsNone(re.search("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2744]", s)); self.assertNotIn("BN_PV_TOKEN", s)


class T214(unittest.TestCase):
    """Matt t214u-t219u: Wire<->map sync (place labels geocoded offline, every located story merged, live poll), phone accordion,
    pills everywhere, dark card actions, regular REFRESH pill, Auto-follow on by default."""
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    def js(self): return open(os.path.join(self.ROOT, "signal_map_static", "map3.js")).read()
    def css(self): return open(os.path.join(self.ROOT, "signal_map_static", "map3.css")).read()

    def test_label_geocoder(self):
        import heat3_geo as G
        self.assertEqual(G.resolve("Phoenix, AZ, USA")[2], "city")
        self.assertAlmostEqual(G.resolve("Phoenix, AZ, USA")[0], 33.45, delta=0.2)
        self.assertEqual(G.resolve("Indiana, USA")[2], "state")
        self.assertEqual(G.resolve("Japan")[2], "country")
        self.assertEqual(G.resolve("Johnson County, MO, USA")[2], "county")
        self.assertEqual(G.resolve("Ekiti State, Nigeria")[2], "state")
        self.assertEqual(G.resolve("Rainier Ave S, Seattle, WA, USA")[2], "city")
        for bad in ("Not listed", "Global", "", "Black Sea", "150 km E of Kuril'sk, Russia", "Pima, AZ; Pinal, AZ"):
            self.assertIsNone(G.resolve(bad), bad)
        t = time.time()
        for _ in range(2000): G.resolve("Phoenix, AZ, USA")
        self.assertLess(time.time() - t, 0.05)          # memoised: a repeat label is a dict lookup

    def _items(self, now):
        return [{"id": "h-a", "t": now, "h": "Crash closes I-10 in Phoenix", "loc": "Phoenix, AZ, USA", "lat": None, "lon": None, "r": 4, "k": "wreck", "g": "na", "src": ["KNXV"], "l": []},
                {"id": "h-b", "t": now, "h": "Storm warning issued", "loc": "Not listed", "lat": None, "lon": None, "r": 3},
                {"id": "h-c", "t": now, "h": "Quake shakes Japan", "loc": "Japan", "lat": None, "lon": None, "r": 5, "k": "quake", "g": "as"},
                {"id": "h-d", "t": now, "h": "Fire in Warren County", "loc": "Warren County, OH, USA", "lat": 39.428, "lon": -84.167, "r": 3}]

    def test_wire_rows_place_label_only_stories(self):
        import heat3
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        items = self._items(now)
        class WT:
            @staticmethod
            def page(*a): return {"items": items, "next": None}
        o = heat3._wt; heat3._wt = lambda: WT
        try: out = heat3.wire_fill(set())
        finally: heat3._wt = o
        ids = {r[0]: r for r in out}
        self.assertEqual(set(ids), {"h-a", "h-c", "h-d"})          # "Not listed" stays on The Wire only
        self.assertEqual(ids["h-a"][11], "city"); self.assertEqual(ids["h-c"][11], "country")
        self.assertAlmostEqual(ids["h-d"][1], 39.428, places=3)    # the Wire's own point wins

    def test_payload_always_merges_wire(self):
        import heat3
        src = open(os.path.join(self.ROOT, "heat3.py")).read()
        self.assertNotIn("< 300", src)
        self.assertIn("extra = wire_fill(", src)

    def test_live_snapshot_shared_and_filtered(self):
        import heat3
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        items = self._items(now); calls = []
        class WT:
            @staticmethod
            def page(*a): calls.append(a); return {"items": items}
        import threading
        for th in threading.enumerate():                         # a live refresh started by an earlier test must finish first (it would answer for this one)
            if th.name == "m3-live": th.join(10)
        o = heat3._wt; heat3._wt = lambda: WT; heat3._LIVE["t"] = 0; heat3._LIVE_BUSY[0] = False
        try:
            a = heat3.payload({"live": ["1"]})
            b = heat3.payload({"live": ["1"], "after": [time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 3600))]})   # t436u: "after" is read 30 min earlier, so an hour ahead is "nothing new"
            c = heat3.payload({"live": ["1"], "after": ["2000-01-01T00:00:00Z"]})
        finally:
            heat3._wt = o; heat3._LIVE["t"] = 0
        calls = [c for c in calls if c[2] == heat3.LIVE_N]          # only the live reads (a background map build from an earlier test may page the Wire too)
        self.assertEqual(len(calls), 1)                            # one Wire read for all callers inside LIVE_S
        self.assertEqual(len(a["rows"]), 3); self.assertEqual(b["rows"], []); self.assertEqual(len(c["rows"]), 3)
        self.assertEqual(a["live"]["wire"], 4); self.assertEqual(a["live"]["located"], 3); self.assertEqual(a["cols"], heat3.COLS)

    def test_client_live_poll_and_follow_default(self):
        j = self.js()
        self.assertIn("/api/signal/map3?live=1&after=", j)
        self.assertIn("liveWire(); setTimeout(liveWire, 4500); load(false);", j)
        self.assertIn('localStorage.getItem("bn_map_follow") !== "0"', j)

    def test_client_accordion(self):
        j = self.js(); c = self.css()
        self.assertIn('matchMedia("(max-width:768px)")', j)
        self.assertIn('localStorage.getItem("bn_map_card") === "1"', j)     # default collapsed
        self.assertIn('id="m3_more"', j); self.assertIn('class="m3-tog"', j)
        self.assertIn(".m3-card.m3-acc .m3-tog{all:unset;box-sizing:border-box;position:absolute;top:6px;right:46px;width:36px;height:36px", c)
        self.assertIn(".m3-card.m3-acc.m3-col .m3-more{grid-template-rows:0fr", c)
        # Matt t420u: chevron path is a down-arrow (v). Expanded sheet (up) keeps 0deg = down (collapse).
        # Collapsed sheet (down) rotates 180deg = up (expand).
        self.assertIn(".m3-card.m3-acc .m3-tog svg{width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round;transform:rotate(0deg);", c)
        self.assertIn(".m3-card.m3-acc.m3-col .m3-tog svg{transform:rotate(180deg)}", c)
        self.assertNotIn(".m3-card.m3-acc .m3-tog svg{width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round;transform:rotate(180deg);", c)
        self.assertNotIn(".m3-card.m3-acc.m3-col .m3-tog svg{transform:rotate(0deg)}", c)

    def test_compact_card_no_source_or_time(self):
        # Matt t421u: map story card is headline + location + share/action pills only.
        j = self.js(); c = self.css()
        self.assertNotIn("<dt>Source</dt>", j)
        self.assertNotIn("<dt>Time</dt>", j)
        self.assertNotIn('id="m3_sum"', j)
        self.assertNotIn('class="m3-meta"', j)
        self.assertIn('class="m3-place"', j)
        self.assertIn('class="m3-post" id="m3_post"', j)
        self.assertIn("Read full story", j)
        self.assertIn("Zoom here", j)
        self.assertIn(".m3-place{", c)
        self.assertIn("border-radius:9999px", c)
        self.assertIn(".m3-card .m3-post{grid-column:1/-1;height:36px", c)

    def test_pills_and_dark_actions(self):

        c = self.css()
        tail = c[c.index("Matt t214u-t219u"):]
        self.assertIn("body.m3 button,body.m3 [role=button]", tail); self.assertIn("border-radius:9999px!important", tail)
        self.assertIn(".m3-card .m3-read{height:36px;background:rgba(240,240,250,.12)", tail)
        # Dec 2 2026 (Matt t365u): /map Refresh must use the shared fill, not a map-only hidden fill + outline.
        self.assertNotIn(".m3-bar .bn-ref .bn-ref-fill,.m3-bar .bn-ref .tl-ref-fill", tail)
        self.assertNotIn("bn-ref-fill,.m3-bar .bn-ref .tl-ref-fill", c)
        self.assertNotIn(".bn-ref-sheen{display:none!important}", c)

    def test_hb_never_freezes(self):
        j = self.js()
        self.assertIn("ac.abort()", j); self.assertIn('W.addEventListener("pageshow", hbWake)', j)


class T238(unittest.TestCase):
    """Matt t238u / t241u: Live Follow and Sound are dark-glass HUD pills beside Key, not a bright-green rail button."""
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    def setUp(self):
        self.html = open(os.path.join(self.ROOT, "heat3.py")).read()
        self.js = open(os.path.join(self.ROOT, "signal_map_static", "map3.js")).read()
        self.css = open(os.path.join(self.ROOT, "signal_map_static", "map3.css")).read()
    def test_follow_is_dark_glass_hud_pill(self):
        h, c = self.html, self.css
        self.assertIn('class="m3-b m3-cb m3-flw"', h)
        self.assertIn('role="switch"', h)
        self.assertIn('id="m3_followb"', h)
        self.assertNotIn('class="m3-b m3-follow"', h)
        self.assertNotIn("#19E3A6;border-color:#19E3A6;box-shadow:0 0 0 3px", c)
        self.assertIn(".m3-flw,.m3-snd{", c)
        self.assertIn("border-radius:9999px", c[c.index(".m3-flw,.m3-snd{"):c.index(".m3-flw,.m3-snd{")+400])
        self.assertIn(".m3-flw-dot{", c)
        self.assertIn(".m3-flw[aria-checked=false] .m3-flw-dot{", c)
        self.assertIn(".m3-flw-pre{display:none}", c)     # compact "Follow" on a phone
        self.assertIn('localStorage.getItem("bn_map_follow") !== "0"', self.js)
    def test_sound_mute_pill(self):
        h, j, c = self.html, self.js, self.css
        self.assertIn('id="m3_soundb"', h)
        self.assertIn('class="m3-b m3-cb m3-snd"', h)
        self.assertIn('aria-pressed="true"', h)            # sound on by default
        self.assertIn("m3-snd-on", h); self.assertIn("m3-snd-off", h)
        self.assertIn("Sound is on. Tap to mute", h)
        self.assertIn("function setSound(on)", j)
        self.assertIn('localStorage.setItem("bn_wire_sound", "0")', j)
        self.assertIn('localStorage.setItem("bn_wire_mute", "1")', j)
        self.assertIn('localStorage.setItem("bn_wire_sound", "1")', j)
        self.assertIn("MA.setMuted", j)
        self.assertIn(".m3-snd[aria-pressed=false] .m3-snd-off{display:block}", c)
        self.assertIn("height:44px;min-height:44px", c)
    def test_crit_tone_respects_user_mute(self):
        self.assertIn("MA.muted&&MA.muted()", self.js)
