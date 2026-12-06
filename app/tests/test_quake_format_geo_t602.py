"""Dec 5 2026 (Matt t602u): every quake source reads "M# earthquake near Place", no "near Near", no empty list entries, IODA pins stay on their
own place, an outlet-home country yields to the headline's country, /wire ?fresh=1 answers inside a short budget."""
import os, sys, time, unittest, threading
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import headline_gate as HG


class QuakeFormat(unittest.TestCase):
    CASES = [
        ("M 5.0 - 7 km WNW of Tonosí, Panama", "7 km WNW of Tonosí, Panama", "USGS", "M5.0 earthquake near Tonosí, Panama"),
        ("M 4.9 - Mariana Islands region", "Mariana Islands region", "USGS", "M4.9 earthquake near Mariana Islands region"),
        ("M4.0 quake 35 km north-east of Milford Sound (MMI 3)", "35 km north-east of Milford Sound, New Zealand", "GeoNet NZ", "M4.0 earthquake near Milford Sound, New Zealand"),
        ("M2.8 quake Within 5 km of Te Aroha (MMI 4)", "Within 5 km of Te Aroha, New Zealand", "GeoNet NZ", "M2.8 earthquake near Te Aroha, New Zealand"),
        ("M4.7 earthquake - Adjacent Sea of Okinawa Main Island, max seismic intensity 3", "Adjacent Sea of Okinawa Main Island, Japan", "JMA earthquakes", "M4.7 earthquake near Okinawa Main Island, Japan"),
        ("AFAD: M5.5 earthquake İskilip (Çorum)", "21 km ESE of Tosya, Turkey", "AFAD Türkiye", "M5.5 earthquake near İskilip (Çorum), Turkey"),
        ("M4.5 earthquake near Near East Coast Of Kamchatka", "83 km SSE of Mil’kovo, Russia", "EMSC", "M4.5 earthquake near East Coast of Kamchatka, Russia"),
        ("M4.5 earthquake near South Of Kermadec Islands", "South Of Kermadec Islands", "EMSC", "M4.5 earthquake south of Kermadec Islands"),
        ("M5.6 earthquake Southeast of Easter Island", "Southeast Of Easter Island", "GFZ GEOFON", "M5.6 earthquake southeast of Easter Island"),
        ("M4.1 earthquake near Near Islands, Aleutian Islands", "Near Islands, Aleutian Islands", "EMSC", "M4.1 earthquake near Near Islands, Aleutian Islands"),
        ("M4.4 earthquake, location pending", "Panama", "EMSC", "M4.4 earthquake near Panama"),
        ("M4.5 earthquake near Panama", "Panama", "EMSC", "M4.5 earthquake near Panama"),
        ("M5.1 earthquake off Oregon coast", "Oregon", "USGS", "M5.1 earthquake off Oregon coast"),
    ]

    def test_every_source_format(self):
        for t, loc, src, want in self.CASES:
            self.assertEqual(HG.full(t, "quake", loc, src, ""), want, t)
            self.assertEqual(HG.full_memo(t, "", loc, src, ""), want, t)

    def test_idempotent_and_never_near_near(self):
        for t, loc, src, want in self.CASES:
            o = HG.full(want, "quake", loc, src, "")
            self.assertEqual(o, want)
            self.assertNotIn("near Near ", o.replace("near Near Islands", ""))

    def test_clean_region(self):
        self.assertEqual(HG.clean_region("Near East Coast Of Kamchatka"), "East Coast of Kamchatka")
        self.assertEqual(HG.clean_region("South Of Kermadec Islands"), "Kermadec Islands")
        self.assertEqual(HG.quake_where("near South Of Kermadec Islands"), "south of Kermadec Islands")
        self.assertEqual(HG.quake_where("Northwest of the Kuril Islands"), "northwest of the Kuril Islands")
        self.assertEqual(HG.clean_region("Near Islands, Aleutian Islands"), "Near Islands, Aleutian Islands")
        self.assertEqual(HG.clean_region("Fiji Region"), "Fiji Region")

    def test_non_quake_titles_untouched(self):
        for t in ("USGS seismic event typed 'explosion': M1.23 11 km ENE of Mission, Canada",
                  "Fire breaks out in Chinese traffic tunnel, killing 22",
                  "Volcanic ash advisory: Eruption Mt Semeru ash cloud up to 15,000 ft (WAAF UJUNG PANDANG)"):
            self.assertEqual(HG.full(t, "", "", "", ""), t)

    def test_headline_clean_final_gate_covers_story_pages(self):
        import headline_clean as HC
        self.assertEqual(HC.display_headline("M 5.0 - 7 km WNW of Tonosí, Panama", location="7 km WNW of Tonosí, Panama"), "M5.0 earthquake near Tonosí, Panama")
        self.assertEqual(HC.display_headline("M4.5 earthquake near Near East Coast Of Kamchatka", location="Russia"), "M4.5 earthquake near East Coast of Kamchatka, Russia")

    def test_scanner_ingest_item(self):
        import scanner as S
        it = S.item("USGS", "USGS", "x1", "M 4.8 - 120 km ENE of Hihifo, Tonga", "natural disaster", "u", None, 1, 2, "120 km ENE of Hihifo, Tonga", 20, extra={"mag": 4.8})
        self.assertEqual(it["title"], "M4.8 earthquake near Hihifo, Tonga")
        it = S.item("GDACS", "GDACS", "d1", "Drought is on going in Aruba, , Brazil, , Peru", "natural disaster", "u", None, extra={})
        self.assertEqual(it["title"], "Drought is on going in Aruba, Brazil, Peru")

    def test_wire_hub_emsc_region(self):
        import json, wire_hub
        b = json.dumps({"features": [{"id": "1", "properties": {"mag": 4.5, "flynn_region": "NEAR EAST COAST OF KAMCHATKA", "unid": "u1", "time": "2026-12-05T10:00:00Z", "lat": 52, "lon": 160, "depth": 10},
                                       "geometry": {"coordinates": [160, 52, -10]}}]})
        out = wire_hub._c_emsc("EMSC", b)
        self.assertEqual(out[0]["title"], "M4.5 earthquake near East Coast of Kamchatka")


