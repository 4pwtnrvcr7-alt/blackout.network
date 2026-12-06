import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import heat3, heat3_geo, map_pins, location_guard as LG


class GenericGlobal(unittest.TestCase):
    def test_earth_global_counts_as_no_location(self):
        for loc in ("Earth (global)", "Earth", "Global", "Worldwide", "the world"):
            self.assertTrue(heat3.GENERIC.match(loc), loc)
        self.assertFalse(heat3.GENERIC.match("Eastern Region, Uganda"))


class OceanBasin(unittest.TestCase):
    def test_bertrand_and_xavier_points(self):
        self.assertEqual(heat3_geo.ocean_basin(-4.93, 85.59), "South Indian Ocean")
        self.assertEqual(heat3_geo.ocean_basin(-10.7, 174.0), "South Pacific Ocean")
        self.assertEqual(heat3_geo.ocean_basin(36.0, -70.0), "North Atlantic Ocean")
        self.assertIsNone(heat3_geo.ocean_basin(None, None))

    def test_point_label_prefers_country_then_ocean_not_headline(self):
        title = "Green notification for tropical cyclone BERTRAND-27. Population affected by Category 1 (120 km/h) wind speeds or higher is 0"
        self.assertEqual(heat3_geo.point_label(-4.93, 85.59, "", title), "South Indian Ocean")
        self.assertEqual(heat3_geo.point_label(-4.93, 85.59, title, title), "South Indian Ocean")
        self.assertEqual(heat3_geo.point_label(-10.7, 174.0, "Solomon Islands", title), "Solomon Islands")


class MexicoHeadline(unittest.TestCase):
    TITLE = "'Raging fury': Francesca Albanese assaulted by 'US national' at Mexico airport"
    LOC = "Guadalajara, Jalisco, Mexico"

    def test_not_an_admin_conflict(self):
        self.assertFalse(map_pins._admin_conflict(self.TITLE, self.LOC, "MX"))
        self.assertFalse(LG.pin_contradicts_headline(self.TITLE, self.LOC, cc="MX", precision="city"))
        self.assertTrue(heat3.wire_honest(20.6774, -103.347, "city", self.LOC, self.TITLE))

    def test_mexico_city_and_state_still_match(self):
        # Bare "Mexico" is the country; specific forms still name the admin.
        self.assertFalse(map_pins._alt_is_country_name("Mexico City", "MX"))
        self.assertFalse(map_pins._alt_is_country_name("State of Mexico", "MX"))
        self.assertTrue(map_pins._alt_is_country_name("Mexico", "MX"))
        self.assertTrue(map_pins._alt_is_country_name("México", "MX"))
        codes = map_pins._title_admin_codes("Protests in Mexico City after the ruling", "MX")
        self.assertTrue(codes)


class HeatAllSourceCoords(unittest.TestCase):
    def test_open_water_cyclone_gets_ocean_place(self):
        import heat_all
        item = {"lat": -4.93, "lon": 85.59, "loc": "", "title": "Green notification for tropical cyclone BERTRAND-27", "id": "g"}
        base = heat_all._place_base(item, None)
        self.assertEqual(base["how"], "source coordinates")
        self.assertEqual(base["place"], "South Indian Ocean")


class RelabelExistingHeatRow(unittest.TestCase):
    def test_convert_rewrites_headline_place(self):
        import heat3
        title = "Green notification for tropical cyclone BERTRAND-27. Population affected by Category 1 (120 km/h) wind speeds or higher is 0"
        body = {"cols": ["id", "lat", "lon", "rank", "cat", "t", "title", "place", "prec", "src", "url", "cc", "tier"],
                "rows": [["c1", -4.93, 85.59, 3, "hazard", "2026-12-03T06:00:00Z", title, title, "point", "GDACS", "https://www.gdacs.org/", "", "exact"]],
                "coverage": {"total": 1}, "window_days": 7}
        out = heat3.convert(body)
        self.assertEqual(len(out["rows"]), 1)
        self.assertEqual(out["rows"][0][8], "South Indian Ocean")

    def test_place_base_rewrites_stored_geo_headline(self):
        import heat_all
        title = "Green notification for tropical cyclone BERTRAND-27. Population affected by Category 1 is 0"
        item = {"lat": -4.93, "lon": 85.59, "loc": "", "title": title, "id": "g"}
        g = {"located": 1, "lat": -4.93, "lon": 85.59, "precision": "point", "place": title, "country": "", "confidence": "high"}
        base = heat_all._place_base(item, g)
        self.assertEqual(base["place"], "South Indian Ocean")
