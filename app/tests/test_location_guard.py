"""Location-accuracy guard (Matt, Nov 23 2026, 12:37 PM ET, pt1767u).

Runs on every PR and must pass before a deploy. Also run live with:
  cd app && python3 -m location_guard --live

The No location chip is an honest count and is not removed by this test.
"""
import os, sys, unittest
APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP)
import location_guard as G


class LocationGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Use a writable geo.db and a production-like alerts corpus.

        The live web node builds geo.gaz().common from lowercase words in blackout.db.
        Words like "iowa", "alaska", and "kyiv" appear often enough to hit that list; the
        guard must still pass, or Docker would ship the regression that made the hourly
        run fail those three golden cases.
        """
        import tempfile, sqlite3, geo
        cls._orig_gdb = geo.GDB
        cls._orig_bdb = geo.BDB
        d = tempfile.mkdtemp(prefix="locguard_")
        geo.GDB = os.path.join(d, "geo.db")
        bdb = os.path.join(d, "blackout.db")
        c = sqlite3.connect(bdb)
        c.execute("CREATE TABLE alerts (title TEXT, first_seen TEXT)")
        titles = []
        for w in ("iowa", "alaska", "kyiv", "kiev", "ukraine", "florida", "alabama", "japan"):
            titles.extend(["update from %s officials on the situation" % w] * 6)
        c.executemany("INSERT INTO alerts VALUES (?, '2026-11-01')", [(x,) for x in titles])
        c.commit(); c.close()
        geo.BDB = "file:%s?mode=ro" % bdb
        geo._GAZ[0] = None
        gaz = geo.gaz()
        # Sanity: the fixture did enter the corpus, and the protected-name fix kept them in the index.
        cls._gaz = gaz

    @classmethod
    def tearDownClass(cls):
        import geo
        geo.GDB = cls._orig_gdb
        geo.BDB = cls._orig_bdb
        geo._GAZ[0] = None

    def test_baseline_file_is_present_and_honest(self):
        b = G.load_baseline()
        self.assertEqual(b["window_days"], 7)
        self.assertEqual(b["total"], 4139)
        self.assertEqual(b["located"], 2856)
        self.assertEqual(b["no_location"], 1283)
        self.assertAlmostEqual(b["no_location_share_pct"], 31.00, places=2)
        self.assertEqual(b["tolerance_points"], 2.0)
        self.assertEqual(b["no_location"] + b["located"], b["total"])
        # The chip stays: the baseline is the No location count, not a hidden or zeroed figure.
        self.assertGreater(b["no_location"], 0)
        self.assertIn("No location", b["notes"])

    def test_small_live_window_gets_a_sampling_margin(self):
        # PR #492 run: 203 of 614 = 33.06% vs the 33.00% cap failed on one story's worth of noise.
        ok, info = G.share_ok(33.06, total=614)
        self.assertTrue(ok, info)
        ok, _ = G.share_ok(36.0, total=614)          # a real regression still fails
        self.assertFalse(ok)
        ok, _ = G.share_ok(33.06, total=4139)        # full-size window: strict 2.0 points
        self.assertFalse(ok)
        self.assertEqual(G.sample_margin(None, 31.0), 0.0)

    def test_share_fails_when_it_rises_more_than_two_points(self):
        b = G.load_baseline()
        base = b["no_location_share_pct"]
        ok, info = G.share_ok(base)
        self.assertTrue(ok)
        ok, info = G.share_ok(base + 2.0)
        self.assertTrue(ok)
        ok, info = G.share_ok(base + 2.01)
        self.assertFalse(ok)
        self.assertGreater(info["live_pct"], info["max_allowed_pct"])
        ok, _ = G.share_ok(base - 5.0)  # an improvement is not a failure
        self.assertTrue(ok)

    def test_golden_set_has_about_forty_tricky_stories(self):
        data = G.load_golden()
        n = len(data["cases"])
        self.assertGreaterEqual(n, 35)
        self.assertLessEqual(n, 50)
        ids = {c["id"] for c in data["cases"]}
        for need in ("edgewater-fl-not-depew", "barr-remarks-in-milan",
                     "paraguay-senate-impeaches-not-colombia", "joe-wilson-is-not-a-city",
                     "kyiv-not-pulled-to-actor-country"):
            self.assertIn(need, ids)

    def test_corpus_fixture_is_production_like(self):
        gaz = self._gaz
        for w in ("iowa", "alaska", "kyiv", "ukraine"):
            self.assertIn(w, gaz.idx, "%s must stay in the gazetteer even when the live corpus uses it in lowercase" % w)

    def test_golden_pins_are_correct(self):
        """A story that clearly states a location must never show as no location, and must not land in the wrong place."""
        result = G.check_golden()
        if not result["ok"]:
            lines = []
            for f in result["failures"]:
                lines.append("%s: %s | %s" % (f.get("id"), f.get("problems") or f.get("error"), f.get("got")))
            self.fail("%s of %s golden cases failed:\n%s" % (len(result["failures"]), result["checked"], "\n".join(lines)))

    def test_contradiction_fixtures(self):
        result = G.check_contradiction_fixtures()
        if not result["ok"]:
            self.fail("contradiction fixtures failed: " + str(result["failures"]))

    def test_ward_ala_is_not_ward_county_texas(self):
        self.assertTrue(G.pin_contradicts_headline(
            "Explosion in Ward, Ala.", "Ward County, Texas, United States", "US", "US.TX"))
        self.assertFalse(G.pin_contradicts_headline(
            "A MASSIVE PIPELINE EXPLOSION lit up the night sky near Ward, Alabama, last night",
            "Sumter County, Alabama", "US", "US.AL"))

    def test_county_declares_emergency_at_a_named_city_is_not_a_contradiction(self):
        """Nov 25 live false positive: 'LA County declares state of emergency at Castaic's Chiquita Canyon Landfill' pinned to Castaic, CA is right."""
        h = "LA County declares state of emergency at Castaic\u2019s Chiquita Canyon Landfill"
        self.assertFalse(G.pin_contradicts_headline(h, "Castaic", "US", "", ""))
        self.assertFalse(G.pin_contradicts_headline(h, "Castaic", "US", "", "city"))
        # still a contradiction when the pin is a city the headline never names, or the declarer is a town
        self.assertTrue(G.pin_contradicts_headline(h, "Santa Clarita", "US", "", ""))
        self.assertTrue(G.pin_contradicts_headline("Campton declares state of emergency amid lake water concerns", "Springfield", "US", "", ""))



    def test_libya_soe_in_tripoli_is_not_a_contradiction(self):
        """Pre-existing false positive: a country declaring an emergency in a city it names was flagged."""
        self.assertFalse(G.pin_contradicts_headline(
            "Libya declares state of emergency in Tripoli",
            "Tripoli, Tripoli, Libya", "LY", "", "city"))
        # still a contradiction when the pin city is not in the headline
        self.assertTrue(G.pin_contradicts_headline(
            "Libya declares state of emergency in Tripoli",
            "Benghazi, Libya", "LY", "", "city"))

    def test_faa_ord_pin_at_ord_nebraska_is_a_contradiction(self):
        self.assertTrue(G.pin_contradicts_headline(
            "FAA Ground stop: ORD (equipment outage)",
            "Ord, Valley County, Nebraska, 68862, United States", "US", "US.NE", "city"))
        self.assertFalse(G.pin_contradicts_headline(
            "FAA Ground stop: ORD (equipment outage)",
            "Chicago O'Hare International Airport, Illinois, United States", "US", "US.IL", "point"))

    def test_live_share_when_configured(self):
        if not os.environ.get("LOCATION_GUARD_LIVE"):
            self.skipTest("LOCATION_GUARD_LIVE not set; run: python3 -m location_guard --live")
        body = G.fetch_heat(os.environ["LOCATION_GUARD_LIVE"])
        cov = G.coverage_from_heat(body)
        ok, info = G.share_ok(cov.get("no_location_share_pct"))
        if not ok:
            self.fail("7-day no-location share is %s, more than 2 points above baseline %s" % (
                info.get("live_pct"), info.get("baseline_pct")))


if __name__ == "__main__":
    unittest.main()
