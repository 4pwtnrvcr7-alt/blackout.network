"""Hard hashtag guard (Matt t119u-t121u): 5 tags min, no sentence mashups, allowlisted compounds only."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import x_tag_guard as XG
import hub_place as HP
import x_share

class Guard(unittest.TestCase):
    def test_ok_single_and_acronyms(self):
        for t in ("Cybersecurity", "CISA", "Hackers", "Rejetto", "Exploit", "USA", "FBI", "DC", "HFS", "NASA", "NATO", "UFO", "UAP"):
            self.assertTrue(XG.ok_tag(t), t)

    def test_allowlisted_compounds(self):
        for t in ("BreakingNews", "PowerOutage", "NewYork", "LosAngeles", "WhiteHouse", "SpaceWeather",
                  "CyberAttack", "DataBreach", "NewZealand", "MiddleEast",
                  "NorthCarolina", "WestVirginia", "WashingtonDC", "BritishColumbia", "ElPasoCounty", "MonumentRidge"):
            self.assertTrue(XG.ok_tag(t), t)
            self.assertEqual(XG.explode(t), [t])

    def test_rejects_awkward_and_sentence_mashups(self):
        for t in ("CriminalCharges", "ChristmasTree", "TrafficAlert", "PublicTransit", "RoadSafety",
                  "CheckPoint", "LocalNews", "HealthAlert", "MelaniaTrump",
                  "HackersExploitRejetto", "HackersExploitRejettoHFSToTarget", "TrueCrime", "Clickbait", "Podcast"):
            self.assertFalse(XG.ok_tag(t), t)

    def test_explode_splits_unlisted_compounds_and_phrases(self):
        self.assertEqual(XG.explode("Melania Trump"), ["Melania", "Trump"])
        self.assertEqual(XG.explode("MelaniaTrump"), ["Melania", "Trump"])
        self.assertEqual(XG.explode("Christmas tree"), ["Christmas", "Tree"])
        self.assertEqual(XG.explode("Power Outage"), ["PowerOutage"])
        self.assertEqual(XG.explode("Los Angeles"), ["LosAngeles"])
        self.assertEqual(XG.explode("Hackers Exploit Rejetto"), ["Hackers", "Exploit", "Rejetto"])

    def test_pad_five(self):
        self.assertEqual(len(XG.pad_five(["CISA", "Hackers"])), 5)
        self.assertTrue(all(XG.ok_tag(t) for t in XG.pad_five(["CISA"])))

    def test_never_exceeds_18(self):
        self.assertFalse(XG.ok_tag("A" * 19))
        self.assertIsNone(XG.normalize_one("Supercalifragilistic"))

class HubAndShare(unittest.TestCase):
    def _legal5(self, tags, label, hashed=False):
        raw = [t.lstrip("#") for t in tags]
        self.assertGreaterEqual(len(raw), 5, (label, tags))
        self.assertEqual(len(raw), 5, (label, tags))
        for t in raw:
            self.assertTrue(XG.ok_tag(t), (label, t, tags))
            self.assertLess(len(XG.camel_words(t)), 3, t)
            if len(XG.camel_words(t)) == 2:
                self.assertTrue(XG.allowed_compound(t), t)

    def test_hub_and_mac_paths_are_five_and_legal(self):
        rejetto = "Hackers Exploit Rejetto HFS to Target Check Point Servers as CISA Flags Two Flaws"
        hub = HP.hashtags(rejetto, "", "cyber", "")
        self._legal5(hub, "hub")
        self.assertIn("CISA", hub)
        self.assertNotIn("CheckPoint", hub)
        item = {"cluster_id": "224429cbb8286a14", "title": rejetto, "headline": rejetto,
                "location": "", "category": "cyber", "brief": "", "rank": 4, "watchlist": 0, "hidden": 0}
        mac = x_share.hashtags(item)
        self._legal5(mac, "mac", hashed=True)
        self.assertTrue(any(t.lstrip("#") == "CISA" for t in mac), mac)
        self.assertFalse(any(t.lstrip("#") == "CheckPoint" for t in mac), mac)
        href, _h, tags = x_share.compose_intent(item)
        self._legal5(tags, "intent", hashed=True)
        self.assertIn("hashtags=", href)

    def test_melania_splits_name_keeps_poweroutage(self):
        H = "Melania Trump wows with a hologram Christmas tree, before power cuts out"
        tg = HP.hashtags(H, "", "infra", "Washington, DC, USA")
        self._legal5(tg, "melania")
        self.assertIn("Melania", tg)
        self.assertIn("Trump", tg)
        self.assertIn("PowerOutage", tg)
        self.assertNotIn("MelaniaTrump", tg)
        self.assertNotIn("ChristmasTree", tg)


if __name__ == "__main__":
    unittest.main()


class LatestAndZoneSlugs(unittest.TestCase):
    """Matt pt314u: never #latest / #Latest; never smashed multi-word zone slugs like #WesternUSArcticOffshore."""
    def test_latest_is_banned_in_every_capitalization(self):
        for t in ("latest", "Latest", "LATEST", "#latest", "#Latest", "#LATEST"):
            self.assertFalse(XG.ok_tag(t), t)
            self.assertIsNone(XG.normalize_one(t))
            self.assertEqual(XG.explode(t), [])

    def test_zone_slugs_and_agency_mashups_are_rejected(self):
        for t in ("WesternUSArcticOffshore", "NationalWeatherService", "CoastalUnitedStates",
                  "OffWestCoastOfSumatra", "HeavyFreezingSprayWarning"):
            self.assertFalse(XG.ok_tag(t), t)
            self.assertLessEqual(len(t) > 18 or len(XG.camel_words(t)) >= 3, True)

    def test_crisp_replacements_are_legal(self):
        for t in ("Alaska", "Fairbanks", "Arctic", "SevereWeather", "WeatherAlert", "EarthquakeAlert",
                  "UFO", "UAP", "Aliens", "Disclosure", "Sightings"):
            self.assertTrue(XG.ok_tag(t), t)

    def test_lowercase_filler_is_not_legal_even_if_not_banned_by_name(self):
        self.assertFalse(XG.ok_tag("trending"))          # must be CamelCase / proper capitalization
        self.assertTrue(XG.ok_tag("Trending"))
