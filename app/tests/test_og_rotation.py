"""Dec 2 2026 (Matt t331u): rotating 1200x630 share cards on the core pages (og_images.py, og_files.py, hook in server.H.send)."""
import hashlib, http.client, io, os, re, sys, threading, unittest
os.environ["NEWSLETTER_NO_WORKER"] = "1"   # never spawn newsletter_worker.py from a test
APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP)

from PIL import Image
import og_images as OI

CORE = {"/": "home", "/wire": "wire", "/map": "map", "/weather": "weather", "/grid": "grid", "/markets": "markets",
        "/comms": "comms", "/newsletter": "newsletter", "/setup": "setup"}
# Matt's circled winners (t335u): the ONLY cards that may exist or be served
APPROVED = {"home": "home-02.jpg", "wire": "wire-02.jpg", "map": "map-01.jpg", "weather": "weather-03.jpg", "grid": "grid-02.jpg",
            "markets": "markets-03.jpg", "comms": "comms-02.jpg", "newsletter": "newsletter-03.jpg", "setup": "setup-02.jpg", "default": "default-02.jpg"}
UNCIRCLED = [f"{s}-{n:02d}.jpg" for s in APPROVED for n in (1, 2, 3) if f"{s}-{n:02d}.jpg" != APPROVED[s]]
def card_url(slug): return f"https://blackout.network/static/og/{APPROVED[slug]}?v={OI.VERSION}"
OLD_HEAD = ('<!doctype html><html><head><meta charset="utf-8"><title>T</title>'
            '<meta property="og:title" content="Keep me">'
            '<meta property="og:image" content="https://blackout.network/img/share-logo-1200.png?v=b2">'
            '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="1200">'
            '<meta content="https://blackout.network/img/share-logo-1200.png" property="og:image">'
            "<meta name='twitter:card' content='summary'><meta name=\"twitter:image\" content=\"https://x/old.png\">"
            '<meta name="twitter:image:alt" content="old"><meta name="twitter:site" content="@BlkoutNtw">'
            '<meta property="og:description" content="Keep me too"></head><body><script>var s=\'og:image\';</script></body></html>')


def meta(html, key):
    out = []
    for m in re.finditer(r"<meta\b[^>]*>", html):
        t = m.group(0)
        if re.search(r'(?:property|name)=["\']%s["\']' % re.escape(key), t):
            c = re.search(r'content=["\']([^"\']*)["\']', t)
            out.append(c.group(1) if c else "")
    return out


class Files(unittest.TestCase):
    def test_exactly_the_ten_approved_cards_exist(self):
        names = sorted(os.listdir(OI.OG_DIR))
        expected_jpg = sorted(APPROVED.values())
        expected_b64 = [f + ".b64" for f in expected_jpg]
        self.assertTrue(names == expected_jpg or names == expected_b64, names)   # raw jpeg or .jpg.b64; nothing else
        self.assertEqual(sorted(OI.all_files()), expected_jpg)
        for f in UNCIRCLED:
            self.assertFalse(os.path.exists(os.path.join(OI.OG_DIR, f)), f)
            self.assertFalse(os.path.exists(os.path.join(OI.OG_DIR, f + ".b64")), f)

    def test_cards_map_matches_approval(self):
        self.assertEqual({s: fs for s, fs in OI.CARDS.items()}, {s: (f,) for s, f in APPROVED.items()})
        self.assertEqual(OI.PATHS, CORE)
        self.assertEqual(set(OI.PAGES), set(OI.CARDS))
        self.assertEqual(OI.default_url(), card_url("default"))

    def test_every_card_is_1200x630_jpeg(self):
        import og_files as OF
        for f in APPROVED.values():
            with self.subTest(f=f):
                body = OF.read_card(f)
                self.assertIsNotNone(body, f)
                im = Image.open(io.BytesIO(body))
                self.assertEqual((im.format, im.size), ("JPEG", (1200, 630)))
                self.assertLess(len(body), 260 * 1024)   # small enough that iMessage / X crawlers never time out
                self.assertGreater(len(body), 40 * 1024)
                self.assertFalse(im.info.get("exif") or im.info.get("icc_profile") or im.info.get("xmp"), "no metadata in exported cards")

    def test_cards_sit_on_the_dark_floor(self):
        import og_files as OF
        for f in APPROVED.values():
            im = Image.open(io.BytesIO(OF.read_card(f))).convert("RGB")
            for box in ((10, 10, 200, 60), (10, 560, 300, 620)):   # top-left and bottom-left corners stay pure #0A0A0B
                px = list(im.crop(box).getdata())
                avg = [sum(p[i] for p in px) / len(px) for i in range(3)]
                self.assertTrue(all(abs(a - b) < 2.5 for a, b in zip(avg, (10, 10, 11))), (f, avg))


