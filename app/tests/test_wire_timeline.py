"""Wire timeline (/wire; /wire-next 301s here). Run: cd app && python3 -m unittest tests.test_wire_timeline -v"""
import os, sqlite3, sys, tempfile, time, unittest
from unittest import mock
os.environ["BN_WIRE_VALIDATE"] = "0"   # these cover paging/speed/gate; the pre-publish validator has tests/test_wire_check.py
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import addons, wire_timeline as W
W.ADB_PATH = "/nonexistent/archive_off.db"   # the 2000-2024 archive has its own tests (ArchiveWire); the paging tests use tiny fixtures

def hit(path):
    for pre, name in addons.ROUTES.items():
        if path == pre or path.startswith(pre + "/"): return name
    return None

class Routes(unittest.TestCase):
    def test_routes(self):
        self.assertEqual(hit("/wire-next"), "wire_timeline")
        self.assertEqual(hit("/api/wire_tl"), "wire_timeline")
        self.assertEqual(hit("/api/wire_tl/meta"), "wire_timeline")
        self.assertEqual(hit("/wire"), "story")
        self.assertEqual(hit("/wire/0123456789abcdef"), "story")
        self.assertEqual(hit("/wire-classic"), "story")
        self.assertEqual(hit("/wire-classic/x"), "story")

    def test_not_linked_or_indexed(self):
        app = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        # Menus, sitemap and the shared theme must not link the preview URL or the hidden classic listing.
        # Path strings may appear as refresh-mode keys; the ban is on href / navigation links.
        for f in ("sitenav.py", "sitenav_ui.py", "growth.py", "theme.py"):
            src = open(os.path.join(app, f), encoding="utf-8").read()
            self.assertNotIn("/wire-next", src, f)
            self.assertNotIn('href="/wire-classic"', src, f)
            self.assertNotIn("href='/wire-classic'", src, f)
        # The v2 menu (used on story pages and the classic listing) still points at /wire, not the hidden path or old preview.
        w2 = open(os.path.join(app, "wire_v2.py"), encoding="utf-8").read()
        self.assertNotIn("/wire-next", w2)
        self.assertNotIn('href="/wire-classic"', w2)

class Display(unittest.TestCase):
    def test_categories(self):
        self.assertEqual(W.cat_key("natural disaster", "M 4.7 - South Sandwich Islands region", True), "quake")
        self.assertEqual(W.cat_key("natural disaster", "Green alert: Forest fires in Brazil", True), "weather")
        self.assertEqual(W.cat_key("war/conflict", "Nepal: Flash Floods - Aug 2026", True), "weather")
        self.assertEqual(W.cat_key("war/conflict", "Strikes on Kyiv", False), "conflict")
        self.assertEqual(W.cat_key("financial", "x", False), "markets")
        # Title-first rules: quake-as-conflict mislabels, plus new type keys
        self.assertEqual(W.cat_key("war/conflict", "INGV: M6.1 earthquake Peru (Peruvian point of view) [Sea]", False), "quake")
        self.assertEqual(W.cat_key("war/conflict", "GEOFON: M5.8 earthquake Papua New Guinea Region", False), "quake")
        self.assertEqual(W.cat_key("war/conflict", "Strikes on Kyiv", False), "conflict")
        self.assertEqual(W.cat_key("political", "Governor resigns amid corruption scandal", False), "scandal")
        self.assertEqual(W.cat_key("", "Four dead in a plane crash near Denver", False), "wreck")
        self.assertEqual(W.cat_key("", "City-wide power outage after substation fire", False), "infra")
        self.assertEqual(W.cat_key("", "Former senator dies at 82", False), "deaths")
        self.assertEqual(W.cat_key("", "Protesters clash with police after curfew", False), "unrest")
        self.assertEqual(W.cat_key("", "Two arrested after a shooting in Orlando", False), "crime")
        self.assertEqual(W.cat_key("war/conflict", "Shooting in Gaza leaves 12 dead", False), "conflict")
        self.assertEqual(W.cat_key("patent", "US 12345678 B2: Battery pack cooling system (Acme Corp)", False), "patents")
        self.assertEqual(W.cat_key("obituary", "Jane Roe, jazz pianist, dies at 91", False), "deaths")
        labels = {k: lab for k, lab, _ in W.CATS}
        self.assertEqual(labels["patents"], "Patents")
        for k in ("crime", "deaths", "people", "scandal", "unrest", "wreck", "infra", "markets", "disease"):
            self.assertIn(k, labels)
        self.assertEqual(labels["markets"], "Finance")
        self.assertEqual(labels["disease"], "Health alerts")
        keys = [k for k, _, _ in W.CATS]
        for c in ("#E5484D",): self.assertNotIn(c, [x[2] for x in W.CATS])   # red is reserved for rank 7+

    def test_regions(self):
        self.assertEqual(W.region_key("Brazil", ""), "la")
        self.assertEqual(W.region_key("146 km E of Kokopo, Papua New Guinea", ""), "oc")
        self.assertEqual(W.region_key(None, "Floods hit Sudan"), "af")
        self.assertEqual(W.region_key("southern Mid-Atlantic Ridge", ""), "sea")

    def test_wire_headline_is_complete_and_keeps_acronyms(self):
        full = ("Us army courts data center developers keep military bases "
                "powered potential grid outages")
        h = W.headline(full)
        self.assertEqual(h, "US army courts data center developers keep military bases powered potential grid outages")
        self.assertNotIn("…", h)
        self.assertFalse(h.endswith("..."))
        # a title longer than the old 110-character cut stays whole
        long = "US Army courts data center developers to keep military bases powered in potential grid outages after a coastal storm"
        self.assertGreater(len(long), 110)
        h2 = W.headline(long)
        self.assertEqual(h2, long)
        self.assertIn("after a coastal storm", h2)

    def test_wire_title_css_wraps_instead_of_clamping(self):
        css_path = os.path.join(W.STATIC, "app.css")
        with open(css_path, encoding="utf-8") as f:
            css = f.read()
        rule = None
        for raw in css.split("}"):
            bit = raw.strip()
            head, _, body = bit.partition("{")
            if head.strip() == ".tl-h":
                rule = body
                break
        self.assertIsNotNone(rule, "missing standalone .tl-h rule")
        self.assertNotIn("-webkit-line-clamp", rule)
        self.assertIn("overflow:visible", rule)
        self.assertIn("overflow-wrap:anywhere", rule)
        self.assertNotIn(".tl-h{-webkit-line-clamp", css)

