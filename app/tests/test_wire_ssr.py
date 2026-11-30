"""/wire greets a visitor with live rows in its HTML (no loader, no hero, no animation). Run: cd app && python3 -m unittest tests.test_wire_ssr -v"""
import json, os, re, sys, time, unittest
os.environ.setdefault("BN_WIRE_RELEVANCE", "0")   # fixture titles are not news; the relevance gate has tests/test_wire_relevance.py

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import tempfile
import wire_timeline as W
_TMP = tempfile.mkdtemp()
W._LG_FILE = os.path.join(_TMP, "wire_lastgood.json"); W._LG_DB = os.path.join(_TMP, "wire_lastgood.db")   # tests never touch the real state dir

STATIC = os.path.join(os.path.dirname(W.__file__), "wire_timeline_static")
STD = W._pkey(None, None, 100, "", False, None, None, None, None, None, None, None)


def row(i, t, **k):
    d = {"id": "id%03d" % i, "t": t, "h": "Headline %d <b>&</b>" % i, "s": "Dek %d" % i, "k": "weather", "g": "na", "r": 3, "a": False}
    d.update(k); return d


def put(items, age=0.0, nxt=None, end=True):
    W._pstore(STD, {"items": items, "next": nxt, "end": end, "dir": "older", "limit": 100})
    W._PC["t"][STD] = time.time() - age


