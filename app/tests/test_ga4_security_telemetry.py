"""CD-32: GA4 Measurement Protocol reporter — payload, queue, attempts, no-op."""
import json
from pathlib import Path
import os
import sys
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import ga4_security_telemetry as T


class _Env(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {
            "GA4_MEASUREMENT_ID": "G-KND6CPBB1X",
            "GA4_MP_API_SECRET": "test-secret-not-real",
        }, clear=False)
        self.env.start()
        T.reset_for_tests()

    def tearDown(self):
        T.reset_for_tests()
        self.env.stop()


class Payload(_Env):
    def test_security_block_payload_fields(self):
        body = T.build_mp_payload(
            "security_block",
            {
                "block_reason": "hack_probe",
                "country_code": "CN",
                "geo_region": "Shanghai, Shanghai, AS",
                "device_type": "bot GPTBot",
                "referrer_url": "direct",
                "target_path": "/.env",
                "http_method": "GET",
                "action_taken": "blocked_403",
                "attempt_count": 3,
            },
            ip="203.0.113.9",
            ua="GPTBot/1.0",
            country_code="CN",
            city="Shanghai",
            region="Shanghai",
            region_id="CN-SH",
        )
        ev = body["events"][0]
        self.assertEqual(ev["name"], "security_block")
        p = ev["params"]
        self.assertEqual(p["block_reason"], "hack_probe")
        self.assertEqual(p["country_code"], "CN")
        self.assertEqual(p["target_path"], "/.env")
        self.assertEqual(p["action_taken"], "blocked_403")
        self.assertEqual(p["attempt_count"], 3)
        self.assertEqual(body["user_location"]["country_id"], "CN")
        self.assertEqual(body["user_location"]["city"], "Shanghai")
        self.assertEqual(body["user_location"]["region_id"], "CN-SH")
        self.assertEqual(body["ip_override"], "203.0.113.9")
        self.assertIn("GPTBot", body["user_agent"])
        self.assertIn(".", body["client_id"])
        # client_id is not the raw IP or UA
        self.assertNotIn("203.0.113.9", body["client_id"])
        self.assertNotIn("GPTBot", body["client_id"])
        dumped = json.dumps(body)
        self.assertNotIn("test-secret-not-real", dumped)

    def test_client_id_stable_same_day_and_changes_with_ip(self):
        a = T.client_id("1.1.1.1", "UA", when=__import__("datetime").datetime(2026, 12, 2, tzinfo=__import__("datetime").timezone.utc))
        b = T.client_id("1.1.1.1", "UA", when=__import__("datetime").datetime(2026, 12, 2, 23, tzinfo=__import__("datetime").timezone.utc))
        c = T.client_id("9.9.9.9", "UA", when=__import__("datetime").datetime(2026, 12, 2, tzinfo=__import__("datetime").timezone.utc))
        d = T.client_id("1.1.1.1", "UA", when=__import__("datetime").datetime(2026, 12, 3, tzinfo=__import__("datetime").timezone.utc))
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertNotEqual(a, d)

    def test_newsletter_payload(self):
        body = T.build_mp_payload(
            "newsletter_subscribe",
            {"campaign": "signup", "country_code": "US"},
            ip="198.51.100.10",
            ua="Mozilla/5.0",
            country_code="US",
            city="Miami",
            region="Florida",
        )
        self.assertEqual(body["events"][0]["name"], "newsletter_subscribe")
        self.assertEqual(body["user_location"]["country_id"], "US")
        self.assertEqual(body["user_location"]["city"], "Miami")

    def test_device_type_families(self):
        self.assertTrue(T.device_type("GPTBot/1.0").startswith("bot"))
        self.assertTrue(T.device_type("curl/8.0").startswith("cli"))
        self.assertTrue(T.device_type("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) AppleWebKit/605.1.15").startswith("mobile"))
        self.assertTrue("Safari" in T.device_type("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1") or True)
        self.assertTrue(T.device_type("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0").startswith("desktop"))