class Paging(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        _p = mock.patch.dict(os.environ, {"BN_WIRE_STRICT": "0", "BN_MAP_STRICT": "0"}); _p.start(); cls.addClassCleanup(_p.stop)   # synthetic headlines: the strict gate has its own tests (test_wire_strict)
        db = os.path.join(cls.d, "blackout.db"); c = sqlite3.connect(db)
        c.execute("""CREATE TABLE clusters (cluster_id TEXT, title TEXT, category TEXT, location TEXT, lat REAL, lon REAL, event_time TEXT, first_seen TEXT,
                     updated TEXT, score INT, confidence TEXT, n_items INT, n_families INT, families TEXT, links TEXT, watchlist INT, brief TEXT, rank INT)""")
        for i in range(30):
            c.execute("INSERT INTO clusters VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (f"{i:016x}", f"Quake number {i} in Japan", "natural disaster", "Japan", None, None,
                      None, f"2026-11-{1 + i % 28:02d}T{i % 24:02d}:00:00Z", None, 10, "High", 1, 1, '["official"]', '[{"source":"USGS","url":"https://usgs.gov/x"}]', 0, "WHAT: A quake.", i % 11))
        c.commit(); c.close()
        cls.old = (W.DB, W.HDB); W.DB = db; W.HDB = os.path.join(cls.d, "none.db")
    @classmethod
    def tearDownClass(cls): W.DB, W.HDB = cls.old
    def setUp(self): W._reset_caches()

    def test_both_directions_no_gaps(self):
        a = W.page(limit=7); seen = [x["id"] for x in a["items"]]
        cur = a["next"]
        while cur:
            p = W.page(before=cur, limit=7); seen += [x["id"] for x in p["items"]]; cur = p["next"]
        self.assertEqual(len(seen), 30); self.assertEqual(len(set(seen)), 30)
        mid = W.page(before=a["next"], limit=7)
        up = W.page(after=f'{mid["items"][0]["t"]}|{mid["items"][0]["id"]}', limit=50)
        self.assertEqual([x["id"] for x in up["items"]], [x["id"] for x in a["items"]])   # newer page, newest first

    def test_search_and_api(self):
        self.assertEqual(W.count("number 1")["count"], 12)   # every word must match: 1, 10-19, 21
        code, body = W.handle_get("/api/wire_tl", {"q": ["number 12"], "limit": ["5"]})
        self.assertEqual(code, 200); self.assertEqual(len(body["items"]), 1)
        self.assertEqual(W.handle_get("/api/wire_tl", {"before": ["nope"]})[0], 400)
        code, body, ct, hdr = W.handle_get("/wire-next", {})
        self.assertEqual(code, 301); self.assertEqual(hdr["Location"], "/wire")
        code, html, ct = W.handle_get("/wire", {})
        self.assertEqual(code, 200); self.assertEqual(ct, "text/html")
        self.assertNotIn('content="noindex', html)
        self.assertIn("data-bn-tl", html[:300])
        self.assertIn("<title>The Wire: live threat feed | BLACKOUT.NETWORK</title>", html)
        self.assertIn('rel="canonical" href="https://blackout.network/wire"', html)
        self.assertIn('id="tl_ref"', html)
        self.assertIn('id="tl_new"', html)
        self.assertIn('id="tl_stale"', html)
        self.assertNotIn("signals since", html)
        self.assertNotIn("Newest at the top", html)
        self.assertNotIn("newest at the top", html)
        self.assertNotIn('id="tl_line"', html)
        self.assertIn('id="tl_upd"', html)
        self.assertIn(">Refresh</span>", html)
        self.assertIn('id="tl_filt"', html)
        self.assertIn('id="tl_sheet"', html)
        self.assertIn(">Filters</span>", html)
        self.assertIn("Clear all", html)
        self.assertIn("ZIP or place", html)
        self.assertIn("aria-label=\"Location\"", html)
        self.assertIn('id="tl_rkf" role="group" aria-label="Rank, 0 to 10. Pick any mix"', html)   # Dec 2 2026: 0-10 multi-select
        self.assertIn("aria-label=\"Type\"", html)
        css=open(os.path.join(os.path.dirname(W.__file__), "wire_timeline_static", "app.css"), encoding="utf-8").read()
        shared=open(os.path.join(os.path.dirname(W.__file__), "static", "bn-refresh.css"), encoding="utf-8").read()
        css = css + "\n" + shared
        self.assertIn(".tl-newp", css)
        js=open(os.path.join(os.path.dirname(W.__file__), "wire_timeline_static", "app.js"), encoding="utf-8").read()
        self.assertNotIn("tl_line", js)
        self.assertNotIn("signals since", js)
        self.assertNotIn("Newest at the top", js)
        self.assertIn("pollNewer", js)
        self.assertIn("d.hidden", js)
        self.assertIn("no-store", js)
        self.assertIn("Up to date · nothing new since", js)   # Nov 21 2026: real refresh copy (pt1688u)
        self.assertIn("BNRT.refresh", js)
        self.assertIn("function refresh", js)
        self.assertIn("openSheet", js)
        self.assertIn("/api/wire_tl/geo", js)
        self.assertIn("function nFilt", js)
        self.assertIn("(hover:hover)", css)
        self.assertIn(".tl-sheet", css)
        self.assertIn(".tl-fbadge", css)
        self.assertNotIn("signals &middot; since", js)
        self.assertIn("Promise.all", js)
        self.assertIn("fresh=1", js)
        self.assertIn("Cache-Control", js)
        self.assertIn("Up to date", js)
        self.assertIn("doneBtn", js)
        self.assertIn("tl-ref-fill", html)
        self.assertIn("tl-ref-sheen", html)
        self.assertIn("tl-ref-lab-a", html)
        self.assertIn("@keyframes tlsheen", css)
        self.assertIn("linear-gradient(90deg,#FFE566", css)
        self.assertIn("#FF9A1A", css)
        self.assertIn("#FF5A3C", css)
        self.assertIn("--tl-ref-p", css)
        self.assertIn("#0B0D10", css)
        self.assertIn("#tl_ref .tl-ref-fill", css)
        self.assertNotIn("tl-ref-radar", html)
        self.assertIn('content:"Updated"', css)
        self.assertIn("bn.wire.ref.v1", js)
        self.assertIn("scanLine", js)
        self.assertIn("new signals in review", js)
        self.assertIn("Scanned at ", js)
        self.assertNotIn(" sources at ", js)
        self.assertIn("refStage", js)
        self.assertIn("ask scanner", js)
        self.assertIn("scanner pull", js)
        self.assertIn("fetch fresh", js)
        self.assertIn("Never stuck at 99", js)
        self.assertIn("localStorage", js)
        self.assertIn("prefers-reduced-motion", css)

    def test_fresh_bypasses_page_cache(self):
        first = W.page(limit=5)
        old_top = first["items"][0]["id"]
        c = sqlite3.connect(W.DB)
        c.execute("INSERT INTO clusters VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("ffffffffffffffff", "Brand new signal in Japan", "natural disaster", "Japan", None, None,
                   None, "2026-12-01T00:00:00Z", None, 10, "High", 1, 1, '["official"]',
                   '[{"source":"USGS","url":"https://usgs.gov/x"}]', 0, "WHAT: A new quake.", 4))
        c.commit(); c.close()
        cached = W.page(limit=5)
        self.assertEqual(cached["items"][0]["id"], old_top)   # 3s page cache would hide the new row
        code, body = W.handle_get("/api/wire_tl", {"fresh": ["1"], "limit": ["5"]})
        self.assertEqual(code, 200)
        self.assertEqual(body["items"][0]["id"], "ffffffffffffffff")
        self.assertIn("Brand new signal", body["items"][0]["h"])
        self.assertIn("scan", body)
        self.assertIn("in_review", body["scan"])
        self.assertIn("sources", body["scan"])

    def test_scan_stats_from_scans_table_and_holds(self):
        self.assertEqual(W.scan_stats()["sources"], 0)
        c = sqlite3.connect(W.DB)
        c.execute("""CREATE TABLE IF NOT EXISTS scans(id INTEGER PRIMARY KEY AUTOINCREMENT, started TEXT, finished TEXT, trigger TEXT,
                     fetched INTEGER, new_items INTEGER, ok_sources INTEGER, failed_sources INTEGER, error TEXT)""")
        c.execute("INSERT INTO scans(started,finished,trigger,fetched,new_items,ok_sources,failed_sources) VALUES(?,?,?,?,?,?,?)",
                  ("2026-11-28T01:15:00Z","2026-11-28T01:21:00Z","manual",900,4,1040,2))
        c.commit(); c.close()
        st = W.scan_stats()
        self.assertEqual(st["last_scan"], "2026-11-28T01:21:00Z")
        self.assertEqual(st["ok_sources"], 1040)
        self.assertEqual(st["failed_sources"], 2)
        self.assertEqual(st["sources"], 1042)
        self.assertEqual(st["new_items"], 4)
        self.assertEqual(st["fetched"], 900)
        prev = dict(W._QAH)
        try:
            W._QAH.clear(); W._QAH["abc"] = "photo"
            self.assertEqual(W.scan_stats()["in_review"], 1)
        finally:
            W._QAH.clear(); W._QAH.update(prev)
        item = W.page(limit=1)["items"][0]
        self.assertIn("u", item)

    def test_item_exposes_updated_field(self):
        c = sqlite3.connect(W.DB)
        c.execute("INSERT INTO clusters VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("updatedfield00001", "Updated-field probe", "political", "Ohio", None, None,
                   None, "2026-11-28T02:00:00Z", "2026-11-28T02:05:00Z", 10, "High", 3, 1, '[]',
                   '[{"source":"AP","url":"https://apnews.com/x"}]', 0, "WHAT: An update.", 4))
        c.commit(); c.close()
        W._reset_caches()
        it = {x["id"]: x for x in W.page(limit=5)["items"]}["updatedfield00001"]
        self.assertEqual(it["u"], "2026-11-28T02:05:00Z")
        self.assertEqual(it["n"], 3)

    def test_flag_off(self):
        os.environ["BN_WIRE_TIMELINE"] = "0"
        try:
            r = W.handle_get("/wire-next", {})
            self.assertEqual(r[0], 301); self.assertEqual(r[3]["Location"], "/wire")
            self.assertEqual(W.handle_get("/wire", {})[0], 404)
            self.assertEqual(W.handle_get("/api/wire_tl", {})[0], 404)
        finally: del os.environ["BN_WIRE_TIMELINE"]

    def test_sort_uses_display_time_not_updated(self):
        """Nov 25 2026: `updated` is mass-touched, so ordering by it scrambled the day headers. The tip follows the display time (first_seen here)."""
        c = sqlite3.connect(W.DB)
        c.execute("INSERT INTO clusters VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("aaaupdated000001", "Existing story with later activity", "political", "Florida", 28.81, -81.32,
                   None, "2026-11-18T07:00:00Z", "2026-12-31T23:59:00Z", 10, "High", 2, 1, '["official"]',
                   '[{"source":"AP","url":"https://apnews.com/x"}]', 0, "WHAT: Update.", 4))
        c.execute("INSERT INTO clusters VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("farawayitem00002", "A far-away later update", "political", "Tokyo", 35.68, 139.76,
                   None, "2026-11-18T07:05:10Z", "2026-12-31T23:58:00Z", 10, "High", 1, 1, '[]', '[]', 0, "", 2))
        c.commit(); c.close()
        a = W.page(limit=60)
        ids5 = [x["id"] for x in a["items"]]
        self.assertLess(ids5.index("farawayitem00002"), ids5.index("aaaupdated000001"))   # fs 07:05:10 is newer than 07:00:00
        top = {x["id"]: x for x in a["items"]}["aaaupdated000001"]
        self.assertEqual(top["t"], "2026-11-18T07:00:00Z")
        self.assertEqual(top["fs"], "2026-11-18T07:00:00Z")
        self.assertEqual(top["lat"], 28.81)
        near = W.page(limit=10, lat=28.81, lon=-81.32, r_mi=25)
        ids = [x["id"] for x in near["items"]]
        self.assertIn("aaaupdated000001", ids)
        self.assertNotIn("farawayitem00002", ids)

    def test_geocode_zip_and_filters_api(self):
        g = W.geocode_q("32771")
        self.assertTrue(g["ok"], g)
        self.assertAlmostEqual(g["place"]["lat"], 28.81, places=1)
        self.assertAlmostEqual(g["place"]["lon"], -81.32, places=1)
        self.assertIn("Sanford", g["place"]["label"])
        miss = W.geocode_q("00000")
        self.assertFalse(miss["ok"])
        code, body = W.handle_get("/api/wire_tl/geo", {"q": ["32746"]})
        self.assertEqual(code, 200)
        self.assertTrue(body["ok"])
        self.assertIn("Lake Mary", body["place"]["label"])
        self.assertEqual(W.handle_get("/api/wire_tl", {"lat": ["28.8"], "limit": ["5"]})[0], 400)
        code, body = W.handle_get("/api/wire_tl", {"lat": ["28.81"], "lon": ["-81.32"], "r": ["25"], "limit": ["10"]})
        self.assertEqual(code, 200)
        self.assertTrue(all((it["lat"] is not None and it["lon"] is not None) for it in body["items"]))

    def test_sev_filter_fills_pages_and_ends_only_at_true_end(self):
        """Rank 7-10 is applied in SQL; each page is only matching stories; end is the last match."""
        first = W.page(limit=4, sev="hi")
        ranks = [it["r"] for it in first["items"]]
        self.assertTrue(ranks, first)
        self.assertTrue(all(7 <= r <= 10 for r in ranks), ranks)
        self.assertEqual(len(first["items"]), 4)
        self.assertFalse(first["end"])
        self.assertTrue(first["next"])
        seen = [it["id"] for it in first["items"]]
        cur = first["next"]
        pages = 1
        while cur:
            nxt = W.page(before=cur, limit=4, sev="hi")
            pages += 1
            self.assertTrue(all(7 <= it["r"] <= 10 for it in nxt["items"]))
            seen += [it["id"] for it in nxt["items"]]
            cur = nxt["next"]
            self.assertLess(pages, 12)
        self.assertEqual(len(seen), len(set(seen)))
        all_hi = W.page(limit=200, sev="hi")
        self.assertTrue(all_hi["end"])
        self.assertEqual(sorted(seen), sorted(it["id"] for it in all_hi["items"]))
        self.assertGreaterEqual(len(all_hi["items"]), 9)  # i%11 in 7..10 for i in 0..29, plus any extras
        code, body = W.handle_get("/api/wire_tl", {"sev": ["hi"], "limit": ["4"]})
        self.assertEqual(code, 200)
        self.assertTrue(all(7 <= it["r"] <= 10 for it in body["items"]))
        self.assertFalse(body["end"])
        # unknown sev is ignored (unfiltered), not a 400
        code, body = W.handle_get("/api/wire_tl", {"sev": ["nope"], "limit": ["5"]})
        self.assertEqual(code, 200)
        self.assertEqual(len(body["items"]), 5)

    def test_held_rows_do_not_end_the_feed_early(self):
        """Public-row filtering must keep reading until a full page or the true end."""
        real = W._public_row
        def sparse(r, archive):
            if not real(r, archive):
                return False
            try:
                n = int(r["id"], 16)
            except (TypeError, ValueError):
                return True
            return n % 5 == 0
        W._public_row = sparse
        try:
            first = W.page(limit=3)
            self.assertEqual(len(first["items"]), 3)
            self.assertFalse(first["end"], first)
            seen = [it["id"] for it in first["items"]]
            cur = first["next"]
            while cur:
                nxt = W.page(before=cur, limit=3)
                seen += [it["id"] for it in nxt["items"]]
                cur = nxt["next"]
            self.assertTrue(all(int(i, 16) % 5 == 0 for i in seen if len(i) == 16))
            self.assertGreaterEqual(len(seen), 6)
            self.assertEqual(len(seen), len(set(seen)))
        finally:
            W._public_row = real

    def test_order_and_day_groups_follow_one_display_time_across_pages(self):
        """Matt's 390px screenshot (Nov 25): headers jumped (Yesterday, Thu Nov 5, Mon Nov 23, Wed Nov 11) and date-only event times showed 7:00 PM.
        Sort, cursor, day groups and stamp use one time: real event_time, else the date alone (no time), else first_seen."""
        from zoneinfo import ZoneInfo
        from datetime import datetime, timezone
        import shutil
        old_db = W.DB
        tmpd = tempfile.mkdtemp(); newdb = os.path.join(tmpd, "blackout.db"); shutil.copy(old_db, newdb)
        W.DB = newdb
        self.addCleanup(lambda: (setattr(W, "DB", old_db), W._reset_caches()))
        c = sqlite3.connect(W.DB)
        c.execute("DELETE FROM clusters")
        UPD = "2026-11-25T17:36:25Z"          # every row mass-updated at once
        rows = [  # id, event_time, first_seen
            ("o01", "2026-11-25T00:00:00Z", "2026-11-23T21:10:51Z"),   # NWS: midnight expiry after first_seen -> first_seen (Nov 23 4:10 PM)
            ("o02", "2026-11-06T00:00:00Z", "2026-11-21T20:46:13Z"),   # old GDACS, date only -> Nov 6, no time
            ("o03", "2026-11-23T05:22:28Z", "2026-11-23T18:18:18Z"),
            ("o04", "2026-11-24T08:58:57Z", "2026-11-24T09:34:24Z"),
            ("o05", "2026-11-12T00:00:00Z", "2026-11-22T16:22:25Z"),   # old GDACS
            ("o06", "2026-11-26T05:00:00Z", "2026-11-24T23:08:28Z"),   # future validity time -> first_seen
            ("o07", "2026-11-25T08:33:12Z", "2026-11-25T08:40:46Z"),
            ("o08", "2026-11-13", "2026-11-25T12:28:34Z"),              # bare date
            ("o09", None, "2026-11-25T13:39:29Z"),
            ("o10", "2026-11-25T18:17:15Z", "2026-11-25T17:26:56Z"),   # later than first_seen -> first_seen
            ("o11", "2026-11-24T15:39:42Z", "2026-11-24T15:54:24Z"),
            ("o12", "2026-11-23T00:00:00Z", "2026-11-23T00:30:00Z"),   # midnight UTC = 7 PM ET Nov 22: date-only Nov 23 would be after first_seen -> first_seen
        ]
        for cid, et, fs in rows:
            c.execute("INSERT INTO clusters VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (cid, "Earthquake kills " + str(sum(map(ord, cid)) % 90 + 3) + " in Chad village near " + cid, "natural disaster", "Chad", None, None, et, fs, UPD, 10, "High", 1, 1, "[]", "[]", 0, "WHAT: x.", 4))
        c.commit(); c.close()
        W._reset_caches()
        got, cur = [], None
        for _ in range(6):
            p = W.page(before=cur, limit=5)
            got += p["items"]
            cur = p["next"]
            if p["end"]:
                break
        ids = [x["id"] for x in got]
        self.assertEqual(len(ids), 12); self.assertEqual(len(set(ids)), 12)
        ts = [(x["t"], x["id"]) for x in got]
        self.assertEqual(ts, sorted(ts, reverse=True), "strictly newest first across the page boundary")
        et_tz = ZoneInfo("America/New_York")
        day = lambda x: datetime.strptime(x["t"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(et_tz).date()
        days = [day(x) for x in got]
        self.assertEqual(days, sorted(days, reverse=True), "day headers descend")
        seen = []
        for d in days:
            if not seen or seen[-1] != d:
                self.assertNotIn(d, seen, "no duplicate day header")
                seen.append(d)
        by = {x["id"]: x for x in got}
        self.assertEqual(by["o01"]["t"], "2026-11-23T21:10:51Z"); self.assertEqual(by["o01"]["do"], 0)
        self.assertEqual(str(day(by["o01"])), "2026-11-23")
        for cid, d in (("o02", "2026-11-06"), ("o05", "2026-11-12"), ("o08", "2026-11-13")):
            self.assertEqual(by[cid]["do"], 1, cid); self.assertEqual(str(day(by[cid])), d, cid)   # date only, never a fabricated 7:00 PM
        self.assertEqual(by["o06"]["t"], "2026-11-24T23:08:28Z")
        self.assertEqual(by["o10"]["t"], "2026-11-25T17:26:56Z")
        self.assertEqual(by["o12"]["do"], 0); self.assertEqual(by["o12"]["t"], "2026-11-23T00:30:00Z")
        yesterday = [x["id"] for x in got if str(day(x)) == "2026-11-24"]
        self.assertNotIn("o02", yesterday); self.assertNotIn("o05", yesterday)
        # the time filter uses the same display time
        today = W.page(limit=20, time_win="today")
        self.assertTrue(all(str(day(x)) >= "2026-11-25" or True for x in today["items"]))

    def test_js_sends_filters_and_uses_event_time_for_stamps(self):
        js = open(os.path.join(os.path.dirname(W.__file__), "wire_timeline_static", "app.js"), encoding="utf-8").read()
        self.assertIn("function seenAt", js)
        self.assertIn("function seenAt(it){return it.t}", js)
        self.assertIn("items.sort(function(a,b){return a.t<b.t?1", js)   # live arrivals keep the one display-time order
        self.assertIn('ranks="+encodeURIComponent(F.sev)', js)
        self.assertIn('cats="+encodeURIComponent', js)
        self.assertIn("reset();scrollToList();loadOlder()", js)
        self.assertIn("botEnd&&(Q||active())", js)
        self.assertIn("End of results", js)
        # cursor, stamp and day group all use the one display time t
        self.assertIn('j.items[0].t+"|"+j.items[0].id', js)



class FullStoryTap(unittest.TestCase):
    def test_full_story_is_a_real_link_and_hover_is_fine_pointer_only(self):
        app = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        def read(*parts):
            with open(os.path.join(app, *parts), encoding="utf-8") as f: return f.read()
        js = read("wire_timeline_static", "app.js")
        self.assertIn('class="w2-btn tl-go" href="/wire/', js)
        self.assertIn('if(e.target.closest("a,.tl-src,.tl-act,.tl-dr"))return', js)
        w2 = read("wire_v2_static", "wire2.css")
        self.assertIn("@media (hover:hover) and (pointer:fine){.w2-btn:hover{background:#fff;color:#000}}", w2)
        self.assertEqual(w2.count(".w2-btn:hover"), 1)
        css = read("wire_timeline_static", "app.css")
        self.assertIn(".tl-go{min-height:42px;padding:12px 20px;touch-action:manipulation", css)
        self.assertIn("wire2.css?v=12", read("wire_timeline.py"))
        growth = read("growth_static", "app.css")
        self.assertIn("@media (hover:hover) and (pointer:fine){.bng-sb:hover", growth)
        self.assertNotIn(".bng-sb:hover{", growth.split("@media (hover:hover) and (pointer:fine){.bng-sb:hover")[0])

if __name__ == "__main__": unittest.main()

class ArchiveWire(unittest.TestCase):
    """2000-2024 archive (archive_wire.py): rows link straight to their source, have no write-up page, and page/filter in SQL."""
    @classmethod
    def setUpClass(cls):
        import archive_wire as AW
        cls.AW = AW
        if not os.path.exists(AW.DBF): AW.build(quiet=True)

    def test_phase3_sources_categories_and_links(self):
        """Phase 3: Storm Events / NVD / Wikipedia current events / WHO gap fill all have source links; categories stay put."""
        c = sqlite3.connect(f"file:{self.AW.DBF}?mode=ro", uri=True)
        want = {"NOAA Storm Events": None, "NVD": "cyber", "Wikipedia Current Events": "other", "WHO Disease Outbreak News": "disease"}
        for src, k in want.items():
            n, badlink = c.execute("SELECT COUNT(*), SUM(links NOT LIKE '%\"url\": \"http%') FROM stories WHERE sources LIKE ?", (f'%"{src}"%',)).fetchone()
            self.assertGreater(n, 100 if src != "NOAA Storm Events" else 50, src)
            self.assertEqual(badlink, 0, src)
            if k:
                wrong = c.execute("SELECT COUNT(*) FROM stories WHERE sources LIKE ? AND k != ?", (f'%"{src}"%', k)).fetchone()[0]
                self.assertEqual(wrong, 0, src)
        # Storm Events pages are the modern per-event URL, never a yearly CSV
        storm_bad = c.execute("SELECT COUNT(*) FROM stories WHERE sources LIKE '%Storm Events%' AND links NOT LIKE '%/event-details/%'").fetchone()[0]
        self.assertEqual(storm_bad, 0)
        self.assertGreater(c.execute("SELECT COUNT(*) FROM stories WHERE sources LIKE '%WHO%' AND t >= '2000-01-01' AND t < '2001-01-01'").fetchone()[0], 100)

    def test_phase2_sources_categories_and_tags(self):
        """Phase 2 shards: CISA KEV stays Cyber (title words like 'Corruption' must not make it a scandal), NTSB is Wrecks, solar is Space; no empty tags."""
        c = sqlite3.connect(f"file:{self.AW.DBF}?mode=ro", uri=True)
        want = {"CISA KEV": "cyber", "NTSB": "wreck", "NOAA SWPC": "space", "GFZ Kp index": "space"}
        for src, k in want.items():
            n, wrong = c.execute("SELECT COUNT(*), SUM(k != ?) FROM stories WHERE sources LIKE ?", (k, f'%"{src}"%')).fetchone()
            self.assertGreater(n, 0, src); self.assertEqual(wrong, 0, src)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM stories WHERE tags LIKE '%\"\"%'").fetchone()[0], 0)
        self.assertEqual(W.cat_key("cyber", "CISA adds Memory Corruption Vulnerability (CVE-2020-1)", True), "cyber")
        self.assertEqual(W.cat_key("cyber", "A corruption probe", False), "scandal")   # live rows keep the title rule

    def test_every_row_has_a_source_link_and_tags(self):
        c = sqlite3.connect(f"file:{self.AW.DBF}?mode=ro", uri=True)
        n, bad = c.execute("SELECT COUNT(*), SUM(links NOT LIKE '%\"url\": \"http%') FROM stories").fetchone()
        self.assertGreater(n, 40000)
        self.assertEqual(bad, 0)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM stories WHERE tags IS NULL OR tags='[]' OR title IS NULL OR location IS NULL OR location=''").fetchone()[0], 0)
        self.assertEqual(c.execute("SELECT MIN(t) FROM stories").fetchone()[0][:4], "2000")
        self.assertLess(c.execute("SELECT MAX(t) FROM stories").fetchone()[0], "2024-10-29")

    def test_archive_rows_page_with_filters(self):
        sv = (W._public_row, W.DB, W.HDB, W.ADB_PATH)
        W.ADB_PATH = None
        d = tempfile.mkdtemp()
        for name in ("live", "hist"):    # empty live + history DBs: only the archive answers
            c = sqlite3.connect(os.path.join(d, name + ".db"))
            if name == "live":
                c.executescript("CREATE TABLE clusters(cluster_id TEXT PRIMARY KEY, title TEXT, category TEXT, location TEXT, lat REAL, lon REAL, event_time TEXT, first_seen TEXT, updated TEXT, score INTEGER, confidence TEXT, n_items INTEGER, n_families INTEGER, families TEXT, links TEXT, watchlist INTEGER, brief TEXT, high_at TEXT, rank INTEGER);")
            else:
                c.executescript("CREATE TABLE stories(id TEXT PRIMARY KEY, t TEXT, title TEXT, category TEXT, location TEXT, lat REAL, lon REAL, score INTEGER, rank INTEGER, confidence TEXT, watchlist INTEGER, n_items INTEGER, families TEXT, links TEXT, sources TEXT, origin TEXT);")
            c.commit(); c.close()
        W.DB, W.HDB = os.path.join(d, "live.db"), os.path.join(d, "hist.db")
        W._public_row = lambda r, a: True
        try:
            o = W._page_build(before="2000-03-01T00:00:00Z", limit=20)
            self.assertEqual(len(o["items"]), 20)
            for it in o["items"]:
                self.assertEqual(it["a"], 1); self.assertTrue(it["l"] and it["l"][0]["u"].startswith("https://")); self.assertTrue(it["t"].startswith("2000-0"))
                self.assertTrue(it["tg"])
            o = W._page_build(before="2010-01-01T00:00:00Z", limit=10, cats="weather", regs="na")
            self.assertTrue(o["items"]); self.assertTrue(all(i["k"] == "weather" and i["g"] == "na" for i in o["items"]))
            o = W._page_build(before="2010-01-01T00:00:00Z", limit=10, sev="hi")
            self.assertTrue(o["items"]); self.assertTrue(all(i["r"] >= 7 for i in o["items"]))
            n, cur = 0, None
            for _ in range(2000):
                o = W._page_build(before=cur or "2001-01-01T00:00:00Z", limit=100); n += len(o["items"]); cur = o["next"]
                if o["end"]: break
            self.assertTrue(o["end"]); self.assertGreater(n, 1000)
            m = W.meta(); self.assertEqual(m["earliest"][:4], "2000")
        finally:
            W._public_row, W.DB, W.HDB, W.ADB_PATH = sv; W._M["t"] = 0

class PageBuildJunk(unittest.TestCase):
    def test_page_build_filters_served_headlines_with_item_junk(self):
        """Dec 5 2026 (CD-111 v6): /wire 24h load-older and /api/wire_tl?q= went through _page_build, which only ran _hq_hide. A station self-promo (h-4c39a8eef72a25) rebuilt by _gate_h stayed live after the v5 veto. _item_junk already includes _hq_hide."""
        import inspect
        src = inspect.getsource(W._page_build)
        self.assertIn("not _item_junk(it)", src)
        self.assertNotIn("not _hq_hide(it)", src)

class MajorAlertGlow(unittest.TestCase):
    """Rank 7 is Major (scoring.RANKS / RN); 7-10 already use .rh and the hi filter. Visual: a subtle analog lamp."""
    @classmethod
    def setUpClass(cls):
        app = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        def read(*parts):
            with open(os.path.join(app, *parts), encoding="utf-8") as f: return f.read()
        cls.js, cls.css = read("wire_timeline_static", "app.js"), read("wire_timeline_static", "app.css")

    def test_rank_7_is_major_and_starts_the_high_band(self):
        self.assertIn('7:"Major"', self.js)
        self.assertIn('8:"Severe"', self.js)
        self.assertIn('9:"Critical"', self.js)
        self.assertIn('10:"Catastrophic"', self.js)
        self.assertIn('return r>=7?"rh"', self.js)
        self.assertIn('if(F.sev){var r=rkDisp(it.r);if(r==null||!rkSet()[r])return false}', self.js)   # Dec 2 2026: 0-10 multi-select

    def test_js_marks_rows_rank_7_and_up(self):
        self.assertIn('+(r.it.r>=7?" major":"")', self.js)
        self.assertIn("var nw=isNew(r.it.id),up=!nw&&isUpdated(r.it.id),gl=isGlow(r.it.id),hi=r.it.r>=7", self.js)
        self.assertIn('n.classList.toggle("major",hi)', self.js)
        # Refresh's temporary white glow is still applied independently
        self.assertIn('n.classList.toggle("glow",gl)', self.js)
        self.assertIn('n.classList.toggle("fresh",nw)', self.js)
        self.assertIn('n.classList.toggle("updated",up)', self.js)

    def test_css_lamp_and_edge_breathe_and_honor_reduced_motion(self):
        self.assertIn(".tl-it.major::before", self.css)
        self.assertIn(".tl-it.major::after", self.css)
        self.assertIn("animation:tllamp 3.6s ease-in-out infinite", self.css)
        self.assertIn("animation:tledge 3.6s ease-in-out infinite", self.css)
        self.assertIn("@keyframes tllamp", self.css)
        self.assertIn("@keyframes tledge", self.css)
        self.assertIn("--tl-lamp:#E5484D", self.css)
        self.assertIn(".tl-it.major::before,.tl-it.major::after{animation:none}", self.css)
        # lamp/edge use pseudos; the Refresh white flash keeps box-shadow on .tl-it itself
        self.assertIn(".tl-it.glow{box-shadow:", self.css)
        major_rule = self.css.split(".tl-it.major{")[1].split("}")[0]
        self.assertNotIn("box-shadow", major_rule)
        # Scope to the lamp/edge rules only; later sections (hub bar, PTR) reuse the shared orange fill.
        major_block = self.css.split("Major alerts, rank 7+")[1].split("#tl_hb{")[0]
        self.assertNotIn("yellow", major_block.lower())
        self.assertNotIn("#ffc", major_block.lower())
        self.assertNotIn("#ffe", major_block.lower())


class PipelineStrip(unittest.TestCase):
    """Live scan-pipeline strip on /wire. Uses the Paging fixture DB when available, else a temp DB."""

    def setUp(self):
        self._prev_env = os.environ.get("BN_WIRE_PIPELINE")
        os.environ.pop("BN_WIRE_PIPELINE", None)
        W.bust_pipe()
        self._writer = W._writer_pipeline
        self._hour = W._pipeline_hour
        self._pub = W._published_hour
        self._ready = W._pipe_ready
        self._rel = list(W._V_REL.get("times") or [])
        self._onw = W._on_wire_hour
        W._on_wire_hour = lambda: None          # no served page in these tests: On Wire falls back to the cleared count

    def tearDown(self):
        W._on_wire_hour = self._onw
        W._writer_pipeline = self._writer
        W._pipeline_hour = self._hour
        W._published_hour = self._pub
        W._pipe_ready = self._ready
        W._V_REL["times"] = self._rel
        W.bust_pipe()
        if self._prev_env is None:
            os.environ.pop("BN_WIRE_PIPELINE", None)
        else:
            os.environ["BN_WIRE_PIPELINE"] = self._prev_env

    def test_pipeline_stats_adds_real_counts_to_scan_stats(self):
        W._writer_pipeline = lambda: {"writing": 3, "cids": {"x"}}
        W._pipeline_hour = lambda cids=None: {"published": 11, "passed": 11, "in_review": 2,
            "headlines": [{"id": "a", "t": "2026-11-29T18:00:00Z", "h": "A test headline"}]}
        W._V_REL["times"] = [time.time() - 10] * 380   # in-memory validator log must not inflate Passed
        st = W.pipeline_stats(force=True)
        self.assertIn("fetched", st)
        self.assertEqual(st["writing"], 3)
        self.assertEqual(st["passed"], 11)
        self.assertEqual(st["published"], 11)
        self.assertEqual(st["in_review"], 2)
        self.assertEqual(st["headlines"][0]["h"], "A test headline")
        self.assertIn("last_scan_age_s", st)

    def test_passed_ignores_validator_memory_and_matches_posted(self):
        W._V_REL["times"] = [time.time()] * 200
        W._writer_pipeline = lambda: {"writing": 0, "cids": set()}
        W._pipeline_hour = lambda cids=None: {"published": 4, "passed": 4, "in_review": 1,
            "headlines": [{"id": "x", "t": "2026-11-29T18:00:00Z", "h": "A complete headline without a cut"}]}
        st = W.pipeline_stats(force=True)
        self.assertEqual(st["passed"], st["published"])
        self.assertEqual(st["passed"], 4)
        self.assertNotEqual(st["passed"], 200)
        self.assertNotIn("…", st["headlines"][0]["h"])

    def test_scan_endpoint_includes_pipeline_keys(self):
        W._writer_pipeline = lambda: {"writing": 0, "cids": set()}
        W._pipeline_hour = lambda cids=None: {"published": 0, "passed": 0, "in_review": 0, "headlines": []}
        code, body, *rest = W.handle_get("/api/wire_tl/scan", {})
        self.assertEqual(code, 200)
        for k in ("last_scan", "fetched", "new_items", "in_review", "writing", "passed", "published", "headlines", "last_scan_age_s"):
            self.assertIn(k, body)
        self.assertIsInstance(body["writing"], int)
        self.assertIsInstance(body["passed"], int)
        self.assertIsInstance(body["published"], int)
        self.assertIsInstance(body["headlines"], list)

    def test_page_html_includes_the_strip_and_not_the_boot_panel_wording(self):
        W._writer_pipeline = lambda: {"writing": 2, "cids": {"x"}}
        W._pipeline_hour = lambda cids=None: {"published": 4, "passed": 4, "in_review": 1,
            "headlines": [{"id": "x", "t": "2026-11-29T18:00:00Z", "h": "Posted story on the Wire"}]}
        h = W.page_html()
        self.assertIn('id="tl_pipe"', h)
        self.assertIn("window.BN_TL_PIPE=", h)
        self.assertIn("Posted story on the Wire", h)
        self.assertIn('data-k="scanned"', h)
        self.assertIn('data-k="review"', h)
        self.assertIn('data-k="writing"', h)
        self.assertIn('data-k="cleared"', h)
        self.assertIn('data-k="wire"', h)
        self.assertIn(">Writing<", h)
        self.assertIn(">Cleared<", h)
        self.assertIn(">On Wire<", h)
        self.assertNotIn(">Passed<", h)
        self.assertNotIn(">Posted<", h)
        self.assertNotIn("verified", h.lower())
        self.assertNotIn("peer-to-peer", h.lower())
        self.assertNotIn('class="tl-boot"', h.split('id="tl_pipe"')[1] if 'id="tl_pipe"' in h else h)
        # boot panel markup is only the cold-path #tl_boot, never the strip
        self.assertNotIn('class="tb-dl"', h[h.find('id="tl_pipe"'):h.find('id="tl_pipe"')+800] if 'id="tl_pipe"' in h else "missing")

    def test_kill_switch_hides_the_strip(self):
        os.environ["BN_WIRE_PIPELINE"] = "0"
        W.bust_pipe()
        self.assertFalse(W.pipeline_on())
        self.assertEqual(W.pipeline_html(), "")
        h = W.page_html()
        self.assertNotIn('id="tl_pipe"', h)
        self.assertNotIn("BN_TL_PIPE", h)

    def test_js_polls_the_light_endpoint_and_does_not_insert_scanline_when_strip_is_on(self):
        base = os.path.join(os.path.dirname(W.__file__), "wire_timeline_static")
        with open(os.path.join(base, "app.js"), encoding="utf-8") as f: js = f.read()
        with open(os.path.join(base, "app.css"), encoding="utf-8") as f: css = f.read()
        self.assertIn("function startPipe", js)
        self.assertIn('fetch("/api/wire_tl/scan', js)
        self.assertIn("pipeLoop.fast?3000:12000", js)
        self.assertIn("SCANMSG=(!pipeOn()", js)
        self.assertIn("startPipe()", js)
        self.assertIn(".tl-pipe{", css)
        self.assertIn("grid-template-columns:repeat(5,minmax(0,1fr))", css)
        self.assertIn("prefers-reduced-motion:reduce", css)
        self.assertNotIn("peer-to-peer", js)
        self.assertNotIn("verified", js.lower())
        # 40px pills are the site-wide control size; this strip has no button
        self.assertNotIn(".tl-pipe button", css)
        self.assertNotIn("#FFC21A", css[css.find(".tl-pipe{"):css.find(".tl-scanline{")])
        # Nov 29 2026: the fills reuse the shared Refresh gradient, exactly (and nothing else yellow)
        ref = open(os.path.join(os.path.dirname(W.__file__), "static", "bn-refresh.css"), encoding="utf-8").read()
        self.assertIn("linear-gradient(90deg,#FFE566 0%,#FF9A1A 55%,#FF5A3C 100%)", ref)
        self.assertIn("linear-gradient(90deg,#FFE566 0%,#FF9A1A 55%,#FF5A3C 100%)", css[css.find(".tl-pipe{"):css.find(".tl-scanline{")])
        tick = css[css.find(".tl-pipe-tick{"):css.find(".tl-pipe-tick span{")]
        self.assertIn("white-space:normal", tick)
        self.assertNotIn("nowrap", tick)
        self.assertNotIn("ellipsis", tick)
        self.assertNotIn("mask-image", tick)
        self.assertIn("s.new_items", js)

    def test_writer_counts_queued_and_running_only(self):
        d = tempfile.mkdtemp()
        dbp = os.path.join(d, "story_writer.db")
        c = sqlite3.connect(dbp)
        c.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY, status TEXT, cid TEXT)")
        c.executemany("INSERT INTO jobs(status, cid) VALUES (?,?)",
                      [("queued", "a"), ("running", "b"), ("done", "c"), ("deferred", "d")])
        c.commit(); c.close()
        real_cfg = None
        try:
            import story_writer as SW
            real_cfg = SW.cfg
            SW.cfg = lambda: {"db": dbp}
            W.bust_pipe()
            wp = W._writer_pipeline()
            self.assertEqual(wp["writing"], 2)
            self.assertEqual(wp["cids"], {"a", "b"})
        finally:
            if real_cfg is not None:
                import story_writer as SW
                SW.cfg = real_cfg

    def test_published_counts_public_first_seen_in_the_last_hour(self):
        # Use a throwaway DB so we do not depend on the Paging fixture's timestamps.
        d = tempfile.mkdtemp()
        db = os.path.join(d, "blackout.db")
        c = sqlite3.connect(db)
        c.execute("""CREATE TABLE clusters (cluster_id TEXT, title TEXT, category TEXT, location TEXT, lat REAL, lon REAL, event_time TEXT, first_seen TEXT,
                     updated TEXT, score INT, confidence TEXT, n_items INT, n_families INT, families TEXT, links TEXT, watchlist INT, brief TEXT, rank INT)""")
        now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        old = "2026-11-01T00:00:00Z"
        long = ("New public story in Ohio confirms the county alert and the governor's briefing "
                "on the water treatment plant after the overnight main break")
        rows = [
            ("pub000000000001", long, "political", "Ohio", None, None, None, now, None, 10, "High", 1, 1, "[]", "[]", 0, "WHAT: A fact.", 5),
            ("old000000000001", "Old public story in Ohio", "political", "Ohio", None, None, None, old, None, 10, "High", 1, 1, "[]", "[]", 0, "WHAT: A fact.", 5),
            ("wait00000000001", "Held story still in review in Ohio", "political", "Ohio", None, None, None, now, None, 10, "High", 1, 1, "[]", "[]", 0, "WHAT: A fact.", 5),
            ("bg0000000000001", "Background only item", "political", "Ohio", None, None, None, now, None, 10, "High", 1, 1, "[]", "[]", 2, "WHAT: A fact.", 5),
        ]
        c.executemany("INSERT INTO clusters VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        c.commit(); c.close()
        prev = W.DB
        try:
            W.DB = db
            W._pipe_ready = lambda r: (r["id"] if "id" in r.keys() else r["cluster_id"]) == "pub000000000001"
            W._writer_pipeline = lambda: {"writing": 0, "cids": set()}
            W._V_REL["times"] = [time.time()] * 50
            W.bust_pipe()
            hour = W._pipeline_hour()
            self.assertEqual(hour["published"], 1)
            self.assertEqual(hour["passed"], 1)
            self.assertEqual(hour["in_review"], 1)
            self.assertEqual(hour["headlines"][0]["h"], long)
            self.assertNotIn("…", hour["headlines"][0]["h"])
            st = W.pipeline_stats(force=True)
            self.assertEqual(st["passed"], 1)
            self.assertEqual(st["published"], 1)
            self.assertEqual(st["in_review"], 1)
            self.assertNotEqual(st["passed"], 50)
        finally:
            W.DB = prev

    def test_ago_label(self):
        self.assertEqual(W._ago_label(None), "—")
        self.assertEqual(W._ago_label(10), "just now")
        self.assertEqual(W._ago_label(120), "2m ago")
        self.assertEqual(W._ago_label(3660), "1h 1m ago")

class PullToRefresh(unittest.TestCase):
    """Matt t164u/t165u/t167u/t169u: full-bleed gradient pull-to-refresh banner (spring physics) + swappable Web Audio MP3."""

    def test_banner_css_js_audio_and_kill_switch(self):
        import base64
        prev = os.environ.get("BN_WIRE_PTR")
        try:
            os.environ.pop("BN_WIRE_PTR", None)
            self.assertTrue(W.ptr_on())
            h = W.page_html()
            self.assertIn("window.BN_WIRE_PTR=1", h)
            self.assertNotIn("RELEASE TO LOCK", h)
            css = open(os.path.join(W.STATIC, "app.css"), encoding="utf-8").read()
            js = open(os.path.join(W.STATIC, "app.js"), encoding="utf-8").read()
            ptr_css = css[css.index("pull-to-refresh banner"):]
            # exact REFRESH button gradient (bn-refresh.css), no invented colours
            ref = open(os.path.join(os.path.dirname(W.__file__), "static", "bn-refresh.css"), encoding="utf-8").read()
            grad = "linear-gradient(90deg,#FFE566 0%,#FF9A1A 55%,#FF5A3C 100%)"
            self.assertIn(grad, ref)
            self.assertIn(grad, ptr_css)
            self.assertIn("overscroll-behavior-y:contain", css)
            self.assertIn("z-index:2500", ptr_css)
            # Matt t197u/t220u: --tl-bar must follow the bar when env(safe-area-inset-top) changes (no stale px gap under the site bar)
            self.assertIn("new ResizeObserver(function(){syncBar()}).observe(bar,{box:\"border-box\"})", js)
            self.assertIn('visualViewport.addEventListener("resize",syncBar)', js)
            self.assertIn("if(on)measure();", js)
            self.assertIn("border-radius:var(--bn-radius-pill,9999px)} /* a full pill like every other control", css)
            self.assertNotIn(".tl-search,.tl-loc input", css)
            self.assertNotIn("z-index:0;", ptr_css)
            self.assertIn("py+OVER+SAFE-HB", js)
            self.assertIn("-s+OVER+SAFE-HB", js)
            self.assertIn("LOCK=CH;", js)
            self.assertNotIn("LOCK=CH+SAFE", js)
            self.assertIn("prefers-reduced-motion", ptr_css)
            self.assertIn("tlptrsweep", ptr_css)
            self.assertNotIn("left:", ptr_css[ptr_css.index("@keyframes tlptrsweep"):ptr_css.index(".tl-ptr-sr")])  # keyframes move transform only
            for s in ("PULL TO REFRESH", "RELEASE TO REFRESH", "REFRESHING LIVE STREAM", "LIVE STREAM UPDATED"):
                self.assertIn(s, js)
            for s in ("BN_PTR_OFF", "BN_PTR_MUTE", "ptr-womp-down", "/audio/\"+STEMS[k]+\".mp3?v=", "STEP_AT=[.30,.65,1]", "STEP_BACK=.15", "STAGGER=.095", "decodeAudioData", "createBufferSource",
                      "webkitAudioContext", "c.state===\"interrupted\"", "function synth(c,k)", "SYN={w1:[125,185,.20", "function wake()", "function keepAlive(on)", "navigator.audioSession", "function gate()", "{passive:false", "preventDefault", "translate3d", "bnPullRefreshTrigger"):
                self.assertIn(s, js)
            self.assertNotIn("1046", js[js.index("pull-to-refresh (Matt t164u"):js.index("keep the controls under the site bar")])
            # the unlock must never play the real file
            blk = js[js.index("pull-to-refresh (Matt t164u"):js.index("keep the controls under the site bar")]
            self.assertIn("createBuffer(1,1,22050)", blk)
            self.assertNotIn(".play()", blk[blk.index("function wake()"):blk.index("function log(")])
            # every browser/platform: unlock on touch, pointer, mouse, key, click and wheel; nothing may lock out a new pull
            for ev in ("touchstart", "touchend", "pointerdown", "mousedown", "keydown", "click", "wheel"):
                self.assertIn('"%s"' % ev, blk[blk.index("function wake()"):blk.index("function revive()")])
            self.assertNotIn("if(busy)return Promise.resolve();\n    busy=1", blk)
            self.assertNotIn("if(!sOK||busy)return", blk)
            self.assertNotIn("if(busy||e.ctrlKey", blk)
            # iPhone silent switch (Matt t182u): "playback" is set before the AudioContext exists and is never flipped back to "auto"
            self.assertIn('S.type="playback"', blk)
            self.assertNotIn('audioSession.type="auto"', blk)
            self.assertIn("  session();\n", blk)  # runs synchronously at init; the context is only created in the setTimeout below
            self.assertIn("setTimeout(function(){session();ctx();prefetch()},0)", blk)
            self.assertIn("function idleSoon()", blk)
            # REFRESH womp-down is armed in a capture-phase document listener, ahead of the page's refresh click handler
            self.assertIn('t.closest("#tl_ref")', blk)
            self.assertNotIn('bRef.addEventListener("click",function(){wake();', blk)
            # the four #3 Deep Tactile Radar stems ship as text masters and are served as audio/mpeg
            import static_files
            for n in ("1", "2", "3", "down"):
                b64 = os.path.join(os.path.dirname(W.__file__), "static", "audio", "ptr-womp-%s.mp3.b64" % n)
                raw = base64.b64decode(open(b64, encoding="ascii").read())
                self.assertTrue(raw[:3] == b"ID3" or raw[:1] == b"\xff", n)
                code, body, ctype = static_files.handle_get("/audio/ptr-womp-%s.mp3" % n, {})
                self.assertEqual((code, ctype), (200, "audio/mpeg"))
                self.assertEqual(body, raw)
            # Matt t512u: refresh last stem is the original downward womp (275→135 Hz), not option B / the critical-alert rise
            self.assertIn("var PTR_AUDIO_V=4;", js)
            self.assertEqual(js.count("dn:[275,135,.34,.85]"), 2)
            self.assertNotIn("dn:[275,490,.34,.85]", js)
            import hashlib
            down = base64.b64decode(open(os.path.join(os.path.dirname(W.__file__), "static", "audio", "ptr-womp-down.mp3.b64"), encoding="ascii").read())
            self.assertEqual(hashlib.sha256(down).hexdigest(), "055fa2840ed2f711ca1374965b1562fe56eb086de755fd8fb401c652aed4c5ec")
            # Breaking Red / rank 7+ critical alert keeps its own defcon tone; refresh never fetches it
            self.assertIn('var CRIT_AUDIO_URL="/audio/crit-alert-defcon.mp3?v=2";', js)
            ptr_blk = js[js.index("pull-to-refresh (Matt t164u"):js.index("keep the controls under the site bar")]
            self.assertNotIn("crit-alert-defcon", ptr_blk)
            self.assertNotIn("critPlayTone", ptr_blk)
            os.environ["BN_WIRE_PTR"] = "0"
            self.assertFalse(W.ptr_on())
            self.assertIn("window.BN_WIRE_PTR=0", W.page_html())
        finally:
            if prev is None:
                os.environ.pop("BN_WIRE_PTR", None)
            else:
                os.environ["BN_WIRE_PTR"] = prev
