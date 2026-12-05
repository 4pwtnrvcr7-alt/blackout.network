"""Dec 5 2026 (Matt t602u): a quake sheet read just "EMSC" (Weather & Fire), a Chinese tunnel fire sat in Winnipeg, /wire said "Could not reach the server"."""
import os, sys, time, unittest, threading
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


class FinalGate(unittest.TestCase):
    def test_bare_source_name_on_a_quake_becomes_a_full_headline(self):
        import headline_clean as HC
        self.assertEqual(HC.display_headline("EMSC", location="Panama", sources=["Magnitude 4.5 earthquake, Panama, depth 10 km. Source: EMSC"]), "M4.5 earthquake near Panama")
        self.assertEqual(HC.display_headline("M 4.4 - Panama", location="Panama"), "M4.4 earthquake near Panama")
        self.assertEqual(HC.display_headline("EMSC: M4.5 earthquake Panama", location="Panama"), "M4.5 earthquake in Panama")

    def test_other_bare_titles_and_good_titles(self):
        import headline_clean as HC
        self.assertNotEqual(HC.display_headline("Ukraine", location="Ukraine").strip().lower(), "ukraine")
        self.assertIn("advisory", HC.display_headline("Yellow Advisory", location="Texas, USA").lower())
        good = "Fire breaks out in Chinese traffic tunnel, killing 22"
        self.assertEqual(HC.display_headline(good, location="China"), good)
        self.assertEqual(HC.display_headline("Gunman kills three", location=None), "Gunman kills three")    # no location: nothing invented

    def test_idempotent(self):
        import headline_clean as HC
        a = HC.display_headline("EMSC", location="Fiji region")
        self.assertEqual(HC.display_headline(a, location="Fiji region"), a)

    def test_source_adapters_say_what_happened(self):
        here = os.path.dirname(os.path.abspath(__file__))
        src = open(os.path.join(here, "..", "worker_src", "sources_ext.py")).read()
        self.assertNotIn('f"EMSC: M{m:.1f} earthquake {region}"', src)
        hub = open(os.path.join(here, "..", "wire_hub.py")).read()
        self.assertNotIn('"M %.1f - %s" % (m, reg or "location pending")', hub)


class RealtimeRows(unittest.TestCase):
    def test_stream_rows_are_gated(self):
        import heat_all, realtime
        cols = heat_all.COLS; ix = {c: i for i, c in enumerate(cols)}
        row = [None] * len(cols)
        row[ix["id"]] = "t-emsc-1"; row[ix["lat"]] = 7.9; row[ix["lon"]] = -80.9; row[ix["rank"]] = 2; row[ix["cat"]] = "natural disaster"
        row[ix["t"]] = "2026-12-05T09:00:00Z"; row[ix["title"]] = "EMSC"; row[ix["place"]] = "Panama"; row[ix["prec"]] = "country"
        row[ix["watch"]] = 0; row[ix["src"]] = "EMSC"; row[ix["url"]] = "https://www.seismicportal.eu/x"; row[ix["cc"]] = "PA"
        row[ix["tier"]] = "exact"; row[ix["arch"]] = 0; row[ix["fs"]] = "2026-12-05T09:00:00Z"
        heat = [tuple(row)]
        heat = [list(r) for r in heat]
        m3 = realtime._gated_map3(heat_all, heat)
        t = heat[0][ix["title"]]
        self.assertNotEqual(t.strip().lower(), "emsc")
        self.assertGreaterEqual(len(t.split()), 4)


class HubPlaces(unittest.TestCase):
    def test_chinese_tunnel_from_a_winnipeg_paper_is_china(self):
        import hub_place as HP
        g = HP.locate("Fire breaks out in Chinese traffic tunnel, killing 22", "", "", "Winnipeg Free Press")
        self.assertIn("China", g["label"] or "")
        self.assertNotIn("Winnipeg", g["label"] or "")

    def test_big_foreign_city_beats_the_outlet_home(self):
        import hub_place as HP
        g = HP.locate("Russia pummels Kyiv with ballistic missiles, killing 2 and wounding 17", "", "", "WDIV ClickOnDetroit")
        self.assertIn("Kyiv", g["label"] or "")

    def test_local_story_keeps_the_outlet_city(self):
        import hub_place as HP
        g = HP.locate("Winnipeg police investigate stabbing on Portage Avenue", "", "", "Winnipeg Free Press")
        self.assertIn("Winnipeg", g["label"] or "")

    def test_version_forces_a_relocate_pass(self):
        import hub_place as HP
        self.assertGreaterEqual(HP.VERSION, 5)


class FreshRefresh(unittest.TestCase):
    def test_fresh_returns_inside_the_budget_even_when_the_rebuild_is_slow(self):
        import wire_timeline as WT
        calls = {"n": 0}
        orig = (WT._page_build, WT._pstore, WT.page, WT._snap_refresh, WT._FR_BUDGET_S)
        try:
            def slow(*a, **k):
                calls["n"] += 1; time.sleep(1.5); return {"items": [], "end": True}
            WT._page_build = slow
            WT._pstore = lambda key, out: out
            WT.page = lambda *a, **k: {"items": [{"id": "x"}], "end": False}
            WT._snap_refresh = lambda block: None
            WT._FR_BUDGET_S = 0.2
            args = (None, None, 60, "", False, None, None, None, None, "", "", "")
            t0 = time.time(); out = WT._fresh_page(args); dt = time.time() - t0
            self.assertLess(dt, 1.0)
            self.assertEqual(out.get("stale"), 1)
            self.assertEqual(out["items"][0]["id"], "x")
            t0 = time.time(); out2 = WT._fresh_page(args)       # a rebuild is still running: straight to the cache
            self.assertLess(time.time() - t0, 0.5)
            self.assertEqual(calls["n"], 1)
            time.sleep(1.6)                                       # lock released after the slow build finished
            WT._page_build = lambda *a, **k: {"items": [{"id": "fresh"}], "end": True}
            WT._tag_out_orig = WT._tag_out
            out3 = WT._fresh_page(args)
            self.assertTrue(out3 is None or out3["items"][0]["id"] in ("fresh", "x"))
        finally:
            WT._page_build, WT._pstore, WT.page, WT._snap_refresh, WT._FR_BUDGET_S = orig


