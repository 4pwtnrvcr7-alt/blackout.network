"""CD-34: skip gtag for staff/QA/internal IPs; never send security_block to the main property."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import bot_shield
import server
import usage_stats


HTML = b'<!doctype html><html><head><meta charset="utf-8"><title>t</title></head><body>ok</body></html>'


def _cf(ip, ray="8c3d2f1a2b3c4d5e-MIA", ua="Mozilla/5.0", cookie="", extra=None):
    h = {"CF-Connecting-IP": ip, "User-Agent": ua, "CF-IPCountry": "US"}
    if ray:
        h["CF-Ray"] = ray
    if cookie:
        h["Cookie"] = cookie
    if extra:
        h.update(extra)
    return h


class CloudflareTrust(unittest.TestCase):
    def test_cf_ray_plus_connecting_ip_is_trusted(self):
        self.assertTrue(bot_shield.from_cloudflare(_cf("203.0.113.10")))
        self.assertEqual(bot_shield.trusted_cf_connecting_ip(_cf("203.0.113.10")), "203.0.113.10")

    def test_spoofed_connecting_ip_without_cf_ray_is_not_trusted(self):
        headers = _cf("203.0.113.10", ray="")
        self.assertFalse(bot_shield.from_cloudflare(headers))
        self.assertEqual(bot_shield.trusted_cf_connecting_ip(headers), "")
        # client_ip still reads the header (geo/rate-limit path); GA skip must not.
        self.assertEqual(bot_shield.client_ip(headers), "203.0.113.10")

    def test_malformed_cf_ray_is_not_trusted(self):
        for ray in ("not-a-ray", "MIA", "abc-MI", "1234-12", "xxxxxxxx-TOOLONG"):
            self.assertFalse(bot_shield.from_cloudflare(_cf("203.0.113.10", ray=ray)), ray)


class InternalIps(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"BN_INTERNAL_IPS": "203.0.113.10, 198.51.100.20"}, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_parse_and_match(self):
        self.assertEqual(usage_stats.internal_ips(), {"203.0.113.10", "198.51.100.20"})
        self.assertTrue(usage_stats.is_internal_ip("203.0.113.10"))
        self.assertFalse(usage_stats.is_internal_ip("203.0.113.11"))
        self.assertFalse(usage_stats.is_internal_ip(""))

    def test_trusted_internal_ip_requires_cloudflare(self):
        self.assertEqual(usage_stats.trusted_internal_ip(_cf("203.0.113.10")), "203.0.113.10")
        self.assertEqual(usage_stats.trusted_internal_ip(_cf("203.0.113.10", ray="")), "")
        self.assertEqual(usage_stats.trusted_internal_ip(_cf("198.51.100.99")), "")

    def test_ga_skip_reason_ip_cookie_ua_link(self):
        self.assertEqual(usage_stats.ga_skip_reason("/", _cf("203.0.113.10")), "internal_ip")
        self.assertEqual(usage_stats.ga_skip_reason("/", _cf("198.51.100.99", cookie="bn_internal=1")), "internal")
        self.assertEqual(usage_stats.ga_skip_reason("/", _cf("198.51.100.99", ua="BlackoutNetwork-Internal/1.0")), "internal")
        self.assertEqual(usage_stats.ga_skip_reason("/?internal=1", _cf("198.51.100.99")), "internal")
        # Clearing staff mode still skips on a trusted internal IP, but not on a public IP.
        self.assertEqual(usage_stats.ga_skip_reason("/?internal=0", _cf("203.0.113.10")), "internal_ip")
        self.assertEqual(usage_stats.ga_skip_reason("/?internal=0", _cf("198.51.100.99", cookie="bn_internal=1")), "")
        # Spoofed CF-Connecting-IP without CF-Ray is public traffic.
        self.assertEqual(usage_stats.ga_skip_reason("/", _cf("203.0.113.10", ray="")), "")


class GaHead(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"BN_INTERNAL_IPS": "203.0.113.10", "BN_GA_OFF": ""}, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_public_us_visitor_gets_gtag_and_city_safe_defaults(self):
        out = server.ga_head(HTML, "US", headers=_cf("198.51.100.99"), path="/wire")
        self.assertIn(b"/bn-ga.js", out)
        self.assertIn(b"/bn-ga-events.js", out)
        self.assertIn(b"BN_GA_REGION", out)
        self.assertNotIn(b"BN_GA_SKIP", out)
        js = server.GA_JS
        self.assertIn("analytics_storage:(CR||skip)?'denied':'granted'", js)
        self.assertNotIn("anonymize_ip", js)
        self.assertNotIn("restricted_data_processing", js)
        # US / non-EEA is region "ok", so consent default grants analytics_storage when skip is empty.
        self.assertEqual(server.ga_region("US"), "ok")
        self.assertEqual(server.ga_region("CA"), "ok")
        self.assertEqual(server.ga_region("DE"), "eu")

    def test_internal_ip_skips_gtag_via_inline_flag(self):
        out = server.ga_head(HTML, "US", headers=_cf("203.0.113.10"), path="/")
        self.assertIn(b"window.BN_GA_SKIP=\"internal_ip\"", out)
        self.assertNotIn(b"/bn-ga.js", out)
        self.assertNotIn(b"/bn-ga-events.js", out)
        self.assertNotIn(b"googletagmanager", out)

    def test_spoofed_internal_ip_without_cf_ray_still_loads_gtag(self):
        out = server.ga_head(HTML, "US", headers=_cf("203.0.113.10", ray=""), path="/")
        self.assertIn(b"/bn-ga.js", out)
        self.assertNotIn(b"BN_GA_SKIP", out)

    def test_cookie_and_ua_and_query_skip_gtag(self):
        for headers, path in (
            (_cf("198.51.100.99", cookie="bn_internal=1; other=x"), "/"),
            (_cf("198.51.100.99", ua="Mozilla/5.0 BlackoutNetwork-Internal"), "/wire"),
            (_cf("198.51.100.99"), "/?internal=1"),
        ):
            out = server.ga_head(HTML, "US", headers=headers, path=path)
            self.assertIn(b"window.BN_GA_SKIP=\"internal\"", out, path)
            self.assertNotIn(b"/bn-ga.js", out, path)

    def test_ga_js_never_loads_when_staff(self):
        js = server.GA_JS
        self.assertIn("function isStaff()", js)
        self.assertIn("if(window.bnGALoaded||window.BN_GA_SKIP||isStaff())return", js)
        self.assertIn("bn_internal=1", js)
        self.assertIn("BlackoutNetwork-Internal", js)


if __name__ == "__main__":
    unittest.main()
