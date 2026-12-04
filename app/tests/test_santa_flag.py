"""Matt t518u: NORAD Santa Tracker is off unless BN_SANTA=1. Code is kept; aliases 302 to /map with noindex."""
import os
import unittest

import signal_map as SM
import growth
import heat3


class SantaFlag(unittest.TestCase):
    def test_default_off(self):
        self.assertFalse(heat3.santa_on())

    def test_flag_on(self):
        old = os.environ.get("BN_SANTA")
        try:
            os.environ["BN_SANTA"] = "1"
            self.assertTrue(heat3.santa_on())
        finally:
            if old is None:
                os.environ.pop("BN_SANTA", None)
            else:
                os.environ["BN_SANTA"] = old

    def test_aliases_redirect_noindex(self):
        for path in ("/santa", "/santa/", "/santa-tracker", "/santatracker", "/norad-santa", "/noradsanta"):
            r = SM.handle_get(path, {})
            self.assertEqual(r[0], 302, path)
            self.assertEqual(r[3]["Location"], "/map", path)
            self.assertIn("noindex", r[3]["X-Robots-Tag"], path)

    def test_map_still_200(self):
        r = SM.handle_get("/map", {})
        self.assertEqual(r[0], 200)
        html = r[1] if isinstance(r[1], str) else r[1].decode("utf-8", "replace")
        self.assertNotIn("NORAD Santa Tracker", html)
        self.assertIn('id="m3_map"', html)

    def test_sitemap_excludes_santa_aliases(self):
        xml = growth.sitemap()
        if isinstance(xml, bytes):
            xml = xml.decode("utf-8")
        low = xml.lower()
        for needle in ("/santa<", "/santa-tracker", "/santatracker", "/norad-santa", "/noradsanta"):
            self.assertNotIn(needle, low, needle)
        self.assertIn("https://blackout.network/map", low)


if __name__ == "__main__":
    unittest.main()
