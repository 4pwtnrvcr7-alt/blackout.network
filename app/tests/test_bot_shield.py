"""Matt t250u/t251u: geo-block, probe/scraper shield, /api rate limit, robots.txt."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import bot_shield
import growth


def _dec(path="/", query="", country=None, ua="Mozilla/5.0", ip="1.2.3.4", extra=None):
    headers = {"User-Agent": ua}
    if country is not None:
        headers["CF-IPCountry"] = country
    if ip:
        headers["CF-Connecting-IP"] = ip
    if extra:
        headers.update(extra)
    return bot_shield.decide(path, query, headers, ip)


class GeoBlock(unittest.TestCase):
    def setUp(self):
        bot_shield.reset_limiter()
        self.env = mock.patch.dict(os.environ, {
            "BN_GEO_BLOCK": "1",
            "BN_BOT_SHIELD": "1",
            "BN_BLOCKED_COUNTRIES": "CN,RU,KP,IR",
            "BN_API_RATE_PER_MIN": "120",
        }, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        bot_shield.reset_limiter()

    def test_blocked_countries_get_403(self):
        for cc in ("CN", "RU", "KP", "IR", "cn", "ru"):
            d = _dec("/", country=cc)
            self.assertIsNotNone(d, cc)
            self.assertEqual(d["status"], 403, cc)
            self.assertIn("region", d["body"].lower())
            d = _dec("/wire", country=cc)
            self.assertEqual(d["status"], 403, "/wire " + cc)

    def test_allowed_countries_and_missing_header(self):
        for cc in ("US", "CA", "GB", None, "", "XX", "T1"):
            d = _dec("/", country=cc)
            self.assertIsNone(d, cc)

    def test_healthz_never_blocked(self):
        d = _dec("/healthz", country="CN", ua="GPTBot")
        self.assertIsNone(d)
        d = _dec("/healthz", country="IR", ua="curl/8.0")
        self.assertIsNone(d)

    def test_geo_block_disable_flag(self):
        with mock.patch.dict(os.environ, {"BN_GEO_BLOCK": "0"}):
            self.assertIsNone(_dec("/", country="CN"))


class ProbeAndScrapers(unittest.TestCase):
    def setUp(self):
        bot_shield.reset_limiter()
        self.env = mock.patch.dict(os.environ, {
            "BN_GEO_BLOCK": "1",
            "BN_BOT_SHIELD": "1",
            "BN_BLOCKED_COUNTRIES": "CN,RU,KP,IR",
            "BN_API_RATE_PER_MIN": "120",
        }, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        bot_shield.reset_limiter()

    def test_hack_probes_forbidden(self):
        for path, query in (
            ("/.env", ""),
            ("/.git/config", ""),
            ("/wp-login.php", ""),
            ("/wp-admin", ""),
            ("/phpmyadmin", ""),
            ("/xmlrpc.php", ""),
            ("/cgi-bin/test", ""),
            ("/actuator/health", ""),
            ("/static/../.env", ""),
            ("/search", "q=union select"),
            ("/search", "q=<script>alert(1)</script>"),
        ):
            d = _dec(path, query, country="US")
            self.assertIsNotNone(d, path)
            self.assertEqual(d["status"], 403, path)

    def test_scraper_bots_forbidden(self):
        for ua in ("GPTBot", "Mozilla/5.0 Bytespider", "Scrapy/2.11", "ClaudeBot", "AhrefsBot/7"):
            d = _dec("/", country="US", ua=ua)
            self.assertEqual(d["status"], 403, ua)

    def test_curl_api_without_origin_forbidden(self):
        d = _dec("/api/state", country="US", ua="curl/8.5.0")
        self.assertEqual(d["status"], 403)
        d = _dec("/api/state", country="US", ua="python-requests/2.32.0")
        self.assertEqual(d["status"], 403)

    def test_curl_home_still_allowed(self):
        self.assertIsNone(_dec("/", country="US", ua="curl/8.5.0"))
        self.assertIsNone(_dec("/wire", country="US", ua="Wget/1.21"))

    def test_curl_api_with_site_origin_allowed(self):
        d = _dec("/api/state", country="US", ua="curl/8.5.0",
                 extra={"Origin": "https://blackout.network"})
        self.assertIsNone(d)
        d = _dec("/api/state", country="US", ua="python-requests/2.32.0",
                 extra={"Referer": "https://www.blackout.network/map"})
        self.assertIsNone(d)

    def test_good_bots_allowed(self):
        for ua in (
            "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
            "Twitterbot/1.0",
            "facebookexternalhit/1.1",
            "Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)",
            "Slackbot-LinkExpanding 1.0",
        ):
            self.assertIsNone(_dec("/", country="US", ua=ua), ua)
            self.assertIsNone(_dec("/api/state", country="US", ua=ua), ua)
            self.assertIsNone(_dec("/wire", country="US", ua=ua), ua)

    def test_applebot_extended_is_blocked_but_applebot_is_not(self):
        self.assertIsNone(_dec("/", country="US", ua="Mozilla/5.0 (Macintosh) Applebot/0.1"))
        d = _dec("/", country="US", ua="Mozilla/5.0 (Macintosh) Applebot-Extended/0.1")
        self.assertEqual(d["status"], 403)

    def test_internal_sync_and_scanner_exempt(self):
        self.assertIsNone(_dec("/internal/sync/push", country="CN", ua="blackout-scanner-worker/1.0"))
        self.assertIsNone(_dec("/api/state", country="US", ua="blackout-scanner-worker/1.0"))
        d = _dec("/", country="CN", extra={"X-BN-Internal": "nope"})
        self.assertEqual(d["status"], 403)  # invalid internal token is not a bypass
        with mock.patch.dict(os.environ, {"BN_INTERNAL_TOKEN": "secret-token"}):
            self.assertIsNone(_dec("/wire", country="CN", extra={"X-BN-Internal": "secret-token"}))

    def test_bot_shield_disable_flag(self):
        with mock.patch.dict(os.environ, {"BN_BOT_SHIELD": "0"}):
            self.assertIsNone(_dec("/.env", country="US"))
            self.assertIsNone(_dec("/", country="US", ua="GPTBot"))
            # geo still applies
            self.assertEqual(_dec("/", country="CN")["status"], 403)


class RateLimit(unittest.TestCase):
    def setUp(self):
        bot_shield.reset_limiter()
        self.env = mock.patch.dict(os.environ, {
            "BN_GEO_BLOCK": "1",
            "BN_BOT_SHIELD": "1",
            "BN_BLOCKED_COUNTRIES": "CN,RU,KP,IR",
            "BN_API_RATE_PER_MIN": "120",
        }, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        bot_shield.reset_limiter()

    def test_121st_api_request_is_429(self):
        ua = "Mozilla/5.0 (Macintosh) Chrome/120.0.0.0"
        for i in range(120):
            d = _dec("/api/state", country="US", ua=ua, ip="9.9.9.9")
            self.assertIsNone(d, i)
        d = _dec("/api/state", country="US", ua=ua, ip="9.9.9.9")
        self.assertIsNotNone(d)
        self.assertEqual(d["status"], 429)
        self.assertEqual(d.get("retry_after"), 60)
        # a different IP is unaffected
        self.assertIsNone(_dec("/api/state", country="US", ua=ua, ip="8.8.8.8"))
        # non-API paths are unaffected
        self.assertIsNone(_dec("/", country="US", ua=ua, ip="9.9.9.9"))

    def test_own_page_api_calls_use_the_higher_site_bucket(self):
        # Dec 4 2026: an open /wire tab makes ~80 /api calls a minute; three devices behind one IP must not 429 on the page's own data calls.
        ua = "Mozilla/5.0 (Macintosh) Chrome/120.0.0.0"
        ref = {"Referer": "https://blackout.network/wire"}
        for i in range(300):
            self.assertIsNone(_dec("/api/wire_tl/pipe", country="US", ua=ua, ip="6.6.6.6", extra=ref), i)
        # a caller with no Referer from the same IP still gets the plain 120 cap, in its own bucket
        for i in range(120):
            self.assertIsNone(_dec("/api/state", country="US", ua=ua, ip="6.6.6.6"), i)
        self.assertEqual(_dec("/api/state", country="US", ua=ua, ip="6.6.6.6")["status"], 429)
        # the site bucket still has a ceiling
        with mock.patch.dict(os.environ, {"BN_API_RATE_SITE_PER_MIN": "5"}):
            bot_shield.reset_limiter()
            for i in range(5):
                self.assertIsNone(_dec("/api/wire_tl/pipe", country="US", ua=ua, ip="5.5.5.5", extra=ref), i)
            self.assertEqual(_dec("/api/wire_tl/pipe", country="US", ua=ua, ip="5.5.5.5", extra=ref)["status"], 429)

    def test_healthz_not_rate_limited(self):
        ua = "Mozilla/5.0"
        for _ in range(130):
            self.assertIsNone(_dec("/healthz", country="US", ua=ua, ip="7.7.7.7"))


class EnforceHelper(unittest.TestCase):
    def setUp(self):
        bot_shield.reset_limiter()
        self.env = mock.patch.dict(os.environ, {
            "BN_GEO_BLOCK": "1",
            "BN_BOT_SHIELD": "1",
            "BN_BLOCKED_COUNTRIES": "CN,RU,KP,IR",
        }, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        bot_shield.reset_limiter()

    def test_enforce_sends_and_is_idempotent(self):
        hits = []

        class H:
            path = "/"
            headers = {"CF-IPCountry": "CN", "User-Agent": "Mozilla/5.0", "CF-Connecting-IP": "1.1.1.1"}
            client_address = ("1.1.1.1", 9)

            def send(self, code, body, ctype="application/json", headers=None):
                hits.append((code, body, ctype, headers))

        h = H()
        self.assertTrue(bot_shield.enforce(h))
        self.assertEqual(hits[0][0], 403)
        self.assertFalse(bot_shield.enforce(h))  # second call (super().do_GET) must not double-send
        self.assertEqual(len(hits), 1)

    def test_enforce_allows_us(self):
        hits = []

        class H:
            path = "/"
            headers = {"CF-IPCountry": "US", "User-Agent": "Mozilla/5.0"}
            client_address = ("4.4.4.4", 9)

            def send(self, code, body, ctype="application/json", headers=None):
                hits.append(code)

        self.assertFalse(bot_shield.enforce(H()))
        self.assertEqual(hits, [])


class RobotsTxt(unittest.TestCase):
    def test_ai_scrapers_disallowed_good_bots_allowed(self):
        txt = growth.ROBOTS
        self.assertIn("User-agent: Googlebot", txt)
        self.assertIn("User-agent: Bingbot", txt)
        self.assertIn("User-agent: Twitterbot", txt)
        self.assertIn("User-agent: facebookexternalhit", txt)
        self.assertIn("Disallow: /api/", txt)
        # GPTBot group must be a full disallow, not Allow: /
        block = txt.split("User-agent: GPTBot", 1)[1].split("User-agent:", 1)[0]
        self.assertIn("Disallow: /", block)
        self.assertNotIn("Allow: /", block)
        for bot in ("CCBot", "Bytespider", "ClaudeBot", "Amazonbot", "AhrefsBot", "SemrushBot", "MJ12bot", "DotBot", "PetalBot"):
            self.assertIn("User-agent: " + bot, txt)
            chunk = txt.split("User-agent: " + bot, 1)[1].split("User-agent:", 1)[0]
            self.assertIn("Disallow: /", chunk)
        self.assertNotIn("All crawlers are welcome", txt)
        self.assertIn("Sitemap: ", txt)


if __name__ == "__main__":
    unittest.main()