class Rewrite(unittest.TestCase):
    def setUp(self): OI._last.clear()

    def test_swaps_every_old_image_tag(self):
        out = OI.rewrite(OLD_HEAD.encode(), "/wire").decode()
        head = out.split("</head>")[0]
        self.assertEqual(len(meta(head, "og:image")), 1); self.assertEqual(len(meta(head, "twitter:image")), 1)
        self.assertEqual(meta(head, "og:image"), [card_url("wire")]); self.assertEqual(meta(head, "twitter:image"), [card_url("wire")])
        self.assertEqual(meta(head, "og:image:width"), ["1200"]); self.assertEqual(meta(head, "og:image:height"), ["630"])
        self.assertEqual(meta(head, "og:image:type"), ["image/jpeg"]); self.assertEqual(meta(head, "twitter:card"), ["summary_large_image"])
        self.assertTrue(meta(head, "og:image:alt")[0].startswith("The Wire.")); self.assertTrue(meta(head, "twitter:image:alt")[0])
        for keep in ('content="Keep me"', 'content="Keep me too"', "twitter:site", "<title>T</title>"): self.assertIn(keep, head)
        self.assertNotIn("share-logo", head); self.assertNotIn("old.png", head)
        self.assertIn("var s='og:image'", out)   # body untouched

    def test_each_core_path_gets_its_exact_card(self):
        for path, slug in CORE.items():
            for _ in range(4):
                head = OI.rewrite(OLD_HEAD.encode(), path).decode().split("</head>")[0]
                self.assertEqual(meta(head, "og:image"), [card_url(slug)], path)
                self.assertEqual(meta(head, "twitter:image"), [card_url(slug)], path)

    def test_other_pages_untouched(self):
        b = OLD_HEAD.encode()
        for p in ("/privacy", "/wire/0123456789abcdef", "/share/wire/0123456789abcdef", "/grid/status/aws", "/map/x", "/api/status", "/live", "/og/wire.png"):
            self.assertEqual(OI.rewrite(b, p), b, p)

    def test_slug_matching(self):
        for p, s in (("/", "home"), ("/?intro=1", "home"), ("/wire/", "wire"), ("/Wire", "wire"), ("/grid?x=1#y", "grid"), ("/setup", "setup")): self.assertEqual(OI.slug_for(p), s, p)
        for p in ("/wire/0123456789abcdef", "/grid/aws", "/privacy", "", None): self.assertIsNone(OI.slug_for(p), p)

    def test_safe_on_non_html_or_headless(self):
        self.assertEqual(OI.rewrite(b'{"a":1}', "/wire"), b'{"a":1}')
        nohead = b"<html><body>x</body></html>"; self.assertEqual(OI.rewrite(nohead, "/wire"), nohead)
        self.assertEqual(OI.rewrite("str", "/wire"), "str")

    def test_kill_switch(self):
        os.environ["BN_OG_ROTATE"] = "0"
        try: self.assertEqual(OI.rewrite(OLD_HEAD.encode(), "/wire"), OLD_HEAD.encode())
        finally: del os.environ["BN_OG_ROTATE"]

    def test_alt_text_is_escaped(self):
        for slug in OI.PAGES: self.assertNotRegex(OI.meta_tags(slug, 0), r"&(?!amp;|quot;|#)")

    def test_an_unapproved_card_can_never_be_forced(self):
        for q in ("?og=1", "?og=3", "?og=02", "?og=9", "?og=x", "?og="):
            head = OI.rewrite(OLD_HEAD.encode(), "/wire" + q).decode()
            for f in UNCIRCLED: self.assertNotIn(f, head, q)
            self.assertIn("wire-02.jpg", head)


