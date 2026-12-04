"""Dec 4 2026 (cold-start fix): the built FBI-rates DB is installed from a prebuilt file onto the persistent disk once and then only opened; place pages
come from a last-good store (memory, else disk) while a refresh runs in the background; a ZIP page never needs the 4 MB city index."""
import os, sys, json, shutil, sqlite3, tempfile, time, unittest, base64, gzip
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import crime

class ColdStart(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="bn_cs_"); self.addCleanup(shutil.rmtree, self.dir, True)
        self.old = (crime.DB, dict(crime._FALLBACK), os.environ.get("BN_CRIME_DIR"), dict(crime._LK))
        crime.DB = "/nonexistent/crime.db"; crime._FALLBACK.update(path=None, failed_at=0.0); crime._C.clear(); crime._LK.clear(); crime._TAGS.clear()
        os.environ["BN_CRIME_DIR"] = self.dir
        def undo():
            crime.DB = self.old[0]; crime._FALLBACK.update(self.old[1]); crime._C.clear(); crime._LK.clear(); crime._LK.update(self.old[3]); crime._TAGS.clear()
            if self.old[2] is None: os.environ.pop("BN_CRIME_DIR", None)
            else: os.environ["BN_CRIME_DIR"] = self.old[2]
        self.addCleanup(undo)

    def test_prebuilt_db_matches_the_sql_bundle(self):
        sql = gzip.decompress(base64.b64decode(open(crime.RATES_BUNDLE, "rb").read())).decode()
        a = sqlite3.connect(":memory:"); a.executescript(sql)
        p = os.path.join(self.dir, "pre.db"); open(p, "wb").write(gzip.decompress(base64.b64decode(open(crime.RATES_DB_BUNDLE, "rb").read())))
        b = sqlite3.connect(p)
        for t in ("zips", "counties", "states", "countries", "meta"):
            self.assertEqual(a.execute(f"SELECT count(*) FROM {t}").fetchone(), b.execute(f"SELECT count(*) FROM {t}").fetchone(), t)
        self.assertEqual(a.execute("SELECT series FROM counties WHERE fips='12117'").fetchone(), b.execute("SELECT series FROM counties WHERE fips='12117'").fetchone())

    def test_rates_db_lands_on_the_disk_once_and_a_later_boot_only_opens_it(self):
        t = time.time(); p = crime._rates_fallback(); built = time.time() - t
        self.assertTrue(p.startswith(self.dir) and os.path.exists(p)); self.assertLess(built, 5)
        m = os.path.getmtime(p); crime._FALLBACK.update(path=None); crime._HAS.clear()      # a new process on the same disk
        calls = []; orig = crime._install_rates; crime._install_rates = lambda *a: calls.append(a) or orig(*a); self.addCleanup(setattr, crime, "_install_rates", orig)
        self.assertEqual(crime._rates_fallback(), p); self.assertEqual(calls, []); self.assertEqual(os.path.getmtime(p), m)
        self.assertEqual([f for f in os.listdir(self.dir) if f.endswith(".tmp")], [])

    def test_an_unreadable_prebuilt_db_falls_back_to_replaying_the_sql(self):
        orig = crime.RATES_DB_BUNDLE; crime.RATES_DB_BUNDLE = "/nonexistent/x"; self.addCleanup(setattr, crime, "RATES_DB_BUNDLE", orig)
        # tag needs the file; give it a readable stand-in that is not a valid DB
        bad = os.path.join(self.dir, "bad.b64"); open(bad, "wb").write(base64.b64encode(gzip.compress(b"not a database"))); crime.RATES_DB_BUNDLE = bad
        p = crime._rates_fallback(); self.assertTrue(p); self.assertTrue(crime.lookup("32771")["ok"])

    def test_zip_page_never_builds_the_city_index(self):
        orig = crime._geo_ready; crime._geo_ready = lambda: (_ for _ in ()).throw(AssertionError("city index touched")); self.addCleanup(setattr, crime, "_geo_ready", orig)
        d = crime.lookup("32771"); self.assertTrue(d["ok"]); self.assertEqual(d["place"]["kind"], "zip"); self.assertEqual(d["county"]["st"], "FL")
        self.assertTrue(crime.lookup("Sanford, FL 32771")["ok"])

    def test_zip_geo_answers_like_the_newsletter_geocoder(self):
        import newsletter
        for z in ("32771", "60614", "10001", "90210", "99999", "00000"):
            self.assertEqual(crime._zip_geo(z), newsletter.geocode_place(z), z)

    def test_last_good_result_is_served_at_once_and_survives_a_restart(self):
        n = []; orig = crime.lookup; crime.lookup = lambda q: n.append(q) or orig(q); self.addCleanup(setattr, crime, "lookup", orig)
        a = crime.lookup_swr("32771"); self.assertTrue(a["ok"]); self.assertEqual(len(n), 1)
        t = time.time(); b = crime.lookup_swr("32771"); self.assertLess(time.time() - t, .05); self.assertEqual(len(n), 1)
        crime._LK.clear()                                                                   # new process, same disk
        c = crime.lookup_swr("32771"); self.assertEqual(len(n), 1); self.assertEqual(c["html"], a["html"])
        self.assertFalse(crime.lookup_swr("zzzzzzz nowhere")["ok"]); self.assertFalse(crime.lookup_swr("zzzzzzz nowhere")["ok"]); self.assertEqual(n[1:], ["zzzzzzz nowhere"] * 2)   # failures are not kept

    def test_a_stale_result_is_served_while_it_refreshes(self):
        n = []; orig = crime.lookup; crime.lookup = lambda q: n.append(q) or orig(q); self.addCleanup(setattr, crime, "lookup", orig)
        crime.lookup_swr("Florida"); k = crime._swr_key("Florida"); t0, out = crime._LK[k]; crime._LK[k] = (t0 - crime.SWR_FRESH_S - 5, out)
        got = crime.lookup_swr("Florida"); self.assertIs(got, out)
        for _ in range(100):
            if len(n) == 2 and not crime._LK_BUSY: break
            time.sleep(.05)
        self.assertEqual(len(n), 2); self.assertGreater(crime._LK[k][0], t0)
        crime._LK[k] = (t0 - crime.SWR_STALE_S - 5, out); n.clear(); crime.lookup_swr("Florida"); self.assertEqual(len(n), 1)      # too old: computed in line

    def test_results_are_keyed_by_data_and_code(self):
        a = crime._swr_key("32771"); crime._TAGS["code"] = "other"; self.assertNotEqual(a, crime._swr_key("32771")); crime._TAGS.clear()
        crime.DB = "/nonexistent/other.db"; self.assertEqual(a, crime._swr_key("32771"))
        self.assertEqual(crime._swr_key("32771"), crime._swr_key(" 32771 "))

    def test_warm_once_logs_each_step_and_fills_the_last_good_store(self):
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): crime.warm_once()
        o = buf.getvalue(); self.assertIn("[crime] warm rates", o); self.assertIn("[crime] warm-up done", o); self.assertNotIn("warm zip-page: ", o)
        self.assertTrue(crime._swr_load(crime._swr_key("United States")))

if __name__ == "__main__": unittest.main()