class TidyTitles(unittest.TestCase):
    def test_empty_list_entries(self):
        self.assertEqual(HG.tidy("Drought is on going in Aruba, , Brazil, Colombia, Costa Rica, , French Guiana"),
                         "Drought is on going in Aruba, Brazil, Colombia, Costa Rica, French Guiana")
        self.assertEqual(HG.full("Drought is on going in Aruba, , Brazil, Peru", "weather", "Brazil", "GDACS", ""), "Drought is on going in Aruba, Brazil, Peru")

    def test_ioda_unknown_region(self):
        self.assertEqual(HG.tidy("Unknown Region in Dominican Republic, Dominican Republic: internet outage, 51.0 h (IODA)"),
                         "Dominican Republic: internet outage, 51.0 h (IODA)")

    def test_good_titles_unchanged(self):
        t = "Fire breaks out in Chinese traffic tunnel, killing 22"
        self.assertEqual(HG.tidy(t), t)


class RowPlace(unittest.TestCase):
    def test_ioda_pins_to_its_own_place(self):
        import hub_place as HP
        fx = HP.fix_row_place("Guam: internet outage, 0.5 h (IODA)", "Ismailia, Ismailia Governorate, Egypt", "IODA internet outages")
        self.assertEqual(fx[0], "Guam")
        self.assertAlmostEqual(fx[1], 13.35, delta=1.0)
        self.assertAlmostEqual(fx[2], 144.7, delta=1.0)

    def test_ioda_correct_rows_untouched(self):
        import hub_place as HP
        for t, loc in (("Táchira, Venezuela: internet outage, 18.5 h (IODA)", "Táchira, Venezuela"),
                       ("Voreio Aigaio, Greece: internet outage, 49.1 h (IODA)", "North Aegean, Greece"),
                       ("Ethiopia: internet outage, 1.0 h (IODA)", "Ethiopia")):
            self.assertIsNone(HP.fix_row_place(t, loc, "IODA internet outages"), t)

    def test_outlet_home_country_yields_to_headline_country(self):
        import hub_place as HP
        fx = HP.fix_row_place("Russia unleashes another dawn of terror in Ukraine: at least four dead in a new attack", "Colombia", "Semana Colombia")
        self.assertEqual(fx[0], "Ukraine")
        fx = HP.fix_row_place("Gunmen kill at least 50 in central Nigerian villages", "Bangladesh", "Dhaka Tribune")
        self.assertEqual(fx[0], "Nigeria")
        self.assertIsNone(HP.fix_row_place("Fire at Dhaka factory kills three", "Dhaka, Bangladesh", "Dhaka Tribune"))

    def test_heat3_scrub_applies_it(self):
        import heat3
        cols = heat3.COLS
        row = ["ae129547294449a4", 30.6043, 32.2722, 3, "infra", "af", "2026-12-05T20:49:28Z", "Guam: internet outage, 0.5 h (IODA)", "Ismailia, Ismailia Governorate, Egypt",
               "IODA internet outages", "", "city", "", ""]
        row = (row + [""] * len(cols))[:len(cols)]
        g = getattr(heat3, "_GEO", None)          # #639: before geo-warm the request path applies only stored fixes; this test checks the warm path
        was = g.is_set() if g is not None else None
        if g is not None: g.set()
        try:
            out = heat3._hq_scrub({"cols": cols, "rows": [row]})["rows"][0]
        finally:
            if g is not None and not was: g.clear()
        ix = {c: i for i, c in enumerate(cols)}
        self.assertEqual(out[ix["loc"]], "Guam")
        self.assertLess(abs(out[ix["lon"]] - 144.7), 1.0)


