"""Nov 29 2026 Wire rework: junk filter audit, readable alert titles, minor-alert demotion, agency/police/obituary rows, strip fills and stage markers.
Run: cd app && python3 -m unittest tests.test_wire_rework -v"""
import json, os, re, sys, time, unittest
os.environ["BN_WIRE_VALIDATE"] = "0"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_timeline as W
import story_writer as SW

J = lambda t, r=2, n=1, l=None: W._page_junk({"title": t, "rank": r, "n_items": n, "links": l})

class Junk(unittest.TestCase):
    def test_non_news_is_hidden(self):
        for t in ["This Pocket Battery Recharges Your Phone 4 Times, and it's Only $38 for Cyber Monday",
                  "How to protect your router from the latest botnet", "Best VPNs of 2026, reviewed",
                  "10 best phones to buy this holiday", "Review: the new Pixel is great",
                  "Holiday Hack Challenge 2026 is live", "110 miles NW of Anchorage, Alaska"]:
            self.assertTrue(J(t), t)

    def test_real_news_near_misses_stay(self):
        for t in ["Coup attempt in Guinea-Bissau as soldiers seize presidential palace", "Ransomware attack halts hospital in Ohio",
                  "Retail sales fall 2% as oil prices drop $5", "Police: man shot dead outside Atlanta mall",
                  "Obituary: Jane Doe, longtime teacher, dies at 84", "Stampede at stadium kills 12",
                  "Ebola outbreak confirmed in Uganda, researchers say", "Cyber attack takes down airline booking systems"]:
            prev = os.environ.get("BN_WIRE_RELEVANCE")
            os.environ["BN_WIRE_RELEVANCE"] = "0"     # the page-junk regexes alone (the relevance gate has its own tests)
            try:
                self.assertFalse(J(t, r=3), t)
            finally:
                if prev is None: os.environ.pop("BN_WIRE_RELEVANCE", None)
                else: os.environ["BN_WIRE_RELEVANCE"] = prev

    def test_item_junk_applies_to_last_good_items(self):
        it = {"h": "Only $38 for Cyber Monday: this pocket battery", "r": 2, "n": 1, "l": [{"s": "CNET", "u": "https://cnet.com/deals/x"}], "k": "cyber"}
        self.assertTrue(W._item_junk(it))
        self.assertFalse(W._item_junk({"h": "Magnitude 6.1 earthquake strikes off Japan", "r": 4, "n": 3, "l": [], "k": "quake"}))

class Tidy(unittest.TestCase):
    def test_links_hashtags_and_source_tails_are_dropped_for_display(self):
        T = W._tidy_title
        self.assertEqual(T("OPEC+ set to keep oil output unchanged as Iran war persists https://t.co/xLGVaKCFXt Source: @Reuters on X Original Post: https://x.com/Reuters/st"),
                         "OPEC+ set to keep oil output unchanged as Iran war persists")
        self.assertEqual(T("Man killed after hit-and-run in Chesterfield #12OnYourSide"), "Man killed after hit-and-run in Chesterfield")
        self.assertEqual(T("War of words: Israel debate | The Listening Post youtu.be/Ivc_H_zDtok?..."), "War of words: Israel debate | The Listening Post")
        self.assertEqual(T("Trump voters are the key, pollster says www.independent.co.UK/news/world/a..."), "Trump voters are the key, pollster says")
        for x in (T("Plain headline with no extras at all"), T("Magnitude 6.1 earthquake strikes off Japan")):
            self.assertNotIn("…", x)

    def test_a_cut_off_title_ends_at_a_sentence_not_an_ellipsis(self):
        x = W._tidy_title("Saudi Arabia has not confirmed use of the missiles. The wreckage was found near the border and exp…")
        self.assertEqual(x, "Saudi Arabia has not confirmed use of the missiles.")
        self.assertNotIn("…", x)

    def test_hashtag_only_stub_is_not_a_headline(self):
        t = "#Congo #death toll #disease #Ebola #killed #Republic www.newsmart.ch"
        self.assertTrue(J(t, r=2, n=5))
        self.assertEqual(W._tidy_title(t), t)      # never shortened to a stub; the row is hidden instead

