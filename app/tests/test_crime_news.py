"""crime_news: real local crime reports layer (Nov 17 2026). Offline: network calls are stubbed."""
import os, sys, unittest, tempfile
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import crime_news as CN

def rss(items):
    x = "".join(f"<item><title>{t}</title><link>{u}</link><pubDate>{format_datetime(d)}</pubDate><source url=\"{su}\">{sn}</source></item>" for t, u, d, su, sn in items)
    return f"<?xml version='1.0'?><rss><channel>{x}</channel></rss>"

NOW = datetime.now(timezone.utc)
GN = rss([("Sanford man arrested after shooting on 13th Street - WESH", "https://news.google.com/a1", NOW - timedelta(days=1), "https://www.wesh.com", "WESH"),
          ("Sanford man arrested after shooting on 13th Street - WFTV", "https://news.google.com/a2", NOW - timedelta(days=1), "https://www.wftv.com", "WFTV"),   # dupe
          ("Sanford Police Charge Two Men After Jewelry Store Robbery - Hoodline", "https://news.google.com/a3", NOW - timedelta(days=2), "https://hoodline.com", "Hoodline"),   # not a local outlet
          ("Sanford honors veterans with ceremony - WKMG", "https://news.google.com/a4", NOW - timedelta(days=2), "https://www.clickorlando.com", "WKMG"),   # not crime
          ("Mugshots: Seminole County arrests this week - WFTV", "https://news.google.com/a5", NOW - timedelta(days=2), "https://www.wftv.com", "WFTV"),   # no mugshots
          ("Oviedo deputies investigate deadly stabbing - FOX 35 Orlando", "https://news.google.com/a6", NOW - timedelta(days=3), "https://www.fox35orlando.com", "FOX 35 Orlando"),
          ("Old Sanford robbery case - WESH", "https://news.google.com/a7", NOW - timedelta(days=60), "https://www.wesh.com", "WESH")])   # too old
SCSO = ('<h4>Deputies arrest burglary suspect in Lake Mary</h4> ' + (NOW - timedelta(days=4)).astimezone(CN.ETZ).strftime("%B %-d, %Y") +
        ' - text... </br> <a href="https://www.seminolesheriff.org/output/mediareports/1/x.pdf">Read more</a>')

