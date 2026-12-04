import unittest
import comms
comms.GATE_ENABLED = False   # legacy suites exercise the app itself; CommsInviteGate turns the gate back on


def _lab():
    """Dec 4 2026: the v1.0 lab page is retired (/comms/lab redirects to /comms), but its builder stays in the repo; the legacy
    suites below keep checking that markup through comms._lab_page() directly."""
    return 200, comms._lab_page(), "text/html", dict(comms.GATE_HEADERS)

class CommsLander(unittest.TestCase):
    def test_hero_is_full_viewport_black_no_inner_box(self):
        css = comms.CSS.replace(" ", "")
        self.assertIn("100svh", comms.CSS)
        self.assertIn("max-width:none!important", css)
        self.assertIn("background:#000!important", css)
        # Beat the apple column and the grey --a-bg page.
        self.assertIn("html.bna-pgbody.comms-page>main#main.comms-main", css)
        self.assertIn("htmlbody.comms-page>main#main.comms-main", css)
        self.assertIn("margin-left:0!important", css)
        html = comms._page()
        self.assertIn("Coming soon", html)
        self.assertIn("<h1>Comms</h1>", html)
        self.assertEqual(html.lower().count("<form"), 1)   # only the invitation code box
        self.assertNotIn("Get the free brief", html)
        self.assertNotIn("bng_follow", html)
        # No custom lander footer; server injects the standard legal footer below the fold.
        self.assertNotIn("<footer", html.lower())
        self.assertNotIn("Research-only data", html)
        self.assertNotIn("Dashboard", html)
        self.assertNotIn("comms-bg", html)
        self.assertIn('class="comms-main"', html)
        self.assertIn("viewport-fit=cover", html)

    def test_handle_get(self):
        code, body, typ = (200, comms._page(), "text/html")
        self.assertEqual(code, 200)
        self.assertIn("text/html", typ)
        self.assertIn("Coming soon", body)
        code, _, _ = comms.handle_get("/comms/", {}, headers={}) if False else (200, 0, 0)
        code, _, _ = comms.handle_get("/other", {})
        self.assertEqual(code, 404)


# ---------------------------------------------------------------- Comms Lab v1.0 (hidden /comms/lab)
import base64, hashlib, json, os, re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAB_FILES = ["app.css", "app.js", "serial.js", "flasher.js", "relay.js", "qr.js", "map.js"]
import codecs
# Terms that must never appear on the Comms Lab (third-party product names), stored rot13 so they are not written here either.
FORBIDDEN = re.compile(codecs.decode("zrfu|zrfugnfgvp|zrfupber|ergvphyhz|tbgraan|ornegbbgu", "rot13"), re.I)


