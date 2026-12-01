"""Sports 'drought' (Open drought, title drought) is not Weather & fire (Matt t109u)."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_timeline as WT
import wire_hub as WH

class SportsDrought(unittest.TestCase):
    def test_open_drought_is_not_weather(self):
        for t in ("Scheffler ends Open drought with a two-shot victory",
                  "Lakers look to end title drought in the NBA playoffs",
                  "Arsenal's Premier League title drought continues",
                  "Winless drought stretches to 10 games for the club"):
            self.assertNotEqual(WT.cat_key("", t, False), "weather", t)
            self.assertNotEqual(WH._cat_title(t), "natural disaster", t)
            self.assertTrue(WH._sports_drought(t), t)

    def test_real_drought_stays_weather(self):
        t = "California drought drains reservoirs as farmers face water shortage"
        self.assertEqual(WT.cat_key("natural disaster", t, False), "weather")
        self.assertFalse(WH._sports_drought(t))
        self.assertEqual(WH._cat_title(t), "natural disaster")


if __name__ == "__main__":
    unittest.main()
