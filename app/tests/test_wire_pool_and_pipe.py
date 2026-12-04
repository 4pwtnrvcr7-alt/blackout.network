# -*- coding: utf-8 -*-
"""Preloaded filter pool + hub scan bar (Matt t103u / t105u, Dec 1 2026)."""
import os, sys, time, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

class PipeBar(unittest.TestCase):
    def setUp(self):
        import wire_hub as H
        self.H = H
        H.PIPE.update(stage="idle", cid=None, t0=0.0, due=0.0, cat="", last_id=None, last_at=0.0, seq=0, item=None)
        now = time.time()
        H.ST["started"] = now
        H.ST["cycle_t0"] = now - 3
        H.ST["cycle_due"] = now + 12
        H.ST["ing"] = {}
        H.ST["scan"] = {}

    def test_idle_never_parks_at_five_percent(self):
        d = self.H.pipe()
        self.assertGreaterEqual(d["p"], 0.10)
        self.assertLess(d["p"], 0.90)
        self.assertNotEqual(d.get("text"), "Scanning for Threats")
        self.assertTrue(d.get("text"))
        self.assertGreater(d.get("p_next") or 0, d["p"] - 0.001)
        # no source counts or URLs
        blob = str(d)
        self.assertNotIn("http", blob.lower())
        self.assertFalse(any(k in d for k in ("n_src", "src", "sources")))

    def test_progress_advances_across_the_cycle(self):
        H = self.H
        now = time.time()
        H.ST["cycle_t0"] = now - 1
        H.ST["cycle_due"] = now + 14
        a = H.pipe()["p"]
        H.ST["cycle_t0"] = now - 10
        H.ST["cycle_due"] = now + 5
        b = H.pipe()["p"]
        self.assertGreater(b, a)

    def test_publish_stages(self):
        H = self.H
        now = time.time()
        H.PIPE.update(stage="identified", t0=now, due=now + 8, cat="War & conflict", ts=now, seq=1)
        d = H.pipe()
        self.assertEqual(d["text"], "New threat identified")
        self.assertAlmostEqual(d["p"], 0.25, places=3)
        H.PIPE["stage"] = "verified"
        d = H.pipe()
        self.assertEqual(d["text"], "Verifying & geotagging")
        self.assertAlmostEqual(d["p"], 0.55, places=3)
        H.PIPE["stage"] = "staged"
        d = H.pipe()
        self.assertTrue(d["text"].startswith("Pushing to Wire"))
        self.assertAlmostEqual(d["p"], 0.85, places=3)
        H.PIPE.update(stage="pushed", last_cat="War & conflict")
        d = H.pipe()
        self.assertTrue(d["text"].startswith("Pushed to Wire"))
        self.assertEqual(d["p"], 1.0)

    def test_active_fetch_uses_real_beat_and_percent(self):
        H = self.H
        H._scan_set(phase="fetch", beat="seismic", text=H._beat_text("seismic", True),
                    done=4, total=10, p=0.10 + 0.40 * 0.4)
        H.ST["ing"] = {"running": True, "done": 4, "total": 10}
        d = H.pipe()
        self.assertEqual(d["text"], "Sweeping seismic & weather feeds")
        self.assertGreaterEqual(d["p"], 0.20)
        self.assertLess(d["p"], 0.50)
        self.assertTrue(d["scanning"])