class Ssr(unittest.TestCase):
    def setUp(self):
        W._reset_caches(); W._SSR.update(src=None, html="", boot="")
        self._sw = W.start_warm; W.start_warm = lambda: None
        self._pb = W._page_build; W._page_build = lambda *a, **k: {"items": [], "next": None, "end": True, "dir": "older", "limit": 100}
        self._tb = W._T_BOOT
        for f in (W._LG_DB, W._LG_FILE):
            if os.path.exists(f): os.remove(f)

    def tearDown(self):
        W.start_warm = self._sw; W._page_build = self._pb; W._T_BOOT = self._tb; W._reset_caches()

    def test_rows_are_in_the_html(self):
        put([row(1, "2026-11-28T05:10:00Z", r=8), row(2, "2026-11-28T04:00:00Z", **{"do": True}), row(3, "2026-11-20T04:00:00Z", a=True)])
        h = W.page_html()
        self.assertIn('id="tl_ssr"', h)
        self.assertIn("Headline 1 &lt;b&gt;&amp;&lt;/b&gt;", h)             # escaped
        self.assertIn('class="tl-it major"', h)                              # rank 8
        self.assertIn('<b class="tl-ar">Archive</b>', h)
        self.assertIn("Dated by day only", h)
        self.assertEqual(h.count('class="tl-day"'), 3)                       # Nov 28, Nov 27 (11 PM ET) and Nov 20
        self.assertIn("window.BN_TL_BOOT=", h)
        self.assertLess(h.index('id="tl_ssr"'), h.index('id="tl_foot"'))
        for gone in ("tl_ld", "loader.js", "tl-hero", "scan-bg", "/api/wire_tl/pulse"):
            self.assertNotIn(gone, h)

    def test_boot_json_matches_the_api_shape_and_cannot_break_out_of_the_script(self):
        put([row(1, "2026-11-28T05:10:00Z", h="</script><script>alert(1)</script>")], nxt="2026-11-27T00:00:00Z|zz", end=False)
        h = W.page_html()
        m = re.search(r"window\.BN_TL_BOOT=(\{.*?\});</script>", h, re.S)
        self.assertNotIn("</script><script>alert", h)
        j = json.loads(m.group(1))
        self.assertEqual(j["page"]["items"][0]["id"], "id001")
        self.assertEqual(j["page"]["next"], "2026-11-27T00:00:00Z|zz"); self.assertFalse(j["page"]["end"])
        self.assertLess(j["age"], 5000)

    def test_only_the_first_rows_are_embedded_and_the_cursor_continues_from_the_last(self):
        put([row(i, "2026-11-28T05:%02d:00Z" % (59 - i)) for i in range(60)], nxt="X|Y", end=False)
        h = W.page_html()
        j = json.loads(re.search(r"window\.BN_TL_BOOT=(\{.*?\});</script>", h, re.S).group(1))["page"]
        self.assertEqual(len(j["items"]), W._SSR_N)
        last = j["items"][-1]
        self.assertEqual(j["next"], last["t"] + "|" + last["id"]); self.assertFalse(j["end"])
        self.assertEqual(h.count('class="tl-it'), W._SSR_N)

    def test_never_a_status_panel_and_a_stale_copy_gives_way_to_the_last_good_page(self):
        h = W.page_html()                                                   # nothing in memory, the build is empty: no panel, the client loads
        for gone in ("tl_boot", "tl-boot", "Sources checked", "tb-dl"): self.assertNotIn(gone, h)
        self.assertNotIn("tl_ssr", h); self.assertIn("BN_TL_FIRST", h)
        put([row(1, "2026-11-28T05:10:00Z")], age=W._SSR_MAX_AGE + 5)       # too old for the live copy: the last good page is painted
        h2 = W.page_html(); self.assertIn("tl_ssr", h2); self.assertNotIn("tl_boot", h2)
        W._LG["out"] = None
        self.assertNotIn("tl_boot", W.page_html())
        put([row(1, "2026-11-28T05:10:00Z")], age=45)                       # background-refreshed copy: shown
        self.assertIn("tl_ssr", W.page_html())

    def test_cold_page_builds_the_first_page_once_instead_of_sending_an_empty_shell(self):
        W._page_build = lambda *a, **k: {"items": [row(7, "2026-11-28T05:10:00Z")], "next": None, "end": True, "dir": "older", "limit": 100}
        h = W.page_html()
        self.assertIn("tl_ssr", h); self.assertIn("Headline 7", h); self.assertNotIn("tl_boot", h)

    def test_fragment_is_reused_until_the_page_changes(self):
        put([row(1, "2026-11-28T05:10:00Z")])
        W.page_html(); a = W._SSR["html"]; src = W._SSR["src"]
        W.page_html(); self.assertIs(W._SSR["src"], src)
        put([row(2, "2026-11-28T05:11:00Z")]); W.page_html()
        self.assertIsNot(W._SSR["src"], src); self.assertNotEqual(W._SSR["html"], a)


    def test_ssr_path_omits_the_boot_panel_and_shows_the_pipeline_strip(self):
        put([row(1, "2026-11-28T05:10:00Z")])
        h = W.page_html()
        self.assertIn("tl_ssr", h)
        self.assertNotIn('id="tl_boot"', h)
        self.assertNotIn("BN_TL_FIRST", h)
        self.assertNotIn("/api/wire_tl/scan", h)   # the poll URL lives in app.js, not the page
        self.assertIn('id="tl_pipe"', h)
        self.assertIn("window.BN_TL_PIPE=", h)
        self.assertNotIn("verified", h.lower())
        self.assertNotIn("peer-to-peer", h.lower())
        # the slim strip sits in the chrome, above the story list
        self.assertLess(h.index('id="tl_pipe"'), h.index('id="tl_ssr"'))

    def test_deals_and_promos_are_junk_but_real_economic_news_is_not(self):
        j = lambda t, links=None, r=3, n=1: W._page_junk({"title": t, "rank": r, "n_items": n, "links": links})
        cnet = '[{"url": "https://www.cnet.com/tech/mobile/anker-pocket-sized-power-bank-cyber-monday-deal/", "source": "CNET"}]'
        for t, lk in (("This Pocket Battery Recharges Your Phone 4 Times, and it\u2019s Only $38 for Cyber Monday", cnet),
                      ("Drunk Elephant\u2019s bestselling bronzing drops are on an unbelievable Cyber Monday price", '[{"url": "https://nypost.com/2026/11/29/shopping/x/"}]'),
                      ("Dell\u2019s premium XPS 13 just crashed to $499, and I can\u2019t believe it\u2019s this cheap - Windows Central", None),
                      ("Best Buy deals: 55-inch TV for $249", None), ("Save $20 on AirPods with this coupon", None), ("Where to buy the PS5 this weekend", None),
                      ("The best gift guide for dads", None), ("Prime Day 2026: 40% off Kindle", None)):
            self.assertTrue(j(t, lk), t)
        for t, lk in (("Retail sales fall 0.3% in October as shoppers pull back", None), ("Oil prices drop $5 a barrel on demand fears", None),
                      ("Oil falls to $58, cheapest since 2021", None), ("Company agrees to $2 billion sale of unit", None),
                      ("Cyber Monday spending hits record $13.3 billion, Adobe says", None), ("Black Friday crowd crush injures 3 at Walmart", None),
                      ("Hackers hit retailers ahead of Cyber Monday, FBI warns", None), ("Gas prices fall to $3.05 a gallon, lowest since 2021", None),
                      ("Man charged after $38 theft at store", None), ("Senate votes on $50 bill for rural hospitals", None),
                      ("Merger deals hit $120 billion", '[{"url": "https://www.reuters.com/markets/deals/x/"}]')):
            self.assertFalse(j(t, lk), t)
        self.assertFalse(j("Only $38 for Cyber Monday", r=6))               # rank 5+ is never hidden
        self.assertFalse(j("Only $38 for Cyber Monday", n=3))               # 3+ sources are never hidden

    def test_cyber_monday_is_not_the_cyber_category(self):
        self.assertNotEqual(W.cat_key("cyber", "Only $38 for Cyber Monday", False), "cyber")
        self.assertEqual(W.cat_key("cyber", "Hackers hit retailers ahead of Cyber Monday", False), "cyber")
        self.assertEqual(W.cat_key("cyber", "Ransomware claim: acme lists Foxxcon", False), "cyber")

    def test_scan_endpoint_is_the_real_scan_stats(self):
        real = W.scan_stats
        W.scan_stats = lambda: {"last_scan": "2026-11-28T05:04:00Z", "sources": 2, "ok_sources": 2,
                                "failed_sources": 0, "fetched": 9, "new_items": 1, "in_review": 0}
        try:
            code, body, *rest = W.handle_get("/api/wire_tl/scan", {})
        finally:
            W.scan_stats = real
        self.assertEqual(code, 200)
        self.assertEqual(body["fetched"], 9)
        self.assertEqual(body["sources"], 2)

    def test_empty_page_renders_no_block(self):
        put([])
        h = W.page_html()
        self.assertNotIn("tl_ssr", h); self.assertNotIn("tl_boot", h)

    def test_empty_build_keeps_the_last_good_page_and_drops_qa_holds(self):
        put([row(1, "2026-11-28T05:10:00Z"), row(2, "2026-11-28T05:09:00Z")])
        put([])                                                            # an empty build must not replace the page that had stories
        self.assertEqual([i["id"] for i in W._PC["v"][STD]["items"]], ["id001", "id002"])
        self.assertIn("tl_ssr", W.page_html())
        W._QAH["id001"] = "held"
        try:
            put([])
            self.assertEqual([i["id"] for i in W._PC["v"][STD]["items"]], ["id002"])
        finally:
            W._QAH.pop("id001", None)
        W._T_BOOT = 0                                                      # warm-up is over: a small real page replaces it
        put([row(3, "2026-11-28T05:11:00Z")])
        self.assertEqual([i["id"] for i in W._PC["v"][STD]["items"]], ["id003"])

    def test_warm_up_tops_a_thin_page_up_with_the_last_good_rows(self):
        full = [row(i, "2026-11-28T05:%02d:00Z" % (59 - i)) for i in range(1, 41)]
        put(full)                                                          # a healthy page (40 rows) is the last good page
        put([row(99, "2026-11-28T06:00:00Z")])                             # right after a restart only one row is public yet
        ids = [i["id"] for i in W._PC["v"][STD]["items"]]
        self.assertEqual(ids[0], "id099"); self.assertEqual(len(ids), 41); self.assertEqual(len(set(ids)), 41)
        self.assertEqual(len(W._LG["out"]["items"]), 40)                   # the thin page did not replace the good one
        W._T_BOOT = 0
        put([row(98, "2026-11-28T06:01:00Z")])                             # long after boot a quiet page is left alone
        self.assertEqual(len(W._PC["v"][STD]["items"]), 1)

    def test_last_good_page_survives_a_restart_through_the_owned_db(self):
        put([row(i, "2026-11-28T05:%02d:00Z" % (59 - i)) for i in range(1, 12)])
        W._lg_write(time.time(), W._LG["out"])
        self.assertTrue(os.path.exists(W._LG_DB))
        W._LG["out"] = None; W._LG["at"] = 0.0; W._LG["tried"] = 0.0     # a new process: nothing in memory
        lg = W._lg_page()
        self.assertIsNotNone(lg); self.assertEqual(len(lg["items"]), 11)
        self.assertIn("tl_ssr", W.page_html())
        self.assertIn("wire_lastgood.db", __import__("render_rules").RENDER_OWNED)   # the deploy handoff carries it

    def test_handoff_seed_adopts_the_old_instances_page(self):
        self.assertFalse(W.seed_lastgood({"items": []}))
        self.assertTrue(W.seed_lastgood({"items": [row(5, "2026-11-28T05:10:00Z")], "next": None, "end": True, "dir": "older", "limit": 100}))
        self.assertIn("tl_ssr", W.page_html())

    def test_gallery_and_list_pages_are_junk_for_rows_and_the_ticker(self):
        j = lambda t, r=2, n=1: W._page_junk({"title": t, "rank": r, "n_items": n})
        for t in ("2026 Deaths Photo Gallery: Hollywood & Media Obituaries", "Photo gallery: the week in pictures", "Slideshow: Celebrity deaths of 2026",
                  "Hollywood obituaries in photos", "Who we lost in 2026"):
            self.assertTrue(j(t), t)
        for t in ("Actor Jane Doe dies at 81", "Senate passes bill after photo ID dispute", "Magnitude 6.1 earthquake strikes off Japan"):
            self.assertFalse(j(t), t)
        self.assertFalse(j("2026 Deaths Photo Gallery", r=6))             # rank 5+ is never hidden by these rules


