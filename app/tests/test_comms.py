import unittest
import comms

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
        self.assertNotIn("<form", html.lower())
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
        code, body, typ = comms.handle_get("/comms", {})
        self.assertEqual(code, 200)
        self.assertIn("text/html", typ)
        self.assertIn("Coming soon", body)
        code, _, _ = comms.handle_get("/comms/", {})
        self.assertEqual(code, 200)
        code, _, _ = comms.handle_get("/other", {})
        self.assertEqual(code, 404)


# ---------------------------------------------------------------- Comms Lab v1.0 (hidden /comms/lab)
import base64, hashlib, json, os, re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAB_FILES = ["app.css", "app.js", "serial.js", "flasher.js", "relay.js"]
import codecs
# Terms that must never appear on the Comms Lab (third-party product names), stored rot13 so they are not written here either.
FORBIDDEN = re.compile(codecs.decode("zrfu|zrfugnfgvp|zrfupber|ergvphyhz|tbgraan|ornegbbgu", "rot13"), re.I)


class CommsLab(unittest.TestCase):
    def setUp(self):
        comms._reset_relay()

    def test_lander_untouched(self):
        code, body, typ = comms.handle_get("/comms", {})
        self.assertEqual(code, 200)
        self.assertIn("<h1>Comms</h1>", body)
        self.assertNotIn("comms/lab", body)
        self.assertNotIn("noindex", body)

    def test_lab_page_hidden_and_clean(self):
        r = comms.handle_get("/comms/lab", {})
        self.assertEqual(r[0], 200)
        self.assertIn("text/html", r[2])
        html = r[1]
        self.assertIn('<meta name="robots" content="noindex, nofollow">', html)
        self.assertEqual(r[3].get("X-Robots-Tag"), "noindex, nofollow")
        self.assertIn("Plug In &amp; Connect Device", html)
        self.assertIn("Open Comms (Online Relay)", html)
        self.assertIn("BLACKOUT.NETWORK", html)
        self.assertIsNone(FORBIDDEN.search(html))
        self.assertEqual(comms.handle_get("/comms/lab/", {})[0], 200)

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
        self.assertIn("body.cl-bodybutton,body.cl-body.cl-btn{border-radius:9999px!important", css)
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
               self.env(iv=""), self.env(ct="A" * 3000), self.env(ct="<script>"), "notadict"]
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
        self.assertNotIn("open(", relay.split("def handle_get")[0])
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
        html = comms.handle_get("/comms/lab", {})[1]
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
            lander = comms.handle_get("/comms", {})[1]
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
        html = comms.handle_get("/comms/lab", {})[1]
        self.assertNotIn("<script src=", html)
        self.assertNotIn('rel="stylesheet"', html)
        self.assertNotIn("/api/comms/", html)
        self.assertIn("<style>", html)
        for n in comms.LAB_JS:
            self.assertIn("/* " + n + " */", html)
        self.assertIn("window.BNBootFail", html)
        self.assertIn('addEventListener("unhandledrejection"', html)
        # one inline script, placed after the markup, closing tags escaped inside
        body = html[html.index("<body"):]
        self.assertEqual(body.count("<script>"), 1)
        self.assertLess(body.index('id="cl_comp"'), body.index("<script>"))
        js = body[body.index("<script>") + 8:body.rindex("</script>")]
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
        self.assertIn('"/comms/relay"]', ra[ra.index("POST_ALLOW ="):ra.index("OWNED_WRITERS")])

    def test_render_gates_exempt_comms(self):
        ra = open(os.path.join(HERE, "render_app.py"), encoding="utf-8").read()
        self.assertIn('"/api/report/", "/api/reports/", "/api/comms/")):   # problem reports + Comms', ra)
        self.assertIn('"/api/comms/", "/comms/assets/", "/comms/relay/")) and not', ra)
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
