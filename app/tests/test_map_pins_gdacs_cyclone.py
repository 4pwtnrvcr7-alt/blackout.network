import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import map_pins


class GdacsOpenWaterCyclone(unittest.TestCase):
    """CD-109: a GDACS tropical cyclone carries source coordinates in open water and no country; it must stay on the map."""

    T = "Green notification for tropical cyclone BERTRAND-27. Population affected by Category 1 is 0"

    def test_cyclone_in_open_water_kept(self):
        pin = map_pins.resolve_pin(title=self.T, place="", precision="point", tier="exact", lat=-4.93, lon=85.59, cc="", how="geo")
        self.assertIsNotNone(pin)
        self.assertAlmostEqual(pin["lat"], -4.93)

    def test_plain_open_water_headline_still_dropped(self):
        pin = map_pins.resolve_pin(title="Markets rally as traders weigh rate cut", place="", precision="point", tier="exact", lat=-4.93, lon=85.59, cc="", how="geo")
        self.assertIsNone(pin)


if __name__ == "__main__":
    unittest.main()