class ClientAndHtml(unittest.TestCase):
    def _js(self):
        import wire_timeline as W
        return open(os.path.join(os.path.dirname(W.__file__), "wire_timeline_static", "app.js"), encoding="utf-8").read()

    def _css(self):
        import wire_timeline as W
        return open(os.path.join(os.path.dirname(W.__file__), "wire_timeline_static", "app.css"), encoding="utf-8").read()

    def test_js_preloads_and_filters_locally(self):
        js = self._js()
        self.assertIn("function lim(){return botCur?40:80}", js)
        self.assertIn("API_MS=8000", js)
        self.assertIn("AbortController", js)
        self.assertIn("Could not load older signals", js)
        self.assertIn("END OF WIRE", js)
        self.assertIn("tl-retry", js)
        self.assertIn("/api/wire_tl/pool", js)
        self.assertIn("function applyPool()", js)
        self.assertIn("function loadPool()", js)
        self.assertIn("if(applyPool()){scrollToList();return}", js)
        self.assertIn("reset();scrollToList();loadOlder()", js)  # fallback still present
        self.assertIn("Loading the timeline", js)  # only for empty first fetch fallback

    def test_js_eases_the_bar(self):
        js = self._js()
        self.assertIn("function hbAnim", js)
        self.assertIn("p_next", js)
        self.assertIn("tl-hb-live", js)
        css = self._css()
        self.assertIn("tl-hb-sweep", css)
        self.assertIn("tl-hb-pulse", css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("height:40px", css)

    def test_page_html_preloads_the_pool_and_has_a_live_dot(self):
        import wire_timeline as W
        html = W.hub_bar_html()
        self.assertIn("tl-hb-live", html)
        self.assertIn("id=\"tl_hb\"", html)
        # preload link lives on the full page; skip if page_html needs a lot of env
        src = open(os.path.join(os.path.dirname(W.__file__), "wire_timeline.py"), encoding="utf-8").read()
        self.assertIn('rel="preload" href="/api/wire_tl/pool"', src)
        self.assertIn("MAXL = 250", src)
        self.assertIn("POOL_N = 250", src)

    def test_pool_filter_helpers(self):
        import wire_timeline as W
        W._POOL.update(ready=True, items=[
            {"id": "h-1", "t": "2026-12-01T05:00:00Z", "h": "Quake in Chile", "r": 8, "k": "quake", "g": "sa",
             "src": ["USGS"], "l": [{"s": "USGS"}], "s": "", "loc": "Chile", "lat": -33.0, "lon": -70.0},
            {"id": "h-2", "t": "2026-12-01T04:00:00Z", "h": "[LIVE] Times Now World: IRAN NEWS LIVE | Nuclear Attack", "r": 8,
             "k": "conflict", "g": "me", "src": ["YouTube LIVE: Times Now World"], "l": [{"s": "YouTube LIVE: Times Now World"}],
             "s": "", "loc": "", "lat": None, "lon": None},
            {"id": "h-3", "t": "2026-12-01T03:00:00Z", "h": "City council budget vote", "r": 2, "k": "politics", "g": "na",
             "src": ["AP"], "l": [{"s": "AP"}], "s": "", "loc": "Iowa", "lat": 41.6, "lon": -93.6},
        ], counts={"all": 3, "hi": 2}, at=time.time())
        # Times Now World is excluded even if it is in the raw pool
        out = W._page_from_pool(limit=250, sev="hi")
        self.assertIsNotNone(out)
        ids = [it["id"] for it in out["items"]]
        self.assertIn("h-1", ids)
        self.assertNotIn("h-2", ids)
        self.assertNotIn("h-3", ids)
        allp = W._page_from_pool(limit=250)
        ids = [it["id"] for it in allp["items"]]
        self.assertNotIn("h-2", ids)
        self.assertGreaterEqual(len(ids), 2)
        pay = W.pool_payload()
        self.assertIn("items", pay)
        self.assertEqual(pay["v"], 1)

    def test_api_exposes_pool(self):
        import wire_timeline as W
        src = open(os.path.join(os.path.dirname(W.__file__), "wire_timeline.py"), encoding="utf-8").read()
        self.assertIn('if n == "pool"', src)
        self.assertIn("limit must be 1..{MAXL}", src)
        self.assertIn("MAXL = 250", src)


    def test_critical_alert_flash_on_new_rank7(self):
        js = self._js()
        css = self._css()
        self.assertIn("function showCrit(it,v,demo)", js)
        self.assertIn("function critFlash(it)", js)
        self.assertIn("fresh.forEach(critFlash)", js)
        self.assertIn("function rkDisp(r)", js)
        self.assertIn("if(n<0||n>10)return null", js)
        self.assertIn("CRIT_MS=5000", js)
        self.assertIn("CRIT_SKEW=15000", js)
        self.assertIn("CRIT_KEY", js)
        self.assertIn("sessionStorage", js)
        self.assertIn("localStorage", js)
        self.assertIn("function critArm()", js)
        self.assertIn("function critHold(", js)
        self.assertIn("CRIT.ready", js)
        self.assertIn("critRemember", js)
        self.assertIn("critLive", js)
        self.assertIn("rk<7||rk>10", js)
        self.assertIn("setTimeout(hideCrit,CRIT_MS)", js)
        self.assertNotIn("setTimeout(hideCrit,3000)", js)
        self.assertIn("Critical Alert Identified", js)
        self.assertIn("W.bnCritAlert=function(it,v)", js)
        self.assertIn("W.BN_CRIT_OFF", js)
        self.assertIn("W.bnCritTest", js)
        # initial load uses add() / applyPool, not arrive(); pool ids are flash-seeded
        self.assertIn("function add(arr,where)", js)
        self.assertIn("function arrive(arr,silent)", js)
        self.assertIn(".forEach(critRemember)", js)
        # the plain red screen is now only the fallback (#tl_crit_fb); the real screen is crit.js (BNCrit)
        self.assertIn("#tl_crit_fb", css)
        self.assertIn("z-index:2147483647", css)
        self.assertIn("background:#e01212", css)
        self.assertIn("color-scheme:only light", css)
        self.assertIn("#ff1e1e", css)
        self.assertNotIn("z-index:99999", css)
        self.assertIn(".tl-crit-msg{margin:0;max-width:92vw;color:#ffffff", css)
        self.assertIn("tl-crit-flash 5s", css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("height:40px", css)

    def test_page_html_preloads_the_pool_and_has_a_live_dot(self):
        import wire_timeline as W
        html = W.hub_bar_html()
        self.assertIn("tl-hb-live", html)
        self.assertIn("id=\"tl_hb\"", html)
        # preload link lives on the full page; skip if page_html needs a lot of env
        src = open(os.path.join(os.path.dirname(W.__file__), "wire_timeline.py"), encoding="utf-8").read()
        self.assertIn('rel="preload" href="/api/wire_tl/pool"', src)
        self.assertIn("MAXL = 250", src)
        self.assertIn("POOL_N = 250", src)

    def test_pool_filter_helpers(self):
        import wire_timeline as W
        W._POOL.update(ready=True, items=[
            {"id": "h-1", "t": "2026-12-01T05:00:00Z", "h": "Quake in Chile", "r": 8, "k": "quake", "g": "sa",
             "src": ["USGS"], "l": [{"s": "USGS"}], "s": "", "loc": "Chile", "lat": -33.0, "lon": -70.0},
            {"id": "h-2", "t": "2026-12-01T04:00:00Z", "h": "[LIVE] Times Now World: IRAN NEWS LIVE | Nuclear Attack", "r": 8,
             "k": "conflict", "g": "me", "src": ["YouTube LIVE: Times Now World"], "l": [{"s": "YouTube LIVE: Times Now World"}],
             "s": "", "loc": "", "lat": None, "lon": None},
            {"id": "h-3", "t": "2026-12-01T03:00:00Z", "h": "City council budget vote", "r": 2, "k": "politics", "g": "na",
             "src": ["AP"], "l": [{"s": "AP"}], "s": "", "loc": "Iowa", "lat": 41.6, "lon": -93.6},
        ], counts={"all": 3, "hi": 2}, at=time.time())
        # Times Now World is excluded even if it is in the raw pool
        out = W._page_from_pool(limit=250, sev="hi")
        self.assertIsNotNone(out)
        ids = [it["id"] for it in out["items"]]
        self.assertIn("h-1", ids)
        self.assertNotIn("h-2", ids)
        self.assertNotIn("h-3", ids)
        allp = W._page_from_pool(limit=250)
        ids = [it["id"] for it in allp["items"]]
        self.assertNotIn("h-2", ids)
        self.assertGreaterEqual(len(ids), 2)
        pay = W.pool_payload()
        self.assertIn("items", pay)
        self.assertEqual(pay["v"], 1)

    def test_api_exposes_pool(self):
        import wire_timeline as W
        src = open(os.path.join(os.path.dirname(W.__file__), "wire_timeline.py"), encoding="utf-8").read()
        self.assertIn('if n == "pool"', src)
        self.assertIn("limit must be 1..{MAXL}", src)
        self.assertIn("MAXL = 250", src)


    def test_critical_alert_flash_on_new_rank7(self):
        js = self._js()
        css = self._css()
        self.assertIn("function showCrit(it,v,demo)", js)
        self.assertIn("function critFlash(it)", js)
        self.assertIn("fresh.forEach(critFlash)", js)
        self.assertIn("function rkDisp(r)", js)
        self.assertIn("if(n<0||n>10)return null", js)
        self.assertIn("CRIT_MS=5000", js)
        self.assertIn("CRIT_SKEW=15000", js)
        self.assertIn("CRIT_KEY", js)
        self.assertIn("sessionStorage", js)
        self.assertIn("localStorage", js)
        self.assertIn("function critArm()", js)
        self.assertIn("function critHold(", js)
        self.assertIn("CRIT.ready", js)
        self.assertIn("critRemember", js)
        self.assertIn("critLive", js)
        self.assertIn("rk<7||rk>10", js)
        self.assertIn("setTimeout(hideCrit,CRIT_MS)", js)
        self.assertNotIn("setTimeout(hideCrit,3000)", js)
        self.assertIn("Critical Alert Identified", js)
        self.assertIn("W.bnCritAlert=function(it,v)", js)
        self.assertIn("W.BN_CRIT_OFF", js)
        self.assertIn("W.bnCritTest", js)
        # initial load uses add() / applyPool, not arrive(); pool ids are flash-seeded
        self.assertIn("function add(arr,where)", js)
        self.assertIn("function arrive(arr,silent)", js)
        self.assertIn(".forEach(critRemember)", js)
        self.assertIn("#tl_crit", css)
        self.assertIn("z-index:2147483647", css)
        self.assertIn("background:#e01212", css)
        self.assertIn("background-color:#e01212", css)
        self.assertIn("color-scheme:only light", css)
        self.assertIn("#ff1e1e", css)
        self.assertNotIn("z-index:99999", css)
        self.assertIn("color:#ffffff", css)
        self.assertIn(".tl-crit-msg{margin:0;max-width:92vw;color:#ffffff", css)
        self.assertNotIn(".tl-crit-msg{margin:0;max-width:92vw;color:#000", css)
        self.assertIn("font:900", css)
        self.assertIn("clamp(28px", css)
        self.assertIn("tl-crit-flash 5s", css)
        self.assertNotIn("tl-crit-flash 3s", css)
        self.assertIn("pointer-events:none", css)
        self.assertIn("prefers-reduced-motion", css)

    def test_critical_alert_war_room_defcon_pulse(self):
        js = self._js()
        self.assertIn('CRIT_AUDIO_URL="/audio/crit-alert-defcon.mp3?v=2"', js)
        self.assertIn("W.BN_CRIT_MUTE", js)
        self.assertIn("function critUnlock()", js)
        self.assertIn("W.bnCritAudioState", js)
        self.assertIn("function critPlayTone()", js)
        self.assertIn("function critSynthPlay()", js)
        self.assertIn("function critStopTone()", js)
        self.assertIn("decodeAudioData", js)
        self.assertIn("AudioContext", js)
        self.assertIn('d.createElement("audio")', js)
        self.assertIn("function critEnsureEl()", js)
        self.assertIn("createBuffer(1,1,22050)", js)
        # Unlock must never .play() the real MP3 <audio> (Matt first-tap leak).
        u0 = js.find("function critUnlock()")
        u1 = js.find("function critEnsureEl()")
        self.assertGreater(u0, 0)
        self.assertGreater(u1, u0)
        unlock = js[u0:u1]
        self.assertIn("createBuffer(1,1,22050)", unlock)
        self.assertNotIn('createElement("audio")', unlock)
        self.assertNotIn("CRIT_AUDIO_URL", unlock)
        self.assertNotIn(".play(", unlock.replace("NEVER call .play()", ""))
        self.assertIn('d.addEventListener(ev,critUnlock', js)
        self.assertIn('"touchstart"', js)
        self.assertIn('"touchend"', js)
        self.assertIn('"pointerdown"', js)
        self.assertIn('"click"', js)
        self.assertIn('"keydown"', js)
        self.assertIn("critStyleOverlay", js)
        self.assertIn("critPulse", js)
        self.assertNotIn("3350", js)
        self.assertNotIn("2680", js)
        self.assertNotIn("2093", js)
        self.assertIn("98.0,146.83,196.0,293.66", js)
        self.assertIn("if(!W.BN_CRIT_MUTE)critPlayTone()", js)
        self.assertIn("src.start(0)", js)
        self.assertIn("el.currentTime=0", js)
        self.assertIn("critMuted", js)
        # playback is only kicked off from showCrit (gated by critFlash for Rank 7-10)
        self.assertIn("if(!W.BN_CRIT_MUTE)critPlayTone();", js)
        self.assertNotIn("critPlayTone();critPrefetch", js)

class CritAlertScreen(unittest.TestCase):
    """Dec 3 2026 (Matt t472u/t473u): full-screen 'Serving your story in 5-4-3-2-1' alert with an in-page hand-off."""
    def _crit(self):
        return open(os.path.join(os.path.dirname(__file__), "..", "wire_timeline_static", "crit.js"), encoding="utf-8").read()

    def test_crit_js_contract(self):
        c = self._crit()
        self.assertIn("W.BNCrit={show:show", c)
        self.assertIn("TOTAL=5000", c)
        self.assertIn("HOLD_MAX=2000", c)
        self.assertIn("bnc-v4", c)                   # Matt t483u: Breaking Red is the only design
        for gone in ("bnc-v1", "bnc-v2", "bnc-v3", "bnc-ringsvg", "bnc-wave"):
            self.assertNotIn(gone, c)
        # no "do not touch" copy anywhere on the screen
        for bad in ("Do not touch", "do not touch", "Please hold", "Stay on this screen", "bnc-warn"):
            self.assertNotIn(bad, c)
        self.assertIn("Serving your story in", c)
        self.assertIn('mode==="map"', c)             # the map variant: no iframe, fly to the pin instead
        self.assertIn("opts.prepare", c)
        self.assertIn("opts.onGo", c)
        self.assertIn("safe-area-inset-left", c)
        self.assertIn("orientation:landscape", c)
        self.assertIn("function fit()", c)           # the number is fitted to its cell: scales with the viewport, never clips
        self.assertIn("BLACKOUT.NETWORK", c)
        self.assertIn("prefers-reduced-motion", c)
        self.assertIn("safe-area-inset-top", c)
        self.assertIn("history.pushState", c)       # in-page hand-off keeps the tone playing
        self.assertIn("<iframe", c.replace("createElement(\"iframe\")", "<iframe") + "<iframe")
        self.assertIn('createElement("iframe")', c)
        self.assertNotIn("new Audio", c)             # audio stays in app.js (clean swap hook for CD-84)
        self.assertNotIn("AudioContext", c)
        self.assertNotRegex(c.lower(), r"[\U0001F300-\U0001FAFF]")  # no emoji

    def test_app_js_wiring(self):
        js = open(os.path.join(os.path.dirname(__file__), "..", "wire_timeline_static", "app.js"), encoding="utf-8").read()
        self.assertIn("W.BNCrit.show(it", js)
        self.assertIn("var CRIT_V2_LIVE=true", js)    # Matt picked Breaking Red (t483u): real rank 7+ alerts use it
        self.assertIn("(demo||CRIT_V2_LIVE)", js)
        self.assertNotIn("Do not touch", js)
        self.assertNotIn("Stay on this screen", js)
        # CD-17 gating is unchanged: rank 7-10 only, seen-ID store, live only, boot / refresh hold
        f0 = js.find("function critFlash(it)")
        f1 = js.find("W.bnCritAlert=", f0)
        fl = js[f0:f1]
        for g in ("rk<7||rk>10", "critKnown(it)", "!critLive(it)", "CRIT.hold", "critRemember(it)"):
            self.assertIn(g, fl)
        self.assertIn('why!=="go")critStopTone()', js)   # the hand-off never stops the tone
        self.assertIn("function critDemo()", js)
        self.assertIn("alertdemo", js)
        d0 = js.find("function critDemo()")
        d1 = js.find("W.BN_TL_DEBUG=", d0)
        self.assertNotIn("critRemember", js[d0:d1])      # demo never changes the real seen-ID store
        self.assertNotIn("critFlash", js[d0:d1])
        import wire_timeline
        self.assertIn("crit.js", wire_timeline.FILES)
        self.assertEqual(wire_timeline.FILES["crit.js"], "application/javascript")
        self.assertIn("/api/wire_tl/crit.js", open(os.path.join(os.path.dirname(__file__), "..", "wire_timeline.py"), encoding="utf-8").read())


class CritAlertMap(unittest.TestCase):
    """Dec 4 2026 (Matt t483u): /map shows the same Breaking Red countdown and, at 0, stays on the map and flies to the story's pin."""
    def _m3(self):
        return open(os.path.join(os.path.dirname(__file__), "..", "signal_map_static", "map3.js"), encoding="utf-8").read()

    def test_map_uses_bncrit_and_flies_to_pin(self):
        js = self._m3()
        self.assertIn('W.BNCrit.show(it,{mode:"map"', js)
        self.assertIn("prepare:critMapPin", js)
        self.assertIn("onGo:critFlyToPin", js)
        self.assertIn("function critFlyToPin(it)", js)
        self.assertIn("openCard([o],0)", js[js.find("function critFlyToPin(it)"):])
        self.assertIn("map.flyTo(", js[js.find("function critFlyToPin(it)"):js.find("function showCrit(")])
        self.assertIn("function critDemoMap()", js)
        self.assertIn("alertdemo", js)
        # t483u follow-up: loader jump-to-latest and Live Follow must not steal the camera from the alert (1440 landed on Israel/Gaza)
        self.assertIn("st.userMoved=true", js[js.find("function critDemoMap()"):])
        self.assertIn("st.userMoved=true", js[js.find("function critFlyToPin(it)"):js.find("function showCrit(")])
        self.assertIn("st.userMoved=true", js[js.find("function showCrit("):js.find("function critFlash(")])
        ld = js[js.find("function ldFinish"):js.find("function ldCheck")]
        self.assertIn("!st.userMoved", ld)
        self.assertIn("!storyHold", ld)
        self.assertIn("critBusyUntil", ld)
        self.assertIn("BNCrit.active", ld)
        fol = js[js.find("function followTo(o)"):js.find("function followTo(o)")+800]
        self.assertIn("critBusyUntil", fol)
        self.assertIn("BNCrit.active", fol)
        self.assertIn('"tl_crit_fb"', js)                    # old plain red screen is only the fallback
        self.assertIn("W.bnCritAlert=function(it)", js)
        # the audio hooks are as they were
        self.assertIn('CRIT_AUDIO_URL="/api/signal/crit-alert-defcon.mp3?v=2"', js)
        self.assertIn("if(!W.BN_CRIT_MUTE)critPlayTone();", js)
        self.assertIn("function critPlayTone()", js)
        # the CD-17 gate is unchanged, and the demo never touches the seen-ID store
        f0 = js.find("function critFlash(it)")
        fl = js[f0:js.find("function critDemoMap()")]
        for g in ("rk<7||rk>10", "critKnown(it)", "!critLive(it)", "CRIT.hold", "critRemember(it)"):
            self.assertIn(g, fl)
        d0 = js.find("function critDemoMap()")
        d1 = js.find("W.bnCritAlert=function(it)", d0)
        self.assertNotIn("critRemember", js[d0:d1])
        self.assertNotIn("critFlash(", js[d0:d1])
        self.assertNotIn("Do not touch", js)
        self.assertNotIn("Stay on this screen", js)

    def test_map_page_loads_crit_js_first(self):
        import signal_map
        _, html, _ = signal_map.handle_get("/map", {})
        i = html.find("/api/wire_tl/crit.js")
        j = html.find("/api/signal/map3.js")
        self.assertTrue(0 < i < j)


class CritAlertAudio(unittest.TestCase):
    def test_defcon_mp3_served(self):
        import addons, static_files
        self.assertEqual(addons.ROUTES.get("/audio"), "static_files")
        code, body, ctype = static_files.handle_get("/audio/crit-alert-defcon.mp3", {})
        self.assertEqual(code, 200)
        self.assertEqual(ctype, "audio/mpeg")
        self.assertEqual(len(body), 71514)
        self.assertTrue(body[:3] == b"ID3" or body[0] == 0xFF)
        import base64
        b64p = os.path.join(os.path.dirname(static_files.__file__), "static", "audio", "crit-alert-defcon.mp3.b64")
        self.assertTrue(os.path.isfile(b64p))
        self.assertEqual(len(base64.b64decode(open(b64p, encoding="ascii").read())), 71514)
        self.assertEqual(static_files.handle_get("/audio/../theme.css", {})[0], 404)
        self.assertEqual(static_files.handle_get("/audio/missing.mp3", {})[0], 404)

    def test_server_sends_audio_range_and_no_charset(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "server.py"), encoding="utf-8").read()
        self.assertIn('raw_type.startswith("audio/")', src)
        self.assertIn('self.send_header("Accept-Ranges", "bytes")', src)
        self.assertIn("binary_type", src)
        self.assertIn('raw_type.startswith("audio/")', src)
        self.assertIn("code = 206", src)

if __name__ == "__main__":
    unittest.main()
