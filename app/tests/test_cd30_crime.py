"""CD-30 (Dec 2 2026, Matt pt239u): crime coverage - gate words, police dispatch adapters, per-source cap, new feed catalog."""
import json, os, sys, unittest, collections
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_hub as H, wire_hub_sources as WS, wire_relevance as WR, hub_place as HP


def gate(title):
    cat = H._cat_for(title, "")
    return H._reject(title, cat, H._news_rank(title), ["example.com"], False, ""), cat


class Gate(unittest.TestCase):
    def test_crime_headlines_pass_as_crime(self):
        for t in ["Homicide at 400 N Ervay Street in Dallas tonight", "UK man jailed for online blackmail of vulnerable girls around the world",
                  "Police suspect criminals robbed fans at Manchester gig", "Balacera en Culiacán deja tres muertos y dos heridos",
                  "Messerangriff in Berlin: Mann schwer verletzt festgenommen", "2 sought in string of armed robberies in South Shore, Kenwood"]:
            why, cat = gate(t)
            self.assertIsNone(why, t)
            self.assertEqual(cat, "crime", t)

    def test_soft_news_still_rejected(self):
        for t in ["B.C. government formally orders its workers to return to the office", "City of Surrey offers some free recreation services for seniors",
                  "Real-Time Crime Center Dashboard Now Live"]:
            self.assertIsNotNone(gate(t)[0], t)

    def test_relevance_threat_words(self):
        self.assertIsNone(WR.offtopic("Homicide at 13400 block Esperanza Road", "crime", 3, ["dpdbeat.com"]))
        self.assertIsNone(WR.offtopic("Robbery suspect arrested after chase", "crime", 3, ["x.org"]))


class Dispatch(unittest.TestCase):
    def test_dst(self):
        self.assertEqual(H._us_local_ts("2026-12-01T21:40:26.000", -8), H._us_local_ts("2026-12-02T00:40:26", -5))     # PST = EST - 3 h
        self.assertEqual(H._us_local_ts("2026-07-01T12:00:00", -8) - H._us_local_ts("2026-07-01T12:00:00", -5), 3 * 3600)
        self.assertIsNone(H._us_local_ts("garbage", -6))

    def test_sfpd_keeps_serious_skips_sensitive(self):
        rows = [{"cad_number": "1", "agency": "Police", "call_type_final_desc": "PERSON W/GUN", "received_datetime": "2026-12-01T21:40:26.000",
                 "analysis_neighborhood": "Tenderloin", "intersection_point": {"type": "Point", "coordinates": [-122.41123, 37.78512]}},
                {"cad_number": "2", "agency": "Police", "call_type_final_desc": "TRAFFIC STOP", "received_datetime": "2026-12-01T21:40:26.000"},
                {"cad_number": "3", "agency": "Police", "call_type_final_desc": "SHOOTING", "received_datetime": "2026-12-01T21:40:26.000", "sensitive_call": True}]
        out = H._c_sfpd({}, json.dumps(rows).encode())
        self.assertEqual(len(out), 1)
        self.assertIn("Person with a gun", out[0]["title"]); self.assertIn("Tenderloin", out[0]["loc"])
        self.assertEqual((out[0]["lat"], out[0]["lon"]), (37.785, -122.411))
        self.assertIn("not a confirmed crime", out[0]["summary"])

    def test_dallas(self):
        rows = [{"incident_number": "26-1", "nature_of_call": "6G - Random Gun Fire", "date": "2026-12-02T00:00:00.000", "time": "00:10:00",
                 "block": "2700", "location": "E Illinois Ave", "division": "South Central", "status": "At Scene"},
                {"incident_number": "26-2", "nature_of_call": "13 - Prowler", "date": "2026-12-02T00:00:00.000", "time": "00:10:00"}]
        out = H._c_dallaspd({}, json.dumps(rows).encode())
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0]["title"].startswith("Dallas Police dispatch: Random gunfire reported near 2700 E Illinois Ave"))
        self.assertEqual(out[0]["loc"], "Dallas, TX")


class Catalog(unittest.TestCase):
    def test_cd30_feeds(self):
        c = [s for s in WS.S if s["id"].startswith("cd30_")]
        self.assertGreaterEqual(len(c), 100)
        reg = collections.Counter(s["region"] for s in c)
        self.assertGreaterEqual(reg["eu"], 20); self.assertGreaterEqual(reg["la"], 5); self.assertGreaterEqual(reg["na"], 60)
        for s in c:
            self.assertIn(s["kind"], H._KIND)
            self.assertTrue(s["url"].startswith("https://"))
            self.assertNotRegex(s["url"], r"google\.|bing\.com|youtube|t\.me|telegram|x\.com|twitter\.com")
            if s["kind"] == "rss": self.assertTrue(HP.source_home(s["name"]), s["name"])     # every new outlet has a home for the map

    def test_src_cap_default(self):
        self.assertEqual(H.SRC_CAP, int(os.environ.get("BN_HUB_SRC_CAP", "8") or 0))


if __name__ == "__main__":
    unittest.main()