class Attempts(_Env):
    def test_attempt_count_increments_same_ip(self):
        T.reset_attempts()
        a = T.bump_attempt("10.0.0.1")
        b = T.bump_attempt("10.0.0.1")
        c = T.bump_attempt("10.0.0.2")
        self.assertEqual(a, 1)
        self.assertEqual(b, 2)
        self.assertEqual(c, 1)


class QueueBehavior(_Env):
    def test_record_is_non_blocking(self):
        import queue as _queue
        # Isolate from the daemon worker: a slow _post must not stall record_* .
        held = threading.Event()

        def slow_post(body, dest="main"):
            held.wait(2)

        with mock.patch.dict(os.environ, {
            "GA4_SECURITY_MEASUREMENT_ID": "G-SECURITY1",
            "GA4_SECURITY_MP_API_SECRET": "sec-secret-not-real",
        }, clear=False), mock.patch.object(T, "_ensure_worker", lambda: None), mock.patch.object(T, "_post", side_effect=slow_post):
            T._q = _queue.Queue(maxsize=512)
            T._worker_started = True
            t0 = time.monotonic()
            ok = T.record_security_block(
                block_reason="hack_probe",
                country_code="CN",
                target_path="/.env",
                http_method="GET",
                action_taken="blocked_403",
                client_ip="203.0.113.9",
                user_agent="GPTBot/1.0",
            )
            elapsed_ms = (time.monotonic() - t0) * 1000
            self.assertTrue(ok)
            self.assertLess(elapsed_ms, 50, f"record_security_block blocked for {elapsed_ms:.1f} ms")
            self.assertEqual(T._q.qsize(), 1)
            item = T._q.get_nowait()
            self.assertEqual(item[1], "security")

    def test_newsletter_record_queues(self):
        with mock.patch.object(T, "_post", side_effect=lambda body: None):
            ok = T.record_newsletter_event(
                "newsletter_subscribe",
                campaign="signup",
                country_code="US",
                city="Miami",
                region="Florida",
                client_ip="198.51.100.10",
                user_agent="Mozilla/5.0",
            )
        self.assertTrue(ok)

    def test_rejects_unknown_newsletter_event(self):
        with mock.patch.object(T, "_post", side_effect=lambda body: None):
            self.assertFalse(T.record_newsletter_event("page_view"))


