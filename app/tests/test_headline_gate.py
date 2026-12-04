"""Headline gate (Dec 4 2026, Matt: "titles on the map are very very short"). Every map / wire / X headline says what happened and where.
Nothing is trimmed, held or dropped: count in == count out, and 0 rows fail after the gate."""
import json
import os
import shutil
import subprocess
import unittest

import headline_gate as G
import heat3

HERE = os.path.dirname(__file__)
SNAP = os.path.join(HERE, "fixtures", "map3_snapshot_20261204.json")


def row(h, k="conflict", loc="Ukraine", src="Council of the EU press", s="", rid="x1"):
    return [rid, 49.7, 32.1, 0, k, "eu", "2026-12-04T21:39:24Z", h, loc, src, "", "country", "2026-12-04T21:39:24Z", s]


class Gate(unittest.TestCase):
    def test_bad_titles_are_flagged(self):
        for t, loc, src in (("Ukraine", "Ukraine", "x"), ("Kyiv", "Kyiv, Kyiv City, Ukraine", "x"), ("EMSC", "Mindanao", "EMSC"),
                            ("Yellow Advisory", "Maldives", "MMS"), ("Alert white", "Maldives", "MMS"), ("Other dangers", "Beyneu, Kazakhstan", "x"),
                            ("Severe Thunderstorms", "South Africa", "SAWS"), ("Italian News Highlights", "Italy", "US Army news"),
                            ("Lebanon travel advice", "Lebanon", "gov.uk FCDO"), ("Fatal crash: Pollock", "Auckland", "NZ Police"),
                            ("M4.6 earthquake Vanuatu", "Vanuatu", "EMSC"), ("M 3.9 - Myanmar", "Myanmar", "x"), ("Presidential Message on Hanukkah", "USA", "White House")):
            self.assertTrue(G.why_bad(t, loc, src), t)

    def test_good_titles_pass_untouched(self):
        for t in ("Russian drone attacks Kremenchuk, striking road: one killed, children among those injured",
                  "M4.6 earthquake near Buala, Solomon Islands", "M4.8 earthquake 72 km WSW of Buala, Solomon Islands",
                  "Prescribed Fire Ruby Springs RX, Harney, Oregon",
                  "Ukraine: Statement by the High Representative on behalf of the EU on Russia's continued attacks against civilians and civilian infrastructure in Ukraine"):
            self.assertEqual(G.why_bad(t, "Ukraine", "x"), "", t)
            self.assertEqual(G.full(t, "conflict", "Ukraine", "x"), t)       # a real headline is never replaced, never cut

    def test_rebuilds_say_what_and_where(self):
        self.assertEqual(G.full("M4.6 earthquake Vanuatu", "quake", "Vanuatu", "EMSC"), "M4.6 earthquake near Vanuatu")
        self.assertEqual(G.full("M 3.9 - Myanmar", "quake", "Myanmar", "seismicportal.eu"), "M3.9 earthquake near Myanmar")
        self.assertTrue(G.full("EMSC", "quake", "Mindanao, Philippines", "EMSC").startswith("Earthquake reported in Mindanao, Philippines"))
        self.assertIn("Maldives", G.full("Yellow Advisory", "other", "Maldives", "Maldives Meteorological Service"))
        self.assertIn("yellow", G.full("Yellow Advisory", "other", "Maldives", "Maldives Meteorological Service").lower())
        self.assertIn("Fatal crash", G.full("Fatal crash: Pollock", "wreck", "Manukau City, Auckland, New Zealand", "NZ Police news"))
        u = G.full("Ukraine", "conflict", "Ukraine", "Council of the EU press")
        self.assertTrue(u.startswith("Fighting reported in Ukraine"), u)

    def test_full_always_passes_for_any_kind_and_place(self):
        for t in ("", "Ukraine", "EMSC", "News", "Alert red", "Highlights", "Kyiv", "M3", "Update"):
            for k in ("conflict", "quake", "other", "weather", "politics", "weird", ""):
                for loc, src in (("Ukraine", "EMSC"), ("", ""), ("Kyiv, Kyiv City, Ukraine", "Council of the EU press"), ("Beyneu, Kazakhstan", "Kazakhstan: Kazhydromet")):
                    f = G.full(t, k, loc, src, "")
                    self.assertEqual(G.why_bad(f, loc, src), "", (t, k, loc, src, f))