class Rotation(unittest.TestCase):
    """The rotation engine still works if Matt adds variants later (simulated with a patched CARDS table)."""
    def setUp(self):
        OI._last.clear(); self._cards = OI.CARDS
        OI.CARDS = dict(OI.CARDS, wire=("wire-02.jpg", "wire-04.jpg", "wire-05.jpg"), map=("map-01.jpg", "map-04.jpg"))
    def tearDown(self): OI.CARDS = self._cards; OI._last.clear()

    def test_round_robin_never_repeats_back_to_back(self):
        seq = [OI.next_variant("wire") for _ in range(12)]
        self.assertEqual(set(seq), {0, 1, 2})
        for a, b in zip(seq, seq[1:]): self.assertNotEqual(a, b)
        for i in range(0, 12, 3): self.assertEqual(sorted(seq[i:i + 3]), [0, 1, 2])
        seq = [OI.next_variant("map") for _ in range(6)]
        for a, b in zip(seq, seq[1:]): self.assertNotEqual(a, b)

    def test_rewrite_rotates_the_emitted_url(self):
        urls = [meta(OI.rewrite(OLD_HEAD.encode(), "/wire").decode(), "og:image")[0] for _ in range(9)]
        self.assertEqual(len(set(urls)), 3)
        for a, b in zip(urls, urls[1:]): self.assertNotEqual(a, b)

    def test_pages_rotate_independently(self):
        a = OI.next_variant("wire"); OI.next_variant("map"); OI.next_variant("map")
        self.assertEqual(OI.next_variant("wire"), (a + 1) % 3)

    def test_single_card_page_is_stable(self):
        self.assertEqual({OI.next_variant("home") for _ in range(10)}, {0})

    def test_thread_safe_and_balanced(self):
        res = []; lock = threading.Lock()
        def work():
            for _ in range(100):
                n = OI.next_variant("wire")
                with lock: res.append(n)
        ts = [threading.Thread(target=work) for _ in range(6)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual([res.count(i) for i in (0, 1, 2)], [200, 200, 200])

    def test_forced_variant_picks_only_listed_cards_and_does_not_move_rotation(self):
        OI.rewrite(OLD_HEAD.encode(), "/wire"); cur = OI._last["wire"]
        self.assertIn("wire-04.jpg", OI.rewrite(OLD_HEAD.encode(), "/wire?og=4").decode())
        self.assertIn(OI.CARDS["wire"][cur], OI.rewrite(OLD_HEAD.encode(), "/wire", "HEAD").decode())
        self.assertEqual(OI._last["wire"], cur)
        self.assertIsNone(OI.forced_variant("wire", "/wire?og=3"))


class Server(unittest.TestCase):
    """Real server.H on a local port: HTML tags, headers and the card files themselves."""
    @classmethod
    def setUpClass(cls):
        import server
        from http.server import ThreadingHTTPServer
        cls.server = server; cls._base = server.BASE
        server.BASE = APP   # server.BASE is the production WORKDIR; point add-on lookups at this checkout
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H); cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown(); cls.httpd.server_close(); cls.server.BASE = cls._base

    def get(self, p, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        try: c.request("GET", p, headers=dict({"Accept": "text/html,*/*"}, **(headers or {})))
        except RuntimeError as e:   # another test module blocks sockets for the rest of the run; this file passes on its own
            raise unittest.SkipTest(str(e))
        r = c.getresponse(); b = r.read(); return r.status, {k.lower(): v for k, v in r.getheaders()}, b

    def test_every_core_page_serves_its_exact_approved_card(self):
        for path, slug in CORE.items():
            for _ in range(3):   # repeated views: always the same approved card, never an uncircled one
                st, hd, b = self.get(path)
                self.assertEqual(st, 200, path); self.assertTrue(hd["content-type"].startswith("text/html"), path)
                self.assertIn("no-store", hd.get("cache-control", ""), path)
                html = b.decode("utf-8", "replace"); head = html.split("</head>")[0]
                self.assertEqual(meta(head, "og:image"), [card_url(slug)], path)
                self.assertEqual(meta(head, "twitter:image"), [card_url(slug)], path)
                self.assertEqual(meta(head, "og:image:width"), ["1200"], path); self.assertEqual(meta(head, "og:image:height"), ["630"], path)
                self.assertEqual(meta(head, "og:image:type"), ["image/jpeg"], path); self.assertTrue(meta(head, "og:image:alt")[0], path)
                self.assertEqual(meta(head, "twitter:card"), ["summary_large_image"], path); self.assertTrue(meta(head, "twitter:image:alt")[0], path)
                self.assertTrue(meta(head, "og:title") and meta(head, "og:description"), path)   # the page's own title/description survive
                self.assertNotIn("share-logo", head, path)
                for f in UNCIRCLED: self.assertNotIn(f, html, (path, f))

    def test_referenced_cards_serve_200_jpeg_cached(self):
        for slug, f in APPROVED.items():
            url = card_url(slug).replace("https://blackout.network", "")   # includes ?v=
            st, hd, b = self.get(url, headers={"Accept": "image/*"})
            self.assertEqual(st, 200, f); self.assertEqual(hd["content-type"], "image/jpeg", f)
            self.assertIn("max-age=86400", hd["cache-control"], f); self.assertNotIn("no-store", hd["cache-control"], f)
            self.assertEqual(int(hd["content-length"]), len(b)); im = Image.open(io.BytesIO(b)); self.assertEqual((im.format, im.size), ("JPEG", (1200, 630)), f)
            import og_files as OF
            self.assertEqual(OF.read_card(f), b)
            st2, hd2, b2 = self.get(url, headers={"Accept": "image/*", "If-None-Match": hd["etag"]})
            self.assertEqual((st2, b2), (304, b""), f)

    def test_uncircled_and_odd_paths_are_404(self):
        for p in ["/static/og/" + f for f in UNCIRCLED] + ["/static/og/nope-01.jpg", "/static/og/../server.py", "/static/og/home-02.png", "/static/og/",
                                                              "/static/og/%2e%2e/server.py", "/static/og/home-02.jpg.b64"]:
            st, _, b = self.get(p, headers={"Accept": "image/*"}); self.assertIn(st, (403, 404), p)
            self.assertNotIn(b"import ", b[:200], p)

    def test_b64_fallback_decodes_all_ten_and_caches(self):
        import og_files as OF
        OF._CACHE.clear()
        for f in APPROVED.values():
            a = OF.read_card(f)
            b = OF.read_card(f)
            self.assertIsNotNone(a, f)
            self.assertIs(a, b, f)   # in-memory cache, no re-decode
            im = Image.open(io.BytesIO(a))
            self.assertEqual((im.format, im.size), ("JPEG", (1200, 630)), f)
        st, body, name = OF.handle_get("/static/og/home-02.jpg", {})
        self.assertEqual((st, name), (200, "home-02.jpg"))
        self.assertEqual(body, OF.read_card("home-02.jpg"))

    def test_unapproved_names_are_404(self):
        import og_files as OF
        for name in list(UNCIRCLED) + ["nope-01.jpg", "home-02.png", "home-02.jpg.b64", "../server.py", ""]:
            self.assertIsNone(OF.read_card(name), name)
            st, body, n = OF.handle_get("/static/og/" + name, {})
            self.assertEqual(st, 404, name)
            self.assertEqual(body, {"error": "not found"})
            self.assertIsNone(n)

    def test_other_pages_keep_their_tags(self):
        st, hd, b = self.get("/privacy"); head = b.decode("utf-8", "replace").split("</head>")[0]
        self.assertEqual(st, 200); self.assertNotIn("share-logo-1200", head); self.assertIn("/static/og/default-02.jpg", head)
        self.assertEqual(meta(head, "twitter:card"), ["summary_large_image"])


if __name__ == "__main__": unittest.main()