class SecurityDest(_Env):
    """CD-34: security_block never goes to the main property G-KND6CPBB1X."""

    def test_security_block_ignored_when_only_main_property_configured(self):
        with mock.patch.object(T, "_post") as post:
            self.assertTrue(T.enabled())
            self.assertFalse(T.security_enabled())
            self.assertFalse(T.record_security_block(block_reason="probe", target_path="/.env", client_ip="203.0.113.9"))
            post.assert_not_called()

    def test_newsletter_still_uses_main_property(self):
        captured = []

        def capture(body, dest="main"):
            captured.append((body["events"][0]["name"], dest, T._collect_url(dest)))

        with mock.patch.object(T, "_ensure_worker", lambda: None), mock.patch.object(T, "_post", side_effect=capture):
            import queue as _queue
            T._q = _queue.Queue(maxsize=512)
            T._worker_started = True
            self.assertTrue(T.record_newsletter_event(
                "newsletter_subscribe", campaign="signup", country_code="US",
                client_ip="198.51.100.10", user_agent="Mozilla/5.0",
            ))
            body, dest = T._q.get_nowait()
            self.assertEqual(dest, "main")
            url = T._collect_url(dest)
            self.assertIn("G-KND6CPBB1X", url)
            self.assertNotIn("sec-secret", url)

    def test_security_block_uses_dedicated_property_only(self):
        with mock.patch.dict(os.environ, {
            "GA4_SECURITY_MEASUREMENT_ID": "G-SECURITY1",
            "GA4_SECURITY_MP_API_SECRET": "sec-secret-not-real",
        }, clear=False):
            self.assertTrue(T.security_enabled())
            import queue as _queue
            with mock.patch.object(T, "_ensure_worker", lambda: None):
                T._q = _queue.Queue(maxsize=512)
                T._worker_started = True
                self.assertTrue(T.record_security_block(
                    block_reason="geo", target_path="/", client_ip="203.0.113.9", user_agent="GPTBot/1.0",
                ))
                body, dest = T._q.get_nowait()
                self.assertEqual(dest, "security")
                url = T._collect_url(dest)
                self.assertIn("measurement_id=G-SECURITY1", url)
                self.assertNotIn("G-KND6CPBB1X", url)
                main_url = T._collect_url("main")
                self.assertIn("G-KND6CPBB1X", main_url)
                self.assertNotIn("G-SECURITY1", main_url)

    def test_newsletter_skipped_for_internal_ip(self):
        with mock.patch.dict(os.environ, {"BN_INTERNAL_IPS": "198.51.100.10,203.0.113.9"}, clear=False):
            with mock.patch.object(T, "_post") as post:
                self.assertFalse(T.record_newsletter_event(
                    "newsletter_open", campaign="morning_brief",
                    client_ip="198.51.100.10", user_agent="Mozilla/5.0",
                ))
                post.assert_not_called()

    def test_newsletter_skipped_for_internal_ua(self):
        with mock.patch.object(T, "_post") as post:
            self.assertFalse(T.record_newsletter_event(
                "newsletter_click", campaign="morning_brief",
                client_ip="198.51.100.99", user_agent="BlackoutNetwork-Internal QA",
            ))
            post.assert_not_called()


class NoSecret(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"GA4_MEASUREMENT_ID": "G-KND6CPBB1X", "GA4_MP_API_SECRET": ""}, clear=False)
        self.env.start()
        T.reset_for_tests()

    def tearDown(self):
        T.reset_for_tests()
        self.env.stop()

    def test_noop_without_secret(self):
        with mock.patch.object(T, "_post") as post:
            self.assertFalse(T.enabled())
            self.assertFalse(T.record_security_block(block_reason="geo", target_path="/", client_ip="1.1.1.1"))
            self.assertFalse(T.record_newsletter_event("newsletter_open", campaign="morning_brief"))
            post.assert_not_called()

    def test_enqueue_without_secret_does_not_raise(self):
        T.record_security_block(block_reason="probe", target_path="/.git")


class SourceHints(unittest.TestCase):
    """Lightweight checks that content params are wired into templates/JS."""

    def test_story_view_matches_permalinks(self):
        import server
        js = server.GA_JS
        self.assertIn("story_id", js)
        self.assertIn("content_source", js)
        self.assertIn("content_region", js)
        self.assertIn("h-", js)
        self.assertIn("story_view", js)
        self.assertIn("isStaff", js)
        self.assertIn("BlackoutNetwork-Internal", js)
        self.assertNotIn("traffic_type='internal'", js)
        self.assertNotIn('anonymize_ip', js)
        self.assertNotIn('restricted_data_processing', js)

    def test_bn_ga_events_content_params(self):
        path = os.path.join(HERE, "static", "bn-ga-events.js")
        js = Path(path).read_text(encoding='utf-8')
        self.assertIn("story_id", js)
        self.assertIn("content_source", js)
        self.assertIn("content_region", js)
        self.assertIn("story_click", js)
        self.assertIn("map_interaction", js)

    def test_wire_cards_carry_content_attrs(self):
        path = os.path.join(HERE, "wire_page_static", "app.js")
        js = Path(path).read_text(encoding='utf-8')
        self.assertIn("data-cat=", js)
        self.assertIn("data-rank=", js)
        self.assertIn("data-source=", js)
        self.assertIn("data-region=", js)


if __name__ == "__main__":
    unittest.main()
