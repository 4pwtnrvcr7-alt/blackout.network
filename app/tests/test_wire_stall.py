# -*- coding: utf-8 -*-
"""Wire stall fix (Matt t140u, Dec 1 2026): /api/wire_tl speed, pagination, clerical junk."""
import os, sys, time, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

META = ("Content Files PDF XML TEXT Metadata download Descriptive Metadata (MODS) "
        "Preservation Metadata (PREMIS) All Content and Metadata files, including…")

def _it(i, h, s="", r=3, k="other", t=None):
    t = t or ("2026-12-01T0%d:00:00Z" % (9 - i))
    return {"id": "h-%s" % i, "t": t, "h": h, "s": s, "d": "", "k": k, "g": "na",
            "r": r, "src": ["AP"], "l": [{"s": "AP", "u": "https://example.com/%s" % i}],
            "loc": "", "lat": None, "lon": None, "n": 1}

class ClericalJunk(unittest.TestCase):
    def test_govinfo_metadata_and_fr_notices(self):
        import wire_timeline as W
        self.assertTrue(W.clerical_junk("S. 5804 (IS) - Eliminating Debtor's Prison for Kids Act of 2026", META))
        self.assertTrue(W.clerical_junk("National Institute of Allergy and Infectious Diseases; Notice of Meeting", "via Federal Register"))
        self.assertTrue(W.clerical_junk("Southern Star Central Gas Pipeline Company, Inc.; Notice of Request Under Blanket Authorization and Establishing Intervention and Protest Deadline"))
        self.assertFalse(W.clerical_junk("FEMA issues a major disaster declaration for Kentucky", "Federal emergency funds approved"))
        self.assertFalse(W.clerical_junk("Safety Zone; Charleston Captain of the Port Zone, Charleston, SC", "The Coast Guard is proposing to establish a safety zone"))
        self.assertTrue(W._item_junk(_it(1, "S. 5801 (IS) - Correctional Facilities Occupational Safety and Health Act of 2026", META)))
        self.assertFalse(W._item_junk(_it(2, "Minister Anand announces new sanctions targeting Russia", "Canada announced additional sanctions")))

    def test_page_junk_reads_brief(self):
        import wire_timeline as W
        self.assertTrue(W._page_junk({"title": "S. 5820 (IS) - Pre-Payment Fraud Prevention Act", "rank": 3, "n_items": 1, "brief": META, "links": "[]", "category": "crime"}))
        self.assertTrue(W._page_junk({"title": "CDC Advisory Committee; Notice of Meeting", "rank": 3, "n_items": 1, "brief": "", "links": "[]", "category": "disease"}))

class PoolAndCache(unittest.TestCase):
    def setUp(self):
        import wire_timeline as W
        self.W = W
        items = [
            _it(1, "Quake off Chile", "USGS reports a magnitude 7.4", 8, "quake", "2026-12-01T09:00:00Z"),
            _it(2, "S. 5804 (IS) - Eliminating Debtor's Prison for Kids Act of 2026", META, 3, "crime", "2026-12-01T08:50:00Z"),
            _it(3, "Flood warning for the River Thames", "Rising river levels expected this morning", 5, "weather", "2026-12-01T08:40:00Z"),
            _it(4, "NIH; Notice of Meeting", "via Federal Register", 3, "other", "2026-12-01T08:30:00Z"),
        ]
        # pad so the cached window is considered usable (>= 8)
        for n in range(5, 16):
            items.append(_it(n, "Wire story %d" % n, "A real news brief about event %d" % n, 4, "conflict",
                             "2026-12-01T08:%02d:00Z" % (25 - n)))
        W._POOL.update(ready=True, items=items, counts={"all": len(items)}, at=time.time(), err="", building=False)
        self.addCleanup(self._clear_pool)

    def _clear_pool(self):
        self.W._pool_clear()

    def test_pool_hides_clerical_and_does_not_end_the_feed(self):
        W = self.W
        out = W._page_from_pool(limit=8)
        self.assertIsNotNone(out)
        heads = [it["h"] for it in out["items"]]
        self.assertTrue(any("Quake" in h for h in heads))
        self.assertFalse(any("Content Files" in (it.get("s") or "") for it in out["items"]))
        self.assertFalse(any("Notice of Meeting" in h for h in heads))
        self.assertFalse(out["end"])
        self.assertTrue(out.get("next"))

    def test_cursor_past_pool_falls_through(self):
        W = self.W
        last = W._POOL["items"][-1]
        out = W._page_from_pool(before="%s|%s" % (last["t"], last["id"]), limit=8)
        self.assertIsNone(out)

    def test_cached_window_serves_odd_limits_without_sqlite(self):
        W = self.W
        out = W._page_from_cached_window(limit=5)
        self.assertIsNotNone(out)
        self.assertGreaterEqual(len(out["items"]), 5)
        self.assertFalse(any(W.clerical_junk(it["h"], it.get("s") or "") for it in out["items"]))
        # pagination within the window
        edge = out["items"][-1]
        nxt = W._page_from_cached_window(before="%s|%s" % (edge["t"], edge["id"]), limit=5)
        self.assertIsNotNone(nxt)
        self.assertTrue(nxt["items"])
        ids = {it["id"] for it in out["items"]}
        self.assertTrue(all(it["id"] not in ids for it in nxt["items"]))

    def test_pool_refresh_is_two_scans_not_one_per_category(self):
        src = open(os.path.join(os.path.dirname(self.W.__file__), "wire_timeline.py"), encoding="utf-8").read()
        self.assertIn('for name, sev in (("all", None), ("hi", "hi"))', src)
        self.assertNotIn("for name, sev, cat in facets", src)
        self.assertIn("db_timeout", src)
        self.assertIn("_page_from_cached_window", src)

class HubIngest(unittest.TestCase):
    def test_clerical_item_helper(self):
        import wire_hub as H
        self.assertTrue(H._clerical_item("S. 5804 (IS) - A Bill", META))
        self.assertTrue(H._clerical_item("Agency; Notice of Meeting"))
        self.assertFalse(H._clerical_item("Tsunami warning issued for Hawaii", "Pacific Tsunami Warning Center"))

    def test_poller_is_throttled(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "wire_hub.py"), encoding="utf-8").read()
        self.assertIn("ThreadPoolExecutor(3)", src)
        self.assertIn("due[:12]", src)
        self.assertNotIn("ThreadPoolExecutor(10)", src)
        self.assertNotIn("due[:36]", src)

class ClientCopy(unittest.TestCase):
    def test_footer_and_timeout(self):
        import wire_timeline as W
        js = open(os.path.join(os.path.dirname(W.__file__), "wire_timeline_static", "app.js"), encoding="utf-8").read()
        css = open(os.path.join(os.path.dirname(W.__file__), "wire_timeline_static", "app.css"), encoding="utf-8").read()
        self.assertIn("API_MS=8000", js)
        self.assertIn("function lim(){return botCur?40:80}", js)
        self.assertIn("END OF WIRE", js)
        self.assertNotIn("Signal zero", js)
        self.assertIn("Could not load older signals", js)
        self.assertIn(".tl-retry", css)
        self.assertNotIn("#FFC21A", css)
        self.assertNotIn("yellow", css.lower())

if __name__ == "__main__":
    unittest.main()
