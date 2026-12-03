"""Dec 2 2026: Alaska's Aleutian / Rat Islands must never be labelled Japan (antimeridian region bug).
Run: cd app && python3 -m unittest tests.test_nl_place -v"""
import unittest, nl_place as P

class Place(unittest.TestCase):
    def test_jma_aleutians_japan(self):
        self.assertEqual(P.fix_place("Aleutian Islands, Japan", 51.6, 177.0, "JMA: M7.5 earthquake - Aleutian Islands"), "Aleutian Islands, Alaska")
    def test_rat_islands_text(self):
        r = P.fix_place("Rat Islands, Aleutian Islands, United States [Sea: United States]", 51.92, 177.13)
        self.assertEqual(r, "Rat Islands, Alaska"); self.assertNotIn("Japan", r)
    def test_rat_islands_japan_label(self):
        self.assertEqual(P.fix_place("Rat Islands, Japan", 51.8, 176.9), "Rat Islands, Alaska")
    def test_coords_only_eastern_hemisphere(self):
        for lat, lon in ((51.6, 177.0), (52.2, 177.3), (51.9, 179.9), (52.0, -178.5), (53.0, -168.0)):
            self.assertEqual(P.fix_place("Japan", lat, lon), "Aleutian Islands, Alaska", (lat, lon))
            self.assertEqual(P.fix_place("", lat, lon), "Aleutian Islands, Alaska")
    def test_headline_text_only(self):
        self.assertIn("Alaska", P.fix_place("Japan", None, None, "magnitude 7.5 quake near Alaska's Rat Islands in the western Aleutians"))
    def test_already_alaska_unchanged(self):
        self.assertEqual(P.fix_place("Adak, Alaska", 51.8, -176.6), "Adak, Alaska")
    def test_real_japan_and_kamchatka_untouched(self):
        self.assertEqual(P.fix_place("Hokkaido, Japan", 43.0, 143.0), "Hokkaido, Japan")
        self.assertEqual(P.fix_place("Tokyo, Japan", 35.7, 139.7), "Tokyo, Japan")
        self.assertEqual(P.fix_place("Near E coast of Kamchatka, Russia", 52.5, 160.0), "Near E coast of Kamchatka, Russia")
        self.assertEqual(P.fix_place("Kuril Islands, Russia", 50.0, 156.0, "Kuril Islands"), "Kuril Islands, Russia")
        self.assertEqual(P.fix_place("Chiapas, Mexico", 16.5, -93.5), "Chiapas, Mexico")
    def test_kamchatka_coords_with_russia_untouched(self):
        self.assertEqual(P.fix_place("Komandorski Islands, Russia", 54.5, 168.0, "Komandor"), "Komandorski Islands, Russia")

if __name__ == "__main__": unittest.main()
