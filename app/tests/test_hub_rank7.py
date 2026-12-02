"""Hub Rank 7+ (Matt t205u-t210u): structured agency severities and strict 3-outlet promotion. scanner.rank_cluster untouched.
Run: cd app && NEWSLETTER_NO_WORKER=1 python3 -m unittest tests.test_hub_rank7 -v
"""
import json, os, sqlite3, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_hub as H
import wire_hub_sources as WS


class Promotion(unittest.TestCase):
    def test_needs_three_outlets(self):
        t = "Russian ballistic missile strike on Kyiv kills 25 people"
        self.assertEqual(H.promoted_rank(t, 5, 2), 5)
        self.assertEqual(H.promoted_rank(t, 5, 3), 7)

    def test_mass_casualty_count(self):
        self.assertEqual(H.promoted_rank("Bus bombing in Quetta: 14 killed, dozens wounded", 5, 3), 7)
        self.assertEqual(H.promoted_rank("Earthquake death toll rises as 1,200 people killed", 5, 4), 8)
        self.assertEqual(H.promoted_rank("Hundreds killed in Darfur massacre, UN says", 5, 3), 8)

    def test_no_fluff_promotion(self):
        self.assertEqual(H.promoted_rank("Two people killed in house fire in Ohio", 4, 6), 4)
        self.assertEqual(H.promoted_rank("Protesters march in Belgrade against government", 3, 8), 3)
        self.assertEqual(H.promoted_rank("Trial begins over 2015 massacre of 20 villagers", 5, 5), 5)   # past event coverage
        self.assertEqual(H.promoted_rank("Missile test scheduled next week", 3, 2), 3)
        self.assertEqual(H.promoted_rank("Houthis fire ballistic missile toward Red Sea shipping", 4, 3), 6)   # scanner: wording alone is a 6
        self.assertEqual(H.promoted_rank("Military stages coup, declares martial law in capital", 4, 3), 7)

    def test_official_never_promoted_by_outlets(self):
        self.assertEqual(H.promoted_rank("Flood Warning for X", 5, 9, official=True), 5)


    def test_followups_and_cumulative_tolls_not_promoted(self):
        # real false positives from the Dec 1 2026 local ingest pass
        for t in ("Paraguayan police arrested former first lady Leticia Ocampos on Tuesday, widening an investigation into a major bank collapse",
                  "The first vaccine designed to protect against a rare virus that causes Ebola has begun testing in Congo, where the disease has killed more than 6,000 people",
                  "Over 100 killed by airstrikes since ICJ ruling"):
            self.assertEqual(H.promoted_rank(t, 5, 4), 5, t)
        self.assertEqual(H.promoted_rank("More than 100 dead after migrant boat sinks heading towards Canary Islands from Senegal", 5, 3), 8)
        self.assertEqual(H.promoted_rank("Gang attacks leave more than 50 dead in central Nigeria", 5, 3), 7)