class ScannerCluster(unittest.TestCase):
    def test_two_ioda_places_never_cluster(self):
        import scanner as S
        mk = lambda t: {"title": t, "source": "IODA internet outages", "family": "IODA", "category": "cyber", "extra": "{}", "lat": None, "lon": None,
                        "event_time": "2026-12-05T20:00:00Z", "first_seen": "2026-12-05T20:00:00Z"}
        a, b = mk("Guam: internet outage, 0.5 h (IODA)"), mk("Al Isma`iliyah, Egypt: internet outage, 5.5 h (IODA)")
        self.assertFalse(S.matches(a, b))
        self.assertFalse(S.matches(b, a))


class FreshBudget(unittest.TestCase):
    def test_default_budget_is_short(self):
        import wire_timeline as WT
        self.assertLessEqual(WT._FR_BUDGET_S, 2.5)

    def test_past_budget_returns_cached_copy_at_once(self):
        import wire_timeline as WT
        args = (None, None, 60, "", False, None, None, None, None, "", "", "")
        key = WT._pkey(*args)
        orig = (WT._page_build, WT._pstore, WT._snap_refresh, WT._FR_BUDGET_S, WT._PC["v"].get(key))
        try:
            WT._FR_BUDGET_S = 0.2
            WT._snap_refresh = lambda block=False: None
            WT._page_build = lambda *a, **k: (time.sleep(2.0), {"items": []})[1]
            WT._PC["v"][key] = {"items": [{"id": "h-1", "h": "A real story headline here", "k": "other"}]}
            t0 = time.time()
            out = WT._fresh_page(args)
            self.assertLess(time.time() - t0, 1.0)
            self.assertEqual(out.get("stale"), 1)
            self.assertEqual(out["items"][0]["id"], "h-1")
        finally:
            WT._page_build, WT._pstore, WT._snap_refresh, WT._FR_BUDGET_S = orig[:4]
            if orig[4] is None: WT._PC["v"].pop(key, None)
            else: WT._PC["v"][key] = orig[4]
            time.sleep(2.2)


if __name__ == "__main__":
    unittest.main()
