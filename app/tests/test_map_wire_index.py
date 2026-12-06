"""CD-109 (Matt t642u): every located /wire story is on the map within one cycle. Run: cd app && python3 -m unittest tests.test_map_wire_index -v"""
import os, sys, time, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import heat3

def iso(sec_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - sec_ago))

def item(i, h, loc, sec_ago, lat=None, lon=None, s=""):
    t = iso(sec_ago)
    return {"id": i, "t": t, "fs": t, "h": h, "s": s, "k": "crime", "g": "na", "r": 3, "loc": loc, "src": ["X"], "l": [], "lat": lat, "lon": lon}

class FakeWire:
    """wire_timeline.page() over a fixed list, newest first, 250 per page, cursor 't|id'."""
    def __init__(self, items): self.items = sorted(items, key=lambda x: (x["t"], x["id"]), reverse=True); self.calls = 0
    def page(self, before, after, limit, *a):
        self.calls += 1
        xs = self.items
        if before:
            bt, bi = before.split("|", 1)
            xs = [x for x in xs if (x["t"], x["id"]) < (bt, bi)]
        out = xs[:limit]
        nxt = (out[-1]["t"] + "|" + out[-1]["id"]) if out else None
        return {"items": out, "next": nxt, "end": len(xs) <= limit}

def reset():
    heat3._WX.update({"rows": {}, "top": "", "cursor": None, "full": False, "pass_ids": set(), "pass_t": 0.0, "t": 0.0, "ver": 0, "pages": 0,
                      "err": None, "ms": 0, "started": True, "missing": {}, "alert": None, "checks": 0})
    heat3._SERVED.clear(); heat3._MIX.clear(); heat3._WXS.clear(); heat3._WXR.update(ver=-1, rows=[])

CITIES = ["Phoenix, AZ, USA", "Houston, TX, USA", "Tulsa, OK, USA", "Denver, CO, USA", "Miami, FL, USA"]

class Index(unittest.TestCase):
    def setUp(self): reset()
    def tearDown(self): reset()

    def test_no_1000_item_cap(self):
        # 1,800 located stories in the last 24 h (Dec 5 live had 1,768): every one is indexed, including those past the 1,000th
        items = [item("w%04d" % n, "Crash closes highway in %s" % CITIES[n % 5].split(",")[0], CITIES[n % 5], 40 * n) for n in range(1800)]
        fw = FakeWire(items)
        with mock.patch.object(heat3, "_wt", return_value=fw):
            for _ in range(10):
                heat3.wire_index_step()
                if heat3._WX["full"]: break
        self.assertTrue(heat3._WX["full"])
        self.assertEqual(len(heat3._WX["rows"]), 1800)
        self.assertIn("w1799", heat3._WX["rows"])

    def test_head_reread_picks_up_new_story_in_one_step(self):
        items = [item("a%d" % n, "Fire in Phoenix destroys home", "Phoenix, AZ, USA", 60 * (n + 1)) for n in range(300)]
        fw = FakeWire(items)
        with mock.patch.object(heat3, "_wt", return_value=fw):
            while not heat3._WX["full"]: heat3.wire_index_step()
            fw.items.insert(0, item("new1", "Shooting in Houston leaves 2 hurt", "Houston, TX, USA", 0))
            heat3.wire_released(["new1"])
            heat3.wire_index_step()
        self.assertIn("new1", heat3._WX["rows"])

    def test_locationless_never_indexed_and_window_aging(self):
        items = [item("n1", "NSA calls for encryption update", "Not listed", 10), item("n2", "Worldwide outage hits apps", "Global", 20),
                 item("old", "Fire in Phoenix destroys home", "Phoenix, AZ, USA", 9 * 86400), item("ok", "Fire in Phoenix destroys home", "Phoenix, AZ, USA", 30)]
        with mock.patch.object(heat3, "_wt", return_value=FakeWire(items)):
            while not heat3._WX["full"]: heat3.wire_index_step()
        self.assertEqual(set(heat3._WX["rows"]), {"ok"})

    def test_full_pass_drops_rows_wire_no_longer_shows(self):
        items = [item("k%d" % n, "Fire in Phoenix destroys home", "Phoenix, AZ, USA", 60 * (n + 1)) for n in range(10)]
        fw = FakeWire(items)
        with mock.patch.object(heat3, "_wt", return_value=fw):
            while not heat3._WX["full"]: heat3.wire_index_step()
            fw.items = [x for x in fw.items if x["id"] != "k5"]
            heat3._WX["pass_t"] = time.time() - heat3.WX_FULL_EVERY_S - 5
            for _ in range(5):
                heat3.wire_index_step()
                if heat3._WX["full"]: break
        self.assertNotIn("k5", heat3._WX["rows"]); self.assertEqual(len(heat3._WX["rows"]), 9)

    def test_empty_wire_at_boot_is_not_full(self):
        with mock.patch.object(heat3, "_wt", return_value=FakeWire([])):
            heat3.wire_index_step()
        self.assertFalse(heat3._WX["full"])

    def test_merge_index_adds_missing_rows_in_window(self):
        with mock.patch.object(heat3, "_wt", return_value=FakeWire([item("m1", "Fire in Phoenix destroys home", "Phoenix, AZ, USA", 30),
                                                                    item("m2", "Crash in Tulsa kills one", "Tulsa, OK, USA", 3 * 86400)])):
            while not heat3._WX["full"]: heat3.wire_index_step()
        base = [["b1", 1, 1, 3, "crime", "na", iso(10), "x", "Phoenix, AZ, USA", "", "", "city", iso(10), ""]]
        r24 = heat3._merge_index(base, "24h"); r7 = heat3._merge_index(base, "7d")
        self.assertEqual({r[0] for r in r24}, {"b1", "m1"}); self.assertEqual({r[0] for r in r7}, {"b1", "m1", "m2"})

