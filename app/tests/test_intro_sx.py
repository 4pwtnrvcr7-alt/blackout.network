"""Panel intro on "/" (intro_sx.py, Matt's spacex.com brief). Run: cd app && python3 -m unittest tests.test_intro_sx -v"""
import os, re, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import intro_sx, theme

def _read(n):
    with open(os.path.join(intro_sx.STATIC, n), encoding="utf-8") as f: return f.read()

class IntroSx(unittest.TestCase):
    def setUp(self): os.environ.pop("BN_INTRO_SX", None); os.environ.pop("BN_INTRO_PULSE", None)

    def test_one_panel_per_menu_item_linking_to_it(self):
        h = theme.home_page()
        items = intro_sx.menu_items(theme._home_page_raw())
        self.assertGreaterEqual(len(items), 5)
        secs = re.findall(r'<section class="sx[^"]*" id="s(\d+)" data-k="(\w+)"', h)
        self.assertEqual(len(secs), len(items))
        btns = re.findall(r'<a class="sx-btn" href="([^"]+)"', h)
        self.assertEqual(btns, [href for href, _ in items])
        self.assertEqual(h.count("<h1"), 1)
        self.assertIn('<h1 class="sx-h" id="sx_h1">Global threat monitoring</h1>', h)

    def test_keeps_header_menu_brief_follow_footer(self):
        h = theme.home_page()
        self.assertIn('<span class="bnt-wm">blackout.network</span>', h)
        self.assertIn('id="h_menu"', h); self.assertIn("data-h-menu", h)
        self.assertNotIn('id="brief"', h); self.assertNotIn('id="nl_app"', h)
        self.assertNotIn("Stay connected", h)
        self.assertNotIn("Get the brief.<br>Get the alerts.", h)
        self.assertNotIn("Extra layers", h)
        self.assertNotIn('action="/api/newsletter/subscribe"', h)
        self.assertNotIn('href="#s6"', h)
        self.assertNotIn('href="#brief"', h)
        self.assertIn('href="/newsletter"', h)
        self.assertIn(">Get the brief", h)
        self.assertIn("The brief", h)
        self.assertIn("sxbrief-d.jpg", h)
        self.assertIn('id="bng_follow"', h)
        self.assertEqual(h.count("<footer"), 1)
        self.assertIn("/api/intro/intro.js", h); self.assertIn("/api/intro/intro.css", h)
        self.assertNotIn("home.js", h); self.assertNotIn("/api/pulse/", h)
        self.assertNotIn('class="h-pager"', h)

    def test_first_paint_one_image_rest_lazy_videos_deferred(self):
        h = theme.home_page()
        imgs = re.findall(r'<img src="/bnt/media/[^"]+" alt="" decoding="async" (fetchpriority="high"|loading="lazy")>', h)
        self.assertEqual(imgs[0], 'fetchpriority="high"'); self.assertTrue(all(x == 'loading="lazy"' for x in imgs[1:]))
        self.assertNotRegex(h, r'<video[^>]* src=')                    # footage attaches in JS, desktop only
        self.assertIn('preload="none"', h)
        self.assertEqual(len(re.findall(r'<link rel="preload" as="image"', h)), 2)

    def test_media_exist_and_names_are_servable(self):
        media = os.path.join(theme.BASE if hasattr(theme, "BASE") else os.path.dirname(theme.__file__), "theme_static", "media")
        names = set(os.listdir(media))
        for href, p in intro_sx.PANELS.items():
            for f in p[5]:
                if not f: continue
                self.assertRegex(f, r"^[a-z]+-[dm]\.(mp4|jpg|webm)$")
                self.assertTrue(f + ".b64" in names or any(n.startswith(f + ".b64.p") for n in names), f)

    def test_no_yellow_and_pills(self):
        raw = _read("intro.css")
        # The mirrored /wire scan bar (Matt t107u) uses the Refresh orange fill; everything else stays white/grey,
        # with red only as the rank 7+ dot.
        self.assertIn("#FFE566", raw); self.assertIn("#tl_hb", raw)
        css = re.sub(r"/\*.*?\*/", "", raw, flags=re.S)
        css = re.sub(r"#tl_hb[^{]*\{.*?\n\}", "", css, flags=re.S)
        css = re.sub(r"@keyframes tl-hb-[^{]+\{.*?\n\}", "", css, flags=re.S).lower()
        for bad in ("bnt-y", "#ffd", "#fc0", "#ffcc", "#f5c", "gold", "yellow", "#e8b", "#fb0"):
            self.assertNotIn(bad, css)
        self.assertRegex(css, r"\.sx-btn\{[^}]*border-radius:999px")
        self.assertIn("#ff4d4f", css)                                   # red exists only as the rank 7+ dot
        self.assertEqual(len(re.findall(r"#ff4d4f", css)), 1)
        self.assertIn(".rk i.h", css)

    def test_no_pop_ups_or_peer_wording(self):
        h = theme.home_page().lower(); js = _read("intro.js").lower()
        self.assertNotIn("peer-to-peer", h)
        for bad in ("alert(", "window.open", "showmodal", "confirm("): self.assertNotIn(bad, js)

    def test_kill_switch_and_fallback(self):
        os.environ["BN_INTRO_SX"] = "0"
        try:
            h = theme.home_page(); self.assertNotIn('class="sx', h); self.assertIn('id="s2"', h)
            self.assertIs(theme._ledger(), theme.CREDITS_LEDGER)
        finally: os.environ.pop("BN_INTRO_SX", None)
        orig = intro_sx.transform
        try:
            intro_sx.transform = lambda h: (_ for _ in ()).throw(ValueError("drift"))
            h = theme.home_page(); self.assertIn('id="s2"', h); self.assertNotIn('class="sx', h)
        finally: intro_sx.transform = orig

    def test_credits_rows(self):
        rows = dict((k, r) for k, _, r in theme._ledger())["intro"]
        self.assertEqual(len(rows), len(intro_sx.PANELS))
        self.assertTrue(all(len(r) == 3 and r[2] for r in rows))
        self.assertNotIn("h-credit", theme.home_page())

    def test_route_files_and_live_shape(self):
        import addons
        self.assertEqual(addons.ROUTES.get("/api/intro"), "intro_sx")
        for n in ("intro.css", "intro.js"):
            r = intro_sx.handle_get("/api/intro/" + n, {}); self.assertEqual(r[0], 200); self.assertTrue(r[2].startswith(("text/css", "application/javascript")))
        self.assertEqual(intro_sx.handle_get("/api/intro/nope", {})[0], 404)
        orig = intro_sx.BUILDERS
        try:
            intro_sx.BUILDERS = (("feed", lambda: {"wire": {"n": 2, "top": []}, "map": None}), ("grid", lambda: (_ for _ in ()).throw(RuntimeError("x"))))
            intro_sx._C.update(t=0, v=None, good={})
            v = intro_sx._build()
            self.assertEqual(v["wire"]["n"], 2); self.assertIsNone(v["grid"]); self.assertEqual(v["errors"]["grid"], "RuntimeError")
            for k in intro_sx.KEYS: self.assertIn(k, v)
        finally: intro_sx.BUILDERS = orig; intro_sx._C.update(t=0, v=None, good={})


    def test_feed_uses_the_wire_page_24h_window_and_counts_every_page(self):
        import datetime
        now = datetime.datetime.now(datetime.timezone.utc)
        def iso(hours):
            return (now - datetime.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
        def item(i, hours, lat=None, g="eu"):
            row = {"id": "%04x" % i, "h": "A long enough readable headline about event %d in the feed" % i,
                   "r": 4, "t": iso(hours), "g": g}
            if lat is not None:
                row["lat"], row["lon"] = lat, 10
            return row
        pages = [
            {"items": [item(i, 1, lat=1 if i < 3 else None) for i in range(200)], "end": False, "next": iso(8) + "|00c7"},
            {"items": [item(i, 10, lat=2 if i == 200 else None) for i in range(200, 250)], "end": True, "next": None},
        ]
        calls = []
        def fake(mod, path, qs=None):
            calls.append((path, dict(qs or {})))
            assert len(calls) <= len(pages), calls; return pages[len(calls) - 1]
        orig = intro_sx._call
        try:
            intro_sx._call = fake
            out = intro_sx._b_feed()
        finally:
            intro_sx._call = orig
        self.assertEqual(calls[0][1]["time"], ["1"])          # not "24h": that is not a valid Wire time window
        self.assertNotIn("before", calls[0][1])
        self.assertEqual(calls[1][1]["before"], [pages[0]["next"]])
        self.assertEqual(out["wire"]["n"], 250)
        self.assertFalse(out["wire"]["more"])                 # reached the last page, so no "+"
        self.assertEqual(out["map"]["n"], 4)
        self.assertFalse(out["map"]["more"])

    def test_clean_titles(self):
        self.assertEqual(intro_sx._clean("8/ Ukrainian forces struck https://t.co/x"), "Ukrainian forces struck")


    def test_wire_panel_mirrors_scan_bar_and_rows_link_to_wire(self):
        """Matt t107u: bar + last 3 outputs sit under the Wire lede; every click goes to /wire, not a story."""
        h = theme.home_page()
        self.assertIn('id="tl_hb"', h)
        self.assertIn('class="sx-hb-link" href="/wire"', h)
        self.assertRegex(h, r'<a class="sx-hb-link" href="/wire"[^>]*>[\s\S]*id="tl_hb"')
        wire_sec = re.search(r'<section class="sx[^"]*" id="s1"[^>]*>.*?</section>', h, re.S).group(0)
        self.assertLess(wire_sec.find("sx-l"), wire_sec.find("sx-hb-link"))
        self.assertLess(wire_sec.find("sx-hb-link"), wire_sec.find('data-d="wire"'))
        js = _read("intro.js")
        self.assertIn('return row(x,"/wire")', js)
        self.assertNotIn('return row(x,"/wire/"+x.id)', js)
        self.assertIn("/api/wire_tl/pipe", js)
        self.assertIn("/api/wire_tl?limit=3", js)
        self.assertNotIn("verified", js.lower())

    def test_feed_top_is_chronological_not_rank_sorted(self):
        import datetime
        now = datetime.datetime.now(datetime.timezone.utc)
        def iso(hours):
            return (now - datetime.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
        def item(i, hours, rank):
            return {"id": "%04x" % i, "h": "A long enough readable headline about event %d in the feed" % i,
                    "r": rank, "t": iso(hours), "g": "eu"}
        pages = [{"items": [item(1, 10, 9), item(2, 1, 3), item(3, 2, 8)], "end": True, "next": None}]
        def fake(mod, path, qs=None):
            return pages[0]
        orig = intro_sx._call
        try:
            intro_sx._call = fake
            out = intro_sx._b_feed()
        finally:
            intro_sx._call = orig
        ids = [x["id"] for x in out["wire"]["top"]]
        self.assertEqual(ids, ["0002", "0003", "0001"])   # newest first, not the rank-9 story first

if __name__ == "__main__": unittest.main()