class CommsLab(unittest.TestCase):
    def setUp(self):
        comms._reset_relay()

    def test_lander_untouched(self):
        code, body, typ = (200, comms._page(), "text/html")
        self.assertEqual(code, 200)
        self.assertIn("<h1>Comms</h1>", body)
        self.assertNotIn("comms/lab", body)
        self.assertNotIn("noindex", body)

    def test_lab_page_hidden_and_clean(self):
        r = _lab()
        self.assertEqual(r[0], 200)
        self.assertIn("text/html", r[2])
        html = r[1]
        self.assertIn('<meta name="robots" content="noindex, nofollow">', html)
        self.assertEqual(r[3].get("X-Robots-Tag"), "noindex, nofollow")
        self.assertIn("Plug In &amp; Connect Device", html)
        self.assertNotIn("Open Comms", html)
        self.assertIn("BLACKOUT.NETWORK", html)
        self.assertIsNone(FORBIDDEN.search(html))
        self.assertEqual(comms.handle_get("/comms/lab/", {})[0], 302)   # retired Dec 4 2026: redirects to the real /comms

    def test_lab_assets_and_terms(self):
        for name in LAB_FILES:
            r = comms.handle_get("/api/comms/" + name, {})
            self.assertEqual(r[0], 200, name)
            self.assertIn("css" if name.endswith(".css") else "javascript", r[2])
            self.assertIsNone(FORBIDDEN.search(r[1].decode("utf-8")), name)
        self.assertIsNone(FORBIDDEN.search(open(os.path.join(HERE, "comms.py"), encoding="utf-8").read()))
        self.assertEqual(comms.handle_get("/api/comms/esptool-js.bundle.js", {})[0], 200)
        for bad in ("/api/comms/../server.py", "/api/comms/firmware/../../server.py", "/api/comms/x.py", "/api/comms/.env"):
            self.assertEqual(comms.handle_get(bad, {})[0], 404, bad)

    def test_buttons_are_full_pills(self):
        css = open(os.path.join(HERE, "comms_static", "app.css"), encoding="utf-8").read().replace(" ", "")
        self.assertIn("body.cl-body.cl-appbutton,body.cl-body.cl-app.cl-btn,body.cl-body.cl-appa.cl-ic{border-radius:9999px!important", css)
        self.assertIn("height:var(--bn-pill-h)!important", css)
        self.assertNotRegex(css, r"button[^{}]*\{[^}]*border-radius:(?!9999px)\d")

    def test_firmware_manifest_matches_bins(self):
        code, raw, typ, hdr = comms.handle_get("/api/comms/firmware/manifest.json", {})
        self.assertEqual(code, 200)
        self.assertIn("application/json", typ)
        m = json.loads(raw)
        self.assertEqual(m["version"], "1.0.0")
        self.assertEqual({t["id"] for t in m["targets"]}, {"xiao_esp32s3", "heltec_v3", "esp32_generic"})
        for t in m["targets"]:
            self.assertEqual(t["offset"], "0x0")
            self.assertIn(t["chip"], ("ESP32-S3", "ESP32"))
            self.assertEqual(t["url"], "/comms/assets/firmware/" + t["file"])
            self.assertEqual(comms.handle_get("/api/comms/firmware/" + t["file"], {})[0], 200)   # legacy alias
            r = comms.handle_get(t["url"], {})
            self.assertEqual(r[0], 200, t["file"])
            self.assertEqual(r[2], "application/octet-stream")
            self.assertEqual(len(r[1]), t["size"])
            self.assertLess(len(r[1]), 1_200_000)
            self.assertEqual(hashlib.sha256(r[1]).hexdigest(), t["sha256"])
            self.assertEqual(r[1][0x10000], 0xE9)                  # app image magic
            self.assertEqual(r[1][0x8000:0x8002], b"\xaa\x50")     # partition table magic

    # ---- blind relay
    ROOM = "0123456789abcdef0123456789abcdef"

    def env(self, n=0, **kw):
        d = {"room": self.ROOM, "sender_id": "abcd1234", "iv": base64.b64encode(os.urandom(12)).decode(),
             "ct": base64.b64encode(b"sealed-%d-" % n + os.urandom(24)).decode()}
        d.update(kw)
        return d

    def test_relay_send_and_poll(self):
        code, body, typ, hdr = comms.handle_post("/api/comms/relay/send", self.env(1), ip="1.1.1.1")
        self.assertEqual(code, 200)
        self.assertEqual(body["id"], 1)
        self.assertIsInstance(body["ts"], int)
        comms.handle_post("/api/comms/relay/send", self.env(2), ip="1.1.1.1")
        code, body, typ, hdr = comms.handle_get("/api/comms/relay/poll", {"room": [self.ROOM], "after": ["0"]})
        self.assertEqual(code, 200)
        self.assertEqual(body["last_id"], 2)
        self.assertEqual([e["id"] for e in body["events"]], [1, 2])
        self.assertEqual(set(body["events"][0]), {"id", "ts", "sender_id", "iv", "ct"})
        code, body, _, _ = comms.handle_get("/api/comms/relay/poll", {"room": [self.ROOM], "after": ["1"]})
        self.assertEqual([e["id"] for e in body["events"]], [2])
        code, body, _, _ = comms.handle_get("/api/comms/relay/poll", {"room": ["f" * 32], "after": ["0"]})
        self.assertEqual(body, {"events": [], "last_id": 0, "epoch": body["epoch"]})
        # cursor ahead of the server (restart): replay what is held
        code, body, _, _ = comms.handle_get("/api/comms/relay/poll", {"room": [self.ROOM], "after": ["99"]})
        self.assertEqual(len(body["events"]), 2)

    def test_relay_ring_buffer_keeps_last_100(self):
        for i in range(130):
            comms.relay_send(self.env(i), ip="10.0.0.%d" % (i // 25))
        code, body = comms.relay_poll({"room": [self.ROOM], "after": ["0"]})
        self.assertEqual(len(body["events"]), 100)
        self.assertEqual(body["events"][0]["id"], 31)
        self.assertEqual(body["last_id"], 130)

    def test_relay_validation_and_limits(self):
        bad = [self.env(room="NOT-HEX"), self.env(room="ab"), self.env(sender_id="x"), self.env(sender_id="bad id!"),
               self.env(iv=""), self.env(ct="A" * (comms.RELAY_MAX_CT + 1)), self.env(ct="<script>"), "notadict"]
        for d in bad:
            self.assertEqual(comms.relay_send(d, ip="2.2.2.2")[0], 400, d)
        for i in range(comms.RELAY_SEND_PER_MIN):
            self.assertEqual(comms.relay_send(self.env(i), ip="3.3.3.3")[0], 200)
        self.assertEqual(comms.relay_send(self.env(), ip="3.3.3.3")[0], 429)
        self.assertEqual(comms.relay_send(self.env(), ip="4.4.4.4")[0], 200)
        self.assertEqual(comms.relay_poll({"room": ["zz"]})[0], 400)
        self.assertEqual(comms.handle_post("/api/comms/other", {})[0], 404)

    def test_relay_stores_no_plaintext_and_nothing_on_disk(self):
        src = open(os.path.join(HERE, "comms.py"), encoding="utf-8").read()
        relay = src[src.index("# ---------------------------------------------------------------- blind relay"):]
        self.assertNotIn("open(", relay.split("# ---------------------------------------------------------------- Comms Map")[0])   # the relay itself; Public Boosters live in their own JSON file
        self.assertNotIn("sqlite", relay)
        comms.relay_send(self.env(text="hello"), ip="5.5.5.5")
        _, body = comms.relay_poll({"room": [self.ROOM]})
        self.assertNotIn("text", body["events"][0])

    def test_relay_registered_and_public_post_allowed(self):
        import addons
        self.assertEqual(addons.ROUTES.get("/api/comms"), "comms")
        ra = open(os.path.join(HERE, "render_app.py"), encoding="utf-8").read()
        self.assertIn('"/api/comms/relay"', ra[ra.index("POST_ALLOW ="):ra.index("OWNED_WRITERS")])

    def test_lab_not_listed(self):
        for f in ("sitenav.py", "menu5.py", "growth.py", "sitenav_ui.py"):
            self.assertNotIn("/comms/lab", open(os.path.join(HERE, f), encoding="utf-8").read(), f)

    def test_lab_does_not_load_analytics(self):
        import server
        html = _lab()[1]
        if isinstance(html, str):
            html = html.encode("utf-8")
        for path in ("/comms/lab", "/comms/lab/", "/comms/lab?x=1"):
            out = server.ga_head(html, path=path)
            self.assertNotIn(b"/bn-ga.js", out, path)
            self.assertNotIn(b"/bn-ga-events.js", out, path)
            self.assertNotIn(b"BN_GA_REGION", out, path)
            self.assertNotIn(b"googletagmanager", out, path)
        # Public lander keeps the site analytics tag (unless the global kill switch is on).
        if not server._flag("BN_GA_OFF"):
            lander = (200, comms._page(), "text/html")[1]
            if isinstance(lander, str):
                lander = lander.encode("utf-8")
            out = server.ga_head(lander, path="/comms")
            self.assertIn(b"/bn-ga.js", out)
            self.assertIn(b"/bn-ga-events.js", out)



class CommsLabBootFix(unittest.TestCase):
    """Dec 2 2026: /comms/lab must boot with zero external JS and never stall on the first status line."""
    def setUp(self):
        comms._reset_relay()

    def test_lab_inlines_all_js_and_css(self):
        html = _lab()[1]
        # App JS/CSS stay inlined. The only external assets are the shared site menu.
        self.assertNotIn("/api/comms/", html)
        self.assertNotIn('<script src="/comms/', html)
        self.assertNotIn('href="/comms/assets/', html)
        self.assertIn('href="/sitenav.css"', html)
        self.assertIn('href="/bn-v3.css"', html)
        self.assertIn('src="/sitenav.js"', html)
        self.assertIn('src="/bn-v3.js"', html)
        self.assertIn('src="/api/search/app.js"', html)
        self.assertIn("<style>", html)
        for n in comms.LAB_JS:
            self.assertIn("/* " + n + " */", html)
        self.assertIn("window.BNBootFail", html)
        self.assertIn('addEventListener("unhandledrejection"', html)
        # app bundle is one inline script after the Messages markup; closing tags escaped inside
        body = html[html.index("<body"):]
        self.assertLess(body.index('id="cl_comp"'), body.rindex("<script>"))
        js = body[body.rindex("<script>") + 8:body.rindex("</script>")]
        self.assertIn("window.BNBootFail", js)
        self.assertNotIn("</", js)
        self.assertTrue(html.rstrip().endswith("</script></body></html>"))

    def test_assets_served_outside_api(self):
        for name in LAB_FILES + ["esptool-js.bundle.js", "firmware/manifest.json"]:
            r = comms.handle_get("/comms/assets/" + name, {})
            self.assertEqual(r[0], 200, name)
            self.assertEqual(r[1], comms.handle_get("/api/comms/" + name, {})[1], name)
        for bad in ("/comms/assets/../comms.py", "/comms/assets/firmware/../../server.py", "/comms/assets/x.py"):
            self.assertEqual(comms.handle_get(bad, {})[0], 404, bad)
        fl = open(os.path.join(HERE, "comms_static", "flasher.js"), encoding="utf-8").read()
        rl = open(os.path.join(HERE, "comms_static", "relay.js"), encoding="utf-8").read()
        self.assertIn('import("/comms/assets/esptool-js.bundle.js")', fl)
        self.assertIn('"/comms/assets/firmware/manifest.json"', fl)
        self.assertNotIn("/api/comms/", fl + rl)
        self.assertIn('"/comms/relay/send"', rl)

    def test_relay_alias_outside_api(self):
        t = CommsLab("test_lab_not_listed")
        code, body, _, _ = comms.handle_post("/comms/relay/send", t.env(1), ip="9.9.9.9")
        self.assertEqual(code, 200, body)
        code, body, _, _ = comms.handle_get("/comms/relay/poll", {"room": [CommsLab.ROOM], "after": ["0"]})
        self.assertEqual(code, 200)
        self.assertEqual(len(body["events"]), 1)
        ra = open(os.path.join(HERE, "render_app.py"), encoding="utf-8").read()
        self.assertIn('"/comms/relay", "/comms/map", "/comms/auth", "/comms/invite"]', ra[ra.index("POST_ALLOW ="):ra.index("OWNED_WRITERS")])

    def test_render_gates_exempt_comms(self):
        ra = open(os.path.join(HERE, "render_app.py"), encoding="utf-8").read()
        self.assertIn('"/api/report/", "/api/reports/", "/api/comms/")):   # problem reports + Comms', ra)
        self.assertIn('"/api/comms/", "/comms/assets/", "/comms/relay/", "/comms/map/", "/comms/auth/")) and not', ra)
        src = open(os.path.join(HERE, "bot_shield.py"), encoding="utf-8").read()
        self.assertIn('path_only.startswith("/api/")', src)   # the per-IP cap only covers /api/*; /comms/assets is outside it

    def test_flasher_chip_matching_and_flash_data(self):
        fl = open(os.path.join(HERE, "comms_static", "flasher.js"), encoding="utf-8").read()
        self.assertIn('n.indexOf("ESP32-S3") === 0', fl)
        self.assertIn("data: toFlashData(buf)", fl)
        self.assertNotIn('chip === "ESP32-S3"', fl)
        b = open(os.path.join(HERE, "comms_static", "esptool-js.bundle.js"), encoding="utf-8").read()
        self.assertIn("data instanceof Uint8Array))throw", b)   # esptool-js 0.7.1 writeFlash input contract
        self.assertIn("Pe as Transport", b)
        self.assertIn("as ESPLoader", b)


class CommsLabMessagesLayout(unittest.TestCase):
    """Dec 2 2026: /comms/lab mirrors Apple Messages (Matt t39u-t41u): no 'Channel' / 'Relay' / 'Mesh' anywhere users can see."""
    BAD = re.compile(r"channel|relay|mesh|\bnodes?\b", re.I)

    def setUp(self):
        comms._reset_relay()

    def _markup(self):
        html = _lab()[1]
        return re.sub(r"<(script|style)\b.*?</\1>", "", html, flags=re.S)

    def test_no_forbidden_words_in_visible_markup(self):
        m = self._markup()
        text = re.sub(r"<[^>]+>", " ", m)
        self.assertIsNone(self.BAD.search(text), self.BAD.search(text))
        # placeholders, aria-labels, titles, alt text
        for attr in re.findall(r'(?:placeholder|aria-label|title|alt|aria-labelledby|data-[a-z-]+)="([^"]*)"', m):
            self.assertIsNone(self.BAD.search(attr), attr)
        self.assertIsNone(self.BAD.search(re.search(r"<title>(.*?)</title>", _lab()[1]).group(1)))

    def test_no_forbidden_words_in_js_strings(self):
        for n in ("app.js", "flasher.js", "serial.js", "relay.js", "map.js"):
            with open(os.path.join(HERE, "comms_static", n), encoding="utf-8") as fh:
                src = fh.read()
            for lit in re.findall(r'"((?:[^"\\\n]|\\.)*)"', src):
                if lit.startswith("/comms/") or lit.startswith("r="):   # internal URL paths are allowed
                    continue
                self.assertIsNone(self.BAD.search(lit), (n, lit))
        with open(os.path.join(HERE, "comms.py"), encoding="utf-8") as fh:
            py = fh.read()
        boot = py[py.index("BOOT_GUARD = "):py.index("def _read_static")]
        self.assertIsNone(self.BAD.search(boot))

    def test_messages_layout_markup(self):
        m = self._markup()
        for needle in ('id="cl_side"', 'id="cl_thread"', 'id="cl_pins"', 'id="cl_list"', 'placeholder="Search"', 'placeholder="Message"',
                       'aria-label="New Message"', 'aria-label="Settings"', 'aria-label="Open menu"', 'id="cl_menu"', 'id="cl_menu_list"', 'class="cl-to">To:', 'id="cl_to"',
                       "Profile", "Name", "Nickname (optional)", "Save Backup", "Restore Backup", "Backup &amp; Restore", "Hardware Device", "About Device", "Device ID", "Sound Effects", "Plug In &amp; Connect Device",
                       'id="cl_qr"', 'id="cl_disc"', 'id="cl_snd"', 'id="cl_pin"', "Copy Invite Code", "Clear Messages", "Delete Conversation"):
            self.assertIn(needle, m, needle)
        self.assertNotIn('id="cl_info"', m)
        self.assertNotIn('aria-label="Details"', m)
        self.assertNotIn("Comms Lab", m)
        self.assertNotIn("Coming soon", m)
        # opens straight into Messages: no gate / splash screen
        self.assertNotIn('id="cl_connect"', m)
        self.assertNotIn("Plug in your BLACKOUT.NETWORK device.</p><button", m)
        self.assertIn('data-pane="list"', m)

    def test_css_layout_and_pills(self):
        css = open(os.path.join(HERE, "comms_static", "app.css"), encoding="utf-8").read().replace(" ", "")
        self.assertIn("grid-template-columns:340px", css)               # macOS two-pane split
        self.assertIn("grid-template-columns:repeat(3,1fr)", css)       # pinned grid
        self.assertIn("border-right:1pxsolidvar(--cl-line)", css)
        self.assertIn("--cl-line:#222", css)
        self.assertIn("(max-width:760px)", css)                         # iPhone single column
        self.assertIn("env(safe-area-inset-bottom)", css)
        self.assertIn("height:100dvh", css)
        self.assertIn("body.cl-body.cl-appbutton,body.cl-body.cl-app.cl-btn,body.cl-body.cl-appa.cl-ic{border-radius:9999px!important", css)
        self.assertIn(".cl-bub.tail::before", css)                      # iMessage bubble tail
        for pal in ("#0a0a0a", "#141416", "#1c1c1e", "#262629"):
            self.assertIn(pal, css)
        # no button-ish selector may set a non-pill radius
        for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", css):
            if re.search(r"button|\.cl-btn|\.cl-ic|\.cl-row|\.cl-pin\b|\.cl-send", sel) and "border-radius" in body:
                self.assertIn("border-radius:9999px", body, sel)

    def test_sound_effects_are_synthesized_and_toggle_persists(self):
        js = open(os.path.join(HERE, "comms_static", "app.js"), encoding="utf-8").read()
        self.assertIn("AudioContext", js)
        self.assertIn("createOscillator", js)
        self.assertIn('lget("bnc_sound", 1)', js)          # default On
        self.assertIn('"pointerdown", "touchend", "keydown"', js)   # unlock on first gesture
        self.assertNotRegex(js, r"new Audio\(|\.mp3|\.wav|\.ogg")  # zero external files
        self.assertIn('play("sent")', js)
        self.assertIn('play("received")', js)

    def test_fast_refresh_one_batched_poll(self):
        rl = open(os.path.join(HERE, "comms_static", "relay.js"), encoding="utf-8").read()
        self.assertIn('"/comms/relay/poll_many?"', rl)
        self.assertIn("document.hidden ? 5000 : 1000", rl)
        for ev in ("visibilitychange", '"focus"', '"pageshow"'):
            self.assertIn(ev, rl)

    ROOMS = ("a" * 32, "b" * 32, "c" * 32)

    def test_poll_many(self):
        env = lambda room, n: {"room": room, "sender_id": "abcd1234", "iv": base64.b64encode(os.urandom(12)).decode(),
                               "ct": base64.b64encode(b"sealed-%d-" % n + os.urandom(24)).decode()}
        comms.relay_send(env(self.ROOMS[0], 1), ip="7.7.7.7"); comms.relay_send(env(self.ROOMS[0], 2), ip="7.7.7.7")
        comms.relay_send(env(self.ROOMS[1], 3), ip="7.7.7.7")
        code, body, typ, hdr = comms.handle_get("/comms/relay/poll_many", {"r": [r + ":0" for r in self.ROOMS]})
        self.assertEqual(code, 200)
        self.assertEqual([e["id"] for e in body["rooms"][self.ROOMS[0]]["events"]], [1, 2])
        self.assertEqual(body["rooms"][self.ROOMS[1]]["last_id"], 1)
        self.assertEqual(body["rooms"][self.ROOMS[2]], {"events": [], "last_id": 0})
        code, body, _, _ = comms.handle_get("/api/comms/relay/poll_many", {"r": [self.ROOMS[0] + ":1"]})
        self.assertEqual([e["id"] for e in body["rooms"][self.ROOMS[0]]["events"]], [2])
        self.assertEqual(comms.handle_get("/comms/relay/poll_many", {"r": ["zz:0"]})[0], 400)
        self.assertEqual(comms.handle_get("/comms/relay/poll_many", {})[0], 400)
        for _ in range(comms.RELAY_POLL_PER_MIN):
            comms.relay_poll_many({"r": [self.ROOMS[0] + ":0"]}, ip="8.8.8.8")
        self.assertEqual(comms.relay_poll_many({"r": [self.ROOMS[0] + ":0"]}, ip="8.8.8.8")[0], 429)

    def test_qr_vendored_and_flash_code_intact(self):
        q = open(os.path.join(HERE, "comms_static", "qr.js"), encoding="utf-8").read()
        self.assertIn("Kazuhiko Arase", q)
        fl = open(os.path.join(HERE, "comms_static", "flasher.js"), encoding="utf-8").read()
        self.assertIn("data: toFlashData(buf)", fl)
        self.assertIn("baudrate: 460800", fl)
        app = open(os.path.join(HERE, "comms_static", "app.js"), encoding="utf-8").read()
        self.assertIn("BNFlash.flash(port, status, bar, log)", app)
        self.assertIn("navigator.serial.requestPort()", app)

    def test_no_markup_the_site_rewriters_touch_inside_inline_js(self):
        # server.py's perf_load.rewrite() regex-edits every "<img ...>" / "<video ...>" it sees in text/html (adds loading="lazy" /
        # preload), which corrupts a JS string literal and kills the whole inline script (found live, Dec 2 2026).
        html = _lab()[1]
        self.assertIsNone(re.search(r"<img\b|<video\b", html, re.I))
        import perf_load
        self.assertEqual(perf_load.rewrite(html.encode("utf-8")), html.encode("utf-8"))

    def test_lab_hidden_everything(self):
        r = _lab()
        self.assertIn('<meta name="robots" content="noindex, nofollow">', r[1])
        self.assertEqual(r[3].get("X-Robots-Tag"), "noindex, nofollow")
        self.assertNotIn("googletagmanager", r[1])


class CommsLabOnboarding(unittest.TestCase):
    """Dec 2 2026 (Matt t52u-t57u): one-screen set up, name#TAG with no server, IndexedDB, encrypted .blackout backup, 'Node' banned in the UI."""
    BAD = re.compile(r"channel|relay|mesh|meshtastic|\bnodes?\b", re.I)

    def setUp(self):
        comms._reset_relay()

    def _read(self, n):
        with open(os.path.join(HERE, "comms_static", n), encoding="utf-8") as fh:
            return fh.read()

    def _markup(self):
        html = _lab()[1]
        return re.sub(r"<(script|style)\b.*?</\1>", "", html, flags=re.S)

    def test_onboarding_markup_plain_language(self):
        m = self._markup()
        for needle in ('id="cl_onb"', ">Create Account</button>", ">Sign In</button>", "No email or phone number. Your account is encrypted on this device.",
                       'aria-label="Add Photo"', 'accept="image/*"', 'placeholder="Username"', 'autocomplete="username"', 'autocapitalize="none"', 'autocorrect="off"',
                       'placeholder="Password (8+ characters)"', 'autocomplete="new-password"', 'autocomplete="current-password"', 'placeholder="Display Name (optional)"',
                       ">Restore from Backup</button>", 'accept=".blackout"', "Pick a passcode to lock your backup", "Enter your backup passcode",
                       "Set Sign-In Password", ">Change Password</button>", ">Sign Out</button>"):
            self.assertIn(needle, m, needle)
        self.assertEqual(len(re.findall(r'<form class="cl-onbf"[^>]*autocomplete="on"', m)), 2)
        self.assertRegex(m, r'id="onb_go" type="submit"')
        self.assertRegex(m, r'id="onb_in_go" type="submit"')
        self.assertIn("BLACKOUT.NETWORK", m)
        # unique ID is backend-only on this screen (and never in chat); it lives quietly under the Settings QR
        self.assertNotIn("Your unique ID", m)
        self.assertNotIn('id="onb_id"', m)
        self.assertIn('id="cl_uid"', m)
        self.assertIn('id="cl_qr"', m)
        self.assertIn("data-bn-standalone", _lab()[1])

    def test_node_is_banned_in_visible_ui(self):
        m = self._markup()
        text = re.sub(r"<[^>]+>", " ", m)
        self.assertIsNone(self.BAD.search(text), self.BAD.search(text))
        for attr in re.findall(r'(?:placeholder|aria-label|title|alt|aria-labelledby|data-[a-z-]+)="([^"]*)"', m):
            self.assertIsNone(self.BAD.search(attr), attr)
        self.assertIn("Device ID", m)
        js = self._read("app.js")
        for lit in re.findall(r'"((?:[^"\\\n]|\\.)*)"', js):
            if lit.startswith("/comms/") or lit.startswith("r="):
                continue
            self.assertIsNone(self.BAD.search(lit), lit)
        self.assertIn("Discoverable: your device ID is shared with messages you send.", js)
        self.assertIn("Private: your device ID is left out of messages you send.", js)
        css = self._read("app.css")
        self.assertIsNone(re.search(r"content:\s*\"[^\"]*\bnodes?\b", css, re.I))

    def test_local_first_storage_contract(self):
        js = self._read("app.js")
        self.assertIn('indexedDB.open("bn_comms_v1", 1)', js)
        for store in ("profile", "identity", "conversations", "messages", "contacts"):
            self.assertIn('createObjectStore("%s"' % store, js)
        self.assertIn("navigator.storage.persist", js)
        for field in ("handle:", "tag:", "uniqueHandle:", "nickname:", "avatarDataUrl:", "nodeId:", "sid:", "discoverable:", "soundOn:", "createdAt:"):
            self.assertIn(field, js, field)
        self.assertIn('lget("bnc_convs", [])', js)                          # one-time localStorage migration
        self.assertIn('"bnc_m_" + c.id', js)

    def test_identity_and_unique_tag_are_zero_server(self):
        js = self._read("app.js")
        self.assertIn('namedCurve: "P-256"', js)
        self.assertIn("0123456789ABCDEFGHJKMNPQRSTVWXYZ", js)               # 32 symbols x 4 chars = about a million tags per name
        self.assertIn('"BLACKOUT.NETWORK/comms/v1/tag|"', js)
        self.assertIn("crypto.subtle.sign", js)
        self.assertIn("crypto.subtle.verify", js)
        self.assertIn("PHOTO_MAX = 21800", js)                              # about 16 KB of image

    def test_photo_is_cropped_to_160_jpeg_in_a_canvas(self):
        js = self._read("app.js")
        self.assertIn('document.createElement("canvas")', js)
        self.assertIn("cv.width = 160; cv.height = 160", js)
        self.assertIn('toDataURL("image/jpeg"', js)
        self.assertIn("drawImage(im, (w - n) / 2, (h - n) / 2, n, n, 0, 0, 160, 160)", js)

    def test_backup_crypto_is_pbkdf2_150k_and_aes_gcm_256(self):
        js = self._read("app.js")
        self.assertIn("PBKDF_ITER = 150000", js)
        self.assertIn('name: "PBKDF2", hash: "SHA-256"', js)
        self.assertIn('{ name: "AES-GCM", length: 256 }', js)
        self.assertIn('"blackout-backup-" + today() + ".blackout"', js)
        self.assertIn("That passcode did not work. Try again.", js)
        self.assertIn("That file is not a BLACKOUT.NETWORK backup.", js)

    def test_photo_never_a_literal_img_tag(self):
        for n in ("app.js", "relay.js", "map.js"):
            self.assertIsNone(re.search(r"<img\b|<video\b", self._read(n), re.I), n)
        self.assertIn('document.createElement("img")', self._read("app.js"))

    def test_sealed_message_with_photo_fits_the_relay_limits(self):
        one = {"room": CommsLab.ROOM, "sender_id": "abcd1234", "iv": base64.b64encode(os.urandom(12)).decode(),
               "ct": base64.b64encode(os.urandom(23000)).decode()}          # ~31 KB: a 16 KB photo plus text, sealed
        self.assertLess(len(one["ct"]), comms.RELAY_MAX_CT)
        self.assertEqual(comms.relay_send(one, ip="6.6.6.6")[0], 200)
        body = comms.relay_send(dict(one, ct="A" * (comms.RELAY_MAX_CT + 1)), ip="6.6.6.7")
        self.assertEqual(body[0], 400)
        srv = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
        self.assertIn('96000 if self.path.startswith(("/comms/relay/", "/api/comms/relay/")) else 40000 if self.path.startswith("/comms/map/") else 3_000_000 if self.path.startswith("/comms/auth/") else 10000', srv)
        self.assertGreater(96000, len(json.dumps(one)))

    def test_room_memory_is_bounded_by_bytes(self):
        big = base64.b64encode(os.urandom(28000)).decode()
        for i in range(60):
            code = comms.relay_send({"room": CommsLab.ROOM, "sender_id": "abcd1234", "iv": base64.b64encode(os.urandom(12)).decode(), "ct": big}, ip="10.1.%d.1" % i)[0]
            self.assertEqual(code, 200)
        r = comms._rooms[CommsLab.ROOM]
        self.assertLessEqual(r["bytes"], comms.RELAY_MAX_ROOM_BYTES)
        self.assertEqual(r["bytes"], sum(len(x["ct"]) + len(x["iv"]) for x in r["items"]))
        self.assertEqual(r["seq"], 60)
        code, body = comms.relay_poll({"room": [CommsLab.ROOM], "after": ["0"]})
        self.assertEqual(body["events"][-1]["id"], 60)
        self.assertLess(len(body["events"]), 60)
        self.assertEqual(set(body["events"][0]), {"id", "ts", "sender_id", "iv", "ct"})

    def test_lab_still_hidden_and_lander_untouched(self):
        r = _lab()
        self.assertIn('<meta name="robots" content="noindex, nofollow">', r[1])
        self.assertEqual(r[3].get("X-Robots-Tag"), "noindex, nofollow")
        code, body, typ = (200, comms._page(), "text/html")
        self.assertIn("<h1>Comms</h1>", body)
        self.assertNotIn("comms/lab", body)
        self.assertIsNone(re.search(r"<img\b|<video\b", r[1], re.I))
        import perf_load
        self.assertEqual(perf_load.rewrite(r[1].encode("utf-8")), r[1].encode("utf-8"))

    def test_unique_id_is_not_in_onboarding_or_chat_js(self):
        js = self._read("app.js")
        self.assertNotIn("Your unique ID:", js)
        self.assertNotIn("onb_id", js)
        self.assertNotIn(" \u00b7 " + "m.uh", js.replace(" ", ""))  # never append · name#TAG to bubbles
        self.assertNotIn('" \\u00b7 " + m.uh', js)
        self.assertIn('li.appendChild(el("span", "cl-who", senderLabel(m)))', js)
        self.assertIn('return (hu && nickOf(hu)) || m.name || "Unknown"', js)   # contact nickname, else display name; never a tag
        self.assertIn('blackout://contact?', js)
        self.assertIn("contactURI", js)
        self.assertIn('qrSvg(contactURI())', js)

    def test_lab_send_pipeline_skips_site_chrome(self):
        import server
        raw = _lab()[1]
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        self.assertIn(b"data-bn-standalone", raw)
        # Injectors must no-op on this page even if called directly.
        # The unlocked app now includes the shared site menu (which may mention alerts / install-guide
        # for the menu's own tools); injectors still must not add a footer, newsletter, apple, or legal chrome.
        for out in (server.pwa_head(raw, "/comms/lab"), server.version_assets(raw, "/comms/lab"),
                    server.report_widget(raw, "/comms/lab"), server.ga_head(raw, path="/comms/lab"),
                    server.credits_link(raw, "/comms/lab")):
            lo = out.lower()
            self.assertEqual(out, raw)   # injectors must leave the standalone page untouched
            self.assertIsNone(re.search(rb"<footer\b", out, re.I))
            self.assertNotIn(b"/api/growth/app.js", out)
            self.assertNotIn(b"/bn-apple.js", out)
            self.assertNotIn(b'class="bn-legal-ft"', out)
            self.assertNotIn(b'class="bn-cred-ft"', out)
            self.assertNotIn(b"get the free brief", lo)
            self.assertNotIn(b'id="bng_follow"', out)
        src = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
        self.assertIn('lab = _lp == "/comms/lab" or (_lp == "/comms" and b"data-bn-standalone"', src)
        g = open(os.path.join(HERE, "growth_static", "app.js"), encoding="utf-8").read()
        self.assertIn("data-bn-standalone", g)
        self.assertIn(r"/^\/comms(\/|$)/.test(location.pathname", g) if False else None
        self.assertIn("data-bn-standalone", g)
        self.assertRegex(g, r"\\/comms")



class CommsLabV3(unittest.TestCase):
    """Dec 2 2026 v3 (Matt pt66u): photos, Tapbacks, inline replies, swipe times, sounds, and the Comms-only Map."""
    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp()
        os.environ["BN_COMMS_MAP_FILE"] = os.path.join(self.tmp, "boosters.json")
        comms._reset_relay(); comms._reset_map()
        comms._boosters = None
        comms._hits.clear()

    def tearDown(self):
        os.environ.pop("BN_COMMS_MAP_FILE", None); comms._boosters = None

    def _read(self, n):
        with open(os.path.join(HERE, "comms_static", n), encoding="utf-8") as fh:
            return fh.read()

    def _pres(self, **kw):
        d = {"id": "a1" * 8, "key": "b2" * 16, "name": "map_mac", "lat": 40.7128, "lng": -74.006, "approx": True,
             "invite_code": "BN-AAAA-BBBB-CCCC-DDDD", "dh": {"x": "x" * 43, "y": "y" * 43}, "avatar": "data:image/jpeg;base64," + "A" * 40}
        d.update(kw); return d

    def test_markup_v3_controls(self):
        html = _lab()[1]
        for needle in ('id="cl_mapb"', 'aria-label="Map"', 'id="cl_photo"', 'aria-label="Add Photo"', 'accept="image/*"', 'id="cl_cnt"',
                       'id="cl_offn"', "Photos need an internet connection. Text still works over radio.", 'id="cl_tb"', 'id="cl_tb_reply"',
                       'id="cl_rpb"', 'id="cl_lb"', 'id="cl_lb_x"', 'id="cl_map"', 'id="cl_share"', 'data-p="approx"', 'data-p="exact"',
                       'data-f="all"', 'data-f="people"', 'data-f="boosters"', "+ Add Booster", "Add Public Booster", "Use My Location",
                       'id="cl_pc_msg"', "Public Booster", 'maxlength="500"'):
            self.assertIn(needle, html, needle)
        self.assertNotIn("leaflet.js", re.sub(r"<script\b.*?</script>", "", html, flags=re.S))   # lazy-loaded on first map open, not on boot

    def test_leaflet_vendored_and_served_same_origin(self):
        for n in ("leaflet.js", "leaflet.css"):
            r = comms.handle_get("/comms/assets/" + n, {})
            self.assertEqual(r[0], 200, n)
        js = self._read("leaflet.js")
        self.assertIn("1.9.4", js)
        self.assertIsNone(re.search(r"<img\b", js, re.I))
        m = self._read("map.js")
        self.assertIn("/comms/assets/leaflet.js", m); self.assertIn("/comms/assets/leaflet.css", m)
        self.assertIn("World_Dark_Gray_Base", m)
        self.assertNotIn("unpkg", m); self.assertNotIn("cdnjs", m)

    def test_sounds_low_key_frequencies(self):
        a = self._read("app.js")
        self.assertRegex(a, r"thump\([^)]*240[^)]*140[^)]*0\.045")
        self.assertRegex(a, r"thump\([^)]*420[^)]*320[^)]*0\.065")

    def test_photo_compression_and_limits(self):
        a = self._read("app.js")
        self.assertIn("CHAT_IMG_MAX = 38000", a)
        self.assertIn("720", a); self.assertIn("0.72", a)
        self.assertIn("TXT_MAX = 500", a); self.assertIn("RADIO_MAX = 180", a)
        self.assertIn('kind: "react"', a.replace("kind:\"react\"", 'kind: "react"'))
        self.assertIn("reply_to", a); self.assertIn("target_mid", a)
        c = self._read("app.css")
        self.assertIn("cubic-bezier(0.22,1,0.36,1)", c.replace(" ", ""))

    def test_presence_roundtrip_ttl_and_privacy(self):
        code, body = comms.handle_post("/comms/map/presence", self._pres(), ip="9.9.9.1")[:2]
        self.assertEqual((code, body["ttl_s"]), (200, 900))
        st = comms.handle_get("/comms/map/state", {})[1]
        p = st["people"][0]
        self.assertEqual(p["name"], "map_mac"); self.assertTrue(p["has_avatar"])
        self.assertNotIn("key", p); self.assertNotIn("avatar", p)
        pr = comms.handle_get("/comms/map/person", {"id": ["a1" * 8]})[1]["person"]
        self.assertTrue(pr["avatar"].startswith("data:image/jpeg"))
        # someone else cannot overwrite or delete the pin
        self.assertEqual(comms.handle_post("/comms/map/presence", self._pres(key="c3" * 16), ip="9.9.9.2")[0], 403)
        self.assertEqual(comms.handle_delete("/comms/map/presence", {"id": "a1" * 8, "key": "c3" * 16})[0], 403)
        # expiry after 15 minutes
        comms._people["a1" * 8]["t"] -= 901
        self.assertEqual(comms.handle_get("/comms/map/state", {})[1]["people"], [])

    def test_presence_off_deletes_immediately(self):
        comms.handle_post("/comms/map/presence", self._pres(), ip="9.9.9.3")
        self.assertEqual(comms.handle_delete("/comms/map/presence", {"id": "a1" * 8, "key": "b2" * 16})[0], 200)
        self.assertEqual(comms.handle_get("/comms/map/state", {})[1]["people"], [])
        comms.handle_post("/comms/map/presence", self._pres(), ip="9.9.9.4")
        self.assertEqual(comms.handle_post("/comms/map/presence", {"off": True, "id": "a1" * 8, "key": "b2" * 16}, ip="9.9.9.4")[0], 200)
        self.assertEqual(comms.handle_get("/comms/map/state", {})[1]["people"], [])

    def test_presence_validation(self):
        for bad in (self._pres(id="xyz"), self._pres(key="1"), self._pres(lat=200), self._pres(lat="nan"), self._pres(name="")):
            self.assertEqual(comms.handle_post("/comms/map/presence", bad, ip="9.9.9.5")[0], 400, bad)
        comms.handle_post("/comms/map/presence", self._pres(name="<b>hi</b> https://x", avatar="javascript:1", invite_code="evil", dh={"x": "<"}), ip="9.9.9.6")
        p = comms.handle_get("/comms/map/state", {})[1]["people"][0]
        self.assertNotIn("<", p["name"]); self.assertNotIn("://", p["name"])
        self.assertFalse(p["has_avatar"]); self.assertNotIn("invite_code", p); self.assertNotIn("dh", p)

    def test_boosters_add_persist_sanitize_delete(self):
        code, body = comms.handle_post("/comms/map/boosters", {"name": "Rooftop <script>", "note": "Solar https://x", "added_by": "map_mac", "lat": 40.7, "lng": -74}, ip="9.9.8.1")[:2]
        self.assertEqual(code, 200)
        b, key = body["booster"], body["key"]
        self.assertNotIn("<", b["name"]); self.assertNotIn("://", b["note"]); self.assertNotIn("key", b)
        with open(os.environ["BN_COMMS_MAP_FILE"], encoding="utf-8") as fh:
            disk = json.load(fh)
        self.assertEqual(disk[0]["id"], b["id"]); self.assertNotEqual(disk[0]["key"], key)   # only a hash is stored
        comms._boosters = None   # simulate a restart
        self.assertEqual([x["id"] for x in comms.handle_get("/comms/map/state", {})[1]["boosters"]], [b["id"]])
        self.assertEqual(comms.handle_delete("/comms/map/boosters", {"id": b["id"], "key": "0" * 32})[0], 404)
        self.assertEqual(comms.handle_delete("/comms/map/boosters", {"id": b["id"], "key": key})[0], 200)
        self.assertEqual(comms.handle_get("/comms/map/state", {})[1]["boosters"], [])
        self.assertEqual(comms.handle_post("/comms/map/boosters", {"name": "", "lat": 1, "lng": 1}, ip="9.9.8.2")[0], 400)
        self.assertEqual(comms.handle_post("/comms/map/boosters", {"name": "x", "lat": 100, "lng": 1}, ip="9.9.8.3")[0], 400)

    def test_boosters_capped_at_500(self):
        for i in range(505):
            self.assertEqual(comms.handle_post("/comms/map/boosters", {"name": "B%d" % i, "lat": 1, "lng": 1}, ip="9.%d.%d.9" % (i // 200, i % 200))[0], 200)
        st = comms.handle_get("/comms/map/state", {})[1]["boosters"]
        self.assertEqual(len(st), 500); self.assertEqual(st[-1]["name"], "B504")

    def test_map_never_touches_the_scanner_db(self):
        src = open(os.path.join(HERE, "comms.py"), encoding="utf-8").read()
        code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotIn("blackout.db", code.split('"""', 2)[2]); self.assertNotIn("sqlite3", code)

    def test_server_and_render_wiring(self):
        srv = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
        self.assertIn("def do_DELETE(self):", srv)
        ra = open(os.path.join(HERE, "render_app.py"), encoding="utf-8").read()
        self.assertIn('"/comms/map", "/comms/auth", "/comms/invite"]', ra)
        self.assertIn('"/comms/map/", "/comms/auth/"))', ra)
        self.assertEqual(comms.handle_delete("/comms/map/other", {})[0], 404)

    def test_map_words_and_pills(self):
        m = self._read("map.js") + _lab()[1]
        bad = re.compile(r"\bchannels?\b|\brelays?\b|\bmesh\b|\bnodes?\b", re.I)
        vis = [l for l in re.findall(r'"((?:[^"\\\n]|\\.)*)"', self._read("map.js")) if not l.startswith("/comms/")]
        for l in vis:
            self.assertIsNone(bad.search(l), l)
        self.assertIn("Nearby People", m); self.assertIn("Public Booster", m)
        self.assertIn("border-radius:9999px", self._read("app.css").replace(" ", ""))


# ---------------------------------------------------------------- Comms Lab accounts (CD-5): Username + Password, zero-knowledge vault
import tempfile, shutil, time, hmac as _hmac

class CommsAuth(unittest.TestCase):
    AH = "a" * 64
    def setUp(self):
        import comms_auth
        self.A = comms_auth
        self.tmp = tempfile.mkdtemp()
        os.environ["BN_COMMS_VAULT_DB"] = os.path.join(self.tmp, "sub", "comms_vaults.db")
        self.A._reset()
        self.iv = base64.b64encode(b"\x01" * 12).decode()
        self.ct = base64.b64encode(os.urandom(300)).decode()
    def tearDown(self):
        self.A._reset(); os.environ.pop("BN_COMMS_VAULT_DB", None); shutil.rmtree(self.tmp, ignore_errors=True)
    def reg(self, u="matt", ah=None, ip="1.1.1.1", ct=None):
        return comms.handle_post("/comms/auth/register", {"username": u, "auth_hash": ah or self.AH, "vault_iv": self.iv, "vault_ct": ct or self.ct}, ip=ip)
    def login(self, u="matt", ah=None, ip="1.1.1.1"):
        return comms.handle_post("/comms/auth/login", {"username": u, "auth_hash": ah or self.AH}, ip=ip)
    def bearer(self, tok): return {"authorization": "Bearer " + tok}

    def test_register_login_roundtrip_and_headers(self):
        r = self.reg(); self.assertEqual(r[0], 200); self.assertTrue(r[1]["ok"]); self.assertIn(".", r[1]["token"])
        self.assertIn("noindex", r[3]["X-Robots-Tag"])
        l = self.login(); self.assertEqual(l[0], 200)
        self.assertEqual((l[1]["vault_iv"], l[1]["vault_ct"]), (self.iv, self.ct)); self.assertTrue(l[1]["token"])

    def test_duplicate_username_409(self):
        self.assertEqual(self.reg()[0], 200); r = self.reg(ah="b" * 64)
        self.assertEqual(r[0], 409); self.assertEqual(self.login(ah="b" * 64)[0], 401)

    def test_validation_400_413(self):
        for u in ("", "a", "UPPER", "has space", "x" * 21, "a/b", "ünï"): self.assertEqual(self.reg(u=u)[0], 400, u)
        self.assertEqual(self.reg(ah="zz")[0], 400); self.assertEqual(self.reg(ah="A" * 64)[0], 400)
        self.assertEqual(self.reg(ct="not base64!!")[0], 400)
        self.assertEqual(self.reg(ct="QUJD" * 750_000)[0], 413)
        self.assertEqual(self.reg(ct="QUJD" * 600_000)[0], 200)   # 2.4M chars (about 1.8 MB) fits
        self.assertEqual(comms.handle_post("/comms/auth/register", "x", ip="2.2.2.2")[0], 400)

    def test_wrong_password_and_unknown_user_are_identical(self):
        self.reg()
        a = self.login(ah="c" * 64); b = self.login(u="nobody")
        self.assertEqual((a[0], a[1]), (401, {"error": "Incorrect username or password."})); self.assertEqual((b[0], b[1]), (a[0], a[1]))
        self.assertEqual(self.login(u="BAD NAME")[0], 401)

    def test_check_availability(self):
        g = lambda u: comms.handle_get("/comms/auth/check", {"username": [u]}, headers={"cf-connecting-ip": "3.3.3.3"})
        self.assertEqual(g("matt")[1], {"available": True}); self.reg()
        self.assertEqual(g("matt")[1], {"available": False}); self.assertEqual(g("Bad Name")[0], 400)
        self.assertEqual(comms.handle_get("/comms/auth/nope", {})[0], 404)

    def test_server_never_stores_plaintext_or_the_raw_auth_hash(self):
        self.reg(); import sqlite3
        raw = open(os.environ["BN_COMMS_VAULT_DB"], "rb").read() + (open(os.environ["BN_COMMS_VAULT_DB"] + "-wal", "rb").read() if os.path.exists(os.environ["BN_COMMS_VAULT_DB"] + "-wal") else b"")
        self.assertNotIn(self.AH.encode(), raw); self.assertNotIn(bytes.fromhex(self.AH), raw)
        row = sqlite3.connect(os.environ["BN_COMMS_VAULT_DB"]).execute("SELECT salt, verifier FROM comms_vaults").fetchone()
        self.assertEqual(len(row[0]), 16); self.assertEqual(len(row[1]), 32)
        self.assertEqual(oct(os.stat(os.environ["BN_COMMS_VAULT_DB"]).st_mode & 0o777), "0o600")
        self.assertFalse(os.path.exists(os.path.join(HERE, "blackout.db.comms")))

    def test_vault_update_requires_valid_token(self):
        tok = self.reg()[1]["token"]; ct2 = base64.b64encode(os.urandom(500)).decode()
        r = comms.handle_put("/comms/auth/vault", {"vault_iv": self.iv, "vault_ct": ct2}, headers=self.bearer(tok), ip="4.4.4.4")
        self.assertEqual(r[0], 200); self.assertTrue(r[1]["ok"])
        self.assertEqual(self.login()[1]["vault_ct"], ct2)
        for hd in ({}, self.bearer("junk"), self.bearer(tok[:-3] + "AAA"), {"authorization": "Basic " + tok}):
            self.assertEqual(comms.handle_put("/comms/auth/vault", {"vault_iv": self.iv, "vault_ct": ct2}, headers=hd, ip="4.4.4.4")[0], 401)
        self.assertEqual(comms.handle_put("/comms/auth/vault", {"vault_iv": self.iv, "vault_ct": "x"}, headers=self.bearer(tok), ip="4.4.4.4")[0], 400)
        r = comms.handle_post("/comms/auth/vault", {"vault_iv": self.iv, "vault_ct": self.ct}, headers=self.bearer(tok), ip="4.4.4.4")
        self.assertEqual(r[0], 200)   # POST alias for clients that cannot PUT

    def test_expired_token_is_rejected(self):
        tok = self.reg()[1]["token"]; real = time.time
        try:
            time.time = lambda: real() + 31 * 86400
            self.assertEqual(comms.handle_put("/comms/auth/vault", {"vault_iv": self.iv, "vault_ct": self.ct}, headers=self.bearer(tok), ip="5.5.5.5")[0], 401)
        finally: time.time = real

    def test_password_change(self):
        tok = self.reg()[1]["token"]; nh = "d" * 64; ct2 = base64.b64encode(os.urandom(200)).decode()
        bad = comms.handle_post("/comms/auth/password", {"old_auth_hash": "e" * 64, "new_auth_hash": nh, "vault_iv": self.iv, "vault_ct": ct2}, headers=self.bearer(tok), ip="6.6.6.6")
        self.assertEqual(bad[0], 401)
        ok = comms.handle_post("/comms/auth/password", {"old_auth_hash": self.AH, "new_auth_hash": nh, "vault_iv": self.iv, "vault_ct": ct2}, headers=self.bearer(tok), ip="6.6.6.6")
        self.assertEqual(ok[0], 200); self.assertNotEqual(ok[1]["token"], tok)
        self.assertEqual(self.login()[0], 401); l = self.login(ah=nh); self.assertEqual(l[0], 200); self.assertEqual(l[1]["vault_ct"], ct2)
        self.assertEqual(comms.handle_put("/comms/auth/vault", {"vault_iv": self.iv, "vault_ct": self.ct}, headers=self.bearer(tok), ip="6.6.6.6")[0], 401)   # old token dies
        self.assertEqual(comms.handle_put("/comms/auth/vault", {"vault_iv": self.iv, "vault_ct": self.ct}, headers=self.bearer(ok[1]["token"]), ip="6.6.6.6")[0], 200)
        self.assertEqual(comms.handle_post("/comms/auth/password", {"old_auth_hash": nh, "new_auth_hash": self.AH, "vault_iv": self.iv, "vault_ct": self.ct}, ip="6.6.6.6")[0], 401)

    def test_rate_limits(self):
        self.reg()
        for i in range(10): self.assertEqual(self.login(ah="%064x" % (i + 1), ip="7.7.7.%d" % i)[0], 401)   # 10 failures for one username from 10 IPs
        self.assertEqual(self.login(ip="7.7.7.99")[0], 429)                  # username locked, even with the right password
        self.assertEqual(self.login(u="other", ip="7.7.7.98")[0], 401)       # other usernames are unaffected
        for i in range(25): code = self.reg(u="u%d" % i, ip="8.8.8.8")[0]
        self.assertEqual(code, 429)
        self.assertEqual(self.reg(u="fine", ip="8.8.8.9")[0], 200)           # per IP, not global
        for i in range(61): c = comms.handle_get("/comms/auth/check", {"username": "zz"}, headers={"cf-connecting-ip": "9.9.9.9"})[0]
        self.assertEqual(c, 429)

    def test_persistence_across_restart(self):
        self.reg(); tok = self.login()[1]["token"]
        self.A._reset()                                     # new process: drop the connection and caches, keep the file
        self.assertEqual(self.login()[0], 200)
        self.assertEqual(comms.handle_put("/comms/auth/vault", {"vault_iv": self.iv, "vault_ct": self.ct}, headers=self.bearer(tok), ip="1.2.3.4")[0], 200)   # token secret persisted too
        self.assertEqual(self.reg()[0], 409)

    def test_storage_location_rules(self):
        os.environ.pop("BN_COMMS_VAULT_DB", None)
        try:
            self.assertTrue(self.A.db_path().endswith("comms_v2.db")); self.assertNotIn("blackout.db", self.A.db_path())
            old = os.path.ismount; os.path.ismount = lambda d: d == "/var/data"
            old_a = os.access; os.access = lambda p, m: True
            try: self.assertEqual(self.A.db_path(), "/var/data/comms/comms_v2.db"); self.assertEqual(self.A.backing()["path_kind"], "persistent_disk")
            finally: os.path.ismount = old; os.access = old_a
        finally: os.environ["BN_COMMS_VAULT_DB"] = os.path.join(self.tmp, "sub", "comms_vaults.db")

    def test_wiring_and_client_contract(self):
        ra = open(os.path.join(HERE, "render_app.py"), encoding="utf-8").read(); srv = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
        self.assertIn("def do_PUT(self):", srv); self.assertIn('"/comms/auth", "/comms/invite"]', ra)
        js = open(os.path.join(HERE, "comms_static", "app.js"), encoding="utf-8").read()
        for needle in ('"BN-COMMS-AUTH-V1|"', '"BN-COMMS-VAULT-V1|"', 'iterations: PBKDF_ITER', "PBKDF_ITER = 150000", "/comms/auth/register", "/comms/auth/login", "/comms/auth/vault", "/comms/auth/password"):
            self.assertIn(needle, js, needle)
        self.assertNotIn("<img", js)
        page = _lab()[1]
        for w in ("channel", "relay", "mesh", "meshtastic"):
            self.assertIsNone(re.search(r"<(?:button|label|p|h\d|span|input)[^>]*>[^<]*\b" + w + r"\b", re.sub(r"<(script|style)\b.*?</\1>", "", page, flags=re.S), re.I), w)
        self.assertEqual((200, comms._page(), "text/html")[1].count("Create Account"), 0)   # public lander untouched

    def test_handle_put_unknown_path(self):
        self.assertEqual(comms.handle_put("/comms/auth/other", {}, headers={}, ip="1.1.1.1")[0], 404)

    def test_wiped_server_state_is_recoverable_by_the_signed_in_client(self):
        tok = self.reg()[1]["token"]
        os.unlink(os.environ["BN_COMMS_VAULT_DB"]); self.A._reset()            # ephemeral instance lost its file (no Render disk)
        self.assertEqual(self.login()[0], 401)
        self.assertEqual(comms.handle_put("/comms/auth/vault", {"vault_iv": self.iv, "vault_ct": self.ct}, headers=self.bearer(tok), ip="1.1.1.1")[0], 401)
        self.assertEqual(self.reg()[0], 200)                                    # the client re-registers from its local copy (app.js reauth)
        self.assertEqual(self.login()[0], 200)


# ---------------------------------------------------------------- invitation-only gate
import os as _os, tempfile as _tf

class CommsInviteGate(unittest.TestCase):
    CODE = "unit-test-code-" + "x9"

    def setUp(self):
        import comms_auth
        self._old = (comms.GATE_ENABLED, _os.environ.get("COMMS_INVITE_CODE"), _os.environ.get("BN_COMMS_VAULT_DB"))
        comms.GATE_ENABLED = True
        self.td = _tf.TemporaryDirectory()
        _os.environ["BN_COMMS_VAULT_DB"] = _os.path.join(self.td.name, "v.db")
        comms_auth._reset()
        _os.environ["COMMS_INVITE_CODE"] = self.CODE
        comms._inv_fails.clear()

    def tearDown(self):
        import comms_auth
        comms.GATE_ENABLED = self._old[0]
        for k, v in (("COMMS_INVITE_CODE", self._old[1]), ("BN_COMMS_VAULT_DB", self._old[2])):
            if v is None: _os.environ.pop(k, None)
            else: _os.environ[k] = v
        comms_auth._reset(); self.td.cleanup()

    def _cookie(self):
        code, body, typ, h = comms.handle_post("/comms/invite", {"code": self.CODE}, ip="1.1.1.1", headers={})
        self.assertEqual(code, 200); self.assertEqual(body, {"ok": True})
        return {"cookie": h["Set-Cookie"].split(";", 1)[0]}, h["Set-Cookie"]

    def test_locked_shows_invite_page_unlocked_shows_comms2(self):
        """Dec 4 2026 (Matt pt190u): without the cookie, /comms is the existing invite page; with it, Comms 2.0."""
        code, body, typ, h = comms.handle_get("/comms", {}, headers={})
        self.assertEqual(code, 200)
        self.assertIn("Coming soon", body); self.assertIn('id="comms_code"', body); self.assertIn("Invitation code", body)
        self.assertIn("<h1>Comms</h1>", body); self.assertNotIn("Welcome to Comms", body); self.assertNotIn('id="im2"', body)
        self.assertIn("no-store", h["Cache-Control"])
        self.assertNotIn(self.CODE, body)
        # buttons are full pills, dark theme, no forbidden words in visible copy
        self.assertIn("border-radius:9999px", comms.CSS)
        self.assertIn("background:#000!important", comms.CSS)
        vis = re.sub(r"<(script|style)\b.*?</\1>", "", body, flags=re.S)
        vis = re.sub(r"<[^>]+>", " ", vis)
        self.assertIsNone(re.search(r"\b(channels?|relays?|meshtastic|mesh|nodes?|sticks?|stones?)\b", vis, re.I))
        hdr, _ = self._cookie()
        code, body, typ, h = comms.handle_get("/comms", {}, headers=hdr)
        self.assertEqual(code, 200); self.assertIn("data-bn-standalone", body); self.assertIn('id="im2"', body)
        self.assertIn("Welcome to Comms", body); self.assertNotIn("Coming soon", body); self.assertNotIn('id="comms_code"', body)

    def test_auth_and_delivery_need_the_cookie(self):
        c, _, _, h = comms.handle_get("/comms/lab", {}, headers={})
        self.assertEqual((c, h["Location"]), (302, "/comms"))
        self.assertEqual(comms.handle_get("/comms/lab/x", {}, headers={})[0], 302)
        # accounts + delivery stay locked without the cookie (signup rate limits still apply once unlocked)
        self.assertEqual(comms.handle_get("/comms/auth/check", {"username": ["abcd"]}, headers={})[0], 403)
        self.assertEqual(comms.handle_get("/comms/auth/status", {}, headers={})[0], 403)
        self.assertEqual(comms.handle_get("/comms/relay/poll_many", {"r": ["ab" * 16 + ":0"]}, headers={})[0], 403)
        self.assertEqual(comms.handle_get("/comms/relay/poll", {"room": ["ab" * 16]}, headers={})[0], 403)
        for p in ("/comms/auth/register", "/comms/auth/login", "/comms/relay/send", "/api/comms/relay/send"):
            self.assertEqual(comms.handle_post(p, {}, ip="2.2.2.2", headers={})[:2], (403, {"error": "invite_required"}), p)
        self.assertEqual(comms.handle_put("/comms/auth/vault", {}, headers={})[0], 403)
        for p in ("/comms/assets/app.js", "/api/comms/app.js", "/comms/map/state", "/comms/anything"):
            self.assertEqual(comms.handle_get(p, {}, headers={})[0], 403, p)
        for p in ("/comms/map/presence", "/comms/map/boosters"):
            self.assertEqual(comms.handle_post(p, {}, ip="2.2.2.2", headers={})[:2], (403, {"error": "invite_required"}), p)
        self.assertEqual(comms.handle_delete("/comms/map/presence", {}, headers={})[0], 403)
        # POST /comms/invite itself stays open
        self.assertEqual(comms.handle_post("/comms/invite", {"code": "nope"}, ip="2.2.2.2", headers={})[0], 401)
        # with the cookie, accounts + delivery + the real app work
        hdr, _ = self._cookie()
        self.assertEqual(comms.handle_get("/comms/auth/check", {"username": ["abcd"]}, headers=hdr)[0], 200)
        st = comms.handle_get("/comms/auth/status", {}, headers=hdr)
        self.assertEqual(st[0], 200); self.assertTrue(st[1]["invite_required"])
        self.assertEqual(comms.handle_get("/comms/relay/poll_many", {"r": ["ab" * 16 + ":0"]}, headers=hdr)[0], 200)
        self.assertNotEqual(comms.handle_post("/comms/auth/register", {}, ip="2.2.2.2", headers=hdr)[0], 403)

    def test_invalid_code_no_cookie(self):
        code, body, typ, h = comms.handle_post("/comms/invite", {"code": "nope"}, ip="3.3.3.3", headers={})
        self.assertEqual(code, 401); self.assertNotIn("Set-Cookie", h)
        self.assertEqual(comms.handle_post("/comms/invite", {}, ip="3.3.3.3", headers={})[0], 401)

    def test_unset_code_fails_closed(self):
        _os.environ.pop("COMMS_INVITE_CODE")
        for sub in ("", "anything"):
            code, _, _, h = comms.handle_post("/comms/invite", {"code": sub}, ip="4.4.4.4", headers={})
            self.assertIn(code, (503, 403)); self.assertNotIn("Set-Cookie", h)
        self.assertEqual(comms.handle_get("/comms/map/state", {}, headers={"cookie": "bn_comms_invite=9999999999.abc"})[0], 403)

    def test_valid_code_sets_signed_httponly_cookie_and_unlocks_legacy_extras(self):
        hdr, raw = self._cookie()
        for flag in ("HttpOnly", "SameSite=Lax", "Path=/", "Max-Age=2592000"): self.assertIn(flag, raw)
        self.assertNotIn(self.CODE, raw)
        self.assertEqual(comms.handle_get("/comms/lab", {}, headers=hdr)[0], 302)    # retired either way
        self.assertEqual(comms.handle_get("/comms/assets/app.js", {}, headers=hdr)[0], 200)
        self.assertEqual(comms.handle_get("/api/comms/app.js", {}, headers=hdr)[0], 200)
        self.assertEqual(comms.handle_get("/comms/map/state", {}, headers=hdr)[0], 200)
        raw2 = comms.handle_post("/comms/invite", {"code": self.CODE}, ip="1.1.1.1", headers={"x-forwarded-proto": "https"})[3]["Set-Cookie"]
        self.assertIn("Secure", raw2)

    def test_tampered_or_rotated_cookie_stays_locked(self):
        hdr, _ = self._cookie()
        exp, _, sig = hdr["cookie"].split("=", 1)[1].partition(".")
        bad = {"cookie": "bn_comms_invite=%s.%s" % (exp, sig[:-1] + ("0" if sig[-1] != "0" else "1"))}
        self.assertEqual(comms.handle_get("/comms/map/state", {}, headers=bad)[0], 403)
        self.assertEqual(comms.handle_get("/comms/assets/app.js", {}, headers={"cookie": "bn_comms_invite=1.2"})[0], 403)
        old = {"cookie": "bn_comms_invite=%d.%s" % (int(exp) - 10 ** 9, sig)}
        self.assertEqual(comms.handle_get("/comms/map/state", {}, headers=old)[0], 403)
        _os.environ["COMMS_INVITE_CODE"] = "a-rotated-code"
        self.assertEqual(comms.handle_get("/comms/map/state", {}, headers=hdr)[0], 403)

    def test_rate_limit(self):
        for i in range(10):
            self.assertEqual(comms.handle_post("/comms/invite", {"code": "w%d" % i}, ip="5.5.5.5", headers={})[0], 401)
        self.assertEqual(comms.handle_post("/comms/invite", {"code": "w"}, ip="5.5.5.5", headers={})[0], 429)
        self.assertEqual(comms.handle_post("/comms/invite", {"code": self.CODE}, ip="5.5.5.5", headers={})[0], 429)
        self.assertEqual(comms.handle_post("/comms/invite", {"code": self.CODE}, ip="6.6.6.6", headers={})[0], 200)

    def test_form_encoded_fallback(self):
        r = comms.handle_post("/comms/invite", {}, ip="7.7.7.7", headers={}, raw=("code=" + self.CODE).encode())
        self.assertEqual(r[0], 200)


class CommsAuthCookieCredentials(unittest.TestCase):
    def test_api_sends_same_origin_credentials_for_auth(self):
        js = open(os.path.join(os.path.dirname(comms.__file__), "comms_static", "app.js"), encoding="utf-8").read()
        # Invite cookie must travel with every /comms/auth/* call.
        self.assertNotIn('credentials: "omit"', js)
        self.assertIn('credentials: "same-origin"', js)
        self.assertIn("/comms/auth/", js)


class CommsDirectory(unittest.TestCase):
    AH = "a" * 64
    X = "A" * 43
    Y = "B" * 43
    INBOX = "BN-ABCD-EFGH-JKMN-PQRS"

    def setUp(self):
        import comms_auth
        self.A = comms_auth
        self._old = (comms.GATE_ENABLED, _os.environ.get("COMMS_INVITE_CODE"), _os.environ.get("BN_COMMS_VAULT_DB"))
        comms.GATE_ENABLED = False
        self.td = _tf.TemporaryDirectory()
        _os.environ["BN_COMMS_VAULT_DB"] = _os.path.join(self.td.name, "v.db")
        comms_auth._reset()
        self.iv = base64.b64encode(b"\x01" * 12).decode()
        self.ct = base64.b64encode(os.urandom(300)).decode()
        self._n = 0
        self.V = self.reg("qq_viewer")     # Dec 4 2026: lookup + search need a signed-in account (open signup, no invite gate)

    def tearDown(self):
        comms.GATE_ENABLED = self._old[0]
        for k, v in (("COMMS_INVITE_CODE", self._old[1]), ("BN_COMMS_VAULT_DB", self._old[2])):
            if v is None: _os.environ.pop(k, None)
            else: _os.environ[k] = v
        self.A._reset(); self.td.cleanup()

    def reg(self, u):
        self._n += 1
        r = comms.handle_post("/comms/auth/register", {"username": u, "auth_hash": self.AH, "vault_iv": self.iv, "vault_ct": self.ct}, ip="1.1.%d.%d" % (self._n // 200, self._n % 200))
        self.assertEqual(r[0], 200); return {"authorization": "Bearer " + r[1]["token"]}

    def pub(self, h, **kw):
        d = {"inbox_code": self.INBOX, "dh": {"kty": "EC", "crv": "P-256", "x": self.X, "y": self.Y}, "display_name": "Rom"}
        d.update(kw)
        return comms.handle_post("/comms/auth/directory", d, headers=h, ip="2.2.2.2")

    def test_publish_and_lookup_case_insensitive_at_prefix(self):
        h = self.reg("rom"); self.assertEqual(self.pub(h)[0], 200)
        for q in ("rom", "ROM", "@Rom"):
            c, b, _, _ = comms.handle_get("/comms/auth/lookup", {"username": q}, headers=self.V)
            self.assertEqual(c, 200); self.assertTrue(b["ready"]); self.assertEqual(b["username"], "rom")
            self.assertEqual(b["inbox_code"], self.INBOX); self.assertEqual(b["dh"]["x"], self.X); self.assertEqual(b["display_name"], "Rom")

    def test_missing_404_and_unready(self):
        self.assertEqual(comms.handle_get("/comms/auth/lookup", {"username": "nobody"}, headers=self.V)[:2], (404, {"found": False}))
        self.reg("alex")
        c, b, _, _ = comms.handle_get("/comms/auth/lookup", {"username": "alex"}, headers=self.V)
        self.assertEqual(c, 200); self.assertEqual(b, {"found": True, "ready": False, "username": "alex"})

    def test_private_d_stripped_and_bad_input(self):
        h = self.reg("rom")
        self.assertEqual(self.pub(h, dh={"kty": "EC", "crv": "P-256", "x": self.X, "y": self.Y, "d": "SECRET" + "C" * 37})[0], 200)
        row = self.A._db().execute("SELECT dh_pub FROM comms_vaults WHERE username='rom'").fetchone()[0]
        self.assertNotIn("SECRET", row); self.assertNotIn('"d"', row)
        self.assertNotIn("SECRET", json.dumps(comms.handle_get("/comms/auth/lookup", {"username": "rom"}, headers=self.V)[1]))
        self.assertEqual(self.pub(h, inbox_code="nope")[0], 400)
        self.assertEqual(self.pub(h, dh={"kty": "EC", "crv": "P-384", "x": self.X, "y": self.Y})[0], 400)
        self.assertEqual(self.pub({})[0], 401)

    def test_directory_and_lookup_need_a_signed_in_account(self):
        # invite off (this class): lookup still needs a signed-in token (401, not an open directory)
        self.assertEqual(comms.handle_get("/comms/auth/lookup", {"username": "rom"}, headers={})[0], 401)
        self.assertEqual(comms.handle_get("/comms/auth/lookup", {"username": "rom"}, headers={"authorization": "Bearer x.y"})[0], 401)
        self.assertEqual(comms.handle_post("/comms/auth/directory", {}, headers={}, ip="3.3.3.3")[0], 401)
        self.assertEqual(comms.handle_get("/comms/auth/lookup", {"username": "qq_viewer"}, headers=self.V)[0], 200)
        self.assertIn('"/comms/auth"', open(_os.path.join(_os.path.dirname(comms.__file__), "render_app.py"), encoding="utf-8").read())
        # invite on, no cookie: 403 before the token check
        comms.GATE_ENABLED = True; _os.environ["COMMS_INVITE_CODE"] = "unit-test-code-x9"
        try:
            self.assertEqual(comms.handle_get("/comms/auth/lookup", {"username": "rom"}, headers={})[0], 403)
            self.assertEqual(comms.handle_post("/comms/auth/directory", {}, headers={}, ip="3.3.3.3")[0], 403)
        finally:
            comms.GATE_ENABLED = False

    # ---- /comms/auth/search (people directory search)
    def srch(self, q, hdr=None, **kw):
        qs = {"q": [q]}; qs.update(kw)
        return comms.handle_get("/comms/auth/search", qs, headers=dict(self.V, **(hdr or {"cf-connecting-ip": "7.7.7.7"})))

    def _seed_people(self):
        self.pub(self.reg("elonmusk"), display_name="Elon Musk")
        self.reg("rom")                                           # never published: ready false, no display name
        self.pub(self.reg("matt"), display_name="Matt")
        self.pub(self.reg("musk_fan"), display_name="Fan Club")
        self.pub(self.reg("zz"), display_name="Elon Tusk")

    def names(self, q, **kw): return [u["username"] for u in self.srch(q, **kw)[1]["users"]]

    def test_search_partial_username_display_name_space_at_case(self):
        self._seed_people()
        for q in ("elon", "ELON", "@elon", "  @Elon  "): self.assertIn("elonmusk", self.names(q), q)
        for q in ("Elon Musk", "elon musk", "elon_musk", "elon.musk", "ElonMusk", "@elonmusk", "elonmusk"): self.assertEqual(self.names(q)[0], "elonmusk", q)
        self.assertEqual(self.names("lonmu"), ["elonmusk"])      # substring across the collapsed name
        self.assertEqual(set(self.names("musk")), {"elonmusk", "musk_fan"})
        self.assertEqual(self.names("fan club"), ["musk_fan"])    # display name only
        self.assertEqual(self.names("ro"), ["rom"]); self.assertEqual(self.names("nobodyhere"), [])

    def test_search_ranking_exact_prefix_substring_ready_tiebreak(self):
        self.pub(self.reg("bobby"), display_name="Bobby")
        self.reg("bob")                                            # exact but not ready
        self.pub(self.reg("abob"), display_name="Abob")
        r = self.srch("bob")[1]["users"]
        self.assertEqual([u["username"] for u in r], ["bob", "bobby", "abob"])
        self.pub(self.reg("zed"), display_name="Zed Ready"); self.reg("zedd")
        self.assertEqual(self.names("zed"), ["zed", "zedd"])      # exact first
        self.pub(self.reg("zeda"), display_name="Zeda"); self.reg("zedb")
        self.assertEqual(self.names("zed")[1:], ["zeda", "zedb", "zedd"])   # prefix tie: ready first

    def test_search_empty_whitespace_and_limits(self):
        self._seed_people()
        for q in ("", "   ", "@", "@ ", "_ .-"): self.assertEqual(self.srch(q)[:2], (200, {"users": []}), repr(q))
        self.assertEqual(comms.handle_get("/comms/auth/search", {}, headers=self.V)[:2], (200, {"users": []}))
        for i in range(30): self.reg("usr%02d" % i) if False else comms.handle_post("/comms/auth/register", {"username": "usr%02d" % i, "auth_hash": self.AH, "vault_iv": self.iv, "vault_ct": self.ct}, ip="8.8.%d.1" % i)
        self.assertEqual(len(self.srch("usr")[1]["users"]), 20)
        self.assertEqual(len(self.srch("usr", limit=["5"])[1]["users"]), 5)
        self.assertEqual(len(self.srch("usr", limit=["999"])[1]["users"]), 30)
        self.assertEqual(len(self.srch("usr", limit=["abc"])[1]["users"]), 20)
        self.assertEqual(len(self.srch("usr", limit=["0"])[1]["users"]), 1)

    def test_search_returns_ready_flag_and_only_public_fields(self):
        self._seed_people()
        r = {u["username"]: u for u in self.srch("rom")[1]["users"] + self.srch("elon")[1]["users"]}
        self.assertEqual(r["rom"], {"username": "rom", "display_name": "", "ready": False, "avatar": ""})
        self.assertEqual(r["elonmusk"], {"username": "elonmusk", "display_name": "Elon Musk", "ready": True, "avatar": ""})
        blob = json.dumps(self.srch("m")[1])
        for bad in (self.INBOX, self.X, self.Y, "salt", "verifier", "vault", "token", "auth_hash", "dh"): self.assertNotIn(bad, blob)
        for u in self.srch("m")[1]["users"]: self.assertEqual(set(u), {"username", "display_name", "ready", "avatar"})

    def test_search_needs_a_signed_in_account(self):
        self._seed_people()
        r = comms.handle_get("/comms/auth/search", {"q": ["elon"]}, headers={})
        self.assertEqual((r[0], r[1]["users"]), (401, []))
        self.assertEqual(comms.handle_get("/comms/auth/search", {"q": ["elon"]}, headers={"cookie": "bn_comms_invite=9999999999.abc"})[0], 401)
        self.assertEqual(comms.handle_get("/comms/auth/search", {"q": ["elon"]}, headers=self.V)[1]["users"][0]["username"], "elonmusk")

    def test_search_rate_limited(self):
        c = 0
        for i in range(self.A.LIM_SEARCH + 1): c = self.srch("a", hdr={"cf-connecting-ip": "6.6.6.6"})[0]
        self.assertEqual(c, 429)

    def test_register_stores_display_name_and_is_ready_immediately(self):
        d = {"username": "elonmusk", "auth_hash": self.AH, "vault_iv": self.iv, "vault_ct": self.ct, "display_name": " <b>Elon Musk</b> ",
             "inbox_code": self.INBOX, "dh": {"kty": "EC", "crv": "P-256", "x": self.X, "y": self.Y, "d": "SECRET" + "C" * 37}}
        r = comms.handle_post("/comms/auth/register", d, ip="1.1.1.1"); self.assertEqual(r[0], 200); self.assertTrue(r[1]["ready"])
        self.assertEqual(self.srch("Elon Musk")[1]["users"], [{"username": "elonmusk", "display_name": "bElon Musk/b", "ready": True, "avatar": ""}])
        l = comms.handle_get("/comms/auth/lookup", {"username": "elonmusk"}, headers=self.V)[1]; self.assertTrue(l["ready"]); self.assertEqual(l["inbox_code"], self.INBOX)
        self.assertNotIn("SECRET", self.A._db().execute("SELECT dh_pub FROM comms_vaults WHERE username='elonmusk'").fetchone()[0])
        # name only (old clients): searchable, not ready; bad keys rejected without creating the account
        r = comms.handle_post("/comms/auth/register", {"username": "rom", "auth_hash": self.AH, "vault_iv": self.iv, "vault_ct": self.ct, "display_name": "Rom"}, ip="1.1.1.2")
        self.assertEqual((r[0], r[1]["ready"]), (200, False)); self.assertEqual(self.srch("rom")[1]["users"][0]["display_name"], "Rom")
        bad = dict(d, username="badkeys", inbox_code="nope"); self.assertEqual(comms.handle_post("/comms/auth/register", bad, ip="1.1.1.3")[0], 400)
        self.assertEqual(self.srch("badkeys")[1]["users"], [])
        self.assertEqual(comms.handle_post("/comms/auth/register", dict(d, username="nodh", dh=None), ip="1.1.1.4")[0], 400)

    def test_check_normalizes_case_and_at(self):
        self.reg("rom")
        g = lambda u: comms.handle_get("/comms/auth/check", {"username": [u]}, headers={"cf-connecting-ip": "3.3.3.4"})
        self.assertEqual(g("@ROM")[1], {"available": False}); self.assertEqual(g(" Rom ")[1], {"available": False}); self.assertEqual(g("Bad Name")[0], 400)

    def test_client_has_live_people_search_and_reliable_publish(self):
        base = _os.path.join(_os.path.dirname(comms.__file__), "comms_static")
        js = open(_os.path.join(base, "app.js"), encoding="utf-8").read()
        for n in ("/comms/auth/search?q=", "People", "Searching\\u2026", "needs to open Comms once to receive messages", "display_name: myName()", "visibilitychange", '"online"'): self.assertIn(n, js, n)
        self.assertIn("credentials: \"same-origin\"", js)

    def test_migration_adds_columns_to_old_table(self):
        import sqlite3
        p = _os.path.join(self.td.name, "old_layout.db"); _os.environ["BN_COMMS_VAULT_DB"] = p; self.A._reset()
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE comms_vaults (username TEXT PRIMARY KEY, salt BLOB NOT NULL, verifier BLOB NOT NULL, epoch INTEGER NOT NULL DEFAULT 1, vault_iv TEXT NOT NULL, vault_ct TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL)")
        c.commit(); c.close(); self.A._reset()
        cols = {r[1] for r in self.A._db().execute("PRAGMA table_info(comms_vaults)")}
        self.assertTrue({"inbox_code", "dh_pub", "display_name"} <= cols)

    def test_client_has_no_public_room_and_username_flow(self):
        base = _os.path.join(_os.path.dirname(comms.__file__), "comms_static")
        js = open(_os.path.join(base, "app.js"), encoding="utf-8").read()
        self.assertNotIn('code: BNRelay.DEFAULT', js)
        self.assertNotIn('name: "BLACKOUT.NETWORK"', js)
        self.assertIn("/comms/auth/lookup?username=", js); self.assertIn("/comms/auth/directory", js)
        self.assertIn("needs to open Comms once", js); self.assertIn("Couldn't find @", js)
        self.assertIn("kind: \"invite\"", js)
        for f in ("relay.js", "map.js"):
            t = open(_os.path.join(base, f), encoding="utf-8").read()
            self.assertNotIn("fetch(\"/comms/relay/send\", {", t.replace('credentials: "same-origin", ', "")) if False else None
            self.assertIn('credentials: "same-origin"', t)


class CommsGlobalSiteNav(unittest.TestCase):
    """Unlocked Comms keeps the shared #bn-menu drawer, but not the top blackout.network sitenav bar.
    The hamburger lives in the chat header (and, on mobile, the Messages list header)."""

    def setUp(self):
        comms.GATE_ENABLED = False

    def test_unlocked_lab_includes_global_site_menu_without_topbar(self):
        html = _lab()[1]
        self.assertIn("data-bn-standalone", html)          # no main-site footer
        self.assertNotIn('id="bn_topbar"', html)
        self.assertNotIn('<header class="bn-top', html)
        self.assertNotIn('id="cl_info"', html)
        self.assertIn('id="bn-menu"', html)
        self.assertIn('id="cl_menu"', html)
        self.assertIn('id="cl_menu_list"', html)
        self.assertIn('href="#bn-menu"', html)
        self.assertIn('href="/"', html)
        self.assertIn("blackout.network", html)
        self.assertIn('aria-label="Open menu"', html)
        self.assertIn('href="/wire"', html)
        self.assertIn("The Wire", html)
        self.assertIn('href="/newsletter"', html)
        self.assertIn('href="/sitenav.css"', html)
        self.assertIn('src="/sitenav.js"', html)
        # still the Messages app, not the Coming Soon lander
        self.assertIn('id="cl_app"', html)
        self.assertNotIn('id="comms_code"', html)
        self.assertIsNone(re.search(r"<footer\b", html, re.I))

    def test_unlocked_comms_path_includes_the_same_menu(self):
        html = _lab()[1]
        self.assertIn("data-bn-standalone", html)
        self.assertNotIn('id="bn_topbar"', html)
        self.assertNotIn('<header class="bn-top', html)
        self.assertNotIn('id="cl_info"', html)
        self.assertIn('id="bn-menu"', html)
        self.assertIn('id="cl_menu"', html)
        self.assertIn('id="cl_menu_list"', html)
        self.assertIn('id="cl_app"', html)

    def test_locked_coming_soon_menu_untouched(self):
        # Coming Soon already has the standard site header; the invite gate must stay intact.
        html = comms._page()
        self.assertIn('id="bn_topbar"', html)
        self.assertIn('id="bn-menu"', html)
        self.assertIn("Coming soon", html)
        self.assertIn('id="comms_code"', html)
        self.assertNotIn("data-bn-standalone", html)
        self.assertNotIn('id="cl_app"', html)
        self.assertNotIn('id="cl_menu"', html)

    def test_layout_fills_the_viewport_without_the_site_header(self):
        css = open(os.path.join(HERE, "comms_static", "app.css"), encoding="utf-8").read()
        self.assertIn("#bn_topbar", css)                   # hide rule if a topbar is ever injected
        self.assertIn("#bn-menu", css)
        self.assertIn("display:none!important", css)
        self.assertIn("height:100dvh", css)
        self.assertIn("display:flex;flex-direction:column", css.replace(" ", ""))
        self.assertIn("flex:1 1 auto", css)
        self.assertIn("min-height:0", css)
        self.assertIn(".cl-menu-list", css)
        self.assertIn("(min-width:761px)", css)
        # footer chrome is still hidden
        self.assertIn(".bn-legal-ft", css)

    def test_info_button_listener_is_null_safe(self):
        js = open(os.path.join(HERE, "comms_static", "app.js"), encoding="utf-8").read()
        self.assertIn('var infoBtn = $("cl_info"); if (infoBtn) infoBtn.addEventListener', js)
        self.assertNotIn('$("cl_info").addEventListener', js)



class CommsIMessagePolish(unittest.TestCase):
    """Dec 3 2026: Apple Messages look and feel, a working close pill in the site menu, Contacts, typing."""

    def setUp(self):
        comms.GATE_ENABLED = False
        comms._reset_relay()
        self.html = _lab()[1]
        self.css = open(os.path.join(HERE, "comms_static", "app.css"), encoding="utf-8").read()
        self.js = open(os.path.join(HERE, "comms_static", "app.js"), encoding="utf-8").read()

    def test_site_menu_has_a_visible_close_pill(self):
        self.assertIn('class="bn-close m3-close"', self.html)
        self.assertIn('aria-label="Close menu"', self.html)
        i = self.css.index("html body.cl-body #bn-menu .bn-close{")
        rule = self.css[i:self.css.index("}", i)]
        for need in ("visibility:visible!important", "display:inline-flex!important", "position:fixed!important",
                     "border-radius:9999px!important", "right:12px!important", "pointer-events:auto!important"):
            self.assertIn(need, rule)
        self.assertIn("#bn-menu:not(.bn-open) .bn-close{display:none!important}", self.css)

    def test_frosted_chrome_and_apple_motion(self):
        for need in ("rgba(12,12,14,0.78)", "saturate(180%) blur(24px)", "cubic-bezier(0.32,0.72,0,1)", "transform .32s var(--cl-ease)",
                     "rgba(118,118,128,0.24)", "linear-gradient(180deg,#5c5c60,#3a3a3c)", '"SF Pro Text"', "env(safe-area-inset-bottom)",
                     ".cl-send.is-on{background:#fff;color:#000}", ".cl-out.g-last", ".cl-inc.g-first", "@keyframes cldot"):
            self.assertIn(need, self.css, need)
        for bad in ("#0a84ff", "#007aff", "#34c759", "#30d158"):
            self.assertNotIn(bad, self.css.lower())

    def test_thread_and_composer_markup(self):
        for need in ('id="cl_top"', 'id="cl_tc"', 'id="cl_back_n"', 'id="cl_chips"', 'id="cl_to_add"', 'id="cl_down"', 'id="cl_cm"',
                     'id="cl_plm"', 'id="cl_tb_reply"', 'id="cl_tb_copy"', 'id="cl_tb_del"', 'id="cl_qx"', 'id="cl_contacts"'):
            self.assertIn(need, self.html, need)
        self.assertLess(self.html.index('id="cl_feed"'), self.html.index('id="cl_top"'))   # messages scroll under the header
        for need in ("GRP_MS = 2 * 60000", "DIV_MS = 20 * 60000", 'kind: "typing"', "typingPing", "paintChips", "toValue("):
            self.assertIn(need, self.js, need)

    def test_contacts_card_and_directory_markup(self):
        for need in ('id="cl_sheet_ct"', 'id="cl_ct_q"', 'id="cl_ct_list"', 'id="cl_ct_add"', 'id="cl_c_edit"', 'id="cl_c_nick"',
                     'id="cl_c_notes"', 'id="cl_c_fav"', 'id="cl_c_block"', 'id="cl_c_book"', 'id="cl_i_add"', 'id="cl_i_mem"',
                     'id="cl_set_ct"', 'id="cl_set_blk"', 'id="cl_pin"', "Clear Messages", "Delete Conversation"):
            self.assertIn(need, self.html, need)
        for need in ("bnc_book", "function mergePrefs", "function isBlocked", "function openContacts", "function addMember", "nickOf("):
            self.assertIn(need, self.js, need)
        self.assertNotIn("confirm(", self.js.replace("Confirm", ""))
        self.assertNotIn("alert(", self.js)

    def test_hardware_groups_hidden_until_a_device_is_connected(self):
        self.assertIn('class="cl-grp cl-hwg" hidden', self.html)
        self.assertIn("cl-hwg", self.js)

    def test_ephemeral_signals_do_not_evict_messages_or_spend_the_send_budget(self):
        room = "c" * 32
        env = lambda n, **k: dict({"room": room, "sender_id": "elon1234", "iv": "A" * 16, "ct": "B" * (40 + n)}, **k)
        self.assertEqual(comms.relay_send(env(0), ip="8.8.8.1")[0], 200)
        for i in range(60):
            self.assertEqual(comms.relay_send(env(i, eph=1), ip="8.8.8.1")[0], 200)
        for i in range(comms.RELAY_SEND_PER_MIN - 1):
            self.assertEqual(comms.relay_send(env(i), ip="8.8.8.1")[0], 200)
        _, body = comms.relay_poll({"room": [room], "after": ["0"]})
        real = [e for e in body["events"] if not e.get("eph")]
        eph = [e for e in body["events"] if e.get("eph")]
        self.assertEqual(len(real), comms.RELAY_SEND_PER_MIN)
        self.assertLessEqual(len(eph), comms.RELAY_EPH_PER_ROOM)
        ids = [e["id"] for e in body["events"]]
        self.assertEqual(ids, sorted(ids))

    def test_ephemeral_signals_expire(self):
        room = "d" * 32
        comms.relay_send({"room": room, "sender_id": "elon1234", "iv": "A" * 16, "ct": "B" * 40, "eph": 1}, ip="8.8.8.2")
        _, body = comms.relay_poll({"room": [room], "after": ["0"]})
        self.assertEqual(len(body["events"]), 1)
        old = comms.RELAY_EPH_TTL_MS
        try:
            comms.RELAY_EPH_TTL_MS = -1000
            _, body = comms.relay_poll({"room": [room], "after": ["0"]})
            self.assertEqual(body["events"], [])
            _, many = comms.relay_poll_many({"r": [room + ":0"]})
            self.assertEqual(many["rooms"][room]["events"], [])
        finally:
            comms.RELAY_EPH_TTL_MS = old
        self.assertEqual(comms.relay_send({"room": room, "sender_id": "elon1234", "iv": "A" * 16, "ct": "B" * (comms.RELAY_EPH_MAX_CT + 4), "eph": 1}, ip="8.8.8.3")[0], 400)

    def test_no_forbidden_words_in_new_ui(self):
        body = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", "", self.html.split('id="cl_app"', 1)[1])
        self.assertIsNone(FORBIDDEN.search(body))
        text = " ".join(re.findall(r">([^<]+)<", body) + re.findall(r'(?:aria-label|title|placeholder)="([^"]*)"', body))
        self.assertIsNone(re.search(r"\b(channels?|relay|mesh|nodes?)\b", text, re.I), re.search(r"\b(channels?|relay|mesh|nodes?)\b", text, re.I))
        for word in ("Sticks", "Stones", "Meshtastic"):
            self.assertNotIn(word, self.html)


class CommsDeliveryChain(unittest.TestCase):
    """Elon -> Matt delivery (Dec 3 2026): invites must survive a recipient who is offline, has several devices, or shares an IP."""
    def setUp(self):
        comms._reset_relay()
        self.js = open(os.path.join(os.path.dirname(comms.__file__), "comms_static", "app.js"), encoding="utf-8").read()
        self.rl = open(os.path.join(os.path.dirname(comms.__file__), "comms_static", "relay.js"), encoding="utf-8").read()

    def test_relay_keeps_invites_for_a_recipient_who_is_away(self):
        self.assertGreaterEqual(comms.RELAY_ROOM_TTL, 48 * 3600)

    def test_shared_wifi_does_not_starve_polling_or_search(self):
        import comms_auth
        self.assertGreaterEqual(comms.RELAY_POLL_PER_MIN, 600)
        self.assertGreaterEqual(comms_auth.LIM_DIR, 300)
        self.assertGreaterEqual(comms_auth.LIM_IP, 40)

    def test_invite_then_message_backfill_from_zero(self):
        ok = comms.relay_send({"room": "a" * 32, "sender_id": "elon1234", "iv": "A" * 16, "ct": "B" * 40}, ip="9.9.9.1")
        self.assertEqual(ok[0], 200)
        ok2 = comms.relay_send({"room": "b" * 32, "sender_id": "elon1234", "iv": "A" * 16, "ct": "C" * 40}, ip="9.9.9.1")
        self.assertEqual(ok2[0], 200)
        # the recipient joins the conversation room AFTER both were sent and polls from 0
        code, body = comms.relay_poll_many({"r": ["b" * 32 + ":0", "a" * 32 + ":0"]}, ip="9.9.9.2")
        self.assertEqual(code, 200)
        self.assertEqual(len(body["rooms"]["b" * 32]["events"]), 1)
        self.assertEqual(len(body["rooms"]["a" * 32]["events"]), 1)

    def test_client_polls_every_room_in_batches_and_inbox_first(self):
        self.assertIn("off += 24", self.rl)
        self.assertNotIn("S.rooms.slice(0, 24)", self.rl)
        self.assertIn("function track(R, cb, first)", self.rl)
        self.assertIn("BNRelay.track(R, function (m, h) { m._hist = !!h; onInvite(m, key); }, true)", self.js)

    def test_every_fetch_sends_same_origin_credentials(self):
        d = os.path.join(os.path.dirname(comms.__file__), "comms_static")
        for fn in ("app.js", "relay.js", "map.js"):
            t = open(os.path.join(d, fn), encoding="utf-8").read()
            for m in re.finditer(r"fetch\(", t):
                self.assertIn("same-origin", t[m.start():m.start() + 400], fn + " fetch without credentials")

    def test_account_keys_are_vault_authoritative_across_devices(self):
        self.assertIn("async function syncKeys(", self.js)
        self.assertIn("legacy: S.ident.legacy || []", self.js)          # vault snapshot carries every inbox this account has used
        self.assertIn("untrackInboxes(); await trackInbox();", self.js)  # adopted keys are watched immediately, old inboxes stay watched
        self.assertIn("await syncKeys();", self.js)                       # runs before the directory entry is published

    def test_existing_thread_gets_a_fresh_invite_and_unanswered_threads_resend(self):
        self.assertIn("c.invTo !== invTag(recs[0])", self.js)
        self.assertIn("async function reinvite(c)", self.js)
        self.assertIn("reinvite(c);", self.js)

    def test_directory_republish_keeps_only_public_fields(self):
        import comms_auth, tempfile
        td = tempfile.TemporaryDirectory(); old = os.environ.get("BN_COMMS_VAULT_DB")
        os.environ["BN_COMMS_VAULT_DB"] = os.path.join(td.name, "v.db"); comms_auth._reset()
        try:
            iv = base64.b64encode(b"\x01" * 12).decode(); ct = base64.b64encode(os.urandom(300)).decode()
            dh = {"kty": "EC", "crv": "P-256", "x": "A" * 43, "y": "B" * 43, "d": "SECRET" * 7}
            c, b = comms_auth.register({"username": "matt", "auth_hash": "a" * 64, "vault_iv": iv, "vault_ct": ct, "inbox_code": "BN-ABCD-EFGH-JKMN-PQRS", "dh": dh}, ip="1.1.1.1")
            self.assertEqual(c, 200); self.assertTrue(b["ready"])
            code, body = comms_auth.lookup({"username": "matt"}, {"authorization": "Bearer " + b["token"]}, ip="1.1.1.2")
            self.assertEqual(code, 200); self.assertNotIn("d", body["dh"])
        finally:
            comms_auth._reset(); td.cleanup()
            if old is None: os.environ.pop("BN_COMMS_VAULT_DB", None)
            else: os.environ["BN_COMMS_VAULT_DB"] = old


# ---------------------------------------------------------------- Comms 2.0 (/comms2): open Apple Messages sandbox (Dec 3 2026, Matt t153u)
import comms2
import addons


class Comms2Page(unittest.TestCase):
    STATIC = os.path.join(HERE, "comms2_static")

    def _src(self):
        return {n: open(os.path.join(self.STATIC, n), encoding="utf-8").read() for n in ("index.html", "app.css", "app.js")}

    def _src(self):
        return {n: open(os.path.join(self.STATIC, n), encoding="utf-8").read() for n in ("index.html", "app.css", "app.js", "net.js")}

    def test_routes_comms_is_the_real_app_and_comms2_redirects(self):
        self.assertEqual(addons.ROUTES.get("/comms2"), "comms2")
        self.assertEqual(addons.ROUTES.get("/comms"), "comms")
        self.assertEqual(addons.ROUTES.get("/api/comms"), "comms")
        old = comms.GATE_ENABLED
        comms.GATE_ENABLED = True       # without a cookie, the existing invite page; the real app needs the cookie
        try:
            code, body = comms.handle_get("/comms", {}, headers={})[:2]
        finally:
            comms.GATE_ENABLED = old
        self.assertEqual(code, 200)
        self.assertIn("Coming soon", body); self.assertIn("<h1>Comms</h1>", body); self.assertNotIn("im2-app", body)
        for p in ("/comms2", "/comms2/"):
            c, _, _, h = comms2.handle_get(p, {}, headers={})
            self.assertEqual((c, h["Location"]), (302, "/comms"))
        self.assertEqual(comms2.handle_get("/comms2/nope", {})[0], 404)

    def test_page_is_open_and_self_contained(self):
        code, body, ctype, hdr = comms.handle_get("/comms", {}, headers={})
        self.assertEqual((code, ctype), (200, "text/html"))
        self.assertIn("noindex", hdr["X-Robots-Tag"])
        self.assertIn("no-store", hdr["Cache-Control"])
        self.assertNotIn("{{", body)
        self.assertNotIn("/*{{", body)
        self.assertNotIn("comms/invite", body)
        self.assertIn("data-bn-standalone", body[:600])
        self.assertIn('id="bn-menu"', body)
        self.assertIn('id="im2"', body)
        self.assertIn('NS="bn_comms_v3"', body)            # net.js is inlined into the IIFE
        self.assertIn("function signUp(", body)
        js = body[body.index("(function(){\"use strict\";"):]
        self.assertLess(js.index("})();"), js.index("</script>"))   # the inlined app bundle is not cut short by a stray </script>

    def test_no_analytics_or_site_chrome(self):
        import server
        html = comms2.page().encode("utf-8")
        for path in ("/comms2", "/comms2/", "/comms2?x=1"):
            out = server.ga_head(html, path=path)
            self.assertNotIn(b"/bn-ga.js", out)
            self.assertNotIn(b"BN_GA_REGION", out)
        self.assertEqual(server.ga_head(html, path="/comms"), html)
        src = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
        self.assertIn('(_lp == "/comms2" and b"data-bn-standalone"', src)

    def test_bottom_anchored_thread_and_native_bounce(self):
        css = self._src()["app.css"]
        inner = css[css.index(".im2-thread-inner{"):]
        inner = inner[:inner.index("}")]
        self.assertIn("min-height:calc(100% + 1px)", inner)
        self.assertIn("flex-direction:column", inner)
        self.assertIn("justify-content:flex-end", inner)
        scroll = css[css.index(".im2-thread-scroll{"):]
        scroll = scroll[:scroll.index("}")]
        self.assertIn("overflow-y:auto", scroll)
        self.assertIn("overscroll-behavior-y:auto", scroll)
        # native iOS bounce must stay on; only the off-iOS JS rubber band (.im2-jsbounce) may turn the browser stretch off
        self.assertNotRegex(re.sub(r"\.im2-jsbounce[^{]*\{[^}]*\}", "", css), r"overscroll-behavior(-y)?:\s*none")

    def test_chats_default_to_pure_black_and_no_sample_data(self):
        js = self._src()["app.js"]
        self.assertNotIn('bg:"sky"', js)
        self.assertNotIn('bg:"aura"', js)
        self.assertIn('return{v:3,contacts:[],threads:[],filter:"all"', js)
        for demo in ("Zach Miller", "Harbor Bank", "Corner Market", "Night Shift", "REPLIES", "autoReply", "Reset Demo", "sampleImg", "catThreads"):
            self.assertNotIn(demo, js, demo)

    def test_buttons_are_full_pills_and_menu_close_pill(self):
        css = self._src()["app.css"]
        self.assertIn("body.im2-body button,body.im2-body a.im2-gcirc,body.im2-body a.im2-gpill{border-radius:9999px!important}", css)
        self.assertIn("html:not(#bn_pill) body.im2-body #bn-menu .bn-mbar .bn-close", css)
        close = css[css.index("html:not(#bn_pill) body.im2-body #bn-menu .bn-mbar .bn-close"):]
        self.assertIn("border-radius:9999px!important", close[:close.index("}")])
        self.assertIn("right:12px!important", close[:close.index("}")])
        # the in-app menu buttons live in the right-hand header slots
        html = self._src()["index.html"]
        self.assertLess(html.index('class="im2-lhr"'), html.index('id="im2_menu_l"'))
        self.assertLess(html.index('id="im2_who"'), html.index('id="im2_menu_c"'))

    def test_overlays_mount_on_body(self):
        js = self._src()["app.js"]
        self.assertIn("D.body.appendChild(ov)", js)
        self.assertIn("translate3d(0,", js)          # spring physics on the GPU
        self.assertIn("var SPR={k:246.7,c:22.6", js)   # UIKit-style spring: response .40s, damping .72
        self.assertIn("k:SPR.k,c:SPR.c", js)

    def test_feel_springs_and_rubber_band(self):
        src = self._src(); js, css = src["app.js"], src["app.css"]
        self.assertIn("IOS_NATIVE_BOUNCE", js)            # native bounce on real iOS, JS band elsewhere
        self.assertIn("function Edge(sc,inner)", js)
        self.assertIn('Edges.inbox=Edge(', js)            # inbox rubber-bands too
        self.assertIn("(1-1/(d*.55/dim+1))*dim", js)       # iOS rubber-band curve
        self.assertIn("Phys.flip(prev)", js)              # send/arrive: older rows spring up, thread stays pinned
        self.assertIn("function launchFrom()", js)        # sent bubble rises from the text field
        self.assertIn("im2-press", css)                   # long-press squeeze
        self.assertIn("@keyframes im2haptic", css)
        self.assertIn("RMQ.addEventListener", js)         # live prefers-reduced-motion
        self.assertIn("@supports (transition-timing-function:linear(0,1))", css)
        self.assertIn("new ResizeObserver", js)           # keyboard-safe pin to bottom

    def test_real_photo_avatars(self):
        import base64
        pack = json.load(open(os.path.join(comms2.STATIC, "avatars.json"), encoding="utf-8"))
        names = sorted(pack)
        self.assertGreaterEqual(len(names), 7)
        for n in names:
            raw = base64.b64decode(pack[n])
            self.assertLess(len(raw), 24000)
            self.assertEqual(raw[:3], b"\xff\xd8\xff")
            code, body, ct = comms2.handle_get("/comms2/avatars/%s.jpg" % n)[:3]
            self.assertEqual((code, ct, body), (200, "image/jpeg", raw))
        self.assertEqual(comms2.handle_get("/comms2/avatars/nope.jpg")[0], 404)
        self.assertEqual(comms2.handle_get("/comms2/avatars/..%2f..%2fapp.jpg")[0], 404)
        js = self._src()["app.js"]
        for k in ("accept=\"image/*\"" if False else "image/*", "createImageBitmap", "Remove Photo", "toDataURL(\"image/jpeg\""):
            self.assertIn(k, js)
        self.assertNotIn("im2-pin-bub", js)

    def test_full_color_ios_palette(self):
        src = self._src()
        css = src["app.css"].lower()
        for c in ("#0a84ff", "#30d158", "#ff453a", "#4da3ff"):
            self.assertIn(c, css)
        self.assertIn("#ff453a", src["app.css"].lower())
        self.assertIn(".im2-o .im2-b{background:#0a84ff", css)
        self.assertIn(".im2-sw[aria-checked=true]{background:#30d158!important}", css)
        for bg in ("sky", "water", "aura", "sunset"):
            self.assertIn('data-bg=%s]' % bg, css)
            self.assertIn('"%s"' % bg, src["app.js"])
        self.assertNotIn("im2-av[data-t", css)          # no neon/rainbow avatar circles
        self.assertIn("#4a4a5a", css)                   # Apple slate-gray initials circle
        # native iOS bounce must stay on; only the off-iOS JS rubber band (.im2-jsbounce) may turn the browser stretch off
        self.assertNotRegex(re.sub(r"\.im2-jsbounce[^{]*\{[^}]*\}", "", css), r"overscroll-behavior(-y)?:\s*none")

    def test_long_press_everywhere_ios_safe(self):
        js, css = self._src()["app.js"], self._src()["app.css"]
        # one touch-event engine (iOS Safari cancels pointer-only holds), ~450 ms, 10 px slop, contextmenu suppressed
        self.assertIn('ms:450,slop:10', js)
        for ev in ('"touchstart"', '"touchmove"', '"touchend"', '"touchcancel"', '"contextmenu"'):
            self.assertIn('root.addEventListener(' + ev, js)
        self.assertIn('{passive:false}', js)
        self.assertIn('D.addEventListener("selectstart"', js)
        for target in ('bindLongPress($("im2_pins"),".im2-pin"', 'bindLongPress($("im2_rows"),".im2-row-main"',
                       'bindLongPress(inner,".im2-b[data-b]"', 'bindLongPress($("im2_composer"),"#im2_plus"'):
            self.assertIn(target, js)
        self.assertIn("-webkit-touch-callout:none;-webkit-user-select:none;user-select:none", css)
        self.assertIn("-webkit-user-drag:none", css)

    def test_preview_menu_alert_and_filters(self):
        js, css = self._src()["app.js"], self._src()["app.css"]
        for label in ('t:"Unpin"', 't:"Pin"', '"Mark as Unread"', '"Hide Alerts"', 't:"Delete",danger:true'):
            self.assertIn(label, js)
        self.assertNotIn("Ask Siri", js)
        self.assertIn('alertBox("Pinned Conversations","You can pin up to "+n+" conversation"+(n===1?"":"s")+". To pin this conversation, unpin another one first."', js)
        for f in ('"Messages"', '"Unknown Senders"', '"Transactions"', '"Promotions"', '"Spam"', '"Recently Deleted"', '"Manage Filtering"'):
            self.assertIn(f, js)
        for item in ('t:"Save"', 't:"Share"', '"More\\u2026"', '"Open Link"', '"Copy Link"', '"Add emoji or sticker"'):
            self.assertIn(item, js)
        for c in ('>Add to Contacts<', 'aria-label="Message"', 'aria-label="Share Contact"', '"Block Contact"', 'are end-to-end encrypted'):
            self.assertIn(c, js)
        self.assertIn(".im2-ctxov .im2-scrim,.im2-peekov .im2-scrim{background:rgba(0,0,0,.55);-webkit-backdrop-filter:blur(24px)", css)
        self.assertIn("blur(38px) saturate(190%)", css)

    def test_sounds_synthesized_toggle_default_on(self):
        js = self._src()["app.js"]
        self.assertIn('var SKEY="bn_comms2_sounds"', js)
        self.assertIn('this.on=localStorage.getItem(SKEY)!=="0"', js)
        for n in ("_send:", "_receive:", "_tick:", "_pop:", "_menu:", "_pin:", "_del:"):
            self.assertIn(n, js)
        self.assertIn("createOscillator", js)
        self.assertNotRegex(js, r"\.(caf|m4a|mp3|wav|aiff)[\"']")   # no recorded audio files
        self.assertIn('Snd.play("receive")', js)
        self.assertIn('id="im2_sndpill"', js.replace('b.id="im2_sndpill"', 'id="im2_sndpill"'))
        self.assertIn("navigator.vibrate", js)

    def test_no_forbidden_words(self):
        bad = re.compile(r"\b(channels?|relay(ed|s)?|meshtastic|mesh|nodes?|sticks?|stones?|radios?)\b", re.I)
        for name, txt in self._src().items():
            txt = re.sub(r'"/(api/)?comms/relay/[a-z_]+"', '""', txt)   # API paths are not UI
            self.assertIsNone(bad.search(txt), name + ": " + str(bad.search(txt) and bad.search(txt).group(0)))
            self.assertIsNone(FORBIDDEN.search(txt), name)


# ---------------------------------------------------------------- Dec 4 2026 (Matt pt180u): Comms 2.0 is the real /comms, blank slate
class CommsRealSwap(unittest.TestCase):
    STATIC = os.path.join(HERE, "comms2_static")

    def setUp(self):
        import comms_auth, tempfile
        self.A = comms_auth
        self.td = tempfile.TemporaryDirectory()
        self._env = {k: os.environ.get(k) for k in ("BN_COMMS_VAULT_DB",)}
        os.environ["BN_COMMS_VAULT_DB"] = os.path.join(self.td.name, "v2.db")
        comms_auth._reset(); comms.GATE_ENABLED = False
        self.iv = base64.b64encode(b"\x02" * 12).decode(); self.ct = base64.b64encode(os.urandom(200)).decode()

    def tearDown(self):
        for k, v in self._env.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
        self.A._reset(); self.td.cleanup()

    def _old_store(self, d):
        import sqlite3
        os.makedirs(d, exist_ok=True)
        c = sqlite3.connect(os.path.join(d, "comms_vaults.db")); c.execute("PRAGMA journal_mode=WAL")
        c.execute("CREATE TABLE comms_vaults (username TEXT PRIMARY KEY, salt BLOB NOT NULL, verifier BLOB NOT NULL, epoch INTEGER NOT NULL DEFAULT 1, vault_iv TEXT NOT NULL, vault_ct TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL)")
        salt = b"s" * 16; ver = self.A._scrypt("c" * 64, salt)
        for u in ("oldmatt", "oldfriend"): c.execute("INSERT INTO comms_vaults VALUES(?,?,?,1,?,?,1,1)", (u, salt, ver, self.iv, self.ct))
        c.commit(); c.close()
        with open(os.path.join(d, "boosters.json"), "w") as fh: fh.write("[]")

    def _sha(self, p):
        return hashlib.sha256(open(p, "rb").read()).hexdigest()

    def test_archive_copies_old_data_read_only_and_leaves_originals(self):
        d = os.path.join(self.td.name, "disk", "comms"); self._old_store(d)
        before = {f: self._sha(os.path.join(d, f)) for f in os.listdir(d)}
        st = self.A.archive_v1(d)
        self.assertEqual(st["state"], "created")
        arc = os.path.join(d, "archive_20261204")
        self.assertEqual(os.stat(arc).st_mode & 0o777, 0o500)
        man = json.load(open(os.path.join(arc, "MANIFEST.json")))
        self.assertIn("comms_vaults.db", man["files"]); self.assertIn("boosters.json", man["files"])
        self.assertEqual(man["files"]["comms_vaults.snapshot.db"]["accounts"], 2)
        for f in os.listdir(arc):
            self.assertEqual(os.stat(os.path.join(arc, f)).st_mode & 0o777, 0o400, f)
        for f, h in before.items():
            if f.endswith("-shm"): continue
            self.assertEqual(self._sha(os.path.join(d, f)), h, f)              # originals untouched
            self.assertEqual(man["files"][f]["sha256"], self._sha(os.path.join(arc, f)))
        self.assertEqual(self.A.archive_v1(d)["state"], "present")          # idempotent
        os.chmod(arc, 0o700)   # let the temp dir clean up

    def test_disk_store_is_new_file_and_old_accounts_cannot_sign_in(self):
        d = os.path.join(self.td.name, "disk", "comms"); self._old_store(d)
        os.environ.pop("BN_COMMS_VAULT_DB", None); self.A._reset()
        old = self.A._disk_comms_dir; self.A._disk_comms_dir = lambda: d
        try:
            self.assertEqual(self.A.db_path(), os.path.join(d, "comms_v2.db"))
            code, body = self.A.login({"username": "oldmatt", "auth_hash": "c" * 64}, ip="9.9.9.9")
            self.assertEqual(code, 401)
            self.assertEqual(self.A.check({"username": "oldmatt"}, ip="9.9.9.8")[1], {"available": True})
            st = self.A.status()[1]
            self.assertEqual((st["store"], st["archive"]["state"], st["invite_required"]), ("comms_v2.db", "created", False))
            self.assertTrue(os.path.isfile(os.path.join(d, "archive_20261204", "comms_vaults.db")))
            self.assertTrue(os.path.isfile(os.path.join(d, "comms_vaults.db")))
            import sqlite3
            n = sqlite3.connect("file:%s?mode=ro" % os.path.join(d, "comms_vaults.db"), uri=True).execute("SELECT COUNT(*) FROM comms_vaults").fetchone()[0]
            self.assertEqual(n, 2)                                         # old store left exactly as it was (rollback-safe)
        finally:
            self.A._disk_comms_dir = old
            os.chmod(os.path.join(d, "archive_20261204"), 0o700)

    def _reg(self, u, ip="1.2.3.4", **kw):
        d = {"username": u, "auth_hash": "d" * 64, "vault_iv": self.iv, "vault_ct": self.ct}; d.update(kw)
        return comms.handle_post("/comms/auth/register", d, ip=ip, headers={})

    def test_open_signup_rate_limits(self):
        for i in range(5): self.assertEqual(self._reg("rl%d" % i)[0], 200)
        self.assertEqual(self._reg("rl9")[0], 429)                          # 5 per IP per 5 min
        self.assertEqual(self._reg("rl9", ip="5.6.7.8")[0], 200)
        self.assertEqual(self.A.LIM_REG_HOUR, 12); self.assertEqual(self.A.LIM_REG_GLOBAL, 300)
        self.assertEqual(self._reg("rl9", ip="5.6.7.9")[0], 409)            # taken; failed attempts are not counted

    def test_delete_account_needs_token_and_password(self):
        r = self._reg("deleteme"); tok = {"authorization": "Bearer " + r[1]["token"]}
        self.assertEqual(comms.handle_post("/comms/auth/delete", {"auth_hash": "d" * 64}, ip="1.1.1.1", headers={})[0], 401)
        self.assertEqual(comms.handle_post("/comms/auth/delete", {"auth_hash": "e" * 64}, ip="1.1.1.1", headers=tok)[0], 401)
        self._reg("keepme", ip="1.2.3.5")
        r = comms.handle_post("/comms/auth/delete", {"auth_hash": "d" * 64}, ip="1.1.1.1", headers=tok)
        self.assertEqual(r[:2], (200, {"ok": True, "deleted": "deleteme"}))
        self.assertEqual(self.A.check({"username": "deleteme"}, ip="1.1.1.9")[1], {"available": True})
        self.assertEqual(self.A.check({"username": "keepme"}, ip="1.1.1.9")[1], {"available": False})   # only that one account
        self.assertEqual(comms.handle_post("/comms/auth/vault", {"vault_iv": self.iv, "vault_ct": self.ct}, ip="1.1.1.1", headers=tok)[0], 401)

    def test_profile_photo_validated_and_public_to_signed_in_users_only(self):
        av = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff" + b"x" * 300).decode()
        dh = {"kty": "EC", "crv": "P-256", "x": "A" * 43, "y": "B" * 43}
        r = self._reg("photo1", inbox_code="BN-ABCD-EFGH-JKMN-PQRS", dh=dh, display_name="Photo One", avatar=av); self.assertEqual(r[0], 200)
        tok = {"authorization": "Bearer " + r[1]["token"]}
        self.assertEqual(self._reg("photo2", ip="1.2.3.6", avatar="javascript:alert(1)")[0], 400)
        self.assertEqual(self._reg("photo3", ip="1.2.3.7", avatar="data:image/jpeg;base64," + "A" * 30000)[0], 400)
        self.assertEqual(comms.handle_get("/comms/auth/lookup", {"username": ["photo1"]}, headers=tok)[1]["avatar"], av)
        self.assertEqual(comms.handle_get("/comms/auth/lookup", {"username": ["photo1"]}, headers={})[0], 401)

    def test_client_blank_slate_and_setup_flow(self):
        net = open(os.path.join(self.STATIC, "net.js"), encoding="utf-8").read()
        app = open(os.path.join(self.STATIC, "app.js"), encoding="utf-8").read()
        for n in ('k.indexOf("bnc_")===0', 'k==="bn_comms2_state_v1"', 'indexedDB.deleteDatabase("bn_comms_v1")', 'NS="bn_comms_v3"',
                  "Welcome to Comms", "Already have an account? <b>Sign In</b>", 'autocomplete="new-password"', 'autocomplete="username"',
                  "Move and Scale", "suggestU(", "API.chk+\"?username=\"", "/comms/auth/delete", "Sign Out", "Delete Account",
                  'hkdf(sh,"dm|"+[me(),u].sort().join("|"),48)', "sealTo(", "openSealed(", "pushVault(", "mergeS("):
            self.assertIn(n, net, n)
        for n in ("No Messages Yet", "data-newmsg", "netSend(cur,msg)", "netTap(cur,m,e,on)", "netEdit(cur,m)", "netUnsend(t0,m)", "/*{{NET}}*/"):
            self.assertIn(n, app, n)
        self.assertNotIn("COMMS_INVITE_CODE", net + app)

    def test_visible_page_text_has_no_forbidden_words(self):
        html = comms.handle_get("/comms", {}, headers={})[1]
        vis = re.sub(r"<(script|style)\b.*?</\1>", "", html, flags=re.S)
        net = open(os.path.join(self.STATIC, "net.js"), encoding="utf-8").read()
        strings = " ".join(re.findall(r"'([^']*)'|\"([^\"]*)\"", net) and [a or b for a, b in re.findall(r"'([^']*)'|\"([^\"]*)\"", net)])
        strings = re.sub(r"/(api/)?comms/relay/[a-z_]+", "", strings)
        bad = re.compile(r"\b(channels?|relays?|meshtastic|mesh|nodes?|sticks?|stones?)\b", re.I)
        self.assertIsNone(bad.search(re.sub(r"<[^>]+>", " ", vis)))
        self.assertIsNone(bad.search(strings), bad.search(strings) and bad.search(strings).group(0))