class Structured(unittest.TestCase):
    def test_usgs_pager(self):
        f = {"features": [{"id": "us1", "properties": {"type": "earthquake", "mag": 6.1, "place": "Turkey", "time": 0, "alert": "orange", "title": "M 6.1 - Turkey"},
                           "geometry": {"coordinates": [30, 38, 10]}},
                          {"id": "us2", "properties": {"type": "earthquake", "mag": 5.2, "place": "Iran", "time": 0, "alert": "red"},
                           "geometry": {"coordinates": [50, 30, 10]}},
                          {"id": "us3", "properties": {"type": "earthquake", "mag": 4.6, "place": "Chile", "time": 0},
                           "geometry": {"coordinates": [-70, -30, 10]}}]}
        out = {o["key"]: o for o in H._c_usgs({}, json.dumps(f).encode())}
        self.assertEqual(out["usgs:us1:orange"]["rank"], 7)
        self.assertEqual(out["usgs:us2:red"]["rank"], 8)
        self.assertEqual(out["usgs:us3"]["rank"], 3)
        self.assertEqual(out["usgs:us1:orange"]["grp"], "usgs:us1")

    def test_gdacs_orange(self):
        rss = (b'<rss xmlns:gdacs="http://www.gdacs.org"><channel>'
               b'<item><title>Orange earthquake alert in Peru</title><gdacs:alertlevel>Orange</gdacs:alertlevel><gdacs:eventtype>EQ</gdacs:eventtype><guid>EQ1</guid></item>'
               b'<item><title>Orange flood alert in Chad</title><gdacs:alertlevel>Orange</gdacs:alertlevel><gdacs:eventtype>FL</gdacs:eventtype><guid>FL1</guid></item>'
               b'<item><title>Red cyclone alert</title><gdacs:alertlevel>Red</gdacs:alertlevel><gdacs:eventtype>TC</gdacs:eventtype><guid>TC1</guid></item>'
               b'</channel></rss>')
        r = {o["key"]: o["rank"] for o in H._c_gdacs({}, rss)}
        self.assertEqual(r["gdacs:EQ1"], 7); self.assertEqual(r["gdacs:FL1"], 6); self.assertEqual(r["gdacs:TC1"], 8)

    def test_tsunami_category(self):
        def feed(cat):
            return ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:geo="http://www.w3.org/2003/01/geo/wgs84_pos#"><entry><title>CHIAPAS  MEXICO</title>'
                    '<updated>2026-11-30T13:45:59Z</updated><geo:lat>16.3</geo:lat><geo:long>-93.7</geo:long>'
                    '<summary type="xhtml">&lt;strong&gt;Category:&lt;/strong&gt; %s&lt;br/&gt;&lt;strong&gt;Preliminary Magnitude: &lt;/strong&gt;6.8(Mwp)</summary>'
                    '<id>urn:uuid:1</id></entry></feed>' % cat).encode()
        w = H._c_tsunami({"name": "PTWC"}, feed("Warning"))[0]
        self.assertEqual(w["rank"], 8); self.assertTrue(w["title"].startswith("Tsunami Warning: Chiapas Mexico")); self.assertEqual(w["lat"], 16.3)
        self.assertEqual(H._c_tsunami({}, feed("Advisory"))[0]["rank"], 6)
        self.assertEqual(H._c_tsunami({}, feed("Information"))[0]["rank"], 3)

    def test_swpc_scales(self):
        self.assertEqual(H.swpc_rank("ALERT: Geomagnetic K-index of 8\nNOAA Scale: G4 - Severe"), 7)
        self.assertEqual(H.swpc_rank("ALERT: Geomagnetic K-index of 9\nNOAA Scale: G5 - Extreme"), 9)
        self.assertEqual(H.swpc_rank("WATCH: Geomagnetic Storm Category G4 Predicted"), 5)
        self.assertEqual(H.swpc_rank("ALERT: Geomagnetic K-index of 5"), 4)

    def test_disease(self):
        self.assertEqual(H.disease_rank("WHO declares mpox a public health emergency of international concern"), 9)
        self.assertEqual(H.disease_rank("Marburg virus disease outbreak confirmed in Rwanda"), 6)
        self.assertIsNone(H.disease_rank("WHO launches new nutrition guidelines"))

    def test_bsky(self):
        b = (b'<rss version="2.0"><channel><item><link>https://bsky.app/profile/apnews.com/post/1</link>'
             b'<description>BREAKING: A powerful explosion rocked the port city of Bandar Abbas, killing at least 12 people. https://apne.ws/x</description>'
             b'<pubDate>01 Dec 2026 21:36 +0000</pubDate><guid>at://did/1</guid></item></channel></rss>')
        o = H._c_bsky({}, b)[0]
        self.assertEqual(o["title"], "A powerful explosion rocked the port city of Bandar Abbas, killing at least 12 people.")
        self.assertTrue(o["pub"])


class Gates(unittest.TestCase):
    def test_unrest_and_hate_crime_pass(self):
        for t in ["Riots erupt in Nairobi as protesters clash with police over tax hikes",
                  "Synagogue vandalized with swastikas in antisemitic incident, police say",
                  "Tens of thousands of protesters rally in Tbilisi as police fire tear gas"]:
            self.assertIsNone(H._reject(t, H._cat_for(t, ""), H._news_rank(t), ["example.com"], False), t)

    def test_fluff_still_rejected(self):
        self.assertIsNotNone(H._reject("Best holiday gift guide deals this Cyber Monday", "", 3, ["example.com"], False))


class MergePromotes(unittest.TestCase):
    def test_third_outlet_promotes_queued_story(self):
        fd, path = tempfile.mkstemp(suffix=".db"); os.close(fd)
        try:
            H.DB = path; H.ensure_db(); c = H._db()
            row = {"cluster_id": "h-x", "title": "Ballistic missile strike on Odesa port kills 31 people", "links": [{"source": "A", "url": "u1"}],
                   "families": ["a.com"], "rank": 5, "confidence": "Low"}
            c.execute("INSERT INTO hub_queue(cid, at, rank, row) VALUES (?,?,?,?)", ("h-x", 0, 5, json.dumps(row)))
            hit = {"cid": "h-x", "hosts": ["a.com"]}
            H._merge(c, hit, {"name": "B", "url": "u", "official": False}, {"title": "x", "link": "u2"}, "b.com")
            self.assertEqual(json.loads(c.execute("SELECT row FROM hub_queue").fetchone()[0])["rank"], 5)
            H._merge(c, hit, {"name": "C", "url": "u", "official": False}, {"title": "x", "link": "u3"}, "c.com")
            r = c.execute("SELECT rank, row FROM hub_queue").fetchone()
            self.assertEqual(r[0], 7); self.assertEqual(json.loads(r[1])["rank"], 7)
        finally:
            os.unlink(path)


class Catalog(unittest.TestCase):
    def test_new_sources_present(self):
        ids = {s["id"]: s for s in WS.S}
        for k in ("usgs_45", "jtwc", "ecdc_threats", "bsky_apnews", "anadolu", "ukrinform", "bnonews", "maritime_exec"):
            self.assertIn(k, ids)
        self.assertEqual(ids["tsunami"]["kind"], "tsunami"); self.assertEqual(ids["tsunami_ptwc"]["kind"], "tsunami")


if __name__ == "__main__":
    unittest.main()