class Alerts(unittest.TestCase):
    def test_nws_title_is_readable_and_complete(self):
        h, sub, long = W._alert_rewrite("Flood Watch issued November 29 at 12:19PM PST until December 2 at 4:00AM PST by NWS Hanford CA", "Kern River Valley, Mojave Desert")
        self.assertEqual(h, "Flood Watch for Kern River Valley, Mojave Desert, CA through Dec 2")
        for x in (h, sub, long):
            self.assertNotIn("…", x); self.assertNotIn("...", x)

    def test_faa_title(self):
        h = W._alert_rewrite("FAA Ground stop: DJT (airport volume)", "")[0]
        self.assertIn("(DJT)", h); self.assertIn("heavy traffic volume", h); self.assertNotIn("airport volume)", h)

    def test_non_alert_returns_none(self):
        self.assertIsNone(W._alert_rewrite("Magnitude 6.1 earthquake strikes off Japan", ""))

    def test_routine_alerts_are_minor_serious_ones_are_not(self):
        self.assertTrue(W._alert_minor("Small Craft Advisory issued November 29 at 1:00PM PST until November 30 at 4:00AM PST by NWS Eureka CA"))
        self.assertTrue(W._alert_minor("FAA Ground stop: DJT (airport volume)"))
        for t in ["Tornado Warning issued November 29 at 1:00PM CST until November 29 at 1:45PM CST by NWS Little Rock AR",
                  "Flash Flood Emergency issued November 29 at 1:00PM CST until November 29 at 4:00PM CST by NWS Memphis TN",
                  "Hurricane Warning issued November 29 at 1:00PM EST until November 30 at 4:00AM EST by NWS Miami FL"]:
            self.assertFalse(W._alert_minor(t), t)

    def test_minor_alert_is_hidden_below_rank_5_only(self):
        t = "Small Craft Advisory issued November 29 at 1:00PM PST until November 30 at 4:00AM PST by NWS Eureka CA"
        self.assertTrue(J(t, r=2)); self.assertFalse(J(t, r=5))

class Agency(unittest.TestCase):
    def setUp(self):
        self._e = {k: os.environ.get(k) for k in ("BN_WIRE_AGENCY", "BN_WIRE_AGENCY_SINCE")}
    def tearDown(self):
        for k, v in self._e.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v

    def test_wire_lists_crime_and_obituary_background_rows_only(self):
        os.environ.pop("BN_WIRE_AGENCY", None)
        q = W._wl_sql()
        self.assertIn("watchlist IN (0,1)", q); self.assertIn("watchlist=2", q)
        self.assertIn("'crime'", q); self.assertIn("'obituary'", q)
        self.assertNotIn("'conflict'", q)

    def test_kill_switch_restores_the_old_set(self):
        os.environ["BN_WIRE_AGENCY"] = "0"
        self.assertEqual(W._wl_sql(), "watchlist IN (0,1)")
        self.assertEqual(SW._agency_wl(), "watchlist IN (0,1)")

    def test_writer_only_widens_for_template_paths(self):
        os.environ.pop("BN_WIRE_AGENCY", None)
        import inspect
        self.assertIn("watchlist=2", SW._agency_wl())
        self.assertIn("extra=True", inspect.getsource(SW.package_pending))
        self.assertIn("extra=True", inspect.getsource(SW.repair_packaged))
        # the paid queue (candidates/scan) and the legacy snapshot never use the widened set
        for fn in (SW.candidates, SW.scan, SW.boot_gate):
            self.assertNotIn("extra=True", inspect.getsource(fn))
            self.assertNotIn("_agency_wl", inspect.getsource(fn))

