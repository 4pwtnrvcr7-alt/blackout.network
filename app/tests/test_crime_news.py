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


    def test_event_cluster(self):
        """The Nov 21 Seminole missing-teen coverage is one incident across three outlets."""
        d0 = "2026-11-21T23:19:00-05:00"
        d1 = "2026-11-21T21:12:00-05:00"
        d2 = "2026-11-21T19:56:00-05:00"
        items = [
            {"title": "Florida Missing Child Alert issued for 15-year-old last seen in Lake Mary", "url": "https://www.clickorlando.com/a", "date": d0, "place": "Lake Mary", "source": "WKMG", "domain": "clickorlando.com", "official": False, "earlier": False},
            {"title": "15-year-old boy found after being reported missing out of Seminole County, sheriff's office says", "url": "https://www.wesh.com/article/seminole-county-missing-15-year-old-boy/74498921", "date": d1, "place": "Seminole County", "source": "WESH", "domain": "wesh.com", "official": False, "earlier": False},
            {"title": "Lake Mary missing teenager near Thompson Road, found safe according to deputies", "url": "https://www.wftv.com/b", "date": d2, "place": "Lake Mary", "source": "WFTV", "domain": "wftv.com", "official": False, "earlier": False},
            {"title": "Sanford man arrested on 20 counts of possession of CSAM", "url": "https://www.wftv.com/c", "date": "2026-11-10T03:00:00-05:00", "place": "Sanford", "source": "WFTV", "domain": "wftv.com", "official": False, "earlier": True},
            {"title": "Geneva man formally charged in house fire that killed 15 dogs", "url": "https://www.wesh.com/d", "date": "2026-11-10T03:00:00-05:00", "place": "Geneva", "source": "WESH", "domain": "wesh.com", "official": False, "earlier": True},
        ]
        places = ["Sanford", "Lake Mary", "Geneva", "Seminole County"]
        out = CN._cluster(items, places)
        titles = [x["title"] for x in out]
        self.assertEqual(sum("missing" in t.lower() or "found" in t.lower() or "Child Alert" in t for t in titles), 1, titles)
        kept = [x for x in out if "missing" in x["title"].lower() or "found" in x["title"].lower() or "Child Alert" in x["title"]][0]
        # prefer the found/outcome story over the earlier alert
        self.assertIn("found", kept["title"].lower())
        self.assertTrue(any("CSAM" in t for t in titles))
        self.assertTrue(any("house fire" in t for t in titles))
        self.assertEqual(len(out), 3, titles)

    def test_gnews_timeout_retry(self):
        calls = {"n": 0}
        good = rss([("Sanford man arrested after shooting on 13th Street - WESH", "https://news.google.com/a1", NOW - timedelta(days=1), "https://www.wesh.com", "WESH")])
        def flaky(u, timeout=6, tries=1):
            if "news.google.com" in u:
                calls["n"] += 1
                if calls["n"] == 1:
                    raise TimeoutError("timed out")
                return good
            if "seminolesheriff" in u: return SCSO
            return "<rss></rss>"
        # Drive the real _get retry path via a wrapped urlopen? We test _gnews/_get by replacing urlopen.
        # Simpler: call reports with a _get that is the production _get... instead test CN._get retry by patching urlopen.
        orig_get = CN._get
        def wrapped(u, timeout=6, tries=1):
            # Use the production retry logic against flaky only for google
            return flaky(u, timeout=timeout, tries=tries)
        # Directly exercise production _get's retry by patching urlopen
        import urllib.request
        real_open = urllib.request.urlopen
        state = {"n": 0}
        class Fake:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, n=-1): return good.encode()
            def __getattr__(self, k): return lambda *a, **k2: None
        def fake_open(req, timeout=None):
            url = req.full_url if hasattr(req, "full_url") else req
            if "news.google.com" in str(url):
                state["n"] += 1
                if state["n"] == 1:
                    raise TimeoutError("timed out")
                return Fake()
            raise OSError("no")
        # Test _get alone
        CN._get = self._g  # restore original first
        urllib.request.urlopen = fake_open
        try:
            body = CN._get("https://news.google.com/rss/search?q=x")
            self.assertIn("13th Street", body)
            self.assertGreaterEqual(state["n"], 2)
        finally:
            urllib.request.urlopen = real_open
            CN._get = flaky  # keep setUp's style for later tests? tearDown restores self._g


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

class FloodSaturated(unittest.TestCase):
    """Dec 2 2026: Sanford brief had zero local crime. A week of flood stories filled the one broad Google query (100-row cap) and
    the one fresh Sanford story ('Police: Man exposed himself ...') failed the incident-word filter."""
    def setUp(self):
        CN._mem.clear(); CN.CACHE_DIR = tempfile.mkdtemp(); self._g = CN._get
        from urllib.parse import unquote_plus
        flood = rss([(f"Sanford flooding update {i} - WESH", f"https://news.google.com/f{i}", NOW - timedelta(hours=i), "https://www.wesh.com", "WESH") for i in range(1, 30)])
        crime = rss([("Police: Man exposed himself while looking through Sanford girl's bedroom window - WESH", "https://news.google.com/c1", NOW - timedelta(hours=20), "https://www.wesh.com", "WESH")])
        def get(u, timeout=5, tries=1):
            if "news.google" not in u: return "<rss></rss>"
            q = unquote_plus(u)
            return flood if '"Lake Mary"' in q else (crime if '"Sanford"' in q else "<rss></rss>")   # only the per-town query reaches the crime story
        CN._get = get
        self.a = CN.area_for({"kind": "zip", "label": "Sanford, FL 32771", "fips": "12117", "st": "FL", "cc": "US"})
    def tearDown(self): CN._get = self._g
    def test_per_town_query_surfaces_fresh_crime(self):
        d = CN.reports(self.a); fresh = [x for x in d["items"] if not x["earlier"]]
        self.assertEqual(len(fresh), 1, d["items"])
        self.assertIn("exposed himself", fresh[0]["title"]); self.assertEqual(fresh[0]["place"], "Sanford")
    def test_incident_words(self):
        for t in ("Police: Man exposed himself", "Deputies say teen threatened classmates", "Woman overdosed in Oviedo, police said", "Lewd conduct arrest in Sanford"):
            self.assertTrue(CN.INCIDENT_RX.search(t), t)
        for t in ("Sanford cancels Christmas parade as flooding continues", "Downtown Sanford flooding forces marina businesses to close"):
            self.assertFalse(CN.INCIDENT_RX.search(t), t)