class Client(unittest.TestCase):
    js = open(os.path.join(STATIC, "app.js")).read()
    css = open(os.path.join(STATIC, "app.css")).read()

    def test_no_loader_left(self):
        for gone in ("loaderGate", "tlReady", "tl-ld", "BN_TL_READY"):
            self.assertNotIn(gone, self.js)
        self.assertNotIn("#tl_ld", self.css)
        self.assertFalse(os.path.exists(os.path.join(STATIC, "loader.js")))
        self.assertNotIn("loader.js", W.FILES)

    def test_boot_adopts_the_embedded_page_and_fetches_updates_in_place(self):
        self.assertIn("W.BN_TL_BOOT", self.js)
        body = self.js[self.js.index("function adoptBoot"):self.js.index("function loadNewer")]
        self.assertIn('add(j.items,"bot")', body)        # add() marks every adopted row as already shown, so none can be New
        self.assertIn("pollNewer(false)", body)
        self.assertNotIn("NEW[", body)

    def test_ssr_rows_use_flow_layout_with_the_same_row_css(self):
        self.assertRegex(self.css, r"\.tl-ssr \.tl-it,\.tl-ssr \.tl-day\{position:relative")
        self.assertNotRegex(self.css, r"animation:[^;}]*\bld")

    def test_no_boot_panel_anywhere_and_the_last_good_page_is_kept_in_the_browser(self):
        for gone in ("startBootStatus", "paintBootScan", "paintBootRows", "tb_note", "tb_retry", "tl_boot\")"):
            self.assertNotIn(gone, self.js)
        self.assertNotIn(".tl-boot", self.css); self.assertNotIn(".tb-", self.css)
        self.assertIn("function lgSave", self.js); self.assertIn("function lgPaint", self.js)
        self.assertIn("lgPaint();retryBoot()", self.js)
        for blob in (self.css, self.js):
            self.assertNotRegex(blob, r"yellow|#ff0\b|#FF0|#fc0|#FC0|gold")



if __name__ == "__main__":
    unittest.main()