class AgencyRows(unittest.TestCase):
    """Real sqlite: the Wire lists background (watchlist=2) crime/obituary clusters first seen since BN_WIRE_AGENCY_SINCE, and nothing else from watchlist=2."""
    def test_page_count_and_pipeline_include_only_the_agency_rows(self):
        import sqlite3, tempfile
        from datetime import datetime, timezone
        d = tempfile.mkdtemp(); db = os.path.join(d, "blackout.db"); c = sqlite3.connect(db)
        c.execute("""CREATE TABLE clusters (cluster_id TEXT, title TEXT, category TEXT, location TEXT, lat REAL, lon REAL, event_time TEXT, first_seen TEXT,
                     updated TEXT, score INT, confidence TEXT, n_items INT, n_families INT, families TEXT, links TEXT, watchlist INT, brief TEXT, rank INT)""")
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows = [("crimenew0000001", "Police arrest two men after overnight shooting outside Atlanta mall", "crime", "Atlanta", now, 2, 1),
                ("obitnew00000001", "Longtime Dayton teacher and coach Jane Doe dies at 84, family says", "obituary", "Dayton", now, 2, 1),
                ("polbg000000001x", "Council debates new parking rules downtown after months of complaints", "political", "Ohio", now, 2, 1),
                ("crimeold0000001", "Police arrest man after old shooting outside Atlanta mall years ago", "crime", "Atlanta", "2026-11-01T00:00:00Z", 2, 1),
                ("quake000000001x", "Magnitude 6.1 earthquake strikes off the coast of Japan this afternoon", "natural disaster", "Japan", now, 0, 5)]
        for cid, t, cat, loc, fs, wl, rk in rows:
            c.execute("INSERT INTO clusters VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (cid, t, cat, loc, None, None, None, fs, None, 10, "High", 1, 1, "[]", "[]", wl, "WHAT: A fact.", rk))
        c.commit(); c.close()
        prev = (W.DB, W.HDB, W.ADB_PATH); W.DB = db; W.HDB = os.path.join(d, "none.db"); W.ADB_PATH = "/nonexistent/archive_off.db"
        env = os.environ.get("BN_WIRE_AGENCY_SINCE"); os.environ.pop("BN_WIRE_AGENCY", None)
        try:
            W._reset_caches()
            ids = {x["id"] for x in W.page(limit=50)["items"]}
            self.assertIn("crimenew0000001", ids); self.assertIn("obitnew00000001", ids); self.assertIn("quake000000001x", ids)
            self.assertNotIn("polbg000000001x", ids)          # other background rows stay background
            self.assertNotIn("crimeold0000001", ids)          # first seen before the since-date
            self.assertEqual(W.count("")["count"], 3)
            os.environ["BN_WIRE_AGENCY"] = "0"; W._reset_caches()
            ids = {x["id"] for x in W.page(limit=50)["items"]}
            self.assertEqual(ids, {"quake000000001x"})        # kill switch: the old set
        finally:
            os.environ.pop("BN_WIRE_AGENCY", None); W.DB, W.HDB, W.ADB_PATH = prev; W._reset_caches()

class Strip(unittest.TestCase):
    def setUp(self):
        self._s = (W._writer_pipeline, W._pipeline_hour, W._on_wire_hour, dict(W._V_STATS))
        W.bust_pipe()
    def tearDown(self):
        W._writer_pipeline, W._pipeline_hour, W._on_wire_hour = self._s[:3]
        W._V_STATS.clear(); W._V_STATS.update(self._s[3]); W.bust_pipe()

    def _stats(self, wr=None, hour=None, onw=None):
        W._writer_pipeline = lambda: dict({"writing": 0, "cids": set(), "running": 0, "median_s": 20.0}, **(wr or {}))
        W._pipeline_hour = lambda cids=None: dict({"published": 10, "passed": 10, "in_review": 5, "headlines": []}, **(hour or {}))
        W._on_wire_hour = lambda: onw
        return W.pipeline_stats(force=True)

    def test_counts_are_the_current_stage_of_last_hour_stories(self):
        st = self._stats(hour={"on_wire_now": 6, "cleared_now": 4, "writing_now": 2, "in_review": 5})
        self.assertEqual(st["on_wire"], 6); self.assertEqual(st["cleared"], 4); self.assertEqual(st["waiting"], 4)
        self.assertEqual(st["writing"], 2); self.assertEqual(st["in_review"], 5); self.assertEqual(st["passed"], 10)

    def test_no_decorative_fills(self):
        st = self._stats()
        self.assertTrue(all(v is None for v in st["fill"].values()))
        self.assertFalse(st["scan_active"])

    def test_writing_job_reports_the_real_in_flight_write(self):
        now = time.time()
        SW.WSTAGE.clear(); SW.WSTAGE[1] = {"cid": "c1", "stage": "api", "n": 2, "t0": now, "ts": now, "api_t": now}
        try:
            st = self._stats(wr={"writing": 1, "running": 1, "jobs": [{"cid": "c1", "status": "running", "started": "2026-11-30T17:00:00Z", "title": "Dam breach floods valley"}]})
            self.assertEqual(st["writing_job"]["id"], "c1"); self.assertEqual(st["writing_job"]["stage"], "api")
            self.assertEqual(st["writing_job"]["label"], "Writing"); self.assertEqual(st["writing_job"]["started"], "2026-11-30T17:00:00Z")
            self.assertTrue(st["active"])
        finally:
            SW.WSTAGE.clear()
        self.assertIsNone(self._stats()["writing_job"])

    def test_landed_is_the_newest_released_track(self):
        tr = [{"id": "a", "h": "A", "stage": "wire", "wire_at": "2026-11-30T17:00:05Z"}, {"id": "b", "h": "B", "stage": "wire", "wire_at": "2026-11-30T17:00:20Z"},
              {"id": "c", "h": "C", "stage": "review", "wire_at": None}]
        st = self._stats(hour={"tracks": tr})
        self.assertEqual(st["landed"], {"id": "b", "h": "B", "at": "2026-11-30T17:00:20Z"})

    def test_release_records_landing_time(self):
        W._LANDED.pop("zz1", None)
        W._release(["zz1"])
        self.assertIn("zz1", W._LANDED)
        W._LANDED.pop("zz1", None)

    def test_html_is_monochrome_and_labelled(self):
        st = self._stats()
        h = W.pipeline_html()
        for lab in ("Scanned", "Review", "Writing", "Cleared", "On Wire"): self.assertIn(">%s<" % lab, h)
        self.assertNotIn("Passed", h); self.assertNotIn("Posted", h); self.assertNotIn("--p:", h)
        self.assertIn('id="tl_pipe_now"', h); self.assertIn('id="tl_pipe_more"', h); self.assertIn('id="tl_pipe_trk"', h)
        css = open(os.path.join(os.path.dirname(W.__file__), "wire_timeline_static", "app.css"), encoding="utf-8").read()
        blk = css[css.index("/* LAST SCAN bar"):css.index(".tl-scanline{")]
        for c in ("#FFE566", "#FF9A1A", "#FF5A3C", "#FFC21A"): self.assertNotIn(c, blk)

class StageMarkers(unittest.TestCase):
    def test_write_one_marks_every_stage_in_order(self):
        import inspect
        src = inspect.getsource(SW.write_one)
        order = [src.index('_stage(job, "%s")' % s) for s in ("sources", "api", "validate", "store", "package")]
        self.assertEqual(order, sorted(order))
        self.assertIn("WSTAGE.pop(", src)

    def test_progress_accessor(self):
        SW.WSTAGE.clear(); SW._stage({"id": 7, "cid": "abc"}, "api")
        p = SW.write_progress()
        self.assertEqual(p["cur"]["stage"], "api"); self.assertEqual(p["cur"]["cid"], "abc")
        SW.WSTAGE.clear(); self.assertIsNone(SW.write_progress()["cur"])

if __name__ == "__main__":
    unittest.main()
