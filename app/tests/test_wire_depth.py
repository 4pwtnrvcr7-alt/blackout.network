"""Wire filter depth (Dec 1 2026, Matt pt157u "It's a ghost town"). Run: cd app && python3 -m unittest tests.test_wire_depth -v"""
import json, os, re, sys, tempfile, time, unittest
from unittest import mock
from urllib.parse import urlparse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp(prefix="wd_test_")
os.environ["BN_WIRE_DEPTH_DB"] = os.path.join(TMP, "wire_depth.db")
os.environ["BN_WIRE_DEPTH"] = "1"
import wire_depth as WD
import wire_depth_sources as DS
import wire_timeline as WT

BAN = re.compile(r"(^|\.)(t\.me|telegram\.|youtube\.com|youtu\.be|news\.google\.|timesnownews\.|timesnow\.|govinfo\.gov|federalregister\.gov|"
                 r"reddit\.com|lemmy\.|facebook\.com|twitter\.com|x\.com|instagram\.com|tiktok\.com|bsky\.|mastodon\.|hnrss\.org)", re.I)

class Catalog(unittest.TestCase):
    def test_size_unique_https_no_banned(self):
        self.assertGreaterEqual(len(DS.D), 1200)
        urls = [s["url"] for s in DS.D]; ids = [s["id"] for s in DS.D]
        self.assertEqual(len(urls), len(set(urls))); self.assertEqual(len(ids), len(set(ids)))
        for s in DS.D:
            self.assertTrue(s["url"].startswith("https://"), s["url"])
            self.assertFalse(BAN.search(urlparse(s["url"]).netloc), s["url"])
            self.assertNotRegex(s["name"] + " " + s["url"], re.compile(r"times\s*now|true\s*crime", re.I))
            self.assertIn(s["region"], {"na", "la", "eu", "me", "af", "as", "oc", "sea", "gl"})
            self.assertEqual(s["kind"], "rss")

    def test_catalog_total_and_beats(self):
        cat = WD.catalog()
        self.assertGreaterEqual(len(cat), 1900)
        beats = {s.get("beat") for s in DS.D}
        for b in ("cyber", "markets", "faith", "patents", "uap", "space", "infra", "wreck", "hazard", "conflict", "politics", "crime", "disease"):
            self.assertIn(b, beats, b)
        self.assertFalse(any(s["kind"] == "seattle" for s in cat))      # the depth store never repeats the live 911 dispatch feed

class Classify(unittest.TestCase):
    def src(self, beat, cat="", official=False):
        return {"id": "t", "kind": "rss", "url": "https://example.org/feed", "cat": cat, "official": official, "name": "Example", "region": "gl", "beat": beat}

    def it(self, title, summary=""):
        return {"key": "rss:https://example.org/" + title, "title": title, "link": "https://example.org/a", "pub": time.time() - 3600,
                "summary": summary, "loc": "", "lat": None, "lon": None, "rank": None}

    def test_beats(self):
        k, _, why = WD.classify(self.src("faith", "spiritual/religious"), self.it("Pope Leo calls for peace on visit to Lebanon"))
        self.assertEqual((k, why), ("faith", None))
        k, _, why = WD.classify(self.src("markets", "financial"), self.it("Asian stocks slide as investors weigh rate outlook"))
        self.assertEqual((k, why), ("markets", None))
        k, _, why = WD.classify(self.src("uap", "ufo/uap"), self.it("Pentagon AARO releases new UAP sighting report"))
        self.assertEqual((k, why), ("uap", None))
        k, _, why = WD.classify(self.src("space", "space weather"), self.it("Strong solar flare erupts, radio blackout over the Pacific"))
        self.assertEqual((k, why), ("space", None))
        # a general story on a space site is not Space weather
        k, _, why = WD.classify(self.src("space", "space weather"), self.it("NASA budget hearing set for next week in Congress"))
        self.assertNotEqual(k, "space")

    def test_gates(self):
        _, _, why = WD.classify(self.src("markets", "financial"), self.it("Best Black Friday deals on laptops"))
        self.assertTrue(why)
        _, _, why = WD.classify(self.src("faith"), self.it("Sports"))
        self.assertTrue(why)
        _, _, why = WD.classify(self.src(""), self.it("Taylor Swift album review: the best tracks ranked"))
        self.assertTrue(why)

    def test_general_rehome(self):
        k, _, why = WD.classify(self.src(""), self.it("Parliament passes emergency budget bill after late-night vote"))
        self.assertIsNone(why); self.assertEqual(k, "politics")
        k, _, why = WD.classify(self.src(""), self.it("Thousands protest in the capital against new austerity law"))
        self.assertIsNone(why); self.assertEqual(k, "unrest")