class Places(unittest.TestCase):
    def row(self, it):
        return heat3._wire_row(it, set(), "2000")

    def test_title_place_for_unlabeled_story(self):
        r = self.row(item("t1", "Two killed in shooting in Tulsa, Oklahoma", "Not listed", 10))
        self.assertIsNotNone(r); self.assertEqual(r[8], "Tulsa, OK, USA")

    def test_no_false_place_from_plain_words(self):
        for h in ("NSA calls for encryption update", "Markets slide as investors weigh rate path", "Worldwide outage hits apps"):
            self.assertIsNone(self.row(item("f", h, "", 10)), h)

    def test_multi_state_nws_label_placed_at_first_state(self):
        r = self.row(item("nws", "Flood Watch for 22 counties in Eastern and Northwest Arkansas and Missouri, USA, MO through Dec 6",
                          "22 counties in Eastern and Northwest Arkansas and Missouri, USA", 10))
        self.assertIsNotNone(r); self.assertEqual(r[8], "Arkansas, USA"); self.assertEqual(r[11], "state")

    def test_marine_zone_codes(self):
        r = self.row(item("gale", "Gale Watch for Waters from Sandy Hook NJ to Manasquan Inlet NJ from 20 to 40 NM, USA through Dec 6",
                          "Waters from Sandy Hook NJ to Manasquan Inlet NJ from 20 to 40 NM, USA", 10))
        self.assertIsNotNone(r); self.assertEqual(r[8], "New Jersey, USA")

    def test_marine_zone_without_usa_suffix(self):
        r = self.row(item("gale2", "Gale Watch for Waters from Moriches Inlet NY to Montauk Point NY from 20 to 60 NM, Waters from Montauk",
                          "Waters from Moriches Inlet NY to Montauk Point NY from 20 to 60 NM", 10))
        self.assertIsNotNone(r); self.assertEqual(r[8], "New York, USA")

    def test_admin_region_labels(self):
        for loc, h in (("Oyo State, Nigeria", "Gunmen kill three farmers in Oyo State"), ("Tuscany, Italy", "Floods force evacuations across Tuscany"),
                       ("Ituri, DR Congo", "Militia attack kills 12 in Ituri province")):
            r = self.row(item("ad", h, loc, 10))
            self.assertIsNotNone(r, loc); self.assertEqual(r[11], "state")
        self.assertIsNone(heat3.admin_of_label("Oyo State, Ghana"))        # admin and country disagree: no pin
        self.assertIsNone(heat3.admin_of_label("Eastern Region"))            # no country: still too weak to pin
        sav = heat3.admin_of_label("Savannah, Ghana")                      # Ghana's Savannah Region, not Savannah, GA
        self.assertIsNotNone(sav); self.assertEqual(sav[2], "state")
        self.assertTrue(4.0 <= sav[0] <= 11.0 and -4.0 <= sav[1] <= 1.5)
        east = heat3.admin_of_label("Eastern Region, Uganda")
        self.assertIsNotNone(east); self.assertEqual(east[2], "state")
        self.assertTrue(-2.0 <= east[0] <= 5.0 and 32.0 <= east[1] <= 36.0)

    def test_washington_state_label(self):
        r = self.row(item("wa", "Crash cleared after blocking all lanes of US 395 SB near North Dragoon Drive", "Washington State, USA", 10))
        self.assertIsNotNone(r); self.assertEqual(r[8], "Washington, USA")


    def test_global_earth_label_is_no_location(self):
        for loc in ("Earth (global)", "Global", "Earth", "Worldwide"):
            self.assertIsNone(self.row(item("sp", "Space Weather Message Code: WARK04", loc, 10)), loc)
            self.assertTrue(heat3.GENERIC.match(loc), loc)

    def test_mexico_airport_us_national_keeps_guadalajara(self):
        r = self.row(item("mx", "'Raging fury': Francesca Albanese assaulted by 'US national' at Mexico airport",
                          "Guadalajara, Jalisco, Mexico", 10, lat=20.6774, lon=-103.347))
        self.assertIsNotNone(r)
        self.assertAlmostEqual(r[1], 20.6774, places=3)
        self.assertIn("Guadalajara", r[8])

    def test_gdacs_open_water_cyclone_uses_ocean_label(self):
        title = "Green notification for tropical cyclone BERTRAND-27. Population affected by Category 1 (120 km/h) wind speeds or higher is 0"
        r = self.row(item("tc", title, "", 10, lat=-4.93, lon=85.59))
        self.assertIsNotNone(r)
        self.assertAlmostEqual(r[1], -4.93, places=2)
        self.assertEqual(r[8], "South Indian Ocean")
        r2 = self.row(item("tc2", title, title, 10, lat=-4.93, lon=85.59))
        self.assertIsNotNone(r2)
        self.assertEqual(r2[8], "South Indian Ocean")
        r3 = self.row(item("tc3", "Green notification for tropical cyclone XAVIER-26", "Solomon Islands", 10, lat=-10.7, lon=174.0))
        self.assertIsNotNone(r3)
        self.assertEqual(r3[8], "Solomon Islands")

class SyncAlert(unittest.TestCase):
    def setUp(self): reset()
    def tearDown(self): reset()

    def test_alert_after_grace_only(self):
        heat3._WX["rows"] = {"s1": ["s1", 33.4, -112.0, 3, "crime", "na", iso(30), "Fire in Phoenix", "Phoenix, AZ, USA", "", "", "city", iso(30), ""]}
        heat3._WX["full"] = True
        heat3._note_served("24h", [])
        now = time.time()
        self.assertIsNone(heat3.sync_check(now))                       # first sighting: inside the grace period
        a = heat3.sync_check(now + heat3.SYNC_GRACE_S + 1)
        self.assertEqual(a["n"], 1); self.assertEqual(a["ids"], ["s1"])
        heat3._note_served("24h", [heat3._WX["rows"]["s1"]])
        self.assertIsNone(heat3.sync_check(time.time()))

if __name__ == "__main__":
    unittest.main()