class HomeLabelRelocate(unittest.TestCase):
    """Dec 5 2026 (Matt t602u): a stored place equal to the outlet's own home market is re-checked against the story (live row h-79ae71dacdccee)."""
    def test_is_home_label(self):
        import hub_place as HP
        self.assertTrue(HP.is_home_label("Winnipeg, Manitoba, Canada", "Winnipeg Free Press"))
        self.assertFalse(HP.is_home_label("Fujian, China", "Winnipeg Free Press"))
        self.assertFalse(HP.is_home_label("Winnipeg, Manitoba, Canada", "BBC News"))

    def test_item_moves_from_outlet_home_to_story_place(self):
        import sqlite3, json
        import wire_timeline as WT
        t = "Fire breaks out in Chinese traffic tunnel, killing 22"
        sql = ("select 'h-79ae71dacdccee' id,'h-79ae71dacdccee' cluster_id,? title,'wreck' category,'Winnipeg, Manitoba, Canada' location,49.88 lat,-97.14 lon,"
               "'2026-12-05T01:59:38Z' event_time,'2026-12-05T01:59:38Z' first_seen,'2026-12-05T01:59:38Z' t,'2026-12-05T01:59:38Z' fs,'2026-12-05T01:59:38Z' u,0 dof,"
               "70 score,7 rank,'Low' confidence,1 n_items,1 n_families,'[\"winnipegfreepress.com\"]' families,? links,1 watchlist,? brief,'[]' sources,0 hidden,'2026-12-05T01:59:38Z' updated")
        c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
        r = c.execute(sql, (t, json.dumps([{"source": "Winnipeg Free Press", "url": "https://www.winnipegfreepress.com/x"}]),
                            "WHAT: A fire in a traffic tunnel in China's Fujian province killed 22 people.")).fetchone()
        WT._item(r, False)
        loc = ""
        for _ in range(40):
            loc = WT._item(r, False)["loc"]
            if "China" in loc: break
            time.sleep(0.25)
        self.assertIn("China", loc)
        self.assertNotIn("Winnipeg", loc)


class InCountryCue(unittest.TestCase):
    """Dec 5 2026 (Matt t602u): a headline that says "in Ukraine" / "Nigerian villages" beats the outlet's home country."""
    def test_headline_country_beats_outlet_home(self):
        import hub_place as HP
        self.assertEqual(HP.locate("Russia unleashes another dawn of terror in Ukraine: at least four dead", "", "", "Semana Colombia")["label"], "Ukraine")
        self.assertEqual(HP.locate("Gunmen kill at least 50 in central Nigerian villages", "", "", "Dhaka Tribune")["label"], "Nigeria")

    def test_state_and_city_names_are_not_countries(self):
        import hub_place as HP
        self.assertIsNone(HP._in_country_cue("Tourists in Georgia hurt"))
        self.assertIsNone(HP._in_country_cue("Investors in Washington worry"))
        self.assertIsNone(HP._in_country_cue("Man in Paris charged"))


class FixHomeLocOnSerializedItem(unittest.TestCase):
    """Dec 5 2026 (Matt t602u): feed-depth / hub items carry a baked place; the outlet's home is re-checked against the headline at read time."""
    def test_dhaka_tribune_nigeria(self):
        import wire_timeline as WT
        d = {"id": "h-c960635e5cef89", "h": "Gunmen kill at least 50 in central Nigerian villages", "loc": "Bangladesh", "src": ["Dhaka Tribune"],
             "lat": None, "lon": None, "g": "as", "s": "", "d": ""}
        for _ in range(40):
            WT._fix_home_loc(d)
            if d["loc"] != "Bangladesh": break
            time.sleep(0.25)
        self.assertEqual(d["loc"], "Nigeria")

    def test_real_home_story_stays(self):
        import wire_timeline as WT
        d = {"id": "h-aaaaaaaaaaaaaa", "h": "Dhaka garment workers march over unpaid wages", "loc": "Bangladesh", "src": ["Dhaka Tribune"], "lat": None, "lon": None, "g": "as"}
        WT._fix_home_loc(d); time.sleep(1.5); WT._fix_home_loc(d)
        self.assertIn("Bangladesh", d["loc"])


class HeadlineFirst(unittest.TestCase):
    def test_body_repeating_outlet_home_does_not_win(self):
        import wire_timeline as WT
        d = {"id": "h-c960635e5cef88", "h": "Gunmen kill at least 50 in central Nigerian villages", "loc": "Bangladesh", "src": ["Dhaka Tribune"],
             "lat": None, "lon": None, "g": "as", "s": "Bangladesh - via Dhaka Tribune. Gindin Akwati recorded the highest toll", "d": ""}
        for _ in range(40):
            WT._fix_home_loc(d)
            if d["loc"] != "Bangladesh": break
            time.sleep(0.25)
        self.assertEqual(d["loc"], "Nigeria")


if __name__ == "__main__":
    unittest.main()