class MapBody(unittest.TestCase):
    def test_scrub_rebuilds_every_row_and_never_drops(self):
        rows = [row("Ukraine"), row("EMSC", k="quake", loc="Mindanao, Philippines", src="EMSC"), row("Yellow Advisory", k="other", loc="Maldives", src="MMS"),
                row("GDACS", k="other", loc="Somewhere", src="GDACS"), row("Explosions heard in Kyiv: Russia launches ballistic missile attack", loc="Kyiv, Ukraine")]
        out = heat3._hq_scrub({"cols": heat3.COLS, "rows": rows})
        self.assertEqual(len(out["rows"]), len(rows))                # count in == count out: nothing held, nothing dropped
        for r in out["rows"]:
            self.assertEqual(G.why_bad(r[7], r[8], r[9]), "", r[7])
        self.assertEqual(out["rows"][4][7], rows[4][7])              # a real headline is untouched
        self.assertEqual(rows[0][7], "Ukraine")                      # the input is not mutated

    def test_snapshot_every_row_passes_and_count_is_unchanged(self):
        """CI over a full live map3 snapshot (all failing rows + a sample): after the gate, 0 rows fail and none is lost or trimmed."""
        snap = json.load(open(SNAP))
        cols = snap["cols"]; ix = {c: i for i, c in enumerate(cols)}
        out = heat3._hq_scrub({"cols": cols, "rows": snap["rows"]})
        self.assertEqual(len(out["rows"]), len(snap["rows"]))
        bad = [(r[ix["h"]], r[ix["loc"]]) for r in out["rows"] if G.why_bad(r[ix["h"]], r[ix["loc"]], r[ix["src"]])]
        self.assertEqual(bad, [])
        for a, b in zip(snap["rows"], out["rows"]):
            if not G.why_bad(a[ix["h"]], a[ix["loc"]], a[ix["src"]]):
                self.assertEqual(a[ix["h"]].replace("EMSC: ", ""), b[ix["h"]].replace("EMSC: ", ""))   # a good headline keeps every word
            self.assertEqual(a[ix["id"]], b[ix["id"]])

    def test_display_headline_is_a_noop(self):
        h = "Flood Warning for 6 counties in Northeast Louisiana, USA, MS until 9:15PM CST"
        self.assertEqual(heat3.display_headline(h), h)


JS = open(os.path.join(HERE, "..", "signal_map_static", "map3.js"), encoding="utf-8").read()


class ClientBackstop(unittest.TestCase):
    def test_client_has_the_gate_and_applies_it_in_add(self):
        self.assertIn("function fullHead(o)", JS)
        self.assertIn("if (o.h !== undefined) o.h = fullHead(o);", JS)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_client_gate_in_node(self):
        a = JS.index("  var KLEAD ="); b = JS.index("  function add(o, isNew)")
        code = JS[a:b] + """
var cases = [
  [{h:"Ukraine",loc:"Ukraine",k:"conflict",src:"Council of the EU press"}, /^Fighting reported in Ukraine/],
  [{h:"Yellow Advisory",loc:"Maldives",k:"other",src:"MMS"}, /Maldives/],
  [{h:"EMSC",loc:"Mindanao, Philippines",k:"quake",src:"EMSC"}, /^Earthquake reported in Mindanao/],
  [{h:"Russian drone attacks Kremenchuk, striking road: one killed",loc:"Kremenchuk, Ukraine",k:"conflict",src:"x"}, /^Russian drone attacks Kremenchuk, striking road: one killed$/],
  [{h:"M4.6 earthquake near Vanuatu",loc:"Vanuatu",k:"quake",src:"EMSC"}, /^M4.6 earthquake near Vanuatu$/]];
cases.forEach(function (c) { var r = fullHead(c[0]); if (!c[1].test(r)) { console.log("FAIL", JSON.stringify(c[0]), r); process.exit(1); } });
console.log("ok");
"""
        r = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
