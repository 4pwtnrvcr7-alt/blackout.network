import os, sys, json, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import netcables as C, netmap
from datetime import datetime, timezone, timedelta

def at(h): return (datetime.now(timezone.utc) - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
def nw(cable, ok=True): return dict(cable=cable, conflict={z["id"]: [] for z in C.ZONES}, ok=ok)

class Cables(unittest.TestCase):
    def test_geometry_is_licensed_and_light(self):
        import gzip
        p = os.path.join(os.path.dirname(C.__file__), "netmap_static", "cables.json")
        raw = open(p, "rb").read()
        self.assertLess(len(gzip.compress(raw, 9)), 450_000)
        d = json.loads(raw); self.assertIn("OpenStreetMap", d["credit"]); self.assertIn("NOAA", d["credit"]); self.assertIn("Wikidata", d["credit"])
        self.assertNotIn("telegeography", raw.decode().lower())   # CC BY-NC-SA: not used
        lines = [f for f in d["features"] if f["geometry"]["type"] == "LineString"]
        self.assertGreater(len(lines), 1000)
        self.assertGreater(d.get("systems") or 0, 200)
        named = [f for f in lines if f["properties"].get("n")]
        self.assertTrue(all(f["properties"].get("im") for f in named))
        self.assertTrue(any(len(f["geometry"]["coordinates"]) > 3 for f in named))  # curved, not two-point stubs only
        self.assertEqual(netmap.handle_get("/api/netmap/cables.json")[0], 200)

    def test_quiet_news_all_working_and_no_zone_payload(self):
        r = C.status(nw([]), dict(countries=[]))
        self.assertEqual(r["cables"], {})
        self.assertNotIn("zones", r)
        self.assertNotIn("model", r)
        self.assertIn("no fault reports", r["basis"].lower())
        self.assertGreater(r["counts"]["working"], 200)
        self.assertEqual(r["counts"]["out"], 0)
        self.assertEqual(r["counts"]["degraded"], 0)
        self.assertEqual(r["counts"]["working"] + r["counts"]["out"] + r["counts"]["degraded"], r["counts"]["unique"])

    def test_named_cut_is_red_and_alias_matches(self):
        r = C.status(nw([dict(t="SEA-ME-WE 3 subsea cable cut disrupts internet in Asia", src="X", url="https://e.com/a", at=at(3))]))
        c = r["cables"]["SEA-ME-WE 3"]
        self.assertEqual(c["lv"], 2); self.assertEqual(c["status"], "Out of service")
        self.assertEqual(c["src"], "X"); self.assertTrue(c["url"].startswith("https://"))
        # SMW3 alias, and a fault (not a cut) is yellow
        r = C.status(nw([dict(t="SMW3 submarine cable fault under investigation, repair underway", src="Y", url="https://e.com/b", at=at(2))]))
        c = r["cables"]["SEA-ME-WE 3"]
        self.assertEqual(c["lv"], 1); self.assertEqual(c["status"], "Service interruption")

    def test_zone_damage_without_a_name_is_jeopardy_only_in_that_zone(self):
        r = C.status(nw([dict(t="Red Sea subsea cable cut disrupts internet in Asia", src="X", url="https://e.com/a", at=at(3))]))
        self.assertEqual(r["cables"].get("Saudi Arabia-Sudan-1 (SAS-1)", {}).get("lv"), 1)
        self.assertEqual(r["cables"]["Saudi Arabia-Sudan-1 (SAS-1)"]["status"], "In jeopardy")
        # Other routes that cross the Red Sea are also in jeopardy; Baltic cables stay working
        for nm in ("FLAG Europe-Asia", "Saudi Arabia-Sudan-1 (SAS-1)"):
            self.assertEqual(r["cables"].get(nm, {}).get("lv"), 1, nm)
        self.assertNotIn("C-Lion 1", r["cables"])
        self.assertGreaterEqual(r["counts"]["degraded"], 2)
        self.assertEqual(r["counts"]["out"], 0)
        # stale news does not colour
        old = C.status(nw([dict(t="Red Sea subsea cable cut disrupts internet in Asia", src="X", url="https://e.com/a", at=at(24 * 20))]))
        self.assertEqual(old["cables"], {})
        # power cables are ignored
        power = C.status(nw([dict(t="Baltic power cable damaged near Gotland", src="X", url="https://e.com/a", at=at(3))]))
        self.assertEqual(power["cables"], {})

    def test_funding_story_is_not_jeopardy(self):
        r = C.status(nw([dict(t="EU Funds Baltic Subsea Cable Repair Capacity", src="SubTel Forum", url="https://subtelforum.com/eu-funds-baltic-subsea-cable-repair-capacity/", at=at(3))]))
        self.assertEqual(r["cables"], {})
        self.assertEqual(r["counts"]["degraded"], 0)

    def test_page_has_no_chokepoint_notes(self):
        html = netmap.page()
        self.assertNotIn("Chokepoint risk", html)
        self.assertNotIn("chokepoints", html.lower())
        js = open(os.path.join(os.path.dirname(C.__file__), "netmap_static", "net.js")).read()
        self.assertNotIn("seaz-fill", js)
        self.assertNotIn("Chokepoint risk", js)


    def test_routes_are_marine_only_no_approx_chords(self):
        p = os.path.join(os.path.dirname(C.__file__), "netmap_static", "cables.json")
        d = json.load(open(p))
        lines = [f for f in d["features"] if f["geometry"]["type"] == "LineString"]
        self.assertTrue(all((f["properties"].get("s") or "osm") in ("osm", "noaa") for f in lines))
        self.assertFalse(any(f["properties"].get("s") == "approx" for f in lines))
        self.assertNotIn("approximate routes", (d.get("credit") or "").lower())
        self.assertIn("not straight landing-to-landing", (d.get("note") or "").lower())
        # AAE-1 keeps the OSM Hong Kong approach (the only mapped marine stub for that system)
        aae = [f for f in lines if f["properties"].get("n") == "AAE-1"]
        self.assertTrue(aae)
        self.assertTrue(all(f["properties"].get("s") == "osm" for f in aae))
        # Mapped Red Sea systems used for zone-jeopardy colouring
        names = {f["properties"].get("n") for f in lines}
        self.assertIn("Saudi Arabia-Sudan-1 (SAS-1)", names)
        self.assertIn("FLAG Europe-Asia", names)

    def test_named_flag_fault_is_yellow_and_cut_is_red(self):
        r = C.status(nw([dict(t="FLAG Europe-Asia subsea cable fault threatened internet connectivity", src="X", url="https://e.com/flag", at=at(3))]))
        c = r["cables"]["FLAG Europe-Asia"]
        self.assertEqual(c["lv"], 1)
        self.assertEqual(c["status"], "Service interruption")
        r = C.status(nw([dict(t="FLAG Europe-Asia subsea cable cut, service out", src="X", url="https://e.com/cut", at=at(3))]))
        self.assertEqual(r["cables"]["FLAG Europe-Asia"]["lv"], 2)
        self.assertEqual(r["cables"]["FLAG Europe-Asia"]["status"], "Out of service")
        # Unrelated systems are not painted by a FLAG-only headline
        self.assertNotIn("Saudi Arabia-Sudan-1 (SAS-1)", r["cables"])
        self.assertNotIn("SEA-ME-WE 3", r["cables"])

    def test_peace_cable_not_triggered_by_generic_peace(self):
        r = C.status(nw([dict(t="Peace talks continue after a power outage, no submarine cable involved", src="X", url="https://e.com/p", at=at(3))]))
        self.assertNotIn("PEACE Cable", r["cables"])

    def test_approx_overlay_and_pulse_canvas_are_gone(self):
        js = open(os.path.join(os.path.dirname(C.__file__), "netmap_static", "net.js")).read()
        self.assertNotIn("Approximate route", js)
        self.assertNotIn("sea-line-approx", js)
        self.assertNotIn("sea-glow-approx", js)
        self.assertNotIn("seaPulseStart", js)
        self.assertNotIn("sea-pulse-cv", js)
        css = open(os.path.join(os.path.dirname(C.__file__), "netmap_static", "net.css")).read()
        self.assertNotIn("sea-pulse-cv", css)

    def test_grid_cables_have_static_glow_cards_and_kill_switch(self):
        js = open(os.path.join(os.path.dirname(C.__file__), "netmap_static", "net.js")).read()
        self.assertIn('"sea-glow"', js)
        self.assertIn("Cut-impact analysis", js)
        self.assertIn("BN_CABLES_OFF", js)
        self.assertIn("Strategic corridor", js)
        self.assertNotIn("chokepoints", js.lower())
        self.assertIn("tolerance: 0", js)
        css = open(os.path.join(os.path.dirname(C.__file__), "netmap_static", "net.css")).read()
        self.assertIn("nx-card .impact", css)

if __name__ == "__main__": unittest.main()