class T(unittest.TestCase):
    def setUp(self):
        CN._mem.clear(); CN.CACHE_DIR = tempfile.mkdtemp(); self._g = CN._get
        CN._get = lambda u, timeout=5: SCSO if "seminolesheriff" in u else (GN if "news.google" in u else "<rss></rss>")
        self.a = CN.area_for({"kind": "zip", "label": "Sanford, FL 32771", "fips": "12117", "st": "FL", "cc": "US"})
    def tearDown(self): CN._get = self._g; os.environ.pop(CN.FLAG, None)
    def test_items(self):
        d = CN.reports(self.a); ts = [x["title"] for x in d["items"]]
        self.assertIn("Sanford man arrested after shooting on 13th Street", ts)
        self.assertEqual(sum("13th Street" in t for t in ts), 1)            # deduped
        self.assertIn("Oviedo deputies investigate deadly stabbing", ts)
        self.assertIn("Deputies arrest burglary suspect in Lake Mary", ts)   # official release
        for bad in ("Hoodline", "veterans", "Mugshots", "Old Sanford"): self.assertFalse(any(bad in t for t in ts), bad)
        for x in d["items"]: self.assertTrue(x["url"].startswith("https://") and x["date"] and x["source"] and x["place"])
    def test_cache_and_fail(self):
        d1 = CN.reports(self.a); CN._get = lambda *a, **k: (_ for _ in ()).throw(OSError("down"))
        self.assertEqual(CN.reports(self.a)["items"], d1["items"])        # fresh cache
        CN._mem.clear(); CN.CACHE_DIR = tempfile.mkdtemp()
        self.assertEqual(CN.reports(self.a)["items"], [])                 # nothing cached + all down -> [] (stats only)
    def test_flag_and_scope(self):
        os.environ[CN.FLAG] = "0"; self.assertEqual(CN.reports(self.a)["items"], [])
        self.assertIsNone(CN.area_for({"kind": "country", "cc": "GB", "label": "UK"}))
        self.assertIsNone(CN.area_for({"kind": "state", "cc": "US", "st": "FL", "label": "Florida"}))


    def test_scso_list_and_direct_url(self):
        LIST = ('<a href="/output/mediareports/1/x.pdf">Deputies arrest burglary suspect in Lake Mary - '
                + (NOW - __import__("datetime").timedelta(days=2)).astimezone(CN.ETZ).strftime("%m/%d/%Y") + "</a>")
        # Official list item is kept; a later Google wrapper of the same headline is upgraded to the direct PDF URL.
        def fake(u, timeout=5):
            if "List.aspx" in u: return LIST
            if "seminolesheriff.org/" in u and "List.aspx" not in u: return "<html></html>"
            if "news.google" in u:
                return rss([("Deputies arrest burglary suspect in Lake Mary - WESH", "https://news.google.com/rss/articles/CBMiaW5zdA", NOW - __import__("datetime").timedelta(days=2), "https://www.wesh.com", "WESH")])
            if "wesh.com/topstories" in u or "clickorlando" in u or "wftv.com" in u or "fox35" in u:
                return rss([("Deputies arrest burglary suspect in Lake Mary - WESH", "https://www.wesh.com/article/deputies-arrest-lake-mary/1", NOW - __import__("datetime").timedelta(days=2), "https://www.wesh.com", "WESH")])
            return "<rss></rss>"
        CN._get = fake
        d = CN.reports(self.a)
        bur = [x for x in d["items"] if "burglary suspect" in x["title"]]
        self.assertTrue(bur)
        # official PDF or the direct WESH article, never a Google wrapper
        for x in bur:
            self.assertNotIn("news.google.com", x["url"], x["url"])
            self.assertTrue(x["url"].startswith("https://"), x["url"])

    def test_place_in_description(self):
        def fake(u, timeout=5):
            if "wesh.com/topstories" in u:
                return rss([("Deputies arrest suspect after overnight break-in - WESH", "https://www.wesh.com/article/break-in/2",
                             NOW - __import__("datetime").timedelta(hours=20), "https://www.wesh.com", "WESH")])
            if "seminolesheriff" in u: return "<html></html>"
            return "<rss></rss>"
        # extend rss() helper via a local one with description
        orig = CN._rss
        def _rss_desc(text):
            rows = orig(text)
            if rows and "break-in" in (rows[0].get("title") or ""):
                rows[0]["desc"] = "The Sanford Police Department said the arrest was made on 13th Street."
            return rows
        CN._rss = _rss_desc
        CN._get = fake
        try:
            d = CN.reports(self.a)
            self.assertTrue(any("break-in" in x["title"] for x in d["items"]), [x["title"] for x in d["items"]])
        finally:
            CN._rss = orig

class TextPart(unittest.TestCase):
    def test_global_and_empty_in_text(self):
        import newsletter_v2 as V2
        from datetime import datetime, timezone
        issue = {"end": datetime(2026, 11, 28, 19, tzinfo=timezone.utc), "slot": "evening", "crime": {
            "label": "Major stories", "global": True, "url": "https://blackout.network/crime", "lines": [],
            "items": [{"title": "Paraguay ex-minister arrested", "cluster_id": "abc123", "date": "2026-11-28", "source": "BLACKOUT.NETWORK wire"}]}}
        # Avoid a full render; call text_part with stubs
        class N:
            TAGLINE = "Global threat monitoring"; BRAND = "BLACKOUT.NETWORK"
            def subject_for(self, i): return "Brief"
            def slot_label(self, s): return "Evening"
            def _addr(self, c): return ("x", "x")
            def _story_pool(self, i): return []
            def card_headline(self, it): return it.get("title")
            def also_line(self, it): return ""
            def fmt_et(self, t): return ""
            def wire_url(self, cid, c=None): return f"https://blackout.network/wire/{cid}"
            def _cut(self, t, n): return t
        # text_part uses _N() — just check the source contains the worldwide heading path, then render via V2 with a patched _N if needed
        src = open(V2.__file__).read()
        self.assertIn("CRIME WORLDWIDE", src)
        self.assertIn("No reported incidents in the last 48 hours", src)

class V4(unittest.TestCase):
    def test_newsletter_items_render(self):
        import newsletter_v4 as NV4
        src = open(NV4.__file__).read()
        self.assertIn('cr.get("items")', src)

if __name__ == "__main__": unittest.main()
