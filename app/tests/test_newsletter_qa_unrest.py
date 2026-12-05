import unittest, newsletter_qa as q


class UnrestNotDangling(unittest.TestCase):
    def test_est_nouns_are_not_cut_superlatives(self):
        for t in ("GeoNet: White Island volcanic alert level 2 - Moderate to heightened volcanic unrest",
                  "Storms hit the Northwest", "Mass arrest at the Capitol", "Protests grow across the Midwest"):
            self.assertIsNone(q._dangling(t), t)

    def test_real_superlatives_still_flagged(self):
        for t in ("Fire hits the busiest", "Quake is the largest", "The lowest", "The fastest", "The nearest"):
            self.assertIsNotNone(q._dangling(t), t)


if __name__ == "__main__":
    unittest.main()
