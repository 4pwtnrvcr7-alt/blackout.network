"""Nov 25 2026 (pt1917u): category filters scan the whole history and never report `end` early."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_timeline as W

def _rows(n, special_at):
    out = []
    for i in range(n):
        cat, title = ("space weather", "Geomagnetic Storm Watch") if i == special_at else ("natural disaster", "Flood warning")
        out.append({"id": f"{i:016x}", "t": f"2026-{1 + (n - i) * 11 // n:02d}-01T00:00:{i % 60:02d}Z".replace("-00-", "-01-"),
                    "title": title, "location": "", "category": cat, "lat": None, "lon": None})
    out.sort(key=lambda r: (r["t"], r["id"]), reverse=True)
    return out

class CategoryScanTest(unittest.TestCase):
    def setUp(self):
        self.sv = (W._fetch_window, W._item, W._public_row, W._SCAN_BUDGET_S)
        self.rows = _rows(9000, 8990)
        def fw(ct, cid, n, newer, *a, meta=None, live_n=None):
            older = [r for r in self.rows if (r["t"], r["id"]) < (ct, cid)]
            got = older[:n]
            if meta is not None:
                meta["done"] = len(got) < n
                meta["edge"] = (got[-1]["t"], got[-1]["id"]) if got else None
            return [(r, True) for r in got]
        W._fetch_window = fw
        W._item = lambda r, a, **k: {"id": r["id"], "t": r["t"]}
        W._public_row = lambda r, a: True

    def tearDown(self):
        W._fetch_window, W._item, W._public_row, W._SCAN_BUDGET_S = self.sv

    def test_sparse_category_past_old_cap_is_found(self):
        d = W._page_build(limit=100, cats="space")
        self.assertEqual(len(d["items"]), 1)
        self.assertTrue(d["end"])

    def test_budget_cut_returns_cursor_not_end(self):
        W._SCAN_BUDGET_S = 0.0
        d = W._page_build(limit=100, cats="space")
        self.assertFalse(d["end"]); self.assertTrue(d["next"])
        got, cur = list(d["items"]), d["next"]
        for _ in range(50):
            if not cur: break
            d = W._page_build(before=cur, limit=100, cats="space"); got += d["items"]; cur = d["next"]
        self.assertEqual(len(got), 1)

    def test_stored_space_weather_beats_storm_word(self):
        self.assertEqual(W.cat_key("space weather", "Geomagnetic Storm Watch issued", False), "space")
        self.assertEqual(W.cat_key("war/conflict", "M 6.1 earthquake near Tonga", False), "quake")



class StormVerbTest(unittest.TestCase):
    def test_raid_is_conflict_not_weather(self):
        import storm_verb as S, card_photo as C
        t = "Israeli occupation forces storm a Palestinian residential building in the Khallet al-Iman neighborhood in Nablus"
        self.assertEqual(W.cat_key("natural disaster", t, False), "conflict")
        self.assertIsNone(C.hazard_for(t))
        self.assertEqual(S.fix_category("natural disaster", t), "war/conflict")
        for w in ("Winter Storm Warning issued November 25", "Tropical Storm Sara nears Honduras", "storm surge expected"):
            self.assertEqual(W.cat_key("natural disaster", w, False), "weather", w)
            self.assertFalse(S.is_raid(w))

    def test_raid_tags(self):
        os.environ.setdefault("BN_XTAGS_DB", "/tmp/bn_test_xtags_cat.db")
        import x_share as X
        t = "Israeli occupation forces storm a Palestinian residential building in the Khallet al-Iman neighborhood in the city of Nablus, West Bank"
        tags = X.finalize_tags(["#Storm", "#israel", "#WestBank", "#Palestinian", "#Khallet"],
                               item={"title": t, "category": "natural disaster", "location": "Nablus, West Bank"})
        self.assertNotIn("#Storm", tags); self.assertNotIn("#Khallet", tags); self.assertIn("#Israel", tags)
        self.assertNotIn("#edge", X.finalize_tags(["#edge", "#HKCERT"], item={"title": "Microsoft Edge Multiple Vulnerabilities", "category": "cyber"}))
if __name__ == "__main__": unittest.main()


class NameFragmentTagTest(unittest.TestCase):
    def test_nablus_share_text_has_no_name_fragments(self):
        import x_share as X
        t = ("Israeli occupation forces storm a Palestinian residential building in the Khallet al-Iman neighborhood "
             "in the Jabal al-Shamali area of \u200b\u200bNablus, occupied West Bank.")
        it = {"cluster_id": "ad60f9d6117085cd", "title": t, "headline": t, "category": "War/conflict", "location": "Nablus", "brief": ""}
        tail = X.share_text(it, url="", headline=t).split(".")[-1]
        for bad in ("#Khallet", "#Iman", "#Storm", "#Jabal", "#Shamali"):
            self.assertNotIn(bad, tail)
        self.assertIn("#Nablus", tail)


class ObitAndJunk(unittest.TestCase):
    """Nov 28 2026 (COS-75): Obituaries hold death notices only; incident deaths take their incident's category; page-title junk is not listed."""
    def test_incident_deaths_are_not_obituaries(self):
        import wire_timeline as W
        self.assertEqual(W.cat_key("other", "The Twin Cities Uber driver victimized in a brutal attack by a customer in Hopkins has died", False), "crime")
        self.assertNotEqual(W.cat_key("other", "Ilia Isaev, injured in the residential building explosion in Ponichala, has died", False), "deaths")
        self.assertNotEqual(W.cat_key("obituary", "Man dies after police chase", False), "deaths")
        self.assertEqual(W.cat_key("other", "Jimmy Carter dies at 100", False), "deaths")
        self.assertEqual(W.cat_key("obituary", "Robert Smith, physicist who mapped the cosmos, dies at 91", False), "deaths")

    def test_page_junk(self):
        import wire_timeline as W, sqlite3
        c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
        def row(t, r, n=1): return c.execute("select ? title, ? rank, ? n_items", (t, r, n)).fetchone()
        self.assertTrue(W._page_junk(row('TechSpot - Article "1Password confirms data breach"', 3)))
        self.assertTrue(W._page_junk(row("Whistleblowing and Protection Against Retaliation Policy.", 1)))
        self.assertTrue(W._page_junk(row("Satellite fire hotspots: 76 detections (851 MW) near 30.0, -91.0", 1)))
        self.assertFalse(W._page_junk(row("Satellite fire hotspots: 900 detections (9000 MW) near 1, 2", 6)))
        self.assertFalse(W._page_junk(row("Croatia: Orange wind warning, 1 area - MeteoAlarm", 4)))
        self.assertFalse(W._page_junk(row("Trump's Iran policy shifts", 2)))
