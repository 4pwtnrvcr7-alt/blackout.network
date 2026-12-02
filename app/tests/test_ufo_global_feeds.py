"""Global UFO / UAP feeds (Dec 2 2026, Matt t287u): catalog shape, topic gate, category retention, outlet homes."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_hub_sources as WS
import wire_hub as WH
import wire_relevance as WR
import hub_place as HP


class UfoCatalog(unittest.TestCase):
    def setUp(self):
        self.u = [s for s in WS.S if s["cat"] == "ufo/uap"]

    def test_count_and_shape(self):
        self.assertGreaterEqual(len(self.u), 25)       # was 1 (Liberation Times) before Dec 2 2026
        self.assertEqual(len({s["url"] for s in self.u}), len(self.u))
        for s in self.u:
            self.assertTrue(s["url"].startswith("https://"), s["id"])
            self.assertEqual(s["kind"], "rss")
            self.assertFalse(s["official"])
            self.assertIn(s["region"], {"na", "eu", "as", "af", "la", "me", "oc", "sea", "gl"})

    def test_regions_are_global(self):
        regs = {s["region"] for s in self.u}
        for r in ("na", "eu", "la", "oc"):
            self.assertIn(r, regs)

    def test_known_sources(self):
        ids = {s["id"] for s in self.u}
        for i in ("liberationtimes", "ufo_sightingsdaily", "ufo_mufon", "ufo_blackvault", "ufo_newsnation", "ufo_mx_ovnis", "ufo_br_revistaufo"):
            self.assertIn(i, ids)

    def test_mixed_feeds_are_gated(self):
        by = {s["id"]: s for s in self.u}
        self.assertEqual(by["ufo_sightingsdaily"].get("pure"), 2)
        self.assertNotEqual(by["ufo_space_uap"].get("pure"), 2)
        self.assertNotEqual(by["ufo_blackvault"].get("pure"), 2)

    def test_no_depth_duplicates(self):
        import wire_depth
        urls = [s["url"] for s in wire_depth.catalog()]
        self.assertEqual(len(urls), len(set(urls)))


class UfoTopicGate(unittest.TestCase):
    def test_uap_rx(self):
        for t in ("Orange lights over Bottineau County UAP sighting", "Pentagon UFO files released", "Avistamiento OVNI en Monterrey",
                  "Unidentified aerial phenomena report", "Flying saucer seen over Tully"):
            self.assertTrue(WR.UAP_RX.search(t), t)
        for t in ("Illegal aliens arrested at border", "United Australia Party UAP candidate wins seat", "Mysterious lights in sky",
                  "Alien Covenant review"):
            self.assertFalse(WR.UAP_RX.search(t), t)

    def test_beat_bypasses_threat_word_rule(self):
        self.assertIsNone(WR.offtopic("Strange lights seen over Phoenix", "ufo/uap", 3, ["example.com"]))
        self.assertEqual(WR.offtopic("Strange lights seen over Phoenix", "", 3, ["example.com"]), "no threat in headline")

    def test_category_kept(self):
        self.assertEqual(WH._cat_for("UFO sighting after storm and drone report", "ufo/uap"), "ufo/uap")
        self.assertEqual(WH._cat_for("Pentagon releases new UFO files", ""), "ufo/uap")      # general-news feeds
        self.assertNotEqual(WH._cat_for("Earthquake hits Peru", ""), "ufo/uap")

    def test_reject_passes_dedicated_ufo(self):
        self.assertIsNone(WH._reject("Metallic UFO Changes Into Orb Over Lancaster, Pennsylvania", "ufo/uap", 3, ["ufosightingsdaily.com"], False, "UFO Sightings Daily"))


class UfoHomes(unittest.TestCase):
    def test_homes(self):
        self.assertEqual(HP.source_home("Ovnis.com.mx")["cc"], "MX")
        self.assertEqual(HP.source_home("Metro UFOs")["cc"], "GB")
        self.assertEqual(HP.source_home("NewsNation UFOs")["cc"], "US")

    def test_city_from_title(self):
        g = HP.locate("Metallic UFO Changes Into Orb Over Lancaster, Pennsylvania, Nov 18, 2026, UAP Sighting News.", "", "", "UFO Sightings Daily")
        self.assertEqual(g["label"], "Lancaster, PA, USA")


if __name__ == "__main__":
    unittest.main()
