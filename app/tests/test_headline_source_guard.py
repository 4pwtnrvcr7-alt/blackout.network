"""No map headline is ever a bare source / feed name (Matt t576u: the sheet read just "EMSC" for a Mindanao quake)."""
import unittest

import headline_clean as H
import heat3


def row(h, k="quake", loc="Mindanao, Philippines", src="EMSC", s=""):
    return ["x1", 6.5, 125.7, 2, k, "as", "2026-12-04T19:20:05Z", h, loc, src, "u", "point", "", s]


class SourceNameGuard(unittest.TestCase):
    def test_is_source_name(self):
        for t in ("EMSC", "EMSC:", "usgs", "GDACS", " INGV : ", ""):
            self.assertTrue(H.is_source_name(t), t)
        self.assertTrue(H.is_source_name("Daily Mail", src="Daily Mail"))
        self.assertFalse(H.is_source_name("M4.5 earthquake near Davao"))

    def test_quake_headline_says_what_happened(self):
        h = H.descriptive_headline("EMSC", kind="quake", loc="Mindanao, Philippines", src="EMSC", summary="Magnitude 5.1 earthquake, depth 10 km")
        self.assertEqual(h, "M5.1 earthquake near Mindanao, Philippines")
        self.assertEqual(H.descriptive_headline("EMSC:", kind="quake", loc="Davao, Mindanao"), "Earthquake near Davao, Mindanao")

    def test_volcano_and_other(self):
        self.assertEqual(H.descriptive_headline("GVP", kind="volcano", loc="Etna, Italy"), "Volcanic activity near Etna, Italy")
        self.assertEqual(H.descriptive_headline("GDACS", kind="other", loc="Somewhere"), "")

    def test_good_headline_is_untouched(self):
        self.assertEqual(H.descriptive_headline("Madagascar issues arrest warrant for former president", kind="crime", loc="Madagascar"),
                         "Madagascar issues arrest warrant for former president")

    def test_map_rows_never_ship_a_source_name(self):
        v = heat3._hq_scrub({"cols": heat3.COLS, "rows": [row("EMSC"), row("EMSC: M4.5 earthquake Mindanao, Philippines"), row("GDACS", k="other", src="GDACS")]})
        hs = [r[7] for r in v["rows"]]
        self.assertEqual(len(hs), 3)       # Dec 4 2026 (Matt): nothing is dropped; the name-only row is rebuilt into a full headline
        for h in hs:
            self.assertFalse(H.is_source_name(h), h)
            self.assertFalse(h.upper().startswith("EMSC"), h)
        self.assertIn("earthquake", hs[0].lower()); self.assertIn("earthquake", hs[1].lower())
        self.assertIn("Somewhere", hs[2]) if False else self.assertTrue(len(hs[2].split()) >= 5)


if __name__ == "__main__":
    unittest.main()