class Store(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        c = WD._wdb()
        with c:
            c.execute("DELETE FROM items")
        rows = []
        base = time.time() - 86400 * 30
        for i in range(300):
            k = "faith" if i % 3 == 0 else "uap" if i % 3 == 1 else "markets"
            ts = WD._iso(base + i * 3600)
            it = {"id": "h-%014d" % i, "t": ts, "h": "Item %d headline here" % i, "s": "", "d": "", "k": k, "g": "eu" if i % 2 else "as", "r": 3,
                  "c": "Low", "loc": "Not listed", "n": 1, "f": 1, "src": ["Example"], "l": [{"s": "Example", "u": "https://example.org/%d" % i}],
                  "a": 0, "w": 1, "et": ts, "do": 0, "lat": None, "lon": None, "fs": ts, "u": ts, "xu": ""}
            row = {"cluster_id": it["id"], "title": it["h"], "category": "", "brief": "WHAT: x"}
            rows.append((it["id"], ts, k, it["g"], 3, "rss", "t", "item %d" % i, 0, time.time(), json.dumps(it), json.dumps(row), 1))
        with c:
            c.executemany("INSERT INTO items(id, t, k, g, r, src, sid, tkey, gen, at, j, row, en) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        WD._RC["at"] = 0

    def test_query_and_paging(self):
        self.assertTrue(WD.ready())
        with mock.patch.object(WT, "_adb", return_value=None):
            p1 = WT._depth_page(limit=40, cats="faith")
            self.assertEqual(len(p1["items"]), 40); self.assertFalse(p1["end"]); self.assertTrue(p1["depth"])
            self.assertTrue(all(it["k"] == "faith" for it in p1["items"]))
            ts = [it["t"] for it in p1["items"]]; self.assertEqual(ts, sorted(ts, reverse=True))
            seen = {it["id"] for it in p1["items"]}; cur = p1["next"]; n = 40
            while cur:
                p = WT._depth_page(before=cur, limit=40, cats="faith")
                for it in p["items"]:
                    self.assertNotIn(it["id"], seen); seen.add(it["id"])
                cur = p["next"]; n += len(p["items"])
            self.assertEqual(n, 100)
            p2 = WT._depth_page(limit=40, cats="uap,markets", regs="eu")
            self.assertTrue(all(it["k"] in ("uap", "markets") and it["g"] == "eu" for it in p2["items"]))
            self.assertIsNone(WT._depth_page(limit=40))                      # unfiltered: the normal path
            self.assertIsNone(WT._depth_page(limit=40, cats="faith", q="pope"))   # search: the normal path

    def test_page_uses_depth_for_filters(self):
        WT._reset_caches()
        with mock.patch.object(WT, "_adb", return_value=None), mock.patch.object(WT, "start_warm", lambda: None):
            t0 = time.time()
            out = WT.page(limit=40, cats="uap")
            self.assertLess(time.time() - t0, 0.3)
            self.assertTrue(out.get("depth")); self.assertEqual(len(out["items"]), 40)

    def test_story_row(self):
        r = WD.story_row("h-%014d" % 5)
        self.assertEqual(r["cluster_id"], "h-%014d" % 5)
        self.assertEqual(r["rising"], 0)
        self.assertIsNone(WD.story_row("h-missing"))

class Client(unittest.TestCase):
    def test_filters_page_the_server(self):
        with open(os.path.join(os.path.dirname(WT.__file__), "wire_timeline_static", "app.js")) as fh:
            js = fh.read()
        i = js.index("function applyPool(){")
        self.assertIn("if(F.cats.size||F.regs.size)return false;", js[i:i + 400])

if __name__ == "__main__":
    unittest.main()
